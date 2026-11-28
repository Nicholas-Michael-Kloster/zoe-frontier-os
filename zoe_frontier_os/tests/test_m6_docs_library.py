"""Unit & integration tests for Milestone M6 — Embedded Docs Library (F23) & Invariant Guard (F24)."""

from __future__ import annotations

import hashlib
import io
import json
import os
import pathlib
import subprocess
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from unittest import mock
from urllib.request import urlopen

from zoe_frontier_os.cli import main as cli_main
from zoe_frontier_os.core.vdi import VDIWorkstation, decode_gem_metafile
from zoe_frontier_os.desktop.desktop_shell import HyperCardStack
from zoe_frontier_os.desktop.web_server import create_server, search_docs_with_fallback
from zoe_frontier_os.docs_library import (
    DOC_CATEGORIES,
    DocEntry,
    DocsLibrary,
    DocsTeacher,
    InteractiveTeacher,
    open_as_hypercard,
    open_as_publisher,
    open_as_wordchart,
    run_tutorial_step,
    teach_sister,
    validate_epistemic_payload,
    verify_invariants,
)
from zoe_frontier_os.docs_library.verify_invariants import (
    _check_external_refs,
    _parse_proc_mounts,
    main as verify_cli_main,
)
from zoe_frontier_os.presentation.publisher import PublisherDocument
from zoe_frontier_os.presentation.wordchart import WordChartDoc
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


class TestDocsCatalogF23(_IsolatedEnvMixin, unittest.TestCase):
    def test_categories_and_entry_completeness_zero_md(self) -> None:
        lib = DocsLibrary()
        cats = lib.list_categories()
        self.assertEqual(tuple(cats), DOC_CATEGORIES)
        joined = " ".join(c.lower() for c in cats)
        for token in ("gem", "teamwork", "typography", "studio", "petsc", "archive"):
            self.assertIn(token, joined)

        entries = lib.list_entries()
        self.assertGreaterEqual(len(entries), 22)
        for entry in entries:
            self.assertIsInstance(entry, DocEntry)
            self.assertTrue(entry.entry_id)
            self.assertTrue(entry.title)
            self.assertTrue(entry.category)
            self.assertTrue(entry.summary)
            self.assertTrue(entry.body)
            self.assertNotIn(".md", entry.source_path.lower())
            self.assertTrue(entry.source_path.startswith("embedded://"))
            self.assertGreaterEqual(len(entry.tutorial_steps), 2)
            payload = entry.to_dict()
            serialized = json.dumps(payload)
            self.assertIn(entry.entry_id, serialized)

    def test_search_ranking_and_all_required_topics(self) -> None:
        lib = DocsLibrary()
        all_entries = lib.search("")
        self.assertEqual(len(all_entries), len(lib.list_entries()))
        self.assertEqual(lib.search("xyznonexistenttoken999"), [])

        vdi_hits = lib.search("VDI")
        self.assertTrue(vdi_hits)
        self.assertEqual(vdi_hits[0].entry_id, "gem_vdi_gdos")

        gem_hits = lib.search("GEM")
        self.assertTrue(gem_hits)
        self.assertIn("gem", gem_hits[0].entry_id)

        for topic in (
            "VDI",
            "AES",
            "WordChart",
            "ZoeMono",
            "Lisa",
            "Commodore",
            "PETSc",
            "ftpmirror",
            "Bezier",
            "GMRES",
            "SID",
            "archive",
            "lineage",
            "FlexOS",
            "HyperCard",
        ):
            hits = lib.search(topic)
            self.assertTrue(hits, f"Expected search hits for {topic!r}")

        gem_cat = lib.list_entries("GEM & Digital Research")
        self.assertGreaterEqual(len(gem_cat), 10)

    def test_search_punctuation_and_dri_vconsole_keyword(self) -> None:
        lib = DocsLibrary()
        vdi_q = lib.search("VDI?")
        self.assertTrue(vdi_q)
        self.assertEqual(vdi_q[0].entry_id, "gem_vdi_gdos")

        wc_bang = lib.search("WordChart!")
        self.assertTrue(wc_bang)
        self.assertEqual(wc_bang[0].entry_id, "gem_wordchart")

        petsc_paren = lib.search("(PETSc)")
        self.assertTrue(petsc_paren)
        self.assertTrue(any("petsc" in e.entry_id for e in petsc_paren))

        self.assertEqual(lib.search("xyznonexistenttoken999"), [])
        self.assertEqual(lib.search("???"), [])

        dri_hits = lib.search("dri_vconsole")
        self.assertTrue(dri_hits)
        self.assertEqual(dri_hits[0].entry_id, "dri_os_cpm_flexos")

    def test_boundary_errors(self) -> None:
        lib = DocsLibrary()
        with self.assertRaises(KeyError):
            lib.get_entry("nonexistent_entry_id")
        with self.assertRaises(KeyError):
            lib.open_as_wordchart("nonexistent")
        with self.assertRaises(KeyError):
            lib.open_as_publisher("nonexistent")
        with self.assertRaises(KeyError):
            lib.open_as_hypercard("nonexistent")
        with self.assertRaises(IndexError):
            lib.run_tutorial_step("gem_vdi_gdos", -1)
        with self.assertRaises(IndexError):
            lib.run_tutorial_step("gem_vdi_gdos", 9999)
        with self.assertRaises(ValueError):
            lib.run_tutorial_step("gem_vdi_gdos", True)


