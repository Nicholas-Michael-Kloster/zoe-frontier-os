"""Pure-stdlib Operational Metacognition: Strict 4-Stage Separation, Epistemic Envelopes & Merkle Audit Ledger."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
from dataclasses import dataclass
import hashlib
import hmac
from typing import Any

from .atp_core import _canonicalize_value, canonical_sha256

OPERATIONAL_CONTRACT = "zoe-operational-metacognition/v1"
STAGES: tuple[str, ...] = ("measurement", "evidence", "belief_update", "action")
GENESIS_HASH = "0" * 64

_RESERVED_ENVELOPE_KEYS: frozenset[str] = frozenset(
    {
        "contract",
        "domain",
        "stage_order",
        "stage_separation_enforced",
        "measurement",
        "evidence",
        "belief_update",
        "advisory_action",
        "executed",
        "sentience_claimed",
        "cure_claim",
        "flight_control_authorized",
        "tokens_used",
        "envelope_sha256",
        "report_sha256",
    }
)


def _freeze_copy(value: Any) -> Any:
    return copy.deepcopy(_canonicalize_value(value))


def _extract_stage_tag(obj: Any) -> str | None:
    if isinstance(obj, Mapping) and "stage" in obj:
        tag = obj["stage"]
        return str(tag) if tag is not None else None
    if hasattr(obj, "stage"):
        tag = getattr(obj, "stage")
        return str(tag) if tag is not None else None
    return None


def _normalized_content(obj: Any) -> Any:
    val = _freeze_copy(obj)
    if isinstance(val, dict):
        if (
            "payload" in val
            and (
                "stage" in val
                or "record_sha256" in val
                or "parent_sha256" in val
                or "source_id" in val
            )
            and set(val.keys())
            <= {"stage", "domain", "source_id", "parent_sha256", "record_sha256", "payload"}
        ):
            return val["payload"]
        return {
            k: v
            for k, v in val.items()
            if k not in ("stage", "record_sha256", "parent_sha256", "source_id")
        }
    return val


def _require_non_empty_str(val: Any, name: str) -> str:
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return val


def _validate_epistemic_gates(
    *,
    executed: Any = False,
    sentience_claimed: Any = False,
    cure_claim: Any = False,
    flight_control_authorized: Any = False,
    tokens_used: Any = 0,
) -> None:
    if executed is not False:
        raise ValueError("executed must remain False")
    if sentience_claimed is not False:
        raise ValueError("sentience_claimed must remain False")
    if cure_claim is not False:
        raise ValueError("cure_claim must remain False")
    if flight_control_authorized is not False:
        raise ValueError("flight_control_authorized must remain False")
    if type(tokens_used) is not int or tokens_used != 0:
        raise ValueError("tokens_used must be integer 0")


class _DualAccessMixin:
    def to_dict(self) -> dict[str, Any]:
        raise NotImplementedError

    def __getitem__(self, key: str) -> Any:
        data = self.to_dict()
        if key in data:
            return data[key]
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        data = self.to_dict()
        return data.get(key, default)

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and key in self.to_dict()


@dataclass(frozen=True)
class MeasurementRecord(_DualAccessMixin):
    domain: str
    payload: Any
    source_id: str = "sensor"
    stage: str = "measurement"
    record_sha256: str = ""

    def __post_init__(self) -> None:
        _require_non_empty_str(self.domain, "domain")
        _require_non_empty_str(self.source_id, "source_id")
        if self.stage != "measurement":
            raise ValueError(f"MeasurementRecord stage must be 'measurement', got {self.stage!r}")
        if self.payload is None:
            raise ValueError("measurement payload cannot be None")
        frozen_payload = _freeze_copy(self.payload)
        object.__setattr__(self, "payload", frozen_payload)
        expected_digest = canonical_sha256(
            {
                "stage": self.stage,
                "domain": self.domain,
                "source_id": self.source_id,
                "payload": frozen_payload,
            }
        )
        if self.record_sha256 == "":
            object.__setattr__(self, "record_sha256", expected_digest)
        elif not isinstance(self.record_sha256, str) or not hmac.compare_digest(
            expected_digest, self.record_sha256
        ):
            raise ValueError("MeasurementRecord record_sha256 does not match canonical_sha256")

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "domain": self.domain,
            "source_id": self.source_id,
            "payload": _freeze_copy(self.payload),
            "record_sha256": self.record_sha256,
        }


@dataclass(frozen=True)
class EvidenceRecord(_DualAccessMixin):
    domain: str
    payload: Any
    parent_sha256: str
    stage: str = "evidence"
    record_sha256: str = ""

    def __post_init__(self) -> None:
        _require_non_empty_str(self.domain, "domain")
        _require_non_empty_str(self.parent_sha256, "parent_sha256")
        if self.stage != "evidence":
            raise ValueError(f"EvidenceRecord stage must be 'evidence', got {self.stage!r}")
        if self.payload is None:
            raise ValueError("evidence payload cannot be None")
        frozen_payload = _freeze_copy(self.payload)
        object.__setattr__(self, "payload", frozen_payload)
        expected_digest = canonical_sha256(
            {
                "stage": self.stage,
                "domain": self.domain,
                "parent_sha256": self.parent_sha256,
                "payload": frozen_payload,
            }
        )
        if self.record_sha256 == "":
            object.__setattr__(self, "record_sha256", expected_digest)
        elif not isinstance(self.record_sha256, str) or not hmac.compare_digest(
            expected_digest, self.record_sha256
        ):
            raise ValueError("EvidenceRecord record_sha256 does not match canonical_sha256")

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "domain": self.domain,
            "parent_sha256": self.parent_sha256,
            "payload": _freeze_copy(self.payload),
            "record_sha256": self.record_sha256,
        }


@dataclass(frozen=True)
class BeliefUpdateRecord(_DualAccessMixin):
    domain: str
    payload: Any
    parent_sha256: str
    stage: str = "belief_update"
    record_sha256: str = ""

    def __post_init__(self) -> None:
        _require_non_empty_str(self.domain, "domain")
        _require_non_empty_str(self.parent_sha256, "parent_sha256")
        if self.stage != "belief_update":
            raise ValueError(
                f"BeliefUpdateRecord stage must be 'belief_update', got {self.stage!r}"
            )
        if self.payload is None:
            raise ValueError("belief_update payload cannot be None")
        frozen_payload = _freeze_copy(self.payload)
        object.__setattr__(self, "payload", frozen_payload)
        expected_digest = canonical_sha256(
            {
                "stage": self.stage,
                "domain": self.domain,
                "parent_sha256": self.parent_sha256,
                "payload": frozen_payload,
            }
        )
        if self.record_sha256 == "":
            object.__setattr__(self, "record_sha256", expected_digest)
        elif not isinstance(self.record_sha256, str) or not hmac.compare_digest(
            expected_digest, self.record_sha256
        ):
            raise ValueError("BeliefUpdateRecord record_sha256 does not match canonical_sha256")

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "domain": self.domain,
            "parent_sha256": self.parent_sha256,
            "payload": _freeze_copy(self.payload),
            "record_sha256": self.record_sha256,
        }


@dataclass(frozen=True)
class AdvisoryActionRecord(_DualAccessMixin):
    domain: str
    advisory_action: str
    parent_sha256: str
    stage: str = "action"
    executed: bool = False
    sentience_claimed: bool = False
    cure_claim: bool = False
    flight_control_authorized: bool = False
    tokens_used: int = 0
    record_sha256: str = ""

    def __post_init__(self) -> None:
        _require_non_empty_str(self.domain, "domain")
        _require_non_empty_str(self.advisory_action, "advisory_action")
        _require_non_empty_str(self.parent_sha256, "parent_sha256")
        if self.stage != "action":
            raise ValueError(f"AdvisoryActionRecord stage must be 'action', got {self.stage!r}")
        _validate_epistemic_gates(
            executed=self.executed,
            sentience_claimed=self.sentience_claimed,
            cure_claim=self.cure_claim,
            flight_control_authorized=self.flight_control_authorized,
            tokens_used=self.tokens_used,
        )
        expected_digest = canonical_sha256(
            {
                "stage": self.stage,
                "domain": self.domain,
                "advisory_action": self.advisory_action,
                "parent_sha256": self.parent_sha256,
                "executed": False,
                "sentience_claimed": False,
                "cure_claim": False,
                "flight_control_authorized": False,
                "tokens_used": 0,
            }
        )
        if self.record_sha256 == "":
            object.__setattr__(self, "record_sha256", expected_digest)
        elif not isinstance(self.record_sha256, str) or not hmac.compare_digest(
            expected_digest, self.record_sha256
        ):
            raise ValueError("AdvisoryActionRecord record_sha256 does not match canonical_sha256")

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "domain": self.domain,
            "advisory_action": self.advisory_action,
            "parent_sha256": self.parent_sha256,
            "executed": self.executed,
            "sentience_claimed": self.sentience_claimed,
            "cure_claim": self.cure_claim,
            "flight_control_authorized": self.flight_control_authorized,
            "tokens_used": self.tokens_used,
            "record_sha256": self.record_sha256,
        }


def _check_stage_separation(
    measurement: Any,
    evidence: Any,
    belief_update: Any,
    advisory_action: str,
) -> None:
    if measurement is None or evidence is None or belief_update is None:
        raise ValueError("measurement, evidence, and belief_update must all be non-None")

    if measurement is evidence or evidence is belief_update or measurement is belief_update:
        raise ValueError("stage separation violated: aliased stage objects")

    for expected, obj in (
        ("measurement", measurement),
        ("evidence", evidence),
        ("belief_update", belief_update),
    ):
        tag = _extract_stage_tag(obj)
        if tag is not None and tag != expected:
            raise ValueError(f"stage separation violated: expected {expected!r}, got {tag!r}")

    m_norm = _normalized_content(measurement)
    e_norm = _normalized_content(evidence)
    b_norm = _normalized_content(belief_update)

    if isinstance(m_norm, Mapping) and isinstance(e_norm, Mapping) and m_norm == e_norm:
        raise ValueError("stage separation violated: measurement == evidence")
    if isinstance(e_norm, Mapping) and isinstance(b_norm, Mapping) and e_norm == b_norm:
        raise ValueError("stage separation violated: evidence == belief_update")
    if isinstance(m_norm, Mapping) and isinstance(b_norm, Mapping) and m_norm == b_norm:
        raise ValueError("stage separation violated: measurement == belief_update")

    if m_norm == e_norm or e_norm == b_norm or m_norm == b_norm:
        raise ValueError("stage separation violated: collapsed stage payloads")

    for label, norm in (("measurement", m_norm), ("evidence", e_norm), ("belief_update", b_norm)):
        if isinstance(norm, str) and norm == advisory_action:
            raise ValueError(f"stage separation violated: {label} equals advisory_action")


def make_epistemic_envelope(
    *,
    domain: str,
    measurement: Any,
    evidence: Any,
    belief_update: Any,
    advisory_action: str,
    cure_claim: bool = False,
    flight_control_authorized: bool = False,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct a tamper-evident epistemic envelope enforcing strict 4-stage separation."""
    _require_non_empty_str(domain, "domain")
    _require_non_empty_str(advisory_action, "advisory_action")
    _validate_epistemic_gates(
        executed=False,
        sentience_claimed=False,
        cure_claim=cure_claim,
        flight_control_authorized=flight_control_authorized,
        tokens_used=0,
    )
    _check_stage_separation(measurement, evidence, belief_update, advisory_action)

    envelope: dict[str, Any] = {
        "contract": OPERATIONAL_CONTRACT,
        "domain": domain,
        "stage_order": list(STAGES),
        "stage_separation_enforced": True,
        "measurement": _freeze_copy(measurement),
        "evidence": _freeze_copy(evidence),
        "belief_update": _freeze_copy(belief_update),
        "advisory_action": advisory_action,
        "executed": False,
        "sentience_claimed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
        "tokens_used": 0,
    }

    if extra is not None:
        if not isinstance(extra, dict):
            raise ValueError("extra must be a dict if provided")
        for k, v in extra.items():
            if not isinstance(k, str) or not k.strip():
                raise ValueError("extra keys must be non-empty strings")
            if k in _RESERVED_ENVELOPE_KEYS:
                if k in ("executed", "sentience_claimed", "cure_claim", "flight_control_authorized"):
                    if v is not False:
                        raise ValueError(f"extra cannot override epistemic gate {k!r}")
                    continue
                if k == "tokens_used":
                    if type(v) is not int or v != 0:
                        raise ValueError("extra cannot override epistemic gate 'tokens_used'")
                    continue
                raise ValueError(f"extra cannot overwrite reserved key {k!r}")
            envelope[k] = _freeze_copy(v)

    envelope["envelope_sha256"] = canonical_sha256(envelope)
    return envelope


