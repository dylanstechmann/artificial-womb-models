"""Pure-stdlib Optimal Experimental Design (OED) & Falsifiable Test-Matrix Synthesizer.

Authorized under Decision D29 (100% Python standard library; strictly read-only
imports of existing D29 physics/engineering kernels and Wave F/G tracked summaries).

Computes D-/A-/E-optimal Fisher Information Matrix (FIM) spectral metrics via
``symmetric_jacobi_eigen`` (``log det FIM``, condition number, CRLB standard
deviations, effective rank, nullspace directions) and Gaussian likelihood-ratio /
KL / BIC model-discrimination power across all 6 D29 domains:

1. ``mod_1b_niche_mechanics``: Probe-radius & hold-time design separating
   poroelastic (``25x`` timescale shift for ``15 um`` vs ``3 um``) from
   scale-invariant viscoelastic relaxation (``1x``), and removing short-hold
   truncation bias.
2. ``mod_2a_placental_transport``: Ridge-breaking sampling + co-perfused
   antipyrine + terminal 4-part mass balance breaking ``(V_m/V_f, k_loss)`` and
   tissue-vs-metabolism confounding (anchored to tracked ``Ashley 2022``).
3. ``mod_2a_avascular_diffusion``: Paired ``(F_O2, F_CO2, P_gauge, Bi)``
   isocapnic (``3.42%``) vs fixed-``5%`` CO2 perturbations + radial ``(r=0, R/2)``
   O2/pH optode placement separating hypoxia from the Wave G ``33%-38%``
   acidotic-yet-normoxic regime (strictly species-separated).
4. ``mod_2b_metabolic_partitioning``: Exact ``J_MID^T J_MID`` metabolite panel
   selection (``Cit+Glu+Suc+Mal`` rank 5, ``cond = 47.93`` vs rank 3/4 deficient
   panels) + positional disambiguation collapsing MS1 positional-skew bands.
5. ``mod_3a_ap_oxygenator_hydraulics``: Strictly non-biological mock-loop
   ``(Q, Q_g/Q_b, dP, V_draw < 5% prime)`` sweep separating ``k_blood`` vs
   ``k_mem``, viscous vs quadratic minor losses, and 3-law hemolysis envelopes.
6. ``mod_3b_3c_estimation_and_control``: Greedy D-optimal sensor addition curve
   (``bulk_only`` rank 2 -> ``full_combined`` rank 4, ``cond = 1292.15``),
   ``T39`` Phase-1 knot placement vs post-settle washout (Wave F ``0.038 -> 0.932``),
   and AR(1) ``k=3`` drift-catching persistence against Cell 6 stealth flow bias.

Strictly mathematical model-discrimination tables only:
``protocol_instruction: false``, ``clinical_setpoints: false``,
``procurement_authorized: false``, ``cross_species_pooling: false``,
``biological_gates_advanced: 0``, ``simulation_only: true``.
"""
from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping, Sequence

from ..artifacts import InputError
from ..benchmarks import placental_transport as pt
from ..engineering import _t37_t38_adapter as adapter
from ..engineering import ap_oxygenator_hydraulics as ap
from ..engineering import causal_state_estimation as cse
from ..engineering import closed_loop_ap_control as cl
from ..physics import metabolic_partitioning as mp
from ..physics import niche_mechanics as nm
from ..physics import reaction_diffusion as rd
from ..physics._fitting import symmetric_jacobi_eigen

CHI2_95_1DF = 3.841458820694124
STRONG_BIC_THRESHOLD = 6.0
ASTM_MAX_DRAW_FRACTION = 0.05

OED_DOMAIN_IDS: tuple[str, ...] = (
    "mod_1b_niche_mechanics",
    "mod_2a_placental_transport",
    "mod_2a_avascular_diffusion",
    "mod_2b_metabolic_partitioning",
    "mod_3a_ap_oxygenator_hydraulics",
    "mod_3b_3c_estimation_and_control",
)

OED_VERIFICATION_CHECK_IDS: tuple[str, ...] = (
    "fim_eigen_and_oed_monotonicity_exact",
    "mod_1b_and_2a_discrimination_walls_verified",
    "mod_2b_panel_rank_5_and_glutamate_separation_verified",
    "mod_3a_mock_loop_separation_and_astm_draw_bound_verified",
    "mod_3b_3c_greedy_sensor_curve_t39_knots_and_ar1_k3_verified",
    "non_clinical_guardrails_and_adversarial_rejection_enforced",
)

OED_GUARDRAILS: dict[str, object] = {
    "protocol_instruction": False,
    "clinical_setpoints": False,
    "procurement_authorized": False,
    "cross_species_pooling": False,
    "biological_gates_advanced": 0,
    "biological_validation_claim": False,
    "simulation_only": True,
    "all_prices_null": True,
    "mathematical_model_discrimination_only": True,
}


# ---------------------------------------------------------------------------
# 1. Fail-closed numeric & OED spectral primitives
# ---------------------------------------------------------------------------


