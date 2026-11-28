"""Spatial GEM Desktop, Apple Lisa Revivals, BeOS BFS & HyperCard Stack Engine."""

from __future__ import annotations

import ast
import copy
from dataclasses import dataclass, field
import fnmatch
import io
import json
import os
import pathlib
import re
import shutil
import tokenize
from typing import Any

from zoe_frontier_os.core.aes import AESKernel
from zoe_frontier_os.core.dri_os import AccessManagerISAM, DRIEnvironment, iff_encode
from zoe_frontier_os.core.fontware import FontManager


STATIONERY_PADS: dict[str, dict[str, Any]] = {
    "wordchart_pad": {
        "pad_name": "wordchart_pad",
        "app": "wordchart",
        "ext": ".wch",
        "default_title": "Untitled WordChart",
        "content": {"template": "title_bullets", "zones": {"title": "", "body": []}},
    },
    "draw_pad": {
        "pad_name": "draw_pad",
        "app": "draw_plus",
        "ext": ".gem",
        "default_title": "Untitled Drawing",
        "content": {"shapes": [], "layers": ["Layer 1"]},
    },
    "graph_pad": {
        "pad_name": "graph_pad",
        "app": "graph",
        "ext": ".grf",
        "default_title": "Untitled Graph",
        "content": {"chart_type": "bar", "headers": ["Label", "Value"], "rows": []},
    },
    "publisher_pad": {
        "pad_name": "publisher_pad",
        "app": "publisher",
        "ext": ".pub",
        "default_title": "Untitled Publication",
        "content": {"pages": [1], "frames": [], "styles": {}},
    },
    "studio_pad": {
        "pad_name": "studio_pad",
        "app": "studio",
        "ext": ".sidz",
        "default_title": "Untitled Studio Piece",
        "content": {"voices": 3, "patterns": []},
    },
    "science_pad": {
        "pad_name": "science_pad",
        "app": "petsc_studio",
        "ext": ".iff",
        "default_title": "Untitled Solver Notebook",
        "content": {"ksp": "cg", "pc": "jacobi", "rtol": 1e-8},
    },
    "note_pad": {
        "pad_name": "note_pad",
        "app": "desk_notes",
        "ext": ".txt",
        "default_title": "Untitled Note",
        "content": {"text": ""},
    },
}

DEFAULT_APP_BINDINGS: dict[str, dict[str, Any]] = {
    ".gem": {
        "ext": ".gem",
        "app_name": "draw_plus",
        "app_type": "GEM",
        "takes_params": False,
        "full_mem": False,
        "icon_type": "Vector",
    },
    ".img": {
        "ext": ".img",
        "app_name": "paint",
        "app_type": "GEM",
        "takes_params": False,
        "full_mem": False,
        "icon_type": "Raster",
    },
    ".wch": {
        "ext": ".wch",
        "app_name": "wordchart",
        "app_type": "GEM",
        "takes_params": False,
        "full_mem": False,
        "icon_type": "WordChart",
    },
    ".grf": {
        "ext": ".grf",
        "app_name": "graph",
        "app_type": "GEM",
        "takes_params": False,
        "full_mem": False,
        "icon_type": "Graph",
    },
    ".pub": {
        "ext": ".pub",
        "app_name": "publisher",
        "app_type": "GEM",
        "takes_params": False,
        "full_mem": True,
        "icon_type": "Publisher",
    },
    ".lis": {
        "ext": ".lis",
        "app_name": "output",
        "app_type": "GEM",
        "takes_params": False,
        "full_mem": False,
        "icon_type": "Output",
    },
}

OUTPUT_DEVICES: tuple[str, ...] = (
    "Screen",
    "Printer",
    "Plotter",
    "Camera",
    "Metafile",
)
OUTPUT_FIT_MODES: tuple[str, ...] = ("crop", "scale", "mosaic")
MAX_OUTPUT_QUEUE = 36


def _normalize_ext(ext: str) -> str:
    if not isinstance(ext, str) or not ext.strip():
        raise ValueError("Extension must be a non-empty string")
    clean = ext.strip().lower()
    if clean.startswith("*."):
        clean = clean[1:]
    elif not clean.startswith("."):
        clean = "." + clean
    return clean


def _preprocess_bfs_predicate(predicate: str) -> str:
    """Safely rewrite BeOS-style boolean keywords outside string literals."""
    if not isinstance(predicate, str) or not predicate.strip():
        raise ValueError("BFS predicate must be a non-empty string")
    if "===" in predicate:
        raise ValueError(f"Invalid BFS predicate syntax: {predicate!r}")

    reader = io.StringIO(predicate)
    tokens: list[tuple[int, str]] = []
    try:
        for tok in tokenize.generate_tokens(reader.readline):
            if tok.type == tokenize.ENDMARKER:
                break
            if tok.type == tokenize.ERRORTOKEN:
                raise ValueError(f"Invalid token {tok.string!r} in BFS predicate")
            tokens.append((tok.type, tok.string))
    except (tokenize.TokenError, IndentationError) as exc:
        raise ValueError(f"Invalid BFS predicate syntax: {exc}") from exc

    norm_tokens: list[str] = []
    idx = 0
    while idx < len(tokens):
        ttype, tstr = tokens[idx]
        if (
            ttype == tokenize.OP
            and tstr == "~"
            and idx + 2 < len(tokens)
            and tokens[idx + 1] == (tokenize.OP, "=")
            and tokens[idx + 2][0] not in (tokenize.NEWLINE, tokenize.NL)
            and norm_tokens
        ):
            lhs = norm_tokens.pop()
            if (
                tokens[idx + 2] in ((tokenize.OP, "-"), (tokenize.OP, "+"))
                and idx + 3 < len(tokens)
                and tokens[idx + 3][0] == tokenize.NUMBER
            ):
                rhs = tokens[idx + 2][1] + tokens[idx + 3][1]
                idx += 4
            else:
                _rhs_type, rhs = tokens[idx + 2]
                idx += 3
            norm_tokens.append(f"__bfs_approx__({lhs},{rhs})")
            continue
        if ttype == tokenize.NAME:
            upper = tstr.upper()
            if upper == "AND":
                norm_tokens.append("and")
                idx += 1
                continue
            if upper == "OR":
                norm_tokens.append("or")
                idx += 1
                continue
            if upper == "NOT":
                norm_tokens.append("not")
                idx += 1
                continue
            if (
                tstr.lower() == "contains"
                and norm_tokens
                and idx + 1 < len(tokens)
                and tokens[idx + 1][0] not in (tokenize.NEWLINE, tokenize.NL)
            ):
                lhs = norm_tokens.pop()
                if (
                    tokens[idx + 1] in ((tokenize.OP, "-"), (tokenize.OP, "+"))
                    and idx + 2 < len(tokens)
                    and tokens[idx + 2][0] == tokenize.NUMBER
                ):
                    rhs = tokens[idx + 1][1] + tokens[idx + 2][1]
                    idx += 3
                else:
                    _rhs_type, rhs = tokens[idx + 1]
                    idx += 2
                norm_tokens.append(f"({rhs} in ({lhs} or ''))")
                continue
        norm_tokens.append(tstr)
        idx += 1

    out_parts: list[str] = []
    for i, piece in enumerate(norm_tokens):
        if i > 0 and piece not in (")", ",", "]"):
            prev = norm_tokens[i - 1]
            if prev not in ("(", "[", "."):
                out_parts.append(" ")
        out_parts.append(piece)

    return "".join(out_parts)


