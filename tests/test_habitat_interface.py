"""Tests for the synthetic habitat support-interface handoff."""
import copy
import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from wombmodels.artifacts import InputError, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.habitat_interface import habitat_interface

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "habitat_interface_fixture.json"
STATES = ("shortfall", "reserve_crossing", "service_degraded", "ledger_crossing", "nominal")


def fixture_document():
    return json.loads(FIXTURE.read_bytes())


def expected_state(values):
    if values["shortfall_ratio"] > 0:
        return "shortfall"
    if values["reserve_crossing"]:
        return "reserve_crossing"
    if values["service_fraction"] < 1.0:
        return "service_degraded"
    if (values["atmosphere_crossing"] or values["thermal_crossing"]
            or values["maintenance_crossing"]):
        return "ledger_crossing"
    return "nominal"


def expected_channels(values):
    ledger = (values["atmosphere_crossing"] or values["thermal_crossing"]
              or values["maintenance_crossing"])
    return {
        "service": "complete" if values["service_fraction"] >= 1.0 else "partial",
        "reserve": "crossed" if values["reserve_crossing"] else "intact",
        "shortfall": "declared" if values["shortfall_ratio"] > 0 else "none",
        "ledger": "crossed" if ledger else "clear",
    }


class HabitatInterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.output = cls.root / "bundle"
        cls.receipt = habitat_interface(FIXTURE, cls.output)
        cls.summary = json.loads((cls.output / "support_interface_summary.json").read_bytes())
        cls.rows = list(csv.DictReader(io.StringIO(
            (cls.output / "support_interface_sites.csv").read_text(encoding="utf-8"))))
        cls.document = fixture_document()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_per_site_mapping_matches_declared_fixture_values(self):
        declared = {site["scenario"]: site["support_interface"]
                    for site in self.document["sites"]}
        summarized = {site["scenario"]: site for site in self.summary["sites"]}
        self.assertEqual(sorted(declared), sorted(summarized))
        for scenario, values in declared.items():
            with self.subTest(scenario=scenario):
                item = summarized[scenario]
                self.assertEqual(item["service_fraction"], values["service_fraction"])
                self.assertEqual(item["reserve_crossing"], values["reserve_crossing"])
                self.assertEqual(item["shortfall_ratio"], values["shortfall_ratio"])
                self.assertEqual(item["ledger_crossings"], {
                    "atmosphere": values["atmosphere_crossing"],
                    "thermal": values["thermal_crossing"],
                    "maintenance": values["maintenance_crossing"],
                })
                self.assertEqual(item["support_state"], expected_state(values))
                self.assertEqual(item["station_channels"], expected_channels(values))

    def test_aggregate_is_independently_recomputed(self):
        values = [site["support_interface"] for site in self.document["sites"]]
        fractions = [value["service_fraction"] for value in values]
        counts = {state: 0 for state in STATES}
        for value in values:
            counts[expected_state(value)] += 1
        expected = {
            "n_sites": len(values),
            "mean_service_fraction": sum(fractions) / len(fractions),
            "min_service_fraction": min(fractions),
            "max_shortfall_ratio": max(value["shortfall_ratio"] for value in values),
            "any_reserve_crossing": any(value["reserve_crossing"] for value in values),
            "n_shortfall_sites": sum(1 for value in values if value["shortfall_ratio"] > 0),
            "n_ledger_crossing_sites": sum(
                1 for value in values
                if value["atmosphere_crossing"] or value["thermal_crossing"]
                or value["maintenance_crossing"]),
            "n_lumped_attention_sites": sum(
                1 for value in values
                if value["service_fraction"] < 1.0 or value["reserve_crossing"]
                or value["shortfall_ratio"] > 0 or value["atmosphere_crossing"]
                or value["thermal_crossing"] or value["maintenance_crossing"]),
            "support_state_counts": counts,
            "n_sites_by_flag": {
                "partial_service": sum(value["service_fraction"] < 1 for value in values),
                "shortfall": sum(value["shortfall_ratio"] > 0 for value in values),
                **{flag: sum(value[flag] for value in values) for flag in
                   ("reserve_crossing", "atmosphere_crossing", "thermal_crossing", "maintenance_crossing")},
            },
            "n_sites_with_multiple_flags": sum(
                sum([value["service_fraction"] < 1, value["shortfall_ratio"] > 0,
                     value["reserve_crossing"], value["atmosphere_crossing"],
                     value["thermal_crossing"], value["maintenance_crossing"]]) > 1
                for value in values
            ),
        }
        self.assertEqual(self.summary["aggregate"], expected)

    def test_multiple_flags_preserve_the_site_level_combination(self):
        site = self.document["sites"][0]
        interface = {**site["support_interface"], "service_fraction": 0.25,
                     "shortfall_ratio": 0.5, "reserve_crossing": True,
                     "maintenance_crossing": True, "thermal_crossing": True}
        with tempfile.TemporaryDirectory() as directory:
            input_path = Path(directory) / "input.json"
            output = Path(directory) / "bundle"
            input_path.write_text(json.dumps({
                **self.document, "sites": [{**site, "support_interface": interface}],
            }), encoding="utf-8")
            habitat_interface(input_path, output)
            report = json.loads((output / "support_interface_summary.json").read_bytes())
            self.assertIn("partial_service, reserve_crossing, shortfall, thermal_crossing, maintenance_crossing",
                          (output / "REPORT.md").read_text(encoding="utf-8"))
        row, = report["sites"]
        self.assertEqual(row["support_state"], "shortfall")
        self.assertEqual(row["attention_flags"], ["partial_service", "reserve_crossing",
                                                  "shortfall", "thermal_crossing", "maintenance_crossing"])
        self.assertEqual(report["aggregate"]["n_sites_with_multiple_flags"], 1)
        self.assertEqual(report["aggregate"]["n_sites_by_flag"]["atmosphere_crossing"], 0)
        self.assertEqual(sum(report["aggregate"]["n_sites_by_flag"].values()), 5)

    def test_csv_rows_match_the_summary(self):
        by_scenario = {row["scenario"]: row for row in self.rows}
        self.assertEqual(len(self.rows), len(self.summary["sites"]))
        for item in self.summary["sites"]:
            with self.subTest(scenario=item["scenario"]):
                row = by_scenario[item["scenario"]]
                self.assertEqual(float(row["service_fraction"]), item["service_fraction"])
                self.assertEqual(float(row["shortfall_ratio"]), item["shortfall_ratio"])
                self.assertEqual(row["reserve_crossing"], str(item["reserve_crossing"]))
                self.assertEqual(row["atmosphere_crossing"],
                                 str(item["ledger_crossings"]["atmosphere"]))
                self.assertEqual(row["thermal_crossing"],
                                 str(item["ledger_crossings"]["thermal"]))
                self.assertEqual(row["maintenance_crossing"],
                                 str(item["ledger_crossings"]["maintenance"]))
                self.assertEqual(row["support_state"], item["support_state"])
                self.assertEqual(row["lumped_attention_flag"],
                                 str(item["lumped_attention_flag"]))

    def test_boundary_fields_are_present_and_explicit(self):
        text = " ".join(self.summary["boundaries"]).lower()
        for phrase in (
            "synthetic bookkeeping only",
            "not life-support validation",
            "not a culture-chamber specification",
            "invented schedules",
            "no habitat code is imported",
            "no units are converted",
        ):
            self.assertIn(phrase, text)
        self.assertEqual(self.summary["source_schema"],
                         "synthetic-habitat-site-comparison/1")
        self.assertTrue(self.summary["station_framing"]["not_a_station_model"])
        for key in ("biological_measurements", "physiologically_calibrated",
                    "human_gestation_prediction", "life_support_validation",
                    "culture_chamber_specification", "real_habitat_coupling"):
            self.assertIs(self.receipt["metadata"][key], False)

    def test_receipt_verifies_and_records_the_interface_contract(self):
        report = verify_bundle(self.output, strict=True)
        self.assertTrue(report["bytes_verified"], report["errors"])
        self.assertEqual(report["bundle_kind"], "dimensionless_habitat_support_interface")
        self.assertEqual(report["ancestry_resolved"], "no_parent_declared")
        self.assertEqual(report["reproduction"], "not_attempted")
        fixture_hash = sha256(FIXTURE.read_bytes())
        self.assertEqual(self.receipt["input_sha256"], fixture_hash)
        self.assertEqual(self.receipt["outputs"]["input_interface.json"]["sha256"],
                         fixture_hash)
        plan = json.loads((self.output / "reproduction_plan.json").read_bytes())
        self.assertIn("habitat-interface", plan["command"])
        self.assertIn("input_interface.json", plan["inputs"])

    def test_second_run_is_byte_identical(self):
        second = self.root / "second"
        habitat_interface(FIXTURE, second)
        first_names = sorted(path.name for path in self.output.iterdir())
        second_names = sorted(path.name for path in second.iterdir())
        self.assertEqual(first_names, second_names)
        for name in first_names:
            self.assertEqual((self.output / name).read_bytes(),
                             (second / name).read_bytes(), name)


class HabitatInterfaceValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.counter = 0

    def next_output(self):
        self.counter += 1
        return self.root / f"out-{self.counter}"

    def write(self, document):
        path = self.root / "input.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def assert_rejected(self, path, message):
        with self.assertRaises(InputError) as caught:
            habitat_interface(path, self.next_output())
        self.assertIn(message, str(caught.exception))

    def test_missing_declaration_is_rejected(self):
        document = fixture_document()
        del document["schema"]
        self.assert_rejected(self.write(document), "must declare schema")

    def test_wrong_schema_is_rejected(self):
        document = fixture_document()
        document["schema"] = "synthetic-habitat-site-comparison/1"
        self.assert_rejected(self.write(document), "schema must be")

    def test_duration_must_match_days(self):
        document = fixture_document()
        document["duration_hours"] = 721
        self.assert_rejected(self.write(document), "duration_hours must equal days * 24")

    def test_fraction_outside_unit_interval_is_rejected(self):
        for field, value in (("service_fraction", 1.5), ("shortfall_ratio", -0.1)):
            with self.subTest(field=field):
                document = fixture_document()
                document["sites"][0]["support_interface"][field] = value
                self.assert_rejected(self.write(document), "must lie in [0.0, 1.0]")

    def test_integer_crossing_flag_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["support_interface"]["reserve_crossing"] = 1
        self.assert_rejected(self.write(document), "must be boolean")

    def test_missing_support_field_is_rejected(self):
        document = fixture_document()
        del document["sites"][0]["support_interface"]["shortfall_ratio"]
        self.assert_rejected(self.write(document), "must contain exactly")

    def test_extra_support_field_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["support_interface"]["unmet_fraction"] = 0.0
        self.assert_rejected(self.write(document), "must contain exactly")

    def test_duplicate_scenario_is_rejected(self):
        document = fixture_document()
        document["sites"][1]["scenario"] = document["sites"][0]["scenario"]
        self.assert_rejected(self.write(document), "scenario names must be unique")

    def test_scenario_with_spaces_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["scenario"] = "site alpha"
        self.assert_rejected(self.write(document), "scenario must be a non-empty identifier")

    def test_empty_sites_are_rejected(self):
        document = fixture_document()
        document["sites"] = []
        self.assert_rejected(self.write(document), "sites must be a list of 1-64")

    def test_non_list_ledger_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["autonomy"] = {}
        self.assert_rejected(self.write(document), "autonomy must be a list")

    def test_extra_site_field_is_rejected(self):
        document = fixture_document()
        document["sites"][0]["note"] = "not part of the contract"
        self.assert_rejected(self.write(document), "sites[0] must contain exactly")

    def test_nonfinite_value_is_rejected(self):
        text = FIXTURE.read_text(encoding="utf-8").replace(
            '"service_fraction": 1.0', '"service_fraction": NaN', 1)
        path = self.root / "nonfinite.json"
        path.write_text(text, encoding="utf-8")
        self.assert_rejected(path, "Nonfinite JSON number")

    def test_duplicate_key_is_rejected(self):
        text = FIXTURE.read_text(encoding="utf-8").replace(
            '"service_fraction": 1.0',
            '"service_fraction": 1.0, "service_fraction": 1.0', 1)
        path = self.root / "duplicate.json"
        path.write_text(text, encoding="utf-8")
        self.assert_rejected(path, "Duplicate JSON field")

    def test_directory_is_rejected(self):
        self.assert_rejected(self.root, "must be a regular file")

    def test_symlink_is_rejected(self):
        link = self.root / "link.json"
        try:
            link.symlink_to(FIXTURE)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        self.assert_rejected(link, "not a symlink")

    def test_oversize_input_is_rejected(self):
        path = self.root / "oversize.json"
        path.write_bytes(b"{}" + b" " * 128)
        with patch("wombmodels.habitat_interface.MAX_INTERFACE_BYTES", 64):
            self.assert_rejected(path, "exceeds the 64 byte limit")


class HabitatInterfaceCliTests(unittest.TestCase):
    def test_cli_publishes_and_rejects_existing_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "bundle"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(["habitat-interface", str(FIXTURE), "--out", str(output)]), 0)
            self.assertTrue((output / "receipt.json").is_file())
            with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as caught:
                main(["habitat-interface", str(FIXTURE), "--out", str(output)])
            self.assertEqual(caught.exception.code, 2)

    def test_cli_reports_malformed_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            bad = Path(temporary) / "bad.json"
            bad.write_text("{}", encoding="utf-8")
            with (redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()),
                  self.assertRaises(SystemExit) as caught):
                main(["habitat-interface", str(bad),
                      "--out", str(Path(temporary) / "bundle")])
            self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
