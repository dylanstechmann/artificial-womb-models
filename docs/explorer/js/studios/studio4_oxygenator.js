// Studio 4: Artificial Placenta Oxygenator, Strictly Separated Species, Cannulation d^-4 Wall & Wave F 100k Pareto Cliff

import { el, fmt, fmtSci, renderLineChart, renderBarChart, renderScatterChart } from "../charts.js";

export function initStudio4(container, data, ctx, initialPreset) {
  const s4 = data.studio_4_ap_oxygenator;
  const ox = ctx.solvers.apOxygenator;

  container.innerHTML = "";
  const root = el("div", { class: "stack" });

  const state = { ...s4.design_presets[0].params };
  let activeCohort = "24wk_VAA";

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

  const sFlow = mkSlider("ox-flow", "Blood Flow Q", 30, 180, 1, state.blood_flow_mL_min, "mL/min", (v) => { state.blood_flow_mL_min = v; recompute(); });
  const sArtId = mkSlider("ox-artid", "Arterial Cannula ID (d⁻⁴ wall!)", 0.65, 1.65, 0.01, state.arterial_cannula_id_mm, "mm", (v) => { state.arterial_cannula_id_mm = v; recompute(); });
  const sVenId = mkSlider("ox-venid", "Venous Cannula ID", 0.9, 2.2, 0.05, state.venous_cannula_id_mm, "mm", (v) => { state.venous_cannula_id_mm = v; recompute(); });
  const sArea = mkSlider("ox-area", "Membrane Exchange Area", 0.03, 0.30, 0.01, state.exchange_area_m2, "m²", (v) => { state.exchange_area_m2 = v; recompute(); });
  const sThick = mkSlider("ox-thick", "Membrane Thickness", 15, 120, 5, state.membrane_thickness_um, "µm", (v) => { state.membrane_thickness_um = v; recompute(); });
  const sDh = mkSlider("ox-dh", "Hydraulic Channel Diameter", 100, 450, 10, state.hydraulic_diameter_um, "µm", (v) => { state.hydraulic_diameter_um = v; recompute(); });
  const sSweep = mkSlider("ox-sweep", "Gas Sweep Ratio (Q_gas/Q_blood)", 0.5, 5.0, 0.1, state.sweep_ratio, "×", (v) => { state.sweep_ratio = v; recompute(); });
  const sInPo2 = mkSlider("ox-inpo2", "Inlet Venous pO₂", 10, 55, 1, state.inlet_po2_mmHg, "mmHg", (v) => { state.inlet_po2_mmHg = v; recompute(); });
  const sInPco2 = mkSlider("ox-inpco2", "Inlet Venous pCO₂", 35, 70, 1, state.inlet_pco2_mmHg, "mmHg", (v) => { state.inlet_pco2_mmHg = v; recompute(); });

  const cannSeg = el("div", { class: "seg-group" });
  const bVA = el("button", { type: "button", class: "seg-btn", text: "VA (1 Artery)" });
  const bVAA = el("button", { type: "button", class: "seg-btn", text: "VAA (2 Arteries · −50% ΔP_art)" });
  bVA.addEventListener("click", () => { state.cannulation_mode = "VA"; recompute(); });
  bVAA.addEventListener("click", () => { state.cannulation_mode = "VAA"; recompute(); });
  cannSeg.append(bVA, bVAA);

  const memSeg = el("div", { class: "seg-group" });
  const bPmp = el("button", { type: "button", class: "seg-btn", text: "Hollow-Fiber PMP" });
  const bPdms = el("button", { type: "button", class: "seg-btn", text: "Microfluidic PDMS" });
  bPmp.addEventListener("click", () => { state.membrane_kind = "hollow_fiber_pmp"; recompute(); });
  bPdms.addEventListener("click", () => { state.membrane_kind = "microfluidic_pdms"; recompute(); });
  memSeg.append(bPmp, bPdms);

  function syncSlidersFromState() {
    sFlow.set(Number(state.blood_flow_mL_min.toFixed(1)));
    sArtId.set(Number(state.arterial_cannula_id_mm.toFixed(2)));
    sVenId.set(Number(state.venous_cannula_id_mm.toFixed(2)));
    sArea.set(Number(state.exchange_area_m2.toFixed(3)));
    sThick.set(Math.round(state.membrane_thickness_um));
    sDh.set(Math.round(state.hydraulic_diameter_um));
    sSweep.set(Number(state.sweep_ratio.toFixed(1)));
    sInPo2.set(Number(state.inlet_po2_mmHg.toFixed(1)));
    sInPco2.set(Number(state.inlet_pco2_mmHg.toFixed(1)));
  }

  function applyPreset(pr) {
    Object.assign(state, pr.params);
    syncSlidersFromState();
    Object.entries(presetBtns).forEach(([k, b]) => b.classList.toggle("active", k === pr.id));
    ctx.syncPresetHash(pr.id);
    recompute();
  }

  for (const [pid, prof] of Object.entries(s4.blood_profiles)) {
    const b = el("button", { type: "button", class: "chip-btn", text: `${prof.species.split(" (")[0]} · P₅₀=${prof.p50_ref_mmHg} mmHg` });
    b.addEventListener("click", () => {
      state.profile = pid;
      recompute();
    });
    spBtns[pid] = b;
    speciesBar.append(b);
  }

  for (const pr of s4.design_presets) {
    const b = el("button", { type: "button", class: "chip-btn", text: pr.label });
    b.addEventListener("click", () => applyPreset(pr));
    presetBtns[pr.id] = b;
    presetBar.append(b);
  }

  function recompute() {
    Object.entries(spBtns).forEach(([k, b]) => b.classList.toggle("active", k === state.profile));
    bVA.classList.toggle("active", state.cannulation_mode === "VA");
    bVAA.classList.toggle("active", state.cannulation_mode === "VAA");
    bPmp.classList.toggle("active", state.membrane_kind === "hollow_fiber_pmp");
    bPdms.classList.toggle("active", state.membrane_kind === "microfluidic_pdms");

    const prof = s4.blood_profiles[state.profile];
    const res = ox.evaluateOxygenatorDesign({ ...state, include_profile: true });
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

    // Live Bohr curve comparing inlet pH vs outlet pH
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

    ctx.setExport({
      json: () => ({ params: state, evaluation: res }),
      csvRows: () => ax.map((p) => ({ xi: p.xi, po2_mmHg: p.po2_mmHg, pco2_mmHg: p.pco2_mmHg, so2_pct: p.so2_pct, ph: p.ph })),
    });
    ctx.setStatus(`Studio 4 Live AP Oxy (${state.profile}, ${state.cannulation_mode}): O₂=${fmt(g.o2_transfer_mL_per_min, 2)} mL/min · ΔP=${fmt(hyd.circuit_dp_total_mmHg, 1)} mmHg · Zhang NIH=${fmt(hem.zhang_2011.predicted_nih_g_per_100L, 4)}`);
  }

  // ==================== WAVE F 100K FEASIBILITY CLIFF & 24 PARETO WITNESSES ====================
  const wf = s4.wave_f_study_3_4a;
  const sw = s4.scaling_wall;
  const hey = s4.heyer_2025_nih_audit;

  const wfCard = el("div", { class: "card stack" });
  const cohortBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Wave F 100k Cohort (Human HbF)" })]);
  const cohortBtns = {};
  const chartCliff = el("div", { class: "chart-wrap" });
  const chartPareto = el("div", { class: "chart-wrap" });
  const cohortSummary = el("div", { class: "kpi-grid" });

  function drawWaveF34a() {
    Object.entries(cohortBtns).forEach(([k, b]) => b.classList.toggle("active", k === activeCohort));
    const c = wf.cohorts[activeCohort];
    const e1 = c.exploratory_envelopes.E1_relaxed;
    const e2 = c.exploratory_envelopes.E2_periviable_tight;
    const e3 = c.exploratory_envelopes.E3_ultra_tight;

    cohortSummary.innerHTML = "";
    cohortSummary.append(
      el("div", { class: "kpi kpi-cyan" }, [el("span", { class: "kpi-label", text: "Designs Evaluated" }), el("span", { class: "kpi-val", text: c.n_designs.toLocaleString() }), el("span", { class: "kpi-sub", text: `${c.cannulation_mode} · Q=${c.blood_flow_mL_min} mL/min` })]),
      el("div", { class: `kpi ${e1.periviable_cannula_le_0p90mm_n_feasible === 0 ? "kpi-danger" : "kpi-ok"}` }, [el("span", { class: "kpi-label", text: "≤0.90 mm Cliff (E1)" }), el("span", { class: "kpi-val", text: `${e1.periviable_cannula_le_0p90mm_n_feasible} / ${e1.periviable_cannula_le_0p90mm_n_total.toLocaleString()}` }), el("span", { class: "kpi-sub", text: e1.periviable_cannula_le_0p90mm_n_feasible === 0 ? "VA cliff: 0 feasible!" : "VAA rescues feasibility" })]),
      el("div", { class: "kpi kpi-accent" }, [el("span", { class: "kpi-label", text: "Pareto Non-Dominated" }), el("span", { class: "kpi-val", text: String(c.n_pareto_frontier) }), el("span", { class: "kpi-sub", text: `E2 feasible: ${e2.n_joint_feasible} · E3: ${e3.n_joint_feasible}` })]),
      el("div", { class: "kpi kpi-warn" }, [el("span", { class: "kpi-label", text: "Giersiepen Loop Sat." }), el("span", { class: "kpi-val", text: String(c.n_loop_saturated_giersiepen) }), el("span", { class: "kpi-sub", text: `Zhang sat: ${c.n_loop_saturated_zhang}` })]),
    );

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
    renderScatterChart(chartPareto, {
      title: "24 Verified Wave F Pareto Witnesses — Click Any Dot to Load into Live Lab!",
      xLabel: "Total Circuit ΔP (mmHg)",
      yLabel: "O₂ Transfer (mL/min)",
      hint: "Click any dot to load that exact witness geometry into the live sliders above.",
      points: witnesses.map((w) => ({
        x: w.total_delta_p_mmHg,
        y: w.o2_transfer_mL_per_min,
        label: `${w.witness_id} (${w.membrane_kind}, ID=${fmt(w.arterial_cannula_id_mm, 2)}mm, Prime=${fmt(w.circuit_priming_volume_mL, 1)}mL)`,
        color: w.cohort.endsWith("VAA") ? "var(--accent)" : "var(--rose)",
        highlight: w.cohort === activeCohort,
        data: w,
      })),
      legend: [
        { color: "var(--accent)", label: "VAA Witness (Dual Artery)" },
        { color: "var(--rose)", label: "VA Witness (Single Artery)" },
      ],
      onSelect(pt) {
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
        recompute();
        ctx.setStatus(`Loaded Wave F Pareto witness ${w.witness_id} into live AP Oxygenator lab.`);
      },
      height: 245,
    });
  }

  for (const ck of ["24wk_VA", "24wk_VAA", "28wk_VA", "28wk_VAA"]) {
    const b = el("button", { type: "button", class: "chip-btn", text: ck.replace("_", " · ") });
    b.addEventListener("click", () => { activeCohort = ck; drawWaveF34a(); });
    cohortBtns[ck] = b;
    cohortBar.append(b);
  }
  wfCard.append(
    el("div", { class: "card-header" }, [
      el("h3", { text: `Wave F Study 3.4A — ${wf.total_designs_evaluated.toLocaleString()} Float64 Designs & Periviable Feasibility Cliff` }),
      el("span", { class: "pill pill-neutral", text: "clinical_setpoints = false" }),
    ]),
    cohortBar,
    cohortSummary,
    el("div", { class: "grid-2" }, [chartCliff, chartPareto]),
  );

  // Scaling wall + Heyer 2025 NIH audit side-by-side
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
    sFlow.node, sArtId.node, sVenId.node, sArea.node, sThick.node, sDh.node, sSweep.node, sInPo2.node, sInPco2.node,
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

  const startPreset = s4.design_presets.find((p) => p.id === initialPreset) || s4.design_presets[0];
  applyPreset(startPreset);
  drawWaveF34a();

  return {
    applyPreset(id) {
      const found = s4.design_presets.find((p) => p.id === id);
      if (found) applyPreset(found);
    },
  };
}
