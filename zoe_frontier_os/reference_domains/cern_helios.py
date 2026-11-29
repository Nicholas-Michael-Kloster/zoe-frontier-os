"""CERN HELIOS Synthetic Trigger Filtration & Blind-Analysis Reference Module.

Strictly synthetic, offline-verifiable, educational simulation grounded in
Kloster A_tau(p) anytime-valid filtration, causal chiasm, persistent filtration
tomography, and Merkle-sealed event checksum ledgers with preserved blind controls.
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
    accessible_set,
    canonical_sha256,
    causal_chiasm,
    normalize_dist,
    persistent_filtration_tomography,
    quartic_purity_m4,
    renyi_h2,
    shannon_h1,
)


def _epistemic_base() -> dict[str, Any]:
    return {
        "contract": "zoe-reference-domain/v1",
        "domain": "cern_helios",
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


def _require_finite_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {val!r}")
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite, got {val!r}")
    return out


def simulate_trigger_filtration(
    events: Sequence[Mapping[str, Any]],
    *,
    tau: float = 0.14,
) -> dict[str, Any]:
    """Simulate anytime-valid A_tau(p) HELIOS trigger filtration with blind controls."""
    if not isinstance(events, Sequence) or isinstance(events, (str, bytes)) or len(events) == 0:
        raise ValueError("events must be a non-empty sequence of event mappings")
    tau_f = _require_finite_float(tau, "tau")
    if tau_f <= 0.0 or tau_f >= 1.0:
        raise ValueError(f"tau must be in (0, 1), got {tau!r}")

    scores: list[float] = []
    bg_scores: list[float] = []
    sig_scores: list[float] = []
    control_count = 0
    blinded_control_count = 0
    all_blinded = True

    for idx, ev in enumerate(events):
        if not isinstance(ev, Mapping):
            raise ValueError(f"event[{idx}] must be a mapping")
        score = _require_finite_float(ev.get("signal_score", 0.0), f"events[{idx}].signal_score")
        if score < 0.0:
            raise ValueError(f"events[{idx}].signal_score must be non-negative")
        is_control = bool(ev.get("control", False))
        has_blinded = "blinded" in ev
        is_blinded = bool(ev.get("blinded", True))
        if has_blinded and not is_blinded:
            all_blinded = False
        if is_control:
            control_count += 1
            if has_blinded and not is_blinded:
                raise ValueError("blind analysis control event cannot be unblinded prematurely")
            if is_blinded:
                blinded_control_count += 1
            bg_scores.append(score)
        else:
            sig_scores.append(score)
        scores.append(score)

    dist_raw = normalize_dist([max(s, 1e-6) for s in scores])
    dist = list(dist_raw) if isinstance(dist_raw, list) else list(dist_raw.values())
    acc = accessible_set(dist, tau_f)
    active_count = a_tau(dist, tau_f)

    # Pad control & signal vectors to equal length >= 2 for causal chiasm comparison
    dim = max(2, len(scores))
    bg_vec = [bg_scores[i % len(bg_scores)] if bg_scores else 0.1 for i in range(dim)]
    sig_vec = [sig_scores[i % len(sig_scores)] if sig_scores else 0.2 for i in range(dim)]
    chiasm = causal_chiasm(
        [max(x, 1e-6) for x in bg_vec],
        [max(x, 1e-6) for x in sig_vec],
        tau=min(tau_f, 1.0 / (dim + 1)),
    )

    episodes = [
        [max(x, 1e-6) for x in bg_vec],
        dist,
        [max(x, 1e-6) for x in sig_vec],
    ]
    filtration = persistent_filtration_tomography(episodes, invariant_tau=tau_f)

    rejected_bg = sum(1 for s in bg_scores if s < 0.5)
    bg_rejection_rate = (rejected_bg / control_count) if control_count > 0 else 1.0
    blind_controls_preserved = (
        (blinded_control_count == control_count and control_count > 0)
        or all_blinded
    )

    pipeline = OperationalPipeline("cern_helios")
    meas = pipeline.record_measurement(
        {"event_count": len(events), "control_count": control_count, "tau": tau_f},
        source_id="helios_synthetic_detector",
    )
    evid = pipeline.derive_evidence(
        meas,
        {
            "a_tau": active_count,
            "accessible_indices": acc,
            "shannon_h1": shannon_h1(dist),
            "background_rejection_rate": bg_rejection_rate,
            "blind_controls_preserved": blind_controls_preserved,
        },
    )
    belief = pipeline.update_belief(
        evid,
        {
            "trigger_candidates": active_count,
            "chiasm_shift": chiasm["shift"],
            "structural_invariants": filtration["structural_invariants"],
        },
    )
    action = pipeline.propose_advisory_action(
        belief,
        "PRESERVE_BLIND_AND_RECORD_SYNTHETIC_TRIGGER_SUMMARY",
    )
    envelope = pipeline.to_envelope(meas, evid, belief, action)

    report: dict[str, Any] = {
        **_epistemic_base(),
        "tau": tau_f,
        "event_count": len(events),
        "control_count": control_count,
        "blinded": all_blinded,
        "blind_controls_preserved": blind_controls_preserved,
        "accepted_indices": acc,
        "accepted_count": active_count,
        "rejected_background_count": rejected_bg,
        "background_rejection_rate": round(bg_rejection_rate, 6),
        "a_tau": active_count,
        "shannon_h1": shannon_h1(dist),
        "renyi_h2": renyi_h2(dist),
        "quartic_purity_m4": quartic_purity_m4(dist),
        "chiasm": chiasm,
        "filtration": filtration,
        "epistemic_envelope": envelope,
    }
    report["report_sha256"] = canonical_sha256(report)
    return report


def build_event_ledger(events: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Seal synthetic HELIOS collision events into a Merkle-verified checksum ledger."""
    if not isinstance(events, Sequence) or isinstance(events, (str, bytes)) or len(events) == 0:
        raise ValueError("events must be a non-empty sequence")

    stored_events: list[dict[str, Any]] = []
    event_hashes: list[str] = []
    merkle = MerkleLedger()
    for idx, ev in enumerate(events):
        if not isinstance(ev, Mapping):
            raise ValueError(f"event[{idx}] must be a mapping")
        ev_copy = copy.deepcopy(dict(ev))
        ev_hash = canonical_sha256(ev_copy)
        merkle.append("measurement", ev_copy, actor="helios_daq_sim")
        stored_events.append(ev_copy)
        event_hashes.append(ev_hash)

    report: dict[str, Any] = {
        **_epistemic_base(),
        "events": stored_events,
        "event_hashes": event_hashes,
        "event_count": len(stored_events),
        "merkle_root": merkle.merkle_root(),
        "head_hash": merkle.head_hash,
    }
    report["report_sha256"] = canonical_sha256(report)
    return report


