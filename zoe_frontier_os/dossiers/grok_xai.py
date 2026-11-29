"""Grok / xAI Frontier Dossier Toolkit (GROK-01..05)."""

from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
import copy
import math
import operator
import re
from typing import Any

from zoe_frontier_os.metacognition import (
    a_tau,
    bayer_4x4_braille_plate,
    canonical_sha256,
    causal_chiasm,
    normalize_dist,
    renyi_h2,
)

from . import build_dossier_report, epistemic_flags

DOSSIER_SLUG = "grok"
DISPLAY_NAME = "Grok"
ACCENT_HEX = "#f46a7e"
CATEGORY = "Real-Time & Social"

PAST_WEIGHTS: dict[str, float] = {
    "primary_grounded": 0.09,
    "de_echo_cluster": 0.07,
    "fresh_decayed": 0.12,
    "split_badge_ok": 0.04,
    "code_verified": 0.05,
    "viral_rumor_mix": 0.26,
    "bot_amplified": 0.20,
    "stale_quote_bias": 0.17,
}

FUTURE_WEIGHTS: dict[str, float] = {
    "primary_grounded": 0.27,
    "de_echo_cluster": 0.21,
    "fresh_decayed": 0.19,
    "split_badge_ok": 0.15,
    "code_verified": 0.13,
    "viral_rumor_mix": 0.02,
    "bot_amplified": 0.02,
    "stale_quote_bias": 0.01,
}

TRAJECTORY_BIAS = -0.10
ROUTING_POLICY = (
    "EI(Primary, Social) < 0.25 or cone conflict -> emit ?? Split-View Badge; "
    "code/math claim -> SandboxedVerifyLoop prior to emit"
)

IMPROVEMENTS: tuple[dict[str, Any], ...] = (
    {
        "id": "GROK-01",
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Temporal Primary Grounding",
        "title": "Dual-Cone Primary-Source Splitter & Domain Time-Decay Index",
        "short_title": "Dual-Cone + Time Decay",
        "deliverable": "SocialVsPrimaryGate + TimeDecayIndex",
        "kpis": [
            {"metric": "Breaking-query viral rumor conflation", "baseline": "19.2%", "target": "3.8%"},
            {"metric": "Stale incident/CVE status errors", "baseline": "23.5%", "target": "6.1% (-74%)"},
        ],
    },
    {
        "id": "GROK-02",
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Multimodal Frame & Chart Audit",
        "title": "Pixel-Level Multimodal Chart & Frame Integrity Audit",
        "short_title": "Multimodal Chart Audit",
        "deliverable": "PixelHistogramAudit",
        "kpis": [
            {"metric": "Misread truncated-axis chart rate", "baseline": "27.0%", "target": "<= 4.5%"},
            {"metric": "Pre-summary audit latency", "baseline": "n/a", "target": "+22 ms / image"},
        ],
    },
    {
        "id": "GROK-03",
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Anti-Echo & Bot Damping",
        "title": "Spectral Bot-Amplification & Echo-Cluster Deduplication",
        "short_title": "Spectral Bot De-Echo",
        "deliverable": "SpectralDeEcho",
        "kpis": [
            {"metric": "Precision@10 under bot-echo bursts", "baseline": "54%", "target": "76% (+41% rel.)"},
            {"metric": "Echo-cluster collapse accuracy", "baseline": "n/a", "target": ">= 91%"},
        ],
    },
    {
        "id": "GROK-04",
        "priority": "P1",
        "horizon": "Mid-term (3-6 mo)",
        "domain": "Closed-Loop Verification",
        "title": "Closed-Loop Sandboxed Code & Numerical Verification Harness",
        "short_title": "Sandboxed Verify Loop",
        "deliverable": "SandboxedVerifyLoop",
        "kpis": [
            {"metric": "Executable snippet first-run pass rate", "baseline": "74%", "target": "96%"},
            {"metric": "Unit/dimensional calculation errors", "baseline": "8.9%", "target": "< 1.0%"},
        ],
    },
    {
        "id": "GROK-05",
        "priority": "P1",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Open-Audit Telemetry & Accessibility",
        "title": "Separated ClaimLedger, Open-Audit Receipts & 2x4 Braille Timeline",
        "short_title": "ClaimLedger + Braille",
        "deliverable": "ClaimLedger + ChiasmDigest",
        "kpis": [
            {"metric": "Factual auditability & ARIA clarity", "baseline": "52%", "target": "91%"},
            {"metric": "Sidecar footprint per digest", "baseline": "n/a", "target": "+240 B ledger"},
        ],
    },
)

