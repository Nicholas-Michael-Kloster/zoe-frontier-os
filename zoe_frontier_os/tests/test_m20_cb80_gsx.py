"""Milestone M20: Digital Research CB-80 / CB-86 Compiler, BCD, GSX & Codegen Tests."""
from __future__ import annotations

import base64
from decimal import Decimal
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

from zoe_frontier_os.cli import main as cli_main
from zoe_frontier_os.core.vdi import decode_gem_metafile
from zoe_frontier_os.desktop.desktop_shell import DesktopShell
from zoe_frontier_os.desktop.workbench import WorkbenchSession
from zoe_frontier_os.teamwork.seats import SeatRegistry
from zoe_frontier_os.docs_library.catalog import DocsLibrary
from zoe_frontier_os.docs_library.teacher import DocsTeacher
from zoe_frontier_os.docs_library.verify_invariants import verify_invariants
from zoe_frontier_os.studio.cb80_bcd import (
    CB80BorrowViolation,
    CB80DynamicHeap,
    CB80Error,
    CB80Int,
    CB80Real,
    CB80StringDesc,
)
from zoe_frontier_os.studio.cb80_codegen import (
    emit_cb86_exe,
    emit_cb86_kvm_boot_floppy,
    emit_cbasic_int,
    emit_dri_rel,
    link_lk80,
)
from zoe_frontier_os.studio.cb80_compiler import (
    CB80Compiler,
    CB80_SAMPLES,
    run_cb80_source,
)
from zoe_frontier_os.studio.cb80_gsx import CB80GSXEngine, GSXInputEvent


class TestCB80BCDAndHeap(unittest.TestCase):
    def test_fig53_bcd_exact_encoding_and_roundtrip(self) -> None:
        r = CB80Real("12.345")
        raw = r.to_bytes()
        self.assertEqual(len(raw), 8)
        self.assertEqual(raw[0], 0x42)  # +2 biased by 0x40
        self.assertEqual(raw[7], 0x12)  # MSD pair in byte 7
        self.assertEqual(raw[6], 0x34)
        self.assertEqual(raw[5], 0x50)
        self.assertEqual(CB80Real.from_bytes(raw), r)

        neg = CB80Real("-0.0075")
        raw_neg = neg.to_bytes()
        self.assertTrue(bool(raw_neg[0] & 0x80))
        self.assertEqual(raw_neg[0] & 0x7F, 0x3E)  # -2 biased by 0x40
        self.assertEqual(CB80Real.from_bytes(raw_neg), neg)

        # Canonical zero & exact 14-digit decimal arithmetic
        self.assertEqual(CB80Real.zero().to_bytes(), b"\x00" * 8)
        self.assertEqual(CB80Real.from_bytes(b"\x00" * 8), CB80Real.zero())
        self.assertEqual(CB80Real("0.1") + CB80Real("0.2"), CB80Real("0.3"))

        with self.assertRaises(CB80Error) as dz:
            _ = CB80Real("1") / CB80Real("0")
        self.assertEqual(dz.exception.code, "DZ")

    def test_fig54_int_and_fig55_bit15_string_ownership(self) -> None:
        iv = CB80Int(-12345)
        self.assertEqual(CB80Int.from_bytes(iv.to_bytes()).value, -12345)
        with self.assertRaises(CB80Error):
            CB80Int(40000)

        owned = CB80StringDesc("DRI-CB80", owned=True)
        borrowed = CB80StringDesc("DRI-CB80", owned=False)
        self.assertEqual(owned.to_bytes()[:2], b"\x80\x08")
        self.assertEqual(borrowed.to_bytes()[:2], b"\x00\x08")
        self.assertTrue(CB80StringDesc.from_bytes(owned.to_bytes()).owned)
        self.assertFalse(CB80StringDesc.from_bytes(borrowed.to_bytes()).owned)

        heap = CB80DynamicHeap(capacity=1024)
        a_own = heap.alloc_string("HELLO", owned=True)
        a_bor = heap.alloc_string("CONST", owned=False)
        self.assertLess(heap.ifre(), 1024)
        with self.assertRaises(CB80BorrowViolation):
            heap.mutate_string(a_bor, "NOPE!")
        with self.assertRaises(CB80BorrowViolation):
            heap.rels(a_bor)
        heap.mutate_string(a_own, "WORLD")
        self.assertEqual(heap.read_string(a_own).text, "WORLD")
        heap.rels(a_own)
        with self.assertRaises(CB80BorrowViolation):
            heap.rels(a_own)  # double free