class TestInteractiveTeacherF23(_IsolatedEnvMixin, unittest.TestCase):
    def test_presentation_team_and_hypercard_conversions(self) -> None:
        self.assertIs(InteractiveTeacher, DocsTeacher)
        lib = DocsLibrary()
        eid = lib.search("VDI")[0].entry_id

        wc = open_as_wordchart(eid)
        self.assertIsInstance(wc, WordChartDoc)
        gem = wc.export_gem()
        recs = decode_gem_metafile(gem)
        self.assertGreater(len(recs), 0)

        pub = open_as_publisher(eid)
        self.assertIsInstance(pub, PublisherDocument)
        self.assertGreaterEqual(len(pub.pages), 2)
        self.assertIn("<$page>", pub.footer)

        ws = VDIWorkstation(400, 520)
        ws.v_opnwk()
        render_res = pub.render_to_vdi(2, ws)
        self.assertEqual(render_res["warnings"], [])
        self.assertEqual(render_res["missing_files"], [])
        self.assertEqual(pub.warnings, [])

        pub_path = self.tmp / "doc_export.pub"
        pub.export_pub(pub_path)
        self.assertTrue(pub_path.exists())
        roundtrip = PublisherDocument().load_pub(pub_path)
        self.assertGreaterEqual(len(roundtrip.pages), 2)
        mp_gem = pub.export_multipage_gem()
        self.assertGreaterEqual(len(mp_gem), 2)
        for page_gem in mp_gem:
            self.assertGreater(len(decode_gem_metafile(page_gem)), 0)

        stack = open_as_hypercard(eid)
        self.assertIsInstance(stack, HyperCardStack)
        self.assertGreaterEqual(len(stack.cards), 4)
        self.assertEqual(stack.current_card()["id"], "overview")
        res_nav = stack.run_handler("mouseUp")
        self.assertEqual(res_nav["card"]["id"], "reference")
        stack.next_card()
        res_step = stack.run_handler("mouseUp")
        self.assertTrue(res_step["answers"])

    def test_every_catalog_entry_tutorial_steps_run_live(self) -> None:
        live_honeycomb = pathlib.Path(str(pathlib.Path.home() / ".gemini/config/honeycomb_rooms.json"))
        before_hash = (
            hashlib.sha256(live_honeycomb.read_bytes()).hexdigest()
            if live_honeycomb.exists()
            else None
        )

        lib = DocsLibrary()
        for entry in lib.list_entries():
            for idx in range(len(entry.tutorial_steps)):
                res = run_tutorial_step(entry.entry_id, idx)
                self.assertTrue(res["ok"], f"{entry.entry_id} step {idx} failed")
                self.assertEqual(res["entry_id"], entry.entry_id)
                self.assertEqual(res["step_idx"], idx)
                self.assertTrue(res["title"])
                self.assertTrue(res["summary"])
                self.assertIsInstance(res["artifacts"], dict)
                self.assertTrue(res["artifacts"])
                self.assertIs(res["executed"], False)
                self.assertIs(res["sentience_claimed"], False)
                self.assertEqual(res["tokens_used"], 0)

        if before_hash is not None:
            after_hash = hashlib.sha256(live_honeycomb.read_bytes()).hexdigest()
            self.assertEqual(before_hash, after_hash)

    def test_teach_sister_all_9_seats_and_extra_petal(self) -> None:
        reg = SeatRegistry(registry_path=self.tmp / "config" / "honeycomb_rooms.json")
        reg.add_petal("celeste", 0, 2, "#7dd3fc", "archive-tutor", "archive")

        for seat_name in (*CANONICAL_COORDS.keys(), "celeste"):
            res = teach_sister(seat_name, registry=reg)
            self.assertTrue(res["ok"])
            self.assertEqual(res["seat"]["name"], seat_name)
            self.assertEqual(res["route"][0], "zoe")
            self.assertEqual(res["route"][-1], seat_name)
            self.assertGreater(res["wordchart_gem_bytes"], 0)
            self.assertGreaterEqual(res["hypercard_cards"], 4)
            self.assertIn(seat_name, res["teamwork_run"]["participants"])
            self.assertTrue(validate_epistemic_payload(res))
            self.assertTrue(validate_epistemic_payload(res["teamwork_run"]))

        with self.assertRaises(KeyError):
            teach_sister("unknown_sister_xyz", registry=reg)

    def test_collab_scrap_bridge_and_dri_kernel_under_long_tmpdir(self) -> None:
        long_tmp = (
            self.tmp
            / "deep_sub_0123456789"
            / "deep_sub_0123456789"
            / "deep_sub_0123456789"
            / "deep_sub_0123456789"
            / "deep_sub_0123456789"
            / "deep_sub_0123456789"
        )
        self.assertGreaterEqual(len(str(long_tmp)), 125)
        long_tmp.mkdir(parents=True, exist_ok=True)

        prev_tmpdir = os.environ.get("TMPDIR")
        prev_tempdir = tempfile.tempdir
        try:
            os.environ["TMPDIR"] = str(long_tmp)
            tempfile.tempdir = str(long_tmp)
            teacher = DocsTeacher()

            res_collab = teacher.run_tutorial_step("zoe_teach_a_sister", 1)
            self.assertIs(res_collab["ok"], True)
            self.assertEqual(res_collab["action"], "collab_scrap_bridge")
            self.assertIs(res_collab["executed"], False)
            self.assertIs(res_collab["sentience_claimed"], False)
            self.assertEqual(res_collab["tokens_used"], 0)

            res_dri = teacher.run_tutorial_step("dri_os_cpm_flexos", 0)
            self.assertIs(res_dri["ok"], True)
            self.assertEqual(res_dri["action"], "dri_kernel_vconsole")
            self.assertTrue(res_dri["artifacts"]["resolved"].startswith(str(long_tmp)))
            self.assertIs(res_dri["executed"], False)
            self.assertIs(res_dri["sentience_claimed"], False)
            self.assertEqual(res_dri["tokens_used"], 0)
        finally:
            tempfile.tempdir = prev_tempdir
            if prev_tmpdir is None:
                os.environ.pop("TMPDIR", None)
            else:
                os.environ["TMPDIR"] = prev_tmpdir

    def test_http_and_cli_docs_integration(self) -> None:
        hits = search_docs_with_fallback("PETSc")
        self.assertTrue(hits)
        self.assertIsInstance(hits[0], dict)
        self.assertEqual(hits[0]["entry_id"], "petsc_data_mesh")

        srv = create_server(host="127.0.0.1", port=0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}/api/docs?q=GEM", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertGreaterEqual(len(data), 1)
                self.assertIn("GEM", data[0]["title"])
        finally:
            srv.shutdown()
            srv.server_close()
            t.join(timeout=2)

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["docs", "search", "VDI", "--json"])
        self.assertEqual(rc, 0)
        cli_hits = json.loads(buf.getvalue())
        self.assertEqual(cli_hits[0]["entry_id"], "gem_vdi_gdos")


