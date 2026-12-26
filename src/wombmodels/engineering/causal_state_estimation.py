"""Module 3B (G3 / Observability Systems Engineering): Causal State Estimation, EKF/UKF & FIM/CRLB.

Authorized under Decision D29 (living subpackage ``src/wombmodels/engineering/``;
100% Python standard library, zero third-party dependencies). Imports pinned
``T36``/``T37``/``T38`` ovine partial-support fixtures strictly read-only without
modifying any pinned file or ``src/wombmodels/numerics.py``.

Implements:
1. Pure-stdlib dense linear algebra, exact SPD Cholesky decomposition, symmetric
   Jacobi spectral rank/CRLB analysis, and Joseph-form covariance stabilization;
2. Continuous-discrete Extended Kalman Filter (EKF, central-difference or analytic
   Jacobians + Joseph covariance update) and Wan-van der Merwe scaled Unscented
   Kalman Filter (UKF) with per-step sensor-dropout masks, zero-dt seam handling,
   and exact Normalized Innovation Squared (NIS) / synthetic-only NEES tracking;
3. 10-state augmented read-only T37/T38 ovine partial-support dynamics
   ``(Va, Vv, O2_a, O2_v, CO2_a, CO2_v, f_shunt, fouling_scale, r_cer_share, delta_r_u)``
   proving exact 4-regime Fisher Information Matrix (FIM) rank progression
   (``bulk_only = 2/4``, ``bulk_plus_regional_do2 = 3/4``,
   ``bulk_plus_pre_remixing = 3/4``, ``full_combined = 4/4`` with finite CRLB)
   plus 50% sensor-dropout CRLB inflation and seeded Monte Carlo EKF vs UKF
   calibration;
4. Explicit fail-closed dataset eligibility guard rejecting cross-sectional and
   endpoint-only observation tables (e.g., Peers 2024, Usuda 2023, Church 2018,
   Ollivier 2026) from state-estimation trajectories;
5. Real retrospective time-series state-estimation engines for closed-circuit
   ex-vivo human placental perfusion (tracked Eliesen 2024, Mandelbrot 2019;
   opt-in Mathiesen 2020) and fetal Doppler velocity waveforms (opt-in
   Villanueva-Baxarias 2025 ``Dataset_S2.csv``, detecting and preserving exact
   ``dt == 0.0`` duplicate systole/diastole timestamps).

Engineering observability and software estimation benchmark only: establishes no
biological validation, clinical setpoints, physiological targets, protocol
instructions, or procurement authorization. Oracle ground-truth states exist
only in synthetic verification experiments and are never available in deployment.
"""
from __future__ import annotations

import math
import random
import statistics
from typing import Callable, Sequence

from ..artifacts import InputError
from ..physics._fitting import (
    _validate_finite_float,
    solve_dense_linear,
    symmetric_jacobi_eigen,
)
from ._t37_t38_adapter import (
    ALL_OVINE_OBS_CHANNELS,
    EXPECTED_FIM_RANKS,
    OVINE_OBS_SIGMAS,
    SENSOR_REGIME_CHANNELS,
    build_t37_params_from_augmented_state,
    ovine_augmented_observe,
    ovine_augmented_step,
    simulate_ovine_fault_trajectory,
    validate_t38_base_params,
)

