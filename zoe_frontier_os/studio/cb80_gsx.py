"""Clean-room Digital Research CBASIC Compiler GSX / GSX-86 Graphics Engine.

Bridges all 24 statements and functions from the CBASIC Compiler Language Graphics
Guide (Digital Research, May 1983, Table 1-1) directly onto zoe_frontier_os.core.vdi
(VDIWorkstation + GDOSManager ASSIGN.SYS) with pure Python 3.14 stdlib only:

  OUTPUT (5):       GRAPHIC PRINT, MAT FILL, MAT MARKER, MAT PLOT, PLOT
  FORMAT (9):       CHARACTER HEIGHT (SET/ASK), COLOR (SET/ASK), COLOR COUNT (ASK),
                    JUSTIFY (SET/ASK), LINE STYLE (SET/ASK), MARKER HEIGHT (SET/ASK),
                    MARKER TYPE (SET), STYLE COUNT (ASK), TEXT ANGLE (SET/ASK)
  VIEWING AREA (4): BOUNDS (SET/ASK), DEVICE (ASK), VIEWPORT (SET/ASK), WINDOW (SET/ASK)
  INPUT (1):        GRAPHIC INPUT
  CONTROL (6):      BEAM (SET/ASK), CLEAR, CLIP (SET/ASK), GRAPHIC CLOSE,
                    GRAPHIC OPEN, POSITION (SET/ASK)

Coordinate Contract (Graphics Guide Sec. 1.2.1):
  - Normalized Device Coordinates (NDC) begin at (0.0, 0.0) in the LOWER-LEFT corner
    and span [0.0, 1.0] x [0.0, 1.0] regardless of device dimensions.
  - World coordinates (WINDOW) transform linearly into VIEWPORT inside BOUNDS,
    clipped via Liang-Barsky when CLIP is ON, then projected onto VDIWorkstation.

Constitutional Invariants:
  advisory_only=True, clinical_action_authorized=False, cure_claim=False,
  wet_lab_validation_required=True, sentience_claimed=False,
  zoe_clone_claimed=False, l5_agi_qualified=False.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from typing import Any, Sequence

from zoe_frontier_os.core.vdi import (
    ALI_BASE,
    ALI_CENTER,
    ALI_LEFT,
    ALI_RIGHT,
    ALI_TOP,
    FIS_SOLID,
    GDOSManager,
    MD_REPLACE,
    VDIWorkstation,
)

GSX_GRAPHCOM_CONSTANTS: dict[str, int] = {
    "GSX.SCREEN": 1,
    "GSX.PLOTTER": 11,
    "GSX.PRINTER": 21,
    "GSX.METAFILE": 31,
    "GSX.OFF": 0,
    "GSX.ON": 1,
    "GSX.SOLID": 1,
    "GSX.LONGDASH": 2,
    "GSX.DOT": 3,
    "GSX.DASHDOT": 4,
    "GSX.DASH": 5,
    "GSX.DASHDOTDOT": 6,
    "GSX.WHITE": 0,
    "GSX.BLACK": 1,
    "GSX.RED": 2,
    "GSX.GREEN": 3,
    "GSX.BLUE": 4,
    "GSX.CYAN": 5,
    "GSX.YELLOW": 6,
    "GSX.MAGENTA": 7,
}

GSX_CONSTRUCT_CATALOG: tuple[str, ...] = (
    "GRAPHIC PRINT",
    "MAT FILL",
    "MAT MARKER",
    "MAT PLOT",
    "PLOT",
    "CHARACTER HEIGHT",
    "COLOR",
    "COLOR COUNT",
    "JUSTIFY",
    "LINE STYLE",
    "MARKER HEIGHT",
    "MARKER TYPE",
    "STYLE COUNT",
    "TEXT ANGLE",
    "BOUNDS",
    "DEVICE",
    "VIEWPORT",
    "WINDOW",
    "GRAPHIC INPUT",
    "BEAM",
    "CLEAR",
    "CLIP",
    "GRAPHIC CLOSE",
    "GRAPHIC OPEN",
    "POSITION",
)


def _clip_ndc_segment(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
) -> tuple[float, float, float, float] | None:
    """Liang-Barsky 2D segment clipper in NDC [xmin, xmax] x [ymin, ymax]."""
    dx = x1 - x0
    dy = y1 - y0
    p_vals = (-dx, dx, -dy, dy)
    q_vals = (x0 - xmin, xmax - x0, y0 - ymin, ymax - y0)
    u1, u2 = 0.0, 1.0
    for p, q in zip(p_vals, q_vals):
        if p == 0.0:
            if q < 0.0:
                return None
        else:
            t = q / p
            if p < 0.0:
                if t > u2:
                    return None
                if t > u1:
                    u1 = t
            else:
                if t < u1:
                    return None
                if t < u2:
                    u2 = t
    return (x0 + u1 * dx, y0 + u1 * dy, x0 + u2 * dx, y0 + u2 * dy)


@dataclass
class GSXInputEvent:
    x: float
    y: float
    key: int = 13


class CB80GSXEngine:
    """Device-independent GSX / GSX-86 graphics context backed by GEM VDIWorkstation."""

    COLOR_COUNT = 16
    STYLE_COUNT = 6

    def __init__(
        self,
        *,
        width: int = 640,
        height: int = 400,
        assign_sys: str | None = None,
        input_events: Sequence[GSXInputEvent | tuple[float, float, int]] = (),
    ) -> None:
        self.width = max(64, int(width))
        self.height = max(64, int(height))
        self.gdos = GDOSManager(assign_sys)
        self.ws = VDIWorkstation(width=self.width, height=self.height)
        self.is_open = False
        self.device_id = 1
        self.driver_name = self.gdos.config.devices.get(1, "SCREEN.SYS")

        # Viewing Area (NDC lower-left origin [0.0, 1.0] x [0.0, 1.0])
        self.bounds: tuple[float, float, float, float] = (0.0, 1.0, 0.0, 1.0)
        self.viewport: tuple[float, float, float, float] = (0.0, 1.0, 0.0, 1.0)
        self.window: tuple[float, float, float, float] = (0.0, 1.0, 0.0, 1.0)

        # Control state
        self.clip_enabled = True
        self.beam_on = False
        self.pos_x = 0.0
        self.pos_y = 0.0

        # Format state
        self.color = 4  # GEM Blue default on Obsidian/White workstation
        self.line_style = 1
        self.marker_type = 3
        self.marker_height = 0.025
        self.char_height = 0.035
        self.text_angle = 0.0  # radians (Graphics Guide Sec. 3 TEXT ANGLE)
        self.justify_h = 0  # 0=left, 1=center, 2=right
        self.justify_v = 0  # 0=base, 1=half, 2=cap/top

        self.ops_executed: list[str] = []
        self._input_queue: deque[GSXInputEvent] = deque()
        for ev in input_events:
            if isinstance(ev, GSXInputEvent):
                self._input_queue.append(ev)
            else:
                self._input_queue.append(GSXInputEvent(float(ev[0]), float(ev[1]), int(ev[2])))

    # ---- Coordinate transforms ----

    def _active_clip_ndc(self) -> tuple[float, float, float, float]:
        bx1, bx2, by1, by2 = self.bounds
        vx1, vx2, vy1, vy2 = self.viewport
        return (max(bx1, vx1), min(bx2, vx2), max(by1, vy1), min(by2, vy2))

    def world_to_ndc(self, wx: float, wy: float) -> tuple[float, float]:
        wx1, wx2, wy1, wy2 = self.window
        vx1, vx2, vy1, vy2 = self.viewport
        span_x = wx2 - wx1
        span_y = wy2 - wy1
        nx = vx1 if span_x == 0.0 else vx1 + ((wx - wx1) / span_x) * (vx2 - vx1)
        ny = vy1 if span_y == 0.0 else vy1 + ((wy - wy1) / span_y) * (vy2 - vy1)
        return (nx, ny)

    def ndc_to_world(self, nx: float, ny: float) -> tuple[float, float]:
        wx1, wx2, wy1, wy2 = self.window
        vx1, vx2, vy1, vy2 = self.viewport
        vspan_x = vx2 - vx1
        vspan_y = vy2 - vy1
        wx = wx1 if vspan_x == 0.0 else wx1 + ((nx - vx1) / vspan_x) * (wx2 - wx1)
        wy = wy1 if vspan_y == 0.0 else wy1 + ((ny - vy1) / vspan_y) * (wy2 - wy1)
        return (wx, wy)

    def ndc_to_px(self, nx: float, ny: float) -> tuple[int, int]:
        px = int(round(nx * (self.width - 1)))
        py = int(round((1.0 - ny) * (self.height - 1)))
        return (px, py)

    def _sync_vdi_clip(self) -> None:
        if not self.is_open:
            return
        if self.clip_enabled:
            cx1, cx2, cy1, cy2 = self._active_clip_ndc()
            px1, py_bot = self.ndc_to_px(cx1, cy1)
            px2, py_top = self.ndc_to_px(cx2, cy2)
            x_lo, x_hi = min(px1, px2), max(px1, px2)
            y_lo, y_hi = min(py_top, py_bot), max(py_top, py_bot)
            self.ws.vs_clip(True, (x_lo, y_lo, x_hi, y_hi))
        else:
            self.ws.vs_clip(False, (0, 0, self.width - 1, self.height - 1))

    def _sync_vdi_attrs(self) -> None:
        if not self.is_open:
            return
        self.ws.vswr_mode(MD_REPLACE)
        self.ws.vsl_color(self.color)
        self.ws.vsl_type(self.line_style)
        self.ws.vsm_color(self.color)
        self.ws.vsm_type(self.marker_type)
        self.ws.vsm_height(max(3, int(round(self.marker_height * self.height))))
        self.ws.vsf_interior(FIS_SOLID)
        self.ws.vsf_color(self.color)
        self.ws.vst_color(self.color)
        self.ws.vst_height(max(8, int(round(self.char_height * self.height))))
        deg_tenths = int(round(math.degrees(self.text_angle) * 10.0)) % 3600
        self.ws.vst_rotation(deg_tenths)
        h_map = {0: ALI_LEFT, 1: ALI_CENTER, 2: ALI_RIGHT}
        v_map = {0: ALI_BASE, 1: ALI_CENTER, 2: ALI_TOP}
        self.ws.vst_alignment(h_map.get(self.justify_h, ALI_LEFT), v_map.get(self.justify_v, ALI_BASE))
        self._sync_vdi_clip()

    def _ensure_open(self) -> None:
        if not self.is_open:
            self.graphic_open(1)

    # ---- CONTROL (6) ----

    def graphic_open(self, device_id: int = 1) -> int:
        dev = int(device_id)
        self.device_id = dev
        self.driver_name = self.gdos.config.devices.get(dev, "SCREEN.SYS")
        self.ws.v_opnwk([dev, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2])
        self.ws.v_clrwk()
        self.is_open = True
        self.bounds = (0.0, 1.0, 0.0, 1.0)
        self.viewport = (0.0, 1.0, 0.0, 1.0)
        self.window = (0.0, 1.0, 0.0, 1.0)
        self.pos_x = 0.0
        self.pos_y = 0.0
        self.beam_on = False
        self._sync_vdi_attrs()
        self.ops_executed.append("GRAPHIC OPEN")
        return dev

    def graphic_close(self) -> None:
        if self.is_open:
            self.ws.v_clswk(1)
            self.is_open = False
        self.ops_executed.append("GRAPHIC CLOSE")

    def clear(self) -> None:
        self._ensure_open()
        self.ws.v_clrwk()
        self.ops_executed.append("CLEAR")

    def set_clip(self, enabled: bool | int) -> None:
        self._ensure_open()
        self.clip_enabled = bool(int(enabled) != 0)
        self._sync_vdi_clip()
        self.ops_executed.append("SET CLIP")

    def ask_clip(self) -> int:
        self.ops_executed.append("ASK CLIP")
        return 1 if self.clip_enabled else 0

    def set_beam(self, on: bool | int) -> None:
        self._ensure_open()
        self.beam_on = bool(int(on) != 0)
        self.ops_executed.append("SET BEAM")

    def ask_beam(self) -> int:
        self.ops_executed.append("ASK BEAM")
        return 1 if self.beam_on else 0

    def set_position(self, x: float, y: float) -> None:
        self._ensure_open()
        nx0, ny0 = self.world_to_ndc(self.pos_x, self.pos_y)
        nx1, ny1 = self.world_to_ndc(float(x), float(y))
        if self.beam_on:
            self._draw_ndc_segment(nx0, ny0, nx1, ny1)
        self.pos_x = float(x)
        self.pos_y = float(y)
        self.ops_executed.append("SET POSITION")

    def ask_position(self) -> tuple[float, float]:
        self.ops_executed.append("ASK POSITION")
        return (self.pos_x, self.pos_y)

    # ---- VIEWING AREA (4) ----

    def ask_device(self) -> tuple[int, float, float]:
        self.ops_executed.append("ASK DEVICE")
        aspect_x = 1.0
        aspect_y = round(self.height / float(self.width), 6)
        return (self.device_id, aspect_x, aspect_y)

    def set_bounds(self, x1: float, x2: float, y1: float, y2: float) -> None:
        self._ensure_open()
        bx1, bx2 = max(0.0, min(1.0, float(x1))), max(0.0, min(1.0, float(x2)))
        by1, by2 = max(0.0, min(1.0, float(y1))), max(0.0, min(1.0, float(y2)))
        if bx2 <= bx1 or by2 <= by1:
            raise ValueError("BOUNDS requires x1 < x2 and y1 < y2 within [0, 1]")
        self.bounds = (bx1, bx2, by1, by2)
        self._sync_vdi_clip()
        self.ops_executed.append("SET BOUNDS")

    def ask_bounds(self) -> tuple[float, float, float, float]:
        self.ops_executed.append("ASK BOUNDS")
        return self.bounds

    def set_viewport(self, x1: float, x2: float, y1: float, y2: float) -> None:
        self._ensure_open()
        vx1, vx2 = max(0.0, min(1.0, float(x1))), max(0.0, min(1.0, float(x2)))
        vy1, vy2 = max(0.0, min(1.0, float(y1))), max(0.0, min(1.0, float(y2)))
        if vx2 <= vx1 or vy2 <= vy1:
            raise ValueError("VIEWPORT requires x1 < x2 and y1 < y2 within [0, 1]")
        self.viewport = (vx1, vx2, vy1, vy2)
        self._sync_vdi_clip()
        self.ops_executed.append("SET VIEWPORT")

    def ask_viewport(self) -> tuple[float, float, float, float]:
        self.ops_executed.append("ASK VIEWPORT")
        return self.viewport

    def set_window(self, x1: float, x2: float, y1: float, y2: float) -> None:
        self._ensure_open()
        wx1, wx2, wy1, wy2 = float(x1), float(x2), float(y1), float(y2)
        if wx2 == wx1 or wy2 == wy1:
            raise ValueError("WINDOW requires non-degenerate x1 != x2 and y1 != y2")
        self.window = (wx1, wx2, wy1, wy2)
        self.ops_executed.append("SET WINDOW")

    def ask_window(self) -> tuple[float, float, float, float]:
        self.ops_executed.append("ASK WINDOW")
        return self.window

    # ---- FORMAT (9) ----

    def set_color(self, idx: int) -> None:
        self._ensure_open()
        self.color = max(0, min(self.COLOR_COUNT - 1, int(idx)))
        self._sync_vdi_attrs()
        self.ops_executed.append("SET COLOR")

    def ask_color(self) -> int:
        self.ops_executed.append("ASK COLOR")
        return self.color

    def ask_color_count(self) -> int:
        self.ops_executed.append("ASK COLOR COUNT")
        return self.COLOR_COUNT

    def set_line_style(self, style: int) -> None:
        self._ensure_open()
        self.line_style = max(1, min(self.STYLE_COUNT, int(style)))
        self._sync_vdi_attrs()
        self.ops_executed.append("SET LINE STYLE")

    def ask_line_style(self) -> int:
        self.ops_executed.append("ASK LINE STYLE")
        return self.line_style

    def ask_style_count(self) -> int:
        self.ops_executed.append("ASK STYLE COUNT")
        return self.STYLE_COUNT

    def set_marker_type(self, mtype: int) -> None:
        self._ensure_open()
        self.marker_type = max(1, min(6, int(mtype)))
        self._sync_vdi_attrs()
        self.ops_executed.append("SET MARKER TYPE")

    def set_marker_height(self, h: float) -> None:
        self._ensure_open()
        self.marker_height = max(0.005, min(0.5, float(h)))
        self._sync_vdi_attrs()
        self.ops_executed.append("SET MARKER HEIGHT")

    def ask_marker_height(self) -> float:
        self.ops_executed.append("ASK MARKER HEIGHT")
        return self.marker_height

    def set_char_height(self, h: float) -> None:
        self._ensure_open()
        self.char_height = max(0.01, min(0.5, float(h)))
        self._sync_vdi_attrs()
        self.ops_executed.append("SET CHARACTER HEIGHT")

    def ask_char_height(self) -> float:
        self.ops_executed.append("ASK CHARACTER HEIGHT")
        return self.char_height

    def set_text_angle(self, radians: float) -> None:
        self._ensure_open()
        self.text_angle = float(radians)
        self._sync_vdi_attrs()
        self.ops_executed.append("SET TEXT ANGLE")

    def ask_text_angle(self) -> float:
        self.ops_executed.append("ASK TEXT ANGLE")
        return self.text_angle

    def set_justify(self, horiz: int, vert: int) -> None:
        self._ensure_open()
        self.justify_h = max(0, min(2, int(horiz)))
        self.justify_v = max(0, min(2, int(vert)))
        self._sync_vdi_attrs()
        self.ops_executed.append("SET JUSTIFY")

    def ask_justify(self) -> tuple[int, int]:
        self.ops_executed.append("ASK JUSTIFY")
        return (self.justify_h, self.justify_v)

    # ---- OUTPUT (5) ----

    def _draw_ndc_segment(self, nx0: float, ny0: float, nx1: float, ny1: float) -> None:
        if self.clip_enabled:
            cx1, cx2, cy1, cy2 = self._active_clip_ndc()
            clipped = _clip_ndc_segment(nx0, ny0, nx1, ny1, cx1, cy1, cx2, cy2)
            if clipped is None:
                return
            nx0, ny0, nx1, ny1 = clipped
        p0 = self.ndc_to_px(nx0, ny0)
        p1 = self.ndc_to_px(nx1, ny1)
        self._sync_vdi_attrs()
        self.ws.v_pline([p0, p1])

    def plot(self, x: float, y: float, *, draw_from_pos: bool = True) -> None:
        self._ensure_open()
        wx, wy = float(x), float(y)
        nx1, ny1 = self.world_to_ndc(wx, wy)
        if draw_from_pos and self.beam_on:
            nx0, ny0 = self.world_to_ndc(self.pos_x, self.pos_y)
            self._draw_ndc_segment(nx0, ny0, nx1, ny1)
        else:
            self._draw_ndc_segment(nx1, ny1, nx1, ny1)
        self.pos_x = wx
        self.pos_y = wy
        self.beam_on = True
        self.ops_executed.append("PLOT")

    def mat_plot(self, points: Sequence[tuple[float, float]]) -> None:
        self._ensure_open()
        pts = [(float(x), float(y)) for x, y in points]
        if len(pts) < 2:
            if len(pts) == 1:
                self.plot(pts[0][0], pts[0][1], draw_from_pos=False)
            return
        for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
            nx0, ny0 = self.world_to_ndc(x0, y0)
            nx1, ny1 = self.world_to_ndc(x1, y1)
            self._draw_ndc_segment(nx0, ny0, nx1, ny1)
        self.pos_x, self.pos_y = pts[-1]
        self.ops_executed.append("MAT PLOT")

    def mat_fill(self, points: Sequence[tuple[float, float]]) -> None:
        self._ensure_open()
        if len(points) < 3:
            return
        px_pts = [self.ndc_to_px(*self.world_to_ndc(float(x), float(y))) for x, y in points]
        self._sync_vdi_attrs()
        self.ws.v_fillarea(px_pts)
        self.pos_x, self.pos_y = float(points[-1][0]), float(points[-1][1])
        self.ops_executed.append("MAT FILL")

    def mat_marker(self, points: Sequence[tuple[float, float]]) -> None:
        self._ensure_open()
        cx1, cx2, cy1, cy2 = self._active_clip_ndc()
        px_pts: list[tuple[int, int]] = []
        for x, y in points:
            nx, ny = self.world_to_ndc(float(x), float(y))
            if self.clip_enabled and not (cx1 <= nx <= cx2 and cy1 <= ny <= cy2):
                continue
            px_pts.append(self.ndc_to_px(nx, ny))
        if px_pts:
            self._sync_vdi_attrs()
            self.ws.v_pmarker(px_pts)
        if points:
            self.pos_x, self.pos_y = float(points[-1][0]), float(points[-1][1])
        self.ops_executed.append("MAT MARKER")

    def graphic_print(self, text: str, *, x: float | None = None, y: float | None = None) -> None:
        self._ensure_open()
        wx = self.pos_x if x is None else float(x)
        wy = self.pos_y if y is None else float(y)
        nx, ny = self.world_to_ndc(wx, wy)
        px, py = self.ndc_to_px(nx, ny)
        self._sync_vdi_attrs()
        self.ws.v_gtext(px, py, str(text))
        self.pos_x, self.pos_y = wx, wy
        self.ops_executed.append("GRAPHIC PRINT")

    # ---- INPUT (1) ----

    def graphic_input(self) -> tuple[float, float, int]:
        self._ensure_open()
        self.ops_executed.append("GRAPHIC INPUT")
        if self._input_queue:
            ev = self._input_queue.popleft()
            self.pos_x, self.pos_y = ev.x, ev.y
            return (ev.x, ev.y, ev.key)
        return (self.pos_x, self.pos_y, 13)

    # ---- Exporters & Telemetry ----

    def to_png_bytes(self) -> bytes:
        return self.ws.to_png_bytes()

    def to_gem_bytes(self) -> bytes:
        return self.ws.to_gem_bytes()

    def to_img_bytes(self) -> bytes:
        return self.ws.to_img_bytes()

    def summary(self) -> dict[str, Any]:
        return {
            "width": self.width,
            "height": self.height,
            "device_id": self.device_id,
            "driver": self.driver_name,
            "is_open": self.is_open,
            "bounds": list(self.bounds),
            "viewport": list(self.viewport),
            "window": list(self.window),
            "clip_enabled": self.clip_enabled,
            "beam_on": self.beam_on,
            "position": [self.pos_x, self.pos_y],
            "color": self.color,
            "line_style": self.line_style,
            "ops_count": len(self.ops_executed),
            "distinct_ops": sorted(set(self.ops_executed)),
        }
