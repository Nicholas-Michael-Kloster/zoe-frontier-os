"""Tests for M19 Nuclide Obsidian + Archival Bone theme parity, ?embed=1, and zoe-theme-sync."""

from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

from zoe_frontier_os.desktop.desktop_shell import DesktopShell
from zoe_frontier_os.desktop.workbench import build_workbench_desktop_html
from zoe_frontier_os.teamwork.seats import SeatRegistry

_PKG_ROOT = pathlib.Path(__file__).resolve().parents[1]
_REPO_ROOT = _PKG_ROOT.parent
_EXTERNAL_CDN_RE = re.compile(
    r"""(?:src|href|@import)\s*(?:=|\(|url\()\s*["']?https?://(?!127\.0\.0\.1|localhost|\[::1\]|www\.w3\.org/2000/svg)""",
    re.IGNORECASE,
)


def _assert_nuclide_contract(html_text: str, tmpdir: pathlib.Path, label: str) -> None:
    assert "\u2014" not in html_text, f"U+2014 em dash found in {label}"
    assert "&mdash;" not in html_text and "&#8212;" not in html_text
    assert not _EXTERNAL_CDN_RE.search(html_text), f"External CDN URL found in {label}"
    assert html_text.count("<script>") == 1 and html_text.count("</script>") == 1, (
        f"{label} must preserve single <script> tag"
    )
    assert "#070709" in html_text.lower(), f"Missing Obsidian #070709 in {label}"
    assert "#e9e3d3" in html_text.lower(), f"Missing Archival Bone #E9E3D3 in {label}"
    assert 'data-theme="bone"' in html_text or "data-theme='bone'" in html_text, f"Missing [data-theme='bone'] in {label}"
    assert "data-embed" in html_text, f"Missing data-embed in {label}"
    assert "zoe-theme-sync" in html_text, f"Missing zoe-theme-sync listener in {label}"

    node_bin = shutil.which("node")
    if node_bin is not None:
        m = re.search(r"<script>([\s\S]*?)</script>", html_text)
        assert m is not None
        js_file = tmpdir / f"{label}.js"
        js_file.write_text(m.group(1), encoding="utf-8")
        proc = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"node --check failed for {label}: {proc.stderr}"


class TestM19NuclideThemeEmbed(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmpdir.name)
        self._env_backup = os.environ.copy()
        os.environ["HOME"] = str(self.tmp / "home")
        os.environ["NO_COLOR"] = "1"
        os.environ["TERM"] = "dumb"

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._env_backup)
        self._tmpdir.cleanup()

    def test_workbench_html_obsidian_bone_embed_and_sync(self) -> None:
        reg = SeatRegistry(registry_path=str(self.tmp / "honeycomb_rooms.json"))
        shell = DesktopShell(
            workspace=str(self.tmp / "workspace"),
            state_dir=str(self.tmp / "state"),
            scrap_dir=str(self.tmp / "scrap"),
            snapshot_dir=str(self.tmp / "snapshots"),
        )
        doc = build_workbench_desktop_html(reg, shell)
        _assert_nuclide_contract(doc, self.tmp, "workbench")
        self.assertEqual(doc.count('class="tab-btn'), 12)
        self.assertIn("appearance: none", doc.lower())

    def test_playground_html_obsidian_bone_embed_and_sync(self) -> None:
        pg_path = _REPO_ROOT / "playground.html"
        self.assertTrue(pg_path.is_file(), f"Missing {pg_path}")
        pg_html = pg_path.read_text(encoding="utf-8")
        _assert_nuclide_contract(pg_html, self.tmp, "playground")
        tab_ids = re.findall(r'class="tab-btn[^"]*"[^>]*data-tab="([^"]+)"', pg_html)
        self.assertEqual(
            tab_ids,
            ["kaleido", "turtle", "retro", "sid", "c64_sprite", "wordchart", "flight_hud"],
        )

    def test_zero_markdown_files_in_package(self) -> None:
        md_files = list(_PKG_ROOT.rglob("*.md"))
        self.assertEqual(md_files, [], f"Forbidden .md files found inside zoe_frontier_os/: {md_files}")


if __name__ == "__main__":
    unittest.main()
