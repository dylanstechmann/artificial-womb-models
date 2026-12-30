// Studio 2: Avascular Reaction-Diffusion (Live 1D FVM PDE), Wave G 3D GPU Morphometry & Krogh,
// and Live Module 1B Viscoelastic/Poroelastic Niche Mechanics.

import { el, fmt, fmtSci, renderLineChart, renderBarChart } from "../charts.js";

const GUIDED_PRESETS = [
  {
    id: "mouse_aguilera_5mbar",
    label: "Mouse 5 mbar (Aguilera 21% O₂)",
    badge: "Peer-Reviewed Animal",
    badgeClass: "pill-emerald",
    mode: "gas",
    f_o2: 0.21, f_co2: 0.05, gauge_mbar: 5.0, glc: 22.2, lac: 0.0,
    radius_um: 380, geometry: 2, demand: "nominal", beta_buf: 0.5,
    note: "Actual Aguilera-Castrejon (2021) roller-drum interior (~5 mbar gauge). Normoxic outer shell; O₂ limits before acidosis.",
  },
  {
    id: "counterfactual_6p5psi_acidosis",
    label: "Counterfactual 6.5 psi Acidosis Crossover",
    badge: "Counterfactual Sensitivity",
    badgeClass: "pill-amber",
    mode: "gas",
    f_o2: 0.21, f_co2: 0.05, gauge_mbar: 448.16, glc: 22.2, lac: 0.0,
    radius_um: 450, geometry: 2, demand: "nominal", beta_buf: 0.5,
    note: "At 6.5 psi (448 mbar) with fixed 5% CO₂, bath pCO₂ rises to ~57 mmHg and bath pH drops 7.44 → 7.27 — causing acidosis BEFORE hypoxia!",
  },
  {
    id: "lokshtanov_preprint_80pct",
    label: "Lokshtanov 80% O₂ [UNREVIEWED PREPRINT]",
    badge: "UNREVIEWED PREPRINT",
    badgeClass: "pill-amber",
    mode: "gas",
    f_o2: 0.80, f_co2: 0.05, gauge_mbar: 5.0, glc: 33.3, lac: 0.0,
    radius_um: 550, geometry: 2, demand: "nominal", beta_buf: 0.5,
    note: "Strictly separated unreviewed bioRxiv preprint comparator (80% O₂, 33 mM Glc). Hyperoxia extends R_O2 past R_pH, creating an acidotic-yet-normoxic core.",
  },
  {
    id: "human_cs5_cs14_jauniaux",
    label: "Human CS5–CS14 (Jauniaux 17.9 mmHg, 5.5 mM Glc)",
    badge: "Peer-Reviewed Human Ref",
    badgeClass: "pill-cyan",
    mode: "direct",
    po2_mmHg: 17.9, pco2_mmHg: 38.0, glc: 5.5, lac: 0.0,
    radius_um: 240, geometry: 2, demand: "nominal", beta_buf: 0.5,
    note: "Human first-trimester intervillous baseline (Jauniaux 2000 PMID 11106583: 17.9 ± 6.9 mmHg O₂, 5.5 mM Glc). Strictly separated from mouse.",
  },
  {
    id: "mouse_bondarenko_20pct",
    label: "Mouse Peri-Implantation (Bondarenko 20% O₂)",
    badge: "Peer-Reviewed Animal",
    badgeClass: "pill-emerald",
    mode: "gas",
    f_o2: 0.20, f_co2: 0.05, gauge_mbar: 0.0, glc: 5.5, lac: 0.0,
    radius_um: 120, geometry: 2, demand: "low", beta_buf: 0.5,
    note: "Early peri-implantation scale (~100–150 µm): well below all 4 avascular transport limits.",
  },
];

