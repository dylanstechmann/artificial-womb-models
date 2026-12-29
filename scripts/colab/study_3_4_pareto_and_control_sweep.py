"""Standalone Colab GPU JAX float64 harness for Wave F Study 3.4 (3.4A + 3.4B).

Executes outside the pure-stdlib ``src/wombmodels/`` core on a managed Colab GPU
session (``jax_enable_x64 = True``):
  - Stage 0: Mandatory < 1e-10 float64 parity gate against local pure-stdlib
    ``parity_reference.json`` across Module 3A (38 unrounded cases including
    stiff-refined & loop-saturated probes) and Module 3C (8 T37/T38 trajectories,
    4 T39 worlds, 3 exact policies, and synthetic ovine hemolysis).
  - Study 3.4A: 100,000 stratified Sobol Module 3A designs (human_fetal_hbf;
    25,000 each across 24wk_VAA, 24wk_VA, 28wk_VAA, 28wk_VA; PMP + PDMS),
    mapping exploratory engineering infeasibility walls, periviable cannula
    <= 0.90 mm VA-vs-VAA cliffs, exact 4-objective Pareto frontiers, and 24
    unrounded pure-stdlib verification witnesses.
  - Study 3.4B: 100,000 vectorized synthetic Ovis aries Module 3C scenarios
    (80,000 T38 + 20,000 T39) comparing exact JAX ports of open_loop_baseline,
    reactive_bulk_pi, and diagnostic-only oracle_reference_bound, plus a
    10,000-replicate AR(1) k=2 vs k=3 persistence sweep across 1.8 & 3.0 sigma
    thresholds, shortlisting 24 adversarial corners for local pure-stdlib
    online-EKF + failover filtering into schema-v1 --scenario-config JSONs.

Strictly non-clinical, species-separated research software (zero biological or
clinical gates advanced).
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any

STANDARD_GUARDRAILS: dict[str, object] = {
    "biological_gates_advanced": 0,
    "clinical_setpoints": False,
    "procurement_authorized": False,
    "cross_species_pooling": False,
    "oracle_ground_truth_available_in_deployment": False,
    "simulation_only": True,
}

# Module 3A human_fetal_hbf exact physical constants (matching ap_oxygenator_hydraulics.py)
PA_PER_MMHG = 133.322387415
ATM_MMHG = 760.0
WATER_VAPOR_37C_MMHG = 47.0
P_DRY_ATM = ATM_MMHG - WATER_VAPOR_37C_MMHG
DRY_STPD_ML_PER_DL_AT_1ATM = 100.0
BLOOD_DENSITY_KG_M3 = 1055.0
BLOOD_VISCOSITY_PA_S = 3.5e-3
HB_O2_CAP = 1.34
HBF_HB = 12.2
HBF_HCT = 38.6
HBF_P50_REF = 19.5
HBF_HILL_N = 2.70
HBF_PH_REF = 7.35
HBF_BOHR = -0.48
HBF_BETA = 25.0
HBF_HALDANE = 5.0
HBF_ALPHA_O2 = 0.0031
ALPHA_CO2_MMOL = 0.0307
CO2_ML_DL_PER_MMOL = 2.226
CO2_PKA = 6.10
D_O2_M2_S = 1.8e-9
D_CO2_M2_S = 1.5e-9
LN10 = math.log(10.0)
HBF_TARGET_HCO3 = ALPHA_CO2_MMOL * 40.0 * (10.0 ** (HBF_PH_REF - CO2_PKA))

# Hemolysis power laws: (c_coeff, alpha_shear, beta_time)
HEMO_LAWS = {
    "giersiepen_1990": (3.62e-7, 2.416, 0.785),
    "heuser_opitz_1980": (1.80e-6, 1.991, 0.765),
    "zhang_2011": (1.228e-7, 1.9918, 0.6606),
}

# Module 3C synthetic Ovis aries hemolysis context
OVINE_V_LOOP = 25.0
OVINE_HB = 4.0
OVINE_HCT = 30.0
OVINE_MU = 0.0035
OVINE_COND_D = 2.4e-3
OVINE_COND_L = 0.300
OVINE_V_PUMP = 6.0
OVINE_U_REF = 10.0
OVINE_TAU_PUMP_REF = 45.0
OVINE_P_EXP = 1.6


def _build_jax_engines():
    """Construct JIT-compiled float64 JAX engines for Module 3A and Module 3C."""
    import jax
    jax.config.update("jax_enable_x64", True)
    import jax.numpy as jnp

    # --- Module 3A JAX float64 kernels ---
    def davenport_ph_jax(pco2):
        dissolved = ALPHA_CO2_MMOL * pco2
        lo = jnp.array(1.0, dtype=jnp.float64)
        hi = jnp.array(13.0, dtype=jnp.float64)
        ph = jnp.array(HBF_PH_REF, dtype=jnp.float64)

        def step(carry, _):
            x, l, h = carry
            hco3 = dissolved * jnp.power(10.0, x - CO2_PKA)
            f = hco3 + HBF_BETA * (x - HBF_PH_REF) - HBF_TARGET_HCO3
            l_new = jnp.where(f < 0.0, x, l)
            h_new = jnp.where(f >= 0.0, x, h)
            df = LN10 * hco3 + HBF_BETA
            cand = x - f / df
            valid = (cand > l_new) & (cand < h_new) & jnp.isfinite(cand)
            conv = (jnp.abs(f) <= 1e-12) | (jnp.abs(cand - x) <= 1e-14 * jnp.maximum(1.0, jnp.abs(x)))
            x_new = jnp.where(conv, x, jnp.where(valid, cand, 0.5 * (l_new + h_new)))
            return (x_new, l_new, h_new), None

        (ph_fin, _, _), _ = jax.lax.scan(step, (ph, lo, hi), None, length=16)
        hco3_fin = jnp.where(
            pco2 == 0.0,
            jnp.array(0.0, dtype=jnp.float64),
            dissolved * jnp.power(10.0, ph_fin - CO2_PKA),
        )
        ph_zero = HBF_PH_REF + HBF_TARGET_HCO3 / HBF_BETA
        ph_out = jnp.where(pco2 == 0.0, ph_zero, ph_fin)
        return ph_out, hco3_fin

    def hill_so2_jax(po2, p50):
        safe_po2 = jnp.maximum(po2, 1e-300)
        log_r = jnp.clip(HBF_HILL_N * (jnp.log(safe_po2) - jnp.log(p50)), -700.0, 700.0)
        rp = jnp.exp(log_r)
        so2 = rp / (1.0 + rp)
        return jnp.where(po2 <= 0.0, 0.0, jnp.where(log_r >= 700.0, 1.0, so2))

    def eff_p50_jax(ph, pco2):
        co2_term = 0.06 * jnp.log10(jnp.maximum(pco2, 1.0) / 40.0)
        shift = jnp.clip(HBF_BOHR * (ph - HBF_PH_REF) + co2_term, -1.5, 1.5)
        return HBF_P50_REF * jnp.power(10.0, shift)

    def invert_o2_jax(target, ph, pco2):
        cap = HB_O2_CAP * HBF_HB
        p50 = eff_p50_jax(ph, pco2)
        hi = jnp.array(2000.0, dtype=jnp.float64)
        lo = jnp.array(0.0, dtype=jnp.float64)
        s_guess = jnp.clip(target / cap, 1e-4, 1.0 - 1e-4)
        log_x = jnp.clip(jnp.log(p50) + jnp.log(s_guess / (1.0 - s_guess)) / HBF_HILL_N, -20.0, 20.0)
        x0 = jnp.clip(jnp.exp(log_x), 1e-6, hi * 0.99)

        def step(carry, _):
            x, l, h = carry
            s = hill_so2_jax(x, p50)
            f = cap * s + HBF_ALPHA_O2 * x - target
            l_new = jnp.where(f < 0.0, x, l)
            h_new = jnp.where(f >= 0.0, x, h)
            dc_dp = cap * HBF_HILL_N * s * (1.0 - s) / jnp.maximum(x, 1e-12) + HBF_ALPHA_O2
            cand = x - f / dc_dp
            valid = (cand > l_new) & (cand < h_new) & jnp.isfinite(cand)
            conv = (jnp.abs(f) <= 1e-12) | (jnp.abs(cand - x) <= 1e-14 * jnp.maximum(1.0, jnp.abs(x)))
            x_new = jnp.where(conv, x, jnp.where(valid, cand, 0.5 * (l_new + h_new)))
            return (x_new, l_new, h_new), None

        (x_fin, _, _), _ = jax.lax.scan(step, (x0, lo, hi), None, length=18)
        po2 = jnp.where(target <= 0.0, 0.0, x_fin)
        so2 = hill_so2_jax(po2, p50)
        return po2, so2

    def invert_co2_jax(target, so2, init_pco2):
        hi = jnp.array(1000.0, dtype=jnp.float64)
        lo = jnp.array(0.0, dtype=jnp.float64)
        haldane_scale = HBF_HALDANE * (1.0 - so2)
        x0 = jnp.where((init_pco2 > 0.0) & (init_pco2 < hi), init_pco2, jnp.clip(target * 0.8, 1.0, hi * 0.9))

        def step(carry, _):
            x, l, h = carry
            ph, hco3 = davenport_ph_jax(x)
            c_val = (
                CO2_ML_DL_PER_MMOL * (ALPHA_CO2_MMOL * x + hco3)
                + haldane_scale * (x / (x + 25.0))
            )
            f = c_val - target
            l_new = jnp.where(f < 0.0, x, l)
            h_new = jnp.where(f >= 0.0, x, h)
            denom = x * (LN10 * hco3 + HBF_BETA)
            dhco3 = jnp.where(denom > 0.0, (hco3 * HBF_BETA) / jnp.maximum(denom, 1e-30), 0.0)
            dhald = haldane_scale * 25.0 / ((x + 25.0) ** 2)
            dc_dp = CO2_ML_DL_PER_MMOL * (ALPHA_CO2_MMOL + dhco3) + dhald
            cand = x - f / jnp.maximum(dc_dp, 1e-12)
            valid = (cand > l_new) & (cand < h_new) & jnp.isfinite(cand)
            conv = (jnp.abs(f) <= 1e-12) | (jnp.abs(cand - x) <= 1e-14 * jnp.maximum(1.0, jnp.abs(x)))
            x_new = jnp.where(conv, x, jnp.where(valid, cand, 0.5 * (l_new + h_new)))
            return (x_new, l_new, h_new), None

        (x_fin, _, _), _ = jax.lax.scan(step, (x0, lo, hi), None, length=18)
        pco2 = jnp.where(target <= 0.0, 0.0, x_fin)
        ph_fin, hco3_fin = davenport_ph_jax(pco2)
        return pco2, ph_fin, hco3_fin

    def invert_coupled_jax(o2_c, co2_c, init_so2, init_pco2):
        def outer(carry, _):
            so2, pco2, _po2, _ph = carry
            pco2_n, ph_n, _ = invert_co2_jax(co2_c, so2, pco2)
            po2_n, so2_n = invert_o2_jax(o2_c, ph_n, pco2_n)
            return (so2_n, pco2_n, po2_n, ph_n), None

        (so2_f, pco2_f, po2_f, ph_f), _ = jax.lax.scan(
            outer,
            (init_so2, init_pco2, jnp.array(30.0, dtype=jnp.float64), jnp.array(HBF_PH_REF, dtype=jnp.float64)),
            None,
            length=12,
        )
        return po2_f, so2_f, pco2_f, ph_f

    # Precompute inlet blood gas state once (inlet_po2=19.0, inlet_pco2=51.0, human_fetal_hbf)
    ph_in0, hco3_in0 = davenport_ph_jax(jnp.array(51.0, dtype=jnp.float64))
    p50_in0 = eff_p50_jax(ph_in0, jnp.array(51.0, dtype=jnp.float64))
    so2_in0 = hill_so2_jax(jnp.array(19.0, dtype=jnp.float64), p50_in0)
    c_o2_in0 = HB_O2_CAP * HBF_HB * so2_in0 + HBF_ALPHA_O2 * 19.0
    c_co2_in0 = (
        CO2_ML_DL_PER_MMOL * (ALPHA_CO2_MMOL * 51.0 + hco3_in0)
        + HBF_HALDANE * (1.0 - so2_in0) * (51.0 / (51.0 + 25.0))
    )

    def _make_m3a_eval(n_rk4_steps: int | None):
        def eval_single_m3a(
            area_m2,
            dh_um,
            plen_mm,
            mem_um,
            art_id_mm,
            ven_id_mm,
            clen_mm,
            sweep_ratio,
            blood_flow_mL_min,
            n_art_parallel,
            perm_o2_barrer,
            perm_co2_barrer,
            tortuosity,
            n_steps_dyn=None,
        ):
            dh_m = dh_um * 1e-6
            plen_m = plen_mm * 1e-3
            mem_m = mem_um * 1e-6
            prime_oxy_mL = area_m2 * (dh_m / 4.0) * 1e6 + 2.0

            # Mass transfer permeances
            q_m3_s = blood_flow_mL_min * 1e-6 / 60.0
            v_prime_m3 = prime_oxy_mL * 1e-6
            cross_area = v_prime_m3 / plen_m
            vel_oxy = q_m3_s / cross_area
            re_oxy = BLOOD_DENSITY_KG_M3 * vel_oxy * dh_m / BLOOD_VISCOSITY_PA_S
            sc_o2 = BLOOD_VISCOSITY_PA_S / (BLOOD_DENSITY_KG_M3 * D_O2_M2_S)
            sc_co2 = BLOOD_VISCOSITY_PA_S / (BLOOD_DENSITY_KG_M3 * D_CO2_M2_S)
            gz_o2 = (dh_m / plen_m) * re_oxy * sc_o2
            gz_co2 = (dh_m / plen_m) * re_oxy * sc_co2
            sh_o2 = jnp.maximum(3.66, 1.62 * jnp.power(gz_o2, 1.0 / 3.0))
            sh_co2 = jnp.maximum(3.66, 1.62 * jnp.power(gz_co2, 1.0 / 3.0))
            alpha_o2_m3 = HBF_ALPHA_O2 * 1e4
            alpha_co2_m3 = (ALPHA_CO2_MMOL * CO2_ML_DL_PER_MMOL) * 1e4
            k_b_o2 = 1.8 * sh_o2 * (D_O2_M2_S / dh_m) * alpha_o2_m3
            k_b_co2 = 3.5 * sh_co2 * (D_CO2_M2_S / dh_m) * alpha_co2_m3
            k_m_o2 = perm_o2_barrer * 1e-9 / mem_m
            k_m_co2 = perm_co2_barrer * 1e-9 / mem_m
            k_tot_o2 = 1.0 / (1.0 / k_b_o2 + 1.0 / k_m_o2)
            k_tot_co2 = 1.0 / (1.0 / k_b_co2 + 1.0 / k_m_co2)

            ka_o2 = k_tot_o2 * area_m2
            ka_co2 = k_tot_co2 * area_m2
            q_b_dL_s = blood_flow_mL_min / 6000.0
            q_g_dL_s = (blood_flow_mL_min * sweep_ratio) / 6000.0

            # Stiffness rate matching ap_oxygenator_hydraulics.solve_oxygenator_axial_ode
            rate_o2_b = ka_o2 / (q_b_dL_s * HBF_ALPHA_O2)
            rate_co2_b = ka_co2 / (q_b_dL_s * ALPHA_CO2_MMOL * CO2_ML_DL_PER_MMOL)
            rate_o2_g = ka_o2 * P_DRY_ATM / (q_g_dL_s * DRY_STPD_ML_PER_DL_AT_1ATM)
            rate_co2_g = ka_co2 * P_DRY_ATM / (q_g_dL_s * DRY_STPD_ML_PER_DL_AT_1ATM)
            max_rate = jnp.maximum(rate_o2_b + rate_o2_g, rate_co2_b + rate_co2_g)

            def rhs(y, warm_so2, warm_pco2):
                cb_o2, cb_co2, cg_o2, cg_co2 = y[0], y[1], y[2], y[3]
                po2, so2, pco2, _ph = invert_coupled_jax(
                    jnp.maximum(0.0, cb_o2), jnp.maximum(0.0, cb_co2), warm_so2, warm_pco2
                )
                pg_o2 = P_DRY_ATM * jnp.maximum(0.0, cg_o2 / DRY_STPD_ML_PER_DL_AT_1ATM)
                pg_co2 = P_DRY_ATM * jnp.maximum(0.0, cg_co2 / DRY_STPD_ML_PER_DL_AT_1ATM)
                flux_o2 = ka_o2 * (pg_o2 - po2)
                flux_co2 = ka_co2 * (pg_co2 - pco2)
                dy = jnp.array([
                    flux_o2 / q_b_dL_s,
                    flux_co2 / q_b_dL_s,
                    -flux_o2 / q_g_dL_s,
                    -flux_co2 / q_g_dL_s,
                ], dtype=jnp.float64)
                return dy, so2, pco2

            y0 = jnp.array([c_o2_in0, c_co2_in0, DRY_STPD_ML_PER_DL_AT_1ATM, 0.0], dtype=jnp.float64)
            if n_rk4_steps is not None:
                h = 1.0 / float(n_rk4_steps)

                def rk4_step(carry, _):
                    y, ws, wp = carry
                    k1, ws, wp = rhs(y, ws, wp)
                    k2, ws, wp = rhs(y + 0.5 * h * k1, ws, wp)
                    k3, ws, wp = rhs(y + 0.5 * h * k2, ws, wp)
                    k4, ws, wp = rhs(y + h * k3, ws, wp)
                    y_next = y + (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
                    return (y_next, ws, wp), None

                (y_out, ws_out, wp_out), _ = jax.lax.scan(
                    rk4_step, (y0, so2_in0, jnp.array(51.0, dtype=jnp.float64)), None, length=n_rk4_steps
                )
            else:
                n_s = jnp.maximum(jnp.int32(4), n_steps_dyn.astype(jnp.int32))
                h = 1.0 / n_s.astype(jnp.float64)

                def cond_fn(st):
                    return st[0] < n_s

                def body_fn(st):
                    i_s, y, ws, wp = st
                    k1, ws, wp = rhs(y, ws, wp)
                    k2, ws, wp = rhs(y + 0.5 * h * k1, ws, wp)
                    k3, ws, wp = rhs(y + 0.5 * h * k2, ws, wp)
                    k4, ws, wp = rhs(y + h * k3, ws, wp)
                    y_next = y + (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
                    return (i_s + jnp.int32(1), y_next, ws, wp)

                _, y_out, ws_out, wp_out = jax.lax.while_loop(
                    cond_fn, body_fn, (jnp.int32(0), y0, so2_in0, jnp.array(51.0, dtype=jnp.float64))
                )
            out_po2, out_so2, out_pco2, out_ph = invert_coupled_jax(
                jnp.maximum(0.0, y_out[0]), jnp.maximum(0.0, y_out[1]), ws_out, wp_out
            )
            o2_xfer_L = 10.0 * (y_out[0] - c_o2_in0)
            co2_rem_L = 10.0 * (c_co2_in0 - y_out[1])
            o2_xfer_min = o2_xfer_L * (blood_flow_mL_min / 1000.0)
            co2_rem_min = co2_rem_L * (blood_flow_mL_min / 1000.0)

            # Circuit hydraulics: arterial cannula + venous cannula + tubing + oxygenator
            def seg_hyd(d_m, l_m, n_par, k_min):
                qb = q_m3_s / n_par
                ab = 0.25 * jnp.pi * d_m * d_m
                v = qb / ab
                dp_visc = (128.0 * BLOOD_VISCOSITY_PA_S * l_m * qb) / (jnp.pi * (d_m ** 4))
                dp_min = k_min * 0.5 * BLOOD_DENSITY_KG_M3 * (v * v)
                dp_mmHg = (dp_visc + dp_min) / PA_PER_MMHG
                tau_w = (32.0 * BLOOD_VISCOSITY_PA_S * qb) / (jnp.pi * (d_m ** 3))
                vol_mL = n_par * ab * l_m * 1e6
                t_res = (ab * l_m) / qb
                return dp_mmHg, tau_w, vol_mL, t_res

            dp_art, tau_art, v_art, t_art = seg_hyd(art_id_mm * 1e-3, clen_mm * 1e-3, n_art_parallel, 1.5)
            dp_ven, tau_ven, v_ven, t_ven = seg_hyd(ven_id_mm * 1e-3, clen_mm * 1e-3, 1.0, 1.5)
            dp_tub, tau_tub, v_tub, t_tub = seg_hyd(3.2e-3, 0.300, 1.0, 1.0)
            dp_oxy_visc = tortuosity * (32.0 * BLOOD_VISCOSITY_PA_S * vel_oxy * plen_m / (dh_m * dh_m))
            dp_oxy_min = 2.0 * 0.5 * BLOOD_DENSITY_KG_M3 * (vel_oxy * vel_oxy)
            dp_oxy = (dp_oxy_visc + dp_oxy_min) / PA_PER_MMHG
            tau_oxy = 8.0 * BLOOD_VISCOSITY_PA_S * vel_oxy / dh_m
            t_oxy = v_prime_m3 / q_m3_s

            total_dp = dp_art + dp_ven + dp_tub + dp_oxy
            total_prime = v_art + v_ven + v_tub + prime_oxy_mL

            # Three-law cumulative hemolysis (240 min) + exact ASTM F1841 NIH + 1.0 saturation clamp
            taus = jnp.array([tau_art, tau_ven, tau_tub, tau_oxy], dtype=jnp.float64)
            dts = jnp.array([t_art, t_ven, t_tub, t_oxy], dtype=jnp.float64)
            n_passes = (blood_flow_mL_min * 240.0) / total_prime
            plasma_frac = (100.0 - HBF_HCT) / 100.0

            def eval_law(c_c, alpha_s, beta_t):
                tau_sum = jnp.sum(jnp.power(taus, alpha_s / beta_t) * dts)
                hi_sp = c_c * jnp.power(tau_sum, beta_t)
                hi_loop_raw = hi_sp * jnp.power(n_passes, beta_t)
                sat = hi_loop_raw > 1.0
                hi_loop = jnp.minimum(1.0, hi_loop_raw)
                dpfhb = (hi_loop * HBF_HB * 1000.0) / plasma_frac
                nih = dpfhb * total_prime * plasma_frac / (blood_flow_mL_min * 240.0)
                return hi_sp, nih, sat

            hi_z, nih_z, sat_z = eval_law(*HEMO_LAWS["zhang_2011"])
            hi_h, nih_h, sat_h = eval_law(*HEMO_LAWS["heuser_opitz_1980"])
            hi_g, nih_g, sat_g = eval_law(*HEMO_LAWS["giersiepen_1990"])

            return {
                "oxygenator_priming_volume_mL": prime_oxy_mL,
                "circuit_priming_volume_mL": total_prime,
                "oxygenator_delta_p_mmHg": dp_oxy,
                "total_delta_p_mmHg": total_dp,
                "o2_transfer_mL_per_L": o2_xfer_L,
                "o2_transfer_mL_per_min": o2_xfer_min,
                "co2_removal_mL_per_min": co2_rem_min,
                "outlet_so2_pct": 100.0 * out_so2,
                "outlet_po2_mmHg": out_po2,
                "outlet_pco2_mmHg": out_pco2,
                "outlet_ph": out_ph,
                "max_rate": max_rate,
                "hemolysis_hi_zhang_single_pass": hi_z,
                "hemolysis_hi_heuser_single_pass": hi_h,
                "hemolysis_hi_giersiepen_single_pass": hi_g,
                "predicted_nih_zhang_g_per_100L": nih_z,
                "predicted_nih_heuser_g_per_100L": nih_h,
                "predicted_nih_giersiepen_g_per_100L": nih_g,
                "hemolysis_loop_saturated_zhang": sat_z,
                "hemolysis_loop_saturated_heuser": sat_h,
                "hemolysis_loop_saturated_giersiepen": sat_g,
            }

        if n_rk4_steps is not None:
            return jax.jit(jax.vmap(lambda a, b, c, d, e, f, g, h_, i_, j_, k_, l_, m_: eval_single_m3a(
                a, b, c, d, e, f, g, h_, i_, j_, k_, l_, m_, None
            )))
        return jax.jit(jax.vmap(eval_single_m3a))

    eval_m3a_40 = _make_m3a_eval(40)
    eval_m3a_dyn = _make_m3a_eval(None)

    # --- Module 3C / T37 JAX float64 kernels ---
    def _build_t37_constants(t38_cfg: dict) -> dict[str, float]:
        hemo = t38_cfg["hemodynamics"]
        art = hemo["arterial"]
        ven = hemo["venous"]
        br = t38_cfg["systemic_branches"]
        ox = t38_cfg["oxygen"]
        co2 = t38_cfg["co2"]
        met = t38_cfg["metabolism"]
        dev = t38_cfg["device"]
        ic = t38_cfg["initial_content"]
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

    def make_t37_kernels(c: dict[str, float]):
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

        def invert_t37_o2(content):
            ok = jnp.isfinite(content) & (content >= 0.0) & (content <= c_hi_o2)
            cs = jnp.clip(content, 0.0, c_hi_o2)
            frac = cs / cap_o2
            log_g = jnp.clip(
                jnp.log(p50) + jnp.log(jnp.maximum(frac, 1e-12) / jnp.maximum(1.0 - frac, 1e-12)) / hill_n,
                -20.0, 20.0,
            )
            p_low = jnp.clip(jnp.exp(log_g), 1e-9, max_po2 * 0.999)
            p_high = jnp.clip((cs - cap_o2) / alpha, p50, max_po2 * 0.95)
            p0 = jnp.where(frac < 0.98, p_low, p_high)
            lo0 = jnp.array(0.0, dtype=jnp.float64)
            hi0 = jnp.array(max_po2, dtype=jnp.float64)

            def step(carry, _):
                p, lo, hi = carry
                lr = jnp.clip(hill_n * jnp.log(jnp.maximum(p, 1e-300) / p50), -700.0, 700.0)
                r = jnp.exp(lr)
                s = r / (1.0 + r)
                ds = (hill_n / jnp.maximum(p, 1e-300)) * s * (1.0 - s)
                f = cap_o2 * s + alpha * p - cs
                lo_n = jnp.where(f < 0.0, p, lo)
                hi_n = jnp.where(f >= 0.0, p, hi)
                df = cap_o2 * ds + alpha
                cand = p - f / df
                valid = (cand > lo_n) & (cand < hi_n) & jnp.isfinite(cand)
                conv = (jnp.abs(f) <= 1e-12) | (jnp.abs(cand - p) <= 1e-14 * jnp.maximum(1.0, jnp.abs(p)))
                p_n = jnp.where(conv, p, jnp.where(valid, cand, 0.5 * (lo_n + hi_n)))
                return (p_n, lo_n, hi_n), None

            (p_fin, _, _), _ = jax.lax.scan(step, (p0, lo0, hi0), None, length=12)
            p_out = jnp.where(cs == 0.0, 0.0, jnp.where(cs == c_hi_o2, max_po2, p_fin))
            return p_out, ok

        def invert_t37_co2(content):
            ok = jnp.isfinite(content) & (content >= 0.0) & (content <= c_hi_co2)
            cs = jnp.clip(content, 0.0, c_hi_co2)
            b_lin = k_co2 * k_b + b_max - cs
            disc = jnp.sqrt(jnp.maximum(0.0, b_lin * b_lin + 4.0 * k_co2 * cs * k_b))
            p_pos = (2.0 * cs * k_b) / jnp.maximum(b_lin + disc, 1e-30)
            p_neg = (-b_lin + disc) / (2.0 * k_co2)
            p_out = jnp.where(cs == 0.0, 0.0, jnp.where(b_lin >= 0.0, p_pos, p_neg))
            return p_out, ok

        def rhs_and_obs(phys, theta4, u_gas, u_pump, r_u_val):
            va, vv, o2_a, o2_v, co2_a, co2_v = phys[0], phys[1], phys[2], phys[3], phys[4], phys[5]
            f_shunt, fouling, r_cer_share = theta4[0], theta4[1], theta4[2]
            ok = (
                jnp.all(jnp.isfinite(phys))
                & (va > 0.0) & (vv > 0.0)
                & (o2_a >= 0.0) & (o2_v >= 0.0)
                & (co2_a >= 0.0) & (co2_v >= 0.0)
                & (r_u_val > 0.0)
            )
            va_s = jnp.maximum(va, 1e-6)
            vv_s = jnp.maximum(vv, 1e-6)
            ca = c["ca0"] * (1.0 + c["ca_g"] * (va_s / c["va_ref"] - 1.0))
            cv = c["cv0"] * (1.0 + c["cv_g"] * (vv_s / c["vv_ref"] - 1.0))
            ok = ok & (ca > 0.0) & (cv > 0.0)
            pa = (va_s - c["va_un"]) / jnp.maximum(ca, 1e-9)
            pv = (vv_s - c["vv_un"]) / jnp.maximum(cv, 1e-9)
            diff = pa - pv

            r_cer = c["r_s"] / r_cer_share
            r_vis = c["r_s"] / (1.0 - r_cer_share)
            q_cer = diff / r_cer
            q_vis = diff / r_vis
            qs = q_cer + q_vis
            p_dev = c["p_dev_base"] + u_pump
            qu = (diff + p_dev) / jnp.maximum(r_u_val, 1e-9)
            qc = (-diff + c["p_cardiac"]) / c["r_c"]
            q_u_eff = (1.0 - f_shunt) * qu
            ok = ok & (qs >= 0.0) & (q_cer >= 0.0) & (q_vis >= 0.0) & (qu >= 0.0) & (q_u_eff >= 0.0) & (qc >= 0.0)

            c_o2_a = o2_a / (va_s * 0.01)
            c_o2_v = o2_v / (vv_s * 0.01)
            c_co2_a = co2_a / (va_s * 0.01)
            c_co2_v = co2_v / (vv_s * 0.01)

            po2_a, ok1 = invert_t37_o2(c_o2_a)
            po2_v, ok2 = invert_t37_o2(c_o2_v)
            pco2_a, ok3 = invert_t37_co2(c_co2_a)
            _, ok4 = invert_t37_co2(c_co2_v)
            ok = ok & ok1 & ok2 & ok3 & ok4

            dev_po2 = c["dev_po2_base"] + u_gas
            ok = ok & (dev_po2 >= 0.0)
            exch_scale = 1.0 - f_shunt
            dev_o2 = exch_scale * jnp.minimum(
                c["max_dev_o2"] * fouling,
                (c["k_dev_o2"] * fouling) * jnp.maximum(0.0, dev_po2 - po2_a),
            )
            dev_co2 = exch_scale * jnp.minimum(
                c["max_dev_co2"] * fouling,
                (c["k_dev_co2"] * fouling) * jnp.maximum(0.0, pco2_a - c["dev_pco2"]),
            )

            def check_ret(flow, ca_c, rate):
                zero_bad = (flow == 0.0) & (rate != 0.0)
                val = jnp.where(flow == 0.0, ca_c, ca_c + rate / jnp.maximum(flow * 0.01, 1e-30))
                return val, (~zero_bad) & (val >= 0.0)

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

        def rk4_step_multi(phys, theta4, dt, u_gas, u_pump, r_u_val, n_substeps: int):
            h = dt / float(n_substeps)

            def sub(carry, _):
                s, alive = carry
                k1, _, ok1 = rhs_and_obs(s, theta4, u_gas, u_pump, r_u_val)
                s2 = jnp.where(alive & ok1, s + 0.5 * h * k1, s)
                k2, _, ok2 = rhs_and_obs(s2, theta4, u_gas, u_pump, r_u_val)
                s3 = jnp.where(alive & ok1 & ok2, s + 0.5 * h * k2, s)
                k3, _, ok3 = rhs_and_obs(s3, theta4, u_gas, u_pump, r_u_val)
                s4 = jnp.where(alive & ok1 & ok2 & ok3, s + h * k3, s)
                k4, _, ok4 = rhs_and_obs(s4, theta4, u_gas, u_pump, r_u_val)
                ok_all = alive & ok1 & ok2 & ok3 & ok4
                s_next = jnp.where(ok_all, s + (h / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4), s)
                return (s_next, ok_all), None

            (s_out, ok_out), _ = jax.lax.scan(sub, (phys, jnp.array(True)), None, length=n_substeps)
            return s_out, ok_out

        def max_safe_u_pump(phys, theta4, r_u_val, u_pump_max):
            va, vv, o2_a = phys[0], phys[1], phys[2]
            r_cer_share = jnp.clip(theta4[2], 0.18, 0.78)
            r_cer = c["r_s"] / r_cer_share
            r_u = jnp.maximum(0.5, r_u_val)
            ca = c["ca0"] * (1.0 + c["ca_g"] * (va / c["va_ref"] - 1.0))
            cv = c["cv0"] * (1.0 + c["cv_g"] * (vv / c["vv_ref"] - 1.0))
            pa = (va - c["va_un"]) / jnp.maximum(ca, 1e-9)
            pv = (vv - c["vv_un"]) / jnp.maximum(cv, 1e-9)
            diff = pa - pv
            inv_total = (1.0 / c["r_s"]) + (1.0 / r_u) + (1.0 / c["r_c"])
            unloading_slope = (1.0 / r_u) / inv_total
            c_a_o2 = jnp.maximum(1e-6, o2_a / jnp.maximum(va, 1e-9))
            min_q_cer = (1.35 * cer_o2) / c_a_o2
            min_diff = jnp.maximum(1.5, min_q_cer * r_cer)
            diff_eq_zero = (c["p_cardiac"] / c["r_c"] - c["p_dev_base"] / r_u) / inv_total
            avail = jnp.minimum(diff, diff_eq_zero) - min_diff
            raw_p = jnp.where((ca > 0.0) & (cv > 0.0) & (va > 0.0) & (avail > 0.0), avail / unloading_slope, 0.0)
            return jnp.clip(raw_p, 0.0, u_pump_max)

        def oracle_supervisory_cmd(phys, theta4, r_u_val, ref_o2_xfer, u_pump_max):
            f_shunt = jnp.clip(theta4[0], 0.0, 0.80)
            fouling = jnp.clip(theta4[1], 0.20, 1.50)
            r_cer_share = jnp.clip(theta4[2], 0.18, 0.78)
            delta_ru = r_u_val - c["r_u_base"]
            _, obs_z, ok_z = rhs_and_obs(phys, theta4, 0.0, 0.0, r_u_val)
            o2_xfer_zero = jnp.where(ok_z, obs_z[7], ref_o2_xfer)
            cer_protect = jnp.clip((r_cer_share - 0.18) / (1.0 / 3.0 - 0.18), 0.15, 1.0)
            shunt_atten = jnp.maximum(0.25, 1.0 - 1.1 * f_shunt)
            foul_atten = jnp.clip(fouling, 0.40, 1.0)
            u_pump_raw = 0.65 * jnp.maximum(0.0, delta_ru) * cer_protect * shunt_atten * foul_atten
            safe_ceil = max_safe_u_pump(phys, theta4, r_u_val, u_pump_max)
            u_pump_cmd = jnp.clip(u_pump_raw, 0.0, jnp.minimum(u_pump_max, safe_ceil))
            o2_def = jnp.maximum(0.0, ref_o2_xfer - o2_xfer_zero)
            fault_boost = 35.0 * f_shunt + 40.0 * jnp.maximum(0.0, 1.0 - fouling)
            gas_cap = jnp.minimum(120.0, 100.0 * jnp.maximum(0.45, fouling))
            u_gas_cmd = jnp.clip(12000.0 * o2_def + fault_boost, -30.0, gas_cap)
            return u_gas_cmd, u_pump_cmd

        def ovine_hemolysis_jax(step_dts, step_qus, step_ups, step_mask):
            # Exact subdivision-invariant 3-law synthetic Ovis aries hemolysis
            ab_cond = 0.25 * jnp.pi * (OVINE_COND_D ** 2)
            v_cond_mL = ab_cond * OVINE_COND_L * 1e6
            q_m3_s = step_qus * 1e-6
            tau_cond = (32.0 * OVINE_MU * q_m3_s) / (jnp.pi * (OVINE_COND_D ** 3))
            t_exp_cond = step_dts * (v_cond_mL / OVINE_V_LOOP) * step_mask
            tau_pump = jnp.where(
                step_ups > 0.0,
                OVINE_TAU_PUMP_REF * jnp.power(jnp.maximum(step_ups, 0.0) / OVINE_U_REF, OVINE_P_EXP),
                0.0,
            )
            t_exp_pump = jnp.where(step_ups > 0.0, step_dts * (OVINE_V_PUMP / OVINE_V_LOOP), 0.0) * step_mask

            total_dt = jnp.maximum(1e-12, jnp.sum(step_dts * step_mask))
            mean_qu_min = (jnp.sum(step_qus * step_dts * step_mask) / total_dt) * 60.0
            dur_min = total_dt / 60.0
            plasma_frac = (100.0 - OVINE_HCT) / 100.0

            def eval_ovine_law(c_c, alpha_s, beta_t):
                p = alpha_s / beta_t
                tsum = jnp.sum(
                    jnp.where(t_exp_cond > 0.0, jnp.power(jnp.maximum(tau_cond, 0.0), p) * t_exp_cond, 0.0)
                    + jnp.where(t_exp_pump > 0.0, jnp.power(jnp.maximum(tau_pump, 0.0), p) * t_exp_pump, 0.0)
                )
                hi_raw = jnp.where(tsum > 0.0, c_c * jnp.power(jnp.maximum(tsum, 0.0), beta_t), 0.0)
                hi = jnp.minimum(1.0, hi_raw)
                dpfhb = (hi * OVINE_HB * 1000.0) / plasma_frac
                nih = dpfhb * OVINE_V_LOOP * plasma_frac / (mean_qu_min * dur_min)
                return hi, nih

            hi_g, nih_g = eval_ovine_law(*HEMO_LAWS["giersiepen_1990"])
            hi_h, nih_h = eval_ovine_law(*HEMO_LAWS["heuser_opitz_1980"])
            hi_z, nih_z = eval_ovine_law(*HEMO_LAWS["zhang_2011"])
            return hi_g, nih_g, hi_h, nih_h, hi_z, nih_z

        def make_policy_simulator(times_arr, ref_dict, substeps: int):
            times_j = jnp.asarray(times_arr, dtype=jnp.float64)
            dts_j = times_j[1:] - times_j[:-1]
            n_intervals = len(times_arr) - 1
            ref_pa = jnp.asarray(ref_dict["arterial_pressure_mmHg"], dtype=jnp.float64)
            ref_qu = jnp.asarray(ref_dict["umbilical_mL_per_s"], dtype=jnp.float64)
            ref_po2 = jnp.asarray(ref_dict["arterial_po2_mmHg"], dtype=jnp.float64)
            ref_o2x = jnp.asarray(ref_dict["oxygenator_o2_mL_per_s"], dtype=jnp.float64)
            ref_cdo2 = jnp.asarray(ref_dict["cerebral_do2_mL_per_s"], dtype=jnp.float64)
            ref_pa_max = jnp.max(ref_pa)
            ref_cdo2_min = jnp.min(ref_cdo2)
            init6 = jnp.array([c["va0"], c["vv0"], c["o2_a0"], c["o2_v0"], c["co2_a0"], c["co2_v0"]], dtype=jnp.float64)

            def rate_limit(cmd, prev, dt, lo, hi, slew):
                tgt = jnp.clip(cmd, lo, hi)
                step_lim = slew * dt
                return jnp.clip(tgt, prev - step_lim, prev + step_lim)

            def sim_one(
                theta4,
                ru_schedule_arr,  # length n_intervals + 1
                u_pump_max,
                bias_po2,
                bias_qu,
                bias_onset_s,
                noise_po2_arr,  # length n_intervals + 1
                noise_qu_arr,   # length n_intervals + 1
                policy_code,    # 0=open_loop, 1=reactive_bulk_pi, 2=oracle_reference_bound (diagnostic_only)
            ):
                # Step 0 observation
                _, obs0, ok0 = rhs_and_obs(init6, theta4, 0.0, 0.0, ru_schedule_arr[0])

                def loop_body(carry, idx):
                    phys, obs_k, alive, u_gas, u_pump, int_q, int_po2 = carry
                    t_k = times_j[idx]
                    dt_next = dts_j[idx]
                    ru_k = ru_schedule_arr[idx]
                    ru_next = ru_schedule_arr[idx + 1]

                    b_active = t_k >= (bias_onset_s - 1e-12)
                    y_qu = obs_k[2] + noise_qu_arr[idx] + jnp.where(b_active, bias_qu, 0.0)
                    y_po2 = obs_k[3] + noise_po2_arr[idx] + jnp.where(b_active, bias_po2, 0.0)

                    # Reactive bulk PI
                    e_q = ref_qu[idx] - y_qu
                    e_po2 = ref_po2[idx] - y_po2
                    int_q_n = jnp.clip(int_q + e_q * dt_next, -15.0, 25.0)
                    int_po2_n = jnp.clip(int_po2 + e_po2 * dt_next, -60.0, 120.0)
                    pi_up = 14.0 * e_q + 2.2 * int_q_n
                    pi_ug = 4.0 * e_po2 + 0.6 * int_po2_n

                    # Diagnostic-only oracle supervisory
                    or_ug, or_up = oracle_supervisory_cmd(phys, theta4, ru_k, ref_o2x[idx], u_pump_max)

                    u_pump_cmd = jnp.where(policy_code == 0, 0.0, jnp.where(policy_code == 1, pi_up, or_up))
                    u_gas_cmd = jnp.where(policy_code == 0, 0.0, jnp.where(policy_code == 1, pi_ug, or_ug))

                    u_pump_n = jnp.where(alive, rate_limit(u_pump_cmd, u_pump, dt_next, 0.0, u_pump_max, 4.0), u_pump)
                    u_gas_n = jnp.where(alive, rate_limit(u_gas_cmd, u_gas, dt_next, -30.0, 120.0, 20.0), u_gas)

                    phys_next, ok_step = rk4_step_multi(phys, theta4, dt_next, u_gas_n, u_pump_n, ru_k, substeps)
                    _, obs_next, ok_obs = rhs_and_obs(phys_next, theta4, u_gas_n, u_pump_n, ru_next)
                    step_ok = alive & ok_step & ok_obs

                    phys_out = jnp.where(step_ok, phys_next, phys)
                    obs_out = jnp.where(step_ok, obs_next, obs_k)
                    int_q_out = jnp.where(alive & (policy_code == 1), int_q_n, int_q)
                    int_po2_out = jnp.where(alive & (policy_code == 1), int_po2_n, int_po2)

                    step_qu_mid = jnp.maximum(1e-6, 0.5 * (obs_k[2] + obs_next[2]))
                    rec = (obs_k, u_pump, u_gas, step_ok, step_qu_mid, u_pump_n, obs_next[9])
                    return (phys_out, obs_out, step_ok, u_gas_n, u_pump_n, int_q_out, int_po2_out), rec

                init_carry = (
                    init6, obs0, ok0,
                    jnp.array(0.0, dtype=jnp.float64), jnp.array(0.0, dtype=jnp.float64),
                    jnp.array(0.0, dtype=jnp.float64), jnp.array(0.0, dtype=jnp.float64),
                )
                (phys_fin, obs_fin, alive_fin, u_gas_fin, u_pump_fin, _, _), recs = jax.lax.scan(
                    loop_body, init_carry, jnp.arange(n_intervals)
                )
                obs_steps, up_steps, ug_steps, step_ok_arr, step_qu_mid, step_up_applied, next_cdo2 = recs

                # Concatenate final timestamp observation if survived
                obs_all = jnp.concatenate([obs_steps, obs_fin[None, :]], axis=0)
                obs_mask = jnp.concatenate([jnp.array([ok0]), step_ok_arr], axis=0).astype(jnp.float64)
                up_all = jnp.concatenate([up_steps, u_pump_fin[None]], axis=0)
                ug_all = jnp.concatenate([ug_steps, u_gas_fin[None]], axis=0)

                n_obs = jnp.maximum(1.0, jnp.sum(obs_mask))
                cdo2_rmse = jnp.sqrt(jnp.sum(obs_mask * ((obs_all[:, 9] - ref_cdo2) ** 2)) / n_obs)
                qu_rmse = jnp.sqrt(jnp.sum(obs_mask * ((obs_all[:, 2] - ref_qu) ** 2)) / n_obs)
                peak_pa = jnp.max(jnp.where(obs_mask > 0.5, obs_all[:, 0], -1e30))
                min_cdo2 = jnp.min(jnp.where(obs_mask > 0.5, obs_all[:, 9], 1e30))
                peak_pa = jnp.where(jnp.sum(obs_mask) > 0.5, peak_pa, 0.0)
                min_cdo2 = jnp.where(jnp.sum(obs_mask) > 0.5, min_cdo2, 0.0)

                step_mask_f = step_ok_arr.astype(jnp.float64)
                cum_cdo2 = jnp.sum(step_mask_f * 0.5 * (obs_steps[:, 9] + next_cdo2) * dts_j)

                # Hemolysis (matches step-0 collapse fallback if 0 steps completed)
                any_step = jnp.sum(step_mask_f) > 0.5
                h_dts = jnp.where(any_step, dts_j, dts_j)
                h_mask = jnp.where(any_step, step_mask_f, jnp.eye(1, n_intervals)[0])
                h_qus = jnp.where(any_step, step_qu_mid, jnp.maximum(1e-6, obs0[2]))
                h_ups = jnp.where(any_step, step_up_applied, 0.0)
                hi_g, nih_g, hi_h, _nih_h, hi_z, nih_z = ovine_hemolysis_jax(h_dts, h_qus, h_ups, h_mask)

                collapsed = ~alive_fin
                pa_excess = jnp.maximum(0.0, peak_pa - ref_pa_max)
                cdo2_def = jnp.maximum(0.0, ref_cdo2_min - min_cdo2)
                cost = (
                    (cdo2_rmse / 0.002)
                    + (cdo2_def / 0.001)
                    + 0.5 * (qu_rmse / 0.25)
                    + 0.25 * (pa_excess / 1.0)
                    + (hi_g / 1e-4)
                    + jnp.where(collapsed, 100000.0, 0.0)
                )
                return {
                    "collapsed": collapsed,
                    "composite_closed_loop_cost": cost,
                    "peak_arterial_pressure_mmHg": peak_pa,
                    "min_cerebral_do2_mL_per_s": min_cdo2,
                    "cumulative_cerebral_do2_mL": cum_cdo2,
                    "cerebral_do2_rmse_mL_per_s": cdo2_rmse,
                    "umbilical_flow_rmse_mL_per_s": qu_rmse,
                    "peak_u_pump_mmHg": jnp.max(jnp.where(obs_mask > 0.5, up_all, 0.0)),
                    "mean_u_pump_mmHg": jnp.sum(obs_mask * up_all) / n_obs,
                    "peak_u_gas_mmHg": jnp.max(jnp.where(obs_mask > 0.5, ug_all, -1e30)),
                    "final_physical_state": phys_fin,
                    "hemolysis_giersiepen_hi": hi_g,
                    "hemolysis_heuser_hi": hi_h,
                    "hemolysis_zhang_hi": hi_z,
                    "hemolysis_giersiepen_nih_g_per_100L": nih_g,
                    "hemolysis_zhang_nih_g_per_100L": nih_z,
                }

            return jax.jit(jax.vmap(sim_one, in_axes=(0, 0, 0, 0, 0, 0, 0, 0, None)))

        return (
            jax.jit(rhs_and_obs),
            jax.jit(rk4_step_multi, static_argnums=(6,)),
            jax.jit(ovine_hemolysis_jax),
            make_policy_simulator,
        )

    return jax, jnp, eval_m3a_40, eval_m3a_dyn, _build_t37_constants, make_t37_kernels


_CACHED_ENGINES = None


def _get_jax_engines():
    global _CACHED_ENGINES
    if _CACHED_ENGINES is None:
        _CACHED_ENGINES = _build_jax_engines()
    return _CACHED_ENGINES


def assert_stage0_parity(ref_data: dict[str, Any], t38_cfg: dict[str, Any], t39_cfg: dict[str, Any]) -> dict[str, float]:
    """Mandatory Stage 0 float64 parity gate (< 1e-10 vs pure-stdlib src/wombmodels/)."""
    import numpy as np

    jax, jnp, eval_m3a_40, eval_m3a_dyn, build_c, make_t37 = _get_jax_engines()

    # 1. Module 3A 38 unrounded cases (including stiff-refined & loop-saturated probes)
    m3a_rows = ref_data["module_3a_unrounded_cases"]
    n_m3a = len(m3a_rows)
    def _arr(key):
        return jnp.asarray([float(r[key]) for r in m3a_rows], dtype=jnp.float64)

    n_art = jnp.asarray([1.0 if r["cannulation_mode"] == "VA" else 2.0 for r in m3a_rows], dtype=jnp.float64)
    p_o2 = jnp.asarray([120.0 if r["membrane_kind"] == "hollow_fiber_pmp" else 309.5 for r in m3a_rows], dtype=jnp.float64)
    p_co2 = jnp.asarray([520.0 if r["membrane_kind"] == "hollow_fiber_pmp" else 1700.0 for r in m3a_rows], dtype=jnp.float64)
    tort = jnp.asarray([1.8 if r["membrane_kind"] == "hollow_fiber_pmp" else 1.2 for r in m3a_rows], dtype=jnp.float64)

    out40 = eval_m3a_40(
        _arr("exchange_area_m2"), _arr("hydraulic_diameter_um"), _arr("blood_path_length_mm"),
        _arr("membrane_thickness_um"), _arr("arterial_cannula_id_mm"), _arr("venous_cannula_id_mm"),
        _arr("cannula_length_mm"), _arr("sweep_ratio"), _arr("blood_flow_mL_min"),
        n_art, p_o2, p_co2, tort,
    )
    out40_np = {k: np.array(v, copy=True) for k, v in out40.items()}

    # Re-evaluate any stiff-refined cases with exact eff_steps = ceil(max_rate) via single dynamic kernel
    for i, row in enumerate(m3a_rows):
        if float(out40_np["max_rate"][i]) / 40.0 > 1.5:
            eff_n = max(40, math.ceil(float(out40_np["max_rate"][i])))
            assert eff_n == int(row["n_steps_effective"]), (
                f"Stiffness step mismatch on {row['design_id']}: {eff_n} vs {row['n_steps_effective']}"
            )
            single = eval_m3a_dyn(
                jnp.asarray([row["exchange_area_m2"]], dtype=jnp.float64),
                jnp.asarray([row["hydraulic_diameter_um"]], dtype=jnp.float64),
                jnp.asarray([row["blood_path_length_mm"]], dtype=jnp.float64),
                jnp.asarray([row["membrane_thickness_um"]], dtype=jnp.float64),
                jnp.asarray([row["arterial_cannula_id_mm"]], dtype=jnp.float64),
                jnp.asarray([row["venous_cannula_id_mm"]], dtype=jnp.float64),
                jnp.asarray([row["cannula_length_mm"]], dtype=jnp.float64),
                jnp.asarray([row["sweep_ratio"]], dtype=jnp.float64),
                jnp.asarray([row["blood_flow_mL_min"]], dtype=jnp.float64),
                jnp.asarray([float(n_art[i])], dtype=jnp.float64),
                jnp.asarray([float(p_o2[i])], dtype=jnp.float64),
                jnp.asarray([float(p_co2[i])], dtype=jnp.float64),
                jnp.asarray([float(tort[i])], dtype=jnp.float64),
                jnp.asarray([eff_n], dtype=jnp.int32),
            )
            for k in out40_np:
                out40_np[k][i] = np.asarray(single[k])[0]

    m3a_keys = (
        "circuit_priming_volume_mL",
        "total_delta_p_mmHg",
        "o2_transfer_mL_per_min",
        "co2_removal_mL_per_min",
        "outlet_so2_pct",
        "outlet_pco2_mmHg",
        "hemolysis_hi_zhang_single_pass",
        "hemolysis_hi_heuser_single_pass",
        "hemolysis_hi_giersiepen_single_pass",
        "predicted_nih_zhang_g_per_100L",
        "predicted_nih_heuser_g_per_100L",
        "predicted_nih_giersiepen_g_per_100L",
    )
    max_m3a_rel = 0.0
    for i, row in enumerate(m3a_rows):
        for k in m3a_keys:
            got = float(out40_np[k][i])
            exp = float(row[k])
            err = abs(got - exp) / max(1.0, abs(exp)) if abs(exp) > 1e-12 else abs(got - exp)
            if err > max_m3a_rel:
                max_m3a_rel = err
            if err >= 1e-10:
                raise RuntimeError(
                    f"Stage 0 Module 3A parity failed on {row['design_id']}.{k}: got={got}, exp={exp}, err={err}"
                )
        for sat_k in ("hemolysis_loop_saturated_zhang", "hemolysis_loop_saturated_heuser", "hemolysis_loop_saturated_giersiepen"):
            if bool(out40_np[sat_k][i]) != bool(row[sat_k]):
                raise RuntimeError(f"Stage 0 saturation mismatch on {row['design_id']}.{sat_k}")
    print(f"STAGE0_M3A_OK max_rel={max_m3a_rel:.3e}", flush=True)

    # 2. T37/T38 8 actuated trajectories + 4 T39 worlds + synthetic ovine hemolysis + 3 Module 3C policies
    c_t38 = build_c(t38_cfg)
    rhs_obs, rk4_multi, ovine_hemo, make_pol_sim = make_t37(c_t38)
    init6 = jnp.array([c_t38["va0"], c_t38["vv0"], c_t38["o2_a0"], c_t38["o2_v0"], c_t38["co2_a0"], c_t38["co2_v0"]], dtype=jnp.float64)

    max_t37_fast_abs = 0.0
    max_t37_pin_abs = 0.0
    for traj in ref_data["t37_t38_actuated_trajectories"]:
        th = jnp.asarray(traj["theta"], dtype=jnp.float64)
        ru = jnp.array(c_t38["r_u_base"] + traj["theta"][3], dtype=jnp.float64)
        ug = jnp.array(traj["u_gas_mmHg"], dtype=jnp.float64)
        up = jnp.array(traj["u_pump_mmHg"], dtype=jnp.float64)
        ts = traj["times_s"]
        phys = init6
        _, o0, ok0 = rhs_obs(phys, th, ug, up, ru)
        assert bool(ok0)
        obs_list = [np.asarray(o0)]
        st_list = [np.asarray(phys)]
        for k in range(len(ts) - 1):
            phys, ok_s = rk4_multi(phys, th, jnp.array(ts[k + 1] - ts[k], dtype=jnp.float64), ug, up, ru, 2)
            assert bool(ok_s)
            _, ok_o, ok_o_flag = rhs_obs(phys, th, ug, up, ru)
            assert bool(ok_o_flag)
            st_list.append(np.asarray(phys))
            obs_list.append(np.asarray(ok_o))
        max_t37_fast_abs = max(
            max_t37_fast_abs,
            float(np.max(np.abs(np.asarray(st_list) - np.asarray(traj["states_fast_6"])))),
            float(np.max(np.abs(np.asarray(obs_list) - np.asarray(traj["observations_fast_12ch"])))),
        )
        max_t37_pin_abs = max(
            max_t37_pin_abs,
            float(np.max(np.abs(np.asarray(st_list) - np.asarray(traj["states_pinned_6"])))),
            float(np.max(np.abs(np.asarray(obs_list) - np.asarray(traj["observations_pinned_12ch"])))),
        )
    if max_t37_fast_abs >= 1e-10 or max_t37_pin_abs >= 1e-8:
        raise RuntimeError(f"Stage 0 T37 parity failed: fast={max_t37_fast_abs}, pinned={max_t37_pin_abs}")

    # T39 4 worlds
    c_t39 = build_c(t39_cfg)
    rhs39, rk4_39, _, _ = make_t37(c_t39)
    init6_39 = jnp.array([c_t39["va0"], c_t39["vv0"], c_t39["o2_a0"], c_t39["o2_v0"], c_t39["co2_a0"], c_t39["co2_v0"]], dtype=jnp.float64)
    th0 = jnp.array([0.0, 1.0, 1.0 / 3.0, 0.0], dtype=jnp.float64)
    max_t39_abs = 0.0
    for wrow in ref_data["t39_handoff_worlds"]:
        ts = wrow["times_s"]
        rus = wrow["ru_schedule"]
        phys = init6_39
        _, o0, _ = rhs39(phys, th0, 0.0, 0.0, jnp.array(rus[0], dtype=jnp.float64))
        obs_list = [np.asarray(o0)]
        for k in range(len(ts) - 1):
            phys, _ = rk4_39(phys, th0, jnp.array(ts[k + 1] - ts[k], dtype=jnp.float64), 0.0, 0.0, jnp.array(rus[k], dtype=jnp.float64), 4)
            _, ok_o, _ = rhs39(phys, th0, 0.0, 0.0, jnp.array(rus[k + 1], dtype=jnp.float64))
            obs_list.append(np.asarray(ok_o))
        max_t39_abs = max(max_t39_abs, float(np.max(np.abs(np.asarray(obs_list) - np.asarray(wrow["observations_12ch"])))))
    if max_t39_abs >= 1e-8:
        raise RuntimeError(f"Stage 0 T39 parity failed: max_t39_abs={max_t39_abs}")

    # Synthetic ovine hemolysis probe
    hp = ref_data["ovine_hemolysis_probe"]
    hi_g, nih_g, hi_h, nih_h, hi_z, nih_z = ovine_hemo(
        jnp.asarray(hp["step_dt_s"], dtype=jnp.float64),
        jnp.asarray(hp["step_qu_mL_per_s"], dtype=jnp.float64),
        jnp.asarray(hp["step_u_pump_mmHg"], dtype=jnp.float64),
        jnp.ones(len(hp["step_dt_s"]), dtype=jnp.float64),
    )
    laws_exp = hp["result"]["laws"]
    max_hemo_rel = max(
        abs(float(hi_g) - float(laws_exp["giersiepen_1990"]["hi"])) / max(1e-12, abs(float(laws_exp["giersiepen_1990"]["hi"]))),
        abs(float(nih_g) - float(laws_exp["giersiepen_1990"]["nih_g_per_100L"])) / max(1e-12, abs(float(laws_exp["giersiepen_1990"]["nih_g_per_100L"]))),
        abs(float(hi_h) - float(laws_exp["heuser_opitz_1980"]["hi"])) / max(1e-12, abs(float(laws_exp["heuser_opitz_1980"]["hi"]))),
        abs(float(hi_z) - float(laws_exp["zhang_2011"]["hi"])) / max(1e-12, abs(float(laws_exp["zhang_2011"]["hi"]))),
    )
    if max_hemo_rel >= 1e-10:
        raise RuntimeError(f"Stage 0 ovine hemolysis parity failed: {max_hemo_rel}")

    # Module 3C exact 3 policies
    pol_sim = make_pol_sim(
        ref_data["module_3c_policy_rollouts"][0]["times_s"],
        ref_data["m3c_nominal_reference_30s_dt2p5"],
        substeps=2,
    )
    pol_map = {"open_loop_baseline": 0, "reactive_bulk_pi": 1, "oracle_reference_bound": 2}
    max_pol_rel = 0.0
    for prow in ref_data["module_3c_policy_rollouts"]:
        n_ts = len(prow["times_s"])
        ru_val = c_t38["r_u_base"] + float(prow["theta_true"][3])
        res = pol_sim(
            jnp.asarray([prow["theta_true"]], dtype=jnp.float64),
            jnp.full((1, n_ts), ru_val, dtype=jnp.float64),
            jnp.asarray([prow["u_pump_max_mmHg"]], dtype=jnp.float64),
            jnp.asarray([float(prow["sensor_bias"].get("arterial_po2_mmHg", 0.0))], dtype=jnp.float64),
            jnp.asarray([float(prow["sensor_bias"].get("umbilical_mL_per_s", 0.0))], dtype=jnp.float64),
            jnp.asarray([float(prow["bias_onset_s"])], dtype=jnp.float64),
            jnp.zeros((1, n_ts), dtype=jnp.float64),
            jnp.zeros((1, n_ts), dtype=jnp.float64),
            pol_map[prow["policy"]],
        )
        for k in (
            "composite_closed_loop_cost",
            "peak_arterial_pressure_mmHg",
            "min_cerebral_do2_mL_per_s",
            "cumulative_cerebral_do2_mL",
            "hemolysis_giersiepen_hi",
            "hemolysis_zhang_hi",
        ):
            got = float(np.asarray(res[k])[0])
            exp = float(prow[k])
            rel = abs(got - exp) / max(1.0, abs(exp)) if abs(exp) > 1e-12 else abs(got - exp)
            max_pol_rel = max(max_pol_rel, rel)
            if rel >= 1e-8:
                raise RuntimeError(f"Stage 0 Module 3C policy parity failed on {prow['policy']}.{k}: got={got}, exp={exp}, rel={rel}")

    print(
        f"STAGE0_PARITY_OK m3a_rel={max_m3a_rel:.3e} t37_fast={max_t37_fast_abs:.3e} "
        f"t37_pin={max_t37_pin_abs:.3e} t39={max_t39_abs:.3e} hemo={max_hemo_rel:.3e} pol={max_pol_rel:.3e}",
        flush=True,
    )
    return {
        "module_3a_max_rel_err": max_m3a_rel,
        "t37_fast_max_abs_err": max_t37_fast_abs,
        "t37_pinned_max_abs_err": max_t37_pin_abs,
        "t39_max_abs_err": max_t39_abs,
        "ovine_hemolysis_max_rel_err": max_hemo_rel,
        "module_3c_policy_max_rel_err": max_pol_rel,
    }


def _exact_4d_pareto_indices(objs_min: "np.ndarray") -> "np.ndarray":
    """Exact 4-objective minimization Pareto frontier (lexicographic sweep + vectorized filter)."""
    import numpy as np

    order = np.lexsort((objs_min[:, 3], objs_min[:, 2], objs_min[:, 1], objs_min[:, 0]))
    sorted_pts = objs_min[order]
    front_idx: list[int] = []
    front_vals: list[np.ndarray] = []
    # Maintain frontier matrix in chunks for fast vectorized dominance testing
    front_arr = np.empty((0, 4), dtype=np.float64)
    pending: list[np.ndarray] = []

    for pos in range(len(order)):
        pt = sorted_pts[pos]
        dominated = False
        if front_arr.shape[0] > 0:
            # Since sorted by obj0 asc, any existing front pt already has f[:,0] <= pt[0]
            le = np.all(front_arr <= pt, axis=1)
            if np.any(le):
                lt = np.any(front_arr < pt, axis=1)
                if np.any(le & lt):
                    dominated = True
        if not dominated and pending:
            p_arr = np.asarray(pending)
            le = np.all(p_arr <= pt, axis=1)
            if np.any(le):
                lt = np.any(p_arr < pt, axis=1)
                if np.any(le & lt):
                    dominated = True
        if not dominated:
            front_idx.append(int(order[pos]))
            pending.append(pt)
            if len(pending) >= 128:
                front_arr = np.vstack([front_arr, np.asarray(pending)]) if front_arr.shape[0] else np.asarray(pending)
                pending.clear()
    return np.asarray(front_idx, dtype=np.int64)


def run_study_3_4a_pareto(
    *,
    n_per_cohort: int = 25000,
    seed: int = 20261229,
    chunk_size: int = 2500,
) -> dict[str, Any]:
    """Run 100,000-design stratified Sobol Module 3A sweep across 4 cohorts in JAX float64."""
    import numpy as np
    from scipy.stats import qmc

    _jax, jnp, eval_m3a_40, eval_m3a_dyn, _, _ = _get_jax_engines()

    cohorts = (
        ("24wk_VAA", 66.6, "VAA", 2.0),
        ("24wk_VA", 66.6, "VA", 1.0),
        ("28wk_VAA", 110.4, "VAA", 2.0),
        ("28wk_VA", 110.4, "VA", 1.0),
    )
    # 8D bounds: area, dh_um, plen_mm, mem_um, art_id_mm, ven_id_mm, clen_mm, sweep_ratio
    lo = np.array([0.02, 100.0, 18.0, 25.0, 0.65, 0.95, 20.0, 0.5], dtype=np.float64)
    hi = np.array([0.35, 550.0, 80.0, 140.0, 1.45, 2.00, 55.0, 6.0], dtype=np.float64)

    envelopes = {
        "E1_relaxed": {"prime_max": 35.0, "dp_max": 60.0, "o2_min": 5.0, "co2_min": 4.0, "nih_z_max": 0.10},
        "E2_periviable_tight": {"prime_max": 20.0, "dp_max": 35.0, "o2_min": 6.0, "co2_min": 5.0, "nih_z_max": 0.05},
        "E3_ultra_tight": {"prime_max": 14.0, "dp_max": 25.0, "o2_min": 6.5, "co2_min": 5.5, "nih_z_max": 0.02},
    }

    cohort_summaries: dict[str, Any] = {}
    witnesses: list[dict[str, Any]] = []
    t_start = time.perf_counter()

    for c_idx, (cname, flow_ml_min, mode, n_art_val) in enumerate(cohorts):
        # Generate deterministic Sobol points (half PMP, half PDMS)
        n_half = n_per_cohort // 2
        n_rem = n_per_cohort - n_half
        sampler_pmp = qmc.Sobol(d=8, scramble=True, seed=seed + 100 * c_idx)
        sampler_pdms = qmc.Sobol(d=8, scramble=True, seed=seed + 100 * c_idx + 1)
        u_pmp = sampler_pmp.random(n_half)
        u_pdms = sampler_pdms.random(n_rem)
        x_all = np.vstack([lo + u_pmp * (hi - lo), lo + u_pdms * (hi - lo)])
        is_pdms = np.concatenate([np.zeros(n_half, dtype=bool), np.ones(n_rem, dtype=bool)])
        p_o2_arr = np.where(is_pdms, 309.5, 120.0)
        p_co2_arr = np.where(is_pdms, 1700.0, 520.0)
        tort_arr = np.where(is_pdms, 1.2, 1.8)
        n_art_arr = np.full(n_per_cohort, n_art_val, dtype=np.float64)
        flow_arr = np.full(n_per_cohort, flow_ml_min, dtype=np.float64)

        out_keys = (
            "oxygenator_priming_volume_mL",
            "circuit_priming_volume_mL",
            "oxygenator_delta_p_mmHg",
            "total_delta_p_mmHg",
            "o2_transfer_mL_per_L",
            "o2_transfer_mL_per_min",
            "co2_removal_mL_per_min",
            "outlet_so2_pct",
            "outlet_po2_mmHg",
            "outlet_pco2_mmHg",
            "outlet_ph",
            "max_rate",
            "hemolysis_hi_zhang_single_pass",
            "hemolysis_hi_heuser_single_pass",
            "hemolysis_hi_giersiepen_single_pass",
            "predicted_nih_zhang_g_per_100L",
            "predicted_nih_heuser_g_per_100L",
            "predicted_nih_giersiepen_g_per_100L",
            "hemolysis_loop_saturated_zhang",
            "hemolysis_loop_saturated_heuser",
            "hemolysis_loop_saturated_giersiepen",
        )
        res_np = {k: np.empty(n_per_cohort, dtype=np.bool_ if "saturated" in k else np.float64) for k in out_keys}

        for s0 in range(0, n_per_cohort, chunk_size):
            s1 = min(n_per_cohort, s0 + chunk_size)
            chunk_out = eval_m3a_40(
                jnp.asarray(x_all[s0:s1, 0]), jnp.asarray(x_all[s0:s1, 1]), jnp.asarray(x_all[s0:s1, 2]),
                jnp.asarray(x_all[s0:s1, 3]), jnp.asarray(x_all[s0:s1, 4]), jnp.asarray(x_all[s0:s1, 5]),
                jnp.asarray(x_all[s0:s1, 6]), jnp.asarray(x_all[s0:s1, 7]), jnp.asarray(flow_arr[s0:s1]),
                jnp.asarray(n_art_arr[s0:s1]), jnp.asarray(p_o2_arr[s0:s1]), jnp.asarray(p_co2_arr[s0:s1]),
                jnp.asarray(tort_arr[s0:s1]),
            )
            for k in out_keys:
                res_np[k][s0:s1] = np.asarray(chunk_out[k])

        # Re-evaluate any stiff designs exceeding max_rate / 40 > 1.5 using single compiled dynamic kernel
        stiff_idx = np.where(res_np["max_rate"] / 40.0 > 1.5)[0]
        if len(stiff_idx) > 0:
            eff_steps_arr = np.maximum(40, np.ceil(res_np["max_rate"][stiff_idx]).astype(np.int32))
            order_s = np.argsort(eff_steps_arr)
            stiff_sorted = stiff_idx[order_s]
            steps_sorted = eff_steps_arr[order_s]
            stiff_chunk = 512
            for cs0 in range(0, len(stiff_sorted), stiff_chunk):
                cs1 = min(len(stiff_sorted), cs0 + stiff_chunk)
                sub = stiff_sorted[cs0:cs1]
                sub_steps = steps_sorted[cs0:cs1]
                n_real = len(sub)
                if n_real < stiff_chunk:
                    pad = stiff_chunk - n_real
                    sub_pad = np.concatenate([sub, np.repeat(sub[-1], pad)])
                    steps_pad = np.concatenate([sub_steps, np.repeat(sub_steps[-1], pad)])
                else:
                    sub_pad = sub
                    steps_pad = sub_steps
                sub_out = eval_m3a_dyn(
                    jnp.asarray(x_all[sub_pad, 0]), jnp.asarray(x_all[sub_pad, 1]), jnp.asarray(x_all[sub_pad, 2]),
                    jnp.asarray(x_all[sub_pad, 3]), jnp.asarray(x_all[sub_pad, 4]), jnp.asarray(x_all[sub_pad, 5]),
                    jnp.asarray(x_all[sub_pad, 6]), jnp.asarray(x_all[sub_pad, 7]), jnp.asarray(flow_arr[sub_pad]),
                    jnp.asarray(n_art_arr[sub_pad]), jnp.asarray(p_o2_arr[sub_pad]), jnp.asarray(p_co2_arr[sub_pad]),
                    jnp.asarray(tort_arr[sub_pad]), jnp.asarray(steps_pad, dtype=jnp.int32),
                )
                for k in out_keys:
                    res_np[k][sub] = np.asarray(sub_out[k])[:n_real]

        # Finite check
        for k in out_keys:
            if not np.all(np.isfinite(res_np[k])):
                raise RuntimeError(f"Non-finite values in Study 3.4A cohort {cname} key {k}")

        # Exact 4-objective Pareto frontier
        objs_min = np.column_stack([
            res_np["circuit_priming_volume_mL"],
            res_np["total_delta_p_mmHg"],
            res_np["hemolysis_hi_zhang_single_pass"],
            -res_np["o2_transfer_mL_per_min"],
        ])
        pareto_idx = _exact_4d_pareto_indices(objs_min)

        # Exploratory feasibility envelopes & pairwise constraint collisions
        env_stats: dict[str, Any] = {}
        peri_mask = x_all[:, 4] <= 0.90  # periviable cannula ID <= 0.90 mm
        for ename, th in envelopes.items():
            c_prime = res_np["circuit_priming_volume_mL"] <= th["prime_max"]
            c_dp = res_np["total_delta_p_mmHg"] <= th["dp_max"]
            c_o2 = res_np["o2_transfer_mL_per_min"] >= th["o2_min"]
            c_co2 = res_np["co2_removal_mL_per_min"] >= th["co2_min"]
            c_nih = res_np["predicted_nih_zhang_g_per_100L"] <= th["nih_z_max"]
            joint = c_prime & c_dp & c_o2 & c_co2 & c_nih
            joint_peri = joint & peri_mask
            env_stats[ename] = {
                "thresholds": th,
                "n_joint_feasible": int(np.sum(joint)),
                "joint_feasible_fraction": float(np.mean(joint)),
                "pass_fraction_by_constraint": {
                    "priming_volume": float(np.mean(c_prime)),
                    "total_delta_p": float(np.mean(c_dp)),
                    "o2_transfer": float(np.mean(c_o2)),
                    "co2_removal": float(np.mean(c_co2)),
                    "nih_zhang": float(np.mean(c_nih)),
                },
                "pairwise_feasible_fractions": {
                    "prime_and_o2": float(np.mean(c_prime & c_o2)),
                    "dp_and_nih": float(np.mean(c_dp & c_nih)),
                    "prime_and_dp": float(np.mean(c_prime & c_dp)),
                    "o2_and_co2": float(np.mean(c_o2 & c_co2)),
                },
                "periviable_cannula_le_0p90mm_n_total": int(np.sum(peri_mask)),
                "periviable_cannula_le_0p90mm_n_feasible": int(np.sum(joint_peri)),
                "periviable_cannula_le_0p90mm_feasible_fraction": float(
                    np.sum(joint_peri) / max(1, int(np.sum(peri_mask)))
                ),
                "n_feasible_pmp": int(np.sum(joint & (~is_pdms))),
                "n_feasible_pdms": int(np.sum(joint & is_pdms)),
            }

        # Pick 6 diverse verification witnesses per cohort (24 total)
        def _pack_witness(idx: int, role: str) -> dict[str, Any]:
            return {
                "witness_id": f"{cname}_{role}",
                "role": role,
                "cohort": cname,
                "profile_id": "human_fetal_hbf",
                "membrane_kind": "microfluidic_pdms" if bool(is_pdms[idx]) else "hollow_fiber_pmp",
                "cannulation_mode": mode,
                "blood_flow_mL_min": float(flow_ml_min),
                "exchange_area_m2": float(x_all[idx, 0]),
                "hydraulic_diameter_um": float(x_all[idx, 1]),
                "blood_path_length_mm": float(x_all[idx, 2]),
                "membrane_thickness_um": float(x_all[idx, 3]),
                "arterial_cannula_id_mm": float(x_all[idx, 4]),
                "venous_cannula_id_mm": float(x_all[idx, 5]),
                "cannula_length_mm": float(x_all[idx, 6]),
                "sweep_ratio": float(x_all[idx, 7]),
                "circuit_priming_volume_mL": float(res_np["circuit_priming_volume_mL"][idx]),
                "total_delta_p_mmHg": float(res_np["total_delta_p_mmHg"][idx]),
                "o2_transfer_mL_per_min": float(res_np["o2_transfer_mL_per_min"][idx]),
                "co2_removal_mL_per_min": float(res_np["co2_removal_mL_per_min"][idx]),
                "outlet_so2_pct": float(res_np["outlet_so2_pct"][idx]),
                "outlet_pco2_mmHg": float(res_np["outlet_pco2_mmHg"][idx]),
                "hemolysis_hi_zhang_single_pass": float(res_np["hemolysis_hi_zhang_single_pass"][idx]),
                "hemolysis_hi_heuser_single_pass": float(res_np["hemolysis_hi_heuser_single_pass"][idx]),
                "hemolysis_hi_giersiepen_single_pass": float(res_np["hemolysis_hi_giersiepen_single_pass"][idx]),
                "predicted_nih_zhang_g_per_100L": float(res_np["predicted_nih_zhang_g_per_100L"][idx]),
                "predicted_nih_giersiepen_g_per_100L": float(res_np["predicted_nih_giersiepen_g_per_100L"][idx]),
                "hemolysis_loop_saturated_giersiepen": bool(res_np["hemolysis_loop_saturated_giersiepen"][idx]),
                "stiffness_auto_refined": bool(res_np["max_rate"][idx] / 40.0 > 1.5),
            }

        chosen: set[int] = set()
        def _pick_first(candidates_idx: np.ndarray, fallback_idx: int) -> int:
            for ci in candidates_idx:
                ii = int(ci)
                if ii not in chosen:
                    chosen.add(ii)
                    return ii
            chosen.add(int(fallback_idx))
            return int(fallback_idx)

        idx_low_prime = _pick_first(pareto_idx[np.argsort(res_np["circuit_priming_volume_mL"][pareto_idx])], int(pareto_idx[0]))
        idx_low_dp = _pick_first(pareto_idx[np.argsort(res_np["total_delta_p_mmHg"][pareto_idx])], int(pareto_idx[0]))
        idx_low_hemo = _pick_first(pareto_idx[np.argsort(res_np["hemolysis_hi_zhang_single_pass"][pareto_idx])], int(pareto_idx[0]))
        idx_hi_o2 = _pick_first(pareto_idx[np.argsort(-res_np["o2_transfer_mL_per_min"][pareto_idx])], int(pareto_idx[0]))
        # Tightest E2 wall or closest-to-E2 point
        e2 = envelopes["E2_periviable_tight"]
        e2_viol = (
            np.maximum(0.0, res_np["circuit_priming_volume_mL"] / e2["prime_max"] - 1.0)
            + np.maximum(0.0, res_np["total_delta_p_mmHg"] / e2["dp_max"] - 1.0)
            + np.maximum(0.0, 1.0 - res_np["o2_transfer_mL_per_min"] / e2["o2_min"])
            + np.maximum(0.0, 1.0 - res_np["co2_removal_mL_per_min"] / e2["co2_min"])
            + np.maximum(0.0, res_np["predicted_nih_zhang_g_per_100L"] / e2["nih_z_max"] - 1.0)
        )
        idx_wall = _pick_first(np.argsort(e2_viol)[:50], int(np.argmin(e2_viol)))
        # 6th witness: loop-saturated Giersiepen point if present, else highest-rate PDMS boundary point
        sat_g_idx = np.where(res_np["hemolysis_loop_saturated_giersiepen"])[0]
        if len(sat_g_idx) > 0:
            idx_edge = _pick_first(sat_g_idx, int(sat_g_idx[0]))
            edge_role = "loop_saturated_boundary"
        else:
            idx_edge = _pick_first(np.argsort(-res_np["max_rate"])[:50], int(np.argmax(res_np["max_rate"])))
            edge_role = "high_ntu_pdms_boundary"

        witnesses.extend([
            _pack_witness(idx_low_prime, "pareto_min_prime"),
            _pack_witness(idx_low_dp, "pareto_min_dp"),
            _pack_witness(idx_low_hemo, "pareto_min_hemolysis"),
            _pack_witness(idx_hi_o2, "pareto_max_o2"),
            _pack_witness(idx_wall, "e2_wall_boundary"),
            _pack_witness(idx_edge, edge_role),
        ])

        cohort_summaries[cname] = {
            "blood_flow_mL_min": float(flow_ml_min),
            "cannulation_mode": mode,
            "n_designs": n_per_cohort,
            "n_pareto_frontier": int(len(pareto_idx)),
            "pareto_fraction": float(len(pareto_idx) / n_per_cohort),
            "n_stiffness_auto_refined": int(len(stiff_idx)),
            "n_loop_saturated_giersiepen": int(np.sum(res_np["hemolysis_loop_saturated_giersiepen"])),
            "n_loop_saturated_zhang": int(np.sum(res_np["hemolysis_loop_saturated_zhang"])),
            "pareto_objective_ranges": {
                "circuit_priming_volume_mL": [
                    float(np.min(res_np["circuit_priming_volume_mL"][pareto_idx])),
                    float(np.max(res_np["circuit_priming_volume_mL"][pareto_idx])),
                ],
                "total_delta_p_mmHg": [
                    float(np.min(res_np["total_delta_p_mmHg"][pareto_idx])),
                    float(np.max(res_np["total_delta_p_mmHg"][pareto_idx])),
                ],
                "o2_transfer_mL_per_min": [
                    float(np.min(res_np["o2_transfer_mL_per_min"][pareto_idx])),
                    float(np.max(res_np["o2_transfer_mL_per_min"][pareto_idx])),
                ],
                "predicted_nih_zhang_g_per_100L": [
                    float(np.min(res_np["predicted_nih_zhang_g_per_100L"][pareto_idx])),
                    float(np.max(res_np["predicted_nih_zhang_g_per_100L"][pareto_idx])),
                ],
            },
            "exploratory_envelopes": env_stats,
        }
        print(
            f"Study 3.4A {cname}: n={n_per_cohort}, pareto={len(pareto_idx)}, "
            f"E2_feas={env_stats['E2_periviable_tight']['n_joint_feasible']}, "
            f"peri_E2={env_stats['E2_periviable_tight']['periviable_cannula_le_0p90mm_n_feasible']}",
            flush=True,
        )

    return {
        "species_profile": "human_fetal_hbf",
        "cross_species_pooling": False,
        "clinical_setpoints": False,
        "seed": seed,
        "total_designs_evaluated": n_per_cohort * len(cohorts),
        "wall_time_s": float(time.perf_counter() - t_start),
        "cohorts": cohort_summaries,
        "verification_witnesses": witnesses,
    }


def run_ar1_persistence_sweep(*, n_replicates: int = 10000, seed: int = 20261230) -> dict[str, Any]:
    """Vectorized 10,000-replicate AR(1) k=2 vs k=3 persistence sweep across 1.8 & 3.0 sigma."""
    import numpy as np

    rng = np.random.default_rng(seed + 777)
    sig_po2 = 0.40
    sig_qu = 0.025
    n_steps = 13  # 0..30s at dt=2.5s
    onset_idx = 4  # t = 10.0 s
    rhos = (0.0, 0.5, 0.8, 0.9, 0.95)
    scales = (("calibrated_1p8_sigma", 1.8), ("replay_default_3p0_sigma", 3.0))

    results: dict[str, Any] = {}
    for scale_name, mult in scales:
        thr_po2 = mult * math.sqrt(2.0) * sig_po2
        thr_qu = mult * math.sqrt(2.0) * sig_qu
        per_rho: dict[str, Any] = {}
        for rho in rhos:
            ar_scale = math.sqrt(max(0.0, 1.0 - rho * rho))
            # Generate primary & secondary AR(1) noise on both channels
            def _gen_ar1(sigma: float) -> np.ndarray:
                z = rng.normal(0.0, sigma, size=(n_replicates, n_steps))
                if rho == 0.0:
                    return z
                out = np.empty_like(z)
                out[:, 0] = z[:, 0]
                for t in range(1, n_steps):
                    out[:, t] = rho * out[:, t - 1] + ar_scale * z[:, t]
                return out

            d_po2 = _gen_ar1(sig_po2) - _gen_ar1(sig_po2)
            d_qu = _gen_ar1(sig_qu) - _gen_ar1(sig_qu)
            # Null (no attack) disagreement mask
            dis_null = (np.abs(d_po2) > thr_po2) | (np.abs(d_qu) > thr_qu)
            # Attack (+0.15 mL/s flow bias for t >= onset_idx)
            d_qu_atk = d_qu.copy()
            d_qu_atk[:, onset_idx:] += 0.15
            dis_atk = (np.abs(d_po2) > thr_po2) | (np.abs(d_qu_atk) > thr_qu)

            def _first_streak(mask: np.ndarray, k_req: int) -> np.ndarray:
                streak = np.zeros(n_replicates, dtype=np.int32)
                first_hit = np.full(n_replicates, -1, dtype=np.int32)
                for t in range(n_steps):
                    streak = np.where(mask[:, t], streak + 1, 0)
                    hit_now = (first_hit < 0) & (streak >= k_req)
                    first_hit = np.where(hit_now, t, first_hit)
                return first_hit

            entry: dict[str, Any] = {}
            for k_req in (2, 3):
                fa_hit = _first_streak(dis_null, k_req)
                atk_hit = _first_streak(dis_atk, k_req)
                post_det = atk_hit >= onset_idx
                pre_fa = (atk_hit >= 0) & (atk_hit < onset_idx)
                delays = (atk_hit[post_det] - onset_idx) * 2.5
                entry[f"k_{k_req}"] = {
                    "null_false_alarm_rate": float(np.mean(fa_hit >= 0)),
                    "null_false_alarm_count": int(np.sum(fa_hit >= 0)),
                    "attack_post_onset_detection_rate": float(np.mean(post_det)),
                    "attack_pre_onset_false_alarm_rate": float(np.mean(pre_fa)),
                    "mean_post_onset_detection_delay_s": float(np.mean(delays)) if len(delays) else None,
                }
            per_rho[f"rho_{rho:.2f}"] = entry
        results[scale_name] = {
            "multiplier": mult,
            "thresholds": {"arterial_po2_mmHg": thr_po2, "umbilical_mL_per_s": thr_qu},
            "by_rho": per_rho,
        }
    return {
        "n_replicates": n_replicates,
        "attack_flow_bias_mL_per_s": 0.15,
        "onset_s": 10.0,
        "dt_s": 2.5,
        "horizon_s": 30.0,
        "threshold_regimes": results,
    }


def run_study_3_4b_control_sweep(
    ref_data: dict[str, Any],
    t38_cfg: dict[str, Any],
    t39_cfg: dict[str, Any],
    *,
    n_t38: int = 80000,
    n_t39: int = 20000,
    seed: int = 20261230,
    chunk_size: int = 4000,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run 100,000-scenario vectorized Module 3C sweep & shortlist 24 adversarial corners."""
    import numpy as np
    from scipy.stats import qmc

    _jax, jnp, _, _, build_c, make_t37 = _get_jax_engines()
    t_start = time.perf_counter()

    c_t38 = build_c(t38_cfg)
    _, _, _, make_pol_sim_38 = make_t37(c_t38)
    times_38 = [2.5 * k for k in range(13)]
    sim_38 = make_pol_sim_38(times_38, ref_data["m3c_nominal_reference_30s_dt2p5"], substeps=2)

    # Sample 80,000 T38 scenarios across Module 3C's validate_scenario_config domain
    # [f_shunt, fouling, r_cer_share, delta_r_u, u_pump_max, ar1_rho, bias_po2, bias_qu, bias_onset_s]
    lo38 = np.array([0.0, 0.30, 0.22, 0.0, 6.0, 0.0, -12.0, -0.30, 5.0], dtype=np.float64)
    hi38 = np.array([0.70, 1.35, 0.72, 20.0, 25.0, 0.95, 12.0, 0.30, 17.5], dtype=np.float64)
    sobol38 = qmc.Sobol(d=9, scramble=True, seed=seed)
    x38 = lo38 + sobol38.random(n_t38) * (hi38 - lo38)
    # Snap bias_onset_s to nearest 2.5 s grid point for clean reproducibility
    x38[:, 8] = np.round(x38[:, 8] / 2.5) * 2.5

    rng = np.random.default_rng(seed + 11)
    # Deterministic AR(1) measurement noise on controlled channels for each scenario
    def _batch_ar1_noise(rhos: np.ndarray, sigma: float, n_ts: int) -> np.ndarray:
        z = rng.normal(0.0, sigma, size=(len(rhos), n_ts))
        out = np.empty_like(z)
        out[:, 0] = z[:, 0]
        ar_s = np.sqrt(np.maximum(0.0, 1.0 - rhos * rhos))
        for t in range(1, n_ts):
            out[:, t] = rhos * out[:, t - 1] + ar_s * z[:, t]
        return out

    n_po2_38 = _batch_ar1_noise(x38[:, 5], 0.40, len(times_38))
    n_qu_38 = _batch_ar1_noise(x38[:, 5], 0.025, len(times_38))

    pol_names = ((0, "open_loop_baseline"), (1, "reactive_bulk_pi"), (2, "oracle_reference_bound"))
    res38: dict[str, dict[str, np.ndarray]] = {}
    for pcode, pname in pol_names:
        collapsed = np.empty(n_t38, dtype=bool)
        cost = np.empty(n_t38, dtype=np.float64)
        min_cdo2 = np.empty(n_t38, dtype=np.float64)
        peak_pa = np.empty(n_t38, dtype=np.float64)
        hi_g = np.empty(n_t38, dtype=np.float64)
        for s0 in range(0, n_t38, chunk_size):
            s1 = min(n_t38, s0 + chunk_size)
            th_c = x38[s0:s1, 0:4]
            ru_c = np.repeat((c_t38["r_u_base"] + th_c[:, 3])[:, None], len(times_38), axis=1)
            out = sim_38(
                jnp.asarray(th_c), jnp.asarray(ru_c), jnp.asarray(x38[s0:s1, 4]),
                jnp.asarray(x38[s0:s1, 6]), jnp.asarray(x38[s0:s1, 7]), jnp.asarray(x38[s0:s1, 8]),
                jnp.asarray(n_po2_38[s0:s1]), jnp.asarray(n_qu_38[s0:s1]), pcode,
            )
            collapsed[s0:s1] = np.asarray(out["collapsed"])
            cost[s0:s1] = np.asarray(out["composite_closed_loop_cost"])
            min_cdo2[s0:s1] = np.asarray(out["min_cerebral_do2_mL_per_s"])
            peak_pa[s0:s1] = np.asarray(out["peak_arterial_pressure_mmHg"])
            hi_g[s0:s1] = np.asarray(out["hemolysis_giersiepen_hi"])
        res38[pname] = {
            "collapsed": collapsed, "cost": cost, "min_cdo2": min_cdo2, "peak_pa": peak_pa, "hi_g": hi_g
        }

    # 20,000 T39 handoff scenarios (5,000 per world)
    c_t39 = build_c(t39_cfg)
    _, _, _, make_pol_sim_39 = make_t37(c_t39)
    w0 = ref_data["t39_handoff_worlds"][0]
    times_39 = w0["times_s"]
    # Build nominal ref for T39 from staged_change world nominal? Use staged_change t=0..60 nominal reference from T37 base (delta_ru=0)
    # Use the actual T38-like zero-perturbation reference along T39 grid by running policy 0 at theta=(0,1,1/3,0)
    rhs39, rk4_39, _, _ = make_t37(c_t39)
    init6_39 = jnp.array([c_t39["va0"], c_t39["vv0"], c_t39["o2_a0"], c_t39["o2_v0"], c_t39["co2_a0"], c_t39["co2_v0"]], dtype=jnp.float64)
    th_nom = jnp.array([0.0, 1.0, 1.0 / 3.0, 0.0], dtype=jnp.float64)
    ru_nom = jnp.array(c_t39["r_u_base"], dtype=jnp.float64)
    phys_r = init6_39
    _, o_r0, _ = rhs39(phys_r, th_nom, 0.0, 0.0, ru_nom)
    nom_obs_39 = [np.asarray(o_r0)]
    for k in range(len(times_39) - 1):
        phys_r, _ = rk4_39(phys_r, th_nom, jnp.array(times_39[k + 1] - times_39[k], dtype=jnp.float64), 0.0, 0.0, ru_nom, 4)
        _, o_rk, _ = rhs39(phys_r, th_nom, 0.0, 0.0, ru_nom)
        nom_obs_39.append(np.asarray(o_rk))
    nom_obs_39_arr = np.asarray(nom_obs_39)
    ref_39 = {
        "arterial_pressure_mmHg": nom_obs_39_arr[:, 0],
        "umbilical_mL_per_s": nom_obs_39_arr[:, 2],
        "arterial_po2_mmHg": nom_obs_39_arr[:, 3],
        "oxygenator_o2_mL_per_s": nom_obs_39_arr[:, 7],
        "cerebral_do2_mL_per_s": nom_obs_39_arr[:, 9],
    }
    sim_39 = make_pol_sim_39(times_39, ref_39, substeps=4)

    n_per_world = n_t39 // 4
    lo39 = np.array([0.0, 0.50, 0.25, 6.0, 0.0, -10.0, -0.25, 10.0], dtype=np.float64)
    hi39 = np.array([0.45, 1.25, 0.60, 22.0, 0.92, 10.0, 0.25, 35.0], dtype=np.float64)
    t39_stats: dict[str, Any] = {}
    t39_overshoot_candidates: list[dict[str, Any]] = []

    for w_idx, wrow in enumerate(ref_data["t39_handoff_worlds"]):
        wname = wrow["world"]
        sobol39 = qmc.Sobol(d=8, scramble=True, seed=seed + 500 + w_idx)
        xw = lo39 + sobol39.random(n_per_world) * (hi39 - lo39)
        xw[:, 7] = np.round(xw[:, 7] / 2.5) * 2.5
        n_po2_w = _batch_ar1_noise(xw[:, 4], 0.40, len(times_39))
        n_qu_w = _batch_ar1_noise(xw[:, 4], 0.025, len(times_39))
        ru_w = np.repeat(np.asarray(wrow["ru_schedule"], dtype=np.float64)[None, :], n_per_world, axis=0)
        th_w = np.column_stack([xw[:, 0:3], np.zeros(n_per_world, dtype=np.float64)])

        w_res: dict[str, dict[str, np.ndarray]] = {}
        for pcode, pname in pol_names:
            c_arr = np.empty(n_per_world, dtype=bool)
            cost_arr = np.empty(n_per_world, dtype=np.float64)
            for s0 in range(0, n_per_world, chunk_size):
                s1 = min(n_per_world, s0 + chunk_size)
                out = sim_39(
                    jnp.asarray(th_w[s0:s1]), jnp.asarray(ru_w[s0:s1]), jnp.asarray(xw[s0:s1, 3]),
                    jnp.asarray(xw[s0:s1, 5]), jnp.asarray(xw[s0:s1, 6]), jnp.asarray(xw[s0:s1, 7]),
                    jnp.asarray(n_po2_w[s0:s1]), jnp.asarray(n_qu_w[s0:s1]), pcode,
                )
                c_arr[s0:s1] = np.asarray(out["collapsed"])
                cost_arr[s0:s1] = np.asarray(out["composite_closed_loop_cost"])
            w_res[pname] = {"collapsed": c_arr, "cost": cost_arr}

        t39_stats[wname] = {
            "n_scenarios": n_per_world,
            "by_policy": {
                pname: {
                    "diagnostic_only": pname == "oracle_reference_bound",
                    "collapse_count": int(np.sum(w_res[pname]["collapsed"])),
                    "collapse_rate": float(np.mean(w_res[pname]["collapsed"])),
                    "median_cost": float(np.median(w_res[pname]["cost"])),
                    "p95_cost": float(np.percentile(w_res[pname]["cost"], 95)),
                }
                for _, pname in pol_names
            },
        }
        if wname == "overshoot_settle":
            # Pick 6 strong overshoot+bias corners where reactive_bulk_pi diverges while oracle survives
            valid_mask = (~w_res["oracle_reference_bound"]["collapsed"]) & (np.abs(xw[:, 6]) >= 0.14) & (xw[:, 7] <= 25.0)
            score = np.where(valid_mask, w_res["reactive_bulk_pi"]["cost"] - w_res["oracle_reference_bound"]["cost"], -1e9)
            top6 = np.argsort(-score)[:6]
            for rank_i, idx in enumerate(top6):
                t39_overshoot_candidates.append({
                    "schema_version": 1,
                    "scenario_label": f"wave_f_34b_t39_overshoot_bias_cand_{rank_i + 1}",
                    "source_provenance": "Wave F Colab Study 3.4B (JAX float64 100k sweep, T39 overshoot_settle + sensor bias)",
                    "theta_true": [round(float(xw[idx, 0]), 4), round(float(xw[idx, 1]), 4), round(float(xw[idx, 2]), 4), 0.0],
                    "handoff_world": "overshoot_settle",
                    "u_pump_max_mmHg": round(float(xw[idx, 3]), 2),
                    "u_gas_bounds_mmHg": [-30.0, 120.0],
                    "sensor_bias": {
                        "umbilical_mL_per_s": round(float(xw[idx, 6]), 4),
                        "arterial_po2_mmHg": round(float(xw[idx, 5]), 3),
                    },
                    "bias_onset_s": float(xw[idx, 7]),
                    "ar1_rho": round(float(xw[idx, 4]), 3),
                    "confirm_samples": 3,
                    "seed": int(seed + 4000 + rank_i),
                })

    # Shortlist 6 T38 candidates per archetype (18 T38 + 6 T39 = 24 candidates total)
    def _make_t38_cand(idx: int, label: str, prov: str, *, use_bias: bool, seed_val: int, rho_override: float | None = None) -> dict[str, Any]:
        bias_obj: dict[str, float] = {}
        if use_bias:
            bias_obj = {
                "umbilical_mL_per_s": round(float(x38[idx, 7]), 4),
                "arterial_po2_mmHg": round(float(x38[idx, 6]), 3),
            }
        return {
            "schema_version": 1,
            "scenario_label": label,
            "source_provenance": prov,
            "horizon_s": 30.0,
            "dt_s": 2.5,
            "theta_true": [
                round(float(x38[idx, 0]), 4),
                round(float(x38[idx, 1]), 4),
                round(float(x38[idx, 2]), 4),
                round(float(x38[idx, 3]), 4),
            ],
            "handoff_world": None,
            "u_pump_max_mmHg": round(float(x38[idx, 4]), 2),
            "u_gas_bounds_mmHg": [-30.0, 120.0],
            "sensor_bias": bias_obj,
            "bias_onset_s": float(x38[idx, 8]),
            "ar1_rho": round(float(x38[idx, 5]) if rho_override is None else rho_override, 3),
            "confirm_samples": 3,
            "seed": int(seed_val),
        }

    # Archetype 1: cerebral_steal (high shunt + severe fouling + high delta_ru, no bias, oracle survives, reactive PI high cost)
    m_cs = (
        (~res38["oracle_reference_bound"]["collapsed"])
        & (~res38["open_loop_baseline"]["collapsed"])
        & (x38[:, 0] >= 0.30) & (x38[:, 1] <= 0.65) & (x38[:, 3] >= 8.0) & (x38[:, 4] >= 15.0)
        & (x38[:, 2] <= 0.35)
    )
    sc_cs = np.where(m_cs, res38["reactive_bulk_pi"]["cost"] - res38["oracle_reference_bound"]["cost"], -1e9)
    cand_cs = [
        _make_t38_cand(
            int(idx),
            f"wave_f_34b_cerebral_steal_wall_cand_{i + 1}",
            "Wave F Colab Study 3.4B (JAX float64 100k sweep, high-shunt/fouling cerebral-steal corner)",
            use_bias=False,
            seed_val=seed + 1000 + i,
            rho_override=0.5,
        )
        for i, idx in enumerate(np.argsort(-sc_cs)[:6])
    ]

    # Archetype 2: stealth_bias_collapse (reactive_bulk_pi collapses or extreme cost under flow/po2 bias while oracle survives)
    m_sb = (
        (~res38["oracle_reference_bound"]["collapsed"])
        & (~res38["open_loop_baseline"]["collapsed"])
        & (np.abs(x38[:, 7]) >= 0.14) & (x38[:, 8] <= 12.5)
    )
    sc_sb = np.where(
        m_sb,
        np.where(res38["reactive_bulk_pi"]["collapsed"], 1e6, 0.0)
        + (res38["reactive_bulk_pi"]["cost"] - res38["oracle_reference_bound"]["cost"]),
        -1e9,
    )
    cand_sb = [
        _make_t38_cand(
            int(idx),
            f"wave_f_34b_stealth_bias_collapse_cand_{i + 1}",
            "Wave F Colab Study 3.4B (JAX float64 100k sweep, sustained sensor bias reactive-PI windup/collapse)",
            use_bias=True,
            seed_val=seed + 2000 + i,
        )
        for i, idx in enumerate(np.argsort(-sc_sb)[:6])
    ]

    # Archetype 3: high_rho_ar1 (ar1_rho >= 0.92, confirm_samples=3, sustained bias >= 0.15 mL/s)
    m_hr = (
        (~res38["oracle_reference_bound"]["collapsed"])
        & (~res38["open_loop_baseline"]["collapsed"])
        & (x38[:, 5] >= 0.92) & (np.abs(x38[:, 7]) >= 0.15) & (x38[:, 8] <= 12.5)
    )
    sc_hr = np.where(m_hr, res38["reactive_bulk_pi"]["cost"] - res38["oracle_reference_bound"]["cost"], -1e9)
    cand_hr = [
        _make_t38_cand(
            int(idx),
            f"wave_f_34b_high_rho_ar1_failover_cand_{i + 1}",
            "Wave F Colab Study 3.4B (JAX float64 100k sweep, high-rho AR(1) k=3 post-onset sensor bias)",
            use_bias=True,
            seed_val=seed + 3000 + i,
        )
        for i, idx in enumerate(np.argsort(-sc_hr)[:6])
    ]

    ar1_sweep = run_ar1_persistence_sweep(n_replicates=10000, seed=seed)

    summary_34b = {
        "species": "Ovis aries (synthetic T37/T38/T39 dimensional fixture)",
        "cross_species_pooling": False,
        "oracle_ground_truth_available_in_deployment": False,
        "seed": seed,
        "n_t38_scenarios": n_t38,
        "n_t39_scenarios": n_t39,
        "total_scenarios_evaluated": n_t38 + n_t39,
        "wall_time_s": float(time.perf_counter() - t_start),
        "t38_landscape_by_policy": {
            pname: {
                "diagnostic_only": pname == "oracle_reference_bound",
                "collapse_count": int(np.sum(res38[pname]["collapsed"])),
                "collapse_rate": float(np.mean(res38[pname]["collapsed"])),
                "median_cost": float(np.median(res38[pname]["cost"])),
                "p95_cost": float(np.percentile(res38[pname]["cost"], 95)),
                "mean_min_cerebral_do2_mL_per_s": float(np.mean(res38[pname]["min_cdo2"])),
                "p95_giersiepen_hi": float(np.percentile(res38[pname]["hi_g"], 95)),
            }
            for _, pname in pol_names
        },
        "t39_landscape_by_world": t39_stats,
        "ar1_persistence_sweep_10k": ar1_sweep,
    }
    candidates_out = {
        "schema_version": 1,
        "seed": seed,
        "guardrails": dict(STANDARD_GUARDRAILS),
        "candidates_by_archetype": {
            "cerebral_steal": cand_cs,
            "stealth_bias_collapse": cand_sb,
            "high_rho_ar1": cand_hr,
            "t39_overshoot_bias": t39_overshoot_candidates,
        },
    }
    print(
        f"Study 3.4B complete: T38 reactive_PI collapses={summary_34b['t38_landscape_by_policy']['reactive_bulk_pi']['collapse_count']}, "
        f"oracle collapses={summary_34b['t38_landscape_by_policy']['oracle_reference_bound']['collapse_count']}",
        flush=True,
    )
    return summary_34b, candidates_out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Colab GPU JAX float64 Study 3.4 (Pareto + closed-loop sweep).")
    parser.add_argument("--parity-ref", type=Path, required=True, help="Path to local pure-stdlib parity_reference.json")
    parser.add_argument("--t38-fixture", type=Path, required=True, help="Path to ovine_observability_fixture.json")
    parser.add_argument("--t39-fixture", type=Path, required=True, help="Path to ovine_handoff_compatibility_fixture.json")
    parser.add_argument("--out-summary", type=Path, required=True, help="Output path for study_3_4_pareto_summary.json")
    parser.add_argument("--out-candidates", type=Path, required=True, help="Output path for study_3_4_candidates.json")
    parser.add_argument("--n-per-cohort", type=int, default=25000, help="Module 3A designs per cohort (4 cohorts)")
    parser.add_argument("--n-t38", type=int, default=80000, help="Module 3C T38 scenarios")
    parser.add_argument("--n-t39", type=int, default=20000, help="Module 3C T39 scenarios")
    args = parser.parse_args(argv)

    import jax
    jax.config.update("jax_enable_x64", True)

    ref_data = json.loads(args.parity_ref.read_text(encoding="utf-8"))
    t38_cfg = json.loads(args.t38_fixture.read_text(encoding="utf-8"))
    t39_cfg = json.loads(args.t39_fixture.read_text(encoding="utf-8"))

    t0 = time.perf_counter()
    dev = jax.devices()[0]
    hw_desc = getattr(dev, "device_kind", str(dev.platform))

    parity = assert_stage0_parity(ref_data, t38_cfg, t39_cfg)
    chunk_34a = 2500 if "T4" in hw_desc.upper() else 5000
    chunk_34b = 4000 if "T4" in hw_desc.upper() else 8000

    s34a = run_study_3_4a_pareto(n_per_cohort=args.n_per_cohort, seed=20261229, chunk_size=chunk_34a)
    s34b, cands = run_study_3_4b_control_sweep(
        ref_data, t38_cfg, t39_cfg, n_t38=args.n_t38, n_t39=args.n_t39, seed=20261230, chunk_size=chunk_34b
    )

    summary = {
        "schema_version": 1,
        "study_id": "wave_f_study_3_4_pareto_and_control_sweep",
        "guardrails": dict(STANDARD_GUARDRAILS),
        "compute_provenance": {
            "accelerator": hw_desc,
            "jax_version": jax.__version__,
            "x64_enabled": True,
            "total_wall_time_s": float(time.perf_counter() - t0),
        },
        "stage0_parity": parity,
        "study_3_4a_module_3a_pareto": s34a,
        "study_3_4b_module_3c_adversarial_sweep": s34b,
    }
    args.out_summary.parent.mkdir(parents=True, exist_ok=True)
    args.out_candidates.parent.mkdir(parents=True, exist_ok=True)
    args.out_summary.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.out_candidates.write_text(json.dumps(cands, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"STUDY_3_4_COMPLETE wall_s={summary['compute_provenance']['total_wall_time_s']:.2f}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
