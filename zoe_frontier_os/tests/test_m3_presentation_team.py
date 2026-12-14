"""Unit & integration tests for Milestone M3 - GEM Presentation Team Suite (F12–F16)."""

from __future__ import annotations

import json
import os
import pathlib
import tempfile
import threading
import unittest

from zoe_frontier_os.core.aes import AESKernel
from zoe_frontier_os.core.dri_os import iff_decode
from zoe_frontier_os.core.fontware import FontManager
from zoe_frontier_os.core.vdi import (
    VDIWorkstation,
    decode_gem_img,
    decode_gem_metafile,
)
from zoe_frontier_os.presentation import (
    BUNDLE_FORMATS,
    CHART_TYPES,
    WORDCHART_TEMPLATES,
    DrawPlusCanvas,
    GraphDocument,
    PresentationCollabHub,
    PublisherDocument,
    WordChartDoc,
)
from zoe_frontier_os.teamwork.seats import CANONICAL_COORDS, SeatRegistry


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


class TestWordChartF12(_IsolatedEnvMixin, unittest.TestCase):
    def test_templates_zones_bullets_and_decimal_restriction(self) -> None:
        self.assertIn("title_bullets", WORDCHART_TEMPLATES)
        self.assertIn("two_column", WORDCHART_TEMPLATES)
        doc = WordChartDoc(orientation="landscape")
        res = doc.create_from_template(
            "two_column",
            {
                "title": "GEM WordChart",
                "column_head": ["Left", "Right"],
                "body": ["Item 1", "Item 2", "Item 3", "Item 4"],
                "footer": "Footer Note",
            },
        )
        self.assertEqual(res["template"], "two_column")
        doc.set_zone_style("body", bullet="numbered", border=True, align="decimal")
        with self.assertRaises(ValueError):
            doc.set_zone_style("title", align="decimal")
        with self.assertRaises(ValueError):
            doc.set_zone_style("body", align="diagonal")
        with self.assertRaises(ValueError):
            doc.create_from_template("no_such_template", {})

        ws = VDIWorkstation(320, 240)
        doc.render_to_vdi(ws)
        gem = doc.export_gem()
        parsed = decode_gem_metafile(gem)
        self.assertGreaterEqual(len(parsed["records"]), 4)

    def test_border_validation_zone_markers_and_wch_bak_roundtrip(self) -> None:
        doc = WordChartDoc()
        doc.create_from_template("title_bullets", {"title": "Bordered", "body": ["A", "B"]})
        doc.set_zone_markers("title", 0.05, 0.20, shift_adjacent=True)
        doc.set_ruler_margins(24, 24)

        # Valid <=4KB border with Color 0 Put-in-Back locator rectangle
        bws = VDIWorkstation(200, 150)
        bws.vsf_color(0)
        bws.v_bar(0, 0, 199, 149)
        bws.vsl_color(1)
        bws.v_rbox(4, 4, 195, 145)
        border_gem = bws.to_gem_bytes()
        self.assertLessEqual(len(border_gem), 4000)
        doc.attach_border(border_gem)

        # Reject oversized border and border missing Color 0 locator rect
        with self.assertRaises(ValueError):
            doc.attach_border(b"X" * 4001)
        bad_ws = VDIWorkstation(100, 100)
        bad_ws.vsf_color(1)
        bad_ws.v_bar(0, 0, 50, 50)
        with self.assertRaises(ValueError):
            doc.attach_border(bad_ws.to_gem_bytes())

        wch_path = self.tmp / "chart.wch"
        doc.save(wch_path)
        v1_bytes = wch_path.read_bytes()

        doc2 = WordChartDoc()
        doc2.load(wch_path)
        self.assertEqual(doc2.export_gem(), doc.export_gem())

        doc.create_from_template("quote", {"body": ["Updated quote"], "footer": "Zoe"})
        doc.save(wch_path)
        bak_path = wch_path.with_suffix(".bak")
        self.assertTrue(bak_path.exists())
        self.assertEqual(bak_path.read_bytes(), v1_bytes)

        with self.assertRaises(OSError):
            doc.save(self.tmp / "missing_dir" / "bad.wch")
        bad_wch = self.tmp / "corrupt.wch"
        bad_wch.write_bytes(b"{not-json")
        with self.assertRaises(ValueError):
            doc.load(bad_wch)

    def test_decimal_align_match_text_color0_wide_line_and_border_reset(self) -> None:
        # 1. Decimal alignment in body zone
        d1 = WordChartDoc()
        d1.create_from_template("title_bullets", {"title": "Nums", "body": ["1.5", "100.25", "10.000"]})
        d1.set_zone_style("body", align="decimal", bullet="none")
        recs1 = decode_gem_metafile(d1.export_gem())["records"]
        body_recs = [
            (r.points[0][0], "".join(chr(c) for c in r.integers))
            for r in recs1
            if r.command == 8 and r.integers and "".join(chr(c) for c in r.integers) != "Nums"
        ]
        self.assertEqual(len(body_recs), 3)
        xs = [x for x, _ in body_recs]
        self.assertEqual(len(set(xs)), 3)
        # Shorter integer prefix starts further right than longer integer prefix
        self.assertGreater(xs[0], xs[1])
        self.assertGreater(xs[2], xs[1])

        # 2. Centered line_match="text" centers rule under text
        d2 = WordChartDoc()
        d2.create_from_template("title_bullets", {"title": "Hi", "body": ["x"]})
        d2.set_zone_style("title", align="center", line_above=True, line_match="text")
        recs2 = decode_gem_metafile(d2.export_gem())["records"]
        title_x = [r.points[0][0] for r in recs2 if r.command == 8 and "".join(chr(c) for c in r.integers) == "Hi"][0]
        plines = [r.points for r in recs2 if r.command == 6 and len(r.points) == 2]
        self.assertTrue(plines)
        lx1, lx2 = plines[0][0][0], plines[0][1][0]
        self.assertLess(lx1, title_x)
        self.assertGreater(lx2, title_x)
        self.assertGreater(lx1, 40)

        # 3. Color 0 border/lines preserved on dark bg_color
        d3 = WordChartDoc()
        d3.create_from_template("title_bullets", {"title": "Dark", "body": ["Item"]})
        d3.set_zone_style("title", color=0, bg_color=4, border=True)
        ws3 = VDIWorkstation(480, 640)
        d3.render_to_vdi(ws3)
        recs3 = d3.export_gem()
        parsed3 = decode_gem_metafile(recs3)["records"]
        # Should draw rbox with line color 0
        saw_zero_before_rbox = False
        cur_lc = 1
        for r in parsed3:
            if r.command == 17 and r.integers:
                cur_lc = r.integers[0]
            elif r.command == 11 and r.subcommand == 8 and cur_lc == 0:
                saw_zero_before_rbox = True
                break
        self.assertTrue(saw_zero_before_rbox)

        # 4. >120 char single line not truncated in .GEM
        d4 = WordChartDoc(orientation="landscape")
        long_str = "A" * 150
        d4.create_from_template("title_bullets", {"title": "Wide", "body": [long_str]})
        d4.set_zone_style("body", bullet="none", size=10)
        d4.set_ruler_margins(4, 4)
        gem4 = d4.export_gem(width=1000, height=480)
        recs4 = decode_gem_metafile(gem4)["records"]
        a_count = sum("".join(chr(c) for c in r.integers).count("A") for r in recs4 if r.command == 8)
        self.assertEqual(a_count, 150)

        # 5. attach_border rejects vsf_color(0) overridden by vsf_color(1) before locator
        bws = VDIWorkstation(100, 100)
        bws.vsf_color(0)
        bws.vsf_color(1)
        bws.v_bar(0, 0, 99, 99)
        with self.assertRaises(ValueError):
            d1.attach_border(bws.to_gem_bytes())


