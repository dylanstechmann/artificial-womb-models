"""Benchmark 2A: Physically separated ex-vivo human placental transport & partial-identifiability suite.

Authorized under Decision D29 (living subpackage ``src/wombmodels/benchmarks/``;
100% Python standard library). Keeps physically distinct experimental regimes
strictly separated without cross-lab parameter borrowing:

* **2A-i Open-circuit single-pass paired drug-vs-antipyrine wash-in**
  (Faure Bardon et al., 2020, ``config/perfusion_observations/faure_bardon_2020_lmv_mbv_s1_source_cells.csv``,
  912 rows, n=5 letermovir + n=3 maribavir). Uses open-circuit single-pass wash-in
  dynamics (no closed-circuit ``Vf/Vm`` ratios), leveraging each cotyledon's
  co-perfused antipyrine across the exact same 19 timepoints (0-90 min) to
  identify cotyledon hydraulic wash-in vs drug-specific tissue lag, with
  per-cotyledon residuals and leave-one-placenta-out cross-validation (LOPO-CV).
* **2A-ii Closed-circuit concentration-space identifiability & profile-likelihood ridge**
  (Mandelbrot et al., 2019, n=5 dolutegravir + antipyrine; Eliesen et al., 2024,
  n=3 tofacitinib + no-placenta system control; plus optional opt-in local
  Mathiesen et al., 2020, n=22 runs / 3,190 rows when explicitly supplied via
  ``--mathiesen``). Fits nested effective concentration-space ``[1/min]`` models
  (``M0`` passive 2-compartment, ``M1`` reversible tissue binding, ``M2``
  irreversible loss/metabolism) with AICc/BIC and LOPO-CV, and explicitly traces
  the ``(Vm/Vf, tissue-sequestration / loss)`` profile-likelihood non-identifiability
  ridge using only each study's own declared protocol bounds.
* **2A-iii Closed 4-part mass balance**
  (Ashley et al., 2022, ``config/observations/ashley_2022_vitamin_d_perfusion_candidate.json``,
  n=5 individual term human placentas). Verifies exact 4-part mass conservation
  (``maternal_loss = fetal_transfer + metabolized + tissue_retained``, residual
  ``<= 1e-12``) and quantifies the exact bias incurred when naive fetal/maternal
  concentration proxies ignore placental metabolism and tissue retention.

Retrospective term ex-vivo placental benchmark only: establishes no prospective
biological validation, clinical relevance, physiological setpoints, protocol
instructions, or continuous human gestation.
"""
from __future__ import annotations

import math
import statistics
from pathlib import Path

from ..artifacts import (
    MAX_JSON_BYTES,
    InputError,
    csv_bytes,
    decode_json,
    json_bytes,
    publish_bundle,
    sha256,
)
from ..physics._fitting import (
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
from ._io import (
    MAX_SERIES,
    MAX_TIMEPOINTS_PER_SERIES,
    build_d29_provenance,
    fmt_opt,
    is_under_artifacts_dir,
    neutralize_csv_formula,
    parse_finite_float,
    preflight_regular_file,
    read_bounded_csv_rows,
    read_bounded_file,
    resolve_repo_root,
    sanitize_md_inline,
)

RESULT_KIND = "dimensional_placental_transport_benchmark"  # SECRETS-GUARD-IGNORE: public bundle kind identifier, not a credential

FAURE_BARDON_REL = Path("config/perfusion_observations/faure_bardon_2020_lmv_mbv_s1_source_cells.csv")
MANDELBROT_REL = Path("config/perfusion_observations/mandelbrot_2019_dolutegravir_s1_cached_values.csv")
ELIESEN_REL = Path("config/perfusion_observations/eliesen_2024_tofacitinib_table_s3.csv")
ASHLEY_REL = Path("config/observations/ashley_2022_vitamin_d_perfusion_candidate.json")

# Declared unmeasured-volume sensitivity grids (strictly per study, zero cross-lab borrowing).
UNMEASURED_VOLUME_RATIO_GRID: tuple[float, ...] = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5)
# Mathiesen 2020 states 100 mL initial closed medium per side and < 3 mL/h fetal volume-loss QC over 6 h.
MATHIESEN_PROTOCOL_RATIO_GRID: tuple[float, ...] = (0.70, 0.85, 1.0, 1.15, 1.30, 1.50)

VALID_RIDGE_MODES: tuple[str, ...] = (
    "M2_irreversible_loss",
    "M1_reversible_tissue",
    "M1_tissue_plus_loss",
)

_KTM_LOG_LO = -14.0
_KTM_FLOOR = math.exp(_KTM_LOG_LO)

OPEN_CIRCUIT_COLUMNS = (
    "study_drug",
    "placenta_label",
    "n_timepoints_fit",
    "ap_ftr_inf",
    "ap_tau_hyd_min",
    "ap_tau_at_sampling_floor",
    "ap_mc_max_over_min",
    "o0_kappa",
    "o0_rmse",
    "o0_aicc",
    "o1_kappa",
    "o1_tau_drug_min",
    "o1_retardation_factor",
    "o1_rmse",
    "o1_aicc",
    "o2_kappa",
    "o2_tau_tissue_min",
    "o2_rmse",
    "o2_aicc",
    "best_by_aicc",
)

CLOSED_CIRCUIT_COLUMNS = (
    "study",
    "placenta_label",
    "unit",
    "model",
    "k_params",
    "k_mf_per_min",
    "k_fm_per_min",
    "k_mt_per_min",
    "k_tm_per_min",
    "K_tissue_equiv",
    "k_loss_per_min",
    "boundary_fallback",
    "rmse",
    "aicc",
    "bic",
    "best_by_aicc",
)

RIDGE_COLUMNS = (
    "study",
    "placenta_label",
    "model",
    "r_vm_over_vf",
    "rmse",
    "profile_delta_nll",
    "k_fm_per_min",
    "k_mf_per_min",
    "k_mt_per_min",
    "k_tm_per_min",
    "ktm_at_lower_bound",
    "K_tissue_equiv",
    "k_loss_per_min",
    "maternal_exit_sum_per_min",
    "distribution_capacity_proxy",
)

ASHLEY_COLUMNS = (
    "placenta_id",
    "maternal_loss_pmol_min_g",
    "fetal_transfer_pmol_min_g",
    "metabolized_pmol_min_g",
    "tissue_retained_pmol_min_g",
    "conservation_abs_residual_pmol_min_g",
    "fraction_fetal_transfer",
    "fraction_metabolized",
    "fraction_tissue_retained",
    "naive_overestimation_factor",
)


def _validate_nonneg_finite(value: float, name: str, *, max_abs: float | None = None) -> float:
    return _validate_finite_float(value, name, nonneg=True, max_abs=max_abs)


def _validate_positive_bounds(bounds: tuple[float, float], name: str) -> tuple[float, float]:
    if not isinstance(bounds, (tuple, list)) or len(bounds) != 2:
        raise InputError(f"Invalid {name}: {bounds!r}")
    lo = _validate_finite_float(bounds[0], f"{name}[0]", positive=True)
    hi = _validate_finite_float(bounds[1], f"{name}[1]", positive=True)
    if hi <= lo:
        raise InputError(f"Invalid {name}: upper bound must exceed lower bound ({bounds!r})")
    return lo, hi


def _int_exp(m: float, t: float) -> float:
    """Exact ``int_0^t exp(-m*s) ds`` without small-``m`` cancellation."""
    if m <= 1e-15:
        return t
    return -math.expm1(-m * t) / m


def _int_t_exp(m: float, t: float) -> float:
    """Exact ``int_0^t s * exp(-m*s) ds`` without small-``m`` cancellation."""
    if m <= 1e-15:
        return 0.5 * t * t
    mt = m * t
    if mt < 1e-4:
        return t * t * (0.5 - mt / 3.0 + (mt * mt) / 8.0 - (mt ** 3) / 30.0)
    return (1.0 - (1.0 + mt) * math.exp(-mt)) / (m * m)


def _conv_exp(k: float, m: float, t: float) -> float:
    """Exact ``int_0^t exp(-k*(t-s)) * exp(-m*s) ds`` without near-resonant cancellation."""
    dm = (k - m) * t
    if abs(dm) < 1e-7:
        return math.exp(-m * t) * t * (1.0 - 0.5 * dm + (dm * dm) / 6.0 - (dm ** 3) / 24.0)
    return (math.exp(-m * t) - math.exp(-k * t)) / (k - m)


def _conv_t_exp(k: float, m: float, t: float) -> float:
    """Exact ``int_0^t exp(-k*(t-s)) * s * exp(-m*s) ds`` without near-resonant cancellation."""
    dm = (k - m) * t
    if abs(dm) < 1e-4:
        return math.exp(-m * t) * (t * t) * (
            0.5 - dm / 6.0 + (dm * dm) / 24.0 - (dm ** 3) / 120.0 + (dm ** 4) / 720.0
        )
    return (t * math.exp(-m * t) - _conv_exp(k, m, t)) / (k - m)


def _eval_two_mode_series(
    times: list[float],
    y0: float,
    dy0: float,
    m1: float,
    m2: float,
    *,
    eq: float = 0.0,
) -> list[float]:
    """Evaluate ``eq + y(t)`` where ``y'' + (m1+m2) y' + (m1*m2) y = 0``, ``y(0)=y0-eq``, ``y'(0)=dy0``."""
    u0 = y0 - eq
    if abs(m1 - m2) < 1e-12:
        p1 = dy0 + m1 * u0
        return [y0 if t == 0.0 else eq + (u0 + p1 * t) * math.exp(-m1 * t) for t in times]
    diff = m1 - m2
    a1 = -(dy0 + m2 * u0) / diff
    a2 = (dy0 + m1 * u0) / diff
    return [y0 if t == 0.0 else eq + a1 * math.exp(-m1 * t) + a2 * math.exp(-m2 * t) for t in times]


def _integrate_tissue_from_two_mode_cm(
    times: list[float],
    k_mt: float,
    k_tm: float,
    c_m0: float,
    dcm0: float,
    m1: float,
    m2: float,
    *,
    c_eq: float = 0.0,
) -> list[float]:
    """Compute exact ``X_t(t) = k_mt * int_0^t exp(-k_tm*(t-s)) * C_m(s) ds`` without cancellation."""
    u0 = c_m0 - c_eq
    if abs(m1 - m2) < 1e-12:
        p1 = dcm0 + m1 * u0
        return [
            0.0
            if t == 0.0
            else k_mt * (
                c_eq * _int_exp(k_tm, t)
                + u0 * _conv_exp(k_tm, m1, t)
                + p1 * _conv_t_exp(k_tm, m1, t)
            )
            for t in times
        ]
    diff = m1 - m2
    a1 = -(dcm0 + m2 * u0) / diff
    a2 = (dcm0 + m1 * u0) / diff
    return [
        0.0
        if t == 0.0
        else k_mt * (
            c_eq * _int_exp(k_tm, t)
            + a1 * _conv_exp(k_tm, m1, t)
            + a2 * _conv_exp(k_tm, m2, t)
        )
        for t in times
    ]


# ---------------------------------------------------------------------------
# Open-circuit single-pass wash-in solvers (2A-i; zero closed-circuit Vf/Vm)
# ---------------------------------------------------------------------------


def solve_open_circuit_washin(times: list[float], ftr_inf: float, tau_min: float) -> list[float]:
    """Single-pass open-circuit wash-in transfer ratio ``FTR(t) = FTR_inf * (1 - exp(-t / tau))``."""
    _validate_times(times)
    ftr_f = _validate_finite_float(ftr_inf, "ftr_inf", nonneg=True)
    tau_f = _validate_finite_float(tau_min, "tau_min", positive=True)
    return [0.0 if t <= 0.0 else ftr_f * (1.0 - math.exp(-t / tau_f)) for t in times]


def solve_open_circuit_two_stage(
    times: list[float],
    ftr_inf: float,
    tau_hyd: float,
    tau_tissue: float,
) -> list[float]:
    """Open-circuit 2-stage series wash-in (cotyledon hydraulic ``tau_hyd`` + drug tissue lag ``tau_tissue``).

    Exact step response of:
        ``tau_hyd * dx/dt + x = ftr_inf``, ``tau_tissue * dy/dt + y = x``, ``x(0) = y(0) = 0``.
    """
    _validate_times(times)
    ftr_f = _validate_finite_float(ftr_inf, "ftr_inf", nonneg=True)
    th = _validate_finite_float(tau_hyd, "tau_hyd", positive=True)
    tt = _validate_finite_float(tau_tissue, "tau_tissue", nonneg=True)
    if tt <= 1e-12:
        return solve_open_circuit_washin(times, ftr_f, th)
    if abs(th - tt) <= 1e-7 * max(th, tt, 1.0):
        tau = 0.5 * (th + tt)
        return [
            0.0 if t <= 0.0 else ftr_f * (1.0 - (1.0 + t / tau) * math.exp(-t / tau))
            for t in times
        ]
    denom = th - tt
    return [
        0.0
        if t <= 0.0
        else ftr_f * (1.0 - (th * math.exp(-t / th) - tt * math.exp(-t / tt)) / denom)
        for t in times
    ]


def _fit_open_circuit_1d(
    times: list[float],
    ftr_obs: list[float],
    basis_fn,
    bounds: tuple[float, float],
    bounds_name: str,
) -> tuple[float, float, float, list[float]]:
    """Shared validated 1D log-grid + golden-section open-circuit fitter with exact linear FTR projection."""
    _validate_times(times, min_points=1)
    if not isinstance(ftr_obs, (list, tuple)) or len(times) != len(ftr_obs):
        raise InputError("Open-circuit times and ftr_obs must have identical non-empty lengths")
    obs = [_validate_finite_float(y, "ftr_obs", max_abs=MAX_OBS_MAGNITUDE) for y in ftr_obs]
    lo_b, hi_b = _validate_positive_bounds(bounds, bounds_name)
    lo, hi = math.log(lo_b), math.log(hi_b)

    def eval_log_tau(log_tau: float) -> tuple[float, float, float, list[float]]:
        tau = math.exp(_clamp(log_tau, lo, hi))
        basis = basis_fn(tau)
        bb = sum(b * b for b in basis)
        by = sum(b * y for b, y in zip(basis, obs))
        ftr_inf = _clamp(by / bb, 1e-6, 1.5) if bb > 1e-15 else 0.0
        sse = sum((ftr_inf * b - y) ** 2 for b, y in zip(basis, obs))
        return sse, ftr_inf, tau, basis

    best_log = _golden_section_1d(lambda x: eval_log_tau(x)[0], lo, hi, n_grid=48, n_iter=40)
    sse, ftr_inf, tau, basis = eval_log_tau(best_log)
    pred = [ftr_inf * b for b in basis]
    return sse, ftr_inf, tau, pred


def fit_open_circuit_single_exp(
    times: list[float],
    ftr_obs: list[float],
    *,
    tau_bounds: tuple[float, float] = (0.25, 180.0),
) -> dict:
    """Fit ``FTR(t) = ftr_inf * (1 - exp(-t / tau))`` using exact optimal ``ftr_inf(tau)`` projection."""
    sse, ftr_inf, tau, pred = _fit_open_circuit_1d(
        times,
        ftr_obs,
        lambda t_val: [0.0 if t <= 0.0 else 1.0 - math.exp(-t / t_val) for t in times],
        tau_bounds,
        "tau_bounds",
    )
    return {
        "ftr_inf": ftr_inf,
        "tau_min": tau,
        "sse": sse,
        "rmse": math.sqrt(sse / len(times)),
        "r_squared": _r_squared(ftr_obs, pred),
        "predicted": pred,
    }


def fit_open_circuit_two_stage(
    times: list[float],
    ftr_obs: list[float],
    tau_hyd: float,
    *,
    tau_tissue_bounds: tuple[float, float] = (0.1, 180.0),
) -> dict:
    """Fit open-circuit 2-stage ``(ftr_inf, tau_tissue)`` given fixed cotyledon ``tau_hyd``."""
    th = _validate_finite_float(tau_hyd, "tau_hyd", positive=True)
    sse, ftr_inf, tt, pred = _fit_open_circuit_1d(
        times,
        ftr_obs,
        lambda tt_val: solve_open_circuit_two_stage(times, 1.0, th, tt_val),
        tau_tissue_bounds,
        "tau_tissue_bounds",
    )
    return {
        "ftr_inf": ftr_inf,
        "tau_tissue_min": tt,
        "sse": sse,
        "rmse": math.sqrt(sse / len(times)),
        "r_squared": _r_squared(ftr_obs, pred),
        "predicted": pred,
    }


# ---------------------------------------------------------------------------
# Closed-circuit concentration-space [1/min] ODE solvers (2A-ii)
# ---------------------------------------------------------------------------


def _ensure_finite_series(*series: list[float], label: str) -> None:
    for seq in series:
        for val in seq:
            if not math.isfinite(val):
                raise InputError(f"Non-finite concentration produced in {label}")


def _solve_closed_m0_cm_cf(
    times: list[float],
    c_m0: float,
    k_mf: float,
    k_fm: float,
    c_f0: float,
) -> tuple[list[float], list[float]]:
    lam = k_mf + k_fm
    if not math.isfinite(lam):
        raise InputError("Non-finite rate sum in solve_closed_m0")
    if lam <= 1e-15:
        return [c_m0 for _ in times], [c_f0 for _ in times]
    c_eq = (k_fm * c_m0 + k_mf * c_f0) / lam
    if not math.isfinite(c_eq):
        raise InputError("Non-finite equilibrium concentration in solve_closed_m0")
    cm = [c_m0 if t == 0.0 else c_eq + (c_m0 - c_eq) * math.exp(-lam * t) for t in times]
    cf = [c_f0 if t == 0.0 else c_eq + (c_f0 - c_eq) * math.exp(-lam * t) for t in times]
    return cm, cf


def solve_closed_m0(
    times: list[float],
    c_m0: float,
    k_mf: float,
    k_fm: float,
    c_f0: float = 0.0,
) -> tuple[list[float], list[float]]:
    """Exact solution of passive 2-compartment closed-circuit exchange in concentration space [1/min].

        ``dC_m/dt = -k_mf * (C_m - C_f)``
        ``dC_f/dt =  k_fm * (C_m - C_f)``
    """
    _validate_times(times, max_abs=None)
    cm, cf = _solve_closed_m0_cm_cf(
        times,
        _validate_nonneg_finite(c_m0, "c_m0"),
        _validate_nonneg_finite(k_mf, "k_mf"),
        _validate_nonneg_finite(k_fm, "k_fm"),
        _validate_nonneg_finite(c_f0, "c_f0"),
    )
    _ensure_finite_series(cm, cf, label="solve_closed_m0")
    return cm, cf


def _solve_closed_m2_cm_cf(
    times: list[float],
    c_m0: float,
    k_mf: float,
    k_fm: float,
    k_loss: float,
    c_f0: float,
) -> tuple[list[float], list[float]]:
    if k_loss <= 1e-15:
        return _solve_closed_m0_cm_cf(times, c_m0, k_mf, k_fm, c_f0)
    a = k_mf + k_loss
    b = a + k_fm
    s = math.hypot(a - k_fm, 2.0 * math.sqrt(k_mf) * math.sqrt(k_fm))
    m1 = 0.5 * (b + s)
    m2 = k_loss * (k_fm / m1) if m1 > 0.0 else 0.0
    dcm0 = -a * c_m0 + k_mf * c_f0
    dcf0 = k_fm * (c_m0 - c_f0)
    if not all(math.isfinite(val) for val in (a, b, s, m1, m2, dcm0, dcf0)):
        raise InputError("Non-finite rate parameters or eigenvalues in solve_closed_m2")
    cm = _eval_two_mode_series(times, c_m0, dcm0, m1, m2)
    cf = _eval_two_mode_series(times, c_f0, dcf0, m1, m2)
    return cm, cf


