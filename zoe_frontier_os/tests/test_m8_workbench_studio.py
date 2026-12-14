"""Comprehensive unit, HTTP, and UI integration tests for Milestone M3 - Frontier OS Workbench Studio."""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import io
import json
import math
import os
import pathlib
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import wave

from zoe_frontier_os import EPISTEMIC_INVARIANTS
from zoe_frontier_os.core.dri_os import iff_decode
from zoe_frontier_os.core.vdi import decode_gem_img, decode_gem_metafile
from zoe_frontier_os.desktop.desktop_shell import DesktopShell
from zoe_frontier_os.desktop.web_server import create_server
from zoe_frontier_os.desktop.workbench import (
    MAX_SID_ORDER_LEN,
    MAX_SID_PATTERNS,
    MAX_SID_RENDER_SEC,
    WorkbenchSession,
    build_workbench_desktop_html,
)
from zoe_frontier_os.docs_library.verify_invariants import verify_invariants
from zoe_frontier_os.teamwork.seats import SeatRegistry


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


def _decode_data_uri(uri: str) -> bytes:
    assert isinstance(uri, str) and "," in uri, f"Invalid data URI: {uri[:40]!r}"
    return base64.b64decode(uri.split(",", 1)[1])


def _wav_stats(wav_bytes: bytes) -> tuple[int, int, float]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sr = wf.getframerate()
        n = wf.getnframes()
        frames = wf.readframes(n)
    samples = struct.unpack(f"<{n}h", frames) if n else ()
    rms = math.sqrt(sum(s * s for s in samples) / max(1, len(samples)))
    return sr, n, rms


def _http_json(
    url: str,
    method: str = "GET",
    payload: dict | None = None,
) -> tuple[int, dict]:
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class TestWorkbenchCatalogAndLegacyRegressionM8(_IsolatedEnvMixin, unittest.TestCase):
    def assertInvariants(self, payload: dict) -> None:
        for k, v in EPISTEMIC_INVARIANTS.items():
            self.assertIn(k, payload)
            self.assertEqual(payload[k], v)

    def test_catalog_exposes_phase2_metadata_and_attributions(self) -> None:
        sess = _make_session(self.tmp)
        cat = sess.catalog()
        self.assertTrue(cat["ok"])
        self.assertInvariants(cat)

        for legacy_key in (
            "wordchart_templates",
            "graph_types",
            "fonts",
            "active_font",
            "sid_presets",
            "revivals",
            "doc_categories",
            "docs",
            "archive_timeline",
            "archive_root",
        ):
            self.assertIn(legacy_key, cat)

        self.assertGreaterEqual(len(cat["kaleidoscope_presets"]), 4)
        self.assertEqual(len(cat["kaleidoscope_palettes"]), 4)
        self.assertGreaterEqual(len(cat["turtle_lessons"]), 6)
        for lesson in cat["turtle_lessons"]:
            self.assertIn("code", lesson)
            self.assertTrue(lesson["code"].strip())
        self.assertGreaterEqual(len(cat["basic_samples"]), 3)
        self.assertGreaterEqual(len(cat["forth_samples"]), 4)
        self.assertGreaterEqual(len(cat["sid_multitrack_presets"]), 3)
        self.assertIn("pulse", cat["sid_waveforms"])
        self.assertIn("NOTCH", cat["sid_filter_modes"])

        attr_blob = json.dumps(cat["attributions"])
        for credit in (
            "Dan Silva",
            "Deluxe Paint",
            "Seymour Papert",
            "Wally Feurzeig",
            "Cynthia Solomon",
            "John G. Kemeny",
            "Thomas E. Kurtz",
            "Charles H. Moore",
            "Bob Yannes",
            "Rob Hubbard",
            "Martin Galway",
        ):
            self.assertIn(credit, attr_blob)

    def test_all_15_legacy_tools_remain_functional(self) -> None:
        sess = _make_session(self.tmp)
        calls = [
            ("wordchart_render", {"template": "title_bullets"}),
            ("graph_render", {"chart_type": "bar_3d"}),
            ("publisher_render", {"columns": 2}),
            ("font_preview", {"font_name": "ZoeMono"}),
            ("font_forge", {"font_name": "M8TestFont", "glyph_char": "Z", "glyph_rows": ["#####", "...#.", "..#..", ".#...", "#####"]}),
            ("sid_synth", {"preset": "frontier_arpeggio", "duration": 0.8}),
            ("sprite_action", {"action": "state"}),
            ("flight_step", {"steps": 2}),
            ("petsc_run", {"benchmark": "poisson", "n": 5}),
            ("revival_run", {"revival_id": "lisa_stationery"}),
            ("archive_browse", {"path": "/pub/"}),
            ("archive_lineage", {"node_id": "zoe_frontier_os"}),
            ("docs_open", {"entry_id": "gem_vdi_gdos"}),
            ("docs_tutorial", {"entry_id": "gem_vdi_gdos", "step_idx": 0}),
            ("docs_teach_sister", {"entry_id": "gem_vdi_gdos", "seat_name": "zoe"}),
        ]
        for tool, params in calls:
            res = sess.run_tool(tool, params)
            self.assertTrue(res["ok"], f"Legacy tool {tool} failed: {res}")
            self.assertInvariants(res)

        with self.assertRaises(ValueError):
            sess.run_tool("not_a_real_tool", {})


