"""Pure-stdlib loopback HTTP/HTML/SVG Desktop Server for Zoe Frontier OS."""

from __future__ import annotations

import dataclasses
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import json
import math
import pathlib
import re
import subprocess
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

from zoe_frontier_os import CONTRACT, EPISTEMIC_INVARIANTS, OS_NAME, __version__
from zoe_frontier_os.core.crypto_engine import (
    benchmark_algorithms,
    detect_cpu_crypto_profile,
)
from zoe_frontier_os.core.workstation import capture_workstation_profile
from zoe_frontier_os.teamwork.engine import TeamworkEngine
from zoe_frontier_os.teamwork.seats import SeatRegistry
from .desktop_shell import DesktopShell
from .workbench import WorkbenchSession, build_workbench_desktop_html

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8780
MAX_BODY_BYTES = 1024 * 1024  # 1 MiB
LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
_CORS_SIMPLE_CONTENT_TYPES: frozenset[str] = frozenset(
    {"text/plain", "application/x-www-form-urlencoded", "multipart/form-data"}
)


def validate_loopback_host(host: str) -> str:
    if not isinstance(host, str) or host.strip().lower() not in LOOPBACK_HOSTS:
        raise ValueError(
            f"Non-loopback host {host!r} is not allowed; expected one of {sorted(LOOPBACK_HOSTS)}"
        )
    return host.strip()


