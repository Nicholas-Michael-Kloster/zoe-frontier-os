"""DHS / CISA Critical Infrastructure Resilience & Read-Only ICS Reference Module.

Strictly defensive, passive, read-only, offline-verifiable toolkit:
- Passive synthetic Modbus / DNP3 frame anomaly inspector (read_only=True, executed=False)
- Offline CVE / KEV CVSS triage simulator with A_tau(p) prioritization
- Emergency communications continuity readiness evaluator
- Merkle-sealed incident evidence vault and tamper verification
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

_MODBUS_READ_ONLY_CODES: frozenset[int] = frozenset({1, 2, 3, 4})


def _epistemic_base() -> dict[str, Any]:
    return {
        "contract": "zoe-reference-domain/v1",
        "domain": "dhs_cisa",
        "synthetic_only": True,
        "offline_only": True,
        "non_operational": True,
        "read_only": True,
        "educational_simulation_only": True,
        "executed": False,
        "sentience_claimed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
        "tokens_used": 0,
    }


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, (bytes, bytearray)):
        return bytes(obj).hex()
    if isinstance(obj, Mapping):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


def inspect_ics_frame(frame: Mapping[str, Any]) -> dict[str, Any]:
    """Passively inspect a synthetic Modbus or DNP3 ICS frame without active transmission."""
    if not isinstance(frame, Mapping):
        raise ValueError("frame must be a mapping")

    safe_frame = _json_safe(frame)
    protocol = str(frame.get("protocol", "")).strip().lower()
    anomalies: list[str] = []

    if protocol == "modbus":
        fc = frame.get("function_code")
        write_coil = frame.get("write_coil") is True
        length = frame.get("length", 1)
        if write_coil:
            anomalies.append("modbus_write_coil_disallowed_in_readonly_inspector")
        if isinstance(fc, bool) or not isinstance(fc, int) or fc not in _MODBUS_READ_ONLY_CODES:
            anomalies.append(f"non_readonly_or_invalid_modbus_function_code:{fc!r}")
        if isinstance(length, bool) or not isinstance(length, (int, float)) or float(length) <= 0.0:
            anomalies.append("invalid_modbus_frame_length")
    elif protocol == "dnp3":
        crc_ok = frame.get("crc_ok", True) is True
        length = frame.get("length", 1)
        if not crc_ok:
            anomalies.append("dnp3_crc_check_failed")
        if isinstance(length, bool) or not isinstance(length, (int, float)) or float(length) <= 0.0:
            anomalies.append("invalid_dnp3_length")
        if frame.get("control_write") is True:
            anomalies.append("dnp3_control_write_blocked")
    else:
        anomalies.append(f"unsupported_ics_protocol:{protocol!r}")

    anomaly = len(anomalies) > 0
    valid = not anomaly
    dist = normalize_dist([0.85, 0.10, 0.05] if valid else [0.10, 0.25, 0.65])

    out: dict[str, Any] = {
        **_epistemic_base(),
        "protocol": protocol,
        "valid": valid,
        "anomaly": anomaly,
        "anomalies": anomalies,
        "inspected_frame": safe_frame,
        "a_tau": a_tau(dist, 0.10),
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def triage_kev(
    items: Sequence[Mapping[str, Any]],
    *,
    tau: float = 0.10,
) -> dict[str, Any]:
    """Perform offline CVE/KEV triage with strict CVSS validation and A_tau(p) scoring."""
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)) or len(items) == 0:
        raise ValueError("items must be a non-empty sequence of CVE mappings")
    if not math.isfinite(tau) or tau <= 0.0 or tau >= 1.0:
        raise ValueError("tau must be finite in (0, 1)")

    triaged: list[dict[str, Any]] = []
    weights: list[float] = []
    critical_count = 0

    for idx, item in enumerate(items):
        if not isinstance(item, Mapping):
            raise ValueError(f"items[{idx}] must be a mapping")
        cve_id = str(item.get("cve", f"SYNTH-CVE-{idx:04d}"))
        raw_cvss = item.get("cvss")
        if isinstance(raw_cvss, bool) or not isinstance(raw_cvss, (int, float)):
            raise ValueError(f"Invalid CVSS score: {raw_cvss!r}")
        cvss = float(raw_cvss)
        if not math.isfinite(cvss) or cvss < 0.0 or cvss > 10.0:
            raise ValueError(f"CVSS score must be in [0.0, 10.0], got {cvss!r}")
        kev = bool(item.get("kev", False))
        priority_score = cvss * (1.35 if kev else 1.0)
        if cvss >= 9.0 or kev:
            critical_count += 1
        weights.append(max(priority_score, 1e-6))
        triaged.append(
            {
                "cve": cve_id,
                "cvss": cvss,
                "kev": kev,
                "priority_score": round(priority_score, 4),
            }
        )

    triaged.sort(key=lambda r: r["priority_score"], reverse=True)
    dist = normalize_dist(weights)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "triaged": triaged,
        "item_count": len(triaged),
        "critical_count": critical_count,
        "a_tau": a_tau(dist, tau),
        "shannon_h1": shannon_h1(dist),
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def evaluate_emergency_comms(status: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate offline emergency communications continuity readiness."""
    st = dict(status) if isinstance(status, Mapping) else {}
    backup_hours = float(st.get("backup_power_hours", 48.0))
    available_modes = list(st.get("available_modes", ["vhf_simplex", "hf_nvis", "mesh_offline"]))
    degraded_links = int(st.get("degraded_links", 0))

    readiness_ok = backup_hours >= 24.0 and len(available_modes) >= 2
    dist = normalize_dist([float(len(available_modes)) + 0.5, float(max(0, degraded_links)) + 0.1, 1.0])

    out: dict[str, Any] = {
        **_epistemic_base(),
        "backup_power_hours": backup_hours,
        "available_modes": available_modes,
        "degraded_links": degraded_links,
        "continuity_ready": readiness_ok,
        "a_tau": a_tau(dist, 0.10),
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def seal_incident_vault(entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Seal synthetic critical-infrastructure incident records into a Merkle vault."""
    if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)) or len(entries) == 0:
        raise ValueError("entries must be a non-empty sequence of mappings")

    stored: list[dict[str, Any]] = []
    entry_hashes: list[str] = []
    merkle = MerkleLedger()
    for idx, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            raise ValueError(f"entries[{idx}] must be a mapping")
        safe_entry = _json_safe(copy.deepcopy(dict(entry)))
        entry_hashes.append(canonical_sha256(safe_entry))
        merkle.append("evidence", safe_entry, actor="cisa_vault_sim")
        stored.append(safe_entry)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "entries": stored,
        "entry_hashes": entry_hashes,
        "entry_count": len(stored),
        "merkle_root": merkle.merkle_root(),
        "head_hash": merkle.head_hash,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def verify_incident_vault(vault: Mapping[str, Any]) -> dict[str, Any]:
    """Verify incident evidence vault Merkle root and canonical SHA-256."""
    if not isinstance(vault, Mapping):
        return {**_epistemic_base(), "valid": False, "verified": False}
    entries = None
    for k in ("entries", "incidents", "records"):
        if k in vault:
            entries = vault[k]
            break
    if not isinstance(entries, list) or len(entries) == 0:
        return {**_epistemic_base(), "valid": False, "verified": False}

    recomputed = MerkleLedger()
    recomputed_hashes: list[str] = []
    try:
        for e in entries:
            if not isinstance(e, Mapping):
                raise ValueError("invalid entry")
            d = dict(e)
            recomputed_hashes.append(canonical_sha256(d))
            recomputed.append("evidence", d, actor="cisa_vault_sim")
    except (TypeError, ValueError):
        return {**_epistemic_base(), "valid": False, "verified": False}

    ok = True
    given_root = vault.get("merkle_root")
    given_rep = vault.get("report_sha256")
    if not isinstance(given_root, str) or not hmac.compare_digest(recomputed.merkle_root(), given_root):
        ok = False
    if vault.get("entry_hashes") != recomputed_hashes:
        ok = False
    if not isinstance(given_rep, str) or not hmac.compare_digest(canonical_sha256(dict(vault)), given_rep):
        ok = False

    return {
        **_epistemic_base(),
        "valid": ok,
        "verified": ok,
        "entry_count": len(entries),
        "merkle_root": recomputed.merkle_root(),
    }


def run_demo() -> dict[str, Any]:
    """Run offline DHS/CISA read-only ICS, KEV triage, comms continuity, and vault demo."""
    modbus_ok = inspect_ics_frame({"protocol": "modbus", "function_code": 3, "length": 12})
    modbus_bad = inspect_ics_frame({"protocol": "modbus", "function_code": 999, "write_coil": True, "raw": b"\x00"})
    dnp3_bad = inspect_ics_frame({"protocol": "dnp3", "crc_ok": False, "length": -1})
    kev = triage_kev(
        [
            {"cve": "CVE-2026-9001", "cvss": 9.8, "kev": True},
            {"cve": "CVE-2026-9002", "cvss": 5.4, "kev": False},
        ]
    )
    comms = evaluate_emergency_comms({"backup_power_hours": 72.0, "degraded_links": 1})
    vault = seal_incident_vault([{"incident_id": "SYNTH-INC-1", "severity": "high"}])
    vault_ver = verify_incident_vault(vault)

    pipeline = OperationalPipeline("dhs_cisa")
    meas = pipeline.record_measurement(
        {"modbus_valid": modbus_ok["valid"], "kev_items": kev["item_count"]},
        source_id="cisa_passive_tap_sim",
    )
    evid = pipeline.derive_evidence(
        meas,
        {
            "modbus_bad_flagged": modbus_bad["anomaly"],
            "dnp3_bad_flagged": dnp3_bad["anomaly"],
            "critical_kev_count": kev["critical_count"],
        },
    )
    belief = pipeline.update_belief(
        evid,
        {
            "continuity_ready": comms["continuity_ready"],
            "vault_verified": vault_ver["valid"],
        },
    )
    action = pipeline.propose_advisory_action(
        belief,
        "PUBLISH_READONLY_ICS_ADVISORY_AND_KEV_TRIAGE",
    )
    envelope = pipeline.to_envelope(meas, evid, belief, action)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "modbus_nominal": modbus_ok,
        "modbus_anomaly": modbus_bad,
        "dnp3_anomaly": dnp3_bad,
        "kev_triage": kev,
        "emergency_comms": comms,
        "incident_vault": vault,
        "incident_vault_verification": vault_ver,
        "epistemic_envelope": envelope,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


__all__ = [
    "evaluate_emergency_comms",
    "inspect_ics_frame",
    "run_demo",
    "seal_incident_vault",
    "triage_kev",
    "verify_incident_vault",
]
