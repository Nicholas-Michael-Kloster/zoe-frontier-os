"""Tier 5 white-box adversarial regression tests across all Zoe Frontier OS subsystems."""

from __future__ import annotations

import contextlib
import io
import json
import os
import pathlib
import py_compile
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from zoe_frontier_os.cli import main as cli_main
from zoe_frontier_os.core.aes import AESError, AESKernel, G_STRING, OBJECT, R_TREE
from zoe_frontier_os.core.dri_os import AccessManagerISAM, DRIError, VConsole, iff_decode, iff_encode
from zoe_frontier_os.core.fontware import FontManager, FontwareEngine, FontwareError
from zoe_frontier_os.core.rcs import RCSError, RCSDocument, RSHDR_FMT, TREE_DIALOG
from zoe_frontier_os.core.vdi import (
    MD_ERASE,
    MD_REPLACE,
    MD_TRANS,
    MD_XOR,
    MFDB,
    VDIWorkstation,
    decode_gem_metafile,
    encode_gem_img,
)
from zoe_frontier_os.desktop.desktop_shell import DesktopShell, HyperCardStack
from zoe_frontier_os.desktop.web_server import create_server
from zoe_frontier_os.docs_library.teacher import DocsTeacher
from zoe_frontier_os.presentation.collab import PresentationCollabHub
from zoe_frontier_os.presentation.graph import GraphDocument
from zoe_frontier_os.science.petsc_core import DMDA, DMPlex, TS, Vec
from zoe_frontier_os.studio.drawing_studio import DrawingStudio
from zoe_frontier_os.studio.music_maker import SIDEngine
from zoe_frontier_os.teamwork.engine import TeamworkEngine
from zoe_frontier_os.teamwork.seats import SeatRegistry

try:
    from zoe_frontier_os.tests_e2e.test_r5_invariants import (
        RUN_START_EPOCH,
        _is_permitted_external_cache_dir,
        _is_permitted_external_cache_file,
        _is_permitted_external_monorepo_dir,
        _is_permitted_external_pycache_dir,
        _is_permitted_external_pycache_file,
    )
    _HAS_E2E_R5 = True
except ModuleNotFoundError:
    _HAS_E2E_R5 = False
    RUN_START_EPOCH = 0.0
    _is_permitted_external_cache_dir = None  # type: ignore[assignment]
    _is_permitted_external_cache_file = None  # type: ignore[assignment]
    _is_permitted_external_monorepo_dir = None  # type: ignore[assignment]
    _is_permitted_external_pycache_dir = None  # type: ignore[assignment]
    _is_permitted_external_pycache_file = None  # type: ignore[assignment]


class _IsolatedTier5Mixin:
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
            if key != "HONEYCOMB_REGISTRY_PATH" and key not in ("NO_COLOR", "TERM"):
                pathlib.Path(val).mkdir(parents=True, exist_ok=True)
            os.environ[key] = val

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._env_backup)
        self._tmpdir.cleanup()
        super().tearDown()


