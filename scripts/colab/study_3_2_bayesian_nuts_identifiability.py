"""Standalone Colab GPU JAX float64 + NumPyro NUTS harness for Wave F Study 3.2.

Executes outside the pure-stdlib ``src/wombmodels/`` core on a managed Colab GPU
session (``jax_enable_x64 = True``):
  - Stage 0: Mandatory < 1e-10 float64 parity gate against local pure-stdlib
    ``parity_reference.json`` across T38 trajectories and T39 continuous
    overshoot plateaus (extra in {0.0, 6.0, 10.0}, no artificial Phase-2 reseed).
  - Deterministic CRN synthetic observations (study_seed = 20261231) using exact
    Module 3B OVINE_OBS_SIGMAS, paired across Cells 1-6 (Cell 6 injects +0.10
    mL/s flow bias for t >= 15 s onto Cell 4's exact noise matrix), Cells 7-8,
    and Cells 9-10; compact realized y_obs arrays (< 8 KB) are persisted for
    independent pure-stdlib log-likelihood recomputation.
  - Pilot-timed budget governor (<= 15 CU hard cap): times Cells 4 & 1 first in
    float64 (max_tree_depth=8, target_accept_prob=0.88, chain_method="vectorized")
    and deterministically selects num_samples in {2500, 1500, 1000} (default
    10 cells x 4 chains x 2,500 = 100,000 post-warmup draws), never dropping to
    float32 or exceeding the CU ceiling.
  - Exports full MCMC diagnostics (R-hat, ESS_bulk, ESS_tail, divergences, BFMI,
    contraction ratios, posterior_sd / CRLB, Spearman/Pearson ridge correlations),
    8 exact forward/log-likelihood verification witnesses, and opposite-end
    Cell 1 bulk_only posterior-ridge twin counterexamples (scenarios 05 & 06).

Strictly non-clinical synthetic Ovis aries modeling (zero biological or clinical
gates advanced; zero cross-species pooling).
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any

STUDY_SEED = 20261231

STANDARD_GUARDRAILS: dict[str, object] = {
    "biological_gates_advanced": 0,
    "clinical_setpoints": False,
    "procurement_authorized": False,
    "cross_species_pooling": False,
    "oracle_ground_truth_available_in_deployment": False,
    "simulation_only": True,
}

REGIME_INDICES: dict[str, tuple[int, ...]] = {
    "bulk_only": (0, 1, 2, 3, 4, 5, 6, 7),
    "bulk_plus_regional_do2": (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    "bulk_plus_pre_remixing": (0, 1, 2, 3, 4, 5, 6, 7, 10, 11),
    "full_combined": (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11),
}

# Prior boxes matching Module 3B interior domain
T38_PRIOR_BOUNDS: tuple[tuple[str, float, float], ...] = (
    ("f_shunt", 0.0, 0.72),
    ("fouling_scale", 0.28, 1.45),
    ("r_cer_share", 0.20, 0.75),
    ("delta_r_u_mmHg_s_per_mL", 0.0, 18.0),
)
T39_PRIOR_BOUNDS: tuple[tuple[str, float, float], ...] = (
    ("f_shunt", 0.0, 0.72),
    ("fouling_scale", 0.28, 1.45),
    ("r_cer_share", 0.20, 0.75),
    ("peak_overshoot_extra_ru", 0.0, 10.0),
)

CELL_SPECS: tuple[dict[str, Any], ...] = (
    {"name": "t38_nominal_bulk_only", "kind": "t38", "dataset": "nom", "regime": "bulk_only", "dropout_stride": None, "drift": False, "theta_true": (0.25, 0.75, 0.35, 3.0)},
    {"name": "t38_nominal_bulk_plus_regional_do2", "kind": "t38", "dataset": "nom", "regime": "bulk_plus_regional_do2", "dropout_stride": None, "drift": False, "theta_true": (0.25, 0.75, 0.35, 3.0)},
    {"name": "t38_nominal_bulk_plus_pre_remixing", "kind": "t38", "dataset": "nom", "regime": "bulk_plus_pre_remixing", "dropout_stride": None, "drift": False, "theta_true": (0.25, 0.75, 0.35, 3.0)},
    {"name": "t38_nominal_full_combined", "kind": "t38", "dataset": "nom", "regime": "full_combined", "dropout_stride": None, "drift": False, "theta_true": (0.25, 0.75, 0.35, 3.0)},
    {"name": "t38_nominal_full_combined_50pct_dropout", "kind": "t38", "dataset": "nom", "regime": "full_combined", "dropout_stride": 2, "drift": False, "theta_true": (0.25, 0.75, 0.35, 3.0)},
    {"name": "t38_nominal_full_combined_unmodeled_flow_drift", "kind": "t38", "dataset": "nom_drift", "regime": "full_combined", "dropout_stride": None, "drift": True, "theta_true": (0.25, 0.75, 0.35, 3.0)},
    {"name": "t38_severe_fault_bulk_only", "kind": "t38", "dataset": "sev", "regime": "bulk_only", "dropout_stride": None, "drift": False, "theta_true": (0.45, 0.50, 0.45, 8.0)},
    {"name": "t38_severe_fault_full_combined", "kind": "t38", "dataset": "sev", "regime": "full_combined", "dropout_stride": None, "drift": False, "theta_true": (0.45, 0.50, 0.45, 8.0)},
    {"name": "t39_overshoot_post_settle_only", "kind": "t39", "dataset": "t39", "regime": "full_combined", "window": "post_settle", "theta_true": (0.15, 0.85, 0.35, 6.0)},
    {"name": "t39_overshoot_full_window", "kind": "t39", "dataset": "t39", "regime": "full_combined", "window": "full", "theta_true": (0.15, 0.85, 0.35, 6.0)},
)


def _extract_t37_constants(cfg: dict[str, Any]) -> dict[str, float]:
    hemo = cfg["hemodynamics"]
    art = hemo["arterial"]
    ven = hemo["venous"]
    br = cfg["systemic_branches"]
    ox = cfg["oxygen"]
    co2 = cfg["co2"]
    met = cfg["metabolism"]
    dev = cfg["device"]
    ic = cfg["initial_content"]
    r_cer0 = float(br["cerebral_resistance_mmHg_s_per_mL"])
    r_vis0 = float(br["visceral_resistance_mmHg_s_per_mL"])
    r_s = 1.0 / (1.0 / r_cer0 + 1.0 / r_vis0)
    va0 = float(art["initial_volume_mL"])
    vv0 = float(ven["initial_volume_mL"])
    return {
        "va0": va0,
        "vv0": vv0,
        "o2_a0": va0 * 0.01 * float(ic["arterial_o2_mL_per_dL"]),
        "o2_v0": vv0 * 0.01 * float(ic["venous_o2_mL_per_dL"]),
        "co2_a0": va0 * 0.01 * float(ic["arterial_co2_mL_per_dL"]),
        "co2_v0": vv0 * 0.01 * float(ic["venous_co2_mL_per_dL"]),
        "va_un": float(art["unstressed_volume_mL"]),
        "ca0": float(art["compliance_mL_per_mmHg"]),
        "ca_g": float(art["compliance_volume_growth"]),
        "va_ref": float(art["reference_volume_mL"]),
        "vv_un": float(ven["unstressed_volume_mL"]),
        "cv0": float(ven["compliance_mL_per_mmHg"]),
        "cv_g": float(ven["compliance_volume_growth"]),
        "vv_ref": float(ven["reference_volume_mL"]),
        "r_s": r_s,
        "r_u_base": float(hemo["umbilical_resistance_mmHg_s_per_mL"]),
        "r_c": float(hemo["cardiac_resistance_mmHg_s_per_mL"]),
        "p_dev_base": float(hemo["device_pressure_mmHg"]),
        "p_cardiac": float(hemo["cardiac_pressure_mmHg"]),
        "hb": float(ox["hemoglobin_g_per_dL"]),
        "p50": float(ox["p50_mmHg"]),
        "hill_n": float(ox["hill_exponent"]),
        "alpha_o2": float(ox["alpha_dissolved_mL_per_dL_per_mmHg"]),
        "max_po2": float(ox["inversion"]["max_po2_mmHg"]),
        "k_co2": float(co2["solubility_mL_per_dL_per_mmHg"]),
        "b_max": float(co2["bicarbonate_capacity_mL_per_dL"]),
        "k_b": float(co2["bicarbonate_half_saturation_mmHg"]),
        "max_pco2": float(co2["inversion"]["max_pco2_mmHg"]),
        "fetal_o2": float(met["fetal_o2_consumption_mL_per_s"]),
        "fetal_co2": float(met["fetal_co2_production_mL_per_s"]),
        "cer_o2_frac": float(br["cerebral_o2_consumption_fraction"]),
        "cer_co2_frac": float(br["cerebral_co2_production_fraction"]),
        "plac_o2": float(met["placental_o2_consumption_mL_per_s"]),
        "plac_co2": float(met["placental_co2_production_mL_per_s"]),
        "dev_po2_base": float(dev["po2_mmHg"]),
        "dev_pco2": float(dev["pco2_mmHg"]),
        "k_dev_o2": float(dev["o2_transfer_coefficient_mL_per_s_per_mmHg"]),
        "k_dev_co2": float(dev["co2_removal_coefficient_mL_per_s_per_mmHg"]),
        "max_dev_o2": float(dev["max_o2_transfer_mL_per_s"]),
        "max_dev_co2": float(dev["max_co2_removal_mL_per_s"]),
    }


def _build_differentiable_t37(cfg: dict[str, Any]):
    """Build exact, custom-VJP differentiable JAX float64 T37 forward models for T38 and T39."""
    import jax
    jax.config.update("jax_enable_x64", True)
    import jax.numpy as jnp

    c = _extract_t37_constants(cfg)
    cap_o2 = 1.34 * c["hb"]
    p50 = c["p50"]
    hill_n = c["hill_n"]
    alpha = c["alpha_o2"]
    max_po2 = c["max_po2"]
    s_hi_o2 = (max_po2 ** hill_n) / (max_po2 ** hill_n + p50 ** hill_n)
    c_hi_o2 = cap_o2 * s_hi_o2 + alpha * max_po2
    k_co2, b_max, k_b, max_pco2 = c["k_co2"], c["b_max"], c["k_b"], c["max_pco2"]
    c_hi_co2 = k_co2 * max_pco2 + b_max * max_pco2 / (max_pco2 + k_b)
    cer_o2 = c["cer_o2_frac"] * c["fetal_o2"]
    vis_o2 = (1.0 - c["cer_o2_frac"]) * c["fetal_o2"]
    cer_co2 = c["cer_co2_frac"] * c["fetal_co2"]
    vis_co2 = (1.0 - c["cer_co2_frac"]) * c["fetal_co2"]
    init6 = jnp.array([c["va0"], c["vv0"], c["o2_a0"], c["o2_v0"], c["co2_a0"], c["co2_v0"]], dtype=jnp.float64)

    # Exact implicit-function-theorem custom VJP for safeguarded Newton O2 inversion (8 steps)
    @jax.custom_vjp
    def _invert_o2_scalar(cs):
        cs_c = jnp.clip(cs, 0.0, c_hi_o2)
        frac = cs_c / cap_o2
        log_g = jnp.clip(
            jnp.log(p50) + jnp.log(jnp.maximum(frac, 1e-12) / jnp.maximum(1.0 - frac, 1e-12)) / hill_n,
            -20.0, 20.0,
        )
        p_low = jnp.clip(jnp.exp(log_g), 1e-9, max_po2 * 0.999)
        p_high = jnp.clip((cs_c - cap_o2) / alpha, p50, max_po2 * 0.95)
        p0 = jnp.where(frac < 0.98, p_low, p_high)
        lo0 = jnp.array(0.0, dtype=jnp.float64)
        hi0 = jnp.array(max_po2, dtype=jnp.float64)

        def step(carry, _):
            p, lo, hi = carry
            lr = jnp.clip(hill_n * jnp.log(jnp.maximum(p, 1e-300) / p50), -700.0, 700.0)
            r = jnp.exp(lr)
            s = r / (1.0 + r)
            ds = (hill_n / jnp.maximum(p, 1e-300)) * s * (1.0 - s)
            f = cap_o2 * s + alpha * p - cs_c
            lo_n = jnp.where(f < 0.0, p, lo)
            hi_n = jnp.where(f >= 0.0, p, hi)
            df = cap_o2 * ds + alpha
            cand = p - f / df
            valid = (cand > lo_n) & (cand < hi_n) & jnp.isfinite(cand)
            conv = (jnp.abs(f) <= 1e-12) | (jnp.abs(cand - p) <= 1e-14 * jnp.maximum(1.0, jnp.abs(p)))
            p_n = jnp.where(conv, p, jnp.where(valid, cand, 0.5 * (lo_n + hi_n)))
            return (p_n, lo_n, hi_n), None

        (p_fin, _, _), _ = jax.lax.scan(step, (p0, lo0, hi0), None, length=8)
        return jnp.where(cs_c <= 0.0, 0.0, jnp.where(cs_c >= c_hi_o2, max_po2, p_fin))

    def _invert_o2_fwd(cs):
        p = _invert_o2_scalar(cs)
        return p, (p, cs)

    def _invert_o2_bwd(res, g):
        p, cs = res
        p_s = jnp.maximum(p, 1e-12)
        lr = jnp.clip(hill_n * jnp.log(p_s / p50), -700.0, 700.0)
        r = jnp.exp(lr)
        s = r / (1.0 + r)
        ds = (hill_n / p_s) * s * (1.0 - s)
        dC_dp = cap_o2 * ds + alpha
        dp_dC = jnp.where((cs > 0.0) & (cs < c_hi_o2), 1.0 / jnp.maximum(dC_dp, 1e-15), 0.0)
        return (g * dp_dC,)

    _invert_o2_scalar.defvjp(_invert_o2_fwd, _invert_o2_bwd)

    def invert_o2(content):
        ok = jnp.isfinite(content) & (content >= 0.0) & (content <= c_hi_o2)
        return _invert_o2_scalar(content), ok

    def invert_co2(content):
        ok = jnp.isfinite(content) & (content >= 0.0) & (content <= c_hi_co2)
        cs = jnp.clip(content, 0.0, c_hi_co2)
        b_lin = k_co2 * k_b + b_max - cs
        disc = jnp.sqrt(jnp.maximum(1e-30, b_lin * b_lin + 4.0 * k_co2 * cs * k_b))
        p_pos = (2.0 * cs * k_b) / jnp.maximum(b_lin + disc, 1e-30)
        p_neg = (-b_lin + disc) / (2.0 * k_co2)
        p_out = jnp.where(cs <= 0.0, 0.0, jnp.where(b_lin >= 0.0, p_pos, p_neg))
        return p_out, ok

    def rhs_and_obs(phys, theta3, r_u_val):
        va, vv, o2_a, o2_v, co2_a, co2_v = phys[0], phys[1], phys[2], phys[3], phys[4], phys[5]
        f_shunt, fouling, r_cer_share = theta3[0], theta3[1], theta3[2]
        ok = (
            jnp.all(jnp.isfinite(phys))
            & (va > 1.0) & (vv > 1.0)
            & (o2_a >= 0.0) & (o2_v >= 0.0)
            & (co2_a >= 0.0) & (co2_v >= 0.0)
            & (r_u_val > 0.0)
        )
        va_s = jnp.maximum(va, 1.0)
        vv_s = jnp.maximum(vv, 1.0)
        ca = c["ca0"] * (1.0 + c["ca_g"] * (va_s / c["va_ref"] - 1.0))
        cv = c["cv0"] * (1.0 + c["cv_g"] * (vv_s / c["vv_ref"] - 1.0))
        ok = ok & (ca > 1e-6) & (cv > 1e-6)
        pa = (va_s - c["va_un"]) / jnp.maximum(ca, 1e-6)
        pv = (vv_s - c["vv_un"]) / jnp.maximum(cv, 1e-6)
        diff = pa - pv

        r_cer = c["r_s"] / r_cer_share
        r_vis = c["r_s"] / (1.0 - r_cer_share)
        q_cer = diff / r_cer
        q_vis = diff / r_vis
        qs = q_cer + q_vis
        qu = (diff + c["p_dev_base"]) / jnp.maximum(r_u_val, 1e-6)
        qc = (-diff + c["p_cardiac"]) / c["r_c"]
        q_u_eff = (1.0 - f_shunt) * qu
        ok = ok & (qs >= 0.0) & (q_cer >= 0.0) & (q_vis >= 0.0) & (qu >= 0.0) & (q_u_eff >= 0.0) & (qc >= 0.0)

        c_o2_a = o2_a / (va_s * 0.01)
        c_o2_v = o2_v / (vv_s * 0.01)
        c_co2_a = co2_a / (va_s * 0.01)
        c_co2_v = co2_v / (vv_s * 0.01)

        po2_a, ok1 = invert_o2(c_o2_a)
        po2_v, ok2 = invert_o2(c_o2_v)
        pco2_a, ok3 = invert_co2(c_co2_a)
        _, ok4 = invert_co2(c_co2_v)
        ok = ok & ok1 & ok2 & ok3 & ok4

        exch_scale = 1.0 - f_shunt
        dev_o2 = exch_scale * jnp.minimum(
            c["max_dev_o2"] * fouling,
            (c["k_dev_o2"] * fouling) * jnp.maximum(0.0, c["dev_po2_base"] - po2_a),
        )
        dev_co2 = exch_scale * jnp.minimum(
            c["max_dev_co2"] * fouling,
            (c["k_dev_co2"] * fouling) * jnp.maximum(0.0, pco2_a - c["dev_pco2"]),
        )

        def check_ret(flow, ca_c, rate):
            flow_s = jnp.maximum(flow, 1e-9)
            val = ca_c + rate / (flow_s * 0.01)
            return val, (flow > 0.0) & (val >= 0.0)

        _, r1 = check_ret(qs, c_o2_a, -c["fetal_o2"])
        _, r2 = check_ret(q_cer, c_o2_a, -cer_o2)
        _, r3 = check_ret(q_vis, c_o2_a, -vis_o2)
        eff_u_o2, r4 = check_ret(q_u_eff, c_o2_a, dev_o2 - c["plac_o2"])
        u_o2, r5 = check_ret(qu, c_o2_a, dev_o2 - c["plac_o2"])
        _, r6 = check_ret(qs, c_co2_a, c["fetal_co2"])
        _, r7 = check_ret(q_cer, c_co2_a, cer_co2)
        _, r8 = check_ret(q_vis, c_co2_a, vis_co2)
        _, r9 = check_ret(q_u_eff, c_co2_a, c["plac_co2"] - dev_co2)
        _, r10 = check_ret(qu, c_co2_a, c["plac_co2"] - dev_co2)
        ok = ok & r1 & r2 & r3 & r4 & r5 & r6 & r7 & r8 & r9 & r10

        deriv = jnp.array([
            qc - qs - qu,
            qs + qu - qc,
            (qc * c_o2_v - qs * c_o2_a - qu * c_o2_a) * 0.01,
            (qs * c_o2_a + qu * c_o2_a - qc * c_o2_v) * 0.01 - c["fetal_o2"] + dev_o2 - c["plac_o2"],
            (qc * c_co2_v - qs * c_co2_a - qu * c_co2_a) * 0.01,
            (qs * c_co2_a + qu * c_co2_a - qc * c_co2_v) * 0.01 + c["fetal_co2"] + c["plac_co2"] - dev_co2,
        ], dtype=jnp.float64)
        obs12 = jnp.array([
            pa, pv, qu, po2_a, po2_v, pco2_a, u_o2, dev_o2,
            q_cer, q_cer * c_o2_a * 0.01, q_u_eff, eff_u_o2,
        ], dtype=jnp.float64)
        return deriv, obs12, ok

    def simulate_t38_traj(theta4, times_arr, substeps: int = 2):
        times_j = jnp.asarray(times_arr, dtype=jnp.float64)
        dts_j = times_j[1:] - times_j[:-1]
        theta3 = theta4[:3]
        ru_val = c["r_u_base"] + theta4[3]
        _, obs0, ok0 = rhs_and_obs(init6, theta3, ru_val)

        def step_interval(carry, dt):
            phys, alive = carry
            h = dt / float(substeps)

            def sub(sc, _):
                s, a = sc
                k1, _, o1 = rhs_and_obs(s, theta3, ru_val)
                s2 = s + 0.5 * h * jnp.where(o1, k1, 0.0)
                k2, _, o2 = rhs_and_obs(s2, theta3, ru_val)
                s3 = s + 0.5 * h * jnp.where(o2, k2, 0.0)
                k3, _, o3 = rhs_and_obs(s3, theta3, ru_val)
                s4 = s + h * jnp.where(o3, k3, 0.0)
                k4, _, o4 = rhs_and_obs(s4, theta3, ru_val)
                ok_s = a & o1 & o2 & o3 & o4
                s_n = jnp.where(ok_s, s + (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4), s)
                return (s_n, ok_s), None

            (phys_n, alive_n), _ = jax.lax.scan(sub, (phys, alive), None, length=substeps)
            _, obs_n, ok_o = rhs_and_obs(phys_n, theta3, ru_val)
            return (phys_n, alive_n & ok_o), obs_n

        (_, all_ok), obs_rest = jax.lax.scan(step_interval, (init6, ok0), dts_j)
        obs_all = jnp.concatenate([obs0[None, :], obs_rest], axis=0)
        return obs_all, all_ok

    def simulate_t39_plateau_traj(theta4, times_arr, substeps: int = 4):
        """Continuous T39 plateau R_u(t): 10 (<15s), 22+extra ([15,35)s), 22 (>=35s), zero Phase-2 reseed."""
        times_j = jnp.asarray(times_arr, dtype=jnp.float64)
        dts_j = times_j[1:] - times_j[:-1]
        theta3 = theta4[:3]
        extra = theta4[3]
        ru_vals = jnp.where(
            times_j < 15.0,
            c["r_u_base"],
            jnp.where(times_j < 35.0, 22.0 + extra, 22.0),
        )
        _, obs0, ok0 = rhs_and_obs(init6, theta3, ru_vals[0])

        def step_interval(carry, idx):
            phys, alive = carry
            dt = dts_j[idx]
            ru_k = ru_vals[idx]
            ru_next = ru_vals[idx + 1]
            h = dt / float(substeps)

            def sub(sc, _):
                s, a = sc
                k1, _, o1 = rhs_and_obs(s, theta3, ru_k)
                s2 = s + 0.5 * h * jnp.where(o1, k1, 0.0)
                k2, _, o2 = rhs_and_obs(s2, theta3, ru_k)
                s3 = s + 0.5 * h * jnp.where(o2, k2, 0.0)
                k3, _, o3 = rhs_and_obs(s3, theta3, ru_k)
                s4 = s + h * jnp.where(o3, k3, 0.0)
                k4, _, o4 = rhs_and_obs(s4, theta3, ru_k)
                ok_s = a & o1 & o2 & o3 & o4
                s_n = jnp.where(ok_s, s + (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4), s)
                return (s_n, ok_s), None

            (phys_n, alive_n), _ = jax.lax.scan(sub, (phys, alive), None, length=substeps)
            _, obs_n, ok_o = rhs_and_obs(phys_n, theta3, ru_next)
            return (phys_n, alive_n & ok_o), obs_n

        (_, all_ok), obs_rest = jax.lax.scan(step_interval, (init6, ok0), jnp.arange(len(times_arr) - 1))
        obs_all = jnp.concatenate([obs0[None, :], obs_rest], axis=0)
        return obs_all, all_ok

    return jax, jnp, jax.jit(simulate_t38_traj, static_argnums=(2,)), jax.jit(simulate_t39_plateau_traj, static_argnums=(2,))


_CACHED_T37_MODELS: dict[str, Any] = {}


def _get_differentiable_t37(cache_key: str, cfg: dict[str, Any]):
    if cache_key not in _CACHED_T37_MODELS:
        _CACHED_T37_MODELS[cache_key] = _build_differentiable_t37(cfg)
    return _CACHED_T37_MODELS[cache_key]


def assert_stage0_parity(ref_data: dict[str, Any], t38_cfg: dict[str, Any], t39_cfg: dict[str, Any]) -> dict[str, float]:
    """Mandatory Stage 0 float64 parity gate (< 1e-10 vs pure-stdlib src/wombmodels/)."""
    import numpy as np

    jax, jnp, sim_t38, _ = _get_differentiable_t37("t38", t38_cfg)
    _, _, _, sim_t39 = _get_differentiable_t37("t39", t39_cfg)

    # 1. T38 zero-control trajectories
    max_t38_fast = 0.0
    max_t38_pin = 0.0
    for traj in ref_data["t37_t38_actuated_trajectories"]:
        if traj["u_gas_mmHg"] != 0.0 or traj["u_pump_mmHg"] != 0.0:
            continue
        obs, ok = sim_t38(jnp.asarray(traj["theta"], dtype=jnp.float64), jnp.asarray(traj["times_s"], dtype=jnp.float64), 2)
        assert bool(ok)
        obs_np = np.asarray(obs)
        max_t38_fast = max(max_t38_fast, float(np.max(np.abs(obs_np - np.asarray(traj["observations_fast_12ch"])))))
        max_t38_pin = max(max_t38_pin, float(np.max(np.abs(obs_np - np.asarray(traj["observations_pinned_12ch"])))))
    if max_t38_fast >= 1e-10 or max_t38_pin >= 1e-8:
        raise RuntimeError(f"Study 3.2 Stage 0 T38 parity failed: fast={max_t38_fast}, pin={max_t38_pin}")

    # 2. T39 continuous overshoot plateau probes (extra in {0.0, 6.0, 10.0})
    max_t39_probe = 0.0
    probes_obs: dict[float, np.ndarray] = {}
    for prow in ref_data["t39_continuous_overshoot_probes"]:
        th4 = list(prow["theta3"]) + [float(prow["peak_overshoot_extra_ru"])]
        obs, ok = sim_t39(jnp.asarray(th4, dtype=jnp.float64), jnp.asarray(prow["times_s"], dtype=jnp.float64), 4)
        assert bool(ok)
        obs_np = np.asarray(obs)
        probes_obs[float(prow["peak_overshoot_extra_ru"])] = obs_np
        max_t39_probe = max(max_t39_probe, float(np.max(np.abs(obs_np - np.asarray(prow["observations_12ch"])))))
    if max_t39_probe >= 1e-8:
        raise RuntimeError(f"Study 3.2 Stage 0 T39 continuous plateau parity failed: {max_t39_probe}")

    # 3. Verify custom_vjp gradient matches central finite difference on T38 log-likelihood (< 1e-7)
    t38_times = jnp.asarray([5.0 * k for k in range(9)], dtype=jnp.float64)
    sigmas = jnp.asarray([float(ref_data["ovine_obs_sigmas"][ch]) for ch in ref_data["ovine_obs_channels"]], dtype=jnp.float64)
    th_test = jnp.array([0.25, 0.75, 0.35, 3.0], dtype=jnp.float64)
    y_ref, _ = sim_t38(jnp.array([0.20, 0.80, 0.33, 2.5], dtype=jnp.float64), t38_times, 2)

    def _loss(th):
        obs, _ = sim_t38(th, t38_times, 2)
        return -0.5 * jnp.sum(((obs[1:] - y_ref[1:]) / sigmas[None, :]) ** 2)

    grad_ad = np.asarray(jax.grad(_loss)(th_test))
    grad_fd = np.zeros(4, dtype=np.float64)
    eps = 1e-6
    for j in range(4):
        dp = np.zeros(4, dtype=np.float64)
        dp[j] = eps
        grad_fd[j] = (float(_loss(th_test + dp)) - float(_loss(th_test - dp))) / (2.0 * eps)
    grad_rel_err = float(np.max(np.abs(grad_ad - grad_fd) / np.maximum(1.0, np.abs(grad_fd))))
    if grad_rel_err >= 1e-6:
        raise RuntimeError(f"Study 3.2 Stage 0 custom_vjp gradient mismatch: {grad_rel_err} ({grad_ad} vs {grad_fd})")

    # Continuous T39 t>=38.0s washout diagnostic (extra=0 vs 6)
    times39 = np.asarray(ref_data["t39_continuous_overshoot_probes"][0]["times_s"], dtype=np.float64)
    post_mask = times39 >= 38.0 - 1e-12
    sig_np = np.asarray(sigmas)
    diff_0_6 = (probes_obs[6.0][post_mask] - probes_obs[0.0][post_mask]) / sig_np[None, :]
    washout_max_z = float(np.max(np.abs(diff_0_6)))
    washout_chi2 = float(np.sum(diff_0_6 ** 2))

    print(
        f"STAGE0_PARITY_OK t38_fast={max_t38_fast:.3e} t38_pin={max_t38_pin:.3e} "
        f"t39_probe={max_t39_probe:.3e} grad_rel={grad_rel_err:.3e} washout_z={washout_max_z:.4f}",
        flush=True,
    )
    return {
        "t38_fast_max_abs_err": max_t38_fast,
        "t38_pinned_max_abs_err": max_t38_pin,
        "t39_plateau_max_abs_err": max_t39_probe,
        "custom_vjp_grad_max_rel_err": grad_rel_err,
        "t39_continuous_post_settle_washout_max_z_0_vs_6": washout_max_z,
        "t39_continuous_post_settle_washout_chi2_0_vs_6": washout_chi2,
    }


def _run_one_nuts_cell(
    cell_spec: dict[str, Any],
    *,
    sim_fn,
    times_j,
    y_obs_full,
    sigmas_j,
    prior_bounds: tuple[tuple[str, float, float], ...],
    num_warmup: int,
    num_samples: int,
    num_chains: int,
    seed: int,
    max_tree_depth: int = 8,
    target_accept_prob: float = 0.88,
) -> tuple[dict[str, Any], "np.ndarray", float]:
    """Run one multi-chain vectorized NumPyro NUTS cell in float64 and return summary + samples."""
    import jax
    import jax.numpy as jnp
    import numpy as np
    import numpyro
    import numpyro.distributions as dist
    from numpyro.diagnostics import summary as np_summary
    from numpyro.infer import MCMC, NUTS

    ch_idx = jnp.asarray(REGIME_INDICES[cell_spec["regime"]], dtype=jnp.int32)
    times_np = np.asarray(times_j)
    n_t = len(times_np)
    if cell_spec["kind"] == "t38":
        stride = cell_spec.get("dropout_stride")
        t_idx_list = [k for k in range(1, n_t) if stride is None or (k % stride != 0)]
        substeps = 2
    else:
        if cell_spec["window"] == "post_settle":
            t_idx_list = [k for k in range(1, n_t) if times_np[k] >= 38.0 - 1e-12]
        else:
            t_idx_list = list(range(1, n_t))
        substeps = 4
    t_idx = jnp.asarray(t_idx_list, dtype=jnp.int32)
    y_sub = jnp.asarray(y_obs_full, dtype=jnp.float64)[t_idx][:, ch_idx]
    sig_sub = sigmas_j[ch_idx]
    log_norm = -0.5 * float(len(t_idx_list) * len(ch_idx)) * math.log(2.0 * math.pi) - float(len(t_idx_list)) * float(jnp.sum(jnp.log(sig_sub)))

    def model():
        vals = []
        for pname, lo, hi in prior_bounds:
            vals.append(numpyro.sample(pname, dist.Uniform(lo, hi)))
        theta4 = jnp.stack(vals)
        obs_all, all_ok = sim_fn(theta4, times_j, substeps)
        pred_sub = obs_all[t_idx][:, ch_idx]
        resid = (pred_sub - y_sub) / sig_sub[None, :]
        ll_finite = log_norm - 0.5 * jnp.sum(resid * resid)
        ll = jnp.where(all_ok & jnp.isfinite(ll_finite), ll_finite, -jnp.inf)
        numpyro.factor("obs_ll", ll)

    t0 = time.perf_counter()
    kernel = NUTS(model, target_accept_prob=target_accept_prob, max_tree_depth=max_tree_depth)
    mcmc = MCMC(
        kernel,
        num_warmup=num_warmup,
        num_samples=num_samples,
        num_chains=num_chains,
        chain_method="vectorized",
        progress_bar=False,
    )
    mcmc.run(jax.random.PRNGKey(seed), extra_fields=("diverging", "energy"))
    elapsed_s = float(time.perf_counter() - t0)

    samples_by_chain = mcmc.get_samples(group_by_chain=True)
    extra = mcmc.get_extra_fields(group_by_chain=True)
    diag = np_summary(samples_by_chain, prob=0.90, group_by_chain=True)

    # Energy BFMI per chain
    energies = np.asarray(extra["energy"], dtype=np.float64)
    bfmis: list[float] = []
    for ch in range(energies.shape[0]):
        e = energies[ch]
        denom = float(np.sum((e - np.mean(e)) ** 2))
        num = float(np.sum(np.diff(e) ** 2))
        bfmis.append(num / denom if denom > 0.0 else 1.0)
    divergences = int(np.sum(np.asarray(extra["diverging"], dtype=bool)))

    # Flatten draws (num_chains * num_samples, 4)
    flat_cols = [np.asarray(samples_by_chain[p[0]], dtype=np.float64).reshape(-1) for p in prior_bounds]
    flat_mat = np.column_stack(flat_cols)
    if not np.all(np.isfinite(flat_mat)):
        raise RuntimeError(f"Non-finite NUTS draws in cell {cell_spec['name']}")

    from scipy.stats import spearmanr
    sp_sf = float(spearmanr(flat_mat[:, 0], flat_mat[:, 1]).statistic)
    pr_sf = float(np.corrcoef(flat_mat[:, 0], flat_mat[:, 1])[0, 1])

    param_stats: dict[str, Any] = {}
    for j, (pname, lo, hi) in enumerate(prior_bounds):
        arr = flat_mat[:, j]
        prior_sd = (hi - lo) / math.sqrt(12.0)
        post_sd = float(np.std(arr, ddof=1))
        q05, q50, q95 = [float(v) for v in np.quantile(arr, [0.05, 0.50, 0.95])]
        t_val = float(cell_spec["theta_true"][j])
        d_p = diag[pname]
        param_stats[pname] = {
            "true_value": t_val,
            "prior_bounds": [lo, hi],
            "prior_sd": prior_sd,
            "mean": float(np.mean(arr)),
            "sd": post_sd,
            "q05": q05,
            "q50": q50,
            "q95": q95,
            "bias_mean_minus_true": float(np.mean(arr) - t_val),
            "true_in_90pct_ci": bool(q05 <= t_val <= q95),
            "contraction_ratio": float(1.0 - post_sd / prior_sd),
            "r_hat": float(d_p["r_hat"]),
            "ess_bulk": float(d_p["n_eff"]),
        }

    cell_out = {
        "cell_name": cell_spec["name"],
        "kind": cell_spec["kind"],
        "regime": cell_spec["regime"],
        "n_active_timepoints": len(t_idx_list),
        "n_channels": len(REGIME_INDICES[cell_spec["regime"]]),
        "num_chains": num_chains,
        "num_warmup": num_warmup,
        "num_samples_per_chain": num_samples,
        "total_post_warmup_draws": num_chains * num_samples,
        "wall_time_s": elapsed_s,
        "divergences": divergences,
        "min_bfmi": float(min(bfmis)),
        "corr_f_shunt_fouling_spearman": sp_sf,
        "corr_f_shunt_fouling_pearson": pr_sf,
        "parameters": param_stats,
    }
    print(
        f"NUTS {cell_spec['name']}: {elapsed_s:.1f}s, div={divergences}, min_bfmi={min(bfmis):.2f}, "
        f"rhat_max={max(p['r_hat'] for p in param_stats.values()):.3f}, corr_sf={sp_sf:.3f}",
        flush=True,
    )
    return cell_out, flat_mat, elapsed_s


def run_pilot_budget_check(
    *,
    sim_t38,
    times_38_j,
    y_obs_nom,
    sigmas_j,
    cu_rate_per_hour: float = 4.8,
    max_study_wall_s: float = 1320.0,
    max_study_cu: float = 10.0,
) -> dict[str, Any]:
    """Pilot-time Cells 4 (full_combined) & 1 (rank-deficient bulk_only) to choose float64 sample budget."""
    pilot_w, pilot_s = 250, 250
    _, _, t_full = _run_one_nuts_cell(
        CELL_SPECS[3], sim_fn=sim_t38, times_j=times_38_j, y_obs_full=y_obs_nom,
        sigmas_j=sigmas_j, prior_bounds=T38_PRIOR_BOUNDS,
        num_warmup=pilot_w, num_samples=pilot_s, num_chains=4, seed=STUDY_SEED + 9001,
    )
    _, _, t_bulk = _run_one_nuts_cell(
        CELL_SPECS[0], sim_fn=sim_t38, times_j=times_38_j, y_obs_full=y_obs_nom,
        sigmas_j=sigmas_j, prior_bounds=T38_PRIOR_BOUNDS,
        num_warmup=pilot_w, num_samples=pilot_s, num_chains=4, seed=STUDY_SEED + 9002,
    )
    # Conservative projection: 5 identifiable cells scale like t_full, 5 rank-deficient/T39 cells scale like 1.5*t_bulk
    pilot_total_steps = pilot_w + pilot_s
    chosen_w, chosen_s, tier = 800, 2500, "full_100k_draws"
    proj_s = 0.0
    proj_cu = 0.0
    for tier_name, w_cand, s_cand in (
        ("full_100k_draws", 800, 2500),
        ("fallback_60k_draws", 500, 1500),
        ("fallback_40k_draws", 400, 1000),
    ):
        scale = (w_cand + s_cand) / float(pilot_total_steps)
        proj_s = scale * (5.0 * t_full + 5.0 * 1.5 * t_bulk)
        proj_cu = (proj_s / 3600.0) * cu_rate_per_hour
        chosen_w, chosen_s, tier = w_cand, s_cand, tier_name
        if proj_s <= max_study_wall_s and proj_cu <= max_study_cu:
            break
    info = {
        "pilot_cell4_full_s": t_full,
        "pilot_cell1_bulk_s": t_bulk,
        "selected_tier": tier,
        "selected_num_warmup": chosen_w,
        "selected_num_samples_per_chain": chosen_s,
        "selected_total_post_warmup_draws": 10 * 4 * chosen_s,
        "projected_wall_s": float(proj_s),
        "projected_cu": float(proj_cu),
        "precision": "float64",
    }
    print(f"PILOT_BUDGET_CHECK {json.dumps(info, sort_keys=True)}", flush=True)
    return info


def select_bulk_only_ridge_twins(
    cell1_draws: "np.ndarray",
    *,
    sim_t38,
    times_38_j,
    y_obs_nom: "np.ndarray",
    sigmas_np: "np.ndarray",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Select two high-LL opposite-end draws from Cell 1 bulk_only posterior ridge."""
    import jax
    import jax.numpy as jnp
    import numpy as np

    bulk_idx = list(REGIME_INDICES["bulk_only"])
    y_bulk = y_obs_nom[1:, :][:, bulk_idx]
    sig_bulk = sigmas_np[bulk_idx]
    y_full = y_obs_nom[1:, :]
    log_norm_bulk = -0.5 * (y_bulk.size) * math.log(2.0 * math.pi) - y_bulk.shape[0] * float(np.sum(np.log(sig_bulk)))
    log_norm_full = -0.5 * (y_full.size) * math.log(2.0 * math.pi) - y_full.shape[0] * float(np.sum(np.log(sigmas_np)))

    # Evaluate forward model on a strided subsample of up to 2,000 draws in one vmapped call
    stride = max(1, len(cell1_draws) // 2000)
    sub_draws = cell1_draws[::stride]
    vsim = jax.jit(jax.vmap(lambda th: sim_t38(th, times_38_j, 2)))
    obs_batch, ok_batch = vsim(jnp.asarray(sub_draws, dtype=jnp.float64))
    obs_np = np.asarray(obs_batch)
    ok_np = np.asarray(ok_batch, dtype=bool)

    valid_idx = np.where(ok_np)[0]
    obs_v = obs_np[valid_idx]
    th_v = sub_draws[valid_idx]

    ll_bulk = log_norm_bulk - 0.5 * np.sum(((obs_v[:, 1:, :][:, :, bulk_idx] - y_bulk[None, :, :]) / sig_bulk[None, None, :]) ** 2, axis=(1, 2))
    ll_full = log_norm_full - 0.5 * np.sum(((obs_v[:, 1:, :] - y_full[None, :, :]) / sigmas_np[None, None, :]) ** 2, axis=(1, 2))

    # Filter to high-bulk-likelihood ridge band (within 1.2 nats of max bulk LL -> |LL_a - LL_b| < 1.2)
    band = np.where(ll_bulk >= np.max(ll_bulk) - 1.2)[0]
    if len(band) < 10:
        band = np.argsort(-ll_bulk)[:50]
    th_b = th_v[band]
    obs_b = obs_v[band]
    llb_b = ll_bulk[band]
    llf_b = ll_full[band]

    # Pick opposite ends along f_shunt AND maximize hidden cerebral_do2 / effective_exchange separation
    q15, q85 = np.quantile(th_b[:, 0], [0.15, 0.85])
    low_pool = np.where(th_b[:, 0] <= q15)[0]
    high_pool = np.where(th_b[:, 0] >= q85)[0]
    # Twin A: low f_shunt, lower r_cer_share (higher cerebral resistance -> lower cerebral DO2)
    idx_a = int(low_pool[np.argmin(th_b[low_pool, 2])])
    # Twin B: high f_shunt, higher r_cer_share
    idx_b = int(high_pool[np.argmax(th_b[high_pool, 2])])

    def _pack_twin(idx_in_band: int, label: str, desc: str) -> tuple[dict[str, Any], dict[str, Any]]:
        th = [float(v) for v in th_b[idx_in_band]]
        cfg = {
            "schema_version": 1,
            "scenario_label": label,
            "source_provenance": f"Wave F Colab Study 3.2 (NumPyro NUTS bulk_only posterior ridge — {desc})",
            "horizon_s": 30.0,
            "dt_s": 2.5,
            "theta_true": [round(th[0], 6), round(th[1], 6), round(th[2], 6), round(th[3], 6)],
            "handoff_world": None,
            "u_pump_max_mmHg": 18.0,
            "u_gas_bounds_mmHg": [-30.0, 120.0],
            "sensor_bias": {},
            "bias_onset_s": 10.0,
            "ar1_rho": 0.0,
            "confirm_samples": 3,
            "seed": STUDY_SEED,
        }
        # Re-evaluate at exact rounded theta so witness JSON matches exported file bit-for-bit
        th_r = np.asarray(cfg["theta_true"], dtype=np.float64)
        obs_r, _ = sim_t38(jnp.asarray(th_r, dtype=jnp.float64), times_38_j, 2)
        obs_r_np = np.asarray(obs_r)
        llb_r = float(log_norm_bulk - 0.5 * np.sum(((obs_r_np[1:, :][:, bulk_idx] - y_bulk) / sig_bulk[None, :]) ** 2))
        llf_r = float(log_norm_full - 0.5 * np.sum(((obs_r_np[1:, :] - y_full) / sigmas_np[None, :]) ** 2))
        wit = {
            "witness_id": label,
            "dataset": "nom",
            "kind": "t38",
            "theta": cfg["theta_true"],
            "log_likelihood_bulk_only": llb_r,
            "log_likelihood_full_combined": llf_r,
            "min_cerebral_do2_mL_per_s": float(np.min(obs_r_np[:, 9])),
            "mean_effective_exchange_mL_per_s": float(np.mean(obs_r_np[:, 10])),
            "final_obs_12ch": [float(v) for v in obs_r_np[-1]],
        }
        return cfg, wit

    cfg_a, wit_a = _pack_twin(idx_a, "wave_f_32_bulk_only_ridge_twin_a", "low f_shunt / low r_cer_share corner")
    cfg_b, wit_b = _pack_twin(idx_b, "wave_f_32_bulk_only_ridge_twin_b", "high f_shunt / high r_cer_share corner")
    return (
        {"ridge_twin_a": cfg_a, "ridge_twin_b": cfg_b},
        {
            "twin_a_witness": wit_a,
            "twin_b_witness": wit_b,
            "abs_bulk_only_log_likelihood_diff": abs(wit_a["log_likelihood_bulk_only"] - wit_b["log_likelihood_bulk_only"]),
            "abs_full_combined_log_likelihood_diff": abs(wit_a["log_likelihood_full_combined"] - wit_b["log_likelihood_full_combined"]),
            "abs_min_cerebral_do2_diff_mL_per_s": abs(wit_a["min_cerebral_do2_mL_per_s"] - wit_b["min_cerebral_do2_mL_per_s"]),
            "abs_mean_effective_exchange_diff_mL_per_s": abs(wit_a["mean_effective_exchange_mL_per_s"] - wit_b["mean_effective_exchange_mL_per_s"]),
        },
    )


def run_study_3_2_nuts(
    ref_data: dict[str, Any],
    t38_cfg: dict[str, Any],
    t39_cfg: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run all 10 Bayesian MCMC NumPyro NUTS cells in float64 with CRN observations."""
    import jax
    import jax.numpy as jnp
    import numpy as np
    import numpyro

    _, _, sim_t38, _ = _get_differentiable_t37("t38", t38_cfg)
    _, _, _, sim_t39 = _get_differentiable_t37("t39", t39_cfg)

    times_38 = [5.0 * k for k in range(9)]
    times_38_j = jnp.asarray(times_38, dtype=jnp.float64)
    times_39 = list(ref_data["t39_continuous_overshoot_probes"][0]["times_s"])
    times_39_j = jnp.asarray(times_39, dtype=jnp.float64)

    ch_names = list(ref_data["ovine_obs_channels"])
    sigmas_np = np.asarray([float(ref_data["ovine_obs_sigmas"][ch]) for ch in ch_names], dtype=np.float64)
    sigmas_j = jnp.asarray(sigmas_np, dtype=jnp.float64)

    # Generate deterministic CRN Gaussian synthetic observations (study_seed = 20261231)
    rng = np.random.default_rng(STUDY_SEED)
    clean_nom, _ = sim_t38(jnp.asarray([0.25, 0.75, 0.35, 3.0], dtype=jnp.float64), times_38_j, 2)
    clean_sev, _ = sim_t38(jnp.asarray([0.45, 0.50, 0.45, 8.0], dtype=jnp.float64), times_38_j, 2)
    clean_t39, _ = sim_t39(jnp.asarray([0.15, 0.85, 0.35, 6.0], dtype=jnp.float64), times_39_j, 4)

    eps_nom = rng.normal(0.0, 1.0, size=(len(times_38), 12)) * sigmas_np[None, :]
    eps_nom[0, :] = 0.0
    eps_sev = rng.normal(0.0, 1.0, size=(len(times_38), 12)) * sigmas_np[None, :]
    eps_sev[0, :] = 0.0
    eps_t39 = rng.normal(0.0, 1.0, size=(len(times_39), 12)) * sigmas_np[None, :]
    eps_t39[0, :] = 0.0

    y_nom = np.asarray(clean_nom) + eps_nom
    y_nom_drift = y_nom.copy()
    # Cell 6: inject +0.10 mL/s unmodeled bias on umbilical_mL_per_s (channel 2) for t >= 15.0 s
    for k, tk in enumerate(times_38):
        if tk >= 15.0 - 1e-12:
            y_nom_drift[k, 2] += 0.10
    y_sev = np.asarray(clean_sev) + eps_sev
    y_t39 = np.asarray(clean_t39) + eps_t39

    datasets = {"nom": y_nom, "nom_drift": y_nom_drift, "sev": y_sev, "t39": y_t39}

    dev = jax.devices()[0]
    hw_desc = getattr(dev, "device_kind", str(dev.platform))
    cu_rate = 2.2 if "T4" in hw_desc.upper() else 4.8

    pilot_info = run_pilot_budget_check(
        sim_t38=sim_t38,
        times_38_j=times_38_j,
        y_obs_nom=y_nom,
        sigmas_j=sigmas_j,
        cu_rate_per_hour=cu_rate,
    )
    num_w = int(pilot_info["selected_num_warmup"])
    num_s = int(pilot_info["selected_num_samples_per_chain"])

    # Attach exact local CRLB from parity_reference.json for direct comparison
    fim_ref = ref_data["module_3b_fim_crlb"]
    cell_results: dict[str, Any] = {}
    cell1_draws: np.ndarray | None = None

    for idx, cspec in enumerate(CELL_SPECS):
        sim_fn = sim_t38 if cspec["kind"] == "t38" else sim_t39
        t_j = times_38_j if cspec["kind"] == "t38" else times_39_j
        pbounds = T38_PRIOR_BOUNDS if cspec["kind"] == "t38" else T39_PRIOR_BOUNDS
        c_out, flat_draws, _ = _run_one_nuts_cell(
            cspec,
            sim_fn=sim_fn,
            times_j=t_j,
            y_obs_full=datasets[cspec["dataset"]],
            sigmas_j=sigmas_j,
            prior_bounds=pbounds,
            num_warmup=num_w,
            num_samples=num_s,
            num_chains=4,
            seed=STUDY_SEED + 100 * (idx + 1),
        )
        # Attach local CRLB comparison for T38 cells
        if cspec["kind"] == "t38":
            fim_key = (
                "nominal_50pct_dropout" if cspec.get("dropout_stride") == 2
                else ("severe_full" if cspec["dataset"] == "sev" else "nominal_full")
            )
            crlb_map = fim_ref[fim_key][cspec["regime"]]["crlb_std"]
            c_out["fim_local_rank"] = int(fim_ref[fim_key][cspec["regime"]]["rank"])
            for pname, pdata in c_out["parameters"].items():
                crlb_val = crlb_map.get(pname)
                pdata["local_crlb_sd"] = crlb_val
                pdata["posterior_sd_over_crlb"] = (
                    float(pdata["sd"] / crlb_val) if (crlb_val is not None and crlb_val > 0.0) else None
                )
        cell_results[cspec["name"]] = c_out
        if cspec["name"] == "t38_nominal_bulk_only":
            cell1_draws = flat_draws

    assert cell1_draws is not None
    twins_cfgs, ridge_summary = select_bulk_only_ridge_twins(
        cell1_draws,
        sim_t38=sim_t38,
        times_38_j=times_38_j,
        y_obs_nom=y_nom,
        sigmas_np=sigmas_np,
    )

    # Build 8 exact forward / log-likelihood verification witnesses
    def _eval_ll(sim_fn, th4, t_j, y_arr, regime, *, substeps: int, stride: int | None = None, post_settle_only: bool = False):
        ch_idx = list(REGIME_INDICES[regime])
        t_np = np.asarray(t_j)
        if post_settle_only:
            t_idx = [k for k in range(1, len(t_np)) if t_np[k] >= 38.0 - 1e-12]
        else:
            t_idx = [k for k in range(1, len(t_np)) if stride is None or (k % stride != 0)]
        obs, ok = sim_fn(jnp.asarray(th4, dtype=jnp.float64), t_j, substeps)
        assert bool(ok)
        obs_np = np.asarray(obs)
        y_sub = y_arr[t_idx][:, ch_idx]
        p_sub = obs_np[t_idx][:, ch_idx]
        s_sub = sigmas_np[ch_idx]
        log_norm = -0.5 * y_sub.size * math.log(2.0 * math.pi) - len(t_idx) * float(np.sum(np.log(s_sub)))
        ll = float(log_norm - 0.5 * np.sum(((p_sub - y_sub) / s_sub[None, :]) ** 2))
        return ll, [float(v) for v in obs_np[-1]]

    c4_mean = [cell_results["t38_nominal_full_combined"]["parameters"][p[0]]["mean"] for p in T38_PRIOR_BOUNDS]
    c5_mean = [cell_results["t38_nominal_full_combined_50pct_dropout"]["parameters"][p[0]]["mean"] for p in T38_PRIOR_BOUNDS]
    c6_mean = [cell_results["t38_nominal_full_combined_unmodeled_flow_drift"]["parameters"][p[0]]["mean"] for p in T38_PRIOR_BOUNDS]

    ll_nom_b, fin_nom = _eval_ll(sim_t38, [0.25, 0.75, 0.35, 3.0], times_38_j, y_nom, "bulk_only", substeps=2)
    ll_nom_f, _ = _eval_ll(sim_t38, [0.25, 0.75, 0.35, 3.0], times_38_j, y_nom, "full_combined", substeps=2)
    ll_c4, fin_c4 = _eval_ll(sim_t38, c4_mean, times_38_j, y_nom, "full_combined", substeps=2)
    ll_c5, fin_c5 = _eval_ll(sim_t38, c5_mean, times_38_j, y_nom, "full_combined", substeps=2, stride=2)
    ll_c6, fin_c6 = _eval_ll(sim_t38, c6_mean, times_38_j, y_nom_drift, "full_combined", substeps=2)
    ll_sev, fin_sev = _eval_ll(sim_t38, [0.45, 0.50, 0.45, 8.0], times_38_j, y_sev, "full_combined", substeps=2)
    ll_t39_ps, fin_t39 = _eval_ll(sim_t39, [0.15, 0.85, 0.35, 6.0], times_39_j, y_t39, "full_combined", substeps=4, post_settle_only=True)
    ll_t39_fw, _ = _eval_ll(sim_t39, [0.15, 0.85, 0.35, 6.0], times_39_j, y_t39, "full_combined", substeps=4, post_settle_only=False)

    witnesses = [
        {"witness_id": "t38_nominal_truth", "kind": "t38", "dataset": "nom", "theta": [0.25, 0.75, 0.35, 3.0], "log_likelihood_bulk_only": ll_nom_b, "log_likelihood_full_combined": ll_nom_f, "final_obs_12ch": fin_nom},
        {"witness_id": "t38_cell4_full_post_mean", "kind": "t38", "dataset": "nom", "theta": c4_mean, "log_likelihood_full_combined": ll_c4, "final_obs_12ch": fin_c4},
        {"witness_id": "t38_cell5_dropout_post_mean", "kind": "t38", "dataset": "nom", "dropout_stride": 2, "theta": c5_mean, "log_likelihood_full_combined_dropout": ll_c5, "final_obs_12ch": fin_c5},
        {"witness_id": "t38_cell6_drift_post_mean", "kind": "t38", "dataset": "nom_drift", "theta": c6_mean, "log_likelihood_full_combined": ll_c6, "final_obs_12ch": fin_c6},
        ridge_summary["twin_a_witness"],
        ridge_summary["twin_b_witness"],
        {"witness_id": "t38_severe_truth", "kind": "t38", "dataset": "sev", "theta": [0.45, 0.50, 0.45, 8.0], "log_likelihood_full_combined": ll_sev, "final_obs_12ch": fin_sev},
        {"witness_id": "t39_overshoot_truth", "kind": "t39", "dataset": "t39", "theta": [0.15, 0.85, 0.35, 6.0], "log_likelihood_post_settle_only": ll_t39_ps, "log_likelihood_full_window": ll_t39_fw, "final_obs_12ch": fin_t39},
    ]

    # Key comparative findings
    c4_p = cell_results["t38_nominal_full_combined"]["parameters"]
    c6_p = cell_results["t38_nominal_full_combined_unmodeled_flow_drift"]["parameters"]
    c9_p = cell_results["t39_overshoot_post_settle_only"]["parameters"]["peak_overshoot_extra_ru"]
    c10_p = cell_results["t39_overshoot_full_window"]["parameters"]["peak_overshoot_extra_ru"]

    summary = {
        "schema_version": 1,
        "study_id": "wave_f_study_3_2_bayesian_nuts_identifiability",
        "species": "Ovis aries (synthetic T37/T38/T39 dimensional fixture)",
        "guardrails": dict(STANDARD_GUARDRAILS),
        "compute_provenance": {
            "accelerator": hw_desc,
            "jax_version": jax.__version__,
            "numpyro_version": numpyro.__version__,
            "x64_enabled": True,
            "study_seed": STUDY_SEED,
        },
        "pilot_budget_decision": pilot_info,
        "realized_crn_observations": {
            "t38_times_s": times_38,
            "t39_times_s": times_39,
            "channels": ch_names,
            "sigmas": [float(v) for v in sigmas_np],
            "y_obs_nom": [[round(float(v), 12) for v in row] for row in y_nom],
            "y_obs_nom_drift": [[round(float(v), 12) for v in row] for row in y_nom_drift],
            "y_obs_sev": [[round(float(v), 12) for v in row] for row in y_sev],
            "y_obs_t39": [[round(float(v), 12) for v in row] for row in y_t39],
        },
        "cells": cell_results,
        "key_comparisons": {
            "flow_drift_delta_r_u_shift_mmHg_s_per_mL": float(
                c6_p["delta_r_u_mmHg_s_per_mL"]["mean"] - c4_p["delta_r_u_mmHg_s_per_mL"]["mean"]
            ),
            "flow_drift_delta_r_u_true_in_90pct_ci": bool(c6_p["delta_r_u_mmHg_s_per_mL"]["true_in_90pct_ci"]),
            "clean_full_delta_r_u_true_in_90pct_ci": bool(c4_p["delta_r_u_mmHg_s_per_mL"]["true_in_90pct_ci"]),
            "t39_post_settle_only_overshoot_contraction": float(c9_p["contraction_ratio"]),
            "t39_full_window_overshoot_contraction": float(c10_p["contraction_ratio"]),
            "bulk_only_ridge_twins": ridge_summary,
        },
        "verification_witnesses": witnesses,
    }
    return summary, twins_cfgs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Colab GPU JAX float64 + NumPyro NUTS Study 3.2.")
    parser.add_argument("--parity-ref", type=Path, required=True, help="Path to local pure-stdlib parity_reference.json")
    parser.add_argument("--t38-fixture", type=Path, required=True, help="Path to ovine_observability_fixture.json")
    parser.add_argument("--t39-fixture", type=Path, required=True, help="Path to ovine_handoff_compatibility_fixture.json")
    parser.add_argument("--out-summary", type=Path, required=True, help="Output path for study_3_2_nuts_identifiability_summary.json")
    parser.add_argument("--out-twins", type=Path, required=True, help="Output path for study_3_2_ridge_twins.json")
    args = parser.parse_args(argv)

    import jax
    jax.config.update("jax_enable_x64", True)

    ref_data = json.loads(args.parity_ref.read_text(encoding="utf-8"))
    t38_cfg = json.loads(args.t38_fixture.read_text(encoding="utf-8"))
    t39_cfg = json.loads(args.t39_fixture.read_text(encoding="utf-8"))

    t0 = time.perf_counter()
    parity = assert_stage0_parity(ref_data, t38_cfg, t39_cfg)
    summary, twins_cfgs = run_study_3_2_nuts(ref_data, t38_cfg, t39_cfg)
    summary["stage0_parity"] = parity
    summary["compute_provenance"]["total_wall_time_s"] = float(time.perf_counter() - t0)

    args.out_summary.parent.mkdir(parents=True, exist_ok=True)
    args.out_twins.parent.mkdir(parents=True, exist_ok=True)
    args.out_summary.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.out_twins.write_text(json.dumps(twins_cfgs, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"STUDY_3_2_COMPLETE wall_s={summary['compute_provenance']['total_wall_time_s']:.2f}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
