"""GEM WordChart (F12) — Template-driven presentation word charts for Zoe Frontier OS."""

from __future__ import annotations

import base64
import copy
import json
import pathlib
from typing import Any, Sequence

from zoe_frontier_os.core.fontware import FontManager
from zoe_frontier_os.core.vdi import (
    ALI_CENTER,
    ALI_LEFT,
    ALI_RIGHT,
    ALI_TOP,
    FIS_HOLLOW,
    FIS_SOLID,
    LT_SOLID,
    MD_REPLACE,
    TXT_NORMAL,
    TXT_SKEWED,
    TXT_THICKENED,
    TXT_UNDERLINED,
    VDIWorkstation,
    decode_gem_metafile,
)


class PresentationError(RuntimeError):
    """Base exception for GEM Presentation Team applications."""


WORDCHART_ZONES: tuple[str, ...] = ("title", "column_head", "body", "footer")

VALID_BULLETS: tuple[str, ...] = (
    "none",
    "bullet",
    "circle",
    "square",
    "arrowhead",
    "checkmark",
    "dash",
    "diamond",
    "numbered",
    "lettered",
    "roman",
)

VALID_ALIGNS: tuple[str, ...] = ("left", "center", "right", "decimal")

WORDCHART_TEMPLATES: dict[str, dict[str, Any]] = {
    "title_bullets": {
        "columns": 1,
        "layout": "columnar",
        "max_rows": {"title": 2, "column_head": 1, "body": 26, "footer": 2},
        "defaults": {
            "title": {"size": 28, "bold": True, "italic": True, "align": "center", "bullet": "none"},
            "column_head": {"size": 20, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "body": {"size": 16, "bold": False, "italic": False, "align": "left", "bullet": "bullet"},
            "footer": {"size": 14, "bold": False, "italic": True, "align": "center", "bullet": "none"},
        },
    },
    "title_subtitle": {
        "columns": 1,
        "layout": "columnar",
        "max_rows": {"title": 2, "column_head": 2, "body": 10, "footer": 2},
        "defaults": {
            "title": {"size": 32, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "column_head": {"size": 20, "bold": False, "italic": True, "align": "center", "bullet": "none"},
            "body": {"size": 16, "bold": False, "italic": False, "align": "center", "bullet": "none"},
            "footer": {"size": 12, "bold": False, "italic": True, "align": "center", "bullet": "none"},
        },
    },
    "two_column": {
        "columns": 2,
        "layout": "columnar",
        "max_rows": {"title": 2, "column_head": 1, "body": 26, "footer": 2},
        "defaults": {
            "title": {"size": 28, "bold": True, "italic": True, "align": "center", "bullet": "none"},
            "column_head": {"size": 20, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "body": {"size": 16, "bold": False, "italic": False, "align": "left", "bullet": "bullet"},
            "footer": {"size": 14, "bold": False, "italic": True, "align": "center", "bullet": "none"},
        },
    },
    "three_column": {
        "columns": 3,
        "layout": "columnar",
        "max_rows": {"title": 2, "column_head": 1, "body": 26, "footer": 2},
        "defaults": {
            "title": {"size": 26, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "column_head": {"size": 18, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "body": {"size": 14, "bold": False, "italic": False, "align": "left", "bullet": "dash"},
            "footer": {"size": 12, "bold": False, "italic": True, "align": "center", "bullet": "none"},
        },
    },
    "four_column": {
        "columns": 4,
        "layout": "columnar",
        "max_rows": {"title": 2, "column_head": 1, "body": 26, "footer": 2},
        "defaults": {
            "title": {"size": 24, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "column_head": {"size": 16, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "body": {"size": 14, "bold": False, "italic": False, "align": "left", "bullet": "none"},
            "footer": {"size": 12, "bold": False, "italic": True, "align": "center", "bullet": "none"},
        },
    },
    "numbered_list": {
        "columns": 1,
        "layout": "columnar",
        "max_rows": {"title": 2, "column_head": 1, "body": 26, "footer": 2},
        "defaults": {
            "title": {"size": 28, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "column_head": {"size": 18, "bold": True, "italic": False, "align": "left", "bullet": "none"},
            "body": {"size": 16, "bold": False, "italic": False, "align": "left", "bullet": "numbered"},
            "footer": {"size": 12, "bold": False, "italic": True, "align": "center", "bullet": "none"},
        },
    },
    "outline": {
        "columns": 1,
        "layout": "outline",
        "max_rows": {"title": 2, "column_head": 0, "body": 26, "footer": 2},
        "defaults": {
            "title": {"size": 28, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "column_head": {"size": 18, "bold": True, "italic": False, "align": "left", "bullet": "none"},
            "body": {"size": 16, "bold": False, "italic": False, "align": "left", "bullet": "roman"},
            "footer": {"size": 12, "bold": False, "italic": True, "align": "center", "bullet": "none"},
        },
    },
    "comparison": {
        "columns": 2,
        "layout": "columnar",
        "max_rows": {"title": 2, "column_head": 1, "body": 26, "footer": 2},
        "defaults": {
            "title": {"size": 28, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "column_head": {"size": 20, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "body": {"size": 16, "bold": False, "italic": False, "align": "left", "bullet": "checkmark"},
            "footer": {"size": 12, "bold": False, "italic": True, "align": "center", "bullet": "none"},
        },
    },
    "free_form": {
        "columns": 1,
        "layout": "free_form",
        "max_rows": {"title": 4, "column_head": 4, "body": 26, "footer": 4},
        "defaults": {
            "title": {"size": 24, "bold": True, "italic": False, "align": "left", "bullet": "none"},
            "column_head": {"size": 18, "bold": True, "italic": False, "align": "left", "bullet": "none"},
            "body": {"size": 16, "bold": False, "italic": False, "align": "left", "bullet": "none"},
            "footer": {"size": 12, "bold": False, "italic": False, "align": "left", "bullet": "none"},
        },
    },
    "quote": {
        "columns": 1,
        "layout": "quote",
        "max_rows": {"title": 2, "column_head": 1, "body": 12, "footer": 2},
        "defaults": {
            "title": {"size": 22, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "column_head": {"size": 16, "bold": False, "italic": True, "align": "center", "bullet": "none"},
            "body": {"size": 20, "bold": False, "italic": True, "align": "center", "bullet": "none"},
            "footer": {"size": 16, "bold": True, "italic": False, "align": "right", "bullet": "dash"},
        },
    },
    "blank": {
        "columns": 1,
        "layout": "blank",
        "max_rows": {"title": 4, "column_head": 4, "body": 26, "footer": 4},
        "defaults": {
            "title": {"size": 24, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "column_head": {"size": 18, "bold": True, "italic": False, "align": "center", "bullet": "none"},
            "body": {"size": 16, "bold": False, "italic": False, "align": "left", "bullet": "none"},
            "footer": {"size": 12, "bold": False, "italic": False, "align": "center", "bullet": "none"},
        },
    },
}


def _to_roman(n: int) -> str:
    val = [1000, 900, 500, 400, 100, 90, 50, 40, 10, 9, 5, 4, 1]
    syb = ["M", "CM", "D", "CD", "C", "XC", "L", "XL", "X", "IX", "V", "IV", "I"]
    out = []
    num = max(1, int(n))
    for v, s in zip(val, syb):
        while num >= v:
            out.append(s)
            num -= v
    return "".join(out)


def _format_bullet_prefix(bullet: str, index: int) -> str:
    if bullet == "none":
        return ""
    if bullet in ("bullet", "circle"):
        return "* "
    if bullet == "square":
        return "[] "
    if bullet == "arrowhead":
        return "> "
    if bullet == "checkmark":
        return "+ "
    if bullet == "dash":
        return "- "
    if bullet == "diamond":
        return "<> "
    if bullet == "numbered":
        return f"{index + 1}. "
    if bullet == "lettered":
        ch = chr(ord("A") + (index % 26))
        return f"{ch}. "
    if bullet == "roman":
        return f"{_to_roman(index + 1)}. "
    return ""


class WordChartDoc:
    """GEM WordChart document with templates, Text Zones, Zone Markers, and .WCH/.GEM/.BAK I/O."""

    DEFAULT_ZONE_BANDS: dict[str, tuple[float, float]] = {
        "title": (0.04, 0.18),
        "column_head": (0.20, 0.30),
        "body": (0.32, 0.86),
        "footer": (0.88, 0.96),
    }

    def __init__(
        self,
        orientation: str = "portrait",
        font_manager: FontManager | None = None,
    ) -> None:
        orient = str(orientation).strip().lower()
        if orient not in ("portrait", "landscape"):
            raise ValueError(
                f"Invalid orientation {orientation!r}; expected 'portrait' or 'landscape'"
            )
        self.orientation: str = orient
        self.font_manager: FontManager = (
            font_manager if font_manager is not None else FontManager()
        )
        self.template: str = "title_bullets"
        self.zones: dict[str, Any] = {
            "title": "",
            "column_head": "",
            "body": [],
            "footer": "",
        }
        self.zone_styles: dict[str, dict[str, Any]] = {}
        self.zone_markers: dict[str, tuple[float, float]] = dict(self.DEFAULT_ZONE_BANDS)
        self.ruler: dict[str, int] = {"margin_left": 18, "margin_right": 18}
        self.border_gem: bytes | None = None
        self.warnings: list[str] = []
        self._init_default_styles("title_bullets")

    def _init_default_styles(self, template_name: str) -> None:
        tpl = WORDCHART_TEMPLATES[template_name]
        self.zone_styles = {}
        for z in WORDCHART_ZONES:
            d = tpl["defaults"][z]
            self.zone_styles[z] = {
                "bullet": d["bullet"],
                "border": False,
                "box_thickness": 1,
                "line_above": False,
                "line_below": False,
                "line_match": "field",
                "align": d["align"],
                "font": "ZoeMono",
                "color": 1,
                "bg_color": 0,
                "size": d["size"],
                "bold": d["bold"],
                "italic": d["italic"],
                "underline": False,
            }

    def create_from_template(
        self, template_name: str, zones: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if template_name not in WORDCHART_TEMPLATES:
            raise ValueError(
                f"Unknown WordChart template {template_name!r}; "
                f"expected one of {tuple(WORDCHART_TEMPLATES)}"
            )
        self.template = template_name
        self._init_default_styles(template_name)
        self.zone_markers = dict(self.DEFAULT_ZONE_BANDS)
        self.zones = {
            "title": "",
            "column_head": "",
            "body": [],
            "footer": "",
        }
        if zones:
            for k, v in zones.items():
                if k == "subtitle" and not zones.get("column_head"):
                    self.zones["column_head"] = copy.deepcopy(v)
                else:
                    self.zones[k] = copy.deepcopy(v)
        return {
            "template": self.template,
            "orientation": self.orientation,
            "zones": copy.deepcopy(self.zones),
            "zone_styles": copy.deepcopy(self.zone_styles),
        }

    def set_zone_style(
        self,
        zone_name: str,
        *,
        bullet: str | None = None,
        border: bool | None = None,
        box_thickness: int | None = None,
        line_above: bool | None = None,
        line_below: bool | None = None,
        line_match: str | None = None,
        align: str | None = None,
        font: str | None = None,
        color: int | None = None,
        size: int | None = None,
        bg_color: int | None = None,
        bold: bool | None = None,
        italic: bool | None = None,
        underline: bool | None = None,
    ) -> dict[str, Any]:
        zkey = "column_head" if zone_name == "subtitle" else zone_name
        if zkey not in self.zone_styles:
            if zkey.startswith(("title", "column_head", "body", "footer")):
                base = zkey.split("_")[0] if not zkey.startswith("column_head") else "column_head"
                self.zone_styles[zkey] = copy.deepcopy(self.zone_styles[base])
            else:
                raise ValueError(f"Unknown WordChart zone: {zone_name!r}")

        style = self.zone_styles[zkey]
        if align is not None:
            a = str(align).lower()
            if a not in VALID_ALIGNS:
                raise ValueError(
                    f"Invalid alignment {align!r}; expected one of {VALID_ALIGNS}"
                )
            if a == "decimal" and not zkey.startswith("body"):
                raise ValueError("Decimal alignment is only valid in the 'body' zone")
            style["align"] = a

        if bullet is not None:
            b = str(bullet).lower()
            if b not in VALID_BULLETS:
                raise ValueError(
                    f"Invalid bullet style {bullet!r}; expected one of {VALID_BULLETS}"
                )
            style["bullet"] = b

        if line_match is not None:
            lm = str(line_match).lower()
            if lm not in ("field", "text"):
                raise ValueError("line_match must be 'field' or 'text'")
            if lm == "text":
                raw = self.zones.get(zkey, "")
                has_text = bool(
                    any(str(x).strip() for x in raw)
                    if isinstance(raw, list)
                    else str(raw).strip()
                )
                if not has_text:
                    raise ValueError("Match Text rule requires non-empty field text")
            style["line_match"] = lm

        if border is not None:
            style["border"] = bool(border)
        if box_thickness is not None:
            style["box_thickness"] = max(1, min(4, int(box_thickness)))
        if line_above is not None:
            style["line_above"] = bool(line_above)
        if line_below is not None:
            style["line_below"] = bool(line_below)
        if font is not None:
            style["font"] = str(font)
        if color is not None:
            style["color"] = int(color) & 0xFF
        if bg_color is not None:
            style["bg_color"] = int(bg_color) & 0xFF
        if size is not None:
            style["size"] = max(6, int(size))
        if bold is not None:
            style["bold"] = bool(bold)
        if italic is not None:
            style["italic"] = bool(italic)
        if underline is not None:
            style["underline"] = bool(underline)

        return copy.deepcopy(style)

    def set_zone_markers(
        self,
        zone_name: str,
        top_frac: float,
        bottom_frac: float,
        shift_adjacent: bool = False,
    ) -> tuple[float, float]:
        if zone_name not in WORDCHART_ZONES:
            raise ValueError(f"Unknown WordChart zone: {zone_name!r}")
        if not (0.0 <= top_frac < bottom_frac <= 1.0):
            raise ValueError("Zone markers require 0.0 <= top_frac < bottom_frac <= 1.0")
        old_top, old_bot = self.zone_markers[zone_name]
        self.zone_markers[zone_name] = (float(top_frac), float(bottom_frac))
        if shift_adjacent:
            idx = WORDCHART_ZONES.index(zone_name)
            dt = top_frac - old_top
            db = bottom_frac - old_bot
            if idx > 0 and dt != 0.0:
                prev_z = WORDCHART_ZONES[idx - 1]
                pt, pb = self.zone_markers[prev_z]
                new_pb = max(pt + 0.02, min(top_frac - 0.01, pb + dt))
                self.zone_markers[prev_z] = (pt, new_pb)
            if idx + 1 < len(WORDCHART_ZONES) and db != 0.0:
                next_z = WORDCHART_ZONES[idx + 1]
                nt, nb = self.zone_markers[next_z]
                new_nt = min(nb - 0.02, max(bottom_frac + 0.01, nt + db))
                self.zone_markers[next_z] = (new_nt, nb)
        return self.zone_markers[zone_name]

    def set_ruler_margins(self, margin_left: int, margin_right: int) -> dict[str, int]:
        if margin_left < 0 or margin_right < 0:
            raise ValueError("Margins must be non-negative")
        self.ruler = {"margin_left": int(margin_left), "margin_right": int(margin_right)}
        return dict(self.ruler)

    def attach_border(self, gem_bytes: bytes) -> dict[str, Any]:
        """Attach a .GEM border validating <= 4000 bytes & Color 0 Put-in-Back locator rect."""
        if len(gem_bytes) > 4000:
            raise ValueError(
                f"WordChart .GEM border exceeds 4000-byte limit ({len(gem_bytes)} bytes)"
            )
        parsed = decode_gem_metafile(gem_bytes)
        records = parsed["records"]
        # First drawable element must use Color 0 locator rectangle (bar/recfl/fillarea)
        saw_color0 = False
        has_locator_first = False
        for rec in records:
            if rec.command in (17, 25) and rec.integers:
                saw_color0 = (rec.integers[0] == 0)
            elif rec.command in (9, 114) or (rec.command == 11 and rec.subcommand == 1):
                has_locator_first = saw_color0
                break
            elif rec.command in (6, 7, 8, 11):
                break
        if not has_locator_first:
            raise ValueError(
                "WordChart .GEM border must begin with a Color 0 locator rectangle (Put in Back)"
            )
        self.border_gem = bytes(gem_bytes)
        return {"bytes": len(gem_bytes), "extents": parsed["extents"]}

    @staticmethod
    def _wrap_text(text: str, max_chars: int) -> list[str]:
        if max_chars <= 1:
            return [text[:1]] if text else [""]
        words = text.split(" ")
        lines: list[str] = []
        cur = ""
        for word in words:
            if len(word) > max_chars:
                if cur:
                    lines.append(cur)
                    cur = ""
                for i in range(0, len(word), max_chars):
                    lines.append(word[i : i + max_chars])
                continue
            cand = word if not cur else f"{cur} {word}"
            if len(cand) <= max_chars:
                cur = cand
            else:
                lines.append(cur)
                cur = word
        if cur or not lines:
            lines.append(cur)
        return lines

    def _zone_items(self, zone_name: str) -> list[str]:
        val = self.zones.get(zone_name)
        if val is None:
            return []
        if isinstance(val, str):
            return [val] if val else []
        if isinstance(val, Sequence):
            return [str(x) for x in val]
        return [str(val)]

    def render_to_vdi(self, ws: VDIWorkstation) -> VDIWorkstation:
        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_clip(False)

        # Canvas background
        ws.vs_bkcolor(0)
        ws.v_clrwk()

        if self.border_gem:
            ws.load_gem_bytes(self.border_gem)

        margin_l = min(self.ruler.get("margin_left", 18), max(4, ws.width // 6))
        margin_r = min(self.ruler.get("margin_right", 18), max(4, ws.width // 6))
        content_x1 = margin_l
        content_x2 = max(content_x1 + 20, ws.width - 1 - margin_r)

        tpl = WORDCHART_TEMPLATES[self.template]
        num_cols = max(1, int(tpl.get("columns", 1)))

        for z in WORDCHART_ZONES:
            items = self._zone_items(z)
            style = self.zone_styles[z]
            top_f, bot_f = self.zone_markers[z]
            zy1 = max(2, int(round(top_f * (ws.height - 1))))
            zy2 = min(ws.height - 3, int(round(bot_f * (ws.height - 1))))
            if zy2 <= zy1:
                continue

            if style["bg_color"] != 0:
                ws.vsf_interior(FIS_SOLID)
                ws.vsf_color(style["bg_color"])
                ws.vsf_perimeter(0)
                ws.vr_recfl(content_x1, zy1, content_x2, zy2)

            border_col = (
                style["color"]
                if (style["color"] != 0 or style["bg_color"] != 0 or self.border_gem is not None)
                else 1
            )

            if style["border"]:
                ws.vsl_type(LT_SOLID)
                ws.vsl_width(style["box_thickness"])
                ws.vsl_color(border_col)
                ws.v_rbox(content_x1, zy1, content_x2, zy2)

            if not items:
                continue

            try:
                ws.vst_font(style["font"])
            except KeyError:
                ws.vst_font("ZoeMono")

            # Scale font height proportionally to workstation height
            h_scale = ws.height / (480.0 if self.orientation == "landscape" else 640.0)
            px_h = max(8, int(round(style["size"] * max(0.55, min(1.5, h_scale)))))
            ws.vst_height(px_h)
            ws.vst_color(style["color"])

            effects = TXT_NORMAL
            if style["bold"]:
                effects |= TXT_THICKENED
            if style["italic"]:
                effects |= TXT_SKEWED
            if style["underline"]:
                effects |= TXT_UNDERLINED
            ws.vst_effects(effects)

            align = style["align"]
            if align == "center":
                h_align = ALI_CENTER
            elif align == "right":
                h_align = ALI_RIGHT
            else:
                h_align = ALI_LEFT
            ws.vst_alignment(h_align, ALI_TOP)

            cols = num_cols if z in ("column_head", "body") and num_cols > 1 else 1
            col_w = max(20, (content_x2 - content_x1) // cols)
            char_w = max(5, int(round(px_h * 0.56)))
            line_h = max(10, int(round(px_h * 1.25)))

            def _measure_px(txt: str) -> int:
                if not txt:
                    return 0
                try:
                    face = ws.font_manager.get_font(ws.text_font)
                    shaped = ws.font_manager.shape_text(
                        txt, font_name=face.name, ligatures=True
                    )
                    sc = max(1.0, ws.text_height / max(1, face.metrics.cell_h))
                    return sum(int(round(adv * sc)) for _, _, adv in shaped)
                except KeyError:
                    return len(txt) * char_w

            # Group items across columns
            buckets: list[list[str]] = [[] for _ in range(cols)]
            for idx, item in enumerate(items):
                buckets[idx % cols].append(item)

            for c_idx, col_items in enumerate(buckets):
                cx1 = content_x1 + c_idx * col_w + 4
                cx2 = min(content_x2, content_x1 + (c_idx + 1) * col_w - 4)
                if cx2 <= cx1:
                    continue
                ws.vs_clip(True, (cx1, zy1, cx2, zy2))
                # Cap at 120 chars to match VDI metafile text record limit without truncation
                max_chars = min(120, max(4, (cx2 - cx1) // char_w))
                cur_y = zy1 + 4
                min_text_x = cx2
                max_text_x = cx1

                wrapped_rows: list[list[str]] = []
                for r_idx, raw_text in enumerate(col_items):
                    prefix = _format_bullet_prefix(style["bullet"], r_idx)
                    full_text = f"{prefix}{raw_text}"
                    wrapped_rows.append(self._wrap_text(full_text, max_chars))

                dec_x = (cx1 + cx2) // 2
                if align == "decimal":
                    max_int_px = 0
                    for wlines in wrapped_rows:
                        for wl in wlines:
                            int_part = wl.split(".", 1)[0] if "." in wl else wl
                            max_int_px = max(max_int_px, _measure_px(int_part))
                    dec_x = min(cx2 - 8, max(cx1 + 4 + max_int_px, (cx1 + cx2) // 2))

                for wlines in wrapped_rows:
                    for wline in wlines:
                        if cur_y + px_h > zy2:
                            break
                        if align == "decimal":
                            int_part = wline.split(".", 1)[0] if "." in wline else wline
                            tx = max(cx1 + 2, dec_x - _measure_px(int_part))
                        elif h_align == ALI_CENTER:
                            tx = (cx1 + cx2) // 2
                        elif h_align == ALI_RIGHT:
                            tx = cx2 - 2
                        else:
                            tx = cx1 + 2
                        ws.v_gtext(tx, cur_y, wline)
                        w_px = _measure_px(wline)
                        if align == "center":
                            lx_a = tx - w_px // 2
                            lx_b = tx + (w_px + 1) // 2
                        elif align == "right":
                            lx_a = tx - w_px
                            lx_b = tx
                        else:
                            lx_a = tx
                            lx_b = tx + w_px
                        if w_px > 0:
                            min_text_x = min(min_text_x, lx_a)
                            max_text_x = max(max_text_x, lx_b)
                        cur_y += line_h

                ws.vs_clip(False)
                if style["line_above"] or style["line_below"]:
                    ws.vsl_type(LT_SOLID)
                    ws.vsl_width(style["box_thickness"])
                    ws.vsl_color(border_col)
                    if style["line_match"] == "text" and max_text_x > min_text_x:
                        lx1 = max(cx1, min_text_x)
                        lx2 = min(cx2, max(lx1 + 10, max_text_x))
                    else:
                        lx1 = cx1
                        lx2 = cx2
                    if style["line_above"]:
                        ws.v_pline([(lx1, zy1 + 1), (lx2, zy1 + 1)])
                    if style["line_below"]:
                        ws.v_pline([(lx1, zy2 - 1), (lx2, zy2 - 1)])

        # Guarantee at least one valid drawing record if completely blank
        if not ws.metafile_records:
            ws.vsl_color(1)
            ws.v_rbox(4, 4, ws.width - 5, ws.height - 5)

        return ws

    def export_gem(
        self, width: int | None = None, height: int | None = None
    ) -> bytes:
        if width is None or height is None:
            if self.orientation == "landscape":
                w, h = 640, 480
            else:
                w, h = 480, 640
        else:
            w, h = int(width), int(height)
        ws = VDIWorkstation(w, h, font_manager=self.font_manager)
        self.render_to_vdi(ws)
        return ws.to_gem_bytes()

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "format": "ZOE_WCH_V1",
            "version": 1,
            "orientation": self.orientation,
            "template": self.template,
            "zones": copy.deepcopy(self.zones),
            "zone_styles": copy.deepcopy(self.zone_styles),
            "zone_markers": {k: list(v) for k, v in self.zone_markers.items()},
            "ruler": dict(self.ruler),
        }
        if self.border_gem is not None:
            payload["border_gem_b64"] = base64.b64encode(self.border_gem).decode("ascii")
        return payload

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], font_manager: FontManager | None = None
    ) -> "WordChartDoc":
        if not isinstance(data, dict) or data.get("format") != "ZOE_WCH_V1":
            raise ValueError("Invalid WordChart .WCH payload (expected ZOE_WCH_V1)")
        doc = cls(
            orientation=str(data.get("orientation", "portrait")),
            font_manager=font_manager,
        )
        tpl = str(data.get("template", "title_bullets"))
        doc.create_from_template(tpl, data.get("zones") or {})
        if isinstance(data.get("zone_styles"), dict):
            for zk, sv in data["zone_styles"].items():
                if isinstance(sv, dict):
                    doc.zone_styles[zk] = copy.deepcopy(sv)
        if isinstance(data.get("zone_markers"), dict):
            for zk, mv in data["zone_markers"].items():
                if zk in WORDCHART_ZONES and isinstance(mv, (list, tuple)) and len(mv) == 2:
                    doc.zone_markers[zk] = (float(mv[0]), float(mv[1]))
        if isinstance(data.get("ruler"), dict):
            doc.ruler = {
                "margin_left": int(data["ruler"].get("margin_left", 18)),
                "margin_right": int(data["ruler"].get("margin_right", 18)),
            }
        b64 = data.get("border_gem_b64")
        if isinstance(b64, str) and b64:
            doc.border_gem = base64.b64decode(b64.encode("ascii"))
        return doc

    def save(self, path: str | pathlib.Path) -> str:
        """Save .WCH deterministically; create .bak on overwrite; do NOT auto-create missing parent dirs."""
        target = pathlib.Path(path)
        if target.exists():
            prior = target.read_bytes()
            target.with_suffix(".bak").write_bytes(prior)
        encoded = json.dumps(self.to_dict(), indent=2, sort_keys=True).encode("utf-8")
        target.write_bytes(encoded)
        return str(target)

    def load(self, path: str | pathlib.Path) -> "WordChartDoc":
        target = pathlib.Path(path)
        raw = target.read_bytes()
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Corrupt .WCH file {path!r}: {exc}") from exc
        loaded = self.from_dict(data, font_manager=self.font_manager)
        self.orientation = loaded.orientation
        self.template = loaded.template
        self.zones = loaded.zones
        self.zone_styles = loaded.zone_styles
        self.zone_markers = loaded.zone_markers
        self.ruler = loaded.ruler
        self.border_gem = loaded.border_gem
        return self

    def save_template_default(self, directory: str | pathlib.Path) -> str:
        """Remember Template -> DEFAULTP.WCT (portrait) or DEFAULTL.WCT (landscape)."""
        d = pathlib.Path(directory)
        fname = "DEFAULTL.WCT" if self.orientation == "landscape" else "DEFAULTP.WCT"
        target = d / fname
        target.write_bytes(
            json.dumps(self.to_dict(), indent=2, sort_keys=True).encode("utf-8")
        )
        return str(target)
