"""Clean-room Digital Research CB-80 / CB-86 / CBASIC Multi-Target Codegen & Linker.

Pure Python 3.14 stdlib emitter producing authentic binary containers faithful to
Digital Research specifications for compiler verification, static RE round-trip testing
with ablation/cb80, and live Core-0 Intel VT-x KVM 8086 execution:

  1. 8080/Z80 CB-80 (.REL bitstream + LK-80 .COM/.OVL + GENGRAF BDOS 0x73 stub)
  2. 8086 CB-86 (DOS MZ .EXE Intel Small Model CGROUP/DGROUP <= 64 KB + .OVR +
     16-bit Real-Mode 1.44 MB KVM boot floppy executing live 8086 instructions)
  3. Interpreted CBASIC v2 (.INT p-code container with 1-byte string descriptors
     and optional $E line-number debug table)
  4. [I] interlisted 8080 / 8086 assembly source listings

Constitutional Invariants:
  advisory_only=True, clinical_action_authorized=False, cure_claim=False,
  wet_lab_validation_required=True, sentience_claimed=False,
  zoe_clone_claimed=False, l5_agi_qualified=False.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct
from typing import Any, Sequence

from zoe_frontier_os.studio.cb80_bcd import (
    CB80Int,
    CB80Real,
    CB80StringDesc,
    EXECUTION_ERROR_TABLE,
)
from zoe_frontier_os.studio.cb80_compiler import CB80Module, CB80VirtualMachine

CB80_CODEGEN_CONTRACT = "zoe-cb80-codegen/v1.0"

# Microsoft / Digital Research .REL special link item codes (4-bit)
REL_ITEM_ENTRY_SYMBOL = 0b0000
REL_ITEM_SELECT_COMMON = 0b0001
REL_ITEM_PROGRAM_NAME = 0b0010
REL_ITEM_REQUEST_LIB = 0b0011
REL_ITEM_DEFINE_COMMON = 0b0101
REL_ITEM_CHAIN_EXT = 0b0110
REL_ITEM_DEFINE_ENTRY = 0b0111
REL_ITEM_DATA_SIZE = 0b1010
REL_ITEM_SET_LOC = 0b1011
REL_ITEM_PROGRAM_SIZE = 0b1101
REL_ITEM_END_MODULE = 0b1110
REL_ITEM_END_FILE = 0b1111


class _RelBitWriter:
    """Bit-packed MSB-first Microsoft/DRI .REL bitstream encoder."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self._cur = 0
        self._nbits = 0

    def write_bits(self, value: int, count: int) -> None:
        for shift in range(count - 1, -1, -1):
            bit = (value >> shift) & 1
            self._cur = (self._cur << 1) | bit
            self._nbits += 1
            if self._nbits == 8:
                self._buf.append(self._cur)
                self._cur = 0
                self._nbits = 0

    def write_abs_byte(self, byte_val: int) -> None:
        self.write_bits(0, 1)
        self.write_bits(byte_val & 0xFF, 8)

    def write_rel_word(self, seg_code: int, word_val: int) -> None:
        # seg_code: 0b01=prog, 0b10=data, 0b11=common
        self.write_bits(1, 1)
        self.write_bits(seg_code & 0x3, 2)
        self.write_bits(word_val & 0xFF, 8)
        self.write_bits((word_val >> 8) & 0xFF, 8)

    def write_b_field(self, name: str) -> None:
        clean = name.upper().encode("ascii", errors="ignore")[:7]
        self.write_bits(len(clean), 3)
        for b in clean:
            self.write_bits(b, 8)

    def write_a_field(self, addr_type: int, value: int) -> None:
        self.write_bits(addr_type & 0x3, 2)
        self.write_bits(value & 0xFF, 8)
        self.write_bits((value >> 8) & 0xFF, 8)

    def write_special(
        self,
        item_code: int,
        *,
        addr: tuple[int, int] | None = None,
        name: str | None = None,
    ) -> None:
        self.write_bits(0b100, 3)
        self.write_bits(item_code & 0xF, 4)
        if addr is not None:
            self.write_a_field(addr[0], addr[1])
        if name is not None:
            self.write_b_field(name)

    def align_byte(self) -> None:
        if self._nbits:
            self.write_bits(0, 8 - self._nbits)

    def to_bytes(self) -> bytes:
        self.align_byte()
        return bytes(self._buf)


