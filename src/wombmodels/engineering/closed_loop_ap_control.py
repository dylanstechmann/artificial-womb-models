"""Module 3C: Coupled closed-loop AP control, failover & handoff transients (Wave E / D29).

Unifies Module 3A (three-law wall-shear hemolysis & ASTM F1841 NIH), Module 3B
(continuous-discrete Joseph-form EKF state/fault estimation & sensor-regime
observability), pinned T37/T38/T39 read-only dimensional ovine physics, and
post-alarm closed-loop AR(1) sensor-failover dynamics into a single 100% pure
Python standard-library engineering benchmark.

Strictly non-clinical, synthetic dimensional research software:
- biological_gates_advanced == 0
- clinical_setpoints == False
- procurement_authorized == False
- cross_species_pooling == False
- oracle_ground_truth_available_in_deployment == False
"""
from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from ..artifacts import InputError
from ..physics._fitting import _validate_finite_float
from . import _t37_t38_adapter as adapter
from . import ap_oxygenator_hydraulics as ap3a
from . import causal_state_estimation as cse3b

CLOSED_LOOP_CHECK_IDS: tuple[str, ...] = (
    "zero_control_reduces_to_t37_t39_exact",
    "observer_separation_full_beats_bulk_on_hidden_faults",
    "pump_assist_hemolysis_and_steal_tradeoff_monotone",
    "sensor_bias_failover_bounds_windup_vs_reactive_pi",
    "handoff_closed_loop_shaping_preserves_conservation_and_ordering",
    "safety_bounds_and_non_clinical_guardrails_enforced",
)

POLICY_NAMES: tuple[str, ...] = (
    "open_loop_baseline",
    "reactive_bulk_pi",
    "observer_coupled_supervisory",
    "failover_guarded_supervisory",
)
DIAGNOSTIC_ORACLE_POLICY = "oracle_reference_bound"
ALL_SUPPORTED_POLICIES: frozenset[str] = frozenset(POLICY_NAMES) | {DIAGNOSTIC_ORACLE_POLICY}

HANDOFF_WORLDS: tuple[str, ...] = tuple(adapter.T39_WORLD_NAMES)

CONTROLLED_DISAGREE_CHANNELS: tuple[str, ...] = (
    "arterial_po2_mmHg",
    "umbilical_mL_per_s",
)
SCENARIO_BIAS_CHANNELS: frozenset[str] = frozenset({
    "arterial_po2_mmHg",
    "umbilical_mL_per_s",
    "arterial_pressure_mmHg",
    "venous_po2_mmHg",
})

# Strictly Ovis aries synthetic hemolysis loop context derived from T37's own
# synthetic parameters (V_loop = 25.0 mL, Hb = 4.0 g/dL, synthetic Hct = 30.0%).
# Never borrows Module 3A's Homo sapiens HbF profile (12.2 g/dL, 38.6%).
SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT: dict[str, object] = {
    "species": "Ovis aries",
    "scope": "synthetic_dimensional_closed_loop_ap_circuit",
    "loop_volume_mL": 25.0,
    "hemoglobin_g_per_dL": 4.0,
    "synthetic_ovine_reference_hct_pct": 30.0,
    "blood_viscosity_Pa_s": 0.0035,
    "conduit_inner_diameter_mm": 2.4,
    "conduit_length_mm": 300.0,
    "pump_priming_volume_mL": 6.0,
    "pump_ref_head_mmHg": 10.0,
    "pump_ref_shear_Pa": 45.0,
    "pump_shear_exponent": 1.6,
    "cross_species_borrowing": False,
    "clinical_setpoints": False,
}

_REFERENCE_CONDUIT = ap3a.ConduitSegment(
    name="synthetic_ovine_umbilical_conduit",
    inner_diameter_m=float(SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["conduit_inner_diameter_mm"]) * 1e-3,
    length_m=float(SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["conduit_length_mm"]) * 1e-3,
    parallel_count=1,
)

# Module 3C online EKF state bounds: matches Module 3B except delta_r_u is
# widened to [-2.0, 25.0] mmHg*s/mL so T39 overshoot_settle (+18.0) stays interior.
_ONLINE_EKF_STATE_BOUNDS: tuple[tuple[float, float], ...] = (
    (96.0, 200.0),
    (410.0, 650.0),
    (0.05, 30.0),
    (0.05, 80.0),
    (0.10, 120.0),
    (0.10, 250.0),
    (0.0, 0.80),
    (0.20, 1.50),
    (0.18, 0.78),
    (-2.0, 25.0),
)

_DEFAULT_THETA_PRIOR: tuple[float, float, float, float] = (0.08, 0.94, 1.0 / 3.0, 1.0)


@dataclass(frozen=True)
class ActuatorBounds:
    """Bounded dimensional actuator magnitude and slew-rate limits."""

    u_pump_min_mmHg: float = 0.0
    u_pump_max_mmHg: float = 25.0
    u_pump_slew_mmHg_per_s: float = 4.0
    u_gas_min_mmHg: float = -30.0
    u_gas_max_mmHg: float = 120.0
    u_gas_slew_mmHg_per_s: float = 20.0

    def __post_init__(self) -> None:
        p_lo = _validate_finite_float(self.u_pump_min_mmHg, "u_pump_min_mmHg", nonneg=True, max_abs=25.0)
        p_hi = _validate_finite_float(self.u_pump_max_mmHg, "u_pump_max_mmHg", nonneg=True, max_abs=25.0)
        if p_lo > p_hi:
            raise InputError(f"u_pump_min_mmHg ({p_lo}) must be <= u_pump_max_mmHg ({p_hi})")
        _validate_finite_float(self.u_pump_slew_mmHg_per_s, "u_pump_slew_mmHg_per_s", positive=True, max_abs=100.0)
        g_lo = _validate_finite_float(self.u_gas_min_mmHg, "u_gas_min_mmHg", max_abs=120.0)
        g_hi = _validate_finite_float(self.u_gas_max_mmHg, "u_gas_max_mmHg", max_abs=120.0)
        if g_lo < -30.0 or g_hi > 120.0 or g_lo > 0.0 or g_hi < 0.0:
            raise InputError(
                f"u_gas bounds [{g_lo}, {g_hi}] must lie within [-30.0, 120.0] and contain 0.0"
            )
        _validate_finite_float(self.u_gas_slew_mmHg_per_s, "u_gas_slew_mmHg_per_s", positive=True, max_abs=500.0)


def _clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


def _rate_and_magnitude_limit(
    target: float,
    prev: float,
    dt_s: float,
    lo: float,
    hi: float,
    slew_per_s: float,
) -> float:
    bounded = _clamp(target, lo, hi)
    max_delta = slew_per_s * dt_s
    return _clamp(bounded, prev - max_delta, prev + max_delta)