class TestWorkbenchKaleidoscopeM8(_IsolatedEnvMixin, unittest.TestCase):
    def test_stateful_stroke_undo_redo_clear_presets_and_exports(self) -> None:
        sess = _make_session(self.tmp)
        r0 = sess.run_tool("kaleidoscope_action", {"action": "clear"})
        r1 = sess.run_tool(
            "kaleidoscope_action",
            {"action": "stroke", "x0": 40, "y0": 40, "x1": 90, "y1": 85, "sectors": 8, "mirror": True},
        )
        r2 = sess.run_tool(
            "kaleidoscope_action",
            {"action": "stroke", "x0": 20, "y0": 70, "x1": 110, "y1": 70, "color": 4, "radius": 3},
        )
        self.assertNotEqual(r1["png_data_uri"], r0["png_data_uri"])
        self.assertNotEqual(r2["png_data_uri"], r1["png_data_uri"])
        self.assertGreater(r2["nonzero_pixels"], r1["nonzero_pixels"])

        r_undo = sess.run_tool("kaleidoscope_action", {"action": "undo"})
        self.assertTrue(r_undo["applied"])
        self.assertEqual(r_undo["png_data_uri"], r1["png_data_uri"])

        r_redo = sess.run_tool("kaleidoscope_action", {"action": "redo"})
        self.assertTrue(r_redo["applied"])
        self.assertEqual(r_redo["png_data_uri"], r2["png_data_uri"])

        r_dot = sess.run_tool("kaleidoscope_action", {"action": "dot", "x": 128, "y": 90, "color": 6, "radius": 2})
        self.assertTrue(r_dot["ok"])

        r_sym = sess.run_tool("kaleidoscope_action", {"action": "symmetry", "sectors": 12, "mirror": False})
        self.assertEqual(r_sym["sectors"], 12)
        self.assertFalse(r_sym["mirror"])

        r_pal = sess.run_tool("kaleidoscope_action", {"action": "palette", "palette": "rose_garden"})
        self.assertEqual(len(r_pal["palette"]), 16)

        r_cyc = sess.run_tool("kaleidoscope_action", {"action": "cycle", "shift": 2})
        self.assertNotEqual(r_cyc["palette"][1], r_pal["palette"][1])

        r_frames = sess.run_tool("kaleidoscope_action", {"action": "cycle_frames", "count": 4, "shift": 1})
        self.assertEqual(len(r_frames["frames_png_data_uris"]), 4)

        r_pre = sess.run_tool("kaleidoscope_action", {"action": "preset", "preset_id": "honeycomb_hex_6"})
        self.assertEqual(r_pre["preset_id"], "honeycomb_hex_6")
        self.assertEqual(r_pre["sectors"], 6)

        r_pro = sess.run_tool("kaleidoscope_action", {"action": "promote", "layer_name": "kal_layer"})
        self.assertEqual(r_pro["promoted_layer"], "kal_layer")

        r_exp = sess.run_tool("kaleidoscope_action", {"action": "export"})
        png_bytes = _decode_data_uri(r_exp["png_data_uri"])
        self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
        gem_dec = decode_gem_metafile(base64.b64decode(r_exp["gem_b64"]))
        self.assertGreater(len(gem_dec["records"]), 0)
        img_dec = decode_gem_img(base64.b64decode(r_exp["img_b64"]))
        self.assertEqual(img_dec["width"], 256)
        self.assertEqual(img_dec["height"], 256)

    def test_kaleidoscope_validation_errors(self) -> None:
        sess = _make_session(self.tmp)
        bad_payloads = [
            {"action": "stroke", "sectors": 999},
            {"action": "stroke", "sectors": True},
            {"action": "stroke", "x0": float("nan"), "y0": 10, "x1": 20, "y1": 20},
            {"action": "set_symmetry", "sectors": 6, "mirror": "yes"},
            {"action": "preset", "preset_id": "unknown_preset"},
            {"action": "bogus_action"},
        ]
        for params in bad_payloads:
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {params}"):
                sess.run_tool("kaleidoscope_action", params)


