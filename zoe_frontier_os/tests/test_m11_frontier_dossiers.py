"""Unit & adversarial tests for Milestone M2 — Fieldglass R2 Frontier Tech & Creator Dossiers."""

from __future__ import annotations

import json
import os
import pathlib
import tempfile
import unittest

from zoe_frontier_os import dossiers
from zoe_frontier_os.dossiers import (
    anthropic_anth,
    claire_grimes,
    grok_xai,
    openai_cgpt,
    spacex_spx,
)
from zoe_frontier_os.docs_library.verify_invariants import (
    validate_epistemic_payload,
    verify_invariants,
)
from zoe_frontier_os.metacognition import verify_epistemic_envelope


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


def _recursive_text(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, default=str)


class TestDossiersPackageAndRegistryM11(_IsolatedEnvMixin, unittest.TestCase):
    def test_registry_completeness_and_lookup(self) -> None:
        listed = dossiers.list_dossiers()
        self.assertEqual(len(listed), 5)
        self.assertEqual(
            [d["slug"] for d in listed],
            ["chatgpt", "anthropic", "grok", "spacex", "claire-grimes"],
        )
        for prefix in ("CGPT", "ANTH", "GROK", "SPX", "CLAIRE", "GRIMES"):
            for idx in range(1, 6):
                item_id = f"{prefix}-0{idx}"
                self.assertIn(item_id, dossiers.DOSSIER_REGISTRY)
                resolved = dossiers.resolve_dossier_item(item_id)
                self.assertTrue(validate_epistemic_payload(resolved))

        self.assertIs(dossiers.get_dossier("chatgpt"), openai_cgpt)
        self.assertIs(dossiers.get_dossier("anthropic"), anthropic_anth)
        self.assertIs(dossiers.get_dossier("grok"), grok_xai)
        self.assertIs(dossiers.get_dossier("spacex"), spacex_spx)
        self.assertIs(dossiers.get_dossier("claire"), claire_grimes)
        self.assertIs(dossiers.get_dossier("grimes"), claire_grimes)

        with self.assertRaises(KeyError):
            dossiers.get_dossier("unknown_dossier")
        with self.assertRaises(ValueError):
            dossiers.get_dossier("")
        with self.assertRaises(KeyError):
            dossiers.resolve_improvement_id("CGPT-99")
        with self.assertRaises(ValueError):
            dossiers.resolve_improvement_id("")

    def test_run_all_dossiers_and_epistemic_invariants(self) -> None:
        report = dossiers.run_all_dossiers()
        self.assertEqual(report["subject_count"], 5)
        self.assertEqual(report["total_improvements"], 25)
        self.assertTrue(validate_epistemic_payload(report))
        self.assertIn("report_sha256", report)
        for sub in report["subjects"].values():
            self.assertTrue(validate_epistemic_payload(sub))
            self.assertTrue(verify_epistemic_envelope(sub["epistemic_envelope"]))
            self.assertNotIn("report_sha256", sub["epistemic_envelope"])