def _eval_bfs_ast(node: ast.AST, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_bfs_ast(node.body, env)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return env.get(node.id)
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval_bfs_ast(elt, env) for elt in node.elts]
    if isinstance(node, ast.UnaryOp):
        if isinstance(node.op, ast.Not):
            return not bool(_eval_bfs_ast(node.operand, env))
        if isinstance(node.op, ast.USub):
            val = _eval_bfs_ast(node.operand, env)
            if not (isinstance(val, (int, float)) and not isinstance(val, bool)):
                raise ValueError(
                    f"Unary '-' requires a numeric operand, got {type(val).__name__}"
                )
            return -val
        if isinstance(node.op, ast.UAdd):
            val = _eval_bfs_ast(node.operand, env)
            if not (isinstance(val, (int, float)) and not isinstance(val, bool)):
                raise ValueError(
                    f"Unary '+' requires a numeric operand, got {type(val).__name__}"
                )
            return +val
        raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id == "__bfs_approx__" and len(node.args) == 2:
            left = _eval_bfs_ast(node.args[0], env)
            right = _eval_bfs_ast(node.args[1], env)
            if not isinstance(left, str) or not isinstance(right, str):
                return False
            left_low = left.lower()
            right_low = right.lower()
            if "*" in right_low or "?" in right_low or ("[" in right_low and "]" in right_low):
                return fnmatch.fnmatchcase(left_low, right_low)
            return right_low in left_low
        raise ValueError("Disallowed function call in BFS query")
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            res: Any = True
            for v in node.values:
                res = _eval_bfs_ast(v, env)
                if not res:
                    return res
            return res
        if isinstance(node.op, ast.Or):
            res = False
            for v in node.values:
                res = _eval_bfs_ast(v, env)
                if res:
                    return res
            return res
        raise ValueError(f"Unsupported boolean operator: {type(node.op).__name__}")
    if isinstance(node, ast.Compare):
        left = _eval_bfs_ast(node.left, env)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval_bfs_ast(comparator, env)
            if isinstance(op, ast.Eq):
                ok = left == right
            elif isinstance(op, ast.NotEq):
                ok = left != right
            elif isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
                if left is None or right is None:
                    ok = False
                else:
                    try:
                        if isinstance(op, ast.Lt):
                            ok = bool(left < right)
                        elif isinstance(op, ast.LtE):
                            ok = bool(left <= right)
                        elif isinstance(op, ast.Gt):
                            ok = bool(left > right)
                        else:
                            ok = bool(left >= right)
                    except TypeError:
                        ok = False
            elif isinstance(op, ast.In):
                if isinstance(right, (str, list, tuple, set, dict)):
                    try:
                        ok = bool(left in right)
                    except TypeError:
                        ok = False
                else:
                    ok = False
            elif isinstance(op, ast.NotIn):
                if isinstance(right, (str, list, tuple, set, dict)):
                    try:
                        ok = bool(left not in right)
                    except TypeError:
                        ok = False
                else:
                    ok = True
            else:
                raise ValueError(
                    f"Unsupported comparison operator: {type(op).__name__}"
                )
            if not ok:
                return False
            left = right
        return True
    raise ValueError(f"Disallowed AST expression in BFS query: {type(node).__name__}")


def _validate_bfs_ast(node: ast.AST) -> None:
    """Validate predicate AST up front even when zero docs are indexed."""
    if isinstance(node, ast.Expression):
        _validate_bfs_ast(node.body)
        return
    if isinstance(node, (ast.Constant, ast.Name)):
        return
    if isinstance(node, (ast.List, ast.Tuple)):
        for elt in node.elts:
            _validate_bfs_ast(elt)
        return
    if isinstance(node, ast.UnaryOp) and isinstance(
        node.op, (ast.Not, ast.USub, ast.UAdd)
    ):
        if isinstance(node.op, (ast.USub, ast.UAdd)) and isinstance(
            node.operand, ast.Constant
        ):
            if not (
                isinstance(node.operand.value, (int, float))
                and not isinstance(node.operand.value, bool)
            ):
                raise ValueError("Unary +/- requires a numeric operand")
        _validate_bfs_ast(node.operand)
        return
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "__bfs_approx__"
        and len(node.args) == 2
        and not node.keywords
    ):
        for arg in node.args:
            _validate_bfs_ast(arg)
        return
    if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
        for v in node.values:
            _validate_bfs_ast(v)
        return
    if isinstance(node, ast.Compare):
        _validate_bfs_ast(node.left)
        for op, comp in zip(node.ops, node.comparators):
            if not isinstance(
                op,
                (
                    ast.Eq,
                    ast.NotEq,
                    ast.Lt,
                    ast.LtE,
                    ast.Gt,
                    ast.GtE,
                    ast.In,
                    ast.NotIn,
                ),
            ):
                raise ValueError(
                    f"Unsupported comparison operator: {type(op).__name__}"
                )
            _validate_bfs_ast(comp)
        return
    raise ValueError(f"Unsupported BFS query expression: {type(node).__name__}")


