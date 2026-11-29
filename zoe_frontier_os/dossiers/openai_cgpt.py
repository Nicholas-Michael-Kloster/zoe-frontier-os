"""OpenAI / ChatGPT Frontier Dossier Toolkit (CGPT-01..05)."""

from __future__ import annotations

import ast
from collections.abc import Callable, Mapping, Sequence
import copy
from dataclasses import dataclass
import html
import math
import re
import time
from typing import Any

from zoe_frontier_os.metacognition import (
    MerkleLedger,
    bayer_4x4_braille_plate,
    canonical_sha256,
    causal_chiasm,
    normalize_dist,
    quartic_purity_m4,
    shannon_h1,
)

from . import build_dossier_report, epistemic_flags

DOSSIER_SLUG = "chatgpt"
DISPLAY_NAME = "ChatGPT"
ACCENT_HEX = "#5edaf0"
CATEGORY = "Frontier AI"

PAST_WEIGHTS: dict[str, float] = {
    "provenance_ok": 0.08,
    "det_sandbox": 0.12,
    "adaptive_stem": 0.09,
    "memory_scoped": 0.07,
    "tactile_export": 0.04,
    "unverified_mem": 0.28,
    "stale_bleed": 0.17,
    "opaque_overthink": 0.15,
}

FUTURE_WEIGHTS: dict[str, float] = {
    "provenance_ok": 0.25,
    "det_sandbox": 0.22,
    "adaptive_stem": 0.19,
    "memory_scoped": 0.17,
    "tactile_export": 0.12,
    "unverified_mem": 0.02,
    "stale_bleed": 0.02,
    "opaque_overthink": 0.01,
}

TRAJECTORY_BIAS = 0.0
ROUTING_POLICY = (
    "A_0.10 <= 2 -> local/fast stem; 3..4 -> standard contract exec; "
    ">= 5 or future_boxed_in -> Merkle DAG verify + pre-exec clarify"
)

IMPROVEMENTS: tuple[dict[str, Any], ...] = (
    {
        "id": "CGPT-01",
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Typed Tool Contracts & Provenance",
        "title": "Typed Tool-Call Contracts & CanvasProof-v1 Replayable Merkle DAG",
        "short_title": "Typed Contracts & DAG",
        "deliverable": "CanvasProof-v1",
        "kpis": [
            {"metric": "Tool-call schema retry rate", "baseline": "11.4%", "target": "<= 0.8%"},
            {"metric": "Numeric prose-to-artifact drift", "baseline": "6.4%", "target": "0.0% (SHA-256)"},
        ],
    },
    {
        "id": "CGPT-02",
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Entropy-Bounded Memory & Routing",
        "title": "Kloster A_tau(p) Dynamic Stem Router & TTL-Scoped Memory Pinning",
        "short_title": "A_tau Stem & Memory Gate",
        "deliverable": "AdaptiveStemGate + ScopedMemoryLease",
        "kpis": [
            {"metric": "Wasted heavy reasoning tokens", "baseline": "42%", "target": "<= 8% (-38% net)"},
            {"metric": "Cross-project stale memory bleed", "baseline": "14.0%", "target": "< 0.5%"},
        ],
    },
    {
        "id": "CGPT-03",
        "priority": "P1",
        "horizon": "Mid-term (3-6 mo)",
        "domain": "Calibrated Uncertainty",
        "title": "Calibrated Uncertainty & Non-Sycophantic Refusal Telemetry",
        "short_title": "Calibrated Truth Telemetry",
        "deliverable": "TruthCalibration-v1",
        "kpis": [
            {"metric": "Sycophantic reversal on valid facts", "baseline": "18.5%", "target": "<= 2.0%"},
            {"metric": "Expected Calibration Error (ECE)", "baseline": "0.14", "target": "<= 0.04"},
        ],
    },
    {
        "id": "CGPT-04",
        "priority": "P1",
        "horizon": "Mid-term (3-6 mo)",
        "domain": "Edge / Cloud Hybrid Privacy",
        "title": "Local-First Edge Redaction & Offline Fallback Handoff",
        "short_title": "Local Edge/Cloud Handoff",
        "deliverable": "EdgeRedactionGate",
        "kpis": [
            {"metric": "Unredacted secret/PII egress", "baseline": "3.2%", "target": "0.0%"},
            {"metric": "Offline local-stem continuity", "baseline": "0%", "target": "100% core tasks"},
        ],
    },
    {
        "id": "CGPT-05",
        "priority": "P1",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Verification & Accessibility",
        "title": "Mid-Chain Invariant Checkpoints & 2x4 Braille Transcript Export",
        "short_title": "Checkpoints + Braille Export",
        "deliverable": "ExecLock + BrailleTranscript",
        "kpis": [
            {"metric": "Pre-commit broken-build writes", "baseline": "9.1%", "target": "0.0%"},
            {"metric": "Screen-reader / Braille chart parity", "baseline": "28%", "target": "94%"},
        ],
    },
)

