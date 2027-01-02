"""Pure-stdlib unit, benchmark, security, schematic & guardrail tests for Wave I Track B1 (Module 3D)."""
from __future__ import annotations

import ast
import csv
import io
import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from tests.host_path_helpers import assert_no_host_path_leak
from wombmodels.artifacts import InputError
from wombmodels.benchmarks import mcl_benchtop_audit as audit_mod
from wombmodels.bundle_verification import verify_bundle
from wombmodels.engineering import ap_oxygenator_hydraulics as ap3a
from wombmodels.engineering import mcl_benchtop_bridge as mcl
from wombmodels.schematics import load_layout, publish_schematic, render_html, render_svg

REPO_ROOT = Path(__file__).resolve().parents[2]
PHANTOM_SCHEMATIC = REPO_ROOT / "config" / "schematics" / "benchtop_mcl_phantom_v1.json"
SPEC_DOC = REPO_ROOT / "docs" / "BENCHTOP_MCL_TEST_RIG_SPEC.md"
TRACK_B1_PY_FILES = (
    REPO_ROOT / "src" / "wombmodels" / "engineering" / "mcl_benchtop_bridge.py",
    REPO_ROOT / "src" / "wombmodels" / "benchmarks" / "mcl_benchtop_audit.py",
    Path(__file__).resolve(),
)


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    cols = list(rows[0].keys())
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buf.getvalue(), encoding="utf-8")


def _sample_calibration(fluid_id: str = "glycerol_38pct_37c") -> dict[str, object]:
    return {
        "schema_version": 1,
        "scope": mcl.SCOPE_NON_BIOLOGICAL,
        "rig_id": "bench_rig_alpha_01",
        "fluid_id": fluid_id,
        "calibration_date": "2027-01-02",
        "reference_standard": "NIST-traceable deadweight pressure + gravimetric flow + certified O2/CO2 gas",
        "biological_measurements": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "all_prices_null": True,
        "price_totals_computed": False,
        "channels": {
            "p_art_mmHg": {"offset": 0.0, "gain": 1.0, "uncertainty_1sigma": 0.25, "tau_90_s": 0.2, "price": None},
            "p_ven_mmHg": {"offset": 0.0, "gain": 1.0, "uncertainty_1sigma": 0.15, "tau_90_s": 0.2, "price": None},
            "q_loop_mL_per_s": {"offset": 0.0, "gain": 1.0, "uncertainty_1sigma": 0.025, "tau_90_s": 0.4, "price": None},
            "po2_out_mmHg": {"offset": 0.0, "gain": 1.0, "uncertainty_1sigma": 0.80, "tau_90_s": 8.0, "price": None},
            "pco2_out_mmHg": {"offset": 0.0, "gain": 1.0, "uncertainty_1sigma": 0.35, "tau_90_s": 10.0, "price": None},
            "temp_c": {"offset": 0.0, "gain": 1.0, "uncertainty_1sigma": 0.05, "tau_90_s": 1.0, "price": None},
        },
    }


