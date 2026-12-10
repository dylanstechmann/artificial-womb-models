"""Tests for Module 1B: Viscoelastic/poroelastic niche mechanics & Guo (2026) hold-window benchmark (D29)."""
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
from wombmodels.benchmarks import guo_relaxation_audit as gra
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main
from wombmodels.physics import niche_mechanics as nm

ROOT = Path(__file__).resolve().parents[1]


class NicheMechanicsPhysicsTests(unittest.TestCase):
    """Fast pure-stdlib physics solver, convolution convergence, and hold-window tests."""

    def test_bundle_kind_registration_is_dimensional_not_dimensionless(self):
        self.assertIn(gra.RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(gra.RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertIn(gra.RESULT_KIND, EMPIRICAL_BENCHMARK_BUNDLE_KINDS)
        self.assertNotIn(gra.RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)

    def test_analytic_vs_numerical_ramp_convolution_and_step_size_convergence(self):
        t_hold = [float(t) for t in range(0, 41, 2)]
        # 1. SLS analytic vs composite Simpson (4s ramp)
        sls_analytic = nm.boltzmann_ramp_hold_analytic_prony(t_hold, 4.0, 0.12, (0.88,), (35.0,))
        sls_kernel = lambda u: 0.12 + 0.88 * math.exp(-u / 35.0)
        sls_num = nm.boltzmann_ramp_hold_numerical(sls_kernel, t_hold, 4.0, n_subintervals=64)
        self.assertLess(max(abs(a - b) for a, b in zip(sls_analytic, sls_num)), 1e-12)

        # 2. 2-mode Prony analytic vs composite Simpson with O(h^4) step-size convergence
        prony_analytic = nm.boltzmann_ramp_hold_analytic_prony(
            t_hold, 4.0, 0.08, (0.35, 0.57), (15.0, 220.0)
        )
        prony_kernel = lambda u: 0.08 + 0.35 * math.exp(-u / 15.0) + 0.57 * math.exp(-u / 220.0)
        conv = nm.verify_ramp_convolution_convergence(
            prony_kernel, t_hold, 4.0, analytic_reference=prony_analytic, subinterval_counts=(4, 8, 16, 32)
        )
        errs = [lv["max_abs_error"] for lv in conv["levels"]]
        self.assertLess(errs[-1], 1e-11)
        # Strictly decreasing errors and ~16x fourth-order Simpson refinement ratio on initial halvings
        for prev_e, cur_e in zip(errs, errs[1:]):
            self.assertLess(cur_e, prev_e)
        self.assertGreater(conv["levels"][1]["refinement_ratio"], 14.0)
        self.assertGreater(conv["levels"][2]["refinement_ratio"], 14.0)

        # 3. KWW numerical convergence (singular derivative at u=0 for beta<1 still converges monotonically)
        kww_kernel = lambda u: 1.0 if u <= 0.0 else 0.05 + 0.95 * math.exp(-((u / 130.0) ** 0.6))
        kww_conv = nm.verify_ramp_convolution_convergence(
            kww_kernel, t_hold, 4.0, subinterval_counts=(8, 16, 32, 64)
        )
        kww_errs = [lv["max_abs_error"] for lv in kww_conv["levels"]]
        for prev_e, cur_e in zip(kww_errs, kww_errs[1:]):
            self.assertLess(cur_e, prev_e)
        self.assertLess(kww_errs[-1], 2e-5)

    def test_poroelastic_scaling_and_kernel_boundaries(self):
        self.assertAlmostEqual(nm.poroelastic_timescale_s(10e-6, 1e-11), 10.0, places=12)
        self.assertAlmostEqual(nm.poroelastic_scaling_ratio(400e-6, 10e-6), 1600.0, places=12)
        curve = nm.poroelastic_relaxation([0.0, 1.0, 10.0, 100.0, 1000.0], 0.1, 100.0)
        self.assertEqual(curve[0], 1.0)
        self.assertGreater(curve[0], curve[1])
        self.assertGreater(curve[1], curve[2])
        self.assertAlmostEqual(curve[-1], 0.1, delta=1e-6)

    def test_hold_window_shift_proof_40s_vs_1000s_and_sls_contrast(self):
        # Broad KWW hydrogel (beta=0.58, tau=130s): BOTH P_inf=P(40s) AND free-P_inf SLS fit collapse ~5x-7x!
        kww_k = lambda u: 1.0 if u <= 0.0 else 0.04 + 0.96 * math.exp(-((u / 130.0) ** 0.58))
        hw_kww = nm.evaluate_hold_window_confound(kww_k, t_ramp_s=4.0, short_hold_s=40.0, long_hold_s=1000.0)
        self.assertIsNone(hw_kww["short_40s_abs_half_time_s"])  # never reaches sigma/sigma0=0.5 in 40s!
        self.assertGreater(hw_kww["shift_ratio_long_over_window_end_t50"], 5.5)
        self.assertGreater(hw_kww["shift_ratio_long_over_fitted_sls_t50"], 4.5)

        # Single-mode SLS (tau=115s): P_inf=P(40s) shifts ~5x, BUT unconstrained SLS fit recovers exact tau*ln(2)!
        sls_k = lambda u: 0.10 + 0.90 * math.exp(-u / 115.0)
        hw_sls = nm.evaluate_hold_window_confound(
            sls_k, t_ramp_s=4.0, short_hold_s=40.0, long_hold_s=1000.0,
            analytic_prony_params=(0.10, (0.90,), (115.0,)),
        )
        self.assertGreater(hw_sls["shift_ratio_long_over_window_end_t50"], 4.5)
        self.assertAlmostEqual(hw_sls["short_40s_fitted_sls_decay_half_time_s"], 115.0 * math.log(2.0), delta=0.5)

    def test_invalid_physics_inputs_rejected(self):
        with self.assertRaises(InputError):
            nm.sls_relaxation([-1.0, 1.0], 0.1, 10.0)
        with self.assertRaises(InputError):
            nm.sls_relaxation([5.0, 1.0], 0.1, 10.0)
        with self.assertRaises(InputError):
            nm.kww_relaxation([0.0, 1.0], 0.1, 10.0, beta=1.5)
        with self.assertRaises(InputError):
            nm.poroelastic_timescale_s(0.0, 1e-11)
        with self.assertRaises(InputError):
            nm.boltzmann_ramp_hold_numerical(lambda u: 1.0, [0.0, 1.0], 4.0, n_subintervals=5)


class NicheRelaxationBenchmarkTests(unittest.TestCase):
    """End-to-end clean-checkout and opt-in local Guo (2026) benchmark tests."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.out = Path(cls.temp.name) / "bench1b"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cls.rc = main(["niche-relaxation-benchmark", "--out", str(cls.out)])
        cls.receipt = json.loads((cls.out / "receipt.json").read_bytes())
        cls.report = json.loads((cls.out / "niche_relaxation_report.json").read_bytes())

    def test_cli_succeeds_strict_relocation_and_recursive_implementation_hashes(self):
        self.assertEqual(self.rc, 0)
        self.assertEqual(self.receipt["bundle_kind"], gra.RESULT_KIND)
        impl = self.receipt["implementation_sha256"]
        self.assertIn("src/wombmodels/physics/niche_mechanics.py", impl)
        self.assertIn("src/wombmodels/physics/__init__.py", impl)
        self.assertIn("src/wombmodels/benchmarks/guo_relaxation_audit.py", impl)

        with tempfile.TemporaryDirectory() as tmp:
            moved = Path(tmp) / "relocated-bench1b"
            shutil.copytree(self.out, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["errors"], [])
            self.assertTrue(any("Decision D29" in line for line in checked["limits"]))
            self.assertFalse(any("ovine partial-support" in line.lower() for line in checked["limits"]))

            # Tampering one byte must fail strict verification
            target = moved / "hold_window_comparison.csv"
            target.write_bytes(target.read_bytes() + b"x")
            self.assertFalse(verify_bundle(moved, strict=True)["bytes_verified"])

    def test_synthetic_recovery_mechanism_comparison_and_guardrails(self):
        self.assertEqual(self.report["decision_authorization"], "D29")
        self.assertFalse(self.report["biological_validation_claim"])
        self.assertFalse(self.report["clinical_setpoints"])
        self.assertFalse(self.report["procurement_authorized"])
        self.assertFalse(self.report["protocol_instruction"])
        self.assertFalse(self.report["artifacts_directory_consulted"])
        self.assertFalse(self.report["opt_in_guo_profile_supplied"])

        syn = self.report["clean_checkout_benchmark"]
        # All 4 constitutive models recovered accurately and selected by BIC
        self.assertEqual(len(syn["synthetic_recovery"]), 4)
        for case in syn["synthetic_recovery"]:
            self.assertEqual(case["best_by_bic"], case["expected_model"], case)
            self.assertLess(case["expected_model_rmse"], 1e-4, case)

        # Poroelastic scaling ratios exceed observed ~8.44x by 2+ orders of magnitude
        mb = syn["mechanism_b_poroelastic_scaling"]
        self.assertAlmostEqual(mb["observed_40mg_rheo_over_nano_shift_ratio"], 78.352 / 9.280, places=3)
        self.assertGreater(mb["predicted_poroelastic_ratio_gap_vs_indent"]["min_gap300um_over_L15um"], 350.0)
        self.assertGreater(mb["predicted_poroelastic_ratio_plate_radius_vs_indent"]["min_R12500um_over_L15um"], 5e5)

        # No host paths leaked in any bundle file
        for path in sorted(self.out.iterdir()):
            if path.is_file():
                raw = path.read_bytes()
                self.assertNotIn(str(ROOT).encode("utf-8"), raw, path.name)
                self.assertNotIn(self.temp.name.encode("utf-8"), raw, path.name)

    def test_rejects_existing_destination_and_malformed_or_symlinked_guo_csv(self):
        with self.assertRaisesRegex(InputError, "already exists"):
            gra.niche_relaxation_benchmark(self.out)

        with tempfile.TemporaryDirectory() as tmp:
            bad_csv = Path(tmp) / "bad_guo.csv"
            bad_csv.write_text(
                "column_role,source_condition,value\n"
                "source_time_coordinate,,NaN\n",
                encoding="utf-8",
            )
            bad_out = Path(tmp) / "out_bad"
            with self.assertRaisesRegex(InputError, "Nonfinite"):
                gra.niche_relaxation_benchmark(bad_out, guo_profile_csv=bad_csv)
            self.assertFalse(bad_out.exists())

            target = Path(tmp) / "real.csv"
            target.write_text("column_role,source_condition,value\n", encoding="utf-8")
            link = Path(tmp) / "link.csv"
            os.symlink(target, link)
            with self.assertRaisesRegex(InputError, "non-symlink"):
                gra.analyze_guo_profile_csv(link)

    @requires_local_evidence("guo-niche-audit-2026-10-10-v12")
    def test_opt_in_local_guo_2026_profile_fit_and_disclosures(self):
        guo_csv = ROOT / "artifacts/guo-niche-audit-2026-10-10-v12/profile_cells.csv"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "guo-bench"
            rec = gra.niche_relaxation_benchmark(out, guo_profile_csv=guo_csv)
            checked = verify_bundle(out, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("guo_2026_constitutive_fits.csv", rec["outputs"])

            rep = json.loads((out / "niche_relaxation_report.json").read_bytes())
            self.assertTrue(rep["opt_in_guo_profile_supplied"])
            guo = rep["opt_in_guo_2026_profile_fit"]
            disc = guo["explicit_data_disclosures"]
            self.assertEqual(disc["curves_per_condition"], 1)
            self.assertTrue(disc["missing_zero_time_row"])
            self.assertEqual(disc["first_recorded_time_s"], 5.0)
            self.assertEqual(disc["non_monotonic_upward_jumps_by_condition"], {"40-MG": 49, "40-MGN": 30, "40-MGT": 78})
            self.assertFalse(disc["smoothing_or_deletion_applied"])
            self.assertIn("CC BY-NC-ND 4.0", guo["license_and_non_redistribution"])

            # KWW stretched exponential beats single-exponential SLS on all 3 hydrogels
            for cond in ("40-MG", "40-MGN", "40-MGT"):
                cd = guo["conditions"][cond]
                self.assertEqual(cd["n_points"], 200)
                self.assertEqual(cd["constitutive_fits_on_t_rel"]["best_by_bic"], "KWW_StretchedExponential")
                ms = cd["constitutive_fits_on_t_rel"]["models"]
                self.assertLess(ms["KWW_StretchedExponential"]["rmse"], ms["SLS_Zener"]["rmse"])
                # Hold-window truncation reproduces 5.5x-11.5x shift matching Guo Fig 4D vs Sup 10J (~8.4x-8.9x)
                shift = cd["hold_window_prediction_from_KWW"]["shift_ratio_long_over_window_end_t50"]
                self.assertGreater(shift, 5.5)
                self.assertLess(shift, 12.0)

            # Verify zero host path leaked into bundle when opt-in local CSV is supplied
            for path in sorted(out.iterdir()):
                if path.is_file():
                    self.assertNotIn(str(ROOT).encode("utf-8"), path.read_bytes(), path.name)

            with (out / "guo_2026_constitutive_fits.csv").open(encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 12)  # 3 conditions x 4 models


if __name__ == "__main__":
    unittest.main()
