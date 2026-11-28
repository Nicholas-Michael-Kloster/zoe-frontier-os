"""GEM Application Environment Services (AES) — all 12 AES libraries,
OBJECT/TEDINFO/ICONBLK/BITBLK/PARMBLK structures, GEM 3.1 RC_*/OB_* helpers,
and exact 4-strip rectangle list clipping (WF_FIRSTXYWH / WF_NEXTXYWH).

Pure Python stdlib only.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import os
from pathlib import Path
import struct
from typing import Any, Sequence

from .vdi import (
    FIS_HOLLOW,
    FIS_PATTERN,
    FIS_SOLID,
    MD_REPLACE,
    MD_TRANS,
    VDIWorkstation,
)


class AESError(RuntimeError):
    """Error raised by GEM AESKernel."""


# ---------------------------------------------------------------------------
# GEM Constants
# ---------------------------------------------------------------------------

# Event flags (MU_*)
MU_KEYBD = 0x0001
MU_BUTTON = 0x0002
MU_M1 = 0x0004
MU_M2 = 0x0008
MU_MESAG = 0x0010
MU_TIMER = 0x0020
MU_M3 = 0x0040
MU_SYSMESAG = 0x0080

# Key state bits
K_RSHIFT = 0x0001
K_LSHIFT = 0x0002
K_CTRL = 0x0004
K_ALT = 0x0008

# AES Message Types
MN_SELECTED = 10
WM_REDRAW = 20
WM_TOPPED = 21
WM_CLOSED = 22
WM_FULLED = 23
WM_ARROWED = 24
WM_HSLID = 25
WM_VSLID = 26
WM_SIZED = 27
WM_MOVED = 28
WM_NEWTOP = 29
WM_UNTOPPED = 30
WM_ONTOP = 31
WM_OFFTOP = 32
PR_FINISH = 33
AC_OPEN = 40
AC_CLOSE = 41
CT_UPDATE = 50
CT_MOVE = 51
CT_NEWTOP = 52
CT_SWITCH = 53

# Object Types
G_BOX = 20
G_TEXT = 21
G_BOXTEXT = 22
G_IMAGE = 23
G_USERDEF = 24
G_PROGDEF = 24
G_IBOX = 25
G_BUTTON = 26
G_BOXCHAR = 27
G_STRING = 28
G_FTEXT = 29
G_FBOXTEXT = 30
G_ICON = 31
G_TITLE = 32

# Object Flags
NONE = 0x0000
SELECTABLE = 0x0001
DEFAULT = 0x0002
EXIT = 0x0004
EDITABLE = 0x0008
RBUTTON = 0x0010
LASTOB = 0x0020
TOUCHEXIT = 0x0040
HIDETREE = 0x0080
INDIRECT = 0x0100
ESCCANCEL = 0x0200
FL3DBAK = 0x0400

# Object States
NORMAL = 0x0000
SELECTED = 0x0001
CROSSED = 0x0002
CHECKED = 0x0004
DISABLED = 0x0008
OUTLINED = 0x0010
SHADOWED = 0x0020
WHITEBAK = 0x0040
DRAW3D = 0x0080

# Form dial modes
FMD_START = 0
FMD_GROW = 1
FMD_SHRINK = 2
FMD_FINISH = 3
FMD_ASTART = 4
FMD_AFINISH = 5

# objc_edit modes
EDSTART = 0
EDINIT = 1
EDCHAR = 2
EDEND = 3

# Window components (kind)
NAME = 0x0001
CLOSER = 0x0002
FULLER = 0x0004
MOVER = 0x0008
INFO = 0x0010
SIZER = 0x0020
UPARROW = 0x0040
DNARROW = 0x0080
VSLIDE = 0x0100
LFARROW = 0x0200
RTARROW = 0x0400
HSLIDE = 0x0800
HOTCLOSE = 0x1000

# Window get/set fields (WF_*)
WF_KIND = 1
WF_NAME = 2
WF_INFO = 3
WF_WORKXYWH = 4
WF_WXYWH = 4
WF_CURRXYWH = 5
WF_CXYWH = 5
WF_PREVXYWH = 6
WF_FULLXYWH = 7
WF_HSLIDE = 8
WF_VSLIDE = 9
WF_TOP = 10
WF_FIRSTXYWH = 11
WF_NEXTXYWH = 12
WF_IGNORE = 13
WF_NEWDESK = 14
WF_HSLSIZE = 15
WF_VSLSIZE = 16
WF_SCREEN = 17
WF_TATTRB = 18
WF_SIZTOP = 19
WF_TOPAP = 20

# wind_calc modes
WC_BORDER = 0
WC_WORK = 1

# wind_update modes
END_UPDATE = 0
BEG_UPDATE = 1
END_MCTRL = 2
BEG_MCTRL = 3
BEG_EMERG = 4
END_EMERG = 5

# graf_mouse shapes
ARROW = 0
TEXT_CRSR = 1
HOURGLASS = 2
BUSY_BEE = 2
POINT_HAND = 3
FLAT_HAND = 4
THIN_CROSS = 5
THICK_CROSS = 6
OUTLN_CROSS = 7
M_PUSH = 100
M_POP = 101
USER_DEF = 255
M_OFF = 256
M_ON = 257

# Resource types (rsrc_gaddr)
R_TREE = 0
R_OBJECT = 1
R_TEDINFO = 2
R_ICONBLK = 3
R_BITBLK = 4
R_STRING = 5
R_IMAGEDATA = 6
R_OBSPEC = 7
R_TEPTEXT = 8
R_TEPTMPLT = 9
R_TEPVALID = 10
R_IBPMASK = 11
R_IBPDATA = 12
R_IBPTEXT = 13
R_BIPDATA = 14
R_FRSTR = 15
R_FRIMG = 16

# Scrap format bitmasks
SCRAP_CSV = 0x01
SCRAP_TXT = 0x02
SCRAP_GEM = 0x04
SCRAP_IMG = 0x08
SCRAP_DCA = 0x10
SCRAP_USR = 0x8000


# ---------------------------------------------------------------------------
# GRECT & GEM 3.1 RC_* Geometry Helpers
# ---------------------------------------------------------------------------

@dataclass
class GRECT:
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0


def rc_equal(r1: GRECT, r2: GRECT) -> bool:
    return (r1.x == r2.x) and (r1.y == r2.y) and (r1.w == r2.w) and (r1.h == r2.h)


def rc_copy(r: GRECT) -> GRECT:
    return GRECT(r.x, r.y, r.w, r.h)


def rc_intersect(r1: GRECT, r2: GRECT) -> tuple[bool, GRECT]:
    x0 = max(r1.x, r2.x)
    y0 = max(r1.y, r2.y)
    x1 = min(r1.x + r1.w, r2.x + r2.w)
    y1 = min(r1.y + r1.h, r2.y + r2.h)
    w = x1 - x0
    h = y1 - y0
    if w > 0 and h > 0:
        return True, GRECT(x0, y0, w, h)
    return False, GRECT(0, 0, 0, 0)


def rc_constrain(outer: GRECT, inner: GRECT) -> GRECT:
    w = min(inner.w, outer.w)
    h = min(inner.h, outer.h)
    x = max(outer.x, min(inner.x, outer.x + outer.w - w))
    y = max(outer.y, min(inner.y, outer.y + outer.h - h))
    return GRECT(x, y, max(0, w), max(0, h))


def rc_inside(x: int, y: int, rect: GRECT) -> bool:
    return rect.x <= x < rect.x + rect.w and rect.y <= y < rect.y + rect.h


def rc_grect_to_array(rect: GRECT) -> list[int]:
    return [rect.x, rect.y, rect.x + max(0, rect.w) - 1, rect.y + max(0, rect.h) - 1]


def subtract_rect(target: GRECT, occluder: GRECT) -> list[GRECT]:
    """Subtract occluder from target into up to 4 pairwise-disjoint strips."""
    hit, inter = rc_intersect(target, occluder)
    if not hit:
        return [rc_copy(target)] if (target.w > 0 and target.h > 0) else []

    strips: list[GRECT] = []
    # Top strip
    if inter.y > target.y:
        strips.append(GRECT(target.x, target.y, target.w, inter.y - target.y))
    # Bottom strip
    t_bot = target.y + target.h
    i_bot = inter.y + inter.h
    if i_bot < t_bot:
        strips.append(GRECT(target.x, i_bot, target.w, t_bot - i_bot))
    # Left middle strip
    if inter.x > target.x:
        strips.append(GRECT(target.x, inter.y, inter.x - target.x, inter.h))
    # Right middle strip
    t_right = target.x + target.w
    i_right = inter.x + inter.w
    if i_right < t_right:
        strips.append(GRECT(i_right, inter.y, t_right - i_right, inter.h))
    return strips


# ---------------------------------------------------------------------------
# GEM Object Tree Data Structures
# ---------------------------------------------------------------------------

@dataclass
class TEDINFO:
    te_ptext: str = ""
    te_ptmplt: str = ""
    te_pvalid: str = ""
    te_font: int = 3
    te_fontid: int = 1
    te_just: int = 0
    te_color: int = 0x1180
    te_fontsize: int = 0
    te_thickness: int = 1
    te_txtlen: int = 0
    te_tmplen: int = 0

    def __post_init__(self) -> None:
        if self.te_txtlen <= 0:
            self.te_txtlen = max(1, len(self.te_ptext) + 1)
        if self.te_tmplen <= 0:
            self.te_tmplen = max(1, len(self.te_ptmplt) + 1)


@dataclass
class ICONBLK:
    ib_pmask: bytes = b""
    ib_pdata: bytes = b""
    ib_ptext: str = ""
    ib_char: int = 0x1000
    ib_xchar: int = 0
    ib_ychar: int = 0
    ib_xicon: int = 0
    ib_yicon: int = 0
    ib_wicon: int = 32
    ib_hicon: int = 32
    ib_xtext: int = 0
    ib_ytext: int = 32
    ib_wtext: int = 48
    ib_htext: int = 8


@dataclass
class BITBLK:
    bi_pdata: bytes = b""
    bi_wb: int = 4
    bi_hl: int = 16
    bi_x: int = 0
    bi_y: int = 0
    bi_color: int = 1


@dataclass
class OBJECT:
    ob_next: int = -1
    ob_head: int = -1
    ob_tail: int = -1
    ob_type: int = G_BOX
    ob_flags: int = NONE
    ob_state: int = NORMAL
    ob_spec: Any = 0
    ob_x: int = 0
    ob_y: int = 0
    ob_width: int = 0
    ob_height: int = 0


@dataclass
class PARMBLK:
    pb_tree: list[OBJECT] | None = None
    pb_obj: int = 0
    pb_prevstate: int = 0
    pb_currstate: int = 0
    pb_x: int = 0
    pb_y: int = 0
    pb_w: int = 0
    pb_h: int = 0
    pb_xc: int = 0
    pb_yc: int = 0
    pb_wc: int = 0
    pb_hc: int = 0
    pb_parm: int = 0


# ---------------------------------------------------------------------------
# GEM 3.1 OB_* Helpers
# ---------------------------------------------------------------------------

def ob_dostate(tree: Sequence[OBJECT], obj_idx: int, mask: int) -> None:
    tree[obj_idx].ob_state |= mask


def ob_undostate(tree: Sequence[OBJECT], obj_idx: int, mask: int) -> None:
    tree[obj_idx].ob_state &= ~mask


def ob_isstate(tree: Sequence[OBJECT], obj_idx: int, mask: int) -> bool:
    return bool(tree[obj_idx].ob_state & mask)


def ob_doflag(tree: Sequence[OBJECT], obj_idx: int, mask: int) -> None:
    tree[obj_idx].ob_flags |= mask


def ob_undoflag(tree: Sequence[OBJECT], obj_idx: int, mask: int) -> None:
    tree[obj_idx].ob_flags &= ~mask


def ob_isflag(tree: Sequence[OBJECT], obj_idx: int, mask: int) -> bool:
    return bool(tree[obj_idx].ob_flags & mask)


def ob_get_text(tree: Sequence[OBJECT], obj_idx: int) -> str:
    spec = tree[obj_idx].ob_spec
    if isinstance(spec, TEDINFO):
        return spec.te_ptext
    if isinstance(spec, ICONBLK):
        return spec.ib_ptext
    if isinstance(spec, str):
        return spec
    return ""


def ob_set_text(tree: Sequence[OBJECT], obj_idx: int, text: str) -> None:
    spec = tree[obj_idx].ob_spec
    if isinstance(spec, TEDINFO):
        spec.te_ptext = text
    elif isinstance(spec, ICONBLK):
        spec.ib_ptext = text
    else:
        tree[obj_idx].ob_spec = text


# ---------------------------------------------------------------------------
# AES Application & Window Records
# ---------------------------------------------------------------------------

@dataclass
class AESApp:
    ap_id: int
    name: str
    msg_queue: deque[bytes] = field(default_factory=deque)
    menu_title: str = ""


@dataclass
class AESWindow:
    handle: int
    kind: int
    max_rect: GRECT
    curr_rect: GRECT = field(default_factory=GRECT)
    prev_rect: GRECT = field(default_factory=GRECT)
    full_rect: GRECT = field(default_factory=GRECT)
    is_open: bool = False
    is_fulled: bool = False
    title: str = ""
    info: str = ""
    hslide: int = 0
    vslide: int = 0
    hslsize: int = 1000
    vslsize: int = 1000
    owner_ap_id: int = 0
    clip_rects: list[GRECT] = field(default_factory=list)
    clip_cursor: int = 0


# ---------------------------------------------------------------------------
# AESKernel
# ---------------------------------------------------------------------------

class AESKernel:
    """GEM AES Kernel implementing all 12 AES libraries & window rectangle clipping."""

    TITLE_BAR_H = 20
    INFO_BAR_H = 16
    SCROLL_W = 16
    BORDER_PX = 2

    def __init__(
        self,
        screen_w: int = 800,
        screen_h: int = 600,
        wchar: int = 8,
        hchar: int = 16,
        scrap_dir: str | Path | None = None,
        max_windows: int = 32,
    ) -> None:
        self.screen_rect = GRECT(0, 0, screen_w, screen_h)
        self.wchar = wchar
        self.hchar = hchar
        self.max_windows = max_windows

        self.apps: dict[int, AESApp] = {}
        self._next_ap_id: int = 0
        self.active_ap_id: int = -1

        self.windows: dict[int, AESWindow] = {}
        self._next_wind_handle: int = 1
        self.z_order: list[int] = []  # bottom-to-top; last is topmost

        self.menu_tree: list[OBJECT] | None = None
        self.menu_visible: bool = False
        self.menu_click_mode: int = 0  # 0=drop-down, 1=pull-down
        self.dclick_rate: int = 2
        self.mouse_shape: int = ARROW
        self.mouse_hidden: int = 0
        self._mouse_stack: list[int] = []
        self.mouse_x: int = screen_w // 2
        self.mouse_y: int = screen_h // 2
        self.mouse_buttons: int = 0
        self.key_state: int = 0

        self.update_lock_depth: int = 0
        self.mctrl_lock_depth: int = 0
        self.emerg_lock_depth: int = 0

        self.key_queue: deque[int] = deque()
        self.button_queue: deque[tuple[int, int, int, int, int]] = deque()
        self.trecord_buf: list[dict[str, Any]] = []

        self.scrap_dir: Path | None = Path(scrap_dir) if scrap_dir is not None else None
        self.scrap_store: dict[str, bytes] = {}

        self.resource_trees: list[list[OBJECT]] = []
        self.resource_strings: list[str] = []
        self.resource_images: list[BITBLK] = []
        self.resource_tedinfos: list[TEDINFO] = []
        self.resource_iconblks: list[ICONBLK] = []
        self.resource_bitblks: list[BITBLK] = []
        self.resource_doc: Any = None

        self.shel_cmd: str = ""
        self.shel_tail: str = ""
        self.shel_buffer: bytes = b""
        self.shel_env: dict[str, str] = {"PATH": "C:\\", "GEMAPPS": "C:\\GEMAPPS"}
        self.desktop_tree: list[OBJECT] | None = None
        self.alert_history: list[dict[str, Any]] = []
        self.next_alert_response: int | None = None

    # --- Message Packing Helpers ---
    @staticmethod
    def pack_message(msg_type: int, sender_id: int, *words: int) -> bytes:
        w = list(words[:5])
        while len(w) < 5:
            w.append(0)
        return struct.pack("<8h", int(msg_type), int(sender_id), 0, *(int(x) for x in w))

    @staticmethod
    def unpack_message(raw: bytes | Sequence[int]) -> tuple[int, ...]:
        if isinstance(raw, (bytes, bytearray)):
            return struct.unpack("<8h", raw[:16])
        vals = list(raw[:8])
        while len(vals) < 8:
            vals.append(0)
        return tuple(int(x) for x in vals)

    # --- 1. Application Library (appl_*) ---
    def appl_init(self, name: str = "ZOEAPP") -> int:
        ap_id = self._next_ap_id
        self._next_ap_id += 1
        self.apps[ap_id] = AESApp(ap_id=ap_id, name=name[:8].upper())
        self.active_ap_id = ap_id
        return ap_id

    def appl_exit(self, ap_id: int | None = None) -> int:
        target = self.active_ap_id if ap_id is None else ap_id
        if target in self.apps:
            del self.apps[target]
            if self.active_ap_id == target:
                self.active_ap_id = next(iter(self.apps), -1)
            return 1
        return 0

    def appl_find(self, name: str) -> int:
        target = name.strip().upper()[:8]
        for ap_id, app in self.apps.items():
            if app.name.strip() == target:
                return ap_id
        return -1

    def appl_write(self, ap_id: int, length: int = 16, msg: bytes | Sequence[int] = b"") -> int:
        # Also allow appl_write(ap_id, msg) shorthand when length is bytes/sequence
        if isinstance(length, (bytes, bytearray, tuple, list)):
            msg = length
        app = self.apps.get(ap_id)
        if app is None:
            return 0
        raw = msg if isinstance(msg, (bytes, bytearray)) else self.pack_message(msg[0], msg[1], *msg[3:8])
        app.msg_queue.append(bytes(raw[:16].ljust(16, b"\x00")))
        return 1

    def appl_read(self, ap_id: int, length: int = 16) -> bytes:
        app = self.apps.get(ap_id)
        if app is None or not app.msg_queue:
            return b""
        return app.msg_queue.popleft()[:length]

    def appl_trecord(self, events: Sequence[dict[str, Any]]) -> int:
        self.trecord_buf = list(events)
        return len(self.trecord_buf)

    def appl_tplay(self, count: int | None = None) -> int:
        items = self.trecord_buf[:count] if count is not None else self.trecord_buf
        for ev in items:
            etype = ev.get("type")
            if etype == "key":
                self.key_queue.append(int(ev.get("key", 0)))
            elif etype == "button":
                self.button_queue.append(
                    (
                        int(ev.get("x", self.mouse_x)),
                        int(ev.get("y", self.mouse_y)),
                        int(ev.get("buttons", 1)),
                        int(ev.get("kstate", 0)),
                        int(ev.get("clicks", 1)),
                    )
                )
        return len(items)

    def appl_bvset(self, bvdisk: int, bvhard: int) -> int:
        return 1

    def appl_yield(self) -> int:
        return 1

    # --- Event Injection Helpers ---
    def push_key(self, keycode: int, kstate: int = 0) -> None:
        self.key_state = kstate
        self.key_queue.append(keycode)

    def push_button(
        self, x: int, y: int, buttons: int = 1, clicks: int = 1, kstate: int = 0
    ) -> None:
        self.mouse_x = x
        self.mouse_y = y
        self.mouse_buttons = buttons
        self.key_state = kstate
        self.button_queue.append((x, y, buttons, kstate, clicks))

    def _active_app(self) -> AESApp | None:
        if self.active_ap_id in self.apps:
            return self.apps[self.active_ap_id]
        if self.apps:
            first = next(iter(self.apps))
            return self.apps[first]
        return None

    # --- 2. Event Library (evnt_*) ---
    def evnt_keybd(self) -> int:
        if self.key_queue:
            return self.key_queue.popleft()
        return 0

    def evnt_button(
        self, clicks: int = 1, mask: int = 1, state: int = 1
    ) -> tuple[int, int, int, int, int]:
        if self.button_queue:
            x, y, btn, ks, bcl = self.button_queue.popleft()
            return (bcl, x, y, btn, ks)
        return (0, self.mouse_x, self.mouse_y, self.mouse_buttons, self.key_state)

    def evnt_mouse(
        self, flag: int, rect: GRECT
    ) -> tuple[int, int, int, int]:
        inside = rc_inside(self.mouse_x, self.mouse_y, rect)
        triggered = (inside and flag == 0) or (not inside and flag == 1)
        return (1 if triggered else 0, self.mouse_x, self.mouse_y, self.mouse_buttons)

    def evnt_mesag(self, ap_id: int | None = None) -> tuple[int, ...] | None:
        app = self.apps.get(ap_id) if ap_id is not None else self._active_app()
        if app is not None and app.msg_queue:
            return self.unpack_message(app.msg_queue.popleft())
        return None

    def evnt_timer(self, locount: int = 0, hicount: int = 0) -> int:
        return 1

    def evnt_dclick(self, rate: int = 2, setit: int = 0) -> int:
        if setit:
            self.dclick_rate = max(0, min(4, int(rate)))
        return self.dclick_rate

    def evnt_multi(
        self,
        flags: int,
        bclicks: int = 1,
        bmask: int = 1,
        bstate: int = 1,
        m1flag: int = 0,
        m1rect: GRECT | None = None,
        m2flag: int = 0,
        m2rect: GRECT | None = None,
        locount: int = 0,
        hicount: int = 0,
        ap_id: int | None = None,
    ) -> tuple[int, int, int, int, int, int, int, tuple[int, ...] | None]:
        """Non-blocking deterministic drain returning (ev_flags, mx, my, mb, ks, kr, bcl, msg)."""
        fired = 0
        kr = 0
        bcl = 0
        msg: tuple[int, ...] | None = None

        if (flags & MU_MESAG):
            m = self.evnt_mesag(ap_id=ap_id)
            if m is not None:
                fired |= MU_MESAG
                msg = m

        if (flags & MU_KEYBD) and self.key_queue:
            kr = self.key_queue.popleft()
            fired |= MU_KEYBD

        if (flags & MU_BUTTON) and self.button_queue:
            mx, my, mb, ks, bcl = self.button_queue.popleft()
            self.mouse_x, self.mouse_y, self.mouse_buttons, self.key_state = mx, my, mb, ks
            fired |= MU_BUTTON

        if (flags & MU_M1) and m1rect is not None:
            inside = rc_inside(self.mouse_x, self.mouse_y, m1rect)
            if (inside and m1flag == 0) or (not inside and m1flag == 1):
                fired |= MU_M1

        if (flags & MU_M2) and m2rect is not None:
            inside = rc_inside(self.mouse_x, self.mouse_y, m2rect)
            if (inside and m2flag == 0) or (not inside and m2flag == 1):
                fired |= MU_M2

        if fired == 0 and (flags & MU_TIMER):
            fired |= MU_TIMER

        return (
            fired,
            self.mouse_x,
            self.mouse_y,
            self.mouse_buttons,
            self.key_state,
            kr,
            bcl,
            msg,
        )

    # --- 3. Menu Library (menu_*) ---
    def menu_bar(self, tree: list[OBJECT] | None, show: int = 1) -> int:
        if show:
            self.menu_tree = tree
            self.menu_visible = tree is not None
        else:
            self.menu_visible = False
        return 1

    def menu_icheck(self, tree: list[OBJECT], item: int, check: int) -> int:
        if 0 <= item < len(tree):
            if check:
                ob_dostate(tree, item, CHECKED)
            else:
                ob_undostate(tree, item, CHECKED)
            return 1
        return 0

    def menu_ienable(self, tree: list[OBJECT], item: int, enable: int) -> int:
        if 0 <= item < len(tree):
            if enable:
                ob_undostate(tree, item, DISABLED)
            else:
                ob_dostate(tree, item, DISABLED)
            return 1
        return 0

    def menu_tnormal(self, tree: list[OBJECT], title: int, normal: int) -> int:
        if 0 <= title < len(tree):
            if normal:
                ob_undostate(tree, title, SELECTED)
            else:
                ob_dostate(tree, title, SELECTED)
            return 1
        return 0

    def menu_text(self, tree: list[OBJECT], item: int, text: str) -> int:
        if 0 <= item < len(tree):
            ob_set_text(tree, item, text)
            return 1
        return 0

    def menu_register(self, ap_id: int, title: str) -> int:
        app = self.apps.get(ap_id)
        if app is None:
            return -1
        app.menu_title = title
        return ap_id

    def menu_unregister(self, menu_id: int) -> int:
        app = self.apps.get(menu_id)
        if app:
            app.menu_title = ""
            return 1
        return 0

    def menu_click(self, click: int = 0, setit: int = 0) -> int:
        if setit:
            self.menu_click_mode = 1 if click else 0
        return self.menu_click_mode

    # --- 4. Object Library (objc_*) ---
    def objc_add(self, tree: list[OBJECT], parent: int, child: int) -> int:
        if not (0 <= parent < len(tree) and 0 <= child < len(tree)) or parent == child:
            return 0
        p_obj = tree[parent]
        c_obj = tree[child]
        if p_obj.ob_head == -1:
            p_obj.ob_head = child
            p_obj.ob_tail = child
            c_obj.ob_next = parent
        else:
            old_tail = p_obj.ob_tail
            tree[old_tail].ob_next = child
            p_obj.ob_tail = child
            c_obj.ob_next = parent
        return 1

    def objc_delete(self, tree: list[OBJECT], obj_idx: int) -> int:
        if not (0 <= obj_idx < len(tree)):
            return 0
        for p_idx, obj in enumerate(tree):
            if obj.ob_head == -1:
                continue
            cur = obj.ob_head
            prev = -1
            while cur != -1 and cur != p_idx:
                if cur == obj_idx:
                    nxt = tree[cur].ob_next
                    if prev == -1:
                        obj.ob_head = nxt if nxt != p_idx else -1
                    else:
                        tree[prev].ob_next = nxt
                    if obj.ob_tail == cur:
                        obj.ob_tail = prev if prev != -1 else -1
                    tree[cur].ob_next = -1
                    return 1
                prev = cur
                cur = tree[cur].ob_next
        return 0

    def objc_offset(self, tree: Sequence[OBJECT], obj_idx: int) -> tuple[int, int]:
        if not (0 <= obj_idx < len(tree)):
            return (0, 0)
        parent_map: dict[int, int] = {}
        for p_idx, node in enumerate(tree):
            cur = node.ob_head
            guard = 0
            while cur != -1 and cur != p_idx and guard < len(tree):
                parent_map[cur] = p_idx
                cur = tree[cur].ob_next
                guard += 1
        x = 0
        y = 0
        cur = obj_idx
        seen: set[int] = set()
        while cur in parent_map and cur not in seen:
            seen.add(cur)
            x += tree[cur].ob_x
            y += tree[cur].ob_y
            cur = parent_map[cur]
        x += tree[cur].ob_x
        y += tree[cur].ob_y
        return (x, y)

    def ob_xywh(self, tree: Sequence[OBJECT], obj_idx: int) -> GRECT:
        x, y = self.objc_offset(tree, obj_idx)
        return GRECT(x, y, tree[obj_idx].ob_width, tree[obj_idx].ob_height)

    def objc_find(
        self, tree: Sequence[OBJECT], start_ob: int, depth: int, mx: int, my: int
    ) -> int:
        if not tree or not (0 <= start_ob < len(tree)):
            return -1

        def walk(idx: int, d: int, ox: int, oy: int) -> int:
            node = tree[idx]
            if node.ob_flags & HIDETREE:
                return -1
            ax = ox + node.ob_x
            ay = oy + node.ob_y
            if not (ax <= mx < ax + node.ob_width and ay <= my < ay + node.ob_height):
                return -1
            best = idx
            if d > 0 and node.ob_head != -1:
                child = node.ob_head
                guard = 0
                while child != -1 and child != idx and guard < len(tree):
                    hit = walk(child, d - 1, ax, ay)
                    if hit != -1:
                        best = hit
                    child = tree[child].ob_next
                    guard += 1
            return best

        px, py = self.objc_offset(tree, start_ob)
        node = tree[start_ob]
        return walk(start_ob, depth, px - node.ob_x, py - node.ob_y)

    def objc_order(self, tree: list[OBJECT], obj_idx: int, new_pos: int) -> int:
        # Find parent and reorder child list
        for p_idx, p in enumerate(tree):
            if p.ob_head == -1:
                continue
            children: list[int] = []
            cur = p.ob_head
            guard = 0
            while cur != -1 and cur != p_idx and guard < len(tree):
                children.append(cur)
                cur = tree[cur].ob_next
                guard += 1
            if obj_idx in children:
                children.remove(obj_idx)
                pos = len(children) if new_pos < 0 else max(0, min(len(children), new_pos))
                children.insert(pos, obj_idx)
                p.ob_head = children[0]
                p.ob_tail = children[-1]
                for i, cid in enumerate(children):
                    tree[cid].ob_next = children[i + 1] if i + 1 < len(children) else p_idx
                return 1
        return 0

    def objc_change(
        self,
        tree: list[OBJECT],
        obj_idx: int,
        clip_rect: GRECT,
        new_state: int,
        redraw: int = 0,
        vdi: VDIWorkstation | None = None,
    ) -> int:
        if not (0 <= obj_idx < len(tree)):
            return 0
        tree[obj_idx].ob_state = new_state
        if redraw and vdi is not None:
            self.objc_draw(tree, obj_idx, 8, clip_rect, vdi=vdi)
        return 1

    def objc_edit(
        self,
        tree: list[OBJECT],
        obj_idx: int,
        in_char: int,
        idx_pos: int,
        kind: int,
    ) -> tuple[int, int]:
        if not (0 <= obj_idx < len(tree)):
            return (0, idx_pos)
        txt = ob_get_text(tree, obj_idx)
        if kind in (EDSTART, EDINIT):
            return (1, len(txt))
        if kind == EDEND:
            return (1, idx_pos)
        if kind == EDCHAR:
            ch_low = in_char & 0xFF
            if ch_low in (8, 127):  # Backspace
                if txt and idx_pos > 0:
                    txt = txt[: idx_pos - 1] + txt[idx_pos:]
                    idx_pos -= 1
            elif ch_low == 27:  # Escape clears field
                txt = ""
                idx_pos = 0
            elif 32 <= ch_low <= 126:
                txt = txt[:idx_pos] + chr(ch_low) + txt[idx_pos:]
                idx_pos += 1
            ob_set_text(tree, obj_idx, txt)
            return (1, idx_pos)
        return (0, idx_pos)

    def objc_draw(
        self,
        tree: Sequence[OBJECT],
        start_ob: int,
        depth: int,
        clip_rect: GRECT,
        vdi: VDIWorkstation | None = None,
    ) -> int:
        if vdi is None or not tree or not (0 <= start_ob < len(tree)):
            return 1 if tree else 0
        prev_clip = (vdi.clip_enabled, vdi.clip_rect)
        vdi.vs_clip(
            True,
            (
                clip_rect.x,
                clip_rect.y,
                clip_rect.x + max(1, clip_rect.w) - 1,
                clip_rect.y + max(1, clip_rect.h) - 1,
            ),
        )

        def draw_node(idx: int, d: int, ox: int, oy: int) -> None:
            node = tree[idx]
            if node.ob_flags & HIDETREE:
                return
            ax = ox + node.ob_x
            ay = oy + node.ob_y
            x2 = ax + max(1, node.ob_width) - 1
            y2 = ay + max(1, node.ob_height) - 1
            otype = node.ob_type & 0xFF

            # Determine inside/border colors
            fill_col = 0
            border_col = 1
            text_col = 1
            if isinstance(node.ob_spec, int):
                cw = node.ob_spec & 0xFFFF
                fill_col = cw & 0xF
                border_col = (cw >> 12) & 0xF or 1
                text_col = (cw >> 8) & 0xF or 1

            if node.ob_state & SELECTED:
                fill_col = 1
                text_col = 0

            if otype in (G_BOX, G_BOXCHAR, G_BUTTON, G_BOXTEXT, G_FBOXTEXT):
                vdi.vswr_mode(MD_REPLACE)
                vdi.vsf_interior(FIS_SOLID)
                vdi.vsf_color(fill_col)
                vdi.vsf_perimeter(1)
                vdi.v_bar(ax, ay, x2, y2)
                vdi.vsl_color(border_col)
                vdi.v_pline([(ax, ay), (x2, ay), (x2, y2), (ax, y2), (ax, ay)])

            if node.ob_state & OUTLINED:
                vdi.vsl_color(1)
                vdi.v_pline([(ax - 3, ay - 3), (x2 + 3, ay - 3), (x2 + 3, y2 + 3), (ax - 3, y2 + 3), (ax - 3, ay - 3)])

            label = ob_get_text(tree, idx)
            if label and otype in (G_STRING, G_BUTTON, G_TITLE, G_TEXT, G_BOXTEXT, G_FTEXT, G_FBOXTEXT):
                vdi.vswr_mode(MD_TRANS)
                vdi.vst_color(text_col)
                vdi.v_gtext(ax + 4, ay + 2, label)

            if d > 0 and node.ob_head != -1:
                child = node.ob_head
                guard = 0
                while child != -1 and child != idx and guard < len(tree):
                    draw_node(child, d - 1, ax, ay)
                    child = tree[child].ob_next
                    guard += 1

        px, py = self.objc_offset(tree, start_ob)
        node = tree[start_ob]
        draw_node(start_ob, depth, px - node.ob_x, py - node.ob_y)
        vdi.vs_clip(prev_clip[0], prev_clip[1])
        return 1

    # --- 5. Form Library (form_*) ---
    def form_center(self, tree: list[OBJECT]) -> GRECT:
        if not tree:
            return GRECT()
        root = tree[0]
        cx = max(0, (self.screen_rect.w - root.ob_width) // 2)
        cy = max(0, (self.screen_rect.h - root.ob_height) // 2)
        root.ob_x = cx
        root.ob_y = cy
        return GRECT(cx - 3, cy - 3, root.ob_width + 6, root.ob_height + 6)

    def form_dial(
        self,
        flag: int,
        little: GRECT | None = None,
        big: GRECT | None = None,
    ) -> int:
        return 1

    def form_alert(self, def_btn: int, alert_str: str) -> int:
        # Parse "[icon][line1|line2][btn1|btn2]"
        parts = alert_str.strip()
        icon = 0
        lines: list[str] = []
        buttons: list[str] = ["OK"]
        if parts.startswith("[") and parts.endswith("]"):
            segs = parts[1:-1].split("][")
            if len(segs) >= 1 and segs[0].isdigit():
                icon = int(segs[0])
            if len(segs) >= 2:
                lines = segs[1].split("|")
            if len(segs) >= 3 and segs[2]:
                buttons = segs[2].split("|")
        chosen = def_btn if 1 <= def_btn <= len(buttons) else 1
        if self.next_alert_response is not None:
            chosen = max(1, min(len(buttons), self.next_alert_response))
            self.next_alert_response = None
        self.alert_history.append(
            {"icon": icon, "lines": lines, "buttons": buttons, "chosen": chosen}
        )
        return chosen

    def form_error(self, errnum: int) -> int:
        return self.form_alert(1, f"[3][DOS Error {errnum}][OK]")

    def form_keybd(
        self, tree: list[OBJECT], obj_idx: int, next_obj: int, key: int
    ) -> tuple[int, int, int]:
        # Return (cont, next_obj, remaining_char)
        ch_low = key & 0xFF
        if ch_low == 13:  # Enter activates DEFAULT object
            for idx, obj in enumerate(tree):
                if (obj.ob_flags & DEFAULT) and not (obj.ob_state & DISABLED):
                    return (0, idx, 0)
            return (0, obj_idx, 0)
        if ch_low == 27:  # Escape activates ESCCANCEL or Cancel/Exit EXIT button if present
            for idx, obj in enumerate(tree):
                if (obj.ob_flags & ESCCANCEL) and not (obj.ob_state & DISABLED):
                    return (0, idx, 0)
            for idx, obj in enumerate(tree):
                if (obj.ob_flags & EXIT) and not (obj.ob_state & DISABLED):
                    label = ob_get_text(tree, idx).strip().lower()
                    if label in ("cancel", "exit"):
                        return (0, idx, 0)
            return (0, obj_idx, 0)
        return (1, next_obj, key)

    def _find_parent(self, tree: Sequence[OBJECT], target_idx: int) -> int:
        for p_idx, node in enumerate(tree):
            cur = node.ob_head
            guard = 0
            while cur != -1 and cur != p_idx and guard < len(tree):
                if cur == target_idx:
                    return p_idx
                cur = tree[cur].ob_next
                guard += 1
        return -1

    def form_button(
        self, tree: list[OBJECT], obj_idx: int, clicks: int = 1
    ) -> tuple[int, int]:
        if not (0 <= obj_idx < len(tree)):
            return (1, 0)
        obj = tree[obj_idx]
        if obj.ob_state & DISABLED:
            return (1, 0)

        if obj.ob_flags & RBUTTON:
            parent = self._find_parent(tree, obj_idx)
            if parent != -1:
                cur = tree[parent].ob_head
                guard = 0
                while cur != -1 and cur != parent and guard < len(tree):
                    if tree[cur].ob_flags & RBUTTON:
                        ob_undostate(tree, cur, SELECTED)
                    cur = tree[cur].ob_next
                    guard += 1
            ob_dostate(tree, obj_idx, SELECTED)
        elif obj.ob_flags & SELECTABLE:
            if obj.ob_state & SELECTED:
                ob_undostate(tree, obj_idx, SELECTED)
            else:
                ob_dostate(tree, obj_idx, SELECTED)

        if obj.ob_flags & (EXIT | TOUCHEXIT):
            return (0, obj_idx)
        return (1, obj_idx)

    def form_do(
        self,
        tree: list[OBJECT],
        start_fld: int = 0,
        simulated_events: Sequence[dict[str, Any]] | None = None,
    ) -> int:
        edit_obj = start_fld
        edit_pos = len(ob_get_text(tree, edit_obj)) if 0 <= edit_obj < len(tree) else 0

        events = list(simulated_events) if simulated_events is not None else []
        # Drain queued button/key events if no explicit list provided
        if not events:
            while self.button_queue:
                mx, my, _mb, _ks, bcl = self.button_queue.popleft()
                events.append({"type": "click", "x": mx, "y": my, "clicks": bcl})
            while self.key_queue:
                events.append({"type": "key", "key": self.key_queue.popleft()})

        for ev in events:
            etype = ev.get("type")
            if etype == "click":
                if "obj" in ev:
                    hit = int(ev["obj"])
                else:
                    hit = self.objc_find(tree, 0, 8, int(ev["x"]), int(ev["y"]))
                if hit != -1:
                    if not (0 <= hit < len(tree)):
                        raise AESError(
                            f"Dialog click object index {hit} out of range 0..{len(tree) - 1}"
                        )
                    cont, ret_obj = self.form_button(tree, hit, int(ev.get("clicks", 1)))
                    if tree[hit].ob_flags & EDITABLE:
                        edit_obj = hit
                        edit_pos = len(ob_get_text(tree, hit))
                    if cont == 0:
                        return ret_obj
            elif etype == "key":
                key = int(ev["key"])
                cont, nxt, rem = self.form_keybd(tree, edit_obj, edit_obj, key)
                if cont == 0:
                    return nxt
                if rem and 0 <= edit_obj < len(tree) and (tree[edit_obj].ob_flags & EDITABLE):
                    _, edit_pos = self.objc_edit(tree, edit_obj, rem, edit_pos, EDCHAR)

        # Fallback: return DEFAULT object if present
        for idx, obj in enumerate(tree):
            if (obj.ob_flags & DEFAULT) and not (obj.ob_state & DISABLED):
                return idx
        return 0

    def ob_draw_dialog(
        self,
        tree: list[OBJECT],
        vdi: VDIWorkstation | None = None,
        simulated_events: Sequence[dict[str, Any]] | None = None,
    ) -> int:
        rect = self.form_center(tree)
        self.form_dial(FMD_START, rect, rect)
        if vdi is not None:
            self.objc_draw(tree, 0, 8, rect, vdi=vdi)
        res = self.form_do(tree, 0, simulated_events=simulated_events)
        self.form_dial(FMD_FINISH, rect, rect)
        return res

    # --- 6. Graphics Library (graf_*) ---
    def graf_rubberbox(
        self, x: int, y: int, min_w: int, min_h: int
    ) -> tuple[int, int]:
        w = max(min_w, abs(self.mouse_x - x))
        h = max(min_h, abs(self.mouse_y - y))
        return (w, h)

    graf_rubbox = graf_rubberbox

    def graf_dragbox(
        self, w: int, h: int, sx: int, sy: int, bound: GRECT
    ) -> tuple[int, int]:
        c = rc_constrain(bound, GRECT(self.mouse_x, self.mouse_y, w, h))
        return (c.x, c.y)

    def graf_movebox(
        self, w: int, h: int, sx: int, sy: int, dx: int, dy: int
    ) -> int:
        return 1

    graf_mbox = graf_movebox

    def graf_growbox(self, start: GRECT, end: GRECT) -> int:
        return 1

    def graf_shrinkbox(self, end: GRECT, start: GRECT) -> int:
        return 1

    def graf_watchbox(
        self, tree: list[OBJECT], obj_idx: int, in_state: int, out_state: int
    ) -> int:
        r = self.ob_xywh(tree, obj_idx)
        inside = rc_inside(self.mouse_x, self.mouse_y, r)
        tree[obj_idx].ob_state = in_state if inside else out_state
        return 1 if inside else 0

    def graf_slidebox(
        self, tree: list[OBJECT], parent: int, obj_idx: int, is_vert: int
    ) -> int:
        p = tree[parent]
        o = tree[obj_idx]
        if is_vert:
            span = max(1, p.ob_height - o.ob_height)
            return max(0, min(1000, int(round((o.ob_y * 1000) / span))))
        span = max(1, p.ob_width - o.ob_width)
        return max(0, min(1000, int(round((o.ob_x * 1000) / span))))

    def graf_handle(self) -> tuple[int, int, int, int, int]:
        return (1, self.wchar, self.hchar, self.wchar + 2, self.hchar + 2)

    def graf_mouse(self, m_number: int) -> int:
        if m_number == M_PUSH:
            self._mouse_stack.append(self.mouse_shape)
        elif m_number == M_POP:
            if self._mouse_stack:
                self.mouse_shape = self._mouse_stack.pop()
        elif m_number == M_OFF:
            self.mouse_hidden += 1
        elif m_number == M_ON:
            self.mouse_hidden = max(0, self.mouse_hidden - 1)
        else:
            self.mouse_shape = m_number
        return 1

    def graf_mkstate(self) -> tuple[int, int, int, int]:
        return (self.mouse_x, self.mouse_y, self.mouse_buttons, self.key_state)

    # --- 7. Scrap Library (scrp_*) ---
    @staticmethod
    def _norm_fmt(fmt: str) -> str:
        if not isinstance(fmt, str):
            raise AESError("Scrap format must be a string")
        raw = fmt.strip()
        if not raw or "\x00" in raw or "/" in raw or "\\" in raw or ".." in raw:
            raise AESError(f"Invalid scrap format: {fmt!r}")
        ext = raw[1:] if raw.startswith(".") else raw
        if not ext or not all(ch.isalnum() or ch in ("_", "-") for ch in ext):
            raise AESError(f"Invalid scrap format: {fmt!r}")
        return "." + ext.upper()

    def scrp_write(self, fmt_or_path: str, data: bytes | str | None = None) -> int:
        if data is None:
            # Classic AES: set scrap directory path
            self.scrap_dir = Path(fmt_or_path)
            return 1
        fmt = self._norm_fmt(fmt_or_path)
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        self.scrap_store[fmt] = raw
        if self.scrap_dir is not None:
            self.scrap_dir.mkdir(parents=True, exist_ok=True)
            (self.scrap_dir / f"SCRAP{fmt}").write_bytes(raw)
        return self._scrap_mask()

    def scrp_read(self, fmt: str | None = None) -> bytes | dict[str, bytes] | str:
        if fmt is None:
            if self.scrap_dir is not None:
                return str(self.scrap_dir)
            return dict(self.scrap_store)
        key = self._norm_fmt(fmt)
        if key in self.scrap_store:
            return self.scrap_store[key]
        if self.scrap_dir is not None:
            p = self.scrap_dir / f"SCRAP{key}"
            if p.exists():
                raw = p.read_bytes()
                self.scrap_store[key] = raw
                return raw
        return b""

    def scrp_clear(self) -> int:
        self.scrap_store.clear()
        return 1

    def _scrap_mask(self) -> int:
        mask = 0
        for ext in self.scrap_store:
            if ext == ".CSV":
                mask |= SCRAP_CSV
            elif ext == ".TXT":
                mask |= SCRAP_TXT
            elif ext == ".GEM":
                mask |= SCRAP_GEM
            elif ext == ".IMG":
                mask |= SCRAP_IMG
            elif ext == ".DCA":
                mask |= SCRAP_DCA
            else:
                mask |= SCRAP_USR
        return mask

    # --- 8. File Selector Library (fsel_*) ---
    def fsel_input(self, path: str, filename: str) -> tuple[int, str, str]:
        return (1, path, filename)

    def fsel_exinput(
        self, path: str, filename: str, label: str = ""
    ) -> tuple[int, str, str]:
        return (1, path, filename)

    # --- 9. Window Library (wind_*) ---
    def wind_calc(self, w_type: int, kind: int, in_rect: GRECT) -> GRECT:
        top_off = self.BORDER_PX
        bot_off = self.BORDER_PX
        left_off = self.BORDER_PX
        right_off = self.BORDER_PX
        if kind & (NAME | CLOSER | FULLER | MOVER):
            top_off += self.TITLE_BAR_H
        if kind & INFO:
            top_off += self.INFO_BAR_H
        if kind & (UPARROW | DNARROW | VSLIDE):
            right_off += self.SCROLL_W
        if kind & (LFARROW | RTARROW | HSLIDE):
            bot_off += self.SCROLL_W

        if w_type == WC_WORK:
            return GRECT(
                in_rect.x + left_off,
                in_rect.y + top_off,
                max(0, in_rect.w - left_off - right_off),
                max(0, in_rect.h - top_off - bot_off),
            )
        return GRECT(
            in_rect.x - left_off,
            in_rect.y - top_off,
            in_rect.w + left_off + right_off,
            in_rect.h + top_off + bot_off,
        )

    def wind_create(self, kind: int, max_rect: GRECT) -> int:
        if len(self.windows) >= self.max_windows:
            return -1
        h = self._next_wind_handle
        self._next_wind_handle += 1
        self.windows[h] = AESWindow(
            handle=h,
            kind=kind,
            max_rect=rc_copy(max_rect),
            full_rect=rc_copy(max_rect),
            owner_ap_id=max(0, self.active_ap_id),
        )
        return h

    def _queue_window_msg(self, win: AESWindow, msg_type: int, rect: GRECT | None = None) -> None:
        app = self.apps.get(win.owner_ap_id) or self._active_app()
        if app is None:
            return
        r = rect if rect is not None else win.curr_rect
        app.msg_queue.append(
            self.pack_message(msg_type, 0, win.handle, r.x, r.y, r.w, r.h)
        )

    def wind_open(self, handle: int, rect: GRECT) -> int:
        win = self.windows.get(handle)
        if win is None:
            return 0
        win.curr_rect = rc_copy(rect)
        win.prev_rect = rc_copy(rect)
        win.is_open = True
        if handle in self.z_order:
            self.z_order.remove(handle)
        self.z_order.append(handle)
        self._queue_window_msg(win, WM_REDRAW, win.curr_rect)
        return 1

    def wind_close(self, handle: int) -> int:
        win = self.windows.get(handle)
        if win is None or not win.is_open:
            return 0
        win.is_open = False
        if handle in self.z_order:
            self.z_order.remove(handle)
        return 1

    def wind_delete(self, handle: int) -> int:
        win = self.windows.pop(handle, None)
        if win is None:
            return 0
        if handle in self.z_order:
            self.z_order.remove(handle)
        return 1

    def wind_find(self, mx: int, my: int) -> int:
        for h in reversed(self.z_order):
            win = self.windows.get(h)
            if win and win.is_open and rc_inside(mx, my, win.curr_rect):
                return h
        return 0

    def wind_update(self, mode: int) -> int:
        if mode == BEG_UPDATE:
            self.update_lock_depth += 1
        elif mode == END_UPDATE:
            self.update_lock_depth = max(0, self.update_lock_depth - 1)
        elif mode == BEG_MCTRL:
            self.mctrl_lock_depth += 1
        elif mode == END_MCTRL:
            self.mctrl_lock_depth = max(0, self.mctrl_lock_depth - 1)
        elif mode == BEG_EMERG:
            self.emerg_lock_depth += 1
        elif mode == END_EMERG:
            self.emerg_lock_depth = max(0, self.emerg_lock_depth - 1)
        return 1

    def _compute_visible_rects(self, handle: int) -> list[GRECT]:
        win = self.windows.get(handle)
        if win is None or not win.is_open or handle not in self.z_order:
            return []
        work = self.wind_calc(WC_WORK, win.kind, win.curr_rect)
        ok, clipped = rc_intersect(self.screen_rect, work)
        if not ok:
            return []
        rects = [clipped]
        idx = self.z_order.index(handle)
        for above_h in self.z_order[idx + 1 :]:
            above = self.windows.get(above_h)
            if above is None or not above.is_open:
                continue
            next_rects: list[GRECT] = []
            for r in rects:
                next_rects.extend(subtract_rect(r, above.curr_rect))
            rects = next_rects
            if not rects:
                break
        return rects

    def wind_set(self, handle: int, field: int, *vals: Any) -> int:
        if field == WF_NEWDESK:
            self.desktop_tree = vals[0] if vals else None
            return 1
        win = self.windows.get(handle)
        if win is None:
            return 0
        if field == WF_NAME:
            win.title = str(vals[0]) if vals else ""
        elif field == WF_INFO:
            win.info = str(vals[0]) if vals else ""
        elif field in (WF_CURRXYWH, WF_CXYWH):
            if len(vals) == 1 and isinstance(vals[0], GRECT):
                new_r = rc_copy(vals[0])
            else:
                new_r = GRECT(int(vals[0]), int(vals[1]), int(vals[2]), int(vals[3]))
            win.prev_rect = rc_copy(win.curr_rect)
            win.curr_rect = new_r
            self._queue_window_msg(win, WM_REDRAW, win.curr_rect)
        elif field == WF_TOP:
            if win.is_open:
                if handle in self.z_order:
                    self.z_order.remove(handle)
                self.z_order.append(handle)
                self._queue_window_msg(win, WM_TOPPED, win.curr_rect)
        elif field == WF_HSLIDE:
            win.hslide = max(0, min(1000, int(vals[0])))
        elif field == WF_VSLIDE:
            win.vslide = max(0, min(1000, int(vals[0])))
        elif field == WF_HSLSIZE:
            win.hslsize = max(-1, min(1000, int(vals[0])))
        elif field == WF_VSLSIZE:
            win.vslsize = max(-1, min(1000, int(vals[0])))
        return 1

    def wind_get(self, handle: int, field: int) -> Any:
        if field == WF_TOP:
            top_h = self.z_order[-1] if self.z_order else 0
            return (top_h,)
        win = self.windows.get(handle)
        if win is None:
            return GRECT(0, 0, 0, 0) if field in (WF_FIRSTXYWH, WF_NEXTXYWH, WF_WORKXYWH, WF_CURRXYWH, WF_PREVXYWH, WF_FULLXYWH) else (0,)
        if field == WF_KIND:
            return win.kind
        if field == WF_NAME:
            return win.title
        if field == WF_INFO:
            return win.info
        if field in (WF_CURRXYWH, WF_CXYWH):
            return rc_copy(win.curr_rect)
        if field in (WF_WORKXYWH, WF_WXYWH):
            return self.wind_calc(WC_WORK, win.kind, win.curr_rect)
        if field == WF_PREVXYWH:
            return rc_copy(win.prev_rect)
        if field == WF_FULLXYWH:
            return rc_copy(win.full_rect)
        if field == WF_HSLIDE:
            return win.hslide
        if field == WF_VSLIDE:
            return win.vslide
        if field == WF_HSLSIZE:
            return win.hslsize
        if field == WF_VSLSIZE:
            return win.vslsize
        if field == WF_FIRSTXYWH:
            win.clip_rects = self._compute_visible_rects(handle)
            win.clip_cursor = 1
            return rc_copy(win.clip_rects[0]) if win.clip_rects else GRECT(0, 0, 0, 0)
        if field == WF_NEXTXYWH:
            if win.clip_cursor < len(win.clip_rects):
                rect = rc_copy(win.clip_rects[win.clip_cursor])
                win.clip_cursor += 1
                return rect
            return GRECT(0, 0, 0, 0)
        return 0

    # --- 10. Resource Library (rsrc_*) ---
    def rsrc_load(self, rsc_source: Any) -> int:
        from .rcs import RCSDocument, RCSError

        try:
            if isinstance(rsc_source, RCSDocument):
                doc = rsc_source
            elif isinstance(rsc_source, (bytes, bytearray)):
                doc = RCSDocument.parse_rsc(bytes(rsc_source))
            elif isinstance(rsc_source, (str, Path)):
                p = Path(rsc_source)
                if not p.is_file():
                    return 0
                doc = RCSDocument.parse_rsc(p.read_bytes())
            else:
                return 0
        except (RCSError, ValueError, OSError, struct.error, TypeError):
            return 0
        self.resource_doc = doc
        self.resource_trees = [t.objects for t in doc.trees]
        self.resource_strings = list(doc.free_strings)
        self.resource_images = list(doc.free_images)
        self.resource_tedinfos = [
            o.ob_spec
            for t in doc.trees
            for o in t.objects
            if isinstance(o.ob_spec, TEDINFO)
        ]
        self.resource_iconblks = [
            o.ob_spec
            for t in doc.trees
            for o in t.objects
            if isinstance(o.ob_spec, ICONBLK)
        ]
        self.resource_bitblks = [
            o.ob_spec
            for t in doc.trees
            for o in t.objects
            if isinstance(o.ob_spec, BITBLK)
        ] + list(doc.free_images)
        return 1

    def rsrc_free(self) -> int:
        self.resource_doc = None
        self.resource_trees.clear()
        self.resource_strings.clear()
        self.resource_images.clear()
        self.resource_tedinfos.clear()
        self.resource_iconblks.clear()
        self.resource_bitblks.clear()
        return 1

    def rsrc_gaddr(self, rtype: int, idx: int) -> Any:
        if rtype == R_TREE and 0 <= idx < len(self.resource_trees):
            return self.resource_trees[idx]
        if rtype in (R_STRING, R_FRSTR) and 0 <= idx < len(self.resource_strings):
            return self.resource_strings[idx]
        if rtype == R_FRIMG and 0 <= idx < len(self.resource_images):
            return self.resource_images[idx]
        if rtype == R_TEDINFO and 0 <= idx < len(self.resource_tedinfos):
            return self.resource_tedinfos[idx]
        if rtype == R_ICONBLK and 0 <= idx < len(self.resource_iconblks):
            return self.resource_iconblks[idx]
        if rtype == R_BITBLK and 0 <= idx < len(self.resource_bitblks):
            return self.resource_bitblks[idx]
        if rtype in (R_IMAGEDATA, R_BIPDATA) and 0 <= idx < len(self.resource_bitblks):
            return self.resource_bitblks[idx].bi_pdata
        return None

    def rsrc_saddr(self, rtype: int, idx: int, val: Any) -> int:
        if rtype == R_TREE and 0 <= idx < len(self.resource_trees):
            self.resource_trees[idx] = val
            return 1
        if rtype in (R_STRING, R_FRSTR) and 0 <= idx < len(self.resource_strings):
            self.resource_strings[idx] = val
            return 1
        if rtype == R_FRIMG and 0 <= idx < len(self.resource_images):
            self.resource_images[idx] = val
            return 1
        if rtype == R_TEDINFO and 0 <= idx < len(self.resource_tedinfos):
            self.resource_tedinfos[idx] = val
            return 1
        if rtype == R_ICONBLK and 0 <= idx < len(self.resource_iconblks):
            self.resource_iconblks[idx] = val
            return 1
        if rtype == R_BITBLK and 0 <= idx < len(self.resource_bitblks):
            self.resource_bitblks[idx] = val
            return 1
        return 0

    def rsrc_obfix(self, tree: list[OBJECT], obj_idx: int) -> int:
        if not (0 <= obj_idx < len(tree)):
            return 0

        def fix_dim(packed: int, cell: int) -> int:
            char_pos = packed & 0xFF
            pix_off = (packed >> 8) & 0xFF
            if pix_off >= 128:
                pix_off -= 256
            return char_pos * cell + pix_off

        obj = tree[obj_idx]
        obj.ob_x = fix_dim(obj.ob_x, self.wchar)
        obj.ob_y = fix_dim(obj.ob_y, self.hchar)
        obj.ob_width = fix_dim(obj.ob_width, self.wchar)
        obj.ob_height = fix_dim(obj.ob_height, self.hchar)
        return 1

    # --- 11. Shell Library (shel_*) ---
    def shel_read(self) -> tuple[str, str]:
        return (self.shel_cmd, self.shel_tail)

    def shel_write(
        self, doex: int, isgr: int, iscr: int, cmd: str, tail: str = ""
    ) -> int:
        self.shel_cmd = cmd
        self.shel_tail = tail
        return 1

    def shel_get(self, length: int = 1024) -> bytes:
        return self.shel_buffer[:length]

    def shel_put(self, buf: bytes) -> int:
        self.shel_buffer = bytes(buf)
        return 1

    def shel_find(self, fname: str) -> str:
        p = Path(fname)
        return str(p) if p.exists() else ""

    def shel_envrn(self, var: str) -> str | None:
        key = var.rstrip("=").upper()
        return self.shel_env.get(key) or os.environ.get(key)

    # --- 12. Extended Graphics Library (xgrf_*) ---
    def xgrf_stepcalc(
        self,
        orgw: int,
        orgh: int,
        xc: int,
        yc: int,
        w: int,
        h: int,
    ) -> tuple[int, int, int, int, int]:
        steps = 8
        return (xc, yc, steps, max(1, (w - orgw) // steps), max(1, (h - orgh) // steps))

    def xgrf_2box(
        self,
        xc: int,
        yc: int,
        w: int,
        h: int,
        corners: int,
        cnt: int,
        xstep: int,
        ystep: int,
        doubled: int = 0,
    ) -> int:
        return 1
