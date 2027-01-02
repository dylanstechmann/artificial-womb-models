"""Tests for Module 2C: Early Vascular-Onset & Perfusion-Diffusion-Shear-Starling Benchmark (D29)."""
from __future__ import annotations

import ast
import csv
import hashlib
import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wombmodels.artifacts import InputError, VerificationGateError
from wombmodels.benchmarks import vascular_onset_audit as voa
from wombmodels.physics import reaction_diffusion as rd
from wombmodels.physics import vascular_onset as vo

ROOT = Path(__file__).resolve().parents[2]

try:
    from tests.host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak
except ModuleNotFoundError:
    sys.path.insert(0, str(ROOT / "tests"))
    from host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak


class PureStdlibAndGuardrailContractTests(unittest.TestCase):
    """AST-level zero-third-party verification and carrier/input validation guards."""

    def test_zero_third_party_imports_in_module_2c_and_tests(self):
        stdlib_names = set(sys.stdlib_module_names) | {"__future__"}
        allowed_local = {"wombmodels", "tests", "host_path_helpers"}
        targets = (
            ROOT / "src/wombmodels/physics/vascular_onset.py",
            ROOT / "src/wombmodels/benchmarks/vascular_onset_audit.py",
            Path(__file__).resolve(),
        )
        for path in targets:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(
                            top,
                            stdlib_names | allowed_local,
                            f"Forbidden third-party import {alias.name!r} in {path.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    self.assertIn(
                        top,
                        stdlib_names | allowed_local,
                        f"Forbidden third-party from-import {node.module!r} in {path.name}",
                    )

    def test_carrier_roundtrip_inversion_and_bohr_haldane_signs(self):
        for pid in ("cell_free_linear_medium", "mouse_embryonic_e95_e125", "human_embryonic_early_fetal_hbf"):
            carrier = vo.CARRIER_PROFILES[pid]
            c_o2_in = vo.ALPHA_O2_MM_PER_MMHG * 25.0
            c_co2_in = vo.ALPHA_CO2_MM_PER_MMHG * 42.0
            c_co2_tot, ph, _, _ = vo.carrier_co2_content_mM(c_co2_in, carrier, so2_fraction=0.60, delta_lac_mM=1.5)
            c_o2_tot, so2, _ = vo.carrier_o2_content_mM(c_o2_in, carrier, ph=ph, pco2_mmHg=42.0)
            c_co2_tot, ph, _, _ = vo.carrier_co2_content_mM(c_co2_in, carrier, so2_fraction=so2, delta_lac_mM=1.5)
            inv = vo.invert_carrier_o2_co2(c_o2_tot, c_co2_tot, carrier, delta_lac_mM=1.5)
            self.assertAlmostEqual(inv["po2_mmHg"], 25.0, delta=1e-10)
            self.assertAlmostEqual(inv["pco2_mmHg"], 42.0, delta=1e-10)
            self.assertAlmostEqual(inv["ph"], ph, delta=1e-10)

        # Bohr effect: lower pH reduces sO2 at fixed pO2 (right-shift)
        hum = vo.CARRIER_PROFILES["human_embryonic_early_fetal_hbf"]
        _, so2_acid, _ = vo.carrier_o2_content_mM(vo.ALPHA_O2_MM_PER_MMHG * 20.0, hum, ph=7.20, pco2_mmHg=42.0)
        _, so2_norm, _ = vo.carrier_o2_content_mM(vo.ALPHA_O2_MM_PER_MMHG * 20.0, hum, ph=7.40, pco2_mmHg=42.0)
        self.assertLess(so2_acid, so2_norm)

        # Haldane effect: higher sO2 reduces total CO2 content at fixed pCO2
        co2_deox, _, _, _ = vo.carrier_co2_content_mM(vo.ALPHA_CO2_MM_PER_MMHG * 40.0, hum, so2_fraction=0.35)
        co2_ox, _, _, _ = vo.carrier_co2_content_mM(vo.ALPHA_CO2_MM_PER_MMHG * 40.0, hum, so2_fraction=0.90)
        self.assertGreater(co2_deox, co2_ox)

    def test_fail_closed_input_validation(self):
        with self.assertRaises(InputError):
            vo.solve_radial_krogh_zeroth_order_fvm(
                r_cap_m=50e-6, r_krogh_m=40e-6, c_cap_mM=0.1, d_m2_s=2e-9, q0_mM_s=0.02
            )
        with self.assertRaises(InputError):
            vo.solve_renkin_crone_linear_axial(
                r_cap_m=5e-6, length_m=100e-6, flow_m3_s=0.0, k_wall_m_s=1e-4, c_inlet_mM=0.1
            )
        with self.assertRaises(InputError):
            vo.solve_renkin_crone_linear_axial(
                r_cap_m=5e-6, length_m=100e-6, flow_m3_s=1e-12, k_wall_m_s=1e-4, c_inlet_mM=float("nan")
            )
        with self.assertRaises(InputError):
            vo.evaluate_murray_tree(root_radius_m=50e-6, n_generations=True, root_flow_m3_s=1e-10)  # type: ignore[arg-type]
        with self.assertRaises(InputError):
            vo.evaluate_murray_tree(
                root_radius_m=50e-6, n_generations=4, driving_pressure_mmHg=5.0, root_flow_m3_s=1e-10
            )
        with self.assertRaises(InputError):
            vo.capillary_hydrostatic_pressure_mmHg(5.0, 10.0, alpha_post_capillary=0.25)
        with self.assertRaises(InputError):
            vo.StarlingParameters(
                lp_s_mL_per_min_mmHg=0.01,
                sigma_reflection=1.2,
                pi_c_mmHg=6.0,
                pi_i_mmHg=1.5,
                p_i0_mmHg=0.0,
                k_lymph_mL_per_min_mmHg=0.005,
                j_lymph_max_mL_per_min=0.02,
                interstitial_compliance_mL_per_mmHg=0.5,
            )


