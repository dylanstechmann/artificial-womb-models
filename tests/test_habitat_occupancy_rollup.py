"""Tests for the synthetic autonomy/occupancy ledger rollup bundle.

The rollup consumes the same ``synthetic-habitat-support-interface-input/1``
document as the support-interface summary, but interprets the declared
autonomy and occupancy ledger entries that the summary keeps as shape context.
Undeclared fields must stay explicit markers and are never imputed. The
existing fixture bundles must stay byte-identical.
"""
from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from test_habitat_missing_channel import PINNED_EXISTING_OUTPUTS, RUNNERS

from wombmodels.artifacts import InputError, sha256
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main
from wombmodels.habitat_occupancy import (
    RESULT_KIND,
    habitat_occupancy_rollup,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
FIXTURE = EXAMPLES / "habitat_occupancy_fixture.json"
INTERFACE_FIXTURE = EXAMPLES / "habitat_interface_fixture.json"
MISSING_FIXTURE = EXAMPLES / "habitat_multichannel_missing_channel_fixture.json"
STRESS_FIXTURE = EXAMPLES / "habitat_multichannel_stress_fixture.json"
INTERFACE_FIXTURE_PIN = "d3e0efd49690f4012bc00a2fce4bbe63e0818ea7586f9ba1f44b351d786c5e0e"

NOMINAL = "station-nominal"
SINGLE = "station-single-channel-thermal"
MISSING = "station-missing-channel-undeclared"
CORRELATED = "station-correlated-multichannel"

MISSING_OCCUPANCY_UNDECLARED = (
    "first_service_loss_hour",
    "first_oxygen_floor_hour",
    "first_carbon_dioxide_ceiling_hour",
    "first_over_temperature_hour",
    "first_under_temperature_hour",
    "treatment_energy_kwh",
    "internal_hydroponic_alternative",
    "farm_replay_alternative",
)


def fixture_document(path: Path = FIXTURE) -> dict:
    return json.loads(path.read_bytes())


def read_csv(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


class OccupancyRollupFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.output = cls.root / "bundle"
        cls.receipt = habitat_occupancy_rollup(FIXTURE, cls.output)
        cls.summary = json.loads(
            (cls.output / "habitat_occupancy_summary.json").read_bytes())
        cls.sites = {site["scenario"]: site for site in cls.summary["sites"]}
        cls.site_rows = {row["scenario"]: row for row in read_csv(
            cls.output / "habitat_occupancy_sites.csv")}
        cls.case_rows = read_csv(cls.output / "habitat_occupancy_cases.csv")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def case_row(self, scenario: str, ledger: str, case: int) -> dict:
        for row in self.case_rows:
            if (row["scenario"], row["ledger"], int(row["case"])) == (scenario, ledger, case):
                return row
        raise AssertionError(f"no {ledger} case row for {scenario} #{case}")

    def test_nominal_case_rolls_up_fully_declared(self):
        site = self.sites[NOMINAL]
        self.assertEqual(site["support_state"], "nominal")
        self.assertNotIn("missing_channels", site)
        autonomy = site["autonomy"]
        self.assertEqual(autonomy["n_cases"], 2)
        self.assertEqual(autonomy["undeclared_field_cases"], {})
        self.assertEqual(autonomy["modes"]["declared_modes"],
                         ["scheduled_deliveries", "no_deliveries"])
        self.assertEqual(autonomy["modes"]["undeclared_cases"], [])
        self.assertEqual(autonomy["external_receipts"]["declared_total"], 1.0)
        self.assertEqual(autonomy["external_receipts"]["declared_case_count"], 2)
        self.assertEqual(autonomy["first_shortfall_hour"]["declared_event_count"], 0)
        self.assertIsNone(autonomy["first_shortfall_hour"]["first_hour"])
        self.assertEqual(autonomy["first_shortfall_resources"]["declared_shortfall_case_count"], 0)
        for resource in ("energy_kwh", "water_l", "food_kg"):
            self.assertEqual(autonomy["unmet"][resource]["declared_total"], 0.0)
            self.assertEqual(autonomy["unmet"][resource]["undeclared_cases"], [])
        occupancy = site["occupancy"]
        self.assertEqual(occupancy["undeclared_field_cases"], {})
        self.assertEqual(occupancy["reclaimed_water_l"]["declared_total"], 2300.0)
        self.assertEqual(occupancy["treatment_energy_kwh"]["declared_total"], 590.0)
        for channel in ("atmosphere", "thermal", "maintenance"):
            self.assertEqual(occupancy["channels"][channel]["declared_case_count"], 2)
            self.assertEqual(occupancy["channels"][channel]["crossed_case_count"], 0)
            self.assertIsNone(occupancy["channels"][channel]["first_crossing_hour"])
            self.assertEqual(occupancy["channels"][channel]["undeclared_cases"], [])
        correlation = site["correlation"]
        self.assertEqual(correlation["max_coincident_channels"], 0)
        self.assertEqual(correlation["n_cases_no_active_channels"], 2)
        self.assertEqual(correlation["correlated_cases"], [])
        self.assertEqual(correlation["cases_with_undeclared_channels"], [])

    def test_single_channel_case_counts_exactly_one_active_channel(self):
        site = self.sites[SINGLE]
        self.assertEqual(site["support_state"], "reserve_crossing")
        channels = site["occupancy"]["channels"]
        self.assertEqual(channels["thermal"]["crossed_case_count"], 2)
        self.assertEqual(channels["thermal"]["first_crossing_hour"], 456)
        self.assertEqual(channels["atmosphere"]["crossed_case_count"], 0)
        self.assertEqual(channels["maintenance"]["crossed_case_count"], 0)
        correlation = site["correlation"]
        self.assertEqual(correlation["n_cases_single_active_channel"], 2)
        self.assertEqual(correlation["n_cases_multiple_active_channels"], 0)
        self.assertEqual(correlation["max_coincident_channels"], 1)
        self.assertEqual(correlation["active_channel_case_counts"],
                         {"atmosphere": 0, "thermal": 2, "maintenance": 0})
        autonomy = site["autonomy"]
        self.assertEqual(autonomy["first_shortfall_hour"]["declared_event_count"], 1)
        self.assertEqual(autonomy["first_shortfall_hour"]["first_hour"], 512)
        self.assertEqual(autonomy["first_shortfall_resources"]["resource_case_counts"],
                         {"energy_kwh": 1, "water_l": 0, "food_kg": 0})
        self.assertEqual(autonomy["unmet"]["energy_kwh"]["declared_total"], 12.5)

    def test_missing_channel_and_undeclared_fields_stay_explicit(self):
        site = self.sites[MISSING]
        self.assertEqual(site["support_state"], "missing_channel")
        self.assertEqual(site["missing_channels"], ["thermal_crossing"])
        autonomy = site["autonomy"]
        self.assertEqual(autonomy["n_cases"], 1)
        self.assertEqual(autonomy["undeclared_field_cases"], {
            "external_receipts": [0],
            "first_shortfall_hour": [0],
            "first_shortfall_resources": [0],
        })
        # A field no case declares stays null plus an explicit case index,
        # never a zero total.
        self.assertIsNone(autonomy["external_receipts"]["declared_total"])
        self.assertEqual(autonomy["external_receipts"]["declared_case_count"], 0)
        self.assertEqual(autonomy["external_receipts"]["undeclared_cases"], [0])
        self.assertEqual(autonomy["unmet"]["energy_kwh"]["declared_total"], 4.0)
        for resource in ("water_l", "food_kg"):
            self.assertIsNone(autonomy["unmet"][resource]["declared_total"])
            self.assertEqual(autonomy["unmet"][resource]["undeclared_cases"], [0])
        occupancy = site["occupancy"]
        self.assertEqual(occupancy["undeclared_field_cases"],
                         {field: [0] for field in MISSING_OCCUPANCY_UNDECLARED})
        for channel in ("atmosphere", "thermal", "maintenance"):
            self.assertEqual(occupancy["channels"][channel]["declared_case_count"], 0)
            self.assertEqual(occupancy["channels"][channel]["undeclared_cases"], [0])
            self.assertIsNone(occupancy["channels"][channel]["first_crossing_hour"])
        # Declared fields survive next to the undeclared ones.
        self.assertEqual(occupancy["reclaimed_water_l"]["declared_total"], 500.0)
        self.assertEqual(occupancy["spare_deliveries_enabled"]["enabled_cases"], [0])
        # Nothing undeclared is imputed as zero, false, clear or nominal.
        self.assertIsNone(occupancy["treatment_energy_kwh"]["declared_total"])
        self.assertEqual(occupancy["internal_hydroponic_alternative"]["declared_case_count"], 0)
        self.assertIsNone(occupancy["internal_hydroponic_alternative"]
                          ["unmet_withdrawal_l"]["declared_total"])
        self.assertEqual(occupancy["farm_replay_alternative"]["declared_case_count"], 0)
        self.assertIsNone(occupancy["farm_replay_alternative"]
                          ["first_shortfall_minute"]["first_minute"])
        self.assertEqual(site["correlation"]["cases_with_undeclared_channels"],
                         [{"case": 0, "channels": ["atmosphere", "thermal", "maintenance"]}])
        self.assertEqual(site["correlation"]["n_cases_no_active_channels"], 0)
        self.assertEqual(site["correlation"]["max_coincident_channels"], 0)
        # The receipt metadata carries the explicit markers.
        self.assertEqual(self.receipt["metadata"]["per_site_missing_channels"],
                         {MISSING: ["thermal_crossing"]})
        self.assertEqual(
            self.receipt["metadata"]["per_site_undeclared_field_cases"][MISSING],
            {"autonomy": autonomy["undeclared_field_cases"],
             "occupancy": occupancy["undeclared_field_cases"]})

    def test_correlated_multichannel_case_preserves_case_coincidence(self):
        site = self.sites[CORRELATED]
        self.assertEqual(site["support_state"], "shortfall")
        correlation = site["correlation"]
        self.assertEqual(correlation["max_coincident_channels"], 3)
        self.assertEqual(correlation["n_cases_multiple_active_channels"], 2)
        self.assertEqual(correlation["correlated_cases"], [
            {"case": 0, "channels": ["atmosphere", "thermal", "maintenance"]},
            {"case": 1, "channels": ["atmosphere", "maintenance"]},
        ])
        self.assertEqual(correlation["active_channel_case_counts"],
                         {"atmosphere": 2, "thermal": 1, "maintenance": 2})
        channels = site["occupancy"]["channels"]
        self.assertEqual(channels["atmosphere"]["first_crossing_hour"], 276)
        self.assertEqual(channels["thermal"]["first_crossing_hour"], 300)
        self.assertEqual(channels["maintenance"]["first_crossing_hour"], 276)
        self.assertEqual(site["autonomy"]["first_shortfall_resources"]
                         ["n_cases_with_multiple_shortfall_resources"], 1)
        collection = site["autonomy"]["local_water_collection"]
        self.assertEqual(collection["declared_case_count"], 1)
        self.assertEqual(collection["undeclared_cases"], [1])
        self.assertEqual(collection["uncollected_l"]["declared_total"], 8.0)
        self.assertEqual(collection["first_limited_hour"]["first_hour"], 320)

    def test_sites_csv_rows_match_the_summary(self):
        self.assertEqual(sorted(self.site_rows), sorted(self.sites))
        for scenario, site in self.sites.items():
            with self.subTest(scenario=scenario):
                row = self.site_rows[scenario]
                self.assertEqual(row["support_state"], site["support_state"])
                self.assertEqual(int(row["n_autonomy_cases"]), site["autonomy"]["n_cases"])
                self.assertEqual(int(row["n_occupancy_cases"]), site["occupancy"]["n_cases"])
                self.assertEqual(int(row["max_coincident_channels"]),
                                 site["correlation"]["max_coincident_channels"])
        self.assertEqual(self.site_rows[MISSING]["declared_unmet_water_l_total"],
                         "undeclared")
        self.assertEqual(self.site_rows[MISSING]["missing_channels"], "thermal_crossing")
        self.assertEqual(self.site_rows[CORRELATED]["n_correlated_cases"], "2")
        self.assertEqual(self.site_rows[CORRELATED]["declared_unmet_water_l_total"], "45.0")

    def test_cases_csv_marks_undeclared_fields_and_channels(self):
        row = self.case_row(MISSING, "autonomy", 0)
        self.assertEqual(row["declared_fields"], "mode;unmet")
        self.assertEqual(row["undeclared_fields"],
                         "external_receipts;first_shortfall_hour;first_shortfall_resources")
        self.assertEqual(row["declared_shortfall_resources"], "energy_kwh")
        row = self.case_row(MISSING, "occupancy", 0)
        self.assertEqual(row["declared_fields"], "spare_deliveries_enabled;reclaimed_water_l")
        self.assertEqual(row["undeclared_channels"], "atmosphere;thermal;maintenance")
        self.assertEqual(row["active_channels"], "")
        row = self.case_row(CORRELATED, "occupancy", 0)
        self.assertEqual(row["active_channels"], "atmosphere;thermal;maintenance")
        self.assertEqual(row["undeclared_fields"], "")
        row = self.case_row(NOMINAL, "autonomy", 0)
        self.assertEqual(row["undeclared_fields"], "")

    def test_report_marks_undeclared_markers_and_correlated_cases(self):
        report = (self.output / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn("never imputed as zero, false, clear or nominal", report)
        self.assertIn(f"- {MISSING} autonomy external_receipts: undeclared in cases [0]",
                      report)
        self.assertIn(f"- {MISSING} occupancy farm_replay_alternative: undeclared in cases [0]",
                      report)
        self.assertIn(f"- {CORRELATED} case 0: atmosphere, thermal, maintenance", report)
        self.assertIn(f"- {CORRELATED} case 1: atmosphere, maintenance", report)
        self.assertIn("No declared total, first-event minimum or coincidence count sums "
                      "across sites", report)
        self.assertIn("no readiness, safety or clinical score is computed", report)
        self.assertIn("not life-support validation", report)

    def test_strict_bundle_verifies_and_kind_is_registered(self):
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)
        report = verify_bundle(self.output, strict=True)
        self.assertTrue(report["bytes_verified"], report["errors"])
        self.assertEqual(report["bundle_kind"], RESULT_KIND)
        self.assertIn("habitat-occupancy-rollup", report["rerun_command"])
        self.assertEqual(self.receipt["input_sha256"], sha256(FIXTURE.read_bytes()))
        self.assertEqual(self.receipt["outputs"]["input_interface.json"]["sha256"],
                         sha256(FIXTURE.read_bytes()))
        plan = json.loads((self.output / "reproduction_plan.json").read_bytes())
        self.assertIn("habitat-occupancy-rollup", plan["command"])
        self.assertIn("input_interface.json", plan["inputs"])
        for key in ("biological_measurements", "physiologically_calibrated",
                    "human_gestation_prediction", "life_support_validation",
                    "culture_chamber_specification", "real_habitat_coupling",
                    "readiness_or_safety_score_emitted"):
            self.assertIs(self.receipt["metadata"][key], False)
        self.assertEqual(self.receipt["metadata"]["undeclared_marker_policy"], "explicit")
        self.assertEqual(self.summary["rollup_contract"]["cross_site_summation"], False)

    def test_cli_publishes_and_verifies(self):
        output = self.root / "cli-bundle"
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = main(["habitat-occupancy-rollup", str(FIXTURE), "--out", str(output)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout.getvalue())["bundle_kind"], RESULT_KIND)
        verify_out = io.StringIO()
        with redirect_stdout(verify_out):
            vcode = main(["verify-bundle", "--bundle", str(output), "--strict"])
        self.assertEqual(vcode, 0)
        self.assertTrue(json.loads(verify_out.getvalue())["bytes_verified"])

    def test_second_run_is_byte_identical(self):
        second = self.root / "second"
        habitat_occupancy_rollup(FIXTURE, second)
        names = sorted(path.name for path in self.output.iterdir())
        self.assertEqual(names, sorted(path.name for path in second.iterdir()))
        for name in names:
            self.assertEqual((self.output / name).read_bytes(),
                             (second / name).read_bytes(), name)


class OccupancyRollupValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.counter = 0

    def next_output(self) -> Path:
        self.counter += 1
        return self.root / f"out-{self.counter}"

    def write(self, document: dict, name: str = "input.json") -> Path:
        path = self.root / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def assert_rejected(self, path: Path, message: str):
        output = self.next_output()
        with self.assertRaises(InputError) as caught:
            habitat_occupancy_rollup(path, output)
        self.assertIn(message, str(caught.exception))
        self.assertFalse(output.exists())

    def test_non_object_ledger_entry_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["autonomy"] = ["closed"]
        self.assert_rejected(self.write(document), "must be an object")

    def test_unknown_autonomy_field_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["autonomy"][0]["readiness_score"] = 0.9
        self.assert_rejected(self.write(document), "must contain only")

    def test_unknown_unmet_resource_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["autonomy"][0]["unmet"]["power_kwh"] = 1.0
        self.assert_rejected(self.write(document), "must contain only")

    def test_negative_amount_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["autonomy"][0]["unmet"]["water_l"] = -1.0
        self.assert_rejected(self.write(document), "must lie in")

    def test_duplicate_shortfall_resource_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["autonomy"][0]["first_shortfall_resources"] = [
            "water_l", "water_l"]
        self.assert_rejected(self.write(document), "must not repeat")

    def test_non_boolean_spare_deliveries_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["occupancy"][0]["spare_deliveries_enabled"] = 1
        self.assert_rejected(self.write(document), "must be boolean")

    def test_unknown_farm_replay_field_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["occupancy"][0]["farm_replay_alternative"]["yield_kg"] = 1.0
        self.assert_rejected(self.write(document), "must contain only")

    def test_malformed_service_loss_subsystems_are_rejected(self):
        document = fixture_document()
        document["sites"][0]["occupancy"][0]["first_service_loss_hour"] = {"bad name!": 1}
        self.assert_rejected(self.write(document), "must be a non-empty identifier")
        document = fixture_document()
        document["sites"][0]["occupancy"][0]["first_service_loss_hour"] = {"scrubber": "late"}
        self.assert_rejected(self.write(document, "text-hour.json"), "must be a finite number")

    def test_value_for_a_missing_support_channel_is_rejected(self):
        document = fixture_document()
        document["sites"][2]["support_interface"]["thermal_crossing"] = False
        self.assert_rejected(self.write(document), "never imputed")

    def test_undeclared_ledger_field_is_never_defaulted(self):
        # Removing a declared field must leave an explicit undeclared marker,
        # not a zero or nominal value.
        document = fixture_document()
        del document["sites"][0]["autonomy"][0]["unmet"]["energy_kwh"]
        source = self.write(document, "partial.json")
        output = self.next_output()
        habitat_occupancy_rollup(source, output)
        summary = json.loads((output / "habitat_occupancy_summary.json").read_bytes())
        site, = [site for site in summary["sites"] if site["scenario"] == NOMINAL]
        rollup = site["autonomy"]["unmet"]["energy_kwh"]
        self.assertEqual(rollup["declared_case_count"], 1)
        self.assertEqual(rollup["declared_total"], 0.0)
        self.assertEqual(rollup["undeclared_cases"], [0])
        self.assertEqual(site["autonomy"]["undeclared_field_cases"], {})


class ExistingFixtureCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def rollup(self, fixture: Path) -> tuple[dict, dict]:
        output = self.root / (fixture.stem + "-out")
        receipt = habitat_occupancy_rollup(fixture, output)
        summary = json.loads((output / "habitat_occupancy_summary.json").read_bytes())
        return receipt, summary

    def test_interface_fixture_ledgers_roll_up_declared_values(self):
        receipt, summary = self.rollup(INTERFACE_FIXTURE)
        sites = {site["scenario"]: site for site in summary["sites"]}
        self.assertEqual(sorted(sites), ["site_alpha", "site_beta", "site_gamma"])
        alpha = sites["site_alpha"]
        self.assertEqual(alpha["autonomy"]["n_cases"], 2)
        self.assertEqual(alpha["autonomy"]["undeclared_field_cases"], {})
        self.assertEqual(alpha["autonomy"]["external_receipts"]["declared_total"], 1.0)
        self.assertEqual(alpha["occupancy"]["reclaimed_water_l"]["declared_total"], 2300.0)
        beta = sites["site_beta"]
        self.assertEqual(beta["autonomy"]["unmet"]["energy_kwh"]["declared_total"], 12.5)
        self.assertEqual(beta["occupancy"]["channels"]["thermal"]["first_crossing_hour"], 456)
        gamma = sites["site_gamma"]
        self.assertEqual(gamma["autonomy"]["unmet"]["water_l"]["declared_total"], 45.0)
        self.assertEqual(gamma["occupancy"]["farm_replay_alternative"]
                         ["first_shortfall_minute"]["first_minute"], 28800)
        self.assertEqual(gamma["occupancy"]["internal_hydroponic_alternative"]
                         ["unmet_withdrawal_l"]["declared_total"], 23.0)
        self.assertTrue(verify_bundle(
            self.root / (INTERFACE_FIXTURE.stem + "-out"), strict=True)["bytes_verified"])

    def test_missing_channel_fixture_empty_ledgers_stay_undeclared(self):
        receipt, summary = self.rollup(MISSING_FIXTURE)
        for site in summary["sites"]:
            self.assertEqual(site["autonomy"]["n_cases"], 0)
            self.assertEqual(site["occupancy"]["n_cases"], 0)
            self.assertIsNone(site["autonomy"]["unmet"]["energy_kwh"]["declared_total"])
            self.assertEqual(site["autonomy"]["unmet"]["energy_kwh"]["undeclared_cases"], [])
            self.assertEqual(site["correlation"]["max_coincident_channels"], 0)
        missing = [site for site in summary["sites"]
                   if site["scenario"] == "moon-subsurface-missing-thermal"]
        self.assertEqual(missing[0]["missing_channels"], ["thermal_crossing"])
        self.assertEqual(receipt["metadata"]["per_site_missing_channels"][
            "moon-subsurface-missing-thermal"], ["thermal_crossing"])


class PinnedOutputsRegressionTests(unittest.TestCase):
    """The pre-existing fixtures must keep producing byte-identical bundles."""

    def test_interface_fixture_bytes_stay_pinned(self):
        self.assertEqual(sha256(INTERFACE_FIXTURE.read_bytes()), INTERFACE_FIXTURE_PIN)

    def test_existing_fixture_outputs_match_pinned_sha256_values(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for (kind, fixture_name), pinned in sorted(PINNED_EXISTING_OUTPUTS.items()):
                fixture = EXAMPLES / fixture_name
                output = root / f"{kind}-{fixture_name}-bundle"
                RUNNERS[kind](fixture, output)
                with self.subTest(kind=kind, fixture=fixture_name):
                    self.assertEqual((output / "input_interface.json").read_bytes(),
                                     fixture.read_bytes())
                    for name, expected in sorted(pinned.items()):
                        self.assertEqual(sha256((output / name).read_bytes()), expected, name)
                    receipt = json.loads((output / "receipt.json").read_bytes())
                    for name, expected in sorted(pinned.items()):
                        self.assertEqual(receipt["outputs"][name]["sha256"], expected, name)
                    report = verify_bundle(output, strict=True)
                    self.assertTrue(report["bytes_verified"], report["errors"])


if __name__ == "__main__":
    unittest.main()
