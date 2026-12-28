"""Tests for Wave D Module 3B: Causal State Estimation (EKF/UKF) & FIM/CRLB Observability."""
from __future__ import annotations

import contextlib
import copy
import csv
import inspect
import io
import json
import math
import os
import shutil
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from local_evidence import requires_local_evidence
from wombmodels.artifacts import (
    EMPIRICAL_BENCHMARK_BUNDLE_KINDS,
    InputError,
    TrackedInputMissingError,
    VerificationGateError,
    sha256,
)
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

try:
    from tests.host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak
except ModuleNotFoundError:
    from host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak


def _make_filter_stub(
    *,
    param_std: float = 0.1,
    normalized_latent_rmse: float = 0.5,
    **overrides: object,
) -> dict[str, object]:
    stub: dict[str, object] = {
        "all_cov_psd": True,
        "min_cov_eigenvalue": 1e-4,
        "mean_nis_per_dof": 1.0,
        "mean_nees_per_dof": 1.0,
        "normalized_latent_rmse": normalized_latent_rmse,
        "final_param_posterior_std": {p: param_std for p in cse.LATENT_PARAM_NAMES},
    }
    stub.update(overrides)
    return stub


def _make_bench_stub(
    full_filter: dict[str, object],
    *,
    bulk_filter: dict[str, object] | None = None,
    dropout_filter: dict[str, object] | None = None,
) -> dict[str, object]:
    bulk = full_filter if bulk_filter is None else bulk_filter
    drop = full_filter if dropout_filter is None else dropout_filter
    return {
        "scenarios": {
            "bulk_only": {"ekf": bulk, "ukf": bulk},
            "full_combined": {"ekf": full_filter, "ukf": full_filter},
            "full_combined_50pct_dropout": {"ekf": drop, "ukf": drop},
        }
    }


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

        # Explicit step-by-step exact analytic Kalman oracle across the dt == 0.0 seam and masks
        eye2 = cse.eye(2)
        x_ref = list(x0)
        p_ref = cse.symmetrize(p0)
        for k in range(len(times)):
            if k > 0 and times[k] > times[k - 1]:
                x_ref = cse.mat_vec(a_mat, x_ref)
                p_ref = cse.symmetrize(cse.mat_add(cse.mat_mul(cse.mat_mul(a_mat, p_ref), cse.mat_t(a_mat)), q_cov))
            active = [i for i in range(2) if k > 0 and masks[k][i]]
            if active:
                c_act = [c_mat[i] for i in active]
                r_act = [[r_cov[r][c] for c in active] for r in active]
                y_act = [obs[k][i] for i in active]
                innov = [ya - yp for ya, yp in zip(y_act, cse.mat_vec(c_act, x_ref))]
                pc_t = cse.mat_mul(p_ref, cse.mat_t(c_act))
                s_mat = cse.symmetrize(cse.mat_add(cse.mat_mul(c_act, pc_t), r_act))
                k_gain = [cse.solve_spd_linear(s_mat, pc_t[i]) for i in range(2)]
                dx = cse.mat_vec(k_gain, innov)
                x_ref = [xi + dxi for xi, dxi in zip(x_ref, dx)]
                i_kc = cse.mat_sub(eye2, cse.mat_mul(k_gain, c_act))
                p_ref = cse.symmetrize(
                    cse.mat_add(
                        cse.mat_mul(cse.mat_mul(i_kc, p_ref), cse.mat_t(i_kc)),
                        cse.mat_mul(cse.mat_mul(k_gain, r_act), cse.mat_t(k_gain)),
                    )
                )
                nis_ref = cse.quadratic_form_inv(s_mat, innov)
                self.assertAlmostEqual(ekf["nis_series"][k], nis_ref, places=10)
                self.assertAlmostEqual(ukf["nis_series"][k], nis_ref, places=10)
            else:
                self.assertIsNone(ekf["nis_series"][k])
                self.assertIsNone(ukf["nis_series"][k])
            for i in range(2):
                self.assertAlmostEqual(ekf["states"][k][i], x_ref[i], places=10)
                self.assertAlmostEqual(ukf["states"][k][i], x_ref[i], places=10)
                for j in range(2):
                    self.assertAlmostEqual(ekf["covariances"][k][i][j], p_ref[i][j], places=10)
                    self.assertAlmostEqual(ukf["covariances"][k][i][j], p_ref[i][j], places=10)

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
        stub_filter = _make_filter_stub()
        stub_bench = _make_bench_stub(stub_filter)
        suite = cse.run_state_estimation_verification_suite(
            t38_cfg,
            cross_sectional_payloads={},
            tracked_perfusion_series=[],
            fim_full_result=fim_full_none,
            fim_dropout_result=fim_drop,
            ekf_ukf_benchmark=stub_bench,
            min_cross_sectional_cards=0,
            min_tracked_perfusion_series=0,
        )
        by_case = {c["case"]: c for c in suite["checks"]}
        g4 = by_case["sensor_dropout_crlb_and_rmse_degradation"]
        self.assertFalse(g4["passed"])
        self.assertTrue(all(v is None for v in g4["crlb_inflation_ratios_50pct_dropout"].values()))

    def test_gate3_none_diagnostics_gate4_nonpositive_and_ukf_nonfinite_weights(self) -> None:
        t38_cfg = json.loads((REPO_ROOT / T38_FIXTURE_REL).read_bytes())
        fim_full = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=None)
        fim_drop = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=2)

        for field in ("min_cov_eigenvalue", "mean_nis_per_dof", "mean_nees_per_dof"):
            with self.subTest(gate3_none_field=field):
                bad_filter = _make_filter_stub(**{field: None})
                good_filter = _make_filter_stub(
                    normalized_latent_rmse=1.0,
                    **{field: 1.0 if "dof" in field else 1e-4},
                )
                suite = cse.run_state_estimation_verification_suite(
                    t38_cfg,
                    cross_sectional_payloads={},
                    tracked_perfusion_series=[],
                    fim_full_result=fim_full,
                    fim_dropout_result=fim_drop,
                    ekf_ukf_benchmark=_make_bench_stub(
                        bad_filter, bulk_filter=good_filter, dropout_filter=good_filter
                    ),
                    min_cross_sectional_cards=0,
                    min_tracked_perfusion_series=0,
                )
                g3 = {c["case"]: c for c in suite["checks"]}["ekf_ukf_covariance_psd_and_calibration"]
                self.assertFalse(g3["passed"])

        fim_drop_zero = json.loads(json.dumps(fim_drop))
        fim_drop_zero["regimes"]["full_combined"]["crlb_std"] = {p: 0.0 for p in cse.LATENT_PARAM_NAMES}
        full_f = _make_filter_stub(param_std=0.1)
        drop_f = _make_filter_stub(param_std=-0.1)
        suite_g4 = cse.run_state_estimation_verification_suite(
            t38_cfg,
            cross_sectional_payloads={},
            tracked_perfusion_series=[],
            fim_full_result=fim_full,
            fim_dropout_result=fim_drop_zero,
            ekf_ukf_benchmark=_make_bench_stub(full_f, dropout_filter=drop_f),
            min_cross_sectional_cards=0,
            min_tracked_perfusion_series=0,
        )
        g4 = {c["case"]: c for c in suite_g4["checks"]}["sensor_dropout_crlb_and_rmse_degradation"]
        self.assertFalse(g4["passed"])
        self.assertTrue(all(v is None for v in g4["crlb_inflation_ratios_50pct_dropout"].values()))
        self.assertTrue(all(v is None for v in g4["ekf_posterior_std_inflation_ratios"].values()))

        with self.assertRaises(InputError):
            cse.run_continuous_discrete_ukf(
                times=[0.0, 1.0],
                observations=[[0.0], [0.1]],
                x0=[0.0],
                p0=[[1.0]],
                q_cov=[[0.1]],
                r_cov=[[0.1]],
                f_step=lambda x, dt, k: list(x),
                h_obs=lambda x, k: [x[0]],
                alpha=1e200,
                beta=0.0,
                kappa=1.0,
            )

    def test_diagnostic_counters_update_at_t0_removed_jacobian_lazy_and_adapter_exports(self) -> None:
        from wombmodels.engineering import _t37_t38_adapter as adapter

        for sym in (
            "validate_t38_base_params",
            "build_t37_params_from_augmented_state",
            "ovine_augmented_step",
            "ovine_augmented_observe",
            "simulate_ovine_fault_trajectory",
            "ALL_OVINE_OBS_CHANNELS",
            "AUGMENTED_OVINE_STATE_NAMES",
            "LATENT_PARAM_NAMES",
            "SENSOR_REGIME_CHANNELS",
        ):
            self.assertIs(getattr(cse, sym), getattr(adapter, sym))

        # Clean one-way ownership split: adapter holds T37/T38 state/channel constants without cyclic import;
        # OVINE_OBS_SIGMAS & EXPECTED_FIM_RANKS live exclusively on cse; KNOWN_CROSS_SECTIONAL_CARDS lives on audit.
        self.assertIn("AUGMENTED_OVINE_STATE_NAMES", adapter.__dict__)
        self.assertIn("LATENT_PARAM_NAMES", adapter.__dict__)
        self.assertIn("OVINE_OBS_SIGMAS", cse.__dict__)
        self.assertIn("EXPECTED_FIM_RANKS", cse.__dict__)
        self.assertFalse(hasattr(adapter, "OVINE_OBS_SIGMAS"))
        self.assertFalse(hasattr(adapter, "EXPECTED_FIM_RANKS"))
        self.assertFalse(hasattr(cse, "KNOWN_CROSS_SECTIONAL_CARDS"))
        self.assertIn("KNOWN_CROSS_SECTIONAL_CARDS", se_audit.__dict__)
        with self.assertRaises(AttributeError):
            getattr(adapter, "NONEXISTENT_ADAPTER_SYMBOL")

        # No stale "Merwe" wording in causal_state_estimation docstrings
        self.assertNotIn("Merwe", cse.__doc__ or "")
        self.assertNotIn("Merwe", cse.run_continuous_discrete_ukf.__doc__ or "")

        # known_cross_sectional_ids (incl. str/bytes rejection) & threshold customization
        custom_payload = {"dataset_id": "custom-xs-card", "observations": []}
        for bad_ids in ("custom-xs-card", b"custom-xs-card"):
            with self.assertRaises(InputError):
                cse.validate_timeseries_dataset_eligibility(
                    custom_payload, known_cross_sectional_ids=bad_ids  # type: ignore[arg-type]
                )
        with self.assertRaisesRegex(InputError, "custom-xs-card"):
            cse.validate_timeseries_dataset_eligibility(
                custom_payload, known_cross_sectional_ids=["custom-xs-card"]
            )
        with self.assertRaisesRegex(InputError, "custom-reason-xyz"):
            cse.validate_timeseries_dataset_eligibility(
                custom_payload, known_cross_sectional_ids={"custom-xs-card": "custom-reason-xyz"}
            )

        t38_cfg = json.loads((REPO_ROOT / T38_FIXTURE_REL).read_bytes())
        fim_full = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=None)
        fim_drop = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=2)
        custom_bench = _make_bench_stub(_make_filter_stub())
        for bad_thresh_kw in (
            {"min_cross_sectional_cards": True},
            {"min_cross_sectional_cards": -1},
            {"min_tracked_perfusion_series": True},
            {"min_tracked_perfusion_series": -1},
        ):
            with self.assertRaises(InputError):
                cse.run_state_estimation_verification_suite(
                    t38_cfg,
                    cross_sectional_payloads={},
                    tracked_perfusion_series=[],
                    fim_full_result=fim_full,
                    fim_dropout_result=fim_drop,
                    ekf_ukf_benchmark=custom_bench,
                    **bad_thresh_kw,  # type: ignore[arg-type]
                )
        longitudinal_payload = {
            "dataset_id": "eligible-longitudinal",
            "observations": [
                {
                    "independent_unit": {"id": "unit-1"},
                    "developmental_interval": {"start": 0.0, "end": 60.0},
                    "observation": {"measurement_time": t_val, "value": 1.0 - 0.01 * t_val},
                }
                for t_val in (0.0, 15.0, 30.0)
            ],
        }
        for bad_ids in ("not-a-collection", b"bytes", bytearray(b"abc"), 123):
            with self.subTest(bad_known_cross_sectional_ids=repr(bad_ids)):
                with self.assertRaises(InputError):
                    cse.run_state_estimation_verification_suite(
                        t38_cfg,
                        cross_sectional_payloads={"eligible": longitudinal_payload},
                        tracked_perfusion_series=[],
                        fim_full_result=fim_full,
                        fim_dropout_result=fim_drop,
                        ekf_ukf_benchmark=custom_bench,
                        known_cross_sectional_ids=bad_ids,  # type: ignore[arg-type]
                        min_cross_sectional_cards=1,
                        min_tracked_perfusion_series=0,
                    )
                with self.assertRaises(InputError):
                    cse.run_state_estimation_verification_suite(
                        t38_cfg,
                        cross_sectional_payloads={},
                        tracked_perfusion_series=[],
                        fim_full_result=fim_full,
                        fim_dropout_result=fim_drop,
                        ekf_ukf_benchmark=custom_bench,
                        known_cross_sectional_ids=bad_ids,  # type: ignore[arg-type]
                        min_cross_sectional_cards=0,
                        min_tracked_perfusion_series=0,
                    )
        custom_suite = cse.run_state_estimation_verification_suite(
            t38_cfg,
            cross_sectional_payloads={"card1": custom_payload},
            tracked_perfusion_series=[],
            fim_full_result=fim_full,
            fim_dropout_result=fim_drop,
            ekf_ukf_benchmark=custom_bench,
            known_cross_sectional_ids={"custom-xs-card": "custom-reason-xyz"},
            min_cross_sectional_cards=1,
            min_tracked_perfusion_series=1,
        )
        custom_by_case = {c["case"]: c for c in custom_suite["checks"]}
        self.assertTrue(custom_by_case["cross_sectional_dataset_eligibility_rejection"]["passed"])
        self.assertIn(
            "custom-reason-xyz",
            custom_by_case["cross_sectional_dataset_eligibility_rejection"]["rejection_reasons"]["card1"],
        )
        self.assertFalse(custom_by_case["real_tracked_perfusion_ekf_ukf_convergence"]["passed"])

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

    def test_positive_perfusion_step_recovery_doppler_and_ukf_param_oracles(self) -> None:
        # 1. _perfusion_exact_step vs fine RK4 integration
        k_mf_true = 0.012
        k_loss_true = 0.005
        x_start = [100.0, 10.0, math.log(k_mf_true), math.log(k_loss_true)]
        dt_total = 30.0
        exact_out = cse._perfusion_exact_step(x_start, dt_total)

        def _rhs(cm: float, cf: float) -> tuple[float, float]:
            return (-(k_mf_true + k_loss_true) * cm + k_mf_true * cf, k_mf_true * cm - k_mf_true * cf)

        cm_rk, cf_rk = x_start[0], x_start[1]
        n_rk = 2000
        h = dt_total / n_rk
        for _ in range(n_rk):
            k1m, k1f = _rhs(cm_rk, cf_rk)
            k2m, k2f = _rhs(cm_rk + 0.5 * h * k1m, cf_rk + 0.5 * h * k1f)
            k3m, k3f = _rhs(cm_rk + 0.5 * h * k2m, cf_rk + 0.5 * h * k2f)
            k4m, k4f = _rhs(cm_rk + h * k3m, cf_rk + h * k3f)
            cm_rk += (h / 6.0) * (k1m + 2.0 * k2m + 2.0 * k3m + k4m)
            cf_rk += (h / 6.0) * (k1f + 2.0 * k2f + 2.0 * k3f + k4f)
        self.assertAlmostEqual(exact_out[0], cm_rk, places=10)
        self.assertAlmostEqual(exact_out[1], cf_rk, places=10)
        self.assertEqual(exact_out[2], x_start[2])
        self.assertEqual(exact_out[3], x_start[3])

        # 2. Mass conservation as k_loss -> 0 (floor exp(-14)) & semigroup composition
        x_cons = [80.0, 20.0, math.log(0.02), -14.0]
        x_cons_after = cse._perfusion_exact_step(x_cons, 10.0)
        mass_drift_zero_loss = abs((x_cons_after[0] + x_cons_after[1]) - 100.0)
        x_loss_after = cse._perfusion_exact_step([80.0, 20.0, math.log(0.02), math.log(0.01)], 10.0)
        mass_drift_lossy = abs((x_loss_after[0] + x_loss_after[1]) - 100.0)
        self.assertLess(mass_drift_zero_loss, 1e-3)
        self.assertLess(mass_drift_zero_loss, mass_drift_lossy * 1e-3)

        step_split = cse._perfusion_exact_step(cse._perfusion_exact_step(x_start, 7.5), 22.5)
        self.assertAlmostEqual(step_split[0], exact_out[0], places=12)
        self.assertAlmostEqual(step_split[1], exact_out[1], places=12)
        self.assertEqual(cse._perfusion_exact_step(x_start, 0.0), x_start)

        # 3. Synthetic known-(k_mf, k_loss) filter_closed_circuit_perfusion_series accuracy
        times_min = [float(10 * i) for i in range(25)]
        state_syn = [100.0, 0.0, math.log(0.01), math.log(0.004)]
        c_m_syn = [state_syn[0]]
        c_f_syn = [state_syn[1]]
        for _ in range(1, len(times_min)):
            state_syn = cse._perfusion_exact_step(state_syn, 10.0)
            c_m_syn.append(state_syn[0])
            c_f_syn.append(state_syn[1])
        perf_res = cse.filter_closed_circuit_perfusion_series(
            times_min=times_min,
            c_maternal=c_m_syn,
            c_fetal=c_f_syn,
            label="syn_known_rates",
            unit="nM",
        )
        for mode in ("paired_ekf", "paired_ukf"):
            self.assertTrue(perf_res[mode]["all_cov_psd"])
            self.assertLess(perf_res[mode]["maternal_rmse"], 2.0)
            self.assertLess(perf_res[mode]["fetal_rmse"], 2.0)
            self.assertAlmostEqual(perf_res[mode]["final_k_mf_per_min"], 0.01, delta=0.004)
            self.assertAlmostEqual(perf_res[mode]["final_k_loss_per_min"], 0.004, delta=0.002)

        # 4. Clean-checkout filter_doppler_waveform(dropout_stride=3) with duplicate dt == 0.0 timestamp
        t_dop = [0.0, 0.05, 0.10, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50]
        v_dop = [0.0, 18.0, 36.0, 36.0, 30.0, 22.0, 15.0, 10.0, 6.0, 3.0, 1.0, 0.0]
        dop_res = cse.filter_doppler_waveform(
            times_s=t_dop,
            velocities=v_dop,
            case_id="syn-case",
            doppler_label="MCA",
            dropout_stride=3,
        )
        self.assertGreater(dop_res["dropout_n_heldout"], 0)
        self.assertEqual(dop_res["duplicate_timestamp_count"], 1)
        self.assertTrue(dop_res["all_cov_psd"])
        self.assertLess(dop_res["dropout_ekf_vs_ukf_max_abs_diff"], 1e-8)

        # 5. Bounded interior/upper-bound UKF domain safety & pre-flight wc ruling
        seen_s0: list[float] = []

        def _bounded_h(s: list[float], _k: int) -> list[float]:
            seen_s0.append(s[0])
            return [s[0]]

        ukf_pos_nondef = cse.run_continuous_discrete_ukf(
            times=[0.0, 1.0, 2.0, 3.0],
            observations=[None, [0.95], [1.0], [0.85]],
            x0=[0.5, 0.2],
            p0=[[0.30, 0.05], [0.05, 0.20]],
            q_cov=[[1e-3, 0.0], [0.0, 1e-3]],
            r_cov=[[0.05]],
            f_step=lambda s, _dt, _k: [s[0], s[1]],
            h_obs=_bounded_h,
            state_bounds=[(0.0, 1.0), (0.0, 1.0)],
            alpha=1.0,
            beta=2.0,
            kappa=1.0,
        )
        self.assertTrue(ukf_pos_nondef["all_cov_psd"])
        self.assertTrue(seen_s0)
        self.assertTrue(all(0.0 <= v <= 1.0 for v in seen_s0))
        self.assertTrue(all(0.0 <= st[0] <= 1.0 for st in ukf_pos_nondef["states"]))

        # Negative wc tuple rejected fail-closed per Schur-complement SPD contract
        with self.assertRaises(InputError):
            cse.run_continuous_discrete_ukf(
                times=[0.0, 1.0],
                observations=[None, [0.5]],
                x0=[0.5, 0.2],
                p0=[[0.30, 0.05], [0.05, 0.20]],
                q_cov=[[1e-3, 0.0], [0.0, 1e-3]],
                r_cov=[[0.05]],
                f_step=lambda s, _dt, _k: list(s),
                h_obs=lambda s, _k: [s[0]],
                alpha=0.5,
                beta=2.0,
                kappa=0.0,
            )

    def test_wave_d_r4_cse_hardening_signatures_validation_counters_and_memo_parity(self) -> None:
        # 1. Private _pred_cache omitted from public EKF/UKF signatures, exact parity with _impl
        for fn in (cse.run_continuous_discrete_ekf, cse.run_continuous_discrete_ukf):
            self.assertNotIn("_pred_cache", inspect.signature(fn).parameters)
            self.assertNotIn("_step1_pred_cache", inspect.signature(fn).parameters)

        t_lin = [0.0, 1.0, 2.0]
        obs_lin = [[0.0], [0.8], [1.5]]
        kw_lin = dict(
            times=t_lin,
            observations=obs_lin,
            x0=[0.2],
            p0=[[0.5]],
            q_cov=[[0.01]],
            r_cov=[[0.05]],
            f_step=lambda s, _dt, _k: [0.95 * s[0]],
            h_obs=lambda s, _k: [s[0]],
        )
        ekf_pub = cse.run_continuous_discrete_ekf(**kw_lin)
        ekf_impl = cse._run_continuous_discrete_ekf_impl(**kw_lin, _pred_cache={})
        self.assertEqual(ekf_pub["states"], ekf_impl["states"])
        self.assertEqual(ekf_pub["covariances"], ekf_impl["covariances"])
        ukf_pub = cse.run_continuous_discrete_ukf(**kw_lin)
        ukf_impl = cse._run_continuous_discrete_ukf_impl(**kw_lin, _pred_cache={})
        self.assertEqual(ukf_pub["states"], ukf_impl["states"])
        self.assertEqual(ukf_pub["covariances"], ukf_impl["covariances"])

        # 2. sens_full OvineSensitivityTrajectories provenance & reuse parity in compute_ovine_fim_and_crlb
        t38_cfg = json.loads((REPO_ROOT / T38_FIXTURE_REL).read_bytes())
        sens_full = cse.compute_ovine_sensitivity_trajectories(t38_cfg)
        self.assertIsInstance(sens_full, cse.OvineSensitivityTrajectories)
        fim_direct = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=2)
        fim_reused = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=2, sens_full=sens_full)
        self.assertEqual(fim_direct, fim_reused)
        with self.assertRaises(InputError):
            cse.compute_ovine_fim_and_crlb(t38_cfg, sens_full=sens_full.sensitivities[:3])
        with self.assertRaisesRegex(InputError, "provenance"):
            cse.compute_ovine_fim_and_crlb(
                t38_cfg,
                theta_nominal=(0.20, 0.75, 0.35, 3.0),
                sens_full=sens_full,
            )
        changed_cfg = copy.deepcopy(t38_cfg)
        changed_cfg["hemodynamics"]["arterial"]["reference_volume_mL"] *= 1.01
        with self.assertRaisesRegex(InputError, "provenance.*base parameters"):
            cse.compute_ovine_fim_and_crlb(changed_cfg, sens_full=sens_full)

        # 3. Q(dt) memoization parity in filter_doppler_waveform across repeated & mixed dt intervals
        dop_rep = cse.filter_doppler_waveform(
            times_s=[0.0, 0.1, 0.2, 0.25, 0.35, 0.45, 0.5, 0.6, 0.7],
            velocities=[0.0, 12.0, 24.0, 22.0, 20.0, 14.0, 8.0, 3.0, 0.0],
            case_id="memo",
            doppler_label="MCA",
            dropout_stride=3,
        )
        # Doppler 3-filter PSD flags, UKF dropout NIS, EKF/UKF parity, and UKF jitter counter (no ukf_full)
        self.assertIs(dop_rep["ekf_full_all_cov_psd"], True)
        self.assertIs(dop_rep["ekf_dropout_all_cov_psd"], True)
        self.assertIs(dop_rep["ukf_dropout_all_cov_psd"], True)
        self.assertNotIn("ukf_full_all_cov_psd", dop_rep)
        self.assertIsInstance(dop_rep["ukf_dropout_mean_nis_per_dof"], float)
        self.assertTrue(
            math.isfinite(dop_rep["ukf_dropout_mean_nis_per_dof"])
            and dop_rep["ukf_dropout_mean_nis_per_dof"] > 0.0
        )
        self.assertLess(dop_rep["dropout_ekf_vs_ukf_max_abs_diff"], 1e-10)
        self.assertIsInstance(dop_rep["ukf_dropout_cholesky_jitter_fallbacks"], int)

        # Extreme dt0 producing overflowable v1_init rejected fail-closed
        with self.assertRaisesRegex(InputError, "velocity derivative"):
            cse.filter_doppler_waveform(
                times_s=[0.0, 1e-20, 0.1, 0.2, 0.3, 0.4],
                velocities=[0.0, 100.0, 50.0, 20.0, 10.0, 0.0],
                case_id="extreme_dt",
                doppler_label="MCA",
            )

        # 4. 4 diagnostic counters forwarded for all 4 perfusion modes
        perf = cse.filter_closed_circuit_perfusion_series(
            times_min=[0.0, 10.0, 20.0, 30.0, 40.0, 50.0],
            c_maternal=[100.0, 82.0, 68.0, 56.0, 47.0, 39.0],
            c_fetal=[0.0, 8.0, 14.0, 19.0, 23.0, 26.0],
            label="counters",
            unit="nM",
        )
        for mode_key in ("paired_ekf", "paired_ukf", "fetal_dropout_ekf", "fetal_dropout_ukf"):
            for ck in (
                "state_bound_clamps",
                "cholesky_jitter_fallbacks",
                "sigma_ray_secant_evals",
                "sigma_degenerate_fallbacks",
            ):
                self.assertIn(ck, perf[mode_key])
                self.assertIsInstance(perf[mode_key][ck], int)

        # 5. Jacobian finiteness, eps_rel/eps_abs bounds, _min_eigenvalue_fast NaN/Inf, _finalize_filter_result non-finite eig
        j_abs_only = cse.central_diff_jacobian(lambda s: [s[0] * s[0]], [3.0], eps_rel=0.0, eps_abs=1e-6)
        self.assertAlmostEqual(j_abs_only[0][0], 6.0, places=6)
        j_rel_only = cse.central_diff_jacobian(lambda s: [s[0] * s[0]], [3.0], eps_rel=1e-6, eps_abs=0.0)
        self.assertAlmostEqual(j_rel_only[0][0], 6.0, places=6)
        with self.assertRaises(InputError):
            cse.central_diff_jacobian(lambda s: [s[0]], [1.0], eps_rel=0.0, eps_abs=0.0)
        with self.assertRaises(InputError):
            cse.central_diff_jacobian(lambda s: [s[0]], [0.0], eps_rel=1e-6, eps_abs=0.0)
        for bad_mat in ([[float("nan")]], [[1.0, float("inf")], [float("inf"), 1.0]], [[1.0, 0.0, 0.0], [0.0, float("nan"), 0.0], [0.0, 0.0, 1.0]]):
            with self.assertRaises(InputError):
                cse._min_eigenvalue_fast(bad_mat)
        with self.assertRaises(InputError):
            cse.central_diff_jacobian(lambda s: [s[0]] if s[0] >= 0.5 else [s[0], 1.0], [0.5], y0=[0.5])
        with self.assertRaises(InputError):
            cse.central_diff_jacobian(lambda s: [float("nan")] if s[0] > 0.5 else [s[0]], [0.5], y0=[0.5])
        for bad_f_jac in (
            lambda s, dt, k: [[1.0]],  # wrong row count
            lambda s, dt, k: [[1.0, 0.0], [0.0]],  # ragged row
            lambda s, dt, k: [[1.0, float("nan")], [0.0, 1.0]],  # non-finite
        ):
            with self.assertRaises(InputError):
                cse.run_continuous_discrete_ekf(
                    times=[0.0, 1.0],
                    observations=[None, [0.1]],
                    x0=[0.1, 0.2],
                    p0=[[0.1, 0.0], [0.0, 0.1]],
                    q_cov=[[0.01, 0.0], [0.0, 0.01]],
                    r_cov=[[0.1]],
                    f_step=lambda s, _dt, _k: list(s),
                    h_obs=lambda s, _k: [s[0]],
                    f_jac=bad_f_jac,
                )
        for bad_h_jac in (
            lambda s, k: [[1.0, 0.0], [0.0, 1.0]],  # wrong row count (expected 1x2)
            lambda s, k: [[float("inf"), 0.0]],  # non-finite
        ):
            with self.assertRaises(InputError):
                cse.run_continuous_discrete_ekf(
                    times=[0.0, 1.0],
                    observations=[None, [0.1]],
                    x0=[0.1, 0.2],
                    p0=[[0.1, 0.0], [0.0, 0.1]],
                    q_cov=[[0.01, 0.0], [0.0, 0.01]],
                    r_cov=[[0.1]],
                    f_step=lambda s, _dt, _k: list(s),
                    h_obs=lambda s, _k: [s[0]],
                    h_jac=bad_h_jac,
                )
        with self.assertRaises(InputError):
            cse._finalize_filter_result(
                filter_kind="ekf",
                n=1,
                states_est=[[0.0]],
                covs_est=[[[1.0]]],
                nis_values=[None],
                nis_dofs=[],
                nees_values=[],
                has_true_states=False,
                all_cov_psd=True,
                min_eigs=[float("nan")],
                compute_min_eigenvalue=True,
                zero_dt_count=0,
                dropout_steps=0,
                state_bound_clamps=0,
                cholesky_jitter_fallbacks=0,
                sigma_ray_secant_evals=0,
                sigma_degenerate_fallbacks=0,
            )

        # 6. Public entrypoint domain/shape validations (including boundary f_shunt == 0.0 one-sided FD)
        with self.assertRaises(InputError):
            cse.symmetrize([])
        with self.assertRaises(InputError):
            cse.symmetrize([[1.0, 2.0]])
        with self.assertRaises(InputError):
            cse.invert_symmetric_matrix([[1.0]], pivot_tol=0.0)
        with self.assertRaises(InputError):
            cse.min_eigenvalue_symmetric([[1.0, float("nan")], [float("nan"), 1.0]])
        with self.assertRaises(InputError):
            cse.quadratic_form_inv([[1.0, 0.0], [0.0, 1.0]], [1.0])
        with self.assertRaises(InputError):
            cse.fim_spectral_crlb([[1.0]], ["a"], rtol=0.0)
        with self.assertRaises(InputError):
            cse.fim_spectral_crlb([[1.0]], ["a", "b"])
        with self.assertRaises(InputError):
            cse.run_exact_linear_kalman(
                a_mat=[[1.0]],
                c_mat=[[1.0, 0.0]],  # wrong col count
                q_cov=[[0.1]],
                r_cov=[[0.1]],
                x0=[0.0],
                p0=[[1.0]],
                observations=[[0.0]],
            )
        # f_shunt == 0.0 is valid (one-sided FD fallback in compute_ovine_fim_and_crlb), f_shunt < 0 or >= 1.0 is rejected
        zero_shunt_bench = cse.run_ovine_ekf_ukf_benchmark(
            t38_cfg, theta_true=(0.0, 0.75, 0.35, 3.0), times=(0.0, 5.0), n_seeds=1
        )
        self.assertIn("scenarios", zero_shunt_bench)
        fim_zero_shunt = cse.compute_ovine_fim_and_crlb(
            t38_cfg, theta_nominal=(0.0, 0.75, 0.35, 3.0), dropout_step_stride=2
        )
        self.assertTrue(fim_zero_shunt["regimes"]["full_combined"]["full_rank"])
        fim_near_zero_shunt = cse.compute_ovine_fim_and_crlb(
            t38_cfg, theta_nominal=(0.001, 0.75, 0.35, 3.0), dropout_step_stride=2
        )
        self.assertIn("regimes", fim_near_zero_shunt)
        for bad_theta in ((-0.01, 0.75, 0.35, 3.0), (1.0, 0.75, 0.35, 3.0), (0.25, 0.0, 0.35, 3.0)):
            with self.assertRaises(InputError):
                cse.compute_ovine_fim_and_crlb(t38_cfg, theta_nominal=bad_theta)
        with self.assertRaises(InputError):
            cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=True)  # type: ignore[arg-type]
        with self.assertRaises(InputError):
            cse.compute_ovine_fim_and_crlb(t38_cfg, times=(0.0, 0.0))
        with self.assertRaises(InputError):
            cse.run_ovine_ekf_ukf_benchmark(t38_cfg, n_seeds=0)
        with self.assertRaises(InputError):
            cse.filter_closed_circuit_perfusion_series(
                times_min=[0.0, 20.0, 10.0, 30.0],
                c_maternal=[100.0, 80.0, 90.0, 70.0],
                c_fetal=[0.0, 10.0, 5.0, 15.0],
            )


