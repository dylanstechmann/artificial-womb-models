"""Read-only T37/T38 adapter isolating private ovine fixture imports for Module 3B.

Encapsulates all read-only imports from pinned ``ovine_observability.py`` and
``ovine_support_extensions.py`` so ``causal_state_estimation.py`` stays decoupled
from private module internals and contains zero inline imports.
"""
from __future__ import annotations

import math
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
    _, obs = ovine_actuated_rhs_and_observe(
        phys_state6,
        latent4,
        base_params,
        channels,
        u_gas_mmHg=u_gas_mmHg,
        u_pump_mmHg=u_pump_mmHg,
        r_u_override_mmHg_s_per_mL=r_u_override_mmHg_s_per_mL,
    )
    return obs


def ovine_actuated_rhs_and_observe(
    phys_state6: Sequence[float],
    latent4: Sequence[float],
    base_params: dict,
    channels: Sequence[str],
    *,
    u_gas_mmHg: float = 0.0,
    u_pump_mmHg: float = 0.0,
    r_u_override_mmHg_s_per_mL: float | None = None,
) -> tuple[list[float], list[float]]:
    """Evaluate exact T37 continuous 6-state RHS derivatives and requested channels in one pass."""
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
    deriv19, details = t37_evaluate(full19, params, umbilical_resistance_mmHg_s_per_mL=ru_eff)
    return [float(v) for v in deriv19[:6]], _extract_ovine_channels(details, channels)


def _hill_sat_and_deriv(p: float, p50: float, hill_n: float) -> tuple[float, float]:
    """Overflow-safe log-space Hill saturation s(p) and ds/dp."""
    if p <= 0.0:
        return 0.0, 0.0
    log_r = hill_n * math.log(p / p50)
    if log_r >= 700.0:
        return 1.0, 0.0
    if log_r <= -700.0:
        return 0.0, 0.0
    r = math.exp(log_r)
    s = r / (1.0 + r)
    ds_dp = (hill_n / p) * s * (1.0 - s)
    return s, ds_dp


def _fast_po2_from_o2_content(
    content: float,
    hb: float,
    p50: float,
    hill_n: float,
    alpha: float,
    max_po2: float,
) -> float:
    """Fast safeguarded Newton O2 inversion matching pinned T37 bisection to < 1e-8 mmHg."""
    if not math.isfinite(content) or content < 0.0:
        raise InputError("Negative or non-finite O2 content")
    if content == 0.0:
        return 0.0
    cap = 1.34 * hb
    if cap == 0.0:
        if alpha <= 0.0:
            raise InputError("O2 inversion PO2 bracket exhausted")
        p = content / alpha
        if not math.isfinite(p) or p > max_po2:
            raise InputError("O2 inversion PO2 bracket exhausted")
        return p
    s_hi, _ = _hill_sat_and_deriv(max_po2, p50, hill_n)
    c_hi = cap * s_hi + alpha * max_po2
    if content > c_hi:
        raise InputError("O2 inversion PO2 bracket exhausted")
    if content == c_hi:
        return max_po2
    # Analytic Hill initial guess (exact when alpha == 0)
    frac = content / cap
    if frac < 0.98:
        log_guess = math.log(p50) + math.log(frac / max(1e-12, 1.0 - frac)) / hill_n
        p = math.exp(min(700.0, max(-700.0, log_guess)))
        p = min(max_po2 * 0.999, max(1e-9, p))
    else:
        p = min(max_po2 * 0.95, max(p50, (content - cap) / max(alpha, 1e-9)))
    lo, hi = 0.0, max_po2
    for _ in range(30):
        s, ds_dp = _hill_sat_and_deriv(p, p50, hill_n)
        f_val = cap * s + alpha * p - content
        if abs(f_val) <= 1e-12:
            return p
        if f_val < 0.0:
            lo = p
        else:
            hi = p
        df = cap * ds_dp + alpha
        cand = p - f_val / df if df > 0.0 else 0.5 * (lo + hi)
        if cand <= lo or cand >= hi or not math.isfinite(cand):
            cand = 0.5 * (lo + hi)
        if abs(cand - p) <= 1e-11:
            return cand
        p = cand
    return 0.5 * (lo + hi)


