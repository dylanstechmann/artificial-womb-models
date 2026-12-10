"""Module 1B: Pure-stdlib viscoelastic & poroelastic niche stress-relaxation mechanics (Decision D29).

Implements four physical stress-relaxation constitutive kernels with explicit
SI units (time in seconds ``s``, length in meters ``m``, diffusivity in ``m^2/s``,
normalized relaxation modulus ``G(t) = sigma(t)/sigma(0)`` dimensionless):

1. **Standard Linear Solid (SLS / Zener)** — single exponential relaxation mode.
2. **2-mode Generalized Maxwell (Prony series)** — two exponential modes plus
   equilibrium elastic modulus (matching Guo et al. 2026 Methods Eq. 5).
3. **Kohlrausch-Williams-Watts (KWW stretched exponential)** — broad continuous
   relaxation spectrum parameterized by stretching exponent ``0 < beta <= 1``.
4. **Poroelastic diffusive relaxation (``tau_poro = L^2 / D``)** — exact Fickian
   spherical/confined fluid-drainage kernel scaled by squared drainage length
   ``L^2`` divided by hydraulic diffusivity ``D``.

Includes exact analytic and high-order composite Simpson Boltzmann hereditary
convolution for finite linear-ramp loading followed by constant-strain hold,
step-size convergence verification, deterministic constitutive fitting, and
contiguous temporal block cross-validation.

Leaves legacy pinned ``developmental_models.py`` strictly untouched.
Retrospective computational biophysics module only: establishes no biological
validation, clinical setpoints, or embryo-culture instructions.
"""
from __future__ import annotations

import math
from typing import Callable

from ..artifacts import InputError
from ._fitting import (
    MAX_OBS_MAGNITUDE,
    _clamp,
    _golden_section_1d,
    _multistart_optimize,
    _r_squared,
    _sigmoid,
    _validate_finite_float,
    _validate_times,
    aicc_bic,
)

_PI = math.pi
_PI_SQ = _PI * _PI
_SIX_OVER_PI_SQ = 6.0 / _PI_SQ
_INV_SQRT_PI = 1.0 / math.sqrt(_PI)


def _validate_curve(times: list[float], values: list[float], *, min_points: int = 1) -> None:
    _validate_times(times, min_points=min_points)
    if not isinstance(values, (list, tuple)) or len(times) != len(values):
        val_len = len(values) if isinstance(values, (list, tuple)) else type(values).__name__
        raise InputError(f"Curve length mismatch: len(times)={len(times)} != len(values)={val_len}")
    for y in values:
        _validate_finite_float(y, "Curve value", max_abs=MAX_OBS_MAGNITUDE)


# ---------------------------------------------------------------------------
# Constitutive relaxation kernels G(t) (G(0) = 1.0)
# ---------------------------------------------------------------------------


def sls_relaxation(times: list[float], g_inf: float, tau_s: float) -> list[float]:
    """Standard Linear Solid (Zener) normalized relaxation modulus ``G(t)``."""
    _validate_times(times)
    g_inf_f = _validate_finite_float(g_inf, "g_inf", nonneg=True)
    tau_f = _validate_finite_float(tau_s, "tau_s", positive=True)
    if g_inf_f >= 1.0:
        raise InputError(f"Invalid SLS parameters: g_inf={g_inf!r}, tau_s={tau_s!r}")
    amp = 1.0 - g_inf_f
    return [g_inf_f + amp * math.exp(-t / tau_f) for t in times]


def prony2_relaxation(
    times: list[float],
    g_inf: float,
    w1: float,
    tau1_s: float,
    tau2_s: float,
) -> list[float]:
    """2-mode Generalized Maxwell (Prony) normalized relaxation modulus ``G(t)``."""
    _validate_times(times)
    g_inf_f = _validate_finite_float(g_inf, "g_inf", nonneg=True)
    w1_f = _validate_finite_float(w1, "w1", nonneg=True)
    tau1_f = _validate_finite_float(tau1_s, "tau1_s", positive=True)
    tau2_f = _validate_finite_float(tau2_s, "tau2_s", positive=True)
    w2 = 1.0 - g_inf_f - w1_f
    if w2 < -1e-12 or not math.isfinite(w2):
        raise InputError(
            f"Invalid Prony2 parameters: g_inf={g_inf!r}, w1={w1!r}, w2={w2!r}, "
            f"tau1={tau1_s!r}, tau2={tau2_s!r}"
        )
    w2 = max(0.0, w2)
    return [g_inf_f + w1_f * math.exp(-t / tau1_f) + w2 * math.exp(-t / tau2_f) for t in times]


