"""Tests for the T34 anisotropic mechanical boundary-cueing and polarity counterexample."""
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
from wombmodels.mechanical_cue import (
    RESULT_KIND,
    T23_LOCAL_COLUMNS,
    WORLDS,
    _integrate_mechanical_cue,
    analytic_constant_strain_polarity,
    mechanical_cue,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "examples" / "mechanical_cue_fixture.json"
EXPECTED_ALIGNED_POLARITY = {
    "living_interface": 5.18707812031295,
    "staged": 4.562781900627024,
    "synthetic": 2.8337558605735502,
}


def fixture():
    return json.loads(FIXTURE_PATH.read_bytes())


def read_csv(path):
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


def write_config(directory, config):
    path = Path(directory) / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


class MechanicalCueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.output = cls.root / "bundle"
        cls.receipt = mechanical_cue(FIXTURE_PATH, cls.output)
        cls.report = json.loads((cls.output / "mechanical_cue_report.json").read_bytes())
        cls.summary = read_csv(cls.output / "mechanical_cue_summary.csv")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def variant_report(self, name):
        return next(item for item in self.report["variants"] if item["variant"] == name)

    def test_bundle_kind_is_registered_as_known_and_dimensionless(self):
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)

    def test_terminal_polarities_and_exact_antisymmetry(self):
        for name, expected in EXPECTED_ALIGNED_POLARITY.items():
            with self.subTest(variant=name):
                item = self.variant_report(name)
                p = item["terminal_signed_axis_polarity"]
                self.assertAlmostEqual(p["anisotropic_aligned"], expected, places=14)
                self.assertEqual(p["anisotropic_orthogonal"], -p["anisotropic_aligned"])
                self.assertEqual(p["isotropic_matched_mean"], 0.0)
                self.assertEqual(p["mechanotransduction_impaired"], 0.0)
                self.assertEqual(item["max_antisymmetry_error"], 0.0)

    def test_t21_t23_t24_local_series_are_bitwise_identical_across_all_four_worlds(self):
        self.assertTrue(self.report["t21_t23_canonical_unchanged"])
        self.assertFalse(self.report["t24_channels_separate"])
        for name in EXPECTED_ALIGNED_POLARITY:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["t23_local_bitwise_identical"])
                self.assertEqual(item["t24_channels_separation"]["separated_pair_count"], 0)
                projections = []
                for world in WORLDS:
                    rows = read_csv(self.output / f"trajectory_{world}_{name}.csv")
                    projections.append([{col: row[col] for col in T23_LOCAL_COLUMNS} for row in rows])
                for other in projections[1:]:
                    self.assertEqual(projections[0], other)

    def test_mean_biaxial_strain_conserves_t23_isotropic_wall_strain(self):
        for name in EXPECTED_ALIGNED_POLARITY:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["mean_strain_trace_conserved"])
                self.assertLessEqual(item["max_mean_strain_trace_error"], 1e-14)
                for world in WORLDS:
                    rows = read_csv(self.output / f"trajectory_{world}_{name}.csv")
                    for row in rows:
                        mean_val = 0.5 * (
                            float(row["principal_strain_x"]) + float(row["principal_strain_y"])
                        )
                        self.assertAlmostEqual(mean_val, float(row["wall_strain"]), places=14)

    def test_abs_anisotropy_alone_separates_only_three_of_six_pairs(self):
        self.assertFalse(self.report["abs_anisotropy_only_separates_all_pairs"])
        for name in EXPECTED_ALIGNED_POLARITY:
            with self.subTest(variant=name):
                sep = self.variant_report(name)["abs_anisotropy_only_separation"]
                self.assertEqual(sep["separated_pair_count"], 3)
                self.assertFalse(sep["pairs"]["anisotropic_aligned__vs__anisotropic_orthogonal"]["separates"])
                self.assertFalse(sep["pairs"]["anisotropic_aligned__vs__mechanotransduction_impaired"]["separates"])
                self.assertFalse(sep["pairs"]["anisotropic_orthogonal__vs__mechanotransduction_impaired"]["separates"])

    def test_signed_anisotropy_alone_separates_five_of_six_and_misses_impaired(self):
        self.assertFalse(self.report["signed_anisotropy_only_separates_all_pairs"])
        for name in EXPECTED_ALIGNED_POLARITY:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["aligned_vs_impaired_tensor_bitwise_identical"])
                sep = item["signed_anisotropy_only_separation"]
                self.assertEqual(sep["separated_pair_count"], 5)
                self.assertFalse(
                    sep["pairs"]["anisotropic_aligned__vs__mechanotransduction_impaired"]["separates"],
                )

    def test_abs_polarity_alone_separates_only_four_of_six_pairs(self):
        self.assertFalse(self.report["abs_polarity_only_separates_all_pairs"])
        for name in EXPECTED_ALIGNED_POLARITY:
            with self.subTest(variant=name):
                sep = self.variant_report(name)["abs_polarity_only_separation"]
                self.assertEqual(sep["separated_pair_count"], 4)
                self.assertFalse(sep["pairs"]["anisotropic_aligned__vs__anisotropic_orthogonal"]["separates"])
                self.assertFalse(sep["pairs"]["isotropic_matched_mean__vs__mechanotransduction_impaired"]["separates"])

    def test_signed_polarity_alone_separates_five_of_six_and_misses_isotropic_vs_impaired(self):
        self.assertFalse(self.report["signed_polarity_only_separates_all_pairs"])
        for name in EXPECTED_ALIGNED_POLARITY:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["isotropic_vs_impaired_polarity_bitwise_zero"])
                sep = item["signed_polarity_only_separation"]
                self.assertEqual(sep["separated_pair_count"], 5)
                self.assertFalse(
                    sep["pairs"]["isotropic_matched_mean__vs__mechanotransduction_impaired"]["separates"],
                )

    def test_paired_signed_tensor_and_polarity_separate_all_six_pairs(self):
        self.assertTrue(self.report["paired_signed_tensor_and_polarity_separates_all_pairs"])
        for name in EXPECTED_ALIGNED_POLARITY:
            with self.subTest(variant=name):
                sep = self.variant_report(name)["paired_signed_tensor_and_polarity_separation"]
                self.assertTrue(sep["separates_all_pairs"])
                self.assertEqual(sep["separated_pair_count"], 6)

    def test_analytic_closed_form_across_decay_regimes_and_fourth_order_convergence(self):
        times = [0.5 * i for i in range(81)]
        eps0 = 0.6
        u0 = 0.8
        strains = [eps0 for _ in times]
        receipts = [u0 for _ in times]
        for lam_b, lam_p in ((0.0, 0.0), (0.05, 0.02), (0.05, 0.05), (0.0, 0.04), (0.06, 0.0)):
            with self.subTest(lam_b=lam_b, lam_p=lam_p):
                exp = {
                    "window_start": 5.0, "window_end": 15.0,
                    "anisotropy_fraction": 0.35,
                    "bm_accumulation_rate": 0.5, "bm_decay": lam_b,
                    "polarity_rate": 0.4, "polarity_decay": lam_p,
                    "separation_tolerance": 1e-6,
                }
                aligned = _integrate_mechanical_cue(times, strains, receipts, "anisotropic_aligned", exp)
                ortho = _integrate_mechanical_cue(times, strains, receipts, "anisotropic_orthogonal", exp)
                for row_a, row_o in zip(aligned, ortho):
                    exact_b, exact_p = analytic_constant_strain_polarity(
                        row_a["dimensionless_time"], 5.0, 15.0, 2.0 * 0.35 * eps0, 1.0,
                        0.5, lam_b, 0.4, lam_p, u0,
                    )
                    self.assertAlmostEqual(row_a["signed_bm_gradient"], exact_b, places=7)
                    self.assertAlmostEqual(row_a["signed_axis_polarity"], exact_p, places=7)
                    self.assertEqual(row_o["signed_axis_polarity"], -row_a["signed_axis_polarity"])

        # Fourth-order RK4 error reduction on a stiff coupled decay regime
        stiff = {
            "window_start": 5.0, "window_end": 15.0, "anisotropy_fraction": 0.35,
            "bm_accumulation_rate": 0.5, "bm_decay": 0.9,
            "polarity_rate": 0.4, "polarity_decay": 0.6,
            "separation_tolerance": 1e-6,
        }
        _, exact_p_end = analytic_constant_strain_polarity(
            40.0, 5.0, 15.0, 2.0 * 0.35 * eps0, 1.0, 0.5, 0.9, 0.4, 0.6, u0,
        )
        err_1 = abs(_integrate_mechanical_cue(times, strains, receipts, "anisotropic_aligned", stiff, 1)[-1]["signed_axis_polarity"] - exact_p_end)
        err_2 = abs(_integrate_mechanical_cue(times, strains, receipts, "anisotropic_aligned", stiff, 2)[-1]["signed_axis_polarity"] - exact_p_end)
        self.assertGreater(err_1, 0.0)
        self.assertGreater(err_1 / err_2, 14.0)

    def test_summary_csv_contains_all_twelve_variant_world_rows(self):
        self.assertEqual(len(self.summary), 12)
        keys = {(row["variant"], row["world"]) for row in self.summary}
        expected = {(v, w) for v in EXPECTED_ALIGNED_POLARITY for w in WORLDS}
        self.assertEqual(keys, expected)

    def test_upstream_t23_t24_t25_t32_t33_pinned_sources_remain_unchanged(self):
        register = json.loads((ROOT / "config/program/roadmap.json").read_bytes())
        for task_id in ("T23", "T24", "T25", "T32", "T33"):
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
        self.assertEqual(len(addendum["channels"]), 5)
        for channel in addendum["channels"]:
            self.assertIsNone(channel["price"])
        by_name = {channel["channel"]: channel for channel in addendum["channels"]}
        self.assertEqual(by_name["signed_strain_anisotropy"]["requirement"], "required")
        self.assertEqual(by_name["signed_axis_polarity"]["requirement"], "required")
        self.assertEqual(by_name["t23_isotropic_wall_strain_only"]["requirement"], "insufficient")
        self.assertEqual(by_name["abs_strain_anisotropy_only"]["requirement"], "insufficient")
        self.assertEqual(by_name["abs_axis_polarity_only"]["requirement"], "insufficient")

    def test_malformed_inputs_publish_nothing(self):
        cases = [
            ("missing mechanical_cue_experiment", lambda c: c.pop("mechanical_cue_experiment")),
            ("missing wall", lambda c: c.pop("wall")),
            ("boolean schema", lambda c: c.__setitem__("schema_version", True)),
            ("inverted window", lambda c: c["mechanical_cue_experiment"]["patterning_window"].update(
                {"start": 15.0, "end": 5.0},
            )),
            ("off-grid window end", lambda c: c["mechanical_cue_experiment"]["patterning_window"].__setitem__(
                "end", 15.25,
            )),
            ("anisotropy equal to 1", lambda c: c["mechanical_cue_experiment"].__setitem__(
                "anisotropy_fraction", 1.0,
            )),
            ("anisotropy zero", lambda c: c["mechanical_cue_experiment"].__setitem__(
                "anisotropy_fraction", 0.0,
            )),
            ("negative bm_decay", lambda c: c["mechanical_cue_experiment"].__setitem__(
                "bm_decay", -0.01,
            )),
            ("boolean polarity_rate", lambda c: c["mechanical_cue_experiment"].__setitem__(
                "polarity_rate", True,
            )),
        ]
        for label, mutate in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                config = fixture()
                mutate(config)
                output = Path(tmp) / "out"
                with self.assertRaises(InputError):
                    mechanical_cue(write_config(tmp, config), output)
                self.assertFalse(output.exists())

    def test_duplicate_boolean_and_nonfinite_json_rejected(self):
        raw_cases = [
            b'{"schema_version": 1, "schema_version": 1}',
            FIXTURE_PATH.read_bytes().replace(b'"anisotropy_fraction": 0.35', b'"anisotropy_fraction": NaN'),
            FIXTURE_PATH.read_bytes().replace(b'"bm_accumulation_rate": 0.5', b'"bm_accumulation_rate": Infinity'),
            FIXTURE_PATH.read_bytes().replace(b'"polarity_decay": 0.02', b'"polarity_decay": false'),
        ]
        for raw in raw_cases:
            with self.subTest(raw=raw[:60]), tempfile.TemporaryDirectory() as tmp:
                config = Path(tmp) / "config.json"
                config.write_bytes(raw)
                output = Path(tmp) / "out"
                with self.assertRaises(InputError):
                    mechanical_cue(config, output)
                self.assertFalse(output.exists())

    def test_work_budget_exhaustion_publishes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
                "wombmodels.mechanical_cue.MAX_TOTAL_SUBSTEPS", 10):
            output = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "substep budget"):
                mechanical_cue(FIXTURE_PATH, output)
            self.assertFalse(output.exists())

    def test_output_destination_is_exclusive(self):
        original = (self.output / "receipt.json").read_bytes()
        with self.assertRaisesRegex(InputError, "already exists"):
            mechanical_cue(FIXTURE_PATH, self.output)
        self.assertEqual((self.output / "receipt.json").read_bytes(), original)

    def test_deterministic_publication(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            out1, out2 = Path(first) / "out", Path(second) / "out"
            mechanical_cue(FIXTURE_PATH, out1)
            mechanical_cue(FIXTURE_PATH, out2)
            names1 = sorted(path.name for path in out1.iterdir())
            names2 = sorted(path.name for path in out2.iterdir())
            self.assertEqual(names1, names2)
            for name in names1:
                self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes(), name)

    def test_cli_round_trip_and_strict_verification(self):
        from wombmodels.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "cli"
            result = main(["mechanical-cue-model", "--config", str(FIXTURE_PATH),
                           "--out", str(output)])
            self.assertEqual(result, 0)
            checked = verify_bundle(output, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("mechanical-cue-model", checked["rerun_command"])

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
            target = moved / "trajectory_anisotropic_orthogonal_staged.csv"
            target.write_bytes(target.read_bytes() + b"\n")
            self.assertFalse(verify_bundle(moved, strict=True)["bytes_verified"])
            target.write_bytes((self.output / target.name).read_bytes())
            (moved / "extra.txt").write_text("undeclared\n")
            self.assertFalse(verify_bundle(moved, strict=True)["bytes_verified"])

    def test_receipt_pins_exact_input_source_and_output_bytes(self):
        self.assertEqual(self.receipt["bundle_kind"], RESULT_KIND)
        self.assertEqual(self.receipt["input_sha256"], sha256(FIXTURE_PATH.read_bytes()))
        self.assertIn("src/wombmodels/mechanical_cue.py", self.receipt["implementation_sha256"])
        self.assertEqual(len(self.receipt["outputs"]), 17)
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
