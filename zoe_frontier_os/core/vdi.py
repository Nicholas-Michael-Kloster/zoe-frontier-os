"""GEM Virtual Device Interface (VDI), GDOS ASSIGN.SYS validator, pure-Python
framebuffer + RGBA PNG encoder, MFDB raster ops, GEM 3.1 Beziers, and binary
.GEM metafile & .IMG planar RLE codecs.

Pure Python stdlib only.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from pathlib import Path
import re
import struct
from typing import Iterable, Sequence
import zlib

from .fontware import FontManager


class VDIError(RuntimeError):
    """Error raised by GEM VDI or GDOS."""


# Writing modes (vswr_mode)
MD_REPLACE = 1
MD_TRANS = 2
MD_XOR = 3
MD_ERASE = 4

# Line types (vsl_type)
LT_SOLID = 1
LT_LONGDASH = 2
LT_DOT = 3
LT_DASHDOT = 4
LT_DASH = 5
LT_DASHDOTDOT = 6
LT_USERDEF = 7

LINE_STYLE_MASKS = {
    LT_SOLID: 0xFFFF,
    LT_LONGDASH: 0xFFF0,
    LT_DOT: 0xAAAA,
    LT_DASHDOT: 0xFF18,
    LT_DASH: 0xFF00,
    LT_DASHDOTDOT: 0xF198,
}

# Line ends (vsl_ends)
LE_SQUARED = 0
LE_ARROWED = 1
LE_ROUNDED = 2

# Marker types (vsm_type)
MT_DOT = 1
MT_PLUS = 2
MT_ASTERISK = 3
MT_SQUARE = 4
MT_CROSS = 5
MT_DIAMOND = 6

# Fill interior styles (vsf_interior)
FIS_HOLLOW = 0
FIS_SOLID = 1
FIS_PATTERN = 2
FIS_HATCH = 3
FIS_USER = 4

# Text effects (vst_effects)
TXT_NORMAL = 0x00
TXT_THICKENED = 0x01
TXT_LIGHT = 0x02
TXT_SKEWED = 0x04
TXT_UNDERLINED = 0x08
TXT_OUTLINED = 0x10
TXT_SHADOWED = 0x20

# Text alignment (vst_alignment)
ALI_LEFT = 0
ALI_CENTER = 1
ALI_RIGHT = 2
ALI_BASE = 0
ALI_HALF = 1
ALI_ASCENT = 2
ALI_BOTTOM = 3
ALI_DESCENT = 4
ALI_TOP = 5

# 16 vro_cpyfm Boolean Logic Modes
ALL_WHITE = 0
S_AND_D = 1
S_AND_NOTD = 2
S_ONLY = 3
NOTS_AND_D = 4
D_ONLY = 5
S_XOR_D = 6
S_OR_D = 7
NOT_S_OR_D = 8
NOT_S_XOR_D = 9
NOT_D = 10
S_OR_NOTD = 11
NOT_S = 12
NOTS_OR_D = 13
NOT_S_AND_D = 14
ALL_BLACK = 15

# Standard GEM 16-Color Palette (RGB 0..255)
STANDARD_GEM_16_PALETTE: list[tuple[int, int, int]] = [
    (255, 255, 255),  # 0: White
    (0, 0, 0),        # 1: Black
    (255, 0, 0),      # 2: Red
    (0, 255, 0),      # 3: Green
    (0, 0, 255),      # 4: Blue
    (0, 255, 255),    # 5: Cyan
    (255, 255, 0),    # 6: Yellow
    (255, 0, 255),    # 7: Magenta
    (192, 192, 192),  # 8: Light Gray (DWHITE)
    (128, 128, 128),  # 9: Dark Gray (DBLACK)
    (170, 0, 0),      # 10: Dark Red
    (0, 170, 0),      # 11: Dark Green
    (0, 0, 170),      # 12: Dark Blue
    (0, 170, 170),    # 13: Dark Cyan
    (170, 170, 0),    # 14: Dark Yellow
    (170, 0, 170),    # 15: Dark Magenta
]

GEM5_16_PALETTE: list[tuple[int, int, int]] = [
    (255, 255, 255),
    (18, 22, 34),
    (214, 58, 74),
    (46, 176, 118),
    (44, 118, 212),
    (42, 196, 214),
    (242, 198, 56),
    (198, 76, 176),
    (224, 228, 236),
    (104, 114, 134),
    (148, 36, 48),
    (32, 122, 82),
    (28, 74, 152),
    (28, 132, 148),
    (184, 142, 28),
    (138, 46, 122),
]

# Built-in 8x8 fill patterns and hatches
_PATTERN_MASKS: dict[int, tuple[int, ...]] = {
    1: (0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF),
    2: (0x88, 0x00, 0x22, 0x00, 0x88, 0x00, 0x22, 0x00),
    3: (0xAA, 0x00, 0xAA, 0x00, 0xAA, 0x00, 0xAA, 0x00),
    4: (0xAA, 0x55, 0xAA, 0x55, 0xAA, 0x55, 0xAA, 0x55),
    5: (0xFF, 0xAA, 0xFF, 0x55, 0xFF, 0xAA, 0xFF, 0x55),
    6: (0xFF, 0xEE, 0xFF, 0xBB, 0xFF, 0xEE, 0xFF, 0xBB),
    7: (0xFF, 0xFF, 0xFE, 0xFF, 0xFF, 0xFF, 0xEF, 0xFF),
    8: (0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01),
}

_HATCH_MASKS: dict[int, tuple[int, ...]] = {
    1: (0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01),
    2: (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80),
    3: (0x81, 0x42, 0x24, 0x18, 0x18, 0x24, 0x42, 0x81),
    4: (0xFF, 0x00, 0x00, 0x00, 0xFF, 0x00, 0x00, 0x00),
    5: (0x88, 0x88, 0x88, 0x88, 0x88, 0x88, 0x88, 0x88),
    6: (0xFF, 0x88, 0x88, 0x88, 0xFF, 0x88, 0x88, 0x88),
}


def _clamp_i16(v: int) -> int:
    return max(-32768, min(32767, int(v)))


# ---------------------------------------------------------------------------
# GDOS ASSIGN.SYS Parser & Validator (GEM 2.0 Vol. 2 Appendix A)
# ---------------------------------------------------------------------------

DEFAULT_ASSIGN_SYS = """\
; Zoe Creative Intelligence Frontier OS — Default GDOS ASSIGN.SYS
01p SCREEN.SYS
  ZOEMONO.FNT
  ZOESYS.FNT
21p PRN.SYS
  ZOEMONO.FNT
