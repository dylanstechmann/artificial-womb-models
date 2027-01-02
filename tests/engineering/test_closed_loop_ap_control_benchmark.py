"""Unit, benchmark, parity, and local-evidence tests for Wave E Module 3C (closed-loop AP control)."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from tests.local_evidence import ARTIFACTS, requires_local_evidence
from wombmodels.engineering import _t37_t38_adapter as adapter

REPO_ROOT = Path(__file__).resolve().parents[2]
T38_FIXTURE = REPO_ROOT / "examples" / "ovine_observability_fixture.json"
T39_FIXTURE = REPO_ROOT / "examples" / "ovine_handoff_compatibility_fixture.json"


class ActuatedT37AdapterTests(unittest.TestCase):
    """Task 1: Read-only actuated T37 adapter helpers preserve T37/T39 exactness."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.t38_cfg = json.loads(T38_FIXTURE.read_text(encoding="utf-8"))
        cls.t39_cfg = json.loads(T39_FIXTURE.read_text(encoding="utf-8"))
        cls.base_params = adapter.validate_t38_base_params(cls.t38_cfg)

    def test_actuated_adapter_zero_control_matches_t37_and_preserves_base_params(self) -> None:
        snapshot = copy.deepcopy(self.base_params)
        init6 = adapter.t37_initial_state(self.base_params)[:6]
        latent = (0.20, 0.80, 0.35, 3.0)
        aug0 = list(init6) + list(latent)

        ref_next = adapter.ovine_augmented_step(aug0, 2.5, self.base_params, substeps=2)
        ref_obs = adapter.ovine_augmented_observe(ref_next, self.base_params, adapter.ALL_OVINE_OBS_CHANNELS)

        act_next, residuals = adapter.ovine_actuated_step(
            init6,
            latent,
            2.5,
            self.base_params,
            u_gas_mmHg=0.0,
            u_pump_mmHg=0.0,
            substeps=2,
        )
        act_obs = adapter.ovine_actuated_observe(
            act_next,
            latent,
            self.base_params,
            adapter.ALL_OVINE_OBS_CHANNELS,
            u_gas_mmHg=0.0,
            u_pump_mmHg=0.0,
        )

        self.assertEqual(len(act_next), 6)
        for a, b in zip(act_next, ref_next[:6]):
            self.assertAlmostEqual(a, b, delta=1e-14)
        for a, b in zip(act_obs, ref_obs):
            self.assertAlmostEqual(a, b, delta=1e-14)
        self.assertLess(max(abs(v) for v in residuals.values()), 1e-12)

        # Positive u_pump raises umbilical flow and lowers cerebral flow (arterial unloading)
        pump_obs = adapter.ovine_actuated_observe(
            init6,
            (0.0, 1.0, 1.0 / 3.0, 4.0),
            self.base_params,
            ("umbilical_mL_per_s", "cerebral_mL_per_s", "oxygenator_o2_mL_per_s"),
            u_pump_mmHg=6.0,
        )
        zero_obs = adapter.ovine_actuated_observe(
            init6,
            (0.0, 1.0, 1.0 / 3.0, 4.0),
            self.base_params,
            ("umbilical_mL_per_s", "cerebral_mL_per_s", "oxygenator_o2_mL_per_s"),
            u_pump_mmHg=0.0,
        )
        self.assertGreater(pump_obs[0], zero_obs[0])

        pump_step_next, pump_res = adapter.ovine_actuated_step(
            init6,
            (0.0, 1.0, 1.0 / 3.0, 4.0),
            2.5,
            self.base_params,
            u_pump_mmHg=6.0,
            substeps=2,
        )
        zero_step_next, _ = adapter.ovine_actuated_step(
            init6,
            (0.0, 1.0, 1.0 / 3.0, 4.0),
            2.5,
            self.base_params,
            u_pump_mmHg=0.0,
            substeps=2,
        )
        pump_after_obs = adapter.ovine_actuated_observe(
            pump_step_next,
            (0.0, 1.0, 1.0 / 3.0, 4.0),
            self.base_params,
            ("cerebral_mL_per_s",),
            u_pump_mmHg=6.0,
        )
        zero_after_obs = adapter.ovine_actuated_observe(
            zero_step_next,
            (0.0, 1.0, 1.0 / 3.0, 4.0),
            self.base_params,
            ("cerebral_mL_per_s",),
            u_pump_mmHg=0.0,
        )
        self.assertLess(pump_after_obs[0], zero_after_obs[0])
        self.assertLess(max(abs(v) for v in pump_res.values()), 1e-12)

        # Positive u_gas raises oxygenator O2 transfer rate
        gas_obs = adapter.ovine_actuated_observe(
            init6,
            (0.0, 1.0, 1.0 / 3.0, 0.0),
            self.base_params,
            ("oxygenator_o2_mL_per_s",),
            u_gas_mmHg=40.0,
        )
        base_gas_obs = adapter.ovine_actuated_observe(
            init6,
            (0.0, 1.0, 1.0 / 3.0, 0.0),
            self.base_params,
            ("oxygenator_o2_mL_per_s",),
            u_gas_mmHg=0.0,
        )
        self.assertGreater(gas_obs[0], base_gas_obs[0])

        # Explicit r_u_override_mmHg_s_per_mL overrides delta_r_u cleanly
        params_ov, ru_ov = adapter.build_t37_actuated_params(
            self.base_params,
            aug0,
            u_gas_mmHg=10.0,
            u_pump_mmHg=5.0,
            r_u_override_mmHg_s_per_mL=22.0,
        )
        self.assertEqual(ru_ov, 22.0)
        self.assertEqual(params_ov["hemodynamics"]["device_pressure_mmHg"], 10.0)
        self.assertEqual(params_ov["device"]["po2_mmHg"], 90.0)
        self.assertEqual(self.base_params, snapshot)

        # Fast analytic-inversion evaluator matches pinned T37 to < 1e-11 across all 6 RHS & 12 channels
        ref_d6, ref_o12 = adapter.ovine_actuated_rhs_and_observe(
            init6, latent, self.base_params, adapter.ALL_OVINE_OBS_CHANNELS,
            u_gas_mmHg=35.0, u_pump_mmHg=4.0,
        )
        fast_d6, fast_o12 = adapter.fast_t37_actuated_rhs_and_observe(
            init6, latent, self.base_params, adapter.ALL_OVINE_OBS_CHANNELS,
            u_gas_mmHg=35.0, u_pump_mmHg=4.0,
        )
        for a, b in zip(fast_d6, ref_d6):
            self.assertAlmostEqual(a, b, delta=1e-11)
        for a, b in zip(fast_o12, ref_o12):
            self.assertAlmostEqual(a, b, delta=1e-8)


