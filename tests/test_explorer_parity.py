"""Cross-language Python<->JS float64 parity, determinism, and guardrail tests for the Live Explorer.

Pure Python stdlib (plus Node.js subprocess when available) verifying:
1. 1:1 float64 numerical parity (< 1e-10) between src/wombmodels/ and docs/explorer/js/solvers/*.js
   across reaction-diffusion, niche mechanics, 13C metabolic partitioning, and AP oxygenator/hydraulics.
2. Deterministic regeneration of docs/explorer/data/explorer_data.json via scripts/build_explorer_data.py --check.
3. Strict non-clinical / non-pooling / zero-host-path guardrails and 105/105 roadmap SHA-256 pin integrity.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from wombmodels.engineering import ap_oxygenator_hydraulics as ap3a
from wombmodels.physics import (
    metabolic_partitioning as mp,
    niche_mechanics as nm,
    reaction_diffusion as rd,
)

EXPLORER_DATA_PATH = ROOT / "docs" / "explorer" / "data" / "explorer_data.json"
BUILD_SCRIPT = ROOT / "scripts" / "build_explorer_data.py"
PARITY_SCRIPT = ROOT / "scripts" / "verify_explorer_parity.mjs"


def _build_golden_vectors() -> dict:
    # 1. Reaction-diffusion cases
    rd_cases = []
    rd_specs = [
        (
            "mouse_5mbar_sphere_300um",
            "gas",
            {"f_o2": 0.21, "f_co2": 0.05, "gauge_pressure_mbar": 5.0, "c_glc_mM": 22.2, "c_lac_mM": 0.0},
            "nominal",
            0.0,
            2,
            0.0,
            300e-6,
            36,
            "dirichlet",
            None,
            True,
        ),
        (
            "mouse_6p5psi_acidosis_sphere_350um",
            "gas",
            {"f_o2": 0.21, "f_co2": 0.05, "gauge_pressure_mbar": 6.5 * rd.PSI_TO_MBAR, "c_glc_mM": 22.2, "c_lac_mM": 0.0},
            "nominal",
            0.5,
            2,
            0.0,
            350e-6,
            36,
            "dirichlet",
            None,
            True,
        ),
        (
            "human_jauniaux_slab_100um",
            "direct",
            {"po2_mmHg": 17.9, "pco2_mmHg": 38.0, "c_glc_mM": 5.5, "c_lac_mM": 1.0},
            "high",
            0.5,
            0,
            0.0,
            100e-6,
            32,
            "dirichlet",
            None,
            True,
        ),
        (
            "krogh_annular_robin_60um",
            "direct",
            {"po2_mmHg": 30.0, "pco2_mmHg": 38.0, "c_glc_mM": 5.5, "c_lac_mM": 1.0},
            "nominal",
            0.0,
            1,
            5e-6,
            60e-6,
            32,
            "robin",
            5e-5,
            False,
        ),
    ]
    for cid, bmode, bargs, dpre, bbuf, geom, rin, rout, ncells, bct, km, do_crit in rd_specs:
        bath = rd.direct_po2_bath(**bargs) if bmode == "direct" else rd.gas_phase_to_bath(**bargs)
        kin = rd.kinetics_with_beta_buf(rd.METABOLIC_DEMAND_PRESETS[dpre], bbuf)
        sol = rd.solve_steady_state(
            r_outer_m=rout,
            bath=bath,
            kinetics=kin,
            geometry=geom,
            r_inner_m=rin,
            n_cells=ncells,
            bc_type=bct,
            k_mass_m_s=km,
        )
        expected = {
            "ph_bath": bath.ph_bath,
            "c_o2_mM": sol["c_o2_mM"],
            "c_glc_mM": sol["c_glc_mM"],
            "c_lac_mM": sol["c_lac_mM"],
            "c_co2_mM": sol["c_co2_mM"],
            "ph": sol["ph"],
            "carbon_rel_residual": sol["carbon_conservation"]["total_surface_rel_residual"],
        }
        if do_crit:
            kin0 = rd.kinetics_with_beta_buf(rd.METABOLIC_DEMAND_PRESETS[dpre], 0.0)
            expected["critical_radii"] = rd.find_critical_radii_four_thresholds(
                bath=bath,
                kinetics_beta0=kin0,
                geometry=geom,
                r_inner_m=rin,
                n_cells=24,
                tol_rel=1e-3,
            )
        rd_cases.append({
            "id": cid,
            "bath_mode": bmode,
            "bath_args": bargs,
            "demand_preset": dpre,
            "beta_buf": bbuf,
            "geometry": geom,
            "r_inner_m": rin,
            "r_outer_m": rout,
            "n_cells": ncells,
            "bc_type": bct,
            "k_mass_m_s": km,
            "expected": expected,
        })

    # 2. Niche mechanics cases (covering both xi < 0.05 short-time Poisson & xi >= 0.05 modal!)
    times_niche = [0.0, 0.25, 1.0, 2.5, 5.0, 10.0, 20.0, 40.0, 100.0, 400.0]
    sls_cfg = {"g_inf": 0.22, "tau_s": 18.5}
    prony_cfg = {"g_inf": 0.15, "w1": 0.42, "tau1_s": 12.0, "tau2_s": 240.0}
    kww_cfg = {"g_inf": 0.18, "tau_s": 42.0, "beta": 0.55}
    poro_cfg = {"g_inf": 0.20, "tau_poro_s": 250.0}
    poro_curve = nm.poroelastic_relaxation(times_niche, poro_cfg["g_inf"], poro_cfg["tau_poro_s"])
    fit_sls = nm.fit_sls_to_curve(times_niche, poro_curve)
    niche_cases = [{
        "id": "multi_kernel_and_4s_ramp",
        "times": times_niche,
        "t_ramp_s": 4.0,
        "sls": sls_cfg,
        "prony2": prony_cfg,
        "kww": kww_cfg,
        "poro": poro_cfg,
        "expected": {
            "sls": nm.sls_relaxation(times_niche, sls_cfg["g_inf"], sls_cfg["tau_s"]),
            "prony2": nm.prony2_relaxation(
                times_niche, prony_cfg["g_inf"], prony_cfg["w1"], prony_cfg["tau1_s"], prony_cfg["tau2_s"]
            ),
            "kww": nm.kww_relaxation(times_niche, kww_cfg["g_inf"], kww_cfg["tau_s"], kww_cfg["beta"]),
            "poroelastic": poro_curve,
            "ramp_prony2": nm.boltzmann_ramp_hold_analytic_prony(
                times_niche,
                4.0,
                prony_cfg["g_inf"],
                (prony_cfg["w1"], 1.0 - prony_cfg["g_inf"] - prony_cfg["w1"]),
                (prony_cfg["tau1_s"], prony_cfg["tau2_s"]),
            ),
            "ramp_poro": nm.boltzmann_ramp_hold_numerical(
                lambda u: nm.poroelastic_relaxation([u], poro_cfg["g_inf"], poro_cfg["tau_poro_s"])[0],
                times_niche,
                4.0,
                n_subintervals=64,
                endpoint_power=2,
            ),
            "fit_sls_tau": fit_sls["tau_s"],
            "fit_sls_g_inf": fit_sls["g_inf"],
        },
    }]

    # 3. Metabolic partitioning cases
    tca_cases = []
    for cid, pyr, ratios_d, co2f, scram, kin_p in [
        (
            "balanced_midgestation",
            [0.40, 0.05, 0.05, 0.50],
            {"alpha_pdh": 0.65, "phi_pc": 0.15, "phi_unlab_oaa": 0.10, "phi_gln": 0.25, "phi_post_akg": 0.15},
            0.05,
            0.5,
            {"e_inf": 0.55, "k_b": 0.06, "k_bp": 0.045, "gamma_bp": 0.90, "k_pe": 0.035, "gamma_pe": 0.85},
        ),
        (
            "coincident_rates_and_high_pc",
            [0.30, 0.08, 0.07, 0.55],
            {"alpha_pdh": 0.55, "phi_pc": 0.35, "phi_unlab_oaa": 0.05, "phi_gln": 0.12, "phi_post_akg": 0.22},
            0.0,
            0.25,
            {"e_inf": 0.60, "k_b": 0.05, "k_bp": 0.05, "gamma_bp": 0.85, "k_pe": 0.05, "gamma_pe": 0.80},
        ),
    ]:
        r_obj = mp.TcaFluxRatios(**ratios_d)
        sol = mp.solve_tca_steady_state(pyr, r_obj, co2_labeled_frac=co2f, pc_oaa_scrambling=scram)
        spec_full = mp.compute_tca_jacobian_and_spectrum(
            pyr, r_obj, ("citrate", "glutamate", "succinate", "malate"), co2_labeled_frac=co2f, pc_oaa_scrambling=scram
        )
        spec_red = mp.compute_tca_jacobian_and_spectrum(
            pyr, r_obj, ("citrate", "malate"), co2_labeled_frac=co2f, pc_oaa_scrambling=scram
        )
        glc_mid = [0.42, 0.01, 0.01, 0.01, 0.01, 0.02, 0.52]
        g6p_mid = [0.48, 0.01, 0.02, 0.03, 0.07, 0.03, 0.36]
        g6p_dec = mp.decompose_g6p_shuffling(glc_mid, g6p_mid)
        t_kin = [0.0, 5.0, 15.0, 30.0, 60.0, 120.0]
        kin_out = mp.eval_three_compartment_transfer(t_kin, **kin_p)
        tca_cases.append({
            "id": cid,
            "pyruvate_mid": pyr,
            "ratios": ratios_d,
            "co2_labeled_frac": co2f,
            "pc_oaa_scrambling": scram,
            "g6p": {"glucose_mid": glc_mid, "g6p_mid": g6p_mid},
            "kinetic": {"times_min": t_kin, "params": kin_p},
            "expected": {
                "mids": {k: list(v) for k, v in sol["mids"].items()},
                "rank_full": spec_full["effective_rank"],
                "rank_red": spec_red["effective_rank"],
                "eig_full": spec_full["jtj_eigenvalues"],
                "g6p": {"f_hk": g6p_dec["f_hk"], "f_shuf": g6p_dec["f_shuf"], "f_glycog": g6p_dec["f_glycog"]},
                "kinetic": kin_out,
            },
        })

    # 4. AP Oxygenator & Hydraulics (all 3 strictly separated species profiles!)
    ap_cases = []
    ap_specs = [
        (
            "human_fetal_hbf_24wk_pdms",
            "human_fetal_hbf",
            22.0,
            7.32,
            49.0,
            {
                "name": "pdms_24wk",
                "membrane_kind": "microfluidic_pdms",
                "exchange_area_m2": 0.10,
                "priming_volume_mL": 8.0,
                "hydraulic_diameter_m": 240e-6,
                "blood_path_length_m": 50e-3,
                "membrane_thickness_m": 40e-6,
                "membrane_permeability_o2_barrer": 309.5,
                "membrane_permeability_co2_barrer": 1700.0,
                "pressure_tortuosity_factor": 1.2,
            },
            {"blood_flow_mL_min": 66.6, "sweep_flow_mL_min": 133.2, "inlet_po2_mmHg": 19.0, "inlet_pco2_mmHg": 51.0, "n_steps": 60},
            {"blood_flow_mL_min": 66.6, "arterial_cannula_id_mm": 1.0, "arterial_cannula_length_mm": 35.0, "venous_cannula_id_mm": 1.4, "venous_cannula_length_mm": 35.0},
        ),
        (
            "adult_porcine_iso7199_pmp",
            "adult_porcine_iso7199",
            46.7,
            7.38,
            45.0,
            {
                "name": "pmp_porcine",
                "membrane_kind": "hollow_fiber_pmp",
                "exchange_area_m2": 0.13,
                "priming_volume_mL": 10.45,
                "hydraulic_diameter_m": 260e-6,
                "blood_path_length_m": 32e-3,
                "membrane_thickness_m": 50e-6,
                "membrane_permeability_o2_barrer": 120.0,
                "membrane_permeability_co2_barrer": 520.0,
                "pressure_tortuosity_factor": 1.8,
            },
            {"blood_flow_mL_min": 70.0, "sweep_flow_mL_min": 140.0, "inlet_po2_mmHg": 46.7, "inlet_pco2_mmHg": 45.0, "n_steps": 60},
            {"blood_flow_mL_min": 70.0, "arterial_cannula_id_mm": 1.4, "arterial_cannula_length_mm": 40.0, "venous_cannula_id_mm": 2.0, "venous_cannula_length_mm": 40.0},
        ),
        (
            "adult_bovine_invitro_high_flow",
            "adult_bovine_invitro",
            35.0,
            7.40,
            42.0,
            {
                "name": "pmp_bovine",
                "membrane_kind": "hollow_fiber_pmp",
                "exchange_area_m2": 0.18,
                "priming_volume_mL": 15.5,
                "hydraulic_diameter_m": 300e-6,
                "blood_path_length_m": 38e-3,
                "membrane_thickness_m": 50e-6,
                "membrane_permeability_o2_barrer": 120.0,
                "membrane_permeability_co2_barrer": 520.0,
                "pressure_tortuosity_factor": 1.8,
            },
            {"blood_flow_mL_min": 110.4, "sweep_flow_mL_min": 220.8, "inlet_po2_mmHg": 35.0, "inlet_pco2_mmHg": 42.0, "n_steps": 60},
            {"blood_flow_mL_min": 110.4, "arterial_cannula_id_mm": 0.85, "arterial_cannula_length_mm": 40.0, "venous_cannula_id_mm": 1.4, "venous_cannula_length_mm": 40.0},
        ),
    ]
    for cid, pid, po2, ph, pco2, geom_d, ax_args, hyd_args in ap_specs:
        prof = ap3a.BLOOD_PROFILES[pid]
        geom_obj = ap3a.OxygenatorGeometry(**geom_d)
        o2 = ap3a.blood_o2_content_mL_dL(po2, prof, ph=ph, pco2_mmHg=pco2)
        co2 = ap3a.blood_co2_content_mL_dL(pco2, prof, so2_fraction=o2["so2_fraction"])
        inv = ap3a.invert_coupled_blood_gases(o2["total_mL_dL"], co2["total_mL_dL"], prof)
        axial = ap3a.solve_oxygenator_axial_ode(geom_obj, prof, **ax_args)
        hyd = ap3a.circuit_hydraulics_va_vs_vaa(**hyd_args, oxygenator=geom_obj, viscosity_Pa_s=prof.viscosity_Pa_s)
        exposures = [(s["wall_shear_Pa"], s["residence_time_s"]) for s in hyd["VAA"]["segments"]]
        hemo = ap3a.hemolysis_sensitivity_envelope(
            exposures,
            hemoglobin_g_per_dL=prof.hemoglobin_g_per_dL,
            hematocrit_pct=prof.hematocrit_pct,
            blood_flow_mL_min=hyd_args["blood_flow_mL_min"],
            circuit_volume_mL=hyd["VAA"]["circuit_priming_volume_mL"],
            duration_min=240.0,
        )
        ap_cases.append({
            "id": cid,
            "profile_id": pid,
            "po2_mmHg": po2,
            "ph": ph,
            "pco2_mmHg": pco2,
            "geom": geom_d,
            "axial_args": ax_args,
            "hydraulics_args": hyd_args,
            "expected": {
                "o2_total_mL_dL": o2["total_mL_dL"],
                "co2_total_mL_dL": co2["total_mL_dL"],
                "inv_po2_mmHg": inv["po2_mmHg"],
                "inv_pco2_mmHg": inv["pco2_mmHg"],
                "inv_ph": inv["ph"],
                "outlet_po2_mmHg": axial["outlet_po2_mmHg"],
                "outlet_pco2_mmHg": axial["outlet_pco2_mmHg"],
                "outlet_ph": axial["outlet_ph"],
                "o2_transfer_mL_per_min": axial["o2_transfer_mL_per_min"],
                "co2_removal_mL_per_min": axial["co2_removal_mL_per_min"],
                "va_circuit_dp_mmHg": hyd["VA"]["circuit_dp_total_mmHg"],
                "vaa_circuit_dp_mmHg": hyd["VAA"]["circuit_dp_total_mmHg"],
                "vaa_visc_ratio": hyd["vaa_over_va_viscous_arterial_ratio"],
                "hemolysis_single_pass": {k: hemo[k]["single_pass_hi"] for k in hemo},
                "hemolysis_nih": {k: hemo[k]["predicted_nih_g_per_100L"] for k in hemo},
            },
        })

    sw = ap3a.term_vs_periviable_scaling_wall()
    erfc_xs = [0.0, 0.25, 0.8, 1.5, 1.8, 2.5, 4.5, 6.0, 10.0]

    return {
        "tolerance": 1e-10,
        "reaction_diffusion": rd_cases,
        "niche_mechanics": niche_cases,
        "metabolic_partitioning": tca_cases,
        "ap_oxygenator": ap_cases,
        "scaling_wall": {
            "d4": sw["fixed_length_resistance_amplification_d_minus_4"],
            "peri_vaa_dp": sw["periviable_vaa_arterial_dp_mmHg"],
        },
        "erfc_checks": [[x, math.erfc(x)] for x in erfc_xs],
    }


class ExplorerParityTests(unittest.TestCase):
    def test_python_js_float64_parity(self):
        node_bin = shutil.which("node")
        if node_bin is None:
            self.skipTest("Node.js not installed in this Python-only test environment")
        vectors = _build_golden_vectors()
        proc = subprocess.run(
            [node_bin, str(PARITY_SCRIPT)],
            input=json.dumps(vectors),
            text=True,
            capture_output=True,
            cwd=str(ROOT),
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"JS parity verifier failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        report = json.loads(proc.stdout)
        self.assertTrue(report["passed"], f"Parity failures: {report['failures']}")
        self.assertGreaterEqual(report["total_checks"], 140)
        self.assertEqual(report["failed_checks"], 0)
        # All PDE, ODE, isotopomer, dissociation, hydraulics, and hemolysis checks enforce <= 1e-10
        # inside verify_explorer_parity.mjs; only derivative-free 1D golden-section SLS fitting has
        # the theoretical sqrt(eps) ~ 1e-8 ceiling.
        self.assertLess(report["max_rel_err"], 1e-8)

    def test_explorer_data_guardrails_and_zero_host_paths(self):
        self.assertTrue(EXPLORER_DATA_PATH.is_file(), f"Missing {EXPLORER_DATA_PATH}")
        raw_text = EXPLORER_DATA_PATH.read_text(encoding="utf-8")
        for forbidden in ("/workspace/", "/home/vscode", "C:/Users/", "C:\\Users\\"):
            self.assertNotIn(forbidden, raw_text, f"Host path leaked into explorer_data.json: {forbidden}")

        data = json.loads(raw_text)
        g = data["guardrails"]
        self.assertEqual(g["biological_gates_advanced"], 0)
        self.assertIs(g["clinical_setpoints"], False)
        self.assertIs(g["procurement_authorized"], False)
        self.assertIs(g["protocol_instruction"], False)
        self.assertIs(g["cross_species_pooling"], False)
        self.assertIs(g["oracle_ground_truth_available_in_deployment"], False)
        self.assertIs(g["artifacts_directory_consulted"], False)

        self.assertEqual(len(data["studio_1_evidence_atlas"]["sources"]), 54)
        self.assertEqual(len(data["studio_1_evidence_atlas"]["schematics"]), 3)
        self.assertEqual(len(data["studio_2_diffusion_niche"]["reaction_diffusion_regimes"]), 13)
        self.assertEqual(len(data["studio_5_ovine_control"]["colab_counterexamples"]), 6)
        self.assertEqual(len(data["studio_6_trajectory_3d"]["dimensional_bundles"]), 4)
        self.assertEqual(len(data["studio_6_trajectory_3d"]["dimensionless_bundles"]), 6)

        prov = data["provenance"]
        self.assertTrue(prov["roadmap_pins_verified_clean"])
        self.assertGreaterEqual(prov["roadmap_pinned_files_count"], 89)

        # Ensure pyproject.toml remains pure Python stdlib
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("dependencies = []", pyproject)

    def test_explorer_data_build_check_deterministic(self):
        proc = subprocess.run(
            [sys.executable, "-B", str(BUILD_SCRIPT), "--check"],
            text=True,
            capture_output=True,
            cwd=str(ROOT),
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"build_explorer_data.py --check failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

    def test_explorer_payload_comparator_rejects_stale_provenance_and_drift(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("build_explorer_data", BUILD_SCRIPT)
        self.assertIsNotNone(spec)
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)

        base = {
            "provenance": {"source_files_sha256": {"config/evidence.json": "abc123"}},
            "count": 54,
            "flag": False,
            "val": 2.116796,
        }
        # Small cross-runtime float ULP / optimizer drift (< 1e-4) is accepted
        errs, max_rel, n_diffs = mod.compare_explorer_payloads(
            base, {**base, "val": 2.116779}
        )
        self.assertEqual(errs, [])
        self.assertEqual(n_diffs, 1)
        self.assertLess(max_rel, 1e-5)

        # Mutated SHA-256 provenance hash, int, bool, key, or >1e-4 float drift MUST fail
        for mutated in (
            {**base, "provenance": {"source_files_sha256": {"config/evidence.json": "deadbeef"}}},
            {**base, "count": 55},
            {**base, "flag": True},
            {**base, "val": 2.119},
            {k: v for k, v in base.items() if k != "flag"},
        ):
            errs_bad, _, _ = mod.compare_explorer_payloads(base, mutated)
            self.assertTrue(errs_bad, f"Expected comparator to reject mutation: {mutated!r}")

    def test_explorer_ux_wiring_deeplinks_overlays_and_security(self):
        explorer_dir = ROOT / "docs" / "explorer"
        studios_dir = explorer_dir / "js" / "studios"

        # 1. All 5 previously stranded explorer_data.json datasets must be genuinely wired in studios
        s2_src = (studios_dir / "studio2_diffusion.js").read_text(encoding="utf-8")
        s4_src = (studios_dir / "studio4_oxygenator.js").read_text(encoding="utf-8")
        s5_src = (studios_dir / "studio5_ovine.js").read_text(encoding="utf-8")
        self.assertIn("reaction_diffusion_regimes", s2_src)
        self.assertIn("comparators", s2_src)
        self.assertIn("pareto_18_grid_24wk", s4_src)
        self.assertIn("pareto_18_grid_28wk", s4_src)
        self.assertIn("study_3_4b_landscapes", s5_src)

        # 2. Every studio accepts initialPreset on initial mount and exposes applyPreset
        for idx, fname in enumerate(
            (
                "studio1_evidence.js",
                "studio2_diffusion.js",
                "studio3_metabolism.js",
                "studio4_oxygenator.js",
                "studio5_ovine.js",
                "studio6_trajectories.js",
            ),
            start=1,
        ):
            src = (studios_dir / fname).read_text(encoding="utf-8")
            self.assertRegex(
                src,
                rf"export function initStudio{idx}\([^)]*initialPreset",
                f"{fname} must accept initialPreset on mount",
            )
            self.assertIn("applyPreset(", src, f"{fname} must expose applyPreset")

        # 3. Studio 1 failure-wall jump links & lumped inline_sensors FIM rank-deficiency flag
        s1_src = (studios_dir / "studio1_evidence.js").read_text(encoding="utf-8")
        self.assertIn("inline_sensors", s1_src)
        self.assertIn("ctx.navigateTo", s1_src)

        # 4. Specialist quick-router, Copy CLI, Export Brief, and close control in index.html / app.js
        html_src = (explorer_dir / "index.html").read_text(encoding="utf-8")
        app_src = (explorer_dir / "js" / "app.js").read_text(encoding="utf-8")
        for marker in ("btn-copy-cli", "btn-export-brief", "btn-close-cli", "cli-preview", "role-router-grid"):
            self.assertIn(marker, html_src, f"Missing UI element {marker} in index.html")
        self.assertEqual(len(re.findall(r'data-jump-studio="', html_src)), 4)
        for marker in ("parseExplorerHash", "buildExplorerHash", "navigateTo", "buildSpecialistBriefMarkdown"):
            self.assertIn(marker, app_src, f"Missing wiring {marker} in app.js")

        # 5. Zero host paths, zero external CDN URLs, zero unsafe innerHTML injection across explorer code
        url_re = re.compile(r"https?://[^\s'\"<>)]+")
        allowed_urls = {
            "https://github.com/dylanstechmann/artificial-womb-models",
            "http://www.w3.org/2000/svg",
        }
        inner_html_re = re.compile(r"\.innerHTML\s*(\+?=)\s*([^\n;]+)")
        for path in sorted(explorer_dir.rglob("*")):
            if not path.is_file() or path.name == "explorer_data.json":
                continue
            text = path.read_text(encoding="utf-8")
            for forbidden in ("/workspace/", "/home/vscode", "C:/Users/", "C:\\Users\\"):
                self.assertNotIn(forbidden, text, f"Host path {forbidden} leaked into {path.relative_to(ROOT)}")
            for url in url_re.findall(text):
                self.assertIn(url, allowed_urls, f"Unexpected external URL {url} in {path.relative_to(ROOT)}")
            if path.suffix == ".js":
                for match in inner_html_re.finditer(text):
                    op, rhs = match.group(1), match.group(2).strip()
                    self.assertEqual(
                        (op, rhs),
                        ("=", '""'),
                        f"Unsafe non-empty innerHTML assignment ({match.group(0)!r}) in {path.relative_to(ROOT)}",
                    )


if __name__ == "__main__":
    unittest.main()
