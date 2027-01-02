"""Shared pure-stdlib numerical fitting & validation primitives for living D29 modules.

Kept separate from pinned ``src/wombmodels/numerics.py`` so archived T01-T39
SHA-256 pins remain untouched.
"""
from __future__ import annotations

import math
import sys
from typing import Callable

from ..artifacts import InputError

MAX_OBS_MAGNITUDE = 1e100
_GOLDEN_PHI = (math.sqrt(5.0) - 1.0) / 2.0
_LN10 = math.log(10.0)
_DAVENPORT_EXP_HIGH = 12.0
_DAVENPORT_EXP_LOW = -30.0
_DAVENPORT_POW12 = 10.0 ** 12.0


def _davenport_term_and_deriv(ph: float, c_co2: float, pk1: float) -> tuple[float, float]:
    """Evaluate ``c_co2 * 10^(ph - pk1)`` and its derivative with C1 overflow/underflow guards."""
    exp_arg = ph - pk1
    if exp_arg > _DAVENPORT_EXP_HIGH:
        term = c_co2 * _DAVENPORT_POW12 * (1.0 + _LN10 * (exp_arg - _DAVENPORT_EXP_HIGH))
        return term, c_co2 * _DAVENPORT_POW12 * _LN10
    if exp_arg < _DAVENPORT_EXP_LOW:
        return 0.0, 0.0
    term = c_co2 * (10.0 ** exp_arg)
    return term, _LN10 * term


