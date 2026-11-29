"""NASA Spacecraft CCSDS Telemetry, Safe-Mode Advisory & Science Ledger Reference Module.

Strictly non-operational, educational, offline-verifiable spacecraft telemetry
and fault-protection advisory simulation (flight_control_authorized=False,
executed=False):
- CCSDS-inspired telemetry packet framing and CRC-16-CCITT validation
- Orbital/trajectory & radiation/bus-voltage anomaly detection with A_tau(p)
- Autonomous fault-protection safe-mode advisory gate
- Merkle-sealed science-data checksum ledger
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import hmac
import math
import struct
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


def _epistemic_base() -> dict[str, Any]:
    return {
        "contract": "zoe-reference-domain/v1",
        "domain": "nasa_spacecraft",
        "synthetic_only": True,
        "offline_only": True,
        "non_operational": True,
        "advisory_only": True,
        "educational_simulation_only": True,
        "executed": False,
        "sentience_claimed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
        "tokens_used": 0,
    }


def _crc16_ccitt(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def build_ccsds_frame(apid: int, seq: int, payload: bytes | str) -> bytes:
    """Encode a CCSDS-inspired primary header + payload + 2-byte CRC-16-CCITT frame."""
    if isinstance(apid, bool) or not isinstance(apid, int) or not (0 <= apid <= 0x7FF):
        raise ValueError(f"apid must be an 11-bit integer [0..2047], got {apid!r}")
    if isinstance(seq, bool) or not isinstance(seq, int) or not (0 <= seq <= 0x3FFF):
        raise ValueError(f"seq must be a 14-bit integer [0..16383], got {seq!r}")

    if isinstance(payload, str):
        body = payload.encode("utf-8")
    elif isinstance(payload, (bytes, bytearray)):
        body = bytes(payload)
    else:
        raise ValueError("payload must be bytes, bytearray, or str")

    if len(body) == 0:
        raise ValueError("payload must not be empty")

    # 6-byte CCSDS Space Packet Primary Header
    word0 = (0 << 13) | (0 << 12) | (1 << 11) | (apid & 0x7FF)
    word1 = (3 << 14) | (seq & 0x3FFF)
    # Data field length field = (len(payload) + 2_crc_bytes) - 1
    word2 = (len(body) + 2 - 1) & 0xFFFF
    header = struct.pack(">HHH", word0, word1, word2)
    packet_no_crc = header + body
    crc = _crc16_ccitt(packet_no_crc)
    return packet_no_crc + struct.pack(">H", crc)


def validate_ccsds_frame(frame: bytes | bytearray | Mapping[str, Any]) -> dict[str, Any]:
    """Validate a CCSDS-inspired binary or mapping frame and its CRC-16-CCITT."""
    if isinstance(frame, (bytes, bytearray)):
        buf = bytes(frame)
        if len(buf) < 9:
            return {**_epistemic_base(), "valid": False, "crc_ok": False, "reason": "frame too short"}
        word0, word1, word2 = struct.unpack(">HHH", buf[:6])
        apid = word0 & 0x7FF
        seq = word1 & 0x3FFF
        expected_total_len = 6 + word2 + 1
        body = buf[:-2]
        given_crc = struct.unpack(">H", buf[-2:])[0]
        expected_crc = _crc16_ccitt(body)
        crc_ok = given_crc == expected_crc
        len_ok = len(buf) == expected_total_len
        valid = crc_ok and len_ok
        return {
            **_epistemic_base(),
            "valid": valid,
            "crc_ok": crc_ok,
            "length_ok": len_ok,
            "apid": apid,
            "seq": seq,
            "expected_crc": expected_crc,
            "given_crc": given_crc,
            "payload_length": len(buf) - 8,
        }

    if isinstance(frame, Mapping):
        try:
            apid = int(frame["apid"])
            seq = int(frame["seq"])
            given_crc = int(frame["crc"])
            if "payload_hex" in frame:
                payload_bytes = bytes.fromhex(str(frame["payload_hex"]))
            elif isinstance(frame.get("payload"), (bytes, bytearray)):
                payload_bytes = bytes(frame["payload"])
            elif isinstance(frame.get("payload"), str):
                payload_bytes = frame["payload"].encode("utf-8")
            else:
                raise ValueError("missing payload")
            rebuilt = build_ccsds_frame(apid, seq, payload_bytes)
            expected_crc = struct.unpack(">H", rebuilt[-2:])[0]
            crc_ok = expected_crc == given_crc
        except (KeyError, TypeError, ValueError):
            return {**_epistemic_base(), "valid": False, "crc_ok": False, "reason": "malformed dict frame"}
        return {
            **_epistemic_base(),
            "valid": crc_ok,
            "crc_ok": crc_ok,
            "apid": apid,
            "seq": seq,
            "expected_crc": expected_crc,
            "given_crc": given_crc,
        }

    return {**_epistemic_base(), "valid": False, "crc_ok": False, "reason": "unsupported frame type"}


def _require_finite(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} must be finite numeric, got {val!r}")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{name} must be finite, got {val!r}")
    return f


def detect_orbital_anomaly(
    telemetry: Mapping[str, Any],
    *,
    tau: float = 0.10,
) -> dict[str, Any]:
    """Detect spacecraft orbital/radiation/power/attitude anomalies with A_tau(p)."""
    if not isinstance(telemetry, Mapping):
        raise ValueError("telemetry must be a mapping")
    if not math.isfinite(tau) or tau <= 0.0 or tau >= 1.0:
        raise ValueError("tau must be finite in (0, 1)")

    flux_mev = _require_finite(telemetry.get("flux_mev", 1.0e3), "flux_mev")
    bus_voltage = _require_finite(telemetry.get("bus_voltage", 28.0), "bus_voltage")
    attitude_error = _require_finite(telemetry.get("attitude_error_deg", 0.5), "attitude_error_deg")
    delta_v_residual = _require_finite(telemetry.get("delta_v_residual_mps", 0.0), "delta_v_residual_mps")

    raw_dist = telemetry.get("sensor_dist", [0.70, 0.15, 0.10, 0.05])
    dist_raw = normalize_dist(raw_dist)
    dist = list(dist_raw) if isinstance(dist_raw, list) else list(dist_raw.values())
    prior = [1.0 / len(dist)] * len(dist)
    if len(dist) == 4:
        prior = [0.70, 0.15, 0.10, 0.05]

    anomalies: list[str] = []
    if flux_mev >= 1.0e5:
        anomalies.append("high_radiation_flux_mev")
    if bus_voltage < 22.0 or bus_voltage > 34.0:
        anomalies.append("bus_voltage_out_of_nominal_band")
    if abs(attitude_error) > 10.0:
        anomalies.append("attitude_pointing_error_exceeded")
    if abs(delta_v_residual) > 2.5:
        anomalies.append("orbital_trajectory_residual_exceeded")

    active_modes = a_tau(dist, tau)
    chiasm = causal_chiasm(prior, dist, tau=tau)
    orbital_anomaly = len(anomalies) > 0
    safe_mode_advised = orbital_anomaly or (active_modes <= 1 and dist[-1] > 0.5)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "orbital_anomaly": orbital_anomaly,
        "safe_mode_advised": safe_mode_advised,
        "anomalies": anomalies,
        "flux_mev": flux_mev,
        "bus_voltage": bus_voltage,
        "attitude_error_deg": attitude_error,
        "a_tau": active_modes,
        "shannon_h1": shannon_h1(dist),
        "chiasm": chiasm,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def evaluate_fault_protection(
    telemetry: Mapping[str, Any],
    *,
    tau: float = 0.10,
) -> dict[str, Any]:
    """Evaluate spacecraft fault protection and produce a non-executing safe-mode advisory."""
    anomaly_report = detect_orbital_anomaly(telemetry, tau=tau)
    safe_mode_advised = bool(anomaly_report["safe_mode_advised"])

    pipeline = OperationalPipeline("nasa_spacecraft")
    meas = pipeline.record_measurement(
        {
            "flux_mev": anomaly_report["flux_mev"],
            "bus_voltage": anomaly_report["bus_voltage"],
            "attitude_error_deg": anomaly_report["attitude_error_deg"],
        },
        source_id="ccsds_telemetry_sim",
    )
    evid = pipeline.derive_evidence(
        meas,
        {
            "anomalies": anomaly_report["anomalies"],
            "a_tau": anomaly_report["a_tau"],
            "chiasm_ei": anomaly_report["chiasm"]["ei"],
        },
    )
    belief = pipeline.update_belief(
        evid,
        {
            "orbital_anomaly": anomaly_report["orbital_anomaly"],
            "safe_mode_advised": safe_mode_advised,
        },
    )
    action = pipeline.propose_advisory_action(
        belief,
        "SAFE_MODE_ADVISORY_RECOMMENDED_HUMAN_CONFIRM"
        if safe_mode_advised
        else "NOMINAL_ORBITAL_OBSERVATION_ADVISORY",
        flight_control_authorized=False,
    )
    envelope = pipeline.to_envelope(meas, evid, belief, action)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "orbital_anomaly": anomaly_report["orbital_anomaly"],
        "safe_mode_advised": safe_mode_advised,
        "advisory_recommendation": action.advisory_action,
        "anomalies": anomaly_report["anomalies"],
        "a_tau": anomaly_report["a_tau"],
        "shannon_h1": anomaly_report["shannon_h1"],
        "chiasm": anomaly_report["chiasm"],
        "epistemic_envelope": envelope,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def build_science_ledger(packets: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Seal synthetic spacecraft science-data packets into a Merkle checksum ledger."""
    if not isinstance(packets, Sequence) or isinstance(packets, (str, bytes)) or len(packets) == 0:
        raise ValueError("packets must be a non-empty sequence of mappings")

    stored: list[dict[str, Any]] = []
    packet_hashes: list[str] = []
    merkle = MerkleLedger()
    for idx, pkt in enumerate(packets):
        if not isinstance(pkt, Mapping):
            raise ValueError(f"packets[{idx}] must be a mapping")
        pkt_copy = copy.deepcopy(dict(pkt))
        packet_hashes.append(canonical_sha256(pkt_copy))
        merkle.append("measurement", pkt_copy, actor="spacecraft_science_bus")
        stored.append(pkt_copy)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "packets": stored,
        "packet_hashes": packet_hashes,
        "packet_count": len(stored),
        "merkle_root": merkle.merkle_root(),
        "head_hash": merkle.head_hash,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def verify_science_ledger(ledger: Mapping[str, Any]) -> dict[str, Any]:
    """Verify spacecraft science-data Merkle checksum ledger against tampering."""
    if not isinstance(ledger, Mapping):
        return {**_epistemic_base(), "valid": False, "verified": False}
    packets = None
    for k in ("packets", "records", "entries", "items"):
        if k in ledger:
            packets = ledger[k]
            break
    if not isinstance(packets, list) or len(packets) == 0:
        return {**_epistemic_base(), "valid": False, "verified": False}

    recomputed = MerkleLedger()
    recomputed_hashes: list[str] = []
    try:
        for p in packets:
            if not isinstance(p, Mapping):
                raise ValueError("invalid packet")
            d = dict(p)
            recomputed_hashes.append(canonical_sha256(d))
            recomputed.append("measurement", d, actor="spacecraft_science_bus")
    except (TypeError, ValueError):
        return {**_epistemic_base(), "valid": False, "verified": False}

    ok = True
    given_root = ledger.get("merkle_root")
    given_rep = ledger.get("report_sha256")
    if not isinstance(given_root, str) or not hmac.compare_digest(recomputed.merkle_root(), given_root):
        ok = False
    if ledger.get("packet_hashes") != recomputed_hashes:
        ok = False
    if not isinstance(given_rep, str) or not hmac.compare_digest(canonical_sha256(dict(ledger)), given_rep):
        ok = False

    return {
        **_epistemic_base(),
        "valid": ok,
        "verified": ok,
        "packet_count": len(packets),
        "merkle_root": recomputed.merkle_root(),
    }


