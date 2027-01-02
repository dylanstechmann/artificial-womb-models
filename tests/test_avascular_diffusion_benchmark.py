"""Tests for Module 2A: 1D coupled O2/Glucose/Lactate/CO2 reaction-diffusion PDE & Krogh-radius benchmark (D29)."""
from __future__ import annotations

import contextlib
import csv
import hashlib
import io
import json
import math
import shutil
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from local_evidence import requires_local_evidence
from wombmodels.artifacts import (
    DIMENSIONAL_BUNDLE_KINDS,
    EMPIRICAL_BENCHMARK_BUNDLE_KINDS,
    SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS,
    InputError,
    TrackedInputMissingError,
    VerificationGateError,
)
from wombmodels import bundle_verification as bv
from wombmodels.benchmarks import avascular_diffusion_audit as ada
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verification_receipt,
    verify_bundle,
)
from wombmodels.cli import main
from wombmodels.physics import _fitting
from wombmodels.physics import reaction_diffusion as rd

ROOT = Path(__file__).resolve().parents[1]

try:
    from tests.host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak
except ModuleNotFoundError:
    from host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak


class SharedLinearAlgebraTests(unittest.TestCase):
    """Tests for shared pure-stdlib symmetric_jacobi_eigen and solve_dense_linear in physics/_fitting.py."""

    def test_symmetric_jacobi_eigen_orthonormality_and_reconstruction(self):
        # 4x4 symmetric matrix with distinct and repeated/clustered spectrum
        a = [
            [4.0, 1.0, -2.0, 2.0],
            [1.0, 2.0, 0.0, 1.0],
            [-2.0, 0.0, 3.0, -2.0],
            [2.0, 1.0, -2.0, -1.0],
        ]
        vals, vecs = _fitting.symmetric_jacobi_eigen(a)
        self.assertEqual(len(vals), 4)
        # Sorted descending
        for i in range(3):
            self.assertGreaterEqual(vals[i], vals[i + 1])
        # Trace invariant
        self.assertAlmostEqual(sum(vals), sum(a[i][i] for i in range(4)), places=12)
        # V^T V == I and A V == V diag(vals)
        for i in range(4):
            for j in range(4):
                dot = sum(vecs[k][i] * vecs[k][j] for k in range(4))
                self.assertAlmostEqual(dot, 1.0 if i == j else 0.0, delta=1e-12)
                av_ij = sum(a[i][k] * vecs[k][j] for k in range(4))
                vl_ij = vecs[i][j] * vals[j]
                self.assertAlmostEqual(av_ij, vl_ij, delta=1e-11)

        # Edge cases: 1x1, zero matrix, repeated eigenvalues (identity), small-scale matrices
        v1, e1 = _fitting.symmetric_jacobi_eigen([[7.25]])
        self.assertEqual(v1, [7.25])
        self.assertEqual(e1, [[1.0]])
        vz, _ = _fitting.symmetric_jacobi_eigen([[0.0, 0.0], [0.0, 0.0]])
        self.assertEqual(vz, [0.0, 0.0])
        vi, _ = _fitting.symmetric_jacobi_eigen([[3.0, 0.0, 0.0], [0.0, 3.0, 0.0], [0.0, 0.0, 3.0]])
        for x in vi:
            self.assertAlmostEqual(x, 3.0, places=12)
        v_sm, e_sm = _fitting.symmetric_jacobi_eigen([[0.0, 1e-15], [1e-15, 0.0]])
        self.assertAlmostEqual(v_sm[0], 1e-15, delta=1e-28)
        self.assertAlmostEqual(v_sm[1], -1e-15, delta=1e-28)
        self.assertAlmostEqual(abs(e_sm[0][0]), math.sqrt(0.5), places=12)

    def test_solve_dense_linear_and_validation_guards(self):
        a = [[3.0, 2.0, -1.0], [2.0, -2.0, 4.0], [-1.0, 0.5, -1.0]]
        b = [1.0, -2.0, 0.0]
        x = _fitting.solve_dense_linear(a, b)
        self.assertAlmostEqual(x[0], 1.0, places=12)
        self.assertAlmostEqual(x[1], -2.0, places=12)
        self.assertAlmostEqual(x[2], -2.0, places=12)

        # Scale-invariant well-conditioned small linear solve succeeds; zero matrix rejected
        x_sm = _fitting.solve_dense_linear([[1e-15, 0.0], [0.0, 1e-15]], [2e-15, 3e-15])
        self.assertAlmostEqual(x_sm[0], 2.0, places=12)
        self.assertAlmostEqual(x_sm[1], 3.0, places=12)

        with self.assertRaises(InputError):
            _fitting.symmetric_jacobi_eigen([])
        with self.assertRaises(InputError):
            _fitting.symmetric_jacobi_eigen([[1.0, 2.0], [0.0, 1.0]])  # asymmetric
        with self.assertRaises(InputError):
            _fitting.symmetric_jacobi_eigen([[0.0, 1e-12], [0.0, 0.0]])  # small-scale asymmetric
        with self.assertRaises(InputError):
            _fitting.symmetric_jacobi_eigen([[1.0, float("nan")], [float("nan"), 1.0]])
        with self.assertRaises(InputError):
            _fitting.symmetric_jacobi_eigen([[True]])
        with self.assertRaises(InputError):
            _fitting.solve_dense_linear([[1.0, 2.0], [2.0, 4.0]], [3.0, 6.0])  # singular
        with self.assertRaises(InputError):
            _fitting.solve_dense_linear([[0.0, 0.0], [0.0, 0.0]], [0.0, 0.0])  # zero matrix
        with self.assertRaises(InputError):
            _fitting.solve_dense_linear([[1.0]], [1.0, 2.0])  # rhs mismatch


