"""Deterministic Phase 2 Tier 5 regression tests for M2 studio engines & M3 workbench/HTTP."""

from __future__ import annotations

import http.client
import json
import os
import pathlib
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from zoe_frontier_os.desktop.desktop_shell import DesktopShell
from zoe_frontier_os.desktop.web_server import create_server
from zoe_frontier_os.desktop.workbench import WorkbenchSession
from zoe_frontier_os.studio.music_maker import MultiTrackSIDComposer, SIDEngine, freq_to_sid_reg
from zoe_frontier_os.studio.retro_langs import BasicInterpreter, ForthVM
from zoe_frontier_os.studio.turtle_graphics import TurtleEngine
from zoe_frontier_os.teamwork.seats import SeatRegistry


class _IsolatedEnvMixin:
    """Hermetic temporary environment so live user config is never touched."""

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
            if key not in ("HONEYCOMB_REGISTRY_PATH", "NO_COLOR", "TERM"):
                pathlib.Path(val).mkdir(parents=True, exist_ok=True)
            os.environ[key] = val

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._env_backup)
        self._tmpdir.cleanup()
        super().tearDown()


def _make_session(tmp: pathlib.Path) -> WorkbenchSession:
    reg = SeatRegistry(registry_path=str(tmp / "config" / "honeycomb_rooms.json"))
    shell = DesktopShell(
        workspace=str(tmp / "workspace"),
        state_dir=str(tmp / "state"),
        scrap_dir=str(tmp / "scrap"),
        snapshot_dir=str(tmp / "snapshots"),
    )
    return WorkbenchSession(reg, shell)


def _strict_parse_json(raw_text: str) -> dict:
    def _reject_nonfinite(tok: str) -> None:
        raise ValueError(f"Non-RFC8259 JSON token {tok!r} in response")

    return json.loads(raw_text, parse_constant=_reject_nonfinite)


def _http_post_raw(url: str, payload: dict) -> tuple[int, str, dict]:
    data = json.dumps(payload, allow_nan=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15.0) as resp:
            raw_text = resp.read().decode("utf-8")
            return resp.status, raw_text, _strict_parse_json(raw_text)
    except urllib.error.HTTPError as exc:
        raw_text = exc.read().decode("utf-8")
        return exc.code, raw_text, _strict_parse_json(raw_text)


class TestTurtleGraphicsAdversarialM9(_IsolatedEnvMixin, unittest.TestCase):
    def test_power_overflow_domain_huge_int_and_nonfinite_guards(self) -> None:
        for prog in (
            "PRINT POWER 10 1000",
            "PRINT POWER -1 0.5",
            "FD " + ("9" * 5000),
            "PRINT (POWER 10 308) * 10",
            "PRINT (POWER 10 308) + (POWER 10 308)",
            "PRINT QUOTIENT 1 1e-308",
            "SETH 90 SETXY (POWER 10 308) 0 FD (POWER 10 308)",
            'SETPENCOLOR "nan"',
            'SETPENCOLOR "inf"',
        ):
            t = TurtleEngine(160, 120)
            res = t.run(prog)
            self.assertFalse(res["ok"], f"Expected failure for {prog[:40]!r}, got {res}")
            self.assertTrue(res["error"])
            dumped = json.dumps(res, allow_nan=False)
            self.assertTrue(dumped)
            png = t.to_png_bytes()
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_huge_finite_label_renders_safely_at_upscaled_vdi(self) -> None:
        t = TurtleEngine(160, 120)
        res = t.run('SETH 90 SETXY (POWER 10 308) 0 LABEL "HI')
        self.assertTrue(res["ok"], res["error"])
        json.dumps(res, allow_nan=False)
        # Upscaled width/height causes cx + 1e308 * scale to exceed float64; render_vdi must skip safely.
        png = t.to_png_bytes(width=960, height=720)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))


