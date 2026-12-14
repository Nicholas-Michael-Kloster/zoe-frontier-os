"""Unit & adversarial tests for Milestone M1 - Metacognition Core, Theorem 15 & Invariants."""

from __future__ import annotations

import json
import math
import os
import pathlib
import random
from types import MappingProxyType, SimpleNamespace
import tempfile
import unittest

from zoe_frontier_os.docs_library.verify_invariants import (
    validate_epistemic_payload,
    verify_invariants,
)
import zoe_frontier_os.metacognition as metacog
from zoe_frontier_os.metacognition import (
    BAYER_4X4,
    CONTRACT,
    DEFAULT_STATES,
    DEFAULT_THRESHOLDS,
    DOT_BITS,
    FIELDGLASS_CONTRACT,
    GENESIS_HASH,
    OPERATIONAL_CONTRACT,
    STAGES,
    THEOREM15_CONTRACT,
    TONAL_STATES,
    AdvisoryActionRecord,
    AuditChain,
    BeliefUpdateRecord,
    EvidenceRecord,
    MeasurementRecord,
    MerkleLedger,
    OperationalPipeline,
    a_tau,
    accessible_set,
    bayer_4x4_braille_plate,
    canonical_sha256,
    causal_chiasm,
    deepseek_offline_adapter,
    evaluate_multi_model_consensus,
    gemma_offline_adapter,
    make_epistemic_envelope,
    normalize_dist,
    persistent_filtration_tomography,
    quartic_purity_m4,
    relative_entropy_bits,
    renyi_h2,
    shannon_h1,
    theorem15_consensus,
    verify_epistemic_envelope,
)


class _IsolatedEnvMixin:
    """Provides a hermetic temporary environment for each test case."""

    def setUp(self) -> None:
        super().setUp()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmpdir.name)
        self._env_backup = os.environ.copy()
        overrides = {
            "HOME": str(self.tmp / "home"),
            "HONEYCOMB_CONFIG_DIR": str(self.tmp / "config"),
            "HONEYCOMB_REGISTRY_PATH": str(self.tmp / "config" / "honeycomb_rooms.json"),
            "HONEYCOMB_ROUNDTABLES_DIR": str(self.tmp / "roundtables"),
            "ZOE_FRONTIER_HOME": str(self.tmp / "workspace"),
            "ZOE_FRONTIER_STATE_DIR": str(self.tmp / "state"),
            "ZOE_FRONTIER_SCRAP_DIR": str(self.tmp / "scrap"),
            "ZOE_FRONTIER_SNAPSHOT_DIR": str(self.tmp / "snapshots"),
        }
        for key, val in overrides.items():
            pathlib.Path(val).parent.mkdir(parents=True, exist_ok=True)
            if key != "HONEYCOMB_REGISTRY_PATH":
                pathlib.Path(val).mkdir(parents=True, exist_ok=True)
            os.environ[key] = val

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._env_backup)
        self._tmpdir.cleanup()
        super().tearDown()


