"""Creative Studio: Learnable & Teachable Logo Turtle Graphics Engine (M2: F8).

Pure Python 3 stdlib Logo interpreter and VDI vector/raster renderer featuring:
- Recursive-descent Logo parser and evaluator (zero eval/exec)
- Full turtle motion, pen, color, arc, and coordinate commands
- Control structures (REPEAT/REPCOUNT, IF, IFELSE, STOP, OUTPUT) and scoping (MAKE, LOCAL, LOCALMAKE)
- Learnable & teachable user procedures (TO <proc> :args ... END) with pre-body arity
  registration for direct and mutual recursion, bounded by max_steps and max_depth
- Deterministic seeded RANDOM reporter, built-in geometry lessons, step trace, PNG & .GEM export

Attribution & Inspiration:
    Inspired by Seymour Papert, Wally Feurzeig, and Cynthia Solomon (Logo, Bolt Beranek
    and Newman, 1967) and constructionist turtle geometry. Original implementation written
    from scratch for Zoe Frontier OS.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Any

from zoe_frontier_os.core.vdi import (
    ALI_LEFT,
    ALI_TOP,
    FIS_SOLID,
    LT_SOLID,
    MD_REPLACE,
    VDIWorkstation,
)


class LogoError(ValueError):
    """Base error for Logo syntax, runtime, and execution-bound failures."""


class LogoSyntaxError(LogoError):
    """Raised when Logo source contains invalid tokens or malformed blocks."""


class LogoRuntimeError(LogoError):
    """Raised on undefined variables/procedures, type mismatches, or domain errors."""


class LogoLimitError(LogoError):
    """Raised when max_steps or max_depth safety bounds are exceeded."""


class _LogoStop(Exception):
    """Internal control-flow signal for Logo STOP."""


class _LogoOutput(Exception):
    """Internal control-flow signal for Logo OUTPUT / OP."""

    def __init__(self, value: Any) -> None:
        super().__init__("OUTPUT")
        self.value = value


LOGO_COLOR_NAMES: dict[str, int] = {
    "white": 0,
    "black": 1,
    "red": 2,
    "green": 3,
    "blue": 4,
    "cyan": 5,
    "yellow": 6,
    "magenta": 7,
    "gray": 8,
    "grey": 8,
    "darkgray": 9,
    "darkgrey": 9,
    "darkred": 10,
    "darkgreen": 11,
    "darkblue": 12,
    "darkcyan": 13,
    "darkyellow": 14,
    "darkmagenta": 15,
}


@dataclass(frozen=True)
class _Token:
    kind: str  # NUMBER, WORD, VAR, IDENT, LBRACK, RBRACK, LPAREN, RPAREN, OP, NEWLINE
    value: Any
    line: int


@dataclass(frozen=True)
class TurtleSegment:
    x0: float
    y0: float
    x1: float
    y1: float
    color: int
    width: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "x0": round(self.x0, 4),
            "y0": round(self.y0, 4),
            "x1": round(self.x1, 4),
            "y1": round(self.y1, 4),
            "color": self.color,
            "width": self.width,
        }


@dataclass(frozen=True)
class TurtleArc:
    cx: float
    cy: float
    radius: float
    start_heading: float
    sweep_deg: float
    color: int
    width: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "cx": round(self.cx, 4),
            "cy": round(self.cy, 4),
            "radius": round(self.radius, 4),
            "start_heading": round(self.start_heading, 4),
            "sweep_deg": round(self.sweep_deg, 4),
            "color": self.color,
            "width": self.width,
        }


@dataclass(frozen=True)
class LogoProcedure:
    name: str
    params: tuple[str, ...]
    body_tokens: tuple[_Token, ...]


TURTLE_LESSONS: dict[str, dict[str, Any]] = {
    "square_spiral": {
        "id": "square_spiral",
        "title": "Square Spiral (REPCOUNT)",
        "description": "Demonstrates REPEAT and REPCOUNT growth with a 91-degree twist.",
        "code": (
            "CS\n"
            "SETBG 0\n"
            "SETPC 4\n"
            "SETPENSIZE 1\n"
            "REPEAT 42 [FD REPCOUNT * 3 RT 91]"
        ),
    },
    "koch_snowflake": {
        "id": "koch_snowflake",
        "title": "Recursive Koch Snowflake",
        "description": "Teaches a recursive TO KOCH :len :depth procedure and draws 3 fractal edges.",
        "code": (
            "TO KOCH :len :depth\n"
            "  IFELSE :depth = 0 [\n"
            "    FD :len\n"
            "  ] [\n"
            "    KOCH (:len / 3) (:depth - 1)\n"
            "    LT 60\n"
            "    KOCH (:len / 3) (:depth - 1)\n"
            "    RT 120\n"
            "    KOCH (:len / 3) (:depth - 1)\n"
            "    LT 60\n"
            "    KOCH (:len / 3) (:depth - 1)\n"
            "  ]\n"
            "END\n"
            "CS\n"
            "PU SETXY -90 55 PD\n"
            "SETH 90\n"
            "SETPC 5\n"
            "REPEAT 3 [KOCH 180 3 RT 120]"
        ),
    },
    "sierpinski_triangle": {
        "id": "sierpinski_triangle",
        "title": "Recursive Sierpinski Gasket",
        "description": "Self-similar recursive triangle subdivision with local scaling.",
        "code": (
            "TO SIERP :size :depth\n"
            "  IF :depth = 0 [STOP]\n"
            "  REPEAT 3 [\n"
            "    FD :size\n"
            "    SIERP (:size / 2) (:depth - 1)\n"
            "    RT 120\n"
            "  ]\n"
            "END\n"
            "CS\n"
            "PU SETXY -80 -60 PD\n"
            "SETH 30\n"
            "SETPC 7\n"
            "SIERP 160 4"
        ),
    },
    "binary_tree": {
        "id": "binary_tree",
        "title": "Recursive Botanical Tree",
        "description": "Branching recursion inspired by Logo botanical geometry.",
        "code": (
            "TO TREE :len :depth\n"
            "  IF :depth = 0 [STOP]\n"
            "  IFELSE :depth < 3 [SETPC 3] [SETPC 10]\n"
            "  FD :len\n"
            "  LT 28\n"
            "  TREE (:len * 0.72) (:depth - 1)\n"
            "  RT 56\n"
            "  TREE (:len * 0.72) (:depth - 1)\n"
            "  LT 28\n"
            "  BK :len\n"
            "END\n"
            "CS\n"
            "PU SETXY 0 -110 PD\n"
            "SETH 0\n"
            "TREE 62 5"
        ),
    },
    "polygon_flower": {
        "id": "polygon_flower",
        "title": "Learnable Polygon Flower",
        "description": "Teaches TO POLY :sides :len and rotates 12 hexagons around origin.",
        "code": (
            "TO POLY :sides :len\n"
            "  REPEAT :sides [FD :len RT 360 / :sides]\n"
            "END\n"
            "CS\n"
            "SETPC 2\n"
            "REPEAT 12 [POLY 6 48 RT 30]"
        ),
    },
    "honeycomb_sisters": {
        "id": "honeycomb_sisters",
        "title": "9-Sister Honeycomb Rosette",
        "description": "Draws central Zoe hexagon and outer ring cells with color cycling.",
        "code": (
            "TO HEX :size\n"
            "  REPEAT 6 [FD :size RT 60]\n"
            "END\n"
            "CS\n"
            "SETPC 2\n"
            "HEX 32\n"
            "REPEAT 8 [\n"
            "  SETPC 2 + (REPCOUNT % 6)\n"
            "  PU FD 56 PD\n"
            "  HEX 26\n"
            "  PU BK 56 PD\n"
            "  RT 45\n"
            "]"
        ),
    },
}

PRESETS: dict[str, dict[str, Any]] = TURTLE_LESSONS
LIST_LESSONS: tuple[dict[str, str], ...] = tuple(
    {"id": k, "title": v["title"], "description": v["description"]}
    for k, v in TURTLE_LESSONS.items()
)

_RESERVED_WORDS = frozenset(
    {
        "TO",
        "END",
        "REPEAT",
        "IF",
        "IFELSE",
        "MAKE",
        "LOCAL",
        "LOCALMAKE",
        "STOP",
        "OUTPUT",
        "OP",
        "CLEARPROCS",
        "ERASE",
    }
)


def _req_int(val: Any, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{name} must be an integer, got {val!r}")
    return int(val)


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


def _draw_clipped_arc_vdi(
    ws: VDIWorkstation,
    px: float,
    py: float,
    rr: float,
    theta_a: float,
    theta_b: float,
    max_x: float,
    max_y: float,
    pad: float,
    w: int,
    h: int,
) -> None:
    """Analytically intersect a huge circle with the padded viewport and draw visible chords in O(w+h)."""
    if not (
        math.isfinite(px)
        and math.isfinite(py)
        and math.isfinite(rr)
        and math.isfinite(theta_a)
        and math.isfinite(theta_b)
    ):
        return
    span_rad = theta_b - theta_a
    if span_rad <= 0.0:
        return

    two_pi = 2.0 * math.pi
    ta = theta_a
    tb = theta_a + two_pi if span_rad > two_pi else theta_b

    scale_f = 0.5 if rr > 1e150 else 1.0
    rr_s = rr * scale_f

    raw_angles: list[float] = []
    for xv in (-pad, max_x + pad):
        dx = xv - px
        adx = abs(dx)
        if adx <= rr:
            adx_s = adx * scale_f
            rem = (rr_s - adx_s) * (rr_s + adx_s)
            dy = math.sqrt(rem) / scale_f if rem > 0.0 else 0.0
            raw_angles.append(math.atan2(-dy, dx))
            if dy > 0.0:
                raw_angles.append(math.atan2(dy, dx))

    for yv in (-pad, max_y + pad):
        y_off = yv - py
        ady = abs(y_off)
        if ady <= rr:
            ady_s = ady * scale_f
            rem = (rr_s - ady_s) * (rr_s + ady_s)
            dx = math.sqrt(rem) / scale_f if rem > 0.0 else 0.0
            raw_angles.append(math.atan2(-y_off, dx))
            if dx > 0.0:
                raw_angles.append(math.atan2(-y_off, -dx))

    splits: list[float] = [ta, tb]
    for alpha in raw_angles:
        k_min = math.floor((ta - alpha) / two_pi)
        k_max = math.ceil((tb - alpha) / two_pi)
        if k_max - k_min > 8:
            k_min = k_max - 8
        for k_wrap in range(k_min, k_max + 1):
            cand = alpha + k_wrap * two_pi
            if ta < cand < tb:
                splits.append(cand)
    splits.sort()

    x_lo = -pad - 1.0
    x_hi = max_x + pad + 1.0
    y_lo = -pad - 1.0
    y_hi = max_y + pad + 1.0
    visible_intervals: list[tuple[float, float]] = []
    for i in range(len(splits) - 1):
        a0 = splits[i]
        a1 = splits[i + 1]
        if a1 <= a0:
            continue
        mid = 0.5 * (a0 + a1)
        xm = px + rr * math.cos(mid)
        ym = py - rr * math.sin(mid)
        if x_lo <= xm <= x_hi and y_lo <= ym <= y_hi:
            visible_intervals.append((a0, a1))

    if not visible_intervals:
        return

    max_total_steps = max(32, 4 * (w + h))
    raw_steps: list[int] = []
    for a0, a1 in visible_intervals:
        arc_px = rr * (a1 - a0)
        if not math.isfinite(arc_px) or arc_px > max_total_steps:
            raw_steps.append(max_total_steps)
        else:
            raw_steps.append(max(4, int(math.ceil(arc_px))))

    total_raw = sum(raw_steps)
    if total_raw > max_total_steps:
        step_counts = [
            max(4, int(round(max_total_steps * (s / total_raw))))
            for s in raw_steps
        ]
        while sum(step_counts) > max_total_steps:
            idx_max = max(range(len(step_counts)), key=step_counts.__getitem__)
            if step_counts[idx_max] <= 4:
                break
            step_counts[idx_max] -= 1
    else:
        step_counts = raw_steps

    for (a0, a1), n_steps in zip(visible_intervals, step_counts):
        da = a1 - a0
        pts_run: list[tuple[float, float]] = []
        prev_x = px + rr * math.cos(a0)
        prev_y = py - rr * math.sin(a0)
        for k in range(1, n_steps + 1):
            ang = a0 + da * (k / n_steps)
            cur_x = px + rr * math.cos(ang)
            cur_y = py - rr * math.sin(ang)
            clipped = _clip_segment_2d(prev_x, prev_y, cur_x, cur_y, 0.0, 0.0, max_x, max_y)
            if clipped is not None:
                cx0, cy0, cx1, cy1 = clipped
                if not pts_run:
                    pts_run.append((cx0, cy0))
                    pts_run.append((cx1, cy1))
                elif abs(pts_run[-1][0] - cx0) <= 1e-6 and abs(pts_run[-1][1] - cy0) <= 1e-6:
                    pts_run.append((cx1, cy1))
                else:
                    ws.v_pline(pts_run)
                    pts_run = [(cx0, cy0), (cx1, cy1)]
            elif pts_run:
                ws.v_pline(pts_run)
                pts_run = []
            prev_x, prev_y = cur_x, cur_y
        if pts_run:
            ws.v_pline(pts_run)


def _to_number(val: Any, context: str = "numeric value") -> float:
    if isinstance(val, bool):
        return 1.0 if val else 0.0
    if isinstance(val, (int, float)):
        try:
            out = float(val)
        except OverflowError as exc:
            raise LogoRuntimeError(f"Numeric overflow in {context}") from exc
        if not math.isfinite(out):
            raise LogoRuntimeError(f"Non-finite number in {context}: {val!r}")
        return out
    if isinstance(val, str):
        try:
            out = float(val)
        except ValueError as exc:
            raise LogoRuntimeError(f"Expected {context}, got word {val!r}") from exc
        if not math.isfinite(out):
            raise LogoRuntimeError(f"Non-finite number in {context}: {val!r}")
        return out
    raise LogoRuntimeError(f"Expected {context}, got {val!r}")


def _finite_result(val: float, context: str) -> float:
    if not math.isfinite(val):
        raise LogoRuntimeError(f"Numeric overflow / non-finite result in {context}")
    return val


def _is_truthy(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0.0
    if isinstance(val, str):
        up = val.strip().upper()
        if up in ("", "FALSE", "0"):
            return False
        return True
    if isinstance(val, list):
        return len(val) > 0
    return bool(val)


def _tokenize_logo(source: str) -> list[_Token]:
    tokens: list[_Token] = []
    i = 0
    n = len(source)
    line = 1
    while i < n:
        ch = source[i]
        if ch == "\r":
            i += 1
            continue
        if ch == "\n":
            tokens.append(_Token("NEWLINE", "\n", line))
            line += 1
            i += 1
            continue
        if ch in (" ", "\t"):
            i += 1
            continue
        if ch == ";":
            while i < n and source[i] != "\n":
                i += 1
            continue
        if ch == "[":
            tokens.append(_Token("LBRACK", "[", line))
            i += 1
            continue
        if ch == "]":
            tokens.append(_Token("RBRACK", "]", line))
            i += 1
            continue
        if ch == "(":
            tokens.append(_Token("LPAREN", "(", line))
            i += 1
            continue
        if ch == ")":
            tokens.append(_Token("RPAREN", ")", line))
            i += 1
            continue
        if i + 1 < n and source[i : i + 2] in ("<=", ">=", "<>", "!="):
            tokens.append(_Token("OP", source[i : i + 2], line))
            i += 2
            continue
        is_signed_num = (
            ch in "+-"
            and (i == 0 or source[i - 1] in (" ", "\t", "\r", "\n", "[", "(", "+", "-", "*", "/", "%", "=", "<", ">"))
            and i + 1 < n
            and (source[i + 1].isdigit() or (source[i + 1] == "." and i + 2 < n and source[i + 2].isdigit()))
        )
        if not is_signed_num and ch in "+-*/%=<>":
            tokens.append(_Token("OP", ch, line))
            i += 1
            continue
        if ch == '"':
            i += 1
            start = i
            while i < n and source[i] not in (" ", "\t", "\r", "\n", "[", "]", "(", ")"):
                i += 1
            tokens.append(_Token("WORD", source[start:i], line))
            continue
        if ch == ":":
            i += 1
            start = i
            while i < n and (source[i].isalnum() or source[i] in "_?."):
                i += 1
            name = source[start:i].upper()
            if not name:
                raise LogoSyntaxError(f"Line {line}: empty variable reference ':'")
            tokens.append(_Token("VAR", name, line))
            continue
        if is_signed_num or ch.isdigit() or (ch == "." and i + 1 < n and source[i + 1].isdigit()):
            start = i
            seen_dot = ch == "."
            i += 1
            while i < n:
                c = source[i]
                if c.isdigit():
                    i += 1
                elif c == "." and not seen_dot:
                    seen_dot = True
                    i += 1
                else:
                    break
            raw = source[start:i]
            if "." in raw:
                try:
                    val: int | float = float(raw)
                except ValueError as exc:
                    raise LogoSyntaxError(f"Line {line}: invalid numeric literal {raw!r}") from exc
                if not math.isfinite(val):
                    raise LogoSyntaxError(f"Line {line}: numeric literal overflow")
            else:
                if len(raw) > 4200:
                    raise LogoSyntaxError(f"Line {line}: integer literal exceeds maximum digit length")
                try:
                    val = int(raw)
                except ValueError as exc:
                    raise LogoSyntaxError(f"Line {line}: invalid integer literal") from exc
            tokens.append(_Token("NUMBER", val, line))
            continue
        if ch.isalpha() or ch in "_":
            start = i
            i += 1
            while i < n and (source[i].isalnum() or source[i] in "_?."):
                i += 1
            ident = source[start:i].upper()
            tokens.append(_Token("IDENT", ident, line))
            continue
        raise LogoSyntaxError(f"Line {line}: unexpected character {ch!r}")
    return tokens


class _TokenStream:
    def __init__(self, tokens: tuple[_Token, ...] | list[_Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    def skip_newlines(self) -> None:
        while self.pos < len(self.tokens) and self.tokens[self.pos].kind == "NEWLINE":
            self.pos += 1

    def peek(self, skip_nl: bool = True) -> _Token | None:
        idx = self.pos
        if skip_nl:
            while idx < len(self.tokens) and self.tokens[idx].kind == "NEWLINE":
                idx += 1
        if idx < len(self.tokens):
            return self.tokens[idx]
        return None

    def next(self, skip_nl: bool = True) -> _Token | None:
        if skip_nl:
            self.skip_newlines()
        if self.pos >= len(self.tokens):
            return None
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def at_end(self) -> bool:
        return self.peek(skip_nl=True) is None


class TurtleEngine:
    """Pure-stdlib learnable/teachable Logo Turtle Graphics interpreter & VDI exporter."""

    def __init__(
        self,
        width: int = 480,
        height: int = 360,
        max_steps: int = 50000,
        max_depth: int = 64,
        seed: int = 1967,
    ) -> None:
        w = _req_int(width, "width")
        h = _req_int(height, "height")
        ms = _req_int(max_steps, "max_steps")
        md = _req_int(max_depth, "max_depth")
        sd = _req_int(seed, "seed")
        if w < 16 or h < 16 or ms < 1 or md < 1:
            raise ValueError("width/height must be >= 16 and max_steps/max_depth >= 1")

        self.width: int = w
        self.height: int = h
        self.max_steps: int = ms
        self.max_depth: int = md
        self.seed: int = sd
        self._rng: random.Random = random.Random(self.seed)

        self.procedures: dict[str, LogoProcedure] = {}
        self.globals: dict[str, Any] = {}
        self._locals_stack: list[dict[str, Any]] = []
        self._repcount_stack: list[int] = []

        self.x: float = 0.0
        self.y: float = 0.0
        self.heading: float = 0.0
        self.pen_down: bool = True
        self.pen_color: int = 1
        self.pen_width: int = 1
        self.bg_color: int = 0
        self.visible: bool = True
        self.segments: list[TurtleSegment] = []
        self.arcs: list[TurtleArc] = []
        self.labels: list[tuple[float, float, str, int]] = []
        self.output: list[str] = []
        self.trace: list[dict[str, Any]] = []
        self._steps_used: int = 0

    def reset(self, clear_procedures: bool = False) -> None:
        """Reset turtle position, canvas, variables, and optionally learned procedures."""
        self.x = 0.0
        self.y = 0.0
        self.heading = 0.0
        self.pen_down = True
        self.pen_color = 1
        self.pen_width = 1
        self.bg_color = 0
        self.visible = True
        self.segments.clear()
        self.arcs.clear()
        self.labels.clear()
        self.output.clear()
        self.trace.clear()
        self.globals.clear()
        self._locals_stack.clear()
        self._repcount_stack.clear()
        self._rng = random.Random(self.seed)
        if clear_procedures:
            self.procedures.clear()

    def _clear_screen(self, home_turtle: bool = True) -> None:
        self.segments.clear()
        self.arcs.clear()
        self.labels.clear()
        if home_turtle:
            self.x = 0.0
            self.y = 0.0
            self.heading = 0.0

    def _tick(self, op: str) -> None:
        self._steps_used += 1
        if self._steps_used > self.max_steps:
            raise LogoLimitError(f"Execution exceeded max_steps ({self.max_steps}) at {op}")

    def _record_trace(self, cmd: str) -> None:
        if len(self.trace) < 500:
            self.trace.append(
                {
                    "step": self._steps_used,
                    "cmd": cmd,
                    "x": round(self.x, 3),
                    "y": round(self.y, 3),
                    "heading": round(self.heading, 3),
                    "pen_down": self.pen_down,
                }
            )

    def _get_var(self, name: str) -> Any:
        key = name.upper()
        for frame in reversed(self._locals_stack):
            if key in frame:
                return frame[key]
        if key in self.globals:
            return self.globals[key]
        raise LogoRuntimeError(f"Undefined variable :{name}")

    def _set_var(self, name: str, val: Any, force_local: bool = False) -> None:
        key = name.upper()
        if force_local:
            if not self._locals_stack:
                self.globals[key] = val
            else:
                self._locals_stack[-1][key] = val
            return
        for frame in reversed(self._locals_stack):
            if key in frame:
                frame[key] = val
                return
        self.globals[key] = val

    def _resolve_color(self, val: Any) -> int:
        if isinstance(val, str):
            key = val.strip().lower()
            if key in LOGO_COLOR_NAMES:
                return LOGO_COLOR_NAMES[key]
            try:
                fval = float(val)
            except ValueError as exc:
                raise LogoRuntimeError(f"Unknown color {val!r}") from exc
            if not math.isfinite(fval):
                raise LogoRuntimeError(f"Unknown color {val!r}")
            return int(fval) & 0x0F
        num = int(round(_to_number(val, "color index")))
        return num & 0x0F

    def _move_to(self, nx: float, ny: float) -> None:
        if not (math.isfinite(nx) and math.isfinite(ny)):
            raise LogoRuntimeError(f"Non-finite turtle coordinates ({nx!r}, {ny!r})")
        if self.pen_down:
            self.segments.append(
                TurtleSegment(self.x, self.y, nx, ny, self.pen_color, self.pen_width)
            )
        self.x = nx
        self.y = ny

    def _move_forward(self, dist: float) -> None:
        rad = math.radians(self.heading)
        nx = self.x + dist * math.sin(rad)
        ny = self.y + dist * math.cos(rad)
        self._move_to(nx, ny)

    def _read_bracket_tokens(self, stream: _TokenStream) -> tuple[_Token, ...]:
        tok = stream.next(skip_nl=True)
        if tok is None or tok.kind != "LBRACK":
            raise LogoSyntaxError("Expected '[' block")
        depth = 1
        collected: list[_Token] = []
        while True:
            nxt = stream.next(skip_nl=False)
            if nxt is None:
                raise LogoSyntaxError("Unterminated '[' block")
            if nxt.kind == "LBRACK":
                depth += 1
                collected.append(nxt)
            elif nxt.kind == "RBRACK":
                depth -= 1
                if depth == 0:
                    break
                collected.append(nxt)
            else:
                collected.append(nxt)
        return tuple(collected)

    def _read_list_literal(self, stream: _TokenStream) -> list[Any]:
        inner = self._read_bracket_tokens(stream)
        items: list[Any] = []
        sub = _TokenStream(inner)
        while not sub.at_end():
            t = sub.next(skip_nl=True)
            if t is None:
                break
            if t.kind == "LBRACK":
                sub.pos -= 1
                items.append(self._read_list_literal(sub))
            elif t.kind == "OP" and t.value in ("-", "+"):
                nxt = sub.peek(skip_nl=False)
                if nxt is not None and nxt.kind == "NUMBER":
                    sub.next(skip_nl=False)
                    items.append(-nxt.value if t.value == "-" else nxt.value)
                else:
                    items.append(t.value)
            elif t.kind in ("NUMBER", "WORD", "IDENT"):
                items.append(t.value)
            elif t.kind == "VAR":
                items.append(self._get_var(t.value))
            else:
                items.append(t.value)
        return items

    # --- Recursive-Descent Expression Parser ---

    def _parse_expr(self, stream: _TokenStream) -> Any:
        return self._parse_comparison(stream)

    def _parse_comparison(self, stream: _TokenStream) -> Any:
        left = self._parse_add(stream)
        while True:
            tok = stream.peek(skip_nl=False)
            if tok is not None and tok.kind == "OP" and tok.value in ("=", "<", ">", "<=", ">=", "<>", "!="):
                stream.next(skip_nl=False)
                right = self._parse_add(stream)
                op = tok.value
                if isinstance(left, str) or isinstance(right, str):
                    ls, rs = str(left), str(right)
                    if op == "=":
                        res = ls == rs
                    elif op in ("<>", "!="):
                        res = ls != rs
                    elif op == "<":
                        res = ls < rs
                    elif op == ">":
                        res = ls > rs
                    elif op == "<=":
                        res = ls <= rs
                    else:
                        res = ls >= rs
                else:
                    lf = _to_number(left, f"comparison '{op}'")
                    rf = _to_number(right, f"comparison '{op}'")
                    if op == "=":
                        res = lf == rf
                    elif op in ("<>", "!="):
                        res = lf != rf
                    elif op == "<":
                        res = lf < rf
                    elif op == ">":
                        res = lf > rf
                    elif op == "<=":
                        res = lf <= rf
                    else:
                        res = lf >= rf
                left = 1 if res else 0
            else:
                break
        return left

    def _parse_add(self, stream: _TokenStream) -> Any:
        left = self._parse_mul(stream)
        while True:
            tok = stream.peek(skip_nl=False)
            if tok is not None and tok.kind == "OP" and tok.value in ("+", "-"):
                stream.next(skip_nl=False)
                right = self._parse_mul(stream)
                lf = _to_number(left, f"'{tok.value}'")
                rf = _to_number(right, f"'{tok.value}'")
                res = (lf + rf) if tok.value == "+" else (lf - rf)
                left = _finite_result(res, f"'{tok.value}'")
            else:
                break
        return left

    def _parse_mul(self, stream: _TokenStream) -> Any:
        left = self._parse_unary(stream)
        while True:
            tok = stream.peek(skip_nl=False)
            if tok is not None and tok.kind == "OP" and tok.value in ("*", "/", "%"):
                stream.next(skip_nl=False)
                right = self._parse_unary(stream)
                lf = _to_number(left, f"'{tok.value}'")
                rf = _to_number(right, f"'{tok.value}'")
                if tok.value == "*":
                    left = _finite_result(lf * rf, "'*'")
                elif tok.value == "/":
                    if rf == 0.0:
                        raise LogoRuntimeError("Division by zero")
                    left = _finite_result(lf / rf, "'/'")
                else:
                    if rf == 0.0:
                        raise LogoRuntimeError("Modulo by zero")
                    left = _finite_result(lf % rf, "'%'")
            else:
                break
        return left

    def _parse_unary(self, stream: _TokenStream) -> Any:
        tok = stream.peek(skip_nl=False)
        if tok is not None and tok.kind == "OP" and tok.value in ("+", "-"):
            stream.next(skip_nl=False)
            val = _to_number(self._parse_unary(stream), f"unary '{tok.value}'")
            return _finite_result(-val if tok.value == "-" else val, f"unary '{tok.value}'")
        return self._parse_primary(stream)

    def _parse_primary(self, stream: _TokenStream) -> Any:
        tok = stream.next(skip_nl=True)
        if tok is None:
            raise LogoSyntaxError("Unexpected end of expression")
        if tok.kind in ("NUMBER", "WORD"):
            return tok.value
        if tok.kind == "VAR":
            return self._get_var(tok.value)
        if tok.kind == "LPAREN":
            val = self._parse_expr(stream)
            close = stream.next(skip_nl=True)
            if close is None or close.kind != "RPAREN":
                raise LogoSyntaxError(f"Line {tok.line}: missing closing ')'")
            return val
        if tok.kind == "LBRACK":
            stream.pos -= 1
            return self._read_list_literal(stream)
        if tok.kind == "IDENT":
            name = tok.value
            if name == "REPCOUNT":
                return self._repcount_stack[-1] if self._repcount_stack else 0
            if name == "XCOR":
                return self.x
            if name == "YCOR":
                return self.y
            if name == "HEADING":
                return self.heading
            if name == "PI":
                return math.pi
            if name == "TRUE":
                return 1
            if name == "FALSE":
                return 0
            if name == "RANDOM":
                n = int(_to_number(self._parse_expr(stream), "RANDOM"))
                if n <= 0:
                    raise LogoRuntimeError(f"RANDOM argument must be >= 1, got {n}")
                return self._rng.randrange(n)
            if name == "SIN":
                return math.sin(math.radians(_to_number(self._parse_expr(stream), "SIN")))
            if name == "COS":
                return math.cos(math.radians(_to_number(self._parse_expr(stream), "COS")))
            if name == "TAN":
                return _finite_result(math.tan(math.radians(_to_number(self._parse_expr(stream), "TAN"))), "TAN")
            if name == "SQRT":
                v = _to_number(self._parse_expr(stream), "SQRT")
                if v < 0.0:
                    raise LogoRuntimeError(f"SQRT domain error for {v}")
                return _finite_result(math.sqrt(v), "SQRT")
            if name == "ABS":
                return _finite_result(abs(_to_number(self._parse_expr(stream), "ABS")), "ABS")
            if name == "INT":
                return int(_to_number(self._parse_expr(stream), "INT"))
            if name == "ROUND":
                return round(_to_number(self._parse_expr(stream), "ROUND"))
            if name == "NOT":
                return 0 if _is_truthy(self._parse_expr(stream)) else 1
            if name == "THING":
                vname = str(self._parse_expr(stream))
                return self._get_var(vname)
            if name == "COUNT":
                arg = self._parse_expr(stream)
                return len(arg) if isinstance(arg, (list, str)) else len(str(arg))
            if name == "ITEM":
                idx = int(_to_number(self._parse_expr(stream), "ITEM"))
                seq = self._parse_expr(stream)
                if not isinstance(seq, (list, str)) or idx < 1 or idx > len(seq):
                    raise LogoRuntimeError(f"ITEM index {idx} out of range")
                return seq[idx - 1]
            if name in ("SUM", "DIFFERENCE", "PRODUCT", "QUOTIENT", "MOD", "REMAINDER", "POWER", "AND", "OR", "LIST"):
                a = self._parse_expr(stream)
                b = self._parse_expr(stream)
                if name == "LIST":
                    return [a, b]
                if name == "AND":
                    return 1 if (_is_truthy(a) and _is_truthy(b)) else 0
                if name == "OR":
                    return 1 if (_is_truthy(a) or _is_truthy(b)) else 0
                af = _to_number(a, name)
                bf = _to_number(b, name)
                if name == "SUM":
                    return _finite_result(af + bf, "SUM")
                if name == "DIFFERENCE":
                    return _finite_result(af - bf, "DIFFERENCE")
                if name == "PRODUCT":
                    return _finite_result(af * bf, "PRODUCT")
                if name == "QUOTIENT":
                    if bf == 0.0:
                        raise LogoRuntimeError("Division by zero in QUOTIENT")
                    return _finite_result(af / bf, "QUOTIENT")
                if name in ("MOD", "REMAINDER"):
                    if bf == 0.0:
                        raise LogoRuntimeError(f"Division by zero in {name}")
                    return _finite_result(af % bf, name)
                try:
                    res = math.pow(af, bf)
                except (ValueError, OverflowError) as exc:
                    raise LogoRuntimeError(f"POWER error: {exc}") from exc
                return _finite_result(res, "POWER")
            if name in self.procedures:
                return self._call_procedure(name, stream)
            raise LogoRuntimeError(f"Line {tok.line}: unknown reporter or value {name!r}")
        raise LogoSyntaxError(f"Line {tok.line}: unexpected token {tok.value!r} in expression")

    # --- Procedure Definition & Invocation ---

    def _parse_to_definition(self, stream: _TokenStream) -> None:
        name_tok = stream.next(skip_nl=False)
        if name_tok is None or name_tok.kind != "IDENT":
            raise LogoSyntaxError("Expected procedure name after TO")
        proc_name = name_tok.value
        if proc_name in _RESERVED_WORDS:
            raise LogoSyntaxError(f"Cannot redefine reserved Logo keyword {proc_name!r}")

        params: list[str] = []
        while True:
            nxt = stream.peek(skip_nl=False)
            if nxt is not None and nxt.kind == "VAR":
                stream.next(skip_nl=False)
                if nxt.value in params:
                    raise LogoSyntaxError(f"Duplicate parameter :{nxt.value} in TO {proc_name}")
                params.append(nxt.value)
            else:
                break

        body: list[_Token] = []
        found_end = False
        while True:
            tok = stream.next(skip_nl=False)
            if tok is None:
                break
            if tok.kind == "IDENT" and tok.value == "TO":
                raise LogoSyntaxError(f"Nested TO inside {proc_name} is not allowed")
            if tok.kind == "IDENT" and tok.value == "END":
                found_end = True
                break
            body.append(tok)

        if not found_end:
            raise LogoSyntaxError(f"Missing END for procedure {proc_name}")

        # Pre-body registration enables direct recursion immediately
        self.procedures[proc_name] = LogoProcedure(
            name=proc_name,
            params=tuple(params),
            body_tokens=tuple(body),
        )

    def _call_procedure(self, proc_name: str, arg_stream: _TokenStream) -> Any:
        proc = self.procedures[proc_name]
        args = [self._parse_expr(arg_stream) for _ in proc.params]
        if len(self._locals_stack) >= self.max_depth:
            raise LogoLimitError(
                f"Recursion exceeded max_depth ({self.max_depth}) calling {proc_name}"
            )
        frame = {p: val for p, val in zip(proc.params, args)}
        self._locals_stack.append(frame)
        try:
            self._exec_stream(_TokenStream(proc.body_tokens), allow_to=False)
        except _LogoStop:
            return None
        except _LogoOutput as out:
            return out.value
        finally:
            self._locals_stack.pop()
        return None

    # --- Statement Execution ---

    def _exec_stream(self, stream: _TokenStream, allow_to: bool = True) -> None:
        while not stream.at_end():
            tok = stream.next(skip_nl=True)
            if tok is None:
                break
            if tok.kind != "IDENT":
                raise LogoSyntaxError(f"Line {tok.line}: expected command, got {tok.value!r}")

            cmd = tok.value
            self._tick(cmd)

            if cmd == "TO":
                if not allow_to:
                    raise LogoSyntaxError(f"Line {tok.line}: TO cannot appear inside a block")
                self._parse_to_definition(stream)
                continue
            if cmd == "END":
                raise LogoSyntaxError(f"Line {tok.line}: unexpected END without matching TO")

            if cmd in ("FD", "FORWARD"):
                dist = _to_number(self._parse_expr(stream), cmd)
                self._move_forward(dist)
                self._record_trace(cmd)
            elif cmd in ("BK", "BACK", "BACKWARD"):
                dist = _to_number(self._parse_expr(stream), cmd)
                self._move_forward(-dist)
                self._record_trace(cmd)
            elif cmd in ("RT", "RIGHT"):
                deg = _to_number(self._parse_expr(stream), cmd)
                self.heading = (self.heading + deg) % 360.0
                self._record_trace(cmd)
            elif cmd in ("LT", "LEFT"):
                deg = _to_number(self._parse_expr(stream), cmd)
                self.heading = (self.heading - deg) % 360.0
                self._record_trace(cmd)
            elif cmd in ("PU", "PENUP"):
                self.pen_down = False
                self._record_trace(cmd)
            elif cmd in ("PD", "PENDOWN"):
                self.pen_down = True
                self._record_trace(cmd)
            elif cmd == "HOME":
                self._move_to(0.0, 0.0)
                self.heading = 0.0
                self._record_trace(cmd)
            elif cmd in ("CS", "CLEARSCREEN"):
                self._clear_screen(home_turtle=True)
                self._record_trace(cmd)
            elif cmd == "CLEAN":
                self._clear_screen(home_turtle=False)
                self._record_trace(cmd)
            elif cmd == "SETXY":
                nx = _to_number(self._parse_expr(stream), "SETXY x")
                ny = _to_number(self._parse_expr(stream), "SETXY y")
                self._move_to(nx, ny)
                self._record_trace(cmd)
            elif cmd == "SETX":
                nx = _to_number(self._parse_expr(stream), "SETX")
                self._move_to(nx, self.y)
                self._record_trace(cmd)
            elif cmd == "SETY":
                ny = _to_number(self._parse_expr(stream), "SETY")
                self._move_to(self.x, ny)
                self._record_trace(cmd)
            elif cmd == "SETPOS":
                pos_val = self._parse_expr(stream)
                if not isinstance(pos_val, list) or len(pos_val) != 2:
                    raise LogoRuntimeError(f"SETPOS expects a 2-element list [x y], got {pos_val!r}")
                nx = _to_number(pos_val[0], "SETPOS x")
                ny = _to_number(pos_val[1], "SETPOS y")
                self._move_to(nx, ny)
                self._record_trace(cmd)
            elif cmd in ("SETHEADING", "SETH"):
                deg = _to_number(self._parse_expr(stream), cmd)
                self.heading = deg % 360.0
                self._record_trace(cmd)
            elif cmd in ("SETPENCOLOR", "SETPC", "SETPCOLOR"):
                self.pen_color = self._resolve_color(self._parse_expr(stream))
                self._record_trace(cmd)
            elif cmd in ("SETPENSIZE", "SETPENWIDTH"):
                arg = self._parse_expr(stream)
                if isinstance(arg, list) and arg:
                    arg = arg[0]
                pw = int(round(_to_number(arg, cmd)))
                self.pen_width = max(1, min(15, pw))
                self._record_trace(cmd)
            elif cmd == "SETBG":
                self.bg_color = self._resolve_color(self._parse_expr(stream))
                self._record_trace(cmd)
            elif cmd in ("ST", "SHOWTURTLE"):
                self.visible = True
            elif cmd in ("HT", "HIDETURTLE"):
                self.visible = False
            elif cmd == "ARC":
                angle = _to_number(self._parse_expr(stream), "ARC angle")
                radius = _to_number(self._parse_expr(stream), "ARC radius")
                if radius < 0.0:
                    raise LogoRuntimeError(f"ARC radius must be >= 0, got {radius}")
                if self.pen_down and radius > 0.0 and angle != 0.0:
                    self.arcs.append(
                        TurtleArc(
                            cx=self.x,
                            cy=self.y,
                            radius=radius,
                            start_heading=self.heading,
                            sweep_deg=angle,
                            color=self.pen_color,
                            width=self.pen_width,
                        )
                    )
                self._record_trace(cmd)
            elif cmd == "LABEL":
                text = str(self._parse_expr(stream))
                self.labels.append((self.x, self.y, text, self.pen_color))
            elif cmd == "REPEAT":
                cnt_raw = _to_number(self._parse_expr(stream), "REPEAT count")
                count = int(cnt_raw)
                if count < 0:
                    raise LogoRuntimeError(f"REPEAT count must be >= 0, got {count}")
                block = self._read_bracket_tokens(stream)
                for idx in range(1, count + 1):
                    self._tick("REPEAT_ITER")
                    self._repcount_stack.append(idx)
                    try:
                        self._exec_stream(_TokenStream(block), allow_to=False)
                    finally:
                        self._repcount_stack.pop()
            elif cmd == "IF":
                cond = self._parse_expr(stream)
                block = self._read_bracket_tokens(stream)
                if _is_truthy(cond):
                    self._exec_stream(_TokenStream(block), allow_to=False)
            elif cmd == "IFELSE":
                cond = self._parse_expr(stream)
                t_block = self._read_bracket_tokens(stream)
                f_block = self._read_bracket_tokens(stream)
                chosen = t_block if _is_truthy(cond) else f_block
                self._exec_stream(_TokenStream(chosen), allow_to=False)
            elif cmd == "MAKE":
                vname = self._parse_expr(stream)
                if not isinstance(vname, str) or not vname.strip():
                    raise LogoRuntimeError("MAKE expects a variable name word (e.g. \"x)")
                val = self._parse_expr(stream)
                self._set_var(vname, val, force_local=False)
            elif cmd == "LOCAL":
                vname = self._parse_expr(stream)
                names = vname if isinstance(vname, list) else [vname]
                for nm in names:
                    if not isinstance(nm, str) or not nm.strip():
                        raise LogoRuntimeError("LOCAL expects a variable name word")
                    self._set_var(nm, 0, force_local=True)
            elif cmd == "LOCALMAKE":
                vname = self._parse_expr(stream)
                if not isinstance(vname, str) or not vname.strip():
                    raise LogoRuntimeError("LOCALMAKE expects a variable name word")
                val = self._parse_expr(stream)
                self._set_var(vname, val, force_local=True)
            elif cmd in ("PRINT", "PR", "SHOW"):
                val = self._parse_expr(stream)
                if isinstance(val, list):
                    txt = " ".join(str(x) for x in val)
                elif isinstance(val, float) and val.is_integer():
                    txt = str(int(val))
                else:
                    txt = str(val)
                self.output.append(txt)
            elif cmd == "STOP":
                raise _LogoStop()
            elif cmd in ("OUTPUT", "OP"):
                raise _LogoOutput(self._parse_expr(stream))
            elif cmd == "CLEARPROCS":
                self.procedures.clear()
            elif cmd == "ERASE":
                pname = str(self._parse_expr(stream)).upper()
                self.procedures.pop(pname, None)
            elif cmd in self.procedures:
                self._call_procedure(cmd, stream)
            else:
                raise LogoRuntimeError(f"Line {tok.line}: unknown command or procedure {cmd!r}")

    def run(self, program: str, clear_before: bool = False) -> dict[str, Any]:
        """Execute Logo source code and return JSON-safe state, segments, arcs, and trace."""
        if not isinstance(program, str):
            raise ValueError("program must be a string")
        if clear_before:
            self.reset(clear_procedures=False)
        self._steps_used = 0
        self.trace.clear()
        self.output.clear()
        ok = True
        err: str | None = None
        try:
            tokens = _tokenize_logo(program)
            self._exec_stream(_TokenStream(tokens), allow_to=True)
        except (_LogoStop, _LogoOutput):
            pass
        except LogoError as exc:
            ok = False
            err = str(exc)

        return {
            "ok": ok,
            "error": err,
            "procedures": sorted(self.procedures.keys()),
            "segments": [s.to_dict() for s in self.segments],
            "arcs": [a.to_dict() for a in self.arcs],
            "trace": list(self.trace[-500:]),
            "steps_used": self._steps_used,
            "output": list(self.output),
            "turtle": {
                "x": round(self.x, 4),
                "y": round(self.y, 4),
                "heading": round(self.heading, 4),
                "pen_down": self.pen_down,
                "pen_color": self.pen_color,
                "pen_width": self.pen_width,
                "bg_color": self.bg_color,
                "visible": self.visible,
            },
        }

    @staticmethod
    def list_lessons() -> list[dict[str, str]]:
        return [dict(item) for item in LIST_LESSONS]

    def run_lesson(self, lesson_id: str) -> dict[str, Any]:
        if not isinstance(lesson_id, str) or lesson_id.strip() not in TURTLE_LESSONS:
            raise ValueError(
                f"Unknown Logo lesson {lesson_id!r}; expected one of {tuple(TURTLE_LESSONS)}"
            )
        spec = TURTLE_LESSONS[lesson_id.strip()]
        self.reset(clear_procedures=False)
        res = self.run(spec["code"], clear_before=False)
        res["lesson_id"] = spec["id"]
        res["title"] = spec["title"]
        return res

    def render_vdi(
        self,
        width: int | None = None,
        height: int | None = None,
        draw_turtle: bool = True,
    ) -> VDIWorkstation:
        """Render recorded turtle segments, arcs, labels, and cursor onto VDIWorkstation."""
        w = self.width if width is None else _req_int(width, "width")
        h = self.height if height is None else _req_int(height, "height")
        if w < 16 or h < 16:
            raise ValueError("Render width and height must be >= 16")

        ws = VDIWorkstation(w, h)
        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_bkcolor(self.bg_color)
        ws.v_clrwk()
        ws.vs_clip(True, (0, 0, w - 1, h - 1))

        cx = (w - 1) * 0.5
        cy = (h - 1) * 0.5
        sx = w / float(self.width)
        sy = h / float(self.height)
        scale = min(sx, sy)

        ws.vsl_type(LT_SOLID)
        max_x = float(w - 1)
        max_y = float(h - 1)
        for seg in self.segments:
            px0 = cx + seg.x0 * scale
            py0 = cy - seg.y0 * scale
            px1 = cx + seg.x1 * scale
            py1 = cy - seg.y1 * scale
            clipped = _clip_segment_2d(px0, py0, px1, py1, 0.0, 0.0, max_x, max_y)
            if clipped is None:
                continue
            cx0, cy0, cx1, cy1 = clipped
            ws.vsl_color(seg.color)
            ws.vsl_width(max(1, seg.width))
            ws.v_pline([(cx0, cy0), (cx1, cy1)])

        max_arc_rr = float(max(w, h) * 4)
        for arc in self.arcs:
            ws.vsl_color(arc.color)
            ws.vsl_width(max(1, arc.width))
            px = cx + arc.cx * scale
            py = cy - arc.cy * scale
            rr = max(1.0, arc.radius * scale)
            if not (math.isfinite(px) and math.isfinite(py) and math.isfinite(rr)):
                continue

            pad = float(arc.width) + 1.0
            near_x = min(max(px, 0.0), max_x)
            near_y = min(max(py, 0.0), max_y)
            min_dist = math.hypot(px - near_x, py - near_y)
            far_x = max_x if px < 0.5 * max_x else 0.0
            far_y = max_y if py < 0.5 * max_y else 0.0
            max_dist = math.hypot(px - far_x, py - far_y)
            if rr + pad < min_dist or rr - pad > max_dist:
                continue

            if abs(arc.sweep_deg) >= 359.95:
                if rr > max_arc_rr:
                    theta_mid = math.atan2(-(max_y * 0.5 - py), max_x * 0.5 - px)
                    _draw_clipped_arc_vdi(
                        ws,
                        px,
                        py,
                        rr,
                        theta_mid - math.pi,
                        theta_mid + math.pi,
                        max_x,
                        max_y,
                        pad,
                        w,
                        h,
                    )
                else:
                    ws.v_arc(px, py, rr, 0, 3600)
                continue

            if rr > max_arc_rr:
                if arc.sweep_deg >= 0.0:
                    theta_b = math.radians(90.0 - arc.start_heading)
                    theta_a = theta_b - math.radians(arc.sweep_deg)
                else:
                    theta_a = math.radians(90.0 - arc.start_heading)
                    theta_b = theta_a + math.radians(-arc.sweep_deg)
                _draw_clipped_arc_vdi(
                    ws, px, py, rr, theta_a, theta_b, max_x, max_y, pad, w, h
                )
            else:
                if arc.sweep_deg >= 0.0:
                    beg_deg = (90.0 - arc.start_heading - arc.sweep_deg) % 360.0
                    end_deg = (90.0 - arc.start_heading) % 360.0
                else:
                    beg_deg = (90.0 - arc.start_heading) % 360.0
                    end_deg = (90.0 - arc.start_heading - arc.sweep_deg) % 360.0
                beg_t = int(round(beg_deg * 10.0))
                end_t = int(round(end_deg * 10.0))
                if 0.0 < abs(arc.sweep_deg) < 1.0 and (beg_t % 3600 == end_t % 3600):
                    # Sub-0.05 deg sweep collapses to 0 tenths of a degree; draw start pixel
                    # instead of letting VDIWorkstation._arc_points treat span == 0 as 360 deg.
                    ang_rad = math.radians(90.0 - arc.start_heading)
                    sx_pt = px + rr * math.cos(ang_rad)
                    sy_pt = py - rr * math.sin(ang_rad)
                    if 0.0 <= sx_pt <= max_x and 0.0 <= sy_pt <= max_y:
                        ws.v_pline([(sx_pt, sy_pt), (sx_pt, sy_pt)])
                    continue
                ws.v_arc(px, py, rr, beg_t, end_t)

        ws.vst_alignment(ALI_LEFT, ALI_TOP)
        ws.vst_height(10)
        for lx, ly, txt, col in self.labels:
            px = cx + lx * scale
            py = cy - ly * scale
            if not (math.isfinite(px) and math.isfinite(py)):
                continue
            if px < -w or px > 2 * w or py < -h or py > 2 * h:
                continue
            ws.vst_color(col)
            ws.v_gtext(px, py, txt)

        if self.visible and draw_turtle:
            tx = cx + self.x * scale
            ty = cy - self.y * scale
            if -20.0 <= tx <= w + 20.0 and -20.0 <= ty <= h + 20.0:
                rad = math.radians(self.heading)
                tip_len = 9.0
                wing_len = 6.0
                tip = (tx + tip_len * math.sin(rad), ty - tip_len * math.cos(rad))
                left_rad = rad - math.radians(140.0)
                right_rad = rad + math.radians(140.0)
                left_pt = (tx + wing_len * math.sin(left_rad), ty - wing_len * math.cos(left_rad))
                right_pt = (tx + wing_len * math.sin(right_rad), ty - wing_len * math.cos(right_rad))
                turtle_col = 3 if self.bg_color != 3 else 1
                ws.vsl_color(turtle_col)
                ws.vsl_width(1)
                ws.v_pline([tip, left_pt, right_pt, tip])
                ws.vsf_interior(FIS_SOLID)
                ws.vsf_color(turtle_col)

        return ws

    def to_png_bytes(
        self,
        width: int | None = None,
        height: int | None = None,
        draw_turtle: bool = True,
    ) -> bytes:
        return self.render_vdi(width=width, height=height, draw_turtle=draw_turtle).to_png_bytes()

    def export_gem(
        self,
        width: int | None = None,
        height: int | None = None,
        draw_turtle: bool = True,
    ) -> bytes:
        return self.render_vdi(width=width, height=height, draw_turtle=draw_turtle).to_gem_bytes()