def kww_relaxation(times: list[float], g_inf: float, tau_s: float, beta: float) -> list[float]:
    """Kohlrausch-Williams-Watts stretched exponential relaxation modulus ``G(t)``."""
    _validate_times(times)
    g_inf_f = _validate_finite_float(g_inf, "g_inf", nonneg=True)
    tau_f = _validate_finite_float(tau_s, "tau_s", positive=True)
    beta_f = _validate_finite_float(beta, "beta", positive=True)
    if g_inf_f >= 1.0 or beta_f > 1.0:
        raise InputError(f"Invalid KWW parameters: g_inf={g_inf!r}, tau_s={tau_s!r}, beta={beta!r}")
    amp = 1.0 - g_inf_f
    return [
        1.0 if t <= 0.0 else g_inf_f + amp * math.exp(-((t / tau_f) ** beta_f))
        for t in times
    ]


def poroelastic_timescale_s(length_m: float, diffusivity_m2_s: float) -> float:
    """Characteristic poroelastic drainage timescale ``tau_poro = L^2 / D`` [s]."""
    length_f = _validate_finite_float(length_m, "length_m", positive=True)
    diff_f = _validate_finite_float(diffusivity_m2_s, "diffusivity_m2_s", positive=True)
    result = (length_f * length_f) / diff_f
    if not math.isfinite(result):
        raise InputError(f"Poroelastic timescale overflowed: L={length_m!r}, D={diffusivity_m2_s!r}")
    return result


def poroelastic_scaling_ratio(length_a_m: float, length_b_m: float) -> float:
    """Pure diffusive length-scale ratio ``tau_a / tau_b = (L_a / L_b)^2``."""
    la = _validate_finite_float(length_a_m, "length_a_m", positive=True)
    lb = _validate_finite_float(length_b_m, "length_b_m", positive=True)
    ratio = la / lb
    result = ratio * ratio
    if not math.isfinite(result):
        raise InputError(f"Poroelastic scaling ratio overflowed: {length_a_m!r}, {length_b_m!r}")
    return result


def _poroelastic_unit_decay(xi: float) -> float:
    """Exact Fickian spherical diffusive decay ``(6/pi^2) sum_{n>=1} (1/n^2) exp(-n^2 pi^2 xi)``.

    Uses exact modal summation for ``xi >= 0.05`` (converges to ``< 1e-16`` within 20 terms)
    and Crank's exact short-time Poisson-summation identity for ``0 < xi < 0.05`` so ``G(t)``
    is accurate to ``< 1e-14`` for every ``t >= 0`` without modal truncation bias.
    """
    if xi <= 0.0:
        return 1.0
    if xi >= 0.05:
        s = 0.0
        for n in range(1, 21):
            arg = n * n * _PI_SQ * xi
            if arg >= 700.0:
                break
            s += math.exp(-arg) / (n * n)
        return _SIX_OVER_PI_SQ * s
    sq = math.sqrt(xi)
    s_ierfc = 0.0
    for m in range(1, 15):
        z = m / sq
        if z > 26.0:
            break
        s_ierfc += _INV_SQRT_PI * math.exp(-z * z) - z * math.erfc(z)
    val = 1.0 - 6.0 * sq * _INV_SQRT_PI + 3.0 * xi - 12.0 * sq * s_ierfc
    return 0.0 if val < 0.0 else (1.0 if val > 1.0 else val)


