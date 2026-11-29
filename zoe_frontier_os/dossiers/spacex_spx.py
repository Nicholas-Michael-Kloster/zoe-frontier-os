"""SpaceX Frontier Dossier Toolkit (SPX-01..05)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import hashlib
import hmac
import math
import re
from typing import Any

from zoe_frontier_os.metacognition import (
    a_tau,
    bayer_4x4_braille_plate,
    canonical_sha256,
    causal_chiasm,
    normalize_dist,
    persistent_filtration_tomography,
)

from . import build_dossier_report, epistemic_flags

DOSSIER_SLUG = "spacex"
DISPLAY_NAME = "SpaceX"
ACCENT_HEX = "#5edaf0"
CATEGORY = "Aerospace & Telemetry"

PAST_WEIGHTS: dict[str, float] = {
    "chiasm_margin_ok": 0.17,
    "signed_hil_ok": 0.09,
    "gse_filtration": 0.11,
    "leo_206_buffered": 0.06,
    "braille_hud_ok": 0.02,
    "console_siloed": 0.24,
    "handover_drop": 0.17,
    "opaque_hud_only": 0.14,
}

FUTURE_WEIGHTS: dict[str, float] = {
    "chiasm_margin_ok": 0.25,
    "signed_hil_ok": 0.22,
    "gse_filtration": 0.19,
    "leo_206_buffered": 0.16,
    "braille_hud_ok": 0.13,
    "console_siloed": 0.02,
    "handover_drop": 0.02,
    "opaque_hud_only": 0.01,
}

TRAJECTORY_BIAS = 0.25
ROUTING_POLICY = (
    "Advisory-only (executed=False): A_0.14 < 3 -> highlight hold-point margin bottleneck; "
    "beam handover -> HTTP 206 ring buffer resume"
)

IMPROVEMENTS: tuple[dict[str, Any], ...] = (
    {
        "id": "SPX-01",
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Propulsion & Avionics Triage",
        "title": "Read-Only Superlevel-Set A_tau(p_t) Mode-Transition Chiasm Advisor",
        "short_title": "Countdown Chiasm Advisor",
        "deliverable": "CountdownChiasm-v1",
        "kpis": [
            {"metric": "Simulated multi-console triage time", "baseline": "38 s", "target": "21 s (-45%)"},
            {"metric": "Advisory compute latency per tick", "baseline": "n/a", "target": "< 5 ms @ 10 Hz"},
        ],
    },
    {
        "id": "SPX-02",
        "priority": "P0",
        "horizon": "Near-term (0-3 mo)",
        "domain": "HIL & Flight Provenance",
        "title": "SHA-256 Sealed HIL, Monte Carlo & Webcast Flight-Frame Provenance",
        "short_title": "SHA-256 HIL & Frame Seal",
        "deliverable": "FlightFrameSeal",
        "kpis": [
            {"metric": "Post-flight frame-to-telemetry verifiability", "baseline": "18% (OCR)", "target": "100% (SHA-256)"},
            {"metric": "Archive overhead per 15-min flight", "baseline": "n/a", "target": "~1.2 MB compressed"},
        ],
    },
    {
        "id": "SPX-03",
        "priority": "P1",
        "horizon": "Mid-term (3-6 mo)",
        "domain": "GSE Predictive Maintenance",
        "title": "Persistent Filtration GSE & Cryo Quick-Disconnect Drift Watch",
        "short_title": "GSE Cryo Filtration Watch",
        "deliverable": "CryoFiltrationWatch",
        "kpis": [
            {"metric": "Valve hysteresis early-warning lead", "baseline": "0 cycles", "target": ">= 3 cycles prior"},
            {"metric": "Unplanned pad-recycle valve holds", "baseline": "6.5%", "target": "<= 1.8%"},
        ],
    },
    {
        "id": "SPX-04",
        "priority": "P0",
        "horizon": "Mid-term (3-6 mo)",
        "domain": "Starlink Edge & Conjunctions",
        "title": "Starlink LEO Handover HTTP 206 Ring Buffer & Conjunction Explainability",
        "short_title": "LEO 206 Buffer + Conjunctions",
        "deliverable": "OrbitalHandoverBuffer + ConjunctionLedger",
        "kpis": [
            {"metric": "Telemetry packet loss across LEO handover", "baseline": "2.40%", "target": "< 0.05%"},
            {"metric": "Conjunction maneuver audit clarity", "baseline": "48%", "target": "94%"},
        ],
    },
    {
        "id": "SPX-05",
        "priority": "P1",
        "horizon": "Near-term (0-3 mo)",
        "domain": "Operator HUD & Accessibility",
        "title": "High-Contrast Dark-Observatory Anomaly HUD & 2x4 Braille Trajectory Plates",
        "short_title": "Anomaly HUD + Braille Flight",
        "deliverable": "BrailleTrajectory",
        "kpis": [
            {"metric": "Blind/low-vision flight milestone comprehension", "baseline": "5%", "target": "92%"},
            {"metric": "Braille plate bundle footprint", "baseline": "n/a", "target": "+12 KB / phase"},
        ],
    },
)

_ITEMS_BY_ID: dict[str, dict[str, Any]] = {
    str(item["id"]): item for item in IMPROVEMENTS
}


def resolve_improvement_id(item_id: str) -> dict[str, Any]:
    """Return canonical SPX-01..05 metadata dict or raise KeyError/ValueError."""
    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError("improvement ID must be a non-empty string")
    key = item_id.strip().upper()
    if key not in _ITEMS_BY_ID:
        raise KeyError(f"Unknown SPX improvement ID: {item_id!r}")
    return {**copy.deepcopy(_ITEMS_BY_ID[key]), **epistemic_flags()}


get_improvement = resolve_improvement_id
lookup_dossier_item = resolve_improvement_id
get_item = resolve_improvement_id


class CountdownChiasm:
    """SPX-01: Read-only >=3 consecutive frame Countdown Chiasm advisor (zero actuation)."""

    def __init__(self, *, min_consecutive_frames: int = 3, tau: float = 0.14) -> None:
        if isinstance(min_consecutive_frames, bool) or not isinstance(min_consecutive_frames, int) or min_consecutive_frames < 1:
            raise ValueError("min_consecutive_frames must be >= 1")
        self.min_consecutive_frames = min_consecutive_frames
        self.tau = float(tau)

    @staticmethod
    def _extract_dist(frame: Mapping[str, Any]) -> list[float]:
        if "sensor_dist" in frame:
            return normalize_dist(frame["sensor_dist"])
        lox = max(0.01, float(frame.get("lox_p", 0.5)))
        ch4 = max(0.01, float(frame.get("ch4_p", 0.5)))
        he = max(0.01, float(frame.get("he_p", 0.25)))
        tvc = max(0.01, float(frame.get("tvc_p", 0.25)))
        return normalize_dist([lox, ch4, he, tvc])

    def evaluate(
        self,
        frames: Sequence[Mapping[str, Any]],
        *,
        tau: float | None = None,
    ) -> dict[str, Any]:
        t = self.tau if tau is None else float(tau)
        if not frames:
            return {
                "alert": False,
                "abort_advised": False,
                "frame_count": 0,
                "max_consecutive_breaches": 0,
                "min_consecutive_frames": self.min_consecutive_frames,
                "reason": "no_telemetry_frames",
                **epistemic_flags(flight_control_authorized=False),
            }

        dists = [self._extract_dist(f) for f in frames]
        baseline = dists[0]
        consecutive = 0
        max_consecutive = 0
        last_chiasm: dict[str, Any] | None = None

        for frame, dist in zip(frames, dists):
            vol = a_tau(dist, t)
            ch = causal_chiasm(baseline, dist, tau=t, horizon=1)
            last_chiasm = ch
            lox_margin = float(frame.get("lox_margin", 0.5))
            ch4_margin = float(frame.get("ch4_margin", 0.5))
            breach = (
                bool(frame.get("anomaly", False))
                or vol <= 1
                or bool(ch["future_boxed_in"])
                or lox_margin < 0.14
                or ch4_margin < 0.14
            )
            if breach:
                consecutive += 1
                if consecutive > max_consecutive:
                    max_consecutive = consecutive
            else:
                consecutive = 0

        sufficient_frames = len(frames) >= self.min_consecutive_frames
        alert = sufficient_frames and (max_consecutive >= self.min_consecutive_frames)
        reason = (
            "sustained_margin_breach_advisory"
            if alert
            else ("insufficient_frames_for_persistence" if not sufficient_frames else "nominal_margins")
        )
        return {
            "alert": alert,
            "abort_advised": alert,
            "frame_count": len(frames),
            "max_consecutive_breaches": max_consecutive,
            "min_consecutive_frames": self.min_consecutive_frames,
            "tau": t,
            "reason": reason,
            "chiasm": last_chiasm,
            **epistemic_flags(flight_control_authorized=False),
        }

    assess = evaluate
    step = evaluate
    analyze = evaluate

    def __call__(self, frames: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        return self.evaluate(frames)


CountdownChiasmV1 = CountdownChiasm


def evaluate_countdown(frames: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return CountdownChiasm().evaluate(frames)


class FlightFrameSeal:
    """SPX-02: SHA-256 flight-frame and flight-software provenance sidecar."""

    _FIELDS: tuple[str, ...] = (
        "t_mission_s",
        "alt_km",
        "vel_km_s",
        "q_kpa",
        "stage_state",
        "flight_sw_sha256",
    )

    def seal_frame(self, frame: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(frame, Mapping):
            raise ValueError("frame must be a Mapping")
        body: dict[str, Any] = {}
        for key in self._FIELDS:
            if key not in frame:
                raise ValueError(f"flight frame missing required field {key!r}")
            body[key] = frame[key]
        frame_sha256 = canonical_sha256(body)
        return {
            **body,
            "frame_sha256": frame_sha256,
            **epistemic_flags(flight_control_authorized=False),
        }

    def verify_frame(self, sealed: Mapping[str, Any]) -> bool:
        if not isinstance(sealed, Mapping):
            return False
        actual = sealed.get("frame_sha256")
        if not isinstance(actual, str) or len(actual) != 64:
            return False
        try:
            body = {key: sealed[key] for key in self._FIELDS}
            expected = canonical_sha256(body)
        except (KeyError, ValueError):
            return False
        return hmac.compare_digest(expected, actual)


class CryoFiltrationWatch:
    """SPX-03: Persistent filtration watch over normalized LOX/CH4 valve & seal decay."""

    def analyze_cycles(
        self,
        episodes: Sequence[Sequence[float] | Mapping[str, float]],
        *,
        invariant_tau: float = 0.14,
    ) -> dict[str, Any]:
        tomo = persistent_filtration_tomography(episodes, invariant_tau=invariant_tau)
        eroded = list(tomo["transient_states"])
        early_warning = len(eroded) > 0
        return {
            "cycle_count": tomo["episode_count"],
            "invariant_tau": invariant_tau,
            "structural_invariants": list(tomo["structural_invariants"]),
            "eroded_states": eroded,
            "early_warning": early_warning,
            "persistence_scores": dict(tomo["persistence_scores"]),
            **epistemic_flags(flight_control_authorized=False),
        }


class OrbitalHandoverBuffer:
    """SPX-04: Byte-range HTTP 206 Partial Content ring buffer with SHA-256 checkpoints."""

    _RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")

    def __init__(self, data: bytes, *, chunk_size: int = 1024) -> None:
        if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
            raise ValueError("OrbitalHandoverBuffer requires non-empty bytes")
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive")
        self.data = bytes(data)
        self.chunk_size = chunk_size
        self.chunk_hashes = [
            hashlib.sha256(self.data[i : i + chunk_size]).hexdigest()
            for i in range(0, len(self.data), chunk_size)
        ]

    def read_range(self, range_header: str | None = None) -> tuple[int, dict[str, str], bytes]:
        total = len(self.data)
        full_sha = hashlib.sha256(self.data).hexdigest()
        if range_header is None or not range_header.strip():
            return (
                200,
                {
                    "Accept-Ranges": "bytes",
                    "Content-Length": str(total),
                    "X-Buffer-SHA256": full_sha,
                },
                self.data,
            )

        m = self._RANGE_RE.match(range_header.strip())
        if not m:
            return (416, {"Accept-Ranges": "bytes", "Content-Range": f"bytes */{total}"}, b"")
        start_s, end_s = m.groups()
        if start_s == "" and end_s == "":
            return (416, {"Accept-Ranges": "bytes", "Content-Range": f"bytes */{total}"}, b"")

        if start_s == "":
            suffix = int(end_s)
            if suffix <= 0:
                return (416, {"Accept-Ranges": "bytes", "Content-Range": f"bytes */{total}"}, b"")
            start = max(0, total - suffix)
            end = total - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else total - 1
            if start >= total or end < start:
                return (416, {"Accept-Ranges": "bytes", "Content-Range": f"bytes */{total}"}, b"")
            end = min(end, total - 1)

        chunk = self.data[start : end + 1]
        chunk_sha = hashlib.sha256(chunk).hexdigest()
        return (
            206,
            {
                "Accept-Ranges": "bytes",
                "Content-Range": f"bytes {start}-{end}/{total}",
                "Content-Length": str(len(chunk)),
                "X-Range-SHA256": chunk_sha,
            },
            chunk,
        )


class ConjunctionLedger:
    """SPX-04: Explainable non-actuating orbital conjunction assessment ledger."""

    def __init__(self) -> None:
        self._records: list[dict[str, Any]] = []

    def record_assessment(
        self,
        *,
        object_id: str,
        ephemeris_uncertainty_km: float,
        miss_distance_km: float,
        delta_v_mps: float,
        rationale: str,
    ) -> dict[str, Any]:
        for name, val in (
            ("ephemeris_uncertainty_km", ephemeris_uncertainty_km),
            ("miss_distance_km", miss_distance_km),
            ("delta_v_mps", delta_v_mps),
        ):
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
                raise ValueError(f"{name} must be finite")
        entry = {
            "object_id": str(object_id),
            "ephemeris_uncertainty_km": float(ephemeris_uncertainty_km),
            "miss_distance_km": float(miss_distance_km),
            "delta_v_mps": float(delta_v_mps),
            "rationale": str(rationale),
            **epistemic_flags(flight_control_authorized=False),
        }
        entry["entry_sha256"] = canonical_sha256(entry)
        self._records.append(entry)
        return copy.deepcopy(entry)


class BrailleTrajectory:
    """SPX-05: Dark-observatory WCAG >= 7:1 HUD & 72-column 2x4 Braille trajectory plates."""

    DARK_OBSERVATORY_PALETTE: dict[str, str] = {
        "background": "#0b0f17",
        "primary_cyan": "#5edaf0",
        "warning_gold": "#f2c45c",
        "alert_ruby": "#f46a7e",
        "wcag_contrast_min": "7.0:1",
    }

    def render_trajectory(
        self,
        matrix: Sequence[Sequence[float]],
        *,
        milestones: Sequence[str] = ("Max-Q", "MECO", "Entry Burn", "Catch"),
        cols: int = 72,
    ) -> dict[str, Any]:
        rows = bayer_4x4_braille_plate(matrix, cols=cols)
        plate_sha256 = canonical_sha256({"cols": cols, "milestones": list(milestones), "rows": rows})
        return {
            "cols": cols,
            "row_count": len(rows),
            "milestones": list(milestones),
            "palette": dict(self.DARK_OBSERVATORY_PALETTE),
            "braille_rows": rows,
            "plate_sha256": plate_sha256,
            **epistemic_flags(flight_control_authorized=False),
        }


def run_demo() -> dict[str, Any]:
    """Run offline self-contained verification across SPX-01..05."""
    cd = CountdownChiasm(min_consecutive_frames=3).evaluate(
        [
            {"frame_id": 1, "lox_p": 0.99, "ch4_p": 0.99, "sensor_dist": [0.7, 0.2, 0.1, 0.0]},
            {"frame_id": 2, "lox_p": 0.98, "ch4_p": 0.98, "sensor_dist": [0.68, 0.22, 0.1, 0.0]},
        ]
    )
    frame_seal = FlightFrameSeal().seal_frame(
        {
            "t_mission_s": 72.4,
            "alt_km": 14.2,
            "vel_km_s": 0.45,
            "q_kpa": 31.8,
            "stage_state": "max_q",
            "flight_sw_sha256": "a" * 64,
        }
    )
    cryo = CryoFiltrationWatch().analyze_cycles(
        [
            {"valve_seal": 0.55, "helium_purge": 0.30, "hysteresis": 0.15},
            {"valve_seal": 0.50, "helium_purge": 0.35, "hysteresis": 0.15},
            {"valve_seal": 0.45, "helium_purge": 0.40, "hysteresis": 0.15},
        ],
        invariant_tau=0.14,
    )
    buf = OrbitalHandoverBuffer(b"STARLINK_TELEMETRY_CHUNK_" * 64, chunk_size=256)
    status_206, headers_206, slice_206 = buf.read_range("bytes=0-127")
    conj = ConjunctionLedger().record_assessment(
        object_id="DEB-4041",
        ephemeris_uncertainty_km=0.18,
        miss_distance_km=2.45,
        delta_v_mps=0.32,
        rationale="Advisory conjunction avoidance option logged; zero autonomous actuation.",
    )
    traj_mat = [[1.0 if abs(r - (11 - c // 2)) <= 1 else 0.05 for c in range(24)] for r in range(12)]
    braille_traj = BrailleTrajectory().render_trajectory(traj_mat)

    return build_dossier_report(
        slug=DOSSIER_SLUG,
        display_name=DISPLAY_NAME,
        accent_hex=ACCENT_HEX,
        category=CATEGORY,
        improvements=IMPROVEMENTS,
        past_weights=PAST_WEIGHTS,
        future_weights=FUTURE_WEIGHTS,
        trajectory_bias=TRAJECTORY_BIAS,
        domain="spacex_spx",
        advisory_action="log_read_only_countdown_and_handover_advisory",
        routing_policy=ROUTING_POLICY,
        component_results={
            "SPX-01": cd,
            "SPX-02": frame_seal,
            "SPX-03": cryo,
            "SPX-04": {
                "http_status": status_206,
                "content_range": headers_206.get("Content-Range"),
                "slice_len": len(slice_206),
                "conjunction": conj,
                **epistemic_flags(flight_control_authorized=False),
            },
            "SPX-05": braille_traj,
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
    "BrailleTrajectory",
    "ConjunctionLedger",
    "CountdownChiasm",
    "CountdownChiasmV1",
    "CryoFiltrationWatch",
    "FlightFrameSeal",
    "OrbitalHandoverBuffer",
    "evaluate_countdown",
    "get_improvement",
    "get_item",
    "lookup_dossier_item",
    "resolve_improvement_id",
    "run_demo",
]
