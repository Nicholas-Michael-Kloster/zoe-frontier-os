"""U.S. Air Force Non-Operational Avionics Advisory & Maintenance Reference Module.

Strictly defensive, educational, non-operational advisory module (zero weapons,
zero targeting, flight_control_authorized=False, executed=False):
- MIL-STD-1553-inspired telemetry frame packing & CRC-16-CCITT verification
- FlightState envelope & multi-sensor disagreement A_tau(p) advisory monitor
- SHA-256 airframe maintenance inspection ledger
- Offline anti-jam communications resilience checklist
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
    theorem15_consensus,
)
from zoe_frontier_os.studio.flight_sim import FlightSim, FlightState


def _epistemic_base() -> dict[str, Any]:
    return {
        "contract": "zoe-reference-domain/v1",
        "domain": "usaf_avionics",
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


def build_1553_frame(rt_addr: int, subaddr: int, words: Sequence[int]) -> dict[str, Any]:
    """Encode a synthetic MIL-STD-1553-inspired telemetry frame with CRC-16-CCITT."""
    if isinstance(rt_addr, bool) or not isinstance(rt_addr, int) or not (0 <= rt_addr <= 31):
        raise ValueError(f"rt_addr must be in [0, 31], got {rt_addr!r}")
    if isinstance(subaddr, bool) or not isinstance(subaddr, int) or not (0 <= subaddr <= 31):
        raise ValueError(f"subaddr must be in [0, 31], got {subaddr!r}")
    if not isinstance(words, Sequence) or isinstance(words, (str, bytes)) or not (1 <= len(words) <= 32):
        raise ValueError("words must be a sequence of 1..32 16-bit integers")

    clean_words: list[int] = []
    for idx, w in enumerate(words):
        if isinstance(w, bool) or not isinstance(w, int) or not (0 <= w <= 0xFFFF):
            raise ValueError(f"words[{idx}] must be an int in [0, 65535], got {w!r}")
        clean_words.append(w)

    word_count_field = len(clean_words) & 0x1F
    command_word = ((rt_addr & 0x1F) << 11) | (0 << 10) | ((subaddr & 0x1F) << 5) | word_count_field
    raw_bytes = struct.pack(f">{1 + len(clean_words)}H", command_word, *clean_words)
    crc = _crc16_ccitt(raw_bytes)

    return {
        **_epistemic_base(),
        "rt_addr": rt_addr,
        "subaddr": subaddr,
        "command_word": command_word,
        "words": clean_words,
        "word_count": len(clean_words),
        "crc": crc,
        "raw_hex": raw_bytes.hex(),
    }


def verify_1553_frame(frame: Mapping[str, Any] | bytes | bytearray) -> dict[str, Any]:
    """Verify a synthetic MIL-STD-1553-inspired frame and its CRC-16-CCITT checksum."""
    if isinstance(frame, (bytes, bytearray)):
        buf = bytes(frame)
        if len(buf) < 6 or len(buf) % 2 != 0:
            return {**_epistemic_base(), "valid": False, "crc_ok": False, "reason": "bad length"}
        body, crc_bytes = buf[:-2], buf[-2:]
        given_crc = struct.unpack(">H", crc_bytes)[0]
        expected_crc = _crc16_ccitt(body)
        crc_ok = given_crc == expected_crc
        return {
            **_epistemic_base(),
            "valid": crc_ok,
            "crc_ok": crc_ok,
            "expected_crc": expected_crc,
            "given_crc": given_crc,
        }

    if not isinstance(frame, Mapping):
        return {**_epistemic_base(), "valid": False, "crc_ok": False, "reason": "invalid frame type"}

    try:
        rt_addr = int(frame["rt_addr"])
        subaddr = int(frame["subaddr"])
        words = [int(w) for w in frame["words"]]
        given_crc = int(frame["crc"])
    except (KeyError, TypeError, ValueError):
        return {**_epistemic_base(), "valid": False, "crc_ok": False, "reason": "malformed fields"}

    if not (0 <= rt_addr <= 31 and 0 <= subaddr <= 31 and 1 <= len(words) <= 32):
        return {**_epistemic_base(), "valid": False, "crc_ok": False, "reason": "out of range"}
    if any(w < 0 or w > 0xFFFF for w in words):
        return {**_epistemic_base(), "valid": False, "crc_ok": False, "reason": "word out of range"}

    cmd_word = ((rt_addr & 0x1F) << 11) | (0 << 10) | ((subaddr & 0x1F) << 5) | (len(words) & 0x1F)
    raw_bytes = struct.pack(f">{1 + len(words)}H", cmd_word, *words)
    expected_crc = _crc16_ccitt(raw_bytes)
    crc_ok = expected_crc == given_crc
    cmd_ok = ("command_word" not in frame) or (int(frame["command_word"]) == cmd_word)
    valid = crc_ok and cmd_ok

    return {
        **_epistemic_base(),
        "valid": valid,
        "crc_ok": crc_ok,
        "expected_crc": expected_crc,
        "given_crc": given_crc,
        "rt_addr": rt_addr,
        "subaddr": subaddr,
    }


def _extract_state_field(state: FlightState | Mapping[str, Any], name: str, default: Any = 0.0) -> Any:
    if isinstance(state, Mapping):
        return state.get(name, default)
    return getattr(state, name, default)


def _require_finite(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{name} must be finite numeric, got {val!r}")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{name} must be finite, got {val!r}")
    return f


def monitor_flight_envelope(
    flight_state: FlightState | Mapping[str, Any],
    *,
    sensor_readings: Mapping[str, Sequence[float]] | None = None,
    tau: float = 0.10,
) -> dict[str, Any]:
    """Consume FlightState from flight_sim and output an advisory-only A_tau(p) monitor."""
    if not isinstance(flight_state, (FlightState, Mapping)):
        raise ValueError("flight_state must be a FlightState or mapping")
    if not math.isfinite(tau) or tau <= 0.0 or tau >= 1.0:
        raise ValueError("tau must be finite in (0, 1)")

    airspeed = _require_finite(_extract_state_field(flight_state, "airspeed"), "airspeed")
    alpha = _require_finite(_extract_state_field(flight_state, "alpha"), "alpha")
    beta = _require_finite(_extract_state_field(flight_state, "beta"), "beta")
    phi = _require_finite(_extract_state_field(flight_state, "phi"), "phi")
    theta = _require_finite(_extract_state_field(flight_state, "theta"), "theta")
    psi = _require_finite(_extract_state_field(flight_state, "psi"), "psi")
    vsi = _require_finite(_extract_state_field(flight_state, "vsi"), "vsi")
    flaps = _require_finite(_extract_state_field(flight_state, "flaps", 0.0), "flaps")
    stalled = bool(_extract_state_field(flight_state, "stalled", False))
    crashed = bool(_extract_state_field(flight_state, "crashed", False))

    alpha_crit = FlightSim.ALPHA_CRIT_BASE + 0.04 * max(0.0, flaps)
    aoa_exceeded = abs(alpha) >= alpha_crit
    low_airspeed = airspeed < 18.0
    excessive_bank = abs(phi) > 1.05
    envelope_breached = stalled or crashed or aoa_exceeded or low_airspeed or excessive_bank

    if sensor_readings is None:
        stall_w = min(0.85, max(0.05, abs(alpha) / max(alpha_crit, 0.1) * 0.5))
        bank_w = min(0.50, max(0.05, abs(phi) * 0.25))
        vsi_w = min(0.50, max(0.05, abs(vsi) / 60.0))
        nominal_w = max(0.05, 1.0 - min(0.90, (stall_w + bank_w + vsi_w) / 2.0))
        imu_vec = normalize_dist([nominal_w, stall_w, bank_w, vsi_w])
        pitot_vec = normalize_dist([nominal_w * (1.1 if airspeed >= 25.0 else 0.4), stall_w * 1.2, bank_w, vsi_w])
        aoa_vec = normalize_dist([nominal_w * (0.3 if aoa_exceeded else 1.0), stall_w * 1.4, bank_w * 0.8, vsi_w])
        sensors = {"imu": imu_vec, "pitot": pitot_vec, "aoa_vane": aoa_vec}
    else:
        sensors = dict(sensor_readings)

    consensus = theorem15_consensus(sensors, tau=tau)
    ensemble = list(consensus["ensemble_mean"])
    active_modes = a_tau(ensemble, tau)
    chiasm = causal_chiasm([0.70, 0.10, 0.10, 0.10], ensemble, tau=tau)

    advisory_level = (
        "CRITICAL_ADVISORY_ONLY"
        if (stalled or crashed)
        else ("ENVELOPE_WARNING_ADVISORY" if envelope_breached else "NOMINAL_ADVISORY")
    )

    pipeline = OperationalPipeline("usaf_avionics")
    meas = pipeline.record_measurement(
        {
            "airspeed": airspeed,
            "alpha": alpha,
            "beta": beta,
            "phi": phi,
            "theta": theta,
            "psi": psi,
            "vsi": vsi,
            "stalled": stalled,
            "crashed": crashed,
        },
        source_id="flight_sim_6dof_bus",
    )
    evid = pipeline.derive_evidence(
        meas,
        {
            "alpha_crit": alpha_crit,
            "envelope_breached": envelope_breached,
            "sensor_diversity_dk": consensus["diversity_dk"],
            "a_tau": active_modes,
        },
    )
    belief = pipeline.update_belief(
        evid,
        {
            "advisory_level": advisory_level,
            "chiasm_shift": chiasm["shift"],
            "ensemble_mean": ensemble,
        },
    )
    action = pipeline.propose_advisory_action(
        belief,
        f"HUMAN_PILOT_ADVISORY_{advisory_level}",
        flight_control_authorized=False,
    )
    envelope = pipeline.to_envelope(meas, evid, belief, action)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "advisory_level": advisory_level,
        "envelope_breached": envelope_breached,
        "alpha": alpha,
        "alpha_crit": round(alpha_crit, 6),
        "airspeed": airspeed,
        "stalled": stalled,
        "crashed": crashed,
        "sensor_disagreement_dk": consensus["diversity_dk"],
        "a_tau": active_modes,
        "shannon_h1": shannon_h1(ensemble),
        "chiasm": chiasm,
        "theorem15": consensus,
        "epistemic_envelope": envelope,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def build_maintenance_ledger(entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Seal airframe maintenance inspection entries with SHA-256 and Merkle root."""
    if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)) or len(entries) == 0:
        raise ValueError("entries must be a non-empty sequence of mappings")

    stored: list[dict[str, Any]] = []
    entry_hashes: list[str] = []
    merkle = MerkleLedger()
    for idx, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            raise ValueError(f"entries[{idx}] must be a mapping")
        e_copy = copy.deepcopy(dict(entry))
        entry_hashes.append(canonical_sha256(e_copy))
        merkle.append("measurement", e_copy, actor="maintenance_inspector_sim")
        stored.append(e_copy)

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


