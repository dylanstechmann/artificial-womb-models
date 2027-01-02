/**
 * 13C Metabolic Carbon-Partitioning, Kinetic Transfer & Identifiability Solver.
 * 1:1 float64 port of src/wombmodels/physics/metabolic_partitioning.py (Decision D29 Wave C Module 2B).
 *
 * Implements:
 * 1. Exact 16-state steady-state positional isotopomer TCA solver (with stationary-row replacement)
 * 2. Exact closed-form first-turn TCA MIDs
 * 3. Central-difference J_MID + exact Jacobi eigendecomposition of J^T J (rank 5 vs rank 3)
 * 4. Upper-glycolysis G6P full-MID shuffling decomposition (f_HK, f_shuf, f_glycog)
 * 5. Exact divided-difference 3-compartment Blood -> Placenta -> Embryo kinetic transfer ODE
 */

import { solveDenseLinear, symmetricJacobiEigen, validateFinite } from "./_math.js";

export const TCA_PARAM_NAMES = Object.freeze([
  "alpha_pdh",
  "phi_pc",
  "phi_unlab_oaa",
  "phi_gln",
  "phi_post_akg",
]);

export const METABOLITE_BINS = Object.freeze({
  citrate: 7,
  glutamate: 6,
  succinate: 5,
  malate: 5,
});

export const UNIFORM_POSITIONAL_WEIGHTS = Object.freeze({
  w1: Object.freeze([1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0]),
  w2: Object.freeze([1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0]),
});

export const EXTREME_POSITIONAL_CORNERS = Object.freeze([
  ["m1_C1__m2_C12", { w1: [1, 0, 0], w2: [1, 0, 0] }],
  ["m1_C1__m2_C13", { w1: [1, 0, 0], w2: [0, 1, 0] }],
  ["m1_C1__m2_C23", { w1: [1, 0, 0], w2: [0, 0, 1] }],
  ["m1_C2__m2_C12", { w1: [0, 1, 0], w2: [1, 0, 0] }],
  ["m1_C2__m2_C13", { w1: [0, 1, 0], w2: [0, 1, 0] }],
  ["m1_C2__m2_C23", { w1: [0, 1, 0], w2: [0, 0, 1] }],
  ["m1_C3__m2_C12", { w1: [0, 0, 1], w2: [1, 0, 0] }],
  ["m1_C3__m2_C13", { w1: [0, 0, 1], w2: [0, 1, 0] }],
  ["m1_C3__m2_C23", { w1: [0, 0, 1], w2: [0, 0, 1] }],
]);

const POP4 = Array.from({ length: 16 }, (_, i) => {
  let c = 0;
  for (let b = 0; b < 4; b++) if ((i >> b) & 1) c++;
  return c;
});
const POP2 = [0, 1, 1, 2];
const REV4 = Array.from({ length: 16 }, (_, o) =>
  ((o >> 3) & 1) | (((o >> 2) & 1) << 1) | (((o >> 1) & 1) << 2) | ((o & 1) << 3),
);

const CIT_MASS_TABLE = Array.from({ length: 16 }, (_, o) =>
  Array.from({ length: 4 }, (_, a) => POP4[o] + POP2[a]),
);
const AKG_MASS_TABLE = Array.from({ length: 16 }, (_, o) =>
  Array.from({ length: 4 }, (_, a) => POP4[o] - (o & 1) + POP2[a]),
);
const SUC_STATES_TABLE = Array.from({ length: 16 }, (_, o) =>
  Array.from({ length: 4 }, (_, a) => [
    ((o >> 2) & 1) | (((o >> 1) & 1) << 1) | (((a >> 1) & 1) << 2) | ((a & 1) << 3),
    (a & 1) | (((a >> 1) & 1) << 1) | (((o >> 1) & 1) << 2) | (((o >> 2) & 1) << 3),
  ]),
);

