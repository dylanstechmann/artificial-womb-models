"""Tests for the settlement-005 operations & longevity contribution emitter."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.cli import main
from wombmodels.settlement import REPO_NAME, ZONE_ID
from wombmodels.settlement_005 import (
    ENCLOSED_HABITAT_SITE_IDS,
    GENERATED_BY_COMMAND,
    MICROGRAVITY_CREWED_SITE_IDS,
    TARGET_SITE_IDS,
    build_settlement_005,
    emit_settlement_005,
)
from wombmodels.settlement_005_contract import (
    CONTRIBUTION_SCHEMA,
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
SCENARIO_PATH = SETTLEMENT_005_DIR / "scenario.json"
CONTRIBUTION_PATH = SETTLEMENT_005_DIR / "operations-contribution.json"
VENDORED_CONTRACT_PATH = REPO_ROOT / "src" / "wombmodels" / "settlement_005_contract.py"
VENDORED_S003_OPS_PATH = REPO_ROOT / "src" / "wombmodels" / "settlement_operations.py"
VENDORED_S004_CONTRACT_PATH = REPO_ROOT / "src" / "wombmodels" / "settlement_004_contract.py"
SETTLEMENT_004_MODULE_PATH = REPO_ROOT / "src" / "wombmodels" / "settlement_004.py"

SCENARIO_005_SHA256_PIN = "0be359efe13d7fd471f9e825d8a384507638dda0080895e984ff94ad61611217"
SCENARIO_005_BYTES_PIN = 15581
VENDORED_CONTRACT_SHA256_PIN = "e7835fac2ac0c7d4af753f0c92c229546ca0ee2c5e6a015a1b4ac8db3dfd5607"
VENDORED_CONTRACT_BYTES_PIN = 66976
CONTRIBUTION_005_SHA256_PIN = "022cd17360339b752534eebf11821ed5fb1bf3590150c2198b93210f64ecd231"
CONTRIBUTION_005_BYTES_PIN = 11206

# Regression pins ensuring settlement-001..004 and prior vendored/emitter modules
# stay completely untouched.
PRIOR_WAVE_PINS = (
    (SETTLEMENT_001_DIR / "scenario.json", 6432, "7f0afd3e4553a3ba2560fba8256aba6ba68c4c8fb0c75b495e51cb2317f73e00"),
    (SETTLEMENT_001_DIR / "contribution.json", 10752, "ceb2d955c49c32d6a346d26715bfd22744e2947ce6799ed0f86464675a0eab14"),
    (SETTLEMENT_002_DIR / "scenario.json", 9129, "6ea84242c01b3dfdb44ce62723e6de99651c0ccab531f7f120cfd0ea1b35e9ea"),
    (SETTLEMENT_002_DIR / "contribution.json", 62419, "ca599c0b51f1be9db316274b100e9c0610dea3498519acfd41bed7e009f41996"),
    (SETTLEMENT_002_DIR / "site-sensitivity-matrix.json", 52608, "cdf44df15dbd060599d64be785b9b09978948abe2b46e9d914a0eeb33c630f28"),
    (SETTLEMENT_003_DIR / "scenario.json", 11221, "c5ec0463af9f6ed752ff8cb39713ca837bd8c80b98f7d0114fa46f3c4c8219c6"),
    (SETTLEMENT_003_DIR / "operations-contribution.json", 6731, "bd0789fc37a422dac1783e5fe707923926c482c021d02cb4fe57c95dc6e215d3"),
    (VENDORED_S003_OPS_PATH, 43666, "fb45a5010c0db2917913efa9fc7dfab8d63b81b9a0612ff7718751b9122ec402"),
    (SETTLEMENT_004_DIR / "scenario.json", 12094, "a6294aebab8d506ac3039c3cfb3256060952581cf8ce54d9908264246b12846b"),
    (SETTLEMENT_004_DIR / "operations-contribution.json", 8107, "0bd1c3d5035e1d9761a36d460bc6471621a3b5f7c22417a46205e53de0aaf23e"),
    (VENDORED_S004_CONTRACT_PATH, 47100, "79caca0e4e5c874382bf08ba822a8ce6b73cd934e2cd99ef1244705afa416a47"),
    (SETTLEMENT_004_MODULE_PATH, 14223, "5ef230d162c1abb2671785950089fdd304e9b381ce70dd19bc433aeb8702ee7e"),
)


class Settlement005PinAndValidationTests(unittest.TestCase):
    def test_vendored_scenario_and_contract_match_pinned_sha256(self):
        scenario_raw = SCENARIO_PATH.read_bytes()
        self.assertEqual(len(scenario_raw), SCENARIO_005_BYTES_PIN)
        self.assertEqual(sha256_bytes(scenario_raw), SCENARIO_005_SHA256_PIN)
        self.assertNotIn(b"\r\n", scenario_raw)

        contract_raw = VENDORED_CONTRACT_PATH.read_bytes()
        self.assertEqual(len(contract_raw), VENDORED_CONTRACT_BYTES_PIN)
        self.assertEqual(sha256_bytes(contract_raw), VENDORED_CONTRACT_SHA256_PIN)
        self.assertNotIn(b"\r\n", contract_raw)

    def test_committed_contribution_matches_pin_canonical_bytes_and_validator(self):
        scenario, scenario_sha = load_scenario(SCENARIO_PATH)
        self.assertEqual(scenario_sha, SCENARIO_005_SHA256_PIN)

        contrib_obj, contrib_raw = load_strict_json(CONTRIBUTION_PATH)
        self.assertEqual(len(contrib_raw), CONTRIBUTION_005_BYTES_PIN)
        self.assertEqual(sha256_bytes(contrib_raw), CONTRIBUTION_005_SHA256_PIN)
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

    def test_deterministic_reemit_api_and_cli_match_committed_bytes(self):
        committed = CONTRIBUTION_PATH.read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            tmp_root = Path(temporary)
            api_out = tmp_root / "api-operations-contribution.json"
            cli_out = tmp_root / "cli-operations-contribution.json"

            summary = emit_settlement_005(
                SCENARIO_PATH, api_out, repo_root=REPO_ROOT
            )
            self.assertEqual(summary["schema"], CONTRIBUTION_SCHEMA)
            self.assertEqual(summary["scenario_id"], "settlement-005")
            self.assertEqual(summary["scenario_sha256"], SCENARIO_005_SHA256_PIN)
            self.assertEqual(summary["repo"], REPO_NAME)
            self.assertEqual(summary["zone_id"], ZONE_ID)
            self.assertEqual(summary["tasks_count"], 3)
            self.assertEqual(summary["capabilities_count"], 0)
            self.assertEqual(summary["longevity_links_count"], 2)
            self.assertEqual(summary["dependencies_count"], 4)
            self.assertEqual(summary["contribution_sha256"], CONTRIBUTION_005_SHA256_PIN)
            self.assertEqual(summary["contribution_bytes"], CONTRIBUTION_005_BYTES_PIN)
            self.assertEqual(api_out.read_bytes(), committed)

            stdout = io.StringIO()
            with redirect_stdout(stdout):
                status = main([
                    "emit-settlement-005",
                    "--scenario", str(SCENARIO_PATH),
                    "--out", str(cli_out),
                    "--repo-root", str(REPO_ROOT),
                ])
            self.assertEqual(status, 0)
            cli_summary = json.loads(stdout.getvalue())
            self.assertEqual(cli_summary["schema"], CONTRIBUTION_SCHEMA)
            self.assertEqual(cli_summary["scenario_id"], "settlement-005")
            self.assertEqual(cli_summary["scenario_sha256"], SCENARIO_005_SHA256_PIN)
            self.assertEqual(cli_summary["tasks_count"], 3)
            self.assertEqual(cli_summary["dependencies_count"], 4)
            self.assertEqual(cli_summary["contribution_sha256"], CONTRIBUTION_005_SHA256_PIN)
            self.assertEqual(cli_summary["contribution_bytes"], CONTRIBUTION_005_BYTES_PIN)
            self.assertEqual(cli_out.read_bytes(), committed)

    def test_contribution_semantics_tasks_dependencies_longevity_and_boundaries(self):
        contrib, _ = load_strict_json(CONTRIBUTION_PATH)
        self.assertEqual(set(contrib.keys()), REQUIRED_CONTRIBUTION_KEYS)
        self.assertEqual(contrib["schema"], CONTRIBUTION_SCHEMA)
        self.assertEqual(contrib["scenario_id"], "settlement-005")
        self.assertEqual(contrib["scenario_sha256"], SCENARIO_005_SHA256_PIN)
        self.assertEqual(contrib["repo"], REPO_NAME)
        self.assertEqual(contrib["zone_id"], ZONE_ID)
        self.assertEqual(contrib["generated_by"], GENERATED_BY_COMMAND)
        self.assertEqual(contrib["capabilities"], [])

        expected_sites = sorted((*ENCLOSED_HABITAT_SITE_IDS, "deep-space-ship"))
        self.assertEqual(list(TARGET_SITE_IDS), expected_sites)
        self.assertEqual(list(MICROGRAVITY_CREWED_SITE_IDS), ["deep-space-ship", "orbital-station"])
        self.assertEqual(len(expected_sites), 7)
        self.assertNotIn("satellite-platform", expected_sites)
        self.assertNotIn("earth-surface-rural-florida", expected_sites)

        tasks_by_id = {t["task_id"]: t for t in contrib["tasks"]}
        self.assertEqual(
            set(tasks_by_id.keys()),
            {
                "artificial-womb-models:perfusion-exchange-twin-sweeps",
                "artificial-womb-models:parameter-boundary-assumption-audit",
                "artificial-womb-models:microgravity-contention-sensor-failover-observability",
            },
        )

        sweeps = tasks_by_id["artificial-womb-models:perfusion-exchange-twin-sweeps"]
        self.assertEqual(sweeps["zone_id"], ZONE_ID)
        self.assertEqual(sweeps["required_skills"], ["data_review_evidence"])
        self.assertEqual(sweeps["safety_class"], "S0_software_only")
        self.assertEqual(sweeps["hours_per_week"], "2")
        self.assertEqual(sweeps["site_ids"], expected_sites)
        self.assertEqual(sweeps["longevity_hallmarks"], ["altered_intercellular_communication"])
        self.assertTrue((REPO_ROOT / sweeps["source_ref"]).is_file())

        audit = tasks_by_id["artificial-womb-models:parameter-boundary-assumption-audit"]
        self.assertEqual(audit["zone_id"], ZONE_ID)
        self.assertEqual(audit["required_skills"], ["data_review_evidence"])
        self.assertEqual(audit["safety_class"], "S3_crew_judgement_only")
        self.assertEqual(audit["hours_per_week"], "1")
        self.assertEqual(audit["site_ids"], expected_sites)
        self.assertEqual(audit["longevity_hallmarks"], ["altered_intercellular_communication"])
        self.assertTrue((REPO_ROOT / audit["source_ref"]).is_file())

        micro_obs = tasks_by_id[
            "artificial-womb-models:microgravity-contention-sensor-failover-observability"
        ]
        self.assertEqual(micro_obs["zone_id"], ZONE_ID)
        self.assertEqual(micro_obs["required_skills"], ["data_review_evidence"])
        self.assertEqual(micro_obs["safety_class"], "S0_software_only")
        self.assertEqual(micro_obs["hours_per_week"], "1")
        self.assertEqual(micro_obs["site_ids"], ["deep-space-ship", "orbital-station"])
        self.assertEqual(micro_obs["longevity_hallmarks"], [])
        self.assertEqual(micro_obs["source_ref"], "src/wombmodels/multi_unit_contention.py")
        self.assertTrue((REPO_ROOT / "src/wombmodels/multi_unit_contention.py").is_file())
        self.assertTrue((REPO_ROOT / "src/wombmodels/sensor_failover.py").is_file())
        self.assertIn("sensor_failover.py", micro_obs["title"])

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
        deps_by_repo = {dep["on_repo"]: dep["reason"] for dep in contrib["dependencies"]}
        self.assertIn("Krogh/slab", deps_by_repo["bioprinting-workbench"])
        self.assertIn("cross-ledger reconciliation", deps_by_repo["uniStemCourseSimulators"])

        links = contrib["longevity_links"]
        self.assertEqual(len(links), 2)
        self.assertEqual(
            {link["link_id"]: link["source_ref"] for link in links},
            {
                "artificial-womb-models:dimensionless-perfusate-boundary-exchange": "src/wombmodels/developmental_models.py",
                "artificial-womb-models:dimensionless-spatial-delivery-observability": "src/wombmodels/spatial_delivery.py",
            },
        )
        for link in links:
            self.assertTrue(link["link_id"].startswith("artificial-womb-models:"))
            self.assertEqual(link["approach"], "organ_replacement_or_perfusion")
            self.assertEqual(link["hallmarks"], ["altered_intercellular_communication"])
            self.assertEqual(link["evidence_level"], "in_silico_model")
            self.assertEqual(link["evidence_depth"], "in_silico_or_synthetic_only")
            self.assertEqual(
                link["owner_review_status"], "not_applicable_synthetic_or_curriculum"
            )
            self.assertIn("dimensionless", link["description"].lower())
            self.assertIn("no clinical", link["description"].lower())
            self.assertTrue((REPO_ROOT / link["source_ref"]).is_file())

        longevity_note = contrib["longevity_note"]
        self.assertIn("dimensionless in-silico", longevity_note.lower())
        self.assertIn("in_silico_or_synthetic_only", longevity_note)
        self.assertIn("not_applicable_synthetic_or_curriculum", longevity_note)
        self.assertIn("no clinical", longevity_note.lower())
        for candidate_rel in (
            "config/observations/eixarch_2026_ep09_20_il6_candidate.json",
            "config/observations/holm_2017_term_amino_acid_concentrations_candidate.json",
        ):
            self.assertIn(candidate_rel, longevity_note)
            self.assertTrue((REPO_ROOT / candidate_rel).is_file())
        self.assertIn("chronic_inflammation", longevity_note)
        self.assertIn("deregulated_nutrient_sensing", longevity_note)
        self.assertIn("excluded", longevity_note.lower())

        joined_gates = "\n".join(contrib["gates"])
        self.assertIn("BG-001..015", joined_gates)
        self.assertIn("not_assessed", joined_gates)
        self.assertIn("deep-space-ship", joined_gates)
        self.assertIn("comparative_transit_ledger", joined_gates)
        self.assertIn("physical_flight_ready=false", joined_gates)
        self.assertIn("habitability_assessed=false", joined_gates)
        self.assertIn(
            "habitat-resource-sandbox/examples/spaceship-concept-boundary.json",
            joined_gates,
        )
        self.assertIn("in_silico_or_synthetic_only", joined_gates)
        self.assertIn("not_applicable_synthetic_or_curriculum", joined_gates)
        self.assertIn("dimensionless in-silico", joined_gates.lower())
        self.assertIn("never equated with gestational time", joined_gates.lower())

    def test_no_host_workspace_paths_in_settlement_005_files(self):
        forbidden = "/" + "workspace/"
        for rel in (
            "src/wombmodels/settlement_005.py",
            "src/wombmodels/settlement_005_contract.py",
            "examples/settlement-005/scenario.json",
            "examples/settlement-005/operations-contribution.json",
            "docs/settlement-005.md",
            "tests/test_settlement_005.py",
        ):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn(forbidden, text, f"unexpected host path in {rel}")


class Settlement005GuardrailTests(unittest.TestCase):
    def test_rejects_existing_output_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            tmp_root = Path(temporary)
            existing = tmp_root / "already.json"
            existing.write_bytes(b"keep")

            with self.assertRaisesRegex(InputError, "already exists"):
                emit_settlement_005(SCENARIO_PATH, existing, repo_root=REPO_ROOT)
            self.assertEqual(existing.read_bytes(), b"keep")

            with redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main([
                        "emit-settlement-005",
                        "--scenario", str(SCENARIO_PATH),
                        "--out", str(existing),
                    ])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(existing.read_bytes(), b"keep")

            symlink_scenario = tmp_root / "link-scenario.json"
            try:
                symlink_scenario.symlink_to(SCENARIO_PATH)
            except (OSError, NotImplementedError):
                self.skipTest("platform does not permit symlinks")
            with self.assertRaisesRegex(InputError, "symlink"):
                build_settlement_005(symlink_scenario)

            symlink_out = tmp_root / "link-out.json"
            symlink_out.symlink_to(tmp_root / "target.json")
            with self.assertRaisesRegex(InputError, "already exists"):
                emit_settlement_005(SCENARIO_PATH, symlink_out, repo_root=REPO_ROOT)

    def test_rejects_malformed_scenario_missing_site_and_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as temporary:
            tmp_root = Path(temporary)
            base_obj = json.loads(SCENARIO_PATH.read_text(encoding="utf-8"))

            bad_schema = dict(base_obj, schema="wrong/3")
            bad_schema_path = tmp_root / "bad-schema.json"
            bad_schema_path.write_text(json.dumps(bad_schema), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "invalid scenario"):
                build_settlement_005(bad_schema_path)

            without_ship = dict(
                base_obj,
                sites=[s for s in base_obj["sites"] if s["site_id"] != "deep-space-ship"],
            )
            without_ship_path = tmp_root / "without-ship.json"
            without_ship_path.write_text(json.dumps(without_ship), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "missing expected target sites"):
                build_settlement_005(without_ship_path)

            dup_path = tmp_root / "dup.json"
            dup_path.write_text('{"a": 1, "a": 2}\n', encoding="utf-8")
            with self.assertRaisesRegex(InputError, "duplicate JSON object key"):
                build_settlement_005(dup_path)

    def test_contract_rejects_retired_repo_dependency(self):
        scenario, scenario_sha = load_scenario(SCENARIO_PATH)
        contrib, _ = load_strict_json(CONTRIBUTION_PATH)
        mutated = json.loads(json.dumps(contrib))
        mutated["dependencies"].append(
            {"on_repo": "open-perfusion-rig", "reason": "retired test"}
        )
        errors = validate_contribution(
            mutated,
            scenario,
            scenario_sha,
            repo_root=REPO_ROOT,
            raise_on_error=False,
        )
        self.assertTrue(
            any("open-perfusion-rig" in err and "retired" in err for err in errors),
            errors,
        )

    def test_prior_settlement_001_002_003_004_and_modules_remain_byte_identical(self):
        for path, expected_bytes, expected_sha in PRIOR_WAVE_PINS:
            with self.subTest(path=str(path.relative_to(REPO_ROOT))):
                raw = path.read_bytes()
                self.assertEqual(len(raw), expected_bytes)
                self.assertEqual(sha256_bytes(raw), expected_sha)


if __name__ == "__main__":
    unittest.main()