class TestRetroLangsAdversarialM9(_IsolatedEnvMixin, unittest.TestCase):
    def test_forth_big_int_guards_and_return_stack_scoping(self) -> None:
        for bad_src in (
            "1" + ("0" * 5000) + " .",
            "2 15 0 DO DUP * LOOP",
            "2 15 0 DO DUP * LOOP .",
            "1 14005 0 DO 2* LOOP",
        ):
            vm = ForthVM()
            res = vm.eval(bad_src)
            self.assertFalse(res["ok"], f"Expected ForthError for {bad_src[:40]!r}")
            self.assertTrue(res["error"])
            json.dumps(res, allow_nan=False)

        # Large-int division (>1024 bits, <=14000 bits) works cleanly without float OverflowError
        vm_div = ForthVM(max_steps=5000)
        res_div = vm_div.eval("1 1100 0 DO 2* LOOP 2 / .")
        self.assertTrue(res_div["ok"], res_div["error"])
        self.assertEqual(int(res_div["output"].strip()), 1 << 1099)

        # return_stack must not leak across errors or words, and must enforce max_stack_depth
        vm_rs = ForthVM(max_stack_depth=8)
        bad_rs = vm_rs.eval(": BAD 99 >R 1 0 / ; BAD")
        self.assertFalse(bad_rs["ok"])
        self.assertEqual(vm_rs.return_stack, [])

        ok_rs = vm_rs.eval("5 >R R@ R> + .")
        self.assertTrue(ok_rs["ok"], ok_rs["error"])
        self.assertEqual(ok_rs["output"].strip(), "10")
        self.assertEqual(vm_rs.return_stack, [])

        overflow_rs = vm_rs.eval("1 2 3 4 >R >R >R >R 1 2 3 4 >R >R >R >R 1 >R")
        self.assertFalse(overflow_rs["ok"])
        self.assertEqual(vm_rs.return_stack, [])

    def test_basic_nested_zero_trip_for_multi_next_combinations(self) -> None:
        # Case 1: active outer I, zero-trip inner J, shared NEXT J, I
        bas1 = BasicInterpreter()
        r1 = bas1.run(
            "10 FOR I = 1 TO 3\n"
            "20 FOR J = 10 TO 5\n"
            '30 PRINT "NEVER"\n'
            "40 NEXT J, I\n"
            '50 PRINT "I="; I\n'
            "60 END"
        )
        self.assertTrue(r1["ok"], r1["error"])
        self.assertEqual(r1["output_lines"], ["I=4"])
        self.assertEqual(bas1.for_stack, [])

        # Trace outer body iterations explicitly
        bas1b = BasicInterpreter()
        r1b = bas1b.run(
            "10 FOR I = 1 TO 3\n"
            "20 PRINT I\n"
            "30 FOR J = 10 TO 5\n"
            '40 PRINT "NEVER"\n'
            "50 NEXT J, I\n"
            "60 END"
        )
        self.assertTrue(r1b["ok"], r1b["error"])
        self.assertEqual(r1b["output_lines"], ["1", "2", "3"])
        self.assertEqual(bas1b.for_stack, [])

        # Case 2: 3-level nested I active, J zero-trip, K inside J, shared NEXT K, J, I
        bas2 = BasicInterpreter()
        r2 = bas2.run(
            "10 FOR I = 1 TO 2\n"
            "20 PRINT I\n"
            "30 FOR J = 10 TO 5\n"
            "40 FOR K = 1 TO 3\n"
            '50 PRINT "NO"\n'
            "60 NEXT K, J, I\n"
            "70 END"
        )
        self.assertTrue(r2["ok"], r2["error"])
        self.assertEqual(r2["output_lines"], ["1", "2"])
        self.assertEqual(bas2.for_stack, [])

        # Case 3: 3-level nested I active, J active, K zero-trip, shared NEXT K, J, I
        bas3 = BasicInterpreter()
        r3 = bas3.run(
            "10 FOR I = 1 TO 2\n"
            "20 FOR J = 1 TO 2\n"
            '30 PRINT I; ","; J\n'
            "40 FOR K = 10 TO 5\n"
            '50 PRINT "NO"\n'
            "60 NEXT K, J, I\n"
            "70 END"
        )
        self.assertTrue(r3["ok"], r3["error"])
        self.assertEqual(r3["output_lines"], ["1,1", "1,2", "2,1", "2,2"])
        self.assertEqual(bas3.for_stack, [])

        # Case 4: Variable-less NEXT closing zero-trip inner loop inside active outer loop
        bas4 = BasicInterpreter()
        r4 = bas4.run(
            "10 FOR I = 1 TO 3\n"
            "20 PRINT I\n"
            "30 FOR J = 10 TO 5\n"
            '40 PRINT "NO"\n'
            "50 NEXT\n"
            "60 NEXT I\n"
            "70 END"
        )
        self.assertTrue(r4["ok"], r4["error"])
        self.assertEqual(r4["output_lines"], ["1", "2", "3"])
        self.assertEqual(bas4.for_stack, [])

    def test_basic_nonfinite_floats_and_oversized_int_literals(self) -> None:
        for prog in (
            '10 X = VAL("nan")',
            '10 X = VAL("inf")',
            '10 X = VAL("-inf")',
            "10 X = 1e309",
            "10 X = 1e308 * 10",
            "10 X = 10 ^ 400",
            "10 X = " + ("9" * 5000),
            ("9" * 5000) + " PRINT 1",
        ):
            bas = BasicInterpreter()
            res = bas.run(prog)
            self.assertFalse(res["ok"], f"Expected failure for {prog[:40]!r}")
            self.assertTrue(res["error"])
            json.dumps(res, allow_nan=False)

    def test_basic_rnd_huge_negative_reseed_does_not_overflow(self) -> None:
        bas_a = BasicInterpreter(seed=7)
        res_a = bas_a.run("10 X = RND(-1e308)\n20 Y = RND(-1e20)\n30 PRINT X; Y\n40 END")
        self.assertTrue(res_a["ok"], res_a["error"])
        self.assertGreaterEqual(res_a["variables"]["X"], 0.0)
        self.assertLess(res_a["variables"]["X"], 1.0)
        json.dumps(res_a, allow_nan=False)

        bas_b = BasicInterpreter(seed=7)
        res_b = bas_b.run("10 X = RND(-1e308)\n20 Y = RND(-1e20)\n30 PRINT X; Y\n40 END")
        self.assertTrue(res_b["ok"], res_b["error"])
        self.assertEqual(res_a["variables"]["X"], res_b["variables"]["X"])
        self.assertEqual(res_a["variables"]["Y"], res_b["variables"]["Y"])

    def test_basic_zero_trip_for_next_variable_name_matching(self) -> None:
        # (a) Active outer I, zero-trip inner J closed directly by NEXT I
        bas_a = BasicInterpreter()
        ra = bas_a.run(
            "10 FOR I = 1 TO 2\n"
            "20 PRINT I\n"
            "30 FOR J = 10 TO 5\n"
            "40 NEXT I\n"
            '50 PRINT "END"\n'
            "60 END"
        )
        self.assertTrue(ra["ok"], ra["error"])
        self.assertEqual(ra["output_lines"], ["1", "2", "END"])
        self.assertEqual(bas_a.for_stack, [])

        # (b) 3-level: I active, J zero-trip, K inside J, closed by NEXT J, I (dropping K)
        bas_b = BasicInterpreter()
        rb = bas_b.run(
            "10 FOR I = 1 TO 2\n"
            "20 PRINT I\n"
            "30 FOR J = 10 TO 5\n"
            "40 FOR K = 1 TO 3\n"
            "50 NEXT J, I\n"
            "60 END"
        )
        self.assertTrue(rb["ok"], rb["error"])
        self.assertEqual(rb["output_lines"], ["1", "2"])
        self.assertEqual(bas_b.for_stack, [])

        # (c) Zero-trip FOR J followed by bogus NEXT K raises BasicError
        bas_c = BasicInterpreter()
        rc = bas_c.run(
            "10 FOR I = 1 TO 2\n"
            "20 FOR J = 10 TO 5\n"
            "30 NEXT K\n"
            "40 END"
        )
        self.assertFalse(rc["ok"])
        self.assertEqual(rc["error_line"], 30)
        self.assertIn("NEXT K without matching FOR", rc["error"])

        # (d) Active outer I, zero-trip inner J closed by NEXT J, I
        bas_d = BasicInterpreter()
        rd = bas_d.run(
            "10 FOR I = 1 TO 2\n"
            "20 PRINT I\n"
            "30 FOR J = 10 TO 5\n"
            "40 NEXT J, I\n"
            "50 END"
        )
        self.assertTrue(rd["ok"], rd["error"])
        self.assertEqual(rd["output_lines"], ["1", "2"])
        self.assertEqual(bas_d.for_stack, [])

    def test_basic_if_branch_and_immediate_for_next_and_control_flow(self) -> None:
        # 1. Immediate-mode execute_command active and zero-trip FOR/NEXT
        bas_imm1 = BasicInterpreter()
        ri1 = bas_imm1.execute_command("FOR I = 1 TO 3 : PRINT I : NEXT I")
        self.assertTrue(ri1["ok"], ri1["error"])
        self.assertEqual(ri1["output_lines"], ["1", "2", "3"])
        self.assertEqual(bas_imm1.for_stack, [])

        bas_imm2 = BasicInterpreter()
        ri2 = bas_imm2.execute_command("FOR I = 10 TO 5 : NEXT I")
        self.assertTrue(ri2["ok"], ri2["error"])
        self.assertEqual(ri2["output_lines"], [])
        self.assertEqual(bas_imm2.for_stack, [])

        # 2. Zero-trip FOR/NEXT inside IF ... THEN
        bas_if_zt = BasicInterpreter()
        r_if_zt = bas_if_zt.run(
            '10 IF 1 THEN FOR J = 10 TO 5 : PRINT "NO" : NEXT J\n'
            '20 PRINT "DONE"\n'
            "30 END"
        )
        self.assertTrue(r_if_zt["ok"], r_if_zt["error"])
        self.assertEqual(r_if_zt["output_lines"], ["DONE"])
        self.assertEqual(bas_if_zt.for_stack, [])

        # 3. Active FOR/NEXT inside IF ... THEN
        bas_if_act = BasicInterpreter()
        r_if_act = bas_if_act.run(
            "10 IF 1 THEN FOR J = 1 TO 3 : PRINT J : NEXT J\n"
            '20 PRINT "DONE"\n'
            "30 END"
        )
        self.assertTrue(r_if_act["ok"], r_if_act["error"])
        self.assertEqual(r_if_act["output_lines"], ["1", "2", "3", "DONE"])
        self.assertEqual(bas_if_act.for_stack, [])

        # 4. Nested IF ... THEN IF ... THEN FOR ... NEXT and ELSE branch FOR ... NEXT
        bas_nested_if = BasicInterpreter()
        r_nif = bas_nested_if.run(
            "10 IF 1 THEN IF 1 THEN FOR J = 1 TO 2 : PRINT J : NEXT J\n"
            '20 IF 0 THEN PRINT "NO" ELSE FOR K = 1 TO 2 : PRINT K + 10 : NEXT K\n'
            '30 PRINT "OK"\n'
            "40 END"
        )
        self.assertTrue(r_nif["ok"], r_nif["error"])
        self.assertEqual(r_nif["output_lines"], ["1", "2", "11", "12", "OK"])
        self.assertEqual(bas_nested_if.for_stack, [])

        # 5. Branch jumps (GOTO, GOSUB/RETURN, END) and FOR->GOTO escape propagate cleanly
        bas_goto = BasicInterpreter()
        r_goto = bas_goto.run(
            '10 IF 1 THEN GOTO 50 : PRINT "SKIP"\n'
            "20 END\n"
            '50 PRINT "AT50"\n'
            "60 END"
        )
        self.assertTrue(r_goto["ok"], r_goto["error"])
        self.assertEqual(r_goto["output_lines"], ["AT50"])

        bas_gosub = BasicInterpreter()
        r_gosub = bas_gosub.run(
            '10 IF 1 THEN GOSUB 100 : PRINT "AFTER"\n'
            '20 PRINT "BACK"\n'
            "30 END\n"
            '100 PRINT "SUB"\n'
            "110 RETURN"
        )
        self.assertTrue(r_gosub["ok"], r_gosub["error"])
        self.assertEqual(r_gosub["output_lines"], ["SUB", "AFTER", "BACK"])

        bas_end = BasicInterpreter()
        r_end = bas_end.run('10 IF 1 THEN END : PRINT "NO"\n20 PRINT "NO2"')
        self.assertTrue(r_end["ok"], r_end["error"])
        self.assertEqual(r_end["output_lines"], [])

        bas_esc = BasicInterpreter()
        r_esc = bas_esc.run(
            "10 IF 1 THEN FOR J = 1 TO 3 : IF J = 2 THEN 50 ELSE PRINT J : NEXT J\n"
            "20 END\n"
            '50 PRINT "ESC:"; J\n'
            "60 END"
        )
        self.assertTrue(r_esc["ok"], r_esc["error"])
        self.assertEqual(r_esc["output_lines"], ["1", "ESC:2"])

        # 6. Zero-trip inner FOR inside IF closing outer FOR, plus max_steps enforcement
        bas_outer = BasicInterpreter()
        r_outer = bas_outer.run(
            "10 FOR I = 1 TO 3\n"
            "20 PRINT I\n"
            "30 IF I = 2 THEN FOR J = 10 TO 5 : NEXT I\n"
            "40 NEXT I\n"
            "50 END"
        )
        self.assertTrue(r_outer["ok"], r_outer["error"])
        self.assertEqual(r_outer["output_lines"], ["1", "2", "3"])
        self.assertEqual(bas_outer.for_stack, [])

        bas_cap = BasicInterpreter(max_steps=20)
        r_cap = bas_cap.run("10 IF 1 THEN FOR J = 1 TO 1000 : NEXT J\n20 END")
        self.assertFalse(r_cap["ok"])
        self.assertIn("max_steps", r_cap["error"])

    def test_basic_flattened_if_multiline_for_and_gosub_regressions(self) -> None:
        # 1. Multi-line active FOR started inside IF ... THEN closed on a later line
        bas_act = BasicInterpreter()
        r_act = bas_act.run(
            "10 IF 1 THEN FOR J = 1 TO 3 : PRINT J\n"
            "20 NEXT J\n"
            '30 PRINT "DONE"'
        )
        self.assertTrue(r_act["ok"], r_act["error"])
        self.assertEqual(r_act["output_lines"], ["1", "2", "3", "DONE"])
        self.assertEqual(r_act["variables"]["J"], 4)
        self.assertEqual(bas_act.for_stack, [])

        # 2. Multi-line zero-trip FOR started inside IF ... THEN closed on a later line
        bas_zt = BasicInterpreter()
        r_zt = bas_zt.run(
            "10 IF 1 THEN FOR J = 10 TO 5\n"
            '20 PRINT "NO"\n'
            "30 NEXT J\n"
            '40 PRINT "DONE"'
        )
        self.assertTrue(r_zt["ok"], r_zt["error"])
        self.assertEqual(r_zt["output_lines"], ["DONE"])
        self.assertEqual(bas_zt.for_stack, [])

        # 3. GOSUB inside IF ... THEN preserves trailing statements in the same IF branch
        bas_sub = BasicInterpreter()
        r_sub = bas_sub.run(
            '10 IF 1 THEN GOSUB 100 : PRINT "AFTER"\n'
            "20 END\n"
            '100 PRINT "SUB" : RETURN'
        )
        self.assertTrue(r_sub["ok"], r_sub["error"])
        self.assertEqual(r_sub["output_lines"], ["SUB", "AFTER"])

        # 4. GOSUB inside FOR loop inside IF ... THEN iterates cleanly and skips nothing
        bas_loop_sub = BasicInterpreter()
        r_loop_sub = bas_loop_sub.run(
            "10 IF 1 THEN FOR J = 1 TO 3 : GOSUB 100 : NEXT J\n"
            '20 PRINT "DONE"\n'
            "30 END\n"
            "100 PRINT J : RETURN"
        )
        self.assertTrue(r_loop_sub["ok"], r_loop_sub["error"])
        self.assertEqual(r_loop_sub["output_lines"], ["1", "2", "3", "DONE"])
        self.assertEqual(r_loop_sub["variables"]["J"], 4)
        self.assertEqual(bas_loop_sub.for_stack, [])

        # 5. GOSUB & zero-trip FOR in THEN branch with ELSE skips ELSE; untaken THEN line not checked
        bas_else = BasicInterpreter()
        r_else = bas_else.run(
            '10 IF 1 THEN GOSUB 100 ELSE PRINT "NO_ELSE"\n'
            '20 IF 1 THEN FOR K = 10 TO 5 : PRINT "NO" : NEXT K ELSE PRINT "NO_ELSE2"\n'
            "30 IF 0 THEN 999\n"
            '40 PRINT "END"\n'
            "50 END\n"
            '100 PRINT "SUB" : RETURN'
        )
        self.assertTrue(r_else["ok"], r_else["error"])
        self.assertEqual(r_else["output_lines"], ["SUB", "END"])
        self.assertEqual(bas_else.for_stack, [])

    def test_basic_if_then_else_rem_and_apostrophe_comments(self) -> None:
        # 1. IF 0 THEN REM ... ignores remainder of physical line
        bas1 = BasicInterpreter()
        r1 = bas1.run('10 IF 0 THEN REM A : PRINT "B"\n20 PRINT "DONE"')
        self.assertTrue(r1["ok"], r1["error"])
        self.assertEqual(r1["output_lines"], ["DONE"])
        self.assertIsNone(r1["error"])

        # 2. IF 1 THEN REM ... ignores remainder of physical line
        bas2 = BasicInterpreter()
        r2 = bas2.run('10 IF 1 THEN REM A : PRINT "B"\n20 PRINT "DONE"')
        self.assertTrue(r2["ok"], r2["error"])
        self.assertEqual(r2["output_lines"], ["DONE"])
        self.assertIsNone(r2["error"])

        # 3. IF 0 THEN ' ... ignores remainder of physical line
        bas3 = BasicInterpreter()
        r3 = bas3.run('10 IF 0 THEN \' A : PRINT "B"\n20 PRINT "DONE"')
        self.assertTrue(r3["ok"], r3["error"])
        self.assertEqual(r3["output_lines"], ["DONE"])
        self.assertIsNone(r3["error"])

        # 4. Immediate-mode IF 0 THEN REM ...
        bas4 = BasicInterpreter()
        r4 = bas4.execute_command('IF 0 THEN REM A : PRINT "B"')
        self.assertTrue(r4["ok"], r4["error"])
        self.assertEqual(r4["output_lines"], [])
        self.assertIsNone(r4["error"])

        # 5. IF ... THEN <line> : REM ... lowers to GOTO <line>
        bas5 = BasicInterpreter()
        r5 = bas5.run('10 IF 1 THEN 20 : REM jump\n15 PRINT "SKIP"\n20 PRINT "OK"')
        self.assertTrue(r5["ok"], r5["error"])
        self.assertEqual(r5["output_lines"], ["OK"])
        self.assertIsNone(r5["error"])

        # 6. IF ... THEN ... ELSE <line> : REM ... lowers ELSE branch to GOTO <line>
        bas6 = BasicInterpreter()
        r6 = bas6.run('10 IF 0 THEN PRINT "NO" ELSE 20 : REM jump\n15 PRINT "SKIP"\n20 PRINT "OK"')
        self.assertTrue(r6["ok"], r6["error"])
        self.assertEqual(r6["output_lines"], ["OK"])
        self.assertIsNone(r6["error"])

        # 7. Genuinely incomplete IF 0 THEN still raises BasicError
        bas7 = BasicInterpreter()
        r7 = bas7.run("10 IF 0 THEN")
        self.assertFalse(r7["ok"])
        self.assertEqual(r7["error_line"], 10)
        self.assertIn("Missing clause after THEN", r7["error"])

        # 8. Invalid trailing statement after line-number jump still raises BasicError
        bas8 = BasicInterpreter()
        r8 = bas8.run('10 IF 1 THEN 20 : PRINT "BAD"\n20 PRINT "OK"')
        self.assertFalse(r8["ok"])
        self.assertEqual(r8["error_line"], 10)
        self.assertIn("Expected statement keyword", r8["error"])

        # 9. Trailing empty ELSE errors, while ELSE REM / ELSE ' and zero-trip FOR + REM succeed
        bas9 = BasicInterpreter()
        r9_empty_else = bas9.run('10 IF 1 THEN PRINT "A" ELSE')
        self.assertFalse(r9_empty_else["ok"])
        self.assertEqual(r9_empty_else["error_line"], 10)
        self.assertIn("Missing clause after ELSE", r9_empty_else["error"])

        r9_else_rem = BasicInterpreter().run(
            '10 IF 1 THEN PRINT "A" ELSE REM comment : PRINT "NO"\n'
            '20 IF 0 THEN PRINT "NO" ELSE \' comment : PRINT "NO"\n'
            "30 FOR I = 10 TO 5\n"
            "40 REM inside zero-trip loop\n"
            "50 NEXT I\n"
            "60 PRINT 1 ' inline comment\n"
            "70 PRINT 2 : REM trailing rem\n"
            "80 END"
        )
        self.assertTrue(r9_else_rem["ok"], r9_else_rem["error"])
        self.assertEqual(r9_else_rem["output_lines"], ["A", "1", "2"])


