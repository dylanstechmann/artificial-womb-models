/**
 * Viscoelastic & Poroelastic Niche Stress-Relaxation Mechanics Solver.
 * 1:1 float64 port of src/wombmodels/physics/niche_mechanics.py (Decision D29 Module 1B).
 *
 * Kernels:
 * 1. Standard Linear Solid (SLS / Zener)
 * 2. 2-mode Generalized Maxwell (Prony series)
 * 3. Kohlrausch-Williams-Watts (KWW stretched exponential)
 * 4. Exact Fickian diffusive poroelastic (tau_poro = L^2 / D, Poisson-accelerated)
 * Plus analytic and O(h^4) composite Simpson finite-ramp Boltzmann convolution.
 */

import { clamp, erfc, goldenSection1D, validateFinite } from "./_math.js";

const PI = Math.PI;
const PI_SQ = PI * PI;
const SIX_OVER_PI_SQ = 6.0 / PI_SQ;
const INV_SQRT_PI = 1.0 / Math.sqrt(PI);

export function slsRelaxation(times, g_inf, tau_s) {
  const gInf = validateFinite(g_inf, "g_inf", { nonneg: true });
  const tau = validateFinite(tau_s, "tau_s", { positive: true });
  if (gInf >= 1.0) throw new RangeError(`g_inf must be < 1.0: ${g_inf}`);
  const amp = 1.0 - gInf;
  return times.map((t) => gInf + amp * Math.exp(-t / tau));
}

export function prony2Relaxation(times, g_inf, w1, tau1_s, tau2_s) {
  const gInf = validateFinite(g_inf, "g_inf", { nonneg: true });
  const w1F = validateFinite(w1, "w1", { nonneg: true });
  const t1 = validateFinite(tau1_s, "tau1_s", { positive: true });
  const t2 = validateFinite(tau2_s, "tau2_s", { positive: true });
  let w2 = 1.0 - gInf - w1F;
  if (w2 < -1e-12 || !Number.isFinite(w2)) {
    throw new RangeError(`Invalid Prony2 weights: g_inf=${g_inf}, w1=${w1}`);
  }
  w2 = Math.max(0.0, w2);
  return times.map((t) => gInf + w1F * Math.exp(-t / t1) + w2 * Math.exp(-t / t2));
}

export function kwwRelaxation(times, g_inf, tau_s, beta) {
  const gInf = validateFinite(g_inf, "g_inf", { nonneg: true });
  const tau = validateFinite(tau_s, "tau_s", { positive: true });
  const b = validateFinite(beta, "beta", { positive: true });
  if (gInf >= 1.0 || b > 1.0) {
    throw new RangeError(`Invalid KWW params: g_inf=${g_inf}, beta=${beta}`);
  }
  const amp = 1.0 - gInf;
  return times.map((t) => (t <= 0.0 ? 1.0 : gInf + amp * Math.exp(-((t / tau) ** b))));
}

export function poroelasticTimescaleS(length_m, diffusivity_m2_s) {
  const L = validateFinite(length_m, "length_m", { positive: true });
  const D = validateFinite(diffusivity_m2_s, "diffusivity_m2_s", { positive: true });
  return (L * L) / D;
}

export function poroelasticScalingRatio(length_a_m, length_b_m) {
  const la = validateFinite(length_a_m, "length_a_m", { positive: true });
  const lb = validateFinite(length_b_m, "length_b_m", { positive: true });
  const r = la / lb;
  return r * r;
}

export function poroelasticUnitDecay(xi) {
  if (xi <= 0.0) return 1.0;
  if (xi >= 0.05) {
    let s = 0.0;
    for (let n = 1; n <= 20; n++) {
      const arg = n * n * PI_SQ * xi;
      if (arg >= 700.0) break;
      s += Math.exp(-arg) / (n * n);
    }
    return SIX_OVER_PI_SQ * s;
  }
  const sq = Math.sqrt(xi);
  let sIerfc = 0.0;
  for (let m = 1; m <= 14; m++) {
    const z = m / sq;
    if (z > 26.0) break;
    sIerfc += INV_SQRT_PI * Math.exp(-z * z) - z * erfc(z);
  }
  const val = 1.0 - 6.0 * sq * INV_SQRT_PI + 3.0 * xi - 12.0 * sq * sIerfc;
  return val < 0.0 ? 0.0 : val > 1.0 ? 1.0 : val;
}

export function poroelasticRelaxation(times, g_inf, tau_poro_s) {
  const gInf = validateFinite(g_inf, "g_inf", { nonneg: true });
  const tau = validateFinite(tau_poro_s, "tau_poro_s", { positive: true });
  if (gInf >= 1.0) throw new RangeError(`g_inf must be < 1.0: ${g_inf}`);
  const amp = 1.0 - gInf;
  const invTau = 1.0 / tau;
  return times.map((t) => (t <= 0.0 ? 1.0 : gInf + amp * poroelasticUnitDecay(t * invTau)));
}

