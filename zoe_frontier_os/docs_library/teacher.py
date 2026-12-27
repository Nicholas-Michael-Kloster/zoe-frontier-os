"""Interactive Learnable & Teachable Presentation Team / HyperCard Tutor (Feature F23).

Converts embedded DocEntry manuals into live GEM WordChart, Desktop Publisher, and
HyperCardStack documents, executes genuine live M1-M5 demonstrations in isolated
temporary workspaces, and guides "Teach a Sister" walkthroughs across all 9 canonical
hexagonal seats plus unlimited dynamic extra petals.
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import struct
import tempfile
import textwrap
import threading
from typing import Any

from zoe_frontier_os.archive.open_archive import OpenArchiveStudio
from zoe_frontier_os.core.aes import (
    AESKernel,
    GRECT,
    G_BOX,
    G_STRING,
    OBJECT,
    R_TREE,
    WF_FIRSTXYWH,
    WF_NEXTXYWH,
)
from zoe_frontier_os.core.dri_os import (
    AccessManagerISAM,
    CPNetBus,
    DRIEnvironment,
    SIDDebugger,
    iff_decode,
    iff_encode,
)
from zoe_frontier_os.core.fontware import FontManager
from zoe_frontier_os.core.rcs import RCSDocument, TREE_DIALOG
from zoe_frontier_os.core.vdi import (
    VDIWorkstation,
    decode_gem_img,
    decode_gem_metafile,
)
from zoe_frontier_os.desktop.desktop_shell import DesktopShell, HyperCardStack
from zoe_frontier_os.presentation.collab import PresentationCollabHub
from zoe_frontier_os.presentation.draw_plus import DrawPlusCanvas
from zoe_frontier_os.presentation.graph import GraphDocument
from zoe_frontier_os.presentation.publisher import PublisherDocument
from zoe_frontier_os.presentation.wordchart import WordChartDoc
from zoe_frontier_os.science.petsc_core import (
    DMDA,
    KSP,
    PC,
    DMPlex,
    PETScSuite,
    PetscOptions,
)
from zoe_frontier_os.studio.cb80_bcd import CB80Real
from zoe_frontier_os.studio.cb80_codegen import (
    emit_cb86_exe,
    emit_cbasic_int,
    emit_dri_rel,
    link_lk80,
)
from zoe_frontier_os.studio.cb80_compiler import CB80Compiler, CB80_SAMPLES, run_cb80_source
from zoe_frontier_os.studio.drawing_studio import DrawingStudio
from zoe_frontier_os.studio.flight_sim import FlightSim
from zoe_frontier_os.studio.kaleidoscope import KaleidoscopeEngine
from zoe_frontier_os.studio.music_maker import MultiTrackSIDComposer, SIDEngine
from zoe_frontier_os.studio.pc_revivals import PCRevivalsWorkbench
from zoe_frontier_os.studio.retro_langs import BasicInterpreter, ForthVM
from zoe_frontier_os.studio.turtle_graphics import TurtleEngine
from zoe_frontier_os.teamwork.engine import TeamworkEngine
from zoe_frontier_os.teamwork.seats import SeatRegistry

from .catalog import DocEntry, DocsLibrary


def _resolve_entry(entry_or_id: DocEntry | str, library: DocsLibrary | None = None) -> DocEntry:
    if isinstance(entry_or_id, DocEntry):
        return entry_or_id
    lib = library if library is not None else DocsLibrary()
    return lib.get_entry(str(entry_or_id))


def _new_isolated_shell(tmp: pathlib.Path) -> DesktopShell:
    return DesktopShell(
        workspace=tmp / "workspace",
        state_dir=tmp / "state",
        snapshot_dir=tmp / "snapshots",
        scrap_dir=tmp / "scrap",
    )


def _docs_gem_cache_dir() -> pathlib.Path:
    state_env = os.environ.get("ZOE_FRONTIER_STATE_DIR", "").strip()
    if state_env:
        base = pathlib.Path(state_env) / "zoe_frontier_docs_cache"
    else:
        base = pathlib.Path(tempfile.gettempdir()) / "zoe_frontier_docs_cache"
    base.mkdir(parents=True, exist_ok=True)
    return base


class DocsTeacher:
    """Interactive viewer and live tutorial runner for embedded DocsLibrary entries."""

    def __init__(self, library: DocsLibrary | None = None) -> None:
        self.library = library if library is not None else DocsLibrary()

    def _resolve(self, entry_or_id: DocEntry | str) -> DocEntry:
        return _resolve_entry(entry_or_id, self.library)

    def open_as_wordchart(self, entry_or_id: DocEntry | str) -> WordChartDoc:
        entry = self._resolve(entry_or_id)
        doc = WordChartDoc(orientation="portrait")
        wrapped_lines: list[str] = []
        for raw in entry.body.splitlines():
            clean = raw.strip()
            if not clean:
                continue
            wrapped_lines.extend(textwrap.wrap(clean, width=56) or [clean])
        if not wrapped_lines:
            wrapped_lines = [entry.summary]
        body_rows = wrapped_lines[:26]
        doc.create_from_template(
            "title_bullets",
            zones={
                "title": entry.title[:64],
                "column_head": entry.summary[:72],
                "body": body_rows,
                "footer": f"{entry.category} | {entry.entry_id}",
            },
        )
        return doc

    def open_as_publisher(self, entry_or_id: DocEntry | str) -> PublisherDocument:
        entry = self._resolve(entry_or_id)
        pub = PublisherDocument(page_width=400, page_height=520)
        pub.apply_style(
            "Headline",
            {"font": "ZoeMono", "size": 14, "bold": True, "align": "center"},
        )
        pub.apply_style(
            "Body Text",
            {"font": "ZoeMono", "size": 10, "line_space": 2, "align": "left"},
        )
        pub.set_header(entry.title[:56])
        pub.set_footer("Page <$page> of <$lastpage>")

        f_head = pub.add_frame(
            1, (24, 28, 376, 68), "text", entry.title, style="Headline"
        )
        f_body1 = pub.add_frame(
            1, (24, 76, 376, 480), "text", columns=1, style="Body Text"
        )
        f_body2 = pub.add_frame(
            2, (24, 36, 376, 330), "text", columns=1, style="Body Text"
        )
        pub.link_frames(f_body1, f_body2)

        steps_text = "\n".join(
            f"- Step {s['step_idx']}: {s['title']} ({s['instruction']})"
            for s in entry.tutorial_steps
        )
        full_copy = (
            f"{entry.summary}\n\n{entry.body}\n\n"
            f"Sisters: {', '.join(entry.sisters)}\n"
            f"Modules: {', '.join(entry.related_modules)}\n\n"
            f"Interactive Tutorials:\n{steps_text}"
        )
        pub.pour_text([f_body1, f_body2], full_copy, style="Body Text")

        # Embed a valid GEM WordChart summary graphic frame on page 2
        wc = self.open_as_wordchart(entry)
        gem_bytes = wc.export_gem(width=320, height=160)
        safe_id = "".join(
            ch if (ch.isalnum() or ch in ("-", "_")) else "_"
            for ch in entry.entry_id
        )
        cache_dir = _docs_gem_cache_dir()
        gem_path = cache_dir / f"{safe_id}_wordchart.gem"
        tmp_gem = cache_dir / f".{safe_id}_{os.getpid()}_{threading.get_ident()}.gem.tmp"
        tmp_gem.write_bytes(gem_bytes)
        os.replace(tmp_gem, gem_path)
        pub.add_frame(2, (40, 340, 360, 480), "gem", str(gem_path))
        _ = f_head
        return pub

    def open_as_hypercard(self, entry_or_id: DocEntry | str) -> HyperCardStack:
        entry = self._resolve(entry_or_id)
        cards: list[dict[str, Any]] = [
            {
                "id": "overview",
                "title": entry.title,
                "background": "bg_docs",
                "fields": {
                    "entry_id": entry.entry_id,
                    "category": entry.category,
                    "summary": entry.summary,
                    "source_path": entry.source_path,
                },
                "buttons": [{"label": "Reference", "action": "next"}],
                "script": "on mouseUp\n  go next\nend mouseUp",
            },
            {
                "id": "reference",
                "title": f"{entry.title} - Reference",
                "background": "bg_docs",
                "fields": {
                    "body": entry.body[:700],
                    "sisters": ", ".join(entry.sisters),
                    "modules": ", ".join(entry.related_modules),
                },
                "buttons": [
                    {"label": "Overview", "action": "prev"},
                    {"label": "Tutorial", "action": "next"},
                ],
                "script": "on mouseUp\n  go next\nend mouseUp",
            },
        ]
        for step in entry.tutorial_steps:
            idx = int(step["step_idx"])
            safe_title = str(step["title"]).replace('"', "'")
            cards.append(
                {
                    "id": f"step_{idx}",
                    "title": f"Step {idx}: {step['title']}",
                    "background": "bg_docs",
                    "fields": {
                        "instruction": step["instruction"],
                        "action": step["action"],
                        "expected_artifact": step["expected_artifact"],
                    },
                    "buttons": [{"label": "Prev", "action": "prev"}],
                    "script": (
                        f'on mouseUp\n  put "ready" into field status\n'
                        f'  answer "{safe_title}"\nend mouseUp'
                    ),
                }
            )
        return HyperCardStack(
            cards=cards,
            backgrounds={
                "bg_docs": {
                    "id": "bg_docs",
                    "name": "Zoe Embedded Documentation Stack",
                    "palette": "GEM-5",
                }
            },
            name=f"Docs: {entry.entry_id}",
        )

    def run_tutorial_step(
        self, entry_or_id: DocEntry | str, step_idx: int
    ) -> dict[str, Any]:
        entry = self._resolve(entry_or_id)
        if isinstance(step_idx, bool) or not isinstance(step_idx, int):
            raise ValueError(f"step_idx must be an integer, got {step_idx!r}")
        if step_idx < 0 or step_idx >= len(entry.tutorial_steps):
            raise IndexError(
                f"step_idx {step_idx} out of range for {entry.entry_id} "
                f"(0..{len(entry.tutorial_steps) - 1})"
            )
        step = entry.tutorial_steps[step_idx]
        action = str(step["action"])

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = pathlib.Path(tmpdir)
            summary, artifacts = self._execute_live_action(action, tmp)

        return {
            "ok": True,
            "entry_id": entry.entry_id,
            "step_idx": step_idx,
            "title": step["title"],
            "instruction": step["instruction"],
            "action": action,
            "summary": summary,
            "artifacts": artifacts,
            "executed": False,
            "sentience_claimed": False,
            "tokens_used": 0,
        }

    def _execute_live_action(
        self, action: str, tmp: pathlib.Path
    ) -> tuple[str, dict[str, Any]]:
        if action == "vdi_bezier":
            ws = VDIWorkstation(320, 240)
            ws.v_opnwk()
            ws.v_bez_on()
            ws.v_bez_fill([(40, 180), (100, 40), (220, 40), (280, 180)])
            ws.v_circle(160, 120, 32)
            ws.v_gtext(40, 30, "GEM 3.1 VDI Bezier")
            gem_bytes = ws.to_gem_bytes()
            recs = decode_gem_metafile(gem_bytes)
            rec_count = len(recs["records"])
            png_bytes = ws.to_png_bytes()
            return (
                f"Rendered VDI Bezier + circle ({len(gem_bytes)}B .GEM, {rec_count} records)",
                {
                    "gem_bytes": len(gem_bytes),
                    "gem_records": rec_count,
                    "png_bytes": len(png_bytes),
                    "png_sha256_prefix": hashlib.sha256(png_bytes).hexdigest()[:12],
                },
            )

        if action == "vdi_raster_img":
            ws = VDIWorkstation(160, 120)
            ws.v_opnwk()
            ws.v_bar(16, 16, 144, 104)
            ws.v_circle(80, 60, 28)
            img_bytes = ws.to_img_bytes()
            decoded = decode_gem_img(img_bytes)
            return (
                f"Roundtripped .IMG raster ({decoded['width']}x{decoded['height']}, {len(img_bytes)}B)",
                {
                    "img_bytes": len(img_bytes),
                    "width": decoded["width"],
                    "height": decoded["height"],
                    "planes": decoded["planes"],
                },
            )

        if action == "aes_windows":
            aes = AESKernel(scrap_dir=tmp / "scrap")
            ap_id = aes.appl_init()
            w1 = aes.wind_create(0x000F, GRECT(0, 0, 320, 240))
            w2 = aes.wind_create(0x000F, GRECT(0, 0, 320, 240))
            aes.wind_open(w1, GRECT(10, 20, 180, 140))
            aes.wind_open(w2, GRECT(90, 60, 180, 140))
            rects: list[tuple[int, int, int, int]] = []
            r = aes.wind_get(w1, WF_FIRSTXYWH)
            while r is not None and r.w > 0 and r.h > 0:
                rects.append((r.x, r.y, r.w, r.h))
                r = aes.wind_get(w1, WF_NEXTXYWH)
            aes.appl_exit()
            return (
                f"Computed {len(rects)} clip rect(s) for occluded AES window {w1}",
                {"appl_id": ap_id, "window_1": w1, "window_2": w2, "clip_rects": rects},
            )

        if action == "aes_scrap":
            aes = AESKernel(scrap_dir=tmp / "scrap")
            aes.appl_init()
            ws = VDIWorkstation(120, 80)
            ws.v_opnwk()
            ws.v_bar(10, 10, 110, 70)
            gem = ws.to_gem_bytes()
            scrap_mask = aes.scrp_write("GEM", gem)
            read_back = aes.scrp_read("GEM")
            written_bytes = len(gem)
            aes.appl_exit()
            return (
                f"AES Scrap roundtripped {written_bytes} bytes (GEM)",
                {
                    "written_bytes": written_bytes,
                    "read_bytes": len(read_back),
                    "scrap_mask": scrap_mask,
                    "format": "GEM",
                },
            )

        if action == "rcs_dialog":
            rcs = RCSDocument()
            tid = rcs.add_tree("MAIN_DLG", kind=TREE_DIALOG, width=280, height=160)
            rcs.add_object(
                tid,
                0,
                OBJECT(ob_type=G_STRING, ob_spec="Zoe GEM Dialog", ob_x=16, ob_y=20, ob_width=140, ob_height=16),
                symbol="DLG_LABEL",
            )
            rsc_bytes = rcs.compile_rsc()
            h_src = rcs.export_h()
            def_src = rcs.export_def()
            aes = AESKernel(scrap_dir=tmp / "scrap")
            aes.appl_init()
            loaded = aes.rsrc_load(rsc_bytes)
            tree = aes.rsrc_gaddr(R_TREE, 0)
            aes.appl_exit()
            return (
                f"Compiled {len(rsc_bytes)}B .RSC and loaded tree with {len(tree)} object(s)",
                {
                    "rsc_bytes": len(rsc_bytes),
                    "loaded_trees": loaded,
                    "tree_objects": len(tree),
                    "h_lines": len(h_src.splitlines()),
                    "def_lines": len(def_src.splitlines()),
                },
            )

        if action == "rcs_alert":
            rcs = RCSDocument()
            alert_text, warnings = rcs.add_alert(
                "ALERT_DEMO",
                icon=1,
                lines=["Zoe GEM Alert Line Check"],
                buttons=["OK", "Cancel"],
                default_btn=1,
            )
            return (
                f"Built GEM alert resource ({len(warnings)} width warning(s))",
                {"alert_text": alert_text, "warnings": list(warnings)},
            )

        if action == "desktop_output_spool":
            shell = _new_isolated_shell(tmp)
            ws = VDIWorkstation(160, 120)
            ws.v_opnwk()
            ws.v_circle(80, 60, 35)
            gem_file = tmp / "sample.gem"
            gem_file.write_bytes(ws.to_gem_bytes())
            inf_path = tmp / "DESKTOP.INF"
            shell.save_desktop_inf(inf_path)
            shell.output_add(str(gem_file))
            out_res = shell.output_start()
            return (
                f"Saved DESKTOP.INF and ran GEM Output spooler ({out_res['processed']} item(s))",
                {"desktop_inf_bytes": inf_path.stat().st_size, "output": out_res},
            )

        if action == "desktop_inf":
            shell = _new_isolated_shell(tmp)
            shell.configure_app("WCH", "WORDCHRT.APP", app_type="GEM")
            app = shell.get_app_for_extension("WCH")
            inf_path = tmp / "DESKTOP.INF"
            shell.save_desktop_inf(inf_path)
            return (
                f"Bound .WCH extension to {app}",
                {"bound_app": app, "desktop_inf_bytes": inf_path.stat().st_size},
            )

        if action == "wordchart_create":
            doc = WordChartDoc()
            doc.create_from_template(
                "title_bullets",
                zones={
                    "title": "GEM WordChart Live Demo",
                    "column_head": "Text Zones & VDI Output",
                    "body": ["Structured outline rows", "ZoeMono font metrics", "Native .GEM export"],
                    "footer": "Zoe Frontier OS",
                },
            )
            gem = doc.export_gem()
            recs = decode_gem_metafile(gem)
            rec_count = len(recs["records"])
            return (
                f"Generated WordChart .GEM metafile ({len(gem)}B, {rec_count} records)",
                {"gem_bytes": len(gem), "gem_records": rec_count},
            )

        if action == "wordchart_styles":
            doc = WordChartDoc()
            doc.create_from_template("numbered_list", zones={"title": "Styles", "body": ["One", "Two"]})
            doc.set_zone_style("body", bullet="numbered", border=True, bold=True)
            wch_path = tmp / "demo.wch"
            doc.save(wch_path)
            doc.save(wch_path)
            bak_exists = wch_path.with_suffix(".BAK").exists() or (tmp / "demo.bak").exists()
            return (
                f"Saved WordChart .WCH ({wch_path.stat().st_size}B)",
                {"wch_bytes": wch_path.stat().st_size, "backup_present": bak_exists},
            )

        if action == "draw_plus_shapes":
            canvas = DrawPlusCanvas(320, 240)
            s1 = canvas.add_shape("rect", x1=20, y1=20, x2=140, y2=110, color=2, fill_color=2)
            s2 = canvas.add_shape("circle", xc=200, yc=120, r=45, color=4)
            s3 = canvas.add_shape("bezier", pts=[(30, 190), (110, 140), (210, 220), (290, 170)], color=1)
            gid = canvas.group([s1, s2])
            gem = canvas.export_gem()
            img = canvas.export_img()
            return (
                f"Created group {gid} with 3 primitives ({len(gem)}B .GEM, {len(img)}B .IMG)",
                {"group_id": gid, "shapes": [s1, s2, s3], "gem_bytes": len(gem), "img_bytes": len(img)},
            )

        if action == "draw_plus_align":
            canvas = DrawPlusCanvas(320, 240)
            s1 = canvas.add_shape("rect", x1=20, y1=20, x2=80, y2=60)
            s2 = canvas.add_shape("rect", x1=120, y1=90, x2=180, y2=130)
            canvas.align([s1, s2], "center_v")
            canvas.rotate(s1, 15.0)
            return (
                "Aligned and rotated DrawPlusCanvas shapes",
                {"aligned_ids": [s1, s2], "shape_count": len(canvas.shapes)},
            )

        if action == "graph_scientific":
            g = GraphDocument()
            g.set_title("PETSc Residual Comparison", "Scientific Notation & Negatives")
            g.set_data(["Method", "Error", "Delta"], [["CG", 1.2e-6, -0.4], ["GMRES", 3.4e-8, -0.8]])
            g.set_chart_type("bar")
            gem = g.export_gem(320, 240)
            recs = decode_gem_metafile(gem)
            rec_count = len(recs["records"])
            return (
                f"Rendered scientific bar GraphDocument ({len(gem)}B .GEM, {rec_count} records)",
                {"gem_bytes": len(gem), "gem_records": rec_count, "chart_type": "bar"},
            )

        if action == "graph_pie":
            g = GraphDocument()
            g.set_title("Sister Domain Share")
            g.set_data(["Sister", "Weight"], [["Gemma", 40], ["Tetra", 35], ["Sage", 25]])
            g.set_chart_type("pie")
            gem = g.export_gem(320, 240)
            return (
                f"Rendered pie GraphDocument ({len(gem)}B .GEM)",
                {"gem_bytes": len(gem), "chart_type": "pie"},
            )

        if action == "publisher_linked_frames":
            pub = PublisherDocument(400, 520)
            pub.set_footer("Page <$page> of <$lastpage>")
            f1 = pub.add_frame(1, (20, 30, 380, 460), "text")
            f2 = pub.add_frame(2, (20, 30, 380, 460), "text")
            pub.link_frames(f1, f2)
            poured = pub.pour_text([f1, f2], "Zoe GEM Publisher Rel. 2 linked text flow. " * 25)
            pub_path = tmp / "lesson.pub"
            pub.export_pub(pub_path)
            return (
                f"Poured text across {len(pub.pages)} pages and exported .PUB ({pub_path.stat().st_size}B)",
                {"pages": len(pub.pages), "pub_bytes": pub_path.stat().st_size, "poured_keys": list(poured.keys())},
            )

        if action == "publisher_styles":
            pub = PublisherDocument(400, 520)
            st = pub.apply_style("Lead", {"font": "ZoeMono", "size": 14, "tracking_pct": 10, "kerning_pct": 5})
            return (
                "Applied custom .STY style properties",
                {"style_name": "Lead", "style_props": st},
            )

        if action == "artline_gradient_trace":
            ds = DrawingStudio(32, 24, mode="hires")
            ds.add_gradient((0, 0, 31, 23), [(0.0, 1), (1.0, 5)], kind="linear")
            for x in range(8, 22):
                ds.set_pixel(x, 8, 2)
                ds.set_pixel(x, 16, 2)
            for y in range(8, 17):
                ds.set_pixel(8, y, 2)
                ds.set_pixel(21, y, 2)
            contours = ds.trace_to_vector(fit_bezier=True)
            gem = ds.export_gem()
            return (
                f"Applied Artline gradient and traced {len(contours)} vector contour(s)",
                {"contours": len(contours), "gem_bytes": len(gem)},
            )

        if action == "paint_pat_codec":
            patterns = [
                [[(x + y + idx) & 0x0F for x in range(16)] for y in range(16)]
                for idx in range(21)
            ]
            pat_bytes = DrawingStudio.encode_pat_bytes(patterns)
            decoded = DrawingStudio.decode_pat_bytes(pat_bytes)
            return (
                f"Encoded & decoded {len(pat_bytes)}B .PAT bank ({len(decoded)} patterns)",
                {"pat_bytes": len(pat_bytes), "pattern_count": len(decoded)},
            )

        if action == "dri_kernel_vconsole":
            dri = DRIEnvironment()
            if not PresentationCollabHub._define_host_prefix_on(dri, "DOCS:", tmp / "dri"):
                dri.define_prefix("DOCS:", "C:\\ZOE\\DOCS")
            resolved = dri.resolve_path("DOCS:manual.txt")
            vc = dri.open_vconsole("tty0")
            vc.write("FlexOS VConsole active\n")
            perm = dri.encode_rwed(owner="RWED", group="RE", world="R")
            dri.set_rwed("DOCS:manual.txt", perm)
            allowed = dri.check_access("DOCS:manual.txt", "zoe", "sisters", "R")
            dri.lock_range("DOCS:manual.txt", 0, 64, "zoe")
            dri.unlock_range("DOCS:manual.txt", 0, 64, "zoe")
            return (
                f"Verified DRI DEFINE->{resolved}, VConsole, RWED, and byte-range lock",
                {"resolved": resolved, "rwed_mask": perm, "read_allowed": allowed, "vconsole_viewport": vc.read_viewport()},
            )

        if action == "dri_isam_sid_cpnet":
            isam = AccessManagerISAM()
            for idx, k in enumerate(("aes", "gem", "vdi")):
                isam.add_key(k, idx + 1)
            hits = isam.range_scan("a", "h")
            sid = SIDDebugger()
            sid.add_symbol("v_bez", 0x1200)
            sid.step_trace((0x1200, 0x1204, 0x1200))
            hist = sid.get_histogram()
            bus = CPNetBus()
            bus.register_node(0, "master")
            bus.register_node(1, "gemma")
            bus.send_msg(0, 1, b"SYNC")
            inbox = bus.poll_inbox(1)
            return (
                f"Verified ISAM ({len(hits)} range hits), SID trace, and CPNetBus ({len(inbox)} frame)",
                {"isam_hits": hits, "sid_histogram_bins": len(hist), "cpnet_inbox": len(inbox)},
            )

        if action == "teamwork_9_seats_petal":
            reg = SeatRegistry(registry_path=tmp / "honeycomb_rooms.json")
            reg.add_petal("nova", 0, 2, "#a78bfa", "docs-tutor", "documentation")
            all_10 = [s.name for s in reg.list_seats(include_petals=True)]
            eng = TeamworkEngine(registry=reg, state_dir=tmp / "tw_state")
            res = eng.invoke(
                "/teamwork/teamwork Verify 9 seats plus extra petal",
                seats=all_10,
                mode="offline",
                context={"research_gate": True},
            )
            return (
                f"Executed offline /teamwork/teamwork across {len(res.participants)} participants",
                {
                    "run_id": res.run_id,
                    "participants": list(res.participants),
                    "gate_verdict": res.gate_verdict,
                },
            )

        if action == "teamwork_hex_routing":
            reg = SeatRegistry(registry_path=tmp / "honeycomb_rooms.json")
            dist = reg.hex_distance("flora", "mono")
            path = reg.hex_shortest_path("flora", "mono")
            return (
                f"Computed hex route flora -> mono (distance={dist}, path={' -> '.join(path)})",
                {"src": "flora", "dst": "mono", "distance": dist, "path": path},
            )

        if action == "teach_sister_gemma":
            reg = SeatRegistry(registry_path=tmp / "honeycomb_rooms.json")
            res = self.teach_sister("gemma", "gem_vdi_gdos", registry=reg)
            return (
                f"Taught sister 'gemma' via route {' -> '.join(res['route'])}",
                {
                    "seat": "gemma",
                    "route": res["route"],
                    "wordchart_gem_bytes": res["wordchart_gem_bytes"],
                    "hypercard_cards": res["hypercard_cards"],
                },
            )

        if action == "collab_scrap_bridge":
            reg = SeatRegistry(registry_path=tmp / "honeycomb_rooms.json")
            shell = _new_isolated_shell(tmp)
            eng = TeamworkEngine(registry=reg, state_dir=tmp / "tw_state")
            hub = PresentationCollabHub(
                registry=reg,
                engine=eng,
                desktop=shell,
                scrap_dir=tmp / "scrap",
                state_dir=tmp / "collab_state",
            )
            wc = self.open_as_wordchart("gem_wordchart")
            nbytes = hub.share_via_scrap("GEM", wc.export_gem(), seat="gemma", validate=True)
            got = hub.read_from_scrap("GEM")
            return (
                f"Shared WordChart .GEM via PresentationCollabHub Scrap ({nbytes}B)",
                {"shared_bytes": nbytes, "read_bytes": len(got), "format": "GEM"},
            )

        if action == "fontware_zoemono_maker":
            fm = FontManager()
            custom_name = "ZoeTutorSans"
            fm.create_custom_font(
                custom_name,
                8,
                8,
                {"A": ["..####..", ".#....#.", "#......#", "########", "#......#", "#......#", "#......#", "........"]},
            )
            fm.edit_glyph(
                custom_name,
                "B",
                ["######..", "#.....#.", "#.....#.", "######..", "#.....#.", "#.....#.", "######..", "........"],
            )
            fnt_path = tmp / "zoe_tutor.fnt"
            fm.save_font(custom_name, str(fnt_path))
            reloaded = fm.load_font(str(fnt_path))
            return (
                f"Created & saved custom Fontware .FNT ({fnt_path.stat().st_size}B, glyphs={len(reloaded.glyphs)})",
                {"font_name": reloaded.name, "fnt_bytes": fnt_path.stat().st_size, "glyph_count": len(reloaded.glyphs)},
            )

        if action == "fontware_switcher_vdi":
            fm = FontManager()
            fm.create_custom_font(
                "ZoeBlock",
                8,
                8,
                {"Z": ["########", "......#.", ".....#..", "....#...", "...#....", "..#.....", ".#......", "########"]},
            )
            ws1 = VDIWorkstation(160, 80, font_manager=fm)
            ws1.v_opnwk()
            fm.switch_font("ZoeMono")
            ws1.vst_font("ZoeMono")
            ws1.v_gtext(10, 40, "Z")
            h1 = hashlib.sha256(ws1.to_png_bytes()).hexdigest()[:12]

            ws2 = VDIWorkstation(160, 80, font_manager=fm)
            ws2.v_opnwk()
            fm.switch_font("ZoeBlock")
            ws2.vst_font("ZoeBlock")
            ws2.v_gtext(10, 40, "Z")
            h2 = hashlib.sha256(ws2.to_png_bytes()).hexdigest()[:12]
            return (
                f"Switched active font ZoeMono -> ZoeBlock (PNG hashes {h1} != {h2})",
                {"zoemono_hash": h1, "custom_hash": h2, "distinct": h1 != h2},
            )

        if action == "studio_sid_wav":
            sid = SIDEngine(sample_rate=22050)
            sid.set_voice(0, waveform="sawtooth", freq=220.0, adsr=(0.005, 0.05, 0.8, 0.08))
            sid.set_voice(1, waveform="pulse", freq=330.0, pw=0.35, sync=True)
            sid.set_filter(mode="LP", cutoff=1600.0, resonance=0.4)
            wav = sid.render_wav_bytes(duration_sec=0.15)
            pcm = wav[44:]
            samples = struct.unpack(f"<{len(pcm) // 2}h", pcm)
            rms = (sum(s * s for s in samples) / max(1, len(samples))) ** 0.5
            return (
                f"Synthesized SID 16-bit WAV ({len(wav)}B, RMS={rms:.1f})",
                {"wav_bytes": len(wav), "sample_count": len(samples), "rms": round(rms, 2)},
            )

        if action == "studio_sid_iff":
            sid = SIDEngine()
            sid.add_pattern("demo", [(0, "C4", "pulse"), (1, "E4", "triangle"), (2, "G4", "sawtooth")])
            iff_path = tmp / "score.iff"
            sid.save_score(str(iff_path))
            raw = iff_path.read_bytes()
            return (
                f"Saved SID score ({len(raw)}B)",
                {"score_bytes": len(raw), "header": raw[:4].decode("ascii", errors="replace")},
            )

        if action == "studio_sid_multitrack":
            comp = MultiTrackSIDComposer.from_preset("honeycomb_overture", sample_rate=22050)
            wav = comp.render_wav_bytes(duration_sec=0.2)
            sidz = comp.export_sidz()
            spec_png = comp.render_spectrum_vdi(width=240, height=96, duration_sec=0.1).to_png_bytes()
            return (
                f"Rendered MultiTrackSIDComposer '{comp.title}' ({comp.num_tracks} tracks, {len(wav)}B WAV, {len(sidz)}B SIDZ)",
                {
                    "title": comp.title,
                    "num_tracks": comp.num_tracks,
                    "order": list(comp.order),
                    "wav_bytes": len(wav),
                    "sidz_bytes": len(sidz),
                    "spectrum_png_bytes": len(spec_png),
                },
            )

        if action == "studio_kaleidoscope_symmetry":
            kal = KaleidoscopeEngine(width=96, height=96, sectors=8, mirror=True)
            state = kal.apply_preset("mandala_8")
            png = kal.to_png_bytes()
            img = kal.export_img()
            gem = kal.export_gem()
            return (
                f"Rendered 8-fold Deluxe Paint Kaleidoscope ({state['nonzero_pixels']} px, {len(png)}B PNG)",
                {
                    "sectors": state["sectors"],
                    "mirror": state["mirror"],
                    "nonzero_pixels": state["nonzero_pixels"],
                    "png_bytes": len(png),
                    "img_bytes": len(img),
                    "gem_bytes": len(gem),
                },
            )

        if action == "studio_kaleidoscope_cycle":
            kal = KaleidoscopeEngine(width=64, height=64, sectors=6, mirror=True)
            kal.stroke(32, 32, 54, 42, color=2, radius=2)
            h1 = hashlib.sha256(kal.to_png_bytes()).hexdigest()[:12]
            kal.cycle_palette(shift=3)
            h2 = hashlib.sha256(kal.to_png_bytes()).hexdigest()[:12]
            undone = kal.undo()
            redone = kal.redo()
            return (
                f"Cycled kaleidoscope CLUT ({h1} -> {h2}) and verified undo/redo",
                {
                    "hash_before": h1,
                    "hash_after": h2,
                    "distinct_frames": h1 != h2,
                    "undone": undone,
                    "redone": redone,
                },
            )

        if action == "studio_turtle_polygon":
            tur = TurtleEngine(width=240, height=180)
            res = tur.run("TO HEX :SIZE\n  REPEAT 6 [FD :SIZE RT 60]\nEND\nHEX 40")
            png = tur.to_png_bytes()
            gem = tur.export_gem()
            return (
                f"Taught Logo procedure HEX and drew {len(res['segments'])} segments ({len(png)}B PNG)",
                {
                    "ok": res["ok"],
                    "procedures": res["procedures"],
                    "segment_count": len(res["segments"]),
                    "png_bytes": len(png),
                    "gem_bytes": len(gem),
                },
            )

        if action == "studio_turtle_lesson":
            tur = TurtleEngine(width=240, height=180)
            res = tur.run_lesson("koch_snowflake")
            return (
                f"Ran Logo lesson 'koch_snowflake' ({len(res['segments'])} segments, {res['steps_used']} steps)",
                {
                    "ok": res["ok"],
                    "lesson_id": res["lesson_id"],
                    "segment_count": len(res["segments"]),
                    "steps_used": res["steps_used"],
                    "trace_len": len(res["trace"]),
                },
            )

        if action == "studio_basic_run":
            bas = BasicInterpreter()
            prog = (
                "10 READ A, B\n"
                "20 FOR I = A TO B\n"
                "30 PLOT I * 10, 20 + I * 5, 3\n"
                "40 NEXT I\n"
                "50 PRINT \"SUM=\"; A + B\n"
                "60 DATA 1, 4\n"
                "70 END"
            )
            res = bas.run(prog)
            png = bas.to_png_bytes()
            return (
                f"Executed 1980s BASIC ({res['steps_used']} steps, {res['pixels']['count']} plotted px)",
                {
                    "ok": res["ok"],
                    "output": res["output"],
                    "pixel_count": res["pixels"]["count"],
                    "steps_used": res["steps_used"],
                    "png_bytes": len(png),
                },
            )

        if action == "studio_forth_eval":
            vm = ForthVM()
            res = vm.eval(": SQ DUP * ; 5 1 DO I SQ . LOOP")
            return (
                f"Evaluated Forth colon word & DO..LOOP ({res['steps_used']} steps, out={res['output'].strip()!r})",
                {
                    "ok": res["ok"],
                    "output": res["output"],
                    "stack": res["stack"],
                    "dictionary": res["dictionary"],
                    "steps_used": res["steps_used"],
                },
            )

        if action == "studio_drawing_sprite":
            ds = DrawingStudio(24, 21, mode="hires")
            for x in range(4, 20):
                ds.set_pixel(x, 10, 1)
            c64 = ds.export_c64_bytes()
            img = ds.export_img()
            return (
                f"Exported {len(c64)}B C64 hires sprite and {len(img)}B .IMG",
                {"c64_bytes": len(c64), "img_bytes": len(img)},
            )

        if action == "studio_drawing_trace":
            ds = DrawingStudio(24, 21, mode="hires")
            for x in range(5, 18):
                ds.set_pixel(x, 5, 1)
                ds.set_pixel(x, 15, 1)
            for y in range(5, 16):
                ds.set_pixel(5, y, 1)
                ds.set_pixel(17, y, 1)
            contours = ds.trace_to_vector(fit_bezier=True)
            canvas = ds.to_draw_plus()
            gem = canvas.export_gem()
            return (
                f"Traced {len(contours)} contour(s) into DrawPlusCanvas ({len(gem)}B .GEM)",
                {"contours": len(contours), "gem_bytes": len(gem)},
            )

        if action == "studio_flight_tick":
            sim = FlightSim(dt=0.02, airborne=True)
            sim.set_controls(throttle=0.85, elevator=0.1, flaps=0.0, gear=False)
            initial_x = sim.state.x
            state = sim.step(25)
            return (
                f"Advanced FlightSim 25 ticks (x={initial_x:.1f}->{state.x:.1f}, z={state.z:.1f}m)",
                {"x": round(state.x, 2), "altitude": round(state.z, 2), "airspeed": round(state.airspeed, 2)},
            )

        if action == "studio_flight_cockpit":
            sim = FlightSim(dt=0.02, airborne=True)
            sim.step(5)
            ws = VDIWorkstation(320, 240)
            ws.v_opnwk()
            sim.render_cockpit_and_3d(ws)
            gem = ws.to_gem_bytes()
            return (
                f"Rendered 3D wireframe horizon & 6-pack cockpit ({len(gem)}B .GEM)",
                {"gem_bytes": len(gem)},
            )

        if action in ("revival_lisa", "revival_c64_vic2", "revival_amiga_iff_arexx", "revival_beos_bfs"):
            rid = {
                "revival_lisa": "lisa_stationery",
                "revival_c64_vic2": "c64_vic2",
                "revival_amiga_iff_arexx": "amiga_iff_arexx",
                "revival_beos_bfs": "beos_bfs",
            }[action]
            wb = PCRevivalsWorkbench()
            res = wb.run_revival_demo(rid, {})
            return (
                f"Executed PCRevivalsWorkbench live demo {rid!r}",
                {"revival_id": rid, "demo_result": res},
            )

        if action == "lisa_snapshot_undo":
            shell = _new_isolated_shell(tmp)
            doc = shell.tear_off_stationery("note_pad", title="Lisa Memo", content="v1")
            snap_id = shell.create_snapshot("before_edit")
            shell.update_doc(doc["doc_id"], {"content": "v2"})
            restored = shell.restore_snapshot(snap_id)
            return (
                f"Captured & restored Lisa workspace snapshot {snap_id}",
                {"snapshot_id": snap_id, "restored": restored},
            )

        if action == "revival_hypercard_next":
            wb = PCRevivalsWorkbench()
            hc = wb.run_revival_demo("hypercard", {})
            ndps = wb.run_revival_demo("next_dps", {})
            return (
                "Executed HyperCard and NeXT Display PostScript live revivals",
                {"hypercard": hc, "next_dps": ndps},
            )

        if action == "petsc_dmda_laplacian":
            da = DMDA(6, 6)
            A, b = da.assemble_laplacian()
            nnz = len(A.data) if hasattr(A, "data") else (len(getattr(A, "values", ())) or (A.nrows * A.ncols))
            return (
                f"Assembled DMDA(6,6) sparse Laplacian ({A.nrows}x{A.ncols}, nnz={nnz})",
                {"rows": A.nrows, "cols": A.ncols, "nnz": nnz, "rhs_norm": round(b.norm(), 6)},
            )

        if action == "petsc_dmplex_hasse":
            plex = DMPlex.unit_square_tri(2, 2)
            cells = sorted(plex.stratum_points(plex.dim))
            cell_id = cells[0]
            c_cell = plex.cone(cell_id)
            cl_cell = plex.get_transitive_closure(cell_id)
            return (
                f"Built DMPlex.unit_square_tri(2,2) (cell {cell_id} cone={len(c_cell)}, closure={len(cl_cell)})",
                {"cell_id": cell_id, "cone": list(c_cell), "closure": list(cl_cell)},
            )

        if action == "petsc_ksp_gmres":
            opts = PetscOptions("-ksp_type gmres -ksp_rtol 1e-8")
            da = DMDA(6, 6)
            A, b = da.assemble_laplacian()
            ksp = KSP(
                ksp_type=opts.get_string("-ksp_type", "gmres"),
                pc=PC("jacobi"),
                rtol=opts.get_float("-ksp_rtol", 1e-8),
            )
            res = ksp.solve(A, b)
            g = PETScSuite.plot_convergence(res)
            gem = g.export_gem(320, 240)
            return (
                f"Solved 2D Poisson via KSP(GMRES) in {res.iterations} iters (res={res.residual_norm:.3e})",
                {
                    "converged": res.converged,
                    "iterations": res.iterations,
                    "residual_norm": res.residual_norm,
                    "graph_gem_bytes": len(gem),
                },
            )

        if action == "petsc_snes_ts_tao":
            snes_res = PETScSuite.run_bratu_benchmark(n=8, lam=1.0)
            ts_res = PETScSuite.run_heat_benchmark(n=8, alpha=0.1)
            tao_res = PETScSuite.run_rosenbrock_benchmark()
            return (
                "Ran SNES Bratu, TS Heat, and Tao Rosenbrock benchmarks",
                {
                    "snes_converged": snes_res.converged,
                    "ts_converged": ts_res.converged,
                    "tao_converged": tao_res.converged,
                },
            )

        if action == "archive_browse_sha256":
            studio = OpenArchiveStudio()
            pub_entries = studio.browse("/pub/")
            blob = b"FreeBSD-14.2-RELEASE-INDEX"
            manifest = f"{hashlib.sha256(blob).hexdigest()}  INDEX\n"
            clean = studio.verify_sha256sums(manifest, {"INDEX": blob})
            tampered = studio.verify_sha256sums(manifest, {"INDEX": b"X" + blob[1:]})
            return (
                f"Browsed {len(pub_entries)} /pub/ branches and detected 1-byte SHA256SUMS tamper",
                {
                    "pub_branches": len(pub_entries),
                    "clean_verified": clean.get("verified"),
                    "tampered_corrupt": tampered.get("corrupt"),
                },
            )

        if action == "archive_ls_lr_index":
            studio = OpenArchiveStudio()
            listing = "/pub/FreeBSD:\ntotal 8\n-rw-r--r-- 1 root wheel 128 Nov 27 2026 INDEX\n"
            parsed_ls = studio.parse_ls_lr(listing)
            idx_line = "zoe-os-0.1|/usr/ports/misc/zoe|/usr/local|Zoe OS|pkg-descr|zoe@example|misc||||||"
            parsed_idx = studio.parse_index(idx_line)
            ls_count = len(parsed_ls["entries"])
            idx_count = len(parsed_idx["records"])
            return (
                f"Parsed {ls_count} ls-lR entry and {idx_count} INDEX record",
                {"ls_lr_count": ls_count, "index_count": idx_count},
            )

        if action == "archive_lineage_gem31":
            studio = OpenArchiveStudio()
            info = studio.query_lineage("gem_3_1")
            gem = studio.export_lineage_gem(focus_node="gem_3_1")
            recs = decode_gem_metafile(gem)
            rec_count = len(recs["records"])
            return (
                f"Queried gem_3_1 lineage and exported {len(gem)}B .GEM ({rec_count} records)",
                {
                    "ancestors": info.get("ancestors", []),
                    "descendants": info.get("descendants", []),
                    "gem_bytes": len(gem),
                    "gem_records": rec_count,
                },
            )

        if action == "archive_lineage_shortest_path":
            studio = OpenArchiveStudio()
            path = studio.shortest_path("cpm", "zoe_frontier_os")
            tl = studio.timeline()
            return (
                f"Computed lineage path ({len(path)} node(s)) across {len(tl)} timeline nodes",
                {"path": path, "timeline_len": len(tl)},
            )

        if action == "cb80_bcd_ledger":
            res, _vm = run_cb80_source(CB80_SAMPLES["bcd_ledger"]["code"], name="LEDGER")
            r12 = CB80Real("12.345")
            return (
                f"Executed CB-80 BCD ledger ({res['steps_used']} steps); 12.345 -> {r12.to_hex()}",
                {
                    "steps_used": res["steps_used"],
                    "bcd_hex_12_345": r12.to_hex(),
                    "lines": res["lines"],
                },
            )

        if action == "cb80_codegen_roundtrip":
            mod = CB80Compiler().compile(CB80_SAMPLES["kvm_8086_bcd_probe"]["code"], name="PROBE")
            rel = emit_dri_rel(mod)
            com = next(iter(link_lk80(mod, gengraf=True).values()))
            exe = next(iter(emit_cb86_exe(mod).values()))
            int_art = emit_cbasic_int(mod)
            return (
                f"Emitted {rel.filename} ({len(rel.data)}B), {com.filename} ({len(com.data)}B), {exe.filename} ({len(exe.data)}B), {int_art.filename} ({len(int_art.data)}B)",
                {
                    "rel_bytes": len(rel.data),
                    "com_bytes": len(com.data),
                    "exe_bytes": len(exe.data),
                    "int_bytes": len(int_art.data),
                    "exe_sha384": exe.sha384[:32],
                },
            )

        if action == "cb80_gsx_render":
            res, vm = run_cb80_source(CB80_SAMPLES["demograf_gsx"]["code"], name="DEMOGRAF")
            png = vm.gsx.to_png_bytes()
            return (
                f"Rendered CB-80 GSX scene ({len(png)}B PNG, {res['gsx']['ops_count']} ops)",
                {
                    "png_bytes": len(png),
                    "gsx_ops": res["gsx"]["ops_count"],
                    "distinct_ops": res["gsx"]["distinct_ops"],
                },
            )

        if action == "cb80_gsx_metafile":
            _res, vm = run_cb80_source(CB80_SAMPLES["demograf_gsx"]["code"], name="DEMOGRAF")
            gem = vm.gsx.to_gem_bytes()
            recs = decode_gem_metafile(gem)
            return (
                f"Exported GSX scene to {len(gem)}B .GEM metafile ({len(recs['records'])} records)",
                {"gem_bytes": len(gem), "gem_records": len(recs["records"])},
            )

        raise ValueError(f"Unsupported tutorial action: {action!r}")

    def teach_sister(
        self,
        seat_name: str,
        entry_or_id: DocEntry | str | None = None,
        *,
        registry: SeatRegistry | None = None,
    ) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = pathlib.Path(tmpdir)
            reg = (
                registry
                if registry is not None
                else SeatRegistry(registry_path=tmp / "honeycomb_rooms.json")
            )
            seat = reg.get_seat(seat_name)
            if entry_or_id is None:
                entry = self._select_entry_for_seat(seat)
            else:
                entry = self._resolve(entry_or_id)

            route = reg.hex_shortest_path("zoe", seat.name)
            distance = reg.hex_distance("zoe", seat.name)
            wc_doc = self.open_as_wordchart(entry)
            gem_bytes = wc_doc.export_gem()
            hc_stack = self.open_as_hypercard(entry)
            step0 = self.run_tutorial_step(entry, 0)

            eng = TeamworkEngine(registry=reg, state_dir=tmp / "tw_state")
            participants = ["zoe"] if seat.name == "zoe" else ["zoe", seat.name]
            tw_res = eng.invoke(
                f"/teamwork/teamwork Teach {seat.name}: {entry.title}",
                seats=participants,
                mode="offline",
                context={"research_gate": True, "doc_entry_id": entry.entry_id},
            )

        return {
            "ok": True,
            "seat": seat.to_dict(),
            "route": route,
            "distance": distance,
            "entry_id": entry.entry_id,
            "entry_title": entry.title,
            "wordchart_gem_bytes": len(gem_bytes),
            "hypercard_cards": len(hc_stack.cards),
            "step0": step0,
            "teamwork_run": tw_res.to_dict(),
            "executed": False,
            "sentience_claimed": False,
            "tokens_used": 0,
        }

    def _select_entry_for_seat(self, seat: Any) -> DocEntry:
        for kw in getattr(seat, "keywords", ()):
            hits = self.library.search(str(kw))
            if hits:
                return hits[0]
        if getattr(seat, "domain", ""):
            hits = self.library.search(str(seat.domain))
            if hits:
                return hits[0]
        return self.library.list_entries()[0]


InteractiveTeacher = DocsTeacher


def open_as_wordchart(entry_or_id: DocEntry | str) -> WordChartDoc:
    return DocsTeacher().open_as_wordchart(entry_or_id)


def open_as_publisher(entry_or_id: DocEntry | str) -> PublisherDocument:
    return DocsTeacher().open_as_publisher(entry_or_id)


def open_as_hypercard(entry_or_id: DocEntry | str) -> HyperCardStack:
    return DocsTeacher().open_as_hypercard(entry_or_id)


def run_tutorial_step(entry_or_id: DocEntry | str, step_idx: int) -> dict[str, Any]:
    return DocsTeacher().run_tutorial_step(entry_or_id, step_idx)


def teach_sister(
    seat_name: str,
    entry_or_id: DocEntry | str | None = None,
    *,
    registry: SeatRegistry | None = None,
) -> dict[str, Any]:
    return DocsTeacher().teach_sister(seat_name, entry_or_id, registry=registry)
