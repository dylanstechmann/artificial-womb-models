"""Shared pure-stdlib numerical fitting & validation primitives for living D29 modules.

Kept separate from pinned ``src/wombmodels/numerics.py`` so archived T01-T39
SHA-256 pins remain untouched.
"""
from __future__ import annotations

import math
from typing import Callable

from ..artifacts import InputError

MAX_OBS_MAGNITUDE = 1e100
_GOLDEN_PHI = (math.sqrt(5.0) - 1.0) / 2.0


def _clamp(value: float, low: float, high: float) -> float:
    return low if value < low else high if value > high else value


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-_clamp(x, -30.0, 30.0)))


def _validate_finite_float(
    value: object,
    name: str,
    *,
    nonneg: bool = False,
    positive: bool = False,
    max_abs: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise InputError(f"{name} must be finite numeric: {value!r}")
    out = float(value)
    if positive and out <= 0.0:
        raise InputError(f"{name} must be positive finite: {value!r}")
    if nonneg and out < 0.0:
        raise InputError(f"{name} must be finite and non-negative: {value!r}")
    if max_abs is not None and abs(out) > max_abs:
        raise InputError(f"{name} exceeds finite magnitude bound ({max_abs:.1e}): {value!r}")
    return out


def _validate_times(
    times: list[float],
    *,
    min_points: int = 1,
    max_abs: float | None = MAX_OBS_MAGNITUDE,
) -> None:
    if not isinstance(times, (list, tuple)) or len(times) < min_points:
        got = len(times) if isinstance(times, (list, tuple)) else type(times).__name__
        raise InputError(f"Time grid must have at least {min_points} points, got {got}")
    prev = -1.0
    for t in times:
        t_f = _validate_finite_float(t, "Time", nonneg=True, max_abs=max_abs)
        if t_f < prev:
            raise InputError("Time grid must be monotonically non-decreasing")
        prev = t_f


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
    if (
        isinstance(sse, bool)
        or not isinstance(sse, (int, float))
        or not math.isfinite(sse)
        or sse < 0.0
        or isinstance(n, bool)
        or not isinstance(n, int)
        or n <= 0
        or isinstance(k_params, bool)
        or not isinstance(k_params, int)
        or k_params < 0
    ):
        raise InputError(f"Invalid AICc/BIC inputs: sse={sse!r}, n={n!r}, k={k_params!r}")
    k_eff = k_params + 1
    mse = max(float(sse) / n, 1e-18)
    n_log_mse = n * math.log(mse)
    aic = n_log_mse + 2.0 * k_eff
    aicc = (
        aic + (2.0 * k_eff * (k_eff + 1.0)) / (n - k_eff - 1.0)
        if n > k_eff + 1
        else None
    )
    bic = n_log_mse + k_eff * math.log(n)
    return aicc, bic


def _safe_eval(fn: Callable[[list[float]], float], x: list[float]) -> float:
    try:
        val = fn(x)
    except OverflowError:
        return float("inf")
    return float(val) if math.isfinite(val) else float("inf")


def _nelder_mead(
    fn: Callable[[list[float]], float],
    x0: list[float],
    *,
    step: float = 0.30,
    max_iter: int = 350,
    tol: float = 1e-14,
) -> tuple[list[float], float]:
    """Deterministic pure-stdlib Nelder-Mead simplex optimizer with scale-invariant tolerance."""
    n = len(x0)
    if n == 0:
        raise InputError("Nelder-Mead requires a non-empty initial parameter vector")
    simplex = [list(x0)]
    for i in range(n):
        v = list(x0)
        v[i] += step if abs(v[i]) < 1e-4 else step * abs(v[i])
        simplex.append(v)
    fvals = [_safe_eval(fn, v) for v in simplex]

    for _ in range(max_iter):
        order = sorted(range(n + 1), key=lambda idx: fvals[idx])
        simplex = [simplex[idx] for idx in order]
        fvals = [fvals[idx] for idx in order]
        if not math.isfinite(fvals[0]):
            break
        if math.isfinite(fvals[-1]) and fvals[-1] - fvals[0] <= max(tol, 1e-12 * abs(fvals[0])):
            break
        centroid = [sum(simplex[i][j] for i in range(n)) / n for j in range(n)]
        xr = [centroid[j] + (centroid[j] - simplex[-1][j]) for j in range(n)]
        fr = _safe_eval(fn, xr)
        if fvals[0] <= fr < fvals[-2]:
            simplex[-1], fvals[-1] = xr, fr
        elif fr < fvals[0]:
            xe = [centroid[j] + 2.0 * (xr[j] - centroid[j]) for j in range(n)]
            fe = _safe_eval(fn, xe)
            if fe < fr:
                simplex[-1], fvals[-1] = xe, fe
            else:
                simplex[-1], fvals[-1] = xr, fr
        else:
            if fr < fvals[-1]:
                xc = [centroid[j] + 0.5 * (xr[j] - centroid[j]) for j in range(n)]
            else:
                xc = [centroid[j] + 0.5 * (simplex[-1][j] - centroid[j]) for j in range(n)]
            fc = _safe_eval(fn, xc)
            if fc < min(fr, fvals[-1]):
                simplex[-1], fvals[-1] = xc, fc
            else:
                base = simplex[0]
                for i in range(1, n + 1):
                    simplex[i] = [base[j] + 0.5 * (simplex[i][j] - base[j]) for j in range(n)]
                    fvals[i] = _safe_eval(fn, simplex[i])
    return simplex[0], fvals[0]


def _multistart_optimize(
    fn: Callable[[list[float]], float],
    starts: list[list[float]],
    *,
    step: float = 0.30,
    max_iter: int = 300,
    tol: float = 1e-14,
    polish: bool = True,
) -> tuple[list[float], float]:
    """Run deterministic multi-start Nelder-Mead and fail closed on non-finite objective."""
    if not starts:
        raise InputError("Optimization requires at least one starting point")
    best_p: list[float] | None = None
    best_f = float("inf")
    for start in starts:
        p, f = _nelder_mead(fn, start, step=step, max_iter=max_iter, tol=tol)
        if math.isfinite(f) and f < best_f:
            best_p, best_f = p, f
    if best_p is None or not math.isfinite(best_f):
        raise InputError("Optimization objective produced non-finite values across all starts")
    if not polish:
        return best_p, best_f
    p_pol, f_pol = _nelder_mead(fn, best_p, step=0.06, max_iter=max(80, max_iter // 2), tol=tol)
    if math.isfinite(f_pol) and f_pol < best_f:
        return p_pol, f_pol
    return best_p, best_f


def _safe_eval_1d(score_fn: Callable[[float], float], x: float) -> float:
    try:
        val = score_fn(x)
    except OverflowError:
        return float("inf")
    return float(val) if math.isfinite(val) else float("inf")


def _golden_section_1d(
    score_fn: Callable[[float], float],
    lo: float,
    hi: float,
    *,
    n_grid: int = 48,
    n_iter: int = 42,
) -> float:
    """Deterministic coarse grid scan + golden-section search on ``[lo, hi]``."""
    if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo or n_grid < 1:
        raise InputError(f"Invalid 1D optimization interval: lo={lo!r}, hi={hi!r}, n_grid={n_grid!r}")
    grid_vals = [lo + (hi - lo) * i / n_grid for i in range(n_grid + 1)]
    grid_scores = [_safe_eval_1d(score_fn, x) for x in grid_vals]
    best_idx = min(range(len(grid_vals)), key=lambda i: grid_scores[i])
    if not math.isfinite(grid_scores[best_idx]):
        raise InputError("1D optimization objective produced non-finite values")
    a = grid_vals[max(0, best_idx - 1)]
    b = grid_vals[min(n_grid, best_idx + 1)]
    c = b - _GOLDEN_PHI * (b - a)
    d = a + _GOLDEN_PHI * (b - a)
    fc = _safe_eval_1d(score_fn, c)
    fd = _safe_eval_1d(score_fn, d)
    for _ in range(n_iter):
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - _GOLDEN_PHI * (b - a)
            fc = _safe_eval_1d(score_fn, c)
        else:
            a, c, fc = c, d, fd
            d = a + _GOLDEN_PHI * (b - a)
            fd = _safe_eval_1d(score_fn, d)
    best_x = 0.5 * (a + b)
    best_s = _safe_eval_1d(score_fn, best_x)
    if grid_scores[best_idx] < best_s:
        return grid_vals[best_idx]
    return best_x