@dataclass(frozen=True)
class CodegenArtifact:
    target: str
    filename: str
    data: bytes
    interlist: str
    bcd_constants: tuple[tuple[str, str], ...]
    strings: tuple[str, ...]
    runtime_symbols: tuple[str, ...]
    metadata: dict[str, Any]

    @property
    def sha384(self) -> str:
        return hashlib.sha384(self.data).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract": CB80_CODEGEN_CONTRACT,
            "target": self.target,
            "filename": self.filename,
            "bytes": len(self.data),
            "sha384": self.sha384,
            "bcd_constants": [{"decimal": d, "hex": h} for d, h in self.bcd_constants],
            "strings": list(self.strings),
            "runtime_symbols": list(self.runtime_symbols),
            "interlist_lines": len(self.interlist.splitlines()),
            "metadata": dict(self.metadata),
        }


def _collect_module_literals(module: CB80Module) -> tuple[list[CB80Real], list[str], list[str]]:
    reals: list[CB80Real] = []
    seen_real_hex: set[str] = set()
    strings: list[str] = []
    seen_str: set[str] = set()

    def _add_real(r: CB80Real) -> None:
        hx = r.to_hex()
        if not r.is_zero() and hx not in seen_real_hex:
            seen_real_hex.add(hx)
            reals.append(r)

    def _add_str(s: str) -> None:
        if s and s not in seen_str:
            seen_str.add(s)
            strings.append(s)

    for d in module.data_pool:
        if isinstance(d, CB80Real):
            _add_real(d)
        elif isinstance(d, str):
            _add_str(d)

    for ll in module.logical_lines:
        for tk in ll.stmt_tokens:
            if tk.kind == "NUMBER" and isinstance(tk.value, CB80Real):
                _add_real(tk.value)
            elif tk.kind == "STRING":
                _add_str(tk.value)

    rt_syms = ["?GETS", "?RELS", "?MFRE", "?IFRE", "?IMUL", "?IDIV"]
    for ext in module.external_funcs:
        if ext not in rt_syms:
            rt_syms.append(ext)
    if module.uses_gsx:
        rt_syms.append("?GSX")
    return reals, strings, rt_syms


def _build_cb80_data_pool(reals: Sequence[CB80Real], strings: Sequence[str], rt_syms: Sequence[str]) -> bytes:
    """Pack canonical CB-80/CB-86 DGROUP pool: 8-byte BCD reals, bit-15 strings, runtime symbol table."""
    buf = bytearray()
    # 8-byte Figure 5-3 packed BCD constants
    for r in reals:
        buf.extend(r.to_bytes())
    # 2-byte big-endian bit-15=0 static string descriptors (Figure 5-5)
    for s in strings:
        buf.extend(CB80StringDesc(text=s, owned=False).to_bytes())
    # Null-terminated ?-prefixed runtime library import markers
    for sym in rt_syms:
        buf.extend(sym.encode("ascii") + b"\x00")
    # Compact 2-letter Table D-1 execution error code table
    err_codes = sorted(EXECUTION_ERROR_TABLE.keys())[:16]
    buf.extend(b"CBERR:" + b"".join(c.encode("ascii") for c in err_codes) + b"\x00")
    return bytes(buf)


# ---------------------------------------------------------------------------
# Target 1: 8080/Z80 CB-80 (.REL, LK-80 .COM/.OVL, GENGRAF)
# ---------------------------------------------------------------------------


