"""Tests for Module 1B: Viscoelastic/poroelastic niche mechanics & Guo (2026) hold-window benchmark (D29)."""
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
    VerificationGateError,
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

try:
    from tests.host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak
except ModuleNotFoundError:
    from host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak


class NicheMechanicsPhysicsTests(unittest.TestCase):
    """Fast pure-stdlib physics solver, convolution convergence, and hold-window tests."""

    def test_bundle_kind_registration_is_dimensional_not_dimensionless(self):
        self.assertIn(gra.RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(gra.RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertIn(gra.RESULT_KIND, EMPIRICAL_BENCHMARK_BUNDLE_KINDS)
        self.assertNotIn(gra.RESULT_KIND, SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS)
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

        # 3. KWW numerical convergence (endpoint_power=3 removes u=0 derivative singularity -> O(h^4)!)
        kww_kernel = lambda u: 1.0 if u <= 0.0 else 0.05 + 0.95 * math.exp(-((u / 130.0) ** 0.6))
        kww_conv = nm.verify_ramp_convolution_convergence(
            kww_kernel, t_hold, 4.0, subinterval_counts=(8, 16, 32, 64), endpoint_power=3
        )
        kww_errs = [lv["max_abs_error"] for lv in kww_conv["levels"]]
        for prev_e, cur_e in zip(kww_errs, kww_errs[1:]):
            self.assertLess(cur_e, prev_e)
        self.assertGreater(kww_conv["levels"][1]["refinement_ratio"], 14.0)
        self.assertLess(kww_errs[-1], 1e-8)

        # Extreme weakly singular KWW (beta=0.1) achieves < 1e-6 error with endpoint_power=3
        kww01 = lambda u: 1.0 if u <= 0.0 else 0.05 + 0.95 * math.exp(-((u / 130.0) ** 0.1))
        v64 = nm.boltzmann_ramp_hold_numerical(kww01, [0.0, 1.0, 4.0, 40.0], 4.0, n_subintervals=64, endpoint_power=3)
        v1024 = nm.boltzmann_ramp_hold_numerical(kww01, [0.0, 1.0, 4.0, 40.0], 4.0, n_subintervals=1024, endpoint_power=3)
        self.assertLess(max(abs(a - b) for a, b in zip(v64, v1024)), 1e-6)

    def test_poroelastic_scaling_and_kernel_boundaries(self):
        self.assertAlmostEqual(nm.poroelastic_timescale_s(10e-6, 1e-11), 10.0, places=12)
        self.assertAlmostEqual(nm.poroelastic_scaling_ratio(400e-6, 10e-6), 1600.0, places=12)
        curve = nm.poroelastic_relaxation([0.0, 1.0, 10.0, 100.0, 1000.0], 0.1, 100.0)
        self.assertEqual(curve[0], 1.0)
        self.assertGreater(curve[0], curve[1])
        self.assertGreater(curve[1], curve[2])
        self.assertAlmostEqual(curve[-1], 0.1, delta=1e-6)

        # Exact Fickian spherical diffusion matches high-order modal sum to < 1e-13 across [1e-5, 0.5]
        for xi in (1e-5, 1e-4, 1e-3, 1e-2, 0.049, 0.05, 0.1, 0.5):
            ref = (6.0 / (math.pi * math.pi)) * sum(
                math.exp(-n * n * math.pi * math.pi * xi) / (n * n)
                for n in range(1, 20001)
                if n * n * math.pi * math.pi * xi < 700.0
            )
            self.assertAlmostEqual(nm.poroelastic_relaxation([xi], 0.0, 1.0)[0], ref, delta=1e-13)

        # Sub-second poroelastic timescale (tau=0.5s) is recovered cleanly without 1.0s clamping
        t_fast = [0.0, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0]
        y_fast = nm.poroelastic_relaxation(t_fast, 0.12, 0.5)
        fit_fast = nm.fit_poroelastic_to_curve(t_fast, y_fast)
        self.assertAlmostEqual(fit_fast["tau_poro_s"], 0.5, delta=1e-4)
        self.assertLess(fit_fast["rmse"], 1e-6)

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
            nm.boltzmann_ramp_hold_numerical(lambda u: float("nan") if u > 5.0 else 1.0, [0.0, 10.0], 4.0)
        from wombmodels.physics import _fitting
        x_opt = _fitting._golden_section_1d(
            lambda x: float("nan") if x < 0.2 else ((x - 3.5) ** 2), 0.0, 10.0, n_grid=40, n_iter=30
        )
        self.assertAlmostEqual(x_opt, 3.5, delta=1e-4)
        with self.assertRaises(InputError):
            nm.sls_relaxation([5.0, 1.0], 0.1, 10.0)
        with self.assertRaises(InputError):
            nm.kww_relaxation([0.0, 1.0], 0.1, 10.0, beta=1.5)
        with self.assertRaises(InputError):
            nm.poroelastic_timescale_s(0.0, 1e-11)
        with self.assertRaises(InputError):
            nm.boltzmann_ramp_hold_numerical(lambda u: 1.0, [0.0, 1.0], 4.0, n_subintervals=5)
        with self.assertRaises(InputError):
            nm.fit_sls_to_curve([0.0, 1.0, 2.0, 3.0], [1.0, 0.8, 0.6])
        with self.assertRaises(InputError):
            nm.fit_sls_to_curve([0.0, 1.0, 2.0, 3.0], [1.0, float("nan"), 0.6, 0.5])
        with self.assertRaises(InputError):
            nm.fit_kww_to_curve([0.0, 1.0, 2.0, 3.0], [1.0, float("inf"), 0.6, 0.5])
        with self.assertRaises(InputError):
            nm.fit_prony2_to_curve([0.0, 1.0, 2.0, 3.0, 4.0], [1.0, float("nan"), 0.6, 0.5, 0.4])
        with self.assertRaises(InputError):
            nm.evaluate_hold_window_confound(lambda u: 1.0, t_ramp_s=0.0)
        # Bool and validation edge cases across public physics APIs
        with self.assertRaises(InputError):
            nm.sls_relaxation([0.0, 1.0], False, 10.0)
        with self.assertRaises(InputError):
            nm.prony2_relaxation([0.0, 1.0], 0.1, True, 10.0, 20.0)
        with self.assertRaises(InputError):
            nm.kww_relaxation([0.0, 1.0], 0.1, 10.0, True)
        with self.assertRaises(InputError):
            nm.poroelastic_timescale_s(True, 1e-11)
        with self.assertRaises(InputError):
            nm.poroelastic_scaling_ratio(10.0, True)
        with self.assertRaises(InputError):
            nm.aicc_bic(True, 10, 2)
        with self.assertRaises(InputError):
            nm.boltzmann_ramp_hold_analytic_prony([0.0, 1.0], 4.0, 0.1, (0.9,), (0.0,))
        with self.assertRaises(InputError):
            nm.verify_ramp_convolution_convergence(lambda u: 1.0, [0.0, 1.0], 4.0, subinterval_counts=())
        with self.assertRaises(InputError):
            nm.verify_ramp_convolution_convergence(lambda u: 1.0, [0.0, 1.0], 4.0, analytic_reference=[1.0])
        with self.assertRaises(InputError):
            nm.fit_sls_to_curve([0.0, 1.0, 2.0, 3.0], [1e200, 0.8, 0.6, 0.5])

    def test_temporal_block_cv_fold_floor_and_model_selection(self):
        # n_blocks=2 with n=8 or n=9 must fail upfront before fitting (would leave < 5 training points in a fold)
        for bad_n in (8, 9):
            t_bad = [float(i) for i in range(bad_n)]
            y_bad = nm.sls_relaxation(t_bad, 0.1, 15.0)
            with self.assertRaises(InputError):
                nm.temporal_block_cv(t_bad, y_bad, n_blocks=2)

        # n_blocks=2 with n=10 succeeds with 5 train / 5 test per fold
        t10 = [float(i * 10) for i in range(10)]
        y10 = nm.sls_relaxation(t10, 0.15, 60.0)
        cv2 = nm.temporal_block_cv(t10, y10, n_blocks=2)
        self.assertEqual(cv2["n_blocks"], 2)
        self.assertEqual(len(cv2["folds"]), 2)
        self.assertLess(cv2["overall_cv_rmse"]["SLS_Zener"], 1e-4)

        # 4-block CV on a synthetic KWW curve selects KWW cleanly
        t24 = [float(i * 25) for i in range(24)]
        y_kww = nm.kww_relaxation(t24, 0.05, 140.0, 0.58)
        cv4 = nm.temporal_block_cv(t24, y_kww, n_blocks=4)
        self.assertEqual(cv4["best_by_temporal_block_cv"], "KWW_StretchedExponential")
        self.assertLess(cv4["overall_cv_rmse"]["KWW_StretchedExponential"], 1e-3)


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

        self.assertEqual(self.receipt["metadata"]["developmental_stage"], gra._DEVELOPMENTAL_STAGE)
        syn = self.report["clean_checkout_benchmark"]
        # All 4 constitutive models recovered accurately (parameters + BIC)
        self.assertEqual(len(syn["synthetic_recovery"]), 4)
        for case in syn["synthetic_recovery"]:
            self.assertEqual(case["best_by_bic"], case["expected_model"], case)
            self.assertLess(case["expected_model_rmse"], 1e-4, case)
            for pname, truth_val in case["truth"].items():
                rec_val = case["recovered_params"][pname]
                self.assertAlmostEqual(
                    rec_val,
                    truth_val,
                    delta=max(1e-2, 0.02 * abs(truth_val)),
                    msg=f"{case['case_id']} param {pname}: {rec_val} vs {truth_val}",
                )

        # Verify CSV headers & row counts on clean-checkout tables
        with (self.out / "hold_window_comparison.csv").open(encoding="utf-8", newline="") as fh:
            hw_reader = csv.DictReader(fh)
            self.assertEqual(tuple(hw_reader.fieldnames), gra.HOLD_WINDOW_COLUMNS)
            hw_rows = list(hw_reader)
        self.assertEqual(len(hw_rows), 4)
        with (self.out / "ramp_convolution_convergence.csv").open(encoding="utf-8", newline="") as fh:
            conv_reader = csv.DictReader(fh)
            self.assertEqual(tuple(conv_reader.fieldnames), gra.RAMP_CONVERGENCE_COLUMNS)
            conv_rows = list(conv_reader)
        self.assertEqual(len(conv_rows), 10)  # 2 kernels x 5 refinement levels

        # Byte-identical determinism check
        with tempfile.TemporaryDirectory() as tmp:
            replay = Path(tmp) / "bench1b_replay"
            gra.niche_relaxation_benchmark(replay)
            for fname in sorted(self.receipt["outputs"]) + ["receipt.json"]:
                self.assertEqual((self.out / fname).read_bytes(), (replay / fname).read_bytes(), fname)

        # Poroelastic scaling ratios exceed observed ~8.44x by 2+ orders of magnitude
        mb = syn["mechanism_b_poroelastic_scaling"]
        self.assertAlmostEqual(mb["observed_40mg_rheo_over_nano_shift_ratio"], 78.352 / 9.280, places=3)
        self.assertGreater(mb["predicted_poroelastic_ratio_gap_vs_indent"]["min_gap300um_over_L15um"], 350.0)
        self.assertGreater(mb["predicted_poroelastic_ratio_plate_radius_vs_indent"]["min_R12500um_over_L15um"], 5e5)

        # No host paths leaked in any bundle file & Wave B REPORT.md gate summary + bullets
        for path in sorted(self.out.iterdir()):
            if path.is_file():
                _assert_no_host_path_leak(
                    self, path.read_bytes(), ROOT, Path(self.temp.name), label=path.name
                )
        md = (self.out / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn("all_verification_gates_passed = True", md)
        for chk in self.report["verification_suite"]["checks"]:
            self.assertIn(f"- Gate `{chk['case']}`: `passed=True`", md)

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
            try:
                link.symlink_to(target)
            except (OSError, NotImplementedError):
                pass
            else:
                with self.assertRaisesRegex(InputError, "non-symlink"):
                    gra.analyze_guo_profile_csv(link)

            # Unrecognized column_role rejected BEFORE parsing non-numeric value
            bad_role = Path(tmp) / "bad_role.csv"
            bad_role.write_text(
                "column_role,source_condition,value\n"
                "unknown_role,40-MG,not-a-float\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "Unrecognized column_role"):
                gra.analyze_guo_profile_csv(bad_role)

            # Invalid UTF-8, embedded NUL, truncated row, and duplicate/non-increasing timestamps rejected with InputError
            bad_utf8 = Path(tmp) / "bad_utf8.csv"
            bad_utf8.write_bytes(b"\xff\xfe\x00bad")
            with self.assertRaisesRegex(InputError, "valid UTF-8"):
                gra.analyze_guo_profile_csv(bad_utf8)

            nul_csv = Path(tmp) / "nul.csv"
            nul_csv.write_bytes(b"column_role,source_condition,value\nsource_time_coordinate,,1\x00\n")
            with self.assertRaisesRegex(InputError, "embedded NUL"):
                gra.analyze_guo_profile_csv(nul_csv)

            from wombmodels.benchmarks import _io
            art_file = Path(tmp) / "artifacts"
            art_file.write_text("x", encoding="utf-8")
            self.assertFalse(_io.is_under_artifacts_dir(art_file))

            trunc_csv = Path(tmp) / "trunc.csv"
            trunc_csv.write_text("column_role,source_condition,value\nsource_time_coordinate\n", encoding="utf-8")
            with self.assertRaisesRegex(InputError, "Truncated CSV row"):
                gra.analyze_guo_profile_csv(trunc_csv)

            dup_csv = Path(tmp) / "dup_t.csv"
            dup_lines = ["column_role,source_condition,value"]
            for t in [5.0, 5.0] + [10.0 + i * 5.0 for i in range(20)]:
                dup_lines.append(f"source_time_coordinate,,{t}")
            for i in range(22):
                dup_lines.append(f"source_response_profile,40-MG,{1.0 - 0.01 * i}")
            dup_csv.write_text("\n".join(dup_lines) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(InputError, "strictly increasing"):
                gra.analyze_guo_profile_csv(dup_csv)

            # Slow/non-crossing custom condition routed through CLI with strict verification & zero host-path leak
            slow_csv = Path(tmp) / "custom_slow.csv"
            slow_lines = ["column_role,source_condition,value"]
            for i in range(24):
                slow_lines.append(f"source_time_coordinate,,{5.0 + 5.0 * i}")
            for i in range(24):
                slow_lines.append(f"source_response_profile,CUSTOM-SLOW,{0.95 - 0.001 * i}")
            slow_csv.write_text("\n".join(slow_lines) + "\n", encoding="utf-8")
            slow_out = Path(tmp) / "out_slow"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_slow = main([
                    "niche-relaxation-benchmark",
                    "--guo-profile", str(slow_csv),
                    "--out", str(slow_out),
                ])
            self.assertEqual(rc_slow, 0)
            slow_checked = verify_bundle(slow_out, strict=True)
            self.assertTrue(slow_checked["bytes_verified"], slow_checked["errors"])
            slow_md = (slow_out / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("`CUSTOM-SLOW`", slow_md)
            self.assertIn("n/a", slow_md)
            slow_plan = json.loads((slow_out / "reproduction_plan.json").read_bytes())
            self.assertIn("--guo-profile", slow_plan["command"])
            self.assertIn("external opt-in local CSV (not bundled)", slow_plan["inputs"])
            for p in sorted(slow_out.iterdir()):
                if p.is_file():
                    _assert_no_host_path_leak(self, p.read_bytes(), ROOT, Path(tmp), label=p.name)

            # Verification gate failure publishes diagnostic bundle and raises VerificationGateError
            real_conv = nm.verify_ramp_convolution_convergence

            def _bad_conv(*args, **kwargs):
                res = real_conv(*args, **kwargs)
                if kwargs.get("analytic_reference") is not None:
                    res["finest_max_abs_error"] = 1.0
                return res

            gate_fail_out = Path(tmp) / "niche_gate_fail"
            with mock.patch.object(nm, "verify_ramp_convolution_convergence", side_effect=_bad_conv):
                with self.assertRaises(VerificationGateError):
                    gra.niche_relaxation_benchmark(gate_fail_out)
            self.assertTrue((gate_fail_out / "niche_relaxation_report.json").is_file())
            self.assertIn("all_verification_gates_passed = False", (gate_fail_out / "REPORT.md").read_text(encoding="utf-8"))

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
            self.assertTrue(rep["artifacts_directory_consulted"])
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
                    _assert_no_host_path_leak(self, path.read_bytes(), ROOT, Path(tmp), label=path.name)

            with (out / "guo_2026_constitutive_fits.csv").open(encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 12)  # 3 conditions x 4 models


if __name__ == "__main__":
    unittest.main()
