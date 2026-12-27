"""Embedded In-OS Documentation Catalog across all 7 domains (Feature F23).

All manuals, Digital Research & GEM references, Zoe/Teamwork guides, Typography
guides, Creative Studio tutorials, PC-Era innovation research, PETSc solver docs,
and Open-Archive catalogs live directly inside Python data structures - zero
external markup files required.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any


DOC_CATEGORIES: tuple[str, ...] = (
    "GEM & Digital Research",
    "Zoe OS & Teamwork",
    "Typography & Fontware",
    "Creative Studio",
    "PC-Era Innovations & Revivals",
    "PETSc Scientific Computing",
    "Open-Archive & Software Lineage",
)

_WORD_RE = re.compile(r"[a-z0-9_]+")


@dataclass(frozen=True)
class DocEntry:
    """Single embedded OS manual, tutorial, or research reference entry."""

    entry_id: str
    title: str
    category: str
    domain: str
    summary: str
    body: str
    source_path: str
    keywords: tuple[str, ...]
    sisters: tuple[str, ...]
    related_modules: tuple[str, ...]
    tutorial_steps: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "title": self.title,
            "category": self.category,
            "domain": self.domain,
            "summary": self.summary,
            "body": self.body,
            "source_path": self.source_path,
            "keywords": list(self.keywords),
            "sisters": list(self.sisters),
            "related_modules": list(self.related_modules),
            "tutorial_steps": [dict(step) for step in self.tutorial_steps],
        }


def _step(
    idx: int,
    title: str,
    instruction: str,
    action: str,
    expected_artifact: str,
    **params: Any,
) -> dict[str, Any]:
    return {
        "step_idx": idx,
        "title": title,
        "instruction": instruction,
        "action": action,
        "expected_artifact": expected_artifact,
        "params": dict(params),
    }


def _entry(
    entry_id: str,
    title: str,
    category: str,
    domain: str,
    summary: str,
    body: str,
    keywords: tuple[str, ...],
    sisters: tuple[str, ...],
    related_modules: tuple[str, ...],
    tutorial_steps: tuple[dict[str, Any], ...],
) -> DocEntry:
    return DocEntry(
        entry_id=entry_id,
        title=title,
        category=category,
        domain=domain,
        summary=summary,
        body=body,
        source_path=f"embedded://zoe_frontier_os/docs_library/{entry_id}",
        keywords=keywords,
        sisters=sisters,
        related_modules=related_modules,
        tutorial_steps=tutorial_steps,
    )


_EMBEDDED_CATALOG: tuple[DocEntry, ...] = (
    # ------------------------------------------------------------------
    # Domain 1: GEM & Digital Research
    # ------------------------------------------------------------------
    _entry(
        entry_id="gem_vdi_gdos",
        title="GEM VDI, GDOS & Bezier Reference",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "Virtual Device Interface (VDI) workstation lifecycle, GDOS ASSIGN.SYS, "
            "NDC/RC coordinates, primitives, GDPs, GEM 3.1 Beziers, MFDB raster ops, "
            ".GEM metafiles, and .IMG planar RLE codecs."
        ),
        body=(
            "Digital Research GEM Virtual Device Interface (VDI) provides device-independent "
            "graphics across screen, printer, plotter, camera, and metafile workstations.\n"
            "1. Workstation Lifecycle & GDOS:\n"
            "   - v_opnwk (opcode 1H), v_opnvwk (64H), v_clswk (2H), v_clsvwk (65H), v_clrwk (3H), vs_clip (81H).\n"
            "   - Coordinates support Raster Coordinates (RC: pixel space) and Normalized Device Coordinates "
            "(NDC: 0..32767). GDOSManager and AssignSysConfig parse ASSIGN.SYS device mappings (01p screen, "
            "11..20 plotter, 21..30 printer, 31..40 metafile, 41..50 camera) and load soft fonts.\n"
            "2. Output Primitives, GDPs & GEM 3.1 Beziers:\n"
            "   - Primitives: v_pline (6H), v_pmarker (7H), v_gtext (8H), v_fillarea (9H), v_cellarray (AH), "
            "vr_recfl (72H), v_contourfill (67H).\n"
            "   - Generalized Drawing Primitives (opcode 11, sub-IDs 1..10): v_bar, v_arc, v_pieslice, "
            "v_circle, v_ellipse, v_ellarc, v_ellpie, v_rbox, v_rfbox, v_justified.\n"
            "   - GEM 3.1 Bezier Extension: v_bez_on / v_bez_off (opcode B-CH), v_bez (6-CH), v_bez_fill (9-CH) "
            "with bezarr jump/curve flags.\n"
            "3. Attributes, Raster Ops & Native Codecs:\n"
            "   - Writing modes vswr_mode (MD_REPLACE=1, MD_TRANS=2, MD_XOR=3, MD_ERASE=4), vs_color (0..1000 RGB), "
            "MFDB vro_cpyfm (16 logic ops), vrt_cpyfm, vr_trnfm, and v_get_pixel.\n"
            "   - Native .GEM metafile (0xFFFF header/EOF, vm_filename, v_meta_extents) and .IMG planar RLE "
            "(8-word big-endian header, solid runs, pattern runs, vertical scanline repeat, byte-padded rows).\n"
            "4. Live OS Symbols: VDIWorkstation, GDOSManager, AssignSysConfig, MFDB, encode_gem_metafile, decode_gem_img."
        ),
        keywords=(
            "gem",
            "vdi",
            "gdos",
            "bezier",
            "v_bez",
            "v_bez_fill",
            "assign.sys",
            "mfdb",
            "ndc",
            "rc",
            "metafile",
            "img",
            "gdp",
        ),
        sisters=("gemma", "tosi", "tetra"),
        related_modules=("zoe_frontier_os.core.vdi",),
        tutorial_steps=(
            _step(
                0,
                "Open VDIWorkstation, Draw Bezier & Export .GEM",
                "Initialize a VDIWorkstation, enable GEM 3.1 Beziers with v_bez_on(), draw a filled Bezier curve and circle, and validate .GEM metafile bytes.",
                "vdi_bezier",
                "Validated .GEM metafile bytes + PNG render",
            ),
            _step(
                1,
                "Encode & Decode .IMG Planar RLE Raster",
                "Render primitives on VDIWorkstation, export .IMG planar RLE bytes, and roundtrip via decode_gem_img().",
                "vdi_raster_img",
                "Roundtripped .IMG header and pixel dimensions",
            ),
        ),
    ),
    _entry(
        entry_id="gem_aes_toolkit",
        title="GEM AES 12 Libraries & GEM 3.1 Toolkit",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "Application Environment Services (AES) 12 libraries (appl_* through xgrf_*), "
            "GRECT, OBJECT/TEDINFO/ICONBLK/BITBLK/PARMBLK trees, WF_FIRSTXYWH/WF_NEXTXYWH "
            "rectangle clipping, and GEM 3.1 rc_intersect/ob_get_text helpers."
        ),
        body=(
            "GEM Application Environment Services (AES) manages the event loop, menus, dialogs, "
            "alerts, scrap clipboard, file selector, resource loading, and overlapping windows.\n"
            "1. The 12 AES Libraries:\n"
            "   - appl_* (10-19): appl_init, appl_read, appl_write, appl_find, appl_tplay/trecord, appl_exit.\n"
            "   - evnt_* (20-26): evnt_keybd, evnt_button, evnt_mouse, evnt_mesag, evnt_timer, evnt_multi.\n"
            "   - menu_* (30-36): menu_bar, menu_icheck, menu_ienable, menu_tnormal, menu_text, menu_register.\n"
            "   - objc_* (40-47): objc_add, objc_delete, objc_draw, objc_find, objc_offset, objc_order, objc_edit, objc_change.\n"
            "   - form_* (50-56): form_do, form_dial, form_alert, form_error, form_center, form_keybd, form_button.\n"
            "   - graf_* (70-79), scrp_* (80-82), fsel_* (90-91), wind_* (100-108), rsrc_* (110-114), "
            "shel_* (120-127), xgrf_* (130-131).\n"
            "2. Window Rectangle List Clipping & GEM 3.1 Toolkit:\n"
            "   - Overlapping windows expose visible rectangles via WF_FIRSTXYWH and WF_NEXTXYWH under "
            "wind_update(BEG_UPDATE) / wind_update(END_UPDATE), handling MN_SELECTED, WM_REDRAW, WM_MOVED, WM_SIZED.\n"
            "   - GEM 3.1 Programmer's Toolkit adds rc_intersect, rc_equal, rc_union, and ob_get_text.\n"
            "3. Live OS Symbols: AESKernel, GRECT, OBJECT, TEDINFO, ICONBLK, BITBLK, PARMBLK, rc_intersect."
        ),
        keywords=(
            "aes",
            "gem",
            "window",
            "grect",
            "object",
            "wf_firstxywh",
            "evnt_multi",
            "scrp_write",
            "rc_intersect",
            "toolkit",
        ),
        sisters=("gemma", "tosi", "zoe"),
        related_modules=("zoe_frontier_os.core.aes", "zoe_frontier_os.core.tk_host"),
        tutorial_steps=(
            _step(
                0,
                "Create Overlapping AES Windows & Walk Clip Rectangles",
                "Initialize AESKernel, create and open two overlapping windows, and walk WF_FIRSTXYWH/WF_NEXTXYWH rectangle lists.",
                "aes_windows",
                "Non-empty visible clip rectangle list for occluded window",
            ),
            _step(
                1,
                "AES Scrap Clipboard Exchange",
                "Write and read typed clipboard artifacts using scrp_write() and scrp_read().",
                "aes_scrap",
                "Verified scrap roundtrip payload",
            ),
        ),
    ),
    _entry(
        entry_id="gem_rcs",
        title="GEM Resource Construction Set (RCS)",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "Interactive and programmatic MENU, DIALOG, PANEL, ALERT, and FREE tree builder; "
            ".RSC binary compiler, .RSH C header & .DEF/.DFN symbol exporter, and 30-char alert width guard."
        ),
        body=(
            "Digital Research Resource Construction Set (RCS) separates UI geometry and strings from "
            "compiled application logic via external .RSC resource files.\n"
            "1. Tree Types & Parts Box:\n"
            "   - Supports MENU, DIALOG, PANEL, ALERT, and FREE object trees.\n"
            "   - Objects follow ob_next/ob_head/ob_tail tree linkage with sort_hierarchy validation "
            "and parent-child containment checking.\n"
            "2. Binary & Source Exports:\n"
            "   - compile_rsc() emits binary .RSC loaded directly by AESKernel.rsrc_load() and queried by rsrc_gaddr().\n"
            "   - export_h() / export_rsh() emit C header definitions and export_def() emits .DEF/.DFN symbol indices.\n"
            "   - Alert builder enforces GEM's >30-character line width warning for clean dialog layout.\n"
            "3. Live OS Symbols: RCSDocument, RCSTree, RCSError."
        ),
        keywords=("rcs", "rsc", "rsh", "def", "dialog", "alert", "menu", "rsrc_load", "gem"),
        sisters=("gemma", "mono"),
        related_modules=("zoe_frontier_os.core.rcs", "zoe_frontier_os.core.aes"),
        tutorial_steps=(
            _step(
                0,
                "Build DIALOG Tree, Compile .RSC & Load in AESKernel",
                "Construct a DIALOG tree in RCSDocument, export .H/.DEF symbols, compile .RSC bytes, and load via AESKernel.rsrc_load().",
                "rcs_dialog",
                "Compiled .RSC byte stream and resolved AES tree address",
            ),
            _step(
                1,
                "Validate GEM Alert Line-Width Discipline",
                "Build an ALERT resource and inspect RCSDocument's 30-character line-width diagnostic.",
                "rcs_alert",
                "Alert string and warning check result",
            ),
        ),
    ),
    _entry(
        entry_id="gem_desktop_output",
        title="GEM Desktop 1.0/3.x & GEM Output",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "Spatial GEM Desktop with drives, Trash, Printer, Clipboard, DESKTOP.INF (#E/#G/#P/#W/#M/#T/#F/#D), "
            "Configure Application bindings, and GEM Output (OUTPUT.APP) .LIS batch spooling."
        ),
        body=(
            "GEM Desktop 1.0 through 3.x delivers a direct-manipulation spatial workspace backed by "
            "DESKTOP.INF persistence and the GEM Output batch rendering spooler.\n"
            "1. Spatial Desktop & DESKTOP.INF:\n"
            "   - Iconic desktop drives, Trash, Printer, Clipboard, and Lisa-inspired Stationery Pads.\n"
            "   - DESKTOP.INF directives (#E environment, #G/#P/#F/#D application bindings, #W window geometries, "
            "#M drive icons, #T trash icon) persist workspace layout and extension associations.\n"
            "2. GEM Output (OUTPUT.APP):\n"
            "   - Queues up to 36 .GEM/.IMG/.WCH/.GRF items in .LIS batch lists across Screen, Printer, "
            "Plotter, Camera, and Metafile drivers with crop/scale/mosaic options.\n"
            "3. Live OS Symbols: DesktopShell, DesktopPreferences."
        ),
        keywords=("desktop", "desktop.inf", "output", "output.app", "lis", "configure application", "gem"),
        sisters=("tosi", "zoe", "gemma"),
        related_modules=("zoe_frontier_os.desktop.desktop_shell",),
        tutorial_steps=(
            _step(
                0,
                "Queue Batch Item in GEM Output & Save DESKTOP.INF",
                "Save DESKTOP.INF via DesktopShell and enqueue/run a GEM Output batch job.",
                "desktop_output_spool",
                "Saved DESKTOP.INF file and GEM Output batch summary",
            ),
            _step(
                1,
                "Inspect Configure Application Extension Bindings",
                "Register an application extension binding and verify DesktopShell preference state.",
                "desktop_inf",
                "Updated DESKTOP.INF configuration",
            ),
        ),
    ),
    _entry(
        entry_id="gem_wordchart",
        title="GEM WordChart User & Template Guide",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "Template-driven presentation word charts with Text Zones (title, column_head, body, footer), "
            "11 bullet styles, borders, .WCH/.GEM/.BAK I/O, and sister collaboration."
        ),
        body=(
            "GEM WordChart transforms structured outlines into crisp presentation slides using Text Zones "
            "and Zone Markers.\n"
            "1. Templates & Zones:\n"
            "   - Built-in templates: title_bullets, title_subtitle, two_column, three_column, four_column, "
            "numbered_list, outline, comparison, free_form, quote, blank.\n"
            "   - Four Text Zones (title, column_head, body up to 26 rows, footer) with per-zone bullet styles "
            "(bullet, circle, square, arrowhead, checkmark, dash, diamond, numbered, lettered, roman), "
            "alignment, borders, and ZoeMono/Fontware typography.\n"
            "2. Native File Formats:\n"
            "   - Saves native .WCH structured documents with automatic .BAK backup generation and exports "
            "pure VDI .GEM metafiles for GEM Draw Plus, Desktop Publisher, and GEM Output.\n"
            "3. Live OS Symbols: WordChartDoc, WORDCHART_TEMPLATES, WORDCHART_ZONES."
        ),
        keywords=("wordchart", "wch", "template", "bullets", "zones", "presentation", "gem"),
        sisters=("gemma", "zoe", "sage"),
        related_modules=("zoe_frontier_os.presentation.wordchart",),
        tutorial_steps=(
            _step(
                0,
                "Create WordChart Slide & Export .GEM Metafile",
                "Instantiate WordChartDoc with title_bullets, populate zones, render to VDIWorkstation, and validate .GEM bytes.",
                "wordchart_create",
                "Valid .GEM metafile from WordChartDoc",
            ),
            _step(
                1,
                "Customize Zone Styles & Save .WCH + .BAK",
                "Apply numbered bullets and borders via set_zone_style(), then save .WCH and verify .BAK backup.",
                "wordchart_styles",
                "Saved .WCH and .BAK files",
            ),
        ),
    ),
    _entry(
        entry_id="gem_draw_plus",
        title="GEM Draw Plus Vector Editor Guide",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "Object-oriented vector drawing editor supporting Sketch through Bezier primitives, "
            "groups, Z-order, alignment, rotate/flip, grid/auto-grid, zoom/pan, and .GEM/.IMG export."
        ),
        body=(
            "GEM Draw Plus provides precision object-oriented 2D illustration layered cleanly over VDI.\n"
            "1. Primitives & Hybrid Raster:\n"
            "   - Vector primitives: line, polyline, sketch, polygon, rect, rbox (rounded_rect), circle, "
            "ellipse, arc, pieslice, text, and cubic bezier.\n"
            "   - Supports Artline-inspired multi-layer visibility and GEM Paint raster pixel overlay.\n"
            "2. Object Manipulation:\n"
            "   - Make/Break Group, Z-order front/back, Align/Space (left, right, top, bottom, center, "
            "page_center, even_spacing), Rotate/Flip, Grid snap & Auto-Grid, Zoom & Pan.\n"
            "   - Exports clean .GEM vector metafiles and .IMG planar RLE bitmaps.\n"
            "3. Live OS Symbols: DrawPlusCanvas, DRAW_SHAPES, ALIGN_MODES."
        ),
        keywords=("draw plus", "draw_plus", "vector", "bezier", "group", "align", "gem", "img"),
        sisters=("gemma", "tetra"),
        related_modules=("zoe_frontier_os.presentation.draw_plus",),
        tutorial_steps=(
            _step(
                0,
                "Compose Shapes, Group & Export .GEM/.IMG",
                "Add rect, circle, and bezier shapes to DrawPlusCanvas, group them, and export .GEM and .IMG bytes.",
                "draw_plus_shapes",
                "Grouped DrawPlusCanvas + valid .GEM and .IMG artifacts",
            ),
            _step(
                1,
                "Align & Rotate Vector Selection",
                "Align shapes with align(..., 'center_v') and apply rotation.",
                "draw_plus_align",
                "Aligned and rotated shape coordinates",
            ),
        ),
    ),
    _entry(
        entry_id="gem_graph",
        title="GEM Graph & Scientific Plotting Guide",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "Dual Data/Display windows, 8 chart types (Pie, Line, Area, Bar, 3D Bar, Bar & Line, "
            "Symbol, Map), scientific notation, negative/missing cells, .GRF/.GEM export, and PETSc bridge."
        ),
        body=(
            "GEM Graph couples a tabular Data Sheet with a live VDI Display window for business and "
            "scientific visualization.\n"
            "1. Eight Chart Types & Data Handling:\n"
            "   - Supports pie, line, area, bar, 3d_bar, bar_line, symbol, and map.\n"
            "   - Handles negative values, missing cells (None), scientific notation, log-scale residual series, "
            "and timed multi-chart slideshows.\n"
            "2. Scientific Integration & Export:\n"
            "   - Bridges directly with PETScSuite.plot_convergence() to chart KSP/SNES/TS residual histories.\n"
            "   - Saves .GRF charts and exports .GEM metafiles.\n"
            "3. Live OS Symbols: GraphDocument."
        ),
        keywords=("graph", "chart", "pie", "bar", "line", "scientific", "grf", "gem", "petsc"),
        sisters=("gemma", "sage", "tetra"),
        related_modules=("zoe_frontier_os.presentation.graph", "zoe_frontier_os.science.petsc_core"),
        tutorial_steps=(
            _step(
                0,
                "Plot Scientific Data in GEM Graph & Export .GEM",
                "Load negative and scientific-notation series into GraphDocument, render a bar chart, and verify .GEM bytes.",
                "graph_scientific",
                "Rendered GraphDocument .GEM metafile",
            ),
            _step(
                1,
                "Switch Chart Type to Pie & Run Slideshow Check",
                "Switch GraphDocument to 'pie' chart mode and inspect rendered VDI primitives.",
                "graph_pie",
                "Pie chart VDI export metadata",
            ),
        ),
    ),
    _entry(
        entry_id="gem_publisher",
        title="GEM Desktop Publisher Release 2 Guide",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "Multi-column frame layout (text, gem, img, graphic, rect), linked text pouring, "
            ".STY style sheets, tracking/kerning, odd/even headers & footers (<$page>), and .PUB export."
        ),
        body=(
            "GEM Desktop Publisher Release 2 is a frame-based page-layout system integrating text "
            "columns with inline GEM metafiles and Paint images.\n"
            "1. Frames, Linking & Text Pouring:\n"
            "   - Frame kinds: text, gem, img, graphic, rect with multi-column gutters and repeat_header support.\n"
            "   - link_frames(src, dst) and pour_text(frame_ids, text) flow copy across columns and pages.\n"
            "2. Style Sheets (.STY) & Pagination:\n"
            "   - Styles control font, size, bold/italic/underline, indents, line_space, tracking_pct, kerning_pct, "
            "hyphenation exceptions, and decimal tabs.\n"
            "   - Headers and footers expand <$page> and <$lastpage> tokens with odd/even page overrides.\n"
            "3. Live OS Symbols: PublisherDocument, VALID_FRAME_KINDS."
        ),
        keywords=("publisher", "desktop publisher", "pub", "sty", "frames", "pour_text", "gem"),
        sisters=("gemma", "zoe", "lumen"),
        related_modules=("zoe_frontier_os.presentation.publisher",),
        tutorial_steps=(
            _step(
                0,
                "Create Linked Multi-Page Frames & Export .PUB",
                "Build a 2-page PublisherDocument with linked frames, pour text, set <$page>/<$lastpage> footer, and export .PUB.",
                "publisher_linked_frames",
                "Multi-page .PUB file with poured text",
            ),
            _step(
                1,
                "Apply Custom .STY Style Sheet",
                "Define a Headline style with tracking/kerning and apply it to page frames.",
                "publisher_styles",
                "Updated PublisherDocument style metrics",
            ),
        ),
    ),
    _entry(
        entry_id="gem_artline_paint_wordplus",
        title="GEM Artline 2.0, Paint 2.0 & 1st Word Plus",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "Artline Quill/Plane Bezier editing, Fountain gradients & autotracing; Paint 2.0 2688-byte "
            ".PAT codec & fat-bits .IMG; 1st Word Plus inline .GEM/.IMG frames & spelling/output discipline."
        ),
        body=(
            "Beyond the core Presentation Team, Digital Research GEM 3.x paired Artline 2.0, GEM Paint 2.0, "
            "and 1st Word Plus into a cohesive vector/raster/document workflow.\n"
            "1. GEM Artline 2.0:\n"
            "   - Quill and Plane Bezier node tools, Fountain gradients (linear, radial, conical), "
            "Moore-neighbor contour extraction + Ramer-Douglas-Peucker simplification + cubic Bezier fitting, "
            "and stacked layer management.\n"
            "2. GEM Paint 2.0:\n"
            "   - 2688-byte .PAT 21-pattern file format, iterative flood fill, fat-bits pixel editor, "
            ".IMG planar RLE output, and snapshot.acc desk accessory capture.\n"
            "3. 1st Word Plus:\n"
            "   - Word-processor documents embedding inline .GEM/.IMG graphics, spelling dictionary checks, "
            "spill files, and OUTPUT.DFT / NLQ print routing.\n"
            "4. Live OS Symbols: DrawingStudio, DrawPlusCanvas, PublisherDocument."
        ),
        keywords=(
            "artline",
            "paint",
            "1st word plus",
            "fountain",
            "gradient",
            "pat",
            "autotrace",
            "gem",
        ),
        sisters=("gemma", "flora", "lumen"),
        related_modules=("zoe_frontier_os.studio.drawing_studio", "zoe_frontier_os.presentation.draw_plus"),
        tutorial_steps=(
            _step(
                0,
                "Generate Artline Fountain Gradient & Trace Vector Contour",
                "Use DrawingStudio to paint a pixel motif, apply a fountain gradient, and trace contours to vectors.",
                "artline_gradient_trace",
                "Traced vector contours and .GEM export",
            ),
            _step(
                1,
                "Encode & Decode GEM Paint 2688-Byte .PAT Bank",
                "Roundtrip a 21-pattern 2688-byte .PAT bank via DrawingStudio.",
                "paint_pat_codec",
                "2688-byte .PAT bank verified",
            ),
        ),
    ),
    _entry(
        entry_id="dri_os_cpm_flexos",
        title="DRI OS Line: GSX, CP/M, MP/M, Concurrent DOS, FlexOS, CP/NET, DR-DOS, Access Mgr, SID & TEX",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "Complete Digital Research OS stack: GSX, CP/M, MP/M, Concurrent DOS VCONSOLE, FlexOS DEFINE/RWED/F_LOCK, "
            "CP/NET bus, DR-DOS, Access Manager B-tree ISAM, SID symbolic debugger, and TEX formatter."
        ),
        body=(
            "Digital Research pioneered portable operating systems and device-independent graphics long "
            "before mainstream PC multitasking.\n"
            "1. GSX & CP/M through Concurrent DOS:\n"
            "   - GSX-80/86 introduced GDOS/GIOS device drivers that evolved directly into GEM VDI.\n"
            "   - CP/M split CCP/BDOS/BIOS with USER areas and PIP/ED/STAT/SUBMIT utilities; MP/M added "
            "multi-user preemption; Concurrent DOS added RTM real-time multitasking, XIOS, and VCONSOLE "
            "(virtual consoles with <=1000-line scrollback).\n"
            "2. FlexOS, CP/NET & DR-DOS:\n"
            "   - FlexOS introduced DEFINE logical path prefixes (99-level recursion cap + cycle detection), "
            "16-bit RWED security masks (Owner/Group/World), F_LOCK byte-range locking, and unified PIPE/console I/O.\n"
            "   - CP/NET (NDOS/SNIOS) networked CP/M nodes over typed request/response packets; DR-DOS brought "
            "DRBDOS, TaskMAX, EMM386, and ViewMAX.\n"
            "3. Access Manager, SID & TEX:\n"
            "   - Access Manager B-tree ISAM ordered index scans, SID symbolic breakpoint/histogram debugger, "
            "and TEX document markup formatter.\n"
            "4. Live OS Symbols: DRIEnvironment, AccessManagerISAM, SIDDebugger, CPNetBus, iff_encode, iff_decode (PCRevivalsWorkbench id: dri_vconsole)."
        ),
        keywords=(
            "dri",
            "digital research",
            "gsx",
            "cp/m",
            "cpm",
            "mp/m",
            "concurrent dos",
            "flexos",
            "cp/net",
            "dr-dos",
            "access manager",
            "isam",
            "sid",
            "tex",
            "define",
            "vconsole",
            "dri_vconsole",
            "rwed",
        ),
        sisters=("tosi", "mono", "eliza"),
        related_modules=("zoe_frontier_os.core.dri_os",),
        tutorial_steps=(
            _step(
                0,
                "Exercise FlexOS DEFINE, VCONSOLE & RWED Locks",
                "Configure a DEFINE prefix with DRIEnvironment, write to a VConsole, enforce RWED bits, and acquire/release an F_LOCK range.",
                "dri_kernel_vconsole",
                "Resolved logical path, VConsole lines, and RWED lock verification",
            ),
            _step(
                1,
                "Run AccessManagerISAM Range Scan, SIDDebugger & CPNetBus",
                "Insert keys into AccessManagerISAM, run a SIDDebugger trace histogram, and exchange a CPNetBus frame.",
                "dri_isam_sid_cpnet",
                "ISAM range hits, SID histogram, and CP/NET packet result",
            ),
        ),
    ),
    # ------------------------------------------------------------------
    # Domain 2: Zoe OS & Teamwork
    # ------------------------------------------------------------------
    _entry(
        entry_id="zoe_os_teamwork",
        title="Zoe OS, /teamwork/teamwork & 9 Hexagonal Seats + Extra Petals",
        category="Zoe OS & Teamwork",
        domain="domain_2_zoe_teamwork",
        summary=(
            "Everyday /teamwork/teamwork workflow engine across all 9 canonical sisters "
            "(zoe (0,0) .. lumen (-1,0)) plus unlimited dynamic extra petals, hex BFS routing, "
            "CLI/HTTP/Python entrypoints, and epistemic invariants."
        ),
        body=(
            "Zoe's Creative Intelligence Frontier OS embeds /teamwork/teamwork directly into the OS kernel, "
            "CLI, Desktop GUI, and loopback HTTP server.\n"
            "1. The 9 Canonical Hexagonal Seats (Flat-Topped Axial Coords):\n"
            "   - zoe (0,0) [Central Coordinator], gemma (0,-1) [GEM & Artline], tosi (1,-1) [Atari TOS/OS], "
            "mono (2,-1) [1-Bit Verifier], tetra (1,0) [3D/Solvers], eliza (0,1) [Offline Gear-1], "
            "sage (-1,1) [Epistemic/Math], flora (-2,1) [Ecology/Modeling], lumen (-1,0) [Optics/UI].\n"
            "   - SeatRegistry.add_petal() registers unlimited dynamic extra petals on any open axial coordinate.\n"
            "2. /teamwork/teamwork 7-Phase Workflow & Invocation:\n"
            "   - Phases: Explore -> Plan -> Collaborate -> Review -> Challenge -> Forensic Audit -> Gate Verdict.\n"
            "   - Invocable via CLI (`zoe-frontier teamwork '/teamwork/teamwork ...'`), HTTP (`POST /api/teamwork/invoke`), "
            "or Python (`TeamworkEngine().invoke(...)`).\n"
            "   - Modes: offline (0 tokens, deterministic), dry_run, agy, mcp.\n"
            "   - Epistemic Invariants: sentience_claimed=False, tokens_used=0 offline, executed=False for research gates.\n"
            "3. Live OS Symbols: SeatRegistry, CANONICAL_COORDS, TeamworkEngine, TeamworkRunResult."
        ),
        keywords=(
            "zoe",
            "teamwork",
            "/teamwork/teamwork",
            "hexagonal",
            "seats",
            "petals",
            "gemma",
            "tosi",
            "mono",
            "tetra",
            "eliza",
            "sage",
            "flora",
            "lumen",
            "epistemic",
        ),
        sisters=("zoe", "gemma", "tosi", "mono", "tetra", "eliza", "sage", "flora", "lumen"),
        related_modules=("zoe_frontier_os.teamwork.seats", "zoe_frontier_os.teamwork.engine"),
        tutorial_steps=(
            _step(
                0,
                "Add Dynamic Extra Petal & Run 10-Seat /teamwork/teamwork",
                "Register an extra petal on SeatRegistry (isolated temp path) and invoke TeamworkEngine across all 9 canonical sisters + the new petal.",
                "teamwork_9_seats_petal",
                "10-participant TeamworkRunResult with epistemic invariants verified",
            ),
            _step(
                1,
                "Compute Hex Distance & BFS Shortest Path Across Sisters",
                "Compute hex_distance and hex_shortest_path between outer seats such as flora (-2,1) and mono (2,-1).",
                "teamwork_hex_routing",
                "Exact axial distance and shortest-path hop list",
            ),
        ),
    ),
    _entry(
        entry_id="zoe_teach_a_sister",
        title="Practical 'Teach a Sister' Onboarding & Presentation Collaboration",
        category="Zoe OS & Teamwork",
        domain="domain_2_zoe_teamwork",
        summary=(
            "Fresh-user & sister onboarding guide: discover /teamwork/teamwork, share artifacts via "
            "PresentationCollabHub / AES Scrap, and run 'Teach a Sister' walkthroughs."
        ),
        body=(
            "Any sister seat or new user can learn and teach every subsystem directly inside Zoe Frontier OS.\n"
            "1. Discovering & Launching OS Capabilities:\n"
            "   - CLI: `zoe-frontier status`, `zoe-frontier seats`, `zoe-frontier docs search <query>`, "
            "`zoe-frontier teamwork '/teamwork/teamwork ...'`, `zoe-frontier serve`.\n"
            "   - HTTP Desktop: `GET /api/docs?q=...`, `GET /api/seats`, `POST /api/teamwork/invoke`.\n"
            "2. Presentation Team & Scrap Collaboration:\n"
            "   - PresentationCollabHub exchanges .GEM/.IMG/.WCH/.GRF/.PUB artifacts through AES Scrap "
            "(scrp_write/scrp_read) and merges multi-sister contributions.\n"
            "3. 'Teach a Sister' Interactive Walkthroughs:\n"
            "   - DocsTeacher.teach_sister(seat_name, entry_id) routes from zoe (0,0) to any canonical sister "
            "or extra petal, builds a WordChart & HyperCard lesson, executes the live tutorial demo, and "
            "records an offline /teamwork/teamwork capsule.\n"
            "4. Live OS Symbols: DocsTeacher, PresentationCollabHub, teach_sister."
        ),
        keywords=(
            "teach a sister",
            "teach_sister",
            "onboarding",
            "tutorial",
            "teamwork",
            "collab",
            "scrap",
            "sister",
        ),
        sisters=("zoe", "gemma", "eliza", "lumen"),
        related_modules=("zoe_frontier_os.docs_library.teacher", "zoe_frontier_os.presentation.collab"),
        tutorial_steps=(
            _step(
                0,
                "Run Live 'Teach a Sister' Walkthrough for Gemma",
                "Execute DocsTeacher.teach_sister('gemma', 'gem_vdi_gdos') inside an isolated workspace.",
                "teach_sister_gemma",
                "Seat-routed WordChart, HyperCard stack, live step 0, and Teamwork capsule",
            ),
            _step(
                1,
                "Share WordChart via PresentationCollabHub Scrap Bridge",
                "Export a WordChart .GEM artifact and exchange it through PresentationCollabHub.share_via_scrap().",
                "collab_scrap_bridge",
                "Verified scrap byte count and collaborative merge output",
            ),
        ),
    ),
    # ------------------------------------------------------------------
    # Domain 3: Typography & Fontware
    # ------------------------------------------------------------------
    _entry(
        entry_id="typography_zoemono_fontware",
        title="ZoeMono Typeface, Bitstream Fontware .FNT, Font Switcher & Font Maker",
        category="Typography & Fontware",
        domain="domain_3_typography",
        summary=(
            "From-scratch ZoeMono typeface inspired by crisp modern coding mono aesthetics, "
            "Bitstream Fontware 88-byte .FNT codec, hot Font Switcher, and interactive Font Maker/Editor."
        ),
        body=(
            "Zoe Frontier OS implements Bitstream Fontware concepts and original parametric typography "
            "completely from scratch in pure Python.\n"
            "1. ZoeMono Original Custom Typeface:\n"
            "   - ZoeMonoGenerator synthesizes Regular and Italic bitmap/vector glyph tables mathematically on an "
            "em-square Bezier/polyline grid, supporting coding ligatures (->, =>, !=, ==, <=, >=) with zero "
            "copied proprietary font files.\n"
            "2. Fontware .FNT Binary Codec:\n"
            "   - FontwareEngine writes and parses 88-byte GEM .FNT headers (font_id, point_size, 32-char name, "
            "ADE low/high bounds, form_width/height, offset tables) and integrates with VDIWorkstation.vst_font().\n"
            "3. Hot Font Switcher & Interactive Font Maker:\n"
            "   - FontManager.switch_font(name) swaps the active OS font immediately.\n"
            "   - create_custom_font(), edit_glyph(), save_font(), and load_font() let users design, edit, "
            "save, and reload custom .FNT typefaces.\n"
            "4. Live OS Symbols: FontManager, FontwareEngine, ZoeMonoGenerator, FontFace, FontMetrics."
        ),
        keywords=(
            "typography",
            "fontware",
            "zoemono",
            "font",
            "fnt",
            "font switcher",
            "font maker",
            "ligatures",
            "typeface",
        ),
        sisters=("lumen", "gemma", "mono"),
        related_modules=("zoe_frontier_os.core.fontware", "zoe_frontier_os.core.vdi"),
        tutorial_steps=(
            _step(
                0,
                "Design Custom Font in Font Maker, Save .FNT & Reload",
                "Create a custom typeface via FontManager.create_custom_font(), edit a glyph bitmap, save to .FNT, and reload.",
                "fontware_zoemono_maker",
                "Saved .FNT artifact and verified reloaded glyph bitmap",
            ),
            _step(
                1,
                "Switch Active Font Between ZoeMono & Custom Face on VDI",
                "Use FontManager.switch_font() and VDIWorkstation.v_gtext() to render text and compare PNG digests.",
                "fontware_switcher_vdi",
                "Distinct VDI PNG digests before and after font switch",
            ),
        ),
    ),
    # ------------------------------------------------------------------
    # Domain 4: Creative Studio
    # ------------------------------------------------------------------
    _entry(
        entry_id="studio_music_maker",
        title="SID Music Maker & Multi-Track Composer (MOS 6581)",
        category="Creative Studio",
        domain="domain_4_creative_studio",
        summary=(
            "3-to-9 track MOS 6581 SID-inspired polyphonic synthesizer and step composer with "
            "24-bit phase accumulators, Tri/Saw/Pulse/LFSR Noise, Hard Sync, Ring Mod, ADSR, "
            "Chamberlin SVF, mute/solo, pattern playlists, and .WAV/.SIDZ/.IFF export."
        ),
        body=(
            "Zoe's SID Music Maker honors Bob Yannes (MOS Technology 6581 SID, 1982) and C64 "
            "tracker pioneers Rob Hubbard and Martin Galway in pure Python stdlib.\n"
            "1. Synthesis Architecture:\n"
            "   - 24-bit phase accumulators per voice with Triangle, Sawtooth, Variable-Width Pulse, and "
            "23-bit LFSR Noise waveforms.\n"
            "   - Modulator routing (0<-N-1, 1<-0, ...) supporting Hard Sync and Ring Modulation.\n"
            "   - Per-voice ADSR envelopes and resonant Chamberlin State Variable Filter (LP, BP, HP, NOTCH, OFF).\n"
            "2. Multi-Track Sequencer & Export:\n"
            "   - SIDEngine single-pattern tracker + MultiTrackSIDComposer / SIDSongProject supporting "
            "3-9 sister-assigned SIDTrack channels, 8-32 steps per pattern, per-step {note, gate, accent}, "
            "mute/solo, pattern order playlists, .WAV, .SIDZ, and EA IFF-85 FORM ZSID export, plus "
            "oscilloscope & DFT spectrum rendering.\n"
            "3. Live OS Symbols: SIDEngine, SIDVoice, SIDFilter, MultiTrackSIDComposer, SIDTrack, SIDSongProject, note_to_freq."
        ),
        keywords=("studio", "music", "sid", "6581", "synth", "wav", "tracker", "adsr", "filter", "multitrack"),
        sisters=("lumen", "tosi", "flora"),
        related_modules=("zoe_frontier_os.studio.music_maker",),
        tutorial_steps=(
            _step(
                0,
                "Synthesize 3-Voice SID Pattern & Render 16-Bit .WAV",
                "Configure 3 voices and a resonant low-pass filter on SIDEngine, render 0.15s of audio, and verify RIFF/WAVE RMS > 0.",
                "studio_sid_wav",
                "Valid RIFF WAVE PCM bytes with non-zero RMS amplitude",
            ),
            _step(
                1,
                "Export SID Score as EA IFF-85 FORM ZSID",
                "Save a pattern score and verify IFF chunk structure.",
                "studio_sid_iff",
                "Verified IFF ZSID score bytes",
            ),
            _step(
                2,
                "Compose Multi-Track Sister Song & Render .WAV + Spectrum",
                "Load a MultiTrackSIDComposer preset across sister tracks, verify mute/solo and pattern playlist compilation, and export .WAV + .SIDZ.",
                "studio_sid_multitrack",
                "Valid multi-track .WAV audio, .SIDZ bytes, and spectrum PNG",
            ),
        ),
    ),
    _entry(
        entry_id="studio_kaleidoscope",
        title="Deluxe Paint Kaleidoscope Symmetry Studio",
        category="Creative Studio",
        domain="domain_4_creative_studio",
        summary=(
            "Interactive N-fold (2-16) radial and dihedral mirror symmetry canvas with Bresenham "
            "stroke interpolation, 16-color CLUT palette cycling, undo/redo, and raster/vector export."
        ),
        body=(
            "Inspired by Dan Silva and Electronic Arts Deluxe Paint (1985, Commodore Amiga), "
            "KaleidoscopeEngine brings real-time rotational/mirror painting and CLUT color cycling "
            "to Zoe's Creative Studio in pure Python stdlib.\n"
            "1. Dihedral Symmetry & Stroke Engine:\n"
            "   - Supports 2..16 rotational sectors with optional mirror reflection (D_N symmetry).\n"
            "   - Transforms floating-point stroke endpoints across all arms before integer Bresenham "
            "rasterization and disk brush stamping (radius 1..16) for gap-free symmetric strokes.\n"
            "2. Color Cycling, History & Export:\n"
            "   - Non-destructive 16-color palette rotation (cycle_palette, render_cycle_frames), "
            "snapshot undo/redo/clear, DrawingStudio layer promotion, and PNG / metafile / .IMG export.\n"
            "3. Live OS Symbols: KaleidoscopeEngine, KaleidoscopeCanvas, KALEIDOSCOPE_PRESETS, KALEIDOSCOPE_PALETTES."
        ),
        keywords=("studio", "kaleidoscope", "deluxe paint", "symmetry", "mirror", "cycle", "pattern", "mandala"),
        sisters=("gemma", "lumen", "flora"),
        related_modules=("zoe_frontier_os.studio.kaleidoscope", "zoe_frontier_os.studio.drawing_studio"),
        tutorial_steps=(
            _step(
                0,
                "Paint 8-Fold Mirrored Mandala & Export PNG + .IMG",
                "Apply symmetric strokes on KaleidoscopeEngine and verify PNG, .IMG, and metafile bytes.",
                "studio_kaleidoscope_symmetry",
                "Symmetric non-zero pixels and valid PNG/metafile/IMG outputs",
            ),
            _step(
                1,
                "Cycle CLUT Palette Registers & Verify Undo/Redo",
                "Rotate active palette entries via cycle_palette() and confirm distinct animation frame digests plus undo/redo.",
                "studio_kaleidoscope_cycle",
                "Distinct cycled PNG digests and verified undo/redo state",
            ),
        ),
    ),
    _entry(
        entry_id="studio_turtle_graphics",
        title="Logo Turtle Graphics & Learnable Procedures",
        category="Creative Studio",
        domain="domain_4_creative_studio",
        summary=(
            "Pure-stdlib Logo interpreter with turtle motion/pen/arc commands, REPEAT/IFELSE, "
            "learnable TO..END recursive procedures, built-in geometry lessons, and step bounds."
        ),
        body=(
            "Honoring Seymour Papert, Wally Feurzeig, and Cynthia Solomon (Logo, 1967), "
            "TurtleEngine implements a sandboxed recursive-descent Logo interpreter with zero eval/exec.\n"
            "1. Turtle & Control Primitives:\n"
            "   - Motion & pen: FD/BK/RT/LT/PU/PD/HOME/CS/CLEAN/SETXY/SETPOS/SETH/SETPC/SETPENSIZE/SETBG/ARC.\n"
            "   - Control & scoping: REPEAT/REPCOUNT, IF, IFELSE, MAKE, LOCAL, LOCALMAKE, PRINT, STOP, "
            "arithmetic & trigonometric reporters, and deterministic seeded RANDOM.\n"
            "2. Learnable & Teachable Procedures:\n"
            "   - TO <name> :params ... END registers procedure arity before body parsing so recursive "
            "fractals (Koch snowflake, Sierpinski gasket, botanical trees) execute safely under max_steps & max_depth.\n"
            "3. Live OS Symbols: TurtleEngine, TURTLE_LESSONS, TurtleSegment, TurtleArc."
        ),
        keywords=("studio", "logo", "turtle", "graphics", "geometry", "recursion", "procedure", "koch"),
        sisters=("eliza", "sage", "gemma"),
        related_modules=("zoe_frontier_os.studio.turtle_graphics",),
        tutorial_steps=(
            _step(
                0,
                "Teach TO HEX Procedure & Render PNG + Metafile",
                "Define a parameterized TO HEX :size procedure, invoke it, and export PNG and metafile bytes.",
                "studio_turtle_polygon",
                "Learned HEX procedure, 6 segments, and valid PNG/metafile bytes",
            ),
            _step(
                1,
                "Run Recursive Fractal Lesson with Step Trace",
                "Execute the built-in koch_snowflake lesson and verify bounded steps_used and non-empty trace.",
                "studio_turtle_lesson",
                "Completed fractal segments and bounded execution trace",
            ),
        ),
    ),
    _entry(
        entry_id="studio_retro_langs",
        title="1980s BASIC & Forth Sandboxed Interpreters",
        category="Creative Studio",
        domain="domain_4_creative_studio",
        summary=(
            "Pure-stdlib line-numbered 1980s BASIC (FOR/GOSUB/DIM/DATA/PLOT/LINE) and stack-based "
            "Forth VM (: .. ;, DO..LOOP, BEGIN..UNTIL, VARIABLE) with zero eval/exec and step caps."
        ),
        body=(
            "Honoring John G. Kemeny & Thomas E. Kurtz (Dartmouth BASIC, 1964) and Charles H. Moore "
            "(Forth, 1970), retro_langs provides two authentic, sandboxed classic language VMs.\n"
            "1. BasicInterpreter:\n"
            "   - Line-numbered program store (LIST/NEW/CLEAR/RUN), PRINT (; and ,), LET, INPUT queue, "
            "IF..THEN..ELSE, GOTO, GOSUB/RETURN, FOR..TO..STEP/NEXT, DIM 1D/2D arrays, DATA/READ/RESTORE, "
            "math/string functions (1-based MID$), CLS/PLOT/LINE low-res graphics, and line-numbered errors.\n"
            "2. ForthVM:\n"
            "   - Data/return/loop stacks, : .. ; colon definitions, arithmetic/stack/comparison ops (-1/0), "
            "IF..ELSE..THEN, DO..LOOP/+LOOP (I/J/LEAVE), BEGIN..UNTIL/WHILE..REPEAT, VARIABLE/CONSTANT/@/!/+!, "
            "and WORDS dictionary inspection with strict max_steps & stack-depth guards.\n"
            "3. Live OS Symbols: BasicInterpreter, ForthVM, BASIC_SAMPLES, FORTH_SAMPLES."
        ),
        keywords=("studio", "basic", "forth", "interpreter", "stack", "retro", "programming", "repl"),
        sisters=("tosi", "mono", "eliza"),
        related_modules=("zoe_frontier_os.studio.retro_langs",),
        tutorial_steps=(
            _step(
                0,
                "Run Line-Numbered BASIC Loop, DATA/READ & PLOT",
                "Execute a BASIC program with FOR..NEXT, DATA/READ, and PLOT commands and inspect JSON-safe pixels.",
                "studio_basic_run",
                "Verified BASIC output lines, variables, and plotted pixels",
            ),
            _step(
                1,
                "Define & Execute Forth Colon Word with DO..LOOP",
                "Compile : SQ DUP * ; and run a DO..LOOP over ForthVM.",
                "studio_forth_eval",
                "Verified Forth output, dictionary entry, and clean stack",
            ),
        ),
    ),
    _entry(
        entry_id="studio_drawing",
        title="Hybrid Drawing Studio (C64 Sprites, .PAT & Artline Trace)",
        category="Creative Studio",
        domain="domain_4_creative_studio",
        summary=(
            "Commodore 64 hires/multicolor 63-byte sprite editor, GEM Paint .PAT 2688-byte patterns, "
            "iterative flood fill, Artline gradients, and Moore-neighbor + Bezier tracing into Draw Plus."
        ),
        body=(
            "Hybrid Drawing Studio unifies pixel-level retro sprite art with GEM Artline/Draw Plus vector graphics.\n"
            "1. C64 Sprites & Pixel Canvas:\n"
            "   - Authentic 24x21 hires (1 bpp, 63 bytes) and 12x21 multicolor (2 bpp, 63 bytes) sprite codecs.\n"
            "   - Fat-bits pixel editing, iterative BFS flood_fill, and sister co-drawing composite_pixels().\n"
            "2. Gradients, Tracing & Presentation Team Bridge:\n"
            "   - Fountain gradients (linear, radial, conical), Moore-neighbor contour tracing with RDP + cubic "
            "Bezier fitting (trace_to_vector), and direct promotion to DrawPlusCanvas (.GEM/.IMG).\n"
            "3. Live OS Symbols: DrawingStudio, DrawPlusCanvas."
        ),
        keywords=("studio", "drawing", "sprite", "c64", "commodore", "artline", "trace", "pixel", "pat"),
        sisters=("gemma", "lumen", "flora"),
        related_modules=("zoe_frontier_os.studio.drawing_studio", "zoe_frontier_os.presentation.draw_plus"),
        tutorial_steps=(
            _step(
                0,
                "Paint C64 Sprite & Export .IMG + 63-Byte Sprite",
                "Create a 24x21 sprite in DrawingStudio, draw pixels, and export both 63-byte C64 sprite bytes and .IMG raster.",
                "studio_drawing_sprite",
                "63-byte C64 sprite and valid .IMG bitmap",
            ),
            _step(
                1,
                "Autotrace Raster Motif to DrawPlusCanvas .GEM",
                "Trace painted pixels to cubic Beziers and export through DrawPlusCanvas.export_gem().",
                "studio_drawing_trace",
                "Vector contour list and valid .GEM metafile",
            ),
        ),
    ),
    _entry(
        entry_id="studio_flight_sim",
        title="6-DOF Flight Simulator & VDI 3D Cockpit",
        category="Creative Studio",
        domain="domain_4_creative_studio",
        summary=(
            "subLOGIC FS II-inspired 6-DOF RK4 aerodynamics kernel with ISA 1976 atmosphere, "
            "stall/ground-effect physics, VDI 3D wireframe horizon/runway/mountains, and 6-pack gauges."
        ),
        body=(
            "Inspired by Bruce Artwick's subLOGIC Flight Simulator II, Zoe's Flight Simulator pairs a "
            "pure-Python RK4 6-DOF flight dynamics engine with a VDI 3D wireframe out-the-window view.\n"
            "1. Aerodynamics & Atmosphere:\n"
            "   - ISA 1976 atmospheric density/pressure model, lift curve with stall drop-off above ALPHA_CRIT_BASE, "
            "induced & parasitic drag, flaps/landing-gear drag, ground effect, and runway touchdown physics.\n"
            "2. VDI 3D Wireframe & 6-Pack Cockpit:\n"
            "   - Renders horizon pitch/roll line, perspective runway, mountain wireframe ridges, and the classic "
            "6-pack instrument panel (Airspeed, Attitude, Altimeter, Turn Coordinator, Heading, VSI).\n"
            "3. Live OS Symbols: FlightSim, FlightState."
        ),
        keywords=("studio", "flight", "simulator", "sublogic", "6-dof", "rk4", "cockpit", "aerodynamics"),
        sisters=("tetra", "tosi"),
        related_modules=("zoe_frontier_os.studio.flight_sim",),
        tutorial_steps=(
            _step(
                0,
                "Advance 6-DOF Takeoff Controls & Inspect FlightState",
                "Apply full throttle and pitch-up elevator on FlightSim, advance 25 ticks, and verify airspeed/altitude gain.",
                "studio_flight_tick",
                "Updated FlightState telemetry after 25 RK4 ticks",
            ),
            _step(
                1,
                "Render 3D Wireframe & 6-Pack Cockpit to VDI",
                "Render the cockpit and 3D horizon/runway to VDIWorkstation and export .GEM bytes.",
                "studio_flight_cockpit",
                "Rendered VDI cockpit .GEM metafile",
            ),
        ),
    ),
    # ------------------------------------------------------------------
    # Domain 5: PC-Era Innovations & Revivals
    # ------------------------------------------------------------------
    _entry(
        entry_id="revivals_lisa_xerox",
        title="Apple Lisa (1983) & Xerox Star (1981): Stationery, Put Away & Global Undo",
        category="PC-Era Innovations & Revivals",
        domain="domain_5_pc_revivals",
        summary=(
            "Research & live 1:1 revival of Xerox Star property sheets and Apple Lisa 7/7 Stationery Pads, "
            "zero-prompt Put Away, Set Aside desk icons, Global Undo, and workspace snapshots."
        ),
        body=(
            "Historical Investigation - Why Ahead-of-Their-Time Ideas Vanished & How Zoe Revives Them:\n"
            "1. Xerox Star (1981) & Apple Lisa 7/7 Office System (1983):\n"
            "   - Bill Atkinson and Larry Tesler pioneered document-centric computing: users tore sheets from "
            "Stationery Pads instead of launching empty apps, Set Aside working documents onto the desk, "
            "and closed documents via implicit zero-prompt Put Away saves with system-wide Undo.\n"
            "   - Commercial price ($9,995) and closed hardware caused the Lisa to be superseded by file-centric "
            "dialogs, yet its lifecycle UX remains superior for low-friction creative work.\n"
            "2. 1:1 Live OS Revival Mapping:\n"
            "   - DesktopShell implements tear_off_stationery(), set_aside(), put_away(), global_undo(), "
            "create_snapshot(), and restore_snapshot(), surfaced in PCRevivalsWorkbench('lisa_stationery').\n"
            "3. Live OS Symbols: DesktopShell, PCRevivalsWorkbench."
        ),
        keywords=(
            "lisa",
            "apple lisa",
            "xerox",
            "xerox star",
            "stationery",
            "put away",
            "set aside",
            "global undo",
            "revival",
        ),
        sisters=("tosi", "zoe", "lumen"),
        related_modules=("zoe_frontier_os.desktop.desktop_shell", "zoe_frontier_os.studio.pc_revivals"),
        tutorial_steps=(
            _step(
                0,
                "Execute Live 'lisa_stationery' Revival Demo",
                "Run PCRevivalsWorkbench().run_revival_demo('lisa_stationery') to exercise Stationery tear-off, Set Aside, Put Away, and Undo.",
                "revival_lisa",
                "Verified lisa_stationery revival artifacts",
            ),
            _step(
                1,
                "Capture & Restore Workspace Snapshot in DesktopShell",
                "Create a named workspace snapshot in DesktopShell, mutate state, and restore cleanly.",
                "lisa_snapshot_undo",
                "Snapshot ID and restored DesktopShell summary",
            ),
        ),
    ),
    _entry(
        entry_id="revivals_c64_amiga_atari",
        title="Commodore 64 (1982), GEOS, Amiga (1985) & Atari ST (1985)",
        category="PC-Era Innovations & Revivals",
        domain="domain_5_pc_revivals",
        summary=(
            "Research & live 1:1 revival of Commodore 64 SID & VIC-II raster/sprite collisions, "
            "Berkeley Softworks GEOS, Amiga EA IFF-85 & ARexx IPC, and Atari ST TOS/GEM."
        ),
        body=(
            "Historical Investigation - Home-Computer Audio, Raster & Inter-App Scripting Pioneers:\n"
            "1. Commodore 64 (1982) & GEOS (1986):\n"
            "   - Bob Yannes's MOS 6581 SID packed analog-digital hybrid synthesis onto a single chip; "
            "Charpentier & Winterble's VIC-II introduced raster-line interrupts, badlines, and hardware "
            "$D01E/$D01F sprite collision registers; GEOS brought a full GEM-like desktop to 64 KiB RAM.\n"
            "2. Commodore Amiga (1985) & Atari ST (1985):\n"
            "   - Amiga standardized self-describing EA IFF-85 chunk containers and ARexx inter-application "
            "command ports so independent apps could script each other; Atari ST shipped Digital Research GEM "
            "in ROM alongside built-in MIDI ports.\n"
            "3. 1:1 Live OS Revival Mapping:\n"
            "   - SIDEngine ('c64_sid'), VIC2Compositor ('c64_vic2'), DRIEnvironment.iff_encode / register_port / "
            "ipc_send ('amiga_iff_arexx').\n"
            "4. Live OS Symbols: VIC2Compositor, SIDEngine, DRIEnvironment, PCRevivalsWorkbench."
        ),
        keywords=(
            "commodore",
            "c64",
            "vic-ii",
            "vic2",
            "geos",
            "amiga",
            "iff",
            "arexx",
            "atari",
            "atari st",
            "sid",
            "revival",
        ),
        sisters=("tosi", "lumen", "gemma"),
        related_modules=("zoe_frontier_os.studio.pc_revivals", "zoe_frontier_os.core.dri_os"),
        tutorial_steps=(
            _step(
                0,
                "Run VIC-II Badline & $D01E/$D01F Sprite Collision Demo",
                "Execute PCRevivalsWorkbench().run_revival_demo('c64_vic2') and verify sprite collision registers.",
                "revival_c64_vic2",
                "VIC2Compositor badline count and $D01E/$D01F collision bits",
            ),
            _step(
                1,
                "Run Amiga EA IFF-85 & ARexx IPC Port Demo",
                "Execute PCRevivalsWorkbench().run_revival_demo('amiga_iff_arexx') to encode/decode IFF chunks and dispatch an ARexx command.",
                "revival_amiga_iff_arexx",
                "Decoded IFF form chunks and ARexx IPC reply",
            ),
        ),
    ),
    _entry(
        entry_id="revivals_beos_next_hypercard_sublogic",
        title="BeOS (1995), NeXTSTEP (1989), HyperCard (1987) & subLOGIC FS II",
        category="PC-Era Innovations & Revivals",
        domain="domain_5_pc_revivals",
        summary=(
            "Research & live 1:1 revival of BeOS BFS typed attribute queries, NeXTSTEP Display PostScript, "
            "Apple HyperCard stacks/HyperTalk, and subLOGIC Flight Simulator II."
        ),
        body=(
            "Historical Investigation - Database Filesystems, Unified Imaging & End-User Hypermedia:\n"
            "1. BeOS BFS (1995):\n"
            "   - Dominic Giampaolo's BFS turned the filesystem itself into a live indexed attribute database, "
            "allowing instant queries like `rating >= 4 and kind == 'mail'` across files without a separate DB.\n"
            "2. NeXTSTEP (1989), HyperCard (1987) & subLOGIC FS II (1983):\n"
            "   - NeXTSTEP unified screen and print imaging via Display PostScript; HyperCard gave everyday users "
            "programmable Stacks, Backgrounds, Cards, and English-like HyperTalk scripts; subLOGIC FS II proved "
            "real-time 6-DOF 3D wireframe simulation on 8-bit/16-bit micros.\n"
            "3. 1:1 Live OS Revival Mapping:\n"
            "   - DesktopShell.index_bfs_doc/bfs_query ('beos_bfs'), VDIWorkstation+FontManager ('next_dps'), "
            "HyperCardStack ('hypercard'), FlightSim.\n"
            "4. Live OS Symbols: DesktopShell, HyperCardStack, PCRevivalsWorkbench, FlightSim."
        ),
        keywords=(
            "beos",
            "bfs",
            "nextstep",
            "display postscript",
            "hypercard",
            "hypertalk",
            "sublogic",
            "revival",
        ),
        sisters=("tosi", "sage", "eliza"),
        related_modules=(
            "zoe_frontier_os.desktop.desktop_shell",
            "zoe_frontier_os.studio.pc_revivals",
            "zoe_frontier_os.studio.flight_sim",
        ),
        tutorial_steps=(
            _step(
                0,
                "Query Typed Filesystem Attributes via BeOS BFS Revival",
                "Run PCRevivalsWorkbench().run_revival_demo('beos_bfs') and inspect indexed predicate matches.",
                "revival_beos_bfs",
                "Matched BFS documents from typed predicate query",
            ),
            _step(
                1,
                "Execute HyperCard Stack & NeXT Display PostScript Revivals",
                "Run both 'hypercard' and 'next_dps' demos via PCRevivalsWorkbench.",
                "revival_hypercard_next",
                "HyperTalk navigation trace and Display PostScript Bezier PNG bytes",
            ),
        ),
    ),
    # ------------------------------------------------------------------
    # Domain 6: PETSc Scientific Computing
    # ------------------------------------------------------------------
    _entry(
        entry_id="petsc_data_mesh",
        title="PETSc Data & Mesh Reference (IS, Vec, Mat, DMDA, DMPlex)",
        category="PETSc Scientific Computing",
        domain="domain_6_petsc",
        summary=(
            "From-scratch PETSc-inspired index sets (IS), vectors (Vec), sparse CSR matrices (Mat), "
            "structured grids (DMDA), and unstructured Hasse DAG meshes (DMPlex)."
        ),
        body=(
            "Inspired by Argonne National Laboratory's Portable, Extensible Toolkit for Scientific Computation "
            "(PETSc), Zoe's science suite builds the full algebraic and mesh hierarchy from scratch.\n"
            "1. IS, Vec & Mat:\n"
            "   - IS supports general, stride, and block index sets, permutation inversion, gather/scatter, union, "
            "and difference.\n"
            "   - Vec supports L1/L2/Linf norms, dot, axpy, aypx, scale, pointwise ops, and ghost padding.\n"
            "   - Mat supports CSR/AIJ sparse storage with assembly_begin/assembly_end, dense, tridiagonal, "
            "matrix-free MatShell, matvec, and transpose.\n"
            "2. DMDA & DMPlex:\n"
            "   - DMDA discretizes 1D/2D structured grids with star/box stencils, Dirichlet/Neumann BCs, "
            "assemble_laplacian(), and VDI heatmap rendering.\n"
            "   - DMPlex represents unstructured simplicial meshes as a stratified Hasse DAG with cone, support, "
            "closure, and P1 finite-element assembly.\n"
            "3. Live OS Symbols: IS, Vec, Mat, DMDA, DMPlex."
        ),
        keywords=("petsc", "is", "vec", "mat", "dmda", "dmplex", "csr", "laplacian", "mesh", "fem"),
        sisters=("tetra", "sage"),
        related_modules=("zoe_frontier_os.science.petsc_core",),
        tutorial_steps=(
            _step(
                0,
                "Assemble 2D Dirichlet Laplacian on DMDA(6, 6)",
                "Construct DMDA(6, 6), call assemble_laplacian(), and verify sparse Mat dimensions and RHS Vec norm.",
                "petsc_dmda_laplacian",
                "Assembled 36x36 sparse Laplacian Mat and RHS Vec",
            ),
            _step(
                1,
                "Inspect Stratified DMPlex Hasse DAG Topology",
                "Build DMPlex.unit_square_tri(2, 2) and query cone/support/closure on cell points.",
                "petsc_dmplex_hasse",
                "Verified DMPlex strata counts and closure topology",
            ),
        ),
    ),
    _entry(
        entry_id="petsc_solvers_options",
        title="PETSc Solvers & Tutorials (PC, KSP, SNES, TS, Tao, PetscOptions)",
        category="PETSc Scientific Computing",
        domain="domain_6_petsc",
        summary=(
            "From-scratch preconditioners (PC), Krylov solvers (KSP: CG/GMRES/BiCGSTAB/Richardson), "
            "nonlinear Newton (SNES), time steppers (TS), optimization (Tao), PetscOptions, and Graph plots."
        ),
        body=(
            "PETSc's composable solver stack separates preconditioners, Krylov acceleration, nonlinear Newton "
            "methods, ODE/PDE time integrators, and numerical optimization.\n"
            "1. PC & KSP:\n"
            "   - PC: none, jacobi (zero-diagonal safe), sor, ilu, and two-grid geometric multigrid (mg).\n"
            "   - KSP: cg, gmres (Arnoldi + Givens), bicgstab, richardson with KSPConvergedDefault (rtol, abstol, "
            "dtol, maxits) and canonical KSP_CONVERGED_* / KSP_DIVERGED_* reason codes.\n"
            "2. SNES, TS, Tao & PetscOptions:\n"
            "   - SNES: damped Newton-Raphson with Armijo backtracking & finite-difference Jacobian (Bratu 1D).\n"
            "   - TS: explicit euler/rk2/rk4 and implicit beuler/cn integrators (Heat 1D).\n"
            "   - Tao: gradient descent, LMVM quasi-Newton, and bound-constrained BLMVM (Rosenbrock).\n"
            "   - PetscOptions parses CLI flags (`-ksp_type gmres -ksp_rtol 1e-8`) and PETScSuite.plot_convergence() "
            "renders residual curves in GEM Graph.\n"
            "3. Live OS Symbols: PC, KSP, SNES, TS, Tao, PetscOptions, PETScSuite, SolveResult."
        ),
        keywords=(
            "petsc",
            "ksp",
            "gmres",
            "cg",
            "bicgstab",
            "pc",
            "jacobi",
            "ilu",
            "snes",
            "ts",
            "tao",
            "petscoptions",
            "solver",
        ),
        sisters=("tetra", "sage", "mono"),
        related_modules=("zoe_frontier_os.science.petsc_core", "zoe_frontier_os.presentation.graph"),
        tutorial_steps=(
            _step(
                0,
                "Solve DMDA Poisson with KSP(GMRES) & Plot Convergence",
                "Configure KSP with PetscOptions('-ksp_type gmres -ksp_rtol 1e-8'), solve 2D Poisson, and plot residual history via PETScSuite.plot_convergence().",
                "petsc_ksp_gmres",
                "Converged SolveResult and GEM Graph residual .GEM plot",
            ),
            _step(
                1,
                "Run Nonlinear SNES Bratu, TS Heat & Tao Rosenbrock Benchmarks",
                "Execute PETScSuite benchmarks for SNES, TS, and Tao and verify convergence.",
                "petsc_snes_ts_tao",
                "Converged SNES, TS, and Tao benchmark metrics",
            ),
        ),
    ),
    # ------------------------------------------------------------------
    # Domain 7: Open-Archive & Software Lineage
    # ------------------------------------------------------------------
    _entry(
        entry_id="archive_taxonomy_manifests",
        title="ftpmirror.your.org/pub/ Taxonomy, ls-lR, INDEX, HEADER.html & SHA256SUMS",
        category="Open-Archive & Software Lineage",
        domain="domain_7_open_archive",
        summary=(
            "Conceptual ftpmirror.your.org/pub/ open-archive browser covering 13 canonical branches, "
            "ls-lR & 13-field INDEX parsers, XSS-safe HEADER.html, and GNU/BSD SHA256SUMS verification."
        ),
        body=(
            "Using https://ftpmirror.your.org/pub/ strictly as a conceptual structural template (zero network "
            "calls and zero bulk archive mirroring), Zoe's Open-Archive Studio models authentic public mirror hygiene.\n"
            "1. Canonical /pub/ Taxonomy & Manifests:\n"
            "   - 13 branches: FreeBSD, FreeBSD-Archive, FreeBSD-CVS, NetBSD, pkgsrc, ubuntu, centos, "
            "CentOS-Stream-All, fedora-epel, percona, kiwix, wikimedia, historical.\n"
            "   - parse_ls_lr() / generate_ls_lr() roundtrip UNIX recursive listings; parse_index() / "
            "generate_index() handle 13-field FreeBSD ports INDEX pipe records; render_header_html() builds "
            "escaped directory banners.\n"
            "2. Cryptographic Integrity:\n"
            "   - verify_sha256sums() checks GNU (`<hex>  <path>`) and BSD (`SHA256 (<path>) = <hex>`) manifests, "
            "classifying verified, corrupt, missing, extra, and malformed entries.\n"
            "3. Live OS Symbols: OpenArchiveStudio, ArchiveCatalog, CANONICAL_PUB_BRANCHES, verify_sha256sums."
        ),
        keywords=(
            "ftpmirror",
            "archive",
            "open-archive",
            "pub",
            "ls-lr",
            "index",
            "header.html",
            "sha256sums",
            "freebsd",
            "pkgsrc",
        ),
        sisters=("eliza", "mono", "zoe"),
        related_modules=("zoe_frontier_os.archive.open_archive",),
        tutorial_steps=(
            _step(
                0,
                "Browse /pub/ & Detect 1-Byte Tamper via SHA256SUMS",
                "Browse /pub/ in OpenArchiveStudio, verify a clean manifest, then flip 1 byte and confirm tamper detection.",
                "archive_browse_sha256",
                "Clean verification + corrupt detection report",
            ),
            _step(
                1,
                "Parse ls-lR & FreeBSD 13-Field INDEX Manifests",
                "Roundtrip ls-lR and INDEX records via parse_ls_lr() and parse_index().",
                "archive_ls_lr_index",
                "Parsed ls-lR and INDEX entries",
            ),
        ),
    ),
    _entry(
        entry_id="archive_software_lineage",
        title="Software-Lineage DAG Explorer (CP/M -> GEM -> BSD -> PETSc -> Zoe OS)",
        category="Open-Archive & Software Lineage",
        domain="domain_7_open_archive",
        summary=(
            "Interactive acyclic Software-Lineage DAG connecting DRI OS/GEM, Xerox Star/Lisa/NeXT/HyperCard, "
            "C64/GEOS/Amiga/BeOS, BSD/pkgsrc/Linux, and PETSc into Zoe Frontier OS."
        ),
        body=(
            "Zoe's Software-Lineage DAG documents how classic PC-era OS ideas, open-archive distributions, "
            "and scientific toolkits converge into Zoe Creative Intelligence Frontier OS.\n"
            "1. Acyclic Heritage Graph:\n"
            "   - DRI OS lineage: cpm -> mpm -> concurrent_dos -> flexos -> dr_dos.\n"
            "   - DRI Graphics lineage: gsx -> gem_1 -> gem_2 -> gem_3 -> gem_3_1 -> artline_2.\n"
            "   - Desktop & Creative lineages: xerox_star -> lisa -> hypercard / nextstep; c64 -> geos / amiga -> beos; "
            "bsd_4_4 -> freebsd -> pkgsrc; petsc -> zoe_frontier_os.\n"
            "2. Graph Queries & VDI Export:\n"
            "   - query_lineage(node_id) returns ancestors, descendants, and metadata; shortest_path(src, dst) "
            "traces conceptual influence; export_lineage_gem() renders the DAG as a valid .GEM diagram.\n"
            "3. Live OS Symbols: OpenArchiveStudio, ArchiveCatalog, LineageNode."
        ),
        keywords=("lineage", "dag", "archive", "history", "cpm", "gem", "bsd", "petsc", "timeline"),
        sisters=("eliza", "sage", "tosi"),
        related_modules=("zoe_frontier_os.archive.open_archive",),
        tutorial_steps=(
            _step(
                0,
                "Query 'gem_3_1' Lineage & Export .GEM Diagram",
                "Query OpenArchiveStudio().query_lineage('gem_3_1') and export a VDI lineage .GEM metafile.",
                "archive_lineage_gem31",
                "Lineage ancestors/descendants and valid .GEM diagram",
            ),
            _step(
                1,
                "Trace Shortest Lineage Path from CP/M to Zoe Frontier OS",
                "Compute shortest_path('cpm', 'zoe_frontier_os') and inspect chronological timeline().",
                "archive_lineage_shortest_path",
                "Verified DAG path and ordered historical timeline",
            ),
        ),
    ),
    # ------------------------------------------------------------------
    # Digital Research CB-80 / CB-86 Compiler, ABI & GSX Graphics
    # ------------------------------------------------------------------
    _entry(
        entry_id="cb80_compiler_abi",
        title="Digital Research CB-80 / CB-86 Compiler, BCD & Overlay ABI",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "CBASIC v2 -> CB-80 -> CB-86 compiler lineage, exact 14-digit 8-byte packed BCD "
            "reals (Fig 5-3), 2-byte big-endian bit-15 string ownership (Fig 5-5), ?GETS/?RELS "
            "DSA heap, LK-80/LINK86 overlays, and MP/M-80 multi-user LOCK/UNLOCK I/O."
        ),
        body=(
            "Digital Research CB-80 (1982) and CB-86 (1983) compiled Gordon Eubanks's commercial "
            "CBASIC language to native 8080/Z80 (.REL -> LK-80 -> .COM/.OVL) and 8086 Intel Small "
            "Model (.OBJ -> LINK86 -> .EXE/.OVR) executables.\n"
            "1. Exact Binary Data Representation (CB86 Sec. 5.3):\n"
            "   - Real numbers occupy 8 bytes: byte 0 holds sign bit 7 and a 0x40-biased decimal "
            "exponent (0x42 = 10^2); bytes 1..7 hold 14 packed BCD digits with MSD in byte 7 "
            "and decimal point immediately left of MSD (exact 0.1 + 0.2 == 0.3).\n"
            "   - Integers are 16-bit little-endian two's complement (-32768..+32767).\n"
            "   - Strings use a 2-byte big-endian length header (<= 32,762 bytes) whose bit 15 "
            "encodes dynamic ownership (1 = owned/releasable via ?RELS, 0 = borrowed/immutable).\n"
            "2. Overlays, Locking & Runtime Symbols:\n"
            "   - CB-80 preserves COMMON and dynamic arrays across .OVL and root .COM CHAIN calls; "
            "CB-86 preserves COMMON across .OVR overlays but resets COMMON on root re-entry.\n"
            "   - Multi-user OPEN/CREATE LOCKED/UNLOCKED/READONLY, LOCK #, UNLOCK #, RECL, BUFF, "
            "and IF END # bridge onto AccessManagerISAM.\n"
            "   - Runtime symbols use '?' prefixes (?GETS, ?RELS, ?MFRE, ?IFRE, ?IMUL, ?IDIV).\n"
            "3. Live OS Symbols: CB80Compiler, CB80VirtualMachine, CB80Real, CB80DynamicHeap, "
            "emit_dri_rel, link_lk80, emit_cb86_exe, emit_cbasic_int."
        ),
        keywords=(
            "cb80",
            "cb86",
            "cbasic",
            "bcd",
            "lk80",
            "link86",
            "overlay",
            "common",
            "chain",
            "lock",
            "bit15",
            "gets",
            "rels",
        ),
        sisters=("gemma", "sage", "tosi", "mono"),
        related_modules=(
            "zoe_frontier_os.studio.cb80_bcd",
            "zoe_frontier_os.studio.cb80_compiler",
            "zoe_frontier_os.studio.cb80_codegen",
        ),
        tutorial_steps=(
            _step(
                0,
                "Execute 14-Digit Packed BCD Ledger & Verify Fig 5-3 Bytes",
                "Run CB80_SAMPLES['bcd_ledger'] and verify exact 8-byte Figure 5-3 BCD encoding for 12.345 (4200000000503412).",
                "cb80_bcd_ledger",
                "Exact BCD ledger output and 8-byte Figure 5-3 roundtrip",
            ),
            _step(
                1,
                "Compile CB-80 .REL/.COM (+GENGRAF) & CB-86 MZ .EXE",
                "Compile kvm_8086_bcd_probe to authentic .REL, LK-80 .COM, CB-86 MZ .EXE, and CBASIC .INT binaries.",
                "cb80_codegen_roundtrip",
                "Verified multi-target binary sizes and SHA-384 receipts",
            ),
        ),
    ),
    _entry(
        entry_id="cb80_gsx_graphics",
        title="CBASIC Compiler GSX / GSX-86 Graphics Extensions",
        category="GEM & Digital Research",
        domain="domain_1_gem_dri",
        summary=(
            "All 24 device-independent GSX graphics statements and functions from the May 1983 "
            "CBASIC Compiler Graphics Guide bridged onto GEM VDIWorkstation and GDOS ASSIGN.SYS."
        ),
        body=(
            "Digital Research's CBASIC Compiler Graphics Guide (May 1983) layered 24 device-independent "
            "graphics statements over GSX / GSX-86 (direct ancestor of GEM VDI):\n"
            "1. Five Canonical Statement Groups (Table 1-1):\n"
            "   - OUTPUT: PLOT, MAT PLOT, MAT FILL, MAT MARKER, GRAPHIC PRINT.\n"
            "   - FORMAT: COLOR, COLOR COUNT, LINE STYLE, STYLE COUNT, MARKER TYPE, MARKER HEIGHT, "
            "CHARACTER HEIGHT, TEXT ANGLE, JUSTIFY.\n"
            "   - VIEWING AREA: DEVICE, BOUNDS, VIEWPORT, WINDOW (lower-left NDC [0.0, 1.0]^2).\n"
            "   - INPUT: GRAPHIC INPUT.\n"
            "   - CONTROL: GRAPHIC OPEN, GRAPHIC CLOSE, CLEAR, CLIP, BEAM, POSITION.\n"
            "2. Runtime & VDI Bridge:\n"
            "   - Source programs include %INCLUDE GRAPHCOM.BAS; CB-80 links GENGRAF (BDOS 0x73) "
            "while CB-86 calls resident GRAPHICS.CMD (INT 0xEF) configured via ASSIGN.SYS.\n"
            "   - CB80GSXEngine transforms world WINDOW -> NDC VIEWPORT/BOUNDS with Liang-Barsky "
            "clipping directly onto VDIWorkstation with native PNG, .GEM, and .IMG export.\n"
            "3. Live OS Symbols: CB80GSXEngine, GSX_CONSTRUCT_CATALOG, GSX_GRAPHCOM_CONSTANTS."
        ),
        keywords=(
            "gsx",
            "gengraf",
            "graphcom",
            "demograf",
            "assign.sys",
            "cb80",
            "vdi",
            "viewport",
            "window",
            "mat plot",
            "mat fill",
        ),
        sisters=("gemma", "tosi", "tetra"),
        related_modules=(
            "zoe_frontier_os.studio.cb80_gsx",
            "zoe_frontier_os.core.vdi",
        ),
        tutorial_steps=(
            _step(
                0,
                "Run DEMOGRAF-Class GSX Program & Export VDI PNG",
                "Execute CB80_SAMPLES['demograf_gsx'] through CB80GSXEngine -> VDIWorkstation and validate PNG output.",
                "cb80_gsx_render",
                "Valid PNG image and GSX operation telemetry",
            ),
            _step(
                1,
                "Export GSX Scene to Binary .GEM Metafile & Roundtrip",
                "Export the rendered GSX workstation to binary .GEM metafile bytes and decode via decode_gem_metafile().",
                "cb80_gsx_metafile",
                "Roundtripped .GEM metafile record count and bytes",
            ),
        ),
    ),
)


class DocsLibrary:
    """Offline searchable/browsable in-OS documentation catalog & teacher facade."""

    def __init__(self, entries: tuple[DocEntry, ...] | None = None) -> None:
        self._entries: tuple[DocEntry, ...] = (
            entries if entries is not None else _EMBEDDED_CATALOG
        )
        self._by_id: dict[str, DocEntry] = {e.entry_id: e for e in self._entries}

    def list_categories(self) -> list[str]:
        seen: list[str] = []
        for cat in DOC_CATEGORIES:
            if any(e.category == cat for e in self._entries):
                seen.append(cat)
        for e in self._entries:
            if e.category not in seen:
                seen.append(e.category)
        return seen

    def list_entries(self, category: str | None = None) -> list[DocEntry]:
        if category is None:
            return list(self._entries)
        cat_low = str(category).strip().lower()
        return [
            e
            for e in self._entries
            if e.category.lower() == cat_low or cat_low in e.category.lower()
        ]

    def get_entry(self, entry_id: str) -> DocEntry:
        if not isinstance(entry_id, str) or entry_id not in self._by_id:
            raise KeyError(f"Unknown documentation entry_id: {entry_id!r}")
        return self._by_id[entry_id]

    def search(self, query: str = "") -> list[DocEntry]:
        q = (query or "").strip().lower()
        if not q:
            return list(self._entries)

        raw_tokens = [t for t in re.split(r"\s+", q) if t]
        stripped_tokens = [t.strip(".,!?;:()[]{}'\"") for t in raw_tokens]
        tokens = [t for t in stripped_tokens if t]
        if not tokens:
            tokens = raw_tokens
        q_clean = " ".join(tokens)
        scored: list[tuple[int, int, DocEntry]] = []

        for idx, entry in enumerate(self._entries):
            eid_low = entry.entry_id.lower()
            title_low = entry.title.lower()
            cat_low = entry.category.lower()
            summary_low = entry.summary.lower()
            body_low = entry.body.lower()
            kw_lows = [k.lower() for k in entry.keywords]
            kw_blob = " ".join(kw_lows)
            mod_blob = " ".join(m.lower() for m in entry.related_modules)
            sisters_blob = " ".join(s.lower() for s in entry.sisters)
            full_blob = " ".join(
                (eid_low, title_low, cat_low, kw_blob, summary_low, body_low, mod_blob, sisters_blob)
            )

            if not all(tok in full_blob for tok in tokens):
                continue

            score = 0
            if q_clean == eid_low:
                score += 1200
            elif q_clean in eid_low:
                score += 240
            if q_clean in title_low:
                score += 180
            if any(q_clean == kw for kw in kw_lows):
                score += 160

            title_words = set(_WORD_RE.findall(title_low))
            eid_words = set(_WORD_RE.findall(eid_low))
            for tok in tokens:
                if tok in eid_words:
                    score += 220
                elif tok in eid_low:
                    score += 110
                if tok in title_words:
                    score += 150
                elif tok in title_low:
                    score += 80
                if any(tok == kw for kw in kw_lows):
                    score += 130
                elif tok in kw_blob:
                    score += 65
                if tok in cat_low:
                    score += 45
                if tok in summary_low:
                    score += 25
                if tok in body_low:
                    score += 5
                if tok in mod_blob or tok in sisters_blob:
                    score += 15

            scored.append((score, -idx, entry))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in scored]

    def _teacher(self):
        from .teacher import DocsTeacher

        return DocsTeacher(library=self)

    def open_as_wordchart(self, entry_id: str):
        return self._teacher().open_as_wordchart(entry_id)

    def open_as_publisher(self, entry_id: str):
        return self._teacher().open_as_publisher(entry_id)

    def open_as_hypercard(self, entry_id: str):
        return self._teacher().open_as_hypercard(entry_id)

    def run_tutorial_step(self, entry_id: str, step_idx: int) -> dict[str, Any]:
        return self._teacher().run_tutorial_step(entry_id, step_idx)

    def teach_sister(
        self, seat_name: str, entry_id: str | None = None, *, registry: Any = None
    ) -> dict[str, Any]:
        return self._teacher().teach_sister(seat_name, entry_id, registry=registry)
