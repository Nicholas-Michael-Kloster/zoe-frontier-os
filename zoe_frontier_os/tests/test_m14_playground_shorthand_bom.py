"""Unit & integration tests for Milestone M4 — V0 Assembly/BOM Guide, 7-Tab Playground, Artline Shorthand & Parity."""

from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

from zoe_frontier_os.desktop.desktop_shell import DesktopShell
from zoe_frontier_os.desktop.tk_desktop import TkGemDesktop
from zoe_frontier_os.desktop.workbench import WorkbenchSession, build_workbench_desktop_html
from zoe_frontier_os.presentation.wordchart import VALID_BULLETS, WORDCHART_TEMPLATES
from zoe_frontier_os.teamwork.seats import SeatRegistry


_PKG_ROOT = pathlib.Path(__file__).resolve().parents[1]
if (_PKG_ROOT.parent / "playground.html").exists():
    _PUBLIC_REPO = _PKG_ROOT.parent
    _WORKSPACE_ROOT = _PUBLIC_REPO.parent
else:
    _WORKSPACE_ROOT = _PKG_ROOT.parent
    _PUBLIC_REPO = _WORKSPACE_ROOT / "zoe-frontier-os"

_LOCAL_PKG_ROOT = _WORKSPACE_ROOT / "zoe_frontier_os"
_PUBLIC_PKG_ROOT = _PUBLIC_REPO / "zoe_frontier_os"
_CAD_MIRROR = _WORKSPACE_ROOT / "zoe-workstation-cad"
_FORBIDDEN_HOME = "/" + "home" + "/" + "cowboy"

_ALL_13_STLS = (
    "01_twistlock_puck_male.stl",
    "02_twistlock_receiver_female.stl",
    "03_penclicker_barrel.stl",
    "04_penclicker_plunger_crown.stl",
    "05_penclicker_indexing_rotor.stl",
    "06_telescoping_mast_and_base.stl",
    "07_center_oled_chassis_cradle.stl",
    "08_armored_wing_door_left.stl",
    "09_armored_wing_door_right.stl",
    "10_wing_hinge_15_25_detent_left.stl",
    "11_wing_hinge_15_25_detent_right.stl",
    "12_rear_compute_blade_enclosure.stl",
    "13_weighted_folding_base_shell.stl",
)


def _node_check_html_script(html_text: str, tmpdir: pathlib.Path, label: str) -> None:
    m = re.search(r"<script>(.*?)</script>", html_text, re.S)
    assert m is not None, f"Missing <script> block in {label}"
    if shutil.which("node"):
        js_file = tmpdir / f"{label}.js"
        js_file.write_text(m.group(1), encoding="utf-8")
        proc = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
        assert proc.returncode == 0, f"node --check failed for {label}: {proc.stderr}"


def _assert_zero_cdn_eval_autoplay(html_text: str, label: str) -> None:
    m = re.search(r"<script>(.*?)</script>", html_text, re.S)
    script_text = m.group(1) if m else html_text
    assert re.search(r"\beval\s*\(", script_text) is None, f"Forbidden eval() in {label}"
    assert re.search(r"\bnew\s+Function\s*\(", script_text) is None, f"Forbidden new Function() in {label}"
    assert re.search(r"<(?:audio|video)\b[^>]*\bautoplay\b", html_text, re.I) is None, f"Forbidden autoplay attr in {label}"
    assert re.search(r"\bautoplay\s*=", html_text, re.I) is None, f"Forbidden autoplay= in {label}"
    assert _FORBIDDEN_HOME not in html_text, f"Forbidden private path in {label}"
    for tag_pat in (
        r"<script[^>]+src=['\"]https?://",
        r"<link[^>]+href=['\"]https?://",
        r"<img[^>]+src=['\"]https?://",
        r"<video[^>]+src=['\"]https?://",
    ):
        assert re.search(tag_pat, html_text, re.I) is None, f"External CDN URL in {label}"


class _IsolatedEnvMixin:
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