class TestWorkbenchTurtleBasicForthM8(_IsolatedEnvMixin, unittest.TestCase):
    def test_turtle_stateful_procedures_lessons_export_and_errors(self) -> None:
        sess = _make_session(self.tmp)
        r1 = sess.run_tool(
            "turtle_run",
            {"program": "TO TRI :S REPEAT 3 [ FD :S RT 120 ] END", "clear_before": True},
        )
        self.assertTrue(r1["ok"])
        self.assertIn("TRI", r1["procedures"])

        r2 = sess.run_tool("turtle_run", {"program": "TRI 50"})
        self.assertTrue(r2["ok"])
        self.assertEqual(len(r2["segments"]), 3)
        self.assertTrue(_decode_data_uri(r2["png_data_uri"]).startswith(b"\x89PNG\r\n\x1a\n"))

        r_les = sess.run_tool("turtle_run", {"action": "lesson", "lesson_id": "koch_snowflake"})
        self.assertTrue(r_les["ok"])
        self.assertEqual(r_les["lesson_id"], "koch_snowflake")

        r_exp = sess.run_tool("turtle_run", {"action": "export"})
        gem_dec = decode_gem_metafile(base64.b64decode(r_exp["gem_b64"]))
        self.assertGreater(len(gem_dec["records"]), 0)

        r_err = sess.run_tool("turtle_run", {"program": "NOPE_CMD 10"})
        self.assertFalse(r_err["ok"])
        self.assertIsNotNone(r_err["error"])
        self.assertTrue(_decode_data_uri(r_err["png_data_uri"]).startswith(b"\x89PNG\r\n\x1a\n"))

        for bad in (
            {"program": 123},
            {"action": "lesson", "lesson_id": "unknown_lesson"},
            {"program": "FD 10", "max_steps": True},
            {"program": "FD 10", "max_depth": 999},
        ):
            with self.assertRaises(ValueError):
                sess.run_tool("turtle_run", bad)

        orig_steps = sess.turtle.max_steps
        orig_depth = sess.turtle.max_depth
        with self.assertRaises(ValueError):
            sess.run_tool(
                "turtle_run",
                {"action": "invalid_action_xyz", "max_steps": 7, "max_depth": 3},
            )
        self.assertEqual(sess.turtle.max_steps, orig_steps)
        self.assertEqual(sess.turtle.max_depth, orig_depth)

    def test_basic_run_pixels_inputs_repl_and_errors(self) -> None:
        sess = _make_session(self.tmp)
        prog = "\n".join(
            [
                "10 INPUT X",
                "20 PLOT X, 10, 3",
                "30 LINE 0, 0, 20, 20, 2",
                '40 PRINT "VAL="; X * 2',
                "50 END",
            ]
        )
        r1 = sess.run_tool("basic_run", {"program": prog, "inputs": ["15"]})
        self.assertTrue(r1["ok"])
        self.assertIn("VAL=30", r1["output"])
        self.assertGreater(r1["pixels"]["count"], 0)
        self.assertTrue(_decode_data_uri(r1["png_data_uri"]).startswith(b"\x89PNG\r\n\x1a\n"))

        r_cmd = sess.run_tool("basic_run", {"command": "LIST"})
        self.assertTrue(r_cmd["ok"])
        self.assertIn("10 INPUT X", r_cmd["output"])

        r_imm = sess.run_tool("basic_run", {"command": "PRINT 6 * 7"})
        self.assertTrue(r_imm["ok"])
        self.assertIn("42", r_imm["output"])

        r_smp = sess.run_tool("basic_run", {"sample_id": "sine_plot"})
        self.assertTrue(r_smp["ok"])
        self.assertGreater(r_smp["pixels"]["count"], 10)

        r_err = sess.run_tool("basic_run", {"program": "10 GOTO 999"})
        self.assertFalse(r_err["ok"])
        self.assertEqual(r_err["error_line"], 10)

        for bad in (
            {"sample_id": "no_such_sample"},
            {"program": "10 END", "max_steps": True},
            {"program": "10 END", "inputs": "not-a-list"},
        ):
            with self.assertRaises(ValueError):
                sess.run_tool("basic_run", bad)

    def test_forth_run_colon_def_samples_reset_and_errors(self) -> None:
        sess = _make_session(self.tmp)
        r1 = sess.run_tool("forth_run", {"program": ": SQ DUP * ; 9 SQ ."})
        self.assertTrue(r1["ok"])
        self.assertIn("81", r1["output"])
        self.assertIn("SQ", r1["dictionary"])

        r_smp = sess.run_tool("forth_run", {"sample_id": "fibonacci"})
        self.assertTrue(r_smp["ok"])
        self.assertIn("34", r_smp["output"])

        r_rst = sess.run_tool("forth_run", {"action": "reset"})
        self.assertTrue(r_rst["ok"])
        self.assertEqual(r_rst["dictionary"], [])

        r_err = sess.run_tool("forth_run", {"program": "1 0 /"})
        self.assertFalse(r_err["ok"])
        self.assertIsNotNone(r_err["error"])

        for bad in (
            {"sample_id": "missing_sample"},
            {"program": "1 2 + .", "max_steps": True},
            {"program": 42},
        ):
            with self.assertRaises(ValueError):
                sess.run_tool("forth_run", bad)