def poroelastic_relaxation(
    times: list[float],
    g_inf: float,
    tau_poro_s: float,
) -> list[float]:
    """Exact Fickian diffusive poroelastic relaxation modulus ``G(t)`` with ``tau_poro = L^2 / D``.

    Evaluates the spherical/confined diffusive relaxation series via Poisson-accelerated
    summation accurate to ``< 1e-14`` for all ``t >= 0`` with ``G(0) = 1.0`` and ``G(inf) = g_inf``:
        ``G(t) = g_inf + (1 - g_inf) * (6 / pi^2) * sum_{n=1..inf} (1/n^2) * exp(-n^2 * pi^2 * t / tau_poro)``.
    """
    _validate_times(times)
    g_inf_f = _validate_finite_float(g_inf, "g_inf", nonneg=True)
    tau_f = _validate_finite_float(tau_poro_s, "tau_poro_s", positive=True)
    if g_inf_f >= 1.0:
        raise InputError(f"Invalid poroelastic parameters: g_inf={g_inf!r}, tau_poro={tau_poro_s!r}")
    amp = 1.0 - g_inf_f
    inv_tau = 1.0 / tau_f
    return [1.0 if t <= 0.0 else g_inf_f + amp * _poroelastic_unit_decay(t * inv_tau) for t in times]


# ---------------------------------------------------------------------------
# Finite-ramp Boltzmann hereditary convolution (loading ramp + hold)
# ---------------------------------------------------------------------------


def boltzmann_ramp_hold_analytic_prony(
    t_hold_grid: list[float],
    t_ramp_s: float,
    g_inf: float,
    weights: tuple[float, ...],
    taus_s: tuple[float, ...],
) -> list[float]:
    """Exact analytic Boltzmann hereditary integral for linear ramp ``[0, t_ramp]`` + constant hold.

    Normalized to hold-start peak stress ``sigma(t_hold = 0) = 1.0``.
    For ``G(t) = g_inf + sum_k w_k exp(-t / tau_k)`` and linear strain ramp ``eps(s) = s / t_ramp``
    on ``[0, t_ramp]``, ``eps(s) = 1`` for ``s >= t_ramp``:
        ``sigma_raw(t_hold) = g_inf + sum_k w_k * (tau_k / t_ramp) * (1 - exp(-t_ramp / tau_k)) * exp(-t_hold / tau_k)``.
    """
    _validate_times(t_hold_grid)
    t_ramp_f = _validate_finite_float(t_ramp_s, "t_ramp_s", positive=True)
    g_inf_f = _validate_finite_float(g_inf, "g_inf", nonneg=True)
    if not isinstance(weights, (tuple, list)) or not isinstance(taus_s, (tuple, list)):
        raise InputError("weights and taus_s must be non-empty sequences of equal length")
    if len(weights) != len(taus_s) or not weights:
        raise InputError("weights and taus_s must be non-empty tuples of equal length")
    w_vals = [_validate_finite_float(w, "weight", nonneg=True) for w in weights]
    t_vals = [_validate_finite_float(tau, "tau_s", positive=True) for tau in taus_s]
    coeffs = [
        w * (tau / t_ramp_f) * (-math.expm1(-t_ramp_f / tau))
        for w, tau in zip(w_vals, t_vals)
    ]
    s0 = g_inf_f + sum(coeffs)
    if not math.isfinite(s0) or s0 <= 1e-15:
        raise InputError("Zero or non-finite peak stress at end of ramp")
    return [
        (g_inf_f + sum(c * math.exp(-th / tau) for c, tau in zip(coeffs, t_vals))) / s0
        for th in t_hold_grid
    ]