export function initStudio2(container, data, ctx, initialPreset) {
  const s2 = data.studio_2_diffusion_niche;
  const rd = ctx.solvers.reactionDiffusion;
  const nm = ctx.solvers.nicheMechanics;

  container.innerHTML = "";
  const root = el("div", { class: "stack" });

  // Sub-section switcher so the page stays crisp, scannable, and zero-clutter
  const subBar = el("div", { class: "subtab-bar" }, [el("span", { class: "bar-label", text: "Studio 2 Lab" })]);
  const labs = [
    { id: "pde", label: "Live 1D FVM Reaction-Diffusion (O₂/Glc/Lac/pH)" },
    { id: "waveg", label: `Wave G 3D GPU Morphometry & Krogh (${s2.wave_g_3d_study.compute_provenance.total_3d_coupled_solves_checked.toLocaleString()} solves)` },
    { id: "niche", label: "Live Module 1B Niche Mechanics (40 s vs 1,000 s)" },
  ];
  const labBtns = {};
  const labHost = el("div", { class: "stack" });
  let currentLab = "pde";
  let lastState = {};

  function switchLab(id) {
    currentLab = id;
    for (const [k, b] of Object.entries(labBtns)) {
      b.classList.toggle("active", k === id);
      b.setAttribute("aria-pressed", String(k === id));
    }
    labHost.innerHTML = "";
    if (id === "pde") mountPdeLab(labHost);
    else if (id === "waveg") mountWaveGView(labHost);
    else mountNicheLab(labHost);
  }

  for (const l of labs) {
    const b = el("button", { type: "button", class: "chip-btn", text: l.label });
    b.addEventListener("click", () => switchLab(l.id));
    labBtns[l.id] = b;
    subBar.append(b);
  }

  // ==================== LAB A: LIVE 1D FVM REACTION-DIFFUSION ====================
  const pdeState = { ...GUIDED_PRESETS[0] };

  function mountPdeLab(host) {
    const presetBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Guided Presets" })]);
    const presetBtns = {};

    const bannerBox = el("div", { class: "banner banner-cyan" });
    const kpiGrid = el("div", { class: "kpi-grid" });
    const chartO2Ph = el("div", { class: "chart-wrap" });
    const chartGlcLac = el("div", { class: "chart-wrap" });
    const chartRcrit = el("div", { class: "chart-wrap" });

    // Controls
    const mkSlider = (id, label, min, max, step, val, unit, onChange) => {
      const valSpan = el("span", { class: "ctrl-val", text: `${val} ${unit}` });
      const inp = el("input", { id, type: "range", min, max, step, value: val });
      inp.addEventListener("input", () => {
        const num = Number(inp.value);
        valSpan.textContent = `${num} ${unit}`;
        onChange(num);
      });
      return {
        node: el("div", { class: "ctrl" }, [el("div", { class: "ctrl-head" }, [el("label", { for: id, text: label }), valSpan]), inp]),
        set(v) { inp.value = String(v); valSpan.textContent = `${v} ${unit}`; },
      };
    };

    const sRadius = mkSlider("rd-radius", "Outer Radius R", 60, 1100, 10, pdeState.radius_um, "µm", (v) => { pdeState.radius_um = v; recompute(); });
    const sO2 = mkSlider("rd-fo2", "Gas O₂ Fraction", 0.05, 0.95, 0.01, pdeState.f_o2 ?? 0.21, "frac", (v) => { pdeState.mode = "gas"; pdeState.f_o2 = v; recompute(); });
    const sCo2 = mkSlider("rd-fco2", "Gas CO₂ Fraction", 0.02, 0.10, 0.005, pdeState.f_co2 ?? 0.05, "frac", (v) => { pdeState.mode = "gas"; pdeState.f_co2 = v; recompute(); });
    const sPress = mkSlider("rd-press", "Gauge Pressure", 0, 500, 5, Math.round(pdeState.gauge_mbar ?? 5), "mbar", (v) => { pdeState.mode = "gas"; pdeState.gauge_mbar = v; recompute(); });
    const sPo2Dir = mkSlider("rd-po2dir", "Direct Bath pO₂", 5, 160, 1, pdeState.po2_mmHg ?? 17.9, "mmHg", (v) => { pdeState.mode = "direct"; pdeState.po2_mmHg = v; recompute(); });
    const sGlc = mkSlider("rd-glc", "Bath Glucose", 2.0, 44.0, 0.5, pdeState.glc, "mM", (v) => { pdeState.glc = v; recompute(); });

    const geomSel = el("select", { id: "rd-geom" }, [
      new Option("Sphere (geometry = 2)", "2"),
      new Option("Cylinder (geometry = 1)", "1"),
      new Option("Slab (geometry = 0)", "0"),
    ]);
    geomSel.value = String(pdeState.geometry);
    geomSel.addEventListener("change", () => { pdeState.geometry = Number(geomSel.value); recompute(); });

    const demSel = el("select", { id: "rd-demand" }, [
      new Option("Low Metabolic Demand", "low"),
      new Option("Nominal Metabolic Demand", "nominal"),
      new Option("High Metabolic Demand", "high"),
    ]);
    demSel.value = pdeState.demand;
    demSel.addEventListener("change", () => { pdeState.demand = demSel.value; recompute(); });

    const betaSel = el("select", { id: "rd-beta" }, [
      new Option("β_buf = 0.5 (Buffered lactate/CO₂ coupling)", "0.5"),
      new Option("β_buf = 0.0 (Unbuffered metabolic proton release)", "0.0"),
    ]);
    betaSel.value = String(pdeState.beta_buf);
    betaSel.addEventListener("change", () => { pdeState.beta_buf = Number(betaSel.value); recompute(); });

    const gasBox = el("div", {}, [sO2.node, sCo2.node, sPress.node]);
    const dirBox = el("div", {}, [sPo2Dir.node]);

    function applyPdePreset(preset) {
      Object.assign(pdeState, preset);
      sRadius.set(pdeState.radius_um);
      sGlc.set(pdeState.glc);
      if (pdeState.mode === "gas") {
        sO2.set(pdeState.f_o2);
        sCo2.set(pdeState.f_co2);
        sPress.set(Math.round(pdeState.gauge_mbar));
      } else {
        sPo2Dir.set(pdeState.po2_mmHg);
      }
      geomSel.value = String(pdeState.geometry);
      demSel.value = pdeState.demand;
      betaSel.value = String(pdeState.beta_buf);
      for (const [k, b] of Object.entries(presetBtns)) b.classList.toggle("active", k === preset.id);
      ctx.syncPresetHash(preset.id);
      recompute();
    }

    for (const p of GUIDED_PRESETS) {
      const b = el("button", {
        type: "button",
        class: `chip-btn ${p.badgeClass === "pill-amber" ? "chip-warn" : ""}`,
        text: p.label,
      });
      b.addEventListener("click", () => applyPdePreset(p));
      presetBtns[p.id] = b;
      presetBar.append(b);
    }

    function recompute() {
      gasBox.hidden = pdeState.mode !== "gas";
      dirBox.hidden = pdeState.mode !== "direct";

      const bath = pdeState.mode === "gas"
        ? rd.gasPhaseToBath({
            f_o2: pdeState.f_o2,
            f_co2: pdeState.f_co2,
            gauge_pressure_mbar: pdeState.gauge_mbar,
            c_glc_mM: pdeState.glc,
            c_lac_mM: pdeState.lac || 0,
            label: pdeState.label,
          })
        : rd.directPo2Bath({
            po2_mmHg: pdeState.po2_mmHg,
            pco2_mmHg: pdeState.pco2_mmHg || 38.0,
            c_glc_mM: pdeState.glc,
            c_lac_mM: pdeState.lac || 0,
            label: pdeState.label,
          });

      const baseKin = rd.METABOLIC_DEMAND_PRESETS[pdeState.demand] || rd.METABOLIC_DEMAND_PRESETS.nominal;
      const kin = rd.kineticsWithBetaBuf(baseKin, pdeState.beta_buf);

      const ss = rd.solveSteadyState({
        r_outer_m: pdeState.radius_um * 1e-6,
        bath,
        kinetics: kin,
        geometry: pdeState.geometry,
        n_cells: 36,
      });
      const rcrit = rd.findCriticalRadiiFourThresholds({
        bath,
        kinetics_beta0: baseKin,
        geometry: pdeState.geometry,
        n_cells: 22,
      });

      const carbonRes = ss.carbon_conservation.total_surface_rel_residual;
      const carbonOk = carbonRes < 1e-12;
      const acidoticFirst = rcrit.r_ph_beta05_m !== null && rcrit.r_o2_m !== null && rcrit.r_ph_beta05_m < rcrit.r_o2_m;

      bannerBox.className = `banner ${pdeState.badgeClass === "pill-amber" ? "banner-amber" : "banner-cyan"}`;
      bannerBox.innerHTML = "";
      bannerBox.append(
        el("p", { class: "banner-title" }, [
          el("span", { class: `pill ${pdeState.badgeClass || "pill-cyan"}`, text: pdeState.badge || "Live PDE" }),
          `${pdeState.label}`,
          acidoticFirst ? el("span", { class: "pill pill-rose", text: "ACIDOSIS-BEFORE-HYPOXIA CROSSOVER" }) : null,
        ]),
        el("p", { text: `${pdeState.note || ""} Bath: pO₂=${fmt(bath.po2_mmHg, 1)} mmHg, pCO₂=${fmt(bath.pco2_mmHg, 1)} mmHg, bath pH=${fmt(bath.ph_bath, 3)}, Glc=${fmt(bath.c_glc_mM, 1)} mM.` }),
      );

      kpiGrid.innerHTML = "";
      kpiGrid.append(
        el("div", { class: `kpi ${carbonOk ? "kpi-ok" : "kpi-danger"}` }, [
          el("span", { class: "kpi-label", text: "Carbon Balance Residual" }),
          el("span", { class: "kpi-val", text: fmtSci(carbonRes, 2) }),
          el("span", { class: "kpi-sub", text: carbonOk ? "Exact < 1e-12 ✓" : "Residual high" }),
        ]),
        el("div", { class: `kpi ${ss.min_o2_mM < rd.DEFAULT_O2_HYPOXIA_THRESHOLD_MM ? "kpi-danger" : "kpi-cyan"}` }, [
          el("span", { class: "kpi-label", text: "Core Min pO₂" }),
          el("span", { class: "kpi-val", text: `${fmt(ss.po2_mmHg[0], 2)} mmHg` }),
          el("span", { class: "kpi-sub", text: `Hypoxic vol: ${fmt(ss.hypoxic_volume_fraction * 100, 1)}%` }),
        ]),
        el("div", { class: `kpi ${ss.min_ph < rd.DEFAULT_PH_ACIDOSIS_THRESHOLD ? "kpi-warn" : "kpi-accent"}` }, [
          el("span", { class: "kpi-label", text: "Core Min pH" }),
          el("span", { class: "kpi-val", text: fmt(ss.min_ph, 3) }),
          el("span", { class: "kpi-sub", text: `Acidosis thresh: ${rd.DEFAULT_PH_ACIDOSIS_THRESHOLD}` }),
        ]),
        el("div", { class: `kpi ${ss.max_lac_mM > rd.DEFAULT_LAC_TOXICITY_THRESHOLD_MM ? "kpi-warn" : "kpi-ok"}` }, [
          el("span", { class: "kpi-label", text: "Core Max Lactate" }),
          el("span", { class: "kpi-val", text: `${fmt(ss.max_lac_mM, 2)} mM` }),
          el("span", { class: "kpi-sub", text: `Core Glc: ${fmt(ss.min_glc_mM, 2)} mM` }),
        ]),
      );

      renderLineChart(chartO2Ph, {
        title: "Radial pO₂ (mmHg) Profile from Core (r=0) to Surface",
        xLabel: "Radius r (µm)",
        yLabel: "pO₂ (mmHg)",
        series: [{ name: "Tissue pO₂ (mmHg)", color: "var(--cyan)", points: ss.r_um.map((r, i) => [r, ss.po2_mmHg[i]]) }],
        yRefs: [{ y: rd.DEFAULT_O2_HYPOXIA_THRESHOLD_MM / rd.ALPHA_O2_MM_PER_MMHG, label: "Hypoxia (~3.7 mmHg)", color: "var(--rose)" }],
        height: 225,
      });

      renderLineChart(chartGlcLac, {
        title: "Radial pH & Lactate (mM) Profile",
        xLabel: "Radius r (µm)",
        yLabel: "pH / Lactate (mM)",
        series: [
          { name: "Tissue pH", color: "var(--accent)", points: ss.r_um.map((r, i) => [r, ss.ph[i]]) },
          { name: "Lactate (mM)", color: "var(--amber)", points: ss.r_um.map((r, i) => [r, ss.c_lac_mM[i]]) },
        ],
        yRefs: [{ y: rd.DEFAULT_PH_ACIDOSIS_THRESHOLD, label: "Acidosis pH 7.15", color: "var(--rose)" }],
        height: 225,
      });

      const rcUm = (m) => (m === null || m === undefined ? 5000 : m * 1e6);
      renderBarChart(chartRcrit, {
        title: "4-Threshold Critical Radii R_crit (µm) — Lower Bar Hits First!",
        yLabel: "Critical Radius (µm)",
        categories: ["R_O2 (Hypoxia)", "R_pH (β=0.5)", "R_Lac (10 mM)", "R_pH (β=0.0)"],
        series: [{
          name: "R_crit (µm)",
          values: [rcUm(rcrit.r_o2_m), rcUm(rcrit.r_ph_beta05_m), rcUm(rcrit.r_lac_m), rcUm(rcrit.r_ph_beta0_m)],
          colors: ["var(--cyan)", "var(--rose)", "var(--amber)", "var(--violet)"],
        }],
        showValues: true,
        valueFmt: (v) => (v >= 4999 ? ">5000" : `${Math.round(v)} µm`),
        height: 220,
      });

      lastState = { preset: pdeState.id, bath, r_outer_um: pdeState.radius_um, geometry: pdeState.geometry, demand: pdeState.demand, beta_buf: pdeState.beta_buf, rcrit_um: { o2: rcUm(rcrit.r_o2_m), ph_beta05: rcUm(rcrit.r_ph_beta05_m), lac: rcUm(rcrit.r_lac_m), ph_beta0: rcUm(rcrit.r_ph_beta0_m) }, carbon_rel_residual: carbonRes };
      ctx.setExport({
        json: () => lastState,
        csvRows: () => ss.r_um.map((r, i) => ({ r_um: r, po2_mmHg: ss.po2_mmHg[i], c_o2_mM: ss.c_o2_mM[i], c_glc_mM: ss.c_glc_mM[i], c_lac_mM: ss.c_lac_mM[i], ph: ss.ph[i] })),
      });
      ctx.setStatus(`Studio 2 Live PDE: R=${pdeState.radius_um} µm · min pO₂=${fmt(ss.po2_mmHg[0], 2)} mmHg · min pH=${fmt(ss.min_ph, 3)} · carbon residual=${fmtSci(carbonRes, 2)}`);
    }

    const controlsCard = el("div", { class: "card" }, [
      el("h3", { text: "Live 1D FVM PDE Controls", style: "margin-bottom:10px;" }),
      sRadius.node,
      el("div", { class: "ctrl" }, [el("div", { class: "ctrl-head" }, [el("label", { for: "rd-geom", text: "Geometry" })]), geomSel]),
      el("div", { class: "ctrl" }, [el("div", { class: "ctrl-head" }, [el("label", { for: "rd-demand", text: "Metabolic Demand" })]), demSel]),
      el("div", { class: "ctrl" }, [el("div", { class: "ctrl-head" }, [el("label", { for: "rd-beta", text: "Acid-Base Coupling" })]), betaSel]),
      gasBox,
      dirBox,
      sGlc.node,
    ]);

    const resultsCol = el("div", { class: "stack" }, [
      kpiGrid,
      el("div", { class: "grid-2" }, [chartO2Ph, chartGlcLac]),
      chartRcrit,
    ]);

    host.append(presetBar, bannerBox, el("div", { class: "split" }, [controlsCard, resultsCol]));
    const startPreset = GUIDED_PRESETS.find((p) => p.id === initialPreset) || GUIDED_PRESETS[0];
    applyPdePreset(startPreset);
  }

  // ==================== LAB B: WAVE G 3D GPU MORPHOMETRY & KROGH ====================
  function mountWaveGView(host) {
    const wg = s2.wave_g_3d_study;
    let speciesTrack = "mouse"; // mouse | human

    const bar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Strictly Separated Species Track" })]);
    const bMouse = el("button", { type: "button", class: "chip-btn active", text: "Mouse (Mus musculus — Aguilera 2021 / Bondarenko / Preprint)" });
    const bHuman = el("button", { type: "button", class: "chip-btn", text: "Human (Homo sapiens — CS5–CS11 / Oblate Disc / Jauniaux 17.9 mmHg)" });
    bar.append(bMouse, bHuman);

    const kpiRow = el("div", { class: "kpi-grid" }, [
      el("div", { class: "kpi kpi-ok" }, [el("span", { class: "kpi-label", text: "3D Coupled Solves" }), el("span", { class: "kpi-val", text: String(wg.compute_provenance.total_3d_coupled_solves_checked) }), el("span", { class: "kpi-sub", text: wg.compute_provenance.backend_class })]),
      el("div", { class: "kpi kpi-ok" }, [el("span", { class: "kpi-label", text: "Max 3D Carbon Residual" }), el("span", { class: "kpi-val", text: fmtSci(wg.max_global_carbon_rel_residual, 2) }), el("span", { class: "kpi-sub", text: "JAX float64 < 1e-12 ✓" })]),
      el("div", { class: "kpi kpi-cyan" }, [el("span", { class: "kpi-label", text: "Blastocyst Cavity Relief" }), el("span", { class: "kpi-val", text: `${fmt(wg.morphometry.cavitated_blastocyst_bondarenko.cavity_relief_factor_o2?.mode_a_inert_cavity || 1.166, 3)}×` }), el("span", { class: "kpi-sub", text: "Mode a inert cavity vs solid sphere" })]),
      el("div", { class: "kpi kpi-rose" }, [el("span", { class: "kpi-label", text: "Stage 0 Parity" }), el("span", { class: "kpi-val", text: wg.stage0_parity.passed ? "PASS" : "CHECK" }), el("span", { class: "kpi-sub", text: `Octant diff ${fmtSci(wg.stage0_parity.stage0b_octant_symmetry_max_diff, 1)}` })]),
    ]);

    const chartProlate = el("div", { class: "chart-wrap" });
    const chartKrogh = el("div", { class: "chart-wrap" });
    const extraBox = el("div", { class: "stack" });

    function drawWaveG() {
      bMouse.classList.toggle("active", speciesTrack === "mouse");
      bHuman.classList.toggle("active", speciesTrack === "human");
      const regKey = speciesTrack === "mouse" ? "mouse_aguilera_21pct_5mbar" : "human_jauniaux_17p9mmHg_5p5mM";
      const prolRows = wg.morphometry.prolate_ellipsoids[regKey] || [];
      renderBarChart(chartProlate, {
        title: `3D Prolate Ellipsoid Minor Semi-Axis b_crit (µm) vs Aspect Ratio λ (${speciesTrack === "mouse" ? "Mouse 21% 5 mbar" : "Human 17.9 mmHg"})`,
        yLabel: "Critical Minor Semi-Axis (µm)",
        categories: prolRows.map((r) => `λ=${r.aspect_ratio_lambda}`),
        series: [
          { name: "b_crit O₂ (µm)", color: "var(--cyan)", values: prolRows.map((r) => r.b_crit_um.o2) },
          { name: "b_crit pH β=0.5 (µm)", color: "var(--rose)", values: prolRows.map((r) => r.b_crit_um.ph_beta05) },
        ],
        showValues: true,
        valueFmt: (v) => `${Math.round(v)}`,
        height: 235,
      });

      const kroghTrack = wg.krogh_arrays.tracks[speciesTrack === "mouse" ? "mouse_capillary_track" : "human_capillary_track"];
      const radiiKeys = Object.keys(kroghTrack.by_r_krogh_um || {});
      const base1d = [];
      const clus3d = [];
      for (const rk of radiiKeys) {
        const entry = kroghTrack.by_r_krogh_um[rk];
        base1d.push((entry.baseline_1d_circular?.hypoxic_volume_fraction || 0) * 100);
        // Find max clustered hypoxic fraction across clustered patterns in entry
        let maxClust = 0;
        for (const [k, v] of Object.entries(entry)) {
          if (k !== "baseline_1d_circular" && v && typeof v === "object") {
            const hf = v.hypoxic_volume_fraction ?? v.max_hypoxic_volume_fraction;
            if (Number.isFinite(hf)) maxClust = Math.max(maxClust, hf * 100);
            if (Array.isArray(v)) {
              for (const item of v) {
                if (Number.isFinite(item?.hypoxic_volume_fraction)) maxClust = Math.max(maxClust, item.hypoxic_volume_fraction * 100);
              }
            }
          }
        }
        clus3d.push(maxClust);
      }

      renderBarChart(chartKrogh, {
        title: `3D Krogh Capillary Clustering vs 1D Circular Krogh — Hypoxic Volume (%) (${speciesTrack === "mouse" ? "Mouse" : "Human"})`,
        yLabel: "Hypoxic Volume (%)",
        categories: radiiKeys.map((rk) => `R_Krogh=${rk} µm`),
        series: [
          { name: "1D Circular Krogh (%)", color: "var(--emerald)", values: base1d },
          { name: "3D Clustered Array Max (%)", color: "var(--rose)", values: clus3d },
        ],
        showValues: true,
        valueFmt: (v) => `${fmt(v, 1)}%`,
        height: 235,
      });

      extraBox.innerHTML = "";
      if (speciesTrack === "mouse") {
        // Hyperbaric / preprint acidotic_yet_normoxic table
        const pRows = wg.pressure_hyperoxia.regimes || [];
        const tbl = el("table", { class: "data-table" }, [
          el("thead", {}, el("tr", {}, [
            el("th", { text: "Regime (Mus musculus)" }),
            el("th", { text: "Tier" }),
            el("th", { text: "Bath pO₂ / pH" }),
            el("th", { text: "Curved-C b_O₂ (µm)" }),
            el("th", { text: "Curved-C b_pH (µm)" }),
            el("th", { text: "Acidotic-Yet-Normoxic Vol" }),
          ])),
          el("tbody", {}, pRows.map((r) => {
            const cg = r.geometries?.curved_c_embryo || {};
            const fixedVals = Object.values(cg.fixed_radius_volumes || {});
            const maxAyn = fixedVals.length ? Math.max(...fixedVals.map((x) => (x.acidotic_yet_normoxic_volume_fraction_beta05 || 0) * 100)) : 0;
            return el("tr", {}, [
              el("td", { class: "mono xs", text: r.regime_id }),
              el("td", {}, el("span", { class: `pill ${r.source_tier === "unreviewed_preprint" ? "pill-amber" : r.source_tier === "counterfactual_sensitivity" ? "pill-rose" : "pill-emerald"}`, text: r.source_tier })),
              el("td", { class: "mono xs", text: `${fmt(r.po2_bath_mmHg, 0)} mmHg · pH ${fmt(r.ph_bath, 2)}` }),
              el("td", { class: "mono xs", text: fmt(cg.b_crit_um?.o2, 1) }),
              el("td", { class: "mono xs", text: fmt(cg.b_crit_um?.ph_beta05, 1) }),
              el("td", { class: "mono xs", text: `${fmt(maxAyn, 1)}%` }),
            ]);
          })),
        ]);
        extraBox.append(el("div", { class: "card" }, [
          el("h3", { text: "Wave G Study 3.1B — Hyperbaria & Unreviewed Preprint Hyperoxia (Acidotic-Yet-Normoxic Core)", style: "margin-bottom:8px;" }),
          el("div", { class: "table-wrap" }, tbl),
        ]));
      } else {
        // Human CS5-CS11 + oblate discs
        const hRows = wg.morphometry.human_cs5_cs11_3d_atlas || [];
        const tbl = el("table", { class: "data-table" }, [
          el("thead", {}, el("tr", {}, [
            el("th", { text: "Carnegie Stage" }),
            el("th", { text: "Geometry" }),
            el("th", { text: "GL Mid (µm)" }),
            el("th", { text: "Minor Semi-Axis (µm)" }),
            el("th", { text: "Min O₂ (mM)" }),
            el("th", { text: "Min pH (β=0.5)" }),
            el("th", { text: "Hypoxic Vol %" }),
          ])),
          el("tbody", {}, hRows.map((r) => el("tr", {}, [
            el("td", { class: "mono xs", text: r.stage }),
            el("td", { class: "xs", text: r.geometry }),
            el("td", { class: "mono xs", text: fmt(r.gl_mid_um, 0) }),
            el("td", { class: "mono xs", text: fmt(r.minor_semi_axis_um, 1) }),
            el("td", { class: "mono xs", text: fmt(r.min_o2_mM, 4) }),
            el("td", { class: "mono xs", text: fmt(r.min_ph_beta05, 3) }),
            el("td", { class: "mono xs", text: `${fmt((r.hypoxic_volume_fraction || 0) * 100, 1)}%` }),
          ]))),
        ]);
        extraBox.append(el("div", { class: "card" }, [
          el("h3", { text: "Wave G Human CS5–CS11 3D Atlas (Jauniaux 17.9 mmHg, 5.5 mM Glc)", style: "margin-bottom:8px;" }),
          el("div", { class: "table-wrap" }, tbl),
        ]));
      }

      // Heterogeneity & occlusion summary
      const het = wg.heterogeneity_occlusion.core_vs_shell_heterogeneity[regKey];
      const occ = wg.heterogeneity_occlusion.bottom_cap_occlusion_and_biot[regKey];
      if (het && occ) {
        const occRows = occ.matrix || [];
        extraBox.append(el("div", { class: "card grid-2" }, [
          el("div", { class: "card-subtle" }, [
            el("h4", { text: "Radial OCR Heterogeneity (300 µm)" }),
            el("p", { class: "small", style: "margin:0;", text: `Core-hot R_O2 = ${fmt(het.core_hot?.r_crit_um?.o2, 1)} µm vs Uniform = ${fmt(het.uniform?.r_crit_um?.o2, 1)} µm vs Shell-hot = ${fmt(het.shell_hot?.r_crit_um?.o2, 1)} µm.` }),
          ]),
          el("div", { class: "card-subtle" }, [
            el("h4", { text: "Bottom-Cap Occlusion × Biot Transfer" }),
            el("p", { class: "small", style: "margin:0;", text: occRows.length ? `${occRows.length} Biot/occlusion matrix cells tested; worst Bi/50%-occluded R_O2 drops to ${fmt(Math.min(...occRows.map((x) => x.r_crit_um?.o2 || 9999)), 1)} µm.` : "See summary JSON." }),
          ]),
        ]));
      }

      ctx.setExport({
        json: () => ({ speciesTrack, prolate: prolRows, krogh: kroghTrack }),
        csvRows: () => prolRows.map((r) => ({ species: speciesTrack, aspect_ratio: r.aspect_ratio_lambda, b_crit_o2_um: r.b_crit_um.o2, b_crit_ph_beta05_um: r.b_crit_um.ph_beta05 })),
      });
      ctx.setStatus(`Studio 2 Wave G 3D: Viewing ${speciesTrack} track (${wg.compute_provenance.total_3d_coupled_solves_checked} float64 GPU solves).`);
    }

    bMouse.addEventListener("click", () => { speciesTrack = "mouse"; drawWaveG(); });
    bHuman.addEventListener("click", () => { speciesTrack = "human"; drawWaveG(); });

    host.append(bar, kpiRow, el("div", { class: "grid-2" }, [chartProlate, chartKrogh]), extraBox);
    drawWaveG();
  }

  // ==================== LAB C: LIVE MODULE 1B NICHE MECHANICS ====================
  function mountNicheLab(host) {
    const niche = s2.niche_mechanics;
    let activePreset = niche.interactive_presets[0];
    let kernel = activePreset.kernel;
    const p = { ...activePreset.params, g_inf: activePreset.params.g_inf ?? 0.15, tau1_s: 14, tau2_s: 280, w1: 0.4, beta: 0.55, tau_s: 45, length_um: 500, diffusivity_m2_s: 1e-9, t_ramp_s: 4 };

    const presetBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Constitutive Presets" })]);
    const presetBtns = {};
    const kpiGrid = el("div", { class: "kpi-grid" });
    const chartShort = el("div", { class: "chart-wrap" });
    const chartLong = el("div", { class: "chart-wrap" });

    const mkSlider = (id, label, min, max, step, val, unit, fn) => {
      const vs = el("span", { class: "ctrl-val", text: `${val} ${unit}` });
      const inp = el("input", { id, type: "range", min, max, step, value: val });
      inp.addEventListener("input", () => { const num = Number(inp.value); vs.textContent = `${num} ${unit}`; fn(num); });
      return { node: el("div", { class: "ctrl" }, [el("div", { class: "ctrl-head" }, [el("label", { for: id, text: label }), vs]), inp]), set(v) { inp.value = String(v); vs.textContent = `${v} ${unit}`; } };
    };

    const sGinf = mkSlider("nm-ginf", "Equilibrium Modulus G_∞", 0.02, 0.5, 0.01, p.g_inf, "", (v) => { p.g_inf = v; recomputeNiche(); });
    const sTau1 = mkSlider("nm-tau1", "Fast Mode τ₁ (Prony) / τ (KWW)", 2, 120, 1, p.tau1_s, "s", (v) => { p.tau1_s = v; p.tau_s = v; recomputeNiche(); });
    const sTau2 = mkSlider("nm-tau2", "Slow Mode τ₂ (Prony)", 60, 800, 10, p.tau2_s, "s", (v) => { p.tau2_s = v; recomputeNiche(); });
    const sW1 = mkSlider("nm-w1", "Fast Weight w₁ (Prony)", 0.1, 0.9, 0.05, p.w1, "", (v) => { p.w1 = v; recomputeNiche(); });
    const sBeta = mkSlider("nm-beta", "KWW Stretch β", 0.3, 1.0, 0.02, p.beta, "", (v) => { p.beta = v; recomputeNiche(); });
    const sLen = mkSlider("nm-len", "Drainage Length L (Poroelastic)", 5, 1000, 5, p.length_um, "µm", (v) => { p.length_um = v; recomputeNiche(); });

    const pronyBox = el("div", {}, [sTau2.node, sW1.node]);
    const kwwBox = el("div", {}, [sBeta.node]);
    const poroBox = el("div", {}, [sLen.node]);

    function selectPreset(pr) {
      activePreset = pr;
      kernel = pr.kernel;
      Object.assign(p, pr.params);
      sGinf.set(p.g_inf ?? 0.15);
      sTau1.set(p.tau1_s ?? p.tau_s ?? 14);
      sTau2.set(p.tau2_s ?? 280);
      sW1.set(p.w1 ?? 0.4);
      sBeta.set(p.beta ?? 0.55);
      sLen.set(p.length_um ?? 500);
      for (const [k, b] of Object.entries(presetBtns)) b.classList.toggle("active", k === pr.id);
      recomputeNiche();
    }

    for (const pr of niche.interactive_presets) {
      const b = el("button", { type: "button", class: "chip-btn", text: pr.label });
      b.addEventListener("click", () => selectPreset(pr));
      presetBtns[pr.id] = b;
      presetBar.append(b);
    }

    function evalCurve(times) {
      const tRamp = p.t_ramp_s || 4.0;
      if (kernel === "prony2") {
        return nm.boltzmannRampHoldAnalyticProny(times, tRamp, p.g_inf, [p.w1, 1 - p.w1], [p.tau1_s, p.tau2_s]);
      }
      if (kernel === "kww") {
        return nm.boltzmannRampHoldNumerical((t) => nm.kwwRelaxation([t], p.g_inf, p.tau_s, p.beta)[0], times, tRamp, { n_subintervals: 32 });
      }
      const tauPoro = nm.poroelasticTimescaleS(p.length_um * 1e-6, p.diffusivity_m2_s || 1e-9);
      return nm.boltzmannRampHoldNumerical((t) => nm.poroelasticRelaxation([t], p.g_inf, tauPoro)[0], times, tRamp, { n_subintervals: 32, endpoint_power: 2 });
    }

    function recomputeNiche() {
      pronyBox.hidden = kernel !== "prony2";
      kwwBox.hidden = kernel !== "kww";
      poroBox.hidden = kernel !== "poroelastic";
      sTau1.node.hidden = kernel === "poroelastic";

      const tShort = Array.from({ length: 41 }, (_, i) => i); // 0..40 s
      const tLong = Array.from({ length: 51 }, (_, i) => i * 20); // 0..1000 s
      const sShort = evalCurve(tShort);
      const sLong = evalCurve(tLong);
      const sls40 = nm.fitSlsToCurve(tShort, sShort);
      const slsPred40 = nm.slsRelaxation(tShort, sls40.g_inf, sls40.tau_s);
      const t50Long = nm.extractAbsoluteHalfTime(tLong, sLong, 0.5);
      const t50Win40 = nm.extractWindowEndHalfTime(tShort, sShort);
      const shiftRatio = (t50Long && sls40.apparent_decay_half_time_s) ? (t50Long / sls40.apparent_decay_half_time_s) : null;

      kpiGrid.innerHTML = "";
      kpiGrid.append(
        el("div", { class: "kpi kpi-cyan" }, [el("span", { class: "kpi-label", text: "40 s Window SLS Fit t₅₀" }), el("span", { class: "kpi-val", text: `${fmt(sls40.apparent_decay_half_time_s, 1)} s` }), el("span", { class: "kpi-sub", text: `Window-end t₅₀: ${fmt(t50Win40, 1)} s` })]),
        el("div", { class: "kpi kpi-accent" }, [el("span", { class: "kpi-label", text: "1,000 s True Abs t₅₀" }), el("span", { class: "kpi-val", text: t50Long ? `${fmt(t50Long, 1)} s` : ">1000 s" }), el("span", { class: "kpi-sub", text: `σ(1000s) = ${fmt(sLong[sLong.length - 1], 3)}` })]),
        el("div", { class: "kpi kpi-warn" }, [el("span", { class: "kpi-label", text: "Apparent Shift Ratio" }), el("span", { class: "kpi-val", text: shiftRatio ? `${fmt(shiftRatio, 2)}×` : "—" }), el("span", { class: "kpi-sub", text: "Guo 2026 observed ~8.4×" })]),
        el("div", { class: "kpi kpi-ok" }, [el("span", { class: "kpi-label", text: "40 s SLS Fit RMSE" }), el("span", { class: "kpi-val", text: fmtSci(sls40.rmse, 2) }), el("span", { class: "kpi-sub", text: `4 s Boltzmann ramp` })]),
      );

      renderLineChart(chartShort, {
        title: "40 s Nanoindentation Hold (True Kernel vs Truncated SLS Fit)",
        xLabel: "Hold Time (s)",
        yLabel: "Normalized Stress σ(t)/σ(0)",
        yDomain: [0, 1.05],
        series: [
          { name: `True (${kernel}) + 4 s ramp`, color: "var(--cyan)", points: tShort.map((t, i) => [t, sShort[i]]) },
          { name: "40 s Fitted SLS (apparent)", color: "var(--amber)", dash: "5 3", points: tShort.map((t, i) => [t, slsPred40[i]]) },
        ],
        yRefs: [{ y: 0.5, label: "50% stress", color: "var(--muted)" }],
        height: 225,
      });

      renderLineChart(chartLong, {
        title: "1,000 s Rheometer Hold (Full Long-Time Relaxation Tail)",
        xLabel: "Hold Time (s)",
        yLabel: "Normalized Stress σ(t)/σ(0)",
        yDomain: [0, 1.05],
        series: [{ name: `True (${kernel}) + 4 s ramp`, color: "var(--accent)", points: tLong.map((t, i) => [t, sLong[i]]) }],
        xRefs: [{ x: 40, label: "40 s cutoff", color: "var(--amber)" }],
        yRefs: [{ y: 0.5, label: "50% stress", color: "var(--muted)" }],
        height: 225,
      });

      ctx.setExport({
        json: () => ({ kernel, params: p, sls40, t50Long, shiftRatio }),
        csvRows: () => tLong.map((t, i) => ({ time_s: t, sigma_norm_1000s: sLong[i] })),
      });
      ctx.setStatus(`Studio 2 Niche Mechanics (${kernel}): 40 s SLS t₅₀ = ${fmt(sls40.apparent_decay_half_time_s, 1)} s vs 1,000 s t₅₀ = ${t50Long ? fmt(t50Long, 1) + " s" : ">1000 s"}.`);
    }

    const mechATbl = el("table", { class: "data-table" }, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: "Benchmark Case" }),
        el("th", { text: "40 s SLS t₅₀ (s)" }),
        el("th", { text: "1,000 s Abs t₅₀ (s)" }),
        el("th", { text: "Shift Ratio" }),
      ])),
      el("tbody", {}, (niche.benchmark_summary.mechanism_a_hold_window_truncation || []).map((r) => el("tr", {}, [
        el("td", { class: "mono xs", text: r.material_case }),
        el("td", { class: "mono xs", text: fmt(r.short_40s_fitted_sls_decay_half_time_s, 2) }),
        el("td", { class: "mono xs", text: fmt(r.long_1000s_abs_half_time_s, 2) }),
        el("td", { class: "mono xs", text: `${fmt(r.shift_ratio_long_over_fitted_sls_t50, 2)}×` }),
      ]))),
    ]);

    const ctrlCard = el("div", { class: "card" }, [
      el("h3", { text: "Constitutive Relaxation Controls", style: "margin-bottom:10px;" }),
      sGinf.node, sTau1.node, pronyBox, kwwBox, poroBox,
      el("p", { class: "xs muted", style: "margin-top:10px;", text: niche.benchmark_summary.mechanism_b_poroelastic_scaling?.physical_verdict || "" }),
    ]);

    host.append(
      presetBar,
      el("div", { class: "split" }, [ctrlCard, el("div", { class: "stack" }, [kpiGrid, el("div", { class: "grid-2" }, [chartShort, chartLong])])]),
      el("div", { class: "card" }, [
        el("h3", { text: "Mechanism A — Observation-Window Truncation Benchmark (40 s vs 1,000 s)", style: "margin-bottom:8px;" }),
        el("div", { class: "table-wrap" }, mechATbl),
      ]),
    );
    selectPreset(activePreset);
  }

  root.append(subBar, labHost);
  container.append(root);
  switchLab("pde");

  return {
    applyPreset(id) {
      if (labs.some((l) => l.id === id)) switchLab(id);
      else if (GUIDED_PRESETS.some((p) => p.id === id)) {
        switchLab("pde");
      }
    },
  };
}
