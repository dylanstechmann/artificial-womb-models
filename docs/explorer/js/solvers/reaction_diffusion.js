/**
 * 1D Coupled O2 / Glucose / Lactate / CO2 Reaction-Diffusion & Krogh-Radius FVM PDE Solver.
 * 1:1 float64 port of src/wombmodels/physics/reaction_diffusion.py (Decision D29 Wave C Module 2A).
 *
 * Units:
 * - Concentrations c_s: mol/m^3 == mM
 * - Coordinate r: m (1 um = 1e-6 m)
 * - Diffusivities D_s: m^2/s
 * - Reaction rates q: mM/s
 * - Mass-transfer coefficient k_m: m/s
 *
 * Computational biophysics model only; establishes no clinical setpoints,
 * biological validation, or culture protocol instructions.
 */

import { solveDavenportBufferPh, validateFinite } from "./_math.js";

export const ALPHA_O2_MM_PER_MMHG = 1.35e-3;
export const ALPHA_CO2_MM_PER_MMHG = 0.0306;
export const P_H2O_37C_MMHG = 47.07;
export const PK1_PRIME_37C = 6.10;
export const ATM_MMHG = 760.0;
export const MBAR_TO_MMHG = 0.75006168;
export const PSI_TO_MBAR = 68.94757293168;

export const DEFAULT_HCO3_BATH_MM = 24.0;
export const DEFAULT_BETA_NB_MM_PER_PH = 15.0;

export const DEFAULT_DIFFUSIVITIES = Object.freeze({
  d_o2_m2_s: 2.0e-9,
  d_glc_m2_s: 6.0e-10,
  d_lac_m2_s: 8.0e-10,
  d_co2_m2_s: 1.6e-9,
});

export const DEFAULT_O2_HYPOXIA_THRESHOLD_MM = 0.005;
export const DEFAULT_GLC_DEPLETION_THRESHOLD_MM = 0.5;
export const DEFAULT_LAC_TOXICITY_THRESHOLD_MM = 10.0;
export const DEFAULT_PH_ACIDOSIS_THRESHOLD = 7.15;

const SOLVER_STALL_ABS_FLOOR = 1e-10;
const SOLVER_STALL_TOL_FACTOR = 1000.0;
const SOLVER_STALL_REL_IMPROVEMENT = 0.1;

export const METABOLIC_DEMAND_PRESETS = Object.freeze({
  low: Object.freeze({
    vmax_o2_mM_s: 0.010,
    km_o2_mM: 0.005,
    km_glc_ox_mM: 0.25,
    v_gly_aerobic_mM_s: 0.006,
    v_gly_pasteur_mM_s: 0.008,
    kp_o2_mM: 0.015,
    km_glc_gly_mM: 0.50,
    rq_ox: 1.0,
    beta_buf: 0.0,
  }),
  nominal: Object.freeze({
    vmax_o2_mM_s: 0.025,
    km_o2_mM: 0.005,
    km_glc_ox_mM: 0.25,
    v_gly_aerobic_mM_s: 0.015,
    v_gly_pasteur_mM_s: 0.015,
    kp_o2_mM: 0.015,
    km_glc_gly_mM: 0.50,
    rq_ox: 1.0,
    beta_buf: 0.0,
  }),
  high: Object.freeze({
    vmax_o2_mM_s: 0.050,
    km_o2_mM: 0.005,
    km_glc_ox_mM: 0.25,
    v_gly_aerobic_mM_s: 0.030,
    v_gly_pasteur_mM_s: 0.030,
    kp_o2_mM: 0.015,
    km_glc_gly_mM: 0.50,
    rq_ox: 1.0,
    beta_buf: 0.0,
  }),
});

export function kineticsWithBetaBuf(kinetics, beta_buf) {
  const b = validateFinite(beta_buf, "beta_buf", { nonneg: true, maxAbs: 1.0 });
  if (b > 1.0) throw new RangeError(`beta_buf must lie in [0, 1]: ${beta_buf}`);
  return { ...kinetics, beta_buf: b };
}

export function gasPhaseToBath({
  f_o2,
  f_co2 = 0.05,
  gauge_pressure_mbar = 0.0,
  c_glc_mM = 22.2,
  c_lac_mM = 0.0,
  hco3_bath_mM = DEFAULT_HCO3_BATH_MM,
  beta_nb_mM_per_pH = DEFAULT_BETA_NB_MM_PER_PH,
  pk1_prime = PK1_PRIME_37C,
  label = "",
}) {
  const fo2 = validateFinite(f_o2, "f_o2", { nonneg: true, maxAbs: 1.0 });
  const fco2 = validateFinite(f_co2, "f_co2", { positive: true, maxAbs: 1.0 });
  if (fo2 + fco2 > 1.0 + 1e-12) {
    throw new RangeError(`Gas fractions f_o2 + f_co2 exceed 1.0: ${fo2} + ${fco2}`);
  }
  const pg = validateFinite(gauge_pressure_mbar, "gauge_pressure_mbar", { maxAbs: 20_000.0 });
  const p_abs_mmHg = ATM_MMHG + MBAR_TO_MMHG * pg;
  const p_dry_mmHg = p_abs_mmHg - P_H2O_37C_MMHG;
  if (p_dry_mmHg <= 0.0) {
    throw new RangeError(`Dry gas pressure must be positive; got ${p_dry_mmHg}`);
  }
  const c_glc = validateFinite(c_glc_mM, "c_glc_mM", { nonneg: true, maxAbs: 1e4 });
  const c_lac = validateFinite(c_lac_mM, "c_lac_mM", { nonneg: true, maxAbs: 1e4 });
  const hco3 = validateFinite(hco3_bath_mM, "hco3_bath_mM", { positive: true, maxAbs: 1e4 });
  const beta_nb = validateFinite(beta_nb_mM_per_pH, "beta_nb_mM_per_pH", { positive: true, maxAbs: 1e4 });
  const pk1 = validateFinite(pk1_prime, "pk1_prime", { positive: true, maxAbs: 14.0 });

  const po2_mmHg = fo2 * p_dry_mmHg;
  const pco2_mmHg = fco2 * p_dry_mmHg;
  const c_o2_mM = ALPHA_O2_MM_PER_MMHG * po2_mmHg;
  const c_co2_mM = ALPHA_CO2_MM_PER_MMHG * pco2_mmHg;
  const ph_bath = pk1 + Math.log10(hco3 / c_co2_mM);

  return {
    c_o2_mM,
    c_glc_mM: c_glc,
    c_lac_mM: c_lac,
    c_co2_mM,
    p_abs_mmHg,
    p_dry_mmHg,
    po2_mmHg,
    pco2_mmHg,
    hco3_bath_mM: hco3,
    ph_bath,
    beta_nb_mM_per_pH: beta_nb,
    pk1_prime: pk1,
    gauge_pressure_mbar: pg,
    label,
  };
}