def verify_epistemic_envelope(envelope: Any, *, raise_on_error: bool = True) -> bool:
    """Verify structural invariants, stage separation, epistemic gates, and SHA-256 integrity."""

    def _fail(msg: str) -> bool:
        if raise_on_error:
            raise ValueError(msg)
        return False

    if not isinstance(envelope, dict):
        return _fail("envelope must be a dict")
    if "report_sha256" in envelope:
        return _fail("envelope cannot contain reserved key 'report_sha256'")
    if envelope.get("contract") != OPERATIONAL_CONTRACT:
        return _fail("invalid or missing envelope contract")
    if envelope.get("stage_order") != list(STAGES):
        return _fail("stage_order must match ('measurement', 'evidence', 'belief_update', 'action')")
    if envelope.get("stage_separation_enforced") is not True:
        return _fail("stage_separation_enforced must be True")

    try:
        _require_non_empty_str(envelope.get("domain"), "domain")
        advisory_action = _require_non_empty_str(
            envelope.get("advisory_action"), "advisory_action"
        )
        _validate_epistemic_gates(
            executed=envelope.get("executed"),
            sentience_claimed=envelope.get("sentience_claimed"),
            cure_claim=envelope.get("cure_claim"),
            flight_control_authorized=envelope.get("flight_control_authorized"),
            tokens_used=envelope.get("tokens_used"),
        )
        _check_stage_separation(
            envelope.get("measurement"),
            envelope.get("evidence"),
            envelope.get("belief_update"),
            advisory_action,
        )
    except (TypeError, ValueError) as exc:
        return _fail(str(exc))

    actual_sha = envelope.get("envelope_sha256")
    if not isinstance(actual_sha, str) or len(actual_sha) != 64:
        return _fail("missing or malformed envelope_sha256")

    unsigned = {k: v for k, v in envelope.items() if k != "envelope_sha256"}
    try:
        expected_sha = canonical_sha256(unsigned)
    except (TypeError, ValueError) as exc:
        return _fail(str(exc))
    if not hmac.compare_digest(expected_sha, actual_sha):
        return _fail("envelope_sha256 verification failed")
    return True


