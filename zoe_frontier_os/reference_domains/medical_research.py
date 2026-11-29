"""Medical Research Non-Clinical Educational Simulator & Synthetic FHIR De-ID Module.

STRICTLY NON-CLINICAL, EDUCATIONAL, SIMULATED ONLY (cure_claim=False, executed=False).
Not for clinical diagnosis, treatment, or medical advice.
Provides:
- Anytime-valid A_tau(p) sequential preclinical trial hypothesis simulator with
  mandatory negative controls and PAINS / confounder checks
- Synthetic FHIR de-identification verifier (regex-based PHI/PII detector)
- Reproducible research protocol & sequence checksum SHA-256 ledger
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import hmac
import math
import re
from typing import Any

from zoe_frontier_os.metacognition import (
    MerkleLedger,
    OperationalPipeline,
    a_tau,
    canonical_sha256,
    causal_chiasm,
    normalize_dist,
    shannon_h1,
)

NON_CLINICAL_DISCLAIMER: str = (
    "STRICTLY NON-CLINICAL EDUCATIONAL SIMULATION ONLY. "
    "NOT FOR DIAGNOSIS, TREATMENT, OR CLINICAL DECISION-MAKING. "
    "NO CURE CLAIM (cure_claim=False)."
)

_PHI_DIRECT_KEYS: frozenset[str] = frozenset(
    {
        "name",
        "birthdate",
        "telecom",
        "address",
        "photo",
        "ssn",
        "mrn",
        "phone",
        "email",
        "patient_name",
        "given",
        "family",
    }
)
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_ISO_DATE_RE = re.compile(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b")


def _epistemic_base() -> dict[str, Any]:
    return {
        "contract": "zoe-reference-domain/v1",
        "domain": "medical_research",
        "synthetic_only": True,
        "offline_only": True,
        "non_operational": True,
        "non_clinical": True,
        "clinical_use": False,
        "educational_simulation_only": True,
        "disclaimer": NON_CLINICAL_DISCLAIMER,
        "executed": False,
        "sentience_claimed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
        "tokens_used": 0,
    }


def _validate_scores(raw: Any, name: str) -> list[float]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or len(raw) == 0:
        raise ValueError(f"{name} must be a non-empty sequence of finite numbers")
    out: list[float] = []
    for idx, val in enumerate(raw):
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f"{name}[{idx}] must be numeric, got {val!r}")
        f = float(val)
        if not math.isfinite(f):
            raise ValueError(f"{name}[{idx}] must be finite, got {val!r}")
        out.append(f)
    return out


def simulate_sequential_trial(
    config: Mapping[str, Any],
    *,
    tau: float = 0.10,
) -> dict[str, Any]:
    """Simulate a strictly non-clinical anytime-valid trial with negative controls & PAINS checks."""
    if not isinstance(config, Mapping):
        raise ValueError("config must be a mapping")
    if "cure_claim" in config and config["cure_claim"] is not False:
        raise ValueError("cure_claim must always be False; clinical cure claims are forbidden")
    if not math.isfinite(tau) or tau <= 0.0 or tau >= 1.0:
        raise ValueError("tau must be finite in (0, 1)")

    treatment_scores = _validate_scores(config.get("treatment_scores"), "treatment_scores")
    neg_scores = _validate_scores(config.get("negative_control_scores"), "negative_control_scores")

    pains_alerts = list(config.get("pains_alerts", []))
    raw_imbalance = config.get("confounder_imbalance", 0.0)
    if isinstance(raw_imbalance, bool) or not isinstance(raw_imbalance, (int, float)):
        raise ValueError("confounder_imbalance must be finite numeric")
    confounder_imbalance = float(raw_imbalance)
    if not math.isfinite(confounder_imbalance) or confounder_imbalance < 0.0:
        raise ValueError("confounder_imbalance must be finite non-negative")

    mean_treat = sum(treatment_scores) / len(treatment_scores)
    mean_neg = sum(neg_scores) / len(neg_scores)
    separation = mean_treat - mean_neg

    pains_flagged = len(pains_alerts) > 0
    neg_tracks_treatment = (mean_neg >= 0.50) and (abs(separation) < 0.05)
    confounded = (confounder_imbalance > 0.15) or neg_tracks_treatment
    negative_control_preserved = (not neg_tracks_treatment) and len(neg_scores) > 0

    warnings: list[str] = []
    if pains_flagged:
        warnings.append(f"PAINS structural alerts detected: {pains_alerts}")
    if confounder_imbalance > 0.15:
        warnings.append(f"Confounder imbalance exceeds 0.15 threshold ({confounder_imbalance:.3f})")
    if neg_tracks_treatment:
        warnings.append("Negative control tracks treatment arm; assay specificity compromised")

    treat_dist = normalize_dist([max(s, 1e-6) for s in treatment_scores])
    neg_dist = normalize_dist([max(s, 1e-6) for s in neg_scores])
    dim = max(2, min(len(treat_dist), len(neg_dist)))
    chiasm = causal_chiasm(neg_dist[:dim], treat_dist[:dim], tau=min(tau, 1.0 / (dim + 1)))

    summary_dist = normalize_dist(
        [max(mean_treat, 1e-6), max(mean_neg, 1e-6), max(confounder_imbalance, 1e-6), 0.1]
    )
    active = a_tau(summary_dist, tau)

    pipeline = OperationalPipeline("medical_research")
    meas = pipeline.record_measurement(
        {
            "treatment_n": len(treatment_scores),
            "negative_control_n": len(neg_scores),
            "mean_treatment": round(mean_treat, 6),
            "mean_negative_control": round(mean_neg, 6),
        },
        source_id="in_silico_assay_simulator",
    )
    evid = pipeline.derive_evidence(
        meas,
        {
            "separation": round(separation, 6),
            "negative_control_preserved": negative_control_preserved,
            "pains_flagged": pains_flagged,
            "confounded": confounded,
            "a_tau": active,
        },
    )
    belief = pipeline.update_belief(
        evid,
        {
            "warnings": warnings,
            "chiasm_shift": chiasm["shift"],
            "non_clinical_hypothesis_status": "flagged_confounded" if (pains_flagged or confounded) else "in_silico_separation_observed",
        },
    )
    action = pipeline.propose_advisory_action(
        belief,
        "NON_CLINICAL_RESEARCH_REPORT_ONLY_NO_CURE_CLAIM",
        cure_claim=False,
    )
    envelope = pipeline.to_envelope(meas, evid, belief, action)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "mean_treatment": round(mean_treat, 6),
        "mean_negative_control": round(mean_neg, 6),
        "separation": round(separation, 6),
        "negative_control_preserved": negative_control_preserved,
        "pains_flagged": pains_flagged,
        "pains_alerts": pains_alerts,
        "confounded": confounded,
        "confounder_imbalance": confounder_imbalance,
        "warnings": warnings,
        "a_tau": active,
        "shannon_h1": shannon_h1(summary_dist),
        "chiasm": chiasm,
        "epistemic_envelope": envelope,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def verify_synthetic_fhir_deid(bundle: Mapping[str, Any]) -> dict[str, Any]:
    """Verify a synthetic FHIR-style JSON object contains zero unredacted direct PHI/PII."""
    if not isinstance(bundle, Mapping):
        raise ValueError("bundle must be a mapping")

    violations: list[str] = []

    def _scan(node: Any, path: str) -> None:
        if isinstance(node, Mapping):
            sys_val = str(node.get("system", "")).lower()
            if any(tok in sys_val for tok in ("ssn", "mrn", "passport", "driver")):
                violations.append(f"{path}.system:{sys_val}")
            for k, v in node.items():
                k_str = str(k)
                k_low = k_str.lower()
                child_path = f"{path}.{k_str}" if path else k_str
                if k_low in _PHI_DIRECT_KEYS:
                    violations.append(f"direct_phi_key:{child_path}")
                _scan(v, child_path)
        elif isinstance(node, (list, tuple)):
            for idx, item in enumerate(node):
                _scan(item, f"{path}[{idx}]")
        elif isinstance(node, str):
            if _SSN_RE.search(node):
                violations.append(f"ssn_pattern_at:{path}")
            if _EMAIL_RE.search(node):
                violations.append(f"email_pattern_at:{path}")
            if "birth" in path.lower() and _ISO_DATE_RE.search(node):
                violations.append(f"birthdate_pattern_at:{path}")

    _scan(bundle, "")
    deidentified = len(violations) == 0

    out: dict[str, Any] = {
        **_epistemic_base(),
        "deidentified": deidentified,
        "passed": deidentified,
        "violations": violations,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def build_protocol_ledger(protocol: Mapping[str, Any]) -> dict[str, Any]:
    """Seal a non-clinical research protocol and sequence digest with SHA-256."""
    if not isinstance(protocol, Mapping) or len(protocol) == 0:
        raise ValueError("protocol must be a non-empty mapping")
    if "cure_claim" in protocol and protocol["cure_claim"] is not False:
        raise ValueError("cure_claim must be False")

    proto_copy = copy.deepcopy(dict(protocol))
    merkle = MerkleLedger()
    merkle.append("measurement", proto_copy, actor="protocol_ledger_sim")

    # Preserve protocol fields at top level so canonical_sha256 detects direct mutation
    out: dict[str, Any] = {
        **proto_copy,
        **_epistemic_base(),
        "merkle_root": merkle.merkle_root(),
        "protocol_sha256": canonical_sha256(proto_copy),
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def verify_protocol_ledger(ledger: Mapping[str, Any]) -> dict[str, Any]:
    """Verify protocol SHA-256 ledger integrity and non-clinical epistemic gates."""
    if not isinstance(ledger, Mapping):
        return {**_epistemic_base(), "valid": False, "verified": False}

    given_rep = ledger.get("report_sha256")
    ok = (
        isinstance(given_rep, str)
        and ledger.get("cure_claim") is False
        and ledger.get("executed") is False
        and hmac.compare_digest(canonical_sha256(dict(ledger)), given_rep)
    )
    return {
        **_epistemic_base(),
        "valid": ok,
        "verified": ok,
        "protocol_id": ledger.get("protocol_id"),
    }


def run_demo() -> dict[str, Any]:
    """Run offline non-clinical biomedical trial, FHIR de-ID, and protocol ledger demo."""
    clean_trial = simulate_sequential_trial(
        {
            "treatment_scores": [0.68, 0.72, 0.71, 0.74],
            "negative_control_scores": [0.15, 0.14, 0.16, 0.15],
            "pains_alerts": [],
            "confounder_imbalance": 0.02,
        }
    )
    confounded_trial = simulate_sequential_trial(
        {
            "treatment_scores": [0.85, 0.88, 0.86, 0.89],
            "negative_control_scores": [0.84, 0.87, 0.85, 0.88],
            "pains_alerts": ["rhodanine_core"],
            "confounder_imbalance": 0.45,
        }
    )
    fhir_check = verify_synthetic_fhir_deid(
        {
            "resourceType": "Patient",
            "id": "SYNTH-ANON-0001",
            "age_bracket": "40-49",
            "cohort": "synthetic_control",
        }
    )
    proto = build_protocol_ledger(
        {"protocol_id": "SYNTH-PROTO-01", "sequence_sha256": "b" * 64}
    )
    proto_ver = verify_protocol_ledger(proto)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "clean_trial_simulation": clean_trial,
        "confounded_trial_simulation": confounded_trial,
        "fhir_deid_check": fhir_check,
        "protocol_ledger": proto,
        "protocol_verification": proto_ver,
        "epistemic_envelope": clean_trial["epistemic_envelope"],
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


__all__ = [
    "NON_CLINICAL_DISCLAIMER",
    "build_protocol_ledger",
    "run_demo",
    "simulate_sequential_trial",
    "verify_protocol_ledger",
    "verify_synthetic_fhir_deid",
]