def _solve_davenport_buffer_ph_core(
    c_co2: float,
    target: float,
    ph_r: float,
    beta: float,
    pk1: float,
    tol: float = 1e-13,
    max_iter: int = 80,
    min_ph: float | None = 1.0,
    max_ph: float | None = 13.0,
) -> tuple[float, float]:
    """Unvalidated inner Davenport buffer solver kernel (callers validate inputs first).

    When ``min_ph`` or ``max_ph`` is ``None``, that side of the search bracket is
    unbounded (matching the globally monotone ``F'(pH) >= beta > 0`` contract).
    """
    if c_co2 == 0.0:
        ph0 = ph_r + target / beta
        if min_ph is not None and ph0 < min_ph:
            ph0 = min_ph
        if max_ph is not None and ph0 > max_ph:
            ph0 = max_ph
        if not math.isfinite(ph0):
            raise InputError("Davenport pH root is outside the finite float range")
        return ph0, 0.0

    lo = ph_r - 2.0
    hi = ph_r + 1.0
    if min_ph is not None:
        lo = max(min_ph, min(ph_r, max_ph if max_ph is not None else ph_r) - 2.0)
    if max_ph is not None:
        hi = min(max_ph, max(ph_r, min_ph if min_ph is not None else ph_r) + 1.0)
    if lo >= hi:
        if min_ph is not None:
            lo, hi = min_ph, max_ph if max_ph is not None else min_ph + 1.0
        elif max_ph is not None:
            lo, hi = max_ph - 2.0, max_ph

    t_lo, _ = _davenport_term_and_deriv(lo, c_co2, pk1)
    f_lo = t_lo + beta * (lo - ph_r) - target
    for _ in range(40):
        if f_lo <= 0.0 or (min_ph is not None and lo <= min_ph):
            break
        step_lo = max(2.0, abs(f_lo) / beta)
        trial = max(min_ph, lo - step_lo) if min_ph is not None else lo - step_lo
        term, _ = _davenport_term_and_deriv(trial, c_co2, pk1)
        value = term + beta * (trial - ph_r) - target
        if min_ph is None and not math.isfinite(value):
            # A very small linear slope can overestimate the necessary step.
            # Try geometric growth rather than discarding a finite root.
            trial = lo - max(2.0, abs(lo - ph_r))
            term, _ = _davenport_term_and_deriv(trial, c_co2, pk1)
            value = term + beta * (trial - ph_r) - target
        lo, f_lo = trial, value

    t_hi, _ = _davenport_term_and_deriv(hi, c_co2, pk1)
    f_hi = t_hi + beta * (hi - ph_r) - target
    for _ in range(40):
        if f_hi >= 0.0 or (max_ph is not None and hi >= max_ph):
            break
        step_hi = max(1.0, abs(f_hi) / beta)
        trial = min(max_ph, hi + step_hi) if max_ph is not None else hi + step_hi
        term, _ = _davenport_term_and_deriv(trial, c_co2, pk1)
        value = term + beta * (trial - ph_r) - target
        if max_ph is None and not math.isfinite(value):
            trial = hi + max(1.0, abs(hi - ph_r))
            term, _ = _davenport_term_and_deriv(trial, c_co2, pk1)
            value = term + beta * (trial - ph_r) - target
        hi, f_hi = trial, value

    if not all(map(math.isfinite, (lo, hi, f_lo, f_hi))) or f_lo > 0.0 or f_hi < 0.0:
        lo_str = "-inf" if min_ph is None else str(min_ph)
        hi_str = "+inf" if max_ph is None else str(max_ph)
        raise InputError(
            f"Failed to bracket Davenport pH root within [{lo_str}, {hi_str}] at c_co2={c_co2}"
        )

    ph = _clamp(ph_r, lo, hi)
    resid_scale = max(tol, 1e-12 * max(1.0, abs(target)))
    for _ in range(max_iter):
        term, dterm = _davenport_term_and_deriv(ph, c_co2, pk1)
        f_val = term + beta * (ph - ph_r) - target
        if abs(f_val) <= tol:
            return ph, max(0.0, term)
        if f_val < 0.0:
            lo = ph
        else:
            hi = ph
        df_val = dterm + beta
        cand = ph - f_val / df_val
        if cand == ph:
            # The Newton step is below one ulp of pH, so this is the root. ``ph`` is
            # also the bracket end just moved, and bisecting from here would jump
            # back toward the far end and discard a converged result.
            return ph, max(0.0, term)
        if cand <= lo or cand >= hi or not math.isfinite(cand):
            cand = 0.5 * (lo + hi)
        if abs(cand - ph) <= 1e-14 * max(1.0, abs(ph)):
            term_c, dterm_c = _davenport_term_and_deriv(cand, c_co2, pk1)
            f_c = term_c + beta * (cand - ph_r) - target
            ulp_floor_c = 8.0 * abs(dterm_c + beta) * sys.float_info.epsilon * max(1.0, abs(cand))
            if abs(f_c) <= max(resid_scale, ulp_floor_c):
                return cand, max(0.0, term_c)
        ph = cand

    term_f, dterm_f = _davenport_term_and_deriv(ph, c_co2, pk1)
    f_final = term_f + beta * (ph - ph_r) - target
    final_tol = max(
        1e-11 * max(1.0, abs(target)),
        8.0 * abs(dterm_f + beta) * sys.float_info.epsilon * max(1.0, abs(ph)),
    )
    if not math.isfinite(f_final) or abs(f_final) > final_tol:
        raise InputError(f"Davenport pH Newton failed to converge (residual={f_final:.3e})")
    return ph, max(0.0, term_f)


def solve_davenport_buffer_ph(
    c_co2_mM: float,
    target_hco3_mM: float,
    ph_ref: float,
    beta_mM_per_pH: float,
    pk1_prime: float = 6.10,
    *,
    tol: float = 1e-13,
    max_iter: int = 80,
    min_ph: float | None = 1.0,
    max_ph: float | None = 13.0,
) -> tuple[float, float]:
    """Solve the strictly monotone Davenport buffer equation for ``(pH, hco3_mM)``.

    Residual:
        F(pH) = c_CO2 * 10^(pH - pK1') + beta * (pH - pH_ref) - target_hco3_mM = 0

    Always validates inputs fail-closed. Uses adaptive bracketing optionally clamped
    to ``[min_ph, max_ph]`` (pass ``None`` on either side for unbounded global root
    finding) and safeguarded Newton-bisection. The zero-CO2 limit retains the
    existing convention of clipping the closed-form result to supplied bounds.
    """
    c_co2 = _validate_finite_float(c_co2_mM, "c_co2_mM", nonneg=True, max_abs=1e6)
    target = _validate_finite_float(target_hco3_mM, "target_hco3_mM", max_abs=2e6)
    ph_r = _validate_finite_float(ph_ref, "ph_ref", positive=True, max_abs=14.0)
    beta = _validate_finite_float(beta_mM_per_pH, "beta_mM_per_pH", positive=True, max_abs=1e6)
    pk1 = _validate_finite_float(pk1_prime, "pk1_prime", positive=True, max_abs=14.0)
    tol_f = _validate_finite_float(tol, "tol", positive=True, max_abs=1e-2)
    min_p = None if min_ph is None else _validate_finite_float(min_ph, "min_ph", max_abs=14.0)
    max_p = None if max_ph is None else _validate_finite_float(max_ph, "max_ph", max_abs=14.0)
    if min_p is not None and max_p is not None and max_p <= min_p:
        raise InputError(f"max_ph ({max_p}) must exceed min_ph ({min_p})")
    if isinstance(max_iter, bool) or not isinstance(max_iter, int) or max_iter < 1:
        raise InputError(f"max_iter must be a positive integer: {max_iter!r}")
    return _solve_davenport_buffer_ph_core(c_co2, target, ph_r, beta, pk1, tol_f, max_iter, min_p, max_p)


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


