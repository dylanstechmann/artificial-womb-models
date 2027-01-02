// Studio 4: Artificial Placenta Oxygenator, Strictly Separated Species, Cannulation d^-4 Wall,
// Module 3A 18-Design Pareto Grid, Wave F 100k Cliff + Live Design Overlay & Local Benchtop CSV Overlay.

import { el, fmt, fmtSci, renderLineChart, renderBarChart, renderScatterChart, parseBoundedCsv } from "../charts.js";

const GRID_18_GEOM_SPECS = {
  pmp_compact_0p05_d220: { blood_path_length_mm: 28.0, membrane_thickness_um: 50.0 },
  pmp_compact_0p065_d260: { blood_path_length_mm: 32.0, membrane_thickness_um: 50.0 },
  pmp_thick_0p065_d260_m120: { blood_path_length_mm: 32.0, membrane_thickness_um: 120.0 },
  pmp_dual_0p13_d260: { blood_path_length_mm: 32.0, membrane_thickness_um: 50.0 },
  pmp_dual_0p13_d260_long: { blood_path_length_mm: 52.0, membrane_thickness_um: 80.0 },
  pmp_dual_0p13_d360: { blood_path_length_mm: 36.0, membrane_thickness_um: 50.0 },
  pmp_mid_0p18_d300: { blood_path_length_mm: 38.0, membrane_thickness_um: 50.0 },
  pmp_mid_0p18_d300_thick: { blood_path_length_mm: 54.0, membrane_thickness_um: 110.0 },
  pmp_mid_0p18_d420: { blood_path_length_mm: 40.0, membrane_thickness_um: 50.0 },
  pmp_large_0p25_d340: { blood_path_length_mm: 42.0, membrane_thickness_um: 50.0 },
  pmp_large_0p25_d480: { blood_path_length_mm: 44.0, membrane_thickness_um: 50.0 },
  pdms_ufluid_0p04_d140: { blood_path_length_mm: 40.0, membrane_thickness_um: 40.0 },
  pdms_ufluid_0p06_d180: { blood_path_length_mm: 45.0, membrane_thickness_um: 40.0 },
  pdms_ufluid_0p08_d200: { blood_path_length_mm: 45.0, membrane_thickness_um: 40.0 },
  pdms_ufluid_0p08_d200_thick: { blood_path_length_mm: 65.0, membrane_thickness_um: 120.0 },
  pdms_ufluid_0p10_d240: { blood_path_length_mm: 50.0, membrane_thickness_um: 40.0 },
  pdms_ufluid_0p12_d280: { blood_path_length_mm: 50.0, membrane_thickness_um: 40.0 },
  pdms_ufluid_0p16_d320: { blood_path_length_mm: 55.0, membrane_thickness_um: 40.0 },
};

const GRID_18_CIRCUIT_BASELINE = {
  sweep_ratio: 2.0,
  inlet_po2_mmHg: 19.0,
  inlet_pco2_mmHg: 51.0,
  arterial_cannula_id_mm: 1.0,
  venous_cannula_id_mm: 1.4,
  cannula_length_mm: 35.0,
};

function clampNum(val, lo, hi, fallback) {
  const n = Number(val);
  return Number.isFinite(n) ? Math.max(lo, Math.min(hi, n)) : fallback;
}

