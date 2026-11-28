"""Comprehensive unit & integration tests for Milestone M2 — Creative Studio Expansion (F7–F11)."""

from __future__ import annotations

import ast
import hashlib
import io
import json
import math
import os
import pathlib
import struct
import tempfile
import time
import unittest
import wave
import zlib

from zoe_frontier_os.core.dri_os import iff_decode
from zoe_frontier_os.core.vdi import decode_gem_img, decode_gem_metafile
from zoe_frontier_os.docs_library import DOC_CATEGORIES, DocsLibrary, DocsTeacher
from zoe_frontier_os.docs_library.verify_invariants import verify_invariants
from zoe_frontier_os import studio as studio_pkg
from zoe_frontier_os.studio import (
    BASIC_SAMPLES,
    BasicError,
    BasicInterpreter,
    CANONICAL_SISTER_VOICES,
    DEFAULT_KALEIDOSCOPE_PALETTE,
    DrawingStudio,
    FORTH_SAMPLES,
    ForthError,
    ForthVM,
    KALEIDOSCOPE_PALETTES,
    KALEIDOSCOPE_PRESETS,
    KaleidoscopeCanvas,
    KaleidoscopeEngine,
    LIST_LESSONS,
    LogoError,
    LogoLimitError,
    LogoRuntimeError,
    LogoSyntaxError,
    MULTITRACK_PRESETS,
    MultiTrackSIDComposer,
    RETRO_LANGS_ATTRIBUTION,
    SIDEngine,
    SIDSongProject,
    SIDTrack,
    SID_MULTITRACK_PRESETS,
    SISTER_TRACK_DEFAULTS,
    TURTLE_LESSONS,
    TurtleArc,
    TurtleEngine,
    TurtleSegment,
)


_REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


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
        }
        for key, val in overrides.items():
            pathlib.Path(val).parent.mkdir(parents=True, exist_ok=True)
            if key != "HONEYCOMB_REGISTRY_PATH":
                pathlib.Path(val).mkdir(parents=True, exist_ok=True)
            os.environ[key] = val

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._env_backup)
        self._tmpdir.cleanup()
        super().tearDown()


def _wav_rms(wav_bytes: bytes) -> tuple[int, int, float]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sr = wf.getframerate()
        n = wf.getnframes()
        frames = wf.readframes(n)
    samples = struct.unpack(f"<{n}h", frames) if n else ()
    rms = math.sqrt(sum(s * s for s in samples) / max(1, len(samples)))
    return sr, n, rms


