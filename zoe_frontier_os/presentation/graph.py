"""GEM Graph (F14) — Dual Data/Display windows, 8 gallery chart types, .GRF/.GEM & PETSc residual plotting."""

from __future__ import annotations

import copy
import csv
import json
import math
import pathlib
from typing import Any, Sequence

from zoe_frontier_os.core.fontware import FontManager
from zoe_frontier_os.core.vdi import (
    ALI_CENTER,
    ALI_LEFT,
    ALI_TOP,
    FIS_HOLLOW,
    FIS_SOLID,
    LT_DOT,
    LT_SOLID,
    MD_REPLACE,
    MT_ASTERISK,
    MT_DIAMOND,
    MT_PLUS,
    MT_SQUARE,
    VDIWorkstation,
)


CHART_TYPES: tuple[str, ...] = (
    "pie",
    "line",
    "area",
    "bar",
    "bar_3d",
    "bar_line",
    "symbol",
    "map",
)

SERIES_COLORS: tuple[int, ...] = (4, 2, 3, 7, 5, 6, 12, 10, 14, 11)
SERIES_MARKERS: tuple[int, ...] = (MT_SQUARE, MT_DIAMOND, MT_ASTERISK, MT_PLUS)


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        try:
            f = float(s)
            return f if math.isfinite(f) else None
        except ValueError:
            return None
    return None


def _format_num(val: float) -> str:
    if val == 0.0:
        return "0"
    av = abs(val)
    if av >= 1e5 or av < 1e-3:
        return f"{val:.1e}"
    if av >= 100:
        return f"{val:.0f}"
    return f"{val:.2g}"


def _format_pow10(exp: float) -> str:
    if not math.isfinite(exp):
        return "0"
    if exp <= -307.0:
        return "0"
    if exp > 308.0:
        return f"1.0e+{int(round(exp))}"
    try:
        return _format_num(10.0 ** exp)
    except OverflowError:
        return f"1.0e+{int(round(exp))}"


