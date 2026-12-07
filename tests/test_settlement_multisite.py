"""Tests for the settlement-002 7-site sensitivity matrix and contribution/2 emitter."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from test_habitat_missing_channel import (
    PINNED_EXISTING_OUTPUTS,
    RUNNERS,
    assert_fixture_output_pins,
)

from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.habitat_occupancy import habitat_occupancy_rollup
from wombmodels.settlement import CANONICAL_RESOURCES, REPO_NAME, ZONE_ID
from wombmodels.settlement_multisite import (
    CONTRIBUTION_V2_SCHEMA,
    EXPECTED_SITE_IDS,
    GENERATED_BY_COMMAND,
    REQUIRED_CONTRIBUTION_V2_KEYS,
    REQUIRED_SITE_PROFILE_KEYS,
    SENSITIVITY_MATRIX_SCHEMA,
    build_settlement_multisite,
    emit_settlement_multisite,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
SETTLEMENT_V1_DIR = EXAMPLES / "settlement-001"
SETTLEMENT_V2_DIR = EXAMPLES / "settlement-002"
SCENARIO_V2_PATH = SETTLEMENT_V2_DIR / "scenario.json"
CONTRIBUTION_V2_PATH = SETTLEMENT_V2_DIR / "contribution.json"
SENSITIVITY_MATRIX_PATH = SETTLEMENT_V2_DIR / "site-sensitivity-matrix.json"
OCCUPANCY_FIXTURE = EXAMPLES / "habitat_occupancy_fixture.json"
FARM_WATER_FIXTURE = EXAMPLES / "habitat_farm_water_fixture.json"
MISSING_CHANNEL_FIXTURE = EXAMPLES / "habitat_multichannel_missing_channel_fixture.json"

SCENARIO_V2_SHA256_PIN = "6ea84242c01b3dfdb44ce62723e6de99651c0ccab531f7f120cfd0ea1b35e9ea"
SCENARIO_V2_BYTES_PIN = 9129
CONTRIBUTION_V2_SHA256_PIN = "ca599c0b51f1be9db316274b100e9c0610dea3498519acfd41bed7e009f41996"
CONTRIBUTION_V2_BYTES_PIN = 62419
SENSITIVITY_MATRIX_SHA256_PIN = "cdf44df15dbd060599d64be785b9b09978948abe2b46e9d914a0eeb33c630f28"
SENSITIVITY_MATRIX_BYTES_PIN = 52608

SETTLEMENT_V1_SCENARIO_SHA256_PIN = "7f0afd3e4553a3ba2560fba8256aba6ba68c4c8fb0c75b495e51cb2317f73e00"
SETTLEMENT_V1_SCENARIO_BYTES_PIN = 6432
SETTLEMENT_V1_CONTRIBUTION_SHA256_PIN = "ceb2d955c49c32d6a346d26715bfd22744e2947ce6799ed0f86464675a0eab14"
SETTLEMENT_V1_CONTRIBUTION_BYTES_PIN = 10752
OCCUPANCY_FIXTURE_SHA256_PIN = "079db80003857f3edb1c5122bb658f000ce6976901ba232d9cd6584cff1fc168"
FARM_WATER_FIXTURE_SHA256_PIN = "aa4bc797b6f200b1e272f26b826d151a757609de4364885838e6b9a8ea6e40ab"


class SettlementMultisitePinAndSchemaTests(unittest.TestCase):
    def test_vendored_scenario_v2_matches_pinned_sha256_and_size(self):
        raw = SCENARIO_V2_PATH.read_bytes()
        self.assertEqual(len(raw), SCENARIO_V2_BYTES_PIN)
        self.assertEqual(sha256(raw), SCENARIO_V2_SHA256_PIN)
        self.assertNotIn(b"\r\n", raw)

    def test_committed_contribution_v2_matches_pinned_sha256_and_canonical_encoding(self):
        raw = CONTRIBUTION_V2_PATH.read_bytes()
        self.assertEqual(len(raw), CONTRIBUTION_V2_BYTES_PIN)
        self.assertEqual(sha256(raw), CONTRIBUTION_V2_SHA256_PIN)
        self.assertNotIn(b"\r\n", raw)
        parsed = json.loads(raw.decode("utf-8"))
        self.assertEqual(raw, json_bytes(parsed))

    def test_committed_sensitivity_matrix_matches_pinned_sha256_and_canonical_encoding(self):
        raw = SENSITIVITY_MATRIX_PATH.read_bytes()
        self.assertEqual(len(raw), SENSITIVITY_MATRIX_BYTES_PIN)
        self.assertEqual(sha256(raw), SENSITIVITY_MATRIX_SHA256_PIN)
        self.assertNotIn(b"\r\n", raw)
        parsed = json.loads(raw.decode("utf-8"))
        self.assertEqual(raw, json_bytes(parsed))

    def test_deterministic_emitter_and_cli_match_committed_bytes(self):
        committed_contrib = CONTRIBUTION_V2_PATH.read_bytes()
        committed_matrix = SENSITIVITY_MATRIX_PATH.read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            api_contrib = root / "api-contribution.json"
            api_matrix = root / "api-matrix.json"
            cli_contrib = root / "cli-contribution.json"
            cli_matrix = root / "cli-matrix.json"

            result = emit_settlement_multisite(
                SCENARIO_V2_PATH,
                OCCUPANCY_FIXTURE,
                FARM_WATER_FIXTURE,
                out_path=api_contrib,
                matrix_out=api_matrix,
            )
            self.assertEqual(result["scenario_sha256"], SCENARIO_V2_SHA256_PIN)
            self.assertEqual(result["contribution_sha256"], CONTRIBUTION_V2_SHA256_PIN)
            self.assertEqual(result["contribution_bytes"], CONTRIBUTION_V2_BYTES_PIN)
            self.assertEqual(result["matrix_sha256"], SENSITIVITY_MATRIX_SHA256_PIN)
            self.assertEqual(result["matrix_bytes"], SENSITIVITY_MATRIX_BYTES_PIN)
            self.assertEqual(api_contrib.read_bytes(), committed_contrib)
            self.assertEqual(api_matrix.read_bytes(), committed_matrix)

            stdout = io.StringIO()
            with redirect_stdout(stdout):
                status = main([
                    "settlement-multisite",
                    "--scenario", str(SCENARIO_V2_PATH),
                    "--occupancy-fixture", str(OCCUPANCY_FIXTURE),
                    "--farm-water-fixture", str(FARM_WATER_FIXTURE),
                    "--out", str(cli_contrib),
                    "--matrix-out", str(cli_matrix),
                ])
            self.assertEqual(status, 0)
            summary = json.loads(stdout.getvalue())
            self.assertEqual(summary["scenario_id"], "settlement-002")
            self.assertEqual(summary["scenario_sha256"], SCENARIO_V2_SHA256_PIN)
            self.assertEqual(summary["site_count"], 7)
            self.assertEqual(summary["contribution_sha256"], CONTRIBUTION_V2_SHA256_PIN)
            self.assertEqual(summary["matrix_sha256"], SENSITIVITY_MATRIX_SHA256_PIN)
            self.assertEqual(cli_contrib.read_bytes(), committed_contrib)
            self.assertEqual(cli_matrix.read_bytes(), committed_matrix)

    def test_contribution_v2_schema_and_all_9_not_assessed_across_7_sites(self):
        scenario = json.loads(SCENARIO_V2_PATH.read_text(encoding="utf-8"))
        contrib = json.loads(CONTRIBUTION_V2_PATH.read_text(encoding="utf-8"))

        self.assertEqual(set(contrib.keys()), REQUIRED_CONTRIBUTION_V2_KEYS)
        self.assertEqual(contrib["schema"], CONTRIBUTION_V2_SCHEMA)
        self.assertEqual(contrib["scenario_id"], "settlement-002")
        self.assertEqual(contrib["scenario_sha256"], SCENARIO_V2_SHA256_PIN)
        self.assertEqual(contrib["repo"], REPO_NAME)
        self.assertEqual(contrib["zone_id"], ZONE_ID)
        self.assertIs(contrib["synthetic"], True)
        self.assertEqual(contrib["generated_by"], GENERATED_BY_COMMAND)

        site_profiles = contrib["site_profiles"]
        self.assertEqual(len(site_profiles), 7)
        self.assertEqual([sp["site_id"] for sp in site_profiles], list(EXPECTED_SITE_IDS))

        expected_applicability = {
            "earth-subsurface": "applicable",
            "earth-underwater": "limited_envelope",
            "mars-subsurface": "limited_envelope",
            "moon-subsurface": "limited_envelope",
            "orbital-station": "limited_envelope",
            "satellite-platform": "not_applicable",
            "sky-island": "limited_envelope",
        }
        total_resource_entries = 0
        for sp in site_profiles:
            sid = sp["site_id"]
            self.assertEqual(set(sp.keys()), REQUIRED_SITE_PROFILE_KEYS)
            self.assertEqual(sp["applicability"], expected_applicability[sid])
            self.assertTrue(sp["applicability_note"].strip())
            resources = sp["resources"]
            self.assertEqual([r["resource"] for r in resources], list(CANONICAL_RESOURCES))
            seen_pairs = set()
            for entry in resources:
                total_resource_entries += 1
                self.assertEqual(
                    set(entry.keys()),
                    {"resource", "direction", "value", "status", "basis", "source_ref"},
                )
                self.assertIn(entry["direction"], {"demand", "supply"})
                pair = (entry["resource"], entry["direction"])
                self.assertNotIn(pair, seen_pairs)
                seen_pairs.add(pair)
                self.assertEqual(entry["status"], "not_assessed")
                self.assertIsNone(entry["value"])
                self.assertTrue(entry["basis"].strip())
                self.assertTrue(entry["source_ref"].strip())
        self.assertEqual(total_resource_entries, 63)

        valid_zones = {z["zone_id"] for z in scenario["zones"]}
        canonical_services = {s["service_id"] for s in scenario["services"]}
        expected_services = [
            ("perfusion_life_support_modeling", "provides", "medical-research", "derived"),
            ("power_and_water_utilities", "needs", "life-support", "planned"),
            ("air_revitalization", "needs", "life-support", "planned"),
            ("oxygen_transport_modeling", "needs", "bio-lab", "planned"),
            ("evidence_desk", "needs", "medical-research", "evidence_only"),
        ]
        observed_services = [
            (s["service_id"], s["direction"], s["counterpart_zone"], s["status"])
            for s in contrib["services"]
        ]
        self.assertEqual(observed_services, expected_services)
        for svc in contrib["services"]:
            self.assertIn(svc["service_id"], canonical_services)
            self.assertIn(svc["counterpart_zone"], valid_zones)
            self.assertTrue(svc["description"].strip())

        all_repos = {repo for zone in scenario["zones"] for repo in zone["repos"]}
        for dep in contrib["dependencies"]:
            self.assertEqual(set(dep.keys()), {"on_repo", "reason"})
            self.assertIn(dep["on_repo"], all_repos)
            self.assertTrue(dep["reason"].strip())

        gates = contrib["gates"]
        self.assertEqual(len(gates), len(set(gates)))
        joined_gates = "\n".join(gates)
        self.assertIn("BG-001..015", joined_gates)
        self.assertIn("not_assessed", joined_gates)
        self.assertIn("non-clinical", joined_gates)
        self.assertIn("deep-space-ship", joined_gates)
        self.assertIn("satellite-platform", joined_gates)


class SensitivityMatrixFeatureTests(unittest.TestCase):
    def test_sensitivity_matrix_preserves_markers_gravity_flags_and_zero_summation(self):
        matrix = json.loads(SENSITIVITY_MATRIX_PATH.read_text(encoding="utf-8"))
        self.assertEqual(matrix["schema"], SENSITIVITY_MATRIX_SCHEMA)
        self.assertEqual(matrix["scenario_id"], "settlement-002")
        self.assertEqual(matrix["scenario_sha256"], SCENARIO_V2_SHA256_PIN)
        self.assertIs(matrix["synthetic"], True)
        self.assertEqual(matrix["sustainability"], "not_assessed")
        self.assertEqual(
            [item["site_id"] for item in matrix["deferred_sites"]],
            ["deep-space-ship"],
        )

        # Fixture markers preserved explicitly from habitat_occupancy rollups.
        markers = matrix["marker_inventory"]
        self.assertEqual(
            markers["missing_channel_site_inventory"]["occupancy_rollup"],
            {"station-missing-channel-undeclared": ["thermal_crossing"]},
        )
        self.assertEqual(markers["missing_channel_site_inventory"]["farm_water_interface"], {})
        self.assertIn(
            "station-missing-channel-undeclared",
            markers["undeclared_field_site_inventory"]["occupancy_rollup"],
        )
        self.assertIsNone(
            markers["farm_water_handoff_links"]["farm_water_interface"]["report_sha256"]
        )
        self.assertIs(markers["unlinked_farm_water_handoff_detected"], True)

        # Per-site dimensionless gravity / power / atmosphere flags across all 7 sites.
        sites_by_id = {item["site_id"]: item for item in matrix["sites"]}
        self.assertEqual(list(sites_by_id.keys()), list(EXPECTED_SITE_IDS))

        reduced_or_micro = {
            "moon-subsurface",
            "mars-subsurface",
            "orbital-station",
            "satellite-platform",
        }
        earth_1g = {"earth-subsurface", "earth-underwater", "sky-island"}

        for sid, row in sites_by_id.items():
            with self.subTest(site_id=sid):
                self.assertEqual(
                    row["physical_fluid_calibration_status"],
                    "not_calibrated_dimensionless_only",
                )
                if sid in reduced_or_micro:
                    self.assertIs(row["reduced_or_microgravity_fluid_dynamics_unmodeled"], True)
                    self.assertIs(
                        row["sensitivity_axes"]["gravity"]["reduced_or_microgravity_unmodeled"],
                        True,
                    )
                else:
                    self.assertIn(sid, earth_1g)
                    self.assertIs(row["reduced_or_microgravity_fluid_dynamics_unmodeled"], False)
                self.assertEqual(
                    row["sensitivity_axes"]["power_outage"]["dimensional_power_budget_status"],
                    "not_assessed",
                )
                self.assertEqual(
                    row["sensitivity_axes"]["atmosphere_outage"]["dimensional_o2_budget_status"],
                    "not_assessed",
                )
                self.assertIs(
                    row["sensitivity_axes"]["resupply_and_water_handoff"]["farm_water_handoff_linked"],
                    False,
                )
                flags = row["preserved_fixture_boundary_flags"]
                self.assertIs(flags["missing_channels_preserved"], True)
                self.assertIs(flags["undeclared_field_cases_preserved"], True)
                self.assertIs(flags["channel_uncertainty_restricted_to_present_channels"], True)
                self.assertIs(flags["farm_water_handoff_unlinked"], True)
                self.assertIs(flags["dimensional_resources_all_not_assessed"], True)
                self.assertIs(flags["readiness_percentage_emitted"], False)
                self.assertIs(flags["biological_safety_score_emitted"], False)

        sat = sites_by_id["satellite-platform"]
        self.assertEqual(sat["applicability"], "not_applicable")
        self.assertIs(sat["crewed_habitat_context"], False)
        self.assertEqual(
            sat["fluid_dynamics_gravity_status"],
            "not_applicable_uncrewed_microgravity_unmodeled",
        )
        self.assertEqual(
            sat["sensitivity_axes"]["power_outage"]["channel_evaluation_status"],
            "not_applicable_uncrewed",
        )

        invariants = matrix["bookkeeping_invariants"]
        self.assertEqual(invariants["site_count"], 7)
        self.assertEqual(
            invariants["applicability_counts"],
            {"applicable": 1, "limited_envelope": 5, "not_applicable": 1},
        )
        self.assertEqual(
            invariants["reduced_or_microgravity_unmodeled_sites"],
            sorted(reduced_or_micro),
        )
        self.assertEqual(invariants["not_applicable_sites"], ["satellite-platform"])
        self.assertIs(invariants["cross_site_summation"], False)
        self.assertIs(invariants["readiness_percentage_emitted"], False)
        self.assertIs(invariants["biological_safety_score_emitted"], False)
        self.assertEqual(invariants["total_assessed_resource_entries"], 0)
        self.assertEqual(invariants["total_not_assessed_resource_entries"], 63)
        self.assertEqual(invariants["sustainability"], "not_assessed")

    def test_preserves_declared_channel_uncertainty_without_extending_to_missing(self):
        contrib, matrix = build_settlement_multisite(
            SCENARIO_V2_PATH,
            MISSING_CHANNEL_FIXTURE,
            FARM_WATER_FIXTURE,
        )
        occ_unc = matrix["marker_inventory"]["channel_uncertainty_site_inventory"][
            "occupancy_rollup"
        ]
        occ_missing = matrix["marker_inventory"]["missing_channel_site_inventory"][
            "occupancy_rollup"
        ]
        self.assertEqual(
            occ_missing["moon-subsurface-missing-thermal"],
            ["thermal_crossing"],
        )
        self.assertIn("moon-subsurface-missing-thermal", occ_unc)
        self.assertNotIn("thermal_crossing", occ_unc["moon-subsurface-missing-thermal"])
        self.assertEqual(occ_unc["moon-subsurface-missing-thermal"]["service_fraction"], 0.07)
        self.assertNotIn("mars-subsurface-missing-all-channels", occ_unc)
        self.assertIn(
            "3 declared channel-uncertainty scenario(s)",
            contrib["services"][0]["description"],
        )
        for sp in contrib["site_profiles"]:
            for entry in sp["resources"]:
                self.assertEqual(entry["status"], "not_assessed")
                self.assertIsNone(entry["value"])


class SettlementMultisiteValidationTests(unittest.TestCase):
    def test_rejects_existing_destinations_missing_flags_and_duplicate_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            existing = root / "already.json"
            existing.write_bytes(b"keep")

            with self.assertRaisesRegex(InputError, "already exists"):
                emit_settlement_multisite(
                    SCENARIO_V2_PATH,
                    OCCUPANCY_FIXTURE,
                    FARM_WATER_FIXTURE,
                    out_path=existing,
                )
            self.assertEqual(existing.read_bytes(), b"keep")

            with self.assertRaisesRegex(InputError, "already exists"):
                emit_settlement_multisite(
                    SCENARIO_V2_PATH,
                    OCCUPANCY_FIXTURE,
                    FARM_WATER_FIXTURE,
                    matrix_out=existing,
                )
            self.assertEqual(existing.read_bytes(), b"keep")

            with self.assertRaisesRegex(InputError, "at least one"):
                emit_settlement_multisite(
                    SCENARIO_V2_PATH,
                    OCCUPANCY_FIXTURE,
                    FARM_WATER_FIXTURE,
                )

            same_path = root / "same.json"
            with self.assertRaisesRegex(InputError, "distinct paths"):
                emit_settlement_multisite(
                    SCENARIO_V2_PATH,
                    OCCUPANCY_FIXTURE,
                    FARM_WATER_FIXTURE,
                    out_path=same_path,
                    matrix_out=same_path,
                )
            self.assertFalse(same_path.exists())

            with redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main([
                        "settlement-multisite",
                        "--scenario", str(SCENARIO_V2_PATH),
                        "--occupancy-fixture", str(OCCUPANCY_FIXTURE),
                        "--farm-water-fixture", str(FARM_WATER_FIXTURE),
                        "--out", str(existing),
                    ])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(existing.read_bytes(), b"keep")

    def test_rejects_malformed_scenario_v2_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            base_obj = json.loads(SCENARIO_V2_PATH.read_text(encoding="utf-8"))

            bad_synth = dict(base_obj, synthetic=False)
            bad_synth_path = root / "bad-synth.json"
            bad_synth_path.write_text(json.dumps(bad_synth), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "synthetic=true"):
                build_settlement_multisite(bad_synth_path, OCCUPANCY_FIXTURE, FARM_WATER_FIXTURE)

            missing_site = dict(base_obj, sites=base_obj["sites"][:-1])
            missing_site_path = root / "missing-site.json"
            missing_site_path.write_text(json.dumps(missing_site), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "missing required sites"):
                build_settlement_multisite(
                    missing_site_path, OCCUPANCY_FIXTURE, FARM_WATER_FIXTURE
                )

            symlink_scenario = root / "link-scenario.json"
            try:
                symlink_scenario.symlink_to(SCENARIO_V2_PATH)
            except (OSError, NotImplementedError):
                self.skipTest("platform does not permit symlinks")
            with self.assertRaisesRegex(InputError, "symlink"):
                build_settlement_multisite(
                    symlink_scenario, OCCUPANCY_FIXTURE, FARM_WATER_FIXTURE
                )


class ExistingPinsAndSettlementV1RegressionTests(unittest.TestCase):
    def test_settlement_001_and_habitat_fixtures_remain_byte_identical(self):
        v1_scenario = (SETTLEMENT_V1_DIR / "scenario.json").read_bytes()
        self.assertEqual(len(v1_scenario), SETTLEMENT_V1_SCENARIO_BYTES_PIN)
        self.assertEqual(sha256(v1_scenario), SETTLEMENT_V1_SCENARIO_SHA256_PIN)

        v1_contrib = (SETTLEMENT_V1_DIR / "contribution.json").read_bytes()
        self.assertEqual(len(v1_contrib), SETTLEMENT_V1_CONTRIBUTION_BYTES_PIN)
        self.assertEqual(sha256(v1_contrib), SETTLEMENT_V1_CONTRIBUTION_SHA256_PIN)

        self.assertEqual(sha256(OCCUPANCY_FIXTURE.read_bytes()), OCCUPANCY_FIXTURE_SHA256_PIN)
        self.assertEqual(sha256(FARM_WATER_FIXTURE.read_bytes()), FARM_WATER_FIXTURE_SHA256_PIN)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, fixture in (("occ", OCCUPANCY_FIXTURE), ("farm", FARM_WATER_FIXTURE)):
                out = root / name
                habitat_occupancy_rollup(fixture, out)
                report = verify_bundle(out, strict=True)
                self.assertTrue(report["bytes_verified"], report["errors"])

    def test_all_existing_pinned_fixture_outputs_remain_byte_identical(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for (kind, fixture_name), pinned in sorted(PINNED_EXISTING_OUTPUTS.items()):
                fixture = EXAMPLES / fixture_name
                output = root / f"{kind}-{fixture_name}-bundle"
                RUNNERS[kind](fixture, output)
                with self.subTest(kind=kind, fixture=fixture_name):
                    self.assertEqual((output / "input_interface.json").read_bytes(), fixture.read_bytes())
                    assert_fixture_output_pins(self, output, pinned)
                    report = verify_bundle(output, strict=True)
                    self.assertTrue(report["bytes_verified"], report["errors"])


if __name__ == "__main__":
    unittest.main()