def _validate_theta4(theta: Sequence[float], label: str) -> tuple[float, float, float, float]:
    if isinstance(theta, (str, bytes)) or not isinstance(theta, Sequence) or len(theta) != 4:
        raise InputError(f"{label} must be a 4-element sequence (f_shunt, fouling_scale, r_cer_share, delta_r_u)")
    f_shunt = _validate_finite_float(theta[0], f"{label}[0] (f_shunt)", nonneg=True, max_abs=0.80)
    fouling = _validate_finite_float(theta[1], f"{label}[1] (fouling_scale)", positive=True, max_abs=1.50)
    if fouling < 0.20:
        raise InputError(f"{label}[1] (fouling_scale) must be in [0.20, 1.50], got {fouling}")
    r_cer = _validate_finite_float(theta[2], f"{label}[2] (r_cer_share)", positive=True, max_abs=0.80)
    if not (0.18 <= r_cer <= 0.78):
        raise InputError(f"{label}[2] (r_cer_share) must be in [0.18, 0.78], got {r_cer}")
    delta_ru = _validate_finite_float(theta[3], f"{label}[3] (delta_r_u)", max_abs=25.0)
    if delta_ru < -2.0 or delta_ru > 25.0:
        raise InputError(f"{label}[3] (delta_r_u) must be in [-2.0, 25.0], got {delta_ru}")
    return (f_shunt, fouling, r_cer, delta_ru)


def t39_continuous_knot_grid(t39_config: dict) -> tuple[float, ...]:
    """Return continuous knot-pinned T39 integration grid ``0..duration_s`` without Phase-2 reseed."""
    _, _, times, _ = adapter.t39_continuous_grid_and_schedule(t39_config, adapter.T39_WORLD_NAMES[0])
    return times


def t39_resistance_schedule(world: str, t39_config: dict) -> Callable[[float], float]:
    """Return right-continuous T39 umbilical resistance schedule ``R_u(t)`` for ``world``."""
    _, _, _, ru_fn = adapter.t39_continuous_grid_and_schedule(t39_config, world)
    return ru_fn  # type: ignore[return-value]


def compute_closed_loop_hemolysis_envelope(
    step_dt_s: Sequence[float],
    step_qu_mL_per_s: Sequence[float],
    step_u_pump_mmHg: Sequence[float],
) -> dict[str, object]:
    """Compute exact time-subdivision-invariant 3-law cumulative HI & ASTM F1841 NIH.

    For each step k of duration ``dt_k``, loop passes are ``N_k = dt_k * Q_u / V_loop``
    and per-pass component residence time is ``V_j / Q_u``, so loop-weighted shear
    exposure time is ``dt_exp = dt_k * (V_j / V_loop)``. Splitting any uniform step into
    substeps preserves ``cumulative_hemolysis_index`` to machine precision across uniform
    and irregular T39 knot grids. Uses strictly ``Ovis aries`` synthetic parameters.
    """
    n_steps = len(step_dt_s)
    if n_steps == 0 or len(step_qu_mL_per_s) != n_steps or len(step_u_pump_mmHg) != n_steps:
        raise InputError("step_dt_s, step_qu_mL_per_s, and step_u_pump_mmHg must be non-empty equal-length sequences")

    v_loop = float(SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["loop_volume_mL"])
    hb = float(SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["hemoglobin_g_per_dL"])
    hct = float(SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["synthetic_ovine_reference_hct_pct"])
    mu = float(SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["blood_viscosity_Pa_s"])
    v_pump = float(SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["pump_priming_volume_mL"])
    u_ref = float(SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["pump_ref_head_mmHg"])
    tau_pump_ref = float(SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["pump_ref_shear_Pa"])
    p_exp = float(SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["pump_shear_exponent"])

    exposures: list[tuple[float, float]] = []
    total_dt = 0.0
    weighted_qu = 0.0
    max_conduit_shear = 0.0
    max_pump_shear = 0.0

    for idx in range(n_steps):
        dt_k = _validate_finite_float(step_dt_s[idx], f"step_dt_s[{idx}]", positive=True, max_abs=1e5)
        qu_k = _validate_finite_float(step_qu_mL_per_s[idx], f"step_qu_mL_per_s[{idx}]", positive=True, max_abs=1e4)
        up_k = _validate_finite_float(step_u_pump_mmHg[idx], f"step_u_pump_mmHg[{idx}]", nonneg=True, max_abs=1e3)

        hyd = ap3a.segment_hydraulics(
            _REFERENCE_CONDUIT,
            qu_k * 60.0,
            viscosity_Pa_s=mu,
        )
        tau_cond = float(hyd["wall_shear_Pa"])
        v_cond = float(hyd["priming_volume_mL"])
        t_exp_cond = dt_k * (v_cond / v_loop)
        exposures.append((tau_cond, t_exp_cond))
        if tau_cond > max_conduit_shear:
            max_conduit_shear = tau_cond

        if up_k > 0.0:
            tau_pump = tau_pump_ref * ((up_k / u_ref) ** p_exp)
            t_exp_pump = dt_k * (v_pump / v_loop)
            exposures.append((tau_pump, t_exp_pump))
            if tau_pump > max_pump_shear:
                max_pump_shear = tau_pump

        total_dt += dt_k
        weighted_qu += qu_k * dt_k

    mean_qu_mL_min = (weighted_qu / total_dt) * 60.0
    duration_min = total_dt / 60.0
    plasma_frac = (100.0 - hct) / 100.0

    laws_out: dict[str, dict[str, object]] = {}
    for law_id, law in ap3a.HEMOLYSIS_LAWS.items():
        hi_raw = ap3a.cumulative_hemolysis_index(exposures, law)
        saturated = hi_raw > 1.0
        hi_clamped = 1.0 if saturated else hi_raw
        delta_pfhb_mg_dL = (hi_clamped * hb * 1000.0) / plasma_frac
        nih = ap3a.compute_astm_nih(
            delta_pfhb_mg_dL=delta_pfhb_mg_dL,
            circuit_volume_mL=v_loop,
            hematocrit_pct=hct,
            blood_flow_mL_min=mean_qu_mL_min,
            duration_min=duration_min,
        )["nih_g_per_100L"]
        laws_out[law_id] = {
            "hi": hi_clamped,
            "hi_unclamped": hi_raw,
            "saturated": saturated,
            "delta_pfhb_mg_dL": delta_pfhb_mg_dL,
            "nih_g_per_100L": float(nih),
        }

    return {
        "context": dict(SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT),
        "total_duration_s": total_dt,
        "mean_umbilical_flow_mL_min": mean_qu_mL_min,
        "max_conduit_shear_Pa": max_conduit_shear,
        "max_pump_shear_Pa": max_pump_shear,
        "laws": laws_out,
    }


