"""Pure-stdlib Kloster A_tau(p), Causal Chiasm, Filtration Tomography, Canonical Hashing & Braille Plates."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, is_dataclass
import hashlib
import json
import math
from typing import Any, overload

CONTRACT = "zoe-frontier-chiasm/v1"
FIELDGLASS_CONTRACT = "fieldglass-causal-chiasm/v1"
DEFAULT_THRESHOLDS: tuple[float, ...] = (0.04, 0.08, 0.12, 0.18, 0.25, 0.35, 0.50)

TONAL_STATES: tuple[str, ...] = (
    "deep_shadow",
    "ink_linework",
    "dark_midtone",
    "botanical_mid",
    "warm_sepia",
    "aged_paper",
    "bright_cream",
    "paper_highlight",
)

# Standard Unicode Braille (U+2800..U+28FF) dot bit masks for (dy=0..3, dx=0..1)
DOT_BITS: tuple[tuple[int, int], ...] = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)

BAYER_4X4: tuple[tuple[float, float, float, float], ...] = (
    (0.0 / 16.0, 8.0 / 16.0, 2.0 / 16.0, 10.0 / 16.0),
    (12.0 / 16.0, 4.0 / 16.0, 14.0 / 16.0, 6.0 / 16.0),
    (3.0 / 16.0, 11.0 / 16.0, 1.0 / 16.0, 9.0 / 16.0),
    (15.0 / 16.0, 7.0 / 16.0, 13.0 / 16.0, 5.0 / 16.0),
)


def _norm_zero(val: float) -> float:
    return 0.0 if val == 0.0 else float(val)


def _require_finite_real(val: Any, name: str = "value") -> float:
    """Validate that val is a finite real scalar (rejecting bool, str, bytes, NaN, Inf)."""
    if isinstance(val, (bool, str, bytes, bytearray)):
        raise ValueError(f"{name} must be a finite real number, not {type(val).__name__}")
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite real number") from exc
    if not math.isfinite(num):
        raise ValueError(f"{name} must be finite")
    return _norm_zero(num)


def _require_int_not_bool(val: Any, name: str = "value") -> int:
    """Validate that val is an int and not a bool."""
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{name} must be an int, not {type(val).__name__}")
    return int(val)


def _is_sequence_dist(obj: Any) -> bool:
    return isinstance(obj, Sequence) and not isinstance(obj, (str, bytes, bytearray))


def _extract_values(
    dist: Sequence[float] | Mapping[str, float],
    *,
    allow_empty: bool = True,
    require_non_negative: bool = False,
) -> list[float]:
    if isinstance(dist, Mapping):
        if not allow_empty and len(dist) == 0:
            raise ValueError("distribution cannot be empty")
        vals: list[float] = []
        for k, v in dist.items():
            if not isinstance(k, str):
                raise ValueError("distribution mapping keys must be str")
            num = _require_finite_real(v, f"weight[{k!r}]")
            if require_non_negative and num < 0.0:
                raise ValueError(f"distribution weight[{k!r}] cannot be negative: {num}")
            vals.append(num)
        return vals
    if _is_sequence_dist(dist):
        if not allow_empty and len(dist) == 0:
            raise ValueError("distribution cannot be empty")
        vals = []
        for idx, v in enumerate(dist):
            num = _require_finite_real(v, f"weight[{idx}]")
            if require_non_negative and num < 0.0:
                raise ValueError(f"distribution weight[{idx}] cannot be negative: {num}")
            vals.append(num)
        return vals
    raise ValueError("distribution must be a Sequence[float] or Mapping[str, float]")


@overload
def normalize_dist(vals: Mapping[str, float]) -> dict[str, float]: ...


@overload
def normalize_dist(vals: Sequence[float]) -> list[float]: ...


def normalize_dist(
    vals: Sequence[float] | Mapping[str, float],
) -> list[float] | dict[str, float]:
    """Normalize a non-negative sequence or mapping so float64 weights sum strictly to 1.0."""
    if isinstance(vals, Mapping):
        if len(vals) == 0:
            raise ValueError("distribution cannot be empty")
        clean: dict[str, float] = {}
        for k, v in vals.items():
            if not isinstance(k, str):
                raise ValueError("distribution mapping keys must be str")
            num = _require_finite_real(v, f"weight[{k!r}]")
            if num < 0.0:
                raise ValueError(f"distribution weight[{k!r}] cannot be negative")
            clean[k] = num
        total = sum(clean.values())
        if not math.isfinite(total) or total <= 0.0:
            raise ValueError("distribution total weight must be positive and finite")
        norm = {k: _norm_zero(v / total) for k, v in clean.items()}
        max_k = max(norm, key=lambda k: norm[k])
        others = sum(v for k, v in norm.items() if k != max_k)
        norm[max_k] = _norm_zero(max(0.0, 1.0 - others))
        return norm

    if _is_sequence_dist(vals):
        if len(vals) == 0:
            raise ValueError("distribution cannot be empty")
        clean_seq: list[float] = []
        for idx, v in enumerate(vals):
            num = _require_finite_real(v, f"weight[{idx}]")
            if num < 0.0:
                raise ValueError(f"distribution weight[{idx}] cannot be negative")
            clean_seq.append(num)
        total = sum(clean_seq)
        if not math.isfinite(total) or total <= 0.0:
            raise ValueError("distribution total weight must be positive and finite")
        norm_seq = [_norm_zero(v / total) for v in clean_seq]
        max_idx = max(range(len(norm_seq)), key=lambda i: norm_seq[i])
        others = sum(norm_seq[i] for i in range(len(norm_seq)) if i != max_idx)
        norm_seq[max_idx] = _norm_zero(max(0.0, 1.0 - others))
        return norm_seq

    raise ValueError("distribution must be a Sequence[float] or Mapping[str, float]")


def a_tau(dist: Sequence[float] | Mapping[str, float], tau: float) -> int:
    """Strict superlevel-set accessible volume: A_tau(p) = sum_x 1[p(x) > tau]."""
    t = _require_finite_real(tau, "tau")
    vals = _extract_values(dist, allow_empty=True, require_non_negative=False)
    return sum(1 for v in vals if v > t)


@overload
def accessible_set(dist: Mapping[str, float], tau: float) -> list[str]: ...


@overload
def accessible_set(dist: Sequence[float], tau: float) -> list[int]: ...


def accessible_set(
    dist: Sequence[float] | Mapping[str, float],
    tau: float,
) -> list[int] | list[str]:
    """Return sorted state keys (for Mapping) or 0-based indices (for Sequence) with normalized p(x) > tau."""
    t = _require_finite_real(tau, "tau")
    norm = normalize_dist(dist)
    if isinstance(norm, dict):
        return sorted(k for k, v in norm.items() if v > t)
    return [idx for idx, v in enumerate(norm) if v > t]


def shannon_h1(dist: Sequence[float] | Mapping[str, float]) -> float:
    """Shannon entropy H_1(p) = -sum_{p_i > 0} p_i * log2(p_i) in bits."""
    vals = _extract_values(dist, allow_empty=True, require_non_negative=True)
    total = 0.0
    for p in vals:
        if p > 0.0:
            total -= p * math.log2(p)
    return _norm_zero(total)


def renyi_h2(dist: Sequence[float] | Mapping[str, float]) -> float:
    """Collision / Renyi order-2 entropy H_2(p) = -log2(max(sum p_i^2, 1e-12)) in bits."""
    vals = _extract_values(dist, allow_empty=False, require_non_negative=True)
    m2 = sum(p * p for p in vals)
    return _norm_zero(-math.log2(max(m2, 1e-12)))


def quartic_purity_m4(dist: Sequence[float] | Mapping[str, float]) -> float:
    """Quartic purity M_4^(1/4)(p) = (sum p_i^4)^(1/4)."""
    vals = _extract_values(dist, allow_empty=True, require_non_negative=True)
    if not vals:
        return 0.0
    return float(sum(p ** 4 for p in vals) ** 0.25)


def relative_entropy_bits(
    p: Sequence[float] | Mapping[str, float],
    q: Sequence[float] | Mapping[str, float],
) -> float:
    """KL divergence D_KL(p || q) in bits over shared state space."""
    if isinstance(p, Mapping) and isinstance(q, Mapping):
        p_n = normalize_dist(p)
        q_n = normalize_dist(q)
        total = 0.0
        for k, pv in p_n.items():
            if pv > 0.0:
                qv = max(q_n.get(k, 1e-12), 1e-12)
                total += pv * math.log2(pv / qv)
        return _norm_zero(max(0.0, total))

    if _is_sequence_dist(p) and _is_sequence_dist(q):
        p_n = normalize_dist(p)
        q_n = normalize_dist(q)
        if len(p_n) != len(q_n):
            raise ValueError(
                f"sequence distributions must have equal length ({len(p_n)} != {len(q_n)})"
            )
        total = 0.0
        for pv, qv in zip(p_n, q_n):
            if pv > 0.0:
                total += pv * math.log2(pv / max(qv, 1e-12))
        return _norm_zero(max(0.0, total))

    raise ValueError("p and q must both be Mapping[str, float] or both be Sequence[float]")


def causal_chiasm(
    past: Sequence[float] | Mapping[str, float],
    future: Sequence[float] | Mapping[str, float],
    tau: float = 0.10,
    horizon: int = 1,
) -> dict[str, Any]:
    """Compute the Causal Chiasm Decussation Operator across past and future distributions."""
    t = _require_finite_real(tau, "tau")
    h = _require_int_not_bool(horizon, "horizon")

    past_is_map = isinstance(past, Mapping)
    future_is_map = isinstance(future, Mapping)
    if past_is_map != future_is_map:
        raise ValueError("past and future must both be Mapping or both be Sequence")

    past_norm = normalize_dist(past)
    future_norm = normalize_dist(future)
    past_states = accessible_set(past_norm, t)
    future_states = accessible_set(future_norm, t)
    past_vol = len(past_states)
    future_vol = len(future_states)
    delta_vol = future_vol - past_vol

    if isinstance(past_norm, dict) and isinstance(future_norm, dict):
        ei_bits = (
            relative_entropy_bits(future_norm, past_norm)
            if set(past_norm) == set(future_norm)
            else None
        )
    elif isinstance(past_norm, list) and isinstance(future_norm, list):
        ei_bits = (
            relative_entropy_bits(future_norm, past_norm)
            if len(past_norm) == len(future_norm)
            else None
        )
    else:
        ei_bits = None

    ei_rounded = _norm_zero(round(ei_bits, 6)) if ei_bits is not None else None
    future_boxed_in = (future_vol <= 1) and (past_vol > 1)
    if future_boxed_in:
        glyph = "??"
        meaning = "ambiguity alert: future boxed in while causal past remains unresolved"
    elif past_vol >= 2 and future_vol >= 2:
        glyph = "^_^"
        meaning = "corroborated chiasm: reversible future options preserved"
    else:
        glyph = "~"
        meaning = "still-looking: narrow repertoire"

    return {
        "contract": CONTRACT,
        "tau": t,
        "horizon": h,
        "past_repertoire": past_norm,
        "future_repertoire": future_norm,
        "past_a_tau": past_vol,
        "future_a_tau": future_vol,
        "shift": delta_vol,
        "ei": ei_rounded,
        "glyph": glyph,
        "past_accessible_volume": past_vol,
        "past_accessible_states": past_states,
        "future_accessible_volume": future_vol,
        "future_accessible_states": future_states,
        "chiasm_shift": delta_vol,
        "effective_information_bits": ei_rounded,
        "future_boxed_in": future_boxed_in,
        "presence_glyph": glyph,
        "presence_meaning": meaning,
        "executed": False,
        "sentience_claimed": False,
        "tokens_used": 0,
    }


def persistent_filtration_tomography(
    episodes: Sequence[Sequence[float] | Mapping[str, float]],
    thresholds: Iterable[float] = DEFAULT_THRESHOLDS,
    invariant_tau: float = 0.14,
) -> dict[str, Any]:
    """Sweep tau across episode distributions to compute F(t, tau) = A_tau(p_t) & persistence P(x)."""
    if not _is_sequence_dist(episodes) or len(episodes) == 0:
        raise ValueError("filtration tomography requires a non-empty sequence of episode distributions")

    inv_tau = _require_finite_real(invariant_tau, "invariant_tau")
    tau_list = sorted(
        {_require_finite_real(t, "threshold") for t in thresholds}
    )
    if not tau_list:
        raise ValueError("at least one threshold is required")

    first_is_map = isinstance(episodes[0], Mapping)
    for ep in episodes:
        if isinstance(ep, Mapping) != first_is_map:
            raise ValueError("all episodes must consistently be Mapping or Sequence")

    if first_is_map:
        norm_maps: list[dict[str, float]] = [normalize_dist(ep) for ep in episodes]  # type: ignore[arg-type]
        all_keys = sorted({s for ep in norm_maps for s in ep})
        surface: list[list[int]] = []
        max_surviving_str: dict[str, list[float]] = {s: [] for s in all_keys}
        for ep in norm_maps:
            surface.append([sum(1 for v in ep.values() if v > t) for t in tau_list])
            for s in all_keys:
                pv = ep.get(s, 0.0)
                surv = [t for t in tau_list if pv > t]
                max_surviving_str[s].append(max(surv) if surv else 0.0)
        persistence_scores: dict[Any, float] = {
            s: _norm_zero(round(sum(vals) / len(norm_maps), 6))
            for s, vals in max_surviving_str.items()
        }
    else:
        norm_seqs: list[list[float]] = [normalize_dist(ep) for ep in episodes]  # type: ignore[arg-type]
        max_dim = max(len(ep) for ep in norm_seqs)
        all_idx = list(range(max_dim))
        surface = []
        max_surviving_int: dict[int, list[float]] = {i: [] for i in all_idx}
        for ep in norm_seqs:
            surface.append([sum(1 for v in ep if v > t) for t in tau_list])
            for i in all_idx:
                pv = ep[i] if i < len(ep) else 0.0
                surv = [t for t in tau_list if pv > t]
                max_surviving_int[i].append(max(surv) if surv else 0.0)
        persistence_scores = {
            i: _norm_zero(round(sum(vals) / len(norm_seqs), 6))
            for i, vals in max_surviving_int.items()
        }

    structural_invariants = sorted(s for s, sc in persistence_scores.items() if sc >= inv_tau)
    transient_states = sorted(s for s, sc in persistence_scores.items() if sc < inv_tau)

    return {
        "contract": CONTRACT,
        "episode_count": len(episodes),
        "thresholds": tau_list,
        "filtration_surface": surface,
        "persistence_scores": persistence_scores,
        "invariant_tau": inv_tau,
        "structural_invariants": structural_invariants,
        "transient_states": transient_states,
        "executed": False,
        "sentience_claimed": False,
        "tokens_used": 0,
    }


def _canonicalize_value(val: Any) -> Any:
    if is_dataclass(val) and not isinstance(val, type):
        to_dict_fn = getattr(val, "to_dict", None)
        val = to_dict_fn() if callable(to_dict_fn) else asdict(val)
    elif hasattr(val, "to_dict") and callable(val.to_dict):
        val = val.to_dict()

    if isinstance(val, float):
        if not math.isfinite(val):
            raise ValueError("canonical_sha256 cannot serialize non-finite float (NaN/Inf)")
        return _norm_zero(val)
    if isinstance(val, Mapping):
        return {k: _canonicalize_value(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_canonicalize_value(item) for item in val]
    return val


def canonical_sha256(payload: Any) -> str:
    """Compute canonical SHA-256 hex digest (stripping top-level 'report_sha256', normalizing -0.0)."""
    norm = _canonicalize_value(payload)
    if isinstance(norm, Mapping):
        norm = {k: v for k, v in norm.items() if k != "report_sha256"}
    encoded = json.dumps(
        norm,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _box_resample_1d(row: Sequence[float], dst_len: int) -> list[float]:
    src_len = len(row)
    if src_len == dst_len:
        return list(row)
    scale = src_len / dst_len
    out: list[float] = []
    for d in range(dst_len):
        s0 = d * scale
        s1 = (d + 1) * scale
        k0 = int(math.floor(s0))
        k1 = int(math.ceil(s1))
        acc = 0.0
        for k in range(k0, min(k1, src_len)):
            overlap = min(s1, k + 1.0) - max(s0, float(k))
            if overlap > 0.0:
                acc += row[k] * overlap
        out.append(acc / scale)
    return out


def _box_resample_2d(grid: list[list[float]], dst_h: int, dst_w: int) -> list[list[float]]:
    src_h = len(grid)
    src_w = len(grid[0])
    if src_h == dst_h and src_w == dst_w:
        return [list(r) for r in grid]
    horiz = [_box_resample_1d(r, dst_w) for r in grid]
    if src_h == dst_h:
        return horiz
    scale_y = src_h / dst_h
    out: list[list[float]] = []
    for dy in range(dst_h):
        s0 = dy * scale_y
        s1 = (dy + 1) * scale_y
        k0 = int(math.floor(s0))
        k1 = int(math.ceil(s1))
        row_acc = [0.0] * dst_w
        for ky in range(k0, min(k1, src_h)):
            overlap = min(s1, ky + 1.0) - max(s0, float(ky))
            if overlap > 0.0:
                src_row = horiz[ky]
                for x in range(dst_w):
                    row_acc[x] += src_row[x] * overlap
        out.append([v / scale_y for v in row_acc])
    return out


def bayer_4x4_braille_plate(
    matrix: Sequence[Sequence[float]],
    cols: int = 72,
    *,
    dilate: bool = True,
) -> list[str]:
    """Render a 2D [0..1] intensity matrix into 2x4 Unicode Braille (U+2800..U+28FF) rows."""
    cols_int = _require_int_not_bool(cols, "cols")
    if cols_int <= 0 or cols_int > 1024:
        raise ValueError("cols must be a positive integer in [1, 1024]")

    if not _is_sequence_dist(matrix) or len(matrix) == 0:
        raise ValueError("matrix must be a non-empty 2D sequence of finite numbers")

    grid: list[list[float]] = []
    width: int | None = None
    for r_idx, row in enumerate(matrix):
        if not _is_sequence_dist(row) or len(row) == 0:
            raise ValueError(f"matrix row {r_idx} must be a non-empty sequence")
        if width is None:
            width = len(row)
        elif len(row) != width:
            raise ValueError("matrix rows must have uniform length (ragged matrix rejected)")
        clean_row: list[float] = []
        for c_idx, val in enumerate(row):
            num = _require_finite_real(val, f"matrix[{r_idx}][{c_idx}]")
            if num < 0.0:
                num = 0.0
            elif num > 1.0:
                num = 1.0
            clean_row.append(num)
        grid.append(clean_row)

    assert width is not None
    ah = len(grid)
    aw = width

    if dilate:
        boosted: list[list[float]] = []
        for r in range(ah):
            r_min = 0 if r == 0 else r - 1
            r_max = ah if r + 2 > ah else r + 2
            b_row: list[float] = []
            for c in range(aw):
                c_min = 0 if c == 0 else c - 1
                c_max = aw if c + 2 > aw else c + 2
                m = 0.0
                for nr in range(r_min, r_max):
                    src_r = grid[nr]
                    for nc in range(c_min, c_max):
                        v = src_r[nc]
                        if v > m:
                            m = v
                b_row.append(m)
            boosted.append(b_row)
    else:
        boosted = grid

    w_px = cols_int * 2
    h_px = max(4, (round(w_px * (ah / aw)) // 4) * 4)
    small = _box_resample_2d(boosted, h_px, w_px)

    rows_out: list[str] = []
    for cy in range(0, h_px, 4):
        chars: list[str] = []
        for cx in range(0, w_px, 2):
            mask = 0
            for dy in range(4):
                s_row = small[cy + dy]
                b_row_d = BAYER_4X4[(cy + dy) & 3]
                d_row = DOT_BITS[dy]
                for dx in range(2):
                    v = s_row[cx + dx]
                    on = (v > 0.24) or (
                        v > 0.09 and v > 0.09 + 0.18 * b_row_d[(cx + dx) & 3]
                    )
                    if on:
                        mask |= d_row[dx]
            chars.append(chr(0x2800 + mask))
        rows_out.append("".join(chars))
    return rows_out


__all__ = [
    "BAYER_4X4",
    "CONTRACT",
    "DEFAULT_THRESHOLDS",
    "DOT_BITS",
    "FIELDGLASS_CONTRACT",
    "TONAL_STATES",
    "a_tau",
    "accessible_set",
    "bayer_4x4_braille_plate",
    "canonical_sha256",
    "causal_chiasm",
    "normalize_dist",
    "persistent_filtration_tomography",
    "quartic_purity_m4",
    "relative_entropy_bits",
    "renyi_h2",
    "shannon_h1",
]
