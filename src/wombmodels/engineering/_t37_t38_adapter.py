"""Read-only T37/T38 adapter isolating private ovine fixture imports for Module 3B.

Encapsulates all read-only imports from pinned ``ovine_observability.py`` and
``ovine_support_extensions.py`` so ``causal_state_estimation.py`` stays decoupled
from private module internals and contains zero inline imports.
"""
from __future__ import annotations

from typing import Sequence

from ..ovine_observability import _validate as t38_validate
from ..ovine_support_extensions import (
    _evaluate as t37_evaluate,
    _initial_state as t37_initial_state,
    _rk4_step as t37_rk4_step,
    _validate as t37_validate,
    effective_systemic_resistance,
)

ALL_OVINE_OBS_CHANNELS: tuple[str, ...] = (
    "arterial_pressure_mmHg",
    "venous_pressure_mmHg",
    "umbilical_mL_per_s",
    "arterial_po2_mmHg",
    "venous_po2_mmHg",
    "arterial_pco2_mmHg",
    "umbilical_o2_mL_per_dL",
    "oxygenator_o2_mL_per_s",
    "cerebral_mL_per_s",
    "cerebral_do2_mL_per_s",
    "effective_exchange_umbilical_mL_per_s",
    "effective_umbilical_o2_mL_per_dL",
)

# Synthetic measurement noise standard deviations scaled to T38 synthetic fixture
# channel magnitudes (explicitly non-physiological engineering noise assumptions).
OVINE_OBS_SIGMAS: dict[str, float] = {
    "arterial_pressure_mmHg": 0.25,
    "venous_pressure_mmHg": 0.15,
    "umbilical_mL_per_s": 0.025,
    "arterial_po2_mmHg": 0.40,
    "venous_po2_mmHg": 0.30,
    "arterial_pco2_mmHg": 0.30,
    "umbilical_o2_mL_per_dL": 0.025,
    "oxygenator_o2_mL_per_s": 1.5e-4,
    "cerebral_mL_per_s": 0.020,
    "cerebral_do2_mL_per_s": 6.0e-4,
    "effective_exchange_umbilical_mL_per_s": 0.020,
    "effective_umbilical_o2_mL_per_dL": 0.025,
}

SENSOR_REGIME_CHANNELS: dict[str, tuple[str, ...]] = {
    "bulk_only": ALL_OVINE_OBS_CHANNELS[0:8],
    "bulk_plus_regional_do2": ALL_OVINE_OBS_CHANNELS[0:10],
    "bulk_plus_pre_remixing": ALL_OVINE_OBS_CHANNELS[0:8] + ALL_OVINE_OBS_CHANNELS[10:12],
    "full_combined": ALL_OVINE_OBS_CHANNELS[0:12],
}

EXPECTED_FIM_RANKS: dict[str, int] = {
    "bulk_only": 2,
    "bulk_plus_regional_do2": 3,
    "bulk_plus_pre_remixing": 3,
    "full_combined": 4,
}


def validate_t38_base_params(t38_config: dict) -> dict:
    """Validate a T38 observability config and return its validated read-only T37 base params."""
    base_ext_cfg, _ = t38_validate(t38_config)
    return t37_validate(base_ext_cfg)


def build_t37_params_from_augmented_state(
    base_params: dict,
    aug_state: Sequence[float],
) -> tuple[dict, float]:
    """Construct read-only T37 parameter view from augmented latent fault parameters.

    ``r_cer_share`` preserves effective total systemic resistance ``R_s`` identically
    via ``R_cer = R_s / r_cer_share``, ``R_vis = R_s / (1 - r_cer_share)``.
    Shallow-copies only the 3 mutated sub-dicts so pinned ``base_params`` is never mutated.
    """
    f_shunt = aug_state[6]
    fouling_scale = aug_state[7]
    r_cer_share = aug_state[8]
    delta_r_u = aug_state[9]

    base_branches = base_params["systemic_branches"]
    r_s = effective_systemic_resistance(base_branches)
    base_dev = base_params["device"]
    params = {
        **base_params,
        "fetal_shunt": {"shunt_fraction": f_shunt},
        "systemic_branches": {
            **base_branches,
            "cerebral_resistance_mmHg_s_per_mL": r_s / r_cer_share,
            "visceral_resistance_mmHg_s_per_mL": r_s / (1.0 - r_cer_share),
        },
        "device": {
            **base_dev,
            "o2_transfer_coefficient_mL_per_s_per_mmHg": (
                base_dev["o2_transfer_coefficient_mL_per_s_per_mmHg"] * fouling_scale
            ),
            "co2_removal_coefficient_mL_per_s_per_mmHg": (
                base_dev["co2_removal_coefficient_mL_per_s_per_mmHg"] * fouling_scale
            ),
            "max_o2_transfer_mL_per_s": base_dev["max_o2_transfer_mL_per_s"] * fouling_scale,
            "max_co2_removal_mL_per_s": base_dev["max_co2_removal_mL_per_s"] * fouling_scale,
        },
    }
    ru_eff = base_params["hemodynamics"]["umbilical_resistance_mmHg_s_per_mL"] + delta_r_u
    return params, ru_eff


