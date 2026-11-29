#!/usr/bin/env python3
"""Generate Watertight Binary .STL Meshes, Verify Manifold Integrity, Render 3D CAD
Blueprints, and Build an Interactive Browser 3D STL Viewer for the Zoe Workstation V2 Kit.

Zero external CAD binaries required — pure numpy + struct analytical solid geometry!
Every part is built from strictly closed, outward-normal manifold primitives and verified
for zero open boundary edges, zero non-manifold edges, zero degenerate triangles, and
positive signed volume at both sub-solid and final binary-STL float32 precision.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import struct
import numpy as np
from PIL import Image, ImageDraw, ImageFont

KIT_DIR = Path(__file__).resolve().parent
STL_DIR = KIT_DIR / "stl"
STL_DIR.mkdir(parents=True, exist_ok=True)


# ==============================================================================
# GEOMETRY TRANSFORM & EAR-CLIPPING HELPERS
# ==============================================================================
def transform_tris(
    tris: np.ndarray,
    *,
    rx_deg: float = 0.0,
    ry_deg: float = 0.0,
    rz_deg: float = 0.0,
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> np.ndarray:
    """Apply Euler X -> Y -> Z rotation (degrees) and translation to a (N,3,3) triangle array."""
    pts = np.asarray(tris, dtype=np.float64).copy()
    if rx_deg != 0.0:
        a = math.radians(rx_deg)
        c, s = math.cos(a), math.sin(a)
        R = np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])
        pts = pts @ R.T
    if ry_deg != 0.0:
        a = math.radians(ry_deg)
        c, s = math.cos(a), math.sin(a)
        R = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])
        pts = pts @ R.T
    if rz_deg != 0.0:
        a = math.radians(rz_deg)
        c, s = math.cos(a), math.sin(a)
        R = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
        pts = pts @ R.T
    if offset != (0.0, 0.0, 0.0):
        pts += np.array(offset, dtype=np.float64)
    return pts


def _ear_clip_2d(poly: list[tuple[float, float]]) -> list[tuple[int, int, int]]:
    """Triangulate a simple 2D polygon using ear-clipping (returns CCW vertex index triples)."""
    pts = list(poly)
    n = len(pts)
    if n < 3:
        raise ValueError("Polygon requires at least 3 vertices")

    # Normalize to CCW via signed shoelace area
    area2 = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    indices = list(range(n))
    if area2 < 0.0:
        indices.reverse()

    def _cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def _point_in_tri(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> bool:
        c1 = _cross(a, b, p)
        c2 = _cross(b, c, p)
        c3 = _cross(c, a, p)
        return c1 >= -1e-10 and c2 >= -1e-10 and c3 >= -1e-10

    tris: list[tuple[int, int, int]] = []
    rem = list(indices)
    guard = 0
    while len(rem) > 3 and guard < n * n + 10:
        guard += 1
        found = False
        m = len(rem)
        for i in range(m):
            ia, ib, ic = rem[(i - 1) % m], rem[i], rem[(i + 1) % m]
            pa, pb, pc = pts[ia], pts[ib], pts[ic]
            if _cross(pa, pb, pc) <= 1e-10:
                continue
            inside = False
            for j in range(m):
                ij = rem[j]
                if ij in (ia, ib, ic):
                    continue
                if _point_in_tri(pts[ij], pa, pb, pc):
                    inside = True
                    break
            if not inside:
                tris.append((ia, ib, ic))
                rem.pop(i)
                found = True
                break
        if not found:
            break
    if len(rem) == 3:
        tris.append((rem[0], rem[1], rem[2]))
    return tris


def _check_manifold_and_degeneracy(tris_f32: np.ndarray) -> tuple[int, int, int]:
    """Check binary-STL float32 precision open edges, non-manifold edges, and degenerate triangles."""
    v = tris_f32.astype(np.float64)
    cross = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
    areas = 0.5 * np.linalg.norm(cross, axis=1)

    q = np.round(v * 1e4).astype(np.int64)
    distinct = (
        np.any(q[:, 0] != q[:, 1], axis=1)
        & np.any(q[:, 1] != q[:, 2], axis=1)
        & np.any(q[:, 2] != q[:, 0], axis=1)
    )
    degenerate_tris = int(np.sum((areas <= 1e-8) | (~distinct)))

    edge_counts: dict[tuple[tuple[int, int, int], tuple[int, int, int]], int] = {}
    for tri in q:
        for a_i, b_i in ((0, 1), (1, 2), (2, 0)):
            p1 = (int(tri[a_i, 0]), int(tri[a_i, 1]), int(tri[a_i, 2]))
            p2 = (int(tri[b_i, 0]), int(tri[b_i, 1]), int(tri[b_i, 2]))
            key = (p1, p2) if p1 < p2 else (p2, p1)
            edge_counts[key] = edge_counts.get(key, 0) + 1

    open_edges = 0
    non_manifold_edges = 0
    for cnt in edge_counts.values():
        if cnt == 1:
            open_edges += 1
        elif cnt > 2:
            non_manifold_edges += 1
    return open_edges, non_manifold_edges, degenerate_tris


# ==============================================================================
# WATERTIGHT ANALYTICAL SOLID MESH BUILDER (OUTWARD NORMALS, 0 BOUNDARY EDGES)
# ==============================================================================
class SolidMesh:
    """Collects strictly closed, manifold solid sub-meshes with verified outward normals."""

    def __init__(self) -> None:
        self.tris: list[np.ndarray] = []  # list of (N, 3, 3) float64 arrays

    def add_triangles(self, tris: np.ndarray) -> None:
        tris = np.asarray(tris, dtype=np.float64)
        # Ensure positive signed volume (outward normals) on every added closed shell!
        v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
        vol = float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)
        if vol < 0.0:
            tris = tris[:, [0, 2, 1], :]
        self.tris.append(tris)

    def add_box(self, x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, rot_z_deg: float = 0.0) -> None:
        if x0 > x1:
            x0, x1 = x1, x0
        if y0 > y1:
            y0, y1 = y1, y0
        if z0 > z1:
            z0, z1 = z1, z0
        v = np.array([
            [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
            [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
        ], dtype=np.float64)
        if rot_z_deg != 0.0:
            a = math.radians(rot_z_deg)
            c, s = math.cos(a), math.sin(a)
            R = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
            v = v @ R.T
        faces = [
            (0, 2, 1), (0, 3, 2),  # bottom
            (4, 5, 6), (4, 6, 7),  # top
            (0, 1, 5), (0, 5, 4),  # front
            (2, 3, 7), (2, 7, 6),  # back
            (1, 2, 6), (1, 6, 5),  # right
            (3, 0, 4), (3, 4, 7),  # left
        ]
        self.add_triangles(np.array([[v[a], v[b], v[c]] for a, b, c in faces], dtype=np.float64))

    def add_panel_box(
        self,
        x0: float,
        y0: float,
        z0: float,
        x1: float,
        y1: float,
        z1: float,
        *,
        seg_len: float = 24.0,
    ) -> None:
        """Closed subdivided box sharing exact boundary grid vertices (clean Painter's sort)."""
        if x0 > x1:
            x0, x1 = x1, x0
        if y0 > y1:
            y0, y1 = y1, y0
        if z0 > z1:
            z0, z1 = z1, z0
        nx = max(1, int(math.ceil((x1 - x0) / seg_len)))
        ny = max(1, int(math.ceil((y1 - y0) / seg_len)))
        nz = max(1, int(math.ceil((z1 - z0) / seg_len)))
        xs = np.linspace(x0, x1, nx + 1)
        ys = np.linspace(y0, y1, ny + 1)
        zs = np.linspace(z0, z1, nz + 1)
        out = []

        # Bottom (z0) & Top (z1)
        for ix in range(nx):
            for iy in range(ny):
                p00b = [xs[ix], ys[iy], z0]
                p10b = [xs[ix + 1], ys[iy], z0]
                p11b = [xs[ix + 1], ys[iy + 1], z0]
                p01b = [xs[ix], ys[iy + 1], z0]
                out.append([p00b, p11b, p10b])
                out.append([p00b, p01b, p11b])

                p00t = [xs[ix], ys[iy], z1]
                p10t = [xs[ix + 1], ys[iy], z1]
                p11t = [xs[ix + 1], ys[iy + 1], z1]
                p01t = [xs[ix], ys[iy + 1], z1]
                out.append([p00t, p10t, p11t])
                out.append([p00t, p11t, p01t])

        # Front (y0) & Back (y1)
        for ix in range(nx):
            for iz in range(nz):
                p00f = [xs[ix], y0, zs[iz]]
                p10f = [xs[ix + 1], y0, zs[iz]]
                p11f = [xs[ix + 1], y0, zs[iz + 1]]
                p01f = [xs[ix], y0, zs[iz + 1]]
                out.append([p00f, p10f, p11f])
                out.append([p00f, p11f, p01f])

                p00k = [xs[ix], y1, zs[iz]]
                p10k = [xs[ix + 1], y1, zs[iz]]
                p11k = [xs[ix + 1], y1, zs[iz + 1]]
                p01k = [xs[ix], y1, zs[iz + 1]]
                out.append([p00k, p11k, p10k])
                out.append([p00k, p01k, p11k])

        # Left (x0) & Right (x1)
        for iy in range(ny):
            for iz in range(nz):
                p00l = [x0, ys[iy], zs[iz]]
                p10l = [x0, ys[iy + 1], zs[iz]]
                p11l = [x0, ys[iy + 1], zs[iz + 1]]
                p01l = [x0, ys[iy], zs[iz + 1]]
                out.append([p00l, p11l, p10l])
                out.append([p00l, p01l, p11l])

                p00r = [x1, ys[iy], zs[iz]]
                p10r = [x1, ys[iy + 1], zs[iz]]
                p11r = [x1, ys[iy + 1], zs[iz + 1]]
                p01r = [x1, ys[iy], zs[iz + 1]]
                out.append([p00r, p10r, p11r])
                out.append([p00r, p11r, p01r])

        self.add_triangles(np.array(out, dtype=np.float64))

    def build_bored_box_tris(
        self,
        x0: float,
        y0: float,
        z0: float,
        x1: float,
        y1: float,
        z1: float,
        *,
        cx: float,
        cy: float,
        r_bore: float,
        r_bore_fn=None,
        segs: int = 48,
        radial_rings: int = 2,
    ) -> np.ndarray:
        """Build a closed rectangular plate [x0,x1]x[y0,y1]x[z0,z1] with a circular/D-flat bore."""
        if x0 > x1:
            x0, x1 = x1, x0
        if y0 > y1:
            y0, y1 = y1, y0
        if z0 > z1:
            z0, z1 = z1, z0

        # Inject exact corner ray angles so outer corners are razor-sharp
        base_angles = list(np.linspace(-math.pi, math.pi, segs, endpoint=False))
        corner_angles = [
            math.atan2(y0 - cy, x0 - cx),
            math.atan2(y0 - cy, x1 - cx),
            math.atan2(y1 - cy, x1 - cx),
            math.atan2(y1 - cy, x0 - cx),
        ]
        all_ang = sorted(base_angles + corner_angles)
        th = []
        for a in all_ang:
            if not th or (a - th[-1]) > 1e-4:
                th.append(a)
        if len(th) > 2 and (th[0] + 2.0 * math.pi - th[-1]) <= 1e-4:
            th.pop()
        th_arr = np.array(th, dtype=np.float64)
        n = len(th_arr)

        inner_pts = np.zeros((n, 2), dtype=np.float64)
        outer_pts = np.zeros((n, 2), dtype=np.float64)
        for i, a in enumerate(th_arr):
            ca, sa = math.cos(a), math.sin(a)
            ri = float(r_bore_fn(a)) if r_bore_fn else r_bore
            inner_pts[i] = [cx + ri * ca, cy + ri * sa]

            tx = (x1 - cx) / ca if ca > 1e-9 else ((x0 - cx) / ca if ca < -1e-9 else 1e9)
            ty = (y1 - cy) / sa if sa > 1e-9 else ((y0 - cy) / sa if sa < -1e-9 else 1e9)
            t_hit = min(tx, ty)
            outer_pts[i] = [cx + t_hit * ca, cy + t_hit * sa]

        # Build radial rings from inner bore (k=0) to outer perimeter (k=radial_rings)
        rings_b = []
        rings_t = []
        for k in range(radial_rings + 1):
            u = k / radial_rings
            xy = inner_pts * (1.0 - u) + outer_pts * u
            rings_b.append(np.column_stack([xy, np.full(n, z0)]))
            rings_t.append(np.column_stack([xy, np.full(n, z1)]))

        out = []
        for i in range(n):
            j = (i + 1) % n
            # Inner bore wall (k=0)
            ib0, ib1 = rings_b[0][i], rings_b[0][j]
            it0, it1 = rings_t[0][i], rings_t[0][j]
            out.append([ib0, it1, ib1])
            out.append([ib0, it0, it1])
            # Outer perimeter wall (k=radial_rings)
            ob0, ob1 = rings_b[-1][i], rings_b[-1][j]
            ot0, ot1 = rings_t[-1][i], rings_t[-1][j]
            out.append([ob0, ob1, ot1])
            out.append([ob0, ot1, ot0])
            # Top & bottom faces across radial rings
            for k in range(radial_rings):
                b_in0, b_in1 = rings_b[k][i], rings_b[k][j]
                b_out0, b_out1 = rings_b[k + 1][i], rings_b[k + 1][j]
                out.append([b_in0, b_out1, b_out0])
                out.append([b_in0, b_in1, b_out1])

                t_in0, t_in1 = rings_t[k][i], rings_t[k][j]
                t_out0, t_out1 = rings_t[k + 1][i], rings_t[k + 1][j]
                out.append([t_in0, t_out0, t_out1])
                out.append([t_in0, t_out1, t_in1])

        return np.array(out, dtype=np.float64)

    def add_bored_box(
        self,
        x0: float,
        y0: float,
        z0: float,
        x1: float,
        y1: float,
        z1: float,
        *,
        cx: float,
        cy: float,
        r_bore: float,
        r_bore_fn=None,
        segs: int = 48,
        radial_rings: int = 2,
    ) -> None:
        tris = self.build_bored_box_tris(
            x0, y0, z0, x1, y1, z1,
            cx=cx, cy=cy, r_bore=r_bore, r_bore_fn=r_bore_fn,
            segs=segs, radial_rings=radial_rings,
        )
        self.add_triangles(tris)

    def add_lofted_rings(self, rings_3d: list[np.ndarray], *, cap_ends: bool = True) -> None:
        """Watertight loft across M >= 2 consistent N-vertex rings with centroid end caps."""
        if len(rings_3d) < 2:
            raise ValueError("add_lofted_rings requires >= 2 rings")
        n = len(rings_3d[0])
        out = []
        for r_idx in range(len(rings_3d) - 1):
            r0 = np.asarray(rings_3d[r_idx], dtype=np.float64)
            r1 = np.asarray(rings_3d[r_idx + 1], dtype=np.float64)
            for i in range(n):
                j = (i + 1) % n
                out.append([r0[i], r0[j], r1[j]])
                out.append([r0[i], r1[j], r1[i]])
        if cap_ends:
            r_start = np.asarray(rings_3d[0], dtype=np.float64)
            r_end = np.asarray(rings_3d[-1], dtype=np.float64)
            c0 = r_start.mean(axis=0)
            c1 = r_end.mean(axis=0)
            for i in range(n):
                j = (i + 1) % n
                out.append([c0, r_start[j], r_start[i]])
                out.append([c1, r_end[i], r_end[j]])
        self.add_triangles(np.array(out, dtype=np.float64))

    def add_extruded_polygon(self, poly_2d: list[tuple[float, float]], z0: float, z1: float) -> None:
        """Watertight vertical extrusion of any simple 2D polygon using ear clipping."""
        if z0 > z1:
            z0, z1 = z1, z0
        pts = list(poly_2d)
        n = len(pts)
        area2 = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
        if area2 < 0.0:
            pts = list(reversed(pts))
        tris_2d = _ear_clip_2d(pts)
        out = []
        for a, b, c in tris_2d:
            pa, pb, pc = pts[a], pts[b], pts[c]
            out.append([[pa[0], pa[1], z1], [pb[0], pb[1], z1], [pc[0], pc[1], z1]])
            out.append([[pa[0], pa[1], z0], [pc[0], pc[1], z0], [pb[0], pb[1], z0]])
        for i in range(n):
            j = (i + 1) % n
            p0, p1 = pts[i], pts[j]
            b0, b1 = [p0[0], p0[1], z0], [p1[0], p1[1], z0]
            t0, t1 = [p0[0], p0[1], z1], [p1[0], p1[1], z1]
            out.append([b0, b1, t1])
            out.append([b0, t1, t0])
        self.add_triangles(np.array(out, dtype=np.float64))

    def add_annulus(
        self,
        r_in: float,
        r_out: float,
        z0: float,
        z1: float,
        *,
        segs: int = 72,
        cx: float = 0.0,
        cy: float = 0.0,
        r_out_fn=None,
        r_in_fn=None,
        z1_fn=None,
        z0_fn=None,
    ) -> None:
        """Closed hollow ring/annulus (or solid cylinder when r_in <= 0) with optional profile functions."""
        th = np.linspace(0.0, 2.0 * math.pi, segs, endpoint=False)
        ro = np.array([r_out_fn(t) if r_out_fn else r_out for t in th], dtype=np.float64)
        zb = np.array([z0_fn(t) if z0_fn else z0 for t in th], dtype=np.float64)
        zt = np.array([z1_fn(t) if z1_fn else z1 for t in th], dtype=np.float64)
        cos_t, sin_t = np.cos(th), np.sin(th)

        ob = np.stack([cx + ro * cos_t, cy + ro * sin_t, zb], axis=-1)
        ot = np.stack([cx + ro * cos_t, cy + ro * sin_t, zt], axis=-1)

        out = []
        if r_in <= 1e-6 and r_in_fn is None:
            cb = np.array([cx, cy, float(np.mean(zb))])
            ct = np.array([cx, cy, float(np.mean(zt))])
            for i in range(segs):
                j = (i + 1) % segs
                out.append([ob[i], ob[j], ot[j]])
                out.append([ob[i], ot[j], ot[i]])
                out.append([ct, ot[i], ot[j]])
                out.append([cb, ob[j], ob[i]])
        else:
            ri = np.array([r_in_fn(t) if r_in_fn else r_in for t in th], dtype=np.float64)
            ib = np.stack([cx + ri * cos_t, cy + ri * sin_t, zb], axis=-1)
            it = np.stack([cx + ri * cos_t, cy + ri * sin_t, zt], axis=-1)
            for i in range(segs):
                j = (i + 1) % segs
                out.append([ob[i], ob[j], ot[j]])
                out.append([ob[i], ot[j], ot[i]])
                out.append([ib[i], it[j], ib[j]])
                out.append([ib[i], it[i], it[j]])
                out.append([it[i], ot[i], ot[j]])
                out.append([it[i], ot[j], it[j]])
                out.append([ib[i], ob[j], ob[i]])
                out.append([ib[i], ib[j], ob[j]])
        self.add_triangles(np.array(out, dtype=np.float64))

    def add_arc_wedge(
        self,
        r_in: float,
        r_out: float,
        a0_deg: float,
        a1_deg: float,
        z0_start: float,
        z0_end: float,
        thick: float,
        *,
        steps: int = 18,
        cx: float = 0.0,
        cy: float = 0.0,
        taper_radial: float = 0.0,
    ) -> None:
        """Strictly closed helical arc wedge (perfect for biomimetic bayonet lugs & hinge arcs!)."""
        u = np.linspace(0.0, 1.0, steps + 1)
        ang = np.radians(a0_deg + (a1_deg - a0_deg) * u)
        zb = z0_start + (z0_end - z0_start) * u
        zt = zb + thick
        ro = r_out - taper_radial * (1.0 - u)
        ri = np.full_like(ro, r_in)

        ib = np.stack([cx + ri * np.cos(ang), cy + ri * np.sin(ang), zb], axis=-1)
        it = np.stack([cx + ri * np.cos(ang), cy + ri * np.sin(ang), zt], axis=-1)
        ob = np.stack([cx + ro * np.cos(ang), cy + ro * np.sin(ang), zb], axis=-1)
        ot = np.stack([cx + ro * np.cos(ang), cy + ro * np.sin(ang), zt], axis=-1)

        out = []
        for i in range(steps):
            j = i + 1
            out.append([ob[i], ob[j], ot[j]])
            out.append([ob[i], ot[j], ot[i]])
            out.append([ib[i], it[j], ib[j]])
            out.append([ib[i], it[i], it[j]])
            out.append([it[i], ot[i], ot[j]])
            out.append([it[i], ot[j], it[j]])
            out.append([ib[i], ob[j], ob[i]])
            out.append([ib[i], ib[j], ob[j]])
        out.append([ib[0], ob[0], ot[0]])
        out.append([ib[0], ot[0], it[0]])
        out.append([ib[-1], ot[-1], ob[-1]])
        out.append([ib[-1], it[-1], ot[-1]])
        self.add_triangles(np.array(out, dtype=np.float64))

    def all_triangles(self) -> np.ndarray:
        return np.concatenate(self.tris, axis=0) if self.tris else np.zeros((0, 3, 3), dtype=np.float64)

    def verify_and_write_stl(self, out_path: Path, header_label: str) -> dict:
        all_t = self.all_triangles()
        assert len(all_t) > 0, f"Empty mesh for {out_path.name}"
        assert np.all(np.isfinite(all_t)), f"NaN/Inf in {out_path.name}"

        # 1. Verify EVERY sub-shell individually
        open_sub_total = 0
        non_man_sub_total = 0
        deg_sub_total = 0
        total_vol = 0.0
        for sub in self.tris:
            v0, v1, v2 = sub[:, 0], sub[:, 1], sub[:, 2]
            vol = float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)
            total_vol += vol
            o_s, nm_s, d_s = _check_manifold_and_degeneracy(sub.astype(np.float32))
            open_sub_total += o_s
            non_man_sub_total += nm_s
            deg_sub_total += d_s

        # 2. Verify GLOBAL binary STL float32 precision mesh
        all_f32 = all_t.astype(np.float32)
        global_open, global_non_man, global_deg = _check_manifold_and_degeneracy(all_f32)

        assert open_sub_total == 0, f"Sub-solid open edges in {out_path.name}: {open_sub_total}"
        assert non_man_sub_total == 0, f"Sub-solid non-manifold edges in {out_path.name}: {non_man_sub_total}"
        assert deg_sub_total == 0, f"Sub-solid degenerate tris in {out_path.name}: {deg_sub_total}"
        assert global_open == 0, f"Global STL open edges in {out_path.name}: {global_open}"
        assert global_non_man == 0, f"Global STL non-manifold edges in {out_path.name}: {global_non_man}"
        assert global_deg == 0, f"Global STL degenerate tris in {out_path.name}: {global_deg}"
        assert total_vol > 0.0, f"Non-positive volume in {out_path.name}: {total_vol}"

        # Compute face unit normals
        v0, v1, v2 = all_t[:, 0], all_t[:, 1], all_t[:, 2]
        cross = np.cross(v1 - v0, v2 - v0)
        lens = np.linalg.norm(cross, axis=1, keepdims=True)
        normals = np.divide(cross, lens)

        # Write standard binary STL
        hdr = header_label.encode("ascii", errors="ignore")[:80].ljust(80, b" ")
        n_tri = len(all_t)
        with out_path.open("wb") as f:
            f.write(hdr)
            f.write(struct.pack("<I", n_tri))
            for i in range(n_tri):
                nx, ny, nz = normals[i]
                p0, p1, p2 = all_f32[i, 0], all_f32[i, 1], all_f32[i, 2]
                f.write(struct.pack(
                    "<12fH",
                    float(nx), float(ny), float(nz),
                    float(p0[0]), float(p0[1]), float(p0[2]),
                    float(p1[0]), float(p1[1]), float(p1[2]),
                    float(p2[0]), float(p2[1]), float(p2[2]),
                    0,
                ))

        pts = all_f32.astype(np.float64).reshape(-1, 3)
        bmin, bmax = pts.min(axis=0), pts.max(axis=0)
        dims = bmax - bmin
        return {
            "file": out_path.name,
            "triangles": int(n_tri),
            "sub_solids": len(self.tris),
            "open_edges": int(global_open),
            "non_manifold_edges": int(global_non_man),
            "degenerate_tris": int(global_deg),
            "volume_cm3": round(total_vol / 1000.0, 2),
            "dims_mm": [round(float(d), 2) for d in dims],
            "bytes": out_path.stat().st_size,
            "watertight": True,
        }