class ReactionDiffusionPhysicsTests(unittest.TestCase):
    """Fast pure-stdlib PDE physics, conservation, analytic, and transient tests."""

    def test_bundle_kind_registration_is_empirical_dimensional_not_dimensionless(self):
        self.assertIn(ada.RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(ada.RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertIn(ada.RESULT_KIND, EMPIRICAL_BENCHMARK_BUNDLE_KINDS)
        self.assertNotIn(ada.RESULT_KIND, SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS)
        self.assertNotIn(ada.RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)

    def test_gas_to_bath_5mbar_vs_counterfactual_6p5psi_and_davenport_ph(self):
        b5 = rd.gas_phase_to_bath(f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=22.2)
        self.assertAlmostEqual(b5.po2_mmHg, 150.50, delta=0.1)
        self.assertAlmostEqual(b5.c_o2_mM, 0.2032, delta=0.001)
        self.assertAlmostEqual(b5.ph_bath, 7.440, delta=0.005)

        b65 = rd.gas_phase_to_bath(
            f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=6.5 * rd.PSI_TO_MBAR, c_glc_mM=22.2
        )
        self.assertAlmostEqual(b65.ph_bath, 7.275, delta=0.005)
        self.assertGreater(b65.c_o2_mM, b5.c_o2_mM)

        # Davenport Newton exact bath equilibrium & strict monotonicity with lactate acidosis
        ph_eq, res_eq = rd.solve_davenport_ph(
            b5.c_co2_mM, 0.0, hco3_bath_mM=b5.hco3_bath_mM, ph_bath=b5.ph_bath, beta_nb_mM_per_pH=b5.beta_nb_mM_per_pH
        )
        self.assertAlmostEqual(ph_eq, b5.ph_bath, places=12)
        self.assertLess(res_eq, 1e-13)

        ph_lac10, res_10 = rd.solve_davenport_ph(
            b5.c_co2_mM * 1.4, 10.0, hco3_bath_mM=b5.hco3_bath_mM, ph_bath=b5.ph_bath, beta_nb_mM_per_pH=b5.beta_nb_mM_per_pH
        )
        self.assertLess(ph_lac10, 7.20)
        self.assertLess(res_10, 1e-13)
        ph_lac15, res_15 = rd.solve_davenport_ph(
            b5.c_co2_mM * 1.4, 15.0, hco3_bath_mM=b5.hco3_bath_mM, ph_bath=b5.ph_bath, beta_nb_mM_per_pH=b5.beta_nb_mM_per_pH
        )
        self.assertLess(ph_lac15, ph_lac10)
        self.assertLess(ph_lac15, 7.10)
        self.assertLess(res_15, 1e-13)

        # Negative/zero beta_NB rejected
        with self.assertRaises(InputError):
            rd.solve_davenport_ph(b5.c_co2_mM, 1.0, beta_nb_mM_per_pH=0.0)

    def test_coupled_steady_state_carbon_conservation_robin_annular_and_5000um(self):
        bath = rd.gas_phase_to_bath(f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=22.2)
        for beta_buf in (0.0, 0.5):
            kin = rd.kinetics_with_beta_buf(rd.METABOLIC_DEMAND_PRESETS["nominal"], beta_buf)
            # Solid sphere Dirichlet (small + extreme 5000 um)
            for r_um in (30.0, 300.0, 5000.0):
                sol = rd.solve_steady_state(r_outer_m=r_um * 1e-6, bath=bath, kinetics=kin, geometry=2, n_cells=32)
                self.assertTrue(sol["solver_diagnostics"]["converged"])
                self.assertLess(sol["carbon_conservation"]["total_surface_rel_residual"], 1e-12)
                self.assertLess(sol["carbon_conservation"]["interior_face_rel_residual"], 1e-12)
                self.assertGreaterEqual(sol["min_o2_mM"], 0.0)
                self.assertGreaterEqual(sol["min_glc_mM"], 0.0)
                # Total uptake exceeds interior-face flux under Dirichlet by -V_N * R_s(c_N)
                self.assertGreater(
                    sol["total_surface_fluxes_mol_per_s"]["o2_in"],
                    sol["interior_face_fluxes_mol_per_s"]["o2_in"],
                )

            # Robin BC on solid sphere
            sol_rob = rd.solve_steady_state(
                r_outer_m=250e-6, bath=bath, kinetics=kin, geometry=2, n_cells=24, bc_type="robin", k_mass_m_s=1e-4
            )
            self.assertLess(sol_rob["c_o2_mM"][-1], bath.c_o2_mM)
            self.assertLess(sol_rob["carbon_conservation"]["total_surface_rel_residual"], 1e-12)

            # Annular Krogh cylinder (r_c = 5 um, R_K = 65 um)
            sol_kr = rd.solve_steady_state(
                r_inner_m=5e-6, r_outer_m=65e-6, bath=bath, kinetics=kin, geometry=1, n_cells=24
            )
            self.assertTrue(sol_kr["annular_krogh"])
            self.assertLess(sol_kr["carbon_conservation"]["total_surface_rel_residual"], 1e-12)
            self.assertLess(sol_kr["c_o2_mM"][-1], sol_kr["c_o2_mM"][0])

    def test_find_critical_radius_upper_bound_precheck_and_transient_positivity(self):
        # Human physiological 5.5 mM glucose can never reach c_Lac >= 10 mM or pH <= 7.15 (beta_buf=0)
        hum_bath = rd.direct_po2_bath(po2_mmHg=17.9, pco2_mmHg=38.0, c_glc_mM=5.5, c_lac_mM=1.0)
        kin = rd.METABOLIC_DEMAND_PRESETS["nominal"]
        self.assertIsNone(
            rd.find_critical_radius(
                predicate=lambda s: s["max_lac_mM"] >= 10.0, bath=hum_bath, kinetics=kin, n_cells=16
            )
        )
        self.assertIsNone(
            rd.find_critical_radius(
                predicate=lambda s: s["min_ph"] <= 7.15, bath=hum_bath, kinetics=kin, n_cells=16
            )
        )
        r_o2 = rd.find_critical_radius(
            predicate=lambda s: s["min_o2_mM"] <= 0.005, bath=hum_bath, kinetics=kin, n_cells=16, tol_rel=5e-3
        )
        self.assertIsNotNone(r_o2)
        self.assertAlmostEqual(r_o2 * 1e6, 122.0, delta=3.0)

        # Backward Euler (theta=1.0) preserves strict positivity on a stiff anoxic step-down
        bath21 = rd.gas_phase_to_bath(f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=22.2)
        tr = rd.solve_transient(
            r_outer_m=600e-6, dt_s=5.0, n_steps=6, bath=bath21, kinetics=kin, geometry=2, n_cells=20, theta=1.0
        )
        self.assertGreaterEqual(tr["min_o2_ever_mM"], 0.0)
        self.assertGreaterEqual(tr["min_glc_ever_mM"], 0.0)
        self.assertLess(tr["center_o2_trace_mM"][-1], tr["center_o2_trace_mM"][0])

        # Robin mass-transfer resistance reduces critical O2 radius below Dirichlet limit
        r_dir = rd.find_critical_radii_four_thresholds(bath=bath21, kinetics_beta0=kin, n_cells=16, tol_rel=5e-3)
        r_rob = rd.find_critical_radii_four_thresholds(
            bath=bath21, kinetics_beta0=kin, n_cells=16, tol_rel=5e-3, bc_type="robin", k_mass_m_s=2e-5
        )
        self.assertLess(r_rob["r_o2_m"], r_dir["r_o2_m"])

    def test_steady_state_extreme_diffusivity_spread_converges(self):
        # H1 regression: symmetric extreme O2/Glc diffusivity at tiny and huge radii
        bath = rd.gas_phase_to_bath(f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=22.2)
        kin = rd.METABOLIC_DEMAND_PRESETS["nominal"]
        cases = ((1e-15, 300e-6), (1e-12, 5000e-6))
        for d_m2_s, r_outer_m in cases:
            sol = rd.solve_steady_state(
                r_outer_m=r_outer_m,
                bath=bath,
                kinetics=kin,
                diffusivities=rd.Diffusivities(d_o2_m2_s=d_m2_s, d_glc_m2_s=d_m2_s),
                geometry=2,
                n_cells=32,
            )
            diag = sol["solver_diagnostics"]
            self.assertTrue(diag["converged"], f"D={d_m2_s} r={r_outer_m}")
            self.assertIs(diag["accepted_best_iterate"], True, f"D={d_m2_s} r={r_outer_m}")
            self.assertEqual(
                diag["max_scaled_nonlinear_residual"],
                diag["best_scaled_nonlinear_residual"],
                f"D={d_m2_s} r={r_outer_m}",
            )
            self.assertLessEqual(diag["max_scaled_nonlinear_residual"], 1e-10, f"D={d_m2_s} r={r_outer_m}")

        # Deterministic stall boundary on the tiny-radius case: 16 iterations must raise, 17 must rescue.
        common = dict(
            r_outer_m=cases[0][1],
            bath=bath,
            kinetics=kin,
            diffusivities=rd.Diffusivities(d_o2_m2_s=cases[0][0], d_glc_m2_s=cases[0][0]),
            geometry=2,
            n_cells=32,
        )
        with self.assertRaises(InputError):
            rd.solve_steady_state(**common, max_iter=16)
        rescued = rd.solve_steady_state(**common, max_iter=17)
        diag = rescued["solver_diagnostics"]
        self.assertIs(diag["accepted_best_iterate"], True)
        self.assertEqual(diag["max_scaled_nonlinear_residual"], diag["best_scaled_nonlinear_residual"])
        self.assertLessEqual(diag["best_scaled_nonlinear_residual"], 1e-10)
        self.assertTrue(diag["converged"])

    def test_invalid_reaction_diffusion_inputs_rejected(self):
        bath = rd.gas_phase_to_bath(f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=5.0)
        kin = rd.METABOLIC_DEMAND_PRESETS["nominal"]
        with self.assertRaises(InputError):
            rd.gas_phase_to_bath(f_o2=0.98, f_co2=0.05)  # sum > 1
        with self.assertRaises(InputError):
            rd.solve_steady_state(r_outer_m=200e-6, bath=bath, kinetics=kin, geometry=3)
        with self.assertRaises(InputError):
            rd.solve_steady_state(r_inner_m=10e-6, r_outer_m=100e-6, bath=bath, kinetics=kin, geometry=2)  # annular needs g=1
        with self.assertRaises(InputError):
            rd.solve_steady_state(r_outer_m=200e-6, bath=bath, kinetics=kin, bc_type="robin", k_mass_m_s=None)
        with self.assertRaises(InputError):
            rd.solve_transient(r_outer_m=200e-6, dt_s=1.0, n_steps=2, bath=bath, kinetics=kin, theta=0.25)
        with self.assertRaises(InputError):
            rd.solve_transient(r_outer_m=200e-6, dt_s=1.0, n_steps=1, bath=bath, kinetics=kin, tol=0.0)
        with self.assertRaisesRegex(InputError, "Crank-Nicolson"):
            rd.solve_transient(
                r_outer_m=1000e-6, dt_s=20.0, n_steps=2, bath=bath,
                kinetics=rd.METABOLIC_DEMAND_PRESETS["high"], n_cells=16, theta=0.5,
            )
        with self.assertRaises(InputError):
            rd.solve_davenport_ph(1.1, 0.0, tol=0.0)
        with self.assertRaises(InputError):
            rd.solve_davenport_ph(1.1, 0.0, max_iter=0)
        with self.assertRaises(InputError):
            rd.find_critical_radii_four_thresholds(
                bath=bath, kinetics_beta0=rd.kinetics_with_beta_buf(kin, 0.5), n_cells=12
            )
        with self.assertRaises(InputError):
            rd.ReactionKinetics(beta_buf=1.5).validate()
        with self.assertRaises(InputError):
            rd.Diffusivities(d_o2_m2_s=0.0).validate()


    def test_stall_rescue_restores_best_iterate_against_independent_convergence(self):
        bath = rd.gas_phase_to_bath(f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=22.2)
        kin = rd.METABOLIC_DEMAND_PRESETS["nominal"]
        common = dict(
            r_outer_m=300e-6,
            bath=bath,
            kinetics=kin,
            diffusivities=rd.Diffusivities(d_o2_m2_s=1e-15, d_glc_m2_s=1e-15),
            geometry=2,
            n_cells=32,
        )
        reference = rd.solve_steady_state(**common, max_iter=2000)
        n = reference["solver_diagnostics"]["iterations"]
        if n - 2 < 10:
            self.skipTest(f"reference converged in only {n} iterations, too few to stall")
        rescued = rd.solve_steady_state(**common, max_iter=n - 2)
        diag = rescued["solver_diagnostics"]
        self.assertEqual(diag["iterations"], n - 2)
        self.assertIs(diag["accepted_best_iterate"], True)
        self.assertTrue(diag["converged"])
        self.assertLessEqual(diag["best_scaled_nonlinear_residual"], 1e-10)
        self.assertEqual(diag["max_scaled_nonlinear_residual"], diag["best_scaled_nonlinear_residual"])
        rel = abs(rescued["center_o2_mM"] - reference["center_o2_mM"]) / reference["center_o2_mM"]
        self.assertLess(rel, 2e-4)
        self.assertLess(
            max(abs(a - b) for a, b in zip(rescued["c_o2_mM"], reference["c_o2_mM"])),
            1e-6,
        )

        # tol=1e-9: accepted best must clear the absolute floor and pass via the 1000*tol factor guard.
        guard = dict(common)
        guard["n_cells"] = 16
        guard["diffusivities"] = rd.Diffusivities(d_o2_m2_s=1e-11, d_glc_m2_s=1e-11)
        guarded = rd.solve_steady_state(**guard, tol=1e-9, max_iter=32)
        guarded_ref = rd.solve_steady_state(**guard, tol=1e-9, max_iter=2000)
        gdiag = guarded["solver_diagnostics"]
        self.assertIs(gdiag["accepted_best_iterate"], True)
        self.assertGreater(gdiag["best_scaled_nonlinear_residual"], 1e-10)
        self.assertLessEqual(gdiag["best_scaled_nonlinear_residual"], 1e-6)
        self.assertLess(abs(guarded["center_o2_mM"] - guarded_ref["center_o2_mM"]), 1e-9)

    def test_classify_radius_against_envelope_direct(self):
        self.assertEqual(
            ada._classify_radius_against_envelope(1000.0, None, 500.0, None),
            "breaches_nominal_within_low_demand",
        )
        self.assertEqual(
            ada._classify_radius_against_envelope(400.0, 300.0, 500.0, 600.0),
            "borderline_safe_nominal_breaches_high_demand",
        )
        self.assertEqual(
            ada._classify_radius_against_envelope(250.0, 300.0, 500.0, 600.0),
            "diffusion_safe_all_presets",
        )
        self.assertEqual(
            ada._classify_radius_against_envelope(550.0, 300.0, 500.0, 600.0),
            "breaches_nominal_within_low_demand",
        )
        self.assertEqual(
            ada._classify_radius_against_envelope(700.0, 300.0, 500.0, 600.0),
            "breaches_all_demand_presets",
        )
        self.assertEqual(
            ada._classify_radius_against_envelope(700.0, None, None, None),
            "below_threshold_all_radii",
        )


class AvascularDiffusionBenchmarkTests(unittest.TestCase):
    """End-to-end clean-checkout and opt-in local Bondarenko (2023) benchmark tests."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.out = Path(cls.temp.name) / "bench2a"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cls.rc = main(["avascular-diffusion-benchmark", "--root", str(ROOT), "--out", str(cls.out)])
        cls.receipt = json.loads((cls.out / "receipt.json").read_bytes())
        cls.report = json.loads((cls.out / "avascular_diffusion_report.json").read_bytes())

    def test_cli_succeeds_strict_relocation_and_recursive_implementation_hashes(self):
        self.assertEqual(self.rc, 0)
        self.assertEqual(self.receipt["bundle_kind"], ada.RESULT_KIND)
        impl = self.receipt["implementation_sha256"]
        self.assertIn("src/wombmodels/physics/reaction_diffusion.py", impl)
        self.assertIn("src/wombmodels/physics/_fitting.py", impl)
        self.assertIn("src/wombmodels/benchmarks/avascular_diffusion_audit.py", impl)

        with tempfile.TemporaryDirectory() as tmp:
            moved = Path(tmp) / "relocated-bench2a"
            shutil.copytree(self.out, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["errors"], [])
            self.assertTrue(any("Decision D29" in line for line in checked["limits"]))

            # Tampering one byte must fail strict verification
            target = moved / "critical_radii_envelope.csv"
            target.write_bytes(target.read_bytes() + b"x")
            self.assertFalse(verify_bundle(moved, strict=True)["bytes_verified"])

    def test_analytic_verification_comparators_csv_contracts_and_guardrails(self):
        self.assertEqual(self.report["decision_authorization"], "D29")
        for flag in (
            "biological_validation_claim",
            "clinical_setpoints",
            "procurement_authorized",
            "protocol_instruction",
            "cross_species_pooling",
            "author_contacted",
            "artifacts_directory_consulted",
            "opt_in_bondarenko_dims_supplied",
        ):
            self.assertFalse(self.report[flag], f"{flag} must be False")

        # Analytic verification accuracies, O(h^2) / O(dt^2) ratios, and documented pass flags
        ver = self.report["analytic_verification"]
        th = ver["thresholds"]
        self.assertEqual(th, {
            "zeroth_order_max_abs_error_mM": 1e-14,
            "zeroth_order_uptake_or_eta_rel_error": 1e-12,
            "first_order_sphere_uptake_or_eta_rel_error": 1.5e-2,
            "first_order_cylinder_uptake_or_eta_rel_error": 1.5e-2,
            "krogh_uptake_or_eta_rel_error": 2.5e-12,
            "transient_cn_max_abs_error_mM": 1e-3,
            "refinement_ratio_min": 3.8,
            "refinement_ratio_max": 4.2,
            "refinement_ratio_tolerance": 1e-3,
        })
        ratio_lo = th["refinement_ratio_min"] - th["refinement_ratio_tolerance"]
        ratio_hi = th["refinement_ratio_max"] + th["refinement_ratio_tolerance"]
        for row in ver["zeroth_order"]:
            self.assertLess(row["max_abs_error_mM"], th["zeroth_order_max_abs_error_mM"])
            self.assertIsNotNone(row["uptake_or_eta_rel_error"])
            self.assertLess(row["uptake_or_eta_rel_error"], th["zeroth_order_uptake_or_eta_rel_error"])
            self.assertTrue(row["passed"])
        for key in ("first_order_sphere", "first_order_cylinder", "krogh_erlang_cylinder"):
            if key == "krogh_erlang_cylinder":
                uptake_key = "krogh_uptake_or_eta_rel_error"
            else:
                uptake_key = f"{key}_uptake_or_eta_rel_error"
            for row in ver[key]:
                self.assertIsNotNone(row["uptake_or_eta_rel_error"])
                self.assertLess(row["uptake_or_eta_rel_error"], th[uptake_key])
                # Independent of the exact literal: analytic truncation error must stay sub-micromolar.
                self.assertLess(row["max_abs_error_mM"], 1e-3)
                if row["refinement_ratio"] is not None:
                    self.assertGreaterEqual(row["refinement_ratio"], ratio_lo)
                    self.assertLessEqual(row["refinement_ratio"], ratio_hi)
                self.assertTrue(row["passed"])
        for row in ver["transient_crank_nicolson_sphere"]:
            self.assertLess(row["max_abs_error_mM"], th["transient_cn_max_abs_error_mM"])
            if row["refinement_ratio"] is not None:
                self.assertGreaterEqual(row["refinement_ratio"], ratio_lo)
                self.assertLessEqual(row["refinement_ratio"], ratio_hi)
            self.assertTrue(row["passed"])
        self.assertTrue(ver["all_passed"])
        self.assertEqual(ver["failed_cases"], [])
        self.assertTrue(self.report["all_analytic_verifications_passed"])

    def test_uptake_required_suite_row_without_uptake_fails_annotation(self):
        ver = {key: [] for key in ada.ANALYTIC_VERIFICATION_SUITE_KEYS}
        ver["zeroth_order"].append(
            {"case": "slab_sphere_cylinder", "n_cells": 32, "max_abs_error_mM": 1e-15}
        )
        for suite in ("first_order_sphere", "first_order_cylinder", "krogh_erlang_cylinder"):
            ver[suite].append({
                "case": f"{suite}_case",
                "n_cells": 128,
                "refinement_ratio": 4.0,
                "max_abs_error_mM": 0.0,
                "uptake_or_eta_rel_error": 0.0,
            })
        ver["transient_crank_nicolson_sphere"].append(
            {"case": "fourier_decay", "n_cells": 32, "max_abs_error_mM": 0.0}
        )

        ada._annotate_analytic_verification(ver)
        zeroth = ver["zeroth_order"][0]
        self.assertIs(zeroth["passed"], False)
        self.assertEqual(ver["failed_cases"], ["zeroth_order:slab_sphere_cylinder@n_cells=32"])
        self.assertIs(ver["all_passed"], False)
        self.assertIs(ver["transient_crank_nicolson_sphere"][0]["passed"], True)

        zeroth["uptake_or_eta_rel_error"] = 0.0
        ada._annotate_analytic_verification(ver)
        self.assertIs(zeroth["passed"], True)
        self.assertIs(ver["all_passed"], True)
        self.assertEqual(ver["failed_cases"], [])

    def test_analytic_spec_marks_only_transient_suite_uptake_free(self):
        self.assertEqual(
            set(ada.ANALYTIC_VERIFICATION_SUITE_SPEC), set(ada.ANALYTIC_VERIFICATION_SUITE_KEYS)
        )
        self.assertEqual(
            len(ada.ANALYTIC_VERIFICATION_SUITE_SPEC), len(ada.ANALYTIC_VERIFICATION_SUITE_KEYS)
        )
        for suite, spec in ada.ANALYTIC_VERIFICATION_SUITE_SPEC.items():
            self.assertEqual(len(spec), 5, suite)
            error_field, error_key, needs_ratio, requires_uptake, uptake_key = spec
            self.assertIn(error_field, ("max_abs_error_mM", "uptake_or_eta_rel_error"), suite)
            self.assertIn(error_key, ada.ANALYTIC_VERIFICATION_THRESHOLDS, suite)
            self.assertIs(needs_ratio, suite != "zeroth_order")
            if suite == "transient_crank_nicolson_sphere":
                self.assertIs(requires_uptake, False, suite)
                self.assertIsNone(uptake_key, suite)
            else:
                expected_uptake_key = (
                    "krogh_uptake_or_eta_rel_error"
                    if suite == "krogh_erlang_cylinder"
                    else f"{suite}_uptake_or_eta_rel_error"
                )
                self.assertIs(requires_uptake, True, suite)
                self.assertIsNotNone(uptake_key, suite)
                self.assertEqual(uptake_key, expected_uptake_key, suite)

        # Carbon conservation & extreme 5000 um check
        cons = self.report["solver_conservation_summary"]
        self.assertTrue(cons["closed_within_1e12"])
        self.assertLess(cons["max_carbon_balance_rel_residual"], 1e-12)
        extreme = cons["extreme_r_5000um_check"]
        self.assertTrue(extreme["converged"])
        self.assertIs(type(extreme["accepted_best_iterate"]), bool)
        self.assertLessEqual(extreme["max_scaled_nonlinear_residual"], 1e-10)

        # Aguilera-Castrejon 2021 tracked dataset: all 216 cells across 8 groups
        ag = self.report["comparators"]["mouse_post_implantation_aguilera_2021"]
        self.assertEqual(ag["total_cells"], 216)
        self.assertEqual(ag["n_groups"], 8)

        # Lokshtanov 2026 strictly unreviewed preprint: ~2x R_O2 extension vs invariant R_pH
        lok = self.report["comparators"]["mouse_hyperoxia_preprint_lokshtanov_2026"]
        self.assertEqual(lok["review_status"], "unreviewed_preprint")
        self.assertGreater(lok["o2_extension_ratio_80pct_over_21pct"], 1.8)
        self.assertGreater(lok["o2_extension_ratio_95pct_over_21pct"], 1.95)
        self.assertTrue(lok["hyperoxia_acidosis_crossover"])

        # Counterfactual 6.5 psi sensitivity shows pH_bath 7.44 -> 7.27
        cf = self.report["counterfactual_hyperbaric_6p5psi_sensitivity"]
        self.assertAlmostEqual(cf["baseline_5mbar"]["ph_bath"], 7.440, delta=0.005)
        self.assertAlmostEqual(cf["counterfactual_6p5psi_fixed_5pct_co2"]["ph_bath"], 7.275, delta=0.005)
        self.assertAlmostEqual(cf["counterfactual_6p5psi_isocapnic_scaled_co2"]["ph_bath"], 7.440, delta=0.005)

        # Human CS5-CS14: 0 tracked files, 5.5 mM Glc never hits Lac>=10 mM or pH<=7.15 (beta=0)
        hum = self.report["comparators"]["human_cs5_cs14_orahilly_jauniaux"]
        self.assertEqual(hum["tracked_individual_human_morphometry_files_in_git"], 0)
        self.assertIn("11106583", hum["oxygen_reference"]["citation"])
        self.assertIsNone(hum["jauniaux_mean_nominal_r_lac_um"])
        self.assertIsNone(hum["jauniaux_mean_nominal_r_ph_beta0_um"])
        stages = {s["stage"]: s["status_at_k4_nominal"] for s in hum["stage_comparisons"]}
        self.assertEqual(stages["CS5"], "diffusion_safe_all_presets")
        self.assertEqual(stages["CS10"], "breaches_all_demand_presets")

        # CSV column contracts and row counts
        for fname, cols, exp_rows in (
            ("analytic_verification.csv", ada.ANALYTIC_VERIFICATION_COLUMNS, 18),
            ("critical_radii_envelope.csv", ada.CRITICAL_RADII_COLUMNS, 39),
            ("morphometry_comparison.csv", ada.MORPHOMETRY_COMPARISON_COLUMNS, 20),
        ):
            with (self.out / fname).open(encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                self.assertEqual(tuple(reader.fieldnames), cols)
                self.assertEqual(len(list(reader)), exp_rows, fname)

        with (self.out / "analytic_verification.csv").open(encoding="utf-8", newline="") as fh:
            reflected = list(csv.DictReader(fh))
        self.assertTrue(reflected)
        self.assertEqual({row["passed"] for row in reflected}, {"true"})

        # Zero host path leakage (including Windows JSON-escaped paths)
        for path in sorted(self.out.iterdir()):
            if path.is_file():
                _assert_no_host_path_leak(
                    self, path.read_bytes(), ROOT, Path(self.temp.name), label=path.name
                )

    def test_forced_analytic_verification_failure_gates_publish_and_strict_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "forced_analytic_failure"
            with mock.patch.dict(ada.ANALYTIC_VERIFICATION_THRESHOLDS, {"zeroth_order_max_abs_error_mM": 0.0}):
                with self.assertRaises(VerificationGateError) as ctx:
                    ada.avascular_diffusion_benchmark(ROOT, out)
            self.assertIn("zeroth_order:", str(ctx.exception))
            rep = json.loads((out / "avascular_diffusion_report.json").read_bytes())
            rec = json.loads((out / "receipt.json").read_bytes())
            self.assertIs(rep["all_analytic_verifications_passed"], False)
            self.assertIs(rec["metadata"]["all_analytic_verifications_passed"], False)
            ver = verify_bundle(out, strict=True)
            self.assertTrue(
                any("all_analytic_verifications_passed" in err for err in ver["errors"]),
                ver["errors"],
            )

            # Forge the receipt metadata flag (receipt.json is not hash-listed): BOTH modes
            # must surface the report all_passed failure and the metadata disagreement.
            receipt_path = out / "receipt.json"
            forged = json.loads(receipt_path.read_text(encoding="utf-8"))
            forged["metadata"]["all_analytic_verifications_passed"] = True
            receipt_path.write_text(
                json.dumps(forged, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
            )
            for label, verify in (("strict", lambda: verify_bundle(out, strict=True)), ("loose", lambda: verify_bundle(out))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any("all_passed must be true" in err for err in result["errors"]),
                    (label, result["errors"]),
                )
                self.assertTrue(
                    any("disagrees with receipt metadata" in err for err in result["errors"]),
                    (label, result["errors"]),
                )

            # Deleting the gate report and its outputs entry must not verify clean.
            (out / "avascular_diffusion_report.json").unlink()
            forged = json.loads(receipt_path.read_text(encoding="utf-8"))
            del forged["outputs"]["avascular_diffusion_report.json"]
            receipt_path.write_text(
                json.dumps(forged, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
            )
            for label, verify in (("strict", lambda: verify_bundle(out, strict=True)), ("loose", lambda: verify_bundle(out))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any(
                        "benchmark gate report avascular_diffusion_report.json" in err
                        and "do not declare it" in err
                        for err in result["errors"]
                    ),
                    (label, result["errors"]),
                )

    def test_report_top_level_gate_flag_mismatch_detected_in_both_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "top_level_mismatch"
            shutil.copytree(self.out, bundle)
            report_path = bundle / "avascular_diffusion_report.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            report["all_analytic_verifications_passed"] = False
            report_bytes = (json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
            report_path.write_bytes(report_bytes)
            receipt_path = bundle / "receipt.json"
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["outputs"]["avascular_diffusion_report.json"] = {
                "sha256": hashlib.sha256(report_bytes).hexdigest(),
                "size_bytes": len(report_bytes),
            }
            receipt_path.write_text(
                json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
            )
            self.assertTrue(report["analytic_verification"]["all_passed"])
            self.assertIs(receipt["metadata"]["all_analytic_verifications_passed"], True)
            for label, verify in (("strict", lambda: verify_bundle(bundle, strict=True)), ("loose", lambda: verify_bundle(bundle))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any(
                        "avascular_diffusion_report.json all_analytic_verifications_passed must be true" in err
                        for err in result["errors"]
                    ),
                    (label, result["errors"]),
                )
                self.assertTrue(
                    any("disagrees with analytic_verification.all_passed" in err for err in result["errors"]),
                    (label, result["errors"]),
                )
            json.dumps(verification_receipt(bundle, strict=True), allow_nan=False)

    def _rewrite_gate_report(self, bundle: Path, mutate) -> dict:
        report_path = bundle / "avascular_diffusion_report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        mutate(report)
        report_bytes = (json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
        report_path.write_bytes(report_bytes)
        receipt_path = bundle / "receipt.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt["outputs"]["avascular_diffusion_report.json"] = {
            "sha256": hashlib.sha256(report_bytes).hexdigest(),
            "size_bytes": len(report_bytes),
        }
        receipt_path.write_text(
            json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
        )
        return report

    def test_report_missing_top_flag_is_strict_error_but_legacy_loose_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "legacy_flag_bundle"
            shutil.copytree(self.out, bundle)

            def mutate(report):
                del report["all_analytic_verifications_passed"]

            report = self._rewrite_gate_report(bundle, mutate)
            self.assertNotIn("all_analytic_verifications_passed", report)
            self.assertTrue(report["analytic_verification"]["all_passed"])
            receipt = json.loads((bundle / "receipt.json").read_text(encoding="utf-8"))
            self.assertIs(receipt["metadata"]["all_analytic_verifications_passed"], True)

            fragment = "all_analytic_verifications_passed is missing"
            tail_fragment = "predates the flag or it was stripped"
            for label, verify, verified in (
                ("strict", lambda: verify_bundle(bundle, strict=True), False),
                ("loose", lambda: verify_bundle(bundle), True),
            ):
                result = verify()
                self.assertIs(result["bytes_verified"], verified, label)
                if verified:
                    self.assertEqual(result["errors"], [], label)
                    self.assertTrue(
                        any(fragment in warn for warn in result["warnings"]),
                        (label, result["warnings"]),
                    )
                    self.assertTrue(
                        any(tail_fragment in warn for warn in result["warnings"]),
                        (label, result["warnings"]),
                    )
                else:
                    self.assertTrue(
                        any(fragment in error for error in result["errors"]),
                        (label, result["errors"]),
                    )
                    self.assertFalse(
                        any(fragment in warn for warn in result["warnings"]),
                        (label, result["warnings"]),
                    )
                    self.assertTrue(
                        any(tail_fragment in error for error in result["errors"]),
                        (label, result["errors"]),
                    )

    def test_forged_zeroth_row_failure_with_true_aggregates_is_caught_by_row_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "forged_row_failure"
            shutil.copytree(self.out, bundle)

            def mutate(report):
                ver = report["analytic_verification"]
                self.assertIs(ver["zeroth_order"][0]["passed"], True)
                ver["zeroth_order"][0]["passed"] = False
                ver["all_passed"] = True
                ver["failed_cases"] = []
                report["all_analytic_verifications_passed"] = True

            report = self._rewrite_gate_report(bundle, mutate)
            case = report["analytic_verification"]["zeroth_order"][0]["case"]
            self.assertIs(report["analytic_verification"]["zeroth_order"][0]["passed"], False)
            self.assertIs(report["analytic_verification"]["all_passed"], True)
            self.assertEqual(report["analytic_verification"]["failed_cases"], [])
            self.assertIs(report["all_analytic_verifications_passed"], True)
            receipt = json.loads((bundle / "receipt.json").read_text(encoding="utf-8"))
            self.assertIs(receipt["metadata"]["all_analytic_verifications_passed"], True)
            for label, verify in (("strict", lambda: verify_bundle(bundle, strict=True)), ("loose", lambda: verify_bundle(bundle))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any(f"has rows without passed true: {case}" in err for err in result["errors"]),
                    (label, result["errors"]),
                )
                self.assertFalse(
                    [err for err in result["errors"] if "failed_cases must be empty" in err],
                    (label, result["errors"]),
                )

    def test_suite_shape_deleted_first_order_sphere_row_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "deleted_row"
            shutil.copytree(self.out, bundle)

            def mutate(report):
                rows = report["analytic_verification"]["first_order_sphere"]
                self.assertEqual(len(rows), 4)
                del rows[-1]

            self._rewrite_gate_report(bundle, mutate)
            for label, verify in (("strict", lambda: verify_bundle(bundle, strict=True)), ("loose", lambda: verify_bundle(bundle))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any("first_order_sphere row counts must be 4" in err for err in result["errors"]),
                    (label, result["errors"]),
                )

    def test_suite_shape_renamed_row_container_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "renamed_suite"
            shutil.copytree(self.out, bundle)

            def mutate(report):
                ver = report["analytic_verification"]
                ver["krogh_typo"] = ver.pop("krogh_erlang_cylinder")

            self._rewrite_gate_report(bundle, mutate)
            for label, verify in (("strict", lambda: verify_bundle(bundle, strict=True)), ("loose", lambda: verify_bundle(bundle))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any(
                        "suite keys must be exactly the five analytic row containers" in err
                        for err in result["errors"]
                    ),
                    (label, result["errors"]),
                )

    def test_suite_shape_non_list_row_container_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "dict_container"
            shutil.copytree(self.out, bundle)

            def mutate(report):
                ver = report["analytic_verification"]
                ver["zeroth_order"] = {row["case"]: row for row in ver["zeroth_order"]}

            self._rewrite_gate_report(bundle, mutate)
            for label, verify in (("strict", lambda: verify_bundle(bundle, strict=True)), ("loose", lambda: verify_bundle(bundle))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any("zeroth_order row container must be a list" in err for err in result["errors"]),
                    (label, result["errors"]),
                )

    def test_gate_report_read_reason_limit_and_read_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "unreadable_report"
            shutil.copytree(self.out, bundle)
            with mock.patch.object(bv, "MAX_FILE_BYTES", 1):
                for label, verify in (("strict", lambda: verify_bundle(bundle, strict=True)), ("loose", lambda: verify_bundle(bundle))):
                    result = verify()
                    self.assertFalse(result["bytes_verified"], label)
                    self.assertTrue(
                        any(
                            "benchmark gate report avascular_diffusion_report.json exceeds the read limit" in err
                            for err in result["errors"]
                        ),
                        (label, result["errors"]),
                    )

            original_read_bytes = Path.read_bytes

            def failing_read(path):
                if path.name == "avascular_diffusion_report.json":
                    raise OSError("simulated unreadable report")
                return original_read_bytes(path)

            with mock.patch.object(Path, "read_bytes", failing_read):
                for label, verify in (("strict", lambda: verify_bundle(bundle, strict=True)), ("loose", lambda: verify_bundle(bundle))):
                    result = verify()
                    self.assertFalse(result["bytes_verified"], label)
                    self.assertTrue(
                        any(
                            "benchmark gate report avascular_diffusion_report.json is not readable from disk" in err
                            for err in result["errors"]
                        ),
                        (label, result["errors"]),
                    )

    def test_preflight_rejections_and_csv_formula_neutralization(self):
        with self.assertRaisesRegex(InputError, "already exists"):
            ada.avascular_diffusion_benchmark(ROOT, self.out)

        with tempfile.TemporaryDirectory() as tmp:
            missing_root_out = Path(tmp) / "missing_root_out"
            with self.assertRaises(TrackedInputMissingError):
                ada.avascular_diffusion_benchmark(Path(tmp) / "does_not_exist", missing_root_out)
            self.assertFalse(missing_root_out.exists())

            bad_out = Path(tmp) / "bad_out"
            with self.assertRaisesRegex(InputError, "Missing"):
                ada.avascular_diffusion_benchmark(Path(tmp), bad_out)
            self.assertFalse(bad_out.exists())

            bad_csv = Path(tmp) / "bad_bond.csv"
            bad_csv.write_text(
                "Length,Minimal radius,Maximal radius,Average radius,Category\n"
                "100.0,25.0,35.0,NaN,3E-uterus D3\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "Nonfinite"):
                ada.analyze_bondarenko_dimensions_csv(bad_csv)

            # Formula-injection category label is parsed safely and neutralized in CSV/Markdown
            inj_csv = Path(tmp) / "inj_bond.csv"
            inj_csv.write_text(
                "Length,Minimal radius,Maximal radius,Average radius,Category\n"
                "120.0,25.0,35.0,30.0,=CMD|test\n"
                "130.0,26.0,36.0,31.0,=CMD|test\n",
                encoding="utf-8",
            )
            parsed = ada.analyze_bondarenko_dimensions_csv(inj_csv)
            self.assertEqual(parsed["total_embryos"], 2)
            self.assertEqual(ada.neutralize_csv_formula("=CMD|test"), "'=CMD|test")
            self.assertNotIn("|", ada.sanitize_md_inline("=CMD|test"))

    @requires_local_evidence("source-mapping-2026-10-09")
    def test_opt_in_local_bondarenko_2023_embryo_dimensions_and_replay(self):
        bond_csv = ROOT / "artifacts/source-mapping-2026-10-09/bondarenko-figure1-embryo-dimensions.csv"
        with tempfile.TemporaryDirectory() as tmp:
            out1 = Path(tmp) / "bond-run1"
            out2 = Path(tmp) / "bond-run2"
            rec1 = ada.avascular_diffusion_benchmark(ROOT, out1, bondarenko_dims_csv=bond_csv)
            rec2 = ada.avascular_diffusion_benchmark(ROOT, out2, bondarenko_dims_csv=bond_csv)
            checked = verify_bundle(out1, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            for fname in sorted(rec1["outputs"]) + ["receipt.json"]:
                self.assertEqual((out1 / fname).read_bytes(), (out2 / fname).read_bytes(), fname)

            rep = json.loads((out1 / "avascular_diffusion_report.json").read_bytes())
            self.assertTrue(rep["opt_in_bondarenko_dims_supplied"])
            self.assertTrue(rep["artifacts_directory_consulted"])
            plan = json.loads((out1 / "reproduction_plan.json").read_bytes())
            self.assertIn("--bondarenko-dims", plan["command"])
            self.assertIn("external opt-in local CSV (not bundled)", plan["inputs"])

            b = rep["opt_in_bondarenko_2023_individual_embryos"]
            self.assertEqual(b["total_embryos"], 26)
            self.assertEqual(b["n_categories"], 2)
            d3 = b["categories"]["3E-uterus D3"]
            e5 = b["categories"]["In utero E5.25"]
            self.assertEqual(d3["n_embryos"], 12)
            self.assertEqual(e5["n_embryos"], 14)
            self.assertAlmostEqual(d3["columns"]["Average radius"]["mean_um"], 31.74, delta=0.02)
            self.assertAlmostEqual(d3["columns"]["Average radius"]["sample_sd_um"], 3.95, delta=0.02)
            self.assertAlmostEqual(e5["columns"]["Average radius"]["mean_um"], 33.54, delta=0.02)
            self.assertAlmostEqual(e5["columns"]["Average radius"]["sample_sd_um"], 2.11, delta=0.02)
            for col in ("Length", "Minimal radius", "Maximal radius", "Average radius"):
                self.assertIn(col, d3["columns"])
                self.assertIn(col, e5["columns"])

            for path in sorted(out1.iterdir()):
                if path.is_file():
                    _assert_no_host_path_leak(self, path.read_bytes(), ROOT, Path(tmp), label=path.name)


if __name__ == "__main__":
    unittest.main()
