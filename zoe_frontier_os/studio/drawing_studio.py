"""Creative Studio: C64 Sprite / Pixel-Art & Artline Hybrid Drawing Studio (F18).

Pure Python 3.14 stdlib + M1 VDI (.IMG/.GEM) + M3 DrawPlusCanvas integration:
- C64 hires (24x21, 1bpp = 63 bytes) & multicolor (12x21, 2bpp = 63 bytes) sprites + frames
- Arbitrary positive (width, height) pixel canvases + fat-bits VDI zoom editor
- Authentic 2688-byte GEM Paint .PAT pattern tile codec (21 x 16x16 x 4 bitplanes)
- Iterative BFS flood_fill (zero recursion, immediate exit when target == replacement)
- Artline 2.0 Fountain gradients (linear / radial / conical, even / log gradation, >= 2 stops)
- Artline Moore-neighbor contour tracing + gap-closing + Ramer-Douglas-Peucker + optional Bezier fit
- 9-sister/petal co-drawing layers (composite_pixels() row-major [y][x])
- Lossless .IMG planar RLE & .GEM metafile export bridged via DrawPlusCanvas
"""

from __future__ import annotations

from collections import deque
import copy
import math
import pathlib
from typing import Any, Sequence

from zoe_frontier_os.core.vdi import (
    FIS_SOLID,
    LT_SOLID,
    MD_REPLACE,
    VDIWorkstation,
    decode_gem_img,
    encode_gem_img,
)
from zoe_frontier_os.presentation.draw_plus import DrawPlusCanvas


VALID_SPRITE_MODES: tuple[str, ...] = ("hires", "multicolor")
VALID_GRADIENT_KINDS: tuple[str, ...] = ("linear", "radial", "conical")
VALID_GRADATIONS: tuple[str, ...] = ("even", "log")
PAT_FILE_SIZE: int = 2688  # 21 patterns * 128 bytes (4 bitplanes * 16 rows * 2 bytes/row)
PAT_COUNT: int = 21

# Clockwise 8-neighbor offsets starting West (used by Moore-Neighbor Tracing)
_MOORE_DIRS: tuple[tuple[int, int], ...] = (
    (-1, 0),
    (-1, -1),
    (0, -1),
    (1, -1),
    (1, 0),
    (1, 1),
    (0, 1),
    (-1, 1),
)


