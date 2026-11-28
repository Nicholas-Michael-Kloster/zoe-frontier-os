"""GEM Desktop Publisher Release 2 (F15) — Multi-column frames, pouring, .STY/.PUB/.GMP."""

from __future__ import annotations

import copy
import datetime
import html
import json
import pathlib
import re
from typing import Any, Sequence

from zoe_frontier_os.core.fontware import FontManager
from zoe_frontier_os.core.vdi import (
    ALI_CENTER,
    ALI_LEFT,
    ALI_RIGHT,
    ALI_TOP,
    FIS_HOLLOW,
    FIS_SOLID,
    LT_DASH,
    LT_SOLID,
    MD_REPLACE,
    TXT_NORMAL,
    TXT_SKEWED,
    TXT_THICKENED,
    TXT_UNDERLINED,
    VDIWorkstation,
    decode_gem_img,
    decode_gem_metafile,
)


VALID_FRAME_KINDS: tuple[str, ...] = ("text", "gem", "img", "graphic", "rect")
_TRIPLE_SPACE_RE = re.compile(r" {3,}")
_INLINE_TAG_RE = re.compile(r"<(B|I|U|N|S\d+|C\d+|F\d+)>")


class PublisherDocument:
    """GEM Desktop Publisher Rel. 2 document (.PUB/.GWD) with .STY/.STL style sheets."""

    def __init__(
        self,
        page_width: int = 400,
        page_height: int = 520,
        font_manager: FontManager | None = None,
    ) -> None:
        if int(page_width) <= 0 or int(page_height) <= 0:
            raise ValueError("Publisher page dimensions must be positive")
        self.page_width: int = int(page_width)
        self.page_height: int = int(page_height)
        self.font_manager: FontManager = (
            font_manager if font_manager is not None else FontManager()
        )
        self.pages: dict[int, list[str]] = {}
        self.frames: dict[str, dict[str, Any]] = {}
        self.links: dict[str, str] = {}
        self.styles: dict[str, dict[str, Any]] = {
            "Body Text": {
                "font": "ZoeMono",
                "size": 10,
                "bold": False,
                "italic": False,
                "underline": False,
                "color": 1,
                "align": "left",
                "left_indent": 0,
                "right_indent": 0,
                "first_line_indent": 0,
                "line_space": 2,
                "space_above": 0,
                "space_below": 0,
                "ignore_space_above": False,
                "tracking_pct": 0,
                "kerning_pct": 0,
                "hyphenation": False,
                "text_grid": False,
                "decimal_tab_char": ".",
                "tabs": [],
            }
        }
        self.header: str = ""
        self.footer: str = ""
        self.odd_header: str | None = None
        self.even_header: str | None = None
        self.odd_footer: str | None = None
        self.even_footer: str | None = None
        self.start_page_number: int = 1
        self.warnings: list[str] = []
        self.hyphen_exceptions: dict[str, Any] = {}
        self._next_frame_seq: int = 1

    def add_frame(
        self,
        page: int,
        rect: tuple[int, int, int, int],
        kind: str,
        content_or_ref: str = "",
        *,
        columns: int = 1,
        gutter: int = 8,
        overlay: str = "opaque",
        repeat_header: bool = False,
        fit_mode: str = "best_fit",
        scale_pct: float = 100.0,
        h_align: int = 0,
        v_align: int = 0,
        style: str = "Body Text",
    ) -> str:
        if not isinstance(page, int) or isinstance(page, bool) or page < 1:
            raise ValueError(f"Page number must be an integer >= 1, got {page!r}")
        if not isinstance(rect, (tuple, list)) or len(rect) != 4:
            raise ValueError("Frame rect must be a 4-tuple (x1, y1, x2, y2)")
        x1, y1, x2, y2 = (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))
        if x2 <= x1 or y2 <= y1:
            raise ValueError(f"Invalid frame rect {rect!r}: requires x2 > x1 and y2 > y1")
        k = str(kind).strip().lower()
        if k not in VALID_FRAME_KINDS:
            raise ValueError(
                f"Invalid frame kind {kind!r}; expected one of {VALID_FRAME_KINDS}"
            )
        ov = str(overlay).strip().lower()
        if ov not in ("opaque", "transparent"):
            raise ValueError("overlay must be 'opaque' or 'transparent'")
        fm = str(fit_mode).strip().lower()
        if fm not in ("best_fit", "maintain"):
            raise ValueError("fit_mode must be 'best_fit' or 'maintain'")

        fid = f"f{self._next_frame_seq}"
        self._next_frame_seq += 1
        self.frames[fid] = {
            "id": fid,
            "page": page,
            "rect": [x1, y1, x2, y2],
            "kind": k,
            "content": str(content_or_ref),
            "columns": max(1, int(columns)),
            "gutter": max(0, int(gutter)),
            "overlay": ov,
            "repeat_header": bool(repeat_header),
            "fit_mode": "maintain" if repeat_header else fm,
            "scale_pct": float(scale_pct),
            "h_align": int(h_align),
            "v_align": int(v_align),
            "style": str(style),
        }
        self.pages.setdefault(page, []).append(fid)
        return fid

    def link_frames(self, src_id: str, dst_id: str) -> None:
        if src_id not in self.frames or dst_id not in self.frames:
            raise KeyError("Both source and destination frames must exist")
        if src_id == dst_id:
            raise ValueError("Cannot link a frame to itself")
        # Detect cycle
        cur: str | None = dst_id
        visited: set[str] = {src_id}
        while cur is not None:
            if cur in visited:
                raise ValueError("Linking frames would create a cycle")
            visited.add(cur)
            cur = self.links.get(cur)
        self.links[src_id] = dst_id

    def _expand_frame_chain(self, frame_ids: Sequence[str]) -> list[str]:
        valid_ids: list[str] = []
        seen_input: set[str] = set()
        for fid in frame_ids:
            if fid in self.frames and fid not in seen_input:
                seen_input.add(fid)
                valid_ids.append(fid)
        valid_set = set(valid_ids)
        non_roots: set[str] = set()
        for fid in valid_ids:
            cur = self.links.get(fid)
            visited_cycle: set[str] = {fid}
            while cur is not None and cur not in visited_cycle:
                visited_cycle.add(cur)
                if cur in valid_set:
                    non_roots.add(cur)
                cur = self.links.get(cur)
        roots = [fid for fid in valid_ids if fid not in non_roots]
        # Sort roots by top-left-then-leftmost rule; explicit links govern downstream order
        sorted_roots = sorted(
            roots,
            key=lambda fid: (
                self.frames[fid]["page"],
                self.frames[fid]["rect"][1],
                self.frames[fid]["rect"][0],
            ),
        )
        ordered: list[str] = []
        seen: set[str] = set()
        for fid in sorted_roots:
            cur: str | None = fid
            while cur is not None and cur not in seen:
                if cur in self.frames:
                    seen.add(cur)
                    ordered.append(cur)
                cur = self.links.get(cur)
        return ordered

    def _frame_capacity(self, fid: str, style_name: str | None = None) -> tuple[int, int]:
        fr = self.frames[fid]
        x1, y1, x2, y2 = fr["rect"]
        st_name = style_name or fr.get("style", "Body Text")
        st = self.styles.get(st_name, self.styles["Body Text"])
        sz = max(6, int(st.get("size", 10)))
        track_pct = float(st.get("tracking_pct", 0))
        kern_pct = float(st.get("kerning_pct", 0))
        eff_scale = max(0.5, 1.0 + (track_pct + 0.25 * kern_pct) / 100.0)
        char_w = max(4, int(round(sz * 0.6 * eff_scale)))
        line_h = max(10, int(round(sz + st.get("line_space", 2))))
        cols = max(1, int(fr.get("columns", 1)))
        gutter = max(0, int(fr.get("gutter", 8)))
        left_indent = max(0, int(st.get("left_indent", 0)))
        right_indent = max(0, int(st.get("right_indent", 0)))
        inner_w = max(0, (x2 - x1 - 8) - (cols - 1) * gutter)
        col_w = max(char_w, (inner_w // cols) - left_indent - right_indent)
        inner_h = max(0, y2 - y1 - 8)
        cols_chars = max(1, col_w // char_w)
        lines_per_col = max(1, inner_h // line_h)
        return cols_chars, lines_per_col * cols

    def _lookup_hyphen_syllables(self, tok: str) -> list[str] | None:
        if not self.hyphen_exceptions or not tok:
            return None
        stripped = tok.rstrip(".,;:!?\"')]>")
        trailing = tok[len(stripped):]
        for cand in (tok, tok.lower(), stripped, stripped.lower()):
            if cand in self.hyphen_exceptions:
                raw_exc = self.hyphen_exceptions[cand]
                if isinstance(raw_exc, str):
                    parts = [p for p in raw_exc.split("-") if p]
                elif isinstance(raw_exc, (list, tuple)):
                    parts = [str(p) for p in raw_exc if str(p)]
                else:
                    return None
                if len(parts) >= 2:
                    # Slice original token to preserve exact casing & punctuation
                    out: list[str] = []
                    pos = 0
                    for p in parts:
                        seg = tok[pos : pos + len(p)]
                        if not seg:
                            break
                        out.append(seg)
                        pos += len(p)
                    if out and pos <= len(tok):
                        if pos < len(tok):
                            out[-1] = out[-1] + tok[pos:]
                        elif trailing and not cand.endswith(trailing):
                            pass
                        return out
        return None

    def _hyphenate_token(
        self,
        tok: str,
        avail: int,
        syllables: list[str] | None = None,
        *,
        allow_fallback: bool = True,
    ) -> tuple[str, str, list[str] | None] | None:
        if avail < 2 or len(tok) < 2:
            return None
        sylls = syllables if syllables is not None else self._lookup_hyphen_syllables(tok)
        if sylls and len(sylls) >= 2:
            best_k = 0
            acc = 0
            for k in range(len(sylls) - 1):
                acc += len(sylls[k])
                if acc + 1 <= avail:
                    best_k = k + 1
                else:
                    break
            if best_k > 0:
                part = "".join(sylls[:best_k]) + "-"
                rem_sylls = sylls[best_k:]
                rest = "".join(rem_sylls)
                return part, rest, (rem_sylls if len(rem_sylls) >= 2 else None)
            if not allow_fallback:
                return None
        if allow_fallback and avail >= 4:
            return tok[: avail - 1] + "-", tok[avail - 1 :], None
        return None

    def pour_text(
        self,
        frame_ids: Sequence[str],
        text: str,
        style: str | None = None,
    ) -> dict[str, Any]:
        chain = self._expand_frame_chain(frame_ids)
        if not chain:
            raise ValueError("pour_text requires at least one valid frame ID")

        # 3+ consecutive spaces convert to Tab per GEM DTP Rel. 2
        normalized = _TRIPLE_SPACE_RE.sub("\t", str(text))
        tokens = [m.group(0) for m in re.finditer(r"\n|\t|[^\s]+", normalized)]
        syllable_map: dict[int, list[str]] = {}
        idx = 0
        placed_chars = 0
        frame_texts: dict[str, str] = {}
        warnings: list[str] = []

        for fid in chain:
            fr = self.frames[fid]
            if style is not None:
                fr["style"] = style
            max_cols, max_lines = self._frame_capacity(fid, style)
            st = self.styles.get(fr.get("style", "Body Text"), self.styles["Body Text"])
            sz = max(8, int(st.get("size", 10)))
            line_h = max(10, int(sz + st.get("line_space", 2)))
            space_above = max(0, int(st.get("space_above", 0)))
            space_below = max(0, int(st.get("space_below", 0)))
            ignore_space_above = bool(st.get("ignore_space_above", False))
            text_grid = bool(st.get("text_grid", False))
            cols = max(1, int(fr.get("columns", 1)))
            first_line_indent = int(st.get("first_line_indent", 0))
            if first_line_indent > 0:
                sz_cap = max(6, int(st.get("size", 10)))
                track_pct = float(st.get("tracking_pct", 0))
                kern_pct = float(st.get("kerning_pct", 0))
                eff_scale = max(0.5, 1.0 + (track_pct + 0.25 * kern_pct) / 100.0)
                char_w = max(4, int(round(sz_cap * 0.6 * eff_scale)))
                gutter = max(0, int(fr.get("gutter", 8)))
                left_indent = max(0, int(st.get("left_indent", 0)))
                right_indent = max(0, int(st.get("right_indent", 0)))
                fx1_r, _, fx2_r, _ = fr["rect"]
                inner_w = max(0, (fx2_r - fx1_r - 8) - (cols - 1) * gutter)
                first_col_w = max(
                    char_w,
                    (inner_w // cols) - left_indent - right_indent - first_line_indent,
                )
                first_line_max_cols = max(1, first_col_w // char_w)
            else:
                first_line_max_cols = max_cols
            _, fy1, _, fy2 = fr["rect"]
            use_exact_y = text_grid or space_above > 0 or space_below > 0
            col_idx = 0
            cy = fy1 + 2
            at_col_top = True

            def _can_fit_line(is_p_start: bool) -> bool:
                nonlocal col_idx, cy, at_col_top
                if not use_exact_y:
                    return len(lines) < max_lines
                y_try = cy + (
                    space_above
                    if (is_p_start and not (ignore_space_above and at_col_top))
                    else 0
                )
                if text_grid:
                    rem = y_try % line_h
                    if rem != 0:
                        y_try += line_h - rem
                if y_try + sz <= fy2:
                    cy = y_try
                    return True
                if col_idx + 1 < cols:
                    next_col = col_idx + 1
                    y_try = (fy1 + 2) + (
                        space_above if (is_p_start and not ignore_space_above) else 0
                    )
                    if text_grid:
                        rem = y_try % line_h
                        if rem != 0:
                            y_try += line_h - rem
                    if y_try + sz <= fy2:
                        col_idx = next_col
                        cy = y_try
                        at_col_top = True
                        return True
                return False

            def _commit_line(line_txt: str, is_p_start: bool, is_p_end: bool) -> None:
                nonlocal cy, at_col_top
                lines.append(line_txt)
                para_starts.append(is_p_start)
                if use_exact_y:
                    cy += line_h + (space_below if is_p_end else 0)
                    at_col_top = False

            lines: list[str] = []
            para_starts: list[bool] = []
            cur_line = ""
            cur_is_para_start = True
            line_start_idx = idx
            while idx < len(tokens):
                tok = tokens[idx]
                line_max_cols = first_line_max_cols if cur_is_para_start else max_cols
                if tok == "\n":
                    if not _can_fit_line(cur_is_para_start):
                        break
                    _commit_line(cur_line, cur_is_para_start, True)
                    cur_line = ""
                    cur_is_para_start = True
                    idx += 1
                    line_start_idx = idx
                    if not use_exact_y and len(lines) >= max_lines:
                        break
                    continue
                if tok == "\t":
                    if not cur_line:
                        line_start_idx = idx
                        cur_line = "\t"
                        idx += 1
                    elif len(cur_line) + 1 <= line_max_cols:
                        cur_line += "\t"
                        idx += 1
                    else:
                        if not _can_fit_line(cur_is_para_start):
                            break
                        _commit_line(cur_line, cur_is_para_start, False)
                        cur_line = ""
                        cur_is_para_start = False
                        line_start_idx = idx
                        if not use_exact_y and len(lines) >= max_lines:
                            break
                    continue
                if len(tok) > line_max_cols:
                    if len(tok) <= max_cols:
                        if cur_line:
                            if not _can_fit_line(cur_is_para_start):
                                break
                            _commit_line(cur_line, cur_is_para_start, False)
                            cur_line = ""
                            cur_is_para_start = False
                            line_start_idx = idx
                            if not use_exact_y and len(lines) >= max_lines:
                                break
                            continue
                        if st.get("hyphenation") and line_max_cols >= 4:
                            hyph = self._hyphenate_token(
                                tok,
                                line_max_cols,
                                syllables=syllable_map.get(idx),
                                allow_fallback=True,
                            )
                            if hyph is not None:
                                part, rest, rem_sylls = hyph
                                if not _can_fit_line(cur_is_para_start):
                                    break
                                _commit_line(part, cur_is_para_start, False)
                                cur_is_para_start = False
                                tokens[idx] = rest
                                line_start_idx = idx
                                if rem_sylls is not None:
                                    syllable_map[idx] = rem_sylls
                                else:
                                    syllable_map.pop(idx, None)
                                if not use_exact_y and len(lines) >= max_lines:
                                    break
                                continue
                        line_start_idx = idx
                        cur_line = tok
                        syllable_map.pop(idx, None)
                        idx += 1
                        continue
                    # Try hyphenation or emit warning
                    if st.get("hyphenation") and max_cols >= 4:
                        if cur_line:
                            if not _can_fit_line(cur_is_para_start):
                                break
                            _commit_line(cur_line, cur_is_para_start, False)
                            cur_line = ""
                            cur_is_para_start = False
                            line_start_idx = idx
                            if not use_exact_y and len(lines) >= max_lines:
                                break
                        hyph = self._hyphenate_token(
                            tok,
                            max_cols,
                            syllables=syllable_map.get(idx),
                            allow_fallback=True,
                        )
                        if hyph is not None:
                            part, rest, rem_sylls = hyph
                            if not _can_fit_line(cur_is_para_start):
                                break
                            _commit_line(part, cur_is_para_start, False)
                            cur_is_para_start = False
                            tokens[idx] = rest
                            line_start_idx = idx
                            if rem_sylls is not None:
                                syllable_map[idx] = rem_sylls
                            else:
                                syllable_map.pop(idx, None)
                            if not use_exact_y and len(lines) >= max_lines:
                                break
                            continue
                    warnings.append("Word too long for line")
                    self.warnings.append("Word too long for line")
                    if cur_line:
                        if _can_fit_line(cur_is_para_start):
                            _commit_line(cur_line, cur_is_para_start, False)
                        else:
                            idx = line_start_idx
                        cur_line = ""
                    break
                if not cur_line:
                    line_start_idx = idx
                    cand = tok
                elif cur_line.endswith("\t"):
                    cand = f"{cur_line}{tok}"
                else:
                    cand = f"{cur_line} {tok}"
                if len(cand) <= line_max_cols:
                    cur_line = cand
                    syllable_map.pop(idx, None)
                    idx += 1
                else:
                    if st.get("hyphenation") and cur_line and not cur_line.endswith("\t"):
                        avail_end = line_max_cols - len(cur_line) - 1
                        if avail_end >= 4 and (
                            syllable_map.get(idx) is not None
                            or self._lookup_hyphen_syllables(tok) is not None
                        ):
                            hyph = self._hyphenate_token(
                                tok,
                                avail_end,
                                syllables=syllable_map.get(idx),
                                allow_fallback=False,
                            )
                            if hyph is not None:
                                part, rest, rem_sylls = hyph
                                if not _can_fit_line(cur_is_para_start):
                                    break
                                _commit_line(f"{cur_line} {part}", cur_is_para_start, False)
                                cur_line = ""
                                cur_is_para_start = False
                                tokens[idx] = rest
                                line_start_idx = idx
                                if rem_sylls is not None:
                                    syllable_map[idx] = rem_sylls
                                else:
                                    syllable_map.pop(idx, None)
                                if not use_exact_y and len(lines) >= max_lines:
                                    break
                                continue
                    if not _can_fit_line(cur_is_para_start):
                        break
                    _commit_line(cur_line, cur_is_para_start, False)
                    cur_line = ""
                    cur_is_para_start = False
                    line_start_idx = idx
                    if not use_exact_y and len(lines) >= max_lines:
                        break
            if cur_line:
                if (use_exact_y or len(lines) < max_lines) and _can_fit_line(
                    cur_is_para_start
                ):
                    _commit_line(cur_line, cur_is_para_start, True)
                else:
                    idx = line_start_idx
            frame_str = "\n".join(lines)
            fr["content"] = frame_str
            fr["_para_starts"] = para_starts
            frame_texts[fid] = frame_str
            placed_chars += len(frame_str)

        if idx < len(tokens):
            rem_parts: list[str] = []
            for t in tokens[idx:]:
                if t in ("\n", "\t") or not rem_parts or rem_parts[-1] in ("\n", "\t"):
                    rem_parts.append(t)
                else:
                    rem_parts.append(" " + t)
            remaining = "".join(rem_parts)
        else:
            remaining = ""
        overflow = bool(remaining)
        return {
            "overflow": overflow,
            "placed_chars": placed_chars,
            "remaining_text": remaining,
            "frame_texts": frame_texts,
            "warnings": warnings,
        }

    def apply_style(self, style_name: str, props: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(style_name, str) or not style_name.strip():
            raise ValueError("Style name must be a non-empty string")
        base = copy.deepcopy(self.styles.get(style_name, self.styles["Body Text"]))
        if props:
            base.update(copy.deepcopy(props))
        self.styles[style_name] = base
        return copy.deepcopy(base)

    def delete_style(self, style_name: str) -> None:
        if style_name == "Body Text":
            raise ValueError("Cannot delete base style 'Body Text'")
        if style_name not in self.styles:
            raise KeyError(f"Unknown style {style_name!r}")
        del self.styles[style_name]
        for fr in self.frames.values():
            if fr.get("style") == style_name:
                fr["style"] = "Body Text"

    def export_sty(self, path: str | pathlib.Path) -> str:
        target = pathlib.Path(path)
        target.write_bytes(
            json.dumps(
                {"format": "ZOE_STY_V1", "styles": self.styles},
                indent=2,
                sort_keys=True,
            ).encode("utf-8")
        )
        return str(target)

    def load_sty(self, path: str | pathlib.Path) -> dict[str, dict[str, Any]]:
        target = pathlib.Path(path)
        try:
            data = json.loads(target.read_bytes().decode("utf-8"))
        except Exception as exc:
            raise ValueError(f"Corrupt .STY file {path!r}: {exc}") from exc
        if not isinstance(data, dict) or data.get("format") != "ZOE_STY_V1":
            raise ValueError("Invalid .STY file format")
        for k, v in data.get("styles", {}).items():
            if isinstance(v, dict):
                self.styles[str(k)] = copy.deepcopy(v)
        return copy.deepcopy(self.styles)

    def set_header(self, text: str, odd_even: str | None = None) -> None:
        if odd_even == "odd":
            self.odd_header = str(text)
        elif odd_even == "even":
            self.even_header = str(text)
        else:
            self.header = str(text)

    def set_footer(self, text: str, odd_even: str | None = None) -> None:
        if odd_even == "odd":
            self.odd_footer = str(text)
        elif odd_even == "even":
            self.even_footer = str(text)
        else:
            self.footer = str(text)

    def _substitute_tokens(self, text: str, page: int, lastpage: int) -> str:
        now = datetime.datetime(2026, 11, 27, 12, 0, 0)
        out = str(text)
        out = out.replace("<$page>", str(page))
        out = out.replace("<$lastpage>", str(lastpage))
        out = out.replace("<$dateSUSA>", now.strftime("%m/%d/%y"))
        out = out.replace("<$dateFUSA>", now.strftime("%B %d, %Y"))
        out = out.replace("<$dateSEUR>", now.strftime("%d/%m/%y"))
        out = out.replace("<$time24>", now.strftime("%H:%M"))
        return out

    @staticmethod
    def _parse_embedded_codes(text: str, default_style: str) -> tuple[str, str, int]:
        """Parse leading @STYLE = tag and inline <B>/<I>/<U>/<N> markers."""
        eff = TXT_NORMAL
        st_name = default_style
        clean = text
        if clean.startswith("@@"):
            clean = clean[1:]
        elif clean.startswith("@") and "=" in clean:
            tag, rest = clean[1:].split("=", 1)
            st_name = tag.strip() or default_style
            clean = rest.lstrip()
        for m in _INLINE_TAG_RE.finditer(clean):
            code = m.group(1)
            if code == "B":
                eff |= TXT_THICKENED
            elif code == "I":
                eff |= TXT_SKEWED
            elif code == "U":
                eff |= TXT_UNDERLINED
            elif code == "N":
                eff = TXT_NORMAL
        clean = _INLINE_TAG_RE.sub("", clean).replace("<<", "<")
        return st_name, clean, eff

    def render_page_strings(self, page: int) -> dict[str, Any]:
        last_page_idx = max(self.pages.keys()) if self.pages else 1
        offset = int(self.start_page_number) - 1
        disp_page = page + offset
        disp_lastpage = last_page_idx + offset
        is_odd = (disp_page % 2) == 1
        hdr_raw = (
            self.odd_header
            if (is_odd and self.odd_header is not None)
            else (self.even_header if (not is_odd and self.even_header is not None) else self.header)
        )
        ftr_raw = (
            self.odd_footer
            if (is_odd and self.odd_footer is not None)
            else (self.even_footer if (not is_odd and self.even_footer is not None) else self.footer)
        )
        hdr = self._substitute_tokens(hdr_raw, disp_page, disp_lastpage)
        ftr = self._substitute_tokens(ftr_raw, disp_page, disp_lastpage)
        frame_strs: list[str] = []
        for fid in self.pages.get(page, []):
            fr = self.frames[fid]
            if fr["kind"] == "text":
                frame_strs.append(self._substitute_tokens(fr["content"], disp_page, disp_lastpage))
        return {
            "page": disp_page,
            "lastpage": disp_lastpage,
            "header": hdr,
            "footer": ftr,
            "frames": frame_strs,
        }

    def _layout_text_lines(
        self,
        fr: dict[str, Any],
        st: dict[str, Any],
        clean_txt: str,
        fx1: int,
        fy1: int,
        fx2: int,
        fy2: int,
    ) -> list[tuple[int, int, int, int, int, int, int, str]]:
        """Compute (col_idx, col_x1, col_x2, line_x1, eff_x1, eff_x2, cy, line) across columns."""
        sz = max(8, int(st.get("size", 10)))
        line_h = max(10, int(sz + st.get("line_space", 2)))
        cols = max(1, int(fr.get("columns", 1)))
        gutter = max(0, int(fr.get("gutter", 8)))
        frame_inner_x1 = fx1 + 2
        frame_inner_x2 = fx2 - 2
        avail_w = max(1, frame_inner_x2 - frame_inner_x1)
        col_w = max(4.0, (avail_w - gutter * (cols - 1)) / float(cols))
        left_indent = max(0, int(st.get("left_indent", 0)))
        right_indent = max(0, int(st.get("right_indent", 0)))
        first_line_indent = int(st.get("first_line_indent", 0))
        space_above = max(0, int(st.get("space_above", 0)))
        space_below = max(0, int(st.get("space_below", 0)))
        ignore_space_above = bool(st.get("ignore_space_above", False))
        text_grid = bool(st.get("text_grid", False))

        raw_lines = clean_txt.splitlines() or [""]
        para_starts = fr.get("_para_starts")
        if not isinstance(para_starts, list) or len(para_starts) != len(raw_lines):
            para_starts = [True] * len(raw_lines)

        placed: list[tuple[int, int, int, int, int, int, int, str]] = []
        col_idx = 0
        cy = fy1 + 2
        at_col_top = True

        for idx, line in enumerate(raw_lines):
            is_para_start = bool(para_starts[idx])
            next_is_para_start = (
                bool(para_starts[idx + 1]) if idx + 1 < len(raw_lines) else False
            )
            if is_para_start and not (ignore_space_above and at_col_top):
                cy += space_above
            if text_grid:
                rem = cy % line_h
                if rem != 0:
                    cy += line_h - rem
            if cy + sz > fy2:
                if col_idx + 1 < cols:
                    col_idx += 1
                    cy = fy1 + 2
                    at_col_top = True
                    if is_para_start and not ignore_space_above:
                        cy += space_above
                    if text_grid:
                        rem = cy % line_h
                        if rem != 0:
                            cy += line_h - rem
                    if cy + sz > fy2:
                        break
                else:
                    break

            col_x1_f = frame_inner_x1 + col_idx * (col_w + gutter)
            col_x2_f = col_x1_f + col_w
            col_x1 = int(round(col_x1_f))
            col_x2 = int(round(col_x2_f))
            eff_x1 = min(col_x2 - 4, col_x1 + left_indent)
            eff_x2 = max(eff_x1 + 4, col_x2 - right_indent)
            indent_x = eff_x1 + first_line_indent if is_para_start else eff_x1
            line_x1 = max(col_x1, min(eff_x2 - 4, indent_x))
            placed.append((col_idx, col_x1, col_x2, line_x1, eff_x1, eff_x2, cy, line))

            cy += line_h
            if next_is_para_start:
                cy += space_below
            at_col_top = False

        return placed

    def render_to_vdi(self, page: int, ws: VDIWorkstation) -> dict[str, Any]:
        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_clip(False)
        ws.vs_bkcolor(0)
        ws.v_clrwk()

        page_strings = self.render_page_strings(page)
        warnings: list[str] = []
        missing_files: list[str] = []

        try:
            ws.vst_font("ZoeMono")
        except KeyError:
            pass
        ws.vst_color(1)
        ws.vst_height(10)
        ws.vst_alignment(ALI_CENTER, ALI_TOP)
        if page_strings["header"]:
            ws.v_gtext(ws.width // 2, 4, page_strings["header"])
        if page_strings["footer"]:
            ws.v_gtext(ws.width // 2, max(12, ws.height - 14), page_strings["footer"])

        # Collect frames on this page + repeating header frames
        frame_ids = list(self.pages.get(page, []))
        for fid, fr in self.frames.items():
            if fr.get("repeat_header") and fr["page"] != page and fid not in frame_ids:
                frame_ids.append(fid)

        rendered_count = 0
        for fid in frame_ids:
            fr = self.frames[fid]
            x1, y1, x2, y2 = fr["rect"]
            fx1 = max(0, min(ws.width - 2, x1))
            fy1 = max(0, min(ws.height - 2, y1))
            fx2 = max(fx1 + 2, min(ws.width - 1, x2))
            fy2 = max(fy1 + 2, min(ws.height - 1, y2))

            kind = fr["kind"]
            if kind == "text":
                ws.vs_clip(True, (fx1, fy1, fx2, fy2))
                raw_txt = self._substitute_tokens(
                    fr["content"], page_strings["page"], page_strings["lastpage"]
                )
                st_name, clean_txt, inline_eff = self._parse_embedded_codes(
                    raw_txt, fr.get("style", "Body Text")
                )
                st = self.styles.get(st_name, self.styles["Body Text"])
                try:
                    ws.vst_font(st.get("font", "ZoeMono"))
                except KeyError:
                    ws.vst_font("ZoeMono")
                sz = max(8, int(st.get("size", 10)))
                ws.vst_height(sz)
                ws.vst_color(int(st.get("color", 1)))
                eff = inline_eff
                if st.get("bold"):
                    eff |= TXT_THICKENED
                if st.get("italic"):
                    eff |= TXT_SKEWED
                if st.get("underline"):
                    eff |= TXT_UNDERLINED
                ws.vst_effects(eff)

                align = str(st.get("align", "left")).strip().lower()
                is_justified = align in ("justified", "justify")
                h_al = (
                    ALI_CENTER
                    if align == "center"
                    else (ALI_RIGHT if align == "right" else ALI_LEFT)
                )
                ws.vst_alignment(h_al, ALI_TOP)
                dec_char = str(st.get("decimal_tab_char", ".")) or "."
                raw_tabs = st.get("tabs") or []
                parsed_tabs: list[tuple[int, str]] = []
                for tb in raw_tabs:
                    if isinstance(tb, dict):
                        tpos = int(tb.get("pos", tb.get("x", tb.get("position", 0))))
                        ttype = str(tb.get("type", tb.get("align", tb.get("kind", "left")))).lower()
                    elif isinstance(tb, (tuple, list)) and len(tb) >= 2:
                        tpos = int(tb[0])
                        ttype = str(tb[1]).lower()
                    else:
                        tpos = int(tb)
                        ttype = "left"
                    if ttype not in ("left", "right", "center", "decimal"):
                        ttype = "left"
                    parsed_tabs.append((tpos, ttype))
                parsed_tabs.sort(key=lambda item: item[0])

                track_pct = float(st.get("tracking_pct", 0))
                kern_pct = float(st.get("kerning_pct", 0))
                kern_pairs = {
                    "AV", "AW", "AT", "AY", "VA", "WA", "TA", "YA",
                    "To", "Tr", "Te", "Ty", "LT", "LV", "LW", "LY",
                    "PA", "Yo", "We", "Wo", "FA", "OA", "OV", "OW",
                    "Qu", "V.", "W.", "Y.", "T.", "P.", "av", "va",
                    "wa", "ta", "ya", "te", "to", "ty", "we", "wo",
                }

                def _token_advances(txt: str) -> list[tuple[str, float]]:
                    if not txt:
                        return []
                    try:
                        face = ws.font_manager.get_font(ws.text_font)
                        shaped = ws.font_manager.shape_text(
                            txt, font_name=face.name, ligatures=True
                        )
                        sc = max(1.0, ws.text_height / max(1, face.metrics.cell_h))
                        items = [(tok, float(adv) * sc) for tok, _, adv in shaped]
                    except KeyError:
                        base = float(max(5, int(round(sz * 0.6))))
                        items = [(ch, base) for ch in txt]
                    if track_pct == 0.0 and kern_pct == 0.0:
                        return [(tok, float(int(round(adv)))) for tok, adv in items]
                    out_advs: list[tuple[str, float]] = []
                    n_items = len(items)
                    for i_tok, (tok, base_adv) in enumerate(items):
                        step = base_adv
                        if i_tok + 1 < n_items:
                            if track_pct != 0.0:
                                step += base_adv * (track_pct / 100.0)
                            if kern_pct != 0.0:
                                nxt = items[i_tok + 1][0]
                                if not tok.isspace() and not nxt.isspace():
                                    weight = 0.35 if (tok + nxt) in kern_pairs else 0.18
                                    step += base_adv * weight * (kern_pct / 100.0)
                        out_advs.append((tok, max(2.0, step)))
                    return out_advs

                def _measure_px(txt: str) -> int:
                    return int(round(sum(adv for _, adv in _token_advances(txt))))

                def _draw_styled_text(x_pos: int, y_pos: int, txt: str, align_mode: int) -> None:
                    if not txt:
                        return
                    if track_pct == 0.0 and kern_pct == 0.0:
                        ws.vst_alignment(align_mode, ALI_TOP)
                        ws.v_gtext(x_pos, y_pos, txt)
                        return
                    advs = _token_advances(txt)
                    total_w = sum(adv for _, adv in advs)
                    if align_mode == ALI_CENTER:
                        cur_x = float(x_pos) - total_w * 0.5
                    elif align_mode == ALI_RIGHT:
                        cur_x = float(x_pos) - total_w
                    else:
                        cur_x = float(x_pos)
                    ws.vst_alignment(ALI_LEFT, ALI_TOP)
                    for tok, step in advs:
                        ws.v_gtext(int(round(cur_x)), y_pos, tok)
                        cur_x += step
                    ws.vst_alignment(h_al, ALI_TOP)

                cols = max(1, int(fr.get("columns", 1)))
                raw_lines_all = clean_txt.splitlines() or [""]
                raw_para_starts = fr.get("_para_starts")
                if not isinstance(raw_para_starts, list) or len(raw_para_starts) != len(raw_lines_all):
                    raw_para_starts = [True] * len(raw_lines_all)
                placed = self._layout_text_lines(fr, st, clean_txt, fx1, fy1, fx2, fy2)
                last_col = -1
                for line_idx, (col_idx, col_x1, col_x2, line_x1, eff_x1, eff_x2, cy, line) in enumerate(placed):
                    if cols > 1 and col_idx != last_col:
                        ws.vs_clip(True, (max(fx1, col_x1 - 2), fy1, min(fx2, col_x2), fy2))
                        last_col = col_idx
                    if "\t" in line:
                        segs = line.split("\t")
                        if segs[0]:
                            _draw_styled_text(line_x1, cy, segs[0], ALI_LEFT)
                        last_x = line_x1 + _measure_px(segs[0])
                        for t_idx, seg in enumerate(segs[1:]):
                            if t_idx < len(parsed_tabs):
                                t_pos, t_type = parsed_tabs[t_idx]
                                tab_x = eff_x1 + t_pos
                            else:
                                tab_x = ((last_x - eff_x1) // 48 + 1) * 48 + eff_x1
                                t_type = "left"
                            if not seg:
                                last_x = max(last_x, tab_x)
                                continue
                            seg_w = _measure_px(seg)
                            if t_type == "right":
                                sx = tab_x - seg_w
                            elif t_type == "center":
                                sx = tab_x - seg_w // 2
                            elif t_type == "decimal":
                                if dec_char in seg:
                                    prefix = seg.split(dec_char, 1)[0]
                                    sx = tab_x - _measure_px(prefix)
                                else:
                                    # GEM DTP Rel. 2 p. 5-21: lacks decimal char => right-tabbed
                                    sx = tab_x - seg_w
                            else:
                                sx = tab_x
                            _draw_styled_text(sx, cy, seg, ALI_LEFT)
                            last_x = sx + seg_w
                        ws.vst_alignment(h_al, ALI_TOP)
                    else:
                        is_para_end = (
                            line_idx + 1 >= len(raw_lines_all)
                            or bool(raw_para_starts[line_idx + 1])
                        )
                        target_w = max(1, eff_x2 - line_x1)
                        if (
                            is_justified
                            and not is_para_end
                            and " " in line.strip()
                            and target_w > _measure_px(line)
                        ):
                            if track_pct == 0.0 and kern_pct == 0.0:
                                ws.vst_alignment(ALI_LEFT, ALI_TOP)
                                ws.v_justified(line_x1, cy, line, target_w, 1, 0)
                            else:
                                advs = _token_advances(line)
                                extra_px = float(target_w) - sum(adv for _, adv in advs)
                                space_idxs = [i_t for i_t, (tk, _) in enumerate(advs) if tk.isspace()]
                                if extra_px > 0 and space_idxs:
                                    per_sp = extra_px / len(space_idxs)
                                    advs = [
                                        (tk, adv + (per_sp if tk.isspace() else 0.0))
                                        for tk, adv in advs
                                    ]
                                cur_x = float(line_x1)
                                ws.vst_alignment(ALI_LEFT, ALI_TOP)
                                for tk, step in advs:
                                    ws.v_gtext(int(round(cur_x)), cy, tk)
                                    cur_x += step
                                ws.vst_alignment(h_al, ALI_TOP)
                        else:
                            tx = (
                                (line_x1 + eff_x2) // 2
                                if h_al == ALI_CENTER
                                else (eff_x2 if h_al == ALI_RIGHT else line_x1)
                            )
                            _draw_styled_text(tx, cy, line, h_al)
                ws.vs_clip(False)
                rendered_count += 1

            elif kind in ("gem", "graphic"):
                ref = fr["content"]
                p = pathlib.Path(ref)
                if not ref or not p.exists():
                    msg = f"Missing inline GEM graphic: {ref}"
                    warnings.append(msg)
                    missing_files.append(ref)
                    self.warnings.append(msg)
                    ws.vsl_type(LT_DASH)
                    ws.vsl_color(2)
                    ws.v_rbox(fx1, fy1, fx2, fy2)
                    ws.vsl_type(LT_SOLID)
                else:
                    try:
                        raw = p.read_bytes()
                        parsed_gem = decode_gem_metafile(raw)
                        if fr.get("fit_mode") == "maintain":
                            ex1, ey1, ex2, ey2 = parsed_gem["extents"]
                            nat_w = max(16, (ex2 - ex1 + 1) if ex2 > ex1 else (fx2 - fx1 + 1))
                            nat_h = max(16, (ey2 - ey1 + 1) if ey2 > ey1 else (fy2 - fy1 + 1))
                            sub_ws = VDIWorkstation(
                                nat_w, nat_h, font_manager=self.font_manager
                            )
                            sub_ws.load_gem_bytes(raw)
                            sc = max(0.05, float(fr.get("scale_pct", 100.0)) / 100.0)
                            dw = max(1, int(round(nat_w * sc)))
                            dh = max(1, int(round(nat_h * sc)))
                            ha = int(fr.get("h_align", 0))
                            va = int(fr.get("v_align", 0))
                            dx1, dy1 = fx1 + ha, fy1 + va
                            dx2, dy2 = dx1 + dw - 1, dy1 + dh - 1
                            if dx2 < fx1 or dx1 > fx2 or dy2 < fy1 or dy1 > fy2:
                                msg = "Inline GEM alignment out of frame bounds; reset to 0"
                                warnings.append(msg)
                                self.warnings.append(msg)
                                dx1, dy1 = fx1, fy1
                                dx2, dy2 = dx1 + dw - 1, dy1 + dh - 1
                            ws.vs_clip(True, (fx1, fy1, fx2, fy2))
                            ws.v_cellarray(
                                (dx1, dy1, dx2, dy2),
                                sub_ws.width,
                                sub_ws.height,
                                list(sub_ws.framebuffer),
                            )
                            ws.vs_clip(False)
                        else:
                            sub_ws = VDIWorkstation(
                                max(16, fx2 - fx1 + 1),
                                max(16, fy2 - fy1 + 1),
                                font_manager=self.font_manager,
                            )
                            sub_ws.load_gem_bytes(raw)
                            ws.v_cellarray(
                                (fx1, fy1, fx2, fy2),
                                sub_ws.width,
                                sub_ws.height,
                                list(sub_ws.framebuffer),
                            )
                        rendered_count += 1
                    except Exception as exc:
                        msg = f"Failed loading GEM graphic {ref}: {exc}"
                        warnings.append(msg)
                        missing_files.append(ref)
                        self.warnings.append(msg)

            elif kind == "img":
                ref = fr["content"]
                p = pathlib.Path(ref)
                if not ref or not p.exists():
                    msg = f"Missing inline IMG graphic: {ref}"
                    warnings.append(msg)
                    missing_files.append(ref)
                    self.warnings.append(msg)
                    ws.vsl_type(LT_DASH)
                    ws.vsl_color(2)
                    ws.v_rbox(fx1, fy1, fx2, fy2)
                    ws.vsl_type(LT_SOLID)
                else:
                    try:
                        decoded = decode_gem_img(p.read_bytes())
                        if fr.get("fit_mode") == "maintain":
                            iw = max(1, int(decoded["width"]))
                            ih = max(1, int(decoded["height"]))
                            sc = max(0.05, float(fr.get("scale_pct", 100.0)) / 100.0)
                            dw = max(1, int(round(iw * sc)))
                            dh = max(1, int(round(ih * sc)))
                            ha = int(fr.get("h_align", 0))
                            va = int(fr.get("v_align", 0))
                            dx1, dy1 = fx1 + ha, fy1 + va
                            dx2, dy2 = dx1 + dw - 1, dy1 + dh - 1
                            if dx2 < fx1 or dx1 > fx2 or dy2 < fy1 or dy1 > fy2:
                                msg = "Inline IMG alignment out of frame bounds; reset to 0"
                                warnings.append(msg)
                                self.warnings.append(msg)
                                dx1, dy1 = fx1, fy1
                                dx2, dy2 = dx1 + dw - 1, dy1 + dh - 1
                            ws.vs_clip(True, (fx1, fy1, fx2, fy2))
                            ws.v_cellarray(
                                (dx1, dy1, dx2, dy2),
                                decoded["width"],
                                decoded["height"],
                                list(decoded["pixels"]),
                            )
                            ws.vs_clip(False)
                        else:
                            ws.v_cellarray(
                                (fx1, fy1, fx2, fy2),
                                decoded["width"],
                                decoded["height"],
                                list(decoded["pixels"]),
                            )
                        rendered_count += 1
                    except Exception as exc:
                        msg = f"Failed loading IMG graphic {ref}: {exc}"
                        warnings.append(msg)
                        missing_files.append(ref)
                        self.warnings.append(msg)

            elif kind == "rect":
                ws.vsf_interior(FIS_HOLLOW)
                ws.vsf_perimeter(1)
                ws.vsl_color(1)
                ws.v_rbox(fx1, fy1, fx2, fy2)
                rendered_count += 1

        return {
            "page": page,
            "warnings": warnings,
            "missing_files": missing_files,
            "rendered_frames": rendered_count,
        }

    def export_gem(self, page: int = 1) -> bytes:
        ws = VDIWorkstation(
            self.page_width, self.page_height, font_manager=self.font_manager
        )
        self.render_to_vdi(page, ws)
        return ws.to_gem_bytes()

    def export_multipage_gem(self) -> list[bytes]:
        pnums = sorted(self.pages.keys()) or [1]
        return [self.export_gem(p) for p in pnums]

    def export_svg(self, page: int = 1) -> str:
        pstrings = self.render_page_strings(page)
        parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.page_width}" height="{self.page_height}">'
        ]
        parts.append(
            f'<rect x="0" y="0" width="{self.page_width}" height="{self.page_height}" fill="#ffffff"/>'
        )
        if pstrings["header"]:
            parts.append(
                f'<text x="{self.page_width // 2}" y="14" text-anchor="middle" font-size="10">{html.escape(pstrings["header"])}</text>'
            )
        frame_ids = list(self.pages.get(page, []))
        for fid, fr in self.frames.items():
            if fr.get("repeat_header") and fr["page"] != page and fid not in frame_ids:
                frame_ids.append(fid)
        for fid in frame_ids:
            fr = self.frames[fid]
            x1, y1, x2, y2 = fr["rect"]
            parts.append(
                f'<rect x="{x1}" y="{y1}" width="{x2 - x1}" height="{y2 - y1}" fill="none" stroke="#333333"/>'
            )
            if fr["kind"] == "text":
                raw_txt = self._substitute_tokens(
                    fr["content"], pstrings["page"], pstrings["lastpage"]
                )
                st_name, clean_txt, _inline_eff = self._parse_embedded_codes(
                    raw_txt, fr.get("style", "Body Text")
                )
                st = self.styles.get(st_name, self.styles["Body Text"])
                sz = max(8, int(st.get("size", 10)))
                align = st.get("align", "left")
                placed = self._layout_text_lines(fr, st, clean_txt, x1, y1, x2, y2)
                for _cidx, _cx1, _cx2, line_x1, _ex1, eff_x2, cy, line in placed:
                    if align == "center":
                        tx = (line_x1 + eff_x2) // 2
                        anchor = ' text-anchor="middle"'
                    elif align == "right":
                        tx = eff_x2
                        anchor = ' text-anchor="end"'
                    else:
                        tx = line_x1
                        anchor = ""
                    parts.append(
                        f'<text x="{tx}" y="{cy + sz}"{anchor} font-size="{sz}">{html.escape(line)}</text>'
                    )
            elif fr["kind"] in ("gem", "graphic", "img"):
                parts.append(
                    f'<text x="{x1 + 4}" y="{y1 + 14}" font-size="9" data-repeat="{str(bool(fr.get("repeat_header"))).lower()}">{html.escape(pathlib.Path(fr["content"]).name or fr["kind"])}</text>'
                )
        if pstrings["footer"]:
            parts.append(
                f'<text x="{self.page_width // 2}" y="{self.page_height - 6}" text-anchor="middle" font-size="10">{html.escape(pstrings["footer"])}</text>'
            )
        parts.append("</svg>")
        return "\n".join(parts)

    def export_html(self) -> str:
        pnums = sorted(self.pages.keys()) or [1]
        sections = [
            f'<section data-page="{p}">{self.export_svg(p)}</section>' for p in pnums
        ]
        return "<!DOCTYPE html><html><body>\n" + "\n".join(sections) + "\n</body></html>"

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": "ZOE_PUB_V1",
            "version": 1,
            "page_width": self.page_width,
            "page_height": self.page_height,
            "pages": {str(k): list(v) for k, v in self.pages.items()},
            "frames": copy.deepcopy(self.frames),
            "links": dict(self.links),
            "styles": copy.deepcopy(self.styles),
            "header": self.header,
            "footer": self.footer,
            "odd_header": self.odd_header,
            "even_header": self.even_header,
            "odd_footer": self.odd_footer,
            "even_footer": self.even_footer,
            "start_page_number": self.start_page_number,
            "hyphen_exceptions": copy.deepcopy(self.hyphen_exceptions),
        }

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], font_manager: FontManager | None = None
    ) -> "PublisherDocument":
        if not isinstance(data, dict) or data.get("format") != "ZOE_PUB_V1":
            raise ValueError("Invalid Publisher .PUB payload (expected ZOE_PUB_V1)")
        doc = cls(
            page_width=int(data.get("page_width", 400)),
            page_height=int(data.get("page_height", 520)),
            font_manager=font_manager,
        )
        doc.pages = {int(k): list(v) for k, v in (data.get("pages") or {}).items()}
        doc.frames = copy.deepcopy(data.get("frames") or {})
        doc.links = dict(data.get("links") or {})
        if isinstance(data.get("styles"), dict):
            doc.styles.update(copy.deepcopy(data["styles"]))
        doc.header = str(data.get("header", ""))
        doc.footer = str(data.get("footer", ""))
        doc.odd_header = data.get("odd_header")
        doc.even_header = data.get("even_header")
        doc.odd_footer = data.get("odd_footer")
        doc.even_footer = data.get("even_footer")
        doc.start_page_number = int(data.get("start_page_number", 1))
        raw_hex = data.get("hyphen_exceptions") or {}
        if isinstance(raw_hex, dict):
            doc.hyphen_exceptions = copy.deepcopy(raw_hex)
        max_seq = 0
        for fid in doc.frames:
            if fid.startswith("f") and fid[1:].isdigit():
                max_seq = max(max_seq, int(fid[1:]))
            elif fid.startswith("frame_") and fid.split("_", 1)[1].isdigit():
                max_seq = max(max_seq, int(fid.split("_", 1)[1]))
        doc._next_frame_seq = max(len(doc.frames), max_seq) + 1
        return doc

    def export_pub(self, path: str | pathlib.Path) -> str:
        target = pathlib.Path(path)
        if target.exists():
            bak_suffix = ".gw$" if target.suffix.lower() == ".gwd" else ".bak"
            target.with_suffix(bak_suffix).write_bytes(target.read_bytes())
        target.write_bytes(
            json.dumps(self.to_dict(), indent=2, sort_keys=True).encode("utf-8")
        )
        return str(target)

    save = export_pub

    def load_pub(self, path: str | pathlib.Path) -> "PublisherDocument":
        target = pathlib.Path(path)
        raw = target.read_bytes()
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Corrupt .PUB file {path!r}: {exc}") from exc
        loaded = self.from_dict(data, font_manager=self.font_manager)
        self.page_width = loaded.page_width
        self.page_height = loaded.page_height
        self.pages = loaded.pages
        self.frames = loaded.frames
        self.links = loaded.links
        self.styles = loaded.styles
        self.header = loaded.header
        self.footer = loaded.footer
        self.odd_header = loaded.odd_header
        self.even_header = loaded.even_header
        self.odd_footer = loaded.odd_footer
        self.even_footer = loaded.even_footer
        self.start_page_number = loaded.start_page_number
        self.hyphen_exceptions = loaded.hyphen_exceptions
        self._next_frame_seq = loaded._next_frame_seq
        return self

    load = load_pub
