"""Module 1B Benchmark: Viscoelastic/poroelastic niche mechanics & Guo (2026) hold-window confound audit.

Authorized under Decision D29 (living subpackage ``src/wombmodels/benchmarks/``;
100% Python standard library). Quantitatively compares the two competing physical
explanations for the ~8x apparent relaxation-time shift in Guo et al. (2026,
Nat Commun, doi:10.1038/s41467-025-68039-y) between Optics11 Piuma nanoindentation
(~9.28 s for 40-MG; 4 s ramp to 15,000 nm depth + 40 s hold, R = 3 um probe)
and Anton Paar MCR-302 parallel-plate shear rheometry (~78.35 s for 40-MG;
25 mm diameter plate, 200 uL hydrogel, 1% fixed shear strain, 1,000 s hold):

* **(a) Observation-window truncation (40 s vs 1,000 s) + finite 4 s ramp convolution**
  under multi-timescale viscoelastic constitutive laws (2-mode Prony / KWW
  stretched exponential); versus
* **(b) Poroelastic diffusive length-scale scaling (``tau ~ L^2 / D``)** across
  indenter contact/drainage length ``L_indent in [3, 15] um`` vs parallel-plate
  gap ``h_nominal = 200 uL / (pi * 12.5^2 mm^2) = 407.4 um`` (bounded over
  ``[300, 500] um``) or plate radius ``R_plate = 12,500 um`` (additionally noting
  that 1% torsional shear is nominally isochoric, ``div u = 0``).

Default mode runs cleanly on a fresh checkout (zero ``artifacts/`` access):
verifies analytic vs numerical ramp-convolution convergence, synthetic ground-truth
recovery for SLS/Prony2/KWW/Poroelastic, and the hold-window vs poroelasticity
scaling comparison.

Optional ``--guo-profile`` mode (tested under ``@requires_local_evidence``) fits
local ``artifacts/guo-niche-audit-2026-10-10-v12/profile_cells.csv`` (40-MG,
40-MGN, 40-MGT; 200 points each) via AICc/BIC + 4-block temporal cross-validation,
explicitly disclosing ``n = 1`` curve/condition, missing ``t = 0`` row (first
recorded point at ``5.0 s``), ``49 / 30 / 78`` raw non-monotonic upward jumps,
and ``CC BY-NC-ND 4.0`` non-redistribution (zero raw data committed to Git).
"""
from __future__ import annotations

import math
from pathlib import Path

from ..artifacts import InputError, VerificationGateError, csv_bytes, json_bytes, publish_bundle, sha256
from ..physics import niche_mechanics as nm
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
    sanitize_md_inline,
    validate_explicit_repo_root,
)

RESULT_KIND = "dimensional_niche_relaxation_benchmark"  # SECRETS-GUARD-IGNORE: public bundle kind identifier, not a credential

HOLD_WINDOW_COLUMNS = (
    "material_case",
    "t_ramp_s",
    "short_hold_s",
    "long_hold_s",
    "long_1000s_abs_half_time_s",
    "short_40s_window_end_Pinf_half_time_s",
    "short_40s_fitted_sls_decay_half_time_s",
    "shift_ratio_long_over_window_end",
    "shift_ratio_long_over_fitted_sls",
    "short_window_end_stress",
)

RAMP_CONVERGENCE_COLUMNS = (
    "kernel",
    "n_subintervals",
    "step_s",
    "max_abs_error",
    "refinement_ratio",
)

GUO_FITS_COLUMNS = (
    "condition",
    "model",
    "k_params",
    "rmse",
    "aicc",
    "bic",
    "temporal_4block_cv_rmse",
    "upward_jumps_preserved",
)

_DEVELOPMENTAL_STAGE = "peri_implantation_hydrogel_niche_mechanics_comparator_no_embryo_assay"
_ALLOWED_COLUMN_ROLES = frozenset({"source_time_coordinate", "source_response_profile"})

# Geometric and reported summary constants printed in Guo et al. (2026) Methods & Fig. 4D / Sup 10J
# (no raw curve data redistributed here; summary constants only for transparent mechanism comparison).
GUO_METHODS_GEOMETRY = {
    "citation": "Guo et al. (2026), Nat Commun, doi:10.1038/s41467-025-68039-y (CC BY-NC-ND 4.0; no raw redistribution)",
    "nanoindenter_instrument": "Optics11 Piuma",
    "nanoindenter_probe_radius_um": 3.0,
    "nanoindenter_cantilever_stiffness_N_per_m": 0.024,
    "nanoindenter_depth_um": 15.0,
    "nanoindenter_depth_over_radius_ratio": 5.0,
    "nanoindenter_hertzian_contact_radius_um": math.sqrt(3.0 * 15.0),
    "nanoindenter_drainage_length_bounds_um": [3.0, 15.0],
    "nanoindenter_ramp_s": 4.0,
    "nanoindenter_hold_s": 40.0,
    "rheometer_instrument": "Anton Paar MCR-302 parallel plate",
    "rheometer_plate_diameter_mm": 25.0,
    "rheometer_plate_radius_um": 12_500.0,
    "rheometer_sample_volume_uL": 200.0,
    "rheometer_volume_implied_gap_um": 200.0 / (math.pi * 12.5 * 12.5) * 1000.0,
    "rheometer_gap_bounds_um": [300.0, 500.0],
    "rheometer_fixed_shear_strain_pct": 1.0,
    "rheometer_shear_isochoric_note": (
        "Small-strain (1%) parallel-plate torsional shear is nominally isochoric (div u = 0), "
        "generating zero volumetric pore-pressure gradient in ideal linear poroelasticity."
    ),
    "rheometer_hold_s": 1000.0,
}