export function validateMid(mid, expectedLen, name, { sumTol = 0.05, negTol = 1e-9, renormalize = true } = {}) {
  if (!Array.isArray(mid) || mid.length !== expectedLen) {
    throw new RangeError(`${name} must have length ${expectedLen}`);
  }
  const clamped = mid.map((x, i) => {
    const v = validateFinite(x, `${name}[${i}]`);
    if (v < -negTol || v > 1.0 + sumTol) throw new RangeError(`${name}[${i}] out of bounds: ${v}`);
    return v < 0.0 ? 0.0 : v;
  });
  const total = clamped.reduce((a, b) => a + b, 0.0);
  if (total <= 0.0 || Math.abs(total - 1.0) > sumTol) {
    throw new RangeError(`${name} sum (${total}) must be within ${sumTol} of 1.0`);
  }
  return renormalize ? clamped.map((v) => v / total) : clamped;
}

export function tcaRatiosFromAbsoluteFluxes({
  v_pdh,
  v_ac_unlab,
  v_tca_return,
  v_pc,
  v_unlab_oaa,
  v_akg_from_cit,
  v_gln_in,
  v_suc_from_akg,
  v_post_akg_in,
}) {
  const acTot = v_pdh + v_ac_unlab;
  const oaaTot = v_tca_return + v_pc + v_unlab_oaa;
  const akgTot = v_akg_from_cit + v_gln_in;
  const sucTot = v_suc_from_akg + v_post_akg_in;
  if (acTot <= 0 || oaaTot <= 0 || akgTot <= 0 || sucTot <= 0) {
    throw new RangeError("Each node total inflow must be strictly positive");
  }
  return {
    alpha_pdh: v_pdh / acTot,
    phi_pc: v_pc / oaaTot,
    phi_unlab_oaa: v_unlab_oaa / oaaTot,
    phi_gln: v_gln_in / akgTot,
    phi_post_akg: v_post_akg_in / sucTot,
  };
}

export function pyruvateMidToPositional(pyruvate_mid, weights = UNIFORM_POSITIONAL_WEIGHTS) {
  const [p0, p1, p2, p3] = validateMid(pyruvate_mid, 4, "pyruvate_mid");
  const w = weights || UNIFORM_POSITIONAL_WEIGHTS;
  const [w1_c1, w1_c2, w1_c3] = w.w1;
  const [w2_c12, w2_c13, w2_c23] = w.w2;
  return [
    p0,
    p1 * w1_c1,
    p1 * w1_c2,
    p2 * w2_c12,
    p1 * w1_c3,
    p2 * w2_c13,
    p2 * w2_c23,
    p3,
  ];
}

