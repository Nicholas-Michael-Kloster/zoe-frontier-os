"""M15 Host Computer Access tests (F4, F5, F6, F7, F8) for Zoe Frontier OS."""

from __future__ import annotations

import getpass
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error
import urllib.request
import uuid

from zoe_frontier_os.cli import main as cli_main
from zoe_frontier_os.desktop.desktop_shell import DesktopShell
from zoe_frontier_os.desktop.host_access import (
    HostAccessEngine,
    build_host_env,
    get_host_capabilities,
    host_agent_run,
    host_browser_run,
    host_desktop_launch,
    host_fs_delete,
    host_fs_list,
    host_fs_read,
    host_fs_write,
    host_mcp,
    host_shell_exec,
    host_skills,
    is_host_access_authorized,
    load_mcp_servers,
    read_owner_grant,
    require_host_access,
    resolve_agy_bin,
    resolve_host_path,
)
from zoe_frontier_os.desktop.web_server import create_server
from zoe_frontier_os.desktop.workbench import (
    HOST_TOOL_NAMES,
    WorkbenchSession,
    build_workbench_desktop_html,
)
from zoe_frontier_os.docs_library.verify_invariants import verify_invariants
from zoe_frontier_os.teamwork.engine import TeamworkEngine
from zoe_frontier_os.teamwork.seats import SeatRegistry


_PKG_ROOT = pathlib.Path(__file__).resolve().parents[1]
_REPO_ROOT = _PKG_ROOT.parent
_MIRROR_ROOT = pathlib.Path.home() / "zoe_frontier_os"


def _http_req(
    base_url: str,
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    timeout: float = 15.0,
) -> tuple[int, dict | str]:
    data = None
    headers: dict[str, str] = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        f"{base_url}{path}", data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(raw) if "json" in ctype else raw)
    except urllib.error.HTTPError as err:
        try:
            raw = err.read().decode("utf-8")
        finally:
            err.close()
        try:
            return err.code, json.loads(raw)
        except ValueError:
            return err.code, raw


class _IsolatedServerMixin:
    def _start_ephemeral_server(self):
        tmpdir = tempfile.TemporaryDirectory()
        root = pathlib.Path(tmpdir.name)
        shell = DesktopShell(
            workspace=root / "ws",
            state_dir=root / "state",
            snapshot_dir=root / "snaps",
            scrap_dir=root / "scrap",
        )
        reg = SeatRegistry()
        engine = TeamworkEngine(registry=reg, state_dir=root / "state")
        srv = create_server(host="127.0.0.1", port=0, registry=reg, engine=engine, shell=shell)
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        host, port = srv.server_address
        base_url = f"http://{host}:{port}"
        return tmpdir, srv, thread, base_url

    def _stop_ephemeral_server(self, tmpdir, srv, thread) -> None:
        try:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=3)
        finally:
            tmpdir.cleanup()


