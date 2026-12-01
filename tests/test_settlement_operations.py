"""Tests for the settlement-003 operations & longevity contribution emitter."""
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
from wombmodels.settlement_003 import (
    CREWED_RESEARCH_SITE_IDS,
    GENERATED_BY_COMMAND,
    build_settlement_003,
    emit_settlement_003,
)
from wombmodels.settlement_operations import (
    CONTRIBUTION_SCHEMA,
    REQUIRED_CONTRIBUTION_KEYS,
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
SCENARIO_PATH = SETTLEMENT_003_DIR / "scenario.json"
CONTRIBUTION_PATH = SETTLEMENT_003_DIR / "operations-contribution.json"
VENDORED_OPS_MODULE_PATH = REPO_ROOT / "src" / "wombmodels" / "settlement_operations.py"

SCENARIO_003_SHA256_PIN = "c5ec0463af9f6ed752ff8cb39713ca837bd8c80b98f7d0114fa46f3c4c8219c6"
SCENARIO_003_BYTES_PIN = 11221
VENDORED_OPS_SHA256_PIN = "fb45a5010c0db2917913efa9fc7dfab8d63b81b9a0612ff7718751b9122ec402"
VENDORED_OPS_BYTES_PIN = 43666
CONTRIBUTION_003_SHA256_PIN = "bd0789fc37a422dac1783e5fe707923926c482c021d02cb4fe57c95dc6e215d3"
CONTRIBUTION_003_BYTES_PIN = 6731

# Regression pins ensuring settlement-001 and settlement-002 stay completely untouched.
PRIOR_SETTLEMENT_PINS = (
    (SETTLEMENT_001_DIR / "scenario.json", 6432, "7f0afd3e4553a3ba2560fba8256aba6ba68c4c8fb0c75b495e51cb2317f73e00"),
    (SETTLEMENT_001_DIR / "contribution.json", 10752, "ceb2d955c49c32d6a346d26715bfd22744e2947ce6799ed0f86464675a0eab14"),
    (SETTLEMENT_002_DIR / "scenario.json", 9129, "6ea84242c01b3dfdb44ce62723e6de99651c0ccab531f7f120cfd0ea1b35e9ea"),
    (SETTLEMENT_002_DIR / "contribution.json", 62419, "ca599c0b51f1be9db316274b100e9c0610dea3498519acfd41bed7e009f41996"),
    (SETTLEMENT_002_DIR / "site-sensitivity-matrix.json", 52608, "cdf44df15dbd060599d64be785b9b09978948abe2b46e9d914a0eeb33c630f28"),
)


class SettlementOperationsPinAndValidationTests(unittest.TestCase):
    def test_vendored_scenario_and_operations_module_match_pinned_sha256(self):
        scenario_raw = SCENARIO_PATH.read_bytes()
        self.assertEqual(len(scenario_raw), SCENARIO_003_BYTES_PIN)
        self.assertEqual(sha256_bytes(scenario_raw), SCENARIO_003_SHA256_PIN)
        self.assertNotIn(b"\r\n", scenario_raw)

        ops_raw = VENDORED_OPS_MODULE_PATH.read_bytes()
        self.assertEqual(len(ops_raw), VENDORED_OPS_BYTES_PIN)
        self.assertEqual(sha256_bytes(ops_raw), VENDORED_OPS_SHA256_PIN)
        self.assertNotIn(b"\r\n", ops_raw)

    def test_committed_contribution_matches_pin_canonical_bytes_and_hub_validator(self):
        scenario, scenario_sha = load_scenario(SCENARIO_PATH)
        self.assertEqual(scenario_sha, SCENARIO_003_SHA256_PIN)

        contrib_obj, contrib_raw = load_strict_json(CONTRIBUTION_PATH)
        self.assertEqual(len(contrib_raw), CONTRIBUTION_003_BYTES_PIN)
        self.assertEqual(sha256_bytes(contrib_raw), CONTRIBUTION_003_SHA256_PIN)
        self.assertNotIn(b"\r\n", contrib_raw)
        self.assertEqual(contrib_raw, canonical_json_bytes(contrib_obj))

        errors = validate_contribution(
            contrib_obj, scenario, scenario_sha, repo_root=REPO_ROOT
        )
        self.assertEqual(errors, [])

    def test_deterministic_reemit_api_and_cli_match_committed_bytes(self):
        committed = CONTRIBUTION_PATH.read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            tmp_root = Path(temporary)
            api_out = tmp_root / "api-operations-contribution.json"
            cli_out = tmp_root / "cli-operations-contribution.json"

            summary = emit_settlement_003(
                SCENARIO_PATH, api_out, repo_root=REPO_ROOT
            )
            self.assertEqual(summary["schema"], CONTRIBUTION_SCHEMA)
            self.assertEqual(summary["scenario_id"], "settlement-003")
            self.assertEqual(summary["scenario_sha256"], SCENARIO_003_SHA256_PIN)
            self.assertEqual(summary["repo"], REPO_NAME)
            self.assertEqual(summary["zone_id"], ZONE_ID)
            self.assertEqual(summary["tasks_count"], 2)
            self.assertEqual(summary["capabilities_count"], 0)
            self.assertEqual(summary["longevity_links_count"], 2)
            self.assertEqual(summary["contribution_sha256"], CONTRIBUTION_003_SHA256_PIN)
            self.assertEqual(summary["contribution_bytes"], CONTRIBUTION_003_BYTES_PIN)
            self.assertEqual(api_out.read_bytes(), committed)

            stdout = io.StringIO()
            with redirect_stdout(stdout):
                status = main([
                    "emit-settlement-003",
                    "--scenario", str(SCENARIO_PATH),
                    "--out", str(cli_out),
                    "--repo-root", str(REPO_ROOT),
                ])
            self.assertEqual(status, 0)
            cli_summary = json.loads(stdout.getvalue())
            self.assertEqual(cli_summary["scenario_id"], "settlement-003")
            self.assertEqual(cli_summary["scenario_sha256"], SCENARIO_003_SHA256_PIN)
            self.assertEqual(cli_summary["contribution_sha256"], CONTRIBUTION_003_SHA256_PIN)
            self.assertEqual(cli_summary["contribution_bytes"], CONTRIBUTION_003_BYTES_PIN)
            self.assertEqual(cli_out.read_bytes(), committed)

    def test_contribution_semantics_tasks_longevity_and_nonclinical_framing(self):
        contrib, _ = load_strict_json(CONTRIBUTION_PATH)
        self.assertEqual(set(contrib.keys()), REQUIRED_CONTRIBUTION_KEYS)
        self.assertEqual(contrib["schema"], CONTRIBUTION_SCHEMA)
        self.assertEqual(contrib["scenario_id"], "settlement-003")
        self.assertEqual(contrib["scenario_sha256"], SCENARIO_003_SHA256_PIN)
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
            },
        )
        sweeps = tasks_by_id["artificial-womb-models:perfusion-exchange-twin-sweeps"]
        self.assertEqual(sweeps["zone_id"], ZONE_ID)
        self.assertEqual(sweeps["required_skills"], ["data_review_evidence"])
        self.assertEqual(sweeps["safety_class"], "S0_software_only")
        self.assertEqual(sweeps["site_ids"], sorted(CREWED_RESEARCH_SITE_IDS))
        self.assertEqual(sweeps["longevity_hallmarks"], ["altered_intercellular_communication"])
        self.assertTrue((REPO_ROOT / sweeps["source_ref"]).is_file())

        audit = tasks_by_id["artificial-womb-models:parameter-boundary-assumption-audit"]
        self.assertEqual(audit["zone_id"], ZONE_ID)
        self.assertEqual(audit["required_skills"], ["data_review_evidence"])
        self.assertEqual(audit["safety_class"], "S3_crew_judgement_only")
        self.assertEqual(audit["hours_per_week"], "1")
        self.assertEqual(audit["site_ids"], sorted(CREWED_RESEARCH_SITE_IDS))
        self.assertEqual(audit["longevity_hallmarks"], ["altered_intercellular_communication"])
        self.assertTrue((REPO_ROOT / audit["source_ref"]).is_file())

        links = contrib["longevity_links"]
        self.assertEqual(len(links), 2)
        for link in links:
            self.assertTrue(link["link_id"].startswith("artificial-womb-models:"))
            self.assertEqual(link["approach"], "organ_replacement_or_perfusion")
            self.assertEqual(link["hallmarks"], ["altered_intercellular_communication"])
            self.assertEqual(link["evidence_level"], "in_silico_model")
            self.assertIn("dimensionless", link["description"].lower())
            self.assertIn("no clinical", link["description"].lower())
            self.assertTrue((REPO_ROOT / link["source_ref"]).is_file())

        self.assertIn("dimensionless in-silico", contrib["longevity_note"].lower())
        self.assertIn("no clinical", contrib["longevity_note"].lower())

        joined_gates = "\n".join(contrib["gates"])
        self.assertIn("BG-001..015", joined_gates)
        self.assertIn("not_assessed", joined_gates)
        self.assertIn("deep-space-ship", joined_gates)
        self.assertIn("dimensionless in-silico", joined_gates.lower())


