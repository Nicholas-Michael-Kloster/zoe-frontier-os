"""Creative Studio: Revived PC-Era Innovations Workbench (F20).

Every entry in PCRevivalsWorkbench maps 1:1 to a live, from-scratch working engine
in Zoe Frontier OS (zero stubs, zero placeholder wrappers):
1. lisa_stationery   -> DesktopShell (Apple Lisa Stationery Pads, Set Aside, Put Away, Undo, Snapshots)
2. c64_sid           -> SIDEngine (MOS 6581 3-voice synthesis, SVF, .WAV + IFF ZSID)
3. c64_vic2          -> VIC2Compositor + DrawingStudio (24x21 sprites, badlines, $D01E/$D01F collisions)
4. dri_vconsole      -> DRIEnvironment (DEFINE, VCONSOLE <=1000-line cap, RWED/locks, ISAM, SID, CP/NET)
5. amiga_iff_arexx   -> DRIEnvironment.iff_encode/iff_decode + ARexx-style IPC command port
6. beos_bfs          -> DesktopShell.index_bfs_doc / bfs_query + AccessManagerISAM
7. next_dps          -> VDIWorkstation + FontManager (Display PostScript unified Beziers & ZoeMono)
8. hypercard         -> HyperCardStack (Card/Background/Button navigation & HyperTalk-lite execution)
"""

from __future__ import annotations

import copy
import json
import pathlib
import tempfile
from typing import Any

from zoe_frontier_os.core.dri_os import DRIEnvironment, iff_decode, iff_encode
from zoe_frontier_os.core.fontware import FontManager
from zoe_frontier_os.core.vdi import FIS_SOLID, MD_REPLACE, VDIWorkstation
from zoe_frontier_os.desktop.desktop_shell import DesktopShell, HyperCardStack
from zoe_frontier_os.studio.drawing_studio import DrawingStudio
from zoe_frontier_os.studio.music_maker import SIDEngine


class VIC2Compositor:
    """Authentic Commodore 64 VIC-II raster-line, badline & sprite collision engine."""

    def __init__(self, width: int = 320, height: int = 200, yscroll: int = 3) -> None:
        self.width = int(width)
        self.height = int(height)
        self.yscroll = int(yscroll) & 0x07
        self.sprites: list[dict[str, Any]] = []
        self.bg_grid: list[list[int]] = [[0] * self.width for _ in range(self.height)]
        self.d01e_sprite_sprite: int = 0
        self.d01f_sprite_bg: int = 0

    def draw_bg_rect(self, x1: int, y1: int, x2: int, y2: int, color: int) -> None:
        for y in range(max(0, y1), min(self.height, y2 + 1)):
            for x in range(max(0, x1), min(self.width, x2 + 1)):
                self.bg_grid[y][x] = color & 0x0F

    def attach_sprite(self, slot: int, x: int, y: int, sprite_bytes: bytes, color: int = 2) -> None:
        if isinstance(slot, bool) or not isinstance(slot, int) or not (0 <= slot < 8):
            raise ValueError(f"VIC-II supports 8 hardware sprites (0..7), got {slot}")
        if len(sprite_bytes) not in (63, 64):
            raise ValueError("VIC-II sprite data must be 63 or 64 bytes")
        entry = {
            "slot": slot,
            "x": int(x),
            "y": int(y),
            "bytes": bytes(sprite_bytes[:63]),
            "color": int(color) & 0x0F,
        }
        for idx, existing in enumerate(self.sprites):
            if existing["slot"] == slot:
                self.sprites[idx] = entry
                return
        self.sprites.append(entry)

    def read_d01e(self) -> int:
        val = self.d01e_sprite_sprite
        self.d01e_sprite_sprite = 0
        return val

    def read_d01f(self) -> int:
        val = self.d01f_sprite_bg
        self.d01f_sprite_bg = 0
        return val

    def render_frame(self, ws: VDIWorkstation | None = None) -> dict[str, Any]:
        badlines: list[int] = []
        frame = [list(row) for row in self.bg_grid]
        occupancy: list[list[int]] = [[0] * self.width for _ in range(self.height)]

        for ry in range(self.height):
            if 48 <= ry < 248 and (ry & 7) == self.yscroll:
                badlines.append(ry)

        for sp in self.sprites:
            bit = 1 << sp["slot"]
            sx0, sy0 = sp["x"], sp["y"]
            raw = sp["bytes"]
            col = sp["color"] or 1
            for sy in range(21):
                py = sy0 + sy
                if not (0 <= py < self.height):
                    continue
                for bcol in range(3):
                    byte_val = raw[sy * 3 + bcol]
                    for b in range(8):
                        if (byte_val >> (7 - b)) & 1:
                            px = sx0 + bcol * 8 + b
                            if 0 <= px < self.width:
                                if self.bg_grid[py][px] != 0:
                                    self.d01f_sprite_bg |= bit
                                prev_occ = occupancy[py][px]
                                if prev_occ != 0:
                                    self.d01e_sprite_sprite |= prev_occ | bit
                                occupancy[py][px] |= bit
                                frame[py][px] = col

        if ws is not None:
            ws.set_coord_mode("RC")
            ws.vswr_mode(MD_REPLACE)
            ws.vsf_interior(FIS_SOLID)
            flat = bytearray(self.width * self.height)
            for y in range(self.height):
                off = y * self.width
                for x in range(self.width):
                    flat[off + x] = frame[y][x] & 0x0F
            ws.v_cellarray((0, 0, self.width - 1, self.height - 1), self.width, self.height, flat)

        return {
            "width": self.width,
            "height": self.height,
            "badline_count": len(badlines),
            "d01e_sprite_sprite": self.d01e_sprite_sprite,
            "d01f_sprite_bg": self.d01f_sprite_bg,
        }


