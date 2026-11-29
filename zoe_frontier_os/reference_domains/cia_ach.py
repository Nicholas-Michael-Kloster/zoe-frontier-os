"""CIA ICD-203 Structured Analytic Tradecraft (ACH) Reference Module.

Strictly synthetic, zero live collection, offline-verifiable Analysis of Competing
Hypotheses (ACH) matrix scoring with Kloster A_tau(p), Theorem 15 diversity
consensus for echo-chamber detection, source-confidence tagging, and hash-chained
analytic audit logs.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import hmac
import math
from typing import Any

from zoe_frontier_os.metacognition import (
    GENESIS_HASH,
    AuditChain,
    OperationalPipeline,
    a_tau,
    accessible_set,
    canonical_sha256,
    normalize_dist,
    shannon_h1,
    theorem15_consensus,
)

_CONFIDENCE_WEIGHTS: dict[str, float] = {
    "high": 1.0,
    "moderate": 0.7,
    "medium": 0.7,
    "low": 0.4,
}


def _epistemic_base() -> dict[str, Any]:
    return {
        "contract": "zoe-reference-domain/v1",
        "domain": "cia_ach",
        "synthetic_only": True,
        "offline_only": True,
        "zero_live_collection": True,
        "non_operational": True,
        "educational_simulation_only": True,
        "executed": False,
        "sentience_claimed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
        "tokens_used": 0,
    }


def evaluate_ach_matrix(
    hypotheses: Sequence[str] | Mapping[str, Any],
    evidence: Sequence[Mapping[str, Any]] | None = None,
    agent_assessments: Mapping[str, Sequence[float]] | None = None,
    *,
    tau: float = 0.10,
) -> dict[str, Any]:
    """Evaluate an ICD-203 ACH matrix with A_tau(p) and Theorem 15 echo-chamber detection."""
    if isinstance(hypotheses, Mapping) and evidence is None and agent_assessments is None:
        hyp_list = hypotheses.get("hypotheses", [])
        ev_list = hypotheses.get("evidence", [])
        agents = hypotheses.get("agent_assessments", {})
    else:
        hyp_list = hypotheses
        ev_list = evidence if evidence is not None else []
        agents = agent_assessments if agent_assessments is not None else {}

    if (
        not isinstance(hyp_list, Sequence)
        or isinstance(hyp_list, (str, bytes))
        or len(hyp_list) == 0
    ):
        raise ValueError("hypotheses must be a non-empty sequence")
    if (
        not isinstance(ev_list, Sequence)
        or isinstance(ev_list, (str, bytes))
        or len(ev_list) == 0
    ):
        raise ValueError("evidence must be a non-empty sequence")
    if not isinstance(agents, Mapping) or len(agents) == 0:
        raise ValueError("agent_assessments must be a non-empty mapping")
    if not math.isfinite(tau) or tau <= 0.0 or tau >= 1.0:
        raise ValueError("tau must be finite in (0, 1)")

    n_hyp = len(hyp_list)
    confidence_tags: dict[str, int] = {"high": 0, "moderate": 0, "low": 0}
    evidence_scores = [0.0] * n_hyp
    for idx, item in enumerate(ev_list):
        if not isinstance(item, Mapping):
            raise ValueError(f"evidence[{idx}] must be a mapping")
        conf = str(item.get("source_confidence", "moderate")).strip().lower()
        weight = _CONFIDENCE_WEIGHTS.get(conf, 0.5)
        if conf in confidence_tags:
            confidence_tags[conf] += 1
        elif conf == "medium":
            confidence_tags["moderate"] += 1
        else:
            confidence_tags["low"] += 1
        raw_w = item.get("weights")
        if raw_w is not None:
            if not isinstance(raw_w, Sequence) or len(raw_w) != n_hyp:
                raise ValueError(f"evidence[{idx}].weights length must equal len(hypotheses)")
            for h_idx, val in enumerate(raw_w):
                evidence_scores[h_idx] += weight * float(val)
        else:
            for h_idx in range(n_hyp):
                evidence_scores[h_idx] += weight / n_hyp

    consensus = theorem15_consensus(agents, tau=tau)
    ensemble = list(consensus["ensemble_mean"])
    ev_dist_raw = normalize_dist([max(s, 1e-6) for s in evidence_scores])
    ev_dist = list(ev_dist_raw) if isinstance(ev_dist_raw, list) else list(ev_dist_raw.values())

    active_count = a_tau(ensemble, tau)
    acc_indices = accessible_set(ensemble, tau)
    surviving_hypotheses = [str(hyp_list[i]) for i in acc_indices]

    pipeline = OperationalPipeline("cia_ach")
    meas = pipeline.record_measurement(
        {
            "hypothesis_count": n_hyp,
            "evidence_count": len(ev_list),
            "agent_count": len(agents),
            "confidence_tags": confidence_tags,
        },
        source_id="synthetic_icd203_desk",
    )
    evid = pipeline.derive_evidence(
        meas,
        {
            "evidence_weighted_dist": ev_dist,
            "ensemble_mean": ensemble,
            "diversity_dk": consensus["diversity_dk"],
            "echo_chamber": consensus["echo_chamber"],
        },
    )
    belief = pipeline.update_belief(
        evid,
        {
            "a_tau": active_count,
            "surviving_hypotheses": surviving_hypotheses,
            "outlier_agents": consensus["outlier_agents"],
        },
    )
    action = pipeline.propose_advisory_action(
        belief,
        "FLAG_ECHO_CHAMBER_FOR_ANALYST_REVIEW"
        if consensus["echo_chamber"]
        else "PRESENT_COMPETING_HYPOTHESES_ADVISORY",
    )
    envelope = pipeline.to_envelope(meas, evid, belief, action)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "hypotheses": [str(h) for h in hyp_list],
        "surviving_hypotheses": surviving_hypotheses,
        "evidence_count": len(ev_list),
        "source_confidence_summary": confidence_tags,
        "evidence_weighted_distribution": ev_dist,
        "ensemble_mean": ensemble,
        "a_tau": active_count,
        "shannon_h1": shannon_h1(ensemble),
        "diversity_dk": consensus["diversity_dk"],
        "coherence_ck": consensus["coherence_ck"],
        "echo_chamber": bool(consensus["echo_chamber"]),
        "outlier_agents": list(consensus["outlier_agents"]),
        "theorem15": consensus,
        "epistemic_envelope": envelope,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def append_audit_entry(entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Create a hash-chained analytic audit log using canonical SHA-256."""
    if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)) or len(entries) == 0:
        raise ValueError("entries must be a non-empty sequence of mappings")

    audit = AuditChain()
    chained_entries: list[dict[str, Any]] = []
    prev_hash = GENESIS_HASH

    for idx, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            raise ValueError(f"entries[{idx}] must be a mapping")
        payload = copy.deepcopy(dict(entry))
        audit.append("evidence", payload, actor="analytic_tradecraft_log")
        entry_hash = canonical_sha256(
            {"index": idx, "prev_hash": prev_hash, "payload": payload}
        )
        record = {
            **payload,
            "index": idx,
            "prev_hash": prev_hash,
            "entry_hash": entry_hash,
        }
        chained_entries.append(record)
        prev_hash = entry_hash

    out: dict[str, Any] = {
        **_epistemic_base(),
        "entries": chained_entries,
        "entry_count": len(chained_entries),
        "head_hash": prev_hash,
        "audit_chain_head": audit.head_hash,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


build_audit_chain = append_audit_entry


def verify_audit_chain(chain: Mapping[str, Any] | Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Verify an analytic audit chain from genesis hash to head_hash and report_sha256."""
    entries: Any = None
    is_mapping = isinstance(chain, Mapping)
    if is_mapping:
        for key in ("entries", "records", "log", "chain"):
            if key in chain:
                entries = chain[key]
                break
    elif isinstance(chain, Sequence) and not isinstance(chain, (str, bytes)):
        entries = list(chain)

    if not isinstance(entries, list) or len(entries) == 0:
        return {**_epistemic_base(), "valid": False, "verified": False, "reason": "missing entries"}

    expected_prev = GENESIS_HASH
    ok = True
    try:
        for idx, rec in enumerate(entries):
            if not isinstance(rec, Mapping):
                ok = False
                break
            if rec.get("index") != idx or rec.get("prev_hash") != expected_prev:
                ok = False
                break
            payload = {
                k: v for k, v in rec.items() if k not in ("index", "prev_hash", "entry_hash")
            }
            expected_hash = canonical_sha256(
                {"index": idx, "prev_hash": expected_prev, "payload": payload}
            )
            actual_hash = rec.get("entry_hash")
            if not isinstance(actual_hash, str) or not hmac.compare_digest(expected_hash, actual_hash):
                ok = False
                break
            expected_prev = actual_hash
    except (TypeError, ValueError):
        ok = False

    if ok and is_mapping:
        given_head = chain.get("head_hash")
        given_rep = chain.get("report_sha256")
        if not isinstance(given_head, str) or not hmac.compare_digest(expected_prev, given_head):
            ok = False
        if not isinstance(given_rep, str) or not hmac.compare_digest(
            canonical_sha256(dict(chain)), given_rep
        ):
            ok = False

    return {
        **_epistemic_base(),
        "valid": ok,
        "verified": ok,
        "entry_count": len(entries),
        "head_hash": expected_prev,
    }


def run_demo() -> dict[str, Any]:
    """Run offline synthetic ICD-203 ACH + echo-chamber + audit-chain demonstration."""
    hypotheses = ["H1_Equipment_Fault", "H2_Software_Drift", "H3_Environmental_Noise"]
    evidence = [
        {"id": "SYNTH-E1", "source_confidence": "high", "weights": [0.60, 0.30, 0.10]},
        {"id": "SYNTH-E2", "source_confidence": "moderate", "weights": [0.45, 0.35, 0.20]},
    ]
    diverse = evaluate_ach_matrix(
        hypotheses=hypotheses,
        evidence=evidence,
        agent_assessments={
            "analyst_1": [0.70, 0.20, 0.10],
            "analyst_2": [0.25, 0.55, 0.20],
            "analyst_3": [0.50, 0.30, 0.20],
        },
    )
    echo = evaluate_ach_matrix(
        hypotheses=hypotheses,
        evidence=evidence,
        agent_assessments={
            "analyst_a": [0.80, 0.15, 0.05],
            "analyst_b": [0.80, 0.15, 0.05],
            "analyst_c": [0.80, 0.15, 0.05],
        },
    )
    log = append_audit_entry(
        [
            {"step": 1, "note": "synthetic icd-203 ach matrix initialized"},
            {"step": 2, "note": "theorem15 echo chamber check recorded"},
        ]
    )
    log_check = verify_audit_chain(log)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "diverse_analysis": diverse,
        "echo_chamber_analysis": echo,
        "audit_log": log,
        "audit_verification": log_check,
        "epistemic_envelope": diverse["epistemic_envelope"],
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


__all__ = [
    "append_audit_entry",
    "build_audit_chain",
    "evaluate_ach_matrix",
    "run_demo",
    "verify_audit_chain",
]
