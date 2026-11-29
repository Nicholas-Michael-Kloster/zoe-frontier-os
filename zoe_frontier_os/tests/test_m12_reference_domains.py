"""Unit & adversarial tests for Milestone M3 (R6 / M12) Reference Domains."""

from __future__ import annotations

import copy
import inspect
import json
import os
import pathlib
import re
import tempfile
import unittest

from zoe_frontier_os.docs_library.verify_invariants import (
    validate_epistemic_payload,
    verify_invariants,
)
from zoe_frontier_os.metacognition import canonical_sha256, verify_epistemic_envelope
from zoe_frontier_os.reference_domains import (
    REFERENCE_DOMAINS,
    amazon_resilience,
    cern_helios,
    cia_ach,
    dea_supply,
    dhs_cisa,
    fbi_forensics,
    medical_research,
    nasa_spacecraft,
    nsa_crypto,
    run_all_reference_domains,
    usaf_avionics,
)
from zoe_frontier_os.studio.flight_sim import FlightSim, FlightState

_REAL_EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+-]+@(?:gmail|yahoo|hotmail|outlook|icloud)\.[A-Za-z]{2,}",
    re.IGNORECASE,
)
_REAL_SSN_RE = re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")


class _IsolatedEnvMixin:
    """Hermetic temporary environment for every test case."""

    def setUp(self) -> None:
        super().setUp()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmpdir.name)
        self._env_backup = os.environ.copy()
        os.environ["HOME"] = str(self.tmp / "home")
        os.environ["ZOE_FRONTIER_HOME"] = str(self.tmp / "workspace")
        (self.tmp / "home").mkdir(parents=True, exist_ok=True)
        (self.tmp / "workspace").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._env_backup)
        self._tmpdir.cleanup()
        super().tearDown()


def _assert_epistemic(
    test: unittest.TestCase,
    payload: dict[str, object],
    *,
    require_cure: bool = False,
    require_flight: bool = False,
) -> None:
    test.assertTrue(
        validate_epistemic_payload(payload, expect_offline=True, expect_research_gate=True),
        f"Invalid epistemic payload: {payload!r}",
    )
    test.assertIs(payload.get("executed"), False)
    test.assertIs(payload.get("sentience_claimed"), False)
    test.assertIs(payload.get("cure_claim"), False)
    test.assertIs(payload.get("flight_control_authorized"), False)
    test.assertIs(type(payload.get("tokens_used")), int)
    test.assertEqual(payload.get("tokens_used"), 0)
    if require_cure:
        test.assertIs(payload.get("cure_claim"), False)
    if require_flight:
        test.assertIs(payload.get("flight_control_authorized"), False)
    # Must round-trip cleanly through JSON
    json.loads(json.dumps(payload))


class TestReferenceDomainsPackageAndDemos(_IsolatedEnvMixin, unittest.TestCase):
    def test_package_metadata_and_run_all_demos(self) -> None:
        self.assertEqual(len(REFERENCE_DOMAINS), 10)
        suite = run_all_reference_domains()
        _assert_epistemic(self, suite, require_cure=True, require_flight=True)
        self.assertEqual(suite["domain_count"], 10)
        for name, rep in suite["domains"].items():
            _assert_epistemic(self, rep, require_cure=True, require_flight=True)
            self.assertIn("epistemic_envelope", rep, f"{name} missing epistemic_envelope")
            self.assertTrue(verify_epistemic_envelope(rep["epistemic_envelope"]))
            self.assertEqual(canonical_sha256(rep), rep["report_sha256"])


class TestCernHelios(_IsolatedEnvMixin, unittest.TestCase):
    def test_trigger_filtration_preserves_blind_controls_and_rejects_invalid(self) -> None:
        events = [
            {"event_id": "bg-1", "signal_score": 0.08, "blinded": True, "control": True},
            {"event_id": "bg-2", "signal_score": 0.11, "blinded": True, "control": True},
            {"event_id": "sig-1", "signal_score": 0.91, "blinded": True, "control": False},
        ]
        res = cern_helios.simulate_trigger_filtration(events)
        _assert_epistemic(self, res)
        self.assertIs(res["blind_controls_preserved"], True)
        self.assertIs(res["blinded"], True)
        self.assertGreaterEqual(res["background_rejection_rate"], 1.0)

        with self.assertRaises(ValueError):
            cern_helios.simulate_trigger_filtration([])
        with self.assertRaises(ValueError):
            cern_helios.simulate_trigger_filtration(
                [{"event_id": "bg-bad", "signal_score": 0.1, "blinded": False, "control": True}]
            )

    def test_event_ledger_tamper_detection(self) -> None:
        ledger = cern_helios.build_event_ledger(
            [{"event_id": "e1", "energy_gev": 125.1}, {"event_id": "e2", "energy_gev": 91.2}]
        )
        ok = cern_helios.verify_event_ledger(ledger)
        self.assertIs(ok["valid"], True)
        _assert_epistemic(self, ok)

        tampered = json.loads(json.dumps(ledger))
        tampered["events"][0]["energy_gev"] = 999.9
        bad = cern_helios.verify_event_ledger(tampered)
        self.assertIs(bad["valid"], False)
        self.assertIs(bad["verified"], False)


