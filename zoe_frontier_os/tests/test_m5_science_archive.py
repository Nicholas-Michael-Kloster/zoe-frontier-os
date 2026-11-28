"""Unit & integration tests for Milestone M5 — PETSc Scientific Suite (F21) & Open-Archive Lineage (F22)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import pathlib
import tempfile
import unittest

from zoe_frontier_os.archive import (
    CANONICAL_PUB_BRANCHES,
    ArchiveCatalog,
    ArchiveEntry,
    LineageNode,
    OpenArchiveStudio,
    generate_index,
    generate_ls_lr,
    generate_sha256sums,
    parse_index,
    parse_ls_lr,
    query_lineage,
    render_header_html,
    verify_sha256sums,
)
from zoe_frontier_os.core.dri_os import AccessManagerISAM, DRIEnvironment, iff_decode
from zoe_frontier_os.core.vdi import VDIWorkstation, decode_gem_metafile
from zoe_frontier_os.presentation.draw_plus import DrawPlusCanvas
from zoe_frontier_os.presentation.graph import GraphDocument
from zoe_frontier_os.presentation.publisher import PublisherDocument
from zoe_frontier_os.science import (
    ADD_VALUES,
    DMDA,
    INSERT_VALUES,
    IS,
    KSP,
    KSP_CONVERGED_ATOL,
    KSP_DIVERGED_BREAKDOWN,
    KSP_DIVERGED_DTOL,
    KSP_DIVERGED_ITS,
    PC,
    SNES,
    TAO_CONVERGED_GATOL,
    TAO_DIVERGED_LS_FAILURE,
    TS,
    TS_CONVERGED_TIME,
    TS_DIVERGED_MAX_STEPS,
    DMPlex,
    Mat,
    PETScSuite,
    PetscOptions,
    SolveResult,
    Tao,
    Vec,
    solve_bratu_1d,
    solve_heat_1d,
    solve_poisson_1d,
    solve_poisson_2d,
    solve_rosenbrock,
)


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


class TestPetscCoreF21(_IsolatedEnvMixin, unittest.TestCase):
    def test_is_general_stride_block_permutation_gather_scatter(self) -> None:
        idx = IS.general([2, 0, 1])
        self.assertTrue(idx.is_permutation())
        inv = idx.invert_permutation()
        self.assertEqual(inv.to_list(), [1, 2, 0])
        # Verify inv[perm[i]] == i
        for i in range(3):
            self.assertEqual(inv[idx[i]], i)

        stride = IS.stride(4, first=1, step=2)
        self.assertEqual(stride.to_list(), [1, 3, 5, 7])
        self.assertEqual(stride[1:3].to_list(), [3, 5])
        self.assertFalse(stride.is_permutation())
        with self.assertRaises(ValueError):
            stride.invert_permutation()

        blk = IS.block(2, [0, 2])
        self.assertEqual(blk.to_list(), [0, 1, 4, 5])

        v = Vec([10.0, 20.0, 30.0, 40.0])
        g = IS([3, 1]).gather(v)
        self.assertEqual(g.to_list(), [40.0, 20.0])
        dst = Vec.zeros(4)
        IS([0, 2]).scatter(Vec([5.0, 6.0]), dst, mode=ADD_VALUES)
        self.assertEqual(dst.to_list(), [5.0, 0.0, 6.0, 0.0])

        self.assertEqual(IS([1, 2]).union(IS([2, 3])).to_list(), [1, 2, 3])
        self.assertEqual(IS([1, 2, 3]).difference(IS([2])).to_list(), [1, 3])

        with self.assertRaises(ValueError):
            IS([-1, 0])
        with self.assertRaises(ValueError):
            IS([True])  # type: ignore[list-item]
        with self.assertRaises(IndexError):
            IS([5], size=4)

    def test_vec_algebra_norms_slicing_and_ghosts(self) -> None:
        v = Vec([3.0, -4.0, 0.0], ghost_size=2)
        self.assertAlmostEqual(v.norm("l1"), 7.0)
        self.assertAlmostEqual(v.norm("l2"), 5.0)
        self.assertAlmostEqual(v.norm("linf"), 4.0)
        self.assertEqual(v[:2].to_list(), [3.0, -4.0])
        self.assertEqual(v[1], -4.0)

        w = Vec([1.0, 2.0, 3.0])
        self.assertAlmostEqual(v.dot(w), -5.0)
        self.assertEqual((v + w).to_list(), [4.0, -2.0, 3.0])
        self.assertEqual((v - w).to_list(), [2.0, -6.0, -3.0])
        self.assertEqual((2.0 * w).to_list(), [2.0, 4.0, 6.0])
        self.assertEqual(w.pointwise_mult(w).to_list(), [1.0, 4.0, 9.0])
        self.assertEqual(Vec([4.0, 9.0]).pointwise_divide([2.0, 3.0]).to_list(), [2.0, 3.0])

        y = Vec([1.0, 2.0, 3.0])
        y.axpy(2.0, Vec([1.0, 0.0, -1.0]))
        self.assertEqual(y.to_list(), [3.0, 2.0, 1.0])
        y.aypx(0.5, Vec([1.0, 1.0, 1.0]))
        self.assertEqual(y.to_list(), [2.5, 2.0, 1.5])

        v.ghost_update([9.0, 10.0], mode=INSERT_VALUES)
        self.assertEqual(v.ghosts, [9.0, 10.0])

        with self.assertRaises(ValueError):
            v.dot(Vec([1.0, 2.0]))
        with self.assertRaises(ZeroDivisionError):
            Vec([1.0]).pointwise_divide([0.0])

    def test_mat_csr_assembly_shell_transpose_and_mismatch(self) -> None:
        m = Mat.zeros(3, 3)
        m.set_value(0, 0, 2.0)
        m.set_value(1, 1, 3.0)
        m.set_value(2, 2, 4.0)
        with self.assertRaises(RuntimeError):
            m.matvec(Vec([1.0, 1.0, 1.0]))
        m.assembly_begin()
        m.assembly_end()
        self.assertEqual(m.matvec(Vec([1.0, 2.0, 3.0])).to_list(), [2.0, 6.0, 12.0])
        self.assertEqual(m.get_diagonal().to_list(), [2.0, 3.0, 4.0])
        m.diagonal_set(Vec([1.0, 1.0, 1.0]), mode=ADD_VALUES)
        self.assertEqual(m.get_diagonal().to_list(), [3.0, 4.0, 5.0])

        rect = Mat.from_dense([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
        self.assertEqual(rect.matvec([1.0, 0.0, -1.0]).to_list(), [-2.0, -2.0])
        self.assertEqual(rect.mult_transpose([1.0, 2.0]).to_list(), [9.0, 12.0, 15.0])
        self.assertEqual(rect.transpose().shape, (3, 2))

        shell = Mat.shell(3, 3, lambda x: 3.0 * x)
        self.assertEqual(shell.matvec(Vec([1.0, 2.0, 3.0])).to_list(), [3.0, 6.0, 9.0])
        self.assertEqual(shell.get_diagonal().to_list(), [3.0, 3.0, 3.0])

        with self.assertRaises(ValueError):
            rect.matvec(Vec([1.0, 2.0]))
        with self.assertRaises(ValueError):
            Mat.from_dense([[1.0, 2.0], [3.0]])

    def test_pc_all_types_and_zero_diag_jacobi_safety(self) -> None:
        A = Mat.tridiagonal(8, -1.0, 4.0, -1.0)
        b = A.matvec(Vec([float(i + 1) for i in range(8)]))
        for pt in ("none", "jacobi", "sor", "gs", "ilu", "mg"):
            res = KSP(ksp_type="gmres", pc=PC(pt), rtol=1e-9, maxits=100).solve(A, b)
            self.assertTrue(res.converged, f"GMRES + PC({pt}) failed to converge: {res.reason}")
            self.assertLess(res.residual_norm, 1e-7)

        # Zero diagonal matrix must NOT raise ZeroDivisionError under PC("jacobi")
        swap = Mat.from_dense([[0.0, 1.0], [1.0, 0.0]])
        res_swap = KSP(ksp_type="gmres", pc=PC("jacobi"), rtol=1e-10, maxits=10).solve(
            swap, Vec([2.0, 5.0])
        )
        self.assertTrue(res_swap.converged)
        self.assertAlmostEqual(res_swap.x[0], 5.0, places=6)
        self.assertAlmostEqual(res_swap.x[1], 2.0, places=6)

        with self.assertRaises(ValueError):
            PC("unknown_pc")
        with self.assertRaises(ValueError):
            PC("sor", omega=2.5)

    def test_ksp_solvers_tolerances_monitors_and_divergence_reasons(self) -> None:
        A = Mat.tridiagonal(10, -1.0, 2.0, -1.0)
        # Zero RHS immediate convergence
        zero_res = KSP(ksp_type="cg").solve(A, Vec.zeros(10))
        self.assertTrue(zero_res.converged)
        self.assertEqual(zero_res.iterations, 0)
        self.assertEqual(zero_res.reason, KSP_CONVERGED_ATOL)

        # Monitor callback capture
        monitored: list[int] = []
        x_true = Vec([float(i + 1) for i in range(10)])
        b = A.matvec(x_true)
        for kt in ("cg", "gmres", "bicgstab", "richardson"):
            monitored.clear()
            ksp = KSP(ksp_type=kt, pc=PC("ilu"), rtol=1e-9, maxits=300, monitor=lambda it, rn, _x: monitored.append(it))
            res = ksp.solve(A, b)
            self.assertTrue(res.converged, f"{kt} did not converge")
            self.assertGreater(len(monitored), 1)
            self.assertLess((res.x - x_true).norm(2), 1e-6)

        # DTOL divergence on strongly skew-indefinite operator
        indef = Mat.from_dense([[0.1, -50.0, 0.0], [50.0, 0.1, -50.0], [0.0, 50.0, -0.1]])
        div_res = KSP(ksp_type="cg", pc=PC("none"), dtol=2.0, maxits=50, rtol=1e-12).solve(
            indef, Vec([1.0, 2.0, 3.0])
        )
        self.assertFalse(div_res.converged)
        self.assertEqual(div_res.reason, KSP_DIVERGED_DTOL)

        # Maxits exhaustion
        its_res = KSP(ksp_type="cg", pc=PC("none"), maxits=2, rtol=1e-14).solve(
            Mat.tridiagonal(20, -1.0, 2.0, -1.0), Vec.ones(20)
        )
        self.assertFalse(its_res.converged)
        self.assertLessEqual(its_res.iterations, 2)
        self.assertEqual(its_res.reason, KSP_DIVERGED_ITS)

    def test_dmda_and_dmplex_meshes_and_laplacian_assembly(self) -> None:
        dm = DMDA(nx=6, ny=6, stencil_width=1, bc="dirichlet")
        A, b = dm.assemble_laplacian()
        res = KSP(ksp_type="cg", pc=PC("jacobi"), rtol=1e-10, maxits=200).solve(A, b)
        self.assertTrue(res.converged)

        # Ghosted local vec roundtrip
        lvec = dm.global_to_local(res.x)
        gback = dm.local_to_global(lvec)
        self.assertAlmostEqual((gback - res.x).norm(2), 0.0)

        # VDI field rendering
        ws = VDIWorkstation(320, 240)
        dm.render_field_to_vdi(ws, res.x, title="Poisson 6x6")
        self.assertGreater(len(ws.to_png_bytes()), 100)

        # DMPlex stratified Hasse DAG & P1 FEM Laplacian
        plex = DMPlex.unit_square_tri(3, 3)
        self.assertEqual(plex.num_vertices(), 16)
        self.assertEqual(plex.num_cells(), 18)
        self.assertGreater(plex.num_edges(), 18)
        first_cell = plex.stratum_points(2)[0]
        self.assertEqual(len(plex.get_cone(first_cell)), 3)
        closure = plex.get_transitive_closure(first_cell, use_cone=True)
        self.assertEqual(len([p for p in closure if plex._strata[p] == 0]), 3)
        Ap, bp = plex.assemble_laplacian()
        pres = KSP(ksp_type="cg", pc=PC("jacobi"), rtol=1e-9, maxits=200).solve(Ap, bp)
        self.assertTrue(pres.converged)

        # Cycle / invalid dimension rejections
        with self.assertRaises(ValueError):
            DMDA(nx=-2, ny=4)
        with self.assertRaises(ValueError):
            DMDA(nx=4, ny=4, stencil_width=0)
        with self.assertRaises(ValueError):
            DMPlex.unit_square_tri(0, 2)

    def test_snes_ts_tao_and_petsc_options(self) -> None:
        opts = PetscOptions("-ksp_type gmres -pc_type ilu -ksp_rtol 1e-9 -snes_max_it 25 -ts_type cn -ts_dt 0.05 -tao_type blmvm")
        ksp = KSP.from_options(opts)
        self.assertEqual(ksp.ksp_type, "gmres")
        self.assertEqual(ksp.pc.pc_type, "ilu")
        with self.assertRaises(ValueError):
            KSP.from_options(PetscOptions("-ksp_type nonexistent"))
        with self.assertRaises(ValueError):
            PetscOptions("-ksp_rtol not_a_float").get_real("ksp_rtol")

        # SNES convergent & divergent (no real root)
        snes = SNES.from_options(opts)
        sres = snes.solve(lambda x: Vec([x[0] ** 2 - 4.0, x[1] ** 3 - 8.0]), Vec([3.0, 3.0]))
        self.assertTrue(sres.converged)
        self.assertAlmostEqual(sres.x[0], 2.0, places=6)
        self.assertAlmostEqual(sres.x[1], 2.0, places=6)

        no_root = snes.solve(lambda x: Vec([x[0] ** 2 + 1.0]), Vec([0.0]))
        self.assertFalse(no_root.converged)
        self.assertIn("DIVERGED", no_root.reason)

        # TS methods including implicit cn/beuler and DAE ifunction
        for method in ("euler", "rk2", "rk4", "beuler", "cn"):
            ts = TS(method=method, dt=0.05)
            tres = ts.solve(lambda _t, u: Vec([-u[0]]), Vec([1.0]), t0=0.0, t_end=1.0)
            self.assertTrue(tres.converged)
            self.assertAlmostEqual(tres.times[-1], 1.0, places=12)
            self.assertLess(abs(tres.x[0] - math.exp(-1.0)), 0.03)

        dae_res = TS(method="beuler", dt=0.05).solve(
            None,
            Vec([1.0]),
            t0=0.0,
            t_end=0.5,
            ifunction=lambda _t, u, u_t: Vec([u_t[0] + u[0]]),
        )
        self.assertTrue(dae_res.converged)
        self.assertLess(abs(dae_res.x[0] - math.exp(-0.5)), 0.02)

        with self.assertRaises(ValueError):
            TS(dt=-0.01)
        with self.assertRaises(ValueError):
            TS(dt=0.1).solve(lambda _t, u: u, Vec([1.0]), t0=1.0, t_end=0.5)

        # Tao unconstrained & active box-constrained
        tao = Tao.from_options(opts)
        opt_free = tao.minimize(lambda x: (x[0] - 1.5) ** 2 + (x[1] + 2.0) ** 2, Vec([0.0, 0.0]))
        self.assertTrue(opt_free.converged)
        self.assertAlmostEqual(opt_free.x[0], 1.5, places=4)
        self.assertAlmostEqual(opt_free.x[1], -2.0, places=4)

        opt_box = tao.minimize(
            lambda x: (x[0] - 5.0) ** 2,
            Vec([0.5]),
            bounds=([0.0], [2.0]),
        )
        self.assertTrue(opt_box.converged)
        self.assertAlmostEqual(opt_box.x[0], 2.0, places=4)

        with self.assertRaises(ValueError):
            Tao().minimize(lambda x: x[0] ** 2, Vec([0.0]), bounds=([2.0], [1.0]))

    def test_benchmarks_and_m1_m3_integration(self) -> None:
        self.assertTrue(solve_poisson_1d(10).converged)
        self.assertTrue(solve_poisson_2d(6, 6).converged)
        self.assertTrue(solve_heat_1d(6).converged)
        self.assertTrue(solve_bratu_1d(8, lam=1.0).converged)
        r_res = solve_rosenbrock()
        self.assertTrue(r_res.converged)
        self.assertAlmostEqual(r_res.x[0], 1.0, places=2)
        self.assertAlmostEqual(r_res.x[1], 1.0, places=2)

        p_res = PETScSuite.run_poisson_benchmark(6, 6)
        g = GraphDocument.from_petsc_result(p_res, title="M5 Poisson Residual")
        ws = VDIWorkstation(320, 240)
        g.render_to_vdi(ws)
        gem_bytes = g.export_gem()
        self.assertGreater(len(decode_gem_metafile(gem_bytes)["records"]), 3)

        gem_path = self.tmp / "m5_residual.gem"
        gem_path.write_bytes(gem_bytes)
        pdoc = PublisherDocument()
        pdoc.add_frame(1, (10, 10, 310, 230), "gem", str(gem_path))
        pub_path = self.tmp / "m5_report.pub"
        pdoc.export_pub(str(pub_path))
        self.assertTrue(pub_path.exists())

        canvas = DrawPlusCanvas(200, 200)
        for i, v in enumerate(p_res.x[:4]):
            canvas.add_shape("rect", x1=10 + i * 20, y1=10, x2=25 + i * 20, y2=20 + int(abs(v) * 100))
        self.assertGreater(len(decode_gem_metafile(canvas.export_gem())["records"]), 2)

        iff_blob = PETScSuite.export_iff(p_res)
        form_type, chunks = iff_decode(iff_blob)
        self.assertEqual(form_type, "PTSC")
        self.assertEqual(chunks[0][0], "SOLV")
        isam = AccessManagerISAM()
        isam.insert("poisson_6x6", json.loads(chunks[0][1].decode("utf-8")))
        self.assertTrue(isam.search("poisson_6x6")["converged"])

    def test_wave1_remediation_gmres_tao_ts_dmplex_dmda_and_scale(self) -> None:
        # 1. GMRES singular & zero operator breakdown (never false convergence)
        r_zero = KSP("gmres", pc="jacobi", maxits=10).solve(Mat.zeros(3, 3), [1.0, 2.0, 3.0])
        self.assertFalse(r_zero.converged)
        self.assertEqual(r_zero.reason, KSP_DIVERGED_BREAKDOWN)
        self.assertAlmostEqual(r_zero.residual_norm, math.sqrt(14.0), places=10)

        r_sing = KSP("gmres", pc="none", maxits=10).solve(
            Mat.from_dense([[1.0, 0.0], [0.0, 0.0]]), [1.0, 1.0]
        )
        self.assertFalse(r_sing.converged)
        self.assertEqual(r_sing.reason, KSP_DIVERGED_BREAKDOWN)
        self.assertAlmostEqual(r_sing.residual_norm, 1.0, places=10)

        r_compat = KSP("gmres", pc="none", maxits=10).solve(
            Mat.from_dense([[1.0, 0.0], [0.0, 0.0]]), [1.0, 0.0]
        )
        self.assertTrue(r_compat.converged)
        self.assertAlmostEqual(r_compat.x[0], 1.0, places=10)

        # 2. Tao("blmvm") active-bound 2D Rosenbrock convergence to KKT optimum
        def rosen(x: Vec) -> float:
            return (1.0 - x[0]) ** 2 + 100.0 * (x[1] - x[0] ** 2) ** 2

        opt_act = Tao("blmvm", maxits=500, gtol=1e-6).minimize(
            rosen, [0.0, 0.0], bounds=([-2.0, -2.0], [0.5, 0.2])
        )
        self.assertTrue(opt_act.converged)
        self.assertEqual(opt_act.reason, TAO_CONVERGED_GATOL)
        self.assertLessEqual(opt_act.residual_norm, 1e-6)
        self.assertAlmostEqual(opt_act.x[0], 0.45388973478456424, places=5)
        self.assertAlmostEqual(opt_act.x[1], 0.2, places=10)

        # 3. Tao rejected-step stagnation must NOT falsely report TAO_CONVERGED_FATOL
        def flat_cliff(x: Vec) -> float:
            if x[0] == 0.0:
                return 0.0
            return 1.0 if x[0] < 0.0 else 1000.0

        opt_fail = Tao("gd", maxits=10, gtol=1e-6, ftol=1e-12).minimize(flat_cliff, [0.0])
        self.assertFalse(opt_fail.converged)
        self.assertEqual(opt_fail.reason, TAO_DIVERGED_LS_FAILURE)
        self.assertGreater(opt_fail.residual_norm, 1e-6)

        # 4. TS.solve max_steps exhaustion must return converged=False & TS_DIVERGED_MAX_STEPS
        ts_short = TS(method="rk4", dt=0.01, max_steps=5).solve(
            lambda _t, u: Vec([-u[0]]), Vec([1.0]), t0=0.0, t_end=1.0
        )
        self.assertFalse(ts_short.converged)
        self.assertEqual(ts_short.reason, TS_DIVERGED_MAX_STEPS)
        self.assertEqual(ts_short.iterations, 5)
        self.assertLess(ts_short.times[-1], 1.0)

        ts_ok = TS(method="rk4", dt=0.1, max_steps=20).solve(
            lambda _t, u: Vec([-u[0]]), Vec([1.0]), t0=0.0, t_end=1.0
        )
        self.assertTrue(ts_ok.converged)
        self.assertEqual(ts_ok.reason, TS_CONVERGED_TIME)

        # 5. DMPlex Dirichlet matrix symmetry & non-zero x0 CG convergence
        plex = DMPlex.unit_square_tri(3, 3)
        Ap, bp = plex.assemble_laplacian()
        dense_ap = Ap.to_dense()
        for i in range(len(bp)):
            for j in range(len(bp)):
                self.assertAlmostEqual(dense_ap[i][j], dense_ap[j][i], places=12)
        cg_nonzero = KSP("cg", PC("jacobi"), rtol=1e-9, maxits=200).solve(
            Ap, bp, x0=Vec.ones(len(bp))
        )
        self.assertTrue(cg_nonzero.converged)
        self.assertLess(cg_nonzero.residual_norm, 1e-7)

        # 6. DMPlex.add_point stratum-mutation invariant guard
        dp = DMPlex(dim=2)
        dp.add_point(0, 0)
        dp.add_point(1, 1)
        dp.add_cone_edge(1, 0)
        with self.assertRaises(ValueError):
            dp.add_point(0, 2)

        # 7. Small-scale (1e-20) SPD systems under CG/GMRES/BiCGSTAB + PCs
        A_tiny = Mat.from_dense([[2e-20, -1e-20], [-1e-20, 2e-20]])
        b_tiny = Vec([1e-20, 1e-20])
        for kt in ("cg", "gmres", "bicgstab"):
            for pt in ("none", "jacobi", "ilu", "mg"):
                rt = KSP(kt, PC(pt), rtol=1e-8, abstol=1e-30).solve(A_tiny, b_tiny)
                self.assertTrue(rt.converged, f"1e-20 SPD failed for {kt}+{pt}: {rt.reason}")
                self.assertAlmostEqual(rt.x[0], 1.0, places=5)
                self.assertAlmostEqual(rt.x[1], 1.0, places=5)

        # 8. DMDA nz != 1 / dof != 1 rejection
        with self.assertRaises(ValueError):
            DMDA(nx=3, ny=3, nz=2)
        with self.assertRaises(ValueError):
            DMDA(nx=3, ny=3, dof=2)


class TestOpenArchiveF22(_IsolatedEnvMixin, unittest.TestCase):
    def test_catalog_branches_metadata_and_header_xss_escaping(self) -> None:
        studio = OpenArchiveStudio()
        meta = studio.catalog_metadata()
        self.assertEqual(meta["network_calls"], 0)
        self.assertFalse(meta["bulk_mirror"])
        self.assertEqual(meta["tokens_used"], 0)
        self.assertFalse(meta["sentience_claimed"])

        root = studio.browse("/pub/")
        names = {e.name for e in root if e.kind == "dir"}
        for branch in CANONICAL_PUB_BRANCHES:
            self.assertIn(branch, names)
        self.assertEqual(len(studio.browse("/pub")), len(root))

        dri_entries = studio.browse("/pub/historical/dri/")
        self.assertTrue(any("gem-3.1" in e.name for e in dri_entries))

        html_out = studio.render_header_html(
            title="<script>alert(1)</script>",
            notice="Mirror <img onerror=alert(2)>",
            readme_text="<b>Safe</b>",
        )
        self.assertNotIn("<script>", html_out)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_out)

        with self.assertRaises(KeyError):
            studio.browse("/pub/does_not_exist")
        with self.assertRaises(KeyError):
            studio.get_doc("/pub/does_not_exist/README")

    def test_ls_lr_and_index_roundtrip_and_malformed_resilience(self) -> None:
        studio = OpenArchiveStudio()
        entries = [
            ArchiveEntry(name="README", path="/pub/FreeBSD/README", kind="file", size=128),
            ArchiveEntry(
                name="latest",
                path="/pub/FreeBSD/latest",
                kind="symlink",
                size=10,
                permissions="lrwxrwxrwx",
                target="14.1-RELEASE",
            ),
        ]
        ls_text = studio.generate_ls_lr({"/pub/FreeBSD": entries})
        parsed = studio.parse_ls_lr(ls_text + "\nBAD GARBAGE LINE\n")
        self.assertEqual(len(parsed["entries"]), 2)
        self.assertEqual(parsed["entries"][1]["target"], "14.1-RELEASE")
        self.assertEqual(len(parsed["malformed_lines"]), 1)
        self.assertEqual(studio.parse_ls_lr("")["entries"], [])

        idx_records = [
            {
                "pkgname": "zoe-petsc-1.0",
                "portpath": "/usr/ports/math/zoe-petsc",
                "prefix": "/usr/local",
                "comment": "PETSc suite",
                "descr": "Scientific suite",
                "maintainer": "zoe@local",
                "categories": "math",
                "extract_depends": "",
                "patch_depends": "",
                "fetch_depends": "",
                "build_depends": "",
                "run_depends": "",
                "www": "https://petsc.org/release/",
            }
        ]
        idx_text = studio.generate_index(idx_records)
        parsed_idx = studio.parse_index(idx_text + "broken|line\n")
        self.assertEqual(len(parsed_idx["records"]), 1)
        self.assertEqual(parsed_idx["records"][0]["pkgname"], "zoe-petsc-1.0")
        self.assertEqual(len(parsed_idx["malformed_lines"]), 1)

    def test_sha256sums_gnu_bsd_corrupt_missing_extra_malformed(self) -> None:
        studio = OpenArchiveStudio()
        f_good = b"clean release tarball"
        f_bad = b"expected bytes"
        manifest = (
            f"{hashlib.sha256(f_good).hexdigest()}  good.tar\n"
            f"SHA256 (bsd_good.tar) = {hashlib.sha256(f_good).hexdigest()}\n"
            f"{hashlib.sha256(f_bad).hexdigest()}  corrupt.tar\n"
            f"{hashlib.sha256(b'missing').hexdigest()}  missing.tar\n"
            "deadbeef  malformed.tar\n"
        )
        rep = studio.verify_sha256sums(
            manifest,
            {
                "good.tar": f_good,
                "bsd_good.tar": f_good,
                "corrupt.tar": b"TAMPERED",
                "extra.tar": b"unlisted",
            },
        )
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["verified"], ["good.tar", "bsd_good.tar"])
        self.assertEqual(rep["corrupt"], ["corrupt.tar"])
        self.assertEqual(rep["missing"], ["missing.tar"])
        self.assertEqual(rep["extra"], ["extra.tar"])
        self.assertEqual(len(rep["malformed"]), 1)
        self.assertEqual(rep["results"]["corrupt.tar"], "corrupt")
        self.assertEqual(rep["results"]["missing.tar"], "missing")

        gen = studio.generate_sha256sums({"a.bin": b"abc"})
        self.assertTrue(studio.verify_sha256sums(gen, {"a.bin": b"abc"})["ok"])
        self.assertEqual(studio.verify_sha256sums("", {})["verified"], [])

    def test_lineage_dag_queries_cycle_guard_vdi_graph_and_dri(self) -> None:
        studio = OpenArchiveStudio()
        dag = studio.query_lineage("gem_3_1")
        self.assertTrue(dag["is_acyclic"])
        self.assertIn("gsx", dag["ancestors"])
        self.assertIn("apple_lisa", dag["ancestors"])
        self.assertIn("zoe_frontier_os", dag["descendants"])

        path = studio.shortest_path("cpm", "zoe_frontier_os")
        self.assertGreaterEqual(len(path), 3)
        self.assertEqual(path[0], "cpm")
        self.assertEqual(path[-1], "zoe_frontier_os")
        self.assertGreater(len(studio.timeline()), 20)

        with self.assertRaises(KeyError):
            query_lineage("nonexistent_node_xyz")

        # Cycle rejection on ArchiveCatalog
        cat = ArchiveCatalog()
        with self.assertRaises(ValueError):
            cat.add_lineage_edge("gem_3_1", "gsx")
        cat.add_lineage_node(
            LineageNode("custom_leaf", "Custom Leaf", 2027, "Frontier", "Test", ["zoe_frontier_os"])
        )
        self.assertTrue(cat.is_acyclic())

        # VDI + GEM + Graph + DRI integration
        ws = VDIWorkstation(480, 240)
        studio.render_lineage_to_vdi(ws, focus_node="flexos")
        self.assertGreater(len(ws.to_png_bytes()), 100)
        self.assertGreater(len(decode_gem_metafile(studio.export_lineage_gem("flexos"))["records"]), 4)

        g = studio.render_archive_report_to_graph()
        gws = VDIWorkstation(320, 240)
        g.render_to_vdi(gws)
        self.assertGreater(len(gws.to_png_bytes()), 100)

        dri = DRIEnvironment()
        dri.define_prefix("pub:", str(self.tmp))
        ls_file = pathlib.Path(dri.resolve_path("pub:/ls-lR"))
        ls_file.write_text(studio.get_doc("/pub/ls-lR"), encoding="utf-8")
        loaded = studio.load_from_dri_path(dri, "pub:/ls-lR")
        self.assertIn("/pub/FreeBSD:", loaded)

    def test_wave1_remediation_archive_paths_and_sha256_edge_cases(self) -> None:
        studio = OpenArchiveStudio()
        # Consecutive slashes collapse cleanly
        self.assertEqual(
            [e.name for e in studio.browse("/pub//FreeBSD/")],
            [e.name for e in studio.browse("/pub/FreeBSD/")],
        )
        self.assertEqual([e.name for e in studio.browse("///")], ["pub"])

        # Malformed BSD line must not fall through to "extra", and duplicate lines deduplicate
        blob_a = b"alpha payload"
        blob_b = b"beta payload"
        digest_a = hashlib.sha256(blob_a).hexdigest()
        digest_b = hashlib.sha256(blob_b).hexdigest()
        bad_digest = "0" * 64
        manifest = (
            "SHA256 (mal_bsd.bin) = deadbeef\n"
            f"{digest_a}  dup.bin\n"
            f"{digest_a}  dup.bin\n"
            f"{digest_b}  conflict.bin\n"
            f"{bad_digest}  conflict.bin\n"
            f"{digest_a}  missing_dup.bin\n"
            f"{digest_a}  missing_dup.bin\n"
        )
        rep = studio.verify_sha256sums(
            manifest,
            {"mal_bsd.bin": b"x", "dup.bin": blob_a, "conflict.bin": blob_b},
        )
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["results"]["mal_bsd.bin"], "malformed")
        self.assertNotIn("mal_bsd.bin", rep["extra"])
        self.assertEqual(rep["verified"], ["dup.bin"])
        self.assertEqual(rep["corrupt"], ["conflict.bin"])
        self.assertEqual(rep["results"]["conflict.bin"], "corrupt")
        self.assertEqual(rep["missing"], ["missing_dup.bin"])


if __name__ == "__main__":
    unittest.main()
