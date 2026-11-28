"""Revived Digital Research OS abstractions, balanced B-tree ISAM, symbolic
debugger (SID), CP/NET bus, EA IFF-85 chunk codec, and ARexx-style IPC.

Pure Python stdlib implementation covering FlexOS DEFINE (up to 99 levels),
16-bit RWED FSW security & F_LOCK byte-range locking, Concurrent DOS / FlexOS
VCONSOLE (up to 255 stacked virtual terminals), Access Manager B-tree ISAM +
SETLOK/FRELOK, SIDDebugger (8 pass points, 256-step trace, 64-bin histogram),
CPNetBus (5-byte framed messages), big-endian IFF-85, and ARexx IPC ports.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
import struct
from typing import Any, Callable, Iterable


class DRIError(RuntimeError):
    """Base error for DRI OS kernel operations."""


class PermissionErrorDRI(DRIError):
    """Raised when RWED / read-only security denies access."""


class LockConflictError(DRIError):
    """Raised when record or byte-range locking encounters contention."""


# ---------------------------------------------------------------------------
# Access Manager Balanced B-Tree ISAM + Record/File Locking
# ---------------------------------------------------------------------------

class _BTreeNode:
    __slots__ = ("t", "leaf", "keys", "values", "children")

    def __init__(self, t: int, leaf: bool = True) -> None:
        self.t = t
        self.leaf = leaf
        self.keys: list[Any] = []
        self.values: list[Any] = []
        self.children: list["_BTreeNode"] = []


class AccessManagerISAM:
    """Genuine balanced B-tree ISAM engine inspired by DRI Access Manager."""

    def __init__(self, order: int = 4) -> None:
        if order < 3:
            order = 4
        # Minimum degree t >= 2; max keys = 2*t - 1, min keys (non-root) = t - 1
        self.t: int = max(2, order // 2)
        self.root: _BTreeNode = _BTreeNode(self.t, leaf=True)
        self._locks: dict[Any, tuple[str, str]] = {}  # key -> ("excl"|"shared", owner)
        self._shared_holders: dict[Any, set[str]] = {}
        self._file_locks: dict[int, tuple[int, str]] = {}  # file_id -> (mode, owner)
        self._dup_seq: int = 0
        self._size: int = 0
        self._key_family: str | type | None = None

    @staticmethod
    def _key_family_of(key: Any) -> str | type:
        if isinstance(key, bytes):
            return "bytes"
        if isinstance(key, str):
            return "str"
        if isinstance(key, (int, float)) and not isinstance(key, bool):
            if isinstance(key, float) and not math.isfinite(key):
                raise DRIError(f"ISAM numeric key must be finite, got {key!r}")
            return "num"
        if key is None:
            raise DRIError("ISAM key cannot be None")
        return type(key)

    def _check_key_family(self, key: Any, *, set_if_empty: bool = False) -> None:
        fam = self._key_family_of(key)
        if self._size == 0 or self._key_family is None:
            if set_if_empty:
                self._key_family = fam
            return
        if fam != self._key_family:
            raise DRIError(
                f"Incompatible ISAM key type {type(key).__name__} for {self._key_family} index"
            )

    def __len__(self) -> int:
        return self._size

    def search(self, key: Any) -> Any | None:
        self._check_key_family(key)
        if self._size == 0:
            return None
        return self._search_node(self.root, key)

    def _search_node(self, node: _BTreeNode, key: Any) -> Any | None:
        i = 0
        while i < len(node.keys) and key > node.keys[i]:
            i += 1
        if i < len(node.keys) and key == node.keys[i]:
            return node.values[i]
        if node.leaf:
            return None
        return self._search_node(node.children[i], key)

    def insert(self, key: Any, value: Any) -> None:
        self._check_key_family(key, set_if_empty=True)
        # Update in place if key already exists
        if self._update_if_present(self.root, key, value):
            return
        r = self.root
        if len(r.keys) == 2 * self.t - 1:
            s = _BTreeNode(self.t, leaf=False)
            s.children.append(r)
            self.root = s
            self._split_child(s, 0)
            self._insert_non_full(s, key, value)
        else:
            self._insert_non_full(r, key, value)
        self._size += 1

    def _update_if_present(self, node: _BTreeNode, key: Any, value: Any) -> bool:
        i = 0
        while i < len(node.keys) and key > node.keys[i]:
            i += 1
        if i < len(node.keys) and key == node.keys[i]:
            node.values[i] = value
            return True
        if node.leaf:
            return False
        return self._update_if_present(node.children[i], key, value)

    def _split_child(self, parent: _BTreeNode, idx: int) -> None:
        t = self.t
        y = parent.children[idx]
        z = _BTreeNode(t, leaf=y.leaf)
        mid = t - 1

        parent.keys.insert(idx, y.keys[mid])
        parent.values.insert(idx, y.values[mid])
        parent.children.insert(idx + 1, z)

        z.keys = y.keys[mid + 1 :]
        z.values = y.values[mid + 1 :]
        y.keys = y.keys[:mid]
        y.values = y.values[:mid]

        if not y.leaf:
            z.children = y.children[mid + 1 :]
            y.children = y.children[: mid + 1]

    def _insert_non_full(self, node: _BTreeNode, key: Any, value: Any) -> None:
        i = len(node.keys) - 1
        if node.leaf:
            node.keys.append(None)
            node.values.append(None)
            while i >= 0 and key < node.keys[i]:
                node.keys[i + 1] = node.keys[i]
                node.values[i + 1] = node.values[i]
                i -= 1
            node.keys[i + 1] = key
            node.values[i + 1] = value
        else:
            while i >= 0 and key < node.keys[i]:
                i -= 1
            i += 1
            if len(node.children[i].keys) == 2 * self.t - 1:
                self._split_child(node, i)
                if key > node.keys[i]:
                    i += 1
            self._insert_non_full(node.children[i], key, value)

    def delete(self, key: Any) -> bool:
        self._check_key_family(key)
        if self._size == 0:
            return False
        deleted = self._delete_from_node(self.root, key)
        if deleted:
            self._size -= 1
            if self._size == 0:
                self._key_family = None
        if not self.root.leaf and len(self.root.keys) == 0:
            self.root = self.root.children[0]
        return deleted

    def _delete_from_node(self, node: _BTreeNode, key: Any) -> bool:
        t = self.t
        idx = 0
        while idx < len(node.keys) and node.keys[idx] < key:
            idx += 1

        if idx < len(node.keys) and node.keys[idx] == key:
            if node.leaf:
                node.keys.pop(idx)
                node.values.pop(idx)
                return True
            return self._delete_internal(node, idx)

        if node.leaf:
            return False

        is_last = idx == len(node.keys)
        if len(node.children[idx].keys) < t:
            self._fill_child(node, idx)
        if is_last and idx > len(node.keys):
            return self._delete_from_node(node.children[idx - 1], key)
        return self._delete_from_node(node.children[idx], key)

    def _delete_internal(self, node: _BTreeNode, idx: int) -> bool:
        t = self.t
        key = node.keys[idx]
        left = node.children[idx]
        right = node.children[idx + 1]
        if len(left.keys) >= t:
            pred_k, pred_v = self._get_predecessor(left)
            node.keys[idx] = pred_k
            node.values[idx] = pred_v
            return self._delete_from_node(left, pred_k)
        if len(right.keys) >= t:
            succ_k, succ_v = self._get_successor(right)
            node.keys[idx] = succ_k
            node.values[idx] = succ_v
            return self._delete_from_node(right, succ_k)
        self._merge_children(node, idx)
        return self._delete_from_node(left, key)

    @staticmethod
    def _get_predecessor(node: _BTreeNode) -> tuple[Any, Any]:
        cur = node
        while not cur.leaf:
            cur = cur.children[-1]
        return cur.keys[-1], cur.values[-1]

    @staticmethod
    def _get_successor(node: _BTreeNode) -> tuple[Any, Any]:
        cur = node
        while not cur.leaf:
            cur = cur.children[0]
        return cur.keys[0], cur.values[0]

    def _fill_child(self, node: _BTreeNode, idx: int) -> None:
        t = self.t
        if idx > 0 and len(node.children[idx - 1].keys) >= t:
            self._borrow_from_prev(node, idx)
        elif idx < len(node.keys) and len(node.children[idx + 1].keys) >= t:
            self._borrow_from_next(node, idx)
        else:
            if idx < len(node.keys):
                self._merge_children(node, idx)
            else:
                self._merge_children(node, idx - 1)

    @staticmethod
    def _borrow_from_prev(node: _BTreeNode, idx: int) -> None:
        child = node.children[idx]
        sibling = node.children[idx - 1]
        child.keys.insert(0, node.keys[idx - 1])
        child.values.insert(0, node.values[idx - 1])
        if not child.leaf:
            child.children.insert(0, sibling.children.pop())
        node.keys[idx - 1] = sibling.keys.pop()
        node.values[idx - 1] = sibling.values.pop()

    @staticmethod
    def _borrow_from_next(node: _BTreeNode, idx: int) -> None:
        child = node.children[idx]
        sibling = node.children[idx + 1]
        child.keys.append(node.keys[idx])
        child.values.append(node.values[idx])
        if not child.leaf:
            child.children.append(sibling.children.pop(0))
        node.keys[idx] = sibling.keys.pop(0)
        node.values[idx] = sibling.values.pop(0)

    @staticmethod
    def _merge_children(node: _BTreeNode, idx: int) -> None:
        child = node.children[idx]
        sibling = node.children[idx + 1]
        child.keys.append(node.keys.pop(idx))
        child.values.append(node.values.pop(idx))
        child.keys.extend(sibling.keys)
        child.values.extend(sibling.values)
        if not child.leaf:
            child.children.extend(sibling.children)
        node.children.pop(idx + 1)

    def range_scan(self, lo: Any, hi: Any) -> list[tuple[Any, Any]]:
        lo_fam = self._key_family_of(lo)
        hi_fam = self._key_family_of(hi)
        if lo_fam != hi_fam:
            raise DRIError(
                f"Incompatible range_scan bounds: {type(lo).__name__} vs {type(hi).__name__}"
            )
        self._check_key_family(lo)
        if self._size == 0:
            return []
        out: list[tuple[Any, Any]] = []
        self._range_scan_node(self.root, lo, hi, out)
        return out

    def _range_scan_node(
        self, node: _BTreeNode, lo: Any, hi: Any, out: list[tuple[Any, Any]]
    ) -> None:
        i = 0
        while i < len(node.keys):
            if not node.leaf and node.keys[i] >= lo:
                self._range_scan_node(node.children[i], lo, hi, out)
            if lo <= node.keys[i] <= hi:
                out.append((node.keys[i], node.values[i]))
            if node.keys[i] > hi:
                return
            i += 1
        if not node.leaf:
            self._range_scan_node(node.children[i], lo, hi, out)

    def verify_invariants(self) -> bool:
        """Verify all B-tree structural invariants (sorted, occupancy, uniform depth)."""
        leaf_depths: set[int] = set()

        def check(
            node: _BTreeNode,
            depth: int,
            is_root: bool,
            min_bound: Any,
            max_bound: Any,
        ) -> bool:
            if len(node.keys) != len(node.values):
                return False
            if len(node.keys) > 2 * self.t - 1:
                return False
            if is_root and not node.leaf and len(node.keys) == 0:
                return False
            if not is_root and len(node.keys) < self.t - 1:
                return False
            for i in range(len(node.keys)):
                k = node.keys[i]
                if i > 0 and not (node.keys[i - 1] < k):
                    return False
                if min_bound is not None and not (k > min_bound):
                    return False
                if max_bound is not None and not (k < max_bound):
                    return False
            if node.leaf:
                leaf_depths.add(depth)
                return len(node.children) == 0
            if len(node.children) != len(node.keys) + 1:
                return False
            for idx, child in enumerate(node.children):
                lo = min_bound if idx == 0 else node.keys[idx - 1]
                hi = max_bound if idx == len(node.keys) else node.keys[idx]
                if not check(child, depth + 1, False, lo, hi):
                    return False
            return True

        ok = check(self.root, 0, True, None, None)
        return ok and len(leaf_depths) <= 1

    # --- Access Manager ISAM Compatibility Methods ---
    def add_key(self, key: str | bytes, drn: int, dupkey: bool = False) -> Any:
        if not isinstance(key, (str, bytes)):
            raise DRIError(f"add_key requires str or bytes key, got {type(key).__name__}")
        if drn <= 0:
            raise DRIError("52 CD: Illegal DRN% == 0")
        raw = key.encode("utf-8") if isinstance(key, str) else key
        if len(raw) > 48:
            raise DRIError("34 BB: Key length exceeds 48 bytes")
        self._check_key_family(key)
        actual_key: Any = key
        if dupkey:
            self._dup_seq = (self._dup_seq + 1) & 0xFFFF
            if isinstance(key, str):
                actual_key = f"{key}#{self._dup_seq:04x}"
            else:
                actual_key = raw + struct.pack(">H", self._dup_seq)
        self.insert(actual_key, drn)
        return actual_key

    def ser_key(self, prefix: str | bytes) -> tuple[Any, Any] | None:
        """Return first (key, value) >= prefix."""
        if isinstance(prefix, bytes):
            self._check_key_family(prefix)
            if self._size == 0:
                return None
            hi: Any = b"\xff" * 64
        elif isinstance(prefix, str):
            self._check_key_family(prefix)
            if self._size == 0:
                return None
            hi = "\uffff" * 64
        else:
            raise DRIError(f"ser_key prefix must be str or bytes, got {type(prefix).__name__}")
        res = self.range_scan(prefix, hi)
        return res[0] if res else None

    def lock_record(self, key: Any, owner: str) -> None:
        existing = self._locks.get(key)
        if existing is not None:
            ltype, lowner = existing
            if lowner != owner:
                raise LockConflictError(f"Record {key!r} already locked ({ltype}) by {lowner}")
        shared = self._shared_holders.get(key, set())
        if shared - {owner}:
            raise LockConflictError(f"Record {key!r} has shared locks by {sorted(shared - {owner})}")
        self._locks[key] = ("excl", owner)

    def unlock_record(self, key: Any, owner: str) -> bool:
        existing = self._locks.get(key)
        if existing is not None and existing[1] == owner:
            del self._locks[key]
            return True
        shared = self._shared_holders.get(key)
        if shared and owner in shared:
            shared.discard(owner)
            if not shared:
                del self._shared_holders[key]
            return True
        return False

    def set_lock(self, file_id: int, dlock: int, drn: int, owner: str = "zoe") -> int:
        """Access Manager SETLOK(0..4). Returns LOKCOD (0=ok, 1=rec conflict, 2=excl file)."""
        if dlock == 0:
            return 0
        flock = self._file_locks.get(file_id)
        if flock is not None and flock[1] != owner and flock[0] == 4:
            return 2
        if dlock == 4:
            if flock is not None and flock[1] != owner:
                return 2
            self._file_locks[file_id] = (4, owner)
            return 0
        if dlock == 3:
            if flock is not None and flock[0] == 4 and flock[1] != owner:
                return 2
            self._file_locks[file_id] = (3, owner)
            return 0
        rec_key = (file_id, drn)
        if dlock == 1:
            excl = self._locks.get(rec_key)
            if excl is not None and excl[1] != owner:
                return 1
            self._shared_holders.setdefault(rec_key, set()).add(owner)
            return 0
        if dlock == 2:
            try:
                self.lock_record(rec_key, owner)
                return 0
            except LockConflictError:
                return 1
        raise DRIError(f"Invalid SETLOK mode: {dlock}")

    def fre_lock(self, file_id: int, drn: int | None = None, owner: str = "zoe") -> None:
        if drn is None:
            flock = self._file_locks.get(file_id)
            if flock and flock[1] == owner:
                del self._file_locks[file_id]
        else:
            self.unlock_record((file_id, drn), owner)


# ---------------------------------------------------------------------------
# Concurrent DOS / FlexOS VCONSOLE
# ---------------------------------------------------------------------------

@dataclass
class VConsole:
    name: str
    cols: int = 80
    rows: int = 25
    parent_name: str | None = None
    view_row: int = 0
    view_col: int = 0
    view_rows: int = 25
    view_cols: int = 80
    pos_row: int = 0
    pos_col: int = 0
    status_line: str = ""
    cursor: tuple[int, int] = (0, 0)
    buffer: list[list[str]] = field(init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.cols, int) or isinstance(self.cols, bool) or self.cols <= 0:
            raise DRIError(f"VConsole cols must be a positive integer, got {self.cols!r}")
        if not isinstance(self.rows, int) or isinstance(self.rows, bool) or self.rows <= 0:
            raise DRIError(f"VConsole rows must be a positive integer, got {self.rows!r}")
        self.view_rows = max(1, min(self.view_rows, self.rows))
        self.view_cols = max(1, min(self.view_cols, self.cols))
        self.buffer = [[" " for _ in range(self.cols)] for _ in range(self.rows)]

    def clear(self) -> None:
        for r in range(self.rows):
            for c in range(self.cols):
                self.buffer[r][c] = " "
        self.cursor = (0, 0)

    def write(self, text: str) -> None:
        r, c = self.cursor
        for ch in text:
            if ch == "\r":
                c = 0
            elif ch == "\n":
                r += 1
                c = 0
                if r >= self.rows:
                    self._scroll_up()
                    r = self.rows - 1
            else:
                if c >= self.cols:
                    r += 1
                    c = 0
                    if r >= self.rows:
                        self._scroll_up()
                        r = self.rows - 1
                self.buffer[r][c] = ch
                c += 1
        self.cursor = (r, c)

    def _scroll_up(self) -> None:
        self.buffer.pop(0)
        self.buffer.append([" " for _ in range(self.cols)])

    def read_screen(self) -> str:
        return "\n".join("".join(row).rstrip() for row in self.buffer)

    def read_viewport(self) -> str:
        lines: list[str] = []
        r0 = max(0, self.view_row)
        r1 = min(self.rows, r0 + self.view_rows)
        c0 = max(0, self.view_col)
        c1 = min(self.cols, c0 + self.view_cols)
        for r in range(r0, r1):
            lines.append("".join(self.buffer[r][c0:c1]).rstrip())
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# SID Symbolic Instruction Debugger
# ---------------------------------------------------------------------------

class SIDDebugger:
    """DRI SID symbolic debugger: max 8 pass points, 256-step trace, 64-bin hist."""

    MAX_PASS_POINTS = 8
    MAX_TRACE_LEN = 256
    HIST_BINS = 64

    def __init__(self, hist_low: int = 0x0000, hist_high: int = 0x1000) -> None:
        self.symbols: dict[str, int] = {}
        self.addr_to_sym: dict[int, str] = {}
        self.pass_points: dict[int, int] = {}  # addr -> remaining count (1..255)
        self.trace_ring: deque[dict[str, Any]] = deque(maxlen=self.MAX_TRACE_LEN)
        self.hist_low = hist_low
        self.hist_high = max(hist_low + self.HIST_BINS, hist_high)
        self._hist_counts: list[int] = [0] * self.HIST_BINS
        self._step_counter: int = 0

    def add_symbol(self, name: str, addr: int) -> None:
        self.symbols[name] = addr
        self.addr_to_sym[addr] = name

    def resolve_symbol(self, name_or_addr: str | int) -> int:
        if isinstance(name_or_addr, int):
            return name_or_addr
        if name_or_addr in self.symbols:
            return self.symbols[name_or_addr]
        if name_or_addr.startswith(".") and name_or_addr[1:] in self.symbols:
            return self.symbols[name_or_addr[1:]]
        try:
            return int(name_or_addr, 16) if name_or_addr.startswith("0x") else int(name_or_addr)
        except ValueError as exc:
            raise DRIError(f"Unknown SID symbol: {name_or_addr!r}") from exc

    def set_breakpoint(self, addr_or_sym: str | int, count: int = 1) -> int:
        addr = self.resolve_symbol(addr_or_sym)
        if addr not in self.pass_points and len(self.pass_points) >= self.MAX_PASS_POINTS:
            raise DRIError("SID maximum of 8 pass points reached")
        if not (1 <= count <= 255):
            raise DRIError("SID pass point count must be in 1..255")
        self.pass_points[addr] = count
        return addr

    def clear_breakpoint(self, addr_or_sym: str | int) -> bool:
        addr = self.resolve_symbol(addr_or_sym)
        return self.pass_points.pop(addr, None) is not None

    def step_trace(self, pc_sequence: Iterable[int | tuple[int, str]]) -> dict[str, Any]:
        """Execute/trace a sequence of PC addresses or (pc, opcode) pairs."""
        breaks: list[dict[str, Any]] = []
        steps_run = 0
        for item in pc_sequence:
            if isinstance(item, tuple):
                pc, opcode = int(item[0]), str(item[1])
            else:
                pc, opcode = int(item), "NOP"
            self._step_counter += 1
            steps_run += 1
            sym = self.addr_to_sym.get(pc, "")
            self.trace_ring.append(
                {
                    "step": self._step_counter,
                    "addr": pc,
                    "opcode": opcode,
                    "sym": sym,
                }
            )
            # Update 64-bin execution histogram
            if self.hist_low <= pc < self.hist_high:
                span = self.hist_high - self.hist_low
                bin_idx = min(
                    self.HIST_BINS - 1,
                    ((pc - self.hist_low) * self.HIST_BINS) // max(1, span),
                )
                self._hist_counts[bin_idx] += 1

            # Check pass points
            if pc in self.pass_points:
                remaining = self.pass_points[pc]
                if remaining <= 1:
                    breaks.append({"addr": pc, "sym": sym, "step": self._step_counter, "pass": 1})
                    break
                self.pass_points[pc] = remaining - 1
        return {"steps_run": steps_run, "breaks": breaks}

    def get_traceback(self) -> list[dict[str, Any]]:
        """Return trace entries most-recent-first (matching SID C.DISPLAY)."""
        return list(reversed(self.trace_ring))

    def get_histogram(self, bin_size: int | None = None) -> dict[int, int]:
        """Return 64-bin histogram keyed by bucket base address."""
        span = max(self.HIST_BINS, self.hist_high - self.hist_low)
        step = bin_size if bin_size is not None else max(1, span // self.HIST_BINS)
        return {
            self.hist_low + i * step: self._hist_counts[i]
            for i in range(self.HIST_BINS)
        }

    def render_histogram(self) -> str:
        max_cnt = max(self._hist_counts) if self._hist_counts else 0
        hist = self.get_histogram()
        lines: list[str] = []
        for addr, cnt in hist.items():
            if cnt == 0:
                continue
            stars = max(1, int(round((cnt / max_cnt) * 64))) if max_cnt > 0 else 0
            lines.append(f"{addr:04X}: {'*' * stars} ({cnt})")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# CP/NET Bus (NDOS / SNIOS 5-byte Framed Messaging)
# ---------------------------------------------------------------------------

CPNET_STS_ACTIVE = 0x10
CPNET_STS_RCVERR = 0x02
CPNET_STS_SENDERR = 0x01


class CPNetBus:
    """CP/NET 5-byte framed [FMT, DID, SID, FNC, SIZ] + MSG(1..256B) bus."""

    def __init__(self) -> None:
        self.nodes: dict[int, str] = {}
        self.inboxes: dict[int, deque[bytes]] = {}
        self.drive_maps: dict[int, dict[str, int]] = {}  # client_id -> {"A": server_id}
        self.status: dict[int, int] = {}

    def register_node(self, node_id: int, name: str) -> None:
        if not (0 <= node_id <= 255):
            raise DRIError("CP/NET node_id must be in 0..255")
        self.nodes[node_id] = name
        self.inboxes.setdefault(node_id, deque())
        self.drive_maps.setdefault(node_id, {})
        self.status[node_id] = CPNET_STS_ACTIVE

    def map_drive(self, client_id: int, drive: str, server_id: int) -> None:
        if client_id not in self.nodes or server_id not in self.nodes:
            raise DRIError("Both client and server nodes must be registered")
        d = drive.strip().rstrip(":").upper()
        if len(d) != 1 or not ("A" <= d <= "P"):
            raise DRIError("CP/NET drive must be A..P")
        self.drive_maps[client_id][d] = server_id

    @staticmethod
    def pack_frame(fmt: int, did: int, sid: int, fnc: int, payload: bytes) -> bytes:
        if not (1 <= len(payload) <= 256):
            raise DRIError("CP/NET payload size must be 1..256 bytes")
        siz = len(payload) - 1
        return struct.pack("5B", fmt & 0xFF, did & 0xFF, sid & 0xFF, fnc & 0xFF, siz) + payload

    @staticmethod
    def unpack_frame(raw: bytes) -> dict[str, Any]:
        if len(raw) < 6:
            raise DRIError("Truncated CP/NET frame")
        fmt, did, sid, fnc, siz = struct.unpack_from("5B", raw, 0)
        expected_len = siz + 1
        msg = raw[5 : 5 + expected_len]
        if len(msg) != expected_len:
            raise DRIError("CP/NET frame length mismatch")
        return {"fmt": fmt, "did": did, "sid": sid, "fnc": fnc, "siz": siz, "payload": msg}

    def send_msg(
        self, src: int, dst: int, payload: bytes | str, fnc: int = 0, fmt: int = 0
    ) -> bytes:
        if src not in self.nodes or dst not in self.nodes:
            if src in self.status:
                self.status[src] |= CPNET_STS_SENDERR
            raise DRIError(f"Unregistered CP/NET node ({src} -> {dst})")
        raw_payload = payload.encode("utf-8") if isinstance(payload, str) else payload
        frame = self.pack_frame(fmt, dst, src, fnc, raw_payload)
        self.inboxes[dst].append(frame)
        return frame

    def broadcast(self, src: int, payload: bytes | str, fnc: int = 255) -> int:
        if src not in self.nodes:
            raise DRIError(f"Unregistered CP/NET source node {src}")
        count = 0
        for dst in list(self.nodes.keys()):
            if dst != src:
                self.send_msg(src, dst, payload, fnc=fnc, fmt=1)
                count += 1
        return count

    def poll_inbox(self, node_id: int) -> list[dict[str, Any]]:
        if node_id not in self.inboxes:
            raise DRIError(f"Unregistered CP/NET node {node_id}")
        out: list[dict[str, Any]] = []
        q = self.inboxes[node_id]
        while q:
            out.append(self.unpack_frame(q.popleft()))
        return out


# ---------------------------------------------------------------------------
# EA IFF-85 Big-Endian Chunk Codec
# ---------------------------------------------------------------------------

def iff_encode(
    form_type: str, chunks: list[tuple[str, bytes]], container: str = "FORM"
) -> bytes:
    """Encode an EA IFF-85 FORM/LIST/CAT container with odd-length 0x00 padding."""
    if len(container) != 4 or len(form_type) != 4:
        raise DRIError("IFF container and form_type must be 4 ASCII characters")
    body = bytearray(form_type.encode("ascii"))
    for ck_id, ck_data in chunks:
        if len(ck_id) != 4:
            raise DRIError(f"IFF chunk ID must be 4 ASCII chars, got {ck_id!r}")
        body.extend(ck_id.encode("ascii"))
        body.extend(struct.pack(">I", len(ck_data)))
        body.extend(ck_data)
        if len(ck_data) & 1:
            body.append(0)
    return container.encode("ascii") + struct.pack(">I", len(body)) + bytes(body)


def iff_decode(blob: bytes) -> tuple[str, list[tuple[str, bytes]]]:
    """Decode an EA IFF-85 FORM/LIST/CAT container into (form_type, [(ckID, data)])."""
    if len(blob) < 12:
        raise DRIError("IFF blob shorter than 12-byte container header")
    container = blob[0:4].decode("ascii", errors="replace")
    if container not in ("FORM", "LIST", "CAT "):
        raise DRIError(f"Unsupported IFF container {container!r}")
    total_size = struct.unpack_from(">I", blob, 4)[0]
    if total_size < 4:
        raise DRIError("Invalid IFF container size (< 4 bytes)")
    if 8 + total_size > len(blob):
        raise DRIError("Truncated IFF container body")
    form_type = blob[8:12].decode("ascii", errors="replace")
    pos = 12
    end = 8 + total_size
    chunks: list[tuple[str, bytes]] = []
    while pos < end:
        if pos + 8 > end:
            raise DRIError("Truncated IFF chunk header")
        ck_id = blob[pos : pos + 4].decode("ascii", errors="replace")
        ck_size = struct.unpack_from(">I", blob, pos + 4)[0]
        pos += 8
        if pos + ck_size > end:
            raise DRIError(f"Truncated IFF chunk payload for {ck_id!r}")
        data = blob[pos : pos + ck_size]
        pos += ck_size
        if ck_size & 1:
            if pos >= end:
                raise DRIError(f"Missing even-alignment pad byte after odd chunk {ck_id!r}")
            pos += 1
        chunks.append((ck_id, data))
    return form_type, chunks


# ---------------------------------------------------------------------------
# Unified DRIEnvironment
# ---------------------------------------------------------------------------

class DRIEnvironment:
    """Unified DRI OS Environment: DEFINE, RWED, LOCK, VCONSOLE, ISAM, SID, CP/NET, ARexx."""

    MAX_DEFINE_DEPTH = 99
    MAX_VCONSOLES = 255

    def __init__(self) -> None:
        self.procdef: dict[str, str] = {}
        self.sysdef: dict[str, str] = {}
        self.fsw_table: dict[str, dict[str, Any]] = {}
        self.byte_locks: dict[str, list[tuple[int, int, str, int]]] = {}
        self.vconsoles: dict[str, VConsole] = {}
        self.vconsole_order: list[str] = []
        self.active_vconsole: str | None = None
        self.isam = AccessManagerISAM(order=4)
        self.sid = SIDDebugger()
        self.cpnet = CPNetBus()
        self.rexx_ports: dict[str, Callable[[str, dict[str, Any]], Any]] = {}

    # --- FlexOS DEFINE (up to 99 iterations; error at 100) ---
    def define_prefix(
        self, alias: str, target: str | None, table: str = "PROCDEF"
    ) -> None:
        lname = alias.strip().rstrip(":")
        if not lname or len(lname) > 10:
            raise DRIError("DEFINE alias must be 1..10 characters")
        if any(ch in lname for ch in ("*", "?", "/", "\\")):
            raise DRIError(f"Illegal character in DEFINE alias {alias!r}")

        tbl = self.procdef if table.upper() == "PROCDEF" else self.sysdef
        if target is None:
            tbl.pop(lname, None)
            return
        if len(target) > 128:
            raise DRIError("DEFINE prefix exceeds 128 characters")
        if target.strip().rstrip(":") == lname:
            raise DRIError(f"Self-referential DEFINE forbidden for {lname!r}")
        tbl[lname] = target

    def _lookup_define(self, lname: str) -> str | None:
        if lname in self.procdef:
            return self.procdef[lname]
        return self.sysdef.get(lname)

    def resolve_path(self, logical_path: str, literal: bool = False) -> str:
        path = logical_path
        if ":" not in path:
            if self._lookup_define("default") is not None:
                path = f"default:{path}"
        if literal:
            if ":" in path:
                prefix, rest = path.split(":", 1)
                resolved = self._lookup_define(prefix)
                if resolved is not None:
                    return f"{resolved}{rest}"
            return path

        for _ in range(self.MAX_DEFINE_DEPTH):
            if ":" not in path:
                return path
            prefix, rest = path.split(":", 1)
            target = self._lookup_define(prefix)
            if target is None:
                return path
            if target.endswith((":", "/", "\\")) or not rest:
                path = f"{target}{rest}"
            else:
                path = f"{target}/{rest}"

        # On step 100, check if another expansion would still occur
        if ":" in path:
            prefix, _ = path.split(":", 1)
            if self._lookup_define(prefix) is not None:
                raise DRIError("DEFINE recursion limit (99) exceeded")
        return path

    # --- FlexOS 16-bit RWED File Security Word & F_LOCK ---
    @staticmethod
    def encode_rwed(owner: str = "RWED", group: str = "RE", world: str = "R") -> int:
        def nibble(spec: str) -> int:
            val = 0
            s = spec.upper()
            if "R" in s:
                val |= 0x8
            if "W" in s:
                val |= 0x4
            if "E" in s:
                val |= 0x2
            if "D" in s:
                val |= 0x1
            return val

        return (nibble(world) << 8) | (nibble(group) << 4) | nibble(owner)

    def set_rwed(
        self,
        resource: str,
        rwed_word: int,
        owner: str = "zoe",
        group: str = "sisters",
        read_only: bool = False,
    ) -> None:
        self.fsw_table[resource] = {
            "fsw": rwed_word & 0x0FFF,
            "owner": owner,
            "group": group,
            "read_only": read_only,
        }

    def check_access(
        self,
        resource: str,
        actor: str,
        group: str,
        op: str,
        reduced_access: bool = False,
    ) -> bool:
        if actor == "root":
            return True
        entry = self.fsw_table.get(resource)
        if entry is None:
            return True
        if entry["read_only"] and any(c in op.upper() for c in ("W", "D")):
            return False

        fsw = entry["fsw"]
        if actor == entry["owner"]:
            nibble = fsw & 0xF
        elif group == entry["group"]:
            nibble = (fsw >> 4) & 0xF
        else:
            nibble = (fsw >> 8) & 0xF

        req = 0
        for ch in op.upper():
            if ch == "R":
                req |= 0x8
            elif ch == "W":
                req |= 0x4
            elif ch == "E":
                req |= 0x2
            elif ch == "D":
                req |= 0x1
        if req == 0:
            return False
        if reduced_access:
            return (nibble & req) != 0
        return (nibble & req) == req

    def require_access(
        self, resource: str, actor: str, group: str, op: str, reduced_access: bool = False
    ) -> None:
        if not self.check_access(resource, actor, group, op, reduced_access=reduced_access):
            raise PermissionErrorDRI(
                f"Access denied on {resource!r} for {actor}:{group} op={op!r}"
            )

    def lock_range(
        self,
        file_id: str,
        offset: int,
        length: int,
        owner: str,
        mode: int = 1,
        record_size: int = 1,
    ) -> None:
        if offset < 0 or length <= 0:
            raise DRIError("Invalid byte-range lock bounds")
        if record_size > 1 and (offset % record_size != 0 or length % record_size != 0):
            raise DRIError("Lock offset/length must align to record_size")
        end = offset + length
        locks = self.byte_locks.setdefault(file_id, [])
        for l_off, l_end, l_owner, l_mode in locks:
            if l_owner == owner:
                continue
            if not (end <= l_off or offset >= l_end):
                # Conflict if either lock is exclusive (mode 1 or 2)
                if mode in (1, 2) or l_mode in (1, 2):
                    raise LockConflictError(
                        f"Range [{offset}, {end}) on {file_id!r} conflicts with {l_owner}"
                    )
        locks.append((offset, end, owner, mode))

    def unlock_range(self, file_id: str, offset: int, length: int, owner: str) -> int:
        end = offset + length
        locks = self.byte_locks.get(file_id, [])
        before = len(locks)
        self.byte_locks[file_id] = [
            item
            for item in locks
            if not (item[2] == owner and item[0] == offset and item[1] == end)
        ]
        return before - len(self.byte_locks[file_id])

    # --- VCONSOLE (up to 255 virtual screens) ---
    def open_vconsole(
        self,
        name: str | None = None,
        cols: int = 80,
        rows: int = 25,
        parent_name: str | None = None,
        view_row: int = 0,
        view_col: int = 0,
        pos_row: int = 0,
        pos_col: int = 0,
    ) -> VConsole:
        if len(self.vconsoles) >= self.MAX_VCONSOLES:
            raise DRIError("Maximum 255 VCONSOLE screens reached")
        if name is None:
            idx = len(self.vconsoles)
            name = f"vc{idx:03d}"
            while name in self.vconsoles:
                idx += 1
                name = f"vc{idx:03d}"
        if name in self.vconsoles:
            raise DRIError(f"VCONSOLE {name!r} already exists")
        if parent_name is not None and parent_name not in self.vconsoles:
            raise DRIError(f"Parent VCONSOLE {parent_name!r} does not exist")
        vc = VConsole(
            name=name,
            cols=cols,
            rows=rows,
            parent_name=parent_name,
            view_row=view_row,
            view_col=view_col,
            pos_row=pos_row,
            pos_col=pos_col,
        )
        self.vconsoles[name] = vc
        self.vconsole_order.append(name)
        self.active_vconsole = name
        return vc

    def switch_vconsole(self, name: str) -> VConsole:
        if name not in self.vconsoles:
            raise DRIError(f"Unknown VCONSOLE {name!r}")
        self.active_vconsole = name
        return self.vconsoles[name]

    def order_vconsole(self, name: str, to_top: bool = True) -> list[str]:
        """Reorder sibling consoles without ever placing a parent above its child."""
        if name not in self.vconsoles:
            raise DRIError(f"Unknown VCONSOLE {name!r}")
        vc = self.vconsoles[name]
        if to_top:
            # Verify no children exist below/above that would violate parent < child
            has_children = any(c.parent_name == name for c in self.vconsoles.values())
            if has_children:
                raise DRIError(f"Cannot order parent VCONSOLE {name!r} above its children")
            self.vconsole_order.remove(name)
            self.vconsole_order.append(name)
        else:
            if vc.parent_name is not None:
                parent_idx = self.vconsole_order.index(vc.parent_name)
                self.vconsole_order.remove(name)
                self.vconsole_order.insert(parent_idx + 1, name)
            else:
                self.vconsole_order.remove(name)
                self.vconsole_order.insert(0, name)
        return list(self.vconsole_order)

    # --- ARexx-Style IPC Command Port ---
    def register_port(
        self, app_name: str, handler: Callable[[str, dict[str, Any]], Any]
    ) -> None:
        self.rexx_ports[app_name.upper()] = handler

    def unregister_port(self, app_name: str) -> None:
        self.rexx_ports.pop(app_name.upper(), None)

    def ipc_send(
        self,
        target_app: str,
        command: str,
        payload: dict[str, Any] | None = None,
        want_result: bool = True,
    ) -> dict[str, Any]:
        key = target_app.upper()
        handler = self.rexx_ports.get(key)
        if handler is None:
            return {
                "ok": False,
                "rc": 10,
                "status": "ERROR",
                "error": f"ARexx port {target_app!r} not found",
                "result": None,
            }
        try:
            res = handler(command, dict(payload or {}))
            if isinstance(res, dict):
                raw_rc = res.get("rc")
                has_nonzero_rc = (
                    isinstance(raw_rc, int)
                    and not isinstance(raw_rc, bool)
                    and raw_rc != 0
                )
                if res.get("ok") is False or has_nonzero_rc:
                    rc = raw_rc if has_nonzero_rc else 5
                    return {
                        "ok": False,
                        "rc": rc,
                        "status": "ERROR",
                        "error": str(
                            res.get(
                                "error",
                                f"ARexx handler {target_app!r} returned failure",
                            )
                        ),
                        "result": res if want_result else None,
                    }
            return {
                "ok": True,
                "rc": 0,
                "status": "OK",
                "result": res if want_result else None,
            }
        except Exception as exc:
            return {
                "ok": False,
                "rc": 20,
                "status": "ERROR",
                "error": str(exc),
                "result": None,
            }

    # --- Convenience IFF methods on DRIEnvironment ---
    @staticmethod
    def iff_encode(
        form_type: str, chunks: list[tuple[str, bytes]], container: str = "FORM"
    ) -> bytes:
        return iff_encode(form_type, chunks, container=container)

    @staticmethod
    def iff_decode(blob: bytes) -> tuple[str, list[tuple[str, bytes]]]:
        return iff_decode(blob)