def verify_event_ledger(ledger: Mapping[str, Any]) -> dict[str, Any]:
    """Recompute event checksums, Merkle root, and report SHA-256 to detect tampering."""
    if not isinstance(ledger, Mapping):
        return {**_epistemic_base(), "valid": False, "verified": False, "reason": "not a mapping"}
    events = ledger.get("events")
    if not isinstance(events, list) or len(events) == 0:
        return {**_epistemic_base(), "valid": False, "verified": False, "reason": "missing events"}

    recomputed = MerkleLedger()
    recomputed_hashes: list[str] = []
    try:
        for ev in events:
            if not isinstance(ev, Mapping):
                raise ValueError("invalid event entry")
            ev_dict = dict(ev)
            recomputed_hashes.append(canonical_sha256(ev_dict))
            recomputed.append("measurement", ev_dict, actor="helios_daq_sim")
    except (TypeError, ValueError):
        return {**_epistemic_base(), "valid": False, "verified": False, "reason": "unhashable event"}

    expected_root = recomputed.merkle_root()
    given_root = ledger.get("merkle_root")
    given_head = ledger.get("head_hash")
    given_hashes = ledger.get("event_hashes")
    given_report_hash = ledger.get("report_sha256")

    ok = True
    if not isinstance(given_root, str) or not hmac.compare_digest(expected_root, given_root):
        ok = False
    if not isinstance(given_head, str) or not hmac.compare_digest(recomputed.head_hash, given_head):
        ok = False
    if given_hashes != recomputed_hashes:
        ok = False
    if isinstance(given_report_hash, str):
        if not hmac.compare_digest(canonical_sha256(dict(ledger)), given_report_hash):
            ok = False
    else:
        ok = False

    return {
        **_epistemic_base(),
        "valid": ok,
        "verified": ok,
        "event_count": len(events),
        "merkle_root": expected_root,
    }


def run_demo() -> dict[str, Any]:
    """Run an offline synthetic CERN HELIOS trigger-filtration and checksum-ledger demo."""
    synthetic_events = [
        {"event_id": "SYNTH-BG-01", "signal_score": 0.06, "energy_gev": 41.2, "blinded": True, "control": True},
        {"event_id": "SYNTH-BG-02", "signal_score": 0.09, "energy_gev": 52.8, "blinded": True, "control": True},
        {"event_id": "SYNTH-BG-03", "signal_score": 0.11, "energy_gev": 63.4, "blinded": True, "control": True},
        {"event_id": "SYNTH-SIG-01", "signal_score": 0.88, "energy_gev": 125.1, "blinded": True, "control": False},
        {"event_id": "SYNTH-SIG-02", "signal_score": 0.79, "energy_gev": 91.2, "blinded": True, "control": False},
    ]
    filtration_res = simulate_trigger_filtration(synthetic_events, tau=0.14)
    ledger = build_event_ledger(synthetic_events)
    verification = verify_event_ledger(ledger)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "filtration_summary": filtration_res,
        "event_ledger": ledger,
        "ledger_verification": verification,
        "epistemic_envelope": filtration_res["epistemic_envelope"],
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


__all__ = [
    "build_event_ledger",
    "run_demo",
    "simulate_trigger_filtration",
    "verify_event_ledger",
]