class TestMusicMakerAdversarialM9(_IsolatedEnvMixin, unittest.TestCase):
    def test_bpm_overflow_and_whitespace_pattern_name_rejected(self) -> None:
        with self.assertRaises(ValueError):
            MultiTrackSIDComposer(bpm=1e40)
        with self.assertRaises(ValueError):
            SIDEngine(bpm=1e40)

        comp = MultiTrackSIDComposer()
        with self.assertRaises(ValueError):
            comp.set_bpm(1e40)
        comp.bpm = 1e40
        with self.assertRaises(ValueError):
            comp.export_iff()

        eng = SIDEngine()
        eng.bpm = 1e40
        with self.assertRaises(ValueError):
            eng.save_score(self.tmp / "bad_bpm.iff")

        # Valid BPM still packs/round-trips cleanly
        comp_ok = MultiTrackSIDComposer(bpm=180.0)
        iff_blob = comp_ok.export_iff()
        self.assertTrue(iff_blob.startswith(b"FORM"))

        # Reject empty or whitespace-only pattern names in load_dict
        comp_dict = comp_ok.to_dict()
        bad_dict = dict(comp_dict)
        pat_sample = next(iter(comp_dict["patterns"].values()))
        bad_dict["patterns"] = {"   ": pat_sample}
        bad_dict["order"] = ["   "]
        with self.assertRaises(ValueError):
            comp_ok.load_dict(bad_dict)

    def test_tiny_positive_bpm_rejected_across_sid_apis(self) -> None:
        for tiny_bpm in (1e-308, 0.5, 0.99):
            with self.assertRaises(ValueError):
                MultiTrackSIDComposer(bpm=tiny_bpm)
            with self.assertRaises(ValueError):
                SIDEngine(bpm=tiny_bpm)

        comp = MultiTrackSIDComposer()
        with self.assertRaises(ValueError):
            comp.set_bpm(1e-308)
        bad_proj = comp.to_dict()
        bad_proj["bpm"] = 1e-308
        with self.assertRaises(ValueError):
            comp.load_dict(bad_proj)

        comp.bpm = 1e-308
        with self.assertRaises(ValueError):
            comp.total_duration_sec()
        with self.assertRaises(ValueError):
            comp.render_samples(0.05)
        with self.assertRaises(ValueError):
            comp.export_iff()
        with self.assertRaises(ValueError):
            comp.export_sidz()
        with self.assertRaises(ValueError):
            comp.save_score(self.tmp / "tiny_bpm.sidz")

        eng = SIDEngine()
        eng.add_pattern("p", [(0, "C4", "pulse")])
        eng.bpm = 1e-308
        with self.assertRaises(ValueError):
            eng.render_samples(0.05)
        with self.assertRaises(ValueError):
            eng.save_score(self.tmp / "tiny_eng.iff")

        # Minimum valid BPM (1.0) works cleanly
        eng_min = SIDEngine(bpm=1.0)
        self.assertTrue(len(eng_min.render_samples(0.02)) > 0)

    def test_freq_to_sid_reg_huge_and_nonfinite_guards(self) -> None:
        self.assertEqual(freq_to_sid_reg(1e308), 0xFFFF)
        self.assertEqual(freq_to_sid_reg(0.0), 0)
        self.assertEqual(freq_to_sid_reg(-440.0), 0)
        reg_440 = freq_to_sid_reg(440.0)
        self.assertGreater(reg_440, 0)
        self.assertLess(reg_440, 0xFFFF)

        for bad_freq in (float("inf"), float("-inf"), float("nan"), True, False, "440"):
            with self.assertRaises(ValueError):
                freq_to_sid_reg(bad_freq)  # type: ignore[arg-type]

        for bad_clock in (0.0, -1.0, float("inf"), float("nan"), True):
            with self.assertRaises(ValueError):
                freq_to_sid_reg(440.0, clock_hz=bad_clock)  # type: ignore[arg-type]