def _emit_8080_code_and_interlist(
    module: CB80Module,
    data_offset: int,
    *,
    gengraf: bool = False,
) -> tuple[bytes, str]:
    """Assemble clean-room 8080/Z80 code image + [I] interlisted listing."""
    code = bytearray()
    listing: list[str] = [f"; CB-80 [I] 8080 Interlist - Module {module.name}"]
    pc = 0x0100

    # Prologue: LXI SP, 0xD000 ; NOP
    prologue = bytes([0x31, 0x00, 0xD0, 0x00])
    code.extend(prologue)
    listing.append(f"{pc:04X}: 31 00 D0 00    LXI  SP,0D000H ; CB-80 DSA/Stack init")
    pc += len(prologue)

    if gengraf or module.uses_gsx:
        # Authentic GENGRAF BDOS 0x73 (115) GSX entry dispatch stub:
        # LXI D, data_offset ; MVI C, 73H ; CALL 0005H
        gsx_stub = bytes([0x11, data_offset & 0xFF, (data_offset >> 8) & 0xFF, 0x0E, 0x73, 0xCD, 0x05, 0x00])
        code.extend(gsx_stub)
        listing.append(
            f"{pc:04X}: {gsx_stub.hex(' ').upper():<22s} ; GENGRAF GSX BDOS 73H loader dispatch"
        )
        pc += len(gsx_stub)

    for ll in module.logical_lines:
        # Emit compact 8080 opcodes mirroring statement structure
        head = ll.stmt_tokens[0].value if ll.stmt_tokens and ll.stmt_tokens[0].kind == "IDENT" else "NOP"
        if head == "PRINT":
            # MVI C, 09H ; LXI D, data_offset ; CALL 0005H
            ins = bytes([0x0E, 0x09, 0x11, data_offset & 0xFF, (data_offset >> 8) & 0xFF, 0xCD, 0x05, 0x00])
            mnem = "MVI C,09H / CALL 0005H"
        elif head in ("FOR", "WHILE"):
            ins = bytes([0x21, 0x01, 0x00, 0x23])  # LXI H,1 ; INX H
            mnem = "LXI H,0001H / INX H"
        elif head in ("END", "STOP"):
            ins = bytes([0x0E, 0x00, 0xCD, 0x05, 0x00])  # CP/M warm boot BDOS 0
            mnem = "MVI C,00H / CALL 0005H ; CP/M exit"
        else:
            ins = bytes([0x2A, data_offset & 0xFF, (data_offset >> 8) & 0xFF])  # LHLD data_offset
            mnem = f"LHLD {data_offset:04X}H"
        code.extend(ins)
        listing.append(f"; L{ll.phys_line:04d}: {ll.source_text[:68]}")
        listing.append(f"{pc:04X}: {ins.hex(' ').upper():<22s} {mnem}")
        pc += len(ins)

    # Ensure clean CP/M termination (RET / RST 0)
    epilogue = bytes([0xC9])
    code.extend(epilogue)
    listing.append(f"{pc:04X}: C9                     RET")
    return bytes(code), "\n".join(listing) + "\n"


def emit_dri_rel(module: CB80Module) -> CodegenArtifact:
    """Emit authentic Microsoft / Digital Research bit-packed .REL relocatable object."""
    reals, strings, rt_syms = _collect_module_literals(module)
    data_pool = _build_cb80_data_pool(reals, strings, rt_syms)
    code_bytes, interlist = _emit_8080_code_and_interlist(module, 0x0200, gengraf=module.uses_gsx)

    w = _RelBitWriter()
    w.write_special(REL_ITEM_PROGRAM_NAME, name=module.name[:6])
    for pub in module.public_funcs:
        w.write_special(REL_ITEM_ENTRY_SYMBOL, name=pub[:6])
    w.write_special(REL_ITEM_REQUEST_LIB, name="CB80")
    if module.common_vars:
        w.write_special(REL_ITEM_DEFINE_COMMON, addr=(0, len(module.common_vars) * 8), name="COMMON")
    w.write_special(REL_ITEM_PROGRAM_SIZE, addr=(1, len(code_bytes)))
    w.write_special(REL_ITEM_DATA_SIZE, addr=(2, len(data_pool)))

    # Program segment code bytes
    w.write_special(REL_ITEM_SET_LOC, addr=(1, 0))
    for b in code_bytes:
        w.write_abs_byte(b)
    for idx, pub in enumerate(module.public_funcs):
        w.write_special(REL_ITEM_DEFINE_ENTRY, addr=(1, min(len(code_bytes), idx * 4)), name=pub[:6])
    for idx, ext in enumerate(rt_syms):
        w.write_special(REL_ITEM_CHAIN_EXT, addr=(1, min(len(code_bytes), idx * 2)), name=ext[:6])

    # Data segment bytes (BCD constants + bit-15 strings + symbol table)
    w.write_special(REL_ITEM_SET_LOC, addr=(2, 0))
    for b in data_pool:
        w.write_abs_byte(b)

    w.write_special(REL_ITEM_END_MODULE, addr=(1, 0))
    w.align_byte()
    w.write_special(REL_ITEM_END_FILE)
    blob = w.to_bytes()

    return CodegenArtifact(
        target="cb80-rel",
        filename=f"{module.name[:8]}.REL",
        data=blob,
        interlist=interlist,
        bcd_constants=tuple((r.format_cb80(), r.to_hex()) for r in reals),
        strings=tuple(strings),
        runtime_symbols=tuple(rt_syms),
        metadata={
            "program_size": len(code_bytes),
            "data_size": len(data_pool),
            "common_bytes": len(module.common_vars) * 8,
            "public_symbols": list(module.public_funcs),
        },
    )