export function solveTcaSteadyState(
  pyruvate_mid,
  ratios,
  {
    positional_weights = UNIFORM_POSITIONAL_WEIGHTS,
    co2_labeled_frac = 0.0,
    pc_oaa_scrambling = 0.5,
  } = {},
) {
  const alpha_pdh = validateFinite(ratios.alpha_pdh, "alpha_pdh", { nonneg: true, maxAbs: 1.0 });
  const phi_pc = validateFinite(ratios.phi_pc, "phi_pc", { nonneg: true, maxAbs: 1.0 });
  const phi_unlab_oaa = validateFinite(ratios.phi_unlab_oaa, "phi_unlab_oaa", { nonneg: true, maxAbs: 1.0 });
  const phi_gln = validateFinite(ratios.phi_gln, "phi_gln", { nonneg: true, maxAbs: 1.0 });
  const phi_post_akg = validateFinite(ratios.phi_post_akg, "phi_post_akg", { nonneg: true, maxAbs: 1.0 });
  if (phi_pc + phi_unlab_oaa > 1.0 + 1e-12) {
    throw new RangeError(`phi_pc (${phi_pc}) + phi_unlab_oaa (${phi_unlab_oaa}) must be <= 1.0`);
  }
  const co2_f = validateFinite(co2_labeled_frac, "co2_labeled_frac", { nonneg: true, maxAbs: 1.0 });
  const scram = validateFinite(pc_oaa_scrambling, "pc_oaa_scrambling", { nonneg: true, maxAbs: 0.5 });

  const p_mid = validateMid(pyruvate_mid, 4, "pyruvate_mid");
  const x_pyr = pyruvateMidToPositional(p_mid, positional_weights);

  const x_ac = [1.0 - alpha_pdh, 0.0, 0.0, 0.0];
  for (let pIdx = 0; pIdx < 8; pIdx++) {
    const aIdx = (pIdx >> 1) & 3;
    x_ac[aIdx] += alpha_pdh * x_pyr[pIdx];
  }

  const x_oaa_pc = new Array(16).fill(0.0);
  const keep = 1.0 - scram;
  for (let pIdx = 0; pIdx < 8; pIdx++) {
    const xp = x_pyr[pIdx];
    if (xp === 0.0) continue;
    if (co2_f < 1.0) {
      const prob0 = xp * (1.0 - co2_f);
      x_oaa_pc[pIdx] += keep * prob0;
      x_oaa_pc[REV4[pIdx]] += scram * prob0;
    }
    if (co2_f > 0.0) {
      const prob1 = xp * co2_f;
      const o1 = pIdx | 8;
      x_oaa_pc[o1] += keep * prob1;
      x_oaa_pc[REV4[o1]] += scram * prob1;
    }
  }

  const t_mat = Array.from({ length: 16 }, () => new Array(16).fill(0.0));
  for (let oIdx = 0; oIdx < 16; oIdx++) {
    const sucRow = SUC_STATES_TABLE[oIdx];
    for (let aIdx = 0; aIdx < 4; aIdx++) {
      const xa = x_ac[aIdx];
      if (xa === 0.0) continue;
      const halfXa = 0.5 * xa;
      const [s1, s2] = sucRow[aIdx];
      t_mat[s1][oIdx] += halfXa;
      t_mat[s2][oIdx] += halfXa;
    }
  }

  const w_tca = Math.max(0.0, 1.0 - phi_pc - phi_unlab_oaa);
  const one_minus_suc_dil = (1.0 - phi_gln) * (1.0 - phi_post_akg);
  const phi_suc_dil = 1.0 - one_minus_suc_dil;
  const rho = w_tca * one_minus_suc_dil;

  const mat = Array.from({ length: 16 }, (_, i) =>
    Array.from({ length: 16 }, (_, j) => (i === j ? 1.0 : 0.0) - rho * t_mat[i][j]),
  );
  const rhs = x_oaa_pc.map((v) => phi_pc * v);
  rhs[0] += phi_unlab_oaa + w_tca * phi_suc_dil;

  let stationary_row_replaced = false;
  if (rho >= 1.0 - 1e-12) {
    stationary_row_replaced = true;
    mat[0] = new Array(16).fill(1.0);
    rhs[0] = 1.0;
  }

  const x_oaa_raw = solveDenseLinear(mat, rhs);
  const x_oaa_clamped = x_oaa_raw.map((v) => (v < 0.0 && v > -1e-13 ? 0.0 : v));
  if (x_oaa_clamped.some((v) => v < 0.0)) {
    throw new RangeError("Non-physical negative OAA state encountered");
  }
  const oaa_sum = x_oaa_clamped.reduce((a, b) => a + b, 0.0);
  const x_oaa = x_oaa_clamped.map((v) => v / oaa_sum);

  const x_suc = new Array(16).fill(0.0);
  for (let i = 0; i < 16; i++) {
    let acc = 0.0;
    for (let j = 0; j < 16; j++) acc += t_mat[i][j] * x_oaa[j];
    x_suc[i] = one_minus_suc_dil * acc;
  }
  x_suc[0] += phi_suc_dil;

  const cit_mid = new Array(7).fill(0.0);
  const glu_mid = new Array(6).fill(0.0);
  const one_minus_gln = 1.0 - phi_gln;
  for (let oIdx = 0; oIdx < 16; oIdx++) {
    const xo = x_oaa[oIdx];
    if (xo === 0.0) continue;
    const cmRow = CIT_MASS_TABLE[oIdx];
    const amRow = AKG_MASS_TABLE[oIdx];
    for (let aIdx = 0; aIdx < 4; aIdx++) {
      const prob = xo * x_ac[aIdx];
      if (prob === 0.0) continue;
      cit_mid[cmRow[aIdx]] += prob;
      glu_mid[amRow[aIdx]] += one_minus_gln * prob;
    }
  }
  glu_mid[0] += phi_gln;

  const suc_mid = new Array(5).fill(0.0);
  const mal_mid = new Array(5).fill(0.0);
  for (let idx = 0; idx < 16; idx++) {
    const m = POP4[idx];
    suc_mid[m] += x_suc[idx];
    mal_mid[m] += x_oaa[idx];
  }

  const mids = { citrate: cit_mid, glutamate: glu_mid, succinate: suc_mid, malate: mal_mid };
  const max_sum_error = Math.max(
    Math.abs(oaa_sum - 1.0),
    ...Object.values(mids).map((v) => Math.abs(v.reduce((a, b) => a + b, 0.0) - 1.0)),
  );
  const p3 = p_mid[3];
  const cit2 = cit_mid[2];

  return {
    mids,
    x_oaa,
    x_suc,
    x_ac,
    w_tca,
    phi_suc_dil,
    rho,
    stationary_row_replaced,
    max_sum_error,
    ratios_summary: {
      cit2_over_pyr3: p3 > 1e-12 ? cit2 / p3 : null,
      glu2_over_cit2: cit2 > 1e-12 ? glu_mid[2] / cit2 : null,
      suc2_over_cit2: cit2 > 1e-12 ? suc_mid[2] / cit2 : null,
      mal2_over_cit2: cit2 > 1e-12 ? mal_mid[2] / cit2 : null,
    },
  };
}