export function initStudio4(container, data, ctx, initialPreset = null, initialParams = {}) {
  const s4 = data.studio_4_ap_oxygenator;
  const ox = ctx.solvers.apOxygenator;
  const wf = s4.wave_f_study_3_4a;
  const sw = s4.scaling_wall;
  const hey = s4.heyer_2025_nih_audit;

  container.innerHTML = "";
  const root = el("div", { class: "stack" });

  const state = { ...s4.design_presets[0].params };
  let activePresetId = s4.design_presets[0].id;
  let activeCohort = "24wk_VAA";
  let showGrid18 = true;
  let lastEval = null;
  let customBenchPts = []; // [{ label, dp, o2 }]

  // 1. Strictly Separated Species Banner + Selector
  const speciesBar = el("div", { class: "preset-bar" }, [
    el("span", { class: "bar-label", text: "Strictly Separated Blood Profile (No Cross-Species Pooling)" }),
  ]);
  const spBtns = {};
  const speciesBadge = el("div", { class: "banner banner-cyan" });

  // 2. Guided Scenario Presets
  const presetBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Guided Presets" })]);
  const presetBtns = {};

  const kpiGrid = el("div", { class: "kpi-grid" });
  const satBanner = el("div", { class: "banner banner-rose", hidden: true });
  const chartAxial = el("div", { class: "chart-wrap" });
  const chartBohr = el("div", { class: "chart-wrap" });
  const chartHyd = el("div", { class: "chart-wrap" });
  const hemHost = el("div", { class: "card" });

  const mkSlider = (id, label, min, max, step, val, unit, fn) => {
    const vs = el("span", { class: "ctrl-val", text: `${val} ${unit}` });
    const inp = el("input", { id, type: "range", min, max, step, value: val });
    inp.addEventListener("input", () => {
      const n = Number(inp.value);
      vs.textContent = `${n} ${unit}`;
      fn(n);
    });
    return {
      node: el("div", { class: "ctrl" }, [el("div", { class: "ctrl-head" }, [el("label", { for: id, text: label }), vs]), inp]),
      set(v) { inp.value = String(v); vs.textContent = `${v} ${unit}`; },
    };
  };

  const sFlow = mkSlider("ox-flow", "Blood Flow Q", 30, 180, 1, state.blood_flow_mL_min, "mL/min", (v) => { state.blood_flow_mL_min = v; recompute(true); });
  const sArtId = mkSlider("ox-artid", "Arterial Cannula ID (d⁻⁴ wall!)", 0.65, 1.65, 0.01, state.arterial_cannula_id_mm, "mm", (v) => { state.arterial_cannula_id_mm = v; recompute(true); });
  const sVenId = mkSlider("ox-venid", "Venous Cannula ID", 0.9, 2.2, 0.05, state.venous_cannula_id_mm, "mm", (v) => { state.venous_cannula_id_mm = v; recompute(true); });
  const sCannLen = mkSlider("ox-cannlen", "Cannula Length", 15, 80, 1, state.cannula_length_mm, "mm", (v) => { state.cannula_length_mm = v; recompute(true); });
  const sArea = mkSlider("ox-area", "Membrane Exchange Area", 0.03, 0.30, 0.01, state.exchange_area_m2, "m²", (v) => { state.exchange_area_m2 = v; recompute(true); });
  const sThick = mkSlider("ox-thick", "Membrane Thickness", 15, 120, 5, state.membrane_thickness_um, "µm", (v) => { state.membrane_thickness_um = v; recompute(true); });
  const sDh = mkSlider("ox-dh", "Hydraulic Channel Diameter", 100, 500, 10, state.hydraulic_diameter_um, "µm", (v) => { state.hydraulic_diameter_um = v; recompute(true); });
  const sPathLen = mkSlider("ox-pathlen", "Oxygenator Blood Path Length", 15, 90, 1, state.blood_path_length_mm, "mm", (v) => { state.blood_path_length_mm = v; recompute(true); });
  const sSweep = mkSlider("ox-sweep", "Gas Sweep Ratio (Q_gas/Q_blood)", 0.5, 5.0, 0.1, state.sweep_ratio, "×", (v) => { state.sweep_ratio = v; recompute(true); });
  const sInPo2 = mkSlider("ox-inpo2", "Inlet Venous pO₂", 10, 55, 1, state.inlet_po2_mmHg, "mmHg", (v) => { state.inlet_po2_mmHg = v; recompute(true); });
  const sInPco2 = mkSlider("ox-inpco2", "Inlet Venous pCO₂", 35, 70, 1, state.inlet_pco2_mmHg, "mmHg", (v) => { state.inlet_pco2_mmHg = v; recompute(true); });

  const cannSeg = el("div", { class: "seg-group" });
  const bVA = el("button", { type: "button", class: "seg-btn", text: "VA (1 Artery)" });
  const bVAA = el("button", { type: "button", class: "seg-btn", text: "VAA (2 Arteries · −50% ΔP_art)" });
  bVA.addEventListener("click", () => { state.cannulation_mode = "VA"; recompute(true); });
  bVAA.addEventListener("click", () => { state.cannulation_mode = "VAA"; recompute(true); });
  cannSeg.append(bVA, bVAA);

  const memSeg = el("div", { class: "seg-group" });
  const bPmp = el("button", { type: "button", class: "seg-btn", text: "Hollow-Fiber PMP" });
  const bPdms = el("button", { type: "button", class: "seg-btn", text: "Microfluidic PDMS" });
  bPmp.addEventListener("click", () => { state.membrane_kind = "hollow_fiber_pmp"; recompute(true); });
  bPdms.addEventListener("click", () => { state.membrane_kind = "microfluidic_pdms"; recompute(true); });
  memSeg.append(bPmp, bPdms);

  function syncSlidersFromState() {
    sFlow.set(Number(state.blood_flow_mL_min.toFixed(1)));
    sArtId.set(Number(state.arterial_cannula_id_mm.toFixed(2)));
    sVenId.set(Number(state.venous_cannula_id_mm.toFixed(2)));
    sCannLen.set(Math.round(state.cannula_length_mm));
    sArea.set(Number(state.exchange_area_m2.toFixed(3)));
    sThick.set(Math.round(state.membrane_thickness_um));
    sDh.set(Math.round(state.hydraulic_diameter_um));
    sPathLen.set(Math.round(state.blood_path_length_mm));
    sSweep.set(Number(state.sweep_ratio.toFixed(1)));
    sInPo2.set(Number(state.inlet_po2_mmHg.toFixed(1)));
    sInPco2.set(Number(state.inlet_pco2_mmHg.toFixed(1)));
  }

  function applyParamOverrides(params = {}) {
    if (!params || typeof params !== "object") return;
    if (params.cohort && wf.cohorts[params.cohort]) activeCohort = params.cohort;
    if (s4.blood_profiles[params.prof]) state.profile = params.prof;
    if (params.mem === "hollow_fiber_pmp" || params.mem === "microfluidic_pdms") state.membrane_kind = params.mem;
    if (params.mode === "VA" || params.mode === "VAA") state.cannulation_mode = params.mode;
    if (params.q !== undefined) state.blood_flow_mL_min = clampNum(params.q, 30, 180, state.blood_flow_mL_min);
    if (params.aid !== undefined) state.arterial_cannula_id_mm = clampNum(params.aid, 0.65, 1.65, state.arterial_cannula_id_mm);
    if (params.vid !== undefined) state.venous_cannula_id_mm = clampNum(params.vid, 0.9, 2.2, state.venous_cannula_id_mm);
    if (params.clen !== undefined) state.cannula_length_mm = clampNum(params.clen, 15, 80, state.cannula_length_mm);
    if (params.area !== undefined) state.exchange_area_m2 = clampNum(params.area, 0.03, 0.30, state.exchange_area_m2);
    if (params.thick !== undefined) state.membrane_thickness_um = clampNum(params.thick, 15, 120, state.membrane_thickness_um);
    if (params.dh !== undefined) state.hydraulic_diameter_um = clampNum(params.dh, 100, 500, state.hydraulic_diameter_um);
    if (params.plen !== undefined) state.blood_path_length_mm = clampNum(params.plen, 15, 90, state.blood_path_length_mm);
    if (params.sw !== undefined) state.sweep_ratio = clampNum(params.sw, 0.5, 5.0, state.sweep_ratio);
    if (params.po2 !== undefined) state.inlet_po2_mmHg = clampNum(params.po2, 10, 55, state.inlet_po2_mmHg);
    if (params.pco2 !== undefined) state.inlet_pco2_mmHg = clampNum(params.pco2, 35, 70, state.inlet_pco2_mmHg);
  }

  function loadGrid18Candidate(g18, cand) {
    const geomSpec = GRID_18_GEOM_SPECS[cand.design_id] || {
      blood_path_length_mm: cand.membrane_kind === "microfluidic_pdms" ? 45.0 : 36.0,
      membrane_thickness_um: cand.membrane_kind === "microfluidic_pdms" ? 40.0 : 50.0,
    };
    Object.assign(state, GRID_18_CIRCUIT_BASELINE, geomSpec, {
      profile: g18.profile_id || "human_fetal_hbf",
      membrane_kind: cand.membrane_kind,
      exchange_area_m2: cand.exchange_area_m2,
      hydraulic_diameter_um: cand.hydraulic_diameter_um,
      blood_flow_mL_min: g18.blood_flow_mL_min,
      cannulation_mode: cand.cannulation_mode,
    });
    syncSlidersFromState();
    recompute(true);
    ctx.setStatus(`Loaded Module 3A 18-grid design ${cand.design_id} (${g18.blood_flow_mL_min} mL/min, ${cand.cannulation_mode}, exact baseline circuit).`);
  }

  function applyPreset(pr, params = {}) {
    activePresetId = pr.id;
    Object.assign(state, pr.params);
    applyParamOverrides(params);
    syncSlidersFromState();
    Object.entries(presetBtns).forEach(([k, b]) => b.classList.toggle("active", k === pr.id));
    recompute(true);
  }

  for (const [pid, prof] of Object.entries(s4.blood_profiles)) {
    const b = el("button", { type: "button", class: "chip-btn", text: `${prof.species.split(" (")[0]} · P₅₀=${prof.p50_ref_mmHg} mmHg` });
    b.addEventListener("click", () => {
      state.profile = pid;
      recompute(true);
    });
    spBtns[pid] = b;
    speciesBar.append(b);
  }

  for (const pr of s4.design_presets) {
    const b = el("button", { type: "button", class: "chip-btn", text: pr.label });
    b.addEventListener("click", () => applyPreset(pr, {}));
    presetBtns[pr.id] = b;
    presetBar.append(b);
  }

  // ==================== WAVE F 100K + MODULE 3A 18-CANDIDATE PARETO GRID ====================
  const wfCard = el("div", { class: "card stack" });
  const cohortBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Wave F 100k Cohort (Human HbF)" })]);
  const cohortBtns = {};
  const grid18Toggle = el("button", { type: "button", class: "chip-btn active", text: "Overlay 18-Design Module 3A Grid" });
  grid18Toggle.addEventListener("click", () => {
    showGrid18 = !showGrid18;
    grid18Toggle.classList.toggle("active", showGrid18);
    drawWaveF34a();
  });
  const liveEnvelopePills = el("div", { class: "scope-badges" });
  const chartCliff = el("div", { class: "chart-wrap" });
  const chartPareto = el("div", { class: "chart-wrap" });
  const cohortSummary = el("div", { class: "kpi-grid" });
  const grid18TableHost = el("div", { class: "table-wrap" });
  const benchStatusHost = el("p", { class: "mono xs muted", style: "margin:0;" });

  function activeGrid18() {
    return activeCohort.startsWith("28wk") ? s4.pareto_18_grid_28wk : s4.pareto_18_grid_24wk;
  }

  function evaluateLiveEnvelopes(res, cohortObj) {
    if (!res || !cohortObj) return [];
    const g = res.gas;
    const hyd = res.active_hydraulics;
    const zNih = res.hemolysis.zhang_2011.predicted_nih_g_per_100L;
    return ["E1_relaxed", "E2_periviable_tight", "E3_ultra_tight"].map((ek) => {
      const th = cohortObj.exploratory_envelopes[ek].thresholds;
      const fails = [];
      if (g.o2_transfer_mL_per_min < th.o2_min) fails.push(`O₂<${th.o2_min}`);
      if (g.co2_removal_mL_per_min < th.co2_min) fails.push(`CO₂<${th.co2_min}`);
      if (hyd.circuit_dp_total_mmHg > th.dp_max) fails.push(`ΔP>${th.dp_max}`);
      if (hyd.circuit_priming_volume_mL > th.prime_max) fails.push(`Prime>${th.prime_max}`);
      if (zNih > th.nih_z_max) fails.push(`ZhangNIH>${th.nih_z_max}`);
      return { key: ek, label: ek.split("_")[0], pass: fails.length === 0, fails, thresholds: th };
    });
  }

  function drawWaveF34a() {
    Object.entries(cohortBtns).forEach(([k, b]) => b.classList.toggle("active", k === activeCohort));
    const c = wf.cohorts[activeCohort];
    const e1 = c.exploratory_envelopes.E1_relaxed;
    const e2 = c.exploratory_envelopes.E2_periviable_tight;
    const e3 = c.exploratory_envelopes.E3_ultra_tight;
    const g18 = activeGrid18();

    cohortSummary.innerHTML = "";
    cohortSummary.append(
      el("div", { class: "kpi kpi-cyan" }, [el("span", { class: "kpi-label", text: "Designs Evaluated" }), el("span", { class: "kpi-val", text: c.n_designs.toLocaleString() }), el("span", { class: "kpi-sub", text: `${c.cannulation_mode} · Q=${c.blood_flow_mL_min} mL/min` })]),
      el("div", { class: `kpi ${e1.periviable_cannula_le_0p90mm_n_feasible === 0 ? "kpi-danger" : "kpi-ok"}` }, [el("span", { class: "kpi-label", text: "≤0.90 mm Cliff (E1)" }), el("span", { class: "kpi-val", text: `${e1.periviable_cannula_le_0p90mm_n_feasible} / ${e1.periviable_cannula_le_0p90mm_n_total.toLocaleString()}` }), el("span", { class: "kpi-sub", text: e1.periviable_cannula_le_0p90mm_n_feasible === 0 ? "VA cliff: 0 feasible!" : "VAA rescues feasibility" })]),
      el("div", { class: "kpi kpi-accent" }, [el("span", { class: "kpi-label", text: "Pareto Non-Dominated" }), el("span", { class: "kpi-val", text: `${c.n_pareto_frontier} (18-grid: ${g18.n_pareto_frontier}/${g18.n_candidates})` }), el("span", { class: "kpi-sub", text: `E2 feasible: ${e2.n_joint_feasible} · E3: ${e3.n_joint_feasible}` })]),
      el("div", { class: "kpi kpi-warn" }, [el("span", { class: "kpi-label", text: "Giersiepen Loop Sat." }), el("span", { class: "kpi-val", text: String(c.n_loop_saturated_giersiepen) }), el("span", { class: "kpi-sub", text: `Zhang sat: ${c.n_loop_saturated_zhang}` })]),
    );

    liveEnvelopePills.innerHTML = "";
    if (lastEval) {
      const checks = evaluateLiveEnvelopes(lastEval, c);
      liveEnvelopePills.append(el("span", { class: "bar-label", text: `Live Slider Design vs ${activeCohort} Exploratory Bounds` }));
      for (const chk of checks) {
        liveEnvelopePills.append(el("span", {
          class: `pill ${chk.pass ? "pill-emerald" : "pill-rose"}`,
          text: chk.pass ? `${chk.label}: PASS (exploratory)` : `${chk.label}: Blocked (${chk.fails.join(", ")})`,
        }));
      }
    }

    const cohKeys = ["24wk_VA", "24wk_VAA", "28wk_VA", "28wk_VAA"];
    renderBarChart(chartCliff, {
      title: "100,000-Design Feasibility Across Cohorts — E1 Relaxed vs E2 Tight (% Joint Feasible)",
      yLabel: "Joint Feasible Designs (%)",
      categories: cohKeys,
      series: [
        { name: "E1 Relaxed (%)", color: "var(--cyan)", values: cohKeys.map((k) => wf.cohorts[k].exploratory_envelopes.E1_relaxed.joint_feasible_fraction * 100) },
        { name: "E2 Tight (%)", color: "var(--accent)", values: cohKeys.map((k) => wf.cohorts[k].exploratory_envelopes.E2_periviable_tight.joint_feasible_fraction * 100) },
        { name: "E1 ≤0.90 mm Cliff (%)", color: "var(--rose)", values: cohKeys.map((k) => wf.cohorts[k].exploratory_envelopes.E1_relaxed.periviable_cannula_le_0p90mm_feasible_fraction * 100) },
      ],
      showValues: true,
      valueFmt: (v) => `${fmt(v, 1)}%`,
      height: 230,
    });

    const witnesses = wf.verification_witnesses || [];
    const scatterPts = witnesses.map((w) => ({
      x: w.total_delta_p_mmHg,
      y: w.o2_transfer_mL_per_min,
      label: `Witness ${w.witness_id} (${w.membrane_kind}, ID=${fmt(w.arterial_cannula_id_mm, 2)}mm, Prime=${fmt(w.circuit_priming_volume_mL, 1)}mL)`,
      color: w.cohort.endsWith("VAA") ? "var(--accent)" : "var(--rose)",
      highlight: w.cohort === activeCohort,
      kind: "witness",
      data: w,
    }));

    if (showGrid18 && Array.isArray(g18?.candidates)) {
      for (const cand of g18.candidates) {
        scatterPts.push({
          x: cand.total_delta_p_mmHg,
          y: cand.o2_transfer_mL_per_min,
          label: `18-Grid ${cand.design_id} (${cand.pareto_non_dominated ? "Pareto" : "Dominated"}, Prime=${fmt(cand.circuit_priming_volume_mL, 1)}mL)`,
          color: cand.pareto_non_dominated ? "var(--violet)" : "var(--muted)",
          r: cand.pareto_non_dominated ? 4.4 : 3.4,
          kind: "grid18",
          data: cand,
        });
      }
    }

    for (const bp of customBenchPts) {
      scatterPts.push({
        x: bp.dp,
        y: bp.o2,
        label: `Local Benchtop CSV: ${bp.label}`,
        color: "var(--amber)",
        r: 5.5,
        highlight: true,
        kind: "bench",
      });
    }

    if (lastEval) {
      scatterPts.push({
        x: lastEval.active_hydraulics.circuit_dp_total_mmHg,
        y: lastEval.gas.o2_transfer_mL_per_min,
        label: `LIVE SLIDER DESIGN (${state.profile}, ${state.cannulation_mode}, ID=${state.arterial_cannula_id_mm}mm)`,
        color: "var(--cyan)",
        shape: "diamond",
        r: 7.0,
        highlight: true,
        kind: "live",
      });
    }

    const maxY = Math.max(12, ...scatterPts.map((p) => p.y)) * 1.08;
    const boxes = [
      {
        xMin: 0, xMax: e1.thresholds.dp_max, yMin: e1.thresholds.o2_min, yMax: maxY,
        label: `E1 (ΔP≤${e1.thresholds.dp_max}, O₂≥${e1.thresholds.o2_min})`,
        color: "var(--cyan)", fill: "var(--cyan-soft)", dash: "6 3",
      },
      {
        xMin: 0, xMax: e2.thresholds.dp_max, yMin: e2.thresholds.o2_min, yMax: maxY,
        label: `E2 (ΔP≤${e2.thresholds.dp_max}, O₂≥${e2.thresholds.o2_min})`,
        color: "var(--accent)", fill: "var(--accent-soft)", dash: "3 2",
      },
    ];

    const legend = [
      { color: "var(--cyan)", label: "Live Slider Design (◆)" },
      { color: "var(--accent)", label: "VAA Witness (Dual Artery)" },
      { color: "var(--rose)", label: "VA Witness (Single Artery)" },
    ];
    if (showGrid18) legend.push({ color: "var(--violet)", label: `Module 3A 18-Grid (${activeCohort.slice(0, 4)})` });
    if (customBenchPts.length) legend.push({ color: "var(--amber)", label: "Local Benchtop CSV Overlay" });

    renderScatterChart(chartPareto, {
      title: `Pareto Frontier + Live Design (◆) + Exploratory E1/E2 Boxes (${activeCohort}) — Click Any Witness/Grid Point!`,
      xLabel: "Total Circuit ΔP (mmHg)",
      yLabel: "O₂ Transfer (mL/min)",
      hint: "Shaded boxes show exploratory E1/E2 (ΔP, O₂) bounds (clinical_setpoints = false). Click any dot to load.",
      boxes,
      points: scatterPts,
      legend,
      onSelect(pt) {
        if (pt.kind === "witness" && pt.data) {
          const w = pt.data;
          Object.assign(state, {
            profile: w.profile_id || "human_fetal_hbf",
            membrane_kind: w.membrane_kind,
            exchange_area_m2: w.exchange_area_m2,
            hydraulic_diameter_um: w.hydraulic_diameter_um,
            blood_path_length_mm: w.blood_path_length_mm,
            membrane_thickness_um: w.membrane_thickness_um,
            blood_flow_mL_min: w.blood_flow_mL_min,
            sweep_ratio: w.sweep_ratio,
            cannulation_mode: w.cannulation_mode,
            arterial_cannula_id_mm: w.arterial_cannula_id_mm,
            venous_cannula_id_mm: w.venous_cannula_id_mm,
            cannula_length_mm: w.cannula_length_mm,
          });
          syncSlidersFromState();
          recompute(true);
          ctx.setStatus(`Loaded Wave F Pareto witness ${w.witness_id} into live AP Oxygenator lab.`);
        } else if (pt.kind === "grid18" && pt.data) {
          loadGrid18Candidate(g18, pt.data);
        }
      },
      height: 260,
    });

    // Render 18-Candidate Module 3A Deterministic Pareto Grid table
    grid18TableHost.innerHTML = "";
    const gRows = g18?.candidates || [];
    grid18TableHost.append(el("table", { class: "data-table" }, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: `Module 3A 18-Design Grid (${g18.blood_flow_mL_min} mL/min · ${g18.cannulation_mode})` }),
        el("th", { text: "Membrane" }),
        el("th", { text: "Area / Dh" }),
        el("th", { text: "O₂ (mL/min)" }),
        el("th", { text: "ΔP (mmHg)" }),
        el("th", { text: "Prime (mL)" }),
        el("th", { text: "Zhang NIH" }),
        el("th", { text: "Pareto" }),
      ])),
      el("tbody", {}, gRows.map((cand) => {
        const tr = el("tr", { class: "row-clickable", tabindex: 0 }, [
          el("td", { class: "mono xs", text: cand.design_id }),
          el("td", { class: "xs", text: cand.membrane_kind }),
          el("td", { class: "mono xs", text: `${fmt(cand.exchange_area_m2, 2)} m² · ${cand.hydraulic_diameter_um} µm` }),
          el("td", { class: "mono xs", text: fmt(cand.o2_transfer_mL_per_min, 2) }),
          el("td", { class: "mono xs", text: fmt(cand.total_delta_p_mmHg, 1) }),
          el("td", { class: "mono xs", text: fmt(cand.circuit_priming_volume_mL, 1) }),
          el("td", { class: "mono xs", text: fmt(cand.predicted_nih_zhang_g_per_100L, 4) }),
          el("td", {}, el("span", { class: `pill ${cand.pareto_non_dominated ? "pill-emerald" : "pill-neutral"}`, text: cand.pareto_non_dominated ? "Non-Dominated" : "Dominated" })),
        ]);
        const loadCand = () => loadGrid18Candidate(g18, cand);
        tr.addEventListener("click", loadCand);
        tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); loadCand(); } });
        return tr;
      })),
    ]));
  }

  function recompute(syncHash = false) {
    Object.entries(spBtns).forEach(([k, b]) => b.classList.toggle("active", k === state.profile));
    bVA.classList.toggle("active", state.cannulation_mode === "VA");
    bVAA.classList.toggle("active", state.cannulation_mode === "VAA");
    bPmp.classList.toggle("active", state.membrane_kind === "hollow_fiber_pmp");
    bPdms.classList.toggle("active", state.membrane_kind === "microfluidic_pdms");

    const prof = s4.blood_profiles[state.profile];
    const res = ox.evaluateOxygenatorDesign({ ...state, include_profile: true });
    lastEval = res;
    const g = res.gas;
    const hyd = res.active_hydraulics;
    const hVA = res.hydraulics_comparison.VA;
    const hVAA = res.hydraulics_comparison.VAA;
    const hem = res.hemolysis;
    const anySat = Object.values(hem).some((h) => h.loop_hi_saturated);

    speciesBadge.innerHTML = "";
    speciesBadge.append(
      el("p", { class: "banner-title" }, [
        el("span", { class: "pill pill-cyan", text: state.profile }),
        prof.species,
        el("span", { class: "pill pill-neutral", text: `Hb ${prof.hemoglobin_g_per_dL} g/dL · Hct ${prof.hematocrit_pct}% · P₅₀ ${prof.p50_ref_mmHg} mmHg` }),
      ]),
      el("p", { text: "Species blood-gas curves (Hill+Bohr O₂ & Davenport+Haldane CO₂) are strictly isolated — never pooled across fetal human, porcine ISO 7199, or bovine benchtop blood." }),
    );

    satBanner.hidden = !anySat;
    if (anySat) {
      satBanner.innerHTML = "";
      satBanner.append(
        el("p", { class: "banner-title" }, [
          el("span", { class: "pill pill-rose", text: "HEMOLYSIS LOOP SATURATION" }),
          "Wall-shear power-law HI reaches loop saturation (>= 100%) over the 240-min window!",
        ]),
        el("p", { text: `Arterial wall shear = ${fmt(hyd.arterial_wall_shear_Pa, 1)} Pa (${state.cannulation_mode}, ID = ${state.arterial_cannula_id_mm} mm). Switching VA → VAA halves per-artery flow and drops arterial ΔP from ${fmt(hVA.arterial_dp_total_mmHg, 1)} to ${fmt(hVAA.arterial_dp_total_mmHg, 1)} mmHg.` }),
      );
    }

    const maxMassRes = Math.max(g.o2_mass_balance_rel_residual, g.co2_mass_balance_rel_residual);
    kpiGrid.innerHTML = "";
    kpiGrid.append(
      el("div", { class: "kpi kpi-cyan" }, [
        el("span", { class: "kpi-label", text: "O₂ Transfer / Outlet sO₂" }),
        el("span", { class: "kpi-val", text: `${fmt(g.o2_transfer_mL_per_min, 2)} mL/min` }),
        el("span", { class: "kpi-sub", text: `sO₂ ${fmt(g.inlet_so2_pct, 1)}% → ${fmt(g.outlet_so2_pct, 1)}%` }),
      ]),
      el("div", { class: "kpi kpi-accent" }, [
        el("span", { class: "kpi-label", text: "CO₂ Removal / Outlet pH" }),
        el("span", { class: "kpi-val", text: `${fmt(g.co2_removal_mL_per_min, 2)} mL/min` }),
        el("span", { class: "kpi-sub", text: `pCO₂ ${fmt(g.inlet_pco2_mmHg, 1)} → ${fmt(g.outlet_pco2_mmHg, 1)} · pH ${fmt(g.outlet_ph, 3)}` }),
      ]),
      el("div", { class: `kpi ${hyd.circuit_dp_total_mmHg > 60 ? "kpi-danger" : hyd.circuit_dp_total_mmHg > 35 ? "kpi-warn" : "kpi-ok"}` }, [
        el("span", { class: "kpi-label", text: `Total ΔP (${state.cannulation_mode})` }),
        el("span", { class: "kpi-val", text: `${fmt(hyd.circuit_dp_total_mmHg, 1)} mmHg` }),
        el("span", { class: "kpi-sub", text: `VA ${fmt(hVA.circuit_dp_total_mmHg, 1)} vs VAA ${fmt(hVAA.circuit_dp_total_mmHg, 1)} · Prime ${fmt(hyd.circuit_priming_volume_mL, 1)} mL` }),
      ]),
      el("div", { class: `kpi ${maxMassRes < 1e-12 ? "kpi-ok" : "kpi-warn"}` }, [
        el("span", { class: "kpi-label", text: "Gas Mass Balance Residual" }),
        el("span", { class: "kpi-val", text: fmtSci(maxMassRes, 2) }),
        el("span", { class: "kpi-sub", text: `Art shear: ${fmt(hyd.arterial_wall_shear_Pa, 1)} Pa` }),
      ]),
    );

    const ax = g.axial_profile || [];
    renderLineChart(chartAxial, {
      title: `1D Axial RK4 Gas Exchange Profile (ξ = 0 inlet → 1 outlet · ${state.membrane_kind})`,
      xLabel: "Normalized Axial Coordinate ξ",
      yLabel: "Partial Pressure (mmHg) / sO₂ (%)",
      series: [
        { name: "pO₂ (mmHg)", color: "var(--cyan)", points: ax.map((p) => [p.xi, p.po2_mmHg]) },
        { name: "pCO₂ (mmHg)", color: "var(--violet)", points: ax.map((p) => [p.xi, p.pco2_mmHg]) },
        { name: "sO₂ (%)", color: "var(--accent)", dash: "5 3", points: ax.map((p) => [p.xi, p.so2_pct]) },
      ],
      height: 230,
    });

    const po2Grid = Array.from({ length: 45 }, (_, i) => i * 2.5);
    const p50In = ox.effectiveP50MmHg(g.inlet_ph, g.inlet_pco2_mmHg, ox.BLOOD_PROFILES[state.profile]);
    const p50Out = ox.effectiveP50MmHg(g.outlet_ph, g.outlet_pco2_mmHg, ox.BLOOD_PROFILES[state.profile]);
    renderLineChart(chartBohr, {
      title: `Hill + Bohr O₂ Dissociation (${state.profile} · P₅₀ ${fmt(p50In, 1)} → ${fmt(p50Out, 1)} mmHg)`,
      xLabel: "pO₂ (mmHg)",
      yLabel: "O₂ Saturation sO₂ (%)",
      yDomain: [0, 102],
      series: [
        { name: `Inlet (pH ${fmt(g.inlet_ph, 2)})`, color: "var(--amber)", dash: "5 3", points: po2Grid.map((x) => [x, ox.hillSo2(x, p50In, prof.hill_n) * 100]) },
        { name: `Outlet (pH ${fmt(g.outlet_ph, 2)})`, color: "var(--cyan)", points: po2Grid.map((x) => [x, ox.hillSo2(x, p50Out, prof.hill_n) * 100]) },
      ],
      xRefs: [
        { x: g.inlet_po2_mmHg, label: "Inlet", color: "var(--amber)" },
        { x: g.outlet_po2_mmHg, label: "Outlet", color: "var(--cyan)" },
      ],
      height: 230,
    });

    renderBarChart(chartHyd, {
      title: "VA vs VAA Circuit Pressure Drop Breakdown (mmHg)",
      yLabel: "Pressure Drop ΔP (mmHg)",
      categories: ["Arterial Cannula", "Venous Cannula", "Oxygenator", "Tubing", "Total Circuit"],
      series: [
        { name: "VA (Single Artery)", color: "var(--rose)", values: [hVA.arterial_dp_total_mmHg, hVA.venous_dp_total_mmHg, hVA.oxygenator_dp_total_mmHg, hVA.tubing_dp_total_mmHg, hVA.circuit_dp_total_mmHg] },
        { name: "VAA (Dual Artery)", color: "var(--accent)", values: [hVAA.arterial_dp_total_mmHg, hVAA.venous_dp_total_mmHg, hVAA.oxygenator_dp_total_mmHg, hVAA.tubing_dp_total_mmHg, hVAA.circuit_dp_total_mmHg] },
      ],
      showValues: true,
      valueFmt: (v) => fmt(v, 1),
      height: 220,
    });

    hemHost.innerHTML = "";
    const hemRows = [
      ["Giersiepen (1990) — High-shear upper", hem.giersiepen_1990],
      ["Heuser & Opitz (1980) — Mid-range Couette", hem.heuser_opitz_1980],
      ["Zhang (2011) — Lower laminar CFD", hem.zhang_2011],
    ];
    hemHost.append(
      el("div", { class: "card-header" }, [
        el("h3", { text: "3-Law Wall-Shear Hemolysis Envelope (240-min Loop)" }),
        el("span", { class: `pill ${anySat ? "pill-rose" : "pill-emerald"}`, text: anySat ? "SATURATION FLAGGED" : "Unsaturated" }),
      ]),
      el("div", { class: "table-wrap" }, el("table", { class: "data-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", { text: "Power-Law Correlation" }),
          el("th", { text: "Single-Pass HI" }),
          el("th", { text: "240m Loop HI" }),
          el("th", { text: "Predicted NIH (g/100L)" }),
          el("th", { text: "Status" }),
        ])),
        el("tbody", {}, hemRows.map(([name, h]) => el("tr", {}, [
          el("td", { class: "small", text: name }),
          el("td", { class: "mono xs", text: fmtSci(h.single_pass_hi, 2) }),
          el("td", { class: "mono xs", text: `${fmt(h.loop_hi * 100, 3)}%` }),
          el("td", { class: "mono xs", text: fmt(h.predicted_nih_g_per_100L, 4) }),
          el("td", {}, el("span", { class: `pill ${h.loop_hi_saturated ? "pill-rose" : "pill-emerald"}`, text: h.loop_hi_saturated ? "SATURATED" : "OK" })),
        ]))),
      ])),
    );

    if (customBenchPts.length) {
      const meanDpErr = customBenchPts.reduce((a, p) => a + Math.abs(p.dp - hyd.circuit_dp_total_mmHg), 0) / customBenchPts.length;
      const meanO2Err = customBenchPts.reduce((a, p) => a + Math.abs(p.o2 - g.o2_transfer_mL_per_min), 0) / customBenchPts.length;
      benchStatusHost.textContent = `Local Benchtop Overlay (${customBenchPts.length} pts plotted on Pareto scatter): mean |Δ(ΔP)| vs live design = ${fmt(meanDpErr, 2)} mmHg · mean |ΔO₂| = ${fmt(meanO2Err, 2)} mL/min.`;
    } else {
      benchStatusHost.textContent = "";
    }

    drawWaveF34a();

    if (syncHash) {
      ctx.syncPresetHash(activePresetId, {
        cohort: activeCohort,
        prof: state.profile,
        mode: state.cannulation_mode,
        mem: state.membrane_kind,
        q: Number(state.blood_flow_mL_min.toFixed(1)),
        aid: Number(state.arterial_cannula_id_mm.toFixed(2)),
        area: Number(state.exchange_area_m2.toFixed(2)),
        plen: Math.round(state.blood_path_length_mm),
        clen: Math.round(state.cannula_length_mm),
      });
    }

    ctx.setExport({
      json: () => ({ params: state, evaluation: res, active_cohort: activeCohort }),
      csvRows: () => ax.map((p) => ({ xi: p.xi, po2_mmHg: p.po2_mmHg, pco2_mmHg: p.pco2_mmHg, so2_pct: p.so2_pct, ph: p.ph })),
      cliCommand: "wombmodels ap-oxygenator-benchmark --root . --out artifacts/ap-oxygenator-explorer",
      briefMarkdown: () => [
        `- **Blood Profile (strictly isolated):** \`${state.profile}\` (${prof.species})`,
        `- **Geometry & Circuit:** \`${state.cannulation_mode}\` · \`${state.membrane_kind}\` · \`Q=${state.blood_flow_mL_min} mL/min\` · \`ID_art=${state.arterial_cannula_id_mm} mm\` · \`ID_ven=${state.venous_cannula_id_mm} mm\` · \`L_cann=${state.cannula_length_mm} mm\` · \`A=${state.exchange_area_m2} m²\` · \`Dh=${state.hydraulic_diameter_um} µm\` · \`L_path=${state.blood_path_length_mm} mm\``,
        `- **Live Outputs:** \`O₂=${fmt(g.o2_transfer_mL_per_min, 2)} mL/min\`, \`CO₂=${fmt(g.co2_removal_mL_per_min, 2)} mL/min\`, \`ΔP=${fmt(hyd.circuit_dp_total_mmHg, 1)} mmHg\` (\`VA ${fmt(hVA.circuit_dp_total_mmHg, 1)}\` vs \`VAA ${fmt(hVAA.circuit_dp_total_mmHg, 1)}\`), \`Prime=${fmt(hyd.circuit_priming_volume_mL, 1)} mL\`, \`Zhang NIH=${fmt(hem.zhang_2011.predicted_nih_g_per_100L, 4)} g/100L\`, saturation flagged = \`${anySat}\`.`,
      ].join("\n"),
    });
    ctx.setStatus(`Studio 4 Live AP Oxy (${state.profile}, ${state.cannulation_mode}): O₂=${fmt(g.o2_transfer_mL_per_min, 2)} mL/min · ΔP=${fmt(hyd.circuit_dp_total_mmHg, 1)} mmHg · Zhang NIH=${fmt(hem.zhang_2011.predicted_nih_g_per_100L, 4)}`);
  }

  for (const ck of ["24wk_VA", "24wk_VAA", "28wk_VA", "28wk_VAA"]) {
    const b = el("button", { type: "button", class: "chip-btn", text: ck.replace("_", " · ") });
    b.addEventListener("click", () => {
      activeCohort = ck;
      drawWaveF34a();
      ctx.syncPresetHash(activePresetId, {
        cohort: activeCohort,
        prof: state.profile,
        mode: state.cannulation_mode,
        mem: state.membrane_kind,
        q: Number(state.blood_flow_mL_min.toFixed(1)),
        aid: Number(state.arterial_cannula_id_mm.toFixed(2)),
        area: Number(state.exchange_area_m2.toFixed(2)),
        plen: Math.round(state.blood_path_length_mm),
        clen: Math.round(state.cannula_length_mm),
      });
    });
    cohortBtns[ck] = b;
    cohortBar.append(b);
  }
  cohortBar.append(grid18Toggle);

  // Client-side Benchtop Gas / ΔP CSV Overlay Drawer
  const benchArea = el("textarea", {
    class: "overlay-textarea",
    placeholder: "label,total_delta_p_mmHg,o2_transfer_mL_per_min\nMockLoop_65mL,28.4,5.8\nMockLoop_90mL,44.1,7.1",
    "aria-label": "Paste benchtop oxygenator delta-P and O2 transfer CSV",
  });
  const benchErr = el("p", { class: "xs muted", style: "margin:0;" });
  const benchFileInp = el("input", { type: "file", accept: ".csv,.txt" });

  function applyBenchCsv(raw) {
    if (!raw.trim()) {
      customBenchPts = [];
      benchErr.textContent = "Benchtop overlay cleared.";
      recompute(false);
      return;
    }
    const res = parseBoundedCsv(raw, {
      maxBytes: 256 * 1024,
      maxRows: 500,
      maxCols: 16,
      requiredCols: ["total_delta_p_mmHg", "o2_transfer_mL_per_min"],
      numericCols: ["total_delta_p_mmHg", "o2_transfer_mL_per_min"],
    });
    if (!res.ok) { benchErr.textContent = `Rejected CSV: ${res.error}`; return; }
    const pts = [];
    for (let i = 0; i < res.rows.length; i++) {
      const r = res.rows[i];
      const dpKey = Object.keys(r).find((k) => k.toLowerCase() === "total_delta_p_mmhg");
      const o2Key = Object.keys(r).find((k) => k.toLowerCase() === "o2_transfer_ml_per_min");
      const lblKey = Object.keys(r).find((k) => k.toLowerCase() === "label");
      const dp = r[dpKey];
      const o2 = r[o2Key];
      if (dp < 0 || dp > 1000 || o2 < 0 || o2 > 200) {
        benchErr.textContent = `Row ${i + 2} out of bounds (expected 0<=ΔP<=1000 mmHg, 0<=O₂<=200 mL/min).`;
        return;
      }
      pts.push({ label: lblKey ? String(r[lblKey]).slice(0, 48) : `Bench_${i + 1}`, dp, o2 });
    }
    customBenchPts = pts;
    benchErr.textContent = `Plotted ${pts.length} local benchtop points onto Pareto scatter (zero network transfer).`;
    recompute(false);
  }

  benchFileInp.addEventListener("change", () => {
    const f = benchFileInp.files?.[0];
    if (!f) return;
    if (f.size > 256 * 1024) { benchErr.textContent = "File exceeds 256 KB cap."; return; }
    f.text().then((txt) => { benchArea.value = txt; applyBenchCsv(txt); });
  });

  const benchOverlayDrawer = el("details", { class: "overlay-drawer" }, [
    el("summary", {}, [
      el("span", { text: "Local Client-Side Lab Overlay: Plot Non-Biological Benchtop ΔP / O₂ CSV on Pareto Chart" }),
      el("span", { class: "pill pill-amber", text: "Browser-Only · Strictly Non-Clinical" }),
    ]),
    el("div", { class: "overlay-body" }, [
      el("p", { class: "xs muted", style: "margin:0;", text: "Paste or drop a CSV with headers label,total_delta_p_mmHg,o2_transfer_mL_per_min (<= 256 KB, <= 500 rows). Plots local benchtop sweep points beside the live design diamond and Wave F Pareto frontier." }),
      benchArea,
      el("div", { class: "overlay-actions" }, [
        el("button", { type: "button", class: "chip-btn active", text: "Plot Benchtop CSV", onClick: () => applyBenchCsv(benchArea.value) }),
        el("button", { type: "button", class: "chip-btn", text: "Load Mock-Loop Example", onClick: () => { benchArea.value = "label,total_delta_p_mmHg,o2_transfer_mL_per_min\nMock_VAA_0.10m2,22.5,5.9\nMock_VAA_0.14m2,31.0,7.2\nMock_VA_0.87mm,74.2,5.6"; applyBenchCsv(benchArea.value); } }),
        el("button", { type: "button", class: "chip-btn", text: "Clear", onClick: () => { benchArea.value = ""; applyBenchCsv(""); } }),
        el("label", { class: "file-input-label" }, ["Choose CSV File", benchFileInp]),
      ]),
      benchErr,
      benchStatusHost,
    ]),
  ]);

  wfCard.append(
    el("div", { class: "card-header" }, [
      el("h3", { text: `Wave F Study 3.4A (${wf.total_designs_evaluated.toLocaleString()} Designs) & Module 3A 18-Design Grid` }),
      el("span", { class: "pill pill-neutral", text: "clinical_setpoints = false" }),
    ]),
    cohortBar,
    liveEnvelopePills,
    cohortSummary,
    el("div", { class: "grid-2" }, [chartCliff, chartPareto]),
    benchOverlayDrawer,
    grid18TableHost,
  );

  const refsCard = el("div", { class: "grid-2" }, [
    el("div", { class: "card" }, [
      el("h3", { text: `Term vs Periviable ${fmt(sw.fixed_length_resistance_amplification_d_minus_4, 2)}× d⁻⁴ Scaling Wall`, style: "margin-bottom:8px;" }),
      el("p", { class: "small muted", style: "margin:0 0 8px;", text: `Isometric scaling from term (${sw.term_mass_g} g, arterial ID ${sw.term_arterial_id_mm} mm) to periviable (${sw.periviable_mass_g} g, ID ${fmt(sw.periviable_scaled_arterial_id_mm, 2)} mm) amplifies fixed-length resistance ${fmt(sw.fixed_length_resistance_amplification_d_minus_4, 2)}× and wall shear ${fmt(sw.fixed_flow_wall_shear_amplification_d_minus_3, 2)}×.` }),
      el("p", { class: "mono xs", style: "margin:0;", text: `VA arterial ΔP: ${fmt(sw.term_va_arterial_dp_mmHg, 1)} → ${fmt(sw.periviable_va_arterial_dp_mmHg, 1)} mmHg · VAA halves to ${fmt(sw.periviable_vaa_arterial_dp_mmHg, 1)} mmHg.` }),
    ]),
    el("div", { class: "card" }, [
      el("h3", { text: "ASTM F1841 NIH Unit Audit (Heyer 2025 Eq. 1)", style: "margin-bottom:8px;" }),
      el("p", { class: "small muted", style: "margin:0 0 8px;", text: hey.citation }),
      el("p", { class: "mono xs", style: "margin:0;", text: `Corrected NIH = ${fmt(hey.neonatal_audit.nih_g_per_100L, 4)} g/100L vs literal Eq. 1 = ${fmt(hey.neonatal_audit.nih_heyer_eq1_literal_erroneous_div1000, 6)} (${hey.neonatal_audit.eq1_error_factor}× error; ${fmt(hey.neonatal_audit.prime_depletion_pct, 2)}% prime draw depletion).` }),
    ]),
  ]);

  const ctrlCard = el("div", { class: "card" }, [
    el("h3", { text: "Live AP Oxygenator & Cannula Controls", style: "margin-bottom:10px;" }),
    el("div", { class: "ctrl" }, [el("span", { class: "xs muted", text: "Umbilical Cannulation" }), cannSeg]),
    el("div", { class: "ctrl" }, [el("span", { class: "xs muted", text: "Membrane Architecture" }), memSeg]),
    sFlow.node, sArtId.node, sVenId.node, sCannLen.node, sArea.node, sThick.node, sDh.node, sPathLen.node, sSweep.node, sInPo2.node, sInPco2.node,
  ]);

  root.append(
    speciesBar,
    speciesBadge,
    presetBar,
    satBanner,
    el("div", { class: "split" }, [
      ctrlCard,
      el("div", { class: "stack" }, [
        kpiGrid,
        el("div", { class: "grid-2" }, [chartAxial, chartBohr]),
        chartHyd,
        hemHost,
      ]),
    ]),
    wfCard,
    refsCard,
  );
  container.append(root);

  if (initialPreset && wf.cohorts[initialPreset]) {
    activeCohort = initialPreset;
    activePresetId = initialPreset;
    const coh = wf.cohorts[initialPreset];
    Object.assign(state, GRID_18_CIRCUIT_BASELINE, {
      profile: "human_fetal_hbf",
      blood_flow_mL_min: coh.blood_flow_mL_min,
      cannulation_mode: coh.cannulation_mode,
    });
    applyParamOverrides(initialParams);
    syncSlidersFromState();
    recompute(true);
  } else {
    const startPreset = s4.design_presets.find((p) => p.id === initialPreset) || s4.design_presets[0];
    applyPreset(startPreset, initialParams);
  }

  return {
    applyPreset(id, params = {}) {
      if (id && wf.cohorts[id]) {
        activeCohort = id;
        activePresetId = id;
        const coh = wf.cohorts[id];
        Object.assign(state, {
          profile: "human_fetal_hbf",
          blood_flow_mL_min: coh.blood_flow_mL_min,
          cannulation_mode: coh.cannulation_mode,
        });
        applyParamOverrides(params);
        syncSlidersFromState();
        recompute(true);
        return;
      }
      const found = s4.design_presets.find((p) => p.id === id);
      if (found) applyPreset(found, params);
      else if (params && Object.keys(params).length) {
        applyParamOverrides(params);
        syncSlidersFromState();
        recompute(true);
      }
    },
  };
}