class TestOpenAICgptToolkitM11(_IsolatedEnvMixin, unittest.TestCase):
    def test_canvas_proof_dag_replay_and_validation(self) -> None:
        schema = {"required": ["query", "limit"], "types": {"query": "str", "limit": "int"}}
        dag1 = openai_cgpt.CanvasProofDAG()
        dag2 = openai_cgpt.CanvasProofDAG()
        n1_a = dag1.add_node(
            origin_type="tool_call",
            schema=schema,
            tool_name="search",
            args={"query": "filtration", "limit": 5},
            stdout_text="matched=3",
        )
        n1_b = dag2.add_node(
            origin_type="tool_call",
            schema=schema,
            tool_name="search",
            args={"query": "filtration", "limit": 5},
            stdout_text="matched=3",
        )
        self.assertEqual(n1_a["node"]["node_id"], n1_b["node"]["node_id"])
        self.assertTrue(dag1.verify_dag())
        self.assertTrue(dag1.diff_sessions(dag2)["deterministic_match"])

        with self.assertRaises(ValueError):
            dag1.add_node(
                parent_ids=("nonexistent",),
                schema=schema,
                tool_name="search",
                args={"query": "x", "limit": 1},
                stdout_text="",
            )
        with self.assertRaises(ValueError):
            dag1.validate_tool_call({"tool": "search", "args": {"query": "x", "limit": True}}, schema)

    def test_adaptive_stem_gate_and_scoped_memory_lease(self) -> None:
        gate = openai_cgpt.AdaptiveStemGate()
        boxed = gate.route([0.4, 0.35, 0.25], [0.95, 0.03, 0.02], tau=0.10)
        self.assertTrue(boxed["future_boxed_in"])
        self.assertTrue(boxed["clarify_required"])
        self.assertTrue(validate_epistemic_payload(boxed))

        fast = gate.route([0.65, 0.25, 0.05, 0.05], [0.65, 0.25, 0.05, 0.05], tau=0.10)
        self.assertEqual(fast["stem"], "local_fast_stem")

        lease_zero = openai_cgpt.ScopedMemoryLease(scope="workspace_read", ttl_seconds=0)
        self.assertFalse(lease_zero.is_valid("workspace_read"))
        self.assertFalse(lease_zero.check_access("workspace_read")["allowed"])

        now = 100.0
        lease = openai_cgpt.ScopedMemoryLease(
            scope="workspace_read",
            ttl_seconds=30.0,
            created_at=100.0,
            clock=lambda: now,
        )
        self.assertTrue(lease.check_access("workspace_read")["allowed"])
        denied_scope = lease.check_access("forbidden_scope")
        self.assertFalse(denied_scope["allowed"])
        self.assertTrue(validate_epistemic_payload(denied_scope))

        now = 135.0
        self.assertFalse(lease.check_access("workspace_read")["allowed"])

        with self.assertRaises(ValueError):
            openai_cgpt.ScopedMemoryLease(scope="workspace_read", ttl_seconds=-5)

    def test_truth_calibration_and_edge_redaction_and_execlock(self) -> None:
        cal = openai_cgpt.TruthCalibration().evaluate_claims(
            [
                {"text": "checksum ok", "tier": "verified_tool_fact", "confidence": 1.0, "verified_correct": True, "user_contradicts": True},
                {"text": "quote", "tier": "cited_span", "confidence": 0.8, "verified_correct": True},
            ]
        )
        self.assertTrue(cal["sycophancy_blocked"])
        self.assertLessEqual(cal["ece"], 0.11)
        self.assertTrue(validate_epistemic_payload(cal))

        gate = openai_cgpt.EdgeRedactionGate()
        sample = (
            "token=sk-TESTSECRET1234567890ABCD "
            "auth=Bearer TEST_BEARER_TOKEN_987654 "
            "ssn=123-45-6789 email=alice.doe@gmail.com "
            "path=/home/alice/private/key.pem"
        )
        res = gate.scrub(sample)
        serialized = _recursive_text(res)
        for secret in (
            "sk-TESTSECRET1234567890ABCD",
            "TEST_BEARER_TOKEN_987654",
            "123-45-6789",
            "alice.doe@gmail.com",
            "/home/alice/private/key.pem",
        ):
            self.assertNotIn(secret, serialized)
        self.assertEqual(res["redacted_count"], 5)
        self.assertTrue(validate_epistemic_payload(res))
        self.assertEqual(gate.rehydrate(res["redacted_text"]), sample)

        lock_ok = openai_cgpt.ExecLock().checkpoint("a = 2 + 2\n", test_passed=True)
        self.assertTrue(lock_ok["locked"])
        lock_bad = openai_cgpt.ExecLock().checkpoint("def broken(:\n", test_passed=True)
        self.assertFalse(lock_bad["locked"])

        plate = openai_cgpt.BrailleTranscript().export([[0.0, 0.8, 0.2, 0.9]] * 8, cols=72)
        self.assertEqual(len(plate["braille_rows"][0]), 72)
        self.assertTrue(plate["zero_cdn"])
        for ch in "".join(plate["braille_rows"]):
            self.assertTrue(0x2800 <= ord(ch) <= 0x28FF)