_ITEMS_BY_ID: dict[str, dict[str, Any]] = {
    str(item["id"]): item for item in IMPROVEMENTS
}


def resolve_improvement_id(item_id: str) -> dict[str, Any]:
    """Return canonical GROK-01..05 metadata dict or raise KeyError/ValueError."""
    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError("improvement ID must be a non-empty string")
    key = item_id.strip().upper()
    if key not in _ITEMS_BY_ID:
        raise KeyError(f"Unknown GROK improvement ID: {item_id!r}")
    return {**copy.deepcopy(_ITEMS_BY_ID[key]), **epistemic_flags()}


get_improvement = resolve_improvement_id
lookup_dossier_item = resolve_improvement_id
get_item = resolve_improvement_id


class TimeDecayIndex:
    """GROK-01: Domain-calibrated exponential freshness decay and supersession tagger."""

    DOMAIN_LAMBDAS: dict[str, float] = {
        "cve": 0.04,
        "incident": 0.06,
        "breaking": 0.08,
        "evergreen": 0.0,
    }

    def score(
        self,
        age_hours: float,
        domain: str = "breaking",
        *,
        superseded_by: str | None = None,
    ) -> dict[str, Any]:
        if isinstance(age_hours, bool) or not isinstance(age_hours, (int, float)):
            raise ValueError("age_hours must be a finite non-negative number")
        age = float(age_hours)
        if not math.isfinite(age) or age < 0.0:
            raise ValueError("age_hours must be finite and >= 0")
        dom = str(domain).strip().lower()
        lam = self.DOMAIN_LAMBDAS.get(dom, 0.05)
        freshness = math.exp(-lam * age)
        superseded_tag = f"SUPERSEDED_BY_{superseded_by}" if superseded_by else None
        return {
            "domain": dom,
            "age_hours": age,
            "lambda_domain": lam,
            "freshness_weight": round(freshness, 6),
            "superseded_tag": superseded_tag,
            **epistemic_flags(),
        }


class SocialVsPrimaryGate:
    """GROK-01: Dual-cone splitter separating primary evidence from social pulse with ?? badge."""

    def __init__(self, *, ei_threshold: float = 0.25) -> None:
        self.ei_threshold = float(ei_threshold)
        self.decay_index = TimeDecayIndex()

    def evaluate(
        self,
        payload: Mapping[str, Any] | None = None,
        *,
        past: Sequence[float] | Mapping[str, float] | None = None,
        future: Sequence[float] | Mapping[str, float] | None = None,
        tau: float = 0.10,
    ) -> dict[str, Any]:
        data: Mapping[str, Any] = payload if isinstance(payload, Mapping) else {}
        p_dist = past if past is not None else data.get("past", [0.40, 0.30, 0.20, 0.10])
        f_dist = future if future is not None else data.get("future", [0.40, 0.30, 0.20, 0.10])
        chiasm = causal_chiasm(p_dist, f_dist, tau=tau, horizon=1)

        source_type = str(data.get("source_type", "primary_advisory")).strip().lower()
        primary_corr = bool(data.get("primary_corroboration", source_type != "social_rumor"))
        age_hours = float(data.get("age_hours", 0.0))
        domain = str(data.get("domain", "breaking"))
        decay = self.decay_index.score(age_hours, domain)

        raw_ei = data.get("effective_information_bits", data.get("ei"))
        if raw_ei is not None:
            effective_ei = float(raw_ei)
            if not math.isfinite(effective_ei) or effective_ei < 0.0:
                raise ValueError("effective_information_bits must be finite and >= 0")
        else:
            effective_ei = float(chiasm["effective_information_bits"] or 0.0)

        low_ei = (effective_ei < self.ei_threshold) or bool(chiasm["future_boxed_in"])
        uncorroborated_social = (source_type == "social_rumor") or (not primary_corr)
        caution = low_ei or uncorroborated_social
        badge = "??" if caution else "^_^"

        return {
            "badge": badge,
            "split_view_badge": badge,
            "caution": caution,
            "low_ei": low_ei,
            "effective_information_bits": round(effective_ei, 6),
            "source_type": source_type,
            "primary_corroboration": primary_corr,
            "cone": "SocialPulseCone" if uncorroborated_social else "PrimaryEvidenceCone",
            "time_decay": decay,
            "chiasm": chiasm,
            **epistemic_flags(),
        }

    score = evaluate
    check = evaluate
    assess = evaluate

    def __call__(
        self,
        payload: Mapping[str, Any] | None = None,
        *,
        past: Sequence[float] | Mapping[str, float] | None = None,
        future: Sequence[float] | Mapping[str, float] | None = None,
        tau: float = 0.10,
    ) -> dict[str, Any]:
        return self.evaluate(payload, past=past, future=future, tau=tau)