class GraphDocument:
    """GEM Graph dual Data/Display document supporting 8 chart types and scientific data."""

    def __init__(self, font_manager: FontManager | None = None) -> None:
        self.font_manager: FontManager = (
            font_manager if font_manager is not None else FontManager()
        )
        self.title: str = "GEM Graph"
        self.subtitle: str = ""
        self.headers: list[str] = ["Label", "Value"]
        self.rows: list[list[Any]] = []
        self.chart_type: str = "bar"
        self.bar_mode: str = "vertical_clustered"
        self.warnings: list[str] = []
        self.hidden_rows: set[int] = set()
        self.hidden_cols: set[int] = set()
        self.axis_opts: dict[str, Any] = {
            "auto": True,
            "min": None,
            "max": None,
            "step": None,
            "grid": "dotted",
            "log_y": False,
        }
        self.regions: dict[str, list[str]] = {
            "North": ["North"],
            "East": ["East"],
            "South": ["South"],
            "West": ["West"],
            "Central": ["Central"],
            "Frontier": ["Frontier"],
        }
        self.annotations: list[dict[str, Any]] = []

    def set_title(self, title: str, subtitle: str = "") -> None:
        self.title = str(title)
        self.subtitle = str(subtitle)

    def set_chart_type(self, kind: str) -> str:
        k = str(kind).strip().lower()
        if k not in CHART_TYPES:
            raise ValueError(
                f"Unknown chart type {kind!r}; expected one of {CHART_TYPES}"
            )
        self.chart_type = k
        return self.chart_type

    def set_data(
        self, headers: Sequence[str], rows: Sequence[Sequence[Any]]
    ) -> dict[str, Any]:
        hdrs = [str(h) for h in headers] if headers else ["Label", "Value"]
        max_len = max([len(hdrs)] + [len(r) for r in rows]) if rows else len(hdrs)
        while len(hdrs) < max_len:
            hdrs.append(f"Col{len(hdrs)}")
        norm_rows: list[list[Any]] = []
        for row in rows:
            rlist = list(row)
            while len(rlist) < len(hdrs):
                rlist.append(None)
            norm_rows.append(rlist)
        self.headers = hdrs
        self.rows = norm_rows
        return {"headers": list(self.headers), "row_count": len(self.rows)}

    def import_csv(self, path: str | pathlib.Path) -> dict[str, Any]:
        p = pathlib.Path(path)
        with p.open("r", encoding="utf-8", newline="") as fh:
            reader = list(csv.reader(fh))
        if not reader:
            return self.set_data(["Label", "Value"], [])
        return self.set_data(reader[0], reader[1:])

    def import_dif(self, path: str | pathlib.Path) -> dict[str, Any]:
        """Import basic Data Interchange Format (.DIF) tables."""
        lines = pathlib.Path(path).read_text(encoding="utf-8").splitlines()
        rows: list[list[Any]] = []
        cur_row: list[Any] = []
        in_data = False
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if line == "DATA":
                in_data = True
                i += 2
                continue
            if not in_data:
                i += 1
                continue
            if "," in line:
                parts = line.split(",", 1)
                try:
                    tcode = int(parts[0].strip())
                    nval = parts[1].strip()
                except ValueError:
                    i += 1
                    continue
                sval = lines[i + 1].strip() if i + 1 < len(lines) else ""
                i += 2
                if tcode == -1:
                    if sval == "BOT":
                        if cur_row:
                            rows.append(cur_row)
                        cur_row = []
                    elif sval == "EOD":
                        if cur_row:
                            rows.append(cur_row)
                            cur_row = []
                        break
                elif tcode == 0:
                    cur_row.append(_to_float(nval))
                elif tcode == 1:
                    cur_row.append(sval.strip('"'))
                continue
            i += 1
        if not rows:
            return self.set_data(["Label", "Value"], [])
        if len(rows) == 1:
            return self.set_data([f"C{idx}" for idx in range(len(rows[0]))], rows)
        return self.set_data([str(x) for x in rows[0]], rows[1:])

    def flip_data(self) -> dict[str, Any]:
        """Transpose rows and columns in the Data Window."""
        if not self.rows:
            return {"headers": list(self.headers), "row_count": 0}
        new_headers = [self.headers[0]] + [str(r[0]) for r in self.rows]
        new_rows: list[list[Any]] = []
        for col_idx in range(1, len(self.headers)):
            new_row: list[Any] = [self.headers[col_idx]]
            for r in self.rows:
                new_row.append(r[col_idx] if col_idx < len(r) else None)
            new_rows.append(new_row)
        return self.set_data(new_headers, new_rows)

    def clear_data(self) -> None:
        for r in self.rows:
            for c_idx in range(1, len(r)):
                r[c_idx] = None

    def make_region(self, region_name: str, subregions: Sequence[str]) -> dict[str, list[str]]:
        clean = str(region_name).strip()
        if not clean or not subregions:
            raise ValueError("make_region requires a region name and non-empty subregions")
        merged: list[str] = []
        for sr in subregions:
            merged.extend(self.regions.pop(sr, [sr]))
        self.regions[clean] = merged
        return copy.deepcopy(self.regions)

    def break_region(self, region_name: str) -> dict[str, list[str]]:
        if region_name not in self.regions:
            raise KeyError(f"Unknown map region: {region_name!r}")
        members = self.regions.pop(region_name)
        for m in members:
            self.regions[m] = [m]
        return copy.deepcopy(self.regions)

    @classmethod
    def from_petsc_result(
        cls,
        solve_result: Any,
        title: str = "PETSc Residual Convergence",
        log_y: bool = True,
        font_manager: FontManager | None = None,
    ) -> "GraphDocument":
        g = cls(font_manager=font_manager)
        g.set_title(title)
        hist = (
            solve_result.get("history")
            if isinstance(solve_result, dict)
            else getattr(solve_result, "history", None)
        )
        if not hist:
            rnorm = (
                solve_result.get("residual_norm", 0.0)
                if isinstance(solve_result, dict)
                else getattr(solve_result, "residual_norm", 0.0)
            )
            hist = [rnorm]
        rows = [[str(i), float(val)] for i, val in enumerate(hist)]
        g.set_data(["Iter", "Residual"], rows)
        g.set_chart_type("line")
        g.axis_opts["log_y"] = bool(log_y)
        return g

    plot_petsc_solve_result = from_petsc_result

    def _plotted_series(self) -> tuple[list[str], list[str], list[list[float | None]]]:
        active_rows = [
            (idx, r)
            for idx, r in enumerate(self.rows)
            if idx not in self.hidden_rows
        ]
        labels = [str(r[0]) if r and r[0] is not None else "" for _, r in active_rows]
        col_indices = [
            c for c in range(1, len(self.headers)) if c not in self.hidden_cols
        ]
        if not col_indices:
            col_indices = [1] if len(self.headers) > 1 else []
        series_names = [self.headers[c] for c in col_indices]
        series_vals: list[list[float | None]] = []
        for c in col_indices:
            vals = [
                _to_float(r[c]) if c < len(r) else None for _, r in active_rows
            ]
            series_vals.append(vals)
        return labels, series_names, series_vals

    def render_to_vdi(self, ws: VDIWorkstation) -> VDIWorkstation:
        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_clip(False)

        # Clear background
        ws.vs_bkcolor(0)
        ws.v_clrwk()

        # Title
        try:
            ws.vst_font("ZoeMono")
        except KeyError:
            pass
        ws.vst_height(max(10, min(18, ws.height // 18)))
        ws.vst_color(1)
        ws.vst_alignment(ALI_CENTER, ALI_TOP)
        ws.v_gtext(ws.width // 2, 6, self.title[:48])

        labels, series_names, series_vals = self._plotted_series()
        left = max(36, ws.width // 8)
        top = max(28, ws.height // 7)
        right = ws.width - max(18, ws.width // 12)
        bottom = ws.height - max(26, ws.height // 7)
        if right <= left + 10:
            right = ws.width - 6
        if bottom <= top + 10:
            bottom = ws.height - 6

        # Outer chart frame
        ws.vsl_color(1)
        ws.vsl_type(LT_SOLID)
        ws.vsl_width(1)
        ws.vsf_interior(FIS_HOLLOW)
        ws.vsf_perimeter(1)
        ws.v_rbox(4, 4, ws.width - 5, ws.height - 5)

        flat_nums = [v for col in series_vals for v in col if v is not None]
        if not labels or not series_vals or not flat_nums:
            ws.v_pline([(left, top), (left, bottom), (right, bottom)])
            ws.v_gtext((left + right) // 2, (top + bottom) // 2, "No Data")
            return ws

        if self.chart_type == "pie":
            raw = [v for v in series_vals[0]]
            vals: list[float] = []
            for v in raw:
                if v is None:
                    vals.append(0.0)
                elif v < 0:
                    self.warnings.append("Negative value converted via abs() for Pie chart")
                    vals.append(abs(v))
                else:
                    vals.append(v)
            total = sum(vals)
            cx = (left + right) // 2
            cy = (top + bottom) // 2
            rad = max(10, min(right - left, bottom - top) // 2 - 6)
            if total <= 0.0:
                ws.vsf_interior(FIS_HOLLOW)
                ws.vsf_color(1)
                ws.v_circle(cx, cy, rad)
                ws.v_gtext(cx, cy, "0")
                return ws
            pos_indices = [i for i, v in enumerate(vals) if v > 0.0]
            last_pos_idx = pos_indices[-1]
            ang_start = 0
            for idx, v in enumerate(vals):
                if v <= 0.0:
                    continue
                if idx == last_pos_idx:
                    if ang_start >= 3600:
                        break
                    ang_end = 3600
                else:
                    span = max(1, int(round(3600.0 * (v / total))))
                    ang_end = min(3599, ang_start + span)
                    if ang_end <= ang_start:
                        ang_end = min(3599, ang_start + 1)
                ws.vsf_interior(FIS_SOLID)
                ws.vsf_color(SERIES_COLORS[idx % len(SERIES_COLORS)])
                ws.vsf_perimeter(1)
                ws.v_pieslice(cx, cy, rad, ang_start, ang_end)
                ang_start = ang_end
            return ws

        if self.chart_type == "map":
            # Select first series containing at least one numeric value (handles sparse series 0)
            active_series = next(
                (s for s in series_vals if any(v is not None for v in s)),
                series_vals[0],
            )
            label_to_val: dict[str, float | None] = {}
            for idx, lbl in enumerate(labels):
                v = active_series[idx] if idx < len(active_series) else None
                if lbl not in label_to_val or label_to_val[lbl] is None:
                    label_to_val[lbl] = v

            # Group labels according to self.regions (supports make_region / break_region)
            member_to_region: dict[str, str] = {}
            for reg_name, members in self.regions.items():
                member_to_region[reg_name] = reg_name
                for m in members:
                    member_to_region[m] = reg_name

            map_items: list[tuple[str, float | None]] = []
            emitted_regions: set[str] = set()
            for idx, lbl in enumerate(labels):
                reg_name = member_to_region.get(lbl)
                if reg_name is not None:
                    if reg_name in emitted_regions:
                        continue
                    emitted_regions.add(reg_name)
                    members = self.regions.get(reg_name, [reg_name])
                    member_vals = [
                        label_to_val[m]
                        for m in members
                        if m in label_to_val and label_to_val[m] is not None
                    ]
                    if member_vals:
                        agg_val: float | None = float(sum(member_vals))
                    elif reg_name in label_to_val:
                        agg_val = label_to_val[reg_name]
                    else:
                        agg_val = None
                    map_items.append((reg_name, agg_val))
                else:
                    val = active_series[idx] if idx < len(active_series) else None
                    map_items.append((lbl, val))

            # Include any merged regions explicitly created even if not matched by exact label
            if not map_items:
                map_items = [(lbl, active_series[idx]) for idx, lbl in enumerate(labels)]

            map_nums = [v for _, v in map_items if v is not None]
            if map_nums:
                vmin = min(map_nums)
                vmax = max(map_nums)
                vspan = max(1e-12, vmax - vmin)
            else:
                vmin = 0.0
                vmax = 1.0
                vspan = 1.0

            n_reg = max(1, len(map_items))
            cols = max(2, int(math.ceil(math.sqrt(n_reg))))
            rows_n = max(1, int(math.ceil(n_reg / cols)))
            cell_w = max(12, (right - left) // cols)
            cell_h = max(12, (bottom - top) // rows_n)
            for idx, (lbl, val) in enumerate(map_items):
                r = idx // cols
                c = idx % cols
                rx1 = left + c * cell_w + 3
                ry1 = top + r * cell_h + 3
                rx2 = min(right, rx1 + cell_w - 6)
                ry2 = min(bottom, ry1 + cell_h - 6)
                if val is None:
                    color_idx = 8
                else:
                    norm = (val - vmin) / vspan
                    color_idx = SERIES_COLORS[min(len(SERIES_COLORS) - 1, int(norm * 5))]
                ws.vsf_interior(FIS_SOLID)
                ws.vsf_color(color_idx)
                ws.vsf_perimeter(1)
                # Hexagonal/chamfered map region polygon
                mx = (rx1 + rx2) // 2
                pts = [
                    (rx1 + 4, ry1),
                    (rx2 - 4, ry1),
                    (rx2, (ry1 + ry2) // 2),
                    (rx2 - 4, ry2),
                    (mx, ry2),
                    (rx1, (ry1 + ry2) // 2),
                ]
                ws.v_fillarea(pts)
                ws.vst_height(8)
                ws.vst_color(1)
                ws.vst_alignment(ALI_CENTER, ALI_TOP)
                ws.v_gtext(mx, (ry1 + ry2) // 2 - 4, lbl[:10])
            return ws

        # Axis-based charts: line, area, bar, bar_3d, bar_line, symbol
        use_area_abs = self.chart_type == "area"
        if use_area_abs and any(v < 0 for v in flat_nums):
            self.warnings.append("Negative values converted via abs() for Area chart")

        use_log_y = bool(self.axis_opts.get("log_y")) and self.chart_type != "area"
        _LOG_FLOOR = 1e-30

        if use_log_y:
            log_nums = [math.log10(max(float(v), _LOG_FLOOR)) for v in flat_nums]
            opt_min = _to_float(self.axis_opts.get("min"))
            opt_max = _to_float(self.axis_opts.get("max"))
            y_min = (
                math.log10(max(opt_min, _LOG_FLOOR))
                if opt_min is not None
                else min(log_nums)
            )
            y_max = (
                math.log10(max(opt_max, _LOG_FLOOR))
                if opt_max is not None
                else max(log_nums)
            )
            if abs(y_max - y_min) < 1e-12:
                y_min -= 0.5
                y_max += 0.5

            def val_to_y(v: float) -> int:
                lv = math.log10(max(float(v), _LOG_FLOOR))
                frac = (lv - y_min) / (y_max - y_min)
                frac = max(0.0, min(1.0, frac))
                return int(round(bottom - frac * (bottom - top)))

            y_zero = bottom
            y_label_max = _format_pow10(y_max)
            y_label_min = _format_pow10(y_min)
        else:
            if self.chart_type == "area":
                # Stacked cumulative totals per category
                cat_totals = []
                for r_idx in range(len(labels)):
                    s_tot = sum(abs(s[r_idx]) for s in series_vals if s[r_idx] is not None)
                    cat_totals.append(s_tot)
                y_min = 0.0
                y_max = max(cat_totals) if cat_totals else 1.0
            else:
                y_min = min(0.0, min(flat_nums))
                y_max = max(0.0, max(flat_nums))
                opt_min_lin = _to_float(self.axis_opts.get("min"))
                opt_max_lin = _to_float(self.axis_opts.get("max"))
                if opt_min_lin is not None:
                    y_min = opt_min_lin
                if opt_max_lin is not None:
                    y_max = opt_max_lin
            if abs(y_max - y_min) < 1e-18:
                y_max = y_min + 1.0

            def val_to_y(v: float) -> int:
                frac = (v - y_min) / (y_max - y_min)
                return int(round(bottom - frac * (bottom - top)))

            y_zero = val_to_y(0.0)
            y_label_max = _format_num(y_max)
            y_label_min = _format_num(y_min)

        # Axes + subtle dotted grid
        ws.vsl_color(1)
        ws.vsl_type(LT_SOLID)
        ws.v_pline([(left, top), (left, bottom), (right, bottom)])
        if not use_log_y and y_min < 0.0 < y_max:
            ws.v_pline([(left, y_zero), (right, y_zero)])

        if self.axis_opts.get("grid") != "off":
            ws.vsl_type(LT_DOT)
            ws.vsl_color(8)
            for frac in (0.25, 0.5, 0.75):
                gy = int(round(bottom - frac * (bottom - top)))
                ws.v_pline([(left + 1, gy), (right, gy)])
            ws.vsl_type(LT_SOLID)

        # Y axis min/max labels
        ws.vst_height(8)
        ws.vst_color(1)
        ws.vst_alignment(ALI_LEFT, ALI_TOP)
        ws.v_gtext(4, top, y_label_max)
        ws.v_gtext(4, bottom - 8, y_label_min)

        n_cats = len(labels)
        n_ser = len(series_vals)
        plot_w = max(10, right - left)

        def cat_x(idx: int) -> int:
            if n_cats == 1:
                return (left + right) // 2
            return int(round(left + 8 + idx * ((plot_w - 16) / float(n_cats - 1))))

        # X axis labels
        ws.vst_alignment(ALI_CENTER, ALI_TOP)
        for idx, lbl in enumerate(labels[:12]):
            cx = (
                int(round(left + (idx + 0.5) * (plot_w / float(n_cats))))
                if self.chart_type in ("bar", "bar_3d", "bar_line")
                else cat_x(idx)
            )
            ws.v_gtext(cx, bottom + 4, lbl[:6])

        if self.chart_type in ("bar", "bar_3d"):
            group_w = max(6, plot_w // max(1, n_cats))
            bar_w = max(3, (group_w - 6) // max(1, n_ser))
            depth = max(3, min(8, bar_w // 2)) if self.chart_type == "bar_3d" else 0
            for c_idx in range(n_cats):
                gx = left + c_idx * group_w + 3
                for s_idx, s_vals in enumerate(series_vals):
                    v = s_vals[c_idx]
                    if v is None:
                        continue
                    bx1 = gx + s_idx * bar_w
                    bx2 = min(right, bx1 + bar_w - 1)
                    by = val_to_y(v)
                    col = SERIES_COLORS[s_idx % len(SERIES_COLORS)]
                    ws.vsf_interior(FIS_SOLID)
                    ws.vsf_color(col)
                    ws.vsf_perimeter(1)
                    ws.v_bar(bx1, min(y_zero, by), bx2, max(y_zero, by))
                    if depth > 0:
                        top_y = min(y_zero, by)
                        bot_y = max(y_zero, by)
                        ws.vsf_color((col + 8) % 16 or 9)
                        ws.v_fillarea(
                            [
                                (bx1, top_y),
                                (bx1 + depth, max(top, top_y - depth)),
                                (bx2 + depth, max(top, top_y - depth)),
                                (bx2, top_y),
                            ]
                        )
                        ws.v_fillarea(
                            [
                                (bx2, top_y),
                                (bx2 + depth, max(top, top_y - depth)),
                                (bx2 + depth, max(top, bot_y - depth)),
                                (bx2, bot_y),
                            ]
                        )

        elif self.chart_type == "bar_line":
            group_w = max(6, plot_w // max(1, n_cats))
            bar_series = series_vals[:-1] if n_ser > 1 else series_vals
            line_series = series_vals[-1]
            bar_w = max(3, (group_w - 6) // max(1, len(bar_series)))
            for c_idx in range(n_cats):
                gx = left + c_idx * group_w + 3
                for s_idx, s_vals in enumerate(bar_series):
                    v = s_vals[c_idx]
                    if v is None:
                        continue
                    bx1 = gx + s_idx * bar_w
                    bx2 = min(right, bx1 + bar_w - 1)
                    by = val_to_y(v)
                    ws.vsf_interior(FIS_SOLID)
                    ws.vsf_color(SERIES_COLORS[s_idx % len(SERIES_COLORS)])
                    ws.vsf_perimeter(1)
                    ws.v_bar(bx1, min(y_zero, by), bx2, max(y_zero, by))
            seg: list[tuple[int, int]] = []
            ws.vsl_color(2)
            ws.vsl_width(2)
            ws.vsm_color(2)
            ws.vsm_type(MT_DIAMOND)
            for c_idx, v in enumerate(line_series):
                if v is None:
                    if len(seg) >= 2:
                        ws.v_pline(seg)
                    seg = []
                    continue
                pt = (int(round(left + (c_idx + 0.5) * (plot_w / float(n_cats)))), val_to_y(v))
                seg.append(pt)
                ws.v_pmarker([pt])
            if len(seg) >= 2:
                ws.v_pline(seg)

        elif self.chart_type == "line":
            for s_idx, s_vals in enumerate(series_vals):
                col = SERIES_COLORS[s_idx % len(SERIES_COLORS)]
                ws.vsl_color(col)
                ws.vsl_width(2)
                ws.vsm_color(col)
                ws.vsm_type(SERIES_MARKERS[s_idx % len(SERIES_MARKERS)])
                ws.vsm_height(6)
                seg: list[tuple[int, int]] = []
                for c_idx, v in enumerate(s_vals):
                    if v is None:
                        if len(seg) >= 2:
                            ws.v_pline(seg)
                        seg = []
                        continue
                    pt = (cat_x(c_idx), val_to_y(v))
                    seg.append(pt)
                    ws.v_pmarker([pt])
                if len(seg) >= 2:
                    ws.v_pline(seg)

        elif self.chart_type == "area":
            cum_prev = [0.0] * n_cats
            for s_idx, s_vals in enumerate(series_vals):
                col = SERIES_COLORS[s_idx % len(SERIES_COLORS)]
                cum_next = [
                    cum_prev[i] + (abs(s_vals[i]) if s_vals[i] is not None else 0.0)
                    for i in range(n_cats)
                ]
                poly = [(cat_x(i), val_to_y(cum_next[i])) for i in range(n_cats)] + [
                    (cat_x(i), val_to_y(cum_prev[i])) for i in range(n_cats - 1, -1, -1)
                ]
                if len(poly) >= 3:
                    ws.vsf_interior(FIS_SOLID)
                    ws.vsf_color(col)
                    ws.vsf_perimeter(1)
                    ws.v_fillarea(poly)
                cum_prev = cum_next

        elif self.chart_type == "symbol":
            for s_idx, s_vals in enumerate(series_vals):
                col = SERIES_COLORS[s_idx % len(SERIES_COLORS)]
                ws.vsm_color(col)
                ws.vsm_type(SERIES_MARKERS[s_idx % len(SERIES_MARKERS)])
                ws.vsm_height(8)
                for c_idx, v in enumerate(s_vals):
                    if v is None:
                        continue
                    cx = cat_x(c_idx) + (s_idx * 8)
                    top_y = val_to_y(v)
                    steps = max(1, abs(y_zero - top_y) // 10)
                    pts = [
                        (
                            cx,
                            int(round(y_zero + (top_y - y_zero) * ((k + 1) / float(steps)))),
                        )
                        for k in range(steps)
                    ]
                    ws.v_pmarker(pts)

        return ws

    def export_gem(self, width: int = 320, height: int = 240) -> bytes:
        ws = VDIWorkstation(int(width), int(height), font_manager=self.font_manager)
        self.render_to_vdi(ws)
        return ws.to_gem_bytes()

    def slideshow(
        self,
        chart_types: Sequence[str],
        width: int = 320,
        height: int = 240,
        pause_mode: str = "key",
        pause_sec: float = 2.0,
    ) -> list[dict[str, Any]]:
        saved_type = self.chart_type
        slides: list[dict[str, Any]] = []
        try:
            for ct in chart_types:
                self.set_chart_type(ct)
                slides.append(
                    {
                        "chart_type": self.chart_type,
                        "gem": self.export_gem(width=width, height=height),
                        "pause_mode": pause_mode,
                        "pause_sec": float(pause_sec),
                    }
                )
        finally:
            self.chart_type = saved_type
        return slides

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": "ZOE_GRF_V1",
            "version": 1,
            "title": self.title,
            "subtitle": self.subtitle,
            "chart_type": self.chart_type,
            "bar_mode": self.bar_mode,
            "headers": list(self.headers),
            "rows": copy.deepcopy(self.rows),
            "hidden_rows": sorted(self.hidden_rows),
            "hidden_cols": sorted(self.hidden_cols),
            "axis_opts": dict(self.axis_opts),
            "regions": copy.deepcopy(self.regions),
        }

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], font_manager: FontManager | None = None
    ) -> "GraphDocument":
        if not isinstance(data, dict) or data.get("format") != "ZOE_GRF_V1":
            raise ValueError("Invalid GEM Graph .GRF payload (expected ZOE_GRF_V1)")
        g = cls(font_manager=font_manager)
        g.title = str(data.get("title", "GEM Graph"))
        g.subtitle = str(data.get("subtitle", ""))
        g.set_chart_type(str(data.get("chart_type", "bar")))
        g.bar_mode = str(data.get("bar_mode", "vertical_clustered"))
        g.set_data(data.get("headers") or ["Label", "Value"], data.get("rows") or [])
        g.hidden_rows = set(int(i) for i in data.get("hidden_rows", []))
        g.hidden_cols = set(int(i) for i in data.get("hidden_cols", []))
        if isinstance(data.get("axis_opts"), dict):
            g.axis_opts.update(data["axis_opts"])
        if isinstance(data.get("regions"), dict):
            g.regions = {str(k): list(v) for k, v in data["regions"].items()}
        return g

    def save(self, path: str | pathlib.Path) -> str:
        target = pathlib.Path(path)
        if target.exists():
            target.with_suffix(".bak").write_bytes(target.read_bytes())
        target.write_bytes(
            json.dumps(self.to_dict(), indent=2, sort_keys=True).encode("utf-8")
        )
        return str(target)

    def load(self, path: str | pathlib.Path) -> "GraphDocument":
        target = pathlib.Path(path)
        raw = target.read_bytes()
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Corrupt .GRF file {path!r}: {exc}") from exc
        loaded = self.from_dict(data, font_manager=self.font_manager)
        self.title = loaded.title
        self.subtitle = loaded.subtitle
        self.chart_type = loaded.chart_type
        self.bar_mode = loaded.bar_mode
        self.headers = loaded.headers
        self.rows = loaded.rows
        self.hidden_rows = loaded.hidden_rows
        self.hidden_cols = loaded.hidden_cols
        self.axis_opts = loaded.axis_opts
        self.regions = loaded.regions
        return self