class MCLWorkingFluidsAndPhysicsTests(unittest.TestCase):
    """Non-biological working-fluid profiles, Hb=0 Henry NTU exactness, and MCL conservation."""

    def test_working_fluids_non_biological_and_temperature_monotone(self) -> None:
        self.assertEqual(
            set(mcl.MCL_FLUID_PROFILES),
            {"water_20c", "water_37c", "glycerol_38pct_25c", "glycerol_38pct_37c"},
        )
        for fid, prof in mcl.MCL_FLUID_PROFILES.items():
            self.assertEqual(prof.hemoglobin_g_per_dL, 0.0, fid)
            self.assertEqual(prof.hematocrit_pct, 0.0, fid)
            self.assertTrue(prof.non_biological, fid)
            # Exact identity at T == T_ref
            at_ref = mcl.fluid_properties_at_temperature(prof, prof.temperature_ref_c)
            self.assertEqual(at_ref["viscosity_Pa_s"], prof.viscosity_Pa_s)
            self.assertEqual(at_ref["density_kg_m3"], prof.density_kg_m3)
            self.assertEqual(at_ref["alpha_o2_mL_dL_mmHg"], prof.alpha_o2_mL_dL_mmHg)
            self.assertEqual(at_ref["viscosity_ratio"], 1.0)
            # Cooling raises viscosity and Henry solubility
            cold = mcl.fluid_properties_at_temperature(prof, prof.temperature_ref_c - 5.0)
            warm = mcl.fluid_properties_at_temperature(prof, prof.temperature_ref_c + 5.0)
            self.assertGreater(cold["viscosity_Pa_s"], at_ref["viscosity_Pa_s"])
            self.assertLess(warm["viscosity_Pa_s"], at_ref["viscosity_Pa_s"])
            self.assertGreater(cold["alpha_o2_mL_dL_mmHg"], at_ref["alpha_o2_mL_dL_mmHg"])
            self.assertLess(warm["alpha_o2_mL_dL_mmHg"], at_ref["alpha_o2_mL_dL_mmHg"])

    def test_hb0_henry_ntu_matches_module_3a_and_conserves_volume(self) -> None:
        geom = mcl.default_mcl_oxygenator()
        for fid in ("water_20c", "water_37c", "glycerol_38pct_25c", "glycerol_38pct_37c"):
            fl = mcl.MCL_FLUID_PROFILES[fid]
            hb0 = mcl.to_hb0_blood_gas_profile(fl)
            self.assertEqual(hb0.hemoglobin_g_per_dL, 0.0)
            sol_mcl = mcl.solve_mcl_henry_oxygenator(
                geom,
                fl,
                flow_mL_min=66.6,
                sweep_flow_mL_min=200.0,
                inlet_po2_mmHg=35.0,
                inlet_pco2_mmHg=40.0,
                sweep_f_o2=0.40,
                sweep_f_co2=0.0,
                constant_sweep=True,
            )
            sol_3a = ap3a.solve_oxygenator_axial_ode(
                geom,
                hb0,
                blood_flow_mL_min=66.6,
                sweep_flow_mL_min=200.0,
                inlet_po2_mmHg=35.0,
                inlet_pco2_mmHg=40.0,
                sweep_f_o2=0.40,
                sweep_f_co2=0.0,
                n_steps=512,
                constant_sweep=True,
                k_override_o2_mL_m2_s_mmHg=sol_mcl["k_tot_o2_mL_m2_s_mmHg"],
                k_override_co2_mL_m2_s_mmHg=sol_mcl["k_tot_co2_mL_m2_s_mmHg"],
            )
            abs_err = abs(sol_mcl["outlet_po2_remixed_mmHg"] - float(sol_3a["outlet_po2_mmHg"]))
            rel_err = abs_err / max(abs(sol_mcl["outlet_po2_remixed_mmHg"]), 1.0)
            self.assertLess(abs_err, 1e-9, f"Hb=0 Henry NTU abs mismatch for {fid}")
            self.assertLess(rel_err, 1e-11, f"Hb=0 Henry NTU rel mismatch for {fid}")

        rig = mcl.MCLRigConfig()
        sim = mcl.simulate_mcl_trajectory(rig, times_s=tuple(2.0 * k for k in range(16)), substeps=2)
        self.assertLess(float(sim["max_volume_conservation_residual_mL"]), 1e-12)

        # Active exchanger flow coupling under f_shunt: reduced fiber velocity lowers Graetz-Sherwood k_tot_o2
        gly = mcl.MCL_FLUID_PROFILES["glycerol_38pct_37c"]
        sol_no_shunt = mcl.solve_mcl_henry_oxygenator(
            geom, gly, flow_mL_min=120.0, sweep_flow_mL_min=300.0,
            inlet_po2_mmHg=35.0, inlet_pco2_mmHg=40.0, f_shunt=0.0,
        )
        sol_shunt = mcl.solve_mcl_henry_oxygenator(
            geom, gly, flow_mL_min=120.0, sweep_flow_mL_min=300.0,
            inlet_po2_mmHg=35.0, inlet_pco2_mmHg=40.0, f_shunt=0.5,
        )
        self.assertLess(sol_shunt["k_tot_o2_mL_m2_s_mmHg"], sol_no_shunt["k_tot_o2_mL_m2_s_mmHg"])

    def test_zero_lag_deadtime_exact_reduction_and_probe_lag_study(self) -> None:
        rig = mcl.MCLRigConfig()
        study = mcl.run_probe_lag_deadtime_study(rig)
        self.assertEqual(study["zero_lag_deadtime_exact_reduction_max_diff"], 0.0)
        rows = study["sweep_rows"]
        self.assertEqual(len(rows), 4)
        for a, b in zip(rows, rows[1:]):
            self.assertGreater(float(b["naive_ekf_mean_nis_per_dof"]), float(a["naive_ekf_mean_nis_per_dof"]))
            self.assertTrue(b["all_cov_psd"])
        for row in rows:
            self.assertLess(
                float(row["lag_compensated_ekf_mean_nis_per_dof"]),
                3.0,
                f"Lag-compensated EKF NIS/dof uncalibrated on {row['case_id']}",
            )
        for row in rows[1:]:
            self.assertLess(
                float(row["lag_compensated_ekf_fluid_rmse_mmHg"]),
                float(row["naive_ekf_fluid_rmse_mmHg"]),
                f"Lag-compensated EKF did not beat naive EKF on {row['case_id']}",
            )
        slow = rows[-1]
        self.assertLess(
            float(slow["lag_compensated_ekf_mean_nis_per_dof"]),
            float(slow["naive_ekf_mean_nis_per_dof"]),
        )

        # ADC quantization & zero-drift determinism check
        times = (0.0, 30.0, 60.0)
        clean = [{"po2_out_mmHg": 100.0, "q_loop_mL_per_s": 1.0} for _ in times]
        meas = mcl.apply_sensor_realism(
            times,
            clean,
            mcl.SensorRealismSpec(
                adc_resolution={"po2_out_mmHg": 0.5},
                zero_drift_per_min={"po2_out_mmHg": 2.0},
            ),
        )
        self.assertEqual(meas[0]["po2_out_mmHg"], 100.0)
        self.assertEqual(meas[1]["po2_out_mmHg"], 101.0)
        self.assertEqual(meas[2]["po2_out_mmHg"], 102.0)

    def test_empirical_sensor_stats_recovers_drift_sigma_and_ar1_rho(self) -> None:
        import math as _math
        import random as _random

        rng = _random.Random(20270102)
        times = [float(2 * k) for k in range(60)]
        rho_true = 0.75
        sig_true = 0.40
        scale = _math.sqrt(1.0 - rho_true * rho_true)
        eps = 0.0
        vals = []
        for t in times:
            eps = rho_true * eps + scale * rng.gauss(0.0, sig_true)
            vals.append(10.0 + 3.0 * (t / 60.0) + eps)
        stats = mcl.estimate_empirical_sensor_stats(times, vals, calibration_sigma=0.40)
        self.assertAlmostEqual(float(stats["drift_per_min"]), 3.0, delta=0.5)
        self.assertTrue(stats["significant_drift"])
        self.assertGreater(float(stats["rho_hat"]), 0.45)
        self.assertAlmostEqual(float(stats["sigma_hat"]), sig_true, delta=0.15)
        self.assertFalse(stats["exceeds_2x_calibration_uncertainty"])


