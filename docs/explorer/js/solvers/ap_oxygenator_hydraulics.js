/**
 * Artificial Placenta Oxygenator Gas Exchange, Umbilical Cannulation Hydraulics & Hemolysis Physics.
 * 1:1 float64 port of src/wombmodels/engineering/ap_oxygenator_hydraulics.py (Decision D29 Wave D Module 3A).
 *
 * Strictly species-separated blood-gas profiles (human_fetal_hbf, adult_porcine_iso7199,
 * adult_bovine_invitro). Establishes NO clinical setpoints, NO biological validation,
 * and NO procurement authorization.
 */

import { LN10, solveDavenportBufferPhCore, validateFinite } from "./_math.js";

export const PA_PER_MMHG = 133.322387415;
export const ATM_MMHG = 760.0;
export const WATER_VAPOR_37C_MMHG = 47.0;
export const DRY_STPD_ML_PER_DL_AT_1ATM = 100.0;
export const BLOOD_DENSITY_KG_M3 = 1055.0;
export const BLOOD_VISCOSITY_REF_PA_S = 3.5e-3;
export const HB_O2_CAPACITY_ML_PER_G = 1.34;
export const ALPHA_O2_ML_DL_MMHG = 0.0031;
export const ALPHA_CO2_MMOL_L_MMHG = 0.0307;
export const CO2_ML_STPD_PER_DL_PER_MMOL_L = 2.226;
export const CO2_PKA = 6.10;
export const D_O2_BLOOD_M2_S = 1.8e-9;
export const D_CO2_BLOOD_M2_S = 1.5e-9;

export const TERM_CORD_MEAN_MASS_G = 3343.3;
export const PERIVIABLE_22_23WK_MEAN_MASS_G = 536.0;

export const BLOOD_PROFILES = Object.freeze({
  human_fetal_hbf: Object.freeze({
    profile_id: "human_fetal_hbf",
    species: "Homo sapiens (fetal HbF reference; literature model, not clinical setpoint)",
    hemoglobin_g_per_dL: 12.2,
    hematocrit_pct: 38.6,
    p50_ref_mmHg: 19.5,
    hill_n: 2.70,
    ph_ref: 7.35,
    bohr_dlog10_p50_dph: -0.48,
    buffer_beta_mM_per_pH: 25.0,
    haldane_span_mL_per_dL: 5.0,
    alpha_o2_mL_dL_mmHg: ALPHA_O2_ML_DL_MMHG,
    hb_o2_capacity_mL_per_g: HB_O2_CAPACITY_ML_PER_G,
    base_excess_mEq_L: 0.0,
    viscosity_Pa_s: BLOOD_VISCOSITY_REF_PA_S,
  }),
  adult_porcine_iso7199: Object.freeze({
    profile_id: "adult_porcine_iso7199",
    species: "Sus scrofa domesticus (adult abattoir porcine ISO 7199 benchtop blood)",
    hemoglobin_g_per_dL: 12.0,
    hematocrit_pct: 36.0,
    p50_ref_mmHg: 31.0,
    hill_n: 2.75,
    ph_ref: 7.40,
    bohr_dlog10_p50_dph: -0.48,
    buffer_beta_mM_per_pH: 25.0,
    haldane_span_mL_per_dL: 5.0,
    alpha_o2_mL_dL_mmHg: ALPHA_O2_ML_DL_MMHG,
    hb_o2_capacity_mL_per_g: HB_O2_CAPACITY_ML_PER_G,
    base_excess_mEq_L: 0.0,
    viscosity_Pa_s: BLOOD_VISCOSITY_REF_PA_S,
  }),
  adult_bovine_invitro: Object.freeze({
    profile_id: "adult_bovine_invitro",
    species: "Bos taurus (adult bovine in-vitro benchtop blood)",
    hemoglobin_g_per_dL: 12.0,
    hematocrit_pct: 36.0,
    p50_ref_mmHg: 28.0,
    hill_n: 2.70,
    ph_ref: 7.40,
    bohr_dlog10_p50_dph: -0.48,
    buffer_beta_mM_per_pH: 25.0,
    haldane_span_mL_per_dL: 5.0,
    alpha_o2_mL_dL_mmHg: ALPHA_O2_ML_DL_MMHG,
    hb_o2_capacity_mL_per_g: HB_O2_CAPACITY_ML_PER_G,
    base_excess_mEq_L: 0.0,
    viscosity_Pa_s: BLOOD_VISCOSITY_REF_PA_S,
  }),
});

export const HEMOLYSIS_LAWS = Object.freeze({
  giersiepen_1990: Object.freeze({
    law_id: "giersiepen_1990",
    citation: "Giersiepen et al. (1990) Int J Artif Organs 13:300-306 (high-shear upper envelope)",
    c_coeff: 3.62e-7,
    alpha_shear: 2.416,
    beta_time: 0.785,
  }),
  heuser_opitz_1980: Object.freeze({
    law_id: "heuser_opitz_1980",
    citation: "Heuser & Opitz (1980) Biorheology 17:17-24 (Couette mid-range envelope)",
    c_coeff: 1.80e-6,
    alpha_shear: 1.991,
    beta_time: 0.765,
  }),
  zhang_2011: Object.freeze({
    law_id: "zhang_2011",
    citation: "Zhang et al. (2011) Artif Organs 35:1180-1186 (CFD-calibrated lower laminar envelope)",
    c_coeff: 1.228e-7,
    alpha_shear: 1.9918,
    beta_time: 0.6606,
  }),
});

export const MEMBRANE_PRESETS = Object.freeze({
  hollow_fiber_pmp: Object.freeze({
    membrane_kind: "hollow_fiber_pmp",
    label: "Hollow-fiber PMP (polymethylpentene)",
    membrane_permeability_o2_barrer: 120.0,
    membrane_permeability_co2_barrer: 520.0,
    o2_film_facilitation: 1.8,
    co2_film_facilitation: 3.5,
    minor_loss_k: 2.0,
    pressure_tortuosity_factor: 1.8,
  }),
  microfluidic_pdms: Object.freeze({
    membrane_kind: "microfluidic_pdms",
    label: "Microfluidic PDMS (silicone membrane)",
    membrane_permeability_o2_barrer: 309.5,
    membrane_permeability_co2_barrer: 1700.0,
    o2_film_facilitation: 1.8,
    co2_film_facilitation: 3.5,
    minor_loss_k: 2.0,
    pressure_tortuosity_factor: 1.2,
  }),
});

function resolveProfile(profile) {
  if (typeof profile === "string") {
    const p = BLOOD_PROFILES[profile];
    if (!p) throw new RangeError(`Unknown blood profile: ${profile}`);
    return p;
  }
  return profile;
}