31p META.SYS
"""

_DOS_STEM_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_$-]{0,7}$")
_VALID_FONT_EXTS = {".FNT", ".VGA", ".EGA", ".CGA", ".HPL", ".EPS", ".SYS"}


@dataclass
class AssignSysConfig:
    devices: dict[int, str]
    device_modes: dict[int, str]
    device_fonts: dict[int, list[str]]
    resident: dict[int, bool]


class GDOSManager:
    """GDOS ASSIGN.SYS parser & Appendix A validator."""

    def __init__(self, source: str | Path | None = None) -> None:
        self.config = self.parse_assign_sys(source)

    @classmethod
    def _validate_filename(cls, token: str, is_driver: bool) -> str:
        if ":" in token:
            raise VDIError("Drive specification not allowed in ASSIGN.SYS")
        if "\\" in token or "/" in token:
            # Strip subdirectories only if relative? Wait: GEM ASSIGN.SYS forbids drive specs;
            # check basename for 8.3 validity if pathless, or reject invalid filename
            name = token.replace("\\", "/").split("/")[-1]
        else:
            name = token
        if "." not in name:
            raise VDIError("Invalid filename encountered in ASSIGN.SYS")
        stem, ext = name.rsplit(".", 1)
        ext_up = "." + ext.upper()
        if not _DOS_STEM_RE.match(stem):
            raise VDIError("Invalid filename encountered in ASSIGN.SYS")
        if is_driver:
            if ext_up != ".SYS":
                raise VDIError("Invalid filename encountered in ASSIGN.SYS")
        else:
            if ext_up not in _VALID_FONT_EXTS:
                raise VDIError("Invalid filename encountered in ASSIGN.SYS")
        return token

    @classmethod
    def parse_assign_sys(cls, source: str | Path | None = None) -> AssignSysConfig:
        if source is None:
            text = DEFAULT_ASSIGN_SYS
        elif isinstance(source, Path) or (
            isinstance(source, str)
            and "\n" not in source
            and ("\r" not in source)
            and not re.match(r"^\s*\d+[pPrR]?(\s+|$)", source)
            and ("/" in source or "\\" in source or source.strip().lower().endswith(".sys"))
        ):
            p = Path(source)
            if not p.exists():
                raise VDIError("Unable to find ASSIGN.SYS")
            try:
                text = p.read_text(encoding="utf-8")
            except OSError as exc:
                raise VDIError("Error reading ASSIGN.SYS") from exc
            if len(text) == 0:
                raise VDIError("ASSIGN.SYS file is empty")
        else:
            text = str(source)
            if len(text) == 0:
                raise VDIError("ASSIGN.SYS file is empty")

        devices: dict[int, str] = {}
        device_modes: dict[int, str] = {}
        device_fonts: dict[int, list[str]] = {}
        resident: dict[int, bool] = {}
        current_dev: int | None = None

        for raw_line in text.splitlines():
            clean = raw_line.split(";", 1)[0].rstrip()
            if not clean.strip():
                continue

            is_indented = clean[0].isspace()
            stripped = clean.strip()

            if not is_indented:
                parts = stripped.split()
                head = parts[0]
                m = re.match(r"^(\d+)([pPrR]?)$", head)
                if m:
                    dev_id = int(m.group(1))
                    mode = m.group(2).lower() or "p"
                    if not (1 <= dev_id <= 60):
                        raise VDIError("Illegal device id in ASSIGN.SYS")
                    if len(parts) < 2:
                        raise VDIError("Partial record found in ASSIGN.SYS")
                    if len(parts) > 2:
                        raise VDIError("Error reading ASSIGN.SYS")
                    drv = cls._validate_filename(parts[1], is_driver=True)
                    devices[dev_id] = drv
                    device_modes[dev_id] = mode
                    resident[dev_id] = mode == "r"
                    device_fonts.setdefault(dev_id, [])
                    current_dev = dev_id
                    continue

                # Non-numeric unindented line: treat as font only if a device is already active
                # and it's a single font token; otherwise malformed record
                if current_dev is not None and len(parts) == 1 and "." in parts[0]:
                    font_name = cls._validate_filename(parts[0], is_driver=False)
                    device_fonts[current_dev].append(font_name)
                    continue
                raise VDIError("Error reading ASSIGN.SYS")
            else:
                if current_dev is None:
                    raise VDIError("Error reading ASSIGN.SYS")
                parts = stripped.split()
                if len(parts) != 1:
                    raise VDIError("Error reading ASSIGN.SYS")
                font_name = cls._validate_filename(parts[0], is_driver=False)
                device_fonts[current_dev].append(font_name)

        if not devices:
            raise VDIError("ASSIGN.SYS file is empty")

        return AssignSysConfig(
            devices=devices,
            device_modes=device_modes,
            device_fonts=device_fonts,
            resident=resident,
        )


# ---------------------------------------------------------------------------
# MFDB & Metafile Record
# ---------------------------------------------------------------------------

@dataclass
class MFDB:
    """GEM Memory Form Definition Block."""

    fd_addr: bytearray | int | None
    fd_w: int
    fd_h: int
    fd_wdwidth: int = 0
    fd_stand: int = 0
    fd_nplanes: int = 4
    fd_r1: int = 0
    fd_r2: int = 0
    fd_r3: int = 0

    def __post_init__(self) -> None:
        if self.fd_wdwidth <= 0 and self.fd_w > 0:
            self.fd_wdwidth = (self.fd_w + 15) // 16

    @classmethod
    def create(cls, width: int, height: int, nplanes: int = 4, stand: int = 0) -> "MFDB":
        wdwidth = (width + 15) // 16
        if stand == 1:
            # Standard planar: nplanes * height * (wdwidth * 2) bytes
            buf = bytearray(nplanes * height * wdwidth * 2)
        else:
            # Device-specific pixel-packed: 1 byte per pixel (indexed 0..255)
            buf = bytearray(width * height)
        return cls(
            fd_addr=buf,
            fd_w=width,
            fd_h=height,
            fd_wdwidth=wdwidth,
            fd_stand=stand,
            fd_nplanes=nplanes,
        )


@dataclass(frozen=True)
class GemMetaRecord:
    command: int
    subcommand: int = 0
    points: tuple[tuple[int, int], ...] = ()
    integers: tuple[int, ...] = ()

    def to_bytes(self) -> bytes:
        out = bytearray(
            struct.pack(
                "<4h",
                _clamp_i16(self.command),
                _clamp_i16(len(self.points)),
                _clamp_i16(len(self.integers)),
                _clamp_i16(self.subcommand),
            )
        )
        for px, py in self.points:
            out.extend(struct.pack("<2h", _clamp_i16(px), _clamp_i16(py)))
        for val in self.integers:
            out.extend(struct.pack("<h", _clamp_i16(val)))
        return bytes(out)


# ---------------------------------------------------------------------------
# .GEM Metafile & .IMG Bit Image Binary Codecs
# ---------------------------------------------------------------------------

def encode_gem_metafile(
    records: Sequence[GemMetaRecord],
    coord_mode: int = 2,
    extents: tuple[int, int, int, int] = (0, 0, 0, 0),
    page_tenths_mm: tuple[int, int] = (0, 0),
    coord_box: tuple[int, int, int, int] = (0, 0, 0, 0),
    flags: int = 0,
    version: int = 310,
    hdr_words: int = 15,
) -> bytes:
    """Encode records into a little-endian GEM .GEM metafile."""
    hdr_words = max(15, hdr_words)
    header = bytearray(hdr_words * 2)
    struct.pack_into(
        "<15h",
        header,
        0,
        -1,
        hdr_words,
        version,
        coord_mode,
        _clamp_i16(extents[0]),
        _clamp_i16(extents[1]),
        _clamp_i16(extents[2]),
        _clamp_i16(extents[3]),
        _clamp_i16(page_tenths_mm[0]),
        _clamp_i16(page_tenths_mm[1]),
        _clamp_i16(coord_box[0]),
        _clamp_i16(coord_box[1]),
        _clamp_i16(coord_box[2]),
        _clamp_i16(coord_box[3]),
        flags & 1,
    )
    out = bytearray(header)
    for rec in records:
        out.extend(rec.to_bytes())
    out.extend(struct.pack("<h", -1))
    return bytes(out)


def decode_gem_metafile(data: bytes) -> dict:
    """Decode a little-endian GEM .GEM metafile honoring word[1] header length."""
    if len(data) < 30:
        raise ValueError("Truncated .GEM metafile (< 30 bytes)")
    magic, hdr_words, version, coord_mode = struct.unpack_from("<4h", data, 0)
    if magic != -1:
        raise ValueError(f"Invalid .GEM magic word: {magic}")
    if hdr_words < 15:
        raise ValueError(f"Invalid .GEM header length {hdr_words} words")
    hdr_bytes = hdr_words * 2
    if hdr_bytes > len(data):
        raise ValueError("Truncated .GEM header")
    extents = struct.unpack_from("<4h", data, 8)
    page_mm = struct.unpack_from("<2h", data, 16)
    coord_box = struct.unpack_from("<4h", data, 20)
    flags = struct.unpack_from("<h", data, 28)[0]

    records: list[GemMetaRecord] = []
    pos = hdr_bytes
    saw_eof = False
    while pos + 2 <= len(data):
        cmd = struct.unpack_from("<h", data, pos)[0]
        if cmd == -1:
            pos += 2
            saw_eof = True
            break
        if pos + 8 > len(data):
            raise ValueError("Truncated .GEM item record header")
        cmd, n_pts, n_ints, subop = struct.unpack_from("<4h", data, pos)
        pos += 8
        if n_pts < 0 or n_ints < 0:
            raise ValueError("Negative .GEM point/integer count")
        needed = (n_pts * 2 + n_ints) * 2
        if pos + needed > len(data):
            raise ValueError("Truncated .GEM item record payload")
        pts = tuple(
            struct.unpack_from("<2h", data, pos + i * 4) for i in range(n_pts)
        )
        pos += n_pts * 4
        ints = struct.unpack_from(f"<{n_ints}h", data, pos) if n_ints else ()
        pos += n_ints * 2
        records.append(GemMetaRecord(cmd, subop, pts, ints))

    if not saw_eof:
        raise ValueError("Truncated .GEM item record / missing EOF marker")
    if saw_eof and pos < len(data):
        raise ValueError(
            f"Trailing garbage bytes after .GEM EOF marker ({len(data) - pos} bytes)"
        )

    return {
        "version": version,
        "hdr_words": hdr_words,
        "coord_mode": coord_mode,
        "extents": extents,
        "page_tenths_mm": page_mm,
        "coord_box": coord_box,
        "flags": flags,
        "records": records,
    }


def _rle_encode_plane_row(row_bytes: bytes, pattern_size: int = 2) -> bytes:
    """Encode a single bitplane scanline using GEM .IMG RLE opcodes."""
    out = bytearray()
    n = len(row_bytes)
    i = 0
    while i < n:
        b = row_bytes[i]
        # Solid run of 0x00 or 0xFF
        if b in (0x00, 0xFF):
            run = 1
            while i + run < n and row_bytes[i + run] == b and run < 127:
                run += 1
            if run >= 2 or n == 1:
                out.append((0x80 if b == 0xFF else 0x00) | run)
                i += run
                continue

        # Pattern run of pattern_size bytes
        if pattern_size >= 1 and i + pattern_size * 2 <= n:
            pat = row_bytes[i : i + pattern_size]
            reps = 1
            while (
                i + (reps + 1) * pattern_size <= n
                and row_bytes[i + reps * pattern_size : i + (reps + 1) * pattern_size] == pat
                and reps < 255
            ):
                reps += 1
            if reps >= 2:
                out.append(0x00)
                out.append(reps)
                out.extend(pat)
                i += reps * pattern_size
                continue

        # Literal bit string (max 255 bytes per packet)
        start = i
        i += 1
        while i < n and (i - start) < 255:
            # Stop literal run if a worthwhile solid/pattern run starts ahead
            if i + 2 < n and row_bytes[i] in (0x00, 0xFF) and row_bytes[i] == row_bytes[i + 1] == row_bytes[i + 2]:
                break
            i += 1
        lit_len = i - start
        out.append(0x80)
        out.append(lit_len)
        out.extend(row_bytes[start:i])
    return bytes(out)


def encode_gem_img(
    framebuffer: bytearray | bytes,
    width: int,
    height: int,
    planes: int = 4,
    pattern_size: int = 2,
    pw: int = 85,
    ph: int = 85,
    grayscale: bool = False,
) -> bytes:
    """Encode an indexed pixel buffer into big-endian GEM .IMG planar RLE."""
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive")
    if planes not in (1, 4, 8):
        raise ValueError("planes must be 1, 4, or 8")
    if not isinstance(pattern_size, int) or isinstance(pattern_size, bool) or pattern_size <= 0:
        raise ValueError("pattern_size must be a positive integer")
    if len(framebuffer) < width * height:
        raise ValueError("Framebuffer smaller than width * height")

    hdr_words = 9 if grayscale else 8
    header = struct.pack(
        ">8H",
        1,
        hdr_words,
        planes,
        pattern_size,
        pw,
        ph,
        width,
        height,
    )
    if grayscale:
        header += struct.pack(">H", 1)

    row_byte_len = (width + 7) // 8
    out = bytearray(header)

    def build_scanline_planes(y: int) -> bytes:
        row_off = y * width
        plane_bytes = bytearray()
        for p in range(planes):
            bit_mask = 1 << p
            raw_row = bytearray(row_byte_len)
            for x in range(width):
                if framebuffer[row_off + x] & bit_mask:
                    raw_row[x >> 3] |= 0x80 >> (x & 7)
            plane_bytes.extend(_rle_encode_plane_row(bytes(raw_row), pattern_size))
        return bytes(plane_bytes)

    y = 0
    while y < height:
        encoded_line = build_scanline_planes(y)
        # Vertical repeat compression across identical consecutive scanlines
        reps = 1
        row_a = framebuffer[y * width : (y + 1) * width]
        while y + reps < height and reps < 255:
            row_b = framebuffer[(y + reps) * width : (y + reps + 1) * width]
            if row_b != row_a:
                break
            reps += 1
        if reps > 1:
            out.extend(bytes((0x00, 0x00, 0xFF, reps)))
        out.extend(encoded_line)
        y += reps

    return bytes(out)


def decode_gem_img(data: bytes) -> dict:
    """Decode big-endian GEM .IMG planar RLE with strict bounds checks."""
    if len(data) < 16:
        raise ValueError("Truncated .IMG header (< 16 bytes)")
    version, hdr_words, planes, pat_len, pw, ph, width, height = struct.unpack_from(
        ">8H", data, 0
    )
    if version != 1 or hdr_words < 8 or hdr_words * 2 > len(data):
        raise ValueError("Invalid .IMG header")
    if planes not in (1, 4, 8) or width <= 0 or height <= 0 or pat_len <= 0:
        raise ValueError("Invalid .IMG dimensions or plane count")
    grayscale = False
    if hdr_words >= 9:
        grayscale = bool(struct.unpack_from(">H", data, 16)[0] & 1)

    row_bytes = (width + 7) // 8
    pixels = bytearray(width * height)
    pos = hdr_words * 2
    y = 0

    while y < height:
        if pos >= len(data):
            raise ValueError(f"Truncated .IMG stream at scanline {y}")
        vrep = 1
        if (
            pos + 4 <= len(data)
            and data[pos] == 0x00
            and data[pos + 1] == 0x00
            and data[pos + 2] == 0xFF
        ):
            vrep = data[pos + 3]
            if vrep == 0:
                raise ValueError("Invalid vertical repeat count 0 in .IMG")
            pos += 4

        plane_rows: list[bytes] = []
        for _ in range(planes):
            decoded = bytearray()
            while len(decoded) < row_bytes:
                if pos >= len(data):
                    raise ValueError("Truncated .IMG scanline packet")
                opcode = data[pos]
                pos += 1
                if opcode == 0x00:
                    if pos + 1 + pat_len > len(data):
                        raise ValueError("Truncated .IMG pattern run")
                    count = data[pos]
                    pos += 1
                    pat = data[pos : pos + pat_len]
                    pos += pat_len
                    if count == 0:
                        raise ValueError("Invalid 0 count in .IMG pattern run")
                    decoded.extend(pat * count)
                elif opcode == 0x80:
                    if pos >= len(data):
                        raise ValueError("Truncated .IMG bit-string length")
                    count = data[pos]
                    pos += 1
                    if pos + count > len(data):
                        raise ValueError("Truncated .IMG bit-string literal payload")
                    decoded.extend(data[pos : pos + count])
                    pos += count
                else:
                    fill_val = 0xFF if (opcode & 0x80) else 0x00
                    run_len = opcode & 0x7F
                    decoded.extend(bytes((fill_val,)) * run_len)
            if len(decoded) != row_bytes:
                raise ValueError(
                    f"Decoded .IMG plane width {len(decoded)} != expected {row_bytes}"
                )
            plane_rows.append(bytes(decoded))

        # Combine planes into indexed pixels for vrep scanlines
        scan_pixels = bytearray(width)
        for p, prow in enumerate(plane_rows):
            bit_val = 1 << p
            for x in range(width):
                if (prow[x >> 3] >> (7 - (x & 7))) & 1:
                    scan_pixels[x] |= bit_val

        for _ in range(vrep):
            if y >= height:
                break
            pixels[y * width : (y + 1) * width] = scan_pixels
            y += 1

    return {
        "version": version,
        "hdr_words": hdr_words,
        "planes": planes,
        "pattern_size": pat_len,
        "pw": pw,
        "ph": ph,
        "width": width,
        "height": height,
        "grayscale": grayscale,
        "pixels": pixels,
    }


# ---------------------------------------------------------------------------
# Pure-Python PNG Encoder
# ---------------------------------------------------------------------------

def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)


def encode_rgba_png(rgba_rows: Sequence[bytes], width: int, height: int) -> bytes:
    raw = bytearray()
    for row in rgba_rows:
        raw.append(0)  # Filter type 0 (None)
        raw.extend(row)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


# ---------------------------------------------------------------------------
# VDIWorkstation
# ---------------------------------------------------------------------------

class _WorkstationOrStaticMethod:
    """Descriptor allowing load_gem_bytes/load_img_bytes both statically and on instances."""

    def __init__(self, func):
        self.func = func

    def __get__(self, instance, owner=None):
        if instance is None:
            return lambda data: self.func(None, data)
        return lambda data: self.func(instance, data)


class VDIWorkstation:
    """Device-independent GEM VDI Workstation with pure-Python framebuffer."""

    def __init__(
        self,
        width: int = 800,
        height: int = 600,
        device_id: int = 1,
        assign_sys: str | Path | None = None,
        font_manager: FontManager | None = None,
    ) -> None:
        if width <= 0 or height <= 0:
            raise VDIError("Workstation width and height must be positive")
        self.gdos = GDOSManager(assign_sys)
        if device_id not in self.gdos.config.devices and assign_sys is not None:
            if not (1 <= device_id <= 60):
                raise VDIError("Illegal device id in ASSIGN.SYS")
        self.width = int(width)
        self.height = int(height)
        self.device_id = int(device_id)
        self.font_manager = font_manager if font_manager is not None else FontManager()

        self.framebuffer = bytearray(self.width * self.height)
        self.palette: list[tuple[int, int, int]] = list(STANDARD_GEM_16_PALETTE) + [
            ((i * 37) % 256, (i * 73) % 256, (i * 113) % 256) for i in range(16, 256)
        ]

        self.coord_mode: str = "RC"  # "RC" or "NDC"
        self.clip_enabled: bool = False
        self.clip_rect: tuple[int, int, int, int] = (0, 0, self.width - 1, self.height - 1)

        # Attribute defaults
        self.writing_mode: int = MD_REPLACE
        self.bg_color: int = 0
        self.line_type: int = LT_SOLID
        self.line_width: int = 1
        self.line_color: int = 1
        self.line_ends: tuple[int, int] = (LE_SQUARED, LE_SQUARED)
        self.line_udsty: int = 0xFFFF
        self.marker_type: int = MT_ASTERISK
        self.marker_height: int = 10
        self.marker_color: int = 1
        self.fill_interior: int = FIS_SOLID
        self.fill_style: int = 1
        self.fill_color: int = 1
        self.fill_perimeter: int = 1
        self.fill_udpat: list[int] = [0xFFFF] * 16
        self.text_font: str | int = "ZoeMono"
        self.text_height: int = 18
        self.text_color: int = 1
        self.text_effects: int = TXT_NORMAL
        self.text_rotation: int = 0
        self.text_align: tuple[int, int] = (ALI_LEFT, ALI_TOP)
        self.bez_enabled: bool = True
        self.bez_qual: int = 100

        # Workstation handles & metafile state
        self._physical_open: bool = True
        self._next_handle: int = 2
        self._virtual_handles: dict[int, dict] = {}
        self.metafile_records: list[GemMetaRecord] = []
        self._meta_filename: str = "GEMFILE.GEM"
        self._meta_extents: tuple[int, int, int, int] | None = None
        self._meta_pagesize: tuple[int, int] = (0, 0)
        self._meta_coord_box: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._has_drawn: bool = False
        self._fonts_loaded: int = 0

    def _snapshot_attrs(self) -> dict:
        return {
            "coord_mode": self.coord_mode,
            "clip_enabled": self.clip_enabled,
            "clip_rect": self.clip_rect,
            "writing_mode": self.writing_mode,
            "bg_color": self.bg_color,
            "line_type": self.line_type,
            "line_width": self.line_width,
            "line_color": self.line_color,
            "line_ends": self.line_ends,
            "line_udsty": self.line_udsty,
            "marker_type": self.marker_type,
            "marker_height": self.marker_height,
            "marker_color": self.marker_color,
            "fill_interior": self.fill_interior,
            "fill_style": self.fill_style,
            "fill_color": self.fill_color,
            "fill_perimeter": self.fill_perimeter,
            "fill_udpat": list(self.fill_udpat),
            "text_font": self.text_font,
            "text_height": self.text_height,
            "text_color": self.text_color,
            "text_effects": self.text_effects,
            "text_rotation": self.text_rotation,
            "text_align": self.text_align,
        }

    # --- Lifecycle ---
    def v_opnwk(self, work_in: Sequence[int] | None = None) -> tuple[int, list[int]]:
        self._physical_open = True
        self._has_drawn = False
        self.metafile_records.clear()
        self._meta_extents = None
        if work_in and len(work_in) > 10:
            self.set_coord_mode("NDC" if work_in[10] == 0 else "RC")
        return 1, self.vq_extnd(0)

    def v_opnvwk(
        self, phys_handle: int = 1, work_in: Sequence[int] | None = None
    ) -> tuple[int, list[int]]:
        if not self._physical_open or phys_handle != 1:
            raise VDIError("Physical workstation not open")
        h = self._next_handle
        self._next_handle += 1
        snap = self._snapshot_attrs()
        if work_in and len(work_in) > 10:
            snap["coord_mode"] = "NDC" if work_in[10] == 0 else "RC"
        self._virtual_handles[h] = snap
        return h, self.vq_extnd(0)

    def v_clswk(self, handle: int = 1) -> None:
        if handle == 1:
            self._physical_open = False
            self._virtual_handles.clear()

    def v_clsvwk(self, handle: int) -> None:
        self._virtual_handles.pop(handle, None)

    def v_clrwk(self) -> None:
        bg = self.bg_color & 0xFF
        self.framebuffer[:] = bytes((bg,)) * (self.width * self.height)
        self.metafile_records.append(GemMetaRecord(3))

    def v_updwk(self) -> None:
        self.metafile_records.append(GemMetaRecord(4))

    def vq_extnd(self, flag: int = 0) -> list[int]:
        out = [0] * 57
        if flag == 0:
            out[0] = self.width - 1
            out[1] = self.height - 1
            out[2] = 0
            out[3] = 85
            out[4] = 85
            out[5] = 1
            out[6] = 7
            out[7] = 6
            out[8] = 8
            out[9] = 6
            out[10] = 10
            out[11] = 1
            out[12] = 1
            out[13] = 16
            out[14] = 1495
        else:
            out[0] = 4  # raster screen
            out[1] = 16
            out[4] = 4  # bitplanes
            out[5] = 1  # CLUT
            out[28] = 0x0002 if self.bez_enabled else 0  # Bezier bit 1
        return out

    # --- Coordinates & Clipping ---
    def set_coord_mode(self, mode: str) -> None:
        m = mode.upper()
        if m not in ("RC", "NDC"):
            raise VDIError(f"Unsupported coordinate mode {mode!r}; expected 'RC' or 'NDC'")
        self.coord_mode = m

    def _to_rc(self, x: float, y: float) -> tuple[int, int]:
        if self.coord_mode == "RC":
            return (int(round(x)), int(round(y)))
        rx = int(round((x / 32767.0) * (self.width - 1)))
        ry = int(round((1.0 - (y / 32767.0)) * (self.height - 1)))
        return (rx, ry)

    def _to_rc_pts(self, pts: Sequence[tuple[float, float]]) -> list[tuple[int, int]]:
        return [self._to_rc(x, y) for x, y in pts]

    def vs_clip(
        self, enabled: bool, rect: tuple[float, float, float, float] | None = None
    ) -> None:
        self.clip_enabled = bool(enabled)
        if rect is not None:
            x1, y1 = self._to_rc(rect[0], rect[1])
            x2, y2 = self._to_rc(rect[2], rect[3])
            lx, rx = min(x1, x2), max(x1, x2)
            ty, by = min(y1, y2), max(y1, y2)
            self.clip_rect = (
                max(0, lx),
                max(0, ty),
                min(self.width - 1, rx),
                min(self.height - 1, by),
            )
        self.metafile_records.append(
            GemMetaRecord(
                129,
                0,
                ((self.clip_rect[0], self.clip_rect[1]), (self.clip_rect[2], self.clip_rect[3])),
                (1 if self.clip_enabled else 0,),
            )
        )

    # --- Attributes ---
    def vswr_mode(self, mode: int) -> int:
        if mode not in (MD_REPLACE, MD_TRANS, MD_XOR, MD_ERASE):
            raise VDIError(f"Invalid writing mode {mode}")
        self.writing_mode = mode
        self.metafile_records.append(GemMetaRecord(32, 0, (), (mode,)))
        return mode

    def vs_bkcolor(self, idx: int) -> int:
        self.bg_color = idx & 0xFF
        return self.bg_color

    def vs_color(self, idx: int, rgb1000: tuple[int, int, int]) -> None:
        if not (0 <= idx < 256):
            raise VDIError(f"Color index {idx} out of range 0..255")
        r = max(0, min(255, int(round(rgb1000[0] * 255 / 1000.0))))
        g = max(0, min(255, int(round(rgb1000[1] * 255 / 1000.0))))
        b = max(0, min(255, int(round(rgb1000[2] * 255 / 1000.0))))
        self.palette[idx] = (r, g, b)
        self.metafile_records.append(
            GemMetaRecord(14, 0, (), (idx, int(rgb1000[0]), int(rgb1000[1]), int(rgb1000[2])))
        )

    def vq_color(self, idx: int, set_flag: int = 0) -> tuple[int, int, int]:
        if not (0 <= idx < 256):
            raise VDIError(f"Color index {idx} out of range 0..255")
        r, g, b = self.palette[idx]
        return (
            int(round(r * 1000 / 255.0)),
            int(round(g * 1000 / 255.0)),
            int(round(b * 1000 / 255.0)),
        )

    def vsl_color(self, idx: int) -> int:
        self.line_color = idx & 0xFF
        self.metafile_records.append(GemMetaRecord(17, 0, (), (self.line_color,)))
        return self.line_color

    def vsl_type(self, ltype: int) -> int:
        self.line_type = int(ltype)
        self.metafile_records.append(GemMetaRecord(15, 0, (), (self.line_type,)))
        return self.line_type

    def vsl_width(self, width: int) -> int:
        self.line_width = max(1, int(width))
        self.metafile_records.append(GemMetaRecord(16, 0, ((self.line_width, 0),), ()))
        return self.line_width

    def vsl_ends(self, beg: int, end: int) -> tuple[int, int]:
        self.line_ends = (int(beg), int(end))
        self.metafile_records.append(GemMetaRecord(108, 0, (), self.line_ends))
        return self.line_ends

    def vsl_udsty(self, pattern: int) -> int:
        self.line_udsty = pattern & 0xFFFF
        self.metafile_records.append(GemMetaRecord(113, 0, (), (self.line_udsty,)))
        return self.line_udsty

    def vsm_color(self, idx: int) -> int:
        self.marker_color = idx & 0xFF
        self.metafile_records.append(GemMetaRecord(20, 0, (), (self.marker_color,)))
        return self.marker_color

    def vsm_type(self, mtype: int) -> int:
        self.marker_type = int(mtype)
        self.metafile_records.append(GemMetaRecord(18, 0, (), (self.marker_type,)))
        return self.marker_type

    def vsm_height(self, height: int) -> int:
        self.marker_height = max(1, int(height))
        self.metafile_records.append(GemMetaRecord(19, 0, ((0, self.marker_height),), ()))
        return self.marker_height

    def vsf_interior(self, style: int) -> int:
        self.fill_interior = int(style)
        self.metafile_records.append(GemMetaRecord(23, 0, (), (self.fill_interior,)))
        return self.fill_interior

    def vsf_style(self, idx: int) -> int:
        self.fill_style = int(idx)
        self.metafile_records.append(GemMetaRecord(24, 0, (), (self.fill_style,)))
        return self.fill_style

    def vsf_color(self, idx: int) -> int:
        self.fill_color = idx & 0xFF
        self.metafile_records.append(GemMetaRecord(25, 0, (), (self.fill_color,)))
        return self.fill_color

    def vsf_perimeter(self, flag: int) -> int:
        self.fill_perimeter = 1 if flag else 0
        self.metafile_records.append(GemMetaRecord(104, 0, (), (self.fill_perimeter,)))
        return self.fill_perimeter

    def vsf_udpat(self, words: Sequence[int]) -> list[int]:
        pat = [int(words[i % len(words)]) & 0xFFFF for i in range(16)] if words else [0xFFFF] * 16
        self.fill_udpat = pat
        self.metafile_records.append(GemMetaRecord(112, 0, (), tuple(pat)))
        return list(pat)

    def vst_font(self, font_id_or_name: str | int) -> int:
        face = self.font_manager.get_font(font_id_or_name)
        self.text_font = face.name
        self.font_manager.switch_font(face.name)
        self.metafile_records.append(GemMetaRecord(21, 0, (), (face.font_id,)))
        return face.font_id

    def vst_height(self, height: int) -> int:
        self.text_height = max(4, int(height))
        self.metafile_records.append(GemMetaRecord(12, 0, ((0, self.text_height),), ()))
        return self.text_height

    def vst_point(self, pt: int) -> int:
        self.text_height = max(6, int(round(pt * 96 / 72)))
        self.metafile_records.append(GemMetaRecord(107, 0, (), (int(pt),)))
        return int(pt)

    def vst_color(self, idx: int) -> int:
        self.text_color = idx & 0xFF
        self.metafile_records.append(GemMetaRecord(22, 0, (), (self.text_color,)))
        return self.text_color

    def vst_effects(self, mask: int) -> int:
        self.text_effects = int(mask)
        self.metafile_records.append(GemMetaRecord(106, 0, (), (self.text_effects,)))
        return self.text_effects

    def vst_rotation(self, tenths_deg: int) -> int:
        self.text_rotation = int(tenths_deg) % 3600
        self.metafile_records.append(GemMetaRecord(13, 0, (), (self.text_rotation,)))
        return self.text_rotation

    def vst_alignment(self, h_align: int, v_align: int) -> tuple[int, int]:
        self.text_align = (int(h_align), int(v_align))
        self.metafile_records.append(GemMetaRecord(39, 0, (), self.text_align))
        return self.text_align

    def vst_load_fonts(self, select: int = 0) -> int:
        self._fonts_loaded = len(self.font_manager.list_fonts())
        return self._fonts_loaded

    def vst_unload_fonts(self, select: int = 0) -> None:
        self._fonts_loaded = 0

    # --- Low-level Pixel & Primitive Rendering ---
    def _in_clip(self, x: int, y: int) -> bool:
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return False
        if self.clip_enabled:
            cx1, cy1, cx2, cy2 = self.clip_rect
            return cx1 <= x <= cx2 and cy1 <= y <= cy2
        return True

    def _put_pixel(self, x: int, y: int, color_idx: int, bit_on: bool = True) -> None:
        if not self._in_clip(x, y):
            return
        idx = y * self.width + x
        mode = self.writing_mode
        c = color_idx & 0xFF
        if mode == MD_REPLACE:
            self.framebuffer[idx] = c if bit_on else (self.bg_color & 0xFF)
        elif mode == MD_TRANS:
            if bit_on:
                self.framebuffer[idx] = c
        elif mode == MD_XOR:
            if bit_on:
                self.framebuffer[idx] ^= c if c != 0 else 1
        elif mode == MD_ERASE:
            if not bit_on:
                self.framebuffer[idx] = c

    def _fill_pattern_on(self, x: int, y: int) -> bool:
        fi = self.fill_interior
        if fi == FIS_HOLLOW:
            return False
        if fi == FIS_SOLID:
            return True
        if fi == FIS_PATTERN:
            mask = _PATTERN_MASKS.get(self.fill_style, _PATTERN_MASKS[4])
            return bool((mask[y & 7] >> (7 - (x & 7))) & 1)
        if fi == FIS_HATCH:
            mask = _HATCH_MASKS.get(self.fill_style, _HATCH_MASKS[1])
            return bool((mask[y & 7] >> (7 - (x & 7))) & 1)
        if fi == FIS_USER:
            word = self.fill_udpat[y & 15]
            return bool((word >> (15 - (x & 15))) & 1)
        return True

    def _stamp_disk(self, cx: int, cy: int, radius: int, color_idx: int) -> None:
        if radius <= 0:
            self._put_pixel(cx, cy, color_idx, True)
            return
        r2 = radius * radius
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if dx * dx + dy * dy <= r2:
                    self._put_pixel(cx + dx, cy + dy, color_idx, True)

    def _draw_line_rc(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        color_idx: int,
        styled: bool = True,
        width: int | None = None,
        xor_toggled: set[tuple[int, int]] | None = None,
    ) -> None:
        w = self.line_width if width is None else width
        mask = (
            self.line_udsty
            if self.line_type == LT_USERDEF
            else LINE_STYLE_MASKS.get(self.line_type, 0xFFFF)
        )
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        x, y = x0, y0
        step = 0
        rad = max(0, (w - 1) // 2)
        while True:
            bit_on = True if not styled else bool((mask >> (15 - (step & 15))) & 1)
            if bit_on:
                if rad == 0:
                    if xor_toggled is not None and self.writing_mode == MD_XOR:
                        pos = (x, y)
                        if pos not in xor_toggled:
                            xor_toggled.add(pos)
                            self._put_pixel(x, y, color_idx, True)
                    else:
                        self._put_pixel(x, y, color_idx, True)
                else:
                    self._stamp_disk(x, y, rad, color_idx)
            elif self.writing_mode in (MD_REPLACE, MD_ERASE):
                self._put_pixel(x, y, color_idx, False)
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x += sx
            if e2 <= dx:
                err += dx
                y += sy
            step += 1

    def _draw_arrowhead(self, tip: tuple[int, int], prev: tuple[int, int], color_idx: int) -> None:
        dx = tip[0] - prev[0]
        dy = tip[1] - prev[1]
        length = math.hypot(dx, dy)
        if length < 1e-6:
            return
        ux, uy = dx / length, dy / length
        size = max(6, self.line_width * 4)
        bx = tip[0] - ux * size
        by = tip[1] - uy * size
        px, py = -uy * (size * 0.45), ux * (size * 0.45)
        p1 = (int(round(bx + px)), int(round(by + py)))
        p2 = (int(round(bx - px)), int(round(by - py)))
        self._draw_line_rc(tip[0], tip[1], p1[0], p1[1], color_idx, styled=False, width=1)
        self._draw_line_rc(tip[0], tip[1], p2[0], p2[1], color_idx, styled=False, width=1)

    def _fill_polygons_rc(
        self, polygons: Sequence[Sequence[tuple[int, int]]], draw_perimeter: bool = True
    ) -> None:
        valid_polys = [pts for pts in polygons if len(pts) >= 3]
        if not valid_polys:
            return
        xor_toggled: set[tuple[int, int]] | None = (
            set() if self.writing_mode == MD_XOR else None
        )
        if self.fill_interior != FIS_HOLLOW:
            edges: list[tuple[int, int, float, float]] = []
            min_y = self.height
            max_y = -1
            for pts in valid_polys:
                n = len(pts)
                for i in range(n):
                    x0, y0 = pts[i]
                    x1, y1 = pts[(i + 1) % n]
                    if y0 == y1:
                        continue
                    if y0 < y1:
                        ymin, ymax, x_start = y0, y1, float(x0)
                        inv_slope = (x1 - x0) / float(y1 - y0)
                    else:
                        ymin, ymax, x_start = y1, y0, float(x1)
                        inv_slope = (x0 - x1) / float(y0 - y1)
                    edges.append((ymin, ymax, x_start, inv_slope))
                    min_y = min(min_y, ymin)
                    max_y = max(max_y, ymax)

            if edges:
                y_lo = max(0, min_y)
                y_hi = min(self.height - 1, max_y - 1)
                if self.clip_enabled:
                    y_lo = max(y_lo, self.clip_rect[1])
                    y_hi = min(y_hi, self.clip_rect[3])
                for y in range(y_lo, y_hi + 1):
                    xs: list[float] = []
                    for ymin, ymax, x_start, inv_slope in edges:
                        if ymin <= y < ymax:
                            xs.append(x_start + (y - ymin) * inv_slope)
                    xs.sort()
                    for k in range(0, len(xs) - 1, 2):
                        xl = max(0, int(math.ceil(xs[k])))
                        xr = min(self.width - 1, int(math.floor(xs[k + 1])))
                        if self.clip_enabled:
                            xl = max(xl, self.clip_rect[0])
                            xr = min(xr, self.clip_rect[2])
                        for x in range(xl, xr + 1):
                            if self._fill_pattern_on(x, y):
                                if xor_toggled is not None:
                                    pos = (x, y)
                                    if pos in xor_toggled:
                                        continue
                                    xor_toggled.add(pos)
                                self._put_pixel(x, y, self.fill_color, True)

        if draw_perimeter and self.fill_perimeter:
            for pts in valid_polys:
                n = len(pts)
                for i in range(n):
                    p0 = pts[i]
                    p1 = pts[(i + 1) % n]
                    self._draw_line_rc(
                        p0[0], p0[1], p1[0], p1[1],
                        self.fill_color, styled=False, width=1,
                        xor_toggled=xor_toggled,
                    )

    def _fill_polygon_rc(self, pts: Sequence[tuple[int, int]], draw_perimeter: bool = True) -> None:
        self._fill_polygons_rc([pts], draw_perimeter=draw_perimeter)

    # --- Output Primitives ---
    def v_pline(self, pts: Sequence[tuple[float, float]]) -> None:
        if len(pts) < 2:
            return
        self._has_drawn = True
        rc_pts = self._to_rc_pts(pts)
        for i in range(len(rc_pts) - 1):
            self._draw_line_rc(
                rc_pts[i][0], rc_pts[i][1], rc_pts[i + 1][0], rc_pts[i + 1][1], self.line_color
            )
        if self.line_ends[0] == LE_ARROWED:
            self._draw_arrowhead(rc_pts[0], rc_pts[1], self.line_color)
        if self.line_ends[1] == LE_ARROWED:
            self._draw_arrowhead(rc_pts[-1], rc_pts[-2], self.line_color)
        self.metafile_records.append(GemMetaRecord(6, 0, tuple(rc_pts), ()))

    def v_pmarker(self, pts: Sequence[tuple[float, float]]) -> None:
        if not pts:
            return
        self._has_drawn = True
        rc_pts = self._to_rc_pts(pts)
        r = max(1, self.marker_height // 2)
        c = self.marker_color
        mt = self.marker_type
        for mx, my in rc_pts:
            if mt == MT_DOT:
                self._put_pixel(mx, my, c, True)
            elif mt == MT_PLUS:
                self._draw_line_rc(mx - r, my, mx + r, my, c, styled=False, width=1)
                self._draw_line_rc(mx, my - r, mx, my + r, c, styled=False, width=1)
            elif mt == MT_ASTERISK:
                self._draw_line_rc(mx - r, my, mx + r, my, c, styled=False, width=1)
                self._draw_line_rc(mx, my - r, mx, my + r, c, styled=False, width=1)
                self._draw_line_rc(mx - r, my - r, mx + r, my + r, c, styled=False, width=1)
                self._draw_line_rc(mx - r, my + r, mx + r, my - r, c, styled=False, width=1)
            elif mt == MT_SQUARE:
                self._draw_line_rc(mx - r, my - r, mx + r, my - r, c, styled=False, width=1)
                self._draw_line_rc(mx + r, my - r, mx + r, my + r, c, styled=False, width=1)
                self._draw_line_rc(mx + r, my + r, mx - r, my + r, c, styled=False, width=1)
                self._draw_line_rc(mx - r, my + r, mx - r, my - r, c, styled=False, width=1)
            elif mt == MT_CROSS:
                self._draw_line_rc(mx - r, my - r, mx + r, my + r, c, styled=False, width=1)
                self._draw_line_rc(mx - r, my + r, mx + r, my - r, c, styled=False, width=1)
            elif mt == MT_DIAMOND:
                self._draw_line_rc(mx, my - r, mx + r, my, c, styled=False, width=1)
                self._draw_line_rc(mx + r, my, mx, my + r, c, styled=False, width=1)
                self._draw_line_rc(mx, my + r, mx - r, my, c, styled=False, width=1)
                self._draw_line_rc(mx - r, my, mx, my - r, c, styled=False, width=1)
        self.metafile_records.append(GemMetaRecord(7, 0, tuple(rc_pts), ()))

    def _render_text_rc(
        self,
        x: float,
        y: float,
        text: str,
        per_token_extra: Sequence[int] | None = None,
    ) -> tuple[int, int]:
        rx, ry = self._to_rc(x, y)
        face = self.font_manager.get_font(self.text_font)
        tokens = self.font_manager.shape_text(text, font_name=face.name, ligatures=True)
        cell_h = face.metrics.cell_h
        scale = max(1.0, self.text_height / max(1, cell_h))
        advs = [int(round(adv * scale)) for _, _, adv in tokens]
        if per_token_extra is not None:
            advs = [
                a + (per_token_extra[i] if i < len(per_token_extra) else 0)
                for i, a in enumerate(advs)
            ]
        total_w = sum(advs)

        # Horizontal & vertical alignment
        h_align, v_align = self.text_align
        h_off = 0.0
        if h_align == ALI_CENTER:
            h_off = -total_w * 0.5
        elif h_align == ALI_RIGHT:
            h_off = -float(total_w)

        v_off = 0.0
        if v_align == ALI_BASE:
            v_off = -face.metrics.top * scale
        elif v_align == ALI_HALF:
            v_off = -face.metrics.half * scale
        elif v_align == ALI_ASCENT:
            v_off = -face.metrics.ascent * scale
        elif v_align == ALI_BOTTOM:
            v_off = -cell_h * scale

        rot_tenths = self.text_rotation % 3600
        rot_deg = rot_tenths // 10 if rot_tenths % 10 == 0 else -1
        if rot_deg == 0:
            cur_x = float(rx + int(round(h_off)))
            cur_y = float(ry + int(round(v_off)))
            ca, sa = 1.0, 0.0
        elif rot_deg == 90:
            cur_x = float(rx + int(round(v_off)))
            cur_y = float(ry - int(round(h_off)))
            ca, sa = 0.0, 1.0
        elif rot_deg == 180:
            cur_x = float(rx - int(round(h_off)))
            cur_y = float(ry - int(round(v_off)))
            ca, sa = -1.0, 0.0
        elif rot_deg == 270:
            cur_x = float(rx - int(round(v_off)))
            cur_y = float(ry + int(round(h_off)))
            ca, sa = 0.0, -1.0
        else:
            rad = math.radians(rot_tenths / 10.0)
            ca, sa = math.cos(rad), math.sin(rad)
            cur_x = rx + h_off * ca + v_off * sa
            cur_y = ry - h_off * sa + v_off * ca

        eff = self.text_effects
        for (_tok, bmp, _adv), step_adv in zip(tokens, advs):
            gw = len(bmp[0]) if bmp else face.metrics.cell_w
            gh = len(bmp)
            sh_w = int(round(gw * scale))
            sh_h = int(round(gh * scale))

            def sample(gx: int, gy: int) -> bool:
                if gx < 0 or gy < 0 or gx >= sh_w or gy >= sh_h:
                    return False
                sgx = min(gw - 1, int(gx / scale))
                sgy = min(gh - 1, int(gy / scale))
                return bmp[sgy][sgx] == "#"

            def thick_sample(gx: int, gy: int) -> bool:
                s = sample(gx, gy)
                if (eff & TXT_THICKENED) and not s and gx > 0:
                    s = sample(gx - 1, gy)
                return s

            ix0 = int(round(cur_x))
            iy0 = int(round(cur_y))
            for gy in range(sh_h):
                skew_dx = ((sh_h - gy) // 3) if (eff & TXT_SKEWED) else 0
                for gx in range(sh_w):
                    on = thick_sample(gx, gy)
                    if eff & TXT_OUTLINED:
                        is_edge = (
                            not on
                            and (
                                thick_sample(gx - 1, gy)
                                or thick_sample(gx + 1, gy)
                                or thick_sample(gx, gy - 1)
                                or thick_sample(gx, gy + 1)
                            )
                        )
                        on = is_edge
                    if (eff & TXT_LIGHT) and ((gx + gy) & 1):
                        on = False
                    if (eff & TXT_UNDERLINED) and gy >= sh_h - max(1, int(scale)):
                        on = True

                    if on:
                        px_local = gx + skew_dx
                        py_local = gy
                        if rot_deg == 0:
                            px, py = ix0 + px_local, iy0 + py_local
                        elif rot_deg == 90:
                            px, py = ix0 + py_local, iy0 - px_local
                        elif rot_deg == 180:
                            px, py = ix0 - px_local, iy0 - py_local
                        elif rot_deg == 270:
                            px, py = ix0 - py_local, iy0 + px_local
                        else:
                            px = int(round(cur_x + px_local * ca + py_local * sa))
                            py = int(round(cur_y - px_local * sa + py_local * ca))
                        self._put_pixel(px, py, self.text_color, True)
                        if (eff & TXT_SHADOWED) and not (eff & TXT_OUTLINED):
                            self._put_pixel(px + 1, py + 1, self.text_color, True)

            if rot_deg == 0:
                cur_x += step_adv
            elif rot_deg == 90:
                cur_y -= step_adv
            elif rot_deg == 180:
                cur_x -= step_adv
            elif rot_deg == 270:
                cur_y += step_adv
            else:
                cur_x += step_adv * ca
                cur_y -= step_adv * sa

        return rx, ry

    def v_gtext(self, x: float, y: float, text: str) -> None:
        if not text:
            return
        self._has_drawn = True
        rx, ry = self._render_text_rc(x, y, text)
        ints = tuple(ord(ch) for ch in text[:120])
        self.metafile_records.append(GemMetaRecord(8, 0, ((rx, ry),), ints))

    def v_justified(
        self,
        x: float,
        y: float,
        text: str,
        length: int,
        word_space: int = 1,
        char_space: int = 1,
    ) -> None:
        if not text:
            return
        self._has_drawn = True
        face = self.font_manager.get_font(self.text_font)
        tokens = self.font_manager.shape_text(text, font_name=face.name, ligatures=True)
        scale = max(1.0, self.text_height / max(1, face.metrics.cell_h))
        base_advs = [int(round(adv * scale)) for _, _, adv in tokens]
        natural_width = sum(base_advs)
        target_len_px = (
            int(round((length / 32767.0) * (self.width - 1)))
            if self.coord_mode == "NDC"
            else int(round(length))
        )

        per_token_extra = [0] * len(tokens)
        extra = target_len_px - natural_width
        if extra > 0 and len(tokens) > 1:
            space_indices = [i for i, (tok, _, _) in enumerate(tokens) if tok.isspace()]
            char_indices = list(range(len(tokens) - 1))
            word_extra = 0
            char_extra = 0
            if word_space and space_indices:
                if char_space:
                    word_extra = (extra * 2) // 3
                    char_extra = extra - word_extra
                else:
                    word_extra = extra
            elif char_space:
                char_extra = extra

            if word_extra > 0 and space_indices:
                q, rem = divmod(word_extra, len(space_indices))
                for k, idx in enumerate(space_indices):
                    per_token_extra[idx] += q + (1 if k < rem else 0)
            if char_extra > 0 and char_indices:
                q, rem = divmod(char_extra, len(char_indices))
                for k, idx in enumerate(char_indices):
                    per_token_extra[idx] += q + (1 if k < rem else 0)

        rx, ry = self._render_text_rc(x, y, text, per_token_extra=per_token_extra)
        ints = (1 if word_space else 0, 1 if char_space else 0) + tuple(
            ord(ch) for ch in text[:120]
        )
        self.metafile_records.append(
            GemMetaRecord(11, 10, ((rx, ry), (target_len_px, 0)), ints)
        )

    def v_fillarea(self, pts: Sequence[tuple[float, float]]) -> None:
        if len(pts) < 3:
            return
        self._has_drawn = True
        rc_pts = self._to_rc_pts(pts)
        self._fill_polygon_rc(rc_pts, draw_perimeter=True)
        self.metafile_records.append(GemMetaRecord(9, 0, tuple(rc_pts), ()))

    def v_cellarray(
        self,
        rect: tuple[float, float, float, float],
        row_len: int,
        num_rows: int,
        cells: Sequence[int],
    ) -> None:
        if not isinstance(row_len, int) or isinstance(row_len, bool) or row_len <= 0:
            raise ValueError("v_cellarray row_len must be a positive integer")
        if not isinstance(num_rows, int) or isinstance(num_rows, bool) or num_rows <= 0:
            raise ValueError("v_cellarray num_rows must be a positive integer")
        if len(rect) != 4:
            raise ValueError("v_cellarray rect must have 4 coordinates")
        total_cells = row_len * num_rows
        if len(cells) < total_cells:
            raise ValueError(
                f"v_cellarray cells length ({len(cells)}) < row_len * num_rows ({total_cells})"
            )
        self._has_drawn = True
        x1, y1 = self._to_rc(rect[0], rect[1])
        x2, y2 = self._to_rc(rect[2], rect[3])
        lx, rx = min(x1, x2), max(x1, x2)
        ty, by = min(y1, y2), max(y1, y2)
        w = max(1, rx - lx + 1)
        h = max(1, by - ty + 1)
        for py in range(ty, by + 1):
            cy = min(num_rows - 1, ((py - ty) * num_rows) // h)
            for px in range(lx, rx + 1):
                cx = min(row_len - 1, ((px - lx) * row_len) // w)
                idx = cy * row_len + cx
                self._put_pixel(px, py, cells[idx], True)
        if row_len <= 32767:
            max_rows_chunk = max(1, 32767 // row_len)
            if total_cells <= 32767:
                self.metafile_records.append(
                    GemMetaRecord(
                        10,
                        row_len,
                        ((lx, ty), (rx, by)),
                        tuple(int(c) for c in cells[:total_cells]),
                    )
                )
            else:
                for strip_ty in range(ty, by + 1, max_rows_chunk):
                    strip_by = min(by, strip_ty + max_rows_chunk - 1)
                    strip_cells: list[int] = []
                    for py in range(strip_ty, strip_by + 1):
                        cy = min(num_rows - 1, ((py - ty) * num_rows) // h)
                        row_off = cy * row_len
                        strip_cells.extend(
                            int(c) for c in cells[row_off : row_off + row_len]
                        )
                    self.metafile_records.append(
                        GemMetaRecord(
                            10,
                            row_len,
                            ((lx, strip_ty), (rx, strip_by)),
                            tuple(strip_cells),
                        )
                    )
        else:
            self.metafile_records.append(
                GemMetaRecord(10, 0, ((lx, ty), (rx, by)), tuple(int(c) for c in cells[:128]))
            )

    def vr_recfl(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self._has_drawn = True
        p1 = self._to_rc(x1, y1)
        p2 = self._to_rc(x2, y2)
        lx, rx = min(p1[0], p2[0]), max(p1[0], p2[0])
        ty, by = min(p1[1], p2[1]), max(p1[1], p2[1])
        lx = max(0, lx)
        ty = max(0, ty)
        rx = min(self.width - 1, rx)
        by = min(self.height - 1, by)
        if self.clip_enabled:
            lx = max(lx, self.clip_rect[0])
            ty = max(ty, self.clip_rect[1])
            rx = min(rx, self.clip_rect[2])
            by = min(by, self.clip_rect[3])
        for y in range(ty, by + 1):
            for x in range(lx, rx + 1):
                if self._fill_pattern_on(x, y):
                    self._put_pixel(x, y, self.fill_color, True)
        self.metafile_records.append(GemMetaRecord(114, 0, ((p1[0], p1[1]), (p2[0], p2[1])), ()))

    def v_contourfill(self, x: float, y: float, color_idx: int) -> int:
        """Iterative scanline span flood fill (zero recursion, MD_XOR-safe)."""
        self._has_drawn = True
        sx, sy = self._to_rc(x, y)
        if not self._in_clip(sx, sy):
            return 0
        min_x, min_y, max_x, max_y = (
            self.clip_rect if self.clip_enabled else (0, 0, self.width - 1, self.height - 1)
        )
        seed_color = self.framebuffer[sy * self.width + sx]
        stop_at_boundary = color_idx >= 0
        boundary_color = color_idx & 0xFF
        if stop_at_boundary and seed_color == boundary_color:
            return 0
        if not stop_at_boundary and self.writing_mode == MD_REPLACE and seed_color == (self.fill_color & 0xFF):
            return 0

        visited = bytearray(self.width * self.height)
        filled = 0
        queue: deque[tuple[int, int]] = deque([(sx, sy)])

        def can_fill(px: int, py: int) -> bool:
            if px < min_x or px > max_x or py < min_y or py > max_y:
                return False
            idx = py * self.width + px
            if visited[idx]:
                return False
            val = self.framebuffer[idx]
            if stop_at_boundary:
                return val != boundary_color
            return val == seed_color

        while queue:
            cx, cy = queue.popleft()
            if not can_fill(cx, cy):
                continue
            lx = cx
            while lx > min_x and can_fill(lx - 1, cy):
                lx -= 1
            rx = cx
            while rx < max_x and can_fill(rx + 1, cy):
                rx += 1

            above_added = False
            below_added = False
            for px in range(lx, rx + 1):
                visited[cy * self.width + px] = 1
                self._put_pixel(px, cy, self.fill_color, True)
                filled += 1
                if cy > min_y:
                    ok_above = can_fill(px, cy - 1)
                    if ok_above and not above_added:
                        queue.append((px, cy - 1))
                        above_added = True
                    elif not ok_above:
                        above_added = False
                if cy < max_y:
                    ok_below = can_fill(px, cy + 1)
                    if ok_below and not below_added:
                        queue.append((px, cy + 1))
                        below_added = True
                    elif not ok_below:
                        below_added = False

        self.metafile_records.append(GemMetaRecord(103, 0, ((sx, sy),), (color_idx,)))
        return filled

    # --- Generalized Drawing Primitives (GDPs) ---
    def v_bar(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self._has_drawn = True
        p1 = self._to_rc(x1, y1)
        p2 = self._to_rc(x2, y2)
        lx, rx = min(p1[0], p2[0]), max(p1[0], p2[0])
        ty, by = min(p1[1], p2[1]), max(p1[1], p2[1])
        self._fill_polygon_rc([(lx, ty), (rx, ty), (rx, by), (lx, by)], draw_perimeter=True)
        self.metafile_records.append(GemMetaRecord(11, 1, ((lx, ty), (rx, by)), ()))

    def _scale_radii_rc(self, xr: float, yr: float, min_rc: int = 0) -> tuple[int, int]:
        if self.coord_mode == "NDC":
            rx = max(1, int(round((xr / 32767.0) * (self.width - 1))))
            ry = max(1, int(round((yr / 32767.0) * (self.height - 1))))
            return rx, ry
        return max(min_rc, int(round(xr))), max(min_rc, int(round(yr)))

    def _scale_circle_radius_rc(self, r: float, min_rc: int = 0) -> int:
        if self.coord_mode == "NDC":
            return max(1, int(round((r / 32767.0) * (self.width - 1))))
        return max(min_rc, int(round(r)))

    def v_circle(self, xc: float, yc: float, r: float) -> None:
        self.v_ellipse(xc, yc, r, r, _gdp_subop=4)

    def v_ellipse(
        self, xc: float, yc: float, xr: float, yr: float, _gdp_subop: int = 5
    ) -> None:
        self._has_drawn = True
        cx, cy = self._to_rc(xc, yc)
        if _gdp_subop == 4:
            rr = self._scale_circle_radius_rc(xr, min_rc=0)
            rx, ry = rr, rr
        else:
            rx, ry = self._scale_radii_rc(xr, yr, min_rc=0)
        if rx == 0 or ry == 0:
            self._put_pixel(cx, cy, self.fill_color, True)
            return

        xor_toggled: set[tuple[int, int]] | None = (
            set() if self.writing_mode == MD_XOR else None
        )
        if self.fill_interior != FIS_HOLLOW:
            for dy in range(-ry, ry + 1):
                py = cy + dy
                if py < 0 or py >= self.height:
                    continue
                span = int(math.floor(rx * math.sqrt(max(0.0, 1.0 - (dy * dy) / float(ry * ry)))))
                for px in range(cx - span, cx + span + 1):
                    if self._fill_pattern_on(px, py):
                        if xor_toggled is not None:
                            pos = (px, py)
                            if pos in xor_toggled:
                                continue
                            xor_toggled.add(pos)
                        self._put_pixel(px, py, self.fill_color, True)

        if self.fill_perimeter or self.fill_interior == FIS_HOLLOW:
            steps = max(24, int(2 * math.pi * max(rx, ry)))
            pts = [
                (
                    int(round(cx + rx * math.cos(2 * math.pi * i / steps))),
                    int(round(cy + ry * math.sin(2 * math.pi * i / steps))),
                )
                for i in range(steps + 1)
            ]
            for i in range(steps):
                self._draw_line_rc(
                    pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                    self.fill_color, styled=False, width=1,
                    xor_toggled=xor_toggled,
                )

        if _gdp_subop == 4:
            self.metafile_records.append(GemMetaRecord(11, 4, ((cx, cy), (rx, 0)), ()))
        else:
            self.metafile_records.append(GemMetaRecord(11, 5, ((cx, cy), (rx, ry)), ()))

    def _arc_points(
        self, cx: int, cy: int, rx: int, ry: int, beg_tenths: int, end_tenths: int
    ) -> list[tuple[int, int]]:
        b = beg_tenths % 3600
        e = end_tenths % 3600
        span = (e - b) % 3600
        if span == 0:
            span = 3600
        steps = max(12, int(span / 3600.0 * max(rx, ry) * 2.5))
        pts: list[tuple[int, int]] = []
        for i in range(steps + 1):
            ang = math.radians((b + span * (i / steps)) / 10.0)
            pts.append((int(round(cx + rx * math.cos(ang))), int(round(cy - ry * math.sin(ang)))))
        return pts

    def v_arc(self, xc: float, yc: float, r: float, beg: int, end: int) -> None:
        self._has_drawn = True
        cx, cy = self._to_rc(xc, yc)
        rr = self._scale_circle_radius_rc(r, min_rc=1)
        pts = self._arc_points(cx, cy, rr, rr, beg, end)
        for i in range(len(pts) - 1):
            self._draw_line_rc(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], self.line_color)
        self.metafile_records.append(GemMetaRecord(11, 2, ((cx, cy), (rr, 0)), (beg, end)))

    def v_pieslice(self, xc: float, yc: float, r: float, beg: int, end: int) -> None:
        self._has_drawn = True
        cx, cy = self._to_rc(xc, yc)
        rr = self._scale_circle_radius_rc(r, min_rc=1)
        pts = [(cx, cy)] + self._arc_points(cx, cy, rr, rr, beg, end)
        self._fill_polygon_rc(pts, draw_perimeter=True)
        self.metafile_records.append(GemMetaRecord(11, 3, ((cx, cy), (rr, 0)), (beg, end)))

    def v_ellarc(
        self, xc: float, yc: float, xr: float, yr: float, beg: int, end: int
    ) -> None:
        self._has_drawn = True
        cx, cy = self._to_rc(xc, yc)
        rx, ry = self._scale_radii_rc(xr, yr, min_rc=1)
        pts = self._arc_points(cx, cy, rx, ry, beg, end)
        for i in range(len(pts) - 1):
            self._draw_line_rc(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], self.line_color)
        self.metafile_records.append(GemMetaRecord(11, 6, ((cx, cy), (rx, ry)), (beg, end)))

    def v_ellpie(
        self, xc: float, yc: float, xr: float, yr: float, beg: int, end: int
    ) -> None:
        self._has_drawn = True
        cx, cy = self._to_rc(xc, yc)
        rx, ry = self._scale_radii_rc(xr, yr, min_rc=1)
        pts = [(cx, cy)] + self._arc_points(cx, cy, rx, ry, beg, end)
        self._fill_polygon_rc(pts, draw_perimeter=True)
        self.metafile_records.append(GemMetaRecord(11, 7, ((cx, cy), (rx, ry)), (beg, end)))

    def _rounded_rect_pts(self, lx: int, ty: int, rx: int, by: int) -> list[tuple[int, int]]:
        r = max(2, min(rx - lx, by - ty) // 8)
        pts: list[tuple[int, int]] = []
        corners = [
            (rx - r, ty + r, 0, 900),
            (lx + r, ty + r, 900, 1800),
            (lx + r, by - r, 1800, 2700),
            (rx - r, by - r, 2700, 3600),
        ]
        for ccx, ccy, b, e in corners:
            pts.extend(self._arc_points(ccx, ccy, r, r, b, e))
        return pts

    def v_rbox(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self._has_drawn = True
        p1 = self._to_rc(x1, y1)
        p2 = self._to_rc(x2, y2)
        lx, rx = min(p1[0], p2[0]), max(p1[0], p2[0])
        ty, by = min(p1[1], p2[1]), max(p1[1], p2[1])
        pts = self._rounded_rect_pts(lx, ty, rx, by)
        for i in range(len(pts)):
            a = pts[i]
            b = pts[(i + 1) % len(pts)]
            self._draw_line_rc(a[0], a[1], b[0], b[1], self.line_color)
        self.metafile_records.append(GemMetaRecord(11, 8, ((lx, ty), (rx, by)), ()))

    def v_rfbox(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self._has_drawn = True
        p1 = self._to_rc(x1, y1)
        p2 = self._to_rc(x2, y2)
        lx, rx = min(p1[0], p2[0]), max(p1[0], p2[0])
        ty, by = min(p1[1], p2[1]), max(p1[1], p2[1])
        pts = self._rounded_rect_pts(lx, ty, rx, by)
        self._fill_polygon_rc(pts, draw_perimeter=True)
        self.metafile_records.append(GemMetaRecord(11, 9, ((lx, ty), (rx, by)), ()))

    # --- GEM 3.1 Beziers ---
    def v_bez_on(self) -> int:
        self.bez_enabled = True
        return max(0, min(7, int(round(self.bez_qual * 7 / 100.0))))

    def v_bez_off(self) -> None:
        self.bez_enabled = False

    def v_bez_qual(self, prcnt: int) -> int:
        self.bez_qual = max(0, min(100, int(prcnt)))
        return self.bez_qual

    @staticmethod
    def _flatten_cubic_bezier(
        p0: tuple[float, float],
        p1: tuple[float, float],
        p2: tuple[float, float],
        p3: tuple[float, float],
        tol: float = 0.5,
    ) -> list[tuple[int, int]]:
        """Iterative de Casteljau subdivision (no recursion)."""
        out: list[tuple[int, int]] = []
        stack: list[tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float], int]] = [
            (p0, p1, p2, p3, 0)
        ]
        while stack:
            a, b, c, d, depth = stack.pop()
            dx = d[0] - a[0]
            dy = d[1] - a[1]
            chord = math.hypot(dx, dy)
            if chord <= 1e-6:
                d1 = math.hypot(b[0] - a[0], b[1] - a[1])
                d2 = math.hypot(c[0] - a[0], c[1] - a[1])
            else:
                d1 = abs(dx * (a[1] - b[1]) - (a[0] - b[0]) * dy) / chord
                d2 = abs(dx * (a[1] - c[1]) - (a[0] - c[0]) * dy) / chord
            if (d1 <= tol and d2 <= tol) or depth >= 9:
                out.append((int(round(d[0])), int(round(d[1]))))
            else:
                ab = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
                bc = ((b[0] + c[0]) * 0.5, (b[1] + c[1]) * 0.5)
                cd = ((c[0] + d[0]) * 0.5, (c[1] + d[1]) * 0.5)
                abc = ((ab[0] + bc[0]) * 0.5, (ab[1] + bc[1]) * 0.5)
                bcd = ((bc[0] + cd[0]) * 0.5, (bc[1] + cd[1]) * 0.5)
                mid = ((abc[0] + bcd[0]) * 0.5, (abc[1] + bcd[1]) * 0.5)
                stack.append((mid, bcd, cd, d, depth + 1))
                stack.append((a, ab, abc, mid, depth + 1))
        return out

    def _build_bez_subpaths(
        self, pts: Sequence[tuple[float, float]], bezarr: Sequence[int] | None
    ) -> list[list[tuple[int, int]]]:
        rc_pts = self._to_rc_pts(pts)
        flags = list(bezarr) if bezarr is not None else [0] * len(rc_pts)
        while len(flags) < len(rc_pts):
            flags.append(0)
        tol = max(0.25, 2.0 - (self.bez_qual / 100.0) * 1.5)
        subpaths: list[list[tuple[int, int]]] = []
        current: list[tuple[int, int]] = []
        i = 0
        n = len(rc_pts)
        while i < n:
            flg = flags[i]
            if (flg & 2) and current:
                subpaths.append(current)
                current = []
            if not current:
                current.append(rc_pts[i])
            if (flg & 1) and i + 3 < n:
                seg_pts = self._flatten_cubic_bezier(
                    rc_pts[i], rc_pts[i + 1], rc_pts[i + 2], rc_pts[i + 3], tol=tol
                )
                current.extend(seg_pts)
                i += 3
            else:
                if i > 0 and not (flg & 2):
                    current.append(rc_pts[i])
                i += 1
        if current:
            subpaths.append(current)
        return subpaths

    def v_bez(
        self, pts: Sequence[tuple[float, float]], bezarr: Sequence[int] | None = None
    ) -> dict:
        if len(pts) < 2:
            return {"npts": 0, "nmove": 0, "bbox": (0, 0, 0, 0)}
        self._has_drawn = True
        subpaths = self._build_bez_subpaths(pts, bezarr)
        all_pts: list[tuple[int, int]] = []
        for sp in subpaths:
            for i in range(len(sp) - 1):
                self._draw_line_rc(sp[i][0], sp[i][1], sp[i + 1][0], sp[i + 1][1], self.line_color)
            all_pts.extend(sp)
        rc_pts = self._to_rc_pts(pts)
        self.metafile_records.append(GemMetaRecord(6, 13, tuple(rc_pts), tuple(bezarr or ())))
        xs = [p[0] for p in all_pts] or [0]
        ys = [p[1] for p in all_pts] or [0]
        return {
            "npts": len(all_pts),
            "nmove": max(0, len(subpaths) - 1),
            "bbox": (min(xs), min(ys), max(xs), max(ys)),
        }

    def v_bez_fill(
        self, pts: Sequence[tuple[float, float]], bezarr: Sequence[int] | None = None
    ) -> dict:
        if len(pts) < 3:
            return {"npts": 0, "nmove": 0, "bbox": (0, 0, 0, 0)}
        self._has_drawn = True
        subpaths = self._build_bez_subpaths(pts, bezarr)
        fillable = [sp for sp in subpaths if len(sp) >= 3]
        if fillable:
            self._fill_polygons_rc(fillable, draw_perimeter=True)
        all_pts: list[tuple[int, int]] = []
        for sp in subpaths:
            all_pts.extend(sp)
        rc_pts = self._to_rc_pts(pts)
        self.metafile_records.append(GemMetaRecord(9, 13, tuple(rc_pts), tuple(bezarr or ())))
        xs = [p[0] for p in all_pts] or [0]
        ys = [p[1] for p in all_pts] or [0]
        return {
            "npts": len(all_pts),
            "nmove": max(0, len(subpaths) - 1),
            "bbox": (min(xs), min(ys), max(xs), max(ys)),
        }

    # --- MFDB Raster Operations ---
    def _mfdb_get_pixel(self, mfdb: MFDB, x: int, y: int) -> int:
        if mfdb.fd_addr is None or mfdb.fd_addr == 0:
            if 0 <= x < self.width and 0 <= y < self.height:
                return self.framebuffer[y * self.width + x]
            return 0
        if not isinstance(mfdb.fd_addr, (bytearray, bytes)):
            return 0
        if x < 0 or y < 0 or x >= mfdb.fd_w or y >= mfdb.fd_h:
            return 0
        if mfdb.fd_stand == 0:
            return mfdb.fd_addr[y * mfdb.fd_w + x]
        row_bytes = mfdb.fd_wdwidth * 2
        plane_size = mfdb.fd_h * row_bytes
        val = 0
        for p in range(mfdb.fd_nplanes):
            off = p * plane_size + y * row_bytes + (x >> 3)
            if off < len(mfdb.fd_addr) and ((mfdb.fd_addr[off] >> (7 - (x & 7))) & 1):
                val |= 1 << p
        return val

    def _mfdb_set_pixel(self, mfdb: MFDB, x: int, y: int, val: int) -> None:
        if mfdb.fd_addr is None or mfdb.fd_addr == 0:
            if self._in_clip(x, y):
                self.framebuffer[y * self.width + x] = val & 0xFF
            return
        if not isinstance(mfdb.fd_addr, bytearray):
            return
        if x < 0 or y < 0 or x >= mfdb.fd_w or y >= mfdb.fd_h:
            return
        if mfdb.fd_stand == 0:
            mfdb.fd_addr[y * mfdb.fd_w + x] = val & 0xFF
            return
        row_bytes = mfdb.fd_wdwidth * 2
        plane_size = mfdb.fd_h * row_bytes
        for p in range(mfdb.fd_nplanes):
            off = p * plane_size + y * row_bytes + (x >> 3)
            if off < len(mfdb.fd_addr):
                bit = 0x80 >> (x & 7)
                if (val >> p) & 1:
                    mfdb.fd_addr[off] |= bit
                else:
                    mfdb.fd_addr[off] &= ~bit & 0xFF

    @staticmethod
    def _apply_logic_op(op: int, s: int, d: int, mask: int) -> int:
        if op == 0:
            res = 0
        elif op == 1:
            res = s & d
        elif op == 2:
            res = s & (~d)
        elif op == 3:
            res = s
        elif op == 4:
            res = (~s) & d
        elif op == 5:
            res = d
        elif op == 6:
            res = s ^ d
        elif op == 7:
            res = s | d
        elif op == 8:
            res = ~(s | d)
        elif op == 9:
            res = ~(s ^ d)
        elif op == 10:
            res = ~d
        elif op == 11:
            res = s | (~d)
        elif op == 12:
            res = ~s
        elif op == 13:
            res = (~s) | d
        elif op == 14:
            res = ~(s & d)
        elif op == 15:
            res = mask
        else:
            raise VDIError(f"Invalid vro_cpyfm logic mode {op} (expected 0..15)")
        return res & mask

    def vro_cpyfm(
        self,
        wr_mode: int,
        xyarr: Sequence[int],
        src_mfdb: MFDB | None,
        dst_mfdb: MFDB | None,
    ) -> None:
        if not (0 <= wr_mode <= 15):
            raise VDIError(f"Invalid vro_cpyfm wr_mode {wr_mode}")
        if len(xyarr) != 8:
            raise VDIError("xyarr must contain 8 coordinates")
        self._has_drawn = True
        s_mfdb = src_mfdb if src_mfdb is not None else MFDB(None, self.width, self.height)
        d_mfdb = dst_mfdb if dst_mfdb is not None else MFDB(None, self.width, self.height)
        if s_mfdb.fd_nplanes != d_mfdb.fd_nplanes:
            raise VDIError(
                f"vro_cpyfm plane mismatch: src={s_mfdb.fd_nplanes}, dst={d_mfdb.fd_nplanes}"
            )
        s_w = self.width if (s_mfdb.fd_addr is None or s_mfdb.fd_addr == 0) else s_mfdb.fd_w
        s_h = self.height if (s_mfdb.fd_addr is None or s_mfdb.fd_addr == 0) else s_mfdb.fd_h
        d_w = self.width if (d_mfdb.fd_addr is None or d_mfdb.fd_addr == 0) else d_mfdb.fd_w
        d_h = self.height if (d_mfdb.fd_addr is None or d_mfdb.fd_addr == 0) else d_mfdb.fd_h

        sx1, sy1, sx2, sy2, dx1, dy1, dx2, dy2 = xyarr
        w = max(0, min(abs(sx2 - sx1), abs(dx2 - dx1)) + 1)
        h = max(0, min(abs(sy2 - sy1), abs(dy2 - dy1)) + 1)
        sx0, sy0 = min(sx1, sx2), min(sy1, sy2)
        dx0, dy0 = min(dx1, dx2), min(dy1, dy2)

        # Pre-clip synchronized src/dst rectangles to MFDB bounds
        if sx0 < 0:
            shift = -sx0
            sx0 += shift
            dx0 += shift
            w -= shift
        if dx0 < 0:
            shift = -dx0
            sx0 += shift
            dx0 += shift
            w -= shift
        if sy0 < 0:
            shift = -sy0
            sy0 += shift
            dy0 += shift
            h -= shift
        if dy0 < 0:
            shift = -dy0
            sy0 += shift
            dy0 += shift
            h -= shift
        w = min(w, s_w - sx0, d_w - dx0)
        h = min(h, s_h - sy0, d_h - dy0)
        if w <= 0 or h <= 0:
            return

        planes = max(1, min(8, d_mfdb.fd_nplanes))
        mask = (1 << planes) - 1

        # Snapshot source rectangle first so overlapping src == dst copies are exact
        src_snap = [
            [self._mfdb_get_pixel(s_mfdb, sx0 + x, sy0 + y) for x in range(w)]
            for y in range(h)
        ]
        for y in range(h):
            for x in range(w):
                s_val = src_snap[y][x] & mask
                d_val = self._mfdb_get_pixel(d_mfdb, dx0 + x, dy0 + y) & mask
                out_val = self._apply_logic_op(wr_mode, s_val, d_val, mask)
                self._mfdb_set_pixel(d_mfdb, dx0 + x, dy0 + y, out_val)

    def vrt_cpyfm(
        self,
        wr_mode: int,
        xyarr: Sequence[int],
        src_mfdb: MFDB,
        dst_mfdb: MFDB | None,
        color_index: tuple[int, int] = (1, 0),
    ) -> None:
        if src_mfdb.fd_addr is None or src_mfdb.fd_addr == 0:
            raise VDIError("vrt_cpyfm source MFDB cannot be the screen")
        if wr_mode not in (MD_REPLACE, MD_TRANS, MD_XOR, MD_ERASE):
            raise VDIError(f"Invalid vrt_cpyfm writing mode {wr_mode}")
        if len(xyarr) != 8:
            raise VDIError("xyarr must contain 8 coordinates")
        self._has_drawn = True
        d_mfdb = dst_mfdb if dst_mfdb is not None else MFDB(None, self.width, self.height)
        s_w, s_h = src_mfdb.fd_w, src_mfdb.fd_h
        d_w = self.width if (d_mfdb.fd_addr is None or d_mfdb.fd_addr == 0) else d_mfdb.fd_w
        d_h = self.height if (d_mfdb.fd_addr is None or d_mfdb.fd_addr == 0) else d_mfdb.fd_h

        sx1, sy1, sx2, sy2, dx1, dy1, dx2, dy2 = xyarr
        w = max(0, min(abs(sx2 - sx1), abs(dx2 - dx1)) + 1)
        h = max(0, min(abs(sy2 - sy1), abs(dy2 - dy1)) + 1)
        sx0, sy0 = min(sx1, sx2), min(sy1, sy2)
        dx0, dy0 = min(dx1, dx2), min(dy1, dy2)

        # Pre-clip synchronized src/dst rectangles to MFDB bounds
        if sx0 < 0:
            shift = -sx0
            sx0 += shift
            dx0 += shift
            w -= shift
        if dx0 < 0:
            shift = -dx0
            sx0 += shift
            dx0 += shift
            w -= shift
        if sy0 < 0:
            shift = -sy0
            sy0 += shift
            dy0 += shift
            h -= shift
        if dy0 < 0:
            shift = -dy0
            sy0 += shift
            dy0 += shift
            h -= shift
        w = min(w, s_w - sx0, d_w - dx0)
        h = min(h, s_h - sy0, d_h - dy0)
        if w <= 0 or h <= 0:
            return

        fg, bg = color_index[0] & 0xFF, color_index[1] & 0xFF
        # Snapshot source bits before writing so overlapping src_mfdb is dst_mfdb works cleanly
        src_snap = [
            [bool(self._mfdb_get_pixel(src_mfdb, sx0 + x, sy0 + y) & 1) for x in range(w)]
            for y in range(h)
        ]

        for y in range(h):
            for x in range(w):
                bit_on = src_snap[y][x]
                if wr_mode == MD_REPLACE:
                    self._mfdb_set_pixel(d_mfdb, dx0 + x, dy0 + y, fg if bit_on else bg)
                elif wr_mode == MD_TRANS:
                    if bit_on:
                        self._mfdb_set_pixel(d_mfdb, dx0 + x, dy0 + y, fg)
                elif wr_mode == MD_XOR:
                    if bit_on:
                        cur = self._mfdb_get_pixel(d_mfdb, dx0 + x, dy0 + y)
                        self._mfdb_set_pixel(d_mfdb, dx0 + x, dy0 + y, cur ^ (fg if fg else 1))
                elif wr_mode == MD_ERASE:
                    if not bit_on:
                        self._mfdb_set_pixel(d_mfdb, dx0 + x, dy0 + y, bg)

    def vr_trnfm(self, src_mfdb: MFDB, dst_mfdb: MFDB) -> None:
        if src_mfdb.fd_w != dst_mfdb.fd_w or src_mfdb.fd_h != dst_mfdb.fd_h:
            raise VDIError("vr_trnfm source and destination dimensions must match")
        w, h = src_mfdb.fd_w, src_mfdb.fd_h
        pixels = [[self._mfdb_get_pixel(src_mfdb, x, y) for x in range(w)] for y in range(h)]
        target_stand = 0 if src_mfdb.fd_stand else 1
        dst_mfdb.fd_stand = target_stand
        dst_mfdb.fd_wdwidth = (w + 15) // 16
        needed = (
            dst_mfdb.fd_nplanes * h * dst_mfdb.fd_wdwidth * 2
            if target_stand == 1
            else w * h
        )
        dst_mfdb.fd_addr = bytearray(needed)
        for y in range(h):
            for x in range(w):
                self._mfdb_set_pixel(dst_mfdb, x, y, pixels[y][x])

    def v_get_pixel(self, x: float, y: float) -> int:
        rx, ry = self._to_rc(x, y)
        if 0 <= rx < self.width and 0 <= ry < self.height:
            return int(self.framebuffer[ry * self.width + rx])
        return -1

    # --- Metafile Escapes & Exports ---
    def vm_filename(self, name: str) -> bool:
        if self._has_drawn:
            return False
        self._meta_filename = str(name)
        ints = tuple(ord(c) for c in self._meta_filename)
        self.metafile_records.append(GemMetaRecord(5, 100, (), ints))
        return True

    def v_meta_extents(self, x1: int, y1: int, x2: int, y2: int) -> None:
        self._meta_extents = (int(x1), int(y1), int(x2), int(y2))
        self.metafile_records.append(
            GemMetaRecord(5, 98, ((int(x1), int(y1)), (int(x2), int(y2))), ())
        )

    def vm_pagesize(self, width_0_1mm: int, height_0_1mm: int) -> None:
        self._meta_pagesize = (int(width_0_1mm), int(height_0_1mm))
        self.metafile_records.append(
            GemMetaRecord(5, 99, (), (0, int(width_0_1mm), int(height_0_1mm)))
        )

    def vm_coords(self, llx: int, lly: int, urx: int, ury: int) -> None:
        self._meta_coord_box = (int(llx), int(lly), int(urx), int(ury))
        self.metafile_records.append(
            GemMetaRecord(5, 99, (), (1, int(llx), int(lly), int(urx), int(ury)))
        )

    def v_write_meta(
        self,
        subop: int,
        intin: Sequence[int] = (),
        ptsin: Sequence[tuple[int, int]] = (),
    ) -> None:
        self.metafile_records.append(
            GemMetaRecord(5, int(subop), tuple(ptsin), tuple(intin))
        )

    def to_rgba_rows(self) -> list[bytes]:
        rows: list[bytes] = []
        pal = self.palette
        fb = self.framebuffer
        w = self.width
        for y in range(self.height):
            off = y * w
            row = bytearray(w * 4)
            for x in range(w):
                r, g, b = pal[fb[off + x]]
                p = x * 4
                row[p] = r
                row[p + 1] = g
                row[p + 2] = b
                row[p + 3] = 255
            rows.append(bytes(row))
        return rows

    def to_rgb_bytes(self) -> bytes:
        pal = self.palette
        fb = self.framebuffer
        out = bytearray(self.width * self.height * 3)
        for i, idx in enumerate(fb):
            r, g, b = pal[idx]
            p = i * 3
            out[p] = r
            out[p + 1] = g
            out[p + 2] = b
        return bytes(out)

    def to_png_bytes(self) -> bytes:
        return encode_rgba_png(self.to_rgba_rows(), self.width, self.height)

    def to_gem_bytes(self, auto_extents: bool = True) -> bytes:
        if self._meta_extents is not None:
            ext = self._meta_extents
        elif auto_extents:
            ext = (0, 0, self.width - 1, self.height - 1)
        else:
            ext = (0, 0, 0, 0)
        # metafile_records and default extents are always stored in top-down RC space.
        return encode_gem_metafile(
            self.metafile_records,
            coord_mode=2,
            extents=ext,
            page_tenths_mm=self._meta_pagesize,
            coord_box=self._meta_coord_box,
        )

    def _replay_gem_record(
        self, rec: GemMetaRecord, scale_pt: Any, scale_rad: Any
    ) -> None:
        cmd, sub = rec.command, rec.subcommand
        pts = rec.points
        ints = rec.integers
        if cmd == 3:
            self.v_clrwk()
        elif cmd == 4:
            self.v_updwk()
        elif cmd == 6:
            spts = [scale_pt(x, y) for x, y in pts]
            if sub == 13:
                self.v_bez(spts, ints)
            else:
                self.v_pline(spts)
        elif cmd == 7:
            self.v_pmarker([scale_pt(x, y) for x, y in pts])
        elif cmd == 8 and pts:
            px, py = scale_pt(pts[0][0], pts[0][1])
            text = "".join(chr(c & 0xFF) for c in ints)
            self.v_gtext(px, py, text)
        elif cmd == 9:
            spts = [scale_pt(x, y) for x, y in pts]
            if sub == 13:
                self.v_bez_fill(spts, ints)
            else:
                self.v_fillarea(spts)
        elif cmd == 10 and len(pts) >= 2 and ints:
            p1 = scale_pt(pts[0][0], pts[0][1])
            p2 = scale_pt(pts[1][0], pts[1][1])
            if sub > 0:
                row_len = sub
                num_rows = max(1, len(ints) // row_len)
            else:
                row_len = max(1, abs(p2[0] - p1[0]) + 1)
                num_rows = max(1, (len(ints) + row_len - 1) // row_len)
            needed = row_len * num_rows
            if len(ints) < needed:
                padded = tuple(ints) + (0,) * (needed - len(ints))
            else:
                padded = ints[:needed]
            self.v_cellarray((p1[0], p1[1], p2[0], p2[1]), row_len, num_rows, padded)
        elif cmd == 11:
            if sub == 1 and len(pts) >= 2:
                p1, p2 = scale_pt(*pts[0]), scale_pt(*pts[1])
                self.v_bar(p1[0], p1[1], p2[0], p2[1])
            elif sub == 2 and len(pts) >= 2 and len(ints) >= 2:
                c = scale_pt(*pts[0])
                rx, _ = scale_rad(pts[1][0], pts[1][0])
                self.v_arc(c[0], c[1], rx, ints[0], ints[1])
            elif sub == 3 and len(pts) >= 2 and len(ints) >= 2:
                c = scale_pt(*pts[0])
                rx, _ = scale_rad(pts[1][0], pts[1][0])
                self.v_pieslice(c[0], c[1], rx, ints[0], ints[1])
            elif sub == 4 and len(pts) >= 2:
                c = scale_pt(*pts[0])
                rx, _ = scale_rad(pts[1][0], pts[1][0])
                self.v_circle(c[0], c[1], rx)
            elif sub == 5 and len(pts) >= 2:
                c = scale_pt(*pts[0])
                rx, ry = scale_rad(pts[1][0], pts[1][1])
                self.v_ellipse(c[0], c[1], rx, ry)
            elif sub == 6 and len(pts) >= 2 and len(ints) >= 2:
                c = scale_pt(*pts[0])
                rx, ry = scale_rad(pts[1][0], pts[1][1])
                self.v_ellarc(c[0], c[1], rx, ry, ints[0], ints[1])
            elif sub == 7 and len(pts) >= 2 and len(ints) >= 2:
                c = scale_pt(*pts[0])
                rx, ry = scale_rad(pts[1][0], pts[1][1])
                self.v_ellpie(c[0], c[1], rx, ry, ints[0], ints[1])
            elif sub == 8 and len(pts) >= 2:
                p1, p2 = scale_pt(*pts[0]), scale_pt(*pts[1])
                self.v_rbox(p1[0], p1[1], p2[0], p2[1])
            elif sub == 9 and len(pts) >= 2:
                p1, p2 = scale_pt(*pts[0]), scale_pt(*pts[1])
                self.v_rfbox(p1[0], p1[1], p2[0], p2[1])
            elif sub == 10 and len(pts) >= 2 and len(ints) >= 2:
                p1 = scale_pt(*pts[0])
                length_px, _ = scale_rad(pts[1][0], 0)
                text = "".join(chr(c & 0xFF) for c in ints[2:])
                self.v_justified(p1[0], p1[1], text, length_px, ints[0], ints[1])
        elif cmd == 12 and pts:
            self.vst_height(pts[0][1])
        elif cmd == 13 and ints:
            self.vst_rotation(ints[0])
        elif cmd == 14 and len(ints) >= 4:
            self.vs_color(ints[0], (ints[1], ints[2], ints[3]))
        elif cmd == 15 and ints:
            self.vsl_type(ints[0])
        elif cmd == 16 and pts:
            self.vsl_width(pts[0][0])
        elif cmd == 17 and ints:
            self.vsl_color(ints[0])
        elif cmd == 18 and ints:
            self.vsm_type(ints[0])
        elif cmd == 19 and pts:
            self.vsm_height(pts[0][1])
        elif cmd == 20 and ints:
            self.vsm_color(ints[0])
        elif cmd == 21 and ints:
            try:
                self.vst_font(ints[0])
            except KeyError:
                pass
        elif cmd == 22 and ints:
            self.vst_color(ints[0])
        elif cmd == 23 and ints:
            self.vsf_interior(ints[0])
        elif cmd == 24 and ints:
            self.vsf_style(ints[0])
        elif cmd == 25 and ints:
            self.vsf_color(ints[0])
        elif cmd == 32 and ints:
            self.vswr_mode(ints[0])
        elif cmd == 39 and len(ints) >= 2:
            self.vst_alignment(ints[0], ints[1])
        elif cmd == 103 and pts and ints:
            px, py = scale_pt(*pts[0])
            self.v_contourfill(px, py, ints[0])
        elif cmd == 104 and ints:
            self.vsf_perimeter(ints[0])
        elif cmd == 106 and ints:
            self.vst_effects(ints[0])
        elif cmd == 107 and ints:
            self.vst_point(ints[0])
        elif cmd == 108 and len(ints) >= 2:
            self.vsl_ends(ints[0], ints[1])
        elif cmd == 112 and ints:
            self.vsf_udpat(ints)
        elif cmd == 113 and ints:
            self.vsl_udsty(ints[0])
        elif cmd == 114 and len(pts) >= 2:
            p1, p2 = scale_pt(*pts[0]), scale_pt(*pts[1])
            self.vr_recfl(p1[0], p1[1], p2[0], p2[1])
        elif cmd == 129 and len(pts) >= 2 and ints:
            p1, p2 = scale_pt(*pts[0]), scale_pt(*pts[1])
            self.vs_clip(bool(ints[0]), (p1[0], p1[1], p2[0], p2[1]))

    @_WorkstationOrStaticMethod
    def load_gem_bytes(self: "VDIWorkstation | None", data: bytes) -> dict:
        parsed = decode_gem_metafile(data)
        if self is None:
            return parsed
        ex1, ey1, ex2, ey2 = parsed["extents"]
        need_map = (
            (ex1, ey1, ex2, ey2) != (0, 0, 0, 0)
            and (ex1 < 0 or ey1 < 0 or ex2 >= self.width or ey2 >= self.height)
            and ex2 > ex1
            and ey2 > ey1
        )
        if need_map:
            sx = (self.width - 1) / float(ex2 - ex1)
            sy = (self.height - 1) / float(ey2 - ey1)
            ndc_y = parsed["coord_mode"] == 0

            def scale_pt(px: int, py: int) -> tuple[int, int]:
                rx = int(round((px - ex1) * sx))
                ry = (
                    int(round((ey2 - py) * sy))
                    if ndc_y
                    else int(round((py - ey1) * sy))
                )
                return rx, ry

            def scale_rad(rx: int, ry: int) -> tuple[int, int]:
                return (
                    max(1, int(round(abs(rx) * sx))),
                    max(1, int(round(abs(ry) * sy))),
                )
        else:
            def scale_pt(px: int, py: int) -> tuple[int, int]:
                return int(px), int(py)

            def scale_rad(rx: int, ry: int) -> tuple[int, int]:
                return int(rx), int(ry)

        prev_mode = self.coord_mode
        self.coord_mode = "RC"
        try:
            for rec in parsed["records"]:
                self._replay_gem_record(rec, scale_pt, scale_rad)
        finally:
            self.coord_mode = prev_mode
        return parsed

    def to_img_bytes(self, planes: int = 4, pattern_size: int = 2) -> bytes:
        return encode_gem_img(
            self.framebuffer,
            self.width,
            self.height,
            planes=planes,
            pattern_size=pattern_size,
        )

    @_WorkstationOrStaticMethod
    def load_img_bytes(self: "VDIWorkstation | None", data: bytes) -> dict:
        dec = decode_gem_img(data)
        if self is None:
            return dec
        self._has_drawn = True
        iw, ih = dec["width"], dec["height"]
        pxs = dec["pixels"]
        max_y = min(ih, self.height)
        max_x = min(iw, self.width)
        for y in range(max_y):
            src_off = y * iw
            for x in range(max_x):
                if self._in_clip(x, y):
                    self.framebuffer[y * self.width + x] = pxs[src_off + x]
        return dec
