"""Tests for Wave D Module 3B: Causal State Estimation (EKF/UKF) & FIM/CRLB Observability."""
from __future__ import annotations

import contextlib
import csv
import inspect
import io
import json
import os
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from local_evidence import requires_local_evidence
from wombmodels.artifacts import EMPIRICAL_BENCHMARK_BUNDLE_KINDS, InputError, sha256
from wombmodels.benchmarks import state_estimation_audit as se_audit
from wombmodels.benchmarks.state_estimation_audit import (
    CROSS_SECTIONAL_CARD_RELS,
    RESULT_KIND,
    T38_FIXTURE_REL,
)
from wombmodels.bundle_verification import KNOWN_BUNDLE_KINDS, verification_receipt, verify_bundle
from wombmodels.cli import main as cli_main
from wombmodels.engineering import causal_state_estimation as cse

REPO_ROOT = Path(__file__).resolve().parents[2]
MATHIESEN_LOCAL = REPO_ROOT / "artifacts/mathiesen-perfusion-audit-2026-10-10-v5/cell_observations.csv"
VILLANUEVA_S2_LOCAL = REPO_ROOT / "artifacts/villanueva-2025-fetal-coa-doppler-2026-12-08/Dataset_S2.csv"


class CausalStateEstimationUnitTests(unittest.TestCase):
    def test_bundle_kind_registered_as_empirical_dimensional(self) -> None:
        self.assertIn(RESULT_KIND, EMPIRICAL_BENCHMARK_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)

    def test_cholesky_and_filter_inputs_fail_closed_on_invalid_matrices(self) -> None:
        with self.assertRaises(InputError):
            cse.cholesky_spd([[1.0, 2.0], [2.0, 1.0]])  # indefinite (det < 0)
        with self.assertRaises(InputError):
            cse.cholesky_spd([[1.0, 0.0], [0.0, 0.0]])  # singular PSD, not SPD
        with self.assertRaises(InputError):
            cse.cholesky_spd([[1.0, float("nan")], [float("nan"), 1.0]])
        with self.assertRaises(InputError):
            cse.filter_doppler_waveform(
                times_s=[0.0, 0.1, 0.2, 0.15, 0.3, 0.4],
                velocities=[0.0, 10.0, 20.0, 15.0, 10.0, 0.0],
                case_id="bad",
                doppler_label="test",
            )

    def test_linear_gaussian_ekf_ukf_exact_kalman_and_zero_dt_seam(self) -> None:
        # Include an exact dt == 0.0 seam and a full dropout step
        a_mat = [[0.9, 0.1], [-0.05, 0.95]]
        c_mat = [[1.0, 0.0], [0.0, 1.0]]
        q_cov = [[0.02, 0.0], [0.0, 0.01]]
        r_cov = [[0.05, 0.0], [0.0, 0.04]]
        x0 = [1.0, -0.5]
        p0 = [[0.2, 0.01], [0.01, 0.15]]
        times = [0.0, 1.0, 2.0, 2.0, 3.0, 4.0]
        obs = [[1.0, -0.5], [0.9, -0.4], [0.85, -0.35], [0.82, -0.37], [0.75, -0.3], [0.68, -0.25]]
        masks = [(True, True), (True, True), (False, False), (True, False), (True, True), (True, True)]

        ekf = cse.run_continuous_discrete_ekf(
            times=times,
            observations=obs,
            x0=x0,
            p0=p0,
            q_cov=q_cov,
            r_cov=r_cov,
            f_step=lambda s, _dt, _k: cse.mat_vec(a_mat, s),
            h_obs=lambda s, _k: cse.mat_vec(c_mat, s),
            obs_masks=masks,
        )
        ukf = cse.run_continuous_discrete_ukf(
            times=times,
            observations=obs,
            x0=x0,
            p0=p0,
            q_cov=q_cov,
            r_cov=r_cov,
            f_step=lambda s, _dt, _k: cse.mat_vec(a_mat, s),
            h_obs=lambda s, _k: cse.mat_vec(c_mat, s),
            obs_masks=masks,
        )
        self.assertEqual(ekf["zero_dt_steps"], 1)
        self.assertEqual(ukf["zero_dt_steps"], 1)
        self.assertTrue(ekf["all_cov_psd"])
        self.assertTrue(ukf["all_cov_psd"])
        max_state_diff = max(
            abs(ekf["states"][k][i] - ukf["states"][k][i])
            for k in range(len(times))
            for i in range(2)
        )
        max_cov_diff = max(
            abs(ekf["covariances"][k][i][j] - ukf["covariances"][k][i][j])
            for k in range(len(times))
            for i in range(2)
            for j in range(2)
        )
        self.assertLess(max_state_diff, 1e-10)
        self.assertLess(max_cov_diff, 1e-10)

    def test_fim_rank_progression_and_dropout_crlb_inflation(self) -> None:
        t38_cfg = json.loads((REPO_ROOT / T38_FIXTURE_REL).read_bytes())
        fim_full = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=None)
        fim_drop = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=2)
        ranks = {k: v["rank"] for k, v in fim_full["regimes"].items()}
        self.assertEqual(
            ranks,
            {
                "bulk_only": 2,
                "bulk_plus_regional_do2": 3,
                "bulk_plus_pre_remixing": 3,
                "full_combined": 4,
            },
        )
        for unobs in ("bulk_only", "bulk_plus_regional_do2", "bulk_plus_pre_remixing"):
            self.assertFalse(fim_full["regimes"][unobs]["full_rank"])
            self.assertTrue(all(v is None for v in fim_full["regimes"][unobs]["crlb_std"].values()))
        full_crlb = fim_full["regimes"]["full_combined"]["crlb_std"]
        drop_crlb = fim_drop["regimes"]["full_combined"]["crlb_std"]
        for pname in cse.LATENT_PARAM_NAMES:
            self.assertGreater(full_crlb[pname], 0.0)
            self.assertGreater(drop_crlb[pname], full_crlb[pname] * 1.15)

    def test_dataset_eligibility_rejects_cross_sectional_cards_and_generic_endpoints(self) -> None:
        for card_name, rel in CROSS_SECTIONAL_CARD_RELS:
            payload = json.loads((REPO_ROOT / rel).read_bytes())
            with self.subTest(card=card_name):
                with self.assertRaises(InputError):
                    cse.validate_timeseries_dataset_eligibility(payload, label=card_name)

        # Generic structural check: unknown dataset ID with only 2 timestamps per unit must fail closed
        generic_cross_sectional = {
            "dataset_id": "synthetic-unknown-endpoint-only",
            "observations": [
                {"unit_id": "u1", "developmental_interval": {"start": 0.0}},
                {"unit_id": "u1", "developmental_interval": {"start": 10.0}},
            ],
        }
        with self.assertRaises(InputError):
            cse.validate_timeseries_dataset_eligibility(generic_cross_sectional, label="generic_2pt")

        # Valid longitudinal series (>= 3 distinct numeric timepoints) passes
        valid_ts = {
            "dataset_id": "synthetic-longitudinal-ok",
            "series": [{"times": [0.0, 5.0, 10.0, 15.0], "values": [1.0, 0.9, 0.8, 0.7]}],
        }
        res = cse.validate_timeseries_dataset_eligibility(valid_ts, label="valid_4pt")
        self.assertTrue(res["eligible"])

        # Cross-sectional cohort sharing only model_system.label without explicit unit IDs must fail closed
        cohort_no_unit = {
            "dataset_id": "synthetic-cohort-no-unit-id",
            "observations": [
                {"model_system": {"label": "Homo sapiens fetus"}, "developmental_interval": {"start": 20.0}},
                {"model_system": {"label": "Homo sapiens fetus"}, "developmental_interval": {"start": 24.0}},
                {"model_system": {"label": "Homo sapiens fetus"}, "developmental_interval": {"start": 28.0}},
            ],
        }
        with self.assertRaises(InputError):
            cse.validate_timeseries_dataset_eligibility(cohort_no_unit, label="cohort_no_unit")

        # Series with only duplicate timestamps (1 distinct timepoint) must fail closed
        dup_only_series = {
            "dataset_id": "synthetic-duplicate-timestamps",
            "series": [{"times": [0.0, 0.0, 0.0, 0.0]}],
        }
        with self.assertRaises(InputError):
            cse.validate_timeseries_dataset_eligibility(dup_only_series, label="dup_only")

    def test_ukf_boundary_zero_collapse_and_edge_case_robustness(self) -> None:
        # Unobserved state sitting directly on lower state_bound must preserve exact prior variance (zero collapse)
        ekf = cse.run_continuous_discrete_ekf(
            times=[0.0, 1.0, 2.0, 3.0, 4.0, 5.0],
            observations=[[0.0], [0.1], [0.2], [0.15], [0.1], [0.05]],
            x0=[0.0, 0.0],
            p0=[[1.0, 0.0], [0.0, 1.0]],
            q_cov=[[1e-9, 0.0], [0.0, 1e-9]],
            r_cov=[[0.1]],
            f_step=lambda s, _dt, _k: list(s),
            h_obs=lambda s, _k: [s[0]],
            state_bounds=[(None, None), (0.0, 10.0)],
        )
        ukf = cse.run_continuous_discrete_ukf(
            times=[0.0, 1.0, 2.0, 3.0, 4.0, 5.0],
            observations=[[0.0], [0.1], [0.2], [0.15], [0.1], [0.05]],
            x0=[0.0, 0.0],
            p0=[[1.0, 0.0], [0.0, 1.0]],
            q_cov=[[1e-9, 0.0], [0.0, 1e-9]],
            r_cov=[[0.1]],
            f_step=lambda s, _dt, _k: list(s),
            h_obs=lambda s, _k: [s[0]],
            state_bounds=[(None, None), (0.0, 10.0)],
        )
        self.assertAlmostEqual(ukf["covariances"][-1][1][1], ekf["covariances"][-1][1][1], places=9)
        self.assertAlmostEqual(ukf["states"][-1][1], 0.0, places=12)

        # 100% sensor dropout + multi-step dt == 0.0 burst (> 2 duplicates) stays SPD cleanly
        burst_res = cse.run_continuous_discrete_ukf(
            times=[0.0, 1.0, 1.0, 1.0, 1.0, 2.0],
            observations=[None] * 6,
            x0=[1.0, 0.0],
            p0=[[1.0, 0.0], [0.0, 1.0]],
            q_cov=[[0.01, 0.0], [0.0, 0.01]],
            r_cov=[[0.1]],
            f_step=lambda s, dt, _k: [s[0] + dt * s[1], s[1]],
            h_obs=lambda s, _k: [s[0]],
        )
        self.assertEqual(burst_res["zero_dt_steps"], 3)
        self.assertTrue(burst_res["all_cov_psd"])
        self.assertIsNone(burst_res["mean_nis_per_dof"])

        # All-None perfusion observations rejected fail-closed; large Doppler dropout_stride handled cleanly
        with self.assertRaises(InputError):
            cse.filter_closed_circuit_perfusion_series(
                times_min=[0.0, 10.0, 20.0, 30.0],
                c_maternal=[None, None, None, None],
                c_fetal=[None, None, None, None],
            )
        dop_no_holdout = cse.filter_doppler_waveform(
            times_s=[0.0, 0.1, 0.1, 0.1, 0.2, 0.3],
            velocities=[0.0, 10.0, 10.0, 10.0, 5.0, 0.0],
            case_id="c1",
            doppler_label="burst",
            dropout_stride=20,
        )
        self.assertEqual(dop_no_holdout["duplicate_timestamp_count"], 2)
        self.assertIsNone(dop_no_holdout["dropout_heldout_ekf_rmse"])
        self.assertTrue(dop_no_holdout["all_cov_psd"])

    def test_ukf_evaluates_h_obs_once_per_sigma_point_and_validates_length(self) -> None:
        # 2 states -> 5 sigma points per update step; 4 active channels must still invoke h_obs 5 times (not 20).
        call_count = 0

        def counting_h_obs(s: list[float], _k: int) -> list[float]:
            nonlocal call_count
            call_count += 1
            return [s[0], s[1], s[0] + s[1], s[0] - s[1]]

        res = cse.run_continuous_discrete_ukf(
            times=[0.0, 1.0, 2.0],
            observations=[[0.0, 0.0, 0.0, 0.0], [1.0, 2.0, 3.0, -1.0], [1.1, 1.9, 3.0, -0.8]],
            x0=[0.5, 0.5],
            p0=[[1.0, 0.0], [0.0, 1.0]],
            q_cov=[[0.01, 0.0], [0.0, 0.01]],
            r_cov=cse.diag([0.1, 0.1, 0.1, 0.1]),
            f_step=lambda s, _dt, _k: list(s),
            h_obs=counting_h_obs,
        )
        self.assertTrue(res["all_cov_psd"])
        # 2 update steps (k=1, k=2) * (2*2 + 1) sigma points = 10 total h_obs calls
        self.assertEqual(call_count, 10)

        # Short h_obs return vector must fail closed with InputError
        with self.assertRaises(InputError):
            cse.run_continuous_discrete_ukf(
                times=[0.0, 1.0],
                observations=[[0.0, 0.0], [1.0, 2.0]],
                x0=[0.5],
                p0=[[1.0]],
                q_cov=[[0.01]],
                r_cov=cse.diag([0.1, 0.1]),
                f_step=lambda s, _dt, _k: list(s),
                h_obs=lambda s, _k: [s[0]],
            )

    def test_ukf_box_corner_correlated_matches_ekf_and_stays_in_bounds(self) -> None:
        bounds = [(0.0, 1.0), (0.0, 1.0)]
        x0 = [0.0, 1.0]
        p0 = [[0.25, 0.15], [0.15, 0.25]]
        q_cov = [[1e-12, 0.0], [0.0, 1e-12]]
        r_cov = [[0.05]]
        times = [0.0, 1.0]
        obs = [None, [0.5]]
        eval_points: list[tuple[str, list[float]]] = []

        def _f_step(s: list[float], _dt: float, _k: int) -> list[float]:
            eval_points.append(("f", list(s)))
            return list(s)

        def _h_obs(s: list[float], _k: int) -> list[float]:
            eval_points.append(("h", list(s)))
            return [s[0]]

        ekf = cse.run_continuous_discrete_ekf(
            times=times,
            observations=obs,
            x0=x0,
            p0=p0,
            q_cov=q_cov,
            r_cov=r_cov,
            f_step=_f_step,
            h_obs=_h_obs,
            state_bounds=bounds,
        )
        eval_points.clear()
        ukf = cse.run_continuous_discrete_ukf(
            times=times,
            observations=obs,
            x0=x0,
            p0=p0,
            q_cov=q_cov,
            r_cov=r_cov,
            f_step=_f_step,
            h_obs=_h_obs,
            state_bounds=bounds,
        )
        for label, pt in eval_points:
            for i, (lo, hi) in enumerate(bounds):
                self.assertGreaterEqual(pt[i], lo, f"{label} evaluated below lo at {pt}")
                self.assertLessEqual(pt[i], hi, f"{label} evaluated above hi at {pt}")
        for i in range(2):
            self.assertLess(abs(ukf["states"][-1][i] - ekf["states"][-1][i]), 1e-10)
            for j in range(2):
                self.assertLess(abs(ukf["covariances"][-1][i][j] - ekf["covariances"][-1][i][j]), 1e-10)
        self.assertGreater(ukf["sigma_ray_secant_evals"], 0)
        self.assertEqual(ukf["sigma_degenerate_fallbacks"], 0)

        # Pinned lo == hi coordinate triggers clean degenerate fallback without out-of-bounds eval
        pinned_ukf = cse.run_continuous_discrete_ukf(
            times=[0.0, 1.0],
            observations=[None, [0.2]],
            x0=[0.0, 0.5],
            p0=[[0.25, 0.0], [0.0, 0.25]],
            q_cov=[[1e-12, 0.0], [0.0, 1e-12]],
            r_cov=[[0.05]],
            f_step=lambda s, _dt, _k: list(s),
            h_obs=lambda s, _k: [s[0]],
            state_bounds=[(0.0, 1.0), (0.5, 0.5)],
        )
        self.assertGreater(pinned_ukf["sigma_degenerate_fallbacks"], 0)

        # Negative UKF wc weights must fail closed with InputError
        with self.assertRaises(InputError):
            cse.run_continuous_discrete_ukf(
                times=[0.0, 1.0],
                observations=[None, [0.2]],
                x0=[0.5, 0.5],
                p0=[[0.25, 0.0], [0.0, 0.25]],
                q_cov=[[1e-3, 0.0], [0.0, 1e-3]],
                r_cov=[[0.05]],
                f_step=lambda s, _dt, _k: list(s),
                h_obs=lambda s, _k: [s[0]],
                alpha=0.1,
                beta=0.0,
                kappa=0.0,
            )

    def test_filter_rejects_malformed_p0_and_r_cov_shapes(self) -> None:
        for fn in (cse.run_continuous_discrete_ekf, cse.run_continuous_discrete_ukf):
            with self.subTest(filter=fn.__name__, case="tall_p0"):
                with self.assertRaises(InputError):
                    fn(
                        times=[0.0, 1.0],
                        observations=[None, [0.1]],
                        x0=[0.0, 0.0],
                        p0=[[1.0], [2.0]],
                        q_cov=[[0.01, 0.0], [0.0, 0.01]],
                        r_cov=[[0.1]],
                        f_step=lambda s, _dt, _k: list(s),
                        h_obs=lambda s, _k: [s[0]],
                    )
            with self.subTest(filter=fn.__name__, case="wide_p0"):
                with self.assertRaises(InputError):
                    fn(
                        times=[0.0, 1.0],
                        observations=[None, [0.1]],
                        x0=[0.0],
                        p0=[[1.0, 999.0]],
                        q_cov=[[0.01]],
                        r_cov=[[0.1]],
                        f_step=lambda s, _dt, _k: list(s),
                        h_obs=lambda s, _k: [s[0]],
                    )
            with self.subTest(filter=fn.__name__, case="wide_r_cov"):
                with self.assertRaises(InputError):
                    fn(
                        times=[0.0, 1.0],
                        observations=[None, [0.1]],
                        x0=[0.0],
                        p0=[[1.0]],
                        q_cov=[[0.01]],
                        r_cov=[[0.1, 888.0]],
                        f_step=lambda s, _dt, _k: list(s),
                        h_obs=lambda s, _k: [s[0]],
                    )

    def test_dataset_eligibility_single_row_multikey_church_renamed_and_measurement_time(self) -> None:
        # 1-row observation with multiple numeric timestamp keys must extract at most 1 timestamp
        one_row_multikey = {
            "dataset_id": "synthetic-1row-multikey",
            "observations": [
                {
                    "unit_id": "u1",
                    "developmental_interval": {"time": 0.0, "time_min": 5.0, "time_s": 10.0, "start": 15.0},
                }
            ],
        }
        with self.assertRaises(InputError):
            cse.validate_timeseries_dataset_eligibility(one_row_multikey, label="1row_multikey")

        # Church 2018 must still be rejected even when dataset_id is renamed
        church_rel = dict(CROSS_SECTIONAL_CARD_RELS)["church_2018_lamb3_transition"]
        church_renamed = json.loads((REPO_ROOT / church_rel).read_bytes())
        church_renamed["dataset_id"] = "synthetic-renamed-church"
        with self.assertRaises(InputError):
            cse.validate_timeseries_dataset_eligibility(church_renamed, label="church_renamed")

        # Valid 5-point repo-schema payload using observation.measurement_time inside a shared developmental_interval
        repo_schema_5pt = {
            "dataset_id": "synthetic-repo-schema-5pt",
            "observations": [
                {
                    "independent_unit": {"id": "unit-A"},
                    "developmental_interval": {"start": 0.0, "end": 60.0},
                    "observation": {"measurement_time": t_val, "value": 1.0 - 0.01 * t_val},
                }
                for t_val in (0.0, 15.0, 30.0, 45.0, 60.0)
            ],
        }
        res = cse.validate_timeseries_dataset_eligibility(repo_schema_5pt, label="repo_schema_5pt")
        self.assertTrue(res["eligible"])
        self.assertEqual(res["max_distinct_timestamps_per_unit"], 5)

    def test_filter_doppler_waveform_rejects_overflow_velocity_and_time(self) -> None:
        with self.assertRaises(InputError):
            cse.filter_doppler_waveform(
                times_s=[0.0, 0.1, 0.2, 0.3, 0.4, 0.5],
                velocities=[1e160, 0.0, 1.0, 2.0, 3.0, 4.0],
                case_id="overflow",
                doppler_label="vel",
            )
        with self.assertRaises(InputError):
            cse.filter_doppler_waveform(
                times_s=[0.0, 1e7, 2e7, 3e7, 4e7, 5e7],
                velocities=[0.0, 1.0, 2.0, 3.0, 4.0, 5.0],
                case_id="overflow",
                doppler_label="time",
            )

    def test_gate4_handles_none_crlb_without_type_error(self) -> None:
        t38_cfg = json.loads((REPO_ROOT / T38_FIXTURE_REL).read_bytes())
        fim_full = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=None)
        fim_drop = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=2)
        fim_full_none = json.loads(json.dumps(fim_full))
        fim_full_none["regimes"]["full_combined"]["crlb_std"] = {p: None for p in cse.LATENT_PARAM_NAMES}
        # Supply minimal synthetic bench matching keys read by Gates 3 & 4
        stub_params = {p: 0.1 for p in cse.LATENT_PARAM_NAMES}
        stub_filter = {
            "all_cov_psd": True,
            "min_cov_eigenvalue": 1e-4,
            "mean_nis_per_dof": 1.0,
            "mean_nees_per_dof": 1.0,
            "normalized_latent_rmse": 0.5,
            "final_param_posterior_std": stub_params,
        }
        stub_bench = {
            "scenarios": {
                "bulk_only": {"ekf": stub_filter, "ukf": stub_filter},
                "full_combined": {"ekf": stub_filter, "ukf": stub_filter},
                "full_combined_50pct_dropout": {"ekf": stub_filter, "ukf": stub_filter},
            }
        }
        suite = cse.run_state_estimation_verification_suite(
            t38_cfg,
            cross_sectional_payloads={},
            tracked_perfusion_series=[],
            fim_full_result=fim_full_none,
            fim_dropout_result=fim_drop,
            ekf_ukf_benchmark=stub_bench,
        )
        by_case = {c["case"]: c for c in suite["checks"]}
        g4 = by_case["sensor_dropout_crlb_and_rmse_degradation"]
        self.assertFalse(g4["passed"])
        self.assertTrue(all(v is None for v in g4["crlb_inflation_ratios_50pct_dropout"].values()))

    def test_diagnostic_counters_update_at_t0_removed_jacobian_lazy_and_adapter_exports(self) -> None:
        from wombmodels.engineering import _t37_t38_adapter as adapter

        for sym in (
            "validate_t38_base_params",
            "build_t37_params_from_augmented_state",
            "ovine_augmented_step",
            "ovine_augmented_observe",
            "simulate_ovine_fault_trajectory",
            "ALL_OVINE_OBS_CHANNELS",
            "OVINE_OBS_SIGMAS",
            "SENSOR_REGIME_CHANNELS",
            "EXPECTED_FIM_RANKS",
        ):
            self.assertIs(getattr(cse, sym), getattr(adapter, sym))

        for fn in (cse.run_continuous_discrete_ekf, cse.run_continuous_discrete_ukf):
            self.assertNotIn("update_at_t0", inspect.signature(fn).parameters)
            res = fn(
                times=[0.0, 1.0],
                observations=[None, [0.5]],
                x0=[-1.0],
                p0=[[1.0]],
                q_cov=[[0.01]],
                r_cov=[[0.1]],
                f_step=lambda s, _dt, _k: list(s),
                h_obs=lambda s, _k: [s[0]],
                state_bounds=[(0.0, 10.0)],
                compute_min_eigenvalue=False,
                store_cov_history=False,
            )
            for key in (
                "state_bound_clamps",
                "cholesky_jitter_fallbacks",
                "sigma_ray_secant_evals",
                "sigma_degenerate_fallbacks",
            ):
                self.assertIn(key, res)
                self.assertIsInstance(res[key], int)
            self.assertGreaterEqual(res["state_bound_clamps"], 1)
            self.assertIsNone(res["min_cov_eigenvalue"])
            self.assertEqual(len(res["covariances"]), 1)

        # central_diff_jacobian must not evaluate fn(x0) when all columns are central
        base_calls = 0

        def _lin(pt: list[float]) -> list[float]:
            nonlocal base_calls
            if pt == [0.5, 0.5]:
                base_calls += 1
            return [2.0 * pt[0] + 3.0 * pt[1]]

        jac = cse.central_diff_jacobian(_lin, [0.5, 0.5], bounds=[(0.0, 1.0), (0.0, 1.0)])
        self.assertEqual(base_calls, 0)
        self.assertAlmostEqual(jac[0][0], 2.0, places=8)
        self.assertAlmostEqual(jac[0][1], 3.0, places=8)

        # When one-sided and y0 is provided, fn(x0) is still not evaluated
        base_calls_bnd = 0

        def _lin_bnd(pt: list[float]) -> list[float]:
            nonlocal base_calls_bnd
            if pt == [0.0, 0.5]:
                base_calls_bnd += 1
            return [2.0 * pt[0] + 3.0 * pt[1]]

        jac_b = cse.central_diff_jacobian(
            _lin_bnd, [0.0, 0.5], bounds=[(0.0, 1.0), (0.0, 1.0)], y0=[1.5]
        )
        self.assertEqual(base_calls_bnd, 0)
        self.assertAlmostEqual(jac_b[0][0], 2.0, places=8)