export function davenportPhForPco2(pco2_mmHg, profile) {
  const prof = resolveProfile(profile);
  const pco2 = validateFinite(pco2_mmHg, "pCO2", { nonneg: true, maxAbs: 1e5 });
  const hco3_ref = ALPHA_CO2_MMOL_L_MMHG * 40.0 * (10.0 ** (prof.ph_ref - CO2_PKA));
  const target_hco3_mM = hco3_ref + prof.base_excess_mEq_L;
  const [ph, hco3_mM] = solveDavenportBufferPhCore(
    ALPHA_CO2_MMOL_L_MMHG * pco2,
    target_hco3_mM,
    prof.ph_ref,
    prof.buffer_beta_mM_per_pH,
    CO2_PKA,
  );
  return { ph, hco3_mM };
}

export function effectiveP50MmHg(ph, pco2_mmHg, profile) {
  const prof = resolveProfile(profile);
  const co2Term = 0.06 * Math.log10(Math.max(pco2_mmHg, 1.0) / 40.0);
  const shift = Math.max(-1.5, Math.min(1.5, prof.bohr_dlog10_p50_dph * (ph - prof.ph_ref) + co2Term));
  return prof.p50_ref_mmHg * (10.0 ** shift);
}

function hillSo2Core(po2, p50, hillN) {
  if (po2 === 0.0) return 0.0;
  const logR = hillN * (Math.log(po2) - Math.log(p50));
  if (logR > 700.0) return 1.0;
  if (logR < -745.0) return 0.0;
  const rp = Math.exp(logR);
  return rp / (1.0 + rp);
}

export function hillSo2(po2_mmHg, p50_mmHg, hill_n) {
  const po2 = validateFinite(po2_mmHg, "pO2", { nonneg: true, maxAbs: 1e6 });
  const p50 = validateFinite(p50_mmHg, "P50", { positive: true, maxAbs: 1e5 });
  const nVal = validateFinite(hill_n, "hill_n", { positive: true, maxAbs: 20.0 });
  return hillSo2Core(po2, p50, nVal);
}

export function bloodO2ContentMlDl(po2_mmHg, profile, { ph = null, pco2_mmHg = 40.0 } = {}) {
  const prof = resolveProfile(profile);
  const po2 = validateFinite(po2_mmHg, "pO2", { nonneg: true, maxAbs: 1e6 });
  const phEff = ph === null || ph === undefined ? prof.ph_ref : ph;
  const p50 = effectiveP50MmHg(phEff, pco2_mmHg, prof);
  const so2 = hillSo2Core(po2, p50, prof.hill_n);
  const bound = prof.hb_o2_capacity_mL_per_g * prof.hemoglobin_g_per_dL * so2;
  const dissolved = prof.alpha_o2_mL_dL_mmHg * po2;
  return {
    po2_mmHg: po2,
    p50_eff_mmHg: p50,
    so2_fraction: so2,
    bound_mL_dL: bound,
    dissolved_mL_dL: dissolved,
    total_mL_dL: bound + dissolved,
  };
}

function invertO2Newton(target, prof, phEff, pco2Val, hi) {
  if (target === 0.0) return [0.0, 0.0];
  const alphaO2 = prof.alpha_o2_mL_dL_mmHg;
  const cap = prof.hb_o2_capacity_mL_per_g * prof.hemoglobin_g_per_dL;
  if (prof.hemoglobin_g_per_dL === 0.0) {
    return [target / alphaO2, 0.0];
  }
  const co2Term = 0.06 * Math.log10(Math.max(pco2Val, 1.0) / 40.0);
  const shift = Math.max(-1.5, Math.min(1.5, prof.bohr_dlog10_p50_dph * (phEff - prof.ph_ref) + co2Term));
  const p50 = prof.p50_ref_mmHg * (10.0 ** shift);
  const hillN = prof.hill_n;
  const so2Hi = hillSo2Core(hi, p50, hillN);
  const hiC = cap * so2Hi + alphaO2 * hi;
  if (target > hiC) throw new RangeError(`O2 content ${target} exceeds upper bracket ${hiC}`);

  let lo = 0.0;
  let hiCur = hi;
  const sGuess = Math.max(1e-4, Math.min(1.0 - 1e-4, target / Math.max(cap, 1e-9)));
  const logR0 = Math.log(sGuess / (1.0 - sGuess)) / hillN;
  const logX = Math.log(p50) + logR0;
  let x = Math.abs(logR0) > 700.0 || logX > 700.0 || logX < -700.0
    ? 0.5 * (lo + hiCur)
    : Math.min(hiCur * 0.99, Math.max(1e-6, Math.exp(logX)));

  for (let it = 0; it < 50; it++) {
    const so2 = hillSo2Core(x, p50, hillN);
    const cVal = cap * so2 + alphaO2 * x;
    const fVal = cVal - target;
    if (Math.abs(fVal) <= 1e-13) return [x, so2];
    if (fVal < 0.0) lo = x; else hiCur = x;
    if (hiCur - lo <= 1e-12) break;
    const dcDp = (cap * hillN * so2 * (1.0 - so2)) / Math.max(x, 1e-12) + alphaO2;
    const cand = dcDp > 0.0 ? x - fVal / dcDp : 0.5 * (lo + hiCur);
    x = cand > lo && cand < hiCur ? cand : 0.5 * (lo + hiCur);
  }
  const xMid = 0.5 * (lo + hiCur);
  return [xMid, hillSo2Core(xMid, p50, hillN)];
}

export function po2FromO2ContentMmHg(content_mL_dL, profile, { ph = null, pco2_mmHg = 40.0, max_po2_mmHg = 2000.0 } = {}) {
  const prof = resolveProfile(profile);
  const phEff = ph === null || ph === undefined ? prof.ph_ref : ph;
  return invertO2Newton(content_mL_dL, prof, phEff, pco2_mmHg, max_po2_mmHg)[0];
}