def _fast_pco2_from_co2_content(
    content: float,
    k_co2: float,
    b_max: float,
    k_b: float,
    max_pco2: float,
) -> float:
    """Exact closed-form quadratic CO2 inversion matching pinned T37 bisection to < 1e-8 mmHg."""
    if not math.isfinite(content) or content < 0.0:
        raise InputError("Negative or non-finite CO2 content")
    if content == 0.0:
        return 0.0
    c_hi = k_co2 * max_pco2 + (b_max * max_pco2 / (max_pco2 + k_b) if b_max > 0.0 else 0.0)
    if content > c_hi:
        raise InputError("CO2 inversion PCO2 bracket exhausted")
    if content == c_hi:
        return max_pco2
    if b_max == 0.0:
        if k_co2 <= 0.0:
            raise InputError("CO2 inversion PCO2 bracket exhausted")
        return content / k_co2
    if k_co2 == 0.0:
        if b_max - content <= 0.0:
            raise InputError("CO2 inversion PCO2 bracket exhausted")
        return content * k_b / (b_max - content)
    # k_co2 * P^2 + (k_co2 * k_b + b_max - content) * P - content * k_b = 0
    b_lin = k_co2 * k_b + b_max - content
    disc = math.sqrt(b_lin * b_lin + 4.0 * k_co2 * content * k_b)
    if b_lin >= 0.0:
        return (2.0 * content * k_b) / (b_lin + disc)
    return (-b_lin + disc) / (2.0 * k_co2)


