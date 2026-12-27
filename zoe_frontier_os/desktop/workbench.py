"""Interactive pure-stdlib Frontier OS Workbench backend & HTML/CSS/JS UI.

Connects the browser GEM Desktop directly to the real from-scratch engines:
- Digital Research GEM Presentation Team (WordChart, Graph, Desktop Publisher)
- Bitstream Fontware & ZoeMono Font Switcher / Interactive Glyph Font Maker
- MOS 6581 SID 3-Voice & Multi-Track Music Maker (real PCM .WAV + VDI waveform/spectrum PNGs)
- C64 Sprite & Artline Drawing Studio (24x21 interactive canvas + C64 hex export)
- Deluxe Paint-Inspired Radial Kaleidoscope (N-fold symmetry, cycling, .GEM/.IMG export)
- Learnable / Teachable Logo Turtle Graphics (procedures, lessons, VDI PNG/.GEM export)
- 1980s Microcomputer BASIC & Forth Stack VM (sandboxed, zero eval/exec, low-res VDI)
- subLOGIC FS II-inspired 6-DOF Flight Simulator (real VDI 3D cockpit PNG)
- PETSc Scientific Computing Suite (KSP/SNES/TS/Tao + GEM Graph convergence)
- PC-Era Forgotten Ideas & Revivals (8 interactive demos)
- Offline Open-Archive (ftpmirror.your.org/pub/) & Software Lineage DAG
- Embedded In-OS Documentation & Interactive Teacher (0 markdown files)
"""

from __future__ import annotations

import base64
import dataclasses
import html
import json
import math
from typing import Any

from zoe_frontier_os import CONTRACT, EPISTEMIC_INVARIANTS, OS_NAME, __version__
from zoe_frontier_os.core.fontware import FontManager, FontwareEngine
from zoe_frontier_os.core.vdi import VDIWorkstation
from zoe_frontier_os.teamwork.seats import SeatRegistry
from .desktop_shell import DesktopShell
from .host_access import HostAccessEngine


HOST_TOOL_NAMES: tuple[str, ...] = (
    "host_fs_read",
    "host_fs_write",
    "host_fs_list",
    "host_fs_delete",
    "host_shell_exec",
    "host_desktop_launch",
    "host_browser_run",
    "host_mcp_list",
    "host_mcp_call",
    "host_skill_list",
    "host_skill_run",
    "host_agent_run",
)


MAX_SID_RENDER_SEC = 30.0
MAX_SID_ORDER_LEN = 256
MAX_SID_PATTERNS = 64
MAX_INTERPRETER_STEPS = 50000
MAX_TURTLE_DEPTH = 64


STUDIO_ATTRIBUTIONS: dict[str, dict[str, Any]] = {
    "kaleidoscope": {
        "tool": "Deluxe Paint Kaleidoscope",
        "creators": "Dan Silva & Electronic Arts",
        "work": "Deluxe Paint (Commodore Amiga)",
        "year": 1985,
        "note": (
            "Inspired by Dan Silva and Electronic Arts Deluxe Paint (1985, Commodore Amiga), "
            "whose real-time radial symmetry brush and color-register cycling defined interactive "
            "home-computer pixel art. Original implementation for Zoe Frontier OS."
        ),
    },
    "turtle_graphics": {
        "tool": "Logo Turtle Graphics",
        "creators": "Seymour Papert, Wally Feurzeig & Cynthia Solomon",
        "work": "Logo (Bolt Beranek and Newman)",
        "year": 1967,
        "note": (
            "Inspired by Seymour Papert, Wally Feurzeig, and Cynthia Solomon (Logo, BBN, 1967) "
            "and constructionist turtle geometry. Original implementation for Zoe Frontier OS."
        ),
    },
    "basic": {
        "tool": "1980s Microcomputer BASIC",
        "creators": "John G. Kemeny & Thomas E. Kurtz",
        "work": "Dartmouth BASIC",
        "year": 1964,
        "note": (
            "Inspired by John G. Kemeny & Thomas E. Kurtz (Dartmouth BASIC, 1964) and 1980s "
            "home-computer BASIC interpreters. Original implementation for Zoe Frontier OS."
        ),
    },
    "forth": {
        "tool": "Forth Stack Virtual Machine",
        "creators": "Charles H. Moore",
        "work": "Forth / FIG-Forth / Forth-83",
        "year": 1970,
        "note": (
            "Inspired by Charles H. Moore (Forth, 1970) and FIG-Forth / Forth-83 threaded stack "
            "machines. Original implementation for Zoe Frontier OS."
        ),
    },
    "cb80": {
        "tool": "Digital Research CB-80 / CB-86 & GSX Graphics",
        "creators": "Gordon Eubanks (Compiler Systems) & Digital Research",
        "work": "CBASIC Compiler (CB-80 / CB-86) & GSX Graphics Extension",
        "year": 1982,
        "note": (
            "Clean-room pure-stdlib implementation honoring Digital Research's 1981-1983 CB-80/CB-86 "
            "14-digit packed BCD compiler, bit-15 string ownership, LK-80/LINK86 overlays, multi-user "
            "LOCK/UNLOCK I/O, and 24-construct GSX device-independent graphics."
        ),
    },
    "sid_music_maker": {
        "tool": "Multi-Track MOS 6581 SID Composer",
        "creators": "Bob Yannes, Rob Hubbard & Martin Galway",
        "work": "MOS Technology 6581 SID (Commodore 64)",
        "year": 1982,
        "note": (
            "Honors Bob Yannes, architect of the MOS Technology 6581 SID (1982, Commodore 64), "
            "and pioneering C64 tracker composers Rob Hubbard and Martin Galway. "
            "Original implementation for Zoe Frontier OS."
        ),
    },
}