def solve_closed_m2(
    times: list[float],
    c_m0: float,
    k_mf: float,
    k_fm: float,
    k_loss: float,
    c_f0: float = 0.0,
) -> tuple[list[float], list[float]]:
    """Exact solution of 2-compartment exchange + irreversible maternal/tissue loss [1/min].

        ``dC_m/dt = -(k_mf + k_loss) * C_m + k_mf * C_f``
        ``dC_f/dt =  k_fm * (C_m - C_f)``
    """
    _validate_times(times, max_abs=None)
    cm, cf = _solve_closed_m2_cm_cf(
        times,
        _validate_nonneg_finite(c_m0, "c_m0"),
        _validate_nonneg_finite(k_mf, "k_mf"),
        _validate_nonneg_finite(k_fm, "k_fm"),
        _validate_nonneg_finite(k_loss, "k_loss"),
        _validate_nonneg_finite(c_f0, "c_f0"),
    )
    _ensure_finite_series(cm, cf, label="solve_closed_m2")
    return cm, cf


def _solve_closed_m1_unchecked(
    times: list[float],
    c_m0: float,
    k_mf: float,
    k_fm: float,
    k_mt: float,
    k_tm: float,
    c_f0: float,
    *,
    need_xt: bool = True,
) -> tuple[list[float], list[float], list[float]]:
    if k_mt <= 1e-15:
        cm, cf = _solve_closed_m0_cm_cf(times, c_m0, k_mf, k_fm, c_f0)
        return cm, cf, ([0.0 for _ in times] if need_xt else [])
    if k_tm <= 1e-15:
        return _solve_closed_m1_loss_unchecked(
            times, c_m0, k_mf, k_fm, k_mt, 0.0, 0.0, c_f0, need_xt=need_xt
        )
    if k_fm <= 1e-15:
        return _solve_closed_m1_loss_unchecked(
            times, c_m0, k_mf, 0.0, k_mt, k_tm, 0.0, c_f0, need_xt=need_xt
        )

    b = k_mf + k_fm + k_mt + k_tm
    scale = max(k_mf, k_fm, k_mt, k_tm, 1e-30)
    bs = b / scale
    cs = (
        (k_mf / scale) * (k_tm / scale)
        + (k_mt / scale) * (k_fm / scale)
        + (k_tm / scale) * (k_fm / scale)
    )
    s = scale * math.sqrt(max(0.0, bs * bs - 4.0 * cs))
    m1 = 0.5 * (b + s)
    m2 = (
        k_mf * (k_tm / m1) + k_mt * (k_fm / m1) + k_tm * (k_fm / m1)
        if m1 > 0.0
        else 0.0
    )
    k_t = k_mt / k_tm
    denom_eq = k_fm * (1.0 + k_t) + k_mf
    c_eq = (k_fm * c_m0 + k_mf * c_f0) / denom_eq if denom_eq > 0.0 else 0.0
    dcm0 = -(k_mf + k_mt) * c_m0 + k_mf * c_f0
    dcf0 = k_fm * (c_m0 - c_f0)
    if not all(math.isfinite(val) for val in (b, s, m1, m2, c_eq, dcm0, dcf0)):
        raise InputError("Non-finite rate parameters or eigenvalues in solve_closed_m1")
    cm = _eval_two_mode_series(times, c_m0, dcm0, m1, m2, eq=c_eq)
    cf = _eval_two_mode_series(times, c_f0, dcf0, m1, m2, eq=c_eq)
    xt = (
        _integrate_tissue_from_two_mode_cm(times, k_mt, k_tm, c_m0, dcm0, m1, m2, c_eq=c_eq)
        if need_xt
        else []
    )
    return cm, cf, xt


def solve_closed_m1(
    times: list[float],
    c_m0: float,
    k_mf: float,
    k_fm: float,
    k_mt: float,
    k_tm: float,
    c_f0: float = 0.0,
) -> tuple[list[float], list[float], list[float]]:
    """Exact solution of 3-compartment reversible tissue-binding model in concentration space [1/min].

        ``dC_m/dt = -(k_mf + k_mt) * C_m + k_tm * X_t + k_mf * C_f``
        ``dX_t/dt =  k_mt * C_m - k_tm * X_t``
        ``dC_f/dt =  k_fm * (C_m - C_f)``

    Returns ``(C_m(t), C_f(t), X_t(t))`` satisfying exact conservation
    ``C_m(t) + X_t(t) + (k_mf / k_fm) * C_f(t) == C_m0 + (k_mf / k_fm) * C_f0``.
    """
    _validate_times(times, max_abs=None)
    cm, cf, xt = _solve_closed_m1_unchecked(
        times,
        _validate_nonneg_finite(c_m0, "c_m0"),
        _validate_nonneg_finite(k_mf, "k_mf"),
        _validate_nonneg_finite(k_fm, "k_fm"),
        _validate_nonneg_finite(k_mt, "k_mt"),
        _validate_nonneg_finite(k_tm, "k_tm"),
        _validate_nonneg_finite(c_f0, "c_f0"),
        need_xt=True,
    )
    _ensure_finite_series(cm, cf, xt, label="solve_closed_m1")
    return cm, cf, xt


def _solve_closed_m1_loss_unchecked(
    times: list[float],
    c_m0: float,
    k_mf: float,
    k_fm: float,
    k_mt: float,
    k_tm: float,
    k_loss: float,
    c_f0: float,
    *,
    need_xt: bool = True,
) -> tuple[list[float], list[float], list[float]]:
    if k_mt <= 1e-15:
        cm, cf = _solve_closed_m2_cm_cf(times, c_m0, k_mf, k_fm, k_loss, c_f0)
        return cm, cf, ([0.0 for _ in times] if need_xt else [])
    if k_tm <= 1e-15:
        # Exact irreversible tissue trapping + irreversible loss: (Cm, Cf) solves M2(k_loss + k_mt),
        # and Xt(t) = k_mt * int_0^t Cm(s) ds without cancellation.
        k_tot = k_loss + k_mt
        a = k_mf + k_tot
        b = a + k_fm
        s = math.hypot(a - k_fm, 2.0 * math.sqrt(k_mf) * math.sqrt(k_fm))
        m1 = 0.5 * (b + s)
        m2 = k_tot * (k_fm / m1) if m1 > 0.0 else 0.0
        dcm0 = -a * c_m0 + k_mf * c_f0
        dcf0 = k_fm * (c_m0 - c_f0)
        if not all(math.isfinite(val) for val in (k_tot, a, b, s, m1, m2, dcm0, dcf0)):
            raise InputError("Non-finite rate parameters or eigenvalues in solve_closed_m1_loss")
        cm = _eval_two_mode_series(times, c_m0, dcm0, m1, m2)
        cf = _eval_two_mode_series(times, c_f0, dcf0, m1, m2)
        if not need_xt:
            return cm, cf, []
        if abs(m1 - m2) < 1e-12:
            p1 = dcm0 + m1 * c_m0
            xt = [
                0.0 if t == 0.0 else k_mt * (c_m0 * _int_exp(m1, t) + p1 * _int_t_exp(m1, t))
                for t in times
            ]
        else:
            diff = m1 - m2
            a1 = -(dcm0 + m2 * c_m0) / diff
            a2 = (dcm0 + m1 * c_m0) / diff
            xt = [
                0.0 if t == 0.0 else k_mt * (a1 * _int_exp(m1, t) + a2 * _int_exp(m2, t))
                for t in times
            ]
        return cm, cf, xt
    if k_fm <= 1e-15:
        # Exact zero fetal transfer: Cf(t) == c_f0 constant; (Cm, Xt) is a 2x2 forced linear ODE.
        cf = [c_f0 for _ in times]
        if k_mf + k_loss <= 1e-15:
            lam = k_mt + k_tm
            if not math.isfinite(lam):
                raise InputError("Non-finite rate sum in solve_closed_m1_loss")
            c_eq = c_m0 * (k_tm / lam)
            cm = [c_m0 if t == 0.0 else c_eq + (c_m0 - c_eq) * math.exp(-lam * t) for t in times]
            xt = (
                [0.0 if t == 0.0 else c_m0 * (k_mt / lam) * (-math.expm1(-lam * t)) for t in times]
                if need_xt
                else []
            )
            return cm, cf, xt
        a = k_mf + k_mt + k_loss
        c_meq = (k_mf * c_f0) / (k_mf + k_loss)
        b = a + k_tm
        s = math.hypot(a - k_tm, 2.0 * math.sqrt(k_mt) * math.sqrt(k_tm))
        m1 = 0.5 * (b + s)
        m2 = (k_mf + k_loss) * (k_tm / m1) if m1 > 0.0 else 0.0
        dcm0 = -a * c_m0 + k_mf * c_f0
        if not all(math.isfinite(val) for val in (a, b, s, m1, m2, c_meq, dcm0)):
            raise InputError("Non-finite rate parameters or eigenvalues in solve_closed_m1_loss")
        cm = _eval_two_mode_series(times, c_m0, dcm0, m1, m2, eq=c_meq)
        xt = (
            _integrate_tissue_from_two_mode_cm(times, k_mt, k_tm, c_m0, dcm0, m1, m2, c_eq=c_meq)
            if need_xt
            else []
        )
        return cm, cf, xt
    if k_loss <= 1e-15:
        return _solve_closed_m1_unchecked(times, c_m0, k_mf, k_fm, k_mt, k_tm, c_f0, need_xt=need_xt)
    if k_mf <= 1e-15:
        # Exact zero maternal back-flux: (Cm, Xt) decouples; Cf integrates Cm via integrating factor.
        a = k_mt + k_loss
        b = a + k_tm
        s = math.hypot(a - k_tm, 2.0 * math.sqrt(k_mt) * math.sqrt(k_tm))
        m1 = 0.5 * (b + s)
        m2 = k_loss * (k_tm / m1) if m1 > 0.0 else 0.0
        dcm0 = -a * c_m0
        dxt0 = k_mt * c_m0
        if not all(math.isfinite(val) for val in (a, b, s, m1, m2, dcm0, dxt0)):
            raise InputError("Non-finite rate parameters or eigenvalues in solve_closed_m1_loss")
        if abs(m1 - m2) < 1e-12:
            p1 = dcm0 + m1 * c_m0
            cm = [c_m0 if t == 0.0 else (c_m0 + p1 * t) * math.exp(-m1 * t) for t in times]
            xt = (
                [0.0 if t == 0.0 else dxt0 * t * math.exp(-m1 * t) for t in times]
                if need_xt
                else []
            )
            cf = [
                c_f0
                if t == 0.0
                else c_f0 * math.exp(-k_fm * t)
                + k_fm * (c_m0 * _conv_exp(k_fm, m1, t) + p1 * _conv_t_exp(k_fm, m1, t))
                for t in times
            ]
        else:
            diff = m1 - m2
            a1 = -(dcm0 + m2 * c_m0) / diff
            a2 = (dcm0 + m1 * c_m0) / diff
            cm = [c_m0 if t == 0.0 else a1 * math.exp(-m1 * t) + a2 * math.exp(-m2 * t) for t in times]
            if need_xt:
                x1 = -dxt0 / diff
                x2 = dxt0 / diff
                xt = [0.0 if t == 0.0 else x1 * math.exp(-m1 * t) + x2 * math.exp(-m2 * t) for t in times]
            else:
                xt = []
            cf = [
                c_f0
                if t == 0.0
                else c_f0 * math.exp(-k_fm * t)
                + k_fm * (a1 * _conv_exp(k_fm, m1, t) + a2 * _conv_exp(k_fm, m2, t))
                for t in times
            ]
        return cm, cf, xt

    a = k_mf + k_mt + k_loss
    d1 = math.sqrt(k_tm / k_mt)
    d2 = math.sqrt(k_mf / k_fm)
    s1 = math.sqrt(k_mt) * math.sqrt(k_tm)
    s2 = math.sqrt(k_mf) * math.sqrt(k_fm)
    if d1 <= 0.0 or d2 <= 0.0 or not all(math.isfinite(val) for val in (a, d1, d2, s1, s2)):
        raise InputError("Non-finite symmetrized rate matrix in solve_closed_m1_loss")
    s00, s11, s22 = -a, -k_tm, -k_fm
    s01, s02, s12 = s1, s2, 0.0
    v00, v01, v02 = 1.0, 0.0, 0.0
    v10, v11, v12 = 0.0, 1.0, 0.0
    v20, v21, v22 = 0.0, 0.0, 1.0
    mat_scale = max(a + k_tm + k_fm, 1e-30)
    if not math.isfinite(mat_scale):
        raise InputError("Non-finite rate scale in solve_closed_m1_loss")
    tol_off = 1e-15 * mat_scale
    _hypot = math.hypot
    for _ in range(20):
        if abs(s01) + abs(s02) + abs(s12) <= tol_off:
            break
        # (p, q) = (0, 1), r = 2
        if abs(s01) > 1e-30 * max(abs(s00), abs(s11), 1e-30):
            tau = (s11 - s00) / (2.0 * s01)
            h_tau = _hypot(1.0, tau)
            t_rot = (1.0 / (tau + h_tau)) if tau >= 0.0 else (-1.0 / (-tau + h_tau))
            c_rot = 1.0 / _hypot(1.0, t_rot)
            s_rot = t_rot * c_rot
            s00, s11 = s00 - t_rot * s01, s11 + t_rot * s01
            s01 = 0.0
            s02, s12 = c_rot * s02 - s_rot * s12, s_rot * s02 + c_rot * s12
            v00, v01 = c_rot * v00 - s_rot * v01, s_rot * v00 + c_rot * v01
            v10, v11 = c_rot * v10 - s_rot * v11, s_rot * v10 + c_rot * v11
            v20, v21 = c_rot * v20 - s_rot * v21, s_rot * v20 + c_rot * v21
        # (p, q) = (0, 2), r = 1
        if abs(s02) > 1e-30 * max(abs(s00), abs(s22), 1e-30):
            tau = (s22 - s00) / (2.0 * s02)
            h_tau = _hypot(1.0, tau)
            t_rot = (1.0 / (tau + h_tau)) if tau >= 0.0 else (-1.0 / (-tau + h_tau))
            c_rot = 1.0 / _hypot(1.0, t_rot)
            s_rot = t_rot * c_rot
            s00, s22 = s00 - t_rot * s02, s22 + t_rot * s02
            s02 = 0.0
            s01, s12 = c_rot * s01 - s_rot * s12, s_rot * s01 + c_rot * s12
            v00, v02 = c_rot * v00 - s_rot * v02, s_rot * v00 + c_rot * v02
            v10, v12 = c_rot * v10 - s_rot * v12, s_rot * v10 + c_rot * v12
            v20, v22 = c_rot * v20 - s_rot * v22, s_rot * v20 + c_rot * v22
        # (p, q) = (1, 2), r = 0
        if abs(s12) > 1e-30 * max(abs(s11), abs(s22), 1e-30):
            tau = (s22 - s11) / (2.0 * s12)
            h_tau = _hypot(1.0, tau)
            t_rot = (1.0 / (tau + h_tau)) if tau >= 0.0 else (-1.0 / (-tau + h_tau))
            c_rot = 1.0 / _hypot(1.0, t_rot)
            s_rot = t_rot * c_rot
            s11, s22 = s11 - t_rot * s12, s22 + t_rot * s12
            s12 = 0.0
            s01, s02 = c_rot * s01 - s_rot * s02, s_rot * s01 + c_rot * s02
            v01, v02 = c_rot * v01 - s_rot * v02, s_rot * v01 + c_rot * v02
            v11, v12 = c_rot * v11 - s_rot * v12, s_rot * v11 + c_rot * v12
            v21, v22 = c_rot * v21 - s_rot * v22, s_rot * v21 + c_rot * v22

    lam0, lam1, lam2 = s00, s11, s22
    if not (math.isfinite(lam0) and math.isfinite(lam1) and math.isfinite(lam2)):
        raise InputError("Non-finite eigenvalues in solve_closed_m1_loss")
    y0_0, y0_2 = c_m0, d2 * c_f0
    c0 = v00 * y0_0 + v20 * y0_2
    c1 = v01 * y0_0 + v21 * y0_2
    c2 = v02 * y0_0 + v22 * y0_2
    m0, m1_c, m2_c = v00 * c0, v01 * c1, v02 * c2
    inv_d2 = 1.0 / d2
    f0, f1, f2 = v20 * c0 * inv_d2, v21 * c1 * inv_d2, v22 * c2 * inv_d2
    if not all(math.isfinite(val) for val in (y0_2, m0, m1_c, m2_c, f0, f1, f2)):
        raise InputError("Non-finite modal amplitudes in solve_closed_m1_loss")
    _exp = math.exp
    if need_xt:
        inv_d1 = 1.0 / d1
        x0, x1, x2 = v10 * c0 * inv_d1, v11 * c1 * inv_d1, v12 * c2 * inv_d1
        if not (math.isfinite(x0) and math.isfinite(x1) and math.isfinite(x2)):
            raise InputError("Non-finite tissue modal amplitudes in solve_closed_m1_loss")
        cm_out: list[float] = []
        cf_out: list[float] = []
        xt_out: list[float] = []
        for t in times:
            if t == 0.0:
                cm_out.append(c_m0)
                cf_out.append(c_f0)
                xt_out.append(0.0)
                continue
            e0 = _exp(lam0 * t) if lam0 < 0.0 else 1.0
            e1 = _exp(lam1 * t) if lam1 < 0.0 else 1.0
            e2 = _exp(lam2 * t) if lam2 < 0.0 else 1.0
            cm_out.append(m0 * e0 + m1_c * e1 + m2_c * e2)
            cf_out.append(f0 * e0 + f1 * e1 + f2 * e2)
            xt_out.append(x0 * e0 + x1 * e1 + x2 * e2)
        return cm_out, cf_out, xt_out
    cm_out = []
    cf_out = []
    for t in times:
        if t == 0.0:
            cm_out.append(c_m0)
            cf_out.append(c_f0)
            continue
        e0 = _exp(lam0 * t) if lam0 < 0.0 else 1.0
        e1 = _exp(lam1 * t) if lam1 < 0.0 else 1.0
        e2 = _exp(lam2 * t) if lam2 < 0.0 else 1.0
        cm_out.append(m0 * e0 + m1_c * e1 + m2_c * e2)
        cf_out.append(f0 * e0 + f1 * e1 + f2 * e2)
    return cm_out, cf_out, []


def solve_closed_m1_loss(
    times: list[float],
    c_m0: float,
    k_mf: float,
    k_fm: float,
    k_mt: float,
    k_tm: float,
    k_loss: float,
    c_f0: float = 0.0,
) -> tuple[list[float], list[float], list[float]]:
    """Exact 3x3 real-symmetric eigendecomposition solver for combined reversible tissue + irreversible loss.

    Symmetrizes ``A`` via ``S = D A D^-1`` with ``D = diag(1, sqrt(k_tm/k_mt), sqrt(k_mf/k_fm))``,
    diagonalizes ``S`` to ``~1e-15`` with cyclic 3x3 Jacobi rotations, and uses exact closed-form
    decoupled branches when any rate ``k_mt``, ``k_tm``, ``k_mf``, ``k_fm``, or ``k_loss`` sits at
    zero so no ``1/sqrt(eps)`` cancellation can occur.
    """
    _validate_times(times, max_abs=None)
    cm, cf, xt = _solve_closed_m1_loss_unchecked(
        times,
        _validate_nonneg_finite(c_m0, "c_m0"),
        _validate_nonneg_finite(k_mf, "k_mf"),
        _validate_nonneg_finite(k_fm, "k_fm"),
        _validate_nonneg_finite(k_mt, "k_mt"),
        _validate_nonneg_finite(k_tm, "k_tm"),
        _validate_nonneg_finite(k_loss, "k_loss"),
        _validate_nonneg_finite(c_f0, "c_f0"),
        need_xt=True,
    )
    _ensure_finite_series(cm, cf, xt, label="solve_closed_m1_loss")
    return cm, cf, xt