def boltzmann_ramp_hold_numerical(
    kernel_fn: Callable[[float], float],
    t_hold_grid: list[float],
    t_ramp_s: float,
    *,
    n_subintervals: int = 64,
    endpoint_power: int = 1,
) -> list[float]:
    """Composite Simpson's rule Boltzmann hereditary convolution for any relaxation kernel ``G(u)``.

    Normalized to hold-start peak stress ``sigma(t_hold = 0) = 1.0``.
    Evaluates ``sigma_raw(t_hold) = (1 / t_ramp) * int_{t_hold}^{t_hold + t_ramp} G(u) du``.
    When ``endpoint_power > 1`` and ``t_hold == 0``, uses the smooth substitution ``u = t_ramp * s^p``
    (``du = p * t_ramp * s^(p-1) ds``) to eliminate algebraic derivative singularities at ``u -> 0+``
    (such as KWW ``beta < 1`` or poroelastic ``sqrt(u)`` behavior) while preserving ``O(h^4)`` convergence.
    """
    _validate_times(t_hold_grid)
    t_ramp_f = _validate_finite_float(t_ramp_s, "t_ramp_s", positive=True)
    if isinstance(n_subintervals, bool) or not isinstance(n_subintervals, int) or n_subintervals < 2 or n_subintervals % 2 != 0:
        raise InputError("n_subintervals must be an even integer >= 2")
    if isinstance(endpoint_power, bool) or not isinstance(endpoint_power, int) or endpoint_power < 1:
        raise InputError(f"endpoint_power must be an integer >= 1: {endpoint_power!r}")

    h = t_ramp_f / n_subintervals
    hs = 1.0 / n_subintervals

    def _avg_on(t_hold: float) -> float:
        if t_hold == 0.0 and endpoint_power > 1:
            p = endpoint_power
            total = float(p) * kernel_fn(t_ramp_f)
            for i in range(1, n_subintervals):
                s = i * hs
                w = 4.0 if (i & 1) else 2.0
                total += w * float(p) * (s ** (p - 1)) * kernel_fn(t_ramp_f * (s ** p))
            return total * hs / 3.0
        total = kernel_fn(t_hold) + kernel_fn(t_hold + t_ramp_f)
        for i in range(1, n_subintervals):
            u = t_hold + i * h
            total += (4.0 if (i & 1) else 2.0) * kernel_fn(u)
        return (total * h / 3.0) / t_ramp_f

    raw = [_avg_on(th) for th in t_hold_grid]
    s0 = _avg_on(0.0)
    if not math.isfinite(s0) or s0 <= 1e-15:
        raise InputError("Zero or non-finite peak stress at end of ramp")
    if not all(math.isfinite(val) for val in raw):
        raise InputError("Non-finite ramp-hold convolution output encountered")
    return [val / s0 for val in raw]


def verify_ramp_convolution_convergence(
    kernel_fn: Callable[[float], float],
    t_hold_grid: list[float],
    t_ramp_s: float,
    *,
    analytic_reference: list[float] | None = None,
    subinterval_counts: tuple[int, ...] = (4, 8, 16, 32, 64),
    endpoint_power: int = 1,
) -> dict:
    """Measure composite Simpson ramp-convolution step-size convergence (expecting ~16x O(h^4) halving)."""
    _validate_times(t_hold_grid)
    t_ramp_f = _validate_finite_float(t_ramp_s, "t_ramp_s", positive=True)
    if not isinstance(subinterval_counts, (tuple, list)) or not subinterval_counts:
        raise InputError("subinterval_counts must be a non-empty sequence of even integers >= 2")
    for n_sub in subinterval_counts:
        if isinstance(n_sub, bool) or not isinstance(n_sub, int) or n_sub < 2 or n_sub % 2 != 0:
            raise InputError(f"subinterval_counts entries must be even integers >= 2: {n_sub!r}")
    if analytic_reference is not None:
        if not isinstance(analytic_reference, (list, tuple)) or len(analytic_reference) != len(t_hold_grid):
            raise InputError("analytic_reference must match t_hold_grid length")
        ref = [_validate_finite_float(v, "analytic_reference") for v in analytic_reference]
    else:
        ref = boltzmann_ramp_hold_numerical(
            kernel_fn, t_hold_grid, t_ramp_f, n_subintervals=256, endpoint_power=endpoint_power
        )
    errors: list[dict] = []
    prev_err: float | None = None
    for n_sub in subinterval_counts:
        num = boltzmann_ramp_hold_numerical(
            kernel_fn, t_hold_grid, t_ramp_f, n_subintervals=n_sub, endpoint_power=endpoint_power
        )
        max_err = max(abs(a - b) for a, b in zip(num, ref))
        ratio = (prev_err / max_err) if (prev_err is not None and max_err > 1e-15) else None
        errors.append({
            "n_subintervals": n_sub,
            "step_s": t_ramp_f / n_sub,
            "max_abs_error": max_err,
            "refinement_ratio": ratio,
        })
        prev_err = max_err
    return {
        "t_ramp_s": t_ramp_f,
        "endpoint_power": endpoint_power,
        "reference_kind": "analytic_closed_form" if analytic_reference is not None else "fine_simpson_256",
        "levels": errors,
        "finest_max_abs_error": errors[-1]["max_abs_error"],
    }


