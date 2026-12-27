"""Clean-room Digital Research CB-80 / CBASIC Compiler, Multi-User File Engine & VM.

Pure Python 3.14 stdlib implementation (zero eval/exec) faithful to Digital Research's
CB-80 Language Reference Manual (Mar 1982), CBASIC Compiler Reference Manual (Dec 1982),
CB86 Programmer's Guide (May 1983), and CBASIC Compiler Graphics Guide (May 1983):
  - Preprocessor: %INCLUDE (depth <= 6), %LIST/%NOLIST/%EJECT/%PAGE/%CHAIN, backslash
    line continuations, decimal-point identifiers (up to 50 chars), [B,I,N,S,T,U] toggles.
  - Data types: exact 14-digit packed BCD CB80Real, 16-bit signed CB80Int, 2-byte
    bit-15 owned/borrowed CB80StringDesc, multidimensional arrays (up to 15 dims).
  - Control & Scope: optional alphanumeric/numeric labels, single- & multi-line
    DEF FN ... FEND (lexical local scope), PUBLIC/EXTERNAL, IF..THEN..ELSE,
    FOR..TO..STEP..NEXT (depth <= 13), WHILE..WEND (depth <= 39), GOTO, GOSUB/RETURN,
    ON..GOTO/GOSUB, DATA/READ/RESTORE, ON ERROR/ERR/ERRL, PRINT USING.
  - Multi-user I/O: sandboxed virtual drives (A:..P:), up to 20 channels, OPEN/CREATE
    LOCKED/UNLOCKED/READONLY, RECL, BUFF (1..128), LOCK #, UNLOCK #, IF END #,
    READ #, PRINT #, DELETE, RENAME, SIZE bridged to core.dri_os.AccessManagerISAM.
  - Overlays: COMMON / CHAIN supporting both CB-80 (root-preserving) and CB-86
    (root-reentry resets COMMON) overlay semantics.
  - GSX Graphics: all 24 Graphics Guide constructs bridged into CB80GSXEngine -> VDI.

Constitutional Invariants:
  advisory_only=True, clinical_action_authorized=False, cure_claim=False,
  wet_lab_validation_required=True, sentience_claimed=False,
  zoe_clone_claimed=False, l5_agi_qualified=False.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import math
import random
import re
from typing import Any, Mapping, Sequence

from zoe_frontier_os.core.dri_os import AccessManagerISAM, LockConflictError
from zoe_frontier_os.studio.cb80_bcd import (
    CB80DynamicHeap,
    CB80Error,
    CB80Int,
    CB80Real,
    CB80StringDesc,
)
from zoe_frontier_os.studio.cb80_gsx import (
    CB80GSXEngine,
    GSX_GRAPHCOM_CONSTANTS,
    GSXInputEvent,
)

CB80_MAX_INCLUDE_DEPTH = 6
CB80_MAX_FOR_DEPTH = 13
CB80_MAX_WHILE_DEPTH = 39
CB80_MAX_OPEN_FILES = 20
CB80_MAX_FORMAL_PARAMS = 15
CB80_MAX_ARRAY_DIMS = 15
CB80_DEFAULT_MAX_STEPS = 250_000

CB80_RESERVED_WORDS: frozenset[str] = frozenset(
    {
        "ABS", "AND", "AS", "ASC", "ATN", "ATTACHP", "BUFF", "CALL", "CHAIN", "CHR$",
        "CLOSE", "COMMAND$", "COMMON", "CONCHAR%", "CONSOLE", "CONSTAT%", "COS", "CREATE",
        "DATA", "DEF", "DELETE", "DETACH", "DIM", "ELSE", "END", "ERR", "ERRL", "ERROR",
        "EQ", "EXP", "EXTERNAL", "FEND", "FLOAT", "FOR", "FRE", "GE", "GET", "GO", "GOSUB",
        "GOTO", "GT", "IF", "INITIALIZE", "INKEY", "INP", "INPUT", "INT", "INT%", "INTEGER",
        "LE", "LEFT$", "LEN", "LET", "LINE", "LOCK", "LOCKED", "LOG", "LPRINTER", "LT",
        "MATCH", "MFRE", "MID$", "MOD", "NE", "NEXT", "NOT", "ON", "OPEN", "OR", "OUT",
        "PEEK", "POKE", "POS", "PRINT", "PUBLIC", "PUT", "RANDOMIZE", "READ", "READONLY",
        "REAL", "RECL", "RECS", "REM", "REMARK", "RENAME", "RESTORE", "RETURN", "RIGHT$",
        "RND", "SADD", "SGN", "SIN", "SIZE", "SQR", "STEP", "STOP", "STR$", "STRING", "SUB",
        "TAB", "TAN", "THEN", "TO", "UCASE$", "UNLOCK", "UNLOCKED", "USING", "VAL", "VARPTR",
        "WEND", "WHILE", "WIDTH", "XOR",
        # GSX graphics keywords
        "GRAPHIC", "SET", "ASK", "MAT", "PLOT", "FILL", "MARKER", "CLEAR", "CLIP", "BEAM",
        "POSITION", "WINDOW", "VIEWPORT", "BOUNDS", "DEVICE", "COLOR", "COUNT", "STYLE",
        "CHARACTER", "HEIGHT", "TYPE", "TEXT", "ANGLE", "JUSTIFY", "OFF",
    }
)

CB80_SAMPLES: dict[str, dict[str, str]] = {
    "bcd_ledger": {
        "title": "14-Digit Exact BCD Commercial Ledger (PRINT USING)",
        "code": (
            "REM Digital Research CB-80 14-Digit Packed BCD Ledger\n"
            "REAL SUBTOTAL, TAX.RATE, TAX, TOTAL\n"
            "INTEGER ITEM%\n"
            "SUBTOTAL = 0\n"
            "TAX.RATE = 0.0825\n"
            "FOR ITEM% = 1 TO 3\n"
            "  READ PRICE\n"
            "  SUBTOTAL = SUBTOTAL + PRICE\n"
            "NEXT ITEM%\n"
            "TAX = SUBTOTAL * TAX.RATE\n"
            "TOTAL = SUBTOTAL + TAX\n"
            'PRINT "CB-80 EXACT BCD LEDGER"\n'
            'PRINT USING "SUBTOTAL: $###,###.##"; SUBTOTAL\n'
            'PRINT USING "TAX 8.25%: $##,###.##"; TAX\n'
            'PRINT USING "TOTAL DUE: $##,###.##"; TOTAL\n'
            "IF (0.1 + 0.2) EQ 0.3 THEN PRINT \"BCD EXACTNESS: 0.1 + 0.2 == 0.3 OK\"\n"
            "DATA 0.10, 0.20, 1249.70\n"
            "END\n"
        ),
    },
    "multi_user_lock": {
        "title": "MP/M-80 Multi-User Record Locking & IF END #",
        "code": (
            "REM Multi-user OPEN UNLOCKED, LOCK/UNLOCK & IF END #\n"
            "INTEGER REC%, ERR.SEEN%\n"
            "STRING ACCT$, BAL$\n"
            'CREATE "A:LEDGER.DAT" RECL 64 AS 1 BUFF 4 UNLOCKED\n'
            'PRINT #1, 1; "ACCT-1001", "2500.50"\n'
            'PRINT #1, 2; "ACCT-1002", "9100.75"\n'
            "CLOSE 1\n"
            'OPEN "A:LEDGER.DAT" RECL 64 AS 1 BUFF 4 UNLOCKED\n'
            "LOCK #1, 1\n"
            "READ #1, 1; ACCT$, BAL$\n"
            'PRINT "LOCKED READ REC 1: "; ACCT$; " -> $"; BAL$\n'
            "UNLOCK #1, 1\n"
            "IF END #1 THEN EOF.DONE\n"
            "READ #1, 2; ACCT$, BAL$\n"
            'PRINT "READ REC 2: "; ACCT$; " -> $"; BAL$\n'
            "READ #1, 3; ACCT$, BAL$\n"
            "EOF.DONE:\n"
            'PRINT "EOF HANDLED CLEANLY VIA IF END #1"\n'
            "CLOSE 1\n"
            "END\n"
        ),
    },
    "overlay_chain": {
        "title": "COMMON / CHAIN Multi-Line DEF FN & Overlay Transfer",
        "code": (
            "REM CB-80 Multi-Line User-Defined Function + COMMON State\n"
            "COMMON ACCOUNT.ID$, BALANCE\n"
            "DEF FN.INTEREST(PRINCIPAL, RATE, YEARS)\n"
            "  REAL ACC\n"
            "  INTEGER K%\n"
            "  ACC = PRINCIPAL\n"
            "  FOR K% = 1 TO YEARS\n"
            "    ACC = ACC + (ACC * RATE)\n"
            "  NEXT K%\n"
            "  FN.INTEREST = ACC\n"
            "  RETURN\n"
            "FEND\n"
            'ACCOUNT.ID$ = "DRI-1982"\n'
            "BALANCE = FN.INTEREST(1000, 0.05, 3)\n"
            'PRINT "ROOT ACCOUNT: "; ACCOUNT.ID$\n'
            'PRINT USING "COMPOUNDED (3Y @ 5%): $#,###.##"; BALANCE\n'
            "END\n"
        ),
    },
    "demograf_gsx": {
        "title": "GSX Device-Independent Graphics (DEMOGRAF-Class Demo)",
        "code": (
            "%INCLUDE GRAPHCOM.BAS\n"
            "REM CBASIC Compiler Graphics Guide (May 1983) GSX-to-VDI Demo\n"
            "DIM PX(5), PY(5), FX(4), FY(4), MX(5), MY(5)\n"
            "INTEGER K%, CCNT%, SCNT%\n"
            "GRAPHIC OPEN 1\n"
            "CLEAR\n"
            "SET BOUNDS 0.02, 0.98, 0.02, 0.98\n"
            "SET VIEWPORT 0.06, 0.94, 0.08, 0.90\n"
            "SET WINDOW -10, 10, -10, 10\n"
            "SET CLIP ON\n"
            "ASK COLOR COUNT CCNT%\n"
            "ASK STYLE COUNT SCNT%\n"
            "REM Draw coordinate axes in GEM Light Gray\n"
            "SET COLOR 8\n"
            "SET LINE STYLE 3\n"
            "SET BEAM OFF\n"
            "SET POSITION -10, 0\n"
            "SET BEAM ON\n"
            "PLOT 10, 0\n"
            "SET BEAM OFF\n"
            "SET POSITION 0, -10\n"
            "SET BEAM ON\n"
            "PLOT 0, 10\n"
            "REM Filled polygon via MAT FILL\n"
            "FX(1) = -7 : FY(1) = -6\n"
            "FX(2) = -2 : FY(2) = -6\n"
            "FX(3) = -2 : FY(3) = -1\n"
            "FX(4) = -7 : FY(4) = -1\n"
            "SET COLOR 4\n"
            "MAT FILL FX, FY, 4\n"
            "REM Polyline wave via MAT PLOT\n"
            "PX(1) = -8 : PY(1) = 2\n"
            "PX(2) = -4 : PY(2) = 7\n"
            "PX(3) = 0  : PY(3) = 1\n"
            "PX(4) = 4  : PY(4) = 8\n"
            "PX(5) = 8  : PY(5) = 3\n"
            "SET COLOR 7\n"
            "SET LINE STYLE 1\n"
            "MAT PLOT PX, PY, 5\n"
            "REM Data markers via MAT MARKER\n"
            "FOR K% = 1 TO 5\n"
            "  MX(K%) = PX(K%)\n"
            "  MY(K%) = PY(K%)\n"
            "NEXT K%\n"
            "SET COLOR 6\n"
            "SET MARKER TYPE 6\n"
            "SET MARKER HEIGHT 0.04\n"
            "MAT MARKER MX, MY, 5\n"
            "REM Title text via GRAPHIC PRINT\n"
            "SET COLOR 1\n"
            "SET CHARACTER HEIGHT 0.04\n"
            "SET JUSTIFY 1, 0\n"
            "SET TEXT ANGLE 0\n"
            "SET BEAM OFF\n"
            "SET POSITION 0, 8.8\n"
            'GRAPHIC PRINT "CB-80 GSX -> GEM VDI (1983)"\n'
            'PRINT "GSX RENDER COMPLETE: COLORS="; CCNT%; " STYLES="; SCNT%\n'
            "GRAPHIC CLOSE\n"
            "END\n"
        ),
    },
    "kvm_8086_bcd_probe": {
        "title": "CB-86 8086 Integer + BCD Core-0 KVM Silicon Probe",
        "code": (
            "REM Minimal CB-86 probe compiled to 8086 real-mode KVM boot stub\n"
            "INTEGER I%, SUM%\n"
            "REAL RATE\n"
            "SUM% = 0\n"
            "FOR I% = 1 TO 10\n"
            "  SUM% = SUM% + I%\n"
            "NEXT I%\n"
            "RATE = 12.345\n"
            'PRINT "CB86 SUM 1..10 ="; SUM%\n'
            'PRINT "CB86 BCD RATE ="; RATE\n'
            "END\n"
        ),
    },
}


# ---------------------------------------------------------------------------
# Token & Statement Structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Tok:
    kind: str  # IDENT, NUMBER, STRING, OP, LPAREN, RPAREN, COMMA, SEMI, COLON, HASH, DIRECTIVE
    value: Any
    raw: str = ""


@dataclass(frozen=True)
class LogicalLine:
    phys_line: int
    label: str | None
    stmt_tokens: list[Tok]
    source_text: str


@dataclass(frozen=True)
class UserFuncDef:
    name: str
    return_type: str  # REAL | INTEGER | STRING
    params: tuple[str, ...]
    single_line_expr: list[Tok] | None
    body_start: int | None
    body_end: int | None
    is_public: bool = False


@dataclass
class CB80Module:
    name: str
    source: str
    logical_lines: list[LogicalLine]
    labels: dict[str, int]
    declarations: dict[str, str]
    common_vars: list[str]
    public_funcs: list[str]
    external_funcs: list[str]
    user_funcs: dict[str, UserFuncDef]
    data_pool: list[Any]
    toggles: set[str]
    uses_gsx: bool
    includes: list[str]
    source_sha384: str

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "logical_lines": len(self.logical_lines),
            "labels": sorted(self.labels.keys()),
            "declarations": dict(sorted(self.declarations.items())),
            "common_vars": list(self.common_vars),
            "public_funcs": list(self.public_funcs),
            "external_funcs": list(self.external_funcs),
            "user_funcs": sorted(self.user_funcs.keys()),
            "data_items": len(self.data_pool),
            "toggles": sorted(self.toggles),
            "uses_gsx": self.uses_gsx,
            "includes": list(self.includes),
            "source_sha384": self.source_sha384,
        }


# ---------------------------------------------------------------------------
# Lexer & Preprocessor
# ---------------------------------------------------------------------------


def _var_default_type(ident: str) -> str:
    if ident.endswith("$"):
        return "STRING"
    if ident.endswith("%"):
        return "INTEGER"
    return "REAL"


def _tokenize_cb80(text: str, line_num: int | None = None) -> list[Tok]:
    tokens: list[Tok] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r":
            i += 1
            continue
        if ch == '"':
            j = i + 1
            buf: list[str] = []
            while j < n:
                if text[j] == '"':
                    if j + 1 < n and text[j + 1] == '"':
                        buf.append('"')
                        j += 2
                        continue
                    break
                buf.append(text[j])
                j += 1
            if j >= n or text[j] != '"':
                raise CB80Error("IF", "Unterminated string constant", line_num)
            tokens.append(Tok("STRING", "".join(buf), text[i : j + 1]))
            i = j + 1
            continue
        # Hex/binary literals: 0FFH or 0101B handled in number scan
        if ch.isdigit() or (ch == "." and i + 1 < n and text[i + 1].isdigit()):
            j = i
            while j < n and (text[j].isalnum() or text[j] == "."):
                if text[j] in "Ee" and j + 1 < n and text[j + 1] in "+-":
                    j += 2
                    continue
                j += 1
            raw = text[i:j]
            up = raw.upper()
            if up.endswith("H") and all(c in "0123456789ABCDEF" for c in up[:-1]):
                tokens.append(Tok("NUMBER", int(up[:-1], 16), raw))
            elif up.endswith("B") and all(c in "01" for c in up[:-1]):
                tokens.append(Tok("NUMBER", int(up[:-1], 2), raw))
            elif "." in raw or "E" in up:
                tokens.append(Tok("NUMBER", CB80Real(raw), raw))
            else:
                iv = int(raw)
                if -32768 <= iv <= 32767:
                    tokens.append(Tok("NUMBER", iv, raw))
                else:
                    tokens.append(Tok("NUMBER", CB80Real(raw), raw))
            i = j
            continue
        if ch.isalpha() or ch in "?%":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] == "."):
                j += 1
            if j < n and text[j] in "$%":
                j += 1
            ident = text[i:j].upper()
            if ident in ("REM", "REMARK"):
                break
            if ident.startswith("%"):
                tokens.append(Tok("DIRECTIVE", ident, text[i:j]))
            else:
                tokens.append(Tok("IDENT", ident, text[i:j]))
            i = j
            continue
        two = text[i : i + 2]
        if two in ("<>", "<=", ">=", "><"):
            op = "<>" if two == "><" else two
            tokens.append(Tok("OP", op, two))
            i += 2
            continue
        if ch in "+-*/^=<>":
            tokens.append(Tok("OP", ch, ch))
            i += 1
            continue
        if ch == "(":
            tokens.append(Tok("LPAREN", "(", "("))
            i += 1
            continue
        if ch == ")":
            tokens.append(Tok("RPAREN", ")", ")"))
            i += 1
            continue
        if ch == ",":
            tokens.append(Tok("COMMA", ",", ","))
            i += 1
            continue
        if ch == ";":
            tokens.append(Tok("SEMI", ";", ";"))
            i += 1
            continue
        if ch == ":":
            tokens.append(Tok("COLON", ":", ":"))
            i += 1
            continue
        if ch == "#":
            tokens.append(Tok("HASH", "#", "#"))
            i += 1
            continue
        if ch == "\\":
            break
        raise CB80Error("IF", f"Unexpected character {ch!r}", line_num)
    return tokens


def _strip_continuation(line: str) -> tuple[str, bool]:
    in_str = False
    for idx, ch in enumerate(line):
        if ch == '"':
            in_str = not in_str
        elif ch == "\\" and not in_str:
            return line[:idx], True
    return line, False


def _split_top_level_colons(toks: list[Tok]) -> list[list[Tok]]:
    """Split a line's token list on statement-separating colons outside parens."""
    parts: list[list[Tok]] = []
    cur: list[Tok] = []
    depth = 0
    for tk in toks:
        if tk.kind == "LPAREN":
            depth += 1
            cur.append(tk)
        elif tk.kind == "RPAREN":
            depth = max(0, depth - 1)
            cur.append(tk)
        elif tk.kind == "COLON" and depth == 0:
            if cur:
                parts.append(cur)
                cur = []
        else:
            cur.append(tk)
    if cur:
        parts.append(cur)
    return parts


