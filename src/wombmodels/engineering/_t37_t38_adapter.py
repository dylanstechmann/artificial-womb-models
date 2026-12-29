"""Read-only T37/T38 adapter isolating private ovine fixture imports for Module 3B.

Encapsulates all read-only imports from pinned ``ovine_observability.py`` and
``ovine_support_extensions.py`` so ``causal_state_estimation.py`` stays decoupled
from private module internals and contains zero inline imports.
"""
from __future__ import annotations

from typing import Sequence

from ..artifacts import InputError
from ..ovine_handoff_compatibility import (
    WORLD_NAMES as T39_WORLD_NAMES,
    _phase_one_grid as t39_phase_one_grid,
    _phase_two_grid as t39_phase_two_grid,
    _validate as t39_validate,
    schedule_resistance as t39_schedule_resistance,
)
from ..ovine_observability import _validate as t38_validate
from ..ovine_support_extensions import (
    _conservation_residuals as t37_conservation_residuals,
    _evaluate as t37_evaluate,
    _initial_state as t37_initial_state,
    _rk4_step as t37_rk4_step,
    _validate as t37_validate,
    effective_systemic_resistance,
)
from ..physics._fitting import _validate_finite_float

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

AUGMENTED_OVINE_STATE_NAMES: tuple[str, ...] = (
    "arterial_volume_mL",
    "venous_volume_mL",
    "arterial_o2_inventory_mL",
    "venous_o2_inventory_mL",
    "arterial_co2_inventory_mL",
    "venous_co2_inventory_mL",
    "f_shunt",
    "fouling_scale",
    "r_cer_share",
    "delta_r_u_mmHg_s_per_mL",
)

LATENT_PARAM_NAMES: tuple[str, ...] = AUGMENTED_OVINE_STATE_NAMES[6:]