# ---------------------------------------------------------------------------
# Half-time extraction & hold-window truncation diagnostics
# ---------------------------------------------------------------------------


def extract_absolute_half_time(times: list[float], sigma: list[float], *, threshold: float = 0.5) -> float | None:
    """First downward crossing of ``sigma(t) == threshold`` (linear interpolation), or ``None`` if never crossed."""
    _validate_curve(times, sigma, min_points=1)
    thresh_f = _validate_finite_float(threshold, "threshold")
    for i in range(len(times) - 1):
        if sigma[i] >= thresh_f >= sigma[i + 1]:
            denom = sigma[i] - sigma[i + 1]
            frac = (sigma[i] - thresh_f) / denom if denom > 1e-15 else 0.0
            return times[i] + frac * (times[i + 1] - times[i])
    return None


def extract_window_end_half_time(times: list[float], sigma: list[float]) -> float | None:
    """Guo Methods Eq. (6) windowed half-time where ``P_inf = P(t_end)``.

    Finds time where ``(sigma(t) - sigma(t_end)) / (sigma(0) - sigma(t_end)) == 0.5``.
    """
    _validate_curve(times, sigma, min_points=1)
    if len(times) < 2 or sigma[0] <= sigma[-1] + 1e-12:
        return None
    target = sigma[-1] + 0.5 * (sigma[0] - sigma[-1])
    return extract_absolute_half_time(times, sigma, threshold=target)


def _project_linear_g_inf(unit_decay: list[float], values: list[float]) -> tuple[float, float]:
    """Analytically project optimal ``g_inf in [0.0, 0.95]`` for ``G(t) = g_inf + (1 - g_inf) * u(t)``."""
    aa = 0.0
    ar = 0.0
    for u, y in zip(unit_decay, values):
        a = 1.0 - u
        r = y - u
        aa += a * a
        ar += a * r
    g_inf = _clamp(ar / aa, 0.0, 0.95) if aa > 1e-18 else 0.0
    amp = 1.0 - g_inf
    sse = 0.0
    for u, y in zip(unit_decay, values):
        diff = (g_inf + amp * u) - y
        sse += diff * diff
    return g_inf, sse


def fit_sls_to_curve(times: list[float], values: list[float]) -> dict:
    """Fit Standard Linear Solid ``g_inf + (1 - g_inf) * exp(-t / tau_s)`` via 1D projection."""
    _validate_curve(times, values, min_points=3)
    n = len(times)
    lo, hi = -4.0, 9.5

    def eval_log_tau(log_tau: float) -> tuple[float, float, float]:
        tau = math.exp(_clamp(log_tau, lo, hi))
        inv_tau = 1.0 / tau
        unit = [math.exp(-t * inv_tau) for t in times]
        g_inf, sse = _project_linear_g_inf(unit, values)
        return sse, g_inf, tau

    best_log_tau = _golden_section_1d(lambda x: eval_log_tau(x)[0], lo, hi, n_grid=64, n_iter=45)
    best_f, g_inf, tau = eval_log_tau(best_log_tau)
    pred = sls_relaxation(times, g_inf, tau)
    aicc, bic = aicc_bic(best_f, n, 2)
    return {
        "model": "SLS_Zener",
        "k_params": 2,
        "g_inf": g_inf,
        "tau_s": tau,
        "apparent_decay_half_time_s": tau * math.log(2.0),
        "sse": best_f,
        "rmse": math.sqrt(best_f / n),
        "r_squared": _r_squared(values, pred),
        "aicc": aicc,
        "bic": bic,
    }