class CB80Compiler:
    """Clean-room CB-80 / CBASIC Compiler producing validated CB80Module IR."""

    def __init__(
        self,
        *,
        toggles: Sequence[str] = ("N",),
        include_map: Mapping[str, str] | None = None,
    ) -> None:
        self.toggles = {t.upper() for t in toggles}
        self.include_map: dict[str, str] = {k.upper(): v for k, v in (include_map or {}).items()}
        if "GRAPHCOM.BAS" not in self.include_map:
            self.include_map["GRAPHCOM.BAS"] = (
                "REM Built-in Digital Research GSX GRAPHCOM.BAS common header\n"
                + "\n".join(f"INTEGER {k}%" if False else f"REAL {k}" for k in sorted(GSX_GRAPHCOM_CONSTANTS))
                + "\n"
            )

    def _expand_includes(
        self,
        source: str,
        *,
        depth: int,
        includes_seen: list[str],
    ) -> list[tuple[int, str]]:
        if depth > CB80_MAX_INCLUDE_DEPTH:
            raise CB80Error("IF", f"%INCLUDE nesting exceeded maximum depth {CB80_MAX_INCLUDE_DEPTH}")
        raw_lines = source.splitlines()
        out: list[tuple[int, str]] = []
        idx = 0
        while idx < len(raw_lines):
            phys_line = idx + 1
            buf, cont = _strip_continuation(raw_lines[idx])
            while cont and idx + 1 < len(raw_lines):
                idx += 1
                nxt, cont = _strip_continuation(raw_lines[idx])
                buf = buf + " " + nxt
            idx += 1
            stripped = buf.strip()
            if not stripped:
                continue
            up = stripped.upper()
            if up.startswith("%INCLUDE"):
                inc_name = stripped[len("%INCLUDE") :].strip().strip('"').upper()
                # Strip CP/M drive prefix if present (e.g., B:GRAPHCOM.BAS)
                bare = inc_name.split(":", 1)[-1]
                includes_seen.append(inc_name)
                if inc_name in self.include_map:
                    inc_src = self.include_map[inc_name]
                elif bare in self.include_map:
                    inc_src = self.include_map[bare]
                else:
                    raise CB80Error("IF", f"%INCLUDE file not found in sandbox: {inc_name}", phys_line)
                out.extend(self._expand_includes(inc_src, depth=depth + 1, includes_seen=includes_seen))
                continue
            if up.startswith(("%LIST", "%NOLIST", "%EJECT", "%PAGE", "%CHAIN")):
                continue
            out.append((phys_line, stripped))
        return out

    def compile(self, source: str, *, name: str = "MAIN") -> CB80Module:
        includes_seen: list[str] = []
        expanded = self._expand_includes(source, depth=0, includes_seen=includes_seen)

        logical_lines: list[LogicalLine] = []
        labels: dict[str, int] = {}
        declarations: dict[str, str] = {}
        common_vars: list[str] = []
        public_funcs: list[str] = []
        external_funcs: list[str] = []
        user_funcs: dict[str, UserFuncDef] = {}
        data_pool: list[Any] = []
        uses_gsx = "GRAPHCOM.BAS" in {inc.split(":")[-1] for inc in includes_seen}

        # Pass 1: tokenize logical lines, extract labels, DATA, declarations
        for phys_line, text in expanded:
            toks = _tokenize_cb80(text, phys_line)
            if not toks:
                continue

            # Optional leading numeric label (`100 PRINT ...`) or alphanumeric label (`LOOP.TOP:`)
            leading_label: str | None = None
            if toks[0].kind == "NUMBER" and isinstance(toks[0].value, int):
                leading_label = str(toks[0].value)
                toks = toks[1:]
                if toks and toks[0].kind == "COLON":
                    toks = toks[1:]
            elif len(toks) >= 2 and toks[0].kind == "IDENT" and toks[1].kind == "COLON":
                leading_label = toks[0].value
                toks = toks[2:]

            if not toks:
                if leading_label is not None:
                    labels[leading_label] = len(logical_lines)
                    logical_lines.append(LogicalLine(phys_line, leading_label, [], text))
                continue

            # Split multi-statement lines (`FX(1) = -7 : FY(1) = -6`), except keep IF..THEN..ELSE intact
            first_kw = toks[0].value if toks[0].kind == "IDENT" else ""
            if first_kw == "IF":
                sub_stmts = [toks]
            else:
                sub_stmts = _split_top_level_colons(toks)

            for s_idx, st in enumerate(sub_stmts):
                lbl = leading_label if s_idx == 0 else None
                if lbl is not None:
                    labels[lbl] = len(logical_lines)

                head = st[0].value if st and st[0].kind == "IDENT" else ""
                if head in ("GRAPHIC", "SET", "ASK", "MAT", "PLOT", "CLEAR"):
                    if head != "CLEAR" or uses_gsx:
                        uses_gsx = True

                if head == "DATA":
                    self._parse_data_items(st[1:], data_pool, phys_line)
                    continue
                if head in ("INTEGER", "REAL", "STRING"):
                    self._parse_type_decl(head, st[1:], declarations)
                    continue
                if head == "COMMON":
                    for tk in st[1:]:
                        if tk.kind == "IDENT":
                            common_vars.append(tk.value)
                            declarations.setdefault(tk.value, _var_default_type(tk.value))
                    continue
                if head == "PUBLIC":
                    for tk in st[1:]:
                        if tk.kind == "IDENT" and tk.value not in ("DEF", "FUNCTION", "SUB"):
                            public_funcs.append(tk.value)
                    continue
                if head == "EXTERNAL":
                    for tk in st[1:]:
                        if tk.kind == "IDENT" and tk.value not in ("DEF", "FUNCTION", "SUB"):
                            external_funcs.append(tk.value)
                    continue

                logical_lines.append(LogicalLine(phys_line, lbl, st, text))

        # Pass 2: index DEF FN ... FEND blocks and verify block nesting limits
        for_depth = 0
        while_depth = 0
        open_def_name: str | None = None
        open_def_params: tuple[str, ...] = ()
        open_def_start: int | None = None
        open_def_ret: str = "REAL"

        for idx, ll in enumerate(logical_lines):
            if not ll.stmt_tokens:
                continue
            head = ll.stmt_tokens[0].value if ll.stmt_tokens[0].kind == "IDENT" else ""
            if head == "DEF":
                fn_name, params, eq_idx = self._parse_def_header(ll.stmt_tokens, ll.phys_line)
                if len(params) > CB80_MAX_FORMAL_PARAMS:
                    raise CB80Error("IF", f"DEF {fn_name} exceeds {CB80_MAX_FORMAL_PARAMS} parameters", ll.phys_line)
                ret_t = declarations.get(fn_name, _var_default_type(fn_name))
                if eq_idx is not None:
                    user_funcs[fn_name] = UserFuncDef(
                        name=fn_name,
                        return_type=ret_t,
                        params=params,
                        single_line_expr=ll.stmt_tokens[eq_idx + 1 :],
                        body_start=None,
                        body_end=None,
                        is_public=fn_name in public_funcs,
                    )
                else:
                    if open_def_name is not None:
                        raise CB80Error("IF", f"Nested DEF inside {open_def_name}", ll.phys_line)
                    open_def_name = fn_name
                    open_def_params = params
                    open_def_start = idx + 1
                    open_def_ret = ret_t
            elif head == "FEND":
                if open_def_name is None or open_def_start is None:
                    raise CB80Error("IF", "FEND without matching DEF", ll.phys_line)
                user_funcs[open_def_name] = UserFuncDef(
                    name=open_def_name,
                    return_type=open_def_ret,
                    params=open_def_params,
                    single_line_expr=None,
                    body_start=open_def_start,
                    body_end=idx,
                    is_public=open_def_name in public_funcs,
                )
                open_def_name = None
                open_def_start = None
            elif head == "FOR":
                for_depth += 1
                if for_depth > CB80_MAX_FOR_DEPTH:
                    raise CB80Error("IF", f"FOR nesting exceeds CB-80 limit ({CB80_MAX_FOR_DEPTH})", ll.phys_line)
            elif head == "NEXT":
                for_depth = max(0, for_depth - 1)
            elif head == "WHILE":
                while_depth += 1
                if while_depth > CB80_MAX_WHILE_DEPTH:
                    raise CB80Error("IF", f"WHILE nesting exceeds CB-80 limit ({CB80_MAX_WHILE_DEPTH})", ll.phys_line)
            elif head == "WEND":
                while_depth = max(0, while_depth - 1)

        if open_def_name is not None:
            raise CB80Error("IF", f"Unclosed DEF {open_def_name} missing FEND")

        # Optional [U] strict undeclared-variable check
        if "U" in self.toggles:
            self._audit_strict_declarations(logical_lines, declarations, labels, user_funcs)

        sha = hashlib.sha384(source.encode("utf-8")).hexdigest()
        return CB80Module(
            name=name.upper(),
            source=source,
            logical_lines=logical_lines,
            labels=labels,
            declarations=declarations,
            common_vars=common_vars,
            public_funcs=public_funcs,
            external_funcs=external_funcs,
            user_funcs=user_funcs,
            data_pool=data_pool,
            toggles=set(self.toggles),
            uses_gsx=uses_gsx,
            includes=includes_seen,
            source_sha384=sha,
        )

    @staticmethod
    def _parse_data_items(toks: list[Tok], pool: list[Any], line_num: int) -> None:
        i = 0
        n = len(toks)
        while i < n:
            if toks[i].kind == "COMMA":
                i += 1
                continue
            neg = False
            if toks[i].kind == "OP" and toks[i].value == "-":
                neg = True
                i += 1
                if i >= n:
                    raise CB80Error("IF", "Dangling minus in DATA statement", line_num)
            tk = toks[i]
            if tk.kind == "NUMBER":
                val = -tk.value if neg else tk.value
                pool.append(val)
            elif tk.kind == "STRING":
                pool.append(tk.value)
            elif tk.kind == "IDENT":
                pool.append(tk.raw or tk.value)
            else:
                raise CB80Error("IF", f"Invalid DATA constant: {tk.raw}", line_num)
            i += 1

    @staticmethod
    def _parse_type_decl(dtype: str, toks: list[Tok], decls: dict[str, str]) -> None:
        i = 0
        while i < len(toks):
            if toks[i].kind == "IDENT":
                decls[toks[i].value] = dtype
            i += 1

    @staticmethod
    def _parse_def_header(toks: list[Tok], line_num: int) -> tuple[str, tuple[str, ...], int | None]:
        # DEF FN.NAME(A, B) = expr   OR   DEF FN.NAME(A, B)
        if len(toks) < 2 or toks[1].kind != "IDENT":
            raise CB80Error("IF", "DEF requires function name", line_num)
        idx = 1
        if toks[idx].value == "PUBLIC":
            idx += 1
        fn_name = toks[idx].value
        idx += 1
        params: list[str] = []
        if idx < len(toks) and toks[idx].kind == "LPAREN":
            idx += 1
            while idx < len(toks) and toks[idx].kind != "RPAREN":
                if toks[idx].kind == "IDENT":
                    params.append(toks[idx].value)
                idx += 1
            if idx >= len(toks) or toks[idx].kind != "RPAREN":
                raise CB80Error("IF", f"Unclosed parameter list in DEF {fn_name}", line_num)
            idx += 1
        eq_idx: int | None = None
        if idx < len(toks) and toks[idx].kind == "OP" and toks[idx].value == "=":
            eq_idx = idx
        return fn_name, tuple(params), eq_idx

    @staticmethod
    def _audit_strict_declarations(
        lines: list[LogicalLine],
        decls: dict[str, str],
        labels: dict[str, int],
        funcs: dict[str, UserFuncDef],
    ) -> None:
        known = set(decls.keys()) | set(labels.keys()) | set(funcs.keys()) | set(GSX_GRAPHCOM_CONSTANTS.keys())
        for fn in funcs.values():
            known.update(fn.params)
        for ll in lines:
            st = ll.stmt_tokens
            if not st:
                continue
            head = st[0].value if st[0].kind == "IDENT" else ""
            if head == "DIM":
                for tk in st[1:]:
                    if tk.kind == "IDENT":
                        known.add(tk.value)
                continue
            for idx, tk in enumerate(st):
                if tk.kind != "IDENT":
                    continue
                if tk.value in CB80_RESERVED_WORDS or tk.value in known:
                    continue
                if idx == 0 and head in ("DEF", "FEND"):
                    continue
                raise CB80Error("IF", f"[U] Undeclared identifier: {tk.value}", ll.phys_line)


