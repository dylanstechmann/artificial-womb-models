"""Tests for Benchmark 2A: Ex-vivo human placental transport & partial-identifiability suite (D29)."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import math
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from local_evidence import requires_local_evidence
from wombmodels.artifacts import (
    DIMENSIONAL_BUNDLE_KINDS,
    EMPIRICAL_BENCHMARK_BUNDLE_KINDS,
    InputError,
)
from wombmodels.benchmarks import placental_transport as pt
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main

ROOT = Path(__file__).resolve().parents[1]


class PlacentalTransportSolverTests(unittest.TestCase):
    """Fast unit tests for synthetic recovery, ODE accuracy, ridge flatness, and mass balance."""

    def test_bundle_kind_registration_is_dimensional_not_dimensionless(self):
        self.assertIn(pt.RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(pt.RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertIn(pt.RESULT_KIND, EMPIRICAL_BENCHMARK_BUNDLE_KINDS)
        self.assertNotIn(pt.RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)

    def test_closed_form_solvers_match_rk4_and_conserve_mass(self):
        times = [0.0, 1.0, 5.0, 15.0, 30.0, 60.0, 120.0, 180.0]
        # M1 reversible tissue exact conservation + RK4 agreement
        cm1, cf1, xt1 = pt.solve_closed_m1(times, 100.0, 0.004, 0.006, 0.05, 0.20, c_f0=3.0)
        cm1_r, cf1_r, xt1_r = pt.solve_closed_m1_loss_rk4(times, 100.0, 0.004, 0.006, 0.05, 0.20, 0.0, c_f0=3.0)
        self.assertLess(max(abs(a - b) for a, b in zip(cm1 + cf1 + xt1, cm1_r + cf1_r + xt1_r)), 1e-8)
        # Conservation: Cm + Xt + (k_mf/k_fm)*Cf == Cm0 + (k_mf/k_fm)*Cf0
        r_inv = 0.004 / 0.006
        m0_tot = 100.0 + r_inv * 3.0
        max_cons_err = max(abs((m + x + r_inv * f) - m0_tot) for m, f, x in zip(cm1, cf1, xt1))
        self.assertLess(max_cons_err, 1e-12)

        # Exact 3x3 Jacobi M1+loss matches RK4 to < 1e-8 and collapses to M1 at k_loss=0
        cm_j0, cf_j0, xt_j0 = pt.solve_closed_m1_loss(times, 100.0, 0.004, 0.006, 0.05, 0.20, 0.0, c_f0=3.0)
        self.assertLess(max(abs(a - b) for a, b in zip(cm_j0 + cf_j0 + xt_j0, cm1 + cf1 + xt1)), 1e-12)
        cm_jl, cf_jl, xt_jl = pt.solve_closed_m1_loss(times, 95.0, 0.0045, 0.0045, 0.06, 0.25, 0.002, c_f0=1.5)
        cm_rl, cf_rl, xt_rl = pt.solve_closed_m1_loss_rk4(times, 95.0, 0.0045, 0.0045, 0.06, 0.25, 0.002, c_f0=1.5)
        self.assertLess(max(abs(a - b) for a, b in zip(cm_jl + cf_jl + xt_jl, cm_rl + cf_rl + xt_rl)), 1e-8)

        # Zero-rate exact boundary branches (k_tm=0, k_mf=0, k_fm=0, stiff k_fm=1e-9/k_tm=10) and exact t=0 values
        for args in (
            (100.0, 0.004, 0.006, 0.05, 0.0, 0.01, 2.0),
            (100.0, 0.0, 0.006, 0.05, 0.10, 0.01, 5.0),
            (100.0, 0.004, 0.0, 0.05, 0.10, 0.01, 5.0),
            (100.0, 1e-9, 1e-9, 1e-3, 10.0, 0.01, 0.0),
        ):
            cm_b, cf_b, xt_b = pt.solve_closed_m1_loss(times, *args)
            cm_br, cf_br, xt_br = pt.solve_closed_m1_loss_rk4(times, *args)
            self.assertEqual(cm_b[0], args[0])
            self.assertEqual(cf_b[0], args[6])
            self.assertEqual(xt_b[0], 0.0)
            self.assertLess(max(abs(a - b) for a, b in zip(cm_b + cf_b + xt_b, cm_br + cf_br + xt_br)), 1e-7)

        # Exact t=0 non-negativity (no -1e-15 cancellation dust) and invalid solver inputs rejected
        _, cf_zero, xt_zero = pt.solve_closed_m1(times, 100.0, 0.005, 0.005, 0.08, 0.20)
        self.assertEqual(cf_zero[0], 0.0)
        self.assertEqual(xt_zero[0], 0.0)
        with self.assertRaises(InputError):
            pt.solve_closed_m1_loss([-1.0, 5.0], 100.0, 0.004, 0.006, 0.05, 0.1, 0.01)
        with self.assertRaises(InputError):
            pt.solve_closed_m1_loss(times, 100.0, 0.004, 0.006, -0.05, 0.1, 0.01)

    def test_synthetic_open_circuit_parameter_recovery(self):
        times = [float(t) for t in range(5, 95, 5)]
        # 1. Single-pass O1 recovery
        y_o1 = pt.solve_open_circuit_washin(times, 0.24, 18.5)
        fit_o1 = pt.fit_open_circuit_single_exp(times, y_o1, tau_bounds=(0.25, 180.0))
        self.assertAlmostEqual(fit_o1["ftr_inf"], 0.24, delta=1e-4)
        self.assertAlmostEqual(fit_o1["tau_min"], 18.5, delta=1e-2)
        self.assertLess(fit_o1["rmse"], 1e-6)

        # 2. Two-stage hydraulic + tissue lag O2 recovery (including equal-tau degenerate limit)
        y_o2 = pt.solve_open_circuit_two_stage(times, 0.18, 3.0, 14.0)
        fit_o2 = pt.fit_open_circuit_two_stage(times, y_o2, tau_hyd=3.0)
        self.assertAlmostEqual(fit_o2["ftr_inf"], 0.18, delta=1e-4)
        self.assertAlmostEqual(fit_o2["tau_tissue_min"], 14.0, delta=5e-2)
        self.assertLess(fit_o2["rmse"], 1e-6)

        y_deg = pt.solve_open_circuit_two_stage(times, 0.20, 10.0, 10.0)
        self.assertAlmostEqual(y_deg[0], 0.20 * (1.0 - 1.5 * math.exp(-0.5)), places=12)

    def test_synthetic_closed_circuit_m0_m1_m2_recovery_and_model_selection(self):
        times = [0.0, 1.0, 5.0, 15.0, 30.0, 60.0, 90.0, 120.0, 150.0, 180.0]

        # True M0 passive (r = 1.25)
        cm0, cf0 = pt.solve_closed_m0(times, 100.0, 0.004, 0.005)
        res0 = pt.fit_closed_circuit_models(times, cm0, cf0, r_bounds=(0.5, 2.5))
        self.assertEqual(res0["best_by_bic"], "M0_passive_2comp")
        self.assertAlmostEqual(res0["models"]["M0_passive_2comp"]["k_fm_per_min"], 0.005, delta=2e-4)
        self.assertLess(res0["models"]["M0_passive_2comp"]["rmse"], 1e-3)

        # True M1 reversible tissue binding (strong early fast drop + nonzero equilibrium)
        cm1, cf1, _ = pt.solve_closed_m1(times, 100.0, 0.005, 0.005, 0.08, 0.20)
        res1 = pt.fit_closed_circuit_models(times, cm1, cf1, r_bounds=(0.5, 2.5))
        self.assertEqual(res1["best_by_aicc"], "M1_reversible_tissue")
        self.assertLess(res1["models"]["M1_reversible_tissue"]["rmse"], 0.05)
        self.assertGreater(res1["models"]["M0_passive_2comp"]["rmse"], 2.0)

        # True M2 irreversible metabolism/loss (strong metabolic sink) with deterministic ~0.5% assay noise
        # so BIC evaluates parsimony over finite measurement error rather than floating-point dust
        cm2_clean, cf2_clean = pt.solve_closed_m2(times, 500.0, 0.002, 0.002, 0.025)
        cm2 = [max(0.0, v + (2.0 if i % 2 == 0 else -2.0)) for i, v in enumerate(cm2_clean)]
        cf2 = [0.0 if i == 0 else max(0.0, v + (-1.5 if i % 2 == 0 else 1.5)) for i, v in enumerate(cf2_clean)]
        res2 = pt.fit_closed_circuit_models(times, cm2, cf2, r_bounds=(0.7, 1.5))
        self.assertEqual(res2["best_by_bic"], "M2_irreversible_loss")
        self.assertAlmostEqual(res2["models"]["M2_irreversible_loss"]["k_loss_per_min"], 0.025, delta=1e-3)
        self.assertAlmostEqual(res2["models"]["M2_irreversible_loss"]["k_fm_per_min"], 0.002, delta=3e-4)
        self.assertLess(res2["models"]["M2_irreversible_loss"]["rmse"], 3.0)
        self.assertGreater(res2["models"]["M0_passive_2comp"]["rmse"], 40.0)
        # Strict nesting invariant: M1 nests both M0 and M2 (as k_tm -> 0)
        self.assertLessEqual(
            res2["models"]["M1_reversible_tissue"]["sse"],
            res2["models"]["M2_irreversible_loss"]["sse"] + 1e-9,
        )

        # Non-zero start time (fit_c_f0=True, e.g. Mathiesen t0=2 min) rebasing invariance
        cm_shift, cf_shift = pt.solve_closed_m2(times, 500.0, 0.002, 0.002, 0.03, c_f0=5.0)
        t_shifted = [t + 2.0 for t in times]
        fit_t0 = pt.fit_closed_circuit_models(times, cm_shift, cf_shift, fit_c_f0=True, r_bounds=(0.7, 1.5))
        fit_t2 = pt.fit_closed_circuit_models(t_shifted, cm_shift, cf_shift, fit_c_f0=True, r_bounds=(0.7, 1.5))
        self.assertAlmostEqual(
            fit_t0["models"]["M2_irreversible_loss"]["k_loss_per_min"],
            fit_t2["models"]["M2_irreversible_loss"]["k_loss_per_min"],
            places=10,
        )
        self.assertAlmostEqual(
            fit_t0["models"]["M2_irreversible_loss"]["sse"],
            fit_t2["models"]["M2_irreversible_loss"]["sse"],
            places=10,
        )

    def test_synthetic_profile_likelihood_ridge_flatness_under_unmeasured_volume_ratio(self):
        # Generate M2 data in weak-transfer regime (like Mandelbrot DTG) where k_mf + k_loss trades off cleanly
        times = [0.0, 10.0, 20.0, 30.0, 45.0, 60.0, 90.0, 120.0, 150.0, 180.0]
        cm, cf = pt.solve_closed_m2(times, 2500.0, 0.0010, 0.0015, 0.0005)
        ridge = pt.trace_profile_likelihood_ridge(
            times, cm, cf, (1.0, 1.25, 1.5, 2.0, 2.5), mode="M2_irreversible_loss"
        )
        rmses = [row["rmse"] for row in ridge]
        kfms = [row["k_fm_per_min"] for row in ridge]
        kmfs = [row["k_mf_per_min"] for row in ridge]
        kls = [row["k_loss_per_min"] for row in ridge]
        # Ridge stays nearly flat (< 5 ng/mL out of 2500 ng/mL = < 0.2%) while k_mf drops ~2.5x and k_loss rises to compensate
        self.assertLess(max(rmses), 5.0)
        self.assertLess(max(kfms) / min(kfms), 1.05)
        self.assertGreater(max(kmfs) / min(kmfs), 2.3)
        self.assertGreater(kls[-1], kls[0] + 0.0004)


class PlacentalTransportTrackedBenchmarkTests(unittest.TestCase):
    """End-to-end clean-checkout tests against tracked Git perfusion datasets (zero artifacts/ access)."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.out = Path(cls.temp.name) / "bench2a"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cls.rc = main([
                "placental-transport-benchmark",
                "--root", str(ROOT),
                "--out", str(cls.out),
            ])
        cls.receipt = json.loads((cls.out / "receipt.json").read_bytes())
        cls.report = json.loads((cls.out / "placental_transport_report.json").read_bytes())

    def test_cli_succeeds_and_strict_verification_passes_after_relocation(self):
        self.assertEqual(self.rc, 0)
        self.assertEqual(self.receipt["bundle_kind"], pt.RESULT_KIND)
        # Verify recursive implementation_sha256 includes the new subpackage module!
        impl = self.receipt["implementation_sha256"]
        self.assertIn("src/wombmodels/benchmarks/placental_transport.py", impl)
        self.assertIn("src/wombmodels/benchmarks/__init__.py", impl)

        with tempfile.TemporaryDirectory() as tmp:
            moved = Path(tmp) / "relocated-bench2a"
            shutil.copytree(self.out, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["errors"], [])
            # Must use D29 empirical benchmark limit wording, NOT ovine fixture wording!
            self.assertTrue(any("Decision D29" in line for line in checked["limits"]))
            self.assertFalse(any("ovine partial-support" in line.lower() for line in checked["limits"]))

            # Tampering one byte must fail strict verification
            target = moved / "ashley_mass_balance.csv"
            target.write_bytes(target.read_bytes() + b" ")
            tampered = verify_bundle(moved, strict=True)
            self.assertFalse(tampered["bytes_verified"])
            self.assertTrue(tampered["errors"])

    def test_provenance_guardrails_and_zero_host_path_leak(self):
        self.assertEqual(self.report["decision_authorization"], "D29")
        self.assertEqual(self.report["species"], "Homo sapiens")
        self.assertFalse(self.report["biological_validation_claim"])
        self.assertFalse(self.report["clinical_setpoints"])
        self.assertFalse(self.report["procurement_authorized"])
        self.assertFalse(self.report["protocol_instruction"])
        self.assertFalse(self.report["cross_lab_parameter_borrowing"])
        self.assertFalse(self.report["author_contacted"])
        self.assertFalse(self.report["artifacts_directory_consulted"])
        self.assertFalse(self.report["opt_in_mathiesen_supplied"])
        self.assertEqual(self.report["scientific_review"], "not_established_by_this_tool")
        for path in sorted(self.out.iterdir()):
            if path.is_file():
                raw = path.read_bytes()
                self.assertNotIn(str(ROOT).encode("utf-8"), raw, path.name)
                self.assertNotIn(self.temp.name.encode("utf-8"), raw, path.name)

    def test_2a_i_open_circuit_faure_bardon_results(self):
        fb = self.report["sub_benchmarks"]["2A_i_open_circuit_faure_bardon"]
        self.assertEqual(fb["total_csv_rows"], 912)
        self.assertEqual(fb["source_blank_rows_preserved"], 16)
        self.assertLess(fb["max_fc_over_mc_vs_cached_ftr_abs_error"], 1e-4)
        self.assertEqual(fb["group_summaries"]["letermovir"]["n_placentas"], 5)
        self.assertEqual(fb["group_summaries"]["maribavir"]["n_placentas"], 3)
        # Drug-specific tissue lag beats hydraulic-only O0 in every single cotyledon (5/5 LMV, 3/3 MBV)
        self.assertEqual(fb["group_summaries"]["letermovir"]["n_cotyledons_lag_beats_hydraulic_aicc"], 5)
        self.assertEqual(fb["group_summaries"]["maribavir"]["n_cotyledons_lag_beats_hydraulic_aicc"], 3)
        # LOPO-CV lag models improve over hydraulic-only O0 for both drugs
        self.assertLess(
            fb["group_summaries"]["letermovir"]["lopo_mean_rmse_O1"],
            fb["group_summaries"]["letermovir"]["lopo_mean_rmse_O0"],
        )
        self.assertLess(
            fb["group_summaries"]["maribavir"]["lopo_mean_rmse_O2"],
            fb["group_summaries"]["maribavir"]["lopo_mean_rmse_O0"],
        )
        self.assertEqual(
            fb["source_discrepancies_preserved"]["letermovir_placenta_3_antipyrine_mc_step_jump"]["maternal_antipyrine_mg_L"],
            113.0,
        )

    def test_2a_ii_closed_circuit_eliesen_and_mandelbrot_ridges(self):
        el = self.report["sub_benchmarks"]["2A_ii_closed_circuit"]["eliesen_2024"]
        self.assertEqual(el["not_assessed_rows_preserved"], 1)
        self.assertEqual(el["system_control_sorption"]["k_sys_nonnegative_sorption_per_min"], 0.0)
        # Reversible tissue binding M1 halves LOPO RMSE vs passive M0 in Eliesen tofacitinib
        self.assertLess(el["lopo_cv"]["mean_rmse_M1"], 0.7 * el["lopo_cv"]["mean_rmse_M0"])
        self.assertLess(el["ridge_summary"]["max_k_fm_variation_factor_across_5x_volume_ratio"], 1.3)
        # Exact profile-ridge nesting on Eliesen: M1_tissue_plus_loss <= M1_reversible_tissue at every r
        for lbl in ("Placenta 1", "Placenta 2", "Placenta 3"):
            r_m1 = [r for r in el["profile_likelihood_ridges"] if r["placenta_label"] == lbl and r["model"] == "M1_reversible_tissue"]
            r_m1l = [r for r in el["profile_likelihood_ridges"] if r["placenta_label"] == lbl and r["model"] == "M1_tissue_plus_loss"]
            for a, b in zip(r_m1, r_m1l):
                self.assertLessEqual(b["sse"], a["sse"] + 1e-3, (lbl, a["r_vm_over_vf"]))
        p1_r075 = next(
            r for r in el["profile_likelihood_ridges"]
            if r["placenta_label"] == "Placenta 1" and r["model"] == "M1_tissue_plus_loss" and r["r_vm_over_vf"] == 0.75
        )
        self.assertLess(p1_r075["rmse"], 0.65)

        mb = self.report["sub_benchmarks"]["2A_ii_closed_circuit"]["mandelbrot_2019"]
        self.assertEqual(mb["total_csv_rows"], 94)
        self.assertEqual(mb["missing_180min_labels_preserved"], ["Placenta 3"])
        self.assertEqual(len(mb["per_placenta_fits"]), 5)
        # Exact fit & ridge nesting on Mandelbrot: M1 <= M2 <= M0 on every placenta and ridge grid point
        for pf in mb["per_placenta_fits"]:
            self.assertLessEqual(
                pf["models"]["M1_reversible_tissue"]["sse"],
                pf["models"]["M2_irreversible_loss"]["sse"] + 1e-3,
                pf["placenta_label"],
            )
            r_m2 = [r for r in mb["profile_likelihood_ridges"] if r["placenta_label"] == pf["placenta_label"] and r["model"] == "M2_irreversible_loss"]
            r_m1 = [r for r in mb["profile_likelihood_ridges"] if r["placenta_label"] == pf["placenta_label"] and r["model"] == "M1_reversible_tissue"]
            for a, b in zip(r_m2, r_m1):
                self.assertLessEqual(b["rmse"], a["rmse"] + 0.1, (pf["placenta_label"], a["r_vm_over_vf"]))
        # Placenta 1, 2, 3 exhibit razor-flat (< 2% RMSE spread) M2 non-identifiability ridges over r in [1.0, 2.5]
        by_lbl = {r["placenta_label"]: r for r in mb["ridge_summary"]["per_placenta_M2_ridge_r_1_to_2p5"]}
        for lbl in ("Placenta 1", "Placenta 2", "Placenta 3"):
            self.assertLess(by_lbl[lbl]["rmse_relative_spread_pct"], 2.0)
            self.assertGreater(by_lbl[lbl]["k_mf_fold_change_across_r_1_to_2p5"], 2.0)

        with (self.out / "profile_likelihood_ridges.csv").open(encoding="utf-8", newline="") as fh:
            ridge_csv = list(csv.DictReader(fh))
        self.assertGreaterEqual(len(ridge_csv), 100)

    def test_2a_iii_ashley_4part_mass_balance_closes_to_1e12(self):
        ash = self.report["sub_benchmarks"]["2A_iii_ashley_mass_balance"]
        self.assertEqual(ash["n_placentas"], 5)
        self.assertTrue(ash["conservation_closed_within_1e12"])
        self.assertLessEqual(ash["max_conservation_abs_residual_pmol_min_g"], 1e-12)
        cs = ash["cohort_summary"]
        self.assertGreater(cs["naive_overestimation_factor_min"], 3.5)
        self.assertGreater(cs["naive_overestimation_factor_max"], 30.0)
        self.assertGreater(cs["mean_fraction_metabolized"], 0.70)

    def test_rejects_existing_dest_malformed_inputs_and_broken_mass_balance(self):
        # Existing destination refused without overwriting
        with self.assertRaisesRegex(InputError, "already exists"):
            pt.placental_transport_benchmark(ROOT, self.out)

        with tempfile.TemporaryDirectory() as tmp:
            # Malformed Ashley JSON with broken mass conservation (> 1e-12) rejected
            bad_ash = Path(tmp) / "bad_ashley.json"
            data = json.loads((ROOT / pt.ASHLEY_REL).read_text(encoding="utf-8"))
            data["observations"][0]["observation"]["value"] += 0.01
            bad_ash.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "residual exceeds 1e-12"):
                pt.analyze_ashley_mass_balance(bad_ash)

            # Malformed Faure Bardon CSV with NaN rejected
            bad_fb = Path(tmp) / "bad_fb.csv"
            bad_fb.write_text(
                "study_drug,source_placenta_label,analyte_group,measurement_field,"
                "time_value_lexeme,reported_cell_value_lexeme,value_status,source_cell\n"
                "letermovir,Placenta 1,study_drug,fetal_concentration,5,NaN,reported_value,B5\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "Nonfinite"):
                pt.analyze_faure_bardon_open_circuit(bad_fb)

            # Symlinked input file rejected
            link_el = Path(tmp) / "link_eliesen.csv"
            os.symlink(ROOT / pt.ELIESEN_REL, link_el)
            with self.assertRaisesRegex(InputError, "non-symlink"):
                pt.analyze_eliesen_closed_circuit(link_el)

            # Invalid UTF-8, truncated row, < 5 positive Faure Bardon timepoints, and empty Mathiesen rejected
            bad_utf8 = Path(tmp) / "bad_utf8.csv"
            bad_utf8.write_bytes(b"\xff\xfe\x00invalid")
            with self.assertRaisesRegex(InputError, "valid UTF-8"):
                pt.analyze_mandelbrot_closed_circuit(bad_utf8)

            trunc_el = Path(tmp) / "trunc_eliesen.csv"
            trunc_el.write_text(
                "perfusion_label,unit_role,compartment,measurement_time,value_numeric,measurement_status\n"
                "Placenta 1,placenta_perfusion\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "Truncated CSV row"):
                pt.analyze_eliesen_closed_circuit(trunc_el)

            short_fb = Path(tmp) / "short_fb.csv"
            hdr = (
                "study_drug,source_placenta_label,analyte_group,measurement_field,"
                "time_value_lexeme,reported_cell_value_lexeme,value_status,source_cell\n"
            )
            fb_lines = [hdr]
            for t in (0, 5, 10, 15, 20):
                for ag in ("antipyrine_validation_marker", "study_drug"):
                    fb_lines.append(f"lmv,Placenta 1,{ag},maternal_concentration,{t},10.0,reported_value,A1\n")
                    fb_lines.append(f"lmv,Placenta 1,{ag},fetal_concentration,{t},{0.0 if t == 0 else 0.1 * t},reported_value,A2\n")
            short_fb.write_text("".join(fb_lines), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "positive timepoints"):
                pt.analyze_faure_bardon_open_circuit(short_fb)

            empty_math = Path(tmp) / "empty_mathiesen.csv"
            empty_math.write_text(
                "analyte,compartment,time_min,perfusion_id,antagonist,window_status,value_nM\n"
                "Cortisol,maternal,0,1,none,outside_ok,100.0\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "zero valid"):
                pt.analyze_mathiesen_optional(empty_math)

    @requires_local_evidence("mathiesen-perfusion-audit-2026-10-10-v5")
    def test_opt_in_local_mathiesen_2020_extension(self):
        mpath = ROOT / "artifacts/mathiesen-perfusion-audit-2026-10-10-v5/cell_observations.csv"
        res = pt.analyze_mathiesen_optional(mpath)
        self.assertEqual(res["total_csv_rows"], 3190)
        cort = res["analytes"]["Cortisol"]
        tryp = res["analytes"]["Tryptophan"]
        self.assertEqual(cort["n_valid_runs"], 21)
        self.assertEqual(tryp["n_valid_runs"], 21)
        # Under Mathiesen's own 100 mL / <3 mL/h r in [0.70, 1.50] bounds:
        # M2 irreversible 11b-HSD2 metabolism beats passive M0 in 21/21 Cortisol runs!
        total_cort_wins = sum(g["n_runs_M2_beats_M0_bic"] for g in cort["by_antagonist"].values())
        self.assertEqual(total_cort_wins, 21)
        # Pharmacological control: carbenoxolone lowers Cortisol k_loss and raises intact fetal k_fm vs none!
        self.assertLess(
            cort["by_antagonist"]["carbenoxolone"]["median_M2_k_loss_per_min"],
            cort["by_antagonist"]["none"]["median_M2_k_loss_per_min"],
        )
        self.assertGreater(
            cort["by_antagonist"]["carbenoxolone"]["median_M2_k_fm_per_min"],
            cort["by_antagonist"]["none"]["median_M2_k_fm_per_min"],
        )
        # Passive comparator Tryptophan: median k_loss == 0 in uninhibited 'none' runs
        self.assertEqual(tryp["by_antagonist"]["none"]["median_M2_k_loss_per_min"], 0.0)
        # Strict nesting invariant across all 42 Mathiesen fits (M1 <= M2)
        for an in ("Cortisol", "Tryptophan"):
            for r in res["analytes"][an]["per_run_fits"]:
                self.assertLessEqual(
                    r["models"]["M1_reversible_tissue"]["sse"],
                    r["models"]["M2_irreversible_loss"]["sse"] + 1e-3,
                    (an, r["perfusion_id"]),
                )


if __name__ == "__main__":
    unittest.main()