class CausalStateEstimationBenchmarkTests(unittest.TestCase):
    def test_clean_checkout_cli_external_cwd_provenance_and_gate_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            out_dir = tmp / "state-est-bundle"
            old_cwd = Path.cwd()
            try:
                os.chdir(tmp)
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = cli_main(["causal-state-estimation-benchmark", "--root", ".", "--out", str(out_dir)])
            finally:
                os.chdir(old_cwd)
            self.assertEqual(rc, 0)

            ver = verify_bundle(out_dir, strict=True)
            self.assertTrue(ver["bytes_verified"], ver)
            ver_rec = verification_receipt(out_dir, strict=True)
            self.assertLess(len(json.dumps(ver_rec).encode("utf-8")), 6_000)
            receipt_bytes = (out_dir / "receipt.json").read_bytes()
            self.assertLess(len(receipt_bytes), 25_000)

            receipt = json.loads(receipt_bytes)
            report = json.loads((out_dir / "state_estimation_report.json").read_bytes())
            manifest = json.loads((out_dir / "input_manifest.json").read_bytes())
            self.assertEqual(receipt["bundle_kind"], RESULT_KIND)
            self.assertEqual(report["bundle_kind"], RESULT_KIND)
            self.assertEqual(manifest["mode"], "clean_checkout_tracked_anchors")
            self.assertEqual(report["execution_mode"], "clean_checkout_tracked_anchors")
            self.assertFalse(report["artifacts_directory_consulted"])
            self.assertFalse(report["guardrails"]["artifacts_directory_consulted"])
            self.assertFalse(report["oracle_ground_truth_available_in_deployment"])
            self.assertEqual(report["guardrails"]["biological_gates_advanced"], 0)
            self.assertTrue(report["verification_suite"]["all_passed"])
            self.assertEqual(report["verification_suite"]["failed_cases"], [])

            # Verify ray-secant UKF preserves prior uncertainty on unobservable r_cer_share (no boundary collapse)
            mc_scens = report["ovine_ekf_ukf_monte_carlo"]["scenarios"]
            self.assertAlmostEqual(
                mc_scens["bulk_only"]["ukf"]["final_param_posterior_std"]["r_cer_share"], 0.15, places=3
            )
            self.assertAlmostEqual(
                mc_scens["bulk_plus_pre_remixing"]["ukf"]["final_param_posterior_std"]["r_cer_share"], 0.15, places=3
            )
            self.assertGreater(
                mc_scens["bulk_only"]["ukf"]["final_param_posterior_std"]["f_shunt"], 0.11
            )

            # Fast fail-closed preflight on dangling symlink --out and nonexistent --root
            dangling = tmp / "dangling_se_out"
            dangling.symlink_to(tmp / "no_target")
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm_d:
                cli_main(["causal-state-estimation-benchmark", "--root", ".", "--out", str(dangling)])
            self.assertEqual(cm_d.exception.code, 2)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm_r:
                cli_main([
                    "causal-state-estimation-benchmark",
                    "--root", str(tmp / "no_such_root"),
                    "--out", str(tmp / "bad_se_out"),
                ])
            self.assertEqual(cm_r.exception.code, 2)

            meta = receipt["metadata"]
            for key in (
                "decision_authorization",
                "species_and_material_scope",
                "developmental_stage",
                "execution_mode",
                "scientific_review",
                "biological_gates_advanced",
                "biological_validation_claim",
                "clinical_setpoints",
                "procurement_authorized",
                "protocol_instruction",
                "cross_species_pooling",
                "author_contacted",
                "artifacts_directory_consulted",
                "oracle_ground_truth_available_in_deployment",
            ):
                self.assertEqual(type(report[key]), type(meta[key]))
                self.assertEqual(report[key], meta[key])

            # Zero host-path leak check
            for f in sorted(out_dir.iterdir()):
                if f.is_file():
                    raw = f.read_bytes()
                    self.assertNotIn(str(REPO_ROOT).encode("utf-8"), raw, f.name)
                    self.assertNotIn(str(tmp).encode("utf-8"), raw, f.name)

            # Verify upgraded REPORT.md and filter_benchmark_summary.csv schema
            md = (out_dir / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("Scope & Non-Clinical Notice (Decision D29):", md)
            self.assertIn("CRLB `delta_r_u` (mmHg*s/mL)", md)
            self.assertIn("state_bound_clamps", md)
            self.assertIn("sigma_ray_secant_evals", md)
            self.assertIn("filter_benchmark_summary.csv", md)
            self.assertIn("fim_crlb_summary.csv", md)
            self.assertIn("verification_suite.csv", md)
            self.assertIn("## Limitations", md)
            self.assertIn("limitations", report)
            for lim in report["limitations"]:
                self.assertIn(lim, md)
            with (out_dir / "filter_benchmark_summary.csv").open("r", encoding="utf-8", newline="") as fh:
                hdr = next(csv.reader(fh))
            self.assertEqual(tuple(hdr), se_audit.FILTER_CSV_COLUMNS)
            self.assertIn("specimen_or_seed_label", hdr)
            self.assertIn("rmse_unit", hdr)
            self.assertNotIn("unit_label", hdr)

            # Gate-tampering test: flipping one pinned gate and re-signing receipt must fail strict verification
            tampered_report = json.loads(json.dumps(report))
            tampered_report["verification_suite"]["checks"][1]["passed"] = False
            tampered_bytes = json.dumps(tampered_report, indent=2, sort_keys=True).encode("utf-8") + b"\n"
            (out_dir / "state_estimation_report.json").write_bytes(tampered_bytes)
            receipt["outputs"]["state_estimation_report.json"]["sha256"] = sha256(tampered_bytes)
            receipt["outputs"]["state_estimation_report.json"]["size_bytes"] = len(tampered_bytes)
            (out_dir / "receipt.json").write_bytes(json.dumps(receipt, indent=2, sort_keys=True).encode("utf-8") + b"\n")
            tampered = verify_bundle(out_dir, strict=True)
            self.assertFalse(tampered["bytes_verified"])
            self.assertTrue(tampered["errors"])

    def test_wave_d_r4_entry_points_opt_in_limits_and_gate_failure_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)

            # 1. Canonical entry point and compatibility wrapper accepting repo_root=None
            out_canon = tmp / "canon"
            rec_canon = se_audit.causal_state_estimation_benchmark(REPO_ROOT, out_canon)
            self.assertEqual(rec_canon["bundle_kind"], RESULT_KIND)
            out_compat = tmp / "compat_none"
            rec_compat = se_audit.run_state_estimation_benchmark(out_compat, repo_root=None)
            self.assertEqual(rec_compat["bundle_kind"], RESULT_KIND)

            # 2. Villanueva S2 cumulative sample budget (> 50_000 across rows, each <= 5_000) raises InputError
            t_seq = ",".join(f"{i * 0.001:.3f}" for i in range(4_800))
            v_seq = ",".join("10.0" for _ in range(4_800))
            vill_over = tmp / "vill_over.csv"
            lines = ["Case,Doppler Label,Time,Velocity"]
            for r_idx in range(11):
                lines.append(f'C{r_idx},MCA,"{t_seq}","{v_seq}"')
            vill_over.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(InputError, "cumulative|50000|50_000|budget"):
                se_audit.analyze_opt_in_villanueva_s2(vill_over)

            # 3. Mathiesen CSV with 0 surviving runs raises InputError
            math_empty = tmp / "math_zero.csv"
            math_empty.write_text(
                "analyte,compartment,time_min,perfusion_id,antagonist,window_status,value_nM\n"
                "Cortisol,maternal,0,1,none,within_source_reported_ok_duration,100.0\n"
                "Cortisol,fetal,0,1,none,within_source_reported_ok_duration,10.0\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "zero valid"):
                se_audit.analyze_opt_in_mathiesen(math_empty)

            # 4. Mathiesen CSV without source_ok_hours + Unicode-digit perfusion_id="²" succeeds,
            #    and empty single analyte (Tryptophan) has all_cov_psd=None
            math_syn = tmp / "math_syn.csv"
            m_lines = ["analyte,compartment,time_min,perfusion_id,antagonist,window_status,value_nM"]
            for t_val in (0, 30, 60, 90, 120, 180):
                m_lines.append(f"Cortisol,maternal,{t_val},²,none,within_source_reported_ok_duration,{100.0 - 0.2 * t_val:.2f}")
                m_lines.append(f"Cortisol,fetal,{t_val},²,none,within_source_reported_ok_duration,{5.0 + 0.1 * t_val:.2f}")
            math_syn.write_text("\n".join(m_lines) + "\n", encoding="utf-8")
            _, m_res = se_audit.analyze_opt_in_mathiesen(math_syn)
            self.assertEqual(m_res["cortisol"]["n_runs_filtered"], 1)
            self.assertIs(m_res["cortisol"]["all_cov_psd"], True)
            self.assertEqual(m_res["tryptophan"]["n_runs_filtered"], 0)
            self.assertIsNone(m_res["tryptophan"]["all_cov_psd"])
            self.assertIn("row_filter_counts", m_res)

            # 5. Synthetic opt-in Villanueva + Mathiesen populate filter_benchmark_summary.csv & REPORT.md
            vill_syn = tmp / "vill_syn.csv"
            t_sm = ",".join(f"{i * 0.05:.2f}" for i in range(12))
            v_sm = ",".join(f"{10.0 + i:.2f}" for i in range(12))
            vill_syn.write_text(
                "Case,Doppler Label,Time,Velocity\n"
                f'Case1,MCA,"{t_sm}","{v_sm}"\n',
                encoding="utf-8",
            )
            out_opt = tmp / "opt_syn"
            se_audit.causal_state_estimation_benchmark(
                REPO_ROOT, out_opt, mathiesen_csv=math_syn, villanueva_s2_csv=vill_syn
            )
            with (out_opt / "filter_benchmark_summary.csv").open("r", encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            domains = {r["domain"] for r in rows}
            self.assertIn("opt_in_mathiesen_2020_perfusion", domains)
            self.assertIn("opt_in_villanueva_2025_doppler_s2", domains)
            opt_md = (out_opt / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("stride-3 (~33%)", opt_md)
            self.assertNotIn("30%-dropout", opt_md)

            # 6. Gate 2/3/4 failures with None CRLB / condition_number / NIS still publish diagnostic bundle
            real_fim = cse.compute_ovine_fim_and_crlb
            real_bench = cse.run_ovine_ekf_ukf_benchmark

            def _fim_with_none(cfg, dropout_step_stride=None):
                res = real_fim(cfg, dropout_step_stride=dropout_step_stride)
                res["regimes"]["full_combined"]["full_rank"] = False
                res["regimes"]["full_combined"]["condition_number"] = None
                res["regimes"]["full_combined"]["crlb_std"] = {p: None for p in cse.LATENT_PARAM_NAMES}
                return res

            def _bench_with_bad_nis(cfg):
                res = real_bench(cfg)
                res["scenarios"]["full_combined"]["ekf"]["mean_nis_per_dof"] = 10.0
                res["scenarios"]["full_combined"]["ukf"]["mean_nis_per_dof"] = 10.0
                res["scenarios"]["full_combined"]["ekf"]["mean_nees_per_dof"] = 10.0
                res["scenarios"]["full_combined"]["ukf"]["mean_nees_per_dof"] = 10.0
                return res

            diag_out = tmp / "diag_none_gate_fail"
            with (
                mock.patch.object(cse, "compute_ovine_fim_and_crlb", side_effect=_fim_with_none),
                mock.patch.object(cse, "run_ovine_ekf_ukf_benchmark", side_effect=_bench_with_bad_nis),
            ):
                with self.assertRaisesRegex(InputError, "verification gate"):
                    se_audit.causal_state_estimation_benchmark(REPO_ROOT, diag_out)
            self.assertTrue((diag_out / "state_estimation_report.json").is_file())
            self.assertTrue((diag_out / "verification_suite.csv").is_file())
            self.assertTrue((diag_out / "REPORT.md").is_file())
            diag_rep = json.loads((diag_out / "state_estimation_report.json").read_text(encoding="utf-8"))
            self.assertIs(diag_rep["all_verification_gates_passed"], False)
            diag_md = (diag_out / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("min_crlb_inflation=n/a", diag_md)
            self.assertIn("3/6", diag_md)
            for f in sorted(diag_out.iterdir()):
                if f.is_file():
                    raw = f.read_bytes()
                    self.assertNotIn(str(REPO_ROOT).encode("utf-8"), raw, f.name)
                    self.assertNotIn(str(tmp).encode("utf-8"), raw, f.name)

    @requires_local_evidence("mathiesen-perfusion-audit-2026-10-10-v5")
    @requires_local_evidence("villanueva-2025-fetal-coa-doppler-2026-12-08")
    def test_opt_in_local_villanueva_s2_and_mathiesen_extensions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            out_dir = tmp / "state-est-local"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cli_main([
                    "causal-state-estimation-benchmark",
                    "--root", str(REPO_ROOT),
                    "--mathiesen", str(MATHIESEN_LOCAL),
                    "--villanueva-s2", str(VILLANUEVA_S2_LOCAL),
                    "--out", str(out_dir),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(verify_bundle(out_dir, strict=True)["bytes_verified"])

            report = json.loads((out_dir / "state_estimation_report.json").read_bytes())
            receipt = json.loads((out_dir / "receipt.json").read_bytes())
            self.assertEqual(report["execution_mode"], "opt_in_local_empirical")
            self.assertTrue(report["artifacts_directory_consulted"])
            self.assertTrue(receipt["metadata"]["opt_in_mathiesen_supplied"])
            self.assertTrue(receipt["metadata"]["opt_in_villanueva_s2_supplied"])

            vs2 = report["opt_in_local_extensions"]["villanueva_2025_doppler_s2"]
            self.assertEqual(vs2["n_waveforms"], 56)
            self.assertEqual(vs2["n_cases"], 7)
            self.assertEqual(vs2["n_doppler_labels"], 8)
            self.assertEqual(vs2["waveforms_with_duplicate_timestamps"], 28)
            self.assertEqual(vs2["total_duplicate_timestamps_preserved"], 28)
            self.assertTrue(vs2["all_cov_psd"])
            self.assertLess(vs2["max_dropout_ekf_vs_ukf_diff"], 1e-8)

            m20 = report["opt_in_local_extensions"]["mathiesen_2020_perfusion"]
            self.assertEqual(m20["cortisol"]["n_runs_filtered"], 21)
            self.assertEqual(m20["tryptophan"]["n_runs_filtered"], 21)
            self.assertTrue(m20["cortisol"]["all_cov_psd"])
            self.assertTrue(m20["tryptophan"]["all_cov_psd"])
            self.assertGreater(
                m20["cortisol"]["median_none_k_loss_per_min"],
                m20["cortisol"]["median_carbenoxolone_k_loss_per_min"],
            )

            plan = json.loads((out_dir / "reproduction_plan.json").read_bytes())
            self.assertIn("external opt-in local CSV (not bundled)", plan["inputs"])


if __name__ == "__main__":
    unittest.main()
