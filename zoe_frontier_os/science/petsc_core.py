"""From-scratch PETSc-inspired Scientific Computing Suite (Feature F21).

Pure Python 3.14 stdlib + zoe_frontier_os.{core,presentation} implementation of:
- IS (general, stride, block, permutations, gather/scatter, union/difference)
- Vec (L1/L2/Linf norms, dot, axpy/aypx, pointwise ops, ghost_update, int/slice)
- Mat (CSR/AIJ with MatAssemblyBegin/End, dense/tridiagonal, MatShell, transpose)
- DMDA (1D/2D structured grids, ghost padding, Dirichlet/Neumann, VDI heatmap)
- DMPlex (stratified Hasse-diagram DAG, cone/support/transitive closure, P1 FEM)
- PC (none, jacobi with safe zero-diag fallback, sor/gs, ILU(0), two-grid MG)
- KSP (CG, restarted Arnoldi+Givens GMRES, BiCGSTAB, Richardson, monitors)
- SNES (Newton-Raphson + Armijo backtracking line search + central FD Jacobian)
- TS (euler, rk2, rk4, beuler, cn with RHS & DAE ifunction modes)
- Tao (gd, lmvm two-loop L-BFGS, blmvm bound-constrained projected L-BFGS)
- PetscOptions, built-in PDE/ODE/Opt benchmarks, Graph/VDI/IFF hooks
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import json
import math
import shlex
from typing import Any, Callable, Iterable, Sequence

from zoe_frontier_os import EPISTEMIC_INVARIANTS
from zoe_frontier_os.core.dri_os import DRIEnvironment
from zoe_frontier_os.core.vdi import (
    ALI_CENTER,
    ALI_LEFT,
    ALI_TOP,
    FIS_HOLLOW,
    FIS_SOLID,
    LT_SOLID,
    MD_REPLACE,
    VDIWorkstation,
)
from zoe_frontier_os.presentation.graph import GraphDocument


INSERT_VALUES = "insert"
ADD_VALUES = "add"

KSP_CONVERGED_RTOL = "KSP_CONVERGED_RTOL"
KSP_CONVERGED_ATOL = "KSP_CONVERGED_ATOL"
KSP_DIVERGED_DTOL = "KSP_DIVERGED_DTOL"
KSP_DIVERGED_ITS = "KSP_DIVERGED_ITS"
KSP_DIVERGED_BREAKDOWN = "KSP_DIVERGED_BREAKDOWN"

SNES_CONVERGED_FNORM_RELATIVE = "SNES_CONVERGED_FNORM_RELATIVE"
SNES_CONVERGED_FNORM_ABS = "SNES_CONVERGED_FNORM_ABS"
SNES_CONVERGED_SNORM_RELATIVE = "SNES_CONVERGED_SNORM_RELATIVE"
SNES_DIVERGED_MAX_IT = "SNES_DIVERGED_MAX_IT"
SNES_DIVERGED_LINE_SEARCH = "SNES_DIVERGED_LINE_SEARCH"
SNES_DIVERGED_LINEAR_SOLVE = "SNES_DIVERGED_LINEAR_SOLVE"
SNES_DIVERGED_FNORM_NAN = "SNES_DIVERGED_FNORM_NAN"

TS_CONVERGED_TIME = "TS_CONVERGED_TIME"
TS_DIVERGED_NONLINEAR_SOLVE = "TS_DIVERGED_NONLINEAR_SOLVE"
TS_DIVERGED_STEP_REJECTED = "TS_DIVERGED_STEP_REJECTED"
TS_DIVERGED_MAX_STEPS = "TS_DIVERGED_MAX_STEPS"

TAO_CONVERGED_GATOL = "TAO_CONVERGED_GATOL"
TAO_CONVERGED_FATOL = "TAO_CONVERGED_FATOL"
TAO_DIVERGED_MAXITS = "TAO_DIVERGED_MAXITS"
TAO_DIVERGED_NAN = "TAO_DIVERGED_NAN"
TAO_DIVERGED_LS_FAILURE = "TAO_DIVERGED_LS_FAILURE"


def _is_int_not_bool(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _as_float_list(seq: Vec | Sequence[float]) -> list[float]:
    if isinstance(seq, Vec):
        return list(seq._data)
    if isinstance(seq, (str, bytes, bytearray)):
        raise ValueError("Expected numeric sequence, not string or bytes")
    return [float(x) for x in seq]


# ---------------------------------------------------------------------------
# IS: Index Sets & Permutations
# ---------------------------------------------------------------------------

class IS:
    """Immutable ordered integer index set inspired by PETSc IS."""

    def __init__(self, indices: Sequence[int], size: int | None = None) -> None:
        if isinstance(indices, (str, bytes, bytearray)):
            raise ValueError("IS indices must be a sequence of integers")
        if size is not None:
            if not _is_int_not_bool(size) or size < 0:
                raise ValueError(f"IS size must be a non-negative integer, got {size!r}")
        validated: list[int] = []
        for idx in indices:
            if not _is_int_not_bool(idx):
                raise ValueError(f"IS index must be an integer, got {idx!r}")
            if idx < 0:
                raise ValueError(f"IS index must be non-negative, got {idx}")
            if size is not None and idx >= size:
                raise IndexError(f"IS index {idx} out of bounds for size {size}")
            validated.append(idx)
        self._indices: tuple[int, ...] = tuple(validated)
        self._size = size

    @classmethod
    def general(cls, indices: Sequence[int], size: int | None = None) -> "IS":
        return cls(indices, size=size)

    @classmethod
    def stride(cls, n: int, first: int = 0, step: int = 1, size: int | None = None) -> "IS":
        if not _is_int_not_bool(n) or n < 0:
            raise ValueError(f"Stride count n must be >= 0, got {n!r}")
        if not _is_int_not_bool(first) or not _is_int_not_bool(step):
            raise ValueError("Stride first and step must be integers")
        return cls([first + i * step for i in range(n)], size=size)

    @classmethod
    def block(cls, block_size: int, indices: Sequence[int], size: int | None = None) -> "IS":
        if not _is_int_not_bool(block_size) or block_size <= 0:
            raise ValueError(f"Block size must be positive integer, got {block_size!r}")
        expanded: list[int] = []
        for b in indices:
            if not _is_int_not_bool(b) or b < 0:
                raise ValueError(f"Block index must be non-negative integer, got {b!r}")
            base = b * block_size
            for k in range(block_size):
                expanded.append(base + k)
        return cls(expanded, size=size)

    def __len__(self) -> int:
        return len(self._indices)

    def __iter__(self):
        return iter(self._indices)

    def __getitem__(self, idx: int | slice) -> int | "IS":
        if isinstance(idx, slice):
            return IS(self._indices[idx], size=self._size)
        return self._indices[idx]

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, IS):
            return False
        return self._indices == other._indices

    def __repr__(self) -> str:
        return f"IS({list(self._indices)!r})"

    def to_list(self) -> list[int]:
        return list(self._indices)

    def contains(self, idx: int) -> bool:
        return _is_int_not_bool(idx) and idx in self._indices

    def is_permutation(self) -> bool:
        n = len(self._indices)
        seen = set(self._indices)
        return len(seen) == n and all(0 <= x < n for x in seen)

    def invert_permutation(self) -> "IS":
        if not self.is_permutation():
            raise ValueError("IS is not a bijection on 0..n-1; cannot invert")
        n = len(self._indices)
        inv = [0] * n
        for i, p in enumerate(self._indices):
            inv[p] = i
        return IS(inv, size=n)

    def gather(self, vec: "Vec") -> "Vec":
        n = len(vec)
        out: list[float] = []
        for idx in self._indices:
            if idx < 0 or idx >= n:
                raise IndexError(f"Gather index {idx} out of range [0, {n})")
            out.append(vec[idx])
        return Vec(out)

    def scatter(self, src: "Vec", dst: "Vec", mode: str = INSERT_VALUES) -> "Vec":
        if len(src) != len(self._indices):
            raise ValueError(
                f"Scatter length mismatch: src has {len(src)} elements, IS has {len(self._indices)}"
            )
        n = len(dst)
        m = str(mode).lower()
        if m not in (INSERT_VALUES, ADD_VALUES):
            raise ValueError(f"Unsupported scatter mode {mode!r}")
        for pos, val in zip(self._indices, src):
            if pos < 0 or pos >= n:
                raise IndexError(f"Scatter index {pos} out of range [0, {n})")
            if m == ADD_VALUES:
                dst[pos] = dst[pos] + val
            else:
                dst[pos] = val
        return dst

    def union(self, other: "IS") -> "IS":
        seen: set[int] = set()
        merged: list[int] = []
        for x in (*self._indices, *other._indices):
            if x not in seen:
                seen.add(x)
                merged.append(x)
        return IS(merged)

    def difference(self, other: "IS") -> "IS":
        excl = set(other._indices)
        return IS([x for x in self._indices if x not in excl])


# ---------------------------------------------------------------------------
# Vec: Dense Vector Algebra, Norms & Ghost Values
# ---------------------------------------------------------------------------

class Vec:
    """Sequential/ghosted floating-point vector inspired by PETSc Vec."""

    def __init__(self, values: Sequence[float] | "Vec", ghost_size: int = 0) -> None:
        if isinstance(values, Vec):
            self._data: list[float] = list(values._data)
            self._ghosts: list[float] = (
                list(values._ghosts) if ghost_size == 0 else [0.0] * int(ghost_size)
            )
        else:
            if isinstance(values, (str, bytes, bytearray)):
                raise ValueError("Vec values must be a numeric sequence")
            self._data = [float(x) for x in values]
            if not _is_int_not_bool(ghost_size) or ghost_size < 0:
                raise ValueError(f"ghost_size must be >= 0, got {ghost_size!r}")
            self._ghosts = [0.0] * ghost_size

    @classmethod
    def zeros(cls, n: int, ghost_size: int = 0) -> "Vec":
        if not _is_int_not_bool(n) or n < 0:
            raise ValueError(f"Vec size must be a non-negative integer, got {n!r}")
        return cls([0.0] * n, ghost_size=ghost_size)

    @classmethod
    def ones(cls, n: int, ghost_size: int = 0) -> "Vec":
        if not _is_int_not_bool(n) or n < 0:
            raise ValueError(f"Vec size must be a non-negative integer, got {n!r}")
        return cls([1.0] * n, ghost_size=ghost_size)

    def __len__(self) -> int:
        return len(self._data)

    def __iter__(self):
        return iter(self._data)

    def __getitem__(self, idx: int | slice) -> float | "Vec":
        if isinstance(idx, slice):
            return Vec(self._data[idx])
        return self._data[idx]

    def __setitem__(self, idx: int | slice, val: float | Sequence[float]) -> None:
        if isinstance(idx, slice):
            vals = _as_float_list(val)  # type: ignore[arg-type]
            self._data[idx] = vals
        else:
            self._data[idx] = float(val)  # type: ignore[arg-type]

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Vec):
            return False
        return self._data == other._data

    def __repr__(self) -> str:
        return f"Vec({self._data!r})"

    def copy(self) -> "Vec":
        v = Vec(self._data)
        v._ghosts = list(self._ghosts)
        return v

    def to_list(self) -> list[float]:
        return list(self._data)

    @property
    def ghosts(self) -> list[float]:
        return list(self._ghosts)

    def ghost_update(
        self,
        ghost_values: Sequence[float] | dict[int, float] | None = None,
        mode: str = INSERT_VALUES,
    ) -> "Vec":
        m = str(mode).lower()
        if m not in (INSERT_VALUES, ADD_VALUES):
            raise ValueError(f"Invalid ghost_update mode {mode!r}")
        if ghost_values is None:
            return self
        if isinstance(ghost_values, dict):
            for k, val in ghost_values.items():
                if 0 <= k < len(self._ghosts):
                    self._ghosts[k] = (
                        self._ghosts[k] + float(val) if m == ADD_VALUES else float(val)
                    )
                elif 0 <= k < len(self._data) and m == ADD_VALUES:
                    self._data[k] += float(val)
        else:
            vals = _as_float_list(ghost_values)
            if len(vals) != len(self._ghosts):
                raise ValueError(
                    f"Ghost update size mismatch: expected {len(self._ghosts)}, got {len(vals)}"
                )
            for i, val in enumerate(vals):
                self._ghosts[i] = (
                    self._ghosts[i] + val if m == ADD_VALUES else val
                )
        return self

    def _check_len(self, other: "Vec | Sequence[float]", op: str) -> list[float]:
        ov = _as_float_list(other)
        if len(ov) != len(self._data):
            raise ValueError(
                f"Vec dimension mismatch in {op}: {len(self._data)} != {len(ov)}"
            )
        return ov

    def norm(self, ord: str | int | float = 2) -> float:
        if not self._data:
            return 0.0
        if ord in (2, "2", "l2", "L2"):
            return math.sqrt(sum(x * x for x in self._data))
        if ord in (1, "1", "l1", "L1"):
            return sum(abs(x) for x in self._data)
        if ord in ("inf", "linf", "Linf", "LINF", math.inf):
            return max(abs(x) for x in self._data)
        raise ValueError(f"Unsupported norm type {ord!r}")

    def dot(self, other: "Vec | Sequence[float]") -> float:
        ov = self._check_len(other, "dot")
        return sum(a * b for a, b in zip(self._data, ov))

    def axpy(self, alpha: float, x: "Vec | Sequence[float]") -> "Vec":
        xv = self._check_len(x, "axpy")
        a = float(alpha)
        for i in range(len(self._data)):
            self._data[i] += a * xv[i]
        return self

    def aypx(self, alpha: float, x: "Vec | Sequence[float]") -> "Vec":
        xv = self._check_len(x, "aypx")
        a = float(alpha)
        for i in range(len(self._data)):
            self._data[i] = xv[i] + a * self._data[i]
        return self

    def scale(self, alpha: float) -> "Vec":
        a = float(alpha)
        for i in range(len(self._data)):
            self._data[i] *= a
        return self

    def pointwise_mult(self, other: "Vec | Sequence[float]") -> "Vec":
        ov = self._check_len(other, "pointwise_mult")
        return Vec([a * b for a, b in zip(self._data, ov)])

    def pointwise_divide(self, other: "Vec | Sequence[float]") -> "Vec":
        ov = self._check_len(other, "pointwise_divide")
        out: list[float] = []
        for a, b in zip(self._data, ov):
            if b == 0.0:
                raise ZeroDivisionError("Zero denominator in Vec.pointwise_divide")
            out.append(a / b)
        return Vec(out)

    def abs(self) -> "Vec":
        return Vec([abs(x) for x in self._data])

    def max(self) -> float:
        if not self._data:
            raise ValueError("Cannot compute max of empty Vec")
        return max(self._data)

    def min(self) -> float:
        if not self._data:
            raise ValueError("Cannot compute min of empty Vec")
        return min(self._data)

    def __neg__(self) -> "Vec":
        return Vec([-x for x in self._data])

    def __pos__(self) -> "Vec":
        return self.copy()

    def __add__(self, other: "Vec | Sequence[float]") -> "Vec":
        ov = self._check_len(other, "__add__")
        return Vec([a + b for a, b in zip(self._data, ov)])

    def __radd__(self, other: "Vec | Sequence[float]") -> "Vec":
        return self.__add__(other)

    def __sub__(self, other: "Vec | Sequence[float]") -> "Vec":
        ov = self._check_len(other, "__sub__")
        return Vec([a - b for a, b in zip(self._data, ov)])

    def __rsub__(self, other: "Vec | Sequence[float]") -> "Vec":
        ov = self._check_len(other, "__rsub__")
        return Vec([b - a for a, b in zip(self._data, ov)])

    def __mul__(self, other: "float | int | Vec") -> "Vec":
        if isinstance(other, Vec):
            return self.pointwise_mult(other)
        s = float(other)
        return Vec([x * s for x in self._data])

    def __rmul__(self, other: float | int) -> "Vec":
        s = float(other)
        return Vec([s * x for x in self._data])

    def __truediv__(self, other: float | int) -> "Vec":
        s = float(other)
        if s == 0.0:
            raise ZeroDivisionError("Division by zero in Vec / 0")
        return Vec([x / s for x in self._data])


# ---------------------------------------------------------------------------
# Mat: Sparse CSR/AIJ, Dense Builders, and Matrix-Free MatShell
# ---------------------------------------------------------------------------

class Mat:
    """Sparse CSR/AIJ & matrix-free Shell operator inspired by PETSc Mat."""

    def __init__(
        self,
        nrows: int,
        ncols: int | None = None,
        *,
        shell_mult: Callable[[Vec], Vec] | None = None,
        shell_mult_transpose: Callable[[Vec], Vec] | None = None,
        shell_diag: Callable[[], Vec] | None = None,
    ) -> None:
        if ncols is None:
            ncols = nrows
        if not _is_int_not_bool(nrows) or not _is_int_not_bool(ncols) or nrows <= 0 or ncols <= 0:
            raise ValueError(f"Matrix dimensions must be positive integers, got ({nrows}, {ncols})")
        self.nrows: int = nrows
        self.ncols: int = ncols
        self.shape: tuple[int, int] = (nrows, ncols)
        self.is_shell: bool = shell_mult is not None
        self._shell_mult = shell_mult
        self._shell_mult_transpose = shell_mult_transpose
        self._shell_diag = shell_diag

        self._staging: list[dict[int, float]] = [{} for _ in range(nrows)]
        self.indptr: list[int] = [0] * (nrows + 1)
        self.indices: list[int] = []
        self.data: list[float] = []
        self._assembled: bool = True

    @classmethod
    def zeros(cls, nrows: int, ncols: int | None = None) -> "Mat":
        mat = cls(nrows, ncols)
        mat.assembly_begin()
        mat.assembly_end()
        return mat

    @classmethod
    def identity(cls, n: int) -> "Mat":
        mat = cls(n, n)
        for i in range(n):
            mat._staging[i][i] = 1.0
        mat.assembly_begin()
        mat.assembly_end()
        return mat

    @classmethod
    def tridiagonal(cls, n: int, lower: float, diag: float, upper: float) -> "Mat":
        if not _is_int_not_bool(n) or n <= 0:
            raise ValueError(f"Tridiagonal matrix size n must be positive, got {n!r}")
        mat = cls(n, n)
        lo, d, up = float(lower), float(diag), float(upper)
        for i in range(n):
            if i > 0 and lo != 0.0:
                mat._staging[i][i - 1] = lo
            if d != 0.0:
                mat._staging[i][i] = d
            if i + 1 < n and up != 0.0:
                mat._staging[i][i + 1] = up
        mat.assembly_begin()
        mat.assembly_end()
        return mat

    @classmethod
    def from_dense(cls, rows: Sequence[Sequence[float]]) -> "Mat":
        if isinstance(rows, (str, bytes, bytearray)) or not rows:
            raise ValueError("Mat.from_dense requires a non-empty 2D sequence")
        nrows = len(rows)
        ncols = len(rows[0])
        if ncols == 0:
            raise ValueError("Mat.from_dense requires non-empty rows")
        mat = cls(nrows, ncols)
        for i, row in enumerate(rows):
            if len(row) != ncols:
                raise ValueError(
                    f"Non-rectangular dense matrix: row 0 has {ncols} cols, row {i} has {len(row)}"
                )
            for j, val in enumerate(row):
                fv = float(val)
                if fv != 0.0:
                    mat._staging[i][j] = fv
        mat.assembly_begin()
        mat.assembly_end()
        return mat

    @classmethod
    def from_csr(
        cls,
        nrows: int,
        ncols: int,
        indptr: Sequence[int],
        indices: Sequence[int],
        data: Sequence[float],
    ) -> "Mat":
        mat = cls(nrows, ncols)
        if len(indptr) != nrows + 1:
            raise ValueError("CSR indptr length must be nrows + 1")
        if len(indices) != len(data):
            raise ValueError("CSR indices and data must have equal length")
        for i in range(nrows):
            for k in range(indptr[i], indptr[i + 1]):
                j = int(indices[k])
                if j < 0 or j >= ncols:
                    raise IndexError(f"CSR column index {j} out of bounds for ncols={ncols}")
                mat._staging[i][j] = mat._staging[i].get(j, 0.0) + float(data[k])
        mat.assembly_begin()
        mat.assembly_end()
        return mat

    @classmethod
    def shell(
        cls,
        nrows: int,
        ncols: int,
        mult_fn: Callable[[Vec], Vec],
        mult_transpose_fn: Callable[[Vec], Vec] | None = None,
        diag_fn: Callable[[], Vec] | None = None,
    ) -> "Mat":
        if not callable(mult_fn):
            raise ValueError("Mat.shell requires a callable mult_fn")
        return cls(
            nrows,
            ncols,
            shell_mult=mult_fn,
            shell_mult_transpose=mult_transpose_fn,
            shell_diag=diag_fn,
        )

    def _check_bounds(self, i: int, j: int) -> None:
        if not (_is_int_not_bool(i) and _is_int_not_bool(j)):
            raise ValueError("Matrix indices must be integers")
        if i < 0 or i >= self.nrows or j < 0 or j >= self.ncols:
            raise IndexError(f"Matrix index ({i}, {j}) out of bounds for shape {self.shape}")

    def set_value(self, i: int, j: int, value: float, mode: str = INSERT_VALUES) -> None:
        if self.is_shell:
            raise ValueError("Cannot call set_value on a MatShell matrix")
        self._check_bounds(i, j)
        m = str(mode).lower()
        if m not in (INSERT_VALUES, ADD_VALUES):
            raise ValueError(f"Invalid matrix insertion mode {mode!r}")
        fv = float(value)
        if m == ADD_VALUES:
            new_v = self._staging[i].get(j, 0.0) + fv
            if new_v == 0.0:
                self._staging[i].pop(j, None)
            else:
                self._staging[i][j] = new_v
        else:
            if fv == 0.0:
                self._staging[i].pop(j, None)
            else:
                self._staging[i][j] = fv
        self._assembled = False

    def set_values(
        self,
        rows: Sequence[int],
        cols: Sequence[int],
        values: Sequence[Sequence[float]] | Sequence[float],
        mode: str = INSERT_VALUES,
    ) -> None:
        if self.is_shell:
            raise ValueError("Cannot call set_values on a MatShell matrix")
        # Accept either 2D block or flattened row-major values
        if values and isinstance(values[0], (list, tuple)):  # type: ignore[index]
            for ri, r in enumerate(rows):
                row_vals = values[ri]  # type: ignore[index]
                for ci, c in enumerate(cols):
                    self.set_value(r, c, row_vals[ci], mode=mode)  # type: ignore[index]
        else:
            flat = list(values)  # type: ignore[arg-type]
            if len(flat) != len(rows) * len(cols):
                raise ValueError("set_values flat buffer length must equal len(rows) * len(cols)")
            idx = 0
            for r in rows:
                for c in cols:
                    self.set_value(r, c, flat[idx], mode=mode)
                    idx += 1

    def assembly_begin(self) -> None:
        if self.is_shell:
            return
        self._assembled = False

    def assembly_end(self) -> None:
        if self.is_shell:
            self._assembled = True
            return
        indptr = [0]
        indices: list[int] = []
        data: list[float] = []
        for i in range(self.nrows):
            row_dict = self._staging[i]
            for j in sorted(row_dict):
                val = row_dict[j]
                if val != 0.0:
                    indices.append(j)
                    data.append(val)
            indptr.append(len(indices))
        self.indptr = indptr
        self.indices = indices
        self.data = data
        self._assembled = True

    def _require_assembled(self) -> None:
        if not self._assembled:
            raise RuntimeError("Mat must be assembled via assembly_end() before use")

    def get_value(self, i: int, j: int) -> float:
        self._check_bounds(i, j)
        if self.is_shell:
            e = Vec.zeros(self.ncols)
            e[j] = 1.0
            return self.matvec(e)[i]
        self._require_assembled()
        return self._staging[i].get(j, 0.0)

    def get_diagonal(self) -> Vec:
        n = min(self.nrows, self.ncols)
        if self.is_shell:
            if self._shell_diag is not None:
                d = self._shell_diag()
                if len(d) != n:
                    raise ValueError("MatShell diag_fn returned wrong length")
                return d.copy()
            diag = [0.0] * n
            for j in range(n):
                e = Vec.zeros(self.ncols)
                e[j] = 1.0
                diag[j] = self.matvec(e)[j]
            return Vec(diag)
        self._require_assembled()
        return Vec([self._staging[i].get(i, 0.0) for i in range(n)])

    diagonal = get_diagonal

    def diagonal_set(self, vec: Vec | Sequence[float], mode: str = INSERT_VALUES) -> None:
        if self.is_shell:
            raise ValueError("Cannot call diagonal_set on MatShell")
        dv = _as_float_list(vec)
        n = min(self.nrows, self.ncols)
        if len(dv) != n:
            raise ValueError(f"diagonal_set expected {n} entries, got {len(dv)}")
        for i in range(n):
            self.set_value(i, i, dv[i], mode=mode)
        self.assembly_begin()
        self.assembly_end()

    def matvec(self, x: Vec | Sequence[float]) -> Vec:
        xv = x if isinstance(x, Vec) else Vec(_as_float_list(x))
        if len(xv) != self.ncols:
            raise ValueError(
                f"Mat.matvec dimension mismatch: matrix expects {self.ncols} cols, got Vec of len {len(xv)}"
            )
        if self.is_shell:
            out = self._shell_mult(xv)  # type: ignore[misc]
            out_v = out if isinstance(out, Vec) else Vec(out)
            if len(out_v) != self.nrows:
                raise ValueError(
                    f"MatShell returned Vec of len {len(out_v)}, expected {self.nrows}"
                )
            return out_v
        self._require_assembled()
        x_list = xv._data
        out_list = [0.0] * self.nrows
        indptr = self.indptr
        indices = self.indices
        data = self.data
        for i in range(self.nrows):
            acc = 0.0
            for k in range(indptr[i], indptr[i + 1]):
                acc += data[k] * x_list[indices[k]]
            out_list[i] = acc
        return Vec(out_list)

    mult = matvec

    def mult_transpose(self, x: Vec | Sequence[float]) -> Vec:
        xv = x if isinstance(x, Vec) else Vec(_as_float_list(x))
        if len(xv) != self.nrows:
            raise ValueError(
                f"Mat.mult_transpose dimension mismatch: matrix expects {self.nrows} rows, got Vec of len {len(xv)}"
            )
        if self.is_shell:
            if self._shell_mult_transpose is None:
                raise ValueError("MatShell has no mult_transpose_fn defined")
            out = self._shell_mult_transpose(xv)
            out_v = out if isinstance(out, Vec) else Vec(out)
            if len(out_v) != self.ncols:
                raise ValueError(
                    f"MatShell mult_transpose returned len {len(out_v)}, expected {self.ncols}"
                )
            return out_v
        self._require_assembled()
        x_list = xv._data
        out_list = [0.0] * self.ncols
        for i in range(self.nrows):
            xi = x_list[i]
            if xi == 0.0:
                continue
            for k in range(self.indptr[i], self.indptr[i + 1]):
                out_list[self.indices[k]] += self.data[k] * xi
        return Vec(out_list)

    def transpose(self) -> "Mat":
        if self.is_shell:
            if self._shell_mult_transpose is None:
                raise ValueError("Cannot transpose MatShell without mult_transpose_fn")
            return Mat.shell(
                self.ncols,
                self.nrows,
                self._shell_mult_transpose,
                self._shell_mult,
                self._shell_diag,
            )
        self._require_assembled()
        t = Mat(self.ncols, self.nrows)
        for i in range(self.nrows):
            for k in range(self.indptr[i], self.indptr[i + 1]):
                t._staging[self.indices[k]][i] = self.data[k]
        t.assembly_begin()
        t.assembly_end()
        return t

    def to_dense(self) -> list[list[float]]:
        if self.is_shell:
            cols_data: list[list[float]] = []
            for j in range(self.ncols):
                e = Vec.zeros(self.ncols)
                e[j] = 1.0
                cols_data.append(self.matvec(e).to_list())
            return [
                [cols_data[j][i] for j in range(self.ncols)]
                for i in range(self.nrows)
            ]
        self._require_assembled()
        dense = [[0.0] * self.ncols for _ in range(self.nrows)]
        for i in range(self.nrows):
            for k in range(self.indptr[i], self.indptr[i + 1]):
                dense[i][self.indices[k]] = self.data[k]
        return dense

    def residual(self, x: Vec | Sequence[float], b: Vec | Sequence[float]) -> Vec:
        bv = b if isinstance(b, Vec) else Vec(_as_float_list(b))
        if len(bv) != self.nrows:
            raise ValueError(
                f"Residual b length mismatch: expected {self.nrows}, got {len(bv)}"
            )
        ax = self.matvec(x)
        return bv - ax


# ---------------------------------------------------------------------------
# PetscOptions: Hierarchical Options Database
# ---------------------------------------------------------------------------

class PetscOptions:
    """Hierarchical PETSc-style options parser and typed database."""

    def __init__(
        self,
        args: str | Sequence[str] | dict[str, Any] = "",
        prefix: str = "",
    ) -> None:
        self.prefix = prefix.lstrip("-")
        self._options: dict[str, str] = {}
        if isinstance(args, dict):
            for k, v in args.items():
                key = str(k).lstrip("-")
                self._options[key] = "true" if v is True else ("false" if v is False else str(v))
        else:
            tokens = shlex.split(args) if isinstance(args, str) else [str(t) for t in args]
            i = 0
            while i < len(tokens):
                tok = tokens[i]
                if not tok.startswith("-") or len(tok) == 1:
                    i += 1
                    continue
                key = tok.lstrip("-")
                if "=" in key:
                    k_part, v_part = key.split("=", 1)
                    self._options[k_part] = v_part
                    i += 1
                    continue
                # Look ahead: is the next token a value (not another flag, unless negative number)?
                if i + 1 < len(tokens):
                    nxt = tokens[i + 1]
                    is_neg_num = False
                    if nxt.startswith("-") and len(nxt) > 1:
                        try:
                            float(nxt)
                            is_neg_num = True
                        except ValueError:
                            is_neg_num = False
                    if not nxt.startswith("-") or is_neg_num:
                        self._options[key] = nxt
                        i += 2
                        continue
                self._options[key] = "true"
                i += 1

    def _resolve_key(self, key: str) -> str | None:
        clean = key.lstrip("-")
        if self.prefix:
            pref_key = f"{self.prefix}{clean}"
            if pref_key in self._options:
                return pref_key
        if clean in self._options:
            return clean
        return None

    def has_option(self, key: str) -> bool:
        return self._resolve_key(key) is not None

    has_name = has_option

    def get_string(self, key: str, default: str | None = None) -> str | None:
        rk = self._resolve_key(key)
        if rk is None:
            return default
        return self._options[rk]

    get_str = get_string

    def get_real(self, key: str, default: float | None = None) -> float | None:
        rk = self._resolve_key(key)
        if rk is None:
            return default
        raw = self._options[rk]
        try:
            return float(raw)
        except ValueError as exc:
            raise ValueError(f"Option -{rk} expected float, got {raw!r}") from exc

    get_float = get_real

    def get_int(self, key: str, default: int | None = None) -> int | None:
        rk = self._resolve_key(key)
        if rk is None:
            return default
        raw = self._options[rk]
        try:
            return int(raw)
        except ValueError as exc:
            raise ValueError(f"Option -{rk} expected integer, got {raw!r}") from exc

    def get_bool(self, key: str, default: bool = False) -> bool:
        rk = self._resolve_key(key)
        if rk is None:
            return default
        raw = self._options[rk].strip().lower()
        if raw in ("1", "true", "yes", "on"):
            return True
        if raw in ("0", "false", "no", "off"):
            return False
        raise ValueError(f"Option -{rk} expected boolean, got {raw!r}")

    def as_dict(self) -> dict[str, str]:
        return dict(self._options)


def _coerce_options(opts: PetscOptions | str | Sequence[str] | dict[str, Any] | None) -> PetscOptions:
    if opts is None:
        return PetscOptions()
    if isinstance(opts, PetscOptions):
        return opts
    return PetscOptions(opts)


# ---------------------------------------------------------------------------
# SolveResult: Unified Result Dataclass & Graph/IFF Hooks
# ---------------------------------------------------------------------------

@dataclass
class SolveResult:
    """Standardized solver result returned by KSP, SNES, TS, and Tao."""

    x: Vec
    residual_norm: float
    iterations: int
    converged: bool
    history: list[float]
    reason: str
    solver_type: str = "ksp"
    monitor_log: list[str] = field(default_factory=list)
    trajectory: list[tuple[float, list[float]]] = field(default_factory=list)
    times: list[float] = field(default_factory=list)
    objective: float | None = None
    epistemic: dict[str, Any] = field(default_factory=lambda: dict(EPISTEMIC_INVARIANTS))

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)

    def to_dict(self) -> dict[str, Any]:
        return {
            "x": self.x.to_list(),
            "residual_norm": self.residual_norm,
            "iterations": self.iterations,
            "converged": self.converged,
            "history": list(self.history),
            "reason": self.reason,
            "solver_type": self.solver_type,
            "monitor_log": list(self.monitor_log),
            "trajectory": [(t, list(u)) for t, u in self.trajectory],
            "times": list(self.times),
            "objective": self.objective,
            "epistemic": dict(self.epistemic),
        }

    def to_graph_document(
        self, title: str = "PETSc Residual Convergence", log_y: bool = True
    ) -> GraphDocument:
        return GraphDocument.from_petsc_result(self, title=title, log_y=log_y)


# ---------------------------------------------------------------------------
# PC: Preconditioners (none, jacobi, sor/gs, ilu(0), mg)
# ---------------------------------------------------------------------------

VALID_PC_TYPES = ("none", "jacobi", "sor", "gs", "gauss_seidel", "ilu", "mg")


class PC:
    """Preconditioner interface approximating A^{-1} r."""

    def __init__(self, pc_type: str = "jacobi", omega: float = 1.0) -> None:
        pt = str(pc_type).strip().lower()
        if pt not in VALID_PC_TYPES:
            raise ValueError(
                f"Unknown PC type {pc_type!r}; expected one of {VALID_PC_TYPES}"
            )
        w = float(omega)
        if not (0.0 < w < 2.0):
            raise ValueError(f"SOR relaxation factor omega must be in (0, 2), got {omega}")
        self.pc_type: str = pt
        self.omega: float = w
        self._mat: Mat | None = None
        self._inv_diag: list[float] = []
        self._warnings: list[str] = []
        # ILU(0) CSR factors
        self._ilu_l_rows: list[list[tuple[int, float]]] = []
        self._ilu_u_rows: list[list[tuple[int, float]]] = []
        self._ilu_diag: list[float] = []
        # Two-grid MG state
        self._mg_p: list[list[tuple[int, float]]] = []
        self._mg_r: list[list[tuple[int, float]]] = []
        self._mg_ac_dense: list[list[float]] = []

    @classmethod
    def from_options(
        cls, opts: PetscOptions | str | Sequence[str] | dict[str, Any]
    ) -> "PC":
        db = _coerce_options(opts)
        pt = db.get_string("pc_type", "jacobi") or "jacobi"
        omega = db.get_real("pc_sor_omega", 1.0)
        return cls(pc_type=pt, omega=omega if omega is not None else 1.0)

    def setup(self, A: Mat) -> "PC":
        if A.nrows != A.ncols:
            raise ValueError(f"PC requires a square matrix, got {A.shape}")
        self._mat = A
        self._warnings.clear()
        n = A.nrows

        diag = A.get_diagonal().to_list()
        inv_diag: list[float] = []
        zero_diag_count = 0
        for d in diag:
            if not math.isfinite(d) or abs(d) <= 1e-300:
                inv_diag.append(1.0)
                zero_diag_count += 1
            else:
                inv_diag.append(1.0 / d)
        self._inv_diag = inv_diag
        if zero_diag_count > 0:
            self._warnings.append(
                f"PC({self.pc_type}): {zero_diag_count} zero diagonal entries replaced with 1.0"
            )

        if self.pc_type == "ilu":
            self._setup_ilu0(A)
        elif self.pc_type == "mg":
            self._setup_mg(A)
        return self

    def _setup_ilu0(self, A: Mat) -> None:
        if A.is_shell:
            raise ValueError("PC('ilu') requires an assembled sparse/dense Mat")
        A._require_assembled()
        n = A.nrows
        # Working copy of sparse rows preserving CSR sparsity pattern
        work: list[dict[int, float]] = [dict(row) for row in A._staging]
        row_cols: list[list[int]] = [sorted(row.keys()) for row in work]
        mat_scale = max((abs(v) for row in work for v in row.values()), default=0.0)
        piv_floor = max(1e-300, 1e-14 * mat_scale)

        for i in range(n):
            cols_i = row_cols[i]
            row_i = work[i]
            for k in cols_i:
                if k >= i:
                    break
                akk = work[k].get(k, 0.0)
                if abs(akk) <= piv_floor:
                    akk = 1.0 if akk >= 0 else -1.0
                lik = row_i[k] / akk
                row_i[k] = lik
                row_k = work[k]
                for j in cols_i:
                    if j > k and j in row_k:
                        row_i[j] -= lik * row_k[j]

        l_rows: list[list[tuple[int, float]]] = [[] for _ in range(n)]
        u_rows: list[list[tuple[int, float]]] = [[] for _ in range(n)]
        u_diag: list[float] = [1.0] * n
        for i in range(n):
            row_i = work[i]
            for j in row_cols[i]:
                v = row_i[j]
                if j < i:
                    l_rows[i].append((j, v))
                elif j == i:
                    u_diag[i] = v if abs(v) > piv_floor else (piv_floor if v >= 0 else -piv_floor)
                else:
                    u_rows[i].append((j, v))
        self._ilu_l_rows = l_rows
        self._ilu_u_rows = u_rows
        self._ilu_diag = u_diag

    def _setup_mg(self, A: Mat) -> None:
        n = A.nrows
        if n < 2:
            raise ValueError("PC('mg') requires matrix size >= 2")
        if A.is_shell:
            raise ValueError("PC('mg') requires an assembled Mat")
        nc = max(1, (n + 1) // 2)
        # Piecewise linear prolongation P (n x nc) and full-weighting restriction R (nc x n)
        p_rows: list[list[tuple[int, float]]] = [[] for _ in range(n)]
        r_rows: list[list[tuple[int, float]]] = [[] for _ in range(nc)]
        for i in range(n):
            c_left = min(nc - 1, i // 2)
            if i % 2 == 0 or c_left == nc - 1:
                p_rows[i].append((c_left, 1.0))
            else:
                p_rows[i].append((c_left, 0.5))
                p_rows[i].append((c_left + 1, 0.5))
        for c in range(nc):
            # Transpose scaled restriction R = 0.5 * P^T
            weights: dict[int, float] = {}
            for i in range(n):
                for col, w in p_rows[i]:
                    if col == c:
                        weights[i] = w
            tot = sum(weights.values()) or 1.0
            for i, w in sorted(weights.items()):
                r_rows[c].append((i, w / tot))

        # Galerkin coarse operator A_c = R * A * P (dense nc x nc for fast coarse solve)
        # First compute A * P
        ap = [[0.0] * nc for _ in range(n)]
        for i in range(n):
            for k in range(A.indptr[i], A.indptr[i + 1]):
                j = A.indices[k]
                aij = A.data[k]
                for col, pw in p_rows[j]:
                    ap[i][col] += aij * pw
        ac = [[0.0] * nc for _ in range(nc)]
        for c in range(nc):
            for i, rw in r_rows[c]:
                for col in range(nc):
                    ac[c][col] += rw * ap[i][col]
        # Regularize tiny diagonal if needed
        ac_scale = max((abs(v) for row in ac for v in row), default=0.0)
        ac_floor = max(1e-300, 1e-14 * ac_scale)
        for c in range(nc):
            if abs(ac[c][c]) <= ac_floor:
                ac[c][c] = ac_scale if ac_scale > 0.0 else 1.0
        self._mg_p = p_rows
        self._mg_r = r_rows
        self._mg_ac_dense = ac

    def _sor_sweep(self, r: list[float], x_init: list[float] | None = None) -> list[float]:
        assert self._mat is not None
        A = self._mat
        n = A.nrows
        z = list(x_init) if x_init is not None else [0.0] * n
        if A.is_shell:
            return [r[i] * self._inv_diag[i] for i in range(n)]
        w = self.omega
        for i in range(n):
            sigma = 0.0
            for k in range(A.indptr[i], A.indptr[i + 1]):
                j = A.indices[k]
                if j != i:
                    sigma += A.data[k] * z[j]
            z[i] = (1.0 - w) * z[i] + w * self._inv_diag[i] * (r[i] - sigma)
        return z

    def apply(self, r: Vec) -> Vec:
        if self._mat is None:
            raise RuntimeError("PC.apply called before PC.setup(A)")
        if len(r) != self._mat.nrows:
            raise ValueError(
                f"PC.apply dimension mismatch: expected {self._mat.nrows}, got {len(r)}"
            )
        r_list = r._data
        n = len(r_list)
        if self.pc_type == "none":
            return r.copy()
        if self.pc_type == "jacobi":
            return Vec([r_list[i] * self._inv_diag[i] for i in range(n)])
        if self.pc_type in ("sor", "gs", "gauss_seidel"):
            return Vec(self._sor_sweep(r_list))
        if self.pc_type == "ilu":
            # Forward solve L y = r
            y = [0.0] * n
            for i in range(n):
                s = r_list[i]
                for j, lij in self._ilu_l_rows[i]:
                    s -= lij * y[j]
                y[i] = s
            # Backward solve U z = y
            z = [0.0] * n
            for i in range(n - 1, -1, -1):
                s = y[i]
                for j, uij in self._ilu_u_rows[i]:
                    s -= uij * z[j]
                z[i] = s / self._ilu_diag[i]
            return Vec(z)
        if self.pc_type == "mg":
            A = self._mat
            # Pre-smooth (2 damped Jacobi/SOR sweeps)
            z = [0.0] * n
            for _ in range(2):
                az = A.matvec(Vec(z))._data
                for i in range(n):
                    z[i] += (2.0 / 3.0) * self._inv_diag[i] * (r_list[i] - az[i])
            # Residual & restriction
            az = A.matvec(Vec(z))._data
            res_f = [r_list[i] - az[i] for i in range(n)]
            nc = len(self._mg_r)
            res_c = [sum(rw * res_f[i] for i, rw in self._mg_r[c]) for c in range(nc)]
            # Coarse solve
            err_c = _solve_dense_linear(self._mg_ac_dense, res_c)
            if err_c is None:
                err_c = res_c
            # Prolongate & correct
            for i in range(n):
                corr = sum(pw * err_c[c] for c, pw in self._mg_p[i])
                z[i] += corr
            # Post-smooth
            for _ in range(2):
                az = A.matvec(Vec(z))._data
                for i in range(n):
                    z[i] += (2.0 / 3.0) * self._inv_diag[i] * (r_list[i] - az[i])
            return Vec(z)
        return r.copy()


def _solve_dense_linear(mat: list[list[float]], rhs: list[float]) -> list[float] | None:
    """Gaussian elimination with scaled partial pivoting for small dense systems."""
    n = len(rhs)
    if n == 0:
        return []
    mat_scale = max((abs(v) for row in mat for v in row), default=0.0)
    piv_tol = max(1e-300, 1e-14 * mat_scale)
    aug = [list(mat[i]) + [rhs[i]] for i in range(n)]
    for col in range(n):
        piv = col
        best = abs(aug[col][col])
        for row in range(col + 1, n):
            cand = abs(aug[row][col])
            if cand > best:
                best = cand
                piv = row
        if best <= piv_tol or not math.isfinite(best):
            return None
        if piv != col:
            aug[col], aug[piv] = aug[piv], aug[col]
        diag = aug[col][col]
        for row in range(col + 1, n):
            factor = aug[row][col] / diag
            if factor == 0.0:
                continue
            for j in range(col, n + 1):
                aug[row][j] -= factor * aug[col][j]
    sol = [0.0] * n
    for i in range(n - 1, -1, -1):
        s = aug[i][n]
        for j in range(i + 1, n):
            s -= aug[i][j] * sol[j]
        if abs(aug[i][i]) <= piv_tol:
            return None
        sol[i] = s / aug[i][i]
    return sol


# ---------------------------------------------------------------------------
# KSP: Krylov Subspace Solvers
# ---------------------------------------------------------------------------

VALID_KSP_TYPES = ("cg", "gmres", "bicgstab", "richardson")


class KSP:
    """Iterative Krylov Subspace linear solver inspired by PETSc KSP."""

    def __init__(
        self,
        ksp_type: str = "cg",
        pc: PC | str | None = None,
        rtol: float = 1e-8,
        abstol: float = 1e-12,
        atol: float | None = None,
        dtol: float = 1e4,
        maxits: int = 1000,
        restart: int = 30,
        monitor: Callable[[int, float, Vec], Any] | None = None,
    ) -> None:
        kt = str(ksp_type).strip().lower()
        if kt not in VALID_KSP_TYPES:
            raise ValueError(
                f"Unknown KSP type {ksp_type!r}; expected one of {VALID_KSP_TYPES}"
            )
        eff_abstol = float(atol if atol is not None else abstol)
        self.ksp_type: str = kt
        if pc is None:
            self.pc: PC = PC("jacobi")
        elif isinstance(pc, str):
            self.pc = PC(pc)
        elif isinstance(pc, PC):
            self.pc = pc
        else:
            raise ValueError(f"Expected PC instance or pc_type str, got {pc!r}")

        self.rtol: float = 1e-8
        self.abstol: float = 1e-12
        self.dtol: float = 1e4
        self.maxits: int = 1000
        self.set_tolerances(
            rtol=rtol,
            abstol=eff_abstol,
            dtol=dtol,
            maxits=maxits,
        )
        if not _is_int_not_bool(restart) or restart < 1:
            raise ValueError(f"GMRES restart must be >= 1, got {restart!r}")
        self.restart: int = restart
        self._monitors: list[Callable[[int, float, Vec], Any]] = []
        if monitor is not None:
            self.set_monitor(monitor)

    def set_tolerances(
        self,
        rtol: float | None = None,
        abstol: float | None = None,
        atol: float | None = None,
        dtol: float | None = None,
        maxits: int | None = None,
    ) -> None:
        if rtol is not None:
            fr = float(rtol)
            if fr <= 0.0:
                raise ValueError(f"KSP rtol must be > 0, got {rtol}")
            self.rtol = fr
        eff_a = atol if atol is not None else abstol
        if eff_a is not None:
            fa = float(eff_a)
            if fa < 0.0:
                raise ValueError(f"KSP abstol must be >= 0, got {eff_a}")
            self.abstol = fa
        if dtol is not None:
            fd = float(dtol)
            if fd <= 0.0:
                raise ValueError(f"KSP dtol must be > 0, got {dtol}")
            self.dtol = fd
        if maxits is not None:
            if not _is_int_not_bool(maxits) or maxits < 0:
                raise ValueError(f"KSP maxits must be integer >= 0, got {maxits!r}")
            self.maxits = maxits

    def set_monitor(self, fn: Callable[[int, float, Vec], Any]) -> None:
        if not callable(fn):
            raise ValueError("KSP monitor must be callable")
        self._monitors.append(fn)

    @classmethod
    def from_options(
        cls, opts: PetscOptions | str | Sequence[str] | dict[str, Any]
    ) -> "KSP":
        db = _coerce_options(opts)
        ksp_type = db.get_string("ksp_type", "cg") or "cg"
        pc = PC.from_options(db)
        rtol = db.get_real("ksp_rtol", 1e-8)
        abstol = db.get_real("ksp_atol", db.get_real("ksp_abstol", 1e-12))
        dtol = db.get_real("ksp_dtol", 1e4)
        maxits = db.get_int("ksp_max_it", db.get_int("ksp_maxits", 1000))
        restart = db.get_int("ksp_gmres_restart", 30)
        return cls(
            ksp_type=ksp_type,
            pc=pc,
            rtol=rtol if rtol is not None else 1e-8,
            abstol=abstol if abstol is not None else 1e-12,
            dtol=dtol if dtol is not None else 1e4,
            maxits=maxits if maxits is not None else 1000,
            restart=restart if restart is not None else 30,
        )

    def _check_converged_default(
        self, it: int, rnorm: float, r0_norm: float
    ) -> tuple[bool, str | None]:
        if not math.isfinite(rnorm):
            return False, KSP_DIVERGED_BREAKDOWN
        if rnorm <= self.abstol:
            return True, KSP_CONVERGED_ATOL
        if rnorm <= self.rtol * r0_norm:
            return True, KSP_CONVERGED_RTOL
        if r0_norm > 0.0 and rnorm >= self.dtol * r0_norm:
            return False, KSP_DIVERGED_DTOL
        if it >= self.maxits:
            return False, KSP_DIVERGED_ITS
        return False, None

    def _emit_monitor(
        self, it: int, rnorm: float, x: Vec, log: list[str]
    ) -> None:
        log.append(f"  {it} KSP Residual norm {rnorm:.12e}")
        for fn in self._monitors:
            fn(it, rnorm, x)

    def solve(
        self,
        A: Mat,
        b: Vec | Sequence[float],
        x0: Vec | Sequence[float] | None = None,
    ) -> SolveResult:
        if A.nrows != A.ncols:
            raise ValueError(f"KSP requires a square matrix, got {A.shape}")
        bv = b if isinstance(b, Vec) else Vec(_as_float_list(b))
        if len(bv) != A.nrows:
            raise ValueError(
                f"KSP RHS dimension mismatch: Mat is {A.shape}, b has len {len(bv)}"
            )
        if x0 is None:
            x = Vec.zeros(A.ncols)
        else:
            x = Vec(_as_float_list(x0))
            if len(x) != A.ncols:
                raise ValueError(
                    f"KSP initial guess dimension mismatch: expected {A.ncols}, got {len(x)}"
                )

        self.pc.setup(A)
        r = bv - A.matvec(x)
        r0_norm = r.norm(2)
        history: list[float] = [r0_norm]
        monitor_log: list[str] = []
        self._emit_monitor(0, r0_norm, x, monitor_log)

        if r0_norm == 0.0 or r0_norm <= self.abstol:
            return SolveResult(
                x=x,
                residual_norm=r0_norm,
                iterations=0,
                converged=True,
                history=history,
                reason=KSP_CONVERGED_ATOL,
                solver_type=f"ksp:{self.ksp_type}",
                monitor_log=monitor_log,
            )
        if self.maxits == 0:
            return SolveResult(
                x=x,
                residual_norm=r0_norm,
                iterations=0,
                converged=False,
                history=history,
                reason=KSP_DIVERGED_ITS,
                solver_type=f"ksp:{self.ksp_type}",
                monitor_log=monitor_log,
            )

        if self.ksp_type == "cg":
            return self._solve_cg(A, bv, x, r, r0_norm, history, monitor_log)
        if self.ksp_type == "gmres":
            return self._solve_gmres(A, bv, x, r, r0_norm, history, monitor_log)
        if self.ksp_type == "bicgstab":
            return self._solve_bicgstab(A, bv, x, r, r0_norm, history, monitor_log)
        return self._solve_richardson(A, bv, x, r, r0_norm, history, monitor_log)

    def _solve_cg(
        self,
        A: Mat,
        b: Vec,
        x: Vec,
        r: Vec,
        r0_norm: float,
        history: list[float],
        monitor_log: list[str],
    ) -> SolveResult:
        z = self.pc.apply(r)
        p = z.copy()
        rz_old = r.dot(z)
        it = 0
        reason = KSP_DIVERGED_ITS
        converged = False
        rnorm = r0_norm

        for it in range(1, self.maxits + 1):
            Ap = A.matvec(p)
            pAp = p.dot(Ap)
            p_ap_scale = p.norm(2) * Ap.norm(2)
            if not math.isfinite(pAp) or abs(pAp) <= max(1e-300, 1e-30 * p_ap_scale):
                reason = KSP_DIVERGED_BREAKDOWN
                converged = False
                break
            alpha = rz_old / pAp
            x.axpy(alpha, p)
            r.axpy(-alpha, Ap)
            rnorm = r.norm(2)
            history.append(rnorm)
            self._emit_monitor(it, rnorm, x, monitor_log)

            done, stop_reason = self._check_converged_default(it, rnorm, r0_norm)
            if stop_reason is not None:
                converged = done
                reason = stop_reason
                break

            z = self.pc.apply(r)
            rz_new = r.dot(z)
            if not math.isfinite(rz_new) or abs(rz_old) <= 1e-300:
                reason = KSP_DIVERGED_BREAKDOWN
                converged = False
                break
            beta = rz_new / rz_old
            p = z + beta * p
            rz_old = rz_new

        return SolveResult(
            x=x,
            residual_norm=rnorm,
            iterations=it,
            converged=converged,
            history=history,
            reason=reason,
            solver_type="ksp:cg",
            monitor_log=monitor_log,
        )

    def _solve_gmres(
        self,
        A: Mat,
        b: Vec,
        x: Vec,
        r: Vec,
        r0_norm: float,
        history: list[float],
        monitor_log: list[str],
    ) -> SolveResult:
        """Restarted GMRES(m) with right preconditioning, MGS Arnoldi, and Givens rotations."""
        n = len(x)
        m = min(self.restart, max(1, n))
        it = 0
        rnorm = r0_norm
        converged = False
        reason = KSP_DIVERGED_ITS

        while it < self.maxits:
            r = b - A.matvec(x)
            beta = r.norm(2)
            if beta <= self.abstol:
                rnorm = beta
                converged = True
                reason = KSP_CONVERGED_ATOL
                break

            V: list[Vec] = [r / beta]
            Z: list[Vec] = []
            H: list[list[float]] = [[0.0] * m for _ in range(m + 1)]
            cs: list[float] = [0.0] * m
            sn: list[float] = [0.0] * m
            g: list[float] = [0.0] * (m + 1)
            g[0] = beta

            k_done = 0
            stopped = False
            for j in range(m):
                if it >= self.maxits:
                    stopped = True
                    reason = KSP_DIVERGED_ITS
                    break
                it += 1
                zj = self.pc.apply(V[j])
                Z.append(zj)
                w = A.matvec(zj)
                w_orig_norm = w.norm(2)

                # Modified Gram-Schmidt orthogonalization
                for i in range(j + 1):
                    hij = w.dot(V[i])
                    H[i][j] = hij
                    w.axpy(-hij, V[i])
                h_next = w.norm(2)
                H[j + 1][j] = h_next
                if h_next > max(1e-300, 1e-14 * w_orig_norm):
                    V.append(w / h_next)
                else:
                    V.append(Vec.zeros(n))

                # Apply previous Givens rotations to column j of H
                for i in range(j):
                    temp = cs[i] * H[i][j] + sn[i] * H[i + 1][j]
                    H[i + 1][j] = -sn[i] * H[i][j] + cs[i] * H[i + 1][j]
                    H[i][j] = temp

                # Compute new Givens rotation for row j, j+1
                hjj = H[j][j]
                hj1j = H[j + 1][j]
                denom = math.hypot(hjj, hj1j)
                breakdown_tol = max(1e-300, 1e-13 * w_orig_norm)
                if denom <= breakdown_tol or not math.isfinite(denom):
                    # Singular / rank-deficient Krylov breakdown: validate candidate against true residual
                    x_cand = x.copy()
                    if j > 0:
                        y_cand = [0.0] * j
                        bad_backsub = False
                        for ii in range(j - 1, -1, -1):
                            s_val = g[ii]
                            for ll in range(ii + 1, j):
                                s_val -= H[ii][ll] * y_cand[ll]
                            if abs(H[ii][ii]) <= 1e-300 or not math.isfinite(H[ii][ii]):
                                bad_backsub = True
                                break
                            y_cand[ii] = s_val / H[ii][ii]
                        if not bad_backsub:
                            for ii in range(j):
                                x_cand.axpy(y_cand[ii], Z[ii])
                    true_rnorm = (b - A.matvec(x_cand)).norm(2)
                    x = x_cand
                    rnorm = true_rnorm
                    history.append(true_rnorm)
                    self._emit_monitor(it, true_rnorm, x, monitor_log)
                    if math.isfinite(true_rnorm) and (
                        true_rnorm <= self.abstol or true_rnorm <= self.rtol * r0_norm
                    ):
                        converged = True
                        reason = (
                            KSP_CONVERGED_ATOL
                            if true_rnorm <= self.abstol
                            else KSP_CONVERGED_RTOL
                        )
                    else:
                        converged = False
                        reason = KSP_DIVERGED_BREAKDOWN
                    stopped = True
                    k_done = -1
                    break
                else:
                    cs[j] = hjj / denom
                    sn[j] = hj1j / denom
                H[j][j] = cs[j] * hjj + sn[j] * hj1j
                H[j + 1][j] = 0.0

                g[j + 1] = -sn[j] * g[j]
                g[j] = cs[j] * g[j]
                rnorm = abs(g[j + 1])
                history.append(rnorm)
                k_done = j + 1

                done, stop_reason = self._check_converged_default(it, rnorm, r0_norm)
                self._emit_monitor(it, rnorm, x, monitor_log)
                if stop_reason is not None:
                    converged = done
                    reason = stop_reason
                    stopped = True
                    break

            # Upper-triangular backward substitution for y of size k_done
            if k_done >= 0:
                y = [0.0] * k_done
                bad_diag = False
                for i in range(k_done - 1, -1, -1):
                    s = g[i]
                    for l in range(i + 1, k_done):
                        s -= H[i][l] * y[l]
                    if abs(H[i][i]) <= 1e-300 or not math.isfinite(H[i][i]):
                        bad_diag = True
                        break
                    y[i] = s / H[i][i]
                if not bad_diag:
                    for i in range(k_done):
                        x.axpy(y[i], Z[i])

                # Recompute true residual norm on exit/restart
                rnorm = (b - A.matvec(x)).norm(2)
                if bad_diag or not math.isfinite(rnorm):
                    converged = False
                    reason = KSP_DIVERGED_BREAKDOWN
                    stopped = True
                elif converged and rnorm > self.abstol and rnorm > self.rtol * r0_norm:
                    converged = False
                    reason = KSP_DIVERGED_ITS
                    if it >= self.maxits:
                        stopped = True
                    else:
                        stopped = False
            if stopped:
                break

        return SolveResult(
            x=x,
            residual_norm=rnorm,
            iterations=it,
            converged=converged,
            history=history,
            reason=reason,
            solver_type="ksp:gmres",
            monitor_log=monitor_log,
        )

    def _solve_bicgstab(
        self,
        A: Mat,
        b: Vec,
        x: Vec,
        r: Vec,
        r0_norm: float,
        history: list[float],
        monitor_log: list[str],
    ) -> SolveResult:
        r_hat = r.copy()
        rho_old = 1.0
        alpha = 1.0
        omega = 1.0
        v = Vec.zeros(len(x))
        p = Vec.zeros(len(x))
        it = 0
        rnorm = r0_norm
        converged = False
        reason = KSP_DIVERGED_ITS

        for it in range(1, self.maxits + 1):
            rho_new = r_hat.dot(r)
            rho_scale = r_hat.norm(2) * r.norm(2)
            if not math.isfinite(rho_new) or abs(rho_new) <= max(1e-300, 1e-30 * rho_scale):
                reason = KSP_DIVERGED_BREAKDOWN
                converged = False
                break
            if it == 1:
                p = r.copy()
            else:
                if abs(rho_old) <= 1e-300 or abs(omega) <= 1e-300:
                    reason = KSP_DIVERGED_BREAKDOWN
                    converged = False
                    break
                beta = (rho_new / rho_old) * (alpha / omega)
                p = r + beta * (p - omega * v)

            y = self.pc.apply(p)
            v = A.matvec(y)
            denom = r_hat.dot(v)
            denom_scale = r_hat.norm(2) * v.norm(2)
            if not math.isfinite(denom) or abs(denom) <= max(1e-300, 1e-30 * denom_scale):
                reason = KSP_DIVERGED_BREAKDOWN
                converged = False
                break
            alpha = rho_new / denom
            s = r - alpha * v
            snorm = s.norm(2)
            if snorm <= self.abstol or snorm <= self.rtol * r0_norm:
                x.axpy(alpha, y)
                rnorm = (b - A.matvec(x)).norm(2)
                history.append(rnorm)
                self._emit_monitor(it, rnorm, x, monitor_log)
                converged = True
                reason = KSP_CONVERGED_ATOL if rnorm <= self.abstol else KSP_CONVERGED_RTOL
                break

            z = self.pc.apply(s)
            t = A.matvec(z)
            tt = t.dot(t)
            if not math.isfinite(tt) or abs(tt) <= 1e-300:
                reason = KSP_DIVERGED_BREAKDOWN
                converged = False
                break
            omega = t.dot(s) / tt
            x = x + alpha * y + omega * z
            r = s - omega * t
            rnorm = r.norm(2)
            history.append(rnorm)
            self._emit_monitor(it, rnorm, x, monitor_log)

            done, stop_reason = self._check_converged_default(it, rnorm, r0_norm)
            if stop_reason is not None:
                converged = done
                reason = stop_reason
                break
            rho_old = rho_new

        return SolveResult(
            x=x,
            residual_norm=rnorm,
            iterations=it,
            converged=converged,
            history=history,
            reason=reason,
            solver_type="ksp:bicgstab",
            monitor_log=monitor_log,
        )

    def _solve_richardson(
        self,
        A: Mat,
        b: Vec,
        x: Vec,
        r: Vec,
        r0_norm: float,
        history: list[float],
        monitor_log: list[str],
    ) -> SolveResult:
        it = 0
        rnorm = r0_norm
        converged = False
        reason = KSP_DIVERGED_ITS
        for it in range(1, self.maxits + 1):
            z = self.pc.apply(r)
            x.axpy(1.0, z)
            r = b - A.matvec(x)
            rnorm = r.norm(2)
            history.append(rnorm)
            self._emit_monitor(it, rnorm, x, monitor_log)
            done, stop_reason = self._check_converged_default(it, rnorm, r0_norm)
            if stop_reason is not None:
                converged = done
                reason = stop_reason
                break
        return SolveResult(
            x=x,
            residual_norm=rnorm,
            iterations=it,
            converged=converged,
            history=history,
            reason=reason,
            solver_type="ksp:richardson",
            monitor_log=monitor_log,
        )


# ---------------------------------------------------------------------------
# DMDA & DMPlex: Structured Cartesian Grids & Unstructured Hasse DAG Meshes
# ---------------------------------------------------------------------------

class DMDA:
    """1D/2D Structured Cartesian Distributed Array mesh inspired by PETSc DMDA."""

    def __init__(
        self,
        nx: int,
        ny: int = 1,
        nz: int = 1,
        dof: int = 1,
        stencil_width: int = 1,
        stencil_type: str = "star",
        bc: str = "dirichlet",
        lx: float = 1.0,
        ly: float = 1.0,
    ) -> None:
        if not (_is_int_not_bool(nx) and _is_int_not_bool(ny) and _is_int_not_bool(nz) and _is_int_not_bool(dof)):
            raise ValueError("DMDA grid dimensions and dof must be integers")
        if nx <= 0 or ny <= 0 or nz <= 0 or dof <= 0:
            raise ValueError(f"DMDA nx, ny, nz, dof must be > 0, got ({nx}, {ny}, {nz}, {dof})")
        if nz != 1:
            raise ValueError(f"1D/2D DMDA supports only nz=1, got nz={nz}")
        if dof != 1:
            raise ValueError(f"Scalar DMDA supports only dof=1, got dof={dof}")
        if not _is_int_not_bool(stencil_width) or stencil_width < 1:
            raise ValueError(f"DMDA stencil_width must be >= 1, got {stencil_width!r}")
        st = str(stencil_type).strip().lower()
        if st not in ("star", "box"):
            raise ValueError(f"Invalid DMDA stencil_type {stencil_type!r}")
        bcm = str(bc).strip().lower()
        if bcm not in ("dirichlet", "neumann"):
            raise ValueError(f"Invalid DMDA bc {bc!r}; expected 'dirichlet' or 'neumann'")
        if lx <= 0.0 or ly <= 0.0:
            raise ValueError("DMDA domain lengths lx, ly must be > 0")

        self.nx = nx
        self.ny = ny
        self.nz = nz
        self.dof = dof
        self.stencil_width = stencil_width
        self.stencil_type = st
        self.bc = bcm
        self.lx = float(lx)
        self.ly = float(ly)
        self.hx = self.lx / (nx + 1)
        self.hy = self.ly / (ny + 1) if ny > 1 else self.lx / (nx + 1)

    @property
    def num_points(self) -> int:
        return self.nx * self.ny * self.nz

    def coordinates(self) -> list[tuple[float, float]]:
        coords: list[tuple[float, float]] = []
        for j in range(self.ny):
            y = (j + 1) * self.hy if self.ny > 1 else 0.0
            for i in range(self.nx):
                x = (i + 1) * self.hx
                coords.append((x, y))
        return coords

    def create_global_vec(self) -> Vec:
        return Vec.zeros(self.num_points * self.dof)

    def create_local_vec(self) -> Vec:
        sw = self.stencil_width
        if self.ny == 1:
            return Vec.zeros((self.nx + 2 * sw) * self.dof)
        return Vec.zeros((self.nx + 2 * sw) * (self.ny + 2 * sw) * self.dof)

    def global_to_local(self, gvec: Vec) -> Vec:
        if len(gvec) != self.num_points * self.dof:
            raise ValueError("Global Vec length mismatch for DMDA")
        sw = self.stencil_width
        lvec = self.create_local_vec()
        if self.ny == 1:
            for i in range(self.nx):
                for d in range(self.dof):
                    lvec[(i + sw) * self.dof + d] = gvec[i * self.dof + d]
            if self.bc == "neumann":
                for k in range(sw):
                    for d in range(self.dof):
                        lvec[k * self.dof + d] = gvec[d]
                        lvec[(self.nx + sw + k) * self.dof + d] = gvec[(self.nx - 1) * self.dof + d]
            return lvec

        lw = self.nx + 2 * sw
        if self.bc == "neumann":
            lh = self.ny + 2 * sw
            for lj in range(lh):
                gj = min(max(0, lj - sw), self.ny - 1)
                for li in range(lw):
                    gi = min(max(0, li - sw), self.nx - 1)
                    gidx = (gj * self.nx + gi) * self.dof
                    lidx = (lj * lw + li) * self.dof
                    for d in range(self.dof):
                        lvec[lidx + d] = gvec[gidx + d]
            return lvec

        for j in range(self.ny):
            for i in range(self.nx):
                gidx = (j * self.nx + i) * self.dof
                lidx = ((j + sw) * lw + (i + sw)) * self.dof
                for d in range(self.dof):
                    lvec[lidx + d] = gvec[gidx + d]
        return lvec

    def local_to_global(self, lvec: Vec) -> Vec:
        sw = self.stencil_width
        gvec = self.create_global_vec()
        if self.ny == 1:
            if len(lvec) != (self.nx + 2 * sw) * self.dof:
                raise ValueError("Local Vec length mismatch for 1D DMDA")
            for i in range(self.nx):
                for d in range(self.dof):
                    gvec[i * self.dof + d] = lvec[(i + sw) * self.dof + d]
            return gvec
        lw = self.nx + 2 * sw
        if len(lvec) != lw * (self.ny + 2 * sw) * self.dof:
            raise ValueError("Local Vec length mismatch for 2D DMDA")
        for j in range(self.ny):
            for i in range(self.nx):
                gidx = (j * self.nx + i) * self.dof
                lidx = ((j + sw) * lw + (i + sw)) * self.dof
                for d in range(self.dof):
                    gvec[gidx + d] = lvec[lidx + d]
        return gvec

    def assemble_laplacian(
        self, rhs_fn: Callable[[float, float], float] | None = None
    ) -> tuple[Mat, Vec]:
        n = self.nx * self.ny
        A = Mat(n, n)
        b_vals: list[float] = [0.0] * n
        inv_hx2 = 1.0 / (self.hx * self.hx)
        inv_hy2 = 1.0 / (self.hy * self.hy)

        if self.ny == 1:
            for i in range(self.nx):
                x = (i + 1) * self.hx
                diag = 2.0 * inv_hx2
                if self.bc == "neumann":
                    if i == 0:
                        diag -= inv_hx2
                        diag += 1e-8  # gauge fix for pure Neumann
                    if i == self.nx - 1:
                        diag -= inv_hx2
                A.set_value(i, i, diag)
                if i > 0:
                    A.set_value(i, i - 1, -inv_hx2)
                if i + 1 < self.nx:
                    A.set_value(i, i + 1, -inv_hx2)
                b_vals[i] = float(rhs_fn(x, 0.0)) if rhs_fn is not None else 1.0
        else:
            for j in range(self.ny):
                y = (j + 1) * self.hy
                for i in range(self.nx):
                    x = (i + 1) * self.hx
                    row = j * self.nx + i
                    diag = 2.0 * inv_hx2 + 2.0 * inv_hy2
                    if self.bc == "neumann":
                        if i == 0:
                            diag -= inv_hx2
                        if i == self.nx - 1:
                            diag -= inv_hx2
                        if j == 0:
                            diag -= inv_hy2
                        if j == self.ny - 1:
                            diag -= inv_hy2
                        if i == 0 and j == 0:
                            diag += 1e-8
                    A.set_value(row, row, diag)
                    if i > 0:
                        A.set_value(row, row - 1, -inv_hx2)
                    if i + 1 < self.nx:
                        A.set_value(row, row + 1, -inv_hx2)
                    if j > 0:
                        A.set_value(row, row - self.nx, -inv_hy2)
                    if j + 1 < self.ny:
                        A.set_value(row, row + self.nx, -inv_hy2)
                    b_vals[row] = float(rhs_fn(x, y)) if rhs_fn is not None else 1.0

        A.assembly_begin()
        A.assembly_end()
        return A, Vec(b_vals)

    def render_field_to_vdi(
        self,
        ws: VDIWorkstation,
        field: Vec | Sequence[float],
        title: str = "DMDA 2D Scalar Field",
    ) -> VDIWorkstation:
        vals = _as_float_list(field)
        expected = self.nx * self.ny
        if len(vals) != expected:
            raise ValueError(
                f"DMDA.render_field_to_vdi expected {expected} values, got {len(vals)}"
            )
        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_bkcolor(0)
        ws.v_clrwk()

        # Title
        ws.vst_color(1)
        ws.vst_height(max(10, min(16, ws.height // 20)))
        ws.vst_alignment(ALI_CENTER, ALI_TOP)
        ws.v_gtext(ws.width // 2, 6, title[:48])

        margin_x = max(24, ws.width // 12)
        margin_top = max(28, ws.height // 10)
        margin_bot = max(28, ws.height // 10)
        plot_w = max(20, ws.width - 2 * margin_x)
        plot_h = max(20, ws.height - margin_top - margin_bot)

        vmin = min(vals)
        vmax = max(vals)
        span = vmax - vmin if abs(vmax - vmin) > 1e-30 else 1.0
        # Map scalar range onto GEM color indices (4=blue, 5=cyan, 3=green, 6=yellow, 2=red)
        ramp = (4, 5, 3, 6, 2)

        ws.vsf_interior(FIS_SOLID)
        cw = plot_w / self.nx
        ch = plot_h / self.ny
        for j in range(self.ny):
            for i in range(self.nx):
                v = vals[j * self.nx + i]
                norm = max(0.0, min(1.0, (v - vmin) / span))
                cidx = ramp[min(len(ramp) - 1, int(norm * len(ramp)))]
                x1 = int(round(margin_x + i * cw))
                y1 = int(round(margin_top + (self.ny - 1 - j) * ch))
                x2 = int(round(margin_x + (i + 1) * cw))
                y2 = int(round(margin_top + (self.ny - j) * ch))
                ws.vsf_color(cidx)
                ws.vsl_color(cidx)
                ws.v_bar(x1, y1, x2, y2)

        # Frame border
        ws.vsf_interior(FIS_HOLLOW)
        ws.vsl_color(1)
        ws.vsl_type(LT_SOLID)
        ws.v_rbox(margin_x, margin_top, margin_x + plot_w, margin_top + plot_h)

        # Min/Max caption
        ws.vst_alignment(ALI_LEFT, ALI_TOP)
        ws.vst_height(10)
        ws.v_gtext(
            margin_x,
            margin_top + plot_h + 6,
            f"min={vmin:.3e}  max={vmax:.3e}  grid={self.nx}x{self.ny}",
        )
        return ws


class DMPlex:
    """Unstructured mesh represented as a stratified Hasse-diagram DAG."""

    def __init__(self, dim: int = 2) -> None:
        if not _is_int_not_bool(dim) or dim < 1:
            raise ValueError(f"DMPlex dimension must be >= 1, got {dim!r}")
        self.dim = dim
        self._strata: dict[int, int] = {}
        self._cones: dict[int, list[int]] = {}
        self._supports: dict[int, list[int]] = {}
        self._coords: dict[int, tuple[float, float]] = {}

    def add_point(
        self,
        point_id: int,
        stratum: int,
        coords: tuple[float, float] | None = None,
    ) -> None:
        if not (_is_int_not_bool(point_id) and _is_int_not_bool(stratum)):
            raise ValueError("DMPlex point_id and stratum must be integers")
        if stratum < 0 or stratum > self.dim:
            raise ValueError(f"Stratum {stratum} out of range [0, {self.dim}]")
        if point_id in self._strata and self._strata[point_id] != stratum:
            raise ValueError(
                f"Cannot change stratum of existing DMPlex point {point_id} "
                f"from {self._strata[point_id]} to {stratum}"
            )
        self._strata[point_id] = stratum
        self._cones.setdefault(point_id, [])
        self._supports.setdefault(point_id, [])
        if coords is not None:
            self._coords[point_id] = (float(coords[0]), float(coords[1]))

    def add_cone_edge(self, parent: int, child: int) -> None:
        if parent not in self._strata or child not in self._strata:
            raise KeyError("Both parent and child points must exist in DMPlex")
        if parent == child:
            raise ValueError("Cannot add self-loop in DMPlex DAG")
        if self._strata[parent] <= self._strata[child]:
            raise ValueError(
                f"DMPlex cone edge requires stratum(parent) > stratum(child), got {self._strata[parent]} -> {self._strata[child]}"
            )
        # Cycle check: ensure parent is not reachable from child in cones
        if parent in self.get_transitive_closure(child, use_cone=True):
            raise ValueError("Adding cone edge would create a cycle in DMPlex DAG")
        if child not in self._cones[parent]:
            self._cones[parent].append(child)
        if parent not in self._supports[child]:
            self._supports[child].append(parent)

    def _require_point(self, p: int) -> None:
        if p not in self._strata:
            raise KeyError(f"Unknown DMPlex point {p!r}")

    def get_cone(self, p: int) -> list[int]:
        self._require_point(p)
        return list(self._cones[p])

    cone = get_cone

    def get_support(self, p: int) -> list[int]:
        self._require_point(p)
        return list(self._supports[p])

    support = get_support

    def get_transitive_closure(self, p: int, use_cone: bool = True) -> list[int]:
        self._require_point(p)
        adj = self._cones if use_cone else self._supports
        visited: set[int] = set()
        order: list[int] = []
        queue: deque[int] = deque([p])
        while queue:
            cur = queue.popleft()
            if cur in visited:
                continue
            visited.add(cur)
            order.append(cur)
            for nxt in adj.get(cur, ()):
                if nxt not in visited:
                    queue.append(nxt)
        return order

    def stratum_points(self, stratum: int) -> list[int]:
        return [p for p, s in self._strata.items() if s == stratum]

    def num_vertices(self) -> int:
        return len(self.stratum_points(0))

    def num_edges(self) -> int:
        return len(self.stratum_points(1))

    def num_cells(self) -> int:
        return len(self.stratum_points(self.dim))

    @classmethod
    def unit_square_tri(cls, nx: int, ny: int) -> "DMPlex":
        if not (_is_int_not_bool(nx) and _is_int_not_bool(ny)) or nx < 1 or ny < 1:
            raise ValueError(f"DMPlex.unit_square_tri requires nx >= 1, ny >= 1, got ({nx}, {ny})")
        plex = cls(dim=2)
        hx = 1.0 / nx
        hy = 1.0 / ny
        n_verts = (nx + 1) * (ny + 1)
        # Stratum 0: vertices [0 .. n_verts-1]
        for j in range(ny + 1):
            for i in range(nx + 1):
                vid = j * (nx + 1) + i
                plex.add_point(vid, 0, coords=(i * hx, j * hy))

        # Helper for unique edge creation (stratum 1)
        edge_map: dict[tuple[int, int], int] = {}
        next_id = n_verts

        def get_or_add_edge(u: int, v: int) -> int:
            nonlocal next_id
            key = (u, v) if u < v else (v, u)
            eid = edge_map.get(key)
            if eid is None:
                eid = next_id
                next_id += 1
                edge_map[key] = eid
                plex.add_point(eid, 1)
                plex.add_cone_edge(eid, key[0])
                plex.add_cone_edge(eid, key[1])
            return eid

        # Stratum 2: 2*nx*ny triangular cells
        for j in range(ny):
            for i in range(nx):
                v00 = j * (nx + 1) + i
                v10 = j * (nx + 1) + (i + 1)
                v01 = (j + 1) * (nx + 1) + i
                v11 = (j + 1) * (nx + 1) + (i + 1)
                for tri in ((v00, v10, v11), (v00, v11, v01)):
                    e0 = get_or_add_edge(tri[0], tri[1])
                    e1 = get_or_add_edge(tri[1], tri[2])
                    e2 = get_or_add_edge(tri[2], tri[0])
                    cid = next_id
                    next_id += 1
                    plex.add_point(cid, 2)
                    plex.add_cone_edge(cid, e0)
                    plex.add_cone_edge(cid, e1)
                    plex.add_cone_edge(cid, e2)
        return plex

    def assemble_laplacian(
        self, rhs_fn: Callable[[float, float], float] | None = None
    ) -> tuple[Mat, Vec]:
        """P1 linear finite element stiffness matrix for -Laplacian u = f on DMPlex."""
        verts = sorted(self.stratum_points(0))
        n = len(verts)
        if n == 0:
            raise ValueError("DMPlex has no vertices")
        v_to_idx = {v: idx for idx, v in enumerate(verts)}
        A = Mat(n, n)
        b_vals = [0.0] * n

        for cid in self.stratum_points(2):
            closure = self.get_transitive_closure(cid, use_cone=True)
            tri_verts = [p for p in closure if self._strata[p] == 0]
            if len(tri_verts) != 3:
                continue
            (x0, y0), (x1, y1), (x2, y2) = (self._coords[v] for v in tri_verts)
            det = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
            area = 0.5 * abs(det)
            if area <= 1e-18:
                continue
            # Gradients of barycentric basis functions: grad phi_k = (b_k, c_k) / (2 * area_signed)
            b_coef = [y1 - y2, y2 - y0, y0 - y1]
            c_coef = [x2 - x1, x0 - x2, x1 - x0]
            denom = 4.0 * area
            f_val = (
                float(rhs_fn((x0 + x1 + x2) / 3.0, (y0 + y1 + y2) / 3.0))
                if rhs_fn is not None
                else 1.0
            )
            for a_i in range(3):
                ia = v_to_idx[tri_verts[a_i]]
                b_vals[ia] += f_val * area / 3.0
                for b_i in range(3):
                    ib = v_to_idx[tri_verts[b_i]]
                    ke = (b_coef[a_i] * b_coef[b_i] + c_coef[a_i] * c_coef[b_i]) / denom
                    A.set_value(ia, ib, ke, mode=ADD_VALUES)

        # Enforce homogeneous Dirichlet boundary conditions on unit square boundary
        bdry_indices: set[int] = set()
        for v in verts:
            x, y = self._coords.get(v, (0.5, 0.5))
            if abs(x) < 1e-12 or abs(x - 1.0) < 1e-12 or abs(y) < 1e-12 or abs(y - 1.0) < 1e-12:
                idx = v_to_idx[v]
                bdry_indices.add(idx)
                A._staging[idx] = {idx: 1.0}
                b_vals[idx] = 0.0

        # Eliminate boundary columns from interior rows so A remains strictly SPD
        for r in range(n):
            if r not in bdry_indices:
                row_dict = A._staging[r]
                for c in bdry_indices:
                    row_dict.pop(c, None)

        A.assembly_begin()
        A.assembly_end()
        return A, Vec(b_vals)


# ---------------------------------------------------------------------------
# SNES: Nonlinear Newton-Raphson + Armijo Line Search
# ---------------------------------------------------------------------------

class SNES:
    """Nonlinear equation solver F(x) = 0 with Newton + Armijo backtracking."""

    def __init__(
        self,
        snes_type: str = "newtonls",
        rtol: float = 1e-8,
        abstol: float = 1e-12,
        atol: float | None = None,
        stol: float = 1e-12,
        maxits: int = 50,
        maxf: int = 1000,
        fd_eps: float = 1e-7,
    ) -> None:
        st = str(snes_type).strip().lower()
        if st not in ("newtonls", "newtontr"):
            raise ValueError(f"Unknown SNES type {snes_type!r}")
        eff_abstol = float(atol if atol is not None else abstol)
        if rtol <= 0.0 or eff_abstol < 0.0 or stol < 0.0:
            raise ValueError("SNES tolerances must satisfy rtol > 0, abstol >= 0, stol >= 0")
        if not _is_int_not_bool(maxits) or maxits < 1:
            raise ValueError(f"SNES maxits must be >= 1, got {maxits!r}")
        self.snes_type = st
        self.rtol = float(rtol)
        self.abstol = eff_abstol
        self.stol = float(stol)
        self.maxits = maxits
        self.maxf = max(1, int(maxf))
        self.fd_eps = float(fd_eps)

    @classmethod
    def from_options(
        cls, opts: PetscOptions | str | Sequence[str] | dict[str, Any]
    ) -> "SNES":
        db = _coerce_options(opts)
        snes_type = db.get_string("snes_type", "newtonls") or "newtonls"
        rtol = db.get_real("snes_rtol", 1e-8)
        abstol = db.get_real("snes_atol", db.get_real("snes_abstol", 1e-12))
        stol = db.get_real("snes_stol", 1e-12)
        maxits = db.get_int("snes_max_it", db.get_int("snes_maxits", 50))
        return cls(
            snes_type=snes_type,
            rtol=rtol if rtol is not None else 1e-8,
            abstol=abstol if abstol is not None else 1e-12,
            stol=stol if stol is not None else 1e-12,
            maxits=maxits if maxits is not None else 50,
        )

    def _compute_jacobian(
        self,
        residual_fn: Callable[[Vec], Vec],
        x: Vec,
        jac_fn: Callable[[Vec], Mat] | None,
    ) -> list[list[float]]:
        if jac_fn is not None:
            J = jac_fn(x)
            return J.to_dense() if isinstance(J, Mat) else [list(row) for row in J]
        n = len(x)
        jac = [[0.0] * n for _ in range(n)]
        for j in range(n):
            h = self.fd_eps * (1.0 + abs(x[j]))
            xp = x.copy()
            xm = x.copy()
            xp[j] = x[j] + h
            xm[j] = x[j] - h
            fp = Vec(_as_float_list(residual_fn(xp)))
            fm = Vec(_as_float_list(residual_fn(xm)))
            inv_2h = 1.0 / (2.0 * h)
            for i in range(n):
                jac[i][j] = (fp[i] - fm[i]) * inv_2h
        return jac

    def solve(
        self,
        residual_fn: Callable[[Vec], Vec],
        x0: Vec | Sequence[float],
        jac_fn: Callable[[Vec], Mat] | None = None,
    ) -> SolveResult:
        x = Vec(_as_float_list(x0))
        F = Vec(_as_float_list(residual_fn(x)))
        if len(F) != len(x):
            raise ValueError(
                f"SNES residual dimension {len(F)} does not match state dimension {len(x)}"
            )
        f0_norm = F.norm(2)
        fnorm = f0_norm
        history: list[float] = [f0_norm]
        monitor_log: list[str] = [f"  0 SNES Function norm {f0_norm:.12e}"]
        fevals = 1

        if not math.isfinite(f0_norm):
            return SolveResult(
                x=x,
                residual_norm=f0_norm,
                iterations=0,
                converged=False,
                history=history,
                reason=SNES_DIVERGED_FNORM_NAN,
                solver_type="snes",
                monitor_log=monitor_log,
            )
        if f0_norm <= self.abstol:
            return SolveResult(
                x=x,
                residual_norm=f0_norm,
                iterations=0,
                converged=True,
                history=history,
                reason=SNES_CONVERGED_FNORM_ABS,
                solver_type="snes",
                monitor_log=monitor_log,
            )

        it = 0
        converged = False
        reason = SNES_DIVERGED_MAX_IT

        for it in range(1, self.maxits + 1):
            if fevals >= self.maxf:
                reason = SNES_DIVERGED_MAX_IT
                break
            J = self._compute_jacobian(residual_fn, x, jac_fn)
            fevals += 2 * len(x) if jac_fn is None else 0
            rhs = [-val for val in F._data]
            dx_list = _solve_dense_linear(J, rhs)
            if dx_list is None:
                reason = SNES_DIVERGED_LINEAR_SOLVE
                converged = False
                break
            dx = Vec(dx_list)

            # Armijo backtracking line search (SNESLineSearchBT)
            lam = 1.0
            accepted = False
            x_next = x
            F_next = F
            fnorm_next = fnorm
            while lam >= 1e-10:
                cand = x + lam * dx
                F_cand = Vec(_as_float_list(residual_fn(cand)))
                fevals += 1
                cand_norm = F_cand.norm(2)
                if math.isfinite(cand_norm) and cand_norm <= (1.0 - 1e-4 * lam) * fnorm:
                    x_next = cand
                    F_next = F_cand
                    fnorm_next = cand_norm
                    accepted = True
                    break
                lam *= 0.5

            if not accepted:
                reason = SNES_DIVERGED_LINE_SEARCH
                converged = False
                break

            step_norm = (lam * dx).norm(2)
            xnorm = x.norm(2)
            x = x_next
            F = F_next
            fnorm = fnorm_next
            history.append(fnorm)
            monitor_log.append(f"  {it} SNES Function norm {fnorm:.12e}")

            if fnorm <= self.abstol:
                converged = True
                reason = SNES_CONVERGED_FNORM_ABS
                break
            if fnorm <= self.rtol * f0_norm:
                converged = True
                reason = SNES_CONVERGED_FNORM_RELATIVE
                break
            if self.stol > 0.0 and xnorm > 0.0 and step_norm <= self.stol * xnorm:
                converged = True
                reason = SNES_CONVERGED_SNORM_RELATIVE
                break

        return SolveResult(
            x=x,
            residual_norm=fnorm,
            iterations=it,
            converged=converged,
            history=history,
            reason=reason,
            solver_type="snes",
            monitor_log=monitor_log,
        )


# ---------------------------------------------------------------------------
# TS: ODE / DAE Time-Stepping (euler, rk2, rk4, beuler, cn)
# ---------------------------------------------------------------------------

VALID_TS_METHODS = ("euler", "rk2", "rk4", "beuler", "cn")


class TS:
    """Time-stepping ODE/DAE integrator inspired by PETSc TS."""

    def __init__(
        self,
        method: str = "rk4",
        dt: float = 0.01,
        max_steps: int = 100000,
    ) -> None:
        m = str(method).strip().lower()
        if m not in VALID_TS_METHODS:
            raise ValueError(
                f"Unknown TS method {method!r}; expected one of {VALID_TS_METHODS}"
            )
        fdt = float(dt)
        if not math.isfinite(fdt) or fdt <= 0.0:
            raise ValueError(f"TS time step dt must be > 0, got {dt}")
        if not _is_int_not_bool(max_steps) or max_steps < 1:
            raise ValueError(f"TS max_steps must be >= 1, got {max_steps!r}")
        self.method = m
        self.dt = fdt
        self.max_steps = max_steps
        self._ifunction: Callable[[float, Vec, Vec], Vec] | None = None
        self._rhs_function: Callable[[float, Vec], Vec] | None = None

    def set_ifunction(self, fn: Callable[[float, Vec, Vec], Vec]) -> None:
        self._ifunction = fn

    def set_rhs_function(self, fn: Callable[[float, Vec], Vec]) -> None:
        self._rhs_function = fn

    @classmethod
    def from_options(
        cls, opts: PetscOptions | str | Sequence[str] | dict[str, Any]
    ) -> "TS":
        db = _coerce_options(opts)
        method = db.get_string("ts_type", db.get_string("ts_method", "rk4")) or "rk4"
        dt = db.get_real("ts_dt", 0.01)
        max_steps = db.get_int("ts_max_steps", 100000)
        return cls(
            method=method,
            dt=dt if dt is not None else 0.01,
            max_steps=max_steps if max_steps is not None else 100000,
        )

    def solve(
        self,
        rhs_fn: Callable[[float, Vec], Vec] | None,
        u0: Vec | Sequence[float],
        t0: float = 0.0,
        t_end: float = 1.0,
        ifunction: Callable[[float, Vec, Vec], Vec] | None = None,
    ) -> SolveResult:
        t_start = float(t0)
        t_stop = float(t_end)
        if not math.isfinite(t_start) or not math.isfinite(t_stop):
            raise ValueError(f"TS t0 ({t0!r}) and t_end ({t_end!r}) must be finite")
        if not math.isfinite(float(self.dt)) or float(self.dt) <= 0.0:
            raise ValueError(f"TS dt ({self.dt!r}) must be positive and finite")
        if t_stop < t_start:
            raise ValueError(f"TS t_end ({t_stop}) must be >= t0 ({t_start})")
        eff_rhs = rhs_fn if rhs_fn is not None else self._rhs_function
        eff_ifunc = ifunction if ifunction is not None else self._ifunction
        if eff_rhs is None and eff_ifunc is None:
            raise ValueError("TS.solve requires rhs_fn or ifunction")

        u = Vec(_as_float_list(u0))
        t = t_start
        times: list[float] = [t]
        trajectory: list[tuple[float, list[float]]] = [(t, u.to_list())]
        history: list[float] = [u.norm(2)]
        steps = 0
        snes = SNES(rtol=1e-10, abstol=1e-12, maxits=30)

        while t < t_stop - 1e-14 and steps < self.max_steps:
            h = min(self.dt, t_stop - t)
            if eff_ifunc is not None:
                # Implicit backward Euler for DAE F(t_{n+1}, u_{n+1}, (u_{n+1} - u_n)/h) = 0
                u_prev = u.copy()
                t_next = t + h

                def dae_res(u_cand: Vec) -> Vec:
                    u_dot = (u_cand - u_prev) / h
                    return Vec(_as_float_list(eff_ifunc(t_next, u_cand, u_dot)))

                sres = snes.solve(dae_res, u_prev)
                if not sres.converged:
                    return SolveResult(
                        x=u,
                        residual_norm=sres.residual_norm,
                        iterations=steps,
                        converged=False,
                        history=history,
                        reason=TS_DIVERGED_NONLINEAR_SOLVE,
                        solver_type=f"ts:{self.method}",
                        trajectory=trajectory,
                        times=times,
                    )
                u = sres.x
            elif self.method == "euler":
                k1 = Vec(_as_float_list(eff_rhs(t, u)))  # type: ignore[misc]
                u = u + h * k1
            elif self.method == "rk2":
                k1 = Vec(_as_float_list(eff_rhs(t, u)))  # type: ignore[misc]
                k2 = Vec(_as_float_list(eff_rhs(t + 0.5 * h, u + (0.5 * h) * k1)))  # type: ignore[misc]
                u = u + h * k2
            elif self.method == "rk4":
                k1 = Vec(_as_float_list(eff_rhs(t, u)))  # type: ignore[misc]
                k2 = Vec(_as_float_list(eff_rhs(t + 0.5 * h, u + (0.5 * h) * k1)))  # type: ignore[misc]
                k3 = Vec(_as_float_list(eff_rhs(t + 0.5 * h, u + (0.5 * h) * k2)))  # type: ignore[misc]
                k4 = Vec(_as_float_list(eff_rhs(t + h, u + h * k3)))  # type: ignore[misc]
                u = u + (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
            elif self.method == "beuler":
                u_prev = u.copy()
                t_next = t + h

                def be_res(u_cand: Vec) -> Vec:
                    g_next = Vec(_as_float_list(eff_rhs(t_next, u_cand)))  # type: ignore[misc]
                    return u_cand - u_prev - h * g_next

                sres = snes.solve(be_res, u_prev)
                if not sres.converged:
                    return SolveResult(
                        x=u,
                        residual_norm=sres.residual_norm,
                        iterations=steps,
                        converged=False,
                        history=history,
                        reason=TS_DIVERGED_NONLINEAR_SOLVE,
                        solver_type="ts:beuler",
                        trajectory=trajectory,
                        times=times,
                    )
                u = sres.x
            elif self.method == "cn":
                u_prev = u.copy()
                g_prev = Vec(_as_float_list(eff_rhs(t, u_prev)))  # type: ignore[misc]
                t_next = t + h

                def cn_res(u_cand: Vec) -> Vec:
                    g_next = Vec(_as_float_list(eff_rhs(t_next, u_cand)))  # type: ignore[misc]
                    return u_cand - u_prev - (0.5 * h) * (g_prev + g_next)

                sres = snes.solve(cn_res, u_prev)
                if not sres.converged:
                    return SolveResult(
                        x=u,
                        residual_norm=sres.residual_norm,
                        iterations=steps,
                        converged=False,
                        history=history,
                        reason=TS_DIVERGED_NONLINEAR_SOLVE,
                        solver_type="ts:cn",
                        trajectory=trajectory,
                        times=times,
                    )
                u = sres.x

            t = t + h
            if abs(t - t_stop) <= 1e-14:
                t = t_stop
            steps += 1
            times.append(t)
            trajectory.append((t, u.to_list()))
            history.append(u.norm(2))

        if t < t_stop - 1e-14:
            return SolveResult(
                x=u,
                residual_norm=abs(t_stop - t),
                iterations=steps,
                converged=False,
                history=history,
                reason=TS_DIVERGED_MAX_STEPS,
                solver_type=f"ts:{self.method}",
                trajectory=trajectory,
                times=times,
            )

        return SolveResult(
            x=u,
            residual_norm=0.0,
            iterations=steps,
            converged=True,
            history=history,
            reason=TS_CONVERGED_TIME,
            solver_type=f"ts:{self.method}",
            trajectory=trajectory,
            times=times,
        )


# ---------------------------------------------------------------------------
# Tao: Unconstrained & Box-Constrained Optimization (gd, lmvm, blmvm)
# ---------------------------------------------------------------------------

VALID_TAO_TYPES = ("gd", "lmvm", "blmvm", "lbfgs")


class Tao:
    """Optimization solver inspired by PETSc TAO (gd, lmvm L-BFGS, blmvm)."""

    def __init__(
        self,
        tao_type: str = "blmvm",
        method: str | None = None,
        maxits: int = 100,
        gtol: float = 1e-6,
        ftol: float = 1e-12,
        fd_eps: float = 1e-6,
        m_hist: int = 10,
    ) -> None:
        tt = str(method if method is not None else tao_type).strip().lower()
        if tt not in VALID_TAO_TYPES:
            raise ValueError(
                f"Unknown Tao type {tt!r}; expected one of {VALID_TAO_TYPES}"
            )
        if not _is_int_not_bool(maxits) or maxits < 1:
            raise ValueError(f"Tao maxits must be >= 1, got {maxits!r}")
        if gtol <= 0.0 or ftol < 0.0:
            raise ValueError("Tao tolerances must satisfy gtol > 0 and ftol >= 0")
        self.tao_type = "lmvm" if tt == "lbfgs" else tt
        self.maxits = maxits
        self.gtol = float(gtol)
        self.ftol = float(ftol)
        self.fd_eps = float(fd_eps)
        self.m_hist = max(2, int(m_hist))

    @classmethod
    def from_options(
        cls, opts: PetscOptions | str | Sequence[str] | dict[str, Any]
    ) -> "Tao":
        db = _coerce_options(opts)
        tt = db.get_string("tao_type", "blmvm") or "blmvm"
        maxits = db.get_int("tao_max_it", db.get_int("tao_maxits", 100))
        gtol = db.get_real("tao_gatol", db.get_real("tao_gtol", 1e-6))
        ftol = db.get_real("tao_fatol", db.get_real("tao_ftol", 1e-12))
        return cls(
            tao_type=tt,
            maxits=maxits if maxits is not None else 100,
            gtol=gtol if gtol is not None else 1e-6,
            ftol=ftol if ftol is not None else 1e-12,
        )

    def _compute_grad(
        self,
        obj_fn: Callable[[Vec], float],
        x: Vec,
        grad_fn: Callable[[Vec], Vec] | None,
    ) -> Vec:
        if grad_fn is not None:
            return Vec(_as_float_list(grad_fn(x)))
        n = len(x)
        g = [0.0] * n
        for i in range(n):
            h = self.fd_eps * (1.0 + abs(x[i]))
            xp = x.copy()
            xm = x.copy()
            xp[i] = x[i] + h
            xm[i] = x[i] - h
            g[i] = (float(obj_fn(xp)) - float(obj_fn(xm))) / (2.0 * h)
        return Vec(g)

    @staticmethod
    def _project(x: Vec, lo: list[float] | None, hi: list[float] | None) -> Vec:
        if lo is None or hi is None:
            return x.copy()
        return Vec([max(lo[i], min(hi[i], x[i])) for i in range(len(x))])

    def _proj_grad_norm(
        self, x: Vec, g: Vec, lo: list[float] | None, hi: list[float] | None
    ) -> float:
        if lo is None or hi is None:
            return g.norm(2)
        return (self._project(x - g, lo, hi) - x).norm(2)

    @staticmethod
    def _active_mask(
        x: Vec, g: Vec, lo: list[float] | None, hi: list[float] | None
    ) -> list[bool]:
        n = len(x)
        if lo is None or hi is None:
            return [False] * n
        active = [False] * n
        for i in range(n):
            tol_lo = 1e-12 * (1.0 + abs(lo[i])) if math.isfinite(lo[i]) else 0.0
            tol_hi = 1e-12 * (1.0 + abs(hi[i])) if math.isfinite(hi[i]) else 0.0
            at_lo = math.isfinite(lo[i]) and x[i] <= lo[i] + tol_lo and g[i] >= 0.0
            at_hi = math.isfinite(hi[i]) and x[i] >= hi[i] - tol_hi and g[i] <= 0.0
            if at_lo or at_hi:
                active[i] = True
        return active

    @staticmethod
    def _two_loop_lbfgs(
        g: Vec,
        s_hist: list[Vec],
        y_hist: list[Vec],
        rho_hist: list[float],
    ) -> Vec:
        if not s_hist:
            return -g
        q = g.copy()
        m = len(s_hist)
        alphas = [0.0] * m
        for i in range(m - 1, -1, -1):
            alphas[i] = rho_hist[i] * s_hist[i].dot(q)
            q.axpy(-alphas[i], y_hist[i])
        sy = s_hist[-1].dot(y_hist[-1])
        yy = y_hist[-1].dot(y_hist[-1])
        gamma = sy / yy if yy > 1e-300 and math.isfinite(sy / yy) else 1.0
        r = gamma * q
        for i in range(m):
            beta = rho_hist[i] * y_hist[i].dot(r)
            r.axpy(alphas[i] - beta, s_hist[i])
        return -r

    def minimize(
        self,
        obj_fn: Callable[[Vec], float],
        x0: Vec | Sequence[float],
        grad_fn: Callable[[Vec], Vec] | None = None,
        bounds: tuple[Sequence[float], Sequence[float]] | None = None,
    ) -> SolveResult:
        x = Vec(_as_float_list(x0))
        n = len(x)
        lo_list: list[float] | None = None
        hi_list: list[float] | None = None
        if bounds is not None:
            if len(bounds) != 2:
                raise ValueError("Tao bounds must be a (lower, upper) 2-tuple")
            lo_list = _as_float_list(bounds[0])
            hi_list = _as_float_list(bounds[1])
            if len(lo_list) != n or len(hi_list) != n:
                raise ValueError(
                    f"Tao bounds length mismatch: expected {n}, got ({len(lo_list)}, {len(hi_list)})"
                )
            for i in range(n):
                if lo_list[i] > hi_list[i]:
                    raise ValueError(
                        f"Invalid Tao bounds at index {i}: lower {lo_list[i]} > upper {hi_list[i]}"
                    )
            x = self._project(x, lo_list, hi_list)

        fx = float(obj_fn(x))
        g = self._compute_grad(obj_fn, x, grad_fn)
        gnorm = self._proj_grad_norm(x, g, lo_list, hi_list)
        history: list[float] = [gnorm]

        if not math.isfinite(fx) or not math.isfinite(gnorm):
            return SolveResult(
                x=x,
                residual_norm=gnorm,
                iterations=0,
                converged=False,
                history=history,
                reason=TAO_DIVERGED_NAN,
                solver_type=f"tao:{self.tao_type}",
                objective=fx,
            )
        if gnorm <= self.gtol:
            return SolveResult(
                x=x,
                residual_norm=gnorm,
                iterations=0,
                converged=True,
                history=history,
                reason=TAO_CONVERGED_GATOL,
                solver_type=f"tao:{self.tao_type}",
                objective=fx,
            )

        s_hist: list[Vec] = []
        y_hist: list[Vec] = []
        rho_hist: list[float] = []
        prev_active: list[bool] | None = None
        it = 0
        converged = False
        reason = TAO_DIVERGED_MAXITS

        for it in range(1, self.maxits + 1):
            active = self._active_mask(x, g, lo_list, hi_list)
            if prev_active is not None and active != prev_active:
                s_hist.clear()
                y_hist.clear()
                rho_hist.clear()
            prev_active = active

            g_free = Vec([0.0 if active[i] else g[i] for i in range(n)])
            if self.tao_type == "gd":
                d = -g_free
            else:
                d = self._two_loop_lbfgs(g_free, s_hist, y_hist, rho_hist)
                if lo_list is not None and hi_list is not None:
                    d = Vec([0.0 if active[i] else d[i] for i in range(n)])
                if d.dot(g_free) >= 0.0 or d.norm(2) <= 1e-300:
                    d = -g_free

            if lo_list is not None and hi_list is not None and d.norm(2) <= 1e-300:
                d = self._project(x - g, lo_list, hi_list) - x

            # Projected Armijo + curvature-aware step expansion line search
            alpha = 1.0
            dg = g_free.dot(d)
            x_next = x
            fx_next = fx
            accepted = False
            cand = self._project(x + alpha * d, lo_list, hi_list)
            fcand = float(obj_fn(cand))
            step = cand - x
            expected_dec = g.dot(step)
            if (
                step.norm(2) > 0.0
                and expected_dec < 0.0
                and math.isfinite(fcand)
                and fcand <= fx + 1e-4 * expected_dec
            ):
                x_next = cand
                fx_next = fcand
                accepted = True
                # Expand step if unclipped and directional derivative shows strong remaining descent
                unclipped = lo_list is None or all(
                    abs(cand[i] - (x[i] + alpha * d[i])) <= 1e-14 for i in range(n)
                )
                if unclipped and dg < 0.0:
                    while alpha < 1e4:
                        g_cand = self._compute_grad(obj_fn, x_next, grad_fn)
                        g_cand_free = Vec([0.0 if active[i] else g_cand[i] for i in range(n)])
                        if g_cand_free.dot(d) >= 0.9 * dg:
                            break
                        na = 2.0 * alpha
                        cand2 = self._project(x + na * d, lo_list, hi_list)
                        fcand2 = float(obj_fn(cand2))
                        step2 = cand2 - x
                        exp2 = g.dot(step2)
                        if (
                            step2.norm(2) > 0.0
                            and exp2 < 0.0
                            and math.isfinite(fcand2)
                            and fcand2 <= fx + 1e-4 * exp2
                            and fcand2 < fx_next
                        ):
                            alpha = na
                            x_next = cand2
                            fx_next = fcand2
                        else:
                            break
            else:
                alpha *= 0.5
                while alpha >= 1e-12:
                    cand = self._project(x + alpha * d, lo_list, hi_list)
                    fcand = float(obj_fn(cand))
                    step = cand - x
                    expected_dec = g.dot(step)
                    if (
                        step.norm(2) > 0.0
                        and expected_dec < 0.0
                        and math.isfinite(fcand)
                        and fcand <= fx + 1e-4 * expected_dec
                    ):
                        x_next = cand
                        fx_next = fcand
                        accepted = True
                        break
                    alpha *= 0.5

            if not accepted:
                # Fallback small projected gradient step
                cand = self._project(x - 1e-6 * g_free, lo_list, hi_list)
                step_fb = cand - x
                if step_fb.norm(2) > 0.0:
                    fcand = float(obj_fn(cand))
                    if math.isfinite(fcand) and fcand < fx:
                        x_next = cand
                        fx_next = fcand
                        accepted = True

            if not accepted:
                if gnorm <= self.gtol:
                    converged = True
                    reason = TAO_CONVERGED_GATOL
                else:
                    converged = False
                    reason = TAO_DIVERGED_LS_FAILURE
                break

            g_next = self._compute_grad(obj_fn, x_next, grad_fn)
            active_next = self._active_mask(x_next, g_next, lo_list, hi_list)
            s = x_next - x
            y_raw = g_next - g
            if active_next == active:
                s_free = Vec([0.0 if active_next[i] else s[i] for i in range(n)])
                y_free = Vec([0.0 if active_next[i] else y_raw[i] for i in range(n)])
                sy = s_free.dot(y_free)
                if sy > 1e-12 * s_free.norm(2) * y_free.norm(2) and sy > 1e-300:
                    if len(s_hist) >= self.m_hist:
                        s_hist.pop(0)
                        y_hist.pop(0)
                        rho_hist.pop(0)
                    s_hist.append(s_free)
                    y_hist.append(y_free)
                    rho_hist.append(1.0 / sy)
            else:
                s_hist.clear()
                y_hist.clear()
                rho_hist.clear()
            prev_active = active_next

            f_diff = abs(fx - fx_next)
            x = x_next
            fx = fx_next
            g = g_next
            gnorm = self._proj_grad_norm(x, g, lo_list, hi_list)
            history.append(gnorm)

            if gnorm <= self.gtol:
                converged = True
                reason = TAO_CONVERGED_GATOL
                break
            if self.ftol > 0.0 and f_diff <= self.ftol and s.norm(2) <= self.gtol:
                converged = True
                reason = TAO_CONVERGED_FATOL
                break

        return SolveResult(
            x=x,
            residual_norm=gnorm,
            iterations=it,
            converged=converged,
            history=history,
            reason=reason,
            solver_type=f"tao:{self.tao_type}",
            objective=fx,
        )


# ---------------------------------------------------------------------------
# Built-in Benchmarks & PETScSuite Facade
# ---------------------------------------------------------------------------

def solve_poisson_1d(n: int = 16, ksp_type: str = "cg", pc_type: str = "jacobi") -> SolveResult:
    if n < 2:
        raise ValueError("Poisson 1D requires n >= 2")
    dm = DMDA(nx=n, ny=1)
    A, b = dm.assemble_laplacian()
    return KSP(ksp_type=ksp_type, pc=PC(pc_type), rtol=1e-10, maxits=500).solve(A, b)


def solve_poisson_2d(
    nx: int = 8, ny: int = 8, ksp_type: str = "cg", pc_type: str = "jacobi"
) -> SolveResult:
    if nx < 2 or ny < 2:
        raise ValueError("Poisson 2D requires nx >= 2 and ny >= 2")
    dm = DMDA(nx=nx, ny=ny)
    A, b = dm.assemble_laplacian()
    return KSP(ksp_type=ksp_type, pc=PC(pc_type), rtol=1e-10, maxits=500).solve(A, b)


def solve_heat_1d(
    n: int = 8, alpha: float = 0.1, dt: float = 0.01, t_end: float = 0.1, method: str = "cn"
) -> SolveResult:
    if n < 2 or alpha <= 0.0:
        raise ValueError("Heat equation requires n >= 2 and alpha > 0")
    dm = DMDA(nx=n, ny=1)
    A, _ = dm.assemble_laplacian()
    coords = dm.coordinates()
    u0 = Vec([math.sin(math.pi * x) for x, _ in coords])
    ts = TS(method=method, dt=dt)
    return ts.solve(lambda _t, u: (-alpha) * A.matvec(u), u0, t0=0.0, t_end=t_end)


def solve_bratu_1d(n: int = 10, lam: float = 1.0) -> SolveResult:
    """Solve 1D Bratu nonlinear PDE: -u'' - lam * exp(u) = 0 on (0,1), u(0)=u(1)=0."""
    if n < 2 or lam < 0.0:
        raise ValueError("Bratu benchmark requires n >= 2 and lam >= 0")
    dm = DMDA(nx=n, ny=1)
    A, _ = dm.assemble_laplacian()

    def bratu_res(u: Vec) -> Vec:
        au = A.matvec(u)
        return au - Vec([lam * math.exp(min(20.0, val)) for val in u])

    return SNES(rtol=1e-9, abstol=1e-10, maxits=30).solve(bratu_res, Vec.zeros(n))


def solve_rosenbrock(
    x0: Sequence[float] = (-1.2, 1.0), bounds: tuple[Sequence[float], Sequence[float]] | None = None
) -> SolveResult:
    def obj(x: Vec) -> float:
        return (1.0 - x[0]) ** 2 + 100.0 * (x[1] - x[0] ** 2) ** 2

    def grad(x: Vec) -> Vec:
        g0 = -2.0 * (1.0 - x[0]) - 400.0 * x[0] * (x[1] - x[0] ** 2)
        g1 = 200.0 * (x[1] - x[0] ** 2)
        return Vec([g0, g1])

    return Tao(tao_type="blmvm", maxits=200, gtol=1e-6).minimize(
        obj, Vec(x0), grad_fn=grad, bounds=bounds
    )


class PETScSuite:
    """Unified facade exposing PETSc classes, benchmarks, Graph plotting, and IFF export."""

    IS = IS
    Vec = Vec
    Mat = Mat
    DMDA = DMDA
    DMPlex = DMPlex
    PC = PC
    KSP = KSP
    SNES = SNES
    TS = TS
    Tao = Tao
    PetscOptions = PetscOptions
    SolveResult = SolveResult

    @staticmethod
    def run_poisson_benchmark(nx: int = 8, ny: int = 8) -> SolveResult:
        return solve_poisson_2d(nx=nx, ny=ny)

    @staticmethod
    def run_bratu_benchmark(n: int = 10, lam: float = 1.0) -> SolveResult:
        return solve_bratu_1d(n=n, lam=lam)

    @staticmethod
    def run_heat_benchmark(n: int = 8, alpha: float = 0.1) -> SolveResult:
        return solve_heat_1d(n=n, alpha=alpha)

    @staticmethod
    def run_rosenbrock_benchmark() -> SolveResult:
        return solve_rosenbrock()

    @staticmethod
    def plot_convergence(
        result: SolveResult, title: str = "PETSc Residual Convergence", log_y: bool = True
    ) -> GraphDocument:
        return GraphDocument.from_petsc_result(result, title=title, log_y=log_y)

    @staticmethod
    def export_iff(result: SolveResult) -> bytes:
        payload = json.dumps(result.to_dict(), sort_keys=True).encode("utf-8")
        return DRIEnvironment.iff_encode("PTSC", [("SOLV", payload)])