GUO_REPORTED_SUMMARY_SCALES_S = {
    "40-MG": {"fig4d_nano_mean_s": 9.280, "fig4a_unassigned_mean_s": 9.903, "sup10j_rheo_mean_s": 78.352},
    "40-MGT": {"fig4d_nano_mean_s": 16.335, "fig4a_unassigned_mean_s": None, "sup10j_rheo_mean_s": 145.035},
    "40-MGN": {"fig4d_nano_mean_s": 17.878, "fig4a_unassigned_mean_s": None, "sup10j_rheo_mean_s": 150.037},
}


def run_synthetic_verification_and_mechanism_comparison() -> dict:
    """Clean-checkout-safe synthetic solver verification & hold-window vs poroelasticity comparison."""
    # 1. Ramp-convolution analytic vs numerical convergence (SLS + Prony2 + KWW)
    t_hold = [40.0 * i / 40.0 for i in range(41)]
    prony_g_inf = 0.08
    prony_w = (0.35, 0.57)
    prony_tau = (20.0, 220.0)
    prony_analytic = nm.boltzmann_ramp_hold_analytic_prony(t_hold, 4.0, prony_g_inf, prony_w, prony_tau)
    prony_kernel = lambda u: prony_g_inf + prony_w[0] * math.exp(-u / prony_tau[0]) + prony_w[1] * math.exp(-u / prony_tau[1])
    prony_conv = nm.verify_ramp_convolution_convergence(
        prony_kernel, t_hold, 4.0, analytic_reference=prony_analytic
    )

    kww_kernel = lambda u: 1.0 if u <= 0.0 else 0.04 + 0.96 * math.exp(-((u / 130.0) ** 0.60))
    kww_conv = nm.verify_ramp_convolution_convergence(kww_kernel, t_hold, 4.0, endpoint_power=3)

    # 2. Synthetic ground-truth recovery across all 4 constitutive laws (deterministic, ~40 timepoints)
    t_syn = [0.0] + [1000.0 * ((i / 39.0) ** 1.6) for i in range(1, 40)]
    synthetic_cases = [
        (
            "synthetic_SLS",
            "SLS_Zener",
            nm.sls_relaxation(t_syn, 0.15, 90.0),
            {"g_inf": 0.15, "tau_s": 90.0},
        ),
        (
            "synthetic_Prony2",
            "Prony2_GeneralizedMaxwell",
            nm.prony2_relaxation(t_syn, 0.08, 0.35, 18.0, 240.0),
            {"g_inf": 0.08, "w1": 0.35, "tau1_s": 18.0, "tau2_s": 240.0},
        ),
        (
            "synthetic_KWW",
            "KWW_StretchedExponential",
            nm.kww_relaxation(t_syn, 0.05, 140.0, 0.60),
            {"g_inf": 0.05, "tau_s": 140.0, "beta": 0.60},
        ),
        (
            "synthetic_Poroelastic",
            "Poroelastic_Diffusive",
            nm.poroelastic_relaxation(t_syn, 0.10, 3000.0),
            {"g_inf": 0.10, "tau_poro_s": 3000.0},
        ),
    ]
    recovery_results: list[dict] = []
    for case_id, expected_model, curve, truth in synthetic_cases:
        fitted = nm.fit_all_constitutive_models(t_syn, curve)
        exp_fit = fitted["models"][expected_model]
        recovery_results.append({
            "case_id": case_id,
            "expected_model": expected_model,
            "truth": truth,
            "best_by_bic": fitted["best_by_bic"],
            "expected_model_rmse": exp_fit["rmse"],
            "recovered_params": {
                k: v for k, v in exp_fit.items()
                if k in {"g_inf", "tau_s", "w1", "w2", "tau1_s", "tau2_s", "beta", "tau_poro_s"}
            },
            "all_model_rmses": {m: d["rmse"] for m, d in fitted["models"].items()},
        })

    # 3. Competing Mechanism (a): Hold-Window Truncation (4s ramp + 40s hold vs 1,000s hold)
    hold_window_cases = [
        (
            "KWW_broad_beta058_tau130",
            lambda u: 1.0 if u <= 0.0 else 0.04 + 0.96 * math.exp(-((u / 130.0) ** 0.58)),
            None,
        ),
        (
            "KWW_moderate_beta070_tau200",
            lambda u: 1.0 if u <= 0.0 else 0.07 + 0.93 * math.exp(-((u / 200.0) ** 0.70)),
            None,
        ),
        (
            "Prony2_fast20s_slow230s",
            lambda u: 0.08 + 0.35 * math.exp(-u / 20.0) + 0.57 * math.exp(-u / 230.0),
            (0.08, (0.35, 0.57), (20.0, 230.0)),
        ),
        (
            "SLS_single_mode_tau115s",
            lambda u: 0.10 + 0.90 * math.exp(-u / 115.0),
            (0.10, (0.90,), (115.0,)),
        ),
    ]
    mechanism_a_rows: list[dict] = []
    for label, kfn, prony_p in hold_window_cases:
        res = nm.evaluate_hold_window_confound(
            kfn, t_ramp_s=4.0, short_hold_s=40.0, long_hold_s=1000.0, analytic_prony_params=prony_p
        )
        mechanism_a_rows.append({"material_case": label, **res})

    # 4. Competing Mechanism (b): Poroelastic diffusive scaling tau ~ L^2 / D
    g = GUO_METHODS_GEOMETRY
    l_ind_min = g["nanoindenter_drainage_length_bounds_um"][0] * 1e-6
    l_ind_hertz = g["nanoindenter_hertzian_contact_radius_um"] * 1e-6
    l_ind_max = g["nanoindenter_drainage_length_bounds_um"][1] * 1e-6
    h_min = g["rheometer_gap_bounds_um"][0] * 1e-6
    h_nom = g["rheometer_volume_implied_gap_um"] * 1e-6
    h_max = g["rheometer_gap_bounds_um"][1] * 1e-6
    r_plate = g["rheometer_plate_radius_um"] * 1e-6

    obs_40mg_ratio = (
        GUO_REPORTED_SUMMARY_SCALES_S["40-MG"]["sup10j_rheo_mean_s"]
        / GUO_REPORTED_SUMMARY_SCALES_S["40-MG"]["fig4d_nano_mean_s"]
    )
    tau_indent_40mg = GUO_REPORTED_SUMMARY_SCALES_S["40-MG"]["fig4d_nano_mean_s"]

    mechanism_b = {
        "geometry_from_guo_methods": g,
        "observed_40mg_rheo_over_nano_shift_ratio": obs_40mg_ratio,
        "required_length_ratio_for_pure_poroelastic_shift": math.sqrt(obs_40mg_ratio),
        "predicted_poroelastic_ratio_gap_vs_indent": {
            "min_gap300um_over_L15um": nm.poroelastic_scaling_ratio(h_min, l_ind_max),
            "nominal_gap407um_over_L15um": nm.poroelastic_scaling_ratio(h_nom, l_ind_max),
            "nominal_gap407um_over_Lhertz6p7um": nm.poroelastic_scaling_ratio(h_nom, l_ind_hertz),
            "nominal_gap407um_over_L3um": nm.poroelastic_scaling_ratio(h_nom, l_ind_min),
            "max_gap500um_over_L3um": nm.poroelastic_scaling_ratio(h_max, l_ind_min),
        },
        "predicted_poroelastic_ratio_plate_radius_vs_indent": {
            "min_R12500um_over_L15um": nm.poroelastic_scaling_ratio(r_plate, l_ind_max),
            "nominal_R12500um_over_Lhertz6p7um": nm.poroelastic_scaling_ratio(r_plate, l_ind_hertz),
            "max_R12500um_over_L3um": nm.poroelastic_scaling_ratio(r_plate, l_ind_min),
        },
        "hybrid_local_nanoindentation_implied_diffusivity_m2_s": {
            "at_L3um_tau9p28s": (l_ind_min * l_ind_min) / tau_indent_40mg,
            "at_Lhertz6p7um_tau9p28s": (l_ind_hertz * l_ind_hertz) / tau_indent_40mg,
            "at_L15um_tau9p28s": (l_ind_max * l_ind_max) / tau_indent_40mg,
        },
        "physical_verdict": (
            "Pure single-diffusivity poroelasticity (tau ~ L^2/D in both instruments) predicts a "
            "400x to 1.7e7x shift (2 to 6 orders of magnitude larger than the observed ~8.4x shift) "
            "and is incompatible with nominally isochoric 1% torsional shear. Conversely, observation-window "
            "truncation (4 s ramp + 40 s hold vs 1,000 s hold) on a broad viscoelastic spectrum alone "
            "produces a ~5.8x-10.6x P_inf=P(40 s) shift (~4.2x-6.9x unconstrained 40 s SLS shift); a hybrid "
            "mechanism (viscoelastic shear + local poroelastic drainage at L_indent ~ 3-15 um, "
            "D_eff ~ 1e-12 to 2.4e-11 m^2/s) remains partially confounded with window truncation until "
            "nanoindentation is held to >= 500-1,000 s or swept across multiple probe radii R."
        ),
    }

    return {
        "ramp_convolution_verification": {
            "prony2_vs_analytic": prony_conv,
            "kww_vs_fine_quadrature": kww_conv,
        },
        "synthetic_recovery": recovery_results,
        "mechanism_a_hold_window_truncation": mechanism_a_rows,
        "mechanism_b_poroelastic_scaling": mechanism_b,
    }