class AuditChain:
    """Append-only hash-chained immutable audit log."""

    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []

    @property
    def head_hash(self) -> str:
        if not self._entries:
            return GENESIS_HASH
        return str(self._entries[-1]["entry_hash"])

    def __len__(self) -> int:
        return len(self._entries)

    def append(
        self,
        stage: str,
        payload: Any,
        *,
        actor: str = "system",
        metadata: dict[str, Any] | None = None,
        strict_stage: bool = False,
    ) -> dict[str, Any]:
        _require_non_empty_str(stage, "stage")
        if strict_stage and stage not in STAGES:
            raise ValueError(f"stage must be one of {STAGES}, got {stage!r}")
        _require_non_empty_str(actor, "actor")
        if metadata is not None and not isinstance(metadata, dict):
            raise ValueError("metadata must be a dict if provided")

        idx = len(self._entries)
        prev_hash = self.head_hash
        payload_copy = _freeze_copy(payload)
        meta_copy = _freeze_copy(metadata) if metadata is not None else {}

        entry_body = {
            "index": idx,
            "prev_hash": prev_hash,
            "stage": stage,
            "actor": actor,
            "payload": payload_copy,
            "metadata": meta_copy,
        }
        entry_hash = canonical_sha256(entry_body)
        entry = {**entry_body, "entry_hash": entry_hash}
        self._entries.append(entry)
        return copy.deepcopy(entry)

    def entries(self) -> tuple[dict[str, Any], ...]:
        return tuple(copy.deepcopy(e) for e in self._entries)

    def verify_integrity(self) -> bool:
        expected_prev = GENESIS_HASH
        for expected_idx, entry in enumerate(self._entries):
            if not isinstance(entry, dict):
                return False
            if entry.get("index") != expected_idx:
                return False
            if entry.get("prev_hash") != expected_prev:
                return False
            try:
                expected_hash = canonical_sha256(
                    {
                        "index": entry.get("index"),
                        "prev_hash": entry.get("prev_hash"),
                        "stage": entry.get("stage"),
                        "actor": entry.get("actor"),
                        "payload": entry.get("payload"),
                        "metadata": entry.get("metadata"),
                    }
                )
            except (TypeError, ValueError):
                return False
            actual_hash = entry.get("entry_hash")
            if not isinstance(actual_hash, str) or not hmac.compare_digest(
                expected_hash, actual_hash
            ):
                return False
            expected_prev = actual_hash
        return True