export function bloodCo2ContentMlDl(pco2_mmHg, profile, { so2_fraction = 0.70 } = {}) {
  const prof = resolveProfile(profile);
  const pco2 = validateFinite(pco2_mmHg, "pCO2", { nonneg: true, maxAbs: 1e5 });
  const so2 = validateFinite(so2_fraction, "sO2", { nonneg: true, maxAbs: 1.0 });
  const hco3_ref = ALPHA_CO2_MMOL_L_MMHG * 40.0 * (10.0 ** (prof.ph_ref - CO2_PKA));
  const [ph, hco3_mM] = solveDavenportBufferPhCore(
    ALPHA_CO2_MMOL_L_MMHG * pco2,
    hco3_ref + prof.base_excess_mEq_L,
    prof.ph_ref,
    prof.buffer_beta_mM_per_pH,
    CO2_PKA,
  );
  const dissolved_mL_dL = CO2_ML_STPD_PER_DL_PER_MMOL_L * (ALPHA_CO2_MMOL_L_MMHG * pco2);
  const bicarbonate_mL_dL = CO2_ML_STPD_PER_DL_PER_MMOL_L * hco3_mM;
  const haldane_carbamino_mL_dL = pco2 === 0.0 ? 0.0 : prof.haldane_span_mL_per_dL * (1.0 - so2) * (pco2 / (pco2 + 25.0));
  return {
    pco2_mmHg: pco2,
    ph,
    hco3_mM,
    dissolved_mL_dL,
    bicarbonate_mL_dL,
    haldane_carbamino_mL_dL,
    total_mL_dL: dissolved_mL_dL + bicarbonate_mL_dL + haldane_carbamino_mL_dL,
  };
}

function co2UpperBracketBase(maxPco2, prof) {
  const hco3_ref = ALPHA_CO2_MMOL_L_MMHG * 40.0 * (10.0 ** (prof.ph_ref - CO2_PKA));
  const targetHco3 = hco3_ref + prof.base_excess_mEq_L;
  const [, hco3Hi] = solveDavenportBufferPhCore(
    ALPHA_CO2_MMOL_L_MMHG * maxPco2,
    targetHco3,
    prof.ph_ref,
    prof.buffer_beta_mM_per_pH,
    CO2_PKA,
  );
  const co2HiBase =
    CO2_ML_STPD_PER_DL_PER_MMOL_L * (ALPHA_CO2_MMOL_L_MMHG * maxPco2) +
    CO2_ML_STPD_PER_DL_PER_MMOL_L * hco3Hi;
  return [targetHco3, co2HiBase];
}

function invertCo2Newton(target, prof, so2, hi, targetHco3, co2HiBase, initX = null) {
  const phRef = prof.ph_ref;
  const beta = prof.buffer_beta_mM_per_pH;
  if (target === 0.0) {
    const [ph0, hco3_0] = solveDavenportBufferPhCore(0.0, targetHco3, phRef, beta, CO2_PKA);
    return [0.0, ph0, hco3_0];
  }
  const haldaneScale = prof.haldane_span_mL_per_dL * (1.0 - so2);
  const hiC = co2HiBase + haldaneScale * (hi / (hi + 25.0));
  if (target > hiC) throw new RangeError(`CO2 content ${target} exceeds upper bracket ${hiC}`);
  let lo = 0.0;
  let hiCur = hi;
  let x = initX !== null && initX > 0.0 && initX < hiCur ? initX : Math.min(hiCur * 0.9, Math.max(1.0, target * 0.8));

  for (let it = 0; it < 50; it++) {
    const [ph, hco3mM] = solveDavenportBufferPhCore(ALPHA_CO2_MMOL_L_MMHG * x, targetHco3, phRef, beta, CO2_PKA);
    const diss = CO2_ML_STPD_PER_DL_PER_MMOL_L * (ALPHA_CO2_MMOL_L_MMHG * x);
    const bicarb = CO2_ML_STPD_PER_DL_PER_MMOL_L * hco3mM;
    const hald = haldaneScale * (x / (x + 25.0));
    const fVal = diss + bicarb + hald - target;
    if (Math.abs(fVal) <= 1e-13) return [x, ph, hco3mM];
    if (fVal < 0.0) lo = x; else hiCur = x;
    if (hiCur - lo <= 1e-12) break;
    const denom = x * (LN10 * hco3mM + beta);
    let cand;
    if (denom > 0.0) {
      const dhco3 = (hco3mM * beta) / denom;
      const dhald = (haldaneScale * 25.0) / ((x + 25.0) ** 2);
      const dcDp = CO2_ML_STPD_PER_DL_PER_MMOL_L * (ALPHA_CO2_MMOL_L_MMHG + dhco3) + dhald;
      cand = dcDp > 1e-12 ? x - fVal / dcDp : 0.5 * (lo + hiCur);
    } else {
      cand = 0.5 * (lo + hiCur);
    }
    x = cand > lo && cand < hiCur ? cand : 0.5 * (lo + hiCur);
  }
  const xMid = 0.5 * (lo + hiCur);
  const [phM, hco3M] = solveDavenportBufferPhCore(ALPHA_CO2_MMOL_L_MMHG * xMid, targetHco3, phRef, beta, CO2_PKA);
  return [xMid, phM, hco3M];
}

export function pco2FromCo2ContentMmHg(content_mL_dL, profile, { so2_fraction = 0.70, max_pco2_mmHg = 500.0 } = {}) {
  const prof = resolveProfile(profile);
  const [targetHco3, co2HiBase] = co2UpperBracketBase(max_pco2_mmHg, prof);
  return invertCo2Newton(content_mL_dL, prof, so2_fraction, max_pco2_mmHg, targetHco3, co2HiBase)[0];
}

function invertCoupledCore(o2C, co2C, prof, initSo2, initPco2, maxPco2, targetHco3, co2HiBase) {
  if (prof.hemoglobin_g_per_dL === 0.0) {
    const po2 = o2C / prof.alpha_o2_mL_dL_mmHg;
    const [pco2Lin, ph, hco3] = invertCo2Newton(co2C, prof, 0.0, maxPco2, targetHco3, co2HiBase, initPco2);
    return { po2_mmHg: po2, so2_fraction: 0.0, pco2_mmHg: pco2Lin, ph, hco3_mM: hco3 };
  }
  let so2 = initSo2;
  let pco2 = initPco2;
  let ph = prof.ph_ref;
  let hco3 = 0.0;
  let po2 = 30.0;
  for (let it = 0; it < 24; it++) {
    const [pco2New, phNew, hco3New] = invertCo2Newton(co2C, prof, so2, maxPco2, targetHco3, co2HiBase, pco2);
    const [po2New, so2New] = invertO2Newton(o2C, prof, phNew, pco2New, 2000.0);
    const done =
      Math.abs(po2New - po2) <= 1e-11 &&
      Math.abs(pco2New - pco2) <= 1e-11 &&
      Math.abs(so2New - so2) <= 1e-12;
    po2 = po2New; pco2 = pco2New; ph = phNew; hco3 = hco3New; so2 = so2New;
    if (done) break;
  }
  return { po2_mmHg: po2, so2_fraction: so2, pco2_mmHg: pco2, ph, hco3_mM: hco3 };
}

