"""Tests for the synthetic habitat station duty-cycle sweep."""
from __future__ import annotations

import copy
import csv
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from wombmodels.artifacts import InputError, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.habitat_duty_sweep import (
    CONTENTION_MULTIPLIERS,
    DUTY_CSV_COLUMNS,
    DUTY_FRACTIONS,
    RESULT_KIND,
    habitat_duty_sweep,
)
from wombmodels.habitat_interface import SUPPORT_FIELDS
from wombmodels.habitat_stress import (
    STATION_MULTIPLIER_LABEL,
    STATION_SCENARIOS,
    habitat_stress_matrix,
)

ROOT = Path(__file__).resolve().parents[1]
INTERFACE_FIXTURE = ROOT / "examples" / "habitat_interface_fixture.json"
STRESS_FIXTURE = ROOT / "examples" / "habitat_multichannel_stress_fixture.json"
PINNED_INTERFACE_SHA256 = "d3e0efd49690f4012bc00a2fce4bbe63e0818ea7586f9ba1f44b351d786c5e0e"

BUNDLE_FILES = [
    "REPORT.md",
    "duty_sweep_cells.csv",
    "duty_sweep_summary.json",
    "input_interface.json",
    "receipt.json",
    "reproduction_plan.json",
]


def read_csv(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


def site(summary: dict, scenario: str) -> dict:
    return next(item for item in summary["sites"] if item["scenario"] == scenario)


def cell(site_grid: dict, duty: float, multiplier: float) -> dict:
    return next(
        item for item in site_grid["cells"]
        if item["duty_fraction"] == duty and item["contention_multiplier"] == multiplier
    )


class HabitatDutySweepBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.out = cls.root / "duty-bundle"
        cls.receipt = habitat_duty_sweep(INTERFACE_FIXTURE, cls.out)
        cls.summary = json.loads((cls.out / "duty_sweep_summary.json").read_bytes())
        cls.rows = read_csv(cls.out / "duty_sweep_cells.csv")
        cls.fixture_document = json.loads(INTERFACE_FIXTURE.read_bytes())

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_bundle_strict_verification_and_relocation(self):
        checked = verify_bundle(self.out, strict=True)
        self.assertTrue(checked["bytes_verified"], checked["errors"])
        self.assertEqual(checked["bundle_kind"], RESULT_KIND)
        self.assertEqual(checked["ancestry_resolved"], "no_parent_declared")
        self.assertEqual(checked["inventory"]["undeclared_files"], [])
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), BUNDLE_FILES)

        plan = json.loads((self.out / "reproduction_plan.json").read_bytes())
        self.assertIn("habitat-duty-sweep", plan["command"])
        self.assertIn("input_interface.json", plan["inputs"])

        moved = self.root / "relocated" / "moved-duty"
        moved.parent.mkdir()
        shutil.copytree(self.out, moved)
        relocated = verify_bundle(moved, strict=True)
        self.assertTrue(relocated["bytes_verified"], relocated["errors"])
        self.assertEqual(relocated["bundle_kind"], RESULT_KIND)
        self.assertNotIn(str(self.root), (moved / "reproduction_plan.json").read_text(encoding="utf-8"))

    def test_grid_determinism_two_runs_byte_identical(self):
        second = self.root / "second-duty"
        habitat_duty_sweep(INTERFACE_FIXTURE, second)
        first_names = sorted(p.name for p in self.out.iterdir())
        self.assertEqual(first_names, sorted(p.name for p in second.iterdir()))
        for name in first_names:
            self.assertEqual(
                (self.out / name).read_bytes(), (second / name).read_bytes(), name)

    def test_grid_shape_cells_and_csv_rows(self):
        self.assertEqual(self.summary["result_kind"], RESULT_KIND)
        self.assertEqual(self.summary["duty_fractions"], [0.25, 0.5, 0.75, 1.0])
        self.assertEqual(self.summary["contention_multipliers"], [1.0, 2.0, 4.0])
        self.assertEqual(self.summary["cells_per_site"], 12)
        self.assertEqual(list(DUTY_FRACTIONS), [0.25, 0.5, 0.75, 1.0])
        self.assertEqual(list(CONTENTION_MULTIPLIERS), [1, 2, 4])

        declared = {item["scenario"]: item["support_interface"]
                    for item in self.fixture_document["sites"]}
        self.assertEqual(sorted(declared), sorted(item["scenario"] for item in self.summary["sites"]))
        expected_order = [
            (duty, float(multiplier))
            for duty in DUTY_FRACTIONS
            for multiplier in CONTENTION_MULTIPLIERS
        ]
        for site_grid in self.summary["sites"]:
            self.assertEqual(len(site_grid["cells"]), 12)
            self.assertEqual(
                [(c["duty_fraction"], c["contention_multiplier"]) for c in site_grid["cells"]],
                expected_order,
            )

        self.assertEqual(len(self.rows), len(declared) * 12)
        self.assertEqual(list(self.rows[0]), list(DUTY_CSV_COLUMNS))
        csv_index = {(row["scenario"], float(row["duty_fraction"]), float(row["contention_multiplier"])): row
                     for row in self.rows}
        self.assertEqual(len(csv_index), len(self.rows))
        for site_grid in self.summary["sites"]:
            for item in site_grid["cells"]:
                row = csv_index[(site_grid["scenario"], item["duty_fraction"], item["contention_multiplier"])]
                self.assertAlmostEqual(float(row["effective_service_fraction"]),
                                       item["effective_service_fraction"], places=12)
                self.assertAlmostEqual(float(row["scaled_service_gap"]),
                                       item["scaled_service_gap"], places=12)

    def test_grid_arithmetic_spot_checks(self):
        alpha = site(self.summary, "site_alpha")
        beta = site(self.summary, "site_beta")
        gamma = site(self.summary, "site_gamma")

        full_duty = cell(gamma, 1.0, 1.0)
        self.assertAlmostEqual(full_duty["duty_service_fraction"], 0.5)
        self.assertAlmostEqual(full_duty["duty_service_gap"], 0.5)
        self.assertAlmostEqual(full_duty["effective_service_fraction"], 0.5)
        self.assertAlmostEqual(full_duty["scaled_shortfall_ratio"], 0.125)
        self.assertFalse(full_duty["service_gap_saturated"])

        half_duty = cell(gamma, 0.5, 1.0)
        self.assertAlmostEqual(half_duty["duty_service_fraction"], 0.25)
        self.assertAlmostEqual(half_duty["duty_service_gap"], 0.75)
        self.assertAlmostEqual(half_duty["effective_service_fraction"], 0.25)
        self.assertAlmostEqual(half_duty["duty_shortfall_ratio"], 0.0625)
        self.assertAlmostEqual(half_duty["scaled_shortfall_ratio"], 0.0625)

        alpha_quarter = cell(alpha, 0.25, 4.0)
        self.assertAlmostEqual(alpha_quarter["duty_service_gap"], 0.75)
        self.assertAlmostEqual(alpha_quarter["scaled_service_gap"], 1.0)
        self.assertAlmostEqual(alpha_quarter["effective_service_fraction"], 0.0)
        self.assertTrue(alpha_quarter["service_gap_saturated"])

        beta_full_4x = cell(beta, 1.0, 4.0)
        self.assertAlmostEqual(beta_full_4x["scaled_service_gap"], 1.0)
        self.assertAlmostEqual(beta_full_4x["effective_service_fraction"], 0.0)
        self.assertFalse(beta_full_4x["service_gap_saturated"])

        gamma_full_4x = cell(gamma, 1.0, 4.0)
        self.assertAlmostEqual(gamma_full_4x["scaled_shortfall_ratio"], 0.5)
        self.assertFalse(gamma_full_4x["shortfall_ratio_saturated"])

        for site_grid in self.summary["sites"]:
            baseline = cell(site_grid, 1.0, 1.0)
            self.assertAlmostEqual(baseline["duty_service_fraction"],
                                   site_grid["declared_service_fraction"])
            self.assertAlmostEqual(baseline["effective_service_fraction"],
                                   site_grid["declared_service_fraction"])
            self.assertAlmostEqual(baseline["scaled_shortfall_ratio"],
                                   site_grid["declared_shortfall_ratio"])

    def test_declared_channels_and_descriptive_aggregate(self):
        declared = {item["scenario"]: item["support_interface"]
                    for item in self.fixture_document["sites"]}
        self.assertEqual(list(self.summary["declared_support_channels"]), list(SUPPORT_FIELDS))
        for site_grid in self.summary["sites"]:
            values = declared[site_grid["scenario"]]
            self.assertAlmostEqual(site_grid["declared_service_fraction"], values["service_fraction"])
            self.assertAlmostEqual(site_grid["declared_shortfall_ratio"], values["shortfall_ratio"])
            self.assertIn(site_grid["support_state"],
                          ["shortfall", "reserve_crossing", "service_degraded", "ledger_crossing", "nominal"])

        aggregate = self.summary["aggregate"]
        self.assertEqual(aggregate["n_sites"], 3)
        self.assertEqual(aggregate["cells_per_site"], 12)
        self.assertEqual(aggregate["total_cells"], 36)
        self.assertEqual(sorted(aggregate["by_duty_fraction"]), ["0.25", "0.5", "0.75", "1.0"])
        self.assertEqual(sorted(aggregate["by_contention_multiplier"]), ["1.0", "2.0", "4.0"])
        self.assertEqual(
            sum(summary["n_cells"] for summary in aggregate["by_duty_fraction"].values()), 36)
        effective = [c["effective_service_fraction"] for s in self.summary["sites"] for c in s["cells"]]
        self.assertAlmostEqual(aggregate["mean_effective_service_fraction"],
                               sum(effective) / len(effective), places=12)
        self.assertAlmostEqual(aggregate["min_effective_service_fraction"], min(effective))
        self.assertAlmostEqual(aggregate["max_effective_service_fraction"], max(effective))

    def test_non_scoring_flags_boundaries_and_limits(self):
        self.assertIs(self.summary["readiness_or_safety_score_emitted"], False)
        self.assertEqual(self.summary["bookkeeping_scope"], STATION_MULTIPLIER_LABEL)
        contract = self.summary["sweep_contract"]
        self.assertEqual(contract["bookkeeping_scope"], STATION_MULTIPLIER_LABEL)
        self.assertTrue(contract["not_gestational_or_clinical"])
        self.assertTrue(contract["not_a_physical_capacity_or_safety_model"])
        self.assertTrue(contract["not_a_measured_duty_cycle"])
        for key in (
            "biological_measurements",
            "physiologically_calibrated",
            "human_gestation_prediction",
            "life_support_validation",
            "culture_chamber_specification",
            "real_habitat_coupling",
            "readiness_or_safety_score_emitted",
        ):
            self.assertIs(self.receipt["metadata"][key], False)
        self.assertEqual(self.receipt["metadata"]["duty_fractions"], [0.25, 0.5, 0.75, 1.0])
        self.assertEqual(self.receipt["metadata"]["contention_multipliers"], [1.0, 2.0, 4.0])
        self.assertEqual(self.receipt["metadata"]["total_cells"], 36)

        report_md = (self.out / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn("dimensionless_bookkeeping_only", report_md)
        self.assertIn("no readiness, safety or clinical score", report_md)
        self.assertTrue(any("not measured station duty cycles" in item
                            for item in self.summary["boundaries"]))
        self.assertTrue(any("no biological calibration" in item
                            for item in self.summary["limits"]))

    def test_pinned_interface_fixture_untouched_and_receipt_hashes(self):
        self.assertEqual(sha256(INTERFACE_FIXTURE.read_bytes()), PINNED_INTERFACE_SHA256)
        self.assertEqual(self.receipt["input_sha256"], PINNED_INTERFACE_SHA256)
        self.assertEqual((self.out / "input_interface.json").read_bytes(),
                         INTERFACE_FIXTURE.read_bytes())
        self.assertEqual(self.receipt["outputs"]["input_interface.json"]["sha256"],
                         PINNED_INTERFACE_SHA256)

    def test_existing_stress_matrix_scenarios_and_outputs_unchanged(self):
        self.assertEqual(STATION_SCENARIOS, (("single_station_1x", 1), ("shared_station_4x", 4)))
        stress_out = self.root / "stress-bundle"
        habitat_stress_matrix(STRESS_FIXTURE, stress_out)
        stress_summary = json.loads((stress_out / "habitat_stress_summary.json").read_bytes())
        station_names = {
            entry["station_scenario"]
            for site_item in stress_summary["sites"]
            for entry in site_item["station_contention_scenarios"]
        }
        self.assertEqual(station_names, {"single_station_1x", "shared_station_4x"})
        station_rows = read_csv(stress_out / "habitat_stress_stations.csv")
        self.assertEqual(len(station_rows), len(stress_summary["sites"]) * 2)
        self.assertNotIn("duty_fraction", (stress_out / "habitat_stress_stations.csv").read_text(encoding="utf-8"))
        self.assertTrue(verify_bundle(stress_out, strict=True)["bytes_verified"])

    def test_stress_fixture_sweep_rows_scale_with_sites(self):
        out = self.root / "stress-duty"
        habitat_duty_sweep(STRESS_FIXTURE, out)
        summary = json.loads((out / "duty_sweep_summary.json").read_bytes())
        self.assertEqual(summary["aggregate"]["n_sites"], 5)
        self.assertEqual(summary["aggregate"]["total_cells"], 60)
        mars = site(summary, "mars-subsurface-multichannel-stress")
        mars_quarter_4x = cell(mars, 0.25, 4.0)
        self.assertAlmostEqual(mars_quarter_4x["duty_service_fraction"], 0.0625)
        self.assertAlmostEqual(mars_quarter_4x["scaled_service_gap"], 1.0)
        self.assertTrue(mars_quarter_4x["service_gap_saturated"])
        self.assertAlmostEqual(mars_quarter_4x["scaled_shortfall_ratio"], 0.75)
        self.assertFalse(mars_quarter_4x["shortfall_ratio_saturated"])

        mars_half_4x = cell(mars, 0.5, 4.0)
        self.assertAlmostEqual(mars_half_4x["duty_shortfall_ratio"], 0.375)
        self.assertAlmostEqual(mars_half_4x["scaled_shortfall_ratio"], 1.0)
        self.assertTrue(mars_half_4x["shortfall_ratio_saturated"])
        self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


class HabitatDutySweepValidationAndCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.counter = 0
        self.document = json.loads(STRESS_FIXTURE.read_bytes())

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
            habitat_duty_sweep(path, output)
        self.assertIn(message, str(caught.exception))
        self.assertFalse(output.exists())

    def test_fails_closed_on_extra_interface_fields(self):
        extra = copy.deepcopy(self.document)
        extra["sites"][0]["support_interface"]["readiness_score"] = 0.9
        self.assert_rejected(self.write(extra, "extra.json"), "must contain exactly")

    def test_fails_closed_on_malformed_and_out_of_range_inputs(self):
        bad_fraction = copy.deepcopy(self.document)
        bad_fraction["sites"][0]["support_interface"]["service_fraction"] = 1.25
        self.assert_rejected(self.write(bad_fraction, "fraction.json"), "must lie in [0.0, 1.0]")

        bad_bool = copy.deepcopy(self.document)
        bad_bool["sites"][0]["support_interface"]["thermal_crossing"] = 1
        self.assert_rejected(self.write(bad_bool, "bool.json"), "must be boolean")

        missing_schema = copy.deepcopy(self.document)
        del missing_schema["schema"]
        self.assert_rejected(self.write(missing_schema, "missing.json"), "must declare schema")

        nonfinite = self.root / "nonfinite.json"
        nonfinite.write_text(
            STRESS_FIXTURE.read_text(encoding="utf-8").replace(
                '"service_fraction": 1.0', '"service_fraction": NaN', 1),
            encoding="utf-8")
        self.assert_rejected(nonfinite, "Nonfinite JSON number")

    def test_exclusive_output_directory_enforced(self):
        output = self.root / "existing-bundle"
        habitat_duty_sweep(INTERFACE_FIXTURE, output)
        original_receipt = (output / "receipt.json").read_bytes()
        with self.assertRaisesRegex(InputError, "already exists"):
            habitat_duty_sweep(INTERFACE_FIXTURE, output)
        self.assertEqual((output / "receipt.json").read_bytes(), original_receipt)

    def test_cli_publishes_verifies_and_rejects(self):
        output = self.root / "cli-duty"
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = main(["habitat-duty-sweep", str(INTERFACE_FIXTURE), "--out", str(output)])
        self.assertEqual(code, 0)
        cli_payload = json.loads(stdout.getvalue())
        self.assertEqual(cli_payload["bundle_kind"], RESULT_KIND)
        self.assertEqual(cli_payload["input_sha256"], PINNED_INTERFACE_SHA256)

        verify_out = io.StringIO()
        with redirect_stdout(verify_out):
            vcode = main(["verify-bundle", "--bundle", str(output), "--strict"])
        self.assertEqual(vcode, 0)
        self.assertTrue(json.loads(verify_out.getvalue())["bytes_verified"])

        with (redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit) as caught):
            main(["habitat-duty-sweep", str(INTERFACE_FIXTURE), "--out", str(output)])
        self.assertEqual(caught.exception.code, 2)

        bad = self.root / "bad.json"
        bad.write_text("{}", encoding="utf-8")
        with (redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit) as caught):
            main(["habitat-duty-sweep", str(bad), "--out", str(self.root / "bad-out")])
        self.assertEqual(caught.exception.code, 2)
        self.assertFalse((self.root / "bad-out").exists())


if __name__ == "__main__":
    unittest.main()
