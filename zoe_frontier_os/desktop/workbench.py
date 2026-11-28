"""Interactive pure-stdlib Frontier OS Workbench backend & HTML/CSS/JS UI.

Connects the browser GEM Desktop directly to the real from-scratch engines:
- Digital Research GEM Presentation Team (WordChart, Graph, Desktop Publisher)
- Bitstream Fontware & ZoeMono Font Switcher / Interactive Glyph Font Maker
- MOS 6581 SID 3-Voice Music Maker (real PCM .WAV + VDI waveform/spectrum PNGs)
- C64 Sprite & Artline Drawing Studio (24x21 interactive canvas + C64 hex export)
- subLOGIC FS II-inspired 6-DOF Flight Simulator (real VDI 3D cockpit PNG)
- PETSc Scientific Computing Suite (KSP/SNES/TS/Tao + GEM Graph convergence)
- PC-Era Forgotten Ideas & Revivals (8 interactive demos)
- Offline Open-Archive (ftpmirror.your.org/pub/) & Software Lineage DAG
- Embedded In-OS Documentation & Interactive Teacher (0 markdown files)
"""

from __future__ import annotations

import base64
import html
import math
from typing import Any

from zoe_frontier_os import CONTRACT, EPISTEMIC_INVARIANTS, OS_NAME, __version__
from zoe_frontier_os.core.fontware import FontManager, FontwareEngine
from zoe_frontier_os.core.vdi import VDIWorkstation
from zoe_frontier_os.teamwork.seats import SeatRegistry
from .desktop_shell import DesktopShell


def _b64_png(ws: VDIWorkstation) -> str:
    return "data:image/png;base64," + base64.b64encode(ws.to_png_bytes()).decode("ascii")