# ==============================================================================
# PART 1 BUILDERS (01..06)
# ==============================================================================
def build_01_twistlock_male() -> SolidMesh:
    m = SolidMesh()
    m.add_annulus(9.0, 36.0, 0.0, 5.0, segs=108, r_out_fn=lambda t: 36.0 + 0.55 * math.cos(36.0 * t))
    m.add_annulus(9.0, 23.0, 4.6, 17.0, segs=72)
    for k in range(3):
        a0 = k * 120.0
        m.add_arc_wedge(22.2, 28.2, a0, a0 + 48.0, 11.4, 12.9, 3.2, steps=18, taper_radial=1.2)
    return m


def build_02_twistlock_female() -> SolidMesh:
    m = SolidMesh()
    m.add_annulus(23.35, 41.0, 0.0, 3.0, segs=96)
    m.add_annulus(28.6, 41.0, 2.6, 14.5, segs=96)
    for k in range(3):
        a0 = k * 120.0 + 56.0
        a1 = k * 120.0 + 116.0
        m.add_arc_wedge(23.35, 29.2, a0, a1, 9.6, 11.1, 3.4, steps=18)
    for k in range(4):
        ang = math.radians(k * 90.0 + 45.0)
        ex, ey = 41.5 * math.cos(ang), 41.5 * math.sin(ang)
        m.add_annulus(2.2, 6.2, 0.0, 6.0, segs=32, cx=ex, cy=ey)
    return m


def build_03_penclicker_barrel() -> SolidMesh:
    m = SolidMesh()
    m.add_annulus(4.2, 12.0, 0.0, 4.5, segs=64)

    def inner_lower(t: float) -> float:
        return 10.3 if math.cos(4.0 * t) > 0.72 else 8.8

    def inner_upper(t: float) -> float:
        return 10.3 if math.cos(8.0 * t) > 0.55 else 8.8

    m.add_annulus(8.8, 12.0, 4.0, 26.2, segs=96, r_in_fn=inner_lower)
    m.add_annulus(8.8, 12.0, 25.8, 56.0, segs=96, r_in_fn=inner_upper)
    for s in (-1.0, 1.0):
        m.add_box(s * 11.2 if s > 0 else -16.8, -4.5, 42.0, 16.8 if s > 0 else -11.2, 4.5, 50.0)
        m.add_annulus(1.7, 4.5, 42.0, 50.0, segs=28, cx=s * 16.5, cy=0.0)
    return m


def build_04_penclicker_plunger() -> SolidMesh:
    m = SolidMesh()
    m.add_annulus(0.0, 8.0, 0.0, 11.0, segs=64)

    def saw_top(t: float) -> float:
        frac = ((t * 4.0 / (2.0 * math.pi)) % 1.0)
        return 23.0 + 3.6 * frac

    m.add_annulus(4.2, 8.5, 10.6, 23.0, segs=96, z1_fn=saw_top)
    for k in range(4):
        m.add_arc_wedge(8.2, 9.9, k * 90.0 - 7.0, k * 90.0 + 7.0, 11.2, 11.2, 11.4, steps=4)
    return m


def build_05_penclicker_rotor() -> SolidMesh:
    m = SolidMesh()
    m.add_annulus(0.0, 3.7, 0.0, 22.5, segs=48)

    def saw_rotor(t: float) -> float:
        frac = ((t * 4.0 / (2.0 * math.pi)) % 1.0)
        return 32.0 + 3.6 * (1.0 - frac)

    m.add_annulus(3.8, 8.1, 22.0, 32.0, segs=96, z1_fn=saw_rotor)
    for k in range(4):
        m.add_arc_wedge(7.8, 9.85, k * 90.0 - 6.5, k * 90.0 + 6.5, 22.4, 22.4, 9.2, steps=4)
    return m


def build_06_telescoping_stand_coupon() -> SolidMesh:
    m = SolidMesh()
    m.add_box(-70.0, -50.0, 0.0, 70.0, 50.0, 3.5)
    m.add_box(-70.0, -50.0, 3.0, 70.0, -42.0, 16.0)
    m.add_box(-70.0, 42.0, 3.0, 70.0, 50.0, 16.0)
    m.add_box(-70.0, -42.5, 3.0, -62.0, 42.5, 16.0)
    m.add_box(62.0, -42.5, 3.0, 70.0, 42.5, 16.0)
    m.add_box(-24.0, -42.5, 3.0, -19.5, 42.5, 16.0)
    m.add_box(19.5, -42.5, 3.0, 24.0, 42.5, 16.0)

    def d_flat(r_nom: float):
        return lambda t: min(r_nom, (r_nom - 1.2) / max(0.05, abs(math.sin(t))))

    m.add_annulus(14.4, 17.0, 0.0, 72.0, segs=64, cx=-44.0, cy=78.0, r_out_fn=d_flat(17.0))
    m.add_annulus(10.7, 13.3, 0.0, 72.0, segs=64, cx=0.0, cy=78.0, r_out_fn=d_flat(13.3))
    m.add_annulus(7.2, 9.8, 0.0, 72.0, segs=64, cx=38.0, cy=78.0, r_out_fn=d_flat(9.8))
    return m


# ==============================================================================
# PART 2 BUILDERS (07..11) — FULL TRI-SCREEN CLAMSHELL ENCLOSURE
# ==============================================================================
def build_07_center_oled_cradle() -> SolidMesh:
    """1:2 Benchtop Center OLED Cradle (168.0 x 126.0 mm) with 1:1 Part 1 Mating Interfaces."""
    m = SolidMesh()
    # 1. Front OLED bezel frame (z=0.0..4.2) around 144.0 x 90.0 mm OLED recess.
    #    Top rail is split at x in [-9.0, +9.0], y in [53.0, 63.0] for the Pen-Clicker twin latch-rod pass-through,
    #    and bored through at (x=+/-16.5, y=55.0) with d=6.0 mm front counterbore (z=0.0..2.2) + d=3.4 mm bore (z=2.2..22.8).
    #    Left & right outer rails are recessed inward to |x|<=76.2 across y in [-19.3, +19.3] to clear 14 mm OD hinge barrels & M3 shanks,
    #    and house 4.2 x 2.3 mm N52 magnet pockets at (x=+/-79.5, y=+28.0, z=0.0..2.3) for 180 deg closed retention with 08/09.
    m.add_panel_box(-84.0, -63.0, 0.0, 84.0, -45.0, 4.2, seg_len=84.0)
    m.add_panel_box(-84.0, 45.0, 0.0, 84.0, 51.8, 4.2, seg_len=84.0)
    m.add_panel_box(-84.0, 51.5, 0.0, -21.8, 63.0, 4.2, seg_len=84.0)
    m.add_panel_box(21.8, 51.5, 0.0, 84.0, 63.0, 4.2, seg_len=84.0)
    for sx in (-1.0, 1.0):
        bx0, bx1 = (-22.0, -9.0) if sx < 0 else (9.0, 22.0)
        # Front counterbore d=6.0 mm (z=0.0..2.4 open; floor at z=2.2 -> 20.6 mm boss height to z=22.8)
        m.add_bored_box(
            bx0, 51.5, 0.0, bx1, 63.0, 2.4,
            cx=sx * 16.5, cy=55.0, r_bore=3.0, segs=10, radial_rings=1,
        )
        # Bridge strip below M3 bore (y=51.5..53.1 < 53.3) at z=2.2..4.2 so front counterbore (z=0.0..2.2) is 100% flat
        m.add_box(bx0, 51.5, 2.2, bx1, 53.1, 4.2)
    for s in (-1.0, 1.0):
        rx0, rx1 = (-84.0, -72.0) if s < 0 else (72.0, 84.0)
        ix0, ix1 = (-76.2, -72.0) if s < 0 else (72.0, 76.2)
        m.add_panel_box(rx0, -45.5, 0.0, rx1, -19.3, 4.2, seg_len=84.0)
        m.add_panel_box(ix0, -19.5, 0.0, ix1, 19.5, 4.2, seg_len=84.0)
        m.add_panel_box(rx0, 19.3, 0.0, rx1, 24.7, 4.2, seg_len=84.0)
        # 180 deg closed bezel-pair N52 magnet pocket (4.2 mm ID x 2.3 mm deep open at z=0.0..2.3; solid floor z>=2.3)
        m.add_bored_box(
            rx0, 24.5, 0.0, rx1, 31.5, 2.6,
            cx=s * 79.5, cy=28.0, r_bore=2.1, segs=12, radial_rings=1,
        )
        m.add_box(rx0, 24.5, 2.3, rx1, 31.5, 4.2)
        m.add_panel_box(rx0, 31.3, 0.0, rx1, 45.5, 4.2, seg_len=84.0)

    # 2. Structural mid-backplate (z=3.8..10.5) segmented around every real bore so ZERO holes are plugged:
    #    a) Central band (x=-22..+22, y=-63..+53.2) with 18.5 mm coaxial cable bore centered at (0.0, 0.0)
    m.add_bored_box(
        -22.0, -63.0, 3.8, 22.0, 53.2, 10.5,
        cx=0.0, cy=0.0, r_bore=9.25, segs=16, radial_rings=1,
    )
    #    b) Top-center latch-rod notch flanking backplate strips (x=-22..-9 and +9..+22, y=52.8..63.0)
    #       leaving x in [-9.0, +9.0], y in [53.0, 63.0] 100% open down to z=0.0, and boring Pen-Clicker M3 holes (z=2.2..10.5)!
    m.add_bored_box(
        -22.0, 52.8, 2.2, -9.0, 63.0, 10.5,
        cx=-16.5, cy=55.0, r_bore=1.7, segs=10, radial_rings=1,
    )
    m.add_bored_box(
        9.0, 52.8, 2.2, 22.0, 63.0, 10.5,
        cx=16.5, cy=55.0, r_bore=1.7, segs=10, radial_rings=1,
    )
    #    c) Four Twist-Lock M4 quadrants (r=41.5 mm @ 45 deg -> bx=+/-29.345, by=+/-29.345, d=4.4 mm, centered at (0,0))
    tl_dx = 41.5 * math.cos(math.radians(45.0))
    tl_dy = 41.5 * math.sin(math.radians(45.0))
    for sx in (-1.0, 1.0):
        qx0 = -42.0 if sx < 0 else 21.6
        qx1 = -21.6 if sx < 0 else 42.0
        m.add_bored_box(
            qx0, -63.0, 3.8, qx1, 0.2, 10.5,
            cx=sx * tl_dx, cy=-tl_dy, r_bore=2.2, segs=10, radial_rings=1,
        )
        m.add_bored_box(
            qx0, -0.2, 3.8, qx1, 63.0, 10.5,
            cx=sx * tl_dx, cy=tl_dy, r_bore=2.2, segs=10, radial_rings=1,
        )
    #    d) Outer left/right wings (x=+/-41.6..+/-84.0):
    #       - Full backplate above/below hinge bay (y=-63..-19.3 and +19.3..+63)
    #       - Inner bay backing (|x|=41.6..76.2, y=-19.5..+19.5) clearing 14 mm OD barrel & M3 shank
    #       - Hinge M3 pilot webs (z=7.0..10.5 above barrel max z=6.9) bored d=2.7 mm at (x=+/-78.0, y=+/-16.0)
    for s in (-1.0, 1.0):
        wx0 = -84.0 if s < 0 else 41.6
        wx1 = -41.6 if s < 0 else 84.0
        ix0 = -76.2 if s < 0 else 41.6
        ix1 = -41.6 if s < 0 else 76.2
        hx0 = -82.5 if s < 0 else 75.5
        hx1 = -75.5 if s < 0 else 82.5
        m.add_panel_box(wx0, -63.0, 3.8, wx1, -19.3, 10.5, seg_len=84.0)
        m.add_panel_box(ix0, -19.5, 3.8, ix1, 19.5, 10.5, seg_len=84.0)
        m.add_panel_box(wx0, 19.3, 3.8, wx1, 63.0, 10.5, seg_len=84.0)
        #       - Hinge M3 pilot webs (z=7.0..10.5 above barrel max z=6.9) bored d=2.7 mm at (x=+/-78.0, y=+/-16.0)
        m.add_bored_box(
            hx0, -19.5, 7.0, hx1, -11.5, 10.5,
            cx=s * 78.0, cy=-16.0, r_bore=1.35, segs=10, radial_rings=1,
        )
        m.add_bored_box(
            hx0, 11.5, 7.0, hx1, 19.5, 10.5,
            cx=s * 78.0, cy=16.0, r_bore=1.35, segs=10, radial_rings=1,
        )

    # 3. Rear Biomimetic Twist-Lock female dock landing pad (82.0 mm OD, 18.5 mm ID, centered at (0.0, 0.0))
    #    Shifting twistlock_cy to 0.0 places 02 within y=[-41.0, +41.0], clearing 03 (y_min=43.0) by 2.0 mm
    #    and Mast yoke (y_max=-42.5) by 1.5 mm! Scalloped inward around 45/135/225/315 deg for open M4 bores.
    def pad_outer_r(t: float) -> float:
        d4 = abs(((t - math.pi / 4.0 + math.pi / 4.0) % (math.pi / 2.0)) - math.pi / 4.0)
        return 37.8 if d4 < 0.22 else 41.0

    m.add_annulus(9.25, 41.0, 10.2, 14.0, segs=32, cx=0.0, cy=0.0, r_out_fn=pad_outer_r)
    for k in range(4):
        ang = math.radians(k * 90.0 + 45.0)
        bx = 41.5 * math.cos(ang)
        by = 41.5 * math.sin(ang)
        m.add_annulus(2.2, 6.5, 10.2, 14.0, segs=8, cx=bx, cy=by)

    # 4. Top-Bezel Pen-Clicker Mount Saddle:
    #    2x M3 bosses at x=+/-16.5 mm (33.0 mm span, OD=7.6 mm -> inner edge 12.7 mm > 12.0 mm barrel,
    #    open z=0..2.2 counterbore + z=2.2..22.8 boss -> seats 2x M3 x 30 mm F-F standoffs + 2x M3 x 25 mm bottom
    #    + 2x M3 x 12 mm top screws reaching 03 ears at z=52.8 mm when 03 sits at z_off=10.8 mm!)
    #    + outer saddle cheeks at x=+/-21.4..+/-25.4 mm (42.8 mm clear ear span)
    #    + twin-rod guide walls strictly <= z=10.5 mm (0.3 mm below 03 bottom at z=10.8 mm).
    for s in (-1.0, 1.0):
        m.add_annulus(1.7, 3.8, 10.1, 22.8, segs=8, cx=s * 16.5, cy=55.0)
        cx0 = -25.4 if s < 0 else 21.4
        cx1 = -21.4 if s < 0 else 25.4
        m.add_box(cx0, 47.0, 10.1, cx1, 63.0, 22.8)

    # 5. Lower-Rear Telescoping Mast D-Flat Socket/Yoke (y=-63.0..-42.5, depth=20.5 mm, z_center=20.6)
    #    Rotated 90 deg to match 06_telescoping_mast_and_base.stl Stage-3 tube (segs=64):
    #      20.0 mm ID in X (|x| <= 10.0) and 17.6 mm D-flat in Z (|z - 20.6| <= 8.8).
    #    Front end trimmed to y=-42.5 (1.5 mm clear of 02 at y=-41.0); segmented around y=-51.0 for 3.6 mm X pin.
    def mast_dflat_r(t: float) -> float:
        return min(10.0, 8.8 / max(0.05, abs(math.sin(t))))

    dflat_front = m.build_bored_box_tris(
        -15.0, -10.5, 0.0, 15.0, 10.5, 10.0,
        cx=0.0, cy=0.0, r_bore=10.0, r_bore_fn=mast_dflat_r, segs=64, radial_rings=1,
    )
    dflat_back = m.build_bored_box_tris(
        -15.0, -10.5, 14.0, 15.0, 10.5, 20.5,
        cx=0.0, cy=0.0, r_bore=10.0, r_bore_fn=mast_dflat_r, segs=64, radial_rings=1,
    )
    m.add_triangles(transform_tris(dflat_front, rx_deg=-90.0, offset=(0.0, -63.0, 20.6)))
    m.add_triangles(transform_tris(dflat_back, rx_deg=-90.0, offset=(0.0, -63.0, 20.6)))

    # Mid-band (y=-53.3..-48.7, z=10.1..31.1): left/right walls at x=+/-10.0 (0.2 mm/side clearance around Stage-3)
    # bored along X (d=3.6 mm @ y=-51.0, z=20.6) + top/bottom caps
    wall_hole_tris = m.build_bored_box_tris(
        -10.5, -2.3, 0.0, 10.5, 2.3, 5.0,
        cx=0.0, cy=0.0, r_bore=1.8, segs=10, radial_rings=1,
    )
    m.add_triangles(transform_tris(wall_hole_tris, ry_deg=-90.0, offset=(-10.0, -51.0, 20.6)))
    m.add_triangles(transform_tris(wall_hole_tris, ry_deg=90.0, offset=(10.0, -51.0, 20.6)))
    m.add_box(-10.4, -53.3, 10.1, 10.4, -48.7, 11.8)
    m.add_box(-10.4, -53.3, 29.4, 10.4, -48.7, 31.1)

    # Transverse 3.6 mm ball-detent pin guide collars on left/right yoke flanks
    for s in (-1.0, 1.0):
        m.add_annulus(1.8, 4.0, 0.0, 3.2, segs=8)
        pin_collar = m.tris.pop()
        ry = 90.0 if s > 0 else -90.0
        x_off = 14.6 if s > 0 else -14.6
        m.add_triangles(transform_tris(pin_collar, ry_deg=ry, offset=(x_off, -51.0, 20.6)))

    # 6. Outer-Edge Hinge Mounting Cleats (2x M3 d=2.7 mm pilot @ y=+/-16.0 mm, 32 mm span + 8.0 x 3.2 mm flex guide cheeks)
    for s in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            m.add_annulus(1.35, 4.5, 10.1, 14.5, segs=8, cx=s * 78.0, cy=sy * 16.0)
        rx0 = -79.5 if s < 0 else 73.5
        rx1 = -73.5 if s < 0 else 79.5
        m.add_box(rx0, -6.8, 10.1, rx1, -4.0, 13.6)
        m.add_box(rx0, 4.0, 10.1, rx1, 6.8, 13.6)
    return m