def _nominal_reference_trajectory(
    base_params: dict,
    times: Sequence[float],
    *,
    substeps: int = 2,
) -> dict[str, list[float]]:
    """Compute time-varying zero-fault open-loop nominal reference trajectory."""
    init6 = list(adapter.t37_initial_state(base_params)[:6])
    nom_theta = (0.0, 1.0, 1.0 / 3.0, 0.0)
    chs = (
        "arterial_pressure_mmHg",
        "umbilical_mL_per_s",
        "arterial_po2_mmHg",
        "oxygenator_o2_mL_per_s",
        "cerebral_mL_per_s",
        "cerebral_do2_mL_per_s",
        "effective_exchange_umbilical_mL_per_s",
    )
    ref: dict[str, list[float]] = {c: [] for c in chs}
    state = list(init6)
    obs0 = adapter.ovine_actuated_observe(state, nom_theta, base_params, chs)
    for c, v in zip(chs, obs0):
        ref[c].append(v)
    for k in range(1, len(times)):
        dt = float(times[k]) - float(times[k - 1])
        state, _ = adapter.ovine_actuated_step(state, nom_theta, dt, base_params, substeps=substeps)
        obsk = adapter.ovine_actuated_observe(state, nom_theta, base_params, chs)
        for c, v in zip(chs, obsk):
            ref[c].append(v)
    return ref


def _max_safe_u_pump_from_state(
    aug_state: Sequence[float],
    base_params: dict,
    bounds: ActuatorBounds,
    *,
    safety_margin_ratio: float = 1.35,
    min_perfusion_diff_mmHg: float = 1.5,
) -> float:
    """Closed-form cerebral-steal pump ceiling derived from T37's two-compartment unloading slope."""
    hemo = base_params["hemodynamics"]
    va, vv, o2_a = float(aug_state[0]), float(aug_state[1]), float(aug_state[2])
    r_cer_share = _clamp(float(aug_state[8]), 0.18, 0.78)
    delta_ru = float(aug_state[9])
    r_s = adapter.effective_systemic_resistance(base_params["systemic_branches"])
    r_cer = r_s / r_cer_share
    r_u = max(0.5, float(hemo["umbilical_resistance_mmHg_s_per_mL"]) + delta_ru)
    r_c = float(hemo["cardiac_resistance_mmHg_s_per_mL"])

    art = hemo["arterial"]
    ven = hemo["venous"]
    ca = art["compliance_mL_per_mmHg"] * (
        1.0 + art["compliance_volume_growth"] * (va / art["reference_volume_mL"] - 1.0)
    )
    cv = ven["compliance_mL_per_mmHg"] * (
        1.0 + ven["compliance_volume_growth"] * (vv / ven["reference_volume_mL"] - 1.0)
    )
    if ca <= 0.0 or cv <= 0.0 or va <= 0.0:
        return bounds.u_pump_min_mmHg

    pa = (va - art["unstressed_volume_mL"]) / ca
    pv = (vv - ven["unstressed_volume_mL"]) / cv
    diff = pa - pv

    # Exact steady arterial unloading sensitivity: d(Pa - Pv)/d(P_dev) = -(1/R_u) / (1/R_s + 1/R_u + 1/R_c)
    inv_total = (1.0 / r_s) + (1.0 / r_u) + (1.0 / r_c)
    unloading_slope = (1.0 / r_u) / inv_total

    c_a_o2_mL_per_mL = max(1e-6, o2_a / va)
    vo2_cer = (
        float(base_params["systemic_branches"]["cerebral_o2_consumption_fraction"])
        * float(base_params["metabolism"]["fetal_o2_consumption_mL_per_s"])
    )
    min_q_cer = (safety_margin_ratio * vo2_cer) / c_a_o2_mL_per_mL
    min_diff = max(min_perfusion_diff_mmHg, min_q_cer * r_cer)

    # Also account for baseline device_pressure_mmHg already shifting steady diff
    p_cardiac = float(hemo["cardiac_pressure_mmHg"])
    p_dev_base = float(hemo["device_pressure_mmHg"])
    diff_eq_zero = (p_cardiac / r_c - p_dev_base / r_u) / inv_total
    avail_diff = min(diff, diff_eq_zero) - min_diff
    if avail_diff <= 0.0 or unloading_slope <= 0.0:
        return bounds.u_pump_min_mmHg
    max_pump = avail_diff / unloading_slope
    return _clamp(max_pump, bounds.u_pump_min_mmHg, bounds.u_pump_max_mmHg)


def _clamp_ekf_state(x: Sequence[float]) -> list[float]:
    return [
        _clamp(float(val), lo, hi)
        for val, (lo, hi) in zip(x, _ONLINE_EKF_STATE_BOUNDS)
    ]


def _forward_diff_jacobian_safe(
    fn: Callable[[list[float]], list[float]],
    x0: list[float],
    y0: list[float],
    bounds: Sequence[tuple[float, float]],
    *,
    eps_rel: float = 1e-5,
    eps_abs: float = 1e-6,
) -> tuple[list[list[float]], bool]:
    """Bounded one-sided finite-difference Jacobian with fail-safe domain handling."""
    n = len(x0)
    m = len(y0)
    jac = [[0.0] * n for _ in range(m)]
    had_fallback = False
    for j in range(n):
        lo, hi = bounds[j]
        step = max(eps_abs, eps_rel * max(1.0, abs(x0[j])))
        if x0[j] + step <= hi:
            cand = list(x0)
            cand[j] = x0[j] + step
            sign = 1.0
        else:
            cand = list(x0)
            cand[j] = max(lo, x0[j] - step)
            sign = -1.0
        actual_step = abs(cand[j] - x0[j])
        if actual_step <= 0.0:
            continue
        try:
            y1 = fn(cand)
        except InputError:
            # Try opposite side once before zeroing column with fallback flag
            opp_cand = list(x0)
            opp_cand[j] = _clamp(x0[j] - sign * step, lo, hi)
            opp_step = abs(opp_cand[j] - x0[j])
            if opp_step > 0.0:
                try:
                    y1 = fn(opp_cand)
                    sign = -sign
                    actual_step = opp_step
                except InputError:
                    had_fallback = True
                    continue
            else:
                had_fallback = True
                continue
        inv_h = sign / actual_step
        for i in range(m):
            jac[i][j] = (y1[i] - y0[i]) * inv_h
    return jac, had_fallback