class TestWorkbenchAtomicityAndValidationM9(_IsolatedEnvMixin, unittest.TestCase):
    def test_workbench_partial_mutation_and_validation_guards(self) -> None:
        sess = _make_session(self.tmp)

        # 1. docs_tutorial rejects bool step_idx
        for bad_step in (True, False):
            with self.assertRaises(ValueError):
                sess.run_tool("docs_tutorial", {"entry_id": "gem_vdi_gdos", "step_idx": bad_step})

        # 2. basic_run command="RUN" honors max_steps
        sess.run_tool("basic_run", {"program": "10 FOR I = 1 TO 100\n20 PRINT I\n30 NEXT I\n40 END"})
        r_cap = sess.run_tool("basic_run", {"command": "RUN", "max_steps": 5})
        self.assertFalse(r_cap["ok"])
        self.assertIn("max_steps (5)", r_cap["error"])
        self.assertLessEqual(r_cap["steps_used"], 6)

        # 3. _kaleidoscope_action leaves state untouched on validation failure
        orig_kal = sess.kaleidoscope.get_state()
        with self.assertRaises(ValueError):
            sess.run_tool(
                "kaleidoscope_action",
                {
                    "action": "stroke",
                    "sectors": 13,
                    "palette": "gem_neon",
                    "radius": 7,
                    "color": 4,
                    "x0": float("nan"),
                    "y0": 0,
                    "x1": 1,
                    "y1": 1,
                },
            )
        self.assertEqual(sess.kaleidoscope.get_state(), orig_kal)

        with self.assertRaises(ValueError):
            sess.run_tool("kaleidoscope_action", {"action": "set_brush", "radius": 9, "color": 99})
        self.assertEqual(sess.kaleidoscope.get_state(), orig_kal)

        # 4. _turtle_run leaves max_steps / max_depth untouched on validation failure
        orig_ms = sess.turtle.max_steps
        orig_md = sess.turtle.max_depth
        for bad_tur in (
            {"action": "run", "max_steps": 42, "max_depth": 7, "program": 123},
            {"action": "lesson", "max_steps": 42, "max_depth": 7, "lesson_id": "no_such_lesson"},
            {"action": "reset", "max_steps": 42, "clear_procedures": "yes"},
        ):
            with self.assertRaises(ValueError):
                sess.run_tool("turtle_run", bad_tur)
            self.assertEqual(sess.turtle.max_steps, orig_ms)
            self.assertEqual(sess.turtle.max_depth, orig_md)

        # 5. _sid_multitrack leaves sid_composer untouched on validation failure
        orig_sid = sess.sid_composer.to_dict()
        for bad_sid in (
            {"action": "render", "bpm": 199.0, "order": ["NO_SUCH_PAT"]},
            {"action": "render", "bpm": 199.0, "duration_sec": -1.0},
            {"action": "render", "bpm": 1e40, "duration_sec": 0.1},
            {"action": "export", "bpm": 1e-308},
            {"action": "render", "bpm": 1e-308, "duration_sec": 0.05},
            {"action": "set_bpm", "bpm": 1e-308},
            {"action": "preset", "preset_id": "nine_sisters_symphony", "render": "not_bool"},
        ):
            with self.assertRaises(ValueError):
                sess.run_tool("sid_multitrack", bad_sid)
            self.assertEqual(sess.sid_composer.to_dict(), orig_sid)