def _reject_non_finite_json(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {token}")


def _parse_crypto_bench_megabytes(raw: Any, *, allow_str: bool = False) -> int:
    if isinstance(raw, bool):
        raise ValueError("megabytes must be an integer between 1 and 64")
    if isinstance(raw, int):
        val = int(raw)
    elif allow_str and isinstance(raw, str):
        s = raw.strip()
        if not re.fullmatch(r"[+-]?[0-9]+", s):
            raise ValueError(f"Invalid megabytes integer: {raw!r}")
        val = int(s, 10)
    else:
        raise ValueError("megabytes must be an integer between 1 and 64")
    if not (1 <= val <= 64):
        raise ValueError(f"megabytes must be between 1 and 64, got {val}")
    return val


def _run_crypto_bench_payload(megabytes: int) -> dict[str, Any]:
    prof = detect_cpu_crypto_profile()
    entries = [dataclasses.asdict(b) for b in benchmark_algorithms(megabytes=megabytes)]
    return {
        "ok": True,
        "contract": "zoe-crypto-bench/v1",
        "megabytes": megabytes,
        "loopback_only": True,
        "host_profile": {
            "arch": prof.arch,
            "model": prof.model,
            "crypto_flags": list(prof.crypto_flags),
            "dispatch_hint": prof.dispatch_hint,
        },
        "crypto_bench": entries,
        **EPISTEMIC_INVARIANTS,
    }
WELCOME_MEDIA_DIR = pathlib.Path(__file__).resolve().parent / "media"
WELCOME_VIDEO_PATH = WELCOME_MEDIA_DIR / "zoe_welcome_720p.mp4"
WELCOME_POSTER_PATH = WELCOME_MEDIA_DIR / "zoe_welcome_poster.jpg"

_M2_FALLBACK_DOCS: tuple[dict[str, str], ...] = (
    {
        "entry_id": "gem_vdi_core",
        "title": "GEM VDI & GDOS Reference",
        "category": "GEM",
        "summary": "Virtual Device Interface workstation lifecycle, NDC/RC coords, Bezier curves, .GEM metafiles, and .IMG planar RLE.",
    },
    {
        "entry_id": "gem_aes_desktop",
        "title": "GEM AES & Spatial Desktop Guide",
        "category": "GEM",
        "summary": "AES 12 libraries, window rectangle clipping, DESKTOP.INF directives, Configure Application, and GEM Output spooler.",
    },
    {
        "entry_id": "teamwork_nine_seats",
        "title": "9-Sister Hexagonal Seats & /teamwork/teamwork",
        "category": "Teamwork",
        "summary": "Canonical 9 seats (zoe..lumen), unlimited extra petals, hex BFS routing, and offline deterministic teamwork execution.",
    },
    {
        "entry_id": "lisa_beos_hypercard",
        "title": "PC-Era Revivals: Lisa, BeOS BFS & HyperCard",
        "category": "Revivals",
        "summary": "Lisa Stationery Pads, Put Away, Set Aside, Global Undo & Snapshots, BeOS typed attribute queries, and HyperCard stacks.",
    },
    {
        "entry_id": "fontware_zoemono",
        "title": "Fontware, ZoeMono Typeface & Font Maker",
        "category": "Typography",
        "summary": "Bitstream Fontware .FNT rasterizer, original ZoeMono monospace typeface, hot Font Switcher, and interactive Font Maker.",
    },
    {
        "entry_id": "petsc_science_suite",
        "title": "PETSc-Inspired Scientific Computing Suite",
        "category": "PETSc",
        "summary": "From-scratch IS, Vec, Mat, DMDA/DMPlex, PC, KSP (CG/GMRES/BiCGSTAB), SNES, TS, and Tao solvers.",
    },
    {
        "entry_id": "open_archive_ftpmirror",
        "title": "Open-Archive Explorer & Software Lineage",
        "category": "Archive",
        "summary": "Conceptual ftpmirror.your.org/pub/ ls-lR index parser, SHA256SUMS verifier, and software-lineage DAG.",
    },
)


def search_docs_with_fallback(query: str) -> list[dict[str, Any]]:
    """Query M6 DocsLibrary when available, falling back to M2 built-in catalog."""
    q = (query or "").strip()
    try:
        from zoe_frontier_os.docs_library.catalog import DocsLibrary  # type: ignore

        lib = DocsLibrary()
        hits = lib.search(q) if q else lib.search("")
        out: list[dict[str, Any]] = []
        for item in hits:
            if isinstance(item, dict):
                out.append(item)
            elif hasattr(item, "to_dict"):
                out.append(item.to_dict())
            else:
                out.append(
                    {
                        "entry_id": getattr(item, "entry_id", ""),
                        "title": getattr(item, "title", str(item)),
                        "category": getattr(item, "category", ""),
                        "summary": getattr(item, "summary", ""),
                    }
                )
        return out
    except ImportError:
        q_low = q.lower()
        if not q_low:
            return [dict(d) for d in _M2_FALLBACK_DOCS]
        return [
            dict(doc)
            for doc in _M2_FALLBACK_DOCS
            if q_low in doc["title"].lower()
            or q_low in doc["category"].lower()
            or q_low in doc["summary"].lower()
            or q_low in doc["entry_id"].lower()
        ]


def build_desktop_html(registry: SeatRegistry, shell: DesktopShell) -> str:
    """Render pure-stdlib HTML/CSS/SVG desktop UI with 9 seats + full creative workbench."""
    return build_workbench_desktop_html(registry, shell)


class ZoeFrontierHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        registry: SeatRegistry | None = None,
        engine: TeamworkEngine | None = None,
        shell: DesktopShell | None = None,
    ) -> None:
        self.lock = threading.RLock()
        self.registry = registry if registry is not None else SeatRegistry()
        self.engine = (
            engine if engine is not None else TeamworkEngine(registry=self.registry)
        )
        self.shell = shell if shell is not None else DesktopShell()
        self.workbench = WorkbenchSession(self.registry, self.shell)
        super().__init__(server_address, ZoeFrontierRequestHandler)


class ZoeFrontierRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Quiet clean logging without ANSI escapes or tracebacks
        return

    def handle(self) -> None:
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _send_bytes(
        self,
        status: int,
        content_type: str,
        payload: bytes,
        *,
        close_conn: bool = False,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        if close_conn:
            self.send_header("Connection", "close")
            self.close_connection = True
        try:
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _send_json(
        self, status: int, data: Any, *, close_conn: bool = False
    ) -> None:
        try:
            raw = json.dumps(data, sort_keys=True, allow_nan=False).encode("utf-8")
        except (ValueError, TypeError, OverflowError) as exc:
            status = HTTPStatus.INTERNAL_SERVER_ERROR
            raw = json.dumps(
                {"ok": False, "error": f"JSON serialization error: {exc}"},
                sort_keys=True,
                allow_nan=False,
            ).encode("utf-8")
        self._send_bytes(
            status,
            "application/json; charset=utf-8",
            raw,
            close_conn=close_conn,
        )

    def _read_json_body(self) -> tuple[Any, int | None]:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            return None, HTTPStatus.BAD_REQUEST
        try:
            length = int(raw_len)
        except ValueError:
            return None, HTTPStatus.BAD_REQUEST
        if length < 0:
            return None, HTTPStatus.BAD_REQUEST
        if length > MAX_BODY_BYTES:
            # Drain moderate oversized payloads (up to 8 MiB) in small discarded
            # chunks so HTTP/1.1 clients finish sendall() without TCP RST/BrokenPipe.
            remaining = min(length, 8 * MAX_BODY_BYTES)
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
            return None, HTTPStatus.REQUEST_ENTITY_TOO_LARGE
        body = self.rfile.read(length) if length > 0 else b""
        if len(body) > MAX_BODY_BYTES:
            return None, HTTPStatus.REQUEST_ENTITY_TOO_LARGE
        try:
            parsed = json.loads(
                body.decode("utf-8"), parse_constant=_reject_non_finite_json
            )
        except Exception:
            return None, HTTPStatus.BAD_REQUEST
        return parsed, None

    def _send_media_file(self, file_path: pathlib.Path, content_type: str) -> None:
        if not file_path.is_file():
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"ok": False, "error": f"Media asset not found: {file_path.name}"},
            )
            return
        data = file_path.read_bytes()
        total = len(data)
        range_hdr = self.headers.get("Range")
        if range_hdr and range_hdr.startswith("bytes="):
            spec = range_hdr[6:].split(",", 1)[0].strip()
            parts = spec.split("-", 1)
            try:
                start = int(parts[0]) if parts[0] else 0
                end = int(parts[1]) if len(parts) > 1 and parts[1] else total - 1
            except ValueError:
                start, end = 0, total - 1
            if start < 0 or start >= total or end < start:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{total}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            end = min(end, total - 1)
            chunk = data[start : end + 1]
            self.send_response(HTTPStatus.PARTIAL_CONTENT)
            self.send_header("Content-Type", content_type)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
            self.send_header("Content-Length", str(len(chunk)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(chunk)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(total))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/":
            with self.server.lock:
                page = build_desktop_html(self.server.registry, self.server.shell)
            self._send_bytes(
                HTTPStatus.OK, "text/html; charset=utf-8", page.encode("utf-8")
            )
            return
        if path == "/api/welcome":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "available": WELCOME_VIDEO_PATH.is_file(),
                    "poster_available": WELCOME_POSTER_PATH.is_file(),
                    "title": "Zoe / Zooey Optional Studio Greeting",
                    "quote": "Hi! I'm Zoe! Let's create something magical!",
                    "video_url": "/media/zoe_welcome.mp4",
                    "poster_url": "/media/zoe_welcome_poster.jpg",
                    "autoplay": False,
                    "gps_metadata": False,
                    **EPISTEMIC_INVARIANTS,
                },
            )
            return
        if path == "/media/zoe_welcome.mp4":
            self._send_media_file(WELCOME_VIDEO_PATH, "video/mp4")
            return
        if path == "/media/zoe_welcome_poster.jpg":
            self._send_media_file(WELCOME_POSTER_PATH, "image/jpeg")
            return
        if path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "os": OS_NAME,
                    "version": __version__,
                    "contract": CONTRACT,
                    "host": self.server.server_address[0],
                    "port": self.server.server_address[1],
                    "loopback_only": self.server.server_address[0]
                    in ("127.0.0.1", "localhost", "::1"),
                    **EPISTEMIC_INVARIANTS,
                },
            )
            return
        if path == "/api/seats":
            include_petals = (
                parse_qs(parsed.query).get("include_petals", ["true"])[0].lower()
                != "false"
            )
            with self.server.lock:
                seats = [
                    s.to_dict()
                    for s in self.server.registry.list_seats(
                        include_petals=include_petals
                    )
                ]
            self._send_json(HTTPStatus.OK, seats)
            return
        if path == "/api/docs":
            q = parse_qs(parsed.query).get("q", [""])[0]
            self._send_json(HTTPStatus.OK, search_docs_with_fallback(q))
            return
        if path == "/api/desktop/state":
            with self.server.lock:
                state = self.server.shell.summary()
            self._send_json(HTTPStatus.OK, state)
            return
        if path == "/api/workbench/catalog":
            with self.server.lock:
                cat = self.server.workbench.catalog()
            self._send_json(HTTPStatus.OK, cat)
            return
        if path == "/api/host/capabilities":
            self._send_json(
                HTTPStatus.OK,
                self.server.workbench.host_access.capabilities(),
            )
            return
        if path == "/api/workstation/profile":
            if not self._validate_loopback_headers():
                return
            profile = capture_workstation_profile(phase="before", run_bench=False)
            profile["loopback_only"] = True
            self._send_json(HTTPStatus.OK, profile)
            return
        if path == "/api/crypto/bench":
            if not self._validate_loopback_headers():
                return
            qs = parse_qs(parsed.query, keep_blank_values=True)
            try:
                if "megabytes" in qs:
                    vals = qs["megabytes"]
                    if len(vals) != 1:
                        raise ValueError("megabytes must appear at most once")
                    mb = _parse_crypto_bench_megabytes(vals[0], allow_str=True)
                else:
                    mb = 4
                out_bench = _run_crypto_bench_payload(mb)
            except (ValueError, TypeError, OverflowError) as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"ok": False, "error": str(exc)},
                )
                return
            self._send_json(HTTPStatus.OK, out_bench)
            return
        self._send_json(
            HTTPStatus.NOT_FOUND, {"ok": False, "error": f"Unknown route: {path}"}
        )

    def _handle_host_post(self, path: str, payload: dict[str, Any]) -> None:
        ha = self.server.workbench.host_access
        try:
            if path == "/api/host/fs/read":
                if "path" not in payload:
                    raise ValueError("Missing required field: path")
                kw: dict[str, Any] = {}
                if "encoding" in payload and payload["encoding"] is not None:
                    kw["encoding"] = payload["encoding"]
                if "max_bytes" in payload and payload["max_bytes"] is not None:
                    kw["max_bytes"] = payload["max_bytes"]
                out = ha.fs_read(payload["path"], **kw)
            elif path == "/api/host/fs/write":
                if "path" not in payload or "content" not in payload:
                    raise ValueError("Missing required fields: path, content")
                kw = {}
                if "append" in payload and payload["append"] is not None:
                    kw["append"] = payload["append"]
                if "mkdirs" in payload and payload["mkdirs"] is not None:
                    kw["mkdirs"] = payload["mkdirs"]
                if "encoding" in payload and payload["encoding"] is not None:
                    kw["encoding"] = payload["encoding"]
                out = ha.fs_write(payload["path"], payload["content"], **kw)
            elif path == "/api/host/fs/list":
                out = ha.fs_list(payload.get("path"))
            elif path == "/api/host/fs/delete":
                if "path" not in payload:
                    raise ValueError("Missing required field: path")
                out = ha.fs_delete(payload["path"])
            elif path == "/api/host/shell":
                if "command" not in payload:
                    raise ValueError("Missing required field: command")
                kw = {}
                if "cwd" in payload:
                    kw["cwd"] = payload.get("cwd")
                if "timeout" in payload and payload["timeout"] is not None:
                    kw["timeout"] = payload["timeout"]
                out = ha.shell_exec(payload["command"], **kw)
            elif path == "/api/host/desktop":
                if "action" not in payload:
                    raise ValueError("Missing required field: action")
                kw = {}
                if "args" in payload:
                    kw["args"] = payload.get("args")
                if "timeout" in payload and payload["timeout"] is not None:
                    kw["timeout"] = payload["timeout"]
                target = payload.get("target", "")
                out = ha.desktop_launch(payload["action"], target, **kw)
            elif path == "/api/host/browser":
                if "action" not in payload:
                    raise ValueError("Missing required field: action")
                kw = {}
                for k in ("url", "script", "headless", "timeout", "pilot_action", "pilot_params"):
                    if k in payload and payload[k] is not None:
                        kw[k] = payload[k]
                out = ha.browser_run(payload["action"], **kw)
            elif path == "/api/host/mcp":
                if "action" not in payload:
                    raise ValueError("Missing required field: action")
                kw = {}
                for k in ("server", "tool", "arguments", "timeout"):
                    if k in payload and payload[k] is not None:
                        kw[k] = payload[k]
                out = ha.mcp(payload["action"], **kw)
            elif path == "/api/host/skills":
                if "action" not in payload:
                    raise ValueError("Missing required field: action")
                kw = {}
                for k in ("skill", "args", "timeout"):
                    if k in payload and payload[k] is not None:
                        kw[k] = payload[k]
                out = ha.skills(payload["action"], **kw)
            elif path == "/api/host/agent":
                if "prompt" not in payload:
                    raise ValueError("Missing required field: prompt")
                kw = {}
                for k in ("cwd", "effort", "model", "timeout"):
                    if k in payload and payload[k] is not None:
                        kw[k] = payload[k]
                out = ha.agent_run(payload["prompt"], **kw)
            else:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"ok": False, "error": f"Unknown route: {path}"},
                )
                return
        except PermissionError as exc:
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"ok": False, "error": str(exc)},
            )
            return
        except (TimeoutError, subprocess.TimeoutExpired) as exc:
            self._send_json(
                HTTPStatus.GATEWAY_TIMEOUT,
                {"ok": False, "error": str(exc) or "Host operation timed out"},
            )
            return
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            LookupError,
            OverflowError,
            FileNotFoundError,
            IsADirectoryError,
            NotADirectoryError,
        ) as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": str(exc)},
            )
            return
        except Exception as exc:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"ok": False, "error": f"Internal error: {exc}"},
            )
            return
        self._send_json(HTTPStatus.OK, out)

    def _validate_loopback_headers(self) -> bool:
        srv_host = str(self.server.server_address[0]).strip().lower()
        if srv_host not in LOOPBACK_HOSTS:
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"ok": False, "error": "Forbidden: server is not bound to loopback"},
            )
            return False
        client_ip = str(self.client_address[0]).strip().lower() if self.client_address else ""
        if client_ip and client_ip not in ("127.0.0.1", "::1", "::ffff:127.0.0.1", "localhost"):
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"ok": False, "error": "Forbidden: non-loopback client address"},
            )
            return False

        raw_host = self.headers.get("Host")
        if raw_host is not None:
            host_str = raw_host.strip()
            if not host_str or "@" in host_str or "/" in host_str:
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"ok": False, "error": "Forbidden: invalid Host header"},
                )
                return False
            try:
                parsed_host = urlparse(f"http://{host_str}")
                host_name = (parsed_host.hostname or "").lower()
            except ValueError:
                host_name = ""
            if host_name not in LOOPBACK_HOSTS:
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"ok": False, "error": "Forbidden: non-loopback Host header"},
                )
                return False

        raw_origin = self.headers.get("Origin")
        if raw_origin is not None:
            origin_str = raw_origin.strip()
            if not origin_str or origin_str.lower() == "null":
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"ok": False, "error": "Forbidden: null or empty Origin header"},
                )
                return False
            try:
                parsed_origin = urlparse(origin_str)
                origin_scheme = (parsed_origin.scheme or "").lower()
                origin_host = (parsed_origin.hostname or "").lower()
            except ValueError:
                origin_scheme = ""
                origin_host = ""
            if origin_scheme not in ("http", "https") or origin_host not in LOOPBACK_HOSTS:
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"ok": False, "error": "Forbidden: non-loopback Origin header"},
                )
                return False
        return True

    def _validate_post_request_security(self) -> bool:
        if not self._validate_loopback_headers():
            return False

        raw_origin = self.headers.get("Origin")
        raw_ct = self.headers.get("Content-Type")
        ct_media = raw_ct.split(";", 1)[0].strip().lower() if raw_ct is not None else ""
        if ct_media in _CORS_SIMPLE_CONTENT_TYPES:
            self._send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                {
                    "ok": False,
                    "error": f"Unsupported Content-Type {ct_media!r}; application/json required",
                },
            )
            return False
        if raw_origin is not None and ct_media != "application/json":
            self._send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                {
                    "ok": False,
                    "error": "Unsupported Content-Type; application/json required when Origin is present",
                },
            )
            return False
        return True

    def do_POST(self) -> None:
        if not self._validate_post_request_security():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        host_post_routes = (
            "/api/host/fs/read",
            "/api/host/fs/write",
            "/api/host/fs/list",
            "/api/host/fs/delete",
            "/api/host/shell",
            "/api/host/desktop",
            "/api/host/browser",
            "/api/host/mcp",
            "/api/host/skills",
            "/api/host/agent",
        )
        if path not in (
            "/api/teamwork/invoke",
            "/api/seats/petal",
            "/api/desktop/action",
            "/api/workbench/run",
            "/api/crypto/bench",
            *host_post_routes,
        ):
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"ok": False, "error": f"Unknown route: {path}"},
            )
            return

        payload, err_status = self._read_json_body()
        if err_status is not None:
            is_too_large = err_status == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
            self._send_json(
                int(err_status),
                {
                    "ok": False,
                    "error": (
                        "Payload exceeds 1 MiB limit"
                        if is_too_large
                        else "Malformed JSON request body"
                    ),
                },
                close_conn=is_too_large,
            )
            return
        if not isinstance(payload, dict):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"ok": False, "error": "JSON body must be an object"},
            )
            return

        if path in host_post_routes:
            self._handle_host_post(path, payload)
            return

        if path == "/api/crypto/bench":
            try:
                if "megabytes" in payload:
                    mb = _parse_crypto_bench_megabytes(payload["megabytes"], allow_str=False)
                else:
                    mb = 4
                out_bench = _run_crypto_bench_payload(mb)
            except (ValueError, TypeError, OverflowError) as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"ok": False, "error": str(exc)},
                )
                return
            self._send_json(HTTPStatus.OK, out_bench)
            return

        if path == "/api/teamwork/invoke":
            prompt = payload.get("prompt") or payload.get("command") or ""
            seats = payload.get("seats")
            mode = payload.get("mode", "offline")
            context = payload.get("context")
            try:
                if mode in ("agy", "mcp"):
                    res = self.server.engine.invoke(
                        prompt, seats=seats, mode=mode, context=context
                    )
                    out_payload = res.to_dict()
                else:
                    with self.server.lock:
                        res = self.server.engine.invoke(
                            prompt, seats=seats, mode=mode, context=context
                        )
                        out_payload = res.to_dict()
            except (ValueError, TypeError, KeyError, OverflowError) as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"ok": False, "error": str(exc)},
                )
                return
            self._send_json(HTTPStatus.OK, out_payload)
            return

        if path == "/api/seats/petal":
            try:
                with self.server.lock:
                    petal = self.server.registry.add_petal(
                        payload.get("name", ""),
                        payload.get("q"),
                        payload.get("r"),
                        payload.get("color", "#ff99cc"),
                        payload.get("role", "specialist"),
                        payload.get("domain", ""),
                    )
                    out_petal = petal.to_dict()
            except (ValueError, TypeError, OverflowError) as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"ok": False, "error": str(exc)},
                )
                return
            self._send_json(HTTPStatus.OK, out_petal)
            return

        if path == "/api/desktop/action":
            action_raw = payload.get("action", "")
            action = action_raw.strip() if isinstance(action_raw, str) else ""
            try:
                with self.server.lock:
                    if action == "tear_off":
                        pad_name = payload.get("pad_name", "note_pad")
                        if not isinstance(pad_name, str):
                            raise ValueError("pad_name must be a string")
                        title = payload.get("title")
                        if title is not None and not isinstance(title, str):
                            raise ValueError("title must be a string or null")
                        out_action: dict[str, Any] = self.server.shell.tear_off_stationery(
                            pad_name,
                            title=title,
                        )
                    elif action == "bfs_query":
                        predicate = payload.get("predicate")
                        if not isinstance(predicate, str):
                            raise ValueError("predicate must be a string")
                        hits = self.server.shell.bfs_query(predicate)
                        out_action = {"hits": hits}
                    elif action == "global_undo":
                        applied = self.server.shell.global_undo()
                        out_action = {"applied": applied}
                    else:
                        self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"ok": False, "error": f"Unknown desktop action: {action_raw!r}"},
                        )
                        return
                self._send_json(HTTPStatus.OK, out_action)
            except (ValueError, TypeError, KeyError, OverflowError) as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"ok": False, "error": str(exc)},
                )
            return

        if path == "/api/workbench/run":
            tool_raw = payload.get("tool", "")
            tool = tool_raw.strip() if isinstance(tool_raw, str) else ""
            params = payload.get("params")
            if params is None:
                params = {}
            if not isinstance(params, dict):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"ok": False, "error": "params must be a JSON object"},
                )
                return
            try:
                if tool.startswith("host_"):
                    result = self.server.workbench.run_tool(tool, params)
                else:
                    with self.server.lock:
                        result = self.server.workbench.run_tool(tool, params)
            except PermissionError as exc:
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"ok": False, "error": str(exc)},
                )
                return
            except (TimeoutError, subprocess.TimeoutExpired) as exc:
                self._send_json(
                    HTTPStatus.GATEWAY_TIMEOUT,
                    {"ok": False, "error": str(exc) or "Workbench host operation timed out"},
                )
                return
            except (
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                LookupError,
                OverflowError,
                FileNotFoundError,
                IsADirectoryError,
                NotADirectoryError,
            ) as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"ok": False, "error": str(exc)},
                )
                return
            except Exception as exc:
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"ok": False, "error": f"Internal error: {exc}"},
                )
                return
            self._send_json(HTTPStatus.OK, result)


def create_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    *,
    registry: SeatRegistry | None = None,
    engine: TeamworkEngine | None = None,
    shell: DesktopShell | None = None,
) -> ZoeFrontierHTTPServer:
    safe_host = validate_loopback_host(host)
    if int(port) == 8774:
        raise ValueError("Port 8774 is reserved for legacy service; use 8780 or 0")
    return ZoeFrontierHTTPServer(
        (safe_host, int(port)), registry=registry, engine=engine, shell=shell
    )


def serve(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    *,
    registry: SeatRegistry | None = None,
    engine: TeamworkEngine | None = None,
    shell: DesktopShell | None = None,
) -> None:
    srv = create_server(
        host=host, port=port, registry=registry, engine=engine, shell=shell
    )
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