def fit_prony2_to_curve(times: list[float], values: list[float]) -> dict:
    """Fit 2-mode Prony ``g_inf + w1 * exp(-t / tau1) + w2 * exp(-t / tau2)``."""
    _validate_curve(times, values, min_points=5)
    n = len(times)

    def obj(p: list[float]) -> float:
        g_inf = _sigmoid(p[0]) * 0.95
        f1 = _sigmoid(p[1])
        w1 = (1.0 - g_inf) * f1
        w2 = (1.0 - g_inf) * (1.0 - f1)
        tau1 = math.exp(_clamp(p[2], -3.0, 7.0))
        tau2 = tau1 + math.exp(_clamp(p[3], -2.0, 9.5))
        return sum(
            (g_inf + w1 * math.exp(-t / tau1) + w2 * math.exp(-t / tau2) - y) ** 2
            for t, y in zip(times, values)
        )

    best_p, best_f = _multistart_optimize(
        obj,
        [[-2.5, 0.0, 2.5, 5.2], [-2.0, -0.5, 3.5, 5.8], [-1.5, 0.5, 1.5, 4.5]],
        max_iter=400,
        tol=1e-14,
        polish=False,
    )
    g_inf = _sigmoid(best_p[0]) * 0.95
    f1 = _sigmoid(best_p[1])
    w1 = (1.0 - g_inf) * f1
    w2 = (1.0 - g_inf) * (1.0 - f1)
    tau1 = math.exp(_clamp(best_p[2], -3.0, 7.0))
    tau2 = tau1 + math.exp(_clamp(best_p[3], -2.0, 9.5))
    pred = prony2_relaxation(times, g_inf, w1, tau1, tau2)
    aicc, bic = aicc_bic(best_f, n, 4)
    return {
        "model": "Prony2_GeneralizedMaxwell",
        "k_params": 4,
        "g_inf": g_inf,
        "w1": w1,
        "w2": w2,
        "tau1_s": tau1,
        "tau2_s": tau2,
        "sse": best_f,
        "rmse": math.sqrt(best_f / n),
        "r_squared": _r_squared(values, pred),
        "aicc": aicc,
        "bic": bic,
    }


def fit_kww_to_curve(times: list[float], values: list[float]) -> dict:
    """Fit KWW stretched exponential ``g_inf + (1 - g_inf) * exp(-(t / tau)^beta)``."""
    _validate_curve(times, values, min_points=4)
    n = len(times)

    def obj(p: list[float]) -> float:
        g_inf = _sigmoid(p[0]) * 0.95
        tau = math.exp(_clamp(p[1], -3.0, 9.5))
        beta = 0.10 + 0.90 * _sigmoid(p[2])
        amp = 1.0 - g_inf
        return sum(
            ((1.0 if t <= 0.0 else g_inf + amp * math.exp(-((t / tau) ** beta))) - y) ** 2
            for t, y in zip(times, values)
        )

    best_p, best_f = _multistart_optimize(
        obj,
        [[-2.5, 4.8, 0.2], [-2.0, 5.5, 0.5], [-1.5, 3.0, -0.3]],
        max_iter=360,
        tol=1e-14,
        polish=False,
    )
    g_inf = _sigmoid(best_p[0]) * 0.95
    tau = math.exp(_clamp(best_p[1], -3.0, 9.5))
    beta = 0.10 + 0.90 * _sigmoid(best_p[2])
    pred = kww_relaxation(times, g_inf, tau, beta)
    aicc, bic = aicc_bic(best_f, n, 3)
    return {
        "model": "KWW_StretchedExponential",
        "k_params": 3,
        "g_inf": g_inf,
        "tau_s": tau,
        "beta": beta,
        "sse": best_f,
        "rmse": math.sqrt(best_f / n),
        "r_squared": _r_squared(values, pred),
        "aicc": aicc,
        "bic": bic,
    }


def fit_poroelastic_to_curve(times: list[float], values: list[float]) -> dict:
    """Fit exact Fickian diffusive poroelastic curve ``(g_inf, tau_poro = L^2 / D)`` via 1D projection."""
    _validate_curve(times, values, min_points=3)
    n = len(times)
    lo, hi = -4.0, 12.5

    def eval_log_tau(log_tau: float) -> tuple[float, float, float]:
        tau_p = math.exp(_clamp(log_tau, lo, hi))
        inv_tau = 1.0 / tau_p
        unit = [1.0 if t <= 0.0 else _poroelastic_unit_decay(t * inv_tau) for t in times]
        g_inf, sse = _project_linear_g_inf(unit, values)
        return sse, g_inf, tau_p

    best_log_tau = _golden_section_1d(lambda x: eval_log_tau(x)[0], lo, hi, n_grid=64, n_iter=45)
    best_f, g_inf, tau_p = eval_log_tau(best_log_tau)
    pred = poroelastic_relaxation(times, g_inf, tau_p)
    aicc, bic = aicc_bic(best_f, n, 2)
    return {
        "model": "Poroelastic_Diffusive",
        "k_params": 2,
        "g_inf": g_inf,
        "tau_poro_s": tau_p,
        "sse": best_f,
        "rmse": math.sqrt(best_f / n),
        "r_squared": _r_squared(values, pred),
        "aicc": aicc,
        "bic": bic,
    }