class TestLiveHTTPAdversarialM9(_IsolatedEnvMixin, unittest.TestCase):
    def test_live_http_no_remote_disconnected_strict_json_and_atomicity(self) -> None:
        reg = SeatRegistry(registry_path=str(self.tmp / "config" / "honeycomb_rooms.json"))
        shell = DesktopShell(
            workspace=str(self.tmp / "workspace"),
            state_dir=str(self.tmp / "state"),
            scrap_dir=str(self.tmp / "scrap"),
            snapshot_dir=str(self.tmp / "snapshots"),
        )
        srv = create_server("127.0.0.1", 0, registry=reg, shell=shell)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            # 1. Turtle runtime/syntax error cases return HTTP 200 ok=False strict JSON
            for prog in (
                "PRINT POWER 10 1000",
                "PRINT POWER -1 0.5",
                "FD " + ("9" * 5000),
                "SETH 90 SETXY (POWER 10 308) 0 FD (POWER 10 308)",
            ):
                st, _raw, data = _http_post_raw(
                    f"{base}/api/workbench/run",
                    {"tool": "turtle_run", "params": {"program": prog}},
                )
                self.assertEqual(st, 200)
                self.assertFalse(data["ok"])
                self.assertTrue(data["error"])

            # 2. Forth big-int cases return HTTP 200 ok=False strict JSON (never RemoteDisconnected)
            for prog in (
                "2 15 0 DO DUP * LOOP",
                "2 15 0 DO DUP * LOOP .",
                "1" + ("0" * 5000) + " .",
            ):
                st, _raw, data = _http_post_raw(
                    f"{base}/api/workbench/run",
                    {"tool": "forth_run", "params": {"program": prog}},
                )
                self.assertEqual(st, 200)
                self.assertFalse(data["ok"])
                self.assertTrue(data["error"])

            # 3. BASIC non-finite & huge-int cases return HTTP 200 ok=False strict JSON
            for prog in (
                '10 X = VAL("nan")',
                '10 X = VAL("inf")',
                "10 X = 1e309",
                "10 X = 1e308 * 10",
                "10 X = " + ("9" * 5000),
            ):
                st, raw, data = _http_post_raw(
                    f"{base}/api/workbench/run",
                    {"tool": "basic_run", "params": {"program": prog}},
                )
                self.assertEqual(st, 200)
                self.assertFalse(data["ok"])
                self.assertNotIn("NaN", raw)
                self.assertNotIn("Infinity", raw)

            # 4. SID bpm=1e40 and tiny bpm=1e-308 return HTTP 400 JSON and do not poison session
            _st0, _r0, state0 = _http_post_raw(
                f"{base}/api/workbench/run",
                {"tool": "sid_multitrack", "params": {"action": "state"}},
            )
            orig_bpm = state0["project"]["bpm"]
            for bad_sid_params in (
                {"action": "render", "bpm": 1e40, "duration_sec": 0.1},
                {"action": "export", "bpm": 1e-308},
                {"action": "render", "bpm": 1e-308, "duration_sec": 0.05},
            ):
                st_bad_sid, _raw_sid, err_sid = _http_post_raw(
                    f"{base}/api/workbench/run",
                    {"tool": "sid_multitrack", "params": bad_sid_params},
                )
                self.assertEqual(st_bad_sid, 400)
                self.assertFalse(err_sid["ok"])
                _st1, _r1, state1 = _http_post_raw(
                    f"{base}/api/workbench/run",
                    {"tool": "sid_multitrack", "params": {"action": "state"}},
                )
                self.assertEqual(state1["project"]["bpm"], orig_bpm)

            # 4b. BASIC RND(-1e308) and zero-trip FOR/NEXT cases over live HTTP
            st_rnd, _raw_rnd, data_rnd = _http_post_raw(
                f"{base}/api/workbench/run",
                {"tool": "basic_run", "params": {"program": "10 X = RND(-1e308)\n20 PRINT X\n30 END"}},
            )
            self.assertEqual(st_rnd, 200)
            self.assertTrue(data_rnd["ok"])

            st_for, _raw_for, data_for = _http_post_raw(
                f"{base}/api/workbench/run",
                {
                    "tool": "basic_run",
                    "params": {
                        "program": (
                            "10 FOR I = 1 TO 2\n"
                            "20 PRINT I\n"
                            "30 FOR J = 10 TO 5\n"
                            "40 NEXT I\n"
                            '50 PRINT "END"\n'
                            "60 END"
                        )
                    },
                },
            )
            self.assertEqual(st_for, 200)
            self.assertTrue(data_for["ok"])
            self.assertEqual(data_for["output_lines"], ["1", "2", "END"])

            # 5. docs_tutorial bool step_idx and out-of-range step_idx return HTTP 400 JSON
            for bad_step_idx in (True, 999, -99):
                st_doc, _raw_doc, err_doc = _http_post_raw(
                    f"{base}/api/workbench/run",
                    {"tool": "docs_tutorial", "params": {"entry_id": "gem_vdi_gdos", "step_idx": bad_step_idx}},
                )
                self.assertEqual(st_doc, 400)
                self.assertFalse(err_doc["ok"])

            # 6. Abrupt client disconnect leaves server healthy
            with socket.create_connection(("127.0.0.1", port), timeout=5.0) as sock:
                sock.sendall(b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
            conn.request("GET", "/api/health")
            resp = conn.getresponse()
            self.assertEqual(resp.status, 200)
            conn.close()
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=2.0)


if __name__ == "__main__":
    unittest.main()
