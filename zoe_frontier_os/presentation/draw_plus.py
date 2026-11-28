"""GEM Draw Plus (+ Artline / GEM Paint Hybrid) — Feature F13."""

from __future__ import annotations

import copy
import math
import pathlib
from typing import Any, Sequence

from zoe_frontier_os.core.fontware import FontManager
from zoe_frontier_os.core.vdi import (
    FIS_HOLLOW,
    FIS_PATTERN,
    FIS_SOLID,
    LT_SOLID,
    MD_REPLACE,
    VDIWorkstation,
    decode_gem_img,
    decode_gem_metafile,
)


DRAW_SHAPES: tuple[str, ...] = (
    "line",
    "polyline",
    "rect",
    "rbox",
    "rounded_rect",
    "circle",
    "ellipse",
    "arc",
    "pieslice",
    "polygon",
    "bezier",
    "sketch",
    "text",
)

ALIGN_MODES: tuple[str, ...] = (
    "left",
    "right",
    "top",
    "bottom",
    "center_h",
    "center_v",
    "center",
    "middle",
    "page_center",
    "even_spacing",
)


def _rot_pt(x: float, y: float, cx: float, cy: float, rad: float) -> tuple[float, float]:
    dx = x - cx
    dy = y - cy
    ca = math.cos(rad)
    sa = math.sin(rad)
    return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)