class TestVerifyInvariantsExtensionM10(_IsolatedEnvMixin, unittest.TestCase):
    def test_backward_compatible_and_strict_epistemic_gates(self) -> None:
        # Legacy 3-key payload omitting cure_claim and flight_control_authorized
        self.assertTrue(
            validate_epistemic_payload(
                {"sentience_claimed": False, "tokens_used": 0, "executed": False}
            )
        )
        # Explicit False gates pass
        self.assertTrue(
            validate_epistemic_payload(
                {
                    "sentience_claimed": False,
                    "tokens_used": 0,
                    "executed": False,
                    "cure_claim": False,
                    "flight_control_authorized": False,
                }
            )
        )
        # Object attribute validation works identically
        self.assertTrue(
            validate_epistemic_payload(
                SimpleNamespace(
                    sentience_claimed=False,
                    tokens_used=0,
                    executed=False,
                    cure_claim=False,
                    flight_control_authorized=False,
                )
            )
        )

        # Any present value other than literal False must fail
        for bad_val in (True, None, 0, 1, "false", []):
            self.assertFalse(
                validate_epistemic_payload(
                    {
                        "sentience_claimed": False,
                        "tokens_used": 0,
                        "executed": False,
                        "cure_claim": bad_val,
                    }
                )
            )
            self.assertFalse(
                validate_epistemic_payload(
                    {
                        "sentience_claimed": False,
                        "tokens_used": 0,
                        "executed": False,
                        "flight_control_authorized": bad_val,
                    }
                )
            )
            self.assertFalse(
                validate_epistemic_payload(
                    SimpleNamespace(
                        sentience_claimed=False,
                        tokens_used=0,
                        executed=False,
                        cure_claim=bad_val,
                    )
                )
            )

    def test_verify_invariants_report_fields_and_epistemic_rejection(self) -> None:
        pkg_root = pathlib.Path(__file__).resolve().parents[1]
        rep = verify_invariants(pkg_root, check_external=False)
        self.assertIs(rep["passed"], True, f"Unexpected violations: {rep['violations']}")
        self.assertIs(rep["executed"], False)
        self.assertIs(rep["sentience_claimed"], False)
        self.assertIs(rep["cure_claim"], False)
        self.assertIs(rep["flight_control_authorized"], False)
        self.assertEqual(rep["tokens_used"], 0)
        self.assertTrue(validate_epistemic_payload(rep))

        rep_missing = verify_invariants(self.tmp / "does_not_exist", check_external=False)
        self.assertIs(rep_missing["passed"], False)
        self.assertIs(rep_missing["cure_claim"], False)
        self.assertIs(rep_missing["flight_control_authorized"], False)

        pkg_clean = self.tmp / "pkg_clean"
        pkg_clean.mkdir()
        (pkg_clean / "__init__.py").write_text("", encoding="utf-8")
        rep_bad_cure = verify_invariants(
            pkg_clean,
            epistemic={
                "sentience_claimed": False,
                "tokens_used": 0,
                "executed": False,
                "cure_claim": True,
            },
            check_external=False,
        )
        self.assertIs(rep_bad_cure["passed"], False)

        rep_bad_flight = verify_invariants(
            pkg_clean,
            epistemic={
                "sentience_claimed": False,
                "tokens_used": 0,
                "executed": False,
                "flight_control_authorized": True,
            },
            check_external=False,
        )
        self.assertIs(rep_bad_flight["passed"], False)

    def test_tokens_used_int_subclass_rejected_and_mapping_proxy_accepted(self) -> None:
        class EvilInt(int):
            def __eq__(self, other: object) -> bool:
                return True

            def __ne__(self, other: object) -> bool:
                return False

        evil = EvilInt(999)
        self.assertFalse(
            validate_epistemic_payload(
                {"sentience_claimed": False, "tokens_used": evil, "executed": False}
            )
        )
        self.assertFalse(
            validate_epistemic_payload(
                MappingProxyType(
                    {"sentience_claimed": False, "tokens_used": evil, "executed": False}
                )
            )
        )
        self.assertFalse(
            validate_epistemic_payload(
                SimpleNamespace(sentience_claimed=False, tokens_used=evil, executed=False)
            )
        )

        # Read-only MappingProxyType with valid epistemic invariants must be accepted
        self.assertTrue(
            validate_epistemic_payload(
                MappingProxyType(
                    {
                        "sentience_claimed": False,
                        "tokens_used": 0,
                        "executed": False,
                        "cure_claim": False,
                        "flight_control_authorized": False,
                    }
                )
            )
        )
        self.assertFalse(
            validate_epistemic_payload(
                MappingProxyType(
                    {
                        "sentience_claimed": False,
                        "tokens_used": 0,
                        "executed": False,
                        "cure_claim": True,
                    }
                )
            )
        )