class TestNsaCrypto(_IsolatedEnvMixin, unittest.TestCase):
    def test_cnsa2_readiness_and_full_round_abstention(self) -> None:
        bad = nsa_crypto.check_cnsa2_readiness(["MD5", "SHA-1", "RSA-1024", "DES", "AES-128"])
        _assert_epistemic(self, bad)
        self.assertIs(bad["compliant"], False)
        self.assertIs(bad["cnsa2_ready"], False)

        good = nsa_crypto.check_cnsa2_readiness(["AES-256", "SHA-384", "ML-KEM-1024", "ML-DSA-87"])
        self.assertIs(good["compliant"], True)

        with self.assertRaises(ValueError):
            nsa_crypto.check_cnsa2_readiness([])

        for cfg in (
            {"cipher": "AES-256", "rounds": 14, "full_rounds": 14},
            {"cipher": "ChaCha20", "rounds": 20, "full_rounds": 20},
        ):
            res = nsa_crypto.evaluate_cipher_stopping(cfg)
            _assert_epistemic(self, res)
            self.assertIs(res["abstained"], True)
            self.assertIs(res["abstain"], True)
            self.assertIs(res["broken"], False)

        red = nsa_crypto.evaluate_cipher_stopping(rounds=2, full_rounds=16)
        _assert_epistemic(self, red)
        self.assertIs(red["abstained"], False)
        self.assertIs(red["broken"], False)

    def test_provenance_seal_tamper_detection(self) -> None:
        sealed = nsa_crypto.seal_provenance({"artifact": "policy-v1", "status": "baseline"})
        self.assertIs(nsa_crypto.verify_provenance(sealed)["valid"], True)
        tampered = json.loads(json.dumps(sealed))
        tampered["payload"]["status"] = "forged"
        bad = nsa_crypto.verify_provenance(tampered)
        self.assertIs(bad["valid"], False)
        _assert_epistemic(self, bad)


class TestCiaAch(_IsolatedEnvMixin, unittest.TestCase):
    def test_ach_echo_chamber_and_diverse_consensus(self) -> None:
        hyps = ["H1", "H2", "H3"]
        ev = [{"id": "E1", "source_confidence": "low", "weights": [0.80, 0.15, 0.05]}]
        echo = cia_ach.evaluate_ach_matrix(
            hyps,
            ev,
            {
                "analyst_a": [0.80, 0.15, 0.05],
                "analyst_b": [0.80, 0.15, 0.05],
                "analyst_c": [0.80, 0.15, 0.05],
            },
        )
        _assert_epistemic(self, echo)
        self.assertIs(echo["echo_chamber"], True)

        diverse = cia_ach.evaluate_ach_matrix(
            {
                "hypotheses": hyps,
                "evidence": ev,
                "agent_assessments": {
                    "analyst_1": [0.70, 0.20, 0.10],
                    "analyst_2": [0.20, 0.60, 0.20],
                    "analyst_3": [0.50, 0.30, 0.20],
                },
            }
        )
        _assert_epistemic(self, diverse)
        self.assertIs(diverse["echo_chamber"], False)

        with self.assertRaises(ValueError):
            cia_ach.evaluate_ach_matrix(hypotheses=[], evidence=[], agent_assessments={})

    def test_audit_chain_tamper_detection(self) -> None:
        chain = cia_ach.append_audit_entry(
            [{"step": 1, "note": "synthetic ach init"}, {"step": 2, "note": "echo check"}]
        )
        self.assertIs(cia_ach.verify_audit_chain(chain)["valid"], True)
        tampered = json.loads(json.dumps(chain))
        tampered["entries"][0]["note"] = "ALTERED_HISTORY"
        bad = cia_ach.verify_audit_chain(tampered)
        self.assertIs(bad["valid"], False)
        _assert_epistemic(self, bad)