def _req_int_param(val: Any, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{name} must be an integer")
    return int(val)


def _req_finite_float_param(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{name} must be a finite number")
    return f


def _req_bool_param(val: Any, name: str) -> bool:
    if not isinstance(val, bool):
        raise ValueError(f"{name} must be a boolean")
    return val


def _b64_png(ws: VDIWorkstation) -> str:
    return "data:image/png;base64," + base64.b64encode(ws.to_png_bytes()).decode("ascii")


def _b64_png_bytes(png_bytes: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")


def _b64_wav(wav_bytes: bytes) -> str:
    return "data:audio/wav;base64," + base64.b64encode(wav_bytes).decode("ascii")


def _b64_raw(blob: bytes) -> str:
    return base64.b64encode(blob).decode("ascii")


SID_PRESETS: dict[str, dict[str, Any]] = {
    "frontier_arpeggio": {
        "label": "Frontier Arpeggio (Zoe · Gemma · Flora)",
        "bpm": 134,
        "filter_mode": "LP",
        "cutoff": 1450.0,
        "resonance": 0.45,
        "duration": 2.4,
        "voices": [
            {"seat": "zoe", "waveform": "pulse", "pw": 0.35, "notes": ["C4", "E4", "G4", "B4", "C5", "B4", "G4", "E4"]},
            {"seat": "gemma", "waveform": "sawtooth", "pw": 0.5, "notes": ["C3", "C3", "G2", "G2", "A2", "A2", "F2", "G2"]},
            {"seat": "flora", "waveform": "triangle", "pw": 0.5, "notes": ["G4", "C5", "E5", "G5", "E5", "D5", "C5", "B4"]},
        ],
    },
    "c64_anthem": {
        "label": "1984 C64 SID Anthem (Tosi · Tetra · Lumen)",
        "bpm": 142,
        "filter_mode": "BP",
        "cutoff": 1800.0,
        "resonance": 0.55,
        "duration": 2.4,
        "voices": [
            {"seat": "tosi", "waveform": "pulse", "pw": 0.25, "notes": ["A4", "C5", "E5", "A5", "G5", "E5", "D5", "E5"]},
            {"seat": "tetra", "waveform": "sawtooth", "pw": 0.5, "notes": ["A2", "A2", "F2", "F2", "C3", "C3", "G2", "E2"]},
            {"seat": "lumen", "waveform": "triangle", "pw": 0.5, "notes": ["E4", "A4", "C5", "E5", "D5", "C5", "B4", "G4"]},
        ],
    },
    "sisters_ambient": {
        "label": "Sisters Botanical Triad (Zoe · Sage · Eliza)",
        "bpm": 96,
        "filter_mode": "LP",
        "cutoff": 980.0,
        "resonance": 0.3,
        "duration": 2.8,
        "voices": [
            {"seat": "zoe", "waveform": "triangle", "pw": 0.5, "notes": ["D4", "F4", "A4", "C5", "D5", "C5", "A4", "F4"]},
            {"seat": "sage", "waveform": "triangle", "pw": 0.5, "notes": ["D3", "D3", "A2", "A2", "B2", "B2", "G2", "A2"]},
            {"seat": "eliza", "waveform": "pulse", "pw": 0.45, "notes": ["A4", "C5", "E5", "D5", "F5", "E5", "D5", "A4"]},
        ],
    },
    "hackers_pulse": {
        "label": "Zero-Cool Pulse Runner (Mono · Tosi · Zoe)",
        "bpm": 152,
        "filter_mode": "HP",
        "cutoff": 620.0,
        "resonance": 0.65,
        "duration": 2.2,
        "voices": [
            {"seat": "mono", "waveform": "sawtooth", "pw": 0.4, "notes": ["E4", "G4", "B4", "E5", "D5", "B4", "A4", "G4"]},
            {"seat": "tosi", "waveform": "pulse", "pw": 0.2, "notes": ["E2", "E2", "G2", "A2", "B2", "A2", "G2", "E2"]},
            {"seat": "zoe", "waveform": "pulse", "pw": 0.5, "notes": ["B4", "E5", "G5", "F#5", "E5", "D5", "B4", "E5"]},
        ],
    },
}


class WorkbenchSession:
    """Stateful pure-stdlib creative workbench backing the browser GEM Desktop."""

    def __init__(self, registry: SeatRegistry, shell: DesktopShell) -> None:
        from zoe_frontier_os.archive.open_archive import OpenArchiveStudio
        from zoe_frontier_os.docs_library.catalog import DocsLibrary
        from zoe_frontier_os.studio.drawing_studio import DrawingStudio
        from zoe_frontier_os.studio.flight_sim import FlightSim
        from zoe_frontier_os.studio.kaleidoscope import KaleidoscopeEngine
        from zoe_frontier_os.studio.music_maker import MultiTrackSIDComposer
        from zoe_frontier_os.studio.pc_revivals import PCRevivalsWorkbench
        from zoe_frontier_os.studio.retro_langs import BasicInterpreter, ForthVM
        from zoe_frontier_os.studio.turtle_graphics import TurtleEngine

        self.registry = registry
        self.shell = shell
        self.font_manager = FontManager()
        self.fontware = FontwareEngine()
        self.flight_sim = FlightSim(airborne=True)
        self.flight_sim.set_controls(throttle=0.72, elevator=0.02, aileron=0.0, rudder=0.0, flaps=0.0, gear=False)
        self.flight_sim.step(3)
        self.drawing = DrawingStudio()
        self._seed_default_sprite("hexagon")
        self.revivals = PCRevivalsWorkbench()
        self.archive = OpenArchiveStudio()
        self.docs = DocsLibrary()
        self.kaleidoscope = KaleidoscopeEngine(width=256, height=256, sectors=8, mirror=True)
        self.turtle = TurtleEngine(width=480, height=360, max_steps=50000, max_depth=64, seed=1967)
        self.basic = BasicInterpreter(max_steps=10000, canvas_width=160, canvas_height=100, seed=1984)
        self.forth = ForthVM(max_steps=10000)
        self.sid_composer = MultiTrackSIDComposer.from_preset("honeycomb_overture", sample_rate=22050)
        self.host_access = HostAccessEngine()

    def _seed_default_sprite(self, shape: str) -> None:
        self.drawing.new_sprite(24, 21, mode="multicolor")
        cx, cy = 12, 10
        if shape == "hexagon":
            for y in range(21):
                for x in range(24):
                    dx = abs(x - cx)
                    dy = abs(y - cy)
                    d = max(dy * 1.15, dx * 0.62 + dy * 0.58)
                    if 6.3 <= d <= 8.2:
                        self.drawing.set_pixel(x, y, 2)
                    elif d < 3.0:
                        self.drawing.set_pixel(x, y, 3)
                    elif d < 6.3 and (x + y) % 3 == 0:
                        self.drawing.set_pixel(x, y, 1)
        elif shape == "star":
            for y in range(21):
                for x in range(24):
                    dx, dy = x - cx, y - cy
                    r = math.hypot(dx, dy)
                    ang = math.atan2(dy, dx)
                    edge = 6.2 + 2.8 * math.cos(5.0 * ang)
                    if r <= edge:
                        self.drawing.set_pixel(x, y, 3 if r < 3.0 else 2)
        elif shape == "rocket":
            for y in range(2, 17):
                half = min(4, max(1, (y - 1) // 2)) if y < 8 else 4
                for x in range(cx - half, cx + half + 1):
                    c = 3 if (x == cx and 7 <= y <= 10) else 2
                    self.drawing.set_pixel(x, y, c)
            for y in range(13, 18):
                for dx in (5, 6):
                    if y >= 14 or dx == 5:
                        self.drawing.set_pixel(cx - dx, y, 1)
                        self.drawing.set_pixel(cx + dx, y, 1)
            for y in range(17, 20):
                for x in range(cx - 2, cx + 3):
                    if (x + y) % 2 == 0:
                        self.drawing.set_pixel(x, y, 3)
        elif shape == "heart":
            for y in range(21):
                for x in range(24):
                    nx = (x - cx) / 7.2
                    ny = -(y - cy) / 6.8
                    val = (nx * nx + ny * ny - 1.0) ** 3 - (nx * nx) * (ny ** 3)
                    if val <= 0.0:
                        self.drawing.set_pixel(x, y, 2 if val > -0.25 else 3)

    def catalog(self) -> dict[str, Any]:
        from zoe_frontier_os.presentation.graph import CHART_TYPES
        from zoe_frontier_os.presentation.wordchart import WORDCHART_TEMPLATES
        from zoe_frontier_os.studio.kaleidoscope import KALEIDOSCOPE_PALETTES, KaleidoscopeEngine
        from zoe_frontier_os.studio.music_maker import (
            MultiTrackSIDComposer,
            VALID_FILTER_MODES,
            VALID_WAVEFORMS,
        )
        from zoe_frontier_os.studio.cb80_compiler import CB80_SAMPLES
        from zoe_frontier_os.studio.retro_langs import BASIC_SAMPLES, FORTH_SAMPLES
        from zoe_frontier_os.studio.turtle_graphics import TURTLE_LESSONS

        active_font = self.font_manager.get_active_font()
        return {
            "ok": True,
            "wordchart_templates": sorted(WORDCHART_TEMPLATES.keys()),
            "graph_types": list(CHART_TYPES),
            "fonts": self.font_manager.list_fonts(),
            "active_font": active_font.name,
            "sid_presets": [
                {"id": k, "label": v["label"], "bpm": v["bpm"]}
                for k, v in SID_PRESETS.items()
            ],
            "revivals": self.revivals.list_revivals(),
            "doc_categories": self.docs.list_categories(),
            "docs": [
                {
                    "entry_id": e.entry_id,
                    "title": e.title,
                    "category": e.category,
                    "summary": e.summary,
                    "sisters": list(e.sisters),
                    "tutorial_steps": [
                        {"step_idx": s["step_idx"], "title": s["title"]}
                        for s in e.tutorial_steps
                    ],
                }
                for e in self.docs.list_entries()
            ],
            "archive_timeline": self.archive.timeline(),
            "archive_root": [
                {"name": e.name, "kind": e.kind, "path": e.path}
                for e in self.archive.browse("/pub/")
            ],
            "kaleidoscope_presets": KaleidoscopeEngine.list_presets(),
            "kaleidoscope_palettes": {
                name: [list(rgb) for rgb in pal]
                for name, pal in KALEIDOSCOPE_PALETTES.items()
            },
            "turtle_lessons": [
                {
                    "id": lid,
                    "title": spec["title"],
                    "description": spec["description"],
                    "code": spec["code"],
                }
                for lid, spec in TURTLE_LESSONS.items()
            ],
            "basic_samples": [
                {"id": k, "title": v["title"], "code": v["code"]}
                for k, v in BASIC_SAMPLES.items()
            ],
            "forth_samples": [
                {"id": k, "title": v["title"], "code": v["code"]}
                for k, v in FORTH_SAMPLES.items()
            ],
            "cb80_samples": [
                {"id": k, "title": v["title"], "code": v["code"]}
                for k, v in CB80_SAMPLES.items()
            ],
            "sid_multitrack_presets": MultiTrackSIDComposer.list_presets(),
            "sid_waveforms": list(VALID_WAVEFORMS),
            "sid_filter_modes": list(VALID_FILTER_MODES),
            "attributions": dict(STUDIO_ATTRIBUTIONS),
            "host_tools": list(HOST_TOOL_NAMES),
            "host_capabilities": self.host_access.capabilities(),
            **EPISTEMIC_INVARIANTS,
        }

    def run_tool(self, tool: str, params: dict[str, Any]) -> dict[str, Any]:
        t = (tool or "").strip()
        if t == "wordchart_render":
            return self._wordchart_render(params)
        if t == "graph_render":
            return self._graph_render(params)
        if t == "publisher_render":
            return self._publisher_render(params)
        if t == "font_preview":
            return self._font_preview(params)
        if t == "font_forge":
            return self._font_forge(params)
        if t == "sid_synth":
            return self._sid_synth(params)
        if t == "sprite_action":
            return self._sprite_action(params)
        if t == "flight_step":
            return self._flight_step(params)
        if t == "petsc_run":
            return self._petsc_run(params)
        if t == "revival_run":
            return self._revival_run(params)
        if t == "archive_browse":
            return self._archive_browse(params)
        if t == "archive_lineage":
            return self._archive_lineage(params)
        if t == "docs_open":
            return self._docs_open(params)
        if t == "docs_tutorial":
            return self._docs_tutorial(params)
        if t == "docs_teach_sister":
            return self._docs_teach_sister(params)
        if t == "kaleidoscope_action":
            return self._kaleidoscope_action(params)
        if t == "turtle_run":
            return self._turtle_run(params)
        if t == "basic_run":
            return self._basic_run(params)
        if t == "forth_run":
            return self._forth_run(params)
        if t == "cb80_run":
            return self._cb80_run(params)
        if t == "cb80_compile":
            return self._cb80_compile(params)
        if t == "sid_multitrack":
            return self._sid_multitrack(params)
        if t == "workstation_profile":
            return self._workstation_profile(params)
        if t == "crypto_bench":
            return self._crypto_bench(params)
        if t in HOST_TOOL_NAMES:
            return self._run_host_tool(t, params)
        raise ValueError(f"Unknown workbench tool: {tool!r}")

    def _run_host_tool(self, tool: str, params: dict[str, Any]) -> dict[str, Any]:
        if tool == "host_fs_read":
            if "path" not in params:
                raise ValueError("host_fs_read requires path")
            kw: dict[str, Any] = {}
            if "encoding" in params and params["encoding"] is not None:
                kw["encoding"] = params["encoding"]
            if "max_bytes" in params and params["max_bytes"] is not None:
                kw["max_bytes"] = params["max_bytes"]
            return self.host_access.fs_read(params["path"], **kw)
        if tool == "host_fs_write":
            if "path" not in params or "content" not in params:
                raise ValueError("host_fs_write requires path and content")
            kw = {}
            for k in ("append", "mkdirs", "encoding"):
                if k in params and params[k] is not None:
                    kw[k] = params[k]
            return self.host_access.fs_write(params["path"], params["content"], **kw)
        if tool == "host_fs_list":
            return self.host_access.fs_list(params.get("path"))
        if tool == "host_fs_delete":
            if "path" not in params:
                raise ValueError("host_fs_delete requires path")
            return self.host_access.fs_delete(params["path"])
        if tool == "host_shell_exec":
            if "command" not in params:
                raise ValueError("host_shell_exec requires command")
            kw = {}
            if "cwd" in params:
                kw["cwd"] = params.get("cwd")
            if "timeout" in params and params["timeout"] is not None:
                kw["timeout"] = params["timeout"]
            return self.host_access.shell_exec(params["command"], **kw)
        if tool == "host_desktop_launch":
            if "action" not in params:
                raise ValueError("host_desktop_launch requires action")
            kw = {}
            if "args" in params:
                kw["args"] = params.get("args")
            if "timeout" in params and params["timeout"] is not None:
                kw["timeout"] = params["timeout"]
            return self.host_access.desktop_launch(
                params["action"], params.get("target", ""), **kw
            )
        if tool == "host_browser_run":
            if "action" not in params:
                raise ValueError("host_browser_run requires action")
            kw = {}
            for k in ("url", "script", "headless", "timeout"):
                if k in params and params[k] is not None:
                    kw[k] = params[k]
            return self.host_access.browser_run(params["action"], **kw)
        if tool == "host_mcp_list":
            server = params.get("server")
            action = params.get("action") or ("list_tools" if server else "list_servers")
            kw = {}
            if server is not None:
                kw["server"] = server
            if "timeout" in params and params["timeout"] is not None:
                kw["timeout"] = params["timeout"]
            return self.host_access.mcp(action, **kw)
        if tool == "host_mcp_call":
            if "server" not in params or "tool" not in params:
                raise ValueError("host_mcp_call requires server and tool")
            kw = {"server": params["server"], "tool": params["tool"]}
            if "arguments" in params and params["arguments"] is not None:
                kw["arguments"] = params["arguments"]
            if "timeout" in params and params["timeout"] is not None:
                kw["timeout"] = params["timeout"]
            return self.host_access.mcp("call_tool", **kw)
        if tool == "host_skill_list":
            skill = params.get("skill")
            action = params.get("action") or ("read" if skill else "list")
            kw = {}
            if skill is not None:
                kw["skill"] = skill
            if "timeout" in params and params["timeout"] is not None:
                kw["timeout"] = params["timeout"]
            return self.host_access.skills(action, **kw)
        if tool == "host_skill_run":
            if "skill" not in params:
                raise ValueError("host_skill_run requires skill")
            kw = {"skill": params["skill"]}
            if "args" in params and params["args"] is not None:
                kw["args"] = params["args"]
            if "timeout" in params and params["timeout"] is not None:
                kw["timeout"] = params["timeout"]
            return self.host_access.skills("run", **kw)
        if tool == "host_agent_run":
            if "prompt" not in params:
                raise ValueError("host_agent_run requires prompt")
            kw = {}
            for k in ("cwd", "effort", "model", "timeout"):
                if k in params and params[k] is not None:
                    kw[k] = params[k]
            return self.host_access.agent_run(params["prompt"], **kw)
        raise ValueError(f"Unknown workbench tool: {tool!r}")

    def _workstation_profile(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.core.workstation import (
            build_phase_b_recommendations,
            capture_workstation_profile,
        )

        phase = params.get("phase", "before")
        if not isinstance(phase, str):
            raise ValueError("phase must be a string")
        run_bench = _req_bool_param(params.get("run_bench", False), "run_bench")
        bench_mb = _req_int_param(params.get("bench_megabytes", 4), "bench_megabytes")
        profile = capture_workstation_profile(
            phase=phase, run_bench=run_bench, bench_megabytes=bench_mb
        )
        recs = build_phase_b_recommendations(profile)
        return {
            "ok": True,
            **profile,
            "phase_b_recommendations": recs,
            **EPISTEMIC_INVARIANTS,
        }

    def _crypto_bench(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.core.crypto_engine import (
            benchmark_algorithms,
            detect_cpu_crypto_profile,
        )

        mb = _req_int_param(params.get("megabytes", 4), "megabytes")
        if not (1 <= mb <= 64):
            raise ValueError(f"megabytes must be between 1 and 64, got {mb}")
        prof = detect_cpu_crypto_profile()
        entries = [dataclasses.asdict(b) for b in benchmark_algorithms(megabytes=mb)]
        return {
            "ok": True,
            "contract": "zoe-crypto-bench/v1",
            "megabytes": mb,
            "host_profile": {
                "arch": prof.arch,
                "model": prof.model,
                "crypto_flags": list(prof.crypto_flags),
                "dispatch_hint": prof.dispatch_hint,
            },
            "crypto_bench": entries,
            **EPISTEMIC_INVARIANTS,
        }

    def _wordchart_render(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.presentation.wordchart import WORDCHART_TEMPLATES, WordChartDoc

        tpl = str(params.get("template", "title_bullets"))
        if tpl not in WORDCHART_TEMPLATES:
            tpl = "title_bullets"
        title = str(params.get("title", "Zoe's Creative Intelligence Frontier"))[:120]
        subtitle = str(params.get("subtitle", "Digital Research Presentation Team · Built From Scratch"))[:120]
        raw_bullets = str(
            params.get(
                "bullets",
                "Zero Markdown Files - Native Presentation Team Docs\n"
                "9-Sister Hexagonal Mesh + /teamwork/teamwork\n"
                "ZoeMono Custom Typeface & Interactive Font Maker\n"
                "MOS 6581 SID Synth · C64 Artline · 6-DOF Flight Sim\n"
                "PETSc Solvers + Forgotten PC-Era Revivals",
            )
        )
        bullets = [ln.strip() for ln in raw_bullets.splitlines() if ln.strip()][:12]
        footer = str(params.get("footer", "Creative Intelligence Frontier OS · 0 Cloud Tokens"))[:120]

        doc = WordChartDoc()
        doc.create_from_template(
            tpl,
            zones={
                "title": [title],
                "column_head": [subtitle],
                "body": bullets or ["Create something magical!"],
                "footer": [footer],
            },
        )
        ws = VDIWorkstation(640, 380, font_manager=self.font_manager)
        doc.render_to_vdi(ws)
        gem_bytes = doc.export_gem()
        return {
            "ok": True,
            "template": tpl,
            "gem_bytes": len(gem_bytes),
            "png_data_uri": _b64_png(ws),
            **EPISTEMIC_INVARIANTS,
        }

    def _graph_render(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.presentation.graph import CHART_TYPES, GraphDocument

        kind = str(params.get("chart_type", "bar_3d"))
        if kind not in CHART_TYPES:
            kind = "bar_3d"
        title = str(params.get("title", "Creative Frontier Telemetry"))[:100]
        subtitle = str(params.get("subtitle", "GEM Graph · 8 Native Chart Types"))[:100]
        csv_text = str(
            params.get(
                "csv",
                "Era,Ideas,Revived\n1974 CPM,12,10\n1983 Lisa,18,16\n1985 GEM,24,24\n1995 BeOS,16,14\n2026 Zoe,30,30",
            )
        )
        lines = [ln.strip() for ln in csv_text.splitlines() if ln.strip()]
        headers = [h.strip() for h in lines[0].split(",")] if lines else ["Label", "Value"]
        rows: list[list[Any]] = []
        for ln in lines[1:16]:
            parts = [c.strip() for c in ln.split(",")]
            if not parts:
                continue
            row: list[Any] = [parts[0]]
            for cell in parts[1:]:
                try:
                    row.append(float(cell))
                except ValueError:
                    row.append(0.0)
            while len(row) < len(headers):
                row.append(0.0)
            rows.append(row[: len(headers)])
        if not rows:
            rows = [["Zoe", 10.0], ["Gemma", 12.0]]

        g = GraphDocument()
        g.set_title(title, subtitle)
        g.set_chart_type(kind)
        g.set_data(headers, rows)
        ws = VDIWorkstation(640, 380, font_manager=self.font_manager)
        g.render_to_vdi(ws)
        return {
            "ok": True,
            "chart_type": kind,
            "gem_bytes": len(g.export_gem()),
            "png_data_uri": _b64_png(ws),
            **EPISTEMIC_INVARIANTS,
        }

    def _publisher_render(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.presentation.publisher import PublisherDocument

        headline = str(params.get("headline", "THE CREATIVE INTELLIGENCE FRONTIER"))[:100]
        body = str(
            params.get(
                "body",
                "Digital Research GEM Desktop Publisher Release 2 brought frame-linked typography, "
                "style sheets, and WYSIWYG layout to personal computers. Inside Zoe Frontier OS, "
                "every document flows across linked columns with zero markdown files and exports "
                "crisp vector SVG and native .GEM metafiles offline.",
            )
        )[:1200]
        columns = max(1, min(3, int(params.get("columns", 2))))
        pub = PublisherDocument()
        pub.set_header(headline)
        pub.set_footer("Zoe Creative Intelligence Frontier OS · Desktop Publisher Rel. 2")
        pub.add_frame(1, (36, 48, 568, 54), "text", headline, style="Heading 1")
        f_body = pub.add_frame(1, (36, 114, 568, 280), "text", "", columns=columns, gutter=14)
        pub.pour_text([f_body], body)
        svg = pub.export_svg(1)
        return {
            "ok": True,
            "columns": columns,
            "svg": svg,
            "gem_bytes": len(pub.export_gem(1)),
            **EPISTEMIC_INVARIANTS,
        }

    def _font_preview(self, params: dict[str, Any]) -> dict[str, Any]:
        requested_font = params.get("font_name")
        if requested_font and requested_font in self.font_manager.list_fonts():
            self.font_manager.switch_font(str(requested_font))
            self.shell.active_font = str(requested_font)
        face = self.font_manager.get_active_font()
        sample = str(params.get("sample", "Zoe => Frontier != Boring -> 1986 <= 2026"))[:80]
        ligatures = bool(params.get("ligatures", True))
        shaped = self.font_manager.shape_text(sample, face.name, ligatures=ligatures)
        glyph_char = str(params.get("glyph_char", "Z"))[:1] or "Z"
        glyph_rows = list(face.get_glyph(glyph_char))

        # Render shaped text cleanly onto a crisp VDI preview bitmap
        ws = VDIWorkstation(640, 150, font_manager=self.font_manager)
        ws.v_clrwk()
        ws.vsf_color(0)
        ws.vr_recfl(0, 0, 639, 149)
        x_cursor = 18
        y_top = 34
        scale = 3
        for _tok, rows, adv in shaped:
            for ry, row_str in enumerate(rows):
                for rx, ch in enumerate(row_str):
                    if ch == "#":
                        ws.vsf_color(1)
                        px = x_cursor + rx * scale
                        py = y_top + ry * scale
                        if px + scale < 632 and py + scale < 142:
                            ws.vr_recfl(px, py, px + scale - 1, py + scale - 1)
            x_cursor += adv * scale
            if x_cursor > 610:
                break

        return {
            "ok": True,
            "active_font": face.name,
            "fonts": self.font_manager.list_fonts(),
            "cell_w": face.metrics.cell_w,
            "cell_h": face.metrics.cell_h,
            "glyph_char": glyph_char,
            "glyph_rows": glyph_rows,
            "tokens_shaped": [tok for tok, _r, _a in shaped],
            "png_data_uri": _b64_png(ws),
            **EPISTEMIC_INVARIANTS,
        }

    def _font_forge(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.core.fontware import FontwareError

        font_name = str(params.get("font_name", "FrontierCustom")).strip()[:32] or "FrontierCustom"
        glyph_char = str(params.get("glyph_char", "Z"))[:1] or "Z"
        rows = params.get("glyph_rows")
        if not isinstance(rows, list) or not rows:
            raise ValueError("glyph_rows must be a non-empty list of bitmap strings")
        if not all(isinstance(r, str) for r in rows):
            raise ValueError("glyph_rows entries must be strings")
        clean_rows = list(rows)
        cell_h = len(clean_rows)
        cell_w = max(len(r) for r in clean_rows)
        if cell_w <= 0 or cell_h <= 0:
            raise ValueError("glyph_rows must produce non-empty rows (cell_w > 0)")
        clean_rows = [r.ljust(cell_w, ".")[:cell_w] for r in clean_rows]

        try:
            if font_name not in self.font_manager.list_fonts():
                base = self.font_manager.get_font("ZoeMono")
                glyphs = {k: list(v) for k, v in base.glyphs.items()}
                glyphs[glyph_char] = clean_rows
                self.font_manager.create_custom_font(font_name, cell_w, cell_h, glyphs)
            else:
                self.font_manager.edit_glyph(font_name, glyph_char, clean_rows)
            self.font_manager.switch_font(font_name)
            self.shell.active_font = font_name
            fnt_bytes = self.fontware.encode_fnt(self.font_manager.get_font(font_name))
        except FontwareError as exc:
            raise ValueError(str(exc)) from exc
        out = self._font_preview(
            {
                "font_name": font_name,
                "glyph_char": glyph_char,
                "sample": str(params.get("sample", f"{glyph_char}oe => {font_name} != ordinary")),
            }
        )
        out["fnt_bytes"] = len(fnt_bytes)
        out["message"] = f"Forged glyph '{glyph_char}' in '{font_name}' ({len(fnt_bytes)} B Fontware .FNT)"
        return out

    def _sid_synth(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.studio.music_maker import SIDEngine

        preset_id = str(params.get("preset", "frontier_arpeggio"))
        preset = SID_PRESETS.get(preset_id, SID_PRESETS["frontier_arpeggio"])
        bpm = max(60.0, min(200.0, _req_finite_float_param(params.get("bpm", preset["bpm"]), "bpm")))
        filter_mode = str(params.get("filter_mode", preset["filter_mode"])).upper()
        if filter_mode not in ("LP", "BP", "HP"):
            filter_mode = "LP"
        cutoff = max(120.0, min(6000.0, _req_finite_float_param(params.get("cutoff", preset["cutoff"]), "cutoff")))
        resonance = max(0.0, min(0.95, _req_finite_float_param(params.get("resonance", preset["resonance"]), "resonance")))
        duration = max(0.8, min(4.0, _req_finite_float_param(params.get("duration", preset["duration"]), "duration")))
        custom_notes_raw = params.get("custom_notes")

        sid = SIDEngine(sample_rate=22050, bpm=bpm)
        voices_cfg = preset["voices"]
        seats = [v["seat"] for v in voices_cfg]
        assigned = sid.assign_sister_voices(seats, registry=self.registry)
        sid.set_filter(mode=filter_mode, cutoff=cutoff, resonance=resonance)

        steps: list[dict[str, Any]] = []
        for v_idx, vcfg in enumerate(voices_cfg):
            notes = list(vcfg["notes"])
            if v_idx == 0 and isinstance(custom_notes_raw, str) and custom_notes_raw.strip():
                parsed = [tok.strip().upper() for tok in custom_notes_raw.replace(",", " ").split() if tok.strip()]
                if parsed:
                    notes = parsed[:16]
            sid.set_voice(
                v_idx,
                waveform=vcfg["waveform"],
                freq=notes[0],
                pw=vcfg["pw"],
                adsr=(0.01, 0.08, 0.65, 0.12),
                seat=vcfg["seat"],
                volume=0.85 if v_idx == 0 else 0.65,
            )
            for s_idx, note in enumerate(notes):
                steps.append(
                    {
                        "step": s_idx,
                        "note": note,
                        "waveform": vcfg["waveform"],
                        "pw": vcfg["pw"],
                        "voice": v_idx,
                        "seat": vcfg["seat"],
                    }
                )
        sid.add_pattern(preset_id, steps, bpm=bpm, step_ticks=4, loop=True)
        wav = sid.render_wav_bytes(duration_sec=duration)

        ws_wave = VDIWorkstation(560, 170, font_manager=self.font_manager)
        sid.render_waveform_to_vdi(ws_wave, duration_sec=0.12)
        ws_spec = VDIWorkstation(560, 170, font_manager=self.font_manager)
        sid.render_spectrum_to_vdi(ws_spec, bins=24, duration_sec=0.18)

        return {
            "ok": True,
            "preset": preset_id,
            "bpm": bpm,
            "filter": {"mode": filter_mode, "cutoff": cutoff, "resonance": resonance},
            "sister_voices": {str(k): v for k, v in assigned.items()},
            "wav_bytes": len(wav),
            "wav_data_uri": _b64_wav(wav),
            "waveform_png": _b64_png(ws_wave),
            "spectrum_png": _b64_png(ws_spec),
            **EPISTEMIC_INVARIANTS,
        }

    def _sprite_action(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "state"))
        if action == "preset":
            self._seed_default_sprite(str(params.get("shape", "hexagon")))
        elif action == "clear":
            self.drawing.new_sprite(24, 21, mode="multicolor")
        elif action == "pixel":
            x = int(params.get("x", 0))
            y = int(params.get("y", 0))
            c = int(params.get("color", 2)) % 4
            if 0 <= x < 24 and 0 <= y < 21:
                self.drawing.set_pixel(x, y, c)
        elif action == "flood":
            x = int(params.get("x", 12))
            y = int(params.get("y", 10))
            c = int(params.get("color", 1)) % 4
            if 0 <= x < 24 and 0 <= y < 21:
                self.drawing.flood_fill(x, y, c)
        elif action == "shorthand":
            sym = str(params.get("symbol", "hexagon")).strip().lower()
            col = max(1, int(params.get("color", 2)) % 4)
            if sym in ("star",):
                self._seed_default_sprite("star")
            elif sym in ("stamp", "hex", "hexagon"):
                self._seed_default_sprite("hexagon")
            elif sym == "fountain":
                self.drawing.add_gradient(
                    (2, 2, 21, 18),
                    [(0.0, 1), (0.5, 2), (1.0, 3)],
                    kind="linear",
                    angle_deg=35.0,
                )
            elif sym == "mirror":
                grid_cur = self.drawing.composite_pixels()
                for y in range(21):
                    for x in range(12):
                        self.drawing.set_pixel(23 - x, y, grid_cur[y][x])
            elif sym == "trace":
                pass
            else:
                self.drawing.new_sprite(24, 21, mode="multicolor")
                if sym == "bezier":
                    for t in range(24):
                        y = int(round(10 + 7.0 * math.sin((t / 23.0) * 2.0 * math.pi)))
                        self.drawing.set_pixel(t, max(0, min(20, y)), col)
                elif sym == "polyline":
                    pts = ((1, 16), (8, 4), (15, 16), (22, 4))
                    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                        for k in range(13):
                            px = int(round(x0 + (x1 - x0) * k / 12.0))
                            py = int(round(y0 + (y1 - y0) * k / 12.0))
                            self.drawing.set_pixel(px, py, col)
                elif sym == "ellipse":
                    for a in range(36):
                        rad = (a / 36.0) * 2.0 * math.pi
                        px = int(round(12 + 9.0 * math.cos(rad)))
                        py = int(round(10 + 6.0 * math.sin(rad)))
                        self.drawing.set_pixel(max(0, min(23, px)), max(0, min(20, py)), col)
                elif sym == "arc":
                    for a in range(19):
                        rad = (a / 18.0) * (math.pi * 0.75)
                        px = int(round(12 + 8.0 * math.cos(rad)))
                        py = int(round(14 - 8.0 * math.sin(rad)))
                        self.drawing.set_pixel(max(0, min(23, px)), max(0, min(20, py)), col)
                elif sym == "rbox":
                    for x in range(3, 21):
                        self.drawing.set_pixel(x, 3, col)
                        self.drawing.set_pixel(x, 17, col)
                    for y in range(4, 17):
                        self.drawing.set_pixel(2, y, col)
                        self.drawing.set_pixel(21, y, col)
                elif sym == "diamond":
                    for y in range(2, 19):
                        span = 8 - abs(y - 10)
                        self.drawing.set_pixel(12 - span, y, col)
                        self.drawing.set_pixel(12 + span, y, col)
                elif sym == "arrow":
                    for x in range(3, 21):
                        self.drawing.set_pixel(x, 10, col)
                    for d in range(1, 4):
                        self.drawing.set_pixel(20 - d, 10 - d, col)
                        self.drawing.set_pixel(20 - d, 10 + d, col)
                else:
                    self._seed_default_sprite("hexagon")
        else:
            sym = None

        shorthand_sym = str(params.get("symbol", "")).strip().lower() if action == "shorthand" else None
        contours = self.drawing.trace_to_vector(fit_bezier=(action == "shorthand" and shorthand_sym == "trace"))
        grid = self.drawing.composite_pixels()
        raw_c64 = self.drawing.export_c64_bytes(pad_64=False)
        ws = VDIWorkstation(384, 336, font_manager=self.font_manager)
        self.drawing.render_fat_bits(ws, zoom=14, show_grid=True)
        hex_rows = [
            "DATA " + ",".join(f"${b:02X}" for b in raw_c64[i : i + 9])
            for i in range(0, len(raw_c64), 9)
        ]
        res: dict[str, Any] = {
            "ok": True,
            "width": 24,
            "height": 21,
            "grid": grid,
            "c64_bytes_len": len(raw_c64),
            "c64_basic_data": "\n".join(hex_rows),
            "fat_bits_png": _b64_png(ws),
            "trace_contours": len(contours),
            **EPISTEMIC_INVARIANTS,
        }
        if shorthand_sym is not None:
            res["shorthand_symbol"] = shorthand_sym
        return res

    def _flight_step(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.studio.flight_sim import FlightSim

        if params.get("reset"):
            airborne = bool(params.get("airborne", True))
            self.flight_sim = FlightSim(airborne=airborne)
        throttle = max(0.0, min(1.0, _req_finite_float_param(params.get("throttle", 0.72), "throttle")))
        elevator = max(-1.0, min(1.0, _req_finite_float_param(params.get("elevator", 0.0), "elevator")))
        aileron = max(-1.0, min(1.0, _req_finite_float_param(params.get("aileron", 0.0), "aileron")))
        rudder = max(-1.0, min(1.0, _req_finite_float_param(params.get("rudder", 0.0), "rudder")))
        flaps = max(0.0, min(1.0, _req_finite_float_param(params.get("flaps", 0.0), "flaps")))
        gear = bool(params.get("gear", False))
        steps = max(1, min(50, int(params.get("steps", 8))))

        self.flight_sim.set_controls(
            throttle=throttle,
            elevator=elevator,
            aileron=aileron,
            rudder=rudder,
            flaps=flaps,
            gear=gear,
        )
        st = self.flight_sim.step(steps)
        ws = VDIWorkstation(640, 380, font_manager=self.font_manager)
        self.flight_sim.render_cockpit_and_3d(ws)
        return {
            "ok": True,
            "state": st.to_dict(),
            "cockpit_png": _b64_png(ws),
            **EPISTEMIC_INVARIANTS,
        }

    def _petsc_run(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.science.petsc_core import PETScSuite

        bench = str(params.get("benchmark", "poisson"))
        if bench == "poisson":
            n = max(4, min(12, int(params.get("n", 7))))
            res = PETScSuite.run_poisson_benchmark(nx=n, ny=n)
            title = f"PETSc KSP/PC 2D Poisson ({n}x{n})"
        elif bench == "bratu":
            n = max(5, min(18, int(params.get("n", 10))))
            lam = max(0.1, min(3.2, float(params.get("lam", 1.2))))
            res = PETScSuite.run_bratu_benchmark(n=n, lam=lam)
            title = f"PETSc SNES Bratu Nonlinear (n={n}, lam={lam:.2f})"
        elif bench == "heat":
            n = max(5, min(16, int(params.get("n", 10))))
            alpha = max(0.01, min(0.5, float(params.get("alpha", 0.12))))
            res = PETScSuite.run_heat_benchmark(n=n, alpha=alpha)
            title = f"PETSc TS 1D Heat Diffusion (n={n}, alpha={alpha:.2f})"
        elif bench == "rosenbrock":
            res = PETScSuite.run_rosenbrock_benchmark()
            title = "PETSc Tao Rosenbrock Optimization"
        else:
            raise ValueError(f"Unknown PETSc benchmark: {bench!r}")

        graph_doc = PETScSuite.plot_convergence(res, title=title)
        ws = VDIWorkstation(640, 340, font_manager=self.font_manager)
        graph_doc.render_to_vdi(ws)
        rd = res.to_dict()
        return {
            "ok": True,
            "benchmark": bench,
            "title": title,
            "converged": rd.get("converged"),
            "iterations": rd.get("iterations"),
            "final_residual": rd.get("final_residual"),
            "reason": rd.get("reason"),
            "history_len": len(rd.get("residual_history", [])),
            "convergence_png": _b64_png(ws),
            **EPISTEMIC_INVARIANTS,
        }

    def _revival_run(self, params: dict[str, Any]) -> dict[str, Any]:
        rid = str(params.get("revival_id", "lisa_stationery"))
        info = self.revivals.inspect_revival(rid)
        demo = self.revivals.run_revival_demo(rid)
        return {
            "ok": True,
            "info": info,
            "demo": demo,
            **EPISTEMIC_INVARIANTS,
        }

    def _archive_browse(self, params: dict[str, Any]) -> dict[str, Any]:
        path = str(params.get("path", "/pub/"))
        entries = self.archive.browse(path)
        meta = self.archive.catalog_metadata()
        return {
            "ok": True,
            "path": path,
            "metadata": meta,
            "entries": [
                {"name": e.name, "kind": e.kind, "path": e.path, "size": e.size}
                for e in entries[:40]
            ],
            **EPISTEMIC_INVARIANTS,
        }

    def _archive_lineage(self, params: dict[str, Any]) -> dict[str, Any]:
        node_id = str(params.get("node_id", "zoe_frontier_os"))
        return {
            "ok": True,
            "lineage": self.archive.query_lineage(node_id),
            **EPISTEMIC_INVARIANTS,
        }

    def _docs_open(self, params: dict[str, Any]) -> dict[str, Any]:
        entry_id = str(params.get("entry_id", "gem_vdi_gdos"))
        entry = self.docs.get_entry(entry_id)
        wc = self.docs.open_as_wordchart(entry_id)
        ws = VDIWorkstation(640, 360, font_manager=self.font_manager)
        wc.render_to_vdi(ws)
        return {
            "ok": True,
            "entry": entry.to_dict(),
            "wordchart_png": _b64_png(ws),
            **EPISTEMIC_INVARIANTS,
        }

    def _docs_tutorial(self, params: dict[str, Any]) -> dict[str, Any]:
        entry_id = str(params.get("entry_id", "gem_vdi_gdos"))
        raw_step = params.get("step_idx", 0)
        if isinstance(raw_step, bool):
            raise ValueError("step_idx must be an integer")
        step_idx = int(raw_step)
        res = self.docs.run_tutorial_step(entry_id, step_idx)
        return {"ok": True, "tutorial": res, **EPISTEMIC_INVARIANTS}

    def _docs_teach_sister(self, params: dict[str, Any]) -> dict[str, Any]:
        seat_name = str(params.get("seat_name", "zoe"))
        entry_id = str(params.get("entry_id", "gem_vdi_gdos"))
        res = self.docs.teach_sister(seat_name, entry_id, registry=self.registry)
        return {"ok": True, "lesson": res, **EPISTEMIC_INVARIANTS}

    @staticmethod
    def _validate_kaleidoscope_palette(palette: Any) -> None:
        from zoe_frontier_os.studio.kaleidoscope import KALEIDOSCOPE_PALETTES

        if isinstance(palette, str):
            key = palette.strip().lower()
            if key not in KALEIDOSCOPE_PALETTES:
                raise ValueError(
                    f"Unknown palette {palette!r}; expected one of {tuple(KALEIDOSCOPE_PALETTES)}"
                )
            return
        if isinstance(palette, (bytes, bytearray)) or not hasattr(palette, "__len__"):
            raise ValueError("palette must be a 16-entry RGB sequence or palette name")
        if len(palette) != 16:
            raise ValueError(f"palette must have exactly 16 RGB entries, got {len(palette)}")
        for idx, rgb in enumerate(palette):
            if isinstance(rgb, (str, bytes)) or not hasattr(rgb, "__len__") or len(rgb) != 3:
                raise ValueError(f"palette[{idx}] must be a 3-element (R, G, B) tuple")
            for comp_i, comp in enumerate(rgb):
                c = _req_int_param(comp, f"palette[{idx}][{comp_i}]")
                if not (0 <= c <= 255):
                    raise ValueError(f"palette[{idx}] RGB components must be in 0..255")

    def _kaleidoscope_action(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.studio.kaleidoscope import KaleidoscopeEngine

        action_raw = params.get("action", "state")
        if not isinstance(action_raw, str):
            raise ValueError("action must be a string")
        action = action_raw.strip().lower()
        alias_map = {
            "symmetry": "set_symmetry",
            "brush": "set_brush",
            "palette": "set_palette",
            "cycle": "cycle_palette",
        }
        action = alias_map.get(action, action)

        show_guides = _req_bool_param(params.get("show_guides", False), "show_guides")
        include_exports = _req_bool_param(params.get("include_exports", False), "include_exports")
        extra: dict[str, Any] = {}

        if action == "state":
            pass
        elif action == "stroke":
            has_sym = "sectors" in params or "mirror" in params
            sectors = self.kaleidoscope.sectors
            mirror = self.kaleidoscope.mirror
            if has_sym:
                if "sectors" in params:
                    sectors = _req_int_param(params["sectors"], "sectors")
                    if not (2 <= sectors <= 16):
                        raise ValueError(f"sectors must be between 2 and 16, got {sectors}")
                if "mirror" in params:
                    mirror = _req_bool_param(params["mirror"], "mirror")
            has_pal = "palette" in params and params["palette"] is not None
            if has_pal:
                self._validate_kaleidoscope_palette(params["palette"])

            color = params.get("color", params.get("color_index"))
            radius = params.get("radius", params.get("brush_radius"))
            if color is not None:
                c_val = _req_int_param(color, "color_index")
                if not (0 <= c_val < len(self.kaleidoscope.palette)):
                    raise ValueError(
                        f"color_index must be in 0..{len(self.kaleidoscope.palette) - 1}, got {c_val}"
                    )
            if radius is not None:
                r_val = _req_int_param(radius, "brush_radius")
                if not (1 <= r_val <= 16):
                    raise ValueError(f"brush_radius must be between 1 and 16, got {r_val}")

            coords_keys = ("x0", "y0", "x1", "y1")
            if any(k in params for k in coords_keys):
                x0 = _req_finite_float_param(params.get("x0"), "x0")
                y0 = _req_finite_float_param(params.get("y0"), "y0")
                x1 = _req_finite_float_param(params.get("x1"), "x1")
                y1 = _req_finite_float_param(params.get("y1"), "y1")
            else:
                x0, y0, x1, y1 = 128.0, 128.0, 160.0, 140.0

            if has_sym:
                self.kaleidoscope.set_symmetry(sectors, mirror=mirror)
            if has_pal:
                self.kaleidoscope.set_palette(params["palette"])
            if color is not None or radius is not None:
                self.kaleidoscope.set_brush(radius=radius, color=color)
            self.kaleidoscope.stroke(x0, y0, x1, y1, color=color, radius=radius)
        elif action == "dot":
            x = _req_finite_float_param(params.get("x", 128.0), "x")
            y = _req_finite_float_param(params.get("y", 128.0), "y")
            color = params.get("color", params.get("color_index"))
            radius = params.get("radius", params.get("brush_radius"))
            if color is not None:
                c_val = _req_int_param(color, "color_index")
                if not (0 <= c_val < len(self.kaleidoscope.palette)):
                    raise ValueError(
                        f"color_index must be in 0..{len(self.kaleidoscope.palette) - 1}, got {c_val}"
                    )
            if radius is not None:
                r_val = _req_int_param(radius, "brush_radius")
                if not (1 <= r_val <= 16):
                    raise ValueError(f"brush_radius must be between 1 and 16, got {r_val}")
            if color is not None or radius is not None:
                self.kaleidoscope.set_brush(radius=radius, color=color)
            self.kaleidoscope.dot(x, y, color=color, radius=radius)
        elif action == "preset":
            preset_id = params.get("preset_id", params.get("preset", "mandala_8"))
            clear_before = _req_bool_param(params.get("clear_before", True), "clear_before")
            st = self.kaleidoscope.apply_preset(preset_id, clear_before=clear_before)
            extra["preset_id"] = st["preset_id"]
        elif action == "set_symmetry":
            sectors = _req_int_param(
                params.get("sectors", self.kaleidoscope.sectors),
                "sectors",
            )
            mirror = _req_bool_param(
                params.get("mirror", self.kaleidoscope.mirror),
                "mirror",
            )
            self.kaleidoscope.set_symmetry(sectors, mirror=mirror)
        elif action == "set_brush":
            radius = params.get("radius", params.get("brush_radius"))
            color = params.get("color", params.get("color_index"))
            if radius is not None:
                r_val = _req_int_param(radius, "brush_radius")
                if not (1 <= r_val <= 16):
                    raise ValueError(f"brush_radius must be between 1 and 16, got {r_val}")
            if color is not None:
                c_val = _req_int_param(color, "color_index")
                if not (0 <= c_val < len(self.kaleidoscope.palette)):
                    raise ValueError(
                        f"color_index must be in 0..{len(self.kaleidoscope.palette) - 1}, got {c_val}"
                    )
            self.kaleidoscope.set_brush(radius=radius, color=color)
        elif action == "set_palette":
            if "palette" not in params:
                raise ValueError("palette is required")
            self.kaleidoscope.set_palette(params["palette"])
        elif action == "cycle_palette":
            shift = _req_int_param(params.get("shift", 1), "shift")
            start_idx = _req_int_param(params.get("start_idx", 1), "start_idx")
            end_idx = _req_int_param(params.get("end_idx", 15), "end_idx")
            self.kaleidoscope.cycle_palette(shift=shift, start_idx=start_idx, end_idx=end_idx)
        elif action == "cycle_frames":
            count = _req_int_param(params.get("count", 8), "count")
            if not (1 <= count <= 32):
                raise ValueError(f"count must be in 1..32, got {count}")
            shift = _req_int_param(params.get("shift", 1), "shift")
            frames = self.kaleidoscope.render_cycle_frames(
                count=count,
                shift=shift,
                show_guides=show_guides,
            )
            extra["frames_png_data_uris"] = [_b64_png_bytes(f) for f in frames]
        elif action == "undo":
            extra["applied"] = self.kaleidoscope.undo()
        elif action == "redo":
            extra["applied"] = self.kaleidoscope.redo()
        elif action == "clear":
            self.kaleidoscope.clear()
        elif action == "promote":
            layer_name = params.get("layer_name", "kaleidoscope")
            self.kaleidoscope.promote_to_drawing_studio(self.drawing, layer_name=layer_name)
            extra["promoted_layer"] = layer_name.strip()
        elif action == "export":
            include_exports = True
        elif action == "reset":
            w = _req_int_param(params.get("width", 256), "width")
            h = _req_int_param(params.get("height", 256), "height")
            if not (16 <= w <= 512) or not (16 <= h <= 512):
                raise ValueError("width and height must be in 16..512")
            sectors = _req_int_param(params.get("sectors", 8), "sectors")
            mirror = _req_bool_param(params.get("mirror", True), "mirror")
            self.kaleidoscope = KaleidoscopeEngine(
                width=w,
                height=h,
                sectors=sectors,
                mirror=mirror,
            )
        else:
            raise ValueError(f"Unknown kaleidoscope action: {action!r}")

        png_bytes = self.kaleidoscope.to_png_bytes(show_guides=show_guides)
        state = self.kaleidoscope.get_state()
        res: dict[str, Any] = {
            "ok": True,
            "action": action,
            "show_guides": show_guides,
            **state,
            "png_data_uri": _b64_png_bytes(png_bytes),
            **extra,
            **EPISTEMIC_INVARIANTS,
        }
        if action == "export" or include_exports:
            gem_blob = self.kaleidoscope.export_gem()
            img_blob = self.kaleidoscope.export_img()
            res["gem_b64"] = _b64_raw(gem_blob)
            res["gem_bytes"] = len(gem_blob)
            res["img_b64"] = _b64_raw(img_blob)
            res["img_bytes"] = len(img_blob)
        return res

    def _turtle_state_dict(self) -> dict[str, Any]:
        return {
            "ok": True,
            "error": None,
            "procedures": sorted(self.turtle.procedures.keys()),
            "segments": [s.to_dict() for s in self.turtle.segments],
            "arcs": [a.to_dict() for a in self.turtle.arcs],
            "trace": list(self.turtle.trace[-500:]),
            "steps_used": self.turtle._steps_used,
            "output": list(self.turtle.output),
            "turtle": {
                "x": round(self.turtle.x, 4),
                "y": round(self.turtle.y, 4),
                "heading": round(self.turtle.heading, 4),
                "pen_down": self.turtle.pen_down,
                "pen_color": self.turtle.pen_color,
                "pen_width": self.turtle.pen_width,
                "bg_color": self.turtle.bg_color,
                "visible": self.turtle.visible,
            },
        }

    def _turtle_run(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.studio.turtle_graphics import TURTLE_LESSONS

        action_raw = params.get("action")
        if action_raw is None:
            if "lesson_id" in params and "program" not in params:
                action = "lesson"
            else:
                action = "run"
        else:
            if not isinstance(action_raw, str):
                raise ValueError("action must be a string")
            action = action_raw.strip().lower()

        if action not in ("run", "lesson", "reset", "state", "export"):
            raise ValueError(f"Unknown turtle_run action: {action!r}")

        draw_turtle = _req_bool_param(params.get("draw_turtle", True), "draw_turtle")
        include_gem = _req_bool_param(params.get("include_gem", False), "include_gem")

        new_max_steps: int | None = None
        if "max_steps" in params and params["max_steps"] is not None:
            ms = _req_int_param(params["max_steps"], "max_steps")
            if not (1 <= ms <= MAX_INTERPRETER_STEPS):
                raise ValueError(f"max_steps must be in 1..{MAX_INTERPRETER_STEPS}")
            new_max_steps = ms
        new_max_depth: int | None = None
        if "max_depth" in params and params["max_depth"] is not None:
            md = _req_int_param(params["max_depth"], "max_depth")
            if not (1 <= md <= MAX_TURTLE_DEPTH):
                raise ValueError(f"max_depth must be in 1..{MAX_TURTLE_DEPTH}")
            new_max_depth = md

        # Validate all action parameters before mutating self.turtle
        use_lesson = False
        lesson_id: Any = None
        program: Any = None
        clear_before = False
        clear_procs = False
        if action == "run":
            if "program" not in params and "lesson_id" in params:
                use_lesson = True
                lesson_id = params["lesson_id"]
                if not isinstance(lesson_id, str) or lesson_id.strip() not in TURTLE_LESSONS:
                    raise ValueError(
                        f"Unknown Logo lesson {lesson_id!r}; expected one of {tuple(TURTLE_LESSONS)}"
                    )
            else:
                program = params.get("program")
                if not isinstance(program, str):
                    raise ValueError("program must be a string")
                clear_before = _req_bool_param(params.get("clear_before", False), "clear_before")
        elif action == "lesson":
            lesson_id = params.get("lesson_id", "koch_snowflake")
            if not isinstance(lesson_id, str) or lesson_id.strip() not in TURTLE_LESSONS:
                raise ValueError(
                    f"Unknown Logo lesson {lesson_id!r}; expected one of {tuple(TURTLE_LESSONS)}"
                )
        elif action == "reset":
            clear_procs = _req_bool_param(params.get("clear_procedures", False), "clear_procedures")

        if new_max_steps is not None:
            self.turtle.max_steps = new_max_steps
        if new_max_depth is not None:
            self.turtle.max_depth = new_max_depth

        if action == "run":
            if use_lesson:
                res = self.turtle.run_lesson(lesson_id)
            else:
                res = self.turtle.run(program, clear_before=clear_before)
        elif action == "lesson":
            res = self.turtle.run_lesson(lesson_id)
        elif action == "reset":
            self.turtle.reset(clear_procedures=clear_procs)
            res = self._turtle_state_dict()
        elif action in ("state", "export"):
            res = self._turtle_state_dict()
        else:
            raise ValueError(f"Unknown turtle_run action: {action!r}")

        ws = self.turtle.render_vdi(draw_turtle=draw_turtle)
        out: dict[str, Any] = {
            "action": action,
            **res,
            "png_data_uri": _b64_png(ws),
            **EPISTEMIC_INVARIANTS,
        }
        if action == "export" or include_gem:
            gem_blob = ws.to_gem_bytes()
            out["gem_b64"] = _b64_raw(gem_blob)
            out["gem_bytes"] = len(gem_blob)
        return out

    def _basic_run(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.studio.retro_langs import BASIC_SAMPLES

        action_raw = params.get("action")
        if action_raw is None:
            if "command" in params or "cmd" in params:
                action = "command"
            elif "sample_id" in params and "program" not in params:
                action = "sample"
            elif "program" in params:
                action = "run"
            else:
                action = "state"
        else:
            if not isinstance(action_raw, str):
                raise ValueError("action must be a string")
            action = action_raw.strip().lower()

        raw_inputs = params.get("inputs")
        if raw_inputs is not None:
            if isinstance(raw_inputs, (str, bytes)) or not isinstance(raw_inputs, (list, tuple)):
                raise ValueError("inputs must be a list of values")
            inputs: list[str] | None = [str(x) for x in raw_inputs]
        else:
            inputs = None

        raw_ms = params.get("max_steps")
        if raw_ms is not None:
            max_steps: int | None = _req_int_param(raw_ms, "max_steps")
            if not (1 <= max_steps <= MAX_INTERPRETER_STEPS):
                raise ValueError(f"max_steps must be in 1..{MAX_INTERPRETER_STEPS}")
        else:
            max_steps = None

        if action == "run":
            program = params.get("program")
            if program is not None and not isinstance(program, str):
                raise ValueError("program must be a string")
            res = self.basic.run(program=program, inputs=inputs, max_steps=max_steps)
        elif action == "command":
            cmd = params.get("command", params.get("cmd"))
            if not isinstance(cmd, str):
                raise ValueError("command must be a string")
            res = self.basic.execute_command(cmd, inputs=inputs, max_steps=max_steps)
        elif action == "sample":
            sid = params.get("sample_id", "hello_loop")
            if not isinstance(sid, str) or sid.strip() not in BASIC_SAMPLES:
                raise ValueError(f"Unknown BASIC sample: {sid!r}")
            key = sid.strip()
            res = self.basic.run(
                program=BASIC_SAMPLES[key]["code"],
                inputs=inputs,
                max_steps=max_steps,
            )
            res["sample_id"] = key
        elif action == "state":
            res = self.basic._build_result(ok=True, error=None, error_line=None)
        else:
            raise ValueError(f"Unknown basic_run action: {action!r}")

        ws = self.basic.render_vdi()
        return {
            "action": action,
            **res,
            "png_data_uri": _b64_png(ws),
            **EPISTEMIC_INVARIANTS,
        }

    def _forth_run(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.studio.retro_langs import FORTH_SAMPLES

        action_raw = params.get("action")
        if action_raw is None:
            if "sample_id" in params and "program" not in params and "source" not in params:
                action = "sample"
            else:
                action = "eval"
        else:
            if not isinstance(action_raw, str):
                raise ValueError("action must be a string")
            action = action_raw.strip().lower()

        reset_before = _req_bool_param(
            params.get("reset", params.get("clear_before", False)),
            "reset",
        )
        raw_ms = params.get("max_steps")
        if raw_ms is not None:
            max_steps: int | None = _req_int_param(raw_ms, "max_steps")
            if not (1 <= max_steps <= MAX_INTERPRETER_STEPS):
                raise ValueError(f"max_steps must be in 1..{MAX_INTERPRETER_STEPS}")
        else:
            max_steps = None

        if action == "eval":
            src = params.get("program", params.get("source"))
            if not isinstance(src, str):
                raise ValueError("program/source must be a string")
            if reset_before:
                self.forth.reset()
            res = self.forth.eval(src, max_steps=max_steps)
        elif action == "sample":
            sid = params.get("sample_id", "factorial")
            if not isinstance(sid, str) or sid.strip() not in FORTH_SAMPLES:
                raise ValueError(f"Unknown Forth sample: {sid!r}")
            key = sid.strip()
            self.forth.reset()
            res = self.forth.eval(FORTH_SAMPLES[key]["code"], max_steps=max_steps)
            res["sample_id"] = key
        elif action == "reset":
            self.forth.reset()
            res = {
                "ok": True,
                "output": "",
                "stack": [],
                "dictionary": self.forth.list_dictionary(),
                "error": None,
                "steps_used": 0,
            }
        elif action == "state":
            res = {
                "ok": True,
                "output": "",
                "stack": list(self.forth.data_stack),
                "dictionary": self.forth.list_dictionary(),
                "error": None,
                "steps_used": self.forth._steps_used,
            }
        else:
            raise ValueError(f"Unknown forth_run action: {action!r}")

        return {
            "action": action,
            **res,
            **EPISTEMIC_INVARIANTS,
        }

    def _cb80_run(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.studio.cb80_bcd import CB80Error
        from zoe_frontier_os.studio.cb80_compiler import CB80_SAMPLES, run_cb80_source

        sample_id = str(params.get("sample_id") or "").strip()
        mode = str(params.get("mode") or "cb80").strip().lower()
        if mode not in ("cb80", "cb86"):
            raise ValueError(f"Unsupported CB-80 mode: {mode!r}")
        if sample_id and "program" not in params and "source" not in params:
            if sample_id not in CB80_SAMPLES:
                raise KeyError(f"Unknown CB-80 sample: {sample_id!r}")
            source = CB80_SAMPLES[sample_id]["code"]
            name = sample_id.upper()
        else:
            source = str(params.get("program", params.get("source", CB80_SAMPLES["bcd_ledger"]["code"])))
            name = str(params.get("name") or "MAIN").upper()
        strict_u = bool(params.get("strict_u", False))
        toggles = ("N", "U") if strict_u else ("N",)
        try:
            res, vm = run_cb80_source(source, name=name, mode=mode, toggles=toggles)
            out: dict[str, Any] = {**res, **EPISTEMIC_INVARIANTS}
            if res["gsx"]["ops_count"] > 0:
                out["png_data_uri"] = _b64_png(vm.gsx.ws)
                gem_blob = vm.gsx.to_gem_bytes()
                out["gem_b64"] = _b64_raw(gem_blob)
                out["gem_bytes"] = len(gem_blob)
            return out
        except CB80Error as exc:
            return {
                "ok": False,
                "error": str(exc),
                "error_code": exc.code,
                "error_line": exc.line_num,
                "output": "",
                **EPISTEMIC_INVARIANTS,
            }

    def _cb80_compile(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.studio.cb80_codegen import (
            emit_cb86_exe,
            emit_cbasic_int,
            emit_dri_rel,
            link_lk80,
        )
        from zoe_frontier_os.studio.cb80_compiler import CB80Compiler, CB80_SAMPLES

        sample_id = str(params.get("sample_id") or "").strip()
        target = str(params.get("target") or "cb80-com").strip().lower()
        gengraf = bool(params.get("gengraf", False))
        if sample_id and "program" not in params and "source" not in params:
            if sample_id not in CB80_SAMPLES:
                raise KeyError(f"Unknown CB-80 sample: {sample_id!r}")
            source = CB80_SAMPLES[sample_id]["code"]
            name = sample_id.upper()
        else:
            source = str(params.get("program", params.get("source", CB80_SAMPLES["kvm_8086_bcd_probe"]["code"])))
            name = str(params.get("name") or "MAIN").upper()
        mod = CB80Compiler().compile(source, name=name)
        if target == "cb80-rel":
            art = emit_dri_rel(mod)
        elif target == "cb80-com":
            art = next(iter(link_lk80(mod, gengraf=gengraf).values()))
        elif target == "cb86-exe":
            art = next(iter(emit_cb86_exe(mod).values()))
        elif target == "cbasic-int":
            art = emit_cbasic_int(mod)
        else:
            raise ValueError(f"Unsupported CB-80 compile target: {target!r}")
        return {
            "ok": True,
            "artifact": art.to_dict(),
            "interlist": art.interlist,
            "binary_b64": _b64_raw(art.data),
            **EPISTEMIC_INVARIANTS,
        }

    def _sid_multitrack(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.studio.music_maker import MultiTrackSIDComposer

        action_raw = params.get("action", "render")
        if not isinstance(action_raw, str):
            raise ValueError("action must be a string")
        action = action_raw.strip().lower()
        if action == "load_preset":
            action = "preset"

        if action == "render":
            do_render = True
        elif action == "preset":
            do_render = _req_bool_param(params.get("render", True), "render")
        else:
            do_render = _req_bool_param(params.get("render", False), "render")
        do_export = (
            action == "export"
            or do_render
            or _req_bool_param(params.get("include_exports", False), "include_exports")
        )
        req_dur: float | None = None
        if "duration_sec" in params and params["duration_sec"] is not None:
            req_dur = _req_finite_float_param(params["duration_sec"], "duration_sec")
            if req_dur <= 0.0:
                raise ValueError("duration_sec must be > 0")

        saved_composer = self.sid_composer
        saved_state = saved_composer.to_dict() if action != "state" else None
        saved_samples = list(saved_composer._last_samples) if action != "state" else None

        try:
            if action == "state":
                pass
            elif action == "preset":
                preset_id = params.get("preset_id", params.get("preset", "honeycomb_overture"))
                self.sid_composer.load_preset(preset_id)
            elif action == "new_project":
                num_tracks = _req_int_param(params.get("num_tracks", 3), "num_tracks")
                bpm = _req_finite_float_param(params.get("bpm", 120.0), "bpm")
                title = params.get("title", "Zoe SID Song")
                self.sid_composer = MultiTrackSIDComposer(
                    num_tracks=num_tracks,
                    bpm=bpm,
                    sample_rate=22050,
                    title=title,
                    registry=self.registry,
                )
            elif action == "set_bpm":
                bpm = _req_finite_float_param(params.get("bpm"), "bpm")
                self.sid_composer.set_bpm(bpm)
            elif action == "set_filter":
                mode = params.get("mode", params.get("filter_mode", self.sid_composer.filter.mode))
                cutoff = _req_finite_float_param(
                    params.get("cutoff", self.sid_composer.filter.cutoff),
                    "cutoff",
                )
                resonance = _req_finite_float_param(
                    params.get("resonance", self.sid_composer.filter.resonance),
                    "resonance",
                )
                self.sid_composer.set_filter(mode=mode, cutoff=cutoff, resonance=resonance)
            elif action == "set_track":
                track_idx = _req_int_param(params.get("track_idx"), "track_idx")
                kwargs: dict[str, Any] = {}
                for key in (
                    "waveform",
                    "pw",
                    "adsr",
                    "sync",
                    "ring_mod",
                    "volume",
                    "mute",
                    "solo",
                    "filter_enabled",
                    "seat",
                    "name",
                ):
                    if key in params and params[key] is not None:
                        kwargs[key] = params[key]
                self.sid_composer.set_track(track_idx, **kwargs)
            elif action == "add_pattern":
                name = params.get("name", params.get("pattern_name"))
                num_steps = _req_int_param(params.get("num_steps", 16), "num_steps")
                step_ticks = _req_int_param(params.get("step_ticks", 4), "step_ticks")
                is_new_pattern = (
                    not isinstance(name, str)
                    or name.strip() not in self.sid_composer.patterns
                )
                if is_new_pattern and len(self.sid_composer.patterns) >= MAX_SID_PATTERNS:
                    raise ValueError(
                        f"Pattern count exceeds MAX_SID_PATTERNS ({MAX_SID_PATTERNS})"
                    )
                self.sid_composer.add_pattern(name, num_steps=num_steps, step_ticks=step_ticks)
            elif action == "set_step":
                pattern_name = params.get("pattern_name")
                if not isinstance(pattern_name, str):
                    raise ValueError("pattern_name must be a string")
                track_idx = _req_int_param(params.get("track_idx"), "track_idx")
                step_idx = _req_int_param(params.get("step_idx"), "step_idx")
                note = params.get("note", "C4")
                gate = _req_bool_param(params.get("gate", True), "gate")
                accent = _req_bool_param(params.get("accent", False), "accent")
                self.sid_composer.set_step(
                    pattern_name,
                    track_idx,
                    step_idx,
                    note=note,
                    gate=gate,
                    accent=accent,
                )
            elif action == "set_track_steps":
                pattern_name = params.get("pattern_name")
                if not isinstance(pattern_name, str):
                    raise ValueError("pattern_name must be a string")
                track_idx = _req_int_param(params.get("track_idx"), "track_idx")
                steps = params.get("steps")
                if not isinstance(steps, list):
                    raise ValueError("steps must be a list")
                self.sid_composer.set_track_steps(pattern_name, track_idx, steps)
            elif action == "set_order":
                order = params.get("order")
                if (
                    not isinstance(order, (str, bytes, dict))
                    and hasattr(order, "__len__")
                    and len(order) > MAX_SID_ORDER_LEN
                ):
                    raise ValueError(
                        f"order length {len(order)} exceeds MAX_SID_ORDER_LEN ({MAX_SID_ORDER_LEN})"
                    )
                self.sid_composer.set_order(order)
            elif action == "assign_sisters":
                seats = params.get("seats")
                if seats is not None and (
                    isinstance(seats, (str, bytes)) or not isinstance(seats, (list, tuple))
                ):
                    raise ValueError("seats must be a list of seat names")
                self.sid_composer.assign_sister_voices(seats=seats, registry=self.registry)
            elif action == "load_dict":
                proj = params.get("project")
                if isinstance(proj, dict):
                    proj_patterns = proj.get("patterns")
                    if isinstance(proj_patterns, dict) and len(proj_patterns) > MAX_SID_PATTERNS:
                        raise ValueError(
                            f"patterns count {len(proj_patterns)} exceeds MAX_SID_PATTERNS ({MAX_SID_PATTERNS})"
                        )
                    proj_order = proj.get("order")
                    if (
                        not isinstance(proj_order, (str, bytes, dict))
                        and hasattr(proj_order, "__len__")
                        and len(proj_order) > MAX_SID_ORDER_LEN
                    ):
                        raise ValueError(
                            f"order length {len(proj_order)} exceeds MAX_SID_ORDER_LEN ({MAX_SID_ORDER_LEN})"
                        )
                self.sid_composer.load_dict(proj)
            elif action in ("render", "export"):
                if "preset_id" in params or "preset" in params:
                    pid = params.get("preset_id", params.get("preset"))
                    if pid is not None:
                        self.sid_composer.load_preset(pid)
                if "bpm" in params and params["bpm"] is not None:
                    self.sid_composer.set_bpm(_req_finite_float_param(params["bpm"], "bpm"))
                if any(k in params for k in ("mode", "filter_mode", "cutoff", "resonance")):
                    m = params.get("mode", params.get("filter_mode", self.sid_composer.filter.mode))
                    c = _req_finite_float_param(
                        params.get("cutoff", self.sid_composer.filter.cutoff),
                        "cutoff",
                    )
                    r = _req_finite_float_param(
                        params.get("resonance", self.sid_composer.filter.resonance),
                        "resonance",
                    )
                    self.sid_composer.set_filter(mode=m, cutoff=c, resonance=r)
                if "order" in params and params["order"] is not None:
                    order = params["order"]
                    if (
                        not isinstance(order, (str, bytes, dict))
                        and hasattr(order, "__len__")
                        and len(order) > MAX_SID_ORDER_LEN
                    ):
                        raise ValueError(
                            f"order length {len(order)} exceeds MAX_SID_ORDER_LEN ({MAX_SID_ORDER_LEN})"
                        )
                    self.sid_composer.set_order(order)
                if len(self.sid_composer.order) > MAX_SID_ORDER_LEN:
                    raise ValueError(
                        f"order length {len(self.sid_composer.order)} exceeds MAX_SID_ORDER_LEN ({MAX_SID_ORDER_LEN})"
                    )
            else:
                raise ValueError(f"Unknown sid_multitrack action: {action!r}")

            raw_total = self.sid_composer.total_duration_sec()
            if not math.isfinite(raw_total):
                raise ValueError(f"total_duration_sec must be finite, got {raw_total!r}")
            if req_dur is not None:
                effective_dur = min(MAX_SID_RENDER_SEC, req_dur)
                duration_capped = req_dur > MAX_SID_RENDER_SEC
            else:
                effective_dur = min(MAX_SID_RENDER_SEC, raw_total)
                duration_capped = raw_total > MAX_SID_RENDER_SEC

            res: dict[str, Any] = {
                "ok": True,
                "action": action,
                "project": self.sid_composer.to_dict(),
                "total_duration_sec": raw_total,
                "max_duration_sec": MAX_SID_RENDER_SEC,
                **EPISTEMIC_INVARIANTS,
            }
            if do_render:
                wav = self.sid_composer.render_wav_bytes(duration_sec=effective_dur)
                ws_wave = self.sid_composer.render_waveform_vdi(
                    width=560,
                    height=170,
                    duration_sec=effective_dur,
                )
                ws_spec = self.sid_composer.render_spectrum_vdi(
                    width=560,
                    height=170,
                    bins=24,
                    duration_sec=effective_dur,
                )
                res["duration_sec"] = effective_dur
                res["duration_capped"] = duration_capped
                res["wav_bytes"] = len(wav)
                res["wav_data_uri"] = _b64_wav(wav)
                res["waveform_png"] = _b64_png(ws_wave)
                res["spectrum_png"] = _b64_png(ws_spec)
            if do_export:
                sidz = self.sid_composer.export_sidz()
                iff = self.sid_composer.export_iff()
                res["sidz_b64"] = _b64_raw(sidz)
                res["sidz_bytes"] = len(sidz)
                res["iff_b64"] = _b64_raw(iff)
                res["iff_bytes"] = len(iff)
            json.dumps(res, allow_nan=False)
            return res
        except (IndexError, KeyError, ValueError, TypeError, OverflowError) as exc:
            if saved_state is not None:
                self.sid_composer = saved_composer
                self.sid_composer.load_dict(saved_state)
                if saved_samples is not None:
                    self.sid_composer._last_samples = saved_samples
            if isinstance(exc, (IndexError, KeyError)):
                raise ValueError(str(exc)) from exc
            raise


def build_workbench_desktop_html(registry: SeatRegistry, shell: DesktopShell) -> str:
    """Render the full interactive pure-stdlib HTML/CSS/SVG Frontier OS Workbench."""
    seats = registry.list_seats(include_petals=True)
    svg_nodes: list[str] = []
    seat_cards: list[str] = []
    cx0, cy0, radius = 210.0, 145.0, 32.0

    for s in seats:
        px = cx0 + radius * 1.55 * s.q
        py = cy0 + radius * math.sqrt(3.0) * (s.r + s.q / 2.0)
        pts = " ".join(
            f"{px + 24 * math.cos(math.radians(60 * k)):.1f},{py + 24 * math.sin(math.radians(60 * k)):.1f}"
            for k in range(6)
        )
        esc_name = html.escape(s.name)
        esc_color = html.escape(s.color)
        esc_role = html.escape(s.role)
        esc_face = html.escape(s.face)
        svg_nodes.append(
            f'<g><polygon points="{pts}" fill="{esc_color}" fill-opacity="0.22" '
            f'stroke="{esc_color}" stroke-width="2"/>'
            f'<text x="{px:.1f}" y="{py - 2:.1f}" text-anchor="middle" '
            f'fill="#f8fafc" font-size="11" font-family="monospace">{esc_name}</text>'
            f'<text x="{px:.1f}" y="{py + 12:.1f}" text-anchor="middle" '
            f'fill="{esc_color}" font-size="9" font-family="monospace">({s.q},{s.r})</text></g>'
        )
        seat_cards.append(
            f'<div class="seat-card" style="border-color:{esc_color}">'
            f'<strong>{esc_name}</strong> <span>{esc_face}</span> '
            f'<code>({s.q},{s.r})</code><div class="role">{esc_role}</div></div>'
        )

    summary = shell.summary()
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<link rel="icon" href="data:,"/>
<title>{html.escape(OS_NAME)} - GEM Desktop</title>
<style>
  :root {{
    --bg:#070709; --chrome:#0E1012; --panel:#141418; --panel2:#1A1A20; --stage:#0E1012;
    --border:rgba(233,227,211,0.10); --border-strong:rgba(135,188,202,0.28);
    --mineral:#2E6E86; --mineral-mid:#4E9CB9; --mineral-light:#87BCCA; --bone:#E9E3D3;
    --caustic-grad:linear-gradient(100deg, #2E6E86 0%, #87BCCA 52%, #E9E3D3 100%);
    --active-bg:rgba(46,110,134,0.20); --active-border:rgba(135,188,202,0.55);
    --pink:#4E9CB9; --violet:#4E9CB9; --cyan:#87BCCA; --gold:#E9E3D3; --mint:#87BCCA;
    --text:#F5F5F7; --text-sec:#C4C4CE; --muted:#A1A6AE;
  }}
  html[data-theme="bone"] {{
    --bg:#E9E3D3; --chrome:#F3EFE4; --panel:#F3EFE4; --panel2:#FAF7F0; --stage:#FAF7F0;
    --border:rgba(14,16,18,0.12); --border-strong:rgba(46,110,134,0.36);
    --caustic-grad:linear-gradient(100deg, #0E1012 0%, #2E6E86 65%, #4E9CB9 100%);
    --active-bg:rgba(46,110,134,0.14); --active-border:#2E6E86;
    --pink:#2E6E86; --violet:#2E6E86; --cyan:#2E6E86; --gold:#0E1012; --mint:#2E6E86;
    --text:#0E1012; --text-sec:#2A2E33; --muted:#4A4E54;
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; background:var(--bg); color:var(--text); }}
  header {{ background:var(--chrome); border-bottom:1px solid var(--border); padding:10px 18px; display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; }}
  html[data-embed="1"] header, html[data-embed="1"] footer {{ display:none; }}
  .brand-wrap {{ display:flex; align-items:center; gap:9px; min-width:0; }}
  .brand-squircle {{ width:28px; height:28px; border-radius:8px; display:inline-flex; align-items:center; justify-content:center; background:var(--panel2); border:1px solid var(--border-strong); color:var(--cyan); font-weight:bold; font-size:12px; flex-shrink:0; }}
  .tabs {{ display:flex; flex-wrap:wrap; gap:6px; padding:10px 16px; background:var(--chrome); border-bottom:1px solid var(--border); position:sticky; top:0; z-index:20; }}
  .tab-btn {{ background:var(--panel); color:var(--text-sec); border:1px solid var(--border); padding:7px 12px; border-radius:999px; cursor:pointer; font-family:inherit; font-size:12px; }}
  .tab-btn:hover {{ border-color:var(--border-strong); color:var(--text); }}
  .tab-btn.active {{ background:var(--active-bg); border-color:var(--active-border); color:var(--text); font-weight:bold; }}
  .tab-pane {{ display:none; padding:14px 16px 28px; }}
  .tab-pane.active {{ display:block; }}
  .grid {{ display:grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); gap:14px; }}
  @media (max-width: 960px) {{ .grid {{ grid-template-columns: minmax(0, 1fr); }} }}
  .panel {{ background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:14px; min-width:0; max-width:100%; overflow-x:auto; }}
  .panel h2, .panel h3 {{ margin:0 0 10px; font-size:15px; color:var(--text); }}
  .seats {{ display:grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap:8px; }}
  @media (max-width: 520px) {{ .seats {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
  .seat-card {{ border:1px solid var(--border-strong); border-radius:8px; padding:8px; background:var(--panel2); font-size:12px; min-width:0; overflow-wrap:anywhere; }}
  .role {{ color:var(--muted); font-size:11px; margin-top:4px; }}
  button {{ background:var(--active-bg); color:var(--text); border:1px solid var(--active-border); padding:7px 12px; border-radius:999px; cursor:pointer; font-family:inherit; font-size:12px; max-width:100%; }}
  button:hover {{ border-color:var(--cyan); }}
  button.alt {{ background:var(--panel2); color:var(--text-sec); border-color:var(--border); }}
  button.violet {{ background:var(--active-bg); color:var(--text); border-color:var(--border-strong); }}
  button.cyan {{ background:var(--active-bg); color:var(--cyan); border-color:var(--border-strong); }}
  button.mint {{ background:var(--caustic-grad); color:#070709; border-color:var(--active-border); font-weight:bold; }}
  html[data-theme="bone"] button.mint {{ color:#FAF7F0; }}
  input, textarea, select, pre {{ max-width:100%; min-width:0; box-sizing:border-box; }}
  input, textarea, select {{ width:100%; background:var(--panel2); color:var(--text); border:1px solid var(--border-strong); border-radius:8px; padding:6px 9px; font-family:inherit; font-size:12px; }}
  select {{
    appearance: none; -webkit-appearance: none; padding-right:28px;
    background-image:linear-gradient(45deg, transparent 50%, currentColor 50%), linear-gradient(135deg, currentColor 50%, transparent 50%);
    background-position:calc(100% - 14px) 50%, calc(100% - 9px) 50%;
    background-size:5px 5px, 5px 5px; background-repeat:no-repeat;
  }}
  select option, select optgroup {{ background:var(--panel2); color:var(--text); }}
  label {{ display:block; font-size:11px; color:var(--muted); margin:8px 0 3px; }}
  .row {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-top:8px; min-width:0; }}
  .row2 {{ display:grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap:8px; min-width:0; }}
  .row3 {{ display:grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) minmax(0, 1fr); gap:8px; min-width:0; }}
  pre {{ background:var(--stage); color:var(--text); padding:10px; border-radius:8px; overflow:auto; max-height:240px; font-size:11px; border:1px solid var(--border); }}
  .vdi-frame {{ width:100%; border-radius:8px; border:1px solid var(--border-strong); background:#fff; display:block; }}
  .svg-frame {{ width:100%; border-radius:8px; border:1px solid var(--border-strong); background:#fff; padding:6px; overflow:auto; }}
  .pill {{ display:inline-block; background:var(--panel2); border:1px solid var(--border); border-radius:999px; padding:3px 9px; font-size:11px; color:var(--cyan); margin:2px 4px 2px 0; max-width:100%; overflow-wrap:anywhere; }}
  .px-grid {{ display:inline-grid; gap:1px; background:var(--border-strong); padding:2px; border-radius:4px; user-select:none; }}
  .px-cell {{ width:15px; height:15px; cursor:pointer; }}
  .glyph-cell {{ width:18px; height:18px; cursor:pointer; }}
  .card-list {{ display:grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap:8px; }}
  .mini-card {{ background:var(--panel2); border:1px solid var(--border); border-radius:8px; padding:9px; cursor:pointer; }}
  .mini-card:hover {{ border-color:var(--active-border); }}
  .badge {{ font-size:10px; color:var(--cyan); text-transform:uppercase; }}
  .swatch-btn {{ width:22px; height:22px; padding:0; border:2px solid var(--border-strong); border-radius:4px; cursor:pointer; }}
  .swatch-btn.active {{ border-color:var(--text); box-shadow:0 0 0 2px var(--active-border); }}
  .seq-table {{ width:100%; border-collapse:collapse; font-size:11px; }}
  .seq-table th, .seq-table td {{ border:1px solid var(--border); padding:4px; text-align:center; vertical-align:middle; }}
  .seq-step {{ min-width:34px; padding:4px 3px; background:var(--panel2); color:var(--muted); border:1px solid var(--border); border-radius:4px; cursor:pointer; font-size:10px; }}
  .seq-step.on {{ background:var(--active-bg); color:var(--text); border-color:var(--active-border); font-weight:bold; }}
  .ack-grid {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap:10px; margin-top:8px; }}
  .ack-card {{ background:var(--panel2); border:1px solid var(--border); border-radius:8px; padding:10px; font-size:11px; line-height:1.45; }}
  .shorthand-bar {{ background:var(--panel2); border:1px solid var(--border); border-radius:8px; padding:8px; margin-top:8px; }}
  .shorthand-btn {{ display:inline-flex; align-items:center; gap:4px; padding:4px 8px; font-size:11px; }}
  details.nuclide-drawer > summary {{ cursor:pointer; font-size:12px; font-weight:bold; color:var(--cyan); list-style:none; }}
  details.nuclide-drawer > summary::-webkit-details-marker {{ display:none; }}
  details.nuclide-drawer > summary::before {{ content:"+ "; }}
  details.nuclide-drawer[open] > summary::before {{ content:"- "; }}
</style>
</head>
<body>
<header class="nuclide-embed-hide">
  <div class="brand-wrap">
    <span class="brand-squircle" aria-hidden="true">F</span>
    <div><strong>{html.escape(OS_NAME)}</strong> <span style="color:var(--muted)">v{html.escape(__version__)} ({html.escape(CONTRACT)})</span></div>
  </div>
  <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
    <span id="hdrFont" class="pill">Active Font: {html.escape(str(summary['active_font']))} | Drives: {html.escape(','.join(summary['drives']))}</span>
    <button type="button" class="mint" id="btnHostAccessToggle" onclick="toggleHostAccess()">Host Computer Access</button>
    <button type="button" class="violet" onclick="toggleWelcome()">Zoe / Zooey Greeting</button>
  </div>
</header>

<section id="welcomePanel" class="panel" style="display:none;margin:12px 16px 0;border-color:var(--border-strong);">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
    <strong>Optional Studio Greeting - "Hi! I'm Zoe! Let's create something magical!" (Zoe / Zooey - always your choice)</strong>
    <button type="button" class="alt" onclick="toggleWelcome()">Hide</button>
  </div>
  <video id="welcomeVideo" controls playsinline preload="none" poster="/media/zoe_welcome_poster.jpg" style="width:100%;max-width:720px;border-radius:6px;border:1px solid var(--border-strong);display:block;">
    <source src="/media/zoe_welcome.mp4" type="video/mp4"/>
  </video>
</section>

<section id="hostAccessPanel" class="panel" style="display:none;margin:12px 16px 0;border-color:var(--border-strong);">
  <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px;">
    <div>
      <strong>Frontier Zoe - Full Host Computer Access (Loopback 127.0.0.1)</strong>
      <span id="hostCapBadge" class="pill">Checking capabilities...</span>
    </div>
    <div class="row" style="margin-top:0;">
      <button type="button" class="cyan" onclick="bootHostAccess()">Refresh Capabilities</button>
      <button type="button" class="alt" onclick="toggleHostAccess()">Hide</button>
    </div>
  </div>
  <div class="grid">
    <div class="panel" style="background:var(--panel2);">
      <h3>Host Filesystem, Shell &amp; Desktop/Browser</h3>
      <label>Host Path (outside /tmp, supports ~)</label>
      <input id="hostFsPath" value="~" placeholder="~"/>
      <label>File Content (Write / Append)</label>
      <textarea id="hostFsContent" rows="2" placeholder="Text to write"></textarea>
      <div class="row">
        <button type="button" class="cyan" onclick="hostFsAction('read')">Read</button>
        <button type="button" class="mint" onclick="hostFsAction('write')">Write</button>
        <button type="button" class="alt" onclick="hostFsAction('list')">List</button>
        <button type="button" onclick="hostFsAction('delete')">Delete</button>
      </div>
      <div class="row2">
        <div>
          <label>Host Shell Command</label>
          <input id="hostShellCmd" value="id -un &amp;&amp; pwd" placeholder="id -un &amp;&amp; pwd"/>
        </div>
        <div>
          <label>Working Directory</label>
          <input id="hostShellCwd" value="~" placeholder="~"/>
        </div>
      </div>
      <div class="row">
        <button type="button" class="mint" onclick="hostShellRun()">Run Shell</button>
      </div>
      <div class="row2">
        <div>
          <label>Desktop Action</label>
          <select id="hostDesktopAction">
            <option value="open">open (xdg-open)</option>
            <option value="notify">notify (notify-send)</option>
            <option value="launch">launch</option>
            <option value="terminal">terminal (ptyxis)</option>
          </select>
        </div>
        <div>
          <label>Desktop Target</label>
          <input id="hostDesktopTarget" placeholder="URL, file path, or notification"/>
        </div>
      </div>
      <div class="row">
        <button type="button" class="violet" onclick="hostDesktopRun()">Run Desktop</button>
      </div>
      <div class="row2">
        <div>
          <label>Browser Action</label>
          <select id="hostBrowserAction">
            <option value="chrome_check">chrome_check</option>
            <option value="open_url">open_url</option>
            <option value="playwright_script">playwright_script</option>
          </select>
        </div>
        <div>
          <label>Browser URL</label>
          <input id="hostBrowserUrl" value="http://127.0.0.1:8780/" placeholder="http://127.0.0.1:8780/"/>
        </div>
      </div>
      <label>Playwright JS Snippet (optional)</label>
      <textarea id="hostBrowserScript" rows="2" placeholder="Optional Playwright async JS"></textarea>
      <div class="row">
        <button type="button" class="cyan" onclick="hostBrowserRun()">Run Browser</button>
      </div>
    </div>

    <div class="panel" style="background:var(--panel2);">
      <h3>MCP Servers, Skills &amp; Live Frontier Zoe (agy.real)</h3>
      <div class="row2">
        <div>
          <label>MCP Server</label>
          <select id="hostMcpServer"></select>
        </div>
        <div>
          <label>MCP Tool</label>
          <input id="hostMcpTool" placeholder="e.g. route_cognitive_stem"/>
        </div>
      </div>
      <label>MCP Arguments (JSON)</label>
      <textarea id="hostMcpArgs" rows="2">{{}}</textarea>
      <div class="row">
        <button type="button" class="alt" onclick="hostMcpAction('list_servers')">List Servers</button>
        <button type="button" class="cyan" onclick="hostMcpAction('list_tools')">List Tools</button>
        <button type="button" class="mint" onclick="hostMcpAction('call_tool')">Call MCP Tool</button>
      </div>
      <div class="row2">
        <div>
          <label>Skill</label>
          <select id="hostSkillSelect"></select>
        </div>
        <div>
          <label>Skill Args (space-separated)</label>
          <input id="hostSkillArgs" placeholder="e.g. roster --json"/>
        </div>
      </div>
      <div class="row">
        <button type="button" class="alt" onclick="hostSkillAction('list')">List Skills</button>
        <button type="button" class="cyan" onclick="hostSkillAction('read')">Read Skill</button>
        <button type="button" class="mint" onclick="hostSkillAction('run')">Run Skill</button>
      </div>
      <label>Live Frontier Zoe Prompt (agy.real)</label>
      <textarea id="hostAgentPrompt" rows="2" placeholder="Ask Frontier Zoe with full host access..."></textarea>
      <div class="row2">
        <div>
          <label>Effort</label>
          <select id="hostAgentEffort">
            <option value="low">low</option>
            <option value="medium" selected>medium</option>
            <option value="high">high</option>
          </select>
        </div>
        <div>
          <label>Agent CWD</label>
          <input id="hostAgentCwd" value="~" placeholder="~"/>
        </div>
      </div>
      <div class="row">
        <button type="button" class="violet" onclick="hostAgentRun()">Run Frontier Zoe (agy.real)</button>
      </div>
      <pre id="hostOut" style="margin-top:10px;">Ready. Full host access is bound to loopback 127.0.0.1.</pre>
    </div>
  </div>
</section>

<nav class="tabs" id="tabBar">
  <button class="tab-btn active" onclick="openTab('home', this)">Honeycomb &amp; /teamwork</button>
  <button class="tab-btn" onclick="openTab('pres', this)">Presentation Team (GEM)</button>
  <button class="tab-btn" onclick="openTab('fonts', this)">ZoeMono &amp; Font Maker</button>
  <button class="tab-btn" onclick="openTab('sid', this)">SID Music Maker</button>
  <button class="tab-btn" onclick="openTab('draw', this)">C64 &amp; Artline Studio</button>
  <button class="tab-btn" onclick="openTab('flight', this)">6-DOF Flight Sim</button>
  <button class="tab-btn" onclick="openTab('science', this)">PETSc &amp; Open Archive</button>
  <button class="tab-btn" onclick="openTab('revivals', this)">PC Revivals &amp; In-OS Docs</button>
  <button class="tab-btn" onclick="openTab('kaleidoscope', this)">Kaleidoscope</button>
  <button class="tab-btn" onclick="openTab('turtle', this)">Logo Turtle</button>
  <button class="tab-btn" onclick="openTab('retro', this)">BASIC &amp; Forth</button>
  <button class="tab-btn" onclick="openTab('sidtrack', this)">SID Multi-Track</button>
</nav>

<!-- ==================== TAB 1: HONEYCOMB & TEAMWORK ==================== -->
<div id="tab-home" class="tab-pane active">
  <div class="grid">
    <section class="panel">
      <h2>9-Sister Honeycomb Mesh &amp; Petals</h2>
      <svg viewBox="0 0 420 290" width="100%" height="260">{''.join(svg_nodes)}</svg>
      <div class="seats">{''.join(seat_cards)}</div>
      <h3 style="margin-top:12px;">Add Dynamic Extra Petal</h3>
      <div class="row3">
        <input id="petalName" placeholder="petal name (e.g. nova)" value="nova"/>
        <input id="petalQ" type="number" value="2" placeholder="q"/>
        <input id="petalR" type="number" value="1" placeholder="r"/>
      </div>
      <div class="row">
        <input id="petalRole" value="creative synthesizer" style="flex:1"/>
        <button class="mint" onclick="addPetal()">+ Snap Petal</button>
      </div>
    </section>

    <section class="panel">
      <h2>/teamwork/teamwork Console</h2>
      <textarea id="twPrompt" rows="2">/teamwork/teamwork Design a GEM VDI diagram across the sisters</textarea>
      <div class="row">
        <button onclick="runTeamwork()">Invoke /teamwork/teamwork (Offline)</button>
        <button class="cyan" onclick="searchDocs()">Search Embedded Docs</button>
      </div>
      <pre id="twOut">Ready. Epistemic invariants: sentience_claimed=false, tokens_used=0, executed=false</pre>

      <h3 style="margin-top:12px;">GEM Desktop &amp; Lisa / BeOS / HyperCard</h3>
      <div id="deskSummary">Open Docs: {summary['open_docs']} | Undo Depth: {summary['undo_depth']} | Snapshots: {summary['snapshots']} | BFS Docs: {summary['bfs_indexed']}</div>
      <div class="row">
        <button class="alt" onclick="deskAction('tear_off', {{pad_name:'wordchart_pad', title:'Frontier Idea'}})">Lisa: Tear Off Stationery</button>
        <button class="alt" onclick="deskAction('bfs_query', {{predicate:'type=wordchart'}})">BeOS: BFS Query</button>
        <button class="alt" onclick="deskAction('global_undo', {{}})">Lisa: Global Undo</button>
      </div>
    </section>
  </div>

  <section class="panel" id="workstationDiagnosticsPanel" style="margin-top:14px;">
    <details class="nuclide-drawer">
      <summary>Workstation Telemetry, ZOEZ2 &amp; Crypto Silicon (Read-Only)</summary>
      <div class="row" style="margin-top:10px;">
        <button type="button" class="cyan" onclick="loadWorkstationProfile()">Inspect Workstation Profile</button>
        <label style="display:inline-flex;align-items:center;gap:6px;margin:0;">Bench MiB:
          <input id="cryptoBenchMb" type="number" min="1" max="64" value="4" style="width:74px;"/>
        </label>
        <button type="button" class="mint" onclick="runCryptoBench()">Run SHA-256 / 384 / 512 Bench</button>
        <button type="button" class="violet" onclick="loadPhaseBRecommendations()">Phase B Recommendations</button>
      </div>
      <div id="wsDiagPills" class="row" style="margin-top:8px;">
        <span class="pill">Contract: zoe-workstation-bench/v1</span>
        <span class="pill">ZOEZ2 Frame Limit: 64 MiB</span>
        <span class="pill">advisory_only=true · executed=false</span>
      </div>
      <pre id="wsDiagOut" style="margin-top:8px;">Ready. Click Inspect Workstation Profile or Run SHA-256 / 384 / 512 Bench.</pre>
    </details>
  </section>
</div>

<!-- ==================== TAB 2: GEM PRESENTATION TEAM ==================== -->
<div id="tab-pres" class="tab-pane">
  <div class="grid">
    <section class="panel">
      <h2>Digital Research GEM Presentation Team</h2>
      <div class="row">
        <button onclick="renderWordChart()">Render GEM WordChart</button>
        <button class="cyan" onclick="renderGraph()">Render GEM Graph</button>
        <button class="violet" onclick="renderPublisher()">Render Desktop Publisher Rel. 2</button>
      </div>
      <label>WordChart Template</label>
      <select id="wcTpl">
        <option value="title_bullets">title_bullets</option>
        <option value="two_column">two_column</option>
        <option value="comparison">comparison</option>
        <option value="numbered_list">numbered_list</option>
        <option value="outline">outline</option>
        <option value="quote">quote</option>
        <option value="title_subtitle">title_subtitle</option>
      </select>
      <label>Slide Title</label>
      <input id="wcTitle" value="Zoe's Creative Intelligence Frontier"/>
      <label>Bullets (one per line)</label>
      <textarea id="wcBullets" rows="4">Zero Markdown Files - Native Presentation Team Docs
9-Sister Hexagonal Mesh + /teamwork/teamwork
ZoeMono Typeface &amp; Interactive Font Maker
MOS 6581 SID Synth, C64 Artline &amp; 6-DOF Flight Sim</textarea>

      <div class="row2">
        <div>
          <label>GEM Graph Chart Type</label>
          <select id="grType">
            <option value="bar_3d">bar_3d</option>
            <option value="bar">bar</option>
            <option value="line">line</option>
            <option value="area">area</option>
            <option value="pie">pie</option>
            <option value="bar_line">bar_line</option>
            <option value="symbol">symbol</option>
            <option value="map">map</option>
          </select>
        </div>
        <div>
          <label>Publisher Columns</label>
          <select id="pubCols"><option value="1">1 Column</option><option value="2" selected>2 Columns</option><option value="3">3 Columns</option></select>
        </div>
      </div>
      <label>GEM Graph CSV Data</label>
      <textarea id="grCsv" rows="3">Era,Ideas,Revived
1974 CPM,12,10
1983 Lisa,18,16
1985 GEM,24,24
2026 Zoe,30,30</textarea>
    </section>

    <section class="panel">
      <h2>Live GEM VDI Framebuffer / Vector Output</h2>
      <div id="presMeta" class="row"><span class="pill">Click any Presentation Team render button</span></div>
      <img id="presImg" class="vdi-frame" style="display:none;margin-top:8px;" alt="GEM VDI Output"/>
      <div id="presSvg" class="svg-frame" style="display:none;margin-top:8px;"></div>
    </section>
  </div>
</div>

<!-- ==================== TAB 3: ZOEMONO & FONT MAKER ==================== -->
<div id="tab-fonts" class="tab-pane">
  <div class="grid">
    <section class="panel">
      <h2>Fontware Switcher &amp; Ligature Preview</h2>
      <div class="row2">
        <div>
          <label>Active OS Font</label>
          <select id="fontSelect" onchange="previewFont()"></select>
        </div>
        <div>
          <label>Glyph to Edit</label>
          <input id="glyphChar" maxlength="1" value="Z" onchange="previewFont()"/>
        </div>
      </div>
      <label>Live Sample String (try programming ligatures: =&gt; != -&gt; === &lt;=)</label>
      <input id="fontSample" value="Zoe =&gt; Frontier != Boring -&gt; 1986"/>
      <div class="row">
        <button onclick="previewFont()">Render Bitmap Preview</button>
      </div>
      <img id="fontImg" class="vdi-frame" style="margin-top:10px;" alt="ZoeMono Rendered Preview"/>
      <div id="fontMeta" style="margin-top:8px;font-size:12px;color:var(--cyan);"></div>
    </section>

    <section class="panel">
      <h2>Interactive Font Maker (Click Pixels to Forge Glyph)</h2>
      <div class="row">
        <input id="customFontName" value="NickFrontier" style="max-width:220px;"/>
        <button class="mint" onclick="forgeFont()">Forge Custom Font (.FNT)</button>
        <button class="alt" onclick="invertGlyph()">Invert</button>
      </div>
      <div style="margin-top:12px;">
        <div id="glyphGrid" class="px-grid"></div>
      </div>
      <pre id="fontOut" style="margin-top:10px;">Select any character on the left, paint pixels above, and click Forge Custom Font.</pre>
    </section>
  </div>
</div>

<!-- ==================== TAB 4: MOS 6581 SID MUSIC MAKER ==================== -->
<div id="tab-sid" class="tab-pane">
  <div class="grid">
    <section class="panel">
      <h2>MOS 6581 SID 3-Voice Sister Synth</h2>
      <label>Preset Groove</label>
      <select id="sidPreset">
        <option value="frontier_arpeggio">Frontier Arpeggio (Zoe · Gemma · Flora)</option>
        <option value="c64_anthem">1984 C64 SID Anthem (Tosi · Tetra · Lumen)</option>
        <option value="sisters_ambient">Sisters Botanical Triad (Zoe · Sage · Eliza)</option>
        <option value="hackers_pulse">Zero-Cool Pulse Runner (Mono · Tosi · Zoe)</option>
      </select>
      <div class="row3">
        <div><label>BPM</label><input id="sidBpm" type="number" value="134" min="60" max="200"/></div>
        <div><label>Filter Mode</label><select id="sidFilter"><option value="LP">LP</option><option value="BP">BP</option><option value="HP">HP</option></select></div>
        <div><label>Cutoff (Hz)</label><input id="sidCutoff" type="number" value="1450" min="150" max="5500"/></div>
      </div>
      <label>Optional Lead Voice Notes (e.g. C4 E4 G4 B4 C5 G4 E4 C4)</label>
      <input id="sidNotes" placeholder="Leave blank to use preset melody"/>
      <div class="row">
        <button class="mint" onclick="synthSID()">Synthesize Pure-Stdlib SID .WAV</button>
        <a id="sidDownload" style="display:none;color:var(--gold);font-size:12px;" download="zoe_frontier_sid.wav">Download .WAV</a>
      </div>
      <audio id="sidAudio" controls style="width:100%;margin-top:12px;"></audio>
      <pre id="sidMeta" style="margin-top:10px;">Click Synthesize to generate authentic 3-voice SID audio + VDI oscilloscope &amp; spectrum.</pre>
    </section>

    <section class="panel">
      <h2>Live GEM VDI Oscilloscope &amp; FFT Spectrum</h2>
      <img id="sidWave" class="vdi-frame" style="display:none;margin-bottom:10px;" alt="SID Waveform"/>
      <img id="sidSpec" class="vdi-frame" style="display:none;" alt="SID Spectrum"/>
    </section>
  </div>
</div>

<!-- ==================== TAB 5: C64 & ARTLINE DRAWING STUDIO ==================== -->
<div id="tab-draw" class="tab-pane">
  <div class="grid">
    <section class="panel">
      <h2>C64 24×21 Multicolor Sprite Canvas</h2>
      <div class="row">
        <button class="alt" onclick="setBrush(0)">0: Ink BG</button>
        <button style="background:#38bdf8;color:#000" onclick="setBrush(1)">1: Cyan</button>
        <button style="background:#f35670" onclick="setBrush(2)">2: Rose</button>
        <button style="background:#f2c45c;color:#000" onclick="setBrush(3)">3: Gold</button>
        <button class="violet" onclick="spriteCmd({{action:'flood', x:12, y:10, color:brushColor}})">Flood Center</button>
      </div>
      <div class="row">
        <button class="alt" onclick="spriteCmd({{action:'preset', shape:'hexagon'}})">Stamp: Hex</button>
        <button class="alt" onclick="spriteCmd({{action:'preset', shape:'star'}})">Stamp: Star</button>
        <button class="alt" onclick="spriteCmd({{action:'preset', shape:'rocket'}})">Stamp: Rocket</button>
        <button class="alt" onclick="spriteCmd({{action:'preset', shape:'heart'}})">Stamp: Heart</button>
        <button class="alt" onclick="spriteCmd({{action:'clear'}})">Clear</button>
      </div>
      <div id="shorthand-bar" class="shorthand-bar" role="toolbar" aria-label="Artline GEM Shorthand Symbol Bar">
        <div style="font-size:11px;color:var(--gold);margin-bottom:5px;">Artline GEM Shorthand Bar</div>
        <div class="row" style="margin-top:0;">
          <button type="button" class="alt shorthand-btn" data-shorthand="bezier" onclick="shorthandStamp('bezier')">~BZ Bezier</button>
          <button type="button" class="alt shorthand-btn" data-shorthand="polyline" onclick="shorthandStamp('polyline')">~PL Polyline</button>
          <button type="button" class="alt shorthand-btn" data-shorthand="ellipse" onclick="shorthandStamp('ellipse')">~EL Ellipse</button>
          <button type="button" class="alt shorthand-btn" data-shorthand="arc" onclick="shorthandStamp('arc')">~AR Arc</button>
          <button type="button" class="alt shorthand-btn" data-shorthand="rbox" onclick="shorthandStamp('rbox')">~RB Box</button>
          <button type="button" class="alt shorthand-btn" data-shorthand="diamond" onclick="shorthandStamp('diamond')">~DM Diamond</button>
          <button type="button" class="alt shorthand-btn" data-shorthand="star" onclick="shorthandStamp('star')">~ST Star</button>
          <button type="button" class="alt shorthand-btn" data-shorthand="arrow" onclick="shorthandStamp('arrow')">~AW Arrow</button>
          <button type="button" class="alt shorthand-btn" data-shorthand="fountain" onclick="shorthandStamp('fountain')">~FG Fountain</button>
          <button type="button" class="alt shorthand-btn" data-shorthand="mirror" onclick="shorthandStamp('mirror')">~MR Mirror</button>
          <button type="button" class="alt shorthand-btn" data-shorthand="stamp" onclick="shorthandStamp('stamp')">~LS Stamp</button>
          <button type="button" class="alt shorthand-btn" data-shorthand="trace" onclick="shorthandStamp('trace')">~TR Trace</button>
        </div>
        <div id="shorthandReadout" style="font-size:11px;color:var(--mint);margin-top:6px;">Ready · Artline GEM Shorthand</div>
      </div>
      <div style="margin-top:10px;overflow:auto;">
        <div id="spriteGrid" class="px-grid" style="grid-template-columns:repeat(24, 15px);"></div>
      </div>
    </section>

    <section class="panel">
      <h2>GEM Fat-Bits Render &amp; Authentic C64 Sprite Bytes</h2>
      <img id="spritePng" class="vdi-frame" style="max-width:384px;" alt="Sprite Fat-Bits"/>
      <pre id="spriteHex" style="margin-top:10px;"></pre>
    </section>
  </div>
</div>

<!-- ==================== TAB 6: 6-DOF FLIGHT SIMULATOR ==================== -->
<div id="tab-flight" class="tab-pane">
  <div class="grid">
    <section class="panel">
      <h2>subLOGIC FS II-Inspired 6-DOF Cockpit Controls</h2>
      <label>Throttle: <span id="lblThr">0.72</span></label>
      <input id="flThr" type="range" min="0" max="1" step="0.02" value="0.72" oninput="lblThr.textContent=this.value"/>
      <label>Elevator (Pitch): <span id="lblElv">0.00</span></label>
      <input id="flElv" type="range" min="-0.6" max="0.6" step="0.02" value="0.00" oninput="lblElv.textContent=this.value"/>
      <label>Aileron (Roll): <span id="lblAil">0.00</span></label>
      <input id="flAil" type="range" min="-0.6" max="0.6" step="0.02" value="0.00" oninput="lblAil.textContent=this.value"/>
      <label>Rudder (Yaw): <span id="lblRud">0.00</span></label>
      <input id="flRud" type="range" min="-0.5" max="0.5" step="0.02" value="0.00" oninput="lblRud.textContent=this.value"/>
      <div class="row">
        <button class="mint" onclick="stepFlight(false, 12)">Fly +12 Steps</button>
        <button class="cyan" onclick="toggleAutopilot()" id="btnAutoFly">Start Live Flight Loop</button>
        <button class="alt" onclick="stepFlight(true, 4)">Reset Airborne</button>
      </div>
      <pre id="flightTelem" style="margin-top:10px;"></pre>
    </section>

    <section class="panel">
      <h2>Live GEM VDI 3D Horizon &amp; Six-Pack Instrumentation</h2>
      <img id="flightImg" class="vdi-frame" alt="6-DOF Flight Cockpit"/>
    </section>
  </div>
</div>

<!-- ==================== TAB 7: PETSC & OPEN ARCHIVE ==================== -->
<div id="tab-science" class="tab-pane">
  <div class="grid">
    <section class="panel">
      <h2>PETSc-Inspired Scientific Computing Suite</h2>
      <div class="row">
        <button onclick="runPetsc('poisson')">2D Poisson (KSP/PC)</button>
        <button class="cyan" onclick="runPetsc('bratu')">Bratu Nonlinear (SNES)</button>
        <button class="violet" onclick="runPetsc('heat')">1D Heat (TS)</button>
        <button class="mint" onclick="runPetsc('rosenbrock')">Rosenbrock (Tao)</button>
      </div>
      <img id="petscImg" class="vdi-frame" style="display:none;margin-top:10px;" alt="PETSc Convergence Graph"/>
      <pre id="petscOut" style="margin-top:10px;">Run any pure-stdlib PETSc solver above to plot live residual convergence via GEM Graph.</pre>
    </section>

    <section class="panel">
      <h2>Offline ftpmirror.your.org/pub/ &amp; Software Lineage DAG</h2>
      <div class="row">
        <input id="archPath" value="/pub/" style="flex:1"/>
        <button class="cyan" onclick="browseArchive()">Browse Offline Index</button>
      </div>
      <div id="lineagePills" class="row" style="margin-top:10px;"></div>
      <pre id="archOut" style="margin-top:10px;">Click Browse Offline Index or any software era pill to trace computing lineage (network_calls=0).</pre>
    </section>
  </div>
</div>

<!-- ==================== TAB 8: PC REVIVALS & IN-OS DOCS TEACHER ==================== -->
<div id="tab-revivals" class="tab-pane">
  <div class="grid">
    <section class="panel">
      <h2>8 Forgotten PC-Era Ideas &amp; Live Revivals</h2>
      <div id="revivalCards" class="card-list"></div>
      <pre id="revivalOut" style="margin-top:10px;">Click any revival card above to run its live interactive demonstration.</pre>
    </section>

    <section class="panel">
      <h2>Embedded In-OS Documentation &amp; Sister Teacher (0 .md Files)</h2>
      <div class="row2">
        <select id="docSelect" onchange="openDoc()"></select>
        <select id="sisterSelect">
          <option value="zoe">zoe</option><option value="gemma">gemma</option><option value="tosi">tosi</option>
          <option value="mono">mono</option><option value="tetra">tetra</option><option value="eliza">eliza</option>
          <option value="sage">sage</option><option value="flora">flora</option><option value="lumen">lumen</option>
        </select>
      </div>
      <div class="row">
        <button onclick="openDoc()">Open as GEM WordChart</button>
        <button class="mint" onclick="runTutorial(0)">Run Tutorial Step 1</button>
        <button class="violet" onclick="teachSister()">Teach Selected Sister</button>
      </div>
      <img id="docImg" class="vdi-frame" style="display:none;margin-top:10px;" alt="Embedded Doc WordChart"/>
      <pre id="docOut" style="margin-top:10px;"></pre>
    </section>
  </div>
</div>

<!-- ==================== TAB 9: DELUXE PAINT KALEIDOSCOPE ==================== -->
<div id="tab-kaleidoscope" class="tab-pane">
  <div class="grid">
    <section class="panel">
      <h2>Deluxe Paint Radial Kaleidoscope</h2>
      <div class="row2">
        <div>
          <label>Geometric Preset</label>
          <select id="kalPreset">
            <option value="mandala_8">mandala_8</option>
            <option value="rose_petal_12">rose_petal_12</option>
            <option value="crystal_star_6">crystal_star_6</option>
            <option value="honeycomb_hex_6">honeycomb_hex_6</option>
          </select>
        </div>
        <div>
          <label>Color Palette</label>
          <select id="kalPalette" onchange="kalSetPalette()">
            <option value="deluxe_rainbow">deluxe_rainbow</option>
            <option value="gem_neon">gem_neon</option>
            <option value="rose_garden">rose_garden</option>
            <option value="c64_phosphor">c64_phosphor</option>
          </select>
        </div>
      </div>
      <div class="row">
        <button class="violet" onclick="kalApplyPreset()">Apply Preset</button>
        <button class="cyan" onclick="kalCmd({{action:'cycle_palette', shift:1}})">Cycle Palette</button>
        <button class="cyan" id="btnKalAnim" onclick="toggleKalAnim()">Animate Cycle</button>
        <button class="alt" onclick="kalCmd({{action:'undo'}})">Undo</button>
        <button class="alt" onclick="kalCmd({{action:'redo'}})">Redo</button>
        <button class="alt" onclick="kalCmd({{action:'clear'}})">Clear</button>
      </div>
      <div class="row3" style="margin-top:8px;">
        <div>
          <label>Sectors: <span id="lblKalSec">8</span></label>
          <input id="kalSectors" type="range" min="2" max="16" value="8" oninput="document.getElementById('lblKalSec').textContent=this.value" onchange="kalSetSymmetry()"/>
        </div>
        <div>
          <label>Brush Radius: <span id="lblKalRad">2</span></label>
          <input id="kalRadius" type="range" min="1" max="16" value="2" oninput="document.getElementById('lblKalRad').textContent=this.value" onchange="kalSetBrush()"/>
        </div>
        <div class="row" style="margin-top:16px;">
          <label style="display:inline-flex;align-items:center;gap:5px;margin:0;"><input id="kalMirror" type="checkbox" checked onchange="kalSetSymmetry()" style="width:auto;"/> Mirror</label>
          <label style="display:inline-flex;align-items:center;gap:5px;margin:0;"><input id="kalGuides" type="checkbox" onchange="kalRefresh()" style="width:auto;"/> Guides</label>
        </div>
      </div>
      <label>16-Color CLUT Swatches</label>
      <div id="kalSwatches" class="row" style="gap:4px;"></div>
      <div class="row" style="margin-top:12px;">
        <canvas id="kalCanvas" width="256" height="256" style="width:256px;height:256px;border:1px solid #475569;border-radius:6px;cursor:crosshair;background:#0e121e;touch-action:none;"></canvas>
      </div>
    </section>

    <section class="panel">
      <h2>Live Kaleidoscope VDI &amp; .PNG / .GEM / .IMG Export</h2>
      <div id="kalMeta" class="row"><span class="pill">Drag on canvas or apply a preset</span></div>
      <img id="kalImg" class="vdi-frame" style="max-width:320px;margin-top:10px;background:#0e121e;" alt="Kaleidoscope VDI Render"/>
      <div class="row" style="margin-top:10px;">
        <button class="mint" onclick="kalExport()">Prepare .PNG / .GEM / .IMG Downloads</button>
        <button class="alt" onclick="kalPromote()">Promote to C64 Sprite</button>
      </div>
      <div class="row" style="margin-top:8px;">
        <a id="kalDlPng" style="display:none;color:var(--gold);font-size:12px;" download="zoe_kaleidoscope.png">Download .PNG</a>
        <a id="kalDlGem" style="display:none;color:var(--cyan);font-size:12px;" download="zoe_kaleidoscope.gem">Download .GEM</a>
        <a id="kalDlImg" style="display:none;color:var(--mint);font-size:12px;" download="zoe_kaleidoscope.img">Download .IMG</a>
      </div>
      <pre id="kalStatus" style="margin-top:10px;">Inspired by Dan Silva &amp; Electronic Arts Deluxe Paint (1985).</pre>
    </section>
  </div>
</div>

<!-- ==================== TAB 10: LOGO TURTLE GRAPHICS ==================== -->
<div id="tab-turtle" class="tab-pane">
  <div class="grid">
    <section class="panel">
      <h2>Learnable / Teachable Logo Turtle Graphics</h2>
      <div class="row2">
        <div>
          <label>Built-In Logo Lesson</label>
          <select id="turtleLesson"></select>
        </div>
        <div class="row" style="align-items:flex-end;margin-top:14px;">
          <button class="violet" onclick="loadTurtleLesson(true)">Load &amp; Run Lesson</button>
          <button class="alt" onclick="loadTurtleLesson(false)">Load Code</button>
        </div>
      </div>
      <label>Logo Program (supports TO ... END procedure teaching)</label>
      <textarea id="turtleCode" rows="8">TO STAR :SZ
  REPEAT 5 [ FD :SZ RT 144 ]
END
SETPENCOLOR "CYAN
STAR 90</textarea>
      <div class="row">
        <label style="display:inline-flex;align-items:center;gap:5px;margin:0;"><input id="turtleClearBefore" type="checkbox" checked style="width:auto;"/> Clear Before Run</label>
        <button class="mint" onclick="runTurtle()">Run Logo</button>
        <button class="cyan" onclick="insertTeachProcedure()">Teach STAR Sample</button>
        <button class="alt" onclick="resetTurtle(false)">Reset Canvas</button>
        <button class="alt" onclick="resetTurtle(true)">Clear Procs</button>
      </div>
      <div style="margin-top:8px;"><span class="badge">Learned Procedures</span><div id="turtleProcs" class="row"></div></div>
      <pre id="turtleTrace" style="margin-top:8px;">Ready. Define procedures with TO NAME :ARG ... END and call them across runs.</pre>
    </section>

    <section class="panel">
      <h2>Turtle VDI Canvas &amp; Pose Telemetry</h2>
      <div id="turtlePose" class="row"><span class="pill">Ready</span></div>
      <img id="turtleImg" class="vdi-frame" style="margin-top:8px;" alt="Logo Turtle VDI Canvas"/>
      <div class="row" style="margin-top:8px;">
        <button class="cyan" onclick="exportTurtleGem()">Prepare .PNG / .GEM Downloads</button>
        <a id="turtleDlPng" style="display:none;color:var(--gold);font-size:12px;" download="zoe_turtle.png">Download .PNG</a>
        <a id="turtleDlGem" style="display:none;color:var(--cyan);font-size:12px;" download="zoe_turtle.gem">Download .GEM</a>
      </div>
      <pre id="turtleOut" style="margin-top:8px;"></pre>
    </section>
  </div>
</div>

<!-- ==================== TAB 11: 1980s BASIC & FORTH ==================== -->
<div id="tab-retro" class="tab-pane">
  <div class="grid">
    <section class="panel">
      <h2>1980s Microcomputer BASIC (Sandboxed · Zero eval)</h2>
      <div class="row2">
        <div>
          <label>BASIC Sample</label>
          <select id="basicSample"></select>
        </div>
        <div class="row" style="align-items:flex-end;margin-top:14px;">
          <button class="violet" onclick="loadBasicSample(true)">Load &amp; Run</button>
          <button class="alt" onclick="loadBasicSample(false)">Load</button>
        </div>
      </div>
      <label>Line-Numbered BASIC Program</label>
      <textarea id="basicCode" rows="7">10 PRINT "ZOE FRONTIER BASIC"
20 FOR I = 1 TO 5
30 PRINT I; "^2 ="; I * I
40 NEXT I
50 END</textarea>
      <label>Deterministic INPUT Queue (comma or newline separated)</label>
      <input id="basicInputs" placeholder="Optional INPUT values, e.g. 10, 20, ZOE"/>
      <div class="row">
        <input id="basicCmd" placeholder="Immediate cmd: LIST, NEW, CLEAR, RUN, or PRINT 6*7" style="flex:1"/>
        <button class="cyan" onclick="runBasicCmd()">Exec Cmd</button>
      </div>
      <div class="row">
        <button class="mint" onclick="runBasicProgram()">RUN Program</button>
        <button class="alt" onclick="runBasicQuick('LIST')">LIST</button>
        <button class="alt" onclick="runBasicQuick('NEW')">NEW</button>
        <button class="alt" onclick="runBasicQuick('CLEAR')">CLEAR</button>
      </div>
      <div id="basicVars" class="row" style="margin-top:8px;"></div>
      <img id="basicImg" class="vdi-frame" style="display:none;margin-top:8px;max-width:320px;" alt="BASIC Low-Res Plot"/>
      <pre id="basicOut" style="margin-top:8px;">Ready.</pre>
    </section>

    <section class="panel">
      <h2>Forth Stack Virtual Machine (Sandboxed · Zero eval)</h2>
      <div class="row2">
        <div>
          <label>Forth Sample</label>
          <select id="forthSample"></select>
        </div>
        <div class="row" style="align-items:flex-end;margin-top:14px;">
          <button class="violet" onclick="loadForthSample(true)">Load &amp; Eval</button>
          <button class="alt" onclick="loadForthSample(false)">Load</button>
        </div>
      </div>
      <label>Forth Source (: .. ; colon defs, DO..LOOP, VARIABLE, .S)</label>
      <textarea id="forthCode" rows="7">: SQ DUP * ;
6 1 DO I SQ . LOOP CR</textarea>
      <div class="row">
        <button class="mint" onclick="evalForth(false)">Eval Forth</button>
        <button class="cyan" onclick="evalForth(true)">Reset &amp; Eval</button>
        <button class="alt" onclick="resetForth()">Reset VM</button>
        <button class="alt" onclick="evalForthWords()">WORDS</button>
      </div>
      <div style="margin-top:8px;"><span class="badge">Data Stack</span><div id="forthStack" class="row"></div></div>
      <div style="margin-top:6px;"><span class="badge">User Dictionary</span><div id="forthDict" class="row"></div></div>
      <pre id="forthOut" style="margin-top:8px;">Ready.</pre>
    </section>
  </div>
  <section class="panel" style="margin-top:12px;">
    <h2>Digital Research CB-80 / CB-86 Compiler &amp; GSX Graphics (14-Digit BCD · Pure Stdlib)</h2>
    <div class="row3">
      <div>
        <label>CB-80 Sample</label>
        <select id="cb80Sample"></select>
      </div>
      <div>
        <label>Target / Overlay Mode</label>
        <select id="cb80Target">
          <option value="cb80-com">CB-80 LK-80 .COM (+GENGRAF)</option>
          <option value="cb80-rel">CB-80 .REL Bitstream</option>
          <option value="cb86-exe">CB-86 Small-Model MZ .EXE</option>
          <option value="cbasic-int">CBASIC v2 .INT P-Code</option>
        </select>
      </div>
      <div class="row" style="align-items:flex-end;margin-top:14px;">
        <button class="violet" onclick="loadCb80Sample(true)">Load &amp; Run</button>
        <button class="mint" onclick="runCb80Program()">RUN CB-80</button>
        <button class="cyan" onclick="compileCb80Program()">Compile [I]</button>
      </div>
    </div>
    <textarea id="cb80Code" rows="6">REM CB-80 14-Digit BCD Check
PRINT "0.1 + 0.2 = "; 0.1 + 0.2
END</textarea>
    <img id="cb80Img" class="vdi-frame" style="display:none;margin-top:8px;max-width:480px;" alt="CB-80 GSX VDI Output"/>
    <pre id="cb80Out" style="margin-top:8px;">Ready. Select bcd_ledger, multi_user_lock, overlay_chain, or demograf_gsx.</pre>
  </section>
</div>

<!-- ==================== TAB 12: MULTI-TRACK SID COMPOSER ==================== -->
<div id="tab-sidtrack" class="tab-pane">
  <div class="grid">
    <section class="panel">
      <h2>Multi-Track MOS 6581 SID Composer (3–9 Sister Tracks)</h2>
      <div class="row2">
        <div>
          <label>Song Preset</label>
          <select id="sidMtPreset"></select>
        </div>
        <div class="row" style="align-items:flex-end;margin-top:14px;">
          <button class="violet" onclick="sidMtLoadPreset()">Load Preset &amp; Render</button>
        </div>
      </div>
      <div class="row3">
        <div><label>BPM</label><input id="sidMtBpm" type="number" min="40" max="240" value="136" onchange="sidMtSetBpm()"/></div>
        <div><label>SVF Filter Mode</label><select id="sidMtFilterMode" onchange="sidMtSetFilter()"><option value="LP">LP</option><option value="BP">BP</option><option value="HP">HP</option><option value="NOTCH">NOTCH</option><option value="OFF">OFF</option></select></div>
        <div><label>Cutoff (Hz)</label><input id="sidMtCutoff" type="number" min="40" max="9000" value="1800" onchange="sidMtSetFilter()"/></div>
      </div>
      <div class="row3">
        <div><label>Resonance</label><input id="sidMtRes" type="number" min="0" max="0.98" step="0.05" value="0.45" onchange="sidMtSetFilter()"/></div>
        <div><label>Pattern</label><select id="sidMtPattern" onchange="renderSidMtGrid()"></select></div>
        <div><label>Step Click Note</label><select id="sidMtPaintNote"><option value="C4">C4</option><option value="D4">D4</option><option value="E4">E4</option><option value="F4">F4</option><option value="G4">G4</option><option value="A4">A4</option><option value="B4">B4</option><option value="C5">C5</option><option value="E5">E5</option><option value="G5">G5</option><option value="C3">C3</option><option value="G2">G2</option></select></div>
      </div>
      <div class="row">
        <button class="mint" onclick="sidMtRender()">Render Multi-Track .WAV</button>
        <span id="sidMtOrderPill" class="pill">Order: A</span>
      </div>
      <audio id="sidMtAudio" controls style="width:100%;margin-top:10px;"></audio>
      <div class="row" style="margin-top:6px;">
        <a id="sidMtDlWav" style="display:none;color:var(--gold);font-size:12px;" download="zoe_multitrack_sid.wav">Download .WAV</a>
        <a id="sidMtDlSidz" style="display:none;color:var(--cyan);font-size:12px;" download="zoe_multitrack.sidz">Download .SIDZ</a>
        <a id="sidMtDlIff" style="display:none;color:var(--mint);font-size:12px;" download="zoe_multitrack.iff">Download .IFF</a>
      </div>
      <div id="sidMtGrid" style="margin-top:10px;overflow-x:auto;max-width:100%;"></div>
    </section>

    <section class="panel">
      <h2>Live Multi-Track VDI Oscilloscope &amp; Spectrum</h2>
      <img id="sidMtWave" class="vdi-frame" style="display:none;margin-bottom:10px;" alt="Multi-Track SID Waveform"/>
      <img id="sidMtSpec" class="vdi-frame" style="display:none;margin-bottom:10px;" alt="Multi-Track SID Spectrum"/>
      <pre id="sidMtMeta">Click Render Multi-Track .WAV or toggle track/step cells on the left.</pre>
    </section>
  </div>
</div>

<footer id="studioAcknowledgements" class="panel" style="margin:0 16px 24px;">
  <details class="nuclide-drawer">
    <summary>Creative Studio Acknowledgements &amp; Inspiration</summary>
    <div id="ackCards" class="ack-grid">
      <div class="ack-card"><div class="badge">1985 · Deluxe Paint</div><strong>Dan Silva &amp; Electronic Arts</strong><div class="role">Inspired by Deluxe Paint (Commodore Amiga) radial symmetry brushes and color-register cycling.</div></div>
      <div class="ack-card"><div class="badge">1967 · Logo</div><strong>Seymour Papert, Wally Feurzeig &amp; Cynthia Solomon</strong><div class="role">Inspired by Logo (BBN, 1967) and constructionist turtle geometry.</div></div>
      <div class="ack-card"><div class="badge">1964 · BASIC</div><strong>John G. Kemeny &amp; Thomas E. Kurtz</strong><div class="role">Inspired by Dartmouth BASIC (1964) and 1980s microcomputer BASIC interpreters.</div></div>
      <div class="ack-card"><div class="badge">1970 · Forth</div><strong>Charles H. Moore</strong><div class="role">Inspired by Forth (1970) and FIG-Forth / Forth-83 threaded stack machines.</div></div>
      <div class="ack-card"><div class="badge">1982 · MOS 6581 SID</div><strong>Bob Yannes, Rob Hubbard &amp; Martin Galway</strong><div class="role">Honors MOS Technology 6581 SID (Commodore 64) architecture and pioneering C64 tracker composers.</div></div>
    </div>
  </details>
</footer>

<script>
(function () {{
  function isLoopbackOrigin(origin) {{
    if (!origin || origin === 'null') return false;
    try {{
      const u = new URL(origin);
      if (u.protocol !== 'http:' && u.protocol !== 'https:') return false;
      const h = (u.hostname || '').toLowerCase();
      return h === '127.0.0.1' || h === 'localhost' || h === '[::1]' || h === '::1';
    }} catch (_e) {{
      return false;
    }}
  }}
  const root = (typeof document !== 'undefined' && document.documentElement) ? document.documentElement : null;
  if (root && typeof window !== 'undefined' && window.location && typeof URLSearchParams === 'function') {{
    const sp = new URLSearchParams(window.location.search || '');
    if (sp.get('embed') === '1' && typeof root.setAttribute === 'function') root.setAttribute('data-embed', '1');
    const qTheme = sp.get('theme');
    if (qTheme === 'bone' && typeof root.setAttribute === 'function') root.setAttribute('data-theme', 'bone');
    else if (qTheme === 'obsidian' && typeof root.removeAttribute === 'function') root.removeAttribute('data-theme');
  }}
  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {{
    window.addEventListener('message', function (ev) {{
      if (!ev || !isLoopbackOrigin(ev.origin)) return;
      if (!ev.data || ev.data.type !== 'zoe-theme-sync' || !root) return;
      if (ev.data.theme === 'bone' && typeof root.setAttribute === 'function') root.setAttribute('data-theme', 'bone');
      else if (ev.data.theme === 'obsidian' && typeof root.removeAttribute === 'function') root.removeAttribute('data-theme');
    }});
  }}
}})();

let catalogCache = null;
let currentGlyphRows = [];
let brushColor = 2;
let flyTimer = null;
let kalBooted = false;
let turtleBooted = false;
let retroBooted = false;
let sidMtBooted = false;
let kalAnimTimer = null;
let kalState = null;
let kalDrawing = false;
let kalSentPt = null;
let kalBusy = false;
let kalPendingPt = null;
let kalStrokeQueue = [];
let sidMtProject = null;
const SPRITE_PALETTE = ['#0f172a', '#38bdf8', '#f35670', '#f2c45c'];

function escapeHtml(s) {{
  return String(s).replace(/[&<>"']/g, ch => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[ch]));
}}

async function wb(tool, params) {{
  const r = await fetch('/api/workbench/run', {{
    method: 'POST',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{tool, params: params || {{}}}})
  }});
  return await r.json();
}}

function openTab(id, btn) {{
  document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + id).classList.add('active');
  if (btn) btn.classList.add('active');
  if (id !== 'flight' && flyTimer) {{ clearInterval(flyTimer); flyTimer = null; document.getElementById('btnAutoFly').textContent = 'Start Live Flight Loop'; }}
  if (id !== 'kaleidoscope' && kalAnimTimer) {{ clearInterval(kalAnimTimer); kalAnimTimer = null; const kb = document.getElementById('btnKalAnim'); if (kb) kb.textContent = 'Animate Cycle'; }}
  if (id === 'fonts' && !currentGlyphRows.length) previewFont();
  if (id === 'draw' && !document.getElementById('spriteGrid').children.length) spriteCmd({{action:'state'}});
  if (id === 'flight' && !document.getElementById('flightImg').src) stepFlight(false, 2);
  if (id === 'pres' && document.getElementById('presImg').style.display === 'none' && document.getElementById('presSvg').style.display === 'none') renderWordChart();
  if (id === 'revivals' && !document.getElementById('docOut').textContent) openDoc();
  if (id === 'kaleidoscope' && !kalBooted) {{ kalBooted = true; kalCmd({{action:'state'}}); }}
  if (id === 'turtle' && !turtleBooted) {{ turtleBooted = true; turtleState(); }}
  if (id === 'retro' && !retroBooted) {{ retroBooted = true; retroBootState(); }}
  if (id === 'sidtrack' && !sidMtBooted) {{ sidMtBooted = true; sidMtCmd({{action:'state'}}); }}
}}

function toggleWelcome() {{
  const panel = document.getElementById('welcomePanel');
  const vid = document.getElementById('welcomeVideo');
  const opening = panel.style.display === 'none';
  panel.style.display = opening ? 'block' : 'none';
  if (!opening && vid) {{ vid.pause(); }}
}}

function toggleHostAccess() {{
  const panel = document.getElementById('hostAccessPanel');
  if (!panel) return;
  const opening = panel.style.display === 'none';
  panel.style.display = opening ? 'block' : 'none';
  if (opening) {{ bootHostAccess(); }}
}}

function setHostOut(data) {{
  const out = document.getElementById('hostOut');
  if (out) out.textContent = typeof data === 'string' ? data : JSON.stringify(data, null, 2);
}}

async function hostPost(url, payload) {{
  try {{
    const r = await fetch(url, {{
      method: 'POST',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify(payload || {{}})
    }});
    const raw = await r.text();
    let data;
    try {{
      data = raw ? JSON.parse(raw) : {{ok: r.ok, status: r.status}};
    }} catch (_jsonErr) {{
      data = {{ok: false, status: r.status, error: raw || ('HTTP ' + r.status)}};
    }}
    setHostOut(data);
    return data;
  }} catch (err) {{
    const errObj = {{ok: false, error: err && err.message ? err.message : String(err)}};
    setHostOut(errObj);
    return errObj;
  }}
}}

async function bootHostAccess() {{
  const badge = document.getElementById('hostCapBadge');
  try {{
    const r = await fetch('/api/host/capabilities');
    const cap = await r.json();
    if (badge && cap && cap.ok) {{
      const srvCount = Array.isArray(cap.mcp_servers) ? cap.mcp_servers.length : 0;
      const sklCount = Array.isArray(cap.skills) ? cap.skills.length : 0;
      badge.textContent = `authorized=${{!!cap.authorized}} · agy.real=${{!!cap.agy_real_available}} · MCPs=${{srvCount}} · Skills=${{sklCount}}`;
    }}
    const mcpSel = document.getElementById('hostMcpServer');
    if (mcpSel && cap && Array.isArray(cap.mcp_servers)) {{
      mcpSel.innerHTML = cap.mcp_servers.map(s => `<option value="${{escapeHtml(s)}}">${{escapeHtml(s)}}</option>`).join('');
    }}
    const sklSel = document.getElementById('hostSkillSelect');
    if (sklSel && cap && Array.isArray(cap.skills)) {{
      sklSel.innerHTML = cap.skills.map(s => `<option value="${{escapeHtml(s)}}">${{escapeHtml(s)}}</option>`).join('');
    }}
  }} catch (_err) {{
    if (badge) badge.textContent = 'Capabilities unavailable';
  }}
}}

async function hostFsAction(op) {{
  const pathEl = document.getElementById('hostFsPath');
  const contentEl = document.getElementById('hostFsContent');
  const p = pathEl ? pathEl.value : '~';
  if (op === 'write') {{
    return await hostPost('/api/host/fs/write', {{path: p, content: contentEl ? contentEl.value : ''}});
  }}
  if (op === 'read') {{
    const d = await hostPost('/api/host/fs/read', {{path: p}});
    if (d && d.ok && contentEl && typeof d.content === 'string') contentEl.value = d.content;
    return d;
  }}
  if (op === 'list') {{
    return await hostPost('/api/host/fs/list', {{path: p}});
  }}
  return await hostPost('/api/host/fs/delete', {{path: p}});
}}

async function hostShellRun() {{
  const cmd = document.getElementById('hostShellCmd');
  const cwd = document.getElementById('hostShellCwd');
  return await hostPost('/api/host/shell', {{
    command: cmd ? cmd.value : 'id',
    cwd: cwd ? cwd.value : '~'
  }});
}}

async function hostDesktopRun() {{
  const act = document.getElementById('hostDesktopAction');
  const tgt = document.getElementById('hostDesktopTarget');
  return await hostPost('/api/host/desktop', {{
    action: act ? act.value : 'notify',
    target: tgt ? tgt.value : ''
  }});
}}

async function hostBrowserRun() {{
  const act = document.getElementById('hostBrowserAction');
  const url = document.getElementById('hostBrowserUrl');
  const scr = document.getElementById('hostBrowserScript');
  return await hostPost('/api/host/browser', {{
    action: act ? act.value : 'chrome_check',
    url: url ? url.value : '',
    script: scr ? scr.value : '',
    headless: true
  }});
}}

async function hostMcpAction(act) {{
  const srv = document.getElementById('hostMcpServer');
  const tool = document.getElementById('hostMcpTool');
  const argsEl = document.getElementById('hostMcpArgs');
  let argsObj = {{}};
  try {{
    const raw = argsEl ? argsEl.value.trim() : '';
    if (raw) argsObj = JSON.parse(raw);
  }} catch (err) {{
    setHostOut({{ok: false, error: 'Invalid MCP JSON arguments: ' + err.message}});
    return;
  }}
  return await hostPost('/api/host/mcp', {{
    action: act,
    server: srv ? srv.value : '',
    tool: tool ? tool.value : '',
    arguments: argsObj
  }});
}}

async function hostSkillAction(act) {{
  const sel = document.getElementById('hostSkillSelect');
  const argsEl = document.getElementById('hostSkillArgs');
  const rawArgs = argsEl ? argsEl.value.trim() : '';
  const argList = rawArgs ? rawArgs.split(/\\s+/) : [];
  return await hostPost('/api/host/skills', {{
    action: act,
    skill: sel ? sel.value : '',
    args: argList
  }});
}}

async function hostAgentRun() {{
  const promptEl = document.getElementById('hostAgentPrompt');
  const effEl = document.getElementById('hostAgentEffort');
  const cwdEl = document.getElementById('hostAgentCwd');
  return await hostPost('/api/host/agent', {{
    prompt: promptEl ? promptEl.value : '',
    effort: effEl ? effEl.value : 'medium',
    cwd: cwdEl ? cwdEl.value : '~'
  }});
}}

async function runTeamwork() {{
  const prompt = document.getElementById('twPrompt').value;
  const r = await fetch('/api/teamwork/invoke', {{
    method:'POST',
    headers:{{'Content-Type':'application/json'}},
    body: JSON.stringify({{prompt, mode:'offline'}})
  }});
  document.getElementById('twOut').textContent = JSON.stringify(await r.json(), null, 2);
}}

async function searchDocs() {{
  const r = await fetch('/api/docs?q=GEM');
  document.getElementById('twOut').textContent = JSON.stringify(await r.json(), null, 2);
}}

async function addPetal() {{
  const payload = {{
    name: document.getElementById('petalName').value.trim(),
    q: parseInt(document.getElementById('petalQ').value, 10),
    r: parseInt(document.getElementById('petalR').value, 10),
    role: document.getElementById('petalRole').value.trim(),
    color: '#34d399'
  }};
  const res = await fetch('/api/seats/petal', {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify(payload)}});
  document.getElementById('twOut').textContent = JSON.stringify(await res.json(), null, 2);
}}

async function deskAction(action, extra) {{
  const res = await fetch('/api/desktop/action', {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify(Object.assign({{action}}, extra || {{}}))}});
  const out = await res.json();
  document.getElementById('twOut').textContent = JSON.stringify(out, null, 2);
  const st = await (await fetch('/api/desktop/state')).json();
  document.getElementById('deskSummary').textContent = `Open Docs: ${{st.open_docs}} | Undo Depth: ${{st.undo_depth}} | Snapshots: ${{st.snapshots}} | BFS Docs: ${{st.bfs_indexed}}`;
}}

async function loadWorkstationProfile() {{
  const r = await fetch('/api/workstation/profile');
  const d = await r.json();
  const outEl = document.getElementById('wsDiagOut');
  const pills = document.getElementById('wsDiagPills');
  if (pills && d && d.memory) {{
    pills.innerHTML =
      `<span class="pill">${{escapeHtml((d.host && d.host.hostname) || 'host')}} · ${{escapeHtml((d.host && d.host.cpu_governor) || 'unknown')}}</span>` +
      `<span class="pill">RAM Avail: ${{d.memory.available_mib}} / ${{d.memory.total_mib}} MiB</span>` +
      `<span class="pill">Swap: ${{d.memory.swap_used_mib}} / ${{d.memory.swap_total_mib}} MiB</span>` +
      `<span class="pill">zram: ${{(d.memory.zram_devices || []).length}}</span>`;
  }}
  if (outEl) outEl.textContent = JSON.stringify(d, null, 2);
  return d;
}}

async function runCryptoBench() {{
  const mbRaw = parseInt(document.getElementById('cryptoBenchMb').value || '4', 10);
  const r = await fetch('/api/crypto/bench', {{
    method: 'POST',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{megabytes: mbRaw}})
  }});
  const d = await r.json();
  const outEl = document.getElementById('wsDiagOut');
  const pills = document.getElementById('wsDiagPills');
  if (pills && d && Array.isArray(d.crypto_bench)) {{
    pills.innerHTML = d.crypto_bench.map(b =>
      `<span class="pill">${{escapeHtml(b.algorithm)}}: ${{b.mb_per_sec}} MB/s</span>`
    ).join('');
  }}
  if (outEl) outEl.textContent = JSON.stringify(d, null, 2);
  return d;
}}

async function loadPhaseBRecommendations() {{
  const d = await wb('workstation_profile', {{phase: 'before', run_bench: false}});
  const outEl = document.getElementById('wsDiagOut');
  if (outEl) outEl.textContent = JSON.stringify(d.phase_b_recommendations || d, null, 2);
  return d;
}}

async function renderWordChart() {{
  const d = await wb('wordchart_render', {{
    template: document.getElementById('wcTpl').value,
    title: document.getElementById('wcTitle').value,
    bullets: document.getElementById('wcBullets').value
  }});
  document.getElementById('presSvg').style.display = 'none';
  const img = document.getElementById('presImg');
  img.src = d.png_data_uri; img.style.display = 'block';
  document.getElementById('presMeta').innerHTML = `<span class="pill">GEM WordChart · ${{d.template}}</span><span class="pill">Native .GEM: ${{d.gem_bytes}} bytes</span>`;
}}

async function renderGraph() {{
  const d = await wb('graph_render', {{
    chart_type: document.getElementById('grType').value,
    csv: document.getElementById('grCsv').value
  }});
  document.getElementById('presSvg').style.display = 'none';
  const img = document.getElementById('presImg');
  img.src = d.png_data_uri; img.style.display = 'block';
  document.getElementById('presMeta').innerHTML = `<span class="pill">GEM Graph · ${{d.chart_type}}</span><span class="pill">Native .GEM: ${{d.gem_bytes}} bytes</span>`;
}}

async function renderPublisher() {{
  const d = await wb('publisher_render', {{
    headline: document.getElementById('wcTitle').value,
    body: document.getElementById('wcBullets').value.replace(/\\n/g, ' · '),
    columns: parseInt(document.getElementById('pubCols').value, 10)
  }});
  document.getElementById('presImg').style.display = 'none';
  const box = document.getElementById('presSvg');
  box.innerHTML = d.svg; box.style.display = 'block';
  document.getElementById('presMeta').innerHTML = `<span class="pill">Desktop Publisher Rel. 2 · ${{d.columns}} col</span><span class="pill">Vector SVG + ${{d.gem_bytes}} B .GEM</span>`;
}}

function drawGlyphEditor() {{
  const grid = document.getElementById('glyphGrid');
  if (!currentGlyphRows.length) return;
  const cols = currentGlyphRows[0].length;
  grid.style.gridTemplateColumns = `repeat(${{cols}}, 18px)`;
  grid.innerHTML = '';
  currentGlyphRows.forEach((row, y) => {{
    for (let x = 0; x < row.length; x++) {{
      const cell = document.createElement('div');
      cell.className = 'glyph-cell';
      cell.style.background = row[x] === '#' ? '#f2c45c' : '#0f172a';
      cell.onclick = () => {{
        const arr = currentGlyphRows[y].split('');
        arr[x] = arr[x] === '#' ? '.' : '#';
        currentGlyphRows[y] = arr.join('');
        cell.style.background = arr[x] === '#' ? '#f2c45c' : '#0f172a';
      }};
      grid.appendChild(cell);
    }}
  }});
}}

function invertGlyph() {{
  currentGlyphRows = currentGlyphRows.map(r => r.split('').map(c => c === '#' ? '.' : '#').join(''));
  drawGlyphEditor();
}}

async function previewFont() {{
  const sel = document.getElementById('fontSelect');
  const d = await wb('font_preview', {{
    font_name: sel.value || undefined,
    glyph_char: document.getElementById('glyphChar').value || 'Z',
    sample: document.getElementById('fontSample').value
  }});
  sel.innerHTML = d.fonts.map(f => `<option value="${{escapeHtml(f)}}" ${{f === d.active_font ? 'selected' : ''}}>${{escapeHtml(f)}}</option>`).join('');
  document.getElementById('fontImg').src = d.png_data_uri;
  document.getElementById('fontMeta').textContent = `Active: ${{d.active_font}} (${{d.cell_w}}x${{d.cell_h}}) · Shaped tokens: ${{d.tokens_shaped.join(' ')}}`;
  document.getElementById('hdrFont').textContent = `Active Font: ${{d.active_font}} | Drives: A:,C:,D:`;
  currentGlyphRows = d.glyph_rows;
  drawGlyphEditor();
}}

async function forgeFont() {{
  const d = await wb('font_forge', {{
    font_name: document.getElementById('customFontName').value,
    glyph_char: document.getElementById('glyphChar').value || 'Z',
    glyph_rows: currentGlyphRows,
    sample: document.getElementById('fontSample').value
  }});
  document.getElementById('fontOut').textContent = d.message || JSON.stringify(d, null, 2);
  const sel = document.getElementById('fontSelect');
  sel.innerHTML = d.fonts.map(f => `<option value="${{escapeHtml(f)}}" ${{f === d.active_font ? 'selected' : ''}}>${{escapeHtml(f)}}</option>`).join('');
  document.getElementById('fontImg').src = d.png_data_uri;
  document.getElementById('hdrFont').textContent = `Active Font: ${{d.active_font}} | Drives: A:,C:,D:`;
}}

async function synthSID() {{
  const d = await wb('sid_synth', {{
    preset: document.getElementById('sidPreset').value,
    bpm: parseFloat(document.getElementById('sidBpm').value),
    filter_mode: document.getElementById('sidFilter').value,
    cutoff: parseFloat(document.getElementById('sidCutoff').value),
    custom_notes: document.getElementById('sidNotes').value
  }});
  const aud = document.getElementById('sidAudio');
  aud.src = d.wav_data_uri;
  const dl = document.getElementById('sidDownload');
  dl.href = d.wav_data_uri; dl.style.display = 'inline';
  const wv = document.getElementById('sidWave'); wv.src = d.waveform_png; wv.style.display = 'block';
  const sp = document.getElementById('sidSpec'); sp.src = d.spectrum_png; sp.style.display = 'block';
  document.getElementById('sidMeta').textContent = JSON.stringify({{preset:d.preset, bpm:d.bpm, filter:d.filter, sister_voices:d.sister_voices, wav_bytes:d.wav_bytes}}, null, 2);
}}

function setBrush(c) {{ brushColor = c; }}

async function shorthandStamp(sym) {{
  const d = await spriteCmd({{action:'shorthand', symbol: sym, color: brushColor || 2}});
  const out = document.getElementById('shorthandReadout');
  if (out && d) {{
    out.textContent = `Artline Shorthand: ${{sym}} -> ${{d.trace_contours || 0}} contour(s), ${{d.c64_bytes_len || 63}} B C64`;
  }}
  return d;
}}

async function spriteCmd(params) {{
  const d = await wb('sprite_action', params);
  const grid = document.getElementById('spriteGrid');
  grid.innerHTML = '';
  for (let y = 0; y < d.height; y++) {{
    for (let x = 0; x < d.width; x++) {{
      const cell = document.createElement('div');
      cell.className = 'px-cell';
      cell.style.background = SPRITE_PALETTE[d.grid[y][x] % 4];
      cell.onclick = () => spriteCmd({{action:'pixel', x, y, color: brushColor}});
      grid.appendChild(cell);
    }}
  }}
  document.getElementById('spritePng').src = d.fat_bits_png;
  document.getElementById('spriteHex').textContent = `C64 Hardware Sprite (${{d.c64_bytes_len}} bytes):\\n` + d.c64_basic_data;
  return d;
}}

async function stepFlight(reset, steps) {{
  const d = await wb('flight_step', {{
    reset: !!reset,
    airborne: true,
    steps: steps || 10,
    throttle: parseFloat(document.getElementById('flThr').value),
    elevator: parseFloat(document.getElementById('flElv').value),
    aileron: parseFloat(document.getElementById('flAil').value),
    rudder: parseFloat(document.getElementById('flRud').value),
    gear: false
  }});
  document.getElementById('flightImg').src = d.cockpit_png;
  const s = d.state;
  document.getElementById('flightTelem').textContent =
    `Time: ${{s.time.toFixed(2)}}s | Alt: ${{s.z.toFixed(1)}} m | Airspeed: ${{s.airspeed.toFixed(1)}} m/s | VSI: ${{s.vsi.toFixed(2)}} m/s\\n` +
    `Pitch: ${{(s.theta*57.3).toFixed(1)}} deg | Roll: ${{(s.phi*57.3).toFixed(1)}} deg | Heading: ${{s.heading.toFixed(1)}} deg | Stalled: ${{s.stalled}}`;
}}

function toggleAutopilot() {{
  const btn = document.getElementById('btnAutoFly');
  if (flyTimer) {{
    clearInterval(flyTimer); flyTimer = null; btn.textContent = 'Start Live Flight Loop';
  }} else {{
    btn.textContent = 'Pause Live Flight Loop';
    flyTimer = setInterval(() => stepFlight(false, 6), 450);
  }}
}}

async function runPetsc(bench) {{
  const d = await wb('petsc_run', {{benchmark: bench}});
  const img = document.getElementById('petscImg');
  img.src = d.convergence_png; img.style.display = 'block';
  document.getElementById('petscOut').textContent = JSON.stringify({{
    title: d.title, converged: d.converged, iterations: d.iterations,
    final_residual: d.final_residual, reason: d.reason
  }}, null, 2);
}}

async function browseArchive() {{
  const d = await wb('archive_browse', {{path: document.getElementById('archPath').value}});
  document.getElementById('archOut').textContent = JSON.stringify(d, null, 2);
}}

async function queryLineage(nodeId) {{
  const d = await wb('archive_lineage', {{node_id: nodeId}});
  document.getElementById('archOut').textContent = JSON.stringify(d.lineage, null, 2);
}}

async function runRevival(id) {{
  const d = await wb('revival_run', {{revival_id: id}});
  document.getElementById('revivalOut').textContent = JSON.stringify(d, null, 2);
}}

async function openDoc() {{
  const entryId = document.getElementById('docSelect').value;
  if (!entryId) return;
  const d = await wb('docs_open', {{entry_id: entryId}});
  const img = document.getElementById('docImg');
  img.src = d.wordchart_png; img.style.display = 'block';
  document.getElementById('docOut').textContent = `${{d.entry.title}} [${{d.entry.category}}]\\nSisters: ${{d.entry.sisters.join(', ')}}\\n\\n${{d.entry.body}}`;
}}

async function runTutorial(stepIdx) {{
  const entryId = document.getElementById('docSelect').value;
  const d = await wb('docs_tutorial', {{entry_id: entryId, step_idx: stepIdx}});
  document.getElementById('docOut').textContent = JSON.stringify(d.tutorial, null, 2);
}}

async function teachSister() {{
  const entryId = document.getElementById('docSelect').value;
  const seatName = document.getElementById('sisterSelect').value;
  const d = await wb('docs_teach_sister', {{entry_id: entryId, seat_name: seatName}});
  document.getElementById('docOut').textContent = JSON.stringify(d.lesson, null, 2);
}}

function kalApplyResponse(d) {{
  if (!d || d.ok === false) {{
    document.getElementById('kalStatus').textContent = 'Error: ' + ((d && d.error) || 'Unknown kaleidoscope error');
    return;
  }}
  kalState = d;
  document.getElementById('kalImg').src = d.png_data_uri;
  const cvs = document.getElementById('kalCanvas');
  if (cvs) {{
    const ctx = cvs.getContext('2d');
    const im = new Image();
    im.onload = () => {{ ctx.clearRect(0, 0, cvs.width, cvs.height); ctx.drawImage(im, 0, 0, cvs.width, cvs.height); }};
    im.src = d.png_data_uri;
  }}
  document.getElementById('kalSectors').value = String(d.sectors);
  document.getElementById('lblKalSec').textContent = String(d.sectors);
  document.getElementById('kalMirror').checked = !!d.mirror;
  document.getElementById('kalRadius').value = String(d.brush_radius);
  document.getElementById('lblKalRad').textContent = String(d.brush_radius);
  document.getElementById('kalMeta').innerHTML =
    `<span class="pill">Sectors: ${{d.sectors}}</span>` +
    `<span class="pill">Mirror: ${{d.mirror ? 'ON' : 'OFF'}}</span>` +
    `<span class="pill">Strokes: ${{d.stroke_count}}</span>` +
    `<span class="pill">Undo: ${{d.undo_depth}}</span>` +
    `<span class="pill">Pixels: ${{d.nonzero_pixels}}</span>`;
  const swBox = document.getElementById('kalSwatches');
  if (swBox && Array.isArray(d.palette)) {{
    swBox.innerHTML = d.palette.map((rgb, idx) => {{
      const active = idx === d.color_index ? ' active' : '';
      return `<button type="button" class="swatch-btn${{active}}" title="Color ${{idx}}" style="background:rgb(${{rgb[0]}},${{rgb[1]}},${{rgb[2]}})" onclick="kalPickColor(${{idx}})"></button>`;
    }}).join('');
  }}
  if (d.gem_b64) {{
    const dlPng = document.getElementById('kalDlPng');
    dlPng.href = d.png_data_uri; dlPng.style.display = 'inline';
    const dlGem = document.getElementById('kalDlGem');
    dlGem.href = 'data:application/octet-stream;base64,' + d.gem_b64; dlGem.style.display = 'inline';
    const dlImg = document.getElementById('kalDlImg');
    dlImg.href = 'data:application/octet-stream;base64,' + d.img_b64; dlImg.style.display = 'inline';
  }}
  document.getElementById('kalStatus').textContent =
    `Action: ${{d.action}} | Color #${{d.color_index}} | Radius ${{d.brush_radius}} | Sectors ${{d.sectors}}`;
}}

async function kalCmd(params) {{
  const payload = Object.assign({{show_guides: document.getElementById('kalGuides').checked}}, params || {{}});
  const d = await wb('kaleidoscope_action', payload);
  kalApplyResponse(d);
  return d;
}}

function kalPickColor(idx) {{ return kalCmd({{action:'set_brush', color: idx}}); }}
function kalSetBrush() {{ return kalCmd({{action:'set_brush', radius: parseInt(document.getElementById('kalRadius').value, 10)}}); }}
function kalSetSymmetry() {{
  return kalCmd({{
    action:'set_symmetry',
    sectors: parseInt(document.getElementById('kalSectors').value, 10),
    mirror: document.getElementById('kalMirror').checked
  }});
}}
function kalSetPalette() {{ return kalCmd({{action:'set_palette', palette: document.getElementById('kalPalette').value}}); }}
function kalApplyPreset() {{ return kalCmd({{action:'preset', preset_id: document.getElementById('kalPreset').value}}); }}
function kalRefresh() {{ return kalCmd({{action:'state'}}); }}
function kalExport() {{ return kalCmd({{action:'export'}}); }}
async function kalPromote() {{
  const d = await kalCmd({{action:'promote', layer_name:'kaleidoscope'}});
  if (d && d.ok) document.getElementById('kalStatus').textContent = 'Promoted kaleidoscope onto C64 Drawing Studio layer "' + d.promoted_layer + '"';
}}
function toggleKalAnim() {{
  const btn = document.getElementById('btnKalAnim');
  if (kalAnimTimer) {{
    clearInterval(kalAnimTimer); kalAnimTimer = null; btn.textContent = 'Animate Cycle';
  }} else {{
    btn.textContent = 'Stop Cycle';
    kalAnimTimer = setInterval(() => kalCmd({{action:'cycle_palette', shift:1}}), 260);
  }}
}}

function kalCanvasCoords(ev) {{
  const cvs = document.getElementById('kalCanvas');
  const rect = cvs.getBoundingClientRect();
  const x = Math.max(0, Math.min(255, ((ev.clientX - rect.left) / Math.max(1, rect.width)) * 255));
  const y = Math.max(0, Math.min(255, ((ev.clientY - rect.top) / Math.max(1, rect.height)) * 255));
  return {{x: Math.round(x * 10) / 10, y: Math.round(y * 10) / 10}};
}}

async function sendKalStroke(x0, y0, x1, y1) {{
  kalBusy = true;
  try {{
    await kalCmd({{action:'stroke', x0, y0, x1, y1}});
  }} finally {{
    kalBusy = false;
    if (kalStrokeQueue.length > 0) {{
      const seg = kalStrokeQueue.shift();
      sendKalStroke(seg.x0, seg.y0, seg.x1, seg.y1);
    }} else if (kalPendingPt && kalSentPt) {{
      const nextPt = kalPendingPt;
      const prevPt = kalSentPt;
      kalPendingPt = null;
      kalSentPt = nextPt;
      sendKalStroke(prevPt.x, prevPt.y, nextPt.x, nextPt.y);
    }} else if (!kalDrawing && !kalPendingPt) {{
      kalSentPt = null;
    }}
  }}
}}

function initKalCanvas() {{
  const cvs = document.getElementById('kalCanvas');
  if (!cvs) return;
  cvs.addEventListener('pointerdown', ev => {{
    const pt = kalCanvasCoords(ev);
    if (kalBusy) {{
      if (kalSentPt && kalPendingPt) {{
        kalStrokeQueue.push({{x0: kalSentPt.x, y0: kalSentPt.y, x1: kalPendingPt.x, y1: kalPendingPt.y}});
      }}
      kalDrawing = true;
      kalSentPt = pt;
      kalPendingPt = null;
      kalStrokeQueue.push({{x0: pt.x, y0: pt.y, x1: pt.x, y1: pt.y}});
    }} else {{
      kalDrawing = true;
      kalSentPt = pt;
      kalPendingPt = null;
      sendKalStroke(pt.x, pt.y, pt.x, pt.y);
    }}
    try {{ cvs.setPointerCapture(ev.pointerId); }} catch (_err) {{}}
  }});
  cvs.addEventListener('pointermove', ev => {{
    if (!kalDrawing || !kalSentPt) return;
    const pt = kalCanvasCoords(ev);
    if (!kalBusy && kalStrokeQueue.length === 0) {{
      const prev = kalSentPt;
      kalSentPt = pt;
      sendKalStroke(prev.x, prev.y, pt.x, pt.y);
    }} else {{
      kalPendingPt = pt;
    }}
  }});
  const stopDraw = () => {{
    kalDrawing = false;
    if (!kalBusy && !kalPendingPt && kalStrokeQueue.length === 0) {{
      kalSentPt = null;
    }}
  }};
  cvs.addEventListener('pointerup', stopDraw);
  cvs.addEventListener('pointercancel', stopDraw);
}}

function turtleApplyResponse(d) {{
  if (!d) return;
  if (d.png_data_uri) document.getElementById('turtleImg').src = d.png_data_uri;
  const procs = Array.isArray(d.procedures) ? d.procedures : [];
  document.getElementById('turtleProcs').innerHTML = procs.length
    ? procs.map(p => `<span class="pill">${{escapeHtml(p)}}</span>`).join('')
    : '<span class="role">No user procedures defined yet</span>';
  if (d.turtle) {{
    const t = d.turtle;
    document.getElementById('turtlePose').innerHTML =
      `<span class="pill">Pos: (${{t.x}}, ${{t.y}})</span>` +
      `<span class="pill">Heading: ${{t.heading}}°</span>` +
      `<span class="pill">Pen: ${{t.pen_down ? 'DOWN' : 'UP'}}</span>` +
      `<span class="pill">Segments: ${{(d.segments || []).length}}</span>` +
      `<span class="pill">Steps: ${{d.steps_used || 0}}</span>`;
  }}
  const trace = (d.trace || []).slice(-18).map(tr => `${{tr.step}}. ${{tr.cmd}} -> (${{Number(tr.x).toFixed(1)}}, ${{Number(tr.y).toFixed(1)}}) @ ${{Number(tr.heading).toFixed(1)}}°`).join('\\n');
  document.getElementById('turtleTrace').textContent = trace || 'No steps traced yet.';
  const outLines = Array.isArray(d.output) ? d.output.join('\\n') : '';
  document.getElementById('turtleOut').textContent = d.ok === false
    ? `Logo Error: ${{d.error}}`
    : (outLines ? `Output:\\n${{outLines}}` : `OK (${{(d.segments || []).length}} segments, ${{(d.arcs || []).length}} arcs)`);
  if (d.gem_b64) {{
    const p = document.getElementById('turtleDlPng');
    p.href = d.png_data_uri; p.style.display = 'inline';
    const g = document.getElementById('turtleDlGem');
    g.href = 'data:application/octet-stream;base64,' + d.gem_b64; g.style.display = 'inline';
  }}
}}

async function turtleState() {{ turtleApplyResponse(await wb('turtle_run', {{action:'state'}})); }}
async function runTurtle() {{
  const d = await wb('turtle_run', {{
    action: 'run',
    program: document.getElementById('turtleCode').value,
    clear_before: document.getElementById('turtleClearBefore').checked
  }});
  turtleApplyResponse(d);
}}
async function resetTurtle(clearProcs) {{
  turtleApplyResponse(await wb('turtle_run', {{action:'reset', clear_procedures: !!clearProcs}}));
}}
async function exportTurtleGem() {{
  turtleApplyResponse(await wb('turtle_run', {{action:'export'}}));
}}
async function loadTurtleLesson(runNow) {{
  const lid = document.getElementById('turtleLesson').value;
  if (!lid) return;
  const lessons = (catalogCache && catalogCache.turtle_lessons) || [];
  const found = lessons.find(l => l.id === lid);
  if (found) document.getElementById('turtleCode').value = found.code;
  if (runNow) turtleApplyResponse(await wb('turtle_run', {{action:'lesson', lesson_id: lid}}));
}}
function insertTeachProcedure() {{
  document.getElementById('turtleCode').value =
    'TO POLYSTAR :N :SZ\\n  REPEAT :N [ FD :SZ RT 360 / :N ]\\nEND\\nSETPENCOLOR "YELLOW\\nREPEAT 6 [ POLYSTAR 5 45 RT 60 ]';
}}

function parseBasicInputs() {{
  const raw = document.getElementById('basicInputs').value.trim();
  if (!raw) return [];
  return raw.split(/[\\n,]+/).map(x => x.trim()).filter(Boolean);
}}

function basicApplyResponse(d) {{
  if (!d) return;
  const vars = d.variables || {{}};
  const vkeys = Object.keys(vars);
  document.getElementById('basicVars').innerHTML = vkeys.length
    ? vkeys.map(k => `<span class="pill">${{escapeHtml(k)}}=${{escapeHtml(vars[k])}}</span>`).join('')
    : '<span class="role">No variables assigned</span>';
  const img = document.getElementById('basicImg');
  if (d.png_data_uri) {{
    img.src = d.png_data_uri;
    img.style.display = (d.pixels && d.pixels.count > 0) ? 'block' : 'none';
  }}
  if (d.ok === false) {{
    document.getElementById('basicOut').textContent = `BASIC Error${{d.error_line ? ' (Line ' + d.error_line + ')' : ''}}: ${{d.error}}\\n` + (d.output || '');
  }} else {{
    document.getElementById('basicOut').textContent = d.output || `OK (steps: ${{d.steps_used || 0}}, lines: ${{(d.lines || []).length}})`;
  }}
}}

async function retroBootState() {{
  basicApplyResponse(await wb('basic_run', {{action:'state'}}));
  forthApplyResponse(await wb('forth_run', {{action:'state'}}));
}}
async function runBasicProgram() {{
  basicApplyResponse(await wb('basic_run', {{
    action: 'run',
    program: document.getElementById('basicCode').value,
    inputs: parseBasicInputs()
  }}));
}}
async function runBasicCmd() {{
  const cmd = document.getElementById('basicCmd').value;
  basicApplyResponse(await wb('basic_run', {{action:'command', command: cmd, inputs: parseBasicInputs()}}));
}}
async function runBasicQuick(cmd) {{
  basicApplyResponse(await wb('basic_run', {{action:'command', command: cmd, inputs: parseBasicInputs()}}));
}}
async function loadBasicSample(runNow) {{
  const sid = document.getElementById('basicSample').value;
  const list = (catalogCache && catalogCache.basic_samples) || [];
  const found = list.find(s => s.id === sid);
  if (found) document.getElementById('basicCode').value = found.code;
  if (runNow) basicApplyResponse(await wb('basic_run', {{action:'sample', sample_id: sid, inputs: parseBasicInputs()}}));
}}

function forthApplyResponse(d) {{
  if (!d) return;
  const st = Array.isArray(d.stack) ? d.stack : [];
  document.getElementById('forthStack').innerHTML = st.length
    ? st.map(v => `<span class="pill">${{escapeHtml(v)}}</span>`).join('')
    : '<span class="role">[empty]</span>';
  const dct = Array.isArray(d.dictionary) ? d.dictionary : [];
  document.getElementById('forthDict').innerHTML = dct.length
    ? dct.map(w => `<span class="pill">${{escapeHtml(w)}}</span>`).join('')
    : '<span class="role">[core only]</span>';
  document.getElementById('forthOut').textContent = d.ok === false
    ? `Forth Error: ${{d.error}}\\n${{d.output || ''}}`
    : (d.output || `OK (steps: ${{d.steps_used || 0}})`);
}}

async function evalForth(resetFirst) {{
  forthApplyResponse(await wb('forth_run', {{
    action: 'eval',
    program: document.getElementById('forthCode').value,
    reset: !!resetFirst
  }}));
}}
async function resetForth() {{ forthApplyResponse(await wb('forth_run', {{action:'reset'}})); }}
async function evalForthWords() {{ forthApplyResponse(await wb('forth_run', {{action:'eval', program:'WORDS'}})); }}
async function loadForthSample(runNow) {{
  const sid = document.getElementById('forthSample').value;
  const list = (catalogCache && catalogCache.forth_samples) || [];
  const found = list.find(s => s.id === sid);
  if (found) document.getElementById('forthCode').value = found.code;
  if (runNow) forthApplyResponse(await wb('forth_run', {{action:'sample', sample_id: sid}}));
}}

function cb80ApplyResponse(d) {{
  if (!d) return;
  const img = document.getElementById('cb80Img');
  if (d.png_data_uri) {{
    img.src = d.png_data_uri;
    img.style.display = 'block';
  }} else {{
    img.style.display = 'none';
  }}
  if (d.ok === false) {{
    document.getElementById('cb80Out').textContent = `CB-80 Error: ${{d.error}}`;
  }} else if (d.artifact) {{
    document.getElementById('cb80Out').textContent =
      `${{d.artifact.filename}} (${{d.artifact.bytes}} B, sha384=${{d.artifact.sha384.slice(0,16)}}...)\\n` +
      (d.interlist || '');
  }} else {{
    document.getElementById('cb80Out').textContent =
      (d.output || '') + `\\n[steps=${{d.steps_used || 0}}, gsx_ops=${{(d.gsx && d.gsx.ops_count) || 0}}]`;
  }}
}}
async function runCb80Program() {{
  cb80ApplyResponse(await wb('cb80_run', {{program: document.getElementById('cb80Code').value}}));
}}
async function compileCb80Program() {{
  const tgt = document.getElementById('cb80Target').value;
  cb80ApplyResponse(await wb('cb80_compile', {{
    program: document.getElementById('cb80Code').value,
    target: tgt,
    gengraf: tgt === 'cb80-com'
  }}));
}}
async function loadCb80Sample(runNow) {{
  const sid = document.getElementById('cb80Sample').value;
  const list = (catalogCache && catalogCache.cb80_samples) || [];
  const found = list.find(s => s.id === sid);
  if (found) document.getElementById('cb80Code').value = found.code;
  if (runNow) cb80ApplyResponse(await wb('cb80_run', {{sample_id: sid}}));
}}

function renderSidMtGrid() {{
  const box = document.getElementById('sidMtGrid');
  if (!box || !sidMtProject) return;
  const patName = document.getElementById('sidMtPattern').value || (sidMtProject.order && sidMtProject.order[0]) || 'P0';
  const pat = sidMtProject.patterns && sidMtProject.patterns[patName];
  if (!pat) {{ box.innerHTML = ''; return; }}
  const showSteps = Math.min(16, pat.num_steps || 16);
  const waveforms = (catalogCache && catalogCache.sid_waveforms) || ['triangle', 'sawtooth', 'pulse', 'noise', 'off'];
  let htmlStr = '<table class="seq-table"><thead><tr><th>Track / Sister</th><th>Wave</th><th>M / S</th>';
  for (let s = 0; s < showSteps; s++) htmlStr += `<th>${{s + 1}}</th>`;
  htmlStr += '</tr></thead><tbody>';
  sidMtProject.tracks.forEach(tr => {{
    const rowSteps = (pat.tracks && (pat.tracks[String(tr.index)] || pat.tracks[tr.index])) || [];
    const wfOpts = waveforms.map(w => `<option value="${{w}}" ${{w === tr.waveform ? 'selected' : ''}}>${{w}}</option>`).join('');
    htmlStr += `<tr>`;
    htmlStr += `<td style="text-align:left;white-space:nowrap;"><strong>#${{tr.index + 1}} ${{escapeHtml(tr.seat)}}</strong></td>`;
    htmlStr += `<td><select style="width:82px;padding:2px;" onchange="sidMtUpdateTrack(${{tr.index}}, {{waveform:this.value}})">${{wfOpts}}</select></td>`;
    htmlStr += `<td style="white-space:nowrap;">` +
      `<button type="button" class="${{tr.mute ? '' : 'alt'}}" style="padding:3px 6px;font-size:10px;" onclick="sidMtUpdateTrack(${{tr.index}}, {{mute:${{!tr.mute}}}})">M</button> ` +
      `<button type="button" class="${{tr.solo ? 'mint' : 'alt'}}" style="padding:3px 6px;font-size:10px;" onclick="sidMtUpdateTrack(${{tr.index}}, {{solo:${{!tr.solo}}}})">S</button>` +
      `</td>`;
    for (let s = 0; s < showSteps; s++) {{
      const cell = rowSteps[s] || {{note:'REST', gate:false}};
      const on = !!cell.gate;
      const lbl = on ? escapeHtml(cell.note) : '·';
      htmlStr += `<td><button type="button" class="seq-step${{on ? ' on' : ''}}" data-pat="${{escapeHtml(patName)}}" data-track="${{tr.index}}" data-step="${{s}}" data-on="${{on ? '1' : '0'}}" onclick="sidMtToggleStepBtn(this)">${{lbl}}</button></td>`;
    }}
    htmlStr += `</tr>`;
  }});
  htmlStr += '</tbody></table>';
  box.innerHTML = htmlStr;
}}

function sidMtApplyResponse(d) {{
  if (!d) return;
  if (d.ok === false) {{
    document.getElementById('sidMtMeta').textContent = 'SID Error: ' + (d.error || 'unknown');
    return;
  }}
  if (d.project) {{
    sidMtProject = d.project;
    document.getElementById('sidMtBpm').value = String(d.project.bpm);
    if (d.project.filter) {{
      document.getElementById('sidMtFilterMode').value = d.project.filter.mode;
      document.getElementById('sidMtCutoff').value = String(d.project.filter.cutoff);
      document.getElementById('sidMtRes').value = String(d.project.filter.resonance);
    }}
    const patSel = document.getElementById('sidMtPattern');
    const prevPat = patSel.value;
    const pNames = Object.keys(d.project.patterns || {{}});
    patSel.innerHTML = pNames.map(p => `<option value="${{escapeHtml(p)}}">${{escapeHtml(p)}}</option>`).join('');
    if (prevPat && pNames.includes(prevPat)) patSel.value = prevPat;
    document.getElementById('sidMtOrderPill').textContent = 'Order: ' + (d.project.order || []).join(' -> ');
    renderSidMtGrid();
  }}
  if (d.wav_data_uri) {{
    document.getElementById('sidMtAudio').src = d.wav_data_uri;
    const dlW = document.getElementById('sidMtDlWav');
    dlW.href = d.wav_data_uri; dlW.style.display = 'inline';
  }}
  if (d.sidz_b64) {{
    const dlS = document.getElementById('sidMtDlSidz');
    dlS.href = 'data:application/octet-stream;base64,' + d.sidz_b64; dlS.style.display = 'inline';
  }}
  if (d.iff_b64) {{
    const dlI = document.getElementById('sidMtDlIff');
    dlI.href = 'data:application/octet-stream;base64,' + d.iff_b64; dlI.style.display = 'inline';
  }}
  if (d.waveform_png) {{
    const w = document.getElementById('sidMtWave');
    w.src = d.waveform_png; w.style.display = 'block';
  }}
  if (d.spectrum_png) {{
    const s = document.getElementById('sidMtSpec');
    s.src = d.spectrum_png; s.style.display = 'block';
  }}
  document.getElementById('sidMtMeta').textContent = JSON.stringify({{
    title: d.project && d.project.title,
    tracks: d.project && d.project.tracks && d.project.tracks.length,
    bpm: d.project && d.project.bpm,
    filter: d.project && d.project.filter,
    total_duration_sec: d.total_duration_sec,
    wav_bytes: d.wav_bytes || null
  }}, null, 2);
}}

async function sidMtCmd(params) {{
  const d = await wb('sid_multitrack', params);
  sidMtApplyResponse(d);
  return d;
}}
function sidMtRender() {{ return sidMtCmd({{action:'render'}}); }}
function sidMtLoadPreset() {{ return sidMtCmd({{action:'preset', preset_id: document.getElementById('sidMtPreset').value, render: true}}); }}
function sidMtSetBpm() {{ return sidMtCmd({{action:'set_bpm', bpm: parseFloat(document.getElementById('sidMtBpm').value)}}); }}
function sidMtSetFilter() {{
  return sidMtCmd({{
    action:'set_filter',
    mode: document.getElementById('sidMtFilterMode').value,
    cutoff: parseFloat(document.getElementById('sidMtCutoff').value),
    resonance: parseFloat(document.getElementById('sidMtRes').value)
  }});
}}
function sidMtUpdateTrack(trackIdx, patch) {{ return sidMtCmd(Object.assign({{action:'set_track', track_idx: trackIdx}}, patch)); }}
function sidMtToggleStep(patternName, trackIdx, stepIdx, currentlyOn) {{
  const note = currentlyOn ? 'REST' : (document.getElementById('sidMtPaintNote').value || 'C4');
  return sidMtCmd({{
    action: 'set_step',
    pattern_name: patternName,
    track_idx: trackIdx,
    step_idx: stepIdx,
    note: note,
    gate: !currentlyOn
  }});
}}
function sidMtToggleStepBtn(btn) {{
  if (!btn) return;
  return sidMtToggleStep(
    btn.dataset.pat || '',
    parseInt(btn.dataset.track || '0', 10),
    parseInt(btn.dataset.step || '0', 10),
    btn.dataset.on === '1'
  );
}}

async function bootCatalog() {{
  catalogCache = await (await fetch('/api/workbench/catalog')).json();
  const revBox = document.getElementById('revivalCards');
  revBox.innerHTML = catalogCache.revivals.map(r =>
    `<div class="mini-card" data-id="${{escapeHtml(r.id)}}" onclick="runRevival(this.dataset.id)"><div class="badge">${{escapeHtml(r.year)}} · ${{escapeHtml(r.era)}}</div><strong>${{escapeHtml(r.title)}}</strong><div class="role">${{escapeHtml(r.summary)}}</div></div>`
  ).join('');
  const docSel = document.getElementById('docSelect');
  docSel.innerHTML = catalogCache.docs.map(d => `<option value="${{escapeHtml(d.entry_id)}}">[${{escapeHtml(d.category)}}] ${{escapeHtml(d.title)}}</option>`).join('');
  const linBox = document.getElementById('lineagePills');
  linBox.innerHTML = catalogCache.archive_timeline.map(n =>
    `<button class="alt" data-node="${{escapeHtml(n.node_id)}}" onclick="queryLineage(this.dataset.node)">${{escapeHtml(n.year)}} ${{escapeHtml(n.node_id)}}</button>`
  ).join('');
  if (Array.isArray(catalogCache.kaleidoscope_presets)) {{
    document.getElementById('kalPreset').innerHTML = catalogCache.kaleidoscope_presets
      .map(p => `<option value="${{escapeHtml(p.id)}}">${{escapeHtml(p.name)}} (${{p.sectors}}x)</option>`).join('');
  }}
  if (catalogCache.kaleidoscope_palettes) {{
    document.getElementById('kalPalette').innerHTML = Object.keys(catalogCache.kaleidoscope_palettes)
      .map(name => `<option value="${{escapeHtml(name)}}">${{escapeHtml(name)}}</option>`).join('');
  }}
  if (Array.isArray(catalogCache.turtle_lessons)) {{
    document.getElementById('turtleLesson').innerHTML = catalogCache.turtle_lessons
      .map(l => `<option value="${{escapeHtml(l.id)}}">${{escapeHtml(l.title)}}</option>`).join('');
  }}
  if (Array.isArray(catalogCache.basic_samples)) {{
    document.getElementById('basicSample').innerHTML = catalogCache.basic_samples
      .map(s => `<option value="${{escapeHtml(s.id)}}">${{escapeHtml(s.title)}}</option>`).join('');
  }}
  if (Array.isArray(catalogCache.forth_samples)) {{
    document.getElementById('forthSample').innerHTML = catalogCache.forth_samples
      .map(s => `<option value="${{escapeHtml(s.id)}}">${{escapeHtml(s.title)}}</option>`).join('');
  }}
  if (Array.isArray(catalogCache.cb80_samples)) {{
    document.getElementById('cb80Sample').innerHTML = catalogCache.cb80_samples
      .map(s => `<option value="${{escapeHtml(s.id)}}">${{escapeHtml(s.title)}}</option>`).join('');
  }}
  if (Array.isArray(catalogCache.sid_multitrack_presets)) {{
    document.getElementById('sidMtPreset').innerHTML = catalogCache.sid_multitrack_presets
      .map(p => `<option value="${{escapeHtml(p.id)}}">${{escapeHtml(p.title)}} (${{p.num_tracks}} tracks · ${{p.bpm}} BPM)</option>`).join('');
  }}
  if (catalogCache.attributions && typeof catalogCache.attributions === 'object') {{
    const ackBox = document.getElementById('ackCards');
    ackBox.innerHTML = Object.values(catalogCache.attributions).map(a =>
      `<div class="ack-card"><div class="badge">${{escapeHtml(a.year)}} · ${{escapeHtml(a.work)}}</div><strong>${{escapeHtml(a.creators)}}</strong><div class="role">${{escapeHtml(a.note)}}</div></div>`
    ).join('');
  }}
}}
initKalCanvas();
bootCatalog();
</script>
</body>
</html>"""
