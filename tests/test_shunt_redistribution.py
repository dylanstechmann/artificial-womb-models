"""Tests for the T35 vascular shunt-redistribution and edema-masking counterexample."""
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
from wombmodels.shunt_redistribution import (
    RESULT_KIND,
    T23_LOCAL_COLUMNS,
    WORLDS,
    _integrate_shunt_observer,
    analytic_constant_receipt_shunt,
    shunt_redistribution,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "examples" / "shunt_redistribution_fixture.json"
EXPECTED_BALANCED = {
    "living_interface": 2.943520426347095,
    "staged": 1.9623469508980633,
    "synthetic": 0.9811734754490317,
}
EXPECTED_SHUNT_PRIMARY = {
    "living_interface": 3.969286296603496,
    "staged": 2.646190864402329,
    "synthetic": 1.3230954322011645,
}
EXPECTED_VISCERAL_DEPLETED = {
    "living_interface": 2.2596765128428293,
    "staged": 1.5064510085618843,
    "synthetic": 0.7532255042809421,
}
EXPECTED_EDEMA_FRACTION = 0.23232178291791794


def fixture():
    return json.loads(FIXTURE_PATH.read_bytes())


def read_csv(path):
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


def write_config(directory, config):
    path = Path(directory) / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


class ShuntRedistributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.output = cls.root / "bundle"
        cls.receipt = shunt_redistribution(FIXTURE_PATH, cls.output)
        cls.report = json.loads((cls.output / "shunt_redistribution_report.json").read_bytes())
        cls.summary = read_csv(cls.output / "shunt_redistribution_summary.csv")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def variant_report(self, name):
        return next(item for item in self.report["variants"] if item["variant"] == name)

    def test_bundle_kind_is_registered_as_known_and_dimensionless(self):
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)

    def test_terminal_maturation_and_edema_values(self):
        for name in EXPECTED_BALANCED:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                mp = item["terminal_primary_maturation"]
                mv = item["terminal_visceral_maturation"]
                ef = item["terminal_edema_fraction"]
                self.assertAlmostEqual(mp["balanced_perfusion"], EXPECTED_BALANCED[name], places=14)
                self.assertAlmostEqual(mv["balanced_perfusion"], EXPECTED_BALANCED[name], places=14)
                self.assertAlmostEqual(mp["shunt_redistribution"], EXPECTED_SHUNT_PRIMARY[name], places=14)
                self.assertAlmostEqual(mv["shunt_redistribution"], EXPECTED_VISCERAL_DEPLETED[name], places=14)
                self.assertAlmostEqual(mp["edema_masked_hypoperfusion"], EXPECTED_VISCERAL_DEPLETED[name], places=14)
                self.assertAlmostEqual(mv["edema_masked_hypoperfusion"], EXPECTED_VISCERAL_DEPLETED[name], places=14)
                self.assertEqual(ef["balanced_perfusion"], 0.0)
                self.assertEqual(ef["shunt_redistribution"], 0.0)
                self.assertAlmostEqual(ef["edema_masked_hypoperfusion"], EXPECTED_EDEMA_FRACTION, places=14)

    def test_t21_t23_t24_local_series_are_bitwise_identical_across_all_three_worlds(self):
        self.assertTrue(self.report["t21_t23_canonical_unchanged"])
        self.assertFalse(self.report["t24_channels_separate"])
        for name in EXPECTED_BALANCED:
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

    def test_total_receipt_and_apparent_mass_conserved_to_machine_precision(self):
        self.assertFalse(self.report["aggregate_receipt_and_apparent_mass_separate"])
        for name in EXPECTED_BALANCED:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["receipt_conserved"])
                self.assertTrue(item["apparent_mass_conserved"])
                self.assertLessEqual(item["max_receipt_conservation_error"], 1e-14)
                self.assertLessEqual(item["max_apparent_mass_conservation_error"], 1e-14)
                self.assertEqual(
                    item["aggregate_receipt_and_apparent_mass_separation"]["separated_pair_count"], 0,
                )
                bal = read_csv(self.output / f"trajectory_balanced_perfusion_{name}.csv")
                for world in WORLDS:
                    rows = read_csv(self.output / f"trajectory_{world}_{name}.csv")
                    for row, ref in zip(rows, bal):
                        self.assertAlmostEqual(
                            float(row["total_organ_receipt"]), float(row["deep_receipt_rate"]), places=14,
                        )
                        self.assertAlmostEqual(
                            float(row["apparent_mass"]), float(ref["apparent_mass"]), places=13,
                        )

    def test_primary_brain_sparing_false_reassurance(self):
        self.assertTrue(self.report["primary_false_reassurance_verified"])
        for name in EXPECTED_BALANCED:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["primary_false_reassurance_verified"])
                mp = item["terminal_primary_maturation"]
                mv = item["terminal_visceral_maturation"]
                self.assertGreater(mp["shunt_redistribution"], mp["balanced_perfusion"])
                self.assertLess(mv["shunt_redistribution"], mv["balanced_perfusion"])
                self.assertLess(mp["edema_masked_hypoperfusion"], mp["balanced_perfusion"])

    def test_visceral_only_separates_two_of_three_and_collapses_shunt_vs_edema(self):
        self.assertFalse(self.report["visceral_only_separates_all_pairs"])
        for name in EXPECTED_BALANCED:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["shunt_vs_edema_visceral_bitwise_identical"])
                sep = item["visceral_only_separation"]
                self.assertEqual(sep["separated_pair_count"], 2)
                self.assertFalse(
                    sep["pairs"]["shunt_redistribution__vs__edema_masked_hypoperfusion"]["separates"],
                )

    def test_edema_only_separates_two_of_three_and_collapses_balanced_vs_shunt(self):
        self.assertFalse(self.report["edema_only_separates_all_pairs"])
        for name in EXPECTED_BALANCED:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["balanced_vs_shunt_edema_bitwise_zero"])
                sep = item["edema_only_separation"]
                self.assertEqual(sep["separated_pair_count"], 2)
                self.assertFalse(
                    sep["pairs"]["balanced_perfusion__vs__shunt_redistribution"]["separates"],
                )

    def test_organ_asymmetry_only_separates_two_of_three_and_collapses_balanced_vs_edema(self):
        self.assertFalse(self.report["organ_asymmetry_only_separates_all_pairs"])
        for name in EXPECTED_BALANCED:
            with self.subTest(variant=name):
                item = self.variant_report(name)
                self.assertTrue(item["balanced_vs_edema_asymmetry_bitwise_zero"])
                sep = item["organ_asymmetry_only_separation"]
                self.assertEqual(sep["separated_pair_count"], 2)
                self.assertFalse(
                    sep["pairs"]["balanced_perfusion__vs__edema_masked_hypoperfusion"]["separates"],
                )

    def test_paired_branch_and_edema_separate_all_three_pairs(self):
        self.assertTrue(self.report["paired_branch_and_edema_separates_all_pairs"])
        for name in EXPECTED_BALANCED:
            with self.subTest(variant=name):
                sep = self.variant_report(name)["paired_branch_and_edema_separation"]
                self.assertTrue(sep["separates_all_pairs"])
                self.assertEqual(sep["separated_pair_count"], 3)

    def test_analytic_closed_form_across_turnover_regimes_and_fourth_order_convergence(self):
        times = [0.5 * i for i in range(81)]
        q0 = 0.75
        receipts = [q0 for _ in times]
        for lam in (0.0, 0.05, 0.25):
            for world in WORLDS:
                with self.subTest(lam=lam, world=world):
                    exp = {
                        "window_start": 10.0, "window_end": 30.0,
                        "primary_branch_weight": 0.4, "visceral_branch_weight": 0.6,
                        "shunt_shift": 0.3, "maturation_rate": 0.35, "turnover_rate": lam,
                        "separation_tolerance": 1e-6,
                    }
                    rows = _integrate_shunt_observer(times, receipts, receipts, world, exp)
                    for row in rows:
                        mp_ex, mv_ex, e_ex = analytic_constant_receipt_shunt(
                            row["dimensionless_time"], 10.0, 30.0, world,
                            0.4, 0.3, 0.35, lam, q0,
                        )
                        places = 12 if lam == 0.0 else 7
                        self.assertAlmostEqual(row["primary_maturation"], mp_ex, places=places)
                        self.assertAlmostEqual(row["visceral_maturation"], mv_ex, places=places)
                        self.assertAlmostEqual(row["edema_mass"], e_ex, places=places)

        # Fourth-order RK4 error reduction on a stiff turnover regime
        stiff = {
            "window_start": 10.0, "window_end": 30.0,
            "primary_branch_weight": 0.4, "visceral_branch_weight": 0.6,
            "shunt_shift": 0.3, "maturation_rate": 0.35, "turnover_rate": 1.2,
            "separation_tolerance": 1e-6,
        }
        mp_ex, _, _ = analytic_constant_receipt_shunt(
            40.0, 10.0, 30.0, "shunt_redistribution", 0.4, 0.3, 0.35, 1.2, q0,
        )
        err_1 = abs(_integrate_shunt_observer(times, receipts, receipts, "shunt_redistribution", stiff, 1)[-1]["primary_maturation"] - mp_ex)
        err_2 = abs(_integrate_shunt_observer(times, receipts, receipts, "shunt_redistribution", stiff, 2)[-1]["primary_maturation"] - mp_ex)
        self.assertGreater(err_1, 0.0)
        self.assertGreater(err_1 / err_2, 14.0)

    def test_summary_csv_contains_all_nine_variant_world_rows(self):
        self.assertEqual(len(self.summary), 9)
        keys = {(row["variant"], row["world"]) for row in self.summary}
        expected = {(v, w) for v in EXPECTED_BALANCED for w in WORLDS}
        self.assertEqual(keys, expected)

    def test_upstream_t23_t24_t25_t32_t33_t34_pinned_sources_remain_unchanged(self):
        register = json.loads((ROOT / "config/program/roadmap.json").read_bytes())
        for task_id in ("T23", "T24", "T25", "T32", "T33", "T34"):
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
        self.assertEqual(by_name["primary_maturation"]["requirement"], "required")
        self.assertEqual(by_name["visceral_maturation"]["requirement"], "required")
        self.assertEqual(by_name["edema_fraction"]["requirement"], "required")
        self.assertEqual(by_name["apparent_mass_and_total_receipt_only"]["requirement"], "insufficient")
        self.assertEqual(by_name["organ_asymmetry_only"]["requirement"], "insufficient")

    def test_malformed_inputs_publish_nothing(self):
        cases = [
            ("missing shunt_experiment", lambda c: c.pop("shunt_experiment")),
            ("missing wall", lambda c: c.pop("wall")),
            ("boolean schema", lambda c: c.__setitem__("schema_version", True)),
            ("inverted window", lambda c: c["shunt_experiment"]["shunt_window"].update(
                {"start": 30.0, "end": 10.0},
            )),
            ("window end at duration", lambda c: c["shunt_experiment"]["shunt_window"].__setitem__(
                "end", 40.0,
            )),
            ("off-grid window start", lambda c: c["shunt_experiment"]["shunt_window"].__setitem__(
                "start", 10.25,
            )),
            ("primary_branch_weight too low", lambda c: c["shunt_experiment"].__setitem__(
                "primary_branch_weight", 0.01,
            )),
            ("primary_branch_weight too high", lambda c: c["shunt_experiment"].__setitem__(
                "primary_branch_weight", 0.95,
            )),
            ("shunt_shift exceeds visceral share", lambda c: c["shunt_experiment"].__setitem__(
                "shunt_shift", 0.60,
            )),
            ("shunt_shift zero", lambda c: c["shunt_experiment"].__setitem__(
                "shunt_shift", 0.0,
            )),
            ("negative turnover_rate", lambda c: c["shunt_experiment"].__setitem__(
                "turnover_rate", -0.01,
            )),
            ("boolean maturation_rate", lambda c: c["shunt_experiment"].__setitem__(
                "maturation_rate", True,
            )),
        ]
        for label, mutate in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                config = fixture()
                mutate(config)
                output = Path(tmp) / "out"
                with self.assertRaises(InputError):
                    shunt_redistribution(write_config(tmp, config), output)
                self.assertFalse(output.exists())

    def test_duplicate_boolean_and_nonfinite_json_rejected(self):
        raw_cases = [
            b'{"schema_version": 1, "schema_version": 1}',
            FIXTURE_PATH.read_bytes().replace(b'"shunt_shift": 0.3', b'"shunt_shift": NaN'),
            FIXTURE_PATH.read_bytes().replace(b'"maturation_rate": 0.35', b'"maturation_rate": Infinity'),
            FIXTURE_PATH.read_bytes().replace(b'"turnover_rate": 0.05', b'"turnover_rate": false'),
        ]
        for raw in raw_cases:
            with self.subTest(raw=raw[:60]), tempfile.TemporaryDirectory() as tmp:
                config = Path(tmp) / "config.json"
                config.write_bytes(raw)
                output = Path(tmp) / "out"
                with self.assertRaises(InputError):
                    shunt_redistribution(config, output)
                self.assertFalse(output.exists())

    def test_work_budget_exhaustion_publishes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
                "wombmodels.shunt_redistribution.MAX_TOTAL_SUBSTEPS", 10):
            output = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "substep budget"):
                shunt_redistribution(FIXTURE_PATH, output)
            self.assertFalse(output.exists())

    def test_output_destination_is_exclusive(self):
        original = (self.output / "receipt.json").read_bytes()
        with self.assertRaisesRegex(InputError, "already exists"):
            shunt_redistribution(FIXTURE_PATH, self.output)
        self.assertEqual((self.output / "receipt.json").read_bytes(), original)

    def test_deterministic_publication(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            out1, out2 = Path(first) / "out", Path(second) / "out"
            shunt_redistribution(FIXTURE_PATH, out1)
            shunt_redistribution(FIXTURE_PATH, out2)
            names1 = sorted(path.name for path in out1.iterdir())
            names2 = sorted(path.name for path in out2.iterdir())
            self.assertEqual(names1, names2)
            for name in names1:
                self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes(), name)

    def test_cli_round_trip_and_strict_verification(self):
        from wombmodels.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "cli"
            result = main(["shunt-redistribution-model", "--config", str(FIXTURE_PATH),
                           "--out", str(output)])
            self.assertEqual(result, 0)
            checked = verify_bundle(output, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("shunt-redistribution-model", checked["rerun_command"])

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
            target = moved / "trajectory_edema_masked_hypoperfusion_staged.csv"
            target.write_bytes(target.read_bytes() + b"\n")
            self.assertFalse(verify_bundle(moved, strict=True)["bytes_verified"])
            target.write_bytes((self.output / target.name).read_bytes())
            (moved / "extra.txt").write_text("undeclared\n")
            self.assertFalse(verify_bundle(moved, strict=True)["bytes_verified"])

    def test_receipt_pins_exact_input_source_and_output_bytes(self):
        self.assertEqual(self.receipt["bundle_kind"], RESULT_KIND)
        self.assertEqual(self.receipt["input_sha256"], sha256(FIXTURE_PATH.read_bytes()))
        self.assertIn("src/wombmodels/shunt_redistribution.py", self.receipt["implementation_sha256"])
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

    def test_unknown_world_raises_input_error(self):
        with self.assertRaises(InputError):
            analytic_constant_receipt_shunt(
                10.0, 5.0, 15.0, "unknown_world", 0.4, 0.3, 0.35, 0.05, 0.75,
            )


if __name__ == "__main__":
    unittest.main()