class MCLFaultInjectionAndContinuityTests(unittest.TestCase):
    """Dimensional T29 common-cause/actuator isolation & M15 continuity drills."""

    def test_t29_common_cause_and_actuator_offset_separation(self) -> None:
        study = mcl.run_t29_common_cause_fault_study()
        by_cls = {c["fault_class"]: c for c in study["fault_cases"]}
        self.assertFalse(by_cls["no_fault_control"]["pairwise_only_detected"])
        self.assertFalse(by_cls["no_fault_control"]["t29_augmented_detected"])
        self.assertTrue(by_cls["single_sensor_bias"]["pairwise_only_detected"])
        self.assertTrue(by_cls["single_sensor_bias"]["t29_augmented_detected"])
        self.assertFalse(by_cls["common_cause_sensor_bias"]["pairwise_only_detected"])
        self.assertTrue(by_cls["common_cause_sensor_bias"]["t29_augmented_detected"])
        self.assertEqual(by_cls["common_cause_sensor_bias"]["t29_attribution"], "common_cause_sensor_bias")
        self.assertFalse(by_cls["actuator_offset_fault"]["pairwise_only_detected"])
        self.assertTrue(by_cls["actuator_offset_fault"]["t29_augmented_detected"])
        self.assertEqual(by_cls["actuator_offset_fault"]["t29_attribution"], "actuator_offset")

    def test_m15_continuity_drills_monotone_and_temp_compensated(self) -> None:
        study = mcl.run_m15_continuity_fault_study()
        pf = study["pump_failover"]
        gs = study["gas_supply_interruption"]
        th = study["thermal_excursion"]
        self.assertGreater(pf["hot_standby_min_q_loop_mL_per_s"], pf["no_standby_min_q_loop_mL_per_s"])
        self.assertGreater(pf["hot_standby_final_q_loop_mL_per_s"], pf["no_standby_final_q_loop_mL_per_s"])
        self.assertLess(pf["max_volume_conservation_residual_mL"], 1e-12)
        self.assertGreater(gs["backup_switch_min_po2_in_mmHg"], gs["unmonitored_min_po2_in_mmHg"])
        self.assertGreater(th["uncompensated_false_delta_r_mmHg_s_per_mL"], 3.0)
        self.assertLess(th["temperature_compensated_delta_r_error_mmHg_s_per_mL"], 1e-12)