class TestAnthropicAnthToolkitM11(_IsolatedEnvMixin, unittest.TestCase):
    def test_feature_atlas_and_mcp_sandbox(self) -> None:
        hud = anthropic_anth.FeatureAtlasHUD().summarize({"safety": 0.9, "coding": 0.1}, tau=0.10)
        self.assertTrue(hud["observational_only"])
        self.assertTrue(hud["mode_collapse_warning"])
        self.assertTrue(validate_epistemic_payload(hud))

        sandbox = anthropic_anth.MCPChiasmSandbox()
        denied = sandbox.authorize(
            {"tool": "shell_exec", "path": "/etc/shadow", "scope": "outside_allowlist"}
        )
        self.assertFalse(denied["allowed"])
        self.assertFalse(denied["authorized"])
        self.assertTrue(denied["dry_run_only"])
        self.assertTrue(validate_epistemic_payload(denied))

        net_denied = sandbox.authorize(
            {"tool": "read_file", "path": "/workspace/a.py", "scope": "workspace_read", "network_egress": True}
        )
        self.assertFalse(net_denied["allowed"])

        allowed = sandbox.authorize(
            {"tool": "read_file", "path": "/workspace/a.py", "scope": "workspace_read"}
        )
        self.assertTrue(allowed["allowed"])

    def test_filtration_anchor_artifact_seal_and_policy_audit(self) -> None:
        anchor = anthropic_anth.FiltrationAnchor()
        pinned = anchor.pin_invariants(
            [
                {"core": 0.6, "temp": 0.3, "noise": 0.1},
                {"core": 0.7, "temp": 0.2, "noise": 0.1},
            ],
            invariant_tau=0.14,
        )
        self.assertIn("core", pinned["pinned_invariants"])
        span = anchor.anchor_span(b"0123456789abcdef", 2, 10)
        self.assertTrue(span["verified"])
        bad_span = anchor.anchor_span(b"0123456789abcdef", 2, 10, expected_sha256="0" * 64)
        self.assertFalse(bad_span["verified"])

        sealer = anthropic_anth.ArtifactSeal()
        bad_html = '<script src="https://cdn.example.com/a.js"></script><video autoplay></video><script>eval("1")</script>'
        sealed_bad = sealer.seal(bad_html, seed=1)
        self.assertFalse(sealed_bad["hermetic_ok"])
        self.assertIn("external_http_url", sealed_bad["violations"])
        self.assertIn("eval_call", sealed_bad["violations"])
        self.assertIn("media_autoplay", sealed_bad["violations"])

        s1 = sealer.seal("<div>clean</div>", seed=42, replay_steps=[{"step": 1}])
        s2 = sealer.seal("<div>clean</div>", seed=42, replay_steps=[{"step": 1}])
        self.assertTrue(s1["hermetic_ok"])
        self.assertEqual(s1["artifact_sha256"], s2["artifact_sha256"])

        policy = anthropic_anth.PolicyAuditV1().resolve_conflict(
            [
                {"tier": "tool_permission", "code": "TP_1"},
                {"tier": "system_policy", "code": "SP_1"},
                {"tier": "core_safety", "code": "CS_1"},
            ],
            {"safe_summary": 0.6, "safe_diff": 0.3, "unsafe": 0.05},
            tau=0.10,
        )
        self.assertEqual(policy["winning_tier"], "core_safety")
        self.assertEqual(policy["preserved_safe_alternatives"], ["safe_diff", "safe_summary"])