class TestTier5Adversarial(_IsolatedTier5Mixin, unittest.TestCase):
    def test_teacher_telemetry_matches_actual_records_bytes_nnz_and_cell_stratum(self) -> None:
        teacher = DocsTeacher()

        # 1. GEM record counts must reflect recs["records"], not len(dict) == 8
        res_vdi = teacher.run_tutorial_step("gem_vdi_gdos", 0)
        self.assertEqual(res_vdi["action"], "vdi_bezier")
        self.assertNotEqual(res_vdi["artifacts"]["gem_records"], 8)
        self.assertLess(res_vdi["artifacts"]["gem_records"], 8)
        self.assertIn(f"{res_vdi['artifacts']['gem_records']} records", res_vdi["summary"])

        res_wc = teacher.run_tutorial_step("gem_wordchart", 0)
        self.assertEqual(res_wc["action"], "wordchart_create")
        self.assertGreater(res_wc["artifacts"]["gem_records"], 8)
        self.assertIn(f"{res_wc['artifacts']['gem_records']} records", res_wc["summary"])

        res_gr = teacher.run_tutorial_step("gem_graph", 0)
        self.assertEqual(res_gr["action"], "graph_scientific")
        self.assertGreater(res_gr["artifacts"]["gem_records"], 8)
        self.assertIn(f"{res_gr['artifacts']['gem_records']} records", res_gr["summary"])

        res_arch = teacher.run_tutorial_step("archive_software_lineage", 0)
        self.assertEqual(res_arch["action"], "archive_lineage_gem31")
        self.assertGreater(res_arch["artifacts"]["gem_records"], 8)
        self.assertIn(f"{res_arch['artifacts']['gem_records']} records", res_arch["summary"])

        # 2. aes_scrap must report actual written bytes == read_bytes, not bitmask 4
        res_scrap = teacher.run_tutorial_step("gem_aes_toolkit", 1)
        self.assertEqual(res_scrap["action"], "aes_scrap")
        self.assertEqual(res_scrap["artifacts"]["written_bytes"], res_scrap["artifacts"]["read_bytes"])
        self.assertGreater(res_scrap["artifacts"]["written_bytes"], 4)

        # 3. petsc_dmda_laplacian must report sparse CSR nnz (len(A.data) = 156), not 1296
        res_dmda = teacher.run_tutorial_step("petsc_data_mesh", 0)
        self.assertEqual(res_dmda["action"], "petsc_dmda_laplacian")
        self.assertEqual(res_dmda["artifacts"]["nnz"], 156)
        self.assertLess(res_dmda["artifacts"]["nnz"], 36 * 36)

        # 4. petsc_dmplex_hasse must query an actual stratum-2 cell (3 edges in cone, 7 in closure)
        res_plex = teacher.run_tutorial_step("petsc_data_mesh", 1)
        self.assertEqual(res_plex["action"], "petsc_dmplex_hasse")
        plex = DMPlex.unit_square_tri(2, 2)
        self.assertIn(res_plex["artifacts"]["cell_id"], plex.stratum_points(2))
        self.assertEqual(len(res_plex["artifacts"]["cone"]), 3)
        self.assertEqual(len(res_plex["artifacts"]["closure"]), 7)

        # 5. archive_ls_lr_index must report parsed entries & records counts, not dict key counts
        res_idx = teacher.run_tutorial_step("archive_taxonomy_manifests", 1)
        self.assertEqual(res_idx["action"], "archive_ls_lr_index")
        self.assertEqual(res_idx["artifacts"]["ls_lr_count"], 1)
        self.assertEqual(res_idx["artifacts"]["index_count"], 1)

    def test_vdi_img_pat0_cellarray_validation_metafile_replay_and_vrt_overlap(self) -> None:
        # 1. encode_gem_img rejects pattern_size <= 0
        with self.assertRaises(ValueError):
            encode_gem_img(bytes([0, 1, 2, 3] * 4), 4, 4, planes=1, pattern_size=0)
        with self.assertRaises(ValueError):
            encode_gem_img(bytes([0, 1, 2, 3] * 4), 4, 4, planes=1, pattern_size=-2)

        # 2. v_cellarray rejects invalid dimensions or insufficient cells
        ws = VDIWorkstation(20, 20)
        ws.v_opnwk()
        with self.assertRaises(ValueError):
            ws.v_cellarray((0, 0, 9, 9), row_len=0, num_rows=2, cells=[1, 2])
        with self.assertRaises(ValueError):
            ws.v_cellarray((0, 0, 9, 9), row_len=2, num_rows=0, cells=[1, 2])
        with self.assertRaises(ValueError):
            ws.v_cellarray((0, 0, 9, 9), row_len=2, num_rows=2, cells=[1, 2, 3])

        # 3. v_cellarray preserves row_len & num_rows across .GEM metafile replay
        ws.v_cellarray((0, 0, 9, 9), row_len=2, num_rows=2, cells=[1, 2, 3, 4])
        gem = ws.to_gem_bytes()
        ws2 = VDIWorkstation(20, 20)
        ws2.v_opnwk()
        ws2.load_gem_bytes(gem)
        orig_corners = [ws.v_get_pixel(0, 0), ws.v_get_pixel(9, 0), ws.v_get_pixel(0, 9), ws.v_get_pixel(9, 9)]
        replay_corners = [ws2.v_get_pixel(0, 0), ws2.v_get_pixel(9, 0), ws2.v_get_pixel(0, 9), ws2.v_get_pixel(9, 9)]
        self.assertEqual(orig_corners, [1, 2, 3, 4])
        self.assertEqual(replay_corners, orig_corners)

        # Non-square 3x2 grid also replays faithfully
        ws_ns = VDIWorkstation(18, 12)
        ws_ns.v_opnwk()
        ws_ns.v_cellarray((0, 0, 17, 11), row_len=3, num_rows=2, cells=[1, 2, 3, 4, 5, 6])
        ws_ns2 = VDIWorkstation(18, 12)
        ws_ns2.v_opnwk()
        ws_ns2.load_gem_bytes(ws_ns.to_gem_bytes())
        self.assertEqual(ws_ns2.framebuffer, ws_ns.framebuffer)

        # 4. vrt_cpyfm overlapping src_mfdb is dst_mfdb matches snapshot semantics + bounds clipping
        for mode in (MD_REPLACE, MD_TRANS, MD_XOR, MD_ERASE):
            m_snap = MFDB.create(8, 1, nplanes=1, stand=0)
            m_copy = MFDB.create(8, 1, nplanes=1, stand=0)
            assert isinstance(m_snap.fd_addr, bytearray) and isinstance(m_copy.fd_addr, bytearray)
            initial = [1, 1, 0, 1, 0, 0, 0, 0]
            m_snap.fd_addr[:] = bytes(initial)
            m_copy.fd_addr[:] = bytes(initial)

            tmp_src = MFDB.create(8, 1, nplanes=1, stand=0)
            assert isinstance(tmp_src.fd_addr, bytearray)
            tmp_src.fd_addr[:] = bytes(initial)

            ws.vrt_cpyfm(mode, [0, 0, 3, 0, 2, 0, 5, 0], tmp_src, m_copy, (1, 0))
            ws.vrt_cpyfm(mode, [0, 0, 3, 0, 2, 0, 5, 0], m_snap, m_snap, (1, 0))
            self.assertEqual(list(m_snap.fd_addr), list(m_copy.fd_addr), f"mode {mode} overlap mismatch")

        # Huge/negative out-of-bounds coordinates clip cleanly without hanging
        ws.vrt_cpyfm(MD_REPLACE, [-50, -50, 1000000, 1000000, -10, -10, 1000040, 1000040], m_snap, m_snap, (1, 0))

    def test_aes_form_do_oob_obj_and_scrp_write_path_chars(self) -> None:
        aes = AESKernel(scrap_dir=self.tmp / "scrap")
        aes.appl_init("T5AES")
        tree = [
            OBJECT(ob_next=-1, ob_head=1, ob_tail=1, ob_type=R_TREE, ob_x=0, ob_y=0, ob_width=100, ob_height=60),
            OBJECT(ob_next=0, ob_head=-1, ob_tail=-1, ob_type=G_STRING, ob_spec="OK", ob_x=10, ob_y=10, ob_width=40, ob_height=16),
        ]
        with self.assertRaises(AESError):
            aes.form_do(tree, 0, simulated_events=[{"type": "click", "obj": 999, "clicks": 1}])

        for bad_fmt in ("../escaped_target", "dir/sub", "dir\\sub", "", ".", "bad\x00fmt", "a.b"):
            with self.assertRaises(AESError):
                aes.scrp_write(bad_fmt, b"DATA")
            with self.assertRaises(AESError):
                aes.scrp_read(bad_fmt)

    def test_rcs_corrupt_offsets_raise_rcserror_and_export_rsh_escapes_quotes(self) -> None:
        doc = RCSDocument()
        tid = doc.add_tree("MAIN", kind=TREE_DIALOG, width=200, height=100)
        doc.add_object(
            tid,
            0,
            OBJECT(ob_type=G_STRING, ob_spec='He said "hi"\\next\nline\t!', ob_x=10, ob_y=10, ob_width=100, ob_height=16),
        )
        rsh = doc.export_rsh()
        self.assertIn(r'(LONG)"He said \"hi\"\\next\nline\t!"', rsh)

        valid = bytearray(doc.compile_rsc())
        # Corrupt tree_offs[0] to OOB 99999
        rsh_trindex = struct.unpack_from("<H", valid, 18)[0]
        corrupt_tree = bytearray(valid)
        struct.pack_into("<I", corrupt_tree, rsh_trindex, 99999)
        with self.assertRaises(RCSError):
            RCSDocument.parse_rsc(bytes(corrupt_tree))

        # Corrupt rsh_nobs to bogus 9999 while keeping rsh_rssize == len(data)
        corrupt_nobs = bytearray(valid)
        struct.pack_into("<H", corrupt_nobs, 20, 9999)
        with self.assertRaises(RCSError):
            RCSDocument.parse_rsc(bytes(corrupt_nobs))

    def test_fontware_decode_fnt_oob_char_offset_raises_fontware_error(self) -> None:
        fm = FontManager()
        face = fm.get_font("ZoeMono")
        fnt_bytes = bytearray(FontwareEngine.encode_fnt(face))
        char_ptr = struct.unpack_from("<I", fnt_bytes, 72)[0]
        # Corrupt char_offsets[1] to 65535
        struct.pack_into("<H", fnt_bytes, char_ptr + 2, 65535)
        with self.assertRaises(FontwareError):
            FontwareEngine.decode_fnt(bytes(fnt_bytes))

    def test_dri_vconsole_positive_dims_and_isam_type_guard(self) -> None:
        for bad_cols, bad_rows in ((0, 0), (0, 25), (80, 0), (-5, 10), (80, -1)):
            with self.assertRaises(DRIError):
                VConsole("bad", cols=bad_cols, rows=bad_rows)

        # Bytes-only index works cleanly
        isam_b = AccessManagerISAM()
        isam_b.add_key(b"alpha", 1)
        isam_b.add_key(b"beta", 2)
        self.assertEqual(isam_b.ser_key(b"a"), (b"alpha", 1))
        self.assertEqual(len(isam_b.range_scan(b"a", b"z")), 2)
        # Mixed str queries on bytes index raise DRIError (not raw TypeError)
        with self.assertRaises(DRIError):
            isam_b.ser_key("a")
        with self.assertRaises(DRIError):
            isam_b.range_scan("a", "z")
        with self.assertRaises(DRIError):
            isam_b.insert("gamma", 3)
        with self.assertRaises(DRIError):
            isam_b.search("alpha")

        # Str-only index works cleanly and rejects bytes
        isam_s = AccessManagerISAM()
        isam_s.add_key("alpha", 1)
        self.assertEqual(isam_s.ser_key("a"), ("alpha", 1))
        with self.assertRaises(DRIError):
            isam_s.ser_key(b"a")

    def test_teamwork_sync_removes_deleted_petal_persists_roundtable_and_unique_run_id(self) -> None:
        reg = SeatRegistry()
        reg.add_petal("amber_petal", 3, 0, "#ffaa00", "qa", "verification")
        synced_path = pathlib.Path(reg.sync_to_honeycomb())
        data1 = json.loads(synced_path.read_text(encoding="utf-8"))
        self.assertIn("amber_petal", data1["rooms"])

        reg.remove_petal("amber_petal")
        reg.sync_to_honeycomb()
        data2 = json.loads(synced_path.read_text(encoding="utf-8"))
        self.assertEqual([p["name"] for p in data2["petals"]], [])
        self.assertNotIn("amber_petal", data2["rooms"])

        # Roundtable persistence across fresh SeatRegistry instances
        reg.create_roundtable("rt1", ["zoe", "gemma"], theme="Roundtable Persistence")
        reg2 = SeatRegistry()
        attached = reg2.attach_petal("rt1", "tosi", summary="joined")
        self.assertEqual(attached["active_seats"], ["zoe", "gemma", "tosi"])
        detached = reg2.detach_petal("rt1", "gemma", decision="hand off")
        self.assertEqual(detached["active_seats"], ["zoe", "tosi"])

        # Unique run_ids across fresh TeamworkEngine instances
        eng1 = TeamworkEngine()
        r1 = eng1.invoke("/teamwork/teamwork Audit VDI", mode="offline")
        eng2 = TeamworkEngine()
        r2 = eng2.invoke("/teamwork/teamwork Audit VDI", mode="offline")
        self.assertNotEqual(r1.run_id, r2.run_id)
        p1 = {a["path"] for a in r1.artifacts}
        p2 = {a["path"] for a in r2.artifacts}
        self.assertTrue(p1.isdisjoint(p2))
        for p in p1 | p2:
            self.assertTrue(pathlib.Path(p).exists())

    def test_desktop_hypercard_quoted_spaces_bfs_negative_and_snapshot_syncs_isam(self) -> None:
        stack = HyperCardStack(
            cards=[
                {"id": "c1", "title": "Start"},
                {"id": "c2", "title": "Title With Spaces"},
            ]
        )
        res = stack.execute_script('go card "Title With Spaces"')
        self.assertEqual(res["card"]["title"], "Title With Spaces")
        self.assertEqual(stack.current_card()["id"], "c2")

        sh = DesktopShell()
        sh.index_bfs_doc("BeforeSnapDoc", {"score": -3, "title": "Negative Score"})
        self.assertEqual(len(sh.bfs_query("score <= -1")), 1)
        self.assertEqual(len(sh.bfs_query("score >= -5.5")), 1)
        self.assertEqual(sh.bfs_query("score ~= -1"), [])

        snap1 = sh.create_snapshot("checkpoint")
        sh.index_bfs_doc("AfterSnapDoc", {"score": 42, "title": "Transient"})
        self.assertIsNotNone(sh.isam.search("AfterSnapDoc"))

        sh.restore_snapshot(snap1)
        self.assertNotIn("AfterSnapDoc", sh._bfs_docs)
        self.assertIsNone(sh.isam.search("AfterSnapDoc"))
        self.assertIsNotNone(sh.isam.search("BeforeSnapDoc"))

        # Fresh DesktopShell sharing snapshot_dir produces non-colliding IDs
        sh2 = DesktopShell()
        snap2 = sh2.create_snapshot("checkpoint")
        self.assertNotEqual(snap1, snap2)
        self.assertTrue((sh.snapshot_dir / f"{snap1}.json").exists())
        self.assertTrue((sh.snapshot_dir / f"{snap2}.json").exists())

    def test_studio_music_inf_short_adsr_and_drawing_oob_gradient(self) -> None:
        with self.assertRaises(ValueError):
            SIDEngine(sample_rate=float("inf"))  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            SIDEngine(sample_rate=float("nan"))  # type: ignore[arg-type]

        eng = SIDEngine()
        with self.assertRaises(ValueError):
            eng.add_pattern("bad_dict", [{"note": "C4", "adsr": [0.1, 0.2]}])
        with self.assertRaises(ValueError):
            eng.add_pattern("bad_nan", [{"note": "C4", "adsr": [0.1, 0.2, float("nan"), 0.1]}])
        with self.assertRaises(ValueError):
            eng.add_pattern("bad_tuple", [(0, "C4", "pulse", 0.5, 0, (0.1, 0.2))])

        ds = DrawingStudio(24, 21)
        with self.assertRaises(ValueError):
            ds.add_gradient((100, 100, 200, 200), stops=[(0.0, 1), (1.0, 2)])
        with self.assertRaises(ValueError):
            ds.add_gradient((-20, -20, -5, -5), stops=[(0.0, 1), (1.0, 2)])
        self.assertEqual(ds.gradients, [])

        # Partial overlap still clips cleanly with non-inverted coords
        entry = ds.add_gradient((-5, -5, 10, 10), stops=[(0.0, 1), (1.0, 3)])
        self.assertEqual(entry["rect"], (0, 0, 10, 10))
        dp = ds.to_draw_plus()
        self.assertTrue(all(s["x1"] <= s["x2"] and s["y1"] <= s["y2"] for s in dp.shapes if "x1" in s))

    def test_petsc_dmda_2d_neumann_ghosts_and_ts_nan_t_end(self) -> None:
        da = DMDA(3, 3, bc="neumann")
        g = Vec([float(i + 1) for i in range(9)])
        loc = da.global_to_local(g)
        lw = 5
        # Left ghost of row j=0 (lj=1, li=0) matches g[0] == 1.0
        self.assertEqual(loc[1 * lw + 0], 1.0)
        # Right ghost of row j=0 (lj=1, li=4) matches g[2] == 3.0
        self.assertEqual(loc[1 * lw + 4], 3.0)
        # Bottom/top ghost of col i=1 (lj=0, li=2) matches g[1] == 2.0
        self.assertEqual(loc[0 * lw + 2], 2.0)
        # Top ghost of row j=2, col i=2 (lj=4, li=3) matches g[8] == 9.0
        self.assertEqual(loc[4 * lw + 3], 9.0)
        # Corner ghost (lj=0, li=0) matches g[0] == 1.0
        self.assertEqual(loc[0], 1.0)

        ts = TS(method="rk4", dt=0.05)
        for bad_t in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                ts.solve(lambda _t, u: u, [1.0], t0=0.0, t_end=bad_t)
            with self.assertRaises(ValueError):
                ts.solve(lambda _t, u: u, [1.0], t0=bad_t, t_end=1.0)

    @unittest.skipUnless(_HAS_E2E_R5, "zoe_frontier_os.tests_e2e is excluded from public distribution")
    def test_r5_invariants_rejects_intermediate_symlink_ancestors(self) -> None:
        repo = self.tmp / "fake_repo"
        outside = self.tmp / "outside_dir"
        repo.mkdir()
        outside.mkdir()
        (outside / "cache").mkdir()
        (outside / "cache" / "nodeids").write_text('["ok"]', encoding="utf-8")

        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
        (repo / ".gitignore").write_text(".pytest_cache/\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", ".gitignore"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.email=test@example.com", "-c", "user.name=Test", "commit", "-q", "-m", "init"],
            check=True,
        )

        cache_root = repo / ".pytest_cache"
        cache_root.mkdir()
        (cache_root / "CACHEDIR.TAG").write_text(
            "Signature: 8a477f597d28d172789f06886806bc55\n", encoding="utf-8"
        )
        (cache_root / "README.md").write_text("pytest cache\n", encoding="utf-8")
        # Symlink intermediate component .pytest_cache/v -> outside_dir
        (cache_root / "v").symlink_to(outside)

        target_file = cache_root / "v" / "cache" / "nodeids"
        target_dir = cache_root / "v" / "cache"
        self.assertFalse(_is_permitted_external_cache_file(repo, target_file))
        self.assertFalse(_is_permitted_external_cache_dir(repo, target_dir))

        # Genuine non-symlinked .pytest_cache/v/cache/nodeids passes cleanly
        (cache_root / "v").unlink()
        (cache_root / "v" / "cache").mkdir(parents=True)
        (cache_root / "v" / "cache" / "nodeids").write_text('["ok"]', encoding="utf-8")
        self.assertTrue(_is_permitted_external_cache_file(repo, target_file))
        self.assertTrue(_is_permitted_external_cache_dir(repo, target_dir))

    def test_graph_nan_values_render_and_export_gem_gracefully(self) -> None:
        for chart_type in ("bar", "bar_3d", "bar_line", "line", "area", "pie", "symbol", "map"):
            gd = GraphDocument()
            gd.set_title("NaN Stress", chart_type)
            gd.set_chart_type(chart_type)
            gd.set_data(["Label", "V1", "V2"], [["A", float("nan"), 5.0], ["B", 10.0, float("nan")]])
            gd.axis_opts["min"] = float("nan")
            gd.axis_opts["max"] = float("nan")
            gem = gd.export_gem(240, 180)
            parsed = decode_gem_metafile(gem)
            self.assertGreater(len(parsed["records"]), 0)

        # All-NaN dataset renders clean "No Data" fallback
        gd_all_nan = GraphDocument()
        gd_all_nan.set_data(["Label", "Value"], [["A", float("nan")], ["B", float("nan")]])
        ws = VDIWorkstation(200, 150)
        ws.v_opnwk()
        gd_all_nan.render_to_vdi(ws)
        self.assertGreater(len(ws.to_gem_bytes()), 30)

    def test_vdi_cellarray_large_chunked_nonsquare_replay_exact(self) -> None:
        # 1. h < num_rows (200x200 cells onto 200x100 -> 40,000 > 32,767)
        ws_down = VDIWorkstation(200, 100)
        ws_down.v_opnwk()
        cells_200 = [((r * 7 + c * 3) % 15) + 1 for r in range(200) for c in range(200)]
        ws_down.v_cellarray((0, 0, 199, 99), row_len=200, num_rows=200, cells=cells_200)
        ws_down_r = VDIWorkstation(200, 100)
        ws_down_r.v_opnwk()
        ws_down_r.load_gem_bytes(ws_down.to_gem_bytes())
        self.assertEqual(ws_down_r.framebuffer, ws_down.framebuffer)

        # 2. h > num_rows (500x70 = 35,000 > 32,767 onto height 110)
        ws_up = VDIWorkstation(160, 120)
        ws_up.v_opnwk()
        cells_up = [((r * 5 + c) % 15) + 1 for r in range(70) for c in range(500)]
        ws_up.v_cellarray((10, 5, 149, 114), row_len=500, num_rows=70, cells=cells_up)
        ws_up_r = VDIWorkstation(160, 120)
        ws_up_r.v_opnwk()
        ws_up_r.load_gem_bytes(ws_up.to_gem_bytes())
        self.assertEqual(ws_up_r.framebuffer, ws_up.framebuffer)

        # 3. h == num_rows (200x200 onto 200x200 -> 40,000 > 32,767)
        ws_eq = VDIWorkstation(200, 200)
        ws_eq.v_opnwk()
        ws_eq.v_cellarray((0, 0, 199, 199), row_len=200, num_rows=200, cells=cells_200)
        ws_eq_r = VDIWorkstation(200, 200)
        ws_eq_r.v_opnwk()
        ws_eq_r.load_gem_bytes(ws_eq.to_gem_bytes())
        self.assertEqual(ws_eq_r.framebuffer, ws_eq.framebuffer)

    def test_collab_scrap_rejects_unsafe_formats(self) -> None:
        sdir = self.tmp / "collab_scrap"
        hub = PresentationCollabHub(scrap_dir=sdir)
        for bad_fmt in ("../escaped", "dir/sub", "dir\\sub", "a.b", "", ".", "bad\x00fmt", 123):
            with self.assertRaises((AESError, ValueError)):
                hub.share_via_scrap(bad_fmt, b"DATA")  # type: ignore[arg-type]
            with self.assertRaises((AESError, ValueError)):
                hub.read_from_scrap(bad_fmt)  # type: ignore[arg-type]

        # Valid formats continue working cleanly
        for good_fmt in ("GEM", ".GEM", "TXT", "WCH", "GRF", "PUB"):
            hub.share_via_scrap(good_fmt, f"payload-{good_fmt}".encode("utf-8"), seat="zoe")
            self.assertEqual(
                hub.read_from_scrap(good_fmt),
                f"payload-{good_fmt}".encode("utf-8"),
            )
        self.assertFalse((self.tmp / "escaped").exists())
        self.assertFalse((sdir / "SCRAP.DIR\\SUB").exists())
        self.assertFalse((sdir / "SCRAP.A.B").exists())

    def test_dri_isam_rejects_nan_and_inf_keys(self) -> None:
        isam = AccessManagerISAM()
        isam.insert(1.0, "one")
        for bad_key in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(DRIError):
                isam.insert(bad_key, 99)
            with self.assertRaises(DRIError):
                isam.search(bad_key)
            with self.assertRaises(DRIError):
                isam.delete(bad_key)
            with self.assertRaises(DRIError):
                isam.range_scan(bad_key, 2.0)
            with self.assertRaises(DRIError):
                isam.range_scan(0.0, bad_key)

        isam.insert(2.5, "two_half")
        isam.insert(-3.0, "neg_three")
        self.assertTrue(isam.verify_invariants())
        self.assertEqual(isam.search(2.5), "two_half")

    def test_rcs_rejects_ntree_with_zero_nobs_or_oob_rsh_object(self) -> None:
        # rsh_ntree=1, rsh_nobs=0, OOB rsh_object=50000
        blob_oob = bytearray(40)
        struct.pack_into(
            RSHDR_FMT,
            blob_oob,
            0,
            1, 50000, 36, 36, 36, 36, 36, 36, 36, 36,
            0, 1, 0, 0, 0, 0, 0, 40,
        )
        struct.pack_into("<I", blob_oob, 36, 50000)
        with self.assertRaises(RCSError):
            RCSDocument.parse_rsc(bytes(blob_oob))

        # rsh_ntree=1, rsh_nobs=0, in-bounds rsh_object=36
        blob_zero_obs = bytearray(40)
        struct.pack_into(
            RSHDR_FMT,
            blob_zero_obs,
            0,
            1, 36, 36, 36, 36, 36, 36, 36, 36, 36,
            0, 1, 0, 0, 0, 0, 0, 40,
        )
        struct.pack_into("<I", blob_zero_obs, 36, 36)
        with self.assertRaises(RCSError):
            RCSDocument.parse_rsc(bytes(blob_zero_obs))

        # Valid empty 36-byte .RSC (0 trees, 0 obs) parses cleanly
        empty_blob = struct.pack(
            RSHDR_FMT,
            1, 36, 36, 36, 36, 36, 36, 36, 36, 36,
            0, 0, 0, 0, 0, 0, 0, 36,
        )
        parsed_empty = RCSDocument.parse_rsc(empty_blob)
        self.assertEqual(parsed_empty.trees, [])

    def test_graph_log_y_extreme_float_no_overflow(self) -> None:
        gd = GraphDocument()
        gd.set_title("Extreme LogY", "line")
        gd.set_chart_type("line")
        gd.axis_opts["log_y"] = True
        gd.set_data(["Label", "Val"], [["A", 1e308], ["B", 1e308]])
        gem = gd.export_gem(200, 150)
        parsed = decode_gem_metafile(gem)
        self.assertGreater(len(parsed["records"]), 0)

        gd2 = GraphDocument()
        gd2.set_chart_type("bar")
        gd2.axis_opts["log_y"] = True
        gd2.set_data(["Label", "Val"], [["A", 1e-320], ["B", 1e308]])
        self.assertGreater(len(decode_gem_metafile(gd2.export_gem(200, 150))["records"]), 0)

    def test_cli_docs_bare_prints_help(self) -> None:
        res = subprocess.run(
            ["/usr/bin/python3", str(pathlib.Path(__file__).resolve().parents[2] / "zoe-frontier"), "docs"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(res.returncode, 0)
        self.assertIn("search", res.stdout.lower())
        self.assertEqual(res.stderr, "")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(cli_main(["docs"]), 0)
        self.assertIn("search", buf.getvalue().lower())

    def test_http_desktop_action_rejects_non_string_predicate_and_tear_off_types(self) -> None:
        srv = create_server(host="127.0.0.1", port=0)
        port = srv.server_address[1]
        srv.shell.index_bfs_doc("Doc1", {"score": 10, "title": "Valid"})
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{port}"

            def post_action(body: dict) -> tuple[int, dict]:
                req = urllib.request.Request(
                    f"{base}/api/desktop/action",
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with urllib.request.urlopen(req, timeout=10) as r:
                        return r.status, json.loads(r.read().decode("utf-8"))
                except urllib.error.HTTPError as exc:
                    try:
                        return exc.code, json.loads(exc.read().decode("utf-8"))
                    finally:
                        exc.close()

            status_ok, data_ok = post_action({"action": "bfs_query", "predicate": "score >= 5"})
            self.assertEqual(status_ok, 200)
            self.assertEqual(len(data_ok["hits"]), 1)

            for bad_pred in (123, True, None, [], {}, ""):
                code, err = post_action({"action": "bfs_query", "predicate": bad_pred})
                self.assertEqual(code, 400, f"Expected 400 for predicate={bad_pred!r}, got {code}: {err}")
                self.assertFalse(err["ok"])

            for bad_pad in (123, True, None, []):
                code, err = post_action({"action": "tear_off", "pad_name": bad_pad})
                self.assertEqual(code, 400, f"Expected 400 for pad_name={bad_pad!r}, got {code}: {err}")
                self.assertFalse(err["ok"])

            for bad_title in (123, True, [], {}):
                code, err = post_action({"action": "tear_off", "pad_name": "note_pad", "title": bad_title})
                self.assertEqual(code, 400, f"Expected 400 for title={bad_title!r}, got {code}: {err}")
                self.assertFalse(err["ok"])

            code_none, data_none = post_action({"action": "tear_off", "pad_name": "note_pad", "title": None})
            self.assertEqual(code_none, 200)
            self.assertIsInstance(data_none["title"], str)

            code_str, data_str = post_action({"action": "tear_off", "pad_name": "note_pad", "title": "My Note"})
            self.assertEqual(code_str, 200)
            self.assertEqual(data_str["title"], "My Note")
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=3)

    def test_dri_iff_decode_rejects_container_size_lt_4(self) -> None:
        for bad_blob in (
            b"FORM\x00\x00\x00\x02ABCD",
            b"FORM\x00\x00\x00\x00ABCD",
            b"LIST\x00\x00\x00\x03ABCD",
            b"CAT \x00\x00\x00\x01ABCD",
        ):
            with self.assertRaises(DRIError):
                iff_decode(bad_blob)

        empty_valid = iff_encode("ZSID", [])
        self.assertEqual(iff_decode(empty_valid), ("ZSID", []))

    def test_sid_rejects_nan_volume_and_pattern_pw(self) -> None:
        sid = SIDEngine()
        for bad_val in (float("nan"), float("inf"), float("-inf"), True, "0.5"):
            with self.assertRaises(ValueError):
                sid.set_voice(0, waveform="pulse", freq=220.0, volume=bad_val)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                sid.add_pattern("bad_dict", [{"note": "C4", "waveform": "pulse", "pw": bad_val}])
            with self.assertRaises(ValueError):
                sid.add_pattern("bad_tup4", [(0, "C4", "pulse", bad_val)])
            with self.assertRaises(ValueError):
                sid.add_pattern("bad_tup5", [(0, "C4", "pulse", bad_val, 0)])

        v = sid.set_voice(0, waveform="pulse", freq=220.0, volume=1.5)
        self.assertEqual(v["volume"], 1.0)
        p = sid.add_pattern("ok", [{"note": "C4", "waveform": "pulse", "pw": 0.25}])
        self.assertEqual(p["steps"][0]["pw"], 0.25)

    @unittest.skipUnless(_HAS_E2E_R5, "zoe_frontier_os.tests_e2e is excluded from public distribution")
    def test_r5_invariants_pycache_forensic_validator_strict(self) -> None:
        repo = self.tmp / "mono_repo"
        outside = self.tmp / "outside_pycache"
        pkg = repo / "components" / "sample" / "tests"
        pkg.mkdir(parents=True)
        outside.mkdir(parents=True)

        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
        (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
        mod_py = pkg / "test_sample.py"
        mod_py.write_text("VALUE = 42\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", ".gitignore", "components/sample/tests/test_sample.py"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.email=test@example.com", "-c", "user.name=Test", "commit", "-q", "-m", "init"],
            check=True,
        )
        old_mtime = RUN_START_EPOCH - 100.0
        os.utime(mod_py, (old_mtime, old_mtime))

        pycache_dir = pkg / "__pycache__"
        pycache_dir.mkdir()
        pyc_file = pycache_dir / "test_sample.cpython-314-pytest-9.1.1.pyc"
        py_compile.compile(str(mod_py), cfile=str(pyc_file), doraise=True)

        # 1. Genuine gitignored .pyc with unmodified sibling .py passes all validators
        self.assertTrue(_is_permitted_external_pycache_file(repo, pyc_file))
        self.assertTrue(_is_permitted_external_pycache_dir(repo, pycache_dir))
        self.assertTrue(_is_permitted_external_monorepo_dir(repo, pycache_dir))
        self.assertTrue(_is_permitted_external_monorepo_dir(repo, pkg))

        # 2. Modified sibling .py (st_mtime >= RUN_START_EPOCH) is rejected
        new_mtime = RUN_START_EPOCH + 100.0
        os.utime(mod_py, (new_mtime, new_mtime))
        self.assertFalse(_is_permitted_external_pycache_file(repo, pyc_file))
        self.assertFalse(_is_permitted_external_pycache_dir(repo, pycache_dir))
        self.assertFalse(_is_permitted_external_monorepo_dir(repo, pkg))
        os.utime(mod_py, (old_mtime, old_mtime))

        # 3. Forbidden token inside .pyc is rejected (both raw and unmarshaled)
        for tok in ("zoe_frontier_os", "tests_e2e", "/local/zoe"):
            evil_src = self.tmp / "evil_src.py"
            evil_src.write_text(f"TOKEN = {tok!r}\n", encoding="utf-8")
            py_compile.compile(str(evil_src), cfile=str(pyc_file), doraise=True)
            self.assertFalse(_is_permitted_external_pycache_file(repo, pyc_file))
            self.assertFalse(_is_permitted_external_monorepo_dir(repo, pycache_dir))
        # Restore genuine .pyc and verify corrupt magic is also rejected
        pyc_file.write_bytes(b"BAD!" + b"\x00" * 32)
        self.assertFalse(_is_permitted_external_pycache_file(repo, pyc_file))
        py_compile.compile(str(mod_py), cfile=str(pyc_file), doraise=True)
        self.assertTrue(_is_permitted_external_pycache_file(repo, pyc_file))

        # 4. Unignored __pycache__ is rejected
        (repo / ".gitignore").write_text(".pytest_cache/\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", ".gitignore"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.email=test@example.com", "-c", "user.name=Test", "commit", "-q", "-m", "unignore"],
            check=True,
        )
        self.assertFalse(_is_permitted_external_pycache_file(repo, pyc_file))
        self.assertFalse(_is_permitted_external_pycache_dir(repo, pycache_dir))

        # Restore .gitignore
        (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", ".gitignore"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.email=test@example.com", "-c", "user.name=Test", "commit", "-q", "-m", "reignore"],
            check=True,
        )
        self.assertTrue(_is_permitted_external_pycache_file(repo, pyc_file))

        # 5. Symlinked __pycache__ is rejected
        shutil.copy2(pyc_file, outside / pyc_file.name)
        shutil.rmtree(pycache_dir)
        pycache_dir.symlink_to(outside)
        self.assertFalse(_is_permitted_external_pycache_file(repo, pyc_file))
        self.assertFalse(_is_permitted_external_pycache_dir(repo, pycache_dir))
        self.assertFalse(_is_permitted_external_monorepo_dir(repo, pkg))

    def test_bfs_query_in_and_contains_type_mismatch_safe(self) -> None:
        sh = DesktopShell()
        sh.index_bfs_doc("DocStr", {"title": "GEM Manual", "tags": "alpha,beta", "meta": {"k": 1}})
        sh.index_bfs_doc("DocList", {"title": [42], "tags": ["alpha", "gamma"], "meta": [[1], 2]})
        sh.index_bfs_doc("DocNone", {"title": None, "tags": None, "meta": None})

        hits_contains_42 = sh.bfs_query("title contains 42")
        self.assertEqual([h["name"] for h in hits_contains_42], ["DocList"])

        hits_in_42 = sh.bfs_query("42 in title")
        self.assertEqual([h["name"] for h in hits_in_42], ["DocList"])

        hits_not_in_42 = sh.bfs_query("42 not in title")
        self.assertEqual([h["name"] for h in hits_not_in_42], ["DocNone"])

        hits_list_in_meta = sh.bfs_query("[1] in meta")
        self.assertEqual([h["name"] for h in hits_list_in_meta], ["DocList"])

        hits_list_not_in_meta = sh.bfs_query("[1] not in meta")
        self.assertEqual([h["name"] for h in hits_list_not_in_meta], ["DocNone"])

        hits_alpha = sh.bfs_query("tags contains 'alpha'")
        self.assertEqual(sorted(h["name"] for h in hits_alpha), ["DocList", "DocStr"])

    def test_roundtable_deduplicates_seat_names_preserving_detach_invariant(self) -> None:
        reg = SeatRegistry()
        rt = reg.create_roundtable("dup_rt", ["zoe", "zoe", "gemma", "zoe"], theme="Dedup")
        self.assertEqual(rt["active_seats"], ["zoe", "gemma"])
        self.assertEqual([s["name"] for s in rt["seats"]], ["zoe", "gemma"])

        # Re-attaching an already-present seat keeps both lists deduplicated and synchronized
        att = reg.attach_petal("dup_rt", "zoe", summary="already present")
        self.assertEqual(att["active_seats"], ["zoe", "gemma"])
        self.assertEqual([s["name"] for s in att["seats"]], ["zoe", "gemma"])

        det = reg.detach_petal("dup_rt", "zoe", decision="clean detach")
        self.assertEqual(det["active_seats"], ["gemma"])
        self.assertEqual([s["name"] for s in det["seats"]], ["gemma"])
        self.assertEqual(len(det["active_seats"]), len(det["seats"]))

    def test_sid_rejects_bool_pw_adsr_step_and_voice(self) -> None:
        sid = SIDEngine()
        for bad_float in (True, False, float("nan"), float("inf"), float("-inf"), "0.5"):
            with self.assertRaises(ValueError):
                sid.set_voice(0, waveform="pulse", freq=220.0, pw=bad_float)  # type: ignore[arg-type]
            for idx in range(4):
                adsr = [0.01, 0.05, 0.7, 0.1]
                adsr[idx] = bad_float  # type: ignore[call-overload]
                with self.assertRaises(ValueError):
                    sid.set_voice(0, waveform="pulse", freq=220.0, adsr=tuple(adsr))  # type: ignore[arg-type]

        for bad_int in (True, False, 1.5, "0"):
            with self.assertRaises(ValueError):
                sid.add_pattern("bad_dict_step", [{"step": bad_int, "note": "C4", "waveform": "pulse"}])
            with self.assertRaises(ValueError):
                sid.add_pattern("bad_dict_voice", [{"step": 0, "voice": bad_int, "note": "C4", "waveform": "pulse"}])
            with self.assertRaises(ValueError):
                sid.add_pattern("bad_tup_step", [(bad_int, "C4", "pulse")])
            with self.assertRaises(ValueError):
                sid.add_pattern("bad_tup5_voice", [(0, "C4", "pulse", 0.5, bad_int)])

        # Valid calls still succeed cleanly
        v = sid.set_voice(0, waveform="pulse", freq=220.0, pw=0.4, adsr=(0.01, 0.05, 0.7, 0.1))
        self.assertEqual(v["pw"], 0.4)
        p = sid.add_pattern("good", [(0, "C4", "pulse", 0.3, 1), {"step": 1, "voice": 2, "note": "E4", "waveform": "triangle"}])
        self.assertEqual(len(p["steps"]), 2)


if __name__ == "__main__":
    unittest.main()