class _OnlineOvineEKF:
    """Causal Joseph-form continuous-discrete EKF with T37 domain-fallback & jump-Q adaptation."""

    def __init__(
        self,
        base_params: dict,
        channels: Sequence[str],
        x0: Sequence[float],
    ) -> None:
        self.base_params = base_params
        self.channels = tuple(channels)
        self.x = _clamp_ekf_state(x0)
        self.p = cse3b.diag([
            1.0, 1.0, 0.01, 0.01, 0.04, 0.04,
            0.04,   # f_shunt
            0.04,   # fouling_scale
            0.0225, # r_cer_share
            6.0,    # delta_r_u
        ])
        self.q_base = cse3b.diag([
            1e-4, 1e-4, 1e-7, 1e-7, 1e-6, 1e-6,
            1e-5, 1e-5, 1e-5, 0.08,
        ])
        self.r_diag = [cse3b.OVINE_OBS_SIGMAS[c] ** 2 for c in self.channels]
        self.domain_fallback_count = 0
        self.jump_adapt_count = 0
        self.min_eig = cse3b.min_eigenvalue_symmetric(self.p)
        self.all_spd = self.min_eig > 0.0
        self.last_nis_per_dof = 0.0

    def _safe_predict_fn(
        self,
        x_vec: list[float],
        dt_s: float,
        u_gas: float,
        u_pump: float,
        substeps: int,
    ) -> tuple[list[float], float, bool]:
        """Try stepping at applied u_pump; attenuate u_pump internally if x_hat hits T37 domain."""
        pump_try = u_pump
        for attempt in range(5):
            try:
                nxt6, _ = adapter.ovine_actuated_step(
                    x_vec[:6],
                    x_vec[6:10],
                    dt_s,
                    self.base_params,
                    u_gas_mmHg=u_gas,
                    u_pump_mmHg=pump_try,
                    substeps=substeps,
                )
                return _clamp_ekf_state(nxt6 + list(x_vec[6:10])), pump_try, attempt > 0
            except InputError:
                if pump_try == 0.0:
                    break
                pump_try = 0.0 if attempt >= 3 else 0.5 * pump_try
        return list(x_vec), 0.0, True

    def _safe_observe(
        self,
        x_vec: list[float],
        channels: Sequence[str],
        u_gas: float,
        u_pump: float,
    ) -> tuple[list[float] | None, float, bool]:
        pump_try = u_pump
        for attempt in range(5):
            try:
                y = adapter.ovine_actuated_observe(
                    x_vec[:6],
                    x_vec[6:10],
                    self.base_params,
                    channels,
                    u_gas_mmHg=u_gas,
                    u_pump_mmHg=pump_try,
                )
                return y, pump_try, attempt > 0
            except InputError:
                if pump_try == 0.0:
                    break
                pump_try = 0.0 if attempt >= 3 else 0.5 * pump_try
        return None, 0.0, True

    def predict(
        self,
        dt_s: float,
        *,
        u_gas_mmHg: float,
        u_pump_mmHg: float,
        substeps: int = 2,
        inflate_jump_q: bool = False,
    ) -> None:
        x_pred, pump_used, fell_back = self._safe_predict_fn(
            self.x, dt_s, u_gas_mmHg, u_pump_mmHg, substeps
        )
        if fell_back:
            self.domain_fallback_count += 1

        if fell_back and x_pred == self.x:
            # Extreme fallback: identity transition + inflated process covariance
            f_mat = cse3b.eye(10)
            q_scale = 5.0
        else:
            def _f_jac(xv: list[float]) -> list[float]:
                n6, _ = adapter.ovine_actuated_step(
                    xv[:6],
                    xv[6:10],
                    dt_s,
                    self.base_params,
                    u_gas_mmHg=u_gas_mmHg,
                    u_pump_mmHg=pump_used,
                    substeps=1,
                )
                return n6 + list(xv[6:10])

            try:
                y0 = _f_jac(self.x)
                f_mat, jac_fb = _forward_diff_jacobian_safe(_f_jac, self.x, y0, _ONLINE_EKF_STATE_BOUNDS)
                if jac_fb:
                    self.domain_fallback_count += 1
            except InputError:
                self.domain_fallback_count += 1
                f_mat = cse3b.eye(10)
            q_scale = 2.0 if fell_back else 1.0

        q_mat = [[self.q_base[i][j] * q_scale * max(0.2, dt_s / 2.5) for j in range(10)] for i in range(10)]
        if inflate_jump_q:
            q_mat[9][9] = max(q_mat[9][9], 16.0)
            q_mat[0][0] = max(q_mat[0][0], 0.25)
            q_mat[1][1] = max(q_mat[1][1], 0.25)
            self.jump_adapt_count += 1

        fp = cse3b.mat_mul(f_mat, self.p)
        p_pred = cse3b.mat_add(cse3b.mat_mul(fp, cse3b.mat_t(f_mat)), q_mat)
        self.p = cse3b.symmetrize(p_pred)
        self.x = x_pred
        self._record_spd()

    def update(
        self,
        y_obs: Mapping[str, float],
        *,
        u_gas_mmHg: float,
        u_pump_mmHg: float,
        active_channels: Sequence[str] | None = None,
        allow_jump_adapt: bool = False,
        sensors_agree: bool = True,
    ) -> float:
        chs = tuple(self.channels if active_channels is None else active_channels)
        if not chs:
            self.last_nis_per_dof = 0.0
            return 0.0
        y_pred, pump_used, fell_back = self._safe_observe(self.x, chs, u_gas_mmHg, u_pump_mmHg)
        if fell_back:
            self.domain_fallback_count += 1
        if y_pred is None:
            self.last_nis_per_dof = 0.0
            return 0.0

        def _h_fn(xv: list[float]) -> list[float]:
            return adapter.ovine_actuated_observe(
                xv[:6],
                xv[6:10],
                self.base_params,
                chs,
                u_gas_mmHg=u_gas_mmHg,
                u_pump_mmHg=pump_used,
            )

        h_mat, jac_fb = _forward_diff_jacobian_safe(_h_fn, self.x, y_pred, _ONLINE_EKF_STATE_BOUNDS)
        if jac_fb:
            self.domain_fallback_count += 1

        m = len(chs)
        r_mat = cse3b.diag([cse3b.OVINE_OBS_SIGMAS[c] ** 2 for c in chs])
        innov = [float(y_obs[c]) - y_pred[i] for i, c in enumerate(chs)]

        hp = cse3b.mat_mul(h_mat, self.p)
        s_mat = cse3b.symmetrize(cse3b.mat_add(cse3b.mat_mul(hp, cse3b.mat_t(h_mat)), r_mat))
        nis = cse3b.quadratic_form_inv(s_mat, innov)
        nis_per_dof = nis / float(m)

        # Physical-jump Q inflation when sensors agree and innovation spikes (e.g. T39 R_u step)
        if allow_jump_adapt and sensors_agree and nis_per_dof > 6.0:
            self.p[9][9] = max(self.p[9][9], 25.0)
            self.p[0][0] = max(self.p[0][0], 0.5)
            self.p[1][1] = max(self.p[1][1], 0.5)
            self.jump_adapt_count += 1
            hp = cse3b.mat_mul(h_mat, self.p)
            s_mat = cse3b.symmetrize(cse3b.mat_add(cse3b.mat_mul(hp, cse3b.mat_t(h_mat)), r_mat))

        # Solve K = P H^T S^-1 via columnwise SPD linear solves
        p_ht = cse3b.mat_mul(self.p, cse3b.mat_t(h_mat))
        s_inv_cols = []
        for i in range(m):
            e_i = [1.0 if j == i else 0.0 for j in range(m)]
            try:
                col = cse3b.solve_spd_linear(s_mat, e_i)
            except InputError:
                s_jit = cse3b.mat_add(s_mat, cse3b.diag([1e-6] * m))
                col = cse3b.solve_spd_linear(s_jit, e_i)
            s_inv_cols.append(col)
        # s_inv is symmetric -> rows = s_inv_cols
        k_gain = cse3b.mat_mul(p_ht, s_inv_cols)
        dx = cse3b.mat_vec(k_gain, innov)
        self.x = _clamp_ekf_state([xi + dxi for xi, dxi in zip(self.x, dx)])

        # Joseph-form covariance update guarantees symmetry & positive-definiteness
        i_kh = cse3b.mat_sub(cse3b.eye(10), cse3b.mat_mul(k_gain, h_mat))
        p_joseph = cse3b.mat_add(
            cse3b.mat_mul(cse3b.mat_mul(i_kh, self.p), cse3b.mat_t(i_kh)),
            cse3b.mat_mul(cse3b.mat_mul(k_gain, r_mat), cse3b.mat_t(k_gain)),
        )
        self.p = cse3b.symmetrize(p_joseph)
        self._record_spd()
        self.last_nis_per_dof = nis_per_dof
        return nis_per_dof

    def _record_spd(self) -> None:
        eig = cse3b.min_eigenvalue_symmetric(self.p)
        if eig <= 0.0:
            jitter = abs(eig) + 1e-9
            self.p = cse3b.mat_add(self.p, cse3b.diag([jitter] * 10))
            eig = cse3b.min_eigenvalue_symmetric(self.p)
        if eig < self.min_eig:
            self.min_eig = eig
        if eig <= 0.0:
            self.all_spd = False