class VascularOnsetPhysicsGateTests(unittest.TestCase):
    """Independent unit tests for all 6 mathematical physics gates in vascular_onset.py."""

    def test_gate1_exact_logarithmic_mean_krogh_reduction_across_grid_sizes(self):
        for n_cells in (8, 24, 48):
            res = vo.solve_radial_krogh_zeroth_order_fvm(
                r_cap_m=5e-6,
                r_krogh_m=60e-6,
                c_cap_mM=0.10,
                d_m2_s=rd.DEFAULT_D_O2_M2_S,
                q0_mM_s=0.025,
                n_cells=n_cells,
            )
            self.assertLess(float(res["max_abs_error_mM"]), 1e-12)
            self.assertLess(float(res["uptake_rel_error"]), 1e-12)

    def test_gate2_renkin_crone_fourth_order_convergence(self):
        errs = [
            float(
                vo.solve_renkin_crone_linear_axial(
                    r_cap_m=5e-6,
                    length_m=400e-6,
                    flow_m3_s=4.0e-12,
                    k_wall_m_s=2.0e-4,
                    c_inlet_mM=0.10,
                    c_sink_mM=0.01,
                    n_axial=na,
                )["abs_error_mM"]
            )
            for na in (16, 32, 64, 128)
        ]
        ratio_1 = errs[0] / errs[1]
        ratio_2 = errs[1] / errs[2]
        self.assertGreaterEqual(ratio_1, 15.5)
        self.assertLessEqual(ratio_1, 16.5)
        self.assertGreaterEqual(ratio_2, 15.5)
        self.assertLessEqual(ratio_2, 16.5)
        self.assertLess(errs[-1], 1e-11)

    def test_gate3_murray_stationarity_cube_law_and_perturbed_shear_spread(self):
        r_opt = vo.murray_optimal_radius_m(1.5e-9, 2.8e-3, 400.0)
        p_opt = vo.murray_power_W(r_opt, 1.5e-9, 4e-3, 2.8e-3, 400.0)
        self.assertLess(abs(p_opt["dp_dr_W_per_m"]) * r_opt / p_opt["p_total_W"], 1e-12)
        self.assertGreater(p_opt["d2p_dr2_W_per_m2"], 0.0)

        # Exact Murray m = 3 gives 0.0 shear spread across generations; m = 2.5 breaks invariance
        t_exact = vo.evaluate_murray_tree(
            root_radius_m=r_opt, n_generations=6, murray_exponent=3.0, root_flow_m3_s=1.5e-9
        )
        t_pert = vo.evaluate_murray_tree(
            root_radius_m=r_opt, n_generations=6, murray_exponent=2.5, root_flow_m3_s=1.5e-9
        )
        self.assertLess(float(t_exact["shear_rel_spread_across_generations"]), 1e-12)
        self.assertGreater(float(t_pert["shear_rel_spread_across_generations"]), 0.5)

    def test_gate4_axial_depletion_cliff_and_carbon_conservation_under_95pct_hyperoxia(self):
        kin = rd.kinetics_with_beta_buf(rd.METABOLIC_DEMAND_PRESETS["nominal"], 0.5)
        bath_95 = rd.gas_phase_to_bath(f_o2=0.95, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=44.4)
        high_q = vo.solve_axial_radial_krogh(
            r_cap_m=5e-6,
            r_krogh_m=50e-6,
            length_m=300e-6,
            flow_m3_s=5.0e-12 / 60.0,
            carrier=vo.CARRIER_PROFILES["mouse_embryonic_e95_e125"],
            inlet_po2_mmHg=bath_95.po2_mmHg,
            inlet_pco2_mmHg=bath_95.pco2_mmHg,
            inlet_glc_mM=44.4,
            inlet_lac_mM=0.0,
            kinetics=kin,
            n_axial=12,
            n_radial=12,
        )
        low_q = vo.solve_axial_radial_krogh(
            r_cap_m=5e-6,
            r_krogh_m=50e-6,
            length_m=300e-6,
            flow_m3_s=0.4e-12 / 60.0,
            carrier=vo.CARRIER_PROFILES["mouse_embryonic_e95_e125"],
            inlet_po2_mmHg=bath_95.po2_mmHg,
            inlet_pco2_mmHg=bath_95.pco2_mmHg,
            inlet_glc_mM=44.4,
            inlet_lac_mM=0.0,
            kinetics=kin,
            n_axial=12,
            n_radial=12,
        )
        self.assertEqual(high_q["transport_regime"], "diffusion_limited")
        self.assertEqual(low_q["transport_regime"], "flow_limited_axial_depletion")
        self.assertEqual(float(high_q["hypoxic_volume_fraction"]), 0.0)
        self.assertGreater(float(low_q["hypoxic_volume_fraction"]), 0.10)
        self.assertLess(float(low_q["min_tissue_ph"]), 7.0)
        for sol in (high_q, low_q):
            self.assertLess(float(sol["max_species_mass_balance_rel_residual"]), 1e-12)
            self.assertLess(float(sol["global_carbon_rel_residual"]), 1e-12)

        # Closed-capillary beta_buf invariance of luminal inorganic carbon (no phantom CO2 double-counting)
        hum = vo.CARRIER_PROFILES["human_embryonic_early_fetal_hbf"]
        sol_b0 = vo.solve_axial_radial_krogh(
            r_cap_m=5e-6,
            r_krogh_m=50e-6,
            length_m=300e-6,
            flow_m3_s=3.0e-12 / 60.0,
            carrier=hum,
            inlet_po2_mmHg=60.0,
            inlet_pco2_mmHg=38.0,
            inlet_glc_mM=5.5,
            inlet_lac_mM=1.0,
            kinetics=rd.kinetics_with_beta_buf(rd.METABOLIC_DEMAND_PRESETS["nominal"], 0.0),
            n_axial=12,
            n_radial=14,
        )
        sol_b05 = vo.solve_axial_radial_krogh(
            r_cap_m=5e-6,
            r_krogh_m=50e-6,
            length_m=300e-6,
            flow_m3_s=3.0e-12 / 60.0,
            carrier=hum,
            inlet_po2_mmHg=60.0,
            inlet_pco2_mmHg=38.0,
            inlet_glc_mM=5.5,
            inlet_lac_mM=1.0,
            kinetics=rd.kinetics_with_beta_buf(rd.METABOLIC_DEMAND_PRESETS["nominal"], 0.5),
            n_axial=12,
            n_radial=14,
        )
        # Luminal venous pCO2 and pH match closely (zero phantom inorganic carbon); local radial min_tissue_ph drops with beta_buf=0.5
        self.assertAlmostEqual(float(sol_b0["venous_pco2_mmHg"]), float(sol_b05["venous_pco2_mmHg"]), delta=1e-9)
        self.assertAlmostEqual(float(sol_b0["venous_ph"]), float(sol_b05["venous_ph"]), delta=1e-9)
        self.assertLess(float(sol_b05["min_tissue_ph"]), float(sol_b0["min_tissue_ph"]))
        self.assertLess(float(sol_b0["global_carbon_rel_residual"]), 1e-12)
        self.assertLess(float(sol_b05["global_carbon_rel_residual"]), 1e-12)

    def test_gate5_starling_filtration_and_r_pre_r_post_partition(self):
        pc_alpha = vo.capillary_hydrostatic_pressure_mmHg(12.0, 4.0, alpha_post_capillary=0.25)
        pc_res = vo.capillary_hydrostatic_pressure_mmHg(12.0, 4.0, r_pre=3.0, r_post=1.0)
        self.assertAlmostEqual(pc_alpha, 6.0, places=12)
        self.assertAlmostEqual(pc_alpha, pc_res, places=12)

        # Verify threshold consistency: edema starts strictly above p_capillary_edema_threshold_mmHg
        params = vo.StarlingParameters(
            lp_s_mL_per_min_mmHg=0.015,
            sigma_reflection=0.80,
            pi_c_mmHg=6.0,
            pi_i_mmHg=1.5,
            p_i0_mmHg=0.0,
            k_lymph_mL_per_min_mmHg=0.008,
            j_lymph_max_mL_per_min=0.020,
            interstitial_compliance_mL_per_mmHg=0.50,
            alpha_post_capillary=0.25,
        )
        below = vo.evaluate_starling_filtration(p_arterial_mmHg=5.0, p_venous_mmHg=2.0, params=params)
        above = vo.evaluate_starling_filtration(p_arterial_mmHg=10.0, p_venous_mmHg=4.0, params=params)
        self.assertFalse(bool(below["edema_active"]))
        self.assertEqual(float(below["net_edema_accumulation_mL_per_min"]), 0.0)
        self.assertTrue(bool(above["edema_active"]))
        self.assertGreater(float(above["net_edema_accumulation_mL_per_min"]), 0.0)

        # Transient unsaturated exact analytical match for BOTH filtration (drive0 > 0) and reabsorption (drive0 < 0)
        unsat = vo.StarlingParameters(
            lp_s_mL_per_min_mmHg=0.010,
            sigma_reflection=0.80,
            pi_c_mmHg=6.0,
            pi_i_mmHg=1.5,
            p_i0_mmHg=0.0,
            k_lymph_mL_per_min_mmHg=0.005,
            j_lymph_max_mL_per_min=10.0,
            interstitial_compliance_mL_per_mmHg=0.50,
            alpha_post_capillary=0.25,
        )
        tr_filt = vo.solve_starling_interstitial_transient(
            p_arterial_mmHg=10.0, p_venous_mmHg=6.0, params=unsat, duration_min=15.0, n_steps=100
        )
        tr_reabs = vo.solve_starling_interstitial_transient(
            p_arterial_mmHg=6.0, p_venous_mmHg=1.0, params=unsat, duration_min=15.0, n_steps=100
        )
        self.assertGreater(float(tr_filt["delta_v_interstitial_rk4_mL"]), 0.0)
        self.assertLess(float(tr_reabs["delta_v_interstitial_rk4_mL"]), 0.0)
        self.assertLess(float(tr_filt["abs_error_vs_unsaturated_exact_mL"]), 1e-11)
        self.assertLess(float(tr_reabs["abs_error_vs_unsaturated_exact_mL"]), 1e-11)

    def test_all_six_pinned_gates_pass_together(self):
        suite = vo.run_vascular_onset_verification_suite(
            guardrail_flags={
                "biological_gates_advanced": 0,
                "biological_validation_claim": False,
                "clinical_setpoints": False,
                "procurement_authorized": False,
                "protocol_instruction": False,
                "cross_species_pooling": False,
                "all_prices_null": True,
                "simulation_only": True,
            }
        )
        self.assertTrue(suite["all_passed"], f"Failed checks: {suite['failed_checks']}")
        self.assertEqual(tuple(suite["check_ids"]), vo.VASCULAR_ONSET_CHECK_IDS)
        self.assertEqual(len(suite["checks"]), 6)


