"""Zoe Creative Intelligence Frontier OS Desktop Shell & UI Hosts."""

from __future__ import annotations

from .desktop_shell import (
    DEFAULT_APP_BINDINGS,
    OUTPUT_DEVICES,
    OUTPUT_FIT_MODES,
    STATIONERY_PADS,
    DesktopPreferences,
    DesktopShell,
    HyperCardStack,
)
from .tk_desktop import TkDesktopApp, TkGemDesktop
from .web_server import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    MAX_BODY_BYTES,
    build_desktop_html,
    create_server,
    serve,
)

__all__ = [
    "DEFAULT_APP_BINDINGS",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "DesktopPreferences",
    "DesktopShell",
    "HyperCardStack",
    "MAX_BODY_BYTES",
    "OUTPUT_DEVICES",
    "OUTPUT_FIT_MODES",
    "STATIONERY_PADS",
    "TkDesktopApp",
    "TkGemDesktop",
    "build_desktop_html",
    "create_server",
    "serve",
]