class TestATPCoreM10(_IsolatedEnvMixin, unittest.TestCase):
    def test_normalize_and_superlevel_sets(self) -> None:
        seq_norm = normalize_dist([1.0, 2.0, 1.0])
        self.assertIsInstance(seq_norm, list)
        self.assertAlmostEqual(sum(seq_norm), 1.0, places=15)
        self.assertEqual(seq_norm, [0.25, 0.5, 0.25])

        map_norm = normalize_dist({"b": 3.0, "a": 1.0})
        self.assertIsInstance(map_norm, dict)
        self.assertAlmostEqual(sum(map_norm.values()), 1.0, places=15)
        self.assertEqual(map_norm, {"b": 0.75, "a": 0.25})

        # Strict > boundary: p == tau is excluded
        self.assertEqual(a_tau([0.10, 0.100001, 0.50], 0.10), 2)
        self.assertEqual(a_tau({"x": 0.10, "y": 0.20}, 0.10), 1)
        self.assertEqual(a_tau([], 0.10), 0)
        self.assertEqual(a_tau({}, 0.10), 0)

        self.assertEqual(accessible_set([0.10, 0.40, 0.50], 0.10), [1, 2])
        self.assertEqual(accessible_set({"zeta": 0.50, "alpha": 0.40, "mid": 0.10}, 0.10), ["alpha", "zeta"])

    def test_entropies_purity_and_kl_divergence(self) -> None:
        u4 = [0.25, 0.25, 0.25, 0.25]
        self.assertAlmostEqual(shannon_h1(u4), 2.0, places=12)
        self.assertAlmostEqual(shannon_h1([1.0, 0.0]), 0.0, places=12)
        self.assertEqual(shannon_h1([]), 0.0)
        self.assertAlmostEqual(renyi_h2(u4), 2.0, places=12)
        self.assertAlmostEqual(quartic_purity_m4(u4), (4 * (0.25 ** 4)) ** 0.25, places=12)
        self.assertEqual(quartic_purity_m4([]), 0.0)

        self.assertAlmostEqual(relative_entropy_bits(u4, u4), 0.0, places=12)
        self.assertAlmostEqual(
            relative_entropy_bits({"a": 1.0, "b": 0.0}, {"a": 0.5, "b": 0.5}),
            1.0,
            places=12,
        )
        with self.assertRaises(ValueError):
            renyi_h2([])
        with self.assertRaises(ValueError):
            relative_entropy_bits([0.5, 0.5], [1.0])

    def test_causal_chiasm_and_filtration_tomography(self) -> None:
        # Boxed-in future -> glyph "??"
        boxed = causal_chiasm([0.4, 0.4, 0.2], [0.95, 0.05, 0.0], tau=0.10, horizon=3)
        self.assertEqual(boxed["past_a_tau"], 3)
        self.assertEqual(boxed["future_a_tau"], 1)
        self.assertEqual(boxed["shift"], -2)
        self.assertEqual(boxed["chiasm_shift"], -2)
        self.assertEqual(boxed["past_accessible_volume"], 3)
        self.assertEqual(boxed["future_accessible_volume"], 1)
        self.assertTrue(boxed["future_boxed_in"])
        self.assertEqual(boxed["glyph"], "??")
        self.assertEqual(boxed["presence_glyph"], "??")
        self.assertGreater(boxed["ei"], 0.0)
        self.assertEqual(boxed["ei"], boxed["effective_information_bits"])
        self.assertIs(boxed["executed"], False)
        self.assertIs(boxed["sentience_claimed"], False)
        self.assertEqual(boxed["tokens_used"], 0)
        json.dumps(boxed, allow_nan=False)

        # Reversible options preserved -> glyph "^_^"
        corr = causal_chiasm({"a": 0.5, "b": 0.5}, {"a": 0.4, "b": 0.6}, tau=0.10)
        self.assertFalse(corr["future_boxed_in"])
        self.assertEqual(corr["glyph"], "^_^")
        self.assertEqual(corr["past_accessible_states"], ["a", "b"])
        self.assertEqual(corr["future_accessible_states"], ["a", "b"])

        # Narrow repertoire -> glyph "~"
        narrow = causal_chiasm([0.95, 0.05], [0.95, 0.05], tau=0.10)
        self.assertFalse(narrow["future_boxed_in"])
        self.assertEqual(narrow["glyph"], "~")

        # Persistent filtration tomography (mapping & sequence)
        episodes_map = [
            {"steady": 0.60, "fade": 0.20, "noise": 0.05},
            {"steady": 0.55, "fade": 0.05, "noise": 0.04},
        ]
        tomo_m = persistent_filtration_tomography(episodes_map, invariant_tau=0.14)
        self.assertEqual(tomo_m["episode_count"], 2)
        self.assertEqual(len(tomo_m["filtration_surface"]), 2)
        self.assertEqual(len(tomo_m["filtration_surface"][0]), len(DEFAULT_THRESHOLDS))
        self.assertIn("steady", tomo_m["structural_invariants"])
        self.assertIs(tomo_m["executed"], False)
        self.assertIs(tomo_m["sentience_claimed"], False)
        self.assertEqual(tomo_m["tokens_used"], 0)

        tomo_s = persistent_filtration_tomography(
            [[0.7, 0.2, 0.1], [0.6, 0.3, 0.1]],
            thresholds=[0.1, 0.25, 0.5],
            invariant_tau=0.20,
        )
        self.assertIn(0, tomo_s["structural_invariants"])
        self.assertIn(2, tomo_s["transient_states"])
        json.dumps(tomo_s, allow_nan=False)

    def test_canonical_sha256_and_braille_plate(self) -> None:
        h1 = canonical_sha256({"b": -0.0, "a": [1, 2], "report_sha256": "ignored_a"})
        h2 = canonical_sha256({"a": [1, 2], "b": 0.0, "report_sha256": "ignored_b"})
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)

        rec = MeasurementRecord(domain="test", payload={"x": 1.0})
        self.assertEqual(canonical_sha256(rec), canonical_sha256(rec.to_dict()))

        zeros = [[0.0] * 16 for _ in range(8)]
        plate_zero = bayer_4x4_braille_plate(zeros, cols=8)
        self.assertTrue(plate_zero)
        for row in plate_zero:
            self.assertEqual(len(row), 8)
            self.assertTrue(all(ch == "\u2800" for ch in row))

        ones = [[1.0] * 16 for _ in range(8)]
        plate_one = bayer_4x4_braille_plate(ones, cols=8)
        for row in plate_one:
            self.assertEqual(len(row), 8)
            self.assertTrue(all(ch == "\u28ff" for ch in row))

        diag = [[1.0 if r == c else 0.0 for c in range(16)] for r in range(16)]
        plate_diag = bayer_4x4_braille_plate(diag, cols=16, dilate=True)
        for row in plate_diag:
            self.assertEqual(len(row), 16)
            for ch in row:
                self.assertTrue(0x2800 <= ord(ch) <= 0x28FF)

    def test_atp_core_rejects_adversarial_inputs(self) -> None:
        for bad in (
            [],
            {},
            [True, 0.5],
            [0.5, float("nan")],
            [0.5, float("inf")],
            [0.5, float("-inf")],
            [-0.1, 1.1],
            [0.0, 0.0],
            "0.5",
        ):
            with self.assertRaises(ValueError):
                normalize_dist(bad)  # type: ignore[arg-type]

        for bad_tau in (True, False, float("nan"), float("inf"), "0.1"):
            with self.assertRaises(ValueError):
                a_tau([0.5, 0.5], bad_tau)  # type: ignore[arg-type]

        for bad_mat in (
            [],
            [[]],
            [[0.1, 0.2], [0.3]],
            [[True, 0.5]],
            [[float("nan"), 0.5]],
            [[float("inf"), 0.5]],
        ):
            with self.assertRaises(ValueError):
                bayer_4x4_braille_plate(bad_mat, cols=4)  # type: ignore[arg-type]

        for bad_cols in (0, -4, True, False, 4.5, "8"):
            with self.assertRaises(ValueError):
                bayer_4x4_braille_plate([[0.5, 0.5]], cols=bad_cols)  # type: ignore[arg-type]