class SettlementOperationsGuardrailTests(unittest.TestCase):
    def test_rejects_existing_output_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            tmp_root = Path(temporary)
            existing = tmp_root / "already.json"
            existing.write_bytes(b"keep")

            with self.assertRaisesRegex(InputError, "already exists"):
                emit_settlement_003(SCENARIO_PATH, existing, repo_root=REPO_ROOT)
            self.assertEqual(existing.read_bytes(), b"keep")

            with redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main([
                        "emit-settlement-003",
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
                build_settlement_003(symlink_scenario)

    def test_rejects_malformed_scenario_and_missing_crewed_site(self):
        with tempfile.TemporaryDirectory() as temporary:
            tmp_root = Path(temporary)
            base_obj = json.loads(SCENARIO_PATH.read_text(encoding="utf-8"))

            bad_schema = dict(base_obj, schema="wrong/1")
            bad_schema_path = tmp_root / "bad-schema.json"
            bad_schema_path.write_text(json.dumps(bad_schema), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "invalid scenario"):
                build_settlement_003(bad_schema_path)

            without_mars = dict(
                base_obj,
                sites=[s for s in base_obj["sites"] if s["site_id"] != "mars-subsurface"],
            )
            without_mars_path = tmp_root / "without-mars.json"
            without_mars_path.write_text(json.dumps(without_mars), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "missing expected crewed research sites"):
                build_settlement_003(without_mars_path)

            dup_path = tmp_root / "dup.json"
            dup_path.write_text('{"a": 1, "a": 2}\n', encoding="utf-8")
            with self.assertRaisesRegex(InputError, "duplicate JSON object key"):
                build_settlement_003(dup_path)

    def test_prior_settlement_001_and_002_files_remain_byte_identical(self):
        for path, expected_bytes, expected_sha in PRIOR_SETTLEMENT_PINS:
            with self.subTest(path=str(path.relative_to(REPO_ROOT))):
                raw = path.read_bytes()
                self.assertEqual(len(raw), expected_bytes)
                self.assertEqual(sha256_bytes(raw), expected_sha)


if __name__ == "__main__":
    unittest.main()