class TestDrawPlusF13(_IsolatedEnvMixin, unittest.TestCase):
    def test_shapes_group_align_rotate_flip_snap_and_hybrid_layers(self) -> None:
        c = DrawPlusCanvas(240, 180)
        self.assertGreaterEqual(len(decode_gem_metafile(c.export_gem())["records"]), 0)
        self.assertEqual(decode_gem_img(c.export_img())["width"], 240)

        s1 = c.add_shape("rect", x1=20, y1=20, x2=60, y2=50, color=1)
        s2 = c.add_shape("rbox", x1=90, y1=30, x2=130, y2=70, color=2)
        s3 = c.add_shape("bezier", pts=[(10, 100), (40, 20), (100, 160), (140, 100)], color=4)
        s4 = c.add_shape("arc", xc=180, yc=60, r=20, beg=0, end=900, pattern=1)
        self.assertEqual(c.shapes[s4]["kind"], "pieslice")

        c.align([s1, s2], "top")
        self.assertEqual(c.shapes[s1]["y1"], c.shapes[s2]["y1"])

        gid = c.group([s1, s2])
        c.bring_to_front(gid)
        c.send_to_back(gid)
        c.rotate(gid, 45)
        self.assertEqual(c.shapes[s1]["kind"], "polygon")
        c.flip(gid, "horizontal")
        c.snap_to_grid(s3, grid=8)

        # Color 0 erase + Artline combine + Paint raster flood fill + bitmap trace
        c.add_shape("rect", x1=25, y1=25, x2=40, y2=40, color=0)
        c.set_raster_pixel(5, 5, 3)
        c.flood_fill(5, 5, 4)
        blended = c.combine([s1, s2], mode="blend", steps=3)
        self.assertEqual(len(blended), 3)

        gem = c.export_gem()
        img = c.export_img()
        self.assertGreaterEqual(len(decode_gem_metafile(gem)["records"]), 4)
        self.assertEqual(decode_gem_img(img)["height"], 180)

        c2 = DrawPlusCanvas(240, 180)
        imported = c2.import_gem(gem)
        self.assertTrue(imported)
        traced = c2.trace_bitmap(img)
        self.assertIsInstance(traced, list)

    def test_validation_and_bak_backup(self) -> None:
        c = DrawPlusCanvas(120, 100)
        with self.assertRaises(ValueError):
            c.add_shape("hexagon")
        with self.assertRaises(ValueError):
            c.add_shape("bezier", pts=[(0, 0), (1, 1)])
        with self.assertRaises(ValueError):
            c.add_shape("circle", xc=10, yc=10, r=-1)
        with self.assertRaises(KeyError):
            c.group(["missing"])
        s1 = c.add_shape("rect", x1=10, y1=10, x2=20, y2=20)
        with self.assertRaises(ValueError):
            c.align([s1], "left")
        with self.assertRaises(ValueError):
            c.import_gem(b"\x01\x02\x03")

        out = self.tmp / "art.gem"
        c.save(out)
        first = out.read_bytes()
        c.add_shape("circle", xc=50, yc=50, r=12)
        c.save(out)
        self.assertEqual(out.with_suffix(".bak").read_bytes(), first)

    def test_rotation_roundtrips_grouped_text_flip_and_import_gem_attrs(self) -> None:
        # 4x90 and non-90 360 rotation roundtrips for text, polygon, and group
        c = DrawPlusCanvas(320, 320)
        tid = c.add_shape("text", x=100, y=100, text="GEMDraw", size=14)
        for _ in range(4):
            c.rotate(tid, 90)
        self.assertAlmostEqual(c.shapes[tid]["x"], 100.0, places=7)
        self.assertAlmostEqual(c.shapes[tid]["y"], 100.0, places=7)
        self.assertEqual(c.shapes[tid]["rotation"], 0)

        for ang in (37, 53, 90, 180):
            c.rotate(tid, ang)
        self.assertAlmostEqual(c.shapes[tid]["x"], 100.0, places=7)
        self.assertAlmostEqual(c.shapes[tid]["y"], 100.0, places=7)
        self.assertEqual(c.shapes[tid]["rotation"], 0)

        pid = c.add_shape("polygon", pts=[(20, 20), (110, 30), (50, 90)])
        orig_pts = list(c.shapes[pid]["pts"])
        for ang in (30, 60, 90, 180):
            c.rotate(pid, ang)
        for (ox, oy), (nx, ny) in zip(orig_pts, c.shapes[pid]["pts"]):
            self.assertAlmostEqual(ox, nx, places=7)
            self.assertAlmostEqual(oy, ny, places=7)

        r1 = c.add_shape("rect", x1=40, y1=40, x2=90, y2=70)
        c1 = c.add_shape("circle", xc=120, yc=60, r=15)
        gid = c.group([r1, c1])
        orig_c1 = (c.shapes[c1]["xc"], c.shapes[c1]["yc"])
        for ang in (45, 75, 120, 120):
            c.rotate(gid, ang)
        self.assertAlmostEqual(c.shapes[c1]["xc"], orig_c1[0], places=7)
        self.assertAlmostEqual(c.shapes[c1]["yc"], orig_c1[1], places=7)

        # Flip grouped text stays inside group bbox
        c_flip = DrawPlusCanvas(320, 240)
        box_id = c_flip.add_shape("rect", x1=100, y1=100, x2=220, y2=160)
        gtxt_id = c_flip.add_shape("text", x=110, y=120, text="Hello", size=12)
        fgid = c_flip.group([box_id, gtxt_id])
        before = c_flip._item_bbox(fgid)
        c_flip.flip(fgid, "horizontal")
        after = c_flip._item_bbox(fgid)
        self.assertAlmostEqual(before[0], after[0], places=6)
        self.assertAlmostEqual(before[2], after[2], places=6)

        # import_gem preserves v_contourfill (cmd=103) and vst_rotation (cmd=13)
        src_ws = VDIWorkstation(100, 100)
        src_ws.vsf_interior(0)
        src_ws.vsf_perimeter(1)
        src_ws.vsl_color(1)
        src_ws.v_bar(10, 10, 50, 50)
        src_ws.vsf_color(5)
        src_ws.v_contourfill(30, 30, -1)
        src_ws.vst_rotation(900)
        src_ws.v_gtext(70, 70, "Rot")
        imp = DrawPlusCanvas(100, 100)
        imp.import_gem(src_ws.to_gem_bytes())
        dst_ws = VDIWorkstation(100, 100)
        imp.render_to_vdi(dst_ws)
        self.assertEqual(dst_ws.v_get_pixel(30, 30), 5)
        rot_texts = [s for s in imp.shapes.values() if s["kind"] == "text"]
        self.assertTrue(rot_texts and rot_texts[0]["rotation"] == 900)

    def test_rotated_grouped_text_pixels_inside_rect_and_import_gem_vsf_style(self) -> None:
        # Grouped text rotated 90 deg CW renders its pixels inside the rotated rect
        c = DrawPlusCanvas(300, 300)
        r = c.add_shape("rect", x1=100, y1=100, x2=180, y2=130, color=2, pattern="none")
        t = c.add_shape("text", x=105, y=108, text="HELLO", size=12, color=3)
        gid = c.group([r, t])
        c.rotate(gid, 90)
        ws = VDIWorkstation(300, 300)
        c.render_to_vdi(ws)
        pts = [
            (x, y)
            for y in range(300)
            for x in range(300)
            if ws.framebuffer[y * 300 + x] == 3
        ]
        self.assertTrue(pts)
        rx1, ry1, rx2, ry2 = c._shape_bbox(c.shapes[r])
        tx1 = min(x for x, _ in pts)
        ty1 = min(y for _, y in pts)
        tx2 = max(x for x, _ in pts)
        ty2 = max(y for _, y in pts)
        self.assertGreaterEqual(tx1, rx1)
        self.assertGreaterEqual(ty1, ry1)
        self.assertLessEqual(tx2, rx2)
        self.assertLessEqual(ty2, ry2)

        # Complete 360 roundtrip returns rotated grouped text to original coords
        for _ in range(3):
            c.rotate(gid, 90)
        self.assertAlmostEqual(c.shapes[t]["x"], 105.0, places=7)
        self.assertAlmostEqual(c.shapes[t]["y"], 108.0, places=7)
        self.assertEqual(c.shapes[t]["rotation"], 0)

        # import_gem preserves cmd=24 (vsf_style) pattern=3
        src = DrawPlusCanvas(160, 160)
        src.add_shape("rect", x1=16, y1=16, x2=64, y2=64, color=1, fill_color=2, pattern=3)
        dst = DrawPlusCanvas(160, 160)
        dst.import_gem(src.export_gem())
        imported_rect = next(iter(dst.shapes.values()))
        self.assertEqual(imported_rect["pattern"], 3)