class DrawPlusCanvas:
    """Object-oriented GEM Draw Plus vector editor + Artline layers/gradients + Paint raster hybrid."""

    def __init__(
        self,
        width: int = 640,
        height: int = 480,
        font_manager: FontManager | None = None,
    ) -> None:
        if int(width) <= 0 or int(height) <= 0:
            raise ValueError("DrawPlusCanvas width and height must be positive")
        self.width: int = int(width)
        self.height: int = int(height)
        self.font_manager: FontManager = (
            font_manager if font_manager is not None else FontManager()
        )
        self.shapes: dict[str, dict[str, Any]] = {}
        self.z_order: list[str] = []
        self.groups: dict[str, list[str]] = {}
        self._group_pivots: dict[str, tuple[float, float]] = {}
        self.layers: list[str] = ["Layer 1"]
        self.layer_visibility: dict[str, bool] = {"Layer 1": True}
        self.active_layer: str = "Layer 1"
        self.grid_size: int = 8
        self.grid_visible: bool = False
        self.auto_grid: bool = False
        self.zoom: float = 1.0
        self.pan: tuple[int, int] = (0, 0)
        self.page_size: str = "Letter"
        self._next_shape_seq: int = 1
        self._next_group_seq: int = 1
        self._base_img: dict[str, Any] | None = None
        self.raster_pixels: dict[tuple[int, int], int] = {}
        self.raster_ops: list[dict[str, Any]] = []

    def _new_shape_id(self) -> str:
        sid = f"s{self._next_shape_seq}"
        self._next_shape_seq += 1
        return sid

    def _new_group_id(self) -> str:
        gid = f"g{self._next_group_seq}"
        self._next_group_seq += 1
        return gid

    def _snap_val(self, v: float, grid: int) -> float:
        return float(round(v / grid) * grid)

    def add_shape(self, kind: str, **params: Any) -> str:
        k = str(kind).strip().lower()
        if k == "rounded_rect":
            k = "rbox"
        if k not in DRAW_SHAPES:
            raise ValueError(
                f"Unknown shape kind {kind!r}; expected one of {DRAW_SHAPES}"
            )

        color = int(params.get("color", 1)) & 0xFF
        fill_color = int(params.get("fill_color", color)) & 0xFF
        line_width = max(0, int(params.get("line_width", 1)))
        line_type = int(params.get("line_type", LT_SOLID))
        line_ends = tuple(params.get("line_ends", (0, 0)))
        pattern = params.get("pattern", None)
        fountain = params.get("fountain", None)
        shadow = bool(params.get("shadow", False))
        layer = str(params.get("layer", self.active_layer))
        if layer not in self.layer_visibility:
            self.layers.append(layer)
            self.layer_visibility[layer] = True

        shape: dict[str, Any] = {
            "kind": k,
            "color": color,
            "fill_color": fill_color,
            "line_width": line_width,
            "line_type": line_type,
            "line_ends": line_ends,
            "pattern": pattern,
            "fountain": copy.deepcopy(fountain) if fountain else None,
            "shadow": shadow,
            "layer": layer,
        }

        if k in ("line", "polyline", "sketch", "polygon", "bezier"):
            raw_pts = params.get("pts")
            if raw_pts is None and k == "line" and all(
                p in params for p in ("x1", "y1", "x2", "y2")
            ):
                raw_pts = [
                    (params["x1"], params["y1"]),
                    (params["x2"], params["y2"]),
                ]
            if not raw_pts:
                raise ValueError(f"Shape {k!r} requires non-empty 'pts'")
            pts = [(float(p[0]), float(p[1])) for p in raw_pts]
            if k == "bezier" and len(pts) < 4:
                raise ValueError("Bezier curve requires at least 4 control points")
            if k == "polygon" and len(pts) < 3:
                raise ValueError("Polygon requires at least 3 points")
            if k in ("line", "polyline", "sketch") and len(pts) < 2:
                raise ValueError(f"Shape {k!r} requires at least 2 points")
            shape["pts"] = pts
            if k == "bezier":
                bezarr = params.get("bezarr")
                if bezarr is None:
                    bezarr = [
                        1 if i % 3 == 0 and i + 3 < len(pts) else 0
                        for i in range(len(pts))
                    ]
                shape["bezarr"] = [int(b) for b in bezarr]
                shape["closed"] = bool(params.get("closed", False))

        elif k in ("rect", "rbox"):
            if "rect" in params:
                x1, y1, x2, y2 = params["rect"]
            else:
                try:
                    x1 = params["x1"]
                    y1 = params["y1"]
                    x2 = params["x2"]
                    y2 = params["y2"]
                except KeyError as exc:
                    raise ValueError(
                        f"Shape {k!r} requires x1, y1, x2, y2 (or rect)"
                    ) from exc
            lx, rx = min(float(x1), float(x2)), max(float(x1), float(x2))
            ty, by = min(float(y1), float(y2)), max(float(y1), float(y2))
            shape["x1"] = lx
            shape["y1"] = ty
            shape["x2"] = rx
            shape["y2"] = by

        elif k == "circle":
            xc = float(params.get("xc", 0))
            yc = float(params.get("yc", 0))
            r = float(params.get("r", -1))
            if r < 0:
                raise ValueError("Circle radius 'r' must be non-negative")
            shape["xc"] = xc
            shape["yc"] = yc
            shape["r"] = r

        elif k == "ellipse":
            xc = float(params.get("xc", 0))
            yc = float(params.get("yc", 0))
            xr = float(params.get("xr", -1))
            yr = float(params.get("yr", -1))
            if xr < 0 or yr < 0:
                raise ValueError("Ellipse radii 'xr' and 'yr' must be non-negative")
            shape["xc"] = xc
            shape["yc"] = yc
            shape["xr"] = xr
            shape["yr"] = yr

        elif k in ("arc", "pieslice"):
            xc = float(params.get("xc", 0))
            yc = float(params.get("yc", 0))
            r = float(params.get("r", params.get("xr", -1)))
            if r < 0:
                raise ValueError(f"{k!r} radius 'r' must be non-negative")
            beg = int(params.get("beg", 0))
            end = int(params.get("end", 900))
            if k == "arc" and pattern not in (None, "none", 0):
                shape["kind"] = "pieslice"
            shape["xc"] = xc
            shape["yc"] = yc
            shape["r"] = r
            shape["beg"] = beg
            shape["end"] = end

        elif k == "text":
            x = float(params.get("x", 0))
            y = float(params.get("y", 0))
            text = str(params.get("text", ""))
            rot = int(params.get("rotation", 0)) % 3600
            shape["x"] = x
            shape["y"] = y
            shape["text"] = text
            shape["font"] = str(params.get("font", "ZoeMono"))
            shape["size"] = max(6, int(params.get("size", 14)))
            shape["rotation"] = rot
            shape["_rot_f"] = float(rot)
            shape["_box_angle_deg"] = 0.0 if rot == 0 else (-float(rot) / 10.0) % 360.0
            shape["effects"] = int(params.get("effects", 0))

        sid = self._new_shape_id()
        shape["id"] = sid
        self.shapes[sid] = shape
        self.z_order.append(sid)
        if self.auto_grid:
            self.snap_to_grid(sid, self.grid_size)
        return sid

    def _resolve_members(self, item_id: str) -> list[str]:
        if item_id in self.groups:
            return list(self.groups[item_id])
        if item_id in self.shapes:
            return [item_id]
        raise KeyError(f"Unknown shape or group ID: {item_id!r}")

    def _shape_bbox(self, s: dict[str, Any]) -> tuple[float, float, float, float]:
        k = s["kind"]
        if k in ("line", "polyline", "sketch", "polygon", "bezier"):
            xs = [p[0] for p in s["pts"]]
            ys = [p[1] for p in s["pts"]]
            return (min(xs), min(ys), max(xs), max(ys))
        if k in ("rect", "rbox"):
            return (s["x1"], s["y1"], s["x2"], s["y2"])
        if k in ("circle", "arc", "pieslice"):
            r = s["r"]
            return (s["xc"] - r, s["yc"] - r, s["xc"] + r, s["yc"] + r)
        if k == "ellipse":
            return (s["xc"] - s["xr"], s["yc"] - s["yr"], s["xc"] + s["xr"], s["yc"] + s["yr"])
        if k == "text":
            w = max(8.0, len(s["text"]) * max(5.0, s["size"] * 0.6))
            h = float(s["size"])
            ang = math.radians(s.get("_box_angle_deg", 0.0))
            ca, sa = math.cos(ang), math.sin(ang)
            x0, y0 = s["x"], s["y"]
            corners = (
                (x0, y0),
                (x0 + w * ca, y0 + w * sa),
                (x0 + w * ca - h * sa, y0 + w * sa + h * ca),
                (x0 - h * sa, y0 + h * ca),
            )
            xs = [p[0] for p in corners]
            ys = [p[1] for p in corners]
            return (min(xs), min(ys), max(xs), max(ys))
        return (0.0, 0.0, 0.0, 0.0)

    def _item_bbox(self, item_id: str) -> tuple[float, float, float, float]:
        members = self._resolve_members(item_id)
        boxes = [self._shape_bbox(self.shapes[m]) for m in members]
        return (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        )

    def _translate_shape(self, s: dict[str, Any], dx: float, dy: float) -> None:
        k = s["kind"]
        if k in ("line", "polyline", "sketch", "polygon", "bezier"):
            s["pts"] = [(x + dx, y + dy) for x, y in s["pts"]]
        elif k in ("rect", "rbox"):
            s["x1"] += dx
            s["x2"] += dx
            s["y1"] += dy
            s["y2"] += dy
        elif k in ("circle", "ellipse", "arc", "pieslice"):
            s["xc"] += dx
            s["yc"] += dy
        elif k == "text":
            s["x"] += dx
            s["y"] += dy
        if "_pivot" in s:
            s["_pivot"] = (s["_pivot"][0] + dx, s["_pivot"][1] + dy)

    def _translate_item(self, item_id: str, dx: float, dy: float) -> None:
        for mid in self._resolve_members(item_id):
            self._translate_shape(self.shapes[mid], dx, dy)
        if item_id in self._group_pivots:
            px, py = self._group_pivots[item_id]
            self._group_pivots[item_id] = (px + dx, py + dy)

    def group(self, ids: Sequence[str]) -> str:
        if not ids:
            raise ValueError("group() requires at least one shape ID")
        members: list[str] = []
        seen: set[str] = set()
        for item_id in ids:
            for mid in self._resolve_members(item_id):
                if mid not in seen:
                    seen.add(mid)
                    members.append(mid)
        gid = self._new_group_id()
        # Preserve relative order while promoting group to top layer
        ordered_members = [sid for sid in self.z_order if sid in seen]
        self.groups[gid] = ordered_members
        self._group_pivots.pop(gid, None)
        self.z_order = [sid for sid in self.z_order if sid not in seen] + ordered_members
        return gid

    def break_group(self, gid: str) -> list[str]:
        if gid not in self.groups:
            raise KeyError(f"Unknown group ID: {gid!r}")
        self._group_pivots.pop(gid, None)
        return self.groups.pop(gid)

    ungroup = break_group

    def bring_to_front(self, item_id: str) -> list[str]:
        members = self._resolve_members(item_id)
        mset = set(members)
        moving = [sid for sid in self.z_order if sid in mset]
        self.z_order = [sid for sid in self.z_order if sid not in mset] + moving
        return list(self.z_order)

    def send_to_back(self, item_id: str) -> list[str]:
        members = self._resolve_members(item_id)
        mset = set(members)
        moving = [sid for sid in self.z_order if sid in mset]
        self.z_order = moving + [sid for sid in self.z_order if sid not in mset]
        return list(self.z_order)

    def align(self, ids: Sequence[str], mode: str) -> None:
        if len(ids) < 2:
            raise ValueError("align() requires at least 2 item IDs")
        m = str(mode).strip().lower()
        if m not in ALIGN_MODES:
            raise ValueError(
                f"Unknown align mode {mode!r}; expected one of {ALIGN_MODES}"
            )
        boxes = {iid: self._item_bbox(iid) for iid in ids}
        if m == "left":
            target = min(b[0] for b in boxes.values())
            for iid in ids:
                self._translate_item(iid, target - boxes[iid][0], 0.0)
        elif m == "right":
            target = max(b[2] for b in boxes.values())
            for iid in ids:
                self._translate_item(iid, target - boxes[iid][2], 0.0)
        elif m == "top":
            target = min(b[1] for b in boxes.values())
            for iid in ids:
                self._translate_item(iid, 0.0, target - boxes[iid][1])
        elif m == "bottom":
            target = max(b[3] for b in boxes.values())
            for iid in ids:
                self._translate_item(iid, 0.0, target - boxes[iid][3])
        elif m == "center_h":
            cx_avg = (min(b[0] for b in boxes.values()) + max(b[2] for b in boxes.values())) * 0.5
            for iid in ids:
                cur_cx = (boxes[iid][0] + boxes[iid][2]) * 0.5
                self._translate_item(iid, cx_avg - cur_cx, 0.0)
        elif m in ("center_v", "middle"):
            cy_avg = (min(b[1] for b in boxes.values()) + max(b[3] for b in boxes.values())) * 0.5
            for iid in ids:
                cur_cy = (boxes[iid][1] + boxes[iid][3]) * 0.5
                self._translate_item(iid, 0.0, cy_avg - cur_cy)
        elif m == "center":
            cx_avg = (min(b[0] for b in boxes.values()) + max(b[2] for b in boxes.values())) * 0.5
            cy_avg = (min(b[1] for b in boxes.values()) + max(b[3] for b in boxes.values())) * 0.5
            for iid in ids:
                cur_cx = (boxes[iid][0] + boxes[iid][2]) * 0.5
                cur_cy = (boxes[iid][1] + boxes[iid][3]) * 0.5
                self._translate_item(iid, cx_avg - cur_cx, cy_avg - cur_cy)
        elif m == "page_center":
            pcx, pcy = self.width * 0.5, self.height * 0.5
            for iid in ids:
                cur_cx = (boxes[iid][0] + boxes[iid][2]) * 0.5
                cur_cy = (boxes[iid][1] + boxes[iid][3]) * 0.5
                self._translate_item(iid, pcx - cur_cx, pcy - cur_cy)
        elif m == "even_spacing":
            ordered = sorted(ids, key=lambda i: (boxes[i][1] + boxes[i][3]) * 0.5)
            top_cy = (boxes[ordered[0]][1] + boxes[ordered[0]][3]) * 0.5
            bot_cy = (boxes[ordered[-1]][1] + boxes[ordered[-1]][3]) * 0.5
            step = (bot_cy - top_cy) / max(1, len(ordered) - 1)
            for idx, iid in enumerate(ordered[1:-1], start=1):
                target_cy = top_cy + idx * step
                cur_cy = (boxes[iid][1] + boxes[iid][3]) * 0.5
                self._translate_item(iid, 0.0, target_cy - cur_cy)

    def rotate(self, item_id: str, angle_deg: float) -> None:
        is_group = item_id in self.groups
        members = self._resolve_members(item_id)
        if is_group:
            if item_id not in self._group_pivots:
                x1, y1, x2, y2 = self._item_bbox(item_id)
                self._group_pivots[item_id] = ((x1 + x2) * 0.5, (y1 + y2) * 0.5)
            cx, cy = self._group_pivots[item_id]
        else:
            s0 = self.shapes[item_id]
            if "_pivot" not in s0:
                x1, y1, x2, y2 = self._shape_bbox(s0)
                s0["_pivot"] = ((x1 + x2) * 0.5, (y1 + y2) * 0.5)
            cx, cy = s0["_pivot"]

        ang = float(angle_deg)
        rad = math.radians(ang)
        is_right_angle = abs((ang % 90.0)) < 1e-6 or abs((ang % 90.0) - 90.0) < 1e-6

        for mid in members:
            s = self.shapes[mid]
            k = s["kind"]
            if k in ("line", "polyline", "sketch", "polygon", "bezier"):
                s["pts"] = [_rot_pt(px, py, cx, cy, rad) for px, py in s["pts"]]
            elif k in ("rect", "rbox"):
                corners = [
                    _rot_pt(s["x1"], s["y1"], cx, cy, rad),
                    _rot_pt(s["x2"], s["y1"], cx, cy, rad),
                    _rot_pt(s["x2"], s["y2"], cx, cy, rad),
                    _rot_pt(s["x1"], s["y2"], cx, cy, rad),
                ]
                if is_right_angle:
                    xs = [p[0] for p in corners]
                    ys = [p[1] for p in corners]
                    s["x1"], s["y1"], s["x2"], s["y2"] = min(xs), min(ys), max(xs), max(ys)
                else:
                    # Convert to 4-corner polygon on non-90 degree rotation
                    s["kind"] = "polygon"
                    s["pts"] = corners
                    for key in ("x1", "y1", "x2", "y2"):
                        s.pop(key, None)
            elif k in ("circle", "ellipse", "arc", "pieslice"):
                s["xc"], s["yc"] = _rot_pt(s["xc"], s["yc"], cx, cy, rad)
                if k in ("arc", "pieslice"):
                    beg_f = (s.get("_beg_f", float(s["beg"])) - ang * 10.0) % 3600.0
                    end_f = (s.get("_end_f", float(s["end"])) - ang * 10.0) % 3600.0
                    s["_beg_f"] = beg_f
                    s["_end_f"] = end_f
                    s["beg"] = int(round(beg_f)) % 3600
                    s["end"] = int(round(end_f)) % 3600
                elif k == "ellipse" and is_right_angle and int(round(ang / 90.0)) % 2 == 1:
                    s["xr"], s["yr"] = s["yr"], s["xr"]
            elif k == "text":
                s["x"], s["y"] = _rot_pt(s["x"], s["y"], cx, cy, rad)
                rot_f = (s.get("_rot_f", float(s["rotation"])) - ang * 10.0) % 3600.0
                s["_rot_f"] = rot_f
                s["rotation"] = int(round(rot_f)) % 3600
                s["_box_angle_deg"] = (s.get("_box_angle_deg", 0.0) + ang) % 360.0
            if is_group and "_pivot" in s:
                s["_pivot"] = _rot_pt(s["_pivot"][0], s["_pivot"][1], cx, cy, rad)

    def flip(self, item_id: str, axis: str) -> None:
        ax = str(axis).strip().lower()
        if ax in ("h", "horizontal"):
            horiz = True
        elif ax in ("v", "vertical"):
            horiz = False
        else:
            raise ValueError(f"Invalid flip axis {axis!r}; expected 'horizontal' or 'vertical'")

        is_group = item_id in self.groups
        members = self._resolve_members(item_id)
        x1, y1, x2, y2 = self._item_bbox(item_id)
        cx, cy = (x1 + x2) * 0.5, (y1 + y2) * 0.5

        for mid in members:
            s = self.shapes[mid]
            k = s["kind"]
            if k in ("line", "polyline", "sketch", "polygon", "bezier"):
                if horiz:
                    s["pts"] = [(2 * cx - px, py) for px, py in s["pts"]]
                else:
                    s["pts"] = [(px, 2 * cy - py) for px, py in s["pts"]]
            elif k in ("rect", "rbox"):
                if horiz:
                    nx1, nx2 = 2 * cx - s["x2"], 2 * cx - s["x1"]
                    s["x1"], s["x2"] = min(nx1, nx2), max(nx1, nx2)
                else:
                    ny1, ny2 = 2 * cy - s["y2"], 2 * cy - s["y1"]
                    s["y1"], s["y2"] = min(ny1, ny2), max(ny1, ny2)
            elif k in ("circle", "ellipse", "arc", "pieslice"):
                if horiz:
                    s["xc"] = 2 * cx - s["xc"]
                    if k in ("arc", "pieslice"):
                        s["beg"], s["end"] = (1800 - s["end"]) % 3600, (1800 - s["beg"]) % 3600
                        s.pop("_beg_f", None)
                        s.pop("_end_f", None)
                else:
                    s["yc"] = 2 * cy - s["yc"]
                    if k in ("arc", "pieslice"):
                        s["beg"], s["end"] = (-s["end"]) % 3600, (-s["beg"]) % 3600
                        s.pop("_beg_f", None)
                        s.pop("_end_f", None)
            elif k == "text" and is_group:
                # Standalone text cannot flip (GEM Draw Plus p. 4-18); grouped text mirrors inside group bbox
                tx1, ty1, tx2, ty2 = self._shape_bbox(s)
                if horiz:
                    s["x"] += (2.0 * cx - tx2) - tx1
                else:
                    s["y"] += (2.0 * cy - ty2) - ty1
            if "_pivot" in s and (k != "text" or is_group):
                px, py = s["_pivot"]
                s["_pivot"] = (2 * cx - px, py) if horiz else (px, 2 * cy - py)
        if is_group and item_id in self._group_pivots:
            gpx, gpy = self._group_pivots[item_id]
            self._group_pivots[item_id] = (2 * cx - gpx, gpy) if horiz else (gpx, 2 * cy - gpy)

    def snap_to_grid(self, item_id: str, grid: int = 8) -> None:
        g = int(grid)
        if g <= 0:
            raise ValueError("grid spacing must be positive")
        self._group_pivots.pop(item_id, None)
        for mid in self._resolve_members(item_id):
            s = self.shapes[mid]
            s.pop("_pivot", None)
            k = s["kind"]
            if k in ("line", "polyline", "sketch", "polygon", "bezier"):
                s["pts"] = [(self._snap_val(x, g), self._snap_val(y, g)) for x, y in s["pts"]]
            elif k in ("rect", "rbox"):
                s["x1"] = self._snap_val(s["x1"], g)
                s["y1"] = self._snap_val(s["y1"], g)
                s["x2"] = self._snap_val(s["x2"], g)
                s["y2"] = self._snap_val(s["y2"], g)
            elif k in ("circle", "ellipse", "arc", "pieslice"):
                s["xc"] = self._snap_val(s["xc"], g)
                s["yc"] = self._snap_val(s["yc"], g)
            elif k == "text":
                s["x"] = self._snap_val(s["x"], g)
                s["y"] = self._snap_val(s["y"], g)

    # --- Artline Layers, Combine, Trace & GEM Paint Hybrid ---

    def add_layer(self, name: str) -> str:
        clean = str(name).strip()
        if not clean:
            raise ValueError("Layer name cannot be empty")
        if clean not in self.layer_visibility:
            self.layers.append(clean)
            self.layer_visibility[clean] = True
        self.active_layer = clean
        return clean

    def set_layer_visible(self, name: str, visible: bool) -> None:
        if name not in self.layer_visibility:
            raise KeyError(f"Unknown layer {name!r}")
        self.layer_visibility[name] = bool(visible)

    def combine(self, ids: Sequence[str], mode: str = "blend", steps: int = 5) -> list[str]:
        """Artline Combine (mask / merge / blend 1..99 steps)."""
        m = str(mode).lower()
        if m not in ("mask", "merge", "blend"):
            raise ValueError("combine mode must be 'mask', 'merge', or 'blend'")
        if len(ids) < 2:
            raise ValueError("combine requires at least 2 shape IDs")
        for sid in ids:
            if sid not in self.shapes:
                raise KeyError(f"Unknown shape {sid!r}")
        if m == "merge":
            gid = self.group(ids)
            return [gid]
        if m == "mask":
            b1 = self._shape_bbox(self.shapes[ids[0]])
            b2 = self._shape_bbox(self.shapes[ids[1]])
            ix1, iy1 = max(b1[0], b2[0]), max(b1[1], b2[1])
            ix2, iy2 = min(b1[2], b2[2]), min(b1[3], b2[3])
            if ix2 > ix1 and iy2 > iy1:
                return [self.add_shape("rect", x1=ix1, y1=iy1, x2=ix2, y2=iy2)]
            return []
        # Blend
        n_steps = max(1, min(99, int(steps)))
        s1 = self.shapes[ids[0]]
        s2 = self.shapes[ids[1]]
        b1 = self._shape_bbox(s1)
        b2 = self._shape_bbox(s2)
        created: list[str] = []
        for i in range(1, n_steps + 1):
            t = i / float(n_steps + 1)
            x1 = b1[0] + (b2[0] - b1[0]) * t
            y1 = b1[1] + (b2[1] - b1[1]) * t
            x2 = b1[2] + (b2[2] - b1[2]) * t
            y2 = b1[3] + (b2[3] - b1[3]) * t
            created.append(
                self.add_shape("rect", x1=x1, y1=y1, x2=x2, y2=y2, color=s1["color"])
            )
        return created

    def set_raster_pixel(self, x: int, y: int, color: int) -> None:
        ix, iy = int(x), int(y)
        if 0 <= ix < self.width and 0 <= iy < self.height:
            self.raster_pixels[(ix, iy)] = int(color) & 0xFF

    def flood_fill(self, x: int, y: int, color: int, boundary_color: int = -1) -> None:
        self.raster_ops.append(
            {
                "op": "flood_fill",
                "x": int(x),
                "y": int(y),
                "color": int(color) & 0xFF,
                "boundary_color": int(boundary_color),
            }
        )

    def import_img(self, data: bytes) -> dict[str, Any]:
        decoded = decode_gem_img(data)
        self._base_img = decoded
        return {
            "width": decoded["width"],
            "height": decoded["height"],
            "planes": decoded["planes"],
        }

    def trace_bitmap(self, img_bytes: bytes) -> list[str]:
        """Auto-trace .IMG scanline horizontal runs into vector rect elements."""
        decoded = decode_gem_img(img_bytes)
        w = decoded["width"]
        h = decoded["height"]
        px = decoded["pixels"]
        added: list[str] = []
        for y in range(h):
            x = 0
            while x < w:
                c = px[y * w + x]
                if c != 0:
                    start = x
                    while x < w and px[y * w + x] == c:
                        x += 1
                    added.append(
                        self.add_shape(
                            "rect",
                            x1=start,
                            y1=y,
                            x2=x - 1,
                            y2=y,
                            color=c,
                        )
                    )
                else:
                    x += 1
        return added

    def set_zoom(self, level: float) -> float:
        z = float(level)
        if z <= 0:
            raise ValueError("Zoom level must be positive")
        self.zoom = z
        return self.zoom

    def set_pan(self, x: int, y: int) -> tuple[int, int]:
        self.pan = (int(x), int(y))
        return self.pan

    # --- VDI Rendering, Import & Export ---

    def render_to_vdi(self, ws: VDIWorkstation) -> VDIWorkstation:
        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_clip(False)

        # White canvas background
        ws.vs_bkcolor(0)
        ws.v_clrwk()

        if self._base_img is not None:
            bw = self._base_img["width"]
            bh = self._base_img["height"]
            ws.v_cellarray((0, 0, min(ws.width - 1, bw - 1), min(ws.height - 1, bh - 1)), bw, bh, self._base_img["pixels"])

        for (px, py), col in self.raster_pixels.items():
            if 0 <= px < ws.width and 0 <= py < ws.height:
                ws.vsf_interior(FIS_SOLID)
                ws.vsf_color(col)
                ws.vr_recfl(px, py, px, py)

        for sid in self.z_order:
            s = self.shapes.get(sid)
            if s is None or not self.layer_visibility.get(s.get("layer", "Layer 1"), True):
                continue
            k = s["kind"]
            color = s["color"]
            fill_color = s["fill_color"]
            lw = s["line_width"]
            pat = s["pattern"]

            ws.vswr_mode(MD_REPLACE)
            ws.vsl_color(color)
            ws.vsl_type(s["line_type"])
            ws.vsl_width(max(1, lw))
            ws.vsl_ends(int(s["line_ends"][0]), int(s["line_ends"][1]))

            if color == 0:
                ws.vsf_interior(FIS_SOLID)
                ws.vsf_color(0)
                ws.vsf_perimeter(0)
            elif pat in ("none", 0):
                ws.vsf_interior(FIS_HOLLOW)
                ws.vsf_color(fill_color)
                ws.vsf_perimeter(1 if lw > 0 else 0)
            elif isinstance(pat, int) and pat > 0:
                ws.vsf_interior(FIS_PATTERN)
                ws.vsf_style(pat)
                ws.vsf_color(fill_color)
                ws.vsf_perimeter(1 if lw > 0 else 0)
            else:
                ws.vsf_interior(FIS_SOLID)
                ws.vsf_color(fill_color)
                ws.vsf_perimeter(1 if lw > 0 else 0)

            if s.get("shadow") and k in ("rect", "rbox", "polygon"):
                ws.vsf_interior(FIS_SOLID)
                ws.vsf_color(8)
                b = self._shape_bbox(s)
                ws.v_bar(b[0] + 4, b[1] + 4, b[2] + 4, b[3] + 4)
                ws.vsf_color(fill_color)

            if k in ("line", "polyline", "sketch"):
                ws.v_pline(s["pts"])
            elif k == "polygon":
                ws.v_fillarea(s["pts"])
            elif k == "bezier":
                if s.get("closed"):
                    ws.v_bez_fill(s["pts"], s.get("bezarr"))
                else:
                    ws.v_bez(s["pts"], s.get("bezarr"))
            elif k == "rect":
                if s.get("fountain"):
                    f = s["fountain"]
                    steps = max(2, int(f.get("steps", 6)))
                    c0 = int(f.get("start_color", color)) & 0xFF
                    c1 = int(f.get("end_color", fill_color)) & 0xFF
                    x1, y1, x2, y2 = s["x1"], s["y1"], s["x2"], s["y2"]
                    band_h = max(1.0, (y2 - y1) / steps)
                    for step in range(steps):
                        ws.vsf_color(c0 if step < steps // 2 else c1)
                        ws.v_bar(x1, y1 + step * band_h, x2, min(y2, y1 + (step + 1) * band_h))
                elif color == 0:
                    ws.vr_recfl(s["x1"], s["y1"], s["x2"], s["y2"])
                else:
                    ws.v_bar(s["x1"], s["y1"], s["x2"], s["y2"])
            elif k == "rbox":
                if pat in ("none", 0):
                    ws.v_rbox(s["x1"], s["y1"], s["x2"], s["y2"])
                else:
                    ws.v_rfbox(s["x1"], s["y1"], s["x2"], s["y2"])
            elif k == "circle":
                ws.v_circle(s["xc"], s["yc"], s["r"])
            elif k == "ellipse":
                ws.v_ellipse(s["xc"], s["yc"], s["xr"], s["yr"])
            elif k == "arc":
                ws.v_arc(s["xc"], s["yc"], s["r"], s["beg"], s["end"])
            elif k == "pieslice":
                ws.v_pieslice(s["xc"], s["yc"], s["r"], s["beg"], s["end"])
            elif k == "text":
                try:
                    ws.vst_font(s["font"])
                except KeyError:
                    ws.vst_font("ZoeMono")
                ws.vst_height(s["size"])
                ws.vst_color(color)
                ws.vst_rotation(s["rotation"])
                ws.vst_effects(s["effects"])
                ws.v_gtext(s["x"], s["y"], s["text"])
                ws.vst_rotation(0)

        for op in self.raster_ops:
            if op["op"] == "flood_fill":
                ws.vsf_interior(FIS_SOLID)
                ws.vsf_color(op["color"])
                ws.v_contourfill(op["x"], op["y"], op["boundary_color"])

        return ws

    def export_gem(self) -> bytes:
        ws = VDIWorkstation(self.width, self.height, font_manager=self.font_manager)
        if self.shapes or self._base_img or self.raster_pixels or self.raster_ops:
            self.render_to_vdi(ws)
        return ws.to_gem_bytes()

    def export_img(self, planes: int = 4) -> bytes:
        ws = VDIWorkstation(self.width, self.height, font_manager=self.font_manager)
        if self.shapes or self._base_img or self.raster_pixels or self.raster_ops:
            self.render_to_vdi(ws)
        return ws.to_img_bytes(planes=planes)

    def import_gem(self, data: bytes) -> list[str]:
        """Decode .GEM metafile and translate GemMetaRecords into DrawPlusCanvas shapes."""
        parsed = decode_gem_metafile(data)
        ex1, ey1, ex2, ey2 = parsed["extents"]
        ew = max(1, ex2 - ex1)
        eh = max(1, ey2 - ey1)
        need_scale = ex2 > self.width or ey2 > self.height or ex1 < 0 or ey1 < 0

        def sx(x: int) -> float:
            if not need_scale:
                return float(x)
            return ((x - ex1) / float(ew)) * max(1, self.width - 1)

        def sy(y: int) -> float:
            if not need_scale:
                return float(y)
            return ((y - ey1) / float(eh)) * max(1, self.height - 1)

        def srad(rx: int, ry: int) -> tuple[float, float]:
            if not need_scale:
                return (float(max(0, rx)), float(max(0, ry)))
            return (
                max(1.0, (abs(rx) / float(ew)) * max(1, self.width - 1)),
                max(1.0, (abs(ry) / float(eh)) * max(1, self.height - 1)),
            )

        line_color = 1
        line_type = LT_SOLID
        line_width = 1
        fill_color = 1
        text_color = 1
        text_height = 14
        text_rotation = 0
        text_effects = 0
        fill_interior = FIS_SOLID
        fill_style = 1
        added: list[str] = []

        def _cur_pattern() -> str | int | None:
            if fill_interior == FIS_HOLLOW:
                return "none"
            if fill_interior in (FIS_PATTERN, 3):
                return max(1, int(fill_style))
            return None

        for rec in parsed["records"]:
            cmd, sub = rec.command, rec.subcommand
            pts, ints = rec.points, rec.integers
            if cmd == 15 and ints:
                line_type = ints[0]
            elif cmd == 16 and pts:
                line_width = max(1, pts[0][0])
            elif cmd == 17 and ints:
                line_color = ints[0]
            elif cmd == 25 and ints:
                fill_color = ints[0]
            elif cmd == 22 and ints:
                text_color = ints[0]
            elif cmd == 23 and ints:
                fill_interior = ints[0]
            elif cmd == 24 and ints:
                fill_style = ints[0]
            elif cmd == 12 and pts:
                text_height = max(6, pts[0][1])
            elif cmd == 13 and ints:
                text_rotation = ints[0] % 3600
            elif cmd == 106 and ints:
                text_effects = ints[0]
            elif cmd == 107 and ints:
                text_height = max(6, int(round(ints[0] * 96 / 72)))
            elif cmd == 103 and pts and ints:
                self.flood_fill(
                    int(round(sx(pts[0][0]))),
                    int(round(sy(pts[0][1]))),
                    fill_color,
                    ints[0],
                )
            elif cmd == 6 and len(pts) >= 2:
                spts = [(sx(x), sy(y)) for x, y in pts]
                if sub == 13 and len(spts) >= 4:
                    added.append(
                        self.add_shape(
                            "bezier",
                            pts=spts,
                            bezarr=ints or None,
                            color=line_color,
                            line_type=line_type,
                            line_width=line_width,
                        )
                    )
                else:
                    added.append(
                        self.add_shape(
                            "polyline",
                            pts=spts,
                            color=line_color,
                            line_type=line_type,
                            line_width=line_width,
                        )
                    )
            elif cmd == 8 and pts and ints:
                txt = "".join(chr(c & 0xFF) for c in ints)
                if txt:
                    added.append(
                        self.add_shape(
                            "text",
                            x=sx(pts[0][0]),
                            y=sy(pts[0][1]),
                            text=txt,
                            color=text_color,
                            size=text_height,
                            rotation=text_rotation,
                            effects=text_effects,
                        )
                    )
            elif cmd == 9 and len(pts) >= 3:
                spts = [(sx(x), sy(y)) for x, y in pts]
                if sub == 13 and len(spts) >= 4:
                    added.append(self.add_shape("bezier", pts=spts, bezarr=ints or None, color=fill_color, pattern=_cur_pattern(), closed=True))
                else:
                    added.append(self.add_shape("polygon", pts=spts, color=fill_color, pattern=_cur_pattern()))
            elif cmd == 114 and len(pts) >= 2:
                added.append(
                    self.add_shape(
                        "rect",
                        x1=sx(pts[0][0]),
                        y1=sy(pts[0][1]),
                        x2=sx(pts[1][0]),
                        y2=sy(pts[1][1]),
                        color=fill_color,
                    )
                )
            elif cmd == 11:
                if sub == 1 and len(pts) >= 2:
                    added.append(
                        self.add_shape(
                            "rect",
                            x1=sx(pts[0][0]),
                            y1=sy(pts[0][1]),
                            x2=sx(pts[1][0]),
                            y2=sy(pts[1][1]),
                            color=fill_color,
                            pattern=_cur_pattern(),
                        )
                    )
                elif sub == 2 and len(pts) >= 2 and len(ints) >= 2:
                    rx, _ = srad(pts[1][0], pts[1][0])
                    added.append(
                        self.add_shape("arc", xc=sx(pts[0][0]), yc=sy(pts[0][1]), r=rx, beg=ints[0], end=ints[1], color=line_color)
                    )
                elif sub == 3 and len(pts) >= 2 and len(ints) >= 2:
                    rx, _ = srad(pts[1][0], pts[1][0])
                    added.append(
                        self.add_shape("pieslice", xc=sx(pts[0][0]), yc=sy(pts[0][1]), r=rx, beg=ints[0], end=ints[1], color=fill_color, pattern=_cur_pattern())
                    )
                elif sub == 4 and len(pts) >= 2:
                    rx, _ = srad(pts[1][0], pts[1][0])
                    added.append(
                        self.add_shape("circle", xc=sx(pts[0][0]), yc=sy(pts[0][1]), r=rx, color=fill_color, pattern=_cur_pattern())
                    )
                elif sub == 5 and len(pts) >= 2:
                    rx, ry = srad(pts[1][0], pts[1][1])
                    added.append(
                        self.add_shape("ellipse", xc=sx(pts[0][0]), yc=sy(pts[0][1]), xr=rx, yr=ry, color=fill_color, pattern=_cur_pattern())
                    )
                elif sub in (8, 9) and len(pts) >= 2:
                    added.append(
                        self.add_shape(
                            "rbox",
                            x1=sx(pts[0][0]),
                            y1=sy(pts[0][1]),
                            x2=sx(pts[1][0]),
                            y2=sy(pts[1][1]),
                            color=fill_color,
                            pattern="none" if sub == 8 else _cur_pattern(),
                        )
                    )
        return added

    def save(self, path: str | pathlib.Path) -> str:
        """Save .GEM or .IMG creating .BAK backup on overwrite (no missing-parent mkdir)."""
        target = pathlib.Path(path)
        if target.exists():
            target.with_suffix(".bak").write_bytes(target.read_bytes())
        if target.suffix.lower() == ".img":
            target.write_bytes(self.export_img())
        else:
            target.write_bytes(self.export_gem())
        return str(target)
