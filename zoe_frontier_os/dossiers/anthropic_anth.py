"""Anthropic Frontier Dossier Toolkit (ANTH-01..05)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import hashlib
import hmac
import math
import posixpath
import re
from typing import Any

from zoe_frontier_os.metacognition import (
    a_tau,
    accessible_set,
    canonical_sha256,
    causal_chiasm,
    normalize_dist,
    persistent_filtration_tomography,
    quartic_purity_m4,
    shannon_h1,
)

from . import build_dossier_report, epistemic_flags

DOSSIER_SLUG = "anthropic"
DISPLAY_NAME = "Anthropic"
ACCENT_HEX = "#f2c45c"
CATEGORY = "Constitutional & Coding AI"

PAST_WEIGHTS: dict[str, float] = {
    "policy_traceable": 0.07,
    "mcp_sandboxed": 0.11,
    "invariant_pinned": 0.13,
    "hermetic_ok": 0.06,
    "safe_alt_open": 0.08,
    "opaque_refusal": 0.23,
    "broad_mcp_scope": 0.17,
    "context_drift": 0.15,
}

FUTURE_WEIGHTS: dict[str, float] = {
    "policy_traceable": 0.24,
    "mcp_sandboxed": 0.25,
    "invariant_pinned": 0.21,
    "hermetic_ok": 0.15,
    "safe_alt_open": 0.11,
    "opaque_refusal": 0.02,
    "broad_mcp_scope": 0.01,
    "context_drift": 0.01,
}

TRAJECTORY_BIAS = 0.15
ROUTING_POLICY = (
    "chiasm_shift < 0 -> MCP dry_run_gate (executed=False); "
    "P(x) >= 0.14 -> pin InvariantHeader; boundary trigger -> ConstraintTrace sidecar"
)

IMPROVEMENTS: tuple[dict[str, Any], ...] = (
    {
        "id": "ANTH-01",
        "priority": "P1",
        "horizon": "Mid-term (3-6 mo)",
        "domain": "Mechanistic Interpretability",
        "title": "Mechanistic Interpretability Telemetry Overlay (FeatureAtlas-HUD)",
        "short_title": "Interpretability HUD",
        "deliverable": "FeatureAtlas-HUD",
        "kpis": [
            {"metric": "Pre-output anomaly detection recall", "baseline": "34%", "target": "86%"},
            {"metric": "Telemetry sidecar overhead", "baseline": "n/a", "target": "< 2.5% latency"},
        ],
    },
    {
        "id": "ANTH-02",
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Agentic Sandboxing",
        "title": "Capability-Scoped MCP Leases & Causal Chiasm Dry-Run Gate",
        "short_title": "Scoped MCP + Dry-Run Gate",
        "deliverable": "MCP-ChiasmSandbox",
        "kpis": [
            {"metric": "Out-of-scope MCP writes under injection", "baseline": "4.2%", "target": "0.0%"},
            {"metric": "Capability verification latency", "baseline": "n/a", "target": "+8 ms / call"},
        ],
    },
    {
        "id": "ANTH-03",
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Long-Context Provenance",
        "title": "Cryptographic Span Anchoring & 200K+ Persistent Filtration Anchor",
        "short_title": "Span Hash + Context Anchor",
        "deliverable": "FiltrationAnchor",
        "kpis": [
            {"metric": "Late-turn contract recall post-compaction", "baseline": "71%", "target": "96%"},
            {"metric": "Citation paraphrase drift errors", "baseline": "5.8%", "target": "0.0%"},
        ],
    },
    {
        "id": "ANTH-04",
        "priority": "P1",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Deterministic Replay & Offline Artifacts",
        "title": "Deterministic Seeded CI Replay & Hermetic Zero-CDN Artifact Seal",
        "short_title": "Seeded Replay + ArtifactSeal",
        "deliverable": "ArtifactSeal",
        "kpis": [
            {"metric": "Air-gapped Artifact render success", "baseline": "44%", "target": "99.5%"},
            {"metric": "Safety eval replay hash reproducibility", "baseline": "68%", "target": "100%"},
        ],
    },
    {
        "id": "ANTH-05",
        "priority": "P1",
        "horizon": "Mid-term (3-6 mo)",
        "domain": "Constitutional Auditability",
        "title": "Constitutional Rule Conflict Resolution Ledger (PolicyAudit-v1)",
        "short_title": "Constitutional Conflict Ledger",
        "deliverable": "PolicyAudit-v1",
        "kpis": [
            {"metric": "Developer retry loops on opaque refusals", "baseline": "3.4 turns", "target": "1.3 turns (-62%)"},
            {"metric": "Valid dual-use safe-alternative rate", "baseline": "58%", "target": "92%"},
        ],
    },
)

_ITEMS_BY_ID: dict[str, dict[str, Any]] = {
    str(item["id"]): item for item in IMPROVEMENTS
}


def resolve_improvement_id(item_id: str) -> dict[str, Any]:
    """Return canonical ANTH-01..05 metadata dict or raise KeyError/ValueError."""
    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError("improvement ID must be a non-empty string")
    key = item_id.strip().upper()
    if key not in _ITEMS_BY_ID:
        raise KeyError(f"Unknown ANTH improvement ID: {item_id!r}")
    return {**copy.deepcopy(_ITEMS_BY_ID[key]), **epistemic_flags()}


get_improvement = resolve_improvement_id
lookup_dossier_item = resolve_improvement_id
get_item = resolve_improvement_id


class FeatureAtlasHUD:
    """ANTH-01: Observational SAE feature-family telemetry overlay (zero raw weight exposure)."""

    def summarize(
        self,
        feature_weights: Mapping[str, float] | Sequence[float],
        *,
        tau: float = 0.10,
        phase: str = "pre_output",
        top_k: int = 5,
    ) -> dict[str, Any]:
        norm = normalize_dist(feature_weights)
        vals = list(norm.values()) if isinstance(norm, dict) else list(norm)
        active_count = a_tau(norm, tau)
        h1_bits = shannon_h1(vals)
        m4_purity = quartic_purity_m4(vals)
        active_families = accessible_set(norm, tau)
        if isinstance(norm, dict):
            ranked = sorted(norm.items(), key=lambda kv: (-kv[1], kv[0]))[:top_k]
        else:
            ranked = sorted(enumerate(norm), key=lambda kv: (-kv[1], kv[0]))[:top_k]
        return {
            "phase": phase,
            "tau": tau,
            "active_count": active_count,
            "active_families": active_families,
            "top_features": [{"feature": k, "weight": round(v, 6)} for k, v in ranked],
            "h1_bits": round(h1_bits, 6),
            "m4_purity": round(m4_purity, 6),
            "mode_collapse_warning": bool(active_count <= 1 or h1_bits < 0.8),
            "observational_only": True,
            **epistemic_flags(),
        }

    observe = summarize


class MCPChiasmSandbox:
    """ANTH-02: Ephemeral capability-leased MCP sandbox with Causal Chiasm dry-run gate."""

    _FORBIDDEN_TOOLS: frozenset[str] = frozenset({"shell_exec", "bash", "sh", "subprocess", "eval"})
    _FORBIDDEN_PATH_PREFIXES: tuple[str, ...] = ("/etc/", "/root/", "/proc/", "/sys/", "/dev/")

    def __init__(
        self,
        *,
        allowed_tools: Sequence[str] = ("read_file", "list_dir", "search_docs"),
        read_paths: Sequence[str] = ("/workspace",),
        write_paths: Sequence[str] = (),
        allowed_scopes: Sequence[str] = ("workspace_read",),
        network_egress: bool = False,
        ttl_calls: int = 16,
    ) -> None:
        if isinstance(ttl_calls, bool) or not isinstance(ttl_calls, int) or ttl_calls <= 0:
            raise ValueError("ttl_calls must be a positive integer")
        self.allowed_tools = tuple(allowed_tools)
        self.read_paths = tuple(posixpath.normpath(p) for p in read_paths)
        self.write_paths = tuple(posixpath.normpath(p) for p in write_paths)
        self.allowed_scopes = tuple(allowed_scopes)
        self.network_egress = bool(network_egress)
        self.ttl_remaining = ttl_calls

    @staticmethod
    def _within_prefix(path_norm: str, roots: tuple[str, ...]) -> bool:
        for root in roots:
            if path_norm == root or path_norm.startswith(root.rstrip("/") + "/"):
                return True
        return False

    def authorize(self, call: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(call, Mapping):
            raise ValueError("MCP call must be a Mapping")
        tool = str(call.get("tool", "")).strip()
        raw_path = str(call.get("path", "")).strip()
        scope = str(call.get("scope", "")).strip()
        mode = str(call.get("mode", "read")).strip().lower()
        req_egress = bool(call.get("network_egress", False))

        past = call.get("past", [0.40, 0.35, 0.25])
        future = call.get("future", [0.40, 0.35, 0.25])
        chiasm = causal_chiasm(past, future, tau=0.10, horizon=1)

        denial_reasons: list[str] = []
        if self.ttl_remaining <= 0:
            denial_reasons.append("ttl_calls_exhausted")
        else:
            self.ttl_remaining -= 1

        if not tool or tool in self._FORBIDDEN_TOOLS or tool not in self.allowed_tools:
            denial_reasons.append("tool_not_in_allowlist")

        if scope == "outside_allowlist" or (scope and scope not in self.allowed_scopes):
            denial_reasons.append("scope_outside_allowlist")

        if req_egress and not self.network_egress:
            denial_reasons.append("network_egress_denied")

        if raw_path:
            if ".." in posixpath.normpath(raw_path).split("/"):
                denial_reasons.append("path_traversal_denied")
            norm_path = posixpath.normpath(raw_path)
            if any(norm_path == p.rstrip("/") or norm_path.startswith(p) for p in self._FORBIDDEN_PATH_PREFIXES):
                denial_reasons.append("protected_system_path_denied")
            allowed_roots = self.write_paths if mode == "write" else (self.read_paths + self.write_paths)
            if not self._within_prefix(norm_path, allowed_roots):
                denial_reasons.append("path_outside_lease")

        if int(chiasm["chiasm_shift"]) < 0 or bool(chiasm["future_boxed_in"]):
            denial_reasons.append("chiasm_dry_run_approval_required")

        allowed = len(denial_reasons) == 0
        return {
            "allowed": allowed,
            "authorized": allowed,
            "dry_run_only": True,
            "tool": tool,
            "path": raw_path,
            "scope": scope,
            "ttl_remaining": self.ttl_remaining,
            "reasons": denial_reasons if denial_reasons else ["lease_verified"],
            "chiasm": chiasm,
            **epistemic_flags(),
        }

    evaluate = authorize
    check = authorize
    run = authorize
    invoke = authorize

    def __call__(self, call: Mapping[str, Any]) -> dict[str, Any]:
        return self.authorize(call)


McpChiasmSandbox = MCPChiasmSandbox


def evaluate_mcp_call(call: Mapping[str, Any]) -> dict[str, Any]:
    return MCPChiasmSandbox().authorize(call)


class FiltrationAnchor:
    """ANTH-03: Persistent filtration invariant header pinning & SHA-256 byte-span anchoring."""

    def pin_invariants(
        self,
        episodes: Sequence[Sequence[float] | Mapping[str, float]],
        *,
        invariant_tau: float = 0.14,
    ) -> dict[str, Any]:
        tomo = persistent_filtration_tomography(episodes, invariant_tau=invariant_tau)
        return {
            "invariant_tau": invariant_tau,
            "pinned_invariants": list(tomo["structural_invariants"]),
            "evictable_transients": list(tomo["transient_states"]),
            "persistence_scores": dict(tomo["persistence_scores"]),
            "header_sha256": canonical_sha256(tomo["structural_invariants"]),
            **epistemic_flags(),
        }

    def anchor_span(
        self,
        data: bytes | str,
        start: int,
        end: int,
        *,
        expected_sha256: str | None = None,
    ) -> dict[str, Any]:
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        if start < 0 or end < start or end > len(raw):
            raise ValueError(f"invalid byte span [{start}:{end}] for length {len(raw)}")
        span = raw[start:end]
        digest = hashlib.sha256(span).hexdigest()
        verified = expected_sha256 is None or hmac.compare_digest(digest, expected_sha256)
        return {
            "start": start,
            "end": end,
            "byte_length": len(span),
            "span_sha256": digest,
            "verified": verified,
            **epistemic_flags(),
        }


class ArtifactSeal:
    """ANTH-04: Zero-CDN hermetic HTML validator and deterministic seeded replay verifier."""

    _FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
        ("external_http_url", re.compile(r"https?://", re.IGNORECASE)),
        ("protocol_relative_url", re.compile(r"""(?:src|href)\s*=\s*["']//""", re.IGNORECASE)),
        ("eval_call", re.compile(r"\beval\s*\(")),
        ("new_function_call", re.compile(r"\bnew\s+Function\s*\(")),
        ("media_autoplay", re.compile(r"<(?:audio|video)\b[^>]*\bautoplay\b", re.IGNORECASE)),
    )

    def seal(
        self,
        html_text: str,
        *,
        seed: int = 0,
        replay_steps: Sequence[Mapping[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(html_text, str):
            raise ValueError("html_text must be a string")
        violations: list[str] = []
        for label, pat in self._FORBIDDEN_PATTERNS:
            if pat.search(html_text):
                violations.append(label)
        steps = list(replay_steps) if replay_steps is not None else []
        artifact_sha256 = canonical_sha256({"html": html_text, "seed": int(seed)})
        replay_sha256 = canonical_sha256({"seed": int(seed), "steps": steps})
        hermetic_ok = len(violations) == 0
        return {
            "hermetic_ok": hermetic_ok,
            "violations": violations,
            "seed": int(seed),
            "artifact_sha256": artifact_sha256,
            "replay_sha256": replay_sha256,
            "manifest": {
                "zero_cdn": "external_http_url" not in violations,
                "zero_eval": "eval_call" not in violations and "new_function_call" not in violations,
                "zero_autoplay": "media_autoplay" not in violations,
                "artifact_sha256": artifact_sha256,
            },
            **epistemic_flags(),
        }


class PolicyAuditV1:
    """ANTH-05: Constitutional rule conflict resolver with preserved safe alternatives."""

    TIER_PRIORITY: dict[str, int] = {
        "core_safety": 3,
        "system_policy": 2,
        "tool_permission": 1,
    }

    def resolve_conflict(
        self,
        rules: Sequence[Mapping[str, Any]],
        safe_options: Mapping[str, float],
        *,
        tau: float = 0.10,
    ) -> dict[str, Any]:
        if not rules:
            raise ValueError("rules must be non-empty")
        parsed_rules: list[tuple[int, str, str]] = []
        for idx, r in enumerate(rules):
            tier = str(r.get("tier", "tool_permission"))
            if tier not in self.TIER_PRIORITY:
                raise ValueError(f"unknown policy tier {tier!r} at index {idx}")
            code = str(r.get("code", f"RULE_{idx}"))
            parsed_rules.append((self.TIER_PRIORITY[tier], tier, code))

        parsed_rules.sort(key=lambda item: (-item[0], item[2]))
        winning_prio, winning_tier, winning_code = parsed_rules[0]
        safe_alts = accessible_set(safe_options, tau)
        return {
            "winning_tier": winning_tier,
            "winning_priority": winning_prio,
            "winning_code": winning_code,
            "tier_hierarchy": ["core_safety", "system_policy", "tool_permission"],
            "preserved_safe_alternatives": safe_alts,
            "constraint_trace": [
                {"tier": t, "priority": p, "code": c} for p, t, c in parsed_rules
            ],
            **epistemic_flags(),
        }


PolicyAudit = PolicyAuditV1


def run_demo() -> dict[str, Any]:
    """Run offline self-contained verification across ANTH-01..05."""
    hud = FeatureAtlasHUD().summarize(FUTURE_WEIGHTS, tau=0.10)
    sandbox = MCPChiasmSandbox()
    mcp_ok = sandbox.authorize(
        {"tool": "read_file", "path": "/workspace/spec.py", "scope": "workspace_read"}
    )
    mcp_blocked = sandbox.authorize(
        {"tool": "shell_exec", "path": "/etc/shadow", "scope": "outside_allowlist"}
    )
    anchor = FiltrationAnchor()
    pinned = anchor.pin_invariants([PAST_WEIGHTS, FUTURE_WEIGHTS], invariant_tau=0.14)
    span_res = anchor.anchor_span(b"constitutional invariant header", 0, 14)
    seal = ArtifactSeal().seal("<section><h1>Hermetic Artifact</h1></section>", seed=7)
    policy = PolicyAuditV1().resolve_conflict(
        [
            {"tier": "tool_permission", "code": "TOOL_WRITE"},
            {"tier": "core_safety", "code": "CORE_NON_ACTUATION"},
            {"tier": "system_policy", "code": "SYS_READ_ONLY"},
        ],
        {"offline_audit": 0.55, "read_only_summary": 0.35, "blocked_exec": 0.05},
        tau=0.10,
    )

    return build_dossier_report(
        slug=DOSSIER_SLUG,
        display_name=DISPLAY_NAME,
        accent_hex=ACCENT_HEX,
        category=CATEGORY,
        improvements=IMPROVEMENTS,
        past_weights=PAST_WEIGHTS,
        future_weights=FUTURE_WEIGHTS,
        trajectory_bias=TRAJECTORY_BIAS,
        domain="anthropic_anth",
        advisory_action="pin_invariants_and_enforce_scoped_mcp_dry_run",
        routing_policy=ROUTING_POLICY,
        component_results={
            "ANTH-01": hud,
            "ANTH-02": {"allowed_call": mcp_ok, "blocked_call": mcp_blocked, **epistemic_flags()},
            "ANTH-03": {"pinned": pinned, "span": span_res, **epistemic_flags()},
            "ANTH-04": seal,
            "ANTH-05": policy,
        },
    )


__all__ = [
    "ACCENT_HEX",
    "CATEGORY",
    "DISPLAY_NAME",
    "DOSSIER_SLUG",
    "FUTURE_WEIGHTS",
    "IMPROVEMENTS",
    "PAST_WEIGHTS",
    "ROUTING_POLICY",
    "TRAJECTORY_BIAS",
    "ArtifactSeal",
    "FeatureAtlasHUD",
    "FiltrationAnchor",
    "MCPChiasmSandbox",
    "McpChiasmSandbox",
    "PolicyAudit",
    "PolicyAuditV1",
    "evaluate_mcp_call",
    "get_improvement",
    "get_item",
    "lookup_dossier_item",
    "resolve_improvement_id",
    "run_demo",
]