def _merkle_leaf_hash(entry_hash: str) -> str:
    return hashlib.sha256(f"leaf:{entry_hash}".encode("utf-8")).hexdigest()


def _merkle_node_hash(left: str, right: str) -> str:
    return hashlib.sha256(f"node:{left}:{right}".encode("utf-8")).hexdigest()


class MerkleLedger(AuditChain):
    """Hash-chained AuditChain paired with binary SHA-256 Merkle root and inclusion proofs."""

    def __init__(self) -> None:
        super().__init__()
        self._leaf_hashes: list[str] = []
        self._cached_root: str = GENESIS_HASH

    @staticmethod
    def _build_levels(leaves: Sequence[str]) -> list[list[str]]:
        if not leaves:
            return [[GENESIS_HASH]]
        levels: list[list[str]] = [list(leaves)]
        cur = list(leaves)
        while len(cur) > 1:
            nxt: list[str] = []
            for i in range(0, len(cur), 2):
                left = cur[i]
                right = cur[i + 1] if i + 1 < len(cur) else left
                nxt.append(_merkle_node_hash(left, right))
            levels.append(nxt)
            cur = nxt
        return levels

    def append(
        self,
        stage: str,
        payload: Any,
        *,
        actor: str = "system",
        metadata: dict[str, Any] | None = None,
        strict_stage: bool = False,
    ) -> dict[str, Any]:
        entry = super().append(
            stage,
            payload,
            actor=actor,
            metadata=metadata,
            strict_stage=strict_stage,
        )
        leaf = _merkle_leaf_hash(entry["entry_hash"])
        self._leaf_hashes.append(leaf)
        self._cached_root = self._build_levels(self._leaf_hashes)[-1][0]
        return entry

    def merkle_root(self) -> str:
        if not self._entries:
            return GENESIS_HASH
        return self._cached_root

    def merkle_proof(self, index: int) -> list[dict[str, str]]:
        if isinstance(index, bool) or not isinstance(index, int):
            raise IndexError("merkle_proof index must be an int")
        if index < 0 or index >= len(self._leaf_hashes):
            raise IndexError(f"merkle_proof index {index} out of range [0, {len(self._leaf_hashes)})")
        levels = self._build_levels(self._leaf_hashes)
        proof: list[dict[str, str]] = []
        pos = index
        for level in levels[:-1]:
            if pos % 2 == 0:
                sib_idx = pos + 1 if pos + 1 < len(level) else pos
                proof.append({"side": "right", "hash": level[sib_idx]})
            else:
                proof.append({"side": "left", "hash": level[pos - 1]})
            pos //= 2
        return proof

    @staticmethod
    def verify_merkle_proof(
        entry_hash: str,
        proof: Sequence[Mapping[str, str]],
        expected_root: str,
    ) -> bool:
        if not isinstance(entry_hash, str) or len(entry_hash) != 64:
            return False
        if not isinstance(expected_root, str) or len(expected_root) != 64:
            return False
        cur = _merkle_leaf_hash(entry_hash)
        for step in proof:
            if not isinstance(step, Mapping):
                return False
            side = step.get("side")
            sib = step.get("hash")
            if not isinstance(sib, str) or len(sib) != 64:
                return False
            if side == "right":
                cur = _merkle_node_hash(cur, sib)
            elif side == "left":
                cur = _merkle_node_hash(sib, cur)
            else:
                return False
        return hmac.compare_digest(cur, expected_root)

    def verify_integrity(self) -> bool:
        if not super().verify_integrity():
            return False
        if len(self._leaf_hashes) != len(self._entries):
            return False
        if not self._entries:
            return hmac.compare_digest(self._cached_root, GENESIS_HASH)
        computed_root = self._build_levels(
            [_merkle_leaf_hash(e["entry_hash"]) for e in self._entries]
        )[-1][0]
        if not hmac.compare_digest(computed_root, self._cached_root):
            return False
        for idx, entry in enumerate(self._entries):
            if not hmac.compare_digest(
                self._leaf_hashes[idx], _merkle_leaf_hash(entry["entry_hash"])
            ):
                return False
            proof = self.merkle_proof(idx)
            if not self.verify_merkle_proof(entry["entry_hash"], proof, self._cached_root):
                return False
        return True


