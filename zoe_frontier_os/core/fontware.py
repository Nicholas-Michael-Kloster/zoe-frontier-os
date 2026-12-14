"""GEM Bitstream Fontware-inspired outline-to-bitmap engine, ZoeMono typeface,
hot Font Switcher, and interactive Font Maker/Editor.

Pure Python stdlib implementation - zero third-party packages and zero copied
proprietary font bytes. ZoeMono is constructed mathematically from parametric
polyline and cubic Bezier outlines in normalized em-square coordinates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import struct
from typing import Iterable


# GEM .FNT header struct: 88 bytes little-endian
# font_id(H), point(H), name(32s), first_ade(H), last_ade(H),
# top(H), ascent(H), half(H), descent(H), bottom(H),
# max_char_w(H), max_cell_w(H), left_offset(H), right_offset(H),
# thicken(H), underline(H), lighten(H), skew(H), flags(H),
# horiz_off_ptr(I), char_off_ptr(I), font_data_ptr(I),
# form_width(H), form_height(H), next_font_ptr(I)
FNT_HEADER_FMT = "<HH32s15HHIIIHHI"
FNT_HEADER_SIZE = struct.calcsize(FNT_HEADER_FMT)  # 88 bytes
FNT_EXT_HEADER_SIZE = 152

FNT_FLAG_SYSTEM = 0x0001
FNT_FLAG_HORIZ_OFF = 0x0002
FNT_FLAG_MONOSPACE = 0x0008
FNT_FLAG_COMPRESSED = 0x0020
FNT_FLAG_FULL_ID = 0x2000


class FontwareError(RuntimeError):
    """Error raised by Fontware engine, .FNT codec, or FontManager."""


@dataclass
class FontMetrics:
    point_size: int
    cell_w: int
    cell_h: int
    top: int
    ascent: int
    half: int
    descent: int
    bottom: int
    max_char_w: int
    max_cell_w: int = 0
    left_offset: int = 0
    right_offset: int = 0
    thicken: int = 1
    underline_size: int = 1
    lighten_mask: int = 0x5555
    skew_mask: int = 0x5555
    flags: int = FNT_FLAG_MONOSPACE
    is_monospace: bool = True
    is_italic: bool = False
    slant_deg: float = 0.0

    def __post_init__(self) -> None:
        if self.max_cell_w <= 0:
            self.max_cell_w = self.cell_w


@dataclass
class FontFace:
    font_id: int
    name: str
    style: str
    metrics: FontMetrics
    glyphs: dict[str, list[str]]
    ligatures: dict[str, list[str]] = field(default_factory=dict)
    horiz_offsets: dict[str, int] = field(default_factory=dict)
    char_widths: dict[str, int] = field(default_factory=dict)
    source_origin: str = "from_scratch_mathematical"

    def get_glyph(self, ch: str) -> list[str]:
        if ch in self.glyphs:
            return self.glyphs[ch]
        if "?" in self.glyphs:
            return self.glyphs["?"]
        return ["." * self.metrics.cell_w for _ in range(self.metrics.cell_h)]

    def to_dict(self) -> dict:
        return {
            "font_id": self.font_id,
            "name": self.name,
            "style": self.style,
            "source_origin": self.source_origin,
            "metrics": {
                "point_size": self.metrics.point_size,
                "cell_w": self.metrics.cell_w,
                "cell_h": self.metrics.cell_h,
                "top": self.metrics.top,
                "ascent": self.metrics.ascent,
                "half": self.metrics.half,
                "descent": self.metrics.descent,
                "bottom": self.metrics.bottom,
                "max_char_w": self.metrics.max_char_w,
                "max_cell_w": self.metrics.max_cell_w,
                "left_offset": self.metrics.left_offset,
                "right_offset": self.metrics.right_offset,
                "thicken": self.metrics.thicken,
                "underline_size": self.metrics.underline_size,
                "lighten_mask": self.metrics.lighten_mask,
                "skew_mask": self.metrics.skew_mask,
                "flags": self.metrics.flags,
                "is_monospace": self.metrics.is_monospace,
                "is_italic": self.metrics.is_italic,
                "slant_deg": self.metrics.slant_deg,
            },
            "glyphs": dict(self.glyphs),
            "ligatures": dict(self.ligatures),
            "horiz_offsets": dict(self.horiz_offsets),
            "char_widths": dict(self.char_widths),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FontFace":
        m = data["metrics"]
        metrics = FontMetrics(
            point_size=int(m["point_size"]),
            cell_w=int(m["cell_w"]),
            cell_h=int(m["cell_h"]),
            top=int(m["top"]),
            ascent=int(m["ascent"]),
            half=int(m["half"]),
            descent=int(m["descent"]),
            bottom=int(m["bottom"]),
            max_char_w=int(m["max_char_w"]),
            max_cell_w=int(m.get("max_cell_w", m["cell_w"])),
            left_offset=int(m.get("left_offset", 0)),
            right_offset=int(m.get("right_offset", 0)),
            thicken=int(m.get("thicken", 1)),
            underline_size=int(m.get("underline_size", 1)),
            lighten_mask=int(m.get("lighten_mask", 0x5555)),
            skew_mask=int(m.get("skew_mask", 0x5555)),
            flags=int(m.get("flags", FNT_FLAG_MONOSPACE)),
            is_monospace=bool(m.get("is_monospace", True)),
            is_italic=bool(m.get("is_italic", False)),
            slant_deg=float(m.get("slant_deg", 0.0)),
        )
        return cls(
            font_id=int(data.get("font_id", 1)),
            name=str(data["name"]),
            style=str(data.get("style", "normal")),
            metrics=metrics,
            glyphs={str(k): list(v) for k, v in data.get("glyphs", {}).items()},
            ligatures={str(k): list(v) for k, v in data.get("ligatures", {}).items()},
            horiz_offsets={str(k): int(v) for k, v in data.get("horiz_offsets", {}).items()},
            char_widths={str(k): int(v) for k, v in data.get("char_widths", {}).items()},
            source_origin=str(data.get("source_origin", "json_definition")),
        )


# Type aliases for mathematical stroke outlines in normalized [0..1] x [0..1] cell space
Point2D = tuple[float, float]
# Command tuples:
# ("L", x0, y0, x1, y1) - line segment
# ("P", [(x0, y0), (x1, y1), ...]) - polyline
# ("C", x0, y0, cx1, cy1, cx2, cy2, x1, y1) - cubic Bezier
# ("D", x, y, radius_scale) - filled dot/disk
OutlineCmd = tuple


def _eval_cubic(
    p0: Point2D, p1: Point2D, p2: Point2D, p3: Point2D, steps: int = 18
) -> list[Point2D]:
    pts: list[Point2D] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        mt2 = mt * mt
        t2 = t * t
        x = mt2 * mt * p0[0] + 3.0 * mt2 * t * p1[0] + 3.0 * mt * t2 * p2[0] + t2 * t * p3[0]
        y = mt2 * mt * p0[1] + 3.0 * mt2 * t * p1[1] + 3.0 * mt * t2 * p2[1] + t2 * t * p3[1]
        pts.append((x, y))
    return pts


def _dist_point_to_seg(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx = bx - ax
    dy = by - ay
    len2 = dx * dx + dy * dy
    if len2 <= 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len2))
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return math.hypot(px - proj_x, py - proj_y)


class FontwareEngine:
    """Bitstream Fontware-inspired outline rasterizer and GEM .FNT binary codec."""

    @staticmethod
    def parse_ddf(text: str) -> dict[str, str]:
        """Parse a Fontware .DDF device description key=value file."""
        cfg: dict[str, str] = {}
        for raw_line in text.splitlines():
            line = raw_line.split(";", 1)[0].strip()
            if not line or "=" not in line:
                continue
            key, val = line.split("=", 1)
            cfg[key.strip().lower()] = val.strip()
        return cfg

    @staticmethod
    def rasterize_outline(
        commands: Iterable[OutlineCmd],
        cell_w: int,
        cell_h: int,
        stroke_radius: float | None = None,
        slant_deg: float = 0.0,
        baseline_norm: float = 0.78,
    ) -> list[str]:
        """Rasterize normalized [0..1]x[0..1] mathematical strokes into a bitmap."""
        if cell_w <= 0 or cell_h <= 0:
            raise FontwareError("cell_w and cell_h must be positive")
        if stroke_radius is None:
            stroke_radius = max(0.48, min(cell_w, cell_h) * 0.068)

        tan_slant = math.tan(math.radians(slant_deg)) if slant_deg else 0.0
        pad_x = max(0.8, cell_w * 0.14)
        pad_y = max(0.8, cell_h * 0.08)
        usable_w = max(1.0, cell_w - 2.0 * pad_x)
        usable_h = max(1.0, cell_h - 2.0 * pad_y)
        base_py = pad_y + baseline_norm * usable_h

        def map_pt(nx: float, ny: float) -> Point2D:
            px = pad_x + nx * usable_w
            py = pad_y + ny * usable_h
            if tan_slant != 0.0:
                px += (base_py - py) * tan_slant * 0.85
            return (px, py)

        segments: list[tuple[Point2D, Point2D]] = []
        dots: list[tuple[float, float, float]] = []

        for cmd in commands:
            op = cmd[0]
            if op == "L":
                _, x0, y0, x1, y1 = cmd
                segments.append((map_pt(x0, y0), map_pt(x1, y1)))
            elif op == "P":
                pts = [map_pt(x, y) for x, y in cmd[1]]
                for i in range(len(pts) - 1):
                    segments.append((pts[i], pts[i + 1]))
            elif op == "C":
                _, x0, y0, cx1, cy1, cx2, cy2, x1, y1 = cmd
                cpts = _eval_cubic((x0, y0), (cx1, cy1), (cx2, cy2), (x1, y1), steps=18)
                mapped = [map_pt(x, y) for x, y in cpts]
                for i in range(len(mapped) - 1):
                    segments.append((mapped[i], mapped[i + 1]))
            elif op == "D":
                _, x, y, r_scale = cmd
                px, py = map_pt(x, y)
                dots.append((px, py, stroke_radius * r_scale))
            elif op == "R":
                # Solid rectangle in normalized coordinates: ("R", x0, y0, x1, y1)
                _, x0, y0, x1, y1 = cmd
                p0 = map_pt(x0, y0)
                p1 = map_pt(x1, y1)
                # Fill via horizontal scan segments
                steps = max(2, int(abs(p1[1] - p0[1]) * 2) + 1)
                for s in range(steps + 1):
                    t = s / steps
                    yy = p0[1] + t * (p1[1] - p0[1])
                    segments.append(((p0[0], yy), (p1[0], yy)))

        rows: list[str] = []
        for row_idx in range(cell_h):
            cy = row_idx + 0.5
            chars: list[str] = []
            for col_idx in range(cell_w):
                cx = col_idx + 0.5
                on = False
                for (ax, ay), (bx, by) in segments:
                    if _dist_point_to_seg(cx, cy, ax, ay, bx, by) <= stroke_radius:
                        on = True
                        break
                if not on:
                    for dx, dy, dr in dots:
                        if math.hypot(cx - dx, cy - dy) <= dr:
                            on = True
                            break
                chars.append("#" if on else ".")
            rows.append("".join(chars))
        return rows

    @staticmethod
    def encode_fnt(face: FontFace, extended: bool = False) -> bytes:
        """Encode a FontFace into a valid little-endian GEM .FNT binary file."""
        if not face.glyphs:
            raise FontwareError("Cannot encode empty FontFace to .FNT")

        codes = sorted(ord(k) for k in face.glyphs.keys() if len(k) == 1 and ord(k) <= 255)
        if not codes:
            codes = sorted(ord(k) for k in face.glyphs.keys() if len(k) == 1)
        if not codes:
            raise FontwareError("FontFace has no single-character glyphs to encode")
        first_ade = codes[0]
        last_ade = codes[-1]
        num_chars = last_ade - first_ade + 1
        m = face.metrics
        cell_h = m.cell_h

        # Compute bit offsets and total pixel width across ADE range
        char_offsets: list[int] = []
        horiz_offsets: list[int] = []
        ordered_glyphs: list[tuple[int, list[str]]] = []
        total_bits = 0
        max_char_w = 0
        for code in range(first_ade, last_ade + 1):
            ch = chr(code)
            bmp = face.glyphs.get(ch)
            if bmp is None:
                w = m.cell_w
                bmp = ["." * w for _ in range(cell_h)]
            else:
                w = len(bmp[0]) if bmp else m.cell_w
            char_offsets.append(total_bits)
            total_bits += w
            max_char_w = max(max_char_w, w)
            horiz_offsets.append(int(face.horiz_offsets.get(ch, 0)))
            ordered_glyphs.append((w, bmp))
        char_offsets.append(total_bits)

        # Word-aligned scanline byte width (16-bit word boundary = multiple of 2 bytes)
        form_words = (total_bits + 15) // 16
        form_width = max(2, form_words * 2)
        form_height = cell_h

        header_size = FNT_EXT_HEADER_SIZE if extended else FNT_HEADER_SIZE
        flags = m.flags | FNT_FLAG_HORIZ_OFF
        if m.is_monospace:
            flags |= FNT_FLAG_MONOSPACE

        horiz_ptr = header_size
        char_ptr = horiz_ptr + num_chars * 2
        data_ptr = char_ptr + (num_chars + 1) * 2

        # Pack unified planar MSB-first raster bitmap
        font_data = bytearray(form_width * form_height)
        for row in range(form_height):
            bit_x = 0
            row_base = row * form_width
            for w, bmp in ordered_glyphs:
                line = bmp[row] if row < len(bmp) else "." * w
                for gx in range(w):
                    if gx < len(line) and line[gx] == "#":
                        byte_idx = row_base + (bit_x >> 3)
                        bit_mask = 0x80 >> (bit_x & 7)
                        font_data[byte_idx] |= bit_mask
                    bit_x += 1

        raw_name = face.name.encode("ascii", errors="replace")[:32].ljust(32, b"\x00")
        hdr = struct.pack(
            FNT_HEADER_FMT,
            face.font_id & 0xFFFF,
            m.point_size & 0xFFFF,
            raw_name,
            first_ade & 0xFFFF,
            last_ade & 0xFFFF,
            m.top & 0xFFFF,
            m.ascent & 0xFFFF,
            m.half & 0xFFFF,
            m.descent & 0xFFFF,
            m.bottom & 0xFFFF,
            max_char_w & 0xFFFF,
            m.max_cell_w & 0xFFFF,
            m.left_offset & 0xFFFF,
            m.right_offset & 0xFFFF,
            m.thicken & 0xFFFF,
            m.underline_size & 0xFFFF,
            m.lighten_mask & 0xFFFF,
            m.skew_mask & 0xFFFF,
            flags & 0xFFFF,
            horiz_ptr,
            char_ptr,
            data_ptr,
            form_width & 0xFFFF,
            form_height & 0xFFFF,
            0,
        )
        out = bytearray(hdr)
        if extended:
            ext = bytearray(FNT_EXT_HEADER_SIZE - FNT_HEADER_SIZE)
            struct.pack_into("<H", ext, 110 - FNT_HEADER_SIZE, face.font_id & 0xFFFF)
            out.extend(ext)

        for hoff in horiz_offsets:
            out.extend(struct.pack("<h", hoff))
        for coff in char_offsets:
            out.extend(struct.pack("<H", coff))
        out.extend(font_data)
        return bytes(out)

    @staticmethod
    def decode_fnt(data: bytes) -> FontFace:
        """Decode a GEM 2.0 (88B) or GEM 3.1 (152B) little-endian .FNT binary."""
        if len(data) < FNT_HEADER_SIZE:
            raise FontwareError(
                f"Invalid .FNT buffer: expected >= {FNT_HEADER_SIZE} bytes, got {len(data)}"
            )
        fields = struct.unpack_from(FNT_HEADER_FMT, data, 0)
        (
            font_id_raw,
            point_size,
            raw_name,
            first_ade,
            last_ade,
            top,
            ascent,
            half,
            descent,
            bottom,
            max_char_w,
            max_cell_w,
            left_offset,
            right_offset,
            thicken,
            underline_size,
            lighten_mask,
            skew_mask,
            flags,
            horiz_ptr,
            char_ptr,
            data_ptr,
            form_width,
            form_height,
            _next_font,
        ) = fields

        if last_ade < first_ade:
            raise FontwareError(f"Invalid ADE range {first_ade}..{last_ade} in .FNT")
        num_chars = last_ade - first_ade + 1

        font_id = font_id_raw
        if (flags & FNT_FLAG_FULL_ID) and len(data) >= 112:
            font_id = struct.unpack_from("<H", data, 110)[0]

        name = raw_name.split(b"\x00", 1)[0].decode("ascii", errors="replace").strip() or "Unnamed"
        char_table_bytes = (num_chars + 1) * 2
        if char_ptr + char_table_bytes > len(data):
            raise FontwareError("Truncated character offset table in .FNT")
        char_offsets = list(struct.unpack_from(f"<{num_chars + 1}H", data, char_ptr))

        horiz_offsets: dict[str, int] = {}
        if (flags & FNT_FLAG_HORIZ_OFF) and horiz_ptr > 0 and horiz_ptr + num_chars * 2 <= len(data):
            hoff_list = struct.unpack_from(f"<{num_chars}h", data, horiz_ptr)
            for idx, val in enumerate(hoff_list):
                if val != 0:
                    horiz_offsets[chr(first_ade + idx)] = int(val)

        if data_ptr + form_width * form_height > len(data):
            raise FontwareError("Truncated font raster data in .FNT")

        max_bit_width = form_width * 8
        for off_idx, off_val in enumerate(char_offsets):
            if off_val > max_bit_width:
                raise FontwareError(
                    f"Character offset[{off_idx}]={off_val} exceeds form bit-width {max_bit_width}"
                )

        glyphs: dict[str, list[str]] = {}
        char_widths: dict[str, int] = {}
        for idx in range(num_chars):
            ch = chr(first_ade + idx)
            x0 = char_offsets[idx]
            x1 = char_offsets[idx + 1]
            gw = max(0, x1 - x0)
            char_widths[ch] = gw
            rows: list[str] = []
            for row in range(form_height):
                row_base = data_ptr + row * form_width
                line_chars: list[str] = []
                for gx in range(gw):
                    bx = x0 + gx
                    byte_idx = row_base + (bx >> 3)
                    bit_on = (data[byte_idx] >> (7 - (bx & 7))) & 1
                    line_chars.append("#" if bit_on else ".")
                rows.append("".join(line_chars))
            glyphs[ch] = rows

        cell_w = max_cell_w if max_cell_w > 0 else max(1, max_char_w)
        is_italic = "italic" in name.lower()
        metrics = FontMetrics(
            point_size=point_size,
            cell_w=cell_w,
            cell_h=form_height,
            top=top,
            ascent=ascent,
            half=half,
            descent=descent,
            bottom=bottom,
            max_char_w=max_char_w,
            max_cell_w=cell_w,
            left_offset=left_offset,
            right_offset=right_offset,
            thicken=thicken,
            underline_size=underline_size,
            lighten_mask=lighten_mask,
            skew_mask=skew_mask,
            flags=flags,
            is_monospace=bool(flags & FNT_FLAG_MONOSPACE),
            is_italic=is_italic,
            slant_deg=11.0 if is_italic else 0.0,
        )
        return FontFace(
            font_id=font_id,
            name=name,
            style="italic" if is_italic else "normal",
            metrics=metrics,
            glyphs=glyphs,
            horiz_offsets=horiz_offsets,
            char_widths=char_widths,
            source_origin="fnt_binary",
        )


# ---------------------------------------------------------------------------
# Mathematical Outlines for ZoeMono (Original, Inspired by MonoLisa Aesthetic)
# Normalized cell: x in [0.0, 1.0], y in [0.0, 1.0]
#   top=0.08, x-height=0.36, half=0.56, baseline=0.78, descender=0.96
# ---------------------------------------------------------------------------

def _circle_cmds(cx: float, cy: float, rx: float, ry: float) -> list[OutlineCmd]:
    k = 0.5522847498
    kx = rx * k
    ky = ry * k
    return [
        ("C", cx, cy - ry, cx + kx, cy - ry, cx + rx, cy - ky, cx + rx, cy),
        ("C", cx + rx, cy, cx + rx, cy + ky, cx + kx, cy + ry, cx, cy + ry),
        ("C", cx, cy + ry, cx - kx, cy + ry, cx - rx, cy + ky, cx - rx, cy),
        ("C", cx - rx, cy, cx - rx, cy - ky, cx - kx, cy - ry, cx, cy - ry),
    ]


def _build_upright_outlines() -> dict[str, list[OutlineCmd]]:
    T = 0.12   # cap top
    X = 0.35   # x-height (generous ~0.58 ratio like MonoLisa)
    H = 0.56   # mid-height
    B = 0.78   # baseline
    D = 0.96   # descender
    L = 0.14   # left stem
    C = 0.50   # center x
    R = 0.86   # right stem

    g: dict[str, list[OutlineCmd]] = {
        " ": [],
        "!": [("L", C, T, C, 0.58), ("D", C, B - 0.02, 1.15)],
        '"': [("L", 0.34, T, 0.34, 0.30), ("L", 0.66, T, 0.66, 0.30)],
        "#": [
            ("L", 0.34, T + 0.04, 0.28, B),
            ("L", 0.72, T + 0.04, 0.66, B),
            ("L", L, 0.38, R, 0.38),
            ("L", L, 0.58, R, 0.58),
        ],
        "$": [
            ("L", C, T - 0.04, C, D - 0.06),
            ("C", R - 0.04, T + 0.08, 0.62, T, 0.18, T + 0.04, 0.18, 0.28),
            ("C", 0.18, 0.28, 0.18, 0.48, 0.84, 0.42, 0.84, 0.62),
            ("C", 0.84, 0.62, 0.84, B + 0.04, 0.30, B + 0.04, 0.16, B - 0.08),
        ],
        "%": [
            *_circle_cmds(0.26, 0.24, 0.11, 0.11),
            ("L", R - 0.04, T, L + 0.04, B),
            *_circle_cmds(0.74, 0.66, 0.11, 0.11),
        ],
        "&": [
            ("C", R, B, 0.52, 0.54, 0.24, 0.36, 0.24, 0.22),
            ("C", 0.24, 0.22, 0.24, T, 0.62, T, 0.62, 0.24),
            ("C", 0.62, 0.24, 0.62, 0.38, 0.16, 0.48, 0.16, 0.64),
            ("C", 0.16, 0.64, 0.16, B + 0.04, 0.62, B + 0.04, R, 0.50),
        ],
        "'": [("C", C + 0.04, T, C + 0.04, 0.22, C - 0.02, 0.28, C - 0.06, 0.32)],
        "(": [("C", 0.68, T - 0.02, 0.34, 0.20, 0.34, 0.72, 0.68, D - 0.04)],
        ")": [("C", 0.32, T - 0.02, 0.66, 0.20, 0.66, 0.72, 0.32, D - 0.04)],
        "*": [
            ("L", C, 0.20, C, 0.56),
            ("L", 0.22, 0.28, 0.78, 0.48),
            ("L", 0.22, 0.48, 0.78, 0.28),
        ],
        "+": [("L", L, H - 0.04, R, H - 0.04), ("L", C, 0.30, C, 0.74)],
        ",": [("D", C, B - 0.03, 1.05), ("C", C + 0.02, B - 0.02, C + 0.02, B + 0.08, C - 0.06, B + 0.14, C - 0.12, B + 0.16)],
        "-": [("L", 0.20, H - 0.04, 0.80, H - 0.04)],
        ".": [("D", C, B - 0.02, 1.15)],
        "/": [("L", R - 0.06, T, L + 0.06, D - 0.06)],
        "0": [
            *_circle_cmds(C, 0.45, 0.32, 0.33),
            ("L", 0.28, 0.68, 0.72, 0.22),  # crisp MonoLisa-inspired slashed zero
        ],
        "1": [
            ("P", [(0.26, 0.26), (C, T), (C, B)]),
            ("L", 0.24, B, 0.76, B),
        ],
        "2": [
            ("C", 0.20, 0.26, 0.22, T, 0.80, T, 0.80, 0.30),
            ("C", 0.80, 0.30, 0.80, 0.48, 0.36, 0.60, 0.18, B),
            ("L", 0.18, B, 0.82, B),
        ],
        "3": [
            ("C", 0.20, 0.22, 0.32, T, 0.78, T, 0.78, 0.28),
            ("C", 0.78, 0.28, 0.78, 0.42, 0.56, 0.44, 0.42, 0.44),
            ("C", 0.42, 0.44, 0.62, 0.44, 0.82, 0.48, 0.82, 0.62),
            ("C", 0.82, 0.62, 0.82, B + 0.02, 0.32, B + 0.02, 0.18, 0.68),
        ],
        "4": [
            ("P", [(0.68, B), (0.68, T), (0.16, 0.58), (0.84, 0.58)]),
        ],
        "5": [
            ("P", [(0.78, T), (0.24, T), (0.22, 0.42)]),
            ("C", 0.22, 0.42, 0.44, 0.34, 0.82, 0.40, 0.82, 0.60),
            ("C", 0.82, 0.60, 0.82, B + 0.02, 0.34, B + 0.02, 0.18, 0.68),
        ],
        "6": [
            ("C", 0.76, 0.20, 0.54, T, 0.18, 0.16, 0.18, 0.56),
            *_circle_cmds(C, 0.58, 0.32, 0.20),
        ],
        "7": [("P", [(0.18, T), (0.82, T), (0.36, B)])],
        "8": [
            *_circle_cmds(C, 0.28, 0.26, 0.16),
            *_circle_cmds(C, 0.61, 0.30, 0.17),
        ],
        "9": [
            *_circle_cmds(C, 0.30, 0.30, 0.18),
            ("C", 0.80, 0.30, 0.80, 0.68, 0.50, B + 0.02, 0.24, 0.70),
        ],
        ":": [("D", C, 0.40, 1.1), ("D", C, B - 0.02, 1.1)],
        ";": [
            ("D", C, 0.40, 1.1),
            ("D", C, B - 0.03, 1.05),
            ("C", C + 0.02, B - 0.02, C + 0.02, B + 0.08, C - 0.06, B + 0.14, C - 0.12, B + 0.16),
        ],
        "<": [("P", [(0.78, 0.28), (0.20, 0.52), (0.78, 0.76)])],
        "=": [("L", 0.18, 0.42, 0.82, 0.42), ("L", 0.18, 0.60, 0.82, 0.60)],
        ">": [("P", [(0.22, 0.28), (0.80, 0.52), (0.22, 0.76)])],
        "?": [
            ("C", 0.20, 0.26, 0.22, T, 0.80, T, 0.80, 0.28),
            ("C", 0.80, 0.28, 0.80, 0.44, C, 0.46, C, 0.60),
            ("D", C, B - 0.02, 1.15),
        ],
        "@": [
            ("C", 0.78, 0.72, 0.54, 0.84, 0.14, 0.78, 0.14, 0.46),
            ("C", 0.14, 0.46, 0.14, 0.16, 0.86, 0.14, 0.86, 0.46),
            ("C", 0.86, 0.46, 0.86, 0.66, 0.66, 0.68, 0.64, 0.54),
            *_circle_cmds(0.49, 0.48, 0.16, 0.16),
        ],
        "A": [("P", [(L, B), (C, T), (R, B)]), ("L", 0.26, 0.56, 0.74, 0.56)],
        "B": [
            ("L", L + 0.04, T, L + 0.04, B),
            ("P", [(L + 0.04, T), (0.58, T)]),
            ("C", 0.58, T, 0.82, T, 0.82, 0.44, 0.56, 0.44),
            ("L", L + 0.04, 0.44, 0.58, 0.44),
            ("C", 0.58, 0.44, 0.86, 0.44, 0.86, B, 0.58, B),
            ("L", L + 0.04, B, 0.58, B),
        ],
        "C": [
            ("C", 0.82, 0.24, 0.68, T - 0.02, 0.18, T, 0.18, 0.45),
            ("C", 0.18, 0.45, 0.18, B, 0.68, B + 0.02, 0.82, 0.66),
        ],
        "D": [
            ("L", L + 0.04, T, L + 0.04, B),
            ("P", [(L + 0.04, T), (0.48, T)]),
            ("C", 0.48, T, 0.84, T, 0.84, B, 0.48, B),
            ("L", L + 0.04, B, 0.48, B),
        ],
        "E": [
            ("P", [(0.80, T), (L + 0.04, T), (L + 0.04, B), (0.80, B)]),
            ("L", L + 0.04, 0.45, 0.70, 0.45),
        ],
        "F": [
            ("P", [(0.80, T), (L + 0.04, T), (L + 0.04, B)]),
            ("L", L + 0.04, 0.46, 0.70, 0.46),
        ],
        "G": [
            ("C", 0.80, 0.24, 0.66, T - 0.02, 0.18, T, 0.18, 0.45),
            ("C", 0.18, 0.45, 0.18, B, 0.68, B + 0.02, 0.82, 0.68),
            ("P", [(0.82, 0.68), (0.82, 0.48), (0.54, 0.48)]),
        ],
        "H": [("L", L + 0.04, T, L + 0.04, B), ("L", R - 0.04, T, R - 0.04, B), ("L", L + 0.04, 0.45, R - 0.04, 0.45)],
        "I": [("L", 0.28, T, 0.72, T), ("L", C, T, C, B), ("L", 0.28, B, 0.72, B)],
        "J": [
            ("L", 0.34, T, 0.74, T),
            ("L", 0.66, T, 0.66, 0.62),
            ("C", 0.66, 0.62, 0.66, B + 0.02, 0.24, B + 0.02, 0.22, 0.64),
        ],
        "K": [("L", L + 0.04, T, L + 0.04, B), ("L", 0.80, T, L + 0.04, 0.50), ("L", 0.34, 0.40, 0.82, B)],
        "L": [("P", [(L + 0.06, T), (L + 0.06, B), (0.82, B)])],
        "M": [("P", [(L, B), (L, T), (C, 0.54), (R, T), (R, B)])],
        "N": [("P", [(L + 0.04, B), (L + 0.04, T), (R - 0.04, B), (R - 0.04, T)])],
        "O": _circle_cmds(C, 0.45, 0.33, 0.33),
        "P": [
            ("L", L + 0.04, T, L + 0.04, B),
            ("P", [(L + 0.04, T), (0.58, T)]),
            ("C", 0.58, T, 0.84, T, 0.84, 0.48, 0.58, 0.48),
            ("L", L + 0.04, 0.48, 0.58, 0.48),
        ],
        "Q": [*_circle_cmds(C, 0.45, 0.33, 0.33), ("L", 0.56, 0.60, 0.86, 0.88)],
        "R": [
            ("L", L + 0.04, T, L + 0.04, B),
            ("P", [(L + 0.04, T), (0.58, T)]),
            ("C", 0.58, T, 0.84, T, 0.84, 0.46, 0.58, 0.46),
            ("L", L + 0.04, 0.46, 0.58, 0.46),
            ("L", 0.54, 0.46, 0.82, B),
        ],
        "S": [
            ("C", 0.80, 0.22, 0.68, T - 0.02, 0.20, T, 0.20, 0.28),
            ("C", 0.20, 0.28, 0.20, 0.46, 0.82, 0.42, 0.82, 0.62),
            ("C", 0.82, 0.62, 0.82, B + 0.02, 0.32, B + 0.02, 0.18, 0.68),
        ],
        "T": [("L", L, T, R, T), ("L", C, T, C, B)],
        "U": [
            ("L", L + 0.04, T, L + 0.04, 0.56),
            ("C", L + 0.04, 0.56, L + 0.04, B + 0.04, R - 0.04, B + 0.04, R - 0.04, 0.56),
            ("L", R - 0.04, 0.56, R - 0.04, T),
        ],
        "V": [("P", [(L, T), (C, B), (R, T)])],
        "W": [("P", [(0.10, T), (0.30, B), (C, 0.38), (0.70, B), (0.90, T)])],
        "X": [("L", L + 0.02, T, R - 0.02, B), ("L", R - 0.02, T, L + 0.02, B)],
        "Y": [("P", [(L, T), (C, 0.46), (R, T)]), ("L", C, 0.46, C, B)],
        "Z": [("P", [(L + 0.02, T), (R - 0.02, T), (L + 0.02, B), (R - 0.02, B)])],
        "[": [("P", [(0.66, T - 0.02), (0.36, T - 0.02), (0.36, D - 0.04), (0.66, D - 0.04)])],
        "\\": [("L", L + 0.06, T, R - 0.06, D - 0.06)],
        "]": [("P", [(0.34, T - 0.02), (0.64, T - 0.02), (0.64, D - 0.04), (0.34, D - 0.04)])],
        "^": [("P", [(0.24, 0.34), (C, T), (0.76, 0.34)])],
        "_": [("L", 0.08, B + 0.08, 0.92, B + 0.08)],
        "`": [("L", 0.38, T, 0.56, 0.24)],
        "a": [
            # Double-storey upright 'a'
            ("C", 0.24, X + 0.06, 0.34, X - 0.04, 0.78, X - 0.02, 0.78, 0.52),
            ("L", 0.78, 0.52, 0.78, B),
            ("C", 0.78, 0.56, 0.20, 0.52, 0.20, B + 0.02, 0.78, 0.70),
        ],
        "b": [
            ("L", 0.22, T, 0.22, B),
            *_circle_cmds(0.52, 0.56, 0.28, 0.22),
        ],
        "c": [
            ("C", 0.78, 0.44, 0.68, X - 0.02, 0.22, X - 0.02, 0.22, 0.56),
            ("C", 0.22, 0.56, 0.22, B + 0.02, 0.68, B + 0.02, 0.78, 0.68),
        ],
        "d": [
            ("L", 0.78, T, 0.78, B),
            *_circle_cmds(0.48, 0.56, 0.28, 0.22),
        ],
        "e": [
            ("L", 0.22, 0.56, 0.80, 0.56),
            ("C", 0.80, 0.56, 0.80, X - 0.02, 0.22, X - 0.02, 0.22, 0.56),
            ("C", 0.22, 0.56, 0.22, B + 0.02, 0.66, B + 0.02, 0.78, 0.70),
        ],
        "f": [
            ("C", 0.76, T + 0.02, 0.64, T - 0.04, 0.44, T - 0.02, 0.44, 0.26),
            ("L", 0.44, 0.26, 0.44, B),
            ("L", 0.24, X + 0.02, 0.72, X + 0.02),
        ],
        "g": [
            # Double-storey upright 'g' with closed top bowl & bottom loop
            *_circle_cmds(0.48, 0.50, 0.26, 0.16),
            ("L", 0.74, X, 0.74, 0.80),
            ("C", 0.74, 0.80, 0.74, D + 0.02, 0.24, D + 0.02, 0.24, 0.84),
        ],
        "h": [
            ("L", 0.22, T, 0.22, B),
            ("C", 0.22, 0.48, 0.36, X - 0.02, 0.78, X - 0.02, 0.78, 0.52),
            ("L", 0.78, 0.52, 0.78, B),
        ],
        "i": [
            ("D", C, 0.20, 1.15),
            ("P", [(0.34, X), (C, X), (C, B)]),
            ("L", 0.30, B, 0.72, B),
        ],
        "j": [
            ("D", 0.60, 0.20, 1.15),
            ("P", [(0.40, X), (0.60, X), (0.60, 0.80)]),
            ("C", 0.60, 0.80, 0.60, D + 0.02, 0.26, D + 0.02, 0.22, 0.86),
        ],
        "k": [
            ("L", 0.24, T, 0.24, B),
            ("L", 0.76, X, 0.24, 0.60),
            ("L", 0.42, 0.52, 0.78, B),
        ],
        "l": [
            ("P", [(0.32, T), (C, T), (C, B - 0.06)]),
            ("C", C, B - 0.06, C, B + 0.02, 0.66, B + 0.02, 0.76, B - 0.02),
        ],
        "m": [
            ("L", 0.14, X, 0.14, B),
            ("C", 0.14, 0.44, 0.28, X - 0.02, C, X, C, 0.50),
            ("L", C, 0.50, C, B),
            ("C", C, 0.44, 0.66, X - 0.02, 0.86, X, 0.86, 0.50),
            ("L", 0.86, 0.50, 0.86, B),
        ],
        "n": [
            ("L", 0.22, X, 0.22, B),
            ("C", 0.22, 0.46, 0.38, X - 0.02, 0.78, X - 0.02, 0.78, 0.52),
            ("L", 0.78, 0.52, 0.78, B),
        ],
        "o": _circle_cmds(C, 0.56, 0.28, 0.22),
        "p": [
            ("L", 0.22, X, 0.22, D - 0.02),
            *_circle_cmds(0.52, 0.56, 0.28, 0.22),
        ],
        "q": [
            ("L", 0.78, X, 0.78, D - 0.02),
            *_circle_cmds(0.48, 0.56, 0.28, 0.22),
        ],
        "r": [
            ("L", 0.28, X, 0.28, B),
            ("C", 0.28, 0.50, 0.40, X - 0.02, 0.68, X - 0.02, 0.78, 0.44),
        ],
        "s": [
            ("C", 0.76, 0.42, 0.66, X - 0.02, 0.24, X - 0.02, 0.24, 0.46),
            ("C", 0.24, 0.46, 0.24, 0.58, 0.78, 0.54, 0.78, 0.68),
            ("C", 0.78, 0.68, 0.78, B + 0.02, 0.30, B + 0.02, 0.22, 0.70),
        ],
        "t": [
            ("L", 0.46, 0.20, 0.46, B - 0.06),
            ("C", 0.46, B - 0.06, 0.46, B + 0.02, 0.68, B + 0.02, 0.78, B - 0.04),
            ("L", 0.26, X + 0.02, 0.74, X + 0.02),
        ],
        "u": [
            ("L", 0.22, X, 0.22, 0.62),
            ("C", 0.22, 0.62, 0.22, B + 0.02, 0.78, B + 0.02, 0.78, 0.62),
            ("L", 0.78, X, 0.78, B),
        ],
        "v": [("P", [(0.20, X), (C, B), (0.80, X)])],
        "w": [("P", [(0.14, X), (0.32, B), (C, 0.46), (0.68, B), (0.86, X)])],
        "x": [("L", 0.22, X, 0.78, B), ("L", 0.78, X, 0.22, B)],
        "y": [
            ("P", [(0.22, X), (C, B)]),
            ("P", [(0.78, X), (0.34, D - 0.02)]),
        ],
        "z": [("P", [(0.22, X), (0.78, X), (0.22, B), (0.78, B)])],
        "{": [
            ("C", 0.68, T, 0.46, T, 0.46, 0.18, 0.46, 0.36),
            ("C", 0.46, 0.36, 0.46, 0.46, 0.34, 0.50, 0.24, 0.50),
            ("C", 0.24, 0.50, 0.34, 0.50, 0.46, 0.54, 0.46, 0.64),
            ("C", 0.46, 0.64, 0.46, 0.84, 0.46, D - 0.04, 0.68, D - 0.04),
        ],
        "|": [("L", C, 0.06, C, D - 0.02)],
        "}": [
            ("C", 0.32, T, 0.54, T, 0.54, 0.18, 0.54, 0.36),
            ("C", 0.54, 0.36, 0.54, 0.46, 0.66, 0.50, 0.76, 0.50),
            ("C", 0.76, 0.50, 0.66, 0.50, 0.54, 0.54, 0.54, 0.64),
            ("C", 0.54, 0.64, 0.54, 0.84, 0.54, D - 0.04, 0.32, D - 0.04),
        ],
        "~": [
            ("C", 0.16, 0.52, 0.30, 0.36, 0.44, 0.36, C, 0.50),
            ("C", C, 0.50, 0.56, 0.64, 0.70, 0.64, 0.84, 0.48),
        ],
    }
    return g


def _build_cursive_italic_overrides() -> dict[str, list[OutlineCmd]]:
    """True cursive-form overrides inspired by MonoLisa Italic (single-story a,
    cursive loop g, descender f, entry/exit hooks on i, l, r, k)."""
    T = 0.12
    X = 0.35
    B = 0.78
    D = 0.96
    return {
        # Single-story cursive 'a' with exit flick
        "a": [
            *_circle_cmds(0.46, 0.56, 0.25, 0.22),
            ("L", 0.74, X, 0.72, B - 0.04),
            ("C", 0.72, B - 0.04, 0.74, B + 0.02, 0.82, B + 0.02, 0.88, B - 0.06),
        ],
        # Cursive 'f' extending gracefully to descender with lower hook
        "f": [
            ("C", 0.78, T + 0.02, 0.64, T - 0.04, 0.48, T - 0.02, 0.48, 0.24),
            ("L", 0.48, 0.24, 0.44, 0.82),
            ("C", 0.44, 0.82, 0.42, D + 0.02, 0.22, D + 0.02, 0.18, 0.86),
            ("L", 0.24, X + 0.02, 0.74, X + 0.02),
        ],
        # Single-story cursive 'g' with open tail loop
        "g": [
            *_circle_cmds(0.48, 0.56, 0.25, 0.22),
            ("L", 0.74, X, 0.72, 0.80),
            ("C", 0.72, 0.80, 0.68, D + 0.04, 0.26, D + 0.04, 0.20, 0.84),
        ],
        # Cursive entry-serif 'i' with flowing exit curve
        "i": [
            ("D", 0.50, 0.20, 1.15),
            ("C", 0.28, X + 0.04, 0.44, X, 0.50, X, 0.48, B - 0.06),
            ("C", 0.48, B - 0.06, 0.48, B + 0.02, 0.66, B + 0.02, 0.78, B - 0.06),
        ],
        # Cursive looped 'l'
        "l": [
            ("C", 0.34, 0.26, 0.58, T, 0.62, T, 0.48, 0.36),
            ("L", 0.48, 0.36, 0.46, B - 0.06),
            ("C", 0.46, B - 0.06, 0.46, B + 0.02, 0.66, B + 0.02, 0.78, B - 0.06),
        ],
        # Cursive 'r' with rounded terminal
        "r": [
            ("L", 0.28, X, 0.28, B),
            ("C", 0.28, 0.52, 0.42, X - 0.02, 0.72, X - 0.02, 0.78, 0.44),
            ("D", 0.78, 0.44, 1.1),
        ],
        # Cursive 'k' with small loop
        "k": [
            ("L", 0.24, T, 0.24, B),
            ("C", 0.24, 0.60, 0.68, X - 0.04, 0.76, 0.52, 0.42, 0.56),
            ("L", 0.42, 0.56, 0.78, B),
        ],
    }


def _build_extended_gem_outlines() -> dict[str, list[OutlineCmd]]:
    """Extended UI & box-drawing symbols useful in GEM Desktop & Presentation Team."""
    return {
        "─": [("L", 0.0, 0.50, 1.0, 0.50)],
        "│": [("L", 0.50, 0.0, 0.50, 1.0)],
        "┌": [("P", [(0.50, 1.0), (0.50, 0.50), (1.0, 0.50)])],
        "┐": [("P", [(0.0, 0.50), (0.50, 0.50), (0.50, 1.0)])],
        "└": [("P", [(0.50, 0.0), (0.50, 0.50), (1.0, 0.50)])],
        "┘": [("P", [(0.0, 0.50), (0.50, 0.50), (0.50, 0.0)])],
        "├": [("L", 0.50, 0.0, 0.50, 1.0), ("L", 0.50, 0.50, 1.0, 0.50)],
        "┤": [("L", 0.50, 0.0, 0.50, 1.0), ("L", 0.0, 0.50, 0.50, 0.50)],
        "┬": [("L", 0.0, 0.50, 1.0, 0.50), ("L", 0.50, 0.50, 0.50, 1.0)],
        "┴": [("L", 0.0, 0.50, 1.0, 0.50), ("L", 0.50, 0.0, 0.50, 0.50)],
        "┼": [("L", 0.0, 0.50, 1.0, 0.50), ("L", 0.50, 0.0, 0.50, 1.0)],
        "═": [("L", 0.0, 0.40, 1.0, 0.40), ("L", 0.0, 0.60, 1.0, 0.60)],
        "║": [("L", 0.38, 0.0, 0.38, 1.0), ("L", 0.62, 0.0, 0.62, 1.0)],
        "→": [("L", 0.12, 0.52, 0.86, 0.52), ("P", [(0.62, 0.32), (0.86, 0.52), (0.62, 0.72)])],
        "←": [("L", 0.14, 0.52, 0.88, 0.52), ("P", [(0.38, 0.32), (0.14, 0.52), (0.38, 0.72)])],
        "↑": [("L", 0.50, 0.14, 0.50, 0.86), ("P", [(0.26, 0.38), (0.50, 0.14), (0.74, 0.38)])],
        "↓": [("L", 0.50, 0.14, 0.50, 0.86), ("P", [(0.26, 0.62), (0.50, 0.86), (0.74, 0.62)])],
        "✓": [("P", [(0.16, 0.54), (0.42, 0.78), (0.86, 0.22)])],
        "◆": [("P", [(0.50, 0.16), (0.84, 0.50), (0.50, 0.84), (0.16, 0.50), (0.50, 0.16)])],
        "●": _circle_cmds(0.50, 0.50, 0.26, 0.26) + [("D", 0.50, 0.50, 2.2)],
        "○": _circle_cmds(0.50, 0.50, 0.28, 0.28),
        "□": [("P", [(0.20, 0.24), (0.80, 0.24), (0.80, 0.78), (0.20, 0.78), (0.20, 0.24)])],
        "■": [("R", 0.20, 0.24, 0.80, 0.78)],
        "▶": [("P", [(0.24, 0.20), (0.82, 0.50), (0.24, 0.80), (0.24, 0.20)])],
    }


def _build_ligature_outlines() -> dict[str, list[OutlineCmd]]:
    """Multi-cell programming ligatures in normalized [0..1]x[0..1] wide box."""
    return {
        "->": [
            ("L", 0.08, 0.52, 0.90, 0.52),
            ("P", [(0.74, 0.34), (0.90, 0.52), (0.74, 0.70)]),
        ],
        "<-": [
            ("L", 0.10, 0.52, 0.92, 0.52),
            ("P", [(0.26, 0.34), (0.10, 0.52), (0.26, 0.70)]),
        ],
        "<->": [
            ("L", 0.08, 0.52, 0.92, 0.52),
            ("P", [(0.22, 0.36), (0.08, 0.52), (0.22, 0.68)]),
            ("P", [(0.78, 0.36), (0.92, 0.52), (0.78, 0.68)]),
        ],
        "=>": [
            ("L", 0.08, 0.42, 0.82, 0.42),
            ("L", 0.08, 0.62, 0.82, 0.62),
            ("P", [(0.72, 0.28), (0.90, 0.52), (0.72, 0.76)]),
        ],
        "!=": [
            ("L", 0.10, 0.42, 0.90, 0.42),
            ("L", 0.10, 0.60, 0.90, 0.60),
            ("L", 0.64, 0.22, 0.36, 0.78),
        ],
        "===": [
            ("L", 0.08, 0.36, 0.92, 0.36),
            ("L", 0.08, 0.52, 0.92, 0.52),
            ("L", 0.08, 0.68, 0.92, 0.68),
        ],
        "!==": [
            ("L", 0.08, 0.36, 0.92, 0.36),
            ("L", 0.08, 0.52, 0.92, 0.52),
            ("L", 0.08, 0.68, 0.92, 0.68),
            ("L", 0.62, 0.20, 0.38, 0.80),
        ],
        "<=": [
            ("P", [(0.78, 0.26), (0.20, 0.44), (0.78, 0.62)]),
            ("L", 0.20, 0.74, 0.80, 0.74),
        ],
        ">=": [
            ("P", [(0.22, 0.26), (0.80, 0.44), (0.22, 0.62)]),
            ("L", 0.20, 0.74, 0.80, 0.74),
        ],
        "::": [
            ("D", 0.30, 0.40, 1.15),
            ("D", 0.30, 0.76, 1.15),
            ("D", 0.70, 0.40, 1.15),
            ("D", 0.70, 0.76, 1.15),
        ],
        "|>": [
            ("L", 0.26, 0.18, 0.26, 0.82),
            ("P", [(0.42, 0.28), (0.84, 0.50), (0.42, 0.72)]),
        ],
    }


class ZoeMonoGenerator:
    """Mathematical from-scratch generator for the original ZoeMono typeface."""

    UPRIGHT_OUTLINES = _build_upright_outlines()
    CURSIVE_OVERRIDES = _build_cursive_italic_overrides()
    EXTENDED_OUTLINES = _build_extended_gem_outlines()
    LIGATURE_OUTLINES = _build_ligature_outlines()

    @classmethod
    def generate(
        cls,
        point_size: int = 12,
        cell_w: int = 10,
        cell_h: int = 18,
        italic: bool = False,
        font_id: int | None = None,
        name: str | None = None,
    ) -> FontFace:
        slant = 11.0 if italic else 0.0
        style = "italic" if italic else "normal"
        face_name = name or ("ZoeMono Italic" if italic else "ZoeMono")
        fid = font_id if font_id is not None else (2 if italic else 1)

        outlines: dict[str, list[OutlineCmd]] = {}
        outlines.update(cls.UPRIGHT_OUTLINES)
        outlines.update(cls.EXTENDED_OUTLINES)
        if italic:
            outlines.update(cls.CURSIVE_OVERRIDES)

        glyphs: dict[str, list[str]] = {}
        char_widths: dict[str, int] = {}
        stroke_r = max(0.52, min(cell_w, cell_h) * 0.070)
        for ch, cmds in outlines.items():
            glyphs[ch] = FontwareEngine.rasterize_outline(
                cmds, cell_w=cell_w, cell_h=cell_h, stroke_radius=stroke_r, slant_deg=slant
            )
            char_widths[ch] = cell_w

        ligatures: dict[str, list[str]] = {}
        for seq, cmds in cls.LIGATURE_OUTLINES.items():
            lig_w = len(seq) * cell_w
            ligatures[seq] = FontwareEngine.rasterize_outline(
                cmds, cell_w=lig_w, cell_h=cell_h, stroke_radius=stroke_r, slant_deg=slant
            )

        top = max(1, int(round(cell_h * 0.78)))
        ascent = max(1, int(round(cell_h * 0.62)))
        half = max(1, int(round(cell_h * 0.44)))
        descent = max(1, int(round(cell_h * 0.18)))
        bottom = max(1, cell_h - top - 1)
        flags = FNT_FLAG_MONOSPACE | FNT_FLAG_HORIZ_OFF
        metrics = FontMetrics(
            point_size=point_size,
            cell_w=cell_w,
            cell_h=cell_h,
            top=top,
            ascent=ascent,
            half=half,
            descent=descent,
            bottom=bottom,
            max_char_w=cell_w,
            max_cell_w=cell_w,
            thicken=max(1, cell_w // 8),
            underline_size=max(1, cell_h // 14),
            flags=flags,
            is_monospace=True,
            is_italic=italic,
            slant_deg=slant,
        )
        return FontFace(
            font_id=fid,
            name=face_name,
            style=style,
            metrics=metrics,
            glyphs=glyphs,
            ligatures=ligatures,
            char_widths=char_widths,
            source_origin="from_scratch_mathematical_zoemono",
        )


def _generate_zoe_system_font() -> FontFace:
    """Generate a compact 8x16 crisp GEM system UI font mathematically."""
    return ZoeMonoGenerator.generate(
        point_size=10,
        cell_w=8,
        cell_h=16,
        italic=False,
        font_id=3,
        name="ZoeSystem",
    )


class FontManager:
    """Manages active fonts, hot Font Switcher, Font Maker/Editor, and .FNT/.json I/O."""

    def __init__(self) -> None:
        self._fonts: dict[str, FontFace] = {}
        self._active_name: str = "ZoeMono"
        self._next_id: int = 10

        zoe_reg = ZoeMonoGenerator.generate(point_size=12, cell_w=10, cell_h=18, italic=False, font_id=1)
        zoe_ita = ZoeMonoGenerator.generate(point_size=12, cell_w=10, cell_h=18, italic=True, font_id=2)
        zoe_sys = _generate_zoe_system_font()
        for face in (zoe_reg, zoe_ita, zoe_sys):
            self._fonts[face.name] = face

    def list_fonts(self) -> list[str]:
        return list(self._fonts.keys())

    def get_active_font(self) -> FontFace:
        return self._fonts[self._active_name]

    def get_font(self, name_or_id: str | int) -> FontFace:
        if isinstance(name_or_id, int):
            for face in self._fonts.values():
                if face.font_id == name_or_id:
                    return face
            raise KeyError(f"Unknown font_id: {name_or_id}")
        if name_or_id in self._fonts:
            return self._fonts[name_or_id]
        lowered = name_or_id.strip().lower()
        for k, v in self._fonts.items():
            if k.lower() == lowered:
                return v
        raise KeyError(f"Unknown font: {name_or_id!r}")

    def switch_font(self, name: str) -> FontFace:
        face = self.get_font(name)
        self._active_name = face.name
        return face

    def register_font(self, face: FontFace) -> FontFace:
        self._fonts[face.name] = face
        return face

    def create_custom_font(
        self,
        name: str,
        cell_w: int,
        cell_h: int,
        glyphs: dict[str, list[str]],
        style: str = "normal",
        point_size: int = 12,
    ) -> FontFace:
        if not name or not name.strip():
            raise FontwareError("Custom font name must be non-empty")
        if cell_w <= 0 or cell_h <= 0:
            raise FontwareError("cell_w and cell_h must be positive integers")

        normalized: dict[str, list[str]] = {}
        char_widths: dict[str, int] = {}
        # Seed space if missing
        if " " not in glyphs:
            normalized[" "] = ["." * cell_w for _ in range(cell_h)]
            char_widths[" "] = cell_w

        for ch, rows in glyphs.items():
            norm_rows: list[str] = []
            for r in range(cell_h):
                raw = rows[r] if r < len(rows) else ""
                fixed = "".join("#" if c in ("#", "1", "*") else "." for c in raw[:cell_w])
                fixed = fixed.ljust(cell_w, ".")
                norm_rows.append(fixed)
            normalized[ch] = norm_rows
            char_widths[ch] = cell_w

        top = max(1, int(round(cell_h * 0.78)))
        metrics = FontMetrics(
            point_size=point_size,
            cell_w=cell_w,
            cell_h=cell_h,
            top=top,
            ascent=max(1, int(round(cell_h * 0.62))),
            half=max(1, int(round(cell_h * 0.44))),
            descent=max(1, int(round(cell_h * 0.18))),
            bottom=max(1, cell_h - top - 1),
            max_char_w=cell_w,
            max_cell_w=cell_w,
            flags=FNT_FLAG_MONOSPACE | FNT_FLAG_HORIZ_OFF,
            is_monospace=True,
            is_italic=(style == "italic"),
            slant_deg=11.0 if style == "italic" else 0.0,
        )
        fid = self._next_id
        self._next_id += 1
        face = FontFace(
            font_id=fid,
            name=name,
            style=style,
            metrics=metrics,
            glyphs=normalized,
            char_widths=char_widths,
            source_origin="font_maker_custom",
        )
        self._fonts[face.name] = face
        return face

    def edit_glyph(self, font_name: str, ch: str, bitmap_rows: list[str]) -> FontFace:
        face = self.get_font(font_name)
        cell_w = face.metrics.cell_w
        cell_h = face.metrics.cell_h
        if len(bitmap_rows) != cell_h:
            raise FontwareError(
                f"Expected {cell_h} bitmap rows for glyph {ch!r}, got {len(bitmap_rows)}"
            )
        norm_rows: list[str] = []
        for row in bitmap_rows:
            if len(row) != cell_w:
                raise FontwareError(
                    f"Expected row width {cell_w} for glyph {ch!r}, got {len(row)}"
                )
            norm_rows.append("".join("#" if c in ("#", "1", "*") else "." for c in row))
        face.glyphs[ch] = norm_rows
        face.char_widths[ch] = cell_w
        return face

    def save_font(self, font_name: str, path: str | Path) -> str:
        """Save font as valid binary GEM .FNT AND editable .json companion."""
        face = self.get_font(font_name)
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix.lower() == ".json":
            json_path = p
            fnt_path = p.with_suffix(".fnt")
        else:
            fnt_path = p if p.suffix.lower() == ".fnt" else p.with_suffix(".fnt")
            json_path = fnt_path.with_suffix(".json")

        fnt_bytes = FontwareEngine.encode_fnt(face)
        fnt_path.write_bytes(fnt_bytes)
        json_path.write_text(json.dumps(face.to_dict(), indent=2), encoding="utf-8")
        return str(fnt_path)

    def load_font(self, path: str | Path) -> FontFace:
        """Auto-detect .FNT binary or .json definition, load, and register."""
        p = Path(path)
        if not p.exists():
            raise FontwareError(f"Font file not found: {p}")
        raw = p.read_bytes()
        face: FontFace
        if p.suffix.lower() == ".json" or raw.lstrip()[:1] == b"{":
            data = json.loads(raw.decode("utf-8"))
            face = FontFace.from_dict(data)
        else:
            face = FontwareEngine.decode_fnt(raw)
            # Load companion JSON ligatures/origin if present next to .fnt
            companion = p.with_suffix(".json")
            if companion.exists():
                try:
                    meta = json.loads(companion.read_text(encoding="utf-8"))
                    if meta.get("name") == face.name:
                        face.ligatures = {
                            str(k): list(v) for k, v in meta.get("ligatures", {}).items()
                        }
                        if meta.get("style"):
                            face.style = str(meta["style"])
                except (OSError, json.JSONDecodeError):
                    pass
        self._fonts[face.name] = face
        return face

    def shape_text(
        self,
        text: str,
        font_name: str | None = None,
        ligatures: bool = True,
    ) -> list[tuple[str, list[str], int]]:
        """Tokenize text into shaped glyphs (with greedy 3->2->1 ligature matching)."""
        face = self.get_font(font_name) if font_name else self.get_active_font()
        out: list[tuple[str, list[str], int]] = []
        i = 0
        n = len(text)
        while i < n:
            matched = False
            if ligatures and face.ligatures:
                for length in (3, 2):
                    if i + length <= n:
                        seq = text[i : i + length]
                        if seq in face.ligatures:
                            bmp = face.ligatures[seq]
                            adv = len(bmp[0]) if bmp else face.metrics.cell_w * length
                            out.append((seq, bmp, adv))
                            i += length
                            matched = True
                            break
            if not matched:
                ch = text[i]
                bmp = face.get_glyph(ch)
                adv = face.char_widths.get(ch, len(bmp[0]) if bmp else face.metrics.cell_w)
                out.append((ch, bmp, adv))
                i += 1
        return out