def _build_wing_door(side: int) -> SolidMesh:
    """Symmetrical Armored Wing Door (83.0 x 126.0 x 11.4 mm). side=-1 (Left) or +1 (Right).

    In OPEN (0 deg) pose with OLED bezel facing -Z and +Y top:
      - Left  (side=-1, x_cradle in [-167, -84]): hinge edge on +X (+41.5), catch slot on -X (-36.9, +58.5).
      - Right (side=+1, x_cradle in [+84, +167]): hinge edge on -X (-41.5), catch slot on +X (+36.9, +58.5).
    Rigid ry=180 deg fold (det=+1) around x=+/-84.0 folds 08 onto [-84, -1] and 09 onto [+1, +84].
    """
    assert side in (-1, 1)
    m = SolidMesh()
    hinge_x = -side * 41.5   # +41.5 for Left (-1), -41.5 for Right (+1)
    seam_x = side * 41.5     # -41.5 for Left (-1), +41.5 for Right (+1)

    # 1. Inner OLED Bezel Frame (z=0.0..3.2 mm) + Hinge/Magnet Edge
    #    Bottom rail full width
    m.add_panel_box(-41.5, -63.0, 0.0, 41.5, -47.0, 3.2, seg_len=28.0)

    #    Top rail split on seam corner for 5.2 x 9.0 mm Pen-Clicker twin-rod catch slot aligned with
    #    07's [-9.0, +9.0] latch-rod channel when folded 180 deg face-to-face (det=+1):
    #      Left  (side=-1): x_door in [-39.5, -34.3] -> x_cradle in [-8.2, -3.0]
    #      Right (side=+1): x_door in [+34.3, +39.5] -> x_cradle in [+3.0, +8.2]
    if side < 0:
        m.add_panel_box(-34.3, 47.0, 0.0, 41.5, 63.0, 3.2, seg_len=28.0)
        m.add_box(-41.5, 47.0, 0.0, -33.9, 54.0, 3.2)
        m.add_box(-41.5, 53.6, 0.0, -39.5, 63.0, 7.0)
        m.add_panel_box(-41.5, -47.5, 0.0, -33.0, 47.5, 3.2, seg_len=28.0)
    else:
        m.add_panel_box(-41.5, 47.0, 0.0, 34.3, 63.0, 3.2, seg_len=28.0)
        m.add_box(33.9, 47.0, 0.0, 41.5, 54.0, 3.2)
        m.add_box(39.5, 53.6, 0.0, 41.5, 63.0, 7.0)
        m.add_panel_box(33.0, -47.5, 0.0, 41.5, 47.5, 3.2, seg_len=28.0)

    #    Hinge-edge bezel & backing zone:
    #      - Recessed 7.5 mm inward across y in [-19.3, +19.3] for z=0..7.0 to clear 14 mm OD hinge barrel
    #        (opens 10.0 x 3.2 mm flex-ribbon exit slot at y=-5..+5 straight into the 7.0 mm ID barrel!)
    #      - Twin M3 hinge tabs at z=7.0..10.0 above barrel clearance (cx = hinge_x + side*6.0 = +/-35.5, cy = +/-16.0)
    #      - Alignment magnet pocket at (cx = hinge_x + side*4.5 = +/-37.0, cy = +28.0, OPEN z=0..2.3, solid floor z=2.3..7.0)
    hx_a, hx_b = (30.5, 41.5) if side < 0 else (-41.5, -30.5)
    bz_a, bz_b = (33.0, 41.5) if side < 0 else (-41.5, -33.0)
    rim_a, rim_b = (32.8, 33.7) if side < 0 else (-33.7, -32.8)
    tab_a, tab_b = (30.5, 38.5) if side < 0 else (-38.5, -30.5)
    m3_cx = hinge_x + side * 6.0   # +35.5 (Left), -35.5 (Right)
    mag_cx = hinge_x + side * 4.5  # +37.0 (Left), -37.0 (Right)

    m.add_panel_box(bz_a, -47.5, 0.0, bz_b, -19.3, 3.2, seg_len=28.0)
    m.add_panel_box(rim_a, -19.5, 0.0, rim_b, 19.5, 7.0, seg_len=28.0)
    m.add_panel_box(bz_a, 19.3, 0.0, bz_b, 24.7, 3.2, seg_len=28.0)
    m.add_bored_box(hx_a, 24.5, 0.0, hx_b, 31.5, 2.6, cx=mag_cx, cy=28.0, r_bore=2.1, segs=16, radial_rings=1)
    m.add_box(hx_a, 24.5, 2.3, hx_b, 31.5, 7.0)  # solid magnet pocket floor (pocket z=0.0..2.3 open!)
    m.add_panel_box(bz_a, 31.3, 0.0, bz_b, 47.5, 3.2, seg_len=28.0)

    # 2. Structural core backing plate (z=2.9..7.0 mm) segmented clear of barrel recess, M3 bore, and catch slot
    bx_a, bx_b = (-34.3, 33.7) if side < 0 else (-33.7, 34.3)
    m.add_panel_box(bx_a, -63.0, 2.9, bx_b, 63.0, 7.0, seg_len=28.0)
    #    Hinge-edge backing wings (y < -19.3, y in [19.3, 24.7], y > 31.3)
    m.add_box(hx_a, -63.0, 2.9, hx_b, -19.3, 7.0)
    m.add_box(hx_a, 19.3, 2.9, hx_b, 24.7, 7.0)
    m.add_box(hx_a, 31.3, 2.9, hx_b, 63.0, 7.0)
    #    Seam-edge strip below Pen-Clicker catch slot (y=-63..+54.0)
    sm_a, sm_b = (-41.5, -34.0) if side < 0 else (34.0, 41.5)
    m.add_panel_box(sm_a, -63.0, 2.9, sm_b, 54.0, 7.0, seg_len=28.0)

    # 3. Outer chamfered vintage typewriter-case armor dome (z=6.7..9.8 mm)
    #    Segmented so the hinge-bolt shelf (y=-24..+24) and top-seam catch slot remain open!
    def add_rect_dome(x0: float, y0: float, x1: float, y1: float, inset: float) -> None:
        r0 = np.array([[x0, y0, 6.7], [x1, y0, 6.7], [x1, y1, 6.7], [x0, y1, 6.7]], dtype=np.float64)
        r1 = np.array([
            [x0 + inset, y0 + inset, 9.8], [x1 - inset, y0 + inset, 9.8],
            [x1 - inset, y1 - inset, 9.8], [x0 + inset, y1 - inset, 9.8],
        ], dtype=np.float64)
        m.add_lofted_rings([r0, r1])

    # Bottom dome (full width [-39.5, +39.5], supports bottom corner bumpers)
    add_rect_dome(-39.5, -61.0, 39.5, -23.4, 3.0)
    # Middle dome (recessed at |x|<=30.8 on hinge edge so M3 hinge tabs & Rotor spine tab clear!)
    mx0, mx1 = (-39.5, 30.8) if side < 0 else (-30.8, 39.5)
    add_rect_dome(mx0, -24.0, mx1, 24.0, 2.6)
    # Top dome (recessed on seam catch-slot corner so catch slot is open to z=6.6 mm)
    tx0, tx1 = (-34.3, 39.5) if side < 0 else (-39.5, 34.3)
    add_rect_dome(tx0, 23.4, tx1, 61.0, 3.0)
    # Top seam bridge over non-slot margin (y=23.4..54.0)
    bx_t0, bx_t1 = (-39.5, -34.0) if side < 0 else (34.0, 39.5)
    add_rect_dome(bx_t0, 23.4, bx_t1, 54.0, 2.2)

    # 4. Five horizontal chamfered typewriter-case armor ribs (z=9.5..11.4 mm)
    for ry in (-40.0, -20.0, 0.0, 20.0, 40.0):
        rx0 = -32.5 if side < 0 else (-28.0 if abs(ry) <= 20.0 else -32.5)
        rx1 = (28.0 if abs(ry) <= 20.0 else 32.5) if side < 0 else 32.5
        r_bot = np.array([
            [rx0, ry - 2.2, 9.5], [rx1, ry - 2.2, 9.5],
            [rx1, ry + 2.2, 9.5], [rx0, ry + 2.2, 9.5],
        ], dtype=np.float64)
        r_top = np.array([
            [rx0 + 2.0, ry - 1.3, 11.4], [rx1 - 2.0, ry - 1.3, 11.4],
            [rx1 - 2.0, ry + 1.3, 11.4], [rx0 + 2.0, ry + 1.3, 11.4],
        ], dtype=np.float64)
        m.add_lofted_rings([r_bot, r_top])

    # 5. Four raised corner bumper pads resting on flat dome plateau (11 x 11 mm, z=9.4..11.4 mm)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            bx = sx * 31.0
            if sy > 0 and ((side < 0 and sx < 0) or (side > 0 and sx > 0)):
                bx = sx * 25.5  # clear of top-seam catch lug on flat z=9.8 dome plateau
            by = sy * 52.5
            m.add_box(bx - 5.5, by - 5.5, 9.4, bx + 5.5, by + 5.5, 11.4)

    # 6. Hinge-edge M3 mounting tabs (z=6.8..10.0 mm above barrel, d=2.7 mm self-tapping M3 pilot)
    for sy in (-1.0, 1.0):
        yc = sy * 16.0
        m.add_bored_box(tab_a, yc - 4.5, 6.8, tab_b, yc + 4.5, 10.0, cx=m3_cx, cy=yc, r_bore=1.35, segs=16, radial_rings=1)

    # 7. Top-seam Pen-Clicker catch pocket roof cap (z=6.6..9.5 mm) over open z=0..6.6 mm catch slot
    cx_lug = seam_x - side * 4.5  # -37.0 (Left), +37.0 (Right)
    m.add_box(cx_lug - 4.0, 52.0, 6.6, cx_lug + 4.0, 62.5, 9.5)
    return m


def build_08_armored_wing_door_left() -> SolidMesh:
    return _build_wing_door(-1)


def build_09_armored_wing_door_right() -> SolidMesh:
    return _build_wing_door(1)