class TestHostFilesystemF4(_IsolatedServerMixin, unittest.TestCase):
    def test_real_home_fs_roundtrip_via_http_and_workbench(self) -> None:
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        probe_dir = pathlib.Path.home() / f".zoe_m15_probe_{os.getpid()}_{uuid.uuid4().hex[:8]}"
        probe_file = probe_dir / "nested" / "note.txt"
        try:
            # 1. HTTP write (mkdirs=True) outside /tmp
            code, w_res = _http_req(
                base_url,
                "POST",
                "/api/host/fs/write",
                {"path": str(probe_file), "content": "alpha\n", "mkdirs": True},
            )
            self.assertEqual(code, 200)
            self.assertTrue(w_res["ok"])
            self.assertEqual(w_res["path"], str(probe_file.resolve()))
            self.assertGreater(w_res["bytes_written"], 0)

            # 2. Workbench tool append
            code, app_res = _http_req(
                base_url,
                "POST",
                "/api/workbench/run",
                {
                    "tool": "host_fs_write",
                    "params": {"path": str(probe_file), "content": "beta\n", "append": True},
                },
            )
            self.assertEqual(code, 200)
            self.assertTrue(app_res["ok"])

            # 3. HTTP read
            code, r_res = _http_req(
                base_url,
                "POST",
                "/api/host/fs/read",
                {"path": str(probe_file)},
            )
            self.assertEqual(code, 200)
            self.assertEqual(r_res["content"], "alpha\nbeta\n")

            # 4. HTTP list
            code, l_res = _http_req(
                base_url,
                "POST",
                "/api/host/fs/list",
                {"path": str(probe_file.parent)},
            )
            self.assertEqual(code, 200)
            names = [e["name"] for e in l_res["entries"]]
            self.assertIn("note.txt", names)

            # 5. HTTP delete
            code, d_res = _http_req(
                base_url,
                "POST",
                "/api/host/fs/delete",
                {"path": str(probe_dir)},
            )
            self.assertEqual(code, 200)
            self.assertTrue(d_res["deleted"])
            self.assertFalse(probe_dir.exists())
        finally:
            shutil.rmtree(probe_dir, ignore_errors=True)
            self._stop_ephemeral_server(tmpdir, srv, thread)

    def test_fs_validation_root_guard_and_desktop_shell_compat(self) -> None:
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        try:
            code, res = _http_req(base_url, "POST", "/api/host/fs/delete", {"path": "/"})
            self.assertEqual(code, 400)
            self.assertFalse(res["ok"])

            code, res_home = _http_req(
                base_url, "POST", "/api/host/fs/delete", {"path": str(pathlib.Path.home())}
            )
            self.assertEqual(code, 400)

            for alias in (
                "~",
                f"{pathlib.Path.home()}/.",
                f"{pathlib.Path.home()}/.nonexistent_sub/..",
            ):
                code_a, res_a = _http_req(
                    base_url, "POST", "/api/host/fs/delete", {"path": alias}
                )
                self.assertEqual(code_a, 400, msg=f"Expected 400 for {alias!r}: {res_a}")
                self.assertFalse(res_a["ok"])

            code, missing = _http_req(
                base_url,
                "POST",
                "/api/host/fs/read",
                {"path": str(pathlib.Path.home() / f"nonexistent_{uuid.uuid4().hex}.txt")},
            )
            self.assertEqual(code, 400)

            with self.assertRaises(ValueError):
                srv.shell._safe_rel_path("../escape")

            with mock.patch.dict(os.environ, {"ZOE_HOST_ACCESS_DENY": "1"}):
                self.assertFalse(is_host_access_authorized())
                code, denied = _http_req(base_url, "POST", "/api/host/fs/list", {})
                self.assertEqual(code, 403)
                self.assertFalse(denied["ok"])
        finally:
            self._stop_ephemeral_server(tmpdir, srv, thread)

    def test_fs_delete_symlinks_without_dereferencing_targets(self) -> None:
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        probe_dir = pathlib.Path.home() / f".zoe_m15_sym_{os.getpid()}_{uuid.uuid4().hex[:8]}"
        try:
            probe_dir.mkdir(parents=True, exist_ok=True)

            # 1. Valid file symlink delete keeps target file intact
            real_file = probe_dir / "real_target.txt"
            real_file.write_text("preserve-file", encoding="utf-8")
            file_link = probe_dir / "file_symlink.txt"
            file_link.symlink_to(real_file)

            code, res_file = _http_req(
                base_url, "POST", "/api/host/fs/delete", {"path": str(file_link)}
            )
            self.assertEqual(code, 200, msg=res_file)
            self.assertTrue(res_file["ok"])
            self.assertTrue(res_file["deleted"])
            self.assertEqual(res_file["path"], str(probe_dir.resolve() / "file_symlink.txt"))
            self.assertFalse(file_link.is_symlink())
            self.assertTrue(real_file.is_file())
            self.assertEqual(real_file.read_text(encoding="utf-8"), "preserve-file")

            # 2. Valid directory symlink delete (including trailing slash) keeps target dir intact
            real_dir = probe_dir / "real_dir"
            real_dir.mkdir()
            (real_dir / "keep.txt").write_text("preserve-dir", encoding="utf-8")
            dir_link = probe_dir / "dir_symlink"
            dir_link.symlink_to(real_dir)
            dir_link_slash = probe_dir / "dir_symlink_slash"
            dir_link_slash.symlink_to(real_dir)

            code_d1, res_d1 = _http_req(
                base_url, "POST", "/api/host/fs/delete", {"path": str(dir_link)}
            )
            self.assertEqual(code_d1, 200, msg=res_d1)
            self.assertTrue(res_d1["deleted"])
            self.assertFalse(dir_link.is_symlink())

            code_d2, res_d2 = _http_req(
                base_url, "POST", "/api/host/fs/delete", {"path": f"{dir_link_slash}/"}
            )
            self.assertEqual(code_d2, 200, msg=res_d2)
            self.assertTrue(res_d2["deleted"])
            self.assertFalse(dir_link_slash.is_symlink())
            self.assertTrue(real_dir.is_dir())
            self.assertEqual((real_dir / "keep.txt").read_text(encoding="utf-8"), "preserve-dir")

            # 3. Broken / dangling symlink delete succeeds cleanly
            broken_link = probe_dir / "broken_symlink"
            broken_link.symlink_to(probe_dir / "does_not_exist")
            self.assertTrue(broken_link.is_symlink())
            self.assertFalse(broken_link.exists())

            code_b, res_b = _http_req(
                base_url, "POST", "/api/host/fs/delete", {"path": str(broken_link)}
            )
            self.assertEqual(code_b, 200, msg=res_b)
            self.assertTrue(res_b["ok"])
            self.assertTrue(res_b["deleted"])
            self.assertFalse(broken_link.is_symlink())
        finally:
            shutil.rmtree(probe_dir, ignore_errors=True)
            self._stop_ephemeral_server(tmpdir, srv, thread)

    def test_owner_grant_fail_closed_and_loopback_defaults(self) -> None:
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        try:
            root = pathlib.Path(tmpdir.name)
            target_file = root / "sample.txt"
            target_file.write_text("ok", encoding="utf-8")

            clean_env = dict(os.environ)
            clean_env.pop("ZOE_OWNER_GRANT_PATH", None)
            clean_env.pop("ZOE_HOST_ACCESS_DENY", None)

            # 1. Explicit ZOE_OWNER_GRANT_PATH missing -> fail closed
            missing_grant = root / "missing_owner_grant.json"
            with mock.patch.dict(
                os.environ,
                {**clean_env, "ZOE_OWNER_GRANT_PATH": str(missing_grant)},
                clear=True,
            ):
                grant = read_owner_grant()
                self.assertFalse(grant["present"])
                self.assertFalse(grant["owner_approved"])
                self.assertFalse(grant["implicit_loopback_default"])
                self.assertFalse(is_host_access_authorized())
                with self.assertRaises(PermissionError):
                    require_host_access()
                with self.assertRaises(PermissionError):
                    host_fs_read(str(target_file))
                code, res = _http_req(
                    base_url, "POST", "/api/host/fs/read", {"path": str(target_file)}
                )
                self.assertEqual(code, 403, msg=res)
                self.assertFalse(res["ok"])

            # 2. Explicit ZOE_OWNER_GRANT_PATH corrupt JSON, non-dict JSON, empty dict -> fail closed
            for fname, payload in (
                ("corrupt_grant.json", "{bad"),
                ("nondict_grant.json", "[]"),
                ("empty_grant.json", "{}"),
                ("false_grant.json", '{"owner_approved": false}'),
                ("scope_denied.json", '{"owner_approved": true, "scopes": {"host": false}}'),
            ):
                grant_file = root / fname
                grant_file.write_text(payload, encoding="utf-8")
                with mock.patch.dict(
                    os.environ,
                    {**clean_env, "ZOE_OWNER_GRANT_PATH": str(grant_file)},
                    clear=True,
                ):
                    grant = read_owner_grant()
                    self.assertTrue(grant["present"], msg=fname)
                    self.assertFalse(grant["implicit_loopback_default"], msg=fname)
                    self.assertFalse(is_host_access_authorized(), msg=fname)
                    with self.assertRaises(PermissionError, msg=fname):
                        require_host_access()
                    with self.assertRaises(PermissionError, msg=fname):
                        host_fs_read(str(target_file))
                    code, res = _http_req(
                        base_url, "POST", "/api/host/fs/read", {"path": str(target_file)}
                    )
                    self.assertEqual(code, 403, msg=f"{fname}: {res}")
                    self.assertFalse(res["ok"], msg=fname)

            # 3. Explicit ZOE_OWNER_GRANT_PATH with invalid UTF-8 bytes -> fail closed
            bad_bytes_grant = root / "bad_utf8_grant.json"
            bad_bytes_grant.write_bytes(b"\xff\xfe\x00")
            with mock.patch.dict(
                os.environ,
                {**clean_env, "ZOE_OWNER_GRANT_PATH": str(bad_bytes_grant)},
                clear=True,
            ):
                self.assertFalse(is_host_access_authorized())
                with self.assertRaises(PermissionError):
                    require_host_access()

            # 4. Explicit ZOE_OWNER_GRANT_PATH with valid owner_approved=True -> authorized
            valid_grant = root / "valid_grant.json"
            valid_grant.write_text(
                json.dumps({"owner_approved": True, "scopes": {"host": True}}),
                encoding="utf-8",
            )
            with mock.patch.dict(
                os.environ,
                {**clean_env, "ZOE_OWNER_GRANT_PATH": str(valid_grant)},
                clear=True,
            ):
                self.assertTrue(is_host_access_authorized())
                grant = read_owner_grant()
                self.assertTrue(grant["present"])
                self.assertTrue(grant["owner_approved"])
                self.assertFalse(grant["implicit_loopback_default"])

            # 5. Unset or whitespace ZOE_OWNER_GRANT_PATH with nonexistent default path -> loopback default
            fake_home = root / "fake_home"
            fake_home.mkdir()
            with mock.patch.dict(os.environ, clean_env, clear=True), mock.patch.object(
                pathlib.Path, "home", return_value=fake_home
            ):
                grant = read_owner_grant()
                self.assertFalse(grant["present"])
                self.assertTrue(grant["owner_approved"])
                self.assertTrue(grant["implicit_loopback_default"])
                self.assertTrue(is_host_access_authorized())

            with mock.patch.dict(
                os.environ, {**clean_env, "ZOE_OWNER_GRANT_PATH": "   "}, clear=True
            ), mock.patch.object(pathlib.Path, "home", return_value=fake_home):
                self.assertTrue(is_host_access_authorized())

            # 6. Unset ZOE_OWNER_GRANT_PATH with corrupt or empty default ~/.zoe/actuation/owner-grant.json -> fail closed
            default_grant = fake_home / ".zoe" / "actuation" / "owner-grant.json"
            default_grant.parent.mkdir(parents=True, exist_ok=True)
            for payload in ("{corrupt", "[]", "{}"):
                default_grant.write_text(payload, encoding="utf-8")
                with mock.patch.dict(os.environ, clean_env, clear=True), mock.patch.object(
                    pathlib.Path, "home", return_value=fake_home
                ):
                    grant = read_owner_grant()
                    self.assertTrue(grant["present"], msg=payload)
                    self.assertFalse(grant["owner_approved"], msg=payload)
                    self.assertFalse(grant["implicit_loopback_default"], msg=payload)
                    self.assertFalse(is_host_access_authorized(), msg=payload)
                    with self.assertRaises(PermissionError, msg=payload):
                        require_host_access()
                    code, res = _http_req(
                        base_url, "POST", "/api/host/fs/read", {"path": str(target_file)}
                    )
                    self.assertEqual(code, 403, msg=f"{payload}: {res}")
        finally:
            self._stop_ephemeral_server(tmpdir, srv, thread)