export function solveTcaFirstTurnAnalytic(
  pyruvate_mid,
  { alpha_pdh, phi_gln = 0.0, phi_post_akg = 0.0, positional_weights = UNIFORM_POSITIONAL_WEIGHTS },
) {
  const x_pyr = pyruvateMidToPositional(pyruvate_mid, positional_weights);
  const ac_m0 = 1.0 - alpha_pdh + alpha_pdh * (x_pyr[0] + x_pyr[1]);
  const ac_m1 = alpha_pdh * (x_pyr[2] + x_pyr[3] + x_pyr[4] + x_pyr[5]);
  const ac_m2 = alpha_pdh * (x_pyr[6] + x_pyr[7]);
  const g1 = 1.0 - phi_gln;
  const s1 = g1 * (1.0 - phi_post_akg);
  return {
    citrate: [ac_m0, ac_m1, ac_m2, 0.0, 0.0, 0.0, 0.0],
    glutamate: [phi_gln + g1 * ac_m0, g1 * ac_m1, g1 * ac_m2, 0.0, 0.0, 0.0],
    succinate: [1.0 - s1 + s1 * ac_m0, s1 * ac_m1, s1 * ac_m2, 0.0, 0.0],
    malate: [1.0, 0.0, 0.0, 0.0, 0.0],
  };
}

