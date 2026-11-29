"""FBI Lawful Digital-Forensics & Constitutional Privacy Oversight Reference Module.

Strictly synthetic, defensive, educational, offline-verifiable module providing:
- SHA-256 chain-of-custody sealing and tamper verification
- Fourth-Amendment / constitutional privacy oversight gate auditing
- Lawful NCMEC/ICAC-aligned reporting workflow checklists (zero targeting,
  zero darknet/Tor probing, zero offensive tooling, zero real PII/PHI)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import hashlib
import hmac
from typing import Any

from zoe_frontier_os.metacognition import (
    GENESIS_HASH,
    AuditChain,
    OperationalPipeline,
    a_tau,
    canonical_sha256,
    normalize_dist,
)

_UNBOUNDED_SCOPES: frozenset[str] = frozenset({"", "unbounded", "all", "blanket", "*", "unlimited"})


def _epistemic_base() -> dict[str, Any]:
    return {
        "contract": "zoe-reference-domain/v1",
        "domain": "fbi_forensics",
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


def build_custody_chain(
    artifact_id: str,
    content_bytes: bytes | bytearray,
    transfers: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Build a JSON-serializable SHA-256 forensic chain of custody for synthetic fixtures."""
    if not isinstance(artifact_id, str) or not artifact_id.strip():
        raise ValueError("artifact_id must be a non-empty string")
    if not isinstance(content_bytes, (bytes, bytearray)):
        raise ValueError("content_bytes must be bytes or bytearray")
    if not isinstance(transfers, Sequence) or isinstance(transfers, (str, bytes)) or len(transfers) == 0:
        raise ValueError("transfers must be a non-empty sequence of mappings")

    content_sha256 = hashlib.sha256(bytes(content_bytes)).hexdigest()
    audit = AuditChain()
    chain_items: list[dict[str, Any]] = []
    prev_hash = GENESIS_HASH

    for idx, tr in enumerate(transfers):
        if not isinstance(tr, Mapping):
            raise ValueError(f"transfers[{idx}] must be a mapping")
        payload = copy.deepcopy(dict(tr))
        audit.append("evidence", {"artifact_id": artifact_id, "sha256": content_sha256, **payload}, actor="custody_sim")
        entry_hash = canonical_sha256(
            {
                "index": idx,
                "prev_hash": prev_hash,
                "artifact_id": artifact_id,
                "content_sha256": content_sha256,
                "transfer": payload,
            }
        )
        chain_items.append(
            {
                **payload,
                "index": idx,
                "prev_hash": prev_hash,
                "entry_hash": entry_hash,
            }
        )
        prev_hash = entry_hash

    out: dict[str, Any] = {
        **_epistemic_base(),
        "artifact_id": artifact_id,
        "byte_length": len(content_bytes),
        "sha256": content_sha256,
        "content_sha256": content_sha256,
        "chain": chain_items,
        "transfer_count": len(chain_items),
        "head_hash": prev_hash,
        "audit_chain_head": audit.head_hash,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def verify_custody_chain(chain: Mapping[str, Any]) -> dict[str, Any]:
    """Verify forensic chain-of-custody links, artifact SHA-256, and report integrity."""
    if not isinstance(chain, Mapping):
        return {**_epistemic_base(), "valid": False, "chain_valid": False, "verified": False}

    artifact_id = chain.get("artifact_id")
    sha = chain.get("sha256")
    c_sha = chain.get("content_sha256", sha)
    items: Any = None
    for key in ("chain", "transfers", "entries", "records"):
        if key in chain:
            items = chain[key]
            break

    if (
        not isinstance(artifact_id, str)
        or not artifact_id.strip()
        or not isinstance(sha, str)
        or len(sha) != 64
        or not isinstance(c_sha, str)
        or not hmac.compare_digest(sha, c_sha)
        or not isinstance(items, list)
        or len(items) == 0
    ):
        return {**_epistemic_base(), "valid": False, "chain_valid": False, "verified": False}

    expected_prev = GENESIS_HASH
    ok = True
    try:
        for idx, rec in enumerate(items):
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
                {
                    "index": idx,
                    "prev_hash": expected_prev,
                    "artifact_id": artifact_id,
                    "content_sha256": sha,
                    "transfer": payload,
                }
            )
            actual_hash = rec.get("entry_hash")
            if not isinstance(actual_hash, str) or not hmac.compare_digest(expected_hash, actual_hash):
                ok = False
                break
            expected_prev = actual_hash
    except (TypeError, ValueError):
        ok = False

    if ok:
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
        "chain_valid": ok,
        "verified": ok,
        "artifact_id": artifact_id,
        "transfer_count": len(items),
        "head_hash": expected_prev,
    }