def symmetric_jacobi_eigen(
    matrix: list[list[float]],
    *,
    tol: float = 1e-14,
    max_sweeps: int = 100,
) -> tuple[list[float], list[list[float]]]:
    """Pure-stdlib cyclic/max-pivot Jacobi eigendecomposition for real symmetric matrices.

    Returns ``(eigenvalues, eigenvectors)`` sorted by descending eigenvalue such that
    ``A @ V = V @ diag(eigenvalues)`` where column ``j`` of ``eigenvectors``
    (``[eigenvectors[i][j] for i in range(n)]``) is the unit eigenvector for
    ``eigenvalues[j]``.
    """
    if not isinstance(matrix, (list, tuple)) or not matrix:
        raise InputError("symmetric_jacobi_eigen requires a non-empty square matrix")
    if isinstance(tol, bool) or not isinstance(tol, (int, float)) or not math.isfinite(tol) or tol <= 0.0:
        raise InputError(f"tol must be positive finite: {tol!r}")
    if isinstance(max_sweeps, bool) or not isinstance(max_sweeps, int) or max_sweeps < 1:
        raise InputError(f"max_sweeps must be a positive integer: {max_sweeps!r}")

    n = len(matrix)
    a: list[list[float]] = []
    max_abs = 0.0
    for i, row in enumerate(matrix):
        if not isinstance(row, (list, tuple)) or len(row) != n:
            raise InputError(f"Matrix must be square ({n}x{n}); row {i} has wrong shape")
        parsed_row: list[float] = []
        for j, val in enumerate(row):
            fv = _validate_finite_float(val, f"matrix[{i}][{j}]")
            if abs(fv) > max_abs:
                max_abs = abs(fv)
            parsed_row.append(fv)
        a.append(parsed_row)

    v: list[list[float]] = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    if max_abs == 0.0:
        return [0.0] * n, v

    sym_tol = 1e-10 * max_abs
    for i in range(n):
        for j in range(i + 1, n):
            if abs(a[i][j] - a[j][i]) > sym_tol:
                raise InputError(
                    f"Matrix is not symmetric at ({i},{j}): {a[i][j]} vs {a[j][i]}"
                )
            avg = 0.5 * (a[i][j] + a[j][i])
            a[i][j] = avg
            a[j][i] = avg

    if n == 1:
        return [a[0][0]], v

    max_rotations = max_sweeps * (n * (n - 1) // 2)
    converged = False
    for _ in range(max_rotations + 1):
        p = 0
        q = 1
        max_off = abs(a[0][1])
        for i in range(n):
            row_i = a[i]
            for j in range(i + 1, n):
                val = abs(row_i[j])
                if val > max_off:
                    max_off = val
                    p = i
                    q = j
        diag_scale = max(abs(a[i][i]) for i in range(n))
        ref_scale = diag_scale if diag_scale > max_abs else max_abs
        if max_off <= tol * ref_scale:
            converged = True
            break

        apq = a[p][q]
        if apq == 0.0:
            converged = True
            break
        app = a[p][p]
        aqq = a[q][q]
        tau = (aqq - app) / (2.0 * apq)
        if abs(tau) > 1e8:
            t = 0.5 / tau
        else:
            sign = 1.0 if tau >= 0.0 else -1.0
            t = sign / (abs(tau) + math.hypot(1.0, tau))
        c = 1.0 / math.hypot(1.0, t)
        s = t * c
        rho = s / (1.0 + c)

        a[p][p] = app - t * apq
        a[q][q] = aqq + t * apq
        a[p][q] = 0.0
        a[q][p] = 0.0

        for k in range(n):
            if k == p or k == q:
                continue
            akp = a[k][p]
            akq = a[k][q]
            new_kp = akp - s * (akq + rho * akp)
            new_kq = akq + s * (akp - rho * akq)
            a[k][p] = new_kp
            a[p][k] = new_kp
            a[k][q] = new_kq
            a[q][k] = new_kq

        for k in range(n):
            vkp = v[k][p]
            vkq = v[k][q]
            v[k][p] = vkp - s * (vkq + rho * vkp)
            v[k][q] = vkq + s * (vkp - rho * vkq)

    if not converged:
        raise InputError(f"symmetric_jacobi_eigen did not converge within {max_sweeps} sweeps")

    order = sorted(range(n), key=lambda idx: a[idx][idx], reverse=True)
    eigvals = [a[idx][idx] for idx in order]
    eigvecs = [[v[row_idx][col_idx] for col_idx in order] for row_idx in range(n)]
    return eigvals, eigvecs


def solve_dense_linear(
    matrix: list[list[float]],
    rhs: list[float],
    *,
    pivot_tol: float = 1e-14,
) -> list[float]:
    """Pure-stdlib dense linear solver ``A x = b`` via Gaussian elimination with partial pivoting."""
    if not isinstance(matrix, (list, tuple)) or not matrix:
        raise InputError("solve_dense_linear requires a non-empty square matrix")
    n = len(matrix)
    if not isinstance(rhs, (list, tuple)) or len(rhs) != n:
        raise InputError(f"RHS length mismatch: expected {n}")
    if isinstance(pivot_tol, bool) or not isinstance(pivot_tol, (int, float)) or not math.isfinite(pivot_tol) or pivot_tol <= 0.0:
        raise InputError(f"pivot_tol must be positive finite: {pivot_tol!r}")

    aug: list[list[float]] = []
    scale = 0.0
    for i in range(n):
        row = matrix[i]
        if not isinstance(row, (list, tuple)) or len(row) != n:
            raise InputError(f"Matrix must be square ({n}x{n}); row {i} has wrong shape")
        parsed = [_validate_finite_float(row[j], f"matrix[{i}][{j}]") for j in range(n)]
        for val in parsed:
            if abs(val) > scale:
                scale = abs(val)
        parsed.append(_validate_finite_float(rhs[i], f"rhs[{i}]"))
        aug.append(parsed)

    if scale == 0.0:
        raise InputError("Singular zero matrix in solve_dense_linear")
    min_pivot = pivot_tol * scale
    for col in range(n):
        piv_row = max(range(col, n), key=lambda r: abs(aug[r][col]))
        piv_val = aug[piv_row][col]
        if abs(piv_val) <= min_pivot:
            raise InputError(f"Singular or ill-conditioned linear system at column {col} (pivot={piv_val:.3e})")
        if piv_row != col:
            aug[col], aug[piv_row] = aug[piv_row], aug[col]
        row_c = aug[col]
        inv_piv = 1.0 / piv_val
        for r in range(col + 1, n):
            row_r = aug[r]
            factor = row_r[col] * inv_piv
            if factor == 0.0:
                continue
            row_r[col] = 0.0
            for j in range(col + 1, n + 1):
                row_r[j] -= factor * row_c[j]

    sol = [0.0] * n
    for i in range(n - 1, -1, -1):
        row_i = aug[i]
        acc = row_i[n]
        for j in range(i + 1, n):
            acc -= row_i[j] * sol[j]
        val = acc / row_i[i]
        if not math.isfinite(val):
            raise InputError(f"Non-finite linear solution component at index {i}")
        sol[i] = val
    return sol