class TestAssemblyGuideM14(_IsolatedEnvMixin, unittest.TestCase):
    def test_assembly_guide_contents_and_mirror_parity(self) -> None:
        guide_path = _PUBLIC_REPO / "hardware" / "cad" / "assembly_guide.html"
        self.assertTrue(guide_path.exists(), f"Missing {guide_path}")
        html_text = guide_path.read_text(encoding="utf-8")
        self.assertLess(guide_path.stat().st_size, 50 * 1024 * 1024)

        _assert_zero_cdn_eval_autoplay(html_text, "assembly_guide.html")
        _node_check_html_script(html_text, self.tmp, "assembly_guide")

        for ref in ("../../index.html", "viewer.html", "PRINT_GUIDE.txt", "manifest.json"):
            self.assertIn(ref, html_text)
        for stl in _ALL_13_STLS:
            self.assertIn(stl, html_text)
        for token in (
            'id="magnetMap"',
            'id="bomCalculator"',
            'id="buildChecklist"',
            "903.26",
            "14x",
            "79.5",
            "37.0",
            "28.0",
            "21.5",
            "0.30",
            "0.20",
            "$44",
            "DIN 7984",
            "ISO 7380",
            "minmax(0, 1fr)",
        ):
            self.assertIn(token, html_text)

        mirror_path = _CAD_MIRROR / "assembly_guide.html"
        if _CAD_MIRROR.exists():
            self.assertTrue(mirror_path.exists(), f"Missing mirror {mirror_path}")
            self.assertEqual(guide_path.read_bytes(), mirror_path.read_bytes())


class TestPlaygroundSevenTabsAndShorthandM14(_IsolatedEnvMixin, unittest.TestCase):
    def test_playground_7_tabs_shorthand_and_script_check(self) -> None:
        pg_path = _PUBLIC_REPO / "playground.html"
        self.assertTrue(pg_path.exists(), f"Missing {pg_path}")
        html_text = pg_path.read_text(encoding="utf-8")
        self.assertLess(pg_path.stat().st_size, 50 * 1024 * 1024)

        _assert_zero_cdn_eval_autoplay(html_text, "playground.html")
        _node_check_html_script(html_text, self.tmp, "playground")

        tab_ids = re.findall(r'class="tab-btn[^"]*"[^>]*data-tab="([^"]+)"', html_text)
        self.assertEqual(
            tab_ids,
            ["kaleido", "turtle", "retro", "sid", "c64_sprite", "wordchart", "flight_hud"],
        )

        # Preserve Tabs 1-4 selectors
        for old_sel in (
            'id="pane-kaleido"',
            'id="pane-turtle"',
            'id="pane-retro"',
            'id="pane-sid"',
            'id="retroOut"',
            'id="logoOut"',
            'data-retro="forth_sq"',
            'data-retro="basic_atau"',
            'data-logo="tree"',
            'id="sidPlay"',
            'id="sidStop"',
            'id="sidWav"',
            'id="sidPiano"',
        ):
            self.assertIn(old_sel, html_text)

        # Artline Shorthand bar + 3 new tabs
        self.assertIn('id="shorthand-bar"', html_text)
        sh_btns = re.findall(r'data-shorthand="([^"]+)"', html_text)
        self.assertGreaterEqual(len(sh_btns), 12)
        for token in (
            'id="shorthandReadout"',
            'id="shorthandStream"',
            'id="shorthandClear"',
            'id="sprCanvas"',
            'id="sprPreviewCanvas"',
            'id="sprPalette"',
            'id="sprBasicOut"',
            'id="sprStatus"',
            'id="wcCanvas"',
            'id="wcStatus"',
            "ZOE_WCH_V1",
            'id="flCanvas"',
            'id="flTelem"',
            'id="flStatus"',
            "flight_control_authorized=False",
            "minmax(0, 1fr)",
        ):
            self.assertIn(token, html_text)

        for tpl in WORDCHART_TEMPLATES:
            self.assertIn(f'value="{tpl}"', html_text)
        for bullet in VALID_BULLETS:
            self.assertIn(f'value="{bullet}"', html_text)