STATE_ESTIMATION_CHECK_IDS: tuple[str, ...] = (
    "linear_gaussian_ekf_ukf_exact_kalman_equivalence",
    "fim_rank_progression_2_3_3_4_and_crlb",
    "ekf_ukf_covariance_psd_and_calibration",
    "sensor_dropout_crlb_and_rmse_degradation",
    "cross_sectional_dataset_eligibility_rejection",
    "real_tracked_perfusion_ekf_ukf_convergence",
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

# Known cross-sectional / endpoint-only observation cards tracked in config/observations/
# that must never be fed into longitudinal state estimation.
KNOWN_CROSS_SECTIONAL_CARDS: dict[str, str] = {
    "peers2024-extend-table2-candidate": (
        "Cross-sectional animal-level EXTEND Table 2 summary (baseline/terminal endpoints only; "
        "no within-animal longitudinal time series)."
    ),
    "peers2024-iugr-table2-pilot-candidate": (
        "Cross-sectional IUGR EXTEND pilot Table 2 summary (no longitudinal time series)."
    ),
    "usuda2023-case-table-candidate": (
        "Cross-sectional per-case APT survival/endpoint Table 4 summary (no longitudinal time series)."
    ),
    "usuda2023-terminal-group-candidate": (
        "Terminal group-summary table only (no individual longitudinal time series)."
    ),
    "church2018-ap-lamb3-transition-candidate": (
        "Single-interval support duration and outcome Table 1 summary (no longitudinal time series)."
    ),
    "ollivier2026-aciclovir-antipyrine-perfusion-candidate": (
        "Endpoint-only Table S1 aciclovir/antipyrine ratio table (no longitudinal concentration trajectory)."
    ),
}


# ---------------------------------------------------------------------------
# Pure-stdlib dense matrix algebra & SPD Cholesky
# ---------------------------------------------------------------------------


def eye(n: int) -> list[list[float]]:
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise InputError(f"eye dimension must be positive int, got {n!r}")
    return [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]


def diag(values: Sequence[float]) -> list[list[float]]:
    n = len(values)
    if n < 1:
        raise InputError("diag requires a non-empty sequence")
    vals = [_validate_finite_float(v, f"diag[{i}]") for i, v in enumerate(values)]
    return [[vals[i] if i == j else 0.0 for j in range(n)] for i in range(n)]


def mat_t(a: Sequence[Sequence[float]]) -> list[list[float]]:
    if not a or not a[0]:
        raise InputError("mat_t requires a non-empty matrix")
    rows, cols = len(a), len(a[0])
    return [[float(a[r][c]) for r in range(rows)] for c in range(cols)]


def mat_add(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> list[list[float]]:
    rows, cols = len(a), len(a[0])
    if len(b) != rows or len(b[0]) != cols:
        raise InputError("Matrix shape mismatch in mat_add")
    return [[a[i][j] + b[i][j] for j in range(cols)] for i in range(rows)]


def mat_sub(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> list[list[float]]:
    rows, cols = len(a), len(a[0])
    if len(b) != rows or len(b[0]) != cols:
        raise InputError("Matrix shape mismatch in mat_sub")
    return [[a[i][j] - b[i][j] for j in range(cols)] for i in range(rows)]


def mat_mul(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> list[list[float]]:
    rows_a, cols_a = len(a), len(a[0])
    rows_b, cols_b = len(b), len(b[0])
    if cols_a != rows_b:
        raise InputError(f"Matrix shape mismatch in mat_mul: ({rows_a}x{cols_a}) vs ({rows_b}x{cols_b})")
    out: list[list[float]] = []
    for i in range(rows_a):
        row_i = a[i]
        res_row = [0.0] * cols_b
        for k in range(cols_a):
            aik = row_i[k]
            if aik == 0.0:
                continue
            row_bk = b[k]
            for j in range(cols_b):
                res_row[j] += aik * row_bk[j]
        out.append(res_row)
    return out


def mat_vec(a: Sequence[Sequence[float]], x: Sequence[float]) -> list[float]:
    cols = len(a[0])
    if len(x) != cols:
        raise InputError(f"Matrix-vector shape mismatch: cols={cols}, len(x)={len(x)}")
    return [math.fsum(row[j] * x[j] for j in range(cols)) for row in a]


def symmetrize(a: Sequence[Sequence[float]]) -> list[list[float]]:
    n = len(a)
    return [[0.5 * (a[i][j] + a[j][i]) for j in range(n)] for i in range(n)]


def cholesky_spd(a: Sequence[Sequence[float]], *, jitter: float = 0.0) -> list[list[float]]:
    """Lower-triangular Cholesky factor ``L`` such that ``L @ L.T == A`` (fail-closed on non-SPD)."""
    if not a:
        raise InputError("cholesky_spd requires a non-empty square matrix")
    n = len(a)
    for i, row in enumerate(a):
        if len(row) != n:
            raise InputError(f"cholesky_spd requires square matrix; row {i} has length {len(row)}")
    sym = symmetrize(a)
    if jitter < 0.0 or not math.isfinite(jitter):
        raise InputError(f"jitter must be non-negative finite: {jitter!r}")
    low = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            acc = math.fsum(low[i][k] * low[j][k] for k in range(j))
            if i == j:
                diag_val = sym[i][i] + jitter - acc
                if not math.isfinite(diag_val) or diag_val <= 0.0:
                    raise InputError(
                        f"Matrix is not symmetric positive definite at pivot {i} (diag={diag_val:.3e})"
                    )
                low[i][j] = math.sqrt(diag_val)
            else:
                low[i][j] = (sym[i][j] - acc) / low[j][j]
    return low


def _solve_from_cholesky(low: Sequence[Sequence[float]], b: Sequence[float]) -> list[float]:
    """Solve ``(L L^T) x = b`` using an already computed lower Cholesky factor ``L``."""
    n = len(low)
    if len(b) != n:
        raise InputError(f"RHS length mismatch in _solve_from_cholesky: expected {n}, got {len(b)}")
    y = [0.0] * n
    for i in range(n):
        acc = math.fsum(low[i][k] * y[k] for k in range(i))
        y[i] = (b[i] - acc) / low[i][i]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        acc = math.fsum(low[k][i] * x[k] for k in range(i + 1, n))
        x[i] = (y[i] - acc) / low[i][i]
    return x


def solve_spd_linear(a: Sequence[Sequence[float]], b: Sequence[float]) -> list[float]:
    """Solve ``A x = b`` for SPD ``A`` via Cholesky forward/back substitution."""
    low = cholesky_spd(a)
    return _solve_from_cholesky(low, b)


def invert_symmetric_matrix(a: Sequence[Sequence[float]], *, pivot_tol: float = 1e-14) -> list[list[float]]:
    n = len(a)
    cols: list[list[float]] = []
    for j in range(n):
        e_j = [1.0 if i == j else 0.0 for i in range(n)]
        cols.append(solve_dense_linear(a, e_j, pivot_tol=pivot_tol))
    return symmetrize([[cols[j][i] for j in range(n)] for i in range(n)])


def quadratic_form_inv(s_mat: Sequence[Sequence[float]], vec: Sequence[float]) -> float:
    """Compute ``v^T S^{-1} v`` via SPD Cholesky solve (falling back to dense linear if near-singular)."""
    try:
        sol = solve_spd_linear(s_mat, vec)
    except InputError:
        sol = solve_dense_linear(s_mat, list(vec))
    val = math.fsum(v * w for v, w in zip(vec, sol))
    return max(0.0, val) if val > -1e-12 else val


def min_eigenvalue_symmetric(a: Sequence[Sequence[float]]) -> float:
    eigvals, _ = symmetric_jacobi_eigen(symmetrize(a))
    return min(eigvals)


def _min_eigenvalue_fast(sym: Sequence[Sequence[float]]) -> float:
    """Exact closed-form minimum eigenvalue for ``n <= 2``, Jacobi eigensolve for ``n > 2``."""
    n = len(sym)
    if n == 1:
        return sym[0][0]
    if n == 2:
        a, b, d = sym[0][0], sym[0][1], sym[1][1]
        return 0.5 * ((a + d) - math.hypot(a - d, 2.0 * b))
    eigvals, _ = symmetric_jacobi_eigen(sym)
    return min(eigvals)


def _validate_spd_matrix(
    mat: Sequence[Sequence[float]],
    expected_dim: int | None,
    label: str,
) -> list[list[float]]:
    """Validate row count, every row length, and finiteness *before* symmetrizing and Cholesky."""
    if not mat:
        raise InputError(f"{label} must be a non-empty square matrix")
    n = len(mat)
    if expected_dim is not None and n != expected_dim:
        raise InputError(f"{label} must be {expected_dim}x{expected_dim}; got {n} rows")
    cleaned: list[list[float]] = []
    for i, row in enumerate(mat):
        if len(row) != n:
            raise InputError(f"{label} row {i} has length {len(row)} != expected {n}")
        cleaned.append([_validate_finite_float(v, f"{label}[{i}][{j}]") for j, v in enumerate(row)])
    sym = symmetrize(cleaned)
    cholesky_spd(sym)
    return sym


def _validate_psd_matrix(
    mat: Sequence[Sequence[float]],
    n: int,
    label: str,
) -> list[list[float]]:
    """Validate square shape, finiteness, and PSDness without redundant Jacobi eigensolves."""
    if len(mat) != n:
        raise InputError(f"{label} must be {n}x{n}; got {len(mat)} rows")
    cleaned: list[list[float]] = []
    for i, row in enumerate(mat):
        if len(row) != n:
            raise InputError(f"{label} row {i} has length {len(row)} != expected {n}")
        cleaned.append([_validate_finite_float(v, f"{label}[{i}][{j}]") for j, v in enumerate(row)])
    sym = symmetrize(cleaned)
    is_diag = all(sym[i][j] == 0.0 for i in range(n) for j in range(n) if i != j)
    if is_diag:
        if min(sym[i][i] for i in range(n)) < -1e-12:
            raise InputError(f"{label} must be symmetric positive semidefinite")
        return sym
    if n <= 2:
        if _min_eigenvalue_fast(sym) < -1e-12:
            raise InputError(f"{label} must be symmetric positive semidefinite")
        return sym
    try:
        cholesky_spd(sym)
    except InputError:
        if min_eigenvalue_symmetric(sym) < -1e-12:
            raise InputError(f"{label} must be symmetric positive semidefinite")
    return sym


def _check_cov_psd_step(
    p: Sequence[Sequence[float]],
    compute_min_eigenvalue: bool,
) -> tuple[bool, float | None]:
    if compute_min_eigenvalue:
        min_eig = _min_eigenvalue_fast(p)
        return (min_eig >= -1e-12), min_eig
    try:
        cholesky_spd(p)
        return True, None
    except InputError:
        return (min_eigenvalue_symmetric(p) >= -1e-12), None


def fim_spectral_crlb(
    fim: Sequence[Sequence[float]],
    param_names: Sequence[str],
    *,
    rtol: float = 1e-9,
) -> dict[str, object]:
    """Spectral rank, condition number, nullspace directions, and exact CRLB for symmetric PSD FIM."""
    n = len(fim)
    if len(param_names) != n:
        raise InputError("param_names length must match FIM dimension")
    sym = symmetrize(fim)
    eigvals, eigvecs = symmetric_jacobi_eigen(sym)
    max_eig = max(eigvals) if eigvals else 0.0
    threshold = rtol * max(max_eig, 1.0)
    rank = sum(1 for lam in eigvals if lam > threshold)
    full_rank = rank == n
    min_eig = min(eigvals)
    cond = (max_eig / min_eig) if (full_rank and min_eig > 0.0) else None

    crlb_std: dict[str, float | None]
    if full_rank:
        inv_fim = invert_symmetric_matrix(sym, pivot_tol=1e-14)
        crlb_std = {
            name: math.sqrt(max(0.0, inv_fim[i][i]))
            for i, name in enumerate(param_names)
        }
    else:
        crlb_std = {name: None for name in param_names}

    nullspace_vectors: list[dict[str, float]] = []
    for idx, lam in enumerate(eigvals):
        if lam <= threshold:
            vec = {param_names[r]: round(eigvecs[r][idx], 8) for r in range(n)}
            nullspace_vectors.append(vec)

    return {
        "dimension": n,
        "rank": rank,
        "full_rank": full_rank,
        "eigenvalues": eigvals,
        "max_eigenvalue": max_eig,
        "min_eigenvalue": min_eig,
        "rank_threshold": threshold,
        "condition_number": cond,
        "crlb_std": crlb_std,
        "nullspace_vectors": nullspace_vectors,
    }


def central_diff_jacobian(
    fn: Callable[[list[float]], list[float]],
    x: Sequence[float],
    *,
    eps_rel: float = 1e-6,
    eps_abs: float = 1e-7,
    bounds: Sequence[tuple[float | None, float | None]] | None = None,
    y0: Sequence[float] | None = None,
) -> list[list[float]]:
    """Central-difference Jacobian ``J = df/dx`` with lazy base eval and boundary fallback."""
    x_list = list(x)
    n = len(x_list)
    y0_val: list[float] | None = list(y0) if y0 is not None else None
    m: int | None = len(y0_val) if y0_val is not None else None
    jac: list[list[float]] | None = [[0.0] * n for _ in range(m)] if m is not None else None
    if n == 0:
        if y0_val is None:
            y0_val = fn(x_list)
        return [[] for _ in range(len(y0_val))]
    for j in range(n):
        h = max(eps_abs, eps_rel * abs(x_list[j]))
        lo = bounds[j][0] if bounds is not None else None
        hi = bounds[j][1] if bounds is not None else None
        xp = x_list[j] + h
        xm = x_list[j] - h
        can_plus = hi is None or xp <= hi
        can_minus = lo is None or xm >= lo
        if can_plus and can_minus:
            x_plus = list(x_list)
            x_plus[j] = xp
            x_minus = list(x_list)
            x_minus[j] = xm
            yp = fn(x_plus)
            ym = fn(x_minus)
            if jac is None:
                m = len(yp)
                jac = [[0.0] * n for _ in range(m)]
            inv_2h = 1.0 / (xp - xm)
            for i in range(m):
                jac[i][j] = (yp[i] - ym[i]) * inv_2h
        elif can_plus:
            if y0_val is None:
                y0_val = fn(x_list)
            if jac is None:
                m = len(y0_val)
                jac = [[0.0] * n for _ in range(m)]
            x_plus = list(x_list)
            x_plus[j] = xp
            yp = fn(x_plus)
            inv_h = 1.0 / (xp - x_list[j])
            for i in range(m):
                jac[i][j] = (yp[i] - y0_val[i]) * inv_h
        elif can_minus:
            if y0_val is None:
                y0_val = fn(x_list)
            if jac is None:
                m = len(y0_val)
                jac = [[0.0] * n for _ in range(m)]
            x_minus = list(x_list)
            x_minus[j] = xm
            ym = fn(x_minus)
            inv_h = 1.0 / (x_list[j] - xm)
            for i in range(m):
                jac[i][j] = (y0_val[i] - ym[i]) * inv_h
        else:
            raise InputError(f"Jacobian step {h} infeasible at state index {j} within bounds ({lo}, {hi})")
    return jac if jac is not None else []


# ---------------------------------------------------------------------------
# Continuous-Discrete EKF & Merwe Scaled UKF with Sensor Dropout Masks
# ---------------------------------------------------------------------------


def _validate_state_bounds(
    bounds: Sequence[tuple[float | None, float | None]] | None,
    n: int,
) -> None:
    if bounds is None:
        return
    if len(bounds) != n:
        raise InputError(f"state_bounds length {len(bounds)} != state dimension {n}")
    for i, item in enumerate(bounds):
        if len(item) != 2:
            raise InputError(f"state_bounds[{i}] must be a (lo, hi) 2-tuple")
        lo, hi = item
        if lo is not None:
            _validate_finite_float(lo, f"state_bounds[{i}][0]")
        if hi is not None:
            _validate_finite_float(hi, f"state_bounds[{i}][1]")
        if lo is not None and hi is not None and lo > hi:
            raise InputError(f"state_bounds[{i}] has lo={lo} > hi={hi}")


def _apply_state_bounds_counted(
    x: list[float],
    bounds: Sequence[tuple[float | None, float | None]] | None,
) -> tuple[list[float], int]:
    if bounds is None:
        return list(x), 0
    out = list(x)
    clamps = 0
    for i, (lo, hi) in enumerate(bounds):
        if lo is not None and out[i] < lo:
            out[i] = lo
            clamps += 1
        if hi is not None and out[i] > hi:
            out[i] = hi
            clamps += 1
    return out, clamps


def _apply_state_bounds(
    x: list[float],
    bounds: Sequence[tuple[float | None, float | None]] | None,
) -> list[float]:
    out, _ = _apply_state_bounds_counted(x, bounds)
    return out


def _max_feasible_ray_fraction(
    origin: Sequence[float],
    direction: Sequence[float],
    bounds: Sequence[tuple[float | None, float | None]],
) -> float:
    """Largest ``rho in [0, 1]`` such that ``origin + rho * direction`` lies within ``bounds``."""
    rho = 1.0
    for i, (lo, hi) in enumerate(bounds):
        di = direction[i]
        if di > 0.0 and hi is not None:
            if origin[i] + rho * di > hi:
                rho = min(rho, max(0.0, (hi - origin[i]) / di))
        elif di < 0.0 and lo is not None:
            if origin[i] + rho * di < lo:
                rho = min(rho, max(0.0, (lo - origin[i]) / di))
    return rho


def _eval_sigma_points_boundary_safe(
    mean: list[float],
    sigmas_raw: list[list[float]],
    eval_fn: Callable[[list[float]], list[float]],
    expected_dim: int,
    state_bounds: Sequence[tuple[float | None, float | None]] | None,
    label: str,
) -> tuple[list[list[float]], int, int]:
    """Evaluate ``eval_fn`` on sigma points without stepping outside ``state_bounds``.

    When a sigma ray ``mean + d`` leaves ``state_bounds``, evaluates strictly inside
    the feasible box at ``mean + rho * d`` and linearly rescales the directional
    secant ``(f(mean + rho * d) - f(mean)) / rho`` (or reflects the opposite interior
    ray when ``mean`` lies on a face). At a box corner where both ``rho_fwd <= 1e-6``
    and ``rho_opp <= 1e-6``, decomposes ``d = d_pos - d_neg`` into forward-feasible
    and opposite-feasible interior sub-rays and evaluates
    ``y0 + (y1 - y0) / r1 - (y2 - y0) / r2``, falling back to ``y0`` only when no
    sub-ray is feasible (e.g. ``lo == hi``).

    Returns ``(outputs, ray_secant_evals, degenerate_fallbacks)``.
    """
    def _checked(pt: list[float]) -> list[float]:
        out = eval_fn(pt)
        if len(out) != expected_dim:
            raise InputError(f"{label} returned length {len(out)} != expected {expected_dim}")
        return [_validate_finite_float(v, f"{label}[{i}]") for i, v in enumerate(out)]

    y0 = _checked(mean)
    if state_bounds is None:
        return [y0] + [_checked(pt) for pt in sigmas_raw[1:]], 0, 0

    n = len(mean)
    results: list[list[float]] = [y0]
    ray_secant_evals = 0
    degenerate_fallbacks = 0
    for pt in sigmas_raw[1:]:
        d = [pt[i] - mean[i] for i in range(n)]
        rho_fwd = _max_feasible_ray_fraction(mean, d, state_bounds)
        if rho_fwd >= 1.0 - 1e-12:
            results.append(_checked(_apply_state_bounds(pt, state_bounds)))
        elif rho_fwd > 1e-6:
            pt_in = _apply_state_bounds([mean[i] + rho_fwd * d[i] for i in range(n)], state_bounds)
            y_in = _checked(pt_in)
            inv_rho = 1.0 / rho_fwd
            results.append([y0[m] + (y_in[m] - y0[m]) * inv_rho for m in range(expected_dim)])
            ray_secant_evals += 1
        else:
            d_opp = [-di for di in d]
            rho_opp = _max_feasible_ray_fraction(mean, d_opp, state_bounds)
            if rho_opp > 1e-6:
                pt_opp = _apply_state_bounds([mean[i] + rho_opp * d_opp[i] for i in range(n)], state_bounds)
                y_opp = _checked(pt_opp)
                inv_rho = 1.0 / rho_opp
                results.append([y0[m] - (y_opp[m] - y0[m]) * inv_rho for m in range(expected_dim)])
                ray_secant_evals += 1
            else:
                # Box-corner decomposition: partition d = d_pos - d_neg so both sub-rays move strictly inward
                d_pos = [0.0] * n
                d_neg = [0.0] * n
                for i in range(n):
                    di = d[i]
                    if di == 0.0:
                        continue
                    lo, hi = state_bounds[i]
                    if lo is not None and hi is not None and lo == hi:
                        continue
                    if di > 0.0:
                        fwd_room = math.inf if hi is None else max(0.0, (hi - mean[i]) / di)
                        opp_room = math.inf if lo is None else max(0.0, (mean[i] - lo) / di)
                    else:
                        fwd_room = math.inf if lo is None else max(0.0, (lo - mean[i]) / di)
                        opp_room = math.inf if hi is None else max(0.0, (mean[i] - hi) / di)
                    if fwd_room > 1e-6:
                        d_pos[i] = di
                    elif opp_room > 1e-6:
                        d_neg[i] = -di
                y_est = list(y0)
                used_any = False
                if any(v != 0.0 for v in d_pos):
                    r1 = _max_feasible_ray_fraction(mean, d_pos, state_bounds)
                    if r1 > 1e-6:
                        pt_pos = _apply_state_bounds([mean[i] + r1 * d_pos[i] for i in range(n)], state_bounds)
                        y1 = _checked(pt_pos)
                        inv_r1 = 1.0 / r1
                        for m in range(expected_dim):
                            y_est[m] += (y1[m] - y0[m]) * inv_r1
                        ray_secant_evals += 1
                        used_any = True
                if any(v != 0.0 for v in d_neg):
                    r2 = _max_feasible_ray_fraction(mean, d_neg, state_bounds)
                    if r2 > 1e-6:
                        pt_neg = _apply_state_bounds([mean[i] + r2 * d_neg[i] for i in range(n)], state_bounds)
                        y2 = _checked(pt_neg)
                        inv_r2 = 1.0 / r2
                        for m in range(expected_dim):
                            y_est[m] -= (y2[m] - y0[m]) * inv_r2
                        ray_secant_evals += 1
                        used_any = True
                if not used_any:
                    degenerate_fallbacks += 1
                results.append(y_est)
    return results, ray_secant_evals, degenerate_fallbacks


def _resolve_active_indices(
    obs: Sequence[float | None] | None,
    mask: Sequence[bool] | None,
    m_full: int,
) -> tuple[list[int], list[float]]:
    if obs is None:
        return [], []
    if len(obs) != m_full:
        raise InputError(f"Observation vector length {len(obs)} != expected {m_full}")
    if mask is not None and len(mask) != m_full:
        raise InputError(f"Observation mask length {len(mask)} != expected {m_full}")
    active_idx: list[int] = []
    y_act: list[float] = []
    for i in range(m_full):
        if mask is not None and not mask[i]:
            continue
        val = obs[i]
        if val is None:
            continue
        active_idx.append(i)
        y_act.append(_validate_finite_float(val, f"obs[{i}]"))
    return active_idx, y_act


def _submatrix(mat: Sequence[Sequence[float]], rows: Sequence[int], cols: Sequence[int]) -> list[list[float]]:
    return [[mat[r][c] for c in cols] for r in rows]


def _resolve_q(
    q_spec: list[list[float]] | Callable[[float, int], list[list[float]]],
    q_fixed: list[list[float]] | None,
    dt: float,
    step_idx: int,
    n: int,
) -> list[list[float]]:
    if q_fixed is not None:
        return q_fixed
    return _validate_psd_matrix(q_spec(dt, step_idx), n, f"Process noise Q at step {step_idx}")


def _prepare_filter_inputs(
    *,
    times: Sequence[float],
    observations: Sequence[Sequence[float | None] | None],
    x0: Sequence[float],
    p0: Sequence[Sequence[float]],
    q_cov: list[list[float]] | Callable[[float, int], list[list[float]]],
    r_cov: Sequence[Sequence[float]],
    obs_masks: Sequence[Sequence[bool] | None] | None,
    true_states: Sequence[Sequence[float]] | None,
    state_bounds: Sequence[tuple[float | None, float | None]] | None,
) -> tuple[int, int, int, list[float], int, list[list[float]], list[list[float]], list[list[float]] | None]:
    n_steps = len(times)
    if n_steps < 1 or len(observations) != n_steps:
        raise InputError("times and observations must have equal length >= 1")
    if obs_masks is not None and len(obs_masks) != n_steps:
        raise InputError("obs_masks length must match times")
    if true_states is not None and len(true_states) != n_steps:
        raise InputError("true_states length must match times")
    x_raw = [_validate_finite_float(v, f"x0[{i}]") for i, v in enumerate(x0)]
    n = len(x_raw)
    _validate_state_bounds(state_bounds, n)
    x, init_clamps = _apply_state_bounds_counted(x_raw, state_bounds)
    _validate_finite_float(times[0], "times[0]")
    p = _validate_spd_matrix(p0, n, "p0")
    r_mat = _validate_spd_matrix(r_cov, None, "r_cov")
    q_fixed = None if callable(q_cov) else _validate_psd_matrix(q_cov, n, "Process noise Q")
    return n_steps, n, len(r_mat), x, init_clamps, p, r_mat, q_fixed


def _finalize_filter_result(
    *,
    filter_kind: str,
    n: int,
    states_est: list[list[float]],
    covs_est: list[list[list[float]]],
    nis_values: list[float | None],
    nis_dofs: list[int],
    nees_values: list[float | None],
    has_true_states: bool,
    all_cov_psd: bool,
    min_eigs: list[float],
    compute_min_eigenvalue: bool,
    zero_dt_count: int,
    dropout_steps: int,
    state_bound_clamps: int,
    cholesky_jitter_fallbacks: int,
    sigma_ray_secant_evals: int,
    sigma_degenerate_fallbacks: int,
) -> dict[str, object]:
    valid_nis = [(v, d) for v, d in zip(nis_values, nis_dofs) if v is not None and d > 0]
    total_nis = sum(v for v, _ in valid_nis)
    total_nis_dof = sum(d for _, d in valid_nis)
    valid_nees = [v for v in nees_values if v is not None]
    return {
        "filter_kind": filter_kind,
        "oracle_ground_truth_available_in_deployment": False,
        "states": states_est,
        "covariances": covs_est,
        "nis_series": nis_values,
        "nis_dofs": nis_dofs,
        "nees_series": nees_values if has_true_states else None,
        "mean_nis": (total_nis / len(valid_nis)) if valid_nis else None,
        "mean_nis_per_dof": (total_nis / total_nis_dof) if total_nis_dof > 0 else None,
        "mean_nees": (sum(valid_nees) / len(valid_nees)) if valid_nees else None,
        "mean_nees_per_dof": (sum(valid_nees) / (len(valid_nees) * n)) if valid_nees else None,
        "all_cov_psd": all_cov_psd,
        "min_cov_eigenvalue": min(min_eigs) if (compute_min_eigenvalue and min_eigs) else None,
        "zero_dt_steps": zero_dt_count,
        "dropout_or_partial_steps": dropout_steps,
        "state_bound_clamps": state_bound_clamps,
        "cholesky_jitter_fallbacks": cholesky_jitter_fallbacks,
        "sigma_ray_secant_evals": sigma_ray_secant_evals,
        "sigma_degenerate_fallbacks": sigma_degenerate_fallbacks,
    }


def run_continuous_discrete_ekf(
    *,
    times: Sequence[float],
    observations: Sequence[Sequence[float | None] | None],
    x0: Sequence[float],
    p0: Sequence[Sequence[float]],
    q_cov: list[list[float]] | Callable[[float, int], list[list[float]]],
    r_cov: Sequence[Sequence[float]],
    f_step: Callable[[list[float], float, int], list[float]],
    h_obs: Callable[[list[float], int], list[float]],
    f_jac: Callable[[list[float], float, int], list[list[float]]] | None = None,
    h_jac: Callable[[list[float], int], list[list[float]]] | None = None,
    obs_masks: Sequence[Sequence[bool] | None] | None = None,
    true_states: Sequence[Sequence[float]] | None = None,
    state_bounds: Sequence[tuple[float | None, float | None]] | None = None,
    compute_min_eigenvalue: bool = True,
    store_cov_history: bool = True,
    _step1_pred_cache: dict[tuple, tuple[list[float], list[list[float]], int]] | None = None,
) -> dict[str, object]:
    """Continuous-discrete EKF with Joseph-form covariance update and sensor-dropout masks."""
    n_steps, n, m_full, x, state_bound_clamps, p, r_mat, q_fixed = _prepare_filter_inputs(
        times=times,
        observations=observations,
        x0=x0,
        p0=p0,
        q_cov=q_cov,
        r_cov=r_cov,
        obs_masks=obs_masks,
        true_states=true_states,
        state_bounds=state_bounds,
    )

    eye_n = eye(n)
    states_est: list[list[float]] = []
    covs_est: list[list[list[float]]] = []
    nis_values: list[float | None] = []
    nis_dofs: list[int] = []
    nees_values: list[float | None] = []
    min_eigs: list[float] = []
    all_cov_psd = True
    zero_dt_count = 0
    dropout_steps = 0

    for k in range(n_steps):
        if k > 0:
            t_cur = _validate_finite_float(times[k], f"times[{k}]")
            t_prev = _validate_finite_float(times[k - 1], f"times[{k - 1}]")
            dt = t_cur - t_prev
            if not math.isfinite(dt) or dt < 0.0:
                raise InputError(f"Non-monotonic timestamp at index {k}: dt={dt}")
            if dt == 0.0:
                zero_dt_count += 1
            else:
                # Single-call invariant: f_step, q_cov, and state_bounds are fixed within one call.
                cache_key = (
                    (n, tuple(x), tuple(tuple(row) for row in p), dt)
                    if (k == 1 and _step1_pred_cache is not None)
                    else None
                )
                if cache_key is not None and cache_key in _step1_pred_cache:
                    x_cached, p_cached, c_clamps = _step1_pred_cache[cache_key]
                    x = list(x_cached)
                    p = [list(row) for row in p_cached]
                    state_bound_clamps += c_clamps
                else:
                    x_next_raw = f_step(x, dt, k)
                    if len(x_next_raw) != n:
                        raise InputError(f"f_step returned length {len(x_next_raw)} != {n}")
                    x_next = [_validate_finite_float(v, f"f_step[{i}]") for i, v in enumerate(x_next_raw)]
                    f_mat = (
                        f_jac(x, dt, k)
                        if f_jac is not None
                        else central_diff_jacobian(
                            lambda s: f_step(s, dt, k), x, bounds=state_bounds, y0=x_next
                        )
                    )
                    x, pred_clamps = _apply_state_bounds_counted(x_next, state_bounds)
                    state_bound_clamps += pred_clamps
                    q_k = _resolve_q(q_cov, q_fixed, dt, k, n)
                    p = symmetrize(mat_add(mat_mul(mat_mul(f_mat, p), mat_t(f_mat)), q_k))
                    if cache_key is not None and _step1_pred_cache is not None:
                        _step1_pred_cache[cache_key] = (list(x), [list(row) for row in p], pred_clamps)

        do_update = k > 0
        mask_k = obs_masks[k] if obs_masks is not None else None
        active_idx, y_act = _resolve_active_indices(observations[k], mask_k, m_full) if do_update else ([], [])
        if do_update and len(active_idx) < m_full:
            dropout_steps += 1

        if active_idx:
            y_pred_full = h_obs(x, k)
            if len(y_pred_full) != m_full:
                raise InputError(f"h_obs returned length {len(y_pred_full)} != {m_full}")
            y_pred = [_validate_finite_float(y_pred_full[i], f"h_obs[{i}]") for i in active_idx]
            innov = [ya - yp for ya, yp in zip(y_act, y_pred)]
            y0_hint = y_pred if len(active_idx) == m_full else None
            h_full = (
                h_jac(x, k)
                if h_jac is not None
                else central_diff_jacobian(lambda s: h_obs(s, k), x, bounds=state_bounds, y0=y0_hint)
            )
            h_act = [h_full[i] for i in active_idx]
            r_act = _submatrix(r_mat, active_idx, active_idx)
            ph_t = mat_mul(p, mat_t(h_act))
            s_mat = symmetrize(mat_add(mat_mul(h_act, ph_t), r_act))
            # Factorize S once per step for both Kalman gain K = P H^T S^{-1} and NIS
            low_s = cholesky_spd(s_mat)
            k_gain = [_solve_from_cholesky(low_s, ph_t[row_i]) for row_i in range(n)]
            dx = mat_vec(k_gain, innov)
            x, upd_clamps = _apply_state_bounds_counted([xi + dxi for xi, dxi in zip(x, dx)], state_bounds)
            state_bound_clamps += upd_clamps
            # Joseph-form covariance stabilization: (I - K H) P (I - K H)^T + K R K^T
            i_kh = mat_sub(eye_n, mat_mul(k_gain, h_act))
            p = symmetrize(
                mat_add(
                    mat_mul(mat_mul(i_kh, p), mat_t(i_kh)),
                    mat_mul(mat_mul(k_gain, r_act), mat_t(k_gain)),
                )
            )
            sol_innov = _solve_from_cholesky(low_s, innov)
            nis_raw = math.fsum(v * w for v, w in zip(innov, sol_innov))
            nis_k = max(0.0, nis_raw) if nis_raw > -1e-12 else nis_raw
            nis_values.append(nis_k)
            nis_dofs.append(len(active_idx))
        else:
            nis_values.append(None)
            nis_dofs.append(0)

        step_psd, min_eig = _check_cov_psd_step(p, compute_min_eigenvalue)
        all_cov_psd = all_cov_psd and step_psd
        if min_eig is not None:
            min_eigs.append(min_eig)
        states_est.append(list(x))
        if store_cov_history:
            covs_est.append([list(row) for row in p])
        if true_states is not None:
            if len(true_states[k]) != n:
                raise InputError(f"true_states[{k}] length {len(true_states[k])} != {n}")
            err = [xi - _validate_finite_float(ti, f"true_states[{k}][{i}]") for i, (xi, ti) in enumerate(zip(x, true_states[k]))]
            nees_values.append(quadratic_form_inv(p, err))

    if not store_cov_history:
        covs_est = [[list(row) for row in p]]
    return _finalize_filter_result(
        filter_kind="continuous_discrete_ekf",
        n=n,
        states_est=states_est,
        covs_est=covs_est,
        nis_values=nis_values,
        nis_dofs=nis_dofs,
        nees_values=nees_values,
        has_true_states=true_states is not None,
        all_cov_psd=all_cov_psd,
        min_eigs=min_eigs,
        compute_min_eigenvalue=compute_min_eigenvalue,
        zero_dt_count=zero_dt_count,
        dropout_steps=dropout_steps,
        state_bound_clamps=state_bound_clamps,
        cholesky_jitter_fallbacks=0,
        sigma_ray_secant_evals=0,
        sigma_degenerate_fallbacks=0,
    )


def run_continuous_discrete_ukf(
    *,
    times: Sequence[float],
    observations: Sequence[Sequence[float | None] | None],
    x0: Sequence[float],
    p0: Sequence[Sequence[float]],
    q_cov: list[list[float]] | Callable[[float, int], list[list[float]]],
    r_cov: Sequence[Sequence[float]],
    f_step: Callable[[list[float], float, int], list[float]],
    h_obs: Callable[[list[float], int], list[float]],
    obs_masks: Sequence[Sequence[bool] | None] | None = None,
    true_states: Sequence[Sequence[float]] | None = None,
    state_bounds: Sequence[tuple[float | None, float | None]] | None = None,
    alpha: float = 1.0,
    beta: float = 0.0,
    kappa: float = 1.0,
    compute_min_eigenvalue: bool = True,
    store_cov_history: bool = True,
    _step1_pred_cache: dict[tuple, tuple[list[float], list[list[float]], int, int, int, int]] | None = None,
) -> dict[str, object]:
    """Continuous-discrete positive-weight scaled UKF (Julier-Uhlmann / Merwe) with dropout masks.

    Default ``alpha=1.0, beta=0.0, kappa=1.0`` ensures ``W_m[s] == W_c[s] > 0`` for all
    ``2n + 1`` sigma points; negative ``W_c`` weights are rejected fail-closed so the
    positive-weighted joint-covariance Schur complement guarantees strictly SPD updates.
    """
    n_steps, n, m_full, x, state_bound_clamps, p, r_mat, q_fixed = _prepare_filter_inputs(
        times=times,
        observations=observations,
        x0=x0,
        p0=p0,
        q_cov=q_cov,
        r_cov=r_cov,
        obs_masks=obs_masks,
        true_states=true_states,
        state_bounds=state_bounds,
    )

    alpha_f = _validate_finite_float(alpha, "ukf alpha", positive=True)
    beta_f = _validate_finite_float(beta, "ukf beta", nonneg=True)
    kappa_f = _validate_finite_float(kappa, "ukf kappa")
    lam = (alpha_f * alpha_f) * (n + kappa_f) - n
    scale_denom = n + lam
    if not (math.isfinite(lam) and math.isfinite(scale_denom) and scale_denom > 0.0):
        raise InputError(f"Invalid UKF scaling n + lambda = {scale_denom} (lambda={lam})")
    gamma = math.sqrt(scale_denom)
    if not math.isfinite(gamma):
        raise InputError(f"Non-finite UKF sigma spread gamma = {gamma}")

    n_sigma = 2 * n + 1
    wm = [lam / scale_denom] + [0.5 / scale_denom] * (2 * n)
    wc = [lam / scale_denom + (1.0 - alpha_f * alpha_f + beta_f)] + [0.5 / scale_denom] * (2 * n)
    if not all(math.isfinite(w) for w in wm):
        raise InputError("Non-finite UKF mean weights wm are rejected fail-closed")
    if any(not math.isfinite(w) or w < 0.0 for w in wc):
        raise InputError(
            "Non-finite or negative UKF covariance weights wc are rejected fail-closed; "
            "choose alpha/beta/kappa so all wc are finite and >= 0 for strictly SPD updates"
        )

    cholesky_jitter_fallbacks = 0
    sigma_ray_secant_evals = 0
    sigma_degenerate_fallbacks = 0

    def _sigma_points_raw(mean: list[float], cov: list[list[float]]) -> list[list[float]]:
        """Unclamped sigma points ``mean ± gamma * L_j`` preserving exact ``sum wc dx dx^T == cov``."""
        nonlocal cholesky_jitter_fallbacks
        try:
            low = cholesky_spd(cov)
        except InputError:
            # Tiny symmetric diagonal stabilization only if floating-point rounding dips <= 0
            cholesky_jitter_fallbacks += 1
            trace_scale = max(sum(cov[i][i] for i in range(n)) / n, 1.0)
            low = cholesky_spd(cov, jitter=1e-12 * trace_scale)
        pts: list[list[float]] = [list(mean)]
        for j in range(n):
            col = [gamma * low[i][j] for i in range(n)]
            pts.append([mean[i] + col[i] for i in range(n)])
        for j in range(n):
            col = [gamma * low[i][j] for i in range(n)]
            pts.append([mean[i] - col[i] for i in range(n)])
        return pts

    states_est: list[list[float]] = []
    covs_est: list[list[list[float]]] = []
    nis_values: list[float | None] = []
    nis_dofs: list[int] = []
    nees_values: list[float | None] = []
    min_eigs: list[float] = []
    all_cov_psd = True
    zero_dt_count = 0
    dropout_steps = 0

    for k in range(n_steps):
        if k > 0:
            t_cur = _validate_finite_float(times[k], f"times[{k}]")
            t_prev = _validate_finite_float(times[k - 1], f"times[{k - 1}]")
            dt = t_cur - t_prev
            if not math.isfinite(dt) or dt < 0.0:
                raise InputError(f"Non-monotonic timestamp at index {k}: dt={dt}")
            if dt == 0.0:
                zero_dt_count += 1
            else:
                # Single-call invariant: f_step, q_cov, state_bounds, and UKF weights are fixed within one call.
                cache_key = (
                    (n, tuple(x), tuple(tuple(row) for row in p), dt)
                    if (k == 1 and _step1_pred_cache is not None)
                    else None
                )
                if cache_key is not None and cache_key in _step1_pred_cache:
                    x_cached, p_cached, c_clamps, c_jitter, c_secant, c_degen = _step1_pred_cache[cache_key]
                    x = list(x_cached)
                    p = [list(row) for row in p_cached]
                    state_bound_clamps += c_clamps
                    cholesky_jitter_fallbacks += c_jitter
                    sigma_ray_secant_evals += c_secant
                    sigma_degenerate_fallbacks += c_degen
                else:
                    jitter_before = cholesky_jitter_fallbacks
                    sigmas_raw = _sigma_points_raw(x, p)
                    prop, pred_secant, pred_degen = _eval_sigma_points_boundary_safe(
                        x,
                        sigmas_raw,
                        lambda pt: f_step(pt, dt, k),
                        n,
                        state_bounds,
                        "f_step",
                    )
                    sigma_ray_secant_evals += pred_secant
                    sigma_degenerate_fallbacks += pred_degen
                    x_bar_raw = [math.fsum(wm[s] * prop[s][i] for s in range(n_sigma)) for i in range(n)]
                    q_k = _resolve_q(q_cov, q_fixed, dt, k, n)
                    p_bar = [[q_k[i][j] for j in range(n)] for i in range(n)]
                    for s in range(n_sigma):
                        dx_s = [prop[s][i] - x_bar_raw[i] for i in range(n)]
                        w_cs = wc[s]
                        for i in range(n):
                            w_dxi = w_cs * dx_s[i]
                            for j in range(n):
                                p_bar[i][j] += w_dxi * dx_s[j]
                    x, pred_clamps = _apply_state_bounds_counted(x_bar_raw, state_bounds)
                    state_bound_clamps += pred_clamps
                    p = symmetrize(p_bar)
                    if cache_key is not None and _step1_pred_cache is not None:
                        _step1_pred_cache[cache_key] = (
                            list(x),
                            [list(row) for row in p],
                            pred_clamps,
                            cholesky_jitter_fallbacks - jitter_before,
                            pred_secant,
                            pred_degen,
                        )

        do_update = k > 0
        mask_k = obs_masks[k] if obs_masks is not None else None
        active_idx, y_act = _resolve_active_indices(observations[k], mask_k, m_full) if do_update else ([], [])
        if do_update and len(active_idx) < m_full:
            dropout_steps += 1

        if active_idx:
            m_act = len(active_idx)
            sigmas_u = _sigma_points_raw(x, p)

            def _h_active(pt: list[float]) -> list[float]:
                y_full = h_obs(pt, k)
                if len(y_full) != m_full:
                    raise InputError(f"h_obs returned length {len(y_full)} != {m_full}")
                return [y_full[idx] for idx in active_idx]

            z_pts, obs_secant, obs_degen = _eval_sigma_points_boundary_safe(
                x,
                sigmas_u,
                _h_active,
                m_act,
                state_bounds,
                "h_obs",
            )
            sigma_ray_secant_evals += obs_secant
            sigma_degenerate_fallbacks += obs_degen
            z_bar = [math.fsum(wm[s] * z_pts[s][i] for s in range(n_sigma)) for i in range(m_act)]
            r_act = _submatrix(r_mat, active_idx, active_idx)
            s_mat = [[r_act[i][j] for j in range(m_act)] for i in range(m_act)]
            p_xz = [[0.0] * m_act for _ in range(n)]
            for s in range(n_sigma):
                dx_s = [sigmas_u[s][i] - x[i] for i in range(n)]
                dz_s = [z_pts[s][i] - z_bar[i] for i in range(m_act)]
                w_cs = wc[s]
                for i in range(m_act):
                    w_dzi = w_cs * dz_s[i]
                    for j in range(m_act):
                        s_mat[i][j] += w_dzi * dz_s[j]
                for i in range(n):
                    w_dxi = w_cs * dx_s[i]
                    for j in range(m_act):
                        p_xz[i][j] += w_dxi * dz_s[j]
            s_mat = symmetrize(s_mat)
            low_s = cholesky_spd(s_mat)
            k_gain = [_solve_from_cholesky(low_s, p_xz[i]) for i in range(n)]
            innov = [ya - zb for ya, zb in zip(y_act, z_bar)]
            dx = mat_vec(k_gain, innov)
            x_prev = list(x)
            x, upd_clamps = _apply_state_bounds_counted([xi + dxi for xi, dxi in zip(x, dx)], state_bounds)
            state_bound_clamps += upd_clamps
            # Positive-weight Joseph-like Schur-complement update (all wc >= 0 enforced fail-closed)
            p_post = mat_mul(mat_mul(k_gain, r_act), mat_t(k_gain))
            for s in range(n_sigma):
                dx_s = [sigmas_u[s][i] - x_prev[i] for i in range(n)]
                dz_s = [z_pts[s][i] - z_bar[i] for i in range(m_act)]
                k_dz = mat_vec(k_gain, dz_s)
                res_s = [dxi - kdzi for dxi, kdzi in zip(dx_s, k_dz)]
                w_cs = wc[s]
                for i in range(n):
                    w_ri = w_cs * res_s[i]
                    for j in range(n):
                        p_post[i][j] += w_ri * res_s[j]
            p = symmetrize(p_post)
            sol_innov = _solve_from_cholesky(low_s, innov)
            nis_raw = math.fsum(v * w for v, w in zip(innov, sol_innov))
            nis_k = max(0.0, nis_raw) if nis_raw > -1e-12 else nis_raw
            nis_values.append(nis_k)
            nis_dofs.append(m_act)
        else:
            nis_values.append(None)
            nis_dofs.append(0)

        step_psd, min_eig = _check_cov_psd_step(p, compute_min_eigenvalue)
        all_cov_psd = all_cov_psd and step_psd
        if min_eig is not None:
            min_eigs.append(min_eig)
        states_est.append(list(x))
        if store_cov_history:
            covs_est.append([list(row) for row in p])
        if true_states is not None:
            if len(true_states[k]) != n:
                raise InputError(f"true_states[{k}] length {len(true_states[k])} != {n}")
            err = [xi - _validate_finite_float(ti, f"true_states[{k}][{i}]") for i, (xi, ti) in enumerate(zip(x, true_states[k]))]
            nees_values.append(quadratic_form_inv(p, err))

    if not store_cov_history:
        covs_est = [[list(row) for row in p]]
    return _finalize_filter_result(
        filter_kind="continuous_discrete_ukf",
        n=n,
        states_est=states_est,
        covs_est=covs_est,
        nis_values=nis_values,
        nis_dofs=nis_dofs,
        nees_values=nees_values,
        has_true_states=true_states is not None,
        all_cov_psd=all_cov_psd,
        min_eigs=min_eigs,
        compute_min_eigenvalue=compute_min_eigenvalue,
        zero_dt_count=zero_dt_count,
        dropout_steps=dropout_steps,
        state_bound_clamps=state_bound_clamps,
        cholesky_jitter_fallbacks=cholesky_jitter_fallbacks,
        sigma_ray_secant_evals=sigma_ray_secant_evals,
        sigma_degenerate_fallbacks=sigma_degenerate_fallbacks,
    )


def run_exact_linear_kalman(
    *,
    a_mat: Sequence[Sequence[float]],
    c_mat: Sequence[Sequence[float]],
    q_cov: Sequence[Sequence[float]],
    r_cov: Sequence[Sequence[float]],
    x0: Sequence[float],
    p0: Sequence[Sequence[float]],
    observations: Sequence[Sequence[float | None] | None],
    obs_masks: Sequence[Sequence[bool] | None] | None = None,
    true_states: Sequence[Sequence[float]] | None = None,
) -> dict[str, object]:
    """Exact analytic discrete linear-Gaussian Kalman filter reference."""
    n = len(x0)
    m_full = len(c_mat)
    eye_n = eye(n)
    x = [float(v) for v in x0]
    p = symmetrize(p0)
    states_est: list[list[float]] = []
    covs_est: list[list[list[float]]] = []
    nis_values: list[float | None] = []
    nees_values: list[float | None] = []

    for k, obs in enumerate(observations):
        if k > 0:
            x = mat_vec(a_mat, x)
            p = symmetrize(mat_add(mat_mul(mat_mul(a_mat, p), mat_t(a_mat)), q_cov))
        mask_k = obs_masks[k] if obs_masks is not None else None
        active_idx, y_act = _resolve_active_indices(obs, mask_k, m_full) if k > 0 else ([], [])
        if active_idx:
            c_act = [c_mat[i] for i in active_idx]
            r_act = _submatrix(r_cov, active_idx, active_idx)
            y_pred = mat_vec(c_act, x)
            innov = [ya - yp for ya, yp in zip(y_act, y_pred)]
            pc_t = mat_mul(p, mat_t(c_act))
            s_mat = symmetrize(mat_add(mat_mul(c_act, pc_t), r_act))
            k_gain = [solve_spd_linear(s_mat, pc_t[i]) for i in range(n)]
            dx = mat_vec(k_gain, innov)
            x = [xi + dxi for xi, dxi in zip(x, dx)]
            i_kc = mat_sub(eye_n, mat_mul(k_gain, c_act))
            p = symmetrize(
                mat_add(
                    mat_mul(mat_mul(i_kc, p), mat_t(i_kc)),
                    mat_mul(mat_mul(k_gain, r_act), mat_t(k_gain)),
                )
            )
            nis_values.append(quadratic_form_inv(s_mat, innov))
        else:
            nis_values.append(None)
        states_est.append(list(x))
        covs_est.append([list(row) for row in p])
        if true_states is not None:
            err = [xi - ti for xi, ti in zip(x, true_states[k])]
            nees_values.append(quadratic_form_inv(p, err))
    return {
        "states": states_est,
        "covariances": covs_est,
        "nis_series": nis_values,
        "nees_series": nees_values if true_states is not None else None,
    }


# ---------------------------------------------------------------------------
# 10-State Read-Only T37/T38 Augmented Ovine Dynamics, FIM/CRLB & EKF/UKF
# ---------------------------------------------------------------------------
# (Low-level T37/T38 helpers live in ._t37_t38_adapter and are re-exported above.)


def compute_ovine_fim_and_crlb(
    t38_config: dict,
    *,
    theta_nominal: tuple[float, float, float, float] = (0.25, 0.75, 0.35, 3.0),
    times: tuple[float, ...] = (0.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0),
    dropout_step_stride: int | None = None,
    eps_fd: float = 1e-5,
) -> dict[str, object]:
    """Compute exact 4x4 trajectory Fisher Information Matrix & CRLB across all 4 T38 sensor regimes."""
    base_params = validate_t38_base_params(t38_config)
    p = len(theta_nominal)
    n_t = len(times)
    # Build sensitivity trajectories dY_full(t_k)/dtheta_j via central differences
    sens_full: list[list[list[float]]] = []  # [j][k][ch_idx]
    for j in range(p):
        tp = list(theta_nominal)
        tm = list(theta_nominal)
        h = eps_fd * max(1.0, abs(theta_nominal[j]))
        tp[j] += h
        tm[j] -= h
        _, yp = simulate_ovine_fault_trajectory(base_params, theta_true=tp, times=times, substeps=2)
        _, ym = simulate_ovine_fault_trajectory(base_params, theta_true=tm, times=times, substeps=2)
        inv_2h = 1.0 / (2.0 * h)
        sens_j = [
            [(yp[k][c] - ym[k][c]) * inv_2h for c in range(len(ALL_OVINE_OBS_CHANNELS))]
            for k in range(n_t)
        ]
        sens_full.append(sens_j)

    ch_index = {name: i for i, name in enumerate(ALL_OVINE_OBS_CHANNELS)}
    regimes_out: dict[str, dict[str, object]] = {}

    for regime_name, channels in SENSOR_REGIME_CHANNELS.items():
        fim = [[0.0] * p for _ in range(p)]
        active_steps = 0
        for k in range(1, n_t):
            if dropout_step_stride is not None and (k % dropout_step_stride == 0):
                continue
            active_steps += 1
            for ch in channels:
                c_idx = ch_index[ch]
                inv_var = 1.0 / (OVINE_OBS_SIGMAS[ch] ** 2)
                for a in range(p):
                    sa = sens_full[a][k][c_idx]
                    for b in range(a, p):
                        fim[a][b] += sa * sens_full[b][k][c_idx] * inv_var
        for a in range(p):
            for b in range(a):
                fim[a][b] = fim[b][a]
        spec = fim_spectral_crlb(fim, LATENT_PARAM_NAMES, rtol=1e-9)
        regimes_out[regime_name] = {
            "channels": list(channels),
            "n_channels": len(channels),
            "active_measurement_steps": active_steps,
            "expected_rank": EXPECTED_FIM_RANKS[regime_name],
            "fim_matrix": fim,
            **spec,
        }

    return {
        "theta_nominal": {name: val for name, val in zip(LATENT_PARAM_NAMES, theta_nominal)},
        "times_s": list(times),
        "dropout_step_stride": dropout_step_stride,
        "regimes": regimes_out,
    }


def run_ovine_ekf_ukf_benchmark(
    t38_config: dict,
    *,
    theta_true: tuple[float, float, float, float] = (0.25, 0.75, 0.35, 3.0),
    theta_prior: tuple[float, float, float, float] = (0.12, 0.92, 0.45, 1.5),
    times: tuple[float, ...] = (0.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0),
    n_seeds: int = 2,
    base_seed: int = 20261213,
) -> dict[str, object]:
    """Run seeded Monte Carlo continuous-discrete EKF & UKF across T38 regimes & 50% dropout."""
    base_params = validate_t38_base_params(t38_config)
    true_states, clean_outputs = simulate_ovine_fault_trajectory(
        base_params, theta_true=theta_true, times=times, substeps=2
    )
    init6 = true_states[0][:6]
    # Tight prior on known initial compartments, informative wide prior on 4 latent fault states
    x0_mean = [
        init6[0] + 0.3,
        init6[1] - 0.3,
        init6[2] + 0.02,
        init6[3] - 0.02,
        init6[4] + 0.04,
        init6[5] - 0.04,
        theta_prior[0],
        theta_prior[1],
        theta_prior[2],
        theta_prior[3],
    ]
    p0_diag = [
        1.0,
        1.0,
        0.01,
        0.01,
        0.04,
        0.04,
        0.04,   # sigma=0.20 on f_shunt
        0.04,   # sigma=0.20 on fouling_scale
        0.0225, # sigma=0.15 on r_cer_share
        4.0,    # sigma=2.0 on delta_r_u
    ]
    p0 = diag(p0_diag)
    q_cov = diag([
        1e-5, 1e-5, 1e-8, 1e-8, 1e-7, 1e-7,
        1e-7, 1e-7, 1e-7, 1e-5,
    ])
    bounds: tuple[tuple[float | None, float | None], ...] = (
        (96.0, 200.0),
        (410.0, 650.0),
        (0.05, 30.0),
        (0.05, 80.0),
        (0.10, 120.0),
        (0.10, 250.0),
        (0.0, 0.80),
        (0.20, 1.50),
        (0.18, 0.78),
        (-2.0, 16.0),
    )

    ch_index = {name: i for i, name in enumerate(ALL_OVINE_OBS_CHANNELS)}
    scenarios = (
        ("bulk_only", SENSOR_REGIME_CHANNELS["bulk_only"], None),
        ("bulk_plus_regional_do2", SENSOR_REGIME_CHANNELS["bulk_plus_regional_do2"], None),
        ("bulk_plus_pre_remixing", SENSOR_REGIME_CHANNELS["bulk_plus_pre_remixing"], None),
        ("full_combined", SENSOR_REGIME_CHANNELS["full_combined"], None),
        ("full_combined_50pct_dropout", SENSOR_REGIME_CHANNELS["full_combined"], 2),
    )

    # Pre-generate deterministic noise realizations on all 12 channels for paired CRN comparison
    noisy_datasets: list[list[list[float]]] = []
    for seed_idx in range(n_seeds):
        rng = random.Random(base_seed + seed_idx * 97)
        obs_seq: list[list[float]] = []
        for k in range(len(times)):
            row = [
                clean_outputs[k][c] + rng.gauss(0.0, OVINE_OBS_SIGMAS[ALL_OVINE_OBS_CHANNELS[c]])
                for c in range(len(ALL_OVINE_OBS_CHANNELS))
            ]
            obs_seq.append(row)
        noisy_datasets.append(obs_seq)

    def _f_step(s: list[float], dt: float, _k: int) -> list[float]:
        return ovine_augmented_step(s, dt, base_params, substeps=2)

    step1_caches: dict[str, dict] = {"ekf": {}, "ukf": {}}
    scenario_results: dict[str, dict[str, object]] = {}
    for scen_name, channels, dropout_stride in scenarios:
        indices = [ch_index[ch] for ch in channels]
        r_mat = diag([OVINE_OBS_SIGMAS[ch] ** 2 for ch in channels])
        masks: list[tuple[bool, ...]] = []
        for k in range(len(times)):
            if dropout_stride is not None and k > 0 and (k % dropout_stride == 0):
                masks.append(tuple(False for _ in channels))
            else:
                masks.append(tuple(True for _ in channels))

        def _h_obs(s: list[float], _k: int, _ch: tuple[str, ...] = channels) -> list[float]:
            return ovine_augmented_observe(s, base_params, _ch)

        filter_summaries: dict[str, dict[str, object]] = {}
        for f_name, f_fn in (
            ("ekf", run_continuous_discrete_ekf),
            ("ukf", run_continuous_discrete_ukf),
        ):
            final_param_sq_errs = {pname: [] for pname in LATENT_PARAM_NAMES}
            final_param_post_stds = {pname: [] for pname in LATENT_PARAM_NAMES}
            nees_per_dof_list: list[float] = []
            nis_per_dof_list: list[float] = []
            all_psd = True
            min_eig_all = float("inf")
            total_clamps = 0
            total_jitter = 0
            total_secant = 0
            total_degen = 0
            last_est_params: dict[str, float] = {}

            for seed_idx in range(n_seeds):
                obs_sub = [[noisy_datasets[seed_idx][k][c] for c in indices] for k in range(len(times))]
                res = f_fn(
                    times=times,
                    observations=obs_sub,
                    x0=x0_mean,
                    p0=p0,
                    q_cov=q_cov,
                    r_cov=r_mat,
                    f_step=_f_step,
                    h_obs=_h_obs,
                    obs_masks=masks,
                    true_states=true_states,
                    state_bounds=bounds,
                    store_cov_history=False,
                    _step1_pred_cache=step1_caches[f_name],
                )
                all_psd = all_psd and bool(res["all_cov_psd"])
                min_eig_all = min(min_eig_all, float(res["min_cov_eigenvalue"]))
                total_clamps += int(res["state_bound_clamps"])
                total_jitter += int(res["cholesky_jitter_fallbacks"])
                total_secant += int(res["sigma_ray_secant_evals"])
                total_degen += int(res["sigma_degenerate_fallbacks"])
                if res["mean_nees_per_dof"] is not None:
                    nees_per_dof_list.append(float(res["mean_nees_per_dof"]))
                if res["mean_nis_per_dof"] is not None:
                    nis_per_dof_list.append(float(res["mean_nis_per_dof"]))

                x_final = res["states"][-1]
                p_final = res["covariances"][-1]
                t_final = true_states[-1]
                for idx_p, pname in enumerate(LATENT_PARAM_NAMES):
                    state_idx = 6 + idx_p
                    final_param_sq_errs[pname].append((x_final[state_idx] - t_final[state_idx]) ** 2)
                    final_param_post_stds[pname].append(math.sqrt(max(0.0, p_final[state_idx][state_idx])))
                if seed_idx == 0:
                    last_est_params = {pname: x_final[6 + idx_p] for idx_p, pname in enumerate(LATENT_PARAM_NAMES)}

            param_rmse = {
                pname: math.sqrt(statistics.fmean(vals))
                for pname, vals in final_param_sq_errs.items()
            }
            param_post_std = {
                pname: statistics.fmean(vals)
                for pname, vals in final_param_post_stds.items()
            }
            # Normalized combined RMSE across the 4 latent fault parameters relative to prior stds
            prior_stds = [math.sqrt(p0_diag[6 + idx_p]) for idx_p in range(4)]
            norm_rmse = math.sqrt(
                statistics.fmean(
                    (param_rmse[pname] / prior_stds[idx_p]) ** 2
                    for idx_p, pname in enumerate(LATENT_PARAM_NAMES)
                )
            )
            filter_summaries[f_name] = {
                "n_seeds": n_seeds,
                "all_cov_psd": all_psd,
                "min_cov_eigenvalue": min_eig_all,
                "mean_nees_per_dof": statistics.fmean(nees_per_dof_list),
                "mean_nis_per_dof": statistics.fmean(nis_per_dof_list),
                "final_param_rmse": param_rmse,
                "final_param_posterior_std": param_post_std,
                "normalized_latent_rmse": norm_rmse,
                "seed0_final_param_estimate": last_est_params,
                "state_bound_clamps": total_clamps,
                "cholesky_jitter_fallbacks": total_jitter,
                "sigma_ray_secant_evals": total_secant,
                "sigma_degenerate_fallbacks": total_degen,
                "oracle_ground_truth_available_in_deployment": False,
            }

        scenario_results[scen_name] = {
            "channels": list(channels),
            "n_channels": len(channels),
            "dropout_step_stride": dropout_stride,
            "ekf": filter_summaries["ekf"],
            "ukf": filter_summaries["ukf"],
        }

    return {
        "theta_true": {name: val for name, val in zip(LATENT_PARAM_NAMES, theta_true)},
        "theta_prior": {name: val for name, val in zip(LATENT_PARAM_NAMES, theta_prior)},
        "times_s": list(times),
        "n_seeds": n_seeds,
        "base_seed": base_seed,
        "oracle_ground_truth_available_in_deployment": False,
        "scenarios": scenario_results,
    }


# ---------------------------------------------------------------------------
# Fail-Closed Dataset Eligibility Guard
# ---------------------------------------------------------------------------


def validate_timeseries_dataset_eligibility(
    payload: dict,
    *,
    label: str = "dataset",
    min_timepoints_per_unit: int = 3,
) -> dict[str, object]:
    """Fail-closed eligibility check rejecting cross-sectional/endpoint-only observation tables.

    Accepts only datasets containing longitudinal series with at least
    ``min_timepoints_per_unit`` distinct numeric timepoints for at least one
    biological/experimental unit. Rejects known cross-sectional observation cards
    and structurally cross-sectional observation-intake JSON payloads with
    ``InputError``.
    """
    if not isinstance(payload, dict):
        raise InputError(f"Dataset eligibility check ({label}): payload must be a JSON object")

    dataset_id = str(payload.get("dataset_id", "")).strip()
    if dataset_id in KNOWN_CROSS_SECTIONAL_CARDS:
        raise InputError(
            f"Dataset {dataset_id!r} ({label}) is ineligible for causal state estimation: "
            f"{KNOWN_CROSS_SECTIONAL_CARDS[dataset_id]}"
        )

    observations = payload.get("observations")
    if isinstance(observations, list):
        # Group numeric timestamps strictly by explicit individual longitudinal unit IDs.
        # Never pool distinct cross-sectional subjects under a species/cohort model_system.label.
        unit_times: dict[str, set[float]] = {}
        for obs in observations:
            if not isinstance(obs, dict):
                continue
            indep = obs.get("independent_unit")
            indep_id = indep.get("id") if isinstance(indep, dict) else None
            raw_unit = (
                obs.get("unit_id")
                or obs.get("subject_id")
                or obs.get("perfusion_label")
                or obs.get("animal_id")
                or obs.get("specimen_id")
                or obs.get("cotyledon_id")
                or indep_id
            )
            if not isinstance(raw_unit, str) or not raw_unit.strip():
                continue
            unit_key = raw_unit.strip()
            # Extract at most one point-time timestamp per observation; prefer observation.measurement_time
            # and never pool phase-window developmental_interval.start across unrelated rows.
            obs_inner = obs.get("observation")
            meas_time = obs_inner.get("measurement_time") if isinstance(obs_inner, dict) else None
            if isinstance(meas_time, (int, float)) and not isinstance(meas_time, bool) and math.isfinite(meas_time):
                unit_times.setdefault(unit_key, set()).add(float(meas_time))
                continue
            interval = obs.get("developmental_interval")
            if not isinstance(interval, dict):
                continue
            for key in ("time", "time_min", "time_s"):
                val = interval.get(key)
                if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
                    unit_times.setdefault(unit_key, set()).add(float(val))
                    break
        max_distinct = max((len(ts) for ts in unit_times.values()), default=0)
        if max_distinct < min_timepoints_per_unit:
            raise InputError(
                f"Dataset {dataset_id or label!r} is ineligible for causal state estimation: "
                f"cross-sectional or endpoint-only observations (max distinct numeric timestamps "
                f"per explicit unit = {max_distinct} < {min_timepoints_per_unit})."
            )
        return {
            "eligible": True,
            "dataset_id": dataset_id or label,
            "max_distinct_timestamps_per_unit": max_distinct,
        }

    series = payload.get("series")
    if isinstance(series, list) and series:
        max_distinct_series = 0
        for s in series:
            if not isinstance(s, dict):
                continue
            t_list = s.get("times")
            if not isinstance(t_list, list):
                continue
            distinct_t = {
                float(t)
                for t in t_list
                if isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t)
            }
            if len(distinct_t) > max_distinct_series:
                max_distinct_series = len(distinct_t)
        if max_distinct_series < min_timepoints_per_unit:
            raise InputError(
                f"Dataset {dataset_id or label!r} has max distinct finite timestamps {max_distinct_series} "
                f"< {min_timepoints_per_unit}"
            )
        return {
            "eligible": True,
            "dataset_id": dataset_id or label,
            "max_distinct_timestamps_per_unit": max_distinct_series,
        }

    raise InputError(
        f"Dataset {dataset_id or label!r} lacks recognizable longitudinal time-series structure"
    )


# ---------------------------------------------------------------------------
# Real Time-Series Filter Engine A: Closed-Circuit Placental Perfusion EKF/UKF
# ---------------------------------------------------------------------------


def _perfusion_exact_step(x: list[float], dt_min: float) -> list[float]:
    """Exact unconditionally stable 2x2 matrix-exponential propagator for ``(Cm, Cf, log_kmf, log_kloss)``.

    Solves ``d/dt [Cm, Cf]^T = [-(k_mf + k_loss), k_mf; k_mf, -k_mf] [Cm, Cf]^T``
    analytically via Sylvester's formula for any ``dt_min >= 0`` without RK4 stiffness blowup.
    """
    cm, cf, log_kmf, log_kloss = x
    if dt_min <= 0.0:
        return [cm, cf, log_kmf, log_kloss]
    kmf = math.exp(max(-12.0, min(2.0, log_kmf)))
    kloss = math.exp(max(-14.0, min(2.0, log_kloss)))
    a11 = -(kmf + kloss)
    a12 = kmf
    a21 = kmf
    a22 = -kmf
    tr = a11 + a22  # -(2*kmf + kloss) < 0
    disc = math.hypot(kloss, 2.0 * kmf)  # sqrt(kloss^2 + 4*kmf^2) > 0
    lam1 = 0.5 * (tr + disc)  # <= 0
    lam2 = 0.5 * (tr - disc)  # < 0
    e1 = math.exp(lam1 * dt_min)
    e2 = math.exp(lam2 * dt_min)
    inv_diff = 1.0 / disc
    # Phi = (e1*(A - lam2*I) - e2*(A - lam1*I)) / (lam1 - lam2)
    phi11 = (e1 * (a11 - lam2) - e2 * (a11 - lam1)) * inv_diff
    phi12 = (e1 - e2) * a12 * inv_diff
    phi21 = (e1 - e2) * a21 * inv_diff
    phi22 = (e1 * (a22 - lam2) - e2 * (a22 - lam1)) * inv_diff
    return [
        phi11 * cm + phi12 * cf,
        phi21 * cm + phi22 * cf,
        log_kmf,
        log_kloss,
    ]


def filter_closed_circuit_perfusion_series(
    *,
    times_min: Sequence[float],
    c_maternal: Sequence[float | None],
    c_fetal: Sequence[float | None],
    label: str = "perfusion",
    unit: str = "conc",
) -> dict[str, object]:
    """Run paired & fetal-dropout continuous-discrete EKF & UKF on a real closed-circuit perfusion series."""
    n_t = len(times_min)
    if n_t < 4 or len(c_maternal) != n_t or len(c_fetal) != n_t:
        raise InputError(f"Perfusion series {label!r} requires >= 4 aligned timepoints")

    # Normalize concentration scale internally to O(1) for scale-invariant covariance conditioning
    obs_m_vals = [_validate_finite_float(v, f"{label}.c_maternal[{i}]") for i, v in enumerate(c_maternal) if v is not None]
    obs_f_vals = [_validate_finite_float(v, f"{label}.c_fetal[{i}]") for i, v in enumerate(c_fetal) if v is not None]
    all_obs_vals = obs_m_vals + obs_f_vals
    if not all_obs_vals:
        raise InputError(f"Perfusion series {label!r} contains no non-null concentration observations")
    scale = max(max(abs(v) for v in all_obs_vals), 1e-6)
    obs_norm = [
        [
            (None if cm is None else cm / scale),
            (None if cf is None else cf / scale),
        ]
        for cm, cf in zip(c_maternal, c_fetal)
    ]

    cm0 = obs_norm[0][0] if obs_norm[0][0] is not None else 1.0
    cf0 = obs_norm[0][1] if obs_norm[0][1] is not None else 0.0
    x0 = [cm0, cf0, math.log(0.005), math.log(0.001)]
    p0 = diag([0.02, 0.02, 2.25, 2.25])

    # 5% of peak-normalized concentration observation noise floor
    sigma_obs = 0.05
    r_cov = diag([sigma_obs * sigma_obs, sigma_obs * sigma_obs])

    def _q_step(dt: float, _k: int) -> list[list[float]]:
        dt_eff = max(dt, 0.1)
        return diag([
            4e-5 * dt_eff,
            4e-5 * dt_eff,
            2e-4 * dt_eff,
            2e-4 * dt_eff,
        ])

    def _f_step(s: list[float], dt: float, _k: int) -> list[float]:
        return _perfusion_exact_step(s, dt)

    def _h_obs(s: list[float], _k: int) -> list[float]:
        return [s[0], s[1]]

    def _h_jac(_s: list[float], _k: int) -> list[list[float]]:
        return [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
        ]

    bounds = (
        (-0.2, 5.0),
        (-0.2, 5.0),
        (-12.0, 1.0),
        (-14.0, 1.0),
    )

    # Fetal-dropout mask: hide every odd index k in [1, n_t - 2] where fetal obs exists
    dropout_masks: list[tuple[bool, bool]] = []
    heldout_fetal_indices: list[int] = []
    for k in range(n_t):
        if 1 <= k <= n_t - 2 and (k % 2 == 1) and obs_norm[k][1] is not None:
            dropout_masks.append((True, False))
            heldout_fetal_indices.append(k)
        else:
            dropout_masks.append((True, True))

    def _eval_mode(filter_kind: str, masks: list[tuple[bool, bool]] | None) -> dict[str, object]:
        if filter_kind == "ekf":
            res = run_continuous_discrete_ekf(
                times=times_min,
                observations=obs_norm,
                x0=x0,
                p0=p0,
                q_cov=_q_step,
                r_cov=r_cov,
                f_step=_f_step,
                h_obs=_h_obs,
                h_jac=_h_jac,
                obs_masks=masks,
                state_bounds=bounds,
                store_cov_history=False,
            )
        else:
            res = run_continuous_discrete_ukf(
                times=times_min,
                observations=obs_norm,
                x0=x0,
                p0=p0,
                q_cov=_q_step,
                r_cov=r_cov,
                f_step=_f_step,
                h_obs=_h_obs,
                obs_masks=masks,
                state_bounds=bounds,
                store_cov_history=False,
            )

        # Compute physical-unit tracking RMSE on all observed maternal/fetal points and held-out fetal points
        sq_m: list[float] = []
        sq_f: list[float] = []
        sq_heldout_f: list[float] = []
        for k in range(1, n_t):
            est_m = res["states"][k][0] * scale
            est_f = res["states"][k][1] * scale
            if c_maternal[k] is not None:
                sq_m.append((est_m - c_maternal[k]) ** 2)
            if c_fetal[k] is not None:
                sq_f.append((est_f - c_fetal[k]) ** 2)
                if masks is not None and not masks[k][1]:
                    sq_heldout_f.append((est_f - c_fetal[k]) ** 2)

        final_s = res["states"][-1]
        return {
            "all_cov_psd": res["all_cov_psd"],
            "min_cov_eigenvalue": res["min_cov_eigenvalue"],
            "mean_nis_per_dof": res["mean_nis_per_dof"],
            "maternal_rmse": math.sqrt(statistics.fmean(sq_m)) if sq_m else None,
            "fetal_rmse": math.sqrt(statistics.fmean(sq_f)) if sq_f else None,
            "heldout_fetal_rmse": math.sqrt(statistics.fmean(sq_heldout_f)) if sq_heldout_f else None,
            "n_heldout_fetal": len(sq_heldout_f),
            "final_k_mf_per_min": math.exp(final_s[2]),
            "final_k_loss_per_min": math.exp(final_s[3]),
        }

    return {
        "label": label,
        "unit": unit,
        "n_timepoints": n_t,
        "scale_peak": scale,
        "n_heldout_fetal_dropout": len(heldout_fetal_indices),
        "paired_ekf": _eval_mode("ekf", None),
        "paired_ukf": _eval_mode("ukf", None),
        "fetal_dropout_ekf": _eval_mode("ekf", dropout_masks),
        "fetal_dropout_ukf": _eval_mode("ukf", dropout_masks),
    }


# ---------------------------------------------------------------------------
# Real Time-Series Filter Engine B: Fetal Doppler Kinematic EKF/UKF
# ---------------------------------------------------------------------------


def filter_doppler_waveform(
    *,
    times_s: Sequence[float],
    velocities: Sequence[float],
    case_id: str,
    doppler_label: str,
    dropout_stride: int = 3,
) -> dict[str, object]:
    """Run constant-acceleration kinematic EKF & UKF on a fetal Doppler velocity trace.

    Explicitly detects and preserves exact ``dt == 0.0`` duplicate systole/diastole
    timestamps without dividing by zero or dropping records.
    """
    n_t = len(times_s)
    if n_t < 6 or len(velocities) != n_t:
        raise InputError(f"Doppler waveform {case_id}/{doppler_label} requires >= 6 samples")
    if isinstance(dropout_stride, bool) or not isinstance(dropout_stride, int) or dropout_stride < 2:
        raise InputError(f"dropout_stride must be an integer >= 2, got {dropout_stride!r}")
    t_vals = [_validate_finite_float(t, f"{case_id}/{doppler_label} time[{i}]", max_abs=1e6) for i, t in enumerate(times_s)]
    v_vals = [_validate_finite_float(v, f"{case_id}/{doppler_label} velocity[{i}]", max_abs=1e6) for i, v in enumerate(velocities)]

    # Detect exact duplicate timestamps (dt == 0.0) without deleting them
    dup_indices: list[int] = []
    pos_dts: list[float] = []
    for k in range(1, n_t):
        dt = t_vals[k] - t_vals[k - 1]
        if dt < 0.0:
            raise InputError(f"Non-monotonic Doppler time at index {k} in {case_id}/{doppler_label}")
        if dt == 0.0:
            dup_indices.append(k)
        else:
            pos_dts.append(dt)

    v_peak = max(max(abs(v) for v in v_vals), 1.0)
    sigma_v = max(0.02 * v_peak, 0.5)
    r_cov = [[sigma_v * sigma_v]]
    if not math.isfinite(r_cov[0][0]):
        raise InputError(f"Non-finite Doppler measurement variance in {case_id}/{doppler_label}")
    # Process noise jerk spectral density scaled to waveform amplitude / cardiac cycle
    cycle_t = max(t_vals[-1] - t_vals[0], 0.1)
    q_jerk = (12.0 * v_peak / (cycle_t ** 2)) ** 2
    if not math.isfinite(q_jerk):
        raise InputError(f"Non-finite Doppler jerk spectral density in {case_id}/{doppler_label}")

    def _f_step(s: list[float], dt: float, _k: int) -> list[float]:
        return [
            s[0] + dt * s[1] + 0.5 * dt * dt * s[2],
            s[1] + dt * s[2],
            s[2],
        ]

    def _f_jac(_s: list[float], dt: float, _k: int) -> list[list[float]]:
        return [
            [1.0, dt, 0.5 * dt * dt],
            [0.0, 1.0, dt],
            [0.0, 0.0, 1.0],
        ]

    def _q_step(dt: float, _k: int) -> list[list[float]]:
        dt2 = dt * dt
        dt3 = dt2 * dt
        dt4 = dt3 * dt
        dt5 = dt4 * dt
        return [
            [q_jerk * dt5 / 20.0, q_jerk * dt4 / 8.0, q_jerk * dt3 / 6.0],
            [q_jerk * dt4 / 8.0, q_jerk * dt3 / 3.0, q_jerk * dt2 / 2.0],
            [q_jerk * dt3 / 6.0, q_jerk * dt2 / 2.0, q_jerk * dt + 1e-9],
        ]

    def _h_obs(s: list[float], _k: int) -> list[float]:
        return [s[0]]

    def _h_jac(_s: list[float], _k: int) -> list[list[float]]:
        return [[1.0, 0.0, 0.0]]

    dt0 = pos_dts[0] if pos_dts else 0.002
    v1_init = (v_vals[1] - v_vals[0]) / dt0 if t_vals[1] > t_vals[0] else 0.0
    x0 = [v_vals[0], v1_init, 0.0]
    p0 = diag([sigma_v * sigma_v, (v_peak / cycle_t) ** 2 + 1.0, (v_peak / (cycle_t ** 2)) ** 2 + 1.0])
    obs_seq = [[v] for v in v_vals]

    dropout_masks: list[tuple[bool]] = []
    heldout_idx: list[int] = []
    for k in range(n_t):
        if 1 <= k <= n_t - 2 and (k % dropout_stride == 0):
            dropout_masks.append((False,))
            heldout_idx.append(k)
        else:
            dropout_masks.append((True,))

    ekf_full = run_continuous_discrete_ekf(
        times=t_vals,
        observations=obs_seq,
        x0=x0,
        p0=p0,
        q_cov=_q_step,
        r_cov=r_cov,
        f_step=_f_step,
        h_obs=_h_obs,
        f_jac=_f_jac,
        h_jac=_h_jac,
        compute_min_eigenvalue=False,
        store_cov_history=False,
    )
    ekf_drop = run_continuous_discrete_ekf(
        times=t_vals,
        observations=obs_seq,
        x0=x0,
        p0=p0,
        q_cov=_q_step,
        r_cov=r_cov,
        f_step=_f_step,
        h_obs=_h_obs,
        f_jac=_f_jac,
        h_jac=_h_jac,
        obs_masks=dropout_masks,
        compute_min_eigenvalue=False,
        store_cov_history=False,
    )
    ukf_drop = run_continuous_discrete_ukf(
        times=t_vals,
        observations=obs_seq,
        x0=x0,
        p0=p0,
        q_cov=_q_step,
        r_cov=r_cov,
        f_step=_f_step,
        h_obs=_h_obs,
        obs_masks=dropout_masks,
        compute_min_eigenvalue=False,
        store_cov_history=False,
    )

    full_rmse = math.sqrt(
        statistics.fmean((ekf_full["states"][k][0] - v_vals[k]) ** 2 for k in range(1, n_t))
    )
    heldout_ekf_rmse = (
        math.sqrt(statistics.fmean((ekf_drop["states"][k][0] - v_vals[k]) ** 2 for k in heldout_idx))
        if heldout_idx
        else None
    )
    heldout_ukf_rmse = (
        math.sqrt(statistics.fmean((ukf_drop["states"][k][0] - v_vals[k]) ** 2 for k in heldout_idx))
        if heldout_idx
        else None
    )
    ekf_vs_ukf_max_diff = max(
        abs(ekf_drop["states"][k][0] - ukf_drop["states"][k][0]) for k in range(n_t)
    )
    return {
        "case_id": case_id,
        "doppler_label": doppler_label,
        "n_samples": n_t,
        "duplicate_timestamp_count": len(dup_indices),
        "duplicate_timestamp_indices": dup_indices,
        "peak_abs_velocity": v_peak,
        "full_ekf_rmse": full_rmse,
        "dropout_n_heldout": len(heldout_idx),
        "dropout_heldout_ekf_rmse": heldout_ekf_rmse,
        "dropout_heldout_ukf_rmse": heldout_ukf_rmse,
        "dropout_ekf_vs_ukf_max_abs_diff": ekf_vs_ukf_max_diff,
        "full_ekf_mean_nis_per_dof": ekf_full["mean_nis_per_dof"],
        "dropout_ekf_mean_nis_per_dof": ekf_drop["mean_nis_per_dof"],
        "all_cov_psd": bool(ekf_full["all_cov_psd"] and ekf_drop["all_cov_psd"] and ukf_drop["all_cov_psd"]),
    }


# ---------------------------------------------------------------------------
# Pinned 6-Check Verification Suite
# ---------------------------------------------------------------------------


def run_state_estimation_verification_suite(
    t38_config: dict,
    *,
    cross_sectional_payloads: dict[str, dict],
    tracked_perfusion_series: list[dict[str, object]],
    fim_full_result: dict[str, object] | None = None,
    fim_dropout_result: dict[str, object] | None = None,
    ekf_ukf_benchmark: dict[str, object] | None = None,
) -> dict[str, object]:
    """Run all 6 pinned Module 3B verification gates and return structured pass/fail metrics."""
    checks: dict[str, dict[str, object]] = {}

    # Gate 1: Linear-Gaussian exact Kalman equivalence (with full & partial dropout steps)
    a_lin = [
        [0.92, 0.15, 0.02],
        [-0.08, 0.88, 0.10],
        [0.01, -0.05, 0.95],
    ]
    c_lin = [
        [1.0, 0.25, 0.0],
        [0.0, 0.80, 0.50],
    ]
    q_lin = [
        [0.04, 0.005, 0.0],
        [0.005, 0.03, 0.002],
        [0.0, 0.002, 0.02],
    ]
    r_lin = [
        [0.10, 0.01],
        [0.01, 0.08],
    ]
    x0_lin = [1.5, -0.8, 0.4]
    p0_lin = [
        [0.50, 0.05, 0.0],
        [0.05, 0.40, 0.02],
        [0.0, 0.02, 0.30],
    ]
    rng = random.Random(314159)
    l_q = cholesky_spd(q_lin)
    l_r = cholesky_spd(r_lin)
    n_lin = 14
    times_lin = [float(k) for k in range(n_lin)]
    true_lin = [[1.1, -0.5, 0.7]]
    obs_lin: list[list[float]] = [mat_vec(c_lin, true_lin[0])]
    for _ in range(1, n_lin):
        w = mat_vec(l_q, [rng.gauss(0.0, 1.0) for _ in range(3)])
        x_next = [v + wi for v, wi in zip(mat_vec(a_lin, true_lin[-1]), w)]
        v_noise = mat_vec(l_r, [rng.gauss(0.0, 1.0) for _ in range(2)])
        y_next = [v + vi for v, vi in zip(mat_vec(c_lin, x_next), v_noise)]
        true_lin.append(x_next)
        obs_lin.append(y_next)
    masks_lin: list[tuple[bool, bool]] = []
    for k in range(n_lin):
        if k == 4:
            masks_lin.append((False, False))  # complete sensor dropout
        elif k == 8:
            masks_lin.append((True, False))   # partial channel dropout
        elif k == 11:
            masks_lin.append((False, True))   # opposite partial dropout
        else:
            masks_lin.append((True, True))

    ref_kf = run_exact_linear_kalman(
        a_mat=a_lin,
        c_mat=c_lin,
        q_cov=q_lin,
        r_cov=r_lin,
        x0=x0_lin,
        p0=p0_lin,
        observations=obs_lin,
        obs_masks=masks_lin,
        true_states=true_lin,
    )
    ekf_lin = run_continuous_discrete_ekf(
        times=times_lin,
        observations=obs_lin,
        x0=x0_lin,
        p0=p0_lin,
        q_cov=q_lin,
        r_cov=r_lin,
        f_step=lambda s, _dt, _k: mat_vec(a_lin, s),
        h_obs=lambda s, _k: mat_vec(c_lin, s),
        obs_masks=masks_lin,
        true_states=true_lin,
    )
    ukf_lin = run_continuous_discrete_ukf(
        times=times_lin,
        observations=obs_lin,
        x0=x0_lin,
        p0=p0_lin,
        q_cov=q_lin,
        r_cov=r_lin,
        f_step=lambda s, _dt, _k: mat_vec(a_lin, s),
        h_obs=lambda s, _k: mat_vec(c_lin, s),
        obs_masks=masks_lin,
        true_states=true_lin,
    )
    ekf_mean_err = max(
        abs(ekf_lin["states"][k][i] - ref_kf["states"][k][i])
        for k in range(n_lin)
        for i in range(3)
    )
    ekf_cov_err = max(
        abs(ekf_lin["covariances"][k][i][j] - ref_kf["covariances"][k][i][j])
        for k in range(n_lin)
        for i in range(3)
        for j in range(3)
    )
    ukf_mean_err = max(
        abs(ukf_lin["states"][k][i] - ref_kf["states"][k][i])
        for k in range(n_lin)
        for i in range(3)
    )
    ukf_cov_err = max(
        abs(ukf_lin["covariances"][k][i][j] - ref_kf["covariances"][k][i][j])
        for k in range(n_lin)
        for i in range(3)
        for j in range(3)
    )
    nis_err = max(
        max(abs(ekf_lin["nis_series"][k] - ref_kf["nis_series"][k]), abs(ukf_lin["nis_series"][k] - ref_kf["nis_series"][k]))
        for k in range(n_lin)
        if ref_kf["nis_series"][k] is not None
    )
    g1_pass = (
        ekf_mean_err < 1e-9
        and ekf_cov_err < 1e-9
        and ukf_mean_err < 1e-11
        and ukf_cov_err < 1e-11
        and nis_err < 1e-9
        and ekf_lin["all_cov_psd"]
        and ukf_lin["all_cov_psd"]
    )
    checks["linear_gaussian_ekf_ukf_exact_kalman_equivalence"] = {
        "passed": g1_pass,
        "ekf_max_mean_err": ekf_mean_err,
        "ekf_max_cov_err": ekf_cov_err,
        "ukf_max_mean_err": ukf_mean_err,
        "ukf_max_cov_err": ukf_cov_err,
        "max_nis_err": nis_err,
        "tolerance_ekf": 1e-9,
        "tolerance_ukf": 1e-11,
    }

    # Gate 2: FIM rank progression (2 -> 3 / 3 -> 4) & finite CRLB on full_combined
    fim_full = fim_full_result if fim_full_result is not None else compute_ovine_fim_and_crlb(t38_config)
    regs = fim_full["regimes"]
    ranks = {name: regs[name]["rank"] for name in SENSOR_REGIME_CHANNELS}
    full_crlb = regs["full_combined"]["crlb_std"]
    g2_pass = (
        ranks == EXPECTED_FIM_RANKS
        and all(regs[r]["full_rank"] is False for r in ("bulk_only", "bulk_plus_regional_do2", "bulk_plus_pre_remixing"))
        and regs["full_combined"]["full_rank"] is True
        and all(v is not None and math.isfinite(v) and v > 0.0 for v in full_crlb.values())
    )
    checks["fim_rank_progression_2_3_3_4_and_crlb"] = {
        "passed": g2_pass,
        "observed_ranks": ranks,
        "expected_ranks": dict(EXPECTED_FIM_RANKS),
        "full_combined_condition_number": regs["full_combined"]["condition_number"],
        "full_combined_crlb_std": full_crlb,
    }

    # Gate 3: EKF & UKF covariance SPD and calibration on read-only T37/T38 full_combined
    bench = ekf_ukf_benchmark if ekf_ukf_benchmark is not None else run_ovine_ekf_ukf_benchmark(t38_config)
    full_scen = bench["scenarios"]["full_combined"]
    bulk_scen = bench["scenarios"]["bulk_only"]
    ekf_f = full_scen["ekf"]
    ukf_f = full_scen["ukf"]
    ekf_min_eig = ekf_f["min_cov_eigenvalue"]
    ukf_min_eig = ukf_f["min_cov_eigenvalue"]
    ekf_nis = ekf_f["mean_nis_per_dof"]
    ukf_nis = ukf_f["mean_nis_per_dof"]
    ekf_nees = ekf_f["mean_nees_per_dof"]
    ukf_nees = ukf_f["mean_nees_per_dof"]
    ekf_rmse = ekf_f["normalized_latent_rmse"]
    ukf_rmse = ukf_f["normalized_latent_rmse"]
    bulk_ekf_rmse = bulk_scen["ekf"]["normalized_latent_rmse"]
    bulk_ukf_rmse = bulk_scen["ukf"]["normalized_latent_rmse"]
    g3_pass = (
        bool(ekf_f["all_cov_psd"])
        and bool(ukf_f["all_cov_psd"])
        and ekf_min_eig is not None and math.isfinite(ekf_min_eig) and ekf_min_eig > 0.0
        and ukf_min_eig is not None and math.isfinite(ukf_min_eig) and ukf_min_eig > 0.0
        and ekf_nis is not None and math.isfinite(ekf_nis) and 0.15 <= ekf_nis <= 3.0
        and ukf_nis is not None and math.isfinite(ukf_nis) and 0.15 <= ukf_nis <= 3.0
        and ekf_nees is not None and math.isfinite(ekf_nees) and 0.10 <= ekf_nees <= 5.0
        and ukf_nees is not None and math.isfinite(ukf_nees) and 0.10 <= ukf_nees <= 5.0
        and ekf_rmse is not None and math.isfinite(ekf_rmse)
        and bulk_ekf_rmse is not None and math.isfinite(bulk_ekf_rmse)
        and ekf_rmse < bulk_ekf_rmse
        and ukf_rmse is not None and math.isfinite(ukf_rmse)
        and bulk_ukf_rmse is not None and math.isfinite(bulk_ukf_rmse)
        and ukf_rmse < bulk_ukf_rmse
    )
    checks["ekf_ukf_covariance_psd_and_calibration"] = {
        "passed": g3_pass,
        "ekf_min_cov_eig": ekf_min_eig,
        "ukf_min_cov_eig": ukf_min_eig,
        "ekf_mean_nis_per_dof": ekf_nis,
        "ukf_mean_nis_per_dof": ukf_nis,
        "ekf_mean_nees_per_dof": ekf_nees,
        "ukf_mean_nees_per_dof": ukf_nees,
        "full_vs_bulk_ekf_norm_rmse": [ekf_rmse, bulk_ekf_rmse],
        "full_vs_bulk_ukf_norm_rmse": [ukf_rmse, bulk_ukf_rmse],
    }

    # Gate 4: Sensor dropout strictly inflates CRLB and degrades filter estimation precision
    fim_drop = (
        fim_dropout_result
        if fim_dropout_result is not None
        else compute_ovine_fim_and_crlb(t38_config, dropout_step_stride=2)
    )
    drop_crlb = fim_drop["regimes"]["full_combined"]["crlb_std"]
    crlb_ratios: dict[str, float | None] = {}
    for pname in LATENT_PARAM_NAMES:
        d_val = drop_crlb.get(pname)
        f_val = full_crlb.get(pname)
        if (
            d_val is None
            or f_val is None
            or not math.isfinite(d_val)
            or not math.isfinite(f_val)
            or d_val <= 0.0
            or f_val <= 0.0
        ):
            crlb_ratios[pname] = None
        else:
            ratio = d_val / f_val
            crlb_ratios[pname] = ratio if math.isfinite(ratio) else None
    drop_scen = bench["scenarios"]["full_combined_50pct_dropout"]
    # Posterior std (uncertainty) strictly widens under 50% dropout on every identifiable fault parameter
    post_std_ratios_ekf: dict[str, float | None] = {}
    for pname in LATENT_PARAM_NAMES:
        d_std = drop_scen["ekf"]["final_param_posterior_std"].get(pname)
        f_std = ekf_f["final_param_posterior_std"].get(pname)
        if (
            d_std is None
            or f_std is None
            or not math.isfinite(d_std)
            or not math.isfinite(f_std)
            or d_std <= 0.0
            or f_std <= 0.0
        ):
            post_std_ratios_ekf[pname] = None
        else:
            ratio = d_std / f_std
            post_std_ratios_ekf[pname] = ratio if math.isfinite(ratio) else None
    drop_ekf_rmse = drop_scen["ekf"]["normalized_latent_rmse"]
    g4_pass = (
        all(r is not None and math.isfinite(r) and r > 1.05 for r in crlb_ratios.values())
        and all(r is not None and math.isfinite(r) and r > 1.01 for r in post_std_ratios_ekf.values())
        and bool(drop_scen["ekf"]["all_cov_psd"])
        and bool(drop_scen["ukf"]["all_cov_psd"])
        and drop_ekf_rmse is not None and math.isfinite(drop_ekf_rmse)
        and ekf_rmse is not None and math.isfinite(ekf_rmse)
        and drop_ekf_rmse >= ekf_rmse * 0.95
    )
    checks["sensor_dropout_crlb_and_rmse_degradation"] = {
        "passed": g4_pass,
        "crlb_inflation_ratios_50pct_dropout": crlb_ratios,
        "ekf_posterior_std_inflation_ratios": post_std_ratios_ekf,
        "ekf_full_vs_dropout_norm_rmse": [
            ekf_f["normalized_latent_rmse"],
            drop_scen["ekf"]["normalized_latent_rmse"],
        ],
        "ukf_full_vs_dropout_norm_rmse": [
            ukf_f["normalized_latent_rmse"],
            drop_scen["ukf"]["normalized_latent_rmse"],
        ],
    }

    # Gate 5: Cross-sectional dataset eligibility rejection
    rejected_count = 0
    rejection_reasons: dict[str, str] = {}
    for card_name, card_payload in sorted(cross_sectional_payloads.items()):
        try:
            validate_timeseries_dataset_eligibility(card_payload, label=card_name)
        except InputError as exc:
            rejected_count += 1
            rejection_reasons[card_name] = str(exc)
    g5_pass = len(cross_sectional_payloads) >= 6 and rejected_count == len(cross_sectional_payloads)
    checks["cross_sectional_dataset_eligibility_rejection"] = {
        "passed": g5_pass,
        "cards_checked": len(cross_sectional_payloads),
        "cards_rejected": rejected_count,
        "rejection_reasons": rejection_reasons,
    }

    # Gate 6: Real tracked closed-circuit perfusion EKF/UKF convergence & SPD
    n_perf = len(tracked_perfusion_series)
    all_perf_psd = all(
        item["paired_ekf"]["all_cov_psd"]
        and item["paired_ukf"]["all_cov_psd"]
        and item["fetal_dropout_ekf"]["all_cov_psd"]
        and item["fetal_dropout_ukf"]["all_cov_psd"]
        for item in tracked_perfusion_series
    )
    all_perf_finite = all(
        item["paired_ekf"]["mean_nis_per_dof"] is not None
        and math.isfinite(item["paired_ekf"]["mean_nis_per_dof"])
        and item["paired_ukf"]["mean_nis_per_dof"] is not None
        and math.isfinite(item["paired_ukf"]["mean_nis_per_dof"])
        and item["fetal_dropout_ekf"]["heldout_fetal_rmse"] is not None
        and math.isfinite(item["fetal_dropout_ekf"]["heldout_fetal_rmse"])
        for item in tracked_perfusion_series
    )
    g6_pass = n_perf >= 8 and all_perf_psd and all_perf_finite
    checks["real_tracked_perfusion_ekf_ukf_convergence"] = {
        "passed": g6_pass,
        "n_tracked_series": n_perf,
        "all_cov_psd": all_perf_psd,
        "all_nis_and_heldout_rmse_finite": all_perf_finite,
    }

    failed_cases = [cid for cid in STATE_ESTIMATION_CHECK_IDS if not checks[cid]["passed"]]
    check_rows = [
        {"case": cid, **checks[cid]}
        for cid in STATE_ESTIMATION_CHECK_IDS
    ]
    return {
        "all_passed": len(failed_cases) == 0,
        "failed_cases": failed_cases,
        "checks": check_rows,
    }