class TestGraphF14(_IsolatedEnvMixin, unittest.TestCase):
    def test_all_8_chart_types_scientific_missing_negative_and_roundtrip(self) -> None:
        for ct in CHART_TYPES:
            g = GraphDocument()
            g.set_data(["Cat", "S1", "S2"], [["A", -5.0, None], ["B", "", "1.25e-9"], ["C", "3.4E+6", 12]])
            g.set_chart_type(ct)
            ws = VDIWorkstation(240, 180)
            g.render_to_vdi(ws)
            gem = g.export_gem()
            self.assertGreaterEqual(len(decode_gem_metafile(gem)["records"]), 2)

        g1 = GraphDocument()
        g1.set_data(["X", "Y"], [["P1", 10], ["P2", 20]])
        g1.set_chart_type("bar_3d")
        grf_p = self.tmp / "data.grf"
        g1.save(grf_p)
        g2 = GraphDocument()
        g2.load(grf_p)
        self.assertEqual(g2.export_gem(), g1.export_gem())

        # Flip data, map editor, PETSc convergence helper, slideshow, CSV & DIF import
        g1.flip_data()
        g1.make_region("NorthEast", ["North", "East"])
        self.assertIn("NorthEast", g1.regions)
        g1.break_region("NorthEast")
        self.assertIn("North", g1.regions)

        petsc_g = GraphDocument.from_petsc_result({"history": [1.0, 1e-2, 1e-5, 1e-8]})
        self.assertEqual(petsc_g.chart_type, "line")
        slides = petsc_g.slideshow(["line", "bar"])
        self.assertEqual(len(slides), 2)

        csv_p = self.tmp / "t.csv"
        csv_p.write_text("Step,Val\n1,5\n2,15\n", encoding="utf-8")
        g_csv = GraphDocument()
        g_csv.import_csv(csv_p)
        self.assertEqual(len(g_csv.rows), 2)

    def test_map_sparse_series0_regions_log_y_and_pie_trailing_zero(self) -> None:
        # 1. Map with sparse series 0
        g_map = GraphDocument()
        g_map.set_data(
            ["Region", "S1", "S2"],
            [["North", "N/A", 10], ["East", None, 20], ["South", "", 30]],
        )
        g_map.set_chart_type("map")
        gem_before = g_map.export_gem()
        recs_before = [r for r in decode_gem_metafile(gem_before)["records"] if r.command == 9]
        self.assertEqual(len(recs_before), 3)

        # 2. make_region / break_region visibly affect rendered map
        g_map.make_region("NorthEast", ["North", "East"])
        gem_merged = g_map.export_gem()
        recs_merged = [r for r in decode_gem_metafile(gem_merged)["records"] if r.command == 9]
        self.assertEqual(len(recs_merged), 2)
        self.assertNotEqual(gem_before, gem_merged)
        g_map.break_region("NorthEast")
        recs_broken = [r for r in decode_gem_metafile(g_map.export_gem())["records"] if r.command == 9]
        self.assertEqual(len(recs_broken), 3)

        # 3. Log-Y scale maps exponential residuals evenly
        g_log = GraphDocument.from_petsc_result({"history": [1.0, 1e-2, 1e-5, 1e-8]}, log_y=True)
        ws_log = VDIWorkstation(320, 240)
        g_log.render_to_vdi(ws_log)
        line_recs = [
            r.points
            for r in decode_gem_metafile(ws_log.to_gem_bytes())["records"]
            if r.command == 6 and len(r.points) == 4
        ]
        self.assertTrue(line_recs)
        ys = [p[1] for p in line_recs[0]]
        self.assertEqual(len(set(ys)), 4)
        self.assertTrue(ys[0] < ys[1] < ys[2] < ys[3])

        # 4. Pie with trailing zero closes at 3600
        g_pie = GraphDocument()
        g_pie.set_data(
            ["Slice", "Val"],
            [[f"S{i}", 10 if i < 7 else 0] for i in range(8)],
        )
        g_pie.set_chart_type("pie")
        pie_recs = [
            r.integers
            for r in decode_gem_metafile(g_pie.export_gem())["records"]
            if r.command == 11 and r.subcommand == 3
        ]
        self.assertEqual(pie_recs[-1][1], 3600)