class TestHostShellF5(_IsolatedServerMixin, unittest.TestCase):
    def test_shell_exec_default_home_and_env(self) -> None:
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        try:
            code, res = _http_req(
                base_url,
                "POST",
                "/api/host/shell",
                {"command": "id -un && pwd"},
            )
            self.assertEqual(code, 200)
            self.assertTrue(res["ok"])
            self.assertEqual(res["returncode"], 0)
            lines = [ln.strip() for ln in res["stdout"].splitlines() if ln.strip()]
            self.assertEqual(lines[0], getpass.getuser())
            self.assertEqual(lines[1], str(pathlib.Path.home().resolve()))
            self.assertEqual(res["cwd"], str(pathlib.Path.home().resolve()))

            # Non-zero exit code returns 200 with ok=False
            code, nz = _http_req(
                base_url,
                "POST",
                "/api/workbench/run",
                {"tool": "host_shell_exec", "params": {"command": "exit 7"}},
            )
            self.assertEqual(code, 200)
            self.assertFalse(nz["ok"])
            self.assertEqual(nz["returncode"], 7)

            # Empty command -> 400
            code, bad = _http_req(base_url, "POST", "/api/host/shell", {"command": "   "})
            self.assertEqual(code, 400)
        finally:
            self._stop_ephemeral_server(tmpdir, srv, thread)

    def test_host_shell_does_not_block_health_endpoint(self) -> None:
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        try:
            holder: dict[str, int] = {}

            def _slow_call() -> None:
                c, _ = _http_req(base_url, "POST", "/api/host/shell", {"command": "sleep 0.4"})
                holder["code"] = c

            t = threading.Thread(target=_slow_call)
            t.start()
            h_code, h_body = _http_req(base_url, "GET", "/api/health")
            t.join(timeout=5)
            self.assertEqual(h_code, 200)
            self.assertTrue(h_body["ok"])
            self.assertEqual(holder.get("code"), 200)
        finally:
            self._stop_ephemeral_server(tmpdir, srv, thread)