def _verify_record_sha256(
    record: MeasurementRecord | EvidenceRecord | BeliefUpdateRecord | AdvisoryActionRecord,
) -> None:
    if isinstance(record, MeasurementRecord):
        expected = canonical_sha256(
            {
                "stage": record.stage,
                "domain": record.domain,
                "source_id": record.source_id,
                "payload": _freeze_copy(record.payload),
            }
        )
    elif isinstance(record, (EvidenceRecord, BeliefUpdateRecord)):
        expected = canonical_sha256(
            {
                "stage": record.stage,
                "domain": record.domain,
                "parent_sha256": record.parent_sha256,
                "payload": _freeze_copy(record.payload),
            }
        )
    elif isinstance(record, AdvisoryActionRecord):
        _validate_epistemic_gates(
            executed=record.executed,
            sentience_claimed=record.sentience_claimed,
            cure_claim=record.cure_claim,
            flight_control_authorized=record.flight_control_authorized,
            tokens_used=record.tokens_used,
        )
        expected = canonical_sha256(
            {
                "stage": record.stage,
                "domain": record.domain,
                "advisory_action": record.advisory_action,
                "parent_sha256": record.parent_sha256,
                "executed": False,
                "sentience_claimed": False,
                "cure_claim": False,
                "flight_control_authorized": False,
                "tokens_used": 0,
            }
        )
    else:
        raise ValueError("unsupported stage record type")

    if not isinstance(record.record_sha256, str) or not hmac.compare_digest(
        expected, record.record_sha256
    ):
        raise ValueError(f"{type(record).__name__} record_sha256 verification failed")