def fit_all_constitutive_models(times: list[float], values: list[float]) -> dict:
    """Fit SLS, Prony2, KWW, and Poroelastic diffusive models to one normalized relaxation curve."""
    _validate_curve(times, values, min_points=5)
    models = {
        "SLS_Zener": fit_sls_to_curve(times, values),
        "Prony2_GeneralizedMaxwell": fit_prony2_to_curve(times, values),
        "KWW_StretchedExponential": fit_kww_to_curve(times, values),
        "Poroelastic_Diffusive": fit_poroelastic_to_curve(times, values),
    }
    best_aicc = min(
        models.keys(),
        key=lambda k: models[k]["aicc"] if models[k]["aicc"] is not None else float("inf"),
    )
    best_bic = min(models.keys(), key=lambda k: models[k]["bic"])
    return {
        "n_points": len(times),
        "models": models,
        "best_by_aicc": best_aicc,
        "best_by_bic": best_bic,
    }


def _eval_fitted_model(fit: dict, times: list[float]) -> list[float]:
    name = fit["model"]
    if name == "SLS_Zener":
        return sls_relaxation(times, fit["g_inf"], fit["tau_s"])
    if name == "Prony2_GeneralizedMaxwell":
        return prony2_relaxation(times, fit["g_inf"], fit["w1"], fit["tau1_s"], fit["tau2_s"])
    if name == "KWW_StretchedExponential":
        return kww_relaxation(times, fit["g_inf"], fit["tau_s"], fit["beta"])
    if name == "Poroelastic_Diffusive":
        return poroelastic_relaxation(times, fit["g_inf"], fit["tau_poro_s"])
    raise InputError(f"Unknown model name: {name}")


def temporal_block_cv(times: list[float], values: list[float], *, n_blocks: int = 4) -> dict:
    """Contiguous temporal block cross-validation across all 4 constitutive laws."""
    if isinstance(n_blocks, bool) or not isinstance(n_blocks, int) or n_blocks < 2:
        raise InputError(f"n_blocks must be an integer >= 2: {n_blocks!r}")
    min_points = max(n_blocks * 4, 10 if n_blocks == 2 else 8)
    _validate_curve(times, values, min_points=min_points)
    n = len(times)
    # Partition indices into n_blocks contiguous time blocks and verify every fold has >= 5 training points.
    block_edges = [round(i * n / n_blocks) for i in range(n_blocks + 1)]
    for b in range(n_blocks):
        lo, hi = block_edges[b], block_edges[b + 1]
        if hi <= lo:
            raise InputError(f"Temporal block {b} is empty for n={n}, n_blocks={n_blocks}")
        n_train = n - (hi - lo)
        if n_train < 5:
            raise InputError(
                f"Temporal block {b} leaves only {n_train} training points (need >= 5 per fold)"
            )
    per_model_sq_errs: dict[str, list[float]] = {
        "SLS_Zener": [],
        "Prony2_GeneralizedMaxwell": [],
        "KWW_StretchedExponential": [],
        "Poroelastic_Diffusive": [],
    }
    folds: list[dict] = []
    for b in range(n_blocks):
        lo, hi = block_edges[b], block_edges[b + 1]
        test_t = times[lo:hi]
        test_y = values[lo:hi]
        train_t = times[:lo] + times[hi:]
        train_y = values[:lo] + values[hi:]
        fitted = fit_all_constitutive_models(train_t, train_y)["models"]
        fold_rec: dict[str, object] = {
            "block_index": b,
            "t_start_s": test_t[0],
            "t_end_s": test_t[-1],
            "n_test": len(test_t),
        }
        for name, m_fit in fitted.items():
            pred = _eval_fitted_model(m_fit, test_t)
            sq = [(a - b_val) ** 2 for a, b_val in zip(pred, test_y)]
            per_model_sq_errs[name].extend(sq)
            fold_rec[f"rmse_{name}"] = math.sqrt(sum(sq) / len(sq))
        folds.append(fold_rec)

    overall_rmse = {
        name: math.sqrt(sum(errs) / len(errs))
        for name, errs in per_model_sq_errs.items()
    }
    best_cv = min(overall_rmse.keys(), key=lambda k: overall_rmse[k])
    return {
        "n_blocks": n_blocks,
        "overall_cv_rmse": overall_rmse,
        "best_by_temporal_block_cv": best_cv,
        "folds": folds,
    }