export function invertCoupledBloodGases(
  c_o2_mL_dL,
  c_co2_mL_dL,
  profile,
  { init_so2 = 0.65, init_pco2_mmHg = 42.0, max_pco2_mmHg = 1000.0 } = {},
) {
  const prof = resolveProfile(profile);
  const [targetHco3, co2HiBase] = co2UpperBracketBase(max_pco2_mmHg, prof);
  return invertCoupledCore(c_o2_mL_dL, c_co2_mL_dL, prof, init_so2, init_pco2_mmHg, max_pco2_mmHg, targetHco3, co2HiBase);
}

export function barrerToPermeance(permeability_barrer, thickness_m) {
  const perm = validateFinite(permeability_barrer, "permeability_barrer", { positive: true, maxAbs: 1e8 });
  const thick = validateFinite(thickness_m, "thickness_m", { positive: true, maxAbs: 1.0 });
  return (perm * 1e-9) / thick;
}

export function computeMembraneMassTransfer(geom, blood_flow_mL_min, profile) {
  const prof = resolveProfile(profile);
  const qMlMin = validateFinite(blood_flow_mL_min, "blood_flow_mL_min", { positive: true, maxAbs: 1e5 });
  const fShunt = geom.shunt_bypass_fraction ?? 0.0;
  const o2Fac = geom.o2_film_facilitation ?? 1.8;
  const co2Fac = geom.co2_film_facilitation ?? 3.5;

  const q_active_m3_s = ((qMlMin * (1.0 - fShunt)) * 1e-6) / 60.0;
  const v_prime_m3 = geom.priming_volume_mL * 1e-6;
  const cross_area_m2 = v_prime_m3 / geom.blood_path_length_m;
  const velocity_m_s = q_active_m3_s / cross_area_m2;
  const reynolds = (BLOOD_DENSITY_KG_M3 * velocity_m_s * geom.hydraulic_diameter_m) / prof.viscosity_Pa_s;

  const sc_o2 = prof.viscosity_Pa_s / (BLOOD_DENSITY_KG_M3 * D_O2_BLOOD_M2_S);
  const sc_co2 = prof.viscosity_Pa_s / (BLOOD_DENSITY_KG_M3 * D_CO2_BLOOD_M2_S);
  const gz_o2 = (geom.hydraulic_diameter_m / geom.blood_path_length_m) * reynolds * sc_o2;
  const gz_co2 = (geom.hydraulic_diameter_m / geom.blood_path_length_m) * reynolds * sc_co2;

  const sh_o2 = Math.max(3.66, 1.62 * (gz_o2 ** (1.0 / 3.0)));
  const sh_co2 = Math.max(3.66, 1.62 * (gz_co2 ** (1.0 / 3.0)));

  const alpha_o2_m3 = prof.alpha_o2_mL_dL_mmHg * 1e4;
  const alpha_co2_m3 = ALPHA_CO2_MMOL_L_MMHG * CO2_ML_STPD_PER_DL_PER_MMOL_L * 1e4;

  const k_blood_o2 = o2Fac * sh_o2 * (D_O2_BLOOD_M2_S / geom.hydraulic_diameter_m) * alpha_o2_m3;
  const k_blood_co2 = co2Fac * sh_co2 * (D_CO2_BLOOD_M2_S / geom.hydraulic_diameter_m) * alpha_co2_m3;
  const k_mem_o2 = barrerToPermeance(geom.membrane_permeability_o2_barrer, geom.membrane_thickness_m);
  const k_mem_co2 = barrerToPermeance(geom.membrane_permeability_co2_barrer, geom.membrane_thickness_m);

  const k_tot_o2 = 1.0 / (1.0 / k_blood_o2 + 1.0 / k_mem_o2);
  const k_tot_co2 = 1.0 / (1.0 / k_blood_co2 + 1.0 / k_mem_co2);

  return {
    reynolds,
    velocity_m_s,
    graetz_o2: gz_o2,
    sherwood_o2: sh_o2,
    sherwood_co2: sh_co2,
    k_blood_o2_mL_m2_s_mmHg: k_blood_o2,
    k_mem_o2_mL_m2_s_mmHg: k_mem_o2,
    k_tot_o2_mL_m2_s_mmHg: k_tot_o2,
    k_blood_co2_mL_m2_s_mmHg: k_blood_co2,
    k_mem_co2_mL_m2_s_mmHg: k_mem_co2,
    k_tot_co2_mL_m2_s_mmHg: k_tot_co2,
    blood_resistance_fraction_o2: (1.0 / k_blood_o2) / (1.0 / k_tot_o2),
    membrane_resistance_fraction_o2: (1.0 / k_mem_o2) / (1.0 / k_tot_o2),
  };
}

export function ntuEffectiveness(ntu, capacity_ratio = 0.0, { flow_arrangement = "constant_sweep" } = {}) {
  if (ntu === 0.0) return 0.0;
  if (flow_arrangement === "constant_sweep" || capacity_ratio === 0.0) {
    return -Math.expm1(-ntu);
  }
  if (flow_arrangement === "cocurrent") {
    return -Math.expm1(-ntu * (1.0 + capacity_ratio)) / (1.0 + capacity_ratio);
  }
  if (capacity_ratio === 1.0) return ntu / (1.0 + ntu);
  const em1 = -Math.expm1(-ntu * (1.0 - capacity_ratio));
  const denom = 1.0 - capacity_ratio + capacity_ratio * em1;
  return denom === 0.0 ? ntu / (1.0 + ntu) : em1 / denom;
}

