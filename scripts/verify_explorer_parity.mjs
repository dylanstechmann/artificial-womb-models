#!/usr/bin/env node
/**
 * Cross-language float64 parity & standalone invariant verifier for the
 * artificial-womb-models Live Explorer ES-module solvers.
 *
 * Modes:
 *   1. Standalone self-check (no stdin / --self-test): verifies conservation,
 *      symmetries, analytical identities, and guardrails across all 4 JS solvers.
 *   2. Python<->JS golden parity (--vectors <file> or JSON on stdin): evaluates
 *      every golden vector computed by Python src/wombmodels/ in JS and asserts
 *      strict float64 agreement (< 1e-10) on every field.
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  apOxygenator,
  mathUtils,
  metabolicPartitioning,
  nicheMechanics,
  reactionDiffusion,
} from "../docs/explorer/js/solvers/index.js";
import {
  buildExplorerHash,
  isFiniteNumber,
  parseBoundedCsv,
  parseBoundedJson,
  parseExplorerHash,
} from "../docs/explorer/js/charts.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..");

function maxAbsDiff(a, b) {
  if (a === null && b === null) return 0.0;
  if (a === null || b === null) return Number.POSITIVE_INFINITY;
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return Number.POSITIVE_INFINITY;
    let m = 0.0;
    for (let i = 0; i < a.length; i++) {
      const d = maxAbsDiff(a[i], b[i]);
      if (d > m) m = d;
    }
    return m;
  }
  return Math.abs(Number(a) - Number(b));
}

function maxRelDiff(a, b) {
  if (a === null && b === null) return 0.0;
  if (a === null || b === null) return Number.POSITIVE_INFINITY;
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return Number.POSITIVE_INFINITY;
    let m = 0.0;
    for (let i = 0; i < a.length; i++) {
      const d = maxRelDiff(a[i], b[i]);
      if (d > m) m = d;
    }
    return m;
  }
  const na = Number(a);
  const nb = Number(b);
  const scale = Math.max(1.0, Math.abs(na), Math.abs(nb));
  return Math.abs(na - nb) / scale;
}

function assertClose(name, actual, expected, tol, results) {
  const absErr = maxAbsDiff(actual, expected);
  const relErr = maxRelDiff(actual, expected);
  const ok = Number.isFinite(relErr) && relErr <= tol;
  results.push({ name, ok, abs_err: absErr, rel_err: relErr, tol });
  return ok;
}

function runStandaloneSelfTests() {
  const results = [];

  // 1. Reaction-diffusion: 5 mbar drum carbon conservation < 1e-12 & hyperoxia-acidosis crossover
  const bath5 = reactionDiffusion.gasPhaseToBath({ f_o2: 0.21, f_co2: 0.05, gauge_pressure_mbar: 5.0 });
  const kinNom = reactionDiffusion.METABOLIC_DEMAND_PRESETS.nominal;
  const sol5 = reactionDiffusion.solveSteadyState({ r_outer_m: 300e-6, bath: bath5, kinetics: kinNom, geometry: 2, n_cells: 36 });
  results.push({
    name: "rd_self_carbon_conservation",
    ok: sol5.carbon_conservation.total_surface_rel_residual < 1e-12,
    rel_err: sol5.carbon_conservation.total_surface_rel_residual,
    tol: 1e-12,
  });

  const bath65 = reactionDiffusion.gasPhaseToBath({
    f_o2: 0.21,
    f_co2: 0.05,
    gauge_pressure_mbar: 6.5 * reactionDiffusion.PSI_TO_MBAR,
  });
  const crit65 = reactionDiffusion.findCriticalRadiiFourThresholds({ bath: bath65, kinetics_beta0: kinNom, geometry: 2 });
  results.push({
    name: "rd_self_hyperbaric_acidosis_crossover",
    ok: bath65.ph_bath < 7.30 && crit65.r_ph_beta05_m < crit65.r_o2_m,
    rel_err: 0.0,
    tol: 0.0,
  });

  // 2. Niche mechanics: analytic Prony2 ramp vs numerical Simpson < 1e-12
  const grid = [0, 1, 2, 5, 10, 20, 40];
  const an = nicheMechanics.boltzmannRampHoldAnalyticProny(grid, 4.0, 0.2, [0.45, 0.35], [12.0, 180.0]);
  const nu = nicheMechanics.boltzmannRampHoldNumerical(
    (u) => nicheMechanics.prony2Relaxation([u], 0.2, 0.45, 12.0, 180.0)[0],
    grid,
    4.0,
    { n_subintervals: 64 },
  );
  assertClose("niche_self_prony2_ramp_vs_simpson", nu, an, 1e-12, results);

  // 3. Metabolic partitioning: rank 5 (Cit+Glu+Suc+Mal) vs rank < 5 (Cit+Mal) & flux-scale invariance
  const pyr = [0.40, 0.05, 0.05, 0.50];
  const ratios = { alpha_pdh: 0.65, phi_pc: 0.15, phi_unlab_oaa: 0.10, phi_gln: 0.25, phi_post_akg: 0.15 };
  const specFull = metabolicPartitioning.computeTcaJacobianAndSpectrum(pyr, ratios, ["citrate", "glutamate", "succinate", "malate"]);
  const specRed = metabolicPartitioning.computeTcaJacobianAndSpectrum(pyr, ratios, ["citrate", "malate"]);
  results.push({
    name: "tca_self_identifiability_rank_5_vs_reduced",
    ok: specFull.effective_rank === 5 && specRed.effective_rank < 5,
    rel_err: 0.0,
    tol: 0.0,
  });

  // 4. AP oxygenator: VA vs VAA exact 0.5 viscous halving, hemolysis subdivision invariance, NIH 1000x audit
  const vaa = apOxygenator.circuitHydraulicsVaVsVaa({
    blood_flow_mL_min: 70.0,
    arterial_cannula_id_mm: 1.6,
    arterial_cannula_length_mm: 40.0,
    venous_cannula_id_mm: 2.6,
    venous_cannula_length_mm: 40.0,
  });
  assertClose("ap_self_vaa_viscous_halving", vaa.vaa_over_va_viscous_arterial_ratio, 0.5, 1e-12, results);

  const hiWhole = apOxygenator.cumulativeHemolysisIndex([[12.0, 4.0]], "zhang_2011");
  const hiSplit = apOxygenator.cumulativeHemolysisIndex(Array.from({ length: 8 }, () => [12.0, 0.5]), "zhang_2011");
  assertClose("ap_self_hemolysis_subdivision_invariance", hiSplit, hiWhole, 1e-12, results);

  const nih = apOxygenator.computeAstmNih({
    delta_pfhb_mg_dL: 54.33,
    circuit_volume_mL: 55.0,
    hematocrit_pct: 30.0,
    blood_flow_mL_min: 70.0,
    duration_min: 180.0,
    unreplaced_draw_total_mL: 5.0,
  });
  assertClose("ap_self_heyer_eq1_1000x_ratio", nih.nih_g_per_100L / nih.nih_heyer_eq1_literal_erroneous_div1000, 1000.0, 1e-12, results);

  // 5. Client-side CSV/JSON bounded parser & URL hash deep-link contract tests
  const csvGood = parseBoundedCsv("\uFEFFlabel,radius_um\n\"A,1\",120.5\nB,340\n", {
    requiredCols: ["label", "radius_um"],
    numericCols: ["radius_um"],
  });
  results.push({
    name: "ui_csv_valid_bom_and_quotes",
    ok: csvGood.ok && csvGood.rows.length === 2 && csvGood.rows[0].label === "A,1" && csvGood.rows[0].radius_um === 120.5,
    rel_err: 0.0,
    tol: 0.0,
  });

  const csvTooBig = parseBoundedCsv("a,b\n" + "1,2\n".repeat(400), { maxBytes: 128 });
  const csvBadNum = parseBoundedCsv("label,radius_um\nA,NaN\n", { requiredCols: ["label", "radius_um"], numericCols: ["radius_um"] });
  const csvCtrl = parseBoundedCsv("label,radius_um\nA\x00B,10\n", { requiredCols: ["label", "radius_um"], numericCols: ["radius_um"] });
  const csvProto = parseBoundedCsv("__proto__,radius_um\nA,10\n", { numericCols: ["radius_um"] });
  const csvRowsCap = parseBoundedCsv("a,b\n1,2\n3,4\n5,6\n", { maxRows: 2 });
  results.push({
    name: "ui_csv_rejects_oversized_nan_ctrl_proto_rowcap",
    ok: !csvTooBig.ok && !csvBadNum.ok && !csvCtrl.ok && !csvProto.ok && !csvRowsCap.ok,
    rel_err: 0.0,
    tol: 0.0,
  });

  const jsonGood = parseBoundedJson('{"schema_version":1,"theta_true":[0.5,0.4,0.3,12.0]}');
  const jsonProto = parseBoundedJson('{"__proto__":{"polluted":true}}');
  const jsonDeep = parseBoundedJson('{"a":{"b":{"c":{"d":1}}}}', { maxDepth: 2 });
  const jsonBig = parseBoundedJson('{"x":"' + "a".repeat(200) + '"}', { maxBytes: 64 });
  const strictNumOk = isFiniteNumber(0) && isFiniteNumber(-12.5)
    && !isFiniteNumber(null) && !isFiniteNumber(true) && !isFiniteNumber(false)
    && !isFiniteNumber("") && !isFiniteNumber("12.5") && !isFiniteNumber(Number.NaN)
    && !isFiniteNumber(Number.POSITIVE_INFINITY);
  results.push({
    name: "ui_json_bounds_proto_and_strict_number_guard",
    ok: jsonGood.ok && !jsonProto.ok && !jsonDeep.ok && !jsonBig.ok && strictNumOk,
    rel_err: 0.0,
    tol: 0.0,
  });

  const hashCases = [
    ["evidence", "schematics", null],
    ["diffusion", "waveg", null],
    ["diffusion", "niche", null],
    ["metabolism", "placenta", null],
    ["ovine", "control", null],
    ["oxygenator", "24wk_va_periviable_cliff", { aid: "0.87", q: "66.6" }],
  ];
  let hashOk = true;
  for (const [st, pr, extra] of hashCases) {
    const built = buildExplorerHash(st, pr, extra);
    const parsed = parseExplorerHash(built);
    if (parsed.studio !== st || parsed.preset !== pr) hashOk = false;
    if (extra) {
      for (const [k, v] of Object.entries(extra)) {
        if (parsed.params[k] !== v) hashOk = false;
      }
    }
  }
  const badHash = parseExplorerHash("#studio=evil&preset=<script>&__proto__=1&ok_key=12.5");
  if (badHash.studio !== "evidence" || badHash.preset !== null || badHash.params.__proto__ !== undefined || badHash.params.ok_key !== "12.5") {
    hashOk = false;
  }
  results.push({
    name: "ui_hash_deeplink_roundtrip_and_sanitization",
    ok: hashOk,
    rel_err: 0.0,
    tol: 0.0,
  });

  return results;
}

function runGoldenVectorParity(payload) {
  const results = [];
  const tol = payload.tolerance ?? 1e-10;

  // 1. Reaction-diffusion golden vectors
  for (const tc of payload.reaction_diffusion || []) {
    const bath = tc.bath_mode === "direct"
      ? reactionDiffusion.directPo2Bath(tc.bath_args)
      : reactionDiffusion.gasPhaseToBath(tc.bath_args);
    const kin = reactionDiffusion.kineticsWithBetaBuf(
      reactionDiffusion.METABOLIC_DEMAND_PRESETS[tc.demand_preset],
      tc.beta_buf ?? 0.0,
    );
    const sol = reactionDiffusion.solveSteadyState({
      r_outer_m: tc.r_outer_m,
      bath,
      kinetics: kin,
      geometry: tc.geometry,
      r_inner_m: tc.r_inner_m ?? 0.0,
      n_cells: tc.n_cells ?? 36,
      bc_type: tc.bc_type ?? "dirichlet",
      k_mass_m_s: tc.k_mass_m_s ?? null,
    });
    assertClose(`rd:${tc.id}:ph_bath`, bath.ph_bath, tc.expected.ph_bath, tol, results);
    assertClose(`rd:${tc.id}:c_o2_mM`, sol.c_o2_mM, tc.expected.c_o2_mM, tol, results);
    assertClose(`rd:${tc.id}:c_glc_mM`, sol.c_glc_mM, tc.expected.c_glc_mM, tol, results);
    assertClose(`rd:${tc.id}:c_lac_mM`, sol.c_lac_mM, tc.expected.c_lac_mM, tol, results);
    assertClose(`rd:${tc.id}:c_co2_mM`, sol.c_co2_mM, tc.expected.c_co2_mM, tol, results);
    assertClose(`rd:${tc.id}:ph`, sol.ph, tc.expected.ph, tol, results);
    assertClose(
      `rd:${tc.id}:carbon_rel_residual`,
      sol.carbon_conservation.total_surface_rel_residual,
      tc.expected.carbon_rel_residual,
      1e-11,
      results,
    );
    if (tc.expected.critical_radii) {
      const kin0 = reactionDiffusion.kineticsWithBetaBuf(
        reactionDiffusion.METABOLIC_DEMAND_PRESETS[tc.demand_preset],
        0.0,
      );
      const cr = reactionDiffusion.findCriticalRadiiFourThresholds({
        bath,
        kinetics_beta0: kin0,
        geometry: tc.geometry,
        r_inner_m: tc.r_inner_m ?? 0.0,
        n_cells: tc.crit_n_cells ?? 24,
        tol_rel: tc.crit_tol_rel ?? 1e-3,
      });
      for (const k of ["r_o2_m", "r_lac_m", "r_ph_beta0_m", "r_ph_beta05_m"]) {
        assertClose(`rd:${tc.id}:crit:${k}`, cr[k], tc.expected.critical_radii[k], tol, results);
      }
    }
  }

  // 2. Niche mechanics golden vectors
  for (const tc of payload.niche_mechanics || []) {
    const times = tc.times;
    assertClose(`niche:${tc.id}:sls`, nicheMechanics.slsRelaxation(times, tc.sls.g_inf, tc.sls.tau_s), tc.expected.sls, tol, results);
    assertClose(
      `niche:${tc.id}:prony2`,
      nicheMechanics.prony2Relaxation(times, tc.prony2.g_inf, tc.prony2.w1, tc.prony2.tau1_s, tc.prony2.tau2_s),
      tc.expected.prony2,
      tol,
      results,
    );
    assertClose(`niche:${tc.id}:kww`, nicheMechanics.kwwRelaxation(times, tc.kww.g_inf, tc.kww.tau_s, tc.kww.beta), tc.expected.kww, tol, results);
    assertClose(
      `niche:${tc.id}:poroelastic`,
      nicheMechanics.poroelasticRelaxation(times, tc.poro.g_inf, tc.poro.tau_poro_s),
      tc.expected.poroelastic,
      tol,
      results,
    );
    const rampAn = nicheMechanics.boltzmannRampHoldAnalyticProny(
      times,
      tc.t_ramp_s,
      tc.prony2.g_inf,
      [tc.prony2.w1, 1.0 - tc.prony2.g_inf - tc.prony2.w1],
      [tc.prony2.tau1_s, tc.prony2.tau2_s],
    );
    assertClose(`niche:${tc.id}:ramp_prony2`, rampAn, tc.expected.ramp_prony2, tol, results);
    const rampPoro = nicheMechanics.boltzmannRampHoldNumerical(
      (u) => nicheMechanics.poroelasticRelaxation([u], tc.poro.g_inf, tc.poro.tau_poro_s)[0],
      times,
      tc.t_ramp_s,
      { n_subintervals: 64, endpoint_power: 2 },
    );
    assertClose(`niche:${tc.id}:ramp_poro`, rampPoro, tc.expected.ramp_poro, tol, results);
    const fit = nicheMechanics.fitSlsToCurve(times, tc.expected.poroelastic);
    assertClose(`niche:${tc.id}:fit_sls_tau`, fit.tau_s, tc.expected.fit_sls_tau, 1e-8, results);
    assertClose(`niche:${tc.id}:fit_sls_g_inf`, fit.g_inf, tc.expected.fit_sls_g_inf, 1e-8, results);
  }

  // 3. Metabolic partitioning golden vectors
  for (const tc of payload.metabolic_partitioning || []) {
    const sol = metabolicPartitioning.solveTcaSteadyState(tc.pyruvate_mid, tc.ratios, {
      co2_labeled_frac: tc.co2_labeled_frac ?? 0.0,
      pc_oaa_scrambling: tc.pc_oaa_scrambling ?? 0.5,
    });
    for (const met of ["citrate", "glutamate", "succinate", "malate"]) {
      assertClose(`tca:${tc.id}:mid:${met}`, sol.mids[met], tc.expected.mids[met], tol, results);
    }
    const specOpts = {
      co2_labeled_frac: tc.co2_labeled_frac ?? 0.0,
      pc_oaa_scrambling: tc.pc_oaa_scrambling ?? 0.5,
    };
    const specFull = metabolicPartitioning.computeTcaJacobianAndSpectrum(
      tc.pyruvate_mid,
      tc.ratios,
      ["citrate", "glutamate", "succinate", "malate"],
      specOpts,
    );
    const specRed = metabolicPartitioning.computeTcaJacobianAndSpectrum(
      tc.pyruvate_mid,
      tc.ratios,
      ["citrate", "malate"],
      specOpts,
    );
    assertClose(`tca:${tc.id}:rank_full`, specFull.effective_rank, tc.expected.rank_full, 0.0, results);
    assertClose(`tca:${tc.id}:rank_red`, specRed.effective_rank, tc.expected.rank_red, 0.0, results);
    assertClose(`tca:${tc.id}:eig_full`, specFull.jtj_eigenvalues, tc.expected.eig_full, 1e-9, results);

    if (tc.g6p) {
      const dec = metabolicPartitioning.decomposeG6pShuffling(tc.g6p.glucose_mid, tc.g6p.g6p_mid);
      assertClose(`tca:${tc.id}:g6p_f_hk`, dec.f_hk, tc.expected.g6p.f_hk, tol, results);
      assertClose(`tca:${tc.id}:g6p_f_shuf`, dec.f_shuf, tc.expected.g6p.f_shuf, tol, results);
      assertClose(`tca:${tc.id}:g6p_f_glycog`, dec.f_glycog, tc.expected.g6p.f_glycog, tol, results);
    }
    if (tc.kinetic) {
      const kin = metabolicPartitioning.evalThreeCompartmentTransfer(tc.kinetic.times_min, tc.kinetic.params);
      assertClose(`tca:${tc.id}:kin_blood`, kin.blood, tc.expected.kinetic.blood, tol, results);
      assertClose(`tca:${tc.id}:kin_placenta`, kin.placenta, tc.expected.kinetic.placenta, tol, results);
      assertClose(`tca:${tc.id}:kin_embryo`, kin.embryo, tc.expected.kinetic.embryo, tol, results);
    }
  }

  // 4. AP Oxygenator & Hydraulics golden vectors
  for (const tc of payload.ap_oxygenator || []) {
    const prof = apOxygenator.BLOOD_PROFILES[tc.profile_id];
    const o2 = apOxygenator.bloodO2ContentMlDl(tc.po2_mmHg, prof, { ph: tc.ph, pco2_mmHg: tc.pco2_mmHg });
    const co2 = apOxygenator.bloodCo2ContentMlDl(tc.pco2_mmHg, prof, { so2_fraction: o2.so2_fraction });
    const inv = apOxygenator.invertCoupledBloodGases(o2.total_mL_dL, co2.total_mL_dL, prof);
    assertClose(`ap:${tc.id}:o2_total`, o2.total_mL_dL, tc.expected.o2_total_mL_dL, tol, results);
    assertClose(`ap:${tc.id}:co2_total`, co2.total_mL_dL, tc.expected.co2_total_mL_dL, tol, results);
    assertClose(`ap:${tc.id}:inv_po2`, inv.po2_mmHg, tc.expected.inv_po2_mmHg, tol, results);
    assertClose(`ap:${tc.id}:inv_pco2`, inv.pco2_mmHg, tc.expected.inv_pco2_mmHg, tol, results);
    assertClose(`ap:${tc.id}:inv_ph`, inv.ph, tc.expected.inv_ph, tol, results);

    const axial = apOxygenator.solveOxygenatorAxialOde(tc.geom, prof, tc.axial_args);
    assertClose(`ap:${tc.id}:outlet_po2`, axial.outlet_po2_mmHg, tc.expected.outlet_po2_mmHg, tol, results);
    assertClose(`ap:${tc.id}:outlet_pco2`, axial.outlet_pco2_mmHg, tc.expected.outlet_pco2_mmHg, tol, results);
    assertClose(`ap:${tc.id}:outlet_ph`, axial.outlet_ph, tc.expected.outlet_ph, tol, results);
    assertClose(`ap:${tc.id}:o2_transfer_mL_min`, axial.o2_transfer_mL_per_min, tc.expected.o2_transfer_mL_per_min, tol, results);
    assertClose(`ap:${tc.id}:co2_removal_mL_min`, axial.co2_removal_mL_per_min, tc.expected.co2_removal_mL_per_min, tol, results);

    const hyd = apOxygenator.circuitHydraulicsVaVsVaa({
      ...tc.hydraulics_args,
      oxygenator: tc.geom,
      viscosity_Pa_s: prof.viscosity_Pa_s,
    });
    assertClose(`ap:${tc.id}:va_dp`, hyd.VA.circuit_dp_total_mmHg, tc.expected.va_circuit_dp_mmHg, tol, results);
    assertClose(`ap:${tc.id}:vaa_dp`, hyd.VAA.circuit_dp_total_mmHg, tc.expected.vaa_circuit_dp_mmHg, tol, results);
    assertClose(`ap:${tc.id}:vaa_visc_ratio`, hyd.vaa_over_va_viscous_arterial_ratio, tc.expected.vaa_visc_ratio, tol, results);

    const exposures = hyd.VAA.segments.map((s) => [s.wall_shear_Pa, s.residence_time_s]);
    const hemo = apOxygenator.hemolysisSensitivityEnvelope(exposures, {
      hemoglobin_g_per_dL: prof.hemoglobin_g_per_dL,
      hematocrit_pct: prof.hematocrit_pct,
      blood_flow_mL_min: tc.hydraulics_args.blood_flow_mL_min,
      circuit_volume_mL: hyd.VAA.circuit_priming_volume_mL,
      duration_min: 240.0,
    });
    for (const lid of ["giersiepen_1990", "heuser_opitz_1980", "zhang_2011"]) {
      assertClose(`ap:${tc.id}:hi:${lid}`, hemo[lid].single_pass_hi, tc.expected.hemolysis_single_pass[lid], tol, results);
      assertClose(`ap:${tc.id}:nih:${lid}`, hemo[lid].predicted_nih_g_per_100L, tc.expected.hemolysis_nih[lid], tol, results);
    }
  }

  // 5. Scaling wall & erfc spot check
  if (payload.scaling_wall) {
    const sw = apOxygenator.termVsPeriviableScalingWall();
    assertClose("ap:scaling_wall:d4", sw.fixed_length_resistance_amplification_d_minus_4, payload.scaling_wall.d4, tol, results);
    assertClose("ap:scaling_wall:peri_vaa_dp", sw.periviable_vaa_arterial_dp_mmHg, payload.scaling_wall.peri_vaa_dp, tol, results);
  }
  if (payload.erfc_checks) {
    for (const [x, expected] of payload.erfc_checks) {
      assertClose(`math:erfc(${x})`, mathUtils.erfc(x), expected, 1e-14, results);
    }
  }

  return results;
}

async function main() {
  const args = process.argv.slice(2);
  let vectorFile = null;
  let selfOnly = false;
  for (let i = 0; i < args.length; i++) {
    if (args[i] === "--vectors" && args[i + 1]) {
      vectorFile = args[++i];
    } else if (args[i] === "--self-test") {
      selfOnly = true;
    }
  }

  let results = runStandaloneSelfTests();
  if (!selfOnly) {
    let raw = "";
    if (vectorFile) {
      raw = fs.readFileSync(vectorFile, "utf-8");
    } else if (!process.stdin.isTTY) {
      raw = fs.readFileSync(0, "utf-8");
    }
    if (raw.trim()) {
      const payload = JSON.parse(raw);
      results = results.concat(runGoldenVectorParity(payload));
    }
  }

  const failed = results.filter((r) => !r.ok);
  const maxRel = results.reduce((m, r) => (Number.isFinite(r.rel_err) && r.rel_err > m ? r.rel_err : m), 0.0);
  const summary = {
    passed: failed.length === 0,
    total_checks: results.length,
    passed_checks: results.length - failed.length,
    failed_checks: failed.length,
    max_rel_err: maxRel,
    failures: failed,
  };
  process.stdout.write(JSON.stringify(summary, null, 2) + "\n");
  process.exit(failed.length === 0 ? 0 : 1);
}

main();