class MCLBundleAuditAndOptInIngestionTests(unittest.TestCase):
    """End-to-end clean-checkout & opt-in CSV/calibration bundle verification and leak guards."""

    def test_clean_checkout_bundle_deterministic_verified_and_zero_host_path_leaks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out1 = tmp_path / "mcl_clean_1"
            out2 = tmp_path / "mcl_clean_2"
            rec1 = audit_mod.run_benchtop_mcl_audit(REPO_ROOT, out1)
            rec2 = audit_mod.run_benchtop_mcl_audit(REPO_ROOT, out2)

            self.assertEqual(rec1["bundle_kind"], audit_mod.RESULT_KIND)
            self.assertEqual(rec1["outputs"], rec2["outputs"])
            self.assertTrue(rec1["metadata"]["all_verification_gates_passed"])
            self.assertEqual(rec1["metadata"]["scope"], mcl.SCOPE_NON_BIOLOGICAL)
            self.assertIs(rec1["metadata"]["biological_measurements"], False)
            self.assertIs(rec1["metadata"]["clinical_setpoints"], False)
            self.assertIs(rec1["metadata"]["procurement_authorized"], False)
            self.assertIs(rec1["metadata"]["all_prices_null"], True)
            self.assertEqual(rec1["metadata"]["biological_gates_advanced"], 0)

            expected_files = {
                "input_manifest.json",
                "benchtop_mcl_report.json",
                "mcl_discrepancy_summary.csv",
                "mcl_fault_injection_matrix.csv",
                "REPORT.md",
                "reproduction_plan.json",
                "receipt.json",
            }
            self.assertEqual({p.name for p in out1.iterdir()}, expected_files)

            checked = verify_bundle(out1, strict=False)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["scientific_review"], "not_established_by_this_tool")

            # Active host-path leak check with real bytes and real paths on EVERY file
            for fname in sorted(expected_files):
                raw = (out1 / fname).read_bytes()
                assert_no_host_path_leak(self, raw, tmp_path, out1, REPO_ROOT, label=fname)

    def test_opt_in_benchtop_csv_calibration_and_zero_dt_ingestion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            rig = mcl.MCLRigConfig()
            rows = mcl.generate_synthetic_benchtop_csv_rows(
                rig, fouling_scale=1.0, f_shunt=0.0, ar1_rho=0.55, drift_po2_per_min=0.0
            )
            # Duplicate one timestamp (dt == 0.0) to verify zero-dt seam preservation
            rows.insert(5, dict(rows[4]))
            csv_path = tmp_path / "=formula_rig_run.csv"
            cal_path = tmp_path / "cal_record.json"
            rig_path = tmp_path / "rig_cfg.json"
            out_dir = tmp_path / "mcl_opt_in"

            _write_csv(csv_path, rows)
            cal_path.write_text(json.dumps(_sample_calibration(), indent=2), encoding="utf-8")
            rig_path.write_text(
                json.dumps({
                    "schema_version": 1,
                    "scope": mcl.SCOPE_NON_BIOLOGICAL,
                    "rig_id": "opt_in_bench_rig",
                    "fluid_id": "glycerol_38pct_37c",
                    "temperature_c": 37.0,
                    "biological_measurements": False,
                    "clinical_setpoints": False,
                    "procurement_authorized": False,
                    "all_prices_null": True,
                }),
                encoding="utf-8",
            )

            rec = audit_mod.run_benchtop_mcl_audit(
                REPO_ROOT,
                out_dir,
                mcl_csv=csv_path,
                calibration_json=cal_path,
                rig_config_json=rig_path,
            )
            self.assertTrue(rec["metadata"]["opt_in_mcl_csv_supplied"])
            self.assertTrue(rec["metadata"]["opt_in_calibration_json_supplied"])
            self.assertTrue(rec["metadata"]["opt_in_rig_config_json_supplied"])
            self.assertFalse(rec["metadata"]["artifacts_directory_consulted"])

            rep = json.loads((out_dir / "benchtop_mcl_report.json").read_text(encoding="utf-8"))
            oa = rep["opt_in_benchtop_audit"]
            self.assertIsNotNone(oa)
            self.assertEqual(oa["zero_dt_count"], 1)
            self.assertEqual(oa["observability_regime"], "full_combined")
            self.assertTrue(oa["calibration_applied"])
            self.assertTrue(oa["module_3b_ekf"]["all_cov_psd"])
            self.assertEqual(oa["m22_discrepancy_verdict"], "consistent_with_model")

            # Verify CSV formula neutralization on untrusted filename stem starting with '='
            csv_text = (out_dir / "mcl_discrepancy_summary.csv").read_text(encoding="utf-8")
            self.assertIn("'=formula_rig_run", csv_text)

            # Verify zero host-path leakage across ALL files including opt-in paths
            for child in sorted(out_dir.iterdir()):
                assert_no_host_path_leak(
                    self,
                    child.read_bytes(),
                    tmp_path,
                    csv_path,
                    cal_path,
                    rig_path,
                    out_dir,
                    REPO_ROOT,
                    label=child.name,
                )

    def test_adversarial_malformed_csv_symlink_and_guardrail_rejections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            rig = mcl.MCLRigConfig()
            good_rows = mcl.generate_synthetic_benchtop_csv_rows(rig)
            good_csv = tmp_path / "good.csv"
            _write_csv(good_csv, good_rows)

            # 1. Symlinked CSV rejected fail-closed
            sym_csv = tmp_path / "sym.csv"
            os.symlink(good_csv, sym_csv)
            with self.assertRaises(InputError):
                audit_mod.run_benchtop_mcl_audit(REPO_ROOT, tmp_path / "out_sym", mcl_csv=sym_csv)

            # 2. Non-null price in calibration JSON rejected fail-closed
            bad_cal = _sample_calibration()
            bad_cal["channels"]["p_art_mmHg"]["price"] = 450.0  # type: ignore[index]
            bad_cal_path = tmp_path / "bad_cal.json"
            bad_cal_path.write_text(json.dumps(bad_cal), encoding="utf-8")
            with self.assertRaises(InputError):
                audit_mod.run_benchtop_mcl_audit(
                    REPO_ROOT, tmp_path / "out_price", mcl_csv=good_csv, calibration_json=bad_cal_path
                )

            # 3. >512 columns CSV rejected fail-closed
            wide_csv = tmp_path / "wide.csv"
            header = sorted(mcl.MCL_CSV_REQUIRED_COLUMNS) + [f"extra_{i}" for i in range(520)]
            wide_csv.write_text(",".join(header) + "\n" + ",".join(["1.0"] * len(header)) + "\n", encoding="utf-8")
            with self.assertRaises(InputError):
                audit_mod.run_benchtop_mcl_audit(REPO_ROOT, tmp_path / "out_wide", mcl_csv=wide_csv)

            # 4. Decreasing timestamps rejected fail-closed
            bad_t_rows = [dict(r) for r in good_rows]
            bad_t_rows[5]["time_s"] = "1.0"
            bad_t_csv = tmp_path / "bad_time.csv"
            _write_csv(bad_t_csv, bad_t_rows)
            with self.assertRaises(InputError):
                audit_mod.run_benchtop_mcl_audit(REPO_ROOT, tmp_path / "out_time", mcl_csv=bad_t_csv)

            # 5. Embedded NUL byte rejected fail-closed
            nul_csv = tmp_path / "nul.csv"
            nul_csv.write_bytes(good_csv.read_bytes() + b"\x00")
            with self.assertRaises(InputError):
                audit_mod.run_benchtop_mcl_audit(REPO_ROOT, tmp_path / "out_nul", mcl_csv=nul_csv)

            # 6. NaN value rejected fail-closed
            nan_rows = [dict(r) for r in good_rows]
            nan_rows[3]["po2_out_mmHg"] = "nan"
            nan_csv = tmp_path / "nan.csv"
            _write_csv(nan_csv, nan_rows)
            with self.assertRaises(InputError):
                audit_mod.run_benchtop_mcl_audit(REPO_ROOT, tmp_path / "out_nan", mcl_csv=nan_csv)

            # 7. clinical_setpoints=True in rig config rejected fail-closed
            bad_rig = tmp_path / "bad_rig.json"
            bad_rig.write_text(
                json.dumps({
                    "schema_version": 1,
                    "scope": mcl.SCOPE_NON_BIOLOGICAL,
                    "rig_id": "bad",
                    "fluid_id": "water_37c",
                    "biological_measurements": False,
                    "clinical_setpoints": True,
                    "procurement_authorized": False,
                }),
                encoding="utf-8",
            )
            with self.assertRaises(InputError):
                audit_mod.run_benchtop_mcl_audit(REPO_ROOT, tmp_path / "out_rig", rig_config_json=bad_rig)

            # 8. Boolean, null, and non-string fields in rig config rejected fail-closed as InputError
            for tag, override in (
                ("bool_r", {"r_branch1_mmHg_s_per_mL": True}),
                ("null_t", {"temperature_c": None}),
                ("int_fluid", {"fluid_id": 123}),
            ):
                bad_type_rig = tmp_path / f"bad_rig_{tag}.json"
                bad_type_rig.write_text(
                    json.dumps({
                        "schema_version": 1,
                        "scope": mcl.SCOPE_NON_BIOLOGICAL,
                        "rig_id": "bad_type",
                        "fluid_id": "water_37c",
                        "biological_measurements": False,
                        "clinical_setpoints": False,
                        "procurement_authorized": False,
                        **override,
                    }),
                    encoding="utf-8",
                )
                with self.assertRaises(InputError, msg=f"Expected InputError for rig override {tag}"):
                    audit_mod.run_benchtop_mcl_audit(
                        REPO_ROOT, tmp_path / f"out_rig_{tag}", rig_config_json=bad_type_rig
                    )

    def test_opt_in_u_gas_cmd_step_tracks_consistently_without_false_discrepancy(self) -> None:
        rig = mcl.MCLRigConfig()
        times = tuple(2.0 * k for k in range(21))
        u_gas_fn = lambda t: 140.0 if t >= 16.0 else 0.0
        sim = mcl.simulate_mcl_trajectory(
            rig,
            times_s=times,
            u_gas_fn=u_gas_fn,
            sensor_spec=mcl.SensorRealismSpec(noise_sigmas=mcl.MCL_DEFAULT_SENSOR_SIGMAS),
            noise_seed=20270303,
            substeps=2,
        )
        raw_rows: list[dict[str, str]] = []
        for k, t_k in enumerate(times):
            m = sim["measured_rows"][k]
            raw_rows.append({
                "time_s": f"{t_k:.3f}",
                "p_art_mmHg": f"{m['p_art_mmHg']:.6f}",
                "p_ven_mmHg": f"{m['p_ven_mmHg']:.6f}",
                "q_loop_mL_per_s": f"{m['q_loop_mL_per_s']:.6f}",
                "po2_in_mmHg": f"{m['po2_in_mmHg']:.6f}",
                "po2_out_mmHg": f"{m['po2_out_mmHg']:.6f}",
                "pco2_in_mmHg": f"{m['pco2_in_mmHg']:.6f}",
                "pco2_out_mmHg": f"{m['pco2_out_mmHg']:.6f}",
                "temp_c": f"{m['temp_c']:.4f}",
                "q_branch1_mL_per_s": f"{m['q_branch1_mL_per_s']:.6f}",
                "q_eff_mL_per_s": f"{m['q_eff_mL_per_s']:.6f}",
                "po2_eff_mmHg": f"{m['po2_eff_mmHg']:.6f}",
                "u_gas_cmd_mmHg": f"{u_gas_fn(t_k):.3f}",
                "sweep_flow_mL_min": f"{rig.sweep_flow_mL_min:.3f}",
                "phase_tag": "baseline" if k < 8 else "step_test",
            })
        parsed = mcl.parse_mcl_telemetry_rows(raw_rows, label="e5_u_gas_step")
        audited = mcl.audit_mcl_telemetry_run(parsed, rig=rig, run_label="e5_u_gas_step")
        self.assertEqual(audited["m22_discrepancy_verdict"], "consistent_with_model")
        self.assertLess(float(audited["module_3a_residuals"]["henry_po2_out_rmse_mmHg"]), 3.0)
        self.assertTrue(audited["module_3b_ekf"]["all_cov_psd"])