def solve_closed_m1_loss_rk4(
    times: list[float],
    c_m0: float,
    k_mf: float,
    k_fm: float,
    k_mt: float,
    k_tm: float,
    k_loss: float,
    c_f0: float = 0.0,
) -> tuple[list[float], list[float], list[float]]:
    """Adaptive-substep RK4 solver for combined reversible tissue binding + irreversible loss.

    Used to cross-verify exact closed-form ``M0/M1/M2/M1+loss`` solutions. Fails closed
    with ``InputError`` if the step stability bound ``h * max_rate > 2.0`` is exceeded
    or a non-finite state occurs.
    """
    _validate_times(times, max_abs=None)
    c_m0 = _validate_nonneg_finite(c_m0, "c_m0")
    k_mf = _validate_nonneg_finite(k_mf, "k_mf")
    k_fm = _validate_nonneg_finite(k_fm, "k_fm")
    k_mt = _validate_nonneg_finite(k_mt, "k_mt")
    k_tm = _validate_nonneg_finite(k_tm, "k_tm")
    k_loss = _validate_nonneg_finite(k_loss, "k_loss")
    c_f0 = _validate_nonneg_finite(c_f0, "c_f0")
    u0, u1, u2 = c_m0, 0.0, c_f0
    t_cur = 0.0
    cm_out: list[float] = []
    cf_out: list[float] = []
    xt_out: list[float] = []
    a = k_mf + k_mt + k_loss
    max_rate = max(a, k_tm, k_fm, 1e-6)
    for t_tar in times:
        dt_span = t_tar - t_cur
        if dt_span <= 0.0:
            cm_out.append(u0)
            cf_out.append(u2)
            xt_out.append(u1)
            continue
        req = dt_span * max(max_rate, 0.05) * 80.0
        n_steps = 8000 if (not math.isfinite(req) or req >= 8000.0) else max(4, int(math.ceil(req)))
        h = dt_span / n_steps
        if not math.isfinite(h * max_rate) or h * max_rate > 2.0:
            raise InputError(
                f"RK4 stability bound exceeded (h * max_rate = {h * max_rate:.3g} > 2.0); "
                "use exact closed-form solver for stiff rates"
            )
        for _ in range(n_steps):
            k10 = -a * u0 + k_tm * u1 + k_mf * u2
            k11 = k_mt * u0 - k_tm * u1
            k12 = k_fm * (u0 - u2)
            v0, v1, v2 = u0 + 0.5 * h * k10, u1 + 0.5 * h * k11, u2 + 0.5 * h * k12
            k20 = -a * v0 + k_tm * v1 + k_mf * v2
            k21 = k_mt * v0 - k_tm * v1
            k22 = k_fm * (v0 - v2)
            v0, v1, v2 = u0 + 0.5 * h * k20, u1 + 0.5 * h * k21, u2 + 0.5 * h * k22
            k30 = -a * v0 + k_tm * v1 + k_mf * v2
            k31 = k_mt * v0 - k_tm * v1
            k32 = k_fm * (v0 - v2)
            v0, v1, v2 = u0 + h * k30, u1 + h * k31, u2 + h * k32
            k40 = -a * v0 + k_tm * v1 + k_mf * v2
            k41 = k_mt * v0 - k_tm * v1
            k42 = k_fm * (v0 - v2)
            u0 += (h / 6.0) * (k10 + 2.0 * k20 + 2.0 * k30 + k40)
            u1 += (h / 6.0) * (k11 + 2.0 * k21 + 2.0 * k31 + k41)
            u2 += (h / 6.0) * (k12 + 2.0 * k22 + 2.0 * k32 + k42)
            if not (math.isfinite(u0) and math.isfinite(u1) and math.isfinite(u2)):
                raise InputError("Non-finite state encountered during RK4 integration")
        t_cur = t_tar
        cm_out.append(u0)
        cf_out.append(u2)
        xt_out.append(u1)
    return cm_out, cf_out, xt_out


# ---------------------------------------------------------------------------
# Fitting closed-circuit nested models M0, M1, M2
# ---------------------------------------------------------------------------


def _bounded_ratio(raw_z: float, r_bounds: tuple[float, float]) -> float:
    lo, hi = r_bounds
    sig = _sigmoid(_clamp(raw_z, -20.0, 20.0))
    return lo + (hi - lo) * sig


def _optimal_affine_c0(
    cm_u: list[float],
    cf_u: list[float],
    cm_obs: list[float],
    cf_obs: list[float],
    c_m0_lo: float,
    c_m0_hi: float,
    cm_base: list[float] | None = None,
    cf_base: list[float] | None = None,
) -> tuple[float, float]:
    """Exact affine projection of ``c_m0 in [c_m0_lo, c_m0_hi]`` for linear ODEs with arbitrary ``c_f0``."""
    uu = 0.0
    ur = 0.0
    if cm_base is None or cf_base is None:
        for u, y in zip(cm_u, cm_obs):
            uu += u * u
            ur += u * y
        for u, y in zip(cf_u, cf_obs):
            uu += u * u
            ur += u * y
        c0 = _clamp(ur / uu, c_m0_lo, c_m0_hi) if uu > 1e-18 else c_m0_lo
        sse = (
            sum((c0 * u - y) ** 2 for u, y in zip(cm_u, cm_obs))
            + sum((c0 * u - y) ** 2 for u, y in zip(cf_u, cf_obs))
        )
        return c0, sse
    for u, y, b in zip(cm_u, cm_obs, cm_base):
        r = y - b
        uu += u * u
        ur += u * r
    for u, y, b in zip(cf_u, cf_obs, cf_base):
        r = y - b
        uu += u * u
        ur += u * r
    c0 = _clamp(ur / uu, c_m0_lo, c_m0_hi) if uu > 1e-18 else c_m0_lo
    sse = (
        sum((c0 * u + b - y) ** 2 for u, y, b in zip(cm_u, cm_obs, cm_base))
        + sum((c0 * u + b - y) ** 2 for u, y, b in zip(cf_u, cf_obs, cf_base))
    )
    return c0, sse


def _cm0_bounds(cm_obs: list[float]) -> tuple[float, float]:
    """Anchor ``c_m0`` search bounds strictly to maternal observations (never fetal ``cf_obs``)."""
    m_max = max(cm_obs[0], max(cm_obs), 1e-9)
    m_lo_anchor = min(cm_obs[0], m_max)
    c_m0_lo = 0.55 * m_lo_anchor if m_lo_anchor > 1e-12 else 0.0
    c_m0_hi = 1.80 * m_max
    return c_m0_lo, c_m0_hi


def _k_tissue_or_none(k_mt: float, k_tm: float) -> float | None:
    """Return equilibrium partition ratio ``k_mt / k_tm``, ``0.0`` if ``k_mt == 0``, or ``None`` at irreversible/lower-bound limit."""
    if k_mt <= 1e-12:
        return 0.0
    if k_tm <= 1.01 * _KTM_FLOOR:
        return None
    return k_mt / k_tm


def _eval_projected_m0(
    t_eval: list[float],
    k_mf: float,
    k_fm: float,
    cf0_fixed: float,
    cm_obs: list[float],
    cf_obs: list[float],
    c_m0_lo: float,
    c_m0_hi: float,
) -> tuple[float, float]:
    cm_u, cf_u = _solve_closed_m0_cm_cf(t_eval, 1.0, k_mf, k_fm, 0.0)
    if cf0_fixed > 0.0:
        cm_b, cf_b = _solve_closed_m0_cm_cf(t_eval, 0.0, k_mf, k_fm, cf0_fixed)
        return _optimal_affine_c0(cm_u, cf_u, cm_obs, cf_obs, c_m0_lo, c_m0_hi, cm_b, cf_b)
    return _optimal_affine_c0(cm_u, cf_u, cm_obs, cf_obs, c_m0_lo, c_m0_hi)


def _eval_projected_m2(
    t_eval: list[float],
    k_mf: float,
    k_fm: float,
    k_loss: float,
    cf0_fixed: float,
    cm_obs: list[float],
    cf_obs: list[float],
    c_m0_lo: float,
    c_m0_hi: float,
) -> tuple[float, float]:
    cm_u, cf_u = _solve_closed_m2_cm_cf(t_eval, 1.0, k_mf, k_fm, k_loss, 0.0)
    if cf0_fixed > 0.0:
        cm_b, cf_b = _solve_closed_m2_cm_cf(t_eval, 0.0, k_mf, k_fm, k_loss, cf0_fixed)
        return _optimal_affine_c0(cm_u, cf_u, cm_obs, cf_obs, c_m0_lo, c_m0_hi, cm_b, cf_b)
    return _optimal_affine_c0(cm_u, cf_u, cm_obs, cf_obs, c_m0_lo, c_m0_hi)


def _eval_projected_m1(
    t_eval: list[float],
    k_mf: float,
    k_fm: float,
    k_mt: float,
    k_tm: float,
    cf0_fixed: float,
    cm_obs: list[float],
    cf_obs: list[float],
    c_m0_lo: float,
    c_m0_hi: float,
) -> tuple[float, float]:
    cm_u, cf_u, _ = _solve_closed_m1_unchecked(t_eval, 1.0, k_mf, k_fm, k_mt, k_tm, 0.0, need_xt=False)
    if cf0_fixed > 0.0:
        cm_b, cf_b, _ = _solve_closed_m1_unchecked(t_eval, 0.0, k_mf, k_fm, k_mt, k_tm, cf0_fixed, need_xt=False)
        return _optimal_affine_c0(cm_u, cf_u, cm_obs, cf_obs, c_m0_lo, c_m0_hi, cm_b, cf_b)
    return _optimal_affine_c0(cm_u, cf_u, cm_obs, cf_obs, c_m0_lo, c_m0_hi)


def _eval_projected_m1_loss(
    t_eval: list[float],
    k_mf: float,
    k_fm: float,
    k_mt: float,
    k_tm: float,
    k_loss: float,
    cf0_fixed: float,
    cm_obs: list[float],
    cf_obs: list[float],
    c_m0_lo: float,
    c_m0_hi: float,
) -> tuple[float, float]:
    cm_u, cf_u, _ = _solve_closed_m1_loss_unchecked(
        t_eval, 1.0, k_mf, k_fm, k_mt, k_tm, k_loss, 0.0, need_xt=False
    )
    if cf0_fixed > 0.0:
        cm_b, cf_b, _ = _solve_closed_m1_loss_unchecked(
            t_eval, 0.0, k_mf, k_fm, k_mt, k_tm, k_loss, cf0_fixed, need_xt=False
        )
        return _optimal_affine_c0(cm_u, cf_u, cm_obs, cf_obs, c_m0_lo, c_m0_hi, cm_b, cf_b)
    return _optimal_affine_c0(cm_u, cf_u, cm_obs, cf_obs, c_m0_lo, c_m0_hi)


def fit_closed_circuit_models(
    times: list[float],
    cm_obs: list[float],
    cf_obs: list[float],
    *,
    fit_c_f0: bool = False,
    r_bounds: tuple[float, float] = (0.5, 2.5),
) -> dict:
    """Fit nested concentration-space [1/min] models M0, M1, M2 within study-declared ``r = V_m/V_f`` bounds."""
    _validate_times(times, min_points=5)
    if (
        not isinstance(cm_obs, (list, tuple))
        or not isinstance(cf_obs, (list, tuple))
        or len(times) != len(cm_obs)
        or len(times) != len(cf_obs)
    ):
        raise InputError("Closed-circuit series must have >= 5 paired timepoints")
    cm_obs = [_validate_nonneg_finite(v, "cm_obs", max_abs=MAX_OBS_MAGNITUDE) for v in cm_obs]
    cf_obs = [_validate_nonneg_finite(v, "cf_obs", max_abs=MAX_OBS_MAGNITUDE) for v in cf_obs]
    r_bounds = _validate_positive_bounds(r_bounds, "r_bounds")

    # When anchoring C_f(t_start) = cf_obs[0] (fit_c_f0=True, e.g. Mathiesen runs starting at t=2 min),
    # rebase elapsed time to t_eval = t - times[0] so the autonomous ODE initial condition is exact.
    t_offset = times[0] if fit_c_f0 else 0.0
    t_eval = [t - t_offset for t in times] if t_offset > 0.0 else list(times)
    c_m0_lo, c_m0_hi = _cm0_bounds(cm_obs)
    obs_scale = max(max(cm_obs), max(cf_obs), 1e-9)
    inv_s2 = 1.0 / (obs_scale * obs_scale)
    cf0_fixed = cf_obs[0] if fit_c_f0 else 0.0
    n_obs = 2 * len(times)
    y_all = list(cm_obs) + list(cf_obs)

    # M0: (c_m0 projected, k_fm, r in r_bounds) -> k_params = 3
    def obj_m0(p: list[float]) -> float:
        kfm = math.exp(_clamp(p[0], -14.0, 1.0))
        r_val = _bounded_ratio(p[1], r_bounds)
        _, sse = _eval_projected_m0(t_eval, kfm / r_val, kfm, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi)
        return sse * inv_s2

    p0, _ = _multistart_optimize(
        obj_m0, [[-5.5, 0.0], [-6.5, -1.2], [-5.0, 1.2]], max_iter=150, tol=1e-10, polish=False
    )
    kfm_m0 = math.exp(_clamp(p0[0], -14.0, 1.0))
    r_m0 = _bounded_ratio(p0[1], r_bounds)
    kmf_m0 = kfm_m0 / r_m0
    c0_m0, sse_m0 = _eval_projected_m0(t_eval, kmf_m0, kfm_m0, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi)
    cm_m0, cf_m0 = _solve_closed_m0_cm_cf(t_eval, c0_m0, kmf_m0, kfm_m0, cf0_fixed)
    aicc_m0, bic_m0 = aicc_bic(sse_m0, n_obs, 3)

    # M2: (c_m0 projected, k_fm, r in r_bounds, k_loss) -> k_params = 4 (strictly nests M0)
    def obj_m2(p: list[float]) -> float:
        kfm = math.exp(_clamp(p[0], -14.0, 1.0))
        r_val = _bounded_ratio(p[1], r_bounds)
        kl = math.exp(_clamp(p[2], -16.0, 1.0))
        _, sse = _eval_projected_m2(t_eval, kfm / r_val, kfm, kl, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi)
        return sse * inv_s2

    p2, _ = _multistart_optimize(
        obj_m2,
        [[p0[0], p0[1], -12.0], [-5.8, 0.0, -4.5], [-6.5, 0.0, -3.5]],
        max_iter=180,
        tol=1e-10,
        polish=False,
    )
    kfm_m2 = math.exp(_clamp(p2[0], -14.0, 1.0))
    r_m2 = _bounded_ratio(p2[1], r_bounds)
    kmf_m2 = kfm_m2 / r_m2
    kl_m2 = math.exp(_clamp(p2[2], -16.0, 1.0))
    c0_m2, sse_m2 = _eval_projected_m2(t_eval, kmf_m2, kfm_m2, kl_m2, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi)
    m2_fallback: str | None = None
    if sse_m2 > sse_m0:
        c0_m2, kmf_m2, kfm_m2, kl_m2, sse_m2 = c0_m0, kmf_m0, kfm_m0, 0.0, sse_m0
        m2_fallback = "M0_passive_limit"
    cm_m2, cf_m2 = _solve_closed_m2_cm_cf(t_eval, c0_m2, kmf_m2, kfm_m2, kl_m2, cf0_fixed)
    aicc_m2, bic_m2 = aicc_bic(sse_m2, n_obs, 4)

    # M1: (c_m0 projected, k_fm, r in r_bounds, k_mt, k_tm) -> k_params = 5 (strictly nests M0 and M2)
    def obj_m1(p: list[float]) -> float:
        kfm = math.exp(_clamp(p[0], -14.0, 1.0))
        r_val = _bounded_ratio(p[1], r_bounds)
        kmt = math.exp(_clamp(p[2], -14.0, 1.5))
        ktm = math.exp(_clamp(p[3], _KTM_LOG_LO, 2.0))
        _, sse = _eval_projected_m1(t_eval, kfm / r_val, kfm, kmt, ktm, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi)
        return sse * inv_s2

    p1, _ = _multistart_optimize(
        obj_m1,
        [
            [p0[0], p0[1], -3.2, -2.0],
            [-5.3, -1.0, -2.5, -1.2],
            [p2[0], p2[1], _clamp(p2[2], -14.0, 1.5), -13.5],
        ],
        max_iter=220,
        tol=1e-10,
        polish=False,
    )
    kfm_m1 = math.exp(_clamp(p1[0], -14.0, 1.0))
    r_m1 = _bounded_ratio(p1[1], r_bounds)
    kmf_m1 = kfm_m1 / r_m1
    kmt_m1 = math.exp(_clamp(p1[2], -14.0, 1.5))
    ktm_m1 = math.exp(_clamp(p1[3], _KTM_LOG_LO, 2.0))
    c0_m1, sse_m1 = _eval_projected_m1(
        t_eval, kmf_m1, kfm_m1, kmt_m1, ktm_m1, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi
    )
    m1_fallback: str | None = None
    if sse_m1 > sse_m2 or (ktm_m1 <= 1.01 * _KTM_FLOOR and sse_m1 >= sse_m2 - 1e-12 * max(sse_m2, 1.0)):
        if kl_m2 <= 1e-15:
            c0_m1, kmf_m1, kfm_m1, kmt_m1, ktm_m1, sse_m1 = c0_m2, kmf_m2, kfm_m2, 0.0, 1.0, sse_m2
            m1_fallback = "M0_passive_limit"
        else:
            c0_m1, kmf_m1, kfm_m1, kmt_m1, ktm_m1, sse_m1 = c0_m2, kmf_m2, kfm_m2, kl_m2, 0.0, sse_m2
            m1_fallback = "M2_irreversible_limit"
    cm_m1, cf_m1, xt_m1 = _solve_closed_m1_unchecked(
        t_eval, c0_m1, kmf_m1, kfm_m1, kmt_m1, ktm_m1, cf0_fixed, need_xt=True
    )
    aicc_m1, bic_m1 = aicc_bic(sse_m1, n_obs, 5)
    m1_cons_err = (
        max(
            abs((m + x + (kmf_m1 / kfm_m1) * f) - (c0_m1 + (kmf_m1 / kfm_m1) * cf0_fixed))
            for m, f, x in zip(cm_m1, cf_m1, xt_m1)
        )
        if kfm_m1 > 1e-12
        else 0.0
    )

    models = {
        "M0_passive_2comp": {
            "k_params": 3,
            "c_m0": c0_m0,
            "c_f0": cf0_fixed,
            "k_mf_per_min": kmf_m0,
            "k_fm_per_min": kfm_m0,
            "implied_r_vm_over_vf_if_zero_loss": (kfm_m0 / kmf_m0) if kmf_m0 > 1e-12 else None,
            "boundary_fallback": None,
            "sse": sse_m0,
            "rmse": math.sqrt(sse_m0 / n_obs),
            "r_squared": _r_squared(y_all, cm_m0 + cf_m0),
            "aicc": aicc_m0,
            "bic": bic_m0,
        },
        "M1_reversible_tissue": {
            "k_params": 5,
            "c_m0": c0_m1,
            "c_f0": cf0_fixed,
            "k_mf_per_min": kmf_m1,
            "k_fm_per_min": kfm_m1,
            "k_mt_per_min": kmt_m1,
            "k_tm_per_min": ktm_m1,
            "K_tissue_equiv": _k_tissue_or_none(kmt_m1, ktm_m1),
            "implied_r_vm_over_vf": (kfm_m1 / kmf_m1) if kmf_m1 > 1e-12 else None,
            "boundary_fallback": m1_fallback,
            "mass_conservation_max_residual": m1_cons_err,
            "sse": sse_m1,
            "rmse": math.sqrt(sse_m1 / n_obs),
            "r_squared": _r_squared(y_all, cm_m1 + cf_m1),
            "aicc": aicc_m1,
            "bic": bic_m1,
        },
        "M2_irreversible_loss": {
            "k_params": 4,
            "c_m0": c0_m2,
            "c_f0": cf0_fixed,
            "k_mf_per_min": kmf_m2,
            "k_fm_per_min": kfm_m2,
            "k_loss_per_min": kl_m2,
            "implied_r_vm_over_vf": (kfm_m2 / kmf_m2) if kmf_m2 > 1e-12 else None,
            "boundary_fallback": m2_fallback,
            "sse": sse_m2,
            "rmse": math.sqrt(sse_m2 / n_obs),
            "r_squared": _r_squared(y_all, cm_m2 + cf_m2),
            "aicc": aicc_m2,
            "bic": bic_m2,
        },
    }
    best_aicc_model = min(
        models.keys(),
        key=lambda m: models[m]["aicc"] if models[m]["aicc"] is not None else float("inf"),
    )
    best_bic_model = min(models.keys(), key=lambda m: models[m]["bic"])
    return {
        "n_timepoints": len(times),
        "n_observations": n_obs,
        "models": models,
        "best_by_aicc": best_aicc_model,
        "best_by_bic": best_bic_model,
    }