def _decode_png_rgb_samples(png_bytes: bytes) -> list[tuple[int, int, int]]:
    """Minimal PNG IDAT parser for verifying vs_color 0..1000 palette scaling."""
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    pos = 8
    width = 0
    height = 0
    idat_parts: list[bytes] = []
    while pos + 8 <= len(png_bytes):
        length = struct.unpack(">I", png_bytes[pos : pos + 4])[0]
        ctype = png_bytes[pos + 4 : pos + 8]
        data = png_bytes[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height = struct.unpack(">II", data[:8])
        elif ctype == b"IDAT":
            idat_parts.append(data)
        elif ctype == b"IEND":
            break
    raw = zlib.decompress(b"".join(idat_parts))
    stride = 1 + width * 4
    colors: list[tuple[int, int, int]] = []
    for y in range(height):
        off = y * stride + 1
        for x in range(width):
            p = off + x * 4
            colors.append((raw[p], raw[p + 1], raw[p + 2]))
    return colors


class TestKaleidoscopeM7(_IsolatedEnvMixin, unittest.TestCase):
    def test_symmetry_mirror_and_bresenham_interpolation(self) -> None:
        kal = KaleidoscopeEngine(width=65, height=65, sectors=4, mirror=True, brush_radius=1, color_index=3)
        self.assertIsInstance(kal, KaleidoscopeCanvas)
        # Draw a horizontal offset stroke; 4 sectors + mirror => 8 symmetric arms
        state = kal.stroke(42, 36, 56, 48)
        self.assertGreater(state["nonzero_pixels"], 40)
        # Verify exact 4-way & mirror pixel symmetry around center (32, 32)
        px = kal._pixels
        w = kal.width
        for y in range(kal.height):
            for x in range(kal.width):
                c = px[y * w + x]
                dx = x - 32
                dy = y - 32
                # Mirror across y=32 and x=32 and diagonal x=y
                self.assertEqual(px[(32 - dy) * w + (32 + dx)], c)
                self.assertEqual(px[(32 + dy) * w + (32 - dx)], c)
                self.assertEqual(px[(32 + dx) * w + (32 + dy)], c)

        # Chiral non-mirrored 6-fold symmetry
        kal2 = KaleidoscopeEngine(width=65, height=65, sectors=6, mirror=False, brush_radius=2, color_index=5)
        kal2.stroke(32, 32, 58, 36)
        # Point (58, 36) rotated by 60 deg around (32,32) must be set, while its mirror (58, 28) is 0
        self.assertEqual(kal2._pixels[36 * 65 + 58], 5)
        self.assertEqual(kal2._pixels[28 * 65 + 58], 0)

    def test_undo_redo_clear_and_palette_cycling(self) -> None:
        kal = KaleidoscopeEngine(width=64, height=64, sectors=8, mirror=True)
        self.assertFalse(kal.undo())
        self.assertFalse(kal.redo())

        s1 = kal.stroke(32, 32, 50, 40, color=1, radius=2)
        n1 = s1["nonzero_pixels"]
        self.assertGreater(n1, 0)
        self.assertTrue(s1["can_undo"])

        s2 = kal.stroke(32, 32, 48, 52, color=2, radius=2)
        self.assertGreater(s2["nonzero_pixels"], n1)

        self.assertTrue(kal.undo())
        self.assertEqual(kal.get_state()["nonzero_pixels"], n1)
        self.assertTrue(kal.get_state()["can_redo"])
        self.assertTrue(kal.redo())
        self.assertEqual(kal.get_state()["nonzero_pixels"], s2["nonzero_pixels"])

        # Palette cycling changes PNG output without changing pixel indices or losing background
        png_before = kal.to_png_bytes()
        pal_before = list(kal.palette)
        kal.cycle_palette(shift=3)
        self.assertEqual(kal.palette[0], pal_before[0])
        self.assertNotEqual(kal.palette, pal_before)
        png_after = kal.to_png_bytes()
        self.assertNotEqual(png_before, png_after)

        # render_cycle_frames preserves palette non-destructively
        saved = list(kal.palette)
        frames = kal.render_cycle_frames(count=4, shift=2)
        self.assertEqual(len(frames), 4)
        self.assertEqual(len({hashlib.sha256(f).hexdigest() for f in frames}), 4)
        self.assertEqual(kal.palette, saved)

        cleared = kal.clear()
        self.assertEqual(cleared["nonzero_pixels"], 0)
        self.assertTrue(kal.undo())
        self.assertEqual(kal.get_state()["nonzero_pixels"], s2["nonzero_pixels"])

    def test_vdi_color_scaling_exports_presets_and_promote(self) -> None:
        kal = KaleidoscopeEngine(width=64, height=64, sectors=8, mirror=True)
        kal.stroke(32, 32, 32, 32, color=1, radius=2)
        png = kal.to_png_bytes(show_guides=False)
        rgb_samples = _decode_png_rgb_samples(png)
        expected_bg = DEFAULT_KALEIDOSCOPE_PALETTE[0]
        expected_c1 = DEFAULT_KALEIDOSCOPE_PALETTE[1]
        self.assertIn(expected_bg, rgb_samples)
        self.assertIn(expected_c1, rgb_samples)

        gem = kal.export_gem()
        gem_info = decode_gem_metafile(gem)
        self.assertGreater(len(gem_info["records"]), 0)

        img = kal.export_img()
        img_info = decode_gem_img(img)
        self.assertEqual(img_info["width"], 64)
        self.assertEqual(img_info["height"], 64)
        self.assertEqual(img_info["planes"], 4)

        # Presets + JSON-safe state + promote_to_drawing_studio
        presets = kal.list_presets()
        self.assertGreaterEqual(len(presets), 4)
        for p in presets:
            st = kal.apply_preset(p["id"])
            self.assertGreater(st["nonzero_pixels"], 0)
            serialized = json.dumps(st)
            self.assertIn(p["id"], serialized)

        sprite = DrawingStudio(24, 21, mode="multicolor")
        promoted = kal.promote_to_drawing_studio(sprite, layer_name="mandala")
        self.assertIn("mandala", promoted.layers)
        comp = promoted.composite_pixels()
        self.assertTrue(any(val != 0 for row in comp for val in row))

    def test_boundary_and_bool_rejections(self) -> None:
        with self.assertRaises(ValueError):
            KaleidoscopeEngine(width=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            KaleidoscopeEngine(width=8, height=64)
        with self.assertRaises(ValueError):
            KaleidoscopeEngine(sectors=1)
        with self.assertRaises(ValueError):
            KaleidoscopeEngine(sectors=17)
        with self.assertRaises(ValueError):
            KaleidoscopeEngine(sectors=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            KaleidoscopeEngine(brush_radius=0)
        with self.assertRaises(ValueError):
            KaleidoscopeEngine(brush_radius=17)
        with self.assertRaises(ValueError):
            KaleidoscopeEngine(brush_radius=False)  # type: ignore[arg-type]

        kal = KaleidoscopeEngine(64, 64)
        with self.assertRaises(ValueError):
            kal.stroke(float("nan"), 10, 20, 20)
        with self.assertRaises(ValueError):
            kal.stroke(10, 10, float("inf"), 20)
        with self.assertRaises(ValueError):
            kal.stroke(True, 10, 20, 20)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            kal.set_palette([(0, 0, 0)] * 3)
        with self.assertRaises(ValueError):
            kal.apply_preset("nonexistent_preset_xyz")

    def test_huge_out_of_bounds_stroke_clipped_fast(self) -> None:
        kal = KaleidoscopeEngine(64, 64, sectors=8, mirror=True, brush_radius=2, color_index=4)
        t0 = time.perf_counter()
        st = kal.stroke(0, 0, 1e8, 1e8)
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 1.0)
        self.assertGreater(st["nonzero_pixels"], 0)

        # Completely off-canvas stroke finishes fast and draws 0 pixels
        kal_oob = KaleidoscopeEngine(64, 64, sectors=4, mirror=True, brush_radius=2, color_index=4)
        t1 = time.perf_counter()
        st_oob = kal_oob.stroke(1e8, 0, 1e8, 1e8)
        self.assertLess(time.perf_counter() - t1, 1.0)
        self.assertEqual(st_oob["nonzero_pixels"], 0)

        # Expanded bbox with brush_radius > 1 allows border brush overhang to paint edge
        kal_edge = KaleidoscopeEngine(64, 64, sectors=2, mirror=False, brush_radius=4, color_index=6)
        st_edge = kal_edge.stroke(-2, 32, -2, 32)
        self.assertGreater(st_edge["nonzero_pixels"], 0)


class TestTurtleGraphicsM7(_IsolatedEnvMixin, unittest.TestCase):
    def test_motion_pen_variables_control_and_exports(self) -> None:
        tur = TurtleEngine(width=320, height=240, seed=1967)
        prog = (
            'MAKE "side 50\n'
            "SETBG 0 SETPC 4 SETPENSIZE 2\n"
            "REPEAT 4 [FD :side RT 90]\n"
            "PU SETXY -40 -40 SETH 90 PD\n"
            "ARC 90 30\n"
            "IFELSE 3 > 2 [PRINT \"YES] [PRINT \"NO]\n"
            "HOME"
        )
        res = tur.run(prog)
        self.assertTrue(res["ok"], res["error"])
        self.assertEqual(len(res["segments"]), 5)  # 4 square edges + HOME with pen down
        self.assertEqual(len(res["arcs"]), 1)
        self.assertEqual(res["output"], ["YES"])
        self.assertAlmostEqual(res["turtle"]["x"], 0.0, places=3)
        self.assertAlmostEqual(res["turtle"]["y"], 0.0, places=3)
        self.assertAlmostEqual(res["turtle"]["heading"], 0.0, places=3)
        json.dumps(res)  # Must be JSON-safe

        png = tur.to_png_bytes()
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        gem = tur.export_gem()
        recs = decode_gem_metafile(gem)["records"]
        self.assertGreater(len(recs), 0)

    def test_learnable_procedures_local_scope_and_recursion(self) -> None:
        tur = TurtleEngine(width=320, height=240)
        # Define a procedure in one run, invoke it across subsequent runs
        def_res = tur.run(
            "TO BOX :len\n"
            '  LOCALMAKE "step :len\n'
            "  REPEAT 4 [FD :step RT 90]\n"
            "END"
        )
        self.assertTrue(def_res["ok"], def_res["error"])
        self.assertIn("BOX", def_res["procedures"])

        call_res = tur.run("BOX 40")
        self.assertTrue(call_res["ok"], call_res["error"])
        self.assertEqual(len(call_res["segments"]), 4)
        self.assertNotIn("STEP", tur.globals)

        # Recursive KOCH snowflake
        res_koch = tur.run_lesson("koch_snowflake")
        self.assertTrue(res_koch["ok"], res_koch["error"])
        self.assertEqual(len(res_koch["segments"]), 3 * (4 ** 3))
        self.assertIn("KOCH", res_koch["procedures"])

    def test_all_builtin_lessons_and_deterministic_random(self) -> None:
        self.assertGreaterEqual(len(LIST_LESSONS), 6)
        for lesson_id in TURTLE_LESSONS:
            tur = TurtleEngine(width=320, height=240)
            res = tur.run_lesson(lesson_id)
            self.assertTrue(res["ok"], f"{lesson_id} failed: {res['error']}")
            self.assertGreater(len(res["segments"]), 0, f"{lesson_id} drew 0 segments")

        t1 = TurtleEngine(seed=42)
        t2 = TurtleEngine(seed=42)
        r1 = t1.run("REPEAT 5 [PRINT RANDOM 100 FD 10]")
        r2 = t2.run("REPEAT 5 [PRINT RANDOM 100 FD 10]")
        self.assertEqual(r1["output"], r2["output"])

    def test_step_and_recursion_limits_and_syntax_errors(self) -> None:
        tur = TurtleEngine(max_steps=200, max_depth=12)
        inf_repeat = tur.run("REPEAT 5000 [FD 1 RT 1]")
        self.assertFalse(inf_repeat["ok"])
        self.assertIn("max_steps", inf_repeat["error"])

        inf_rec = tur.run("TO LOOP FOREVER\nEND")
        self.assertTrue(inf_rec["ok"])  # no-op with 0 args + body END? Wait: FOREVER is in body
        tur.reset(clear_procedures=True)
        rec_res = tur.run("TO INF\n  INF\nEND\nINF")
        self.assertFalse(rec_res["ok"])
        self.assertIn("max_depth", rec_res["error"])

        bad_syntax = tur.run("TO BROKEN :x\n  FD :x")
        self.assertFalse(bad_syntax["ok"])
        self.assertIn("END", bad_syntax["error"])

        bad_rt = tur.run("FD :missing_var")
        self.assertFalse(bad_rt["ok"])
        self.assertIn("Undefined", bad_rt["error"])

    def test_huge_fd_clipping_and_tiny_arc_guard(self) -> None:
        tur = TurtleEngine(160, 120)
        res = tur.run("SETPC 3 FD 100000000")
        self.assertTrue(res["ok"], res["error"])
        t0 = time.perf_counter()
        png = tur.to_png_bytes()
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 1.0)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))

        # Verify clipped ray reached the top edge (y=0, x=round(79.5)=80)
        ws_ray = tur.render_vdi(draw_turtle=False)
        self.assertEqual(ws_ray.framebuffer[0 * 160 + 80], 3)
        self.assertEqual(ws_ray.framebuffer[59 * 160 + 80], 3)

        # Diagonal viewport-crossing segment from OOB to OOB renders intersection cleanly
        tur_diag = TurtleEngine(160, 120)
        tur_diag.run("SETBG 0 SETPC 5 PU SETXY -200 -200 PD SETXY 200 200")
        ws_diag = tur_diag.render_vdi(draw_turtle=False)
        diag_pixels = sum(1 for p in ws_diag.framebuffer if p == 5)
        self.assertGreater(diag_pixels, 80)

        # Tiny ARC (< 0.05 deg) must not wrap into a 360-degree circle
        tur_tiny = TurtleEngine(200, 200)
        tur_tiny.run("SETBG 0 SETPC 2 ARC 0.01 50")
        ws_tiny = tur_tiny.render_vdi(draw_turtle=False)
        sw_tiny = sum(
            1 for y in range(100, 200) for x in range(0, 100)
            if ws_tiny.framebuffer[y * 200 + x] == 2
        )
        total_tiny = sum(1 for p in ws_tiny.framebuffer if p == 2)
        self.assertEqual(sw_tiny, 0)
        self.assertLessEqual(total_tiny, 2)

        # Full 360-degree ARC must still render all quadrants
        tur_full = TurtleEngine(200, 200)
        tur_full.run("SETBG 0 SETPC 2 ARC 360 50")
        ws_full = tur_full.render_vdi(draw_turtle=False)
        sw_full = sum(
            1 for y in range(100, 200) for x in range(0, 100)
            if ws_full.framebuffer[y * 200 + x] == 2
        )
        self.assertGreater(sw_full, 40)

    def test_huge_arc_culling_clipping_and_near_360_boundary(self) -> None:
        # Enclosing-canvas huge ARC radii must cull in O(1) without hanging ws.v_arc
        for cmd in ("ARC 90 100000000", "ARC 180 100000000", "ARC 360 100000000"):
            tur = TurtleEngine(200, 200)
            res = tur.run(f"SETBG 0 SETPC 2 {cmd}")
            self.assertTrue(res["ok"], res["error"])
            t0 = time.perf_counter()
            png = tur.to_png_bytes(draw_turtle=False)
            gem = tur.export_gem(draw_turtle=False)
            elapsed = time.perf_counter() - t0
            self.assertLess(elapsed, 2.0, f"{cmd} took {elapsed:.3f}s")
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertGreater(len(decode_gem_metafile(gem)["records"]), 0)

        # Canvas-intersecting huge arcs must complete fast AND paint visible clipped arc pixels
        tur_cross = TurtleEngine(200, 200)
        res_cross = tur_cross.run("SETBG 0 SETPC 2 PU SETXY -100000000 0 PD ARC 180 100000000")
        self.assertTrue(res_cross["ok"], res_cross["error"])
        t0 = time.perf_counter()
        ws_cross = tur_cross.render_vdi(draw_turtle=False)
        png_cross = ws_cross.to_png_bytes()
        gem_cross = ws_cross.to_gem_bytes()
        self.assertLess(time.perf_counter() - t0, 2.0)
        self.assertTrue(png_cross.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(decode_gem_metafile(gem_cross)["records"]), 1)
        cross_pixels = sum(1 for p in ws_cross.framebuffer if p == 2)
        self.assertGreaterEqual(cross_pixels, 150)

        tur_cross90 = TurtleEngine(200, 200)
        res_cross90 = tur_cross90.run("SETBG 0 SETPC 2 PU SETXY -100000000 0 PD ARC 90 100000000")
        self.assertTrue(res_cross90["ok"], res_cross90["error"])
        t0 = time.perf_counter()
        ws_cross90 = tur_cross90.render_vdi(draw_turtle=False)
        self.assertLess(time.perf_counter() - t0, 2.0)
        top_pixels = sum(
            1 for y in range(0, 100) for x in range(0, 200)
            if ws_cross90.framebuffer[y * 200 + x] == 2
        )
        self.assertGreaterEqual(top_pixels, 80)

        # Near-360 deg sweeps (>= 359.95 deg) must paint a full circle across all 4 quadrants
        for sweep in ("359.99", "-359.99"):
            tur_near = TurtleEngine(200, 200)
            res_near = tur_near.run(f"SETBG 0 SETPC 2 ARC {sweep} 50")
            self.assertTrue(res_near["ok"], res_near["error"])
            ws_near = tur_near.render_vdi(draw_turtle=False)
            nw = sum(1 for y in range(0, 100) for x in range(0, 100) if ws_near.framebuffer[y * 200 + x] == 2)
            ne = sum(1 for y in range(0, 100) for x in range(100, 200) if ws_near.framebuffer[y * 200 + x] == 2)
            sw = sum(1 for y in range(100, 200) for x in range(0, 100) if ws_near.framebuffer[y * 200 + x] == 2)
            se = sum(1 for y in range(100, 200) for x in range(100, 200) if ws_near.framebuffer[y * 200 + x] == 2)
            self.assertGreater(nw + ne + sw + se, 100)
            for q_cnt in (nw, ne, sw, se):
                self.assertGreater(q_cnt, 40)

        # Sub-0.05 deg tiny sweep at normal radius must still collapse to 1 start pixel
        tur_sub = TurtleEngine(200, 200)
        tur_sub.run("SETBG 0 SETPC 2 ARC 0.01 50")
        ws_sub = tur_sub.render_vdi(draw_turtle=False)
        self.assertEqual(sum(1 for p in ws_sub.framebuffer if p == 2), 1)

        # Sub-0.05 deg sweep at huge radius (> max_arc_rr) spans thousands of px and must render visibly
        tur_sub_huge = TurtleEngine(200, 200)
        res_sub_huge = tur_sub_huge.run("SETBG 0 SETPC 2 PU SETXY -100000000 0 PD SETH 90 ARC 0.04 100000000")
        self.assertTrue(res_sub_huge["ok"], res_sub_huge["error"])
        ws_sub_huge = tur_sub_huge.render_vdi(draw_turtle=False)
        self.assertGreater(sum(1 for p in ws_sub_huge.framebuffer if p == 2), 50)

        # NW-quadrant crossings with start_heading > 270 and positive sweep wrap past alpha - 4*pi
        for seth, sweep in ((359, 359), (355, 355), (345, 359)):
            for radius in (500, 100000):
                cx = 0.3090169943749474 * radius
                cy = -0.9510565162951535 * radius
                tur_wrap = TurtleEngine(200, 200)
                res_wrap = tur_wrap.run(
                    f"SETBG 0 SETPC 2 PU SETXY {cx:.6f} {cy:.6f} SETH {seth} PD ARC {sweep} {radius}"
                )
                self.assertTrue(res_wrap["ok"], res_wrap["error"])
                ws_wrap = tur_wrap.render_vdi(draw_turtle=False)
                px_wrap = sum(1 for p in ws_wrap.framebuffer if p == 2)
                self.assertGreater(
                    px_wrap,
                    100,
                    f"Expected >100 pixels for SETH {seth} ARC {sweep} {radius}, got {px_wrap}",
                )

        # When the undrawn 5-deg gap [105, 110] straddles math angle 108 deg, R=100000's 8726px gap covers canvas
        tur_gap = TurtleEngine(200, 200)
        cx_gap = 0.3090169943749474 * 100000
        cy_gap = -0.9510565162951535 * 100000
        tur_gap.run(f"SETBG 0 SETPC 2 PU SETXY {cx_gap:.6f} {cy_gap:.6f} SETH 345 PD ARC 355 100000")
        ws_gap = tur_gap.render_vdi(draw_turtle=False)
        self.assertEqual(sum(1 for p in ws_gap.framebuffer if p == 2), 0)


