"""Unit & integration tests for Milestone M2 (Teamwork 9-Seat/Petal Engine & Desktop Shell)."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from zoe_frontier_os.core.dri_os import iff_decode
from zoe_frontier_os.desktop.desktop_shell import (
    STATIONERY_PADS,
    DesktopShell,
    HyperCardStack,
)
from zoe_frontier_os.desktop.tk_desktop import TkGemDesktop
from zoe_frontier_os.desktop.web_server import create_server
from zoe_frontier_os.teamwork.engine import TEAMWORK_PHASES, TeamworkEngine
from zoe_frontier_os.teamwork.seats import CANONICAL_COORDS, CANONICAL_NINE, SeatRegistry


class _IsolatedEnvMixin:
    """Provides a hermetic temporary environment for each test case."""

    def setUp(self) -> None:
        super().setUp()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmpdir.name)
        self._env_backup = os.environ.copy()
        overrides = {
            "HOME": str(self.tmp / "home"),
            "HONEYCOMB_CONFIG_DIR": str(self.tmp / "config"),
            "HONEYCOMB_REGISTRY_PATH": str(self.tmp / "config" / "honeycomb_rooms.json"),
            "HONEYCOMB_ROUNDTABLES_DIR": str(self.tmp / "roundtables"),
            "ZOE_FRONTIER_HOME": str(self.tmp / "workspace"),
            "ZOE_FRONTIER_STATE_DIR": str(self.tmp / "state"),
            "ZOE_FRONTIER_SCRAP_DIR": str(self.tmp / "scrap"),
            "ZOE_FRONTIER_SNAPSHOT_DIR": str(self.tmp / "snapshots"),
            "NO_COLOR": "1",
            "TERM": "dumb",
        }
        for key, val in overrides.items():
            pathlib.Path(val).parent.mkdir(parents=True, exist_ok=True)
            if key != "HONEYCOMB_REGISTRY_PATH" and key not in ("NO_COLOR", "TERM"):
                pathlib.Path(val).mkdir(parents=True, exist_ok=True)
            os.environ[key] = val

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._env_backup)
        self._tmpdir.cleanup()
        super().tearDown()


class TestSeatRegistry(_IsolatedEnvMixin, unittest.TestCase):
    def test_canonical_nine_exact_coords(self) -> None:
        self.assertEqual(len(CANONICAL_NINE), 9)
        reg = SeatRegistry()
        coords = {s.name: (s.q, s.r) for s in reg.list_seats(include_petals=False)}
        self.assertEqual(coords, CANONICAL_COORDS)

    def test_unlimited_petals_add_remove_and_validations(self) -> None:
        reg = SeatRegistry()
        for i in range(6):
            p = reg.add_petal(f"petal_{i}", 3 + i, -1, "#ff99cc", "specialist", f"dom_{i}")
            self.assertTrue(p.is_petal)
        self.assertEqual(len(reg.list_seats(include_petals=False)), 9)
        self.assertEqual(len(reg.list_seats(include_petals=True)), 15)

        with self.assertRaises(ValueError):
            reg.add_petal("zoe", 5, 5, "#ffffff", "dup")
        with self.assertRaises(ValueError):
            reg.add_petal("petal_0", 9, 9, "#ffffff", "dup")
        with self.assertRaises(ValueError):
            reg.add_petal("clash", 0, -1, "#123456", "clash")
        with self.assertRaises(ValueError):
            reg.add_petal("   ", 10, 10, "#112233", "blank")
        with self.assertRaises(TypeError):
            reg.add_petal("badq", 1.5, 2, "#112233", "bad")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            reg.add_petal("boolq", True, 2, "#112233", "bad")  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            reg.remove_petal("zoe")
        self.assertTrue(reg.remove_petal("petal_0"))
        self.assertFalse(reg.has_seat("petal_0"))

    def test_hex_distance_bfs_shortest_path_and_cube_path(self) -> None:
        reg = SeatRegistry()
        self.assertEqual(reg.hex_distance("zoe", "zoe"), 0)
        self.assertEqual(reg.hex_distance("zoe", "gemma"), 1)
        self.assertEqual(reg.hex_distance("mono", "flora"), 4)
        self.assertEqual(reg.hex_shortest_path("zoe", "zoe"), ["zoe"])

        path = reg.hex_shortest_path("mono", "flora")
        self.assertEqual(path[0], "mono")
        self.assertEqual(path[-1], "flora")
        for a, b in zip(path, path[1:]):
            self.assertEqual(reg.hex_distance(a, b), 1)

        # Disconnected extra petal returns [] for BFS seat-graph shortest path,
        # while hex_cube_path yields raw axial grid coordinates.
        reg.add_petal("island", 5, 5, "#99ddff", "remote", "space")
        self.assertEqual(reg.hex_shortest_path("zoe", "island"), [])
        cube = reg.hex_cube_path("zoe", "island")
        self.assertEqual(cube[0], (0, 0))
        self.assertEqual(cube[-1], (5, 5))
        self.assertEqual(len(cube), reg.hex_distance("zoe", "island") + 1)

        with self.assertRaises(KeyError):
            reg.hex_distance("zoe", "missing")
        with self.assertRaises(KeyError):
            reg.hex_shortest_path("missing", "zoe")

    def test_corrupt_registry_fallback_and_roundtable_capsules_no_md(self) -> None:
        reg_path = pathlib.Path(os.environ["HONEYCOMB_REGISTRY_PATH"])
        reg_path.write_text("{corrupt json", encoding="utf-8")

        reg = SeatRegistry()
        self.assertEqual(len(reg.list_seats(False)), 9)
        reg.add_petal("aurora", 2, 0, "#ff99cc", "poet", "verse")
        synced = pathlib.Path(reg.sync_to_honeycomb())
        self.assertTrue(synced.exists())

        reg2 = SeatRegistry()
        self.assertTrue(reg2.has_seat("aurora"))

        rt = reg2.create_roundtable(
            "sprint_01",
            ["zoe", "gemma", "aurora"],
            theme="VDI + Verse",
            active_files={"zoe": ["/w/a/file.py"], "gemma": ["/w/a/other.py", "/w/a/file.py"]},
        )
        self.assertIn("/w/a/file.py", rt["overlaps"]["exact_overlap"])
        self.assertIn("/w/a", rt["overlaps"]["ancestry_overlap"])

        rt_dir = pathlib.Path(os.environ["HONEYCOMB_ROUNDTABLES_DIR"])
        self.assertEqual(list(rt_dir.glob("*.md")), [])
        self.assertTrue((rt_dir / "sprint_01.json").exists())
        iff_blob = (rt_dir / "sprint_01.iff").read_bytes()
        form_type, chunks = iff_decode(iff_blob)
        self.assertEqual(form_type, "ZRTB")
        self.assertTrue(any(cid == "BODY" for cid, _ in chunks))

    def test_slug_sanitization_roundtable_attach_detach_and_remove_petal_strip(self) -> None:
        reg = SeatRegistry()
        with self.assertRaises(ValueError):
            reg.remove_petal(" zoe ")

        reg.add_petal("aurora", 2, 0, "#ff99cc", "poet", "verse")
        self.assertTrue(reg.remove_petal(" aurora "))
        self.assertFalse(reg.has_seat("aurora"))

        rt = reg.create_roundtable("sprint/01", ["zoe", "gemma"])
        self.assertEqual(rt["slug"], "sprint_01")
        attached = reg.attach_petal("sprint/01", "tosi", summary="joined")
        self.assertIn("tosi", attached["active_seats"])
        detached = reg.detach_petal("sprint/01", "gemma", decision="check")
        self.assertNotIn("gemma", detached["active_seats"])
        self.assertIn("tosi", detached["active_seats"])

        rt_dir = pathlib.Path(os.environ["HONEYCOMB_ROUNDTABLES_DIR"])
        self.assertTrue((rt_dir / "sprint_01.json").exists())
        self.assertTrue((rt_dir / "sprint_01.iff").exists())

        for bad_slug in ("", "   ", "..", "../..", "/"):
            with self.assertRaises(ValueError):
                reg.create_roundtable(bad_slug, ["zoe"])
            with self.assertRaises(ValueError):
                reg.attach_petal(bad_slug, "zoe")
            with self.assertRaises(ValueError):
                reg.detach_petal(bad_slug, "zoe")


class TestTeamworkEngine(_IsolatedEnvMixin, unittest.TestCase):
    def test_invoke_phases_all_seats_and_epistemic_invariants(self) -> None:
        reg = SeatRegistry()
        reg.add_petal("lyra", 0, 2, "#88ddff", "music", "sid")
        engine = TeamworkEngine(registry=reg)

        all_names = [s.name for s in reg.list_seats(True)]
        res = engine.invoke(
            "/teamwork/teamwork Compose Frontier showcase",
            seats=all_names,
            mode="offline",
            context={"research_gate": True},
        )
        self.assertTrue(res.ok)
        self.assertEqual(res.participants, all_names)
        self.assertEqual([p["phase"] for p in res.phases], list(TEAMWORK_PHASES))
        self.assertFalse(res.sentience_claimed)
        self.assertEqual(res.tokens_used, 0)
        self.assertFalse(res.executed)
        for art in res.artifacts:
            self.assertFalse(art["path"].endswith(".md"))
            self.assertTrue(pathlib.Path(art["path"]).exists())

    def test_deterministic_default_selection_and_validation_errors(self) -> None:
        engine = TeamworkEngine()
        r1 = engine.invoke("Plan GEM VDI chart", mode="offline")
        r2 = engine.invoke("/teamwork/teamwork Plan GEM VDI chart", mode="offline")
        self.assertEqual(r1.participants, r2.participants)

        for bad_prompt in ("", "   ", "/teamwork/teamwork", "/teamwork/teamwork   "):
            with self.assertRaises(ValueError):
                engine.invoke(bad_prompt, mode="offline")
        with self.assertRaises(ValueError):
            engine.invoke("Valid goal", seats=[], mode="offline")
        with self.assertRaises(ValueError):
            engine.invoke("Valid goal", seats=["zoe", "unknown_sister"], mode="offline")
        with self.assertRaises(ValueError):
            engine.invoke("Valid goal", mode="bogus_mode")

    def test_extract_goal_tabs_newlines_and_persisted_executed_flag(self) -> None:
        engine = TeamworkEngine()
        res_tab = engine.invoke("/teamwork/teamwork\tTabbed goal", mode="offline")
        self.assertEqual(res_tab.goal, "Tabbed goal")
        res_nl = engine.invoke("/teamwork\nNewline goal", mode="offline")
        self.assertEqual(res_nl.goal, "Newline goal")

        json_art = next(a for a in res_tab.artifacts if a["kind"] == "teamwork_capsule_json")
        payload = json.loads(pathlib.Path(json_art["path"]).read_text(encoding="utf-8"))
        self.assertFalse(payload["executed"])
        self.assertFalse(res_tab.executed)


class TestDesktopShellAndHyperCard(_IsolatedEnvMixin, unittest.TestCase):
    def test_gem_spatial_dirs_clipboard_configure_app_and_desktop_inf(self) -> None:
        shell = DesktopShell()
        shell.create_folder("docs")
        shell.create_folder("alpha")
        shell.create_file("zeta.txt", "hello")
        shell.create_file("beta.txt", "world")
        listing = shell.list_directory("")
        self.assertEqual(listing[0]["name"], "New Folder")
        self.assertTrue(listing[0]["is_sentinel"])
        names = [e["name"] for e in listing[1:]]
        self.assertEqual(names[:2], ["alpha", "docs"])

        shell.clipboard_write(".TXT", b"clip-payload")
        self.assertEqual(shell.clipboard_read(".TXT"), b"clip-payload")

        shell.configure_app(".wch", "wordchart")
        inf_path = self.tmp / "DESKTOP.INF"
        shell.save_desktop_inf(inf_path)
        self.assertIn("#G", inf_path.read_text(encoding="utf-8"))

        shell2 = DesktopShell()
        self.assertTrue(shell2.load_desktop_inf(inf_path))
        self.assertEqual(shell2.get_app_for_extension(".wch"), "wordchart")

        # Corrupt / missing fallback
        self.assertFalse(shell2.load_desktop_inf(self.tmp / "MISSING.INF"))
        bad_inf = self.tmp / "BAD.INF"
        bad_inf.write_bytes(b"#corrupt\x00binary")
        self.assertFalse(shell2.load_desktop_inf(bad_inf))

    def test_gem_output_queue_and_non_destructive_remove(self) -> None:
        shell = DesktopShell()
        disk_file = self.tmp / "chart.gem"
        disk_file.write_bytes(b"GEM")
        shell.output_add(str(disk_file))
        shell.output_duplicate(0)
        self.assertEqual(shell.output_queue_status()["count"], 2)
        shell.output_set_copies(3)
        shell.output_select_device("Printer")
        shell.output_remove(0)
        self.assertTrue(disk_file.exists())
        lis_path = self.tmp / "batch.lis"
        shell.output_save_lis(lis_path)
        res = shell.output_start()
        self.assertTrue(res["started"])
        self.assertEqual(res["processed"], 1)

        with self.assertRaises(ValueError):
            shell.output_set_copies(0)
        with self.assertRaises(ValueError):
            shell.output_set_copies(100)
        with self.assertRaises(ValueError):
            shell.output_select_device("FaxModem")

    def test_lisa_stationery_immutability_undo_snapshots_and_bfs(self) -> None:
        shell = DesktopShell()
        self.assertFalse(shell.global_undo())
        with self.assertRaises(KeyError):
            shell.restore_snapshot("missing_snap")

        master_before = json.dumps(STATIONERY_PADS, sort_keys=True)
        d1 = shell.tear_off_stationery("wordchart_pad", title="Draft1")
        d2 = shell.tear_off_stationery("wordchart_pad", title="Draft2")
        self.assertNotEqual(d1["doc_id"], d2["doc_id"])

        snap = shell.create_snapshot("s1")
        shell.update_doc(d1["doc_id"], {"title": "Edited", "content": {"mutated": True}})
        self.assertEqual(shell.get_doc(d1["doc_id"])["title"], "Edited")
        self.assertTrue(shell.global_undo())
        self.assertEqual(shell.get_doc(d1["doc_id"])["title"], "Draft1")

        shell.set_aside(d1["doc_id"])
        self.assertEqual(shell.get_doc_state(d1["doc_id"]), "set_aside")
        shell.put_away(d2["doc_id"])
        self.assertEqual(shell.get_doc_state(d2["doc_id"]), "put_away")
        shell.restore_snapshot(snap)
        self.assertEqual(shell.get_doc_state(d1["doc_id"]), "open")
        self.assertEqual(json.dumps(STATIONERY_PADS, sort_keys=True), master_before)

        shell.index_bfs_doc("chart1.grf", {"seat": "gemma", "era": "gem", "score": 9})
        shell.index_bfs_doc("lisa.wch", {"seat": "tosi", "era": "lisa", "score": 5})
        hits = shell.bfs_query("seat == 'gemma' AND score >= 8")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["doc_name"], "chart1.grf")
        self.assertEqual(len(shell.bfs_query("doc_name contains 'chart1'")), 1)
        self.assertEqual(shell.bfs_query("seat == 'nobody'"), [])
        with self.assertRaises(ValueError):
            shell.bfs_query("INVALID === SYNTAX (((")
        with self.assertRaises(ValueError):
            shell.bfs_query("__import__('os').system('echo nope')")

    def test_trash_root_guard_snapshot_sanitization_transactional_inf_and_bfs_edge_cases(self) -> None:
        shell = DesktopShell()
        shell.create_file("keep.txt", "important")

        for root_ref in ("", ".", "   ", "C:\\"):
            with self.assertRaises(ValueError):
                shell.trash_item(root_ref)
            self.assertTrue(shell.workspace.exists())
            self.assertTrue((shell.workspace / "keep.txt").exists())

        # Snapshot name with slashes / traversal safely sanitized and restorable
        d1 = shell.tear_off_stationery("note_pad", title="Snap Note")
        snap_id = shell.create_snapshot("a/b")
        self.assertNotIn("/", snap_id)
        shell.update_doc(d1["doc_id"], {"title": "Mutated"})
        shell2 = DesktopShell()
        restored = shell2.restore_snapshot(snap_id)
        self.assertEqual(restored["snap_id"], snap_id)
        self.assertEqual(shell2.get_doc(d1["doc_id"])["title"], "Snap Note")
        with self.assertRaises(ValueError):
            shell.create_snapshot("..")
        with self.assertRaises(ValueError):
            shell.restore_snapshot("../outside")

        # Heterogeneous BFS comparisons, ~= operator, and unary op safety
        shell.index_bfs_doc("num.grf", {"title": "GEM VDI Chart", "score": 9, "tag": "ok"})
        shell.index_bfs_doc("str.grf", {"title": "Literal a ~= b", "score": "high", "tag": "bad"})
        hits_num = shell.bfs_query("score >= 8")
        self.assertEqual([h["doc_name"] for h in hits_num], ["num.grf"])
        self.assertEqual(
            [h["doc_name"] for h in shell.bfs_query("title ~= 'vdi'")],
            ["num.grf"],
        )
        self.assertEqual(
            [h["doc_name"] for h in shell.bfs_query("title ~= 'gem*'")],
            ["num.grf"],
        )
        self.assertEqual(
            [h["doc_name"] for h in shell.bfs_query("title == 'Literal a ~= b'")],
            ["str.grf"],
        )
        with self.assertRaises(ValueError):
            shell.bfs_query("-'abc'")
        with self.assertRaises(ValueError):
            shell.bfs_query("-tag == 1")
        with self.assertRaises(ValueError):
            shell.bfs_query("+'abc'")

        # Transactional load_desktop_inf leaves existing prefs & bindings untouched on error
        shell.set_preferences(confirm_deletes=True, double_click_speed=4)
        shell.configure_app(".xyz", "custom_xyz")
        corrupt_inf = self.tmp / "PARTIAL_BAD.INF"
        corrupt_inf.write_text(
            "#E0001\n#G 08 FF   NEWAPP.APP@ *.new@ |raw=newapp|\n#EZZZZ\n",
            encoding="utf-8",
        )
        self.assertFalse(shell.load_desktop_inf(corrupt_inf))
        self.assertTrue(shell.preferences.confirm_deletes)
        self.assertEqual(shell.preferences.double_click_speed, 4)
        self.assertIsNone(shell.get_app_for_extension(".new"))
        self.assertEqual(shell.get_app_for_extension(".xyz"), "custom_xyz")

    def test_hypercard_stack_navigation_and_hypertalk(self) -> None:
        stack = HyperCardStack(
            cards=[
                {"id": "c1", "title": "One", "script": "on mouseUp\n  go next\n  put 'ok' into field status\n  answer 'Done'\nend mouseUp"},
                {"id": "c2", "title": "Two"},
            ]
        )
        stack.prev_card()
        self.assertEqual(stack.current_card()["id"], "c1")
        out = stack.run_handler("mouseUp")
        self.assertEqual(out["card"]["id"], "c2")
        self.assertEqual(out["card"]["fields"]["status"], "ok")
        self.assertEqual(out["answers"], ["Done"])
        stack.next_card()
        self.assertEqual(stack.current_card()["id"], "c2")
        with self.assertRaises(KeyError):
            stack.go_to_card("no_such_card")


class TestHTTPCLIAndTkDesktop(_IsolatedEnvMixin, unittest.TestCase):
    def test_http_server_routes_errors_and_cli_parity(self) -> None:
        srv = create_server(host="127.0.0.1", port=0)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urllib.request.urlopen(f"{base}/") as r:
                self.assertEqual(r.status, 200)
                html_text = r.read().decode("utf-8").lower()
                for seat in CANONICAL_COORDS:
                    self.assertIn(seat, html_text)

            with urllib.request.urlopen(f"{base}/api/health") as r:
                health = json.loads(r.read().decode("utf-8"))
                self.assertTrue(health["ok"])
                self.assertFalse(health["sentience_claimed"])

            with urllib.request.urlopen(f"{base}/api/seats") as r:
                seats = json.loads(r.read().decode("utf-8"))
                self.assertGreaterEqual(len(seats), 9)

            with urllib.request.urlopen(f"{base}/api/docs?q=GEM") as r:
                docs = json.loads(r.read().decode("utf-8"))
                self.assertGreaterEqual(len(docs), 1)

            prompt = "/teamwork/teamwork Check HTTP parity"
            req = urllib.request.Request(
                f"{base}/api/teamwork/invoke",
                data=json.dumps({"prompt": prompt, "mode": "offline"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as r:
                http_tw = json.loads(r.read().decode("utf-8"))

            cli_proc = subprocess.run(
                ["/usr/bin/python3", str(pathlib.Path(__file__).resolve().parents[2] / "zoe-frontier"), "teamwork", prompt, "--json"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(cli_proc.returncode, 0, cli_proc.stderr)
            cli_tw = json.loads(cli_proc.stdout)
            self.assertEqual(set(cli_tw["participants"]), set(http_tw["participants"]))

            # 404 unknown route
            with self.assertRaises(urllib.error.HTTPError) as ctx404:
                urllib.request.urlopen(f"{base}/api/unknown_route")
            self.assertEqual(ctx404.exception.code, 404)
            ctx404.exception.close()

            # 400 malformed JSON
            bad_req = urllib.request.Request(
                f"{base}/api/teamwork/invoke",
                data=b"{bad json",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx400:
                urllib.request.urlopen(bad_req)
            self.assertEqual(ctx400.exception.code, 400)
            ctx400.exception.close()

            # 413 oversized payload + server still healthy
            big_req = urllib.request.Request(
                f"{base}/api/teamwork/invoke",
                data=b'{"prompt":"' + b"x" * (2 * 1024 * 1024) + b'"}',
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx413:
                urllib.request.urlopen(big_req)
            self.assertEqual(ctx413.exception.code, 413)
            ctx413.exception.close()

            with urllib.request.urlopen(f"{base}/api/health") as r:
                self.assertEqual(r.status, 200)
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=3)

    def test_cli_help_docs_and_unknown_subcommand(self) -> None:
        res_help = subprocess.run(
            ["/usr/bin/python3", str(pathlib.Path(__file__).resolve().parents[2] / "zoe-frontier"), "--help"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(res_help.returncode, 0)
        self.assertIn("teamwork", res_help.stdout.lower())
        self.assertNotIn("\x1b", res_help.stdout + res_help.stderr)

        res_bad = subprocess.run(
            ["/usr/bin/python3", str(pathlib.Path(__file__).resolve().parents[2] / "zoe-frontier"), "bogus_cmd"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertNotEqual(res_bad.returncode, 0)
        self.assertNotIn("Traceback", res_bad.stderr)

    def test_tk_desktop_headless_smoke(self) -> None:
        app = TkGemDesktop(headless=True)
        try:
            info = app.launch(mainloop=False)
            self.assertTrue(info["ok"])
            self.assertTrue(info["headless"])
            self.assertGreaterEqual(info["seats_rendered"], 9)
            self.assertEqual(len(info["ppm_sha256"]), 64)
        finally:
            app.close()

    def test_cli_petal_add_persists_by_default_and_no_sync_skips(self) -> None:
        add_proc = subprocess.run(
            [
                "/usr/bin/python3",
                str(pathlib.Path(__file__).resolve().parents[2] / "zoe-frontier"),
                "petal",
                "add",
                "nova",
                "2",
                "0",
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(add_proc.returncode, 0, add_proc.stderr)

        nosync_proc = subprocess.run(
            [
                "/usr/bin/python3",
                str(pathlib.Path(__file__).resolve().parents[2] / "zoe-frontier"),
                "petal",
                "add",
                "ephemeral",
                "3",
                "0",
                "--no-sync",
                "--json",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(nosync_proc.returncode, 0, nosync_proc.stderr)

        seats_proc = subprocess.run(
            ["/usr/bin/python3", str(pathlib.Path(__file__).resolve().parents[2] / "zoe-frontier"), "seats", "--json"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(seats_proc.returncode, 0, seats_proc.stderr)
        names = {s["name"] for s in json.loads(seats_proc.stdout)}
        self.assertIn("nova", names)
        self.assertNotIn("ephemeral", names)

    def test_http_server_concurrent_mutations_thread_safety(self) -> None:
        srv = create_server(host="127.0.0.1", port=0)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        errors: list[str] = []
        try:
            base = f"http://127.0.0.1:{port}"

            def worker(idx: int) -> None:
                try:
                    petal_req = urllib.request.Request(
                        f"{base}/api/seats/petal",
                        data=json.dumps(
                            {
                                "name": f"concurrent_{idx}",
                                "q": 10 + idx,
                                "r": 0,
                                "color": "#ff99cc",
                                "role": "specialist",
                            }
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(petal_req, timeout=10) as r:
                        self.assertEqual(r.status, 200)

                    desk_req = urllib.request.Request(
                        f"{base}/api/desktop/action",
                        data=json.dumps(
                            {"action": "tear_off", "pad_name": "note_pad", "title": f"Doc {idx}"}
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(desk_req, timeout=10) as r:
                        self.assertEqual(r.status, 200)

                    tw_req = urllib.request.Request(
                        f"{base}/api/teamwork/invoke",
                        data=json.dumps(
                            {"prompt": f"/teamwork/teamwork Concurrent task {idx}", "mode": "offline"}
                        ).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(tw_req, timeout=10) as r:
                        data = json.loads(r.read().decode("utf-8"))
                        self.assertTrue(data["ok"])
                        self.assertFalse(data["executed"])
                except Exception as exc:
                    errors.append(f"worker {idx}: {type(exc).__name__}: {exc}")

            workers = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
            for w in workers:
                w.start()
            for w in workers:
                w.join(timeout=15)

            self.assertEqual(errors, [])
            with urllib.request.urlopen(f"{base}/api/seats", timeout=10) as r:
                seats = json.loads(r.read().decode("utf-8"))
                self.assertEqual(len(seats), 9 + 8)
            with urllib.request.urlopen(f"{base}/api/desktop/state", timeout=10) as r:
                state = json.loads(r.read().decode("utf-8"))
                self.assertEqual(state["total_docs"], 8)
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