export function solveOxygenatorAxialOde(
  geom,
  profile,
  {
    blood_flow_mL_min,
    sweep_flow_mL_min,
    inlet_po2_mmHg,
    inlet_pco2_mmHg,
    sweep_f_o2 = 1.0,
    sweep_f_co2 = 0.0,
    n_steps = 80,
    constant_sweep = false,
    include_profile = false,
  },
) {
  const prof = resolveProfile(profile);
  const mt = computeMembraneMassTransfer(geom, blood_flow_mL_min, prof);
  const k_o2 = mt.k_tot_o2_mL_m2_s_mmHg;
  const k_co2 = mt.k_tot_co2_mL_m2_s_mmHg;

  const fShunt = geom.shunt_bypass_fraction ?? 0.0;
  const q_b_total_dL_s = blood_flow_mL_min / 6000.0;
  const q_b_active_dL_s = q_b_total_dL_s * (1.0 - fShunt);
  const q_g_dL_s = sweep_flow_mL_min / 6000.0;

  const { ph: ph_in } = davenportPhForPco2(inlet_pco2_mmHg, prof);
  const o2_in_info = bloodO2ContentMlDl(inlet_po2_mmHg, prof, { ph: ph_in, pco2_mmHg: inlet_pco2_mmHg });
  const co2_in_info = bloodCo2ContentMlDl(inlet_pco2_mmHg, prof, { so2_fraction: o2_in_info.so2_fraction });
  const c_o2_in = o2_in_info.total_mL_dL;
  const c_co2_in = co2_in_info.total_mL_dL;

  const p_dry_atm = ATM_MMHG - WATER_VAPOR_37C_MMHG;
  const p_g_o2_in = sweep_f_o2 * p_dry_atm;
  const p_g_co2_in = sweep_f_co2 * p_dry_atm;
  const c_g_o2_in = DRY_STPD_ML_PER_DL_AT_1ATM * (p_g_o2_in / p_dry_atm);
  const c_g_co2_in = DRY_STPD_ML_PER_DL_AT_1ATM * (p_g_co2_in / p_dry_atm);

  const ka_o2 = k_o2 * geom.exchange_area_m2;
  const ka_co2 = k_co2 * geom.exchange_area_m2;
  const lastGuess = [o2_in_info.so2_fraction, inlet_pco2_mmHg];
  const maxPco2Bracket = 1000.0;
  const [targetHco3, co2HiBase] = co2UpperBracketBase(maxPco2Bracket, prof);

  function rhs(st) {
    const [cb_o2, cb_co2, cg_o2, cg_co2] = st;
    const inv = invertCoupledCore(
      Math.max(0.0, cb_o2),
      Math.max(0.0, cb_co2),
      prof,
      lastGuess[0],
      lastGuess[1],
      maxPco2Bracket,
      targetHco3,
      co2HiBase,
    );
    lastGuess[0] = inv.so2_fraction;
    lastGuess[1] = inv.pco2_mmHg;
    const pg_o2 = constant_sweep ? p_g_o2_in : p_dry_atm * Math.max(0.0, cg_o2 / DRY_STPD_ML_PER_DL_AT_1ATM);
    const pg_co2 = constant_sweep ? p_g_co2_in : p_dry_atm * Math.max(0.0, cg_co2 / DRY_STPD_ML_PER_DL_AT_1ATM);
    const flux_o2 = ka_o2 * (pg_o2 - inv.po2_mmHg);
    const flux_co2 = ka_co2 * (pg_co2 - inv.pco2_mmHg);
    const dcb_o2 = flux_o2 / q_b_active_dL_s;
    const dcb_co2 = flux_co2 / q_b_active_dL_s;
    if (constant_sweep) return [dcb_o2, dcb_co2, 0.0, 0.0];
    return [dcb_o2, dcb_co2, -flux_o2 / q_g_dL_s, -flux_co2 / q_g_dL_s];
  }

  const denom_o2_b = q_b_active_dL_s * prof.alpha_o2_mL_dL_mmHg;
  const denom_co2_b = q_b_active_dL_s * ALPHA_CO2_MMOL_L_MMHG * CO2_ML_STPD_PER_DL_PER_MMOL_L;
  const denom_g = q_g_dL_s * DRY_STPD_ML_PER_DL_AT_1ATM;
  const rate_o2_b = ka_o2 / denom_o2_b;
  const rate_co2_b = ka_co2 / denom_co2_b;
  const max_rate = constant_sweep
    ? Math.max(rate_o2_b, rate_co2_b)
    : Math.max(rate_o2_b + (ka_o2 * p_dry_atm) / denom_g, rate_co2_b + (ka_co2 * p_dry_atm) / denom_g);

  let eff_steps = n_steps;
  let stiffness_auto_refined = false;
  if (max_rate / eff_steps > 1.5) {
    eff_steps = Math.max(n_steps, Math.ceil(max_rate));
    if (eff_steps > 50_000) throw new RangeError(`Axial ODE stiffness exceeds 50000-step budget`);
    stiffness_auto_refined = eff_steps > n_steps;
  }

  const h = 1.0 / eff_steps;
  let y = [c_o2_in, c_co2_in, c_g_o2_in, c_g_co2_in];
  const axial_profile = include_profile
    ? [{ xi: 0.0, po2_mmHg: inlet_po2_mmHg, pco2_mmHg: inlet_pco2_mmHg, so2_pct: 100.0 * o2_in_info.so2_fraction, ph: ph_in }]
    : null;
  const sampleStride = include_profile ? Math.max(1, Math.floor(eff_steps / 40)) : 1;

  for (let step = 1; step <= eff_steps; step++) {
    const k1 = rhs(y);
    const y2 = [y[0] + 0.5 * h * k1[0], y[1] + 0.5 * h * k1[1], y[2] + 0.5 * h * k1[2], y[3] + 0.5 * h * k1[3]];
    const k2 = rhs(y2);
    const y3 = [y[0] + 0.5 * h * k2[0], y[1] + 0.5 * h * k2[1], y[2] + 0.5 * h * k2[2], y[3] + 0.5 * h * k2[3]];
    const k3 = rhs(y3);
    const y4 = [y[0] + h * k3[0], y[1] + h * k3[1], y[2] + h * k3[2], y[3] + h * k3[3]];
    const k4 = rhs(y4);
    y = [
      y[0] + (h / 6.0) * (k1[0] + 2.0 * k2[0] + 2.0 * k3[0] + k4[0]),
      y[1] + (h / 6.0) * (k1[1] + 2.0 * k2[1] + 2.0 * k3[1] + k4[1]),
      y[2] + (h / 6.0) * (k1[2] + 2.0 * k2[2] + 2.0 * k3[2] + k4[2]),
      y[3] + (h / 6.0) * (k1[3] + 2.0 * k2[3] + 2.0 * k3[3] + k4[3]),
    ];
    if (include_profile && (step % sampleStride === 0 || step === eff_steps)) {
      const inv = invertCoupledCore(
        Math.max(0.0, y[0]), Math.max(0.0, y[1]), prof, lastGuess[0], lastGuess[1], maxPco2Bracket, targetHco3, co2HiBase,
      );
      axial_profile.push({
        xi: step / eff_steps,
        po2_mmHg: inv.po2_mmHg,
        pco2_mmHg: inv.pco2_mmHg,
        so2_pct: 100.0 * inv.so2_fraction,
        ph: inv.ph,
      });
    }
  }

  const [cb_o2_active_out, cb_co2_active_out, cg_o2_out, cg_co2_out] = y;
  const c_o2_out = (1.0 - fShunt) * cb_o2_active_out + fShunt * c_o2_in;
  const c_co2_out = (1.0 - fShunt) * cb_co2_active_out + fShunt * c_co2_in;
  const out_gas = invertCoupledCore(
    Math.max(0.0, c_o2_out),
    Math.max(0.0, c_co2_out),
    prof,
    lastGuess[0],
    lastGuess[1],
    maxPco2Bracket,
    targetHco3,
    co2HiBase,
  );

  const o2_transfer_mL_per_L = 10.0 * (c_o2_out - c_o2_in);
  const co2_removal_mL_per_L = 10.0 * (c_co2_in - c_co2_out);
  const o2_transfer_mL_per_min = o2_transfer_mL_per_L * (blood_flow_mL_min / 1000.0);
  const co2_removal_mL_per_min = co2_removal_mL_per_L * (blood_flow_mL_min / 1000.0);

  let o2_balance_rel_err = 0.0;
  let co2_balance_rel_err = 0.0;
  if (!constant_sweep) {
    const blood_o2_gain = q_b_total_dL_s * (c_o2_out - c_o2_in);
    const sweep_o2_loss = q_g_dL_s * (c_g_o2_in - cg_o2_out);
    o2_balance_rel_err = Math.abs(blood_o2_gain - sweep_o2_loss) / Math.max(1e-12, Math.abs(blood_o2_gain), Math.abs(sweep_o2_loss));

    const blood_co2_loss = q_b_total_dL_s * (c_co2_in - c_co2_out);
    const sweep_co2_gain = q_g_dL_s * (cg_co2_out - c_g_co2_in);
    co2_balance_rel_err = Math.abs(blood_co2_loss - sweep_co2_gain) / Math.max(1e-12, Math.abs(blood_co2_loss), Math.abs(sweep_co2_gain));
  }

  return {
    blood_flow_mL_min,
    sweep_flow_mL_min,
    profile_id: prof.profile_id,
    inlet_po2_mmHg,
    inlet_so2_pct: 100.0 * o2_in_info.so2_fraction,
    inlet_pco2_mmHg,
    inlet_ph: ph_in,
    outlet_po2_mmHg: out_gas.po2_mmHg,
    outlet_so2_pct: 100.0 * out_gas.so2_fraction,
    outlet_pco2_mmHg: out_gas.pco2_mmHg,
    outlet_ph: out_gas.ph,
    o2_transfer_mL_per_L,
    o2_transfer_mL_per_min,
    co2_removal_mL_per_L,
    co2_removal_mL_per_min,
    o2_mass_balance_rel_residual: o2_balance_rel_err,
    co2_mass_balance_rel_residual: co2_balance_rel_err,
    ntu_o2_linear: ka_o2 / (q_b_active_dL_s * prof.alpha_o2_mL_dL_mmHg),
    n_steps_requested: n_steps,
    n_steps_effective: eff_steps,
    stiffness_auto_refined,
    k_tot_o2_mL_m2_s_mmHg: k_o2,
    k_tot_co2_mL_m2_s_mmHg: k_co2,
    mass_transfer: mt,
    ...(include_profile ? { axial_profile } : {}),
  };
}