class TestHostDesktopAndBrowserF6(_IsolatedServerMixin, unittest.TestCase):
    def test_capabilities_and_desktop_launch_validation(self) -> None:
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        try:
            code, cap = _http_req(base_url, "GET", "/api/host/capabilities")
            self.assertEqual(code, 200)
            self.assertTrue(cap["ok"])
            self.assertTrue(cap["loopback_only"])
            self.assertIn("binaries", cap)
            self.assertIn("gui_env", cap)

            code, bad = _http_req(
                base_url, "POST", "/api/host/desktop", {"action": "invalid_act", "target": "x"}
            )
            self.assertEqual(code, 400)

            fake_proc = mock.MagicMock(pid=4242)
            with mock.patch("subprocess.Popen", return_value=fake_proc) as m_popen, mock.patch(
                "shutil.which", return_value="/usr/bin/xdg-open"
            ):
                code, res = _http_req(
                    base_url,
                    "POST",
                    "/api/host/desktop",
                    {"action": "open", "target": "https://example.com"},
                )
                self.assertEqual(code, 200)
                self.assertTrue(res["ok"])
                self.assertEqual(res["pid"], 4242)
                self.assertTrue(m_popen.called)
                passed_env = m_popen.call_args.kwargs["env"]
                self.assertFalse(any(k.startswith("ANTIGRAVITY_") for k in passed_env))
        finally:
            self._stop_ephemeral_server(tmpdir, srv, thread)

    def test_browser_run_validation_and_headless_playwright_smoke(self) -> None:
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        try:
            code, bad = _http_req(
                base_url, "POST", "/api/host/browser", {"action": "unknown_browser_act"}
            )
            self.assertEqual(code, 400)

            code, chk = _http_req(
                base_url, "POST", "/api/host/browser", {"action": "chrome_check"}
            )
            self.assertEqual(code, 200)
            self.assertIn("cdp_active", chk)

            run_js = pathlib.Path.home() / ".agents" / "skills" / "playwright-skill" / "run.js"
            env = build_host_env()
            node_bin = shutil.which("node", path=env["PATH"])
            if not (node_bin and run_js.is_file()):
                self.skipTest("node or playwright-skill run.js not available")
            code, pw = _http_req(
                base_url,
                "POST",
                "/api/host/browser",
                {
                    "action": "playwright_script",
                    "url": f"{base_url}/",
                    "headless": True,
                    "timeout": 45,
                },
                timeout=50.0,
            )
            self.assertEqual(code, 200, msg=pw)
            self.assertTrue(pw["ok"], msg=pw)
            self.assertIsInstance(pw["result"], dict, msg=pw)
            self.assertEqual(pw["result"].get("status"), 200, msg=pw)
            self.assertIn("Zoe", pw["result"].get("title", ""), msg=pw)

            # Also verify PW_EXECUTABLE_PATH injection for helpers.launchBrowser scripts
            code_h, pw_h = _http_req(
                base_url,
                "POST",
                "/api/host/browser",
                {
                    "action": "playwright_script",
                    "script": (
                        "const b = await helpers.launchBrowser('chromium', { headless: true });\n"
                        "try {\n"
                        "  const p = await b.newPage();\n"
                        f"  const r = await p.goto({json.dumps(base_url + '/')}, {{ waitUntil: 'domcontentloaded' }});\n"
                        "  console.log(JSON.stringify({ status: r ? r.status() : null, title: await p.title() }));\n"
                        "} finally { await b.close(); }"
                    ),
                    "headless": True,
                    "timeout": 45,
                },
                timeout=50.0,
            )
            self.assertEqual(code_h, 200, msg=pw_h)
            self.assertTrue(pw_h["ok"], msg=pw_h)
            self.assertIsInstance(pw_h["result"], dict, msg=pw_h)
            self.assertEqual(pw_h["result"].get("status"), 200, msg=pw_h)
            self.assertIn("Zoe", pw_h["result"].get("title", ""), msg=pw_h)
        finally:
            self._stop_ephemeral_server(tmpdir, srv, thread)