export function directPo2Bath({
  po2_mmHg,
  pco2_mmHg = 38.0,
  c_glc_mM = 5.5,
  c_lac_mM = 1.0,
  hco3_bath_mM = DEFAULT_HCO3_BATH_MM,
  beta_nb_mM_per_pH = DEFAULT_BETA_NB_MM_PER_PH,
  pk1_prime = PK1_PRIME_37C,
  label = "",
}) {
  const po2 = validateFinite(po2_mmHg, "po2_mmHg", { nonneg: true, maxAbs: 1e4 });
  const pco2 = validateFinite(pco2_mmHg, "pco2_mmHg", { positive: true, maxAbs: 1e4 });
  const c_glc = validateFinite(c_glc_mM, "c_glc_mM", { nonneg: true, maxAbs: 1e4 });
  const c_lac = validateFinite(c_lac_mM, "c_lac_mM", { nonneg: true, maxAbs: 1e4 });
  const hco3 = validateFinite(hco3_bath_mM, "hco3_bath_mM", { positive: true, maxAbs: 1e4 });
  const beta_nb = validateFinite(beta_nb_mM_per_pH, "beta_nb_mM_per_pH", { positive: true, maxAbs: 1e4 });
  const pk1 = validateFinite(pk1_prime, "pk1_prime", { positive: true, maxAbs: 14.0 });

  const c_o2_mM = ALPHA_O2_MM_PER_MMHG * po2;
  const c_co2_mM = ALPHA_CO2_MM_PER_MMHG * pco2;
  const ph_bath = pk1 + Math.log10(hco3 / c_co2_mM);
  return {
    c_o2_mM,
    c_glc_mM: c_glc,
    c_lac_mM: c_lac,
    c_co2_mM,
    p_abs_mmHg: ATM_MMHG,
    p_dry_mmHg: ATM_MMHG - P_H2O_37C_MMHG,
    po2_mmHg: po2,
    pco2_mmHg: pco2,
    hco3_bath_mM: hco3,
    ph_bath,
    beta_nb_mM_per_pH: beta_nb,
    pk1_prime: pk1,
    gauge_pressure_mbar: 0.0,
    label,
  };
}

export function solveDavenportPh(
  c_co2_mM,
  delta_lac_mM,
  {
    hco3_bath_mM = DEFAULT_HCO3_BATH_MM,
    ph_bath = 7.44,
    beta_nb_mM_per_pH = DEFAULT_BETA_NB_MM_PER_PH,
    pk1_prime = PK1_PRIME_37C,
    tol = 1e-13,
    max_iter = 80,
  } = {},
) {
  const cCo2 = validateFinite(c_co2_mM, "c_co2_mM", { nonneg: true, maxAbs: 1e6 });
  const dLac = validateFinite(delta_lac_mM, "delta_lac_mM", { maxAbs: 1e6 });
  const hco3B = validateFinite(hco3_bath_mM, "hco3_bath_mM", { positive: true, maxAbs: 1e6 });
  const phB = validateFinite(ph_bath, "ph_bath", { positive: true, maxAbs: 14.0 });
  const betaNb = validateFinite(beta_nb_mM_per_pH, "beta_nb_mM_per_pH", { positive: true, maxAbs: 1e6 });
  const target = hco3B - dLac;
  const [ph, hco3mM] = solveDavenportBufferPh(cCo2, target, phB, betaNb, pk1_prime, {
    tol,
    maxIter: max_iter,
    minPh: null,
    maxPh: null,
  });
  const abs_residual = Math.abs(hco3mM + betaNb * (ph - phB) - target);
  return { ph, abs_residual };
}

function reactionRatesAndJacobian(c_o2, c_glc, kin) {
  const o2 = c_o2 > 0.0 ? c_o2 : 0.0;
  const glc = c_glc > 0.0 ? c_glc : 0.0;

  const denom_o2 = kin.km_o2_mM + o2;
  const m_o2 = o2 / denom_o2;
  const dm_o2 = kin.km_o2_mM / (denom_o2 * denom_o2);

  const denom_gox = kin.km_glc_ox_mM + glc;
  const m_gox = glc / denom_gox;
  const dm_gox = kin.km_glc_ox_mM / (denom_gox * denom_gox);

  const denom_ggly = kin.km_glc_gly_mM + glc;
  const m_ggly = glc / denom_ggly;
  const dm_ggly = kin.km_glc_gly_mM / (denom_ggly * denom_ggly);

  const denom_p = kin.kp_o2_mM + o2;
  const pasteur_rate = kin.v_gly_aerobic_mM_s + kin.v_gly_pasteur_mM_s * (kin.kp_o2_mM / denom_p);
  const dpasteur_do2 = -kin.v_gly_pasteur_mM_s * kin.kp_o2_mM / (denom_p * denom_p);

  const q_o2 = kin.vmax_o2_mM_s * m_o2 * m_gox;
  const q_gly = pasteur_rate * m_ggly;

  const dq_o2_do2 = kin.vmax_o2_mM_s * dm_o2 * m_gox;
  const dq_o2_dglc = kin.vmax_o2_mM_s * m_o2 * dm_gox;

  const dnglc_do2 = dq_o2_do2 / 6.0 + dpasteur_do2 * m_ggly;
  const dnglc_dglc = dq_o2_dglc / 6.0 + pasteur_rate * dm_ggly;
  return [q_o2, q_gly, dq_o2_do2, dq_o2_dglc, dnglc_do2, dnglc_dglc];
}

function buildFvmMesh(r_inner_m, r_outer_m, n_cells, geometry) {
  if (![0, 1, 2].includes(geometry)) {
    throw new RangeError(`geometry must be 0, 1, or 2: ${geometry}`);
  }
  if (!Number.isInteger(n_cells) || n_cells < 4 || n_cells > 4096) {
    throw new RangeError(`n_cells must be integer in [4, 4096]: ${n_cells}`);
  }
  const rin = validateFinite(r_inner_m, "r_inner_m", { nonneg: true, maxAbs: 1.0 });
  const rout = validateFinite(r_outer_m, "r_outer_m", { positive: true, maxAbs: 1.0 });
  if (rout <= rin) throw new RangeError(`r_outer_m (${rout}) must exceed r_inner_m (${rin})`);

  const omega = geometry === 0 ? 1.0 : geometry === 1 ? 2.0 * Math.PI : 4.0 * Math.PI;
  const h = (rout - rin) / n_cells;
  const r_nodes = new Array(n_cells + 1);
  for (let i = 0; i <= n_cells; i++) r_nodes[i] = rin + i * h;
  r_nodes[n_cells] = rout;

  const r_faces = new Array(n_cells);
  const face_areas = new Array(n_cells);
  for (let i = 0; i < n_cells; i++) {
    const rf = 0.5 * (r_nodes[i] + r_nodes[i + 1]);
    r_faces[i] = rf;
    face_areas[i] = omega * (rf ** geometry);
  }
  const gp1 = geometry + 1;
  const coeff = omega / gp1;
  const volumes = new Array(n_cells + 1);
  for (let i = 0; i <= n_cells; i++) {
    const r_left = i === 0 ? rin : r_faces[i - 1];
    const r_right = i === n_cells ? rout : r_faces[i];
    volumes[i] = coeff * ((r_right ** gp1) - (r_left ** gp1));
  }
  return { r_nodes, face_areas, volumes, h };
}