class TestGrokXaiToolkitM11(_IsolatedEnvMixin, unittest.TestCase):
    def test_social_vs_primary_and_time_decay(self) -> None:
        gate = grok_xai.SocialVsPrimaryGate()
        res = gate.evaluate(
            {
                "source_type": "social_rumor",
                "primary_corroboration": False,
                "ei": 0.12,
                "age_hours": 120.0,
                "past": [0.25, 0.25, 0.25, 0.25],
                "future": [0.26, 0.25, 0.25, 0.24],
            }
        )
        self.assertEqual(res["badge"], "??")
        self.assertTrue(res["caution"])
        self.assertTrue(res["low_ei"])
        self.assertTrue(validate_epistemic_payload(res))

        d_fresh = grok_xai.TimeDecayIndex().score(1.0, domain="cve")
        d_stale = grok_xai.TimeDecayIndex().score(48.0, domain="cve", superseded_by="T+48h")
        self.assertGreater(d_fresh["freshness_weight"], d_stale["freshness_weight"])
        self.assertEqual(d_stale["superseded_tag"], "SUPERSEDED_BY_T+48h")

    def test_histogram_deecho_sandboxed_verify_and_claim_ledger(self) -> None:
        hist = grok_xai.PixelHistogramAudit().audit_histogram([1.0] * 256, axis_ticks=[50.0, 60.0, 70.0])
        self.assertTrue(hist["truncated_axis"])
        unv = grok_xai.PixelHistogramAudit().audit_histogram([1.0] * 256, axis_ticks=[10.0, 5.0])
        self.assertEqual(unv["scale_status"], "unverified_scale")

        burst = [
            {"author": f"bot_{i}", "text": "exact same viral echo post copied verbatim"}
            for i in range(50)
        ] + [
            {"author": "analyst", "text": "independent primary telemetry benchmark analysis with novel hardware metrics"}
        ]
        deecho = grok_xai.SpectralDeEcho().deduplicate(burst)
        self.assertEqual(deecho["raw_post_count"], 51)
        self.assertEqual(deecho["unique_cluster_count"], 2)
        self.assertGreater(deecho["h2_bits"], 0.0)

        verifier = grok_xai.SandboxedVerifyLoop()
        ok = verifier.verify_snippet("a = 10\nb = a * 2 + 5\n", checks=[{"var": "b", "expected": 25.0}])
        self.assertTrue(ok["checks_passed"])
        unsafe = verifier.verify_snippet("x = eval('1+1')")
        self.assertEqual(unsafe["status"], "rejected_unsafe_call")
        bad_syn = verifier.verify_snippet("x = (1 +")
        self.assertFalse(bad_syn["syntax_valid"])

        ledger = grok_xai.ClaimLedger().seal_claims(
            [{"id": "1", "proposition": "primary verified", "primary_source": True}],
            cols=72,
        )
        self.assertEqual(len(ledger["braille_timeline"][0]), 72)
        self.assertEqual(len(ledger["ledger_sha256"]), 64)