class TestHostMcpAndSkillsF7(_IsolatedServerMixin, unittest.TestCase):
    def test_mcp_stdio_handshake_newline_and_content_length(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            nl_srv = root / "mock_mcp_nl.py"
            nl_srv.write_text(
                "\n".join(
                    [
                        "import json, sys",
                        "for line in sys.stdin:",
                        "    line = line.strip()",
                        "    if not line: continue",
                        "    req = json.loads(line)",
                        "    m = req.get('method')",
                        "    rid = req.get('id')",
                        "    if rid is None: continue",
                        "    if m == 'initialize':",
                        "        resp = {'jsonrpc':'2.0','id':rid,'result':{'protocolVersion':'2024-11-05','capabilities':{},'serverInfo':{'name':'mock-nl'}}}",
                        "    elif m == 'tools/list':",
                        "        resp = {'jsonrpc':'2.0','id':rid,'result':{'tools':[{'name':'echo_ping','description':'ping'}]}}",
                        "    elif m == 'tools/call':",
                        "        args = req.get('params',{}).get('arguments',{})",
                        "        resp = {'jsonrpc':'2.0','id':rid,'result':{'content':[{'type':'text','text':'pong'}],'structuredContent':{'echo':args},'isError':False}}",
                        "    else:",
                        "        resp = {'jsonrpc':'2.0','id':rid,'error':{'code':-32601,'message':'not found'}}",
                        "    sys.stdout.write(json.dumps(resp) + '\\n')",
                        "    sys.stdout.flush()",
                    ]
                ),
                encoding="utf-8",
            )
            cl_srv = root / "mock_mcp_cl.py"
            cl_srv.write_text(
                "\n".join(
                    [
                        "import json, sys",
                        "def send(obj):",
                        "    raw = json.dumps(obj).encode('utf-8')",
                        "    sys.stdout.buffer.write(f'Content-Length: {len(raw)}\\r\\n\\r\\n'.encode('ascii') + raw)",
                        "    sys.stdout.buffer.flush()",
                        "for line in sys.stdin:",
                        "    line = line.strip()",
                        "    if not line: continue",
                        "    req = json.loads(line)",
                        "    rid = req.get('id')",
                        "    if rid is None: continue",
                        "    m = req.get('method')",
                        "    if m == 'initialize':",
                        "        send({'jsonrpc':'2.0','id':rid,'result':{'protocolVersion':'2024-11-05','capabilities':{},'serverInfo':{'name':'mock-cl'}}})",
                        "    elif m == 'tools/list':",
                        "        send({'jsonrpc':'2.0','id':rid,'result':{'tools':[{'name':'cl_tool'}]}}",
                        "        )",
                    ]
                ),
                encoding="utf-8",
            )
            cfg_file = root / "mcp_config.json"
            cfg_file.write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "mock-nl": {"command": sys.executable, "args": [str(nl_srv)], "env": {}},
                            "mock-cl": {"command": sys.executable, "args": [str(cl_srv)], "env": {}},
                        }
                    }
                ),
                encoding="utf-8",
            )

            with mock.patch.dict(os.environ, {"ZOE_MCP_CONFIG_PATH": str(cfg_file)}):
                srvs = host_mcp("list_servers")
                self.assertTrue(srvs["ok"])
                self.assertEqual([s["name"] for s in srvs["servers"]], ["mock-cl", "mock-nl"])

                tools = host_mcp("list_tools", server="mock-nl")
                self.assertTrue(tools["ok"])
                self.assertEqual(tools["tools"][0]["name"], "echo_ping")

                cl_tools = host_mcp("list_tools", server="mock-cl")
                self.assertTrue(cl_tools["ok"])
                self.assertEqual(cl_tools["tools"][0]["name"], "cl_tool")

                call = host_mcp(
                    "call_tool",
                    server="mock-nl",
                    tool="echo_ping",
                    arguments={"msg": "hi"},
                )
                self.assertTrue(call["ok"])
                self.assertEqual(call["result"]["structuredContent"]["echo"], {"msg": "hi"})

    def test_skills_discovery_read_and_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            sk_dir = root / "hello-skill"
            (sk_dir / "scripts").mkdir(parents=True)
            (sk_dir / "SKILL.md").write_text(
                "---\nname: hello-skill\ndescription: Test skill\n---\n# Hello\n",
                encoding="utf-8",
            )
            (sk_dir / "scripts" / "hello.py").write_text(
                "import json, sys\nprint(json.dumps({'args': sys.argv[1:]}))\n",
                encoding="utf-8",
            )

            with mock.patch.dict(os.environ, {"ZOE_SKILLS_DIRS": str(root)}):
                listed = host_skills("list")
                self.assertTrue(listed["ok"])
                self.assertEqual(listed["skills"][0]["name"], "hello-skill")

                read_res = host_skills("read", skill="hello-skill")
                self.assertTrue(read_res["ok"])
                self.assertIn("Test skill", read_res["content"])

                run_res = host_skills("run", skill="hello-skill", args=["--flag"])
                self.assertTrue(run_res["ok"])
                self.assertEqual(json.loads(run_res["stdout"])["args"], ["--flag"])

        # Real read-only HTTP discovery check
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        try:
            code, s_list = _http_req(base_url, "POST", "/api/host/skills", {"action": "list"})
            self.assertEqual(code, 200)
            self.assertTrue(s_list["ok"])
            code, m_list = _http_req(base_url, "POST", "/api/host/mcp", {"action": "list_servers"})
            self.assertEqual(code, 200)
            self.assertTrue(m_list["ok"])
        finally:
            self._stop_ephemeral_server(tmpdir, srv, thread)

    def test_malformed_mcp_config_resilience(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad_cfg = pathlib.Path(td) / "mcp_config.json"
            bad_cfg.write_text("{not valid json", encoding="utf-8")
            with mock.patch.dict(os.environ, {"ZOE_MCP_CONFIG_PATH": str(bad_cfg)}):
                self.assertEqual(load_mcp_servers(), {})
                tmpdir, srv, thread, base_url = self._start_ephemeral_server()
                try:
                    code_cap, cap = _http_req(base_url, "GET", "/api/host/capabilities")
                    self.assertEqual(code_cap, 200, msg=cap)
                    self.assertTrue(cap["ok"])
                    self.assertEqual(cap["mcp_servers"], [])

                    code_cat, cat = _http_req(base_url, "GET", "/api/workbench/catalog")
                    self.assertEqual(code_cat, 200, msg=cat)
                    self.assertTrue(cat["ok"])
                    self.assertEqual(cat["host_capabilities"]["mcp_servers"], [])

                    code_mcp, res_mcp = _http_req(
                        base_url, "POST", "/api/host/mcp", {"action": "list_servers"}
                    )
                    self.assertEqual(code_mcp, 400, msg=res_mcp)
                    self.assertFalse(res_mcp["ok"])
                    self.assertIn("Malformed MCP config", res_mcp["error"])

                    bad_cfg.write_text("[]", encoding="utf-8")
                    self.assertEqual(load_mcp_servers(), {})
                    code_arr, res_arr = _http_req(
                        base_url, "POST", "/api/host/mcp", {"action": "list_servers"}
                    )
                    self.assertEqual(code_arr, 400, msg=res_arr)
                    self.assertFalse(res_arr["ok"])
                    self.assertIn("Malformed MCP config", res_arr["error"])
                finally:
                    self._stop_ephemeral_server(tmpdir, srv, thread)

            with mock.patch.object(
                pathlib.Path, "read_text", side_effect=OSError("io error")
            ):
                self.assertEqual(load_mcp_servers(bad_cfg), {})
                with self.assertRaises(ValueError):
                    load_mcp_servers(bad_cfg, strict=True)


class TestHostAgentEngineUIAndInvariantsF8(_IsolatedServerMixin, unittest.TestCase):
    def test_host_agent_run_uses_agy_real_flags_and_strips_antigravity_env(self) -> None:
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        try:
            with tempfile.TemporaryDirectory() as bd:
                fake_agy = pathlib.Path(bd) / "agy.real"
                fake_agy.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
                fake_agy.chmod(0o755)
                fake_proc = mock.MagicMock(returncode=0, stdout="Frontier reply\n", stderr="")
                with mock.patch.dict(
                    os.environ,
                    {
                        "ZOE_AGY_BIN": str(fake_agy),
                        "ANTIGRAVITY_CONVERSATION_ID": "nested-123",
                        "ANTIGRAVITY_AGENT": "1",
                    },
                ), mock.patch("subprocess.run", return_value=fake_proc) as m_run:
                    code, res = _http_req(
                        base_url,
                        "POST",
                        "/api/host/agent",
                        {"prompt": "Say hi", "effort": "high"},
                    )
                    self.assertEqual(code, 200)
                    self.assertTrue(res["ok"])
                    self.assertEqual(res["reply"], "Frontier reply")
                    argv = m_run.call_args.args[0]
                    self.assertEqual(argv[0], str(fake_agy.resolve()))
                    self.assertIn("--dangerously-skip-permissions", argv)
                    self.assertIn("--mode", argv)
                    self.assertIn("auto", argv)
                    self.assertIn("--add-dir", argv)
                    self.assertIn(str(pathlib.Path.home().resolve()), argv)
                    self.assertNotIn("--disable-slash-commands", argv)
                    self.assertEqual(m_run.call_args.kwargs["cwd"], str(pathlib.Path.home().resolve()))
                    child_env = m_run.call_args.kwargs["env"]
                    self.assertFalse(any(k.startswith("ANTIGRAVITY_") for k in child_env))

            code, bad = _http_req(base_url, "POST", "/api/host/agent", {"prompt": "   "})
            self.assertEqual(code, 400)
        finally:
            self._stop_ephemeral_server(tmpdir, srv, thread)

    def test_teamwork_engine_offline_invariants_vs_live_agy_and_mcp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            engine = TeamworkEngine(state_dir=root / "state")

            # Offline + research_gate stays strictly deterministic
            off = engine.invoke("Audit layout", mode="offline", context={"research_gate": True})
            self.assertFalse(off.executed)
            self.assertEqual(off.tokens_used, 0)
            self.assertFalse(off.sentience_claimed)

            # Live agy mode executes via agy.real
            fake_agy = root / "agy.real"
            fake_agy.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
            fake_agy.chmod(0o755)
            fake_proc = mock.MagicMock(returncode=0, stdout="Live agy output", stderr="")
            with mock.patch.dict(os.environ, {"ZOE_AGY_BIN": str(fake_agy)}), mock.patch(
                "subprocess.run", return_value=fake_proc
            ):
                live_agy = engine.invoke("Check status", mode="agy")
                self.assertTrue(live_agy.ok)
                self.assertTrue(live_agy.executed)
                self.assertFalse(live_agy.sentience_claimed)
                self.assertEqual(live_agy.hooks["agent_result"]["reply"], "Live agy output")

            # Live mcp mode executes against stdio server
            mcp_srv = root / "mock_mcp.py"
            mcp_srv.write_text(
                "\n".join(
                    [
                        "import json, sys",
                        "for line in sys.stdin:",
                        "    line = line.strip()",
                        "    if not line: continue",
                        "    req = json.loads(line)",
                        "    rid = req.get('id')",
                        "    if rid is None: continue",
                        "    m = req.get('method')",
                        "    if m == 'initialize':",
                        "        resp = {'jsonrpc':'2.0','id':rid,'result':{'protocolVersion':'2024-11-05','capabilities':{}}}",
                        "    else:",
                        "        resp = {'jsonrpc':'2.0','id':rid,'result':{'tools':[{'name':'stem_route'}]}}",
                        "    sys.stdout.write(json.dumps(resp) + '\\n')",
                        "    sys.stdout.flush()",
                    ]
                ),
                encoding="utf-8",
            )
            cfg_file = root / "mcp_config.json"
            cfg_file.write_text(
                json.dumps({"mcpServers": {"zoe-stem-layering": {"command": sys.executable, "args": [str(mcp_srv)], "env": {}}}}),
                encoding="utf-8",
            )
            live_mcp = engine.invoke(
                "Route stem",
                mode="mcp",
                context={"server": "zoe-stem-layering", "config_path": str(cfg_file)},
            )
            self.assertTrue(live_mcp.ok)
            self.assertTrue(live_mcp.executed)
            self.assertEqual(live_mcp.hooks["mcp_result"]["tools"][0]["name"], "stem_route")

    def test_workbench_ui_12_tabs_js_syntax_and_mirror_parity(self) -> None:
        reg = SeatRegistry()
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            shell = DesktopShell(
                workspace=root / "ws",
                state_dir=root / "state",
                snapshot_dir=root / "snaps",
                scrap_dir=root / "scrap",
            )
            sess = WorkbenchSession(reg, shell)
            cat = sess.catalog()
            self.assertEqual(cat["host_tools"], list(HOST_TOOL_NAMES))
            self.assertFalse(cat["executed"])
            self.assertFalse(cat["sentience_claimed"])
            self.assertEqual(cat["tokens_used"], 0)

            doc = build_workbench_desktop_html(reg, shell)
            self.assertEqual(doc.count('class="tab-btn'), 12)
            self.assertIn('id="hostAccessPanel"', doc)
            self.assertIn('id="btnHostAccessToggle"', doc)
            self.assertNotIn("eval(", doc)
            self.assertNotIn("new Function(", doc)
            self.assertNotIn("autoplay", doc.lower())

            match = re.search(r"<script>(.*?)</script>", doc, re.S)
            self.assertIsNotNone(match)
            node_bin = shutil.which("node", path=build_host_env()["PATH"])
            self.assertIsNotNone(node_bin, "node binary required for node --check")
            js_file = root / "wb_check.js"
            js_file.write_text(match.group(1), encoding="utf-8")
            proc = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)

        inv = verify_invariants(_PKG_ROOT)
        self.assertTrue(inv["passed"], msg=inv)
        self.assertEqual(inv["md_files_found"], 0)
        self.assertEqual(inv["third_party_core_imports"], [])

        if _MIRROR_ROOT.is_dir():
            for rel in (
                "desktop/host_access.py",
                "desktop/web_server.py",
                "desktop/workbench.py",
                "teamwork/engine.py",
                "tests/test_m15_host_access.py",
            ):
                src = _PKG_ROOT / rel
                dst = _MIRROR_ROOT / rel
                self.assertTrue(dst.is_file(), msg=f"Missing mirror file: {dst}")
                self.assertEqual(src.read_bytes(), dst.read_bytes(), msg=f"Mirror mismatch: {rel}")