def fast_t37_actuated_rhs_and_observe(
    phys_state6: Sequence[float],
    latent4: Sequence[float],
    base_params: dict,
    channels: Sequence[str],
    *,
    u_gas_mmHg: float = 0.0,
    u_pump_mmHg: float = 0.0,
    r_u_override_mmHg_s_per_mL: float | None = None,
) -> tuple[list[float], list[float]]:
    """Fast analytic-inversion evaluator for online EKF linearization matching pinned T37 within 1e-8."""
    va = float(phys_state6[0])
    vv = float(phys_state6[1])
    o2_a = float(phys_state6[2])
    o2_v = float(phys_state6[3])
    co2_a = float(phys_state6[4])
    co2_v = float(phys_state6[5])
    if not all(math.isfinite(v) for v in (va, vv, o2_a, o2_v, co2_a, co2_v)):
        raise InputError("Non-finite physical state in fast_t37_actuated_rhs_and_observe")
    if va <= 0.0 or vv <= 0.0 or o2_a < 0.0 or o2_v < 0.0 or co2_a < 0.0 or co2_v < 0.0:
        raise InputError("Non-physical state volume or gas inventory")

    f_shunt = float(latent4[0])
    fouling = float(latent4[1])
    r_cer_share = float(latent4[2])
    delta_ru = float(latent4[3])
    u_gas = float(u_gas_mmHg)
    u_pump = float(u_pump_mmHg)
    if not all(math.isfinite(v) for v in (f_shunt, fouling, r_cer_share, delta_ru, u_gas, u_pump)):
        raise InputError("Non-finite latent parameter or control input")
    if r_u_override_mmHg_s_per_mL is not None and not math.isfinite(float(r_u_override_mmHg_s_per_mL)):
        raise InputError("Non-finite r_u_override_mmHg_s_per_mL")
    if not (0.0 <= f_shunt <= 1.0):
        raise InputError(f"f_shunt must lie in [0, 1], got {f_shunt}")
    if fouling <= 0.0:
        raise InputError(f"fouling_scale must be positive, got {fouling}")
    if not (0.0 < r_cer_share < 1.0):
        raise InputError(f"r_cer_share must lie in (0, 1), got {r_cer_share}")

    hemo = base_params["hemodynamics"]
    art = hemo["arterial"]
    ven = hemo["venous"]
    ca = art["compliance_mL_per_mmHg"] * (
        1.0 + art["compliance_volume_growth"] * (va / art["reference_volume_mL"] - 1.0)
    )
    cv = ven["compliance_mL_per_mmHg"] * (
        1.0 + ven["compliance_volume_growth"] * (vv / ven["reference_volume_mL"] - 1.0)
    )
    if ca <= 0.0 or cv <= 0.0:
        raise InputError("Volume-dependent compliance must be positive")
    pa = (va - art["unstressed_volume_mL"]) / ca
    pv = (vv - ven["unstressed_volume_mL"]) / cv
    diff = pa - pv

    branches = base_params["systemic_branches"]
    r_s = effective_systemic_resistance(branches)
    r_cer = r_s / r_cer_share
    r_vis = r_s / (1.0 - r_cer_share)
    q_cer = diff / r_cer
    q_vis = diff / r_vis
    qs = q_cer + q_vis
    ru = (
        float(r_u_override_mmHg_s_per_mL)
        if r_u_override_mmHg_s_per_mL is not None
        else float(hemo["umbilical_resistance_mmHg_s_per_mL"]) + delta_ru
    )
    if ru <= 0.0:
        raise InputError("Umbilical resistance must be positive")
    p_dev = float(hemo["device_pressure_mmHg"]) + float(u_pump_mmHg)
    qu = (diff + p_dev) / ru
    qc = (-diff + float(hemo["cardiac_pressure_mmHg"])) / float(hemo["cardiac_resistance_mmHg_s_per_mL"])
    q_u_eff = (1.0 - f_shunt) * qu
    if qs < 0.0 or q_cer < 0.0 or q_vis < 0.0 or qu < 0.0 or q_u_eff < 0.0 or qc < 0.0:
        raise InputError("Unsupported reverse flow")

    c_o2_a = o2_a / (va * 0.01)
    c_o2_v = o2_v / (vv * 0.01)
    c_co2_a = co2_a / (va * 0.01)
    c_co2_v = co2_v / (vv * 0.01)

    ox = base_params["oxygen"]
    po2_a = _fast_po2_from_o2_content(
        c_o2_a, ox["hemoglobin_g_per_dL"], ox["p50_mmHg"], ox["hill_exponent"],
        ox["alpha_dissolved_mL_per_dL_per_mmHg"], ox["max_po2_mmHg"],
    )
    po2_v = _fast_po2_from_o2_content(
        c_o2_v, ox["hemoglobin_g_per_dL"], ox["p50_mmHg"], ox["hill_exponent"],
        ox["alpha_dissolved_mL_per_dL_per_mmHg"], ox["max_po2_mmHg"],
    )
    co2_cfg = base_params["co2"]
    pco2_a = _fast_pco2_from_co2_content(
        c_co2_a, co2_cfg["solubility_mL_per_dL_per_mmHg"], co2_cfg["bicarbonate_capacity_mL_per_dL"],
        co2_cfg["bicarbonate_half_saturation_mmHg"], co2_cfg["max_pco2_mmHg"],
    )
    _fast_pco2_from_co2_content(
        c_co2_v, co2_cfg["solubility_mL_per_dL_per_mmHg"], co2_cfg["bicarbonate_capacity_mL_per_dL"],
        co2_cfg["bicarbonate_half_saturation_mmHg"], co2_cfg["max_pco2_mmHg"],
    )

    met = base_params["metabolism"]
    dev = base_params["device"]
    fetal_o2 = met["fetal_o2_consumption_mL_per_s"]
    fetal_co2 = met["fetal_co2_production_mL_per_s"]
    cer_o2 = branches["cerebral_o2_consumption_fraction"] * fetal_o2
    vis_o2 = (1.0 - branches["cerebral_o2_consumption_fraction"]) * fetal_o2
    cer_co2 = branches["cerebral_co2_production_fraction"] * fetal_co2
    vis_co2 = (1.0 - branches["cerebral_co2_production_fraction"]) * fetal_co2
    plac_o2 = met["placental_o2_consumption_mL_per_s"]
    plac_co2 = met["placental_co2_production_mL_per_s"]

    dev_po2 = float(dev["po2_mmHg"]) + float(u_gas_mmHg)
    if dev_po2 < 0.0:
        raise InputError("Effective device PO2 must be nonnegative")
    exch_scale = 1.0 - f_shunt
    dev_o2 = exch_scale * min(
        dev["max_o2_transfer_mL_per_s"] * fouling,
        (dev["o2_transfer_coefficient_mL_per_s_per_mmHg"] * fouling) * max(0.0, dev_po2 - po2_a),
    )
    dev_co2 = exch_scale * min(
        dev["max_co2_removal_mL_per_s"] * fouling,
        (dev["co2_removal_coefficient_mL_per_s_per_mmHg"] * fouling) * max(0.0, pco2_a - dev["pco2_mmHg"]),
    )

    def _ret(flow: float, ca_c: float, rate: float) -> float:
        if flow == 0.0:
            if rate != 0.0:
                raise InputError("Zero flow cannot carry nonzero gas source/sink")
            return ca_c
        val = ca_c + rate / (flow * 0.01)
        if val < 0.0:
            raise InputError("Negative return content")
        return val

    _ret(qs, c_o2_a, -fetal_o2)
    _ret(q_cer, c_o2_a, -cer_o2)
    _ret(q_vis, c_o2_a, -vis_o2)
    eff_u_o2 = _ret(q_u_eff, c_o2_a, dev_o2 - plac_o2)
    u_o2 = _ret(qu, c_o2_a, dev_o2 - plac_o2)
    _ret(qs, c_co2_a, fetal_co2)
    _ret(q_cer, c_co2_a, cer_co2)
    _ret(q_vis, c_co2_a, vis_co2)
    _ret(q_u_eff, c_co2_a, plac_co2 - dev_co2)
    _ret(qu, c_co2_a, plac_co2 - dev_co2)

    deriv6 = [
        qc - qs - qu,
        qs + qu - qc,
        (qc * c_o2_v - qs * c_o2_a - qu * c_o2_a) * 0.01,
        (qs * c_o2_a + qu * c_o2_a - qc * c_o2_v) * 0.01 - fetal_o2 + dev_o2 - plac_o2,
        (qc * c_co2_v - qs * c_co2_a - qu * c_co2_a) * 0.01,
        (qs * c_co2_a + qu * c_co2_a - qc * c_co2_v) * 0.01 + fetal_co2 + plac_co2 - dev_co2,
    ]
    if not channels:
        return deriv6, []
    lookup = {
        "arterial_pressure_mmHg": pa,
        "venous_pressure_mmHg": pv,
        "umbilical_mL_per_s": qu,
        "arterial_po2_mmHg": po2_a,
        "venous_po2_mmHg": po2_v,
        "arterial_pco2_mmHg": pco2_a,
        "umbilical_o2_mL_per_dL": u_o2,
        "oxygenator_o2_mL_per_s": dev_o2,
        "cerebral_mL_per_s": q_cer,
        "cerebral_do2_mL_per_s": q_cer * c_o2_a * 0.01,
        "effective_exchange_umbilical_mL_per_s": q_u_eff,
        "effective_umbilical_o2_mL_per_dL": eff_u_o2,
    }
    return deriv6, [float(lookup[ch]) for ch in channels]