class VascularOnsetBenchmarkBundleTests(unittest.TestCase):
    """End-to-end deterministic bundle publication, integrity, species separation & host-path checks."""

    def test_deterministic_bundle_publication_receipt_integrity_and_no_host_path_leak(self):
        expected_outputs = {
            "input_manifest.json",
            "vascular_onset_report.json",
            "vascular_onset_regimes.csv",
            "murray_shear_starling_sweep.csv",
            "REPORT.md",
            "reproduction_plan.json",
        }
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out1 = td_path / "run1"
            out2 = td_path / "run2"
            r1 = voa.run_vascular_onset_benchmark(ROOT, out1)
            r2 = voa.run_vascular_onset_benchmark(ROOT, out2)

            self.assertEqual(r1["bundle_kind"], voa.RESULT_KIND)
            self.assertEqual(set(r1["outputs"].keys()), expected_outputs)
            self.assertEqual(r1, r2)

            # Verify exact byte determinism, SHA-256 receipt integrity, no trailing whitespace, & zero host-path leaks
            for fname in sorted(expected_outputs | {"receipt.json"}):
                raw1 = (out1 / fname).read_bytes()
                raw2 = (out2 / fname).read_bytes()
                self.assertEqual(raw1, raw2, f"Non-deterministic bytes in {fname}")
                _assert_no_host_path_leak(self, raw1, ROOT, out1, td_path, label=fname)
                if fname != "receipt.json":
                    meta = r1["outputs"][fname]
                    self.assertEqual(meta["sha256"], hashlib.sha256(raw1).hexdigest())
                    self.assertEqual(meta["size_bytes"], len(raw1))
                if fname.endswith((".md", ".csv")):
                    for lineno, line in enumerate(raw1.decode("utf-8").splitlines(), start=1):
                        self.assertEqual(line, line.rstrip(" \t"), f"Trailing whitespace in {fname}:{lineno}")

            # Verify input_sha256 matches input_manifest.json
            manifest_raw = (out1 / "input_manifest.json").read_bytes()
            self.assertEqual(r1["input_sha256"], hashlib.sha256(manifest_raw).hexdigest())

            # Verify reproduction_plan.json carries accurate dimensional contract (never dimensionless fallback)
            plan_text = (out1 / "reproduction_plan.json").read_text(encoding="utf-8")
            plan = json.loads(plan_text)
            self.assertEqual(plan["inputs"], ["input_manifest.json"])
            self.assertEqual(set(plan["expected_outputs"]), expected_outputs | {"receipt.json"})
            self.assertNotIn("dimensionless", plan_text.lower())
            self.assertNotIn("no recorded command template", plan_text.lower())

            # Negative test: prove _assert_no_host_path_leak actively catches an injected host path
            leaked_payload = json.dumps({"debug_path": str(ROOT)}).encode("utf-8")
            with self.assertRaises(AssertionError):
                _assert_no_host_path_leak(self, leaked_payload, ROOT, label="negative_probe")

            # Verify report schema, guardrails, tracked anchors, species separation, and CSV integrity
            rep = json.loads((out1 / "vascular_onset_report.json").read_text(encoding="utf-8"))
            self.assertTrue(rep["all_verification_gates_passed"])
            self.assertTrue(rep["regimes_conservation_closed_within_1e12"])
            self.assertEqual(rep["biological_gates_advanced"], 0)
            self.assertIs(rep["biological_validation_claim"], False)
            self.assertIs(rep["clinical_setpoints"], False)
            self.assertIs(rep["procurement_authorized"], False)
            self.assertIs(rep["protocol_instruction"], False)
            self.assertIs(rep["cross_species_pooling"], False)
            self.assertIs(rep["all_prices_null"], True)
            self.assertIs(rep["simulation_only"], True)
            self.assertIs(rep["artifacts_directory_consulted"], False)

            # Verify tracked anchor counts and values
            anchors = rep["tracked_anchors"]
            self.assertEqual(anchors["mus_musculus_aguilera_2021"]["total_cells"], 216)
            self.assertEqual(anchors["mus_musculus_aguilera_2021"]["n_groups"], 8)
            self.assertEqual(anchors["mus_musculus_lokshtanov_2026_preprint_summary"]["source_tier"], "unreviewed_preprint")
            self.assertEqual(anchors["homo_sapiens_assali_1960"]["n_subjects"], 8)
            self.assertAlmostEqual(anchors["homo_sapiens_assali_1960"]["early_14_16wk_o2_uptake_min_mL_min"], 0.3, places=6)
            self.assertAlmostEqual(anchors["homo_sapiens_assali_1960"]["early_14_16wk_o2_uptake_max_mL_min"], 0.7, places=6)
            self.assertEqual(anchors["homo_sapiens_machrafi_2026_inventory"]["analyzed_pregnancies_n"], 88)
            self.assertAlmostEqual(anchors["homo_sapiens_machrafi_2026_inventory"]["umbilical_vein_d_pl_mm"], 1.30, places=6)

            # Strict species separation in regime lists & CSVs
            mouse_regs = rep["perfusion_diffusion_regimes"]["mouse_mus_musculus_regimes"]
            human_regs = rep["perfusion_diffusion_regimes"]["human_homo_sapiens_regimes"]
            self.assertTrue(mouse_regs and all(r["species"] == "Mus musculus" for r in mouse_regs))
            self.assertTrue(human_regs and all(r["species"] == "Homo sapiens" for r in human_regs))
            lok_regs = [r for r in mouse_regs if "lokshtanov" in r["regime_id"]]
            self.assertEqual(len(lok_regs), 2)
            self.assertTrue(all(r["source_tier"] == "unreviewed_preprint" for r in lok_regs))

            # Verify human Murray terminal-villus trees match Erlich 2019 published R/mu band
            trees = rep["murray_shear_and_starling"]["erlich_comparable_murray_trees"]
            self.assertTrue(any(t["within_erlich_2019_published_band"] for t in trees))

            # Verify non-cannulability wall: early embryonic stages require >> 1x cardiac head for rigid cannulation
            wall_rows = rep["murray_shear_and_starling"]["cannulation_vs_microfluidic_wall"]
            early_wk5 = next(w for w in wall_rows if w["case_id"] == "human_wk5_cs14_chorionic_wall")
            self.assertGreater(float(early_wk5["cannula_dp_over_cardiac_head"]), 10.0)
            self.assertFalse(bool(early_wk5["cannula_feasible_under_cardiac_head"]))
            wk12_14 = next(w for w in wall_rows if w["case_id"] == "human_wk12_14_machrafi_umbilical")
            self.assertTrue(bool(wk12_14["cannula_feasible_under_cardiac_head"]))

            # Verify CSV headers & row counts match columns
            reg_rows = list(csv.DictReader(io.StringIO((out1 / "vascular_onset_regimes.csv").read_text(encoding="utf-8"))))
            self.assertEqual(tuple(reg_rows[0].keys()), voa.REGIME_CSV_COLUMNS)
            self.assertEqual(len(reg_rows), len(mouse_regs) + len(human_regs))

            sw_rows = list(
                csv.DictReader(io.StringIO((out1 / "murray_shear_starling_sweep.csv").read_text(encoding="utf-8")))
            )
            self.assertEqual(tuple(sw_rows[0].keys()), voa.MURRAY_STARLING_CSV_COLUMNS)
            self.assertGreaterEqual(len(sw_rows), 15)

            # Existing destination rejected fail-closed
            with self.assertRaises(InputError):
                voa.run_vascular_onset_benchmark(ROOT, out1)

    def test_verification_gate_failure_publishes_diagnostic_bundle_and_raises(self):
        fake_failed_suite = {
            "all_passed": False,
            "failed_checks": ["renkin_crone_axial_rk4_fourth_order"],
            "check_ids": list(vo.VASCULAR_ONSET_CHECK_IDS),
            "checks": [
                {
                    "check_id": cid,
                    "passed": cid != "renkin_crone_axial_rk4_fourth_order",
                    "threshold": "mocked_gate_failure",
                }
                for cid in vo.VASCULAR_ONSET_CHECK_IDS
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "diag_bundle"
            with mock.patch.object(vo, "run_vascular_onset_verification_suite", return_value=fake_failed_suite):
                with self.assertRaises(VerificationGateError):
                    voa.run_vascular_onset_benchmark(ROOT, out)
            # Diagnostic bundle was still published atomically with receipt.json
            self.assertTrue((out / "receipt.json").is_file())
            rep = json.loads((out / "vascular_onset_report.json").read_text(encoding="utf-8"))
            self.assertFalse(rep["all_verification_gates_passed"])

    def test_missing_tracked_inputs_rejected_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            empty_root = Path(td) / "empty_repo"
            empty_root.mkdir()
            with self.assertRaises(InputError):
                voa.run_vascular_onset_benchmark(empty_root, Path(td) / "out")


if __name__ == "__main__":
    unittest.main()
