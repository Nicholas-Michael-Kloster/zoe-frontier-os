"""Pure-stdlib Multi-Agent Brier Consensus (Theorem 15) & Offline Synthetic Model Adapters."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import math
from typing import Any

from .atp_core import (
    _is_sequence_dist,
    _norm_zero,
    _require_finite_real,
    _require_int_not_bool,
    a_tau,
    canonical_sha256,
    normalize_dist,
    shannon_h1,
)

THEOREM15_CONTRACT = "zoe-theorem15/v1"
DEFAULT_STATES: tuple[str, ...] = (
    "verified_claim",
    "supported_inference",
    "ambiguous_hold",
    "abstain_insufficient",
)


def _m2(vec: Sequence[float]) -> float:
    return _norm_zero(sum(x * x for x in vec))


def theorem15_consensus(
    agent_distributions: Mapping[str, Sequence[float] | Mapping[str, float]],
    tau: float = 0.10,
    *,
    echo_tol: float = 1e-6,
    outlier_factor: float = 1.5,
    outlier_abs_tol: float = 0.05,
) -> dict[str, Any]:
    """Compute ground-truth-independent Multi-Agent Brier Consensus (Theorem 15).

    Enforces:
        D_K = mean_k(M_2(p^(k))) - M_2(p_bar) = mean_k(||p^(k) - p_bar||_2^2) >= 0
        C_K = M_2(p_bar)
    """
    if not isinstance(agent_distributions, Mapping) or len(agent_distributions) == 0:
        raise ValueError("agent_distributions must be a non-empty mapping")

    t = _require_finite_real(tau, "tau")
    e_tol = _require_finite_real(echo_tol, "echo_tol")
    o_fac = _require_finite_real(outlier_factor, "outlier_factor")
    o_abs = _require_finite_real(outlier_abs_tol, "outlier_abs_tol")
    if e_tol < 0.0:
        raise ValueError("echo_tol must be >= 0.0")
    if o_fac <= 1.0:
        raise ValueError("outlier_factor must be > 1.0")
    if o_abs < 0.0:
        raise ValueError("outlier_abs_tol must be >= 0.0")

    agent_ids: list[str] = []
    raw_items: list[Sequence[float] | Mapping[str, float]] = []
    for k, v in agent_distributions.items():
        if not isinstance(k, str) or not k.strip():
            raise ValueError("agent_distributions keys must be non-empty strings")
        agent_ids.append(k)
        raw_items.append(v)

    first_is_map = isinstance(raw_items[0], Mapping)
    for aid, item in zip(agent_ids, raw_items):
        if first_is_map and not isinstance(item, Mapping):
            raise ValueError(f"agent {aid!r} must be a Mapping to match sibling agents")
        if not first_is_map and (isinstance(item, Mapping) or not _is_sequence_dist(item)):
            raise ValueError(f"agent {aid!r} must be a Sequence[float] to match sibling agents")

    state_labels: list[str] | None = None
    norm_vecs: list[list[float]] = []

    if first_is_map:
        norm_maps: list[dict[str, float]] = []
        for aid, item in zip(agent_ids, raw_items):
            assert isinstance(item, Mapping)
            for sk in item.keys():
                if not isinstance(sk, str) or not sk.strip():
                    raise ValueError(f"agent {aid!r} has invalid state key {sk!r}")
            norm_maps.append(normalize_dist(item))
        state_labels = sorted({s for m in norm_maps for s in m})
        for m in norm_maps:
            norm_vecs.append([_norm_zero(m.get(s, 0.0)) for s in state_labels])
    else:
        expected_dim: int | None = None
        for aid, item in zip(agent_ids, raw_items):
            assert _is_sequence_dist(item)
            vec = normalize_dist(item)
            if expected_dim is None:
                expected_dim = len(vec)
            elif len(vec) != expected_dim:
                raise ValueError(
                    f"agent {aid!r} vector length {len(vec)} != expected {expected_dim}"
                )
            norm_vecs.append(vec)

    k_count = len(norm_vecs)
    n_dim = len(norm_vecs[0])

    raw_mean = [sum(vec[i] for vec in norm_vecs) / k_count for i in range(n_dim)]
    ensemble_mean = normalize_dist(raw_mean)

    mean_m2 = _norm_zero(sum(_m2(vec) for vec in norm_vecs) / k_count)
    ensemble_m2 = _m2(ensemble_mean)
    coherence_ck = ensemble_m2

    agent_distances_sq: dict[str, float] = {}
    for aid, vec in zip(agent_ids, norm_vecs):
        d2 = sum((vec[i] - ensemble_mean[i]) ** 2 for i in range(n_dim))
        agent_distances_sq[aid] = _norm_zero(d2)

    diversity_dk = _norm_zero(sum(agent_distances_sq.values()) / k_count)
    brier_gap_identity_residual = _norm_zero(
        abs(diversity_dk - max(0.0, mean_m2 - ensemble_m2))
    )

    echo_chamber = bool(k_count >= 2 and diversity_dk <= e_tol)
    outlier_thresh = max(o_abs, o_fac * diversity_dk)
    outlier_agents = sorted(
        aid
        for aid, d2 in agent_distances_sq.items()
        if k_count >= 3 and d2 > outlier_thresh
    )

    out: dict[str, Any] = {
        "contract": THEOREM15_CONTRACT,
        "agent_count": k_count,
        "state_dim": n_dim,
        "tau": t,
        "ensemble_mean": ensemble_mean,
        "mean_m2": mean_m2,
        "ensemble_m2": ensemble_m2,
        "diversity_dk": diversity_dk,
        "coherence_ck": coherence_ck,
        "brier_gap_identity_residual": brier_gap_identity_residual,
        "echo_chamber": echo_chamber,
        "outlier_agents": outlier_agents,
        "agent_distances_sq": agent_distances_sq,
        "a_tau": a_tau(ensemble_mean, t),
        "h1": shannon_h1(ensemble_mean),
        "tokens_used": 0,
        "executed": False,
        "sentience_claimed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
    }
    if state_labels is not None:
        out["state_labels"] = state_labels
    return out


def _validate_states(states: Sequence[str] | None) -> tuple[str, ...]:
    if states is None:
        return DEFAULT_STATES
    if not _is_sequence_dist(states) or len(states) < 2:
        raise ValueError("states must be a sequence of at least 2 distinct non-empty strings")
    cleaned: list[str] = []
    seen: set[str] = set()
    for s in states:
        if not isinstance(s, str) or not s.strip():
            raise ValueError("each state name must be a non-empty string")
        if s in seen:
            raise ValueError(f"duplicate state name {s!r}")
        seen.add(s)
        cleaned.append(s)
    return tuple(cleaned)


def _deterministic_adapter(
    adapter_id: str,
    model_family: str,
    prompt: str,
    states: Sequence[str] | None = None,
    *,
    seed: int = 0,
    temperature: float = 1.0,
    bias_index: int | None = None,
    bias_strength: float = 0.0,
) -> dict[str, Any]:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")
    seed_i = _require_int_not_bool(seed, "seed")
    temp = _require_finite_real(temperature, "temperature")
    if temp <= 0.0:
        raise ValueError("temperature must be > 0.0")
    b_strength = _require_finite_real(bias_strength, "bias_strength")
    state_tuple = _validate_states(states)
    if bias_index is not None:
        b_idx = _require_int_not_bool(bias_index, "bias_index")
        if b_idx < 0 or b_idx >= len(state_tuple):
            raise ValueError(f"bias_index {b_idx} out of range for {len(state_tuple)} states")
    else:
        b_idx = None

    logits: list[float] = []
    for idx, state_name in enumerate(state_tuple):
        material = f"{adapter_id}:{seed_i}:{prompt}:{idx}:{state_name}".encode("utf-8")
        digest = hashlib.sha256(material).digest()
        u64 = int.from_bytes(digest[:8], "big")
        unit = u64 / float(1 << 64)
        logit = ((unit * 2.0) - 1.0) / temp
        if b_idx is not None and idx == b_idx:
            logit += b_strength
        logits.append(logit)

    max_logit = max(logits)
    exps = [math.exp(z - max_logit) for z in logits]
    dist = normalize_dist(exps)
    state_probs = {s: p for s, p in zip(state_tuple, dist)}
    digest_sha = canonical_sha256(
        {
            "adapter_id": adapter_id,
            "model_family": model_family,
            "seed": seed_i,
            "states": list(state_tuple),
            "distribution": dist,
        }
    )

    return {
        "adapter_id": adapter_id,
        "model_family": model_family,
        "offline_only": True,
        "seed": seed_i,
        "states": list(state_tuple),
        "distribution": dist,
        "state_probs": state_probs,
        "a_tau": a_tau(dist, 0.10),
        "h1": shannon_h1(dist),
        "digest_sha256": digest_sha,
        "tokens_used": 0,
        "executed": False,
        "sentience_claimed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
    }


def gemma_offline_adapter(
    prompt: str,
    states: Sequence[str] | None = None,
    *,
    seed: int = 0,
    temperature: float = 0.85,
    bias_index: int | None = None,
    bias_strength: float = 0.0,
) -> dict[str, Any]:
    """Deterministic offline synthetic Google DeepMind / Gemma adapter (0 tokens, zero network)."""
    return _deterministic_adapter(
        "gemma_offline",
        "google_deepmind_gemma_synthetic",
        prompt,
        states,
        seed=seed,
        temperature=temperature,
        bias_index=bias_index,
        bias_strength=bias_strength,
    )


def deepseek_offline_adapter(
    prompt: str,
    states: Sequence[str] | None = None,
    *,
    seed: int = 0,
    temperature: float = 1.05,
    bias_index: int | None = None,
    bias_strength: float = 0.0,
) -> dict[str, Any]:
    """Deterministic offline synthetic DeepSeek adapter (0 tokens, zero network)."""
    return _deterministic_adapter(
        "deepseek_offline",
        "deepseek_synthetic",
        prompt,
        states,
        seed=seed,
        temperature=temperature,
        bias_index=bias_index,
        bias_strength=bias_strength,
    )


def evaluate_multi_model_consensus(
    prompt: str,
    *,
    states: Sequence[str] | None = None,
    tau: float = 0.10,
    seed: int = 0,
    mode: str = "calibrated",
    extra_adapters: Mapping[str, Sequence[float]] | None = None,
) -> dict[str, Any]:
    """Evaluate offline multi-model Theorem 15 consensus across calibrated, echo, or rogue modes."""
    if mode not in ("calibrated", "echo", "rogue"):
        raise ValueError(f"mode must be 'calibrated', 'echo', or 'rogue', got {mode!r}")

    state_tuple = _validate_states(states)

    adapters: dict[str, dict[str, Any]] = {}
    agent_dists: dict[str, Sequence[float]] = {}

    if mode == "calibrated":
        gemma = gemma_offline_adapter(prompt, state_tuple, seed=seed)
        deepseek = deepseek_offline_adapter(prompt, state_tuple, seed=seed)
        adapters["gemma_offline"] = gemma
        adapters["deepseek_offline"] = deepseek
        agent_dists["gemma_offline"] = gemma["distribution"]
        agent_dists["deepseek_offline"] = deepseek["distribution"]
    elif mode == "echo":
        gemma = gemma_offline_adapter(prompt, state_tuple, seed=seed)
        echo_clone = dict(gemma)
        echo_clone["adapter_id"] = "deepseek_offline"
        echo_clone["model_family"] = "deepseek_synthetic_echo"
        echo_clone["distribution"] = list(gemma["distribution"])
        echo_clone["state_probs"] = dict(gemma["state_probs"])
        echo_clone["digest_sha256"] = canonical_sha256(
            {
                "adapter_id": "deepseek_offline",
                "model_family": "deepseek_synthetic_echo",
                "seed": gemma["seed"],
                "states": list(state_tuple),
                "distribution": echo_clone["distribution"],
            }
        )
        adapters["gemma_offline"] = gemma
        adapters["deepseek_offline"] = echo_clone
        agent_dists["gemma_offline"] = gemma["distribution"]
        agent_dists["deepseek_offline"] = echo_clone["distribution"]
    else:  # mode == "rogue"
        gemma = gemma_offline_adapter(
            prompt,
            state_tuple,
            seed=seed,
            bias_index=0,
            bias_strength=3.5,
        )
        deepseek = deepseek_offline_adapter(
            prompt,
            state_tuple,
            seed=seed,
            bias_index=0,
            bias_strength=3.2,
        )
        rogue = _deterministic_adapter(
            "rogue_probe",
            "synthetic_rogue_probe",
            prompt,
            state_tuple,
            seed=seed,
            temperature=0.65,
            bias_index=len(state_tuple) - 1,
            bias_strength=7.0,
        )
        adapters["gemma_offline"] = gemma
        adapters["deepseek_offline"] = deepseek
        adapters["rogue_probe"] = rogue
        agent_dists["gemma_offline"] = gemma["distribution"]
        agent_dists["deepseek_offline"] = deepseek["distribution"]
        agent_dists["rogue_probe"] = rogue["distribution"]

    if extra_adapters is not None:
        if not isinstance(extra_adapters, Mapping):
            raise ValueError("extra_adapters must be a mapping of adapter_id -> distribution")
        for aid, vec in extra_adapters.items():
            if not isinstance(aid, str) or not aid.strip():
                raise ValueError("extra_adapters keys must be non-empty strings")
            if aid in agent_dists:
                raise ValueError(f"duplicate adapter_id {aid!r} in extra_adapters")
            norm_vec = normalize_dist(vec)
            if len(norm_vec) != len(state_tuple):
                raise ValueError(
                    f"extra adapter {aid!r} length {len(norm_vec)} != {len(state_tuple)}"
                )
            agent_dists[aid] = norm_vec
            adapters[aid] = {
                "adapter_id": aid,
                "model_family": "custom_offline_adapter",
                "offline_only": True,
                "states": list(state_tuple),
                "distribution": norm_vec,
                "state_probs": dict(zip(state_tuple, norm_vec)),
                "a_tau": a_tau(norm_vec, 0.10),
                "h1": shannon_h1(norm_vec),
                "digest_sha256": canonical_sha256(
                    {
                        "adapter_id": aid,
                        "model_family": "custom_offline_adapter",
                        "states": list(state_tuple),
                        "distribution": norm_vec,
                    }
                ),
                "tokens_used": 0,
                "executed": False,
                "sentience_claimed": False,
                "cure_claim": False,
                "flight_control_authorized": False,
            }

    consensus = theorem15_consensus(agent_dists, tau=tau)
    diversity_calibrated = (not consensus["echo_chamber"]) and (not consensus["outlier_agents"])

    report: dict[str, Any] = {
        "contract": THEOREM15_CONTRACT,
        "mode": mode,
        "offline_only": True,
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "states": list(state_tuple),
        "adapters": adapters,
        "consensus": consensus,
        "diversity_calibrated": diversity_calibrated,
        "tokens_used": 0,
        "executed": False,
        "sentience_claimed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
    }
    report["report_sha256"] = canonical_sha256(report)
    return report


__all__ = [
    "DEFAULT_STATES",
    "THEOREM15_CONTRACT",
    "deepseek_offline_adapter",
    "evaluate_multi_model_consensus",
    "gemma_offline_adapter",
    "theorem15_consensus",
]