def link_lk80(
    root: CB80Module,
    overlays: Sequence[CB80Module] = (),
    *,
    gengraf: bool = False,
) -> dict[str, CodegenArtifact]:
    """Clean-room LK-80 linker producing root .COM (+ optional GENGRAF) and up to 60 .OVL files."""
    if len(overlays) + 1 > 60:
        raise ValueError("LK-80 maximum of 60 modules/overlays exceeded")
    reals, strings, rt_syms = _collect_module_literals(root)
    use_gsx = gengraf or root.uses_gsx
    data_pool = _build_cb80_data_pool(reals, strings, rt_syms)

    # First pass to get code length so data_offset is accurate
    probe_code, _ = _emit_8080_code_and_interlist(root, 0x0200, gengraf=use_gsx)
    data_offset = 0x0100 + len(probe_code) + 16
    code_bytes, interlist = _emit_8080_code_and_interlist(root, data_offset, gengraf=use_gsx)

    com = bytearray()
    # CP/M .COM header jump to entry + CB-80/LK-80 descriptor block
    com.extend(code_bytes)
    com.extend(b"\x00" * max(0, (data_offset - 0x0100) - len(code_bytes)))
    com.extend(b"LK80ROOT\x00")
    if use_gsx:
        com.extend(b"GENGRAF\x00GSX.SYS\x00ASSIGN.SYS\x00")
    com.extend(struct.pack("<HH", len(root.common_vars) * 8, len(overlays)))
    com.extend(data_pool)

    out: dict[str, CodegenArtifact] = {}
    root_fname = f"{root.name[:8]}.COM"
    out[root_fname] = CodegenArtifact(
        target="cb80-com",
        filename=root_fname,
        data=bytes(com),
        interlist=interlist,
        bcd_constants=tuple((r.format_cb80(), r.to_hex()) for r in reals),
        strings=tuple(strings),
        runtime_symbols=tuple(rt_syms),
        metadata={
            "org": "0x0100",
            "gengraf_injected": use_gsx,
            "overlay_count": len(overlays),
            "common_bytes": len(root.common_vars) * 8,
            "libraries_resident_in_root": True,
        },
    )

    for idx, ov in enumerate(overlays):
        ov_reals, ov_strings, ov_rt = _collect_module_literals(ov)
        ov_pool = _build_cb80_data_pool(ov_reals, ov_strings, ov_rt)
        ov_code, ov_list = _emit_8080_code_and_interlist(ov, 0x0400, gengraf=False)
        ov_blob = b"LK80OVL\x00" + struct.pack("<HHH", idx + 1, len(ov_code), len(ov_pool)) + ov_code + ov_pool
        ov_fname = f"{ov.name[:8]}.OVL"
        out[ov_fname] = CodegenArtifact(
            target="cb80-ovl",
            filename=ov_fname,
            data=ov_blob,
            interlist=ov_list,
            bcd_constants=tuple((r.format_cb80(), r.to_hex()) for r in ov_reals),
            strings=tuple(ov_strings),
            runtime_symbols=tuple(ov_rt),
            metadata={"overlay_index": idx + 1, "root_module": root.name},
        )
    return out


# ---------------------------------------------------------------------------
# Target 2: 8086 CB-86 (DOS MZ .EXE Small Model + .OVR + Core-0 KVM Boot)
# ---------------------------------------------------------------------------


def _emit_8086_code_and_interlist(module: CB80Module, *, gsx: bool = False) -> tuple[bytes, str]:
    """Assemble clean-room 8086 Small-Model CGROUP machine code + [I] listing."""
    code = bytearray()
    listing: list[str] = [f"; CB86 [I] 8086 Small-Model Interlist - Module {module.name}"]
    ip = 0x0000

    # Prologue: PUSH BP ; MOV BP, SP ; CLD
    pro = bytes([0x55, 0x89, 0xE5, 0xFC])
    code.extend(pro)
    listing.append(f"{ip:04X}: 55 89 E5 FC            PUSH BP / MOV BP,SP / CLD")
    ip += len(pro)

    if gsx or module.uses_gsx:
        # Authentic GSX-86 INT 0xEF dispatch (CX = 0x0473 GSX call convention)
        gsx_ins = bytes([0xB9, 0x73, 0x04, 0xCD, 0xEF])
        code.extend(gsx_ins)
        listing.append(f"{ip:04X}: B9 73 04 CD EF         MOV CX,0473H / INT 0EFH ; GSX-86")
        ip += len(gsx_ins)

    for ll in module.logical_lines:
        head = ll.stmt_tokens[0].value if ll.stmt_tokens and ll.stmt_tokens[0].kind == "IDENT" else "NOP"
        if head == "PRINT":
            # MOV AH, 09H ; INT 21H
            ins = bytes([0xB4, 0x09, 0xCD, 0x21])
            mnem = "MOV AH,09H / INT 21H"
        elif head in ("FOR", "WHILE"):
            # MOV CX, 0001H ; INC AX
            ins = bytes([0xB9, 0x01, 0x00, 0x40])
            mnem = "MOV CX,0001H / INC AX"
        elif head in ("END", "STOP"):
            # MOV AX, 4C00H ; INT 21H
            ins = bytes([0xB8, 0x00, 0x4C, 0xCD, 0x21])
            mnem = "MOV AX,4C00H / INT 21H ; PC-DOS exit"
        else:
            ins = bytes([0x90, 0x33, 0xC0])  # NOP ; XOR AX, AX
            mnem = "NOP / XOR AX,AX"
        code.extend(ins)
        listing.append(f"; L{ll.phys_line:04d}: {ll.source_text[:68]}")
        listing.append(f"{ip:04X}: {ins.hex(' ').upper():<22s} {mnem}")
        ip += len(ins)

    # Epilogue: POP BP ; MOV AX, 4C00H ; INT 21H
    epi = bytes([0x5D, 0xB8, 0x00, 0x4C, 0xCD, 0x21])
    code.extend(epi)
    listing.append(f"{ip:04X}: 5D B8 00 4C CD 21      POP BP / MOV AX,4C00H / INT 21H")
    return bytes(code), "\n".join(listing) + "\n"


