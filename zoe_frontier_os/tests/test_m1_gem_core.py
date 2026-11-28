"""Comprehensive unit and integration test suite for Milestone M1:
Core GEM Kernel & Fontware (zoe_frontier_os/core/*).

Pure /usr/bin/python3 stdlib only. Runnable via both pytest and unittest.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
import random
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zlib

# Ensure repo root is importable when invoked directly
ROOT_PARENT = str(Path(__file__).resolve().parents[2])
if ROOT_PARENT not in sys.path:
    sys.path.insert(0, ROOT_PARENT)

import zoe_frontier_os
from zoe_frontier_os import (
    CONTRACT,
    EPISTEMIC_INVARIANTS,
    OS_NAME,
    __version__,
)
from zoe_frontier_os.core import (
    AESKernel,
    AccessManagerISAM,
    BITBLK,
    CPNetBus,
    DRIEnvironment,
    DRIError,
    FontManager,
    FontwareEngine,
    GRECT,
    ICONBLK,
    LockConflictError,
    MFDB,
    OBJECT,
    PermissionErrorDRI,
    RCSDocument,
    RCSError,
    SIDDebugger,
    TEDINFO,
    TREE_DIALOG,
    TREE_MENU,
    TREE_PANEL,
    TkHostAdapter,
    VDIError,
    VDIWorkstation,
    ZoeMonoGenerator,
    decode_gem_img,
    decode_gem_metafile,
    encode_gem_img,
    encode_gem_metafile,
    iff_decode,
    iff_encode,
    rc_intersect,
)
from zoe_frontier_os.core import aes as aes_mod
from zoe_frontier_os.core import vdi as vdi_mod


ALLOWED_STDLIB = set(sys.stdlib_module_names) | {"zoe_frontier_os"}
FORBIDDEN_IMPORTS = {"numpy", "PIL", "Pillow", "scipy", "pygame", "zoe_monorepo"}


class TestM1PurityAndMetadata(unittest.TestCase):
    def test_package_metadata_and_epistemic_invariants(self) -> None:
        self.assertEqual(__version__, "0.1.0")
        self.assertEqual(OS_NAME, "Zoe Creative Intelligence Frontier OS")
        self.assertEqual(CONTRACT, "zoe-frontier-os/v1")
        self.assertEqual(
            EPISTEMIC_INVARIANTS,
            {"executed": False, "sentience_claimed": False, "tokens_used": 0},
        )
        self.assertTrue(hasattr(zoe_frontier_os, "VDIWorkstation"))
        self.assertTrue(hasattr(zoe_frontier_os, "AESKernel"))

    def test_ast_stdlib_only_and_zero_md_files(self) -> None:
        pkg_root = Path(__file__).resolve().parents[1]
        md_files = [
            p for p in pkg_root.rglob("*.md")
            if ".pytest_cache" not in p.parts and "__pycache__" not in p.parts
        ]
        self.assertEqual(md_files, [], f"Forbidden .md files found: {md_files}")

        core_files = list((pkg_root / "core").glob("*.py")) + [
            pkg_root / "__init__.py",
            Path(__file__).resolve(),
        ]
        for py_file in core_files:
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, FORBIDDEN_IMPORTS, f"Forbidden import {top} in {py_file}")
                        self.assertIn(top, ALLOWED_STDLIB, f"Non-stdlib import {top} in {py_file}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, FORBIDDEN_IMPORTS, f"Forbidden import {top} in {py_file}")
                    self.assertIn(top, ALLOWED_STDLIB, f"Non-stdlib import {top} in {py_file}")


class TestM1VDICoreAndCodecs(unittest.TestCase):
    def test_assign_sys_validation_appendix_a(self) -> None:
        ws = VDIWorkstation(width=160, height=120)
        self.assertIn(1, ws.gdos.config.devices)
        self.assertIn("ZOEMONO.FNT", ws.gdos.config.device_fonts[1])

        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "MISSING.SYS"
            with self.assertRaisesRegex(VDIError, "Unable to find ASSIGN.SYS"):
                VDIWorkstation(assign_sys=str(missing))

            empty = Path(tmp) / "EMPTY.SYS"
            empty.write_text("", encoding="utf-8")
            with self.assertRaisesRegex(VDIError, "ASSIGN.SYS file is empty"):
                VDIWorkstation(assign_sys=str(empty))

        with self.assertRaisesRegex(VDIError, "Drive specification not allowed in ASSIGN.SYS"):
            VDIWorkstation(assign_sys="01 C:\\DRV.SYS")

        with self.assertRaisesRegex(VDIError, "Illegal device id in ASSIGN.SYS"):
            VDIWorkstation(assign_sys="00 SCREEN.SYS")

        with self.assertRaisesRegex(VDIError, "Illegal device id in ASSIGN.SYS"):
            VDIWorkstation(assign_sys="61 SCREEN.SYS")

        with self.assertRaisesRegex(VDIError, "Partial record found in ASSIGN.SYS"):
            VDIWorkstation(assign_sys="01")

        for bad_name in ("123FONT.SYS", "MYDRIVER9.SYS", "DRV.DLL"):
            with self.assertRaisesRegex(VDIError, "Invalid filename encountered in ASSIGN.SYS"):
                VDIWorkstation(assign_sys=f"01 {bad_name}")

    def test_workstation_lifecycle_ndc_and_clipping(self) -> None:
        ws = VDIWorkstation(width=200, height=100)
        h, wout = ws.v_opnwk([1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0])  # NDC
        self.assertEqual(h, 1)
        self.assertEqual(wout[0], 199)
        self.assertEqual(wout[1], 99)
        self.assertEqual(ws.coord_mode, "NDC")
        self.assertTrue(ws.vq_extnd(1)[28] & 0x0002)

        vh, _ = ws.v_opnvwk(1)
        self.assertGreater(vh, 1)
        ws.v_clsvwk(vh)

        # NDC (0,0) -> (0, height-1), (32767,32767) -> (width-1, 0)
        ws.vsl_color(2)
        ws.v_pline([(0, 0), (32767, 32767)])
        self.assertEqual(ws.v_get_pixel(0, 0), 2)
        self.assertEqual(ws.v_get_pixel(32767, 32767), 2)

        ws.set_coord_mode("RC")
        ws.v_clrwk()
        ws.vs_clip(True, (20, 20, 40, 40))
        ws.vsf_color(4)
        ws.v_bar(0, 0, 100, 80)
        self.assertEqual(ws.v_get_pixel(10, 10), 0)
        self.assertEqual(ws.v_get_pixel(30, 30), 4)
        self.assertEqual(ws.v_get_pixel(50, 50), 0)

    def test_primitives_beziers_contourfill_and_writing_modes(self) -> None:
        ws = VDIWorkstation(width=160, height=120)
        # Concave polygon fill
        ws.vsf_interior(vdi_mod.FIS_SOLID)
        ws.vsf_color(3)
        ws.v_fillarea([(20, 20), (100, 20), (60, 50), (100, 80), (20, 80)])
        self.assertEqual(ws.v_get_pixel(30, 50), 3)
        self.assertEqual(ws.v_get_pixel(90, 50), 0)  # Concave notch outside

        # Iterative contourfill > 2000 pixels (no recursion crash)
        ws.v_clrwk()
        ws.vsl_color(1)
        ws.v_rbox(10, 10, 110, 90)
        ws.vsf_color(6)
        filled = ws.v_contourfill(50, 50, 1)
        self.assertGreater(filled, 2000)
        self.assertEqual(ws.v_get_pixel(50, 50), 6)
        self.assertEqual(ws.v_get_pixel(5, 5), 0)

        # XOR double-draw restores original pixels
        ws.v_clrwk()
        ws.vsf_color(5)
        ws.v_bar(10, 10, 40, 40)
        snap = bytes(ws.framebuffer)
        ws.vswr_mode(vdi_mod.MD_XOR)
        ws.vsl_color(2)
        ws.v_pline([(0, 0), (50, 50)])
        self.assertNotEqual(bytes(ws.framebuffer), snap)
        ws.v_pline([(0, 0), (50, 50)])
        self.assertEqual(bytes(ws.framebuffer), snap)

        # GEM 3.1 Beziers + GDPs + Text
        ws.vswr_mode(vdi_mod.MD_REPLACE)
        ws.v_clrwk()
        self.assertGreaterEqual(ws.v_bez_on(), 0)
        self.assertEqual(ws.v_bez_qual(80), 80)
        res = ws.v_bez([(10, 80), (40, 10), (90, 10), (120, 80)], [1, 0, 0, 0])
        self.assertGreater(res["npts"], 4)
        ws.v_bez_fill([(20, 100), (50, 60), (90, 60), (120, 100), (70, 115)], [1, 0, 0, 0, 0])
        ws.v_circle(80, 40, 12)
        ws.v_ellipse(30, 30, 15, 8)
        ws.v_arc(80, 80, 15, 0, 1800)
        ws.v_pieslice(130, 30, 12, 0, 900)
        ws.v_pmarker([(15, 15), (145, 15)])
        ws.v_gtext(10, 5, "Zoe->GEM")
        ws.v_bez_off()
        ws.vs_color(7, (1000, 500, 250))
        r1000, g1000, b1000 = ws.vq_color(7)
        self.assertAlmostEqual(r1000, 1000, delta=5)
        self.assertAlmostEqual(g1000, 500, delta=5)
        self.assertAlmostEqual(b1000, 250, delta=5)

    def test_mfdb_all_16_logic_ops_vrt_and_vr_trnfm(self) -> None:
        ws = VDIWorkstation(width=64, height=64)
        for op in range(16):
            src = MFDB.create(8, 4, nplanes=4, stand=0)
            dst = MFDB.create(8, 4, nplanes=4, stand=0)
            assert isinstance(src.fd_addr, bytearray) and isinstance(dst.fd_addr, bytearray)
            for i in range(32):
                src.fd_addr[i] = i % 16
                dst.fd_addr[i] = (15 - i) % 16
            expected = [ws._apply_logic_op(op, src.fd_addr[i], dst.fd_addr[i], 0xF) for i in range(32)]
            ws.vro_cpyfm(op, [0, 0, 7, 3, 0, 0, 7, 3], src, dst)
            self.assertEqual(list(dst.fd_addr), expected, f"vro_cpyfm op {op} mismatch")

        # Overlapping src == dst shift
        buf = MFDB.create(10, 4, nplanes=4, stand=0)
        assert isinstance(buf.fd_addr, bytearray)
        for x in range(6):
            buf.fd_addr[x] = x + 1
        ws.vro_cpyfm(vdi_mod.S_ONLY, [0, 0, 5, 0, 2, 0, 7, 0], buf, buf)
        self.assertEqual(list(buf.fd_addr[2:8]), [1, 2, 3, 4, 5, 6])

        # vrt_cpyfm mono-to-color & screen source rejection
        mono = MFDB.create(8, 2, nplanes=1, stand=1)
        assert isinstance(mono.fd_addr, bytearray)
        mono.fd_addr[0] = 0b10101010
        ws.v_clrwk()
        ws.vrt_cpyfm(vdi_mod.MD_REPLACE, [0, 0, 7, 0, 0, 0, 7, 0], mono, None, (2, 3))
        self.assertEqual(ws.v_get_pixel(0, 0), 2)
        self.assertEqual(ws.v_get_pixel(1, 0), 3)
        with self.assertRaises(VDIError):
            ws.vrt_cpyfm(vdi_mod.MD_TRANS, [0, 0, 3, 3, 0, 0, 3, 3], MFDB(None, 64, 64), None)

        # vr_trnfm stand=0 -> stand=1 -> stand=0 round-trip
        dev = MFDB.create(13, 5, nplanes=4, stand=0)
        assert isinstance(dev.fd_addr, bytearray)
        for i in range(len(dev.fd_addr)):
            dev.fd_addr[i] = (i * 5) % 16
        orig = bytes(dev.fd_addr)
        planar = MFDB.create(13, 5, nplanes=4, stand=1)
        ws.vr_trnfm(dev, planar)
        self.assertEqual(planar.fd_stand, 1)
        back = MFDB.create(13, 5, nplanes=4, stand=0)
        ws.vr_trnfm(planar, back)
        self.assertEqual(back.fd_stand, 0)
        self.assertEqual(bytes(back.fd_addr), orig)

    def test_gem_metafile_img_and_png_codecs(self) -> None:
        ws = VDIWorkstation(width=100, height=80)
        self.assertTrue(ws.vm_filename("FIRST.GEM"))
        ws.v_pline([(5, 5), (50, 40)])
        self.assertFalse(ws.vm_filename("LATE.GEM"))  # ignored after drawing
        self.assertEqual(ws._meta_filename, "FIRST.GEM")

        gem_no_ext = ws.to_gem_bytes(auto_extents=False)
        parsed_no_ext = decode_gem_metafile(gem_no_ext)
        self.assertEqual(parsed_no_ext["extents"], (0, 0, 0, 0))

        # Custom 24-word header length (like GEM Draw)
        gem24 = encode_gem_metafile(ws.metafile_records, extents=(0, 0, 99, 79), hdr_words=24)
        parsed24 = decode_gem_metafile(gem24)
        self.assertEqual(parsed24["hdr_words"], 24)
        self.assertEqual(len(parsed24["records"]), len(ws.metafile_records))

        # .IMG non-multiple-of-8 widths + wide >2048px (>255 byte literal) + grayscale 9-word header
        for w, h in ((13, 9), (34, 12), (37, 15)):
            buf = bytearray(((x * 3 + y * 5) % 16) for y in range(h) for x in range(w))
            img = encode_gem_img(buf, w, h, planes=4)
            dec = decode_gem_img(img)
            self.assertEqual((dec["width"], dec["height"]), (w, h))
            self.assertEqual(dec["pixels"], buf)

        # Wide scanline > 2048 px forcing >255 byte literal runs
        wide_w, wide_h = 2200, 2
        wide_buf = bytearray(((x * 7 + y) % 16) for y in range(wide_h) for x in range(wide_w))
        wide_img = encode_gem_img(wide_buf, wide_w, wide_h, planes=4, grayscale=True)
        wide_dec = decode_gem_img(wide_img)
        self.assertTrue(wide_dec["grayscale"])
        self.assertEqual(wide_dec["hdr_words"], 9)
        self.assertEqual(wide_dec["pixels"], wide_buf)

        with self.assertRaises(ValueError):
            decode_gem_img(wide_img[:25])

        # Pure-Python PNG verification
        png = ws.to_png_bytes()
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        pos = 8
        idat = bytearray()
        while pos < len(png):
            clen = struct.unpack_from(">I", png, pos)[0]
            ctag = png[pos + 4 : pos + 8]
            cpay = png[pos + 8 : pos + 8 + clen]
            ccrc = struct.unpack_from(">I", png, pos + 8 + clen)[0]
            self.assertEqual(zlib.crc32(ctag + cpay) & 0xFFFFFFFF, ccrc)
            if ctag == b"IDAT":
                idat.extend(cpay)
            pos += 12 + clen
        raw_rgba = zlib.decompress(bytes(idat))
        self.assertEqual(len(raw_rgba), (1 + 100 * 4) * 80)

    def test_gem_metafile_truncation_and_eof_guard(self) -> None:
        ws_src = VDIWorkstation(width=64, height=64)
        ws_src.v_pline([(1, 1), (20, 30), (50, 10)])
        ws_src.v_gtext(5, 15, "GEM")
        gem = ws_src.to_gem_bytes()
        self.assertEqual(struct.unpack_from("<h", gem, len(gem) - 2)[0], -1)

        # Header-only (30 bytes) and record-boundary (gem[:-2]) truncations lack 0xFFFF EOF
        with self.assertRaisesRegex(ValueError, "missing EOF marker"):
            decode_gem_metafile(gem[:30])
        with self.assertRaisesRegex(ValueError, "missing EOF marker"):
            decode_gem_metafile(gem[:-2])
        with self.assertRaisesRegex(ValueError, "missing EOF marker"):
            VDIWorkstation(64, 64).load_gem_bytes(gem[:-2])

        # Every strict byte-prefix truncation must fail
        for cut in range(len(gem)):
            with self.assertRaises(ValueError):
                decode_gem_metafile(gem[:cut])

        # Trailing garbage after EOF marker must fail
        with self.assertRaisesRegex(ValueError, "Trailing garbage"):
            decode_gem_metafile(gem + b"\x00\x00")


class TestM1AESAndTkHost(unittest.TestCase):
    def test_overlapping_window_clipping_four_strip_disjoint_union(self) -> None:
        aes = AESKernel(screen_w=800, screen_h=600)
        ap = aes.appl_init("TESTAPP")
        self.assertEqual(ap, 0)

        kind = aes_mod.NAME | aes_mod.MOVER | aes_mod.CLOSER
        w1 = aes.wind_create(kind, GRECT(0, 0, 800, 600))
        w2 = aes.wind_create(kind, GRECT(0, 0, 800, 600))
        w3 = aes.wind_create(kind, GRECT(0, 0, 800, 600))

        aes.wind_open(w1, GRECT(50, 50, 300, 250))
        aes.wind_open(w2, GRECT(120, 100, 120, 90))
        aes.wind_open(w3, GRECT(200, 140, 180, 120))

        work1 = aes.wind_get(w1, aes_mod.WF_WORKXYWH)
        r2 = aes.wind_get(w2, aes_mod.WF_CURRXYWH)
        r3 = aes.wind_get(w3, aes_mod.WF_CURRXYWH)

        aes.wind_update(aes_mod.BEG_UPDATE)
        rects: list[GRECT] = []
        r = aes.wind_get(w1, aes_mod.WF_FIRSTXYWH)
        while r.w > 0 and r.h > 0:
            rects.append(r)
            r = aes.wind_get(w1, aes_mod.WF_NEXTXYWH)
        aes.wind_update(aes_mod.END_UPDATE)

        # Pairwise disjoint check
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                hit, _ = rc_intersect(rects[i], rects[j])
                self.assertFalse(hit, f"Clip rects {rects[i]} and {rects[j]} overlap")

        # Exact pixel-set union equality: union(rects) == work1 \ (r2 U r3)
        expected_pixels = set()
        for py in range(work1.y, work1.y + work1.h):
            for px in range(work1.x, work1.x + work1.w):
                in_r2 = r2.x <= px < r2.x + r2.w and r2.y <= py < r2.y + r2.h
                in_r3 = r3.x <= px < r3.x + r3.w and r3.y <= py < r3.y + r3.h
                if not (in_r2 or in_r3):
                    expected_pixels.add((px, py))

        actual_pixels = set()
        for cr in rects:
            for py in range(cr.y, cr.y + cr.h):
                for px in range(cr.x, cr.x + cr.w):
                    actual_pixels.add((px, py))

        self.assertEqual(actual_pixels, expected_pixels)

        # Exhaust window handles (>32)
        while True:
            wh = aes.wind_create(kind, GRECT(0, 0, 100, 100))
            if wh == -1:
                break
        self.assertEqual(aes.wind_create(kind, GRECT(0, 0, 100, 100)), -1)

    def test_aes_12_libraries_form_scrp_rsrc_menu(self) -> None:
        aes = AESKernel()
        ap = aes.appl_init("PRESENT")
        self.assertEqual(aes.appl_find("PRESENT"), ap)

        # Menu + GEM 3.1 menu_click
        self.assertEqual(aes.menu_click(1, 1), 1)
        self.assertEqual(aes.menu_click(0, 0), 1)

        # Dialog with RBUTTON + DEFAULT + EDITABLE
        tree = [
            OBJECT(-1, 1, 3, aes_mod.G_BOX, aes_mod.NONE, aes_mod.NORMAL, 0x00FF1100, 0, 0, 220, 140),
            OBJECT(2, -1, -1, aes_mod.G_BUTTON, aes_mod.SELECTABLE | aes_mod.RBUTTON, aes_mod.SELECTED, "Opt A", 10, 10, 80, 20),
            OBJECT(3, -1, -1, aes_mod.G_BUTTON, aes_mod.SELECTABLE | aes_mod.RBUTTON, aes_mod.NORMAL, "Opt B", 100, 10, 80, 20),
            OBJECT(0, -1, -1, aes_mod.G_BUTTON, aes_mod.SELECTABLE | aes_mod.DEFAULT | aes_mod.EXIT | aes_mod.LASTOB, aes_mod.NORMAL, "OK", 70, 90, 80, 24),
        ]
        res = aes.form_do(
            tree,
            simulated_events=[
                {"type": "click", "obj": 2},
                {"type": "click", "obj": 3},
            ],
        )
        self.assertEqual(res, 3)
        self.assertFalse(tree[1].ob_state & aes_mod.SELECTED)
        self.assertTrue(tree[2].ob_state & aes_mod.SELECTED)

        # rsrc_obfix packed char coords: low_byte * cell + signed(high_byte)
        fix_tree = [OBJECT(ob_x=(0xFE << 8) | 3, ob_y=(4 << 8) | 2, ob_width=10, ob_height=1)]
        aes.rsrc_obfix(fix_tree, 0)
        self.assertEqual(fix_tree[0].ob_x, 3 * 8 - 2)
        self.assertEqual(fix_tree[0].ob_y, 2 * 16 + 4)

        # scrp_write / scrp_read across formats
        aes.scrp_write(".GEM", b"GEMDATA")
        aes.scrp_write(".TXT", "Hello Zoe")
        self.assertEqual(aes.scrp_read(".GEM"), b"GEMDATA")
        self.assertEqual(aes.scrp_read(".TXT"), b"Hello Zoe")

        # evnt_multi
        aes.appl_write(ap, aes.pack_message(aes_mod.MN_SELECTED, ap, 1, 2))
        aes.push_key(ord("Z"))
        ev, _mx, _my, _mb, _ks, kr, _bcl, msg = aes.evnt_multi(
            aes_mod.MU_MESAG | aes_mod.MU_KEYBD
        )
        self.assertTrue(ev & aes_mod.MU_MESAG)
        self.assertTrue(ev & aes_mod.MU_KEYBD)
        self.assertEqual(kr, ord("Z"))
        assert msg is not None
        self.assertEqual(msg[0], aes_mod.MN_SELECTED)

    def test_tk_host_headless_and_tclerror_fallback(self) -> None:
        ws = VDIWorkstation(width=80, height=60)
        ws.vsf_color(2)
        ws.v_bar(5, 5, 30, 30)

        host = TkHostAdapter(width=80, height=60, headless=True)
        self.assertTrue(host.headless)
        info = host.present_vdi(ws)
        self.assertEqual(info["present_count"], 1)
        self.assertEqual(info["size"], (80, 60))
        self.assertTrue(host.last_ppm_bytes.startswith(b"P6\n80 60\n255\n"))

        aes = AESKernel(80, 60)
        host.inject_mouse(12, 18, buttons=1)
        host.inject_key("Return", "\r")
        pumped = host.pump_events(aes)
        self.assertEqual(pumped, 2)
        self.assertEqual((aes.mouse_x, aes.mouse_y), (12, 18))
        self.assertEqual(aes.evnt_keybd(), ord("\r"))

        # Simulate missing DISPLAY / TclError
        with mock.patch.dict(os.environ, {"DISPLAY": "", "WAYLAND_DISPLAY": ""}, clear=False):
            auto_headless = TkHostAdapter(width=80, height=60, headless=None)
            self.assertTrue(auto_headless.headless)


class TestM1RCSAndDRIOS(unittest.TestCase):
    def test_rcs_trees_alerts_and_binary_roundtrip(self) -> None:
        doc = RCSDocument()
        t_dlg = doc.add_tree("MAIN_DLG", kind=TREE_DIALOG, width=300, height=180)
        doc.add_object(
            t_dlg,
            0,
            OBJECT(ob_type=aes_mod.G_TEXT, ob_spec=TEDINFO(te_ptext="Zoe"), ob_x=10, ob_y=40, ob_width=100, ob_height=16),
            symbol="TXT_NAME",
        )
        doc.add_object(
            t_dlg,
            0,
            OBJECT(ob_type=aes_mod.G_BUTTON, ob_flags=aes_mod.SELECTABLE | aes_mod.EXIT, ob_spec="OK", ob_x=10, ob_y=12, ob_width=60, ob_height=20),
            symbol="BTN_OK",
        )
        doc.sort_hierarchy(t_dlg)
        # Sorted top-to-bottom: BTN_OK (y=12) comes before TXT_NAME (y=40)
        self.assertEqual(doc.trees[t_dlg].objects[0].ob_head, 2)

        # Alert 30-char warning vs >40-char error
        alert_str, warns = doc.add_alert("WARN_ST", 1, ["This line has thirty four chars!!"], ["OK"])
        self.assertIn("[1][", alert_str)
        self.assertEqual(len(warns), 1)
        with self.assertRaises(Exception):
            doc.add_alert("TOO_LONG", 3, ["X" * 41], ["OK"])

        # Binary .RSC round-trip & rsh_rssize verification
        blob = doc.compile_rsc()
        rssize = struct.unpack_from("<H", blob, 34)[0]
        self.assertEqual(rssize, len(blob))
        parsed = RCSDocument.parse_rsc(blob)
        self.assertEqual(len(parsed.trees), 1)
        self.assertEqual(parsed.trees[0].objects[1].ob_spec.te_ptext, "Zoe")
        self.assertEqual(parsed.trees[0].objects[2].ob_spec, "OK")
        self.assertTrue(parsed.trees[0].objects[-1].ob_flags & aes_mod.LASTOB)

        self.assertIn("#define BTN_OK", doc.export_def())
        self.assertIn("rs_object", doc.export_rsh())
        dfn = doc.export_dfn()
        self.assertGreater(struct.unpack_from("<H", dfn, 0)[0], 0)

    def test_dri_os_define_rwed_vconsole_isam_sid_cpnet_iff_arexx(self) -> None:
        env = DRIEnvironment()
        # DEFINE up to 99 levels
        for i in range(98):
            env.define_prefix(f"P{i}", f"P{i+1}:")
        env.define_prefix("P98", "/zoe/root")
        self.assertEqual(env.resolve_path("P0:file.txt"), "/zoe/root/file.txt")

        # FlexOS 128-character prefix target boundary
        env.define_prefix("a:", "x" * 128)
        self.assertEqual(env.resolve_path("a:"), "x" * 128)
        with self.assertRaises(DRIError):
            env.define_prefix("a:", "x" * 129)

        # 100-level cycle error
        env.define_prefix("CYCA", "CYCB:")
        env.define_prefix("CYCB", "CYCA:")
        with self.assertRaisesRegex(DRIError, "99"):
            env.resolve_path("CYCA:x")

        # RWED security & locks
        fsw = env.encode_rwed(owner="RWED", group="RE", world="R")
        env.set_rwed("SYS:/secret", fsw, owner="zoe", group="sisters")
        self.assertTrue(env.check_access("SYS:/secret", "zoe", "sisters", "W"))
        self.assertFalse(env.check_access("SYS:/secret", "gemma", "sisters", "W"))
        self.assertTrue(env.check_access("SYS:/secret", "gemma", "sisters", "RW", reduced_access=True))
        with self.assertRaises(PermissionErrorDRI):
            env.require_access("SYS:/secret", "guest", "other", "W")

        env.lock_range("DATA", 0, 16, "zoe", mode=1, record_size=16)
        with self.assertRaises(LockConflictError):
            env.lock_range("DATA", 8, 16, "gemma", mode=1)
        env.unlock_range("DATA", 0, 16, "zoe")

        # VCONSOLE
        vc0 = env.open_vconsole("vc000", cols=40, rows=10)
        vc1 = env.open_vconsole("vc001", cols=40, rows=10, parent_name="vc000")
        vc0.write("Zoe Base\n")
        vc1.write("Child Console")
        self.assertIn("Child Console", env.switch_vconsole("vc001").read_screen())
        with self.assertRaises(DRIError):
            env.order_vconsole("vc000", to_top=True)

        # Access Manager B-tree ISAM (150 keys + deletions + invariants)
        isam = env.isam
        for k in range(150):
            isam.insert(k, f"val-{k}")
        self.assertTrue(isam.verify_invariants())
        for k in range(0, 150, 2):
            self.assertTrue(isam.delete(k))
        self.assertTrue(isam.verify_invariants())
        self.assertEqual(isam.search(41), "val-41")
        self.assertIsNone(isam.search(40))
        self.assertEqual(len(isam.range_scan(11, 19)), 5)
        with self.assertRaises(DRIError):
            isam.add_key("KEY", drn=0)
        with self.assertRaises(DRIError):
            isam.add_key("K" * 49, drn=1)
        self.assertEqual(isam.set_lock(1, 2, 5, "zoe"), 0)
        self.assertEqual(isam.set_lock(1, 2, 5, "eliza"), 1)

        # SIDDebugger
        sid = env.sid
        sid.add_symbol("START", 0x0100)
        sid.set_breakpoint("START", count=2)
        res = sid.step_trace([0x0100, 0x0102, 0x0100, 0x0104])
        self.assertEqual(len(res["breaks"]), 1)
        self.assertEqual(res["breaks"][0]["addr"], 0x0100)
        self.assertEqual(len(sid.get_histogram()), 64)
        self.assertEqual(sid.get_traceback()[0]["addr"], 0x0100)

        # CP/NET
        env.cpnet.register_node(0, "HOST")
        env.cpnet.register_node(1, "SISTER")
        env.cpnet.map_drive(1, "C:", 0)
        env.cpnet.send_msg(1, 0, b"PING")
        inbox = env.cpnet.poll_inbox(0)
        self.assertEqual(inbox[0]["payload"], b"PING")

        # IFF odd-chunk padding
        iff_blob = iff_encode("ZOE ", [("ODD ", b"12345"), ("EVEN", b"ABCD")])
        ftype, chunks = iff_decode(iff_blob)
        self.assertEqual(ftype, "ZOE ")
        self.assertEqual(chunks, [("ODD ", b"12345"), ("EVEN", b"ABCD")])

        # ARexx IPC
        env.register_port("WORDCHART.1", lambda cmd, pl: f"{cmd}:{pl.get('title', '')}")
        resp = env.ipc_send("WORDCHART.1", "SET_TITLE", {"title": "Honeycomb"})
        self.assertIs(resp["ok"], True)
        self.assertEqual(resp["rc"], 0)
        self.assertEqual(resp["status"], "OK")
        self.assertEqual(resp["result"], "SET_TITLE:Honeycomb")

        resp_no_res = env.ipc_send(
            "WORDCHART.1", "SET_TITLE", {"title": "Honeycomb"}, want_result=False
        )
        self.assertIs(resp_no_res["ok"], True)
        self.assertEqual(resp_no_res["rc"], 0)
        self.assertEqual(resp_no_res["status"], "OK")
        self.assertIsNone(resp_no_res["result"])

        env.register_port(
            "DRAW_PLUS",
            lambda cmd, pl: {"ok": True, "cmd": cmd, "count": pl.get("n", 0)},
        )
        dict_resp = env.ipc_send("draw_plus", "IMPORT", {"n": 3})
        self.assertIs(dict_resp["ok"], True)
        self.assertEqual(dict_resp["rc"], 0)
        self.assertEqual(dict_resp["status"], "OK")
        self.assertEqual(dict_resp["result"], {"ok": True, "cmd": "IMPORT", "count": 3})

        missing_resp = env.ipc_send("NO_SUCH_PORT", "PING", {})
        self.assertIs(missing_resp["ok"], False)
        self.assertEqual(missing_resp["rc"], 10)
        self.assertEqual(missing_resp["status"], "ERROR")
        self.assertIsNone(missing_resp["result"])
        self.assertIn("not found", missing_resp["error"])

        def _boom(cmd: str, pl: dict) -> None:
            raise RuntimeError("boom")

        env.register_port("FAIL_PORT", _boom)
        exc_resp = env.ipc_send("FAIL_PORT", "CRASH", {})
        self.assertIs(exc_resp["ok"], False)
        self.assertEqual(exc_resp["rc"], 20)
        self.assertEqual(exc_resp["status"], "ERROR")
        self.assertIsNone(exc_resp["result"])
        self.assertIn("boom", exc_resp["error"])

        env.register_port("SOFT_FAIL_OK", lambda cmd, pl: {"ok": False})
        soft_ok_resp = env.ipc_send("SOFT_FAIL_OK", "CHECK", {})
        self.assertIs(soft_ok_resp["ok"], False)
        self.assertEqual(soft_ok_resp["rc"], 5)
        self.assertEqual(soft_ok_resp["status"], "ERROR")
        self.assertEqual(soft_ok_resp["result"], {"ok": False})
        self.assertIn("returned failure", soft_ok_resp["error"])

        soft_ok_no_res = env.ipc_send("SOFT_FAIL_OK", "CHECK", {}, want_result=False)
        self.assertIs(soft_ok_no_res["ok"], False)
        self.assertEqual(soft_ok_no_res["rc"], 5)
        self.assertIsNone(soft_ok_no_res["result"])

        env.register_port("SOFT_FAIL_RC", lambda cmd, pl: {"rc": 7, "error": "bad args"})
        soft_rc_resp = env.ipc_send("SOFT_FAIL_RC", "RUN", {})
        self.assertIs(soft_rc_resp["ok"], False)
        self.assertEqual(soft_rc_resp["rc"], 7)
        self.assertEqual(soft_rc_resp["status"], "ERROR")
        self.assertEqual(soft_rc_resp["error"], "bad args")
        self.assertEqual(soft_rc_resp["result"], {"rc": 7, "error": "bad args"})

        env.register_port("BOOL_RC_PORT", lambda cmd, pl: {"rc": True})
        bool_rc_resp = env.ipc_send("BOOL_RC_PORT", "TEST", {})
        self.assertIs(bool_rc_resp["ok"], True)
        self.assertEqual(bool_rc_resp["rc"], 0)
        self.assertEqual(bool_rc_resp["status"], "OK")


class TestM1FontwareAndZoeMono(unittest.TestCase):
    def test_zoemono_regular_cursive_italic_ligatures_and_maker(self) -> None:
        fm = FontManager()
        self.assertIn("ZoeMono", fm.list_fonts())
        self.assertIn("ZoeMono Italic", fm.list_fonts())

        reg = fm.get_font("ZoeMono")
        ita = fm.get_font("ZoeMono Italic")
        self.assertEqual(reg.source_origin, "from_scratch_mathematical_zoemono")
        # All 95 printable ASCII characters present
        for code in range(32, 127):
            ch = chr(code)
            self.assertIn(ch, reg.glyphs)
            self.assertIn(ch, ita.glyphs)

        # True cursive italic differs structurally from upright on a/g/f/l
        for ch in ("a", "g", "f", "l"):
            self.assertNotEqual(reg.glyphs[ch], ita.glyphs[ch])

        # Multi-cell programming ligatures
        shaped = fm.shape_text("a -> b => c != d === e")
        tokens = [t[0] for t in shaped]
        for lig in ("->", "=>", "!=", "==="):
            self.assertIn(lig, tokens)
            item = next(x for x in shaped if x[0] == lig)
            self.assertEqual(item[2], len(lig) * reg.metrics.cell_w)

        # Switcher
        fm.switch_font("ZoeMono Italic")
        self.assertEqual(fm.get_active_font().name, "ZoeMono Italic")

        # Font Maker + save (.FNT + .json) + load round-trip
        custom = fm.create_custom_font(
            "SisterSans",
            cell_w=6,
            cell_h=8,
            glyphs={"A": ["..##..", ".#..#.", "######", "#....#", "#....#", "#....#", "......", "......"]},
        )
        edited_Z = ["######", "....#.", "...#..", "..#...", ".#....", "######", "......", "......"]
        fm.edit_glyph("SisterSans", "Z", edited_Z)

        with tempfile.TemporaryDirectory() as tmp:
            out_fnt = fm.save_font("SisterSans", str(Path(tmp) / "SISTER.FNT"))
            self.assertTrue(Path(out_fnt).exists())
            self.assertTrue(Path(out_fnt).with_suffix(".json").exists())

            fm2 = FontManager()
            loaded = fm2.load_font(out_fnt)
            self.assertEqual(loaded.name, "SisterSans")
            self.assertEqual(loaded.glyphs["Z"], edited_Z)
            self.assertEqual(loaded.glyphs["A"], custom.glyphs["A"])

            # Extended 152-byte GEM 3.1 .FNT round-trip
            ext_bytes = FontwareEngine.encode_fnt(reg, extended=True)
            ext_face = FontwareEngine.decode_fnt(ext_bytes)
            self.assertEqual(ext_face.glyphs["A"], reg.glyphs["A"])
            self.assertEqual(ext_face.glyphs["0"], reg.glyphs["0"])

            # Save & load ZoeMono itself (.FNT + .json preserves ligatures)
            zoe_fnt = fm.save_font("ZoeMono", str(Path(tmp) / "ZOEMONO.FNT"))
            fm3 = FontManager()
            zoe_loaded = fm3.load_font(zoe_fnt)
            self.assertIn("->", zoe_loaded.ligatures)
            self.assertEqual(zoe_loaded.glyphs["A"], reg.glyphs["A"])

    def test_rcs_merge_aes_rsrc_load_and_sid_passpoint_cap(self) -> None:
        d1 = RCSDocument()
        d1.add_tree("T1", kind=TREE_MENU)
        d2 = RCSDocument()
        d2.add_tree("T2", kind=TREE_PANEL)
        d2.add_free_string("MSG_HI", "Hello Honeycomb")
        d1.merge(d2)
        self.assertEqual(len(d1.trees), 2)
        blob = d1.compile_rsc()
        aes = AESKernel()
        self.assertEqual(aes.rsrc_load(blob), 1)
        self.assertEqual(aes.rsrc_gaddr(aes_mod.R_FRSTR, 0), "Hello Honeycomb")

        sid = SIDDebugger()
        for i in range(8):
            sid.set_breakpoint(0x1000 + i * 2)
        with self.assertRaises(DRIError):
            sid.set_breakpoint(0x2000)

        bus = CPNetBus()
        bus.register_node(0, "ZOE")
        bus.register_node(1, "GEMMA")
        bus.register_node(2, "LUMEN")
        self.assertEqual(bus.broadcast(0, b"SYNC"), 2)
        self.assertEqual(bus.poll_inbox(1)[0]["payload"], b"SYNC")
        self.assertEqual(bus.poll_inbox(2)[0]["payload"], b"SYNC")


class TestM1RemediationAndEdgeCases(unittest.TestCase):
    def test_isam_missing_key_root_collapse_and_500_step_fuzz(self) -> None:
        # Exact minimal reproduction from Iteration 1 review
        isam = AccessManagerISAM(order=4)
        for k in (10, 20, 30, 40):
            isam.insert(k, f"v{k}")
        self.assertTrue(isam.delete(40))
        self.assertTrue(isam.verify_invariants())
        # Deleting missing key 99 must collapse empty non-leaf root cleanly
        self.assertFalse(isam.delete(99))
        self.assertTrue(isam.verify_invariants())
        # Subsequent deletes must succeed without IndexError
        for k in (10, 20, 30):
            self.assertTrue(isam.delete(k))
            self.assertTrue(isam.verify_invariants())
        self.assertEqual(len(isam), 0)

        # verify_invariants must reject a non-leaf root with 0 keys
        bad = AccessManagerISAM(order=4)
        bad.root.leaf = False
        bad.root.children = [bad.root.__class__(bad.t, leaf=True)]
        self.assertFalse(bad.verify_invariants())

        # Deterministic 500-step randomized insert/delete fuzz vs dict oracle
        rng = random.Random(20261127)
        fuzz_isam = AccessManagerISAM(order=4)
        oracle: dict[int, int] = {}
        for step in range(500):
            k = rng.randint(0, 120)
            if rng.random() < 0.55:
                fuzz_isam.insert(k, step)
                oracle[k] = step
            else:
                expected_del = k in oracle
                actual_del = fuzz_isam.delete(k)
                self.assertEqual(actual_del, expected_del)
                oracle.pop(k, None)
            self.assertTrue(
                fuzz_isam.verify_invariants(),
                f"B-tree invariant violated at fuzz step {step}",
            )
            self.assertEqual(len(fuzz_isam), len(oracle))
            if step % 25 == 0:
                lo, hi = sorted((rng.randint(0, 120), rng.randint(0, 120)))
                expected_scan = sorted((ok, ov) for ok, ov in oracle.items() if lo <= ok <= hi)
                self.assertEqual(fuzz_isam.range_scan(lo, hi), expected_scan)

        # Drain all remaining keys
        for k in list(oracle):
            self.assertTrue(fuzz_isam.delete(k))
            self.assertTrue(fuzz_isam.verify_invariants())
        self.assertEqual(len(fuzz_isam), 0)

    def test_vdi_ndc_arc_pieslice_ellarc_ellpie_scaling(self) -> None:
        ws = VDIWorkstation(width=200, height=200)
        ws.set_coord_mode("NDC")
        ws.vsl_color(2)
        ws.vsf_interior(vdi_mod.FIS_SOLID)
        ws.vsf_color(3)

        # Expected RC center ~(100, 99), scaled radius round(8000 / 32767 * 199) == 49
        expected_r = int(round((8000 / 32767.0) * 199))
        self.assertEqual(expected_r, 49)

        ws.v_arc(16384, 16384, 8000, 0, 900)
        arc_rec = ws.metafile_records[-1]
        self.assertEqual((arc_rec.command, arc_rec.subcommand), (11, 2))
        self.assertEqual(arc_rec.points[1], (expected_r, 0))
        arc_lit = sum(
            1 for y in range(40, 110) for x in range(100, 165)
            if ws.framebuffer[y * 200 + x] == 2
        )
        self.assertGreater(arc_lit, 10)

        ws.v_clrwk()
        ws.v_pieslice(16384, 16384, 8000, 0, 900)
        pie_rec = ws.metafile_records[-1]
        self.assertEqual((pie_rec.command, pie_rec.subcommand), (11, 3))
        self.assertEqual(pie_rec.points[1], (expected_r, 0))
        self.assertEqual(ws.framebuffer[80 * 200 + 120], 3)

        ws.v_clrwk()
        ws.v_ellarc(16384, 16384, 8000, 4000, 0, 900)
        ellarc_rec = ws.metafile_records[-1]
        self.assertEqual((ellarc_rec.command, ellarc_rec.subcommand), (11, 6))
        self.assertEqual(ellarc_rec.points[1], (expected_r, int(round((4000 / 32767.0) * 199))))
        ellarc_lit = sum(
            1 for y in range(60, 110) for x in range(100, 160)
            if ws.framebuffer[y * 200 + x] == 2
        )
        self.assertGreater(ellarc_lit, 10)

        ws.v_clrwk()
        ws.v_ellpie(16384, 16384, 8000, 4000, 0, 900)
        ellpie_rec = ws.metafile_records[-1]
        self.assertEqual((ellpie_rec.command, ellpie_rec.subcommand), (11, 7))
        self.assertEqual(ellpie_rec.points[1], (expected_r, int(round((4000 / 32767.0) * 199))))
        self.assertEqual(ws.framebuffer[88 * 200 + 120], 3)

        # Non-square aspect consistency with v_ellipse
        ws_rect = VDIWorkstation(width=200, height=100)
        ws_rect.set_coord_mode("NDC")
        ws_rect.v_ellipse(16383, 16383, 8000, 8000)
        ell_pts = ws_rect.metafile_records[-1].points
        ws_rect.v_ellarc(16383, 16383, 8000, 8000, 0, 1800)
        self.assertEqual(ws_rect.metafile_records[-1].points, ell_pts)
        ws_rect.v_arc(16383, 16383, 8000, 0, 1800)
        self.assertEqual(ws_rect.metafile_records[-1].points[1], (49, 0))

    def test_vdi_justified_bez_holes_md_xor_and_rotated_styled_text(self) -> None:
        # 1. v_justified spacing & GDP (11, 10) metafile
        ws_nat = VDIWorkstation(width=300, height=60)
        ws_nat.vst_color(1)
        ws_nat.v_gtext(10, 10, "A B")
        nat_max_x = max(
            x for y in range(60) for x in range(300)
            if ws_nat.framebuffer[y * 300 + x] == 1
        )

        ws_just = VDIWorkstation(width=300, height=60)
        ws_just.vst_color(1)
        ws_just.v_justified(10, 10, "A B", length=180, word_space=1, char_space=1)
        just_rec = ws_just.metafile_records[-1]
        self.assertEqual((just_rec.command, just_rec.subcommand), (11, 10))
        self.assertEqual(just_rec.points[1], (180, 0))
        just_max_x = max(
            x for y in range(60) for x in range(300)
            if ws_just.framebuffer[y * 300 + x] == 1
        )
        self.assertGreater(just_max_x, nat_max_x + 80)

        # 2. v_bez_fill concentric hole even-odd fill
        ws_bez = VDIWorkstation(width=120, height=120)
        ws_bez.vsf_interior(vdi_mod.FIS_SOLID)
        ws_bez.vsf_color(3)
        pts = [
            (10, 10), (90, 10), (90, 90), (10, 90),
            (30, 30), (70, 30), (70, 70), (30, 70),
        ]
        bezarr = [0, 0, 0, 0, 2, 0, 0, 0]
        res = ws_bez.v_bez_fill(pts, bezarr)
        self.assertEqual(res["nmove"], 1)
        self.assertEqual(ws_bez.v_get_pixel(50, 50), 0)  # Hole cut out!
        self.assertEqual(ws_bez.v_get_pixel(20, 20), 3)  # Outer ring filled!

        # 3. _fill_polygon_rc under MD_XOR with fill_perimeter=1
        ws_xor = VDIWorkstation(width=80, height=80)
        ws_xor.vswr_mode(vdi_mod.MD_XOR)
        ws_xor.vsf_interior(vdi_mod.FIS_SOLID)
        ws_xor.vsf_perimeter(1)
        ws_xor.vsf_color(5)
        ws_xor.v_fillarea([(10, 10), (40, 10), (40, 40), (10, 40)])
        self.assertEqual(ws_xor.v_get_pixel(25, 25), 5)
        self.assertEqual(ws_xor.v_get_pixel(10, 25), 5)
        self.assertEqual(ws_xor.v_get_pixel(40, 25), 5)
        self.assertEqual(ws_xor.v_get_pixel(25, 10), 5)
        self.assertEqual(ws_xor.v_get_pixel(25, 40), 5)
        # Second identical XOR fill restores blank canvas
        ws_xor.v_fillarea([(10, 10), (40, 10), (40, 40), (10, 40)])
        self.assertEqual(sum(ws_xor.framebuffer), 0)

        # 4. v_gtext rotated text (900, 1800, 2700) & combined TXT_* effects
        ws_rot = VDIWorkstation(width=240, height=240)
        ws_rot.vst_color(2)
        ws_rot.vst_effects(
            vdi_mod.TXT_THICKENED
            | vdi_mod.TXT_SKEWED
            | vdi_mod.TXT_UNDERLINED
            | vdi_mod.TXT_OUTLINED
        )
        # 90 deg CCW from (120, 120): extends upward (y < 120)
        ws_rot.vst_rotation(900)
        ws_rot.v_gtext(120, 120, "AB")
        up_lit = sum(
            1 for y in range(70, 120) for x in range(115, 160)
            if ws_rot.framebuffer[y * 240 + x] == 2
        )
        self.assertGreater(up_lit, 20)

        # 180 deg from (120, 120): extends leftward (x < 120)
        ws_rot.v_clrwk()
        ws_rot.vst_rotation(1800)
        ws_rot.v_gtext(120, 120, "AB")
        left_lit = sum(
            1 for y in range(85, 125) for x in range(70, 120)
            if ws_rot.framebuffer[y * 240 + x] == 2
        )
        self.assertGreater(left_lit, 20)

        # 270 deg CCW from (120, 120): extends downward (y > 120)
        ws_rot.v_clrwk()
        ws_rot.vst_rotation(2700)
        ws_rot.v_gtext(120, 120, "AB")
        down_lit = sum(
            1 for y in range(120, 170) for x in range(85, 125)
            if ws_rot.framebuffer[y * 240 + x] == 2
        )
        self.assertGreater(down_lit, 20)

    def test_aes_rsrc_frimg_and_form_keybd_escape_cancel(self) -> None:
        # rsrc_gaddr(R_FRIMG, ...) + R_TEDINFO / R_BITBLK round-trip
        doc = RCSDocument()
        t_idx = doc.add_tree("DLG", kind=TREE_DIALOG, width=200, height=120)
        doc.add_object(
            t_idx,
            0,
            OBJECT(
                ob_type=aes_mod.G_TEXT,
                ob_spec=TEDINFO(te_ptext="Hi"),
                ob_x=10,
                ob_y=10,
                ob_width=60,
                ob_height=16,
            ),
        )
        doc.free_images.append(BITBLK(bi_pdata=b"\xAA\x55\xFF\x00", bi_wb=2, bi_hl=2, bi_color=4))
        blob = doc.compile_rsc()

        aes = AESKernel()
        self.assertEqual(aes.rsrc_load(blob), 1)
        frimg = aes.rsrc_gaddr(aes_mod.R_FRIMG, 0)
        self.assertIsInstance(frimg, BITBLK)
        self.assertEqual(frimg.bi_pdata, b"\xAA\x55\xFF\x00")
        self.assertEqual(frimg.bi_color, 4)
        ted = aes.rsrc_gaddr(aes_mod.R_TEDINFO, 0)
        self.assertIsInstance(ted, TEDINFO)
        self.assertEqual(ted.te_ptext, "Hi")
        self.assertIsNone(aes.rsrc_gaddr(aes_mod.R_FRIMG, 99))

        # form_keybd Escape with Cancel EXIT button & ESCCANCEL flag
        dlg_tree = [
            OBJECT(-1, 1, 3, aes_mod.G_BOX, aes_mod.NONE, aes_mod.NORMAL, 0, 0, 0, 200, 100),
            OBJECT(2, -1, -1, aes_mod.G_FTEXT, aes_mod.EDITABLE, aes_mod.NORMAL, TEDINFO(te_ptext=""), 10, 10, 100, 16),
            OBJECT(3, -1, -1, aes_mod.G_BUTTON, aes_mod.SELECTABLE | aes_mod.DEFAULT | aes_mod.EXIT, aes_mod.NORMAL, "OK", 20, 60, 60, 20),
            OBJECT(0, -1, -1, aes_mod.G_BUTTON, aes_mod.SELECTABLE | aes_mod.EXIT | aes_mod.LASTOB, aes_mod.NORMAL, "Cancel", 100, 60, 60, 20),
        ]
        self.assertEqual(aes.form_keybd(dlg_tree, 1, 1, 13), (0, 2, 0))
        self.assertEqual(aes.form_keybd(dlg_tree, 1, 1, 27), (0, 3, 0))
        self.assertEqual(
            aes.form_do(dlg_tree, start_fld=1, simulated_events=[{"type": "key", "key": 27}]),
            3,
        )

        # Explicit ESCCANCEL flag takes priority over label matching
        esc_tree = [
            OBJECT(-1, 1, 2, aes_mod.G_BOX, aes_mod.NONE, aes_mod.NORMAL, 0, 0, 0, 200, 100),
            OBJECT(2, -1, -1, aes_mod.G_BUTTON, aes_mod.SELECTABLE | aes_mod.ESCCANCEL | aes_mod.EXIT, aes_mod.NORMAL, "Abort", 10, 60, 60, 20),
            OBJECT(0, -1, -1, aes_mod.G_BUTTON, aes_mod.SELECTABLE | aes_mod.EXIT | aes_mod.LASTOB, aes_mod.NORMAL, "Cancel", 100, 60, 60, 20),
        ]
        self.assertEqual(aes.form_keybd(esc_tree, 0, 0, 27), (0, 1, 0))

        # No Cancel/ESCCANCEL button -> falls back to (0, obj_idx, 0)
        no_cancel_tree = [
            OBJECT(-1, 1, 1, aes_mod.G_BOX, aes_mod.NONE, aes_mod.NORMAL, 0, 0, 0, 200, 100),
            OBJECT(0, -1, -1, aes_mod.G_BUTTON, aes_mod.SELECTABLE | aes_mod.DEFAULT | aes_mod.EXIT | aes_mod.LASTOB, aes_mod.NORMAL, "OK", 20, 60, 60, 20),
        ]
        self.assertEqual(aes.form_keybd(no_cancel_tree, 1, 1, 27), (0, 1, 0))

    def test_vdi_load_replay_vro_clip_meta_eof_and_rcs_validation(self) -> None:
        # 1. load_gem_bytes / load_img_bytes both static decode & workstation replay
        ws1 = VDIWorkstation(width=100, height=80)
        ws1.vsf_interior(vdi_mod.FIS_SOLID)
        ws1.vsf_color(4)
        ws1.v_bar(10, 10, 40, 35)
        ws1.vsl_color(2)
        ws1.v_pline([(5, 5), (90, 70)])
        ws1.v_circle(70, 25, 10)
        gem_blob = ws1.to_gem_bytes()
        img_blob = ws1.to_img_bytes()

        static_gem = VDIWorkstation.load_gem_bytes(gem_blob)
        self.assertEqual(len(static_gem["records"]), len(ws1.metafile_records))
        static_img = VDIWorkstation.load_img_bytes(img_blob)
        self.assertEqual((static_img["width"], static_img["height"]), (100, 80))

        ws2 = VDIWorkstation(width=100, height=80)
        ws2.load_gem_bytes(gem_blob)
        self.assertEqual(ws2.framebuffer, ws1.framebuffer)

        ws3 = VDIWorkstation(width=100, height=80)
        ws3.load_img_bytes(img_blob)
        self.assertEqual(ws3.framebuffer, ws1.framebuffer)

        # 2. decode_gem_metafile rejects trailing garbage after 0xFFFF EOF & truncated tails
        with self.assertRaisesRegex(ValueError, "Trailing garbage"):
            decode_gem_metafile(gem_blob + b"\x00\x00")
        with self.assertRaises(ValueError):
            decode_gem_metafile(gem_blob[:-1])
        with self.assertRaises(ValueError):
            decode_gem_metafile(gem_blob[:-2] + b"\x06\x00")

        # 3. vro_cpyfm plane mismatch & out-of-bounds pre-clipping
        m1 = MFDB.create(8, 8, nplanes=1, stand=0)
        m4 = MFDB.create(8, 8, nplanes=4, stand=0)
        with self.assertRaisesRegex(VDIError, "plane mismatch"):
            ws1.vro_cpyfm(vdi_mod.S_ONLY, [0, 0, 7, 7, 0, 0, 7, 7], m1, m4)

        src = MFDB.create(8, 8, nplanes=4, stand=0)
        dst = MFDB.create(8, 8, nplanes=4, stand=0)
        assert isinstance(src.fd_addr, bytearray) and isinstance(dst.fd_addr, bytearray)
        for i in range(64):
            src.fd_addr[i] = 7
        # Negative and oversized coordinates must pre-clip cleanly without crash
        ws1.vro_cpyfm(vdi_mod.S_ONLY, [-2, -2, 5, 5, 4, 4, 11, 11], src, dst)
        self.assertEqual(dst.fd_addr[6 * 8 + 6], 7)
        self.assertEqual(dst.fd_addr[0], 0)
        # Completely offscreen copy is a safe no-op
        ws1.vro_cpyfm(vdi_mod.S_ONLY, [20, 20, 25, 25, 0, 0, 5, 5], src, dst)

        # 4. RCSDocument validation: empty compile, invalid tree kind, duplicate symbols
        empty_doc = RCSDocument()
        with self.assertRaises(RCSError):
            empty_doc.compile_rsc()

        with self.assertRaises(RCSError):
            empty_doc.add_tree("BAD_KIND", kind=999)

        doc = RCSDocument()
        t0 = doc.add_tree("MAIN_WIN", kind=TREE_DIALOG)
        with self.assertRaises(RCSError):
            doc.add_tree("main_win", kind=TREE_PANEL)
        doc.add_object(
            t0,
            0,
            OBJECT(ob_type=aes_mod.G_BUTTON, ob_spec="OK", ob_x=4, ob_y=4, ob_width=40, ob_height=16),
            symbol="BTN_SAVE",
        )
        with self.assertRaises(RCSError):
            doc.add_object(
                t0,
                0,
                OBJECT(ob_type=aes_mod.G_BUTTON, ob_spec="Cancel", ob_x=4, ob_y=24, ob_width=40, ob_height=16),
                symbol="btn_save",
            )
        with self.assertRaises(RCSError):
            doc.add_free_string("BTN_SAVE", "Dup")
        with self.assertRaises(RCSError):
            doc.add_alert("MAIN_WIN", 1, ["Hi"], ["OK"])

        other = RCSDocument()
        other.add_tree("MAIN_WIN", kind=TREE_DIALOG)
        with self.assertRaises(RCSError):
            doc.merge(other)

    def test_vdi_ndc_gem_cross_resolution_and_nonsquare_roundtrip(self) -> None:
        # 1. Cross-resolution 300x200 NDC v_bar -> to_gem_bytes() -> 150x100 load_gem_bytes()
        ws1 = VDIWorkstation(width=300, height=200)
        ws1.set_coord_mode("NDC")
        ws1.vsf_color(3)
        ws1.v_bar(0, 16384, 16384, 32767)  # top-left quadrant in NDC
        gem_ndc = ws1.to_gem_bytes()
        parsed = decode_gem_metafile(gem_ndc)
        self.assertEqual(parsed["coord_mode"], 2)  # metafile records are top-down RC

        ws2 = VDIWorkstation(width=150, height=100)
        ws2.load_gem_bytes(gem_ndc)
        top_lit = sum(
            1 for y in range(0, 50) for x in range(0, 75)
            if ws2.framebuffer[y * 150 + x] == 3
        )
        bot_lit = sum(
            1 for y in range(50, 100) for x in range(0, 75)
            if ws2.framebuffer[y * 150 + x] == 3
        )
        self.assertGreater(top_lit, 0)
        self.assertEqual(bot_lit, 0)

        # Genuine bottom-up NDC .GEM (coord_mode=0, extents=(0,0,32767,32767)) still flips Y properly
        raw_ndc_gem = encode_gem_metafile(
            [
                vdi_mod.GemMetaRecord(25, 0, (), (4,)),
                vdi_mod.GemMetaRecord(11, 1, ((0, 16384), (16384, 32767)), ()),
            ],
            coord_mode=0,
            extents=(0, 0, 32767, 32767),
        )
        ws_real_ndc = VDIWorkstation(width=150, height=100)
        ws_real_ndc.load_gem_bytes(raw_ndc_gem)
        real_top_lit = sum(
            1 for y in range(0, 50) for x in range(0, 75)
            if ws_real_ndc.framebuffer[y * 150 + x] == 4
        )
        real_bot_lit = sum(
            1 for y in range(50, 100) for x in range(0, 75)
            if ws_real_ndc.framebuffer[y * 150 + x] == 4
        )
        self.assertGreater(real_top_lit, 0)
        self.assertEqual(real_bot_lit, 0)

        # 2. Non-square 400x200 & 160x320 NDC round-trip for circle, arc, pieslice, ellarc, ellpie
        for w, h in ((400, 200), (160, 320)):
            cases = (
                ("v_circle", lambda ws: ws.v_circle(16384, 16384, 8000)),
                ("v_arc", lambda ws: ws.v_arc(16384, 16384, 8000, 0, 900)),
                ("v_pieslice", lambda ws: ws.v_pieslice(16384, 16384, 8000, 900, 1800)),
                ("v_ellarc", lambda ws: ws.v_ellarc(16384, 16384, 10000, 6000, 1800, 2700)),
                ("v_ellpie", lambda ws: ws.v_ellpie(16384, 16384, 10000, 6000, 2700, 3600)),
            )
            for label, draw_fn in cases:
                c1 = VDIWorkstation(width=w, height=h)
                c1.set_coord_mode("NDC")
                c1.vsl_color(2)
                c1.vsf_interior(vdi_mod.FIS_SOLID)
                c1.vsf_color(5)
                draw_fn(c1)

                c2 = VDIWorkstation(width=w, height=h)
                c2.load_gem_bytes(c1.to_gem_bytes())
                diffs = sum(a != b for a, b in zip(c1.framebuffer, c2.framebuffer))
                self.assertEqual(diffs, 0, f"{label} on {w}x{h} NDC replay had {diffs} pixel diffs")

    def test_aes_rsrc_load_corrupt_empty_and_missing_returns_zero_preserving_prior(self) -> None:
        doc = RCSDocument()
        doc.add_free_string("GREET", "KeepMe")
        valid_blob = doc.compile_rsc()

        aes = AESKernel()
        self.assertEqual(aes.rsrc_load(valid_blob), 1)
        self.assertEqual(aes.rsrc_gaddr(aes_mod.R_FRSTR, 0), "KeepMe")

        self.assertEqual(aes.rsrc_load(b"corrupt\x00\x01\x02"), 0)
        self.assertEqual(aes.rsrc_load(b""), 0)
        with tempfile.TemporaryDirectory() as tmp:
            missing_path = Path(tmp) / "nonexistent.rsc"
            self.assertEqual(aes.rsrc_load(str(missing_path)), 0)
            corrupt_path = Path(tmp) / "bad.rsc"
            corrupt_path.write_bytes(b"\x00\x01\x02")
            self.assertEqual(aes.rsrc_load(str(corrupt_path)), 0)
            self.assertEqual(aes.rsrc_load(tmp), 0)  # directory path

        # Prior loaded resource remains intact after failed rsrc_load calls
        self.assertEqual(aes.rsrc_gaddr(aes_mod.R_FRSTR, 0), "KeepMe")


if __name__ == "__main__":
    unittest.main()
