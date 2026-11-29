"""Amazon Enterprise Resilience, IAM Least-Privilege & SLA Reference Module.

Strictly synthetic, offline-verifiable resilience toolkit:
- Distributed fulfillment-graph capacity & multi-path redundancy simulator
- Offline IAM JSON policy least-privilege linter / wildcard drift detector
- Idempotent event-sourcing ledger (replay vs payload-conflict rejection)
- Tail-latency p99 SLA monitor grounded in Kloster A_tau(p)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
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


def _epistemic_base() -> dict[str, Any]:
    return {
        "contract": "zoe-reference-domain/v1",
        "domain": "amazon_resilience",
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


def _as_str_list(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, str):
        return [val]
    if isinstance(val, Sequence) and not isinstance(val, (bytes, bytearray)):
        return [str(v) for v in val]
    return [str(val)]


def lint_iam_policy(policy: Mapping[str, Any] | str) -> dict[str, Any]:
    """Audit an IAM policy JSON/dict for wildcard least-privilege violations."""
    if isinstance(policy, str):
        parsed = json.loads(policy)
    elif isinstance(policy, Mapping):
        parsed = dict(policy)
    else:
        raise ValueError("policy must be a mapping or JSON string")

    raw_stmts = parsed.get("Statement", [])
    if isinstance(raw_stmts, Mapping):
        statements = [raw_stmts]
    elif isinstance(raw_stmts, Sequence) and not isinstance(raw_stmts, (str, bytes)):
        statements = list(raw_stmts)
    else:
        raise ValueError("Statement must be a mapping or sequence of mappings")

    violations: list[dict[str, Any]] = []
    for idx, stmt in enumerate(statements):
        if not isinstance(stmt, Mapping):
            violations.append({"statement_index": idx, "issue": "non_mapping_statement"})
            continue
        effect = str(stmt.get("Effect", "")).strip()
        if effect != "Allow":
            continue
        if "NotAction" in stmt:
            violations.append({"statement_index": idx, "issue": "not_action_with_allow"})
        actions = _as_str_list(stmt.get("Action"))
        resources = _as_str_list(stmt.get("Resource"))
        if not actions:
            violations.append({"statement_index": idx, "issue": "missing_action"})
        if not resources:
            violations.append({"statement_index": idx, "issue": "missing_resource"})
        for act in actions:
            a_clean = act.strip()
            if a_clean == "*" or a_clean == "*:*" or a_clean.endswith(":*"):
                violations.append({"statement_index": idx, "issue": f"wildcard_action:{a_clean}"})
        for res in resources:
            r_clean = res.strip()
            if r_clean == "*":
                violations.append({"statement_index": idx, "issue": "wildcard_resource:*"})

    compliant = len(violations) == 0
    out: dict[str, Any] = {
        **_epistemic_base(),
        "statement_count": len(statements),
        "compliant": compliant,
        "least_privilege_ok": compliant,
        "violations": violations,
        "findings": violations,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


class IdempotentEventLedger:
    """Offline idempotent event-sourcing ledger backed by MerkleLedger."""

    def __init__(self) -> None:
        self._ledger = MerkleLedger()
        self._key_hashes: dict[str, str] = {}

    def append(self, key: str, payload: Any) -> dict[str, Any]:
        if not isinstance(key, str) or not key.strip():
            raise ValueError("idempotency key must be a non-empty string")
        payload_hash = canonical_sha256(payload)

        if key not in self._key_hashes:
            self._key_hashes[key] = payload_hash
            entry = self._ledger.append(
                "evidence",
                {"key": key, "payload": payload, "payload_sha256": payload_hash},
                actor="idempotent_ledger",
            )
            return {
                **_epistemic_base(),
                "key": key,
                "payload_sha256": payload_hash,
                "accepted": True,
                "duplicate": False,
                "idempotent_replay": False,
                "conflict": False,
                "entry_hash": entry["entry_hash"],
                "merkle_root": self._ledger.merkle_root(),
            }

        expected_hash = self._key_hashes[key]
        if expected_hash == payload_hash:
            return {
                **_epistemic_base(),
                "key": key,
                "payload_sha256": payload_hash,
                "accepted": True,
                "duplicate": True,
                "idempotent_replay": True,
                "conflict": False,
                "merkle_root": self._ledger.merkle_root(),
            }

        return {
            **_epistemic_base(),
            "key": key,
            "payload_sha256": payload_hash,
            "expected_sha256": expected_hash,
            "accepted": False,
            "duplicate": True,
            "idempotent_replay": False,
            "conflict": True,
            "merkle_root": self._ledger.merkle_root(),
        }

    def merkle_root(self) -> str:
        return self._ledger.merkle_root()


def simulate_fulfillment_graph(
    graph: Mapping[str, Any],
    *,
    tau: float = 0.10,
) -> dict[str, Any]:
    """Simulate a synthetic distributed fulfillment graph and validate edge capacities."""
    if not isinstance(graph, Mapping):
        raise ValueError("graph must be a mapping")
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)) or len(nodes) == 0:
        raise ValueError("graph.nodes must be a non-empty sequence")
    if not isinstance(edges, Sequence) or isinstance(edges, (str, bytes)):
        raise ValueError("graph.edges must be a sequence")

    node_set = {str(n) for n in nodes}
    node_caps: dict[str, float] = {n: 0.0 for n in node_set}
    total_capacity = 0.0

    for idx, edge in enumerate(edges):
        if not isinstance(edge, Mapping):
            raise ValueError(f"edges[{idx}] must be a mapping")
        src = str(edge.get("src", ""))
        dst = str(edge.get("dst", ""))
        if src not in node_set or dst not in node_set:
            raise ValueError(f"edges[{idx}] references unknown node ({src!r} -> {dst!r})")
        cap_raw = edge.get("capacity")
        if isinstance(cap_raw, bool) or not isinstance(cap_raw, (int, float)):
            raise ValueError(f"edges[{idx}].capacity must be numeric, got {cap_raw!r}")
        cap = float(cap_raw)
        if not math.isfinite(cap) or cap < 0.0:
            raise ValueError(f"edges[{idx}].capacity must be finite non-negative, got {cap!r}")
        total_capacity += cap
        node_caps[src] += cap
        if dst != src:
            node_caps[dst] += cap

    cap_vec = [max(node_caps[n], 1e-6) for n in sorted(node_set)]
    dist = normalize_dist(cap_vec)
    active_nodes = a_tau(dist, tau)
    redundancy_ratio = (len(edges) / max(1, len(node_set)))

    out: dict[str, Any] = {
        **_epistemic_base(),
        "node_count": len(node_set),
        "edge_count": len(edges),
        "total_capacity": round(total_capacity, 4),
        "redundancy_ratio": round(redundancy_ratio, 4),
        "a_tau": active_nodes,
        "shannon_h1": shannon_h1(dist),
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def monitor_tail_latency_sla(
    telemetry: Mapping[str, Any],
    *,
    tau: float = 0.10,
) -> dict[str, Any]:
    """Compute tail-latency percentiles, p99 SLA breach flag, and A_tau(p) distribution."""
    if not isinstance(telemetry, Mapping):
        raise ValueError("telemetry must be a mapping")
    raw_lats = telemetry.get("latencies_ms", [])
    if not isinstance(raw_lats, Sequence) or isinstance(raw_lats, (str, bytes)) or len(raw_lats) == 0:
        raise ValueError("latencies_ms must be a non-empty sequence")
    sla_raw = telemetry.get("sla_p99_ms", 100.0)
    if isinstance(sla_raw, bool) or not isinstance(sla_raw, (int, float)):
        raise ValueError("sla_p99_ms must be positive finite numeric")
    sla_p99 = float(sla_raw)
    if not math.isfinite(sla_p99) or sla_p99 <= 0.0:
        raise ValueError("sla_p99_ms must be positive finite")

    lats: list[float] = []
    for idx, val in enumerate(raw_lats):
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f"latencies_ms[{idx}] must be numeric")
        f = float(val)
        if not math.isfinite(f) or f < 0.0:
            raise ValueError(f"latencies_ms[{idx}] must be finite non-negative")
        lats.append(f)

    lats_sorted = sorted(lats)
    n = len(lats_sorted)
    p50_ms = lats_sorted[min(n - 1, max(0, math.ceil(0.50 * n) - 1))]
    p95_ms = lats_sorted[min(n - 1, max(0, math.ceil(0.95 * n) - 1))]
    p99_ms = lats_sorted[min(n - 1, max(0, math.ceil(0.99 * n) - 1))]
    exceedances = sum(1 for x in lats if x > sla_p99)
    breached = p99_ms > sla_p99

    bins = [0.0, 0.0, 0.0, 0.0]
    for x in lats:
        if x <= 50.0:
            bins[0] += 1.0
        elif x <= sla_p99:
            bins[1] += 1.0
        elif x <= sla_p99 * 5.0:
            bins[2] += 1.0
        else:
            bins[3] += 1.0
    dist = normalize_dist([b + 1e-6 for b in bins])

    out: dict[str, Any] = {
        **_epistemic_base(),
        "sample_count": n,
        "p50_ms": p50_ms,
        "p95_ms": p95_ms,
        "p99_ms": p99_ms,
        "sla_p99_ms": sla_p99,
        "sla_breach": breached,
        "breached": breached,
        "exceedance_count": exceedances,
        "a_tau": a_tau(dist, tau),
        "shannon_h1": shannon_h1(dist),
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


def run_demo() -> dict[str, Any]:
    """Run offline Amazon fulfillment graph, IAM linter, idempotent ledger, and SLA demo."""
    graph_res = simulate_fulfillment_graph(
        {
            "nodes": ["FC-WEST", "FC-CENTRAL", "FC-EAST"],
            "edges": [
                {"src": "FC-WEST", "dst": "FC-CENTRAL", "capacity": 1200},
                {"src": "FC-CENTRAL", "dst": "FC-EAST", "capacity": 1400},
                {"src": "FC-WEST", "dst": "FC-EAST", "capacity": 800},
            ],
        }
    )
    iam_scoped = lint_iam_policy(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": ["s3:GetObject"],
                    "Resource": ["arn:aws:s3:::synth-fulfillment-logs/*"],
                }
            ],
        }
    )
    iam_wildcard = lint_iam_policy(
        {
            "Version": "2012-10-17",
            "Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}],
        }
    )
    ledger = IdempotentEventLedger()
    first_evt = ledger.append("synth-evt-01", {"order": "SYNTH-ORD-1", "qty": 2})
    replay_evt = ledger.append("synth-evt-01", {"order": "SYNTH-ORD-1", "qty": 2})
    sla = monitor_tail_latency_sla({"latencies_ms": [14.0, 19.0, 24.0, 92.0, 420.0], "sla_p99_ms": 100.0})

    pipeline = OperationalPipeline("amazon_resilience")
    meas = pipeline.record_measurement(
        {"node_count": graph_res["node_count"], "p99_ms": sla["p99_ms"]},
        source_id="fulfillment_sim_telemetry",
    )
    evid = pipeline.derive_evidence(
        meas,
        {
            "sla_breach": sla["sla_breach"],
            "iam_wildcard_flagged": not iam_wildcard["compliant"],
            "idempotent_replay_verified": replay_evt["idempotent_replay"],
        },
    )
    belief = pipeline.update_belief(
        evid,
        {
            "redundancy_ratio": graph_res["redundancy_ratio"],
            "merkle_root": ledger.merkle_root(),
        },
    )
    action = pipeline.propose_advisory_action(
        belief,
        "RECOMMEND_REBALANCE_AND_ENFORCE_LEAST_PRIVILEGE",
    )
    envelope = pipeline.to_envelope(meas, evid, belief, action)

    out: dict[str, Any] = {
        **_epistemic_base(),
        "fulfillment_graph": graph_res,
        "iam_scoped_check": iam_scoped,
        "iam_wildcard_check": iam_wildcard,
        "idempotent_first": first_evt,
        "idempotent_replay": replay_evt,
        "tail_latency_sla": sla,
        "epistemic_envelope": envelope,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


__all__ = [
    "IdempotentEventLedger",
    "lint_iam_policy",
    "monitor_tail_latency_sla",
    "run_demo",
    "simulate_fulfillment_graph",
]