class PhantomSchematicDocAndPureStdlibTests(unittest.TestCase):
    """Phantom schematic rendering, spec-doc parity, and zero-third-party AST enforcement."""

    def test_phantom_schematic_renders_deterministically_and_disaggregates_sensors(self) -> None:
        layout, _ = load_layout(PHANTOM_SCHEMATIC)
        ids = {c["id"] for c in layout["components"]}
        self.assertNotIn("inline_sensors", ids)
        self.assertTrue(audit_mod.REQUIRED_PHANTOM_SENSOR_IDS <= ids)

        conns = {(c["from"], c["to"]) for c in layout["connections"]}
        self.assertIn(("daq_logger", "m22_bench_audit"), conns)
        for ctrl in ("t29_failover_ctrl", "pump_a", "pump_b", "gas_blender"):
            self.assertNotIn(("m22_bench_audit", ctrl), conns)

        svg1 = render_svg(layout)
        self.assertEqual(svg1, render_svg(layout))
        ET.fromstring(svg1)
        html = render_html(layout["title"], svg1)
        for text in (svg1, html):
            self.assertNotIn("http://", text.replace("http://www.w3.org/2000/svg", ""))
            self.assertNotIn("https://", text)
            self.assertNotIn("<script", text)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "phantom_bundle"
            publish_schematic(PHANTOM_SCHEMATIC, out)
            receipt = json.loads((out / "receipt.json").read_text(encoding="utf-8"))
            self.assertFalse(receipt["metadata"]["asserts_biological_capability"])

    def test_spec_doc_matches_fluid_profiles_and_has_no_trailing_whitespace(self) -> None:
        text = SPEC_DOC.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            self.assertEqual(line, line.rstrip(), f"{SPEC_DOC.name}:{lineno} has trailing whitespace")
        for fid, prof in mcl.MCL_FLUID_PROFILES.items():
            self.assertIn(f"`{fid}`", text)
            self.assertIn(f"`{prof.density_kg_m3:.1f}`", text)
            self.assertIn(f"`{prof.viscosity_Pa_s:.6f}`", text)
            self.assertIn(f"`{prof.alpha_o2_mL_dL_mmHg:.5f}`", text)
            self.assertIn(f"`{prof.alpha_co2_mL_dL_mmHg:.5f}`", text)
        for exp_id in ("**E1**", "**E2**", "**E3**", "**E4**", "**E5**", "**E6**"):
            self.assertIn(exp_id, text)

    def test_zero_third_party_imports_pure_stdlib_ast(self) -> None:
        stdlib = set(sys.stdlib_module_names) | {"wombmodels", "tests"}
        for py_path in TRACK_B1_PY_FILES:
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, stdlib, f"Third-party import {top!r} in {py_path.name}")
                elif isinstance(node, ast.ImportFrom):
                    if node.level > 0 or node.module is None:
                        continue
                    top = node.module.split(".")[0]
                    self.assertIn(top, stdlib, f"Third-party from-import {top!r} in {py_path.name}")


if __name__ == "__main__":
    unittest.main()