class CausalStateEstimationBenchmarkTests(unittest.TestCase):
    _shared_tmp: tempfile.TemporaryDirectory[str]
    _ext_cwd: Path
    _clean_out: Path
    _clean_rc: int
    _clean_receipt: dict
    _clean_report: dict
    _clean_manifest: dict

    @classmethod
    def setUpClass(cls) -> None:
        cls._shared_tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._shared_tmp.cleanup)
        tmp_root = Path(cls._shared_tmp.name)
        cls._ext_cwd = tmp_root / "ext_cwd"
        cls._ext_cwd.mkdir()
        cls._clean_out = tmp_root / "state-est-bundle"
        old_cwd = Path.cwd()
        try:
            os.chdir(cls._ext_cwd)
            with contextlib.redirect_stdout(io.StringIO()):
                cls._clean_rc = cli_main(
                    ["causal-state-estimation-benchmark", "--root", ".", "--out", str(cls._clean_out)]
                )
        finally:
            os.chdir(old_cwd)
        cls._clean_receipt = json.loads((cls._clean_out / "receipt.json").read_bytes())
        cls._clean_report = json.loads((cls._clean_out / "state_estimation_report.json").read_bytes())
        cls._clean_manifest = json.loads((cls._clean_out / "input_manifest.json").read_bytes())

    def test_clean_checkout_cli_external_cwd_provenance_and_gate_tampering(self) -> None:
        out_dir = self._clean_out
        self.assertEqual(self._clean_rc, 0)

        ver = verify_bundle(out_dir, strict=True)
        self.assertTrue(ver["bytes_verified"], ver)
        ver_rec = verification_receipt(out_dir, strict=True)
        self.assertLess(len(json.dumps(ver_rec).encode("utf-8")), 6_000)
        receipt_bytes = (out_dir / "receipt.json").read_bytes()
        self.assertLess(len(receipt_bytes), 25_000)

        receipt = self._clean_receipt
        report = self._clean_report
        manifest = self._clean_manifest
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

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # Fast fail-closed preflight on dangling symlink --out and nonexistent --root
            dangling = tmp / "dangling_se_out"
            try:
                dangling.symlink_to(tmp / "no_target")
            except (OSError, NotImplementedError):
                pass
            else:
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm_d:
                    cli_main(["causal-state-estimation-benchmark", "--root", ".", "--out", str(dangling)])
                self.assertEqual(cm_d.exception.code, 2)
            with self.assertRaises(TrackedInputMissingError):
                se_audit.causal_state_estimation_benchmark(tmp / "no_such_root", tmp / "bad_se_api")
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm_r:
                cli_main([
                    "causal-state-estimation-benchmark",
                    "--root", str(tmp / "no_such_root"),
                    "--out", str(tmp / "bad_se_out"),
                ])
            self.assertEqual(cm_r.exception.code, 2)

            # Gate-tampering test on a relocated copy: flipping one pinned gate and re-signing receipt must fail strict verification
            tamper_dir = tmp / "tamper-bundle"
            shutil.copytree(out_dir, tamper_dir)
            tampered_report = json.loads(json.dumps(report))
            tampered_report["verification_suite"]["checks"][1]["passed"] = False
            tampered_bytes = json.dumps(tampered_report, indent=2, sort_keys=True).encode("utf-8") + b"\n"
            (tamper_dir / "state_estimation_report.json").write_bytes(tampered_bytes)
            tamper_rec = json.loads(json.dumps(receipt))
            tamper_rec["outputs"]["state_estimation_report.json"]["sha256"] = sha256(tampered_bytes)
            tamper_rec["outputs"]["state_estimation_report.json"]["size_bytes"] = len(tampered_bytes)
            (tamper_dir / "receipt.json").write_bytes(
                json.dumps(tamper_rec, indent=2, sort_keys=True).encode("utf-8") + b"\n"
            )
            tampered = verify_bundle(tamper_dir, strict=True)
            self.assertFalse(tampered["bytes_verified"])
            self.assertTrue(tampered["errors"])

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

        # Zero host-path leak check (including Windows JSON-escaped paths)
        for f in sorted(out_dir.iterdir()):
            if f.is_file():
                _assert_no_host_path_leak(
                    self, f.read_bytes(), REPO_ROOT, Path(self._shared_tmp.name), label=f.name
                )

        # Verify upgraded REPORT.md, filter_benchmark_summary.csv, and numeric CSV empty-cell fallback ("")
        md = (out_dir / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn("Scope & Non-Clinical Notice (Decision D29):", md)
        self.assertIn("CRLB `delta_r_u` (mmHg*s/mL)", md)
        self.assertIn("n_seeds=2", md)
        self.assertIn("normalized_prior_std", md)
        self.assertIn("cumulative sums across all", md)
        self.assertIn("state_bound_clamps", md)
        self.assertIn("sigma_ray_secant_evals", md)
        self.assertIn("filter_benchmark_summary.csv", md)
        self.assertIn("fim_crlb_summary.csv", md)
        self.assertIn("verification_suite.csv", md)
        self.assertIn("## Limitations", md)
        with (out_dir / "verification_suite.csv").open("r", encoding="utf-8", newline="") as fh:
            v_rows = {r["check_id"]: r for r in csv.DictReader(fh)}
        fim_metric = v_rows["fim_rank_progression_2_3_3_4_and_crlb"]["summary_metric"]
        self.assertIn(
            "ranks=(bulk_only=2, bulk_plus_regional_do2=3, bulk_plus_pre_remixing=3, full_combined=4)",
            fim_metric,
        )
        self.assertNotIn("{", fim_metric)
        self.assertIn("limitations", report)
        for lim in report["limitations"]:
            self.assertIn(lim, md)
        with (out_dir / "filter_benchmark_summary.csv").open("r", encoding="utf-8", newline="") as fh:
            f_rows = list(csv.reader(fh))
        self.assertEqual(tuple(f_rows[0]), se_audit.FILTER_CSV_COLUMNS)
        self.assertIn("specimen_or_seed_label", f_rows[0])
        self.assertIn("rmse_unit", f_rows[0])
        self.assertNotIn("unit_label", f_rows[0])
        for row in f_rows[1:]:
            for col_name, cell in zip(f_rows[0], row):
                if col_name in {
                    "min_cov_eigenvalue",
                    "mean_nis_per_dof",
                    "mean_nees_per_dof",
                    "primary_rmse",
                    "heldout_dropout_rmse",
                }:
                    self.assertNotEqual(cell, "n/a", f"unexpected 'n/a' in numeric CSV column {col_name}")
        with (out_dir / "fim_crlb_summary.csv").open("r", encoding="utf-8", newline="") as fh:
            fim_rows = list(csv.reader(fh))
        for row in fim_rows[1:]:
            for col_name, cell in zip(fim_rows[0], row):
                if col_name.startswith("crlb_") or col_name == "condition_number":
                    self.assertNotEqual(cell, "n/a", f"unexpected 'n/a' in FIM numeric CSV column {col_name}")

    def _cached_ovine_bench(self) -> dict:
        bench = copy.deepcopy(self._clean_report["ovine_ekf_ukf_monte_carlo"])
        order = (
            "bulk_only",
            "bulk_plus_regional_do2",
            "bulk_plus_pre_remixing",
            "full_combined",
            "full_combined_50pct_dropout",
        )
        bench["scenarios"] = {k: bench["scenarios"][k] for k in order}
        return bench

    def test_wave_d_r4_entry_points_opt_in_limits_and_gate_failure_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)

            # 1. Compatibility wrapper accepting repo_root=None matches shared canonical output bytes
            out_compat = tmp / "compat_none"
            with (
                mock.patch.object(cse, "compute_ovine_sensitivity_trajectories", return_value=None),
                mock.patch.object(
                    cse,
                    "compute_ovine_fim_and_crlb",
                    side_effect=lambda _cfg, dropout_step_stride=None, **_kw: copy.deepcopy(
                        self._clean_report["ovine_fim_crlb_50pct_dropout" if dropout_step_stride else "ovine_fim_crlb_full"]
                    ),
                ),
                mock.patch.object(
                    cse,
                    "run_ovine_ekf_ukf_benchmark",
                    side_effect=lambda _cfg: self._cached_ovine_bench(),
                ),
            ):
                rec_compat = se_audit.run_state_estimation_benchmark(out_compat, repo_root=None)
            self.assertEqual(rec_compat["bundle_kind"], RESULT_KIND)
            self.assertEqual(rec_compat["outputs"], self._clean_receipt["outputs"])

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
            v_sm = ",".join(f"{25.0 * math.sin(math.pi * i / 11.0):.2f}" for i in range(12))
            vill_syn.write_text(
                "Case,Doppler Label,Time,Velocity\n"
                f'Case1,MCA,"{t_sm}","{v_sm}"\n',
                encoding="utf-8",
            )
            out_opt = tmp / "opt_syn"
            with (
                mock.patch.object(cse, "compute_ovine_sensitivity_trajectories", return_value=None),
                mock.patch.object(
                    cse,
                    "compute_ovine_fim_and_crlb",
                    side_effect=lambda _cfg, dropout_step_stride=None, **_kw: copy.deepcopy(
                        self._clean_report["ovine_fim_crlb_50pct_dropout" if dropout_step_stride else "ovine_fim_crlb_full"]
                    ),
                ),
                mock.patch.object(
                    cse,
                    "run_ovine_ekf_ukf_benchmark",
                    side_effect=lambda _cfg: self._cached_ovine_bench(),
                ),
            ):
                se_audit.causal_state_estimation_benchmark(
                    REPO_ROOT, out_opt, mathiesen_csv=math_syn, villanueva_s2_csv=vill_syn
                )
            with (out_opt / "filter_benchmark_summary.csv").open("r", encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            domains = {r["domain"] for r in rows}
            self.assertIn("opt_in_mathiesen_2020_perfusion", domains)
            self.assertIn("opt_in_villanueva_2025_doppler_s2", domains)
            # Doppler UKF row carries finite mean_nis_per_dof and empty primary_rmse/min_cov_eigenvalue
            dop_ukf = next(
                r for r in rows
                if r["domain"] == "opt_in_villanueva_2025_doppler_s2" and r["filter_kind"] == "ukf"
            )
            self.assertNotEqual(dop_ukf["mean_nis_per_dof"], "")
            self.assertGreater(float(dop_ukf["mean_nis_per_dof"]), 0.0)
            self.assertEqual(dop_ukf["primary_rmse"], "")
            self.assertEqual(dop_ukf["min_cov_eigenvalue"], "")
            opt_md = (out_opt / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("stride-3 (~33%)", opt_md)
            self.assertNotIn("30%-dropout", opt_md)
            self.assertIn("traces", opt_md)
            self.assertNotIn("valve traces", opt_md)
            self.assertIn("cm/s", opt_md)

            # 6. Gate 2/3/4 failures with None CRLB / condition_number / NIS still publish diagnostic bundle
            def _fim_with_none(_cfg, dropout_step_stride=None, sens_full=None, **_kwargs):
                res = copy.deepcopy(
                    self._clean_report["ovine_fim_crlb_50pct_dropout" if dropout_step_stride else "ovine_fim_crlb_full"]
                )
                res["regimes"]["full_combined"]["full_rank"] = False
                res["regimes"]["full_combined"]["condition_number"] = None
                res["regimes"]["full_combined"]["crlb_std"] = {p: None for p in cse.LATENT_PARAM_NAMES}
                return res

            def _bench_with_bad_nis(_cfg):
                res = self._cached_ovine_bench()
                res["scenarios"]["full_combined"]["ekf"]["mean_nis_per_dof"] = 10.0
                res["scenarios"]["full_combined"]["ukf"]["mean_nis_per_dof"] = 10.0
                res["scenarios"]["full_combined"]["ekf"]["mean_nees_per_dof"] = 10.0
                res["scenarios"]["full_combined"]["ukf"]["mean_nees_per_dof"] = 10.0
                return res

            diag_out = tmp / "diag_none_gate_fail"
            with (
                mock.patch.object(cse, "compute_ovine_sensitivity_trajectories", return_value=None),
                mock.patch.object(cse, "compute_ovine_fim_and_crlb", side_effect=_fim_with_none),
                mock.patch.object(cse, "run_ovine_ekf_ukf_benchmark", side_effect=_bench_with_bad_nis),
            ):
                with self.assertRaisesRegex(VerificationGateError, "verification gate"):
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
                    _assert_no_host_path_leak(self, f.read_bytes(), REPO_ROOT, tmp, label=f.name)

    def test_clean_checkout_synthetic_opt_in_cli_and_malformed_s2_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)

            # Synthetic Mathiesen CSV with:
            # - run 1 (none, high loss): 6 paired points
            # - run 2 (carbenoxolone, low loss): 6 paired points
            # - run 3 (none): only 3 paired points -> must be skipped (< 5)
            m_lines = ["analyte,compartment,time_min,perfusion_id,antagonist,window_status,value_nM"]
            for t_val, cm, cf in (
                (0, 100.0, 0.0), (30, 72.0, 10.0), (60, 52.0, 15.0),
                (90, 38.0, 16.0), (120, 28.0, 15.0), (180, 15.0, 11.0),
            ):
                m_lines.append(f"Cortisol,maternal,{t_val},1,none,within_source_reported_ok_duration,{cm}")
                m_lines.append(f"Cortisol,fetal,{t_val},1,none,within_source_reported_ok_duration,{cf}")
            for t_val, cm, cf in (
                (0, 100.0, 0.0), (30, 88.0, 11.0), (60, 79.0, 19.0),
                (90, 72.0, 25.0), (120, 66.0, 30.0), (180, 58.0, 36.0),
            ):
                m_lines.append(f"Cortisol,maternal,{t_val},2,carbenoxolone,within_source_reported_ok_duration,{cm}")
                m_lines.append(f"Cortisol,fetal,{t_val},2,carbenoxolone,within_source_reported_ok_duration,{cf}")
            for t_val in (0, 30, 60):
                m_lines.append(f"Cortisol,maternal,{t_val},3,none,within_source_reported_ok_duration,{90.0 - t_val * 0.2}")
                m_lines.append(f"Cortisol,fetal,{t_val},3,none,within_source_reported_ok_duration,{5.0 + t_val * 0.1}")
            math_csv = tmp / "math_cli.csv"
            math_csv.write_text("\n".join(m_lines) + "\n", encoding="utf-8")

            vill_csv = tmp / "vill_cli.csv"
            vill_csv.write_text(
                "Case,Doppler Label,Time,Velocity\n"
                'C1,Aortic Valve,"0.0, 0.05, 0.10, 0.10, 0.15, 0.20, 0.25, 0.30","0.0, 20.0, 40.0, 40.0, 30.0, 15.0, 5.0, 0.0"\n',
                encoding="utf-8",
            )

            out_dir = tmp / "se-opt-cli"
            with (
                mock.patch.object(cse, "compute_ovine_sensitivity_trajectories", return_value=None),
                mock.patch.object(
                    cse,
                    "compute_ovine_fim_and_crlb",
                    side_effect=lambda _cfg, dropout_step_stride=None, **_kw: copy.deepcopy(
                        self._clean_report["ovine_fim_crlb_50pct_dropout" if dropout_step_stride else "ovine_fim_crlb_full"]
                    ),
                ),
                mock.patch.object(
                    cse,
                    "run_ovine_ekf_ukf_benchmark",
                    side_effect=lambda _cfg: self._cached_ovine_bench(),
                ),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc = cli_main([
                    "causal-state-estimation-benchmark",
                    "--root", str(REPO_ROOT),
                    "--mathiesen", str(math_csv),
                    "--villanueva-s2", str(vill_csv),
                    "--out", str(out_dir),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(verify_bundle(out_dir, strict=True)["bytes_verified"])
            rep = json.loads((out_dir / "state_estimation_report.json").read_text(encoding="utf-8"))
            rec = json.loads((out_dir / "receipt.json").read_text(encoding="utf-8"))
            plan = json.loads((out_dir / "reproduction_plan.json").read_text(encoding="utf-8"))
            self.assertEqual(rep["execution_mode"], "opt_in_local_empirical")
            self.assertIs(rep["artifacts_directory_consulted"], False)
            self.assertIs(rec["metadata"]["artifacts_directory_consulted"], False)
            self.assertIs(rec["metadata"]["opt_in_mathiesen_supplied"], True)
            self.assertIs(rec["metadata"]["opt_in_villanueva_s2_supplied"], True)
            self.assertIn("--mathiesen", plan["command"])
            self.assertIn("--villanueva-s2", plan["command"])
            self.assertEqual(
                plan["inputs"],
                ["input_manifest.json", "external opt-in local CSV (not bundled)"],
            )
            self.assertNotIn("entry_point", plan)
            self.assertNotIn("input_mapping", plan)
            self.assertNotIn("report_kind", plan)

            m20 = rep["opt_in_local_extensions"]["mathiesen_2020_perfusion"]
            self.assertEqual(m20["n_skipped_runs"], 1)
            self.assertEqual(m20["skipped_runs"][0]["perfusion_id"], "3")
            self.assertEqual(m20["skipped_runs"][0]["n_paired_points"], 3)
            self.assertEqual(m20["cortisol"]["n_runs_filtered"], 2)
            self.assertGreater(
                m20["cortisol"]["median_none_k_loss_per_min"],
                m20["cortisol"]["median_carbenoxolone_k_loss_per_min"],
            )
            vs2 = rep["opt_in_local_extensions"]["villanueva_2025_doppler_s2"]
            self.assertEqual(vs2["n_waveforms"], 1)
            self.assertEqual(vs2["total_duplicate_timestamps_preserved"], 1)
            self.assertIs(vs2["all_cov_psd"], True)
            for f in sorted(out_dir.iterdir()):
                if f.is_file():
                    _assert_no_host_path_leak(self, f.read_bytes(), REPO_ROOT, tmp, label=f.name)

            # Malformed Dataset_S2.csv cases rejected fail-closed
            malformed_cases = (
                ("length_mismatch", 'Case,Doppler Label,Time,Velocity\nC1,MCA,"0.0,0.1,0.2","1.0,2.0"\n'),
                ("empty_case", 'Case,Doppler Label,Time,Velocity\n,MCA,"0.0,0.1,0.2,0.3,0.4,0.5","1,2,3,4,5,6"\n'),
                ("non_monotonic", 'Case,Doppler Label,Time,Velocity\nC1,MCA,"0.0,0.2,0.1,0.3,0.4,0.5","1,2,3,4,5,6"\n'),
                ("missing_col", "Case,Doppler Label,Time\nC1,MCA,0.0\n"),
            )
            for label, body in malformed_cases:
                with self.subTest(malformed_s2=label):
                    bad_s2 = tmp / f"bad_s2_{label}.csv"
                    bad_s2.write_text(body, encoding="utf-8")
                    with self.assertRaises(InputError):
                        se_audit.analyze_opt_in_villanueva_s2(bad_s2)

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