function thomasScalar(lower, diag, upper, rhs) {
  const n = diag.length;
  const cStar = new Float64Array(n);
  const dStar = new Float64Array(n);
  const b0 = diag[0];
  if (Math.abs(b0) <= 1e-300) throw new RangeError("Zero pivot in scalar Thomas solver at index 0");
  cStar[0] = n > 1 ? upper[0] / b0 : 0.0;
  dStar[0] = rhs[0] / b0;
  for (let i = 1; i < n; i++) {
    const denom = diag[i] - lower[i] * cStar[i - 1];
    if (Math.abs(denom) <= 1e-300) throw new RangeError(`Zero pivot in scalar Thomas solver at ${i}`);
    const invD = 1.0 / denom;
    cStar[i] = i < n - 1 ? upper[i] * invD : 0.0;
    dStar[i] = (rhs[i] - lower[i] * dStar[i - 1]) * invD;
  }
  const x = new Array(n).fill(0.0);
  x[n - 1] = dStar[n - 1];
  for (let i = n - 2; i >= 0; i--) {
    x[i] = dStar[i] - cStar[i] * x[i + 1];
  }
  return x;
}

function block2Thomas(a0, a1, d00, d01, d10, d11, c0, c1, r0, r1) {
  const n = d00.length;
  const u00 = new Float64Array(n);
  const u01 = new Float64Array(n);
  const u10 = new Float64Array(n);
  const u11 = new Float64Array(n);
  const y0 = new Float64Array(n);
  const y1 = new Float64Array(n);

  for (let i = 0; i < n; i++) {
    let m00, m01, m10, m11, b0, b1;
    if (i === 0) {
      m00 = d00[0]; m01 = d01[0]; m10 = d10[0]; m11 = d11[0];
      b0 = r0[0]; b1 = r1[0];
    } else {
      const ai0 = a0[i];
      const ai1 = a1[i];
      m00 = d00[i] - ai0 * u00[i - 1];
      m01 = d01[i] - ai0 * u01[i - 1];
      m10 = d10[i] - ai1 * u10[i - 1];
      m11 = d11[i] - ai1 * u11[i - 1];
      b0 = r0[i] - ai0 * y0[i - 1];
      b1 = r1[i] - ai1 * y1[i - 1];
    }
    const det = m00 * m11 - m01 * m10;
    if (Math.abs(det) <= 1e-300 || !Number.isFinite(det)) {
      throw new RangeError(`Singular 2x2 block pivot at node ${i}`);
    }
    const invDet = 1.0 / det;
    const im00 = m11 * invDet;
    const im01 = -m01 * invDet;
    const im10 = -m10 * invDet;
    const im11 = m00 * invDet;
    y0[i] = im00 * b0 + im01 * b1;
    y1[i] = im10 * b0 + im11 * b1;
    if (i < n - 1) {
      const ci0 = c0[i];
      const ci1 = c1[i];
      u00[i] = im00 * ci0;
      u01[i] = im01 * ci1;
      u10[i] = im10 * ci0;
      u11[i] = im11 * ci1;
    }
  }
  const x0 = new Array(n).fill(0.0);
  const x1 = new Array(n).fill(0.0);
  x0[n - 1] = y0[n - 1];
  x1[n - 1] = y1[n - 1];
  for (let i = n - 2; i >= 0; i--) {
    const xn0 = x0[i + 1];
    const xn1 = x1[i + 1];
    x0[i] = y0[i] - (u00[i] * xn0 + u01[i] * xn1);
    x1[i] = y1[i] - (u10[i] * xn0 + u11[i] * xn1);
  }
  return [x0, x1];
}

function parseRobinKm(bc_type, k_mass_m_s) {
  if (bc_type !== "dirichlet" && bc_type !== "robin") {
    throw new RangeError(`bc_type must be 'dirichlet' or 'robin': ${bc_type}`);
  }
  if (bc_type === "dirichlet") return null;
  if (k_mass_m_s === null || k_mass_m_s === undefined) {
    throw new RangeError("bc_type='robin' requires positive k_mass_m_s");
  }
  if (Array.isArray(k_mass_m_s)) {
    if (k_mass_m_s.length !== 4) throw new RangeError("k_mass_m_s array must have length 4");
    return k_mass_m_s.map((v, i) => validateFinite(v, `k_mass_m_s[${i}]`, { positive: true, maxAbs: 1e3 }));
  }
  const km = validateFinite(k_mass_m_s, "k_mass_m_s", { positive: true, maxAbs: 1e3 });
  return [km, km, km, km];
}

function solveScalarPerturbation({ diffusivity, face_areas, volumes, h, source_rates, bc_index, bc_area, km_robin }) {
  const n_nodes = volumes.length;
  const n_cells = n_nodes - 1;
  const k_faces = new Float64Array(n_cells);
  for (let i = 0; i < n_cells; i++) k_faces[i] = (diffusivity * face_areas[i]) / h;

  const lower = new Float64Array(n_nodes);
  const diag = new Float64Array(n_nodes);
  const upper = new Float64Array(n_nodes);
  const rhs = new Float64Array(n_nodes);

  for (let i = 0; i < n_nodes; i++) {
    if (km_robin === null && i === bc_index) {
      diag[i] = 1.0;
      rhs[i] = 0.0;
      continue;
    }
    const kl = i > 0 ? k_faces[i - 1] : 0.0;
    const kr = i < n_cells ? k_faces[i] : 0.0;
    lower[i] = -kl;
    upper[i] = -kr;
    let d_val = kl + kr;
    if (km_robin !== null && i === bc_index) d_val += bc_area * km_robin;
    diag[i] = d_val;
    rhs[i] = volumes[i] * source_rates[i];
  }
  return thomasScalar(lower, diag, upper, rhs);
}

