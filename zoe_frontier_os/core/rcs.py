"""GEM Resource Construction Set (RCS): MENU, DIALOG, PANEL, ALERT, FREE tree
builder, parent-child containment & LASTOB invariant management, Atari ST 30-char
and DOS 40-char alert guards, and .RSC / .RSH / .DEF / .DFN compiler & parser.

Pure Python stdlib only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import struct
from typing import Any

from .aes import (
    BITBLK,
    G_BOX,
    G_BOXCHAR,
    G_BOXTEXT,
    G_BUTTON,
    G_FBOXTEXT,
    G_FTEXT,
    G_IBOX,
    G_ICON,
    G_IMAGE,
    G_PROGDEF,
    G_STRING,
    G_TEXT,
    G_TITLE,
    ICONBLK,
    LASTOB,
    NONE,
    NORMAL,
    OBJECT,
    TEDINFO,
)


class RCSError(RuntimeError):
    """Error raised by GEM Resource Construction Set."""


TREE_MENU = 0
TREE_DIALOG = 1
TREE_PANEL = 2
TREE_ALERT = 3
TREE_FREE = 4

RCS_MAX_BYTES = 65536
RSHDR_FMT = "<18H"        # 36 bytes
OBJECT_FMT = "<hhhHHHihhhh"  # 24 bytes
TEDINFO_FMT = "<IIIhhhHhhhh"  # 28 bytes
ICONBLK_FMT = "<IIIH10h"      # 34 bytes
BITBLK_FMT = "<I5h"           # 14 bytes


@dataclass
class RCSTree:
    name: str
    kind: int = TREE_DIALOG
    objects: list[OBJECT] = field(default_factory=list)
    symbols: dict[int, str] = field(default_factory=dict)
    alerts: dict[str, str] = field(default_factory=dict)


class RCSDocument:
    """Interactive & programmatic GEM Resource Construction Set document."""

    def __init__(self) -> None:
        self.trees: list[RCSTree] = []
        self.free_strings: list[str] = []
        self.free_images: list[BITBLK] = []
        self.free_symbols: dict[int, str] = {}
        self.containment_warnings: list[str] = []
        self.alert_warnings: list[str] = []

    def _resolve_tree(self, tree_ref: int | str) -> tuple[int, RCSTree]:
        if isinstance(tree_ref, int):
            if 0 <= tree_ref < len(self.trees):
                return tree_ref, self.trees[tree_ref]
            raise RCSError(f"Invalid tree index {tree_ref}")
        for idx, t in enumerate(self.trees):
            if t.name == tree_ref:
                return idx, t
        raise RCSError(f"Unknown RCS tree {tree_ref!r}")

    def _all_symbols_upper(self) -> set[str]:
        syms: set[str] = set()
        for t in self.trees:
            if t.name:
                syms.add(t.name.strip().upper())
            for s in t.symbols.values():
                if s:
                    syms.add(s.strip().upper())
        for s in self.free_symbols.values():
            if s:
                syms.add(s.strip().upper())
        return syms

    def _require_unique_symbol(self, symbol: str) -> None:
        norm = symbol.strip().upper()
        if not norm:
            return
        if norm in self._all_symbols_upper():
            raise RCSError(f"Duplicate RCS symbol {symbol!r}")

    def add_tree(
        self,
        name: str,
        kind: int = TREE_DIALOG,
        width: int = 320,
        height: int = 200,
    ) -> int:
        if kind not in (TREE_MENU, TREE_DIALOG, TREE_PANEL, TREE_ALERT, TREE_FREE):
            raise RCSError(f"Invalid RCS tree kind {kind!r}")
        self._require_unique_symbol(name)
        root = OBJECT(
            ob_next=-1,
            ob_head=-1,
            ob_tail=-1,
            ob_type=G_BOX,
            ob_flags=LASTOB,
            ob_state=NORMAL,
            ob_spec=0x00FF1100,
            ob_x=0,
            ob_y=0,
            ob_width=width,
            ob_height=height,
        )
        tree = RCSTree(name=name, kind=kind, objects=[root], symbols={0: name})
        self.trees.append(tree)
        return len(self.trees) - 1

    def add_object(
        self,
        tree_ref: int | str,
        parent_idx: int,
        obj: OBJECT,
        symbol: str = "",
        strict_containment: bool = False,
    ) -> int:
        _tidx, tree = self._resolve_tree(tree_ref)
        if not (0 <= parent_idx < len(tree.objects)):
            raise RCSError(f"Invalid parent index {parent_idx} in tree {tree.name!r}")
        if symbol:
            self._require_unique_symbol(symbol)

        parent = tree.objects[parent_idx]
        if (
            obj.ob_x < 0
            or obj.ob_y < 0
            or obj.ob_x + obj.ob_width > parent.ob_width
            or obj.ob_y + obj.ob_height > parent.ob_height
        ):
            msg = (
                f"Containment warning in {tree.name!r}: child ({obj.ob_x},{obj.ob_y},"
                f"{obj.ob_width}x{obj.ob_height}) exceeds parent {parent_idx} "
                f"({parent.ob_width}x{parent.ob_height})"
            )
            self.containment_warnings.append(msg)
            if strict_containment:
                raise RCSError(msg)

        new_idx = len(tree.objects)
        # Clear LASTOB from existing objects and set on new final object
        for existing in tree.objects:
            existing.ob_flags &= ~LASTOB
        obj.ob_flags |= LASTOB

        if parent.ob_head == -1:
            parent.ob_head = new_idx
            parent.ob_tail = new_idx
            obj.ob_next = parent_idx
        else:
            old_tail = parent.ob_tail
            tree.objects[old_tail].ob_next = new_idx
            parent.ob_tail = new_idx
            obj.ob_next = parent_idx

        tree.objects.append(obj)
        if symbol:
            tree.symbols[new_idx] = symbol
        return new_idx

    def sort_hierarchy(self, tree_ref: int | str) -> None:
        """Sort children of each parent node top-to-bottom, left-to-right."""
        _tidx, tree = self._resolve_tree(tree_ref)
        for p_idx, p in enumerate(tree.objects):
            if p.ob_head == -1:
                continue
            children: list[int] = []
            cur = p.ob_head
            guard = 0
            while cur != -1 and cur != p_idx and guard < len(tree.objects):
                children.append(cur)
                cur = tree.objects[cur].ob_next
                guard += 1
            if len(children) <= 1:
                continue
            children.sort(key=lambda i: (tree.objects[i].ob_y, tree.objects[i].ob_x))
            p.ob_head = children[0]
            p.ob_tail = children[-1]
            for pos, cid in enumerate(children):
                tree.objects[cid].ob_next = (
                    children[pos + 1] if pos + 1 < len(children) else p_idx
                )

    def add_alert(
        self,
        name: str,
        icon: int,
        lines: list[str],
        buttons: list[str],
        default_btn: int = 1,
    ) -> tuple[str, list[str]]:
        """Build & validate a GEM [icon][l1|l2][b1|b2] alert string."""
        self._require_unique_symbol(name)
        if icon not in (0, 1, 2, 3):
            raise RCSError(f"Invalid alert icon {icon} (expected 0..3)")
        if not (1 <= len(lines) <= 5):
            raise RCSError(f"Alert {name!r} must have 1..5 lines (got {len(lines)})")
        if not (1 <= len(buttons) <= 3):
            raise RCSError(f"Alert {name!r} must have 1..3 buttons (got {len(buttons)})")
        if sum(len(l) for l in lines) > 200:
            raise RCSError(f"Alert {name!r} exceeds 200 total characters")

        warnings: list[str] = []
        for idx, line in enumerate(lines, start=1):
            if len(line) > 40:
                raise RCSError(
                    f"Alert {name!r} line {idx} exceeds 40-char DOS limit ({len(line)} chars)"
                )
            if len(line) > 30:
                w = (
                    f"Alert {name!r} line {idx} ({len(line)} chars) exceeds "
                    f"Atari ST 30-char width limit"
                )
                warnings.append(w)
                self.alert_warnings.append(w)

        for idx, btn in enumerate(buttons, start=1):
            if len(btn) > 20:
                raise RCSError(
                    f"Alert {name!r} button {idx} exceeds 20-char limit ({len(btn)} chars)"
                )

        alert_str = f"[{icon}][{'|'.join(lines)}][{'|'.join(buttons)}]"
        idx = len(self.free_strings)
        self.free_strings.append(alert_str)
        self.free_symbols[idx] = name
        return alert_str, warnings

    def add_free_string(self, symbol: str, text: str) -> int:
        self._require_unique_symbol(symbol)
        idx = len(self.free_strings)
        self.free_strings.append(text)
        self.free_symbols[idx] = symbol
        return idx

    def merge(self, other: "RCSDocument") -> None:
        """Resource chaining: merge another RCSDocument into this document."""
        existing_syms = self._all_symbols_upper()
        for t in other.trees:
            if t.name and t.name.strip().upper() in existing_syms:
                raise RCSError(f"Duplicate RCS symbol {t.name!r} during merge")
            for s in t.symbols.values():
                if s and s.strip().upper() in existing_syms:
                    raise RCSError(f"Duplicate RCS symbol {s!r} during merge")
        for s in other.free_symbols.values():
            if s and s.strip().upper() in existing_syms:
                raise RCSError(f"Duplicate RCS symbol {s!r} during merge")
        for t in other.trees:
            copied_objs = [
                OBJECT(
                    ob_next=o.ob_next,
                    ob_head=o.ob_head,
                    ob_tail=o.ob_tail,
                    ob_type=o.ob_type,
                    ob_flags=o.ob_flags,
                    ob_state=o.ob_state,
                    ob_spec=o.ob_spec,
                    ob_x=o.ob_x,
                    ob_y=o.ob_y,
                    ob_width=o.ob_width,
                    ob_height=o.ob_height,
                )
                for o in t.objects
            ]
            self.trees.append(
                RCSTree(
                    name=t.name,
                    kind=t.kind,
                    objects=copied_objs,
                    symbols=dict(t.symbols),
                    alerts=dict(t.alerts),
                )
            )
        base_str = len(self.free_strings)
        for i, s in enumerate(other.free_strings):
            self.free_strings.append(s)
            if i in other.free_symbols:
                self.free_symbols[base_str + i] = other.free_symbols[i]
        self.free_images.extend(other.free_images)

    # --- Binary .RSC Compiler & Parser ---
    def compile_rsc(self) -> bytes:
        """Compile trees & free items into exact GEM .RSC binary with 36-byte RSHDR."""
        if not self.trees and not self.free_strings and not self.free_images:
            raise RCSError("Cannot compile empty RCSDocument (no trees, free strings, or free images)")
        string_pool = bytearray()
        string_offsets: dict[int, int] = {}

        def add_str(s: str) -> int:
            raw = s.encode("latin-1", errors="replace") + b"\x00"
            off = 36 + len(string_pool)
            string_pool.extend(raw)
            return off

        # Ensure LASTOB on final object of each tree
        for t in self.trees:
            if t.objects:
                for o in t.objects[:-1]:
                    o.ob_flags &= ~LASTOB
                t.objects[-1].ob_flags |= LASTOB

        # Collect strings, image data, tedinfo, iconblk, bitblk
        tedinfos: list[TEDINFO] = []
        iconblks: list[ICONBLK] = []
        bitblks: list[BITBLK] = []
        obj_spec_refs: dict[tuple[int, int], tuple[str, int]] = {}

        for tidx, t in enumerate(self.trees):
            for oidx, o in enumerate(t.objects):
                otype = o.ob_type & 0xFF
                spec = o.ob_spec
                if isinstance(spec, TEDINFO):
                    idx = len(tedinfos)
                    tedinfos.append(spec)
                    obj_spec_refs[(tidx, oidx)] = ("ted", idx)
                elif isinstance(spec, ICONBLK):
                    idx = len(iconblks)
                    iconblks.append(spec)
                    obj_spec_refs[(tidx, oidx)] = ("icon", idx)
                elif isinstance(spec, BITBLK):
                    idx = len(bitblks)
                    bitblks.append(spec)
                    obj_spec_refs[(tidx, oidx)] = ("bit", idx)
                elif isinstance(spec, str) or otype in (G_BUTTON, G_STRING, G_TITLE):
                    str_off = add_str(str(spec) if spec is not None else "")
                    obj_spec_refs[(tidx, oidx)] = ("str", str_off)
                else:
                    obj_spec_refs[(tidx, oidx)] = ("int", int(spec) if isinstance(spec, int) else 0)

        # Free strings
        frstr_str_offsets = [add_str(s) for s in self.free_strings]
        # Free images
        frimg_bit_indices: list[int] = []
        for bb in self.free_images:
            frimg_bit_indices.append(len(bitblks))
            bitblks.append(bb)

        # Reserve strings inside TEDINFO & ICONBLK
        ted_str_offsets: list[tuple[int, int, int]] = []
        for ted in tedinfos:
            ted_str_offsets.append(
                (add_str(ted.te_ptext), add_str(ted.te_ptmplt), add_str(ted.te_pvalid))
            )
        icon_text_offsets: list[int] = []
        for ib in iconblks:
            icon_text_offsets.append(add_str(ib.ib_ptext))

        # Word-align after string pool
        if len(string_pool) & 1:
            string_pool.append(0)

        rsh_string = 36
        rsh_imdata = rsh_string + len(string_pool)
        imdata_pool = bytearray()
        icon_img_offsets: list[tuple[int, int]] = []
        for ib in iconblks:
            m_off = rsh_imdata + len(imdata_pool)
            imdata_pool.extend(ib.ib_pmask)
            if len(imdata_pool) & 1:
                imdata_pool.append(0)
            d_off = rsh_imdata + len(imdata_pool)
            imdata_pool.extend(ib.ib_pdata)
            if len(imdata_pool) & 1:
                imdata_pool.append(0)
            icon_img_offsets.append((m_off, d_off))

        bit_img_offsets: list[int] = []
        for bb in bitblks:
            b_off = rsh_imdata + len(imdata_pool)
            imdata_pool.extend(bb.bi_pdata)
            if len(imdata_pool) & 1:
                imdata_pool.append(0)
            bit_img_offsets.append(b_off)

        rsh_frstr = rsh_imdata + len(imdata_pool)
        frstr_bytes = b"".join(struct.pack("<I", off) for off in frstr_str_offsets)

        rsh_bitblk = rsh_frstr + len(frstr_bytes)
        bitblk_bytes = bytearray()
        for i, bb in enumerate(bitblks):
            bitblk_bytes.extend(
                struct.pack(
                    BITBLK_FMT,
                    bit_img_offsets[i],
                    bb.bi_wb,
                    bb.bi_hl,
                    bb.bi_x,
                    bb.bi_y,
                    bb.bi_color,
                )
            )

        rsh_frimg = rsh_bitblk + len(bitblk_bytes)
        frimg_bytes = b"".join(
            struct.pack("<I", rsh_bitblk + idx * 14) for idx in frimg_bit_indices
        )

        rsh_tedinfo = rsh_frimg + len(frimg_bytes)
        ted_bytes = bytearray()
        for i, ted in enumerate(tedinfos):
            p_off, t_off, v_off = ted_str_offsets[i]
            ted_bytes.extend(
                struct.pack(
                    TEDINFO_FMT,
                    p_off,
                    t_off,
                    v_off,
                    ted.te_font,
                    ted.te_fontid,
                    ted.te_just,
                    ted.te_color & 0xFFFF,
                    ted.te_fontsize,
                    ted.te_thickness,
                    ted.te_txtlen,
                    ted.te_tmplen,
                )
            )

        rsh_iconblk = rsh_tedinfo + len(ted_bytes)
        icon_bytes = bytearray()
        for i, ib in enumerate(iconblks):
            m_off, d_off = icon_img_offsets[i]
            t_off = icon_text_offsets[i]
            icon_bytes.extend(
                struct.pack(
                    ICONBLK_FMT,
                    m_off,
                    d_off,
                    t_off,
                    ib.ib_char & 0xFFFF,
                    ib.ib_xchar,
                    ib.ib_ychar,
                    ib.ib_xicon,
                    ib.ib_yicon,
                    ib.ib_wicon,
                    ib.ib_hicon,
                    ib.ib_xtext,
                    ib.ib_ytext,
                    ib.ib_wtext,
                    ib.ib_htext,
                )
            )

        rsh_object = rsh_iconblk + len(icon_bytes)
        obj_bytes = bytearray()
        tree_offsets: list[int] = []
        total_obs = 0
        for tidx, t in enumerate(self.trees):
            tree_offsets.append(rsh_object + len(obj_bytes))
            for oidx, o in enumerate(t.objects):
                kind, ref = obj_spec_refs[(tidx, oidx)]
                if kind == "ted":
                    spec_val = rsh_tedinfo + ref * 28
                elif kind == "icon":
                    spec_val = rsh_iconblk + ref * 34
                elif kind == "bit":
                    spec_val = rsh_bitblk + ref * 14
                else:
                    spec_val = ref & 0xFFFFFFFF
                obj_bytes.extend(
                    struct.pack(
                        OBJECT_FMT,
                        o.ob_next,
                        o.ob_head,
                        o.ob_tail,
                        o.ob_type & 0xFFFF,
                        o.ob_flags & 0xFFFF,
                        o.ob_state & 0xFFFF,
                        spec_val,
                        o.ob_x,
                        o.ob_y,
                        o.ob_width,
                        o.ob_height,
                    )
                )
                total_obs += 1

        rsh_trindex = rsh_object + len(obj_bytes)
        trindex_bytes = b"".join(struct.pack("<I", off) for off in tree_offsets)
        rssize = rsh_trindex + len(trindex_bytes)
        if rssize > RCS_MAX_BYTES:
            raise RCSError(f".RSC size {rssize} exceeds 64 KB GEM limit ({RCS_MAX_BYTES} bytes)")

        rshdr = struct.pack(
            RSHDR_FMT,
            1,  # rsh_vrsn
            rsh_object,
            rsh_tedinfo,
            rsh_iconblk,
            rsh_bitblk,
            rsh_frstr,
            rsh_string,
            rsh_imdata,
            rsh_frimg,
            rsh_trindex,
            total_obs,
            len(self.trees),
            len(tedinfos),
            len(iconblks),
            len(bitblks),
            len(self.free_strings),
            len(self.free_images),
            rssize,
        )
        return (
            rshdr
            + bytes(string_pool)
            + bytes(imdata_pool)
            + frstr_bytes
            + bytes(bitblk_bytes)
            + frimg_bytes
            + bytes(ted_bytes)
            + bytes(icon_bytes)
            + bytes(obj_bytes)
            + trindex_bytes
        )

    @classmethod
    def parse_rsc(cls, data: bytes) -> "RCSDocument":
        if len(data) < 36:
            raise RCSError("Truncated .RSC header (< 36 bytes)")
        hdr = struct.unpack_from(RSHDR_FMT, data, 0)
        (
            _vrsn,
            rsh_object,
            rsh_tedinfo,
            rsh_iconblk,
            rsh_bitblk,
            rsh_frstr,
            _rsh_string,
            _rsh_imdata,
            rsh_frimg,
            rsh_trindex,
            rsh_nobs,
            rsh_ntree,
            rsh_nted,
            rsh_nib,
            rsh_nbb,
            rsh_nstring,
            rsh_nimages,
            rsh_rssize,
        ) = hdr
        if rsh_rssize != len(data):
            raise RCSError(f".RSC rsh_rssize={rsh_rssize} != len(data)={len(data)}")

        def _check_table(name: str, off: int, count: int, item_size: int) -> None:
            if count > 0 and (off < 36 or off + count * item_size > rsh_rssize):
                raise RCSError(
                    f".RSC table {name} out of bounds (off={off}, count={count}, size={rsh_rssize})"
                )

        _check_table("frstr", rsh_frstr, rsh_nstring, 4)
        _check_table("bitblk", rsh_bitblk, rsh_nbb, 14)
        _check_table("frimg", rsh_frimg, rsh_nimages, 4)
        _check_table("tedinfo", rsh_tedinfo, rsh_nted, 28)
        _check_table("iconblk", rsh_iconblk, rsh_nib, 34)
        _check_table("object", rsh_object, rsh_nobs, 24)
        _check_table("trindex", rsh_trindex, rsh_ntree, 4)
        if rsh_ntree > 0:
            if rsh_object < 36 or rsh_object > rsh_rssize:
                raise RCSError(
                    f".RSC object offset out of bounds (rsh_object={rsh_object}, size={rsh_rssize})"
                )
            if rsh_nobs == 0:
                raise RCSError(".RSC has trees (rsh_ntree > 0) with zero objects (rsh_nobs == 0)")

        def read_cstr(off: int) -> str:
            if off <= 0 or off >= len(data):
                return ""
            end = data.find(b"\x00", off)
            if end == -1:
                end = len(data)
            return data[off:end].decode("latin-1", errors="replace")

        doc = cls()
        # Parse free strings
        for i in range(rsh_nstring):
            str_off = struct.unpack_from("<I", data, rsh_frstr + i * 4)[0]
            doc.free_strings.append(read_cstr(str_off))

        # Parse BITBLKs
        bitblks_by_off: dict[int, BITBLK] = {}
        for i in range(rsh_nbb):
            off = rsh_bitblk + i * 14
            b_pdata, wb, hl, bx, by, col = struct.unpack_from(BITBLK_FMT, data, off)
            img = data[b_pdata : b_pdata + wb * hl] if 0 < b_pdata < len(data) else b""
            bitblks_by_off[off] = BITBLK(img, wb, hl, bx, by, col)

        for i in range(rsh_nimages):
            bb_off = struct.unpack_from("<I", data, rsh_frimg + i * 4)[0]
            if bb_off in bitblks_by_off:
                doc.free_images.append(bitblks_by_off[bb_off])

        # Parse TEDINFOs
        teds_by_off: dict[int, TEDINFO] = {}
        for i in range(rsh_nted):
            off = rsh_tedinfo + i * 28
            p_o, t_o, v_o, font, fid, just, col, fsz, thick, tlen, mlen = struct.unpack_from(
                TEDINFO_FMT, data, off
            )
            teds_by_off[off] = TEDINFO(
                te_ptext=read_cstr(p_o),
                te_ptmplt=read_cstr(t_o),
                te_pvalid=read_cstr(v_o),
                te_font=font,
                te_fontid=fid,
                te_just=just,
                te_color=col,
                te_fontsize=fsz,
                te_thickness=thick,
                te_txtlen=tlen,
                te_tmplen=mlen,
            )

        # Parse ICONBLKs
        icons_by_off: dict[int, ICONBLK] = {}
        for i in range(rsh_nib):
            off = rsh_iconblk + i * 34
            m_o, d_o, t_o, ichar, xc, yc, xi, yi, wi, hi, xt, yt, wt, ht = struct.unpack_from(
                ICONBLK_FMT, data, off
            )
            nbytes = ((wi + 7) // 8) * hi
            icons_by_off[off] = ICONBLK(
                ib_pmask=data[m_o : m_o + nbytes] if 0 < m_o < len(data) else b"",
                ib_pdata=data[d_o : d_o + nbytes] if 0 < d_o < len(data) else b"",
                ib_ptext=read_cstr(t_o),
                ib_char=ichar,
                ib_xchar=xc,
                ib_ychar=yc,
                ib_xicon=xi,
                ib_yicon=yi,
                ib_wicon=wi,
                ib_hicon=hi,
                ib_xtext=xt,
                ib_ytext=yt,
                ib_wtext=wt,
                ib_htext=ht,
            )

        # Parse Trees via TRINDEX
        obj_end = rsh_object + rsh_nobs * 24
        tree_offs = [
            struct.unpack_from("<I", data, rsh_trindex + i * 4)[0]
            for i in range(rsh_ntree)
        ]
        for tidx, start_off in enumerate(tree_offs):
            if start_off < rsh_object or start_off > obj_end or (start_off - rsh_object) % 24 != 0:
                raise RCSError(
                    f".RSC tree {tidx} start_off={start_off} out of object table bounds [{rsh_object}, {obj_end}]"
                )
            end_off = (
                tree_offs[tidx + 1]
                if tidx + 1 < len(tree_offs)
                else obj_end
            )
            if end_off < start_off or end_off > obj_end or (end_off - start_off) % 24 != 0:
                raise RCSError(
                    f".RSC tree {tidx} range [{start_off}, {end_off}] out of object table bounds [{rsh_object}, {obj_end}]"
                )
            count = (end_off - start_off) // 24
            objs: list[OBJECT] = []
            for j in range(count):
                off = start_off + j * 24
                nxt, hd, tl, otype, flg, st, spec_raw, ox, oy, ow, oh = struct.unpack_from(
                    OBJECT_FMT, data, off
                )
                base_type = otype & 0xFF
                spec: Any = spec_raw
                if base_type in (G_TEXT, G_BOXTEXT, G_FTEXT, G_FBOXTEXT) and spec_raw in teds_by_off:
                    spec = teds_by_off[spec_raw]
                elif base_type == G_ICON and spec_raw in icons_by_off:
                    spec = icons_by_off[spec_raw]
                elif base_type == G_IMAGE and spec_raw in bitblks_by_off:
                    spec = bitblks_by_off[spec_raw]
                elif base_type in (G_BUTTON, G_STRING, G_TITLE):
                    spec = read_cstr(spec_raw)
                objs.append(OBJECT(nxt, hd, tl, otype, flg, st, spec, ox, oy, ow, oh))
            kind = TREE_MENU if any((o.ob_type & 0xFF) == G_TITLE for o in objs) else TREE_DIALOG
            doc.trees.append(RCSTree(name=f"TREE_{tidx}", kind=kind, objects=objs))

        return doc

    # --- Source & Symbol Exports (.RSH, .DEF/.H, .DFN) ---
    def export_def(self) -> str:
        lines: list[str] = ["/* Generated by Zoe Frontier RCS */"]
        for tidx, t in enumerate(self.trees):
            tname = t.name.upper()
            lines.append(f"#define {tname} {tidx}  /* TREE */")
            for oidx, sym in sorted(t.symbols.items()):
                if oidx == 0 and sym.upper() == tname:
                    continue
                lines.append(f"#define {sym.upper()} {oidx}  /* OBJECT in TREE #{tidx} */")
        for sidx, sym in sorted(self.free_symbols.items()):
            lines.append(f"#define {sym.upper()} {sidx}  /* FREE STRING */")
        return "\n".join(lines) + "\n"

    export_h = export_def

    def export_dfn(self) -> bytes:
        entries: list[tuple[int, int, int, str]] = []
        for tidx, t in enumerate(self.trees):
            stype = 0x0002 if t.kind == TREE_MENU else 0x0003
            entries.append((0, tidx, stype, t.name.upper()))
            for oidx, sym in sorted(t.symbols.items()):
                if oidx == 0 and sym.upper() == t.name.upper():
                    continue
                entries.append((oidx, tidx, 0x0100, sym.upper()))
        for sidx, sym in sorted(self.free_symbols.items()):
            entries.append((sidx, 0, 0x0004, sym.upper()))
        out = bytearray(struct.pack("<H", len(entries)))
        for oidx, tidx, stype, name in entries:
            raw_name = name.encode("ascii", errors="replace")[:10].ljust(10, b"\x00")
            out.extend(struct.pack("<BBH10s", oidx & 0xFF, tidx & 0xFF, stype, raw_name))
        return bytes(out)

    @staticmethod
    def _escape_c_str(s: str) -> str:
        return (
            s.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\n", "\\n")
            .replace("\r", "\\r")
            .replace("\t", "\\t")
        )

    def export_rsh(self, prefix: str = "rs") -> str:
        lines: list[str] = [f"/* GEM RCS C Source ({prefix}) */", self.export_def().rstrip()]
        lines.append(f"char *{prefix}_strings[] = {{")
        for s in self.free_strings:
            esc = self._escape_c_str(s)
            lines.append(f'    "{esc}",')
        lines.append("};")
        lines.append(f"OBJECT {prefix}_object[] = {{")
        for tidx, t in enumerate(self.trees):
            lines.append(f"    /* Tree {tidx}: {t.name} */")
            for o in t.objects:
                spec_repr = (
                    f'(LONG)"{self._escape_c_str(o.ob_spec)}"'
                    if isinstance(o.ob_spec, str)
                    else hex(int(o.ob_spec) if isinstance(o.ob_spec, int) else 0)
                )
                lines.append(
                    f"    {{{o.ob_next}, {o.ob_head}, {o.ob_tail}, {o.ob_type}, "
                    f"0x{o.ob_flags:04X}, 0x{o.ob_state:04X}, {spec_repr}, "
                    f"{o.ob_x}, {o.ob_y}, {o.ob_width}, {o.ob_height}}},"
                )
        lines.append("};")
        lines.append(f"int {prefix}_ntree = {len(self.trees)};")
        return "\n".join(lines) + "\n"