def run_demo() -> dict[str, Any]:
    """Run offline NASA CCSDS framing, safe-mode advisory, and science ledger demo."""
    frame_bytes = build_ccsds_frame(apid=42, seq=1, payload=b"ZOE-SCIENCE-01")
    frame_ver = validate_ccsds_frame(frame_bytes)
    fault = evaluate_fault_protection(
        {
            "flux_mev": 9.8e5,
            "bus_voltage": 18.2,
            "attitude_error_deg": 42.0,
            "sensor_dist": [0.05, 0.05, 0.15, 0.75],
        }
    )
    ledger = build_science_ledger(
        [
            {"packet": "SYNTH-PKT-01", "sha256": canonical_sha256({"frame_hex": frame_bytes.hex()})},
            {"packet": "SYNTH-PKT-02", "sha256": canonical_sha256({"obs": "magnetometer_sample"})},
        ]
    )
    ledger_ver = verify_science_ledger(ledger)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "ccsds_frame_hex": frame_bytes.hex(),
        "ccsds_validation": frame_ver,
        "fault_protection_advisory": fault,
        "science_ledger": ledger,
        "science_ledger_verification": ledger_ver,
        "epistemic_envelope": fault["epistemic_envelope"],
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


__all__ = [
    "build_ccsds_frame",
    "build_science_ledger",
    "detect_orbital_anomaly",
    "evaluate_fault_protection",
    "run_demo",
    "validate_ccsds_frame",
    "verify_science_ledger",
]