def analyze_guo_profile_csv(csv_path: Path) -> dict:
    """Opt-in local analysis of Guo (2026) Sup 10 I profile_cells.csv (CC BY-NC-ND 4.0, no raw redistribution)."""
    req = {"column_role", "source_condition", "value"}
    raw, rows = read_bounded_csv_rows(csv_path, "Guo profile_cells CSV", req)

    times: list[float] = []
    curves: dict[str, list[float]] = {}
    for row in rows:
        role = row["column_role"].strip()
        if role not in _ALLOWED_COLUMN_ROLES:
            raise InputError(
                f"Unrecognized column_role in Guo profile CSV: {role!r} "
                f"(expected one of {sorted(_ALLOWED_COLUMN_ROLES)})"
            )
        val = parse_finite_float(
            row["value"],
            "value in Guo profile CSV",
            allow_negative=(role == "source_response_profile"),
        )
        if role == "source_time_coordinate":
            if times and val <= times[-1]:
                raise InputError(
                    f"Time coordinates in Guo profile CSV must be strictly increasing: {val} after {times[-1]}"
                )
            if len(times) >= MAX_TIMEPOINTS_PER_SERIES:
                raise InputError(
                    f"Guo profile CSV exceeds maximum timepoints per series ({MAX_TIMEPOINTS_PER_SERIES})"
                )
            times.append(val)
        else:
            cond = row["source_condition"].strip()
            if not cond:
                raise InputError("Blank source_condition for response row")
            if cond not in curves and len(curves) >= MAX_SERIES:
                raise InputError(f"Guo profile CSV exceeds maximum condition series ({MAX_SERIES})")
            series = curves.setdefault(cond, [])
            if len(series) >= MAX_TIMEPOINTS_PER_SERIES:
                raise InputError(
                    f"Guo profile CSV condition {cond!r} exceeds maximum timepoints ({MAX_TIMEPOINTS_PER_SERIES})"
                )
            series.append(val)

    if len(times) < 20 or not curves:
        raise InputError("Insufficient time coordinates or response curves in Guo profile CSV")
    for cond, vals in curves.items():
        if len(vals) != len(times):
            raise InputError(f"Curve length mismatch for {cond}: {len(vals)} != {len(times)}")

    t0_offset = times[0]
    t_rel = [t - t0_offset for t in times]
    missing_zero_time = t0_offset > 0.0

    condition_results: dict[str, dict] = {}
    for cond in sorted(curves):
        vals = curves[cond]
        upward_jumps = sum(1 for a, b in zip(vals, vals[1:]) if b > a)
        fit_res = nm.fit_all_constitutive_models(t_rel, vals)
        cv_res = nm.temporal_block_cv(t_rel, vals, n_blocks=4)

        # Propagate fitted KWW & Prony2 spectra through Guo's 4s ramp + 40s hold nanoindentation protocol!
        kww_m = fit_res["models"]["KWW_StretchedExponential"]
        prony_m = fit_res["models"]["Prony2_GeneralizedMaxwell"]
        kww_kfn = lambda u, g=kww_m["g_inf"], tau=kww_m["tau_s"], b=kww_m["beta"]: (
            1.0 if u <= 0.0 else g + (1.0 - g) * math.exp(-((u / tau) ** b))
        )
        prony_kfn = lambda u, g=prony_m["g_inf"], w1=prony_m["w1"], w2=prony_m["w2"], t1=prony_m["tau1_s"], t2=prony_m["tau2_s"]: (
            g + w1 * math.exp(-u / t1) + w2 * math.exp(-u / t2)
        )
        kww_hw = nm.evaluate_hold_window_confound(kww_kfn, t_ramp_s=4.0, short_hold_s=40.0, long_hold_s=1000.0)
        prony_hw = nm.evaluate_hold_window_confound(
            prony_kfn,
            t_ramp_s=4.0,
            short_hold_s=40.0,
            long_hold_s=1000.0,
            analytic_prony_params=(prony_m["g_inf"], (prony_m["w1"], prony_m["w2"]), (prony_m["tau1_s"], prony_m["tau2_s"])),
        )

        # Sensitivity to missing t = 0 offset: add +t0_offset to step half-time if t=5s is first post-step sample
        obs_summary = GUO_REPORTED_SUMMARY_SCALES_S.get(cond, {})
        condition_results[cond] = {
            "n_points": len(vals),
            "n_curves_per_condition": 1,
            "first_time_s": times[0],
            "last_time_s": times[-1],
            "missing_t0_row": missing_zero_time,
            "non_monotonic_upward_jumps_preserved": upward_jumps,
            "raw_first_value": vals[0],
            "raw_final_value": vals[-1],
            "constitutive_fits_on_t_rel": fit_res,
            "temporal_block_cv": cv_res,
            "hold_window_prediction_from_KWW": {
                **kww_hw,
                "long_1000s_abs_half_time_plus_t0_offset_s": (
                    kww_hw["long_1000s_abs_half_time_s"] + t0_offset
                    if kww_hw["long_1000s_abs_half_time_s"] is not None
                    else None
                ),
            },
            "hold_window_prediction_from_Prony2": {
                **prony_hw,
                "long_1000s_abs_half_time_plus_t0_offset_s": (
                    prony_hw["long_1000s_abs_half_time_s"] + t0_offset
                    if prony_hw["long_1000s_abs_half_time_s"] is not None
                    else None
                ),
            },
            "guo_reported_summary_scales_s": obs_summary,
        }

    return {
        "source_csv_basename": csv_path.name,
        "source_csv_sha256": sha256(raw),
        "license_and_non_redistribution": (
            "Guo et al. (2026) article is CC BY-NC-ND 4.0; raw profile rows remain strictly outside Git "
            "and are not redistributed in this benchmark bundle."
        ),
        "explicit_data_disclosures": {
            "curves_per_condition": 1,
            "curve_to_sup10j_n3_mapping": "unmapped_by_source_workbook",
            "missing_zero_time_row": missing_zero_time,
            "first_recorded_time_s": t0_offset,
            "non_monotonic_upward_jumps_by_condition": {
                c: d["non_monotonic_upward_jumps_preserved"] for c, d in condition_results.items()
            },
            "smoothing_or_deletion_applied": False,
        },
        "conditions": condition_results,
    }