def _b64_wav(wav_bytes: bytes) -> str:
    return "data:audio/wav;base64," + base64.b64encode(wav_bytes).decode("ascii")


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
        from zoe_frontier_os.studio.pc_revivals import PCRevivalsWorkbench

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
        raise ValueError(f"Unknown workbench tool: {tool!r}")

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
                "Zero Markdown Files — Native Presentation Team Docs\n"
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
        font_name = str(params.get("font_name", "FrontierCustom")).strip()[:32] or "FrontierCustom"
        glyph_char = str(params.get("glyph_char", "Z"))[:1] or "Z"
        rows = params.get("glyph_rows")
        if not isinstance(rows, list) or not rows:
            raise ValueError("glyph_rows must be a non-empty list of bitmap strings")
        clean_rows = [str(r) for r in rows]
        cell_h = len(clean_rows)
        cell_w = max(len(r) for r in clean_rows)
        clean_rows = [r.ljust(cell_w, ".")[:cell_w] for r in clean_rows]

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
        bpm = max(60.0, min(200.0, float(params.get("bpm", preset["bpm"]))))
        filter_mode = str(params.get("filter_mode", preset["filter_mode"])).upper()
        if filter_mode not in ("LP", "BP", "HP"):
            filter_mode = "LP"
        cutoff = max(120.0, min(6000.0, float(params.get("cutoff", preset["cutoff"]))))
        resonance = max(0.0, min(0.95, float(params.get("resonance", preset["resonance"]))))
        duration = max(0.8, min(4.0, float(params.get("duration", preset["duration"]))))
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

        grid = self.drawing.composite_pixels()
        raw_c64 = self.drawing.export_c64_bytes(pad_64=False)
        ws = VDIWorkstation(384, 336, font_manager=self.font_manager)
        self.drawing.render_fat_bits(ws, zoom=14, show_grid=True)
        hex_rows = [
            "DATA " + ",".join(f"${b:02X}" for b in raw_c64[i : i + 9])
            for i in range(0, len(raw_c64), 9)
        ]
        return {
            "ok": True,
            "width": 24,
            "height": 21,
            "grid": grid,
            "c64_bytes_len": len(raw_c64),
            "c64_basic_data": "\n".join(hex_rows),
            "fat_bits_png": _b64_png(ws),
            **EPISTEMIC_INVARIANTS,
        }

    def _flight_step(self, params: dict[str, Any]) -> dict[str, Any]:
        from zoe_frontier_os.studio.flight_sim import FlightSim

        if params.get("reset"):
            airborne = bool(params.get("airborne", True))
            self.flight_sim = FlightSim(airborne=airborne)
        throttle = max(0.0, min(1.0, float(params.get("throttle", 0.72))))
        elevator = max(-1.0, min(1.0, float(params.get("elevator", 0.0))))
        aileron = max(-1.0, min(1.0, float(params.get("aileron", 0.0))))
        rudder = max(-1.0, min(1.0, float(params.get("rudder", 0.0))))
        flaps = max(0.0, min(1.0, float(params.get("flaps", 0.0))))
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
        step_idx = int(params.get("step_idx", 0))
        res = self.docs.run_tutorial_step(entry_id, step_idx)
        return {"ok": True, "tutorial": res, **EPISTEMIC_INVARIANTS}

    def _docs_teach_sister(self, params: dict[str, Any]) -> dict[str, Any]:
        seat_name = str(params.get("seat_name", "zoe"))
        entry_id = str(params.get("entry_id", "gem_vdi_gdos"))
        res = self.docs.teach_sister(seat_name, entry_id, registry=self.registry)
        return {"ok": True, "lesson": res, **EPISTEMIC_INVARIANTS}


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
<title>{html.escape(OS_NAME)} — GEM Desktop</title>
<style>
  :root {{
    --bg:#0b1120; --panel:#152036; --panel2:#0f172a; --border:#2b3d59;
    --pink:#f35670; --violet:#7c3aed; --cyan:#38bdf8; --gold:#f2c45c; --mint:#34d399;
    --text:#e2e8f0; --muted:#94a3b8;
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; background:var(--bg); color:var(--text); }}
  header {{ background:#162238; border-bottom:2px solid var(--pink); padding:10px 18px; display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; }}
  .tabs {{ display:flex; flex-wrap:wrap; gap:6px; padding:10px 16px; background:#0f1829; border-bottom:1px solid var(--border); position:sticky; top:0; z-index:20; }}
  .tab-btn {{ background:#1e293b; color:var(--text); border:1px solid var(--border); padding:7px 12px; border-radius:6px; cursor:pointer; font-family:inherit; font-size:12px; }}
  .tab-btn.active {{ background:var(--pink); border-color:var(--pink); color:#fff; font-weight:bold; }}
  .tab-pane {{ display:none; padding:14px 16px 28px; }}
  .tab-pane.active {{ display:block; }}
  .grid {{ display:grid; grid-template-columns: 1.15fr 1fr; gap:14px; }}
  @media (max-width: 960px) {{ .grid {{ grid-template-columns: 1fr; }} }}
  .panel {{ background:var(--panel); border:1px solid var(--border); border-radius:8px; padding:14px; }}
  .panel h2, .panel h3 {{ margin:0 0 10px; font-size:15px; color:#f8fafc; }}
  .seats {{ display:grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap:8px; }}
  .seat-card {{ border:1px solid #64748b; border-radius:5px; padding:8px; background:var(--panel2); font-size:12px; }}
  .role {{ color:var(--muted); font-size:11px; margin-top:4px; }}
  button {{ background:var(--pink); color:#fff; border:none; padding:7px 12px; border-radius:5px; cursor:pointer; font-family:inherit; font-size:12px; }}
  button.alt {{ background:#334155; }}
  button.violet {{ background:var(--violet); }}
  button.cyan {{ background:#0284c7; }}
  button.mint {{ background:#059669; }}
  input, textarea, select {{ width:100%; background:var(--panel2); color:#f8fafc; border:1px solid #475569; border-radius:4px; padding:6px 8px; font-family:inherit; font-size:12px; }}
  label {{ display:block; font-size:11px; color:var(--muted); margin:8px 0 3px; }}
  .row {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-top:8px; }}
  .row2 {{ display:grid; grid-template-columns: 1fr 1fr; gap:8px; }}
  .row3 {{ display:grid; grid-template-columns: 1fr 1fr 1fr; gap:8px; }}
  pre {{ background:#020617; padding:10px; border-radius:5px; overflow:auto; max-height:240px; font-size:11px; border:1px solid #1e293b; }}
  .vdi-frame {{ width:100%; border-radius:6px; border:1px solid #475569; background:#fff; display:block; }}
  .svg-frame {{ width:100%; border-radius:6px; border:1px solid #475569; background:#fff; padding:6px; overflow:auto; }}
  .pill {{ display:inline-block; background:#0f172a; border:1px solid var(--border); border-radius:999px; padding:3px 9px; font-size:11px; color:var(--cyan); margin:2px 4px 2px 0; }}
  .px-grid {{ display:inline-grid; gap:1px; background:#334155; padding:2px; border-radius:4px; user-select:none; }}
  .px-cell {{ width:15px; height:15px; cursor:pointer; }}
  .glyph-cell {{ width:18px; height:18px; cursor:pointer; }}
  .card-list {{ display:grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap:8px; }}
  .mini-card {{ background:var(--panel2); border:1px solid var(--border); border-radius:6px; padding:9px; cursor:pointer; }}
  .mini-card:hover {{ border-color:var(--gold); }}
  .badge {{ font-size:10px; color:var(--gold); text-transform:uppercase; }}
</style>
</head>
<body>
<header>
  <div><strong>{html.escape(OS_NAME)}</strong> <span style="color:var(--muted)">v{html.escape(__version__)} ({html.escape(CONTRACT)})</span></div>
  <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
    <span id="hdrFont">Active Font: {html.escape(str(summary['active_font']))} | Drives: {html.escape(','.join(summary['drives']))}</span>
    <button type="button" class="violet" onclick="toggleWelcome()">Zoe / Zooey Greeting</button>
  </div>
</header>

<section id="welcomePanel" class="panel" style="display:none;margin:12px 16px 0;border-color:#7c3aed;">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
    <strong>Optional Studio Greeting — "Hi! I'm Zoe! Let's create something magical!" (Zoe / Zooey — always your choice)</strong>
    <button type="button" class="alt" onclick="toggleWelcome()">Hide</button>
  </div>
  <video id="welcomeVideo" controls playsinline preload="none" poster="/media/zoe_welcome_poster.jpg" style="width:100%;max-width:720px;border-radius:6px;border:1px solid #475569;display:block;">
    <source src="/media/zoe_welcome.mp4" type="video/mp4"/>
  </video>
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
      <textarea id="wcBullets" rows="4">Zero Markdown Files — Native Presentation Team Docs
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

<script>
let catalogCache = null;
let currentGlyphRows = [];
let brushColor = 2;
let flyTimer = null;
const SPRITE_PALETTE = ['#0f172a', '#38bdf8', '#f35670', '#f2c45c'];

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
  if (id === 'fonts' && !currentGlyphRows.length) previewFont();
  if (id === 'draw' && !document.getElementById('spriteGrid').children.length) spriteCmd({{action:'state'}});
  if (id === 'flight' && !document.getElementById('flightImg').src) stepFlight(false, 2);
  if (id === 'pres' && document.getElementById('presImg').style.display === 'none' && document.getElementById('presSvg').style.display === 'none') renderWordChart();
  if (id === 'revivals' && !document.getElementById('docOut').textContent) openDoc();
}}

function toggleWelcome() {{
  const panel = document.getElementById('welcomePanel');
  const vid = document.getElementById('welcomeVideo');
  const opening = panel.style.display === 'none';
  panel.style.display = opening ? 'block' : 'none';
  if (!opening && vid) {{ vid.pause(); }}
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
  sel.innerHTML = d.fonts.map(f => `<option value="${{f}}" ${{f === d.active_font ? 'selected' : ''}}>${{f}}</option>`).join('');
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
  sel.innerHTML = d.fonts.map(f => `<option value="${{f}}" ${{f === d.active_font ? 'selected' : ''}}>${{f}}</option>`).join('');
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

async function bootCatalog() {{
  catalogCache = await (await fetch('/api/workbench/catalog')).json();
  const revBox = document.getElementById('revivalCards');
  revBox.innerHTML = catalogCache.revivals.map(r =>
    `<div class="mini-card" onclick="runRevival('${{r.id}}')"><div class="badge">${{r.year}} · ${{r.era}}</div><strong>${{r.title}}</strong><div class="role">${{r.summary}}</div></div>`
  ).join('');
  const docSel = document.getElementById('docSelect');
  docSel.innerHTML = catalogCache.docs.map(d => `<option value="${{d.entry_id}}">[${{d.category}}] ${{d.title}}</option>`).join('');
  const linBox = document.getElementById('lineagePills');
  linBox.innerHTML = catalogCache.archive_timeline.map(n =>
    `<button class="alt" onclick="queryLineage('${{n.node_id}}')">${{n.year}} ${{n.node_id}}</button>`
  ).join('');
}}
bootCatalog();
</script>
</body>
</html>"""
