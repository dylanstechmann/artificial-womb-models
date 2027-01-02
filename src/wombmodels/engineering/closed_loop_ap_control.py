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
        self._min_eig_checked: float | None = None
        self.all_spd = True
        self.last_nis_per_dof = 0.0
        self._record_spd()

    @property
    def min_eig(self) -> float:
        if self._min_eig_checked is None:
            self._min_eig_checked = cse3b.min_eigenvalue_symmetric(self.p)
        return self._min_eig_checked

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
                nxt6 = adapter.fast_t37_actuated_step(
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
                _, y = adapter.fast_t37_actuated_rhs_and_observe(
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
        substeps: int = 1,
        inflate_jump_q: bool = False,
    ) -> None:
        # Nonlinear mean propagation uses fast analytic-inversion RK4; covariance linearization
        # uses single-pass continuous RHS Jacobian A with 2nd-order exp(dt*A) approximation.
        x_pred, pump_used, fell_back = self._safe_predict_fn(
            self.x, dt_s, u_gas_mmHg, u_pump_mmHg, 1
        )
        if fell_back:
            self.domain_fallback_count += 1

        if fell_back and x_pred == self.x:
            f_mat = cse3b.eye(10)
            q_scale = 5.0
        else:
            def _rhs6(xv: list[float]) -> list[float]:
                d6, _ = adapter.fast_t37_actuated_rhs_and_observe(
                    xv[:6],
                    xv[6:10],
                    self.base_params,
                    (),
                    u_gas_mmHg=u_gas_mmHg,
                    u_pump_mmHg=pump_used,
                )
                return d6

            try:
                d0 = _rhs6(self.x)
                # Note: r_cer_share (col 8) has identically zero effect on 6 physical RHS derivatives
                a6_10, jac_fb = _forward_diff_jacobian_safe(_rhs6, self.x, d0, _ONLINE_EKF_STATE_BOUNDS)
                if jac_fb:
                    self.domain_fallback_count += 1
                a_full = a6_10 + [[0.0] * 10 for _ in range(4)]
                a2 = cse3b.mat_mul(a_full, a_full)
                half_dt2 = 0.5 * dt_s * dt_s
                f_mat = [
                    [
                        (1.0 if i == j else 0.0) + dt_s * a_full[i][j] + half_dt2 * a2[i][j]
                        for j in range(10)
                    ]
                    for i in range(10)
                ]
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
            _, y = adapter.fast_t37_actuated_rhs_and_observe(
                xv[:6],
                xv[6:10],
                self.base_params,
                chs,
                u_gas_mmHg=u_gas_mmHg,
                u_pump_mmHg=pump_used,
            )
            return y

        h_mat, jac_fb = _forward_diff_jacobian_safe(_h_fn, self.x, y_pred, _ONLINE_EKF_STATE_BOUNDS)
        if jac_fb:
            self.domain_fallback_count += 1

        m = len(chs)
        r_mat = cse3b.diag([cse3b.OVINE_OBS_SIGMAS[c] ** 2 for c in chs])
        innov = [float(y_obs[c]) - y_pred[i] for i, c in enumerate(chs)]

        hp = cse3b.mat_mul(h_mat, self.p)
        s_mat = cse3b.symmetrize(cse3b.mat_add(cse3b.mat_mul(hp, cse3b.mat_t(h_mat)), r_mat))
        try:
            s_chol = cse3b._cholesky_spd_sym(s_mat)
        except InputError:
            s_chol = cse3b._cholesky_spd_sym(cse3b.mat_add(s_mat, cse3b.diag([1e-6] * m)))
        s_inv_innov = cse3b._solve_from_cholesky(s_chol, innov)
        nis = math.fsum(a * b for a, b in zip(innov, s_inv_innov))
        nis_per_dof = nis / float(m)

        # Physical-jump Q inflation when sensors agree and innovation spikes (e.g. T39 R_u step)
        if allow_jump_adapt and sensors_agree and nis_per_dof > 6.0:
            self.p[9][9] = max(self.p[9][9], 25.0)
            self.p[0][0] = max(self.p[0][0], 0.5)
            self.p[1][1] = max(self.p[1][1], 0.5)
            self.jump_adapt_count += 1
            hp = cse3b.mat_mul(h_mat, self.p)
            s_mat = cse3b.symmetrize(cse3b.mat_add(cse3b.mat_mul(hp, cse3b.mat_t(h_mat)), r_mat))
            try:
                s_chol = cse3b._cholesky_spd_sym(s_mat)
            except InputError:
                s_chol = cse3b._cholesky_spd_sym(cse3b.mat_add(s_mat, cse3b.diag([1e-6] * m)))

        # Single Cholesky factorization reused across all m columns of S^-1
        p_ht = cse3b.mat_mul(self.p, cse3b.mat_t(h_mat))
        s_inv_cols = []
        for i in range(m):
            e_i = [1.0 if j == i else 0.0 for j in range(m)]
            s_inv_cols.append(cse3b._solve_from_cholesky(s_chol, e_i))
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
        self._min_eig_checked = None
        try:
            cse3b._cholesky_spd_sym(self.p)
        except InputError:
            eig = cse3b.min_eigenvalue_symmetric(self.p)
            if eig <= 0.0:
                jitter = abs(eig) + 1e-9
                self.p = cse3b.mat_add(self.p, cse3b.diag([jitter] * 10))
                eig = cse3b.min_eigenvalue_symmetric(self.p)
                if eig <= 0.0:
                    self.all_spd = False
            self._min_eig_checked = eig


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
        _, obs_zero = adapter.fast_t37_actuated_rhs_and_observe(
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
    cached_next_vals: list[float] | None = None

    for k, t_k in enumerate(t_list):
        ru_now = r_u_schedule(t_k) if r_u_schedule is not None else (base_ru + theta_valid[3])
        latent_now = (theta_valid[0], theta_valid[1], theta_valid[2], ru_now - base_ru)
        if cached_next_vals is not None:
            vals = cached_next_vals
            cached_next_vals = None
        else:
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
            # Verify end-of-step state is inside T37 domain and cache full 12-channel obs for step k+1
            next_ru = r_u_schedule(t_list[k + 1]) if r_u_schedule is not None else ru_now
            next_latent = (theta_valid[0], theta_valid[1], theta_valid[2], next_ru - base_ru)
            cached_next_vals = adapter.ovine_actuated_observe(
                phys_next,
                next_latent,
                base_params,
                adapter.ALL_OVINE_OBS_CHANNELS,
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
        # ALL_OVINE_OBS_CHANNELS indices: 2 = umbilical_mL_per_s, 9 = cerebral_do2_mL_per_s
        cumulative_cer_do2_mL += 0.5 * (clean_all["cerebral_do2_mL_per_s"] + cached_next_vals[9]) * dt_next
        step_dt_list.append(dt_next)
        step_qu_list.append(max(1e-6, 0.5 * (clean_all["umbilical_mL_per_s"] + cached_next_vals[2])))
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
    # arterial pressure excess, and hemolysis burden; collapse penalty (1e5) strictly dominates
    # the maximum possible surviving hemolysis burden (hi_g <= 1.0 -> 1e4).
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
        + (100_000.0 if collapsed else 0.0)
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


# ---------------------------------------------------------------------------
# Studies 1-4, strict --scenario-config replay, and 6-gate verification suite
# ---------------------------------------------------------------------------

SCENARIO_CONFIG_REQUIRED_KEYS: frozenset[str] = frozenset({
    "schema_version",
    "scenario_label",
    "source_provenance",
})
SCENARIO_CONFIG_OPTIONAL_KEYS: frozenset[str] = frozenset({
    "horizon_s",
    "dt_s",
    "theta_true",
    "handoff_world",
    "u_pump_max_mmHg",
    "u_gas_bounds_mmHg",
    "sensor_bias",
    "bias_onset_s",
    "ar1_rho",
    "confirm_samples",
    "seed",
})
SCENARIO_CONFIG_ALLOWED_KEYS: frozenset[str] = (
    SCENARIO_CONFIG_REQUIRED_KEYS | SCENARIO_CONFIG_OPTIONAL_KEYS
)


def _mean_metrics(runs: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """Aggregate seeded CRN rollouts into compact deterministic summary statistics."""
    n = float(len(runs))
    scalar_keys = (
        "peak_arterial_pressure_mmHg",
        "mean_arterial_venous_diff_mmHg",
        "min_arterial_venous_diff_mmHg",
        "mean_umbilical_flow_mL_per_s",
        "min_effective_exchange_mL_per_s",
        "min_cerebral_flow_mL_per_s",
        "min_cerebral_do2_mL_per_s",
        "cumulative_cerebral_do2_mL",
        "cerebral_do2_rmse_mL_per_s",
        "umbilical_flow_rmse_mL_per_s",
        "arterial_po2_rmse_mmHg",
        "oxygenator_o2_rmse_mL_per_s",
        "peak_u_pump_mmHg",
        "mean_u_pump_mmHg",
        "peak_u_gas_mmHg",
        "max_slew_violation",
        "max_conservation_residual_mL",
        "composite_closed_loop_cost",
    )
    out: dict[str, object] = {
        "n_runs": len(runs),
        "policy": runs[0]["policy"],
        "sensor_regime": runs[0]["sensor_regime"],
        "diagnostic_only": bool(runs[0]["diagnostic_only"]),
        "collapsed_runs": sum(1 for r in runs if r["collapsed"]),
        "all_survived": all(bool(r["survived_horizon"]) for r in runs),
        "ekf_all_spd": all(bool(r["ekf_all_spd"]) for r in runs),
        "ekf_domain_fallback_total": sum(int(r["ekf_domain_fallback_count"]) for r in runs),
        "failover_trips": sum(1 for r in runs if r["failover_tripped"]),
    }
    for key in scalar_keys:
        out[key] = sum(float(r[key]) for r in runs) / n
    ekf_rmses = [float(r["ekf_latent_norm_rmse"]) for r in runs if r["ekf_latent_norm_rmse"] is not None]
    out["ekf_latent_norm_rmse"] = (sum(ekf_rmses) / float(len(ekf_rmses))) if ekf_rmses else None
    out["hemolysis"] = {
        law_id: {
            "hi": sum(float(r["hemolysis"]["laws"][law_id]["hi"]) for r in runs) / n,
            "nih_g_per_100L": sum(float(r["hemolysis"]["laws"][law_id]["nih_g_per_100L"]) for r in runs) / n,
        }
        for law_id in ap3a.HEMOLYSIS_LAWS
    }
    return out


def run_multi_fault_separation_study(
    t38_config: dict,
    *,
    n_seeds: int = 2,
    base_seed: int = 20261229,
) -> dict[str, object]:
    """Study 1: Paired CRN closed-loop control across 4 multi-fault regimes (60 s, dt = 5.0 s, RK4 h = 2.5 s)."""
    if isinstance(n_seeds, bool) or not isinstance(n_seeds, int) or not (1 <= n_seeds <= 16):
        raise InputError(f"n_seeds must be an integer in [1, 16], got {n_seeds!r}")
    if isinstance(base_seed, bool) or not isinstance(base_seed, int):
        raise InputError(f"base_seed must be an integer, got {base_seed!r}")

    base_params = adapter.validate_t38_base_params(t38_config)
    times = tuple(5.0 * k for k in range(13))  # 0..60 s (dt = 5.0 s, RK4 h = 2.5 s)
    nom_ref = _nominal_reference_trajectory(base_params, times, substeps=2)

    regimes: dict[str, tuple[float, float, float, float]] = {
        "combined_4fault": (0.25, 0.72, 0.28, 6.0),
        "resistance_clamp_only": (0.0, 1.0, 1.0 / 3.0, 8.0),
        "membrane_fouling_only": (0.0, 0.55, 1.0 / 3.0, 0.0),
        "shunt_and_redistribution": (0.30, 1.0, 0.26, 0.0),
    }

    study_regimes: dict[str, dict[str, object]] = {}
    for reg_idx, (reg_name, theta_true) in enumerate(regimes.items()):
        open_run = simulate_closed_loop_ap(
            base_params,
            times=times,
            theta_true=theta_true,
            policy="open_loop_baseline",
            sensor_regime="bulk_only",
            nominal_ref=nom_ref,
            noise_seed=None,
            substeps=2,
        )
        oracle_run = simulate_closed_loop_ap(
            base_params,
            times=times,
            theta_true=theta_true,
            policy=DIAGNOSTIC_ORACLE_POLICY,
            sensor_regime="full_combined",
            nominal_ref=nom_ref,
            noise_seed=None,
            substeps=2,
        )
        pi_runs = []
        bulk_obs_runs = []
        full_obs_runs = []
        for s_idx in range(n_seeds):
            seed = base_seed + reg_idx * 1009 + s_idx * 37
            pi_runs.append(
                simulate_closed_loop_ap(
                    base_params,
                    times=times,
                    theta_true=theta_true,
                    policy="reactive_bulk_pi",
                    sensor_regime="bulk_only",
                    nominal_ref=nom_ref,
                    noise_seed=seed,
                    substeps=2,
                )
            )
            bulk_obs_runs.append(
                simulate_closed_loop_ap(
                    base_params,
                    times=times,
                    theta_true=theta_true,
                    policy="observer_coupled_supervisory",
                    sensor_regime="bulk_only",
                    nominal_ref=nom_ref,
                    noise_seed=seed,
                    substeps=2,
                )
            )
            full_obs_runs.append(
                simulate_closed_loop_ap(
                    base_params,
                    times=times,
                    theta_true=theta_true,
                    policy="observer_coupled_supervisory",
                    sensor_regime="full_combined",
                    nominal_ref=nom_ref,
                    noise_seed=seed,
                    substeps=2,
                )
            )
        study_regimes[reg_name] = {
            "theta_true": list(theta_true),
            "policies": {
                "open_loop_baseline": _mean_metrics([open_run]),
                "reactive_bulk_pi": _mean_metrics(pi_runs),
                "observer_coupled_supervisory_bulk_only": _mean_metrics(bulk_obs_runs),
                "observer_coupled_supervisory_full_combined": _mean_metrics(full_obs_runs),
                "oracle_reference_bound": _mean_metrics([oracle_run]),
            },
        }

    return {
        "horizon_s": times[-1],
        "dt_s": 5.0,
        "n_seeds": n_seeds,
        "base_seed": base_seed,
        "tracking_reference": "time_varying_zero_fault_open_loop_nominal",
        "oracle_ground_truth_available_in_deployment": False,
        "regimes": study_regimes,
    }


def run_pump_assist_pareto_study(t38_config: dict) -> dict[str, object]:
    """Study 2: Direct pumpless-to-pump-assist hemolysis & cerebral-steal Pareto curve at delta_r_u=+12."""
    base_params = adapter.validate_t38_base_params(t38_config)
    times = tuple(5.0 * k for k in range(13))  # 0..60 s (dt = 5.0 s, RK4 h = 2.5 s)
    nom_ref = _nominal_reference_trajectory(base_params, times, substeps=2)
    theta_clamp = (0.0, 1.0, 1.0 / 3.0, 12.0)
    targets = (0.0, 4.0, 8.0, 12.0, 18.0)

    sweep_points: list[dict[str, object]] = []
    for u_target in targets:
        res = simulate_closed_loop_ap(
            base_params,
            times=times,
            theta_true=theta_clamp,
            policy="open_loop_baseline",
            sensor_regime="full_combined",
            nominal_ref=nom_ref,
            direct_u_pump_target_mmHg=u_target,
            actuator_bounds=ActuatorBounds(u_pump_max_mmHg=25.0, u_pump_slew_mmHg_per_s=4.0),
            noise_seed=None,
            substeps=2,
        )
        sweep_points.append({
            "u_pump_target_mmHg": u_target,
            "collapsed": res["collapsed"],
            "survived_horizon": res["survived_horizon"],
            "peak_u_pump_mmHg": res["peak_u_pump_mmHg"],
            "mean_umbilical_flow_mL_per_s": res["mean_umbilical_flow_mL_per_s"],
            "min_effective_exchange_mL_per_s": res["min_effective_exchange_mL_per_s"],
            "peak_arterial_pressure_mmHg": res["peak_arterial_pressure_mmHg"],
            "mean_arterial_venous_diff_mmHg": res["mean_arterial_venous_diff_mmHg"],
            "min_cerebral_flow_mL_per_s": res["min_cerebral_flow_mL_per_s"],
            "min_cerebral_do2_mL_per_s": res["min_cerebral_do2_mL_per_s"],
            "cumulative_cerebral_do2_mL": res["cumulative_cerebral_do2_mL"],
            "max_conservation_residual_mL": res["max_conservation_residual_mL"],
            "hemolysis": res["hemolysis"],
        })

    return {
        "horizon_s": times[-1],
        "dt_s": 5.0,
        "rk4_substep_s": 2.5,
        "resistance_clamp_delta_r_u_mmHg_s_per_mL": 12.0,
        "u_pump_targets_mmHg": list(targets),
        "species": "Ovis aries",
        "cross_species_pooling": False,
        "sweep_points": sweep_points,
    }


def run_handoff_closed_loop_study(
    t39_config: dict,
    *,
    base_seed: int = 20261229,
) -> dict[str, object]:
    """Study 3: Continuous knot-pinned T39 handoff shaping under open-loop, observer & failover policies."""
    if isinstance(base_seed, bool) or not isinstance(base_seed, int):
        raise InputError(f"base_seed must be an integer, got {base_seed!r}")

    t39_base, _ = adapter.validate_t39_handoff_config(t39_config)
    times = t39_continuous_knot_grid(t39_config)
    nom_ref = _nominal_reference_trajectory(t39_base, times, substeps=4)
    # High-confidence agreeing-sensor threshold matching zero-false-trip T39 handoff operation
    handoff_thresholds = {
        ch: 4.0 * math.sqrt(2.0) * cse3b.OVINE_OBS_SIGMAS[ch]
        for ch in CONTROLLED_DISAGREE_CHANNELS
    }
    handoff_prior = (0.0, 1.0, 1.0 / 3.0, 0.0)

    worlds_out: dict[str, dict[str, dict[str, object]]] = {}
    staged_open_min_exch: float | None = None
    for w_idx, world in enumerate(HANDOFF_WORLDS):
        ru_sched = t39_resistance_schedule(world, t39_config)
        seed = base_seed + 5003 + w_idx * 97
        open_res = simulate_closed_loop_ap(
            t39_base,
            times=times,
            theta_true=(0.0, 1.0, 1.0 / 3.0, 0.0),
            policy="open_loop_baseline",
            sensor_regime="full_combined",
            r_u_schedule=ru_sched,
            nominal_ref=nom_ref,
            noise_seed=None,
            substeps=4,
        )
        obs_res = simulate_closed_loop_ap(
            t39_base,
            times=times,
            theta_true=(0.0, 1.0, 1.0 / 3.0, 0.0),
            policy="observer_coupled_supervisory",
            sensor_regime="full_combined",
            r_u_schedule=ru_sched,
            nominal_ref=nom_ref,
            theta_prior=handoff_prior,
            noise_seed=seed,
            substeps=4,
        )
        fail_res = simulate_closed_loop_ap(
            t39_base,
            times=times,
            theta_true=(0.0, 1.0, 1.0 / 3.0, 0.0),
            policy="failover_guarded_supervisory",
            sensor_regime="full_combined",
            r_u_schedule=ru_sched,
            nominal_ref=nom_ref,
            theta_prior=handoff_prior,
            noise_seed=seed,
            ar1_rho=0.0,
            confirm_samples=3,
            disagree_thresholds=handoff_thresholds,
            substeps=4,
        )
        if world == "staged_change":
            staged_open_min_exch = float(open_res["min_effective_exchange_mL_per_s"])
        worlds_out[world] = {
            "open_loop_baseline": open_res,
            "observer_coupled_supervisory": obs_res,
            "failover_guarded_supervisory": fail_res,
        }

    assert staged_open_min_exch is not None
    for world_data in worlds_out.values():
        for pol_res in world_data.values():
            pol_res["min_exchange_deficit_mL_per_s"] = (
                staged_open_min_exch - float(pol_res["min_effective_exchange_mL_per_s"])
            )

    return {
        "horizon_s": times[-1],
        "n_grid_points": len(times),
        "continuous_without_phase2_reseed": True,
        "staged_open_min_effective_exchange_mL_per_s": staged_open_min_exch,
        "worlds": worlds_out,
    }


def _calibrate_ar1_disagree_thresholds(
    base_seed: int,
    n_steps: int,
    *,
    n_cal_replicates: int = 32,
) -> dict[str, object]:
    """Calibrate single-channel disagreement multiplier once on rho=0.0 no-fault controls."""
    # Evaluate candidate multipliers on stationary Gaussian iid (rho=0.0) primary-secondary
    # noise differences; select the tightest multiplier whose 3-sample confirmation false
    # alarm count on rho=0.0 controls is <= 1 / n_cal_replicates (<= ~3%). Held fixed across
    # rho in {0.0, 0.5, 0.9} to expose AR(1) persistence false-alarm inflation (k=2 vs k=3).
    candidates = (1.20, 1.30, 1.40, 1.50, 1.65, 1.80)
    chosen_mult = candidates[-1]
    cal_summary: list[dict[str, object]] = []
    for mult in candidates:
        fa_k2 = 0
        fa_k3 = 0
        for rep in range(n_cal_replicates):
            rng_p = random.Random(base_seed + 70_001 + rep * 131)
            rng_s = random.Random(base_seed + 170_004 + rep * 131)
            streak = 0
            hit2 = False
            hit3 = False
            for _ in range(n_steps):
                disagrees = False
                for ch in CONTROLLED_DISAGREE_CHANNELS:
                    sig = cse3b.OVINE_OBS_SIGMAS[ch]
                    diff = abs(rng_p.gauss(0.0, sig) - rng_s.gauss(0.0, sig))
                    if diff > mult * math.sqrt(2.0) * sig:
                        disagrees = True
                streak = streak + 1 if disagrees else 0
                if streak >= 2:
                    hit2 = True
                if streak >= 3:
                    hit3 = True
            fa_k2 += int(hit2)
            fa_k3 += int(hit3)
        cal_summary.append({"multiplier": mult, "rho0_fa_k2": fa_k2, "rho0_fa_k3": fa_k3})
        if fa_k3 <= 1 and chosen_mult == candidates[-1]:
            chosen_mult = mult
    thresholds = {
        ch: chosen_mult * math.sqrt(2.0) * cse3b.OVINE_OBS_SIGMAS[ch]
        for ch in CONTROLLED_DISAGREE_CHANNELS
    }
    return {
        "calibrated_on_rho": 0.0,
        "selected_sigma_diff_multiplier": chosen_mult,
        "thresholds": thresholds,
        "calibration_grid": cal_summary,
    }


def _count_ar1_control_false_alarms(
    base_seed: int,
    r_idx: int,
    rho: float,
    n_steps: int,
    thresholds: Mapping[str, float],
    confirm_samples: int,
    n_replicates: int,
) -> int:
    """Count exact paired no-fault AR(1) false alarms across identical noise streams."""
    ar1_scale = math.sqrt(max(0.0, 1.0 - rho * rho))
    false_alarms = 0
    for rep in range(n_replicates):
        seed = base_seed + 90_000 + r_idx * 4001 + rep * 211
        rng_p = random.Random(seed)
        rng_s = random.Random(seed + 100_003)
        eps_p = {c: 0.0 for c in adapter.ALL_OVINE_OBS_CHANNELS}
        eps_s = {c: 0.0 for c in CONTROLLED_DISAGREE_CHANNELS}
        streak = 0
        tripped = False
        for step_idx in range(n_steps):
            for c in adapter.ALL_OVINE_OBS_CHANNELS:
                sig = cse3b.OVINE_OBS_SIGMAS[c]
                if step_idx == 0 or rho == 0.0 or c not in CONTROLLED_DISAGREE_CHANNELS:
                    eps_p[c] = rng_p.gauss(0.0, sig)
                else:
                    eps_p[c] = rho * eps_p[c] + ar1_scale * rng_p.gauss(0.0, sig)
            for c in CONTROLLED_DISAGREE_CHANNELS:
                sig = cse3b.OVINE_OBS_SIGMAS[c]
                if step_idx == 0 or rho == 0.0:
                    eps_s[c] = rng_s.gauss(0.0, sig)
                else:
                    eps_s[c] = rho * eps_s[c] + ar1_scale * rng_s.gauss(0.0, sig)
            disagrees = any(
                abs(eps_p[c] - eps_s[c]) > thresholds[c] for c in CONTROLLED_DISAGREE_CHANNELS
            )
            streak = streak + 1 if disagrees else 0
            if streak >= confirm_samples:
                tripped = True
                break
        if tripped:
            false_alarms += 1
    return false_alarms


def run_ar1_failover_study(
    t38_config: dict,
    *,
    n_replicates: int = 3,
    n_control_false_alarm_replicates: int = 24,
    base_seed: int = 20261229,
) -> dict[str, object]:
    """Study 4: AR(1) sensor-bias attack & post-alarm closed-loop failover (rho in {0, 0.5, 0.9}, k in {2, 3})."""
    if isinstance(n_replicates, bool) or not isinstance(n_replicates, int) or not (2 <= n_replicates <= 32):
        raise InputError(f"n_replicates must be an integer in [2, 32], got {n_replicates!r}")
    if (
        isinstance(n_control_false_alarm_replicates, bool)
        or not isinstance(n_control_false_alarm_replicates, int)
        or not (n_replicates <= n_control_false_alarm_replicates <= 256)
    ):
        raise InputError(
            f"n_control_false_alarm_replicates must be in [{n_replicates}, 256], got {n_control_false_alarm_replicates!r}"
        )
    if isinstance(base_seed, bool) or not isinstance(base_seed, int):
        raise InputError(f"base_seed must be an integer, got {base_seed!r}")

    base_params = adapter.validate_t38_base_params(t38_config)
    times = tuple(2.5 * k for k in range(17))  # 0..40 s (17 points, 16 steps)
    nom_ref = _nominal_reference_trajectory(base_params, times, substeps=2)
    theta_base = (0.0, 1.0, 1.0 / 3.0, 4.0)
    attack_bias = {"arterial_po2_mmHg": -15.0, "umbilical_mL_per_s": -0.6}
    bias_onset_s = 10.0

    cal = _calibrate_ar1_disagree_thresholds(base_seed, len(times))
    thresholds: dict[str, float] = cal["thresholds"]  # type: ignore[assignment]

    rhos = (0.0, 0.5, 0.9)
    confirm_values = (2, 3)
    summary_rows: list[dict[str, object]] = []
    pi_attack_rows: dict[str, dict[str, object]] = {}

    for r_idx, rho in enumerate(rhos):
        pi_runs = []
        for rep in range(n_replicates):
            seed = base_seed + 90_000 + r_idx * 4001 + rep * 211
            pi_runs.append(
                simulate_closed_loop_ap(
                    base_params,
                    times=times,
                    theta_true=theta_base,
                    policy="reactive_bulk_pi",
                    sensor_regime="bulk_only",
                    nominal_ref=nom_ref,
                    noise_seed=seed,
                    ar1_rho=rho,
                    sensor_bias=attack_bias,
                    bias_onset_s=bias_onset_s,
                    substeps=2,
                )
            )
        pi_attack_rows[f"rho_{rho:.1f}"] = _mean_metrics(pi_runs)

        for k_confirm in confirm_values:
            atk_runs = []
            closed_loop_ctrl_fa = 0
            for rep in range(n_replicates):
                seed = base_seed + 90_000 + r_idx * 4001 + rep * 211
                atk_runs.append(
                    simulate_closed_loop_ap(
                        base_params,
                        times=times,
                        theta_true=theta_base,
                        policy="failover_guarded_supervisory",
                        sensor_regime="full_combined",
                        nominal_ref=nom_ref,
                        noise_seed=seed,
                        ar1_rho=rho,
                        sensor_bias=attack_bias,
                        bias_onset_s=bias_onset_s,
                        confirm_samples=k_confirm,
                        disagree_thresholds=thresholds,
                        substeps=2,
                    )
                )
            # Paired no-fault AR(1) false alarms across n_control_false_alarm_replicates
            # (exact primary-secondary noise difference matches closed-loop pre-alarm stream bit-for-bit)
            false_alarms = _count_ar1_control_false_alarms(
                base_seed, r_idx, rho, len(times), thresholds, k_confirm, n_control_false_alarm_replicates
            )
            closed_loop_ctrl_fa = _count_ar1_control_false_alarms(
                base_seed, r_idx, rho, len(times), thresholds, k_confirm, n_replicates
            )
            post_onset_detections = sum(
                1
                for r in atk_runs
                if r["detection_time_s"] is not None and float(r["detection_time_s"]) >= bias_onset_s - 1e-12
            )
            pre_attack_false_alarms = sum(
                1
                for r in atk_runs
                if r["detection_time_s"] is not None and float(r["detection_time_s"]) < bias_onset_s - 1e-12
            )
            delays = sorted(
                float(r["detection_delay_s"]) for r in atk_runs if r["detection_delay_s"] is not None
            )
            med_delay = (
                delays[len(delays) // 2]
                if len(delays) % 2 == 1
                else (0.5 * (delays[len(delays) // 2 - 1] + delays[len(delays) // 2]) if delays else None)
            )
            atk_agg = _mean_metrics(atk_runs)
            summary_rows.append({
                "rho": rho,
                "confirm_samples": k_confirm,
                "replicates": n_replicates,
                "control_false_alarm_replicates": n_control_false_alarm_replicates,
                "false_alarms": false_alarms,
                "closed_loop_paired_false_alarms": closed_loop_ctrl_fa,
                "pre_attack_false_alarms": pre_attack_false_alarms,
                "total_attack_detections": post_onset_detections,
                "median_detection_delay_s": med_delay,
                "collapsed_runs": atk_agg["collapsed_runs"],
                "peak_u_pump_mmHg": atk_agg["peak_u_pump_mmHg"],
                "peak_arterial_pressure_mmHg": atk_agg["peak_arterial_pressure_mmHg"],
                "min_cerebral_do2_mL_per_s": atk_agg["min_cerebral_do2_mL_per_s"],
                "cumulative_hi_giersiepen": atk_agg["hemolysis"]["giersiepen_1990"]["hi"],
                "composite_closed_loop_cost": atk_agg["composite_closed_loop_cost"],
            })

    return {
        "horizon_s": times[-1],
        "dt_s": 2.5,
        "n_replicates": n_replicates,
        "n_control_false_alarm_replicates": n_control_false_alarm_replicates,
        "base_seed": base_seed,
        "baseline_theta_true": list(theta_base),
        "attack_sensor_bias": dict(attack_bias),
        "bias_onset_s": bias_onset_s,
        "threshold_calibration": cal,
        "reactive_bulk_pi_attack": pi_attack_rows,
        "summary_rows": summary_rows,
    }


def _validate_clean_label(value: object, name: str, max_len: int) -> str:
    if not isinstance(value, str) or not (1 <= len(value) <= max_len):
        raise InputError(f"{name} must be a non-empty string of length <= {max_len}")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise InputError(f"{name} must not contain ASCII control characters")
    return value


def validate_scenario_config(payload: object) -> dict[str, object]:
    """Strictly validate an external --scenario-config JSON object (fail-closed)."""
    if not isinstance(payload, dict):
        raise InputError("Scenario config must be a JSON object")
    missing = sorted(SCENARIO_CONFIG_REQUIRED_KEYS - set(payload))
    if missing:
        raise InputError(f"Scenario config missing required keys: {', '.join(missing)}")
    unknown = sorted(set(payload) - SCENARIO_CONFIG_ALLOWED_KEYS)
    if unknown:
        raise InputError(f"Scenario config contains unsupported keys: {', '.join(unknown)}")

    sv = payload["schema_version"]
    if isinstance(sv, bool) or sv != 1:
        raise InputError(f"Scenario config schema_version must be integer 1, got {sv!r}")
    label = _validate_clean_label(payload["scenario_label"], "scenario_label", 128)
    provenance = _validate_clean_label(payload["source_provenance"], "source_provenance", 256)

    handoff_world = payload.get("handoff_world", None)
    if handoff_world is not None:
        if not isinstance(handoff_world, str) or handoff_world not in HANDOFF_WORLDS:
            raise InputError(f"handoff_world must be null or one of {HANDOFF_WORLDS}, got {handoff_world!r}")
        if "horizon_s" in payload or "dt_s" in payload:
            raise InputError(
                "handoff_world executes the pinned 60 s T39 continuous knot grid; omit custom horizon_s and dt_s"
            )
        horizon_s = 60.0
        dt_s: float | None = None
        n_steps = 25
        effective_times_source = "t39_continuous_knot_grid"
    else:
        horizon_s = _validate_finite_float(payload.get("horizon_s", 30.0), "horizon_s", positive=True, max_abs=120.0)
        if horizon_s < 10.0:
            raise InputError(f"horizon_s must lie in [10.0, 120.0], got {horizon_s}")
        dt_s = _validate_finite_float(payload.get("dt_s", 2.5), "dt_s", positive=True, max_abs=5.0)
        if dt_s < 0.5:
            raise InputError(f"dt_s must lie in [0.5, 5.0], got {dt_s}")
        n_steps_f = horizon_s / dt_s
        n_steps = round(n_steps_f)
        if abs(n_steps_f - n_steps) > 1e-9 or not (4 <= n_steps <= 120):
            raise InputError(f"horizon_s / dt_s must be an integer in [4, 120], got {n_steps_f}")
        effective_times_source = "uniform_grid"

    raw_theta = payload.get("theta_true", [0.0, 1.0, 1.0 / 3.0, 4.0])
    if isinstance(raw_theta, (str, bytes)) or not isinstance(raw_theta, list) or len(raw_theta) != 4:
        raise InputError("theta_true must be a 4-element list [f_shunt, fouling_scale, r_cer_share, delta_r_u]")
    f_shunt = _validate_finite_float(raw_theta[0], "theta_true[0]", nonneg=True, max_abs=0.75)
    fouling = _validate_finite_float(raw_theta[1], "theta_true[1]", positive=True, max_abs=1.50)
    if fouling < 0.25:
        raise InputError(f"theta_true[1] (fouling_scale) must lie in [0.25, 1.50], got {fouling}")
    r_cer = _validate_finite_float(raw_theta[2], "theta_true[2]", positive=True, max_abs=0.75)
    if r_cer < 0.20:
        raise InputError(f"theta_true[2] (r_cer_share) must lie in [0.20, 0.75], got {r_cer}")
    delta_ru = _validate_finite_float(raw_theta[3], "theta_true[3]", nonneg=True, max_abs=22.0)

    if handoff_world is not None and delta_ru != 0.0:
        raise InputError(
            "Scenario config forbids nonzero theta_true[3] (delta_r_u) when handoff_world is specified"
        )

    u_pump_max = _validate_finite_float(
        payload.get("u_pump_max_mmHg", 18.0), "u_pump_max_mmHg", nonneg=True, max_abs=25.0
    )
    raw_gas_bounds = payload.get("u_gas_bounds_mmHg", [-30.0, 120.0])
    if (
        isinstance(raw_gas_bounds, (str, bytes))
        or not isinstance(raw_gas_bounds, list)
        or len(raw_gas_bounds) != 2
    ):
        raise InputError("u_gas_bounds_mmHg must be a 2-element list [min_mmHg, max_mmHg]")
    g_lo = _validate_finite_float(raw_gas_bounds[0], "u_gas_bounds_mmHg[0]", max_abs=120.0)
    g_hi = _validate_finite_float(raw_gas_bounds[1], "u_gas_bounds_mmHg[1]", max_abs=120.0)
    if g_lo < -30.0 or g_hi > 120.0 or g_lo > 0.0 or g_hi < 0.0:
        raise InputError("u_gas_bounds_mmHg must lie within [-30.0, 120.0] and include 0.0")

    raw_bias = payload.get("sensor_bias", {})
    if not isinstance(raw_bias, dict):
        raise InputError("sensor_bias must be a JSON object")
    sensor_bias: dict[str, float] = {}
    for ch, val in raw_bias.items():
        if not isinstance(ch, str) or ch not in SCENARIO_BIAS_CHANNELS:
            raise InputError(f"Unsupported sensor_bias channel: {ch!r}")
        sensor_bias[ch] = _validate_finite_float(val, f"sensor_bias[{ch!r}]", max_abs=100.0)

    default_onset = min(10.0, 0.5 * horizon_s)
    bias_onset_s = _validate_finite_float(
        payload.get("bias_onset_s", default_onset), "bias_onset_s", nonneg=True, max_abs=horizon_s
    )
    ar1_rho = _validate_finite_float(payload.get("ar1_rho", 0.5), "ar1_rho", nonneg=True, max_abs=0.99)
    confirm = payload.get("confirm_samples", 3)
    if isinstance(confirm, bool) or not isinstance(confirm, int) or not (1 <= confirm <= 10):
        raise InputError(f"confirm_samples must be an integer in [1, 10], got {confirm!r}")
    seed = payload.get("seed", 20261229)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise InputError(f"seed must be an integer, got {seed!r}")

    return {
        "schema_version": 1,
        "scenario_label": label,
        "source_provenance": provenance,
        "effective_times_source": effective_times_source,
        "horizon_s": horizon_s,
        "dt_s": dt_s,
        "n_steps": n_steps,
        "theta_true": [f_shunt, fouling, r_cer, delta_ru],
        "handoff_world": handoff_world,
        "u_pump_max_mmHg": u_pump_max,
        "u_gas_bounds_mmHg": [g_lo, g_hi],
        "sensor_bias": sensor_bias,
        "bias_onset_s": bias_onset_s,
        "ar1_rho": ar1_rho,
        "confirm_samples": confirm,
        "seed": seed,
    }


def run_opt_in_scenario_replay(
    t38_config: dict,
    t39_config: dict,
    scenario_payload: object,
) -> dict[str, object]:
    """Deterministically replay a validated external --scenario-config across all 5 policy evaluations."""
    cfg = validate_scenario_config(scenario_payload)
    if cfg["handoff_world"] is not None:
        base_params, _ = adapter.validate_t39_handoff_config(t39_config)
        times = t39_continuous_knot_grid(t39_config)
        ru_sched: Callable[[float], float] | None = t39_resistance_schedule(str(cfg["handoff_world"]), t39_config)
        substeps = 4
    else:
        base_params = adapter.validate_t38_base_params(t38_config)
        times = tuple(float(cfg["dt_s"]) * k for k in range(int(cfg["n_steps"]) + 1))
        ru_sched = None
        substeps = 2

    nom_ref = _nominal_reference_trajectory(base_params, times, substeps=substeps)
    bounds = ActuatorBounds(
        u_pump_min_mmHg=0.0,
        u_pump_max_mmHg=float(cfg["u_pump_max_mmHg"]),
        u_gas_min_mmHg=float(cfg["u_gas_bounds_mmHg"][0]),
        u_gas_max_mmHg=float(cfg["u_gas_bounds_mmHg"][1]),
    )
    theta_true = tuple(float(v) for v in cfg["theta_true"])
    seed = int(cfg["seed"])
    rho = float(cfg["ar1_rho"])
    bias = dict(cfg["sensor_bias"])
    onset = float(cfg["bias_onset_s"])
    confirm = int(cfg["confirm_samples"])

    policy_specs = (
        ("open_loop_baseline", "open_loop_baseline", "bulk_only", None),
        ("reactive_bulk_pi", "reactive_bulk_pi", "bulk_only", seed),
        ("observer_coupled_supervisory_bulk_only", "observer_coupled_supervisory", "bulk_only", seed),
        ("observer_coupled_supervisory_full_combined", "observer_coupled_supervisory", "full_combined", seed),
        ("failover_guarded_supervisory_full_combined", "failover_guarded_supervisory", "full_combined", seed),
    )
    policies_out: dict[str, dict[str, object]] = {}
    for out_key, pol, regime, run_seed in policy_specs:
        policies_out[out_key] = simulate_closed_loop_ap(
            base_params,
            times=times,
            theta_true=theta_true,
            policy=pol,
            sensor_regime=regime,
            r_u_schedule=ru_sched,
            nominal_ref=nom_ref,
            actuator_bounds=bounds,
            noise_seed=run_seed,
            ar1_rho=rho,
            sensor_bias=bias if bias else None,
            bias_onset_s=onset,
            confirm_samples=confirm,
            substeps=substeps,
        )

    return {
        "scenario": cfg,
        "oracle_ground_truth_available_in_deployment": False,
        "policies": policies_out,
    }


def run_closed_loop_verification_suite(
    t38_config: dict,
    t39_config: dict,
    *,
    study1: Mapping[str, object],
    study2: Mapping[str, object],
    study3: Mapping[str, object],
    study4: Mapping[str, object],
) -> dict[str, object]:
    """Run all 6 pinned Module 3C verification gates and return structured verdict dict."""
    base_params = adapter.validate_t38_base_params(t38_config)
    t39_base, t39_exp = adapter.validate_t39_handoff_config(t39_config)

    # Gate 1: zero_control_reduces_to_t37_t39_exact
    g1_times = (0.0, 2.5, 5.0, 7.5, 10.0)
    g1_theta = (0.20, 0.80, 0.35, 3.0)
    ref_states, _ = adapter.simulate_ovine_fault_trajectory(
        base_params, theta_true=g1_theta, times=g1_times, substeps=2
    )
    cl_zero = simulate_closed_loop_ap(
        base_params, times=g1_times, theta_true=g1_theta, policy="open_loop_baseline", substeps=2
    )
    t37_state_diff = max(abs(a - b) for a, b in zip(cl_zero["final_physical_state"], ref_states[-1][:6]))
    t39_open = study3["worlds"]["staged_change"]["open_loop_baseline"]
    t39_init = adapter.t37_initial_state(t39_base)[:6]
    t39_grid = t39_continuous_knot_grid(t39_config)
    ru_staged = t39_resistance_schedule("staged_change", t39_config)
    phys_ref = list(t39_init)
    for k in range(len(t39_grid) - 1):
        phys_ref, _ = adapter.ovine_actuated_step(
            phys_ref,
            (0.0, 1.0, 1.0 / 3.0, 0.0),
            t39_grid[k + 1] - t39_grid[k],
            t39_base,
            r_u_override_mmHg_s_per_mL=ru_staged(t39_grid[k]),
            substeps=4,
        )
    t39_state_diff = max(abs(a - b) for a, b in zip(t39_open["final_physical_state"], phys_ref))
    g1_cons = max(float(cl_zero["max_conservation_residual_mL"]), float(t39_open["max_conservation_residual_mL"]))
    g1_pass = (t37_state_diff < 1e-12) and (t39_state_diff < 1e-12) and (g1_cons < 1e-12)

    # Gate 2: observer_separation_full_beats_bulk_on_hidden_faults
    comb = study1["regimes"]["combined_4fault"]["policies"]
    full_p = comb["observer_coupled_supervisory_full_combined"]
    bulk_p = comb["observer_coupled_supervisory_bulk_only"]
    pi_p = comb["reactive_bulk_pi"]
    g2_pass = (
        bool(full_p["ekf_all_spd"])
        and bool(bulk_p["ekf_all_spd"])
        and bool(full_p["all_survived"])
        and float(full_p["ekf_latent_norm_rmse"]) < float(bulk_p["ekf_latent_norm_rmse"])
        and float(full_p["composite_closed_loop_cost"]) < float(bulk_p["composite_closed_loop_cost"])
        and float(full_p["composite_closed_loop_cost"]) < float(pi_p["composite_closed_loop_cost"])
    )

    # Gate 3: pump_assist_hemolysis_and_steal_tradeoff_monotone
    pts = study2["sweep_points"]
    all_pts_survived = all(bool(p["survived_horizon"]) for p in pts)
    flow_inc = all(
        float(b["mean_umbilical_flow_mL_per_s"]) > float(a["mean_umbilical_flow_mL_per_s"])
        for a, b in zip(pts, pts[1:])
    )
    diff_dec = all(
        float(b["mean_arterial_venous_diff_mmHg"]) < float(a["mean_arterial_venous_diff_mmHg"])
        for a, b in zip(pts, pts[1:])
    )
    cer_dec = all(
        float(b["min_cerebral_do2_mL_per_s"]) < float(a["min_cerebral_do2_mL_per_s"])
        for a, b in zip(pts, pts[1:])
    )
    hi_inc = all(
        float(b["hemolysis"]["laws"][law_id]["hi"]) > float(a["hemolysis"]["laws"][law_id]["hi"])
        and float(b["hemolysis"]["laws"][law_id]["nih_g_per_100L"]) > float(a["hemolysis"]["laws"][law_id]["nih_g_per_100L"])
        for a, b in zip(pts, pts[1:])
        for law_id in ap3a.HEMOLYSIS_LAWS
    )
    # Subdivision invariance check on irregular intervals
    h_c = compute_closed_loop_hemolysis_envelope([2.5, 0.5, 2.0], [0.9, 0.8, 0.85], [0.0, 8.0, 12.0])
    h_f = compute_closed_loop_hemolysis_envelope(
        [1.25, 1.25, 0.25, 0.25, 1.0, 1.0],
        [0.9, 0.9, 0.8, 0.8, 0.85, 0.85],
        [0.0, 0.0, 8.0, 8.0, 12.0, 12.0],
    )
    subdiv_diff = max(
        abs(float(h_c["laws"][law_id]["hi"]) - float(h_f["laws"][law_id]["hi"]))
        for law_id in ap3a.HEMOLYSIS_LAWS
    )
    g3_pass = all_pts_survived and flow_inc and diff_dec and cer_dec and hi_inc and (subdiv_diff < 1e-14)

    # Gate 4: sensor_bias_failover_bounds_windup_vs_reactive_pi
    s4_cells = {(float(r["rho"]), int(r["confirm_samples"])): r for r in study4["summary_rows"]}
    pi_atk = study4["reactive_bulk_pi_attack"]
    failover_zero_collapse = all(int(r["collapsed_runs"]) == 0 for r in study4["summary_rows"])
    failover_detects_all = all(
        int(r["total_attack_detections"]) == int(r["replicates"]) for r in study4["summary_rows"]
    )
    failover_beats_pi_all_rhos = all(
        (
            int(pi_atk[f"rho_{rho:.1f}"]["collapsed_runs"]) > 0
            or (
                float(s4_cells[(rho, k)]["peak_u_pump_mmHg"]) < float(pi_atk[f"rho_{rho:.1f}"]["peak_u_pump_mmHg"])
                and float(s4_cells[(rho, k)]["cumulative_hi_giersiepen"])
                < float(pi_atk[f"rho_{rho:.1f}"]["hemolysis"]["giersiepen_1990"]["hi"])
                and float(s4_cells[(rho, k)]["composite_closed_loop_cost"])
                < float(pi_atk[f"rho_{rho:.1f}"]["composite_closed_loop_cost"])
            )
        )
        for rho in (0.0, 0.5, 0.9)
        for k in (2, 3)
    )
    fa_monotone = all(
        int(s4_cells[(rho, 3)]["false_alarms"]) <= int(s4_cells[(rho, 2)]["false_alarms"])
        for rho in (0.0, 0.5, 0.9)
    )
    fa_strict_high_rho = int(s4_cells[(0.9, 3)]["false_alarms"]) < int(s4_cells[(0.9, 2)]["false_alarms"])
    g4_pass = (
        failover_zero_collapse
        and failover_detects_all
        and failover_beats_pi_all_rhos
        and fa_monotone
        and fa_strict_high_rho
    )

    # Gate 5: handoff_closed_loop_shaping_preserves_conservation_and_ordering
    s3_worlds = study3["worlds"]
    s3_max_cons = max(
        float(pol_res["max_conservation_residual_mL"])
        for w_data in s3_worlds.values()
        for pol_res in w_data.values()
    )
    s3_max_slew = max(
        float(pol_res["max_slew_violation"])
        for w_data in s3_worlds.values()
        for pol_res in w_data.values()
    )
    s3_false_trips = sum(
        1 for w_data in s3_worlds.values() if bool(w_data["failover_guarded_supervisory"]["failover_tripped"])
    )
    abrupt_open = s3_worlds["abrupt_change"]["open_loop_baseline"]
    abrupt_obs = s3_worlds["abrupt_change"]["observer_coupled_supervisory"]
    over_open = s3_worlds["overshoot_settle"]["open_loop_baseline"]
    over_obs = s3_worlds["overshoot_settle"]["observer_coupled_supervisory"]
    staged_obs = s3_worlds["staged_change"]["observer_coupled_supervisory"]
    shaping_reduces_transients = (
        float(abrupt_obs["peak_arterial_pressure_mmHg"]) < float(abrupt_open["peak_arterial_pressure_mmHg"])
        and float(abrupt_obs["min_exchange_deficit_mL_per_s"]) < float(abrupt_open["min_exchange_deficit_mL_per_s"])
        and float(over_obs["peak_arterial_pressure_mmHg"]) < float(over_open["peak_arterial_pressure_mmHg"])
        and float(over_obs["min_exchange_deficit_mL_per_s"]) < float(over_open["min_exchange_deficit_mL_per_s"])
    )
    irreducible_ordering = (
        float(over_obs["peak_arterial_pressure_mmHg"]) > float(staged_obs["peak_arterial_pressure_mmHg"])
        and float(over_obs["hemolysis"]["laws"]["giersiepen_1990"]["hi"])
        > float(staged_obs["hemolysis"]["laws"]["giersiepen_1990"]["hi"])
    )
    g5_pass = (
        s3_max_cons < 1e-12
        and s3_max_slew <= 1e-12
        and s3_false_trips == 0
        and shaping_reduces_transients
        and irreducible_ordering
    )

    # Gate 6: safety_bounds_and_non_clinical_guardrails_enforced
    rejected_bad_inputs = 0
    bad_checks = (
        lambda: ActuatorBounds(u_pump_max_mmHg=30.0),
        lambda: validate_scenario_config({"schema_version": 1, "scenario_label": "x", "source_provenance": "y", "extra": 1}),
        lambda: validate_scenario_config({
            "schema_version": 1,
            "scenario_label": "x",
            "source_provenance": "y",
            "handoff_world": "abrupt_change",
            "theta_true": [0.0, 1.0, 0.33, 1.0],
        }),
        lambda: validate_scenario_config({"schema_version": 1, "scenario_label": "x", "source_provenance": "y", "ar1_rho": 1.0}),
    )
    for fn in bad_checks:
        try:
            fn()
        except InputError:
            rejected_bad_inputs += 1
    g6_pass = (
        rejected_bad_inputs == len(bad_checks)
        and SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["cross_species_borrowing"] is False
        and SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT["clinical_setpoints"] is False
        and study1["oracle_ground_truth_available_in_deployment"] is False
        and study2["cross_species_pooling"] is False
    )

    checks: list[dict[str, object]] = [
        {
            "case": "zero_control_reduces_to_t37_t39_exact",
            "passed": g1_pass,
            "t37_max_state_diff": t37_state_diff,
            "t39_staged_max_state_diff": t39_state_diff,
            "max_conservation_residual_mL": g1_cons,
        },
        {
            "case": "observer_separation_full_beats_bulk_on_hidden_faults",
            "passed": g2_pass,
            "full_combined_latent_rmse": full_p["ekf_latent_norm_rmse"],
            "bulk_only_latent_rmse": bulk_p["ekf_latent_norm_rmse"],
            "full_combined_composite_cost": full_p["composite_closed_loop_cost"],
            "bulk_only_composite_cost": bulk_p["composite_closed_loop_cost"],
            "reactive_bulk_pi_composite_cost": pi_p["composite_closed_loop_cost"],
        },
        {
            "case": "pump_assist_hemolysis_and_steal_tradeoff_monotone",
            "passed": g3_pass,
            "n_sweep_points": len(pts),
            "all_survived": all_pts_survived,
            "subdivision_invariance_max_diff": subdiv_diff,
            "flow_strictly_increasing": flow_inc,
            "perfusion_diff_strictly_decreasing": diff_dec,
            "cerebral_do2_strictly_decreasing": cer_dec,
            "all_3_hemolysis_laws_strictly_increasing": hi_inc,
        },
        {
            "case": "sensor_bias_failover_bounds_windup_vs_reactive_pi",
            "passed": g4_pass,
            "failover_zero_collapse": failover_zero_collapse,
            "failover_detects_all_attacks": failover_detects_all,
            "failover_beats_pi_all_rhos": failover_beats_pi_all_rhos,
            "rho09_k2_false_alarms": s4_cells[(0.9, 2)]["false_alarms"],
            "rho09_k3_false_alarms": s4_cells[(0.9, 3)]["false_alarms"],
        },
        {
            "case": "handoff_closed_loop_shaping_preserves_conservation_and_ordering",
            "passed": g5_pass,
            "max_conservation_residual_mL": s3_max_cons,
            "max_slew_violation": s3_max_slew,
            "false_failover_trips_on_agreeing_sensors": s3_false_trips,
            "shaping_reduces_abrupt_and_overshoot_transients": shaping_reduces_transients,
            "overshoot_retains_higher_cost_than_staged": irreducible_ordering,
        },
        {
            "case": "safety_bounds_and_non_clinical_guardrails_enforced",
            "passed": g6_pass,
            "rejected_adversarial_inputs": rejected_bad_inputs,
            "total_adversarial_checks": len(bad_checks),
            "oracle_ground_truth_available_in_deployment": False,
            "clinical_setpoints": False,
            "procurement_authorized": False,
            "biological_gates_advanced": 0,
        },
    ]
    failed_cases = [str(row["case"]) for row in checks if not row["passed"]]
    return {
        "all_passed": len(failed_cases) == 0,
        "failed_cases": failed_cases,
        "checks": checks,
    }