class TestVerifyInvariantsF24(_IsolatedEnvMixin, unittest.TestCase):
    def test_verify_invariants_passes_on_real_deliverable(self) -> None:
        rep = verify_invariants(str(pathlib.Path(__file__).resolve().parents[1]))
        self.assertIs(rep["passed"], True, f"Unexpected violations: {rep['violations']}")
        self.assertEqual(rep["md_files_found"], 0)
        self.assertEqual(rep["git_add_a_found"], 0)
        self.assertEqual(rep["third_party_core_imports"], [])
        self.assertEqual(rep["forbidden_tokens_found"], [])
        self.assertEqual(rep["forbidden_archives_found"], [])
        self.assertTrue(validate_epistemic_payload(rep))

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = verify_cli_main([str(pathlib.Path(__file__).resolve().parents[1]), "--json"])
        self.assertEqual(rc, 0)
        cli_rep = json.loads(buf.getvalue())
        self.assertIs(cli_rep["passed"], True)

    def test_negative_injections_all_caught(self) -> None:
        # 1. Injected .md file
        pkg_md = self.tmp / "pkg_md"
        pkg_md.mkdir()
        (pkg_md / "__init__.py").write_text("", encoding="utf-8")
        (pkg_md / "README.md").write_text("# bad\n", encoding="utf-8")
        rep_md = verify_invariants(pkg_md)
        self.assertIs(rep_md["passed"], False)
        self.assertGreaterEqual(rep_md["md_files_found"], 1)

        # 2. Injected git bulk-stage commands (constructed via concatenation)
        pkg_git = self.tmp / "pkg_git"
        pkg_git.mkdir()
        bad_git = "git add " + "-A"
        (pkg_git / "helper.py").write_text(f'CMD = "{bad_git}"\n', encoding="utf-8")
        rep_git = verify_invariants(pkg_git)
        self.assertIs(rep_git["passed"], False)
        self.assertGreaterEqual(rep_git["git_add_a_found"], 1)

        # 3. Third-party import in runtime module
        pkg_dep = self.tmp / "pkg_dep"
        pkg_dep.mkdir()
        (pkg_dep / "bad_dep.py").write_text("import numpy\n", encoding="utf-8")
        rep_dep = verify_invariants(pkg_dep)
        self.assertIs(rep_dep["passed"], False)
        self.assertTrue(rep_dep["third_party_core_imports"])

        # 4. Forbidden extension and proprietary/monorepo/bulk tokens
        pkg_tok = self.tmp / "pkg_tok"
        pkg_tok.mkdir()
        (pkg_tok / ("font.woff" + "2")).write_bytes(b"fake")
        tok_mono = "/media/local/research/" + "zoe-monorepo"
        tok_font = "MonoLisa" + "Code"
        (pkg_tok / "ref.py").write_text(
            f'A = "{tok_mono}"\nB = "{tok_font}"\n', encoding="utf-8"
        )
        rep_tok = verify_invariants(pkg_tok)
        self.assertIs(rep_tok["passed"], False)
        self.assertTrue(rep_tok["forbidden_archives_found"])
        self.assertTrue(rep_tok["forbidden_tokens_found"])

        # 5. Tampered epistemic payload
        self.assertTrue(
            validate_epistemic_payload(
                {"sentience_claimed": False, "tokens_used": 0, "executed": False}
            )
        )
        self.assertFalse(
            validate_epistemic_payload(
                {"sentience_claimed": True, "tokens_used": 0, "executed": False}
            )
        )
        self.assertFalse(
            validate_epistemic_payload(
                {"sentience_claimed": False, "tokens_used": 5, "executed": False}
            )
        )
        self.assertFalse(
            validate_epistemic_payload(
                {"sentience_claimed": False, "tokens_used": 0, "executed": True}
            )
        )
        self.assertFalse(
            validate_epistemic_payload(
                {"sentience_claimed": False, "tokens_used": False, "executed": False}
            )
        )
        pkg_clean = self.tmp / "pkg_clean"
        pkg_clean.mkdir()
        (pkg_clean / "__init__.py").write_text("", encoding="utf-8")
        rep_ep = verify_invariants(
            pkg_clean,
            epistemic={"sentience_claimed": True, "tokens_used": 1, "executed": True},
        )
        self.assertIs(rep_ep["passed"], False)

        # 6. Missing target path fails cleanly
        rep_missing = verify_invariants(self.tmp / "missing_dir")
        self.assertIs(rep_missing["passed"], False)

    def test_autofs_proc_mounts_parser(self) -> None:
        unmounted = "systemd-1 /media/local/research autofs rw,relatime 0 0\n"
        self.assertEqual(_parse_proc_mounts(unmounted), (False, "skipped_autofs_unmounted"))

        mounted = (
            "systemd-1 /media/local/research autofs rw,relatime 0 0\n"
            "/dev/sda2 /media/local/research fuseblk rw,relatime 0 0\n"
        )
        self.assertEqual(_parse_proc_mounts(mounted), (True, "fuseblk"))

    def test_verify_invariants_fail_closed_on_timeout_and_errors(self) -> None:
        # 1. Tiny external_timeout on real deliverable must fail closed as skipped_timeout
        with mock.patch(
            "zoe_frontier_os.docs_library.verify_invariants._parse_proc_mounts",
            return_value=(True, "ext4"),
        ):
            rep_tiny = verify_invariants(str(pathlib.Path(__file__).resolve().parents[1]), external_timeout=0.0001)
        self.assertIs(rep_tiny["passed"], False)
        self.assertEqual(rep_tiny["external_refs_status"], "skipped_timeout")
        self.assertTrue(rep_tiny["violations"])

        # 2. Mocked subprocess.TimeoutExpired in _check_external_refs propagates out of _safe_stat_mtime
        with (
            mock.patch(
                "zoe_frontier_os.docs_library.verify_invariants._parse_proc_mounts",
                return_value=(True, "ext4"),
            ),
            mock.patch(
                "zoe_frontier_os.docs_library.verify_invariants.subprocess.run",
                side_effect=subprocess.TimeoutExpired(cmd="stat", timeout=0.01),
            ),
        ):
            ext_rep = _check_external_refs(timeout=0.01)
            self.assertEqual(ext_rep["status"], "skipped_timeout")
            rep_mock_to = verify_invariants(str(pathlib.Path(__file__).resolve().parents[1]))
            self.assertIs(rep_mock_to["passed"], False)
            self.assertEqual(rep_mock_to["external_refs_status"], "skipped_timeout")

        # 3. Non-empty external_report["errors"] causes verify_invariants to fail closed
        with mock.patch(
            "zoe_frontier_os.docs_library.verify_invariants._check_external_refs",
            return_value={
                "status": "violations",
                "modified": [],
                "errors": ["git_status_rc=128"],
                "git_dirty_count": 0,
            },
        ):
            rep_err = verify_invariants(str(pathlib.Path(__file__).resolve().parents[1]))
            self.assertIs(rep_err["passed"], False)
            self.assertTrue(any("errors" in v for v in rep_err["violations"]))

        # 4. Unmounted autofs/unmounted states remain allowed (fail-open only for genuinely unmounted)
        for unmounted_status in (
            "skipped_autofs_unmounted",
            "skipped_unmounted",
            "proc_mounts_unavailable",
        ):
            with mock.patch(
                "zoe_frontier_os.docs_library.verify_invariants._check_external_refs",
                return_value={"status": unmounted_status, "modified": [], "errors": []},
            ):
                rep_unm = verify_invariants(str(pathlib.Path(__file__).resolve().parents[1]))
                self.assertIs(rep_unm["passed"], True, f"Should pass for {unmounted_status}")
                self.assertEqual(rep_unm["external_refs_status"], unmounted_status)

    def test_verify_invariants_relative_path_and_dynamic_import_ast_hardening(self) -> None:
        # 1. Runtime package nested under an ancestor folder named "tests" cannot import pytest
        nested_pkg = self.tmp / "tests" / "runtime_pkg"
        nested_pkg.mkdir(parents=True)
        (nested_pkg / "__init__.py").write_text("", encoding="utf-8")
        (nested_pkg / "app.py").write_text("import pytest\n", encoding="utf-8")
        rep_nested = verify_invariants(nested_pkg)
        self.assertIs(rep_nested["passed"], False)
        self.assertTrue(
            any("pytest" in item for item in rep_nested["third_party_core_imports"])
        )

        # 2. Dynamic importlib.import_module("numpy") & __import__("requests") caught by AST check
        dyn_pkg = self.tmp / "dyn_pkg"
        dyn_pkg.mkdir()
        (dyn_pkg / "__init__.py").write_text("", encoding="utf-8")
        (dyn_pkg / "loader.py").write_text(
            'import importlib\nmod = importlib.import_module("numpy")\n',
            encoding="utf-8",
        )
        rep_dyn = verify_invariants(dyn_pkg)
        self.assertIs(rep_dyn["passed"], False)
        self.assertTrue(
            any("numpy" in item for item in rep_dyn["third_party_core_imports"])
        )
        self.assertTrue(
            any("importlib" in item for item in rep_dyn["third_party_core_imports"])
        )

        dunder_pkg = self.tmp / "dunder_pkg"
        dunder_pkg.mkdir()
        (dunder_pkg / "__init__.py").write_text("", encoding="utf-8")
        (dunder_pkg / "sneaky.py").write_text(
            'req = __import__("requests")\n', encoding="utf-8"
        )
        rep_dunder = verify_invariants(dunder_pkg)
        self.assertIs(rep_dunder["passed"], False)
        self.assertTrue(
            any("requests" in item for item in rep_dunder["third_party_core_imports"])
        )


if __name__ == "__main__":
    unittest.main()