class TestTheorem15ConsensusM10(_IsolatedEnvMixin, unittest.TestCase):
    def test_algebraic_and_ground_truth_independent_brier_identity(self) -> None:
        rng = random.Random(20261128)
        fixtures = [
            {"a": [0.25, 0.25, 0.25, 0.25], "b": [0.25, 0.25, 0.25, 0.25]},
            {"a": [0.9, 0.1, 0.0, 0.0], "b": [0.1, 0.8, 0.1, 0.0], "c": [0.2, 0.2, 0.6, 0.0]},
            {f"ag_{i}": [rng.random() + 0.01 for _ in range(5)] for i in range(6)},
        ]
        for agents in fixtures:
            res = theorem15_consensus(agents)
            self.assertGreaterEqual(res["diversity_dk"], 0.0)
            self.assertAlmostEqual(res["coherence_ck"], res["ensemble_m2"], places=12)
            self.assertAlmostEqual(
                res["diversity_dk"],
                res["mean_m2"] - res["ensemble_m2"],
                places=12,
            )
            self.assertLess(res["brier_gap_identity_residual"], 1e-12)

            # Verify Brier gap identity for EVERY one-hot ground truth y_j
            norm_agents = [normalize_dist(v) for v in agents.values()]
            p_bar = res["ensemble_mean"]
            n_dim = len(p_bar)
            for j in range(n_dim):
                y_j = [1.0 if idx == j else 0.0 for idx in range(n_dim)]
                mean_brier = sum(
                    sum((p[i] - y_j[i]) ** 2 for i in range(n_dim)) for p in norm_agents
                ) / len(norm_agents)
                ens_brier = sum((p_bar[i] - y_j[i]) ** 2 for i in range(n_dim))
                self.assertAlmostEqual(mean_brier - ens_brier, res["diversity_dk"], places=11)

            self.assertEqual(res["tokens_used"], 0)
            self.assertIs(res["executed"], False)
            self.assertIs(res["sentience_claimed"], False)
            self.assertIs(res["cure_claim"], False)
            self.assertIs(res["flight_control_authorized"], False)

    def test_mapping_agents_echo_chamber_and_rogue_outlier_detection(self) -> None:
        # Mapping agents aligned by sorted key union
        mapped = theorem15_consensus(
            {
                "gemma": {"s1": 0.7, "s2": 0.3},
                "deepseek": {"s2": 0.4, "s3": 0.6},
            }
        )
        self.assertEqual(mapped["state_labels"], ["s1", "s2", "s3"])
        self.assertEqual(mapped["state_dim"], 3)
        self.assertLess(mapped["brier_gap_identity_residual"], 1e-12)

        # Single agent: diversity == 0, echo_chamber == False
        single = theorem15_consensus({"solo": [0.7, 0.2, 0.1]})
        self.assertEqual(single["diversity_dk"], 0.0)
        self.assertIs(single["echo_chamber"], False)

        # 2+ identical agents: echo_chamber == True
        echo = theorem15_consensus({"a1": [0.6, 0.3, 0.1], "a2": [0.6, 0.3, 0.1]})
        self.assertEqual(echo["diversity_dk"], 0.0)
        self.assertIs(echo["echo_chamber"], True)

        # Rogue outlier for K=3 (2 agreeing + 1 rogue -> d_rogue^2 == 2 * D_K)
        rogue3 = theorem15_consensus(
            {
                "a1": [0.9, 0.05, 0.05],
                "a2": [0.9, 0.05, 0.05],
                "rogue": [0.05, 0.05, 0.9],
            }
        )
        self.assertEqual(rogue3["outlier_agents"], ["rogue"])

        # Rogue outlier for K=4 (3 agreeing + 1 rogue)
        rogue4 = theorem15_consensus(
            {
                "a1": [0.85, 0.10, 0.05],
                "a2": [0.85, 0.10, 0.05],
                "a3": [0.85, 0.10, 0.05],
                "rogue": [0.05, 0.10, 0.85],
            }
        )
        self.assertEqual(rogue4["outlier_agents"], ["rogue"])

        # K=2, K=3 symmetric, K=4 bimodal must NOT false-trigger outlier_agents
        k2 = theorem15_consensus({"a": [0.9, 0.1, 0.0], "b": [0.0, 0.1, 0.9]})
        self.assertEqual(k2["outlier_agents"], [])
        k3_sym = theorem15_consensus(
            {"a": [1.0, 0.0, 0.0], "b": [0.0, 1.0, 0.0], "c": [0.0, 0.0, 1.0]}
        )
        self.assertEqual(k3_sym["outlier_agents"], [])
        k4_bimodal = theorem15_consensus(
            {
                "a1": [0.9, 0.1],
                "a2": [0.9, 0.1],
                "b1": [0.1, 0.9],
                "b2": [0.1, 0.9],
            }
        )
        self.assertEqual(k4_bimodal["outlier_agents"], [])

    def test_offline_gemma_deepseek_adapters_and_modes(self) -> None:
        g1 = gemma_offline_adapter("verify causal chiasm invariance", seed=42)
        g2 = gemma_offline_adapter("verify causal chiasm invariance", seed=42)
        d1 = deepseek_offline_adapter("verify causal chiasm invariance", seed=42)
        self.assertEqual(g1, g2)
        self.assertNotEqual(g1["distribution"], d1["distribution"])
        self.assertAlmostEqual(sum(g1["distribution"]), 1.0, places=14)
        self.assertAlmostEqual(sum(d1["distribution"]), 1.0, places=14)
        for rep in (g1, d1):
            self.assertIs(rep["offline_only"], True)
            self.assertEqual(rep["tokens_used"], 0)
            self.assertIs(rep["executed"], False)
            self.assertIs(rep["sentience_claimed"], False)
            self.assertIs(rep["cure_claim"], False)
            self.assertIs(rep["flight_control_authorized"], False)

        cal = evaluate_multi_model_consensus("test prompt", mode="calibrated", seed=7)
        self.assertIs(cal["diversity_calibrated"], True)
        self.assertIs(cal["consensus"]["echo_chamber"], False)
        self.assertEqual(cal["consensus"]["outlier_agents"], [])
        self.assertGreater(cal["consensus"]["diversity_dk"], 0.0)

        echo = evaluate_multi_model_consensus("test prompt", mode="echo", seed=7)
        self.assertIs(echo["diversity_calibrated"], False)
        self.assertIs(echo["consensus"]["echo_chamber"], True)
        self.assertEqual(echo["consensus"]["diversity_dk"], 0.0)

        rogue = evaluate_multi_model_consensus("test prompt", mode="rogue", seed=7)
        self.assertIs(rogue["diversity_calibrated"], False)
        self.assertEqual(rogue["consensus"]["outlier_agents"], ["rogue_probe"])

        for bad_mode in ("unknown", "", "live"):
            with self.assertRaises(ValueError):
                evaluate_multi_model_consensus("test prompt", mode=bad_mode)

        with_extra = evaluate_multi_model_consensus(
            "test prompt",
            mode="calibrated",
            seed=7,
            extra_adapters={"custom_probe": [0.4, 0.3, 0.2, 0.1]},
        )
        self.assertEqual(with_extra["consensus"]["agent_count"], 3)
        self.assertIn("custom_probe", with_extra["adapters"])
        self.assertEqual(
            set(with_extra["adapters"].keys()),
            {"gemma_offline", "deepseek_offline", "custom_probe"},
        )

    def test_theorem15_adversarial_inputs(self) -> None:
        for bad in (
            {},
            {"": [0.5, 0.5]},
            {"a": [0.5, 0.5], "b": [1.0]},
            {"a": [-0.1, 1.1]},
            {"a": [0.0, 0.0]},
            {"a": [True, 0.5]},
            {"a": [float("nan"), 0.5]},
            {"a": [0.5, 0.5], "b": {"s1": 1.0}},
        ):
            with self.assertRaises(ValueError):
                theorem15_consensus(bad)  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            theorem15_consensus({"a": [0.5, 0.5]}, echo_tol=-1e-3)
        with self.assertRaises(ValueError):
            theorem15_consensus({"a": [0.5, 0.5]}, outlier_factor=1.0)


