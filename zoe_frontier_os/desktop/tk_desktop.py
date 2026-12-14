"""Native Tkinter GEM Desktop Host for Zoe Creative Intelligence Frontier OS."""

from __future__ import annotations

import math
from typing import Any

from zoe_frontier_os import EPISTEMIC_INVARIANTS
from zoe_frontier_os.core.aes import (
    AESKernel,
    GRECT,
    NAME,
    CLOSER,
    MOVER,
    SIZER,
)
from zoe_frontier_os.core.tk_host import TkHostAdapter
from zoe_frontier_os.core.vdi import VDIWorkstation
from zoe_frontier_os.teamwork.engine import TeamworkEngine
from zoe_frontier_os.teamwork.seats import SeatRegistry
from .desktop_shell import DesktopShell


def _hex_to_rgb1000(hex_color: str) -> tuple[int, int, int]:
    raw = hex_color.strip().lstrip("#")
    if len(raw) != 6:
        return (800, 800, 800)
    try:
        r = int(raw[0:2], 16)
        g = int(raw[2:4], 16)
        b = int(raw[4:6], 16)
        return (int(r * 1000 / 255), int(g * 1000 / 255), int(b * 1000 / 255))
    except ValueError:
        return (800, 800, 800)


class TkGemDesktop:
    """Renders the GEM Spatial Desktop, 9-Sister Hex Mesh & Windows via VDI + TkHostAdapter."""

    def __init__(
        self,
        shell: DesktopShell | None = None,
        registry: SeatRegistry | None = None,
        engine: TeamworkEngine | None = None,
        width: int = 800,
        height: int = 600,
        headless: bool | None = None,
    ) -> None:
        self.shell = shell if shell is not None else DesktopShell()
        self.registry = registry if registry is not None else SeatRegistry()
        self.engine = (
            engine if engine is not None else TeamworkEngine(registry=self.registry)
        )
        self.width = int(width)
        self.height = int(height)

        self.ws = VDIWorkstation(
            width=self.width,
            height=self.height,
            font_manager=self.shell.font_manager,
        )
        self.ws.v_opnwk()
        self.aes: AESKernel = self.shell.aes
        self.host = TkHostAdapter(
            width=self.width,
            height=self.height,
            title="Zoe Creative Intelligence Frontier OS - GEM Desktop",
            headless=headless,
        )
        self.window_handles: list[int] = []

    def render_desktop(self) -> dict[str, Any]:
        """Draw GEM menu bar, desktop icons, AES windows, and 9-sister hex dock."""
        w, h = self.width, self.height
        self.ws.v_clrwk()

        # GEM desktop background (classic cyan-teal dithered feel)
        self.ws.vs_color(8, (110, 260, 340))
        self.ws.vs_color(9, (880, 910, 950))
        self.ws.vs_color(10, (120, 140, 200))
        self.ws.vsf_interior(1)
        self.ws.vsf_color(8)
        self.ws.vr_recfl(0, 0, w - 1, h - 1)

        # GEM Top Menu Bar
        self.ws.vsf_color(9)
        self.ws.vr_recfl(0, 0, w - 1, 24)
        self.ws.vsl_color(1)
        self.ws.v_pline([(0, 24), (w - 1, 24)])
        self.ws.vst_color(1)
        self.ws.v_gtext(12, 17, "Desk   File   View   Studio   Teamwork   Docs")

        # Spatial Desktop Icons on right column
        icon_x = w - 108
        for idx, name in enumerate(
            ("A: FLOPPY", "C: HARD", "D: ARCHIVE", "STATIONERY", "GEM OUTPUT", "PRINTER", "TRASH")
        ):
            iy = 42 + idx * 72
            self.ws.vsf_color(9)
            self.ws.v_bar(icon_x, iy, icon_x + 84, iy + 46)
            self.ws.vsl_color(1)
            self.ws.v_pline(
                [
                    (icon_x, iy),
                    (icon_x + 84, iy),
                    (icon_x + 84, iy + 46),
                    (icon_x, iy + 46),
                    (icon_x, iy),
                ]
            )
            self.ws.v_gtext(icon_x + 6, iy + 60, name[:12])

        # Open AES Window for 9-Sister Hexagonal Honeycomb Dock
        if not self.window_handles:
            kind = NAME | CLOSER | MOVER | SIZER
            wh = self.aes.wind_create(kind, GRECT(24, 40, w - 150, h - 104))
            if wh > 0:
                self.aes.wind_open(wh, GRECT(24, 40, min(610, w - 160), min(466, h - 114)))
                self.window_handles.append(wh)

        wx, wy, ww, wh_px = 28, 44, min(600, w - 160), min(456, h - 114)
        self.ws.vsf_color(0)
        self.ws.v_bar(wx, wy, wx + ww, wy + wh_px)
        self.ws.vsf_color(10)
        self.ws.vr_recfl(wx, wy, wx + ww, wy + 24)
        self.ws.vst_color(0)
        self.ws.v_gtext(wx + 12, wy + 17, "/teamwork/teamwork - 9-Sister Honeycomb Mesh")

        # Draw each registered seat/petal as a flat-topped hex node
        cx0 = wx + ww * 0.48
        cy0 = wy + wh_px * 0.50
        radius = 32.0
        seats = self.registry.list_seats(include_petals=True)
        for idx, seat in enumerate(seats):
            c_idx = 11 + (idx % 5)
            self.ws.vs_color(c_idx, _hex_to_rgb1000(seat.color))
            px = cx0 + radius * 1.55 * seat.q
            py = cy0 + radius * math.sqrt(3.0) * (seat.r + seat.q / 2.0)
            hex_pts = [
                (
                    px + 24.0 * math.cos(math.radians(60 * k)),
                    py + 24.0 * math.sin(math.radians(60 * k)),
                )
                for k in range(7)
            ]
            self.ws.vsf_color(c_idx)
            self.ws.v_fillarea(hex_pts[:-1])
            self.ws.vsl_color(1)
            self.ws.v_pline(hex_pts)
            self.ws.vst_color(1)
            self.ws.v_gtext(px - 18, py + 4, seat.name[:8])

        summary = self.shell.summary()
        self.ws.vst_color(1)
        self.ws.v_gtext(
            wx + 12,
            wy + wh_px - 14,
            f"Font: {summary['active_font']} | Docs: {summary['total_docs']} | BFS: {summary['bfs_indexed']}",
        )

        # Creative Studio Phase 2 & M4 Launcher Dock along bottom desktop strip
        dock_y = max(wy + wh_px + 10, h - 42)
        studio_labels = ("KALEID", "TURTLE", "BAS/FTH", "SID", "C64/ART", "WCHART", "FLIGHT")
        gap = 6
        btn_w = max(56, (ww - gap * (len(studio_labels) - 1)) // len(studio_labels))
        for idx, label in enumerate(studio_labels):
            bx = wx + idx * (btn_w + gap)
            self.ws.vsf_color(9)
            self.ws.v_bar(bx, dock_y, bx + btn_w, min(h - 8, dock_y + 28))
            self.ws.vsl_color(1)
            self.ws.v_pline(
                [
                    (bx, dock_y),
                    (bx + btn_w, dock_y),
                    (bx + btn_w, min(h - 8, dock_y + 28)),
                    (bx, min(h - 8, dock_y + 28)),
                    (bx, dock_y),
                ]
            )
            self.ws.vst_color(1)
            self.ws.v_gtext(bx + 6, min(h - 14, dock_y + 19), label)

        present_info = self.host.present_vdi(self.ws)
        return {
            "ok": True,
            "headless": present_info["headless"],
            "present_count": present_info["present_count"],
            "size": present_info["size"],
            "ppm_sha256": present_info["ppm_sha256"],
            "seats_rendered": len(seats),
            "windows": len(self.window_handles),
            "studio_apps": (
                "kaleidoscope",
                "turtle",
                "basic",
                "forth",
                "sid",
                "c64_sprite",
                "wordchart",
                "flight_hud",
                "artline_shorthand",
            ),
        }

    def launch_studio_app(self, app_name: str, **kwargs: Any) -> dict[str, Any]:
        """Run one of the Phase 2 pure-stdlib Creative Studio engines from the GEM Desktop."""
        key = str(app_name).strip().lower()
        if key == "kaleidoscope":
            from zoe_frontier_os.studio.kaleidoscope import KaleidoscopeCanvas

            canvas = KaleidoscopeCanvas(
                width=int(kwargs.get("width", 128)),
                height=int(kwargs.get("height", 128)),
                sectors=int(kwargs.get("sectors", 8)),
                mirror=bool(kwargs.get("mirror", True)),
            )
            canvas.stroke(72, 64, 108, 86)
            return {
                "ok": True,
                "app": "kaleidoscope",
                "state": canvas.get_state(),
                "png_bytes": len(canvas.to_png_bytes()),
            }
        if key == "turtle":
            from zoe_frontier_os.studio.turtle_graphics import TurtleEngine

            engine = TurtleEngine(width=160, height=160)
            program = str(kwargs.get("program", "REPEAT 6 [ FD 40 RT 60 ]"))
            res = engine.run(program)
            return {
                "ok": True,
                "app": "turtle",
                "result": res,
                "png_bytes": len(engine.to_png_bytes()),
            }
        if key == "basic":
            from zoe_frontier_os.studio.retro_langs import BasicInterpreter

            interp = BasicInterpreter()
            program = str(kwargs.get("program", '10 PRINT "ZOE FRONTIER BASIC"\n20 END'))
            interp.load_lines(program)
            res = interp.run()
            return {"ok": True, "app": "basic", "result": res}
        if key == "forth":
            from zoe_frontier_os.studio.retro_langs import ForthVM

            vm = ForthVM()
            program = str(kwargs.get("program", ": SQ DUP * ; 6 SQ ."))
            res = vm.eval(program)
            return {"ok": True, "app": "forth", "result": res}
        if key == "sid":
            from zoe_frontier_os.studio.music_maker import MultiTrackSIDComposer

            composer = MultiTrackSIDComposer()
            presets = composer.list_presets() if hasattr(composer, "list_presets") else []
            return {"ok": True, "app": "sid", "presets": presets}
        if key in ("c64_sprite", "sprite", "drawing"):
            from zoe_frontier_os.studio.drawing_studio import DrawingStudio

            mode = str(kwargs.get("mode", "multicolor"))
            studio = DrawingStudio(24, 21, mode=mode)
            for y in range(4, 17):
                for x in range(4, 20):
                    if x in (4, 19) or y in (4, 16) or x == y + 1:
                        studio.set_pixel(x, y, 2 if (x + y) % 2 == 0 else 3)
            raw_c64 = studio.export_c64_bytes(pad_64=False)
            ws = VDIWorkstation(384, 336, font_manager=self.shell.font_manager)
            studio.render_fat_bits(ws, zoom=14, show_grid=True)
            return {
                "ok": True,
                "app": "c64_sprite",
                "mode": studio.mode,
                "c64_bytes": len(raw_c64),
                "png_bytes": len(ws.to_png_bytes()),
                "contours": len(studio.trace_to_vector()),
                **EPISTEMIC_INVARIANTS,
            }
        if key == "wordchart":
            from zoe_frontier_os.presentation.wordchart import WORDCHART_TEMPLATES, WordChartDoc

            tpl = str(kwargs.get("template", "title_bullets"))
            if tpl not in WORDCHART_TEMPLATES:
                tpl = "title_bullets"
            orient = str(kwargs.get("orientation", "landscape"))
            doc = WordChartDoc(orientation=orient, font_manager=self.shell.font_manager)
            doc.create_from_template(
                tpl,
                zones={
                    "title": [str(kwargs.get("title", "Zoe Frontier OS · GEM WordChart"))],
                    "column_head": [str(kwargs.get("subtitle", "Digital Research Presentation Team"))],
                    "body": list(
                        kwargs.get(
                            "bullets",
                            [
                                "9-Sister Hexagonal Mesh",
                                "13-Part Watertight CAD Kit",
                                "7-Tab Playground + Artline Shorthand",
                            ],
                        )
                    ),
                    "footer": [str(kwargs.get("footer", "ZOE_WCH_V1 · Offline"))],
                },
            )
            ws = VDIWorkstation(640, 480, font_manager=self.shell.font_manager)
            doc.render_to_vdi(ws)
            gem_bytes = doc.export_gem()
            return {
                "ok": True,
                "app": "wordchart",
                "template": tpl,
                "orientation": orient,
                "gem_bytes": len(gem_bytes),
                "png_bytes": len(ws.to_png_bytes()),
                **EPISTEMIC_INVARIANTS,
            }
        if key in ("flight_hud", "flight_sim", "flight"):
            from zoe_frontier_os.studio.flight_sim import FlightSim

            airborne = bool(kwargs.get("airborne", True))
            sim = FlightSim(airborne=airborne)
            sim.set_controls(
                throttle=float(kwargs.get("throttle", 0.75 if airborne else 0.30)),
                elevator=float(kwargs.get("elevator", 0.02 if airborne else 0.0)),
                aileron=float(kwargs.get("aileron", 0.0)),
                rudder=float(kwargs.get("rudder", 0.0)),
                flaps=float(kwargs.get("flaps", 0.0)),
                gear=bool(kwargs.get("gear", not airborne)),
            )
            steps = max(1, int(kwargs.get("steps", 5)))
            st = sim.step(steps)
            ws = VDIWorkstation(520, 380, font_manager=self.shell.font_manager)
            sim.render_cockpit_and_3d(ws)
            return {
                "ok": True,
                "app": "flight_hud",
                "state": st.to_dict(),
                "png_bytes": len(ws.to_png_bytes()),
                "flight_control_authorized": False,
                **EPISTEMIC_INVARIANTS,
            }
        if key in ("artline_shorthand", "shorthand"):
            from zoe_frontier_os.presentation.draw_plus import DrawPlusCanvas
            from zoe_frontier_os.studio.drawing_studio import DrawingStudio

            canvas = DrawPlusCanvas(320, 240, font_manager=self.shell.font_manager)
            canvas.add_shape("bezier", pts=[(20, 180), (90, 30), (220, 210), (290, 60)], color=1)
            canvas.add_shape("polyline", pts=[(30, 120), (100, 60), (180, 160), (270, 90)], color=2)
            canvas.add_shape("ellipse", xc=160, yc=120, xr=60, yr=36, color=3)
            canvas.add_shape("rbox", x1=16, y1=16, x2=304, y2=224, color=4)
            gem_bytes = canvas.export_gem()

            spr = DrawingStudio(24, 21, mode="multicolor")
            spr.add_gradient((2, 2, 21, 18), [(0.0, 1), (0.5, 2), (1.0, 3)], kind="linear")
            c64_bytes = spr.export_c64_bytes(pad_64=False)
            return {
                "ok": True,
                "app": "artline_shorthand",
                "gem_bytes": len(gem_bytes),
                "c64_bytes": len(c64_bytes),
                "symbols": ["~BZ", "~PL", "~EL", "~AR", "~RB", "~DM", "~ST", "~AW", "~FG", "~MR", "~LS", "~TR"],
                **EPISTEMIC_INVARIANTS,
            }
        raise ValueError(f"Unknown studio app: {app_name!r}")

    def pump_events(self) -> int:
        return self.host.pump_events(self.aes)

    def launch(self, mainloop: bool = False) -> dict[str, Any]:
        info = self.render_desktop()
        if mainloop and not self.host.headless and self.host.root is not None:
            self.host.root.mainloop()
        return info

    def close(self) -> None:
        for wh in list(self.window_handles):
            try:
                self.aes.wind_close(wh)
                self.aes.wind_delete(wh)
            except Exception:
                pass
        self.window_handles.clear()
        self.host.close()


TkDesktopApp = TkGemDesktop
