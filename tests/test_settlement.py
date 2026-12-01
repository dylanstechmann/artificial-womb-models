"""Tests for the settlement-001 perfusion-interface & missing-channel rollup bridge."""
from __future__ import annotations

import csv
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
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main
from wombmodels.habitat_occupancy import habitat_occupancy_rollup
from wombmodels.settlement import (
    CANONICAL_RESOURCES,
    CONTRIBUTION_SCHEMA,
    GENERATED_BY_COMMAND,
    REPO_NAME,
    REQUIRED_CONTRIBUTION_KEYS,
    RESULT_KIND,
    ZONE_ID,
    build_settlement_bridge,
    emit_settlement_contribution,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
SETTLEMENT_DIR = EXAMPLES / "settlement-001"
SCENARIO_PATH = SETTLEMENT_DIR / "scenario.json"
CONTRIBUTION_PATH = SETTLEMENT_DIR / "contribution.json"
OCCUPANCY_FIXTURE = EXAMPLES / "habitat_occupancy_fixture.json"
FARM_WATER_FIXTURE = EXAMPLES / "habitat_farm_water_fixture.json"
MISSING_CHANNEL_FIXTURE = EXAMPLES / "habitat_multichannel_missing_channel_fixture.json"

SCENARIO_SHA256_PIN = "7f0afd3e4553a3ba2560fba8256aba6ba68c4c8fb0c75b495e51cb2317f73e00"
SCENARIO_BYTES_PIN = 6432
CONTRIBUTION_SHA256_PIN = "ceb2d955c49c32d6a346d26715bfd22744e2947ce6799ed0f86464675a0eab14"
CONTRIBUTION_BYTES_PIN = 10752
OCCUPANCY_FIXTURE_SHA256_PIN = "079db80003857f3edb1c5122bb658f000ce6976901ba232d9cd6584cff1fc168"
FARM_WATER_FIXTURE_SHA256_PIN = "aa4bc797b6f200b1e272f26b826d151a757609de4364885838e6b9a8ea6e40ab"


def read_csv(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


class SettlementPinAndSchemaTests(unittest.TestCase):
    def test_vendored_scenario_matches_pinned_sha256_and_size(self):
        raw = SCENARIO_PATH.read_bytes()
        self.assertEqual(len(raw), SCENARIO_BYTES_PIN)
        self.assertEqual(sha256(raw), SCENARIO_SHA256_PIN)
        self.assertNotIn(b"\r\n", raw)

    def test_committed_contribution_matches_pinned_sha256_and_canonical_encoding(self):
        raw = CONTRIBUTION_PATH.read_bytes()
        self.assertEqual(len(raw), CONTRIBUTION_BYTES_PIN)
        self.assertEqual(sha256(raw), CONTRIBUTION_SHA256_PIN)
        self.assertNotIn(b"\r\n", raw)
        parsed = json.loads(raw.decode("utf-8"))
        self.assertEqual(raw, json_bytes(parsed))

    def test_deterministic_emitter_and_cli_match_committed_contribution_bytes(self):
        committed = CONTRIBUTION_PATH.read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            api_out = root / "api-contribution.json"
            cli_out = root / "cli-contribution.json"

            result = emit_settlement_contribution(
                SCENARIO_PATH,
                OCCUPANCY_FIXTURE,
                FARM_WATER_FIXTURE,
                out_path=api_out,
            )
            self.assertEqual(result["contribution_sha256"], CONTRIBUTION_SHA256_PIN)
            self.assertEqual(result["contribution_bytes"], CONTRIBUTION_BYTES_PIN)
            self.assertEqual(api_out.read_bytes(), committed)

            stdout = io.StringIO()
            with redirect_stdout(stdout):
                status = main([
                    "settlement-contribution",
                    "--scenario", str(SCENARIO_PATH),
                    "--occupancy-fixture", str(OCCUPANCY_FIXTURE),
                    "--farm-water-fixture", str(FARM_WATER_FIXTURE),
                    "--out", str(cli_out),
                ])
            self.assertEqual(status, 0)
            summary = json.loads(stdout.getvalue())
            self.assertEqual(summary["scenario_sha256"], SCENARIO_SHA256_PIN)
            self.assertEqual(summary["contribution_sha256"], CONTRIBUTION_SHA256_PIN)
            self.assertEqual(summary["contribution_bytes"], CONTRIBUTION_BYTES_PIN)
            self.assertEqual(cli_out.read_bytes(), committed)

    def test_contribution_schema_invariants(self):
        scenario = json.loads(SCENARIO_PATH.read_text(encoding="utf-8"))
        contrib = json.loads(CONTRIBUTION_PATH.read_text(encoding="utf-8"))

        self.assertEqual(set(contrib.keys()), REQUIRED_CONTRIBUTION_KEYS)
        self.assertEqual(contrib["schema"], CONTRIBUTION_SCHEMA)
        self.assertEqual(contrib["scenario_id"], "settlement-001")
        self.assertEqual(contrib["scenario_sha256"], SCENARIO_SHA256_PIN)
        self.assertEqual(contrib["repo"], REPO_NAME)
        self.assertEqual(contrib["zone_id"], ZONE_ID)
        self.assertEqual(contrib["site"], "earth-subsurface")
        self.assertIs(contrib["synthetic"], True)
        self.assertEqual(contrib["generated_by"], GENERATED_BY_COMMAND)

        # Resources cover all 9 canonical entries without duplicates or imputation.
        resources = contrib["resources"]
        self.assertEqual([r["resource"] for r in resources], list(CANONICAL_RESOURCES))
        seen_pairs = set()
        for entry in resources:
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

        # Services match required contract.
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

        # Dependencies reference declared scenario repos.
        all_repos = {repo for zone in scenario["zones"] for repo in zone["repos"]}
        for dep in contrib["dependencies"]:
            self.assertEqual(set(dep.keys()), {"on_repo", "reason"})
            self.assertIn(dep["on_repo"], all_repos)
            self.assertTrue(dep["reason"].strip())

        # Gates remain unique and preserve global & non-clinical boundaries.
        gates = contrib["gates"]
        self.assertEqual(len(gates), len(set(gates)))
        joined_gates = "\n".join(gates)
        self.assertIn("BG-001..015", joined_gates)
        self.assertIn("not_assessed", joined_gates)
        self.assertIn("non-clinical", joined_gates)


class SettlementBridgeBundleTests(unittest.TestCase):
    def test_bundle_kind_is_registered_and_verifies_strictly(self):
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle_a = root / "bridge-a"
            bundle_b = root / "bridge-b"
            out_a = root / "contribution-a.json"

            result = emit_settlement_contribution(
                SCENARIO_PATH,
                OCCUPANCY_FIXTURE,
                FARM_WATER_FIXTURE,
                out_path=out_a,
                bundle_out=bundle_a,
            )
            self.assertEqual(result["bundle_kind"], RESULT_KIND)
            report = verify_bundle(bundle_a, strict=True)
            self.assertTrue(report["bytes_verified"], report["errors"])
            self.assertEqual(report["errors"], [])
            self.assertEqual(report["warnings"], [])
            self.assertEqual((bundle_a / "contribution.json").read_bytes(), out_a.read_bytes())

            summary = json.loads((bundle_a / "settlement_bridge_summary.json").read_bytes())
            self.assertEqual(summary["sustainability"], "not_assessed")
            markers = summary["marker_summary"]
            self.assertEqual(markers["total_sites_audited"], 6)
            self.assertEqual(markers["total_autonomy_cases_audited"], 10)
            self.assertEqual(markers["total_occupancy_cases_audited"], 10)
            self.assertEqual(
                markers["missing_channel_site_inventory"]["occupancy_rollup"],
                {"station-missing-channel-undeclared": ["thermal_crossing"]},
            )
            self.assertEqual(markers["missing_channel_site_inventory"]["farm_water_interface"], {})
            self.assertIn(
                "station-missing-channel-undeclared",
                markers["undeclared_field_site_inventory"]["occupancy_rollup"],
            )
            self.assertEqual(
                markers["farm_water_handoff_links"]["farm_water_interface"]["report_sha256"],
                None,
            )
            checks = summary["interface_bookkeeping_checks"]
            self.assertTrue(checks["missing_channels_preserved_explicitly"])
            self.assertTrue(checks["undeclared_fields_preserved_explicitly"])
            self.assertFalse(checks["cross_site_summation"])
            self.assertFalse(checks["readiness_or_safety_score_emitted"])
            self.assertEqual(checks["dimensional_resources_not_assessed"], 9)

            rows = read_csv(bundle_a / "settlement_bridge_fixtures.csv")
            self.assertEqual(len(rows), 6)
            missing_row = next(r for r in rows if r["scenario"] == "station-missing-channel-undeclared")
            self.assertEqual(missing_row["missing_channels"], "thermal_crossing")
            self.assertIn("external_receipts", missing_row["autonomy_undeclared_fields"])

            # Repeated bundle publication produces byte-identical artifacts.
            emit_settlement_contribution(
                SCENARIO_PATH,
                OCCUPANCY_FIXTURE,
                FARM_WATER_FIXTURE,
                bundle_out=bundle_b,
            )
            for name in (
                "contribution.json",
                "settlement_bridge_summary.json",
                "settlement_bridge_fixtures.csv",
                "REPORT.md",
            ):
                self.assertEqual((bundle_a / name).read_bytes(), (bundle_b / name).read_bytes(), name)

    def test_bridge_preserves_declared_channel_uncertainty_without_extending_to_missing(self):
        bridge_report, contribution, _raw, _rows = build_settlement_bridge(
            SCENARIO_PATH,
            MISSING_CHANNEL_FIXTURE,
            FARM_WATER_FIXTURE,
        )
        occ_unc = bridge_report["marker_summary"]["channel_uncertainty_site_inventory"]["occupancy_rollup"]
        occ_missing = bridge_report["marker_summary"]["missing_channel_site_inventory"]["occupancy_rollup"]
        self.assertEqual(
            occ_missing["moon-subsurface-missing-thermal"],
            ["thermal_crossing"],
        )
        self.assertIn("moon-subsurface-missing-thermal", occ_unc)
        self.assertNotIn("thermal_crossing", occ_unc["moon-subsurface-missing-thermal"])
        self.assertEqual(occ_unc["moon-subsurface-missing-thermal"]["service_fraction"], 0.07)
        self.assertNotIn("mars-subsurface-missing-all-channels", occ_unc)
        self.assertEqual(bridge_report["marker_summary"]["n_sites_with_channel_uncertainty"], 3)
        self.assertIn("3 declared channel-uncertainty site(s)", contribution["services"][0]["description"])


class SettlementBoundaryValidationTests(unittest.TestCase):
    def test_rejects_existing_output_and_missing_destination(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            existing = root / "already.json"
            existing.write_bytes(b"keep")
            with self.assertRaisesRegex(InputError, "already exists"):
                emit_settlement_contribution(
                    SCENARIO_PATH,
                    OCCUPANCY_FIXTURE,
                    FARM_WATER_FIXTURE,
                    out_path=existing,
                )
            self.assertEqual(existing.read_bytes(), b"keep")

            with self.assertRaisesRegex(InputError, "at least one"):
                emit_settlement_contribution(
                    SCENARIO_PATH,
                    OCCUPANCY_FIXTURE,
                    FARM_WATER_FIXTURE,
                )

            with redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main([
                        "settlement-contribution",
                        "--scenario", str(SCENARIO_PATH),
                        "--occupancy-fixture", str(OCCUPANCY_FIXTURE),
                        "--farm-water-fixture", str(FARM_WATER_FIXTURE),
                        "--out", str(existing),
                    ])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(existing.read_bytes(), b"keep")

    def test_rejects_out_inside_bundle_out(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = root / "bundle"
            with self.assertRaisesRegex(InputError, "outside --bundle-out"):
                emit_settlement_contribution(
                    SCENARIO_PATH,
                    OCCUPANCY_FIXTURE,
                    FARM_WATER_FIXTURE,
                    out_path=bundle / "contribution.json",
                    bundle_out=bundle,
                )
            self.assertFalse(bundle.exists())

    def test_rejects_malformed_scenario_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bad_scenario = root / "bad-scenario.json"
            scenario_obj = json.loads(SCENARIO_PATH.read_text(encoding="utf-8"))
            scenario_obj["synthetic"] = False
            bad_scenario.write_text(json.dumps(scenario_obj), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "synthetic=true"):
                build_settlement_bridge(bad_scenario, OCCUPANCY_FIXTURE, FARM_WATER_FIXTURE)

            symlink_scenario = root / "link-scenario.json"
            try:
                symlink_scenario.symlink_to(SCENARIO_PATH)
            except (OSError, NotImplementedError):
                self.skipTest("platform does not permit symlinks")
            with self.assertRaisesRegex(InputError, "symlink"):
                build_settlement_bridge(symlink_scenario, OCCUPANCY_FIXTURE, FARM_WATER_FIXTURE)


class ExistingFixtureRegressionTests(unittest.TestCase):
    def test_occupancy_and_farm_water_fixture_bytes_unchanged_and_strictly_valid(self):
        self.assertEqual(sha256(OCCUPANCY_FIXTURE.read_bytes()), OCCUPANCY_FIXTURE_SHA256_PIN)
        self.assertEqual(sha256(FARM_WATER_FIXTURE.read_bytes()), FARM_WATER_FIXTURE_SHA256_PIN)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, fixture in (
                ("occ", OCCUPANCY_FIXTURE),
                ("farm", FARM_WATER_FIXTURE),
            ):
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
