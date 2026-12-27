"""Clean-room Digital Research CB-80 / CB-86 binary data codecs & Dynamic Storage Area.

Pure Python 3.14 stdlib implementation faithful to Digital Research's CB-80 Language
Reference Manual (Mar 1982, Sec. 12.8-12.11) and CBASIC Compiler (CB86) Programmer's
Guide (May 1983, Sec. 5.3-5.4, Figures 5-3, 5-4, 5-5):
  - CB80Real: 8-byte 14-digit packed BCD floating-point (sign bit 7, 0x40-biased
    decimal exponent in byte 0; 14 BCD digits in bytes 1..7 with MSD in byte 7
    and decimal point immediately left of MSD).
  - CB80Int: 16-bit signed two's complement integer (-32768..+32767, little-endian).
  - CB80StringDesc: 2-byte big-endian length header + ASCII payload (<= 32,762 bytes)
    where bit 15 encodes the dynamic-allocation ownership flag (1=owned/releasable
    via ?RELS, 0=borrowed/immutable).
  - CB80DynamicHeap: bounded 64 KB Dynamic Storage Area (?GETS, ?RELS, ?MFRE, ?IFRE)
    enforcing OM bounds and zero-copy bit-15 borrow invariants.

Constitutional Invariants:
  advisory_only=True, clinical_action_authorized=False, cure_claim=False,
  wet_lab_validation_required=True, sentience_claimed=False,
  zoe_clone_claimed=False, l5_agi_qualified=False.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Context, Decimal, InvalidOperation, ROUND_HALF_UP
import math
import struct
from typing import Any

CB80_BCD_DIGITS = 14
CB80_EXP_BIAS = 0x40
CB80_EXP_MIN = -63
CB80_EXP_MAX = 63
CB80_INT_MIN = -32768
CB80_INT_MAX = 32767
CB80_STRING_MAX_LEN = 32762
CB80_DSA_DEFAULT_BYTES = 65536
CB80_BIT15_OWNED = 0x8000

_DEC_CTX = Context(prec=CB80_BCD_DIGITS, rounding=ROUND_HALF_UP)
_DEC_WIDE = Context(prec=28, rounding=ROUND_HALF_UP)

EXECUTION_ERROR_TABLE: dict[str, str] = {
    "AC": "ASC argument is a null string",
    "BN": "BUFF option outside valid range 1..128",
    "CE": "File being closed not found in directory",
    "CM": "CHAIN target file not found",
    "CT": "CHAIN target filetype invalid",
    "CU": "CLOSE references inactive file channel",
    "CX": "Overlay exceeds overlay region size",
    "CY": "Disk read error during overlay load",
    "DE": "DELETE target file not found",
    "DF": "OPEN or CREATE specifies already active file channel",
    "DU": "DELETE specifies inactive file channel",
    "DW": "No disk or directory space available",
    "DZ": "Division by zero attempted",
    "EF": "Read past end-of-file without active IF END handler",
    "ER": "Record length exceeds declared RECL limit",
    "FR": "RENAME target filename already exists",
    "FU": "Attempt to access unopened file channel",
    "IF": "Invalid filename or escaped path",
    "IR": "Record number <= 0 in random READ or PRINT",
    "LN": "LOG argument is zero or negative",
    "ME": "Directory full or file creation failed",
    "MP": "Third parameter of MATCH is zero or negative",
    "NE": "Negative base raised to non-integer power",
    "OF": "Numeric overflow outside 14-digit BCD or 16-bit integer range",
    "OM": "Out of dynamic storage area memory (?GETS exhausted)",
    "RE": "READ past end of DATA constants",
    "SB": "Array subscript out of bounds",
    "SL": "String length exceeds 32,762 byte limit",
    "LK": "Multi-user file or record lock conflict",
    "BV": "Bit-15 borrowed string mutation or release violation",
}


class CB80Error(RuntimeError):
    """Structured Digital Research CB-80/CB-86 execution or compile error."""

    def __init__(self, code: str, message: str | None = None, line_num: int | None = None) -> None:
        self.code = str(code).upper()[:2]
        desc = message if message is not None else EXECUTION_ERROR_TABLE.get(self.code, "CB-80 error")
        self.detail = desc
        self.line_num = line_num
        prefix = f"[{self.code}]"
        if line_num is not None:
            prefix = f"[{self.code} L{line_num}]"
        super().__init__(f"{prefix} {desc}")


class CB80BorrowViolation(CB80Error):
    """Raised when code attempts to mutate or ?RELS a bit-15=0 borrowed string."""

    def __init__(self, message: str) -> None:
        super().__init__("BV", message)


def _quantize_14(val: Decimal) -> Decimal:
    if not val.is_finite():
        raise CB80Error("OF", f"Non-finite BCD value: {val!r}")
    if val == 0:
        return Decimal("0")
    rounded = _DEC_CTX.plus(val)
    if rounded == 0:
        return Decimal("0")
    tup = rounded.as_tuple()
    # Value = 0.<digits> * 10^(exp + len(digits))
    exp10 = int(tup.exponent) + len(tup.digits)
    if exp10 > CB80_EXP_MAX:
        raise CB80Error("OF", f"BCD exponent overflow: 10^{exp10}")
    if exp10 < CB80_EXP_MIN:
        return Decimal("0")
    return rounded


@dataclass(frozen=True)
class CB80Real:
    """Exact 14-digit packed BCD floating-point number (CB86 Sec. 5.3 Fig. 5-3)."""

    value: Decimal

    def __init__(self, raw: int | float | str | Decimal | "CB80Real" = 0) -> None:
        if isinstance(raw, CB80Real):
            dec = raw.value
        elif isinstance(raw, Decimal):
            dec = _quantize_14(raw)
        elif isinstance(raw, bool):
            dec = Decimal(-1 if raw else 0)
        elif isinstance(raw, int):
            dec = _quantize_14(Decimal(raw))
        elif isinstance(raw, float):
            if not math.isfinite(raw):
                raise CB80Error("OF", f"Non-finite float: {raw!r}")
            dec = _quantize_14(Decimal(f"{raw:.14g}"))
        elif isinstance(raw, str):
            try:
                dec = _quantize_14(Decimal(raw.strip()))
            except InvalidOperation as exc:
                raise CB80Error("OF", f"Invalid numeric literal: {raw!r}") from exc
        else:
            raise CB80Error("OF", f"Unsupported CB80Real initializer: {type(raw).__name__}")
        object.__setattr__(self, "value", dec)

    @classmethod
    def zero(cls) -> "CB80Real":
        return cls(Decimal("0"))

    def is_zero(self) -> bool:
        return self.value == 0

    def to_float(self) -> float:
        return float(self.value)

    def to_int(self) -> int:
        iv = int(self.value)
        if iv < CB80_INT_MIN or iv > CB80_INT_MAX:
            raise CB80Error("OF", f"Integer conversion out of range: {iv}")
        return iv

    def to_bytes(self) -> bytes:
        """Encode to exact 8-byte Figure 5-3 Digital Research packed BCD."""
        if self.value == 0:
            return b"\x00" * 8
        norm = _quantize_14(self.value)
        if norm == 0:
            return b"\x00" * 8
        tup = norm.as_tuple()
        sign_bit = 0x80 if tup.sign else 0x00
        digits = list(tup.digits)
        # Strip leading zeros just in case
        while len(digits) > 1 and digits[0] == 0:
            digits.pop(0)
        exp10 = int(tup.exponent) + len(digits)
        if exp10 < CB80_EXP_MIN:
            return b"\x00" * 8
        if exp10 > CB80_EXP_MAX:
            raise CB80Error("OF", f"BCD exponent overflow: {exp10}")
        biased = exp10 + CB80_EXP_BIAS
        byte0 = sign_bit | (biased & 0x7F)
        # Pad or round to exactly 14 digits (d[0]=MSD .. d[13]=LSD)
        if len(digits) < CB80_BCD_DIGITS:
            digits.extend([0] * (CB80_BCD_DIGITS - len(digits)))
        elif len(digits) > CB80_BCD_DIGITS:
            digits = digits[:CB80_BCD_DIGITS]
        out = bytearray(8)
        out[0] = byte0
        # Byte 7 holds MSD pair (d[0], d[1]); Byte 1 holds LSD pair (d[12], d[13])
        for pair_idx in range(7):
            hi = digits[pair_idx * 2]
            lo = digits[pair_idx * 2 + 1]
            out[7 - pair_idx] = ((hi & 0x0F) << 4) | (lo & 0x0F)
        return bytes(out)

    @classmethod
    def from_bytes(cls, raw: bytes) -> "CB80Real":
        """Decode exact 8-byte Figure 5-3 Digital Research packed BCD."""
        if len(raw) != 8:
            raise CB80Error("OF", f"CB80Real requires 8 bytes, got {len(raw)}")
        b0 = raw[0]
        if (b0 & 0x7F) == 0:
            return cls.zero()
        sign = "-" if (b0 & 0x80) else ""
        exp10 = (b0 & 0x7F) - CB80_EXP_BIAS
        digits: list[str] = []
        for pair_idx in range(7):
            b = raw[7 - pair_idx]
            hi = (b >> 4) & 0x0F
            lo = b & 0x0F
            if hi > 9 or lo > 9:
                raise CB80Error("OF", f"Invalid BCD nibble in byte {7 - pair_idx}: 0x{b:02X}")
            digits.append(str(hi))
            digits.append(str(lo))
        if all(ch == "0" for ch in digits):
            return cls.zero()
        s = f"{sign}0.{''.join(digits)}E{exp10:+d}"
        return cls(Decimal(s))

    def to_hex(self) -> str:
        return self.to_bytes().hex().upper()

    def _coerce(self, other: Any) -> Decimal:
        if isinstance(other, CB80Real):
            return other.value
        if isinstance(other, CB80Int):
            return Decimal(other.value)
        return CB80Real(other).value

    def __add__(self, other: Any) -> "CB80Real":
        return CB80Real(_quantize_14(_DEC_WIDE.add(self.value, self._coerce(other))))

    def __radd__(self, other: Any) -> "CB80Real":
        return CB80Real(other).__add__(self)

    def __sub__(self, other: Any) -> "CB80Real":
        return CB80Real(_quantize_14(_DEC_WIDE.subtract(self.value, self._coerce(other))))

    def __rsub__(self, other: Any) -> "CB80Real":
        return CB80Real(other).__sub__(self)

    def __mul__(self, other: Any) -> "CB80Real":
        return CB80Real(_quantize_14(_DEC_WIDE.multiply(self.value, self._coerce(other))))

    def __rmul__(self, other: Any) -> "CB80Real":
        return CB80Real(other).__mul__(self)

    def __truediv__(self, other: Any) -> "CB80Real":
        rhs = self._coerce(other)
        if rhs == 0:
            raise CB80Error("DZ")
        return CB80Real(_quantize_14(_DEC_WIDE.divide(self.value, rhs)))

    def __rtruediv__(self, other: Any) -> "CB80Real":
        return CB80Real(other).__truediv__(self)

    def __pow__(self, other: Any) -> "CB80Real":
        rhs = self._coerce(other)
        if self.value < 0 and rhs != int(rhs):
            raise CB80Error("NE")
        if self.value == 0:
            if rhs < 0:
                raise CB80Error("DZ")
            return CB80Real(Decimal("1") if rhs == 0 else Decimal("0"))
        if rhs == int(rhs) and abs(int(rhs)) <= 63:
            return CB80Real(_quantize_14(_DEC_WIDE.power(self.value, int(rhs))))
        val = math.pow(float(self.value), float(rhs))
        if not math.isfinite(val):
            raise CB80Error("OF")
        return CB80Real(val)

    def __neg__(self) -> "CB80Real":
        return CB80Real(-self.value)

    def __abs__(self) -> "CB80Real":
        return CB80Real(abs(self.value))

    def __eq__(self, other: object) -> bool:
        if isinstance(other, CB80Real):
            return self.value == other.value
        if isinstance(other, CB80Int):
            return self.value == Decimal(other.value)
        if isinstance(other, (int, float, Decimal)):
            return self.value == CB80Real(other).value
        return NotImplemented

    def __lt__(self, other: Any) -> bool:
        return self.value < self._coerce(other)

    def __le__(self, other: Any) -> bool:
        return self.value <= self._coerce(other)

    def __gt__(self, other: Any) -> bool:
        return self.value > self._coerce(other)

    def __ge__(self, other: Any) -> bool:
        return self.value >= self._coerce(other)

    def format_cb80(self) -> str:
        """Render in CB-80 canonical decimal notation (suppressing spurious trailing zeros)."""
        if self.value == 0:
            return "0"
        norm = self.value.normalize()
        s = format(norm, "f") if -6 <= norm.adjusted() < 14 else format(norm, "E")
        if "." in s and "E" not in s:
            s = s.rstrip("0").rstrip(".")
        return s

    def __str__(self) -> str:
        return self.format_cb80()


@dataclass(frozen=True)
class CB80Int:
    """16-bit signed two's complement integer (CB86 Sec. 5.3 Fig. 5-4)."""

    value: int

    def __init__(self, raw: int | float | Decimal | CB80Real | "CB80Int" = 0) -> None:
        if isinstance(raw, CB80Int):
            iv = raw.value
        elif isinstance(raw, CB80Real):
            iv = int(raw.value)
        elif isinstance(raw, bool):
            iv = -1 if raw else 0
        elif isinstance(raw, (int, float, Decimal)):
            iv = int(raw)
        else:
            raise CB80Error("OF", f"Invalid CB80Int: {raw!r}")
        if iv < CB80_INT_MIN or iv > CB80_INT_MAX:
            raise CB80Error("OF", f"16-bit integer overflow: {iv}")
        object.__setattr__(self, "value", iv)

    def to_bytes(self) -> bytes:
        return struct.pack("<h", self.value)

    @classmethod
    def from_bytes(cls, raw: bytes) -> "CB80Int":
        if len(raw) != 2:
            raise CB80Error("OF", f"CB80Int requires 2 bytes, got {len(raw)}")
        return cls(struct.unpack("<h", raw)[0])