class HyperCardStack:
    """Classic HyperCard Stack -> Background -> Card -> Button/Field & HyperTalk-lite."""

    def __init__(
        self,
        cards: list[dict[str, Any]] | None = None,
        backgrounds: dict[str, dict[str, Any]] | None = None,
        script: str = "",
        name: str = "Home",
    ) -> None:
        self.name = name
        self.backgrounds: dict[str, dict[str, Any]] = copy.deepcopy(
            backgrounds
            or {
                "bg_home": {
                    "id": "bg_home",
                    "name": "Zoe Frontier Home",
                    "palette": "GEM-5",
                }
            }
        )
        default_cards = [
            {
                "id": "c1",
                "title": "Zoe Frontier Home",
                "background": "bg_home",
                "fields": {
                    "subtitle": "9-Sister Hexagonal OS & Presentation Team"
                },
                "buttons": [{"label": "Next", "action": "next"}],
                "script": "on mouseUp\n  go next\nend mouseUp",
            },
            {
                "id": "c2",
                "title": "GEM VDI & AES Kernel",
                "background": "bg_home",
                "fields": {"subtitle": "Device-independent graphics & windows"},
                "buttons": [{"label": "Prev", "action": "prev"}],
                "script": "",
            },
        ]
        raw_cards = cards if cards is not None else default_cards
        if not raw_cards:
            raise ValueError("HyperCardStack requires at least one card")
        self.cards: list[dict[str, Any]] = []
        for idx, card in enumerate(raw_cards):
            entry = copy.deepcopy(dict(card))
            entry.setdefault("id", f"c{idx + 1}")
            entry.setdefault("title", f"Card {idx + 1}")
            entry.setdefault("fields", {})
            entry.setdefault("buttons", [])
            self.cards.append(entry)
        self.index = 0
        self.script = script
        self.variables: dict[str, Any] = {}
        self.answers: list[str] = []

    def current_card(self) -> dict[str, Any]:
        return self.cards[self.index]

    def next_card(self) -> dict[str, Any]:
        if self.index < len(self.cards) - 1:
            self.index += 1
        return self.current_card()

    def prev_card(self) -> dict[str, Any]:
        if self.index > 0:
            self.index -= 1
        return self.current_card()

    def go_to_card(self, card_id: str | int) -> dict[str, Any]:
        if isinstance(card_id, int) and not isinstance(card_id, bool):
            if 0 <= card_id < len(self.cards):
                self.index = card_id
                return self.current_card()
            raise KeyError(f"Card index out of range: {card_id}")
        for idx, card in enumerate(self.cards):
            if card.get("id") == card_id or card.get("title") == card_id:
                self.index = idx
                return self.current_card()
        raise KeyError(f"Unknown HyperCard card: {card_id!r}")

    def add_card(self, card: dict[str, Any]) -> dict[str, Any]:
        entry = copy.deepcopy(dict(card))
        cid = entry.setdefault("id", f"c{len(self.cards) + 1}")
        if any(c.get("id") == cid for c in self.cards):
            raise ValueError(f"Duplicate card id: {cid!r}")
        entry.setdefault("title", f"Card {len(self.cards) + 1}")
        entry.setdefault("fields", {})
        entry.setdefault("buttons", [])
        self.cards.append(entry)
        return entry

    def execute_script(self, script_text: str) -> dict[str, Any]:
        """Sandboxed stdlib HyperTalk-lite statement interpreter."""
        trace: list[str] = []
        for raw_line in script_text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("--"):
                continue
            low = line.lower()
            if low.startswith("on ") or low.startswith("end "):
                continue
            if low in ("go next", "go to next card"):
                self.next_card()
                trace.append(f"go:{self.current_card()['id']}")
            elif low in ("go prev", "go previous", "go to prev card"):
                self.prev_card()
                trace.append(f"go:{self.current_card()['id']}")
            elif low == "go first":
                self.go_to_card(0)
                trace.append(f"go:{self.current_card()['id']}")
            elif low == "go last":
                self.go_to_card(len(self.cards) - 1)
                trace.append(f"go:{self.current_card()['id']}")
            elif low.startswith("go card ") or low.startswith("go to card "):
                m = re.match(r"go\s+(?:to\s+)?card\s+(.+)", line, re.IGNORECASE)
                if not m:
                    raise ValueError(f"Invalid HyperTalk go card syntax: {line!r}")
                raw_target = m.group(1).strip()
                if len(raw_target) >= 2 and (
                    (raw_target[0] == '"' and raw_target[-1] == '"')
                    or (raw_target[0] == "'" and raw_target[-1] == "'")
                ):
                    target = raw_target[1:-1]
                else:
                    target = raw_target.strip("\"'")
                if target.isdigit():
                    num = int(target) - 1
                    self.go_to_card(num)
                else:
                    self.go_to_card(target)
                trace.append(f"go:{self.current_card()['id']}")
            elif low.startswith("put ") and " into " in low:
                m = re.match(r"put\s+(.+?)\s+into\s+(.+)", line, re.IGNORECASE)
                if not m:
                    raise ValueError(f"Invalid HyperTalk put syntax: {line!r}")
                val_raw, dest_raw = m.group(1).strip(), m.group(2).strip()
                val = val_raw.strip("\"'")
                if dest_raw.lower().startswith("field "):
                    fname = dest_raw[6:].strip().strip("\"'")
                    self.current_card().setdefault("fields", {})[fname] = val
                else:
                    self.variables[dest_raw] = val
                trace.append(f"put:{dest_raw}={val}")
            elif low.startswith("set ") and " to " in low:
                m = re.match(r"set\s+(.+?)\s+to\s+(.+)", line, re.IGNORECASE)
                if not m:
                    raise ValueError(f"Invalid HyperTalk set syntax: {line!r}")
                prop, val_raw = m.group(1).strip(), m.group(2).strip().strip("\"'")
                if prop.lower() == "title":
                    self.current_card()["title"] = val_raw
                else:
                    self.variables[prop] = val_raw
                trace.append(f"set:{prop}={val_raw}")
            elif low.startswith("answer "):
                msg = line[7:].strip().strip("\"'")
                self.answers.append(msg)
                trace.append(f"answer:{msg}")
            else:
                raise ValueError(f"Unsupported HyperTalk statement: {line!r}")
        return {
            "card": self.current_card(),
            "trace": trace,
            "variables": dict(self.variables),
            "answers": list(self.answers),
        }

    def run_handler(
        self, event: str = "mouseUp", target: str | None = None
    ) -> dict[str, Any]:
        """Run matching `on <event> ... end <event>` handler on card or stack."""
        card = self.current_card()
        if target is not None:
            for btn in card.get("buttons", []):
                if btn.get("label") == target and "action" in btn:
                    act = str(btn["action"]).lower()
                    if act == "next":
                        return self.execute_script("go next")
                    if act == "prev":
                        return self.execute_script("go prev")
        script_src = str(card.get("script") or self.script or "")
        body_lines: list[str] = []
        capturing = False
        ev_low = event.lower()
        for raw_line in script_src.splitlines():
            stripped = raw_line.strip()
            low = stripped.lower()
            if low == f"on {ev_low}":
                capturing = True
                continue
            if capturing and low == f"end {ev_low}":
                capturing = False
                break
            if capturing:
                body_lines.append(stripped)
        return self.execute_script("\n".join(body_lines))


