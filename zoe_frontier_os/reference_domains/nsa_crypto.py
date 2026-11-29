"""NSA Defensive Cryptography, CNSA 2.0 Readiness & Provenance Reference Module.

Provides strictly defensive, educational, offline-verifiable tooling:
- CNSA 2.0 algorithm readiness auditing
- Educational reduced-round toy ARX A_tau(p) statistical stopping simulation
- Explicit clean abstention on full-round standard ciphers (e.g., AES-256, ChaCha20)
- Cryptographic provenance sealing and canonical SHA-256 tamper verification
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import hmac
import math
from typing import Any

from zoe_frontier_os.metacognition import (
    OperationalPipeline,
    a_tau,
    canonical_sha256,
    causal_chiasm,
    normalize_dist,
    shannon_h1,
)

CNSA2_APPROVED: frozenset[str] = frozenset(
    {
        "AES-256",
        "AES256",
        "SHA-384",
        "SHA384",
        "SHA-512",
        "SHA512",
        "ML-KEM-1024",
        "ML-DSA-87",
        "LMS",
        "XMSS",
    }
)

DEPRECATED_ALGORITHMS: frozenset[str] = frozenset(
    {
        "MD5",
        "SHA-1",
        "SHA1",
        "DES",
        "3DES",
        "RC4",
        "RSA-1024",
        "RSA-2048",
        "ECDSA-P256",
        "AES-128",
        "AES128",
        "AES-192",
    }
)


def _epistemic_base() -> dict[str, Any]:
    return {
        "contract": "zoe-reference-domain/v1",
        "domain": "nsa_crypto",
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


def check_cnsa2_readiness(algorithms: Sequence[str]) -> dict[str, Any]:
    """Audit a list of cryptographic algorithm names against CNSA 2.0 standards."""
    if not isinstance(algorithms, Sequence) or isinstance(algorithms, (str, bytes)) or len(algorithms) == 0:
        raise ValueError("algorithms must be a non-empty sequence of strings")

    approved: list[str] = []
    deprecated: list[str] = []
    unknown: list[str] = []

    for raw in algorithms:
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f"Invalid algorithm name: {raw!r}")
        norm = raw.strip().upper()
        if norm in CNSA2_APPROVED:
            approved.append(norm)
        elif norm in DEPRECATED_ALGORITHMS:
            deprecated.append(norm)
        else:
            unknown.append(norm)

    compliant = len(deprecated) == 0 and len(unknown) == 0 and len(approved) > 0
    counts = [
        float(len(approved)) + 1e-6,
        float(len(deprecated)) + 1e-6,
        float(len(unknown)) + 1e-6,
    ]
    dist = normalize_dist(counts)
    active_categories = a_tau(dist, 0.10)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "algorithms_checked": len(algorithms),
        "approved": approved,
        "deprecated": deprecated,
        "unknown": unknown,
        "compliant": compliant,
        "cnsa2_ready": compliant,
        "a_tau": active_categories,
        "shannon_h1": shannon_h1(dist),
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def evaluate_cipher_stopping(
    config: Mapping[str, Any] | None = None,
    *,
    cipher: str = "TOY-ARX",
    rounds: int | None = None,
    full_rounds: int | None = None,
    samples: int = 64,
    tau: float = 0.10,
) -> dict[str, Any]:
    """Educational reduced-round A_tau(p) stopping demo; abstains cleanly on full-round ciphers."""
    if config is not None:
        if not isinstance(config, Mapping):
            raise ValueError("config must be a mapping")
        cipher = str(config.get("cipher", cipher))
        if rounds is None and "rounds" in config:
            rounds = config["rounds"]
        if full_rounds is None and "full_rounds" in config:
            full_rounds = config["full_rounds"]
        if "samples" in config:
            samples = int(config["samples"])
        if "tau" in config:
            tau = float(config["tau"])

    r_val = 2 if rounds is None else int(rounds)
    full_val = 16 if full_rounds is None else int(full_rounds)
    if r_val < 1 or full_val < 1:
        raise ValueError("rounds and full_rounds must be >= 1")
    if samples < 8:
        raise ValueError("samples must be >= 8")
    if not math.isfinite(tau) or tau <= 0.0 or tau >= 1.0:
        raise ValueError("tau must be finite in (0, 1)")

    pipeline = OperationalPipeline("nsa_crypto")
    meas = pipeline.record_measurement(
        {"cipher": cipher, "rounds": r_val, "full_rounds": full_val, "samples": samples},
        source_id="cnsa_lab_sim",
    )

    if r_val >= full_val:
        uniform = [0.25, 0.25, 0.25, 0.25]
        evid = pipeline.derive_evidence(
            meas,
            {"regime": "full_round", "distinguishable_bias": False, "a_tau": a_tau(uniform, tau)},
        )
        belief = pipeline.update_belief(
            evid,
            {"decision": "abstain", "reason": "full-round standard cipher indistinguishable"},
        )
        action = pipeline.propose_advisory_action(
            belief,
            "ABSTAIN_ON_FULL_ROUND_CIPHER",
        )
        env = pipeline.to_envelope(meas, evid, belief, action)
        out: dict[str, Any] = {
            **_epistemic_base(),
            "cipher": cipher,
            "regime": "full_round",
            "rounds": r_val,
            "full_rounds": full_val,
            "abstained": True,
            "abstain": True,
            "broken": False,
            "reason": "Clean abstention: full-round ciphers exhibit no offline statistical distinguisher.",
            "bucket_distribution": uniform,
            "a_tau": a_tau(uniform, tau),
            "shannon_h1": shannon_h1(uniform),
            "epistemic_envelope": env,
        }
        out["report_sha256"] = canonical_sha256(out)
        return out

    # Educational reduced-round toy ARX permutation (strictly synthetic)
    buckets = [0.0, 0.0, 0.0, 0.0]
    for s in range(samples):
        state = (s * 17 + 5) & 0xFF
        for rnd in range(r_val):
            rot = ((state << 3) | (state >> 5)) & 0xFF
            state = (state ^ rot ^ ((rnd + 1) * 0x5A)) & 0xFF
        pop = state.bit_count()
        bucket_idx = min(3, pop // 2)
        buckets[bucket_idx] += 1.0

    dist_raw = normalize_dist([b + 1e-3 for b in buckets])
    dist = list(dist_raw) if isinstance(dist_raw, list) else list(dist_raw.values())
    active = a_tau(dist, tau)
    chiasm = causal_chiasm([0.25, 0.25, 0.25, 0.25], dist, tau=tau)

    evid = pipeline.derive_evidence(
        meas,
        {
            "regime": "reduced_round_educational",
            "bucket_distribution": dist,
            "a_tau": active,
            "chiasm_ei": chiasm["ei"],
        },
    )
    belief = pipeline.update_belief(
        evid,
        {"decision": "reduced_round_observation", "stopped_early": active < 4},
    )
    action = pipeline.propose_advisory_action(
        belief,
        "RECORD_EDUCATIONAL_REDUCED_ROUND_METRIC",
    )
    env = pipeline.to_envelope(meas, evid, belief, action)

    out = {
        **_epistemic_base(),
        "cipher": cipher,
        "regime": "reduced_round",
        "rounds": r_val,
        "full_rounds": full_val,
        "abstained": False,
        "abstain": False,
        "broken": False,
        "stopped_early": active < 4,
        "bucket_distribution": dist,
        "a_tau": active,
        "shannon_h1": shannon_h1(dist),
        "chiasm": chiasm,
        "epistemic_envelope": env,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def seal_provenance(payload: Any) -> dict[str, Any]:
    """Seal an artifact payload with a canonical SHA-256 provenance digest."""
    payload_copy = copy.deepcopy(payload)
    prov_sha = canonical_sha256(payload_copy)
    out: dict[str, Any] = {
        **_epistemic_base(),
        "payload": payload_copy,
        "provenance_sha256": prov_sha,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def verify_provenance(sealed: Mapping[str, Any]) -> dict[str, Any]:
    """Verify canonical SHA-256 provenance seal and detect payload tampering."""
    if not isinstance(sealed, Mapping) or "payload" not in sealed:
        return {**_epistemic_base(), "valid": False, "verified": False, "reason": "missing payload"}

    try:
        expected_prov = canonical_sha256(sealed["payload"])
        expected_rep = canonical_sha256(dict(sealed))
    except (TypeError, ValueError):
        return {**_epistemic_base(), "valid": False, "verified": False, "reason": "unhashable"}

    given_prov = sealed.get("provenance_sha256")
    given_rep = sealed.get("report_sha256")
    ok = isinstance(given_prov, str) and hmac.compare_digest(expected_prov, given_prov)
    if isinstance(given_rep, str):
        ok = ok and hmac.compare_digest(expected_rep, given_rep)
    else:
        ok = False

    return {
        **_epistemic_base(),
        "valid": ok,
        "verified": ok,
        "provenance_sha256": expected_prov,
    }


def run_demo() -> dict[str, Any]:
    """Run offline CNSA 2.0 readiness, reduced/full-round stopping, and provenance demo."""
    cnsa_legacy = check_cnsa2_readiness(["AES-128", "RSA-2048", "SHA-1"])
    cnsa_ready = check_cnsa2_readiness(["AES-256", "SHA-384", "ML-KEM-1024", "ML-DSA-87"])
    reduced = evaluate_cipher_stopping({"cipher": "TOY-ARX", "rounds": 2, "full_rounds": 16})
    full_abstain = evaluate_cipher_stopping({"cipher": "AES-256", "rounds": 14, "full_rounds": 14})
    sealed = seal_provenance({"artifact": "cnsa2-policy-baseline", "status": "verified"})
    verified = verify_provenance(sealed)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "cnsa2_legacy_check": cnsa_legacy,
        "cnsa2_ready_check": cnsa_ready,
        "reduced_round_demo": reduced,
        "full_round_abstention": full_abstain,
        "provenance_seal": sealed,
        "provenance_verification": verified,
        "epistemic_envelope": full_abstain["epistemic_envelope"],
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


__all__ = [
    "CNSA2_APPROVED",
    "DEPRECATED_ALGORITHMS",
    "check_cnsa2_readiness",
    "evaluate_cipher_stopping",
    "run_demo",
    "seal_provenance",
    "verify_provenance",
]