class OperationalPipeline:
    """Enforces sequential measurement -> evidence -> belief_update -> action provenance."""

    def __init__(self, domain: str) -> None:
        self.domain = _require_non_empty_str(domain, "domain")
        self.ledger = MerkleLedger()

    def record_measurement(
        self,
        payload: Any,
        *,
        source_id: str = "sensor",
    ) -> MeasurementRecord:
        rec = MeasurementRecord(domain=self.domain, payload=payload, source_id=source_id)
        self.ledger.append("measurement", rec.to_dict(), actor=source_id, strict_stage=True)
        return rec

    def derive_evidence(
        self,
        measurement: MeasurementRecord,
        payload: Any,
    ) -> EvidenceRecord:
        if not isinstance(measurement, MeasurementRecord):
            raise ValueError("derive_evidence requires a MeasurementRecord")
        if measurement.domain != self.domain:
            raise ValueError("measurement domain mismatch")
        _verify_record_sha256(measurement)
        if _normalized_content(payload) == _normalized_content(measurement.payload):
            raise ValueError("evidence payload cannot collapse to measurement payload")
        rec = EvidenceRecord(
            domain=self.domain,
            payload=payload,
            parent_sha256=measurement.record_sha256,
        )
        self.ledger.append("evidence", rec.to_dict(), actor="evidence_extractor", strict_stage=True)
        return rec

    def update_belief(
        self,
        evidence: EvidenceRecord,
        payload: Any,
    ) -> BeliefUpdateRecord:
        if not isinstance(evidence, EvidenceRecord):
            raise ValueError("update_belief requires an EvidenceRecord")
        if evidence.domain != self.domain:
            raise ValueError("evidence domain mismatch")
        _verify_record_sha256(evidence)
        if _normalized_content(payload) == _normalized_content(evidence.payload):
            raise ValueError("belief_update payload cannot collapse to evidence payload")
        rec = BeliefUpdateRecord(
            domain=self.domain,
            payload=payload,
            parent_sha256=evidence.record_sha256,
        )
        self.ledger.append("belief_update", rec.to_dict(), actor="belief_updater", strict_stage=True)
        return rec

    def propose_advisory_action(
        self,
        belief_update: BeliefUpdateRecord,
        advisory_action: str,
        *,
        cure_claim: bool = False,
        flight_control_authorized: bool = False,
    ) -> AdvisoryActionRecord:
        if not isinstance(belief_update, BeliefUpdateRecord):
            raise ValueError("propose_advisory_action requires a BeliefUpdateRecord")
        if belief_update.domain != self.domain:
            raise ValueError("belief_update domain mismatch")
        _verify_record_sha256(belief_update)
        rec = AdvisoryActionRecord(
            domain=self.domain,
            advisory_action=advisory_action,
            parent_sha256=belief_update.record_sha256,
            cure_claim=cure_claim,
            flight_control_authorized=flight_control_authorized,
        )
        self.ledger.append("action", rec.to_dict(), actor="advisory_gate", strict_stage=True)
        return rec

    def to_envelope(
        self,
        measurement: MeasurementRecord,
        evidence: EvidenceRecord,
        belief_update: BeliefUpdateRecord,
        action: AdvisoryActionRecord,
        *,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not (
            isinstance(measurement, MeasurementRecord)
            and isinstance(evidence, EvidenceRecord)
            and isinstance(belief_update, BeliefUpdateRecord)
            and isinstance(action, AdvisoryActionRecord)
        ):
            raise ValueError("to_envelope requires all four typed stage records")
        if (
            measurement.domain != self.domain
            or evidence.domain != self.domain
            or belief_update.domain != self.domain
            or action.domain != self.domain
        ):
            raise ValueError("stage record domain mismatch with pipeline domain")
        _verify_record_sha256(measurement)
        _verify_record_sha256(evidence)
        _verify_record_sha256(belief_update)
        _verify_record_sha256(action)
        if evidence.parent_sha256 != measurement.record_sha256:
            raise ValueError("evidence parent_sha256 does not link to measurement")
        if belief_update.parent_sha256 != evidence.record_sha256:
            raise ValueError("belief_update parent_sha256 does not link to evidence")
        if action.parent_sha256 != belief_update.record_sha256:
            raise ValueError("action parent_sha256 does not link to belief_update")
        merged_extra = dict(extra) if extra is not None else {}
        merged_extra.setdefault("audit_merkle_root", self.ledger.merkle_root())
        return make_epistemic_envelope(
            domain=self.domain,
            measurement=measurement.to_dict(),
            evidence=evidence.to_dict(),
            belief_update=belief_update.to_dict(),
            advisory_action=action.advisory_action,
            cure_claim=action.cure_claim,
            flight_control_authorized=action.flight_control_authorized,
            extra=merged_extra,
        )


__all__ = [
    "AdvisoryActionRecord",
    "AuditChain",
    "BeliefUpdateRecord",
    "EvidenceRecord",
    "GENESIS_HASH",
    "MeasurementRecord",
    "MerkleLedger",
    "OPERATIONAL_CONTRACT",
    "OperationalPipeline",
    "STAGES",
    "make_epistemic_envelope",
    "verify_epistemic_envelope",
]