def _require_finite_float(
    value: object,
    name: str,
    *,
    positive: bool = False,
    nonneg: bool = False,
    max_abs: float = 1e100,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise InputError(f"{name} must be a finite numeric scalar, got {value!r}")
    out = float(value)
    if positive and out <= 0.0:
        raise InputError(f"{name} must be strictly positive, got {out}")
    if nonneg and out < 0.0:
        raise InputError(f"{name} must be non-negative, got {out}")
    if abs(out) > max_abs:
        raise InputError(f"{name} exceeds magnitude bound ({max_abs:.1e}): {out}")
    return out


def _require_nonempty_str_seq(items: Sequence[object], name: str) -> tuple[str, ...]:
    if not isinstance(items, (list, tuple)) or not items:
        raise InputError(f"{name} must be a non-empty sequence of strings")
    out: list[str] = []
    seen: set[str] = set()
    for idx, item in enumerate(items):
        if not isinstance(item, str) or not item.strip():
            raise InputError(f"{name}[{idx}] must be a non-empty string")
        if item in seen:
            raise InputError(f"{name} contains duplicate entry: {item!r}")
        seen.add(item)
        out.append(item)
    return tuple(out)


def compute_fim_from_jacobian(
    jacobian: Sequence[Sequence[float]],
    sigmas: Sequence[float],
) -> list[list[float]]:
    """Compute exact symmetrized ``FIM = J^T R^{-1} J`` for ``R = diag(sigma_i^2)``."""
    if not isinstance(jacobian, (list, tuple)) or not jacobian:
        raise InputError("jacobian must be a non-empty 2D sequence (n_obs x n_params)")
    if not isinstance(sigmas, (list, tuple)) or len(sigmas) != len(jacobian):
        raise InputError(
            f"sigmas length ({len(sigmas) if isinstance(sigmas, (list, tuple)) else 'invalid'}) "
            f"must match jacobian row count ({len(jacobian)})"
        )
    p = len(jacobian[0]) if isinstance(jacobian[0], (list, tuple)) else 0
    if p <= 0:
        raise InputError("jacobian must have at least 1 parameter column")

    inv_vars: list[float] = []
    rows: list[list[float]] = []
    for i, (row, sig) in enumerate(zip(jacobian, sigmas)):
        s_val = _require_finite_float(sig, f"sigmas[{i}]", positive=True)
        inv_vars.append(1.0 / (s_val * s_val))
        if not isinstance(row, (list, tuple)) or len(row) != p:
            raise InputError(f"jacobian row {i} must have length {p}")
        rows.append([_require_finite_float(v, f"jacobian[{i}][{j}]") for j, v in enumerate(row)])

    fim = [[0.0] * p for _ in range(p)]
    for i, row in enumerate(rows):
        w = inv_vars[i]
        for a in range(p):
            wa = w * row[a]
            for b in range(a, p):
                fim[a][b] += wa * row[b]
    for a in range(p):
        for b in range(a):
            fim[a][b] = fim[b][a]
    return fim


def finite_diff_jacobian(
    fn: Callable[[list[float]], Sequence[float]],
    theta: Sequence[float],
    *,
    eps_rel: float = 1e-5,
    eps_abs: float = 1e-6,
    bounds: Sequence[tuple[float | None, float | None]] | None = None,
) -> list[list[float]]:
    """Compute central-difference (or bound-safe one-sided) Jacobian ``dy/dtheta`` (n_obs x n_params)."""
    if not isinstance(theta, (list, tuple)) or not theta:
        raise InputError("theta must be a non-empty parameter vector")
    x = [_require_finite_float(v, f"theta[{j}]") for j, v in enumerate(theta)]
    er = _require_finite_float(eps_rel, "eps_rel", positive=True)
    ea = _require_finite_float(eps_abs, "eps_abs", positive=True)
    p = len(x)
    if bounds is not None and len(bounds) != p:
        raise InputError(f"bounds length ({len(bounds)}) must match theta length ({p})")

    y0 = [_require_finite_float(v, f"y0[{i}]") for i, v in enumerate(fn(list(x)))]
    m = len(y0)
    if m == 0:
        raise InputError("Model output vector must be non-empty")

    jac = [[0.0] * p for _ in range(m)]
    for j in range(p):
        h = max(ea, er * max(1.0, abs(x[j])))
        lo, hi = bounds[j] if bounds is not None else (None, None)
        can_plus = hi is None or (x[j] + h) <= hi
        can_minus = lo is None or (x[j] - h) >= lo
        if can_plus and can_minus:
            xp = list(x)
            xm = list(x)
            xp[j] += h
            xm[j] -= h
            yp = [_require_finite_float(v, f"yp[{i}]") for i, v in enumerate(fn(xp))]
            ym = [_require_finite_float(v, f"ym[{i}]") for i, v in enumerate(fn(xm))]
            if len(yp) != m or len(ym) != m:
                raise InputError("Inconsistent output dimension during Jacobian evaluation")
            inv_2h = 0.5 / h
            for i in range(m):
                jac[i][j] = (yp[i] - ym[i]) * inv_2h
        elif can_plus:
            xp = list(x)
            xp[j] += h
            yp = [_require_finite_float(v, f"yp[{i}]") for i, v in enumerate(fn(xp))]
            if len(yp) != m:
                raise InputError("Inconsistent output dimension during Jacobian evaluation")
            inv_h = 1.0 / h
            for i in range(m):
                jac[i][j] = (yp[i] - y0[i]) * inv_h
        elif can_minus:
            xm = list(x)
            xm[j] -= h
            ym = [_require_finite_float(v, f"ym[{i}]") for i, v in enumerate(fn(xm))]
            if len(ym) != m:
                raise InputError("Inconsistent output dimension during Jacobian evaluation")
            inv_h = 1.0 / h
            for i in range(m):
                jac[i][j] = (y0[i] - ym[i]) * inv_h
        else:
            raise InputError(f"Parameter index {j} has degenerate bounds preventing finite differences")
    return jac


def evaluate_oed_criteria(
    fim: Sequence[Sequence[float]],
    param_names: Sequence[str],
    *,
    rtol: float = 1e-9,
    reg_eps: float = 1e-12,
) -> dict[str, object]:
    """Compute D-/A-/E-optimality, rank, condition number, and CRLB via ``symmetric_jacobi_eigen``."""
    names = _require_nonempty_str_seq(param_names, "param_names")
    rtol_f = _require_finite_float(rtol, "rtol", positive=True)
    reg_f = _require_finite_float(reg_eps, "reg_eps", positive=True)
    p = len(names)
    if not isinstance(fim, (list, tuple)) or len(fim) != p:
        raise InputError(f"fim must be a {p}x{p} symmetric matrix")

    matrix: list[list[float]] = []
    for i, row in enumerate(fim):
        if not isinstance(row, (list, tuple)) or len(row) != p:
            raise InputError(f"fim row {i} must have length {p}")
        matrix.append([_require_finite_float(v, f"fim[{i}][{j}]") for j, v in enumerate(row)])

    eigenvalues, eigenvectors = symmetric_jacobi_eigen(matrix)
    lam_max = eigenvalues[0]
    lam_min = eigenvalues[-1]
    if lam_min < -max(1e-8 * max(1.0, abs(lam_max)), 1e-12):
        raise InputError(f"FIM is significantly indefinite (min eigenvalue = {lam_min:.3e})")

    rank_thresh = max(rtol_f * max(lam_max, 0.0), 1e-15)
    eff_rank = sum(1 for ev in eigenvalues if ev > rank_thresh)
    full_rank = eff_rank == p

    log_det_reg = math.fsum(math.log(max(ev, 0.0) + reg_f) for ev in eigenvalues)
    active_eigs = [ev for ev in eigenvalues if ev > rank_thresh]
    log_det_active = math.fsum(math.log(ev) for ev in active_eigs) if active_eigs else None

    if full_rank:
        log_det_fim: float | None = math.fsum(math.log(ev) for ev in eigenvalues)
        cond: float | None = lam_max / lam_min
        a_opt_trace: float | None = math.fsum(1.0 / ev for ev in eigenvalues)
        crlb_std: dict[str, float | None] = {}
        for i, pname in enumerate(names):
            var_i = math.fsum(
                (eigenvectors[i][k] * eigenvectors[i][k]) / eigenvalues[k] for k in range(p)
            )
            crlb_std[pname] = math.sqrt(max(0.0, var_i))
    else:
        log_det_fim = None
        cond = None
        a_opt_trace = None
        crlb_std = {pname: None for pname in names}

    nullspace_vectors: list[dict[str, float]] = []
    for k, ev in enumerate(eigenvalues):
        if ev <= rank_thresh:
            nullspace_vectors.append({names[i]: eigenvectors[i][k] for i in range(p)})

    return {
        "dimension": p,
        "param_names": list(names),
        "eigenvalues": [float(ev) for ev in eigenvalues],
        "lambda_max": float(lam_max),
        "lambda_min": float(lam_min),
        "rank_threshold": float(rank_thresh),
        "effective_rank": int(eff_rank),
        "full_rank": bool(full_rank),
        "log_det_fim": log_det_fim,
        "log_det_fim_regularized": float(log_det_reg),
        "log_det_active_subspace": log_det_active,
        "a_opt_trace_cov": a_opt_trace,
        "e_opt_min_eig": float(max(0.0, lam_min)),
        "condition_number": cond,
        "crlb_std": crlb_std,
        "nullspace_vectors": nullspace_vectors,
    }


def gaussian_discrimination_power(
    y_model_a: Sequence[float],
    y_model_b: Sequence[float],
    sigmas: Sequence[float],
    *,
    k_params_a: int = 0,
    k_params_b: int = 0,
) -> dict[str, object]:
    """Compute exact Gaussian likelihood-ratio ``Delta NLL``, KL divergence, and ``Delta BIC``."""
    if not isinstance(y_model_a, (list, tuple)) or not y_model_a:
        raise InputError("y_model_a must be a non-empty numeric sequence")
    if not isinstance(y_model_b, (list, tuple)) or len(y_model_b) != len(y_model_a):
        raise InputError("y_model_b must match length of y_model_a")
    if not isinstance(sigmas, (list, tuple)) or len(sigmas) != len(y_model_a):
        raise InputError("sigmas must match length of y_model_a")
    for k_val, k_name in ((k_params_a, "k_params_a"), (k_params_b, "k_params_b")):
        if isinstance(k_val, bool) or not isinstance(k_val, int) or k_val < 0:
            raise InputError(f"{k_name} must be a non-negative integer, got {k_val!r}")

    n = len(y_model_a)
    z_sq: list[float] = []
    max_abs_z = 0.0
    for i, (a, b, s) in enumerate(zip(y_model_a, y_model_b, sigmas)):
        af = _require_finite_float(a, f"y_model_a[{i}]")
        bf = _require_finite_float(b, f"y_model_b[{i}]")
        sf = _require_finite_float(s, f"sigmas[{i}]", positive=True)
        z = abs(af - bf) / sf
        if z > max_abs_z:
            max_abs_z = z
        z_sq.append(z * z)

    delta_chi2 = math.fsum(z_sq)
    delta_nll = 0.5 * delta_chi2
    delta_bic = delta_chi2 + (k_params_b - k_params_a) * math.log(max(n, 1))
    return {
        "n_observations": n,
        "max_abs_z": float(max_abs_z),
        "delta_chi2": float(delta_chi2),
        "delta_nll": float(delta_nll),
        "kl_divergence_nats": float(delta_nll),
        "delta_bic": float(delta_bic),
        "exceeds_chi2_95_1df": bool(delta_chi2 > CHI2_95_1DF),
        "exceeds_delta_nll_3p84": bool(delta_nll > CHI2_95_1DF),
        "strong_bic_evidence": bool(delta_bic >= STRONG_BIC_THRESHOLD),
    }


def _build_ovine_channel_subset_fim(
    sens: cse.OvineSensitivityTrajectories,
    channels: Sequence[str],
    *,
    dropout_step_stride: int | None = None,
) -> list[list[float]]:
    """Build exact 4x4 Ovine FIM for an arbitrary channel subset using read-only T38 sensitivities."""
    unique_channels = _require_nonempty_str_seq(channels, "channels")
    p = len(cse.LATENT_PARAM_NAMES)
    ch_index = {name: idx for idx, name in enumerate(cse.ALL_OVINE_OBS_CHANNELS)}
    n_t = len(sens.times)
    fim = [[0.0] * p for _ in range(p)]
    for ch in unique_channels:
        if ch not in ch_index:
            raise InputError(f"Unknown ovine observation channel: {ch!r}")
    for k in range(1, n_t):
        if dropout_step_stride is not None and (k % dropout_step_stride == 0):
            continue
        for ch in unique_channels:
            c_idx = ch_index[ch]
            inv_var = 1.0 / (cse.OVINE_OBS_SIGMAS[ch] ** 2)
            for a in range(p):
                sa = sens.sensitivities[a][k][c_idx]
                for b in range(a, p):
                    fim[a][b] += sa * sens.sensitivities[b][k][c_idx] * inv_var
    for a in range(p):
        for b in range(a):
            fim[a][b] = fim[b][a]
    return fim


def validate_mock_loop_draw_bound(
    v_draw_mL: float,
    v_prime_mL: float,
    *,
    max_draw_fraction: float = ASTM_MAX_DRAW_FRACTION,
) -> float:
    """Enforce ASTM F1841 sampling-volume draw ceiling ``V_draw / V_prime < 5%`` fail-closed."""
    vd = _require_finite_float(v_draw_mL, "v_draw_mL", nonneg=True)
    vp = _require_finite_float(v_prime_mL, "v_prime_mL", positive=True)
    limit = _require_finite_float(max_draw_fraction, "max_draw_fraction", positive=True)
    frac = vd / vp
    if frac >= limit - 1e-12:
        raise InputError(
            f"Mock-loop draw fraction {frac:.6f} ({vd:.3f}/{vp:.3f} mL) violates "
            f"ASTM bound (< {limit:.4f})"
        )
    return frac


def greedy_d_optimal_sensor_addition(
    sens: cse.OvineSensitivityTrajectories,
    *,
    base_channels: Sequence[str] | None = None,
    candidate_channels: Sequence[str] | None = None,
    rtol: float = 1e-9,
    reg_eps: float = 1e-12,
) -> list[dict[str, object]]:
    """Greedily add sensors from ``base_channels`` to maximize ``log det(FIM + eps*I)``."""
    base = _require_nonempty_str_seq(
        cse.SENSOR_REGIME_CHANNELS["bulk_only"] if base_channels is None else base_channels,
        "base_channels",
    )
    base_set = set(base)
    if candidate_channels is None:
        remaining = [ch for ch in cse.ALL_OVINE_OBS_CHANNELS if ch not in base_set]
    else:
        cand_tuple = _require_nonempty_str_seq(candidate_channels, "candidate_channels")
        overlap = base_set & set(cand_tuple)
        if overlap:
            raise InputError(f"candidate_channels overlap base_channels: {sorted(overlap)}")
        remaining = list(cand_tuple)
    for ch in (*base, *remaining):
        if ch not in cse.OVINE_OBS_SIGMAS:
            raise InputError(f"Channel {ch!r} is not in OVINE_OBS_SIGMAS")

    selected = list(base)
    steps: list[dict[str, object]] = []

    def _record_step(step_idx: int, added_ch: str, prev_reg_ld: float | None) -> float:
        fim = _build_ovine_channel_subset_fim(sens, selected)
        oed = evaluate_oed_criteria(fim, cse.LATENT_PARAM_NAMES, rtol=rtol, reg_eps=reg_eps)
        cur_reg_ld = float(oed["log_det_fim_regularized"])
        delta_ld = 0.0 if prev_reg_ld is None else (cur_reg_ld - prev_reg_ld)
        crlb = oed["crlb_std"]
        steps.append({
            "step": step_idx,
            "added_channel": added_ch,
            "n_channels": len(selected),
            "active_channels": list(selected),
            "effective_rank": int(oed["effective_rank"]),
            "full_rank": bool(oed["full_rank"]),
            "log_det_fim": oed["log_det_fim"],
            "log_det_fim_regularized": cur_reg_ld,
            "delta_log_det_regularized": float(delta_ld),
            "a_opt_trace_cov": oed["a_opt_trace_cov"],
            "e_opt_min_eig": float(oed["e_opt_min_eig"]),
            "condition_number": oed["condition_number"],
            "crlb_f_shunt": crlb["f_shunt"],
            "crlb_fouling_scale": crlb["fouling_scale"],
            "crlb_r_cer_share": crlb["r_cer_share"],
            "crlb_delta_r_u": crlb["delta_r_u_mmHg_s_per_mL"],
        })
        return cur_reg_ld

    prev_ld = _record_step(0, "baseline_bulk_only", None)
    step_num = 1
    while remaining:
        best_ch = None
        best_key = None
        for cand in remaining:
            trial_fim = _build_ovine_channel_subset_fim(sens, [*selected, cand])
            trial_oed = evaluate_oed_criteria(trial_fim, cse.LATENT_PARAM_NAMES, rtol=rtol, reg_eps=reg_eps)
            # Prioritize regularized D-optimality, then effective rank, then E-optimality, then stable name order
            key = (
                round(float(trial_oed["log_det_fim_regularized"]), 12),
                int(trial_oed["effective_rank"]),
                round(float(trial_oed["e_opt_min_eig"]), 12),
                cand,
            )
            if best_key is None or (key[:3] > best_key[:3]) or (key[:3] == best_key[:3] and cand < best_ch):
                best_key = key
                best_ch = cand
        assert best_ch is not None
        selected.append(best_ch)
        remaining.remove(best_ch)
        prev_ld = _record_step(step_num, best_ch, prev_ld)
        step_num += 1
    return steps


# ---------------------------------------------------------------------------
# 2. Domain-Specific OED Synthesizers (all 6 D29 domains)
# ---------------------------------------------------------------------------


def synthesize_mod1b_niche_mechanics_oed() -> dict[str, object]:
    """Domain 1 (Mod 1B): Probe-radius (3 vs 15 um -> 25x vs 1x) & hold-time OED."""
    r_small_m = 3.0e-6
    r_large_m = 15.0e-6
    d_eff_m2_s = 1.0e-13  # Representative ECM/hydrogel poroelastic diffusivity (tau_3um=90 s, tau_15um=2250 s; decay tau/pi^2 = 9.1 vs 228 s)
    g_inf_true = 0.20
    t_ramp_s = 4.0
    sigma_norm_stress = 0.015

    tau_small_s = nm.poroelastic_timescale_s(r_small_m, d_eff_m2_s)  # 90.0 s
    tau_large_s = nm.poroelastic_timescale_s(r_large_m, d_eff_m2_s)  # 2250.0 s
    poro_ratio = nm.poroelastic_scaling_ratio(r_large_m, r_small_m)  # exact 25.0x
    ve_ratio = 1.0  # Intrinsic viscoelasticity is probe-radius invariant

    hold_confound = nm.evaluate_hold_window_confound(
        lambda t: nm.poroelastic_relaxation([t], g_inf_true, tau_large_s)[0],
        t_ramp_s=t_ramp_s,
        short_hold_s=40.0,
        long_hold_s=1000.0,
    )

    # Monotone nested rheometer sampling schedule (strictly extending hold window preserves early-time resolution)
    master_knots = (
        0.0, 1.0, 2.0, 4.0, 8.0, 12.0, 20.0, 30.0, 40.0,
        60.0, 100.0, 160.0, 250.0, 375.0, 500.0,
        650.0, 800.0, 1000.0,
    )

    def _time_grid(t_hold: float) -> list[float]:
        return [t for t in master_knots if t <= t_hold + 1e-12]

    # Parameter vector theta = [g_inf, tau_small_s, log_scale_exponent_alpha]
    # where tau(R_large) = tau_small * (R_large / R_small)^alpha (alpha=2 poroelastic, alpha=0 viscoelastic)
    param_names = ("g_inf", "tau_ref_3um_s", "radius_scaling_exponent_alpha")
    theta_poro = [g_inf_true, tau_small_s, 2.0]
    theta_ve = [g_inf_true, tau_small_s, 0.0]

    def _predict_design(theta: list[float], radii_um: tuple[float, ...], t_hold: float) -> list[float]:
        g_inf_v, tau_ref_v, alpha_v = theta
        grid = _time_grid(t_hold)
        out: list[float] = []
        for r_um in radii_um:
            scale = (r_um / 3.0) ** alpha_v
            tau_r = max(1e-6, tau_ref_v * scale)
            out.extend(nm.poroelastic_relaxation(grid, g_inf_v, tau_r))
        return out

    design_specs = (
        ("mod1b_single_probe_3um_40s_confounded", (3.0,), 40.0, "Confounded baseline: single probe + short 40 s hold"),
        ("mod1b_paired_3_15um_40s_truncated", (3.0, 15.0), 40.0, "Paired 3 & 15 um probes but truncated at 40 s hold"),
        ("mod1b_paired_3_15um_500s_discriminating", (3.0, 15.0), 500.0, "Optimal paired 3 & 15 um probes at 500 s hold"),
        ("mod1b_paired_3_15um_1000s_full_tail", (3.0, 15.0), 1000.0, "Full-tail paired 3 & 15 um probes at 1000 s hold"),
    )

    designs: list[dict[str, object]] = []
    for design_id, radii_um, t_hold, note in design_specs:
        y_poro = _predict_design(theta_poro, radii_um, t_hold)
        y_ve = _predict_design(theta_ve, radii_um, t_hold)
        sigmas = [sigma_norm_stress] * len(y_poro)
        jac = finite_diff_jacobian(
            lambda th, ru=radii_um, thold=t_hold: _predict_design(th, ru, thold),
            theta_poro,
            bounds=((0.01, 0.90), (0.1, 1000.0), (-0.5, 4.0)),
        )
        fim = compute_fim_from_jacobian(jac, sigmas)
        oed = evaluate_oed_criteria(fim, param_names)
        disc = gaussian_discrimination_power(y_poro, y_ve, sigmas, k_params_a=2, k_params_b=2)
        designs.append({
            "design_id": design_id,
            "domain": "mod_1b_niche_mechanics",
            "species_and_material_scope": "Inert hydrogel / synthetic murine-context constitutive discrimination (no wet-lab protocol)",
            "perturbation_summary": f"R_probe in {list(radii_um)} um, T_hold = {t_hold:.0f} s, t_ramp = {t_ramp_s:.1f} s",
            "observables_summary": f"Normalized relaxation sigma(t)/sigma(0) ({len(y_poro)} points, sigma={sigma_norm_stress})",
            "competing_models": "Poroelastic diffusive (tau ~ R^2, 25x shift) vs scale-invariant viscoelastic (tau ~ R^0, 1x shift)",
            "expected_timescale_ratio_poro_vs_ve": {"poroelastic": poro_ratio, "viscoelastic": ve_ratio},
            "oed_metrics": oed,
            "discrimination": disc,
            "recommended_discriminator": bool(len(radii_um) == 2 and t_hold >= 500.0),
            "note": note,
        })

    return {
        "domain_id": "mod_1b_niche_mechanics",
        "species_scope": "Synthetic inert-hydrogel / Mus musculus niche mechanics constitutive model (simulation_only)",
        "probe_radii_um": [3.0, 15.0],
        "reference_diffusivity_m2_s": d_eff_m2_s,
        "tau_poro_3um_s": tau_small_s,
        "tau_poro_15um_s": tau_large_s,
        "poroelastic_scaling_ratio": poro_ratio,
        "viscoelastic_scaling_ratio": ve_ratio,
        "hold_window_confound_audit": hold_confound,
        "designs": designs,
    }


def synthesize_mod2a_placental_transport_oed(
    ashley_analysis: Mapping[str, object],
) -> dict[str, object]:
    """Domain 2 (Mod 2A-placental): Ridge-breaking sampling + antipyrine + terminal 4-part mass balance."""
    cohort = ashley_analysis["cohort_summary"]
    ashley_max_resid = float(ashley_analysis["max_conservation_abs_residual_pmol_min_g"])
    naive_min = float(cohort["naive_overestimation_factor_min"])
    naive_max = float(cohort["naive_overestimation_factor_max"])
    naive_mean = float(cohort["naive_overestimation_factor_mean"])

    # Closed-circuit transfer + reversible tissue binding + irreversible metabolic loss (M1+loss)
    # Parameter vector: theta = [k_mf, r_vm_over_vf, k_mt, k_loss] with k_fm = r * k_mf, k_tm = 0.008 /min
    param_names = ("k_mf_per_min", "r_vm_over_vf", "k_mt_per_min", "k_loss_per_min")
    theta_true = [0.0060, 1.50, 0.0080, 0.0070]
    c_m0 = 1.0
    k_tm_fixed = 0.008
    sigma_conc = 0.015
    sigma_terminal = 0.015

    # Alternative tissue-only / naive-loss competing hypothesis on the (k_mt, k_loss) ridge (same total sink rate)
    theta_alt_ridge = [0.0060, 1.50, 0.0140, 0.0010]

    # Open-circuit antipyrine calibration anchor (2-stage wash-in)
    t_open = [0.0, 5.0, 10.0, 15.0, 20.0, 30.0, 45.0, 60.0, 90.0]
    antipyrine_washin = pt.solve_open_circuit_washin(t_open, ftr_inf=0.88, tau_min=11.0)
    drug_two_stage = pt.solve_open_circuit_two_stage(t_open, ftr_inf=0.62, tau_hyd=11.0, tau_tissue=18.0)
    open_disc = gaussian_discrimination_power(
        drug_two_stage,
        pt.solve_open_circuit_washin(t_open, ftr_inf=0.62, tau_min=11.0),
        [0.02] * len(t_open),
        k_params_a=2,
        k_params_b=1,
    )

    def _predict_closed(
        theta: list[float],
        times: list[float],
        *,
        include_fetal: bool,
        include_volume_meter: bool,
        include_terminal_tissue: bool,
        include_terminal_metabolite: bool,
    ) -> list[float]:
        k_mf, r_ratio, k_mt, k_loss = theta
        k_fm = r_ratio * k_mf
        cm, cf, xt = pt.solve_closed_m1_loss(times, c_m0, k_mf, k_fm, k_mt, k_tm_fixed, k_loss, c_f0=0.0)
        obs: list[float] = list(cm)
        if include_fetal:
            obs.extend(cf)
        if include_volume_meter:
            # Direct reservoir volume ratio measurement V_m / V_f (breaks r-ridge)
            obs.append(r_ratio)
        if include_terminal_tissue:
            obs.append(xt[-1])
        if include_terminal_metabolite:
            # Exact mass conservation closure: metabolized = C_m0 - (C_m(T) + C_f(T)/r + X_t(T))
            x_met = max(0.0, c_m0 - (cm[-1] + cf[-1] / r_ratio + xt[-1]))
            obs.append(x_met)
        return obs

    t_sparse = [0.0, 60.0, 120.0, 180.0]
    t_mid = [0.0, 30.0, 60.0, 120.0, 180.0]
    t_dense = [0.0, 5.0, 10.0, 20.0, 30.0, 45.0, 60.0, 90.0, 120.0, 180.0]

    design_specs = (
        (
            "mod2a_placental_maternal_only_sparse_4pt",
            t_sparse,
            False,
            False,
            False,
            False,
            "Maternal perfusate only (4 pts): structurally rank-deficient; naive maternal-loss bias 3.88x-32.51x",
        ),
        (
            "mod2a_placental_paired_mf_5pt_unmeasured_r",
            t_mid,
            True,
            False,
            False,
            False,
            "Paired C_m+C_f (5 pts) without V_m/V_f or terminal tissue: strong (V_m/V_f, k_loss, k_mt) ridge",
        ),
        (
            "mod2a_placental_dense_10pt_antipyrine_known_r",
            t_dense,
            True,
            True,
            False,
            False,
            "Dense 10-pt paired C_m+C_f + antipyrine hydraulic anchor + measured V_m/V_f (tissue vs loss still weakly coupled)",
        ),
        (
            "mod2a_placental_full_4part_mass_balance_terminal_assay",
            t_dense,
            True,
            True,
            True,
            True,
            "Dense 10-pt paired C_m+C_f + V_m/V_f + terminal tissue & metabolite 4-part mass balance: breaks all ridges",
        ),
    )

    designs: list[dict[str, object]] = []
    for did, times, inc_f, inc_r, inc_t, inc_m, note in design_specs:
        def _fn(
            th: list[float],
            ts: list[float] = times,
            if_: bool = inc_f,
            ir: bool = inc_r,
            it: bool = inc_t,
            im: bool = inc_m,
        ) -> list[float]:
            return _predict_closed(
                th, ts, include_fetal=if_, include_volume_meter=ir,
                include_terminal_tissue=it, include_terminal_metabolite=im,
            )

        y_true = _fn(theta_true)
        y_alt = _fn(theta_alt_ridge)
        n_conc = len(times) * (2 if inc_f else 1)
        sigmas = [sigma_conc] * n_conc
        if inc_r:
            sigmas.append(0.03)  # +/- 2% volumetric reservoir ratio uncertainty
        if inc_t:
            sigmas.append(sigma_terminal)
        if inc_m:
            sigmas.append(sigma_terminal)

        jac = finite_diff_jacobian(
            _fn,
            theta_true,
            bounds=((1e-4, 0.2), (0.2, 5.0), (1e-4, 0.2), (1e-4, 0.2)),
        )
        fim = compute_fim_from_jacobian(jac, sigmas)
        oed = evaluate_oed_criteria(fim, param_names)
        disc = gaussian_discrimination_power(y_true, y_alt, sigmas, k_params_a=4, k_params_b=4)
        designs.append({
            "design_id": did,
            "domain": "mod_2a_placental_transport",
            "species_and_material_scope": "Homo sapiens term ex-vivo cotyledon transport model (retrospective math only)",
            "perturbation_summary": f"Closed-circuit t={times} min; V_m/V_f metered={inc_r}; terminal tissue={inc_t}; metabolite={inc_m}",
            "observables_summary": f"{len(y_true)} observations (C_m{'+C_f' if inc_f else ''}{'+V_m/V_f' if inc_r else ''}{'+X_tissue' if inc_t else ''}{'+X_metab' if inc_m else ''})",
            "competing_models": "True metabolic loss + reversible tissue binding vs tissue-sequestration-dominated ridge twin",
            "oed_metrics": oed,
            "discrimination": disc,
            "recommended_discriminator": bool(inc_f and inc_r and inc_t and inc_m),
            "note": note,
        })

    return {
        "domain_id": "mod_2a_placental_transport",
        "species_scope": "Homo sapiens (term ex-vivo placental perfusion retrospective identifiability; zero cross-species pooling)",
        "ashley_2022_tracked_anchor": {
            "n_placentas": int(ashley_analysis["n_placentas"]),
            "max_conservation_abs_residual_pmol_min_g": ashley_max_resid,
            "naive_overestimation_factor_min": naive_min,
            "naive_overestimation_factor_max": naive_max,
            "naive_overestimation_factor_mean": naive_mean,
            "source_json_sha256": str(ashley_analysis["source_json_sha256"]),
        },
        "open_circuit_antipyrine_two_stage_discrimination": open_disc,
        "antipyrine_washin_terminal_ftr": float(antipyrine_washin[-1]),
        "designs": designs,
    }


def synthesize_mod2a_avascular_diffusion_oed(
    wave_g_summary: Mapping[str, object],
) -> dict[str, object]:
    """Domain 3 (Mod 2A-diffusion + Wave G): Isocapnic 3.42% vs fixed-5% CO2 + radial optodes."""
    p_bar_base_mbar = 1013.25 + 5.0
    p_bar_hyp_mbar = 1013.25 + 6.5 * rd.PSI_TO_MBAR
    p_h2o_mbar = rd.P_H2O_37C_MMHG / rd.MBAR_TO_MMHG
    f_co2_isocapnic = 0.05 * (p_bar_base_mbar - p_h2o_mbar) / (p_bar_hyp_mbar - p_h2o_mbar)

    kin_beta0 = rd.METABOLIC_DEMAND_PRESETS["nominal"]
    kin_beta05 = rd.kinetics_with_beta_buf(kin_beta0, 0.5)

    bath_base = rd.gas_phase_to_bath(f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=5.0, label="5mbar_21pct_5co2")
    bath_hyp_fixed5 = rd.gas_phase_to_bath(
        f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=6.5 * rd.PSI_TO_MBAR, label="6p5psi_21pct_fixed5co2"
    )
    bath_hyp_iso = rd.gas_phase_to_bath(
        f_o2=0.21, f_co2=f_co2_isocapnic, gauge_pressure_mbar=6.5 * rd.PSI_TO_MBAR, label="6p5psi_21pct_isocapnic_3p42co2"
    )
    bath_hyperoxia_95 = rd.gas_phase_to_bath(
        f_o2=0.95, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=44.0, label="5mbar_95pct_5co2_44mM"
    )
    bath_human_jauniaux = rd.direct_po2_bath(
        po2_mmHg=17.9, pco2_mmHg=38.0, c_glc_mM=5.5, c_lac_mM=1.0, label="human_jauniaux_17p9mmHg_5p5mM"
    )

    # Compute 1D sphere critical radii across key perturbations
    crit_base = rd.find_critical_radii_four_thresholds(bath=bath_base, kinetics_beta0=kin_beta0, n_cells=24)
    crit_fixed5 = rd.find_critical_radii_four_thresholds(bath=bath_hyp_fixed5, kinetics_beta0=kin_beta0, n_cells=24)
    crit_iso = rd.find_critical_radii_four_thresholds(bath=bath_hyp_iso, kinetics_beta0=kin_beta0, n_cells=24)
    crit_95 = rd.find_critical_radii_four_thresholds(bath=bath_hyperoxia_95, kinetics_beta0=kin_beta0, n_cells=24)
    crit_human = rd.find_critical_radii_four_thresholds(bath=bath_human_jauniaux, kinetics_beta0=kin_beta0, n_cells=24)

    # Extract exact Wave G 3D anchors from tracked study_3_1_3d_diffusion_summary.json
    regimes_by_id = {
        str(r["regime_id"]): r for r in wave_g_summary["study_3_1b_pressure_hyperoxia"]["regimes"]
    }
    wg_fixed5 = regimes_by_id["mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2"]["geometries"]["curved_c_embryo"]
    wg_iso = regimes_by_id["mouse_counterfactual_hyperbaric_21pct_6p5psi_scaled_co2"]["geometries"]["curved_c_embryo"]
    wg_80 = regimes_by_id["mouse_lokshtanov_preprint_80pct_33mM_5mbar"]["geometries"]["curved_c_embryo"]
    wg_95 = regimes_by_id["mouse_lokshtanov_preprint_95pct_44mM_5mbar"]["geometries"]["curved_c_embryo"]

    # Optode placement FIM for 3 kinetic/buffering parameters: [vmax_o2, v_gly_aerobic, beta_buf]
    # Across paired hyperbaric fixed-5% vs isocapnic 3.42% + 95% O2 at R = 450 um and Bi = 2 vs Dirichlet
    param_names = ("vmax_o2_mM_s", "v_gly_aerobic_mM_s", "beta_buf")
    theta_true = [kin_beta05.vmax_o2_mM_s, kin_beta05.v_gly_aerobic_mM_s, 0.5]
    theta_no_buf = [kin_beta0.vmax_o2_mM_s, kin_beta0.v_gly_aerobic_mM_s, 0.0]
    r_test_m = 450.0e-6
    n_cells = 24
    k_mass_bi2 = 2.0 * rd.DEFAULT_D_O2_M2_S / r_test_m  # Robin Biot=2 for O2

    def _sample_optodes(theta: list[float], mode: str) -> list[float]:
        vmax, vgly, bbuf = theta
        kin = rd.ReactionKinetics(
            vmax_o2_mM_s=vmax,
            km_o2_mM=kin_beta0.km_o2_mM,
            km_glc_ox_mM=kin_beta0.km_glc_ox_mM,
            v_gly_aerobic_mM_s=vgly,
            v_gly_pasteur_mM_s=kin_beta0.v_gly_pasteur_mM_s,
            kp_o2_mM=kin_beta0.kp_o2_mM,
            km_glc_gly_mM=kin_beta0.km_glc_gly_mM,
            rq_ox=kin_beta0.rq_ox,
            beta_buf=bbuf,
        )
        if mode == "bath_only_single_regime":
            sol = rd.solve_steady_state(r_outer_m=r_test_m, bath=bath_base, kinetics=kin, n_cells=n_cells)
            return [float(sol["c_o2_mM"][-1]), float(sol["ph"][-1])]
        if mode == "core_o2_only_r0_baseline":
            sol = rd.solve_steady_state(r_outer_m=r_test_m, bath=bath_base, kinetics=kin, n_cells=n_cells)
            return [float(sol["c_o2_mM"][0])]
        if mode == "paired_radial_o2_ph_r0_Rhalf_isocapnic_vs_fixed5_and_Bi2":
            vals: list[float] = []
            mid_idx = n_cells // 2
            for bath_cond, bc, km in (
                (bath_hyp_fixed5, "dirichlet", None),
                (bath_hyp_iso, "dirichlet", None),
                (bath_hyperoxia_95, "dirichlet", None),
                (bath_base, "robin", k_mass_bi2),
            ):
                sol = rd.solve_steady_state(
                    r_outer_m=r_test_m, bath=bath_cond, kinetics=kin, n_cells=n_cells, bc_type=bc, k_mass_m_s=km
                )
                vals.extend([
                    float(sol["c_o2_mM"][0]),
                    float(sol["c_o2_mM"][mid_idx]),
                    float(sol["ph"][0]),
                    float(sol["ph"][mid_idx]),
                ])
            return vals
        raise InputError(f"Unknown optode mode: {mode!r}")

    optode_specs = (
        (
            "mod2a_diff_bath_only_confounded",
            "bath_only_single_regime",
            [0.005, 0.015],
            "Bath-only telemetry (Dirichlet surface): zero sensitivity to internal Vmax_O2, glycolysis, or beta_buf",
        ),
        (
            "mod2a_diff_core_o2_only_r0",
            "core_o2_only_r0_baseline",
            [0.005],
            "Core O2 optode only (r=0, 21% O2 / 5% CO2): blind to acidotic-yet-normoxic crossover & beta_buf",
        ),
        (
            "mod2a_diff_paired_radial_o2_ph_isocapnic_vs_fixed5_Bi2",
            "paired_radial_o2_ph_r0_Rhalf_isocapnic_vs_fixed5_and_Bi2",
            [0.005, 0.005, 0.015, 0.015] * 4,
            "Paired radial (r=0, R/2) O2+pH optodes across fixed-5% vs isocapnic 3.42% CO2, 95% O2, and Bi=2",
        ),
    )

    designs: list[dict[str, object]] = []
    for did, mode, sigmas, note in optode_specs:
        y_true = _sample_optodes(theta_true, mode)
        y_alt = _sample_optodes(theta_no_buf, mode)
        jac = finite_diff_jacobian(
            lambda th, m=mode: _sample_optodes(th, m),
            theta_true,
            bounds=((0.002, 0.10), (0.002, 0.08), (0.0, 1.0)),
        )
        fim = compute_fim_from_jacobian(jac, sigmas)
        oed = evaluate_oed_criteria(fim, param_names)
        disc = gaussian_discrimination_power(y_true, y_alt, sigmas, k_params_a=3, k_params_b=2)
        designs.append({
            "design_id": did,
            "domain": "mod_2a_avascular_diffusion",
            "species_and_material_scope": "Mus musculus counterfactual hyperbaric/hyperoxic OED (strictly separated from Homo sapiens CS5-CS14)",
            "perturbation_summary": mode,
            "observables_summary": f"{len(y_true)} optode readings (O2 sigma=0.005 mM, pH sigma=0.015)",
            "competing_models": "Acidotic-yet-normoxic buffered lactate-CO2 coupling (beta_buf=0.5) vs unbuffered (beta_buf=0.0)",
            "oed_metrics": oed,
            "discrimination": disc,
            "recommended_discriminator": bool(mode == "paired_radial_o2_ph_r0_Rhalf_isocapnic_vs_fixed5_and_Bi2"),
            "note": note,
        })

    return {
        "domain_id": "mod_2a_avascular_diffusion",
        "species_scope": "Strictly species-separated Mus musculus (E9.5-E11 & counterfactual) vs Homo sapiens (CS5-CS14 / Jauniaux 2000)",
        "isocapnic_co2_fraction_pct": float(f_co2_isocapnic * 100.0),
        "bath_ph_comparison": {
            "baseline_5mbar_5pct_co2": float(bath_base.ph_bath),
            "hyperbaric_6p5psi_fixed_5pct_co2": float(bath_hyp_fixed5.ph_bath),
            "hyperbaric_6p5psi_isocapnic_3p42pct_co2": float(bath_hyp_iso.ph_bath),
            "isocapnic_ph_rescue_delta": float(bath_hyp_iso.ph_bath - bath_hyp_fixed5.ph_bath),
        },
        "critical_radii_1d_sphere_um": {
            "mouse_baseline_21pct_5mbar": {k: (None if v is None else float(v * 1e6)) for k, v in crit_base.items()},
            "mouse_hyperbaric_fixed5co2": {k: (None if v is None else float(v * 1e6)) for k, v in crit_fixed5.items()},
            "mouse_hyperbaric_isocapnic_3p42co2": {k: (None if v is None else float(v * 1e6)) for k, v in crit_iso.items()},
            "mouse_hyperoxia_95pct_44mM": {k: (None if v is None else float(v * 1e6)) for k, v in crit_95.items()},
            "human_jauniaux_17p9mmHg_5p5mM": {k: (None if v is None else float(v * 1e6)) for k, v in crit_human.items()},
        },
        "wave_g_3d_curved_c_b600um_anchor": {
            "hyperbaric_fixed5co2_acidotic_yet_normoxic_frac": float(
                wg_fixed5["fixed_radius_volumes"]["b_600um"]["acidotic_yet_normoxic_volume_fraction_beta05"]
            ),
            "hyperbaric_isocapnic_3p42co2_acidotic_yet_normoxic_frac": float(
                wg_iso["fixed_radius_volumes"]["b_600um"]["acidotic_yet_normoxic_volume_fraction_beta05"]
            ),
            "lokshtanov_80pct_acidotic_yet_normoxic_frac": float(
                wg_80["fixed_radius_volumes"]["b_600um"]["acidotic_yet_normoxic_volume_fraction_beta05"]
            ),
            "lokshtanov_95pct_acidotic_yet_normoxic_frac": float(
                wg_95["fixed_radius_volumes"]["b_600um"]["acidotic_yet_normoxic_volume_fraction_beta05"]
            ),
        },
        "designs": designs,
    }


def synthesize_mod2b_metabolic_partitioning_oed() -> dict[str, object]:
    """Domain 4 (Mod 2B): Exact J_MID^T J_MID panel selection (rank 5 vs 3/4) + positional cuts."""
    pyr_mid = (0.72, 0.06, 0.05, 0.17)
    truth_ratios = mp.TcaFluxRatios(
        alpha_pdh=0.68, phi_pc=0.16, phi_unlab_oaa=0.12, phi_gln=0.22, phi_post_akg=0.15
    )
    sigma_mid = 0.01

    # T3 confounded pair: (1 - phi_gln) * (1 - phi_post_akg) = 0.63 identical
    r_conf_a = mp.TcaFluxRatios(alpha_pdh=0.68, phi_pc=0.14, phi_unlab_oaa=0.12, phi_gln=0.10, phi_post_akg=0.30)
    r_conf_b = mp.TcaFluxRatios(alpha_pdh=0.68, phi_pc=0.14, phi_unlab_oaa=0.12, phi_gln=0.37, phi_post_akg=0.00)
    sol_conf_a = mp.solve_tca_steady_state(pyr_mid, r_conf_a)
    sol_conf_b = mp.solve_tca_steady_state(pyr_mid, r_conf_b)

    panel_specs = (
        ("mod2b_panel_cit_mal_rank3", ("citrate", "malate"), "Rank-3 deficient: misses glutamate & succinate"),
        (
            "mod2b_panel_cit_suc_mal_no_glu_rank4",
            ("citrate", "succinate", "malate"),
            "Rank-4 deficient: blinds pre- vs post-AKGDH (phi_gln vs phi_post_akg)",
        ),
        (
            "mod2b_panel_cit_glu_mal",
            ("citrate", "glutamate", "malate"),
            "3-metabolite Cit+Glu+Mal (omitting succinate): separates T3 glutamate pair yet remains rank-4/5 deficient",
        ),
        (
            "mod2b_panel_full_cit_glu_suc_mal_rank5",
            ("citrate", "glutamate", "succinate", "malate"),
            "Optimal full 4-metabolite panel: exact rank 5, cond = 47.93, full CRLB closure",
        ),
    )

    theta_2b = [
        truth_ratios.alpha_pdh,
        truth_ratios.phi_pc,
        truth_ratios.phi_unlab_oaa,
        truth_ratios.phi_gln,
        truth_ratios.phi_post_akg,
    ]
    bounds_2b = (
        (1e-4, 0.999),
        (1e-4, 0.999),
        (1e-4, 0.999),
        (1e-4, 0.999),
        (1e-4, 0.999),
    )

    designs: list[dict[str, object]] = []
    for did, mets, note in panel_specs:
        spec = mp.compute_tca_jacobian_and_spectrum(pyr_mid, truth_ratios, mets)

        def _mid_vec(th: list[float], panel: tuple[str, ...] = mets) -> list[float]:
            rat = mp.TcaFluxRatios(
                alpha_pdh=th[0],
                phi_pc=th[1],
                phi_unlab_oaa=th[2],
                phi_gln=th[3],
                phi_post_akg=th[4],
            )
            sol = mp.solve_tca_steady_state(pyr_mid, rat)
            return [float(v) for m in panel for v in sol["mids"][m]]

        jac = finite_diff_jacobian(_mid_vec, theta_2b, eps_rel=1e-9, eps_abs=1e-5, bounds=bounds_2b)
        fim = compute_fim_from_jacobian(jac, [sigma_mid] * len(jac))
        oed = evaluate_oed_criteria(fim, mp.TCA_PARAM_NAMES, rtol=1e-10)
        # Cross-verify FIM spectrum against metabolic_partitioning's own J^T J eigenvalues
        inv_var = 1.0 / (sigma_mid * sigma_mid)
        max_eig_mismatch = max(
            abs(ev_fim - float(ev_ref) * inv_var)
            for ev_fim, ev_ref in zip(oed["eigenvalues"], spec["jtj_eigenvalues"])
        )

        y_a = [v for m in mets for v in sol_conf_a["mids"][m]]
        y_b = [v for m in mets for v in sol_conf_b["mids"][m]]
        disc = gaussian_discrimination_power(y_a, y_b, [sigma_mid] * len(y_a), k_params_a=5, k_params_b=5)

        designs.append({
            "design_id": did,
            "domain": "mod_2b_metabolic_partitioning",
            "species_and_material_scope": "Mus musculus E8.5-E12.5 13C TCA flux-ratio identifiability (math only)",
            "perturbation_summary": f"Observed MID panel = {'+'.join(mets)} (sigma_MID={sigma_mid})",
            "observables_summary": f"{len(y_a)} MID bins across {len(mets)} TCA metabolites",
            "competing_models": "T3 confounded pair: (phi_gln=0.10, phi_post_akg=0.30) vs (0.37, 0.00) with (1-phi_gln)(1-phi_post_akg)=0.63",
            "jtj_condition_number": spec["condition_number_jtj"],
            "jtj_spectrum_max_abs_diff": float(max_eig_mismatch),
            "oed_metrics": oed,
            "discrimination": disc,
            "recommended_discriminator": bool(mets == ("citrate", "glutamate", "succinate", "malate")),
            "note": note,
        })

    # MS1 positional-skew spread across EXTREME_POSITIONAL_CORNERS vs MS-MS / [1,2-13C2]Glc disambiguation
    corner_cit_m2: list[float] = []
    for _cname, weights in mp.EXTREME_POSITIONAL_CORNERS:
        s_c = mp.solve_tca_steady_state(pyr_mid, truth_ratios, positional_weights=weights)
        corner_cit_m2.append(float(s_c["mids"]["citrate"][2]))
    ms1_cit_m2_band = max(corner_cit_m2) - min(corner_cit_m2)

    return {
        "domain_id": "mod_2b_metabolic_partitioning",
        "species_scope": "Mus musculus E8.5-E12.5 steady-state 13C TCA network (simulation_only)",
        "pyruvate_mid_reference": list(pyr_mid),
        "sigma_mid": sigma_mid,
        "ms1_positional_skew_citrate_m2_band": float(ms1_cit_m2_band),
        "positional_resolution_target": "MS-MS fragment cleavage or dual [1,2-13C2]Glc tracer collapses positional-skew band to 0.0",
        "designs": designs,
    }


def synthesize_mod3a_mock_loop_hydraulics_oed() -> dict[str, object]:
    """Domain 5 (Mod 3A): Strictly non-biological mock-loop (Q, Q_g/Q_b, dP, V_draw < 5% prime) OED."""
    mcl_profile = ap.BloodGasProfile(
        profile_id="mcl_water_37c_hb0",
        species="Non-biological mock-loop water/glycerol analog (Hb=0, zero biological fluid)",
        hemoglobin_g_per_dL=0.0,
        hematocrit_pct=0.0,
        p50_ref_mmHg=20.0,
        hill_n=2.7,
        ph_ref=7.40,
        bohr_dlog10_p50_dph=-0.48,
        buffer_beta_mM_per_pH=25.0,
        haldane_span_mL_per_dL=0.0,
        viscosity_Pa_s=0.0035,  # ~38 wt% aqueous glycerol blood-viscosity analog at 37 C
    )
    oxy_geom = ap.OxygenatorGeometry(
        name="mcl_benchmark_pmp_oxygenator",
        membrane_kind="hollow_fiber_pmp",
        exchange_area_m2=0.08,
        priming_volume_mL=12.0,
        hydraulic_diameter_m=500e-6,
        blood_path_length_m=0.04,
        membrane_thickness_m=50e-6,
        membrane_permeability_o2_barrer=150.0,
        membrane_permeability_co2_barrer=600.0,
        minor_loss_k=1.8,
    )
    cannula_seg = ap.ConduitSegment(
        name="periviable_mock_cannula_1mm",
        inner_diameter_m=1.0e-3,
        length_m=35.0e-3,
        parallel_count=1,
        minor_loss_k=1.8,
    )

    # 5A. Wilson-plot gas-transfer separation: (r_blood_scale, r_mem_scale)
    # 1/k_overall(Q) = r_blood_scale / k_blood(Q) + r_mem_scale / k_mem
    # Single flow Q=66.6 is rank 1; multi-flow sweep into developing Graetz regime (Gz > 12 -> Sh ~ Gz^(1/3)) -> rank 2!
    def _predict_oxy_outlet_po2(theta: list[float], q_list: Sequence[float], sweep_ratios: Sequence[float]) -> list[float]:
        r_b_scale, r_m_scale = theta
        out: list[float] = []
        for q_b in q_list:
            mt = ap.compute_membrane_mass_transfer(oxy_geom, q_b, mcl_profile)
            k_b = float(mt["k_blood_o2_mL_m2_s_mmHg"])
            k_m = float(mt["k_mem_o2_mL_m2_s_mmHg"])
            k_ov = 1.0 / (r_b_scale / k_b + r_m_scale / k_m)
            for sr in sweep_ratios:
                sol = ap.solve_oxygenator_axial_ode(
                    oxy_geom,
                    mcl_profile,
                    blood_flow_mL_min=q_b,
                    sweep_flow_mL_min=q_b * sr,
                    inlet_po2_mmHg=25.0,
                    inlet_pco2_mmHg=45.0,
                    sweep_f_o2=1.0,
                    sweep_f_co2=0.0,
                    n_steps=32,
                    k_override_o2_mL_m2_s_mmHg=k_ov,
                )
                out.append(float(sol["outlet_po2_mmHg"]))
        return out

    q_single = (66.6,)
    q_wilson_sweep = (40.0, 80.0, 120.0, 180.0, 260.0)
    q_hyd_sweep = (20.0, 40.0, 66.6, 100.0, 140.0)
    sr_single = (2.0,)
    sr_sweep = (0.5, 1.0, 2.0, 4.0)
    theta_mt_true = [1.0, 1.0]
    # Exact single-flow collinear ridge twin at Q = 66.6 mL/min:
    # preserves 1/k_ov(66.6) = r_b / k_blood(66.6) + r_m / k_mem identically
    mt_66p6 = ap.compute_membrane_mass_transfer(oxy_geom, q_single[0], mcl_profile)
    k_b_66p6 = float(mt_66p6["k_blood_o2_mL_m2_s_mmHg"])
    k_m_66p6 = float(mt_66p6["k_mem_o2_mL_m2_s_mmHg"])
    r_b_alt = 0.2
    r_m_alt = 1.0 + (1.0 - r_b_alt) * (k_m_66p6 / k_b_66p6)
    theta_mt_collinear_twin = [r_b_alt, r_m_alt]
    sigma_po2 = 1.5

    # 5B. Hydraulic viscous (mu_scale) vs quadratic minor-loss (k_minor_scale) separation via segment_hydraulics
    def _predict_dp(theta: list[float], q_list: Sequence[float]) -> list[float]:
        mu_scale, k_scale = theta
        seg = ap.ConduitSegment(
            name=cannula_seg.name,
            inner_diameter_m=cannula_seg.inner_diameter_m,
            length_m=cannula_seg.length_m,
            parallel_count=cannula_seg.parallel_count,
            minor_loss_k=cannula_seg.minor_loss_k * k_scale,
        )
        return [
            float(ap.segment_hydraulics(seg, q, viscosity_Pa_s=0.0035 * mu_scale)["dp_total_mmHg"])
            for q in q_list
        ]

    sigma_dp = 0.20

    # 5C. 3-law hemolysis discrimination & ASTM F1841 V_draw < 5% prime bound
    exposures_low_high = ((25.0, 0.20), (110.0, 0.60))
    hi_by_law = {
        law_id: ap.cumulative_hemolysis_index(exposures_low_high, law)
        for law_id, law in ap.HEMOLYSIS_LAWS.items()
    }
    law_ratio_giersiepen_vs_zhang = hi_by_law["giersiepen_1990"] / hi_by_law["zhang_2011"]
    prime_vol_mL = float(oxy_geom.priming_volume_mL)
    compliant_draw_mL = 0.45  # 3.75% < 5.0% prime
    excessive_draw_mL = 2.40  # 20.0% >= 5.0% prime
    nih_compliant = ap.compute_astm_nih(
        delta_pfhb_mg_dL=15.0,
        circuit_volume_mL=prime_vol_mL,
        hematocrit_pct=38.6,
        blood_flow_mL_min=66.6,
        duration_min=240.0,
        unreplaced_draw_total_mL=compliant_draw_mL,
    )
    nih_excessive = ap.compute_astm_nih(
        delta_pfhb_mg_dL=15.0,
        circuit_volume_mL=prime_vol_mL,
        hematocrit_pct=38.6,
        blood_flow_mL_min=66.6,
        duration_min=240.0,
        unreplaced_draw_total_mL=excessive_draw_mL,
    )

    designs: list[dict[str, object]] = []

    # Design 1: Single-flow gas transfer (rank 1 confounded: exact 0.0 Delta NLL against Q=66.6 ridge twin)
    y_mt_s = _predict_oxy_outlet_po2(theta_mt_true, q_single, sr_single)
    y_mt_s_alt = _predict_oxy_outlet_po2(theta_mt_collinear_twin, q_single, sr_single)
    j_mt_s = finite_diff_jacobian(
        lambda th: _predict_oxy_outlet_po2(th, q_single, sr_single),
        theta_mt_true,
        bounds=((0.05, 5.0), (0.05, 5.0)),
    )
    oed_mt_s = evaluate_oed_criteria(compute_fim_from_jacobian(j_mt_s, [sigma_po2] * len(y_mt_s)), ("r_blood_scale", "r_mem_scale"))
    disc_mt_s = gaussian_discrimination_power(y_mt_s, y_mt_s_alt, [sigma_po2] * len(y_mt_s), k_params_a=2, k_params_b=2)
    designs.append({
        "design_id": "mod3a_mcl_single_flow_gas_transfer_confounded",
        "domain": "mod_3a_ap_oxygenator_hydraulics",
        "species_and_material_scope": mcl_profile.species,
        "perturbation_summary": "Q_b=66.6 mL/min, Q_g/Q_b=2.0 (single flow point, Hb=0)",
        "observables_summary": "1 outlet pO2 reading (sigma=1.5 mmHg)",
        "competing_models": f"Baseline (r_b=1.0, r_m=1.0) vs exact Q=66.6 collinear ridge twin (r_b={r_b_alt:.1f}, r_m={r_m_alt:.4f})",
        "v_draw_mL": 0.20,
        "v_prime_mL": prime_vol_mL,
        "v_draw_fraction_of_prime": 0.20 / prime_vol_mL,
        "astm_draw_bound_satisfied": True,
        "oed_metrics": oed_mt_s,
        "discrimination": disc_mt_s,
        "recommended_discriminator": False,
        "note": "Single flow point yields rank-1 FIM and exact 0.0 Delta NLL against its collinear (k_blood, k_mem) ridge twin",
    })

    # Design 2: Multi-flow Wilson-plot gas transfer (rank 2: breaks the exact Q=66.6 ridge twin!)
    y_mt_w = _predict_oxy_outlet_po2(theta_mt_true, q_wilson_sweep, sr_sweep)
    y_mt_w_alt = _predict_oxy_outlet_po2(theta_mt_collinear_twin, q_wilson_sweep, sr_sweep)
    j_mt_w = finite_diff_jacobian(
        lambda th: _predict_oxy_outlet_po2(th, q_wilson_sweep, sr_sweep),
        theta_mt_true,
        bounds=((0.05, 5.0), (0.05, 5.0)),
    )
    oed_mt_w = evaluate_oed_criteria(compute_fim_from_jacobian(j_mt_w, [sigma_po2] * len(y_mt_w)), ("r_blood_scale", "r_mem_scale"))
    disc_mt_w = gaussian_discrimination_power(y_mt_w, y_mt_w_alt, [sigma_po2] * len(y_mt_w), k_params_a=2, k_params_b=2)
    designs.append({
        "design_id": "mod3a_mcl_multiflow_wilson_gas_transfer_sweep",
        "domain": "mod_3a_ap_oxygenator_hydraulics",
        "species_and_material_scope": mcl_profile.species,
        "perturbation_summary": f"Non-biological Hb=0 Graetz-entry sweep Q_b in {list(q_wilson_sweep)} mL/min x Q_g/Q_b in {list(sr_sweep)} (V_draw=0.45 mL < 5% prime)",
        "observables_summary": f"{len(y_mt_w)} steady-state outlet pO2 readings (sigma={sigma_po2} mmHg)",
        "competing_models": "Blood-film Graetz scaling (k_blood ~ Q^(1/3) for Gz > 12) vs flow-independent membrane resistance (k_mem)",
        "v_draw_mL": compliant_draw_mL,
        "v_prime_mL": prime_vol_mL,
        "v_draw_fraction_of_prime": compliant_draw_mL / prime_vol_mL,
        "astm_draw_bound_satisfied": bool(compliant_draw_mL / prime_vol_mL < ASTM_MAX_DRAW_FRACTION),
        "oed_metrics": oed_mt_w,
        "discrimination": disc_mt_w,
        "recommended_discriminator": True,
        "note": "Multi-flow Graetz-entry Wilson sweep achieves full rank 2 separating k_blood from k_mem with V_draw = 3.75% < 5% prime",
    })

    # Design 3: Single-flow vs multi-flow hydraulic dP sweep separating viscous R*Q from quadratic K_minor*Q^2
    j_hyd_s = finite_diff_jacobian(
        lambda th: _predict_dp(th, q_single), [1.0, 1.0], bounds=((0.2, 3.0), (0.0, 6.0))
    )
    oed_hyd_s = evaluate_oed_criteria(compute_fim_from_jacobian(j_hyd_s, [sigma_dp]), ("mu_viscous_scale", "k_minor_quad_scale"))
    y_hyd_w = _predict_dp([1.0, 1.0], q_hyd_sweep)
    y_hyd_w_visc_only = _predict_dp([1.0, 0.0], q_hyd_sweep)
    j_hyd_w = finite_diff_jacobian(
        lambda th: _predict_dp(th, q_hyd_sweep), [1.0, 1.0], bounds=((0.2, 3.0), (0.0, 6.0))
    )
    oed_hyd_w = evaluate_oed_criteria(
        compute_fim_from_jacobian(j_hyd_w, [sigma_dp] * len(y_hyd_w)), ("mu_viscous_scale", "k_minor_quad_scale")
    )
    disc_hyd_w = gaussian_discrimination_power(y_hyd_w, y_hyd_w_visc_only, [sigma_dp] * len(y_hyd_w), k_params_a=2, k_params_b=1)
    designs.append({
        "design_id": "mod3a_mcl_multiflow_viscous_vs_minor_loss_sweep",
        "domain": "mod_3a_ap_oxygenator_hydraulics",
        "species_and_material_scope": mcl_profile.species,
        "perturbation_summary": f"Non-biological glycerol-analog Q_b in {list(q_hyd_sweep)} mL/min (zero fluid draw, inline dP)",
        "observables_summary": f"{len(y_hyd_w)} differential pressure dP readings (sigma={sigma_dp} mmHg)",
        "competing_models": "Poiseuille viscous (R*Q) + quadratic minor loss (K_minor*Q^2) vs pure Poiseuille (K_minor=0)",
        "v_draw_mL": 0.0,
        "v_prime_mL": prime_vol_mL,
        "v_draw_fraction_of_prime": 0.0,
        "astm_draw_bound_satisfied": True,
        "single_flow_effective_rank": int(oed_hyd_s["effective_rank"]),
        "oed_metrics": oed_hyd_w,
        "discrimination": disc_hyd_w,
        "recommended_discriminator": True,
        "note": "Multi-flow dP sweep breaks single-flow viscous/minor-loss collinearity (rank 1 -> rank 2)",
    })

    return {
        "domain_id": "mod_3a_ap_oxygenator_hydraulics",
        "species_scope": "Strictly non-biological water/glycerol mock circulation loop (Hb=0) + mathematical hemolysis sensitivity envelopes",
        "astm_max_draw_fraction": ASTM_MAX_DRAW_FRACTION,
        "hemolysis_three_law_discrimination": {
            "exposure_schedule_Pa_s": [list(x) for x in exposures_low_high],
            "hi_by_law": {k: float(v) for k, v in hi_by_law.items()},
            "giersiepen_over_zhang_ratio": float(law_ratio_giersiepen_vs_zhang),
            "astm_nih_draw_4pct_prime": nih_compliant,
            "astm_nih_draw_20pct_prime": nih_excessive,
            "draw_bias_pct_at_4pct_prime": float(nih_compliant["prime_depletion_pct"]),
            "draw_bias_pct_at_20pct_prime": float(nih_excessive["prime_depletion_pct"]),
        },
        "designs": designs,
    }


def _simulate_ar1_persistence_comparison(
    *,
    rhos: Sequence[float] = (0.0, 0.5, 0.8, 0.9),
    threshold_sigma: float = 2.0,
    attack_bias_sigma: float = 6.0,
    n_steps: int = 12,
    onset_step: int = 4,
    n_replicates: int = 400,
    seed: int = 20270102,
) -> list[dict[str, object]]:
    """Fast pure-stdlib AR(1) k=2 vs k=3 persistence comparator matching Wave F Study 3.4B trends."""
    rng = random.Random(seed)
    rows: list[dict[str, object]] = []
    for rho in rhos:
        scale = math.sqrt(max(0.0, 1.0 - rho * rho))
        k2_fa = 0
        k3_fa = 0
        k2_det = 0
        k3_det = 0
        for _ in range(n_replicates):
            # Null AR(1) trajectory
            z = rng.gauss(0.0, 1.0)
            c2 = c3 = 0
            t2 = t3 = False
            for _step in range(n_steps):
                if abs(z) >= threshold_sigma:
                    c2 += 1
                    c3 += 1
                else:
                    c2 = c3 = 0
                if c2 >= 2:
                    t2 = True
                if c3 >= 3:
                    t3 = True
                z = rho * z + scale * rng.gauss(0.0, 1.0)
            if t2:
                k2_fa += 1
            if t3:
                k3_fa += 1

            # Post-onset stealth flow-bias attack trajectory
            z = rng.gauss(0.0, 1.0)
            c2 = c3 = 0
            det2 = det3 = False
            for step in range(n_steps):
                val = z + (attack_bias_sigma if step >= onset_step else 0.0)
                if abs(val) >= threshold_sigma:
                    c2 += 1
                    c3 += 1
                else:
                    c2 = c3 = 0
                if step >= onset_step and c2 >= 2:
                    det2 = True
                if step >= onset_step and c3 >= 3:
                    det3 = True
                z = rho * z + scale * rng.gauss(0.0, 1.0)
            if det2:
                k2_det += 1
            if det3:
                k3_det += 1

        rows.append({
            "rho": float(rho),
            "threshold_sigma": float(threshold_sigma),
            "n_replicates": int(n_replicates),
            "k2_null_false_alarm_rate": float(k2_fa / n_replicates),
            "k3_null_false_alarm_rate": float(k3_fa / n_replicates),
            "k2_attack_detection_rate": float(k2_det / n_replicates),
            "k3_attack_detection_rate": float(k3_det / n_replicates),
            "k3_strictly_reduces_false_alarms": bool(k3_fa < k2_fa),
        })
    return rows


def synthesize_mod3b_3c_estimation_control_oed(
    t38_cfg: Mapping[str, object],
    t39_cfg: Mapping[str, object],
    wave_f_nuts_summary: Mapping[str, object],
    wave_f_pareto_summary: Mapping[str, object],
) -> dict[str, object]:
    """Domain 6 (Mod 3B/3C + Wave F): Greedy sensor addition, T39 Phase-1 knots, AR(1) k=3."""
    # 6A. Greedy D-optimal sensor addition from bulk_only (8 ch, rank 2) -> full_combined (12 ch, rank 4)
    sens = cse.compute_ovine_sensitivity_trajectories(dict(t38_cfg))
    sensor_curve = greedy_d_optimal_sensor_addition(sens)

    # Exact Wave F Study 3.2 ridge-twin and Cell 6 drift anchors
    kc = wave_f_nuts_summary["key_comparisons"]
    ridge_twins = kc["bulk_only_ridge_twins"]
    bulk_ll_diff = float(ridge_twins["abs_bulk_only_log_likelihood_diff"])
    full_ll_diff = float(ridge_twins["abs_full_combined_log_likelihood_diff"])
    flow_drift_shift = float(kc["flow_drift_delta_r_u_shift_mmHg_s_per_mL"])
    flow_drift_in_90ci = bool(kc["flow_drift_delta_r_u_true_in_90pct_ci"])
    t39_full_contraction = float(kc["t39_full_window_overshoot_contraction"])
    t39_post_contraction = float(kc["t39_post_settle_only_overshoot_contraction"])

    # 6B. T39 Phase-1 knot placement vs post-settle washout using read-only T39 dynamics
    t39_base, _t39_exp = adapter.validate_t39_handoff_config(dict(t39_cfg))
    t39_grid = cl.t39_continuous_knot_grid(dict(t39_cfg))
    t39_staged_sched = cl.t39_resistance_schedule("staged_change", dict(t39_cfg))
    t39_over_sched = cl.t39_resistance_schedule("overshoot_settle", dict(t39_cfg))

    def _rollout_t39_obs(sched: Callable[[float], float]) -> list[list[float]]:
        state = list(adapter.t37_initial_state(t39_base)[:6])
        lat = (0.0, 1.0, 1.0 / 3.0, 0.0)
        out: list[list[float]] = []
        for idx, t_now in enumerate(t39_grid):
            r_now = sched(t_now)
            obs = adapter.ovine_actuated_observe(
                state, lat, t39_base, cse.ALL_OVINE_OBS_CHANNELS, r_u_override_mmHg_s_per_mL=r_now
            )
            out.append(list(obs))
            if idx + 1 < len(t39_grid):
                dt = t39_grid[idx + 1] - t_now
                r_mid = sched(0.5 * (t_now + t39_grid[idx + 1]))
                state, _ = adapter.ovine_actuated_step(
                    state, lat, dt, t39_base, r_u_override_mmHg_s_per_mL=r_mid, substeps=2
                )
        return out

    obs_staged = _rollout_t39_obs(t39_staged_sched)
    obs_over = _rollout_t39_obs(t39_over_sched)
    sigmas_12 = [cse.OVINE_OBS_SIGMAS[ch] for ch in cse.ALL_OVINE_OBS_CHANNELS]

    phase1_idx = [i for i, t in enumerate(t39_grid) if 0.0 < t <= 30.0]
    post_settle_idx = [i for i, t in enumerate(t39_grid) if t >= 35.0]
    y_st_p1 = [obs_staged[i][c] for i in phase1_idx for c in range(len(sigmas_12))]
    y_ov_p1 = [obs_over[i][c] for i in phase1_idx for c in range(len(sigmas_12))]
    y_st_post = [obs_staged[i][c] for i in post_settle_idx for c in range(len(sigmas_12))]
    y_ov_post = [obs_over[i][c] for i in post_settle_idx for c in range(len(sigmas_12))]

    t39_phase1_disc = gaussian_discrimination_power(
        y_st_p1, y_ov_p1, sigmas_12 * len(phase1_idx), k_params_a=4, k_params_b=4
    )
    t39_post_settle_disc = gaussian_discrimination_power(
        y_st_post, y_ov_post, sigmas_12 * len(post_settle_idx), k_params_a=4, k_params_b=4
    )

    # 6C. AR(1) persistence cadence (local fast verification + Wave F 10,000-rep anchor)
    local_ar1 = _simulate_ar1_persistence_comparison()
    wf_ar1 = wave_f_pareto_summary["study_3_4b_module_3c_adversarial_sweep"]["ar1_persistence_sweep_10k"]
    wf_ar1_summary = {
        "n_replicates": int(wf_ar1["n_replicates"]),
        "calibrated_1p8_sigma_rho090_k2_fa": float(
            wf_ar1["threshold_regimes"]["calibrated_1p8_sigma"]["by_rho"]["rho_0.90"]["k_2"]["null_false_alarm_rate"]
        ),
        "calibrated_1p8_sigma_rho090_k3_fa": float(
            wf_ar1["threshold_regimes"]["calibrated_1p8_sigma"]["by_rho"]["rho_0.90"]["k_3"]["null_false_alarm_rate"]
        ),
        "replay_3p0_sigma_rho090_k3_fa": float(
            wf_ar1["threshold_regimes"]["replay_default_3p0_sigma"]["by_rho"]["rho_0.90"]["k_3"]["null_false_alarm_rate"]
        ),
        "replay_3p0_sigma_rho090_k3_det": float(
            wf_ar1["threshold_regimes"]["replay_default_3p0_sigma"]["by_rho"]["rho_0.90"]["k_3"]["attack_post_onset_detection_rate"]
        ),
    }

    # Build canonical domain designs
    bulk_step = sensor_curve[0]
    full_step = sensor_curve[-1]
    bulk_fim = _build_ovine_channel_subset_fim(sens, bulk_step["active_channels"])
    full_fim = _build_ovine_channel_subset_fim(sens, full_step["active_channels"])
    bulk_oed = evaluate_oed_criteria(bulk_fim, cse.LATENT_PARAM_NAMES)
    full_oed = evaluate_oed_criteria(full_fim, cse.LATENT_PARAM_NAMES)

    designs = [
        {
            "design_id": "mod3b_bulk_only_8ch_rank2_confounded",
            "domain": "mod_3b_3c_estimation_and_control",
            "species_and_material_scope": "Synthetic Ovis aries T38/T39 dimensional observability fixture",
            "perturbation_summary": "bulk_only 8 channels (no pre-remixing, no regional DO2)",
            "observables_summary": "8 bulk boundary channels across 8 active timepoints",
            "competing_models": "Wave F ridge twins A vs B (Delta LL_bulk=0.72 vs Delta LL_full=5225.06)",
            "oed_metrics": bulk_oed,
            "discrimination": {
                "n_observations": 64,
                "max_abs_z": math.sqrt(2.0 * bulk_ll_diff),
                "delta_chi2": 2.0 * bulk_ll_diff,
                "delta_nll": bulk_ll_diff,
                "kl_divergence_nats": bulk_ll_diff,
                "delta_bic": 2.0 * bulk_ll_diff,
                "exceeds_chi2_95_1df": bool(2.0 * bulk_ll_diff > CHI2_95_1DF),
                "exceeds_delta_nll_3p84": bool(bulk_ll_diff > CHI2_95_1DF),
                "strong_bic_evidence": bool(2.0 * bulk_ll_diff >= STRONG_BIC_THRESHOLD),
            },
            "recommended_discriminator": False,
            "note": "Rank-2 deficient: cannot separate shunt vs fouling or cerebral vs visceral redistribution",
        },
        {
            "design_id": "mod3b_full_combined_12ch_greedy_d_optimal",
            "domain": "mod_3b_3c_estimation_and_control",
            "species_and_material_scope": "Synthetic Ovis aries T38/T39 dimensional observability fixture",
            "perturbation_summary": "Greedy D-optimal addition to full_combined (12 channels: bulk + regional DO2 + pre-remixing)",
            "observables_summary": "12 channels across 8 active timepoints (cond = 1292.15)",
            "competing_models": "Wave F ridge twins A vs B separated at Delta LL_full = 5225.06",
            "oed_metrics": full_oed,
            "discrimination": {
                "n_observations": 96,
                "max_abs_z": math.sqrt(2.0 * full_ll_diff),
                "delta_chi2": 2.0 * full_ll_diff,
                "delta_nll": full_ll_diff,
                "kl_divergence_nats": full_ll_diff,
                "delta_bic": 2.0 * full_ll_diff,
                "exceeds_chi2_95_1df": True,
                "exceeds_delta_nll_3p84": True,
                "strong_bic_evidence": True,
            },
            "recommended_discriminator": True,
            "note": "Full rank 4 collapses ridge twins and bounds all 4 latent CRLBs",
        },
        {
            "design_id": "mod3c_t39_phase1_knots_vs_post_settle_washout",
            "domain": "mod_3b_3c_estimation_and_control",
            "species_and_material_scope": "Synthetic Ovis aries T39 handoff transient fixture",
            "perturbation_summary": f"T39 Phase-1 knot sampling (t in (0, 30] s, {len(phase1_idx)} knots) vs post-settle (t >= 35 s, {len(post_settle_idx)} knots)",
            "observables_summary": "12 channels + transient arterial_pressure_mmHg across staged vs overshoot handoff",
            "competing_models": "overshoot_settle vs staged_change handoff transient (Wave F contraction 0.9325 vs 0.0376)",
            "oed_metrics": full_oed,
            "discrimination": t39_phase1_disc,
            "post_settle_washout_discrimination": t39_post_settle_disc,
            "recommended_discriminator": True,
            "note": "Phase-1 knots capture handoff overshoot; post-settle sampling washes out history",
        },
    ]

    return {
        "domain_id": "mod_3b_3c_estimation_and_control",
        "species_scope": "Synthetic Ovis aries T38/T39 dimensional fixture + Wave F GPU anchors (simulation_only)",
        "sensor_addition_curve": sensor_curve,
        "wave_f_study32_anchor": {
            "bulk_only_ridge_twin_ll_diff": bulk_ll_diff,
            "full_combined_ridge_twin_ll_diff": full_ll_diff,
            "cell6_flow_drift_delta_r_u_shift_mmHg_s_per_mL": flow_drift_shift,
            "cell6_flow_drift_true_in_90pct_ci": flow_drift_in_90ci,
            "t39_full_window_overshoot_contraction": t39_full_contraction,
            "t39_post_settle_only_overshoot_contraction": t39_post_contraction,
        },
        "t39_phase1_vs_post_settle": {
            "n_phase1_knots": len(phase1_idx),
            "n_post_settle_knots": len(post_settle_idx),
            "phase1_discrimination": t39_phase1_disc,
            "post_settle_discrimination": t39_post_settle_disc,
        },
        "ar1_k3_drift_cadence": {
            "recommended_persistence_k": 3,
            "local_pure_stdlib_sweep": local_ar1,
            "wave_f_10k_anchor": wf_ar1_summary,
        },
        "designs": designs,
    }


def synthesize_all_domains_oed_matrix(
    *,
    t38_cfg: Mapping[str, object],
    t39_cfg: Mapping[str, object],
    ashley_analysis: Mapping[str, object],
    wave_f_nuts_summary: Mapping[str, object],
    wave_f_pareto_summary: Mapping[str, object],
    wave_g_summary: Mapping[str, object],
) -> dict[str, object]:
    """Synthesize complete 6-domain falsifiable OED test matrix and greedy sensor-addition curve."""
    d1 = synthesize_mod1b_niche_mechanics_oed()
    d2 = synthesize_mod2a_placental_transport_oed(ashley_analysis)
    d3 = synthesize_mod2a_avascular_diffusion_oed(wave_g_summary)
    d4 = synthesize_mod2b_metabolic_partitioning_oed()
    d5 = synthesize_mod3a_mock_loop_hydraulics_oed()
    d6 = synthesize_mod3b_3c_estimation_control_oed(
        t38_cfg, t39_cfg, wave_f_nuts_summary, wave_f_pareto_summary
    )
    domains = {
        "mod_1b_niche_mechanics": d1,
        "mod_2a_placental_transport": d2,
        "mod_2a_avascular_diffusion": d3,
        "mod_2b_metabolic_partitioning": d4,
        "mod_3a_ap_oxygenator_hydraulics": d5,
        "mod_3b_3c_estimation_and_control": d6,
    }

    matrix_rows: list[dict[str, object]] = []
    for dom_id in OED_DOMAIN_IDS:
        for d in domains[dom_id]["designs"]:
            oed = d["oed_metrics"]
            disc = d["discrimination"]
            matrix_rows.append({
                "design_id": d["design_id"],
                "domain": dom_id,
                "species_and_material_scope": d["species_and_material_scope"],
                "perturbation_summary": d["perturbation_summary"],
                "observables_summary": d["observables_summary"],
                "competing_models": d["competing_models"],
                "param_dim": int(oed["dimension"]),
                "effective_rank": int(oed["effective_rank"]),
                "full_rank": bool(oed["full_rank"]),
                "log_det_fim": oed["log_det_fim"],
                "log_det_fim_regularized": float(oed["log_det_fim_regularized"]),
                "a_opt_trace_cov": oed["a_opt_trace_cov"],
                "e_opt_min_eig": float(oed["e_opt_min_eig"]),
                "condition_number": oed["condition_number"],
                "delta_nll": float(disc["delta_nll"]),
                "delta_bic": float(disc["delta_bic"]),
                "exceeds_delta_nll_3p84": bool(disc["exceeds_delta_nll_3p84"]),
                "recommended_discriminator": bool(d["recommended_discriminator"]),
                "protocol_instruction": False,
                "clinical_setpoints": False,
                "procurement_authorized": False,
                "simulation_only": True,
                "price": None,
                "note": d["note"],
            })

    return {
        "guardrails": dict(OED_GUARDRAILS),
        "domains": domains,
        "oed_test_matrix": matrix_rows,
        "sensor_addition_curve": list(d6["sensor_addition_curve"]),
    }


# ---------------------------------------------------------------------------
# 3. Six Pinned Verification Gates
# ---------------------------------------------------------------------------


def run_oed_verification_suite(oed_data: Mapping[str, object]) -> dict[str, object]:
    """Run all 6 pinned verification gates for the OED test-matrix synthesizer."""
    checks: list[dict[str, object]] = []
    domains = oed_data["domains"]

    # Gate 1: Analytic FIM eigen-recovery & Loewner/D-/E-optimality monotonicity
    f_diag = [[4.0, 0.0], [0.0, 16.0]]
    e_diag = evaluate_oed_criteria(f_diag, ("p1", "p2"))
    f_add = [[9.0, 0.0], [0.0, 25.0]]
    e_add = evaluate_oed_criteria(f_add, ("p1", "p2"))
    f_sing = [[4.0, 4.0], [4.0, 4.0]]
    e_sing = evaluate_oed_criteria(f_sing, ("p1", "p2"))
    g1_err_ld = abs(float(e_diag["log_det_fim"]) - math.log(64.0))
    g1_err_a = abs(float(e_diag["a_opt_trace_cov"]) - (0.25 + 0.0625))
    g1_err_crlb = max(
        abs(float(e_diag["crlb_std"]["p1"]) - 0.5),
        abs(float(e_diag["crlb_std"]["p2"]) - 0.25),
    )
    g1_pass = bool(
        g1_err_ld < 1e-12
        and g1_err_a < 1e-12
        and g1_err_crlb < 1e-12
        and abs(float(e_diag["condition_number"]) - 4.0) < 1e-12
        and float(e_add["log_det_fim"]) > float(e_diag["log_det_fim"])
        and float(e_add["e_opt_min_eig"]) > float(e_diag["e_opt_min_eig"])
        and e_sing["effective_rank"] == 1
        and e_sing["log_det_fim"] is None
        and e_sing["condition_number"] is None
    )
    checks.append({
        "case": "fim_eigen_and_oed_monotonicity_exact",
        "passed": g1_pass,
        "analytic_log_det_abs_err": g1_err_ld,
        "analytic_a_opt_abs_err": g1_err_a,
        "analytic_crlb_max_abs_err": g1_err_crlb,
        "singular_rank": e_sing["effective_rank"],
    })

    # Gate 2: Mod 1B + Mod 2A-placental + Mod 2A-diffusion discrimination walls
    d1 = domains["mod_1b_niche_mechanics"]
    d1_by_id = {x["design_id"]: x for x in d1["designs"]}
    d2 = domains["mod_2a_placental_transport"]
    d2_by_id = {x["design_id"]: x for x in d2["designs"]}
    d3 = domains["mod_2a_avascular_diffusion"]
    d3_by_id = {x["design_id"]: x for x in d3["designs"]}

    m1b_ok = (
        abs(float(d1["poroelastic_scaling_ratio"]) - 25.0) < 1e-12
        and float(d1["viscoelastic_scaling_ratio"]) == 1.0
        and d1_by_id["mod1b_single_probe_3um_40s_confounded"]["oed_metrics"]["effective_rank"] < 3
        and d1_by_id["mod1b_paired_3_15um_500s_discriminating"]["oed_metrics"]["full_rank"]
        and d1_by_id["mod1b_paired_3_15um_500s_discriminating"]["discrimination"]["exceeds_delta_nll_3p84"]
        and d1_by_id["mod1b_paired_3_15um_1000s_full_tail"]["discrimination"]["delta_nll"]
        > d1_by_id["mod1b_paired_3_15um_40s_truncated"]["discrimination"]["delta_nll"]
    )
    m2a_plac_ok = (
        float(d2["ashley_2022_tracked_anchor"]["max_conservation_abs_residual_pmol_min_g"]) <= 1e-12
        and 3.8 <= float(d2["ashley_2022_tracked_anchor"]["naive_overestimation_factor_min"]) <= 3.95
        and 32.4 <= float(d2["ashley_2022_tracked_anchor"]["naive_overestimation_factor_max"]) <= 32.6
        and not d2_by_id["mod2a_placental_maternal_only_sparse_4pt"]["oed_metrics"]["full_rank"]
        and d2_by_id["mod2a_placental_full_4part_mass_balance_terminal_assay"]["oed_metrics"]["full_rank"]
        and d2_by_id["mod2a_placental_full_4part_mass_balance_terminal_assay"]["discrimination"]["exceeds_delta_nll_3p84"]
    )
    m2a_diff_ok = (
        3.35 <= float(d3["isocapnic_co2_fraction_pct"]) <= 3.50
        and float(d3["bath_ph_comparison"]["isocapnic_ph_rescue_delta"]) > 0.15
        and 0.33 <= float(d3["wave_g_3d_curved_c_b600um_anchor"]["lokshtanov_80pct_acidotic_yet_normoxic_frac"]) <= 0.38
        and 0.33 <= float(d3["wave_g_3d_curved_c_b600um_anchor"]["lokshtanov_95pct_acidotic_yet_normoxic_frac"]) <= 0.38
        and d3_by_id["mod2a_diff_bath_only_confounded"]["oed_metrics"]["effective_rank"] == 0
        and d3_by_id["mod2a_diff_core_o2_only_r0"]["oed_metrics"]["effective_rank"] < 3
        and d3_by_id["mod2a_diff_paired_radial_o2_ph_isocapnic_vs_fixed5_Bi2"]["oed_metrics"]["full_rank"]
        and d3_by_id["mod2a_diff_paired_radial_o2_ph_isocapnic_vs_fixed5_Bi2"]["discrimination"]["exceeds_delta_nll_3p84"]
    )
    checks.append({
        "case": "mod_1b_and_2a_discrimination_walls_verified",
        "passed": bool(m1b_ok and m2a_plac_ok and m2a_diff_ok),
        "mod1b_ok": m1b_ok,
        "mod2a_placental_ok": m2a_plac_ok,
        "mod2a_diffusion_ok": m2a_diff_ok,
        "isocapnic_co2_pct": float(d3["isocapnic_co2_fraction_pct"]),
    })

    # Gate 3: Mod 2B rank-5 Cit+Glu+Suc+Mal (cond ~ 47.93) vs rank 3/4 & T3 glutamate separation
    d4 = domains["mod_2b_metabolic_partitioning"]
    d4_by_id = {x["design_id"]: x for x in d4["designs"]}
    full_2b = d4_by_id["mod2b_panel_full_cit_glu_suc_mal_rank5"]
    no_glu_2b = d4_by_id["mod2b_panel_cit_suc_mal_no_glu_rank4"]
    cit_glu_mal_2b = d4_by_id["mod2b_panel_cit_glu_mal"]
    cit_mal_2b = d4_by_id["mod2b_panel_cit_mal_rank3"]
    max_spec_diff = max(float(d["jtj_spectrum_max_abs_diff"]) for d in d4["designs"])
    g3_pass = bool(
        full_2b["oed_metrics"]["effective_rank"] == 5
        and full_2b["oed_metrics"]["full_rank"]
        and abs(float(full_2b["jtj_condition_number"]) - 47.9265) < 0.05
        and no_glu_2b["oed_metrics"]["effective_rank"] == 4
        and not no_glu_2b["oed_metrics"]["full_rank"]
        and cit_glu_mal_2b["oed_metrics"]["effective_rank"] == 4
        and not cit_glu_mal_2b["oed_metrics"]["full_rank"]
        and cit_mal_2b["oed_metrics"]["effective_rank"] == 3
        and max_spec_diff < 1e-3
        and float(no_glu_2b["discrimination"]["delta_nll"]) <= 1e-12
        and float(full_2b["discrimination"]["delta_nll"]) > CHI2_95_1DF
        and float(d4["ms1_positional_skew_citrate_m2_band"]) > 0.0
    )
    checks.append({
        "case": "mod_2b_panel_rank_5_and_glutamate_separation_verified",
        "passed": g3_pass,
        "full_panel_rank": int(full_2b["oed_metrics"]["effective_rank"]),
        "full_panel_cond": float(full_2b["jtj_condition_number"]),
        "no_glu_delta_nll": float(no_glu_2b["discrimination"]["delta_nll"]),
        "full_panel_t3_delta_nll": float(full_2b["discrimination"]["delta_nll"]),
    })

    # Gate 4: Mod 3A strictly non-biological mock-loop separation + ASTM V_draw < 5% prime bound
    d5 = domains["mod_3a_ap_oxygenator_hydraulics"]
    d5_by_id = {x["design_id"]: x for x in d5["designs"]}
    all_3a_draws_ok = all(
        float(x["v_draw_fraction_of_prime"]) < ASTM_MAX_DRAW_FRACTION and bool(x["astm_draw_bound_satisfied"])
        for x in d5["designs"]
    )
    single_flow_3a = d5_by_id["mod3a_mcl_single_flow_gas_transfer_confounded"]
    wilson_3a = d5_by_id["mod3a_mcl_multiflow_wilson_gas_transfer_sweep"]
    hyd_3a = d5_by_id["mod3a_mcl_multiflow_viscous_vs_minor_loss_sweep"]
    g4_pass = bool(
        single_flow_3a["oed_metrics"]["effective_rank"] == 1
        and float(single_flow_3a["discrimination"]["delta_nll"]) <= 1e-12
        and not single_flow_3a["discrimination"]["exceeds_delta_nll_3p84"]
        and wilson_3a["oed_metrics"]["effective_rank"] == 2
        and wilson_3a["discrimination"]["exceeds_delta_nll_3p84"]
        and hyd_3a["single_flow_effective_rank"] == 1
        and hyd_3a["oed_metrics"]["effective_rank"] == 2
        and hyd_3a["discrimination"]["exceeds_delta_nll_3p84"]
        and float(d5["hemolysis_three_law_discrimination"]["giersiepen_over_zhang_ratio"]) > 5.0
        and all_3a_draws_ok
    )
    checks.append({
        "case": "mod_3a_mock_loop_separation_and_astm_draw_bound_verified",
        "passed": g4_pass,
        "single_flow_collinear_delta_nll": float(single_flow_3a["discrimination"]["delta_nll"]),
        "wilson_rank": int(wilson_3a["oed_metrics"]["effective_rank"]),
        "wilson_delta_nll": float(wilson_3a["discrimination"]["delta_nll"]),
        "hydraulics_rank": int(hyd_3a["oed_metrics"]["effective_rank"]),
        "giersiepen_over_zhang_ratio": float(d5["hemolysis_three_law_discrimination"]["giersiepen_over_zhang_ratio"]),
        "all_draws_under_5pct_prime": all_3a_draws_ok,
    })

    # Gate 5: Mod 3B/3C greedy D-optimal curve (2 -> 3 -> 4), T39 Phase-1 knots, AR(1) k=3
    d6 = domains["mod_3b_3c_estimation_and_control"]
    curve = d6["sensor_addition_curve"]
    ranks = [int(s["effective_rank"]) for s in curve]
    reg_lds = [float(s["log_det_fim_regularized"]) for s in curve]
    monotone_rank = all(ranks[i] <= ranks[i + 1] for i in range(len(ranks) - 1))
    monotone_ld = all(reg_lds[i] <= reg_lds[i + 1] + 1e-12 for i in range(len(reg_lds) - 1))
    p1_nll = float(d6["t39_phase1_vs_post_settle"]["phase1_discrimination"]["delta_nll"])
    post_nll = float(d6["t39_phase1_vs_post_settle"]["post_settle_discrimination"]["delta_nll"])
    ar1_rows = d6["ar1_k3_drift_cadence"]["local_pure_stdlib_sweep"]
    ar1_k3_better = all(bool(r["k3_strictly_reduces_false_alarms"]) for r in ar1_rows)
    wf_anc = d6["wave_f_study32_anchor"]
    g5_pass = bool(
        len(curve) == 5
        and ranks[0] == 2
        and ranks[-1] == 4
        and monotone_rank
        and monotone_ld
        and abs(float(curve[-1]["condition_number"]) - 1292.1471) < 0.1
        and p1_nll > post_nll * 50.0
        and p1_nll > CHI2_95_1DF
        and float(wf_anc["t39_full_window_overshoot_contraction"]) > 0.90
        and float(wf_anc["t39_post_settle_only_overshoot_contraction"]) < 0.05
        and wf_anc["cell6_flow_drift_true_in_90pct_ci"] is False
        and ar1_k3_better
    )
    checks.append({
        "case": "mod_3b_3c_greedy_sensor_curve_t39_knots_and_ar1_k3_verified",
        "passed": g5_pass,
        "curve_ranks": ranks,
        "full_combined_cond": float(curve[-1]["condition_number"]),
        "t39_phase1_delta_nll": p1_nll,
        "t39_post_settle_delta_nll": post_nll,
        "ar1_k3_reduces_fa_all_rhos": ar1_k3_better,
    })

    # Gate 6: Non-clinical guardrails & fail-closed adversarial rejection
    gr = oed_data["guardrails"]
    guardrails_ok = (
        gr.get("protocol_instruction") is False
        and gr.get("clinical_setpoints") is False
        and gr.get("procurement_authorized") is False
        and gr.get("cross_species_pooling") is False
        and gr.get("biological_gates_advanced") == 0
        and gr.get("simulation_only") is True
        and gr.get("all_prices_null") is True
        and all(row.get("price") is None for row in oed_data["oed_test_matrix"])
    )
    adversarial_cases = (
        lambda: evaluate_oed_criteria([[math.nan, 0.0], [0.0, 1.0]], ("a", "b")),
        lambda: evaluate_oed_criteria([[1.0, 5.0], [0.0, 1.0]], ("a", "b")),
        lambda: evaluate_oed_criteria([[-5.0, 0.0], [0.0, 1.0]], ("a", "b")),
        lambda: compute_fim_from_jacobian([[1.0, 2.0]], [-0.1]),
        lambda: compute_fim_from_jacobian([[True, 1.0]], [0.1]),
        lambda: gaussian_discrimination_power([1.0], [1.0, 2.0], [0.1]),
        lambda: validate_mock_loop_draw_bound(0.60, 12.0),
    )
    rejected = 0
    for fn in adversarial_cases:
        try:
            fn()
        except InputError:
            rejected += 1
    g6_pass = bool(guardrails_ok and rejected == len(adversarial_cases))
    checks.append({
        "case": "non_clinical_guardrails_and_adversarial_rejection_enforced",
        "passed": g6_pass,
        "guardrails_intact": guardrails_ok,
        "rejected_adversarial_inputs": rejected,
        "total_adversarial_checks": len(adversarial_cases),
    })

    failed = [str(c["case"]) for c in checks if not c["passed"]]
    return {
        "all_passed": not failed,
        "failed_cases": failed,
        "checks": checks,
    }