def trace_profile_likelihood_ridge(
    times: list[float],
    cm_obs: list[float],
    cf_obs: list[float],
    r_grid: tuple[float, ...],
    *,
    mode: str = "M2_irreversible_loss",
    fit_c_f0: bool = False,
    _nested_reference: list[dict] | None = None,
) -> list[dict]:
    """Trace the profile likelihood over fixed volume ratio ``r = V_m / V_f`` along ``r_grid``.

    Valid ``mode`` values: ``"M2_irreversible_loss"``, ``"M1_reversible_tissue"``,
    ``"M1_tissue_plus_loss"``.

    Guarantees strict model nesting at every grid point ``r``:
    ``SSE(M1_tissue_plus_loss) <= SSE(M1_reversible_tissue) <= SSE(M2_irreversible_loss)``.
    Demonstrates quantitatively which effective rate constants (``k_fm = PS/V_f``,
    and the maternal total exit rate ``k_mf + k_loss`` or ``1/r + K_tissue``) are
    identified by concentration-only curves vs which dimensional quantities
    (``r``, ``K_tissue``/``k_loss`` split, and dimensional ``PS = k_fm * V_f``)
    slide freely along a non-identifiability ridge.
    """
    if mode not in VALID_RIDGE_MODES:
        raise InputError(f"Unknown ridge mode {mode!r}; expected one of {list(VALID_RIDGE_MODES)}")
    _validate_times(times, min_points=3)
    if (
        not isinstance(cm_obs, (list, tuple))
        or not isinstance(cf_obs, (list, tuple))
        or len(times) != len(cm_obs)
        or len(times) != len(cf_obs)
    ):
        raise InputError("Closed-circuit ridge series length mismatch")
    if (
        not isinstance(r_grid, (tuple, list))
        or not r_grid
        or any(
            isinstance(r, bool) or not isinstance(r, (int, float)) or not math.isfinite(r) or r <= 0.0
            for r in r_grid
        )
    ):
        raise InputError(f"Invalid r_grid: {r_grid!r}")
    cm_obs = [_validate_nonneg_finite(v, "cm_obs", max_abs=MAX_OBS_MAGNITUDE) for v in cm_obs]
    cf_obs = [_validate_nonneg_finite(v, "cf_obs", max_abs=MAX_OBS_MAGNITUDE) for v in cf_obs]

    t_offset = times[0] if fit_c_f0 else 0.0
    t_eval = [t - t_offset for t in times] if t_offset > 0.0 else list(times)
    c_m0_lo, c_m0_hi = _cm0_bounds(cm_obs)
    obs_scale = max(max(cm_obs), max(cf_obs), 1e-9)
    cf0_fixed = cf_obs[0] if fit_c_f0 else 0.0
    n_obs = 2 * len(times)
    inv_s2 = 1.0 / (obs_scale * obs_scale)

    def _fit_m2_at_r(r_val: float, warm_q: list[float] | None) -> tuple[list[float], float, float, float]:
        def obj(q: list[float]) -> float:
            kfm = math.exp(_clamp(q[0], -14.0, 1.0))
            kl = math.exp(_clamp(q[1], -16.0, 1.0))
            _, sse_v = _eval_projected_m2(t_eval, kfm / r_val, kfm, kl, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi)
            return sse_v * inv_s2

        starts = ([warm_q] if warm_q is not None else []) + [[-6.0, -8.0], [-5.5, -5.0]]
        q, _ = _multistart_optimize(obj, starts, max_iter=140, tol=1e-10, polish=True)
        kfm = math.exp(_clamp(q[0], -14.0, 1.0))
        kl = math.exp(_clamp(q[1], -16.0, 1.0))
        _, sse_v = _eval_projected_m2(t_eval, kfm / r_val, kfm, kl, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi)
        # Check exact k_loss = 0 (M0) boundary at fixed r_val
        _, sse_zero = _eval_projected_m0(t_eval, kfm / r_val, kfm, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi)
        if sse_zero < sse_v:
            sse_v = sse_zero
            kl = 0.0
        return q, sse_v, kfm, kl

    def _fit_m1_at_r(
        r_val: float,
        warm_q: list[float] | None,
        warm_m2_q: list[float] | None,
        m2_ref_row: dict | None = None,
    ) -> tuple[list[float], list[float] | None, float, float, float, float]:
        if m2_ref_row is not None:
            q_m2 = warm_m2_q
            sse_m2 = m2_ref_row["sse"]
            kfm_m2 = m2_ref_row["k_fm_per_min"]
            kl_m2 = m2_ref_row["k_loss_per_min"]
        else:
            q_m2, sse_m2, kfm_m2, kl_m2 = _fit_m2_at_r(r_val, warm_m2_q)

        def obj(q: list[float]) -> float:
            kfm = math.exp(_clamp(q[0], -14.0, 1.0))
            kmt = math.exp(_clamp(q[1], -14.0, 1.5))
            ktm = math.exp(_clamp(q[2], _KTM_LOG_LO, 2.0))
            _, sse_v = _eval_projected_m1(
                t_eval, kfm / r_val, kfm, kmt, ktm, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi
            )
            return sse_v * inv_s2

        seed_m2 = [
            _clamp(math.log(max(kfm_m2, 1e-6)), -14.0, 1.0),
            _clamp(math.log(max(kl_m2, 1e-6)), -14.0, 1.5),
            -13.5,
        ]
        starts = ([warm_q] if warm_q is not None else []) + [
            [-5.3, -3.0, -1.5],
            seed_m2,
        ]
        q, _ = _multistart_optimize(obj, starts, max_iter=160, tol=1e-10, polish=True)
        kfm = math.exp(_clamp(q[0], -14.0, 1.0))
        kmt = math.exp(_clamp(q[1], -14.0, 1.5))
        ktm = math.exp(_clamp(q[2], _KTM_LOG_LO, 2.0))
        _, sse_v = _eval_projected_m1(
            t_eval, kfm / r_val, kfm, kmt, ktm, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi
        )
        # Evaluate exact k_tm = 0 (M2) boundary so M1_reversible_tissue strictly nests M2_irreversible_loss.
        if sse_m2 < sse_v or (ktm <= 1.01 * _KTM_FLOOR and sse_v >= sse_m2 - 1e-12 * max(sse_m2, 1.0)):
            sse_v = sse_m2
            kfm = kfm_m2
            if kl_m2 <= 1e-15:
                kmt, ktm = 0.0, 1.0
            else:
                kmt, ktm = kl_m2, 0.0
        return q, q_m2, sse_v, kfm, kmt, ktm

    rows: list[dict] = []
    prev_m2_q: list[float] | None = None
    prev_m1_q: list[float] | None = None
    prev_m1l_q: list[float] | None = None

    for idx_r, r_val in enumerate(r_grid):
        ref_row = _nested_reference[idx_r] if (_nested_reference is not None and idx_r < len(_nested_reference)) else None
        if mode == "M2_irreversible_loss":
            prev_m2_q, sse, kfm, kl = _fit_m2_at_r(r_val, prev_m2_q)
            kmf = kfm / r_val
            rows.append({
                "r_vm_over_vf": r_val,
                "model": mode,
                "sse": sse,
                "rmse": math.sqrt(sse / n_obs),
                "k_fm_per_min": kfm,
                "k_mf_per_min": kmf,
                "k_mt_per_min": 0.0,
                "k_tm_per_min": 0.0,
                "ktm_at_lower_bound": False,
                "K_tissue_equiv": 0.0,
                "k_loss_per_min": kl,
                "maternal_exit_sum_per_min": kmf + kl,
                "distribution_capacity_proxy": (1.0 / r_val),
            })
        elif mode == "M1_reversible_tissue":
            m2_ref = ref_row if (ref_row is not None and ref_row.get("model") == "M2_irreversible_loss") else None
            prev_m1_q, prev_m2_q, sse, kfm, kmt, ktm = _fit_m1_at_r(r_val, prev_m1_q, prev_m2_q, m2_ref_row=m2_ref)
            kmf = kfm / r_val
            k_t = _k_tissue_or_none(kmt, ktm)
            at_lb = bool(kmt > 1e-12 and ktm <= 1.01 * _KTM_FLOOR)
            rows.append({
                "r_vm_over_vf": r_val,
                "model": mode,
                "sse": sse,
                "rmse": math.sqrt(sse / n_obs),
                "k_fm_per_min": kfm,
                "k_mf_per_min": kmf,
                "k_mt_per_min": kmt,
                "k_tm_per_min": ktm,
                "ktm_at_lower_bound": at_lb,
                "K_tissue_equiv": k_t,
                "k_loss_per_min": 0.0,
                "maternal_exit_sum_per_min": kmf,
                "distribution_capacity_proxy": (None if k_t is None else (1.0 / r_val) + k_t),
            })
        else:
            # M1_tissue_plus_loss: reuse or compute M1_reversible_tissue exact optimum first and seed/bound against it
            # so SSE(M1_tissue_plus_loss) <= SSE(M1_reversible_tissue) strictly across every grid point.
            if ref_row is not None and ref_row.get("model") == "M1_reversible_tissue":
                sse_m1 = ref_row["sse"]
                kfm_1 = ref_row["k_fm_per_min"]
                kmt_1 = ref_row["k_mt_per_min"]
                ktm_1 = ref_row["k_tm_per_min"]
            else:
                prev_m1_q, prev_m2_q, sse_m1, kfm_1, kmt_1, ktm_1 = _fit_m1_at_r(r_val, prev_m1_q, prev_m2_q)

            def obj(q: list[float]) -> float:
                kfm_v = math.exp(_clamp(q[0], -14.0, 1.0))
                kmt_v = math.exp(_clamp(q[1], -14.0, 1.5))
                ktm_v = math.exp(_clamp(q[2], _KTM_LOG_LO, 2.0))
                kl_v = math.exp(_clamp(q[3], -16.0, 1.0))
                _, sse_v = _eval_projected_m1_loss(
                    t_eval, kfm_v / r_val, kfm_v, kmt_v, ktm_v, kl_v, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi
                )
                return sse_v * inv_s2

            m1_seed = [
                _clamp(math.log(max(kfm_1, 1e-6)), -14.0, 1.0),
                _clamp(math.log(max(kmt_1, 1e-6)), -14.0, 1.5),
                _clamp(math.log(max(ktm_1, _KTM_FLOOR)), _KTM_LOG_LO, 2.0),
                -15.5,
            ]
            starts = ([prev_m1l_q] if prev_m1l_q is not None else []) + [
                [-5.3, -2.8, -1.1, -6.5],
                [-6.0, -6.5, -13.5, -6.5],
                m1_seed,
            ]
            q, _ = _multistart_optimize(obj, starts, max_iter=190, tol=1e-10, polish=True)
            prev_m1l_q = q
            kfm = math.exp(_clamp(q[0], -14.0, 1.0))
            kmt = math.exp(_clamp(q[1], -14.0, 1.5))
            ktm = math.exp(_clamp(q[2], _KTM_LOG_LO, 2.0))
            kl = math.exp(_clamp(q[3], -16.0, 1.0))
            _, sse = _eval_projected_m1_loss(
                t_eval, kfm / r_val, kfm, kmt, ktm, kl, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi
            )
            # Check exact k_loss = 0 at optimized (kfm, kmt, ktm)
            _, sse_zero_loss = _eval_projected_m1(
                t_eval, kfm / r_val, kfm, kmt, ktm, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi
            )
            if sse_zero_loss < sse:
                sse = sse_zero_loss
                kl = 0.0
            # When k_tm sits at the lower clamp, also check exact k_tm = 0 (irreversible M2 boundary)
            if kmt > 1e-12 and ktm <= 1.01 * _KTM_FLOOR:
                _, sse_exact_ktm0 = _eval_projected_m2(
                    t_eval, kfm / r_val, kfm, kmt + kl, cf0_fixed, cm_obs, cf_obs, c_m0_lo, c_m0_hi
                )
                if sse_exact_ktm0 <= sse + 1e-12 * max(sse, 1.0):
                    sse, ktm = sse_exact_ktm0, 0.0
            # Strictly bound against M1_reversible_tissue exact optimum at r_val
            if sse_m1 < sse or (ktm <= 1.01 * _KTM_FLOOR and sse >= sse_m1 - 1e-12 * max(sse_m1, 1.0)):
                sse, kfm, kmt, ktm, kl = sse_m1, kfm_1, kmt_1, ktm_1, 0.0
            kmf = kfm / r_val
            k_t = _k_tissue_or_none(kmt, ktm)
            at_lb = bool(kmt > 1e-12 and ktm <= 1.01 * _KTM_FLOOR)
            rows.append({
                "r_vm_over_vf": r_val,
                "model": mode,
                "sse": sse,
                "rmse": math.sqrt(sse / n_obs),
                "k_fm_per_min": kfm,
                "k_mf_per_min": kmf,
                "k_mt_per_min": kmt,
                "k_tm_per_min": ktm,
                "ktm_at_lower_bound": at_lb,
                "K_tissue_equiv": k_t,
                "k_loss_per_min": kl,
                "maternal_exit_sum_per_min": kmf + kl,
                "distribution_capacity_proxy": (None if k_t is None else (1.0 / r_val) + k_t),
            })

    # Annotate exact delta_nll = 0.5 * n_obs * ln(SSE / SSE_min) (Gaussian profile log-likelihood drop).
    min_sse = max(min(row["sse"] for row in rows), 1e-18)
    for row in rows:
        row["profile_delta_nll"] = 0.5 * n_obs * math.log(max(row["sse"], 1e-18) / min_sse)
    return rows


# ---------------------------------------------------------------------------
# Sub-benchmark 2A-i: Faure Bardon 2020 Open-Circuit Wash-In
# ---------------------------------------------------------------------------