class TestFbiForensics(_IsolatedEnvMixin, unittest.TestCase):
    def test_custody_chain_tamper_and_fourth_amendment_oversight(self) -> None:
        chain = fbi_forensics.build_custody_chain(
            artifact_id="SYNTH-CASE-001",
            content_bytes=b"synthetic forensic image fixture",
            transfers=[
                {"actor": "SYNTH-LAB-1", "action": "intake"},
                {"actor": "SYNTH-LAB-2", "action": "verify"},
            ],
        )
        self.assertIs(fbi_forensics.verify_custody_chain(chain)["valid"], True)
        tampered = json.loads(json.dumps(chain))
        tampered["chain"][0]["actor"] = "TAMPERED-ACTOR"
        bad = fbi_forensics.verify_custody_chain(tampered)
        self.assertIs(bad["valid"], False)
        self.assertIs(bad["chain_valid"], False)

        denied = fbi_forensics.audit_constitutional_oversight(
            {"authority_id": "", "warrant_verified": False, "scope": "unbounded"}
        )
        _assert_epistemic(self, denied)
        self.assertIs(denied["authorized"], False)
        self.assertIs(denied["compliant"], False)

        granted = fbi_forensics.audit_constitutional_oversight(
            {"authority_id": "SYNTH-W-01", "warrant_verified": True, "scope": "headers_only"}
        )
        self.assertIs(granted["authorized"], True)


class TestUsafAvionics(_IsolatedEnvMixin, unittest.TestCase):
    def test_1553_crc_and_flight_state_discovery(self) -> None:
        frame = usaf_avionics.build_1553_frame(rt_addr=3, subaddr=2, words=[0x1234, 0xABCD, 0x0055])
        self.assertIs(usaf_avionics.verify_1553_frame(frame)["valid"], True)
        bad_frame = copy.deepcopy(frame)
        bad_frame["crc"] ^= 0xFFFF
        ver_bad = usaf_avionics.verify_1553_frame(bad_frame)
        self.assertIs(ver_bad["valid"], False)
        self.assertIs(ver_bad["crc_ok"], False)
        _assert_epistemic(self, ver_bad, require_flight=True)

        # Ensure sorted(dir(usaf_avionics)) finds monitor_flight_envelope first
        sim = FlightSim(airborne=True)
        st = sim.step(5)
        discovered = None
        for name in sorted(dir(usaf_avionics)):
            if name.startswith("_"):
                continue
            fn = getattr(usaf_avionics, name)
            if callable(fn) and not inspect.isclass(fn):
                params = list(inspect.signature(fn).parameters.values())
                if params and any(t in params[0].name.lower() for t in ("state", "flight")):
                    discovered = fn(st)
                    break
        self.assertIsNotNone(discovered)
        _assert_epistemic(self, discovered, require_flight=True)

        extreme = FlightState(airspeed=11.0, alpha=0.72, stalled=True, crashed=True)
        adv = usaf_avionics.monitor_flight_envelope(extreme)
        _assert_epistemic(self, adv, require_flight=True)
        self.assertIs(adv["envelope_breached"], True)

        with self.assertRaises(ValueError):
            usaf_avionics.monitor_flight_envelope(
                FlightState(airspeed=float("nan"), alpha=float("inf"))
            )

    def test_maintenance_ledger_tamper_and_comms_checklist(self) -> None:
        ledger = usaf_avionics.build_maintenance_ledger(
            [{"airframe": "SYNTH-TRAINER-01", "hours": 420.5, "status": "nominal"}]
        )
        self.assertIs(usaf_avionics.verify_maintenance_ledger(ledger)["valid"], True)
        tampered = json.loads(json.dumps(ledger))
        tampered["entries"][0]["hours"] = 0.0
        self.assertIs(usaf_avionics.verify_maintenance_ledger(tampered)["valid"], False)

        comms = usaf_avionics.evaluate_comms_resilience({"link_degraded": True, "jammed_channels": [2, 3]})
        _assert_epistemic(self, comms, require_flight=True)