class TestWorkbenchSIDMultiTrackM8(_IsolatedEnvMixin, unittest.TestCase):
    def test_default_render_presets_track_editing_and_exports(self) -> None:
        sess = _make_session(self.tmp)
        r0 = sess.run_tool("sid_multitrack", {"action": "render"})
        self.assertTrue(r0["ok"])
        wav_bytes = _decode_data_uri(r0["wav_data_uri"])
        sr, _n, rms = _wav_stats(wav_bytes)
        self.assertEqual(sr, 22050)
        self.assertGreater(rms, 50.0)
        self.assertTrue(_decode_data_uri(r0["waveform_png"]).startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(_decode_data_uri(r0["spectrum_png"]).startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(base64.b64decode(r0["sidz_b64"]).startswith(b"SIDZ1\n"))
        form_type, _chunks = iff_decode(base64.b64decode(r0["iff_b64"]))
        self.assertEqual(form_type, "ZSID")

        r_nine = sess.run_tool(
            "sid_multitrack",
            {"action": "preset", "preset_id": "nine_sisters_symphony", "render": False},
        )
        self.assertEqual(len(r_nine["project"]["tracks"]), 9)

        sess.run_tool("sid_multitrack", {"action": "add_pattern", "name": "B2", "num_steps": 8, "step_ticks": 4})
        sess.run_tool("sid_multitrack", {"action": "set_step", "pattern_name": "B2", "track_idx": 0, "step_idx": 0, "note": "C5", "gate": True})
        sess.run_tool("sid_multitrack", {"action": "set_track", "track_idx": 1, "mute": True})
        r_ord = sess.run_tool("sid_multitrack", {"action": "set_order", "order": ["MAIN", "B2"]})
        self.assertEqual(r_ord["project"]["order"], ["MAIN", "B2"])

        sess.registry.add_petal("lyra", 2, 0, "#a78bfa", "specialist", "sid_chiptune")
        seats = ["zoe", "gemma", "tosi", "mono", "tetra", "eliza", "sage", "flora", "lyra"]
        r_sis = sess.run_tool("sid_multitrack", {"action": "assign_sisters", "seats": seats})
        self.assertEqual(r_sis["project"]["tracks"][8]["seat"], "lyra")

    def test_duration_capping_and_error_translation(self) -> None:
        sess = _make_session(self.tmp)
        r_cap = sess.run_tool("sid_multitrack", {"action": "render", "duration_sec": 120.0})
        self.assertTrue(r_cap["ok"])
        self.assertEqual(r_cap["duration_sec"], MAX_SID_RENDER_SEC)
        self.assertTrue(r_cap["duration_capped"])
        wav = _decode_data_uri(r_cap["wav_data_uri"])
        sr, n, _rms = _wav_stats(wav)
        self.assertEqual(n, int(MAX_SID_RENDER_SEC * sr))

        bad_calls = [
            {"action": "render", "duration_sec": -1.0},
            {"action": "render", "duration_sec": float("nan")},
            {"action": "render", "duration_sec": True},
            {"action": "render", "bpm": -50},
            {"action": "set_track", "track_idx": 99, "mute": True},
            {"action": "set_track", "track_idx": True, "mute": True},
            {"action": "set_step", "pattern_name": "A", "track_idx": 0, "step_idx": 99},
            {"action": "set_step", "pattern_name": "NO_SUCH_PAT", "track_idx": 0, "step_idx": 0},
            {"action": "unknown_sid_action"},
        ]
        for params in bad_calls:
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {params}"):
                sess.run_tool("sid_multitrack", params)

    def test_order_length_and_pattern_count_bounds(self) -> None:
        sess = _make_session(self.tmp)
        with self.assertRaises(ValueError):
            sess.run_tool("sid_multitrack", {"action": "set_order", "order": ["A"] * 500})
        with self.assertRaises(ValueError):
            sess.run_tool(
                "sid_multitrack",
                {"action": "render", "order": ["A"] * (MAX_SID_ORDER_LEN + 1), "duration_sec": 1.0},
            )

        proj = sess.run_tool("sid_multitrack", {"action": "state"})["project"]
        proj_bad_order = dict(proj, order=["A"] * (MAX_SID_ORDER_LEN + 1))
        with self.assertRaises(ValueError):
            sess.run_tool("sid_multitrack", {"action": "load_dict", "project": proj_bad_order})

        many_patterns = {
            f"P{i}": proj["patterns"]["A"] for i in range(MAX_SID_PATTERNS + 1)
        }
        proj_many_pats = dict(proj, patterns=many_patterns)
        with self.assertRaises(ValueError):
            sess.run_tool("sid_multitrack", {"action": "load_dict", "project": proj_many_pats})

        existing_count = len(proj["patterns"])
        for i in range(MAX_SID_PATTERNS - existing_count):
            sess.run_tool(
                "sid_multitrack",
                {"action": "add_pattern", "name": f"PAT_{i}", "num_steps": 8, "step_ticks": 4},
            )
        with self.assertRaises(ValueError):
            sess.run_tool(
                "sid_multitrack",
                {"action": "add_pattern", "name": "PAT_OVERFLOW", "num_steps": 8, "step_ticks": 4},
            )


class TestWorkbenchHTTPAndHTMLIntegrityM8(_IsolatedEnvMixin, unittest.TestCase):
    def test_html_ui_has_12_tabs_attributions_and_valid_js(self) -> None:
        reg = SeatRegistry(registry_path=str(self.tmp / "config" / "honeycomb_rooms.json"))
        shell = DesktopShell(
            workspace=str(self.tmp / "workspace"),
            state_dir=str(self.tmp / "state"),
            scrap_dir=str(self.tmp / "scrap"),
            snapshot_dir=str(self.tmp / "snapshots"),
        )
        doc = build_workbench_desktop_html(reg, shell)
        self.assertEqual(doc.count('class="tab-btn'), 12)
        for needle in (
            "Kaleidoscope",
            "Logo Turtle",
            "BASIC &amp; Forth",
            "SID Multi-Track",
            "studioAcknowledgements",
            "Dan Silva",
            "Seymour Papert",
            "Charles H. Moore",
            "Bob Yannes",
        ):
            self.assertIn(needle, doc)

        self.assertIn("minmax(0, 1fr)", doc)
        self.assertIn("min-width:0;", doc)
        self.assertIn("data-pat=", doc)
        self.assertIn("sidMtToggleStepBtn(this)", doc)
        self.assertNotIn("onclick=\"sidMtToggleStep('", doc)

        m = re.search(r"<script>(.*?)</script>", doc, re.S)
        self.assertIsNotNone(m)
        if shutil.which("node"):
            js_file = self.tmp / "workbench_check.js"
            js_file.write_text(m.group(1), encoding="utf-8")
            proc = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            # Verify renderSidMtGrid safely encodes single-quote pattern names via data-pat
            probe_js = self.tmp / "render_sid_probe.js"
            probe_js.write_text(
                "\n".join(
                    [
                        "const fs = require('fs');",
                        "const vm = require('vm');",
                        f"const code = fs.readFileSync({json.dumps(str(js_file))}, 'utf8');",
                        "const gridBox = { innerHTML: '' };",
                        "const patSel = { value: \"O'Brien\", innerHTML: '' };",
                        "const fallbackEl = { addEventListener(){}, value: '', style: {}, children: [], textContent: '', innerHTML: '' };",
                        "const docMock = {",
                        "  getElementById(id) {",
                        "    if (id === 'sidMtGrid') return gridBox;",
                        "    if (id === 'sidMtPattern') return patSel;",
                        "    return fallbackEl;",
                        "  },",
                        "  querySelectorAll() { return []; }",
                        "};",
                        "const ctx = {",
                        "  document: docMock,",
                        "  fetch: async () => ({ json: async () => ({ revivals: [], docs: [], archive_timeline: [] }) }),",
                        "  console, parseInt, parseFloat, Math, Object, Array, String, Number, Boolean, JSON, setInterval, clearInterval",
                        "};",
                        "vm.createContext(ctx);",
                        "vm.runInContext(code, ctx);",
                        "ctx.sidMtApplyResponse({",
                        "  ok: true,",
                        "  project: {",
                        "    title: 'Quote Test',",
                        "    bpm: 120,",
                        "    filter: { mode: 'LP', cutoff: 1800, resonance: 0.45 },",
                        "    tracks: [{ index: 0, seat: 'zoe', waveform: 'pulse', mute: false, solo: false }],",
                        "    patterns: { \"O'Brien\": { num_steps: 8, tracks: { '0': [{ note: 'C4', gate: true }] } } },",
                        "    order: [\"O'Brien\"]",
                        "  }",
                        "});",
                        "if (!gridBox.innerHTML.includes('data-pat=\"O&#39;Brien\"')) throw new Error('Missing safe data-pat');",
                        "if (gridBox.innerHTML.includes(\"sidMtToggleStep('O'Brien'\")) throw new Error('Unsafe inline quote interpolation');",
                    ]
                ),
                encoding="utf-8",
            )
            p_res = subprocess.run(["node", str(probe_js)], capture_output=True, text=True)
            self.assertEqual(p_res.returncode, 0, p_res.stderr or p_res.stdout)

    def test_http_api_concurrency_errors_and_invariants(self) -> None:
        reg = SeatRegistry(registry_path=str(self.tmp / "config" / "honeycomb_rooms.json"))
        shell = DesktopShell(
            workspace=str(self.tmp / "workspace"),
            state_dir=str(self.tmp / "state"),
            scrap_dir=str(self.tmp / "scrap"),
            snapshot_dir=str(self.tmp / "snapshots"),
        )
        srv = create_server("127.0.0.1", 0, registry=reg, shell=shell)
        port = srv.server_address[1]
        self.assertNotIn(port, (8774, 8776))
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            with urllib.request.urlopen(f"{base}/", timeout=10.0) as resp_html:
                self.assertEqual(resp_html.status, 200)
                body_html = resp_html.read().decode("utf-8")
                self.assertEqual(body_html.count('class="tab-btn'), 12)

            st_cat, cat = _http_json(f"{base}/api/workbench/catalog")
            self.assertEqual(st_cat, 200)
            self.assertIn("kaleidoscope_presets", cat)
            self.assertIn("sid_multitrack_presets", cat)

            calls = [
                {"tool": "kaleidoscope_action", "params": {"action": "stroke", "x0": 40, "y0": 40, "x1": 90, "y1": 90}},
                {"tool": "turtle_run", "params": {"program": "FD 25 RT 90 FD 25", "clear_before": True}},
                {"tool": "basic_run", "params": {"program": "10 PRINT 2+2\n20 END"}},
                {"tool": "forth_run", "params": {"program": "3 4 + ."}},
                {"tool": "sid_multitrack", "params": {"action": "render"}},
            ]
            with ThreadPoolExecutor(max_workers=5) as pool:
                results = list(
                    pool.map(lambda c: _http_json(f"{base}/api/workbench/run", method="POST", payload=c), calls * 2)
                )
            for status, data in results:
                self.assertEqual(status, 200)
                self.assertTrue(data["ok"])

            for bad in (
                {"tool": "kaleidoscope_action", "params": {"action": "stroke", "sectors": 999}},
                {"tool": "sid_multitrack", "params": {"action": "render", "bpm": -50}},
                {"tool": "sid_multitrack", "params": {"action": "render", "order": ["A"] * 500, "duration_sec": 1.0}},
                {"tool": "sid_multitrack", "params": {"action": "set_order", "order": ["A"] * 500}},
                {"tool": "sid_multitrack", "params": {"action": "set_track", "track_idx": 99}},
                {"tool": "sid_multitrack", "params": {"action": "set_step", "pattern_name": "NOPE", "track_idx": 0, "step_idx": 0}},
                {"tool": "unknown_tool", "params": {}},
            ):
                st_bad, _ = _http_json(f"{base}/api/workbench/run", method="POST", payload=bad)
                self.assertEqual(st_bad, 400)

            st_health, health = _http_json(f"{base}/api/health")
            self.assertEqual(st_health, 200)
            self.assertTrue(health["ok"])
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=2.0)

        inv = verify_invariants(_REPO_ROOT)
        self.assertTrue(inv["passed"], inv)
        self.assertEqual(inv["md_files_found"], 0)
        self.assertEqual(inv["third_party_core_imports"], [])


if __name__ == "__main__":
    unittest.main()