def _build_wing_hinge(side: int) -> SolidMesh:
    """15/25 deg Dual-Track Magnetic Detent Wing Hinge. side=-1 (Left) or +1 (Right).

    Coaxial Z-split detent architecture (38.0 mm assembled height along Z_hinge = Y_cradle, 0 supports):
      - Stator Detent Leaf prints flat on z=0..18.8 mm (V-ridge crest z=20.2 mm) with axial
        38.0 mm M3 mounting spine tab (holes at z=3.0, 35.0 = 32.0 mm span, bored perpendicular to Z_hinge).
      - Rotor Follower Leaf prints flat on z=0..18.9 mm with axial 38.0 mm M3 mounting spine tab
        (holes at z=3.0, 35.0) and flips 180 deg around X onto z_assembled = 38.0 - z_print:
          * Barrel Z-bands: Stator [0.0, 18.8] vs Rotor [19.2, 38.0] (0.4 mm axial gap across y=0)
          * Magnet detent faces: Stator z=18.8 (+Z) vs Rotor z_asm=19.1 (-Z) (0.3 mm air gap)
          * When rotated rx_deg=-90 into Cradle space (Y_cradle = z_asm - 19.0, Z_cradle = -0.1 - y_h):
              - Stator M3 bores align coaxially with 07's (+/-78.0, +/-16.0) cleats,
              - Rotor M3 bores align coaxially with 08/09's (+/-35.5, +/-16.0) hinge tabs,
              - Barrels align coaxially at x=+/-84.0, z=-0.1 along Y_cradle with 0 collisions at 0/15/25/180 deg!
    """
    assert side in (-1, 1)
    m = SolidMesh()

    # Angular detent layout in Hinge (X, Y) plane around barrel center:
    #   ang_0 = -90 + side*10 deg (-100 deg Left, -80 deg Right -> +Z_cradle rear, clear of 07 & spine)
    #   ang_15 = ang_0 + side*15 deg (-115 deg Left, -65 deg Right)
    #   ang_25 = ang_0 + side*25 deg (-125 deg Left, -55 deg Right)
    #   Zero stator material protrudes into the -Z_cradle front door-sweep zone (y_hinge > 0) so 08/09 & Rotor
    #   sweep freely across 0..180 deg; 180 deg closed retention is handled by opposing bezel N52 magnets on 07 & 08/09.
    ang_0 = -90.0 + side * 10.0
    ang_15 = ang_0 + side * 15.0
    ang_25 = ang_0 + side * 25.0

    # ==========================================================================
    # STATOR DETENT LEAF (centered at cx_s = -24.0 Left / +24.0 Right, cy = 0.0)
    # ==========================================================================
    cx_s = 24.0 if side > 0 else -24.0
    # Hollow flex-ribbon barrel (z=0.0..18.8 mm, 7.0 mm ID >= 6.4 mm, 14.0 mm OD) with U-slot facing 07
    m.add_annulus(3.5, 7.0, 0.0, 15.1, segs=24, cx=cx_s, cy=0.0)
    if side < 0:
        # Left Stator U-slot opens toward +X (0 deg) matching 07 left edge
        m.add_arc_wedge(3.5, 7.0, 28.0, 332.0, 14.8, 14.8, 4.0, steps=18, cx=cx_s, cy=0.0)
    else:
        # Right Stator U-slot opens toward -X (180 deg) matching 07 right edge
        m.add_arc_wedge(3.5, 7.0, -152.0, 152.0, 14.8, 14.8, 4.0, steps=18, cx=cx_s, cy=0.0)

    # Rear Detent Quadrant Plate (z=0.0..16.5 mm, r_in=18.8 clears Rotor spine tab Z<=14.2 at 0/15/25 deg)
    qa0, qa1 = (-130.0, -90.5) if side < 0 else (-89.5, -50.0)
    m.add_arc_wedge(18.8, 32.0, qa0, qa1, 0.0, 0.0, 16.5, steps=12, cx=cx_s, cy=0.0)

    # Stator Axial Mounting Spine Tab (z=0.0..38.0 mm, M3 at z=3.0 & z=35.0, bored horizontally along Y_hinge)
    # Maps to X_cradle = +/-78.0, Z_cradle = 14.6..19.6 (resting 0.1 mm clear on 07's z=14.5 cleats)
    x_sp_s = cx_s - side * 6.0  # cx_s + 6.0 (Left), cx_s - 6.0 (Right)
    for y_lo, y_hi, cy_loc in ((-19.2, 0.0, -3.0), (-38.0, -18.8, -35.0)):
        tab_tris = m.build_bored_box_tris(
            x_sp_s - 4.5, y_lo, -19.7, x_sp_s + 4.5, y_hi, -14.7,
            cx=x_sp_s, cy=cy_loc, r_bore=1.7, segs=12, radial_rings=1,
        )
        m.add_triangles(transform_tris(tab_tris, rx_deg=-90.0))
    # Stator radial stem (x strictly outside 07, 08, & Rotor Spine Tab [-93.5,-86.5]) + bridge web to Stator Spine Tab (|X_c| <= 86.2 mm, Z=14.8..19.4)
    if side < 0:
        m.add_box(cx_s - 2.2, -19.7, 0.0, cx_s - 0.2, -5.5, 16.5)
        m.add_box(cx_s - 2.2, -19.5, 0.2, cx_s + 4.0, -14.9, 16.3)
    else:
        m.add_box(cx_s + 0.2, -19.7, 0.0, cx_s + 2.2, -5.5, 16.5)
        m.add_box(cx_s - 4.0, -19.5, 0.2, cx_s + 2.2, -14.9, 16.3)

    # Dual-track indexed N52 magnet pockets (4.2 mm ID x 2.5 mm deep, open at z=18.8 mm facing +Z)
    # Track A (R_A=21.5 mm): 0, 25 deg; Track B (R_B=28.0 mm): 15 deg (rear +Z_c quadrant; 180 deg closed lock on 07/08/09 bezels)
    for rad, ang_deg in ((21.5, ang_0), (21.5, ang_25), (28.0, ang_15)):
        ang = math.radians(ang_deg)
        mx = cx_s + rad * math.cos(ang)
        my = rad * math.sin(ang)
        m.add_annulus(2.1, 3.1, 16.2, 18.8, segs=14, cx=mx, cy=my)

    # Self-aligning V-ridge micro-bezel backstop on 0 deg shoulder (ang = -90 + side*4 deg, r=15.6..18.2, z=16.3..20.2)
    ang_vr = math.radians(-90.0 + side * 4.0)
    ux_vr, uy_vr = math.cos(ang_vr), math.sin(ang_vr)
    tx_vr, ty_vr = -uy_vr, ux_vr
    r_in_v, r_out_v = 15.6, 18.2
    ridge_bot = np.array([
        [cx_s + r_in_v * ux_vr - 0.75 * tx_vr, r_in_v * uy_vr - 0.75 * ty_vr, 16.3],
        [cx_s + r_in_v * ux_vr + 0.75 * tx_vr, r_in_v * uy_vr + 0.75 * ty_vr, 16.3],
        [cx_s + r_out_v * ux_vr + 0.75 * tx_vr, r_out_v * uy_vr + 0.75 * ty_vr, 16.3],
        [cx_s + r_out_v * ux_vr - 0.75 * tx_vr, r_out_v * uy_vr - 0.75 * ty_vr, 16.3],
    ], dtype=np.float64)
    ridge_top = np.array([
        [cx_s + r_in_v * ux_vr - 0.25 * tx_vr, r_in_v * uy_vr - 0.25 * ty_vr, 20.2],
        [cx_s + r_in_v * ux_vr + 0.25 * tx_vr, r_in_v * uy_vr + 0.25 * ty_vr, 20.2],
        [cx_s + r_out_v * ux_vr + 0.25 * tx_vr, r_out_v * uy_vr + 0.25 * ty_vr, 20.2],
        [cx_s + r_out_v * ux_vr - 0.25 * tx_vr, r_out_v * uy_vr - 0.25 * ty_vr, 20.2],
    ], dtype=np.float64)
    m.add_lofted_rings([ridge_bot, ridge_top])

    # ==========================================================================
    # ROTOR FOLLOWER LEAF (centered at cx_r = +34.0 Left / -34.0 Right, cy = 0.0)
    # Printed flat on z=0; flips 180 deg around X onto Stator (y_asm = -y_print, z_asm = 38.0 - z_print)
    # ==========================================================================
    cx_r = -34.0 if side > 0 else 34.0
    m.add_annulus(3.5, 7.0, 0.0, 15.1, segs=24, cx=cx_r, cy=0.0)
    if side < 0:
        # Left Rotor U-slot opens toward -X (180 deg) matching 08 flex slot
        m.add_arc_wedge(3.5, 7.0, -152.0, 152.0, 14.8, 14.8, 4.0, steps=18, cx=cx_r, cy=0.0)
    else:
        # Right Rotor U-slot opens toward +X (0 deg) matching 09 flex slot
        m.add_arc_wedge(3.5, 7.0, 28.0, 332.0, 14.8, 14.8, 4.0, steps=18, cx=cx_r, cy=0.0)

    # Rotor Axial Mounting Spine Tab (z=0.0..38.0 mm, M3 at z=3.0 & z=35.0, bored horizontally along Y_hinge)
    # Maps to X_cradle = +/-90.0 (width 7.0 mm -> [+/-86.5, +/-93.5]), Z_cradle = 10.2..14.2 (clear on 08 z=10.0)
    x_sp_r = cx_r + side * 6.0  # cx_r - 6.0 (Left), cx_r + 6.0 (Right)
    for y_lo, y_hi, cy_loc in ((-19.2, 0.0, -3.0), (-38.0, -18.8, -35.0)):
        rtab_tris = m.build_bored_box_tris(
            x_sp_r - 3.5, y_lo, 10.3, x_sp_r + 3.5, y_hi, 14.3,
            cx=x_sp_r, cy=cy_loc, r_bore=1.7, segs=12, radial_rings=1,
        )
        m.add_triangles(transform_tris(rtab_tris, rx_deg=-90.0))

    # Rotor Radial Follower Arm along +ang_r = 90 - side*10 deg (maps to ang_0 = -90 + side*10 deg!)
    # Lower stem (y=5.5..32.0) stays strictly in the 07/08 gap (|x - cx_r| in [0.2, 2.3]) and bridges to Rotor Spine Tab
    # without encroaching M3 bore (|x - x_sp_r| >= 2.0); above z=11.0 mm (clear of M3 screw access at z=3.0),
    # a 45 deg chamfered saddle flares to hold R=21.5 & R=28.0 collars.
    if side < 0:
        m.add_box(cx_r - 2.3, 5.5, 0.0, cx_r - 0.2, 32.0, 16.5)
        m.add_box(cx_r - 4.0, 10.3, 0.2, cx_r - 2.0, 14.3, 16.3)
        r_fl0 = np.array([
            [cx_r - 2.2, 14.6, 10.0], [cx_r - 0.4, 14.6, 10.0],
            [cx_r - 0.4, 32.0, 10.0], [cx_r - 2.2, 32.0, 10.0],
        ], dtype=np.float64)
        r_fl1 = np.array([
            [cx_r - 8.5, 14.6, 16.2], [cx_r - 0.4, 14.6, 16.2],
            [cx_r - 0.4, 32.0, 16.2], [cx_r - 8.5, 32.0, 16.2],
        ], dtype=np.float64)
        r_fl2 = np.array([
            [cx_r - 8.5, 14.6, 16.4], [cx_r - 0.4, 14.6, 16.4],
            [cx_r - 0.4, 32.0, 16.4], [cx_r - 8.5, 32.0, 16.4],
        ], dtype=np.float64)
        m.add_lofted_rings([r_fl0, r_fl1, r_fl2])
    else:
        m.add_box(cx_r + 0.2, 5.5, 0.0, cx_r + 2.3, 32.0, 16.5)
        m.add_box(cx_r + 2.0, 10.3, 0.2, cx_r + 4.0, 14.3, 16.3)
        r_fl0 = np.array([
            [cx_r + 0.4, 14.6, 10.0], [cx_r + 2.2, 14.6, 10.0],
            [cx_r + 2.2, 32.0, 10.0], [cx_r + 0.4, 32.0, 10.0],
        ], dtype=np.float64)
        r_fl1 = np.array([
            [cx_r + 0.4, 14.6, 16.2], [cx_r + 8.5, 14.6, 16.2],
            [cx_r + 8.5, 32.0, 16.2], [cx_r + 0.4, 32.0, 16.2],
        ], dtype=np.float64)
        r_fl2 = np.array([
            [cx_r + 0.4, 14.6, 16.4], [cx_r + 8.5, 14.6, 16.4],
            [cx_r + 8.5, 32.0, 16.4], [cx_r + 0.4, 32.0, 16.4],
        ], dtype=np.float64)
        m.add_lofted_rings([r_fl0, r_fl1, r_fl2])

    ang_r = math.radians(-ang_0)  # +100 deg Left, +80 deg Right -> maps to ang_0 on X-flip
    for rad in (21.5, 28.0):
        m.add_annulus(2.1, 3.1, 16.2, 18.9, segs=14, cx=cx_r + rad * math.cos(ang_r), cy=rad * math.sin(ang_r))

    # Matching V-cheek micro-bezel stop on follower arm (ang_vc = +101.5 deg Left -> -101.5 deg assembled,
    # 0.4+ mm clear of Stator V-ridge at -94 deg and sweeps away for 15/25/180 deg with ZERO collision!)
    ang_vc = math.radians(90.0 - side * 11.5)
    ux_vc, uy_vc = math.cos(ang_vc), math.sin(ang_vc)
    tx_vc, ty_vc = -uy_vc, ux_vc
    r_in_c, r_out_c = 15.6, 18.2
    cheek_bot = np.array([
        [cx_r + r_in_c * ux_vc - 0.7 * tx_vc, r_in_c * uy_vc - 0.7 * ty_vc, 16.2],
        [cx_r + r_in_c * ux_vc + 0.7 * tx_vc, r_in_c * uy_vc + 0.7 * ty_vc, 16.2],
        [cx_r + r_out_c * ux_vc + 0.7 * tx_vc, r_out_c * uy_vc + 0.7 * ty_vc, 16.2],
        [cx_r + r_out_c * ux_vc - 0.7 * tx_vc, r_out_c * uy_vc - 0.7 * ty_vc, 16.2],
    ], dtype=np.float64)
    cheek_top = np.array([
        [cx_r + r_in_c * ux_vc - 0.7 * tx_vc, r_in_c * uy_vc - 0.7 * ty_vc, 18.8],
        [cx_r + r_in_c * ux_vc + 0.7 * tx_vc, r_in_c * uy_vc + 0.7 * ty_vc, 18.8],
        [cx_r + r_out_c * ux_vc + 0.7 * tx_vc, r_out_c * uy_vc + 0.7 * ty_vc, 18.8],
        [cx_r + r_out_c * ux_vc - 0.7 * tx_vc, r_out_c * uy_vc - 0.7 * ty_vc, 18.8],
    ], dtype=np.float64)
    m.add_lofted_rings([cheek_bot, cheek_top])
    return m


def build_10_wing_hinge_left() -> SolidMesh:
    return _build_wing_hinge(-1)


def build_11_wing_hinge_right() -> SolidMesh:
    return _build_wing_hinge(1)


# ==============================================================================
# PART 3 BUILDERS (12..13) — REAR COMPUTE BLADE & WEIGHTED FOLDING BASE SHELL
# ==============================================================================
def build_12_rear_compute_blade() -> SolidMesh:
    """1:1 Modular Rear Compute Blade Enclosure (116.0 x 94.0 x 36.0 mm) w/ Integrated Twist-Lock."""
    m = SolidMesh()

    # 1. Flat rear vented deck (z=0.0..3.8 mm) framing 6 real through-louver exhaust slots
    #    Outer border frames around x in [-34.0, +34.0], y in [-31.0, +31.0]:
    m.add_panel_box(-58.0, -47.0, 0.0, -34.0, 47.0, 3.8, seg_len=36.0)
    m.add_panel_box(34.0, -47.0, 0.0, 58.0, 47.0, 3.8, seg_len=36.0)
    m.add_panel_box(-34.2, -47.0, 0.0, 34.2, -31.0, 3.8, seg_len=36.0)
    m.add_panel_box(-34.2, 31.0, 0.0, 34.2, 47.0, 3.8, seg_len=36.0)
    #    5 intermediate solid louver slats leaving 6 open 4.5 mm vents across y in [-31, +31]:
    #    Slots at [-31.0,-26.5], [-19.5,-15.0], [-8.0,-3.5], [3.5,8.0], [15.0,19.5], [26.5,31.0]
    for ya, yb in ((-26.5, -19.5), (-15.0, -8.0), (-3.5, 3.5), (8.0, 15.0), (19.5, 26.5)):
        m.add_box(-34.2, ya, 0.0, 34.2, yb, 3.8)

    # 2. Perimeter structural walls (4.2 mm thick, z=3.4..22.0 mm) with real side I/O cutouts
    #    Bottom & Top walls (solid with rear thermal relief notches)
    m.add_panel_box(-58.0, -47.0, 3.4, 58.0, -42.8, 22.0, seg_len=36.0)
    m.add_panel_box(-58.0, 42.8, 3.4, 58.0, 47.0, 22.0, seg_len=36.0)

    #    Left wall (x=-58.0..-53.8) split around 44.0 x 12.0 mm HDMI/USB/Ethernet I/O bay (y=-22..+22, z=6.0..18.0)
    m.add_box(-58.0, -43.0, 3.4, -53.8, -22.0, 22.0)
    m.add_box(-58.0, 22.0, 3.4, -53.8, 43.0, 22.0)
    m.add_box(-58.0, -22.2, 3.4, -53.8, 22.2, 6.0)
    m.add_box(-58.0, -22.2, 18.0, -53.8, 22.2, 22.0)

    #    Right wall (x=+53.8..+58.0) split around 32.0 x 11.0 mm dual USB-C bay (y=-16..+16, z=6.0..17.0)
    m.add_box(53.8, -43.0, 3.4, 58.0, -16.0, 22.0)
    m.add_box(53.8, 16.0, 3.4, 58.0, 43.0, 22.0)
    m.add_box(53.8, -16.2, 3.4, 58.0, 16.2, 6.0)
    m.add_box(53.8, -16.2, 17.0, 58.0, 16.2, 22.0)

    # 3. 4x Internal M2.5 SBC mounting standoffs (canonical 58.0 x 49.0 mm pattern, z=3.5..10.5 mm)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            m.add_annulus(1.35, 3.25, 3.5, 10.5, segs=20, cx=sx * 29.0, cy=sy * 24.5)

    # 4. 4x Corner M3 enclosure lid bosses (x=+/-51.0, y=+/-40.0, z=3.5..22.0 mm)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            m.add_annulus(1.35, 3.8, 3.5, 22.0, segs=20, cx=sx * 51.0, cy=sy * 40.0)

    # 5. Structural front spider bridge (z=18.8..22.0 mm) anchoring Twist-Lock collar to outer walls
    #    while leaving 4 corner convective ventilation windows above the SBC cavity
    m.add_annulus(9.0, 36.0, 18.8, 22.0, segs=72)
    m.add_box(-54.2, -10.0, 18.8, -32.0, 10.0, 22.0)
    m.add_box(32.0, -10.0, 18.8, 54.2, 10.0, 22.0)
    m.add_box(-10.0, -43.2, 18.8, 10.0, -32.0, 22.0)
    m.add_box(-10.0, 32.0, 18.8, 10.0, 43.2, 22.0)

    # 6. Integrated 1:1 Biomimetic 3-Lead Twist-Lock Male Bayonet Collar (z=21.6..36.0 mm)
    #    Matches 01_twistlock_puck_male.stl & 02_twistlock_receiver_female.stl directly!
    m.add_annulus(9.0, 36.0, 21.6, 25.0, segs=108, r_out_fn=lambda t: 36.0 + 0.55 * math.cos(36.0 * t))
    m.add_annulus(9.0, 23.0, 24.6, 36.0, segs=72)
    for k in range(3):
        a0 = k * 120.0
        m.add_arc_wedge(22.2, 28.2, a0, a0 + 48.0, 30.4, 31.9, 3.2, steps=18, taper_radial=1.2)
    return m