def evaluate_hold_window_confound(
    kernel_fn: Callable[[float], float],
    *,
    t_ramp_s: float = 4.0,
    short_hold_s: float = 40.0,
    long_hold_s: float = 1000.0,
    analytic_prony_params: tuple[float, tuple[float, ...], tuple[float, ...]] | None = None,
) -> dict:
    """Compare apparent relaxation half-times on a ``4 s ramp + 40 s hold`` vs ``1,000 s step hold``.

    Computes:
    1. Long-window (``1,000 s`` step) absolute half-time where ``G(t) == 0.5``.
    2. Short-window (``4 s ramp + 40 s hold``) absolute ``sigma(t)/sigma(0) == 0.5`` (often unreached!).
    3. Short-window Guo Eq. (6) windowed half-time where ``P_inf = P(40 s)``.
    4. Short-window unconstrained single-exponential fit ``P_inf + (1 - P_inf) exp(-t/tau_app)`` half-time ``tau_app * ln(2)``.
    """
    t_ramp_f = _validate_finite_float(t_ramp_s, "t_ramp_s", positive=True)
    short_f = _validate_finite_float(short_hold_s, "short_hold_s", positive=True)
    long_f = _validate_finite_float(long_hold_s, "long_hold_s", positive=True)
    short_grid = [short_f * i / 160.0 for i in range(161)]
    long_grid = [long_f * i / 1000.0 for i in range(1001)]

    if analytic_prony_params is not None:
        g_inf, weights, taus = analytic_prony_params
        short_sigma = boltzmann_ramp_hold_analytic_prony(short_grid, t_ramp_f, g_inf, weights, taus)
    else:
        short_sigma = boltzmann_ramp_hold_numerical(
            kernel_fn, short_grid, t_ramp_f, n_subintervals=48, endpoint_power=3
        )
    long_sigma = [kernel_fn(t) for t in long_grid]

    long_abs_t50 = extract_absolute_half_time(long_grid, long_sigma)
    short_abs_t50 = extract_absolute_half_time(short_grid, short_sigma)
    short_win_t50 = extract_window_end_half_time(short_grid, short_sigma)
    short_sls_fit = fit_sls_to_curve(short_grid, short_sigma)
    short_sls_t50 = short_sls_fit["apparent_decay_half_time_s"]

    return {
        "t_ramp_s": t_ramp_f,
        "short_hold_s": short_f,
        "long_hold_s": long_f,
        "short_window_end_normalized_stress": short_sigma[-1],
        "long_window_end_normalized_stress": long_sigma[-1],
        "long_1000s_abs_half_time_s": long_abs_t50,
        "short_40s_abs_half_time_s": short_abs_t50,
        "short_40s_window_end_Pinf_half_time_s": short_win_t50,
        "short_40s_fitted_sls_decay_half_time_s": short_sls_t50,
        "short_40s_fitted_sls_g_inf": short_sls_fit["g_inf"],
        "shift_ratio_long_over_window_end_t50": (
            (long_abs_t50 / short_win_t50) if (long_abs_t50 and short_win_t50) else None
        ),
        "shift_ratio_long_over_fitted_sls_t50": (
            (long_abs_t50 / short_sls_t50) if (long_abs_t50 and short_sls_t50) else None
        ),
    }