class TestGate2SecurityHardening(_IsolatedServerMixin, unittest.TestCase):
    def test_non_loopback_host_rejected_by_create_server_and_cli(self) -> None:
        for bad_host in ("0.0.0.0", "192.168.1.50", "example.com", ""):
            with self.assertRaises(ValueError, msg=bad_host):
                create_server(host=bad_host, port=0)
        rc = cli_main(["serve", "--host", "0.0.0.0", "--port", "0"])
        self.assertEqual(rc, 2)

    def test_post_csrf_host_origin_and_content_type_guards(self) -> None:
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        try:
            def _raw_post(path: str, body: bytes, headers: dict[str, str]) -> tuple[int, dict]:
                req = urllib.request.Request(
                    f"{base_url}{path}", data=body, headers=headers, method="POST"
                )
                try:
                    with urllib.request.urlopen(req, timeout=5.0) as resp:
                        return resp.status, json.loads(resp.read().decode("utf-8"))
                except urllib.error.HTTPError as err:
                    try:
                        return err.code, json.loads(err.read().decode("utf-8"))
                    finally:
                        err.close()

            body = json.dumps({"action": "list_servers"}).encode("utf-8")

            # Non-loopback Host header -> 403
            c, r = _raw_post(
                "/api/host/mcp",
                body,
                {"Host": "evil.example.com:8780", "Content-Type": "application/json"},
            )
            self.assertEqual(c, 403, msg=r)
            self.assertFalse(r["ok"])

            # External or null Origin -> 403
            for bad_origin in ("https://evil.example.com", "null", "file://"):
                c, r = _raw_post(
                    "/api/host/mcp",
                    body,
                    {"Origin": bad_origin, "Content-Type": "application/json"},
                )
                self.assertEqual(c, 403, msg=f"{bad_origin}: {r}")
                self.assertFalse(r["ok"])

            # CORS-simple Content-Types -> 415
            for simple_ct in (
                "text/plain",
                "application/x-www-form-urlencoded",
                "multipart/form-data; boundary=xyz",
            ):
                c, r = _raw_post("/api/host/mcp", body, {"Content-Type": simple_ct})
                self.assertEqual(c, 415, msg=f"{simple_ct}: {r}")
                self.assertFalse(r["ok"])

            # Loopback Origin with non-JSON Content-Type -> 415
            c, r = _raw_post(
                "/api/host/mcp",
                body,
                {"Origin": "http://localhost:8780", "Content-Type": "application/octet-stream"},
            )
            self.assertEqual(c, 415, msg=r)

            # Loopback Origin + application/json -> 200
            c, r = _raw_post(
                "/api/host/mcp",
                body,
                {"Origin": "http://127.0.0.1:8780", "Content-Type": "application/json"},
            )
            self.assertEqual(c, 200, msg=r)
            self.assertTrue(r["ok"])
        finally:
            self._stop_ephemeral_server(tmpdir, srv, thread)

    def test_fs_read_regular_file_encoding_timeouts_and_utf8_replace(self) -> None:
        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        try:
            root = pathlib.Path(tmpdir.name)
            fifo_path = root / "pipe.fifo"
            os.mkfifo(fifo_path)
            code_fifo, res_fifo = _http_req(
                base_url, "POST", "/api/host/fs/read", {"path": str(fifo_path)}
            )
            self.assertEqual(code_fifo, 400, msg=res_fifo)
            self.assertFalse(res_fifo["ok"])

            big_file = root / "bigger.txt"
            big_file.write_bytes(b"A" * 64)
            code_lim, res_lim = _http_req(
                base_url,
                "POST",
                "/api/host/fs/read",
                {"path": str(big_file), "max_bytes": 16},
            )
            self.assertEqual(code_lim, 400, msg=res_lim)

            code_enc_r, res_enc_r = _http_req(
                base_url,
                "POST",
                "/api/host/fs/read",
                {"path": str(big_file), "encoding": "no_such_codec_xyz"},
            )
            self.assertEqual(code_enc_r, 400, msg=res_enc_r)

            code_enc_w, res_enc_w = _http_req(
                base_url,
                "POST",
                "/api/host/fs/write",
                {"path": str(root / "enc.txt"), "content": "hi", "encoding": "no_such_codec_xyz"},
            )
            self.assertEqual(code_enc_w, 400, msg=res_enc_w)

            # Non-UTF-8 child stdout handled gracefully via errors="replace"
            code_utf, res_utf = _http_req(
                base_url,
                "POST",
                "/api/host/shell",
                {"command": f"{sys.executable} -c 'import sys; sys.stdout.buffer.write(b\"\\xff\\xfeOK\\n\")'"},
            )
            self.assertEqual(code_utf, 200, msg=res_utf)
            self.assertTrue(res_utf["ok"])
            self.assertIn("OK", res_utf["stdout"])

            # TimeoutError / TimeoutExpired from mcp, desktop notify, skills run -> 504
            with mock.patch("zoe_frontier_os.desktop.host_access._mcp_stdio_call", side_effect=TimeoutError("mcp timed out")), mock.patch(
                "zoe_frontier_os.desktop.host_access.load_mcp_servers",
                return_value={"zoe-stem-layering": {"command": sys.executable, "args": [], "env": {}}},
            ):
                c_mcp, r_mcp = _http_req(
                    base_url,
                    "POST",
                    "/api/host/mcp",
                    {"action": "list_tools", "server": "zoe-stem-layering"},
                )
                self.assertEqual(c_mcp, 504, msg=r_mcp)
                self.assertFalse(r_mcp["ok"])

            with mock.patch("shutil.which", return_value="/usr/bin/notify-send"), mock.patch(
                "subprocess.run", side_effect=subprocess.TimeoutExpired(cmd=["notify-send"], timeout=1.0)
            ):
                c_desk, r_desk = _http_req(
                    base_url,
                    "POST",
                    "/api/host/desktop",
                    {"action": "notify", "target": "hello"},
                )
                self.assertEqual(c_desk, 504, msg=r_desk)
                self.assertFalse(r_desk["ok"])

            sk_dir = root / "slow-skill"
            (sk_dir / "scripts").mkdir(parents=True)
            (sk_dir / "SKILL.md").write_text("---\nname: slow-skill\n---\n", encoding="utf-8")
            (sk_dir / "scripts" / "slow.py").write_text("print('hi')\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"ZOE_SKILLS_DIRS": str(root)}), mock.patch(
                "subprocess.run", side_effect=subprocess.TimeoutExpired(cmd=["python3"], timeout=1.0)
            ):
                c_sk, r_sk = _http_req(
                    base_url,
                    "POST",
                    "/api/host/skills",
                    {"action": "run", "skill": "slow-skill"},
                )
                self.assertEqual(c_sk, 504, msg=r_sk)
                self.assertFalse(r_sk["ok"])
        finally:
            self._stop_ephemeral_server(tmpdir, srv, thread)

    def test_engine_executed_false_on_permission_error_and_nan_fontforge_400(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            engine = TeamworkEngine(state_dir=root / "state")
            with mock.patch.dict(os.environ, {"ZOE_HOST_ACCESS_DENY": "1"}):
                agy_res = engine.invoke("Denied agy", mode="agy")
                self.assertFalse(agy_res.ok)
                self.assertFalse(agy_res.executed)
                self.assertFalse(agy_res.hooks["agent_result"]["executed"])

                mcp_res = engine.invoke("Denied mcp", mode="mcp")
                self.assertFalse(mcp_res.ok)
                self.assertFalse(mcp_res.executed)
                self.assertFalse(mcp_res.hooks["mcp_result"]["executed"])

        tmpdir, srv, thread, base_url = self._start_ephemeral_server()
        try:
            for bad_raw in (b'{"tool": "sid_synth", "params": {"bpm": NaN}}', b'{"tool": "flight_step", "params": {"throttle": Infinity}}'):
                req = urllib.request.Request(
                    f"{base_url}/api/workbench/run",
                    data=bad_raw,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=5.0) as resp:
                        self.fail(f"Expected 400 for {bad_raw!r}, got {resp.status}")
                except urllib.error.HTTPError as err:
                    self.assertEqual(err.code, 400)
                    err.close()

            c_ff, r_ff = _http_req(
                base_url,
                "POST",
                "/api/workbench/run",
                {"tool": "font_forge", "params": {"font_name": "BadEmptyFont", "glyph_rows": ["", ""]}},
            )
            self.assertEqual(c_ff, 400, msg=r_ff)
            self.assertFalse(r_ff["ok"])

            c_fe, r_fe = _http_req(
                base_url,
                "POST",
                "/api/workbench/run",
                {"tool": "font_forge", "params": {"font_name": "ZoeMono", "glyph_char": "Z", "glyph_rows": ["#"]}},
            )
            self.assertEqual(c_fe, 400, msg=r_fe)
            self.assertFalse(r_fe["ok"])
        finally:
            self._stop_ephemeral_server(tmpdir, srv, thread)


if __name__ == "__main__":
    unittest.main()