def build_13_weighted_folding_base() -> SolidMesh:
    """1:2 Benchtop Weighted 75 Wh Folding Battery Base (168.0 x 126.0 x 26.0 mm) w/ 1:1 Mast Clevis."""
    m = SolidMesh()

    # 1. Flat structural floorplate (exact 168.0 x 126.0 mm mate to 07 Center OLED Cradle)
    m.add_panel_box(-84.0, -63.0, 0.0, 84.0, 63.0, 3.6, seg_len=42.0)

    # 2. Outer perimeter walls (5.0 mm thick, z=3.3..20.0 mm; slight overlaps prevent coincident edges)
    #    Left & Right flanks tucked between front/rear walls
    m.add_panel_box(-84.0, -58.4, 3.3, -79.0, 58.4, 19.9, seg_len=42.0)
    m.add_panel_box(79.0, -58.4, 3.3, 84.0, 58.4, 19.9, seg_len=42.0)
    #    Front wall split around central 40.0 mm open mast-nest exit (x in [-20.0, +20.0])
    m.add_panel_box(-84.0, 58.0, 3.3, -20.0, 63.0, 20.0, seg_len=36.0)
    m.add_panel_box(20.0, 58.0, 3.3, 84.0, 63.0, 20.0, seg_len=36.0)
    #    Rear wall (y=-63.0..-58.0): solid left + 90 deg upright mast stop + USB-C cutout on rear-right (x=54..70, z=6..15)
    m.add_panel_box(-84.0, -63.0, 3.3, 54.0, -58.0, 20.0, seg_len=42.0)
    m.add_box(70.0, -63.0, 3.3, 84.0, -58.0, 20.0)
    m.add_box(53.6, -62.9, 3.3, 70.4, -58.1, 6.0)
    m.add_box(53.6, -62.9, 15.0, 70.4, -58.1, 19.9)

    # 3. Twin longitudinal spine rails framing the 40.0 mm flush collapsed telescoping mast nest channel
    #    (x=-24.2..-20.0 and +20.0..+24.2, y=-44.5..+58.4, z=3.3..19.9 mm)
    m.add_panel_box(-24.2, -44.5, 3.3, -20.0, 58.4, 19.9, seg_len=36.0)
    m.add_panel_box(20.0, -44.5, 3.3, 24.2, 58.4, 19.9, seg_len=36.0)

    # 4. Twin raised rear mast-pivot clevis ears (y=-62.8..-44.0, z=3.4..26.0 mm)
    #    Bored coaxially along X at (y=-52.5, z=16.5) with d=5.4 mm for BOM 1x M5 x 35 mm hinge bolt!
    #    Under ry_deg=90.0: (x_loc, y_loc, z_loc) -> (z_loc, y_loc, -x_loc).
    for x0_ear, x1_ear in ((-24.1, -17.6), (17.6, 24.1)):
        ear_tris = m.build_bored_box_tris(
            -26.0, -62.8, x0_ear, -3.4, -44.0, x1_ear,
            cx=-16.5, cy=-52.5, r_bore=2.7, segs=24, radial_rings=1,
        )
        m.add_triangles(transform_tris(ear_tris, ry_deg=90.0))

    # 5. Twin symmetrical 75 Wh battery / counterweight bay cell-locator cross-ribs (z=3.4..7.5 mm)
    for sx in (-1.0, 1.0):
        rx0, rx1 = (-79.2, -24.0) if sx < 0 else (24.0, 79.2)
        for ry in (-20.0, 20.0):
            m.add_box(rx0, ry - 1.8, 3.4, rx1, ry + 1.8, 7.5)

    # 6. 6x M3 top-cover pilot bosses (4 outer corners + 2 front-spine bosses, d=2.7 mm, z=3.4..19.9 mm)
    for bx, by in (
        (-75.5, -54.5), (75.5, -54.5),
        (-75.5, 54.5), (75.5, 54.5),
        (-27.7, 54.5), (27.7, 54.5),
    ):
        m.add_annulus(1.35, 3.7, 3.4, 19.9, segs=18, cx=bx, cy=by)
    return m


# ==============================================================================
# FAST HIGH-DPI ISOMETRIC 3D CAD RENDERER (PURE NUMPY + PIL)
# ==============================================================================
def render_mesh_iso_tile(
    tris: np.ndarray,
    title: str,
    subtitle: str,
    base_rgb: tuple[int, int, int],
    w: int = 560,
    h: int = 430,
) -> Image.Image:
    im = Image.new("RGB", (w, h), (15, 22, 36))
    d = ImageDraw.Draw(im)

    pts = tris.reshape(-1, 3)
    center = 0.5 * (pts.min(axis=0) + pts.max(axis=0))
    t_c = tris - center
    span = float(np.max(np.linalg.norm(t_c.reshape(-1, 3), axis=1)))
    if span < 1e-6:
        span = 1.0

    az, el = math.radians(38.0), math.radians(28.0)
    Rz = np.array([[math.cos(az), -math.sin(az), 0.0], [math.sin(az), math.cos(az), 0.0], [0.0, 0.0, 1.0]])
    Rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(el), -math.sin(el)], [0.0, math.sin(el), math.cos(el)]])
    R = Rx @ Rz

    rot = np.einsum("nij,kj->nik", t_c, R)
    nvec = np.cross(rot[:, 1] - rot[:, 0], rot[:, 2] - rot[:, 0])
    nlen = np.linalg.norm(nvec, axis=1, keepdims=True)
    nhat = np.divide(nvec, np.where(nlen > 1e-12, nlen, 1.0))

    light1 = np.array([0.45, -0.55, 0.70])
    light1 /= np.linalg.norm(light1)
    light2 = np.array([-0.60, 0.30, 0.50])
    light2 /= np.linalg.norm(light2)
    diff = np.clip(nhat @ light1, 0.0, 1.0) * 0.72 + np.clip(nhat @ light2, 0.0, 1.0) * 0.25 + 0.24

    depth = rot[:, :, 1].mean(axis=1)
    order = np.argsort(-depth)

    scale = min(w * 0.40, (h - 76) * 0.42) / span
    cx_p, cy_p = w * 0.5, (h + 52) * 0.52

    br, bg, bb = base_rgb
    for idx in order:
        if nhat[idx, 1] > 0.15:
            continue
        tri = rot[idx]
        poly = [(cx_p + float(tri[k, 0]) * scale, cy_p - float(tri[k, 2]) * scale) for k in range(3)]
        sh = float(min(1.15, diff[idx]))
        col = (min(255, int(br * sh)), min(255, int(bg * sh)), min(255, int(bb * sh)))
        d.polygon(poly, fill=col)

    d.rounded_rectangle([6, 6, w - 7, h - 7], radius=10, outline=(46, 68, 98), width=2)
    f_t = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 14)
    f_s = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 11)
    d.text((16, 16), title[:46], fill=(242, 196, 92), font=f_t)
    d.text((16, 37), subtitle[:62], fill=(148, 172, 198), font=f_s)
    return im


def _build_assembly_snapshot_tris(mode: str = "open") -> list[tuple[np.ndarray, tuple[int, int, int]]]:
    """Compose multi-color 3D workstation assembly solids for preview tiles ('open' or 'closed')."""
    parts: list[tuple[np.ndarray, tuple[int, int, int]]] = []

    def box_tris(x0, y0, z0, x1, y1, z1) -> np.ndarray:
        sm = SolidMesh()
        sm.add_box(x0, y0, z0, x1, y1, z1)
        return sm.all_triangles()

    # 1. Weighted 75 Wh Folding Base Shell (168 x 126 x 20 mm)
    parts.append((box_tris(-84, -63, 0, 84, 63, 20), (76, 114, 152)))
    # Battery bay accents (twin counterweight packs)
    parts.append((box_tris(-76, -54, 18, -26, 54, 21), (45, 212, 191)))
    parts.append((box_tris(26, -54, 18, 76, 54, 21), (45, 212, 191)))

    if mode == "open":
        # 2. 3-Stage Telescoping Mast extended upright at rear (y=-52)
        parts.append((box_tris(-17, -60, 18, 17, -44, 72), (94, 218, 238)))
        parts.append((box_tris(-13, -58, 70, 13, -46, 122), (56, 189, 248)))
        parts.append((box_tris(-10, -56, 120, 10, -48, 168), (125, 211, 252)))

        # 3. Center OLED Chassis Cradle standing upright facing +Y (y=-42..-28, z=118..244)
        parts.append((box_tris(-84, -42, 118, 84, -30, 244), (56, 189, 248)))
        # Glowing center OLED screen
        parts.append((box_tris(-74, -29.8, 128, 74, -28.5, 234), (16, 185, 129)))
        # Top Pen-Clicker crown
        parts.append((box_tris(-11, -40, 244, 11, -30, 258), (243, 86, 112)))

        # 4. Left & Right Armored Wing Doors opened to 20 deg ergonomic cockpit wrap!
        wing_l = box_tris(-83, -6, -63, 0, 4, 63)
        oled_l = box_tris(-76, 4.2, -53, -6, 5.2, 53)
        wing_r = box_tris(0, -6, -63, 83, 4, 63)
        oled_r = box_tris(6, 4.2, -53, 76, 5.2, 53)
        parts.append((transform_tris(wing_l, rz_deg=-22.0, offset=(-84.0, -35.0, 181.0)), (52, 211, 153)))
        parts.append((transform_tris(oled_l, rz_deg=-22.0, offset=(-84.0, -35.0, 181.0)), (56, 189, 248)))
        parts.append((transform_tris(wing_r, rz_deg=22.0, offset=(84.0, -35.0, 181.0)), (243, 86, 112)))
        parts.append((transform_tris(oled_r, rz_deg=22.0, offset=(84.0, -35.0, 181.0)), (56, 189, 248)))

        # 5. Rear Compute Blade docked on Twist-Lock behind Center Cradle (y=-76..-44)
        parts.append((box_tris(-58, -74, 134, 58, -48, 228), (251, 146, 60)))
        parts.append((box_tris(-28, -48, 153, 28, -42, 209), (234, 179, 75)))
    else:
        # Closed Sub-Keyboard Armored Slab: Mast collapsed inside 40 mm nest, Cradle & Wings folded flat!
        parts.append((box_tris(-17, -56, 14, 17, 56, 22), (94, 218, 238)))
        # Center Cradle folded flat atop base (z=22..35)
        parts.append((box_tris(-84, -63, 22, 84, 63, 35), (56, 189, 248)))
        # Left & Right Armored Wing Doors folded 180 deg across top (z=35..46) with 1 mm center seam!
        parts.append((box_tris(-84, -63, 35, -0.8, 63, 46), (52, 211, 153)))
        parts.append((box_tris(0.8, -63, 35, 84, 63, 46), (243, 86, 112)))
        # Top armored typewriter-case ribs
        for ry in (-38, -14, 14, 38):
            parts.append((box_tris(-74, ry - 2.5, 46, -8, ry + 2.5, 49), (234, 179, 75)))
            parts.append((box_tris(8, ry - 2.5, 46, 74, ry + 2.5, 49), (234, 179, 75)))
        # Pen-Clicker crown recessed at top center seam
        parts.append((box_tris(-11, 56, 28, 11, 66, 42), (243, 86, 112)))
    return parts


def render_assembly_tile(
    mode: str,
    title: str,
    subtitle: str,
    w: int = 560,
    h: int = 430,
) -> Image.Image:
    """Render a multi-part color-coded 3D workstation assembly snapshot tile."""
    im = Image.new("RGB", (w, h), (15, 22, 36))
    d = ImageDraw.Draw(im)
    colored_parts = _build_assembly_snapshot_tris(mode)
    all_pts = np.concatenate([t.reshape(-1, 3) for t, _ in colored_parts], axis=0)
    center = 0.5 * (all_pts.min(axis=0) + all_pts.max(axis=0))
    span = max(1e-6, float(np.max(np.linalg.norm(all_pts - center, axis=1))))

    az = math.radians(32.0 if mode == "open" else 38.0)
    el = math.radians(22.0 if mode == "open" else 30.0)
    Rz = np.array([[math.cos(az), -math.sin(az), 0.0], [math.sin(az), math.cos(az), 0.0], [0.0, 0.0, 1.0]])
    Rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(el), -math.sin(el)], [0.0, math.sin(el), math.cos(el)]])
    R = Rx @ Rz

    light1 = np.array([0.45, -0.55, 0.70])
    light1 /= np.linalg.norm(light1)
    light2 = np.array([-0.60, 0.30, 0.50])
    light2 /= np.linalg.norm(light2)

    scale = min(w * 0.42, (h - 76) * 0.43) / span
    cx_p, cy_p = w * 0.5, (h + 52) * 0.52

    draw_list = []
    for tris, rgb in colored_parts:
        rot = np.einsum("nij,kj->nik", tris - center, R)
        nvec = np.cross(rot[:, 1] - rot[:, 0], rot[:, 2] - rot[:, 0])
        nlen = np.linalg.norm(nvec, axis=1, keepdims=True)
        nhat = np.divide(nvec, np.where(nlen > 1e-12, nlen, 1.0))
        diff = np.clip(nhat @ light1, 0.0, 1.0) * 0.72 + np.clip(nhat @ light2, 0.0, 1.0) * 0.25 + 0.26
        depth = rot[:, :, 1].mean(axis=1)
        br, bg, bb = rgb
        for idx in range(len(rot)):
            if nhat[idx, 1] > 0.15:
                continue
            tri = rot[idx]
            poly = [(cx_p + float(tri[k, 0]) * scale, cy_p - float(tri[k, 2]) * scale) for k in range(3)]
            sh = float(min(1.15, diff[idx]))
            col = (min(255, int(br * sh)), min(255, int(bg * sh)), min(255, int(bb * sh)))
            draw_list.append((float(depth[idx]), poly, col))

    draw_list.sort(key=lambda item: -item[0])
    for _, poly, col in draw_list:
        d.polygon(poly, fill=col)

    d.rounded_rectangle([6, 6, w - 7, h - 7], radius=10, outline=(56, 189, 248), width=2)
    f_t = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 14)
    f_s = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 11)
    d.text((16, 16), title[:46], fill=(56, 189, 248), font=f_t)
    d.text((16, 37), subtitle[:62], fill=(148, 172, 198), font=f_s)
    return im


def render_summary_tile(manifest: list[dict], w: int = 560, h: int = 430) -> Image.Image:
    """Slot 16 CAD Title Block / Scale & Full 13-Part Mating Legend Card."""
    im = Image.new("RGB", (w, h), (13, 20, 34))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([6, 6, w - 7, h - 7], radius=10, outline=(234, 179, 75), width=2)
    f_t = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 15)
    f_b = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 12)
    f_s = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 12)

    total_tris = sum(p["triangles"] for p in manifest)
    total_vol = sum(p["volume_cm3"] for p in manifest)
    all_ok = all(
        p["watertight"] and p["open_edges"] == 0 and p["non_manifold_edges"] == 0 and p["degenerate_tris"] == 0
        for p in manifest
    )

    d.text((18, 18), "16 · FULL WORKSTATION CAD TITLE BLOCK", fill=(242, 196, 92), font=f_t)
    d.line([(16, 46), (w - 17, 46)], fill=(46, 68, 98), width=1)

    lines = [
        ("KIT COVERAGE", "Part 1 (01-06) + Part 2 (07-11) + Part 3 (12-13)", (56, 189, 248)),
        ("CHASSIS SCALE", "1:2 Benchtop (168x126mm) | 1:1 Ref (328x252mm)", (226, 232, 240)),
        ("COMPUTE BLADE", "12: 116x94x36mm 1:1 Twist-Lock + 58x49 SBC Bay", (251, 146, 60)),
        ("BATTERY BASE", "13: 168x126x26mm 75Wh Bays + 40mm Nest + M5", (45, 212, 191)),
        ("TWIST-LOCK PAD", "82mm OD @ (0,0) · 83mm M4 PCD · 18mm Bore", (52, 211, 153)),
        ("PEN-CLICKER", "2x M3 @ 33mm + 30mm Standoffs + 18mm Channel", (243, 86, 112)),
        ("MAST YOKE", "20x17.6mm (XxZ) D-Flat (segs=64) + 3.6mm Pin", (94, 218, 238)),
        ("MAGNET DETENTS", "0/15/25 Hinge + 180 deg Bezel-Pair N52 (4x2mm)", (234, 179, 75)),
        ("MESH TOTALS", f"{len(manifest)} STLs · {total_tris:,} tris · {total_vol:.1f} cm3", (226, 232, 240)),
        ("WATERTIGHT CHECK", "PASS: 0 Open · 0 Non-Manifold · 0 Degenerate" if all_ok else "CHECK FAILED", (52, 211, 153)),
    ]
    f_v = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 11)
    y = 60
    for k, v, col in lines:
        d.text((18, y), f"{k:17s}:", fill=(148, 172, 198), font=f_b)
        d.text((158, y + 1), v[:48], fill=col, font=f_v)
        y += 33

    d.rounded_rectangle([16, h - 42, w - 17, h - 14], radius=6, fill=(21, 32, 54), outline=(46, 68, 98), width=1)
    d.text((26, h - 34), "Open viewer.html for 3D Spin & Fold Kinematics!", fill=(242, 196, 92), font=f_s)
    return im