def _rdp_simplify(pts: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    """Iterative Ramer-Douglas-Peucker polyline simplification."""
    if eps <= 0.0 or len(pts) <= 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = True
    keep[-1] = True
    stack: list[tuple[int, int]] = [(0, len(pts) - 1)]
    while stack:
        lo, hi = stack.pop()
        if hi <= lo + 1:
            continue
        ax, ay = pts[lo]
        bx, by = pts[hi]
        dx = bx - ax
        dy = by - ay
        seg_len = math.hypot(dx, dy)
        max_d = -1.0
        best = lo
        for idx in range(lo + 1, hi):
            px, py = pts[idx]
            if seg_len <= 1e-9:
                d = math.hypot(px - ax, py - ay)
            else:
                d = abs(dy * px - dx * py + bx * ay - by * ax) / seg_len
            if d > max_d:
                max_d = d
                best = idx
        if max_d > eps and best != lo:
            keep[best] = True
            stack.append((lo, best))
            stack.append((best, hi))
    return [pt for pt, k in zip(pts, keep) if k]


def _fit_cubic_bezier_loop(pts: Sequence[tuple[float, float]]) -> tuple[list[tuple[float, float]], list[int]]:
    """Convert a closed polyline loop into smooth Catmull-Rom-derived GEM cubic Beziers."""
    n = len(pts)
    if n < 3:
        return list(pts), [0] * n
    out_pts: list[tuple[float, float]] = []
    bezarr: list[int] = []
    for i in range(n):
        p_prev = pts[(i - 1) % n]
        p0 = pts[i]
        p1 = pts[(i + 1) % n]
        p_next = pts[(i + 2) % n]
        c1 = (p0[0] + (p1[0] - p_prev[0]) / 6.0, p0[1] + (p1[1] - p_prev[1]) / 6.0)
        c2 = (p1[0] - (p_next[0] - p0[0]) / 6.0, p1[1] - (p_next[1] - p0[1]) / 6.0)
        out_pts.append(p0)
        bezarr.append(1)
        out_pts.append(c1)
        bezarr.append(0)
        out_pts.append(c2)
        bezarr.append(0)
    out_pts.append(pts[0])
    bezarr.append(0)
    return out_pts, bezarr


class DrawingStudio:
    """C64 Sprite, GEM Paint .PAT, Artline Fountain/Trace & Sister Co-Drawing Studio."""

    def __init__(
        self,
        width: int = 24,
        height: int = 21,
        mode: str = "multicolor",
    ) -> None:
        self.width: int = 24
        self.height: int = 21
        self.mode: str = "multicolor"
        self.frames: list[dict[str, Any]] = []
        self.active_frame: int = 0
        self.layers: dict[str, list[list[int]]] = {}
        self.layer_order: list[str] = []
        self.layer_visibility: dict[str, bool] = {}
        self.active_layer: str = "Layer 1"
        self.gradients: list[dict[str, Any]] = []
        self.patterns: list[list[list[int]]] = []
        self.c64_palette_regs: dict[str, int] = {
            "background": 0,   # $D021
            "multicolor0": 1,  # $D025
            "sprite": 2,       # $D027
            "multicolor1": 3,  # $D026
        }
        self.new_sprite(width, height, mode=mode)

    @staticmethod
    def _validate_positive_dim(val: Any, name: str) -> int:
        if not isinstance(val, int) or isinstance(val, bool) or val <= 0:
            raise ValueError(f"{name} must be a positive integer, got {val!r}")
        return val

    @staticmethod
    def _validate_color(color: Any) -> int:
        if not isinstance(color, int) or isinstance(color, bool) or not (0 <= color <= 15):
            raise ValueError(f"Palette color index must be int in 0..15, got {color!r}")
        return color

    def _blank_grid(self) -> list[list[int]]:
        return [[0] * self.width for _ in range(self.height)]

    def _sync_frame_ref(self) -> None:
        if self.frames and 0 <= self.active_frame < len(self.frames):
            self.frames[self.active_frame] = {
                "layers": self.layers,
                "layer_order": self.layer_order,
                "layer_visibility": self.layer_visibility,
                "active_layer": self.active_layer,
                "gradients": self.gradients,
            }

    def new_sprite(self, width: int = 24, height: int = 21, mode: str = "multicolor") -> None:
        w = self._validate_positive_dim(width, "width")
        h = self._validate_positive_dim(height, "height")
        if not isinstance(mode, str) or mode.strip().lower() not in VALID_SPRITE_MODES:
            raise ValueError(f"Sprite mode must be one of {VALID_SPRITE_MODES}, got {mode!r}")
        self.width = w
        self.height = h
        self.mode = mode.strip().lower()
        self.layers = {"Layer 1": self._blank_grid()}
        self.layer_order = ["Layer 1"]
        self.layer_visibility = {"Layer 1": True}
        self.active_layer = "Layer 1"
        self.gradients = []
        self.frames = [
            {
                "layers": self.layers,
                "layer_order": self.layer_order,
                "layer_visibility": self.layer_visibility,
                "active_layer": self.active_layer,
                "gradients": self.gradients,
            }
        ]
        self.active_frame = 0

    def add_frame(self, copy_current: bool = False) -> int:
        self._sync_frame_ref()
        if copy_current and self.frames:
            src = copy.deepcopy(self.frames[self.active_frame])
        else:
            src = {
                "layers": {"Layer 1": self._blank_grid()},
                "layer_order": ["Layer 1"],
                "layer_visibility": {"Layer 1": True},
                "active_layer": "Layer 1",
                "gradients": [],
            }
        self.frames.append(src)
        self.select_frame(len(self.frames) - 1)
        return self.active_frame

    def select_frame(self, frame_idx: int) -> int:
        if not (0 <= frame_idx < len(self.frames)):
            raise IndexError(f"Frame index {frame_idx} out of range 0..{len(self.frames) - 1}")
        self._sync_frame_ref()
        self.active_frame = frame_idx
        f = self.frames[frame_idx]
        self.layers = f["layers"]
        self.layer_order = f["layer_order"]
        self.layer_visibility = f["layer_visibility"]
        self.active_layer = f["active_layer"]
        self.gradients = f["gradients"]
        return self.active_frame

    def set_active_layer(self, name: str) -> str:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Layer name must be a non-empty string")
        clean = name.strip()
        if clean not in self.layers:
            self.layers[clean] = self._blank_grid()
            self.layer_order.append(clean)
            self.layer_visibility[clean] = True
        self.active_layer = clean
        self._sync_frame_ref()
        return clean

    def set_layer_visible(self, name: str, visible: bool = True) -> None:
        if name not in self.layers:
            raise KeyError(f"Unknown layer {name!r}")
        self.layer_visibility[name] = bool(visible)

    def _check_coords(self, x: int, y: int) -> tuple[int, int]:
        if not isinstance(x, int) or isinstance(x, bool) or not isinstance(y, int) or isinstance(y, bool):
            raise ValueError(f"Pixel coordinates must be integers, got ({x!r}, {y!r})")
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise IndexError(f"Pixel ({x}, {y}) out of bounds for {self.width}x{self.height}")
        return x, y

    def set_pixel(self, x: int, y: int, color: int) -> None:
        px, py = self._check_coords(x, y)
        col = self._validate_color(color)
        self.layers[self.active_layer][py][px] = col

    def get_pixel(self, x: int, y: int) -> int:
        px, py = self._check_coords(x, y)
        return self.layers[self.active_layer][py][px]

    def composite_pixels(self) -> list[list[int]]:
        """Composite all visible layers into row-major [y][x] grid (0 = transparent)."""
        out = self._blank_grid()
        for lname in self.layer_order:
            if not self.layer_visibility.get(lname, True):
                continue
            grid = self.layers[lname]
            for y in range(self.height):
                row_src = grid[y]
                row_dst = out[y]
                for x in range(self.width):
                    val = row_src[x]
                    if val != 0:
                        row_dst[x] = val
        return out

    def flood_fill(self, x: int, y: int, color: int) -> int:
        """Iterative BFS flood fill on the active layer; returns count of pixels filled."""
        sx, sy = self._check_coords(x, y)
        rep = self._validate_color(color)
        grid = self.layers[self.active_layer]
        target = grid[sy][sx]
        if target == rep:
            return 0
        filled = 0
        q: deque[tuple[int, int]] = deque([(sx, sy)])
        grid[sy][sx] = rep
        filled += 1
        w, h = self.width, self.height
        while q:
            cx, cy = q.popleft()
            if cx > 0 and grid[cy][cx - 1] == target:
                grid[cy][cx - 1] = rep
                filled += 1
                q.append((cx - 1, cy))
            if cx + 1 < w and grid[cy][cx + 1] == target:
                grid[cy][cx + 1] = rep
                filled += 1
                q.append((cx + 1, cy))
            if cy > 0 and grid[cy - 1][cx] == target:
                grid[cy - 1][cx] = rep
                filled += 1
                q.append((cx, cy - 1))
            if cy + 1 < h and grid[cy + 1][cx] == target:
                grid[cy + 1][cx] = rep
                filled += 1
                q.append((cx, cy + 1))
        return filled

    # --- C64 63-byte Sprite Hardware Codec ---

    def export_c64_bytes(self, pad_64: bool = False) -> bytes:
        """Pack top-left sprite into canonical 63-byte (or 64-byte padded) C64 VIC-II layout."""
        comp = self.composite_pixels()
        out = bytearray(64 if pad_64 else 63)
        if self.mode == "hires":
            for y in range(min(21, self.height)):
                for byte_col in range(3):
                    val = 0
                    for bit in range(8):
                        x = byte_col * 8 + bit
                        if x < self.width and comp[y][x] != 0:
                            val |= 1 << (7 - bit)
                    out[y * 3 + byte_col] = val
        else:
            # Multicolor: 12 double-wide 2bpp pixels per row (3 bytes/row * 21 rows).
            # Keep 1:1 exact mapping for width <= 12; for wider canvases (e.g. default
            # 24x21), pair-map (2*cx, 2*cx+1) so pixels at x >= 12 are preserved.
            pair_map = self.width > 12
            for y in range(min(21, self.height)):
                for byte_col in range(3):
                    val = 0
                    for pair in range(4):
                        cx = byte_col * 4 + pair
                        if pair_map:
                            x0 = cx * 2
                            x1 = x0 + 1
                            c0 = (comp[y][x0] & 0x03) if x0 < self.width else 0
                            c1 = (comp[y][x1] & 0x03) if x1 < self.width else 0
                            c = c0 if c0 != 0 else c1
                        else:
                            c = (comp[y][cx] & 0x03) if cx < self.width else 0
                        val |= c << (6 - pair * 2)
                    out[y * 3 + byte_col] = val
        if pad_64:
            out[63] = (0x80 if self.mode == "multicolor" else 0x00) | (
                self.c64_palette_regs["sprite"] & 0x0F
            )
        return bytes(out)

    def import_c64_bytes(self, data: bytes, mode: str | None = None) -> dict[str, Any]:
        """Decode a 63-byte (or 64-byte) C64 VIC-II sprite into DrawingStudio."""
        if len(data) not in (63, 64):
            raise ValueError(f"C64 sprite must be 63 or 64 bytes, got {len(data)}")
        use_mode = mode.lower() if mode is not None else self.mode
        if use_mode not in VALID_SPRITE_MODES:
            raise ValueError(f"Invalid sprite mode {use_mode!r}")
        if use_mode == "hires":
            self.new_sprite(24, 21, mode="hires")
            for y in range(21):
                for byte_col in range(3):
                    b = data[y * 3 + byte_col]
                    for bit in range(8):
                        if (b >> (7 - bit)) & 1:
                            self.set_pixel(byte_col * 8 + bit, y, 1)
        else:
            self.new_sprite(12, 21, mode="multicolor")
            for y in range(21):
                for byte_col in range(3):
                    b = data[y * 3 + byte_col]
                    for pair in range(4):
                        c = (b >> (6 - pair * 2)) & 0x03
                        if c:
                            self.set_pixel(byte_col * 4 + pair, y, c)
        return {"width": self.width, "height": self.height, "mode": self.mode}

    # --- GEM Paint .PAT Binary Codec (2688 bytes = 21 x 16x16 x 4 bitplanes) ---

    @staticmethod
    def decode_pat_bytes(data: bytes) -> list[list[list[int]]]:
        """Decode a 2688-byte GEM Paint .PAT file into 21 x (16x16) color-index tiles."""
        if len(data) != PAT_FILE_SIZE:
            raise ValueError(f"GEM Paint .pat file must be {PAT_FILE_SIZE} bytes, got {len(data)}")
        tiles: list[list[list[int]]] = []
        for idx in range(PAT_COUNT):
            base = idx * 128
            grid = [[0] * 16 for _ in range(16)]
            for plane in range(4):
                p_off = base + plane * 32
                bit_val = 1 << plane
                for y in range(16):
                    hi = data[p_off + y * 2]
                    lo = data[p_off + y * 2 + 1]
                    word = (hi << 8) | lo
                    for x in range(16):
                        if (word >> (15 - x)) & 1:
                            grid[y][x] |= bit_val
            tiles.append(grid)
        return tiles

    @staticmethod
    def encode_pat_bytes(patterns: Sequence[Sequence[Sequence[int]]]) -> bytes:
        """Encode 21 x (16x16) tiles into a canonical 2688-byte GEM Paint .PAT binary."""
        if len(patterns) != PAT_COUNT:
            raise ValueError(f"Expected {PAT_COUNT} patterns for .PAT, got {len(patterns)}")
        out = bytearray(PAT_FILE_SIZE)
        for idx, grid in enumerate(patterns):
            if len(grid) != 16 or any(len(row) != 16 for row in grid):
                raise ValueError(f"Pattern {idx} must be 16x16")
            base = idx * 128
            for plane in range(4):
                p_off = base + plane * 32
                bit_mask = 1 << plane
                for y in range(16):
                    word = 0
                    for x in range(16):
                        if grid[y][x] & bit_mask:
                            word |= 1 << (15 - x)
                    out[p_off + y * 2] = (word >> 8) & 0xFF
                    out[p_off + y * 2 + 1] = word & 0xFF
        return bytes(out)

    def load_pat(self, path: str | pathlib.Path) -> list[list[list[int]]]:
        data = pathlib.Path(path).read_bytes()
        self.patterns = self.decode_pat_bytes(data)
        return copy.deepcopy(self.patterns)

    def apply_pattern_tile(
        self,
        pat_idx: int,
        rect: tuple[int, int, int, int] | None = None,
    ) -> None:
        if not self.patterns:
            raise ValueError("No .PAT tiles loaded")
        if not (0 <= pat_idx < len(self.patterns)):
            raise IndexError(f"Pattern index {pat_idx} out of range")
        tile = self.patterns[pat_idx]
        if rect is None:
            x1, y1, x2, y2 = 0, 0, self.width - 1, self.height - 1
        else:
            x1, y1, x2, y2 = rect
        lx = max(0, min(x1, x2))
        rx = min(self.width - 1, max(x1, x2))
        ty = max(0, min(y1, y2))
        by = min(self.height - 1, max(y1, y2))
        grid = self.layers[self.active_layer]
        for y in range(ty, by + 1):
            for x in range(lx, rx + 1):
                grid[y][x] = tile[y & 15][x & 15]

    # --- Fat-Bits Pixel Editor Renderer ---

    def render_fat_bits(
        self,
        ws: VDIWorkstation,
        zoom: int = 8,
        show_grid: bool = True,
    ) -> VDIWorkstation:
        """Render zoomed pixel cells + grid overlay onto a GEM VDIWorkstation."""
        z = max(2, int(zoom))
        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_clip(False)
        ws.vsf_interior(FIS_SOLID)
        ws.vsf_color(0)
        ws.v_bar(0, 0, ws.width - 1, ws.height - 1)

        comp = self.composite_pixels()
        ox, oy = 8, 22
        for y in range(self.height):
            py1 = oy + y * z
            py2 = py1 + z - 1
            if py1 >= ws.height:
                break
            for x in range(self.width):
                px1 = ox + x * z
                px2 = px1 + z - 1
                if px1 >= ws.width:
                    break
                c = comp[y][x]
                if c != 0:
                    ws.vsf_color(c)
                    ws.vsf_perimeter(0)
                    ws.v_bar(px1, py1, min(ws.width - 1, px2), min(ws.height - 1, py2))

        if show_grid:
            ws.vsl_color(8)
            ws.vsl_type(LT_SOLID)
            ws.vsl_width(1)
            max_px = min(ws.width - 1, ox + self.width * z)
            max_py = min(ws.height - 1, oy + self.height * z)
            for x in range(self.width + 1):
                gx = ox + x * z
                if gx < ws.width:
                    ws.v_pline([(gx, oy), (gx, max_py)])
            for y in range(self.height + 1):
                gy = oy + y * z
                if gy < ws.height:
                    ws.v_pline([(ox, gy), (max_px, gy)])

        ws.vst_color(1)
        ws.vst_height(10)
        ws.v_gtext(8, 4, f"FatBits {self.width}x{self.height} {self.mode} x{z}")
        return ws

    # --- Artline 2.0 Fountain Gradients ---

    def add_gradient(
        self,
        rect: tuple[int, int, int, int],
        stops: Sequence[tuple[float, int]],
        kind: str = "linear",
        angle_deg: float = 0.0,
        gradation: str = "even",
    ) -> dict[str, Any]:
        """Paint an Artline 2.0 Fountain gradient into active layer and vector record."""
        if len(stops) < 2:
            raise ValueError("Gradient requires at least 2 color stops")
        k = str(kind).strip().lower()
        if k not in VALID_GRADIENT_KINDS:
            raise ValueError(f"Gradient kind must be one of {VALID_GRADIENT_KINDS}, got {kind!r}")
        grad = str(gradation).strip().lower()
        if grad not in VALID_GRADATIONS:
            raise ValueError(f"Gradient gradation must be one of {VALID_GRADATIONS}, got {gradation!r}")

        norm_stops: list[tuple[float, int]] = []
        for pos, col in stops:
            pf = float(pos)
            if not math.isfinite(pf):
                raise ValueError("Gradient stop position must be finite")
            norm_stops.append((max(0.0, min(1.0, pf)), self._validate_color(int(col))))
        norm_stops.sort(key=lambda item: item[0])

        x1, y1, x2, y2 = (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))
        lx, rx = max(0, min(x1, x2)), min(self.width - 1, max(x1, x2))
        ty, by = max(0, min(y1, y2)), min(self.height - 1, max(y1, y2))
        if lx > rx or ty > by:
            raise ValueError(
                f"Gradient rect {rect!r} does not overlap canvas bounds (0..{self.width - 1}, 0..{self.height - 1})"
            )
        w = max(1, rx - lx)
        h = max(1, by - ty)
        cx = 0.5 * (lx + rx)
        cy = 0.5 * (ty + by)
        max_r = max(1.0, math.hypot(0.5 * w, 0.5 * h))
        rad = math.radians(float(angle_deg))
        ux, uy = math.cos(rad), math.sin(rad)

        grid = self.layers[self.active_layer]
        for py in range(ty, by + 1):
            for px in range(lx, rx + 1):
                if k == "linear":
                    nx = ((px - lx) / float(w)) - 0.5
                    ny = ((py - ty) / float(h)) - 0.5
                    proj = nx * ux + ny * uy
                    span = 0.5 * (abs(ux) + abs(uy)) or 0.5
                    t = max(0.0, min(1.0, (proj / (2.0 * span)) + 0.5))
                elif k == "radial":
                    t = max(0.0, min(1.0, math.hypot(px - cx, py - cy) / max_r))
                else:
                    ang = math.atan2(py - cy, px - cx) + math.pi
                    t = max(0.0, min(1.0, ang / (2.0 * math.pi)))

                if grad == "log":
                    t = math.log10(1.0 + 9.0 * t)

                # Nearest / piecewise-step palette stop selection
                chosen_c = norm_stops[-1][1]
                for idx in range(len(norm_stops) - 1):
                    p0, c0 = norm_stops[idx]
                    p1, c1 = norm_stops[idx + 1]
                    if t <= p1 or idx == len(norm_stops) - 2:
                        mid = 0.5 * (p0 + p1)
                        chosen_c = c0 if t < mid else c1
                        break
                grid[py][px] = chosen_c

        entry = {
            "rect": (lx, ty, rx, by),
            "stops": norm_stops,
            "kind": k,
            "angle_deg": float(angle_deg),
            "gradation": grad,
            "layer": self.active_layer,
        }
        self.gradients.append(entry)
        return entry

    # --- Artline Autotracing (Moore-Neighbor + RDP + Optional Cubic Bezier) ---

    @staticmethod
    def _signed_area_2(pts: Sequence[tuple[float, float]]) -> float:
        """Twice the signed polygon area in screen coords (+ => CW, - => CCW)."""
        n = len(pts)
        if n < 3:
            return 0.0
        return sum(
            pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1]
            for i in range(n)
        )

    def _trace_component_moore(
        self, comp_pixels: set[tuple[int, int]]
    ) -> list[tuple[float, float]]:
        if len(comp_pixels) == 1:
            px, py = next(iter(comp_pixels))
            return [(float(px), float(py)), (float(px + 1), float(py)), (float(px + 1), float(py + 1)), (float(px), float(py + 1))]

        # Start at topmost-leftmost pixel; backtrack neighbor is West (-1, 0)
        start = min(comp_pixels, key=lambda pt: (pt[1], pt[0]))
        contour: list[tuple[float, float]] = [(float(start[0]), float(start[1]))]
        cur = start
        back_dir = 0  # West in _MOORE_DIRS
        second_pixel: tuple[int, int] | None = None
        max_steps = len(comp_pixels) * 8 + 16

        for _ in range(max_steps):
            found = False
            for step in range(1, 9):
                d_idx = (back_dir + step) % 8
                dx, dy = _MOORE_DIRS[d_idx]
                nx, ny = cur[0] + dx, cur[1] + dy
                if (nx, ny) in comp_pixels:
                    nxt = (nx, ny)
                    if second_pixel is None:
                        second_pixel = nxt
                    elif cur == start and nxt == second_pixel:
                        # Jacob's stopping criterion: re-entering (start -> second_pixel)
                        if len(contour) > 1 and contour[-1] == contour[0]:
                            contour.pop()
                        return contour
                    # Backtrack neighbor is previous step direction flipped relative to nxt
                    prev_dir = (d_idx - 1) % 8
                    px_prev, py_prev = cur[0] + _MOORE_DIRS[prev_dir][0], cur[1] + _MOORE_DIRS[prev_dir][1]
                    bdx, bdy = px_prev - nxt[0], py_prev - nxt[1]
                    back_dir = _MOORE_DIRS.index((bdx, bdy)) if (bdx, bdy) in _MOORE_DIRS else (d_idx + 4) % 8
                    contour.append((float(nxt[0]), float(nxt[1])))
                    cur = nxt
                    found = True
                    break
            if not found:
                break
        if len(contour) > 1 and contour[-1] == contour[0]:
            contour.pop()
        return contour

    def trace_to_vector(
        self,
        image_type: str = "line_art",
        gap_size: int = 0,
        precision: int = 60,
        fit_bezier: bool = False,
    ) -> list[dict[str, Any]]:
        """Trace non-zero pixels into vector contours via Moore-neighbor + RDP + optional Bezier."""
        itype = str(image_type).strip().lower()
        if itype not in ("line_art", "grayscale"):
            raise ValueError(f"image_type must be 'line_art' or 'grayscale', got {image_type!r}")
        gs = max(0, min(3, int(gap_size)))
        prec = max(0, min(100, int(precision)))

        comp = self.composite_pixels()
        has_ink = any(val != 0 for row in comp for val in row)
        if not has_ink:
            return []

        # Optional morphological closing for gap_size > 0
        work = [list(row) for row in comp]
        if gs > 0:
            for _ in range(gs):
                nxt = [list(row) for row in work]
                for y in range(self.height):
                    for x in range(self.width):
                        if work[y][x] != 0:
                            continue
                        nbs = []
                        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                            xx, yy = x + dx, y + dy
                            if 0 <= xx < self.width and 0 <= yy < self.height and work[yy][xx] != 0:
                                nbs.append(work[yy][xx])
                        if len(nbs) >= 3:
                            nxt[y][x] = nbs[0]
                work = nxt

        # Extract connected foreground components (CW outer contours)
        visited = [[False] * self.width for _ in range(self.height)]
        contours: list[dict[str, Any]] = []
        eps = ((100 - prec) / 100.0) * 1.5

        for y in range(self.height):
            for x in range(self.width):
                c = work[y][x]
                if c == 0 or visited[y][x]:
                    continue
                comp_set: set[tuple[int, int]] = set()
                q: deque[tuple[int, int]] = deque([(x, y)])
                visited[y][x] = True
                while q:
                    cx, cy = q.popleft()
                    comp_set.add((cx, cy))
                    for dx, dy in _MOORE_DIRS:
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < self.width and 0 <= ny < self.height and not visited[ny][nx]:
                            val = work[ny][nx]
                            same = (val != 0) if itype == "line_art" else (val == c)
                            if same:
                                visited[ny][nx] = True
                                q.append((nx, ny))

                raw_pts = self._trace_component_moore(comp_set)
                simp = _rdp_simplify(raw_pts, eps)
                if len(simp) < 3:
                    xs = [p[0] for p in comp_set]
                    ys = [p[1] for p in comp_set]
                    simp = [
                        (float(min(xs)), float(min(ys))),
                        (float(max(xs) + 1), float(min(ys))),
                        (float(max(xs) + 1), float(max(ys) + 1)),
                        (float(min(xs)), float(max(ys) + 1)),
                    ]
                elif self._signed_area_2(simp) < 0.0:
                    simp = [simp[0]] + list(reversed(simp[1:]))
                entry: dict[str, Any] = {
                    "color": c,
                    "pts": simp,
                    "closed": True,
                    "pixel_count": len(comp_set),
                    "hole": False,
                    "outer": True,
                }
                if fit_bezier:
                    b_pts, bezarr = _fit_cubic_bezier_loop(simp)
                    entry["bezier_pts"] = b_pts
                    entry["bezarr"] = bezarr
                contours.append(entry)

        # Flood-fill exterior 4-connected background (0) touching image border
        exterior = [[False] * self.width for _ in range(self.height)]
        bg_q: deque[tuple[int, int]] = deque()
        for bx in range(self.width):
            for by in (0, self.height - 1):
                if work[by][bx] == 0 and not exterior[by][bx]:
                    exterior[by][bx] = True
                    bg_q.append((bx, by))
        for by in range(self.height):
            for bx in (0, self.width - 1):
                if work[by][bx] == 0 and not exterior[by][bx]:
                    exterior[by][bx] = True
                    bg_q.append((bx, by))
        while bg_q:
            cx, cy = bg_q.popleft()
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < self.width and 0 <= ny < self.height:
                    if work[ny][nx] == 0 and not exterior[ny][nx]:
                        exterior[ny][nx] = True
                        bg_q.append((nx, ny))

        # Trace enclosed interior holes as separate CCW contours
        hole_visited = [[False] * self.width for _ in range(self.height)]
        for y in range(self.height):
            for x in range(self.width):
                if work[y][x] != 0 or exterior[y][x] or hole_visited[y][x]:
                    continue
                hole_set: set[tuple[int, int]] = set()
                hq: deque[tuple[int, int]] = deque([(x, y)])
                hole_visited[y][x] = True
                while hq:
                    cx, cy = hq.popleft()
                    hole_set.add((cx, cy))
                    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < self.width and 0 <= ny < self.height:
                            if work[ny][nx] == 0 and not exterior[ny][nx] and not hole_visited[ny][nx]:
                                hole_visited[ny][nx] = True
                                hq.append((nx, ny))

                raw_pts = self._trace_component_moore(hole_set)
                simp = _rdp_simplify(raw_pts, eps)
                if len(simp) < 3:
                    xs = [p[0] for p in hole_set]
                    ys = [p[1] for p in hole_set]
                    simp = [
                        (float(min(xs)), float(min(ys))),
                        (float(min(xs)), float(max(ys) + 1)),
                        (float(max(xs) + 1), float(max(ys) + 1)),
                        (float(max(xs) + 1), float(min(ys))),
                    ]
                elif self._signed_area_2(simp) > 0.0:
                    simp = [simp[0]] + list(reversed(simp[1:]))
                hole_entry: dict[str, Any] = {
                    "color": 0,
                    "pts": simp,
                    "closed": True,
                    "pixel_count": len(hole_set),
                    "hole": True,
                    "outer": False,
                }
                if fit_bezier:
                    b_pts, bezarr = _fit_cubic_bezier_loop(simp)
                    hole_entry["bezier_pts"] = b_pts
                    hole_entry["bezarr"] = bezarr
                contours.append(hole_entry)

        return contours

    # --- GEM .IMG / .GEM & DrawPlusCanvas Bridge ---

    def export_img(self) -> bytes:
        """Encode composite sprite as lossless big-endian GEM .IMG planar RLE."""
        comp = self.composite_pixels()
        max_c = max((max(row) for row in comp), default=0)
        planes = 1 if (self.mode == "hires" and max_c <= 1) else 4
        buf = bytearray(self.width * self.height)
        for y in range(self.height):
            off = y * self.width
            row = comp[y]
            for x in range(self.width):
                buf[off + x] = row[x] & 0x0F
        return encode_gem_img(buf, self.width, self.height, planes=planes)

    def import_img(self, data: bytes) -> dict[str, Any]:
        """Decode GEM .IMG into DrawingStudio; raises ValueError on corrupt stream."""
        decoded = decode_gem_img(data)
        w = int(decoded["width"])
        h = int(decoded["height"])
        mode = "hires" if int(decoded["planes"]) == 1 else "multicolor"
        self.new_sprite(w, h, mode=mode)
        px = decoded["pixels"]
        grid = self.layers[self.active_layer]
        for y in range(h):
            off = y * w
            for x in range(w):
                grid[y][x] = int(px[off + x]) & 0x0F
        return {"width": w, "height": h, "planes": int(decoded["planes"]), "mode": mode}

    @staticmethod
    def _merge_pixel_rects(grid: list[list[int]], width: int, height: int) -> list[tuple[int, int, int, int, int]]:
        """Merge non-zero same-color horizontal runs into maximal 2D rectangles (x1, y1, x2, y2, color)."""
        rects: list[tuple[int, int, int, int, int]] = []
        active: dict[tuple[int, int, int], list[int]] = {}
        for y in range(height):
            row = grid[y]
            row_runs: set[tuple[int, int, int]] = set()
            x = 0
            while x < width:
                c = row[x]
                if c != 0:
                    start = x
                    while x < width and row[x] == c:
                        x += 1
                    row_runs.add((start, x - 1, c))
                else:
                    x += 1
            for key in list(active.keys()):
                if key not in row_runs:
                    y1, y2 = active.pop(key)
                    rects.append((key[0], y1, key[1], y2, key[2]))
            for key in row_runs:
                if key in active:
                    active[key][1] = y
                else:
                    active[key] = [y, y]
        for key, (y1, y2) in active.items():
            rects.append((key[0], y1, key[1], y2, key[2]))
        rects.sort(key=lambda r: (r[1], r[0], r[3], r[2]))
        return rects

    def to_draw_plus(self) -> DrawPlusCanvas:
        """Bridge pixel runs, Artline gradients, and layers into a DrawPlusCanvas."""
        canvas = DrawPlusCanvas(max(1, self.width), max(1, self.height))
        for lname in self.layer_order:
            if lname not in canvas.layers:
                canvas.add_layer(lname)
            canvas.set_layer_visible(lname, self.layer_visibility.get(lname, True))

        for grad in self.gradients:
            lx, ty, rx, by = grad["rect"]
            c0 = grad["stops"][0][1]
            c1 = grad["stops"][-1][1]
            glayer = grad.get("layer", "Layer 1")
            canvas.add_shape(
                "rect",
                x1=lx,
                y1=ty,
                x2=rx,
                y2=by,
                color=c0,
                fill_color=c1,
                layer=glayer,
                fountain={"steps": max(4, min(16, (by - ty) + 1)), "start_color": c0, "end_color": c1},
            )

        for lname in self.layer_order:
            grid = self.layers[lname]
            for x1, y1, x2, y2, c in self._merge_pixel_rects(grid, self.width, self.height):
                # line_width=1 enables vsf_perimeter(1) so 1px runs/pixels and bottom edges render in VDI v_bar
                canvas.add_shape(
                    "rect",
                    x1=x1,
                    y1=y1,
                    x2=x2,
                    y2=y2,
                    color=c,
                    fill_color=c,
                    line_width=1,
                    layer=lname,
                )

        # Ensure any explicitly cleared (0) pixels inside a gradient rect stay 0 after fountain fill
        if self.gradients:
            comp = self.composite_pixels()
            for grad in self.gradients:
                lx, ty, rx, by = grad["rect"]
                glayer = grad.get("layer", "Layer 1")
                for y in range(ty, by + 1):
                    row = comp[y]
                    x = lx
                    while x <= rx:
                        if row[x] == 0:
                            sx = x
                            while x <= rx and row[x] == 0:
                                x += 1
                            canvas.add_shape(
                                "rect",
                                x1=sx,
                                y1=y,
                                x2=x - 1,
                                y2=y,
                                color=0,
                                fill_color=0,
                                line_width=0,
                                layer=glayer,
                            )
                        else:
                            x += 1
        return canvas

    def from_draw_plus(self, canvas: DrawPlusCanvas) -> dict[str, Any]:
        """Rasterize a DrawPlusCanvas through VDIWorkstation into DrawingStudio pixels."""
        ws = VDIWorkstation(max(1, canvas.width), max(1, canvas.height))
        canvas.render_to_vdi(ws)
        self.new_sprite(ws.width, ws.height, mode="multicolor")
        grid = self.layers[self.active_layer]
        for y in range(ws.height):
            off = y * ws.width
            for x in range(ws.width):
                grid[y][x] = int(ws.framebuffer[off + x]) & 0x0F
        return {"width": ws.width, "height": ws.height, "mode": self.mode}

    def export_gem(self) -> bytes:
        """Export studio composition as a valid binary GEM .GEM metafile via DrawPlusCanvas."""
        return self.to_draw_plus().export_gem()