class TestWorkbenchAndTkDesktopParityM14(_IsolatedEnvMixin, unittest.TestCase):
    def test_workbench_shorthand_12_tabs_and_sprite_action(self) -> None:
        reg = SeatRegistry(registry_path=str(self.tmp / "config" / "honeycomb_rooms.json"))
        shell = DesktopShell(
            workspace=str(self.tmp / "workspace"),
            state_dir=str(self.tmp / "state"),
            scrap_dir=str(self.tmp / "scrap"),
            snapshot_dir=str(self.tmp / "snapshots"),
        )
        doc = build_workbench_desktop_html(reg, shell)
        self.assertEqual(doc.count('class="tab-btn'), 12)
        self.assertIn('id="shorthand-bar"', doc)
        self.assertIn("shorthandStamp(", doc)
        self.assertIn('id="shorthandReadout"', doc)
        _node_check_html_script(doc, self.tmp, "workbench_m14")

        sess = WorkbenchSession(reg, shell)
        for sym in (
            "bezier",
            "polyline",
            "ellipse",
            "arc",
            "rbox",
            "diamond",
            "star",
            "arrow",
            "fountain",
            "mirror",
            "stamp",
            "trace",
        ):
            res = sess.run_tool("sprite_action", {"action": "shorthand", "symbol": sym})
            self.assertTrue(res["ok"])
            self.assertEqual(res["shorthand_symbol"], sym)
            self.assertEqual(res["c64_bytes_len"], 63)
            self.assertFalse(res["executed"])
            self.assertFalse(res["sentience_claimed"])
            self.assertEqual(res["tokens_used"], 0)

    def test_tk_desktop_9_studio_apps_and_launchers(self) -> None:
        app = TkGemDesktop(headless=True)
        try:
            info = app.render_desktop()
            self.assertTrue(info["ok"])
            expected_apps = {
                "kaleidoscope",
                "turtle",
                "basic",
                "forth",
                "sid",
                "c64_sprite",
                "wordchart",
                "flight_hud",
                "artline_shorthand",
            }
            self.assertTrue(expected_apps.issubset(set(info["studio_apps"])))

            spr = app.launch_studio_app("c64_sprite")
            self.assertTrue(spr["ok"])
            self.assertEqual(spr["c64_bytes"], 63)
            self.assertGreater(spr["png_bytes"], 100)
            self.assertFalse(spr["executed"])

            wc = app.launch_studio_app("wordchart", template="two_column")
            self.assertTrue(wc["ok"])
            self.assertGreater(wc["gem_bytes"], 20)
            self.assertGreater(wc["png_bytes"], 100)
            self.assertFalse(wc["executed"])

            fl = app.launch_studio_app("flight_hud", steps=4)
            self.assertTrue(fl["ok"])
            self.assertFalse(fl["flight_control_authorized"])
            self.assertFalse(fl["executed"])
            self.assertGreater(fl["png_bytes"], 100)

            sh = app.launch_studio_app("artline_shorthand")
            self.assertTrue(sh["ok"])
            self.assertGreater(sh["gem_bytes"], 20)
            self.assertEqual(sh["c64_bytes"], 63)
            self.assertGreaterEqual(len(sh["symbols"]), 12)
            self.assertFalse(sh["executed"])
        finally:
            app.close()

    def test_dual_repo_mirror_parity(self) -> None:
        if _LOCAL_PKG_ROOT.exists() and _PUBLIC_PKG_ROOT.exists():
            for rel in (
                "desktop/workbench.py",
                "desktop/tk_desktop.py",
                "tests/test_m14_playground_shorthand_bom.py",
            ):
                p_loc = _LOCAL_PKG_ROOT / rel
                p_pub = _PUBLIC_PKG_ROOT / rel
                self.assertTrue(p_loc.exists(), f"Missing {p_loc}")
                self.assertTrue(p_pub.exists(), f"Missing {p_pub}")
                self.assertEqual(p_loc.read_bytes(), p_pub.read_bytes(), f"Mirror mismatch: {rel}")


if __name__ == "__main__":
    unittest.main()