def analyze_faure_bardon_open_circuit(csv_path: Path, *, repo_root: Path | None = None) -> dict:
    """Analyze open-circuit paired drug-vs-antipyrine wash-in in Faure Bardon 2020."""
    required_cols = {
        "study_drug",
        "source_placenta_label",
        "analyte_group",
        "measurement_field",
        "time_value_lexeme",
        "reported_cell_value_lexeme",
        "value_status",
        "source_cell",
    }
    raw, rows = read_bounded_csv_rows(
        csv_path,
        "Faure Bardon CSV",
        required_cols,
        repo_root=repo_root,
        root_hint=repo_root is not None,
    )

    by_series: dict[tuple[str, str, str], dict[float, dict[str, float]]] = {}
    blank_count = 0
    z40_flagged = None
    for row in rows:
        status = row["value_status"].strip()
        if status == "source_blank":
            blank_count += 1
            continue
        if status != "reported_value":
            raise InputError(f"Unexpected value_status in Faure Bardon CSV: {status!r}")
        t_val = parse_finite_float(row["time_value_lexeme"], "time_value_lexeme")
        val = parse_finite_float(row["reported_cell_value_lexeme"], "reported_cell_value_lexeme")
        drug = row["study_drug"].strip()
        pl_lbl = row["source_placenta_label"].strip()
        ag = row["analyte_group"].strip()
        mfield = row["measurement_field"].strip()
        key = (drug, pl_lbl, ag)
        if key not in by_series and len(by_series) >= MAX_SERIES * 2:
            raise InputError(f"Faure Bardon CSV exceeds maximum series count ({MAX_SERIES * 2})")
        t_map = by_series.setdefault(key, {})
        if t_val not in t_map and len(t_map) >= MAX_TIMEPOINTS_PER_SERIES:
            raise InputError(f"Faure Bardon series {key!r} exceeds maximum timepoints ({MAX_TIMEPOINTS_PER_SERIES})")
        f_map = t_map.setdefault(t_val, {})
        if mfield in f_map:
            raise InputError(
                f"Duplicate measurement timestamp in Faure Bardon CSV: {drug} / {pl_lbl} / {ag} / {mfield} at t={t_val}"
            )
        f_map[mfield] = val
        if row["source_cell"].strip() == "Z40":
            z40_flagged = {
                "source_cell": "Z40",
                "study_drug": drug,
                "placenta": pl_lbl,
                "time_min": t_val,
                "maternal_antipyrine_mg_L": val,
            }

    if not by_series:
        raise InputError("Faure Bardon CSV contains zero reported numeric values (all rows blank)")

    drugs = sorted({k[0] for k in by_series})
    per_cotyledon: list[dict] = []
    lopo_summary: dict[str, dict] = {}
    max_ftr_cross_err = 0.0

    for drug in drugs:
        labels = sorted({k[1] for k in by_series if k[0] == drug})
        drug_records: list[dict] = []
        for label in labels:
            ap_map = by_series.get((drug, label, "antipyrine_validation_marker"))
            sd_map = by_series.get((drug, label, "study_drug"))
            if not ap_map or not sd_map:
                raise InputError(f"Missing paired antipyrine/study_drug series for {drug} {label}")
            times_all = sorted(set(ap_map) & set(sd_map))
            times_pos = [t for t in times_all if t > 0.0]
            if len(times_pos) < 5:
                raise InputError(f"Insufficient shared positive timepoints ({len(times_pos)}) for {drug} {label}")
            ap_ftr: list[float] = []
            dr_ftr: list[float] = []
            for t in times_pos:
                if (
                    "fetal_concentration" not in ap_map[t]
                    or "maternal_concentration" not in ap_map[t]
                    or "fetal_concentration" not in sd_map[t]
                    or "maternal_concentration" not in sd_map[t]
                ):
                    raise InputError(f"Missing paired maternal/fetal concentration at t={t} for {drug} {label}")
                ap_fc = ap_map[t]["fetal_concentration"]
                ap_mc = ap_map[t]["maternal_concentration"]
                dr_fc = sd_map[t]["fetal_concentration"]
                dr_mc = sd_map[t]["maternal_concentration"]
                if ap_mc <= 0.0 or dr_mc <= 0.0:
                    raise InputError(f"Non-positive maternal concentration at t={t} for {drug} {label}")
                ap_ratio = ap_fc / ap_mc
                dr_ratio = dr_fc / dr_mc
                if "fetal_to_maternal_ratio" in ap_map[t]:
                    max_ftr_cross_err = max(max_ftr_cross_err, abs(ap_ratio - ap_map[t]["fetal_to_maternal_ratio"]))
                if "fetal_to_maternal_ratio" in sd_map[t]:
                    max_ftr_cross_err = max(max_ftr_cross_err, abs(dr_ratio - sd_map[t]["fetal_to_maternal_ratio"]))
                ap_ftr.append(ap_ratio)
                dr_ftr.append(dr_ratio)

            # 1. Fit antipyrine hydraulic wash-in reference: FTR_AP(t) = F_AP * (1 - exp(-t / tau_hyd))
            ap_fit = fit_open_circuit_single_exp(times_pos, ap_ftr, tau_bounds=(0.25, 60.0))
            f_ap = ap_fit["ftr_inf"]
            tau_hyd = ap_fit["tau_min"]

            # 2. O0: Hydraulic-only scaling (fixed tau_hyd from same cotyledon's antipyrine; 1 param kappa)
            o0_basis = solve_open_circuit_washin(times_pos, f_ap, tau_hyd)
            bb0 = sum(b * b for b in o0_basis)
            kappa_o0 = _clamp(sum(b * y for b, y in zip(o0_basis, dr_ftr)) / bb0, 1e-6, 5.0) if bb0 > 1e-15 else 0.0
            o0_pred = [kappa_o0 * b for b in o0_basis]
            o0_sse = sum((p - y) ** 2 for p, y in zip(o0_pred, dr_ftr))
            o0_aicc, o0_bic = aicc_bic(o0_sse, len(times_pos), 1)

            # 3. O1: Retarded single-pass wash-in (drug-specific tau_drug >= tau_hyd; 2 params kappa, tau_drug)
            o1_fit = fit_open_circuit_single_exp(times_pos, dr_ftr, tau_bounds=(tau_hyd, 180.0))
            kappa_o1 = o1_fit["ftr_inf"] / f_ap if f_ap > 1e-12 else 0.0
            o1_aicc, o1_bic = aicc_bic(o1_fit["sse"], len(times_pos), 2)

            # 4. O2: 2-stage series hydraulic + tissue-lag wash-in (fixed tau_hyd, 2 params kappa, tau_tissue)
            o2_fit = fit_open_circuit_two_stage(times_pos, dr_ftr, tau_hyd, tau_tissue_bounds=(0.1, 180.0))
            kappa_o2 = o2_fit["ftr_inf"] / f_ap if f_ap > 1e-12 else 0.0
            o2_aicc, o2_bic = aicc_bic(o2_fit["sse"], len(times_pos), 2)

            # Detect maternal AP step-jump diagnostic (e.g. LMV Placenta 3 Z40=113 mg/L)
            ap_mc_vals = [ap_map[t]["maternal_concentration"] for t in times_all if "maternal_concentration" in ap_map[t]]
            mc_jump_ratio = max(ap_mc_vals) / min(ap_mc_vals) if min(ap_mc_vals) > 0 else None

            rec = {
                "study_drug": drug,
                "placenta_label": label,
                "n_timepoints_total": len(times_all),
                "n_timepoints_fit": len(times_pos),
                "times_pos": times_pos,
                "dr_ftr_obs": dr_ftr,
                "antipyrine_ftr_inf": f_ap,
                "antipyrine_tau_hyd_min": tau_hyd,
                "antipyrine_tau_at_sampling_floor": tau_hyd <= 1.0,
                "antipyrine_rmse": ap_fit["rmse"],
                "antipyrine_mc_max_over_min": mc_jump_ratio,
                "O0_hydraulic_only": {
                    "k_params": 1,
                    "clearance_index_kappa": kappa_o0,
                    "drug_ftr_inf": kappa_o0 * f_ap,
                    "tau_min": tau_hyd,
                    "sse": o0_sse,
                    "rmse": math.sqrt(o0_sse / len(times_pos)),
                    "r_squared": _r_squared(dr_ftr, o0_pred),
                    "aicc": o0_aicc,
                    "bic": o0_bic,
                },
                "O1_retarded_washin": {
                    "k_params": 2,
                    "clearance_index_kappa": kappa_o1,
                    "drug_ftr_inf": o1_fit["ftr_inf"],
                    "tau_drug_min": o1_fit["tau_min"],
                    "retardation_factor_tau_drug_over_hyd": o1_fit["tau_min"] / tau_hyd,
                    "excess_lag_min": o1_fit["tau_min"] - tau_hyd,
                    "sse": o1_fit["sse"],
                    "rmse": o1_fit["rmse"],
                    "r_squared": o1_fit["r_squared"],
                    "aicc": o1_aicc,
                    "bic": o1_bic,
                },
                "O2_two_stage_tissue_lag": {
                    "k_params": 2,
                    "clearance_index_kappa": kappa_o2,
                    "drug_ftr_inf": o2_fit["ftr_inf"],
                    "tau_tissue_min": o2_fit["tau_tissue_min"],
                    "sse": o2_fit["sse"],
                    "rmse": o2_fit["rmse"],
                    "r_squared": o2_fit["r_squared"],
                    "aicc": o2_aicc,
                    "bic": o2_bic,
                },
                "best_by_aicc": min(
                    ("O0_hydraulic_only", "O1_retarded_washin", "O2_two_stage_tissue_lag"),
                    key=lambda m: (
                        (o0_aicc if o0_aicc is not None else float("inf"))
                        if m == "O0_hydraulic_only"
                        else (o1_aicc if o1_aicc is not None else float("inf"))
                        if m == "O1_retarded_washin"
                        else (o2_aicc if o2_aicc is not None else float("inf"))
                    ),
                ),
            }
            drug_records.append(rec)

        # Leave-one-placenta-out cross-validation (predict held-out drug FTR from its own AP + group-trained drug params)
        lopo_folds: list[dict] = []
        if len(drug_records) >= 2:
            for idx, held in enumerate(drug_records):
                train = [r for j, r in enumerate(drug_records) if j != idx]
                ts = held["times_pos"]
                y_obs = held["dr_ftr_obs"]
                f_ap_h = held["antipyrine_ftr_inf"]
                t_hyd_h = held["antipyrine_tau_hyd_min"]

                k0_tr = statistics.median(r["O0_hydraulic_only"]["clearance_index_kappa"] for r in train)
                k1_tr = statistics.median(r["O1_retarded_washin"]["clearance_index_kappa"] for r in train)
                t1_tr = statistics.median(r["O1_retarded_washin"]["tau_drug_min"] for r in train)
                k2_tr = statistics.median(r["O2_two_stage_tissue_lag"]["clearance_index_kappa"] for r in train)
                t2_tr = statistics.median(r["O2_two_stage_tissue_lag"]["tau_tissue_min"] for r in train)
                unscaled_ftr_tr = statistics.median(r["O1_retarded_washin"]["drug_ftr_inf"] for r in train)

                p_o0 = solve_open_circuit_washin(ts, k0_tr * f_ap_h, t_hyd_h)
                p_o1 = solve_open_circuit_washin(ts, k1_tr * f_ap_h, max(t1_tr, t_hyd_h))
                p_o2 = solve_open_circuit_two_stage(ts, k2_tr * f_ap_h, t_hyd_h, t2_tr)
                p_unscaled = solve_open_circuit_washin(ts, unscaled_ftr_tr, t1_tr)

                lopo_folds.append({
                    "held_out_placenta": held["placenta_label"],
                    "rmse_O0_hydraulic_only": math.sqrt(sum((a - b) ** 2 for a, b in zip(p_o0, y_obs)) / len(ts)),
                    "rmse_O1_retarded_washin": math.sqrt(sum((a - b) ** 2 for a, b in zip(p_o1, y_obs)) / len(ts)),
                    "rmse_O2_two_stage_tissue_lag": math.sqrt(sum((a - b) ** 2 for a, b in zip(p_o2, y_obs)) / len(ts)),
                    "rmse_unscaled_no_antipyrine": math.sqrt(sum((a - b) ** 2 for a, b in zip(p_unscaled, y_obs)) / len(ts)),
                })

        lopo_summary[drug] = {
            "n_placentas": len(drug_records),
            "median_antipyrine_tau_hyd_min": statistics.median(r["antipyrine_tau_hyd_min"] for r in drug_records),
            "n_antipyrine_tau_at_sampling_floor": sum(
                1 for r in drug_records if r["antipyrine_tau_at_sampling_floor"]
            ),
            "median_drug_tau_O1_min": statistics.median(r["O1_retarded_washin"]["tau_drug_min"] for r in drug_records),
            "median_tissue_lag_tau_O2_min": statistics.median(r["O2_two_stage_tissue_lag"]["tau_tissue_min"] for r in drug_records),
            "median_clearance_index_O1": statistics.median(r["O1_retarded_washin"]["clearance_index_kappa"] for r in drug_records),
            "n_cotyledons_lag_beats_hydraulic_aicc": sum(
                1 for r in drug_records if r["best_by_aicc"] != "O0_hydraulic_only"
            ),
            "lopo_mean_rmse_O0": statistics.mean(f["rmse_O0_hydraulic_only"] for f in lopo_folds) if lopo_folds else None,
            "lopo_mean_rmse_O1": statistics.mean(f["rmse_O1_retarded_washin"] for f in lopo_folds) if lopo_folds else None,
            "lopo_mean_rmse_O2": statistics.mean(f["rmse_O2_two_stage_tissue_lag"] for f in lopo_folds) if lopo_folds else None,
            "lopo_mean_rmse_unscaled": statistics.mean(f["rmse_unscaled_no_antipyrine"] for f in lopo_folds) if lopo_folds else None,
            "lopo_folds": lopo_folds,
        }
        # Strip raw vectors from JSON report records so report stays concise & clean.
        for rec in drug_records:
            cleaned = {k: v for k, v in rec.items() if k not in {"times_pos", "dr_ftr_obs"}}
            per_cotyledon.append(cleaned)

    n_floor_hits = sum(1 for r in per_cotyledon if r["antipyrine_tau_at_sampling_floor"])
    return {
        "study": "Faure Bardon et al. (2020), PLoS ONE 15(4):e0232140",
        "regime": "open_circuit_single_pass_no_closed_reservoir_volumes",
        "source_csv_sha256": sha256(raw),
        "total_csv_rows": len(rows),
        "source_blank_rows_preserved": blank_count,
        "max_fc_over_mc_vs_cached_ftr_abs_error": max_ftr_cross_err,
        "sampling_interval_min": 5.0,
        "antipyrine_tau_floor_min": 0.25,
        "n_cotyledons_ap_tau_at_sampling_floor": n_floor_hits,
        "n_cotyledons_total": len(per_cotyledon),
        "group_summaries": lopo_summary,
        "per_cotyledon_fits": per_cotyledon,
        "source_discrepancies_preserved": {
            "letermovir_placenta_5_workbook_summary_omission": (
                "All 5 raw letermovir cotyledon series (Placenta 1-5) are retained; the publisher "
                "workbook's group-summary formulas average only Placenta 1-4."
            ),
            "letermovir_placenta_3_antipyrine_mc_step_jump": z40_flagged,
        },
        "physical_limitations": [
            "Open-circuit single-pass flow model only; zero closed-circuit Vf/Vm volume ratios are used or inferred.",
            "Because first nonzero sampling occurs at t=5 min, hydraulic wash-in constants <= ~2 min sit at the sampling-interval resolution floor.",
            "Per-cotyledon flow rates and tissue recovery are unrecorded, so effective wash-in timescales [min] and clearance indices [dimensionless] do not yield dimensional permeability PS [mL/min].",
        ],
    }


# ---------------------------------------------------------------------------
# Sub-benchmark 2A-ii: Closed-Circuit Concentration-Space Identifiability
# ---------------------------------------------------------------------------


def _closed_circuit_lopo_cv(
    series_list: list[dict],
    *,
    fit_c_f0: bool = False,
) -> dict:
    """Leave-one-placenta-out CV on concentration-space [1/min] rate models (anchored at C_m(t_start))."""
    if len(series_list) < 2:
        return {"folds": [], "mean_rmse_M0": None, "mean_rmse_M1": None, "mean_rmse_M2": None}
    folds: list[dict] = []
    for idx, held in enumerate(series_list):
        train = [s for j, s in enumerate(series_list) if j != idx]
        ts = held["times"]
        t_eval = [t - ts[0] for t in ts] if (fit_c_f0 and ts[0] > 0.0) else ts
        cm_obs = held["cm"]
        cf_obs = held["cf"]
        c0_h = cm_obs[0]
        cf0_h = cf_obs[0] if fit_c_f0 else 0.0
        n_obs = 2 * len(ts)

        # M0 median rates
        kmf0 = statistics.median(s["fit"]["models"]["M0_passive_2comp"]["k_mf_per_min"] for s in train)
        kfm0 = statistics.median(s["fit"]["models"]["M0_passive_2comp"]["k_fm_per_min"] for s in train)
        pm0, pf0 = _solve_closed_m0_cm_cf(t_eval, c0_h, kmf0, kfm0, cf0_h)
        r0 = math.sqrt((sum((a - b) ** 2 for a, b in zip(pm0, cm_obs)) + sum((a - b) ** 2 for a, b in zip(pf0, cf_obs))) / n_obs)

        # M1 median rates
        kmf1 = statistics.median(s["fit"]["models"]["M1_reversible_tissue"]["k_mf_per_min"] for s in train)
        kfm1 = statistics.median(s["fit"]["models"]["M1_reversible_tissue"]["k_fm_per_min"] for s in train)
        kmt1 = statistics.median(s["fit"]["models"]["M1_reversible_tissue"]["k_mt_per_min"] for s in train)
        ktm1 = statistics.median(s["fit"]["models"]["M1_reversible_tissue"]["k_tm_per_min"] for s in train)
        pm1, pf1, _ = _solve_closed_m1_unchecked(t_eval, c0_h, kmf1, kfm1, kmt1, ktm1, cf0_h, need_xt=False)
        r1 = math.sqrt((sum((a - b) ** 2 for a, b in zip(pm1, cm_obs)) + sum((a - b) ** 2 for a, b in zip(pf1, cf_obs))) / n_obs)

        # M2 median rates
        kmf2 = statistics.median(s["fit"]["models"]["M2_irreversible_loss"]["k_mf_per_min"] for s in train)
        kfm2 = statistics.median(s["fit"]["models"]["M2_irreversible_loss"]["k_fm_per_min"] for s in train)
        kl2 = statistics.median(s["fit"]["models"]["M2_irreversible_loss"]["k_loss_per_min"] for s in train)
        pm2, pf2 = _solve_closed_m2_cm_cf(t_eval, c0_h, kmf2, kfm2, kl2, cf0_h)
        r2 = math.sqrt((sum((a - b) ** 2 for a, b in zip(pm2, cm_obs)) + sum((a - b) ** 2 for a, b in zip(pf2, cf_obs))) / n_obs)

        folds.append({
            "held_out_placenta": held["label"],
            "rmse_M0": r0,
            "rmse_M1": r1,
            "rmse_M2": r2,
        })
    return {
        "folds": folds,
        "mean_rmse_M0": statistics.mean(f["rmse_M0"] for f in folds),
        "mean_rmse_M1": statistics.mean(f["rmse_M1"] for f in folds),
        "mean_rmse_M2": statistics.mean(f["rmse_M2"] for f in folds),
    }