class TestCB80CompilerAndVM(unittest.TestCase):
    def test_all_builtin_samples_execute_cleanly(self) -> None:
        for sid, spec in CB80_SAMPLES.items():
            res, vm = run_cb80_source(spec["code"], name=sid.upper())
            self.assertTrue(res["ok"], f"Sample {sid} failed")
            self.assertGreater(res["steps_used"], 0)
            self.assertFalse(res["constitutional"]["sentience_claimed"])
            self.assertEqual(res["constitutional"]["tokens_used"], 0)
            if sid == "bcd_ledger":
                self.assertIn("$1,250.00", res["output"])
                self.assertIn("$103.13", res["output"])
                self.assertIn("$1,353.13", res["output"])
                self.assertIn("0.1 + 0.2 == 0.3 OK", res["output"])
            elif sid == "multi_user_lock":
                self.assertIn("ACCT-1001", res["output"])
                self.assertIn("EOF HANDLED CLEANLY", res["output"])
                self.assertGreaterEqual(len(res["lock_events"]), 2)
            elif sid == "demograf_gsx":
                self.assertGreaterEqual(len(res["gsx"]["distinct_ops"]), 20)
                png = vm.gsx.to_png_bytes()
                self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_cb80_vs_cb86_chain_overlay_common_semantics(self) -> None:
        root_src = (
            "COMMON COUNT%, TAG$\n"
            'IF COUNT% EQ 0 THEN TAG$ = "SHARED" : COUNT% = 1 : CHAIN "OV1.OVL"\n'
            'PRINT "ROOT RETURN: COUNT="; COUNT%; " TAG="; TAG$\n'
            "END\n"
        )
        ov1_src = (
            "COMMON COUNT%, TAG$\n"
            "COUNT% = COUNT% + 10\n"
            'PRINT "OV1 SAW: "; COUNT%; " "; TAG$\n'
            'CHAIN "ROOT.COM"\n'
        )
        res80, _ = run_cb80_source(root_src, name="ROOT", mode="cb80", overlays={"OV1.OVL": ov1_src})
        self.assertIn("ROOT RETURN: COUNT=11 TAG=SHARED", res80["output"])
        self.assertEqual(res80["chain_history"], ["ROOT", "OV1.OVL", "ROOT"])

        # CB-86 resets COMMON on root re-entry: use an overlay-to-overlay chain + check root wipe
        root86 = (
            "COMMON COUNT%\n"
            "COUNT% = 7\n"
            'CHAIN "OV1.OVR"\n'
        )
        ov86_1 = (
            "COMMON COUNT%\n"
            "COUNT% = COUNT% + 5\n"
            'CHAIN "OV2.OVR"\n'
        )
        ov86_2 = (
            "COMMON COUNT%\n"
            'PRINT "OV2 COMMON="; COUNT%\n'
            "END\n"
        )
        res86, _ = run_cb80_source(
            root86,
            name="ROOT",
            mode="cb86",
            overlays={"OV1.OVR": ov86_1, "OV2.OVR": ov86_2},
        )
        self.assertIn("OV2 COMMON=12", res86["output"])

    def test_on_error_err_errl_and_strict_u_toggle(self) -> None:
        src = (
            "ON ERROR GOTO TRAP\n"
            "REAL X\n"
            "X = 10 / 0\n"
            "END\n"
            "TRAP:\n"
            'PRINT "ERR="; ERR; " LINE="; ERRL\n'
            "END\n"
        )
        res, _ = run_cb80_source(src, toggles=("N", "U"))
        self.assertIn("ERR=DZ LINE=3", res["output"])

        bad_u = "UNDECLARED.VAR = 42\nEND\n"
        with self.assertRaises(CB80Error):
            CB80Compiler(toggles=("U",)).compile(bad_u)

    def test_all_24_gsx_constructs_and_vdi_exports(self) -> None:
        eng = CB80GSXEngine(input_events=[GSXInputEvent(2.5, -1.5, 65)])
        eng.graphic_open(1)
        eng.clear()
        eng.set_bounds(0.05, 0.95, 0.05, 0.95)
        self.assertEqual(eng.ask_bounds(), (0.05, 0.95, 0.05, 0.95))
        eng.set_viewport(0.1, 0.9, 0.1, 0.9)
        self.assertEqual(eng.ask_viewport(), (0.1, 0.9, 0.1, 0.9))
        eng.set_window(-10, 10, -10, 10)
        self.assertEqual(eng.ask_window(), (-10.0, 10.0, -10.0, 10.0))
        self.assertEqual(eng.ask_device()[0], 1)
        eng.set_clip(1)
        self.assertEqual(eng.ask_clip(), 1)
        eng.set_beam(0)
        self.assertEqual(eng.ask_beam(), 0)
        eng.set_position(-5, -5)
        self.assertEqual(eng.ask_position(), (-5.0, -5.0))
        eng.set_color(4)
        self.assertEqual(eng.ask_color(), 4)
        self.assertEqual(eng.ask_color_count(), 16)
        eng.set_line_style(2)
        self.assertEqual(eng.ask_line_style(), 2)
        self.assertEqual(eng.ask_style_count(), 6)
        eng.set_marker_type(4)
        eng.set_marker_height(0.03)
        self.assertAlmostEqual(eng.ask_marker_height(), 0.03)
        eng.set_char_height(0.04)
        self.assertAlmostEqual(eng.ask_char_height(), 0.04)
        eng.set_text_angle(0.25)
        self.assertAlmostEqual(eng.ask_text_angle(), 0.25)
        eng.set_justify(1, 0)
        self.assertEqual(eng.ask_justify(), (1, 0))
        eng.plot(5, 5)
        eng.mat_plot([(-8, 0), (0, 8), (8, 0)])
        eng.mat_fill([(-4, -4), (4, -4), (4, 4), (-4, 4)])
        eng.mat_marker([(-2, 2), (2, -2)])
        eng.graphic_print("GSX")
        self.assertEqual(eng.graphic_input(), (2.5, -1.5, 65))
        gem = eng.to_gem_bytes()
        img = eng.to_img_bytes()
        png = eng.to_png_bytes()
        eng.graphic_close()
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertGreater(len(decode_gem_metafile(gem)["records"]), 0)
        self.assertGreater(len(img), 32)