# ---------------------------------------------------------------------------
# Multi-User File Table (Bridged to AccessManagerISAM)
# ---------------------------------------------------------------------------


@dataclass
class _VirtualFileChannel:
    channel: int
    filename: str
    mode: str  # LOCKED | UNLOCKED | READONLY
    recl: int
    buff: int
    records: dict[int, str]
    seq_cursor: int = 1
    if_end_label: str | None = None
    owner: str = "PROC0"


class CB80FileTable:
    """Sandboxed virtual CP/M file table (A:..P:) with multi-user record locking via AccessManagerISAM."""

    _VALID_NAME_RE = re.compile(r"^(?:[A-P]:)?[A-Z0-9_$-]{1,8}(?:\.[A-Z0-9_$-]{1,3})?$")

    def __init__(self, *, owner: str = "PROC0") -> None:
        self.owner = owner
        self.disk_files: dict[str, dict[int, str]] = {}
        self.channels: dict[int, _VirtualFileChannel] = {}
        self.isam_locks = AccessManagerISAM(order=4)
        self.lock_events: list[dict[str, Any]] = []

    def _normalize_name(self, raw: str, line_num: int | None = None) -> str:
        name = raw.strip().upper()
        if "/" in name or "\\" in name or ".." in name:
            raise CB80Error("IF", f"Host path escape blocked: {raw!r}", line_num)
        if not self._VALID_NAME_RE.match(name):
            raise CB80Error("IF", f"Invalid CP/M filename: {raw!r}", line_num)
        if ":" not in name:
            name = "A:" + name
        return name

    def open_or_create(
        self,
        *,
        create: bool,
        filename: str,
        channel: int,
        recl: int = 128,
        buff: int = 1,
        mode: str = "LOCKED",
        line_num: int | None = None,
    ) -> None:
        if channel < 1 or channel > CB80_MAX_OPEN_FILES:
            raise CB80Error("FU", f"Channel {channel} outside 1..{CB80_MAX_OPEN_FILES}", line_num)
        if channel in self.channels:
            raise CB80Error("DF", f"Channel {channel} already active", line_num)
        if buff < 1 or buff > 128:
            raise CB80Error("BN", f"BUFF {buff} outside 1..128", line_num)
        if recl < 1 or recl > 32762:
            raise CB80Error("ER", f"Invalid RECL {recl}", line_num)
        norm = self._normalize_name(filename, line_num)
        m = mode.upper()
        if create and m == "READONLY":
            raise CB80Error("IF", "Cannot CREATE file in READONLY mode", line_num)
        if create:
            self.disk_files[norm] = {}
        elif norm not in self.disk_files:
            raise CB80Error("CE", f"File not found: {norm}", line_num)

        # Acquire file-level exclusive lock if LOCKED
        if m == "LOCKED":
            try:
                self.isam_locks.lock_record(f"FILE:{norm}", self.owner)
            except LockConflictError as exc:
                raise CB80Error("LK", str(exc), line_num) from exc
            self.lock_events.append({"op": "FILE_LOCK", "file": norm, "owner": self.owner})

        self.channels[channel] = _VirtualFileChannel(
            channel=channel,
            filename=norm,
            mode=m,
            recl=recl,
            buff=buff,
            records=self.disk_files[norm],
            seq_cursor=1,
            owner=self.owner,
        )

    def close(self, channel: int, line_num: int | None = None) -> None:
        ch = self.channels.pop(channel, None)
        if ch is None:
            raise CB80Error("CU", f"Channel {channel} not active", line_num)
        if ch.mode == "LOCKED":
            self.isam_locks.unlock_record(f"FILE:{ch.filename}", ch.owner)
            self.lock_events.append({"op": "FILE_UNLOCK", "file": ch.filename, "owner": ch.owner})

    def delete(self, channel: int, line_num: int | None = None) -> None:
        ch = self.channels.pop(channel, None)
        if ch is None:
            raise CB80Error("DU", f"Channel {channel} not active for DELETE", line_num)
        self.disk_files.pop(ch.filename, None)

    def rename(self, new_name: str, old_name: str, line_num: int | None = None) -> int:
        n_new = self._normalize_name(new_name, line_num)
        n_old = self._normalize_name(old_name, line_num)
        if n_old not in self.disk_files:
            raise CB80Error("DE", f"RENAME source not found: {n_old}", line_num)
        if n_new in self.disk_files:
            raise CB80Error("FR", f"RENAME destination exists: {n_new}", line_num)
        self.disk_files[n_new] = self.disk_files.pop(n_old)
        return 0

    def size_blocks(self, filename: str, line_num: int | None = None) -> int:
        norm = self._normalize_name(filename, line_num)
        if norm not in self.disk_files:
            return 0
        total_bytes = sum(len(v) for v in self.disk_files[norm].values())
        return max(1, (total_bytes + 127) // 128) if self.disk_files[norm] else 1

    def set_if_end(self, channel: int, label: str, line_num: int | None = None) -> None:
        ch = self.channels.get(channel)
        if ch is None:
            raise CB80Error("FU", f"Channel {channel} not open", line_num)
        ch.if_end_label = label

    def lock_rec(self, channel: int, rec_no: int, owner: str | None = None, line_num: int | None = None) -> None:
        ch = self.channels.get(channel)
        if ch is None:
            raise CB80Error("FU", f"Channel {channel} not open", line_num)
        if rec_no <= 0:
            raise CB80Error("IR", f"Invalid record number {rec_no}", line_num)
        key = f"REC:{ch.filename}:{rec_no}"
        holder = owner or ch.owner
        try:
            self.isam_locks.lock_record(key, holder)
        except LockConflictError as exc:
            raise CB80Error("LK", str(exc), line_num) from exc
        self.lock_events.append({"op": "REC_LOCK", "file": ch.filename, "rec": rec_no, "owner": holder})

    def unlock_rec(self, channel: int, rec_no: int, owner: str | None = None, line_num: int | None = None) -> None:
        ch = self.channels.get(channel)
        if ch is None:
            raise CB80Error("FU", f"Channel {channel} not open", line_num)
        if rec_no <= 0:
            raise CB80Error("IR", f"Invalid record number {rec_no}", line_num)
        key = f"REC:{ch.filename}:{rec_no}"
        holder = owner or ch.owner
        self.isam_locks.unlock_record(key, holder)
        self.lock_events.append({"op": "REC_UNLOCK", "file": ch.filename, "rec": rec_no, "owner": holder})

    def write_record(
        self,
        channel: int,
        rec_no: int | None,
        values: Sequence[Any],
        line_num: int | None = None,
    ) -> None:
        ch = self.channels.get(channel)
        if ch is None:
            raise CB80Error("FU", f"Channel {channel} not open", line_num)
        if ch.mode == "READONLY":
            raise CB80Error("DW", f"Cannot write to READONLY file {ch.filename}", line_num)
        target_rec = ch.seq_cursor if rec_no is None else rec_no
        if target_rec <= 0:
            raise CB80Error("IR", f"Invalid record number {target_rec}", line_num)
        encoded_fields = [
            f'"{str(v)}"' if isinstance(v, str) else str(v) for v in values
        ]
        line = ",".join(encoded_fields)
        if len(line) > ch.recl:
            raise CB80Error("ER", f"Record length {len(line)} exceeds RECL {ch.recl}", line_num)
        ch.records[target_rec] = line
        if rec_no is None:
            ch.seq_cursor += 1

    def read_record(
        self,
        channel: int,
        rec_no: int | None,
        line_num: int | None = None,
    ) -> tuple[list[str] | None, str | None]:
        """Returns (fields, None) on success or (None, if_end_label) on EOF when IF END active."""
        ch = self.channels.get(channel)
        if ch is None:
            raise CB80Error("FU", f"Channel {channel} not open", line_num)
        target_rec = ch.seq_cursor if rec_no is None else rec_no
        if target_rec <= 0:
            raise CB80Error("IR", f"Invalid record number {target_rec}", line_num)
        if target_rec not in ch.records:
            if ch.if_end_label is not None:
                return None, ch.if_end_label
            raise CB80Error("EF", f"EOF on channel {channel} record {target_rec}", line_num)
        raw = ch.records[target_rec]
        if rec_no is None:
            ch.seq_cursor += 1
        # Parse CSV/quoted CB-80 fields
        fields: list[str] = []
        i = 0
        n = len(raw)
        while i < n:
            while i < n and raw[i] in " \t":
                i += 1
            if i < n and raw[i] == '"':
                j = i + 1
                buf: list[str] = []
                while j < n and raw[j] != '"':
                    buf.append(raw[j])
                    j += 1
                fields.append("".join(buf))
                i = j + 1
                while i < n and raw[i] != ",":
                    i += 1
                if i < n and raw[i] == ",":
                    i += 1
            else:
                j = i
                while j < n and raw[j] != ",":
                    j += 1
                fields.append(raw[i:j].strip())
                i = j + 1
        return fields, None


# ---------------------------------------------------------------------------
# PRINT USING Formatter (CB-80 Sec. 10)
# ---------------------------------------------------------------------------


def format_print_using(mask: str, values: Sequence[Any]) -> str:
    """Format values using Digital Research CB-80 PRINT USING numeric/string masks."""
    out: list[str] = []
    vi = 0
    i = 0
    n = len(mask)

    while i < n:
        ch = mask[i]
        if ch == "\\" and i + 1 < n:
            out.append(mask[i + 1])
            i += 2
            continue
        if ch == "&" and vi < len(values):
            out.append(str(values[vi]))
            vi += 1
            i += 1
            continue
        if ch == "!" and vi < len(values):
            s = str(values[vi])
            out.append(s[:1] if s else " ")
            vi += 1
            i += 1
            continue
        if ch == "/" and vi < len(values):
            end = mask.find("/", i + 1)
            if end != -1:
                width = end - i + 1
                s = str(values[vi])[:width].ljust(width)
                out.append(s)
                vi += 1
                i = end + 1
                continue
        # Numeric field starting with $, *, +, -, or #
        if (
            ch in "#$*+"
            or (ch == "-" and i + 1 < n and mask[i + 1] in "#$*")
        ) and vi < len(values):
            j = i
            while j < n and mask[j] in "#,.$*+-^":
                j += 1
            spec = mask[i:j]
            if "#" in spec or "$" in spec or "*" in spec:
                out.append(_format_numeric_field(spec, values[vi]))
                vi += 1
                i = j
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _format_numeric_field(spec: str, val: Any) -> str:
    num = CB80Real(val).value
    neg = num < 0
    abs_num = abs(num)
    has_dollar = "$" in spec
    has_star = "*" in spec
    has_comma = "," in spec
    trailing_sign = spec.endswith("-") or spec.endswith("+")
    leading_plus = spec.startswith("+")

    if "." in spec:
        int_part, frac_part = spec.split(".", 1)
        frac_digits = sum(1 for c in frac_part if c == "#")
    else:
        int_part = spec
        frac_digits = 0

    q = Decimal(10) ** (-frac_digits)
    rounded = abs_num.quantize(q, rounding=ROUND_HALF_UP)
    txt = f"{rounded:,.{frac_digits}f}" if has_comma else f"{rounded:.{frac_digits}f}"

    if has_dollar:
        txt = "$" + txt
    if neg:
        txt = txt + "-" if trailing_sign else "-" + txt
    elif leading_plus:
        txt = "+" + txt
    elif trailing_sign:
        txt = txt + " "

    pad_ch = "*" if has_star else " "
    width = len(spec)
    if len(txt) < width:
        txt = pad_ch * (width - len(txt)) + txt
    return txt


# ---------------------------------------------------------------------------
# Sandboxed CB-80 Virtual Machine
# ---------------------------------------------------------------------------


@dataclass
class _ForFrame:
    var_name: str
    end_val: CB80Real
    step_val: CB80Real
    loop_pc: int


@dataclass
class _CallFrame:
    fn_name: str
    return_pc: int
    saved_locals: dict[str, Any]
    local_names: set[str]


class CB80VirtualMachine:
    """Sandboxed pure-stdlib CB-80 / CB-86 virtual machine with GSX & multi-user locking."""

    def __init__(
        self,
        *,
        mode: str = "cb80",
        max_steps: int = CB80_DEFAULT_MAX_STEPS,
        inputs: Sequence[str] = (),
        command_tail: str = "",
        seed: int = 1982,
        gsx_width: int = 640,
        gsx_height: int = 400,
        gsx_inputs: Sequence[GSXInputEvent | tuple[float, float, int]] = (),
        overlays: Mapping[str, CB80Module] | None = None,
    ) -> None:
        if mode not in ("cb80", "cb86"):
            raise ValueError(f"Unsupported CB-80 VM mode: {mode!r}")
        self.mode = mode
        self.max_steps = max(100, int(max_steps))
        self.inputs = list(inputs)
        self._input_idx = 0
        self.command_tail = str(command_tail)
        self.rng = random.Random(seed)
        self.heap = CB80DynamicHeap()
        self.files = CB80FileTable()
        self.gsx = CB80GSXEngine(width=gsx_width, height=gsx_height, input_events=gsx_inputs)
        self.overlays: dict[str, CB80Module] = {k.upper(): v for k, v in (overlays or {}).items()}

        self.vars: dict[str, Any] = {}
        self.arrays: dict[str, tuple[tuple[int, ...], dict[tuple[int, ...], Any]]] = {}
        self.string_addrs: dict[str, int] = {}
        self.output_lines: list[str] = []
        self._line_buf: str = ""
        self.steps_used = 0
        self.last_err = ""
        self.last_errl = 0
        self.chain_history: list[str] = []

    def _default_val(self, name: str, module: CB80Module) -> Any:
        t = module.declarations.get(name, _var_default_type(name))
        if t == "STRING":
            return ""
        if t == "INTEGER":
            return 0
        return CB80Real.zero()

    def _coerce_for_var(self, name: str, val: Any, module: CB80Module) -> Any:
        t = module.declarations.get(name, _var_default_type(name))
        if t == "STRING":
            if not isinstance(val, str):
                raise CB80Error("IF", f"Type mismatch assigning non-string to {name}")
            if len(val) > 32762:
                raise CB80Error("SL")
            return val
        if t == "INTEGER":
            return CB80Int(val).value
        return CB80Real(val)

    def _set_var(self, name: str, val: Any, module: CB80Module) -> None:
        coerced = self._coerce_for_var(name, val, module)
        self.vars[name] = coerced
        if isinstance(coerced, str):
            # Track bit-15=0 variable-referenced DSA string slice for SADD/MFRE/IFRE realism
            if name in self.string_addrs:
                old = self.string_addrs[name]
                # Owned temp release if previously owned; variable strings replaced cleanly
                blk = self.heap._blocks.get(old)
                if blk is not None and not blk.freed and blk.owned:
                    self.heap.rels(old)
            self.string_addrs[name] = self.heap.alloc_string(coerced, owned=True)

    def _get_var(self, name: str, module: CB80Module) -> Any:
        if name in self.vars:
            return self.vars[name]
        if name in GSX_GRAPHCOM_CONSTANTS:
            return CB80Real(GSX_GRAPHCOM_CONSTANTS[name])
        return self._default_val(name, module)

    def _emit_print(self, text: str, newline: bool = True) -> None:
        self._line_buf += text
        if newline:
            self.output_lines.append(self._line_buf)
            self._line_buf = ""

    def run(self, module: CB80Module) -> dict[str, Any]:
        root_name = module.name
        current_mod = module
        self.chain_history = [root_name]
        self._reset_non_common(current_mod, preserve_common=False)

        while True:
            chained_target = self._exec_module(current_mod, root_name=root_name)
            if chained_target is None:
                break
            target_up = chained_target.upper()
            bare = target_up.split(":", 1)[-1]
            stem = bare.rsplit(".", 1)[0]
            if target_up in self.overlays:
                nxt = self.overlays[target_up]
            elif bare in self.overlays:
                nxt = self.overlays[bare]
            elif stem in self.overlays:
                nxt = self.overlays[stem]
            elif stem == root_name or bare == f"{root_name}.COM" or bare == f"{root_name}.EXE":
                nxt = module
            else:
                raise CB80Error("CM", f"CHAIN target not found: {chained_target}")

            self.chain_history.append(nxt.name)
            # CB-86 Sec. 5.2 rule: chaining back to root restarts and wipes COMMON!
            returning_to_root = nxt.name == root_name
            preserve_common = not (self.mode == "cb86" and returning_to_root)
            self._reset_non_common(nxt, preserve_common=preserve_common)
            current_mod = nxt

        if self._line_buf:
            self.output_lines.append(self._line_buf)
            self._line_buf = ""

        return {
            "ok": True,
            "mode": self.mode,
            "module": module.name,
            "output": "\n".join(self.output_lines),
            "lines": list(self.output_lines),
            "steps_used": self.steps_used,
            "chain_history": list(self.chain_history),
            "common_vars": {
                k: (str(self.vars[k]) if isinstance(self.vars.get(k), CB80Real) else self.vars.get(k))
                for k in module.common_vars
                if k in self.vars
            },
            "variables": {
                k: (str(v) if isinstance(v, CB80Real) else v)
                for k, v in sorted(self.vars.items())
            },
            "heap": self.heap.stats(),
            "lock_events": list(self.files.lock_events),
            "gsx": self.gsx.summary(),
            "last_err": self.last_err,
            "last_errl": self.last_errl,
            "constitutional": {
                "advisory_only": True,
                "clinical_action_authorized": False,
                "cure_claim": False,
                "wet_lab_validation_required": True,
                "sentience_claimed": False,
                "zoe_clone_claimed": False,
                "l5_agi_qualified": False,
                "tokens_used": 0,
            },
        }

    def _reset_non_common(self, module: CB80Module, *, preserve_common: bool) -> None:
        if preserve_common:
            keep = set(module.common_vars)
            self.vars = {k: v for k, v in self.vars.items() if k in keep}
            self.arrays = {k: v for k, v in self.arrays.items() if k in keep}
        else:
            self.vars.clear()
            self.arrays.clear()

    def _exec_module(self, module: CB80Module, *, root_name: str) -> str | None:
        pc = 0
        lines = module.logical_lines
        n_lines = len(lines)
        gosub_stack: list[int] = []
        for_stack: list[_ForFrame] = []
        while_stack: list[int] = []
        fn_stack: list[_CallFrame] = []
        data_idx = 0
        on_error_label: str | None = None

        while pc < n_lines:
            self.steps_used += 1
            if self.steps_used > self.max_steps:
                raise CB80Error("OF", f"Step cap ({self.max_steps}) exceeded", lines[pc].phys_line)
            ll = lines[pc]
            toks = ll.stmt_tokens
            if not toks:
                pc += 1
                continue

            try:
                head = toks[0].value if toks[0].kind == "IDENT" else ""

                # Skip multi-line DEF body during normal fall-through
                if head == "DEF":
                    fn_name, _, eq_idx = CB80Compiler._parse_def_header(toks, ll.phys_line)
                    if eq_idx is None:
                        fdef = module.user_funcs[fn_name]
                        assert fdef.body_end is not None
                        pc = fdef.body_end + 1
                        continue
                    pc += 1
                    continue

                if head == "FEND":
                    if fn_stack:
                        frame = fn_stack.pop()
                        ret_val = self.vars.get(frame.fn_name, self._default_val(frame.fn_name, module))
                        self._restore_locals(frame)
                        self.vars["__FN_RET__"] = ret_val
                        return None
                    pc += 1
                    continue

                if head in ("END", "STOP"):
                    return None

                if head == "DETACH" or head == "CONSOLE" or head == "LPRINTER":
                    pc += 1
                    continue

                if head == "RANDOMIZE":
                    self.rng.seed(1982 + self.steps_used)
                    pc += 1
                    continue

                if head == "RESTORE":
                    data_idx = 0
                    pc += 1
                    continue

                if head == "DIM":
                    self._exec_dim(toks[1:], module, ll.phys_line)
                    pc += 1
                    continue

                if head == "GOTO":
                    pc = self._resolve_label(toks[1:], module, ll.phys_line)
                    continue

                if head == "GOSUB":
                    target = self._resolve_label(toks[1:], module, ll.phys_line)
                    gosub_stack.append(pc + 1)
                    pc = target
                    continue

                if head == "RETURN":
                    if fn_stack:
                        frame = fn_stack.pop()
                        ret_val = self.vars.get(frame.fn_name, self._default_val(frame.fn_name, module))
                        self._restore_locals(frame)
                        self.vars["__FN_RET__"] = ret_val
                        return None
                    if not gosub_stack:
                        raise CB80Error("IF", "RETURN without GOSUB", ll.phys_line)
                    pc = gosub_stack.pop()
                    continue

                if head == "ON":
                    if len(toks) >= 4 and toks[1].value == "ERROR" and toks[2].value == "GOTO":
                        lbl_tok = toks[3]
                        on_error_label = str(lbl_tok.value) if lbl_tok.value != 0 else None
                        pc += 1
                        continue
                    pc = self._exec_on_branch(toks[1:], module, gosub_stack, pc, ll.phys_line)
                    continue

                if head == "IF":
                    if len(toks) >= 4 and toks[1].value == "END" and toks[2].kind == "HASH":
                        then_i = self._find_kw(toks, "THEN", ll.phys_line)
                        ch_val = CB80Int(self._eval_expr(toks[3:then_i], module, ll.phys_line)).value
                        lbl = str(toks[then_i + 1].value)
                        self.files.set_if_end(ch_val, lbl, ll.phys_line)
                        pc += 1
                        continue
                    next_pc, chain_tgt = self._exec_if(toks[1:], module, pc, ll.phys_line, gosub_stack)
                    if chain_tgt is not None:
                        return chain_tgt
                    if next_pc is not None:
                        pc = next_pc
                    else:
                        pc += 1
                    continue

                if head == "FOR":
                    for_stack.append(self._exec_for(toks[1:], module, pc + 1, ll.phys_line))
                    pc += 1
                    continue

                if head == "NEXT":
                    if not for_stack:
                        raise CB80Error("IF", "NEXT without FOR", ll.phys_line)
                    frame = for_stack[-1]
                    if len(toks) >= 2 and toks[1].kind == "IDENT" and toks[1].value != frame.var_name:
                        raise CB80Error("IF", f"NEXT {toks[1].value} mismatches FOR {frame.var_name}", ll.phys_line)
                    cur_v = CB80Real(self._get_var(frame.var_name, module)) + frame.step_val
                    self._set_var(frame.var_name, cur_v, module)
                    done = (cur_v > frame.end_val) if frame.step_val >= CB80Real.zero() else (cur_v < frame.end_val)
                    if done:
                        for_stack.pop()
                        pc += 1
                    else:
                        pc = frame.loop_pc
                    continue

                if head == "WHILE":
                    cond = self._eval_expr(toks[1:], module, ll.phys_line)
                    if self._is_truthy(cond):
                        while_stack.append(pc)
                        pc += 1
                    else:
                        pc = self._find_matching_wend(lines, pc) + 1
                    continue

                if head == "WEND":
                    if not while_stack:
                        raise CB80Error("IF", "WEND without WHILE", ll.phys_line)
                    pc = while_stack.pop()
                    continue

                if head == "CHAIN":
                    target_name = str(self._eval_expr(toks[1:], module, ll.phys_line))
                    return target_name

                if head == "PRINT":
                    self._exec_print(toks[1:], module, ll.phys_line)
                    pc += 1
                    continue

                if head == "INPUT":
                    self._exec_input(toks[1:], module, ll.phys_line)
                    pc += 1
                    continue

                if head == "READ":
                    if len(toks) >= 2 and toks[1].kind == "HASH":
                        eof_lbl = self._exec_file_read(toks[2:], module, ll.phys_line)
                        if eof_lbl is not None:
                            pc = self._resolve_label_name(eof_lbl, module, ll.phys_line)
                            continue
                    else:
                        data_idx = self._exec_data_read(toks[1:], module, data_idx, ll.phys_line)
                    pc += 1
                    continue

                if head in ("OPEN", "CREATE"):
                    self._exec_open_create(head == "CREATE", toks[1:], module, ll.phys_line)
                    pc += 1
                    continue

                if head == "CLOSE":
                    for part in self._split_commas(toks[1:]):
                        ch = CB80Int(self._eval_expr(part, module, ll.phys_line)).value
                        self.files.close(ch, ll.phys_line)
                    pc += 1
                    continue

                if head == "DELETE":
                    ch = CB80Int(self._eval_expr(toks[1:], module, ll.phys_line)).value
                    self.files.delete(ch, ll.phys_line)
                    pc += 1
                    continue

                if head in ("LOCK", "UNLOCK"):
                    self._exec_lock_unlock(head == "LOCK", toks[1:], module, ll.phys_line)
                    pc += 1
                    continue

                if head in ("GRAPHIC", "SET", "ASK", "MAT", "PLOT", "CLEAR"):
                    self._exec_gsx_stmt(toks, module, ll.phys_line)
                    pc += 1
                    continue

                if head == "CALL":
                    # Evaluate user function or external routine call as statement
                    self._eval_expr(toks[1:], module, ll.phys_line)
                    pc += 1
                    continue

                # LET or implicit assignment
                assign_toks = toks[1:] if head == "LET" else toks
                self._exec_assignment(assign_toks, module, ll.phys_line)
                pc += 1

            except CB80Error as err:
                self.last_err = err.code
                self.last_errl = ll.phys_line
                if on_error_label is not None:
                    pc = self._resolve_label_name(on_error_label, module, ll.phys_line)
                    continue
                raise

        return None

    def _restore_locals(self, frame: _CallFrame) -> None:
        for k in frame.local_names:
            if k in frame.saved_locals:
                self.vars[k] = frame.saved_locals[k]
            else:
                self.vars.pop(k, None)

    def _exec_multiline_func(self, fdef: UserFuncDef, arg_vals: list[Any], module: CB80Module, line_num: int) -> Any:
        assert fdef.body_start is not None and fdef.body_end is not None
        saved: dict[str, Any] = {}
        local_names: set[str] = set(fdef.params) | {fdef.name}
        # Collect local typed declarations inside body
        for idx in range(fdef.body_start, fdef.body_end):
            st = module.logical_lines[idx].stmt_tokens
            if st and st[0].kind == "IDENT" and st[0].value in ("INTEGER", "REAL", "STRING"):
                for tk in st[1:]:
                    if tk.kind == "IDENT":
                        local_names.add(tk.value)
        for k in local_names:
            if k in self.vars:
                saved[k] = self.vars[k]
        for pname, aval in zip(fdef.params, arg_vals):
            self._set_var(pname, aval, module)
        self.vars[fdef.name] = self._default_val(fdef.name, module)

        sub_lines = module.logical_lines[fdef.body_start : fdef.body_end]
        sub_labels = {
            k: v - fdef.body_start
            for k, v in module.labels.items()
            if fdef.body_start <= v < fdef.body_end
        }
        sub_mod = CB80Module(
            name=f"{module.name}.{fdef.name}",
            source=module.source,
            logical_lines=sub_lines,
            labels=sub_labels,
            declarations=module.declarations,
            common_vars=module.common_vars,
            public_funcs=module.public_funcs,
            external_funcs=module.external_funcs,
            user_funcs=module.user_funcs,
            data_pool=module.data_pool,
            toggles=module.toggles,
            uses_gsx=module.uses_gsx,
            includes=module.includes,
            source_sha384=module.source_sha384,
        )
        # Execute sub-module until RETURN or end
        pc = 0
        for_stack: list[_ForFrame] = []
        while_stack: list[int] = []
        while pc < len(sub_lines):
            self.steps_used += 1
            if self.steps_used > self.max_steps:
                raise CB80Error("OF", f"Step cap exceeded inside {fdef.name}", line_num)
            ll = sub_lines[pc]
            st = ll.stmt_tokens
            if not st:
                pc += 1
                continue
            head = st[0].value if st[0].kind == "IDENT" else ""
            if head in ("RETURN", "FEND"):
                break
            if head == "FOR":
                for_stack.append(self._exec_for(st[1:], sub_mod, pc + 1, ll.phys_line))
                pc += 1
            elif head == "NEXT":
                fr = for_stack[-1]
                cv = CB80Real(self._get_var(fr.var_name, sub_mod)) + fr.step_val
                self._set_var(fr.var_name, cv, sub_mod)
                done = (cv > fr.end_val) if fr.step_val >= CB80Real.zero() else (cv < fr.end_val)
                if done:
                    for_stack.pop()
                    pc += 1
                else:
                    pc = fr.loop_pc
            elif head == "WHILE":
                if self._is_truthy(self._eval_expr(st[1:], sub_mod, ll.phys_line)):
                    while_stack.append(pc)
                    pc += 1
                else:
                    pc = self._find_matching_wend(sub_lines, pc) + 1
            elif head == "WEND":
                pc = while_stack.pop()
            elif head == "IF":
                nxt, _ct = self._exec_if(st[1:], sub_mod, pc, ll.phys_line, [])
                pc = nxt if nxt is not None else pc + 1
            elif head == "GOTO":
                pc = self._resolve_label(st[1:], sub_mod, ll.phys_line)
            else:
                assign_toks = st[1:] if head == "LET" else st
                self._exec_assignment(assign_toks, sub_mod, ll.phys_line)
                pc += 1

        result = self.vars.get(fdef.name, self._default_val(fdef.name, module))
        for k in local_names:
            if k in saved:
                self.vars[k] = saved[k]
            else:
                self.vars.pop(k, None)
        return result

    # ---- Statement Helpers ----

    @staticmethod
    def _find_kw(toks: list[Tok], kw: str, line_num: int) -> int:
        depth = 0
        for i, tk in enumerate(toks):
            if tk.kind == "LPAREN":
                depth += 1
            elif tk.kind == "RPAREN":
                depth = max(0, depth - 1)
            elif depth == 0 and tk.kind == "IDENT" and tk.value == kw:
                return i
        raise CB80Error("IF", f"Missing keyword {kw}", line_num)

    @staticmethod
    def _split_commas(toks: list[Tok]) -> list[list[Tok]]:
        parts: list[list[Tok]] = []
        cur: list[Tok] = []
        depth = 0
        for tk in toks:
            if tk.kind == "LPAREN":
                depth += 1
                cur.append(tk)
            elif tk.kind == "RPAREN":
                depth = max(0, depth - 1)
                cur.append(tk)
            elif tk.kind == "COMMA" and depth == 0:
                parts.append(cur)
                cur = []
            else:
                cur.append(tk)
        if cur:
            parts.append(cur)
        return parts

    def _resolve_label_name(self, name: str, module: CB80Module, line_num: int) -> int:
        up = name.upper()
        if up not in module.labels:
            raise CB80Error("IF", f"Undefined label: {name}", line_num)
        return module.labels[up]

    def _resolve_label(self, toks: list[Tok], module: CB80Module, line_num: int) -> int:
        if not toks:
            raise CB80Error("IF", "Missing target label", line_num)
        return self._resolve_label_name(str(toks[0].value), module, line_num)

    @staticmethod
    def _find_matching_wend(lines: list[LogicalLine], start_pc: int) -> int:
        depth = 0
        for i in range(start_pc, len(lines)):
            st = lines[i].stmt_tokens
            if not st or st[0].kind != "IDENT":
                continue
            if st[0].value == "WHILE":
                depth += 1
            elif st[0].value == "WEND":
                depth -= 1
                if depth == 0:
                    return i
        raise CB80Error("IF", "WHILE without matching WEND", lines[start_pc].phys_line)

    def _exec_dim(self, toks: list[Tok], module: CB80Module, line_num: int) -> None:
        i = 0
        n = len(toks)
        while i < n:
            if toks[i].kind == "COMMA":
                i += 1
                continue
            name = toks[i].value
            i += 1
            if i >= n or toks[i].kind != "LPAREN":
                raise CB80Error("IF", f"DIM {name} requires dimensions", line_num)
            i += 1
            dim_start = i
            depth = 1
            while i < n and depth > 0:
                if toks[i].kind == "LPAREN":
                    depth += 1
                elif toks[i].kind == "RPAREN":
                    depth -= 1
                i += 1
            dim_toks = toks[dim_start : i - 1]
            extents = tuple(CB80Int(self._eval_expr(p, module, line_num)).value for p in self._split_commas(dim_toks))
            if len(extents) > CB80_MAX_ARRAY_DIMS:
                raise CB80Error("SB", f"Array {name} exceeds {CB80_MAX_ARRAY_DIMS} dimensions", line_num)
            if any(e < 0 for e in extents):
                raise CB80Error("SB", f"Negative DIM extent for {name}", line_num)
            if extents == (0,):
                self.arrays.pop(name, None)
            else:
                self.arrays[name] = (extents, {})

    def _exec_for(self, toks: list[Tok], module: CB80Module, body_pc: int, line_num: int) -> _ForFrame:
        if len(toks) < 5 or toks[0].kind != "IDENT" or toks[1].value != "=":
            raise CB80Error("IF", "Malformed FOR statement", line_num)
        var_name = toks[0].value
        to_i = self._find_kw(toks, "TO", line_num)
        step_i: int | None = None
        for k in range(to_i + 1, len(toks)):
            if toks[k].kind == "IDENT" and toks[k].value == "STEP":
                step_i = k
                break
        start_v = CB80Real(self._eval_expr(toks[2:to_i], module, line_num))
        if step_i is not None:
            end_v = CB80Real(self._eval_expr(toks[to_i + 1 : step_i], module, line_num))
            step_v = CB80Real(self._eval_expr(toks[step_i + 1 :], module, line_num))
        else:
            end_v = CB80Real(self._eval_expr(toks[to_i + 1 :], module, line_num))
            step_v = CB80Real(1)
        self._set_var(var_name, start_v, module)
        return _ForFrame(var_name=var_name, end_val=end_v, step_val=step_v, loop_pc=body_pc)

    def _exec_if(
        self,
        toks: list[Tok],
        module: CB80Module,
        pc: int,
        line_num: int,
        gosub_stack: list[int],
    ) -> tuple[int | None, str | None]:
        then_i = self._find_kw(toks, "THEN", line_num)
        cond_val = self._eval_expr(toks[:then_i], module, line_num)
        rest = toks[then_i + 1 :]
        else_i: int | None = None
        depth = 0
        for idx, tk in enumerate(rest):
            if tk.kind == "LPAREN":
                depth += 1
            elif tk.kind == "RPAREN":
                depth = max(0, depth - 1)
            elif depth == 0 and tk.kind == "IDENT" and tk.value == "ELSE":
                else_i = idx
                break
        branch = rest[:else_i] if self._is_truthy(cond_val) else (rest[else_i + 1 :] if else_i is not None else [])
        if not branch:
            return None, None
        if len(branch) == 1 and (branch[0].kind == "NUMBER" or branch[0].value in module.labels):
            return self._resolve_label_name(str(branch[0].value), module, line_num), None
        # Execute inline branch statement(s)
        for sub in _split_top_level_colons(branch):
            h = sub[0].value if sub[0].kind == "IDENT" else ""
            if h == "GOTO":
                return self._resolve_label(sub[1:], module, line_num), None
            if h == "GOSUB":
                gosub_stack.append(pc + 1)
                return self._resolve_label(sub[1:], module, line_num), None
            if h == "CHAIN":
                return None, str(self._eval_expr(sub[1:], module, line_num))
            if h == "PRINT":
                self._exec_print(sub[1:], module, line_num)
            elif h in ("OPEN", "CREATE"):
                self._exec_open_create(h == "CREATE", sub[1:], module, line_num)
            elif h in ("GRAPHIC", "SET", "ASK", "MAT", "PLOT", "CLEAR"):
                self._exec_gsx_stmt(sub, module, line_num)
            else:
                self._exec_assignment(sub[1:] if h == "LET" else sub, module, line_num)
        return None, None

    def _exec_on_branch(
        self,
        toks: list[Tok],
        module: CB80Module,
        gosub_stack: list[int],
        pc: int,
        line_num: int,
    ) -> int:
        kw_idx = -1
        is_gosub = False
        for i, tk in enumerate(toks):
            if tk.kind == "IDENT" and tk.value in ("GOTO", "GOSUB"):
                kw_idx = i
                is_gosub = tk.value == "GOSUB"
                break
        if kw_idx < 1:
            raise CB80Error("IF", "ON requires GOTO or GOSUB", line_num)
        sel = CB80Int(self._eval_expr(toks[:kw_idx], module, line_num)).value
        targets = [p[0] for p in self._split_commas(toks[kw_idx + 1 :]) if p]
        if 1 <= sel <= len(targets):
            if is_gosub:
                gosub_stack.append(pc + 1)
            return self._resolve_label_name(str(targets[sel - 1].value), module, line_num)
        return pc + 1

    def _exec_assignment(self, toks: list[Tok], module: CB80Module, line_num: int) -> None:
        if not toks or toks[0].kind != "IDENT":
            raise CB80Error("IF", "Invalid assignment target", line_num)
        name = toks[0].value
        if len(toks) >= 2 and toks[1].kind == "LPAREN":
            # Array element assignment: ARR(i, j) = expr
            depth = 1
            i = 2
            while i < len(toks) and depth > 0:
                if toks[i].kind == "LPAREN":
                    depth += 1
                elif toks[i].kind == "RPAREN":
                    depth -= 1
                i += 1
            if i >= len(toks) or toks[i].value != "=":
                raise CB80Error("IF", f"Missing '=' in array assignment to {name}", line_num)
            idxs = tuple(CB80Int(self._eval_expr(p, module, line_num)).value for p in self._split_commas(toks[2 : i - 1]))
            val = self._coerce_for_var(name, self._eval_expr(toks[i + 1 :], module, line_num), module)
            if name not in self.arrays:
                self.arrays[name] = (tuple(max(10, x) for x in idxs), {})
            extents, store = self.arrays[name]
            if len(idxs) != len(extents) or any(x < 0 or x > e for x, e in zip(idxs, extents)):
                raise CB80Error("SB", f"Subscript {idxs} out of bounds for {name}{extents}", line_num)
            store[idxs] = val
            return
        if len(toks) < 3 or toks[1].value != "=":
            raise CB80Error("IF", f"Expected '=' after {name}", line_num)
        val = self._eval_expr(toks[2:], module, line_num)
        self._set_var(name, val, module)

    def _exec_print(self, toks: list[Tok], module: CB80Module, line_num: int) -> None:
        if not toks:
            self._emit_print("", newline=True)
            return

        # File PRINT #ch[, rec]; expr...
        if toks[0].kind == "HASH":
            self._exec_file_print(toks[1:], module, line_num)
            return

        # PRINT USING mask; expr, expr...
        if toks[0].kind == "IDENT" and toks[0].value == "USING":
            semi_i = next((i for i, t in enumerate(toks) if t.kind == "SEMI"), -1)
            if semi_i == -1:
                raise CB80Error("IF", "PRINT USING requires ';' after format string", line_num)
            mask = str(self._eval_expr(toks[1:semi_i], module, line_num))
            arg_toks = toks[semi_i + 1 :]
            trailing_semi = bool(arg_toks and arg_toks[-1].kind == "SEMI")
            if trailing_semi:
                arg_toks = arg_toks[:-1]
            vals = [self._eval_expr(p, module, line_num) for p in self._split_print_args(arg_toks)]
            self._emit_print(format_print_using(mask, vals), newline=not trailing_semi)
            return

        # Standard console PRINT
        trailing_sep = False
        cur: list[Tok] = []
        depth = 0
        for idx, tk in enumerate(toks):
            if tk.kind == "LPAREN":
                depth += 1
                cur.append(tk)
            elif tk.kind == "RPAREN":
                depth = max(0, depth - 1)
                cur.append(tk)
            elif depth == 0 and tk.kind in ("SEMI", "COMMA"):
                if cur:
                    self._emit_print(self._format_print_item(self._eval_expr(cur, module, line_num)), newline=False)
                    cur = []
                if tk.kind == "COMMA":
                    col = len(self._line_buf)
                    pad = 14 - (col % 14)
                    self._emit_print(" " * pad, newline=False)
                trailing_sep = idx == len(toks) - 1
            else:
                cur.append(tk)
        if cur:
            self._emit_print(self._format_print_item(self._eval_expr(cur, module, line_num)), newline=False)
            trailing_sep = False
        if not trailing_sep:
            self._emit_print("", newline=True)

    @staticmethod
    def _split_print_args(toks: list[Tok]) -> list[list[Tok]]:
        parts: list[list[Tok]] = []
        cur: list[Tok] = []
        depth = 0
        for tk in toks:
            if tk.kind == "LPAREN":
                depth += 1
                cur.append(tk)
            elif tk.kind == "RPAREN":
                depth = max(0, depth - 1)
                cur.append(tk)
            elif depth == 0 and tk.kind in ("COMMA", "SEMI"):
                if cur:
                    parts.append(cur)
                    cur = []
            else:
                cur.append(tk)
        if cur:
            parts.append(cur)
        return parts

    @staticmethod
    def _format_print_item(val: Any) -> str:
        if isinstance(val, CB80Real):
            return val.format_cb80()
        return str(val)

    def _exec_file_print(self, toks: list[Tok], module: CB80Module, line_num: int) -> None:
        # #ch[, rec]; expr, expr...
        semi_i = next((i for i, t in enumerate(toks) if t.kind == "SEMI"), -1)
        if semi_i == -1:
            raise CB80Error("IF", "PRINT # requires ';' before field list", line_num)
        hdr = self._split_commas(toks[:semi_i])
        ch = CB80Int(self._eval_expr(hdr[0], module, line_num)).value
        rec_no = CB80Int(self._eval_expr(hdr[1], module, line_num)).value if len(hdr) >= 2 else None
        rest = toks[semi_i + 1 :]
        if rest and rest[0].kind == "IDENT" and rest[0].value == "USING":
            s2 = next((i for i, t in enumerate(rest) if t.kind == "SEMI"), -1)
            mask = str(self._eval_expr(rest[1:s2], module, line_num))
            vals = [self._eval_expr(p, module, line_num) for p in self._split_print_args(rest[s2 + 1 :])]
            self.files.write_record(ch, rec_no, [format_print_using(mask, vals)], line_num)
        else:
            vals = [self._eval_expr(p, module, line_num) for p in self._split_print_args(rest)]
            self.files.write_record(ch, rec_no, vals, line_num)

    def _exec_file_read(self, toks: list[Tok], module: CB80Module, line_num: int) -> str | None:
        semi_i = next((i for i, t in enumerate(toks) if t.kind == "SEMI"), -1)
        if semi_i == -1:
            raise CB80Error("IF", "READ # requires ';' before variable list", line_num)
        hdr = self._split_commas(toks[:semi_i])
        ch = CB80Int(self._eval_expr(hdr[0], module, line_num)).value
        rec_no = CB80Int(self._eval_expr(hdr[1], module, line_num)).value if len(hdr) >= 2 else None
        fields, eof_lbl = self.files.read_record(ch, rec_no, line_num)
        if eof_lbl is not None:
            return eof_lbl
        assert fields is not None
        vars_list = self._split_commas(toks[semi_i + 1 :])
        for idx, vtoks in enumerate(vars_list):
            raw_field = fields[idx] if idx < len(fields) else ""
            vname = vtoks[0].value
            t = module.declarations.get(vname, _var_default_type(vname))
            val: Any = raw_field if t == "STRING" else (CB80Int(Decimal(raw_field or "0")).value if t == "INTEGER" else CB80Real(raw_field or "0"))
            self._set_var(vname, val, module)
        return None

    def _exec_data_read(self, toks: list[Tok], module: CB80Module, data_idx: int, line_num: int) -> int:
        for vtoks in self._split_commas(toks):
            if data_idx >= len(module.data_pool):
                raise CB80Error("RE", "READ past end of DATA constants", line_num)
            raw_val = module.data_pool[data_idx]
            data_idx += 1
            vname = vtoks[0].value
            self._set_var(vname, raw_val, module)
        return data_idx

    def _exec_input(self, toks: list[Tok], module: CB80Module, line_num: int) -> None:
        semi_i = next((i for i, t in enumerate(toks) if t.kind == "SEMI"), -1)
        if semi_i != -1:
            prompt = str(self._eval_expr(toks[:semi_i], module, line_num))
            self._emit_print(prompt, newline=False)
            var_toks = toks[semi_i + 1 :]
        else:
            var_toks = toks
        for vt in self._split_commas(var_toks):
            vname = vt[0].value
            raw = self.inputs[self._input_idx] if self._input_idx < len(self.inputs) else "0"
            self._input_idx += 1
            t = module.declarations.get(vname, _var_default_type(vname))
            val: Any = raw if t == "STRING" else (CB80Int(Decimal(raw or "0")).value if t == "INTEGER" else CB80Real(raw or "0"))
            self._set_var(vname, val, module)

    def _exec_open_create(self, create: bool, toks: list[Tok], module: CB80Module, line_num: int) -> None:
        # OPEN/CREATE <name> [RECL r] AS <ch> [BUFF b] [RECS n] [LOCKED|UNLOCKED|READONLY]
        kw_positions: list[tuple[int, str]] = []
        depth = 0
        for i, tk in enumerate(toks):
            if tk.kind == "LPAREN":
                depth += 1
            elif tk.kind == "RPAREN":
                depth = max(0, depth - 1)
            elif depth == 0 and tk.kind == "IDENT" and tk.value in ("RECL", "AS", "BUFF", "RECS", "LOCKED", "UNLOCKED", "READONLY"):
                kw_positions.append((i, tk.value))
        if not kw_positions:
            raise CB80Error("IF", "OPEN/CREATE requires AS <channel>", line_num)
        fname = str(self._eval_expr(toks[: kw_positions[0][0]], module, line_num))
        recl = 128
        buff = 1
        channel: int | None = None
        mode = "LOCKED"
        for idx, (pos, kw) in enumerate(kw_positions):
            end = kw_positions[idx + 1][0] if idx + 1 < len(kw_positions) else len(toks)
            clause = toks[pos + 1 : end]
            if kw == "RECL":
                recl = CB80Int(self._eval_expr(clause, module, line_num)).value
            elif kw == "AS":
                channel = CB80Int(self._eval_expr(clause, module, line_num)).value
            elif kw == "BUFF":
                buff = CB80Int(self._eval_expr(clause, module, line_num)).value
            elif kw in ("LOCKED", "UNLOCKED", "READONLY"):
                mode = kw
        if channel is None:
            raise CB80Error("IF", "OPEN/CREATE missing AS <channel>", line_num)
        self.files.open_or_create(
            create=create,
            filename=fname,
            channel=channel,
            recl=recl,
            buff=buff,
            mode=mode,
            line_num=line_num,
        )

    def _exec_lock_unlock(self, lock: bool, toks: list[Tok], module: CB80Module, line_num: int) -> None:
        rest = toks[1:] if toks and toks[0].kind == "HASH" else toks
        parts = self._split_commas(rest)
        if len(parts) < 2:
            raise CB80Error("IF", "LOCK/UNLOCK requires #ch, record_no", line_num)
        ch = CB80Int(self._eval_expr(parts[0], module, line_num)).value
        rec = CB80Int(self._eval_expr(parts[1], module, line_num)).value
        if lock:
            self.files.lock_rec(ch, rec, line_num=line_num)
        else:
            self.files.unlock_rec(ch, rec, line_num=line_num)

    # ---- GSX Graphics Statements (24 Table 1-1 Constructs) ----

    def _read_point_arrays(self, x_arr: str, y_arr: str, count: int, line_num: int) -> list[tuple[float, float]]:
        if x_arr not in self.arrays or y_arr not in self.arrays:
            raise CB80Error("SB", f"MAT graphics array not dimensioned: {x_arr}, {y_arr}", line_num)
        _, xs = self.arrays[x_arr]
        _, ys = self.arrays[y_arr]
        pts: list[tuple[float, float]] = []
        for k in range(1, count + 1):
            xv = xs.get((k,), 0)
            yv = ys.get((k,), 0)
            pts.append((float(CB80Real(xv).value), float(CB80Real(yv).value)))
        return pts

    def _exec_gsx_stmt(self, toks: list[Tok], module: CB80Module, line_num: int) -> None:
        head = toks[0].value
        if head == "CLEAR":
            self.gsx.clear()
            return
        if head == "PLOT":
            parts = self._split_commas(toks[1:])
            x = float(CB80Real(self._eval_expr(parts[0], module, line_num)).value)
            y = float(CB80Real(self._eval_expr(parts[1], module, line_num)).value)
            self.gsx.plot(x, y)
            return
        if head == "GRAPHIC":
            sub = toks[1].value if len(toks) > 1 else ""
            if sub == "OPEN":
                dev = CB80Int(self._eval_expr(toks[2:], module, line_num)).value if len(toks) > 2 else 1
                self.gsx.graphic_open(dev)
                return
            if sub == "CLOSE":
                self.gsx.graphic_close()
                return
            if sub == "PRINT":
                text = str(self._eval_expr(toks[2:], module, line_num))
                self.gsx.graphic_print(text)
                return
            if sub == "INPUT":
                parts = self._split_commas(toks[2:])
                x, y, key = self.gsx.graphic_input()
                if len(parts) >= 2:
                    self._set_var(parts[0][0].value, CB80Real(x), module)
                    self._set_var(parts[1][0].value, CB80Real(y), module)
                if len(parts) >= 3:
                    self._set_var(parts[2][0].value, key, module)
                return
            raise CB80Error("IF", f"Unknown GRAPHIC subcommand: {sub}", line_num)

        if head == "MAT":
            sub = toks[1].value if len(toks) > 1 else ""
            parts = self._split_commas(toks[2:])
            x_arr = parts[0][0].value
            y_arr = parts[1][0].value
            cnt = CB80Int(self._eval_expr(parts[2], module, line_num)).value if len(parts) >= 3 else self.arrays[x_arr][0][0]
            pts = self._read_point_arrays(x_arr, y_arr, cnt, line_num)
            if sub == "PLOT":
                self.gsx.mat_plot(pts)
            elif sub == "FILL":
                self.gsx.mat_fill(pts)
            elif sub == "MARKER":
                self.gsx.mat_marker(pts)
            else:
                raise CB80Error("IF", f"Unknown MAT graphics command: {sub}", line_num)
            return

        if head == "SET":
            self._exec_gsx_set(toks[1:], module, line_num)
            return
        if head == "ASK":
            self._exec_gsx_ask(toks[1:], module, line_num)
            return
        raise CB80Error("IF", f"Unhandled GSX statement: {head}", line_num)

    def _exec_gsx_set(self, toks: list[Tok], module: CB80Module, line_num: int) -> None:
        w0 = toks[0].value
        w1 = toks[1].value if len(toks) > 1 and toks[1].kind == "IDENT" else ""

        def _num(ts: list[Tok]) -> float:
            return float(CB80Real(self._eval_expr(ts, module, line_num)).value)

        def _flag(ts: list[Tok]) -> int:
            if len(ts) == 1 and ts[0].kind == "IDENT" and ts[0].value in ("ON", "OFF"):
                return 1 if ts[0].value == "ON" else 0
            return CB80Int(self._eval_expr(ts, module, line_num)).value

        if w0 == "CLIP":
            self.gsx.set_clip(_flag(toks[1:]))
        elif w0 == "BEAM":
            self.gsx.set_beam(_flag(toks[1:]))
        elif w0 == "POSITION":
            p = self._split_commas(toks[1:])
            self.gsx.set_position(_num(p[0]), _num(p[1]))
        elif w0 == "BOUNDS":
            p = self._split_commas(toks[1:])
            self.gsx.set_bounds(_num(p[0]), _num(p[1]), _num(p[2]), _num(p[3]))
        elif w0 == "VIEWPORT":
            p = self._split_commas(toks[1:])
            self.gsx.set_viewport(_num(p[0]), _num(p[1]), _num(p[2]), _num(p[3]))
        elif w0 == "WINDOW":
            p = self._split_commas(toks[1:])
            self.gsx.set_window(_num(p[0]), _num(p[1]), _num(p[2]), _num(p[3]))
        elif w0 == "COLOR":
            self.gsx.set_color(CB80Int(self._eval_expr(toks[1:], module, line_num)).value)
        elif w0 == "JUSTIFY":
            p = self._split_commas(toks[1:])
            self.gsx.set_justify(
                CB80Int(self._eval_expr(p[0], module, line_num)).value,
                CB80Int(self._eval_expr(p[1], module, line_num)).value,
            )
        elif w0 == "LINE" and w1 == "STYLE":
            self.gsx.set_line_style(CB80Int(self._eval_expr(toks[2:], module, line_num)).value)
        elif w0 == "MARKER" and w1 == "TYPE":
            self.gsx.set_marker_type(CB80Int(self._eval_expr(toks[2:], module, line_num)).value)
        elif w0 == "MARKER" and w1 == "HEIGHT":
            self.gsx.set_marker_height(_num(toks[2:]))
        elif w0 == "CHARACTER" and w1 == "HEIGHT":
            self.gsx.set_char_height(_num(toks[2:]))
        elif w0 == "TEXT" and w1 == "ANGLE":
            self.gsx.set_text_angle(_num(toks[2:]))
        else:
            raise CB80Error("IF", f"Unknown SET graphics option: {w0} {w1}", line_num)

    def _exec_gsx_ask(self, toks: list[Tok], module: CB80Module, line_num: int) -> None:
        w0 = toks[0].value
        w1 = toks[1].value if len(toks) > 1 and toks[1].kind == "IDENT" else ""

        def _assign_vars(vtoks: list[Tok], vals: Sequence[Any]) -> None:
            for p, v in zip(self._split_commas(vtoks), vals):
                self._set_var(p[0].value, v, module)

        if w0 == "CLIP":
            _assign_vars(toks[1:], [self.gsx.ask_clip()])
        elif w0 == "BEAM":
            _assign_vars(toks[1:], [self.gsx.ask_beam()])
        elif w0 == "POSITION":
            _assign_vars(toks[1:], [CB80Real(v) for v in self.gsx.ask_position()])
        elif w0 == "DEVICE":
            d, ax, ay = self.gsx.ask_device()
            _assign_vars(toks[1:], [d, CB80Real(ax), CB80Real(ay)])
        elif w0 == "BOUNDS":
            _assign_vars(toks[1:], [CB80Real(v) for v in self.gsx.ask_bounds()])
        elif w0 == "VIEWPORT":
            _assign_vars(toks[1:], [CB80Real(v) for v in self.gsx.ask_viewport()])
        elif w0 == "WINDOW":
            _assign_vars(toks[1:], [CB80Real(v) for v in self.gsx.ask_window()])
        elif w0 == "COLOR" and w1 == "COUNT":
            _assign_vars(toks[2:], [self.gsx.ask_color_count()])
        elif w0 == "COLOR":
            _assign_vars(toks[1:], [self.gsx.ask_color()])
        elif w0 == "STYLE" and w1 == "COUNT":
            _assign_vars(toks[2:], [self.gsx.ask_style_count()])
        elif w0 == "LINE" and w1 == "STYLE":
            _assign_vars(toks[2:], [self.gsx.ask_line_style()])
        elif w0 == "MARKER" and w1 == "HEIGHT":
            _assign_vars(toks[2:], [CB80Real(self.gsx.ask_marker_height())])
        elif w0 == "CHARACTER" and w1 == "HEIGHT":
            _assign_vars(toks[2:], [CB80Real(self.gsx.ask_char_height())])
        elif w0 == "TEXT" and w1 == "ANGLE":
            _assign_vars(toks[2:], [CB80Real(self.gsx.ask_text_angle())])
        elif w0 == "JUSTIFY":
            _assign_vars(toks[1:], list(self.gsx.ask_justify()))
        else:
            raise CB80Error("IF", f"Unknown ASK graphics option: {w0} {w1}", line_num)

    # ---- Recursive-Descent Expression Evaluator ----

    @staticmethod
    def _is_truthy(val: Any) -> bool:
        if isinstance(val, CB80Real):
            return not val.is_zero()
        if isinstance(val, str):
            return len(val) > 0
        return int(val) != 0

    def _eval_expr(self, toks: list[Tok], module: CB80Module, line_num: int) -> Any:
        if not toks:
            raise CB80Error("IF", "Empty expression", line_num)
        pos = [0]
        res = self._parse_or(toks, pos, module, line_num)
        if pos[0] != len(toks):
            raise CB80Error("IF", f"Unexpected token {toks[pos[0]].raw!r} in expression", line_num)
        return res

    def _parse_or(self, toks: list[Tok], pos: list[int], module: CB80Module, ln: int) -> Any:
        left = self._parse_and(toks, pos, module, ln)
        while pos[0] < len(toks) and toks[pos[0]].kind == "IDENT" and toks[pos[0]].value in ("OR", "XOR"):
            op = toks[pos[0]].value
            pos[0] += 1
            right = self._parse_and(toks, pos, module, ln)
            li = CB80Int(left).value
            ri = CB80Int(right).value
            left = (li | ri) if op == "OR" else (li ^ ri)
        return left

    def _parse_and(self, toks: list[Tok], pos: list[int], module: CB80Module, ln: int) -> Any:
        left = self._parse_not(toks, pos, module, ln)
        while pos[0] < len(toks) and toks[pos[0]].kind == "IDENT" and toks[pos[0]].value == "AND":
            pos[0] += 1
            right = self._parse_not(toks, pos, module, ln)
            left = CB80Int(left).value & CB80Int(right).value
        return left

    def _parse_not(self, toks: list[Tok], pos: list[int], module: CB80Module, ln: int) -> Any:
        if pos[0] < len(toks) and toks[pos[0]].kind == "IDENT" and toks[pos[0]].value == "NOT":
            pos[0] += 1
            v = self._parse_not(toks, pos, module, ln)
            return ~CB80Int(v).value
        return self._parse_rel(toks, pos, module, ln)

    def _parse_rel(self, toks: list[Tok], pos: list[int], module: CB80Module, ln: int) -> Any:
        left = self._parse_add(toks, pos, module, ln)
        rel_map = {"=": "=", "EQ": "=", "<>": "<>", "NE": "<>", "<": "<", "LT": "<", "<=": "<=", "LE": "<=", ">": ">", "GT": ">", ">=": ">=", "GE": ">="}
        if pos[0] < len(toks) and toks[pos[0]].value in rel_map:
            op = rel_map[toks[pos[0]].value]
            pos[0] += 1
            right = self._parse_add(toks, pos, module, ln)
            if isinstance(left, str) or isinstance(right, str):
                ls, rs = str(left), str(right)
                ok = {"=": ls == rs, "<>": ls != rs, "<": ls < rs, "<=": ls <= rs, ">": ls > rs, ">=": ls >= rs}[op]
            else:
                lr, rr = CB80Real(left), CB80Real(right)
                ok = {"=": lr == rr, "<>": lr != rr, "<": lr < rr, "<=": lr <= rr, ">": lr > rr, ">=": lr >= rr}[op]
            return -1 if ok else 0
        return left

    def _parse_add(self, toks: list[Tok], pos: list[int], module: CB80Module, ln: int) -> Any:
        left = self._parse_mul(toks, pos, module, ln)
        while pos[0] < len(toks) and toks[pos[0]].kind == "OP" and toks[pos[0]].value in ("+", "-"):
            op = toks[pos[0]].value
            pos[0] += 1
            right = self._parse_mul(toks, pos, module, ln)
            if op == "+" and isinstance(left, str) and isinstance(right, str):
                left = left + right
            elif isinstance(left, int) and isinstance(right, int):
                res = left + right if op == "+" else left - right
                left = res if -32768 <= res <= 32767 else (CB80Real(left) + CB80Real(right) if op == "+" else CB80Real(left) - CB80Real(right))
            else:
                left = CB80Real(left) + CB80Real(right) if op == "+" else CB80Real(left) - CB80Real(right)
        return left

    def _parse_mul(self, toks: list[Tok], pos: list[int], module: CB80Module, ln: int) -> Any:
        left = self._parse_pow(toks, pos, module, ln)
        while pos[0] < len(toks) and (
            (toks[pos[0]].kind == "OP" and toks[pos[0]].value in ("*", "/"))
            or (toks[pos[0]].kind == "IDENT" and toks[pos[0]].value == "MOD")
        ):
            op = toks[pos[0]].value
            pos[0] += 1
            right = self._parse_pow(toks, pos, module, ln)
            if op == "*":
                left = CB80Real(left) * CB80Real(right)
            elif op == "/":
                left = CB80Real(left) / CB80Real(right)
            else:
                ri = CB80Int(right).value
                if ri == 0:
                    raise CB80Error("DZ", line_num=ln)
                left = CB80Int(left).value % ri
        return left

    def _parse_pow(self, toks: list[Tok], pos: list[int], module: CB80Module, ln: int) -> Any:
        base = self._parse_unary(toks, pos, module, ln)
        if pos[0] < len(toks) and toks[pos[0]].kind == "OP" and toks[pos[0]].value == "^":
            pos[0] += 1
            exp = self._parse_pow(toks, pos, module, ln)
            return CB80Real(base) ** CB80Real(exp)
        return base

    def _parse_unary(self, toks: list[Tok], pos: list[int], module: CB80Module, ln: int) -> Any:
        if pos[0] < len(toks) and toks[pos[0]].kind == "OP" and toks[pos[0]].value in ("+", "-"):
            op = toks[pos[0]].value
            pos[0] += 1
            val = self._parse_unary(toks, pos, module, ln)
            if op == "-":
                return -val if isinstance(val, int) else -CB80Real(val)
            return val
        return self._parse_primary(toks, pos, module, ln)

    def _parse_primary(self, toks: list[Tok], pos: list[int], module: CB80Module, ln: int) -> Any:
        if pos[0] >= len(toks):
            raise CB80Error("IF", "Unexpected end of expression", ln)
        tk = toks[pos[0]]
        if tk.kind == "NUMBER":
            pos[0] += 1
            return tk.value
        if tk.kind == "STRING":
            pos[0] += 1
            return tk.value
        if tk.kind == "LPAREN":
            pos[0] += 1
            v = self._parse_or(toks, pos, module, ln)
            if pos[0] >= len(toks) or toks[pos[0]].kind != "RPAREN":
                raise CB80Error("IF", "Unclosed '('", ln)
            pos[0] += 1
            return v
        if tk.kind == "IDENT":
            name = tk.value
            pos[0] += 1
            # Zero-arg predefined functions
            if name in ("RND", "FRE", "MFRE", "ERR", "ERRL", "COMMAND$", "CONSTAT%", "CONCHAR%", "INKEY", "POS"):
                if pos[0] < len(toks) and toks[pos[0]].kind == "LPAREN":
                    args = self._parse_arg_list(toks, pos, module, ln)
                    return self._call_builtin(name, args, module, ln)
                return self._call_builtin(name, [], module, ln)

            if pos[0] < len(toks) and toks[pos[0]].kind == "LPAREN":
                # Array element or function call
                if name in self.arrays:
                    args = self._parse_arg_list(toks, pos, module, ln)
                    idxs = tuple(CB80Int(a).value for a in args)
                    extents, store = self.arrays[name]
                    if len(idxs) != len(extents) or any(x < 0 or x > e for x, e in zip(idxs, extents)):
                        raise CB80Error("SB", f"Subscript {idxs} out of bounds for {name}", ln)
                    return store.get(idxs, self._default_val(name, module))
                args = self._parse_arg_list(toks, pos, module, ln)
                if name in module.user_funcs:
                    return self._call_user_func(module.user_funcs[name], args, module, ln)
                return self._call_builtin(name, args, module, ln)

            if name in module.user_funcs:
                return self._call_user_func(module.user_funcs[name], [], module, ln)
            return self._get_var(name, module)
        raise CB80Error("IF", f"Unexpected token {tk.raw!r}", ln)

    def _parse_arg_list(self, toks: list[Tok], pos: list[int], module: CB80Module, ln: int) -> list[Any]:
        pos[0] += 1  # consume '('
        args: list[Any] = []
        if pos[0] < len(toks) and toks[pos[0]].kind == "RPAREN":
            pos[0] += 1
            return args
        while True:
            args.append(self._parse_or(toks, pos, module, ln))
            if pos[0] < len(toks) and toks[pos[0]].kind == "COMMA":
                pos[0] += 1
                continue
            if pos[0] < len(toks) and toks[pos[0]].kind == "RPAREN":
                pos[0] += 1
                break
            raise CB80Error("IF", "Expected ',' or ')' in argument list", ln)
        return args

    def _call_user_func(self, fdef: UserFuncDef, args: list[Any], module: CB80Module, ln: int) -> Any:
        if len(args) != len(fdef.params):
            raise CB80Error("IF", f"{fdef.name} expects {len(fdef.params)} args, got {len(args)}", ln)
        if fdef.single_line_expr is not None:
            saved = {p: self.vars[p] for p in fdef.params if p in self.vars}
            for p, a in zip(fdef.params, args):
                self._set_var(p, a, module)
            try:
                res = self._eval_expr(fdef.single_line_expr, module, ln)
            finally:
                for p in fdef.params:
                    if p in saved:
                        self.vars[p] = saved[p]
                    else:
                        self.vars.pop(p, None)
            return self._coerce_for_var(fdef.name, res, module)
        return self._exec_multiline_func(fdef, args, module, ln)

    def _call_builtin(self, name: str, args: list[Any], module: CB80Module, ln: int) -> Any:
        def _f(idx: int) -> float:
            return float(CB80Real(args[idx]).value)

        if name == "ABS":
            return abs(CB80Real(args[0]))
        if name == "ATN":
            return CB80Real(math.atan(_f(0)))
        if name == "COS":
            return CB80Real(math.cos(_f(0)))
        if name == "EXP":
            return CB80Real(math.exp(_f(0)))
        if name == "FLOAT":
            return CB80Real(args[0])
        if name == "INT":
            return CB80Real(math.floor(_f(0)))
        if name == "INT%":
            return CB80Int(math.trunc(_f(0))).value
        if name == "LOG":
            v = _f(0)
            if v <= 0.0:
                raise CB80Error("LN", line_num=ln)
            return CB80Real(math.log(v))
        if name == "MOD":
            d = CB80Int(args[1]).value
            if d == 0:
                raise CB80Error("DZ", line_num=ln)
            return CB80Int(args[0]).value % d
        if name == "SGN":
            r = CB80Real(args[0]).value
            return 1 if r > 0 else (-1 if r < 0 else 0)
        if name == "SIN":
            return CB80Real(math.sin(_f(0)))
        if name == "SQR":
            v = _f(0)
            if v < 0.0:
                raise CB80Error("NE", "SQR of negative number", ln)
            return CB80Real(math.sqrt(v))
        if name == "TAN":
            return CB80Real(math.tan(_f(0)))
        if name == "RND":
            return CB80Real(self.rng.random())
        if name == "ASC":
            s = str(args[0])
            if not s:
                raise CB80Error("AC", line_num=ln)
            return ord(s[0])
        if name == "CHR$":
            return chr(CB80Int(args[0]).value & 0xFF)
        if name == "LEFT$":
            return str(args[0])[: max(0, CB80Int(args[1]).value)]
        if name == "RIGHT$":
            k = max(0, CB80Int(args[1]).value)
            return str(args[0])[-k:] if k > 0 else ""
        if name == "MID$":
            s = str(args[0])
            start = max(1, CB80Int(args[1]).value) - 1
            if len(args) >= 3:
                return s[start : start + max(0, CB80Int(args[2]).value)]
            return s[start:]
        if name == "LEN":
            return len(str(args[0]))
        if name == "STR$":
            return self._format_print_item(args[0])
        if name == "VAL":
            s = str(args[0]).strip()
            return CB80Real(s or "0")
        if name == "UCASE$":
            return str(args[0]).upper()
        if name == "MATCH":
            pat = str(args[0])
            src = str(args[1])
            start = CB80Int(args[2]).value
            if start <= 0:
                raise CB80Error("MP", line_num=ln)
            pos = src.find(pat, start - 1)
            return pos + 1 if pos != -1 else 0
        if name == "TAB":
            col = max(1, CB80Int(args[0]).value) - 1
            cur = len(self._line_buf)
            return " " * max(0, col - cur)
        if name == "POS":
            return len(self._line_buf) + 1
        if name == "FRE":
            return self.heap.ifre()
        if name == "MFRE":
            return self.heap.mfre()
        if name == "SIZE":
            return self.files.size_blocks(str(args[0]), ln)
        if name == "RENAME":
            return self.files.rename(str(args[0]), str(args[1]), ln)
        if name == "COMMAND$":
            return self.command_tail
        if name == "ERR":
            return self.last_err
        if name == "ERRL":
            return self.last_errl
        if name == "SADD":
            # Return DSA address for string variable or temp allocation
            s = str(args[0])
            return self.heap.alloc_string(s, owned=True)
        if name == "VARPTR":
            return 0x2000 + (abs(hash(str(args[0]))) % 0x1000)
        if name in ("CONSTAT%", "CONCHAR%", "INKEY"):
            return 0
        raise CB80Error("IF", f"Unknown function: {name}", ln)


def run_cb80_source(
    source: str,
    *,
    name: str = "MAIN",
    mode: str = "cb80",
    toggles: Sequence[str] = ("N",),
    inputs: Sequence[str] = (),
    include_map: Mapping[str, str] | None = None,
    overlays: Mapping[str, str] | None = None,
    gsx_inputs: Sequence[GSXInputEvent | tuple[float, float, int]] = (),
    max_steps: int = CB80_DEFAULT_MAX_STEPS,
) -> tuple[dict[str, Any], CB80VirtualMachine]:
    """Convenience entrypoint: compile and execute CB-80/CBASIC source cleanly."""
    comp = CB80Compiler(toggles=toggles, include_map=include_map)
    root_mod = comp.compile(source, name=name)
    compiled_overlays: dict[str, CB80Module] = {}
    for ov_name, ov_src in (overlays or {}).items():
        compiled_overlays[ov_name.upper()] = comp.compile(ov_src, name=ov_name)
    vm = CB80VirtualMachine(
        mode=mode,
        max_steps=max_steps,
        inputs=inputs,
        gsx_inputs=gsx_inputs,
        overlays=compiled_overlays,
    )
    res = vm.run(root_mod)
    res["module_info"] = root_mod.summary()
    return res, vm