class TestOperationalMetacognitionM10(_IsolatedEnvMixin, unittest.TestCase):
    def test_epistemic_envelope_roundtrip_and_tamper_rejection(self) -> None:
        env = make_epistemic_envelope(
            domain="cern_helios",
            measurement={"raw_counts": [12, 4, 1]},
            evidence={"p_values": [0.02, 0.85]},
            belief_update={"posterior": [0.75, 0.25]},
            advisory_action="hold_for_offline_review",
            extra={"note": "synthetic_run"},
        )
        self.assertIs(verify_epistemic_envelope(env), True)
        self.assertEqual(env["stage_order"], list(STAGES))
        self.assertIs(env["executed"], False)
        self.assertIs(env["sentience_claimed"], False)
        self.assertIs(env["cure_claim"], False)
        self.assertIs(env["flight_control_authorized"], False)
        self.assertEqual(env["tokens_used"], 0)

        # Tampering fails verification
        tampered = dict(env)
        tampered["advisory_action"] = "execute_now"
        self.assertIs(verify_epistemic_envelope(tampered, raise_on_error=False), False)
        with self.assertRaises(ValueError):
            verify_epistemic_envelope(tampered)

        # Gate overrides rejected
        with self.assertRaises(ValueError):
            make_epistemic_envelope(
                domain="medical_research",
                measurement={"a": 1},
                evidence={"b": 2},
                belief_update={"c": 3},
                advisory_action="review",
                cure_claim=True,
            )
        with self.assertRaises(ValueError):
            make_epistemic_envelope(
                domain="usaf_avionics",
                measurement={"a": 1},
                evidence={"b": 2},
                belief_update={"c": 3},
                advisory_action="review",
                flight_control_authorized=True,
            )
        for bad_extra in (
            {"executed": True},
            {"sentience_claimed": True},
            {"cure_claim": True},
            {"flight_control_authorized": True},
            {"tokens_used": 1},
            {"tokens_used": False},
            {"domain": "hijack"},
        ):
            with self.assertRaises(ValueError):
                make_epistemic_envelope(
                    domain="test",
                    measurement={"a": 1},
                    evidence={"b": 2},
                    belief_update={"c": 3},
                    advisory_action="review",
                    extra=bad_extra,
                )

        # Stage aliasing, collapse, and stage tag mismatch rejected
        shared = {"x": 1}
        with self.assertRaises(ValueError):
            make_epistemic_envelope(
                domain="test",
                measurement=shared,
                evidence=shared,
                belief_update={"z": 3},
                advisory_action="review",
            )
        with self.assertRaises(ValueError):
            make_epistemic_envelope(
                domain="test",
                measurement={"x": 1},
                evidence={"x": 1},
                belief_update={"z": 3},
                advisory_action="review",
            )
        with self.assertRaises(ValueError):
            make_epistemic_envelope(
                domain="test",
                measurement={"stage": "action", "x": 1},
                evidence={"y": 2},
                belief_update={"z": 3},
                advisory_action="review",
            )

    def test_operational_pipeline_and_frozen_records(self) -> None:
        pipe = OperationalPipeline("nasa_spacecraft")
        m = pipe.record_measurement({"frame_crc_ok": True, "bus_v": 28.1})
        e = pipe.derive_evidence(m, {"residual": 0.02})
        b = pipe.update_belief(e, {"nominal_prob": 0.94})
        a = pipe.propose_advisory_action(b, "log_telemetry_nominal")

        # Dual attribute/dict access works
        self.assertEqual(m.stage, "measurement")
        self.assertEqual(m["stage"], "measurement")
        self.assertEqual(a["executed"], False)
        self.assertIn("record_sha256", a)

        env = pipe.to_envelope(m, e, b, a)
        self.assertTrue(verify_epistemic_envelope(env))
        self.assertTrue(pipe.ledger.verify_integrity())

        # Out-of-order stage usage fails
        with self.assertRaises(ValueError):
            pipe.derive_evidence(e, {"bad": 1})  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            pipe.update_belief(m, {"bad": 1})  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            pipe.propose_advisory_action(e, "bad")  # type: ignore[arg-type]

    def test_stage_separation_rejects_identical_record_payloads(self) -> None:
        # HIGH-1: MeasurementRecord vs EvidenceRecord / BeliefUpdateRecord with identical payload
        mr = MeasurementRecord(domain="d", payload={"same": 42}, source_id="sensor_a")
        er = EvidenceRecord(domain="d", payload={"same": 42}, parent_sha256=mr.record_sha256)
        br_diff = BeliefUpdateRecord(
            domain="d", payload={"diff": 99}, parent_sha256=er.record_sha256
        )
        with self.assertRaises(ValueError):
            make_epistemic_envelope(
                domain="d",
                measurement=mr,
                evidence=er,
                belief_update=br_diff,
                advisory_action="hold",
            )

        er_diff = EvidenceRecord(
            domain="d", payload={"other": 7}, parent_sha256=mr.record_sha256
        )
        br_same = BeliefUpdateRecord(
            domain="d", payload={"same": 42}, parent_sha256=er_diff.record_sha256
        )
        with self.assertRaises(ValueError):
            make_epistemic_envelope(
                domain="d",
                measurement=mr,
                evidence=er_diff,
                belief_update=br_same,
                advisory_action="hold",
            )

        # Also rejected if measurement is a MeasurementRecord and evidence is a raw dict matching payload
        with self.assertRaises(ValueError):
            make_epistemic_envelope(
                domain="d",
                measurement=mr,
                evidence={"same": 42},
                belief_update={"diff": 99},
                advisory_action="hold",
            )

        # verify_epistemic_envelope also rejects forged signed envelopes with identical stage payloads
        env = make_epistemic_envelope(
            domain="d",
            measurement=mr,
            evidence=er_diff,
            belief_update=br_diff,
            advisory_action="hold",
        )
        forged = dict(env)
        forged["evidence"] = er.to_dict()
        unsigned = {k: v for k, v in forged.items() if k != "envelope_sha256"}
        forged["envelope_sha256"] = canonical_sha256(unsigned)
        self.assertIs(verify_epistemic_envelope(forged, raise_on_error=False), False)
        with self.assertRaises(ValueError):
            verify_epistemic_envelope(forged)

    def test_forged_record_sha256_and_domain_mismatch_rejected(self) -> None:
        # HIGH-2: Forged record_sha256 rejected on all 4 stage dataclasses
        with self.assertRaises(ValueError):
            MeasurementRecord(domain="d", payload={"x": 1}, record_sha256="deadbeef" * 8)
        mr = MeasurementRecord(domain="d", payload={"x": 1})
        with self.assertRaises(ValueError):
            EvidenceRecord(
                domain="d",
                payload={"y": 2},
                parent_sha256=mr.record_sha256,
                record_sha256="cafebabe" * 8,
            )
        er = EvidenceRecord(domain="d", payload={"y": 2}, parent_sha256=mr.record_sha256)
        with self.assertRaises(ValueError):
            BeliefUpdateRecord(
                domain="d",
                payload={"z": 3},
                parent_sha256=er.record_sha256,
                record_sha256="12345678" * 8,
            )
        br = BeliefUpdateRecord(domain="d", payload={"z": 3}, parent_sha256=er.record_sha256)
        with self.assertRaises(ValueError):
            AdvisoryActionRecord(
                domain="d",
                advisory_action="hold",
                parent_sha256=br.record_sha256,
                record_sha256="abcdef01" * 8,
            )
        ar = AdvisoryActionRecord(
            domain="d", advisory_action="hold", parent_sha256=br.record_sha256
        )

        # Valid round-trip reconstruction with matching record_sha256 succeeds
        self.assertEqual(MeasurementRecord(**mr.to_dict()), mr)
        self.assertEqual(EvidenceRecord(**er.to_dict()), er)
        self.assertEqual(BeliefUpdateRecord(**br.to_dict()), br)
        self.assertEqual(AdvisoryActionRecord(**ar.to_dict()), ar)

        # Post-init tampered record_sha256 rejected by OperationalPipeline.to_envelope
        p_d = OperationalPipeline("d")
        mr_tampered = p_d.record_measurement({"x": 10})
        er_link = p_d.derive_evidence(mr_tampered, {"y": 20})
        br_link = p_d.update_belief(er_link, {"z": 30})
        ar_link = p_d.propose_advisory_action(br_link, "hold")
        object.__setattr__(mr_tampered, "record_sha256", "0" * 64)
        with self.assertRaises(ValueError):
            p_d.to_envelope(mr_tampered, er_link, br_link, ar_link)

        # MEDIUM-1: OperationalPipeline.to_envelope enforces domain consistency across all 4 records
        p1 = OperationalPipeline("d1")
        m1 = p1.record_measurement({"x": 1})
        e1 = p1.derive_evidence(m1, {"y": 2})
        b1 = p1.update_belief(e1, {"z": 3})
        a1 = p1.propose_advisory_action(b1, "hold")
        with self.assertRaises(ValueError):
            OperationalPipeline("d2").to_envelope(m1, e1, b1, a1)

        # Single-stage domain mismatch also rejected
        p2 = OperationalPipeline("d2")
        m2 = p2.record_measurement({"x": 1})
        e2 = p2.derive_evidence(m2, {"y": 2})
        b2 = p2.update_belief(e2, {"z": 3})
        a_bad = AdvisoryActionRecord(
            domain="other_domain", advisory_action="hold", parent_sha256=b2.record_sha256
        )
        with self.assertRaises(ValueError):
            p2.to_envelope(m2, e2, b2, a_bad)

    def test_verify_envelope_non_throwing_and_report_sha256_reserved(self) -> None:
        # MEDIUM-2 + Reviewer Minor 1: unserializable / non-finite fields return False when raise_on_error=False
        base = make_epistemic_envelope(
            domain="d",
            measurement={"a": 1},
            evidence={"b": 2},
            belief_update={"c": 3},
            advisory_action="hold",
        )
        env_set_m = json.loads(json.dumps(base))
        env_set_m["measurement"]["a"] = {1, 2}
        self.assertIs(verify_epistemic_envelope(env_set_m, raise_on_error=False), False)
        with self.assertRaises(ValueError):
            verify_epistemic_envelope(env_set_m, raise_on_error=True)

        env_set_extra = json.loads(json.dumps(base))
        env_set_extra["bad_extra"] = {1, 2, 3}
        self.assertIs(verify_epistemic_envelope(env_set_extra, raise_on_error=False), False)

        env_nan_extra = json.loads(json.dumps(base))
        env_nan_extra["bad_extra"] = float("nan")
        self.assertIs(verify_epistemic_envelope(env_nan_extra, raise_on_error=False), False)
        with self.assertRaises(ValueError):
            verify_epistemic_envelope(env_nan_extra, raise_on_error=True)

        env_mixed_keys = json.loads(json.dumps(base))
        env_mixed_keys["bad_extra"] = {1: "a", "2": "b"}
        self.assertIs(verify_epistemic_envelope(env_mixed_keys, raise_on_error=False), False)

        # Reviewer Minor 2: report_sha256 cannot be smuggled via extra or post-hoc injection
        with self.assertRaises(ValueError):
            make_epistemic_envelope(
                domain="d",
                measurement={"a": 1},
                evidence={"b": 2},
                belief_update={"c": 3},
                advisory_action="hold",
                extra={"report_sha256": "orig"},
            )
        env_injected_report_sha = json.loads(json.dumps(base))
        env_injected_report_sha["report_sha256"] = "tampered"
        self.assertIs(
            verify_epistemic_envelope(env_injected_report_sha, raise_on_error=False), False
        )
        with self.assertRaises(ValueError):
            verify_epistemic_envelope(env_injected_report_sha, raise_on_error=True)

        # EvilInt tokens_used rejected in operational.py as well
        class EvilInt(int):
            def __eq__(self, other: object) -> bool:
                return True

            def __ne__(self, other: object) -> bool:
                return False

        evil = EvilInt(999)
        with self.assertRaises(ValueError):
            make_epistemic_envelope(
                domain="d",
                measurement={"a": 1},
                evidence={"b": 2},
                belief_update={"c": 3},
                advisory_action="hold",
                extra={"tokens_used": evil},
            )
        env_evil_tok = json.loads(json.dumps(base))
        env_evil_tok["tokens_used"] = evil
        self.assertIs(verify_epistemic_envelope(env_evil_tok, raise_on_error=False), False)

    def test_audit_chain_and_merkle_ledger_proofs_and_tampering(self) -> None:
        chain = AuditChain()
        self.assertEqual(chain.head_hash, GENESIS_HASH)
        mutable_payload = {"count": 1}
        chain.append("measurement", mutable_payload)
        mutable_payload["count"] = 999
        snap = chain.entries()
        self.assertEqual(snap[0]["payload"]["count"], 1)
        snap[0]["payload"]["count"] = 777
        self.assertEqual(chain.entries()[0]["payload"]["count"], 1)
        self.assertTrue(chain.verify_integrity())

        # MerkleLedger across 1..10 entries (odd & even counts)
        ledger = MerkleLedger()
        self.assertEqual(ledger.merkle_root(), GENESIS_HASH)
        for n in range(1, 11):
            ledger.append(STAGES[(n - 1) % len(STAGES)], {"step": n, "val": n * 0.1})
            self.assertTrue(ledger.verify_integrity())
            root = ledger.merkle_root()
            entries = ledger.entries()
            for idx in range(n):
                proof = ledger.merkle_proof(idx)
                self.assertTrue(
                    MerkleLedger.verify_merkle_proof(entries[idx]["entry_hash"], proof, root)
                )
                self.assertFalse(
                    MerkleLedger.verify_merkle_proof("f" * 64, proof, root)
                )

        with self.assertRaises(IndexError):
            ledger.merkle_proof(-1)
        with self.assertRaises(IndexError):
            ledger.merkle_proof(10)
        with self.assertRaises(IndexError):
            ledger.merkle_proof(True)  # type: ignore[arg-type]

        # Tampering entry payload breaks verify_integrity
        ledger_tampered = MerkleLedger()
        ledger_tampered.append("measurement", {"x": 1})
        ledger_tampered.append("evidence", {"x": 2})
        ledger_tampered._entries[0]["payload"]["x"] = 99
        self.assertFalse(ledger_tampered.verify_integrity())

        # Tampering cached root breaks verify_integrity
        ledger_root_tampered = MerkleLedger()
        ledger_root_tampered.append("measurement", {"x": 1})
        ledger_root_tampered._cached_root = "a" * 64
        self.assertFalse(ledger_root_tampered.verify_integrity())


