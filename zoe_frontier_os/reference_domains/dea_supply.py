"""DEA Synthetic Pharmaceutical Supply-Chain Pedigree & Diversion Reference Module.

Strictly synthetic, offline-verifiable module (zero real PII/PHI):
- DSCSA-inspired SHA-256 Merkle chain-of-custody pedigree tracker
- Anytime-valid A_tau(p) synthetic diversion anomaly detector
- Forensic pedigree evidence-integrity verification
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import hmac
import math
from typing import Any

from zoe_frontier_os.metacognition import (
    MerkleLedger,
    OperationalPipeline,
    a_tau,
    canonical_sha256,
    normalize_dist,
    shannon_h1,
)


def _epistemic_base() -> dict[str, Any]:
    return {
        "contract": "zoe-reference-domain/v1",
        "domain": "dea_supply",
        "synthetic_only": True,
        "offline_only": True,
        "non_operational": True,
        "educational_simulation_only": True,
        "executed": False,
        "sentience_claimed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
        "tokens_used": 0,
    }


def build_pedigree_merkle(hops: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Seal synthetic DSCSA-inspired supply-chain pedigree hops into a Merkle tree."""
    if not isinstance(hops, Sequence) or isinstance(hops, (str, bytes)) or len(hops) == 0:
        raise ValueError("hops must be a non-empty sequence of mappings")

    stored_hops: list[dict[str, Any]] = []
    hop_hashes: list[str] = []
    merkle = MerkleLedger()

    for idx, hop in enumerate(hops):
        if not isinstance(hop, Mapping):
            raise ValueError(f"hops[{idx}] must be a mapping")
        hop_copy = copy.deepcopy(dict(hop))
        hop_hashes.append(canonical_sha256(hop_copy))
        merkle.append("evidence", hop_copy, actor="dscsa_pedigree_sim")
        stored_hops.append(hop_copy)

    root = merkle.merkle_root()
    proofs = [merkle.merkle_proof(i) for i in range(len(stored_hops))]

    out: dict[str, Any] = {
        **_epistemic_base(),
        "hops": stored_hops,
        "hop_hashes": hop_hashes,
        "hop_count": len(stored_hops),
        "merkle_root": root,
        "head_hash": merkle.head_hash,
        "proofs": proofs,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def verify_pedigree_merkle(pedigree: Mapping[str, Any]) -> dict[str, Any]:
    """Verify DSCSA-inspired Merkle pedigree integrity and detect hop tampering."""
    if not isinstance(pedigree, Mapping):
        return {**_epistemic_base(), "valid": False, "verified": False}
    hops = None
    for k in ("hops", "records", "events", "leaves"):
        if k in pedigree:
            hops = pedigree[k]
            break
    if not isinstance(hops, list) or len(hops) == 0:
        return {**_epistemic_base(), "valid": False, "verified": False}

    recomputed = MerkleLedger()
    recomputed_hashes: list[str] = []
    try:
        for h in hops:
            if not isinstance(h, Mapping):
                raise ValueError("invalid hop")
            d = dict(h)
            recomputed_hashes.append(canonical_sha256(d))
            recomputed.append("evidence", d, actor="dscsa_pedigree_sim")
    except (TypeError, ValueError):
        return {**_epistemic_base(), "valid": False, "verified": False}

    ok = True
    given_root = pedigree.get("merkle_root")
    given_rep = pedigree.get("report_sha256")
    if not isinstance(given_root, str) or not hmac.compare_digest(recomputed.merkle_root(), given_root):
        ok = False
    if pedigree.get("hop_hashes") != recomputed_hashes:
        ok = False
    if not isinstance(given_rep, str) or not hmac.compare_digest(canonical_sha256(dict(pedigree)), given_rep):
        ok = False

    return {
        **_epistemic_base(),
        "valid": ok,
        "verified": ok,
        "hop_count": len(hops),
        "merkle_root": recomputed.merkle_root(),
    }


def _require_non_neg_finite(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} must be finite non-negative, got {val!r}")
    f = float(val)
    if not math.isfinite(f) or f < 0.0:
        raise ValueError(f"{name} must be finite non-negative, got {val!r}")
    return f


def detect_diversion_anomaly(
    observations: Sequence[Mapping[str, Any]],
    *,
    tau: float = 0.10,
) -> dict[str, Any]:
    """Detect synthetic pharmaceutical supply diversion spikes using A_tau(p) stopping."""
    if not isinstance(observations, Sequence) or isinstance(observations, (str, bytes)) or len(observations) == 0:
        raise ValueError("observations must be a non-empty sequence of mappings")
    if not math.isfinite(tau) or tau <= 0.0 or tau >= 1.0:
        raise ValueError("tau must be finite in (0, 1)")

    ratios: list[float] = []
    excess_weights: list[float] = []
    flagged_facilities: list[str] = []

    for idx, obs in enumerate(observations):
        if not isinstance(obs, Mapping):
            raise ValueError(f"observations[{idx}] must be a mapping")
        fac = str(obs.get("facility", f"SYNTH-FAC-{idx:02d}"))
        baseline = _require_non_neg_finite(obs.get("baseline_units", 0.0), f"observations[{idx}].baseline_units")
        observed = _require_non_neg_finite(obs.get("observed_units", 0.0), f"observations[{idx}].observed_units")
        denom = max(1.0, baseline)
        ratio = observed / denom
        excess = max(0.0, observed - baseline) / denom
        ratios.append(ratio)
        excess_weights.append(excess + 1e-6)
        if ratio >= 2.0:
            flagged_facilities.append(fac)

    dist_raw = normalize_dist(excess_weights)
    dist = list(dist_raw) if isinstance(dist_raw, list) else list(dist_raw.values())
    active = a_tau(dist, tau)
    max_ratio = max(ratios)
    concentrated_spike = len(observations) >= 2 and max(dist) >= 0.65 and active <= max(1, len(observations) // 2)
    flagged = (max_ratio >= 2.0) or concentrated_spike

    out: dict[str, Any] = {
        **_epistemic_base(),
        "observation_count": len(observations),
        "anomaly_detected": flagged,
        "diversion_flagged": flagged,
        "flagged_facilities": flagged_facilities,
        "max_baseline_ratio": round(max_ratio, 4),
        "excess_distribution": dist,
        "a_tau": active,
        "shannon_h1": shannon_h1(dist),
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def run_demo() -> dict[str, Any]:
    """Run offline synthetic DEA DSCSA Merkle pedigree and diversion A_tau(p) demo."""
    pedigree = build_pedigree_merkle(
        [
            {"hop": "manufacturer", "lot": "SYNTH-LOT-01", "qty": 500},
            {"hop": "distributor", "lot": "SYNTH-LOT-01", "qty": 500},
            {"hop": "dispensary", "lot": "SYNTH-LOT-01", "qty": 500},
        ]
    )
    pedigree_ver = verify_pedigree_merkle(pedigree)
    diversion = detect_diversion_anomaly(
        [
            {"facility": "SYNTH-PHARM-A", "baseline_units": 100, "observed_units": 102},
            {"facility": "SYNTH-PHARM-B", "baseline_units": 100, "observed_units": 4800},
        ]
    )

    pipeline = OperationalPipeline("dea_supply")
    meas = pipeline.record_measurement(
        {"hop_count": pedigree["hop_count"], "observation_count": diversion["observation_count"]},
        source_id="dscsa_synthetic_tracker",
    )
    evid = pipeline.derive_evidence(
        meas,
        {
            "merkle_verified": pedigree_ver["valid"],
            "max_baseline_ratio": diversion["max_baseline_ratio"],
            "a_tau": diversion["a_tau"],
        },
    )
    belief = pipeline.update_belief(
        evid,
        {
            "diversion_flagged": diversion["diversion_flagged"],
            "flagged_facilities": diversion["flagged_facilities"],
        },
    )
    action = pipeline.propose_advisory_action(
        belief,
        "FLAG_SYNTHETIC_LOT_AUDIT_FOR_COMPLIANCE_REVIEW",
    )
    envelope = pipeline.to_envelope(meas, evid, belief, action)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "pedigree_merkle": pedigree,
        "pedigree_verification": pedigree_ver,
        "diversion_analysis": diversion,
        "epistemic_envelope": envelope,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


__all__ = [
    "build_pedigree_merkle",
    "detect_diversion_anomaly",
    "run_demo",
    "verify_pedigree_merkle",
]