def _extract_ovine_channels(details: dict, channels: Sequence[str]) -> list[float]:
    lookup = {
        "arterial_pressure_mmHg": details["arterial_pressure_mmHg"],
        "venous_pressure_mmHg": details["venous_pressure_mmHg"],
        "umbilical_mL_per_s": details["flows"]["umbilical_mL_per_s"],
        "arterial_po2_mmHg": details["po2"]["arterial"],
        "venous_po2_mmHg": details["po2"]["venous"],
        "arterial_pco2_mmHg": details["pco2"]["arterial"],
        "umbilical_o2_mL_per_dL": details["return_content"]["umbilical_o2_mL_per_dL"],
        "oxygenator_o2_mL_per_s": details["oxygenator_o2_mL_per_s"],
        "cerebral_mL_per_s": details["flows"]["cerebral_mL_per_s"],
        "cerebral_do2_mL_per_s": details["cerebral_do2_mL_per_s"],
        "effective_exchange_umbilical_mL_per_s": details["flows"]["effective_exchange_umbilical_mL_per_s"],
        "effective_umbilical_o2_mL_per_dL": details["return_content"]["effective_umbilical_o2_mL_per_dL"],
    }
    return [float(lookup[ch]) for ch in channels]


def ovine_augmented_step(
    aug_state: Sequence[float],
    dt_s: float,
    base_params: dict,
    *,
    substeps: int = 2,
) -> list[float]:
    """Propagate 6 T37 physical states by RK4 read-only while holding 4 latent fault states."""
    params, ru_eff = build_t37_params_from_augmented_state(base_params, aug_state)
    full19 = list(aug_state[:6]) + [0.0] * 13
    h = dt_s / substeps
    for _ in range(substeps):
        full19 = t37_rk4_step(full19, h, params, umbilical_resistance_mmHg_s_per_mL=ru_eff)
    return list(full19[:6]) + list(aug_state[6:10])


def ovine_augmented_observe(
    aug_state: Sequence[float],
    base_params: dict,
    channels: Sequence[str],
) -> list[float]:
    """Evaluate exact T37 instantaneous measurement channels from augmented 10-state vector."""
    params, ru_eff = build_t37_params_from_augmented_state(base_params, aug_state)
    full19 = list(aug_state[:6]) + [0.0] * 13
    _, details = t37_evaluate(full19, params, umbilical_resistance_mmHg_s_per_mL=ru_eff)
    return _extract_ovine_channels(details, channels)


def simulate_ovine_fault_trajectory(
    base_params: dict,
    *,
    theta_true: Sequence[float],
    times: Sequence[float],
    substeps: int = 2,
) -> tuple[list[list[float]], list[list[float]]]:
    """Simulate deterministic noise-free augmented trajectory & full 12-channel outputs."""
    init6 = t37_initial_state(base_params)[:6]
    x = list(init6) + [float(v) for v in theta_true]
    states: list[list[float]] = [list(x)]
    outputs: list[list[float]] = [ovine_augmented_observe(x, base_params, ALL_OVINE_OBS_CHANNELS)]
    for k in range(1, len(times)):
        dt = float(times[k]) - float(times[k - 1])
        x = ovine_augmented_step(x, dt, base_params, substeps=substeps)
        states.append(list(x))
        outputs.append(ovine_augmented_observe(x, base_params, ALL_OVINE_OBS_CHANNELS))
    return states, outputs
