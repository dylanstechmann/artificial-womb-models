"""Tests for Benchmark 2A: Ex-vivo human placental transport & partial-identifiability suite (D29)."""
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
from unittest import mock

from local_evidence import requires_local_evidence
from wombmodels.artifacts import (
    DIMENSIONAL_BUNDLE_KINDS,
    EMPIRICAL_BENCHMARK_BUNDLE_KINDS,
    SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS,
    InputError,
    TrackedInputMissingError,
    VerificationGateError,
)
from wombmodels.benchmarks import placental_transport as pt
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main

ROOT = Path(__file__).resolve().parents[1]

try:
    from tests.host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak
except ModuleNotFoundError:
    from host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak


class PlacentalTransportSolverTests(unittest.TestCase):
    """Fast unit tests for synthetic recovery, ODE accuracy, ridge flatness, and mass balance."""

    def test_bundle_kind_registration_is_dimensional_not_dimensionless(self):
        self.assertIn(pt.RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(pt.RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertIn(pt.RESULT_KIND, EMPIRICAL_BENCHMARK_BUNDLE_KINDS)
        self.assertNotIn(pt.RESULT_KIND, SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS)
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

        # Zero-rate & degenerate exact boundary branches vs RK4 (incl. M1 k_tm=0, k_fm=0, k_mf>0 and M1+loss k_mf=0 degenerate root)
        for args in (
            (100.0, 0.004, 0.006, 0.05, 0.0, 0.01, 2.0),
            (100.0, 0.0, 0.006, 0.05, 0.10, 0.01, 5.0),
            (100.0, 0.0, 0.01, 1e-14, 1e-14, 1e-14, 5.0),
            (100.0, 0.004, 0.0, 0.05, 0.10, 0.01, 5.0),
            (100.0, 0.01, 0.0, 0.05, 1e-14, 0.02, 50.0),
            (100.0, 1e-9, 1e-9, 1e-3, 10.0, 0.01, 0.0),
        ):
            cm_b, cf_b, xt_b = pt.solve_closed_m1_loss(times, *args)
            cm_br, cf_br, xt_br = pt.solve_closed_m1_loss_rk4(times, *args)
            self.assertEqual(cm_b[0], args[0])
            self.assertEqual(cf_b[0], args[6])
            self.assertEqual(xt_b[0], 0.0)
            self.assertLess(max(abs(a - b) for a, b in zip(cm_b + cf_b + xt_b, cm_br + cf_br + xt_br)), 1e-7)

        # Direct M1 boundary branches: k_tm=0, k_fm=0, k_mf>0 AND tiny k_fm=1e-14 with c_f0=50 (no cancellation!)
        for m1_args in (
            (100.0, 0.01, 0.0, 0.05, 0.0, 20.0),
            (100.0, 0.01, 1e-14, 0.05, 0.10, 50.0),
        ):
            cm_m1, cf_m1, xt_m1 = pt.solve_closed_m1(times, *m1_args)
            cm_r1, cf_r1, xt_r1 = pt.solve_closed_m1_loss_rk4(
                times, m1_args[0], m1_args[1], m1_args[2], m1_args[3], m1_args[4], 0.0, m1_args[5]
            )
            self.assertLess(max(abs(a - b) for a, b in zip(cm_m1 + cf_m1 + xt_m1, cm_r1 + cf_r1 + xt_r1)), 1e-7)

        # Huge rates (>= 1e154) must not overflow sqrt(k_mt * k_tm); stiff RK4 fails closed cleanly
        cm_h, cf_h, xt_h = pt.solve_closed_m1_loss([0.0, 1.0], 100.0, 1e160, 1e160, 1e160, 1e160, 1e160, 0.0)
        self.assertTrue(all(math.isfinite(v) for v in cm_h + cf_h + xt_h))
        with self.assertRaisesRegex(InputError, "stability bound"):
            pt.solve_closed_m1_loss_rk4([0.0, 100.0], 100.0, 1e4, 1e4, 1e4, 1e4, 1e4, 0.0)

        # Exact t=0 non-negativity (no -1e-15 cancellation dust) and invalid solver inputs rejected
        _, cf_zero, xt_zero = pt.solve_closed_m1(times, 100.0, 0.005, 0.005, 0.08, 0.20)
        self.assertEqual(cf_zero[0], 0.0)
        self.assertEqual(xt_zero[0], 0.0)
        with self.assertRaises(InputError):
            pt.solve_closed_m1_loss([-1.0, 5.0], 100.0, 0.004, 0.006, 0.05, 0.1, 0.01)
        with self.assertRaises(InputError):
            pt.solve_closed_m1_loss(times, 100.0, 0.004, 0.006, -0.05, 0.1, 0.01)
        with self.assertRaises(InputError):
            pt.fit_open_circuit_single_exp([5.0, 10.0], [0.1])
        with self.assertRaises(InputError):
            pt.fit_open_circuit_two_stage([5.0, 10.0], [0.1], tau_hyd=2.0)
        with self.assertRaises(InputError):
            pt.fit_open_circuit_single_exp([5.0, 10.0], [0.1, float("nan")])
        with self.assertRaises(InputError):
            pt.fit_closed_circuit_models(times[:5], [1e200] * 5, [0.0] * 5)
        with self.assertRaises(InputError):
            pt.fit_closed_circuit_models(times[:5], [100.0] * 5, [0.0] * 5, r_bounds=(True, 2.5))
        with self.assertRaisesRegex(InputError, "M2_irreversible_loss"):
            pt.trace_profile_likelihood_ridge(times[:5], [100.0] * 5, [0.0] * 5, (1.0,), mode="bad_mode")
        # Extreme finite rates/concentrations that overflow intermediate ODE parameters must fail closed (never NaN)
        for bad_call in (
            lambda: pt.solve_closed_m0([0.0, 1.0], 100.0, 1e308, 1e308, 0.0),
            lambda: pt.solve_closed_m1([0.0, 1.0], 100.0, 1e308, 1e308, 1e308, 1e308, 0.0),
            lambda: pt.solve_closed_m2([0.0, 1.0], 100.0, 1e308, 1e308, 1e308, 0.0),
            lambda: pt.solve_closed_m1_loss([0.0, 1.0], 100.0, 1e308, 1e308, 1e308, 0.0, 1e308, 0.0),
            lambda: pt.solve_closed_m1_loss([0.0, 1.0], 100.0, 1e308, 0.0, 1e308, 1e308, 1e308, 10.0),
            lambda: pt.solve_closed_m1_loss([0.0, 1.0], 100.0, 0.0, 1.0, 1e308, 1e308, 1e308, 10.0),
            lambda: pt.solve_closed_m1_loss([0.0, 1.0], 1e200, 1e200, 1e-14, 0.01, 0.01, 0.01, 1e250),
        ):
            with self.assertRaises(InputError):
                bad_call()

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
        # Strict nesting invariant: M1 nests both M0 and M2 (as k_tm -> 0), with explicit fallback & K_tissue=None at irreversible limit
        self.assertLessEqual(
            res2["models"]["M1_reversible_tissue"]["sse"],
            res2["models"]["M2_irreversible_loss"]["sse"] + 1e-9,
        )
        if res2["models"]["M1_reversible_tissue"]["boundary_fallback"] == "M2_irreversible_limit":
            self.assertIsNone(res2["models"]["M1_reversible_tissue"]["K_tissue_equiv"])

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
        # Verify profile_delta_nll properties and strict 3-mode nesting (M1_tissue_plus_loss <= M1 <= M2) for both fit_c_f0 modes
        n_obs = 2 * len(times)
        min_sse = max(min(row["sse"] for row in ridge), 1e-18)
        self.assertAlmostEqual(min(row["profile_delta_nll"] for row in ridge), 0.0, places=12)
        for row in ridge:
            expected_dnll = 0.5 * n_obs * math.log(max(row["sse"], 1e-18) / min_sse)
            self.assertAlmostEqual(row["profile_delta_nll"], expected_dnll, places=10)
        for fit_cf0 in (False, True):
            r_grid = (0.75, 1.0, 1.5, 2.5)
            r_m2 = pt.trace_profile_likelihood_ridge(times, cm, cf, r_grid, mode="M2_irreversible_loss", fit_c_f0=fit_cf0)
            r_m1 = pt.trace_profile_likelihood_ridge(times, cm, cf, r_grid, mode="M1_reversible_tissue", fit_c_f0=fit_cf0)
            r_m1l = pt.trace_profile_likelihood_ridge(times, cm, cf, r_grid, mode="M1_tissue_plus_loss", fit_c_f0=fit_cf0)
            for a, b, c in zip(r_m2, r_m1, r_m1l):
                self.assertLessEqual(c["sse"], b["sse"] + 1e-9, (fit_cf0, a["r_vm_over_vf"]))
                self.assertLessEqual(b["sse"], a["sse"] + 1e-9, (fit_cf0, a["r_vm_over_vf"]))
        # Sub-floor k_tm trapping curve: whenever ktm_at_lower_bound is True, K_tissue_equiv & distribution_capacity_proxy MUST be None
        ts_slow = [0.0, 15.0, 30.0, 60.0, 120.0, 180.0, 360.0]
        cm_slow, cf_slow, _ = pt.solve_closed_m1_loss(ts_slow, 1000.0, 0.004, 0.008, 0.03, 4e-7, 0.005, 0.0)
        for mode_s in ("M1_reversible_tissue", "M1_tissue_plus_loss"):
            for row in pt.trace_profile_likelihood_ridge(ts_slow, cm_slow, cf_slow, (0.5, 1.0, 2.0), mode=mode_s):
                if row["ktm_at_lower_bound"]:
                    self.assertIsNone(row["K_tissue_equiv"])
                    self.assertIsNone(row["distribution_capacity_proxy"])

    def test_minimal_six_column_mandelbrot_csv_and_present_status_fail_closed(self):
        times = [0.0, 15.0, 30.0, 60.0, 120.0, 180.0]
        dtg_m, dtg_f = pt.solve_closed_m2(times, 2000.0, 0.0012, 0.0012, 0.0008)
        ap_m, ap_f = pt.solve_closed_m0(times, 50.0, 0.01, 0.01)
        header_6col = (
            "perfusion_label,measurement_time_min_numeric,dtg_maternal_ng_ml_value_numeric,"
            "dtg_fetal_ng_ml_value_numeric,antipyrine_maternal_mg_l_value_numeric,"
            "antipyrine_fetal_mg_l_value_numeric\n"
        )
        rows_6col = [
            f"Placenta 1,{t},{cm:.4f},{cf:.4f},{am:.4f},{af:.4f}\n"
            for t, cm, cf, am, af in zip(times, dtg_m, dtg_f, ap_m, ap_f)
        ]

        with tempfile.TemporaryDirectory() as tmp:
            csv_6col = Path(tmp) / "mandelbrot_6col.csv"
            csv_6col.write_text(header_6col + "".join(rows_6col), encoding="utf-8")
            res = pt.analyze_mandelbrot_closed_circuit(csv_6col)
            self.assertEqual(res["total_csv_rows"], len(times))
            self.assertEqual(len(res["per_placenta_fits"]), 1)
            self.assertEqual(res["per_placenta_fits"][0]["placenta_label"], "Placenta 1")

            # Including dtg_*_measurement_status with "source_blank" or "" must still fail closed.
            header_with_status = (
                "perfusion_label,measurement_time_min_numeric,dtg_maternal_ng_ml_value_numeric,"
                "dtg_fetal_ng_ml_value_numeric,dtg_maternal_ng_ml_measurement_status,"
                "dtg_fetal_ng_ml_measurement_status,"
                "antipyrine_maternal_mg_l_value_numeric,antipyrine_fetal_mg_l_value_numeric\n"
            )
            for bad_status in ("source_blank", ""):
                with self.subTest(bad_status=bad_status):
                    bad_csv = Path(tmp) / f"mandelbrot_bad_status_{bad_status or 'empty'}.csv"
                    bad_rows = [
                        f"Placenta 1,{t},{cm:.4f},{cf:.4f},"
                        f"{bad_status if i == len(times) - 1 else 'reported_numeric'},"
                        f"reported_numeric,{am:.4f},{af:.4f}\n"
                        for i, (t, cm, cf, am, af) in enumerate(zip(times, dtg_m, dtg_f, ap_m, ap_f))
                    ]
                    bad_csv.write_text(header_with_status + "".join(bad_rows), encoding="utf-8")
                    with self.assertRaises(InputError):
                        pt.analyze_mandelbrot_closed_circuit(bad_csv)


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
                _assert_no_host_path_leak(
                    self, path.read_bytes(), ROOT, Path(self.temp.name), label=path.name
                )
        md = (self.out / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn("## Verification Gates", md)
        self.assertIn("all_verification_gates_passed=True", md)
        for ck in self.report["verification_suite"]["checks"]:
            self.assertIn(f"`{ck['case']}`: `passed=True`", md)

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
        # Exact fit & ridge nesting on Mandelbrot: M1 <= M2 <= M0 on every placenta and all 35/35 ridge points
        for pf in mb["per_placenta_fits"]:
            self.assertLessEqual(
                pf["models"]["M1_reversible_tissue"]["sse"],
                pf["models"]["M2_irreversible_loss"]["sse"] + 1e-9,
                pf["placenta_label"],
            )
            r_m2 = [r for r in mb["profile_likelihood_ridges"] if r["placenta_label"] == pf["placenta_label"] and r["model"] == "M2_irreversible_loss"]
            r_m1 = [r for r in mb["profile_likelihood_ridges"] if r["placenta_label"] == pf["placenta_label"] and r["model"] == "M1_reversible_tissue"]
            for a, b in zip(r_m2, r_m1):
                self.assertLessEqual(b["sse"], a["sse"] + 1e-9, (pf["placenta_label"], a["r_vm_over_vf"]))
                if b["ktm_at_lower_bound"]:
                    self.assertIsNone(b["K_tissue_equiv"])
                    self.assertIsNone(b["distribution_capacity_proxy"])
        # Verify strict M1_tissue_plus_loss <= M1_reversible_tissue <= M2 on Mandelbrot Placentas 1 & 4 (both fit_c_f0 modes)
        with (ROOT / pt.MANDELBROT_REL).open(encoding="utf-8", newline="") as fh:
            mb_raw_rows = list(csv.DictReader(fh))
        for target_lbl in ("Placenta 1", "Placenta 4"):
            pts = sorted(
                (r for r in mb_raw_rows if r["perfusion_label"].strip() == target_lbl),
                key=lambda r: float(r["measurement_time_min_numeric"]),
            )
            ts = [float(r["measurement_time_min_numeric"]) for r in pts]
            cm = [float(r["dtg_maternal_ng_ml_value_numeric"]) for r in pts]
            cf = [float(r["dtg_fetal_ng_ml_value_numeric"]) for r in pts]
            for fcf in (False, True):
                r2 = pt.trace_profile_likelihood_ridge(ts, cm, cf, pt.UNMEASURED_VOLUME_RATIO_GRID, mode="M2_irreversible_loss", fit_c_f0=fcf)
                if target_lbl == "Placenta 1":
                    r1 = pt.trace_profile_likelihood_ridge(
                        ts, cm, cf, pt.UNMEASURED_VOLUME_RATIO_GRID, mode="M1_reversible_tissue", fit_c_f0=fcf, _nested_reference=r2
                    )
                    r1l = pt.trace_profile_likelihood_ridge(
                        ts, cm, cf, pt.UNMEASURED_VOLUME_RATIO_GRID, mode="M1_tissue_plus_loss", fit_c_f0=fcf, _nested_reference=r1
                    )
                else:
                    # Standalone calls without _nested_reference must also enforce strict nesting
                    r1 = pt.trace_profile_likelihood_ridge(ts, cm, cf, pt.UNMEASURED_VOLUME_RATIO_GRID, mode="M1_reversible_tissue", fit_c_f0=fcf)
                    r1l = pt.trace_profile_likelihood_ridge(ts, cm, cf, pt.UNMEASURED_VOLUME_RATIO_GRID, mode="M1_tissue_plus_loss", fit_c_f0=fcf)
                for a, b, c in zip(r2, r1, r1l):
                    self.assertLessEqual(c["sse"], b["sse"] + 1e-9, (target_lbl, fcf, a["r_vm_over_vf"]))
                    self.assertLessEqual(b["sse"], a["sse"] + 1e-9, (target_lbl, fcf, a["r_vm_over_vf"]))
        # Placenta 1, 2, 3 exhibit razor-flat (< 2% RMSE spread) M2 non-identifiability ridges over r in [1.0, 2.5]
        by_lbl = {r["placenta_label"]: r for r in mb["ridge_summary"]["per_placenta_M2_ridge_r_1_to_2p5"]}
        for lbl in ("Placenta 1", "Placenta 2", "Placenta 3"):
            self.assertLess(by_lbl[lbl]["rmse_relative_spread_pct"], 2.0)
            self.assertGreater(by_lbl[lbl]["k_mf_fold_change_across_r_1_to_2p5"], 2.0)

        # Verify CSV schemas & row counts across all 4 published CSV tables
        with (self.out / "open_circuit_fits.csv").open(encoding="utf-8", newline="") as fh:
            open_reader = csv.DictReader(fh)
            self.assertEqual(tuple(open_reader.fieldnames), pt.OPEN_CIRCUIT_COLUMNS)
            open_csv = list(open_reader)
        self.assertEqual(len(open_csv), 8)
        self.assertEqual(sum(1 for r in open_csv if r["ap_tau_at_sampling_floor"] == "True"), 5)

        with (self.out / "closed_circuit_fits.csv").open(encoding="utf-8", newline="") as fh:
            closed_reader = csv.DictReader(fh)
            self.assertEqual(tuple(closed_reader.fieldnames), pt.CLOSED_CIRCUIT_COLUMNS)
            closed_csv = list(closed_reader)
        self.assertEqual(len(closed_csv), 24)  # (3 Eliesen + 5 Mandelbrot) * 3 models

        with (self.out / "profile_likelihood_ridges.csv").open(encoding="utf-8", newline="") as fh:
            ridge_reader = csv.DictReader(fh)
            self.assertEqual(tuple(ridge_reader.fieldnames), pt.RIDGE_COLUMNS)
            ridge_csv = list(ridge_reader)
        self.assertGreaterEqual(len(ridge_csv), 100)

        with (self.out / "ashley_mass_balance.csv").open(encoding="utf-8", newline="") as fh:
            ash_reader = csv.DictReader(fh)
            self.assertEqual(tuple(ash_reader.fieldnames), pt.ASHLEY_COLUMNS)
            ash_csv = list(ash_reader)
        self.assertEqual(len(ash_csv), 5)

    def test_byte_identical_determinism_and_clean_checkout_synthetic_mathiesen_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_replay = Path(tmp) / "bench2a_replay"
            pt.placental_transport_benchmark(ROOT, out_replay)
            for fname in sorted(self.receipt["outputs"]) + ["receipt.json"]:
                self.assertEqual((self.out / fname).read_bytes(), (out_replay / fname).read_bytes(), fname)

            # Synthetic --mathiesen CLI end-to-end test in clean checkout (artifacts_directory_consulted=False)
            syn_math = Path(tmp) / "synthetic_mathiesen.csv"
            ts = [2.0, 15.0, 30.0, 60.0, 120.0, 180.0, 240.0]
            lines = ["analyte,compartment,time_min,perfusion_id,antagonist,window_status,value_nM"]
            for pid, antag, kl, kfm in (
                ("1", "none", 0.04, 0.0012),
                ("2", "none", 0.038, 0.0011),
                ("3", "carbenoxolone", 0.022, 0.0022),
                ("4", "carbenoxolone", 0.024, 0.0021),
            ):
                cm_c, cf_c = pt.solve_closed_m2([t - 2.0 for t in ts], 500.0, kfm, kfm, kl, c_f0=10.0)
                lines.append(f"Cortisol,maternal,0.0,{pid},{antag},within_source_reported_ok_duration,500.0")
                for t, m_v, f_v in zip(ts, cm_c, cf_c):
                    lines.append(f"Cortisol,maternal,{t},{pid},{antag},within_source_reported_ok_duration,{m_v:.4f}")
                    lines.append(f"Cortisol,fetal,{t},{pid},{antag},within_source_reported_ok_duration,{f_v:.4f}")
                # Tryptophan including a cf0 > cm0 case on run 2
                cm0_t, cf0_t = (275.0, 890.0) if pid == "2" else (1000.0, 20.0)
                cm_t, cf_t = pt.solve_closed_m0([t - 2.0 for t in ts], cm0_t, 0.004, 0.004, c_f0=cf0_t)
                for t, m_v, f_v in zip(ts, cm_t, cf_t):
                    lines.append(f"Tryptophan,maternal,{t},{pid},{antag},within_source_reported_ok_duration,{m_v:.4f}")
                    lines.append(f"Tryptophan,fetal,{t},{pid},{antag},within_source_reported_ok_duration,{f_v:.4f}")
            # Include short run (< 5 pts), unmodeled analyte, blank cell, and outside-OK row
            for t in (2.0, 15.0, 30.0):
                lines.append(f"Cortisol,maternal,{t},10,carbenoxolone,within_source_reported_ok_duration,400.0")
                lines.append(f"Cortisol,fetal,{t},10,carbenoxolone,within_source_reported_ok_duration,20.0")
            lines.append("Cortisone,maternal,15.0,1,none,within_source_reported_ok_duration,50.0")
            lines.append("Cortisol,fetal,,1,none,within_source_reported_ok_duration,")
            lines.append("Cortisol,maternal,360.0,1,none,after_source_reported_ok_duration,10.0")
            # Unicode superscript perfusion_id (valid non-ASCII digits must not crash sorting)
            for t in ts:
                lines.append(f"Cortisol,maternal,{t},²,none,within_source_reported_ok_duration,400.0")
                lines.append(f"Cortisol,fetal,{t},²,none,within_source_reported_ok_duration,50.0")
            syn_math.write_text("\n".join(lines) + "\n", encoding="utf-8")

            out_m = Path(tmp) / "bench2a_math"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_m = main([
                    "placental-transport-benchmark",
                    "--root", str(ROOT),
                    "--mathiesen", str(syn_math),
                    "--out", str(out_m),
                ])
            self.assertEqual(rc_m, 0)
            checked_m = verify_bundle(out_m, strict=True)
            self.assertTrue(checked_m["bytes_verified"], checked_m["errors"])
            rep_m = json.loads((out_m / "placental_transport_report.json").read_bytes())
            self.assertTrue(rep_m["opt_in_mathiesen_supplied"])
            self.assertFalse(rep_m["artifacts_directory_consulted"])
            m_opt = rep_m["sub_benchmarks"]["2A_ii_closed_circuit"]["mathiesen_2020_optional"]
            acct = m_opt["row_accounting"]
            self.assertEqual(
                acct["fitted_paired_cells"] + acct["unpaired_cells_dropped_incl_t0"] + acct["excluded_run_cells_dropped"],
                acct["modeled_analytes_within_ok_numeric_rows"],
            )
            self.assertEqual(acct["unmodeled_analytes_within_ok_numeric_rows"], {"Cortisone": 1})
            self.assertTrue(any(e["perfusion_id"] == "10" for e in m_opt["excluded_runs"]))
            self.assertIsNotNone(m_opt["analytes"]["Cortisol"]["by_antagonist"]["none"]["lopo_cv"]["mean_rmse_M2"])
            tryp_r2 = next(r for r in m_opt["analytes"]["Tryptophan"]["per_run_fits"] if r["perfusion_id"] == "2")
            self.assertLess(abs(tryp_r2["models"]["M0_passive_2comp"]["c_m0"] - 275.0), 10.0)
            plan_m = json.loads((out_m / "reproduction_plan.json").read_bytes())
            self.assertIn("--mathiesen", plan_m["command"])
            self.assertIn("external opt-in local CSV (not bundled)", plan_m["inputs"])
            md_m = (out_m / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("within source-reported OK duration", md_m)
            self.assertIn("median `M2 k_fm", md_m)
            self.assertIn("run-10", md_m)
            for p in sorted(out_m.iterdir()):
                if p.is_file():
                    _assert_no_host_path_leak(self, p.read_bytes(), ROOT, Path(tmp), label=p.name)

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
            # Missing repository root raises TrackedInputMissingError
            with self.assertRaises(TrackedInputMissingError):
                pt.placental_transport_benchmark(Path(tmp) / "missing_root", Path(tmp) / "out_missing_root")

            # Verification gate failure publishes diagnostic bundle and raises VerificationGateError
            real_ashley = pt.analyze_ashley_mass_balance

            def _bad_ashley(*args, **kwargs):
                res = real_ashley(*args, **kwargs)
                res["conservation_closed_within_1e12"] = False
                res["max_conservation_abs_residual_pmol_min_g"] = 1.0
                return res

            gate_fail_out = Path(tmp) / "gate_fail_out"
            with mock.patch.object(pt, "analyze_ashley_mass_balance", side_effect=_bad_ashley):
                with self.assertRaises(VerificationGateError):
                    pt.placental_transport_benchmark(ROOT, gate_fail_out)
            self.assertTrue((gate_fail_out / "placental_transport_report.json").is_file())
            fail_md = (gate_fail_out / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("all_verification_gates_passed=False", fail_md)

            # Malformed Ashley JSON with broken mass conservation (> 1e-12) rejected
            bad_ash = Path(tmp) / "bad_ashley.json"
            data = json.loads((ROOT / pt.ASHLEY_REL).read_text(encoding="utf-8"))
            data["observations"][0]["observation"]["value"] += 0.01
            bad_ash.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "residual exceeds 1e-12"):
                pt.analyze_ashley_mass_balance(bad_ash)

            # Malformed Ashley JSON: null independent_unit.id and non-dict observation rejected
            bad_ash_id = Path(tmp) / "bad_ashley_id.json"
            data_id = json.loads((ROOT / pt.ASHLEY_REL).read_text(encoding="utf-8"))
            data_id["observations"][0]["independent_unit"]["id"] = None
            bad_ash_id.write_text(json.dumps(data_id), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "independent_unit.id"):
                pt.analyze_ashley_mass_balance(bad_ash_id)

            bad_ash_obs = Path(tmp) / "bad_ashley_obs.json"
            data_obs = json.loads((ROOT / pt.ASHLEY_REL).read_text(encoding="utf-8"))
            data_obs["observations"][0]["observation"] = "not-a-dict"
            bad_ash_obs.write_text(json.dumps(data_obs), encoding="utf-8")
            with self.assertRaisesRegex(InputError, "observation object"):
                pt.analyze_ashley_mass_balance(bad_ash_obs)

            # All-blank Faure Bardon CSV rejected
            blank_fb = Path(tmp) / "blank_fb.csv"
            blank_fb.write_text(
                "study_drug,source_placenta_label,analyte_group,measurement_field,"
                "time_value_lexeme,reported_cell_value_lexeme,value_status,source_cell\n"
                "letermovir,Placenta 1,study_drug,fetal_concentration,0,,source_blank,B5\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "zero reported"):
                pt.analyze_faure_bardon_open_circuit(blank_fb)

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

            # Symlinked input file and symlinked tracked directory escape rejected (Windows-safe guard)
            link_el = Path(tmp) / "link_eliesen.csv"
            try:
                link_el.symlink_to(ROOT / pt.ELIESEN_REL)
            except (OSError, NotImplementedError):
                pass
            else:
                with self.assertRaisesRegex(InputError, "non-symlink"):
                    pt.analyze_eliesen_closed_circuit(link_el)

            fake_repo = Path(tmp) / "fake_repo"
            (fake_repo / "config").mkdir(parents=True)
            try:
                (fake_repo / "config" / "observations").symlink_to(
                    ROOT / "config" / "observations", target_is_directory=True
                )
            except (OSError, NotImplementedError):
                pass
            else:
                with self.assertRaisesRegex(InputError, "Symlinked directory"):
                    pt.analyze_ashley_mass_balance(fake_repo / pt.ASHLEY_REL, repo_root=fake_repo)

            # Conflicting Mathiesen antagonist labels & unexpected compartment rejected
            bad_math_antag = Path(tmp) / "bad_math_antag.csv"
            bad_math_antag.write_text(
                "analyte,compartment,time_min,perfusion_id,antagonist,window_status,value_nM\n"
                "Cortisol,maternal,2,1,none,within_source_reported_ok_duration,100.0\n"
                "Cortisol,fetal,2,1,carbenoxolone,within_source_reported_ok_duration,10.0\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "Conflicting antagonist"):
                pt.analyze_mathiesen_optional(bad_math_antag)

            bad_math_comp = Path(tmp) / "bad_math_comp.csv"
            bad_math_comp.write_text(
                "analyte,compartment,time_min,perfusion_id,antagonist,window_status,value_nM\n"
                "Cortisol,tissue,2,1,none,within_source_reported_ok_duration,100.0\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "Unexpected compartment"):
                pt.analyze_mathiesen_optional(bad_math_comp)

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
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "bench2a-mathiesen"
            rec = pt.placental_transport_benchmark(ROOT, out, mathiesen_csv=mpath)
            checked = verify_bundle(out, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("closed_circuit_fits.csv", rec["outputs"])

            rep = json.loads((out / "placental_transport_report.json").read_bytes())
            self.assertTrue(rep["opt_in_mathiesen_supplied"])
            self.assertTrue(rep["artifacts_directory_consulted"])
            # Zero host path leaked when opt-in artifacts/ CSV is supplied
            for p in sorted(out.iterdir()):
                if p.is_file():
                    _assert_no_host_path_leak(self, p.read_bytes(), ROOT, Path(tmp), label=p.name)

            res = rep["sub_benchmarks"]["2A_ii_closed_circuit"]["mathiesen_2020_optional"]
            self.assertEqual(res["total_csv_rows"], 3190)
            acct = res["row_accounting"]
            self.assertEqual(acct["within_ok_total_rows"], 2700)
            self.assertEqual(acct["within_ok_numeric_rows"], 2529)
            self.assertEqual(
                acct["fitted_paired_cells"] + acct["unpaired_cells_dropped_incl_t0"] + acct["excluded_run_cells_dropped"],
                acct["modeled_analytes_within_ok_numeric_rows"],
            )
            self.assertTrue(any(e["perfusion_id"] == "10" for e in res["excluded_runs"]))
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
            # Stratified per-arm LOPO-CV populated for every arm with >= 2 runs
            for arm_stats in cort["by_antagonist"].values():
                self.assertIsNotNone(arm_stats["lopo_cv"]["mean_rmse_M2"])
            # Passive comparator Tryptophan: median k_loss == 0 in uninhibited 'none' runs, and run-2 c_m0 unpinned
            self.assertEqual(tryp["by_antagonist"]["none"]["median_M2_k_loss_per_min"], 0.0)
            tryp_r2 = next(r for r in tryp["per_run_fits"] if r["perfusion_id"] == "2")
            self.assertLess(tryp_r2["models"]["M0_passive_2comp"]["c_m0"], 350.0)
            self.assertIn("t_start_min", tryp_r2)
            self.assertIn("t_end_min", tryp_r2)
            # Strict nesting invariant across all 42 Mathiesen fits (M1 <= M2)
            for an in ("Cortisol", "Tryptophan"):
                for r in res["analytes"][an]["per_run_fits"]:
                    self.assertLessEqual(
                        r["models"]["M1_reversible_tissue"]["sse"],
                        r["models"]["M2_irreversible_loss"]["sse"] + 1e-6,
                        (an, r["perfusion_id"]),
                    )


if __name__ == "__main__":
    unittest.main()