export function segmentHydraulics(
  segment,
  total_flow_mL_min,
  { viscosity_Pa_s = BLOOD_VISCOSITY_REF_PA_S, density_kg_m3 = BLOOD_DENSITY_KG_M3 } = {},
) {
  const parallel = segment.parallel_count ?? 1;
  const kMinor = segment.minor_loss_k ?? 1.5;
  const d = segment.inner_diameter_m;
  const length = segment.length_m;
  const q_branch = ((total_flow_mL_min * 1e-6) / 60.0) / parallel;
  const area_branch = 0.25 * Math.PI * d * d;
  const velocity_m_s = q_branch / area_branch;
  const reynolds = (density_kg_m3 * velocity_m_s * d) / viscosity_Pa_s;
  const entrance_length_m = 0.05 * reynolds * d;
  const dp_visc_Pa = (128.0 * viscosity_Pa_s * length * q_branch) / (Math.PI * (d ** 4));
  const dp_minor_Pa = kMinor * 0.5 * density_kg_m3 * (velocity_m_s ** 2);
  const dp_total_Pa = dp_visc_Pa + dp_minor_Pa;
  const wall_shear_Pa = (32.0 * viscosity_Pa_s * q_branch) / (Math.PI * (d ** 3));
  const priming_volume_mL = parallel * area_branch * length * 1e6;
  const residence_time_s = (area_branch * length) / q_branch;

  return {
    segment: segment.name,
    parallel_count: parallel,
    inner_diameter_mm: d * 1e3,
    length_mm: length * 1e3,
    velocity_m_s,
    reynolds,
    laminar_regime: reynolds < 2100.0,
    entrance_length_m,
    dp_viscous_mmHg: dp_visc_Pa / PA_PER_MMHG,
    dp_minor_mmHg: dp_minor_Pa / PA_PER_MMHG,
    dp_total_mmHg: dp_total_Pa / PA_PER_MMHG,
    wall_shear_Pa,
    priming_volume_mL,
    residence_time_s,
  };
}

export function oxygenatorHydraulics(
  geom,
  blood_flow_mL_min,
  { viscosity_Pa_s = BLOOD_VISCOSITY_REF_PA_S, density_kg_m3 = BLOOD_DENSITY_KG_M3 } = {},
) {
  const q_m3_s = (blood_flow_mL_min * 1e-6) / 60.0;
  const v_prime_m3 = geom.priming_volume_mL * 1e-6;
  const cross_area_m2 = v_prime_m3 / geom.blood_path_length_m;
  const velocity_m_s = q_m3_s / cross_area_m2;
  const reynolds = (density_kg_m3 * velocity_m_s * geom.hydraulic_diameter_m) / viscosity_Pa_s;
  const tort = geom.pressure_tortuosity_factor ?? 1.0;
  const minorK = geom.minor_loss_k ?? 2.0;
  const dp_visc_Pa = tort * ((32.0 * viscosity_Pa_s * velocity_m_s * geom.blood_path_length_m) / (geom.hydraulic_diameter_m ** 2));
  const dp_minor_Pa = minorK * 0.5 * density_kg_m3 * (velocity_m_s ** 2);
  const dp_total_Pa = dp_visc_Pa + dp_minor_Pa;
  const wall_shear_Pa = (8.0 * viscosity_Pa_s * velocity_m_s) / geom.hydraulic_diameter_m;
  const residence_time_s = v_prime_m3 / q_m3_s;
  return {
    segment: geom.name || geom.membrane_kind,
    velocity_m_s,
    reynolds,
    dp_viscous_mmHg: dp_visc_Pa / PA_PER_MMHG,
    dp_minor_mmHg: dp_minor_Pa / PA_PER_MMHG,
    dp_total_mmHg: dp_total_Pa / PA_PER_MMHG,
    wall_shear_Pa,
    priming_volume_mL: geom.priming_volume_mL,
    residence_time_s,
  };
}

