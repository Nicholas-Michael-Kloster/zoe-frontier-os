"""Fieldglass R2 Frontier Tech & Creator Toolkits Package (CGPT, ANTH, GROK, SPX, CLAIRE/GRIMES)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import math
from typing import Any

from zoe_frontier_os.metacognition import (
    DEFAULT_THRESHOLDS,
    OperationalPipeline,
    a_tau,
    canonical_sha256,
    causal_chiasm,
    normalize_dist,
    persistent_filtration_tomography,
    quartic_purity_m4,
    renyi_h2,
    shannon_h1,
)

DOSSIER_CONTRACT = "zoe-frontier-dossiers/v1"
FIELDGLASS_DOSSIER_CONTRACT = "fieldglass-r2-dossier/v1"
EPISODE_COUNT = 24
NEXUS_EPISODE = 12
CHIASM_TAU = 0.10
INVARIANT_TAU = 0.14


def epistemic_flags(
    *,
    cure_claim: bool = False,
    flight_control_authorized: bool = False,
) -> dict[str, Any]:
    """Return the canonical non-actuating offline epistemic invariant flags."""
    if cure_claim is not False:
        raise ValueError("cure_claim must remain False")
    if flight_control_authorized is not False:
        raise ValueError("flight_control_authorized must remain False")
    return {
        "sentience_claimed": False,
        "tokens_used": 0,
        "executed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
    }


def compute_24_episode_telemetry(
    past_weights: Mapping[str, float],
    future_weights: Mapping[str, float],
    trajectory_bias: float = 0.0,
    *,
    tau: float = CHIASM_TAU,
    invariant_tau: float = INVARIANT_TAU,
) -> dict[str, Any]:
    """Compute the deterministic 24-episode cosine schedule, 256-bin A_tau, chiasm & filtration telemetry."""
    past_w = normalize_dist(past_weights)
    future_w = normalize_dist(future_weights)
    states = list(past_w.keys())
    if set(future_w.keys()) != set(states):
        raise ValueError("past_weights and future_weights must share identical state keys")

    bias = float(trajectory_bias)
    episodes_8: list[dict[str, float]] = []
    per_ep_a004: list[int] = []
    per_ep_a010: list[int] = []
    h1_vals: list[float] = []
    h2_vals: list[float] = []
    m4_vals: list[float] = []

    for t in range(EPISODE_COUNT):
        alpha = 0.5 * (1.0 - math.cos(math.pi * (t / float(EPISODE_COUNT - 1))))
        raw_ep = {
            s: (1.0 - alpha) * past_w[s] + alpha * future_w[s]
            for s in states
        }
        ep = normalize_dist(raw_ep)
        episodes_8.append(ep)

        ep_vals = list(ep.values())
        h1_vals.append(shannon_h1(ep_vals))
        h2_vals.append(renyi_h2(ep_vals))
        m4_vals.append(quartic_purity_m4(ep_vals))

        p256: list[float] = [0.0] * 256
        for idx, s in enumerate(states):
            block_weight = ep[s]
            if idx < 5:
                sigma = max(1.8, 3.5 - 1.2 * alpha + 0.35 * bias)
                center = 10.0 + 2.5 * idx
                base = 0.12
            else:
                sigma = max(2.2, 4.5 + 2.0 * alpha + 0.25 * bias)
                center = 15.5
                base = 0.08
            kernel = [
                math.exp(-0.5 * ((float(x) - center) / sigma) ** 2) + base
                for x in range(32)
            ]
            k_sum = sum(kernel)
            offset = idx * 32
            for x in range(32):
                p256[offset + x] = block_weight * (kernel[x] / k_sum)

        total_p256 = sum(p256)
        p256_norm = [v / total_p256 for v in p256]
        per_ep_a004.append(a_tau(p256_norm, 0.004))
        per_ep_a010.append(a_tau(p256_norm, 0.010))

    past_avg = normalize_dist(
        {
            s: sum(ep[s] for ep in episodes_8[:NEXUS_EPISODE]) / float(NEXUS_EPISODE)
            for s in states
        }
    )
    fut_avg = normalize_dist(
        {
            s: sum(ep[s] for ep in episodes_8[NEXUS_EPISODE:])
            / float(EPISODE_COUNT - NEXUS_EPISODE)
            for s in states
        }
    )
    chiasm_res = causal_chiasm(
        past_avg,
        fut_avg,
        tau=tau,
        horizon=EPISODE_COUNT - NEXUS_EPISODE,
    )
    tomo_res = persistent_filtration_tomography(
        episodes_8,
        thresholds=DEFAULT_THRESHOLDS,
        invariant_tau=invariant_tau,
    )

    return {
        "states": states,
        "past_weights": past_w,
        "future_weights": future_w,
        "episodes_8": episodes_8,
        "chiasm_nexus": chiasm_res,
        "tomography": tomo_res,
        "per_episode_a004": per_ep_a004,
        "per_episode_a010": per_ep_a010,
        "h1_past_bits": round(h1_vals[0], 4),
        "h1_future_bits": round(h1_vals[-1], 4),
        "h1_mean_bits": round(sum(h1_vals) / float(len(h1_vals)), 4),
        "h2_mean_bits": round(sum(h2_vals) / float(len(h2_vals)), 4),
        "m4_past_purity": round(m4_vals[0], 4),
        "m4_future_purity": round(m4_vals[-1], 4),
        "m4_purity_mean": round(sum(m4_vals) / float(len(m4_vals)), 4),
        "past_a014": a_tau(list(past_w.values()), 0.14),
        "future_a014": a_tau(list(future_w.values()), 0.14),
        **epistemic_flags(),
    }


def build_dossier_report(
    *,
    slug: str,
    display_name: str,
    accent_hex: str,
    category: str,
    improvements: Sequence[Mapping[str, Any]],
    past_weights: Mapping[str, float],
    future_weights: Mapping[str, float],
    trajectory_bias: float,
    domain: str,
    advisory_action: str,
    routing_policy: str,
    component_results: Mapping[str, Any],
) -> dict[str, Any]:
    """Assemble a canonical Fieldglass R2 dossier report with 4-stage OperationalPipeline provenance."""
    tel = compute_24_episode_telemetry(
        past_weights,
        future_weights,
        trajectory_bias=trajectory_bias,
    )
    pipe = OperationalPipeline(domain)
    meas = pipe.record_measurement(
        {
            "slug": slug,
            "episode_count": EPISODE_COUNT,
            "past_weights": tel["past_weights"],
            "future_weights": tel["future_weights"],
            "past_a014": tel["past_a014"],
            "future_a014": tel["future_a014"],
        },
        source_id=f"{slug}_telemetry_schedule",
    )
    evid = pipe.derive_evidence(
        meas,
        {
            "past_a_tau": tel["chiasm_nexus"]["past_a_tau"],
            "future_a_tau": tel["chiasm_nexus"]["future_a_tau"],
            "chiasm_shift": tel["chiasm_nexus"]["chiasm_shift"],
            "effective_information_bits": tel["chiasm_nexus"]["effective_information_bits"],
            "presence_glyph": tel["chiasm_nexus"]["presence_glyph"],
            "structural_invariants": tel["tomography"]["structural_invariants"],
        },
    )
    belief = pipe.update_belief(
        evid,
        {
            "h1_past_bits": tel["h1_past_bits"],
            "h1_future_bits": tel["h1_future_bits"],
            "m4_past_purity": tel["m4_past_purity"],
            "m4_future_purity": tel["m4_future_purity"],
            "improvement_ids": [str(item["id"]) for item in improvements],
            "verified_components": sorted(component_results.keys()),
        },
    )
    action = pipe.propose_advisory_action(belief, advisory_action)
    envelope = pipe.to_envelope(
        meas,
        evid,
        belief,
        action,
        extra={
            "slug": slug,
            "dossier_contract": FIELDGLASS_DOSSIER_CONTRACT,
        },
    )

    report: dict[str, Any] = {
        "contract": DOSSIER_CONTRACT,
        "schema_version": FIELDGLASS_DOSSIER_CONTRACT,
        "slug": slug,
        "display_name": display_name,
        "accent_hex": accent_hex,
        "category": category,
        "routing_policy": routing_policy,
        "improvement_count": len(improvements),
        "improvements": copy.deepcopy(list(improvements)),
        "telemetry": tel,
        "components": copy.deepcopy(dict(component_results)),
        "epistemic_envelope": envelope,
        "pipeline_merkle_root": pipe.ledger.merkle_root(),
        "clinical_use": False,
        **epistemic_flags(),
    }
    report["report_sha256"] = canonical_sha256(report)
    return report


from . import anthropic_anth, claire_grimes, grok_xai, openai_cgpt, spacex_spx  # noqa: E402
from .anthropic_anth import (  # noqa: E402
    ArtifactSeal,
    FeatureAtlasHUD,
    FiltrationAnchor,
    MCPChiasmSandbox,
    McpChiasmSandbox,
    PolicyAudit,
    PolicyAuditV1,
    evaluate_mcp_call,
)
from .claire_grimes import (  # noqa: E402
    CymaticBraille,
    CymaticBrailleV1,
    ElfProvenance,
    ElfProvenanceV1,
    LoreCoCreateGate,
    LoreVaultDAG,
    StageChiasmSync,
)
from .grok_xai import (  # noqa: E402
    ChiasmDigest,
    ClaimLedger,
    PixelHistogramAudit,
    SandboxedVerifyLoop,
    SocialVsPrimaryGate,
    SpectralDeEcho,
    TimeDecayIndex,
    evaluate_claim_source,
)
from .openai_cgpt import (  # noqa: E402
    AdaptiveStemGate,
    BrailleTranscript,
    CanvasProofDAG,
    CanvasProofV1,
    EdgeRedactionGate,
    ExecLock,
    ScopedMemoryLease,
    SessionNode,
    TruthCalibration,
    TruthCalibrationV1,
    redact_payload,
    scrub_text,
)
from .spacex_spx import (  # noqa: E402
    BrailleTrajectory,
    ConjunctionLedger,
    CountdownChiasm,
    CountdownChiasmV1,
    CryoFiltrationWatch,
    FlightFrameSeal,
    OrbitalHandoverBuffer,
    evaluate_countdown,
)

DOSSIER_MODULES: dict[str, Any] = {
    "chatgpt": openai_cgpt,
    "openai": openai_cgpt,
    "anthropic": anthropic_anth,
    "grok": grok_xai,
    "xai": grok_xai,
    "spacex": spacex_spx,
    "claire-grimes": claire_grimes,
    "claire": claire_grimes,
    "grimes": claire_grimes,
}

CLAIRE_GRIMES_ALIASES: dict[str, str] = {
    "CLAIRE-01": "GRIMES-01",
    "CLAIRE-02": "GRIMES-02",
    "CLAIRE-03": "GRIMES-03",
    "CLAIRE-04": "GRIMES-04",
    "CLAIRE-05": "GRIMES-05",
    "GRIMES-01": "CLAIRE-01",
    "GRIMES-02": "CLAIRE-02",
    "GRIMES-03": "CLAIRE-03",
    "GRIMES-04": "CLAIRE-04",
    "GRIMES-05": "CLAIRE-05",
}


def _build_registry() -> dict[str, dict[str, Any]]:
    registry: dict[str, dict[str, Any]] = {}
    for mod in (openai_cgpt, anthropic_anth, grok_xai, spacex_spx):
        for item in mod.IMPROVEMENTS:
            registry[str(item["id"])] = {**copy.deepcopy(item), **epistemic_flags()}
    for num in range(1, 6):
        canonical = claire_grimes.resolve_improvement_id(f"CLAIRE-0{num}")
        registry[f"CLAIRE-0{num}"] = copy.deepcopy(canonical)
        registry[f"GRIMES-0{num}"] = copy.deepcopy(canonical)
    return registry


DOSSIER_REGISTRY: dict[str, dict[str, Any]] = _build_registry()


def list_dossiers() -> list[dict[str, Any]]:
    """Return summary metadata for all 5 Fieldglass R2 dossiers."""
    out: list[dict[str, Any]] = []
    for mod in (openai_cgpt, anthropic_anth, grok_xai, spacex_spx, claire_grimes):
        out.append(
            {
                "slug": mod.DOSSIER_SLUG,
                "display_name": mod.DISPLAY_NAME,
                "accent_hex": mod.ACCENT_HEX,
                "category": mod.CATEGORY,
                "improvement_ids": [str(item["id"]) for item in mod.IMPROVEMENTS],
                **epistemic_flags(),
            }
        )
    return out


def get_dossier(slug: str) -> Any:
    """Resolve a dossier module by canonical slug or alias."""
    if not isinstance(slug, str) or not slug.strip():
        raise ValueError("dossier slug must be a non-empty string")
    key = slug.strip().lower()
    if key not in DOSSIER_MODULES:
        raise KeyError(f"Unknown dossier slug: {slug!r}")
    return DOSSIER_MODULES[key]


def resolve_dossier_item(item_id: str) -> dict[str, Any]:
    """Resolve any of the 25 dossier improvement IDs (including CLAIRE-01..05 / GRIMES-01..05 aliases)."""
    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError("improvement ID must be a non-empty string")
    key = item_id.strip().upper()
    if key not in DOSSIER_REGISTRY:
        raise KeyError(f"Unknown dossier item ID: {item_id!r}")
    return copy.deepcopy(DOSSIER_REGISTRY[key])


resolve_improvement_id = resolve_dossier_item


def run_all_dossiers() -> dict[str, Any]:
    """Execute offline verification demos for all 5 Fieldglass R2 dossiers."""
    subjects = {
        "chatgpt": openai_cgpt.run_demo(),
        "anthropic": anthropic_anth.run_demo(),
        "grok": grok_xai.run_demo(),
        "spacex": spacex_spx.run_demo(),
        "claire-grimes": claire_grimes.run_demo(),
    }
    report: dict[str, Any] = {
        "contract": DOSSIER_CONTRACT,
        "schema_version": FIELDGLASS_DOSSIER_CONTRACT,
        "subject_count": len(subjects),
        "total_improvements": 25,
        "subjects": subjects,
        "clinical_use": False,
        **epistemic_flags(),
    }
    report["report_sha256"] = canonical_sha256(report)
    return report


run_demo = run_all_dossiers

__all__ = [
    "CHIASM_TAU",
    "CLAIRE_GRIMES_ALIASES",
    "DOSSIER_CONTRACT",
    "DOSSIER_MODULES",
    "DOSSIER_REGISTRY",
    "EPISODE_COUNT",
    "FIELDGLASS_DOSSIER_CONTRACT",
    "INVARIANT_TAU",
    "NEXUS_EPISODE",
    "AdaptiveStemGate",
    "ArtifactSeal",
    "BrailleTrajectory",
    "BrailleTranscript",
    "CanvasProofDAG",
    "CanvasProofV1",
    "ChiasmDigest",
    "ClaimLedger",
    "ConjunctionLedger",
    "CountdownChiasm",
    "CountdownChiasmV1",
    "CryoFiltrationWatch",
    "CymaticBraille",
    "CymaticBrailleV1",
    "EdgeRedactionGate",
    "ElfProvenance",
    "ElfProvenanceV1",
    "ExecLock",
    "FeatureAtlasHUD",
    "FiltrationAnchor",
    "FlightFrameSeal",
    "LoreCoCreateGate",
    "LoreVaultDAG",
    "MCPChiasmSandbox",
    "McpChiasmSandbox",
    "OrbitalHandoverBuffer",
    "PixelHistogramAudit",
    "PolicyAudit",
    "PolicyAuditV1",
    "SandboxedVerifyLoop",
    "ScopedMemoryLease",
    "SessionNode",
    "SocialVsPrimaryGate",
    "SpectralDeEcho",
    "StageChiasmSync",
    "TimeDecayIndex",
    "TruthCalibration",
    "TruthCalibrationV1",
    "anthropic_anth",
    "build_dossier_report",
    "claire_grimes",
    "compute_24_episode_telemetry",
    "epistemic_flags",
    "evaluate_claim_source",
    "evaluate_countdown",
    "evaluate_mcp_call",
    "get_dossier",
    "grok_xai",
    "list_dossiers",
    "openai_cgpt",
    "redact_payload",
    "resolve_dossier_item",
    "resolve_improvement_id",
    "run_all_dossiers",
    "run_demo",
    "scrub_text",
    "spacex_spx",
]
