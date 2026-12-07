"""Tests for settlement-006 6-habitat bus-closure audit & operations contribution v4."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.cli import main as cli_main
from wombmodels.settlement import REPO_NAME, ZONE_ID
from wombmodels.settlement_006 import (
    AUDIT_SCHEMA,
    BUS_CLOSURE_AUDIT_SITE_IDS,
    BUS_CLOSURE_REGIMES,
    ENCLOSED_HABITAT_SITE_IDS,
    GENERATED_BY_COMMAND,
    MICROGRAVITY_CREWED_SITE_IDS,
    PINNED_BUS_CLOSURE_INPUT_BYTES,
    PINNED_BUS_CLOSURE_INPUT_SHA256,
    PINNED_CONTRACT_BYTES,
    PINNED_CONTRACT_SHA256,
    PINNED_SCENARIO_BYTES,
    PINNED_SCENARIO_SHA256,
    TARGET_SITE_IDS,
    build_habitat_bus_closure_audit,
    build_settlement_006,
    emit_settlement_006,
    main as s006_main,
)
from wombmodels.settlement_006_contract import (
    CONTRIBUTION_SCHEMA,
    PRIMARY_TIE_BREAK_MODE,
    REQUIRED_CONTRIBUTION_KEYS,
    RETIRED_REPOS,
    canonical_json_bytes,
    load_scenario,
    load_strict_json,
    sha256_bytes,
    validate_contribution,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = REPO_ROOT / "examples"
SETTLEMENT_001_DIR = EXAMPLES / "settlement-001"
SETTLEMENT_002_DIR = EXAMPLES / "settlement-002"
SETTLEMENT_003_DIR = EXAMPLES / "settlement-003"
SETTLEMENT_004_DIR = EXAMPLES / "settlement-004"
SETTLEMENT_005_DIR = EXAMPLES / "settlement-005"
SETTLEMENT_006_DIR = EXAMPLES / "settlement-006"

SCENARIO_PATH = SETTLEMENT_006_DIR / "scenario.json"
BUS_CLOSURE_INPUT_PATH = SETTLEMENT_006_DIR / "habitat-bus-closure-input.json"
AUDIT_PATH = SETTLEMENT_006_DIR / "habitat-bus-closure-audit.json"
CONTRIBUTION_PATH = SETTLEMENT_006_DIR / "operations-contribution.json"
VENDORED_CONTRACT_PATH = REPO_ROOT / "src" / "wombmodels" / "settlement_006_contract.py"

AUDIT_006_SHA256_PIN = "975e983f30f470cd122213eee767eb0ca829d14932c84ba5a2b4789f3f249a07"
AUDIT_006_BYTES_PIN = 77157
CONTRIBUTION_006_SHA256_PIN = "882ae7e61b6d5ae0b8baf891c2e6d7207d1ac2fff82ea39bb59a94306d0a8359"
CONTRIBUTION_006_BYTES_PIN = 13082

# Regression pins ensuring settlement-001..005 and prior vendored/emitter modules
# stay completely untouched.
PRIOR_WAVE_PINS = (
    (SETTLEMENT_001_DIR / "scenario.json", 6432, "7f0afd3e4553a3ba2560fba8256aba6ba68c4c8fb0c75b495e51cb2317f73e00"),
    (SETTLEMENT_001_DIR / "contribution.json", 10752, "ceb2d955c49c32d6a346d26715bfd22744e2947ce6799ed0f86464675a0eab14"),
    (SETTLEMENT_002_DIR / "scenario.json", 9129, "6ea84242c01b3dfdb44ce62723e6de99651c0ccab531f7f120cfd0ea1b35e9ea"),
    (SETTLEMENT_002_DIR / "contribution.json", 62419, "ca599c0b51f1be9db316274b100e9c0610dea3498519acfd41bed7e009f41996"),
    (SETTLEMENT_002_DIR / "site-sensitivity-matrix.json", 52608, "cdf44df15dbd060599d64be785b9b09978948abe2b46e9d914a0eeb33c630f28"),
    (SETTLEMENT_003_DIR / "scenario.json", 11221, "c5ec0463af9f6ed752ff8cb39713ca837bd8c80b98f7d0114fa46f3c4c8219c6"),
    (SETTLEMENT_003_DIR / "operations-contribution.json", 6731, "bd0789fc37a422dac1783e5fe707923926c482c021d02cb4fe57c95dc6e215d3"),
    (REPO_ROOT / "src" / "wombmodels" / "settlement_operations.py", 43666, "fb45a5010c0db2917913efa9fc7dfab8d63b81b9a0612ff7718751b9122ec402"),
    (SETTLEMENT_004_DIR / "scenario.json", 12094, "a6294aebab8d506ac3039c3cfb3256060952581cf8ce54d9908264246b12846b"),
    (SETTLEMENT_004_DIR / "operations-contribution.json", 8107, "0bd1c3d5035e1d9761a36d460bc6471621a3b5f7c22417a46205e53de0aaf23e"),
    (REPO_ROOT / "src" / "wombmodels" / "settlement_004_contract.py", 47100, "79caca0e4e5c874382bf08ba822a8ce6b73cd934e2cd99ef1244705afa416a47"),
    (REPO_ROOT / "src" / "wombmodels" / "settlement_004.py", 14223, "5ef230d162c1abb2671785950089fdd304e9b381ce70dd19bc433aeb8702ee7e"),
    (SETTLEMENT_005_DIR / "scenario.json", 15581, "0be359efe13d7fd471f9e825d8a384507638dda0080895e984ff94ad61611217"),
    (SETTLEMENT_005_DIR / "operations-contribution.json", 11206, "022cd17360339b752534eebf11821ed5fb1bf3590150c2198b93210f64ecd231"),
    (REPO_ROOT / "src" / "wombmodels" / "settlement_005_contract.py", 66976, "e7835fac2ac0c7d4af753f0c92c229546ca0ee2c5e6a015a1b4ac8db3dfd5607"),
    (REPO_ROOT / "src" / "wombmodels" / "settlement_005.py", 18926, "7a2f692fa13f99a763fb314bfd74b03c9ee4e7db14a51d3e9d7efcc33f51fb50"),
)


class Settlement006PinAndAuditTests(unittest.TestCase):
    def test_vendored_phase1_pins_match_exact_bytes_and_sha256(self):
        for path, expected_bytes, expected_sha in (
            (VENDORED_CONTRACT_PATH, PINNED_CONTRACT_BYTES, PINNED_CONTRACT_SHA256),
            (SCENARIO_PATH, PINNED_SCENARIO_BYTES, PINNED_SCENARIO_SHA256),
            (BUS_CLOSURE_INPUT_PATH, PINNED_BUS_CLOSURE_INPUT_BYTES, PINNED_BUS_CLOSURE_INPUT_SHA256),
        ):
            with self.subTest(path=str(path.relative_to(REPO_ROOT))):
                raw = path.read_bytes()
                self.assertEqual(len(raw), expected_bytes)
                self.assertEqual(sha256_bytes(raw), expected_sha)
                self.assertNotIn(b"\r\n", raw)

    def test_committed_audit_and_contribution_match_pins_and_validator(self):
        scenario, scenario_sha = load_scenario(SCENARIO_PATH)
        self.assertEqual(scenario_sha, PINNED_SCENARIO_SHA256)
        self.assertEqual(scenario["primary_tie_break_mode"], PRIMARY_TIE_BREAK_MODE)

        audit_obj, audit_raw = load_strict_json(AUDIT_PATH)
        self.assertEqual(len(audit_raw), AUDIT_006_BYTES_PIN)
        self.assertEqual(sha256_bytes(audit_raw), AUDIT_006_SHA256_PIN)
        self.assertNotIn(b"\r\n", audit_raw)
        self.assertEqual(audit_raw, canonical_json_bytes(audit_obj))
        self.assertEqual(audit_obj["schema"], AUDIT_SCHEMA)

        contrib_obj, contrib_raw = load_strict_json(CONTRIBUTION_PATH)
        self.assertEqual(len(contrib_raw), CONTRIBUTION_006_BYTES_PIN)
        self.assertEqual(sha256_bytes(contrib_raw), CONTRIBUTION_006_SHA256_PIN)
        self.assertNotIn(b"\r\n", contrib_raw)
        self.assertEqual(contrib_raw, canonical_json_bytes(contrib_obj))

        errors = validate_contribution(
            contrib_obj,
            scenario,
            scenario_sha,
            repo_root=REPO_ROOT,
            raise_on_error=False,
        )
        self.assertEqual(errors, [])

    def test_deterministic_reemit_api_module_cli_and_wombmodels_cli(self):
        committed_audit = AUDIT_PATH.read_bytes()
        committed_contrib = CONTRIBUTION_PATH.read_bytes()

        with tempfile.TemporaryDirectory() as temporary:
            tmp_root = Path(temporary)
            api_audit = tmp_root / "api-audit.json"
            api_contrib = tmp_root / "api-contrib.json"
            mod_audit = tmp_root / "mod-audit.json"
            mod_contrib = tmp_root / "mod-contrib.json"
            cli_audit = tmp_root / "cli-audit.json"
            cli_contrib = tmp_root / "cli-contrib.json"

            summary = emit_settlement_006(
                SCENARIO_PATH,
                api_contrib,
                bus_closure_input_path=BUS_CLOSURE_INPUT_PATH,
                audit_out_path=api_audit,
                repo_root=REPO_ROOT,
            )
            self.assertEqual(summary["schema"], CONTRIBUTION_SCHEMA)
            self.assertEqual(summary["scenario_id"], "settlement-006")
            self.assertEqual(summary["scenario_sha256"], PINNED_SCENARIO_SHA256)
            self.assertEqual(summary["tasks_count"], 4)
            self.assertEqual(summary["capabilities_count"], 0)
            self.assertEqual(summary["longevity_links_count"], 2)
            self.assertEqual(summary["dependencies_count"], 4)
            self.assertEqual(summary["contribution_sha256"], CONTRIBUTION_006_SHA256_PIN)
            self.assertEqual(summary["audit_sha256"], AUDIT_006_SHA256_PIN)
            self.assertEqual(api_audit.read_bytes(), committed_audit)
            self.assertEqual(api_contrib.read_bytes(), committed_contrib)

            mod_stdout = io.StringIO()
            with redirect_stdout(mod_stdout):
                status = s006_main([
                    "emit",
                    "--scenario", str(SCENARIO_PATH),
                    "--bus-closure-input", str(BUS_CLOSURE_INPUT_PATH),
                    "--audit-out", str(mod_audit),
                    "--out", str(mod_contrib),
                    "--repo-root", str(REPO_ROOT),
                ])
            self.assertEqual(status, 0)
            mod_summary = json.loads(mod_stdout.getvalue())
            self.assertEqual(mod_summary["audit_sha256"], AUDIT_006_SHA256_PIN)
            self.assertEqual(mod_summary["contribution_sha256"], CONTRIBUTION_006_SHA256_PIN)
            self.assertEqual(mod_audit.read_bytes(), committed_audit)
            self.assertEqual(mod_contrib.read_bytes(), committed_contrib)

            cli_stdout = io.StringIO()
            with redirect_stdout(cli_stdout):
                status = cli_main([
                    "emit-settlement-006",
                    "--scenario", str(SCENARIO_PATH),
                    "--bus-closure-input", str(BUS_CLOSURE_INPUT_PATH),
                    "--audit-out", str(cli_audit),
                    "--out", str(cli_contrib),
                    "--repo-root", str(REPO_ROOT),
                ])
            self.assertEqual(status, 0)
            cli_summary = json.loads(cli_stdout.getvalue())
            self.assertEqual(cli_summary["audit_sha256"], AUDIT_006_SHA256_PIN)
            self.assertEqual(cli_summary["contribution_sha256"], CONTRIBUTION_006_SHA256_PIN)
            self.assertEqual(cli_audit.read_bytes(), committed_audit)
            self.assertEqual(cli_contrib.read_bytes(), committed_contrib)

            chk_stdout = io.StringIO()
            with redirect_stdout(chk_stdout):
                chk_status = s006_main(["check"])
            self.assertEqual(chk_status, 0)
            self.assertIn("OK:", chk_stdout.getvalue())

            # Tampered audit fails check with DRIFT
            tampered_audit = tmp_root / "tampered-audit.json"
            tampered_audit.write_bytes(committed_audit + b"\n")
            chk_stderr = io.StringIO()
            with redirect_stderr(chk_stderr):
                drift_status = s006_main(["check", "--audit", str(tampered_audit)])
            self.assertEqual(drift_status, 2)
            self.assertIn("DRIFT:", chk_stderr.getvalue())

    def test_bus_closure_audit_evaluators_and_dimensionless_boundaries(self):
        audit, _ = load_strict_json(AUDIT_PATH)
        self.assertEqual(audit["schema"], AUDIT_SCHEMA)
        self.assertEqual(audit["scenario_id"], "settlement-006")
        self.assertEqual(audit["scenario_sha256"], PINNED_SCENARIO_SHA256)
        self.assertEqual(audit["repo"], REPO_NAME)
        self.assertEqual(audit["zone_id"], ZONE_ID)

        flags = audit["boundary_flags"]
        self.assertIs(flags["dimensionless_only"], True)
        self.assertIs(flags["biological_measurements"], False)
        self.assertIs(flags["physiologically_calibrated"], False)
        self.assertIs(flags["human_gestation_prediction"], False)
        self.assertIs(flags["life_support_validation"], False)
        self.assertIs(flags["culture_chamber_specification"], False)
        self.assertIs(flags["real_habitat_coupling"], False)
        self.assertIs(flags["readiness_or_safety_score_emitted"], False)
        self.assertIs(flags["physical_flight_ready"], False)
        self.assertIs(flags["habitability_assessed"], False)
        self.assertEqual(flags["sustainability"], "not_assessed")
        self.assertEqual(flags["building_gates_status"], "BG-001..015 UNRESOLVED")

        regimes = audit["regime_comparison"]
        self.assertEqual(set(regimes.keys()), set(BUS_CLOSURE_REGIMES))
        self.assertEqual(regimes["baseline_unmitigated"]["scenario_count"], 7)
        self.assertEqual(regimes["baseline_unmitigated"]["n_shortfall_scenarios"], 7)
        self.assertEqual(regimes["baseline_unmitigated"]["n_nominal_scenarios"], 0)
        self.assertEqual(regimes["baseline_unmitigated"]["n_scenarios_4x_service_gap_saturated"], 6)

        self.assertEqual(regimes["led_only_4p0"]["scenario_count"], 6)
        self.assertEqual(regimes["led_only_4p0"]["n_shortfall_scenarios"], 6)
        self.assertEqual(regimes["led_only_4p0"]["n_nominal_scenarios"], 0)
        self.assertEqual(regimes["led_only_4p0"]["n_scenarios_4x_service_gap_saturated"], 6)

        self.assertEqual(regimes["bus_closed"]["scenario_count"], 7)
        self.assertEqual(regimes["bus_closed"]["n_nominal_scenarios"], 7)
        self.assertEqual(regimes["bus_closed"]["n_shortfall_scenarios"], 0)
        self.assertEqual(regimes["bus_closed"]["n_scenarios_4x_service_gap_saturated"], 0)
        self.assertEqual(regimes["bus_closed"]["min_service_fraction"], 1.0)

        progression = audit["per_site_closure_progression"]
        self.assertEqual([row["site_id"] for row in progression], list(BUS_CLOSURE_AUDIT_SITE_IDS))
        by_site = {row["site_id"]: row for row in progression}
        self.assertIsNone(by_site["satellite-platform"]["led_only_4p0"])
        self.assertEqual(
            by_site["satellite-platform"]["neonatal_support_research_site_applicability"],
            "not_applicable_uncrewed_platform",
        )
        for site_id in ENCLOSED_HABITAT_SITE_IDS:
            row = by_site[site_id]
            self.assertEqual(row["baseline_unmitigated"]["support_state"], "shortfall")
            self.assertEqual(row["led_only_4p0"]["support_state"], "shortfall")
            self.assertTrue(row["led_only_4p0"]["service_gap_saturated_4x"])
            self.assertEqual(row["bus_closed"]["support_state"], "nominal")
            self.assertTrue(row["bus_closure_clears_external_interface_flags"])

        ev = audit["evaluators"]
        self.assertEqual(ev["habitat_interface"]["aggregate"]["n_sites"], 20)
        self.assertEqual(ev["habitat_interface"]["aggregate"]["support_state_counts"]["nominal"], 7)
        self.assertEqual(ev["habitat_interface"]["aggregate"]["support_state_counts"]["shortfall"], 13)
        self.assertEqual(ev["habitat_stress"]["aggregate"]["n_sites"], 20)
        self.assertIs(ev["habitat_stress"]["readiness_or_safety_score_emitted"], False)
        self.assertEqual(
            ev["habitat_stress"]["aggregate"]["station_contention_aggregate"]["shared_station_4x"]["n_sites_service_gap_saturated"],
            12,
        )
        self.assertEqual(
            ev["multi_unit_contention"]["qualification_status"],
            "dimensionless_software_checks_passed",
        )
        self.assertIs(ev["multi_unit_contention"]["no_fault_isolated_matches_twin"], True)
        self.assertIs(
            ev["multi_unit_contention"]["hidden_contention_check"]["contention_boundary_blind"],
            True,
        )
        self.assertEqual(ev["multi_unit_contention"]["cross_unit_propagation_cases_detected"], 6)
        self.assertEqual(ev["multi_unit_contention"]["total_fault_variant_cases"], 6)

        self.assertEqual(ev["sensor_failover"]["fallback_active_variant_count"], 3)
        self.assertEqual(ev["sensor_failover"]["detected_fault_samples_across_variants"], 24)
        self.assertEqual(ev["sensor_failover"]["total_fault_samples_across_variants"], 30)
        self.assertEqual(ev["sensor_failover"]["false_alarm_samples_across_variants"], 0)
        self.assertIs(
            ev["sensor_failover"]["sensor_contract"]["internal_tissue_observed_by_fallback"],
            False,
        )

    def test_contribution_v4_semantics_longevity_and_candidate_exclusion(self):
        contrib, _ = load_strict_json(CONTRIBUTION_PATH)
        self.assertEqual(set(contrib.keys()), REQUIRED_CONTRIBUTION_KEYS)
        self.assertEqual(contrib["schema"], CONTRIBUTION_SCHEMA)
        self.assertEqual(contrib["scenario_id"], "settlement-006")
        self.assertEqual(contrib["scenario_sha256"], PINNED_SCENARIO_SHA256)
        self.assertEqual(contrib["repo"], REPO_NAME)
        self.assertEqual(contrib["zone_id"], ZONE_ID)
        self.assertEqual(contrib["generated_by"], GENERATED_BY_COMMAND)
        self.assertEqual(contrib["capabilities"], [])

        tasks_by_id = {t["task_id"]: t for t in contrib["tasks"]}
        self.assertEqual(
            set(tasks_by_id.keys()),
            {
                "artificial-womb-models:perfusion-exchange-twin-sweeps",
                "artificial-womb-models:parameter-boundary-assumption-audit",
                "artificial-womb-models:microgravity-contention-sensor-failover-observability",
                "artificial-womb-models:habitat-bus-closure-dimensionless-stress-audit",
            },
        )
        bus_task = tasks_by_id["artificial-womb-models:habitat-bus-closure-dimensionless-stress-audit"]
        self.assertEqual(bus_task["safety_class"], "S0_software_only")
        self.assertEqual(bus_task["hours_per_week"], "0.5")
        self.assertEqual(bus_task["site_ids"], sorted(ENCLOSED_HABITAT_SITE_IDS))
        self.assertEqual(bus_task["required_skills"], ["data_review_evidence"])
        self.assertEqual(bus_task["longevity_hallmarks"], [])
        self.assertEqual(bus_task["source_ref"], "src/wombmodels/settlement_006.py")

        for task in contrib["tasks"]:
            self.assertNotIn("satellite-platform", task["site_ids"])
            self.assertNotIn("earth-surface-rural-florida", task["site_ids"])
            self.assertTrue((REPO_ROOT / task["source_ref"]).is_file())

        dep_repos = [dep["on_repo"] for dep in contrib["dependencies"]]
        self.assertEqual(
            dep_repos,
            [
                "bioprinting-workbench",
                "habitat-resource-sandbox",
                "regen-workbench",
                "uniStemCourseSimulators",
            ],
        )
        for retired in RETIRED_REPOS:
            self.assertNotIn(retired, dep_repos)

        links = contrib["longevity_links"]
        self.assertEqual(len(links), 2)
        for link in links:
            self.assertEqual(link["hallmarks"], ["altered_intercellular_communication"])
            self.assertEqual(link["approach"], "organ_replacement_or_perfusion")
            self.assertEqual(link["evidence_level"], "in_silico_model")
            self.assertEqual(link["evidence_depth"], "in_silico_or_synthetic_only")
            self.assertEqual(
                link["owner_review_status"], "not_applicable_synthetic_or_curriculum"
            )
            self.assertTrue((REPO_ROOT / link["source_ref"]).is_file())

        note = contrib["longevity_note"]
        for candidate_rel in (
            "config/observations/eixarch_2026_ep09_20_il6_candidate.json",
            "config/observations/holm_2017_term_amino_acid_concentrations_candidate.json",
        ):
            self.assertIn(candidate_rel, note)
            self.assertTrue((REPO_ROOT / candidate_rel).is_file())
        self.assertIn("chronic_inflammation", note)
        self.assertIn("deregulated_nutrient_sensing", note)
        self.assertIn("excluded", note.lower())

        gates_joined = "\n".join(contrib["gates"])
        self.assertIn("BG-001..015", gates_joined)
        self.assertIn("not_assessed", gates_joined)
        self.assertIn("physical_flight_ready=false", gates_joined)
        self.assertIn("habitability_assessed=false", gates_joined)
        self.assertIn("prefer_non_humanoid_stationary_first", gates_joined)
        self.assertIn("habitat-bus-closure-audit.json", gates_joined)

    def test_no_host_workspace_or_tmp_paths_in_settlement_006_files(self):
        forbidden_workspace = "/" + "workspace/"
        forbidden_tmp = "/" + "tmp/"
        for rel in (
            "src/wombmodels/settlement_006.py",
            "examples/settlement-006/scenario.json",
            "examples/settlement-006/habitat-bus-closure-input.json",
            "examples/settlement-006/habitat-bus-closure-audit.json",
            "examples/settlement-006/operations-contribution.json",
            "docs/settlement-006.md",
            "tests/test_settlement_006.py",
        ):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn(forbidden_workspace, text, f"host workspace path in {rel}")
            if rel.startswith("examples/"):
                self.assertNotIn(forbidden_tmp, text, f"tmp path in {rel}")


class Settlement006GuardrailTests(unittest.TestCase):
    def test_rejects_existing_output_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            tmp_root = Path(temporary)
            existing = tmp_root / "already.json"
            existing.write_bytes(b"keep")

            with self.assertRaisesRegex(InputError, "already exists"):
                emit_settlement_006(SCENARIO_PATH, existing, repo_root=REPO_ROOT)
            self.assertEqual(existing.read_bytes(), b"keep")

            symlink_scenario = tmp_root / "link-scenario.json"
            try:
                symlink_scenario.symlink_to(SCENARIO_PATH)
            except (OSError, NotImplementedError):
                self.skipTest("platform does not permit symlinks")
            with self.assertRaisesRegex(InputError, "symlink"):
                build_settlement_006(symlink_scenario)
            with self.assertRaisesRegex(InputError, "symlink"):
                build_habitat_bus_closure_audit(scenario_path=symlink_scenario)

    def test_contract_rejects_retired_repo_and_overclaiming_depth(self):
        scenario, scenario_sha = load_scenario(SCENARIO_PATH)
        contrib, _ = load_strict_json(CONTRIBUTION_PATH)

        mutated_dep = json.loads(json.dumps(contrib))
        mutated_dep["dependencies"].append(
            {"on_repo": "open-perfusion-rig", "reason": "retired test"}
        )
        errors_dep = validate_contribution(
            mutated_dep, scenario, scenario_sha, repo_root=REPO_ROOT, raise_on_error=False
        )
        self.assertTrue(any("open-perfusion-rig" in e and "retired" in e for e in errors_dep))

        mutated_depth = json.loads(json.dumps(contrib))
        mutated_depth["longevity_links"][0]["evidence_depth"] = "E3_in_vivo_model"
        errors_depth = validate_contribution(
            mutated_depth, scenario, scenario_sha, repo_root=REPO_ROOT, raise_on_error=False
        )
        self.assertTrue(any("cannot claim empirical evidence_depth" in e for e in errors_depth))

    def test_prior_settlement_001_through_005_remain_byte_identical(self):
        for path, expected_bytes, expected_sha in PRIOR_WAVE_PINS:
            with self.subTest(path=str(path.relative_to(REPO_ROOT))):
                raw = path.read_bytes()
                self.assertEqual(len(raw), expected_bytes)
                self.assertEqual(sha256_bytes(raw), expected_sha)


if __name__ == "__main__":
    unittest.main()
