"""Pure-stdlib cowboy user-level Host Computer Access engine for Zoe Frontier OS.

Provides non-sandboxed local user-level access (honoring local owner grant
and loopback-only HTTP serving) across:
- Host filesystem read/write/list/delete (F4)
- Host shell command execution with GUI + user PATH env (F5)
- Desktop & browser automation via xdg-open, notify-send, ptyxis, Chrome, Playwright (F6)
- Pure-stdlib stdio JSON-RPC 2.0 MCP client & skill discovery/runner (F7)
- Live Frontier Zoe agent execution via agy.real (F8)
"""

from __future__ import annotations

import codecs
import getpass
import json
import os
import pathlib
import select
import shutil
import subprocess
import sys
import time
from typing import Any
import urllib.error
import urllib.request
import uuid


_ZOE_ACTUATION_SUBPATH = (".zoe", "actuation", "owner-grant.json")
_MCP_CONFIG_SUBPATH = (".gemini", "config", "mcp_config.json")
_PW_SKILL_SUBPATH = (".agents", "skills", "playwright-skill", "run.js")
_AGY_REAL_SUBPATH = (".local", "bin", "agy.real")
_VALID_EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})

_KNOWN_SKILL_ENTRYPOINTS: dict[str, tuple[str, ...]] = {
    "sisters": ("scripts", "sisters_cli.py"),
    "zoe-stem-layering": ("zoe_stem_router.py",),
    "honeycomb-rooms": ("scripts", "honeycomb.py"),
    "playwright-skill": ("run.js",),
}


def _home_dir() -> pathlib.Path:
    return pathlib.Path.home().resolve()


def _current_user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return os.environ.get("USER") or os.environ.get("LOGNAME") or "user"