# ==============================================================================
# INDEXED MESH ENCODING & RESPONSIVE INTERACTIVE 3D VIEWER
# ==============================================================================
def encode_indexed_mesh(all_t: np.ndarray, rgb: tuple[int, int, int]) -> dict:
    """Quantize & deduplicate vertices into compact {rgb, verts, faces} payload."""
    pts = all_t.reshape(-1, 3)
    center = 0.5 * (pts.min(axis=0) + pts.max(axis=0))
    span = max(1e-6, float(np.max(np.linalg.norm((pts - center), axis=1))))
    norm_t = (all_t - center) / span

    vmap: dict[tuple[int, int, int], int] = {}
    verts: list[float] = []
    faces: list[int] = []
    for tri in norm_t:
        for p in tri:
            key = (int(round(float(p[0]) * 1e4)), int(round(float(p[1]) * 1e4)), int(round(float(p[2]) * 1e4)))
            idx = vmap.get(key)
            if idx is None:
                idx = len(verts) // 3
                vmap[key] = idx
                verts.extend([round(float(p[0]), 4), round(float(p[1]), 4), round(float(p[2]), 4)])
            faces.append(idx)
    return {"rgb": list(rgb), "verts": verts, "faces": faces}


def write_interactive_viewer(manifest: list[dict], viewer_meshes: dict[str, dict]) -> Path:
    """Write a self-contained zero-CDN interactive 3D WebGL-free HTML5 Canvas CAD Viewer
    with single-part STL inspection (13 watertight parts) and live Assembly Kinematics."""
    html_path = KIT_DIR / "viewer.html"
    payload_json = json.dumps({"manifest": manifest, "meshes": viewer_meshes})
    html_text = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<link rel="icon" href="data:,"/>