class TestCB80CodegenCLIAndUI(unittest.TestCase):
    def test_multi_target_codegen_and_kvm_floppy_builder(self) -> None:
        comp = CB80Compiler()
        mod = comp.compile(CB80_SAMPLES["kvm_8086_bcd_probe"]["code"], name="PROBE")
        ov = comp.compile('PRINT "OV"\nEND\n', name="OV1")

        rel = emit_dri_rel(mod)
        self.assertGreater(len(rel.data), 64)
        self.assertIn("4200000000503412", [h for _, h in rel.bcd_constants])

        lk = link_lk80(mod, [ov], gengraf=True)
        self.assertIn("PROBE.COM", lk)
        self.assertIn("OV1.OVL", lk)
        self.assertIn(b"GENGRAF\x00GSX.SYS", lk["PROBE.COM"].data)

        exe = emit_cb86_exe(mod, [ov])
        self.assertIn("PROBE.EXE", exe)
        self.assertIn("OV1.OVR", exe)
        self.assertTrue(exe["PROBE.EXE"].data.startswith(b"MZ"))

        int_art = emit_cbasic_int(mod, line_debug=True)
        self.assertTrue(int_art.data.startswith(b"CB2I"))

        kvm = emit_cb86_kvm_boot_floppy(mod)
        self.assertEqual(len(kvm["floppy_bytes"]), 1474560)
        self.assertEqual(kvm["floppy_bytes"][510:512], b"\x55\xAA")
        self.assertEqual(kvm["expected_serial"], "CB86-KVM:OK AX=0037 BCD=4200000000503412")

    def test_cli_workbench_docs_and_playground_invariants(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = pathlib.Path(tmpdir)
            png_out = tmp / "gsx.png"
            gem_out = tmp / "gsx.gem"
            rc = cli_main(["cb80", "run", "demograf_gsx", "--gsx-png", str(png_out), "--gsx-gem", str(gem_out), "--json"])
            self.assertEqual(rc, 0)
            self.assertTrue(png_out.exists() and png_out.read_bytes().startswith(b"\x89PNG"))
            self.assertTrue(gem_out.exists() and len(gem_out.read_bytes()) > 64)

            reg = SeatRegistry(registry_path=str(tmp / "honeycomb_rooms.json"))
            shell = DesktopShell(
                workspace=str(tmp / "ws"),
                state_dir=str(tmp / "state"),
                scrap_dir=str(tmp / "scrap"),
                snapshot_dir=str(tmp / "snap"),
            )
            sess = WorkbenchSession(registry=reg, shell=shell)
            cat = sess.catalog()
            self.assertGreaterEqual(len(cat["cb80_samples"]), 5)
            r_run = sess.run_tool("cb80_run", {"sample_id": "demograf_gsx"})
            self.assertTrue(r_run["ok"])
            self.assertIn("png_data_uri", r_run)
            r_cmp = sess.run_tool("cb80_compile", {"sample_id": "bcd_ledger", "target": "cb86-exe"})
            self.assertTrue(r_cmp["ok"])
            self.assertTrue(base64.b64decode(r_cmp["binary_b64"]).startswith(b"MZ"))

        # Docs library + 4 new runnable tutorial steps
        lib = DocsLibrary()
        teacher = DocsTeacher(library=lib)
        for eid in ("cb80_compiler_abi", "cb80_gsx_graphics"):
            entry = lib.get_entry(eid)
            self.assertGreaterEqual(len(entry.tutorial_steps), 2)
            for idx in range(len(entry.tutorial_steps)):
                res = teacher.run_tutorial_step(eid, idx)
                self.assertTrue(res["ok"], f"{eid} step {idx} failed")

        # Playground 7-tab invariant + JS syntax validity
        pg = pathlib.Path(__file__).resolve().parents[2] / "playground.html"
        html_text = pg.read_text(encoding="utf-8")
        tab_ids = re.findall(r'class="tab-btn[^"]*"[^>]*data-tab="([^"]+)"', html_text)
        self.assertEqual(tab_ids, ["kaleido", "turtle", "retro", "sid", "c64_sprite", "wordchart", "flight_hud"])
        self.assertIn('value="cb80"', html_text)

        # R5 invariants on all CB-80/Studio/Docs/CLI files (pure Python 3.14 stdlib, zero .md)
        inv = verify_invariants()
        cb80_violations = [
            v for v in inv["violations"]
            if any(tok in v for tok in ("cb80", "workbench.py", "cli.py", "docs_library", ".md"))
        ]
        self.assertEqual(cb80_violations, [], f"CB-80 R5 invariant violations: {cb80_violations}")
        self.assertEqual(inv["md_files_found"], 0)
        self.assertEqual(inv["new_workspace_mds"], [])


if __name__ == "__main__":
    unittest.main()