function circuitHydraulicsForMode(
  mode,
  {
    blood_flow_mL_min,
    arterial_cannula_id_mm,
    arterial_cannula_length_mm,
    venous_cannula_id_mm,
    venous_cannula_length_mm,
    tubing_id_mm = 3.2,
    tubing_length_mm = 300.0,
    oxygenator = null,
    viscosity_Pa_s = BLOOD_VISCOSITY_REF_PA_S,
  },
) {
  const nArt = mode === "VA" ? 1 : 2;
  const artH = segmentHydraulics(
    { name: `umbilical_arterial_cannula_${mode}`, inner_diameter_m: arterial_cannula_id_mm * 1e-3, length_m: arterial_cannula_length_mm * 1e-3, parallel_count: nArt, minor_loss_k: 1.5 },
    blood_flow_mL_min,
    { viscosity_Pa_s },
  );
  const venH = segmentHydraulics(
    { name: `umbilical_venous_cannula_${mode}`, inner_diameter_m: venous_cannula_id_mm * 1e-3, length_m: venous_cannula_length_mm * 1e-3, parallel_count: 1, minor_loss_k: 1.5 },
    blood_flow_mL_min,
    { viscosity_Pa_s },
  );
  const tubH = segmentHydraulics(
    { name: "extracorporeal_tubing", inner_diameter_m: tubing_id_mm * 1e-3, length_m: tubing_length_mm * 1e-3, parallel_count: 1, minor_loss_k: 1.0 },
    blood_flow_mL_min,
    { viscosity_Pa_s },
  );
  const segs = [artH, venH, tubH];
  let oxyDp = 0.0;
  if (oxygenator) {
    const oxyH = oxygenatorHydraulics(oxygenator, blood_flow_mL_min, { viscosity_Pa_s });
    segs.push(oxyH);
    oxyDp = oxyH.dp_total_mmHg;
  }
  return {
    mode,
    arterial_dp_viscous_mmHg: artH.dp_viscous_mmHg,
    arterial_dp_total_mmHg: artH.dp_total_mmHg,
    venous_dp_total_mmHg: venH.dp_total_mmHg,
    tubing_dp_total_mmHg: tubH.dp_total_mmHg,
    oxygenator_dp_total_mmHg: oxyDp,
    circuit_dp_total_mmHg: segs.reduce((a, s) => a + s.dp_total_mmHg, 0.0),
    circuit_priming_volume_mL: segs.reduce((a, s) => a + s.priming_volume_mL, 0.0),
    arterial_wall_shear_Pa: artH.wall_shear_Pa,
    segments: segs,
  };
}

export function circuitHydraulicsVaVsVaa(opts) {
  const VA = circuitHydraulicsForMode("VA", opts);
  const VAA = circuitHydraulicsForMode("VAA", opts);
  return {
    VA,
    VAA,
    vaa_over_va_viscous_arterial_ratio: VAA.arterial_dp_viscous_mmHg / VA.arterial_dp_viscous_mmHg,
    vaa_arterial_total_drop_pct: ((VAA.arterial_dp_total_mmHg - VA.arterial_dp_total_mmHg) / VA.arterial_dp_total_mmHg) * 100.0,
    vaa_circuit_total_drop_pct: ((VAA.circuit_dp_total_mmHg - VA.circuit_dp_total_mmHg) / VA.circuit_dp_total_mmHg) * 100.0,
  };
}

export function termVsPeriviableScalingWall({
  term_mass_g = TERM_CORD_MEAN_MASS_G,
  periviable_mass_g = PERIVIABLE_22_23WK_MEAN_MASS_G,
  term_arterial_id_mm = 1.6,
  term_venous_id_mm = 2.6,
  cannula_length_mm = 40.0,
  term_flow_mL_min = 70.0,
  periviable_flow_mL_min = 66.6,
  viscosity_Pa_s = BLOOD_VISCOSITY_REF_PA_S,
} = {}) {
  const mass_ratio = term_mass_g / periviable_mass_g;
  const iso_scale = (periviable_mass_g / term_mass_g) ** (1.0 / 3.0);
  const termVaa = circuitHydraulicsVaVsVaa({
    blood_flow_mL_min: term_flow_mL_min,
    arterial_cannula_id_mm: term_arterial_id_mm,
    arterial_cannula_length_mm: cannula_length_mm,
    venous_cannula_id_mm: term_venous_id_mm,
    venous_cannula_length_mm: cannula_length_mm,
    viscosity_Pa_s,
  });
  const periArtId = term_arterial_id_mm * iso_scale;
  const periVenId = term_venous_id_mm * iso_scale;
  const periVaa = circuitHydraulicsVaVsVaa({
    blood_flow_mL_min: periviable_flow_mL_min,
    arterial_cannula_id_mm: periArtId,
    arterial_cannula_length_mm: cannula_length_mm,
    venous_cannula_id_mm: periVenId,
    venous_cannula_length_mm: cannula_length_mm,
    viscosity_Pa_s,
  });
  return {
    term_mass_g,
    periviable_mass_g,
    mass_ratio_term_over_periviable: mass_ratio,
    isometric_diameter_scale: iso_scale,
    fixed_length_resistance_amplification_d_minus_4: iso_scale ** -4.0,
    proportional_length_resistance_amplification: iso_scale ** -3.0,
    fixed_flow_wall_shear_amplification_d_minus_3: iso_scale ** -3.0,
    term_arterial_id_mm,
    periviable_scaled_arterial_id_mm: periArtId,
    term_venous_id_mm,
    periviable_scaled_venous_id_mm: periVenId,
    term_va_arterial_dp_mmHg: termVaa.VA.arterial_dp_total_mmHg,
    term_vaa_arterial_dp_mmHg: termVaa.VAA.arterial_dp_total_mmHg,
    periviable_va_arterial_dp_mmHg: periVaa.VA.arterial_dp_total_mmHg,
    periviable_vaa_arterial_dp_mmHg: periVaa.VAA.arterial_dp_total_mmHg,
    periviable_vaa_arterial_wall_shear_Pa: periVaa.VAA.arterial_wall_shear_Pa,
    term_vaa_arterial_wall_shear_Pa: termVaa.VAA.arterial_wall_shear_Pa,
  };
}

export function cumulativeHemolysisIndex(exposures, law) {
  const lawObj = typeof law === "string" ? HEMOLYSIS_LAWS[law] : law;
  const tauExp = lawObj.alpha_shear / lawObj.beta_time;
  let tauSum = 0.0;
  for (const [tau, dt] of exposures) {
    if (tau <= 0.0 || dt <= 0.0) continue;
    tauSum += (tau ** tauExp) * dt;
  }
  if (tauSum === 0.0) return 0.0;
  return lawObj.c_coeff * (tauSum ** lawObj.beta_time);
}