def _supervisory_command_from_state(
    aug_state: Sequence[float],
    base_params: dict,
    ref_step: Mapping[str, float],
    bounds: ActuatorBounds,
) -> tuple[float, float]:
    """Compute fault-aware supervisory (u_gas_cmd, u_pump_cmd) from estimated/reference state."""
    f_shunt = _clamp(float(aug_state[6]), 0.0, 0.80)
    fouling = _clamp(float(aug_state[7]), 0.20, 1.50)
    r_cer_share = _clamp(float(aug_state[8]), 0.18, 0.78)
    delta_ru = float(aug_state[9])

    # Evaluate instantaneous predicted outputs at zero control to gauge deficit cleanly
    try:
        obs_zero = adapter.ovine_actuated_observe(
            aug_state[:6],
            aug_state[6:10],
            base_params,
            ("umbilical_mL_per_s", "oxygenator_o2_mL_per_s", "arterial_pressure_mmHg"),
            u_gas_mmHg=0.0,
            u_pump_mmHg=0.0,
        )
        o2_xfer_zero = obs_zero[1]
    except InputError:
        o2_xfer_zero = ref_step["oxygenator_o2_mL_per_s"]

    # 1. Pump-assist allocation: resist resistance rises (delta_r_u > 0), attenuate when
    #    cerebral branch share is reduced (steal risk) or shunt/fouling dominate (hemolysis waste).
    cer_protect = _clamp((r_cer_share - 0.18) / (1.0 / 3.0 - 0.18), 0.15, 1.0)
    shunt_atten = max(0.25, 1.0 - 1.1 * f_shunt)
    foul_atten = _clamp(fouling, 0.40, 1.0)
    u_pump_raw = 0.65 * max(0.0, delta_ru) * cer_protect * shunt_atten * foul_atten
    safe_ceil = _max_safe_u_pump_from_state(aug_state, base_params, bounds)
    u_pump_cmd = _clamp(u_pump_raw, bounds.u_pump_min_mmHg, min(bounds.u_pump_max_mmHg, safe_ceil))

    # 2. Sweep-gas drive: boost device PO2 when oxygenator transfer lags nominal reference,
    #    respecting fouling-scaled saturation (anti-windup ceiling).
    o2_deficit = max(0.0, ref_step["oxygenator_o2_mL_per_s"] - o2_xfer_zero)
    # Also boost gas moderately when shunt or fouling depresses arterial delivery
    fault_gas_boost = 35.0 * f_shunt + 40.0 * max(0.0, 1.0 - fouling)
    gas_cap = min(bounds.u_gas_max_mmHg, 100.0 * max(0.45, fouling))
    u_gas_cmd = _clamp(12000.0 * o2_deficit + fault_gas_boost, bounds.u_gas_min_mmHg, gas_cap)
    return u_gas_cmd, u_pump_cmd