def fast_t37_actuated_step(
    phys_state6: Sequence[float],
    latent4: Sequence[float],
    dt_s: float,
    base_params: dict,
    *,
    u_gas_mmHg: float = 0.0,
    u_pump_mmHg: float = 0.0,
    substeps: int = 1,
) -> list[float]:
    """Fast RK4 6-state step for online EKF mean prediction matching pinned T37 to < 1e-11."""
    s = [float(v) for v in phys_state6]
    if dt_s <= 0.0:
        return s
    h = dt_s / substeps
    for _ in range(substeps):
        k1, _ = fast_t37_actuated_rhs_and_observe(s, latent4, base_params, (), u_gas_mmHg=u_gas_mmHg, u_pump_mmHg=u_pump_mmHg)
        s2 = [v + 0.5 * h * d for v, d in zip(s, k1)]
        k2, _ = fast_t37_actuated_rhs_and_observe(s2, latent4, base_params, (), u_gas_mmHg=u_gas_mmHg, u_pump_mmHg=u_pump_mmHg)
        s3 = [v + 0.5 * h * d for v, d in zip(s, k2)]
        k3, _ = fast_t37_actuated_rhs_and_observe(s3, latent4, base_params, (), u_gas_mmHg=u_gas_mmHg, u_pump_mmHg=u_pump_mmHg)
        s4 = [v + h * d for v, d in zip(s, k3)]
        k4, _ = fast_t37_actuated_rhs_and_observe(s4, latent4, base_params, (), u_gas_mmHg=u_gas_mmHg, u_pump_mmHg=u_pump_mmHg)
        s = [v + (h / 6.0) * (a + 2.0 * b + 2.0 * c + d) for v, a, b, c, d in zip(s, k1, k2, k3, k4)]
    return s