@dataclass
class DesktopPreferences:
    confirm_deletes: bool = True
    confirm_copies: bool = True
    confirm_overwrites: bool = True
    double_click_speed: int = 3
    menu_drop: str = "dropdown"
    sound: bool = True
    time_24h: bool = True
    date_format: str = "MM/DD/YY"

    def to_dict(self) -> dict[str, Any]:
        return {
            "confirm_deletes": self.confirm_deletes,
            "confirm_copies": self.confirm_copies,
            "confirm_overwrites": self.confirm_overwrites,
            "double_click_speed": self.double_click_speed,
            "menu_drop": self.menu_drop,
            "sound": self.sound,
            "time_24h": self.time_24h,
            "date_format": self.date_format,
        }


class DesktopShell:
    """Spatial GEM Desktop + Lisa Stationery/Undo/Snapshots + BeOS BFS + HyperCard."""

    def __init__(
        self,
        workspace: str | pathlib.Path | None = None,
        state_dir: str | pathlib.Path | None = None,
        snapshot_dir: str | pathlib.Path | None = None,
        scrap_dir: str | pathlib.Path | None = None,
    ) -> None:
        self.workspace = self._resolve_dir(
            workspace, "ZOE_FRONTIER_HOME", "workspace"
        )
        self.state_dir = self._resolve_dir(
            state_dir, "ZOE_FRONTIER_STATE_DIR", ""
        )
        self.snapshot_dir = self._resolve_dir(
            snapshot_dir, "ZOE_FRONTIER_SNAPSHOT_DIR", "snapshots"
        )
        self.scrap_dir = self._resolve_dir(
            scrap_dir, "ZOE_FRONTIER_SCRAP_DIR", "scrap"
        )
        for d in (self.workspace, self.state_dir, self.snapshot_dir, self.scrap_dir):
            d.mkdir(parents=True, exist_ok=True)

        self.aes = AESKernel(scrap_dir=str(self.scrap_dir))
        self.aes.appl_init("DESKTOP")
        self.dri = DRIEnvironment()
        self.font_manager = FontManager()
        self.isam = AccessManagerISAM(order=4)

        self.drives: dict[str, dict[str, Any]] = {
            "A": {"letter": "A", "label": "FLOPPY DISK", "kind": "floppy", "col": 0, "row": 0},
            "C": {"letter": "C", "label": "HARD DISK", "kind": "hard", "col": 0, "row": 1},
            "D": {"letter": "D", "label": "FRONTIER ARCHIVE", "kind": "hard", "col": 0, "row": 2},
            "Z": {"letter": "Z", "label": "ZOE OS", "kind": "hard", "col": 0, "row": 3},
        }
        self.desktop_icons: dict[str, dict[str, Any]] = {
            "TRASH": {"name": "TRASH", "kind": "trash", "col": 7, "row": 4},
            "PRINTER": {"name": "PRINTER", "kind": "printer", "col": 7, "row": 3},
            "CLIPBOARD": {"name": "CLIPBOARD", "kind": "clipboard", "col": 7, "row": 2},
            "STATIONERY": {"name": "STATIONERY", "kind": "stationery", "col": 7, "row": 1},
            "GEM_OUTPUT": {"name": "GEM OUTPUT", "kind": "output", "col": 7, "row": 0},
        }
        self.windows: list[dict[str, Any]] = [
            {"id": 0, "drive": "C", "path": "C:\\GEMAPPS\\*.*", "rect": [0, 0, 380, 220]},
            {"id": 1, "drive": "D", "path": "D:\\FRONTIER\\*.*", "rect": [20, 230, 380, 220]},
        ]
        self.preferences = DesktopPreferences()
        self.app_bindings: dict[str, dict[str, Any]] = copy.deepcopy(DEFAULT_APP_BINDINGS)

        # Lisa Stationery & Document State
        self._stationery_master: dict[str, dict[str, Any]] = copy.deepcopy(STATIONERY_PADS)
        self._docs: dict[str, dict[str, Any]] = {}
        self._doc_counter = 0
        self._trash_bin: list[dict[str, Any]] = []
        self._read_only_files: set[str] = set()

        # Global Undo & Workspace Snapshots
        self._undo_stack: list[dict[str, Any]] = []
        self._snapshots: dict[str, dict[str, Any]] = {}
        self._snapshot_counter = 0

        # BeOS BFS Indexed Metadata
        self._bfs_docs: dict[str, dict[str, Any]] = {}

        # GEM Output Queue & Spooler
        self._output_queue: list[dict[str, Any]] = []
        self._output_copies: int = 1
        self._output_device: str = "Screen"
        self._output_options: dict[str, Any] = {
            "fit_mode": "scale",
            "paper_size": "Letter",
            "custom_cm": [21.6, 27.9],
            "redirect_to_clipbrd": False,
        }
        self._output_active_index: int | None = None
        self._output_history: list[dict[str, Any]] = []

        # Default HyperCard Stack
        self.hypercard = HyperCardStack()

        # Bootstrap GEMAPPS & CLIPBRD directories in workspace
        (self.workspace / "GEMAPPS" / "CLIPBRD").mkdir(parents=True, exist_ok=True)
        (self.workspace / "GEMSYS").mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _resolve_dir(
        explicit: str | pathlib.Path | None, env_var: str, sub: str
    ) -> pathlib.Path:
        if explicit is not None:
            return pathlib.Path(explicit)
        val = os.environ.get(env_var, "").strip()
        if val:
            return pathlib.Path(val)
        base = pathlib.Path.home() / ".zoe" / "frontier_os"
        return (base / sub) if sub else base

    # ------------------------------------------------------------------
    # Spatial GEM Desktop: Drives, Folders, Trash, Clipboard, Preferences
    # ------------------------------------------------------------------

    def _safe_rel_path(self, rel_path: str) -> pathlib.Path:
        raw = str(rel_path or "").replace("\\", "/").strip()
        if len(raw) >= 2 and raw[1] == ":" and raw[0].upper() in self.drives:
            raw = raw[2:].lstrip("/")
        target = (self.workspace / raw).resolve()
        ws_resolved = self.workspace.resolve()
        if target != ws_resolved and ws_resolved not in target.parents:
            raise ValueError(f"Path escapes desktop workspace: {rel_path!r}")
        return target

    def list_directory(self, rel_path: str = "") -> list[dict[str, Any]]:
        """List directory with GEM 'New Folder' first-icon sentinel & folder-first sort."""
        target = self._safe_rel_path(rel_path)
        target.mkdir(parents=True, exist_ok=True)
        folders: list[dict[str, Any]] = []
        files: list[dict[str, Any]] = []
        for entry in target.iterdir():
            rel = str(entry.relative_to(self.workspace))
            rec = {
                "name": entry.name,
                "path": rel,
                "is_dir": entry.is_dir(),
                "is_sentinel": False,
                "read_only": rel in self._read_only_files,
                "size": entry.stat().st_size if entry.is_file() else 0,
            }
            if entry.is_dir():
                folders.append(rec)
            else:
                files.append(rec)
        folders.sort(key=lambda r: r["name"].lower())
        files.sort(key=lambda r: r["name"].lower())
        sentinel = {
            "name": "New Folder",
            "path": str((target / "New Folder").relative_to(self.workspace)),
            "is_dir": True,
            "is_sentinel": True,
            "read_only": False,
            "size": 0,
        }
        return [sentinel, *folders, *files]

    def create_folder(self, rel_path: str) -> str:
        target = self._safe_rel_path(rel_path)
        target.mkdir(parents=True, exist_ok=True)
        return str(target.relative_to(self.workspace))

    def create_file(self, rel_path: str, data: bytes | str = b"") -> str:
        target = self._safe_rel_path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        target.write_bytes(raw)
        return str(target.relative_to(self.workspace))

    def set_read_only(self, rel_path: str, flag: bool = True) -> None:
        target = self._safe_rel_path(rel_path)
        rel = str(target.relative_to(self.workspace))
        if flag:
            self._read_only_files.add(rel)
        else:
            self._read_only_files.discard(rel)

    def copy_item(self, src_rel: str, dst_rel: str) -> str:
        src = self._safe_rel_path(src_rel)
        dst = self._safe_rel_path(dst_rel)
        if not src.exists():
            raise FileNotFoundError(f"Source not found: {src_rel!r}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst)
        return str(dst.relative_to(self.workspace))

    def trash_item(self, rel_path: str) -> dict[str, Any]:
        target = self._safe_rel_path(rel_path)
        if target == self.workspace.resolve():
            raise ValueError("Cannot trash desktop workspace root")
        rel = str(target.relative_to(self.workspace))
        if rel in self._read_only_files:
            raise PermissionError(f"Item {rel!r} is Read-Only")
        if not target.exists():
            raise FileNotFoundError(f"Item not found: {rel_path!r}")
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        rec = {"path": rel, "trashed": True}
        self._trash_bin.append(rec)
        return rec

    def format_drive(self, drive_letter: str) -> dict[str, Any]:
        letter = str(drive_letter).strip().upper().rstrip(":")
        if letter not in self.drives:
            raise KeyError(f"Unknown drive: {drive_letter!r}")
        if self.drives[letter]["kind"] == "hard":
            raise PermissionError(f"Cannot format Hard Disk {letter}:")
        return {"drive": letter, "formatted": True}

    def clipboard_write(self, fmt: str, data: bytes | str) -> str:
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        norm_fmt = _normalize_ext(fmt).upper()
        self.aes.scrp_write(norm_fmt, raw)
        return norm_fmt

    def clipboard_read(self, fmt: str | None = None) -> bytes | None:
        norm_fmt = _normalize_ext(fmt).upper() if fmt else None
        return self.aes.scrp_read(norm_fmt)

    def set_preferences(self, **kwargs: Any) -> dict[str, Any]:
        for key, val in kwargs.items():
            if hasattr(self.preferences, key):
                setattr(self.preferences, key, val)
            else:
                raise KeyError(f"Unknown GEM Desktop preference: {key!r}")
        return self.preferences.to_dict()

    # ------------------------------------------------------------------
    # Configure Application & DESKTOP.INF
    # ------------------------------------------------------------------

    def configure_app(
        self,
        ext: str,
        app_name: str,
        *,
        app_type: str = "GEM",
        takes_params: bool = False,
        full_mem: bool = False,
        icon_type: str = "Generic",
    ) -> dict[str, Any]:
        norm_ext = _normalize_ext(ext)
        if not isinstance(app_name, str) or not app_name.strip():
            raise ValueError("app_name must be a non-empty string")
        clean_app = app_name.strip()
        existing_for_app = [
            e
            for e, cfg in self.app_bindings.items()
            if cfg["app_name"] == clean_app and e != norm_ext
        ]
        if len(existing_for_app) >= 8:
            raise ValueError(
                f"GEM Configure Application allows max 8 document types for {clean_app!r}"
            )
        rec = {
            "ext": norm_ext,
            "app_name": clean_app,
            "app_type": app_type,
            "takes_params": bool(takes_params),
            "full_mem": bool(full_mem),
            "icon_type": icon_type,
        }
        self.app_bindings[norm_ext] = rec
        return dict(rec)

    def remove_app_config(self, app_name: str) -> int:
        to_remove = [
            ext
            for ext, cfg in self.app_bindings.items()
            if cfg["app_name"] == app_name
        ]
        for ext in to_remove:
            del self.app_bindings[ext]
        return len(to_remove)

    def get_app_for_extension(self, ext: str) -> str | None:
        norm = _normalize_ext(ext)
        cfg = self.app_bindings.get(norm)
        return cfg["app_name"] if cfg else None

    def open_document(self, path: str) -> dict[str, Any]:
        p = pathlib.Path(path)
        app = self.get_app_for_extension(p.suffix) if p.suffix else None
        search_order = ["current", "GEMAPPS", "GEMSYS", "root", "PATH"]
        return {
            "path": str(path),
            "app": app,
            "configured": app is not None,
            "search_order": search_order,
        }

    def save_desktop_inf(self, path: str | pathlib.Path) -> str:
        """Write authentic Digital Research DESKTOP.INF directives."""
        target = pathlib.Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        flags = (
            (1 if self.preferences.confirm_deletes else 0)
            | (2 if self.preferences.confirm_copies else 0)
            | (4 if self.preferences.confirm_overwrites else 0)
            | (8 if self.preferences.sound else 0)
            | (16 if self.preferences.time_24h else 0)
        )
        lines = [
            f"#E{flags:02X}{self.preferences.double_click_speed:02X}",
        ]
        for win in self.windows:
            x, y, w, h = win["rect"]
            lines.append(
                f"#W{x:02X}{y:02X}{w:04X}{h:04X} {win['path']}@"
            )
        for letter in sorted(self.drives):
            drv = self.drives[letter]
            icon_code = "01FF" if drv["kind"] == "floppy" else "00FF"
            lines.append(
                f"#M{drv['col']:02X}{drv['row']:02X}{icon_code} {letter} {drv['label']}@ @"
            )
        trash = self.desktop_icons["TRASH"]
        lines.append(
            f"#T {trash['col']:02X} {trash['row']:02X} 03 FF   TRASH@ @"
        )
        lines.append("#F FF 19   @ *.*@")
        lines.append("#D FF 02   @ *.*@")
        for ext in sorted(self.app_bindings):
            cfg = self.app_bindings[ext]
            tag = "#P" if cfg["app_type"].upper() == "DOS" else "#G"
            app_tok = cfg["app_name"]
            if "." not in app_tok:
                app_tok = f"{app_tok.upper()}.APP"
            lines.append(
                f"{tag} 08 FF   {app_tok}@ *{ext}@ "
                f"|tp={1 if cfg['takes_params'] else 0};fm={1 if cfg['full_mem'] else 0};raw={cfg['app_name']}|"
            )
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(target)

    def load_desktop_inf(self, path: str | pathlib.Path) -> bool:
        """Load Digital Research DESKTOP.INF safely, falling back on missing/corrupt files."""
        target = pathlib.Path(path)
        if not target.exists():
            return False
        try:
            raw_bytes = target.read_bytes()
            if b"\x00" in raw_bytes:
                return False
            text = raw_bytes.decode("utf-8")
        except Exception:
            return False

        staged_prefs = copy.deepcopy(self.preferences)
        staged_bindings: dict[str, dict[str, Any]] = {}
        parsed_any = False
        try:
            for raw_line in text.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                if not line.startswith("#") or len(line) < 2:
                    return False
                code = line[:2]
                if code == "#E":
                    if len(line) < 6:
                        return False
                    flags = int(line[2:4], 16)
                    spd = int(line[4:6], 16)
                    staged_prefs.confirm_deletes = bool(flags & 1)
                    staged_prefs.confirm_copies = bool(flags & 2)
                    staged_prefs.confirm_overwrites = bool(flags & 4)
                    staged_prefs.sound = bool(flags & 8)
                    staged_prefs.time_24h = bool(flags & 16)
                    staged_prefs.double_click_speed = max(1, min(5, spd))
                    parsed_any = True
                elif code in ("#G", "#P"):
                    parts = line.split("@")
                    if len(parts) < 2:
                        return False
                    left_tokens = parts[0].split()
                    if not left_tokens:
                        return False
                    app_part = left_tokens[-1].strip()
                    ext_part = parts[1].strip()
                    raw_app = app_part
                    if "|raw=" in line:
                        raw_app = line.split("|raw=", 1)[1].split("|", 1)[0].strip()
                    elif raw_app.upper().endswith(".APP"):
                        raw_app = raw_app[:-4].lower()
                    if not raw_app:
                        return False
                    if ext_part and ext_part != "*.*" and "." in ext_part:
                        norm_ext = _normalize_ext(ext_part)
                        staged_bindings[norm_ext] = {
                            "ext": norm_ext,
                            "app_name": raw_app,
                            "app_type": "DOS" if code == "#P" else "GEM",
                            "takes_params": "tp=1" in line,
                            "full_mem": "fm=1" in line,
                            "icon_type": "Generic",
                        }
                        parsed_any = True
                elif code in ("#W", "#M", "#T", "#F", "#D"):
                    continue
                else:
                    return False
        except Exception:
            return False

        if not parsed_any:
            return False

        self.preferences = staged_prefs
        if staged_bindings:
            self.app_bindings.update(staged_bindings)
        return True

    # ------------------------------------------------------------------
    # GEM Output (OUTPUT.APP) & Print Spooler
    # ------------------------------------------------------------------

    def output_add(self, doc_path: str) -> dict[str, Any]:
        if not isinstance(doc_path, str) or not doc_path.strip():
            raise ValueError("doc_path must be a non-empty string")
        if len(self._output_queue) >= MAX_OUTPUT_QUEUE:
            raise ValueError(
                f"GEM Output batch queue limit reached ({MAX_OUTPUT_QUEUE})"
            )
        item = {
            "doc_path": doc_path.strip(),
            "copies": self._output_copies,
            "device": self._output_device,
            "status": "queued",
        }
        self._output_queue.append(item)
        return dict(item)

    def _resolve_output_idx(self, index_or_doc: int | str) -> int:
        if isinstance(index_or_doc, int) and not isinstance(index_or_doc, bool):
            if 0 <= index_or_doc < len(self._output_queue):
                return index_or_doc
            raise IndexError(f"Output queue index out of range: {index_or_doc}")
        for idx, item in enumerate(self._output_queue):
            if item["doc_path"] == str(index_or_doc):
                return idx
        raise KeyError(f"Output queue item not found: {index_or_doc!r}")

    def output_remove(self, index_or_doc: int | str) -> dict[str, Any]:
        """Remove item from queue ONLY (never deletes the disk file)."""
        idx = self._resolve_output_idx(index_or_doc)
        removed = self._output_queue.pop(idx)
        removed["status"] = "cancelled"
        if self._output_active_index is not None:
            if idx == self._output_active_index:
                if idx < len(self._output_queue):
                    self._output_queue[idx]["status"] = "printing"
                else:
                    self._output_active_index = None
            elif idx < self._output_active_index:
                self._output_active_index -= 1
        return removed

    def output_duplicate(self, index_or_doc: int | str) -> dict[str, Any]:
        if len(self._output_queue) >= MAX_OUTPUT_QUEUE:
            raise ValueError(
                f"GEM Output batch queue limit reached ({MAX_OUTPUT_QUEUE})"
            )
        idx = self._resolve_output_idx(index_or_doc)
        dup = copy.deepcopy(self._output_queue[idx])
        dup["status"] = "queued"
        self._output_queue.insert(idx + 1, dup)
        return dict(dup)

    def output_move(self, from_idx: int, to_idx: int) -> list[dict[str, Any]]:
        if not (0 <= from_idx < len(self._output_queue)) or not (
            0 <= to_idx < len(self._output_queue)
        ):
            raise IndexError("Output move index out of range")
        item = self._output_queue.pop(from_idx)
        self._output_queue.insert(to_idx, item)
        return self.output_queue_status()["items"]

    def output_set_copies(self, n: int) -> int:
        if not isinstance(n, int) or isinstance(n, bool) or not (1 <= n <= 99):
            raise ValueError("Copies must be an integer between 1 and 99")
        self._output_copies = n
        for item in self._output_queue:
            item["copies"] = n
        return self._output_copies

    def output_select_device(self, device: str) -> str:
        if device not in OUTPUT_DEVICES:
            raise ValueError(
                f"Invalid GEM Output device {device!r}; expected {OUTPUT_DEVICES}"
            )
        self._output_device = device
        return self._output_device

    def output_set_options(
        self,
        *,
        fit_mode: str | None = None,
        paper_size: str | None = None,
        redirect_to_clipbrd: bool | None = None,
    ) -> dict[str, Any]:
        if fit_mode is not None:
            if fit_mode not in OUTPUT_FIT_MODES:
                raise ValueError(f"Invalid fit_mode {fit_mode!r}")
            self._output_options["fit_mode"] = fit_mode
        if paper_size is not None:
            self._output_options["paper_size"] = str(paper_size)
        if redirect_to_clipbrd is not None:
            self._output_options["redirect_to_clipbrd"] = bool(redirect_to_clipbrd)
        return dict(self._output_options)

    def output_start(self) -> dict[str, Any]:
        total = len(self._output_queue)
        if total == 0:
            return {
                "started": False,
                "processed": 0,
                "total": 0,
                "device": self._output_device,
                "items": [],
            }
        processed_items: list[dict[str, Any]] = []
        for idx, item in enumerate(self._output_queue):
            self._output_active_index = idx
            item["status"] = "completed"
            item["device"] = self._output_device
            processed_items.append(dict(item))
            if self._output_options.get("redirect_to_clipbrd"):
                self.clipboard_write(
                    ".GEM", f"CLIPFILE:{item['doc_path']}x{item['copies']}"
                )
        self._output_active_index = None
        self._output_history.extend(processed_items)
        return {
            "started": True,
            "processed": total,
            "total": total,
            "device": self._output_device,
            "options": dict(self._output_options),
            "items": processed_items,
        }

    def output_save_lis(self, path: str | pathlib.Path) -> str:
        target = pathlib.Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = [item["doc_path"] for item in self._output_queue]
        target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return str(target)

    def output_load_lis(self, path: str | pathlib.Path) -> list[dict[str, Any]]:
        target = pathlib.Path(path)
        if not target.exists():
            raise FileNotFoundError(f"Output list file not found: {path!r}")
        self._output_queue.clear()
        for line in target.read_text(encoding="utf-8").splitlines():
            clean = line.strip()
            if clean:
                self.output_add(clean)
        return self.output_queue_status()["items"]

    def output_queue_status(self) -> dict[str, Any]:
        return {
            "count": len(self._output_queue),
            "copies": self._output_copies,
            "device": self._output_device,
            "options": dict(self._output_options),
            "active_index": self._output_active_index,
            "items": copy.deepcopy(self._output_queue),
        }

    # ------------------------------------------------------------------
    # Apple Lisa Stationery Pads, Put Away, Set Aside, Global Undo & Snapshots
    # ------------------------------------------------------------------

    def _capture_state(self) -> dict[str, Any]:
        return {
            "docs": copy.deepcopy(self._docs),
            "doc_counter": self._doc_counter,
            "app_bindings": copy.deepcopy(self.app_bindings),
            "bfs_docs": copy.deepcopy(self._bfs_docs),
            "output_queue": copy.deepcopy(self._output_queue),
        }

    def _restore_state(self, state: dict[str, Any]) -> None:
        self._docs = copy.deepcopy(state["docs"])
        self._doc_counter = int(state["doc_counter"])
        self.app_bindings = copy.deepcopy(state["app_bindings"])
        self._bfs_docs = copy.deepcopy(state["bfs_docs"])
        self._output_queue = copy.deepcopy(state["output_queue"])
        self.isam = AccessManagerISAM(order=4)
        for doc_name in sorted(self._bfs_docs):
            self.isam.insert(doc_name, copy.deepcopy(self._bfs_docs[doc_name]))

    def _push_undo(self, action: str) -> None:
        self._undo_stack.append(
            {"action": action, "state": self._capture_state()}
        )

    def register_stationery(
        self, pad_name: str, template_data: dict[str, Any]
    ) -> dict[str, Any]:
        if not isinstance(pad_name, str) or not pad_name.strip():
            raise ValueError("pad_name must be non-empty")
        clean = pad_name.strip()
        tpl = copy.deepcopy(dict(template_data))
        tpl["pad_name"] = clean
        tpl.setdefault("app", "custom")
        tpl.setdefault("ext", ".json")
        tpl.setdefault("default_title", f"Untitled {clean}")
        tpl.setdefault("content", {})
        self._stationery_master[clean] = tpl
        return copy.deepcopy(tpl)

    def get_stationery_pad(self, pad_name: str) -> dict[str, Any]:
        if pad_name not in self._stationery_master:
            raise KeyError(f"Unknown stationery pad: {pad_name!r}")
        return copy.deepcopy(self._stationery_master[pad_name])

    def tear_off_stationery(
        self,
        pad_name: str,
        title: str | None = None,
        content: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        master = self.get_stationery_pad(pad_name)
        self._push_undo(f"tear_off:{pad_name}")
        self._doc_counter += 1
        doc_id = f"doc_{self._doc_counter:04d}"
        doc = {
            "doc_id": doc_id,
            "pad": pad_name,
            "app": master["app"],
            "ext": master["ext"],
            "title": title if title is not None else f"{master['default_title']} {self._doc_counter}",
            "state": "open",
            "origin": f"C:\\STATIONERY\\{pad_name}",
            "content": copy.deepcopy(content if content is not None else master["content"]),
            "version": 1,
        }
        self._docs[doc_id] = doc
        return copy.deepcopy(doc)

    def get_doc(self, doc_id: str) -> dict[str, Any]:
        if doc_id not in self._docs:
            raise KeyError(f"Unknown document id: {doc_id!r}")
        return copy.deepcopy(self._docs[doc_id])

    def get_doc_state(self, doc_id: str) -> str:
        return str(self.get_doc(doc_id)["state"])

    def update_doc(self, doc_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        if doc_id not in self._docs:
            raise KeyError(f"Unknown document id: {doc_id!r}")
        if not isinstance(updates, dict):
            raise TypeError("updates must be a dict")
        self._push_undo(f"update_doc:{doc_id}")
        doc = self._docs[doc_id]
        for k, v in updates.items():
            if k == "doc_id":
                continue
            doc[k] = copy.deepcopy(v)
        doc["version"] = int(doc.get("version", 1)) + 1
        return copy.deepcopy(doc)

    def set_aside(self, doc_id: str) -> dict[str, Any]:
        """Lisa Set Aside: minimize working document to desk icon while preserving state."""
        if doc_id not in self._docs:
            raise KeyError(f"Unknown document id: {doc_id!r}")
        self._push_undo(f"set_aside:{doc_id}")
        doc = self._docs[doc_id]
        doc["state"] = "set_aside"
        return copy.deepcopy(doc)

    def put_away(self, doc_id: str) -> dict[str, Any]:
        """Lisa Put Away: implicit zero-prompt save & return to origin folder."""
        if doc_id not in self._docs:
            raise KeyError(f"Unknown document id: {doc_id!r}")
        self._push_undo(f"put_away:{doc_id}")
        doc = self._docs[doc_id]
        doc["state"] = "put_away"
        saved_dir = self.workspace / "lisa_saved"
        saved_dir.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(doc, indent=2, sort_keys=True).encode("utf-8")
        (saved_dir / f"{doc_id}.json").write_bytes(raw)
        (saved_dir / f"{doc_id}.iff").write_bytes(
            iff_encode("LISA", [("LDOC", raw)])
        )
        return copy.deepcopy(doc)

    def reopen_doc(self, doc_id: str) -> dict[str, Any]:
        if doc_id not in self._docs:
            raise KeyError(f"Unknown document id: {doc_id!r}")
        self._push_undo(f"reopen_doc:{doc_id}")
        self._docs[doc_id]["state"] = "open"
        return copy.deepcopy(self._docs[doc_id])

    def global_undo(self) -> bool:
        """Undo the last reversible workspace mutation; returns False if stack is empty."""
        if not self._undo_stack:
            return False
        frame = self._undo_stack.pop()
        self._restore_state(frame["state"])
        return True

    def create_snapshot(self, name: str) -> str:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Snapshot name must be non-empty")
        raw_name = name.strip()
        safe_name = raw_name.replace("\\", "_").replace("/", "_").replace(" ", "_")
        while ".." in safe_name:
            safe_name = safe_name.replace("..", "_")
        if not safe_name.strip("_."):
            raise ValueError("Snapshot name must contain valid characters")
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        for existing_p in self.snapshot_dir.glob("snap_*.json"):
            parts = existing_p.stem.split("_", 2)
            if len(parts) >= 2 and parts[1].isdigit():
                self._snapshot_counter = max(self._snapshot_counter, int(parts[1]))
        snap_root = self.snapshot_dir.resolve()
        while True:
            self._snapshot_counter += 1
            snap_id = f"snap_{self._snapshot_counter:04d}_{safe_name}"
            snap_path = (self.snapshot_dir / f"{snap_id}.json").resolve()
            if snap_root not in snap_path.parents:
                raise ValueError(f"Snapshot path escapes snapshot directory: {name!r}")
            if snap_id not in self._snapshots and not snap_path.exists():
                break
        payload = {
            "snap_id": snap_id,
            "name": raw_name,
            "state": self._capture_state(),
        }
        self._snapshots[snap_id] = copy.deepcopy(payload)
        snap_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8"
        )
        return snap_id

    def restore_snapshot(self, snap_id: str) -> dict[str, Any]:
        if not isinstance(snap_id, str) or not snap_id.strip():
            raise KeyError(f"Unknown workspace snapshot: {snap_id!r}")
        snap = self._snapshots.get(snap_id)
        if snap is None:
            snap_root = self.snapshot_dir.resolve()
            disk_path = (self.snapshot_dir / f"{snap_id}.json").resolve()
            if snap_root not in disk_path.parents:
                raise ValueError(
                    f"Snapshot id escapes snapshot directory: {snap_id!r}"
                )
            if disk_path.exists():
                snap = json.loads(disk_path.read_text(encoding="utf-8"))
                self._snapshots[snap_id] = snap
            else:
                raise KeyError(f"Unknown workspace snapshot: {snap_id!r}")
        self._push_undo(f"restore_snapshot:{snap_id}")
        self._restore_state(snap["state"])
        return {
            "snap_id": snap_id,
            "name": snap["name"],
            "doc_count": len(self._docs),
        }

    # ------------------------------------------------------------------
    # BeOS BFS Typed Attributes & Safe AST Predicate Query
    # ------------------------------------------------------------------

    def index_bfs_doc(self, doc_name: str, attrs: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(doc_name, str) or not doc_name.strip():
            raise ValueError("doc_name must be a non-empty string")
        if not isinstance(attrs, dict):
            raise TypeError("attrs must be a dict")
        clean_name = doc_name.strip()
        record: dict[str, Any] = {
            "doc_name": clean_name,
            "name": clean_name,
            "BEOS:TYPE": str(attrs.get("BEOS:TYPE", "application/x-zoe-doc")),
        }
        for k, v in attrs.items():
            record[str(k)] = copy.deepcopy(v)
        self._bfs_docs[clean_name] = record
        self.isam.insert(clean_name, record)
        return copy.deepcopy(record)

    def bfs_query(self, predicate: str) -> list[dict[str, Any]]:
        normalized = _preprocess_bfs_predicate(predicate)
        try:
            tree = ast.parse(normalized, mode="eval")
        except SyntaxError as exc:
            raise ValueError(f"Invalid BFS query syntax: {exc}") from exc
        _validate_bfs_ast(tree)

        matches: list[dict[str, Any]] = []
        for doc_name in sorted(self._bfs_docs):
            rec = self._bfs_docs[doc_name]
            if bool(_eval_bfs_ast(tree, rec)):
                matches.append(copy.deepcopy(rec))
        return matches

    def summary(self) -> dict[str, Any]:
        return {
            "workspace": str(self.workspace),
            "drives": list(self.drives.keys()),
            "configured_apps": len(self.app_bindings),
            "open_docs": sum(1 for d in self._docs.values() if d["state"] == "open"),
            "total_docs": len(self._docs),
            "undo_depth": len(self._undo_stack),
            "snapshots": len(self._snapshots),
            "bfs_indexed": len(self._bfs_docs),
            "output_queue": len(self._output_queue),
            "active_font": self.font_manager.get_active_font().name,
        }
