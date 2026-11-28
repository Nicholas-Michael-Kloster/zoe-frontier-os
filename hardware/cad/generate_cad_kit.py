#!/usr/bin/env python3
"""Generate Watertight Binary .STL Meshes, Verify Manifold Integrity, Render 3D CAD
Blueprints, and Build an Interactive Browser 3D STL Viewer for the Zoe Workstation V2 Kit.

Zero external CAD binaries required — pure numpy + struct analytical solid geometry!
Every part is built from strictly closed, outward-normal manifold primitives and verified
for zero open boundary edges, zero non-manifold edges, and positive signed volume.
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
                # Outer wall
                out.append([ob[i], ob[j], ot[j]])
                out.append([ob[i], ot[j], ot[i]])
                # Top cap
                out.append([ct, ot[i], ot[j]])
                # Bottom cap
                out.append([cb, ob[j], ob[i]])
        else:
            ri = np.array([r_in_fn(t) if r_in_fn else r_in for t in th], dtype=np.float64)
            ib = np.stack([cx + ri * cos_t, cy + ri * sin_t, zb], axis=-1)
            it = np.stack([cx + ri * cos_t, cy + ri * sin_t, zt], axis=-1)
            for i in range(segs):
                j = (i + 1) % segs
                # Outer wall
                out.append([ob[i], ob[j], ot[j]])
                out.append([ob[i], ot[j], ot[i]])
                # Inner wall (facing inward)
                out.append([ib[i], it[j], ib[j]])
                out.append([ib[i], it[i], it[j]])
                # Top ring
                out.append([it[i], ot[i], ot[j]])
                out.append([it[i], ot[j], it[j]])
                # Bottom ring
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
        """Strictly closed helical arc wedge (perfect for biomimetic bayonet lugs & receiver ledges!)."""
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
            # Outer face
            out.append([ob[i], ob[j], ot[j]])
            out.append([ob[i], ot[j], ot[i]])
            # Inner face
            out.append([ib[i], it[j], ib[j]])
            out.append([ib[i], it[i], it[j]])
            # Top face
            out.append([it[i], ot[i], ot[j]])
            out.append([it[i], ot[j], it[j]])
            # Bottom face
            out.append([ib[i], ob[j], ob[i]])
            out.append([ib[i], ib[j], ob[j]])
        # Start end-cap (i=0)
        out.append([ib[0], ob[0], ot[0]])
        out.append([ib[0], ot[0], it[0]])
        # End end-cap (i=steps)
        out.append([ib[-1], ot[-1], ob[-1]])
        out.append([ib[-1], it[-1], ot[-1]])
        self.add_triangles(np.array(out, dtype=np.float64))

    def all_triangles(self) -> np.ndarray:
        return np.concatenate(self.tris, axis=0) if self.tris else np.zeros((0, 3, 3), dtype=np.float64)

    def verify_and_write_stl(self, out_path: Path, header_label: str) -> dict:
        all_t = self.all_triangles()
        # Verify EVERY sub-shell individually for strict manifold water-tightness (0 open edges!)
        open_edges_total = 0
        non_manifold_total = 0
        total_vol = 0.0
        for sub in self.tris:
            v0, v1, v2 = sub[:, 0], sub[:, 1], sub[:, 2]
            vol = float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)
            total_vol += vol
            # Quantize vertices to 1e-5 mm for topological edge-pair verification
            q = np.round(sub * 1e5).astype(np.int64)
            edge_counts: dict[tuple, int] = {}
            for tri in q:
                for a_i, b_i in ((0, 1), (1, 2), (2, 0)):
                    p1, p2 = tuple(tri[a_i]), tuple(tri[b_i])
                    key = (p1, p2) if p1 < p2 else (p2, p1)
                    edge_counts[key] = edge_counts.get(key, 0) + 1
            for cnt in edge_counts.values():
                if cnt == 1:
                    open_edges_total += 1
                elif cnt > 2:
                    non_manifold_total += 1

        # Compute face unit normals
        v0, v1, v2 = all_t[:, 0], all_t[:, 1], all_t[:, 2]
        cross = np.cross(v1 - v0, v2 - v0)
        lens = np.linalg.norm(cross, axis=1, keepdims=True)
        normals = np.divide(cross, np.where(lens > 1e-12, lens, 1.0))

        assert np.all(np.isfinite(all_t)), "NaN/Inf in mesh!"
        assert open_edges_total == 0, f"Open boundary edges in {out_path.name}: {open_edges_total}"
        assert non_manifold_total == 0, f"Non-manifold edges in {out_path.name}: {non_manifold_total}"
        assert total_vol > 0.0, f"Non-positive volume in {out_path.name}"

        # Write standard binary STL
        hdr = header_label.encode("ascii", errors="ignore")[:80].ljust(80, b" ")
        n_tri = len(all_t)
        with out_path.open("wb") as f:
            f.write(hdr)
            f.write(struct.pack("<I", n_tri))
            for i in range(n_tri):
                nx, ny, nz = normals[i]
                p0, p1, p2 = all_t[i, 0], all_t[i, 1], all_t[i, 2]
                f.write(struct.pack(
                    "<12fH",
                    float(nx), float(ny), float(nz),
                    float(p0[0]), float(p0[1]), float(p0[2]),
                    float(p1[0]), float(p1[1]), float(p1[2]),
                    float(p2[0]), float(p2[1]), float(p2[2]),
                    0,
                ))

        pts = all_t.reshape(-1, 3)
        bmin, bmax = pts.min(axis=0), pts.max(axis=0)
        dims = bmax - bmin
        return {
            "file": out_path.name,
            "triangles": int(n_tri),
            "sub_solids": len(self.tris),
            "open_edges": open_edges_total,
            "non_manifold_edges": non_manifold_total,
            "volume_cm3": round(total_vol / 1000.0, 2),
            "dims_mm": [round(float(d), 2) for d in dims],
            "bytes": out_path.stat().st_size,
            "watertight": True,
        }


# ==============================================================================
# BUILD ALL 6 WATERTIGHT PARTS
# ==============================================================================
def build_01_twistlock_male() -> SolidMesh:
    m = SolidMesh()
    # 72 mm OD subtly knurled grip flange (z=0..5) with 18 mm coaxial bore
    m.add_annulus(9.0, 36.0, 0.0, 5.0, segs=108, r_out_fn=lambda t: 36.0 + 0.55 * math.cos(36.0 * t))
    # 46 mm OD bayonet hub rising from z=4.6..17.0
    m.add_annulus(9.0, 23.0, 4.6, 17.0, segs=72)
    # 3x Biomimetic 120-deg helical logarithmic-taper bayonet lugs!
    for k in range(3):
        a0 = k * 120.0
        m.add_arc_wedge(22.2, 28.2, a0, a0 + 48.0, 11.4, 12.9, 3.2, steps=18, taper_radial=1.2)
    return m


def build_02_twistlock_female() -> SolidMesh:
    m = SolidMesh()
    # Bottom solid mounting flange base (82 mm OD, 46.7 mm inner clearance bore, z=0..3.0)
    m.add_annulus(23.35, 41.0, 0.0, 3.0, segs=96)
    # Outer wall shell forming the undercut helical chamber (57.2 mm ID -> 82 mm OD, z=2.6..14.5)
    m.add_annulus(28.6, 41.0, 2.6, 14.5, segs=96)
    # 3x Overhanging helical locking ledges (leaving 3 wide 56-deg drop-in entry bays between them!)
    for k in range(3):
        a0 = k * 120.0 + 56.0
        a1 = k * 120.0 + 116.0
        m.add_arc_wedge(23.35, 29.2, a0, a1, 9.6, 11.1, 3.4, steps=18)
    # 4x M4 mounting ear bosses around perimeter
    for k in range(4):
        ang = math.radians(k * 90.0 + 45.0)
        ex, ey = 41.5 * math.cos(ang), 41.5 * math.sin(ang)
        m.add_annulus(2.2, 6.2, 0.0, 6.0, segs=32, cx=ex, cy=ey)
    return m


def build_03_penclicker_barrel() -> SolidMesh:
    m = SolidMesh()
    # Bottom spring seat cap with 8.4 mm latch-rod pass-through bore (z=0..4.5)
    m.add_annulus(4.2, 12.0, 0.0, 4.5, segs=64)
    # Main cylindrical barrel wall (17.6 mm ID -> 24 mm OD, z=4.0..56.0)
    # Modulated inner bore creates 4 deep vertical channels + 4 alternating shallow shelves!
    def inner_lower(t: float) -> float:
        # Below z=26: ONLY 4 deep channels (at 0, 90, 180, 270 deg) open outward to r=10.4
        c4 = math.cos(4.0 * t)
        return 10.3 if c4 > 0.72 else 8.8

    def inner_upper(t: float) -> float:
        # Above z=26: ALL 8 flutes (deep + shallow every 45 deg) open outward to r=10.3
        c8 = math.cos(8.0 * t)
        return 10.3 if c8 > 0.55 else 8.8

    m.add_annulus(8.8, 12.0, 4.0, 26.2, segs=96, r_in_fn=inner_lower)
    m.add_annulus(8.8, 12.0, 25.8, 56.0, segs=96, r_in_fn=inner_upper)
    # Twin M3 bezel mounting ears on left & right of top collar
    for s in (-1.0, 1.0):
        m.add_box(s * 11.2 if s > 0 else -16.8, -4.5, 42.0, 16.8 if s > 0 else -11.2, 4.5, 50.0)
        m.add_annulus(1.7, 4.5, 42.0, 50.0, segs=28, cx=s * 16.5, cy=0.0)
    return m


def build_04_penclicker_plunger() -> SolidMesh:
    m = SolidMesh()
    # Tactile top click crown button (16 mm OD, z=0..11.0)
    m.add_annulus(0.0, 8.0, 0.0, 11.0, segs=64)
    # Plunger guide barrel (17.0 mm OD, z=10.6..23.0) with 4 sawtooth 45-deg cam driver teeth on top!
    def saw_top(t: float) -> float:
        # 4 crisp sawtooth teeth rising 3.6 mm per 90 deg
        frac = ((t * 4.0 / (2.0 * math.pi)) % 1.0)
        return 23.0 + 3.6 * frac

    m.add_annulus(4.2, 8.5, 10.6, 23.0, segs=96, z1_fn=saw_top)
    # 4x Anti-rotation vertical guide splines riding the deep barrel flutes
    for k in range(4):
        m.add_arc_wedge(8.2, 9.9, k * 90.0 - 7.0, k * 90.0 + 7.0, 11.2, 11.2, 11.4, steps=4)
    return m


def build_05_penclicker_rotor() -> SolidMesh:
    m = SolidMesh()
    # Lower center follower / latch drive stem (7.4 mm OD, z=0..22.5)
    m.add_annulus(0.0, 3.7, 0.0, 22.5, segs=48)
    # Indexing rotor body (16.2 mm OD, z=22.0..32.0) with 4-tooth beveled indexing cam crown!
    def saw_rotor(t: float) -> float:
        frac = ((t * 4.0 / (2.0 * math.pi)) % 1.0)
        return 32.0 + 3.6 * (1.0 - frac)

    m.add_annulus(3.8, 8.1, 22.0, 32.0, segs=96, z1_fn=saw_rotor)
    # 4x Radial indexing guide wings (rotate 45 deg per click between deep & shallow flutes!)
    for k in range(4):
        m.add_arc_wedge(7.8, 9.85, k * 90.0 - 6.5, k * 90.0 + 6.5, 22.4, 22.4, 9.2, steps=4)
    return m


def build_06_telescoping_stand_coupon() -> SolidMesh:
    m = SolidMesh()
    # Weighted Base Plate (140 x 100 x 16 mm) built as crisp closed framing walls around mast nest + battery bays!
    # Bottom skin plate (z=0..3.5)
    m.add_box(-70.0, -50.0, 0.0, 70.0, 50.0, 3.5)
    # Front & Back perimeter rails (z=3.0..16.0)
    m.add_box(-70.0, -50.0, 3.0, 70.0, -42.0, 16.0)
    m.add_box(-70.0, 42.0, 3.0, 70.0, 50.0, 16.0)
    # Left & Right outer rails
    m.add_box(-70.0, -42.5, 3.0, -62.0, 42.5, 16.0)
    m.add_box(62.0, -42.5, 3.0, 70.0, 42.5, 16.0)
    # Twin internal ribs forming the 40 mm central flush-nest mast channel + L/R 75 Wh battery bays
    m.add_box(-24.0, -42.5, 3.0, -19.5, 42.5, 16.0)
    m.add_box(19.5, -42.5, 3.0, 24.0, 42.5, 16.0)

    # 3-Stage Nested Anti-Rotation Telescoping Mast Tubes arranged side-by-side at y=+78 for one-plate FDM printing!
    def d_flat(r_nom: float):
        return lambda t: min(r_nom, (r_nom - 1.2) / max(0.05, abs(math.sin(t))))

    m.add_annulus(14.4, 17.0, 0.0, 72.0, segs=64, cx=-44.0, cy=78.0, r_out_fn=d_flat(17.0))
    m.add_annulus(10.7, 13.3, 0.0, 72.0, segs=64, cx=0.0, cy=78.0, r_out_fn=d_flat(13.3))
    m.add_annulus(7.2, 9.8, 0.0, 72.0, segs=64, cx=38.0, cy=78.0, r_out_fn=d_flat(9.8))
    return m


# ==============================================================================
# FAST HIGH-DPI ISOMETRIC 3D CAD RENDERER (PURE NUMPY + PIL — NO BLURRY PLOTS!)
# ==============================================================================
def render_mesh_iso_tile(tris: np.ndarray, title: str, subtitle: str, base_rgb: tuple[int, int, int], w: int = 560, h: int = 430) -> Image.Image:
    im = Image.new("RGB", (w, h), (15, 22, 36))
    d = ImageDraw.Draw(im)

    # Center & normalize mesh
    pts = tris.reshape(-1, 3)
    center = 0.5 * (pts.min(axis=0) + pts.max(axis=0))
    t_c = tris - center
    span = float(np.max(np.linalg.norm(t_c.reshape(-1, 3), axis=1)))
    if span < 1e-6:
        span = 1.0

    # Crisp isometric rotation (azimuth 38 deg, elevation 28 deg)
    az, el = math.radians(38.0), math.radians(28.0)
    Rz = np.array([[math.cos(az), -math.sin(az), 0.0], [math.sin(az), math.cos(az), 0.0], [0.0, 0.0, 1.0]])
    Rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(el), -math.sin(el)], [0.0, math.sin(el), math.cos(el)]])
    R = Rx @ Rz

    rot = np.einsum("nij,kj->nik", t_c, R)  # (N, 3, 3)
    # Face normals in camera space + Lambertian directional shading
    nvec = np.cross(rot[:, 1] - rot[:, 0], rot[:, 2] - rot[:, 0])
    nlen = np.linalg.norm(nvec, axis=1, keepdims=True)
    nhat = np.divide(nvec, np.where(nlen > 1e-12, nlen, 1.0))

    light1 = np.array([0.45, -0.55, 0.70])
    light1 /= np.linalg.norm(light1)
    light2 = np.array([-0.60, 0.30, 0.50])
    light2 /= np.linalg.norm(light2)
    diff = np.clip(nhat @ light1, 0.0, 1.0) * 0.72 + np.clip(nhat @ light2, 0.0, 1.0) * 0.25 + 0.24

    # Painter's sort back-to-front by camera depth (rot[..., 2] or y -> here +y points into screen!)
    # With Rx(el), camera looks along +Y (Wait: x=right, z=up, -y=toward viewer -> sort by y descending!)
    depth = rot[:, :, 1].mean(axis=1)
    order = np.argsort(-depth)

    scale = min(w * 0.40, (h - 76) * 0.42) / span
    cx_p, cy_p = w * 0.5, (h + 52) * 0.52

    br, bg, bb = base_rgb
    for idx in order:
        # Backface cull (facing camera means nhat[1] < 0)
        if nhat[idx, 1] > 0.15:
            continue
        tri = rot[idx]
        poly = [(cx_p + float(tri[k, 0]) * scale, cy_p - float(tri[k, 2]) * scale) for k in range(3)]
        sh = float(min(1.15, diff[idx]))
        col = (min(255, int(br * sh)), min(255, int(bg * sh)), min(255, int(bb * sh)))
        d.polygon(poly, fill=col)

    # Subtle blueprint border & crisp title header
    d.rounded_rectangle([6, 6, w - 7, h - 7], radius=10, outline=(46, 68, 98), width=2)
    f_t = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 15)
    f_s = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 12)
    d.text((18, 16), title, fill=(242, 196, 92), font=f_t)
    d.text((18, 37), subtitle, fill=(148, 172, 198), font=f_s)
    return im


def write_interactive_viewer(manifest: list[dict], decimated_meshes: dict[str, dict]) -> Path:
    """Write a self-contained zero-CDN interactive 3D WebGL-free HTML5 Canvas CAD Viewer."""
    html_path = KIT_DIR / "viewer.html"
    payload_json = json.dumps({"manifest": manifest, "meshes": decimated_meshes})
    html_text = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Zoe Workstation V2 — Interactive 3D CAD &amp; STL Kit Viewer</title>
<style>
  body {{ margin:0; background:#0b1120; color:#e2e8f0; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }}
  header {{ background:#152036; border-bottom:2px solid #eab34b; padding:12px 20px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; }}
  .wrap {{ display:grid; grid-template-columns: 330px 1fr; gap:14px; padding:14px; height:calc(100vh - 64px); box-sizing:border-box; }}
  @media (max-width:900px) {{ .wrap {{ grid-template-columns:1fr; height:auto; }} }}
  .side {{ background:#152036; border:1px solid #2b3d59; border-radius:8px; padding:12px; overflow:auto; }}
  .part-btn {{ width:100%; text-align:left; background:#0f172a; color:#e2e8f0; border:1px solid #2b3d59; border-radius:6px; padding:10px; margin-bottom:8px; cursor:pointer; font-family:inherit; }}
  .part-btn.active {{ border-color:#38bdf8; background:#172a45; }}
  .part-btn small {{ display:block; color:#94a3b8; margin-top:4px; }}
  .stage {{ background:#0e1626; border:1px solid #2b3d59; border-radius:8px; position:relative; display:flex; flex-direction:column; }}
  canvas {{ width:100%; flex:1; cursor:grab; display:block; }}
  canvas:active {{ cursor:grabbing; }}
  .bar {{ padding:10px 14px; border-top:1px solid #2b3d59; display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between; font-size:12px; }}
  button.ctrl {{ background:#38bdf8; color:#0b1120; border:none; border-radius:5px; padding:6px 12px; font-weight:bold; cursor:pointer; font-family:inherit; }}
  a.dl {{ color:#34d399; text-decoration:none; border:1px solid #34d399; padding:5px 10px; border-radius:5px; }}
</style>
</head>
<body>
<header>
  <div><strong>ZOE WORKSTATION V2 · 3D-PRINTABLE CAD HARDWARE KIT</strong> <span style="color:#94a3b8">(6 Watertight Binary .STL Parts + 3 Parametric .SCAD Sources)</span></div>
  <div style="color:#34d399;">Drag to Rotate · Scroll to Zoom · 0 External Dependencies</div>
</header>
<div class="wrap">
  <aside class="side" id="partList"></aside>
  <main class="stage">
    <canvas id="cv"></canvas>
    <div class="bar">
      <div id="partInfo">Loading CAD kit...</div>
      <div style="display:flex;gap:8px;align-items:center;">
        <button class="ctrl" onclick="wire=!wire;draw()">Toggle Wireframe</button>
        <button class="ctrl" onclick="az=0.68;el=0.46;zoom=1.0;draw()">Reset View</button>
        <a id="dlLink" class="dl" href="#" download>Download .STL</a>
      </div>
    </div>
  </main>
</div>
<script>
const DATA = {payload_json};
const cv = document.getElementById('cv');
const ctx = cv.getContext('2d');
let curIdx = 0, az = 0.68, el = 0.48, zoom = 1.0, wire = false, dragging = false, lx = 0, ly = 0;

function renderList() {{
  const box = document.getElementById('partList');
  box.innerHTML = DATA.manifest.map((p, i) =>
    `<button class="part-btn ${{i===curIdx?'active':''}}" onclick="selectPart(${{i}})">` +
    `<strong>${{p.label}}</strong>` +
    `<small>${{p.dims_mm.join(' × ')}} mm · ${{p.triangles}} tris · ${{p.volume_cm3}} cm³ · Watertight ✓</small></button>`
  ).join('');
}}

function selectPart(i) {{
  curIdx = i;
  renderList();
  const p = DATA.manifest[i];
  document.getElementById('partInfo').textContent = `${{p.file}} | ${{p.dims_mm.join(' × ')}} mm | ${{p.triangles}} triangles | open_edges=${{p.open_edges}}`;
  const a = document.getElementById('dlLink');
  a.href = 'stl/' + p.file; a.download = p.file;
  draw();
}}

function resize() {{
  const r = cv.getBoundingClientRect();
  cv.width = Math.max(320, Math.floor(r.width * devicePixelRatio));
  cv.height = Math.max(320, Math.floor(r.height * devicePixelRatio));
  draw();
}}
window.addEventListener('resize', resize);

cv.addEventListener('mousedown', e => {{ dragging = true; lx = e.clientX; ly = e.clientY; }});
window.addEventListener('mouseup', () => dragging = false);
window.addEventListener('mousemove', e => {{
  if (!dragging) return;
  az += (e.clientX - lx) * 0.01;
  el = Math.max(-1.45, Math.min(1.45, el + (e.clientY - ly) * 0.01));
  lx = e.clientX; ly = e.clientY;
  draw();
}});
cv.addEventListener('wheel', e => {{
  e.preventDefault();
  zoom = Math.max(0.4, Math.min(3.0, zoom * (e.deltaY > 0 ? 0.92 : 1.08)));
  draw();
}}, {{passive:false}});

function draw() {{
  const w = cv.width, h = cv.height;
  ctx.fillStyle = '#0e1626';
  ctx.fillRect(0, 0, w, h);
  const meta = DATA.manifest[curIdx];
  const m = DATA.meshes[meta.file];
  if (!m) return;
  const tris = m.tris, rgb = m.rgb;
  const caz = Math.cos(az), saz = Math.sin(az), cel = Math.cos(el), sel = Math.sin(el);
  const scale = Math.min(w, h) * 0.36 * zoom;
  const cx = w * 0.5, cy = h * 0.52;

  const projected = [];
  for (let i = 0; i < tris.length; i++) {{
    const t = tris[i];
    const pts = [];
    let depth = 0;
    for (let k = 0; k < 3; k++) {{
      const x0 = t[k*3], y0 = t[k*3+1], z0 = t[k*3+2];
      const rx = x0 * caz - y0 * saz;
      const ry = x0 * saz + y0 * caz;
      const rz = z0;
      const ry2 = ry * cel - rz * sel;
      const rz2 = ry * sel + rz * cel;
      pts.push([cx + rx * scale, cy - rz2 * scale, rx, ry2, rz2]);
      depth += ry2;
    }}
    const ax = pts[1][2]-pts[0][2], ay = pts[1][3]-pts[0][3], azv = pts[1][4]-pts[0][4];
    const bx = pts[2][2]-pts[0][2], by = pts[2][3]-pts[0][3], bzv = pts[2][4]-pts[0][4];
    let nx = ay*bzv - azv*by, ny = azv*bx - ax*bzv, nz = ax*by - ay*bx;
    const nl = Math.hypot(nx, ny, nz) || 1;
    nx /= nl; ny /= nl; nz /= nl;
    if (!wire && ny > 0.15) continue;
    const lum = Math.min(1.15, Math.max(0.24, (nx*0.45 - ny*0.55 + nz*0.70)*0.75 + 0.32));
    projected.push([depth, pts, lum]);
  }}
  projected.sort((a, b) => b[0] - a[0]);
  for (let i = 0; i < projected.length; i++) {{
    const [, pts, lum] = projected[i];
    ctx.beginPath();
    ctx.moveTo(pts[0][0], pts[0][1]);
    ctx.lineTo(pts[1][0], pts[1][1]);
    ctx.lineTo(pts[2][0], pts[2][1]);
    ctx.closePath();
    if (wire) {{
      ctx.strokeStyle = `rgb(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}})`;
      ctx.lineWidth = 1;
      ctx.stroke();
    }} else {{
      ctx.fillStyle = `rgb(${{Math.min(255,Math.round(rgb[0]*lum))}},${{Math.min(255,Math.round(rgb[1]*lum))}},${{Math.min(255,Math.round(rgb[2]*lum))}})`;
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


def main() -> None:
    specs = [
        ("01_twistlock_puck_male.stl", "01 · Biomimetic Twist-Lock (Male Puck)", (52, 211, 153), build_01_twistlock_male),
        ("02_twistlock_receiver_female.stl", "02 · Biomimetic Twist-Lock (Female Dock)", (56, 189, 248), build_02_twistlock_female),
        ("03_penclicker_barrel.stl", "03 · Pen-Clicker Slotted Barrel", (243, 86, 112), build_03_penclicker_barrel),
        ("04_penclicker_plunger_crown.stl", "04 · Pen-Clicker Plunger Crown", (234, 179, 75), build_04_penclicker_plunger),
        ("05_penclicker_indexing_rotor.stl", "05 · Pen-Clicker Indexing Rotor Cam", (192, 132, 252), build_05_penclicker_rotor),
        ("06_telescoping_mast_and_base.stl", "06 · 3-Stage Telescoping Mast & Base Nest", (94, 218, 238), build_06_telescoping_stand_coupon),
    ]
    manifest = []
    tiles = []
    viewer_meshes = {}

    for fname, label, rgb, fn in specs:
        mesh = fn()
        out_stl = STL_DIR / fname
        rep = mesh.verify_and_write_stl(out_stl, f"Zoe Workstation V2 - {label}")
        rep["label"] = label
        manifest.append(rep)
        print(f"  OK {fname:36s} dims={rep['dims_mm']} mm  tris={rep['triangles']:5d}  vol={rep['volume_cm3']:6.2f} cm3  open_edges={rep['open_edges']}")

        all_t = mesh.all_triangles()
        sub_txt = f"{rep['dims_mm'][0]:.1f}x{rep['dims_mm'][1]:.1f}x{rep['dims_mm'][2]:.1f} mm · {rep['triangles']} tris · Watertight"
        tiles.append(render_mesh_iso_tile(all_t, label, sub_txt, rgb))

        # Compact normalized triangles for interactive browser viewer
        pts = all_t.reshape(-1, 3)
        center = 0.5 * (pts.min(axis=0) + pts.max(axis=0))
        norm_t = (all_t - center) / max(1e-6, float(np.max(np.linalg.norm((pts - center), axis=1))))
        viewer_meshes[fname] = {
            "rgb": list(rgb),
            "tris": [[round(float(v), 4) for v in tri.ravel()] for tri in norm_t],
        }

    # Assemble 3x2 High-DPI CAD Engineering Preview Sheet
    sheet = Image.new("RGB", (560 * 3 + 24, 430 * 2 + 64), (10, 15, 25))
    dr = ImageDraw.Draw(sheet)
    f_hdr = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 22)
    dr.text((16, 14), "ZOE WORKSTATION V2 · 3D-PRINTABLE CAD HARDWARE KIT (6 WATERTIGHT .STL PARTS · 0 OPEN EDGES)", fill=(242, 196, 92), font=f_hdr)
    for idx, tile in enumerate(tiles):
        sheet.paste(tile, (8 + (idx % 3) * 564, 54 + (idx // 3) * 434))
    preview_path = KIT_DIR / "cad_kit_preview.png"
    sheet.save(preview_path, optimize=True)

    # Write manifest & zero-markdown PRINT_GUIDE.txt
    (KIT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    write_interactive_viewer(manifest, viewer_meshes)

    guide = [
        "================================================================================",
        "  ZOE WORKSTATION V2 — 3D-PRINTABLE V0 HARDWARE PROTOTYPE KIT",
        "  6 Watertight Binary .STL Parts · 3 Parametric .SCAD Files · Interactive Viewer",
        "================================================================================",
        "",
        "RECOMMENDED FDM 3D-PRINT SETTINGS (0.4 mm Nozzle · PrusaSlicer / Bambu / Cura)",
        "--------------------------------------------------------------------------------",
        "  Material        : PETG-CF, PA12 Nylon, or Tough PLA+ (Brass/Steel for V1 rotor)",
        "  Layer Height    : 0.16 mm (for crisp 45-deg cam teeth & 1.5 mm bayonet lead)",
        "  Perimeters/Walls: 4 walls (1.6 mm wall thickness) · 35% Gyroid infill",
        "  Supports        : Tree supports touching buildplate ONLY on 02_twistlock_receiver",
        "  Clearance Built : 0.30-0.40 mm engineered into mating parts (no scaling needed)",
        "",
        "OFF-THE-SHELF BENCHTOP HARDWARE BOM (~$12)",
        "--------------------------------------------------------------------------------",
        "  - 1x Compression spring (10 mm OD x 30 mm free length, 0.8 mm wire) for Pen-Clicker",
        "  - 2x M3 x 12 mm socket-head cap screws (mount Pen-Clicker barrel to top bezel)",
        "  - 4x M4 x 12 mm flat-head screws (mount Female Twist-Lock dock to chassis)",
        "  - 2x M3 spring ball plungers (optional tactile detent click on Twist-Lock)",
        "",
        "VERIFIED PART MANIFEST (ALL 6 PARTS WATERTIGHT · 0 OPEN EDGES)",
        "--------------------------------------------------------------------------------",
    ]
    for p in manifest:
        guide.append(f"  {p['file']:36s}  {p['dims_mm'][0]:6.1f} x {p['dims_mm'][1]:6.1f} x {p['dims_mm'][2]:5.1f} mm  ({p['volume_cm3']:5.2f} cm3, {p['triangles']} tris)")
    guide.append("")
    guide.append("Open viewer.html in any browser to spin and inspect every 3D part interactively.")
    (KIT_DIR / "PRINT_GUIDE.txt").write_text("\n".join(guide) + "\n", encoding="utf-8")
    print("ALL_6_STL_PARTS_AND_VIEWER_COMPLETE")


if __name__ == "__main__":
    main()