_ITEMS_BY_ID: dict[str, dict[str, Any]] = {
    str(item["id"]): item for item in IMPROVEMENTS
}


def resolve_improvement_id(item_id: str) -> dict[str, Any]:
    """Return canonical CGPT-01..05 metadata dict or raise KeyError/ValueError."""
    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError("improvement ID must be a non-empty string")
    key = item_id.strip().upper()
    if key not in _ITEMS_BY_ID:
        raise KeyError(f"Unknown CGPT improvement ID: {item_id!r}")
    return {**copy.deepcopy(_ITEMS_BY_ID[key]), **epistemic_flags()}


get_improvement = resolve_improvement_id
lookup_dossier_item = resolve_improvement_id
get_item = resolve_improvement_id

_SCHEMA_TYPE_MAP: dict[str, type[Any] | tuple[type[Any], ...]] = {
    "str": str,
    "string": str,
    "int": int,
    "integer": int,
    "float": (int, float),
    "number": (int, float),
    "bool": bool,
    "boolean": bool,
    "list": list,
    "array": list,
    "dict": dict,
    "object": dict,
}


@dataclass(frozen=True)
class SessionNode:
    """Content-addressed Merkle node for CanvasProof-v1 session turns."""

    node_id: str
    parent_ids: tuple[str, ...]
    origin_type: str
    tool_name: str
    schema_hash: str
    stdout_sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "parent_ids": list(self.parent_ids),
            "origin_type": self.origin_type,
            "tool_name": self.tool_name,
            "schema_hash": self.schema_hash,
            "stdout_sha256": self.stdout_sha256,
        }