/**
 * Solve the steady-state 1D coupled 4-species (O2, Glc, Lac, CO2) conservative FVM PDE.
 */
export function solveSteadyState({
  r_outer_m,
  bath,
  kinetics,
  diffusivities = DEFAULT_DIFFUSIVITIES,
  geometry = 2,
  r_inner_m = 0.0,
  n_cells = 36,
  bc_type = "dirichlet",
  k_mass_m_s = null,
  biot = null,
  biot_ref_radius_m = 300e-6,
  tol = 1e-13,
  max_iter = 200,
  hypoxia_threshold_mM = DEFAULT_O2_HYPOXIA_THRESHOLD_MM,
  _compute_full_ph = true,
  _init_dc = null,
  _alt_beta_buf = null,
}) {
  const diffs = { ...DEFAULT_DIFFUSIVITIES, ...diffusivities };
  let effBcType = bc_type;
  let effKm = k_mass_m_s;
  if (biot !== null && biot !== undefined && Number.isFinite(biot) && biot > 0) {
    effBcType = "robin";
    effKm = [
      (biot * diffs.d_o2_m2_s) / biot_ref_radius_m,
      (biot * diffs.d_glc_m2_s) / biot_ref_radius_m,
      (biot * diffs.d_lac_m2_s) / biot_ref_radius_m,
      (biot * diffs.d_co2_m2_s) / biot_ref_radius_m,
    ];
  }
  const km_tuple = parseRobinKm(effBcType, effKm);
  const tol_f = validateFinite(tol, "tol", { positive: true, maxAbs: 1e-4 });
  const hypox_thr = validateFinite(hypoxia_threshold_mM, "hypoxia_threshold_mM", { nonneg: true, maxAbs: 1e3 });

  const annular = r_inner_m > 0.0;
  if (annular && geometry !== 1) {
    throw new RangeError("Annular Krogh cylinder mode (r_inner_m > 0) requires geometry=1");
  }
  const { r_nodes, face_areas, volumes, h } = buildFvmMesh(r_inner_m, r_outer_m, n_cells, geometry);
  const n_nodes = n_cells + 1;
  const omega = geometry === 0 ? 1.0 : geometry === 1 ? 2.0 * Math.PI : 4.0 * Math.PI;
  const bc_index = annular ? 0 : n_cells;
  const bc_radius = annular ? r_inner_m : r_outer_m;
  const bc_area = omega * (bc_radius ** geometry);
  const is_dirichlet = km_tuple === null;

  const k_o2 = new Array(n_cells);
  const k_glc = new Array(n_cells);
  for (let i = 0; i < n_cells; i++) {
    k_o2[i] = (diffs.d_o2_m2_s * face_areas[i]) / h;
    k_glc[i] = (diffs.d_glc_m2_s * face_areas[i]) / h;
  }

  let dc_o2 = _init_dc ? _init_dc[0].slice() : new Array(n_nodes).fill(0.0);
  let dc_glc = _init_dc ? _init_dc[1].slice() : new Array(n_nodes).fill(0.0);
  if (is_dirichlet) {
    dc_o2[bc_index] = 0.0;
    dc_glc[bc_index] = 0.0;
  }

  const tau_o2 = (bath.c_o2_mM + kinetics.km_o2_mM) / Math.max(kinetics.vmax_o2_mM_s, 1e-30);
  const max_glc_rate = kinetics.vmax_o2_mM_s / 6.0 + kinetics.v_gly_aerobic_mM_s + kinetics.v_gly_pasteur_mM_s;
  const tau_glc = (bath.c_glc_mM + kinetics.km_glc_gly_mM) / Math.max(max_glc_rate, 1e-30);
  const domain_len = r_outer_m - r_inner_m;
  const tau_diff = (domain_len * domain_len) / Math.max(diffs.d_o2_m2_s, diffs.d_glc_m2_s);
  let dtau = Math.max(1e-6, 0.5 * Math.min(tau_o2, tau_glc, tau_diff));

  const scale_o2 = bath.c_o2_mM > 1e-3 ? bath.c_o2_mM : 1e-3;
  const scale_glc = bath.c_glc_mM > 1e-3 ? bath.c_glc_mM : 1e-3;
  const inv_scale_o2 = 1.0 / scale_o2;
  const inv_scale_glc = 1.0 / scale_glc;
  const bath_o2 = bath.c_o2_mM;
  const bath_glc = bath.c_glc_mM;
  const km0_area = km_tuple !== null ? bc_area * km_tuple[0] : 0.0;
  const km1_area = km_tuple !== null ? bc_area * km_tuple[1] : 0.0;
  const eps_o2_floor = 1e-12 * scale_o2;
  const eps_glc_floor = 1e-12 * scale_glc;

  function evalResidualAndJac(doVec, dgVec) {
    const ro = new Array(n_nodes).fill(0.0);
    const rg = new Array(n_nodes).fill(0.0);
    const j00 = new Array(n_nodes).fill(0.0);
    const j01 = new Array(n_nodes).fill(0.0);
    const j10 = new Array(n_nodes).fill(0.0);
    const j11 = new Array(n_nodes).fill(0.0);
    let max_scaled = 0.0;

    for (let i = 0; i < n_nodes; i++) {
      if (is_dirichlet && i === bc_index) {
        const r0_i = doVec[i];
        const r1_i = dgVec[i];
        ro[i] = r0_i;
        rg[i] = r1_i;
        j00[i] = 1.0;
        j11[i] = 1.0;
        const s0 = Math.abs(r0_i) * inv_scale_o2;
        const s1 = Math.abs(r1_i) * inv_scale_glc;
        const sVal = s0 > s1 ? s0 : s1;
        if (sVal > max_scaled) max_scaled = sVal;
        continue;
      }
      const kl_o = i > 0 ? k_o2[i - 1] : 0.0;
      const kr_o = i < n_cells ? k_o2[i] : 0.0;
      const kl_g = i > 0 ? k_glc[i - 1] : 0.0;
      const kr_g = i < n_cells ? k_glc[i] : 0.0;
      const bo = km_tuple !== null && i === bc_index ? km0_area : 0.0;
      const bg = km_tuple !== null && i === bc_index ? km1_area : 0.0;

      const do_i = doVec[i];
      const dg_i = dgVec[i];
      const sum_ko = kl_o + kr_o + bo;
      const sum_kg = kl_g + kr_g + bg;
      let diff_o = sum_ko * do_i;
      if (i > 0) diff_o -= kl_o * doVec[i - 1];
      if (i < n_cells) diff_o -= kr_o * doVec[i + 1];

      let diff_g = sum_kg * dg_i;
      if (i > 0) diff_g -= kl_g * dgVec[i - 1];
      if (i < n_cells) diff_g -= kr_g * dgVec[i + 1];

      const co_i = bath_o2 + do_i > 0.0 ? bath_o2 + do_i : 0.0;
      const cg_i = bath_glc + dg_i > 0.0 ? bath_glc + dg_i : 0.0;
      const [q_o2, q_gly, dqo_do, dqo_dg, dnglc_do, dnglc_dg] = reactionRatesAndJacobian(co_i, cg_i, kinetics);
      const nglc = q_o2 / 6.0 + q_gly;

      const vi = volumes[i];
      const r0_i = diff_o + vi * q_o2;
      const r1_i = diff_g + vi * nglc;
      ro[i] = r0_i;
      rg[i] = r1_i;
      j00[i] = sum_ko + vi * dqo_do;
      j01[i] = vi * dqo_dg;
      j10[i] = vi * dnglc_do;
      j11[i] = sum_kg + vi * dnglc_dg;

      const ao = Math.abs(do_i) < eps_o2_floor ? eps_o2_floor : Math.abs(do_i);
      let fso = vi * q_o2;
      const fso2 = sum_ko * ao;
      if (fso2 > fso) fso = fso2;
      if (fso < 1e-30) fso = 1e-30;

      const ag = Math.abs(dg_i) < eps_glc_floor ? eps_glc_floor : Math.abs(dg_i);
      let fsg = vi * nglc;
      const fsg2 = sum_kg * ag;
      if (fsg2 > fsg) fsg = fsg2;
      if (fsg < 1e-30) fsg = 1e-30;

      const s0 = Math.abs(r0_i) / fso;
      const s1 = Math.abs(r1_i) / fsg;
      const sVal = s0 > s1 ? s0 : s1;
      if (sVal > max_scaled) max_scaled = sVal;
    }
    return { ro, rg, j00, j01, j10, j11, max_scaled };
  }

  const a0 = new Array(n_nodes).fill(0.0);
  const a1 = new Array(n_nodes).fill(0.0);
  const c0 = new Array(n_nodes).fill(0.0);
  const c1 = new Array(n_nodes).fill(0.0);
  for (let i = 0; i < n_nodes; i++) {
    if (is_dirichlet && i === bc_index) continue;
    if (i > 0) {
      a0[i] = -k_o2[i - 1];
      a1[i] = -k_glc[i - 1];
    }
    if (i < n_cells) {
      c0[i] = -k_o2[i];
      c1[i] = -k_glc[i];
    }
  }

  let state = evalResidualAndJac(dc_o2, dc_glc);
  const init_res = Math.max(state.max_scaled, 1e-12);
  const init_res_raw = Math.max(state.max_scaled, 1e-300);
  let newton_mode = _init_dc !== null || state.max_scaled < 1e-2 * init_res;
  let converged = state.max_scaled <= tol_f;
  let iters = 0;
  let best_res = state.max_scaled;
  let best_dc_o2 = dc_o2.slice();
  let best_dc_glc = dc_glc.slice();
  let accepted_best_iterate = false;

  for (let it = 1; it <= max_iter; it++) {
    if (converged) break;
    iters = it;
    if (!newton_mode && state.max_scaled < 1e-2 * init_res) newton_mode = true;

    const d00 = state.j00.slice();
    const d01 = state.j01.slice();
    const d10 = state.j10.slice();
    const d11 = state.j11.slice();
    if (!newton_mode) {
      const inv_dtau = 1.0 / dtau;
      for (let i = 0; i < n_nodes; i++) {
        if (is_dirichlet && i === bc_index) continue;
        const m_i = volumes[i] * inv_dtau;
        d00[i] += m_i;
        d11[i] += m_i;
      }
    }
    const rhs0 = state.ro.map((v) => -v);
    const rhs1 = state.rg.map((v) => -v);
    const [do2, dglc] = block2Thomas(a0, a1, d00, d01, d10, d11, c0, c1, rhs0, rhs1);

    const gamma = newton_mode ? 0.99 : 0.95;
    let alpha_max = 1.0;
    const neg_bath_o2 = -bath_o2;
    const neg_bath_glc = -bath_glc;
    for (let i = 0; i < n_nodes; i++) {
      if (is_dirichlet && i === bc_index) continue;
      const co_i = bath_o2 + dc_o2[i] > 0.0 ? bath_o2 + dc_o2[i] : 0.0;
      const cg_i = bath_glc + dc_glc[i] > 0.0 ? bath_glc + dc_glc[i] : 0.0;
      if (do2[i] < 0.0 && co_i > 0.0) {
        const lim = (-gamma * co_i) / do2[i];
        if (lim < alpha_max) alpha_max = lim;
      }
      if (dglc[i] < 0.0 && cg_i > 0.0) {
        const lim = (-gamma * cg_i) / dglc[i];
        if (lim < alpha_max) alpha_max = lim;
      }
    }
    const alpha = alpha_max < 1e-6 ? 1e-6 : alpha_max > 1.0 ? 1.0 : alpha_max;

    let accepted = false;
    if (newton_mode) {
      let trial_alpha = alpha;
      const step_rel_lim = tol_f * 10.0 > 1e-12 ? tol_f * 10.0 : 1e-12;
      for (let ls = 0; ls < 10; ls++) {
        const cand_do = new Array(n_nodes).fill(0.0);
        const cand_dg = new Array(n_nodes).fill(0.0);
        for (let i = 0; i < n_nodes; i++) {
          if (is_dirichlet && i === bc_index) continue;
          const vo = dc_o2[i] + trial_alpha * do2[i];
          cand_do[i] = vo < neg_bath_o2 ? neg_bath_o2 : vo;
          const vg = dc_glc[i] + trial_alpha * dglc[i];
          cand_dg[i] = vg < neg_bath_glc ? neg_bath_glc : vg;
        }
        const next = evalResidualAndJac(cand_do, cand_dg);
        if (next.max_scaled <= (1.0 - 1e-4 * trial_alpha) * state.max_scaled || next.max_scaled <= tol_f) {
          let step_rel = 0.0;
          for (let i = 0; i < n_nodes; i++) {
            const s0 = Math.abs(cand_do[i] - dc_o2[i]) * inv_scale_o2;
            if (s0 > step_rel) step_rel = s0;
            const s1 = Math.abs(cand_dg[i] - dc_glc[i]) * inv_scale_glc;
            if (s1 > step_rel) step_rel = s1;
          }
          dc_o2 = cand_do;
          dc_glc = cand_dg;
          state = next;
          if (state.max_scaled < best_res) {
            best_res = state.max_scaled;
            best_dc_o2 = dc_o2.slice();
            best_dc_glc = dc_glc.slice();
          }
          accepted = true;
          if (state.max_scaled <= tol_f && step_rel <= step_rel_lim) converged = true;
          break;
        }
        trial_alpha *= 0.5;
      }
      if (!accepted) {
        newton_mode = false;
        dtau = Math.max(1e-6, 0.25 * Math.min(tau_o2, tau_glc, tau_diff));
      }
    } else {
      const cand_do = new Array(n_nodes).fill(0.0);
      const cand_dg = new Array(n_nodes).fill(0.0);
      for (let i = 0; i < n_nodes; i++) {
        if (is_dirichlet && i === bc_index) continue;
        const vo = dc_o2[i] + alpha * do2[i];
        cand_do[i] = vo < neg_bath_o2 ? neg_bath_o2 : vo;
        const vg = dc_glc[i] + alpha * dglc[i];
        cand_dg[i] = vg < neg_bath_glc ? neg_bath_glc : vg;
      }
      const next = evalResidualAndJac(cand_do, cand_dg);
      const prev_res = state.max_scaled;
      dc_o2 = cand_do;
      dc_glc = cand_dg;
      state = next;
      if (state.max_scaled < best_res) {
        best_res = state.max_scaled;
        best_dc_o2 = dc_o2.slice();
        best_dc_glc = dc_glc.slice();
      }
      if (state.max_scaled <= tol_f) {
        converged = true;
      } else if (alpha < 0.25 || state.max_scaled > 1.05 * prev_res) {
        dtau = Math.max(1e-6, 0.5 * dtau);
      } else {
        const ratio = prev_res / Math.max(state.max_scaled, 1e-30);
        dtau = Math.min(1e12, dtau * Math.min(10.0, Math.max(1.5, 2.0 * ratio)));
      }
    }
  }

  let res_norm = state.max_scaled;
  if (!converged) {
    if (
      best_res <= Math.max(SOLVER_STALL_TOL_FACTOR * tol_f, SOLVER_STALL_ABS_FLOOR) &&
      (best_res <= SOLVER_STALL_REL_IMPROVEMENT * init_res_raw || best_res <= SOLVER_STALL_ABS_FLOOR)
    ) {
      dc_o2 = best_dc_o2;
      dc_glc = best_dc_glc;
      res_norm = best_res;
      converged = true;
      accepted_best_iterate = true;
    } else {
      throw new RangeError(`Steady-state (O2, Glc) FVM solver did not converge (res=${res_norm})`);
    }
  }

  const c_o2 = dc_o2.map((d) => Math.max(0.0, bath.c_o2_mM + d));
  const c_glc = dc_glc.map((d) => Math.max(0.0, bath.c_glc_mM + d));

  const r_o2_arr = new Array(n_nodes);
  const r_glc_arr = new Array(n_nodes);
  const r_lac_arr = new Array(n_nodes);
  const r_co2_arr = new Array(n_nodes);
  for (let i = 0; i < n_nodes; i++) {
    const [q_o2, q_gly] = reactionRatesAndJacobian(c_o2[i], c_glc[i], kinetics);
    r_o2_arr[i] = -q_o2;
    r_glc_arr[i] = -(q_o2 / 6.0 + q_gly);
    const r_lac = 2.0 * q_gly;
    r_lac_arr[i] = r_lac;
    r_co2_arr[i] = kinetics.rq_ox * q_o2 + kinetics.beta_buf * r_lac;
  }

  const dc_lac = solveScalarPerturbation({
    diffusivity: diffs.d_lac_m2_s,
    face_areas,
    volumes,
    h,
    source_rates: r_lac_arr,
    bc_index,
    bc_area,
    km_robin: km_tuple === null ? null : km_tuple[2],
  });
  const dc_co2 = solveScalarPerturbation({
    diffusivity: diffs.d_co2_m2_s,
    face_areas,
    volumes,
    h,
    source_rates: r_co2_arr,
    bc_index,
    bc_area,
    km_robin: km_tuple === null ? null : km_tuple[3],
  });
  const c_lac = dc_lac.map((d) => bath.c_lac_mM + d);
  const c_co2 = dc_co2.map((d) => bath.c_co2_mM + d);

  let ph_profile = new Array(n_nodes);
  let max_ph_res = 0.0;
  const idx_ext = annular ? n_nodes - 1 : 0;
  if (_compute_full_ph) {
    for (let i = 0; i < n_nodes; i++) {
      const { ph, abs_residual } = solveDavenportPh(c_co2[i], dc_lac[i], {
        hco3_bath_mM: bath.hco3_bath_mM,
        ph_bath: bath.ph_bath,
        beta_nb_mM_per_pH: bath.beta_nb_mM_per_pH,
        pk1_prime: bath.pk1_prime,
      });
      ph_profile[i] = ph;
      if (abs_residual > max_ph_res) max_ph_res = abs_residual;
    }
  } else {
    const { ph, abs_residual } = solveDavenportPh(c_co2[idx_ext], dc_lac[idx_ext], {
      hco3_bath_mM: bath.hco3_bath_mM,
      ph_bath: bath.ph_bath,
      beta_nb_mM_per_pH: bath.beta_nb_mM_per_pH,
      pk1_prime: bath.pk1_prime,
    });
    ph_profile.fill(ph);
    max_ph_res = abs_residual;
  }

  let min_ph_alt = null;
  if (_alt_beta_buf !== null) {
    const r_co2_alt = new Array(n_nodes);
    for (let i = 0; i < n_nodes; i++) {
      r_co2_alt[i] = -kinetics.rq_ox * r_o2_arr[i] + _alt_beta_buf * r_lac_arr[i];
    }
    const dc_co2_alt = solveScalarPerturbation({
      diffusivity: diffs.d_co2_m2_s,
      face_areas,
      volumes,
      h,
      source_rates: r_co2_alt,
      bc_index,
      bc_area,
      km_robin: km_tuple === null ? null : km_tuple[3],
    });
    min_ph_alt = solveDavenportPh(bath.c_co2_mM + dc_co2_alt[idx_ext], dc_lac[idx_ext], {
      hco3_bath_mM: bath.hco3_bath_mM,
      ph_bath: bath.ph_bath,
      beta_nb_mM_per_pH: bath.beta_nb_mM_per_pH,
      pk1_prime: bath.pk1_prime,
    }).ph;
  }

  const k_lac_face = (diffs.d_lac_m2_s * (annular ? face_areas[0] : face_areas[n_cells - 1])) / h;
  const k_co2_face = (diffs.d_co2_m2_s * (annular ? face_areas[0] : face_areas[n_cells - 1])) / h;
  const k_o2_face = annular ? k_o2[0] : k_o2[n_cells - 1];
  const k_glc_face = annular ? k_glc[0] : k_glc[n_cells - 1];

  let phi_o2_face_in, phi_glc_face_in, phi_lac_face_out, phi_co2_face_out;
  if (annular) {
    phi_o2_face_in = k_o2_face * (dc_o2[0] - dc_o2[1]);
    phi_glc_face_in = k_glc_face * (dc_glc[0] - dc_glc[1]);
    phi_lac_face_out = k_lac_face * (dc_lac[1] - dc_lac[0]);
    phi_co2_face_out = k_co2_face * (dc_co2[1] - dc_co2[0]);
  } else {
    phi_o2_face_in = k_o2_face * (dc_o2[n_nodes - 1] - dc_o2[n_nodes - 2]);
    phi_glc_face_in = k_glc_face * (dc_glc[n_nodes - 1] - dc_glc[n_nodes - 2]);
    phi_lac_face_out = k_lac_face * (dc_lac[n_nodes - 2] - dc_lac[n_nodes - 1]);
    phi_co2_face_out = k_co2_face * (dc_co2[n_nodes - 2] - dc_co2[n_nodes - 1]);
  }

  let phi_o2_total_in, phi_glc_total_in, phi_lac_total_out, phi_co2_total_out;
  if (is_dirichlet) {
    const v_bc = volumes[bc_index];
    phi_o2_total_in = phi_o2_face_in - v_bc * r_o2_arr[bc_index];
    phi_glc_total_in = phi_glc_face_in - v_bc * r_glc_arr[bc_index];
    phi_lac_total_out = phi_lac_face_out + v_bc * r_lac_arr[bc_index];
    phi_co2_total_out = phi_co2_face_out + v_bc * r_co2_arr[bc_index];
  } else {
    phi_o2_total_in = -bc_area * km_tuple[0] * dc_o2[bc_index];
    phi_glc_total_in = -bc_area * km_tuple[1] * dc_glc[bc_index];
    phi_lac_total_out = bc_area * km_tuple[2] * dc_lac[bc_index];
    phi_co2_total_out = bc_area * km_tuple[3] * dc_co2[bc_index];
  }

  function carbonResidual(glcIn, lacOut, co2Out) {
    const lhs = 6.0 * glcIn;
    const rhs = 3.0 * lacOut + (co2Out - kinetics.beta_buf * lacOut) / kinetics.rq_ox;
    const absRes = Math.abs(lhs - rhs);
    const scale = Math.max(Math.abs(lhs), Math.abs(rhs), 1e-30);
    return [absRes, absRes / scale];
  }
  const [c_abs_tot, c_rel_tot] = carbonResidual(phi_glc_total_in, phi_lac_total_out, phi_co2_total_out);
  const [c_abs_face, c_rel_face] = carbonResidual(phi_glc_face_in, phi_lac_face_out, phi_co2_face_out);

  let total_vol = 0.0;
  let hypoxic_vol = 0.0;
  for (let i = 0; i < n_nodes; i++) {
    total_vol += volumes[i];
    if (c_o2[i] <= hypox_thr) hypoxic_vol += volumes[i];
  }

  return {
    geometry,
    annular_krogh: annular,
    bc_type: effBcType,
    r_inner_m,
    r_outer_m,
    n_cells,
    r_m: r_nodes,
    r_um: r_nodes.map((r) => r * 1e6),
    volumes_m3: volumes,
    total_volume_m3: total_vol,
    c_o2_mM: c_o2,
    po2_mmHg: c_o2.map((c) => c / ALPHA_O2_MM_PER_MMHG),
    c_glc_mM: c_glc,
    c_lac_mM: c_lac,
    c_co2_mM: c_co2,
    delta_lac_mM: dc_lac,
    delta_co2_mM: dc_co2,
    _dc_o2_mM: dc_o2,
    _dc_glc_mM: dc_glc,
    _min_ph_alt: min_ph_alt,
    ph: ph_profile,
    min_o2_mM: Math.min(...c_o2),
    min_glc_mM: Math.min(...c_glc),
    max_lac_mM: Math.max(...c_lac),
    max_co2_mM: Math.max(...c_co2),
    min_ph: Math.min(...ph_profile),
    center_o2_mM: annular ? c_o2[n_nodes - 1] : c_o2[0],
    center_glc_mM: annular ? c_glc[n_nodes - 1] : c_glc[0],
    center_lac_mM: annular ? c_lac[n_nodes - 1] : c_lac[0],
    center_ph: annular ? ph_profile[n_nodes - 1] : ph_profile[0],
    hypoxic_volume_fraction: total_vol > 0.0 ? hypoxic_vol / total_vol : 0.0,
    interior_face_fluxes_mol_per_s: {
      o2_in: phi_o2_face_in,
      glc_in: phi_glc_face_in,
      lac_out: phi_lac_face_out,
      co2_out: phi_co2_face_out,
    },
    total_surface_fluxes_mol_per_s: {
      o2_in: phi_o2_total_in,
      glc_in: phi_glc_total_in,
      lac_out: phi_lac_total_out,
      co2_out: phi_co2_total_out,
    },
    carbon_conservation: {
      total_surface_abs_residual_mol_per_s: c_abs_tot,
      total_surface_rel_residual: c_rel_tot,
      interior_face_abs_residual_mol_per_s: c_abs_face,
      interior_face_rel_residual: c_rel_face,
    },
    solver_diagnostics: {
      converged,
      iterations: iters,
      max_scaled_nonlinear_residual: res_norm,
      accepted_best_iterate,
      best_scaled_nonlinear_residual: best_res,
      max_davenport_ph_residual: max_ph_res,
    },
  };
}

