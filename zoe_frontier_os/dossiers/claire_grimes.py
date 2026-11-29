"""Claire (aka Grimes) Frontier Creator Dossier Toolkit (CLAIRE-01..05 / GRIMES-01..05)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import hashlib
import html
import math
from typing import Any

from zoe_frontier_os.metacognition import (
    bayer_4x4_braille_plate,
    canonical_sha256,
    causal_chiasm,
    normalize_dist,
    quartic_purity_m4,
    shannon_h1,
)

from . import build_dossier_report, epistemic_flags

DOSSIER_SLUG = "claire-grimes"
DISPLAY_NAME = "Claire (aka Grimes)"
ACCENT_HEX = "#c896ff"
CATEGORY = "Creative & Audio"

PAST_WEIGHTS: dict[str, float] = {
    "elf_stem_sealed": 0.09,
    "shadow_clk_sync": 0.11,
    "lore_dag_saved": 0.07,
    "cymatic_braille": 0.03,
    "royalty_split_ok": 0.13,
    "lost_attribution": 0.24,
    "midi_xrun_stall": 0.16,
    "patch_ephemeral": 0.17,
}

FUTURE_WEIGHTS: dict[str, float] = {
    "elf_stem_sealed": 0.27,
    "shadow_clk_sync": 0.24,
    "lore_dag_saved": 0.19,
    "cymatic_braille": 0.14,
    "royalty_split_ok": 0.11,
    "lost_attribution": 0.02,
    "midi_xrun_stall": 0.01,
    "patch_ephemeral": 0.02,
}

TRAJECTORY_BIAS = 0.05
ROUTING_POLICY = (
    "midi_xrun_stall > tau or chiasm_shift < 0 -> bar-quantized crossfade to shadow stem deck; "
    "export -> ElfProvenance-v1 + CymaticBraille"
)

IMPROVEMENTS: tuple[dict[str, Any], ...] = (
    {
        "id": "GRIMES-01",
        "alias_id": "CLAIRE-01",
        "canonical_aliases": ["CLAIRE-01", "GRIMES-01"],
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Voice & Stem Provenance",
        "title": "Cryptographic Elf.Tech Voice Provenance & 50/50 Consent Licensing Registry",
        "short_title": "Elf.Tech Stem Provenance",
        "deliverable": "ElfProvenance-v1",
        "kpis": [
            {"metric": "Remix / transcode stem attribution recovery", "baseline": "31%", "target": "95%"},
            {"metric": "Sidecar & export overhead", "baseline": "n/a", "target": "+4.2 KB / +0.8% CPU"},
        ],
    },
    {
        "id": "GRIMES-02",
        "alias_id": "CLAIRE-02",
        "canonical_aliases": ["CLAIRE-02", "GRIMES-02"],
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Live Stage & DMX Failover",
        "title": "Offline-First Stage Visuals & Bar-Quantized Modular Failover (StageChiasm-Sync)",
        "short_title": "StageChiasm Live Failover",
        "deliverable": "StageChiasm-Sync",
        "kpis": [
            {"metric": "Live modular/VST catastrophic dead-air risk", "baseline": "8.5%", "target": "< 0.3%"},
            {"metric": "Cloud dependency latency during show", "baseline": "120-400 ms", "target": "0 ms (local)"},
        ],
    },
    {
        "id": "GRIMES-03",
        "alias_id": "CLAIRE-03",
        "canonical_aliases": ["CLAIRE-03", "GRIMES-03"],
        "priority": "P1",
        "horizon": "Mid-term (3-6 mo)",
        "domain": "Synesthetic Archival Preservation",
        "title": "Archival Lore, Score & 2x4 Braille Cymatics Preservation Vault",
        "short_title": "Braille Cymatics Vault",
        "deliverable": "CymaticBraille-v1",
        "kpis": [
            {"metric": "Offline tactile/screen-reader sonic score access", "baseline": "0%", "target": "93%"},
            {"metric": "Tactile score bundle size per track", "baseline": "n/a", "target": "~35 KB"},
        ],
    },
    {
        "id": "GRIMES-04",
        "alias_id": "CLAIRE-04",
        "canonical_aliases": ["CLAIRE-04", "GRIMES-04"],
        "priority": "P1",
        "horizon": "Mid-term (3-6 mo)",
        "domain": "Fan Co-Creation Sandbox",
        "title": "Provenance-Tagged Fan Co-Creation Sandbox (LoreCoCreate-Gate)",
        "short_title": "Fan Co-Creation Sandbox",
        "deliverable": "LoreCoCreate-Gate",
        "kpis": [
            {"metric": "Canonical vs. remix lineage clarity", "baseline": "41%", "target": "99%"},
            {"metric": "Metadata lookup latency", "baseline": "n/a", "target": "< 10 ms offline"},
        ],
    },
    {
        "id": "GRIMES-05",
        "alias_id": "CLAIRE-05",
        "canonical_aliases": ["CLAIRE-05", "GRIMES-05"],
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Studio Flow Capture",
        "title": "Single-Take Studio Flow Capture & Immutable Patch DAG (LoreVault-DAG)",
        "short_title": "Single-Take Patch DAG",
        "deliverable": "LoreVault-DAG",
        "kpis": [
            {"metric": "Post-migration session reconstruction time", "baseline": "240 min", "target": "<= 4 min"},
            {"metric": "Creative flow interruption popups", "baseline": "4.2 / session", "target": "0"},
        ],
    },
)

ALIAS_MAP: dict[str, dict[str, Any]] = {}
for _item in IMPROVEMENTS:
    ALIAS_MAP[str(_item["id"])] = _item
    ALIAS_MAP[str(_item["alias_id"])] = _item


def resolve_improvement_id(item_id: str) -> dict[str, Any]:
    """Resolve CLAIRE-01..05 or GRIMES-01..05 to identical canonical item payloads."""
    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError("improvement ID must be a non-empty string")
    key = item_id.strip().upper()
    if key not in ALIAS_MAP:
        raise KeyError(f"Unknown CLAIRE/GRIMES improvement ID: {item_id!r}")
    return {**copy.deepcopy(ALIAS_MAP[key]), **epistemic_flags()}


get_improvement = resolve_improvement_id
lookup_dossier_item = resolve_improvement_id
get_item = resolve_improvement_id


class ElfProvenance:
    """CLAIRE-01 / GRIMES-01: Elf.Tech dual-layer StemManifest & 50/50 split provenance."""

    @staticmethod
    def _chromaprint_signature(payload: bytes) -> str:
        bins = [0] * 16
        for b in payload:
            bins[b >> 4] += 1
        norm = normalize_dist([float(c) + 1.0 for c in bins])
        quantized = [round(v, 3) for v in norm]
        return canonical_sha256({"chromaprint_bins": quantized})

    def create_manifest(
        self,
        dry_vocal_bytes: bytes,
        inst_bytes: bytes,
        *,
        split_pct: tuple[int, int] = (50, 50),
        license_uri: str = "elf-tech://consent/50-50",
    ) -> dict[str, Any]:
        if not dry_vocal_bytes or not inst_bytes:
            raise ValueError("dry_vocal_bytes and inst_bytes must be non-empty")
        if len(split_pct) != 2 or sum(split_pct) != 100 or any(p < 0 for p in split_pct):
            raise ValueError("split_pct must be two non-negative ints summing to 100")
        vocal_sha = hashlib.sha256(dry_vocal_bytes).hexdigest()
        inst_sha = hashlib.sha256(inst_bytes).hexdigest()
        chromaprint = self._chromaprint_signature(dry_vocal_bytes + inst_bytes)
        manifest = {
            "dry_vocal_sha256": vocal_sha,
            "instrumental_sha256": inst_sha,
            "split_pct": list(split_pct),
            "license_uri": license_uri,
            "chromaprint_sha256": chromaprint,
            **epistemic_flags(),
        }
        manifest["manifest_sha256"] = canonical_sha256(manifest)
        return manifest


ElfProvenanceV1 = ElfProvenance


class StageChiasmSync:
    """CLAIRE-02 / GRIMES-02: Offline spectral A_tau DMX/OSC sync & bar-quantized shadow failover."""

    def evaluate_sync(
        self,
        past_spectrum: Sequence[float] | Mapping[str, float],
        future_spectrum: Sequence[float] | Mapping[str, float],
        *,
        jitter_ms: float = 0.0,
        xrun_count: int = 0,
        tau: float = 0.10,
        jitter_threshold_ms: float = 8.0,
    ) -> dict[str, Any]:
        if isinstance(jitter_ms, bool) or not isinstance(jitter_ms, (int, float)) or not math.isfinite(float(jitter_ms)) or jitter_ms < 0:
            raise ValueError("jitter_ms must be finite and >= 0")
        if isinstance(xrun_count, bool) or not isinstance(xrun_count, int) or xrun_count < 0:
            raise ValueError("xrun_count must be a non-negative integer")
        chiasm = causal_chiasm(past_spectrum, future_spectrum, tau=tau, horizon=1)
        crossfade_advised = (
            float(jitter_ms) > float(jitter_threshold_ms)
            or xrun_count > 0
            or int(chiasm["chiasm_shift"]) < 0
        )
        return {
            "active_spectral_bands": int(chiasm["future_a_tau"]),
            "chiasm_shift": int(chiasm["chiasm_shift"]),
            "jitter_ms": float(jitter_ms),
            "xrun_count": xrun_count,
            "shadow_crossfade_advised": crossfade_advised,
            "quantization": "bar_boundary",
            "cloud_latency_ms": 0,
            "osc_dmx_local": True,
            "chiasm": chiasm,
            **epistemic_flags(),
        }


class CymaticBraille:
    """CLAIRE-03 / GRIMES-03: Framed archival SVG & 72-column 2x4 Braille cymatic tactile score."""

    def render_score(
        self,
        spectral_matrix: Sequence[Sequence[float]],
        dist: Sequence[float] | Mapping[str, float],
        *,
        cols: int = 72,
        dilate: bool = False,
        title: str = "Cymatic Braille Score",
    ) -> dict[str, Any]:
        norm = normalize_dist(dist)
        vals = list(norm.values()) if isinstance(norm, dict) else list(norm)
        h1_bits = shannon_h1(vals)
        m4_purity = quartic_purity_m4(vals)
        rows = bayer_4x4_braille_plate(spectral_matrix, cols=cols, dilate=dilate)

        total_cells = len(rows) * cols * 8
        lit_dots = sum(
            (ord(ch) - 0x2800).bit_count()
            for row in rows
            for ch in row
        )
        dot_density = lit_dots / float(total_cells) if total_cells > 0 else 0.0

        safe_title = html.escape(title)
        circles: list[str] = []
        r_count = len(spectral_matrix)
        c_count = len(spectral_matrix[0])
        for ri, row in enumerate(spectral_matrix):
            for ci, val in enumerate(row):
                if float(val) > 0.25:
                    cx = 24 + int((ci + 0.5) * (352 / max(1, c_count)))
                    cy = 28 + int((ri + 0.5) * (144 / max(1, r_count)))
                    rad = max(2, min(8, int(round(float(val) * 7.0))))
                    circles.append(f'<circle cx="{cx}" cy="{cy}" r="{rad}" fill="#c896ff" opacity="0.85"/>')
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200" role="img" aria-label="{safe_title}">'
            f'<rect width="400" height="200" fill="#0b0f17" stroke="#c896ff" stroke-width="2"/>'
            + "".join(circles)
            + "</svg>"
        )
        svg_no_ns = svg.replace('xmlns="http://www.w3.org/2000/svg"', "")
        return {
            "title": title,
            "cols": cols,
            "row_count": len(rows),
            "braille_rows": rows,
            "dot_density": round(dot_density, 6),
            "h1_bits": round(h1_bits, 6),
            "m4_purity": round(m4_purity, 6),
            "svg": svg,
            "zero_cdn": ("http://" not in svg_no_ns and "https://" not in svg_no_ns),
            **epistemic_flags(),
        }


CymaticBrailleV1 = CymaticBraille


class LoreCoCreateGate:
    """CLAIRE-04 / GRIMES-04: Canonical master vs community derivative remix lineage graph."""

    VALID_TYPES: frozenset[str] = frozenset({"canonical_master", "community_derivative"})

    def __init__(self) -> None:
        self._nodes: dict[str, dict[str, Any]] = {}

    def register_node(
        self,
        node_id: str,
        node_type: str,
        content_sha256: str,
        *,
        parent_id: str | None = None,
        license_tag: str = "50-50-open",
    ) -> dict[str, Any]:
        if not isinstance(node_id, str) or not node_id.strip():
            raise ValueError("node_id must be a non-empty string")
        if node_type not in self.VALID_TYPES:
            raise ValueError(f"node_type must be one of {sorted(self.VALID_TYPES)}")
        if node_type == "canonical_master" and parent_id is not None:
            raise ValueError("canonical_master cannot have a parent_id")
        if node_type == "community_derivative":
            if parent_id is None or parent_id not in self._nodes:
                raise ValueError("community_derivative requires an existing parent_id")
        node = {
            "node_id": node_id,
            "node_type": node_type,
            "parent_id": parent_id,
            "content_sha256": content_sha256,
            "license_tag": license_tag,
            **epistemic_flags(),
        }
        self._nodes[node_id] = node
        return copy.deepcopy(node)

    def trace_lineage(self, node_id: str) -> dict[str, Any]:
        if node_id not in self._nodes:
            raise KeyError(f"Unknown lore node: {node_id!r}")
        chain: list[dict[str, Any]] = []
        cur_id: str | None = node_id
        visited: set[str] = set()
        while cur_id is not None:
            if cur_id in visited:
                raise ValueError("cycle detected in lore lineage")
            visited.add(cur_id)
            node = self._nodes[cur_id]
            chain.append(copy.deepcopy(node))
            cur_id = node["parent_id"]
        chain.reverse()
        return {
            "node_id": node_id,
            "root_master_id": chain[0]["node_id"],
            "generation_depth": len(chain) - 1,
            "ancestor_chain": chain,
            **epistemic_flags(),
        }


class LoreVaultDAG:
    """CLAIRE-05 / GRIMES-05: Silent single-take flow-capture indexer & A/B state restorer."""

    def __init__(self) -> None:
        self._takes: dict[str, dict[str, Any]] = {}
        self._chunks: dict[str, bytes] = {}

    def capture_take(
        self,
        take_id: str,
        *,
        stem_bytes: bytes,
        bpm: float,
        musical_key: str,
        cc_curve: Sequence[float],
        preset: Mapping[str, Any],
    ) -> dict[str, Any]:
        if not isinstance(take_id, str) or not take_id.strip():
            raise ValueError("take_id must be non-empty")
        if not stem_bytes:
            raise ValueError("stem_bytes must be non-empty")
        stem_sha = hashlib.sha256(stem_bytes).hexdigest()
        self._chunks[stem_sha] = bytes(stem_bytes)
        record = {
            "take_id": take_id,
            "stem_sha256": stem_sha,
            "bpm": float(bpm),
            "musical_key": str(musical_key),
            "cc_curve": [float(x) for x in cc_curve],
            "preset": copy.deepcopy(dict(preset)),
            "ui_popups": 0,
            **epistemic_flags(),
        }
        record["take_sha256"] = canonical_sha256(record)
        self._takes[take_id] = record
        return copy.deepcopy(record)

    def restore_take(self, take_id: str) -> dict[str, Any]:
        if take_id not in self._takes:
            raise KeyError(f"Unknown take_id: {take_id!r}")
        rec = copy.deepcopy(self._takes[take_id])
        rec["restored_byte_length"] = len(self._chunks[rec["stem_sha256"]])
        return rec


def run_demo() -> dict[str, Any]:
    """Run offline self-contained verification across CLAIRE-01..05 / GRIMES-01..05."""
    elf = ElfProvenance().create_manifest(b"ELF_DRY_VOCAL_V1" * 16, b"ELF_INSTRUMENTAL_V1" * 16)
    stage = StageChiasmSync().evaluate_sync(
        [0.45, 0.30, 0.15, 0.10],
        [0.42, 0.33, 0.15, 0.10],
        jitter_ms=2.4,
        xrun_count=0,
    )
    cymatic_mat = [
        [
            max(0.0, min(1.0, 0.06 + 0.45 * (0.5 + 0.5 * math.sin(r * 0.55) * math.cos(c * 0.40)) ** 3))
            for c in range(48)
        ]
        for r in range(24)
    ]
    cymatic = CymaticBraille().render_score(
        cymatic_mat,
        [0.36, 0.28, 0.21, 0.15],
    )
    cocreate = LoreCoCreateGate()
    cocreate.register_node("master_v1", "canonical_master", elf["dry_vocal_sha256"])
    cocreate.register_node(
        "remix_gen1",
        "community_derivative",
        canonical_sha256({"remix": 1}),
        parent_id="master_v1",
    )
    lineage = cocreate.trace_lineage("remix_gen1")

    vault = LoreVaultDAG()
    take = vault.capture_take(
        "take_01",
        stem_bytes=b"SINGLE_TAKE_STEM_CHUNK" * 8,
        bpm=124.0,
        musical_key="F#m",
        cc_curve=[0.1, 0.45, 0.85, 0.6],
        preset={"osc": "saw", "cutoff_hz": 1420},
    )
    restored = vault.restore_take("take_01")

    return build_dossier_report(
        slug=DOSSIER_SLUG,
        display_name=DISPLAY_NAME,
        accent_hex=ACCENT_HEX,
        category=CATEGORY,
        improvements=IMPROVEMENTS,
        past_weights=PAST_WEIGHTS,
        future_weights=FUTURE_WEIGHTS,
        trajectory_bias=TRAJECTORY_BIAS,
        domain="claire_grimes",
        advisory_action="seal_elf_stem_provenance_and_cymatic_braille_archive",
        routing_policy=ROUTING_POLICY,
        component_results={
            "GRIMES-01": elf,
            "GRIMES-02": stage,
            "GRIMES-03": cymatic,
            "GRIMES-04": lineage,
            "GRIMES-05": {"captured": take, "restored": restored, **epistemic_flags()},
        },
    )


__all__ = [
    "ACCENT_HEX",
    "ALIAS_MAP",
    "CATEGORY",
    "DISPLAY_NAME",
    "DOSSIER_SLUG",
    "FUTURE_WEIGHTS",
    "IMPROVEMENTS",
    "PAST_WEIGHTS",
    "ROUTING_POLICY",
    "TRAJECTORY_BIAS",
    "CymaticBraille",
    "CymaticBrailleV1",
    "ElfProvenance",
    "ElfProvenanceV1",
    "LoreCoCreateGate",
    "LoreVaultDAG",
    "StageChiasmSync",
    "get_improvement",
    "get_item",
    "lookup_dossier_item",
    "resolve_improvement_id",
    "run_demo",
]