def analyze_eliesen_closed_circuit(csv_path: Path, *, repo_root: Path | None = None) -> dict:
    """Analyze Eliesen 2024 closed-circuit tofacitinib (n=3 + no-placenta system control)."""
    req = {"perfusion_label", "unit_role", "compartment", "measurement_time", "value_numeric", "measurement_status"}
    raw, rows = read_bounded_csv_rows(
        csv_path,
        "Eliesen CSV",
        req,
        repo_root=repo_root,
        root_hint=repo_root is not None,
    )

    placentas: dict[str, dict[str, dict[float, float]]] = {}
    control_pts: dict[float, float] = {}
    not_assessed_count = 0

    for row in rows:
        status = row["measurement_status"].strip()
        if status == "not_assessed":
            not_assessed_count += 1
            continue
        if status != "reported_numeric":
            raise InputError(f"Unexpected measurement_status in Eliesen CSV: {status!r}")
        t_val = parse_finite_float(row["measurement_time"], "measurement_time")
        val = parse_finite_float(row["value_numeric"], "value_numeric")
        role = row["unit_role"].strip()
        if role == "no_placenta_system_control":
            if t_val in control_pts:
                raise InputError(f"Duplicate timestamp in Eliesen system control at t={t_val}")
            if len(control_pts) >= MAX_TIMEPOINTS_PER_SERIES:
                raise InputError(f"Eliesen system control exceeds maximum timepoints ({MAX_TIMEPOINTS_PER_SERIES})")
            control_pts[t_val] = val
        elif role == "placenta_perfusion":
            comp = row["compartment"].strip()
            side = "maternal" if "maternal" in comp else "fetal" if "fetal" in comp else ""
            if not side:
                raise InputError(f"Unrecognized compartment in Eliesen CSV: {comp!r}")
            lbl = row["perfusion_label"].strip()
            if lbl not in placentas and len(placentas) >= MAX_SERIES:
                raise InputError(f"Eliesen CSV exceeds maximum placenta series ({MAX_SERIES})")
            side_map = placentas.setdefault(lbl, {}).setdefault(side, {})
            if t_val in side_map:
                raise InputError(f"Duplicate timestamp in Eliesen CSV: {lbl} / {side} at t={t_val}")
            if len(side_map) >= MAX_TIMEPOINTS_PER_SERIES:
                raise InputError(f"Eliesen series {lbl} exceeds maximum timepoints ({MAX_TIMEPOINTS_PER_SERIES})")
            side_map[t_val] = val
        else:
            raise InputError(f"Unexpected unit_role in Eliesen CSV: {role!r}")

    # System-control sorption check (preserve N/A at 1 min; fit log-linear decay)
    ctrl_ts = sorted(control_pts)
    if len(ctrl_ts) < 3:
        raise InputError("Insufficient numeric no-placenta system-control points in Eliesen CSV")
    if not placentas:
        raise InputError("Eliesen CSV contains no placenta_perfusion series")
    ctrl_ys = [control_pts[t] for t in ctrl_ts]
    if ctrl_ys[0] <= 0.0:
        raise InputError("Non-positive initial no-placenta system-control concentration in Eliesen CSV")
    log_ys = [math.log(max(y, 1e-12)) for y in ctrl_ys]
    t_mean = sum(ctrl_ts) / len(ctrl_ts)
    ly_mean = sum(log_ys) / len(log_ys)
    s_tt = sum((t - t_mean) ** 2 for t in ctrl_ts)
    s_ty = sum((t - t_mean) * (ly - ly_mean) for t, ly in zip(ctrl_ts, log_ys))
    k_sys_unconstrained = -(s_ty / s_tt) if s_tt > 1e-15 else 0.0
    k_sys_nonneg = max(0.0, k_sys_unconstrained)
    c0_ctrl = math.exp(ly_mean + k_sys_unconstrained * t_mean)
    ctrl_end_ratio = ctrl_ys[-1] / ctrl_ys[0]
    ctrl_span_min = ctrl_ts[-1] - ctrl_ts[0]
    ctrl_interpretation = (
        f"No downward tubing/system sorption decay observed in no-placenta control "
        f"({ctrl_ys[0]:.1f} -> {ctrl_ys[-1]:.1f} nM over {ctrl_span_min:.0f} min; k_sys_nonneg = 0.0 /min)."
        if k_sys_nonneg == 0.0
        else f"Downward no-placenta control decay observed ({ctrl_ys[0]:.1f} -> {ctrl_ys[-1]:.1f} nM over "
        f"{ctrl_span_min:.0f} min; k_sys_nonneg = {k_sys_nonneg:.5f} /min)."
    )

    series_list: list[dict] = []
    ridge_rows: list[dict] = []
    for label in sorted(placentas):
        m_map = placentas[label].get("maternal", {})
        f_map = placentas[label].get("fetal", {})
        ts = sorted(set(m_map) & set(f_map))
        cm = [m_map[t] for t in ts]
        cf = [f_map[t] for t in ts]
        fit = fit_closed_circuit_models(ts, cm, cf, fit_c_f0=False)
        series_list.append({"label": label, "times": ts, "cm": cm, "cf": cf, "fit": fit})

        # Trace BOTH pure M1 (r, K_tissue) ridge and M1+loss (r, K_tissue, k_loss) ridge (reusing M1 reference)
        ridge_m1 = trace_profile_likelihood_ridge(
            ts, cm, cf, UNMEASURED_VOLUME_RATIO_GRID, mode="M1_reversible_tissue", fit_c_f0=False
        )
        ridge_m1l = trace_profile_likelihood_ridge(
            ts, cm, cf, UNMEASURED_VOLUME_RATIO_GRID, mode="M1_tissue_plus_loss", fit_c_f0=False,
            _nested_reference=ridge_m1,
        )
        for rr in ridge_m1 + ridge_m1l:
            ridge_rows.append({"study": "eliesen_2024_tofacitinib", "placenta_label": label, **rr})

    lopo = _closed_circuit_lopo_cv(series_list, fit_c_f0=False)

    # Summarize ridge invariance across Placenta 1-3 for M1_tissue_plus_loss
    kfm_span_ratios: list[float] = []
    rmse_span_ratios: list[float] = []
    for label in sorted(placentas):
        sub = [r for r in ridge_rows if r["placenta_label"] == label and r["model"] == "M1_tissue_plus_loss"]
        kfms = [r["k_fm_per_min"] for r in sub]
        rmses = [r["rmse"] for r in sub]
        kfm_span_ratios.append(max(kfms) / max(min(kfms), 1e-12))
        rmse_span_ratios.append(max(rmses) / max(min(rmses), 1e-12))

    return {
        "study": "Eliesen et al. (2024), Curr Res Toxicol 6:100149",
        "analyte": "tofacitinib",
        "concentration_unit": "nM",
        "regime": "closed_circuit_recirculating_unmeasured_per_run_volumes",
        "source_csv_sha256": sha256(raw),
        "not_assessed_rows_preserved": not_assessed_count,
        "volume_ratio_grid_source": "declared_unmeasured_sensitivity_interval_zero_cross_lab_borrowing",
        "volume_ratio_grid": list(UNMEASURED_VOLUME_RATIO_GRID),
        "system_control_sorption": {
            "n_numeric_points": len(ctrl_ts),
            "c_start_nM": ctrl_ys[0],
            "c_end_nM": ctrl_ys[-1],
            "end_over_start_ratio": ctrl_end_ratio,
            "k_sys_unconstrained_per_min": k_sys_unconstrained,
            "k_sys_nonnegative_sorption_per_min": k_sys_nonneg,
            "c0_loglinear_nM": c0_ctrl,
            "interpretation": ctrl_interpretation,
        },
        "per_placenta_fits": [
            {"placenta_label": s["label"], **s["fit"]} for s in series_list
        ],
        "lopo_cv": lopo,
        "ridge_summary": {
            "max_k_fm_variation_factor_across_5x_volume_ratio": max(kfm_span_ratios),
            "max_rmse_variation_factor_across_5x_volume_ratio_M1_plus_loss": max(rmse_span_ratios),
            "identifiable_from_concentrations": [
                "fetal_effective_appearance_rate_k_fm_per_min",
                "fast_early_maternal_tissue_uptake_transient",
                "absence_of_downward_system_control_sorption",
            ],
            "unidentifiable_without_volumes_and_tissue_recovery": [
                "volume_ratio_Vm_over_Vf_vs_slow_tissue_sequestration_or_loss_split",
                "dimensional_permeability_PS_mL_per_min_scales_linearly_with_unmeasured_Vf",
            ],
        },
        "profile_likelihood_ridges": ridge_rows,
    }


def analyze_mandelbrot_closed_circuit(csv_path: Path, *, repo_root: Path | None = None) -> dict:
    """Analyze Mandelbrot 2019 closed-circuit dolutegravir + antipyrine (n=5 placentas)."""
    req = {
        "perfusion_label",
        "measurement_time_min_numeric",
        "dtg_maternal_ng_ml_value_numeric",
        "dtg_fetal_ng_ml_value_numeric",
        "antipyrine_maternal_mg_l_value_numeric",
        "antipyrine_fetal_mg_l_value_numeric",
    }
    raw, rows = read_bounded_csv_rows(
        csv_path,
        "Mandelbrot CSV",
        req,
        repo_root=repo_root,
        root_hint=repo_root is not None,
    )

    by_placenta: dict[str, dict[float, dict]] = {}
    for row in rows:
        lbl = row["perfusion_label"].strip()
        t_val = parse_finite_float(row["measurement_time_min_numeric"], "measurement_time_min_numeric")
        dtg_m = parse_finite_float(row["dtg_maternal_ng_ml_value_numeric"], "dtg_maternal_ng_ml")
        dtg_f = parse_finite_float(row["dtg_fetal_ng_ml_value_numeric"], "dtg_fetal_ng_ml")
        ap_m = parse_finite_float(row["antipyrine_maternal_mg_l_value_numeric"], "ap_maternal_mg_l")
        ap_f_raw = row["antipyrine_fetal_mg_l_value_numeric"].strip()
        ap_f = parse_finite_float(ap_f_raw, "ap_fetal_mg_l") if ap_f_raw else None
        if lbl not in by_placenta and len(by_placenta) >= MAX_SERIES:
            raise InputError(f"Mandelbrot CSV exceeds maximum placenta series ({MAX_SERIES})")
        p_map = by_placenta.setdefault(lbl, {})
        if t_val in p_map:
            raise InputError(f"Duplicate timestamp in Mandelbrot CSV: {lbl} at t={t_val}")
        if len(p_map) >= MAX_TIMEPOINTS_PER_SERIES:
            raise InputError(f"Mandelbrot series {lbl} exceeds maximum timepoints ({MAX_TIMEPOINTS_PER_SERIES})")
        p_map[t_val] = {
            "t": t_val,
            "dtg_m": dtg_m,
            "dtg_f": dtg_f,
            "ap_m": ap_m,
            "ap_f": ap_f,
        }

    series_list: list[dict] = []
    ridge_rows: list[dict] = []
    ap_comparators: dict[str, dict] = {}
    missing_180_labels: list[str] = []

    for label in sorted(by_placenta):
        pts = [by_placenta[label][t] for t in sorted(by_placenta[label])]
        ts = [p["t"] for p in pts]
        if max(ts) < 180.0:
            missing_180_labels.append(label)
        cm = [p["dtg_m"] for p in pts]
        cf = [p["dtg_f"] for p in pts]
        fit = fit_closed_circuit_models(ts, cm, cf, fit_c_f0=False)
        series_list.append({"label": label, "times": ts, "cm": cm, "cf": cf, "fit": fit})

        # Paired antipyrine closed-circuit comparator (M0 passive fit with unified affine c_m0 projection)
        ap_ts = [p["t"] for p in pts if p["ap_f"] is not None or p["t"] == 0.0]
        ap_cm = [p["ap_m"] for p in pts if p["ap_f"] is not None or p["t"] == 0.0]
        ap_cf = [0.0 if p["ap_f"] is None else p["ap_f"] for p in pts if p["ap_f"] is not None or p["t"] == 0.0]
        if len(ap_ts) < 3:
            raise InputError(f"Insufficient paired antipyrine points ({len(ap_ts)}) for {label}")
        ap_lo, ap_hi = _cm0_bounds(ap_cm)
        ap_scale = max(max(ap_cm), max(ap_cf), 1e-9)
        ap_inv_s2 = 1.0 / (ap_scale * ap_scale)

        def _ap_obj(p: list[float]) -> float:
            kfm_a = math.exp(_clamp(p[0], -14.0, 1.0))
            r_a = _bounded_ratio(p[1], (0.5, 2.5))
            _, sse_a = _eval_projected_m0(ap_ts, kfm_a / r_a, kfm_a, 0.0, ap_cm, ap_cf, ap_lo, ap_hi)
            return sse_a * ap_inv_s2

        p_ap, _ = _multistart_optimize(_ap_obj, [[-5.5, 0.0], [-6.5, 0.0]], max_iter=150, tol=1e-10, polish=False)
        ap_kfm = math.exp(_clamp(p_ap[0], -14.0, 1.0))
        ap_kmf = ap_kfm / _bounded_ratio(p_ap[1], (0.5, 2.5))
        _, ap_sse = _eval_projected_m0(ap_ts, ap_kmf, ap_kfm, 0.0, ap_cm, ap_cf, ap_lo, ap_hi)
        ap_rmse = math.sqrt(ap_sse / (2 * len(ap_ts)))
        ap_comparators[label] = {
            "n_timepoints": len(ap_ts),
            "ap_M0_k_fm_per_min": ap_kfm,
            "ap_M0_k_mf_per_min": ap_kmf,
            "ap_M0_rmse_mg_L": ap_rmse,
            "dtg_over_ap_k_fm_ratio": (
                fit["models"]["M0_passive_2comp"]["k_fm_per_min"]
                / max(ap_kfm, 1e-12)
            ),
        }

        # Trace M2 (r, k_loss) and M1 (r, K_tissue) profile-likelihood ridges (reusing M2 reference)
        ridge_m2 = trace_profile_likelihood_ridge(
            ts, cm, cf, UNMEASURED_VOLUME_RATIO_GRID, mode="M2_irreversible_loss", fit_c_f0=False
        )
        ridge_m1 = trace_profile_likelihood_ridge(
            ts, cm, cf, UNMEASURED_VOLUME_RATIO_GRID, mode="M1_reversible_tissue", fit_c_f0=False,
            _nested_reference=ridge_m2,
        )
        for rr in ridge_m2 + ridge_m1:
            ridge_rows.append({"study": "mandelbrot_2019_dolutegravir", "placenta_label": label, **rr})

    lopo = _closed_circuit_lopo_cv(series_list, fit_c_f0=False)

    # Quantify ridge flatness over r in [1.0, 2.5] for M2 (where k_mf + k_loss trades off cleanly)
    flat_ridge_stats: list[dict] = []
    for label in sorted(by_placenta):
        sub = [
            r for r in ridge_rows
            if r["placenta_label"] == label
            and r["model"] == "M2_irreversible_loss"
            and r["r_vm_over_vf"] >= 1.0
        ]
        rmses = [r["rmse"] for r in sub]
        kfms = [r["k_fm_per_min"] for r in sub]
        kmfs = [r["k_mf_per_min"] for r in sub]
        kls = [r["k_loss_per_min"] for r in sub]
        flat_ridge_stats.append({
            "placenta_label": label,
            "rmse_min_ng_mL": min(rmses),
            "rmse_max_ng_mL": max(rmses),
            "rmse_relative_spread_pct": 100.0 * (max(rmses) - min(rmses)) / max(min(rmses), 1e-12),
            "k_fm_min_per_min": min(kfms),
            "k_fm_max_per_min": max(kfms),
            "k_mf_fold_change_across_r_1_to_2p5": max(kmfs) / max(min(kmfs), 1e-12),
            "k_loss_range_per_min": [min(kls), max(kls)],
        })

    return {
        "study": "Mandelbrot et al. (2019), PLoS ONE 14(8):e0220323",
        "analyte": "dolutegravir (with paired antipyrine comparator)",
        "concentration_unit": "ng/mL (DTG); mg/L (antipyrine)",
        "regime": "closed_circuit_recirculating_unmeasured_per_run_volumes",
        "source_csv_sha256": sha256(raw),
        "total_csv_rows": len(rows),
        "missing_180min_labels_preserved": missing_180_labels,
        "volume_ratio_grid_source": "declared_unmeasured_sensitivity_interval_zero_cross_lab_borrowing",
        "volume_ratio_grid": list(UNMEASURED_VOLUME_RATIO_GRID),
        "per_placenta_fits": [
            {
                "placenta_label": s["label"],
                **s["fit"],
                "paired_antipyrine_comparator": ap_comparators[s["label"]],
            }
            for s in series_list
        ],
        "lopo_cv": lopo,
        "ridge_summary": {
            "per_placenta_M2_ridge_r_1_to_2p5": flat_ridge_stats,
            "identifiable_from_concentrations": [
                "fetal_effective_appearance_rate_k_fm_per_min",
                "maternal_total_exit_rate_sum_k_mf_plus_k_loss_per_min",
            ],
            "unidentifiable_without_volumes_and_tissue_recovery": [
                "volume_ratio_Vm_over_Vf_vs_irreversible_loss_or_tissue_sequestration",
                "dimensional_permeability_PS_mL_per_min_scales_linearly_with_unmeasured_Vf",
            ],
        },
        "profile_likelihood_ridges": ridge_rows,
    }


def analyze_mathiesen_optional(csv_path: Path) -> dict:
    """Opt-in local extension for Mathiesen 2020 (n=22 runs, Cortisol & Tryptophan within OK window)."""
    req = {"analyte", "compartment", "time_min", "perfusion_id", "antagonist", "window_status", "value_nM"}
    raw, rows = read_bounded_csv_rows(csv_path, "Mathiesen cell_observations CSV", req)

    modeled_analytes = ("Cortisol", "Tryptophan")
    grouped: dict[tuple[str, str], dict[str, dict[float, float]]] = {}
    antagonist_by_run: dict[str, str] = {}
    window_status_counts: dict[str, int] = {}
    within_ok_total_rows = 0
    within_ok_blank_cells = 0
    within_ok_numeric_rows = 0
    unmodeled_analyte_counts: dict[str, int] = {}
    modeled_numeric_rows = 0

    for row in rows:
        ws = row["window_status"].strip()
        window_status_counts[ws] = window_status_counts.get(ws, 0) + 1
        if ws != "within_source_reported_ok_duration":
            continue
        within_ok_total_rows += 1
        comp = row["compartment"].strip()
        if comp not in {"maternal", "fetal"}:
            raise InputError(f"Unexpected compartment in Mathiesen CSV: {comp!r}")
        pid = row["perfusion_id"].strip()
        antag = row["antagonist"].strip()
        if not pid:
            raise InputError("Blank perfusion_id in Mathiesen CSV")
        if pid in antagonist_by_run and antagonist_by_run[pid] != antag:
            raise InputError(
                f"Conflicting antagonist labels for Mathiesen perfusion_id {pid!r}: "
                f"{antagonist_by_run[pid]!r} vs {antag!r}"
            )
        antagonist_by_run[pid] = antag
        if len(antagonist_by_run) > MAX_SERIES:
            raise InputError(f"Mathiesen CSV exceeds maximum runs ({MAX_SERIES})")
        t_raw = row["time_min"].strip()
        v_raw = row["value_nM"].strip()
        if not t_raw or not v_raw:
            within_ok_blank_cells += 1
            continue
        within_ok_numeric_rows += 1
        t_val = parse_finite_float(t_raw, "time_min")
        val = parse_finite_float(v_raw, "value_nM")
        an = row["analyte"].strip()
        if an not in modeled_analytes:
            unmodeled_analyte_counts[an] = unmodeled_analyte_counts.get(an, 0) + 1
            continue
        modeled_numeric_rows += 1
        c_map = grouped.setdefault((an, pid), {}).setdefault(comp, {})
        if t_val in c_map:
            raise InputError(
                f"Duplicate timestamp in Mathiesen CSV: {an} / run-{pid} / {comp} at t={t_val}"
            )
        if len(c_map) >= MAX_TIMEPOINTS_PER_SERIES:
            raise InputError(
                f"Mathiesen series {an} run-{pid} exceeds maximum timepoints ({MAX_TIMEPOINTS_PER_SERIES})"
            )
        c_map[t_val] = val

    analyte_results: dict[str, dict] = {}
    ridge_rows: list[dict] = []
    excluded_runs: list[dict] = []
    fitted_paired_cells = 0
    unpaired_cells_dropped = 0
    excluded_run_cells_dropped = 0

    for analyte in modeled_analytes:
        run_ids = sorted(
            (pid for (an, pid) in grouped if an == analyte),
            key=lambda x: (int(x) if (x.isascii() and x.isdigit() and len(x) <= 9) else 9999, x),
        )
        series_list: list[dict] = []
        for pid in run_ids:
            comps = grouped[(analyte, pid)]
            m_map = comps.get("maternal", {})
            f_map = comps.get("fetal", {})
            ts = sorted(set(m_map) & set(f_map))
            n_unpaired = len(set(m_map) - set(f_map)) + len(set(f_map) - set(m_map))
            if len(ts) < 5:
                excluded_run_cells_dropped += len(m_map) + len(f_map)
                excluded_runs.append({
                    "analyte": analyte,
                    "perfusion_id": pid,
                    "antagonist": antagonist_by_run.get(pid, "unknown"),
                    "n_paired_timepoints": len(ts),
                    "n_total_numeric_cells": len(m_map) + len(f_map),
                    "reason": "fewer_than_5_paired_timepoints",
                })
                continue
            unpaired_cells_dropped += n_unpaired
            fitted_paired_cells += 2 * len(ts)
            cm = [m_map[t] for t in ts]
            cf = [f_map[t] for t in ts]
            fit = fit_closed_circuit_models(
                ts, cm, cf, fit_c_f0=True, r_bounds=(MATHIESEN_PROTOCOL_RATIO_GRID[0], MATHIESEN_PROTOCOL_RATIO_GRID[-1])
            )
            series_list.append({
                "label": f"run-{pid}",
                "perfusion_id": pid,
                "antagonist": antagonist_by_run.get(pid, "unknown"),
                "times": ts,
                "cm": cm,
                "cf": cf,
                "fit": fit,
            })

        # Trace profile-likelihood ridge on representative runs (first 'none' and first 'carbenoxolone' if present)
        rep_runs: list[dict] = []
        for target_antag in ("none", "carbenoxolone"):
            match = next((s for s in series_list if s["antagonist"] == target_antag), None)
            if match is not None:
                rep_runs.append(match)
        for s in rep_runs:
            ridge = trace_profile_likelihood_ridge(
                s["times"],
                s["cm"],
                s["cf"],
                MATHIESEN_PROTOCOL_RATIO_GRID,
                mode="M2_irreversible_loss",
                fit_c_f0=True,
            )
            for rr in ridge:
                ridge_rows.append({
                    "study": f"mathiesen_2020_{analyte.lower()}",
                    "placenta_label": f"{s['label']}({s['antagonist']})",
                    **rr,
                })

        by_antag: dict[str, dict] = {}
        for antag in sorted({s["antagonist"] for s in series_list}):
            sub = [s for s in series_list if s["antagonist"] == antag]
            arm_lopo = _closed_circuit_lopo_cv(sub, fit_c_f0=True)
            by_antag[antag] = {
                "n_runs": len(sub),
                "median_M2_k_loss_per_min": statistics.median(
                    s["fit"]["models"]["M2_irreversible_loss"]["k_loss_per_min"] for s in sub
                ),
                "median_M2_k_fm_per_min": statistics.median(
                    s["fit"]["models"]["M2_irreversible_loss"]["k_fm_per_min"] for s in sub
                ),
                "median_M0_rmse_nM": statistics.median(
                    s["fit"]["models"]["M0_passive_2comp"]["rmse"] for s in sub
                ),
                "median_M2_rmse_nM": statistics.median(
                    s["fit"]["models"]["M2_irreversible_loss"]["rmse"] for s in sub
                ),
                "n_runs_M2_beats_M0_bic": sum(
                    1
                    for s in sub
                    if s["fit"]["models"]["M2_irreversible_loss"]["bic"]
                    < s["fit"]["models"]["M0_passive_2comp"]["bic"]
                ),
                "lopo_cv": arm_lopo,
            }

        lopo = _closed_circuit_lopo_cv(series_list, fit_c_f0=True)
        analyte_results[analyte] = {
            "n_valid_runs": len(series_list),
            "by_antagonist": by_antag,
            "lopo_cv": lopo,
            "per_run_fits": [
                {
                    "perfusion_id": s["perfusion_id"],
                    "antagonist": s["antagonist"],
                    "t_start_min": s["times"][0],
                    "t_end_min": s["times"][-1],
                    **s["fit"],
                }
                for s in series_list
            ],
        }

    if sum(res["n_valid_runs"] for res in analyte_results.values()) == 0:
        raise InputError("Mathiesen CSV contained zero valid within-OK paired Cortisol/Tryptophan runs")

    row_accounting = {
        "total_csv_rows": len(rows),
        "by_window_status": dict(sorted(window_status_counts.items())),
        "within_ok_total_rows": within_ok_total_rows,
        "within_ok_blank_cells": within_ok_blank_cells,
        "within_ok_numeric_rows": within_ok_numeric_rows,
        "unmodeled_analytes_within_ok_numeric_rows": dict(sorted(unmodeled_analyte_counts.items())),
        "modeled_analytes_within_ok_numeric_rows": modeled_numeric_rows,
        "excluded_run_cells_dropped": excluded_run_cells_dropped,
        "unpaired_cells_dropped_incl_t0": unpaired_cells_dropped,
        "fitted_paired_cells": fitted_paired_cells,
    }

    return {
        "study": "Mathiesen et al. (2020), PLoS ONE 15(8):e0233979 (opt-in local extension)",
        "source_csv_basename": csv_path.name,
        "source_csv_sha256": sha256(raw),
        "total_csv_rows": len(rows),
        "within_ok_duration_numeric_rows": within_ok_numeric_rows,
        "row_accounting": row_accounting,
        "excluded_runs": excluded_runs,
        "volume_ratio_grid_source": (
            "Mathiesen 2020 own declared 100 mL initial closed medium per side + <3 mL/h fetal volume-loss QC over 6 h"
        ),
        "volume_ratio_grid": list(MATHIESEN_PROTOCOL_RATIO_GRID),
        "analytes": analyte_results,
        "profile_likelihood_ridges": ridge_rows,
    }


