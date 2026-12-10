"""Module 1B: Pure-stdlib viscoelastic & poroelastic niche stress-relaxation mechanics (Decision D29).

Implements four physical stress-relaxation constitutive kernels with explicit
SI units (time in seconds ``s``, length in meters ``m``, diffusivity in ``m^2/s``,
normalized relaxation modulus ``G(t) = sigma(t)/sigma(0)`` dimensionless):

1. **Standard Linear Solid (SLS / Zener)** — single exponential relaxation mode.
2. **2-mode Generalized Maxwell (Prony series)** — two exponential modes plus
   equilibrium elastic modulus (matching Guo et al. 2026 Methods Eq. 5).
3. **Kohlrausch-Williams-Watts (KWW stretched exponential)** — broad continuous
   relaxation spectrum parameterized by stretching exponent ``0 < beta <= 1``.
4. **Poroelastic diffusive relaxation (``tau_poro = L^2 / D``)** — Fickian
   multi-mode spherical/confined fluid-drainage kernel scaled by squared
   drainage length ``L^2`` divided by hydraulic diffusivity ``D``.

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

_PI = math.pi
_PI_SQ = _PI * _PI
_SIX_OVER_PI_SQ = 6.0 / _PI_SQ
_INV_SQRT_PI = 1.0 / math.sqrt(_PI)


def _clamp(value: float, low: float, high: float) -> float:
    return low if value < low else high if value > high else value


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-_clamp(x, -30.0, 30.0)))


def _validate_times(times: list[float]) -> None:
    if not times:
        raise InputError("Time grid must not be empty")
    prev = -1.0
    for t in times:
        if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or t < 0.0:
            raise InputError(f"Time must be finite and non-negative: {t!r}")
        if t < prev:
            raise InputError("Time grid must be monotonically non-decreasing")
        prev = float(t)


def _validate_curve(times: list[float], values: list[float], *, min_points: int = 1) -> None:
    _validate_times(times)
    if len(times) != len(values):
        raise InputError(f"Curve length mismatch: len(times)={len(times)} != len(values)={len(values)}")
    if len(times) < min_points:
        raise InputError(f"Need at least {min_points} timepoints, got {len(times)}")
    for y in values:
        if isinstance(y, bool) or not isinstance(y, (int, float)) or not math.isfinite(y):
            raise InputError(f"Curve value must be finite numeric: {y!r}")


def _r_squared(observed: list[float], predicted: list[float]) -> float | None:
    if not observed or len(observed) != len(predicted):
        return None
    mean_y = sum(observed) / len(observed)
    sst = sum((y - mean_y) ** 2 for y in observed)
    if sst <= 1e-18:
        return None
    sse = sum((y - yhat) ** 2 for y, yhat in zip(observed, predicted))
    return 1.0 - sse / sst


def aicc_bic(sse: float, n: int, k_params: int) -> tuple[float | None, float]:
    """Gaussian MLE AICc and BIC with effective parameter count ``k_eff = k_params + 1``."""
    if n <= 0 or k_params < 0 or not math.isfinite(sse) or sse < 0.0:
        raise InputError(f"Invalid AICc/BIC inputs: sse={sse}, n={n}, k={k_params}")
    k_eff = k_params + 1
    mse = max(sse / n, 1e-18)
    n_log_mse = n * math.log(mse)
    aic = n_log_mse + 2.0 * k_eff
    aicc = (
        aic + (2.0 * k_eff * (k_eff + 1.0)) / (n - k_eff - 1.0)
        if n > k_eff + 1
        else None
    )
    bic = n_log_mse + k_eff * math.log(n)
    return aicc, bic


# ---------------------------------------------------------------------------
# Constitutive relaxation kernels G(t) (G(0) = 1.0)
# ---------------------------------------------------------------------------


def sls_relaxation(times: list[float], g_inf: float, tau_s: float) -> list[float]:
    """Standard Linear Solid (Zener) normalized relaxation modulus ``G(t)``."""
    _validate_times(times)
    if not (0.0 <= g_inf < 1.0) or tau_s <= 0.0 or not (math.isfinite(g_inf) and math.isfinite(tau_s)):
        raise InputError(f"Invalid SLS parameters: g_inf={g_inf}, tau_s={tau_s}")
    amp = 1.0 - g_inf
    return [g_inf + amp * math.exp(-t / tau_s) for t in times]


def prony2_relaxation(
    times: list[float],
    g_inf: float,
    w1: float,
    tau1_s: float,
    tau2_s: float,
) -> list[float]:
    """2-mode Generalized Maxwell (Prony) normalized relaxation modulus ``G(t)``."""
    _validate_times(times)
    w2 = 1.0 - g_inf - w1
    if (
        g_inf < 0.0
        or w1 < 0.0
        or w2 < -1e-12
        or tau1_s <= 0.0
        or tau2_s <= 0.0
        or not all(math.isfinite(v) for v in (g_inf, w1, w2, tau1_s, tau2_s))
    ):
        raise InputError(
            f"Invalid Prony2 parameters: g_inf={g_inf}, w1={w1}, w2={w2}, tau1={tau1_s}, tau2={tau2_s}"
        )
    w2 = max(0.0, w2)
    return [g_inf + w1 * math.exp(-t / tau1_s) + w2 * math.exp(-t / tau2_s) for t in times]


def kww_relaxation(times: list[float], g_inf: float, tau_s: float, beta: float) -> list[float]:
    """Kohlrausch-Williams-Watts stretched exponential relaxation modulus ``G(t)``."""
    _validate_times(times)
    if (
        not (0.0 <= g_inf < 1.0)
        or tau_s <= 0.0
        or not (0.0 < beta <= 1.0)
        or not all(math.isfinite(v) for v in (g_inf, tau_s, beta))
    ):
        raise InputError(f"Invalid KWW parameters: g_inf={g_inf}, tau_s={tau_s}, beta={beta}")
    amp = 1.0 - g_inf
    return [
        1.0 if t <= 0.0 else g_inf + amp * math.exp(-((t / tau_s) ** beta))
        for t in times
    ]


def poroelastic_timescale_s(length_m: float, diffusivity_m2_s: float) -> float:
    """Characteristic poroelastic drainage timescale ``tau_poro = L^2 / D`` [s]."""
    if (
        length_m <= 0.0
        or diffusivity_m2_s <= 0.0
        or not (math.isfinite(length_m) and math.isfinite(diffusivity_m2_s))
    ):
        raise InputError(f"Invalid poroelastic inputs: L={length_m}, D={diffusivity_m2_s}")
    return (length_m * length_m) / diffusivity_m2_s


def poroelastic_scaling_ratio(length_a_m: float, length_b_m: float) -> float:
    """Pure diffusive length-scale ratio ``tau_a / tau_b = (L_a / L_b)^2``."""
    if length_a_m <= 0.0 or length_b_m <= 0.0 or not (math.isfinite(length_a_m) and math.isfinite(length_b_m)):
        raise InputError(f"Invalid lengths for poroelastic ratio: {length_a_m}, {length_b_m}")
    ratio = length_a_m / length_b_m
    return ratio * ratio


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
    *,
    n_modes: int | None = None,
) -> list[float]:
    """Fickian diffusive poroelastic relaxation modulus ``G(t)`` with characteristic time ``tau_poro = L^2 / D``.

    Evaluates the exact spherical/confined diffusive relaxation series:
        ``G(t) = g_inf + (1 - g_inf) * (6 / pi^2) * sum_{n=1..inf} (1/n^2) * exp(-n^2 * pi^2 * t / tau_poro)``.
    When ``n_modes is None`` (default), uses exact Poisson-accelerated summation accurate to
    ``< 1e-14`` for all ``t >= 0`` with ``G(0) = 1.0`` and ``G(inf) = g_inf``. If an explicit
    positive ``n_modes`` is passed, evaluates the first ``n_modes`` terms with exact ``6/pi^2``
    weights (returning ``1.0`` at ``t == 0``).
    """
    _validate_times(times)
    if (
        isinstance(g_inf, bool)
        or isinstance(tau_poro_s, bool)
        or not (0.0 <= g_inf < 1.0)
        or tau_poro_s <= 0.0
        or not (math.isfinite(g_inf) and math.isfinite(tau_poro_s))
    ):
        raise InputError(f"Invalid poroelastic parameters: g_inf={g_inf}, tau_poro={tau_poro_s}")
    if n_modes is not None:
        if isinstance(n_modes, bool) or not isinstance(n_modes, int) or n_modes < 1:
            raise InputError(f"Invalid n_modes: {n_modes!r}")
    amp = 1.0 - g_inf
    inv_tau = 1.0 / tau_poro_s
    if n_modes is None:
        return [1.0 if t <= 0.0 else g_inf + amp * _poroelastic_unit_decay(t * inv_tau) for t in times]
    weights = [_SIX_OVER_PI_SQ / (n * n) for n in range(1, n_modes + 1)]
    rates = [(n * n * _PI_SQ) * inv_tau for n in range(1, n_modes + 1)]
    out: list[float] = []
    for t in times:
        if t <= 0.0:
            out.append(1.0)
        else:
            s = 0.0
            for w, r in zip(weights, rates):
                arg = r * t
                if arg < 700.0:
                    s += w * math.exp(-arg)
            out.append(g_inf + amp * s)
    return out


# ---------------------------------------------------------------------------
# Finite-ramp Boltzmann hereditary convolution (loading ramp + hold)
# ---------------------------------------------------------------------------


def boltzmann_ramp_hold_analytic_prony(
    t_hold_grid: list[float],
    t_ramp_s: float,
    g_inf: float,
    weights: tuple[float, ...],
    taus_s: tuple[float, ...],
    *,
    normalize_to_hold_start: bool = True,
) -> list[float]:
    """Exact analytic Boltzmann hereditary integral for linear ramp ``[0, t_ramp]`` + constant hold.

    For ``G(t) = g_inf + sum_k w_k exp(-t / tau_k)`` and linear strain ramp ``eps(s) = s / t_ramp``
    on ``[0, t_ramp]``, ``eps(s) = 1`` for ``s >= t_ramp``:
        ``sigma(t_ramp + t_hold) = g_inf + sum_k w_k * (tau_k / t_ramp) * (1 - exp(-t_ramp / tau_k)) * exp(-t_hold / tau_k)``.
    """
    _validate_times(t_hold_grid)
    if t_ramp_s <= 0.0 or not math.isfinite(t_ramp_s):
        raise InputError(f"t_ramp_s must be positive finite: {t_ramp_s}")
    if len(weights) != len(taus_s) or not weights:
        raise InputError("weights and taus_s must be non-empty tuples of equal length")
    coeffs = [
        w * (tau / t_ramp_s) * (-math.expm1(-t_ramp_s / tau))
        for w, tau in zip(weights, taus_s)
    ]
    raw = [
        g_inf + sum(c * math.exp(-th / tau) for c, tau in zip(coeffs, taus_s))
        for th in t_hold_grid
    ]
    if not normalize_to_hold_start:
        return raw
    s0 = g_inf + sum(coeffs)
    if s0 <= 1e-15:
        raise InputError("Zero peak stress at end of ramp")
    return [val / s0 for val in raw]


def boltzmann_ramp_hold_numerical(
    kernel_fn: Callable[[float], float],
    t_hold_grid: list[float],
    t_ramp_s: float,
    *,
    n_subintervals: int = 64,
    normalize_to_hold_start: bool = True,
    endpoint_power: int = 1,
) -> list[float]:
    """Composite Simpson's rule Boltzmann hereditary convolution for any relaxation kernel ``G(u)``.

    Evaluates ``sigma_raw(t_hold) = (1 / t_ramp) * int_{t_hold}^{t_hold + t_ramp} G(u) du``.
    When ``endpoint_power > 1`` and ``t_hold == 0``, uses the smooth substitution ``u = t_ramp * s^p``
    (``du = p * t_ramp * s^(p-1) ds``) to eliminate algebraic derivative singularities at ``u -> 0+``
    (such as KWW ``beta < 1`` or poroelastic ``sqrt(u)`` behavior) while preserving ``O(h^4)`` convergence.
    """
    _validate_times(t_hold_grid)
    if isinstance(t_ramp_s, bool) or not isinstance(t_ramp_s, (int, float)) or t_ramp_s <= 0.0 or not math.isfinite(t_ramp_s):
        raise InputError(f"t_ramp_s must be positive finite: {t_ramp_s}")
    if isinstance(n_subintervals, bool) or not isinstance(n_subintervals, int) or n_subintervals < 2 or n_subintervals % 2 != 0:
        raise InputError("n_subintervals must be an even integer >= 2")
    if isinstance(endpoint_power, bool) or not isinstance(endpoint_power, int) or endpoint_power < 1:
        raise InputError(f"endpoint_power must be an integer >= 1: {endpoint_power!r}")

    h = t_ramp_s / n_subintervals
    hs = 1.0 / n_subintervals

    def _avg_on(t_hold: float) -> float:
        if t_hold == 0.0 and endpoint_power > 1:
            p = endpoint_power
            total = float(p) * kernel_fn(t_ramp_s)
            for i in range(1, n_subintervals):
                s = i * hs
                w = 4.0 if (i & 1) else 2.0
                total += w * float(p) * (s ** (p - 1)) * kernel_fn(t_ramp_s * (s ** p))
            return total * hs / 3.0
        total = kernel_fn(t_hold) + kernel_fn(t_hold + t_ramp_s)
        for i in range(1, n_subintervals):
            u = t_hold + i * h
            total += (4.0 if (i & 1) else 2.0) * kernel_fn(u)
        return (total * h / 3.0) / t_ramp_s

    raw = [_avg_on(th) for th in t_hold_grid]
    if not normalize_to_hold_start:
        return raw
    s0 = _avg_on(0.0)
    if s0 <= 1e-15:
        raise InputError("Zero peak stress at end of ramp")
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
    ref = (
        analytic_reference
        if analytic_reference is not None
        else boltzmann_ramp_hold_numerical(
            kernel_fn, t_hold_grid, t_ramp_s, n_subintervals=256, endpoint_power=endpoint_power
        )
    )
    errors: list[dict] = []
    prev_err: float | None = None
    for n_sub in subinterval_counts:
        num = boltzmann_ramp_hold_numerical(
            kernel_fn, t_hold_grid, t_ramp_s, n_subintervals=n_sub, endpoint_power=endpoint_power
        )
        max_err = max(abs(a - b) for a, b in zip(num, ref))
        ratio = (prev_err / max_err) if (prev_err is not None and max_err > 1e-15) else None
        errors.append({
            "n_subintervals": n_sub,
            "step_s": t_ramp_s / n_sub,
            "max_abs_error": max_err,
            "refinement_ratio": ratio,
        })
        prev_err = max_err
    return {
        "t_ramp_s": t_ramp_s,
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
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold):
        raise InputError(f"threshold must be finite numeric: {threshold!r}")
    for i in range(len(times) - 1):
        if sigma[i] >= threshold >= sigma[i + 1]:
            denom = sigma[i] - sigma[i + 1]
            frac = (sigma[i] - threshold) / denom if denom > 1e-15 else 0.0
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


def _nelder_mead(
    fn: Callable[[list[float]], float],
    x0: list[float],
    *,
    step: float = 0.30,
    max_iter: int = 350,
    tol: float = 1e-16,
) -> tuple[list[float], float]:
    n = len(x0)
    simplex = [list(x0)]
    for i in range(n):
        v = list(x0)
        v[i] += step if abs(v[i]) < 1e-4 else step * abs(v[i])
        simplex.append(v)
    fvals = [fn(v) for v in simplex]
    for _ in range(max_iter):
        order = sorted(range(n + 1), key=lambda idx: fvals[idx])
        simplex = [simplex[idx] for idx in order]
        fvals = [fvals[idx] for idx in order]
        if fvals[-1] - fvals[0] <= tol:
            break
        cent = [sum(simplex[i][j] for i in range(n)) / n for j in range(n)]
        xr = [cent[j] + (cent[j] - simplex[-1][j]) for j in range(n)]
        fr = fn(xr)
        if fvals[0] <= fr < fvals[-2]:
            simplex[-1], fvals[-1] = xr, fr
        elif fr < fvals[0]:
            xe = [cent[j] + 2.0 * (xr[j] - cent[j]) for j in range(n)]
            fe = fn(xe)
            if fe < fr:
                simplex[-1], fvals[-1] = xe, fe
            else:
                simplex[-1], fvals[-1] = xr, fr
        else:
            xc = [cent[j] + 0.5 * ((xr[j] if fr < fvals[-1] else simplex[-1][j]) - cent[j]) for j in range(n)]
            fc = fn(xc)
            if fc < min(fr, fvals[-1]):
                simplex[-1], fvals[-1] = xc, fc
            else:
                base = simplex[0]
                for i in range(1, n + 1):
                    simplex[i] = [base[j] + 0.5 * (simplex[i][j] - base[j]) for j in range(n)]
                    fvals[i] = fn(simplex[i])
    return simplex[0], fvals[0]


def fit_sls_to_curve(times: list[float], values: list[float]) -> dict:
    """Fit Standard Linear Solid ``g_inf + (1 - g_inf) * exp(-t / tau_s)``."""
    _validate_curve(times, values, min_points=3)
    n = len(times)

    def obj(p: list[float]) -> float:
        g_inf = _sigmoid(p[0]) * 0.95
        tau = math.exp(_clamp(p[1], -4.0, 9.5))
        amp = 1.0 - g_inf
        return sum((g_inf + amp * math.exp(-t / tau) - y) ** 2 for t, y in zip(times, values))

    best_p, best_f = None, float("inf")
    for start in ([-2.0, 3.0], [-1.0, 5.0], [0.0, 1.5]):
        p, f = _nelder_mead(obj, start, max_iter=260)
        if f < best_f:
            best_p, best_f = p, f
    g_inf = _sigmoid(best_p[0]) * 0.95
    tau = math.exp(_clamp(best_p[1], -4.0, 9.5))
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

    best_p, best_f = None, float("inf")
    for start in ([-2.5, 0.0, 2.5, 5.2], [-2.0, -0.5, 3.5, 5.8], [-1.5, 0.5, 1.5, 4.5]):
        p, f = _nelder_mead(obj, start, max_iter=400)
        if f < best_f:
            best_p, best_f = p, f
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

    best_p, best_f = None, float("inf")
    for start in ([-2.5, 4.8, 0.2], [-2.0, 5.5, 0.5], [-1.5, 3.0, -0.3]):
        p, f = _nelder_mead(obj, start, max_iter=360)
        if f < best_f:
            best_p, best_f = p, f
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


def fit_poroelastic_to_curve(times: list[float], values: list[float], *, n_modes: int | None = None) -> dict:
    """Fit exact Fickian diffusive poroelastic curve ``(g_inf, tau_poro = L^2 / D)``."""
    _validate_curve(times, values, min_points=3)
    if n_modes is not None and (isinstance(n_modes, bool) or not isinstance(n_modes, int) or n_modes < 1):
        raise InputError(f"Invalid n_modes: {n_modes!r}")
    n = len(times)

    if n_modes is None:
        def obj(p: list[float]) -> float:
            g_inf = _sigmoid(p[0]) * 0.95
            tau_p = math.exp(_clamp(p[1], -4.0, 12.5))
            amp = 1.0 - g_inf
            inv_tau = 1.0 / tau_p
            sse = 0.0
            for t, y in zip(times, values):
                pred_val = 1.0 if t <= 0.0 else g_inf + amp * _poroelastic_unit_decay(t * inv_tau)
                diff = pred_val - y
                sse += diff * diff
            return sse
    else:
        weights = [_SIX_OVER_PI_SQ / (k * k) for k in range(1, n_modes + 1)]
        k2_pi2 = [k * k * _PI_SQ for k in range(1, n_modes + 1)]

        def obj(p: list[float]) -> float:
            g_inf = _sigmoid(p[0]) * 0.95
            tau_p = math.exp(_clamp(p[1], -4.0, 12.5))
            amp = 1.0 - g_inf
            inv_tau = 1.0 / tau_p
            sse = 0.0
            for t, y in zip(times, values):
                if t <= 0.0:
                    pred_val = 1.0
                else:
                    s = 0.0
                    scale = t * inv_tau
                    for w, k2 in zip(weights, k2_pi2):
                        arg = k2 * scale
                        if arg < 700.0:
                            s += w * math.exp(-arg)
                    pred_val = g_inf + amp * s
                diff = pred_val - y
                sse += diff * diff
            return sse

    best_p, best_f = None, float("inf")
    for start in ([-2.5, 7.5], [-2.0, 4.5], [-1.5, 0.5], [-1.5, 9.5]):
        p, f = _nelder_mead(obj, start, max_iter=240)
        if f < best_f:
            best_p, best_f = p, f
    g_inf = _sigmoid(best_p[0]) * 0.95
    tau_p = math.exp(_clamp(best_p[1], -4.0, 12.5))
    pred = poroelastic_relaxation(times, g_inf, tau_p, n_modes=n_modes)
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
    _validate_curve(times, values, min_points=max(n_blocks * 4, 8))
    n = len(times)
    # Partition indices into n_blocks contiguous time blocks
    block_edges = [round(i * n / n_blocks) for i in range(n_blocks + 1)]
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
    for name, val in (("t_ramp_s", t_ramp_s), ("short_hold_s", short_hold_s), ("long_hold_s", long_hold_s)):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val <= 0.0:
            raise InputError(f"{name} must be positive finite: {val!r}")
    short_grid = [short_hold_s * i / 160.0 for i in range(161)]
    long_grid = [long_hold_s * i / 1000.0 for i in range(1001)]

    if analytic_prony_params is not None:
        g_inf, weights, taus = analytic_prony_params
        short_sigma = boltzmann_ramp_hold_analytic_prony(short_grid, t_ramp_s, g_inf, weights, taus)
    else:
        short_sigma = boltzmann_ramp_hold_numerical(
            kernel_fn, short_grid, t_ramp_s, n_subintervals=48, endpoint_power=3
        )
    long_sigma = [kernel_fn(t) for t in long_grid]

    long_abs_t50 = extract_absolute_half_time(long_grid, long_sigma)
    short_abs_t50 = extract_absolute_half_time(short_grid, short_sigma)
    short_win_t50 = extract_window_end_half_time(short_grid, short_sigma)
    short_sls_fit = fit_sls_to_curve(short_grid, short_sigma)
    short_sls_t50 = short_sls_fit["apparent_decay_half_time_s"]

    return {
        "t_ramp_s": t_ramp_s,
        "short_hold_s": short_hold_s,
        "long_hold_s": long_hold_s,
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