@dataclass(frozen=True)
class CB80StringDesc:
    """2-byte big-endian length header + ASCII payload with bit-15 ownership flag (Fig. 5-5)."""

    text: str
    owned: bool = True

    def __post_init__(self) -> None:
        raw = self.text.encode("latin-1", errors="replace")
        if len(raw) > CB80_STRING_MAX_LEN:
            raise CB80Error("SL", f"String exceeds {CB80_STRING_MAX_LEN} bytes: {len(raw)}")

    def to_bytes(self) -> bytes:
        payload = self.text.encode("latin-1", errors="replace")
        header = (CB80_BIT15_OWNED if self.owned else 0) | (len(payload) & 0x7FFF)
        return struct.pack(">H", header) + payload

    @classmethod
    def from_bytes(cls, raw: bytes) -> "CB80StringDesc":
        if len(raw) < 2:
            raise CB80Error("SL", "Truncated CB-80 string descriptor")
        header = struct.unpack(">H", raw[:2])[0]
        owned = bool(header & CB80_BIT15_OWNED)
        length = header & 0x7FFF
        if length > CB80_STRING_MAX_LEN or len(raw) < 2 + length:
            raise CB80Error("SL", f"Invalid CB-80 string length {length} in {len(raw)}-byte buffer")
        return cls(text=raw[2 : 2 + length].decode("latin-1"), owned=owned)