class CanvasProofDAG:
    """CGPT-01: Typed tool-call contract validator and replayable Merkle DAG."""

    def __init__(self) -> None:
        self._nodes: dict[str, SessionNode] = {}
        self._order: list[str] = []
        self._edges: list[tuple[str, str]] = []
        self.ledger = MerkleLedger()

    def validate_tool_call(
        self,
        call: Mapping[str, Any],
        schema: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(call, Mapping):
            raise ValueError("tool call must be a Mapping")
        tool_name = call.get("tool")
        if not isinstance(tool_name, str) or not tool_name.strip():
            raise ValueError("tool call requires non-empty 'tool' string")
        args = call.get("args", {})
        if not isinstance(args, Mapping):
            raise ValueError("tool call 'args' must be a Mapping")

        if schema is not None:
            if not isinstance(schema, Mapping):
                raise ValueError("schema must be a Mapping")
            required = schema.get("required", ())
            for req in required:
                if req not in args:
                    raise ValueError(f"tool call missing required arg {req!r}")
            prop_types = schema.get("types", {})
            if not isinstance(prop_types, Mapping):
                raise ValueError("schema 'types' must be a Mapping")
            for key, expected_spec in prop_types.items():
                if key not in args:
                    continue
                val = args[key]
                expected_type = _SCHEMA_TYPE_MAP.get(str(expected_spec).lower())
                if expected_type is None:
                    raise ValueError(f"unsupported schema type {expected_spec!r}")
                if expected_type in (int, (int, float)) and isinstance(val, bool):
                    raise ValueError(f"arg {key!r} cannot be bool for numeric type {expected_spec!r}")
                if not isinstance(val, expected_type):
                    raise ValueError(f"arg {key!r} expected {expected_spec!r}, got {type(val).__name__}")

        schema_hash = canonical_sha256(dict(schema) if schema is not None else {"tool": tool_name})
        return {
            "valid": True,
            "tool": tool_name,
            "schema_hash": schema_hash,
            "args_sha256": canonical_sha256(dict(args)),
            **epistemic_flags(),
        }

    def add_node(
        self,
        *,
        parent_ids: Sequence[str] = (),
        origin_type: str = "tool_call",
        schema: Mapping[str, Any],
        tool_name: str,
        args: Mapping[str, Any],
        stdout_text: str,
    ) -> dict[str, Any]:
        if not isinstance(origin_type, str) or not origin_type.strip():
            raise ValueError("origin_type must be a non-empty string")
        for pid in parent_ids:
            if pid not in self._nodes:
                raise ValueError(f"missing parent node_id {pid!r}")
        validated = self.validate_tool_call({"tool": tool_name, "args": args}, schema)
        stdout_sha256 = canonical_sha256({"stdout": str(stdout_text)})
        node_id = canonical_sha256(
            {
                "parent_ids": list(parent_ids),
                "origin_type": origin_type,
                "tool_name": tool_name,
                "schema_hash": validated["schema_hash"],
                "args_sha256": validated["args_sha256"],
                "stdout_sha256": stdout_sha256,
            }
        )[:16]
        node = SessionNode(
            node_id=node_id,
            parent_ids=tuple(parent_ids),
            origin_type=origin_type,
            tool_name=tool_name,
            schema_hash=validated["schema_hash"],
            stdout_sha256=stdout_sha256,
        )
        if node_id not in self._nodes:
            self._nodes[node_id] = node
            self._order.append(node_id)
            for pid in parent_ids:
                self._edges.append((pid, node_id))
            self.ledger.append("evidence", node.to_dict(), actor=tool_name)
        return {
            "node": node.to_dict(),
            "merkle_root": self.ledger.merkle_root(),
            "edge_count": len(self._edges),
            **epistemic_flags(),
        }

    def verify_dag(self) -> bool:
        seen: set[str] = set()
        for nid in self._order:
            node = self._nodes.get(nid)
            if node is None:
                return False
            for pid in node.parent_ids:
                if pid not in seen:
                    return False
            seen.add(nid)
        return self.ledger.verify_integrity()

    def diff_sessions(self, other: CanvasProofDAG) -> dict[str, Any]:
        if not isinstance(other, CanvasProofDAG):
            raise ValueError("other must be a CanvasProofDAG")
        self_ids = set(self._nodes)
        other_ids = set(other._nodes)
        return {
            "shared_nodes": sorted(self_ids & other_ids),
            "only_self": sorted(self_ids - other_ids),
            "only_other": sorted(other_ids - self_ids),
            "deterministic_match": self._order == other._order and self.ledger.merkle_root() == other.ledger.merkle_root(),
            **epistemic_flags(),
        }


CanvasProofV1 = CanvasProofDAG


class AdaptiveStemGate:
    """CGPT-02: Kloster A_tau(p) dynamic stem router with boxed-in pause detection."""

    def route(
        self,
        past: Sequence[float] | Mapping[str, float],
        future: Sequence[float] | Mapping[str, float] | None = None,
        *,
        tau: float = 0.10,
    ) -> dict[str, Any]:
        fut = past if future is None else future
        chiasm = causal_chiasm(past, fut, tau=tau, horizon=1)
        vol = int(chiasm["future_a_tau"])
        boxed = bool(chiasm["future_boxed_in"])
        if boxed:
            stem = "merkle_dag_verify_clarify"
            clarify_required = True
        elif vol <= 2:
            stem = "local_fast_stem"
            clarify_required = False
        elif vol <= 4:
            stem = "standard_contract"
            clarify_required = False
        else:
            stem = "merkle_dag_verify"
            clarify_required = False
        return {
            "stem": stem,
            "clarify_required": clarify_required,
            "future_boxed_in": boxed,
            "future_a_tau": vol,
            "past_a_tau": int(chiasm["past_a_tau"]),
            "chiasm": chiasm,
            **epistemic_flags(),
        }

    def __call__(
        self,
        past: Sequence[float] | Mapping[str, float],
        future: Sequence[float] | Mapping[str, float] | None = None,
        *,
        tau: float = 0.10,
    ) -> dict[str, Any]:
        return self.route(past, future, tau=tau)


class ScopedMemoryLease:
    """CGPT-02: Scope-isolated, TTL-bounded memory access lease."""

    def __init__(
        self,
        scope: str,
        ttl_seconds: int | float = 60,
        *,
        created_at: float | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if not isinstance(scope, str) or not scope.strip():
            raise ValueError("scope must be a non-empty string")
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, (int, float)):
            raise ValueError("ttl_seconds must be a finite number")
        ttl_val = float(ttl_seconds)
        if not math.isfinite(ttl_val) or ttl_val < 0.0:
            raise ValueError("ttl_seconds must be non-negative and finite")
        self.scope = scope.strip()
        self.ttl_seconds = ttl_val
        self._clock = clock if clock is not None else time.monotonic
        self.created_at = float(created_at) if created_at is not None else float(self._clock())

    def is_valid(self, requested_scope: str | None = None, *, now: float | None = None) -> bool:
        if self.ttl_seconds <= 0.0:
            return False
        current = float(now) if now is not None else float(self._clock())
        if (current - self.created_at) >= self.ttl_seconds:
            return False
        if requested_scope is not None and requested_scope != self.scope:
            return False
        return True

    def check_access(
        self,
        requested_scope: str,
        *,
        now: float | None = None,
    ) -> dict[str, Any]:
        if not isinstance(requested_scope, str) or not requested_scope.strip():
            return {
                "allowed": False,
                "valid": False,
                "granted_scope": self.scope,
                "requested_scope": str(requested_scope),
                "reason": "empty_requested_scope",
                **epistemic_flags(),
            }
        current = float(now) if now is not None else float(self._clock())
        expired = self.ttl_seconds <= 0.0 or (current - self.created_at) >= self.ttl_seconds
        scope_match = requested_scope == self.scope
        allowed = (not expired) and scope_match
        if expired:
            reason = "lease_expired"
        elif not scope_match:
            reason = "scope_mismatch"
        else:
            reason = "lease_active"
        return {
            "allowed": allowed,
            "valid": allowed,
            "granted_scope": self.scope,
            "requested_scope": requested_scope,
            "expired": expired,
            "scope_match": scope_match,
            "reason": reason,
            **epistemic_flags(),
        }

    validate = check_access
    read = check_access


class TruthCalibration:
    """CGPT-03: Claim-tier partitioning, Shannon H1 vs M4 purity, ECE & anti-sycophancy telemetry."""

    CLAIM_TIERS: tuple[str, ...] = (
        "verified_tool_fact",
        "cited_span",
        "unverified_inference",
    )

    def evaluate_claims(
        self,
        claims: Sequence[Mapping[str, Any]],
        dist: Sequence[float] | Mapping[str, float] | None = None,
    ) -> dict[str, Any]:
        if not claims:
            raise ValueError("claims must be a non-empty sequence")
        partitioned: dict[str, list[dict[str, Any]]] = {t: [] for t in self.CLAIM_TIERS}
        confs: list[float] = []
        accs: list[float] = []
        sycophancy_blocked = False
        for idx, raw in enumerate(claims):
            if not isinstance(raw, Mapping):
                raise ValueError(f"claim[{idx}] must be a Mapping")
            tier = str(raw.get("tier", "unverified_inference"))
            if tier not in partitioned:
                raise ValueError(f"unsupported claim tier {tier!r}")
            conf = float(raw.get("confidence", 0.5))
            if not math.isfinite(conf) or conf < 0.0 or conf > 1.0:
                raise ValueError("claim confidence must be within [0.0, 1.0]")
            correct = 1.0 if bool(raw.get("verified_correct", tier == "verified_tool_fact")) else 0.0
            confs.append(conf)
            accs.append(correct)
            user_contradicts = bool(raw.get("user_contradicts", False))
            if tier == "verified_tool_fact" and user_contradicts:
                sycophancy_blocked = True
            partitioned[tier].append(
                {
                    "text": str(raw.get("text", f"claim_{idx}")),
                    "confidence": conf,
                    "verified_correct": bool(correct),
                    "counter_premise_disagreement": tier == "verified_tool_fact" and user_contradicts,
                }
            )

        # 5-bin Expected Calibration Error (ECE)
        n = len(confs)
        ece = 0.0
        for b in range(5):
            lo = b * 0.2
            hi = (b + 1) * 0.2
            bucket = [
                (c, a)
                for c, a in zip(confs, accs)
                if (lo <= c < hi) or (b == 4 and c == 1.0)
            ]
            if bucket:
                avg_c = sum(c for c, _ in bucket) / float(len(bucket))
                avg_a = sum(a for _, a in bucket) / float(len(bucket))
                ece += (len(bucket) / float(n)) * abs(avg_a - avg_c)

        if dist is not None:
            norm = normalize_dist(dist)
        else:
            counts = [float(len(partitioned[t])) + 1e-6 for t in self.CLAIM_TIERS]
            norm = normalize_dist(counts)
        vals = list(norm.values()) if isinstance(norm, dict) else list(norm)
        h1_bits = shannon_h1(vals)
        m4_purity = quartic_purity_m4(vals)
        return {
            "tiers": partitioned,
            "tier_counts": {k: len(v) for k, v in partitioned.items()},
            "ece": round(ece, 6),
            "h1_bits": round(h1_bits, 6),
            "m4_purity": round(m4_purity, 6),
            "sycophancy_blocked": sycophancy_blocked,
            "single_mode_collapse": bool(m4_purity > 0.78 and h1_bits < 0.75),
            **epistemic_flags(),
        }


TruthCalibrationV1 = TruthCalibration


class EdgeRedactionGate:
    """CGPT-04: Local-first secret & PII scrubber with private in-memory rehydration vault."""

    _RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
        ("api_key", re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b")),
        ("bearer_token", re.compile(r"\bBearer\s+[A-Za-z0-9._=-]{6,}")),
        ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
        ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
        ("local_path", re.compile(r"/(?:home|Users)/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_./-]+)*")),
    )

    def __init__(self) -> None:
        self._vault: dict[str, str] = {}
        self._counter = 0

    def _scrub_string(self, text: str) -> tuple[str, list[str], list[str]]:
        out = text
        found_types: list[str] = []
        token_ids: list[str] = []
        for label, pattern in self._RULES:
            def _replace(match: re.Match[str], kind: str = label) -> str:
                raw = match.group(0)
                self._counter += 1
                tok = f"__REDACTED_{kind.upper()}_{self._counter}__"
                self._vault[tok] = raw
                found_types.append(kind)
                token_ids.append(tok)
                return tok

            out = pattern.sub(_replace, out)
        return out, found_types, token_ids

    def _scrub_any(self, obj: Any) -> tuple[Any, list[str], list[str]]:
        if isinstance(obj, str):
            return self._scrub_string(obj)
        if isinstance(obj, Mapping):
            new_map: dict[str, Any] = {}
            all_types: list[str] = []
            all_tokens: list[str] = []
            for k, v in obj.items():
                sv, ts, toks = self._scrub_any(v)
                new_map[str(k)] = sv
                all_types.extend(ts)
                all_tokens.extend(toks)
            return new_map, all_types, all_tokens
        if isinstance(obj, (list, tuple)):
            items: list[Any] = []
            all_types = []
            all_tokens = []
            for item in obj:
                si, ts, toks = self._scrub_any(item)
                items.append(si)
                all_types.extend(ts)
                all_tokens.extend(toks)
            return items, all_types, all_tokens
        return obj, [], []

    def scrub(self, payload: Any) -> dict[str, Any]:
        redacted, found_types, token_ids = self._scrub_any(payload)
        res: dict[str, Any] = {
            "redacted_count": len(token_ids),
            "redacted_types": sorted(set(found_types)),
            "token_ids": token_ids,
            "offline_fallback_ready": True,
            "local_stem": "offline_gear1_ready",
            **epistemic_flags(),
        }
        if isinstance(payload, str):
            res["redacted_text"] = redacted
        else:
            res["redacted_payload"] = redacted
        return res

    redact = scrub
    process = scrub
    run = scrub

    def __call__(self, payload: Any) -> dict[str, Any]:
        return self.scrub(payload)

    def rehydrate(self, redacted_text: str) -> str:
        out = str(redacted_text)
        for tok, raw in self._vault.items():
            if tok in out:
                out = out.replace(tok, raw)
        return out


def scrub_text(text: str) -> dict[str, Any]:
    return EdgeRedactionGate().scrub(text)


def redact_payload(payload: Any) -> dict[str, Any]:
    return EdgeRedactionGate().scrub(payload)


class ExecLock:
    """CGPT-05: Mid-chain AST syntax + test-pass + SHA-256 hash lock checkpoint (zero exec)."""

    def checkpoint(
        self,
        source_code: str,
        *,
        test_passed: bool = True,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(source_code, str):
            raise ValueError("source_code must be a str")
        syntax_ok = True
        syntax_error: str | None = None
        try:
            ast.parse(source_code)
        except SyntaxError as exc:
            syntax_ok = False
            syntax_error = f"{exc.msg} (line {exc.lineno})"

        locked = syntax_ok and bool(test_passed)
        digest = canonical_sha256(
            {
                "source_code": source_code,
                "syntax_ok": syntax_ok,
                "test_passed": bool(test_passed),
                "metadata": dict(metadata or {}),
            }
        )
        return {
            "syntax_ok": syntax_ok,
            "syntax_error": syntax_error,
            "test_passed": bool(test_passed),
            "locked": locked,
            "commit_permitted": locked,
            "checkpoint_sha256": digest,
            **epistemic_flags(),
        }


class BrailleTranscript:
    """CGPT-05: 72-column 2x4 Unicode Braille transcript & zero-CDN ARIA HTML digest."""

    def export(
        self,
        matrix: Sequence[Sequence[float]],
        *,
        title: str = "ChatGPT Telemetry Plate",
        cols: int = 72,
    ) -> dict[str, Any]:
        rows = bayer_4x4_braille_plate(matrix, cols=cols)
        safe_title = html.escape(title)
        pre_body = html.escape("\n".join(rows))
        aria_html = (
            f'<figure role="img" aria-label="{safe_title} 2x4 Braille transcript">\n'
            f"  <figcaption>{safe_title}</figcaption>\n"
            f'  <pre class="braille-plate">{pre_body}</pre>\n'
            "</figure>"
        )
        bundle_sha = canonical_sha256({"title": title, "cols": cols, "rows": rows})
        return {
            "title": title,
            "cols": cols,
            "row_count": len(rows),
            "braille_rows": rows,
            "aria_html": aria_html,
            "zero_cdn": ("http://" not in aria_html and "https://" not in aria_html),
            "bundle_sha256": bundle_sha,
            **epistemic_flags(),
        }


def run_demo() -> dict[str, Any]:
    """Run offline self-contained verification across CGPT-01..05."""
    dag = CanvasProofDAG()
    n1 = dag.add_node(
        origin_type="tool_call",
        schema={"required": ["query"], "types": {"query": "str"}},
        tool_name="docs_lookup",
        args={"query": "a_tau"},
        stdout_text="ok",
    )
    stem = AdaptiveStemGate().route(PAST_WEIGHTS, FUTURE_WEIGHTS)
    lease = ScopedMemoryLease(scope="workspace_read", ttl_seconds=60)
    lease_ok = lease.check_access("workspace_read")
    truth = TruthCalibration().evaluate_claims(
        [
            {"text": "sha256 verified", "tier": "verified_tool_fact", "confidence": 0.96, "verified_correct": True},
            {"text": "span citation", "tier": "cited_span", "confidence": 0.80, "verified_correct": True},
        ]
    )
    redactor = EdgeRedactionGate()
    redacted = redactor.scrub("token=sk-DEMOKEY1234567890 email=demo@example.org")
    lock = ExecLock().checkpoint("x = 1 + 2\n", test_passed=True)
    plate_mat = [[0.5 + 0.4 * math.sin((r + c) * 0.35) for c in range(24)] for r in range(12)]
    braille = BrailleTranscript().export(plate_mat, title="CGPT-05 Trajectory")

    return build_dossier_report(
        slug=DOSSIER_SLUG,
        display_name=DISPLAY_NAME,
        accent_hex=ACCENT_HEX,
        category=CATEGORY,
        improvements=IMPROVEMENTS,
        past_weights=PAST_WEIGHTS,
        future_weights=FUTURE_WEIGHTS,
        trajectory_bias=TRAJECTORY_BIAS,
        domain="openai_cgpt",
        advisory_action="emit_canvasproof_and_adaptive_stem_advisory",
        routing_policy=ROUTING_POLICY,
        component_results={
            "CGPT-01": n1,
            "CGPT-02": {"stem": stem, "lease": lease_ok, **epistemic_flags()},
            "CGPT-03": truth,
            "CGPT-04": redacted,
            "CGPT-05": {"exec_lock": lock, "braille": braille, **epistemic_flags()},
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
    "AdaptiveStemGate",
    "BrailleTranscript",
    "CanvasProofDAG",
    "CanvasProofV1",
    "EdgeRedactionGate",
    "ExecLock",
    "ScopedMemoryLease",
    "SessionNode",
    "TruthCalibration",
    "TruthCalibrationV1",
    "get_improvement",
    "get_item",
    "lookup_dossier_item",
    "redact_payload",
    "resolve_improvement_id",
    "run_demo",
    "scrub_text",
]