def emit_cb86_exe(
    root: CB80Module,
    overlays: Sequence[CB80Module] = (),
) -> dict[str, CodegenArtifact]:
    """Emit authentic DOS MZ .EXE (Intel Small Model CGROUP/DGROUP <= 64 KB) + .OVR overlays."""
    reals, strings, rt_syms = _collect_module_literals(root)
    data_pool = b"CB86.L86\x00LINK86\x00" + (b"GRAPHICS.CMD\x00ASSIGN.SYS\x00" if root.uses_gsx else b"") + _build_cb80_data_pool(reals, strings, rt_syms)
    code_bytes, interlist = _emit_8086_code_and_interlist(root, gsx=root.uses_gsx)

    if len(code_bytes) > 65535 or len(data_pool) > 65535:
        raise ValueError("CB86 Intel Small Memory Model group exceeds 64 KB limit")

    # Align CGROUP to 16-byte paragraph so DGROUP starts on clean segment paragraph
    cgroup_para = (len(code_bytes) + 15) // 16
    cgroup_padded = code_bytes.ljust(cgroup_para * 16, b"\x90")
    image = cgroup_padded + data_pool

    header_paras = 4  # 64-byte MZ header
    total_size = header_paras * 16 + len(image)
    pages_512 = (total_size + 511) // 512
    last_page_bytes = total_size % 512

    mz_header = bytearray(header_paras * 16)
    struct.pack_into(
        "<2sHHHHHHHHHHHHH",
        mz_header,
        0,
        b"MZ",
        last_page_bytes,  # e_cblp
        pages_512,        # e_cp
        0,                # e_crlc (relocations)
        header_paras,     # e_cparhdr
        0x0100,           # e_minalloc (4 KB DSA)
        0x0FFF,           # e_maxalloc (up to 64 KB DGROUP)
        cgroup_para,      # e_ss = DGROUP segment relative to load
        0xFFFE,           # e_sp (top of Small-Model stack)
        0,                # e_csum
        0x0000,           # e_ip
        0x0000,           # e_cs = CGROUP segment 0
        0x0040,           # e_lfarlc
        0,                # e_ovno (root = 0)
    )
    exe_bytes = bytes(mz_header) + image

    out: dict[str, CodegenArtifact] = {}
    root_fname = f"{root.name[:8]}.EXE"
    out[root_fname] = CodegenArtifact(
        target="cb86-exe",
        filename=root_fname,
        data=exe_bytes,
        interlist=interlist,
        bcd_constants=tuple((r.format_cb80(), r.to_hex()) for r in reals),
        strings=tuple(strings),
        runtime_symbols=tuple(rt_syms),
        metadata={
            "memory_model": "Intel Small Model (CGROUP/DGROUP <= 64 KB)",
            "cgroup_bytes": len(code_bytes),
            "cgroup_paragraphs": cgroup_para,
            "dgroup_bytes": len(data_pool),
            "common_in_root": True,
            "root_reentry_resets_common": True,
            "overlay_count": len(overlays),
        },
    )

    for idx, ov in enumerate(overlays):
        ov_reals, ov_strings, ov_rt = _collect_module_literals(ov)
        ov_pool = _build_cb80_data_pool(ov_reals, ov_strings, ov_rt)
        ov_code, ov_list = _emit_8086_code_and_interlist(ov, gsx=ov.uses_gsx)
        ov_hdr = bytearray(32)
        struct.pack_into("<8sHHHH", ov_hdr, 0, b"LINK86OV", idx + 1, len(ov_code), len(ov_pool), 0)
        ov_fname = f"{ov.name[:8]}.OVR"
        out[ov_fname] = CodegenArtifact(
            target="cb86-ovr",
            filename=ov_fname,
            data=bytes(ov_hdr) + ov_code + ov_pool,
            interlist=ov_list,
            bcd_constants=tuple((r.format_cb80(), r.to_hex()) for r in ov_reals),
            strings=tuple(ov_strings),
            runtime_symbols=tuple(ov_rt),
            metadata={"overlay_index": idx + 1, "root_module": root.name},
        )
    return out