export function computeAstmNih({
  delta_pfhb_mg_dL,
  circuit_volume_mL,
  hematocrit_pct,
  blood_flow_mL_min,
  duration_min,
  unreplaced_draw_total_mL = 0.0,
}) {
  const plasma_frac = (100.0 - hematocrit_pct) / 100.0;
  const denom = blood_flow_mL_min * duration_min;
  const nih_exact = (delta_pfhb_mg_dL * circuit_volume_mL * plasma_frac) / denom;
  const mean_depleted_v = circuit_volume_mL - 0.5 * unreplaced_draw_total_mL;
  return {
    nih_g_per_100L: nih_exact,
    nih_heyer_eq1_literal_erroneous_div1000: nih_exact / 1000.0,
    eq1_error_factor: nih_exact > 0.0 ? 1000.0 : 1.0,
    prime_depletion_pct: (unreplaced_draw_total_mL / circuit_volume_mL) * 100.0,
    nih_midpoint_volume_adjusted_g_per_100L: (delta_pfhb_mg_dL * mean_depleted_v * plasma_frac) / denom,
  };
}

export function hemolysisSensitivityEnvelope(
  exposures,
  {
    hemoglobin_g_per_dL = 12.2,
    hematocrit_pct = 38.6,
    blood_flow_mL_min = 66.6,
    circuit_volume_mL = 20.0,
    duration_min = 240.0,
  } = {},
) {
  const n_passes = (blood_flow_mL_min * duration_min) / circuit_volume_mL;
  const plasma_frac = (100.0 - hematocrit_pct) / 100.0;
  const envelope = {};
  for (const [law_id, law] of Object.entries(HEMOLYSIS_LAWS)) {
    const hi_single = cumulativeHemolysisIndex(exposures, law);
    const hi_loop_raw = hi_single * (n_passes ** law.beta_time);
    const loop_hi_saturated = hi_loop_raw > 1.0;
    const hi_loop = loop_hi_saturated ? 1.0 : hi_loop_raw;
    const delta_pfhb_mg_dL = (hi_loop * hemoglobin_g_per_dL * 1000.0) / plasma_frac;
    const nih_g_per_100L = computeAstmNih({
      delta_pfhb_mg_dL,
      circuit_volume_mL,
      hematocrit_pct,
      blood_flow_mL_min,
      duration_min,
    }).nih_g_per_100L;
    envelope[law_id] = {
      single_pass_hi: hi_single,
      loop_passes: n_passes,
      loop_hi_unclamped: hi_loop_raw,
      loop_hi: hi_loop,
      loop_hi_saturated,
      predicted_delta_pfhb_mg_dL: delta_pfhb_mg_dL,
      predicted_nih_g_per_100L: nih_g_per_100L,
    };
  }
  return envelope;
}

/**
 * Convenience coupled evaluator matching Study 3.4A / Module 3A Pareto design box.
 * Computes exact oxygenator priming volume from (exchange_area_m2, hydraulic_diameter_um)
 * identically to Study 3.4A (V_prime_mL = 0.25 * d_h * A * 1e6), gas exchange,
 * VA vs VAA hydraulics, and 3-law 240-min loop hemolysis envelope.
 */
export function evaluateOxygenatorDesign({
  profile = "human_fetal_hbf",
  membrane_kind = "microfluidic_pdms",
  exchange_area_m2 = 0.10,
  hydraulic_diameter_um = 220.0,
  blood_path_length_mm = 40.0,
  membrane_thickness_um = 40.0,
  priming_volume_mL = null,
  blood_flow_mL_min = 66.6,
  sweep_ratio = 2.0,
  inlet_po2_mmHg = 19.0,
  inlet_pco2_mmHg = 51.0,
  cannulation_mode = "VAA",
  arterial_cannula_id_mm = 1.0,
  venous_cannula_id_mm = 1.4,
  cannula_length_mm = 35.0,
  duration_min = 240.0,
  include_profile = true,
}) {
  const prof = resolveProfile(profile);
  const mem = MEMBRANE_PRESETS[membrane_kind] || MEMBRANE_PRESETS.hollow_fiber_pmp;
  const dh_m = hydraulic_diameter_um * 1e-6;
  const vPrimeOxy = priming_volume_mL !== null ? priming_volume_mL : exchange_area_m2 * (dh_m / 4.0) * 1e6 + 2.0;
  const geom = {
    name: `custom_${membrane_kind}`,
    membrane_kind: mem.membrane_kind,
    exchange_area_m2,
    priming_volume_mL: vPrimeOxy,
    hydraulic_diameter_m: dh_m,
    blood_path_length_m: blood_path_length_mm * 1e-3,
    membrane_thickness_m: membrane_thickness_um * 1e-6,
    membrane_permeability_o2_barrer: mem.membrane_permeability_o2_barrer,
    membrane_permeability_co2_barrer: mem.membrane_permeability_co2_barrer,
    minor_loss_k: mem.minor_loss_k,
    shunt_bypass_fraction: 0.0,
    o2_film_facilitation: mem.o2_film_facilitation,
    co2_film_facilitation: mem.co2_film_facilitation,
    pressure_tortuosity_factor: mem.pressure_tortuosity_factor,
  };
  const gas = solveOxygenatorAxialOde(geom, prof, {
    blood_flow_mL_min,
    sweep_flow_mL_min: blood_flow_mL_min * sweep_ratio,
    inlet_po2_mmHg,
    inlet_pco2_mmHg,
    include_profile,
  });
  const hydBoth = circuitHydraulicsVaVsVaa({
    blood_flow_mL_min,
    arterial_cannula_id_mm,
    arterial_cannula_length_mm: cannula_length_mm,
    venous_cannula_id_mm,
    venous_cannula_length_mm: cannula_length_mm,
    oxygenator: geom,
    viscosity_Pa_s: prof.viscosity_Pa_s,
  });
  const activeHyd = hydBoth[cannulation_mode];
  const exposures = activeHyd.segments.map((s) => [s.wall_shear_Pa, s.residence_time_s]);
  const hemolysis = hemolysisSensitivityEnvelope(exposures, {
    hemoglobin_g_per_dL: prof.hemoglobin_g_per_dL,
    hematocrit_pct: prof.hematocrit_pct,
    blood_flow_mL_min,
    circuit_volume_mL: activeHyd.circuit_priming_volume_mL,
    duration_min,
  });
  return {
    profile: prof,
    geometry: geom,
    cannulation_mode,
    gas,
    hydraulics_comparison: hydBoth,
    active_hydraulics: activeHyd,
    hemolysis,
  };
}
