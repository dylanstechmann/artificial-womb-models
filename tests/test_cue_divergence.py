"""Tests for the stage-gated developmental-cue and tissue-use divergence counterexample (T33)."""
import csv
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wombmodels.artifacts import InputError, sha256
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cue_divergence import (
    RESULT_KIND,
    T23_LOCAL_COLUMNS,
    WORLDS,
    _integrate_maturation,
    analytic_constant_receipt_maturation,
    cue_divergence,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "examples" / "cue_divergence_fixture.json"
EXPECTED_BASELINE_MATURATION = {
    "living_interface": 0.7604188399888872,
    "staged": 0.506945893325925,
    "synthetic": 0.2534729466629625,
}
EXPECTED_IMPAIRED_MATURATION = {
    "living_interface": 0.3041675359955549,
    "staged": 0.20277835733036986,
    "synthetic": 0.10138917866518493,
}


def fixture():
    return json.loads(FIXTURE_PATH.read_bytes())


def read_csv(path):
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


def write_config(directory, config):
    path = Path(directory) / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


class CueDivergenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.output = cls.root / "bundle"
        cls.receipt = cue_divergence(FIXTURE_PATH, cls.output)
        cls.report = json.loads((cls.output / "cue_divergence_report.json").read_bytes())
        cls.summary = read_csv(cls.output / "cue_divergence_summary.csv")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def variant_report(self, name):
        return next(item for item in self.report["variants"] if item["variant"] == name)

    def test_bundle_kind_is_registered_as_known_and_dimensionless(self):
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)

    def test_terminal_maturation_values_and_exact_overlap_scaling(self):
        for name, expected_base in EXPECTED_BASELINE_MATURATION.items():
            with self.subTest(variant=name):
                item = self.variant_report(name)
                m = item["terminal_lineage_maturation"]
                self.assertAlmostEqual(m["matched_baseline"], expected_base, places=15)
                self.assertAlmostEqual(
                    m["cue_mistimed"], EXPECTED_IMPAIRED_MATURATION[name], places=15,
                )
                self.assertEqual(m["cue_mistimed"], m["tissue_use_impaired"])
                self.assertAlmostEqual(
                    item["terminal_maturation_shortfall"], 0.6 * expected_base, places=15,
                )
                self.assertLessEqual(item["max_linear_scaling_error"], 1e-12)

    def test_t21_t23_t24_local_series_are_bitwise_identical_across_all_three_worlds(self):
        self.assertTrue(self.report["t21_t23_canonical_unchanged"])
        self.assertFalse(self.report["t24_channels_separate"])
        for name in EXPECTED_BASELINE_MATURATION:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["t23_local_bitwise_identical"])
                self.assertEqual(item["t24_channels_separation"]["separated_pair_count"], 0)
                projections = []
                for world in WORLDS:
                    rows = read_csv(self.output / f"trajectory_{world}_{name}.csv")
                    projections.append([{col: row[col] for col in T23_LOCAL_COLUMNS} for row in rows])
                self.assertEqual(projections[0], projections[1])
                self.assertEqual(projections[0], projections[2])

    def test_cumulative_cue_dose_is_conserved_across_all_three_worlds(self):
        self.assertFalse(self.report["terminal_cumulative_cue_dose_separates"])
        for name in EXPECTED_BASELINE_MATURATION:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["cumulative_cue_dose_conserved"])
                for world in WORLDS:
                    self.assertEqual(item["terminal_cumulative_cue_dose"][world], 10.0)
                    rows = read_csv(self.output / f"trajectory_{world}_{name}.csv")
                    self.assertEqual(float(rows[-1]["cumulative_cue_dose"]), 10.0)

    def test_cue_channel_alone_separates_mistimed_but_misses_tissue_use_impairment(self):
        self.assertFalse(self.report["cue_only_separates_all_pairs"])
        for name in EXPECTED_BASELINE_MATURATION:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["baseline_vs_impaired_cue_bitwise_identical"])
                sep = item["cue_only_separation"]
                self.assertEqual(sep["separated_pair_count"], 2)
                self.assertTrue(sep["pairs"]["matched_baseline__vs__cue_mistimed"]["separates"])
                self.assertTrue(sep["pairs"]["cue_mistimed__vs__tissue_use_impaired"]["separates"])
                self.assertFalse(
                    sep["pairs"]["matched_baseline__vs__tissue_use_impaired"]["separates"],
                )
                base_rows = read_csv(self.output / f"trajectory_matched_baseline_{name}.csv")
                imp_rows = read_csv(self.output / f"trajectory_tissue_use_impaired_{name}.csv")
                self.assertEqual(
                    [row["cue_level"] for row in base_rows],
                    [row["cue_level"] for row in imp_rows],
                )

    def test_maturation_channel_alone_detects_failure_but_cannot_separate_mistimed_from_impaired(self):
        self.assertFalse(self.report["maturation_only_separates_all_pairs"])
        for name in EXPECTED_BASELINE_MATURATION:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["mistimed_vs_impaired_maturation_bitwise_identical"])
                sep = item["maturation_only_separation"]
                self.assertEqual(sep["separated_pair_count"], 2)
                self.assertTrue(sep["pairs"]["matched_baseline__vs__cue_mistimed"]["separates"])
                self.assertTrue(
                    sep["pairs"]["matched_baseline__vs__tissue_use_impaired"]["separates"],
                )
                self.assertFalse(
                    sep["pairs"]["cue_mistimed__vs__tissue_use_impaired"]["separates"],
                )
                mis_rows = read_csv(self.output / f"trajectory_cue_mistimed_{name}.csv")
                imp_rows = read_csv(self.output / f"trajectory_tissue_use_impaired_{name}.csv")
                self.assertEqual(
                    [row["lineage_maturation"] for row in mis_rows],
                    [row["lineage_maturation"] for row in imp_rows],
                )

    def test_paired_cue_and_maturation_channels_separate_all_three_worlds(self):
        self.assertTrue(self.report["paired_cue_and_maturation_separates_all_pairs"])
        for name in EXPECTED_BASELINE_MATURATION:
            with self.subTest(variant=name):
                sep = self.variant_report(name)["paired_cue_and_maturation_separation"]
                self.assertTrue(sep["separates_all_pairs"])
                self.assertEqual(sep["separated_pair_count"], 3)

    def test_analytic_closed_form_and_fourth_order_convergence(self):
        times = [0.5 * i for i in range(81)]
        u0 = 0.75
        receipt_ratios = [u0 for _ in times]
        for decay in (0.0, 0.02, 0.25):
            with self.subTest(decay=decay):
                exp = {
                    "window_start": 10.0,
                    "window_end": 20.0,
                    "window_width": 10.0,
                    "mistimed_end": 35.0,
                    "cue_amplitude": 1.0,
                    "mistimed_overlap_fraction": 0.4,
                    "expected_total_cue_dose": 10.0,
                    "maturation_rate": 0.25,
                    "maturation_decay": decay,
                    "separation_tolerance": 1e-6,
                }
                base = _integrate_maturation(times, receipt_ratios, "matched_baseline", exp)
                mis = _integrate_maturation(times, receipt_ratios, "cue_mistimed", exp)
                imp = _integrate_maturation(times, receipt_ratios, "tissue_use_impaired", exp)
                for row_b, row_m, row_i in zip(base, mis, imp):
                    exact_b = analytic_constant_receipt_maturation(
                        row_b["dimensionless_time"], 10.0, 20.0, 1.0, 1.0, 0.25, decay, u0,
                    )
                    exact_i = analytic_constant_receipt_maturation(
                        row_i["dimensionless_time"], 10.0, 20.0, 1.0, 0.4, 0.25, decay, u0,
                    )
                    self.assertAlmostEqual(row_b["lineage_maturation"], exact_b, places=7)
                    self.assertAlmostEqual(row_i["lineage_maturation"], exact_i, places=7)
                    self.assertEqual(row_m["lineage_maturation"], row_i["lineage_maturation"])

        # Verify fourth-order RK4 error reduction on a stiff decay rate
        stiff_exp = {
            "window_start": 10.0, "window_end": 20.0, "window_width": 10.0,
            "mistimed_end": 35.0, "cue_amplitude": 1.0, "mistimed_overlap_fraction": 0.4,
            "expected_total_cue_dose": 10.0, "maturation_rate": 0.25,
            "maturation_decay": 1.0, "separation_tolerance": 1e-6,
        }
        exact_terminal = analytic_constant_receipt_maturation(
            40.0, 10.0, 20.0, 1.0, 1.0, 0.25, 1.0, u0,
        )
        err_1 = abs(_integrate_maturation(times, receipt_ratios, "matched_baseline", stiff_exp, 1)[-1]["lineage_maturation"] - exact_terminal)
        err_2 = abs(_integrate_maturation(times, receipt_ratios, "matched_baseline", stiff_exp, 2)[-1]["lineage_maturation"] - exact_terminal)
        self.assertGreater(err_1, 0.0)
        self.assertGreater(err_1 / err_2, 14.0)

    def test_summary_csv_contains_all_variant_world_rows(self):
        self.assertEqual(len(self.summary), 9)
        keys = {(row["variant"], row["world"]) for row in self.summary}
        expected = {(v, w) for v in EXPECTED_BASELINE_MATURATION for w in WORLDS}
        self.assertEqual(keys, expected)

    def test_t23_t24_t25_t32_pinned_sources_remain_unchanged(self):
        register = json.loads((ROOT / "config/program/roadmap.json").read_bytes())
        for task_id in ("T23", "T24", "T25", "T32"):
            task = next(item for item in register["tasks"] if item["id"] == task_id)
            for entry in task["evidence"]:
                path = ROOT / entry["path"]
                if path.exists():
                    self.assertEqual(sha256(path.read_bytes()), entry["sha256"], entry["path"])

    def test_measurement_addendum_is_bounded_nonmutating_and_unpriced(self):
        addendum = self.report["measurement_addendum"]
        self.assertFalse(addendum["mutates_t24_t25_architecture_discrimination_spec"])
        self.assertTrue(addendum["calibration_required"])
        self.assertFalse(addendum["procurement_authorized"])
        self.assertFalse(addendum["biological_validation_claim"])
        self.assertIsNone(addendum["total_price"])
        self.assertEqual(len(addendum["channels"]), 4)
        for channel in addendum["channels"]:
            self.assertIsNone(channel["price"])
        by_name = {channel["channel"]: channel for channel in addendum["channels"]}
        self.assertEqual(by_name["cue_level"]["requirement"], "required")
        self.assertEqual(by_name["lineage_maturation"]["requirement"], "required")
        self.assertEqual(by_name["cumulative_cue_dose"]["requirement"], "insufficient")
        self.assertEqual(by_name["t24_scalar_channels_only"]["requirement"], "insufficient")

    def test_malformed_inputs_publish_nothing(self):
        cases = [
            ("missing cue_experiment", lambda c: c.pop("cue_experiment")),
            ("missing wall", lambda c: c.pop("wall")),
            ("boolean schema", lambda c: c.__setitem__("schema_version", True)),
            ("inverted window", lambda c: c["cue_experiment"]["competence_window"].update(
                {"start": 20.0, "end": 10.0},
            )),
            ("off-grid window start", lambda c: c["cue_experiment"]["competence_window"].__setitem__(
                "start", 10.25,
            )),
            ("overlap equal to 1", lambda c: c["cue_experiment"].__setitem__(
                "mistimed_overlap_fraction", 1.0,
            )),
            ("overlap zero", lambda c: c["cue_experiment"].__setitem__(
                "mistimed_overlap_fraction", 0.0,
            )),
            ("widened pulse exceeds duration", lambda c: c["cue_experiment"].__setitem__(
                "mistimed_overlap_fraction", 0.2,
            )),
            ("widened pulse off-grid", lambda c: c["cue_experiment"].__setitem__(
                "mistimed_overlap_fraction", 0.35,
            )),
            ("negative decay", lambda c: c["cue_experiment"].__setitem__("maturation_decay", -0.1)),
            ("boolean cue_amplitude", lambda c: c["cue_experiment"].__setitem__(
                "cue_amplitude", True,
            )),
        ]
        for label, mutate in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                config = fixture()
                mutate(config)
                output = Path(tmp) / "out"
                with self.assertRaises(InputError):
                    cue_divergence(write_config(tmp, config), output)
                self.assertFalse(output.exists())

    def test_duplicate_boolean_and_nonfinite_json_rejected(self):
        raw_cases = [
            b'{"schema_version": 1, "schema_version": 1}',
            FIXTURE_PATH.read_bytes().replace(b'"cue_amplitude": 1.0', b'"cue_amplitude": NaN'),
            FIXTURE_PATH.read_bytes().replace(
                b'"maturation_rate": 0.25', b'"maturation_rate": Infinity',
            ),
            FIXTURE_PATH.read_bytes().replace(
                b'"mistimed_overlap_fraction": 0.4', b'"mistimed_overlap_fraction": false',
            ),
        ]
        for raw in raw_cases:
            with self.subTest(raw=raw[:60]), tempfile.TemporaryDirectory() as tmp:
                config = Path(tmp) / "config.json"
                config.write_bytes(raw)
                output = Path(tmp) / "out"
                with self.assertRaises(InputError):
                    cue_divergence(config, output)
                self.assertFalse(output.exists())

    def test_work_budget_exhaustion_publishes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
                "wombmodels.cue_divergence.MAX_TOTAL_SUBSTEPS", 10):
            output = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "substep budget"):
                cue_divergence(FIXTURE_PATH, output)
            self.assertFalse(output.exists())

    def test_output_destination_is_exclusive(self):
        original = (self.output / "receipt.json").read_bytes()
        with self.assertRaisesRegex(InputError, "already exists"):
            cue_divergence(FIXTURE_PATH, self.output)
        self.assertEqual((self.output / "receipt.json").read_bytes(), original)

    def test_deterministic_publication(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            out1, out2 = Path(first) / "out", Path(second) / "out"
            cue_divergence(FIXTURE_PATH, out1)
            cue_divergence(FIXTURE_PATH, out2)
            names1 = sorted(path.name for path in out1.iterdir())
            names2 = sorted(path.name for path in out2.iterdir())
            self.assertEqual(names1, names2)
            for name in names1:
                self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes(), name)

    def test_cli_round_trip_and_strict_verification(self):
        from wombmodels.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "cli"
            result = main(["cue-divergence-model", "--config", str(FIXTURE_PATH),
                           "--out", str(output)])
            self.assertEqual(result, 0)
            checked = verify_bundle(output, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("cue-divergence-model", checked["rerun_command"])

    def test_strict_relocation_and_relocatable_reproduction_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = Path(tmp) / "original"
            moved = Path(tmp) / "relocated" / "renamed"
            shutil.copytree(self.output, original)
            moved.parent.mkdir()
            shutil.copytree(original, moved)
            shutil.rmtree(original)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["bundle"], "renamed")
            plan_text = (moved / "reproduction_plan.json").read_text()
            self.assertNotIn(str(self.root), plan_text)
            self.assertNotIn(str(FIXTURE_PATH), plan_text)

    def test_tamper_and_undeclared_files_fail_strict_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            moved = Path(tmp) / "bundle"
            shutil.copytree(self.output, moved)
            target = moved / "trajectory_cue_mistimed_staged.csv"
            target.write_bytes(target.read_bytes() + b"\n")
            self.assertFalse(verify_bundle(moved, strict=True)["bytes_verified"])
            target.write_bytes((self.output / target.name).read_bytes())
            (moved / "extra.txt").write_text("undeclared\n")
            self.assertFalse(verify_bundle(moved, strict=True)["bytes_verified"])

    def test_receipt_pins_exact_input_source_and_output_bytes(self):
        self.assertEqual(self.receipt["bundle_kind"], RESULT_KIND)
        self.assertEqual(self.receipt["input_sha256"], sha256(FIXTURE_PATH.read_bytes()))
        self.assertIn("src/wombmodels/cue_divergence.py", self.receipt["implementation_sha256"])
        self.assertEqual(len(self.receipt["outputs"]), 14)
        for name, entry in self.receipt["outputs"].items():
            raw = (self.output / name).read_bytes()
            self.assertEqual(entry["sha256"], sha256(raw), name)
            self.assertEqual(entry["size_bytes"], len(raw), name)

    def test_report_status_and_explicit_nonclaims(self):
        self.assertEqual(self.report["qualification_status"],
                         "dimensionless_software_checks_passed")
        self.assertTrue(self.report["counterexample_verified"])
        self.assertFalse(self.report["biological_measurements"])
        self.assertFalse(self.report["physiologically_calibrated"])
        self.assertFalse(self.report["human_gestation_prediction"])
        text = (self.output / "REPORT.md").read_text()
        self.assertIn("Artificial dimensionless software fixture", text)
        self.assertIn("All prices remain null", text)
        self.assertIn("no procurement, external contact, machine control", text)


if __name__ == "__main__":
    unittest.main()