def evaluate_claim_source(
    payload: Mapping[str, Any] | None = None,
    *,
    past: Sequence[float] | Mapping[str, float] | None = None,
    future: Sequence[float] | Mapping[str, float] | None = None,
) -> dict[str, Any]:
    return SocialVsPrimaryGate().evaluate(payload, past=past, future=future)


class PixelHistogramAudit:
    """GROK-02: 256-bin luminance A_tau(p) and axis-tick truncation integrity check."""

    def audit_histogram(
        self,
        bins: Sequence[float],
        axis_ticks: Sequence[float] | None = None,
        *,
        tau: float = 0.004,
    ) -> dict[str, Any]:
        norm_bins = normalize_dist(bins)
        lum_vol = a_tau(norm_bins, tau)
        warnings: list[str] = []
        truncated_axis = False
        scale_status = "verified_linear_scale"

        if axis_ticks is None or len(axis_ticks) < 2:
            scale_status = "unverified_scale"
            warnings.append("unverified_scale_missing_ticks")
        else:
            ticks = [float(t) for t in axis_ticks]
            if any(not math.isfinite(t) for t in ticks):
                raise ValueError("axis_ticks must contain only finite numbers")
            diffs = [ticks[i + 1] - ticks[i] for i in range(len(ticks) - 1)]
            if any(d <= 0.0 for d in diffs):
                scale_status = "unverified_scale"
                warnings.append("non_monotonic_axis_ticks")
            else:
                mean_step = sum(diffs) / float(len(diffs))
                if any(abs(d - mean_step) > max(1e-6, 0.15 * mean_step) for d in diffs):
                    scale_status = "unverified_scale"
                    warnings.append("non_uniform_tick_intervals")
            if ticks[0] > 0.0:
                truncated_axis = True
                warnings.append("truncated_zero_origin")

        return {
            "bin_count": len(norm_bins),
            "luminance_a_tau": lum_vol,
            "truncated_axis": truncated_axis,
            "scale_status": scale_status,
            "warnings": warnings,
            **epistemic_flags(),
        }


class SpectralDeEcho:
    """GROK-03: Shingle Jaccard deduplication and Renyi H2 collision entropy."""

    _TOKEN_RE = re.compile(r"[a-z0-9]+")

    @classmethod
    def _tokens(cls, text: str) -> list[str]:
        return cls._TOKEN_RE.findall(text.lower())

    @classmethod
    def _shingles(cls, tokens: Sequence[str]) -> set[str]:
        if len(tokens) < 2:
            return set(tokens)
        return {f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)}

    def deduplicate(
        self,
        posts: Sequence[Mapping[str, Any]],
        *,
        similarity_threshold: float = 0.65,
        novel_token_threshold: float = 0.35,
    ) -> dict[str, Any]:
        if not posts:
            raise ValueError("posts must be non-empty")

        clusters: list[dict[str, Any]] = []
        for idx, post in enumerate(posts):
            text = str(post.get("text", ""))
            author = str(post.get("author", f"author_{idx}"))
            toks = self._tokens(text)
            tok_set = set(toks)
            shingles = self._shingles(toks)

            matched_cluster: dict[str, Any] | None = None
            for cl in clusters:
                rep_shingles: set[str] = cl["rep_shingles"]
                rep_tokens: set[str] = cl["rep_tokens"]
                union_s = shingles | rep_shingles
                jaccard = (len(shingles & rep_shingles) / float(len(union_s))) if union_s else 1.0
                novel_ratio = (
                    len(tok_set - rep_tokens) / float(max(1, len(tok_set)))
                )
                if jaccard >= similarity_threshold and novel_ratio <= novel_token_threshold:
                    matched_cluster = cl
                    break

            if matched_cluster is None:
                clusters.append(
                    {
                        "canonical_text": text,
                        "authors": [author],
                        "count": 1,
                        "rep_shingles": shingles,
                        "rep_tokens": tok_set,
                    }
                )
            else:
                matched_cluster["authors"].append(author)
                matched_cluster["count"] += 1

        cluster_weights = normalize_dist([float(cl["count"]) for cl in clusters])
        h2_bits = renyi_h2(cluster_weights)
        raw_count = len(posts)
        unique_count = len(clusters)
        echo_ratio = round(1.0 - (unique_count / float(raw_count)), 6)

        return {
            "raw_post_count": raw_count,
            "unique_cluster_count": unique_count,
            "echo_ratio": echo_ratio,
            "h2_bits": round(h2_bits, 6),
            "clusters": [
                {
                    "canonical_text": cl["canonical_text"],
                    "member_count": cl["count"],
                    "unique_authors": len(set(cl["authors"])),
                }
                for cl in clusters
            ],
            **epistemic_flags(),
        }