class ClosedLoopPlantHemolysisEKFTests(unittest.TestCase):
    """Task 2: Subdivision-invariant ovine hemolysis, T37 collapse capture, and online EKF."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.t38_cfg = json.loads(T38_FIXTURE.read_text(encoding="utf-8"))
        cls.t39_cfg = json.loads(T39_FIXTURE.read_text(encoding="utf-8"))
        cls.base_params = adapter.validate_t38_base_params(cls.t38_cfg)

    def test_hemolysis_envelope_subdivision_invariance_and_ovine_parameters(self) -> None:
        from wombmodels.engineering import closed_loop_ap_control as cl

        ctx = cl.SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT
        self.assertEqual(ctx["species"], "Ovis aries")
        self.assertEqual(ctx["loop_volume_mL"], 25.0)
        self.assertEqual(ctx["hemoglobin_g_per_dL"], 4.0)
        self.assertEqual(ctx["synthetic_ovine_reference_hct_pct"], 30.0)
        self.assertFalse(ctx["cross_species_borrowing"])

        # Uniform vs 4x subdivided steps + irregular T39-style intervals
        coarse = cl.compute_closed_loop_hemolysis_envelope(
            step_dt_s=[2.5, 2.5, 0.5, 2.0],
            step_qu_mL_per_s=[0.95, 0.95, 0.80, 0.80],
            step_u_pump_mmHg=[0.0, 0.0, 8.0, 8.0],
        )
        fine_dt: list[float] = []
        fine_qu: list[float] = []
        fine_up: list[float] = []
        for dt, qu, up in zip([2.5, 2.5, 0.5, 2.0], [0.95, 0.95, 0.80, 0.80], [0.0, 0.0, 8.0, 8.0]):
            for _ in range(4):
                fine_dt.append(dt / 4.0)
                fine_qu.append(qu)
                fine_up.append(up)
        fine = cl.compute_closed_loop_hemolysis_envelope(fine_dt, fine_qu, fine_up)

        for law_id in ("giersiepen_1990", "heuser_opitz_1980", "zhang_2011"):
            c_hi = coarse["laws"][law_id]["hi"]
            f_hi = fine["laws"][law_id]["hi"]
            self.assertAlmostEqual(c_hi, f_hi, delta=1e-14)
            self.assertGreater(c_hi, 0.0)

        # Pumpless mode carries strictly zero rotor shear
        pumpless = cl.compute_closed_loop_hemolysis_envelope([2.5, 2.5], [1.0, 1.0], [0.0, 0.0])
        pumped = cl.compute_closed_loop_hemolysis_envelope([2.5, 2.5], [1.0, 1.0], [10.0, 10.0])
        self.assertEqual(pumpless["max_pump_shear_Pa"], 0.0)
        self.assertGreater(pumped["max_pump_shear_Pa"], 0.0)
        for law_id in ("giersiepen_1990", "heuser_opitz_1980", "zhang_2011"):
            self.assertGreater(pumped["laws"][law_id]["hi"], pumpless["laws"][law_id]["hi"])

    def test_simulate_zero_control_matches_t37_and_t39_staged_exact(self) -> None:
        from wombmodels import ovine_handoff_compatibility as t39
        from wombmodels.engineering import closed_loop_ap_control as cl

        # 1. T37 constant-parameter exactness
        times = (0.0, 2.5, 5.0, 7.5, 10.0, 12.5, 15.0)
        theta = (0.20, 0.80, 0.35, 3.0)
        ref_states, _ = adapter.simulate_ovine_fault_trajectory(
            self.base_params, theta_true=theta, times=times, substeps=2
        )
        res = cl.simulate_closed_loop_ap(
            self.base_params,
            times=times,
            theta_true=theta,
            policy="open_loop_baseline",
            substeps=2,
        )
        self.assertFalse(res["collapsed"])
        self.assertTrue(res["survived_horizon"])
        self.assertLess(res["max_conservation_residual_mL"], 1e-12)
        for got, exp in zip(res["final_physical_state"], ref_states[-1][:6]):
            self.assertAlmostEqual(got, exp, delta=1e-12)

        # 2. Continuous T39 staged_change exactness
        t39_grid = cl.t39_continuous_knot_grid(self.t39_cfg)
        t39_sched = cl.t39_resistance_schedule("staged_change", self.t39_cfg)
        t39_base, t39_exp = adapter.validate_t39_handoff_config(self.t39_cfg)
        res_t39 = cl.simulate_closed_loop_ap(
            t39_base,
            times=t39_grid,
            theta_true=(0.0, 1.0, 1.0 / 3.0, 0.0),
            policy="open_loop_baseline",
            r_u_schedule=t39_sched,
            substeps=4,
        )
        p1 = t39._integrate_phase(
            "staged_change",
            t39_base,
            t39_exp,
            t39._phase_one_grid(t39_base, t39_exp),
            adapter.t37_initial_state(t39_base),
            "handoff",
            t39.MAX_TOTAL_SUBSTEPS,
        )
        p2 = t39._integrate_phase(
            "staged_change",
            t39_base,
            t39_exp,
            t39._phase_two_grid(t39_base, t39_exp),
            p1["final_state"],
            "post_settle",
            t39.MAX_TOTAL_SUBSTEPS - p1["work"],
        )
        ref_peak_pa = max(r["arterial_pressure_mmHg"] for r in (p1["rows"] + p2["rows"][1:]))
        self.assertAlmostEqual(res_t39["peak_arterial_pressure_mmHg"], ref_peak_pa, delta=1e-12)
        self.assertLess(res_t39["max_conservation_residual_mL"], 1e-12)

    def test_simulate_captures_t37_collapse_without_raising_or_clipping(self) -> None:
        import math
        from wombmodels.engineering import closed_loop_ap_control as cl

        times = tuple(2.5 * k for k in range(13))
        res = cl.simulate_closed_loop_ap(
            self.base_params,
            times=times,
            theta_true=(0.0, 1.0, 1.0 / 3.0, 0.0),
            policy="open_loop_baseline",
            direct_u_pump_target_mmHg=20.0,
            actuator_bounds=cl.ActuatorBounds(u_pump_slew_mmHg_per_s=20.0),
            substeps=2,
        )
        self.assertTrue(res["collapsed"])
        self.assertFalse(res["survived_horizon"])
        self.assertIsNotNone(res["collapse_time_s"])
        self.assertTrue(math.isfinite(res["collapse_time_s"]))
        self.assertTrue(isinstance(res["collapse_reason"], str) and len(res["collapse_reason"]) > 0)
        self.assertTrue(math.isfinite(res["peak_arterial_pressure_mmHg"]))
        self.assertTrue(math.isfinite(res["hemolysis"]["laws"]["giersiepen_1990"]["hi"]))

    def test_online_ekf_domain_fallback_preserves_spd(self) -> None:
        from wombmodels.engineering import closed_loop_ap_control as cl

        # 1. Direct EKF domain-fallback test: x0 sits at r_cer_share=0.20, delta_r_u=-2.0
        #    where u_pump=16.0 mmHg triggers T37 InputError inside predict & observe.
        init6 = list(adapter.t37_initial_state(self.base_params)[:6])
        ekf = cl._OnlineOvineEKF(
            self.base_params,
            adapter.SENSOR_REGIME_CHANNELS["bulk_only"],
            init6 + [0.0, 1.0, 0.20, -2.0],
        )
        ekf.predict(2.5, u_gas_mmHg=0.0, u_pump_mmHg=16.0, substeps=2)
        self.assertGreaterEqual(ekf.domain_fallback_count, 1)
        self.assertTrue(ekf.all_spd)
        self.assertGreater(ekf.min_eig, 0.0)

        # 2. End-to-end closed-loop bulk_only rollout under mismatched prior stays SPD & finite.
        times = tuple(2.5 * k for k in range(9))
        res = cl.simulate_closed_loop_ap(
            self.base_params,
            times=times,
            theta_true=(0.0, 1.0, 1.0 / 3.0, 12.0),
            policy="observer_coupled_supervisory",
            sensor_regime="bulk_only",
            direct_u_pump_target_mmHg=14.0,
            actuator_bounds=cl.ActuatorBounds(u_pump_slew_mmHg_per_s=20.0),
            theta_prior=(0.0, 1.0, 0.20, -2.0),
            noise_seed=20261229,
            substeps=2,
        )
        self.assertFalse(res["collapsed"])
        self.assertTrue(res["ekf_all_spd"])
        self.assertGreater(res["ekf_min_eig"], 0.0)


class ClosedLoopStudiesAndScenarioTests(unittest.TestCase):
    """Task 3: Studies 1-4, strict --scenario-config validation/replay, and 6 pinned gates."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.t38_cfg = json.loads(T38_FIXTURE.read_text(encoding="utf-8"))
        cls.t39_cfg = json.loads(T39_FIXTURE.read_text(encoding="utf-8"))

    def test_verification_suite_passes_all_6_pinned_gates_within_runtime_budget(self) -> None:
        import time
        from wombmodels.engineering import closed_loop_ap_control as cl

        t0 = time.monotonic()
        study1 = cl.run_multi_fault_separation_study(self.t38_cfg)
        study2 = cl.run_pump_assist_pareto_study(self.t38_cfg)
        study3 = cl.run_handoff_closed_loop_study(self.t39_cfg)
        study4 = cl.run_ar1_failover_study(self.t38_cfg)
        suite = cl.run_closed_loop_verification_suite(
            self.t38_cfg,
            self.t39_cfg,
            study1=study1,
            study2=study2,
            study3=study3,
            study4=study4,
        )
        elapsed = time.monotonic() - t0

        self.assertTrue(suite["all_passed"], f"Failed gates: {suite['failed_cases']} | {suite['checks']}")
        self.assertEqual(suite["failed_cases"], [])
        self.assertIsInstance(suite["checks"], list)
        self.assertEqual({row["case"] for row in suite["checks"]}, set(cl.CLOSED_LOOP_CHECK_IDS))
        self.assertLess(elapsed, 60.0, f"Module 3C studies exceeded 60s CI runtime ceiling ({elapsed:.2f}s)")

        # Review Focus #3: zero false failover trips across all 4 physical T39 handoff worlds
        for world in cl.HANDOFF_WORLDS:
            self.assertFalse(
                study3["worlds"][world]["failover_guarded_supervisory"]["failover_tripped"],
                f"False failover trip on agreeing-sensor T39 world {world}",
            )

        # Study 2 strict 5-point monotonicity
        pts = study2["sweep_points"]
        self.assertEqual(len(pts), 5)
        for a, b in zip(pts, pts[1:]):
            self.assertGreater(b["mean_umbilical_flow_mL_per_s"], a["mean_umbilical_flow_mL_per_s"])
            self.assertLess(b["mean_arterial_venous_diff_mmHg"], a["mean_arterial_venous_diff_mmHg"])
            for law_id in ("giersiepen_1990", "heuser_opitz_1980", "zhang_2011"):
                self.assertGreater(
                    b["hemolysis"]["laws"][law_id]["hi"],
                    a["hemolysis"]["laws"][law_id]["hi"],
                )

        # Study 4 AR(1) confirmation persistence: k=3 false alarms <= k=2 across rhos and strictly fewer at rho=0.9
        cells = {(r["rho"], r["confirm_samples"]): r for r in study4["summary_rows"]}
        for rho in (0.0, 0.5, 0.9):
            self.assertLessEqual(cells[(rho, 3)]["false_alarms"], cells[(rho, 2)]["false_alarms"])
        self.assertLess(cells[(0.9, 3)]["false_alarms"], cells[(0.9, 2)]["false_alarms"])

    def test_scenario_config_validation_and_replay_fail_closed(self) -> None:
        from wombmodels.artifacts import InputError
        from wombmodels.engineering import closed_loop_ap_control as cl

        # Valid nominal replay
        valid = {
            "schema_version": 1,
            "scenario_label": "colab_pareto_case_01",
            "source_provenance": "unit_test_counterexample",
            "horizon_s": 20.0,
            "dt_s": 2.5,
            "theta_true": [0.15, 0.80, 0.30, 5.0],
            "u_pump_max_mmHg": 14.0,
            "u_gas_bounds_mmHg": [-20.0, 90.0],
            "sensor_bias": {"arterial_po2_mmHg": -10.0, "umbilical_mL_per_s": -0.4},
            "bias_onset_s": 7.5,
            "ar1_rho": 0.5,
            "confirm_samples": 2,
            "seed": 42,
        }
        replay = cl.run_opt_in_scenario_replay(self.t38_cfg, self.t39_cfg, valid)
        self.assertEqual(replay["scenario"]["scenario_label"], "colab_pareto_case_01")
        self.assertEqual(
            set(replay["policies"]),
            {
                "open_loop_baseline",
                "reactive_bulk_pi",
                "observer_coupled_supervisory_bulk_only",
                "observer_coupled_supervisory_full_combined",
                "failover_guarded_supervisory_full_combined",
            },
        )

        # Extreme bias/pump counterexample records collapse cleanly without raising
        extreme = {
            "schema_version": 1,
            "scenario_label": "extreme_windup_collapse",
            "source_provenance": "unit_test_counterexample",
            "horizon_s": 25.0,
            "dt_s": 2.5,
            "theta_true": [0.0, 1.0, 0.22, 0.0],
            "u_pump_max_mmHg": 25.0,
            "sensor_bias": {"umbilical_mL_per_s": -2.0},
            "bias_onset_s": 0.0,
        }
        replay_ext = cl.run_opt_in_scenario_replay(self.t38_cfg, self.t39_cfg, extreme)
        self.assertTrue(replay_ext["policies"]["reactive_bulk_pi"]["collapsed"])
        self.assertFalse(replay_ext["policies"]["failover_guarded_supervisory_full_combined"]["collapsed"])

        # Fail-closed rejection cases (Review Focus #5)
        invalid_payloads = [
            "not_a_dict",
            {"schema_version": 2, "scenario_label": "a", "source_provenance": "b"},
            {"schema_version": True, "scenario_label": "a", "source_provenance": "b"},
            {"schema_version": 1, "scenario_label": "", "source_provenance": "b"},
            {"schema_version": 1, "scenario_label": "bad\x07ctrl", "source_provenance": "b"},
            {"schema_version": 1, "scenario_label": "a", "source_provenance": "b", "unknown_extra": 1},
            {
                "schema_version": 1,
                "scenario_label": "a",
                "source_provenance": "b",
                "handoff_world": "abrupt_change",
                "theta_true": [0.0, 1.0, 0.33, 2.0],  # mutual exclusion violation
            },
            {
                "schema_version": 1,
                "scenario_label": "a",
                "source_provenance": "b",
                "horizon_s": 21.0,
                "dt_s": 2.5,  # non-divisible
            },
            {"schema_version": 1, "scenario_label": "a", "source_provenance": "b", "ar1_rho": 1.0},
            {"schema_version": 1, "scenario_label": "a", "source_provenance": "b", "confirm_samples": True},
            {
                "schema_version": 1,
                "scenario_label": "a",
                "source_provenance": "b",
                "sensor_bias": {"cerebral_do2_mL_per_s": 5.0},
            },
            {"schema_version": 1, "scenario_label": "a", "source_provenance": "b", "u_pump_max_mmHg": 30.0},
            {
                "schema_version": 1,
                "scenario_label": "a",
                "source_provenance": "b",
                "u_gas_bounds_mmHg": [10.0, 50.0],  # excludes 0.0
            },
        ]
        for idx, bad in enumerate(invalid_payloads):
            with self.subTest(invalid_case=idx):
                with self.assertRaises(InputError):
                    cl.validate_scenario_config(bad)