<title>Zoe Workstation V2 — Interactive 3D CAD &amp; Kinematics Viewer</title>
<style>
  * {{ box-sizing:border-box; }}
  body {{ margin:0; min-height:100vh; display:flex; flex-direction:column; background:#0b1120; color:#e2e8f0; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }}
  header {{ background:#152036; border-bottom:2px solid #eab34b; padding:10px 18px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; }}
  .wrap {{ flex:1; min-height:0; display:grid; grid-template-columns: 350px 1fr; gap:14px; padding:14px; }}
  .side {{ background:#152036; border:1px solid #2b3d59; border-radius:8px; padding:10px; overflow-y:auto; max-height:calc(100vh - 96px); }}
  .group-hdr {{ font-size:11px; font-weight:bold; letter-spacing:0.06em; text-transform:uppercase; color:#eab34b; padding:6px 4px 6px; margin-top:4px; border-bottom:1px solid #2b3d59; margin-bottom:8px; }}
  .part-btn {{ width:100%; text-align:left; background:#0f172a; color:#e2e8f0; border:1px solid #2b3d59; border-radius:6px; padding:9px 10px; margin-bottom:7px; cursor:pointer; font-family:inherit; }}
  .part-btn:hover {{ border-color:#64748b; }}
  .part-btn.active {{ border-color:#38bdf8; background:#172a45; }}
  .part-btn small {{ display:block; color:#94a3b8; margin-top:4px; font-size:11px; }}
  .badge {{ display:inline-block; font-size:10px; padding:1px 6px; border-radius:4px; background:#1e293b; color:#38bdf8; border:1px solid #334155; margin-left:6px; }}
  .stage {{ background:#0e1626; border:1px solid #2b3d59; border-radius:8px; position:relative; display:flex; flex-direction:column; min-height:360px; }}
  .asm-hud {{ display:none; padding:10px 14px; border-bottom:1px solid #2b3d59; background:#121d32; gap:10px; align-items:center; flex-wrap:wrap; font-size:12px; }}
  .asm-hud.show {{ display:flex; }}
  .asm-hud input[type=range] {{ flex:1; min-width:150px; accent-color:#eab34b; cursor:pointer; }}
  .asm-btn {{ background:#1e293b; color:#e2e8f0; border:1px solid #334155; border-radius:4px; padding:4px 9px; cursor:pointer; font-family:inherit; font-size:11px; }}
  .asm-btn:hover {{ border-color:#eab34b; color:#eab34b; }}
  .asm-btn.active {{ background:#eab34b; color:#0b1120; border-color:#eab34b; font-weight:bold; }}
  .canvas-wrap {{ position:relative; flex:1; min-height:300px; }}
  canvas {{ position:absolute; inset:0; width:100%; height:100%; cursor:grab; display:block; touch-action:none; }}
  canvas:active {{ cursor:grabbing; }}
  .bar {{ padding:10px 14px; border-top:1px solid #2b3d59; display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between; font-size:12px; }}
  .bar-ctrls {{ display:flex; gap:8px; align-items:center; flex-wrap:wrap; }}
  button.ctrl {{ background:#38bdf8; color:#0b1120; border:none; border-radius:5px; padding:6px 12px; font-weight:bold; cursor:pointer; font-family:inherit; }}
  button.ctrl.gold {{ background:#eab34b; color:#0b1120; }}
  a.dl {{ color:#34d399; text-decoration:none; border:1px solid #34d399; padding:5px 10px; border-radius:5px; }}
  @media (max-width:900px) {{
    .wrap {{ grid-template-columns:1fr; flex:none; }}
    .stage {{ order:-1; min-height:380px; }}
    .canvas-wrap {{ min-height:300px; }}
    .side {{ max-height:280px; }}
  }}
</style>
</head>
<body>
<header>
  <div><strong>ZOE WORKSTATION V2 · 3D-PRINTABLE CAD HARDWARE KIT</strong> <span style="color:#94a3b8">(13 Watertight Binary .STL Parts + 8 Parametric .SCAD Sources)</span></div>
  <div style="color:#34d399;">Drag/Touch to Rotate · Scroll to Zoom · Live Fold Kinematics · 0 CDNs</div>
</header>
<div class="wrap">
  <aside class="side" id="partList"></aside>
  <main class="stage">
    <div class="asm-hud" id="asmHud">
      <strong style="color:#eab34b;">FOLD / TELESCOPE KINEMATICS:</strong>
      <input type="range" id="asmSlider" min="0" max="100" value="85" aria-label="Workstation Fold and Telescope Progress"/>
      <span id="asmPhaseLabel" style="color:#38bdf8;min-width:170px;">85% · Tri-Screen Open</span>
      <button type="button" class="asm-btn" id="btnPlayAsm">Play Cycle</button>
      <button type="button" class="asm-btn" data-pose="0">0% Slab</button>
      <button type="button" class="asm-btn" data-pose="52">52% Raised</button>
      <button type="button" class="asm-btn" data-pose="84">84% Pen-Click</button>
      <button type="button" class="asm-btn" data-pose="100">100% Docked</button>
    </div>
    <div class="canvas-wrap"><canvas id="cv"></canvas></div>
    <div class="bar">
      <div id="partInfo">Loading CAD kit...</div>
      <div class="bar-ctrls">
        <button class="ctrl gold" id="btnAsm">Assembly Kinematics</button>
        <button class="ctrl" id="btnWire">Toggle Wireframe</button>
        <button class="ctrl" id="btnReset">Reset View</button>
        <a id="dlLink" class="dl" href="#" download>Download .STL</a>
      </div>
    </div>
  </main>
</div>
<script>
const DATA = {payload_json};
const cv = document.getElementById('cv');
const ctx = cv.getContext('2d');
const DEFAULT_VIEW = {{ az: 0.68, el: 0.48, zoom: 1.0 }};
let curIdx = 0, az = DEFAULT_VIEW.az, el = DEFAULT_VIEW.el, zoom = DEFAULT_VIEW.zoom;
let wire = false, asmMode = false, asmPct = 85, asmPlaying = false, asmDir = 1;
let dragging = false, activePtr = null, lx = 0, ly = 0, rafPending = false;

function scheduleDraw() {{
  if (rafPending) return;
  rafPending = true;
  requestAnimationFrame(() => {{
    rafPending = false;
    draw();
  }});
}}

function renderList() {{
  const box = document.getElementById('partList');
  box.textContent = '';
  const groups = [
    {{ kit: 1, title: 'Part 1 · Core Mechanisms (01–06)' }},
    {{ kit: 2, title: 'Part 2 · Tri-Screen Clamshell Enclosure (07–11)' }},
    {{ kit: 3, title: 'Part 3 · Compute Blade & Folding Base (12–13)' }},
  ];
  for (const g of groups) {{
    const hdr = document.createElement('div');
    hdr.className = 'group-hdr';
    hdr.textContent = g.title;
    box.appendChild(hdr);
    DATA.manifest.forEach((p, i) => {{
      if ((p.kit_part || 1) !== g.kit) return;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'part-btn' + (!asmMode && i === curIdx ? ' active' : '');
      btn.addEventListener('click', () => selectPart(i));

      const strong = document.createElement('strong');
      strong.textContent = p.label;
      btn.appendChild(strong);

      if (p.scale_mode) {{
        const badge = document.createElement('span');
        badge.className = 'badge';
        badge.textContent = p.scale_mode.startsWith('1:2') ? '1:2 + 1:1 I/F' : '1:1';
        btn.appendChild(badge);
      }}

      const small = document.createElement('small');
      small.textContent = `${{p.dims_mm.join(' × ')}} mm · ${{p.triangles}} tris · ${{p.volume_cm3}} cm³ · Watertight ✓`;
      btn.appendChild(small);
      box.appendChild(btn);
    }});
  }}
}}

function updateAsmLabel() {{
  const lbl = document.getElementById('asmPhaseLabel');
  let stage = 'Closed Armored Slab';
  if (asmPct >= 86) stage = 'Blade Twist-Locked (45°)';
  else if (asmPct >= 58) stage = 'Pen-Click Tri-Screen Reveal';
  else if (asmPct >= 28) stage = '3-Stage Mast Telescoping';
  else if (asmPct >= 5) stage = 'Mast Unfolding (0°→90°)';
  lbl.textContent = `${{Math.round(asmPct)}}% · ${{stage}}`;
  if (asmMode) {{
    document.getElementById('partInfo').textContent =
      `ASSEMBLY KINEMATICS | ${{Math.round(asmPct)}}% (${{stage}}) | 13 Watertight STLs · 1:2 Benchtop + 1:1 Interfaces`;
  }}
}}

function setAsmMode(on) {{
  asmMode = !!on;
  if (!asmMode) asmPlaying = false;
  document.getElementById('asmHud').classList.toggle('show', asmMode);
  document.getElementById('btnAsm').textContent = asmMode ? 'Exit Kinematics' : 'Assembly Kinematics';
  document.getElementById('btnPlayAsm').textContent = asmPlaying ? 'Pause' : 'Play Cycle';
  renderList();
  if (asmMode) {{
    updateAsmLabel();
    draw();
  }} else {{
    selectPart(curIdx);
  }}
}}

function selectPart(i) {{
  asmMode = false;
  asmPlaying = false;
  document.getElementById('asmHud').classList.remove('show');
  document.getElementById('btnAsm').textContent = 'Assembly Kinematics';
  curIdx = i;
  renderList();
  const p = DATA.manifest[i];
  const deg = p.degenerate_tris ?? 0;
  document.getElementById('partInfo').textContent =
    `${{p.file}} | ${{p.dims_mm.join(' × ')}} mm | ${{p.triangles}} tris | open_edges=${{p.open_edges}} | degenerate_tris=${{deg}} | ${{p.scale_mode || '1:1'}}`;
  const a = document.getElementById('dlLink');
  a.href = 'stl/' + p.file;
  a.download = p.file;
  draw();
}}

function resize() {{
  const r = cv.getBoundingClientRect();
  cv.width = Math.max(300, Math.floor(r.width * devicePixelRatio));
  cv.height = Math.max(280, Math.floor(r.height * devicePixelRatio));
  draw();
}}
window.addEventListener('resize', resize);

cv.addEventListener('pointerdown', e => {{
  dragging = true;
  activePtr = e.pointerId;
  lx = e.clientX;
  ly = e.clientY;
  if (cv.setPointerCapture) cv.setPointerCapture(e.pointerId);
}});
window.addEventListener('pointerup', e => {{
  if (activePtr === e.pointerId || e.pointerId === undefined) {{
    dragging = false;
    activePtr = null;
  }}
}});
window.addEventListener('pointercancel', () => {{
  dragging = false;
  activePtr = null;
}});
window.addEventListener('pointermove', e => {{
  if (!dragging) return;
  az += (e.clientX - lx) * 0.01;
  el = Math.max(-1.45, Math.min(1.45, el + (e.clientY - ly) * 0.01));
  lx = e.clientX;
  ly = e.clientY;
  scheduleDraw();
}});
cv.addEventListener('wheel', e => {{
  e.preventDefault();
  zoom = Math.max(0.4, Math.min(3.0, zoom * (e.deltaY > 0 ? 0.92 : 1.08)));
  scheduleDraw();
}}, {{ passive: false }});

document.getElementById('btnAsm').addEventListener('click', () => setAsmMode(!asmMode));
document.getElementById('btnWire').addEventListener('click', () => {{ wire = !wire; draw(); }});
document.getElementById('btnReset').addEventListener('click', () => {{
  az = DEFAULT_VIEW.az;
  el = DEFAULT_VIEW.el;
  zoom = DEFAULT_VIEW.zoom;
  draw();
}});
document.getElementById('asmSlider').addEventListener('input', e => {{
  asmPct = Number(e.target.value);
  asmPlaying = false;
  document.getElementById('btnPlayAsm').textContent = 'Play Cycle';
  updateAsmLabel();
  scheduleDraw();
}});
document.getElementById('btnPlayAsm').addEventListener('click', () => {{
  if (!asmMode) setAsmMode(true);
  asmPlaying = !asmPlaying;
  document.getElementById('btnPlayAsm').textContent = asmPlaying ? 'Pause' : 'Play Cycle';
  if (asmPlaying) stepAnim();
}});
document.querySelectorAll('[data-pose]').forEach(btn => {{
  btn.addEventListener('click', () => {{
    asmPct = Number(btn.getAttribute('data-pose'));
    document.getElementById('asmSlider').value = String(asmPct);
    asmPlaying = false;
    document.getElementById('btnPlayAsm').textContent = 'Play Cycle';
    updateAsmLabel();
    draw();
  }});
}});

function stepAnim() {{
  if (!asmPlaying || !asmMode) return;
  asmPct += asmDir * 0.65;
  if (asmPct >= 100) {{ asmPct = 100; asmDir = -1; }}
  if (asmPct <= 0) {{ asmPct = 0; asmDir = 1; }}
  document.getElementById('asmSlider').value = String(Math.round(asmPct));
  updateAsmLabel();
  draw();
  requestAnimationFrame(stepAnim);
}}

// --- Kinematic Assembly Rig Builder (Real-mm Workstation Proportions) ---
function pushBox(trisOut, x0, y0, z0, x1, y1, z1, rgb, xform) {{
  const v = [
    [x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0],
    [x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1],
  ].map(p => xform ? xform(p) : p);
  const f = [
    [0,2,1],[0,3,2],[4,5,6],[4,6,7],
    [0,1,5],[0,5,4],[2,3,7],[2,7,6],
    [1,2,6],[1,6,5],[3,0,4],[3,4,7],
  ];
  for (const [a,b,c] of f) trisOut.push([v[a], v[b], v[c], rgb]);
}}

function rotX(p, rad) {{
  const c = Math.cos(rad), s = Math.sin(rad);
  return [p[0], p[1]*c - p[2]*s, p[1]*s + p[2]*c];
}}
function rotZ(p, rad) {{
  const c = Math.cos(rad), s = Math.sin(rad);
  return [p[0]*c - p[1]*s, p[0]*s + p[1]*c, p[2]];
}}
function rotY(p, rad) {{
  const c = Math.cos(rad), s = Math.sin(rad);
  return [p[0]*c + p[2]*s, p[1], -p[0]*s + p[2]*c];
}}

function buildAssemblyTris(pct) {{
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const smooth = t => t * t * (3 - 2 * t);
  const tUnfold = smooth(clamp(pct / 28, 0, 1));          // 0..28%: mast tilts upright
  const tLift   = smooth(clamp((pct - 28) / 30, 0, 1));   // 28..58%: 3-stage telescope lift
  const tWings  = smooth(clamp((pct - 58) / 26, 0, 1));   // 58..84%: pen-click wing reveal
  const tBlade  = smooth(clamp((pct - 84) / 16, 0, 1));   // 84..100%: blade 45° twist-lock dock

  const out = [];
  // 1. Weighted 75 Wh Folding Base Shell (Part 13)
  pushBox(out, -84, -63, 0, 84, 63, 20, [76, 114, 152]);
  pushBox(out, -76, -54, 18, -26, 54, 21, [45, 212, 191]);
  pushBox(out, 26, -54, 18, 76, 54, 21, [45, 212, 191]);
  // Rear M5 mast clevis ears
  pushBox(out, -24, -63, 20, -18, -44, 26, [100, 140, 180]);
  pushBox(out, 18, -63, 20, 24, -44, 26, [100, 140, 180]);

  // 2. Mast pivot frame at (0, -52.5, 18): angle 0 deg = lying forward (+Y), 90 deg = upright (+Z)
  const mastAng = tUnfold * (Math.PI / 2);
  const mastXform = p => {{
    // Local mast points along +Y when flat (angle=0), rotating +X lifts +Y toward +Z!
    const r = rotX(p, mastAng);
    return [r[0], r[1] - 52.5, r[2] + 18];
  }};
  const ext2 = tLift * 54;
  const ext3 = tLift * 102;
  pushBox(out, -16, 0, -7, 16, 68, 7, [94, 218, 238], mastXform);
  pushBox(out, -12.5, 10 + ext2 * 0.5, -5.5, 12.5, 68 + ext2, 5.5, [56, 189, 248], mastXform);
  pushBox(out, -9.5, 16 + ext3 * 0.5, -4.2, 9.5, 68 + ext3, 4.2, [125, 211, 252], mastXform);

  // 3. Center OLED Chassis Cradle (Part 07) anchored to Stage-3 tip
  //    When flat (tUnfold=0), sits flat at z=24..36 centered over base; when upright, vertical facing +Y!
  const cradleTilt = (1 - tUnfold) * (-Math.PI / 2);
  const cradleY = (1 - tUnfold) * 0 + tUnfold * (-36);
  const cradleZ = (1 - tUnfold) * 28 + tUnfold * (126 + ext3 * 0.85);
  const cradleXform = p => {{
    const r = rotX(p, cradleTilt);
    return [r[0], r[1] + cradleY, r[2] + cradleZ];
  }};
  pushBox(out, -84, -6, -63, 84, 6, 63, [56, 189, 248], cradleXform);
  // Glowing center OLED panel
  pushBox(out, -73, 5.8, -51, 73, 7.2, 51, [16, 185, 129], cradleXform);
  // Top Pen-Clicker barrel & red crown (Parts 03-05)
  pushBox(out, -11, -5, 63, 11, 5, 75, [243, 86, 112], cradleXform);
  // Female Twist-Lock dock ring on rear of cradle (Part 02)
  pushBox(out, -28, -12, -28, 28, -6, 28, [234, 179, 75], cradleXform);

  // 4. Left & Right Armored Wing Doors (Parts 08 & 09) swinging from 180 deg closed -> 22 deg ergonomic wrap!
  const foldDeg = 178 - tWings * 156;  // 178 deg closed over front OLED -> 22 deg ergonomic cockpit
  const foldRad = foldDeg * Math.PI / 180;

  const leftWingXform = p => {{
    // Pivot around (-84, +6, 0) in cradle frame; closed swings forward (+Y) and across (+X)
    const r = rotZ(p, -foldRad);
    return cradleXform([r[0] - 84, r[1] + 6, r[2]]);
  }};
  pushBox(out, -83, -10, -63, 0, 0, 63, [52, 211, 153], leftWingXform);
  pushBox(out, -75, 0.2, -51, -7, 1.4, 51, [56, 189, 248], leftWingXform);

  const rightWingXform = p => {{
    const r = rotZ(p, foldRad);
    return cradleXform([r[0] + 84, r[1] + 6, r[2]]);
  }};
  pushBox(out, 0, -10, -63, 83, 0, 63, [243, 86, 112], rightWingXform);
  pushBox(out, 7, 0.2, -51, 75, 1.4, 51, [56, 189, 248], rightWingXform);

  // 5. Modular Rear Compute Blade (Part 12) sliding in & twisting 45 deg into rear Twist-Lock!
  if (pct > 62) {{
    const bladeSlide = (1 - tBlade) * 44;
    const bladeTwist = (1 - tBlade) * (Math.PI / 4);
    const bladeXform = p => {{
      const tw = rotY(p, bladeTwist);
      return cradleXform([tw[0], tw[1] - 24 - bladeSlide, tw[2]]);
    }};
    pushBox(out, -58, -14, -47, 58, 10, 47, [251, 146, 60], bladeXform);
    pushBox(out, -24, 10, -24, 24, 16, 24, [234, 179, 75], bladeXform);
  }}
  return out;
}}

function drawAssembly() {{
  const w = cv.width, h = cv.height;
  ctx.fillStyle = '#0e1626';
  ctx.fillRect(0, 0, w, h);
  const tris = buildAssemblyTris(asmPct);
  const caz = Math.cos(az), saz = Math.sin(az), cel = Math.cos(el), sel = Math.sin(el);
  const scale = Math.min(w, h) * 0.0020 * zoom;
  const cx = w * 0.5, cy = h * 0.64;
  const zOff = 95;

  const projected = [];
  for (let i = 0; i < tris.length; i++) {{
    const [p0, p1, p2, rgb] = tris[i];
    const pts = [p0, p1, p2].map(p => {{
      const x0 = p[0], y0 = p[1], z0 = p[2] - zOff;
      const rx = x0 * caz - y0 * saz;
      const ry = x0 * saz + y0 * caz;
      const ry2 = ry * cel - z0 * sel;
      const rz2 = ry * sel + z0 * cel;
      return [rx, ry2, rz2, cx + rx * scale, cy - rz2 * scale];
    }});
    const ax = pts[1][0] - pts[0][0], ay = pts[1][1] - pts[0][1], azv = pts[1][2] - pts[0][2];
    const bx = pts[2][0] - pts[0][0], by = pts[2][1] - pts[0][1], bzv = pts[2][2] - pts[0][2];
    let nx = ay * bzv - azv * by, ny = azv * bx - ax * bzv, nz = ax * by - ay * bx;
    const nl = Math.hypot(nx, ny, nz) || 1;
    nx /= nl; ny /= nl; nz /= nl;
    if (!wire && ny > 0.15) continue;
    const depth = pts[0][1] + pts[1][1] + pts[2][1];
    const lum = Math.min(1.15, Math.max(0.26, (nx * 0.45 - ny * 0.55 + nz * 0.70) * 0.72 + 0.34));
    projected.push([depth, pts, rgb, lum]);
  }}

  projected.sort((a, b) => b[0] - a[0]);
  for (let i = 0; i < projected.length; i++) {{
    const [, pts, rgb, lum] = projected[i];
    ctx.beginPath();
    ctx.moveTo(pts[0][3], pts[0][4]);
    ctx.lineTo(pts[1][3], pts[1][4]);
    ctx.lineTo(pts[2][3], pts[2][4]);
    ctx.closePath();
    if (wire) {{
      ctx.strokeStyle = `rgb(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}})`;
      ctx.lineWidth = 1;
      ctx.stroke();
    }} else {{
      ctx.fillStyle = `rgb(${{Math.min(255, Math.round(rgb[0] * lum))}},${{Math.min(255, Math.round(rgb[1] * lum))}},${{Math.min(255, Math.round(rgb[2] * lum))}})`;
      ctx.fill();
    }}
  }}
}}

function draw() {{
  if (asmMode) {{ drawAssembly(); return; }}
  const w = cv.width, h = cv.height;
  ctx.fillStyle = '#0e1626';
  ctx.fillRect(0, 0, w, h);
  const meta = DATA.manifest[curIdx];
  const m = DATA.meshes[meta.file];
  if (!m) return;
  const verts = m.verts, faces = m.faces, rgb = m.rgb;
  const caz = Math.cos(az), saz = Math.sin(az), cel = Math.cos(el), sel = Math.sin(el);
  const scale = Math.min(w, h) * 0.36 * zoom;
  const cx = w * 0.5, cy = h * 0.52;

  const nVerts = verts.length / 3;
  const tx = new Float32Array(nVerts);
  const ty = new Float32Array(nVerts);
  const tz = new Float32Array(nVerts);
  const sx = new Float32Array(nVerts);
  const sy = new Float32Array(nVerts);

  for (let i = 0; i < nVerts; i++) {{
    const x0 = verts[i * 3], y0 = verts[i * 3 + 1], z0 = verts[i * 3 + 2];
    const rx = x0 * caz - y0 * saz;
    const ry = x0 * saz + y0 * caz;
    const rz = z0;
    const ry2 = ry * cel - rz * sel;
    const rz2 = ry * sel + rz * cel;
    tx[i] = rx; ty[i] = ry2; tz[i] = rz2;
    sx[i] = cx + rx * scale;
    sy[i] = cy - rz2 * scale;
  }}

  const projected = [];
  for (let i = 0; i < faces.length; i += 3) {{
    const i0 = faces[i], i1 = faces[i + 1], i2 = faces[i + 2];
    const ax = tx[i1] - tx[i0], ay = ty[i1] - ty[i0], azv = tz[i1] - tz[i0];
    const bx = tx[i2] - tx[i0], by = ty[i2] - ty[i0], bzv = tz[i2] - tz[i0];
    let nx = ay * bzv - azv * by, ny = azv * bx - ax * bzv, nz = ax * by - ay * bx;
    const nl = Math.hypot(nx, ny, nz) || 1;
    nx /= nl; ny /= nl; nz /= nl;
    if (!wire && ny > 0.15) continue;
    const depth = ty[i0] + ty[i1] + ty[i2];
    const lum = Math.min(1.15, Math.max(0.24, (nx * 0.45 - ny * 0.55 + nz * 0.70) * 0.75 + 0.32));
    projected.push([depth, i0, i1, i2, lum]);
  }}

  projected.sort((a, b) => b[0] - a[0]);
  for (let i = 0; i < projected.length; i++) {{
    const [, i0, i1, i2, lum] = projected[i];
    ctx.beginPath();
    ctx.moveTo(sx[i0], sy[i0]);
    ctx.lineTo(sx[i1], sy[i1]);
    ctx.lineTo(sx[i2], sy[i2]);
    ctx.closePath();
    if (wire) {{
      ctx.strokeStyle = `rgb(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}})`;
      ctx.lineWidth = 1;
      ctx.stroke();
    }} else {{
      ctx.fillStyle = `rgb(${{Math.min(255, Math.round(rgb[0] * lum))}},${{Math.min(255, Math.round(rgb[1] * lum))}},${{Math.min(255, Math.round(rgb[2] * lum))}})`;
      ctx.fill();
    }}
  }}
}}

renderList();
selectPart(0);
resize();
</script>
</body>
</html>"""
    html_path.write_text(html_text, encoding="utf-8")
    return html_path


# ==============================================================================
# MAIN PIPELINE — GENERATE ALL 13 STLs, MANIFEST, PREVIEW, GUIDE & VIEWER
# ==============================================================================
def main() -> None:
    specs = [
        {
            "part_id": "01",
            "kit_part": 1,
            "kit_group": "Part 1 · Core Mechanisms",
            "file": "01_twistlock_puck_male.stl",
            "label": "01 · Biomimetic Twist-Lock (Male Puck)",
            "rgb": (52, 211, 153),
            "builder": build_01_twistlock_male,
            "scad_source": "01_biomimetic_twistlock.scad",
            "scale_mode": "1:1 functional",
            "reference_1_to_1_dims_mm": [73.1, 73.1, 17.0],
            "mating_notes": "72 mm OD bayonet flange + 3 helical lugs; 18 mm coaxial bore.",
        },
        {
            "part_id": "02",
            "kit_part": 1,
            "kit_group": "Part 1 · Core Mechanisms",
            "file": "02_twistlock_receiver_female.stl",
            "label": "02 · Biomimetic Twist-Lock (Female Dock)",
            "rgb": (56, 189, 248),
            "builder": build_02_twistlock_female,
            "scad_source": "01_biomimetic_twistlock.scad",
            "scale_mode": "1:1 functional",
            "reference_1_to_1_dims_mm": [82.0, 82.0, 14.5],
            "mating_notes": "82 mm OD receiver; 4x M4 ear bosses at 83.0 mm STL PCD (r=41.5 mm @ 45 deg).",
        },
        {
            "part_id": "03",
            "kit_part": 1,
            "kit_group": "Part 1 · Core Mechanisms",
            "file": "03_penclicker_barrel.stl",
            "label": "03 · Pen-Clicker Slotted Barrel",
            "rgb": (243, 86, 112),
            "builder": build_03_penclicker_barrel,
            "scad_source": "02_penclicker_thrust_cam.scad",
            "scale_mode": "1:1 functional",
            "reference_1_to_1_dims_mm": [42.0, 24.0, 56.0],
            "mating_notes": "24 mm OD; 2x M3 ears at x=+/-16.5 mm (33.0 mm span); 8.4 mm bottom latch-rod bore.",
        },
        {
            "part_id": "04",
            "kit_part": 1,
            "kit_group": "Part 1 · Core Mechanisms",
            "file": "04_penclicker_plunger_crown.stl",
            "label": "04 · Pen-Clicker Plunger Crown",
            "rgb": (234, 179, 75),
            "builder": build_04_penclicker_plunger,
            "scad_source": "02_penclicker_thrust_cam.scad",
            "scale_mode": "1:1 functional",
            "reference_1_to_1_dims_mm": [19.8, 19.8, 26.45],
            "mating_notes": "4-tooth 45 deg sawtooth driver riding deep barrel flutes.",
        },
        {
            "part_id": "05",
            "kit_part": 1,
            "kit_group": "Part 1 · Core Mechanisms",
            "file": "05_penclicker_indexing_rotor.stl",
            "label": "05 · Pen-Clicker Indexing Rotor Cam",
            "rgb": (192, 132, 252),
            "builder": build_05_penclicker_rotor,
            "scad_source": "02_penclicker_thrust_cam.scad",
            "scale_mode": "1:1 functional",
            "reference_1_to_1_dims_mm": [19.7, 19.7, 35.6],
            "mating_notes": "45 deg/click indexing cam; 7.4 mm stem rides inside return spring.",
        },
        {
            "part_id": "06",
            "kit_part": 1,
            "kit_group": "Part 1 · Core Mechanisms",
            "file": "06_telescoping_mast_and_base.stl",
            "label": "06 · 3-Stage Telescoping Mast & Base Nest",
            "rgb": (94, 218, 238),
            "builder": build_06_telescoping_stand_coupon,
            "scad_source": "03_telescoping_stand_v0.scad",
            "scale_mode": "1:1 functional",
            "reference_1_to_1_dims_mm": [140.0, 143.8, 72.0],
            "mating_notes": "Stage-3 D-flat tube 19.6 mm OD / 17.2 mm flat-to-flat; 40 mm base nest channel.",
        },
        {
            "part_id": "07",
            "kit_part": 2,
            "kit_group": "Part 2 · Tri-Screen Clamshell Enclosure",
            "file": "07_center_oled_chassis_cradle.stl",
            "label": "07 · Center OLED Chassis Cradle",
            "rgb": (56, 189, 248),
            "builder": build_07_center_oled_cradle,
            "scad_source": "04_center_oled_cradle.scad",
            "scale_mode": "1:2 benchtop envelope / 1:1 interfaces",
            "reference_1_to_1_dims_mm": [328.0, 252.0, 31.1],
            "mating_notes": "82 mm scalloped Twist-Lock pad centered at (0,0) (83 mm M4 PCD through-bores, clears 03 by 2.0 mm & Mast yoke by 1.5 mm), 33 mm Pen-Clicker M3 (open d=6.0 mm counterbore z=0..2.2 + d=3.4 mm bore z=2.2..22.8; 2x M3x30 mm F-F standoffs + 2x M3x25 mm bottom ISO 7380 button-head/DIN 7984 low-profile SHCS + 2x M3x12 mm top screws, 03 at z_off=10.8 mm) + 42.8 mm ear clearance + 18 mm latch pass-through (<=10.5 mm), 20x17.6 mm (XxZ) D-flat mast yoke (depth=20.5 mm, y=-63..-42.5, segs=64, mid-band x=+/-10.0) + X cross-pin, 32 mm M3 d=2.7 mm pilot hinge cleats (z=7.0..14.5 for 4x M3x12 mm SHCS, zero -Z protrusion) + barrel relief, 2x 4.2x2.3 mm bezel N52 pockets at (+/-79.5, +28.0) for 180 deg closed retention.",
        },
        {
            "part_id": "08",
            "kit_part": 2,
            "kit_group": "Part 2 · Tri-Screen Clamshell Enclosure",
            "file": "08_armored_wing_door_left.stl",
            "label": "08 · Armored Wing Door (Left)",
            "rgb": (52, 211, 153),
            "builder": build_08_armored_wing_door_left,
            "scad_source": "05_armored_wing_doors.scad",
            "scale_mode": "1:2 benchtop envelope / 1:1 interfaces",
            "reference_1_to_1_dims_mm": [163.0, 252.0, 11.4],
            "mating_notes": "83x126x11.4 mm (1.0 mm center seam allowance); OPEN +X (+41.5) hinge edge with 32 mm d=2.7 mm pilot M3 hinge tabs (z=6.8..10.0 for 4x M3x6 mm DIN 7984 low-profile SHCS or ISO 7380 button-head, inner rim <=33.7 mm clear of M3) & 4.2x2.3 mm alignment magnet at (+37.0, +28.0) pairing with 07 (-79.5, +28.0) at 180 deg; -X (-36.9, +58.5) top-inner latch catch folds rigidly (det=+1) onto 07 [-84, -1].",
        },
        {
            "part_id": "09",
            "kit_part": 2,
            "kit_group": "Part 2 · Tri-Screen Clamshell Enclosure",
            "file": "09_armored_wing_door_right.stl",
            "label": "09 · Armored Wing Door (Right)",
            "rgb": (243, 86, 112),
            "builder": build_09_armored_wing_door_right,
            "scad_source": "05_armored_wing_doors.scad",
            "scale_mode": "1:2 benchtop envelope / 1:1 interfaces",
            "reference_1_to_1_dims_mm": [163.0, 252.0, 11.4],
            "mating_notes": "Mirror twin of Left Wing Door; OPEN -X (-41.5) hinge edge with 32 mm d=2.7 mm pilot M3 hinge tabs (z=6.8..10.0 for 4x M3x6 mm DIN 7984 low-profile SHCS or ISO 7380 button-head, inner rim >=-33.7 mm clear of M3) & 4.2x2.3 mm alignment magnet at (-37.0, +28.0) pairing with 07 (+79.5, +28.0) at 180 deg; +X (+36.9, +58.5) top-inner latch catch folds rigidly (det=+1) onto 07 [+1, +84].",
        },
        {
            "part_id": "10",
            "kit_part": 2,
            "kit_group": "Part 2 · Tri-Screen Clamshell Enclosure",
            "file": "10_wing_hinge_15_25_detent_left.stl",
            "label": "10 · 15/25° Magnetic Detent Hinge (Left)",
            "rgb": (234, 179, 75),
            "builder": build_10_wing_hinge_left,
            "scad_source": "06_magnetic_detent_wing_hinges.scad",
            "scale_mode": "1:1 functional",
            "reference_1_to_1_dims_mm": [85.57, 64.0, 38.0],
            "mating_notes": "Coaxial Z-split hinge (0..18.8 stator / 19.2..38.0 flipped rotor, 38.0 mm axial Z_hinge=Y_cradle), 7.0 mm ID hollow flex barrel, 0/15/25 deg rear dual-track opposing N52 seats (0.3 mm gap), zero -Z_c sweep protrusion (continuous 0..180 deg fold; 180 deg bezel N52 lock on 07+08), V-ridge/V-cheek stop, 32 mm d=3.4 mm clearance M3 spine tabs (4x M3x12 mm SHCS Stator->07, 4x M3x6 mm DIN 7984 low-profile SHCS or ISO 7380 button-head Rotor->08, zero -Z nuts).",
        },
        {
            "part_id": "11",
            "kit_part": 2,
            "kit_group": "Part 2 · Tri-Screen Clamshell Enclosure",
            "file": "11_wing_hinge_15_25_detent_right.stl",
            "label": "11 · 15/25° Magnetic Detent Hinge (Right)",
            "rgb": (192, 132, 252),
            "builder": build_11_wing_hinge_right,
            "scad_source": "06_magnetic_detent_wing_hinges.scad",
            "scale_mode": "1:1 functional",
            "reference_1_to_1_dims_mm": [85.57, 64.0, 38.0],
            "mating_notes": "Mirror twin of Left Hinge (38.0 mm axial Z_hinge=Y_cradle); coaxial Z-split 7.0 mm ID flex barrel, 0/15/25 deg rear dual-track opposing N52 seats (0.3 mm gap), zero -Z_c sweep protrusion (continuous 0..180 deg fold; 180 deg bezel N52 lock on 07+09), V-ridge/V-cheek alignment stop, 32 mm d=3.4 mm clearance M3 spine tabs (4x M3x12 mm SHCS Stator->07, 4x M3x6 mm DIN 7984 low-profile SHCS or ISO 7380 button-head Rotor->09, zero -Z nuts).",
        },
        {
            "part_id": "12",
            "kit_part": 3,
            "kit_group": "Part 3 · Compute Blade & Folding Base",
            "file": "12_rear_compute_blade_enclosure.stl",
            "label": "12 · Rear Compute Blade Enclosure",
            "rgb": (251, 146, 60),
            "builder": build_12_rear_compute_blade,
            "scad_source": "07_rear_compute_blade.scad",
            "scale_mode": "1:1 functional",
            "reference_1_to_1_dims_mm": [116.0, 94.0, 36.0],
            "mating_notes": "116x94x36 mm modular rear SBC blade with integrated 1:1 3-lead 72 mm Biomimetic Twist-Lock bayonet boss (mates 02 & 07 directly via 45 deg twist), 18 mm coaxial pass-through bore, 4x M2.5 SBC standoffs (58x49 mm Pi/CM5 pattern), 6x rear exhaust louvers, and dual side USB-C / HDMI / Ethernet I/O bays.",
        },
        {
            "part_id": "13",
            "kit_part": 3,
            "kit_group": "Part 3 · Compute Blade & Folding Base",
            "file": "13_weighted_folding_base_shell.stl",
            "label": "13 · Weighted 75 Wh Folding Base Shell",
            "rgb": (45, 212, 191),
            "builder": build_13_weighted_folding_base,
            "scad_source": "08_folding_battery_base.scad",
            "scale_mode": "1:2 benchtop envelope / 1:1 interfaces",
            "reference_1_to_1_dims_mm": [328.0, 252.0, 26.0],
            "mating_notes": "168x126x26 mm exact footprint mate to 07 Center OLED Cradle (328x252 mm 1:1 ref) forming a flush sub-keyboard armored slab when closed; central 40 mm flush telescoping mast nest channel (mates 06), twin raised rear mast-pivot clevis ears with coaxial X-axis d=5.4 mm M5 hinge bore @ (y=-52.5, z=16.5) + 90 deg upright stop, twin 54x112 mm 75 Wh battery/counterweight bays, USB-C charge cutout, and 6x M3 cover bosses.",
        },
    ]

    manifest = []
    tiles = []
    viewer_meshes = {}

    for spec in specs:
        mesh = spec["builder"]()
        out_stl = STL_DIR / spec["file"]
        rep = mesh.verify_and_write_stl(out_stl, f"Zoe Workstation V2 - {spec['label']}")
        rep.update({
            "label": spec["label"],
            "part_id": spec["part_id"],
            "kit_part": spec["kit_part"],
            "kit_group": spec["kit_group"],
            "scad_source": spec["scad_source"],
            "scale_mode": spec["scale_mode"],
            "reference_1_to_1_dims_mm": spec["reference_1_to_1_dims_mm"],
            "mating_notes": spec["mating_notes"],
        })
        manifest.append(rep)
        print(
            f"  OK {spec['file']:38s} dims={rep['dims_mm']} mm  "
            f"tris={rep['triangles']:5d}  vol={rep['volume_cm3']:6.2f} cm3  "
            f"open={rep['open_edges']}  nm={rep['non_manifold_edges']}  deg={rep['degenerate_tris']}"
        )

        all_t = mesh.all_triangles()
        sub_txt = f"{rep['dims_mm'][0]:.1f}x{rep['dims_mm'][1]:.1f}x{rep['dims_mm'][2]:.1f} mm · {rep['triangles']} tris · Watertight"
        tiles.append(render_mesh_iso_tile(all_t, spec["label"], sub_txt, spec["rgb"]))
        viewer_meshes[spec["file"]] = encode_indexed_mesh(all_t, spec["rgb"])

    # Slot 14: Open Tri-Screen Panorama Assembly Render
    tiles.append(
        render_assembly_tile(
            "open",
            "14 · ASSEMBLED: TRI-SCREEN PANORAMA",
            "Base 13 + Mast 06 + Cradle 07 + Wings 08/09 + Blade 12",
        )
    )
    # Slot 15: Closed Sub-Keyboard Armored Slab Assembly Render
    tiles.append(
        render_assembly_tile(
            "closed",
            "15 · ASSEMBLED: ARMORED TRAVEL SLAB",
            "180 deg Clamshell Lock + Collapsed Mast in 40mm Base Nest",
        )
    )
    # Slot 16: Full Engineering Title Block
    tiles.append(render_summary_tile(manifest))

    # Assemble 4x4 High-DPI CAD Engineering Preview Sheet (2280 x 1806 px)
    sheet = Image.new("RGB", (560 * 4 + 40, 430 * 4 + 86), (10, 15, 25))
    dr = ImageDraw.Draw(sheet)
    f_hdr = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 21)
    dr.text(
        (16, 14),
        "ZOE WORKSTATION V2 · COMPLETE 3D-PRINTABLE CAD KIT (13 WATERTIGHT .STL PARTS · PARTS 1, 2 & 3 + KINEMATICS)",
        fill=(242, 196, 92),
        font=f_hdr,
    )
    for idx, tile in enumerate(tiles):
        sheet.paste(tile, (8 + (idx % 4) * 568, 54 + (idx // 4) * 438))
    preview_path = KIT_DIR / "cad_kit_preview.png"
    sheet.save(preview_path, optimize=True)

    # Write manifest.json, viewer.html, and PRINT_GUIDE.txt
    (KIT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    write_interactive_viewer(manifest, viewer_meshes)

    guide = [
        "================================================================================",
        "  ZOE WORKSTATION V2 — COMPLETE 3D-PRINTABLE HARDWARE KIT (PARTS 1 + 2 + 3)",
        "  13 Watertight Binary .STL Parts · 8 Parametric .SCAD Files · Kinematics 3D Viewer",
        "================================================================================",
        "",
        "SCALE & BUILD-PLATE ARCHITECTURE (1:2 BENCHTOP ENVELOPE + 1:1 INTERFACES)",
        "--------------------------------------------------------------------------------",
        "  Part 1 (01-06)      : 1:1 full mechanical functional scale.",
        "  Part 2 Hinges (10-11): 1:1 functional scale (7.0 mm ID flex barrel; 4x2 mm N52).",
        "  Part 3 Blade  (12)  : 1:1 functional scale (116 x 94 x 36 mm; 58x49 mm SBC bay",
        "                        + integrated 72 mm 3-lead Biomimetic Twist-Lock bayonet).",
        "  Part 2 & 3 Shells (07-09, 13): 1:2 benchtop prototype chassis scale so the Center",
        "    Cradle (168.0 x 126.0 mm), Wing Doors (83.0 x 126.0 x 11.4 mm), and Weighted",
        "    75 Wh Base Shell (168.0 x 126.0 x 26.0 mm) print flat on standard 220-256 mm",
        "    FDM beds with ZERO slicer scaling, while keeping ALL mechanical interfaces at 1:1:",
        "      * Rear Twist-Lock Dock Pad  : 82.0 mm OD @ (0,0) (scalloped @ 45 deg) / 18.5 mm bore /",
        "                                    4x M4 through-bores @ 83.0 mm PCD (d=4.4 mm)",
        "      * Rear Compute Blade (12)   : Integrated 72 mm OD 3-lead Twist-Lock bayonet boss",
        "                                    (45 deg wrist-lock into 02) + 4x M2.5 SBC standoffs",
        "      * Pen-Clicker Bezel Mount   : 2x M3 @ x=+/-16.5 mm (33.0 mm span, OD=7.6 mm,",
        "                                    open z=0..2.2 d=6.0 mm c'bore + z=2.2..22.8 mm d=3.4 mm);",
        "                                    42.8 mm clear ear span (x=+/-21.4) + 18.0 mm open channel",
        "      * Telescoping Mast Yoke     : 20.0 mm X / 17.6 mm Z D-flat (y=-63..-42.5, segs=64,",
        "                                    mid-band x=+/-10.0) + 3.6 mm X pin @ y=-51.0 mm",
        "      * Weighted Folding Base (13): 40.0 mm flush mast nest channel + twin rear clevis",
        "                                    ears with coaxial d=5.4 mm M5 bore @ (y=-52.5, z=16.5)",
        "                                    + 90 deg upright stop + twin 54x112 mm 75 Wh bays",
        "      * Wing Hinge Mounting Cleats: 2x M3 d=2.7 mm self-tapping pilot @ y=+/-16.0 mm",
        "                                    (32.0 mm span, z=7.0..14.5 mm) + barrel relief",
        "      * 180 deg Bezel Magnet Lock : 2x 4.2x2.3 mm N52 pockets @ (+/-79.5, +28.0, z=0..2.3)",
        "      * Wing Hinge Assembly (10/11): Coaxial Z-split along Z_hinge=Y_cradle (0..18.8 stator",
        "                                    / flip Rotor 180 deg around X onto z=19.2..38.0,",
        "                                    0.3 mm rear detent magnet gap, 0..180 deg clear sweep)",
        "  Full 1:1 Reference Envelope (13.3\" 16:10 Tri-Screen OLED = 286.5 x 179.0 mm):",
        "    Center Cradle & Base = 328.0 x 252.0 mm; Wing Doors = 163.0 x 252.0 mm each.",
        "",
        "TWIST-LOCK & PEN-CLICKER / MAST MATING RECONCILIATION NOTES",
        "--------------------------------------------------------------------------------",
        "  1) Twist-Lock PCD: 01_biomimetic_twistlock.scad (line 30) defines mount_pcd =",
        "     70.0 mm, whereas 02_twistlock_receiver_female.stl places its 4x M4 ear",
        "     bosses at r = 41.5 mm (83.0 mm PCD @ 45 deg). 07 centers 02 at (0,0) matching",
        "     the 83.0 mm STL datum (y in [-41, +41]), clearing 03 by 2.0 mm and Mast by 1.5 mm.",
        "     Part 12 (Rear Compute Blade) embeds the exact 01 male bayonet geometry on its front face.",
        "  2) Pen-Clicker Axis: 03_penclicker_barrel.stl sits upright along +Z_cradle at",
        "     (0.0, 55.0, z_off=10.8 mm, 0.3 mm above backplate z=10.5) inside the 42.8 mm",
        "     saddle cheeks (x=+/-21.4..+/-25.4), mounted onto 07's OD=7.6 mm M3 boss tops",
        "     (z=22.8 mm) via 2x M3 x 30 mm F-F hex standoffs + 2x M3 x 25 mm bottom screws",
        "     (ISO 7380 button-head d=5.7 mm, h<=1.65 mm or DIN 7984 low-profile SHCS",
        "     d=5.5 mm, h<=2.0 mm seated on flat z=2.2 mm inside d=6.0 mm front counterbore)",
        "     + 2x M3 x 12 mm top screws (through 03's 8.0 mm ears), driving twin 4 mm rods.",
        "  3) Mast D-Flat & Base Clevis: 07 yoke bore is 20.0 mm (X) x 17.6 mm D-flat (Z, segs=64,",
        "     depth 20.5 mm at y=-63..-42.5, mid-band x=+/-10.0), matching 06 Stage-3 (19.6 x 17.2 mm).",
        "     Part 13 rear clevis mates 06 Stage-1 via 1x M5 x 35 mm bolt & folds flat into 40 mm channel.",
        "",
        "RECOMMENDED FDM 3D-PRINT SETTINGS (0.4 mm Nozzle · PrusaSlicer / Bambu / Cura)",
        "--------------------------------------------------------------------------------",
        "  Material        : PETG-CF, PA12 Nylon, or Tough PLA+ (Brass/Steel for V1 rotor)",
        "  Layer Height    : 0.16 mm (0.20 mm acceptable for Cradle, Wing Doors, Blade & Base)",
        "  Perimeters/Walls: 4 walls (1.6 mm wall thickness) · 35% Gyroid infill",
        "  Supports        : Tree supports touching buildplate ONLY on 02_twistlock_receiver",
        "                    (all Part 2 & Part 3 STLs 07-13 are oriented flat on z=0 for 0 supports)",
        "  Clearance Built : 0.20-0.40 mm engineered into mating parts (no scaling needed)",
        "",
        "OFF-THE-SHELF HARDWARE BOM (PART 1 + PART 2 + PART 3)",
        "--------------------------------------------------------------------------------",
        "  Part 1 (~$16):",
        "    - 1x Compression spring (10 mm OD x 30 mm free length, 0.8 mm wire) for Pen-Clicker",
        "    - 2x M3 x 30 mm F-F hex brass/nylon standoffs + 2x M3 x 25 mm bottom screws",
        "      (ISO 7380 button-head d=5.7 mm, h<=1.65 mm or DIN 7984 low-profile SHCS",
        "      d=5.5 mm, h<=2.0 mm; seats flat on z=2.2 mm through 20.6 mm boss into standoff)",
        "      + 2x M3 x 12 mm top screws (through 03's 8.0 mm ears into standoff)",
        "    - 4x M4 x 12 mm flat-head screws (mount Female Twist-Lock dock to Cradle)",
        "    - 2x M3 spring ball plungers (tactile detent click on Twist-Lock & Mast yoke)",
        "  Part 2 (~$18):",
        "    - 14x N52 Neodymium disc magnets (4 mm OD x 2 mm thick) for 0/15/25 deg rear",
        "      dual-track hinge detents (10x) and 180 deg closed bezel-pair lock on 07 & 08/09 (4x)",
        "    - 4x M3 x 12 mm SHCS (Stator-to-Cradle: seated at z=19.6 mm through 10/11",
        "      d=3.4 mm spine, stops at z=+7.6 mm inside 07's z=7.0..14.5 mm d=2.7 mm pilot",
        "      cleats; 7.0 mm engagement, >=2.4 mm clear of 14 mm barrel, zero -Z protrusion)",
        "    - 4x M3 x 6 mm DIN 7984 low-profile SHCS (d=5.5 mm, h<=2.0 mm, Z_c<=16.20 mm)",
        "      or ISO 7380 button-head (d=5.7 mm, h<=1.65 mm, Z_c<=15.85 mm) (Rotor-to-Door:",
        "      seated at z=14.2 mm through 10/11 d=3.4 mm spine, stops at z=+8.2 mm inside",
        "      08/09's z=6.8..10.0 mm d=2.7 mm pilot tabs; clears Stator r_in=18.8 mm Quadrant",
        "      Plate & |X_c|<=86.2 mm bridge web across 0..180 deg, zero -Z nuts needed).",
        "      Assembly order: Bolt Rotor to Door (08/09) before assembling hinge barrels,",
        "      or pivot hinge >= 25 deg to torque the -16.0 screw.",
        "      [Optional upgrade: 4x M3 brass heat-set inserts in 07 cleats]",
        "    - 2x 4 mm diameter stainless/brass latch rods (driven by Pen-Clicker into Door slots)",
        "    - 2x Hinge pivot pins / 7.0 mm ID flex-ribbon pass-through sleeves (<=6 mm FPC)",
        "    - 1x M5 x 35 mm mast hinge bolt + locknut (couples Stage-1 mast to Part 13 base clevis)",
        "  Part 3 (~$10):",
        "    - 4x M2.5 x 6 mm screws (mount SBC/Raspberry Pi/CM5 carrier to Part 12 standoffs)",
        "    - 10x M3 x 8 mm flat-head screws (4x Part 12 blade cover + 6x Part 13 base cover)",
        "    - 4x Silicone anti-slip feet (12 mm dia) + optional steel/brass CoG ballast bars for V0",
        "",
        "VERIFIED PART MANIFEST — PARTS 1 (01-06), 2 (07-11) & 3 (12-13) · 0 OPEN / 0 DEG",
        "--------------------------------------------------------------------------------",
    ]
    guide.append("  [Part 1 · Core Mechanisms]")
    for p in manifest:
        if p["kit_part"] == 1:
            guide.append(
                f"  {p['file']:38s}  {p['dims_mm'][0]:6.1f} x {p['dims_mm'][1]:6.1f} x {p['dims_mm'][2]:5.1f} mm"
                f"  ({p['volume_cm3']:6.2f} cm3, {p['triangles']:4d} tris, open={p['open_edges']}, deg={p['degenerate_tris']})"
            )
    guide.append("")
    guide.append("  [Part 2 · Tri-Screen Clamshell Enclosure]")
    for p in manifest:
        if p["kit_part"] == 2:
            guide.append(
                f"  {p['file']:38s}  {p['dims_mm'][0]:6.1f} x {p['dims_mm'][1]:6.1f} x {p['dims_mm'][2]:5.1f} mm"
                f"  ({p['volume_cm3']:6.2f} cm3, {p['triangles']:4d} tris, open={p['open_edges']}, deg={p['degenerate_tris']})"
            )
    guide.append("")
    guide.append("  [Part 3 · Modular Rear Compute Blade & Weighted Folding Base]")
    for p in manifest:
        if p["kit_part"] == 3:
            guide.append(
                f"  {p['file']:38s}  {p['dims_mm'][0]:6.1f} x {p['dims_mm'][1]:6.1f} x {p['dims_mm'][2]:5.1f} mm"
                f"  ({p['volume_cm3']:6.2f} cm3, {p['triangles']:4d} tris, open={p['open_edges']}, deg={p['degenerate_tris']})"
            )
    guide.append("")
    guide.append("Open viewer.html in any browser to inspect all 13 parts and animate the Fold/Telescope Kinematics!")
    (KIT_DIR / "PRINT_GUIDE.txt").write_text("\n".join(guide) + "\n", encoding="utf-8")
    print("ALL_13_STL_PARTS_AND_KINEMATICS_VIEWER_COMPLETE")


if __name__ == "__main__":
    main()