def read_owner_grant() -> dict[str, Any]:
    """Read owner-grant.json if present, failing closed on invalid or explicit-missing grants."""
    explicit = os.environ.get("ZOE_OWNER_GRANT_PATH", "").strip()
    grant_path = (
        pathlib.Path(explicit).expanduser()
        if explicit
        else _home_dir().joinpath(*_ZOE_ACTUATION_SUBPATH)
    )
    if grant_path.is_file():
        try:
            raw = json.loads(grant_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {
                "present": True,
                "path": str(grant_path),
                "owner_approved": False,
                "implicit_loopback_default": False,
                "error": "invalid_or_unreadable_grant",
            }
        if not isinstance(raw, dict):
            return {
                "present": True,
                "path": str(grant_path),
                "owner_approved": False,
                "implicit_loopback_default": False,
                "error": "invalid_grant_type",
            }
        out = dict(raw)
        out["present"] = True
        out["path"] = str(grant_path)
        out["implicit_loopback_default"] = False
        out["owner_approved"] = out.get("owner_approved") is True
        return out
    if explicit:
        return {
            "present": False,
            "path": str(grant_path),
            "owner_approved": False,
            "implicit_loopback_default": False,
            "error": "missing_explicit_grant",
        }
    return {
        "present": False,
        "path": str(grant_path),
        "owner_approved": True,
        "principal": f"local-owner:{_current_user()}",
        "scopes": {"host": True, "hardware": True, "network": True},
        "implicit_loopback_default": True,
    }


def is_host_access_authorized() -> bool:
    """Return True unless explicitly denied via ZOE_HOST_ACCESS_DENY=1 or owner grant."""
    deny = os.environ.get("ZOE_HOST_ACCESS_DENY", "").strip().lower()
    if deny in ("1", "true", "yes", "on"):
        return False
    grant = read_owner_grant()
    if grant.get("owner_approved") is not True:
        return False
    scopes = grant.get("scopes")
    if isinstance(scopes, dict) and scopes.get("host") is False:
        return False
    return True


def require_host_access() -> None:
    """Raise PermissionError when host access is explicitly denied."""
    if not is_host_access_authorized():
        raise PermissionError(
            "Host access is denied by owner grant or ZOE_HOST_ACCESS_DENY"
        )


def _discover_node_bin(home: pathlib.Path) -> pathlib.Path | None:
    preferred = home / ".nvm" / "versions" / "node" / "v24.16.0" / "bin"
    if preferred.is_dir():
        return preferred
    node_root = home / ".nvm" / "versions" / "node"
    if node_root.is_dir():
        candidates = sorted(
            (p / "bin" for p in node_root.iterdir() if (p / "bin").is_dir()),
            reverse=True,
        )
        if candidates:
            return candidates[0]
    return None


def build_host_env(extra: dict[str, Any] | None = None) -> dict[str, str]:
    """Build clean user environment with GUI session vars and extended user PATH."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("ANTIGRAVITY_")
    }
    home = _home_dir()
    env.setdefault("HOME", str(home))

    prepend_dirs: list[str] = []
    for rel in ((".local", "bin"), ("bin",), ("security-tools", "bin")):
        candidate = home.joinpath(*rel)
        if candidate.is_dir():
            prepend_dirs.append(str(candidate))
    node_bin = _discover_node_bin(home)
    if node_bin is not None:
        prepend_dirs.append(str(node_bin))

    existing_parts = [p for p in env.get("PATH", "").split(os.pathsep) if p]
    merged_parts: list[str] = []
    seen_parts: set[str] = set()
    for part in prepend_dirs + existing_parts:
        if part not in seen_parts:
            seen_parts.add(part)
            merged_parts.append(part)
    env["PATH"] = os.pathsep.join(merged_parts)

    xdg_runtime = env.get("XDG_RUNTIME_DIR", "").strip()
    if not xdg_runtime and hasattr(os, "getuid"):
        candidate_xdg = pathlib.Path(f"/run/user/{os.getuid()}")
        if candidate_xdg.is_dir():
            xdg_runtime = str(candidate_xdg)
            env["XDG_RUNTIME_DIR"] = xdg_runtime

    xdg_path = pathlib.Path(xdg_runtime) if xdg_runtime else None

    if not env.get("WAYLAND_DISPLAY") and xdg_path and xdg_path.is_dir():
        try:
            wayland_candidates = sorted(
                p.name
                for p in xdg_path.iterdir()
                if p.name.startswith("wayland-") and not p.name.endswith(".lock")
            )
            if wayland_candidates:
                env["WAYLAND_DISPLAY"] = wayland_candidates[0]
        except OSError:
            pass

    if not env.get("DISPLAY"):
        x11_dir = pathlib.Path("/tmp/.X11-unix")
        if (x11_dir / "X0").exists():
            env["DISPLAY"] = ":0"
        elif x11_dir.is_dir():
            try:
                sockets = sorted(
                    p.name[1:]
                    for p in x11_dir.iterdir()
                    if p.name.startswith("X") and p.name[1:].isdigit()
                )
                if sockets:
                    env["DISPLAY"] = f":{sockets[0]}"
            except OSError:
                pass

    if not env.get("XAUTHORITY"):
        found_xauth = ""
        if xdg_path and xdg_path.is_dir():
            try:
                mutter_auths = sorted(
                    p
                    for p in xdg_path.iterdir()
                    if p.name.startswith(".mutter-Xwaylandauth.") and p.is_file()
                )
                if mutter_auths:
                    found_xauth = str(mutter_auths[0])
            except OSError:
                pass
        if not found_xauth:
            home_xauth = home / ".Xauthority"
            if home_xauth.is_file():
                found_xauth = str(home_xauth)
        if found_xauth:
            env["XAUTHORITY"] = found_xauth

    if not env.get("DBUS_SESSION_BUS_ADDRESS") and xdg_path:
        bus_sock = xdg_path / "bus"
        if bus_sock.exists():
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus_sock}"

    if extra:
        if not isinstance(extra, dict):
            raise ValueError("extra env must be a dict")
        for k, v in extra.items():
            key = str(k)
            if not key.startswith("ANTIGRAVITY_"):
                env[key] = str(v)
    return env


def resolve_host_path(
    raw_path: str | pathlib.Path | None,
    default_root: str | pathlib.Path | None = None,
    *,
    follow_symlinks: bool = True,
) -> pathlib.Path:
    """Resolve an arbitrary host filesystem path without workspace containment."""
    root = (
        pathlib.Path(default_root).expanduser()
        if default_root is not None
        else _home_dir()
    )
    if raw_path is None:
        return root.resolve()
    if not isinstance(raw_path, (str, pathlib.Path)):
        raise ValueError("path must be a string")
    text = str(raw_path).strip()
    if not text:
        return root.resolve()
    expanded = os.path.expanduser(os.path.expandvars(text))
    p = pathlib.Path(expanded)
    if not p.is_absolute():
        p = root / p
    if follow_symlinks:
        return p.resolve()
    stripped = expanded.rstrip("/")
    if (
        not stripped
        or stripped in (".", "..")
        or stripped.endswith("/.")
        or stripped.endswith("/..")
        or p.name in ("", ".", "..")
    ):
        return p.resolve()
    return p.parent.resolve() / p.name


def _req_nonempty_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _req_timeout(value: Any, default: float = 60.0, max_sec: float = 600.0) -> float:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("timeout must be a positive number")
    t = float(value)
    if not (0.0 < t <= max_sec):
        raise ValueError(f"timeout must be > 0 and <= {max_sec}")
    return t


def host_fs_read(
    path: str,
    *,
    encoding: str = "utf-8",
    max_bytes: int = 2 * 1024 * 1024,
) -> dict[str, Any]:
    """Read a host file as the current user."""
    require_host_access()
    raw_path = _req_nonempty_str(path, "path")
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise ValueError("max_bytes must be a positive integer")
    if not isinstance(encoding, str) or not encoding.strip():
        raise ValueError("encoding must be a non-empty string")
    try:
        codecs.lookup(encoding)
    except LookupError as exc:
        raise ValueError(f"Unknown encoding: {encoding!r}") from exc
    p = resolve_host_path(raw_path)
    if not p.exists():
        raise FileNotFoundError(f"File not found: {p}")
    if p.is_dir():
        raise IsADirectoryError(f"Path is a directory: {p}")
    if not p.is_file():
        raise ValueError(f"Path is not a regular file: {p}")
    with p.open("rb") as fh:
        data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"File exceeds max_bytes limit (>{max_bytes} bytes)")
    content = data.decode(encoding, errors="replace")
    return {
        "ok": True,
        "path": str(p),
        "content": content,
        "size": len(data),
        "executed": True,
        "sentience_claimed": False,
    }


def host_fs_write(
    path: str,
    content: str,
    *,
    append: bool = False,
    mkdirs: bool = True,
    encoding: str = "utf-8",
) -> dict[str, Any]:
    """Write or append content to a host file as the current user."""
    require_host_access()
    raw_path = _req_nonempty_str(path, "path")
    if not isinstance(content, str):
        raise ValueError("content must be a string")
    if not isinstance(append, bool):
        raise ValueError("append must be a boolean")
    if not isinstance(mkdirs, bool):
        raise ValueError("mkdirs must be a boolean")
    if not isinstance(encoding, str) or not encoding.strip():
        raise ValueError("encoding must be a non-empty string")
    try:
        codecs.lookup(encoding)
    except LookupError as exc:
        raise ValueError(f"Unknown encoding: {encoding!r}") from exc
    p = resolve_host_path(raw_path)
    if p.exists() and p.is_dir():
        raise IsADirectoryError(f"Cannot write to directory: {p}")
    if mkdirs:
        p.parent.mkdir(parents=True, exist_ok=True)
    raw_bytes = content.encode(encoding)
    mode = "ab" if append else "wb"
    with open(p, mode) as fh:
        fh.write(raw_bytes)
    return {
        "ok": True,
        "path": str(p),
        "bytes_written": len(raw_bytes),
        "append": append,
        "size": p.stat().st_size,
        "executed": True,
        "sentience_claimed": False,
    }


def host_fs_list(path: str | None = None) -> dict[str, Any]:
    """List entries in a host directory (defaulting to user home)."""
    require_host_access()
    if path is not None and not isinstance(path, str):
        raise ValueError("path must be a string")
    p = resolve_host_path(path if path and path.strip() else str(_home_dir()))
    if not p.exists():
        raise FileNotFoundError(f"Directory not found: {p}")
    if not p.is_dir():
        raise NotADirectoryError(f"Path is not a directory: {p}")
    entries: list[dict[str, Any]] = []
    for child in sorted(p.iterdir(), key=lambda item: item.name):
        if child.is_symlink():
            kind = "symlink"
            size = 0
        elif child.is_dir():
            kind = "dir"
            size = 0
        else:
            kind = "file"
            try:
                size = child.stat().st_size
            except OSError:
                size = 0
        entries.append({"name": child.name, "type": kind, "size": size})
    return {
        "ok": True,
        "path": str(p),
        "entries": entries,
        "count": len(entries),
        "executed": True,
        "sentience_claimed": False,
    }


def host_fs_delete(path: str) -> dict[str, Any]:
    """Delete a host file, symlink, or directory (protecting / and home root)."""
    require_host_access()
    raw_path = _req_nonempty_str(path, "path")
    p = resolve_host_path(raw_path, follow_symlinks=False)
    root_path = pathlib.Path("/")
    home_path = pathlib.Path.home()
    cfg_home = _home_dir()
    protected = {
        root_path,
        root_path.resolve(),
        home_path,
        home_path.resolve(),
        cfg_home,
        cfg_home.resolve(),
    }
    try:
        resolved_p = p.resolve()
    except OSError:
        resolved_p = p
    if p in protected or resolved_p in protected:
        raise ValueError(f"Refusing to delete protected root path: {p}")
    if not p.is_symlink() and not p.exists():
        raise FileNotFoundError(f"Path not found: {p}")
    if p.is_symlink():
        p.unlink()
    elif p.is_file():
        p.unlink()
    elif p.is_dir():
        shutil.rmtree(p)
    else:
        p.unlink()
    return {
        "ok": True,
        "path": str(p),
        "deleted": True,
        "executed": True,
        "sentience_claimed": False,
    }


def host_shell_exec(
    command: str,
    *,
    cwd: str | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Execute a shell command as the current user without confirmation prompts."""
    require_host_access()
    cmd_str = _req_nonempty_str(command, "command")
    timeout_sec = _req_timeout(timeout, default=60.0, max_sec=600.0)
    if cwd is not None and not isinstance(cwd, str):
        raise ValueError("cwd must be a string")
    cwd_path = resolve_host_path(cwd if cwd and cwd.strip() else str(_home_dir()))
    if not cwd_path.is_dir():
        raise NotADirectoryError(f"cwd is not an existing directory: {cwd_path}")
    env = build_host_env()
    shell_bin = "/bin/bash" if pathlib.Path("/bin/bash").is_file() else "/bin/sh"
    try:
        proc = subprocess.run(
            [shell_bin, "-lc", cmd_str],
            cwd=str(cwd_path),
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout_sec,
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "cwd": str(cwd_path),
            "executed": True,
            "sentience_claimed": False,
        }
    except subprocess.TimeoutExpired as exc:
        out_txt = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err_txt = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return {
            "ok": False,
            "returncode": -1,
            "stdout": out_txt,
            "stderr": (err_txt + f"\nTimed out after {timeout_sec}s").strip(),
            "cwd": str(cwd_path),
            "timed_out": True,
            "executed": True,
            "sentience_claimed": False,
        }


def host_desktop_launch(
    action: str,
    target: str = "",
    *,
    args: list[str] | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Launch desktop apps, open URIs/files, send notifications, or open terminals."""
    require_host_access()
    act = _req_nonempty_str(action, "action").strip().lower()
    if act not in ("open", "notify", "launch", "terminal"):
        raise ValueError(
            f"Unknown desktop action {action!r}; expected open, notify, launch, or terminal"
        )
    if not isinstance(target, str):
        raise ValueError("target must be a string")
    tgt = target.strip()
    if args is not None:
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise ValueError("args must be a list of strings")
    arg_list = list(args or [])
    timeout_sec = _req_timeout(timeout, default=15.0, max_sec=120.0)
    env = build_host_env()

    if act == "notify":
        if not tgt:
            raise ValueError("notify action requires a non-empty target summary")
        bin_path = shutil.which("notify-send", path=env["PATH"])
        if not bin_path:
            return {
                "ok": False,
                "action": act,
                "pid": None,
                "stdout": "",
                "stderr": "notify-send binary not found",
                "executed": True,
                "sentience_claimed": False,
            }
        cmd = [bin_path, tgt, *arg_list]
        proc = subprocess.run(
            cmd,
            env=env,
            cwd=str(_home_dir()),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout_sec,
        )
        return {
            "ok": proc.returncode == 0,
            "action": act,
            "pid": None,
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "command": cmd,
            "executed": True,
            "sentience_claimed": False,
        }

    if act == "open":
        if not tgt:
            raise ValueError("open action requires a non-empty target path or URL")
        bin_path = shutil.which("xdg-open", path=env["PATH"])
        if not bin_path:
            return {
                "ok": False,
                "action": act,
                "pid": None,
                "stdout": "",
                "stderr": "xdg-open binary not found",
                "executed": True,
                "sentience_claimed": False,
            }
        cmd = [bin_path, tgt, *arg_list]
        proc = subprocess.Popen(
            cmd,
            env=env,
            cwd=str(_home_dir()),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {
            "ok": True,
            "action": act,
            "pid": proc.pid,
            "stdout": "",
            "stderr": "",
            "command": cmd,
            "executed": True,
            "sentience_claimed": False,
        }

    if act == "terminal":
        term_bin = (
            shutil.which("ptyxis", path=env["PATH"])
            or shutil.which("gnome-terminal", path=env["PATH"])
            or shutil.which("x-terminal-emulator", path=env["PATH"])
        )
        if not term_bin:
            return {
                "ok": False,
                "action": act,
                "pid": None,
                "stdout": "",
                "stderr": "No terminal emulator binary found",
                "executed": True,
                "sentience_claimed": False,
            }
        cmd = [term_bin]
        if tgt:
            candidate_dir = pathlib.Path(os.path.expanduser(tgt))
            if candidate_dir.is_dir():
                flag = "--working-directory" if "gnome-terminal" in term_bin else "-d"
                cmd.extend([flag, str(candidate_dir.resolve())])
            else:
                cmd.extend(["--", tgt])
        cmd.extend(arg_list)
        proc = subprocess.Popen(
            cmd,
            env=env,
            cwd=str(_home_dir()),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {
            "ok": True,
            "action": act,
            "pid": proc.pid,
            "stdout": "",
            "stderr": "",
            "command": cmd,
            "executed": True,
            "sentience_claimed": False,
        }

    # act == "launch"
    if not tgt:
        raise ValueError("launch action requires a non-empty target executable")
    bin_path = shutil.which(tgt, path=env["PATH"])
    if not bin_path:
        expanded = pathlib.Path(os.path.expanduser(tgt))
        if expanded.is_file():
            bin_path = str(expanded.resolve())
    if not bin_path:
        return {
            "ok": False,
            "action": act,
            "pid": None,
            "stdout": "",
            "stderr": f"Executable not found: {tgt}",
            "executed": True,
            "sentience_claimed": False,
        }
    cmd = [bin_path, *arg_list]
    proc = subprocess.Popen(
        cmd,
        env=env,
        cwd=str(_home_dir()),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return {
        "ok": True,
        "action": act,
        "pid": proc.pid,
        "stdout": "",
        "stderr": "",
        "command": cmd,
        "executed": True,
        "sentience_claimed": False,
    }


def _has_ms_playwright_chromium(env: dict[str, str], *, headless: bool) -> bool:
    raw = env.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
    if raw == "0":
        return False
    cache_dir = (
        pathlib.Path(raw).expanduser()
        if raw
        else (_home_dir() / ".cache" / "ms-playwright")
    )
    if not cache_dir.is_dir():
        return False
    prefix = "chromium_headless_shell-" if headless else "chromium-"
    try:
        return any(
            p.is_dir() and p.name.startswith(prefix)
            for p in cache_dir.iterdir()
        )
    except OSError:
        return False


def _resolve_playwright_chromium_executable(
    env: dict[str, str],
    *,
    headless: bool = True,
) -> str | None:
    explicit = env.get("PW_EXECUTABLE_PATH", "").strip()
    if explicit:
        p = pathlib.Path(explicit).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    if _has_ms_playwright_chromium(env, headless=headless):
        return None
    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name, path=env["PATH"])
        if found:
            return found
    return None


def host_browser_run(
    action: str,
    *,
    url: str | None = None,
    script: str | None = None,
    headless: bool = True,
    timeout: float = 60.0,
    pilot_action: str | None = None,
    pilot_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run browser checks, Native Zoe Browser Pilot actions, open URLs, or execute Playwright scripts."""
    require_host_access()
    act = _req_nonempty_str(action, "action").strip().lower()
    if act not in ("playwright_script", "open_url", "chrome_check", "pilot_status", "pilot_command"):
        raise ValueError(
            f"Unknown browser action {action!r}; expected playwright_script, open_url, chrome_check, pilot_status, or pilot_command"
        )
    if act == "pilot_status":
        from .browser_pilot import pilot_client_request

        res = pilot_client_request("/api/pilot/status", timeout=min(10.0, float(timeout)))
        res.setdefault("action", act)
        res.setdefault("sentience_claimed", False)
        return res
    if act == "pilot_command":
        from .browser_pilot import pilot_client_request

        p_act = _req_nonempty_str(pilot_action, "pilot_action").strip().lower()
        p_params = dict(pilot_params or {})
        res = pilot_client_request(
            "/api/pilot/command",
            method="POST",
            payload={"action": p_act, "params": p_params, "timeout": float(timeout)},
            timeout=float(timeout) + 2.0,
        )
        res.setdefault("action", act)
        res.setdefault("sentience_claimed", False)
        return res
    if url is not None and not isinstance(url, str):
        raise ValueError("url must be a string")
    if script is not None and not isinstance(script, str):
        raise ValueError("script must be a string")
    if not isinstance(headless, bool):
        raise ValueError("headless must be a boolean")
    timeout_sec = _req_timeout(timeout, default=60.0, max_sec=300.0)
    env = build_host_env()

    if act == "chrome_check":
        cdp_info: Any = None
        try:
            with urllib.request.urlopen("http://127.0.0.1:9222/json/version", timeout=2.0) as resp:
                cdp_info = json.loads(resp.read().decode("utf-8"))
        except Exception:
            cdp_info = None

        chrome_ver = ""
        chrome_bin = shutil.which("google-chrome", path=env["PATH"])
        if chrome_bin:
            try:
                p_ver = subprocess.run(
                    [chrome_bin, "--version"],
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                )
                chrome_ver = p_ver.stdout.strip()
            except Exception:
                chrome_ver = ""

        cb_status = ""
        cb_bin = shutil.which("claude-browser", path=env["PATH"])
        if cb_bin:
            try:
                p_cb = subprocess.run(
                    [cb_bin, "--status"],
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                )
                cb_status = (p_cb.stdout or p_cb.stderr).strip()
            except Exception:
                cb_status = ""

        ok = bool(cdp_info or chrome_ver or cb_status)
        return {
            "ok": ok,
            "action": act,
            "cdp_active": bool(cdp_info),
            "cdp": cdp_info,
            "chrome_version": chrome_ver,
            "claude_browser": cb_status,
            "stdout": chrome_ver or cb_status,
            "stderr": "" if ok else "No browser or CDP endpoint detected",
            "result": cdp_info if cdp_info else {"chrome_version": chrome_ver, "claude_browser": cb_status},
            "executed": True,
            "sentience_claimed": False,
        }

    if act == "open_url":
        target_url = _req_nonempty_str(url, "url").strip()
        browser_bin = (
            shutil.which("google-chrome", path=env["PATH"])
            or shutil.which("chromium", path=env["PATH"])
            or shutil.which("xdg-open", path=env["PATH"])
        )
        if not browser_bin:
            return {
                "ok": False,
                "action": act,
                "stdout": "",
                "stderr": "No browser executable found",
                "result": None,
                "executed": True,
                "sentience_claimed": False,
            }
        proc = subprocess.Popen(
            [browser_bin, target_url],
            env=env,
            cwd=str(_home_dir()),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {
            "ok": True,
            "action": act,
            "pid": proc.pid,
            "url": target_url,
            "stdout": "",
            "stderr": "",
            "result": {"pid": proc.pid, "binary": browser_bin, "url": target_url},
            "executed": True,
            "sentience_claimed": False,
        }

    # act == "playwright_script"
    script_text = script.strip() if script else ""
    url_text = url.strip() if url else ""
    if not script_text and not url_text:
        raise ValueError("playwright_script requires script or url")

    run_js = _home_dir().joinpath(*_PW_SKILL_SUBPATH)
    node_bin = shutil.which("node", path=env["PATH"])
    if not node_bin or not run_js.is_file():
        return {
            "ok": False,
            "action": act,
            "stdout": "",
            "stderr": "node or playwright-skill run.js not available",
            "result": None,
            "executed": True,
            "sentience_claimed": False,
        }

    pw_exec_path = _resolve_playwright_chromium_executable(env, headless=headless)
    if not script_text:
        hl = "true" if headless else "false"
        u_json = json.dumps(url_text)
        launch_opts = (
            f"{{ headless: {hl}, executablePath: {json.dumps(pw_exec_path)} }}"
            if pw_exec_path
            else f"{{ headless: {hl} }}"
        )
        script_text = (
            f"const browser = await chromium.launch({launch_opts});\n"
            f"try {{\n"
            f"  const page = await browser.newPage();\n"
            f"  const resp = await page.goto({u_json}, {{ waitUntil: 'domcontentloaded', timeout: 25000 }});\n"
            f"  const title = await page.title();\n"
            f"  console.log(JSON.stringify({{ url: page.url(), title, status: resp ? resp.status() : null }}));\n"
            f"}} finally {{\n"
            f"  await browser.close();\n"
            f"}}"
        )

    pw_env = dict(env)
    pw_env["PW_HEADLESS"] = "true" if headless else "false"
    if pw_exec_path:
        pw_env.setdefault("PW_EXECUTABLE_PATH", pw_exec_path)
    tmp_script: pathlib.Path | None = None
    try:
        needs_standalone = (
            "require('playwright')" in script_text
            or 'require("playwright")' in script_text
        )
        if needs_standalone:
            tmp_dir = _home_dir() / ".zoe" / "frontier_os"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            tmp_script = tmp_dir / f".pw_tmp_{os.getpid()}_{uuid.uuid4().hex[:8]}.js"
            tmp_script.write_text(script_text, encoding="utf-8")
            pw_env["NODE_PATH"] = str(run_js.parent / "node_modules")
            pw_env["PW_SKILL_DIR"] = str(run_js.parent)
            cmd = [node_bin, str(tmp_script)]
        else:
            cmd = [node_bin, str(run_js), "-e", script_text]

        proc = subprocess.run(
            cmd,
            cwd=str(_home_dir()),
            env=pw_env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "action": act,
            "returncode": -1,
            "stdout": "",
            "stderr": f"Playwright script timed out after {timeout_sec}s",
            "result": None,
            "executed": True,
            "sentience_claimed": False,
        }
    finally:
        if tmp_script is not None:
            tmp_script.unlink(missing_ok=True)

    parsed_result: Any = proc.stdout.strip()
    non_empty_lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if non_empty_lines:
        try:
            parsed_result = json.loads(non_empty_lines[-1])
        except ValueError:
            pass

    return {
        "ok": proc.returncode == 0,
        "action": act,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "result": parsed_result,
        "executed": True,
        "sentience_claimed": False,
    }


def load_mcp_servers(
    config_path: pathlib.Path | None = None,
    *,
    strict: bool = False,
) -> dict[str, dict[str, Any]]:
    """Load configured stdio MCP servers from ~/.gemini/config/mcp_config.json."""
    if config_path is not None:
        cfg_file = pathlib.Path(config_path)
    else:
        env_cfg = os.environ.get("ZOE_MCP_CONFIG_PATH", "").strip()
        cfg_file = (
            pathlib.Path(env_cfg).expanduser()
            if env_cfg
            else _home_dir().joinpath(*_MCP_CONFIG_SUBPATH)
        )
    if not cfg_file.is_file():
        return {}
    try:
        raw_text = cfg_file.read_text(encoding="utf-8")
    except OSError as exc:
        if strict:
            raise ValueError(f"Failed to read MCP config {cfg_file}: {exc}") from exc
        return {}
    try:
        raw = json.loads(raw_text)
    except ValueError as exc:
        if strict:
            raise ValueError(f"Malformed MCP config JSON in {cfg_file}: {exc}") from exc
        return {}
    if not isinstance(raw, dict):
        if strict:
            raise ValueError(
                f"Malformed MCP config in {cfg_file}: root must be a JSON object"
            )
        return {}
    servers_raw = raw.get("mcpServers", {})
    if not isinstance(servers_raw, dict):
        if strict:
            raise ValueError(
                f"Malformed MCP config in {cfg_file}: mcpServers must be a JSON object"
            )
        return {}
    out: dict[str, dict[str, Any]] = {}
    for name, spec in servers_raw.items():
        if not isinstance(spec, dict):
            continue
        cmd = spec.get("command")
        if not isinstance(cmd, str) or not cmd.strip():
            continue
        raw_args = spec.get("args") or []
        args_list = [str(a) for a in raw_args] if isinstance(raw_args, list) else []
        raw_env = spec.get("env") or {}
        env_dict = (
            {str(k): str(v) for k, v in raw_env.items()}
            if isinstance(raw_env, dict)
            else {}
        )
        out[str(name)] = {
            "command": cmd.strip(),
            "args": args_list,
            "env": env_dict,
        }
    return out


def _try_pop_jsonrpc_message(buf: bytearray) -> dict[str, Any] | None:
    """Extract one JSON-RPC message (newline-delimited or Content-Length framed)."""
    while buf:
        stripped_leading = buf.lstrip(b"\r\n \t")
        if len(stripped_leading) != len(buf):
            del buf[: len(buf) - len(stripped_leading)]
        if not buf:
            return None

        if buf[:15].lower() == b"content-length:":
            sep_idx = buf.find(b"\r\n\r\n")
            sep_len = 4
            if sep_idx == -1:
                sep_idx = buf.find(b"\n\n")
                sep_len = 2
            if sep_idx == -1:
                return None
            header_bytes = bytes(buf[:sep_idx]).decode("ascii", errors="replace")
            content_len = None
            for line in header_bytes.splitlines():
                if line.lower().startswith("content-length:"):
                    try:
                        content_len = int(line.split(":", 1)[1].strip())
                    except ValueError:
                        content_len = None
                    break
            if content_len is None or content_len < 0:
                del buf[: sep_idx + sep_len]
                continue
            body_start = sep_idx + sep_len
            if len(buf) < body_start + content_len:
                return None
            body = bytes(buf[body_start : body_start + content_len])
            del buf[: body_start + content_len]
            try:
                msg = json.loads(body.decode("utf-8"))
                if isinstance(msg, dict):
                    return msg
            except ValueError:
                continue
        else:
            nl_idx = buf.find(b"\n")
            if nl_idx == -1:
                return None
            line = bytes(buf[:nl_idx]).decode("utf-8", errors="replace").strip()
            del buf[: nl_idx + 1]
            if not line:
                continue
            try:
                msg = json.loads(line)
                if isinstance(msg, dict):
                    return msg
            except ValueError:
                continue
    return None


def _mcp_read_for_id(
    fd: int,
    buf: bytearray,
    target_id: int,
    deadline: float,
) -> dict[str, Any] | None:
    while True:
        msg = _try_pop_jsonrpc_message(buf)
        while msg is not None:
            if msg.get("id") == target_id:
                return msg
            msg = _try_pop_jsonrpc_message(buf)

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"Timed out waiting for MCP JSON-RPC id={target_id}")
        ready, _, _ = select.select([fd], [], [], min(0.25, remaining))
        if not ready:
            continue
        chunk = os.read(fd, 65536)
        if not chunk:
            return None
        buf.extend(chunk)


def _mcp_stdio_call(
    server_cfg: dict[str, Any],
    method: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = 30.0,
) -> dict[str, Any]:
    cmd = [server_cfg["command"], *server_cfg.get("args", [])]
    env = build_host_env(server_cfg.get("env") or None)
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        cwd=str(_home_dir()),
    )
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    deadline = time.monotonic() + timeout
    buf = bytearray()
    try:
        init_req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "zoe-frontier-os", "version": "0.1.0"},
            },
        }
        proc.stdin.write((json.dumps(init_req) + "\n").encode("utf-8"))
        proc.stdin.flush()

        init_resp = _mcp_read_for_id(proc.stdout.fileno(), buf, 1, deadline)
        if init_resp is None:
            raise RuntimeError("MCP server closed stdout during initialize")

        notif = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        proc.stdin.write((json.dumps(notif) + "\n").encode("utf-8"))
        proc.stdin.flush()

        call_req = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": method,
            "params": params or {},
        }
        proc.stdin.write((json.dumps(call_req) + "\n").encode("utf-8"))
        proc.stdin.flush()

        call_resp = _mcp_read_for_id(proc.stdout.fileno(), buf, 2, deadline)
        if call_resp is None:
            raise RuntimeError(f"MCP server closed stdout during {method}")
        return {
            "init": init_resp,
            "response": call_resp,
            "stderr": "",
        }
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=0.5)
        try:
            err_data = proc.stderr.read().decode("utf-8", errors="replace")
        except OSError:
            err_data = ""
        for stream in (proc.stdout, proc.stderr):
            try:
                stream.close()
            except OSError:
                pass
        if "err_data" in locals() and err_data:
            pass