REVIVALS_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "lisa_stationery",
        "era": "lisa",
        "year": 1983,
        "title": "Apple Lisa Stationery Pads, Put Away & Global Undo",
        "pioneer": "Apple Lisa Office System (Bill Atkinson, Larry Tesler)",
        "engine": "zoe_frontier_os.desktop.desktop_shell.DesktopShell",
        "summary": (
            "Document-centric stationery pads torn off cleanly, Set Aside desk icons, "
            "implicit zero-prompt Put Away saves, Global Undo stack, and workspace snapshots."
        ),
        "lineage": "Xerox Star -> Apple Lisa 7/7 -> Zoe Frontier Spatial GEM Desktop",
    },
    {
        "id": "c64_sid",
        "era": "c64",
        "year": 1982,
        "title": "Commodore 64 MOS 6581 SID Polyphonic Synth",
        "pioneer": "Bob Yannes (MOS Technology)",
        "engine": "zoe_frontier_os.studio.music_maker.SIDEngine",
        "summary": (
            "24-bit phase accumulators, Triangle/Sawtooth/Pulse/23-bit LFSR Noise, "
            "Hard Sync, Ring Modulation, ADSR envelopes, and resonant Chamberlin SVF."
        ),
        "lineage": "MOS 6581 SID -> Chiptune Trackers -> Zoe SID Music Maker",
    },
    {
        "id": "c64_vic2",
        "era": "c64",
        "year": 1982,
        "title": "Commodore 64 VIC-II Raster Splits & Hardware Sprite Collisions",
        "pioneer": "Albert Charpentier & Charles Winterble (MOS Technology)",
        "engine": "zoe_frontier_os.studio.pc_revivals.VIC2Compositor + DrawingStudio",
        "summary": (
            "24x21 63-byte hardware sprites, YSCROLL badline timing, and $D01E/$D01F "
            "sprite-sprite & sprite-background collision registers cleared on read."
        ),
        "lineage": "MOS 6567/6569 VIC-II -> Atari/Amiga Copper -> Zoe Drawing Studio",
    },
    {
        "id": "dri_vconsole",
        "era": "dri",
        "year": 1985,
        "title": "Digital Research FlexOS & Concurrent DOS Multitasking Kernel",
        "pioneer": "Gary Kildall & Digital Research Engineering",
        "engine": "zoe_frontier_os.core.dri_os.DRIEnvironment",
        "summary": (
            "DEFINE logical prefixes (99-level cap), stacked VCONSOLE virtual terminals, "
            "16-bit RWED security words, byte-range F_LOCK, B-tree ISAM, SID debugger & CP/NET."
        ),
        "lineage": "CP/M -> Concurrent DOS / FlexOS 286 -> Zoe DRI Kernel",
    },
    {
        "id": "amiga_iff_arexx",
        "era": "amiga",
        "year": 1985,
        "title": "Commodore Amiga EA IFF-85 Interchange & ARexx IPC Ports",
        "pioneer": "Jerry Morrison (EA) & William S. Hawes (ARexx)",
        "engine": "zoe_frontier_os.core.dri_os (iff_encode/iff_decode + register_port/ipc_send)",
        "summary": (
            "Big-endian self-describing FORM/LIST/CAT chunks with even-byte alignment "
            "paired with application-level ARexx IPC command ports."
        ),
        "lineage": "EA IFF-85 / AmigaDOS ARexx -> Cross-App Scripting -> Zoe Presentation IPC",
    },
    {
        "id": "beos_bfs",
        "era": "beos",
        "year": 1995,
        "title": "BeOS BFS Indexed File Attributes & Live Queries",
        "pioneer": "Dominic Giampaolo & Jean-Louis Gassee (Be Inc.)",
        "engine": "zoe_frontier_os.desktop.desktop_shell.DesktopShell.bfs_query",
        "summary": (
            "Filesystem-level typed attributes backed by B-tree ISAM indexing and "
            "safe AST-validated live predicate queries."
        ),
        "lineage": "BeOS BFS -> Spotlight/WinFS Concepts -> Zoe Frontier Metadata Engine",
    },
    {
        "id": "next_dps",
        "era": "next",
        "year": 1989,
        "title": "NeXTSTEP Display PostScript Unified Vector/Type Imaging",
        "pioneer": "NeXT Computer & Adobe Systems",
        "engine": "zoe_frontier_os.core.vdi.VDIWorkstation + FontManager",
        "summary": (
            "Unified screen-and-print cubic Bezier path imaging (v_bez_fill) and "
            "device-independent scalable typography (ZoeMono) emitting .GEM & .PNG."
        ),
        "lineage": "Display PostScript / NeXTSTEP -> Quartz / GEM VDI -> Zoe VDI + Fontware",
    },
    {
        "id": "hypercard",
        "era": "hypercard",
        "year": 1987,
        "title": "Apple HyperCard Stacks, Backgrounds & HyperTalk-lite",
        "pioneer": "Bill Atkinson & Dan Winkler (Apple)",
        "engine": "zoe_frontier_os.desktop.desktop_shell.HyperCardStack",
        "summary": (
            "End-user programmable Stack -> Background -> Card -> Button/Field cards "
            "with sandboxed HyperTalk event handlers (on mouseUp / go next / put)."
        ),
        "lineage": "HyperCard -> World Wide Web / Wikis -> Zoe In-OS Interactive Tutor",
    },
)