SENSOR_REGIME_CHANNELS: dict[str, tuple[str, ...]] = {
    "bulk_only": ALL_OVINE_OBS_CHANNELS[0:8],
    "bulk_plus_regional_do2": ALL_OVINE_OBS_CHANNELS[0:10],
    "bulk_plus_pre_remixing": ALL_OVINE_OBS_CHANNELS[0:8] + ALL_OVINE_OBS_CHANNELS[10:12],
    "full_combined": ALL_OVINE_OBS_CHANNELS[0:12],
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


def validate_t39_handoff_config(t39_config: dict) -> tuple[dict, dict]:
    """Validate a T39 handoff compatibility config read-only, returning ``(t37_base_params, experiment)``."""
    base_ext_cfg, experiment = t39_validate(t39_config)
    return t37_validate(base_ext_cfg), experiment


def t39_continuous_grid_and_schedule(
    t39_config: dict,
    world: str,
) -> tuple[dict, dict, tuple[float, ...], object]:
    """Return validated T39 ``(base_params, experiment, continuous_times, ru_at_time)``."""
    base_params, experiment = validate_t39_handoff_config(t39_config)
    if world not in T39_WORLD_NAMES:
        raise InputError(f"Unknown T39 handoff world: {world!r}")
    g1 = t39_phase_one_grid(base_params, experiment)
    g2 = t39_phase_two_grid(base_params, experiment)
    times = tuple(g1 + g2[1:])

    def _ru_at(time_s: float) -> float:
        return float(t39_schedule_resistance(world, time_s, base_params, experiment))

    return base_params, experiment, times, _ru_at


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


def build_t37_actuated_params(
    base_params: dict,
    aug_state: Sequence[float],
    *,
    u_gas_mmHg: float = 0.0,
    u_pump_mmHg: float = 0.0,
    r_u_override_mmHg_s_per_mL: float | None = None,
) -> tuple[dict, float]:
    """Construct read-only actuated T37 parameter view without mutating ``base_params``.

    ``u_pump_mmHg`` adds to ``hemodynamics.device_pressure_mmHg`` (boosting umbilical
    flow ``Q_u = (Pa - Pv + P_dev_eff) / R_u`` while unloading ``Pa - Pv``).
    ``u_gas_mmHg`` adds to ``device.po2_mmHg`` while transfer coefficients/caps stay
    scaled by latent ``fouling_scale``.
    """
    u_gas = _validate_finite_float(u_gas_mmHg, "u_gas_mmHg", max_abs=1e4)
    u_pump = _validate_finite_float(u_pump_mmHg, "u_pump_mmHg", max_abs=1e4)
    params, ru_eff = build_t37_params_from_augmented_state(base_params, aug_state)

    if r_u_override_mmHg_s_per_mL is not None:
        ru_eff = _validate_finite_float(
            r_u_override_mmHg_s_per_mL,
            "r_u_override_mmHg_s_per_mL",
            positive=True,
            max_abs=1e5,
        )
    elif ru_eff <= 0.0:
        raise InputError(f"Effective umbilical resistance must be positive, got {ru_eff}")

    if u_pump != 0.0:
        base_hemo = params["hemodynamics"]
        params = {
            **params,
            "hemodynamics": {
                **base_hemo,
                "device_pressure_mmHg": float(base_hemo["device_pressure_mmHg"]) + u_pump,
            },
        }
    if u_gas != 0.0:
        base_dev = params["device"]
        po2_eff = float(base_dev["po2_mmHg"]) + u_gas
        if po2_eff < 0.0:
            raise InputError(f"Effective device PO2 must be nonnegative, got {po2_eff}")
        params = {
            **params,
            "device": {
                **base_dev,
                "po2_mmHg": po2_eff,
            },
        }
    return params, ru_eff


def ovine_actuated_step(
    phys_state6: Sequence[float],
    latent4: Sequence[float],
    dt_s: float,
    base_params: dict,
    *,
    u_gas_mmHg: float = 0.0,
    u_pump_mmHg: float = 0.0,
    r_u_override_mmHg_s_per_mL: float | None = None,
    substeps: int = 2,
) -> tuple[list[float], dict[str, float]]:
    """Propagate 6 T37 physical states by RK4 under constant step controls and return conservation residuals."""
    if len(phys_state6) != 6:
        raise InputError(f"phys_state6 must have length 6, got {len(phys_state6)}")
    if len(latent4) != 4:
        raise InputError(f"latent4 must have length 4, got {len(latent4)}")
    dt = _validate_finite_float(dt_s, "dt_s", nonneg=True, max_abs=1e4)
    if isinstance(substeps, bool) or not isinstance(substeps, int) or substeps < 1 or substeps > 256:
        raise InputError(f"substeps must be an integer in [1, 256], got {substeps!r}")
    aug_state = [float(v) for v in phys_state6] + [float(v) for v in latent4]
    params, ru_eff = build_t37_actuated_params(
        base_params,
        aug_state,
        u_gas_mmHg=u_gas_mmHg,
        u_pump_mmHg=u_pump_mmHg,
        r_u_override_mmHg_s_per_mL=r_u_override_mmHg_s_per_mL,
    )
    initial19 = list(aug_state[:6]) + [0.0] * 13
    full19 = list(initial19)
    if dt > 0.0:
        h = dt / substeps
        for _ in range(substeps):
            full19 = t37_rk4_step(full19, h, params, umbilical_resistance_mmHg_s_per_mL=ru_eff)
    residuals = t37_conservation_residuals(full19, initial19)
    return list(full19[:6]), residuals


def ovine_actuated_observe(
    phys_state6: Sequence[float],
    latent4: Sequence[float],
    base_params: dict,
    channels: Sequence[str],
    *,
    u_gas_mmHg: float = 0.0,
    u_pump_mmHg: float = 0.0,
    r_u_override_mmHg_s_per_mL: float | None = None,
) -> list[float]:
    """Evaluate exact T37 instantaneous channels under explicit step controls."""
    if len(phys_state6) != 6:
        raise InputError(f"phys_state6 must have length 6, got {len(phys_state6)}")
    if len(latent4) != 4:
        raise InputError(f"latent4 must have length 4, got {len(latent4)}")
    aug_state = [float(v) for v in phys_state6] + [float(v) for v in latent4]
    params, ru_eff = build_t37_actuated_params(
        base_params,
        aug_state,
        u_gas_mmHg=u_gas_mmHg,
        u_pump_mmHg=u_pump_mmHg,
        r_u_override_mmHg_s_per_mL=r_u_override_mmHg_s_per_mL,
    )
    full19 = list(aug_state[:6]) + [0.0] * 13
    _, details = t37_evaluate(full19, params, umbilical_resistance_mmHg_s_per_mL=ru_eff)
    return _extract_ovine_channels(details, channels)


def validate_t39_handoff_config(t39_config: dict) -> tuple[dict, dict]:
    """Validate a T39 handoff compatibility config read-only, returning ``(t37_base_params, experiment)``."""
    base_ext_cfg, experiment = t39_validate(t39_config)
    return t37_validate(base_ext_cfg), experiment


def t39_continuous_grid_and_schedule(
    t39_config: dict,
    world: str,
) -> tuple[dict, dict, tuple[float, ...], object]:
    """Return validated T39 ``(base_params, experiment, continuous_times, ru_at_time)``."""
    base_params, experiment = validate_t39_handoff_config(t39_config)
    if world not in T39_WORLD_NAMES:
        raise InputError(f"Unknown T39 handoff world: {world!r}")
    g1 = t39_phase_one_grid(base_params, experiment)
    g2 = t39_phase_two_grid(base_params, experiment)
    times = tuple(g1 + g2[1:])

    def _ru_at(time_s: float) -> float:
        return float(t39_schedule_resistance(world, time_s, base_params, experiment))

    return base_params, experiment, times, _ru_at