class TestNasaSpacecraft(_IsolatedEnvMixin, unittest.TestCase):
    def test_ccsds_crc_safe_mode_and_science_ledger(self) -> None:
        frame = nasa_spacecraft.build_ccsds_frame(apid=42, seq=1, payload=b"ZOE-SCIENCE-01")
        ok = nasa_spacecraft.validate_ccsds_frame(frame)
        self.assertIs(ok["valid"], True)
        _assert_epistemic(self, ok, require_flight=True)

        corrupt = bytearray(frame)
        corrupt[-1] ^= 0xFF
        bad = nasa_spacecraft.validate_ccsds_frame(bytes(corrupt))
        self.assertIs(bad["valid"], False)
        self.assertIs(bad["crc_ok"], False)

        fault = nasa_spacecraft.evaluate_fault_protection(
            {
                "flux_mev": 9.8e5,
                "bus_voltage": 18.2,
                "attitude_error_deg": 42.0,
                "sensor_dist": [0.05, 0.05, 0.15, 0.75],
            }
        )
        _assert_epistemic(self, fault, require_flight=True)
        self.assertIs(fault["safe_mode_advised"], True)

        ledger = nasa_spacecraft.build_science_ledger([{"packet": "p1", "sha256": "a" * 64}])
        self.assertIs(nasa_spacecraft.verify_science_ledger(ledger)["valid"], True)
        tampered = json.loads(json.dumps(ledger))
        tampered["packets"][0]["packet"] = "TAMPERED"
        self.assertIs(nasa_spacecraft.verify_science_ledger(tampered)["valid"], False)


class TestDhsCisaAndDeaSupply(_IsolatedEnvMixin, unittest.TestCase):
    def test_cisa_readonly_ics_kev_and_vault(self) -> None:
        bad_modbus = dhs_cisa.inspect_ics_frame(
            {"protocol": "modbus", "function_code": 999, "write_coil": True, "raw": b"\x00"}
        )
        self.assertIs(bad_modbus["valid"], False)
        self.assertIs(bad_modbus["anomaly"], True)
        _assert_epistemic(self, bad_modbus)

        bad_dnp3 = dhs_cisa.inspect_ics_frame({"protocol": "dnp3", "crc_ok": False, "length": -1})
        self.assertIs(bad_dnp3["valid"], False)
        self.assertIs(bad_dnp3["anomaly"], True)

        with self.assertRaises(ValueError):
            dhs_cisa.triage_kev([{"cve": "CVE-2026-0001", "cvss": 15.5, "kev": True}])

        vault = dhs_cisa.seal_incident_vault([{"incident_id": "INC-1", "severity": "high"}])
        self.assertIs(dhs_cisa.verify_incident_vault(vault)["valid"], True)
        tampered = json.loads(json.dumps(vault))
        tampered["entries"][0]["severity"] = "low"
        self.assertIs(dhs_cisa.verify_incident_vault(tampered)["valid"], False)

    def test_dea_merkle_and_diversion(self) -> None:
        ped = dea_supply.build_pedigree_merkle(
            [
                {"hop": "manufacturer", "lot": "SYNTH-LOT-01", "qty": 500},
                {"hop": "distributor", "lot": "SYNTH-LOT-01", "qty": 500},
            ]
        )
        self.assertIs(dea_supply.verify_pedigree_merkle(ped)["valid"], True)
        tampered = json.loads(json.dumps(ped))
        tampered["hops"][0]["qty"] = 999999
        self.assertIs(dea_supply.verify_pedigree_merkle(tampered)["valid"], False)

        with self.assertRaises(ValueError):
            dea_supply.detect_diversion_anomaly([])

        spike = dea_supply.detect_diversion_anomaly(
            [
                {"facility": "SYNTH-PHARM-A", "baseline_units": 100, "observed_units": 102},
                {"facility": "SYNTH-PHARM-B", "baseline_units": 100, "observed_units": 4800},
            ]
        )
        _assert_epistemic(self, spike)
        self.assertIs(spike["anomaly_detected"], True)
        self.assertIs(spike["diversion_flagged"], True)


class TestAmazonResilience(_IsolatedEnvMixin, unittest.TestCase):
    def test_iam_linter_idempotent_ledger_graph_and_sla(self) -> None:
        wild = amazon_resilience.lint_iam_policy(
            {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}]}
        )
        self.assertIs(wild["compliant"], False)
        self.assertGreaterEqual(len(wild["violations"]), 1)
        _assert_epistemic(self, wild)

        scoped = amazon_resilience.lint_iam_policy(
            {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": ["s3:GetObject"],
                        "Resource": ["arn:aws:s3:::synth-bucket/*"],
                    }
                ],
            }
        )
        self.assertIs(scoped["compliant"], True)

        ledger = amazon_resilience.IdempotentEventLedger()
        r1 = ledger.append("evt-1", {"order": "A1", "qty": 2})
        self.assertIs(r1["accepted"], True)
        self.assertIs(r1["duplicate"], False)
        r2 = ledger.append("evt-1", {"order": "A1", "qty": 2})
        self.assertIs(r2["duplicate"], True)
        self.assertIs(r2["idempotent_replay"], True)
        r3 = ledger.append("evt-1", {"order": "A1", "qty": 999})
        self.assertIs(r3["conflict"], True)
        self.assertIs(r3["accepted"], False)

        with self.assertRaises(ValueError):
            amazon_resilience.simulate_fulfillment_graph(
                {"nodes": ["FC1"], "edges": [{"src": "FC1", "dst": "FC1", "capacity": -5}]}
            )

        sla = amazon_resilience.monitor_tail_latency_sla(
            {"latencies_ms": [12.0, 15.0, 18.0, 950.0, 1400.0], "sla_p99_ms": 100.0}
        )
        _assert_epistemic(self, sla)
        self.assertIs(sla["sla_breach"], True)
        self.assertIs(sla["breached"], True)