class SandboxedVerifyLoop:
    """GROK-04: Read-only AST parser & deterministic arithmetic verifier (zero exec/eval)."""

    _UNSAFE_CALLS: frozenset[str] = frozenset(
        {"exec", "eval", "__import__", "compile", "open", "getattr", "setattr", "delattr"}
    )
    _BIN_OPS: dict[type[ast.operator], Any] = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
    }
    _UNARY_OPS: dict[type[ast.unaryop], Any] = {
        ast.UAdd: operator.pos,
        ast.USub: operator.neg,
    }

    def _eval_ast_expr(self, node: ast.AST, env: Mapping[str, float]) -> float:
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ValueError("only finite numeric literals are supported")
            val = float(node.value)
            if not math.isfinite(val):
                raise ValueError("non-finite numeric constant")
            return val
        if isinstance(node, ast.Name):
            if node.id not in env:
                raise ValueError(f"unbound identifier {node.id!r}")
            return float(env[node.id])
        if isinstance(node, ast.UnaryOp) and type(node.op) in self._UNARY_OPS:
            return float(self._UNARY_OPS[type(node.op)](self._eval_ast_expr(node.operand, env)))
        if isinstance(node, ast.BinOp) and type(node.op) in self._BIN_OPS:
            left = self._eval_ast_expr(node.left, env)
            right = self._eval_ast_expr(node.right, env)
            if isinstance(node.op, ast.Pow) and abs(right) > 100.0:
                raise ValueError("exponent magnitude exceeds bounded limit")
            res = float(self._BIN_OPS[type(node.op)](left, right))
            if not math.isfinite(res):
                raise ValueError("expression evaluated to non-finite number")
            return res
        raise ValueError(f"unsupported AST construct {type(node).__name__}")

    def verify_snippet(
        self,
        code_text: str,
        checks: Sequence[Mapping[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(code_text, str) or not code_text.strip():
            raise ValueError("code_text must be a non-empty string")
        try:
            tree = ast.parse(code_text)
        except SyntaxError as exc:
            return {
                "syntax_valid": False,
                "status": "syntax_error",
                "error": f"{exc.msg} (line {exc.lineno})",
                "bindings": {},
                "checks_passed": False,
                **epistemic_flags(),
            }

        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                return {
                    "syntax_valid": True,
                    "status": "unexecuted_draft",
                    "error": "imports disallowed in verification loop",
                    "bindings": {},
                    "checks_passed": False,
                    **epistemic_flags(),
                }
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in self._UNSAFE_CALLS:
                    return {
                        "syntax_valid": True,
                        "status": "rejected_unsafe_call",
                        "error": f"unsafe call {node.func.id!r} rejected",
                        "bindings": {},
                        "checks_passed": False,
                        **epistemic_flags(),
                    }

        env: dict[str, float] = {}
        status = "verified_numeric"
        error: str | None = None
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                try:
                    env[stmt.targets[0].id] = self._eval_ast_expr(stmt.value, env)
                except (ValueError, ZeroDivisionError) as exc:
                    status = "unexecuted_draft"
                    error = str(exc)
                    break
            else:
                status = "unexecuted_draft"
                error = f"non-arithmetic statement {type(stmt).__name__}"
                break

        check_results: list[dict[str, Any]] = []
        checks_passed = status == "verified_numeric"
        if checks is not None:
            for chk in checks:
                var = str(chk.get("var", ""))
                expected = float(chk["expected"])
                tol = float(chk.get("tol", 1e-6))
                actual = env.get(var)
                ok = actual is not None and abs(actual - expected) <= tol
                if not ok:
                    checks_passed = False
                check_results.append(
                    {"var": var, "expected": expected, "actual": actual, "passed": ok}
                )

        return {
            "syntax_valid": True,
            "status": status,
            "error": error,
            "bindings": env,
            "checks": check_results,
            "checks_passed": checks_passed,
            **epistemic_flags(),
        }


class ClaimLedger:
    """GROK-05: Separated machine-readable ClaimLedger + 72-col 2x4 Braille timeline."""

    def seal_claims(
        self,
        claims: Sequence[Mapping[str, Any]],
        matrix: Sequence[Sequence[float]] | None = None,
        *,
        cols: int = 72,
    ) -> dict[str, Any]:
        if not claims:
            raise ValueError("claims must be non-empty")
        normalized_claims: list[dict[str, Any]] = []
        primary_count = 0
        for idx, c in enumerate(claims):
            if not isinstance(c, Mapping):
                raise ValueError(f"claim[{idx}] must be a Mapping")
            is_primary = bool(c.get("primary_source", False))
            if is_primary:
                primary_count += 1
            normalized_claims.append(
                {
                    "id": str(c.get("id", f"claim_{idx}")),
                    "proposition": str(c.get("proposition", "")),
                    "primary_source": is_primary,
                    "timestamp": str(c.get("timestamp", "")),
                }
            )
        if matrix is None:
            matrix = [
                [0.2 + 0.6 * ((r + c) % 4 == 0) for c in range(24)]
                for r in range(8)
            ]
        braille_rows = bayer_4x4_braille_plate(matrix, cols=cols)
        ledger_sha256 = canonical_sha256(
            {
                "claims": normalized_claims,
                "primary_source_count": primary_count,
                "braille_rows": braille_rows,
            }
        )
        return {
            "claims": normalized_claims,
            "claim_count": len(normalized_claims),
            "primary_source_count": primary_count,
            "braille_cols": cols,
            "braille_timeline": braille_rows,
            "ledger_sha256": ledger_sha256,
            **epistemic_flags(),
        }


ChiasmDigest = ClaimLedger


def run_demo() -> dict[str, Any]:
    """Run offline self-contained verification across GROK-01..05."""
    gate = SocialVsPrimaryGate()
    cone_caution = gate.evaluate(
        {
            "source_type": "social_rumor",
            "primary_corroboration": False,
            "ei": 0.12,
            "age_hours": 24.0,
            "past": [0.25, 0.25, 0.25, 0.25],
            "future": [0.26, 0.25, 0.25, 0.24],
        }
    )
    hist = PixelHistogramAudit().audit_histogram(
        [1.0 / 256.0] * 256,
        axis_ticks=[20.0, 40.0, 60.0],
    )
    deecho = SpectralDeEcho().deduplicate(
        [
            {"author": "bot1", "text": "breaking alert mirror claim one two"},
            {"author": "bot2", "text": "breaking alert mirror claim one two"},
            {"author": "eng1", "text": "primary telemetry verification log shows nominal pressure curve"},
        ]
    )
    verify_res = SandboxedVerifyLoop().verify_snippet(
        "v_ms = 7800.0\ndistance_km = v_ms * 10.0 / 1000.0\n",
        checks=[{"var": "distance_km", "expected": 78.0}],
    )
    ledger = ClaimLedger().seal_claims(
        [
            {"id": "c1", "proposition": "Primary CVE patch published", "primary_source": True, "timestamp": "T+0"},
            {"id": "c2", "proposition": "Social echo cluster collapsed", "primary_source": False, "timestamp": "T+1"},
        ]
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
        domain="grok_xai",
        advisory_action="separate_primary_vs_social_cones_and_verify_claims",
        routing_policy=ROUTING_POLICY,
        component_results={
            "GROK-01": cone_caution,
            "GROK-02": hist,
            "GROK-03": deecho,
            "GROK-04": verify_res,
            "GROK-05": ledger,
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
    "ChiasmDigest",
    "ClaimLedger",
    "PixelHistogramAudit",
    "SandboxedVerifyLoop",
    "SocialVsPrimaryGate",
    "SpectralDeEcho",
    "TimeDecayIndex",
    "evaluate_claim_source",
    "get_improvement",
    "get_item",
    "lookup_dossier_item",
    "resolve_improvement_id",
    "run_demo",
]
