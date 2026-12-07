"""Regression tests for T37 synthetic dimensional ovine partial-support extensions (D26)."""
from __future__ import annotations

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

from wombmodels import ovine_partial_support as t36
from wombmodels import ovine_support_extensions as t37
from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import (
    DIMENSIONAL_BUNDLE_KINDS,
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main
from wombmodels.reproduction import rerun_bundle

ROOT = Path(__file__).resolve().parents[1]
T36_FIXTURE_PATH = ROOT / "examples/ovine_partial_support_fixture.json"
T37_FIXTURE_PATH = ROOT / "examples/ovine_support_extensions_fixture.json"
EXPECTED_FILES = {
    "input_config.json",
    "trajectory.csv",
    "cumulative_ledgers.csv",
    "ovine_support_extensions_report.json",
    "REPORT.md",
    "reproduction_plan.json",
    "receipt.json",
}


def fixture() -> dict:
    return json.loads(T37_FIXTURE_PATH.read_text(encoding="utf-8"))


def t36_neutral_config() -> dict:
    """Build a T37 config with every extension zeroed/neutralized to match T36."""
    base = json.loads(T36_FIXTURE_PATH.read_text(encoding="utf-8"))
    rs = base["hemodynamics"]["systemic_resistance_mmHg_s_per_mL"]
    hemo = {k: v for k, v in base["hemodynamics"].items() if k != "systemic_resistance_mmHg_s_per_mL"}
    return {
        "schema_version": 1,
        "fixture_notice": t37.NOTICE,
        "species": base["species"],
        "scope": base["scope"],
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "clinical_setpoints": False,
        "units": dict(t37.UNIT_CONTRACT),
        "time": dict(base["time"]),
        "hemodynamics": hemo,
        "resistance_perturbation": {
            "start_s": 0.0,
            "end_s": 0.0,
            "delta_umbilical_resistance_mmHg_s_per_mL": 0.0,
        },
        "systemic_branches": {
            "cerebral_resistance_mmHg_s_per_mL": 2.0 * rs,
            "visceral_resistance_mmHg_s_per_mL": 2.0 * rs,
            "cerebral_o2_consumption_fraction": 0.5,
            "cerebral_co2_production_fraction": 0.5,
        },
        "fetal_shunt": {"shunt_fraction": 0.0},
        "initial_content": dict(base["initial_content"]),
        "oxygen": dict(base["oxygen"]),
        "co2": {
            "solubility_mL_per_dL_per_mmHg": base["co2"]["solubility_mL_per_dL_per_mmHg"],
            "bicarbonate_capacity_mL_per_dL": 0.0,
            "bicarbonate_half_saturation_mmHg": 15.0,
            "inversion": {
                "max_pco2_mmHg": 200.0,
                "pco2_tolerance_mmHg": 1e-9,
                "content_tolerance_mL_per_dL": 1e-10,
                "max_iterations": 100,
            },
        },
        "metabolism": dict(base["metabolism"]),
        "device": dict(base["device"]),
        "diagnostics": dict(base["diagnostics"]),
        "tolerances": dict(base["tolerances"]),
    }


def smooth_piecewise_analytic_config() -> dict:
    cfg = fixture()
    for name in cfg["metabolism"]:
        cfg["metabolism"][name] = 0.0
    cfg["device"].update(
        o2_transfer_coefficient_mL_per_s_per_mmHg=0.0,
        co2_removal_coefficient_mL_per_s_per_mmHg=0.0,
        max_o2_transfer_mL_per_s=0.0,
        max_co2_removal_mL_per_s=0.0,
    )
    cfg["initial_content"]["venous_o2_mL_per_dL"] = cfg["initial_content"]["arterial_o2_mL_per_dL"]
    cfg["initial_content"]["venous_co2_mL_per_dL"] = cfg["initial_content"]["arterial_co2_mL_per_dL"]
    cfg["time"] = {"duration_s": 0.35, "output_step_s": 0.35, "substeps_per_output": 1}
    for side in ("arterial", "venous"):
        cfg["hemodynamics"][side]["compliance_volume_growth"] = 0.0
    cfg["hemodynamics"]["arterial"]["initial_volume_mL"] = 122.0
    # Off-grid knots inside (0, 0.35) must be pinned for 4th-order RK4 convergence.
    cfg["resistance_perturbation"] = {
        "start_s": 0.11,
        "end_s": 0.24,
        "delta_umbilical_resistance_mmHg_s_per_mL": 6.0,
    }
    return cfg


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


class OvineSupportExtensionsTests(unittest.TestCase):
    def run_model(self, config: dict):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        cfg_path = root / "config.json"
        cfg_path.write_text(json.dumps(config), encoding="utf-8")
        out = root / "bundle"
        receipt = t37.ovine_support_extensions(cfg_path, out)
        report = json.loads((out / "ovine_support_extensions_report.json").read_text(encoding="utf-8"))
        return receipt, report, read_csv(out / "trajectory.csv"), read_csv(out / "cumulative_ledgers.csv"), out

    def test_bundle_kind_registered_dimensional_and_not_dimensionless(self):
        self.assertIn(t37.RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(t37.RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertNotIn(t37.RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)

    def test_exact_numerical_reduction_invariant_to_t36_when_extensions_zeroed(self):
        t36_params = t36._validate(json.loads(T36_FIXTURE_PATH.read_text(encoding="utf-8")))
        t37_params = t37._validate(t36_neutral_config())
        base_out = t36._integrate(t36_params)
        ext_out = t37._integrate(t37_params)

        self.assertEqual(ext_out["event_knots_s"], [])
        self.assertEqual(len(ext_out["rows"]), len(base_out["rows"]))
        shared_traj_keys = list(base_out["rows"][0].keys())
        for left, right in zip(base_out["rows"], ext_out["rows"]):
            for key in shared_traj_keys:
                self.assertLessEqual(
                    abs(left[key] - right[key]),
                    1e-14,
                    f"T37 zeroed reduction mismatch on {key} at t={left['time_s']}: {left[key]} vs {right[key]}",
                )
            self.assertEqual(right["arterial_co2_bicarbonate_mL_per_dL"], 0.0)
            self.assertEqual(right["venous_co2_bicarbonate_mL_per_dL"], 0.0)
            self.assertEqual(right["shunted_umbilical_mL_per_s"], 0.0)
            self.assertAlmostEqual(
                right["cerebral_mL_per_s"] + right["visceral_mL_per_s"],
                right["systemic_mL_per_s"],
                places=15,
            )

        shared_ledger_keys = list(base_out["ledger_rows"][0].keys())
        for left, right in zip(base_out["ledger_rows"], ext_out["ledger_rows"]):
            for key in shared_ledger_keys:
                self.assertLessEqual(abs(left[key] - right[key]), 1e-14, key)

    def test_co2_bicarbonate_partitioning_monotonicity_and_bisection_inversion(self):
        for b_max in (0.0, 18.0):
            totals = []
            for pco2 in (0.0, 5.0, 20.0, 40.0, 80.0):
                item = t37.co2_content_components(pco2, 0.06, b_max, 15.0)
                self.assertAlmostEqual(
                    item["total_mL_per_dL"],
                    item["dissolved_mL_per_dL"] + item["bicarbonate_mL_per_dL"],
                    places=13,
                )
                totals.append(item["total_mL_per_dL"])
                inverted = t37.pco2_for_co2_content(
                    item["total_mL_per_dL"], 0.06, b_max, 15.0, 200.0, 1e-11, 1e-10, 100
                )
                self.assertLess(abs(inverted - pco2), 2e-9)
            self.assertTrue(all(a < b for a, b in zip(totals, totals[1:])))

        # Fail-closed bracket, content-tolerance, and iteration-budget errors
        with self.assertRaisesRegex(InputError, "bracket exhausted"):
            t37.pco2_for_co2_content(500.0, 0.06, 18.0, 15.0, 50.0, 1e-9, 1e-10, 100)
        with self.assertRaisesRegex(InputError, "content tolerance failed"):
            t37.pco2_for_co2_content(12.0, 0.06, 18.0, 15.0, 200.0, 100.0, 1e-12, 10)
        with self.assertRaisesRegex(InputError, "iteration/tolerance budget exhausted"):
            t37.pco2_for_co2_content(12.0, 0.06, 18.0, 15.0, 200.0, 1e-12, 1e-12, 2)

    def test_piecewise_resistance_perturbation_analytic_match_and_fourth_order_convergence(self):
        params = t37._validate(smooth_piecewise_analytic_config())
        exact_final = t37.piecewise_constant_compliance_analytic(0.35, params)
        errors = []
        for substeps in (1, 2, 4, 8):
            out = t37._integrate(params, substeps=substeps)
            self.assertEqual(out["event_knots_s"], [0.11, 0.24])
            errors.append(abs(out["rows"][-1]["arterial_volume_mL"] - exact_final["arterial_volume_mL"]))
            if substeps == 8:
                for row in out["rows"]:
                    exact = t37.piecewise_constant_compliance_analytic(row["time_s"], params)
                    for key in (
                        "arterial_volume_mL",
                        "venous_volume_mL",
                        "arterial_pressure_mmHg",
                        "venous_pressure_mmHg",
                        "umbilical_resistance_mmHg_s_per_mL",
                    ):
                        self.assertLess(abs(row[key] - exact[key]), 2e-6, (row["time_s"], key))
                    for flow_key, exact_flow in exact["flows"].items():
                        self.assertLess(abs(row[flow_key] - exact_flow), 2e-6, (row["time_s"], flow_key))

        self.assertTrue(all(a > b for a, b in zip(errors, errors[1:])), errors)
        self.assertGreater(errors[0] / errors[1], 15.0)
        self.assertGreater(errors[1] / errors[2], 15.0)
        self.assertGreater(errors[2] / errors[3], 15.0)
        self.assertLess(errors[-1], 1e-9)

    def test_canonical_conservation_branch_split_shunt_and_clamping_response(self):
        _receipt, report, rows, ledgers, _out = self.run_model(fixture())
        self.assertEqual(report["integration"]["event_knots_s"], [0.12, 0.28])
        times = [float(r["time_s"]) for r in rows]
        for expected_t in (0.0, 0.1, 0.12, 0.2, 0.28, 0.3, 0.4):
            self.assertTrue(any(abs(t - expected_t) < 1e-12 for t in times), times)

        # Clamping raises R_u from 10 to 15 on [0.12, 0.28) and lowers Qu accordingly
        row_pre = next(r for r in rows if abs(float(r["time_s"]) - 0.1) < 1e-12)
        row_mid = next(r for r in rows if abs(float(r["time_s"]) - 0.2) < 1e-12)
        row_post = next(r for r in rows if abs(float(r["time_s"]) - 0.3) < 1e-12)
        self.assertAlmostEqual(float(row_pre["umbilical_resistance_mmHg_s_per_mL"]), 10.0)
        self.assertAlmostEqual(float(row_mid["umbilical_resistance_mmHg_s_per_mL"]), 15.0)
        self.assertAlmostEqual(float(row_post["umbilical_resistance_mmHg_s_per_mL"]), 10.0)
        self.assertLess(float(row_mid["umbilical_mL_per_s"]), float(row_pre["umbilical_mL_per_s"]))

        # Exact blood, branch-split, shunt-split, O2, and CO2 conservation <= 1e-8 mL
        for name, val in report["maximum_absolute_conservation_residuals_mL"].items():
            self.assertLessEqual(val, 1e-8, (name, val))
        for r in rows:
            self.assertAlmostEqual(
                float(r["cerebral_mL_per_s"]) + float(r["visceral_mL_per_s"]),
                float(r["systemic_mL_per_s"]),
                places=12,
            )
            self.assertAlmostEqual(
                float(r["effective_exchange_umbilical_mL_per_s"]) + float(r["shunted_umbilical_mL_per_s"]),
                float(r["umbilical_mL_per_s"]),
                places=12,
            )
            self.assertGreater(float(r["arterial_co2_bicarbonate_mL_per_dL"]), 0.0)
            self.assertAlmostEqual(
                float(r["arterial_co2_dissolved_mL_per_dL"]) + float(r["arterial_co2_bicarbonate_mL_per_dL"]),
                float(r["arterial_co2_total_mL_per_dL"]),
                places=11,
            )

        # Higher shunt_fraction reduces oxygenator O2 addition and CO2 removal at fixed baseline flows
        cfg_no_shunt = fixture()
        cfg_no_shunt["fetal_shunt"]["shunt_fraction"] = 0.0
        cfg_hi_shunt = fixture()
        cfg_hi_shunt["fetal_shunt"]["shunt_fraction"] = 0.5
        out_0 = t37._integrate(t37._validate(cfg_no_shunt))
        out_5 = t37._integrate(t37._validate(cfg_hi_shunt))
        self.assertGreater(out_0["ledger_rows"][-1]["oxygenator_o2_added_mL"], out_5["ledger_rows"][-1]["oxygenator_o2_added_mL"])
        self.assertGreater(out_0["ledger_rows"][-1]["oxygenator_co2_removed_mL"], out_5["ledger_rows"][-1]["oxygenator_co2_removed_mL"])

    def test_isoresistance_branch_redistribution_preserves_total_systemic_flow_and_pressures(self):
        # Shifting R_cer/R_vis while keeping 1/R_cer + 1/R_vis == 1/5.0 leaves Pa, Pv, Qs identical
        cfg_a = fixture()
        cfg_a["systemic_branches"].update(
            cerebral_resistance_mmHg_s_per_mL=15.0,
            visceral_resistance_mmHg_s_per_mL=7.5,
        )
        cfg_b = fixture()
        cfg_b["systemic_branches"].update(
            cerebral_resistance_mmHg_s_per_mL=7.5,
            visceral_resistance_mmHg_s_per_mL=15.0,
        )
        out_a = t37._integrate(t37._validate(cfg_a))["rows"][-1]
        out_b = t37._integrate(t37._validate(cfg_b))["rows"][-1]
        for shared in ("arterial_pressure_mmHg", "venous_pressure_mmHg", "systemic_mL_per_s"):
            self.assertAlmostEqual(out_a[shared], out_b[shared], places=14)
        self.assertGreater(out_b["cerebral_mL_per_s"], out_a["cerebral_mL_per_s"])
        self.assertLess(out_b["visceral_mL_per_s"], out_a["visceral_mL_per_s"])
        self.assertGreater(out_b["cerebral_do2_mL_per_s"], out_a["cerebral_do2_mL_per_s"])

    def test_malformed_inputs_and_negative_branch_return_fail_closed_without_publishing(self):
        mutations = (
            (lambda c: c.update(clinical_setpoints=True), "clinical_setpoints"),
            (lambda c: c.update(human_gestation_prediction=True), "human_gestation_prediction"),
            (lambda c: c["fetal_shunt"].update(shunt_fraction=0.99), "shunt_fraction"),
            (lambda c: c["fetal_shunt"].update(shunt_fraction=-0.1), "shunt_fraction"),
            (lambda c: c["resistance_perturbation"].update(start_s=0.2, end_s=0.2, delta_umbilical_resistance_mmHg_s_per_mL=2.0), "end_s > start_s"),
            (lambda c: c["resistance_perturbation"].update(delta_umbilical_resistance_mmHg_s_per_mL=-1.0), "resistance perturbation delta"),
            (lambda c: c["systemic_branches"].update(cerebral_resistance_mmHg_s_per_mL=0.0), "cerebral resistance"),
            (lambda c: c["metabolism"].update(fetal_o2_consumption_mL_per_s=2.0), "Negative return content"),
            (lambda c: c.update(hardware_endpoint="ttyUSB0"), "config"),
        )
        for mutation, pattern in mutations:
            with self.subTest(pattern=pattern), tempfile.TemporaryDirectory() as tmp:
                cfg = fixture()
                mutation(cfg)
                cfg_path = Path(tmp) / "bad.json"
                cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
                out = Path(tmp) / "bundle"
                with self.assertRaisesRegex(InputError, pattern):
                    t37.ovine_support_extensions(cfg_path, out)
                self.assertFalse(out.exists())

    def test_sub_epsilon_nonzero_resistance_perturbation_fails_closed_and_boundary_windows_match_analytic(self):
        # Sub-2*KNOT_EPSILON_S nonzero perturbations must fail closed rather than silently dropping.
        for start_s, end_s in (
            (0.0, 5e-13),
            (0.2, 0.2 + 5e-13),
            (0.4 - 5e-13, 0.4),
        ):
            with self.subTest(window=(start_s, end_s)):
                cfg = fixture()
                cfg["resistance_perturbation"] = {
                    "start_s": start_s,
                    "end_s": end_s,
                    "delta_umbilical_resistance_mmHg_s_per_mL": 5.0,
                }
                with self.assertRaisesRegex(InputError, "end_s > start_s"):
                    t37._validate(cfg)

        # Boundary-coincident windows [0, dur], [0, 0.2], [0.2, dur] match piecewise analytic solution.
        for start_s, end_s in ((0.0, 0.35), (0.0, 0.2), (0.2, 0.35)):
            with self.subTest(analytic_window=(start_s, end_s)):
                cfg = smooth_piecewise_analytic_config()
                cfg["resistance_perturbation"] = {
                    "start_s": start_s,
                    "end_s": end_s,
                    "delta_umbilical_resistance_mmHg_s_per_mL": 4.0,
                }
                params = t37._validate(cfg)
                out = t37._integrate(params, substeps=16)
                exact = t37.piecewise_constant_compliance_analytic(0.35, params)
                self.assertLess(abs(out["rows"][-1]["arterial_volume_mL"] - exact["arterial_volume_mL"]), 1e-11)
                self.assertAlmostEqual(
                    out["rows"][-1]["umbilical_resistance_mmHg_s_per_mL"],
                    exact["umbilical_resistance_mmHg_s_per_mL"],
                    places=12,
                )

    def test_cli_round_trip_strict_verify_and_fresh_relocated_exact_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = root / "original"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = main([
                    "ovine-support-extensions-model",
                    "--config", str(T37_FIXTURE_PATH),
                    "--out", str(original),
                ])
            self.assertEqual(rc, 0)
            self.assertEqual({p.name for p in original.iterdir()}, EXPECTED_FILES)
            checked = verify_bundle(original, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["bundle_kind"], t37.RESULT_KIND)
            self.assertIn("ovine-support-extensions/1", checked["rerun_command"])
            self.assertTrue(any("dimensional units for numerical conditioning" in line for line in checked["limits"]))

            fresh_rep = root / "fresh-rep"
            fresh = rerun_bundle(original, fresh_rep)
            self.assertEqual(fresh["reproduction_status"], "reproduced_exact")
            self.assertEqual(fresh["entry_point"], "ovine-support-extensions/1")
            self.assertTrue(fresh["comparison"]["exact_match"])
            self.assertTrue(verify_bundle(fresh_rep, strict=True)["bytes_verified"])

            relocated = root / "relocated" / "renamed-t37"
            relocated.parent.mkdir()
            shutil.copytree(original, relocated)
            shutil.rmtree(original)
            self.assertTrue(verify_bundle(relocated, strict=True)["bytes_verified"])

            reloc_rep = root / "relocated-rep"
            moved = rerun_bundle(relocated, reloc_rep)
            self.assertEqual(moved["reproduction_status"], "reproduced_exact")
            self.assertTrue(moved["comparison"]["exact_match"])
            self.assertTrue(verify_bundle(reloc_rep, strict=True)["bytes_verified"])
            for name in ("reproduction_report.json", "receipt.json"):
                self.assertEqual((fresh_rep / name).read_bytes(), (reloc_rep / name).read_bytes(), name)

            # Tamper rejection before child execution
            mutated = root / "mutated"
            shutil.copytree(relocated, mutated)
            (mutated / "trajectory.csv").write_bytes((mutated / "trajectory.csv").read_bytes() + b"\n")
            with patch("wombmodels.reproduction._execute_entry_point") as execute:
                with self.assertRaises(InputError):
                    rerun_bundle(mutated, root / "mutated-rep")
            execute.assert_not_called()
            self.assertFalse((root / "mutated-rep").exists())


if __name__ == "__main__":
    unittest.main()