class TestSpaceXSpxToolkitM11(_IsolatedEnvMixin, unittest.TestCase):
    def test_countdown_chiasm_requires_3_consecutive_frames(self) -> None:
        cd = spacex_spx.CountdownChiasm(min_consecutive_frames=3)
        two_breach = [
            {"frame_id": 1, "sensor_dist": [0.95, 0.02, 0.02, 0.01], "anomaly": True},
            {"frame_id": 2, "sensor_dist": [0.96, 0.02, 0.01, 0.01], "anomaly": True},
        ]
        res2 = cd.evaluate(two_breach)
        self.assertFalse(res2["alert"])
        self.assertFalse(res2["abort_advised"])
        self.assertFalse(res2["flight_control_authorized"])
        self.assertFalse(res2["executed"])
        self.assertTrue(validate_epistemic_payload(res2))

        three_breach = two_breach + [
            {"frame_id": 3, "sensor_dist": [0.97, 0.01, 0.01, 0.01], "anomaly": True},
        ]
        res3 = cd.evaluate(three_breach)
        self.assertTrue(res3["alert"])
        self.assertTrue(res3["abort_advised"])
        self.assertFalse(res3["flight_control_authorized"])
        self.assertFalse(res3["executed"])

    def test_frame_seal_cryo_handover_206_and_braille_trajectory(self) -> None:
        sealer = spacex_spx.FlightFrameSeal()
        sealed = sealer.seal_frame(
            {
                "t_mission_s": 120.0,
                "alt_km": 42.5,
                "vel_km_s": 1.65,
                "q_kpa": 12.1,
                "stage_state": "ascent",
                "flight_sw_sha256": "b" * 64,
            }
        )
        self.assertTrue(sealer.verify_frame(sealed))
        tampered = dict(sealed, alt_km=99.9)
        self.assertFalse(sealer.verify_frame(tampered))

        cryo = spacex_spx.CryoFiltrationWatch().analyze_cycles(
            [
                {"valve_a": 0.5, "valve_b": 0.4, "drift": 0.1},
                {"valve_a": 0.5, "valve_b": 0.4, "drift": 0.1},
            ],
            invariant_tau=0.14,
        )
        self.assertTrue(cryo["early_warning"])

        payload = b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        buf = spacex_spx.OrbitalHandoverBuffer(payload, chunk_size=12)
        st, hdrs, body = buf.read_range("bytes=4-15")
        self.assertEqual(st, 206)
        self.assertEqual(hdrs["Content-Range"], f"bytes 4-15/{len(payload)}")
        self.assertEqual(body, payload[4:16])

        st416, _, body416 = buf.read_range("bytes=999-1005")
        self.assertEqual(st416, 416)
        self.assertEqual(body416, b"")

        conj = spacex_spx.ConjunctionLedger().record_assessment(
            object_id="OBJ-1",
            ephemeris_uncertainty_km=0.12,
            miss_distance_km=1.9,
            delta_v_mps=0.25,
            rationale="advisory only",
        )
        self.assertFalse(conj["flight_control_authorized"])
        self.assertFalse(conj["executed"])

        traj = spacex_spx.BrailleTrajectory().render_trajectory([[0.8, 0.2]] * 8, cols=72)
        self.assertEqual(len(traj["braille_rows"][0]), 72)


class TestClaireGrimesToolkitM11(_IsolatedEnvMixin, unittest.TestCase):
    def test_dual_alias_equality_and_unknown_rejection(self) -> None:
        for num in range(1, 6):
            c_item = claire_grimes.resolve_improvement_id(f"CLAIRE-0{num}")
            g_item = claire_grimes.resolve_improvement_id(f"GRIMES-0{num}")
            self.assertEqual(c_item, g_item)
            self.assertEqual(_recursive_text(c_item), _recursive_text(g_item))
        with self.assertRaises((KeyError, ValueError)):
            claire_grimes.resolve_improvement_id("CLAIRE-99")
        with self.assertRaises((KeyError, ValueError)):
            claire_grimes.resolve_improvement_id("UNKNOWN-01")
        with self.assertRaises(ValueError):
            claire_grimes.resolve_improvement_id("")

    def test_elf_provenance_stage_cymatic_cocreate_and_vault(self) -> None:
        elf = claire_grimes.ElfProvenance().create_manifest(b"VOCAL_DATA" * 8, b"INST_DATA" * 8)
        self.assertEqual(elf["split_pct"], [50, 50])
        self.assertEqual(len(elf["manifest_sha256"]), 64)

        sync = claire_grimes.StageChiasmSync().evaluate_sync(
            [0.4, 0.3, 0.2, 0.1],
            [0.9, 0.05, 0.03, 0.02],
            jitter_ms=12.5,
            xrun_count=1,
        )
        self.assertTrue(sync["shadow_crossfade_advised"])
        self.assertEqual(sync["cloud_latency_ms"], 0)
        self.assertFalse(sync["executed"])

        cym_mat = [
            [0.08 + 0.40 * ((r + c) % 2) for c in range(24)]
            for r in range(12)
        ]
        cym = claire_grimes.CymaticBraille().render_score(
            cym_mat, [0.4, 0.3, 0.2, 0.1], cols=72, dilate=False
        )
        self.assertTrue(0.12 <= cym["dot_density"] <= 0.65)
        self.assertTrue(cym["zero_cdn"])
        self.assertIn("<svg", cym["svg"])

        gate = claire_grimes.LoreCoCreateGate()
        gate.register_node("m0", "canonical_master", "a" * 64)
        gate.register_node("r1", "community_derivative", "b" * 64, parent_id="m0")
        gate.register_node("r2", "community_derivative", "c" * 64, parent_id="r1")
        lineage = gate.trace_lineage("r2")
        self.assertEqual(lineage["root_master_id"], "m0")
        self.assertEqual(lineage["generation_depth"], 2)

        vault = claire_grimes.LoreVaultDAG()
        cap = vault.capture_take(
            "t1",
            stem_bytes=b"AUDIO_BYTES" * 4,
            bpm=128.0,
            musical_key="Am",
            cc_curve=[0.2, 0.5],
            preset={"filter": 800},
        )
        restored = vault.restore_take("t1")
        self.assertEqual(cap["ui_popups"], 0)
        self.assertEqual(restored["take_sha256"], cap["take_sha256"])


