"""Tkinter display & event host adapter for VDIWorkstation and AESKernel.

Uses native tkinter.PhotoImage(format="PPM") with zero PIL/Pillow dependency
and falls back gracefully to a deterministic headless framebuffer/event queue
whenever DISPLAY/WAYLAND_DISPLAY is unavailable or tk.TclError occurs.
"""

from __future__ import annotations

from collections import deque
import hashlib
import os
from typing import Any

from .aes import AESKernel
from .vdi import VDIWorkstation

try:
    import tkinter as tk
except ImportError:  # pragma: no cover
    tk = None  # type: ignore[assignment]


class TkHostAdapter:
    """Bridges VDIWorkstation raster output & input events to Tkinter or headless mode."""

    def __init__(
        self,
        width: int = 800,
        height: int = 600,
        title: str = "Zoe Frontier GEM Host",
        headless: bool | None = None,
    ) -> None:
        self.width = int(width)
        self.height = int(height)
        self.title = title
        self.root: Any = None
        self.canvas: Any = None
        self._photo: Any = None
        self._canvas_img_id: int | None = None

        self.present_count: int = 0
        self.last_ppm_bytes: bytes = b""
        self.last_ppm_sha256: str = ""
        self.last_size: tuple[int, int] = (self.width, self.height)
        self.event_queue: deque[dict[str, Any]] = deque()

        should_headless = headless is True or (
            headless is None
            and not os.environ.get("DISPLAY")
            and not os.environ.get("WAYLAND_DISPLAY")
        )
        if should_headless or tk is None:
            self.headless = True
            return

        try:
            self.root = tk.Tk()
            self.root.title(self.title)
            self.canvas = tk.Canvas(
                self.root,
                width=self.width,
                height=self.height,
                highlightthickness=0,
            )
            self.canvas.pack()
            self.canvas.bind("<Button-1>", self._on_tk_button_press)
            self.canvas.bind("<ButtonRelease-1>", self._on_tk_button_release)
            self.canvas.bind("<Motion>", self._on_tk_motion)
            self.root.bind("<Key>", self._on_tk_key)
            self.headless = False
        except Exception:
            self.root = None
            self.canvas = None
            self.headless = True

    def _on_tk_button_press(self, event: Any) -> None:
        self.inject_mouse(int(event.x), int(event.y), buttons=1, clicks=1)

    def _on_tk_button_release(self, event: Any) -> None:
        self.inject_mouse(int(event.x), int(event.y), buttons=0, clicks=0)

    def _on_tk_motion(self, event: Any) -> None:
        self.event_queue.append(
            {"type": "motion", "x": int(event.x), "y": int(event.y)}
        )

    def _on_tk_key(self, event: Any) -> None:
        self.inject_key(str(getattr(event, "keysym", "")), str(getattr(event, "char", "")))

    @staticmethod
    def build_ppm(ws: VDIWorkstation) -> bytes:
        header = f"P6\n{ws.width} {ws.height}\n255\n".encode("ascii")
        return header + ws.to_rgb_bytes()

    def present_vdi(self, ws: VDIWorkstation) -> dict[str, Any]:
        ppm = self.build_ppm(ws)
        digest = hashlib.sha256(ppm).hexdigest()
        self.last_ppm_bytes = ppm
        self.last_ppm_sha256 = digest
        self.last_size = (ws.width, ws.height)
        self.present_count += 1

        if not self.headless and self.root is not None and self.canvas is not None and tk is not None:
            try:
                self._photo = tk.PhotoImage(data=ppm, format="PPM")
                if self._canvas_img_id is None:
                    self._canvas_img_id = self.canvas.create_image(
                        0, 0, anchor="nw", image=self._photo
                    )
                else:
                    self.canvas.itemconfig(self._canvas_img_id, image=self._photo)
                self.root.update_idletasks()
            except Exception:
                pass

        return {
            "headless": self.headless,
            "present_count": self.present_count,
            "size": self.last_size,
            "ppm_sha256": digest,
        }

    def inject_mouse(
        self, x: int, y: int, buttons: int = 0, clicks: int = 1
    ) -> None:
        self.event_queue.append(
            {
                "type": "mouse",
                "x": int(x),
                "y": int(y),
                "buttons": int(buttons),
                "clicks": int(clicks),
            }
        )

    def inject_key(self, keysym: str, char: str = "") -> None:
        code = ord(char[0]) if char else (ord(keysym[0]) if keysym else 0)
        self.event_queue.append(
            {
                "type": "key",
                "keysym": keysym,
                "char": char,
                "keycode": code,
            }
        )

    def pump_events(self, aes: AESKernel | None = None) -> int:
        if not self.headless and self.root is not None:
            try:
                self.root.update_idletasks()
                self.root.update()
            except Exception:
                pass

        count = 0
        while self.event_queue:
            ev = self.event_queue.popleft()
            count += 1
            if aes is not None:
                etype = ev["type"]
                if etype == "mouse":
                    aes.mouse_x = ev["x"]
                    aes.mouse_y = ev["y"]
                    aes.mouse_buttons = ev["buttons"]
                    if ev["buttons"]:
                        aes.push_button(
                            ev["x"], ev["y"], buttons=ev["buttons"], clicks=ev.get("clicks", 1)
                        )
                elif etype == "motion":
                    aes.mouse_x = ev["x"]
                    aes.mouse_y = ev["y"]
                elif etype == "key":
                    aes.push_key(ev["keycode"])
        return count

    def close(self) -> None:
        if self.root is not None:
            try:
                self.root.destroy()
            except Exception:
                pass
            self.root = None
            self.canvas = None