export function computeTcaJacobianAndSpectrum(
  pyruvate_mid,
  ratios,
  observed_metabolites = ["citrate", "glutamate", "succinate", "malate"],
  {
    positional_weights = UNIFORM_POSITIONAL_WEIGHTS,
    co2_labeled_frac = 0.0,
    pc_oaa_scrambling = 0.5,
    eps = 1e-5,
    rank_tol = 1e-10,
  } = {},
) {
  const obsKeys = Array.from(observed_metabolites);
  const theta0 = TCA_PARAM_NAMES.map((k) => ratios[k]);
  const nPar = 5;

  function evalVec(th) {
    const rObj = {
      alpha_pdh: th[0],
      phi_pc: th[1],
      phi_unlab_oaa: th[2],
      phi_gln: th[3],
      phi_post_akg: th[4],
    };
    const sol = solveTcaSteadyState(pyruvate_mid, rObj, {
      positional_weights,
      co2_labeled_frac,
      pc_oaa_scrambling,
    });
    const out = [];
    for (const k of obsKeys) out.push(...sol.mids[k]);
    return out;
  }

  const baseVec = evalVec(theta0);
  const nObs = baseVec.length;
  const jacCols = [];
  for (let j = 0; j < nPar; j++) {
    let hiAvail = 1.0 - theta0[j];
    if (j === 1 || j === 2) hiAvail = Math.min(hiAvail, 1.0 - theta0[1] - theta0[2]);
    const loAvail = theta0[j];
    const hp = Math.min(eps, hiAvail);
    const hm = Math.min(eps, loAvail);
    let col;
    if (hp > 1e-12 && hm > 1e-12) {
      const thP = theta0.slice();
      const thM = theta0.slice();
      thP[j] += hp;
      thM[j] -= hm;
      const vp = evalVec(thP);
      const vm = evalVec(thM);
      const invStep = 1.0 / (hp + hm);
      col = vp.map((v, i) => (v - vm[i]) * invStep);
    } else if (hp > 1e-12) {
      const thP = theta0.slice();
      thP[j] += hp;
      const vp = evalVec(thP);
      col = vp.map((v, i) => (v - baseVec[i]) / hp);
    } else if (hm > 1e-12) {
      const thM = theta0.slice();
      thM[j] -= hm;
      const vm = evalVec(thM);
      col = baseVec.map((v, i) => (v - vm[i]) / hm);
    } else {
      col = new Array(nObs).fill(0.0);
    }
    jacCols.push(col);
  }

  const jtj = Array.from({ length: nPar }, () => new Array(nPar).fill(0.0));
  for (let a = 0; a < nPar; a++) {
    for (let b = a; b < nPar; b++) {
      let dot = 0.0;
      for (let i = 0; i < nObs; i++) dot += jacCols[a][i] * jacCols[b][i];
      jtj[a][b] = dot;
      jtj[b][a] = dot;
    }
  }
  const { eigenvalues, eigenvectors } = symmetricJacobiEigen(jtj);
  const lmax = Math.max(eigenvalues[0], 0.0);
  const lmin = eigenvalues[nPar - 1];
  const ref = Math.max(lmax, 1.0);
  const effective_rank = eigenvalues.filter((ev) => ev > rank_tol * ref).length;
  const condition_number_jtj = lmax <= 0.0 || lmin <= rank_tol * ref ? null : lmax / lmin;
  const smallest_eigenvector = {};
  for (let i = 0; i < nPar; i++) smallest_eigenvector[TCA_PARAM_NAMES[i]] = eigenvectors[i][nPar - 1];

  return {
    observed_metabolites: obsKeys,
    n_obs_bins: nObs,
    n_params: nPar,
    param_names: Array.from(TCA_PARAM_NAMES),
    jtj_eigenvalues: eigenvalues,
    lambda_max: lmax,
    lambda_min: lmin,
    effective_rank,
    condition_number_jtj,
    smallest_eigenvector,
  };
}

export function decomposeG6pShuffling(glucose_mid, g6p_mid) {
  const glc = validateMid(glucose_mid, 7, "glucose_mid");
  const g6p = validateMid(g6p_mid, 7, "g6p_mid");
  const glc_m6 = glc[6];
  const g6p_m6 = g6p[6];
  const f_hk_raw = glc_m6 > 1e-12 ? g6p_m6 / glc_m6 : null;
  const f_hk = f_hk_raw !== null ? Math.min(Math.max(f_hk_raw, 0.0), 1.0) : 0.0;

  const intermediate_excess_bins = {};
  let f_shuf_raw = 0.0;
  for (let k = 1; k <= 5; k++) {
    const ex = Math.max(0.0, g6p[k] - f_hk * glc[k]);
    intermediate_excess_bins[`m+${k}`] = ex;
    f_shuf_raw += ex;
  }
  const f_shuf = Math.min(f_shuf_raw, Math.max(0.0, 1.0 - f_hk));
  const f_glycog = Math.max(0.0, 1.0 - f_hk - f_shuf);
  return {
    glc_m6,
    g6p_m6,
    g6p_m3: g6p[3],
    g6p_m4: g6p[4],
    g6p_m4_minus_m3: g6p[4] - g6p[3],
    g6p_m4_gt_m3: g6p[4] > g6p[3],
    f_hk_raw,
    f_hk,
    f_shuf_raw,
    f_shuf,
    f_glycog,
    fraction_sum: f_hk + f_shuf + f_glycog,
    intermediate_excess_bins,
  };
}