class TestPublisherF15(_IsolatedEnvMixin, unittest.TestCase):
    def test_multicolumn_pour_styles_tokens_inline_and_exports(self) -> None:
        fm = FontManager()
        fm.create_custom_font("PubLead", 8, 8, {"H": ["########"] * 8})

        doc = PublisherDocument(font_manager=fm)
        f1 = doc.add_frame(1, (20, 40, 180, 160), "text", "")
        f2 = doc.add_frame(1, (200, 40, 360, 160), "text", "")
        f3 = doc.add_frame(2, (20, 40, 360, 160), "text", "")
        doc.link_frames(f1, f2)
        doc.link_frames(f2, f3)
        res = doc.pour_text([f1, f2, f3], " ".join(f"word{i}" for i in range(60)))
        self.assertFalse(res["overflow"])

        doc.apply_style("Headline", {"font": "UnknownMissingFont", "size": 16, "bold": True})
        doc.set_footer("Page <$page> of <$lastpage>")
        p_strs = doc.render_page_strings(2)
        self.assertIn("Page 2 of 2", str(p_strs))

        # Missing inline graphic warning is non-fatal
        doc.add_frame(1, (20, 180, 140, 260), "gem", "/nonexistent/fig.gem")
        ws = VDIWorkstation(400, 520)
        r = doc.render_to_vdi(1, ws)
        self.assertTrue(r["warnings"])
        self.assertTrue(doc.warnings)
        self.assertIn("<svg", doc.export_svg(1))
        self.assertIn("</html>", doc.export_html())

        pub_p = self.tmp / "issue.pub"
        doc.export_pub(pub_p)
        doc2 = PublisherDocument()
        doc2.load_pub(pub_p)
        self.assertEqual(len(doc2.pages), 2)

        with self.assertRaises(ValueError):
            doc.delete_style("Body Text")
        with self.assertRaises(ValueError):
            doc.add_frame(0, (10, 10, 50, 50), "text", "")
        with self.assertRaises(ValueError):
            doc.add_frame(1, (50, 50, 10, 10), "text", "")

    def test_tabs_decimal_tab_maintain_link_direction_and_svg_repeat_header(self) -> None:
        # 1. 3+ spaces -> tab preserved + decimal tab alignment + right-tab fallback
        pub = PublisherDocument()
        pub.apply_style(
            "Tabbed",
            {
                "font": "ZoeMono",
                "size": 10,
                "decimal_tab_char": ".",
                "tabs": [{"pos": 120, "type": "decimal"}],
            },
        )
        f = pub.add_frame(1, (20, 20, 380, 160), "text", "", style="Tabbed")
        poured = pub.pour_text([f], "Label   12.34\nOther   NonDecimal")["frame_texts"][f]
        self.assertEqual(poured, "Label\t12.34\nOther\tNonDecimal")
        ws = VDIWorkstation(400, 300)
        pub.render_to_vdi(1, ws)
        recs = [
            (r.points[0], "".join(chr(c) for c in r.integers))
            for r in decode_gem_metafile(ws.to_gem_bytes())["records"]
            if r.command == 8
        ]
        texts = [t for _, t in recs]
        self.assertIn("12.34", texts)
        self.assertIn("NonDecimal", texts)
        x_dec = [pt[0] for pt, t in recs if t == "12.34"][0]
        x_non = [pt[0] for pt, t in recs if t == "NonDecimal"][0]
        self.assertNotEqual(x_dec, x_non)

        # 2. fit_mode="maintain" vs "best_fit"
        img_ws = VDIWorkstation(40, 20)
        img_ws.vsf_color(2)
        img_ws.v_bar(0, 0, 39, 19)
        img_p = self.tmp / "tiny.img"
        img_p.write_bytes(img_ws.to_img_bytes())
        pub_img = PublisherDocument(page_width=300, page_height=200)
        pub_img.add_frame(1, (10, 10, 110, 110), "img", str(img_p), fit_mode="best_fit")
        pub_img.add_frame(1, (130, 10, 230, 110), "img", str(img_p), fit_mode="maintain")
        ws_img = VDIWorkstation(300, 200)
        pub_img.render_to_vdi(1, ws_img)
        # best_fit stretches to y=100; maintain keeps height=20 (y=10..29)
        self.assertEqual(ws_img.v_get_pixel(30, 100), 2)
        self.assertEqual(ws_img.v_get_pixel(150, 20), 2)
        self.assertEqual(ws_img.v_get_pixel(150, 100), 0)

        # 3. Explicit link_frames direction (right -> left) + repeat_header in SVG + _next_frame_seq
        pub_dir = PublisherDocument()
        left = pub_dir.add_frame(1, (20, 40, 160, 100), "text", "")
        right = pub_dir.add_frame(1, (200, 40, 340, 100), "text", "")
        pub_dir.link_frames(right, left)
        res = pub_dir.pour_text([right, left], "START " + " ".join(f"w{i}" for i in range(45)))
        self.assertTrue(res["frame_texts"][right].startswith("START"))
        pub_dir.add_frame(1, (20, 10, 340, 30), "text", "HDR", repeat_header=True)
        pub_dir.add_frame(2, (20, 40, 340, 120), "text", "BodyP2")
        svg2 = pub_dir.export_svg(2)
        self.assertIn("HDR", svg2)

        reloaded = PublisherDocument.from_dict(pub_dir.to_dict())
        new_fid = reloaded.add_frame(2, (20, 130, 100, 160), "text", "New")
        self.assertNotIn(new_fid, pub_dir.frames)

    def test_multicolumn_render_start_page_number_sty_fields_and_hyphen_exceptions(self) -> None:
        # 1. Multi-column render_to_vdi and export_svg place lines across both columns
        p = PublisherDocument(400, 200)
        f = p.add_frame(1, (20, 20, 380, 100), "text", "", columns=2, gutter=20)
        p.pour_text([f], "\n".join(f"Line{i}" for i in range(12)))
        ws = VDIWorkstation(400, 200)
        p.render_to_vdi(1, ws)
        xs = [
            r.points[0][0]
            for r in decode_gem_metafile(ws.to_gem_bytes())["records"]
            if r.command == 8
        ]
        self.assertEqual(len(xs), 12)
        self.assertEqual(len(set(xs)), 2)
        self.assertGreater(max(xs), 180)
        svg = p.export_svg(1)
        self.assertIn("Line0", svg)
        self.assertIn("Line11", svg)
        self.assertIn(f'x="{max(xs)}"', svg)

        # 2. start_page_number offset in render_page_strings (1-page and 3-page)
        p.start_page_number = 5
        p.set_header("Page <$page> of <$lastpage>")
        p.set_header("Odd <$page>", odd_even="odd")
        p.set_header("Even <$page>", odd_even="even")
        self.assertEqual(p.render_page_strings(1)["header"], "Odd 5")
        p.set_header("Page <$page> of <$lastpage>")
        p.odd_header = None
        p.even_header = None
        self.assertEqual(p.render_page_strings(1)["header"], "Page 5 of 5")
        p.add_frame(2, (20, 20, 200, 100), "text", "P2")
        p.add_frame(3, (20, 20, 200, 100), "text", "P3")
        self.assertEqual(p.render_page_strings(1)["header"], "Page 5 of 7")
        self.assertEqual(p.render_page_strings(3)["header"], "Page 7 of 7")

        # 3. All .STY layout/typography fields measurably affect VDI framebuffer
        def _render_fb(props: dict) -> bytes:
            d = PublisherDocument(300, 200)
            d.apply_style("Sty", props)
            d.add_frame(1, (20, 20, 280, 180), "text", "AVATAR Hello\nSecond line", style="Sty")
            w = VDIWorkstation(300, 200)
            d.render_to_vdi(1, w)
            return bytes(w.framebuffer)

        base_fb = _render_fb({})
        for key, val in (
            ("tracking_pct", 40),
            ("kerning_pct", -50),
            ("text_grid", True),
            ("left_indent", 24),
            ("first_line_indent", 20),
            ("space_above", 16),
            ("space_below", 18),
        ):
            self.assertNotEqual(_render_fb({key: val}), base_fb, msg=f"{key} had no effect")
        self.assertNotEqual(
            _render_fb({"align": "right", "right_indent": 0}),
            _render_fb({"align": "right", "right_indent": 30}),
        )
        self.assertNotEqual(
            _render_fb({"space_above": 16, "ignore_space_above": False}),
            _render_fb({"space_above": 16, "ignore_space_above": True}),
        )

        # 4. hyphen_exceptions consultation + .PUB persistence roundtrip
        dh = PublisherDocument(300, 200)
        dh.apply_style("Hyph", {"hyphenation": True, "size": 10})
        dh.hyphen_exceptions = {"supercalifragilistic": ["super", "cali", "fragilistic"]}
        fh = dh.add_frame(1, (10, 10, 70, 160), "text", "", style="Hyph")
        poured = dh.pour_text([fh], "supercalifragilistic")["frame_texts"][fh]
        self.assertIn("super-", poured)
        self.assertIn("cali-", poured)
        pub_path = self.tmp / "hyph.pub"
        dh.export_pub(pub_path)
        dh2 = PublisherDocument()
        dh2.load_pub(pub_path)
        self.assertEqual(dh2.hyphen_exceptions, dh.hyphen_exceptions)

    def test_text_grid_consistency_linked_spill_first_line_indent_and_justified(self) -> None:
        # 1. text_grid + space_above single frame: pour_text, render_to_vdi, export_svg agree
        p1 = PublisherDocument(300, 200)
        p1.apply_style("G", {"size": 10, "line_space": 2, "text_grid": True, "space_above": 20})
        f1 = p1.add_frame(1, (20, 20, 150, 96), "text", "", style="G")
        res1 = p1.pour_text([f1], "P0\nP1\nP2\nP3\nP4")
        poured1 = res1["frame_texts"][f1].splitlines()
        ws1 = VDIWorkstation(300, 200)
        p1.render_to_vdi(1, ws1)
        ren1 = [
            "".join(chr(c) for c in r.integers)
            for r in decode_gem_metafile(ws1.to_gem_bytes())["records"]
            if r.command == 8
        ]
        self.assertTrue(res1["overflow"])
        self.assertEqual(ren1, poured1)
        svg1 = p1.export_svg(1)
        for line in poured1:
            self.assertIn(line, svg1)

        # 2. text_grid on unaligned fy1 frame drops zero poured lines
        p2 = PublisherDocument(300, 200)
        p2.apply_style("G", {"size": 10, "line_space": 2, "text_grid": True})
        f2 = p2.add_frame(1, (20, 13, 150, 93), "text", "", style="G")
        res2 = p2.pour_text([f2], "\n".join(f"L{i}" for i in range(6)))
        poured2 = res2["frame_texts"][f2].splitlines()
        ws2 = VDIWorkstation(300, 200)
        p2.render_to_vdi(1, ws2)
        ren2 = [
            "".join(chr(c) for c in r.integers)
            for r in decode_gem_metafile(ws2.to_gem_bytes())["records"]
            if r.command == 8
        ]
        self.assertTrue(res2["overflow"])
        self.assertEqual(ren2, poured2)

        # 3. text_grid + space_above linked f1 -> f2 spills cleanly without dropping lines
        p3 = PublisherDocument(300, 200)
        p3.apply_style("G", {"size": 10, "line_space": 2, "text_grid": True, "space_above": 20})
        fa = p3.add_frame(1, (20, 20, 150, 96), "text", "", style="G")
        fb = p3.add_frame(1, (160, 20, 290, 180), "text", "", style="G")
        p3.link_frames(fa, fb)
        res3 = p3.pour_text([fa, fb], "P0\nP1\nP2\nP3\nP4")
        self.assertFalse(res3["overflow"])
        self.assertEqual(res3["frame_texts"][fa].splitlines(), ["P0", "P1"])
        self.assertEqual(res3["frame_texts"][fb].splitlines(), ["P2", "P3", "P4"])
        ws3 = VDIWorkstation(300, 200)
        p3.render_to_vdi(1, ws3)
        ren3 = [
            "".join(chr(c) for c in r.integers)
            for r in decode_gem_metafile(ws3.to_gem_bytes())["records"]
            if r.command == 8
        ]
        self.assertEqual(ren3, ["P0", "P1", "P2", "P3", "P4"])

        # 4. Multi-column frame with text_grid + space_above renders all poured lines
        pm = PublisherDocument(400, 200)
        pm.apply_style("GM", {"size": 10, "line_space": 2, "text_grid": True, "space_above": 16})
        fm = pm.add_frame(1, (20, 20, 360, 110), "text", "", columns=2, gutter=16, style="GM")
        resm = pm.pour_text([fm], "C0\nC1\nC2\nC3\nC4\nC5")
        pouredm = resm["frame_texts"][fm].splitlines()
        wsm = VDIWorkstation(400, 200)
        pm.render_to_vdi(1, wsm)
        renm = [
            "".join(chr(c) for c in r.integers)
            for r in decode_gem_metafile(wsm.to_gem_bytes())["records"]
            if r.command == 8
        ]
        self.assertEqual(renm, pouredm)

        # 5. first_line_indent wraps line 1 cleanly inside a narrow column
        pf = PublisherDocument(300, 200)
        pf.apply_style("Ind", {"size": 10, "first_line_indent": 45})
        ff = pf.add_frame(1, (20, 20, 96, 160), "text", "", style="Ind")
        lines_ind = pf.pour_text([ff], "Hi we go now to see all")["frame_texts"][ff].splitlines()
        self.assertGreaterEqual(len(lines_ind), 2)
        self.assertLessEqual(len(lines_ind[0]), 3)
        self.assertGreater(len(lines_ind[1]), len(lines_ind[0]))

        # 6. align="justified" uses v_justified on non-final paragraph lines within column bounds
        pj = PublisherDocument(300, 200)
        pj.apply_style("Just", {"size": 18, "align": "justified"})
        fj = pj.add_frame(1, (20, 20, 220, 160), "text", "", style="Just")
        pj.pour_text([fj], "alpha beta gamma delta epsilon zeta eta theta")
        wsj = VDIWorkstation(300, 200)
        pj.render_to_vdi(1, wsj)
        recsj = decode_gem_metafile(wsj.to_gem_bytes())["records"]
        just_recs = [r for r in recsj if r.command == 11 and r.subcommand == 10]
        gtext_recs = [r for r in recsj if r.command == 8]
        self.assertEqual(len(just_recs), 2)
        self.assertEqual(len(gtext_recs), 1)
        pts = [(x, y) for y in range(200) for x in range(300) if wsj.framebuffer[y * 300 + x] != 0]
        self.assertTrue(pts)
        self.assertGreaterEqual(min(x for x, _ in pts), 22)
        self.assertLessEqual(max(x for x, _ in pts), 218)