# ---------------------------------------------------------------------------
# Sub-benchmark 2A-iii: Ashley 2022 Closed 4-Part Mass Balance
# ---------------------------------------------------------------------------


def analyze_ashley_mass_balance(json_path: Path, *, repo_root: Path | None = None) -> dict:
    """Verify exact 4-part mass balance across n=5 individual human placentas in Ashley 2022."""
    raw = read_bounded_file(
        json_path,
        "Ashley observation JSON",
        max_bytes=MAX_JSON_BYTES,
        repo_root=repo_root,
        root_hint=repo_root is not None,
    )
    data = decode_json(raw)
    if not isinstance(data, dict):
        raise InputError("Ashley observation JSON must be an object")
    observations = data.get("observations")
    if not isinstance(observations, list) or not observations:
        raise InputError("Ashley dataset missing observations list")

    by_placenta: dict[str, dict[str, float]] = {}
    for obs in observations:
        if not isinstance(obs, dict):
            raise InputError("Malformed observation entry in Ashley dataset")
        rid = obs.get("record_id")
        if not isinstance(rid, str) or not rid.strip():
            raise InputError("Malformed record_id in Ashley dataset")
        ind_unit = obs.get("independent_unit")
        if not isinstance(ind_unit, dict):
            raise InputError(f"Malformed independent_unit in Ashley record {rid!r}")
        pid_raw = ind_unit.get("id")
        if not isinstance(pid_raw, str) or not pid_raw.strip():
            raise InputError(f"Malformed independent_unit.id in Ashley record {rid!r}")
        pid = pid_raw.strip()
        obs_obj = obs.get("observation")
        if not isinstance(obs_obj, dict):
            raise InputError(f"Malformed observation object in Ashley record {rid!r}")
        val = obs_obj.get("value")
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not math.isfinite(val):
            raise InputError(f"Malformed observation value in Ashley record {rid!r}")
        if val < 0.0:
            raise InputError(f"Negative rate in Ashley record {rid!r}: {val}")
        if abs(val) > MAX_OBS_MAGNITUDE:
            raise InputError(f"Observation value exceeds magnitude bound in Ashley record {rid!r}")

        field_key: str | None = None
        if "25d-maternal-loss" in rid:
            field_key = "maternal_loss_pmol_min_g"
        elif "25d-metabolized" in rid:
            field_key = "metabolized_pmol_min_g"
        elif "25d-fetal-transfer" in rid:
            field_key = "fetal_transfer_pmol_min_g"
        elif "25d-placental-storage" in rid:
            field_key = "tissue_retained_pmol_min_g"
        elif "125d-maternal" in rid:
            field_key = "d125_maternal_fmol_min_g"
        elif "125d-fetal" in rid:
            field_key = "d125_fetal_fmol_min_g"
        if field_key is not None:
            by_placenta.setdefault(pid, {})[field_key] = float(val)

    required_4part = {
        "maternal_loss_pmol_min_g",
        "fetal_transfer_pmol_min_g",
        "metabolized_pmol_min_g",
        "tissue_retained_pmol_min_g",
    }
    if not by_placenta:
        raise InputError("No Ashley placenta records parsed")

    rows: list[dict] = []
    max_abs_residual = 0.0
    for pid in sorted(by_placenta):
        d = by_placenta[pid]
        if not required_4part <= set(d):
            raise InputError(f"Ashley placenta {pid} missing 4-part mass balance components")
        ml = d["maternal_loss_pmol_min_g"]
        ft = d["fetal_transfer_pmol_min_g"]
        met = d["metabolized_pmol_min_g"]
        tis = d["tissue_retained_pmol_min_g"]
        if ml <= 0.0 or ft <= 0.0:
            raise InputError(f"Non-positive maternal loss or fetal transfer in {pid}")
        part_sum = ft + met + tis
        residual = abs(ml - part_sum)
        max_abs_residual = max(max_abs_residual, residual)
        if residual > 1e-12:
            raise InputError(f"4-part mass balance residual exceeds 1e-12 for {pid}: {residual}")
        f_fetal = ft / ml
        f_met = met / ml
        f_tis = tis / ml
        d125_m = d.get("d125_maternal_fmol_min_g")
        d125_f = d.get("d125_fetal_fmol_min_g")
        d125_asym = (d125_m / d125_f) if (d125_m is not None and d125_f and d125_f > 0) else None
        rows.append({
            "placenta_id": pid,
            "maternal_loss_pmol_min_g": ml,
            "fetal_transfer_pmol_min_g": ft,
            "metabolized_pmol_min_g": met,
            "tissue_retained_pmol_min_g": tis,
            "sum_of_three_fates_pmol_min_g": part_sum,
            "conservation_abs_residual_pmol_min_g": residual,
            "fraction_fetal_transfer": f_fetal,
            "fraction_metabolized": f_met,
            "fraction_tissue_retained": f_tis,
            "fraction_non_fetal_sink": f_met + f_tis,
            "naive_maternal_loss_as_fetal_overestimation_factor": ml / ft,
            "naive_fetal_as_maternal_uptake_underestimation_pct": 100.0 * (1.0 - f_fetal),
            "d125_maternal_fmol_min_g": d125_m,
            "d125_fetal_fmol_min_g": d125_f,
            "d125_maternal_over_fetal_export_ratio": d125_asym,
        })

    tot_ml = sum(r["maternal_loss_pmol_min_g"] for r in rows)
    tot_ft = sum(r["fetal_transfer_pmol_min_g"] for r in rows)
    tot_met = sum(r["metabolized_pmol_min_g"] for r in rows)
    tot_tis = sum(r["tissue_retained_pmol_min_g"] for r in rows)
    overest = [r["naive_maternal_loss_as_fetal_overestimation_factor"] for r in rows]

    d125_ratios = [
        r["d125_maternal_over_fetal_export_ratio"]
        for r in rows
        if r["d125_maternal_over_fetal_export_ratio"] is not None
    ]
    return {
        "study": "Ashley et al. (2022), eLife 11:e71094",
        "analyte": "13C-25(OH)D3 (pmol/min/g) and 1,25(OH)2D3 (fmol/min/g)",
        "regime": "ex_vivo_open_loop_300min_closed_4part_mass_balance",
        "source_json_sha256": sha256(raw),
        "n_placentas": len(rows),
        "max_conservation_abs_residual_pmol_min_g": max_abs_residual,
        "conservation_closed_within_1e12": max_abs_residual <= 1e-12,
        "cohort_summary": {
            "mean_fraction_fetal_transfer": statistics.mean(r["fraction_fetal_transfer"] for r in rows),
            "mean_fraction_metabolized": statistics.mean(r["fraction_metabolized"] for r in rows),
            "mean_fraction_tissue_retained": statistics.mean(r["fraction_tissue_retained"] for r in rows),
            "flux_weighted_fraction_fetal": tot_ft / tot_ml,
            "flux_weighted_fraction_metabolized": tot_met / tot_ml,
            "flux_weighted_fraction_tissue_retained": tot_tis / tot_ml,
            "naive_overestimation_factor_min": min(overest),
            "naive_overestimation_factor_max": max(overest),
            "naive_overestimation_factor_mean": statistics.mean(overest),
            "flux_weighted_naive_overestimation_factor": tot_ml / tot_ft,
            "d125_maternal_over_fetal_ratio_range": (
                [min(d125_ratios), max(d125_ratios)] if d125_ratios else None
            ),
        },
        "per_placenta_mass_balance": rows,
        "excluded_discrepancies_retained": (
            "24,25(OH)2D3 workbook block (nmol/min/g vs article pmol/min/g unit conflict) and "
            "unlinked single placenta-only 1,25(OH)2D3 row remain excluded."
        ),
    }


# ---------------------------------------------------------------------------
# Report rendering and bundle publication
# ---------------------------------------------------------------------------