class TestRetroLangsM7(_IsolatedEnvMixin, unittest.TestCase):
    def test_ast_zero_eval_exec_and_pure_stdlib(self) -> None:
        for rel in ("studio/retro_langs.py", "studio/turtle_graphics.py", "studio/kaleidoscope.py"):
            src = (_REPO_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, ("eval", "exec", "__import__"))

    def test_basic_full_feature_set_and_graphics(self) -> None:
        bas = BasicInterpreter()
        prog = (
            "10 REM Classic BASIC showcase\n"
            "20 DIM A(4), G(2, 2)\n"
            "30 FOR I = 0 TO 4 : A(I) = I * 10 : NEXT I\n"
            "40 G(1, 2) = 77\n"
            "50 READ W$\n"
            "60 INPUT \"NAME\"; N$\n"
            "70 IF A(2) = 20 THEN PRINT LEFT$(W$, 3); \":\"; MID$(W$, 4, 2); \":\"; N$ ELSE PRINT \"FAIL\"\n"
            "80 GOSUB 200\n"
            "90 PLOT 10, 20, 3 : LINE 0, 0, 15, 15, 4\n"
            "100 PRINT SQR(16); \",\"; ABS(-9); \",\"; ASC(\"A\"); \",\"; CHR$(66)\n"
            "110 END\n"
            "200 PRINT \"SUB:\"; G(1, 2)\n"
            "210 RETURN\n"
            "300 DATA \"FRONTIER\""
        )
        res = bas.run(prog, inputs=["ZOE"])
        self.assertTrue(res["ok"], res["error"])
        self.assertEqual(
            res["output_lines"],
            ["FRO:NT:ZOE", "SUB:77", "4,9,65,B"],
        )
        self.assertGreater(res["pixels"]["count"], 10)
        json.dumps(res)  # Must be JSON-safe (no tuple keys)
        png = bas.to_png_bytes()
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))

        # REPL LIST/CLEAR/RUN/immediate
        listed = bas.execute_command("LIST")
        self.assertTrue(listed["ok"])
        self.assertGreater(len(listed["lines"]), 10)
        imm = bas.execute_command("PRINT 2 + 3 * 4")
        self.assertEqual(imm["output"], "14")

        for sid in BASIC_SAMPLES:
            s_res = BasicInterpreter().run(BASIC_SAMPLES[sid]["code"])
            self.assertTrue(s_res["ok"], f"{sid}: {s_res['error']}")

    def test_basic_line_numbered_errors_and_step_guard(self) -> None:
        cases = [
            ("10 PRINT SQR(-1)", 10, "SQR"),
            ("20 X = 10 / 0", 20, "zero"),
            ("30 NEXT I", 30, "FOR"),
            ("40 RETURN", 40, "GOSUB"),
            ("50 INPUT X", 50, "INPUT"),
            ("60 DIM A(2)\n70 PRINT A(5)", 70, "bounds"),
            ("10 GOTO 10", 10, "max_steps"),
        ]
        for code, exp_line, exp_tok in cases:
            bas = BasicInterpreter(max_steps=150)
            res = bas.run(code)
            self.assertFalse(res["ok"], f"Expected failure for {code!r}")
            self.assertEqual(res["error_line"], exp_line)
            self.assertIn(exp_tok.lower(), res["error"].lower())

    def test_forth_vm_stacks_loops_memory_and_errors(self) -> None:
        vm = ForthVM()
        res = vm.eval(
            ': SQ DUP * ; '
            'VARIABLE TOTAL '
            '0 TOTAL ! '
            '5 1 DO I SQ TOTAL +! LOOP '
            'TOTAL @ .'
        )
        self.assertTrue(res["ok"], res["error"])
        self.assertEqual(res["output"].strip(), "30")  # 1+4+9+16
        self.assertEqual(res["stack"], [])
        self.assertIn("SQ", res["dictionary"])
        self.assertIn("TOTAL", res["dictionary"])

        # BEGIN..WHILE..REPEAT, LEAVE, comparisons (-1/0), ." string, nested DO J, >R/R>
        res2 = vm.eval(
            '100 CONSTANT K '
            '10 0 DO I 3 = IF LEAVE THEN I . LOOP '
            '5 BEGIN DUP 0> WHILE 1- REPEAT DROP '
            '3 3 = 3 4 > 7 >R R@ R> DROP ." OK"'
        )
        self.assertTrue(res2["ok"], res2["error"])
        self.assertEqual(res2["output"], "0 1 2 OK")
        self.assertEqual(res2["stack"], [-1, 0, 7])

        for sid in FORTH_SAMPLES:
            f_res = ForthVM().eval(FORTH_SAMPLES[sid]["code"])
            self.assertTrue(f_res["ok"], f"{sid}: {f_res['error']}")

        # Error guards
        for bad_src in ("DROP", "1 0 /", ": UNCLOSED 1 2", "BEGIN 0 UNTIL"):
            err_res = ForthVM(max_steps=100).eval(bad_src)
            self.assertFalse(err_res["ok"], f"Expected error for {bad_src!r}")
            self.assertTrue(err_res["error"])

    def test_basic_line_clipping_skip_for_multi_next_and_nested_if(self) -> None:
        # Huge LINE coordinates clip cleanly and finish rapidly
        t0 = time.perf_counter()
        bres = BasicInterpreter().run("10 LINE 0, 0, 100000000, 100000000, 3\n20 END")
        self.assertLess(time.perf_counter() - t0, 1.0)
        self.assertTrue(bres["ok"], bres["error"])
        self.assertEqual(bres["pixels"]["count"], 100)

        # Zero-trip outer FOR wrapping nested FOR with comma-separated NEXT J, I
        bres_for = BasicInterpreter().run(
            "10 FOR I = 10 TO 5\n"
            "20 FOR J = 1 TO 3\n"
            "30 PRINT I, J\n"
            "40 NEXT J, I\n"
            '50 PRINT "AFTER"\n'
            "60 END"
        )
        self.assertTrue(bres_for["ok"], bres_for["error"])
        self.assertEqual(bres_for["output_lines"], ["AFTER"])

        # Nested single-line IF..THEN..ELSE pairs ELSE at matching IF depth
        for a, b, exp in [(1, 1, ["AB"]), (1, 0, ["A_ONLY"]), (0, 1, ["NOT_A"]), (0, 0, ["NOT_A"])]:
            r_if = BasicInterpreter().run(
                f"10 A = {a} : B = {b}\n"
                '20 IF A = 1 THEN IF B = 1 THEN PRINT "AB" ELSE PRINT "A_ONLY" ELSE PRINT "NOT_A"'
            )
            self.assertTrue(r_if["ok"], r_if["error"])
            self.assertEqual(r_if["output_lines"], exp)

        # Nested IF..THEN linenum ELSE linenum + colons inside branches
        r_goto_if = BasicInterpreter().run(
            "10 A = 1 : B = 0\n"
            "20 IF A = 1 THEN X = 9 : IF B = 1 THEN 100 ELSE 200 ELSE 300\n"
            '100 PRINT "G100" : END\n'
            '200 PRINT "G200:"; X : END\n'
            '300 PRINT "G300" : END'
        )
        self.assertTrue(r_goto_if["ok"], r_goto_if["error"])
        self.assertEqual(r_goto_if["output_lines"], ["G200:9"])

    def test_forth_exit_loop_stack_scoping_and_unloop(self) -> None:
        # EXIT from inside DO..LOOP must not leak loop frame into outer DO..LOOP
        res_nested = ForthVM(max_steps=200).eval(
            ": FIND3 10 0 DO I 3 = IF I EXIT THEN LOOP -1 ; "
            "2 0 DO FIND3 DROP I . LOOP"
        )
        self.assertTrue(res_nested["ok"], res_nested["error"])
        self.assertEqual(res_nested["output"].strip(), "0 1")

        # Top-level I after exiting a word must raise ForthError (no leaked loop frame)
        res_top_i = ForthVM(max_steps=200).eval(
            ": FIND3 10 0 DO I 3 = IF I EXIT THEN LOOP -1 ; "
            "FIND3 DROP I ."
        )
        self.assertFalse(res_top_i["ok"])
        self.assertIn("DO..LOOP", res_top_i["error"])

        # UNLOOP is in WORDS, works inside DO..LOOP, and errors when loop_stack is empty
        res_unloop = ForthVM(max_steps=200).eval(
            ": FIND3 10 0 DO I 3 = IF I UNLOOP EXIT THEN LOOP -1 ; "
            "2 0 DO FIND3 DROP I . LOOP"
        )
        self.assertTrue(res_unloop["ok"], res_unloop["error"])
        self.assertEqual(res_unloop["output"].strip(), "0 1")

        res_words = ForthVM().eval("WORDS")
        self.assertTrue(res_words["ok"])
        self.assertIn("UNLOOP", res_words["output"].split())

        res_empty_unloop = ForthVM().eval("UNLOOP")
        self.assertFalse(res_empty_unloop["ok"])
        self.assertIn("UNLOOP", res_empty_unloop["error"])