def simulate_closed_loop_ap(
    base_params: dict,
    *,
    times: Sequence[float],
    theta_true: Sequence[float],
    policy: str,
    sensor_regime: str = "full_combined",
    r_u_schedule: Callable[[float], float] | None = None,
    nominal_ref: Mapping[str, Sequence[float]] | None = None,
    actuator_bounds: ActuatorBounds | None = None,
    direct_u_pump_target_mmHg: float | None = None,
    theta_prior: Sequence[float] | None = None,
    noise_seed: int | None = None,
    ar1_rho: float = 0.0,
    sensor_bias: Mapping[str, float] | None = None,
    bias_onset_s: float = 10.0,
    confirm_samples: int = 3,
    disagree_thresholds: Mapping[str, float] | None = None,
    substeps: int = 2,
) -> dict[str, object]:
    """Run one causal closed-loop AP simulation with T37 collapse capture & Module 3A hemolysis."""
    if policy not in ALL_SUPPORTED_POLICIES:
        raise InputError(f"Unknown policy: {policy!r}")
    if sensor_regime not in adapter.SENSOR_REGIME_CHANNELS:
        raise InputError(f"Unknown sensor_regime: {sensor_regime!r}")
    if len(times) < 2:
        raise InputError("times must contain at least 2 timestamps")
    t_list = [_validate_finite_float(t, f"times[{i}]", nonneg=True, max_abs=1e5) for i, t in enumerate(times)]
    for i in range(1, len(t_list)):
        if t_list[i] <= t_list[i - 1]:
            raise InputError(f"times must be strictly increasing (index {i}: {t_list[i]} <= {t_list[i - 1]})")

    theta_valid = _validate_theta4(theta_true, "theta_true")
    prior_valid = _validate_theta4(_DEFAULT_THETA_PRIOR if theta_prior is None else theta_prior, "theta_prior")
    bounds = ActuatorBounds() if actuator_bounds is None else actuator_bounds
    if not isinstance(bounds, ActuatorBounds):
        raise InputError("actuator_bounds must be an ActuatorBounds instance")
    rho = _validate_finite_float(ar1_rho, "ar1_rho", nonneg=True, max_abs=0.999)
    if rho >= 1.0:
        raise InputError(f"ar1_rho must lie in [0.0, 1.0), got {rho}")
    if isinstance(confirm_samples, bool) or not isinstance(confirm_samples, int) or not (1 <= confirm_samples <= 10):
        raise InputError(f"confirm_samples must be an integer in [1, 10], got {confirm_samples!r}")
    bias_onset = _validate_finite_float(bias_onset_s, "bias_onset_s", nonneg=True, max_abs=1e5)
    if direct_u_pump_target_mmHg is not None:
        direct_pump = _validate_finite_float(
            direct_u_pump_target_mmHg, "direct_u_pump_target_mmHg", nonneg=True, max_abs=bounds.u_pump_max_mmHg
        )
    else:
        direct_pump = None

    bias_map: dict[str, float] = {}
    if sensor_bias is not None:
        if not isinstance(sensor_bias, Mapping):
            raise InputError("sensor_bias must be a mapping")
        for ch, val in sensor_bias.items():
            if ch not in SCENARIO_BIAS_CHANNELS:
                raise InputError(f"Unsupported sensor_bias channel: {ch!r}")
            bias_map[ch] = _validate_finite_float(val, f"sensor_bias[{ch!r}]", max_abs=100.0)

    if disagree_thresholds is None:
        thresh_map = {
            ch: 3.0 * math.sqrt(2.0) * cse3b.OVINE_OBS_SIGMAS[ch]
            for ch in CONTROLLED_DISAGREE_CHANNELS
        }
    else:
        thresh_map = {}
        for ch in CONTROLLED_DISAGREE_CHANNELS:
            if ch not in disagree_thresholds:
                raise InputError(f"disagree_thresholds missing required channel {ch!r}")
            thresh_map[ch] = _validate_finite_float(
                disagree_thresholds[ch], f"disagree_thresholds[{ch!r}]", positive=True, max_abs=1e4
            )

    ref_traj = (
        _nominal_reference_trajectory(base_params, t_list, substeps=substeps)
        if nominal_ref is None
        else {k: [float(v) for v in vals] for k, vals in nominal_ref.items()}
    )

    rng_prim = random.Random(noise_seed) if noise_seed is not None else None
    rng_sec = random.Random(noise_seed + 100_003) if noise_seed is not None else None
    ar1_scale = math.sqrt(max(0.0, 1.0 - rho * rho))
    eps_prim: dict[str, float] = {c: 0.0 for c in adapter.ALL_OVINE_OBS_CHANNELS}
    eps_sec: dict[str, float] = {c: 0.0 for c in CONTROLLED_DISAGREE_CHANNELS}

    def _draw_measurements(
        clean_all: Mapping[str, float],
        time_s: float,
        step_idx: int,
    ) -> tuple[dict[str, float], dict[str, float]]:
        y_prim: dict[str, float] = {}
        y_sec: dict[str, float] = {}
        for c in adapter.ALL_OVINE_OBS_CHANNELS:
            if rng_prim is None:
                noise_p = 0.0
            else:
                sig = cse3b.OVINE_OBS_SIGMAS[c]
                if step_idx == 0 or rho == 0.0 or c not in CONTROLLED_DISAGREE_CHANNELS:
                    eps_prim[c] = rng_prim.gauss(0.0, sig)
                else:
                    eps_prim[c] = rho * eps_prim[c] + ar1_scale * rng_prim.gauss(0.0, sig)
                noise_p = eps_prim[c]
            bias_val = bias_map.get(c, 0.0) if time_s >= bias_onset - 1e-12 else 0.0
            y_prim[c] = clean_all[c] + noise_p + bias_val
        for c in CONTROLLED_DISAGREE_CHANNELS:
            if rng_sec is None:
                noise_s = 0.0
            else:
                sig = cse3b.OVINE_OBS_SIGMAS[c]
                if step_idx == 0 or rho == 0.0:
                    eps_sec[c] = rng_sec.gauss(0.0, sig)
                else:
                    eps_sec[c] = rho * eps_sec[c] + ar1_scale * rng_sec.gauss(0.0, sig)
                noise_s = eps_sec[c]
            y_sec[c] = clean_all[c] + noise_s
        return y_prim, y_sec

    phys = list(adapter.t37_initial_state(base_params)[:6])
    base_ru = float(base_params["hemodynamics"]["umbilical_resistance_mmHg_s_per_mL"])
    obs_channels = adapter.SENSOR_REGIME_CHANNELS[sensor_regime]

    use_ekf = policy in ("observer_coupled_supervisory", "failover_guarded_supervisory")
    ekf: _OnlineOvineEKF | None = None
    if use_ekf:
        x0_ekf = [
            phys[0] + (0.2 if noise_seed is not None else 0.0),
            phys[1] - (0.2 if noise_seed is not None else 0.0),
            phys[2],
            phys[3],
            phys[4],
            phys[5],
            prior_valid[0],
            prior_valid[1],
            prior_valid[2],
            prior_valid[3],
        ]
        ekf = _OnlineOvineEKF(base_params, obs_channels, x0_ekf)

    u_gas = 0.0
    u_pump = 0.0
    int_q = 0.0
    int_po2 = 0.0
    disagree_streak = 0
    failover_active = False
    detection_time_s: float | None = None
    max_nis_per_dof = 0.0
    max_slew_violation = 0.0

    # Time-series tracking accumulators
    pa_series: list[float] = []
    pv_series: list[float] = []
    qu_series: list[float] = []
    qu_eff_series: list[float] = []
    cer_flow_series: list[float] = []
    cer_do2_series: list[float] = []
    po2_series: list[float] = []
    o2_xfer_series: list[float] = []
    u_pump_series: list[float] = []
    u_gas_series: list[float] = []
    step_dt_list: list[float] = []
    step_qu_list: list[float] = []
    step_upump_list: list[float] = []
    latent_sq_errs: list[float] = []
    max_conservation_res = 0.0
    cumulative_cer_do2_mL = 0.0

    collapsed = False
    collapse_time_s: float | None = None
    collapse_reason: str | None = None

    for k, t_k in enumerate(t_list):
        ru_now = r_u_schedule(t_k) if r_u_schedule is not None else (base_ru + theta_valid[3])
        latent_now = (theta_valid[0], theta_valid[1], theta_valid[2], ru_now - base_ru)
        try:
            vals = adapter.ovine_actuated_observe(
                phys,
                latent_now,
                base_params,
                adapter.ALL_OVINE_OBS_CHANNELS,
                u_gas_mmHg=u_gas,
                u_pump_mmHg=u_pump,
                r_u_override_mmHg_s_per_mL=ru_now,
            )
        except InputError as exc:
            collapsed = True
            collapse_time_s = t_k
            collapse_reason = str(exc)
            break

        clean_all = dict(zip(adapter.ALL_OVINE_OBS_CHANNELS, vals))
        pa_series.append(clean_all["arterial_pressure_mmHg"])
        pv_series.append(clean_all["venous_pressure_mmHg"])
        qu_series.append(clean_all["umbilical_mL_per_s"])
        qu_eff_series.append(clean_all["effective_exchange_umbilical_mL_per_s"])
        cer_flow_series.append(clean_all["cerebral_mL_per_s"])
        cer_do2_series.append(clean_all["cerebral_do2_mL_per_s"])
        po2_series.append(clean_all["arterial_po2_mmHg"])
        o2_xfer_series.append(clean_all["oxygenator_o2_mL_per_s"])
        u_pump_series.append(u_pump)
        u_gas_series.append(u_gas)

        y_prim, y_sec = _draw_measurements(clean_all, t_k, k)

        # Redundant-sensor disagreement monitor (Policy 4)
        disagrees_now = any(
            abs(y_prim[ch] - y_sec[ch]) > thresh_map[ch]
            for ch in CONTROLLED_DISAGREE_CHANNELS
        )
        if policy == "failover_guarded_supervisory":
            disagree_streak = disagree_streak + 1 if disagrees_now else 0
            if not failover_active and disagree_streak >= confirm_samples:
                failover_active = True
                detection_time_s = t_k

        # EKF measurement update
        if ekf is not None:
            if failover_active:
                active_chs = tuple(c for c in obs_channels if c not in CONTROLLED_DISAGREE_CHANNELS)
            else:
                active_chs = obs_channels
            nis_dof = ekf.update(
                y_prim,
                u_gas_mmHg=u_gas,
                u_pump_mmHg=u_pump,
                active_channels=active_chs,
                allow_jump_adapt=(policy == "failover_guarded_supervisory"),
                sensors_agree=(not disagrees_now and not failover_active),
            )
            if nis_dof > max_nis_per_dof:
                max_nis_per_dof = nis_dof
            # Normalized latent-parameter squared error (scales matching Module 3B)
            norm_scales = (0.20, 0.20, 0.15, 2.0)
            latent_sq_errs.append(
                sum(((ekf.x[6 + j] - latent_now[j]) / norm_scales[j]) ** 2 for j in range(4)) / 4.0
            )

        if k == len(t_list) - 1:
            break

        dt_next = t_list[k + 1] - t_k
        ref_step = {
            key: float(ref_traj[key][min(k, len(ref_traj[key]) - 1)])
            for key in (
                "arterial_pressure_mmHg",
                "umbilical_mL_per_s",
                "arterial_po2_mmHg",
                "oxygenator_o2_mL_per_s",
                "cerebral_mL_per_s",
                "cerebral_do2_mL_per_s",
            )
        }

        # Compute next step control commands
        prev_u_pump = u_pump
        prev_u_gas = u_gas
        if direct_pump is not None:
            u_pump_cmd = direct_pump
            u_gas_cmd = 0.0
        elif policy == "open_loop_baseline":
            u_pump_cmd = 0.0
            u_gas_cmd = 0.0
        elif policy == "reactive_bulk_pi":
            e_q = ref_step["umbilical_mL_per_s"] - y_prim["umbilical_mL_per_s"]
            e_po2 = ref_step["arterial_po2_mmHg"] - y_prim["arterial_po2_mmHg"]
            int_q = _clamp(int_q + e_q * dt_next, -15.0, 25.0)
            int_po2 = _clamp(int_po2 + e_po2 * dt_next, -60.0, 120.0)
            u_pump_cmd = 14.0 * e_q + 2.2 * int_q
            u_gas_cmd = 4.0 * e_po2 + 0.6 * int_po2
        elif policy == DIAGNOSTIC_ORACLE_POLICY:
            u_gas_cmd, u_pump_cmd = _supervisory_command_from_state(
                list(phys) + list(latent_now), base_params, ref_step, bounds
            )
        elif policy == "observer_coupled_supervisory":
            assert ekf is not None
            u_gas_cmd, u_pump_cmd = _supervisory_command_from_state(
                ekf.x, base_params, ref_step, bounds
            )
        else:  # failover_guarded_supervisory
            assert ekf is not None
            if failover_active:
                # Rate-limited freeze-and-derate fallback: ramp pump safely to 0, hold conservative gas
                u_pump_cmd = bounds.u_pump_min_mmHg
                u_gas_cmd = _clamp(min(prev_u_gas, 25.0), bounds.u_gas_min_mmHg, bounds.u_gas_max_mmHg)
            else:
                u_gas_cmd, u_pump_cmd = _supervisory_command_from_state(
                    ekf.x, base_params, ref_step, bounds
                )

        u_pump = _rate_and_magnitude_limit(
            u_pump_cmd, prev_u_pump, dt_next,
            bounds.u_pump_min_mmHg, bounds.u_pump_max_mmHg, bounds.u_pump_slew_mmHg_per_s,
        )
        u_gas = _rate_and_magnitude_limit(
            u_gas_cmd, prev_u_gas, dt_next,
            bounds.u_gas_min_mmHg, bounds.u_gas_max_mmHg, bounds.u_gas_slew_mmHg_per_s,
        )
        pump_slew_excess = max(0.0, abs(u_pump - prev_u_pump) - bounds.u_pump_slew_mmHg_per_s * dt_next)
        gas_slew_excess = max(0.0, abs(u_gas - prev_u_gas) - bounds.u_gas_slew_mmHg_per_s * dt_next)
        max_slew_violation = max(max_slew_violation, pump_slew_excess, gas_slew_excess)

        # Advance physical T37 plant under piecewise-constant step controls & right-continuous R_u(t_k)
        try:
            phys_next, step_res = adapter.ovine_actuated_step(
                phys,
                latent_now,
                dt_next,
                base_params,
                u_gas_mmHg=u_gas,
                u_pump_mmHg=u_pump,
                r_u_override_mmHg_s_per_mL=ru_now,
                substeps=substeps,
            )
            # Verify end-of-step state is inside T37 domain before accepting
            next_ru = r_u_schedule(t_list[k + 1]) if r_u_schedule is not None else ru_now
            next_latent = (theta_valid[0], theta_valid[1], theta_valid[2], next_ru - base_ru)
            end_obs = adapter.ovine_actuated_observe(
                phys_next,
                next_latent,
                base_params,
                ("cerebral_do2_mL_per_s", "umbilical_mL_per_s"),
                u_gas_mmHg=u_gas,
                u_pump_mmHg=u_pump,
                r_u_override_mmHg_s_per_mL=next_ru,
            )
        except InputError as exc:
            collapsed = True
            collapse_time_s = t_list[k + 1]
            collapse_reason = str(exc)
            break

        max_step_res = max(abs(v) for v in step_res.values())
        if max_step_res > max_conservation_res:
            max_conservation_res = max_step_res

        # Midpoint trapezoidal accumulation of cerebral DO2 & step hemolysis inputs
        cumulative_cer_do2_mL += 0.5 * (clean_all["cerebral_do2_mL_per_s"] + end_obs[0]) * dt_next
        step_dt_list.append(dt_next)
        step_qu_list.append(max(1e-6, 0.5 * (clean_all["umbilical_mL_per_s"] + end_obs[1])))
        step_upump_list.append(u_pump)

        phys = phys_next

        if ekf is not None:
            ekf.predict(
                dt_next,
                u_gas_mmHg=u_gas,
                u_pump_mmHg=u_pump,
                substeps=substeps,
            )

    # Hemolysis envelope over all completed steps (fallback single tiny zero-pump step if step 0 collapsed)
    if step_dt_list:
        hemolysis = compute_closed_loop_hemolysis_envelope(step_dt_list, step_qu_list, step_upump_list)
    else:
        dt_fb = t_list[1] - t_list[0]
        qu_fb = qu_series[0] if qu_series else 0.5
        hemolysis = compute_closed_loop_hemolysis_envelope([dt_fb], [max(1e-6, qu_fb)], [0.0])

    n_obs = len(pa_series)
    def _rmse(actual: list[float], ref_key: str) -> float:
        if not actual:
            return 0.0
        ref_vals = ref_traj[ref_key]
        return math.sqrt(
            sum((actual[i] - float(ref_vals[min(i, len(ref_vals) - 1)])) ** 2 for i in range(len(actual)))
            / float(len(actual))
        )

    cer_do2_rmse = _rmse(cer_do2_series, "cerebral_do2_mL_per_s")
    qu_rmse = _rmse(qu_series, "umbilical_mL_per_s")
    po2_rmse = _rmse(po2_series, "arterial_po2_mmHg")
    o2_xfer_rmse = _rmse(o2_xfer_series, "oxygenator_o2_mL_per_s")
    mean_diff_mmHg = (
        sum(pa - pv for pa, pv in zip(pa_series, pv_series)) / float(n_obs) if n_obs else 0.0
    )
    min_diff_mmHg = min((pa - pv for pa, pv in zip(pa_series, pv_series)), default=0.0)
    hi_g = float(hemolysis["laws"]["giersiepen_1990"]["hi"])

    # Transparent composite closed-loop cost: normalizes cerebral DO2 deficit, flow tracking,
    # arterial pressure excess, and hemolysis burden (collapse incurs explicit finite ceiling penalty).
    pa_excess = max(0.0, (max(pa_series) if pa_series else 0.0) - max(ref_traj["arterial_pressure_mmHg"]))
    cer_do2_deficit = max(
        0.0,
        (min(ref_traj["cerebral_do2_mL_per_s"]) - min(cer_do2_series)) if cer_do2_series else 0.0,
    )
    composite_cost = (
        (cer_do2_rmse / 0.002)
        + (cer_do2_deficit / 0.001)
        + 0.5 * (qu_rmse / 0.25)
        + 0.25 * (pa_excess / 1.0)
        + (hi_g / 1e-4)
        + (100.0 if collapsed else 0.0)
    )

    return {
        "policy": policy,
        "sensor_regime": sensor_regime,
        "diagnostic_only": policy == DIAGNOSTIC_ORACLE_POLICY,
        "steps_completed": len(step_dt_list),
        "total_steps": len(t_list) - 1,
        "collapsed": collapsed,
        "survived_horizon": not collapsed,
        "collapse_time_s": collapse_time_s,
        "collapse_reason": collapse_reason,
        "final_physical_state": list(phys),
        "peak_arterial_pressure_mmHg": max(pa_series) if pa_series else 0.0,
        "mean_arterial_venous_diff_mmHg": mean_diff_mmHg,
        "min_arterial_venous_diff_mmHg": min_diff_mmHg,
        "mean_umbilical_flow_mL_per_s": (sum(qu_series) / float(n_obs)) if n_obs else 0.0,
        "min_effective_exchange_mL_per_s": min(qu_eff_series) if qu_eff_series else 0.0,
        "min_cerebral_flow_mL_per_s": min(cer_flow_series) if cer_flow_series else 0.0,
        "min_cerebral_do2_mL_per_s": min(cer_do2_series) if cer_do2_series else 0.0,
        "cumulative_cerebral_do2_mL": cumulative_cer_do2_mL,
        "cerebral_do2_rmse_mL_per_s": cer_do2_rmse,
        "umbilical_flow_rmse_mL_per_s": qu_rmse,
        "arterial_po2_rmse_mmHg": po2_rmse,
        "oxygenator_o2_rmse_mL_per_s": o2_xfer_rmse,
        "peak_u_pump_mmHg": max(u_pump_series) if u_pump_series else 0.0,
        "mean_u_pump_mmHg": (sum(u_pump_series) / float(n_obs)) if n_obs else 0.0,
        "peak_u_gas_mmHg": max(u_gas_series) if u_gas_series else 0.0,
        "max_slew_violation": max_slew_violation,
        "max_conservation_residual_mL": max_conservation_res,
        "hemolysis": hemolysis,
        "composite_closed_loop_cost": composite_cost,
        "failover_tripped": failover_active,
        "detection_time_s": detection_time_s,
        "detection_delay_s": (
            (detection_time_s - bias_onset)
            if (failover_active and detection_time_s is not None and bias_map and detection_time_s >= bias_onset - 1e-12)
            else None
        ),
        "max_nis_per_dof": max_nis_per_dof,
        "ekf_latent_norm_rmse": (
            math.sqrt(sum(latent_sq_errs) / float(len(latent_sq_errs))) if latent_sq_errs else None
        ),
        "ekf_final_latent_estimate": list(ekf.x[6:10]) if ekf is not None else None,
        "ekf_domain_fallback_count": ekf.domain_fallback_count if ekf is not None else 0,
        "ekf_jump_adapt_count": ekf.jump_adapt_count if ekf is not None else 0,
        "ekf_all_spd": ekf.all_spd if ekf is not None else True,
        "ekf_min_eig": ekf.min_eig if ekf is not None else None,
    }