def _render_report_markdown(report: dict) -> str:
    fb = report["sub_benchmarks"]["2A_i_open_circuit_faure_bardon"]
    el = report["sub_benchmarks"]["2A_ii_closed_circuit"]["eliesen_2024"]
    mb = report["sub_benchmarks"]["2A_ii_closed_circuit"]["mandelbrot_2019"]
    math_opt = report["sub_benchmarks"]["2A_ii_closed_circuit"].get("mathiesen_2020_optional")
    ash = report["sub_benchmarks"]["2A_iii_ashley_mass_balance"]

    run_mode_line = (
        f"- **Run mode:** Tracked clean-checkout benchmarks + opt-in local Mathiesen (2020) extension "
        f"(`--mathiesen` supplied: `{sanitize_md_inline(math_opt['source_csv_basename'])}`; "
        f"`artifacts_directory_consulted={report['artifacts_directory_consulted']}`)."
        if math_opt is not None
        else "- **Run mode:** Clean-checkout tracked datasets only (`--mathiesen` omitted; zero `artifacts/` files consulted)."
    )

    lines = [
        "# Benchmark 2A: Ex-Vivo Human Placental Transport & Partial-Identifiability Suite",
        "",
        "> **Scope & Non-Clinical Notice (Decision D29):** Retrospective computational benchmark on published",
        "> ex-vivo term human placental cotyledon perfusion datasets (`Homo sapiens`, elapsed assay time in minutes,",
        "> never gestational age). Establishes **zero** prospective biological validation, clinical relevance,",
        "> physiological setpoints, protocol instructions, or continuous human gestation. No cross-lab parameter",
        "> borrowing was performed (`cross_lab_parameter_borrowing: false`; `author_contacted: false`).",
        "",
        run_mode_line,
        "- **Model legend:** Open-circuit (`O0` hydraulic-only AP scaling, `O1` retarded drug wash-in, `O2` 2-stage hydraulic + tissue lag); "
        "Closed-circuit `[1/min]` (`M0` passive 2-compartment, `M1` reversible tissue binding, `M2` irreversible loss/metabolism).",
        "- **Abbreviations:** `AP` = antipyrine co-perfused hydraulic marker; `FTR` = fetal-to-maternal concentration ratio (`FC/MC`); "
        "`LOPO-CV` = leave-one-placenta-out cross-validation.",
        "",
        "## 2A-i. Open-Circuit Paired Drug-vs-Antipyrine Wash-In (Faure Bardon 2020)",
        "",
        f"- Source rows: `{fb['total_csv_rows']}` (`{fb['source_blank_rows_preserved']}` source blanks at `t = 0` preserved; max `FC/MC` vs cached `FTR` discrepancy `{fb['max_fc_over_mc_vs_cached_ftr_abs_error']:.2e}`).",
        f"- Physics: single-pass open-circuit wash-in (**zero** closed-circuit `Vf/Vm` ratios); "
        f"`{fb['n_cotyledons_ap_tau_at_sampling_floor']}/{fb['n_cotyledons_total']}` cotyledons hit the `0.25 min` AP hydraulic wash-in sampling floor (`<= 1.0 min` under 5 min sampling).",
        "",
        "| Drug group | n | Median AP `tau_hyd` (min) | AP at floor | Median Drug `tau_O1` (min) | Median `O2` tissue lag (min) | Cotyledons where lag beats `O0` (AICc) | LOPO RMSE `O0` | LOPO RMSE `O1` | LOPO RMSE `O2` |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for drug, grp in sorted(fb["group_summaries"].items()):
        lines.append(
            f"| `{sanitize_md_inline(drug)}` | {grp['n_placentas']} | {grp['median_antipyrine_tau_hyd_min']:.2f} | "
            f"{grp['n_antipyrine_tau_at_sampling_floor']}/{grp['n_placentas']} | "
            f"{grp['median_drug_tau_O1_min']:.2f} | {grp['median_tissue_lag_tau_O2_min']:.2f} | "
            f"{grp['n_cotyledons_lag_beats_hydraulic_aicc']}/{grp['n_placentas']} | "
            f"{fmt_opt(grp['lopo_mean_rmse_O0'], '.4f')} | {fmt_opt(grp['lopo_mean_rmse_O1'], '.4f')} | "
            f"{fmt_opt(grp['lopo_mean_rmse_O2'], '.4f')} |"
        )

    missing_180_text = (
        ", ".join(f"`{sanitize_md_inline(lbl)}`" for lbl in mb["missing_180min_labels_preserved"])
        if mb["missing_180min_labels_preserved"]
        else "none"
    )
    lines.extend([
        "",
        "## 2A-ii. Closed-Circuit Concentration-Space Identifiability & Profile-Likelihood Ridge",
        "",
        "### Eliesen et al. (2024) — Tofacitinib (`n = 3` + No-Placenta System Control)",
        "",
        f"- No-placenta system control (`n = {el['system_control_sorption']['n_numeric_points']}` numeric points, `{el['not_assessed_rows_preserved']}` `N/A` preserved): "
        f"`{el['system_control_sorption']['c_start_nM']:.1f} -> {el['system_control_sorption']['c_end_nM']:.1f} nM`, "
        f"`k_sys_nonneg = {el['system_control_sorption']['k_sys_nonnegative_sorption_per_min']:.5f} /min`.",
        f"- LOPO-CV mean RMSE (`nM`): `M0 = {fmt_opt(el['lopo_cv']['mean_rmse_M0'], '.2f')}`, `M1 = {fmt_opt(el['lopo_cv']['mean_rmse_M1'], '.2f')}`, `M2 = {fmt_opt(el['lopo_cv']['mean_rmse_M2'], '.2f')}`.",
        f"- Across a `5x` sweep of unmeasured `Vm/Vf in [0.5, 2.5]`, `k_fm` varies by at most `{el['ridge_summary']['max_k_fm_variation_factor_across_5x_volume_ratio']:.2f}x` while `(Vm/Vf, K_tissue, k_loss)` trade off along the profile ridge and dimensional `PS = k_fm * Vf` remains unidentifiable.",
        "",
        "### Mandelbrot et al. (2019) — Dolutegravir + Paired Antipyrine (`n = 5`)",
        "",
        f"- Source rows: `{mb['total_csv_rows']}` (missing `180 min` labels preserved without imputation: {missing_180_text}).",
        f"- LOPO-CV mean RMSE (`ng/mL`): `M0 = {fmt_opt(mb['lopo_cv']['mean_rmse_M0'], '.1f')}`, `M1 = {fmt_opt(mb['lopo_cv']['mean_rmse_M1'], '.1f')}`, `M2 = {fmt_opt(mb['lopo_cv']['mean_rmse_M2'], '.1f')}`.",
        "- `M2` profile-likelihood ridge over `r = Vm/Vf in [1.0, 2.5]`:",
        "",
        "| Placenta | RMSE spread across `r in [1.0, 2.5]` (%) | `k_fm` range (`/min`) | `k_mf` fold-change | `k_loss` range (`/min`) |",
        "| --- | ---: | --- | ---: | --- |",
    ])
    for row in mb["ridge_summary"]["per_placenta_M2_ridge_r_1_to_2p5"]:
        lines.append(
            f"| {sanitize_md_inline(row['placenta_label'])} | {row['rmse_relative_spread_pct']:.2f}% | "
            f"`[{row['k_fm_min_per_min']:.5f}, {row['k_fm_max_per_min']:.5f}]` | "
            f"{row['k_mf_fold_change_across_r_1_to_2p5']:.2f}x | "
            f"`[{row['k_loss_range_per_min'][0]:.5f}, {row['k_loss_range_per_min'][1]:.5f}]` |"
        )

    if math_opt is not None:
        acct = math_opt["row_accounting"]
        unmod_parts = [
            f"`{sanitize_md_inline(k)}: {v}`"
            for k, v in sorted(acct["unmodeled_analytes_within_ok_numeric_rows"].items())
        ]
        unmod_str = ", ".join(unmod_parts) if unmod_parts else "none"
        excl = math_opt["excluded_runs"]
        excl_str = (
            ", ".join(
                f"`{sanitize_md_inline(e['analyte'])} run-{sanitize_md_inline(e['perfusion_id'])}` "
                f"({e['n_paired_timepoints']} paired pts < 5)"
                for e in excl
            )
            if excl
            else "none"
        )
        lines.extend([
            "",
            "### Mathiesen et al. (2020) — Opt-In Local Extension (within source-reported OK duration)",
            "",
            f"- Row accounting: `{acct['total_csv_rows']}` total CSV rows -> `{acct['within_ok_total_rows']}` within source-reported OK duration "
            f"(`{acct['within_ok_blank_cells']}` blank cells, `{acct['within_ok_numeric_rows']}` numeric within-OK cells across all analytes); "
            f"`{acct['fitted_paired_cells']}` fitted paired Cortisol/Tryptophan cells (`{acct['unpaired_cells_dropped_incl_t0']}` unpaired cells incl. `t = 0` maternal-only rows dropped; "
            f"`{acct['excluded_run_cells_dropped']}` excluded-run cells dropped) under Mathiesen's `100 mL` / `<3 mL/h` QC bounds `r in [0.70, 1.50]`.",
            f"- Unmodeled analytes within OK numeric rows: {unmod_str}.",
            f"- Excluded runs (`< 5` paired timepoints): {excl_str}.",
        ])
        for an, res in sorted(math_opt["analytes"].items()):
            lines.append(
                f"- **{sanitize_md_inline(an)}** (`n = {res['n_valid_runs']}` runs; pooled LOPO-CV RMSE `nM`: "
                f"`M0 = {fmt_opt(res['lopo_cv']['mean_rmse_M0'], '.1f')}`, "
                f"`M1 = {fmt_opt(res['lopo_cv']['mean_rmse_M1'], '.1f')}`, "
                f"`M2 = {fmt_opt(res['lopo_cv']['mean_rmse_M2'], '.1f')}`):"
            )
            for antag, stats in sorted(res["by_antagonist"].items()):
                arm_cv = stats["lopo_cv"]
                arm_cv_str = (
                    f"; arm LOPO-CV `M0 = {fmt_opt(arm_cv['mean_rmse_M0'], '.1f')}` vs `M2 = {fmt_opt(arm_cv['mean_rmse_M2'], '.1f')} nM`"
                    if arm_cv["mean_rmse_M2"] is not None
                    else ""
                )
                lines.append(
                    f"  - `{sanitize_md_inline(antag)}` (`n = {stats['n_runs']}`): "
                    f"median `M2 k_loss = {stats['median_M2_k_loss_per_min']:.5f} /min`, "
                    f"median `M2 k_fm = {stats['median_M2_k_fm_per_min']:.5f} /min`, "
                    f"median RMSE `M0 = {stats['median_M0_rmse_nM']:.1f}` vs `M2 = {stats['median_M2_rmse_nM']:.1f} nM`, "
                    f"`M2` beats `M0` (BIC) in `{stats['n_runs_M2_beats_M0_bic']}/{stats['n_runs']}` runs{arm_cv_str}."
                )

    cs = ash["cohort_summary"]
    d125_range = cs.get("d125_maternal_over_fetal_ratio_range")
    d125_line = (
        f"- Active `1,25(OH)2D3` export asymmetry (`maternal / fetal`): `{d125_range[0]:.2f}x` to `{d125_range[1]:.2f}x`."
        if d125_range is not None
        else "- Active `1,25(OH)2D3` export asymmetry: `n/a`."
    )
    lines.extend([
        "",
        "## 2A-iii. Closed 4-Part Mass Balance (Ashley 2022, `n = 5` Placentas)",
        "",
        f"- Exact 4-part conservation (`maternal_loss = fetal_transfer + metabolized + tissue_retained`): max residual `{ash['max_conservation_abs_residual_pmol_min_g']:.2e} pmol/min/g` (`<= 1e-12`: `{ash['conservation_closed_within_1e12']}`).",
        f"- Mean fate fractions: fetal transfer `{100*cs['mean_fraction_fetal_transfer']:.1f}%`, metabolized `{100*cs['mean_fraction_metabolized']:.1f}%`, tissue retained `{100*cs['mean_fraction_tissue_retained']:.1f}%`.",
        f"- Naive maternal-loss proxy overestimates true fetal delivery by **`{cs['naive_overestimation_factor_min']:.2f}x` to `{cs['naive_overestimation_factor_max']:.2f}x`** (mean `{cs['naive_overestimation_factor_mean']:.2f}x`, flux-weighted `{cs['flux_weighted_naive_overestimation_factor']:.2f}x`).",
        d125_line,
        "",
        "## Limitations",
        "",
        "- Retrospective term ex-vivo cotyledon benchmark only; does not predict human gestation, nutrient sufficiency, or clinical setpoints.",
        "- Concentration-only closed-circuit studies identify effective rate constants `[1/min]` and system-control sorption, NOT dimensional permeability `PS [mL/min]` or tissue-vs-volume mass splits without per-run volume and recovery ledgers.",
    ])
    return "\n".join(lines) + "\n"


def _closed_fit_csv_row(study: str, placenta_label: str, unit: str, model_name: str, md: dict, best_aicc: str) -> dict:
    return {
        "study": neutralize_csv_formula(study),
        "placenta_label": neutralize_csv_formula(placenta_label),
        "unit": unit,
        "model": model_name,
        "k_params": md["k_params"],
        "k_mf_per_min": f"{md['k_mf_per_min']:.6f}",
        "k_fm_per_min": f"{md['k_fm_per_min']:.6f}",
        "k_mt_per_min": fmt_opt(md.get("k_mt_per_min"), ".6f", ""),
        "k_tm_per_min": fmt_opt(md.get("k_tm_per_min"), ".6f", ""),
        "K_tissue_equiv": fmt_opt(md.get("K_tissue_equiv"), ".6f", ""),
        "k_loss_per_min": fmt_opt(md.get("k_loss_per_min"), ".6f", ""),
        "boundary_fallback": "" if md.get("boundary_fallback") is None else md["boundary_fallback"],
        "rmse": f"{md['rmse']:.6f}",
        "aicc": "" if md["aicc"] is None else f"{md['aicc']:.4f}",
        "bic": f"{md['bic']:.4f}",
        "best_by_aicc": str(best_aicc == model_name),
    }


def placental_transport_benchmark(
    root: Path,
    output: Path,
    *,
    mathiesen_csv: Path | None = None,
) -> dict:
    """Run Benchmark 2A and publish an exclusive receipt-backed bundle."""
    raw_root = Path(root)
    repo_root = resolve_repo_root(raw_root)
    if repo_root.is_symlink() or not repo_root.is_dir():
        raise InputError(f"Repository root must be a non-symlink directory: {root}")
    out_path = Path(output).absolute()
    if out_path.exists() or out_path.is_symlink():
        raise InputError(f"Output already exists: {out_path}")

    fb_path = repo_root / FAURE_BARDON_REL
    mb_path = repo_root / MANDELBROT_REL
    el_path = repo_root / ELIESEN_REL
    ash_path = repo_root / ASHLEY_REL
    math_path = Path(mathiesen_csv) if mathiesen_csv is not None else None

    # Pre-validate all required tracked inputs and optional opt-in CSV before running optimizers.
    preflight_regular_file(fb_path, "Faure Bardon CSV", repo_root=repo_root, root_hint=True)
    preflight_regular_file(mb_path, "Mandelbrot CSV", repo_root=repo_root, root_hint=True)
    preflight_regular_file(el_path, "Eliesen CSV", repo_root=repo_root, root_hint=True)
    preflight_regular_file(
        ash_path, "Ashley observation JSON", max_bytes=MAX_JSON_BYTES, repo_root=repo_root, root_hint=True
    )
    if math_path is not None:
        preflight_regular_file(math_path, "Mathiesen cell_observations CSV")

    fb_res = analyze_faure_bardon_open_circuit(fb_path, repo_root=repo_root)
    el_res = analyze_eliesen_closed_circuit(el_path, repo_root=repo_root)
    mb_res = analyze_mandelbrot_closed_circuit(mb_path, repo_root=repo_root)
    ash_res = analyze_ashley_mass_balance(ash_path, repo_root=repo_root)
    math_res = analyze_mathiesen_optional(math_path) if math_path is not None else None
    artifacts_consulted = bool(
        math_path is not None and is_under_artifacts_dir(math_path, repo_root=raw_root)
    )
    exec_mode = (
        "tracked_perfusion_plus_opt_in_mathiesen"
        if math_res is not None
        else "clean_checkout_tracked_perfusion"
    )

    el_cons_max = max(
        pf["models"]["M1_reversible_tissue"]["mass_conservation_max_residual"]
        for pf in el_res["per_placenta_fits"]
    )
    mb_cons_max = max(
        pf["models"]["M1_reversible_tissue"]["mass_conservation_max_residual"]
        for pf in mb_res["per_placenta_fits"]
    )
    verification_checks = [
        {
            "case": "faure_bardon_ftr_identity",
            "max_abs_error": fb_res["max_fc_over_mc_vs_cached_ftr_abs_error"],
            "total_csv_rows": fb_res["total_csv_rows"],
            "passed": (
                fb_res["total_csv_rows"] == 912
                and fb_res["max_fc_over_mc_vs_cached_ftr_abs_error"] <= 1e-12
            ),
        },
        {
            "case": "eliesen_closed_circuit_conservation",
            "max_conservation_residual": el_cons_max,
            "n_placentas": len(el_res["per_placenta_fits"]),
            "passed": len(el_res["per_placenta_fits"]) == 3 and el_cons_max <= 1e-12,
        },
        {
            "case": "mandelbrot_closed_circuit_conservation",
            "max_conservation_residual": mb_cons_max,
            "n_placentas": len(mb_res["per_placenta_fits"]),
            "passed": len(mb_res["per_placenta_fits"]) == 5 and mb_cons_max <= 1e-12,
        },
        {
            "case": "ashley_4part_mass_conservation",
            "max_conservation_abs_residual_pmol_min_g": ash_res["max_conservation_abs_residual_pmol_min_g"],
            "n_placentas": ash_res["n_placentas"],
            "passed": (
                ash_res["conservation_closed_within_1e12"] is True
                and ash_res["n_placentas"] == 5
            ),
        },
    ]
    verification_failed = [row["case"] for row in verification_checks if not row["passed"]]
    verification_suite = {
        "all_passed": not verification_failed,
        "failed_cases": verification_failed,
        "checks": verification_checks,
    }

    input_manifest = {
        "schema_version": 1,
        "benchmark": RESULT_KIND,
        "mode": exec_mode,
        "tracked_inputs": {
            FAURE_BARDON_REL.as_posix(): fb_res["source_csv_sha256"],
            MANDELBROT_REL.as_posix(): mb_res["source_csv_sha256"],
            ELIESEN_REL.as_posix(): el_res["source_csv_sha256"],
            ASHLEY_REL.as_posix(): ash_res["source_json_sha256"],
        },
        "opt_in_external_inputs": (
            {
                "mathiesen_2020_csv_basename": math_res["source_csv_basename"],
                "sha256": math_res["source_csv_sha256"],
            }
            if math_res is not None
            else {}
        ),
    }
    input_raw = json_bytes(input_manifest)

    prov_report, prov_meta = build_d29_provenance(
        species_and_material_scope="homo_sapiens_ex_vivo_term_placental_cotyledon_perfusion_transport",
        developmental_stage="ex_vivo_term_placental_cotyledon_at_delivery",
        execution_mode=exec_mode,
        artifacts_directory_consulted=artifacts_consulted,
        credits=[
            "Faure Bardon et al. (2020, PLoS ONE 15(4):e0232140) — open-circuit letermovir/maribavir + antipyrine perfusion.",
            "Mandelbrot et al. (2019, Antimicrob Agents Chemother) — closed-circuit dolutegravir + antipyrine perfusion.",
            "Eliesen et al. (2024) — closed-circuit tofacitinib + no-placenta system control perfusion.",
            "Ashley et al. (2022, eLife 11:e71094) — 4-part 13C-25(OH)D3 placental mass balance.",
            "Mathiesen et al. (2020) — optional local cortisol/tryptophan + carbenoxolone perfusion extension.",
        ],
        extra_guardrails={"cross_lab_parameter_borrowing": False},
    )

    report = {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        **prov_report,
        "species": "Homo sapiens",
        "time_is": "elapsed ex vivo perfusion assay time in minutes; not gestational age or developmental time",
        "cross_lab_parameter_borrowing": False,
        "opt_in_mathiesen_supplied": math_res is not None,
        "verification_suite": verification_suite,
        "all_verification_gates_passed": verification_suite["all_passed"],
        "sub_benchmarks": {
            "2A_i_open_circuit_faure_bardon": fb_res,
            "2A_ii_closed_circuit": {
                "eliesen_2024": el_res,
                "mandelbrot_2019": mb_res,
                "mathiesen_2020_optional": math_res,
            },
            "2A_iii_ashley_mass_balance": ash_res,
        },
    }

    # Build clean CSV tables with explicit static schemas and formula-neutralized untrusted label cells.
    open_rows = [
        {
            "study_drug": neutralize_csv_formula(r["study_drug"]),
            "placenta_label": neutralize_csv_formula(r["placenta_label"]),
            "n_timepoints_fit": r["n_timepoints_fit"],
            "ap_ftr_inf": f"{r['antipyrine_ftr_inf']:.6f}",
            "ap_tau_hyd_min": f"{r['antipyrine_tau_hyd_min']:.4f}",
            "ap_tau_at_sampling_floor": str(r["antipyrine_tau_at_sampling_floor"]),
            "ap_mc_max_over_min": fmt_opt(r["antipyrine_mc_max_over_min"], ".4f", ""),
            "o0_kappa": f"{r['O0_hydraulic_only']['clearance_index_kappa']:.6f}",
            "o0_rmse": f"{r['O0_hydraulic_only']['rmse']:.6f}",
            "o0_aicc": fmt_opt(r["O0_hydraulic_only"]["aicc"], ".4f", ""),
            "o1_kappa": f"{r['O1_retarded_washin']['clearance_index_kappa']:.6f}",
            "o1_tau_drug_min": f"{r['O1_retarded_washin']['tau_drug_min']:.4f}",
            "o1_retardation_factor": f"{r['O1_retarded_washin']['retardation_factor_tau_drug_over_hyd']:.4f}",
            "o1_rmse": f"{r['O1_retarded_washin']['rmse']:.6f}",
            "o1_aicc": fmt_opt(r["O1_retarded_washin"]["aicc"], ".4f", ""),
            "o2_kappa": f"{r['O2_two_stage_tissue_lag']['clearance_index_kappa']:.6f}",
            "o2_tau_tissue_min": f"{r['O2_two_stage_tissue_lag']['tau_tissue_min']:.4f}",
            "o2_rmse": f"{r['O2_two_stage_tissue_lag']['rmse']:.6f}",
            "o2_aicc": fmt_opt(r["O2_two_stage_tissue_lag"]["aicc"], ".4f", ""),
            "best_by_aicc": r["best_by_aicc"],
        }
        for r in fb_res["per_cotyledon_fits"]
    ]

    closed_rows: list[dict] = []
    for study_key, fits_src, unit in (
        ("eliesen_2024_tofacitinib", el_res["per_placenta_fits"], "nM"),
        ("mandelbrot_2019_dolutegravir", mb_res["per_placenta_fits"], "ng/mL"),
    ):
        for pf in fits_src:
            for model_name, md in sorted(pf["models"].items()):
                closed_rows.append(
                    _closed_fit_csv_row(study_key, pf["placenta_label"], unit, model_name, md, pf["best_by_aicc"])
                )
    if math_res is not None:
        for an, an_data in sorted(math_res["analytes"].items()):
            for pf in an_data["per_run_fits"]:
                for model_name, md in sorted(pf["models"].items()):
                    closed_rows.append(
                        _closed_fit_csv_row(
                            f"mathiesen_2020_{an.lower()}",
                            f"run-{pf['perfusion_id']}({pf['antagonist']})",
                            "nM",
                            model_name,
                            md,
                            pf["best_by_aicc"],
                        )
                    )

    all_ridges = list(el_res["profile_likelihood_ridges"]) + list(mb_res["profile_likelihood_ridges"])
    if math_res is not None:
        all_ridges.extend(math_res["profile_likelihood_ridges"])
    ridge_csv_rows = [
        {
            "study": neutralize_csv_formula(r["study"]),
            "placenta_label": neutralize_csv_formula(r["placenta_label"]),
            "model": r["model"],
            "r_vm_over_vf": f"{r['r_vm_over_vf']:.4f}",
            "rmse": f"{r['rmse']:.6f}",
            "profile_delta_nll": f"{r['profile_delta_nll']:.6f}",
            "k_fm_per_min": f"{r['k_fm_per_min']:.6f}",
            "k_mf_per_min": f"{r['k_mf_per_min']:.6f}",
            "k_mt_per_min": f"{r['k_mt_per_min']:.6f}",
            "k_tm_per_min": f"{r['k_tm_per_min']:.6f}",
            "ktm_at_lower_bound": str(r["ktm_at_lower_bound"]),
            "K_tissue_equiv": fmt_opt(r["K_tissue_equiv"], ".6f", ""),
            "k_loss_per_min": f"{r['k_loss_per_min']:.6f}",
            "maternal_exit_sum_per_min": f"{r['maternal_exit_sum_per_min']:.6f}",
            "distribution_capacity_proxy": fmt_opt(r["distribution_capacity_proxy"], ".6f", ""),
        }
        for r in all_ridges
    ]

    ash_csv_rows = [
        {
            "placenta_id": neutralize_csv_formula(r["placenta_id"]),
            "maternal_loss_pmol_min_g": f"{r['maternal_loss_pmol_min_g']:.12f}",
            "fetal_transfer_pmol_min_g": f"{r['fetal_transfer_pmol_min_g']:.12f}",
            "metabolized_pmol_min_g": f"{r['metabolized_pmol_min_g']:.12f}",
            "tissue_retained_pmol_min_g": f"{r['tissue_retained_pmol_min_g']:.12f}",
            "conservation_abs_residual_pmol_min_g": f"{r['conservation_abs_residual_pmol_min_g']:.3e}",
            "fraction_fetal_transfer": f"{r['fraction_fetal_transfer']:.6f}",
            "fraction_metabolized": f"{r['fraction_metabolized']:.6f}",
            "fraction_tissue_retained": f"{r['fraction_tissue_retained']:.6f}",
            "naive_overestimation_factor": f"{r['naive_maternal_loss_as_fetal_overestimation_factor']:.4f}",
        }
        for r in ash_res["per_placenta_mass_balance"]
    ]

    files = {
        "input_manifest.json": input_raw,
        "placental_transport_report.json": json_bytes(report),
        "open_circuit_fits.csv": csv_bytes(list(OPEN_CIRCUIT_COLUMNS), open_rows),
        "closed_circuit_fits.csv": csv_bytes(list(CLOSED_CIRCUIT_COLUMNS), closed_rows),
        "profile_likelihood_ridges.csv": csv_bytes(list(RIDGE_COLUMNS), ridge_csv_rows),
        "ashley_mass_balance.csv": csv_bytes(list(ASHLEY_COLUMNS), ash_csv_rows),
        "REPORT.md": _render_report_markdown(report).encode("utf-8"),
    }
    metadata = {
        **prov_meta,
        "species": "Homo sapiens",
        "cross_lab_parameter_borrowing": False,
        "opt_in_mathiesen_supplied": math_res is not None,
        "all_verification_gates_passed": verification_suite["all_passed"],
    }
    receipt = publish_bundle(out_path, kind=RESULT_KIND, input_raw=input_raw, files=files, metadata=metadata)
    if not verification_suite["all_passed"]:
        raise InputError(
            "Placental transport verification gates failed: "
            + ", ".join(verification_suite["failed_cases"])
            + f" (bundle remains published for diagnosis at {out_path})"
        )
    return receipt