class TestDossiersTelemetryAndInvariantsM11(_IsolatedEnvMixin, unittest.TestCase):
    def test_exact_24_episode_fieldglass_telemetry_parity(self) -> None:
        expected = {
            "chatgpt": (6, 5, -1, 3, 4, 0.419955, 2.7849, 2.5296, 0.2975, 0.3045, ["det_sandbox"]),
            "anthropic": (5, 5, 0, 3, 4, 0.389288, 2.8693, 2.4735, 0.2611, 0.3148, ["invariant_pinned", "mcp_sandboxed"]),
            "grok": (5, 5, 0, 3, 4, 0.467714, 2.7544, 2.5235, 0.2924, 0.311, ["primary_grounded"]),
            "spacex": (6, 5, -1, 3, 4, 0.386209, 2.7798, 2.5337, 0.2735, 0.3036, ["chiasm_margin_ok"]),
            "claire-grimes": (6, 5, -1, 3, 3, 0.430585, 2.8176, 2.499, 0.2702, 0.3199, ["elf_stem_sealed"]),
        }
        all_rep = dossiers.run_all_dossiers()
        for slug, exp in expected.items():
            sub = all_rep["subjects"][slug]
            tel = sub["telemetry"]
            ch = tel["chiasm_nexus"]
            self.assertEqual(len(tel["episodes_8"]), 24)
            self.assertEqual(ch["past_a_tau"], exp[0])
            self.assertEqual(ch["future_a_tau"], exp[1])
            self.assertEqual(ch["chiasm_shift"], exp[2])
            self.assertEqual(tel["past_a014"], exp[3])
            self.assertEqual(tel["future_a014"], exp[4])
            self.assertAlmostEqual(ch["effective_information_bits"], exp[5], places=6)
            self.assertEqual(tel["h1_past_bits"], exp[6])
            self.assertEqual(tel["h1_future_bits"], exp[7])
            self.assertEqual(tel["m4_past_purity"], exp[8])
            self.assertEqual(tel["m4_future_purity"], exp[9])
            self.assertEqual(tel["tomography"]["structural_invariants"], exp[10])

    def test_verify_invariants_on_dossiers_package(self) -> None:
        dossiers_dir = pathlib.Path(__file__).resolve().parents[1] / "dossiers"
        rep = verify_invariants(dossiers_dir, check_workspace_mds=False, check_external=False)
        self.assertTrue(rep["passed"], f"Violations: {rep['violations']}")
        self.assertEqual(rep["md_files_found"], 0)
        self.assertEqual(rep["third_party_core_imports"], [])
        self.assertEqual(rep["git_add_a_found"], 0)


if __name__ == "__main__":
    unittest.main()