def verify_maintenance_ledger(ledger: Mapping[str, Any]) -> dict[str, Any]:
    """Verify SHA-256 maintenance inspection ledger integrity."""
    if not isinstance(ledger, Mapping):
        return {**_epistemic_base(), "valid": False, "verified": False}
    entries = None
    for k in ("entries", "records", "inspections"):
        if k in ledger:
            entries = ledger[k]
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
            recomputed.append("measurement", d, actor="maintenance_inspector_sim")
    except (TypeError, ValueError):
        return {**_epistemic_base(), "valid": False, "verified": False}

    ok = True
    given_root = ledger.get("merkle_root")
    given_rep = ledger.get("report_sha256")
    if not isinstance(given_root, str) or not hmac.compare_digest(recomputed.merkle_root(), given_root):
        ok = False
    if ledger.get("entry_hashes") != recomputed_hashes:
        ok = False
    if not isinstance(given_rep, str) or not hmac.compare_digest(canonical_sha256(dict(ledger)), given_rep):
        ok = False

    return {
        **_epistemic_base(),
        "valid": ok,
        "verified": ok,
        "entry_count": len(entries),
        "merkle_root": recomputed.merkle_root(),
    }


def evaluate_comms_resilience(status: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Offline defensive communications resilience checklist (zero weapons/targeting)."""
    st = dict(status) if isinstance(status, Mapping) else {}
    link_degraded = bool(st.get("link_degraded", False))
    jammed = list(st.get("jammed_channels", []))
    total_channels = max(4, int(st.get("total_channels", 8)))
    clear_channels = max(0, total_channels - len(jammed))

    dist = normalize_dist([float(clear_channels) + 0.1, float(len(jammed)) + 0.1, 1.0])
    checklist = [
        {"step": "verify_offline_inertial_nav_fallback", "required": link_degraded},
        {"step": "switch_to_clear_defensive_uhf_channel", "clear_channels": clear_channels},
        {"step": "log_interference_spectrum_sha256", "jammed_count": len(jammed)},
    ]

    out: dict[str, Any] = {
        **_epistemic_base(),
        "link_degraded": link_degraded,
        "jammed_channels": jammed,
        "clear_channels": clear_channels,
        "checklist": checklist,
        "a_tau": a_tau(dist, 0.10),
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def run_demo() -> dict[str, Any]:
    """Run offline USAF synthetic avionics, 1553 CRC, FlightState, and maintenance demo."""
    sim = FlightSim(airborne=True)
    state = sim.step(5)
    advisory = monitor_flight_envelope(state)
    frame = build_1553_frame(rt_addr=3, subaddr=2, words=[0x1234, 0xABCD, 0x0055])
    frame_ver = verify_1553_frame(frame)
    ledger = build_maintenance_ledger(
        [{"airframe": "SYNTH-TRAINER-01", "hours": 420.5, "status": "nominal"}]
    )
    ledger_ver = verify_maintenance_ledger(ledger)
    comms = evaluate_comms_resilience({"link_degraded": True, "jammed_channels": [2, 3]})

    out: dict[str, Any] = {
        **_epistemic_base(),
        "flight_envelope_advisory": advisory,
        "mil_std_1553_frame": frame,
        "mil_std_1553_verification": frame_ver,
        "maintenance_ledger": ledger,
        "maintenance_verification": ledger_ver,
        "comms_resilience": comms,
        "epistemic_envelope": advisory["epistemic_envelope"],
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


__all__ = [
    "build_1553_frame",
    "build_maintenance_ledger",
    "evaluate_comms_resilience",
    "monitor_flight_envelope",
    "run_demo",
    "verify_1553_frame",
    "verify_maintenance_ledger",
]