class TestCollabF16(_IsolatedEnvMixin, unittest.TestCase):
    def test_scrap_teamwork_petals_merge_dissent_and_bundles(self) -> None:
        reg = SeatRegistry()
        reg.add_petal("aurora", 2, 0, "#ff99cc", "poet", "verse")
        hub = PresentationCollabHub(registry=reg)

        wdoc = WordChartDoc()
        wdoc.create_from_template("title_bullets", {"title": "Collab", "body": ["Item"]})
        gem = wdoc.export_gem()
        hub.share_via_scrap(".GEM", gem, seat="zoe", validate=True)
        self.assertEqual(hub.read_from_scrap(".GEM"), gem)
        with self.assertRaises(ValueError):
            hub.share_via_scrap(".GEM", b"CORRUPT", seat="zoe", validate=True)

        all_seats = list(CANONICAL_COORDS.keys()) + ["aurora"]
        res = hub.run_presentation_teamwork("Build M3 Brief", seats=all_seats)
        self.assertEqual(set(all_seats), set(res["participants"]))
        self.assertFalse(res["sentience_claimed"])
        self.assertEqual(res["tokens_used"], 0)
        self.assertFalse(res["executed"])
        self.assertTrue(res["artifacts"])

        for fmt in BUNDLE_FORMATS:
            blob = hub.export_bundle(res["bundle_id"], fmt=fmt)
            self.assertTrue(blob)
            if fmt == ".IFF":
                ft, _chunks = iff_decode(bytes(blob))
                self.assertEqual(ft, "ZPRE")
            elif fmt == ".GEM":
                decode_gem_metafile(bytes(blob))
            elif fmt == ".IMG":
                decode_gem_img(bytes(blob))

        with self.assertRaises(ValueError):
            hub.export_bundle(res["bundle_id"], fmt=".INVALID")

        merged = hub.merge_sister_contributions(
            "dissent_test",
            [
                {"seat": "zoe", "zone": "title", "content": "Option A"},
                {"seat": "gemma", "zone": "title", "content": "Option B"},
            ],
        )
        self.assertTrue(merged["has_conflicts"])
        self.assertEqual(len(merged["dissent_ledger"]), 1)
        self.assertIn("zoe", merged["attributions"])
        self.assertIn("gemma", merged["attributions"])

    def test_concurrent_scrap_writes_and_merge_populates_bundles(self) -> None:
        hub = PresentationCollabHub()
        w1 = WordChartDoc()
        w1.create_from_template("title_bullets", {"title": "Alpha", "body": ["One"]})
        g1 = w1.export_gem()
        w2 = WordChartDoc()
        w2.create_from_template("title_bullets", {"title": "Beta", "body": ["Two", "Three"]})
        g2 = w2.export_gem()

        errors: list[str] = []
        scrap_file = pathlib.Path(os.environ["ZOE_FRONTIER_SCRAP_DIR"]) / "SCRAP.GEM"

        def worker(tid: int) -> None:
            for it in range(25):
                payload = g1 if (tid + it) % 2 == 0 else g2
                try:
                    hub.share_via_scrap(".GEM", payload, seat="zoe", validate=True)
                    disk_bytes = scrap_file.read_bytes()
                    if disk_bytes not in (g1, g2):
                        errors.append(f"Torn SCRAP.GEM in thread {tid}: len={len(disk_bytes)}")
                    decode_gem_metafile(disk_bytes)
                except Exception as exc:
                    errors.append(f"Thread {tid} error: {exc}")

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])

        merged = hub.merge_sister_contributions(
            "bundle_pop",
            [
                {"seat": "zoe", "kind": "wordchart", "zone": "title", "content": "Team Title"},
                {"seat": "gemma", "kind": "wordchart", "zone": "body", "content": "Point A"},
                {"seat": "tosi", "kind": "graph", "headers": ["K", "V"], "rows": [["X", 5], ["Y", 9]]},
                {"seat": "mono", "kind": "gem", "bytes": g1},
            ],
        )
        self.assertIn("zoe", merged["attributions"])
        wch_data = json.loads(bytes(hub.export_bundle("bundle_pop", ".WCH")).decode("utf-8"))
        self.assertEqual(wch_data["zones"]["title"], "Team Title")
        self.assertIn("Point A", wch_data["zones"]["body"])
        grf_data = json.loads(bytes(hub.export_bundle("bundle_pop", ".GRF")).decode("utf-8"))
        self.assertEqual(grf_data["rows"], [["X", 5], ["Y", 9]])

    def test_explicit_scrap_dir_and_injected_aes_honored(self) -> None:
        env_scrap = self.tmp / "env_scrap"
        os.environ["ZOE_FRONTIER_SCRAP_DIR"] = str(env_scrap)
        custom_scrap = self.tmp / "custom_scrap"

        wdoc = WordChartDoc()
        wdoc.create_from_template("title_bullets", {"title": "ScrapTest", "body": ["Row"]})
        gem = wdoc.export_gem()

        hub = PresentationCollabHub(scrap_dir=custom_scrap)
        self.assertEqual(pathlib.Path(hub.dri.resolve_path("scrap:")), custom_scrap)
        self.assertEqual(
            pathlib.Path(hub.dri.resolve_path("scrap:SCRAP.GEM")),
            custom_scrap / "SCRAP.GEM",
        )
        hub.share_via_scrap(".GEM", gem, seat="zoe", validate=True)
        self.assertEqual((custom_scrap / "SCRAP.GEM").read_bytes(), gem)
        self.assertFalse((env_scrap / "SCRAP.GEM").exists())

        aes_scrap = self.tmp / "aes_scrap"
        hub_aes = PresentationCollabHub(aes=AESKernel(scrap_dir=aes_scrap))
        self.assertEqual(pathlib.Path(hub_aes.dri.resolve_path("scrap:")), aes_scrap)
        hub_aes.share_via_scrap(".GEM", gem, seat="gemma", validate=True)
        self.assertEqual((aes_scrap / "SCRAP.GEM").read_bytes(), gem)

    def test_long_state_and_scrap_paths_over_128_chars(self) -> None:
        long_base = (
            self.tmp
            / "seg_alpha_1234567890"
            / "seg_beta_1234567890"
            / "seg_gamma_1234567890"
            / "seg_delta_1234567890"
            / "seg_epsilon_1234567890"
            / "seg_zeta_1234567890"
        )
        long_state = long_base / "state"
        long_scrap = long_base / "scrap"
        self.assertGreaterEqual(len(str(long_state)), 108)
        self.assertGreater(len(str(long_scrap)), 128)

        hub = PresentationCollabHub(state_dir=long_state, scrap_dir=long_scrap)
        self.assertEqual(pathlib.Path(hub.dri.resolve_path("scrap:")), long_scrap)
        self.assertEqual(
            pathlib.Path(hub.dri.resolve_path("scrap:SCRAP.GEM")),
            long_scrap / "SCRAP.GEM",
        )
        self.assertEqual(
            pathlib.Path(hub.dri.resolve_path("gempages:")),
            long_state / "presentation_bundles",
        )
        self.assertIs(hub.dri.ipc_send("DRAW_PLUS", "PING", {})["ok"], True)

        tw_res = hub.run_presentation_teamwork("Long Path Check", seats=["zoe", "gemma"])
        self.assertEqual(set(tw_res["participants"]), {"zoe", "gemma"})

        merged = hub.merge_sister_contributions(
            "long_merge",
            [
                {"seat": "zoe", "zone": "title", "content": "Long Path Title"},
                {"seat": "gemma", "zone": "body", "content": "Item 1"},
            ],
        )
        self.assertIn("zoe", merged["attributions"])
        self.assertIn("gemma", merged["attributions"])

    def test_unsplittable_single_component_over_128_chars_non_fatal(self) -> None:
        huge_dir = self.tmp / ("x" * 140)
        hub = PresentationCollabHub(state_dir=huge_dir / "st", scrap_dir=huge_dir / "sc")
        self.assertIs(hub.dri.ipc_send("WORDCHART", "PING", {})["ok"], True)

        wdoc = WordChartDoc()
        wdoc.create_from_template("title_bullets", {"title": "Huge", "body": ["One"]})
        gem = wdoc.export_gem()
        hub.share_via_scrap(".GEM", gem, seat="zoe", validate=True)
        self.assertEqual(hub.read_from_scrap(".GEM"), gem)


if __name__ == "__main__":
    unittest.main()
