import contextlib
import csv
import io
import json
import math
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import DIMENSIONLESS_BUNDLE_KINDS, KNOWN_BUNDLE_KINDS, verify_bundle
from wombmodels.cli import main
from wombmodels.reproduction import rerun_bundle
from wombmodels import ovine_partial_support as ops
from wombmodels.ovine_partial_support import (
    NOTICE,
    RESULT_KIND,
    _conservation_residuals,
    _evaluate,
    _initial_state,
    _integrate,
    _ph_surrogate,
    _validate,
    compliance,
    constant_compliance_analytic,
    hemodynamic_flows,
    ovine_partial_support,
    oxygen_content_components,
    po2_for_oxygen_content,
    pressure,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "examples/ovine_partial_support_fixture.json"
EXPECTED_FILES = {
    "input_config.json", "trajectory.csv", "cumulative_ledgers.csv",
    "ovine_partial_support_report.json", "REPORT.md", "reproduction_plan.json",
    "receipt.json",
}


def fixture():
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def without_external_gas(config):
    for name in config["metabolism"]:
        config["metabolism"][name] = 0.0
    config["device"].update(
        o2_transfer_coefficient_mL_per_s_per_mmHg=0.0,
        co2_removal_coefficient_mL_per_s_per_mmHg=0.0,
        max_o2_transfer_mL_per_s=0.0,
        max_co2_removal_mL_per_s=0.0,
    )
    return config


def uniform_gas(config):
    config["initial_content"]["venous_o2_mL_per_dL"] = config["initial_content"]["arterial_o2_mL_per_dL"]
    config["initial_content"]["venous_co2_mL_per_dL"] = config["initial_content"]["arterial_co2_mL_per_dL"]
    return config


def smooth_analytic_config():
    config = without_external_gas(uniform_gas(fixture()))
    config["time"] = {"duration_s": 0.25, "output_step_s": 0.25, "substeps_per_output": 1}
    for side in ("arterial", "venous"):
        config["hemodynamics"][side]["compliance_volume_growth"] = 0.0
    config["hemodynamics"]["arterial"]["initial_volume_mL"] = 122.0
    return config


class OvinePartialSupportTests(unittest.TestCase):
    def run_model(self, config):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        path = root / "config.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        output = root / "bundle"
        receipt = ovine_partial_support(path, output)
        report = json.loads((output / "ovine_partial_support_report.json").read_text(encoding="utf-8"))
        return receipt, report, read_csv(output / "trajectory.csv"), read_csv(
            output / "cumulative_ledgers.csv"), output

    def test_dissolved_only_zero_content_and_monotonicity(self):
        dissolved = [oxygen_content_components(po2, 0.0, 20.0, 2.0, 0.003)
                     for po2 in (0.0, 1.0, 20.0, 80.0)]
        self.assertEqual(dissolved[0], {
            "hb_bound_mL_per_dL": 0.0,
            "dissolved_mL_per_dL": 0.0,
            "total_mL_per_dL": 0.0,
        })
        self.assertTrue(all(item["hb_bound_mL_per_dL"] == 0.0 for item in dissolved))
        for po2, item in zip((0.0, 1.0, 20.0, 80.0), dissolved):
            self.assertEqual(item["dissolved_mL_per_dL"], 0.003 * po2)
            self.assertEqual(item["total_mL_per_dL"], item["dissolved_mL_per_dL"])
        totals = [item["total_mL_per_dL"] for item in dissolved]
        self.assertTrue(all(a < b for a, b in zip(totals, totals[1:])))
        self.assertEqual(po2_for_oxygen_content(
            0.0, 4.0, 20.0, 2.0, 0.003, 200.0, 1e-10, 1e-12, 100), 0.0)

    def test_hb_plus_dissolved_sum_and_inversion_round_trips(self):
        for hb in (0.0, 4.0):
            for po2 in (0.25, 5.0, 20.0, 55.0):
                with self.subTest(hb=hb, po2=po2):
                    item = oxygen_content_components(po2, hb, 20.0, 2.0, 0.003)
                    self.assertAlmostEqual(
                        item["total_mL_per_dL"],
                        item["hb_bound_mL_per_dL"] + item["dissolved_mL_per_dL"], places=13)
                    inverted = po2_for_oxygen_content(
                        item["total_mL_per_dL"], hb, 20.0, 2.0, 0.003,
                        200.0, 1e-9, 1e-11, 100)
                    self.assertLess(abs(inverted - po2), 2e-8)

    def test_inversion_bracket_tolerance_and_iteration_failures(self):
        with self.assertRaisesRegex(InputError, "bracket exhausted"):
            po2_for_oxygen_content(1000.0, 4.0, 20.0, 2.0, 0.003,
                                   10.0, 1e-8, 1e-10, 100)
        with self.assertRaisesRegex(InputError, "content tolerance failed"):
            po2_for_oxygen_content(2.0, 4.0, 20.0, 2.0, 0.003,
                                   200.0, 100.0, 1e-12, 10)
        with self.assertRaisesRegex(InputError, "iteration/tolerance budget exhausted"):
            po2_for_oxygen_content(2.0, 4.0, 20.0, 2.0, 0.003,
                                   200.0, 1e-12, 1e-12, 1)

    def test_pressure_compliance_and_supported_flow_directions(self):
        self.assertAlmostEqual(compliance(120.0, 1.0, 0.02, 120.0), 1.0)
        self.assertAlmostEqual(pressure(120.0, 90.0, 1.0, 0.02, 120.0), 30.0)
        self.assertLess(compliance(60.0, 1.0, 0.1, 100.0), 1.0)
        with self.assertRaisesRegex(InputError, "must be positive"):
            compliance(0.0, 1.0, 0.1, 100.0)
        with self.assertRaisesRegex(InputError, "compliance must be positive"):
            compliance(1.0, 1.0, 10.0, 100.0)
        flows = hemodynamic_flows(30.0, 25.0, 5.0, 10.0, 20.0, 5.0, 45.0)
        self.assertEqual(flows, {
            "systemic_mL_per_s": 1.0,
            "umbilical_mL_per_s": 1.0,
            "cardiac_mL_per_s": 2.0,
        })
        config = fixture()
        config["hemodynamics"]["cardiac_pressure_mmHg"] = 0.0
        with self.assertRaisesRegex(InputError, "Unsupported reverse flow in cardiac"):
            _integrate(_validate(config))

    def test_constant_compliance_analytic_trajectory_and_exponential(self):
        parameters = _validate(smooth_analytic_config())
        integrated = _integrate(parameters, substeps=8)
        va0, vv0 = 122.0, 500.0
        for row in integrated["rows"]:
            time = row["time_s"]
            exact = constant_compliance_analytic(time, parameters["hemodynamics"], va0, vv0)
            for name in ("arterial_volume_mL", "venous_volume_mL",
                         "arterial_pressure_mmHg", "venous_pressure_mmHg"):
                self.assertLess(abs(row[name] - exact[name]), 2e-6, name)
        initial = constant_compliance_analytic(0.0, parameters["hemodynamics"], va0, vv0)
        later = constant_compliance_analytic(0.1, parameters["hemodynamics"], va0, vv0)
        equilibrium = initial["equilibrium_pressure_difference_mmHg"]
        expected = equilibrium + (initial["pressure_difference_mmHg"] - equilibrium) * math.exp(
            -initial["decay_rate_per_s"] * 0.1)
        self.assertAlmostEqual(later["pressure_difference_mmHg"], expected, places=13)

    def test_zero_source_sink_equilibrium_has_constant_primary_state(self):
        config = without_external_gas(uniform_gas(fixture()))
        integrated = _integrate(_validate(config))
        first, last = integrated["rows"][0], integrated["rows"][-1]
        for name in ("arterial_volume_mL", "venous_volume_mL",
                     "arterial_o2_inventory_mL", "venous_o2_inventory_mL",
                     "arterial_co2_inventory_mL", "venous_co2_inventory_mL",
                     "arterial_o2_content_mL_per_dL", "venous_o2_content_mL_per_dL",
                     "arterial_co2_content_mL_per_dL", "venous_co2_content_mL_per_dL"):
            self.assertEqual(first[name], last[name], name)
        final_ledger = integrated["ledger_rows"][-1]
        for name in ("fetal_o2_consumed_mL", "placental_o2_consumed_mL",
                     "oxygenator_o2_added_mL", "fetal_co2_produced_mL",
                     "placental_co2_produced_mL", "oxygenator_co2_removed_mL"):
            self.assertEqual(final_ledger[name], 0.0)

    def test_global_blood_o2_co2_identities_and_published_components(self):
        _receipt, report, rows, ledgers, _output = self.run_model(fixture())
        first, last = rows[0], rows[-1]
        cumulative = ledgers[-1]
        self.assertAlmostEqual(
            float(last["arterial_volume_mL"]) + float(last["venous_volume_mL"]),
            float(first["arterial_volume_mL"]) + float(first["venous_volume_mL"]), places=10)
        arterial_expected = (float(first["arterial_volume_mL"])
                             + float(cumulative["transported_cardiac_blood_mL"])
                             - float(cumulative["transported_systemic_blood_mL"])
                             - float(cumulative["transported_umbilical_blood_mL"]))
        self.assertAlmostEqual(float(last["arterial_volume_mL"]), arterial_expected, places=10)
        o2_delta = ((float(last["arterial_o2_inventory_mL"]) + float(last["venous_o2_inventory_mL"]))
                    - (float(first["arterial_o2_inventory_mL"]) + float(first["venous_o2_inventory_mL"])))
        self.assertAlmostEqual(o2_delta,
                               float(cumulative["oxygenator_o2_added_mL"])
                               - float(cumulative["fetal_o2_consumed_mL"])
                               - float(cumulative["placental_o2_consumed_mL"]), places=10)
        co2_delta = ((float(last["arterial_co2_inventory_mL"]) + float(last["venous_co2_inventory_mL"]))
                     - (float(first["arterial_co2_inventory_mL"]) + float(first["venous_co2_inventory_mL"])))
        self.assertAlmostEqual(co2_delta,
                               float(cumulative["fetal_co2_produced_mL"])
                               + float(cumulative["placental_co2_produced_mL"])
                               - float(cumulative["oxygenator_co2_removed_mL"]), places=10)
        self.assertAlmostEqual(float(cumulative["transported_systemic_blood_mL"]), 0.35, places=12)
        self.assertAlmostEqual(float(cumulative["transported_umbilical_blood_mL"]), 0.35, places=12)
        self.assertAlmostEqual(float(cumulative["transported_cardiac_blood_mL"]), 0.70, places=12)
        self.assertAlmostEqual(float(cumulative["fetal_o2_consumed_mL"]), 0.0008 * 0.35, places=14)
        self.assertGreater(float(cumulative["oxygenator_o2_added_mL"]), 0.0)
        self.assertGreater(float(cumulative["oxygenator_co2_removed_mL"]), 0.0)
        self.assertTrue(all(value <= 1e-8 for value in
                            report["maximum_absolute_conservation_residuals_mL"].values()))
        for row in rows:
            self.assertGreater(float(row["systemic_mL_per_s"]), 0.0)
            self.assertGreater(float(row["umbilical_mL_per_s"]), 0.0)
            self.assertGreater(float(row["cardiac_mL_per_s"]), 0.0)
            for side in ("arterial", "venous"):
                self.assertAlmostEqual(
                    float(row[f"{side}_o2_total_mL_per_dL"]),
                    float(row[f"{side}_o2_hb_bound_mL_per_dL"])
                    + float(row[f"{side}_o2_dissolved_mL_per_dL"]), places=8)

    def test_fetal_placental_oxygenator_and_co2_removal_signs(self):
        cases = ("fetal", "placental", "oxygenator", "co2_removal")
        for case in cases:
            with self.subTest(case=case):
                config = without_external_gas(fixture())
                if case == "fetal":
                    config["metabolism"]["fetal_o2_consumption_mL_per_s"] = 0.0008
                    config["metabolism"]["fetal_co2_production_mL_per_s"] = 0.0006
                elif case == "placental":
                    config["metabolism"]["placental_o2_consumption_mL_per_s"] = 0.0002
                    config["metabolism"]["placental_co2_production_mL_per_s"] = 0.00015
                elif case == "oxygenator":
                    config["device"]["o2_transfer_coefficient_mL_per_s_per_mmHg"] = 0.00001
                    config["device"]["max_o2_transfer_mL_per_s"] = 0.001
                else:
                    config["device"]["co2_removal_coefficient_mL_per_s_per_mmHg"] = 0.00001
                    config["device"]["max_co2_removal_mL_per_s"] = 0.0005
                parameters = _validate(config)
                derivative, details = _evaluate(_initial_state(parameters), parameters)
                total_o2 = math.fsum(derivative[2:4])
                total_co2 = math.fsum(derivative[4:6])
                if case == "fetal":
                    self.assertAlmostEqual(total_o2, -0.0008, places=14)
                    self.assertAlmostEqual(total_co2, 0.0006, places=14)
                elif case == "placental":
                    self.assertAlmostEqual(total_o2, -0.0002, places=14)
                    self.assertAlmostEqual(total_co2, 0.00015, places=14)
                elif case == "oxygenator":
                    self.assertGreater(total_o2, 0.0)
                    self.assertAlmostEqual(total_o2, details["oxygenator_o2_mL_per_s"], places=15)
                    self.assertEqual(total_co2, 0.0)
                else:
                    self.assertEqual(total_o2, 0.0)
                    self.assertLess(total_co2, 0.0)
                    self.assertAlmostEqual(total_co2, -details["oxygenator_co2_removal_mL_per_s"], places=15)

    def test_zero_device_gradient_and_bounded_transfer(self):
        parameters = _validate(fixture())
        _, baseline = _evaluate(_initial_state(parameters), parameters)
        config = fixture()
        config["device"]["po2_mmHg"] = baseline["po2"]["arterial"]
        config["device"]["pco2_mmHg"] = baseline["pco2"]["arterial"]
        parameters = _validate(config)
        _, details = _evaluate(_initial_state(parameters), parameters)
        self.assertEqual(details["oxygenator_o2_mL_per_s"], 0.0)
        self.assertEqual(details["oxygenator_co2_removal_mL_per_s"], 0.0)

        config = fixture()
        config["device"].update(
            o2_transfer_coefficient_mL_per_s_per_mmHg=1.0,
            co2_removal_coefficient_mL_per_s_per_mmHg=1.0,
            max_o2_transfer_mL_per_s=1e-9,
            max_co2_removal_mL_per_s=2e-9,
        )
        parameters = _validate(config)
        _, details = _evaluate(_initial_state(parameters), parameters)
        self.assertEqual(details["oxygenator_o2_mL_per_s"], 1e-9)
        self.assertEqual(details["oxygenator_co2_removal_mL_per_s"], 2e-9)

    def test_ph_direction_and_dynamic_independence(self):
        diagnostics = {"pH_reference": 7.4, "pco2_reference_mmHg": 40.0}
        self.assertGreater(_ph_surrogate(20.0, diagnostics), _ph_surrogate(40.0, diagnostics))
        self.assertIsNone(_ph_surrogate(0.0, diagnostics))
        first_config = fixture()
        second_config = fixture()
        second_config["diagnostics"] = {"pH_reference": 7.0, "pco2_reference_mmHg": 20.0}
        first = _integrate(_validate(first_config))["rows"]
        second = _integrate(_validate(second_config))["rows"]
        dynamic_names = [name for name in first[0] if name != "pH_surrogate"]
        for left, right in zip(first, second):
            self.assertEqual({name: left[name] for name in dynamic_names},
                             {name: right[name] for name in dynamic_names})
            self.assertNotEqual(left["pH_surrogate"], right["pH_surrogate"])

    def test_one_two_four_eight_substep_refinement_is_fourth_order(self):
        parameters = _validate(smooth_analytic_config())
        exact = constant_compliance_analytic(0.25, parameters["hemodynamics"], 122.0, 500.0)
        errors = []
        for refinement in (1, 2, 4, 8):
            integrated = _integrate(parameters, substeps=refinement)
            errors.append(abs(integrated["rows"][-1]["arterial_volume_mL"]
                              - exact["arterial_volume_mL"]))
        self.assertTrue(all(a > b for a, b in zip(errors, errors[1:])), errors)
        self.assertGreater(errors[0] / errors[1], 15.0)
        self.assertGreater(errors[1] / errors[2], 15.0)
        self.assertGreater(errors[2] / errors[3], 15.0)
        self.assertLess(errors[-1], 1e-9)

    def test_shortened_terminal_interval_and_work_budget(self):
        _receipt, report, rows, ledgers, _output = self.run_model(fixture())
        self.assertEqual(len(rows), 5)
        for actual, expected in zip((float(row["time_s"]) for row in rows),
                                    (0.0, 0.1, 0.2, 0.3, 0.35)):
            self.assertAlmostEqual(actual, expected, places=14)
        self.assertEqual(float(ledgers[-1]["time_s"]), 0.35)
        self.assertEqual(report["integration"]["accepted_substeps"], 8)
        with tempfile.TemporaryDirectory() as temp, patch.object(ops, "MAX_TOTAL_SUBSTEPS", 1):
            root = Path(temp)
            output = root / "bundle"
            with self.assertRaisesRegex(InputError, "substep budget"):
                ovine_partial_support(FIXTURE_PATH, output)
            self.assertFalse(output.exists())

    def test_malformed_scope_units_booleans_and_compliance_publish_nothing(self):
        mutations = (
            (lambda c: c.update(scope="late gestation"), "species/scope"),
            (lambda c: c.update(species="Ovis"), "species/scope"),
            (lambda c: c["units"].update(pressure="Pa"), "unit contract"),
            (lambda c: c.update(clinical_setpoints=True), "clinical_setpoints"),
            (lambda c: c.update(human_gestation_prediction=1), "human_gestation_prediction"),
            (lambda c: c["metabolism"].update(fetal_o2_consumption_mL_per_s=False), "finite number"),
            (lambda c: c["time"].update(substeps_per_output=True), "substeps_per_output"),
            (lambda c: c["hemodynamics"]["arterial"].update(compliance_mL_per_mmHg=0.0), "C0"),
            (lambda c: c.update(device_endpoint="serial://example"), "config"),
        )
        for mutation, message in mutations:
            with self.subTest(message=message), tempfile.TemporaryDirectory() as temp:
                config = fixture()
                mutation(config)
                root = Path(temp)
                path = root / "config.json"
                path.write_text(json.dumps(config), encoding="utf-8")
                output = root / "bundle"
                with self.assertRaisesRegex(InputError, message):
                    ovine_partial_support(path, output)
                self.assertFalse(output.exists())

    def test_duplicate_nonfinite_and_boolean_json_rejected(self):
        raw_cases = (
            b'{"schema_version": 1, "schema_version": 1}',
            FIXTURE_PATH.read_bytes().replace(b'"duration_s": 0.35', b'"duration_s": NaN'),
            FIXTURE_PATH.read_bytes().replace(b'"po2_mmHg": 80.0', b'"po2_mmHg": Infinity'),
            FIXTURE_PATH.read_bytes().replace(
                b'"biological_measurements": false', b'"biological_measurements": true'),
        )
        for raw in raw_cases:
            with self.subTest(raw=raw[:60]), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                path = root / "config.json"
                path.write_bytes(raw)
                output = root / "bundle"
                with self.assertRaises(InputError):
                    ovine_partial_support(path, output)
                self.assertFalse(output.exists())

    def test_negative_return_content_fails_without_clipping_or_publication(self):
        config = fixture()
        config["metabolism"]["fetal_o2_consumption_mL_per_s"] = 1.0
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "config.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            output = root / "bundle"
            with self.assertRaisesRegex(InputError, "Negative return content"):
                ovine_partial_support(path, output)
            self.assertFalse(output.exists())

    def test_residual_failure_and_nonfinite_state_fail_without_correction(self):
        def corrupted(state, initial):
            result = _conservation_residuals(state, initial)
            result["total_blood"] = 1.0
            return result
        with tempfile.TemporaryDirectory() as temp, patch.object(
                ops, "_conservation_residuals", side_effect=corrupted):
            root = Path(temp)
            output = root / "bundle"
            with self.assertRaisesRegex(InputError, "Blood conservation residual exceeded"):
                ovine_partial_support(FIXTURE_PATH, output)
            self.assertFalse(output.exists())
        parameters = _validate(fixture())
        with patch.object(ops, "_rk4_step", return_value=[float("nan")] * len(ops.STATE_NAMES)):
            with self.assertRaisesRegex(InputError, "nonfinite state"):
                _integrate(parameters)

    def test_deterministic_publication_exclusive_destination_and_dimensional_notice(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            one, two = Path(first) / "bundle", Path(second) / "bundle"
            receipt_one = ovine_partial_support(FIXTURE_PATH, one)
            receipt_two = ovine_partial_support(FIXTURE_PATH, two)
            self.assertEqual(receipt_one, receipt_two)
            self.assertEqual({path.name for path in one.iterdir()}, EXPECTED_FILES)
            for path in one.iterdir():
                self.assertEqual(path.read_bytes(), (two / path.name).read_bytes(), path.name)
            self.assertEqual((one / "input_config.json").read_bytes(), FIXTURE_PATH.read_bytes())
            report = json.loads((one / "ovine_partial_support_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["result_kind"], RESULT_KIND)
            self.assertEqual(report["fixture_notice"], NOTICE)
            self.assertFalse(report["biological_measurements"])
            self.assertFalse(report["physiologically_calibrated"])
            self.assertFalse(report["human_gestation_prediction"])
            self.assertFalse(report["clinical_setpoints"])
            self.assertIn("0.01*Q*content", report["model_equations"]["gas_advection"])
            self.assertEqual(report["qualification_status"], "dimensional_software_checks_passed")
            self.assertNotIn("integration_todo", report)
            plan = json.loads((one / "reproduction_plan.json").read_text(encoding="utf-8"))
            self.assertEqual(plan["entry_point"], "ovine-partial-support/1")
            self.assertEqual(plan["inputs"], ["input_config.json"])
            self.assertEqual(plan["input_mapping"], {"input_config.json": "config.json"})
            plan_text = (one / "reproduction_plan.json").read_text(encoding="utf-8")
            self.assertNotIn("Integration TODO", plan_text)
            self.assertNotIn("Every value in these fixtures is dimensionless", plan_text)
            self.assertIn("units do not imply measurement", plan_text)
            self.assertIn(NOTICE, (one / "REPORT.md").read_text(encoding="utf-8"))
            original = (one / "receipt.json").read_bytes()
            with self.assertRaisesRegex(InputError, "already exists"):
                ovine_partial_support(FIXTURE_PATH, one)
            self.assertEqual((one / "receipt.json").read_bytes(), original)

    def test_cli_round_trip_strict_verification_and_dimensional_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "cli-bundle"
            with contextlib.redirect_stdout(io.StringIO()):
                result = main([
                    "ovine-partial-support-model", "--config", str(FIXTURE_PATH),
                    "--out", str(output),
                ])
            self.assertEqual(result, 0)
            self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
            self.assertNotIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)
            checked = verify_bundle(output, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["bundle_kind"], RESULT_KIND)
            self.assertIn("ovine-partial-support/1", checked["rerun_command"])
            self.assertFalse(any("Every fixture value" in item for item in checked["limits"]))
            self.assertTrue(any("dimensional units for numerical conditioning" in item
                                for item in checked["limits"]))
            receipt = json.loads((output / "receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["metadata"]["qualification_status"],
                             "dimensional_software_checks_passed")
            self.assertFalse(receipt["metadata"]["clinical_setpoints"])
            self.assertFalse(receipt["metadata"]["human_gestation_prediction"])

    def test_fresh_and_relocated_exact_reruns_match_reports_and_receipts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original = root / "original"
            ovine_partial_support(FIXTURE_PATH, original)
            fresh_report = root / "fresh-reproduction"
            fresh = rerun_bundle(original, fresh_report)
            self.assertEqual(fresh["reproduction_status"], "reproduced_exact")
            self.assertEqual(fresh["entry_point"], "ovine-partial-support/1")
            self.assertTrue(fresh["comparison"]["exact_match"])
            self.assertTrue(fresh["payload_diagnostic"]["exact_match"])
            self.assertTrue(verify_bundle(fresh_report, strict=True)["bytes_verified"])

            relocated = root / "relocated" / "renamed-ovine"
            relocated.parent.mkdir()
            shutil.copytree(original, relocated)
            shutil.rmtree(original)
            self.assertTrue(verify_bundle(relocated, strict=True)["bytes_verified"])
            relocated_report = root / "relocated-reproduction"
            moved = rerun_bundle(relocated, relocated_report)
            self.assertEqual(moved["reproduction_status"], "reproduced_exact")
            self.assertTrue(moved["comparison"]["exact_match"])
            self.assertTrue(verify_bundle(relocated_report, strict=True)["bytes_verified"])
            for name in ("reproduction_report.json", "receipt.json"):
                self.assertEqual((fresh_report / name).read_bytes(),
                                 (relocated_report / name).read_bytes(), name)

    def test_tamper_and_clinical_metadata_rejected_before_child_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original = root / "original"
            ovine_partial_support(FIXTURE_PATH, original)

            mutated = root / "mutated"
            shutil.copytree(original, mutated)
            target = mutated / "trajectory.csv"
            target.write_bytes(target.read_bytes() + b"\n")
            self.assertFalse(verify_bundle(mutated, strict=True)["bytes_verified"])
            with patch("wombmodels.reproduction._execute_entry_point") as execute:
                with self.assertRaises(InputError):
                    rerun_bundle(mutated, root / "mutated-report")
            execute.assert_not_called()
            self.assertFalse((root / "mutated-report").exists())

            tampered = root / "tampered"
            shutil.copytree(original, tampered)
            receipt_path = tampered / "receipt.json"
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["metadata"]["clinical_setpoints"] = True
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            with patch("wombmodels.reproduction._execute_entry_point") as execute:
                with self.assertRaisesRegex(InputError, "clinical_setpoints"):
                    rerun_bundle(tampered, root / "tampered-report")
            execute.assert_not_called()
            self.assertFalse((root / "tampered-report").exists())


if __name__ == "__main__":
    unittest.main()