export function boltzmannRampHoldAnalyticProny(t_hold_grid, t_ramp_s, g_inf, weights, taus_s) {
  const tRamp = validateFinite(t_ramp_s, "t_ramp_s", { positive: true });
  const gInf = validateFinite(g_inf, "g_inf", { nonneg: true });
  const coeffs = weights.map((w, i) => w * (taus_s[i] / tRamp) * -Math.expm1(-tRamp / taus_s[i]));
  let s0 = gInf;
  for (const c of coeffs) s0 += c;
  if (!Number.isFinite(s0) || s0 <= 1e-15) throw new RangeError("Zero peak stress at end of ramp");
  return t_hold_grid.map((th) => {
    let val = gInf;
    for (let i = 0; i < coeffs.length; i++) {
      val += coeffs[i] * Math.exp(-th / taus_s[i]);
    }
    return val / s0;
  });
}

export function boltzmannRampHoldNumerical(
  kernelFn,
  t_hold_grid,
  t_ramp_s,
  { n_subintervals = 64, endpoint_power = 1 } = {},
) {
  const tRamp = validateFinite(t_ramp_s, "t_ramp_s", { positive: true });
  const h = tRamp / n_subintervals;
  const hs = 1.0 / n_subintervals;

  function avgOn(tHold) {
    if (tHold === 0.0 && endpoint_power > 1) {
      const p = endpoint_power;
      let total = p * kernelFn(tRamp);
      for (let i = 1; i < n_subintervals; i++) {
        const s = i * hs;
        const w = i & 1 ? 4.0 : 2.0;
        total += w * p * (s ** (p - 1)) * kernelFn(tRamp * (s ** p));
      }
      return (total * hs) / 3.0;
    }
    let total = kernelFn(tHold) + kernelFn(tHold + tRamp);
    for (let i = 1; i < n_subintervals; i++) {
      const u = tHold + i * h;
      total += (i & 1 ? 4.0 : 2.0) * kernelFn(u);
    }
    return ((total * h) / 3.0) / tRamp;
  }

  const raw = t_hold_grid.map((th) => avgOn(th));
  const s0 = avgOn(0.0);
  if (!Number.isFinite(s0) || s0 <= 1e-15) throw new RangeError("Zero peak stress at end of ramp");
  return raw.map((v) => v / s0);
}

export function extractAbsoluteHalfTime(times, sigma, threshold = 0.5) {
  for (let i = 0; i < times.length - 1; i++) {
    if (sigma[i] >= threshold && threshold >= sigma[i + 1]) {
      const denom = sigma[i] - sigma[i + 1];
      const frac = denom > 1e-15 ? (sigma[i] - threshold) / denom : 0.0;
      return times[i] + frac * (times[i + 1] - times[i]);
    }
  }
  return null;
}

export function extractWindowEndHalfTime(times, sigma) {
  if (times.length < 2 || sigma[0] <= sigma[sigma.length - 1] + 1e-12) return null;
  const target = sigma[sigma.length - 1] + 0.5 * (sigma[0] - sigma[sigma.length - 1]);
  return extractAbsoluteHalfTime(times, sigma, target);
}

function projectLinearGInf(unitDecay, values) {
  let aa = 0.0;
  let ar = 0.0;
  for (let i = 0; i < unitDecay.length; i++) {
    const a = 1.0 - unitDecay[i];
    const r = values[i] - unitDecay[i];
    aa += a * a;
    ar += a * r;
  }
  const gInf = aa > 1e-18 ? clamp(ar / aa, 0.0, 0.95) : 0.0;
  const amp = 1.0 - gInf;
  let sse = 0.0;
  for (let i = 0; i < unitDecay.length; i++) {
    const diff = gInf + amp * unitDecay[i] - values[i];
    sse += diff * diff;
  }
  return { gInf, sse };
}

export function fitSlsToCurve(times, values) {
  const n = times.length;
  const lo = -4.0;
  const hi = 9.5;
  function evalLogTau(logTau) {
    const tau = Math.exp(clamp(logTau, lo, hi));
    const invTau = 1.0 / tau;
    const unit = times.map((t) => Math.exp(-t * invTau));
    const { gInf, sse } = projectLinearGInf(unit, values);
    return { sse, g_inf: gInf, tau_s: tau };
  }
  const bestLogTau = goldenSection1D((x) => evalLogTau(x).sse, lo, hi, { nGrid: 64, nIter: 45 });
  const best = evalLogTau(bestLogTau);
  return {
    model: "SLS_Zener",
    g_inf: best.g_inf,
    tau_s: best.tau_s,
    apparent_decay_half_time_s: best.tau_s * Math.LN2,
    sse: best.sse,
    rmse: Math.sqrt(best.sse / n),
  };
}