def _render_report_markdown(report: dict) -> str:
    syn = report["clean_checkout_benchmark"]
    mb = syn["mechanism_b_poroelastic_scaling"]
    guo = report.get("opt_in_guo_2026_profile_fit")
    ver_suite = report["verification_suite"]
    ver_checks = ver_suite["checks"]
    n_ver_passed = sum(1 for c in ver_checks if c["passed"])

    run_mode_line = (
        f"- **Run mode:** Opt-in local Guo (2026) profile extension (`--guo-profile` supplied: "
        f"`{sanitize_md_inline(guo['source_csv_basename'])}`; `artifacts_directory_consulted={report['artifacts_directory_consulted']}`)."
        if guo is not None
        else "- **Run mode:** Clean-checkout synthetic & geometric scaling verification (`--guo-profile` omitted; zero `artifacts/` files consulted)."
    )

    lines = [
        "# Module 1B Benchmark: Viscoelastic / Poroelastic Niche Mechanics & Guo (2026) Hold-Window Confound",
        "",
        "> **Scope & Non-Clinical Notice (Decision D29):** Pure-stdlib computational biophysics benchmark on",
        "> viscoelastic (SLS, 2-mode Prony, KWW stretched exponential) and poroelastic (``tau ~ L^2/D``)",
        "> stress-relaxation mechanics for hydrogel/decidual niches (elapsed test time in seconds, never gestational age).",
        "> Establishes **zero** prospective biological validation, clinical relevance, physiological setpoints,",
        "> or embryo-culture protocols. Legacy pinned ``developmental_models.py`` is untouched.",
        "",
        run_mode_line,
        f"- **Verification suite:** `all_verification_gates_passed = {report['all_verification_gates_passed']}` (`{n_ver_passed}/{len(ver_checks)}` verification gates passed).",
        "",
        "## 1. Ramp-Convolution Numerical Verification & Synthetic Ground-Truth Recovery",
        "",
        *[
            (
                f"- Gate `{sanitize_md_inline(str(chk['case']))}`: `passed={chk['passed']}` ("
                + ", ".join(
                    f"{k}={v:.2e}" if isinstance(v, float) else f"{k}={v}"
                    for k, v in chk.items()
                    if k not in {"case", "passed"}
                )
                + ")."
            )
            for chk in ver_checks
        ],
        f"- 2-mode Prony 4 s ramp-hold composite Simpson vs closed-form analytic max error (`n = 64`): "
        f"`{syn['ramp_convolution_verification']['prony2_vs_analytic']['finest_max_abs_error']:.2e}`.",
        f"- KWW 4 s ramp-hold composite Simpson (`n = 64` vs `n = 256` fine reference) max error: "
        f"`{syn['ramp_convolution_verification']['kww_vs_fine_quadrature']['finest_max_abs_error']:.2e}`.",
        "",
        "| Synthetic ground truth | Expected model | Selected by BIC | Expected model RMSE |",
        "| --- | --- | --- | ---: |",
    ]
    for row in syn["synthetic_recovery"]:
        lines.append(
            f"| `{row['case_id']}` | `{row['expected_model']}` | `{row['best_by_bic']}` | `{row['expected_model_rmse']:.2e}` |"
        )

    lines.extend([
        "",
        "## 2. Competing Explanations for Guo (2026)'s ~8x Nanoindentation vs Rheometry Shift",
        "",
        "### (a) Observation-Window Truncation (4 s ramp + 40 s hold vs 1,000 s hold)",
        "",
        "| Synthetic viscoelastic case | 1,000 s abs `tau_1/2` (s) | 40 s `P_inf=P(40s)` `tau_1/2` (s) | 40 s fitted-SLS `tau_1/2` (s) | Shift ratio (`1,000 s / 40 s P_inf=P(40s)`) | Shift ratio (`1,000 s / 40 s SLS`) | `sigma(40 s)/sigma(0)` |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in syn["mechanism_a_hold_window_truncation"]:
        t1000 = row["long_1000s_abs_half_time_s"]
        t40w = row["short_40s_window_end_Pinf_half_time_s"]
        t40s = row["short_40s_fitted_sls_decay_half_time_s"]
        ratio_win = row["shift_ratio_long_over_window_end_t50"]
        ratio_sls = row["shift_ratio_long_over_fitted_sls_t50"]
        lines.append(
            f"| `{row['material_case']}` | {fmt_opt(t1000, '.2f')} | {fmt_opt(t40w, '.2f')} | "
            f"{fmt_opt(t40s, '.2f')} | {fmt_opt(ratio_win, '.2f') + 'x' if ratio_win is not None else 'n/a'} | "
            f"{fmt_opt(ratio_sls, '.2f') + 'x' if ratio_sls is not None else 'n/a'} | "
            f"{row['short_window_end_normalized_stress']:.3f} |"
        )

    gap_r = mb["predicted_poroelastic_ratio_gap_vs_indent"]
    rad_r = mb["predicted_poroelastic_ratio_plate_radius_vs_indent"]
    diff_d = mb["hybrid_local_nanoindentation_implied_diffusivity_m2_s"]
    lines.extend([
        "",
        "### (b) Poroelastic Diffusive Scaling (`tau ~ L^2 / D`) from Guo (2026) Methods Geometry",
        "",
        f"- Optics11 Piuma nanoindenter: `R = 3.0 um`, indentation depth `delta = 15.0 um` (`delta / R = 5.0`, deep non-Hertzian regime), drainage length `L_indent in [3.0, 15.0] um` (Hertzian `sqrt(R*delta) = 6.71 um`).",
        f"- Anton Paar MCR-302 rheometer: `25 mm` parallel plate (`R_plate = 12,500 um`), `200 uL` hydrogel (`h_nominal = {mb['geometry_from_guo_methods']['rheometer_volume_implied_gap_um']:.1f} um`, bounded `[300, 500] um`), `1%` fixed shear strain (nominally isochoric `div u = 0`).",
        f"- Observed `40-MG` shift (`Sup 10J 78.352 s / Fig 4D 9.280 s`): **`{mb['observed_40mg_rheo_over_nano_shift_ratio']:.2f}x`** (would require `L_rheo / L_indent = {mb['required_length_ratio_for_pure_poroelastic_shift']:.2f}x` under pure `tau ~ L^2/D`).",
        f"- Pure `tau ~ L^2/D` predictions: gap-scale **`{gap_r['min_gap300um_over_L15um']:.0f}x` to `{gap_r['max_gap500um_over_L3um']:.0f}x`** (`{gap_r['nominal_gap407um_over_L15um']:.0f}x` to `{gap_r['nominal_gap407um_over_L3um']:.0f}x` at `h = 407.4 um`); radial-scale **`{rad_r['min_R12500um_over_L15um']:.2e}x` to `{rad_r['max_R12500um_over_L3um']:.2e}x`** — **2 to 6 orders of magnitude larger than observed**.",
        f"- Hybrid caveat: if `1,000 s` shear measures intrinsic viscoelasticity while `40 s` nanoindentation mixes window truncation + local poroelasticity, implied `D_eff = L_indent^2 / 9.28 s` spans `{diff_d['at_L3um_tau9p28s']:.2e}` to `{diff_d['at_L15um_tau9p28s']:.2e} m^2/s` (physically plausible for hydrogels). Separating the two requires holding nanoindentation to `>= 500-1,000 s` or sweeping multiple probe radii `R`.",
    ])

    if guo is not None:
        disc = guo["explicit_data_disclosures"]
        jump_summary = ", ".join(
            f"`{sanitize_md_inline(c)}: {cnt}`"
            for c, cnt in sorted(disc["non_monotonic_upward_jumps_by_condition"].items())
        )
        t0_off = disc["first_recorded_time_s"]
        t0_note = (
            f"missing `t = 0` row (first sample at `t = {t0_off:.1f} s`; fits use rebased `t_rel = t - {t0_off:.1f} s`, "
            f"so unshifted absolute 1,000 s step half-times include an additional `+{t0_off:.1f} s` offset sensitivity)"
            if disc["missing_zero_time_row"]
            else f"first sample at `t = {t0_off:.1f} s`"
        )
        lines.extend([
            "",
            "## 3. Opt-In Local Guo (2026) Sup 10 I Profile Fit & Hold-Window Propagation",
            "",
            f"- **Disclosures:** `n = {disc['curves_per_condition']}` curve per condition (`unmapped` to `Sup 10J n = 3`); "
            f"{t0_note}; raw non-monotonic upward jumps preserved unsmoothed ({jump_summary}); "
            "`CC BY-NC-ND 4.0` non-redistribution enforced.",
            "- **Estimator note:** `40 s P_inf=P(40s)` applies Guo Methods Eq. (6) anchored to the 40 s endpoint; "
            "`40 s SLS` fits an unconstrained single-exponential equilibrium modulus `g_inf` on `[0, 40 s]`. "
            "Both shift ratios compare the `1,000 s` step absolute half-time (`t_rel`) against the respective `40 s` estimator.",
            "",
            "| Condition | SLS RMSE | Prony2 RMSE | KWW RMSE (`beta`) | Poroelastic RMSE | Best BIC | Best 4-block CV | KWW 40 s `P_inf=P(40s)` `tau_1/2` (s) | KWW 40 s SLS `tau_1/2` (s) | Obs Fig 4D (s) | KWW 1,000 s `t_rel` (`+t0`) `tau_1/2` (s) | Shift (`P_inf=P(40s)` / `SLS`) | Obs Sup 10J (s) |",
            "| --- | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for cond, cd in sorted(guo["conditions"].items()):
            ms = cd["constitutive_fits_on_t_rel"]["models"]
            kw = cd["hold_window_prediction_from_KWW"]
            ob = cd["guo_reported_summary_scales_s"]
            t1000_rel = kw["long_1000s_abs_half_time_s"]
            t1000_plus = kw["long_1000s_abs_half_time_plus_t0_offset_s"]
            t1000_cell = (
                f"{fmt_opt(t1000_rel, '.2f')} ({fmt_opt(t1000_plus, '.2f')})"
                if t1000_rel is not None and disc["missing_zero_time_row"]
                else fmt_opt(t1000_rel, ".2f")
            )
            r_win = kw["shift_ratio_long_over_window_end_t50"]
            r_sls = kw["shift_ratio_long_over_fitted_sls_t50"]
            shift_cell = (
                f"{fmt_opt(r_win, '.2f') + 'x' if r_win is not None else 'n/a'} / "
                f"{fmt_opt(r_sls, '.2f') + 'x' if r_sls is not None else 'n/a'}"
            )
            lines.append(
                f"| `{sanitize_md_inline(cond)}` | {ms['SLS_Zener']['rmse']:.4f} | {ms['Prony2_GeneralizedMaxwell']['rmse']:.4f} | "
                f"{ms['KWW_StretchedExponential']['rmse']:.4f} (`{ms['KWW_StretchedExponential']['beta']:.2f}`) | "
                f"{ms['Poroelastic_Diffusive']['rmse']:.4f} | `{cd['constitutive_fits_on_t_rel']['best_by_bic']}` | "
                f"`{cd['temporal_block_cv']['best_by_temporal_block_cv']}` | "
                f"{fmt_opt(kw['short_40s_window_end_Pinf_half_time_s'], '.2f')} | "
                f"{fmt_opt(kw['short_40s_fitted_sls_decay_half_time_s'], '.2f')} | "
                f"{fmt_opt(ob.get('fig4d_nano_mean_s'), '.2f')} | "
                f"{t1000_cell} | {shift_cell} | {fmt_opt(ob.get('sup10j_rheo_mean_s'), '.2f')} |"
            )

    lines.extend([
        "",
        "## Limitations",
        "",
        "- Retrospective mechanical constitutive benchmark only; establishes no embryo-culture protocol, mechanical setpoint, or developmental causality.",
        "- No raw CC BY-NC-ND 4.0 data from Guo et al. (2026) are committed to Git or bundled here.",
    ])
    return "\n".join(lines) + "\n"


def niche_relaxation_benchmark(
    output: Path,
    *,
    guo_profile_csv: Path | None = None,
    repo_root: Path | None = None,
) -> dict:
    """Run Module 1B niche relaxation benchmark and publish an exclusive receipt-backed bundle."""
    out_path = Path(output).absolute()
    if out_path.exists() or out_path.is_symlink():
        raise InputError(f"Output already exists: {out_path}")

    raw_root = validate_explicit_repo_root(repo_root)

    guo_path = Path(guo_profile_csv) if guo_profile_csv is not None else None
    if guo_path is not None:
        preflight_regular_file(guo_path, "Guo profile_cells CSV")

    syn_res = run_synthetic_verification_and_mechanism_comparison()
    guo_res = analyze_guo_profile_csv(guo_path) if guo_path is not None else None
    artifacts_consulted = bool(
        guo_path is not None and is_under_artifacts_dir(guo_path, repo_root=raw_root)
    )
    exec_mode = (
        "opt_in_guo_profile_plus_synthetic"
        if guo_res is not None
        else "clean_checkout_synthetic_and_scaling"
    )

    prony_err = syn_res["ramp_convolution_verification"]["prony2_vs_analytic"]["finest_max_abs_error"]
    kww_err = syn_res["ramp_convolution_verification"]["kww_vs_fine_quadrature"]["finest_max_abs_error"]
    synth_cases = syn_res["synthetic_recovery"]
    synth_ok = (
        len(synth_cases) == 4
        and all(
            c["best_by_bic"] == c["expected_model"] and c["expected_model_rmse"] < 1e-5
            for c in synth_cases
        )
    )
    mech_b = syn_res["mechanism_b_poroelastic_scaling"]
    scaling_ok = (
        math.isfinite(mech_b["observed_40mg_rheo_over_nano_shift_ratio"])
        and mech_b["predicted_poroelastic_ratio_gap_vs_indent"]["min_gap300um_over_L15um"] > 100.0
    )
    verification_checks = [
        {
            "case": "prony2_ramp_analytic_accuracy",
            "finest_max_abs_error": prony_err,
            "passed": math.isfinite(prony_err) and prony_err < 1e-12,
        },
        {
            "case": "kww_ramp_quadrature_convergence",
            "finest_max_abs_error": kww_err,
            "passed": math.isfinite(kww_err) and kww_err < 1e-6,
        },
        {
            "case": "synthetic_recovery_4of4_bic_and_rmse",
            "n_cases": len(synth_cases),
            "passed": synth_ok,
        },
        {
            "case": "poroelastic_vs_window_truncation_scaling",
            "min_gap_poroelastic_ratio": mech_b["predicted_poroelastic_ratio_gap_vs_indent"]["min_gap300um_over_L15um"],
            "passed": scaling_ok,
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
        "guo_methods_geometry_constants": GUO_METHODS_GEOMETRY,
        "opt_in_external_inputs": (
            {
                "guo_profile_csv_basename": guo_res["source_csv_basename"],
                "sha256": guo_res["source_csv_sha256"],
            }
            if guo_res is not None
            else {}
        ),
    }
    input_raw = json_bytes(input_manifest)

    prov_report, prov_meta = build_d29_provenance(
        species_and_material_scope="synthetic_viscoelastic_poroelastic_hydrogel_and_mouse_decidual_niche_comparator",
        developmental_stage=_DEVELOPMENTAL_STAGE,
        execution_mode=exec_mode,
        artifacts_directory_consulted=artifacts_consulted,
        credits=[
            "Guo et al. (2026, Nat Commun, doi:10.1038/s41467-025-68039-y, CC BY-NC-ND 4.0) — hydrogel nanoindentation & rheometry summary constants and optional local Sup 10 I profiles (no raw data redistributed).",
        ],
    )

    report = {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        **prov_report,
        "time_is": "elapsed mechanical relaxation assay time in seconds; not gestational age or developmental time",
        "opt_in_guo_profile_supplied": guo_res is not None,
        "verification_suite": verification_suite,
        "all_verification_gates_passed": verification_suite["all_passed"],
        "clean_checkout_benchmark": syn_res,
        "opt_in_guo_2026_profile_fit": guo_res,
    }

    hw_rows = [
        {
            "material_case": r["material_case"],
            "t_ramp_s": f"{r['t_ramp_s']:.2f}",
            "short_hold_s": f"{r['short_hold_s']:.2f}",
            "long_hold_s": f"{r['long_hold_s']:.2f}",
            "long_1000s_abs_half_time_s": fmt_opt(r["long_1000s_abs_half_time_s"], ".4f", ""),
            "short_40s_window_end_Pinf_half_time_s": fmt_opt(r["short_40s_window_end_Pinf_half_time_s"], ".4f", ""),
            "short_40s_fitted_sls_decay_half_time_s": fmt_opt(r["short_40s_fitted_sls_decay_half_time_s"], ".4f", ""),
            "shift_ratio_long_over_window_end": fmt_opt(r["shift_ratio_long_over_window_end_t50"], ".4f", ""),
            "shift_ratio_long_over_fitted_sls": fmt_opt(r["shift_ratio_long_over_fitted_sls_t50"], ".4f", ""),
            "short_window_end_stress": f"{r['short_window_end_normalized_stress']:.6f}",
        }
        for r in syn_res["mechanism_a_hold_window_truncation"]
    ]

    conv_rows = [
        {
            "kernel": kernel_name,
            "n_subintervals": lv["n_subintervals"],
            "step_s": f"{lv['step_s']:.6f}",
            "max_abs_error": f"{lv['max_abs_error']:.3e}",
            "refinement_ratio": "" if lv["refinement_ratio"] is None else f"{lv['refinement_ratio']:.2f}",
        }
        for kernel_name, key in (("prony2_vs_analytic", "prony2_vs_analytic"), ("kww_vs_fine_256", "kww_vs_fine_quadrature"))
        for lv in syn_res["ramp_convolution_verification"][key]["levels"]
    ]

    files: dict[str, bytes] = {
        "input_manifest.json": input_raw,
        "niche_relaxation_report.json": json_bytes(report),
        "hold_window_comparison.csv": csv_bytes(list(HOLD_WINDOW_COLUMNS), hw_rows),
        "ramp_convolution_convergence.csv": csv_bytes(list(RAMP_CONVERGENCE_COLUMNS), conv_rows),
        "REPORT.md": _render_report_markdown(report).encode("utf-8"),
    }
    if guo_res is not None:
        guo_rows = []
        for cond, cd in sorted(guo_res["conditions"].items()):
            for m_name, md in sorted(cd["constitutive_fits_on_t_rel"]["models"].items()):
                guo_rows.append({
                    "condition": neutralize_csv_formula(cond),
                    "model": m_name,
                    "k_params": md["k_params"],
                    "rmse": f"{md['rmse']:.6f}",
                    "aicc": "" if md["aicc"] is None else f"{md['aicc']:.4f}",
                    "bic": f"{md['bic']:.4f}",
                    "temporal_4block_cv_rmse": f"{cd['temporal_block_cv']['overall_cv_rmse'][m_name]:.6f}",
                    "upward_jumps_preserved": cd["non_monotonic_upward_jumps_preserved"],
                })
        files["guo_2026_constitutive_fits.csv"] = csv_bytes(list(GUO_FITS_COLUMNS), guo_rows)

    metadata = {
        **prov_meta,
        "opt_in_guo_profile_supplied": guo_res is not None,
        "all_verification_gates_passed": verification_suite["all_passed"],
    }
    receipt = publish_bundle(out_path, kind=RESULT_KIND, input_raw=input_raw, files=files, metadata=metadata)
    if not verification_suite["all_passed"]:
        raise VerificationGateError(
            "Niche relaxation verification gates failed: "
            + ", ".join(verification_suite["failed_cases"])
            + f" (bundle remains published for diagnosis at {out_path})"
        )
    return receipt