/**
 * Simultaneously locate (r_o2, r_lac, r_ph_beta0, r_ph_beta05) via shared bracketing & Illinois refinement.
 */
export function findCriticalRadiiFourThresholds({
  bath,
  kinetics_beta0,
  diffusivities = DEFAULT_DIFFUSIVITIES,
  geometry = 2,
  r_inner_m = 0.0,
  r_min_m = 10e-6,
  r_max_m = 5000e-6,
  n_cells = 24,
  bc_type = "dirichlet",
  k_mass_m_s = null,
  biot = null,
  biot_ref_radius_m = 300e-6,
  o2_threshold_mM = DEFAULT_O2_HYPOXIA_THRESHOLD_MM,
  lac_threshold_mM = DEFAULT_LAC_TOXICITY_THRESHOLD_MM,
  ph_threshold = DEFAULT_PH_ACIDOSIS_THRESHOLD,
  tol_rel = 1e-3,
}) {
  const kin0 = kineticsWithBetaBuf(kinetics_beta0, 0.0);
  const diffs = { ...DEFAULT_DIFFUSIVITIES, ...diffusivities };
  const r_lo = validateFinite(r_min_m, "r_min_m", { positive: true, maxAbs: 1.0 });
  const r_hi = validateFinite(r_max_m, "r_max_m", { positive: true, maxAbs: 1.0 });
  const tol_r = validateFinite(tol_rel, "tol_rel", { positive: true, maxAbs: 0.1 });

  const cache = new Map();
  const stateCache = new Map();

  function evalFour(radius) {
    if (cache.has(radius)) return cache.get(radius);
    let init_dc = null;
    let bestDist = Number.POSITIVE_INFINITY;
    for (const [rr, st] of stateCache.entries()) {
      const dist = Math.abs(Math.log(rr / radius));
      if (dist < bestDist && dist <= 0.92) {
        bestDist = dist;
        init_dc = st;
      }
    }
    const sol = solveSteadyState({
      r_outer_m: radius,
      bath,
      kinetics: kin0,
      diffusivities: diffs,
      geometry,
      r_inner_m,
      n_cells,
      bc_type,
      k_mass_m_s,
      biot,
      biot_ref_radius_m,
      tol: 1e-7,
      _compute_full_ph: false,
      _init_dc: init_dc,
      _alt_beta_buf: 0.5,
    });
    stateCache.set(radius, [sol._dc_o2_mM, sol._dc_glc_mM]);
    const ph05_ext = sol._min_ph_alt;
    const g_o2 = Math.log(Math.max(o2_threshold_mM, 1e-18)) - Math.log(Math.max(sol.min_o2_mM, 1e-18));
    const g_lac = sol.max_lac_mM - lac_threshold_mM;
    const g_ph0 = ph_threshold - sol.min_ph;
    const g_ph05 = ph_threshold - ph05_ext;
    const out = [g_o2, g_lac, g_ph0, g_ph05];
    cache.set(radius, out);
    return out;
  }

  const vHi = evalFour(r_hi);
  if (vHi.every((v) => v < 0.0)) {
    return { r_o2_m: null, r_lac_m: null, r_ph_beta0_m: null, r_ph_beta05_m: null };
  }

  const v_o2_eff = Math.max(kin0.vmax_o2_mM_s, 1e-12);
  const r_guess_o2 = Math.sqrt(Math.max((2.0 * (geometry + 1) * diffs.d_o2_m2_s * Math.max(bath.c_o2_mM, 1e-6)) / v_o2_eff, 1e-12));
  const v_gly_eff = Math.max(kin0.v_gly_aerobic_mM_s + 0.5 * kin0.v_gly_pasteur_mM_s, 1e-12);
  const r_guess_lac = Math.sqrt(
    Math.max((2.0 * (geometry + 1) * diffs.d_lac_m2_s * Math.max(lac_threshold_mM - bath.c_lac_mM, 0.5)) / (2.0 * v_gly_eff), 1e-12),
  );

  function refine(idx, rGuess) {
    if (vHi[idx] < 0.0) return null;
    const evaluated = Array.from(cache.entries()).sort((a, b) => a[0] - b[0]);
    let lo_r = r_lo;
    let lo_f = -1.0;
    let found_lo = false;
    let hi_r = r_hi;
    let hi_f = vHi[idx];
    let found_hi = true;
    for (const [rr, vals] of evaluated) {
      const fv = vals[idx];
      if (fv < 0.0 && rr >= lo_r) {
        lo_r = rr; lo_f = fv; found_lo = true;
      } else if (fv >= 0.0 && rr <= hi_r) {
        hi_r = rr; hi_f = fv; found_hi = true;
      }
    }
    if (r_lo < rGuess && rGuess < r_hi && (!found_lo || hi_r - lo_r > 0.25 * hi_r)) {
      const upperLim = hi_r * 0.99;
      const lowerLim = found_lo ? lo_r * 1.01 : r_lo;
      const gClamped = Math.min(Math.max(rGuess, lowerLim), upperLim);
      if (lowerLim <= gClamped && gClamped <= upperLim && r_lo < gClamped && gClamped < r_hi) {
        const fv = evalFour(gClamped)[idx];
        if (fv < 0.0) {
          lo_r = gClamped; lo_f = fv; found_lo = true;
          const gHi = Math.min(gClamped * 1.25, upperLim);
          if (gHi > lo_r && gHi < r_hi) {
            const fv2 = evalFour(gHi)[idx];
            if (fv2 >= 0.0) { hi_r = gHi; hi_f = fv2; } else { lo_r = gHi; lo_f = fv2; }
          }
        } else {
          hi_r = gClamped; hi_f = fv;
          const gLo = Math.max(gClamped * 0.78, lowerLim);
          if (r_lo < gLo && gLo < hi_r) {
            const fv2 = evalFour(gLo)[idx];
            if (fv2 < 0.0) { lo_r = gLo; lo_f = fv2; found_lo = true; } else { hi_r = gLo; hi_f = fv2; }
          }
        }
      }
    }
    if (!found_lo) {
      const vLo = evalFour(r_lo);
      if (vLo[idx] >= 0.0) return r_lo;
      lo_r = r_lo; lo_f = vLo[idx];
    }
    let lastSide = 0;
    for (let it = 0; it < 24; it++) {
      if (hi_r - lo_r <= tol_r * hi_r) break;
      const useSecant = hi_f - lo_f > 1e-12 && Math.abs(hi_f) < 25.0 && Math.abs(lo_f) < 25.0;
      let mid_r;
      if (useSecant) {
        const w = Math.min(Math.max(-lo_f / (hi_f - lo_f), 0.02), 0.98);
        mid_r = Math.exp(Math.log(lo_r) + w * (Math.log(hi_r) - Math.log(lo_r)));
      } else {
        mid_r = 0.5 * (lo_r + hi_r);
      }
      const mid_f = evalFour(mid_r)[idx];
      if (mid_f >= 0.0) {
        hi_r = mid_r; hi_f = mid_f;
        if (lastSide === 1) lo_f *= 0.5;
        lastSide = 1;
      } else {
        lo_r = mid_r; lo_f = mid_f;
        if (lastSide === -1) hi_f *= 0.5;
        lastSide = -1;
      }
    }
    return 0.5 * (lo_r + hi_r);
  }

  const r_o2_m = refine(0, r_guess_o2);
  const r_lac_m = refine(1, r_guess_lac);
  const r_ph_beta0_m = refine(2, r_lac_m !== null ? 1.12 * r_lac_m : r_guess_lac);
  const r_ph_beta05_m = refine(3, r_lac_m !== null ? 0.60 * r_lac_m : 0.60 * r_guess_lac);
  return { r_o2_m, r_lac_m, r_ph_beta0_m, r_ph_beta05_m };
}