class PCRevivalsWorkbench:
    """Unified interactive workbench executing every PC-era revival against live OS code."""

    def __init__(self) -> None:
        self._catalog: dict[str, dict[str, Any]] = {
            item["id"]: copy.deepcopy(item) for item in REVIVALS_CATALOG
        }

    def list_revivals(self) -> list[dict[str, Any]]:
        return [copy.deepcopy(self._catalog[item["id"]]) for item in REVIVALS_CATALOG]

    def inspect_revival(self, revival_id: str) -> dict[str, Any]:
        if not isinstance(revival_id, str) or revival_id not in self._catalog:
            raise KeyError(f"Unknown PC-era revival id: {revival_id!r}")
        return copy.deepcopy(self._catalog[revival_id])

    def run_revival_demo(
        self, revival_id: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        meta = self.inspect_revival(revival_id)
        cfg = dict(params or {})

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = pathlib.Path(tmpdir)

            if revival_id == "lisa_stationery":
                shell = DesktopShell(
                    workspace=tmp / "ws",
                    state_dir=tmp / "state",
                    snapshot_dir=tmp / "snaps",
                    scrap_dir=tmp / "scrap",
                )
                title = str(cfg.get("title", "Lisa Memo"))
                pad = shell.tear_off_stationery("studio_pad", title=title)
                shell.set_aside(pad["doc_id"])
                shell.put_away(pad["doc_id"])
                snap_id = shell.create_snapshot("lisa_demo")
                shell.global_undo()
                restored = shell.restore_snapshot(snap_id)
                return {
                    "ok": True,
                    "id": revival_id,
                    "era": meta["era"],
                    "engine": meta["engine"],
                    "artifacts": [
                        {"kind": "stationery_doc", "doc_id": pad["doc_id"], "title": pad["title"]},
                        {"kind": "snapshot", "snap_id": snap_id, "doc_count": restored["doc_count"]},
                    ],
                    "summary": f"Tore off '{title}', Set Aside, Put Away (.json/.iff), Undid, and restored snapshot {snap_id}.",
                }

            if revival_id == "c64_sid":
                try:
                    dur = float(cfg.get("duration_sec", 0.2))
                    sid = SIDEngine(sample_rate=22050)
                    sid.set_voice(0, waveform="triangle", freq=220.0)
                    sid.set_voice(1, waveform="sawtooth", freq=330.0, sync=True)
                    sid.set_voice(2, waveform="pulse", freq=440.0, pw=0.35, ring_mod=True)
                    sid.set_filter("LP", cutoff=1600.0, resonance=0.45)
                    wav_bytes = sid.render_wav_bytes(dur)
                    iff_path = tmp / "sid_demo.iff"
                    sid.save_score(iff_path)
                except (ValueError, TypeError) as exc:
                    return {
                        "ok": False,
                        "id": revival_id,
                        "era": meta["era"],
                        "engine": meta["engine"],
                        "error": str(exc),
                        "artifacts": [],
                    }
                return {
                    "ok": True,
                    "id": revival_id,
                    "era": meta["era"],
                    "engine": meta["engine"],
                    "artifacts": [
                        {"kind": "wav", "bytes_len": len(wav_bytes)},
                        {"kind": "iff", "bytes_len": len(iff_path.read_bytes())},
                    ],
                    "summary": f"Rendered {dur:.2f}s 3-voice SID WAV ({len(wav_bytes)} bytes) and FORM ZSID IFF score.",
                }

            if revival_id == "c64_vic2":
                studio = DrawingStudio(24, 21, mode="hires")
                for i in range(4, 18):
                    studio.set_pixel(i, 10, 1)
                    studio.set_pixel(10, i, 1)
                spr_bytes = studio.export_c64_bytes()
                vic = VIC2Compositor(160, 120, yscroll=3)
                vic.draw_bg_rect(35, 35, 55, 55, 4)
                vic.attach_sprite(0, 30, 30, spr_bytes, color=2)
                vic.attach_sprite(1, 34, 32, spr_bytes, color=3)
                ws = VDIWorkstation(160, 120)
                frame_info = vic.render_frame(ws)
                d01e = vic.read_d01e()
                d01f = vic.read_d01f()
                return {
                    "ok": True,
                    "id": revival_id,
                    "era": meta["era"],
                    "engine": meta["engine"],
                    "artifacts": [
                        {"kind": "c64_sprite", "bytes_len": len(spr_bytes)},
                        {"kind": "vic2_frame", "d01e": d01e, "d01f": d01f, "badlines": frame_info["badline_count"]},
                        {"kind": "png", "bytes_len": len(ws.to_png_bytes())},
                    ],
                    "summary": f"Composited 2x24x21 VIC-II sprites ($D01E={d01e:#x}, $D01F={d01f:#x}, cleared on read).",
                }

            if revival_id == "dri_vconsole":
                env = DRIEnvironment()
                env.define_prefix("SYS:", "C:\\GEMSYS")
                env.define_prefix("APPS:", "SYS:\\GEMAPPS")
                resolved = env.resolve_path("APPS:DRAW.APP")
                vc = env.open_vconsole("STUDIO_VC")
                vc.write("FlexOS VConsole Ready\n")
                perm_word = env.encode_rwed("RWED", "RE", "R")
                env.set_rwed("APPS:DRAW.APP", perm_word, owner="zoe", group="sisters")
                can_write = env.check_access("APPS:DRAW.APP", "zoe", "sisters", "W")
                env.isam.insert("rec1", {"title": "Concurrent DOS"})
                env.cpnet.register_node(1, "ZOE_MASTER")
                env.cpnet.register_node(2, "LUMEN_NODE")
                frame = env.cpnet.send_msg(1, 2, b"SYNC")
                return {
                    "ok": True,
                    "id": revival_id,
                    "era": meta["era"],
                    "engine": meta["engine"],
                    "artifacts": [
                        {"kind": "define_resolved", "path": resolved},
                        {"kind": "vconsole", "screen": vc.read_screen().strip()},
                        {"kind": "rwed_owner_write", "allowed": can_write},
                        {"kind": "cpnet_frame", "bytes_len": len(frame)},
                    ],
                    "summary": f"Resolved '{resolved}', wrote VConsole, verified RWED, B-tree ISAM & CP/NET frame.",
                }

            if revival_id == "amiga_iff_arexx":
                env = DRIEnvironment()
                env.register_port(
                    "AMIGAPAINT",
                    lambda cmd, payload: {"cmd": cmd, "payload": payload, "painted": True}
                    if cmd.strip()
                    else (_ for _ in ()).throw(ValueError("Empty ARexx command")),
                )
                target = str(cfg.get("target", "AMIGAPAINT"))
                command = str(cfg.get("command", "DRAW_LINE 10 10 100 80"))
                if not command.strip():
                    return {
                        "ok": False,
                        "id": revival_id,
                        "era": meta["era"],
                        "engine": meta["engine"],
                        "error": "ARexx command cannot be empty",
                        "artifacts": [],
                    }
                reply = env.ipc_send(target, command, {"color": 3})
                if reply.get("rc", 0) != 0:
                    return {
                        "ok": False,
                        "id": revival_id,
                        "era": meta["era"],
                        "engine": meta["engine"],
                        "error": str(reply.get("error", "ARexx IPC error")),
                        "artifacts": [],
                    }
                iff_blob = iff_encode(
                    "ZAMI",
                    [("REXX", json.dumps(reply, sort_keys=True).encode("utf-8"))],
                )
                form_type, chunks = iff_decode(iff_blob)
                return {
                    "ok": True,
                    "id": revival_id,
                    "era": meta["era"],
                    "engine": meta["engine"],
                    "artifacts": [
                        {"kind": "arexx_reply", "rc": reply["rc"], "result": reply["result"]},
                        {"kind": "iff_form", "form_type": form_type, "chunks": len(chunks), "bytes_len": len(iff_blob)},
                    ],
                    "summary": f"Dispatched ARexx command to '{target}' and encoded EA IFF-85 FORM {form_type}.",
                }

            if revival_id == "beos_bfs":
                shell = DesktopShell(
                    workspace=tmp / "ws",
                    state_dir=tmp / "state",
                    snapshot_dir=tmp / "snaps",
                    scrap_dir=tmp / "scrap",
                )
                shell.index_bfs_doc(
                    "TrackerNote",
                    {"era": "beos", "BEOS:TYPE": "text/plain", "rating": 5, "author": "lumen"},
                )
                shell.index_bfs_doc(
                    "SIDScore",
                    {"era": "c64", "BEOS:TYPE": "audio/x-sid", "rating": 4, "author": "zoe"},
                )
                query = str(cfg.get("query", "era == 'beos' AND rating >= 5"))
                try:
                    hits = shell.bfs_query(query)
                except ValueError as exc:
                    return {
                        "ok": False,
                        "id": revival_id,
                        "era": meta["era"],
                        "engine": meta["engine"],
                        "error": str(exc),
                        "artifacts": [],
                    }
                return {
                    "ok": True,
                    "id": revival_id,
                    "era": meta["era"],
                    "engine": meta["engine"],
                    "artifacts": [{"kind": "bfs_hits", "count": len(hits), "docs": hits}],
                    "summary": f"Executed BeOS BFS predicate {query!r} -> {len(hits)} indexed match(es).",
                }

            if revival_id == "next_dps":
                fm = FontManager()
                ws = VDIWorkstation(240, 180, font_manager=fm)
                ws.set_coord_mode("RC")
                ws.vswr_mode(MD_REPLACE)
                ws.vsf_interior(FIS_SOLID)
                ws.vsf_color(0)
                ws.v_bar(0, 0, 239, 179)
                ws.vsf_color(4)
                ws.v_bez_fill(
                    [(40, 130), (60, 30), (180, 30), (200, 130), (40, 130)],
                    [1, 0, 0, 1, 0],
                )
                ws.vst_font("ZoeMono")
                ws.vst_height(14)
                ws.vst_color(1)
                ws.v_gtext(24, 148, "NeXT Display PostScript")
                gem_bytes = ws.to_gem_bytes()
                png_bytes = ws.to_png_bytes()
                return {
                    "ok": True,
                    "id": revival_id,
                    "era": meta["era"],
                    "engine": meta["engine"],
                    "artifacts": [
                        {"kind": "gem", "bytes_len": len(gem_bytes)},
                        {"kind": "png", "bytes_len": len(png_bytes)},
                    ],
                    "summary": f"Rendered unified DPS Bezier & ZoeMono text into .GEM ({len(gem_bytes)}B) + .PNG ({len(png_bytes)}B).",
                }

            if revival_id == "hypercard":
                stack = HyperCardStack(
                    cards=[
                        {
                            "id": "home",
                            "title": "Frontier Home Stack",
                            "fields": {"status": "ready"},
                            "buttons": [{"label": "Next", "action": "next"}],
                            "script": 'on mouseUp\n  put "visited" into field status\n  go next\nend mouseUp',
                        },
                        {
                            "id": "studio_card",
                            "title": "Creative Studio Card",
                            "fields": {"status": "active"},
                            "buttons": [{"label": "Prev", "action": "prev"}],
                            "script": 'on mouseUp\n  answer "HyperTalk Active"\nend mouseUp',
                        },
                    ]
                )
                res_nav = stack.run_handler("mouseUp")
                res_ans = stack.run_handler("mouseUp")
                return {
                    "ok": True,
                    "id": revival_id,
                    "era": meta["era"],
                    "engine": meta["engine"],
                    "artifacts": [
                        {"kind": "current_card", "id": stack.current_card()["id"], "title": stack.current_card()["title"]},
                        {"kind": "trace", "events": res_nav["trace"] + res_ans["trace"]},
                        {"kind": "answers", "items": res_ans["answers"]},
                    ],
                    "summary": f"Executed HyperTalk handlers navigating to '{stack.current_card()['id']}'.",
                }

        raise KeyError(f"Unhandled revival id: {revival_id!r}")