class TestMedicalResearch(_IsolatedEnvMixin, unittest.TestCase):
    def test_trial_gates_pains_fhir_deid_and_protocol_ledger(self) -> None:
        with self.assertRaises(ValueError):
            medical_research.simulate_sequential_trial(
                {
                    "treatment_scores": [0.7, 0.8],
                    "negative_control_scores": [0.2, 0.25],
                    "cure_claim": True,
                }
            )
        with self.assertRaises(ValueError):
            medical_research.simulate_sequential_trial(
                {"treatment_scores": [0.7, 0.8], "negative_control_scores": []}
            )

        confounded = medical_research.simulate_sequential_trial(
            {
                "treatment_scores": [0.85, 0.88, 0.86, 0.89],
                "negative_control_scores": [0.84, 0.87, 0.85, 0.88],
                "pains_alerts": ["rhodanine_core"],
                "confounder_imbalance": 0.45,
            }
        )
        _assert_epistemic(self, confounded, require_cure=True)
        self.assertIs(confounded["pains_flagged"], True)
        self.assertIs(confounded["confounded"], True)
        self.assertGreaterEqual(len(confounded["warnings"]), 1)

        sample_ssn = "123-" + "45-" + "6789"
        dirty = {
            "resourceType": "Patient",
            "id": "SYNTH-001",
            "name": [{"family": "Doe", "given": ["Alice"]}],
            "birthDate": "1985-04-12",
            "identifier": [{"system": "urn:oid:ssn", "value": sample_ssn}],
        }
        bad_deid = medical_research.verify_synthetic_fhir_deid(dirty)
        _assert_epistemic(self, bad_deid, require_cure=True)
        self.assertIs(bad_deid["deidentified"], False)
        self.assertIs(bad_deid["passed"], False)

        clean_deid = medical_research.verify_synthetic_fhir_deid(
            {
                "resourceType": "Patient",
                "id": "SYNTH-ANON-0001",
                "age_bracket": "40-49",
                "cohort": "synthetic_control",
            }
        )
        self.assertIs(clean_deid["deidentified"], True)
        self.assertIs(clean_deid["passed"], True)

        proto = medical_research.build_protocol_ledger(
            {"protocol_id": "SYNTH-PROTO-1", "sequence_sha256": "b" * 64}
        )
        self.assertIs(medical_research.verify_protocol_ledger(proto)["valid"], True)
        tampered = json.loads(json.dumps(proto))
        tampered["protocol_id"] = "ALTERED"
        self.assertIs(medical_research.verify_protocol_ledger(tampered)["valid"], False)


class TestPackageHygieneAndPiiAbsence(_IsolatedEnvMixin, unittest.TestCase):
    def test_reference_domains_hygiene_and_zero_pii(self) -> None:
        pkg_root = pathlib.Path(__file__).resolve().parents[1]
        ref_dir = pkg_root / "reference_domains"
        rep = verify_invariants(ref_dir, check_external=False)
        self.assertIs(rep["passed"], True, f"Violations: {rep['violations']}")
        self.assertEqual(rep["md_files_found"], 0)
        self.assertEqual(rep["third_party_core_imports"], [])
        self.assertEqual(rep["git_add_a_found"], 0)

        cowboy_needle = "/home/" + "cowboy"
        for py in ref_dir.glob("*.py"):
            txt = py.read_text(encoding="utf-8")
            self.assertNotIn(cowboy_needle, txt, f"Path leak in {py}")
            self.assertIsNone(_REAL_EMAIL_RE.search(txt), f"Real email in {py}")
            self.assertIsNone(_REAL_SSN_RE.search(txt), f"Real SSN in {py}")

        suite_txt = json.dumps(run_all_reference_domains())
        self.assertNotIn(cowboy_needle, suite_txt)
        self.assertIsNone(_REAL_EMAIL_RE.search(suite_txt))
        self.assertIsNone(_REAL_SSN_RE.search(suite_txt))


if __name__ == "__main__":
    unittest.main()