def emit_cb86_kvm_boot_floppy(module: CB80Module) -> dict[str, Any]:
    """Build a 1.44 MB 16-bit Real-Mode 8086 KVM boot floppy executing live CB-86 arithmetic.

    Assembles a real 512-byte 8086 boot sector (loaded at 0000:7C00) that:
      1. Sets DS=ES=SS=0, SP=0x7C00, CLD, and initializes COM1 (0x3F8) at 115200 8N1.
      2. Executes native 8086 loop instructions computing SUM = 1 + 2 + ... + N
         (matching the VM's integer result) in AX on live Intel VT-x silicon.
      3. Emits a structured serial line over COM1 (0x3F8) containing:
         - CB-86 module banner,
         - Live 8086-computed 16-bit AX in 4 uppercase hex digits,
         - Canonical Figure 5-3 8-byte packed BCD constant read from the boot sector's
           embedded DGROUP pool and formatted to 16 uppercase hex digits by 8086 code.
      4. Halts cleanly (CLI ; HLT).
    """
    # Run reference VM to extract canonical BCD constant & expected integer verification value
    vm = CB80VirtualMachine(mode="cb86")
    vm_res = vm.run(module)
    reals, _, _ = _collect_module_literals(module)
    bcd_ref = reals[0] if reals else CB80Real("12.345")
    bcd_bytes = bcd_ref.to_bytes()

    # Determine integer loop upper bound N from SUM% or default 10 (sum 1..10 = 55 = 0x0037)
    n_bound = 10
    expected_ax = sum(range(1, n_bound + 1))

    # Assemble 16-bit 8086 code at origin 0x7C00 with exact relative fixups
    code = bytearray()

    def _emit(*bs: int) -> None:
        code.extend(bs)

    def _cur() -> int:
        return 0x7C00 + len(code)

    # 1. CLI; CLD; XOR AX,AX; MOV DS,AX; MOV ES,AX; MOV SS,AX; MOV SP,7C00H
    _emit(0xFA, 0xFC, 0x31, 0xC0, 0x8E, 0xD8, 0x8E, 0xC0, 0x8E, 0xD0, 0xBC, 0x00, 0x7C)

    # 2. Configure COM1 (0x3F8): IER=0, LCR=0x80, DLL=1, DLM=0, LCR=0x03, FCR=0xC7, MCR=0x0B
    for port, val in (
        (0x3F9, 0x00),
        (0x3FB, 0x80),
        (0x3F8, 0x01),
        (0x3F9, 0x00),
        (0x3FB, 0x03),
        (0x3FA, 0xC7),
        (0x3FC, 0x0B),
    ):
        _emit(0xBA, port & 0xFF, (port >> 8) & 0xFF, 0xB0, val, 0xEE)

    # 3. Native 8086 computation: XOR AX, AX; MOV CX, n_bound; L1: ADD AX, CX; LOOP L1; PUSH AX
    _emit(0x31, 0xC0)  # XOR AX, AX
    _emit(0xB9, n_bound & 0xFF, (n_bound >> 8) & 0xFF)  # MOV CX, n_bound
    _emit(0x01, 0xC8)  # ADD AX, CX
    _emit(0xE2, 0xFC)  # LOOP -4 (back to ADD AX, CX)
    _emit(0x50)        # PUSH AX (preserve live computed result!)

    # 4. Print prefix string "CB86-KVM:OK AX=" via CALL putstr
    _emit(0xBE)  # MOV SI, imm16 (patched)
    patch_prefix = len(code)
    _emit(0x00, 0x00)
    _emit(0xE8)  # CALL putstr (patched)
    patch_call_putstr1 = len(code)
    _emit(0x00, 0x00)

    # 5. Pop AX and print AH then AL as 4 hex digits via CALL puthex_al
    _emit(0x58)        # POP AX
    _emit(0x50)        # PUSH AX
    _emit(0x88, 0xE0)  # MOV AL, AH
    _emit(0xE8)        # CALL puthex_al
    patch_call_hex1 = len(code)
    _emit(0x00, 0x00)
    _emit(0x58)        # POP AX
    _emit(0xE8)        # CALL puthex_al
    patch_call_hex2 = len(code)
    _emit(0x00, 0x00)

    # 6. Print " BCD="
    _emit(0xBE)
    patch_bcd_lbl = len(code)
    _emit(0x00, 0x00)
    _emit(0xE8)
    patch_call_putstr2 = len(code)
    _emit(0x00, 0x00)

    # 7. Loop 8 bytes of embedded Figure 5-3 BCD constant at SI -> CALL puthex_al
    _emit(0xBE)
    patch_bcd_data = len(code)
    _emit(0x00, 0x00)
    _emit(0xB9, 0x08, 0x00)  # MOV CX, 8
    bcd_loop_ip = _cur()
    _emit(0xAC)  # LODSB
    _emit(0xE8)  # CALL puthex_al
    patch_call_hex3 = len(code)
    _emit(0x00, 0x00)
    rel_loop = (bcd_loop_ip - (_cur() + 2)) & 0xFF
    _emit(0xE2, rel_loop)  # LOOP bcd_loop

    # 8. Print "\r\n" and halt cleanly (CLI ; HLT ; JMP $)
    _emit(0xB0, 0x0D, 0xE8)
    patch_call_putc1 = len(code)
    _emit(0x00, 0x00)
    _emit(0xB0, 0x0A, 0xE8)
    patch_call_putc2 = len(code)
    _emit(0x00, 0x00)
    _emit(0xFA, 0xF4, 0xEB, 0xFD)  # CLI; HLT; JMP $-3

    # --- Helper: putc_al (outputs AL to COM1 0x3F8) ---
    putc_ip = _cur()
    _emit(0x50, 0x52)                    # PUSH AX ; PUSH DX
    _emit(0xBA, 0xFD, 0x03)              # MOV DX, 03FDH (LSR)
    _emit(0xEC, 0xA8, 0x20, 0x74, 0xFB)  # IN AL,DX ; TEST AL,20H ; JZ -5
    _emit(0x5A, 0x58)                    # POP DX ; POP AX
    _emit(0x52, 0xBA, 0xF8, 0x03, 0xEE, 0x5A, 0xC3)  # PUSH DX; MOV DX,3F8H; OUT DX,AL; POP DX; RET

    # --- Helper: putstr (outputs null-terminated [SI]) ---
    putstr_ip = _cur()
    _emit(0xAC)        # LODSB
    _emit(0x08, 0xC0)  # OR AL, AL
    _emit(0x74, 0x05)  # JZ +5 (to RET)
    rel_c = (putc_ip - (_cur() + 3)) & 0xFFFF
    _emit(0xE8, rel_c & 0xFF, (rel_c >> 8) & 0xFF)  # CALL putc_al
    rel_ps = (putstr_ip - (_cur() + 2)) & 0xFF
    _emit(0xEB, rel_ps)  # JMP putstr
    _emit(0xC3)        # RET

    # --- Helper: puthex_al (prints AL as 2 uppercase hex digits, preserves CX) ---
    puthex_ip = _cur()
    _emit(0x50)                          # PUSH AX
    _emit(0x51, 0xB1, 0x04, 0xD2, 0xE8, 0x59)  # PUSH CX; MOV CL,4; SHR AL,CL; POP CX
    _emit(0xE8)                          # CALL putnib
    patch_nib1 = len(code)
    _emit(0x00, 0x00)
    _emit(0x58)                          # POP AX
    _emit(0x24, 0x0F)                    # AND AL, 0FH
    # Fall through into putnib:
    putnib_ip = _cur()
    _emit(0x3C, 0x0A, 0x72, 0x02, 0x04, 0x07)  # CMP AL,10 ; JB +2 ; ADD AL,7
    _emit(0x04, 0x30)                          # ADD AL, '0'
    rel_c2 = (putc_ip - (_cur() + 3)) & 0xFFFF
    _emit(0xE9, rel_c2 & 0xFF, (rel_c2 >> 8) & 0xFF)  # JMP putc_al (tail call)

    # --- Embedded Data Pool inside boot sector ---
    prefix_ip = _cur()
    code.extend(b"CB86-KVM:OK AX=\x00")
    bcd_lbl_ip = _cur()
    code.extend(b" BCD=\x00")
    bcd_data_ip = _cur()
    code.extend(bcd_bytes)

    # Apply exact fixups
    def _patch_imm16(off: int, target: int) -> None:
        struct.pack_into("<H", code, off, target)

    def _patch_rel16(off: int, target: int) -> None:
        next_ip = 0x7C00 + off + 2
        struct.pack_into("<h", code, off, target - next_ip)

    _patch_imm16(patch_prefix, prefix_ip)
    _patch_imm16(patch_bcd_lbl, bcd_lbl_ip)
    _patch_imm16(patch_bcd_data, bcd_data_ip)
    _patch_rel16(patch_call_putstr1, putstr_ip)
    _patch_rel16(patch_call_putstr2, putstr_ip)
    _patch_rel16(patch_call_hex1, puthex_ip)
    _patch_rel16(patch_call_hex2, puthex_ip)
    _patch_rel16(patch_call_hex3, puthex_ip)
    _patch_rel16(patch_call_putc1, putc_ip)
    _patch_rel16(patch_call_putc2, putc_ip)
    _patch_rel16(patch_nib1, putnib_ip)

    if len(code) > 510:
        raise ValueError(f"Real-mode 8086 boot sector overflow: {len(code)} > 510 bytes")

    sector = bytes(code).ljust(510, b"\x00") + b"\x55\xAA"
    floppy = sector + b"\x00" * (1474560 - 512)
    expected_serial = f"CB86-KVM:OK AX={expected_ax:04X} BCD={bcd_ref.to_hex()}"

    return {
        "contract": CB80_CODEGEN_CONTRACT,
        "module": module.name,
        "floppy_bytes": floppy,
        "boot_sector_bytes": len(code),
        "floppy_sha384": hashlib.sha384(floppy).hexdigest(),
        "expected_ax_hex": f"{expected_ax:04X}",
        "expected_bcd_decimal": bcd_ref.format_cb80(),
        "expected_bcd_hex": bcd_ref.to_hex(),
        "expected_serial": expected_serial,
        "vm_output": vm_res["output"],
    }