class ClosedLoopBenchmarkRunnerTests(unittest.TestCase):
    """Task 4: D29 benchmark runner, fast-fail opt-ins, zero host-path leaks & local XML pins."""

    def test_clean_checkout_bundle_outputs_metadata_and_zero_host_path_leaks(self) -> None:
        import tempfile
        from tests.host_path_helpers import assert_no_host_path_leak
        from wombmodels.benchmarks.closed_loop_control_audit import (
            RESULT_KIND,
            closed_loop_ap_control_benchmark,
        )

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "closed-loop-clean"
            summary = closed_loop_ap_control_benchmark(REPO_ROOT, out)
            self.assertEqual(summary["bundle_kind"], RESULT_KIND)
            expected_files = {
                "input_manifest.json",
                "closed_loop_ap_control_report.json",
                "policy_comparison_summary.csv",
                "handoff_closed_loop_summary.csv",
                "failover_ar1_summary.csv",
                "REPORT.md",
                "reproduction_plan.json",
                "receipt.json",
            }
            self.assertEqual({p.name for p in out.iterdir()}, expected_files)

            report = json.loads((out / "closed_loop_ap_control_report.json").read_text(encoding="utf-8"))
            receipt = json.loads((out / "receipt.json").read_text(encoding="utf-8"))
            manifest = json.loads((out / "input_manifest.json").read_text(encoding="utf-8"))
            md = (out / "REPORT.md").read_text(encoding="utf-8")

            self.assertTrue(report["all_verification_gates_passed"])
            self.assertEqual(report["verification_suite"]["failed_cases"], [])
            self.assertFalse(report["oracle_ground_truth_available_in_deployment"])
            self.assertFalse(report["artifacts_directory_consulted"])
            self.assertEqual(report["guardrails"]["biological_gates_advanced"], 0)
            self.assertEqual(report["guardrails"]["clinical_setpoints"], False)
            self.assertEqual(receipt["metadata"]["all_verification_gates_passed"], True)
            self.assertEqual(receipt["metadata"]["oracle_ground_truth_available_in_deployment"], False)
            self.assertEqual(receipt["metadata"]["artifacts_directory_consulted"], False)
            self.assertEqual(len(manifest["tracked_inputs"]), 6)
            self.assertEqual(manifest["opt_in_external_inputs"], {})
            self.assertIn("## Verification Gates", md)
            self.assertIn("## Limitations", md)

            for pub in sorted(out.iterdir()):
                if pub.is_file():
                    assert_no_host_path_leak(self, pub.read_bytes(), REPO_ROOT, Path(td), out, label=pub.name)

    def test_fast_fail_opt_in_xml_and_scenario_config_before_sweeps(self) -> None:
        import tempfile
        from unittest import mock
        from wombmodels.artifacts import InputError
        from wombmodels.benchmarks.closed_loop_control_audit import closed_loop_ap_control_benchmark

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            bad_scenario = td_path / "bad_scenario.json"
            bad_scenario.write_bytes(b'{"schema_version":1,"scenario_label":"\\ud800","source_provenance":"x"}\n')
            dtd_xml = td_path / "bomb.xml"
            dtd_xml.write_bytes(b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><article/>')
            empty_table_xml = td_path / "notable.xml"
            empty_table_xml.write_bytes(b"<article><body><p>no tables</p></body></article>")

            with mock.patch(
                "wombmodels.engineering.closed_loop_ap_control.run_multi_fault_separation_study",
                side_effect=AssertionError("sweep must not run on invalid opt-in inputs"),
            ):
                with self.assertRaises(InputError):
                    closed_loop_ap_control_benchmark(REPO_ROOT, td_path / "out1", scenario_config_path=bad_scenario)
                with self.assertRaises(InputError):
                    closed_loop_ap_control_benchmark(REPO_ROOT, td_path / "out2", cao_xml_path=dtd_xml)
                with self.assertRaises(InputError):
                    closed_loop_ap_control_benchmark(REPO_ROOT, td_path / "out3", cao_xml_path=empty_table_xml)

    def test_synthetic_opt_in_xml_and_scenario_replay_bundle(self) -> None:
        import tempfile
        from tests.host_path_helpers import assert_no_host_path_leak
        from wombmodels.benchmarks.closed_loop_control_audit import closed_loop_ap_control_benchmark

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            scen = td_path / "scenario.json"
            scen.write_text(
                json.dumps({
                    "schema_version": 1,
                    "scenario_label": "synthetic_colab_case",
                    "source_provenance": "unit_test",
                    "horizon_s": 20.0,
                    "dt_s": 2.5,
                    "theta_true": [0.1, 0.85, 0.32, 4.0],
                    "sensor_bias": {"arterial_po2_mmHg": -12.0},
                }),
                encoding="utf-8",
            )
            syn_xml = td_path / "cao_syn.xml"
            syn_xml.write_text(
                "<article><body><table-wrap id='t1'><table>"
                "<thead><tr><th>Lamb</th><th>GA</th></tr></thead>"
                "<tbody><tr><td>1</td><td>94</td></tr></tbody>"
                "</table></table-wrap></body></article>",
                encoding="utf-8",
            )
            out = td_path / "opt-in-out"
            closed_loop_ap_control_benchmark(
                REPO_ROOT, out, scenario_config_path=scen, cao_xml_path=syn_xml
            )
            report = json.loads((out / "closed_loop_ap_control_report.json").read_text(encoding="utf-8"))
            receipt = json.loads((out / "receipt.json").read_text(encoding="utf-8"))
            self.assertTrue(receipt["metadata"]["opt_in_scenario_config_supplied"])
            self.assertTrue(receipt["metadata"]["opt_in_cao_xml_supplied"])
            self.assertEqual(report["opt_in_scenario_replay"]["scenario"]["scenario_label"], "synthetic_colab_case")
            self.assertFalse(report["opt_in_xml_anchors"]["cao_2025"]["pinned_artifact_match"])
            self.assertEqual(report["opt_in_xml_anchors"]["cao_2025"]["table_count"], 1)
            for pub in sorted(out.iterdir()):
                if pub.is_file():
                    assert_no_host_path_leak(self, pub.read_bytes(), REPO_ROOT, td_path, out, label=pub.name)

    @requires_local_evidence(
        "cao-2025-extend-circuit-resistance-2026-12-06",
        "castaldi-2025-extend-cord-traction-2026-12-06",
        "kosaka-2025-heparin-free-2026-12-06",
        "charest-pekeski-2022-ap-pig-hemodynamics-2026-12-08",
    )
    def test_local_opt_in_xml_anchors_match_pinned_artifacts(self) -> None:
        import tempfile
        from wombmodels.benchmarks.closed_loop_control_audit import closed_loop_ap_control_benchmark

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "local-opt-in"
            closed_loop_ap_control_benchmark(
                REPO_ROOT,
                out,
                cao_xml_path=ARTIFACTS / "cao-2025-extend-circuit-resistance-2026-12-06" / "PMC12137034.fullTextXML.xml",
                castaldi_xml_path=ARTIFACTS / "castaldi-2025-extend-cord-traction-2026-12-06" / "PMC12696492.fullTextXML.xml",
                kosaka_xml_path=ARTIFACTS / "kosaka-2025-heparin-free-2026-12-06" / "PMC13608272.fullTextXML.xml",
                charest_xml_path=ARTIFACTS / "charest-pekeski-2022-ap-pig-hemodynamics-2026-12-08" / "PMC9356302.efetch.xml",
            )
            report = json.loads((out / "closed_loop_ap_control_report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["artifacts_directory_consulted"])
            for key in ("cao_2025", "castaldi_2025", "kosaka_2025", "charest_pekeski_2022"):
                anchor = report["opt_in_xml_anchors"][key]
                self.assertTrue(anchor["pinned_artifact_match"], f"Pin mismatch on {key}: {anchor}")
                self.assertGreaterEqual(anchor["table_count"], 1)
                self.assertGreater(anchor["literal_cell_count"], 10)

    def test_strict_verification_tampered_gate_rejection_compact_receipt_and_cli(self) -> None:
        import contextlib
        import io
        import tempfile
        from wombmodels.artifacts import json_bytes, sha256
        from wombmodels.bundle_verification import (
            verification_receipt,
            verification_receipt_bytes,
            verify_bundle,
        )
        from wombmodels.cli import main as cli_main

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_dir = root / "cl-cli-out"
            stdout_buf = io.StringIO()
            with contextlib.redirect_stdout(stdout_buf):
                rc = cli_main(["closed-loop-ap-control-benchmark", "--root", ".", "--out", str(out_dir)])
            self.assertEqual(rc, 0)
            cli_out = json.loads(stdout_buf.getvalue())
            self.assertEqual(cli_out["bundle_kind"], "dimensional_closed_loop_ap_control_benchmark")

            ver = verify_bundle(out_dir, strict=True)
            self.assertTrue(ver["bytes_verified"], ver["errors"])
            self.assertEqual(ver["errors"], [])
            self.assertEqual(ver["warnings"], [])
            vrec_bytes = verification_receipt_bytes(verification_receipt(out_dir, strict=True))
            self.assertLess(len(vrec_bytes), 6_000)
            self.assertNotIn(b'"_decoded"', vrec_bytes)

            # Tampering checks: forged metadata flag, deleted pinned gate row, stealth passed=False, duplicate ID
            rec_path = out_dir / "receipt.json"
            rep_path = out_dir / "closed_loop_ap_control_report.json"
            orig_rec = json.loads(rec_path.read_text(encoding="utf-8"))
            orig_rep = json.loads(rep_path.read_text(encoding="utf-8"))

            bad_rec = json.loads(json.dumps(orig_rec))
            bad_rec["metadata"]["all_verification_gates_passed"] = False
            rec_path.write_bytes(json_bytes(bad_rec))
            res_meta = verify_bundle(out_dir, strict=True)
            self.assertFalse(res_meta["bytes_verified"])
            self.assertTrue(any("all_verification_gates_passed" in e for e in res_meta["errors"]))

            def _tamper_report(mutator) -> dict:
                rep_copy = json.loads(json.dumps(orig_rep))
                mutator(rep_copy)
                rep_bytes = json_bytes(rep_copy)
                rep_path.write_bytes(rep_bytes)
                rehashed = json.loads(json.dumps(orig_rec))
                rehashed["outputs"]["closed_loop_ap_control_report.json"] = {
                    "sha256": sha256(rep_bytes),
                    "size_bytes": len(rep_bytes),
                }
                rec_path.write_bytes(json_bytes(rehashed))
                return verify_bundle(out_dir, strict=True)

            res_del = _tamper_report(lambda r: r["verification_suite"]["checks"].pop())
            self.assertFalse(res_del["bytes_verified"])
            self.assertTrue(any("pinned cases" in e for e in res_del["errors"]))

            res_stealth = _tamper_report(lambda r: r["verification_suite"]["checks"][0].__setitem__("passed", False))
            self.assertFalse(res_stealth["bytes_verified"])

            res_dup = _tamper_report(
                lambda r: r["verification_suite"]["checks"].append(dict(r["verification_suite"]["checks"][0]))
            )
            self.assertFalse(res_dup["bytes_verified"])


class WaveEReviewFixRegressionTests(unittest.TestCase):
    """TDD regressions covering all 7 Important findings from the Wave E whole-branch review."""

    def setUp(self) -> None:
        self.t38_cfg = json.loads((REPO_ROOT / "examples/ovine_observability_fixture.json").read_text(encoding="utf-8"))
        self.t39_cfg = json.loads((REPO_ROOT / "examples/ovine_handoff_compatibility_fixture.json").read_text(encoding="utf-8"))

    def test_adapter_has_no_duplicate_top_level_definitions(self) -> None:
        import ast

        adapter_path = REPO_ROOT / "src/wombmodels/engineering/_t37_t38_adapter.py"
        tree = ast.parse(adapter_path.read_text(encoding="utf-8"), filename=str(adapter_path))
        top_defs = [node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        duplicates = sorted({name for name in top_defs if top_defs.count(name) > 1})
        self.assertEqual(duplicates, [], f"Duplicate top-level definitions found: {duplicates}")

    def test_fast_t37_evaluator_enforces_finiteness_domain_strict_brackets_and_log_hill(self) -> None:
        import math
        from wombmodels.artifacts import InputError
        from wombmodels.engineering import _t37_t38_adapter as adapter

        base = adapter.validate_t38_base_params(self.t38_cfg)
        init6 = adapter.t37_initial_state(base)[:6]
        nom_lat = (0.0, 1.0, 1.0 / 3.0, 0.0)
        ch = adapter.ALL_OVINE_OBS_CHANNELS

        # NaN / Inf inputs must fail closed with InputError
        for bad_state, bad_lat, kw in (
            ([math.nan, *init6[1:]], nom_lat, {}),
            ([init6[0], init6[1], math.nan, *init6[3:]], nom_lat, {}),
            (init6, nom_lat, {"u_pump_mmHg": math.nan}),
            (init6, nom_lat, {"u_gas_mmHg": math.inf}),
            (init6, (0.0, 1.0, 0.0, 0.0), {}),
            (init6, (0.0, 1.0, 1.0, 0.0), {}),
            (init6, (-0.5, 1.0, 1.0 / 3.0, 0.0), {}),
            (init6, (1.5, 1.0, 1.0 / 3.0, 0.0), {}),
        ):
            with self.subTest(bad_lat=bad_lat, kw=kw):
                with self.assertRaises(InputError):
                    adapter.fast_t37_actuated_rhs_and_observe(bad_state, bad_lat, base, ch, **kw)

        # Strict bracket check: c_hi + 5e-13 must raise InputError matching pinned T37
        ox = base["oxygen"]
        cap = 1.34 * ox["hemoglobin_g_per_dL"]
        hi_r = math.exp(ox["hill_exponent"] * math.log(ox["max_po2_mmHg"] / ox["p50_mmHg"]))
        c_hi = cap * (hi_r / (1.0 + hi_r)) + ox["alpha_dissolved_mL_per_dL_per_mmHg"] * ox["max_po2_mmHg"]
        with self.assertRaises(InputError):
            adapter._fast_po2_from_o2_content(
                c_hi + 5e-13, ox["hemoglobin_g_per_dL"], ox["p50_mmHg"],
                ox["hill_exponent"], ox["alpha_dissolved_mL_per_dL_per_mmHg"], ox["max_po2_mmHg"],
            )
        # k_co2 == 0.0 at content == b_max must raise InputError, not ZeroDivisionError
        with self.assertRaises(InputError):
            adapter._fast_pco2_from_co2_content(50.0, 0.0, 50.0, 10.0, 200.0)
        # Large p50 ** hill_n must not raise OverflowError when computed in log space
        p_large = adapter._fast_po2_from_o2_content(2.0, 4.0, 1e15, 25.0, 0.003, 1e16)
        self.assertTrue(math.isfinite(p_large) and p_large > 0.0)

    def test_study2_reports_exact_5s_step_size(self) -> None:
        from wombmodels.engineering import closed_loop_ap_control as cl

        s2 = cl.run_pump_assist_pareto_study(self.t38_cfg)
        self.assertEqual(s2["dt_s"], 5.0)
        self.assertEqual(s2["rk4_substep_s"], 2.5)

    def test_methods_doc_matches_actuator_bounds_slew_limits(self) -> None:
        from wombmodels.engineering.closed_loop_ap_control import ActuatorBounds

        bounds = ActuatorBounds()
        methods_text = (REPO_ROOT / "METHODS.md").read_text(encoding="utf-8")
        self.assertIn(f"slew `<= {int(bounds.u_gas_slew_mmHg_per_s)} mmHg/s`", methods_text)
        self.assertIn(f"slew `<= {int(bounds.u_pump_slew_mmHg_per_s)} mmHg/s`", methods_text)

    def test_handoff_world_scenario_config_rejects_custom_grid_and_records_t39_grid(self) -> None:
        from wombmodels.artifacts import InputError
        from wombmodels.engineering import closed_loop_ap_control as cl

        for bad_extra in ({"horizon_s": 20.0}, {"dt_s": 5.0}, {"horizon_s": 20.0, "dt_s": 5.0}):
            with self.subTest(bad_extra=bad_extra):
                with self.assertRaises(InputError):
                    cl.validate_scenario_config({
                        "schema_version": 1,
                        "scenario_label": "t39_custom_grid_bad",
                        "source_provenance": "unit_test",
                        "handoff_world": "abrupt_change",
                        "theta_true": [0.0, 1.0, 1.0 / 3.0, 0.0],
                        **bad_extra,
                    })

        ok = cl.validate_scenario_config({
            "schema_version": 1,
            "scenario_label": "t39_handoff_clean",
            "source_provenance": "unit_test",
            "handoff_world": "abrupt_change",
            "theta_true": [0.0, 1.0, 1.0 / 3.0, 0.0],
        })
        self.assertEqual(ok["effective_times_source"], "t39_continuous_knot_grid")
        self.assertEqual(ok["horizon_s"], 60.0)
        self.assertIsNone(ok["dt_s"])
        self.assertEqual(ok["n_steps"], 25)

    def test_collapsed_rollout_cost_strictly_exceeds_max_surviving_hemolysis_ceiling(self) -> None:
        from wombmodels.engineering import closed_loop_ap_control as cl

        extreme = {
            "schema_version": 1,
            "scenario_label": "extreme_windup_cost_order",
            "source_provenance": "unit_test",
            "horizon_s": 25.0,
            "dt_s": 2.5,
            "theta_true": [0.0, 1.0, 0.22, 0.0],
            "u_pump_max_mmHg": 25.0,
            "sensor_bias": {"umbilical_mL_per_s": -2.0},
            "bias_onset_s": 0.0,
        }
        replay = cl.run_opt_in_scenario_replay(self.t38_cfg, self.t39_cfg, extreme)
        pi_res = replay["policies"]["reactive_bulk_pi"]
        self.assertTrue(pi_res["collapsed"])
        self.assertGreater(pi_res["composite_closed_loop_cost"], 10_000.0)

    def test_study4_counts_only_post_onset_detections_and_separates_pre_attack_false_alarms(self) -> None:
        from unittest import mock
        from wombmodels.engineering import closed_loop_ap_control as cl

        fake_pre_onset_trip = {
            "policy": "failover_guarded_supervisory",
            "sensor_regime": "full_combined",
            "diagnostic_only": False,
            "collapsed": False,
            "survived_horizon": True,
            "ekf_all_spd": True,
            "ekf_domain_fallback_count": 0,
            "failover_tripped": True,
            "detection_time_s": 2.5,
            "detection_delay_s": None,
            "peak_u_pump_mmHg": 0.0,
            "mean_u_pump_mmHg": 0.0,
            "peak_u_gas_mmHg": 0.0,
            "peak_arterial_pressure_mmHg": 31.0,
            "mean_arterial_venous_diff_mmHg": 6.5,
            "min_arterial_venous_diff_mmHg": 6.0,
            "mean_umbilical_flow_mL_per_s": 0.9,
            "min_effective_exchange_mL_per_s": 0.85,
            "min_cerebral_flow_mL_per_s": 0.5,
            "min_cerebral_do2_mL_per_s": 0.011,
            "cumulative_cerebral_do2_mL": 0.6,
            "cerebral_do2_rmse_mL_per_s": 0.0,
            "umbilical_flow_rmse_mL_per_s": 0.0,
            "arterial_po2_rmse_mmHg": 0.0,
            "oxygenator_o2_rmse_mL_per_s": 0.0,
            "max_slew_violation": 0.0,
            "max_conservation_residual_mL": 0.0,
            "ekf_latent_norm_rmse": 0.1,
            "composite_closed_loop_cost": 1.0,
            "hemolysis": {
                "laws": {
                    law: {"hi": 1e-6, "nih_g_per_100L": 1e-3}
                    for law in ("giersiepen_1990", "heuser_opitz_1980", "zhang_2011")
                }
            },
        }
        with mock.patch.object(cl, "simulate_closed_loop_ap", return_value=fake_pre_onset_trip):
            s4 = cl.run_ar1_failover_study(self.t38_cfg, n_replicates=2, n_control_false_alarm_replicates=2)
        for row in s4["summary_rows"]:
            self.assertEqual(row["total_attack_detections"], 0)
            self.assertEqual(row["pre_attack_false_alarms"], 2)


if __name__ == "__main__":
    unittest.main()