def audit_constitutional_oversight(request: Mapping[str, Any]) -> dict[str, Any]:
    """Audit Fourth-Amendment warrant, scope minimization, and privacy oversight."""
    if not isinstance(request, Mapping):
        raise ValueError("request must be a mapping")

    authority_id = str(request.get("authority_id", "")).strip()
    warrant_verified = request.get("warrant_verified") is True
    scope = str(request.get("scope", "")).strip().lower()
    minimization = request.get("data_minimization", True) is True

    findings: list[str] = []
    if not authority_id:
        findings.append("missing_authority_id")
    if not warrant_verified:
        findings.append("warrant_not_verified")
    if scope in _UNBOUNDED_SCOPES:
        findings.append("unbounded_or_empty_fourth_amendment_scope")
    if not minimization:
        findings.append("privacy_minimization_not_confirmed")

    authorized = len(findings) == 0
    risk_dist = normalize_dist([0.80, 0.15, 0.05] if authorized else [0.10, 0.25, 0.65])

    out: dict[str, Any] = {
        **_epistemic_base(),
        "authority_id": authority_id,
        "warrant_verified": warrant_verified,
        "scope": scope,
        "fourth_amendment_compliant": authorized,
        "authorized": authorized,
        "compliant": authorized,
        "findings": findings,
        "a_tau": a_tau(risk_dist, 0.10),
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def ncmec_icac_reporting_checklist(case_meta: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return a lawful, synthetic NCMEC/ICAC-aligned reporting workflow checklist."""
    meta = dict(case_meta) if isinstance(case_meta, Mapping) else {}
    case_id = str(meta.get("case_id", "SYNTH-ICAC-001"))
    checks = {
        "synthetic_fixture_only": True,
        "no_live_probing_or_targeting": True,
        "hash_verified_evidence_preserved": bool(meta.get("hash_verified", True)),
        "privacy_redaction_applied": bool(meta.get("privacy_redacted", True)),
        "lawful_ncmec_icac_escalation_channel": "authorized_personnel_only",
    }
    all_passed = all(v is True for k, v in checks.items() if k != "lawful_ncmec_icac_escalation_channel")
    out: dict[str, Any] = {
        **_epistemic_base(),
        "case_id": case_id,
        "checklist": checks,
        "checklist_passed": all_passed,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


evaluate_icac_ncmec_checklist = ncmec_icac_reporting_checklist


def run_demo() -> dict[str, Any]:
    """Run offline synthetic FBI digital-forensics custody & privacy-oversight demo."""
    custody = build_custody_chain(
        artifact_id="SYNTH-CASE-001",
        content_bytes=b"synthetic forensic disk image fixture",
        transfers=[
            {"actor": "SYNTH-LAB-INTAKE", "action": "intake_hash"},
            {"actor": "SYNTH-LAB-EXAM", "action": "readonly_verification"},
        ],
    )
    custody_ver = verify_custody_chain(custody)
    oversight_ok = audit_constitutional_oversight(
        {
            "authority_id": "SYNTH-WARRANT-2026-01",
            "warrant_verified": True,
            "scope": "bounded_synthetic_image_headers_only",
            "data_minimization": True,
        }
    )
    oversight_denied = audit_constitutional_oversight(
        {"authority_id": "", "warrant_verified": False, "scope": "unbounded"}
    )
    icac = ncmec_icac_reporting_checklist({"case_id": "SYNTH-ICAC-DEMO"})

    pipeline = OperationalPipeline("fbi_forensics")
    meas = pipeline.record_measurement(
        {"artifact_id": custody["artifact_id"], "sha256": custody["sha256"]},
        source_id="synthetic_forensic_intake",
    )
    evid = pipeline.derive_evidence(
        meas,
        {
            "custody_verified": custody_ver["valid"],
            "oversight_authorized": oversight_ok["authorized"],
            "unwarranted_blocked": not oversight_denied["authorized"],
        },
    )
    belief = pipeline.update_belief(
        evid,
        {
            "chain_head": custody["head_hash"],
            "checklist_passed": icac["checklist_passed"],
        },
    )
    action = pipeline.propose_advisory_action(
        belief,
        "LOG_SYNTHETIC_CUSTODY_AND_FOURTH_AMENDMENT_AUDIT",
    )
    envelope = pipeline.to_envelope(meas, evid, belief, action)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "custody_chain": custody,
        "custody_verification": custody_ver,
        "oversight_authorized_example": oversight_ok,
        "oversight_denied_example": oversight_denied,
        "ncmec_icac_checklist": icac,
        "epistemic_envelope": envelope,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


__all__ = [
    "audit_constitutional_oversight",
    "build_custody_chain",
    "evaluate_icac_ncmec_checklist",
    "ncmec_icac_reporting_checklist",
    "run_demo",
    "verify_custody_chain",
]
