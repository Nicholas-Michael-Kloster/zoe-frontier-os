"""Native Tkinter GEM Desktop Host for Zoe Creative Intelligence Frontier OS."""

from __future__ import annotations

import math
from typing import Any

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
            title="Zoe Creative Intelligence Frontier OS — GEM Desktop",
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
        self.ws.v_gtext(12, 17, "Desk   File   View   Options   Teamwork   Docs")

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
            wh = self.aes.wind_create(kind, GRECT(24, 40, w - 150, h - 70))
            if wh > 0:
                self.aes.wind_open(wh, GRECT(24, 40, min(610, w - 160), min(500, h - 80)))
                self.window_handles.append(wh)

        wx, wy, ww, wh_px = 28, 44, min(600, w - 160), min(490, h - 80)
        self.ws.vsf_color(0)
        self.ws.v_bar(wx, wy, wx + ww, wy + wh_px)
        self.ws.vsf_color(10)
        self.ws.vr_recfl(wx, wy, wx + ww, wy + 24)
        self.ws.vst_color(0)
        self.ws.v_gtext(wx + 12, wy + 17, "/teamwork/teamwork — 9-Sister Honeycomb Mesh")

        # Draw each registered seat/petal as a flat-topped hex node
        cx0 = wx + ww * 0.48
        cy0 = wy + wh_px * 0.50
        radius = 34.0
        seats = self.registry.list_seats(include_petals=True)
        for idx, seat in enumerate(seats):
            c_idx = 11 + (idx % 5)
            self.ws.vs_color(c_idx, _hex_to_rgb1000(seat.color))
            px = cx0 + radius * 1.55 * seat.q
            py = cy0 + radius * math.sqrt(3.0) * (seat.r + seat.q / 2.0)
            hex_pts = [
                (
                    px + 25.0 * math.cos(math.radians(60 * k)),
                    py + 25.0 * math.sin(math.radians(60 * k)),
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

        present_info = self.host.present_vdi(self.ws)
        return {
            "ok": True,
            "headless": present_info["headless"],
            "present_count": present_info["present_count"],
            "size": present_info["size"],
            "ppm_sha256": present_info["ppm_sha256"],
            "seats_rendered": len(seats),
            "windows": len(self.window_handles),
        }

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