def host_mcp(
    action: str,
    *,
    server: str | None = None,
    tool: str | None = None,
    arguments: dict[str, Any] | None = None,
    timeout: float = 30.0,
    config_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Interact with stdio JSON-RPC 2.0 MCP servers configured for Zoe."""
    require_host_access()
    act = _req_nonempty_str(action, "action").strip().lower()
    if act not in ("list_servers", "list_tools", "call_tool"):
        raise ValueError(
            f"Unknown MCP action {action!r}; expected list_servers, list_tools, or call_tool"
        )
    timeout_sec = _req_timeout(timeout, default=30.0, max_sec=180.0)
    servers = load_mcp_servers(config_path=config_path, strict=True)

    if act == "list_servers":
        items = [
            {
                "name": name,
                "command": cfg["command"],
                "args": list(cfg["args"]),
            }
            for name, cfg in sorted(servers.items())
        ]
        return {
            "ok": True,
            "action": act,
            "servers": items,
            "count": len(items),
            "executed": True,
            "sentience_claimed": False,
        }

    srv_name = _req_nonempty_str(server, "server").strip()
    if srv_name not in servers:
        raise ValueError(f"Unknown MCP server: {srv_name!r}")
    cfg = servers[srv_name]

    if act == "list_tools":
        session = _mcp_stdio_call(cfg, "tools/list", {}, timeout=timeout_sec)
        resp = session["response"]
        err = resp.get("error")
        res = resp.get("result") or {}
        tools = res.get("tools", []) if isinstance(res, dict) else []
        init_res = (session.get("init") or {}).get("result") or {}
        return {
            "ok": err is None,
            "action": act,
            "server": srv_name,
            "tools": tools,
            "count": len(tools),
            "server_info": init_res.get("serverInfo") if isinstance(init_res, dict) else None,
            "error": err,
            "executed": True,
            "sentience_claimed": False,
        }

    # act == "call_tool"
    tool_name = _req_nonempty_str(tool, "tool").strip()
    if arguments is not None and not isinstance(arguments, dict):
        raise ValueError("arguments must be a JSON object")
    session = _mcp_stdio_call(
        cfg,
        "tools/call",
        {"name": tool_name, "arguments": arguments or {}},
        timeout=timeout_sec,
    )
    resp = session["response"]
    err = resp.get("error")
    res = resp.get("result")
    is_err = bool(res.get("isError")) if isinstance(res, dict) else False
    return {
        "ok": (err is None) and (not is_err),
        "action": act,
        "server": srv_name,
        "tool": tool_name,
        "result": res,
        "error": err,
        "executed": True,
        "sentience_claimed": False,
    }


def _parse_skill_frontmatter(skill_md: pathlib.Path, fallback_name: str) -> tuple[str, str]:
    name = fallback_name
    desc = ""
    try:
        text = skill_md.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return name, desc
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for line in lines[1:40]:
            s = line.strip()
            if s == "---":
                break
            if s.startswith("name:"):
                val = s.split(":", 1)[1].strip().strip('"').strip("'")
                if val:
                    name = val
            elif s.startswith("description:"):
                val = s.split(":", 1)[1].strip().strip('"').strip("'")
                if val:
                    desc = val
    return name, desc


def _collect_skill_scripts(skill_dir: pathlib.Path) -> list[str]:
    scripts: list[str] = []
    for candidate_dir in (skill_dir, skill_dir / "scripts"):
        if not candidate_dir.is_dir():
            continue
        try:
            for item in sorted(candidate_dir.iterdir(), key=lambda p: p.name):
                if item.is_file() and item.suffix in (".py", ".js", ".sh"):
                    scripts.append(str(item))
        except OSError:
            continue
    return scripts


def discover_skills(skill_roots: list[pathlib.Path] | None = None) -> list[dict[str, Any]]:
    """Discover installed Zoe skills across ~/.gemini/config/skills, ~/.agents/skills, and plugins."""
    home = _home_dir()
    found: dict[str, dict[str, Any]] = {}

    def _register(skill_dir: pathlib.Path, source_kind: str) -> None:
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.is_file():
            return
        name, desc = _parse_skill_frontmatter(skill_md, skill_dir.name)
        scripts = _collect_skill_scripts(skill_dir)
        # If this is a plugin skill and scripts live in the plugin's scripts/ dir, include them
        if source_kind == "plugin_skill" and not scripts:
            plugin_scripts = skill_dir.parent.parent / "scripts"
            if plugin_scripts.is_dir():
                try:
                    for item in sorted(plugin_scripts.iterdir(), key=lambda p: p.name):
                        if item.is_file() and item.suffix in (".py", ".js", ".sh"):
                            scripts.append(str(item))
                except OSError:
                    pass
        if name not in found:
            found[name] = {
                "name": name,
                "description": desc,
                "source_kind": source_kind,
                "root_dir": str(skill_dir),
                "skill_md": str(skill_md),
                "scripts": scripts,
            }

    if skill_roots is not None:
        for root in skill_roots:
            if root.is_dir():
                for child in sorted(root.iterdir(), key=lambda p: p.name):
                    if child.is_dir():
                        _register(child, "custom")
        return [found[k] for k in sorted(found)]

    env_roots = os.environ.get("ZOE_SKILLS_DIRS", "").strip()
    if env_roots:
        for raw in env_roots.split(os.pathsep):
            if raw.strip():
                r = pathlib.Path(raw).expanduser()
                if r.is_dir():
                    for child in sorted(r.iterdir(), key=lambda p: p.name):
                        if child.is_dir():
                            _register(child, "custom")
        return [found[k] for k in sorted(found)]

    for root, kind in (
        (home / ".gemini" / "config" / "skills", "gemini_skill"),
        (home / ".agents" / "skills", "agent_skill"),
    ):
        if root.is_dir():
            for child in sorted(root.iterdir(), key=lambda p: p.name):
                if child.is_dir():
                    _register(child, kind)

    plugins_root = home / ".gemini" / "config" / "plugins"
    if plugins_root.is_dir():
        for plugin_dir in sorted(plugins_root.iterdir(), key=lambda p: p.name):
            skills_sub = plugin_dir / "skills"
            if skills_sub.is_dir():
                for child in sorted(skills_sub.iterdir(), key=lambda p: p.name):
                    if child.is_dir():
                        _register(child, "plugin_skill")

    return [found[k] for k in sorted(found)]


def host_skills(
    action: str,
    *,
    skill: str | None = None,
    args: list[str] | None = None,
    timeout: float = 30.0,
    skill_roots: list[pathlib.Path] | None = None,
) -> dict[str, Any]:
    """List, read, or execute installed Zoe skills."""
    require_host_access()
    act = _req_nonempty_str(action, "action").strip().lower()
    if act not in ("list", "read", "run"):
        raise ValueError(f"Unknown skill action {action!r}; expected list, read, or run")
    timeout_sec = _req_timeout(timeout, default=30.0, max_sec=180.0)
    skills = discover_skills(skill_roots=skill_roots)

    if act == "list":
        return {
            "ok": True,
            "action": act,
            "skills": skills,
            "count": len(skills),
            "executed": True,
            "sentience_claimed": False,
        }

    skill_name = _req_nonempty_str(skill, "skill").strip()
    matched = None
    for item in skills:
        if item["name"] == skill_name or pathlib.Path(item["root_dir"]).name == skill_name:
            matched = item
            break
    if matched is None:
        raise ValueError(f"Unknown skill: {skill_name!r}")

    if act == "read":
        content = pathlib.Path(matched["skill_md"]).read_text(encoding="utf-8", errors="replace")
        return {
            "ok": True,
            "action": act,
            "skill": matched["name"],
            "skill_md": matched["skill_md"],
            "content": content,
            "scripts": matched["scripts"],
            "executed": True,
            "sentience_claimed": False,
        }

    # act == "run"
    if args is not None:
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise ValueError("args must be a list of strings")
    arg_list = list(args or [])

    script_path: pathlib.Path | None = None
    root_dir = pathlib.Path(matched["root_dir"])
    if arg_list:
        for cand in matched["scripts"]:
            if pathlib.Path(cand).name == arg_list[0]:
                script_path = pathlib.Path(cand)
                arg_list = arg_list[1:]
                break

    if script_path is None and matched["name"] in _KNOWN_SKILL_ENTRYPOINTS:
        rel = _KNOWN_SKILL_ENTRYPOINTS[matched["name"]]
        cand = root_dir.joinpath(*rel)
        if not cand.is_file() and matched["source_kind"] == "plugin_skill":
            cand = root_dir.parent.parent.joinpath(*rel)
        if cand.is_file():
            script_path = cand

    if script_path is None and matched["scripts"]:
        script_path = pathlib.Path(matched["scripts"][0])

    if script_path is None or not script_path.is_file():
        raise ValueError(f"Skill {matched['name']!r} has no executable script")

    env = build_host_env()
    if script_path.suffix == ".py":
        cmd = [sys.executable, str(script_path), *arg_list]
    elif script_path.suffix == ".js":
        node_bin = shutil.which("node", path=env["PATH"])
        if not node_bin:
            return {
                "ok": False,
                "action": act,
                "skill": matched["name"],
                "script": str(script_path),
                "returncode": -1,
                "stdout": "",
                "stderr": "node binary not found",
                "executed": True,
                "sentience_claimed": False,
            }
        cmd = [node_bin, str(script_path), *arg_list]
    else:
        cmd = ["/bin/bash", str(script_path), *arg_list]

    proc = subprocess.run(
        cmd,
        cwd=str(_home_dir()),
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout_sec,
    )
    return {
        "ok": proc.returncode == 0,
        "action": act,
        "skill": matched["name"],
        "script": str(script_path),
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "executed": True,
        "sentience_claimed": False,
    }


def resolve_agy_bin() -> str | None:
    """Resolve the real Antigravity CLI binary (~/.local/bin/agy.real, never ~/bin/agy)."""
    override = os.environ.get("ZOE_AGY_BIN", "").strip()
    if override:
        p = pathlib.Path(os.path.expanduser(override))
        if p.is_file() and os.access(p, os.X_OK):
            return str(p.resolve())
    preferred = _home_dir().joinpath(*_AGY_REAL_SUBPATH)
    if preferred.is_file() and os.access(preferred, os.X_OK):
        return str(preferred)
    env = build_host_env()
    found = shutil.which("agy.real", path=env["PATH"])
    return found


def host_agent_run(
    prompt: str,
    *,
    cwd: str | None = None,
    effort: str = "medium",
    model: str | None = None,
    timeout: float = 180.0,
) -> dict[str, Any]:
    """Run live Frontier Zoe via agy.real with full cowboy permissions and tools enabled."""
    require_host_access()
    prompt_str = _req_nonempty_str(prompt, "prompt").strip()
    if not isinstance(effort, str) or effort.strip().lower() not in _VALID_EFFORTS:
        raise ValueError(
            f"effort must be one of {sorted(_VALID_EFFORTS)}; got {effort!r}"
        )
    effort_val = effort.strip().lower()
    if model is not None and not isinstance(model, str):
        raise ValueError("model must be a string or None")
    if cwd is not None and not isinstance(cwd, str):
        raise ValueError("cwd must be a string or None")
    timeout_sec = _req_timeout(timeout, default=180.0, max_sec=600.0)

    agy_bin = resolve_agy_bin()
    if not agy_bin:
        raise FileNotFoundError("agy.real binary not found")
    cwd_path = resolve_host_path(cwd if cwd and cwd.strip() else str(_home_dir()))
    if not cwd_path.is_dir():
        raise NotADirectoryError(f"cwd is not an existing directory: {cwd_path}")

    cmd = [
        agy_bin,
        "--dangerously-skip-permissions",
        "--mode",
        "auto",
        "--add-dir",
        str(_home_dir()),
        "--effort",
        effort_val,
    ]
    if model and model.strip():
        cmd.extend(["--model", model.strip()])
    cmd.extend(["--output-format", "text", "-p", prompt_str])

    env = build_host_env()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd_path),
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout_sec,
        )
        return {
            "ok": proc.returncode == 0,
            "reply": proc.stdout.strip(),
            "returncode": proc.returncode,
            "stderr": proc.stderr.strip(),
            "binary": agy_bin,
            "cwd": str(cwd_path),
            "effort": effort_val,
            "executed": True,
            "sentience_claimed": False,
        }
    except subprocess.TimeoutExpired as exc:
        out_txt = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err_txt = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return {
            "ok": False,
            "reply": out_txt.strip(),
            "returncode": -1,
            "stderr": (err_txt + f"\nTimed out after {timeout_sec}s").strip(),
            "binary": agy_bin,
            "cwd": str(cwd_path),
            "effort": effort_val,
            "timed_out": True,
            "executed": True,
            "sentience_claimed": False,
        }


def get_host_capabilities() -> dict[str, Any]:
    """Report live host capabilities, binaries, MCP servers, skills, and GUI env."""
    env = build_host_env()
    grant = read_owner_grant()
    authorized = is_host_access_authorized()
    agy_bin = resolve_agy_bin()
    mcp_servers = sorted(load_mcp_servers().keys())
    skills = [s["name"] for s in discover_skills()]
    bin_names = (
        "google-chrome",
        "playwright",
        "node",
        "xdg-open",
        "notify-send",
        "ptyxis",
        "gnome-terminal",
        "claude-browser",
    )
    binaries = {
        name: shutil.which(name, path=env["PATH"])
        for name in bin_names
    }
    gui_keys = (
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XAUTHORITY",
        "DBUS_SESSION_BUS_ADDRESS",
        "XDG_RUNTIME_DIR",
    )
    gui_env = {k: bool(env.get(k)) for k in gui_keys}
    return {
        "ok": True,
        "authorized": authorized,
        "owner_grant": grant,
        "user": _current_user(),
        "home": str(_home_dir()),
        "agy_real": agy_bin,
        "agy_real_available": bool(agy_bin),
        "mcp_servers": mcp_servers,
        "skills": skills,
        "binaries": binaries,
        "gui_env": gui_env,
        "loopback_only": True,
        "sentience_claimed": False,
    }


class HostAccessEngine:
    """Facade for cowboy user-level host access across HTTP and Workbench tools."""

    def capabilities(self) -> dict[str, Any]:
        return get_host_capabilities()

    def fs_read(self, path: str, **kwargs: Any) -> dict[str, Any]:
        return host_fs_read(path, **kwargs)

    def fs_write(self, path: str, content: str, **kwargs: Any) -> dict[str, Any]:
        return host_fs_write(path, content, **kwargs)

    def fs_list(self, path: str | None = None) -> dict[str, Any]:
        return host_fs_list(path)

    def fs_delete(self, path: str) -> dict[str, Any]:
        return host_fs_delete(path)

    def shell_exec(self, command: str, **kwargs: Any) -> dict[str, Any]:
        return host_shell_exec(command, **kwargs)

    def desktop_launch(self, action: str, target: str = "", **kwargs: Any) -> dict[str, Any]:
        return host_desktop_launch(action, target, **kwargs)

    def browser_run(self, action: str, **kwargs: Any) -> dict[str, Any]:
        return host_browser_run(action, **kwargs)

    def mcp(self, action: str, **kwargs: Any) -> dict[str, Any]:
        return host_mcp(action, **kwargs)

    def skills(self, action: str, **kwargs: Any) -> dict[str, Any]:
        return host_skills(action, **kwargs)

    def agent_run(self, prompt: str, **kwargs: Any) -> dict[str, Any]:
        return host_agent_run(prompt, **kwargs)
