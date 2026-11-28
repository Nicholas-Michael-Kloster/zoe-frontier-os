"""Creative Studio: Deluxe Paint-Inspired Kaleidoscope Engine (M2: F7).

Pure Python 3 stdlib radial and dihedral symmetry painting engine featuring:
- N-fold rotational symmetry (2..16 sectors) with optional mirror reflection (D_N)
- Endpoint-first symmetric coordinate transformation + Bresenham/disk stroke rasterization
- Hardware CLUT-style 16-color palette color cycling & multi-frame PNG animation export
- Undo/redo snapshot history, radial guide overlay, and DrawingStudio promotion
- VDIWorkstation rendering (0..1000 vs_color scaling) with PNG, .GEM metafile, and .IMG export

Attribution & Inspiration:
    Inspired by Dan Silva and Electronic Arts *Deluxe Paint* (1985, Commodore Amiga),
    whose real-time radial symmetry brush and color-register cycling defined interactive
    home-computer pixel art. Original implementation written from scratch for Zoe Frontier OS.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from zoe_frontier_os.core.vdi import (
    LT_DOT,
    MD_REPLACE,
    VDIWorkstation,
)
from zoe_frontier_os.studio.drawing_studio import DrawingStudio


DEFAULT_KALEIDOSCOPE_PALETTE: list[tuple[int, int, int]] = [
    (14, 18, 30),     # 0: Midnight backdrop
    (255, 56, 100),   # 1: Ruby Rose
    (255, 118, 56),   # 2: Tangerine
    (255, 196, 48),   # 3: Solar Gold
    (176, 236, 64),   # 4: Chartreuse
    (48, 224, 128),   # 5: Emerald
    (36, 224, 212),   # 6: Cyan
    (54, 172, 255),   # 7: Azure
    (102, 118, 255),  # 8: Cobalt
    (168, 92, 255),   # 9: Violet
    (232, 82, 240),   # 10: Magenta
    (255, 128, 196),  # 11: Blossom Pink
    (255, 220, 180),  # 12: Warm Pearl
    (180, 245, 255),  # 13: Ice Tint
    (248, 248, 255),  # 14: Starlight White
    (255, 64, 152),   # 15: Neon Carmine
]

KALEIDOSCOPE_PALETTES: dict[str, list[tuple[int, int, int]]] = {
    "deluxe_rainbow": list(DEFAULT_KALEIDOSCOPE_PALETTE),
    "gem_neon": [
        (10, 14, 26),
        (240, 26, 42),
        (255, 136, 0),
        (248, 204, 48),
        (72, 255, 132),
        (0, 168, 89),
        (54, 224, 244),
        (59, 130, 246),
        (139, 92, 246),
        (217, 70, 239),
        (243, 86, 112),
        (255, 192, 203),
        (118, 238, 165),
        (226, 232, 240),
        (255, 255, 255),
        (255, 42, 118),
    ],
    "rose_garden": [
        (18, 12, 22),
        (243, 86, 112),
        (255, 112, 148),
        (255, 156, 184),
        (255, 202, 218),
        (255, 232, 238),
        (216, 112, 147),
        (192, 56, 108),
        (148, 48, 96),
        (118, 238, 165),
        (68, 196, 124),
        (36, 148, 96),
        (248, 204, 48),
        (255, 168, 76),
        (244, 244, 250),
        (228, 44, 92),
    ],
    "c64_phosphor": [
        (0, 0, 0),
        (255, 255, 255),
        (136, 0, 0),
        (170, 255, 238),
        (204, 68, 204),
        (0, 204, 85),
        (0, 0, 170),
        (238, 238, 119),
        (221, 136, 85),
        (102, 68, 0),
        (255, 119, 119),
        (51, 51, 51),
        (119, 119, 119),
        (170, 255, 102),
        (0, 136, 255),
        (187, 187, 187),
    ],
}


KALEIDOSCOPE_PRESETS: dict[str, dict[str, Any]] = {
    "mandala_8": {
        "name": "8-Fold Deluxe Mandala",
        "description": "Classic 8-sector mirrored radial mandala inspired by EA Deluxe Paint.",
        "sectors": 8,
        "mirror": True,
        "palette": "deluxe_rainbow",
        "strokes": [
            (0.50, 0.50, 0.62, 0.54, 1, 2),
            (0.62, 0.54, 0.72, 0.62, 3, 2),
            (0.72, 0.62, 0.84, 0.56, 6, 2),
            (0.84, 0.56, 0.89, 0.50, 9, 3),
            (0.66, 0.52, 0.75, 0.45, 11, 2),
            (0.76, 0.59, 0.82, 0.68, 14, 1),
        ],
    },
    "rose_petal_12": {
        "name": "12-Petal Rose Bud",
        "description": "12-fold mirrored botanical rose-petal rosette.",
        "sectors": 12,
        "mirror": True,
        "palette": "rose_garden",
        "strokes": [
            (0.50, 0.50, 0.58, 0.52, 12, 2),
            (0.58, 0.52, 0.70, 0.58, 1, 2),
            (0.70, 0.58, 0.82, 0.55, 3, 2),
            (0.82, 0.55, 0.90, 0.50, 5, 2),
            (0.74, 0.50, 0.84, 0.43, 10, 2),
        ],
    },
    "crystal_star_6": {
        "name": "6-Fold Crystal Lattice",
        "description": "Hexagonal crystal star with sharp chiral spiral arms.",
        "sectors": 6,
        "mirror": False,
        "palette": "gem_neon",
        "strokes": [
            (0.50, 0.50, 0.68, 0.52, 6, 2),
            (0.68, 0.52, 0.85, 0.64, 7, 2),
            (0.85, 0.64, 0.78, 0.76, 9, 2),
            (0.60, 0.56, 0.74, 0.68, 3, 1),
            (0.88, 0.50, 0.76, 0.58, 14, 2),
        ],
    },
    "honeycomb_hex_6": {
        "name": "Honeycomb Hex Rosette",
        "description": "Mirrored 6-fold honeycomb cell geometry for the Zoe 9 Sisters.",
        "sectors": 6,
        "mirror": True,
        "palette": "deluxe_rainbow",
        "strokes": [
            (0.64, 0.50, 0.60, 0.57, 3, 2),
            (0.78, 0.50, 0.71, 0.62, 5, 2),
            (0.90, 0.50, 0.80, 0.67, 7, 2),
            (0.64, 0.50, 0.90, 0.50, 1, 1),
        ],
    },
}


def _req_int(val: Any, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{name} must be an integer, got {val!r}")
    return int(val)


def _req_finite_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {val!r}")
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite, got {val!r}")
    return out


def _clip_segment_2d(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
) -> tuple[float, float, float, float] | None:
    """Clip 2D segment (x0, y0)->(x1, y1) to [xmin, xmax] x [ymin, ymax] via Liang-Barsky."""
    if not (
        math.isfinite(x0)
        and math.isfinite(y0)
        and math.isfinite(x1)
        and math.isfinite(y1)
    ):
        return None
    if xmin <= x0 <= xmax and xmin <= x1 <= xmax and ymin <= y0 <= ymax and ymin <= y1 <= ymax:
        return (x0, y0, x1, y1)

    dx = x1 - x0
    dy = y1 - y0
    if not (math.isfinite(dx) and math.isfinite(dy)):
        scale = 0.5
        dx = x1 * 0.5 - x0 * 0.5
        dy = y1 * 0.5 - y0 * 0.5
        edges = (
            (-dx, (x0 - xmin) * 0.5),
            (dx, (xmax - x0) * 0.5),
            (-dy, (y0 - ymin) * 0.5),
            (dy, (ymax - y0) * 0.5),
        )
    else:
        scale = 1.0
        edges = (
            (-dx, x0 - xmin),
            (dx, xmax - x0),
            (-dy, y0 - ymin),
            (dy, ymax - y0),
        )

    t0 = 0.0
    t1 = 1.0
    for p, q in edges:
        if p == 0.0:
            if q < 0.0:
                return None
        else:
            t = q / p
            if p < 0.0:
                if t > t1:
                    return None
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    return None
                if t < t1:
                    t1 = t

    if scale == 1.0:
        cx0 = x0 if t0 == 0.0 else max(xmin, min(xmax, x0 + t0 * dx))
        cy0 = y0 if t0 == 0.0 else max(ymin, min(ymax, y0 + t0 * dy))
        cx1 = x1 if t1 == 1.0 else max(xmin, min(xmax, x0 + t1 * dx))
        cy1 = y1 if t1 == 1.0 else max(ymin, min(ymax, y0 + t1 * dy))
    else:
        cx0 = x0 if t0 == 0.0 else max(xmin, min(xmax, x0 + (t0 * dx) * 2.0))
        cy0 = y0 if t0 == 0.0 else max(ymin, min(ymax, y0 + (t0 * dy) * 2.0))
        cx1 = x1 if t1 == 1.0 else max(xmin, min(xmax, x0 + (t1 * dx) * 2.0))
        cy1 = y1 if t1 == 1.0 else max(ymin, min(ymax, y0 + (t1 * dy) * 2.0))
    return (cx0, cy0, cx1, cy1)


class KaleidoscopeCanvas:
    """Indexed-color N-fold radial/mirror symmetry canvas with VDI & GEM export."""

    def __init__(
        self,
        width: int = 256,
        height: int = 256,
        sectors: int = 8,
        mirror: bool = True,
        brush_radius: int = 2,
        color_index: int = 1,
        palette: Sequence[Sequence[int]] | str | None = None,
        max_history: int = 50,
    ) -> None:
        w = _req_int(width, "width")
        h = _req_int(height, "height")
        if not (16 <= w <= 1024) or not (16 <= h <= 1024):
            raise ValueError(f"Canvas dimensions must be within 16..1024, got {w}x{h}")
        mh = _req_int(max_history, "max_history")
        if mh < 1:
            raise ValueError(f"max_history must be >= 1, got {mh}")

        self.width: int = w
        self.height: int = h
        self.max_history: int = mh
        self.sectors: int = 8
        self.mirror: bool = True
        self.brush_radius: int = 2
        self.color_index: int = 1
        self.palette: list[tuple[int, int, int]] = list(DEFAULT_KALEIDOSCOPE_PALETTE)
        self._pixels: bytearray = bytearray(self.width * self.height)
        self._undo_stack: list[bytearray] = []
        self._redo_stack: list[bytearray] = []
        self._stroke_count: int = 0

        if palette is not None:
            self.set_palette(palette)
        self.set_symmetry(sectors, mirror=mirror)
        self.set_brush(radius=brush_radius, color=color_index)

    def set_symmetry(self, sectors: int, mirror: bool = True) -> dict[str, Any]:
        sec = _req_int(sectors, "sectors")
        if not (2 <= sec <= 16):
            raise ValueError(f"sectors must be between 2 and 16, got {sec}")
        if not isinstance(mirror, bool):
            raise ValueError(f"mirror must be a bool, got {mirror!r}")
        self.sectors = sec
        self.mirror = mirror
        return {"sectors": self.sectors, "mirror": self.mirror}

    def set_brush(
        self,
        radius: int | None = None,
        color: int | None = None,
    ) -> dict[str, Any]:
        if radius is not None:
            rad = _req_int(radius, "brush_radius")
            if not (1 <= rad <= 16):
                raise ValueError(f"brush_radius must be between 1 and 16, got {rad}")
            self.brush_radius = rad
        if color is not None:
            col = _req_int(color, "color_index")
            if not (0 <= col < len(self.palette)):
                raise ValueError(f"color_index must be in 0..{len(self.palette) - 1}, got {col}")
            self.color_index = col
        return {"brush_radius": self.brush_radius, "color_index": self.color_index}

    def set_palette(
        self, palette: Sequence[Sequence[int]] | str
    ) -> list[tuple[int, int, int]]:
        if isinstance(palette, str):
            key = palette.strip().lower()
            if key not in KALEIDOSCOPE_PALETTES:
                raise ValueError(
                    f"Unknown palette {palette!r}; expected one of {tuple(KALEIDOSCOPE_PALETTES)}"
                )
            self.palette = list(KALEIDOSCOPE_PALETTES[key])
            return list(self.palette)
        if isinstance(palette, (bytes, bytearray)) or not hasattr(palette, "__len__"):
            raise ValueError("palette must be a 16-entry RGB sequence or palette name")
        if len(palette) != 16:
            raise ValueError(f"palette must have exactly 16 RGB entries, got {len(palette)}")
        clean: list[tuple[int, int, int]] = []
        for idx, rgb in enumerate(palette):
            if isinstance(rgb, (str, bytes)) or not hasattr(rgb, "__len__") or len(rgb) != 3:
                raise ValueError(f"palette[{idx}] must be a 3-element (R, G, B) tuple")
            r = _req_int(rgb[0], f"palette[{idx}][0]")
            g = _req_int(rgb[1], f"palette[{idx}][1]")
            b = _req_int(rgb[2], f"palette[{idx}][2]")
            if not (0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255):
                raise ValueError(f"palette[{idx}] RGB components must be in 0..255")
            clean.append((r, g, b))
        self.palette = clean
        return list(self.palette)

    def _push_undo(self) -> None:
        self._undo_stack.append(bytearray(self._pixels))
        if len(self._undo_stack) > self.max_history:
            del self._undo_stack[0 : len(self._undo_stack) - self.max_history]
        self._redo_stack.clear()

    def _symmetric_points(self, x: float, y: float) -> list[tuple[float, float]]:
        cx = (self.width - 1) * 0.5
        cy = (self.height - 1) * 0.5
        dx = x - cx
        dy = y - cy
        pts: list[tuple[float, float]] = []
        two_pi_over_n = (2.0 * math.pi) / self.sectors
        for k in range(self.sectors):
            theta = two_pi_over_n * k
            cos_t = math.cos(theta)
            sin_t = math.sin(theta)
            pts.append((cx + dx * cos_t - dy * sin_t, cy + dx * sin_t + dy * cos_t))
            if self.mirror:
                pts.append((cx + dx * cos_t + dy * sin_t, cy + dx * sin_t - dy * cos_t))
        return pts

    def _stamp_disk(self, px: int, py: int, radius: int, color: int) -> None:
        r = radius - 1
        w = self.width
        h = self.height
        pixels = self._pixels
        if r <= 0:
            if 0 <= px < w and 0 <= py < h:
                pixels[py * w + px] = color
            return
        r2 = r * r
        y_min = max(0, py - r)
        y_max = min(h - 1, py + r)
        x_min = max(0, px - r)
        x_max = min(w - 1, px + r)
        for yy in range(y_min, y_max + 1):
            dy = yy - py
            dy2 = dy * dy
            row_off = yy * w
            for xx in range(x_min, x_max + 1):
                dx = xx - px
                if dx * dx + dy2 <= r2:
                    pixels[row_off + xx] = color

    def _bresenham_line(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        radius: int,
        color: int,
    ) -> None:
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        x, y = x0, y0
        while True:
            self._stamp_disk(x, y, radius, color)
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x += sx
            if e2 <= dx:
                err += dx
                y += sy

    def stroke(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        color: int | None = None,
        radius: int | None = None,
    ) -> dict[str, Any]:
        """Draw a symmetric stroke from (x0, y0) to (x1, y1) across all active sectors."""
        fx0 = _req_finite_float(x0, "x0")
        fy0 = _req_finite_float(y0, "y0")
        fx1 = _req_finite_float(x1, "x1")
        fy1 = _req_finite_float(y1, "y1")

        use_color = self.color_index if color is None else _req_int(color, "color")
        if not (0 <= use_color < len(self.palette)):
            raise ValueError(f"color must be in 0..{len(self.palette) - 1}, got {use_color}")
        use_radius = self.brush_radius if radius is None else _req_int(radius, "radius")
        if not (1 <= use_radius <= 16):
            raise ValueError(f"radius must be in 1..16, got {use_radius}")

        self._push_undo()
        pad = float(use_radius - 1)
        xmin = -pad
        ymin = -pad
        xmax = float(self.width - 1) + pad
        ymax = float(self.height - 1) + pad
        pts0 = self._symmetric_points(fx0, fy0)
        pts1 = self._symmetric_points(fx1, fy1)
        for (ax, ay), (bx, by) in zip(pts0, pts1):
            clipped = _clip_segment_2d(ax, ay, bx, by, xmin, ymin, xmax, ymax)
            if clipped is None:
                continue
            cx0, cy0, cx1, cy1 = clipped
            self._bresenham_line(
                int(round(cx0)),
                int(round(cy0)),
                int(round(cx1)),
                int(round(cy1)),
                use_radius,
                use_color,
            )
        self._stroke_count += 1
        return self.get_state()

    def dot(
        self,
        x: float,
        y: float,
        color: int | None = None,
        radius: int | None = None,
    ) -> dict[str, Any]:
        """Convenience symmetric dot stamp at (x, y)."""
        return self.stroke(x, y, x, y, color=color, radius=radius)

    def clear(self) -> dict[str, Any]:
        if any(self._pixels):
            self._push_undo()
            self._pixels[:] = bytes(len(self._pixels))
        return self.get_state()

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        self._redo_stack.append(bytearray(self._pixels))
        self._pixels = self._undo_stack.pop()
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        self._undo_stack.append(bytearray(self._pixels))
        self._pixels = self._redo_stack.pop()
        return True

    def cycle_palette(
        self,
        shift: int = 1,
        start_idx: int = 1,
        end_idx: int = 15,
    ) -> list[tuple[int, int, int]]:
        """Rotate palette slice [start_idx..end_idx] without modifying background or pixels."""
        sh = _req_int(shift, "shift")
        s_idx = _req_int(start_idx, "start_idx")
        e_idx = _req_int(end_idx, "end_idx")
        if not (0 <= s_idx <= e_idx < len(self.palette)):
            raise ValueError(
                f"Cycle bounds ({s_idx}..{e_idx}) out of range 0..{len(self.palette) - 1}"
            )
        span = self.palette[s_idx : e_idx + 1]
        n = len(span)
        if n > 1:
            rot = sh % n
            if rot:
                span = span[-rot:] + span[:-rot]
            self.palette[s_idx : e_idx + 1] = span
        return list(self.palette)

    def render_cycle_frames(
        self,
        count: int = 8,
        shift: int = 1,
        show_guides: bool = False,
    ) -> list[bytes]:
        """Render non-destructive palette-cycled PNG animation frames."""
        n_frames = _req_int(count, "count")
        sh = _req_int(shift, "shift")
        if n_frames < 1 or n_frames > 64:
            raise ValueError(f"count must be in 1..64, got {n_frames}")
        saved_palette = list(self.palette)
        frames: list[bytes] = []
        try:
            for idx in range(n_frames):
                if idx > 0:
                    self.cycle_palette(shift=sh)
                frames.append(self.to_png_bytes(show_guides=show_guides))
        finally:
            self.palette = saved_palette
        return frames

    def render_vdi(
        self,
        show_guides: bool = False,
        emit_metafile: bool = False,
    ) -> VDIWorkstation:
        """Render the kaleidoscope raster and custom CLUT onto a VDIWorkstation."""
        ws = VDIWorkstation(self.width, self.height)
        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_bkcolor(0)
        for idx, (r, g, b) in enumerate(self.palette):
            ws.vs_color(
                idx,
                (
                    int(round((r * 1000.0) / 255.0)),
                    int(round((g * 1000.0) / 255.0)),
                    int(round((b * 1000.0) / 255.0)),
                ),
            )
        if emit_metafile:
            ws.v_cellarray(
                (0, 0, self.width - 1, self.height - 1),
                self.width,
                self.height,
                self._pixels,
            )
        else:
            ws.framebuffer[:] = self._pixels

        if show_guides:
            cx = (self.width - 1) * 0.5
            cy = (self.height - 1) * 0.5
            rad = max(self.width, self.height) * 0.48
            ws.vsl_color(14)
            ws.vsl_type(LT_DOT)
            ws.vsl_width(1)
            for k in range(self.sectors):
                ang = (2.0 * math.pi * k) / self.sectors
                ex = cx + rad * math.cos(ang)
                ey = cy + rad * math.sin(ang)
                ws.v_pline([(cx, cy), (ex, ey)])
        return ws

    def to_png_bytes(self, show_guides: bool = False) -> bytes:
        return self.render_vdi(show_guides=show_guides, emit_metafile=False).to_png_bytes()

    def export_img(self) -> bytes:
        """Export indexed 4-plane GEM .IMG raster."""
        return self.render_vdi(show_guides=False, emit_metafile=False).to_img_bytes(planes=4)

    def export_gem(self) -> bytes:
        """Export binary GEM .GEM metafile with vs_color & v_cellarray records."""
        return self.render_vdi(show_guides=False, emit_metafile=True).to_gem_bytes()

    def promote_to_drawing_studio(
        self,
        studio: DrawingStudio | None = None,
        layer_name: str = "kaleidoscope",
    ) -> DrawingStudio:
        """Copy or downsample kaleidoscope artwork onto a DrawingStudio layer."""
        if not isinstance(layer_name, str) or not layer_name.strip():
            raise ValueError("layer_name must be a non-empty string")
        clean_layer = layer_name.strip()
        if studio is None:
            target = DrawingStudio(self.width, self.height, mode="multicolor")
        else:
            target = studio
        target.set_active_layer(clean_layer)
        tw = target.width
        th = target.height
        sw = self.width
        sh = self.height
        for dy in range(th):
            sy = min(sh - 1, (dy * sh) // th)
            row_off = sy * sw
            for dx in range(tw):
                sx = min(sw - 1, (dx * sw) // tw)
                col = self._pixels[row_off + sx] & 0x0F
                if studio is None or col != 0:
                    target.set_pixel(dx, dy, col)
        return target

    def get_state(self) -> dict[str, Any]:
        nonzero = sum(1 for p in self._pixels if p != 0)
        return {
            "width": self.width,
            "height": self.height,
            "sectors": self.sectors,
            "mirror": self.mirror,
            "brush_radius": self.brush_radius,
            "color_index": self.color_index,
            "palette": [[int(c) for c in rgb] for rgb in self.palette],
            "can_undo": bool(self._undo_stack),
            "can_redo": bool(self._redo_stack),
            "undo_depth": len(self._undo_stack),
            "redo_depth": len(self._redo_stack),
            "nonzero_pixels": nonzero,
            "stroke_count": self._stroke_count,
        }


class KaleidoscopeEngine(KaleidoscopeCanvas):
    """High-level Deluxe Paint Kaleidoscope engine with built-in geometric presets."""

    @staticmethod
    def list_presets() -> list[dict[str, Any]]:
        return [
            {
                "id": pid,
                "name": spec["name"],
                "description": spec["description"],
                "sectors": spec["sectors"],
                "mirror": spec["mirror"],
                "palette": spec["palette"],
            }
            for pid, spec in KALEIDOSCOPE_PRESETS.items()
        ]

    def apply_preset(
        self,
        preset_id: str,
        clear_before: bool = True,
    ) -> dict[str, Any]:
        if not isinstance(preset_id, str) or preset_id.strip() not in KALEIDOSCOPE_PRESETS:
            raise ValueError(
                f"Unknown kaleidoscope preset {preset_id!r}; expected one of {tuple(KALEIDOSCOPE_PRESETS)}"
            )
        spec = KALEIDOSCOPE_PRESETS[preset_id.strip()]
        if clear_before:
            self.clear()
        self.set_symmetry(spec["sectors"], mirror=spec["mirror"])
        self.set_palette(spec["palette"])
        w_span = self.width - 1
        h_span = self.height - 1
        for nx0, ny0, nx1, ny1, col, rad in spec["strokes"]:
            self.stroke(
                nx0 * w_span,
                ny0 * h_span,
                nx1 * w_span,
                ny1 * h_span,
                color=col,
                radius=rad,
            )
        state = self.get_state()
        state["preset_id"] = preset_id.strip()
        return state