class TestMultiTrackSIDM7(_IsolatedEnvMixin, unittest.TestCase):
    def test_multitrack_composer_mute_solo_accent_playlist_and_exports(self) -> None:
        comp = MultiTrackSIDComposer(num_tracks=4, bpm=132.0, sample_rate=22050, title="Sister Jam")
        self.assertEqual(comp.num_tracks, 4)
        self.assertEqual([t.seat for t in comp.tracks], list(CANONICAL_SISTER_VOICES[:4]))

        comp.set_track(0, waveform="pulse", pw=0.35, volume=0.9)
        comp.set_track(1, waveform="sawtooth", volume=0.8)
        comp.set_track(2, waveform="triangle", sync=True, volume=0.85)
        comp.set_track(3, waveform="noise", ring_mod=True, volume=0.7)
        comp.set_filter("LP", cutoff=1800.0, resonance=0.45)

        comp.add_pattern("A", num_steps=8, step_ticks=2)
        comp.add_pattern("B", num_steps=8, step_ticks=4)
        comp.set_track_steps("A", 0, [{"note": "C5", "gate": True, "accent": True}, "E5", "G5", "C6", "REST", "G5", "E5", "C5"])
        comp.set_track_steps("A", 1, ["C3", "G3", "C4", "G3", "C3", "G3", "C4", "G3"])
        comp.set_track_steps("B", 2, ["F2", "F3", "C3", "F3", "G2", "G3", "D3", "G3"])
        comp.set_order(["A", "B"])

        wav_all = comp.render_wav_bytes()
        sr, nframes, rms_all = _wav_rms(wav_all)
        self.assertEqual(sr, 22050)
        self.assertGreater(nframes, 10000)
        self.assertGreater(rms_all, 100.0)

        # Solo track 0 isolates it vs full mix; muting all tracks yields silence
        wav_mix_short = comp.render_wav_bytes(duration_sec=0.25)
        comp.set_track(0, solo=True)
        wav_solo = comp.render_wav_bytes(duration_sec=0.25)
        self.assertNotEqual(wav_solo, wav_mix_short)
        self.assertGreater(_wav_rms(wav_solo)[2], 50.0)
        comp.set_track(0, solo=False, mute=True)
        for ti in range(1, 4):
            comp.set_track(ti, mute=True)
        _, _, rms_muted = _wav_rms(comp.render_wav_bytes(duration_sec=0.15))
        self.assertEqual(rms_muted, 0.0)

        # Unmute and verify .SIDZ, .IFF, .JSON roundtrips + VDI waveform/spectrum
        for ti in range(4):
            comp.set_track(ti, mute=False)
        sidz_path = self.tmp / "song.sidz"
        iff_path = self.tmp / "song.iff"
        comp.save_score(sidz_path)
        comp.save_score(iff_path)
        self.assertTrue(sidz_path.read_bytes().startswith(b"SIDZ1\n"))
        form_type, chunks = iff_decode(iff_path.read_bytes())
        self.assertEqual(form_type, "ZSID")
        self.assertGreaterEqual(len(chunks), 5)

        reloaded = MultiTrackSIDComposer(num_tracks=3)
        reloaded.load_score(iff_path)
        self.assertEqual(reloaded.num_tracks, 4)
        self.assertEqual(reloaded.order, ["A", "B"])
        json.dumps(reloaded.to_dict())

        wf_png = comp.render_waveform_vdi(width=320, height=120, duration_sec=0.1).to_png_bytes()
        sp_png = comp.render_spectrum_vdi(width=320, height=120, bins=16, duration_sec=0.1).to_png_bytes()
        self.assertTrue(wf_png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(sp_png.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_presets_9_sisters_validation_and_sidengine_backward_compat(self) -> None:
        self.assertIs(SID_MULTITRACK_PRESETS, MULTITRACK_PRESETS)
        for pid in MULTITRACK_PRESETS:
            c = MultiTrackSIDComposer.from_preset(pid, sample_rate=22050)
            wav = c.render_wav_bytes(duration_sec=0.2)
            _, _, rms = _wav_rms(wav)
            self.assertGreater(rms, 50.0, f"Preset {pid} produced silent audio")

        # 9-sister full polyphony preset
        c9 = MultiTrackSIDComposer.from_preset("nine_sisters_symphony")
        self.assertEqual(c9.num_tracks, 9)
        self.assertEqual([t.seat for t in c9.tracks], list(CANONICAL_SISTER_VOICES))

        # Validation & bool/NaN/Inf rejections
        with self.assertRaises(ValueError):
            MultiTrackSIDComposer(num_tracks=2)
        with self.assertRaises(ValueError):
            MultiTrackSIDComposer(num_tracks=10)
        with self.assertRaises(ValueError):
            MultiTrackSIDComposer(num_tracks=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            c9.set_bpm(float("nan"))
        with self.assertRaises(ValueError):
            c9.set_track(0, volume=float("inf"))

        # Backward compatibility: SIDEngine without accent/volume matches legacy ZSIDZ1 behavior
        s1 = SIDEngine(sample_rate=22050)
        s1.add_pattern("p", [(0, "C4", "pulse"), (1, "E4", "pulse")], step_ticks=4)
        d1 = s1.to_dict()
        self.assertEqual(d1["schema"], "ZSIDZ1")
        s2 = SIDEngine(sample_rate=22050)
        s2.load_dict(d1)
        self.assertEqual(s1.render_wav_bytes(0.2), s2.render_wav_bytes(0.2))

        # Legacy SIDEngine rejects bool / non-finite floats consistently
        with self.assertRaises(ValueError):
            SIDEngine(bpm=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            SIDEngine(clock_hz=False)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            s1.set_filter("LP", cutoff=True, resonance=0.5)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            s1.set_filter("LP", cutoff=1000.0, resonance=False)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            s1.add_pattern("bad_bpm", [(0, "C4", "pulse")], bpm=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            s1.render_samples(True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            s1.render_samples(float("nan"))


class TestM2DocsAndInvariantsIntegration(_IsolatedEnvMixin, unittest.TestCase):
    def test_studio_exports_and_docs_catalog_and_live_steps(self) -> None:
        expected_symbols = (
            "KaleidoscopeCanvas",
            "KaleidoscopeEngine",
            "KALEIDOSCOPE_PRESETS",
            "KALEIDOSCOPE_PALETTES",
            "TurtleEngine",
            "TURTLE_LESSONS",
            "BasicInterpreter",
            "ForthVM",
            "BASIC_SAMPLES",
            "FORTH_SAMPLES",
            "MultiTrackSIDComposer",
            "SIDSongProject",
            "SIDTrack",
            "MULTITRACK_PRESETS",
        )
        for sym in expected_symbols:
            self.assertIn(sym, studio_pkg.__all__)
            self.assertTrue(hasattr(studio_pkg, sym))

        lib = DocsLibrary()
        self.assertEqual(tuple(lib.list_categories()), DOC_CATEGORIES)
        for eid in ("studio_music_maker", "studio_kaleidoscope", "studio_turtle_graphics", "studio_retro_langs"):
            entry = lib.get_entry(eid)
            self.assertEqual(entry.category, "Creative Studio")
            self.assertGreaterEqual(len(entry.tutorial_steps), 2)

        # Attributions present in embedded docs
        self.assertIn("Dan Silva", lib.get_entry("studio_kaleidoscope").body)
        self.assertIn("Seymour Papert", lib.get_entry("studio_turtle_graphics").body)
        self.assertIn("Kemeny", lib.get_entry("studio_retro_langs").body)
        self.assertIn("Charles H. Moore", lib.get_entry("studio_retro_langs").body)
        self.assertIn("Bob Yannes", lib.get_entry("studio_music_maker").body)

        # Canonical search rankings must remain intact
        self.assertEqual(lib.search("VDI")[0].entry_id, "gem_vdi_gdos")
        self.assertEqual(lib.search("WordChart!")[0].entry_id, "gem_wordchart")
        self.assertEqual(lib.search("PETSc")[0].entry_id, "petsc_data_mesh")
        self.assertIn("gem", lib.search("GEM")[0].entry_id)
        self.assertEqual(lib.search("dri_vconsole")[0].entry_id, "dri_os_cpm_flexos")

        # Execute every step of all 4 studio entries live via DocsTeacher
        teacher = DocsTeacher(library=lib)
        for eid in ("studio_music_maker", "studio_kaleidoscope", "studio_turtle_graphics", "studio_retro_langs"):
            entry = lib.get_entry(eid)
            for idx in range(len(entry.tutorial_steps)):
                res = teacher.run_tutorial_step(eid, idx)
                self.assertTrue(res["ok"], f"{eid}[{idx}] failed: {res}")
                self.assertTrue(res["artifacts"])
                self.assertIs(res["executed"], False)
                self.assertIs(res["sentience_claimed"], False)
                self.assertEqual(res["tokens_used"], 0)

        rep = verify_invariants(str(_REPO_ROOT))
        self.assertIs(rep["passed"], True, f"Invariant violations: {rep['violations']}")
        self.assertEqual(rep["md_files_found"], 0)
        self.assertEqual(rep["third_party_core_imports"], [])
