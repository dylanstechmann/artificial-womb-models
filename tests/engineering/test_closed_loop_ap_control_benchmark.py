"""Unit, benchmark, parity, and local-evidence tests for Wave E Module 3C (closed-loop AP control)."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