const EXP_SAFE_MAX = 700.0;
function expSafe(m) {
  if (m >= -EXP_SAFE_MAX && m <= EXP_SAFE_MAX) return Math.exp(m);
  if (m > EXP_SAFE_MAX) return Math.exp(m - EXP_SAFE_MAX) * Math.exp(EXP_SAFE_MAX);
  return Math.exp(m + EXP_SAFE_MAX) * Math.exp(-EXP_SAFE_MAX);
}
function expm1OverX(z) {
  if (Math.abs(z) < 1e-7) return 1.0 + z * (0.5 + z * (1.0 / 6.0 + z / 24.0));
  return Math.expm1(z) / z;
}
function dd1Exp(x, y) {
  const z = x - y;
  if (z === 0.0) return expSafe(y);
  if (z > EXP_SAFE_MAX) return expSafe(x) / z;
  if (y > EXP_SAFE_MAX) {
    if (z > 0.0) return Math.exp(y - EXP_SAFE_MAX) * expm1OverX(z) * Math.exp(EXP_SAFE_MAX);
    return ((Math.exp(y - EXP_SAFE_MAX) * (1.0 - Math.exp(z))) / -z) * Math.exp(EXP_SAFE_MAX);
  }
  return Math.exp(y) * expm1OverX(z);
}
function dd2Exp(x, y, z) {
  const [a, b, c] = [x, y, z].sort((u, v) => u - v);
  const span = c - a;
  if (span <= 0.05) {
    const m = (a + b + c) / 3.0;
    const da = a - m;
    const db = b - m;
    const dc = c - m;
    const pA = [1.0];
    for (let i = 0; i < 9; i++) pA.push(pA[pA.length - 1] * da);
    const qAb = new Array(10).fill(0.0);
    let acc = 0.0;
    for (let n = 0; n < 10; n++) {
      acc = acc * db + pA[n];
      qAb[n] = acc;
    }
    const hN = new Array(10).fill(0.0);
    acc = 0.0;
    for (let n = 0; n < 10; n++) {
      acc = acc * dc + qAb[n];
      hN[n] = acc;
    }
    let total = 0.0;
    let fact = 2.0;
    for (let n = 0; n < 10; n++) {
      total += hN[n] / fact;
      fact *= n + 3;
    }
    if (m > EXP_SAFE_MAX) return Math.exp(m - EXP_SAFE_MAX) * total * Math.exp(EXP_SAFE_MAX);
    if (m < -EXP_SAFE_MAX) return Math.exp(m + EXP_SAFE_MAX) * total * Math.exp(-EXP_SAFE_MAX);
    return expSafe(m) * total;
  }
  const hi = dd1Exp(c, b);
  const lo = dd1Exp(b, a);
  if (c <= EXP_SAFE_MAX && !(hi === Infinity && lo === Infinity)) {
    return (hi - lo) / span;
  }
  const ac = a - c;
  const bc = b - c;
  let scaled;
  if (a === b) {
    scaled = (1.0 - Math.exp(ac) * (1.0 - ac)) / (ac * ac);
  } else if (b === c) {
    scaled = (Math.exp(ac) - 1.0 - ac) / (ac * ac);
  } else {
    scaled = Math.exp(ac) / ((a - b) * ac) + Math.exp(bc) / ((b - a) * bc) + 1.0 / ((c - a) * (c - b));
  }
  return expSafe(c) * scaled;
}

export function evalThreeCompartmentTransfer(
  times_min,
  { e_inf, k_b, k_bp, gamma_bp, k_pe, gamma_pe },
) {
  const blood = [];
  const placenta = [];
  const embryo = [];
  for (const t of times_min) {
    if (t === 0.0) {
      blood.push(0.0);
      placenta.push(0.0);
      embryo.push(0.0);
      continue;
    }
    const g1_b = -Math.expm1(-k_b * t);
    const g1_p = -Math.expm1(-k_bp * t);
    const phi1_bp = t * dd1Exp(-k_b * t, -k_bp * t);
    const g2_bp = g1_p - k_bp * phi1_bp;

    const g1_e = -Math.expm1(-k_pe * t);
    const phi1_pe = t * dd1Exp(-k_bp * t, -k_pe * t);
    const g2_pe = g1_e - k_pe * phi1_pe;
    const phi2_bpe = t * t * dd2Exp(-k_b * t, -k_bp * t, -k_pe * t);
    const g3_bpe = g2_pe - k_bp * k_pe * phi2_bpe;

    blood.push(e_inf * g1_b);
    placenta.push(e_inf * gamma_bp * g2_bp);
    embryo.push(e_inf * gamma_bp * gamma_pe * g3_bpe);
  }
  return { blood, placenta, embryo };
}