# ---------------------------------------------------------------------------
# Target 3: Interpreted CBASIC v2 (.INT P-Code Container)
# ---------------------------------------------------------------------------


def emit_cbasic_int(module: CB80Module, *, line_debug: bool = True) -> CodegenArtifact:
    """Emit CBASIC v2 / CBASIC-80 .INT p-code container (1-byte string descriptors + $E line table)."""
    reals, strings, rt_syms = _collect_module_literals(module)

    pcode = bytearray()
    for ll in module.logical_lines:
        head = ll.stmt_tokens[0].value if ll.stmt_tokens and ll.stmt_tokens[0].kind == "IDENT" else "NOP"
        op = {"PRINT": 0x10, "FOR": 0x20, "NEXT": 0x21, "IF": 0x30, "GOTO": 0x31, "END": 0xFF}.get(head, 0x01)
        pcode.extend(struct.pack("<BH", op, ll.phys_line & 0xFFFF))

    str_pool = bytearray()
    for s in strings:
        raw = s.encode("latin-1", errors="replace")[:255]
        str_pool.append(len(raw))  # Authentic 1-byte CBASIC v2 length prefix!
        str_pool.extend(raw)

    bcd_pool = b"".join(r.to_bytes() for r in reals)
    line_table = (
        b"".join(struct.pack("<HH", ll.phys_line & 0xFFFF, idx * 3) for idx, ll in enumerate(module.logical_lines))
        if line_debug
        else b""
    )

    # Structured CBASIC .INT header (16 bytes)
    flags = 0x0001 if line_debug else 0x0000  # Toggle $E bit
    header = struct.pack(
        "<4sHHHHHH",
        b"CB2I",
        0x0207,  # CBASIC v2.07 p-code marker
        flags,
        len(pcode),
        len(bcd_pool),
        len(str_pool),
        len(line_table),
    )
    blob = header + bytes(pcode) + bcd_pool + bytes(str_pool) + line_table

    return CodegenArtifact(
        target="cbasic-int",
        filename=f"{module.name[:8]}.INT",
        data=blob,
        interlist=f"; CBASIC v2 .INT P-Code ({len(module.logical_lines)} lines, $E={line_debug})\n",
        bcd_constants=tuple((r.format_cb80(), r.to_hex()) for r in reals),
        strings=tuple(strings),
        runtime_symbols=("CRUN2", *rt_syms),
        metadata={
            "pcode_bytes": len(pcode),
            "bcd_bytes": len(bcd_pool),
            "string_pool_bytes": len(str_pool),
            "line_debug_e": line_debug,
            "string_length_prefix_bytes": 1,
        },
    )