@dataclass
class _HeapBlock:
    addr: int
    size: int
    owned: bool
    payload: bytearray
    freed: bool = False


class CB80DynamicHeap:
    """Bounded 64 KB Dynamic Storage Area (?GETS, ?RELS, ?MFRE, ?IFRE) with bit-15 enforcement."""

    def __init__(self, capacity: int = CB80_DSA_DEFAULT_BYTES, base_addr: int = 0x2000) -> None:
        if capacity <= 0 or capacity > CB80_DSA_DEFAULT_BYTES:
            raise ValueError(f"DSA capacity must be in 1..{CB80_DSA_DEFAULT_BYTES}")
        self.capacity = capacity
        self.base_addr = base_addr
        self._blocks: dict[int, _HeapBlock] = {}
        self._free_segments: list[tuple[int, int]] = [(base_addr, capacity)]
        self.gets_calls = 0
        self.rels_calls = 0
        self.borrow_violations = 0

    def _coalesce(self) -> None:
        self._free_segments.sort()
        merged: list[tuple[int, int]] = []
        for start, length in self._free_segments:
            if length <= 0:
                continue
            if merged and merged[-1][0] + merged[-1][1] == start:
                merged[-1] = (merged[-1][0], merged[-1][1] + length)
            else:
                merged.append((start, length))
        self._free_segments = merged

    def gets(self, size: int, *, owned: bool = True) -> int:
        """Allocate contiguous DSA block (?GETS). Raises OM if insufficient contiguous space."""
        req = int(size)
        if req <= 0 or req > CB80_STRING_MAX_LEN + 2:
            raise CB80Error("OM", f"Invalid ?GETS allocation size: {req}")
        for idx, (start, length) in enumerate(self._free_segments):
            if length >= req:
                addr = start
                rem = length - req
                if rem > 0:
                    self._free_segments[idx] = (start + req, rem)
                else:
                    self._free_segments.pop(idx)
                self._blocks[addr] = _HeapBlock(
                    addr=addr,
                    size=req,
                    owned=bool(owned),
                    payload=bytearray(req),
                    freed=False,
                )
                self.gets_calls += 1
                return addr
        raise CB80Error("OM", f"?GETS failed for {req} bytes (largest free: {self.mfre()})")

    def rels(self, addr: int) -> None:
        """Release previously allocated owned DSA block (?RELS)."""
        blk = self._blocks.get(addr)
        if blk is None:
            self.borrow_violations += 1
            raise CB80BorrowViolation(f"?RELS on unknown address 0x{addr:04X}")
        if blk.freed:
            self.borrow_violations += 1
            raise CB80BorrowViolation(f"Double ?RELS on address 0x{addr:04X}")
        if not blk.owned:
            self.borrow_violations += 1
            raise CB80BorrowViolation(f"?RELS refused on bit-15=0 borrowed block 0x{addr:04X}")
        blk.freed = True
        self._free_segments.append((blk.addr, blk.size))
        self._coalesce()
        self.rels_calls += 1

    def mfre(self) -> int:
        """Return largest contiguous free DSA block (?MFRE)."""
        if not self._free_segments:
            return 0
        return max(length for _, length in self._free_segments)

    def ifre(self) -> int:
        """Return total unallocated DSA bytes (?IFRE)."""
        return sum(length for _, length in self._free_segments)

    def alloc_string(self, text: str, *, owned: bool = True) -> int:
        desc = CB80StringDesc(text=text, owned=owned)
        encoded = desc.to_bytes()
        addr = self.gets(len(encoded), owned=owned)
        self._blocks[addr].payload[:] = encoded
        return addr

    def read_string(self, addr: int) -> CB80StringDesc:
        blk = self._blocks.get(addr)
        if blk is None or blk.freed:
            raise CB80BorrowViolation(f"Dangling string read at 0x{addr:04X}")
        return CB80StringDesc.from_bytes(bytes(blk.payload))

    def mutate_string(self, addr: int, new_text: str) -> None:
        blk = self._blocks.get(addr)
        if blk is None or blk.freed:
            self.borrow_violations += 1
            raise CB80BorrowViolation(f"Mutation of invalid/freed string at 0x{addr:04X}")
        if not blk.owned:
            self.borrow_violations += 1
            raise CB80BorrowViolation(f"Mutation refused on bit-15=0 borrowed string at 0x{addr:04X}")
        encoded = CB80StringDesc(text=new_text, owned=True).to_bytes()
        if len(encoded) > blk.size:
            raise CB80Error("SL", "In-place mutation exceeds allocated DSA block size")
        blk.payload[: len(encoded)] = encoded

    def stats(self) -> dict[str, Any]:
        live = [b for b in self._blocks.values() if not b.freed]
        return {
            "capacity": self.capacity,
            "mfre": self.mfre(),
            "ifre": self.ifre(),
            "live_blocks": len(live),
            "owned_blocks": sum(1 for b in live if b.owned),
            "borrowed_blocks": sum(1 for b in live if not b.owned),
            "gets_calls": self.gets_calls,
            "rels_calls": self.rels_calls,
            "borrow_violations": self.borrow_violations,
        }