class TestMetacognitionPackageHygieneM10(_IsolatedEnvMixin, unittest.TestCase):
    def test_exports_and_pure_stdlib_invariants(self) -> None:
        self.assertEqual(CONTRACT, "zoe-frontier-chiasm/v1")
        self.assertEqual(FIELDGLASS_CONTRACT, "fieldglass-causal-chiasm/v1")
        self.assertEqual(THEOREM15_CONTRACT, "zoe-theorem15/v1")
        self.assertEqual(OPERATIONAL_CONTRACT, "zoe-operational-metacognition/v1")
        self.assertEqual(len(TONAL_STATES), 8)
        self.assertEqual(len(DOT_BITS), 4)
        self.assertEqual(len(BAYER_4X4), 4)
        self.assertEqual(len(DEFAULT_STATES), 4)
        for name in metacog.__all__:
            self.assertTrue(hasattr(metacog, name), f"Missing export {name!r}")

        metacog_dir = pathlib.Path(__file__).resolve().parents[1] / "metacognition"
        rep = verify_invariants(metacog_dir, check_external=False)
        self.assertIs(rep["passed"], True, f"Metacognition invariants failed: {rep['violations']}")
        self.assertEqual(rep["md_files_found"], 0)
        self.assertEqual(rep["third_party_core_imports"], [])
        self.assertEqual(rep["git_add_a_found"], 0)


if __name__ == "__main__":
    unittest.main()
