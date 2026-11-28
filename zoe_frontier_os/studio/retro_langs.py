"""Creative Studio: 1980s BASIC & Forth Sandboxed Retro Language Interpreters (M2: F9).

Pure Python 3 stdlib interpreters (ZERO eval/exec) featuring:
- BasicInterpreter: Line-numbered 1980s BASIC (LIST, NEW, CLEAR, RUN, PRINT, LET,
  INPUT, IF..THEN..ELSE, GOTO, GOSUB/RETURN, FOR..TO..STEP/NEXT, DIM 1D/2D,
  DATA/READ/RESTORE, REM/', END/STOP, CLS/PLOT/LINE + VDI PNG, math & 1-based string fns)
- ForthVM: Stack-based Forth machine (data/return/loop stacks, : .. ; colon definitions,
  arithmetic/stack/logic, IF..ELSE..THEN, DO..LOOP/+LOOP/I/J/LEAVE,
  BEGIN..UNTIL/WHILE..REPEAT, EXIT, VARIABLE/CONSTANT/@/!/+!, . .S CR SPACE EMIT ." WORDS)

Attribution & Inspiration:
    Inspired by John G. Kemeny and Thomas E. Kurtz (Dartmouth BASIC, 1964) and
    1980s microcomputer BASICs, and by Charles H. Moore (Forth, 1970) and the
    FIG-Forth / Forth-83 stack-machine lineage. Original implementation written from
    scratch for Zoe Frontier OS.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Any, Sequence

from zoe_frontier_os.core.vdi import FIS_SOLID, MD_REPLACE, VDIWorkstation


RETRO_LANGS_ATTRIBUTION: dict[str, str] = {
    "basic": (
        "Inspired by John G. Kemeny & Thomas E. Kurtz (Dartmouth BASIC, 1964) "
        "and 1980s home-computer BASIC interpreters."
    ),
    "forth": (
        "Inspired by Charles H. Moore (Forth, 1970) and FIG-Forth / Forth-83 "
        "threaded stack machines."
    ),
}


class BasicError(RuntimeError):
    """Syntax, runtime, or step-limit error in BasicInterpreter."""

    def __init__(self, message: str, line_num: int | None = None) -> None:
        self.line_num = line_num
        full = f"Line {line_num}: {message}" if line_num is not None else message
        super().__init__(full)


class ForthError(RuntimeError):
    """Syntax, stack, or step-limit error in ForthVM."""


BASIC_SAMPLES: dict[str, dict[str, str]] = {
    "hello_loop": {
        "title": "For-Next Squares & Greeting",
        "code": (
            "10 PRINT \"ZOE FRONTIER BASIC\"\n"
            "20 FOR I = 1 TO 5\n"
            "30 PRINT I; \"^2 =\"; I * I\n"
            "40 NEXT I\n"
            "50 END"
        ),
    },
    "data_primes": {
        "title": "DATA / READ Primes & Subroutine",
        "code": (
            "10 READ N\n"
            "20 IF N < 0 THEN 60\n"
            "30 GOSUB 100\n"
            "40 GOTO 10\n"
            "60 PRINT \"DONE\"\n"
            "70 END\n"
            "100 PRINT \"PRIME:\"; N\n"
            "110 RETURN\n"
            "200 DATA 2, 3, 5, 7, 11, -1"
        ),
    },
    "sine_plot": {
        "title": "Low-Res Sine Wave Plot",
        "code": (
            "10 CLS\n"
            "20 LINE 0, 50, 159, 50, 8\n"
            "30 FOR X = 0 TO 159 STEP 2\n"
            "40 Y = INT(50 - 35 * SIN(X * 0.08))\n"
            "50 PLOT X, Y, 3\n"
            "60 NEXT X\n"
            "70 PRINT \"SINE WAVE PLOTTED\"\n"
            "80 END"
        ),
    },
}


FORTH_SAMPLES: dict[str, dict[str, str]] = {
    "factorial": {
        "title": "Iterative Factorial (: FACT)",
        "code": (
            ": FACT ( n -- n! )\n"
            "  1 SWAP 1+ 1 ?DO DROP LOOP ; \n"
            ": FACTORIAL\n"
            "  1 SWAP 1+ 1 DO I * LOOP ;\n"
            "5 FACTORIAL ."
        ).replace(
            ": FACT ( n -- n! )\n  1 SWAP 1+ 1 ?DO DROP LOOP ; \n", ""
        ),
    },
    "fibonacci": {
        "title": "Fibonacci Sequence",
        "code": (
            ": FIB ( n -- fib_n )\n"
            "  DUP 2 < IF EXIT THEN\n"
            "  0 1 ROT 1 DO OVER + SWAP LOOP DROP ;\n"
            "10 FIB ."
        ),
    },
    "loop_squares": {
        "title": "Squares in DO..LOOP",
        "code": (
            ": SQ DUP * ;\n"
            "6 1 DO I SQ . LOOP CR"
        ),
    },
    "variables": {
        "title": "VARIABLE, CONSTANT & +!",
        "code": (
            "100 CONSTANT BASE\n"
            "VARIABLE ACC\n"
            "BASE ACC !\n"
            "25 ACC +!\n"
            "ACC @ ."
        ),
    },
}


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


# ======================================================================
# 1980s BASIC Interpreter (Zero eval / exec)
# ======================================================================


@dataclass(frozen=True)
class _BTok:
    kind: str  # NUMBER, STRING, IDENT, OP, LPAREN, RPAREN, COMMA, SEMI, COLON, REM
    value: Any


@dataclass(frozen=True)
class _BJumpIfFalse:
    cond_toks: list[_BTok]
    target_pc: int


@dataclass(frozen=True)
class _BJump:
    target_pc: int


_BASIC_MATH_FUNCS = frozenset(
    {"SIN", "COS", "TAN", "ATN", "ABS", "INT", "SQR", "LOG", "EXP", "SGN", "RND"}
)
_BASIC_STR_FUNCS = frozenset(
    {"LEN", "LEFT$", "MID$", "RIGHT$", "STR$", "VAL", "CHR$", "ASC"}
)


def _tokenize_basic_line(text: str, line_num: int | None = None) -> list[_BTok]:
    tokens: list[_BTok] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in (" ", "\t", "\r"):
            i += 1
            continue
        if ch == "'":
            if (
                not tokens
                or tokens[-1].kind == "COLON"
                or (tokens[-1].kind == "IDENT" and tokens[-1].value in ("THEN", "ELSE"))
            ):
                tokens.append(_BTok("REM", "REM"))
            break
        if ch == '"':
            i += 1
            start = i
            while i < n and text[i] != '"':
                i += 1
            if i >= n:
                raise BasicError("Unterminated string literal", line_num=line_num)
            tokens.append(_BTok("STRING", text[start:i]))
            i += 1
            continue
        if ch == "(":
            tokens.append(_BTok("LPAREN", "("))
            i += 1
            continue
        if ch == ")":
            tokens.append(_BTok("RPAREN", ")"))
            i += 1
            continue
        if ch == ",":
            tokens.append(_BTok("COMMA", ","))
            i += 1
            continue
        if ch == ";":
            tokens.append(_BTok("SEMI", ";"))
            i += 1
            continue
        if ch == ":":
            tokens.append(_BTok("COLON", ":"))
            i += 1
            continue
        if i + 1 < n and text[i : i + 2] in ("<=", ">=", "<>", "!="):
            tokens.append(_BTok("OP", text[i : i + 2]))
            i += 2
            continue
        if ch in "+-*/^=<>":
            tokens.append(_BTok("OP", ch))
            i += 1
            continue
        if ch.isdigit() or (ch == "." and i + 1 < n and text[i + 1].isdigit()):
            start = i
            seen_dot = ch == "."
            i += 1
            while i < n:
                c = text[i]
                if c.isdigit():
                    i += 1
                elif c == "." and not seen_dot:
                    seen_dot = True
                    i += 1
                elif c in ("e", "E") and i + 1 < n and (
                    text[i + 1].isdigit() or (text[i + 1] in "+-" and i + 2 < n and text[i + 2].isdigit())
                ):
                    i += 1
                    if text[i] in "+-":
                        i += 1
                else:
                    break
            raw = text[start:i]
            if "." in raw or "e" in raw.lower():
                try:
                    val: int | float = float(raw)
                except ValueError as exc:
                    raise BasicError(f"Invalid numeric literal {raw!r}", line_num=line_num) from exc
                if not math.isfinite(val):
                    raise BasicError("Numeric literal overflow", line_num=line_num)
            else:
                if len(raw) > 4200:
                    raise BasicError("Integer literal too large", line_num=line_num)
                try:
                    val = int(raw)
                except ValueError as exc:
                    raise BasicError("Invalid or oversized integer literal", line_num=line_num) from exc
            tokens.append(_BTok("NUMBER", val))
            continue
        if ch.isalpha() or ch == "_":
            start = i
            i += 1
            while i < n and (text[i].isalnum() or text[i] == "_"):
                i += 1
            if i < n and text[i] == "$":
                i += 1
            ident = text[start:i].upper()
            if ident == "REM":
                if (
                    not tokens
                    or tokens[-1].kind == "COLON"
                    or (tokens[-1].kind == "IDENT" and tokens[-1].value in ("THEN", "ELSE"))
                ):
                    tokens.append(_BTok("REM", "REM"))
                break
            tokens.append(_BTok("IDENT", ident))
            continue
        if ch == "?":
            tokens.append(_BTok("IDENT", "PRINT"))
            i += 1
            continue
        raise BasicError(f"Unexpected character {ch!r}", line_num=line_num)
    return tokens


def _format_basic_num(val: int | float) -> str:
    if isinstance(val, int) and not isinstance(val, bool):
        return str(val)
    f = float(val)
    if f.is_integer() and abs(f) < 1e15:
        return str(int(f))
    return f"{f:g}"


def _to_basic_num(val: Any, line_num: int | None, ctx: str = "number") -> float:
    if isinstance(val, bool):
        return 1.0 if val else 0.0
    if isinstance(val, (int, float)):
        try:
            f = float(val)
        except OverflowError as exc:
            raise BasicError(f"Overflow / non-finite value in {ctx}", line_num=line_num) from exc
        if not math.isfinite(f):
            raise BasicError(f"Overflow / non-finite value in {ctx}", line_num=line_num)
        return f
    raise BasicError(f"Type mismatch: expected {ctx}, got string {val!r}", line_num=line_num)


def _norm_basic_num(val: float) -> int | float:
    if val.is_integer() and abs(val) < 1e15:
        return int(val)
    return val


def _require_finite_basic(val: float, line_num: int | None, ctx: str) -> int | float:
    if not math.isfinite(val):
        raise BasicError(f"Overflow / non-finite result in {ctx}", line_num=line_num)
    return _norm_basic_num(val)


class _BTokCursor:
    def __init__(self, tokens: list[_BTok], line_num: int | None) -> None:
        self.tokens = tokens
        self.pos = 0
        self.line_num = line_num

    def peek(self) -> _BTok | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def next(self) -> _BTok | None:
        if self.pos >= len(self.tokens):
            return None
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def at_end(self) -> bool:
        return self.pos >= len(self.tokens)


class BasicInterpreter:
    """Sandboxed 1980s line-numbered BASIC interpreter with VDI low-res graphics."""

    def __init__(
        self,
        max_steps: int = 10000,
        max_call_depth: int = 256,
        max_dim_cells: int = 10000,
        canvas_width: int = 160,
        canvas_height: int = 100,
        seed: int = 1984,
    ) -> None:
        ms = _req_int(max_steps, "max_steps")
        mc = _req_int(max_call_depth, "max_call_depth")
        md = _req_int(max_dim_cells, "max_dim_cells")
        cw = _req_int(canvas_width, "canvas_width")
        ch = _req_int(canvas_height, "canvas_height")
        sd = _req_int(seed, "seed")
        if ms < 1 or mc < 1 or md < 1 or cw < 16 or ch < 16:
            raise ValueError("Invalid BasicInterpreter bounds or canvas dimensions")

        self.max_steps: int = ms
        self.max_call_depth: int = mc
        self.max_dim_cells: int = md
        self.canvas_width: int = cw
        self.canvas_height: int = ch
        self.seed: int = sd

        self.lines: dict[int, str] = {}
        self.variables: dict[str, int | float | str] = {}
        self.arrays: dict[str, tuple[tuple[int, ...], list[int | float | str]]] = {}
        self.for_stack: list[dict[str, Any]] = []
        self.gosub_stack: list[int] = []
        self.data_pool: list[int | float | str] = []
        self.data_ptr: int = 0
        self.input_queue: list[str] = []
        self.output_lines: list[str] = []
        self._cur_line_buf: str = ""
        self._pixels: dict[tuple[int, int], int] = {}
        self._rng: random.Random = random.Random(self.seed)
        self._last_rnd: float = 0.0
        self._steps_used: int = 0

    def new_program(self) -> None:
        self.lines.clear()
        self.clear_state()

    def clear_state(self) -> None:
        self.variables.clear()
        self.arrays.clear()
        self.for_stack.clear()
        self.gosub_stack.clear()
        self.data_pool.clear()
        self.data_ptr = 0
        self.input_queue.clear()
        self.output_lines.clear()
        self._cur_line_buf = ""
        self._pixels.clear()
        self._rng = random.Random(self.seed)
        self._last_rnd = 0.0
        self._steps_used = 0

    def list_program(self) -> list[str]:
        return [f"{ln} {self.lines[ln]}".rstrip() for ln in sorted(self.lines)]

    def load_lines(self, source: str) -> list[str]:
        if not isinstance(source, str):
            raise ValueError("BASIC program source must be a string")
        for raw_line in source.splitlines():
            stripped = raw_line.strip()
            if not stripped:
                continue
            i = 0
            while i < len(stripped) and stripped[i].isdigit():
                i += 1
            if i == 0:
                raise BasicError(f"Missing line number in: {stripped!r}")
            raw_ln = stripped[:i]
            if len(raw_ln) > 4200:
                raise BasicError("Line number too large")
            try:
                ln = int(raw_ln)
            except ValueError as exc:
                raise BasicError("Line number too large") from exc
            if ln < 0:
                raise BasicError(f"Line number must be >= 0, got {ln}")
            rest = stripped[i:].lstrip()
            if not rest:
                self.lines.pop(ln, None)
            else:
                self.lines[ln] = rest
        return self.list_program()

    def execute_command(
        self,
        cmd: str,
        inputs: Sequence[str] | None = None,
        max_steps: int | None = None,
    ) -> dict[str, Any]:
        """Handle REPL commands (LIST, NEW, CLEAR, RUN, line entry, or immediate statement)."""
        if not isinstance(cmd, str):
            raise ValueError("cmd must be a string")
        step_cap = self.max_steps if max_steps is None else _req_int(max_steps, "max_steps")
        if step_cap < 1:
            raise ValueError("max_steps must be >= 1")
        clean = cmd.strip()
        if not clean:
            return self._build_result(ok=True, error=None, error_line=None)
        up = clean.upper()
        if up == "LIST":
            lines = self.list_program()
            return {
                "ok": True,
                "output": "\n".join(lines),
                "output_lines": lines,
                "lines": lines,
                "error": None,
                "error_line": None,
                "variables": dict(self.variables),
                "pixels": self._serialize_pixels(),
                "steps_used": 0,
            }
        if up == "NEW":
            self.new_program()
            return self._build_result(ok=True, error=None, error_line=None)
        if up == "CLEAR":
            self.clear_state()
            return self._build_result(ok=True, error=None, error_line=None)
        if up == "RUN":
            return self.run(program=None, inputs=inputs, max_steps=max_steps)
        if clean[0].isdigit():
            try:
                self.load_lines(clean)
                return self._build_result(ok=True, error=None, error_line=None)
            except BasicError as exc:
                return self._build_result(ok=False, error=str(exc), error_line=exc.line_num)

        # Immediate mode statement(s)
        self.output_lines.clear()
        self._cur_line_buf = ""
        self._steps_used = 0
        if inputs is not None:
            self.input_queue = [str(x) for x in inputs]
        try:
            toks = _tokenize_basic_line(clean, line_num=None)
            stmts = self._split_colon_statements(toks)
            imm_ops: list[tuple[int | None, Any]] = []
            for st in stmts:
                if st:
                    self._compile_stmt_into_ops(st, None, imm_ops)
            if imm_ops:
                self._exec_ops_loop(imm_ops, line_to_pc={}, step_cap=step_cap)
            self._flush_print_buf()
            return self._build_result(ok=True, error=None, error_line=None)
        except BasicError as exc:
            self._flush_print_buf()
            return self._build_result(ok=False, error=str(exc), error_line=exc.line_num)

    # --- Expression Evaluator ---

    def _eval_expr(self, cur: _BTokCursor) -> Any:
        return self._eval_or(cur)

    def _eval_or(self, cur: _BTokCursor) -> Any:
        left = self._eval_and(cur)
        while (t := cur.peek()) is not None and t.kind == "IDENT" and t.value == "OR":
            cur.next()
            right = self._eval_and(cur)
            lf = _to_basic_num(left, cur.line_num, "OR")
            rf = _to_basic_num(right, cur.line_num, "OR")
            left = 1 if (lf != 0.0 or rf != 0.0) else 0
        return left

    def _eval_and(self, cur: _BTokCursor) -> Any:
        left = self._eval_not(cur)
        while (t := cur.peek()) is not None and t.kind == "IDENT" and t.value == "AND":
            cur.next()
            right = self._eval_not(cur)
            lf = _to_basic_num(left, cur.line_num, "AND")
            rf = _to_basic_num(right, cur.line_num, "AND")
            left = 1 if (lf != 0.0 and rf != 0.0) else 0
        return left

    def _eval_not(self, cur: _BTokCursor) -> Any:
        t = cur.peek()
        if t is not None and t.kind == "IDENT" and t.value == "NOT":
            cur.next()
            val = _to_basic_num(self._eval_not(cur), cur.line_num, "NOT")
            return 1 if val == 0.0 else 0
        return self._eval_cmp(cur)

    def _eval_cmp(self, cur: _BTokCursor) -> Any:
        left = self._eval_add(cur)
        while (t := cur.peek()) is not None and t.kind == "OP" and t.value in ("=", "<", ">", "<=", ">=", "<>", "!="):
            cur.next()
            right = self._eval_add(cur)
            op = t.value
            if isinstance(left, str) or isinstance(right, str):
                if not (isinstance(left, str) and isinstance(right, str)):
                    raise BasicError("Type mismatch in comparison", line_num=cur.line_num)
                if op == "=":
                    res = left == right
                elif op in ("<>", "!="):
                    res = left != right
                elif op == "<":
                    res = left < right
                elif op == ">":
                    res = left > right
                elif op == "<=":
                    res = left <= right
                else:
                    res = left >= right
            else:
                lf = _to_basic_num(left, cur.line_num, f"'{op}'")
                rf = _to_basic_num(right, cur.line_num, f"'{op}'")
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
        return left

    def _eval_add(self, cur: _BTokCursor) -> Any:
        left = self._eval_mul(cur)
        while True:
            t = cur.peek()
            if t is not None and t.kind == "OP" and t.value in ("+", "-"):
                cur.next()
                right = self._eval_mul(cur)
                if t.value == "+" and (isinstance(left, str) or isinstance(right, str)):
                    if not (isinstance(left, str) and isinstance(right, str)):
                        raise BasicError("Cannot concatenate string and number with '+'", line_num=cur.line_num)
                    left = left + right
                else:
                    lf = _to_basic_num(left, cur.line_num, f"'{t.value}'")
                    rf = _to_basic_num(right, cur.line_num, f"'{t.value}'")
                    left = _require_finite_basic(
                        lf + rf if t.value == "+" else lf - rf,
                        cur.line_num,
                        f"'{t.value}'",
                    )
            else:
                break
        return left

    def _eval_mul(self, cur: _BTokCursor) -> Any:
        left = self._eval_unary(cur)
        while True:
            t = cur.peek()
            if t is not None and (
                (t.kind == "OP" and t.value in ("*", "/"))
                or (t.kind == "IDENT" and t.value == "MOD")
            ):
                cur.next()
                right = self._eval_unary(cur)
                lf = _to_basic_num(left, cur.line_num, f"'{t.value}'")
                rf = _to_basic_num(right, cur.line_num, f"'{t.value}'")
                if t.value == "*":
                    left = _require_finite_basic(lf * rf, cur.line_num, "'*'")
                elif t.value == "/":
                    if rf == 0.0:
                        raise BasicError("Division by zero", line_num=cur.line_num)
                    left = _require_finite_basic(lf / rf, cur.line_num, "'/'")
                else:
                    if rf == 0.0:
                        raise BasicError("Modulo by zero", line_num=cur.line_num)
                    left = _require_finite_basic(lf % rf, cur.line_num, "MOD")
            else:
                break
        return left

    def _eval_unary(self, cur: _BTokCursor) -> Any:
        t = cur.peek()
        if t is not None and t.kind == "OP" and t.value in ("+", "-"):
            cur.next()
            val = _to_basic_num(self._eval_unary(cur), cur.line_num, f"unary '{t.value}'")
            return _require_finite_basic(-val if t.value == "-" else val, cur.line_num, f"unary '{t.value}'")
        return self._eval_power(cur)

    def _eval_power(self, cur: _BTokCursor) -> Any:
        base = self._eval_primary(cur)
        t = cur.peek()
        if t is not None and t.kind == "OP" and t.value == "^":
            cur.next()
            exp = _to_basic_num(self._eval_unary(cur), cur.line_num, "'^'")
            bf = _to_basic_num(base, cur.line_num, "'^'")
            try:
                res = math.pow(bf, exp)
            except (ValueError, OverflowError) as exc:
                raise BasicError(f"Power domain/overflow error: {exc}", line_num=cur.line_num) from exc
            return _require_finite_basic(res, cur.line_num, "'^'")
        return base

    def _read_call_args(self, cur: _BTokCursor, min_args: int, max_args: int, fn_name: str) -> list[Any]:
        lp = cur.next()
        if lp is None or lp.kind != "LPAREN":
            raise BasicError(f"Expected '(' after {fn_name}", line_num=cur.line_num)
        args: list[Any] = []
        if cur.peek() is not None and cur.peek().kind != "RPAREN":
            while True:
                args.append(self._eval_expr(cur))
                if cur.peek() is not None and cur.peek().kind == "COMMA":
                    cur.next()
                else:
                    break
        rp = cur.next()
        if rp is None or rp.kind != "RPAREN":
            raise BasicError(f"Expected ')' after {fn_name} arguments", line_num=cur.line_num)
        if not (min_args <= len(args) <= max_args):
            raise BasicError(
                f"{fn_name} expects {min_args}..{max_args} argument(s), got {len(args)}",
                line_num=cur.line_num,
            )
        return args

    def _eval_builtin_func(self, fn: str, cur: _BTokCursor) -> Any:
        ln = cur.line_num
        if fn in _BASIC_MATH_FUNCS:
            args = self._read_call_args(cur, 1, 1, fn)
            x = _to_basic_num(args[0], ln, fn)
            if fn == "SIN":
                return _norm_basic_num(math.sin(x))
            if fn == "COS":
                return _norm_basic_num(math.cos(x))
            if fn == "TAN":
                return _require_finite_basic(math.tan(x), ln, "TAN")
            if fn == "ATN":
                return _norm_basic_num(math.atan(x))
            if fn == "ABS":
                return _norm_basic_num(abs(x))
            if fn == "INT":
                return int(math.floor(x))
            if fn == "SQR":
                if x < 0.0:
                    raise BasicError(f"SQR domain error for {x}", line_num=ln)
                return _norm_basic_num(math.sqrt(x))
            if fn == "LOG":
                if x <= 0.0:
                    raise BasicError(f"LOG domain error for {x}", line_num=ln)
                return _norm_basic_num(math.log(x))
            if fn == "EXP":
                try:
                    return _norm_basic_num(math.exp(x))
                except OverflowError as exc:
                    raise BasicError("EXP overflow", line_num=ln) from exc
            if fn == "SGN":
                return 1 if x > 0.0 else (-1 if x < 0.0 else 0)
            if fn == "RND":
                if x < 0.0:
                    ax = abs(x)
                    if ax <= 1e12:
                        seed_val = int(ax * 1000.0) + self.seed
                    else:
                        mant, exp = math.frexp(ax)
                        seed_val = (int(mant * (1 << 53)) ^ exp) + self.seed
                    self._rng = random.Random(seed_val)
                    self._last_rnd = self._rng.random()
                elif x > 0.0:
                    self._last_rnd = self._rng.random()
                return self._last_rnd

        if fn == "LEN":
            args = self._read_call_args(cur, 1, 1, fn)
            if not isinstance(args[0], str):
                raise BasicError("LEN requires a string argument", line_num=ln)
            return len(args[0])
        if fn == "LEFT$":
            args = self._read_call_args(cur, 2, 2, fn)
            if not isinstance(args[0], str):
                raise BasicError("LEFT$ first argument must be a string", line_num=ln)
            cnt = int(_to_basic_num(args[1], ln, "LEFT$"))
            if cnt < 0:
                raise BasicError("LEFT$ length must be >= 0", line_num=ln)
            return args[0][:cnt]
        if fn == "RIGHT$":
            args = self._read_call_args(cur, 2, 2, fn)
            if not isinstance(args[0], str):
                raise BasicError("RIGHT$ first argument must be a string", line_num=ln)
            cnt = int(_to_basic_num(args[1], ln, "RIGHT$"))
            if cnt < 0:
                raise BasicError("RIGHT$ length must be >= 0", line_num=ln)
            return "" if cnt == 0 else args[0][-cnt:]
        if fn == "MID$":
            args = self._read_call_args(cur, 2, 3, fn)
            if not isinstance(args[0], str):
                raise BasicError("MID$ first argument must be a string", line_num=ln)
            start = int(_to_basic_num(args[1], ln, "MID$ start"))
            if start < 1:
                raise BasicError(f"MID$ start index is 1-based (>= 1), got {start}", line_num=ln)
            s = args[0]
            if len(args) == 2:
                return s[start - 1 :]
            length = int(_to_basic_num(args[2], ln, "MID$ length"))
            if length < 0:
                raise BasicError("MID$ length must be >= 0", line_num=ln)
            return s[start - 1 : start - 1 + length]
        if fn == "STR$":
            args = self._read_call_args(cur, 1, 1, fn)
            num = _to_basic_num(args[0], ln, "STR$")
            return _format_basic_num(_norm_basic_num(num))
        if fn == "VAL":
            args = self._read_call_args(cur, 1, 1, fn)
            if not isinstance(args[0], str):
                raise BasicError("VAL requires a string argument", line_num=ln)
            s = args[0].strip()
            if not s:
                return 0
            try:
                v = float(s)
            except ValueError:
                return 0
            if not math.isfinite(v):
                raise BasicError(f"VAL overflow / non-finite value for {s!r}", line_num=ln)
            return _norm_basic_num(v)
        if fn == "CHR$":
            args = self._read_call_args(cur, 1, 1, fn)
            code = int(_to_basic_num(args[0], ln, "CHR$"))
            if not (0 <= code <= 255):
                raise BasicError(f"CHR$ code must be in 0..255, got {code}", line_num=ln)
            return chr(code)
        if fn == "ASC":
            args = self._read_call_args(cur, 1, 1, fn)
            if not isinstance(args[0], str) or len(args[0]) == 0:
                raise BasicError("ASC requires a non-empty string", line_num=ln)
            return ord(args[0][0])

        raise BasicError(f"Unknown function {fn}", line_num=ln)

    def _eval_primary(self, cur: _BTokCursor) -> Any:
        tok = cur.next()
        if tok is None:
            raise BasicError("Unexpected end of expression", line_num=cur.line_num)
        if tok.kind in ("NUMBER", "STRING"):
            return tok.value
        if tok.kind == "LPAREN":
            val = self._eval_expr(cur)
            close = cur.next()
            if close is None or close.kind != "RPAREN":
                raise BasicError("Missing closing ')'", line_num=cur.line_num)
            return val
        if tok.kind == "IDENT":
            name = tok.value
            if name in _BASIC_MATH_FUNCS or name in _BASIC_STR_FUNCS:
                return self._eval_builtin_func(name, cur)
            if cur.peek() is not None and cur.peek().kind == "LPAREN":
                if name not in self.arrays:
                    raise BasicError(f"Undimmed array {name}", line_num=cur.line_num)
                dims, buf = self.arrays[name]
                args = self._read_call_args(cur, len(dims), len(dims), name)
                idx = self._compute_array_offset(name, dims, args, cur.line_num)
                return buf[idx]
            default: Any = "" if name.endswith("$") else 0
            return self.variables.get(name, default)
        raise BasicError(f"Unexpected token {tok.value!r} in expression", line_num=cur.line_num)

    def _compute_array_offset(
        self,
        name: str,
        dims: tuple[int, ...],
        raw_indices: Sequence[Any],
        line_num: int | None,
    ) -> int:
        if len(raw_indices) != len(dims):
            raise BasicError(
                f"Array {name} expects {len(dims)} subscript(s), got {len(raw_indices)}",
                line_num=line_num,
            )
        idxs: list[int] = []
        for pos, val in enumerate(raw_indices):
            iv = int(_to_basic_num(val, line_num, f"{name} index"))
            if iv < 0 or iv > dims[pos]:
                raise BasicError(
                    f"Array {name} subscript {iv} out of bounds 0..{dims[pos]}",
                    line_num=line_num,
                )
            idxs.append(iv)
        if len(dims) == 1:
            return idxs[0]
        return idxs[0] * (dims[1] + 1) + idxs[1]

    def _assign_target(
        self,
        name: str,
        subscripts: Sequence[Any] | None,
        val: Any,
        line_num: int | None,
    ) -> None:
        is_str = name.endswith("$")
        if is_str and not isinstance(val, str):
            raise BasicError(f"Type mismatch assigning number to string {name}", line_num=line_num)
        if not is_str and isinstance(val, str):
            raise BasicError(f"Type mismatch assigning string to numeric {name}", line_num=line_num)
        if subscripts is not None:
            if name not in self.arrays:
                raise BasicError(f"Undimmed array {name}", line_num=line_num)
            dims, buf = self.arrays[name]
            offset = self._compute_array_offset(name, dims, subscripts, line_num)
            buf[offset] = val
        else:
            self.variables[name] = val

    # --- Statement Parsing & Execution ---

    @staticmethod
    def _split_colon_statements(tokens: list[_BTok]) -> list[list[_BTok]]:
        stmts: list[list[_BTok]] = []
        cur: list[_BTok] = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            # An IF statement owns the rest of the physical line (THEN ... ELSE ...)
            if not cur and tok.kind == "IDENT" and tok.value == "IF":
                stmts.append(tokens[i:])
                return stmts
            if tok.kind == "COLON":
                if cur:
                    stmts.append(cur)
                    cur = []
            else:
                cur.append(tok)
            i += 1
        if cur:
            stmts.append(cur)
        return stmts

    def _flush_print_buf(self) -> None:
        if self._cur_line_buf:
            self.output_lines.append(self._cur_line_buf)
            self._cur_line_buf = ""

    def _plot_point(self, x: int, y: int, color: int) -> None:
        if 0 <= x < self.canvas_width and 0 <= y < self.canvas_height:
            self._pixels[(x, y)] = color & 0x0F

    def _draw_bresenham(self, x0: int, y0: int, x1: int, y1: int, color: int) -> None:
        clipped = _clip_segment_2d(
            float(x0),
            float(y0),
            float(x1),
            float(y1),
            0.0,
            0.0,
            float(self.canvas_width - 1),
            float(self.canvas_height - 1),
        )
        if clipped is None:
            return
        cx0 = int(round(clipped[0]))
        cy0 = int(round(clipped[1]))
        cx1 = int(round(clipped[2]))
        cy1 = int(round(clipped[3]))

        dx = abs(cx1 - cx0)
        dy = -abs(cy1 - cy0)
        sx = 1 if cx0 < cx1 else -1
        sy = 1 if cy0 < cy1 else -1
        err = dx + dy
        x, y = cx0, cy0
        while True:
            self._plot_point(x, y, color)
            if x == cx1 and y == cy1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x += sx
            if e2 <= dx:
                err += dx
                y += sy

    def _compile_stmt_into_ops(
        self,
        st_toks: list[_BTok],
        line_num: int | None,
        ops: list[tuple[int | None, Any]],
    ) -> None:
        if not st_toks or (len(st_toks) == 1 and st_toks[0].kind == "REM"):
            return
        if st_toks[0].kind == "IDENT" and st_toks[0].value == "IF":
            self._compile_if_into_ops(st_toks, line_num, ops)
        else:
            ops.append((line_num, st_toks))

    def _compile_branch_into_ops(
        self,
        branch: list[_BTok],
        line_num: int | None,
        ops: list[tuple[int | None, Any]],
    ) -> None:
        if not branch:
            return
        stmts = [
            st
            for st in self._split_colon_statements(branch)
            if st and not (len(st) == 1 and st[0].kind == "REM")
        ]
        if not stmts:
            return
        if len(stmts) == 1 and len(stmts[0]) == 1 and stmts[0][0].kind == "NUMBER":
            ops.append((line_num, [_BTok("IDENT", "GOTO"), stmts[0][0]]))
            return
        for st in stmts:
            self._compile_stmt_into_ops(st, line_num, ops)

    def _compile_if_into_ops(
        self,
        tokens: list[_BTok],
        line_num: int | None,
        ops: list[tuple[int | None, Any]],
    ) -> None:
        # Format: IF <cond> THEN <branch> [ELSE <branch>]
        then_idx = None
        for idx, tok in enumerate(tokens):
            if idx > 0 and tok.kind == "IDENT" and tok.value == "THEN":
                then_idx = idx
                break
        if then_idx is None:
            raise BasicError("IF without THEN", line_num=line_num)

        cond_toks = tokens[1:then_idx]
        if not cond_toks:
            raise BasicError("Missing condition in IF", line_num=line_num)

        rest = tokens[then_idx + 1 :]
        if not rest:
            raise BasicError("Missing clause after THEN", line_num=line_num)

        else_idx = None
        if_depth = 0
        for idx, tok in enumerate(rest):
            if tok.kind == "IDENT":
                if tok.value == "IF":
                    if_depth += 1
                elif tok.value == "ELSE":
                    if if_depth == 0:
                        else_idx = idx
                        break
                    if_depth -= 1

        if else_idx is None:
            then_toks = rest
            else_toks: list[_BTok] = []
        else:
            then_toks = rest[:else_idx]
            else_toks = rest[else_idx + 1 :]
            if not else_toks:
                raise BasicError("Missing clause after ELSE", line_num=line_num)

        jif_idx = len(ops)
        ops.append((line_num, _BJumpIfFalse(cond_toks, -1)))
        self._compile_branch_into_ops(then_toks, line_num, ops)

        if else_toks:
            jmp_idx = len(ops)
            ops.append((line_num, _BJump(-1)))
            else_start = len(ops)
            self._compile_branch_into_ops(else_toks, line_num, ops)
            end_pc = len(ops)
            ops[jif_idx] = (line_num, _BJumpIfFalse(cond_toks, else_start))
            ops[jmp_idx] = (line_num, _BJump(end_pc))
        else:
            end_pc = len(ops)
            ops[jif_idx] = (line_num, _BJumpIfFalse(cond_toks, end_pc))

    def _exec_ops_loop(
        self,
        ops: list[tuple[int | None, Any]],
        line_to_pc: dict[int, int],
        step_cap: int,
    ) -> tuple[str, int, int] | None:
        cur_ops_id = id(ops)
        pc = 0
        while 0 <= pc < len(ops):
            ln, op = ops[pc]
            self._steps_used += 1
            if self._steps_used > step_cap:
                raise BasicError(
                    f"Execution exceeded max_steps ({step_cap})",
                    line_num=ln,
                )
            if isinstance(op, _BJump):
                pc = op.target_pc
                continue
            if isinstance(op, _BJumpIfFalse):
                cond_cur = _BTokCursor(op.cond_toks, ln)
                cond_val = self._eval_expr(cond_cur)
                if not cond_cur.at_end():
                    raise BasicError("Unexpected tokens in IF condition", line_num=ln)
                truth = (
                    cond_val != ""
                    if isinstance(cond_val, str)
                    else _to_basic_num(cond_val, ln) != 0.0
                )
                pc = (pc + 1) if truth else op.target_pc
                continue
            if not op:
                pc += 1
                continue
            jump = self._exec_single_statement(
                op,
                ln,
                ops,
                pc,
                line_to_pc,
            )
            if jump is None:
                pc += 1
                continue
            kind, target_ops_id, target_pc = jump
            if kind == "HALT":
                return jump
            if kind == "ROOT":
                pc = target_pc
                continue
            # kind == "OPS"
            if target_ops_id == cur_ops_id:
                pc = target_pc
                continue
            pc += 1
        return None

    @staticmethod
    def _parse_next_var_names(st_toks: list[_BTok], line_num: int | None) -> list[str]:
        cur = _BTokCursor(st_toks[1:], line_num)
        var_names: list[str] = []
        while not cur.at_end():
            vt = cur.next()
            if vt is None or vt.kind != "IDENT":
                raise BasicError("Expected variable name after NEXT", line_num=line_num)
            var_names.append(vt.value)
            if cur.peek() is not None and cur.peek().kind == "COMMA":
                cur.next()
        return var_names

    def _exec_next_vars(
        self,
        var_names: list[str],
        line_num: int | None,
    ) -> tuple[str, int, int] | None:
        for vname in var_names:
            match_idx = None
            for idx in range(len(self.for_stack) - 1, -1, -1):
                if self.for_stack[idx]["var"] == vname:
                    match_idx = idx
                    break
            if match_idx is None:
                raise BasicError(f"NEXT {vname} without matching FOR", line_num=line_num)
            del self.for_stack[match_idx + 1 :]
            frame = self.for_stack[-1]
            cur_val = _to_basic_num(self.variables.get(vname, 0), line_num, vname) + frame["step"]
            self.variables[vname] = _require_finite_basic(cur_val, line_num, f"NEXT {vname}")
            keep_going = (
                (cur_val <= frame["end"] + 1e-12)
                if frame["step"] >= 0
                else (cur_val >= frame["end"] - 1e-12)
            )
            if keep_going:
                return ("OPS", frame["ops_id"], frame["body_pc"])
            self.for_stack.pop()
        return None

    def _exec_single_statement(
        self,
        tokens: list[_BTok],
        line_num: int | None,
        ops: list[tuple[int | None, Any]],
        op_pc: int,
        line_to_pc: dict[int, int],
    ) -> tuple[str, int, int] | None:
        cur = _BTokCursor(tokens, line_num)
        first = cur.next()
        if first is None or first.kind == "REM":
            return None
        if first.kind != "IDENT":
            raise BasicError(f"Expected statement keyword, got {first.value!r}", line_num=line_num)

        kw = first.value
        if kw in ("END", "STOP"):
            return ("HALT", 0, -1)

        if kw == "DATA":
            return None

        if kw == "PRINT":
            trailing_sep = False
            while not cur.at_end():
                nxt = cur.peek()
                if nxt is not None and nxt.kind in ("COMMA", "SEMI"):
                    cur.next()
                    if nxt.kind == "COMMA":
                        pad = 14 - (len(self._cur_line_buf) % 14)
                        self._cur_line_buf += " " * pad
                    trailing_sep = True
                    continue
                val = self._eval_expr(cur)
                txt = val if isinstance(val, str) else _format_basic_num(val)
                self._cur_line_buf += txt
                trailing_sep = False
            if not trailing_sep:
                self.output_lines.append(self._cur_line_buf)
                self._cur_line_buf = ""
            return None

        if kw == "LET":
            self._exec_assignment(cur, line_num)
            return None

        if kw == "INPUT":
            if cur.peek() is not None and cur.peek().kind == "STRING":
                cur.next()
                sep = cur.peek()
                if sep is not None and sep.kind in ("SEMI", "COMMA"):
                    cur.next()
            while True:
                vt = cur.next()
                if vt is None or vt.kind != "IDENT":
                    raise BasicError("Expected variable name in INPUT", line_num=line_num)
                if not self.input_queue:
                    raise BasicError(f"Out of INPUT data for {vt.value}", line_num=line_num)
                raw_in = self.input_queue.pop(0)
                if vt.value.endswith("$"):
                    self.variables[vt.value] = raw_in
                else:
                    try:
                        num = float(raw_in.strip())
                    except ValueError as exc:
                        raise BasicError(
                            f"Invalid numeric INPUT {raw_in!r} for {vt.value}",
                            line_num=line_num,
                        ) from exc
                    if not math.isfinite(num):
                        raise BasicError("Non-finite INPUT value", line_num=line_num)
                    self.variables[vt.value] = _norm_basic_num(num)
                if cur.peek() is not None and cur.peek().kind == "COMMA":
                    cur.next()
                else:
                    break
            if not cur.at_end():
                raise BasicError("Unexpected trailing tokens in INPUT", line_num=line_num)
            return None

        if kw == "GOTO":
            t = cur.next()
            if t is None or t.kind != "NUMBER":
                raise BasicError("Expected line number after GOTO", line_num=line_num)
            target = int(t.value)
            if target not in line_to_pc:
                raise BasicError(f"Undefined GOTO target line {target}", line_num=line_num)
            return ("ROOT", 0, line_to_pc[target])

        if kw == "GOSUB":
            t = cur.next()
            if t is None or t.kind != "NUMBER":
                raise BasicError("Expected line number after GOSUB", line_num=line_num)
            target = int(t.value)
            if target not in line_to_pc:
                raise BasicError(f"Undefined GOSUB target line {target}", line_num=line_num)
            if len(self.gosub_stack) >= self.max_call_depth:
                raise BasicError("GOSUB stack overflow", line_num=line_num)
            ret_pc = op_pc + 1
            self.gosub_stack.append(ret_pc)
            return ("ROOT", 0, line_to_pc[target])

        if kw == "RETURN":
            if not self.gosub_stack:
                raise BasicError("RETURN without GOSUB", line_num=line_num)
            return ("ROOT", 0, self.gosub_stack.pop())

        if kw == "FOR":
            vt = cur.next()
            if vt is None or vt.kind != "IDENT" or vt.value.endswith("$"):
                raise BasicError("Expected numeric loop variable after FOR", line_num=line_num)
            eq = cur.next()
            if eq is None or eq.kind != "OP" or eq.value != "=":
                raise BasicError("Expected '=' in FOR statement", line_num=line_num)
            start_v = _to_basic_num(self._eval_expr(cur), line_num, "FOR start")
            to_tok = cur.next()
            if to_tok is None or to_tok.kind != "IDENT" or to_tok.value != "TO":
                raise BasicError("Expected TO in FOR statement", line_num=line_num)
            end_v = _to_basic_num(self._eval_expr(cur), line_num, "FOR end")
            step_v = 1.0
            if cur.peek() is not None and cur.peek().kind == "IDENT" and cur.peek().value == "STEP":
                cur.next()
                step_v = _to_basic_num(self._eval_expr(cur), line_num, "FOR STEP")
            if not cur.at_end():
                raise BasicError("Unexpected tokens in FOR statement", line_num=line_num)

            var_name = vt.value
            self.variables[var_name] = _norm_basic_num(start_v)
            # Replace any active FOR loop on the same variable
            self.for_stack = [f for f in self.for_stack if f["var"] != var_name]

            should_skip = (start_v > end_v) if step_v >= 0 else (start_v < end_v)
            if should_skip:
                skipped_vars: list[str] = [var_name]
                scan = op_pc + 1
                while scan < len(ops):
                    scan_ln, scan_op = ops[scan]
                    if isinstance(scan_op, list) and scan_op and scan_op[0].kind == "IDENT":
                        st_toks = scan_op
                        if st_toks[0].value == "FOR":
                            if (
                                len(st_toks) < 2
                                or st_toks[1].kind != "IDENT"
                                or st_toks[1].value.endswith("$")
                            ):
                                raise BasicError(
                                    "Expected numeric loop variable after FOR",
                                    line_num=scan_ln,
                                )
                            skipped_vars.append(st_toks[1].value)
                        elif st_toks[0].value == "NEXT":
                            next_vars = self._parse_next_var_names(st_toks, scan_ln)
                            if not next_vars:
                                skipped_vars.pop()
                                if not skipped_vars:
                                    return ("OPS", id(ops), scan + 1)
                            else:
                                for idx, vname in enumerate(next_vars):
                                    match_idx = None
                                    for s_idx in range(len(skipped_vars) - 1, -1, -1):
                                        if skipped_vars[s_idx] == vname:
                                            match_idx = s_idx
                                            break
                                    if match_idx is not None:
                                        del skipped_vars[match_idx:]
                                        if not skipped_vars:
                                            rem_vars = next_vars[idx + 1 :]
                                            if rem_vars:
                                                jump = self._exec_next_vars(rem_vars, scan_ln)
                                                return jump if jump is not None else ("OPS", id(ops), scan + 1)
                                            return ("OPS", id(ops), scan + 1)
                                    else:
                                        jump = self._exec_next_vars(next_vars[idx:], scan_ln)
                                        return jump if jump is not None else ("OPS", id(ops), scan + 1)
                    scan += 1
                raise BasicError("FOR without matching NEXT", line_num=line_num)

            self.for_stack.append(
                {
                    "var": var_name,
                    "end": end_v,
                    "step": step_v,
                    "body_pc": op_pc + 1,
                    "ops_id": id(ops),
                }
            )
            return None

        if kw == "NEXT":
            var_names = self._parse_next_var_names(tokens, line_num)
            if not var_names:
                if not self.for_stack:
                    raise BasicError("NEXT without FOR", line_num=line_num)
                var_names = [self.for_stack[-1]["var"]]
            return self._exec_next_vars(var_names, line_num)

        if kw == "DIM":
            while True:
                at = cur.next()
                if at is None or at.kind != "IDENT":
                    raise BasicError("Expected array name in DIM", line_num=line_num)
                raw_dims = self._read_call_args(cur, 1, 2, f"DIM {at.value}")
                dims: list[int] = []
                total = 1
                for dv in raw_dims:
                    d = int(_to_basic_num(dv, line_num, f"DIM {at.value}"))
                    if d < 0:
                        raise BasicError(f"DIM size must be >= 0, got {d}", line_num=line_num)
                    dims.append(d)
                    total *= d + 1
                if total > self.max_dim_cells:
                    raise BasicError(
                        f"DIM {at.value} exceeds max_dim_cells ({self.max_dim_cells})",
                        line_num=line_num,
                    )
                fill: Any = "" if at.value.endswith("$") else 0
                self.arrays[at.value] = (tuple(dims), [fill] * total)
                if cur.peek() is not None and cur.peek().kind == "COMMA":
                    cur.next()
                else:
                    break
            return None

        if kw == "READ":
            while True:
                vt = cur.next()
                if vt is None or vt.kind != "IDENT":
                    raise BasicError("Expected variable in READ", line_num=line_num)
                subscripts: list[Any] | None = None
                if cur.peek() is not None and cur.peek().kind == "LPAREN":
                    dims = self.arrays.get(vt.value, ((0,), []))[0]
                    subscripts = self._read_call_args(cur, 1, max(1, len(dims)), vt.value)
                if self.data_ptr >= len(self.data_pool):
                    raise BasicError("Out of DATA", line_num=line_num)
                val = self.data_pool[self.data_ptr]
                self.data_ptr += 1
                self._assign_target(vt.value, subscripts, val, line_num)
                if cur.peek() is not None and cur.peek().kind == "COMMA":
                    cur.next()
                else:
                    break
            return None

        if kw == "RESTORE":
            if cur.at_end():
                self.data_ptr = 0
            else:
                t = cur.next()
                if t is None or t.kind != "NUMBER":
                    raise BasicError("Expected line number after RESTORE", line_num=line_num)
                ln = int(t.value)
                if ln not in line_to_pc:
                    raise BasicError(f"Undefined RESTORE target line {ln}", line_num=line_num)
                self.data_ptr = self._line_data_offsets.get(ln, len(self.data_pool))
            return None

        if kw == "CLS":
            self._pixels.clear()
            return None

        if kw == "PLOT":
            x = int(round(_to_basic_num(self._eval_expr(cur), line_num, "PLOT x")))
            if cur.peek() is None or cur.peek().kind != "COMMA":
                raise BasicError("Expected ',' in PLOT x, y", line_num=line_num)
            cur.next()
            y = int(round(_to_basic_num(self._eval_expr(cur), line_num, "PLOT y")))
            col = 1
            if cur.peek() is not None and cur.peek().kind == "COMMA":
                cur.next()
                col = int(round(_to_basic_num(self._eval_expr(cur), line_num, "PLOT color")))
            self._plot_point(x, y, col)
            return None

        if kw == "LINE":
            x0 = int(round(_to_basic_num(self._eval_expr(cur), line_num, "LINE x1")))
            for lbl in ("y1", "x2", "y2"):
                if cur.peek() is None or cur.peek().kind != "COMMA":
                    raise BasicError(f"Expected ',' before {lbl} in LINE", line_num=line_num)
                cur.next()
                val = int(round(_to_basic_num(self._eval_expr(cur), line_num, f"LINE {lbl}")))
                if lbl == "y1":
                    y0 = val
                elif lbl == "x2":
                    x1 = val
                else:
                    y1 = val
            col = 1
            if cur.peek() is not None and cur.peek().kind == "COMMA":
                cur.next()
                col = int(round(_to_basic_num(self._eval_expr(cur), line_num, "LINE color")))
            self._draw_bresenham(x0, y0, x1, y1, col)
            return None

        # Otherwise treat as implicit assignment: VAR = expr or ARR(i) = expr
        cur.pos = 0
        self._exec_assignment(cur, line_num)
        return None

    def _exec_assignment(self, cur: _BTokCursor, line_num: int | None) -> None:
        vt = cur.next()
        if vt is None or vt.kind != "IDENT":
            raise BasicError("Expected variable name in assignment", line_num=line_num)
        subscripts: list[Any] | None = None
        if cur.peek() is not None and cur.peek().kind == "LPAREN":
            if vt.value not in self.arrays:
                raise BasicError(f"Undimmed array {vt.value}", line_num=line_num)
            dims = self.arrays[vt.value][0]
            subscripts = self._read_call_args(cur, len(dims), len(dims), vt.value)
        eq = cur.next()
        if eq is None or eq.kind != "OP" or eq.value != "=":
            raise BasicError(f"Expected '=' in assignment to {vt.value}", line_num=line_num)
        val = self._eval_expr(cur)
        if not cur.at_end():
            raise BasicError("Unexpected tokens after assignment expression", line_num=line_num)
        self._assign_target(vt.value, subscripts, val, line_num)

    def _collect_data_from_stmt(self, stmt_toks: list[_BTok], line_num: int) -> None:
        cur = _BTokCursor(stmt_toks[1:], line_num)
        while not cur.at_end():
            sign = 1
            t = cur.peek()
            if t is not None and t.kind == "OP" and t.value in ("+", "-"):
                cur.next()
                sign = -1 if t.value == "-" else 1
                nt = cur.next()
                if nt is None or nt.kind != "NUMBER":
                    raise BasicError("Expected number after sign in DATA", line_num=line_num)
                self.data_pool.append(sign * nt.value)
            else:
                nt = cur.next()
                if nt is None:
                    break
                if nt.kind == "NUMBER":
                    self.data_pool.append(nt.value)
                elif nt.kind in ("STRING", "IDENT"):
                    self.data_pool.append(nt.value)
                else:
                    raise BasicError(f"Invalid DATA item {nt.value!r}", line_num=line_num)
            if cur.peek() is not None and cur.peek().kind == "COMMA":
                cur.next()
            elif not cur.at_end():
                raise BasicError("Expected ',' between DATA items", line_num=line_num)

    def run(
        self,
        program: str | None = None,
        inputs: Sequence[str] | None = None,
        max_steps: int | None = None,
    ) -> dict[str, Any]:
        """Load optional program and execute stored BASIC lines deterministically."""
        step_cap = self.max_steps if max_steps is None else _req_int(max_steps, "max_steps")
        if step_cap < 1:
            raise ValueError("max_steps must be >= 1")

        if program is not None:
            self.new_program()
            try:
                self.load_lines(program)
            except BasicError as exc:
                return self._build_result(ok=False, error=str(exc), error_line=exc.line_num)
        else:
            self.clear_state()

        if inputs is not None:
            self.input_queue = [str(x) for x in inputs]

        sorted_lines = sorted(self.lines)
        ops: list[tuple[int | None, Any]] = []
        line_to_pc: dict[int, int] = {}
        self._line_data_offsets: dict[int, int] = {}

        try:
            for ln in sorted_lines:
                toks = _tokenize_basic_line(self.lines[ln], line_num=ln)
                line_to_pc[ln] = len(ops)
                self._line_data_offsets[ln] = len(self.data_pool)
                stmts = self._split_colon_statements(toks)
                if not stmts:
                    ops.append((ln, []))
                else:
                    start_pc = len(ops)
                    for st in stmts:
                        if st and st[0].kind == "IDENT" and st[0].value == "DATA":
                            self._collect_data_from_stmt(st, ln)
                        self._compile_stmt_into_ops(st, ln, ops)
                    if len(ops) == start_pc:
                        ops.append((ln, []))

            self._exec_ops_loop(ops, line_to_pc, step_cap)

            self._flush_print_buf()
            return self._build_result(ok=True, error=None, error_line=None)
        except BasicError as exc:
            self._flush_print_buf()
            return self._build_result(ok=False, error=str(exc), error_line=exc.line_num)

    def _serialize_pixels(self) -> dict[str, Any]:
        pts = [[x, y, c] for (x, y), c in sorted(self._pixels.items())]
        return {
            "width": self.canvas_width,
            "height": self.canvas_height,
            "count": len(pts),
            "points": pts,
        }

    def _build_result(
        self,
        ok: bool,
        error: str | None,
        error_line: int | None,
    ) -> dict[str, Any]:
        return {
            "ok": ok,
            "output": "\n".join(self.output_lines),
            "output_lines": list(self.output_lines),
            "lines": self.list_program(),
            "error": error,
            "error_line": error_line,
            "variables": dict(self.variables),
            "pixels": self._serialize_pixels(),
            "steps_used": self._steps_used,
        }

    def render_vdi(
        self,
        width: int | None = None,
        height: int | None = None,
    ) -> VDIWorkstation:
        w = (self.canvas_width * 2) if width is None else _req_int(width, "width")
        h = (self.canvas_height * 2) if height is None else _req_int(height, "height")
        if w < 16 or h < 16:
            raise ValueError("Render width and height must be >= 16")
        ws = VDIWorkstation(w, h)
        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_bkcolor(0)
        ws.v_clrwk()
        ws.vsf_interior(FIS_SOLID)
        sx = w / float(self.canvas_width)
        sy = h / float(self.canvas_height)
        for (px, py), col in self._pixels.items():
            x1 = max(0, min(w - 1, int(math.floor(px * sx))))
            y1 = max(0, min(h - 1, int(math.floor(py * sy))))
            x2 = max(x1, min(w - 1, int(math.ceil((px + 1) * sx)) - 1))
            y2 = max(y1, min(h - 1, int(math.ceil((py + 1) * sy)) - 1))
            ws.vsf_color(col & 0x0F)
            ws.v_bar(x1, y1, x2, y2)
        return ws

    def to_png_bytes(
        self,
        width: int | None = None,
        height: int | None = None,
    ) -> bytes:
        return self.render_vdi(width=width, height=height).to_png_bytes()


# ======================================================================
# Forth Stack Virtual Machine (Zero eval / exec)
# ======================================================================


_FORTH_BUILTIN_WORDS: tuple[str, ...] = (
    "+", "-", "*", "/", "MOD", "/MOD", "NEGATE", "ABS", "MIN", "MAX",
    "1+", "1-", "2*", "2/",
    "DUP", "DROP", "SWAP", "OVER", "ROT", "-ROT", "2DUP", "2DROP", "DEPTH",
    "=", "<>", "<", ">", "<=", ">=", "0=", "0<", "0>", "AND", "OR", "XOR", "INVERT",
    "IF", "ELSE", "THEN", "DO", "LOOP", "+LOOP", "I", "J", "LEAVE", "UNLOOP",
    "BEGIN", "UNTIL", "WHILE", "REPEAT", "EXIT",
    ":", ";", "VARIABLE", "CONSTANT", "@", "!", "+!",
    ">R", "R>", "R@", ".", ".S", "CR", "SPACE", "EMIT", ".\"", "WORDS",
)


def _tokenize_forth(source: str) -> list[tuple[str, str]]:
    """Tokenize Forth source into (kind, value): ('W', word) or ('STR', literal)."""
    tokens: list[tuple[str, str]] = []
    i = 0
    n = len(source)
    while i < n:
        while i < n and source[i].isspace():
            i += 1
        if i >= n:
            break
        start = i
        while i < n and not source[i].isspace():
            i += 1
        word = source[start:i]
        if word == "\\":
            while i < n and source[i] != "\n":
                i += 1
            continue
        if word == "(":
            depth = 1
            while i < n and depth > 0:
                if source[i] == ")":
                    depth -= 1
                i += 1
            if depth > 0:
                raise ForthError("Unterminated '(' comment")
            continue
        if word == '."':
            if i < n and source[i].isspace():
                i += 1
            s_start = i
            while i < n and source[i] != '"':
                i += 1
            if i >= n:
                raise ForthError('Unterminated ." string literal')
            tokens.append(("STR", source[s_start:i]))
            i += 1
            continue
        tokens.append(("W", word.upper()))
    return tokens


MAX_FORTH_INT_BITS = 14000


class ForthVM:
    """Sandboxed 1970s/1980s Forth virtual machine with colon defs, loops & memory."""

    def __init__(
        self,
        max_steps: int = 10000,
        max_stack_depth: int = 256,
        max_call_depth: int = 256,
    ) -> None:
        ms = _req_int(max_steps, "max_steps")
        msd = _req_int(max_stack_depth, "max_stack_depth")
        mcd = _req_int(max_call_depth, "max_call_depth")
        if ms < 1 or msd < 4 or mcd < 4:
            raise ValueError("Invalid ForthVM bounds")
        self.max_steps: int = ms
        self.max_stack_depth: int = msd
        self.max_call_depth: int = mcd

        self.data_stack: list[int] = []
        self.return_stack: list[int] = []
        self.loop_stack: list[list[int]] = []
        self.user_words: dict[str, list[tuple[Any, ...]]] = {}
        self.variables: dict[str, int] = {}
        self.constants: dict[str, int] = {}
        self.memory: dict[int, int] = {}
        self._next_addr: int = 1000
        self._output_parts: list[str] = []
        self._steps_used: int = 0

    def reset(self) -> None:
        self.data_stack.clear()
        self.return_stack.clear()
        self.loop_stack.clear()
        self.user_words.clear()
        self.variables.clear()
        self.constants.clear()
        self.memory.clear()
        self._next_addr = 1000
        self._output_parts.clear()
        self._steps_used = 0

    @staticmethod
    def _check_int(val: int, word: str = "op") -> int:
        v = int(val)
        if v.bit_length() > MAX_FORTH_INT_BITS:
            raise ForthError(f"Integer overflow (>{MAX_FORTH_INT_BITS} bits) in {word}")
        return v

    def _push(self, val: int) -> None:
        v = self._check_int(val, "stack")
        if len(self.data_stack) >= self.max_stack_depth:
            raise ForthError(f"Data stack overflow (max {self.max_stack_depth})")
        self.data_stack.append(v)

    def _pop(self, word: str = "op") -> int:
        if not self.data_stack:
            raise ForthError(f"Data stack underflow in {word}")
        return self.data_stack.pop()

    def _peek(self, word: str = "op") -> int:
        if not self.data_stack:
            raise ForthError(f"Data stack underflow in {word}")
        return self.data_stack[-1]

    @staticmethod
    def _parse_int_literal(word: str) -> int | None:
        if not word:
            return None
        s = word
        if s[0] in ("+", "-"):
            if len(s) == 1 or not s[1:].isdigit():
                return None
            digits = s[1:]
        elif s.isdigit():
            digits = s
        else:
            return None
        if len(digits) > 4200:
            raise ForthError(f"Integer literal exceeds maximum digit length ({len(digits)} > 4200)")
        try:
            val = int(s)
        except ValueError as exc:
            raise ForthError(f"Invalid integer literal: {exc}") from exc
        if val.bit_length() > MAX_FORTH_INT_BITS:
            raise ForthError(f"Integer literal exceeds {MAX_FORTH_INT_BITS}-bit limit")
        return val

    def _compile_sequence(
        self,
        tokens: list[tuple[str, str]],
        allow_top_decls: bool,
    ) -> list[tuple[Any, ...]]:
        """Compile Forth tokens into bytecode instructions, checking structured control flow."""
        code: list[tuple[Any, ...]] = []
        ctrl_stack: list[tuple[str, Any]] = []
        i = 0
        n = len(tokens)
        while i < n:
            kind, val = tokens[i]
            if kind == "STR":
                code.append(("STR", val))
                i += 1
                continue

            if val == ":":
                if not allow_top_decls:
                    raise ForthError("Nested ':' definition is not allowed")
                if i + 1 >= n or tokens[i + 1][0] != "W":
                    raise ForthError("Expected word name after ':'")
                wname = tokens[i + 1][1]
                j = i + 2
                body_toks: list[tuple[str, str]] = []
                found_semi = False
                while j < n:
                    if tokens[j] == ("W", ";"):
                        found_semi = True
                        break
                    if tokens[j] == ("W", ":"):
                        raise ForthError("Nested ':' inside word definition")
                    body_toks.append(tokens[j])
                    j += 1
                if not found_semi:
                    raise ForthError(f"Unterminated ':' definition for {wname}")
                compiled = self._compile_sequence(body_toks, allow_top_decls=False)
                self.user_words[wname] = compiled
                i = j + 1
                continue

            if val == ";":
                raise ForthError("Unexpected ';' outside colon definition")

            if val == "VARIABLE":
                if not allow_top_decls:
                    raise ForthError("VARIABLE must be declared at top level")
                if i + 1 >= n or tokens[i + 1][0] != "W":
                    raise ForthError("Expected name after VARIABLE")
                vname = tokens[i + 1][1]
                code.append(("DEF_VAR", vname))
                i += 2
                continue

            if val == "CONSTANT":
                if not allow_top_decls:
                    raise ForthError("CONSTANT must be declared at top level")
                if i + 1 >= n or tokens[i + 1][0] != "W":
                    raise ForthError("Expected name after CONSTANT")
                cname = tokens[i + 1][1]
                code.append(("DEF_CONST", cname))
                i += 2
                continue

            if val == "IF":
                idx = len(code)
                code.append(("JZ", -1))
                ctrl_stack.append(("IF", idx))
                i += 1
                continue

            if val == "ELSE":
                if not ctrl_stack or ctrl_stack[-1][0] != "IF":
                    raise ForthError("ELSE without matching IF")
                _, if_idx = ctrl_stack.pop()
                else_jmp_idx = len(code)
                code.append(("JMP", -1))
                code[if_idx] = ("JZ", len(code))
                ctrl_stack.append(("ELSE", else_jmp_idx))
                i += 1
                continue

            if val == "THEN":
                if not ctrl_stack or ctrl_stack[-1][0] not in ("IF", "ELSE"):
                    raise ForthError("THEN without matching IF/ELSE")
                tag, patch_idx = ctrl_stack.pop()
                op_name = "JZ" if tag == "IF" else "JMP"
                code[patch_idx] = (op_name, len(code))
                i += 1
                continue

            if val == "DO":
                do_idx = len(code)
                code.append(("DO",))
                ctrl_stack.append(("DO", [do_idx, []]))
                i += 1
                continue

            if val == "LEAVE":
                found_do = None
                for entry in reversed(ctrl_stack):
                    if entry[0] == "DO":
                        found_do = entry[1]
                        break
                if found_do is None:
                    raise ForthError("LEAVE outside DO..LOOP")
                leave_idx = len(code)
                code.append(("LEAVE", -1))
                found_do[1].append(leave_idx)
                i += 1
                continue

            if val in ("LOOP", "+LOOP"):
                if not ctrl_stack or ctrl_stack[-1][0] != "DO":
                    raise ForthError(f"{val} without matching DO")
                _, (do_idx, leave_indices) = ctrl_stack.pop()
                op = "LOOP" if val == "LOOP" else "PLOOP"
                code.append((op, do_idx + 1))
                after_ip = len(code)
                for l_idx in leave_indices:
                    code[l_idx] = ("LEAVE", after_ip)
                i += 1
                continue

            if val == "BEGIN":
                ctrl_stack.append(("BEGIN", len(code)))
                i += 1
                continue

            if val == "UNTIL":
                if not ctrl_stack or ctrl_stack[-1][0] != "BEGIN":
                    raise ForthError("UNTIL without matching BEGIN")
                _, begin_ip = ctrl_stack.pop()
                code.append(("JZ", begin_ip))
                i += 1
                continue

            if val == "WHILE":
                if not ctrl_stack or ctrl_stack[-1][0] != "BEGIN":
                    raise ForthError("WHILE without matching BEGIN")
                _, begin_ip = ctrl_stack.pop()
                while_idx = len(code)
                code.append(("JZ", -1))
                ctrl_stack.append(("WHILE", (begin_ip, while_idx)))
                i += 1
                continue

            if val == "REPEAT":
                if not ctrl_stack or ctrl_stack[-1][0] != "WHILE":
                    raise ForthError("REPEAT without matching BEGIN..WHILE")
                _, (begin_ip, while_idx) = ctrl_stack.pop()
                code.append(("JMP", begin_ip))
                code[while_idx] = ("JZ", len(code))
                i += 1
                continue

            if val == "EXIT":
                code.append(("EXIT",))
                i += 1
                continue

            lit = self._parse_int_literal(val)
            if lit is not None:
                code.append(("LIT", lit))
            else:
                code.append(("WORD", val))
            i += 1

        if ctrl_stack:
            unclosed = ctrl_stack[-1][0]
            raise ForthError(f"Unclosed control structure: {unclosed}")
        return code

    def _exec_code(
        self,
        code: list[tuple[Any, ...]],
        step_cap: int,
        call_depth: int = 0,
    ) -> None:
        if call_depth > self.max_call_depth:
            raise ForthError(f"Call stack depth exceeded {self.max_call_depth}")

        loop_base = len(self.loop_stack)
        return_base = len(self.return_stack)
        ip = 0
        n = len(code)
        try:
            while ip < n:
                self._steps_used += 1
                if self._steps_used > step_cap:
                    raise ForthError(f"Execution exceeded max_steps ({step_cap})")
                ins = code[ip]
                op = ins[0]

                if op == "LIT":
                    self._push(ins[1])
                    ip += 1
                elif op == "STR":
                    self._output_parts.append(ins[1])
                    ip += 1
                elif op == "JMP":
                    ip = ins[1]
                elif op == "JZ":
                    flag = self._pop("IF/UNTIL/WHILE")
                    ip = ins[1] if flag == 0 else (ip + 1)
                elif op == "EXIT":
                    del self.loop_stack[loop_base:]
                    del self.return_stack[return_base:]
                    return
                elif op == "DO":
                    start = self._pop("DO start")
                    limit = self._pop("DO limit")
                    self.loop_stack.append([limit, start])
                    ip += 1
                elif op == "LEAVE":
                    if not self.loop_stack:
                        raise ForthError("Loop stack underflow in LEAVE")
                    self.loop_stack.pop()
                    ip = ins[1]
                elif op in ("LOOP", "PLOOP"):
                    if not self.loop_stack:
                        raise ForthError(f"Loop stack underflow in {op}")
                    inc = 1 if op == "LOOP" else self._pop("+LOOP")
                    frame = self.loop_stack[-1]
                    prev = frame[1]
                    nxt = self._check_int(prev + inc, op)
                    frame[1] = nxt
                    limit = frame[0]
                    if inc >= 0:
                        crossed = prev < limit <= nxt
                    else:
                        crossed = nxt < limit <= prev
                    if crossed or (inc > 0 and nxt >= limit and prev >= limit) or (inc < 0 and nxt <= limit and prev <= limit):
                        self.loop_stack.pop()
                        ip += 1
                    else:
                        ip = ins[1]
                elif op == "DEF_VAR":
                    vname = ins[1]
                    if vname not in self.variables:
                        addr = self._next_addr
                        self._next_addr += 1
                        self.variables[vname] = addr
                        self.memory[addr] = 0
                    ip += 1
                elif op == "DEF_CONST":
                    cname = ins[1]
                    val = self._pop("CONSTANT")
                    self.constants[cname] = val
                    ip += 1
                elif op == "WORD":
                    self._exec_word(ins[1], step_cap, call_depth)
                    ip += 1
                else:
                    raise ForthError(f"Unknown VM instruction {op!r}")
        finally:
            del self.loop_stack[loop_base:]
            del self.return_stack[return_base:]

    def _exec_word(self, word: str, step_cap: int, call_depth: int) -> None:
        if word in self.user_words:
            self._exec_code(self.user_words[word], step_cap, call_depth + 1)
            return
        if word in self.variables:
            self._push(self.variables[word])
            return
        if word in self.constants:
            self._push(self.constants[word])
            return

        if word == "+":
            b = self._pop("+")
            a = self._pop("+")
            self._push(a + b)
        elif word == "-":
            b = self._pop("-")
            a = self._pop("-")
            self._push(a - b)
        elif word == "*":
            b = self._pop("*")
            a = self._pop("*")
            self._push(a * b)
        elif word == "/":
            b = self._pop("/")
            a = self._pop("/")
            if b == 0:
                raise ForthError("Division by zero")
            q = -(abs(a) // abs(b)) if (a < 0) ^ (b < 0) else (abs(a) // abs(b))
            self._push(q)
        elif word == "MOD":
            b = self._pop("MOD")
            a = self._pop("MOD")
            if b == 0:
                raise ForthError("Division by zero in MOD")
            q = -(abs(a) // abs(b)) if (a < 0) ^ (b < 0) else (abs(a) // abs(b))
            self._push(a - q * b)
        elif word == "/MOD":
            b = self._pop("/MOD")
            a = self._pop("/MOD")
            if b == 0:
                raise ForthError("Division by zero in /MOD")
            q = -(abs(a) // abs(b)) if (a < 0) ^ (b < 0) else (abs(a) // abs(b))
            self._push(a - q * b)
            self._push(q)
        elif word == "NEGATE":
            self._push(-self._pop("NEGATE"))
        elif word == "ABS":
            self._push(abs(self._pop("ABS")))
        elif word == "MIN":
            b = self._pop("MIN")
            a = self._pop("MIN")
            self._push(a if a < b else b)
        elif word == "MAX":
            b = self._pop("MAX")
            a = self._pop("MAX")
            self._push(a if a > b else b)
        elif word == "1+":
            self._push(self._pop("1+") + 1)
        elif word == "1-":
            self._push(self._pop("1-") - 1)
        elif word == "2*":
            self._push(self._pop("2*") * 2)
        elif word == "2/":
            self._push(self._pop("2/") // 2)
        elif word == "DUP":
            self._push(self._peek("DUP"))
        elif word == "DROP":
            self._pop("DROP")
        elif word == "SWAP":
            b = self._pop("SWAP")
            a = self._pop("SWAP")
            self._push(b)
            self._push(a)
        elif word == "OVER":
            if len(self.data_stack) < 2:
                raise ForthError("Data stack underflow in OVER")
            self._push(self.data_stack[-2])
        elif word == "ROT":
            if len(self.data_stack) < 3:
                raise ForthError("Data stack underflow in ROT")
            c = self._pop("ROT")
            b = self._pop("ROT")
            a = self._pop("ROT")
            self._push(b)
            self._push(c)
            self._push(a)
        elif word == "-ROT":
            if len(self.data_stack) < 3:
                raise ForthError("Data stack underflow in -ROT")
            c = self._pop("-ROT")
            b = self._pop("-ROT")
            a = self._pop("-ROT")
            self._push(c)
            self._push(a)
            self._push(b)
        elif word == "2DUP":
            if len(self.data_stack) < 2:
                raise ForthError("Data stack underflow in 2DUP")
            a, b = self.data_stack[-2], self.data_stack[-1]
            self._push(a)
            self._push(b)
        elif word == "2DROP":
            self._pop("2DROP")
            self._pop("2DROP")
        elif word == "DEPTH":
            self._push(len(self.data_stack))
        elif word in ("=", "<>", "<", ">", "<=", ">="):
            b = self._pop(word)
            a = self._pop(word)
            if word == "=":
                cond = a == b
            elif word == "<>":
                cond = a != b
            elif word == "<":
                cond = a < b
            elif word == ">":
                cond = a > b
            elif word == "<=":
                cond = a <= b
            else:
                cond = a >= b
            self._push(-1 if cond else 0)
        elif word == "0=":
            self._push(-1 if self._pop("0=") == 0 else 0)
        elif word == "0<":
            self._push(-1 if self._pop("0<") < 0 else 0)
        elif word == "0>":
            self._push(-1 if self._pop("0>") > 0 else 0)
        elif word == "AND":
            b = self._pop("AND")
            a = self._pop("AND")
            self._push(a & b)
        elif word == "OR":
            b = self._pop("OR")
            a = self._pop("OR")
            self._push(a | b)
        elif word == "XOR":
            b = self._pop("XOR")
            a = self._pop("XOR")
            self._push(a ^ b)
        elif word == "INVERT":
            self._push(~self._pop("INVERT"))
        elif word == ">R":
            if len(self.return_stack) >= self.max_stack_depth:
                raise ForthError(f"Return stack overflow (max {self.max_stack_depth})")
            self.return_stack.append(self._pop(">R"))
        elif word == "R>":
            if not self.return_stack:
                raise ForthError("Return stack underflow in R>")
            self._push(self.return_stack.pop())
        elif word == "R@":
            if not self.return_stack:
                raise ForthError("Return stack underflow in R@")
            self._push(self.return_stack[-1])
        elif word == "I":
            if not self.loop_stack:
                raise ForthError("I used outside DO..LOOP")
            self._push(self.loop_stack[-1][1])
        elif word == "J":
            if len(self.loop_stack) < 2:
                raise ForthError("J requires nested DO..LOOP")
            self._push(self.loop_stack[-2][1])
        elif word == "UNLOOP":
            if not self.loop_stack:
                raise ForthError("Loop stack underflow in UNLOOP")
            self.loop_stack.pop()
        elif word == "@":
            addr = self._pop("@")
            if addr not in self.memory:
                raise ForthError(f"Invalid memory address {addr} in '@'")
            self._push(self.memory[addr])
        elif word == "!":
            addr = self._pop("!")
            val = self._pop("!")
            if addr not in self.memory:
                raise ForthError(f"Invalid memory address {addr} in '!'")
            self.memory[addr] = val
        elif word == "+!":
            addr = self._pop("+!")
            delta = self._pop("+!")
            if addr not in self.memory:
                raise ForthError(f"Invalid memory address {addr} in '+!'")
            self.memory[addr] = self._check_int(self.memory[addr] + delta, "+!")
        elif word == ".":
            self._output_parts.append(f"{self._pop('.')} ")
        elif word == ".S":
            items = " ".join(str(x) for x in self.data_stack)
            self._output_parts.append(f"<{len(self.data_stack)}> {items} " if items else "<0> ")
        elif word == "CR":
            self._output_parts.append("\n")
        elif word == "SPACE":
            self._output_parts.append(" ")
        elif word == "EMIT":
            code = self._pop("EMIT")
            self._output_parts.append(chr(code & 0xFF))
        elif word == "WORDS":
            all_words = sorted(
                set(_FORTH_BUILTIN_WORDS)
                | set(self.user_words)
                | set(self.variables)
                | set(self.constants)
            )
            self._output_parts.append(" ".join(all_words) + " ")
        else:
            raise ForthError(f"Undefined Forth word: {word}")

    def list_dictionary(self) -> list[str]:
        return sorted(
            set(self.user_words) | set(self.variables) | set(self.constants)
        )

    def eval(
        self,
        source: str,
        max_steps: int | None = None,
    ) -> dict[str, Any]:
        """Compile and run Forth source code; returns JSON-safe stack, output, and dictionary."""
        if not isinstance(source, str):
            raise ValueError("Forth source must be a string")
        step_cap = self.max_steps if max_steps is None else _req_int(max_steps, "max_steps")
        if step_cap < 1:
            raise ValueError("max_steps must be >= 1")

        self._output_parts.clear()
        self._steps_used = 0
        self.loop_stack.clear()
        self.return_stack.clear()
        ok = True
        err: str | None = None
        try:
            tokens = _tokenize_forth(source)
            code = self._compile_sequence(tokens, allow_top_decls=True)
            self._exec_code(code, step_cap=step_cap, call_depth=0)
        except ForthError as exc:
            ok = False
            err = str(exc)
            self.loop_stack.clear()
            self.return_stack.clear()

        return {
            "ok": ok,
            "output": "".join(self._output_parts),
            "stack": list(self.data_stack),
            "dictionary": self.list_dictionary(),
            "error": err,
            "steps_used": self._steps_used,
        }
