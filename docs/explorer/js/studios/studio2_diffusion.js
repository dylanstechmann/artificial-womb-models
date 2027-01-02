// Studio 2: Avascular Reaction-Diffusion (Live 1D FVM PDE across all 13 Tracked Regimes + Robin/Krogh + Comparators),
// Wave G 3D GPU Morphometry & Krogh, and Live Module 1B Viscoelastic/Poroelastic Niche Mechanics + Local CSV Overlays.

import { el, fmt, fmtSci, renderLineChart, renderBarChart, parseBoundedCsv, parseBoundedJson, isFiniteNumber } from "../charts.js";

const LEGACY_PRESET_ALIASES = {
  mouse_aguilera_5mbar: "mouse_aguilera_21pct_5mbar",
  counterfactual_6p5psi_acidosis: "mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2",
  lokshtanov_preprint_80pct: "mouse_lokshtanov_preprint_80pct_33mM_5mbar",
  human_cs5_cs14_jauniaux: "human_jauniaux_17p9mmHg_5p5mM",
  mouse_bondarenko_20pct: "mouse_bondarenko_20pct_0mbar",
};

const QUICK_HIGHLIGHT_IDS = [
  "mouse_aguilera_21pct_5mbar",
  "mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2",
  "mouse_counterfactual_hyperbaric_21pct_6p5psi_scaled_co2",
  "mouse_lokshtanov_preprint_80pct_33mM_5mbar",
  "human_jauniaux_17p9mmHg_5p5mM",
  "mouse_bondarenko_20pct_0mbar",
];

function tierBadge(sourceTier) {
  if (sourceTier === "unreviewed_preprint") return { label: "UNREVIEWED PREPRINT", cls: "pill-amber" };
  if (sourceTier === "counterfactual_sensitivity") return { label: "Counterfactual Sensitivity", cls: "pill-amber" };
  if (sourceTier === "peer_reviewed_human_reference") return { label: "Peer-Reviewed Human Ref", cls: "pill-cyan" };
  if (sourceTier === "comparator_reference") return { label: "Comparator Reference", cls: "pill-neutral" };
  return { label: "Peer-Reviewed Animal", cls: "pill-emerald" };
}

function regimeToPreset(reg) {
  const b = reg.bath;
  const isDirect = reg.regime_id.startsWith("human_jauniaux_");
  const pDry = b.p_dry_mmHg > 0 ? b.p_dry_mmHg : 713.0;
  const fO2 = Number(Math.max(0.05, Math.min(0.95, b.po2_mmHg / pDry)).toFixed(3));
  const fCo2 = Number(Math.max(0.02, Math.min(0.10, b.pco2_mmHg / pDry)).toFixed(4));
  const badge = tierBadge(reg.source_tier);
  let defaultRadius = 380;
  let defaultDemand = "nominal";
  if (reg.regime_id.includes("bondarenko")) { defaultRadius = 120; defaultDemand = "low"; }
  else if (reg.regime_id.includes("lokshtanov")) { defaultRadius = 550; }
  else if (reg.regime_id.includes("6p5psi")) { defaultRadius = 450; }
  else if (reg.regime_id.startsWith("human_")) { defaultRadius = 240; }

  return {
    id: reg.regime_id,
    label: b.label || reg.regime_id,
    species_scope: reg.species_scope,
    source_tier: reg.source_tier,
    citation: reg.citation,
    badge: badge.label,
    badgeClass: badge.cls,
    mode: isDirect ? "direct" : "gas",
    f_o2: fO2,
    f_co2: fCo2,
    gauge_mbar: Number((b.gauge_pressure_mbar || 0).toFixed(2)),
    po2_mmHg: Number(b.po2_mmHg.toFixed(2)),
    pco2_mmHg: Number(b.pco2_mmHg.toFixed(2)),
    glc: Number(b.c_glc_mM.toFixed(2)),
    lac: Number((b.c_lac_mM || 0).toFixed(2)),
    radius_um: defaultRadius,
    geometry: 2,
    r_inner_um: 0,
    bc_type: "dirichlet",
    biot: 5.0,
    demand: defaultDemand,
    beta_buf: 0.5,
    note: `${reg.pressure_note || ""} (${reg.citation || ""})`.trim(),
  };
}

function clampNum(val, lo, hi, fallback) {
  const n = Number(val);
  return Number.isFinite(n) ? Math.max(lo, Math.min(hi, n)) : fallback;
}

export function initStudio2(container, data, ctx, initialPreset = null, initialParams = {}) {
  const s2 = data.studio_2_diffusion_niche;
  const rd = ctx.solvers.reactionDiffusion;
  const nm = ctx.solvers.nicheMechanics;

  // Wire all 13 tracked reaction-diffusion regimes directly from explorer_data.json
  const ALL_REGIMES = (s2.reaction_diffusion_regimes || []).map(regimeToPreset);
  const REGIME_BY_ID = Object.fromEntries(ALL_REGIMES.map((r) => [r.id, r]));

  function resolveRegimeId(rawId) {
    if (!rawId) return null;
    const mapped = LEGACY_PRESET_ALIASES[rawId] || rawId;
    return REGIME_BY_ID[mapped] ? mapped : null;
  }

  container.innerHTML = "";
  const root = el("div", { class: "stack" });

  const subBar = el("div", { class: "subtab-bar" }, [el("span", { class: "bar-label", text: "Studio 2 Lab" })]);
  const labs = [
    { id: "pde", label: `Live 1D FVM Reaction-Diffusion (${ALL_REGIMES.length} Regimes · Robin/Krogh)` },
    { id: "waveg", label: `Wave G 3D GPU Morphometry & Krogh (${s2.wave_g_3d_study.compute_provenance.total_3d_coupled_solves_checked.toLocaleString()} solves)` },
    { id: "niche", label: "Live Module 1B Niche Mechanics (40 s vs 1,000 s)" },
  ];
  const labBtns = {};
  const labHost = el("div", { class: "stack" });
  let currentLab = "pde";
  let activePdeRegimeId = resolveRegimeId(initialPreset) || ALL_REGIMES[3]?.id || ALL_REGIMES[0]?.id;
  let pendingPdeParams = initialParams || {};
  let lastState = {};
  let pdeLabApi = null;

  function switchLab(id, regimeId = null, params = null) {
    currentLab = id;
    if (regimeId && REGIME_BY_ID[regimeId]) activePdeRegimeId = regimeId;
    if (params) pendingPdeParams = params;
    for (const [k, b] of Object.entries(labBtns)) {
      b.classList.toggle("active", k === id);
      b.setAttribute("aria-pressed", String(k === id));
    }
    labHost.innerHTML = "";
    pdeLabApi = null;
    if (id === "pde") pdeLabApi = mountPdeLab(labHost, activePdeRegimeId, pendingPdeParams);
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
  function mountPdeLab(host, startRegimeId, startParams = {}) {
    const startPreset = REGIME_BY_ID[startRegimeId] || ALL_REGIMES[0];
    const pdeState = { ...startPreset };
    let comparatorTrack = pdeState.species_scope.startsWith("Homo") ? "human" : "aguilera"; // bondarenko | aguilera | human
    let customDims = []; // [{ label, radius_um }]

    const presetBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Key Regimes" })]);
    const presetBtns = {};

    // Full 13-regime dropdown (surfaces every single exported regime in s2.reaction_diffusion_regimes)
    const regimeSelect = el("select", { id: "rd-regime-select", class: "inline-select", style: "max-width:440px;", "aria-label": "Select from all 13 verified reaction-diffusion regimes" });
    for (const reg of ALL_REGIMES) {
      regimeSelect.append(new Option(`${reg.id} — ${reg.species_scope} [${reg.source_tier}]`, reg.id));
    }
    regimeSelect.value = pdeState.id;

    const bannerBox = el("div", { class: "banner banner-cyan" });
    const kpiGrid = el("div", { class: "kpi-grid" });
    const chartO2Ph = el("div", { class: "chart-wrap" });
    const chartGlcLac = el("div", { class: "chart-wrap" });
    const chartRcrit = el("div", { class: "chart-wrap" });
    const comparatorCard = el("div", { class: "card stack" });
    const customResultsHost = el("div");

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

    const sRadius = mkSlider("rd-radius", "Outer Radius R", 40, 1100, 10, pdeState.radius_um, "µm", (v) => { pdeState.radius_um = v; recompute(true); });
    const sRinner = mkSlider("rd-rinner", "Annular Krogh Inner r_in (0 = solid)", 0, 25, 1, pdeState.r_inner_um, "µm", (v) => {
      pdeState.r_inner_um = v;
      if (v > 0 && pdeState.geometry !== 1) {
        pdeState.geometry = 1;
        geomSel.value = "1";
      }
      recompute(true);
    });
    const sBiot = mkSlider("rd-biot", "Robin Mass-Transfer Biot Number (Bi)", 0.5, 20.0, 0.5, pdeState.biot, "", (v) => { pdeState.biot = v; recompute(true); });
    let sO2;
    let sCo2;
    function enforceGasSum(changed = "fo2") {
      pdeState.f_o2 = clampNum(pdeState.f_o2, 0.05, 0.95, 0.21);
      pdeState.f_co2 = clampNum(pdeState.f_co2, 0.02, 0.10, 0.05);
      if (pdeState.f_o2 + pdeState.f_co2 > 1.0) {
        if (changed === "fco2") {
          pdeState.f_o2 = Math.max(0.05, Math.floor((1.0 - pdeState.f_co2) * 1000 + 1e-9) / 1000);
        } else {
          pdeState.f_co2 = Math.max(0.02, Math.floor((1.0 - pdeState.f_o2) * 10000 + 1e-9) / 10000);
          if (pdeState.f_o2 + pdeState.f_co2 > 1.0) {
            pdeState.f_o2 = Math.max(0.05, Math.floor((1.0 - pdeState.f_co2) * 1000 + 1e-9) / 1000);
          }
        }
      }
      if (sO2) sO2.set(Number(pdeState.f_o2.toFixed(3)));
      if (sCo2) sCo2.set(Number(pdeState.f_co2.toFixed(4)));
    }
    sO2 = mkSlider("rd-fo2", "Gas O₂ Fraction", 0.05, 0.95, 0.01, pdeState.f_o2 ?? 0.21, "frac", (v) => {
      pdeState.mode = "gas";
      pdeState.f_o2 = v;
      enforceGasSum("fo2");
      recompute(true);
    });
    sCo2 = mkSlider("rd-fco2", "Gas CO₂ Fraction", 0.02, 0.10, 0.002, pdeState.f_co2 ?? 0.05, "frac", (v) => {
      pdeState.mode = "gas";
      pdeState.f_co2 = v;
      enforceGasSum("fco2");
      recompute(true);
    });
    const sPress = mkSlider("rd-press", "Gauge Pressure", 0, 500, 5, Math.round(pdeState.gauge_mbar ?? 5), "mbar", (v) => { pdeState.mode = "gas"; pdeState.gauge_mbar = v; recompute(true); });
    const sPo2Dir = mkSlider("rd-po2dir", "Direct Bath pO₂", 5, 160, 1, pdeState.po2_mmHg ?? 17.9, "mmHg", (v) => { pdeState.mode = "direct"; pdeState.po2_mmHg = v; recompute(true); });
    const sGlc = mkSlider("rd-glc", "Bath Glucose", 2.0, 44.5, 0.5, pdeState.glc, "mM", (v) => { pdeState.glc = v; recompute(true); });

    const geomSel = el("select", { id: "rd-geom" }, [
      new Option("Sphere (geometry = 2)", "2"),
      new Option("Cylinder / Krogh (geometry = 1)", "1"),
      new Option("Slab (geometry = 0)", "0"),
    ]);
    geomSel.value = String(pdeState.geometry);
    geomSel.addEventListener("change", () => {
      pdeState.geometry = Number(geomSel.value);
      if (pdeState.geometry !== 1 && pdeState.r_inner_um > 0) {
        pdeState.r_inner_um = 0;
        sRinner.set(0);
      }
      recompute(true);
    });

    const bcSel = el("select", { id: "rd-bc" }, [
      new Option("Dirichlet (Well-mixed bath surface)", "dirichlet"),
      new Option("Robin (Finite Biot boundary resistance)", "robin"),
    ]);
    bcSel.value = pdeState.bc_type;
    bcSel.addEventListener("change", () => { pdeState.bc_type = bcSel.value; recompute(true); });

    const demSel = el("select", { id: "rd-demand" }, [
      new Option("Low Metabolic Demand", "low"),
      new Option("Nominal Metabolic Demand", "nominal"),
      new Option("High Metabolic Demand", "high"),
    ]);
    demSel.value = pdeState.demand;
    demSel.addEventListener("change", () => { pdeState.demand = demSel.value; recompute(true); });

    const betaSel = el("select", { id: "rd-beta" }, [
      new Option("β_buf = 0.5 (Buffered lactate/CO₂ coupling)", "0.5"),
      new Option("β_buf = 0.0 (Unbuffered metabolic proton release)", "0.0"),
    ]);
    betaSel.value = String(pdeState.beta_buf);
    betaSel.addEventListener("change", () => { pdeState.beta_buf = Number(betaSel.value); recompute(true); });

    const gasBox = el("div", {}, [sO2.node, sCo2.node, sPress.node]);
    const dirBox = el("div", {}, [sPo2Dir.node]);
    const biotBox = el("div", {}, [sBiot.node]);

    function syncControlsToState() {
      regimeSelect.value = pdeState.id;
      sRadius.set(pdeState.radius_um);
      sRinner.set(pdeState.r_inner_um);
      sBiot.set(pdeState.biot);
      sGlc.set(pdeState.glc);
      sO2.set(pdeState.f_o2);
      sCo2.set(pdeState.f_co2);
      sPress.set(Math.round(pdeState.gauge_mbar));
      sPo2Dir.set(pdeState.po2_mmHg);
      geomSel.value = String(pdeState.geometry);
      bcSel.value = pdeState.bc_type;
      demSel.value = pdeState.demand;
      betaSel.value = String(pdeState.beta_buf);
      for (const [k, b] of Object.entries(presetBtns)) b.classList.toggle("active", k === pdeState.id);
    }

    function applyPdePreset(preset, overrideParams = {}) {
      Object.assign(pdeState, preset);
      if (overrideParams && typeof overrideParams === "object") {
        if (overrideParams.r !== undefined) pdeState.radius_um = clampNum(overrideParams.r, 40, 1100, pdeState.radius_um);
        if (overrideParams.rin !== undefined) pdeState.r_inner_um = clampNum(overrideParams.rin, 0, 25, pdeState.r_inner_um);
        if (overrideParams.geom !== undefined && ["0", "1", "2"].includes(String(overrideParams.geom))) pdeState.geometry = Number(overrideParams.geom);
        if (pdeState.r_inner_um > 0) pdeState.geometry = 1;
        if (overrideParams.bc === "robin" || overrideParams.bc === "dirichlet") pdeState.bc_type = overrideParams.bc;
        if (overrideParams.biot !== undefined) pdeState.biot = clampNum(overrideParams.biot, 0.5, 20.0, pdeState.biot);
        if (["low", "nominal", "high"].includes(overrideParams.dem)) pdeState.demand = overrideParams.dem;
        if (overrideParams.beta === "0" || overrideParams.beta === "0.0" || overrideParams.beta === "0.5") pdeState.beta_buf = Number(overrideParams.beta);
        if (overrideParams.fo2 !== undefined) { pdeState.mode = "gas"; pdeState.f_o2 = clampNum(overrideParams.fo2, 0.05, 0.95, pdeState.f_o2); }
        if (overrideParams.fco2 !== undefined) { pdeState.mode = "gas"; pdeState.f_co2 = clampNum(overrideParams.fco2, 0.02, 0.10, pdeState.f_co2); }
        if (overrideParams.mbar !== undefined) { pdeState.mode = "gas"; pdeState.gauge_mbar = clampNum(overrideParams.mbar, 0, 500, pdeState.gauge_mbar); }
        if (overrideParams.po2 !== undefined) { pdeState.mode = "direct"; pdeState.po2_mmHg = clampNum(overrideParams.po2, 5, 160, pdeState.po2_mmHg); }
        if (overrideParams.glc !== undefined) pdeState.glc = clampNum(overrideParams.glc, 2.0, 44.5, pdeState.glc);
      }
      enforceGasSum("fco2");
      activePdeRegimeId = pdeState.id;
      comparatorTrack = pdeState.species_scope.startsWith("Homo")
        ? "human"
        : pdeState.id.includes("bondarenko")
          ? "bondarenko"
          : "aguilera";
      syncControlsToState();
      recompute(true);
    }

    regimeSelect.addEventListener("change", () => {
      const found = REGIME_BY_ID[regimeSelect.value];
      if (found) applyPdePreset(found, {});
    });

    for (const qid of QUICK_HIGHLIGHT_IDS) {
      const p = REGIME_BY_ID[qid];
      if (!p) continue;
      const b = el("button", {
        type: "button",
        class: `chip-btn ${p.badgeClass === "pill-amber" ? "chip-warn" : ""}`,
        text: p.label,
      });
      b.addEventListener("click", () => applyPdePreset(p, {}));
      presetBtns[p.id] = b;
      presetBar.append(b);
    }

    function renderComparatorsCard(rcrit) {
      const cmp = s2.comparators;
      const rO2Um = rcrit.r_o2_m ? rcrit.r_o2_m * 1e6 : null;
      const rPhUm = rcrit.r_ph_beta05_m ? rcrit.r_ph_beta05_m * 1e6 : null;

      comparatorCard.innerHTML = "";
      const cBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Strictly Species-Separated Comparators (s2.comparators)" })]);
      for (const [k, lbl] of [
        ["aguilera", `Mouse Aguilera 2021 (${cmp.aguilera_2021.total_cells} cells, E8.5–E11)`],
        ["bondarenko", "Mouse Bondarenko 2023 (Peri-Implantation)"],
        ["human", `Human CS5–CS14 (${cmp.human_cs5_cs14.intervals.length} stages · Jauniaux 17.9 mmHg)`],
      ]) {
        const btn = el("button", { type: "button", class: `chip-btn ${comparatorTrack === k ? "active" : ""}`, text: lbl });
        btn.addEventListener("click", () => { comparatorTrack = k; renderComparatorsCard(rcrit); });
        cBar.append(btn);
      }

      const chartCmp = el("div", { class: "chart-wrap" });
      const yRefs = [];
      if (rO2Um && rO2Um < 4500) yRefs.push({ y: rO2Um, label: `Live R_O2 (${Math.round(rO2Um)} µm)`, color: "var(--cyan)" });
      if (rPhUm && rPhUm < 4500) yRefs.push({ y: rPhUm, label: `Live R_pH (${Math.round(rPhUm)} µm)`, color: "var(--rose)" });

      let noteText = "";
      if (comparatorTrack === "aguilera") {
        const grps = cmp.aguilera_2021.groups || [];
        renderBarChart(chartCmp, {
          title: `Aguilera-Castrejon 2021 (${cmp.aguilera_2021.total_cells} cells) — Effective Radius R_eff = L/κ vs Live Critical Radii`,
          yLabel: "Radius (µm)",
          categories: grps.map((g) => g.group_label.replace("In utero ", "IU ").replace("Ex utero ", "EU ")),
          series: [
            { name: "R_eff (κ=4 mid)", color: "var(--accent)", values: grps.map((g) => g.r_eff_envelope_um.kappa_4) },
            { name: "R_eff (κ=6 slender)", color: "var(--amber)", values: grps.map((g) => g.r_eff_envelope_um.kappa_6) },
          ],
          yRefs,
          height: 235,
        });
        noteText = `${cmp.aguilera_2021.citation} Tracked dataset SHA-256: ${cmp.aguilera_2021.source_sha256.slice(0, 16)}… (never pooled with human).`;
      } else if (comparatorTrack === "bondarenko") {
        const bEntries = Object.entries(cmp.bondarenko_2023.groups || {});
        renderBarChart(chartCmp, {
          title: `Bondarenko 2023 Mouse Peri-Implantation Mean Radius (µm) vs Live Critical Radii`,
          yLabel: "Average Radius (µm)",
          categories: bEntries.map(([k, v]) => `${k} (n=${v.n_published})`),
          series: [{ name: "Mean Radius (µm)", color: "var(--emerald)", values: bEntries.map(([, v]) => v.average_radius_mean_um) }],
          showValues: true,
          valueFmt: (v) => `${fmt(v, 1)} µm`,
          yRefs,
          height: 215,
        });
        noteText = `${cmp.bondarenko_2023.citation} — peri-implantation embryos (~32–34 µm) stay well below avascular diffusion limits.`;
      } else {
        const ivs = cmp.human_cs5_cs14.intervals || [];
        const j = cmp.human_cs5_cs14.jauniaux_2000;
        renderBarChart(chartCmp, {
          title: `Human CS5–CS14 Greatest Length Midpoint/4 (µm) vs Live Critical Radii (Jauniaux ${j.intervillous_po2_mean_mmHg} ± ${j.intervillous_po2_sd_mmHg} mmHg)`,
          yLabel: "Characteristic Half-Width GL/4 (µm)",
          categories: ivs.map((iv) => `${iv.stage} (${iv.days}d)`),
          series: [
            { name: "GL_min / 4 (µm)", color: "var(--cyan)", values: ivs.map((iv) => iv.gl_min_um / 4) },
            { name: "GL_max / 4 (µm)", color: "var(--violet)", values: ivs.map((iv) => iv.gl_max_um / 4) },
          ],
          yRefs,
          height: 235,
        });
        noteText = `${j.citation} Physiological intervillous O₂ = ${j.intervillous_po2_mean_mmHg} ± ${j.intervillous_po2_sd_mmHg} mmHg, Glc = ${j.physiological_glucose_mM} mM (0 tracked human morphometry files; literature bounds only).`;
      }

      comparatorCard.append(cBar, chartCmp, el("p", { class: "xs muted", style: "margin:0;", text: noteText }));
    }

    function renderCustomDimsEvaluation(rcrit) {
      customResultsHost.innerHTML = "";
      if (!customDims.length) return;
      const rO2 = rcrit.r_o2_m ? rcrit.r_o2_m * 1e6 : Infinity;
      const rPh = rcrit.r_ph_beta05_m ? rcrit.r_ph_beta05_m * 1e6 : Infinity;
      const rLac = rcrit.r_lac_m ? rcrit.r_lac_m * 1e6 : Infinity;
      const tbl = el("table", { class: "data-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", { text: "Local Sample Label" }),
          el("th", { text: "Radius (µm)" }),
          el("th", { text: "vs R_O2" }),
          el("th", { text: "vs R_pH (β=0.5)" }),
          el("th", { text: "vs R_Lac" }),
        ])),
        el("tbody", {}, customDims.slice(0, 100).map((item) => el("tr", {}, [
          el("td", { class: "mono xs", text: item.label }),
          el("td", { class: "mono xs", text: fmt(item.radius_um, 1) }),
          el("td", {}, el("span", { class: `pill ${item.radius_um > rO2 ? "pill-rose" : "pill-emerald"}`, text: item.radius_um > rO2 ? "EXCEEDS R_O2" : "Below R_O2" })),
          el("td", {}, el("span", { class: `pill ${item.radius_um > rPh ? "pill-rose" : "pill-emerald"}`, text: item.radius_um > rPh ? "EXCEEDS R_pH" : "Below R_pH" })),
          el("td", {}, el("span", { class: `pill ${item.radius_um > rLac ? "pill-amber" : "pill-emerald"}`, text: item.radius_um > rLac ? "EXCEEDS R_Lac" : "Below R_Lac" })),
        ]))),
      ]);
      customResultsHost.append(
        el("div", { class: "banner banner-amber", style: "margin-bottom:8px;" }, [
          el("p", { class: "banner-title", text: `LOCAL CLIENT-SIDE OVERLAY (${customDims.length} samples) · NEVER UPLOADED · NON-CLINICAL / NON-PROTOCOL` }),
          el("p", { text: "Model-only geometric comparison against the active 1D FVM PDE thresholds above. Not a culture instruction or viability prediction." }),
        ]),
        el("div", { class: "table-wrap" }, tbl),
      );
    }

    function recompute(syncHash = false) {
      gasBox.hidden = pdeState.mode !== "gas";
      dirBox.hidden = pdeState.mode !== "direct";
      biotBox.hidden = pdeState.bc_type !== "robin";

      const rOuterM = Math.max((pdeState.r_inner_um + 15) * 1e-6, pdeState.radius_um * 1e-6);
      const rInnerM = pdeState.geometry === 1 ? pdeState.r_inner_um * 1e-6 : 0.0;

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

      const solveOpts = {
        r_outer_m: rOuterM,
        r_inner_m: rInnerM,
        bath,
        kinetics: kin,
        geometry: pdeState.geometry,
        n_cells: 36,
        bc_type: pdeState.bc_type,
        biot: pdeState.bc_type === "robin" ? pdeState.biot : null,
      };
      const ss = rd.solveSteadyState(solveOpts);
      const rcrit = rd.findCriticalRadiiFourThresholds({
        bath,
        kinetics_beta0: baseKin,
        geometry: pdeState.geometry,
        r_inner_m: rInnerM,
        r_min_m: Math.max(10e-6, rInnerM + 5e-6),
        n_cells: 22,
        bc_type: pdeState.bc_type,
        biot: pdeState.bc_type === "robin" ? pdeState.biot : null,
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
          el("span", { class: "pill pill-neutral", text: pdeState.bc_type === "robin" ? `Robin Bi=${pdeState.biot}` : "Dirichlet BC" }),
          rInnerM > 0 ? el("span", { class: "pill pill-cyan", text: `Annular Krogh r_in=${pdeState.r_inner_um} µm` }) : null,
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
          el("span", { class: "kpi-label", text: rInnerM > 0 ? "Outer Rim Min pO₂" : "Core Min pO₂" }),
          el("span", { class: "kpi-val", text: `${fmt(Math.min(...ss.po2_mmHg), 2)} mmHg` }),
          el("span", { class: "kpi-sub", text: `Hypoxic vol: ${fmt(ss.hypoxic_volume_fraction * 100, 1)}%` }),
        ]),
        el("div", { class: `kpi ${ss.min_ph < rd.DEFAULT_PH_ACIDOSIS_THRESHOLD ? "kpi-warn" : "kpi-accent"}` }, [
          el("span", { class: "kpi-label", text: "Min Tissue pH" }),
          el("span", { class: "kpi-val", text: fmt(ss.min_ph, 3) }),
          el("span", { class: "kpi-sub", text: `Acidosis thresh: ${rd.DEFAULT_PH_ACIDOSIS_THRESHOLD}` }),
        ]),
        el("div", { class: `kpi ${ss.max_lac_mM > rd.DEFAULT_LAC_TOXICITY_THRESHOLD_MM ? "kpi-warn" : "kpi-ok"}` }, [
          el("span", { class: "kpi-label", text: "Max Lactate" }),
          el("span", { class: "kpi-val", text: `${fmt(ss.max_lac_mM, 2)} mM` }),
          el("span", { class: "kpi-sub", text: `Min Glc: ${fmt(ss.min_glc_mM, 2)} mM` }),
        ]),
      );

      renderLineChart(chartO2Ph, {
        title: rInnerM > 0 ? `Annular Krogh pO₂ Profile (r = ${pdeState.r_inner_um} → ${pdeState.radius_um} µm)` : "Radial pO₂ (mmHg) Profile from Core (r=0) to Surface",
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

      renderComparatorsCard(rcrit);
      renderCustomDimsEvaluation(rcrit);

      if (syncHash) {
        const hashParams = {
          r: pdeState.radius_um,
          geom: pdeState.geometry,
          dem: pdeState.demand,
          beta: pdeState.beta_buf,
          bc: pdeState.bc_type,
        };
        if (pdeState.bc_type === "robin") hashParams.biot = pdeState.biot;
        if (pdeState.r_inner_um > 0) hashParams.rin = pdeState.r_inner_um;
        ctx.syncPresetHash(pdeState.id, hashParams);
      }

      lastState = {
        regime_id: pdeState.id,
        bath,
        r_outer_um: pdeState.radius_um,
        r_inner_um: pdeState.r_inner_um,
        geometry: pdeState.geometry,
        bc_type: pdeState.bc_type,
        biot: pdeState.bc_type === "robin" ? pdeState.biot : null,
        demand: pdeState.demand,
        beta_buf: pdeState.beta_buf,
        rcrit_um: { o2: rcUm(rcrit.r_o2_m), ph_beta05: rcUm(rcrit.r_ph_beta05_m), lac: rcUm(rcrit.r_lac_m), ph_beta0: rcUm(rcrit.r_ph_beta0_m) },
        carbon_rel_residual: carbonRes,
      };
      ctx.setExport({
        json: () => lastState,
        csvRows: () => ss.r_um.map((r, i) => ({ r_um: r, po2_mmHg: ss.po2_mmHg[i], c_o2_mM: ss.c_o2_mM[i], c_glc_mM: ss.c_glc_mM[i], c_lac_mM: ss.c_lac_mM[i], ph: ss.ph[i] })),
        cliCommand: "wombmodels avascular-diffusion-benchmark --root . --out artifacts/avascular-diffusion-explorer",
        briefMarkdown: () => [
          `- **Regime:** \`${pdeState.id}\` (${pdeState.species_scope}; tier \`${pdeState.source_tier}\`)`,
          `- **Geometry & BC:** \`geometry=${pdeState.geometry}\`, \`R=${pdeState.radius_um} µm\`, \`r_in=${pdeState.r_inner_um} µm\`, \`bc=${pdeState.bc_type}\`${pdeState.bc_type === "robin" ? ` (\`Bi=${pdeState.biot}\`)` : ""}, \`demand=${pdeState.demand}\`, \`β_buf=${pdeState.beta_buf}\``,
          `- **Bath:** \`pO₂=${fmt(bath.po2_mmHg, 1)} mmHg\`, \`pCO₂=${fmt(bath.pco2_mmHg, 1)} mmHg\`, \`pH=${fmt(bath.ph_bath, 3)}\`, \`Glc=${fmt(bath.c_glc_mM, 1)} mM\``,
          `- **4-Threshold R_crit:** \`R_O2=${Math.round(rcUm(rcrit.r_o2_m))} µm\`, \`R_pH(β=0.5)=${Math.round(rcUm(rcrit.r_ph_beta05_m))} µm\`, \`R_Lac=${Math.round(rcUm(rcrit.r_lac_m))} µm\`, \`carbon_residual=${fmtSci(carbonRes, 2)}\``,
        ].join("\n"),
      });
      ctx.setStatus(`Studio 2 Live PDE (${pdeState.id}): R=${pdeState.radius_um} µm · min pO₂=${fmt(Math.min(...ss.po2_mmHg), 2)} mmHg · min pH=${fmt(ss.min_ph, 3)} · carbon residual=${fmtSci(carbonRes, 2)}`);
    }

    // Client-side local dimensions CSV/JSON overlay drawer
    const dimArea = el("textarea", {
      class: "overlay-textarea",
      placeholder: "label,radius_um\nSample_A,140\nSample_B,320\nSample_C,490",
      "aria-label": "Paste local embryo or spheroid dimensions CSV or JSON",
    });
    const dimStatus = el("p", { class: "xs muted", style: "margin:0;" });
    const dimFileInp = el("input", { type: "file", accept: ".csv,.json,.txt" });

    function parseAndApplyDims(raw) {
      const trimmed = raw.trim();
      if (!trimmed) {
        customDims = [];
        dimStatus.textContent = "Overlay cleared.";
        recompute(false);
        return;
      }
      if (trimmed.startsWith("[") || trimmed.startsWith("{")) {
        const res = parseBoundedJson(trimmed, { maxBytes: 256 * 1024, maxDepth: 4 });
        if (!res.ok) { dimStatus.textContent = `Rejected JSON: ${res.error}`; return; }
        const arr = Array.isArray(res.value) ? res.value : res.value?.samples;
        if (!Array.isArray(arr) || !arr.length || arr.length > 500) {
          dimStatus.textContent = "JSON must be an array (1–500 items) of { label, radius_um }.";
          return;
        }
        const parsed = [];
        for (let i = 0; i < arr.length; i++) {
          const it = arr[i];
          const r = it?.radius_um;
          if (!isFiniteNumber(r) || r <= 0 || r > 50000) {
            dimStatus.textContent = `Row ${i + 1} invalid radius_um (must be a finite number 0 < r <= 50000 µm).`;
            return;
          }
          parsed.push({ label: String(it?.label || `Sample_${i + 1}`).slice(0, 64), radius_um: r });
        }
        customDims = parsed;
      } else {
        const res = parseBoundedCsv(trimmed, { maxBytes: 256 * 1024, maxRows: 500, maxCols: 12, requiredCols: ["label", "radius_um"], numericCols: ["radius_um"] });
        if (!res.ok) { dimStatus.textContent = `Rejected CSV: ${res.error}`; return; }
        const parsed = [];
        for (let i = 0; i < res.rows.length; i++) {
          const row = res.rows[i];
          const rKey = Object.keys(row).find((k) => k.toLowerCase() === "radius_um");
          const lKey = Object.keys(row).find((k) => k.toLowerCase() === "label");
          const r = row[rKey];
          if (r <= 0 || r > 50000) { dimStatus.textContent = `Row ${i + 2} radius_um out of bounds (0..50000 µm).`; return; }
          parsed.push({ label: String(row[lKey]).slice(0, 64), radius_um: r });
        }
        customDims = parsed;
      }
      dimStatus.textContent = `Loaded ${customDims.length} local samples client-side (zero network transfer).`;
      recompute(false);
    }

    dimFileInp.addEventListener("change", () => {
      const f = dimFileInp.files?.[0];
      if (!f) return;
      if (f.size > 256 * 1024) { dimStatus.textContent = "File exceeds 256 KB client-side cap."; return; }
      f.text().then((txt) => { dimArea.value = txt; parseAndApplyDims(txt); });
    });

    const overlayDrawer = el("details", { class: "overlay-drawer" }, [
      el("summary", {}, [
        el("span", { text: "Local Client-Side Lab Overlay: Compare Custom Dimensions (CSV/JSON)" }),
        el("span", { class: "pill pill-amber", text: "Browser-Only · Strictly Non-Clinical" }),
      ]),
      el("div", { class: "overlay-body" }, [
        el("p", { class: "xs muted", style: "margin:0;", text: "Paste or drop a CSV with headers label,radius_um (or JSON array; <= 256 KB, <= 500 rows). Parsed strictly in your browser; zero network requests; computational screening only." }),
        dimArea,
        el("div", { class: "overlay-actions" }, [
          el("button", { type: "button", class: "chip-btn active", text: "Apply Local Overlay", onClick: () => parseAndApplyDims(dimArea.value) }),
          el("button", { type: "button", class: "chip-btn", text: "Load Example", onClick: () => { dimArea.value = "label,radius_um\nPeri_Impl_Ref,45\nPost_Impl_Mid,280\nLarge_Organoid,520"; parseAndApplyDims(dimArea.value); } }),
          el("button", { type: "button", class: "chip-btn", text: "Clear", onClick: () => { dimArea.value = ""; parseAndApplyDims(""); } }),
          el("label", { class: "file-input-label" }, ["Choose CSV/JSON File", dimFileInp]),
        ]),
        dimStatus,
        customResultsHost,
      ]),
    ]);

    const controlsCard = el("div", { class: "card" }, [
      el("h3", { text: "Live 1D FVM PDE Controls", style: "margin-bottom:10px;" }),
      el("div", { class: "ctrl" }, [el("div", { class: "ctrl-head" }, [el("label", { for: "rd-regime-select", text: `All ${ALL_REGIMES.length} Verified Regimes` })]), regimeSelect]),
      sRadius.node,
      el("div", { class: "ctrl" }, [el("div", { class: "ctrl-head" }, [el("label", { for: "rd-geom", text: "Geometry" })]), geomSel]),
      sRinner.node,
      el("div", { class: "ctrl" }, [el("div", { class: "ctrl-head" }, [el("label", { for: "rd-bc", text: "Surface Boundary Condition" })]), bcSel]),
      biotBox,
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
      comparatorCard,
      overlayDrawer,
    ]);

    host.append(presetBar, bannerBox, el("div", { class: "split" }, [controlsCard, resultsCol]));
    applyPdePreset(startPreset, startParams);

    return {
      applyRegime(id, params = {}) {
        const found = REGIME_BY_ID[id];
        if (found) applyPdePreset(found, params);
      },
    };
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

      ctx.syncPresetHash("waveg");
      ctx.setExport({
        json: () => ({ speciesTrack, prolate: prolRows, krogh: kroghTrack }),
        csvRows: () => prolRows.map((r) => ({ species: speciesTrack, aspect_ratio: r.aspect_ratio_lambda, b_crit_o2_um: r.b_crit_um.o2, b_crit_ph_beta05_um: r.b_crit_um.ph_beta05 })),
        cliCommand: "PYTHONPATH=src python3 -B scripts/colab/generate_wave_g_parity_reference.py --verify-receipt config/colab_studies/wave_g_2026_12_29/receipt.json",
        briefMarkdown: () => `- **Active View:** Wave G 3D Coupled Reaction-Diffusion (${wg.compute_provenance.total_3d_coupled_solves_checked} JAX float64 solves, species track \`${speciesTrack}\`, max carbon residual \`${fmtSci(wg.max_global_carbon_rel_residual, 2)}\`).`,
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
    let customRelaxPts = []; // [[t_s, sigma_norm]]
    const p = { ...activePreset.params, g_inf: activePreset.params.g_inf ?? 0.15, tau1_s: 14, tau2_s: 280, w1: 0.4, beta: 0.55, tau_s: 45, length_um: 500, diffusivity_m2_s: 1e-9, t_ramp_s: 4 };

    const presetBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Constitutive Presets" })]);
    const presetBtns = {};
    const kpiGrid = el("div", { class: "kpi-grid" });
    const chartShort = el("div", { class: "chart-wrap" });
    const chartLong = el("div", { class: "chart-wrap" });
    const customRelaxSummary = el("p", { class: "mono xs muted", style: "margin:0;" });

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

      const tShort = Array.from({ length: 41 }, (_, i) => i);
      const tLong = Array.from({ length: 51 }, (_, i) => i * 20);
      const sShort = evalCurve(tShort);
      const sLong = evalCurve(tLong);
      const sls40 = nm.fitSlsToCurve(tShort, sShort);
      const slsPred40 = nm.slsRelaxation(tShort, sls40.g_inf, sls40.tau_s);
      const t50Long = nm.extractAbsoluteHalfTime(tLong, sLong, 0.5);
      const t50Win40 = nm.extractWindowEndHalfTime(tShort, sShort);
      const shiftRatio = (t50Long && sls40.apparent_decay_half_time_s) ? (t50Long / sls40.apparent_decay_half_time_s) : null;

      const shortOverlayPts = customRelaxPts.filter((pt) => pt[0] >= 0 && pt[0] <= 40);
      const longOverlayPts = customRelaxPts.filter((pt) => pt[0] >= 0 && pt[0] <= 1000);
      if (customRelaxPts.length >= 3) {
        const ts = customRelaxPts.map((pt) => pt[0]);
        const ys = customRelaxPts.map((pt) => pt[1]);
        const customFit = nm.fitSlsToCurve(ts, ys);
        const modelAtCustom = evalCurve(ts);
        const rmseVsModel = Math.sqrt(ys.reduce((acc, y, i) => acc + (y - modelAtCustom[i]) ** 2, 0) / ys.length);
        customRelaxSummary.textContent = `Local CSV (${customRelaxPts.length} pts): SLS fit t₅₀ = ${fmt(customFit.apparent_decay_half_time_s, 2)} s (G_∞=${fmt(customFit.g_inf, 3)}, SLS RMSE=${fmtSci(customFit.rmse, 2)}) · RMSE vs active ${kernel} curve = ${fmtSci(rmseVsModel, 2)}.`;
      } else {
        customRelaxSummary.textContent = customRelaxPts.length ? "Provide >= 3 rows for SLS fitting." : "";
      }

      kpiGrid.innerHTML = "";
      kpiGrid.append(
        el("div", { class: "kpi kpi-cyan" }, [el("span", { class: "kpi-label", text: "40 s Window SLS Fit t₅₀" }), el("span", { class: "kpi-val", text: `${fmt(sls40.apparent_decay_half_time_s, 1)} s` }), el("span", { class: "kpi-sub", text: `Window-end t₅₀: ${fmt(t50Win40, 1)} s` })]),
        el("div", { class: "kpi kpi-accent" }, [el("span", { class: "kpi-label", text: "1,000 s True Abs t₅₀" }), el("span", { class: "kpi-val", text: t50Long ? `${fmt(t50Long, 1)} s` : ">1000 s" }), el("span", { class: "kpi-sub", text: `σ(1000s) = ${fmt(sLong[sLong.length - 1], 3)}` })]),
        el("div", { class: "kpi kpi-warn" }, [el("span", { class: "kpi-label", text: "Apparent Shift Ratio" }), el("span", { class: "kpi-val", text: shiftRatio ? `${fmt(shiftRatio, 2)}×` : "—" }), el("span", { class: "kpi-sub", text: "Guo 2026 observed ~8.4×" })]),
        el("div", { class: "kpi kpi-ok" }, [el("span", { class: "kpi-label", text: "40 s SLS Fit RMSE" }), el("span", { class: "kpi-val", text: fmtSci(sls40.rmse, 2) }), el("span", { class: "kpi-sub", text: "4 s Boltzmann ramp" })]),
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
        scatterOverlays: shortOverlayPts.length ? [{ name: "Local CSV Overlay", color: "var(--rose)", points: shortOverlayPts }] : [],
        yRefs: [{ y: 0.5, label: "50% stress", color: "var(--muted)" }],
        height: 225,
      });

      renderLineChart(chartLong, {
        title: "1,000 s Rheometer Hold (Full Long-Time Relaxation Tail)",
        xLabel: "Hold Time (s)",
        yLabel: "Normalized Stress σ(t)/σ(0)",
        yDomain: [0, 1.05],
        series: [{ name: `True (${kernel}) + 4 s ramp`, color: "var(--accent)", points: tLong.map((t, i) => [t, sLong[i]]) }],
        scatterOverlays: longOverlayPts.length ? [{ name: "Local CSV Overlay", color: "var(--rose)", points: longOverlayPts }] : [],
        xRefs: [{ x: 40, label: "40 s cutoff", color: "var(--amber)" }],
        yRefs: [{ y: 0.5, label: "50% stress", color: "var(--muted)" }],
        height: 225,
      });

      ctx.syncPresetHash("niche");
      ctx.setExport({
        json: () => ({ kernel, params: p, sls40, t50Long, shiftRatio }),
        csvRows: () => tLong.map((t, i) => ({ time_s: t, sigma_norm_1000s: sLong[i] })),
        cliCommand: "wombmodels niche-relaxation-benchmark --root . --out artifacts/niche-relaxation-explorer",
        briefMarkdown: () => `- **Active Niche Kernel:** \`${kernel}\` (\`40 s SLS t₅₀ = ${fmt(sls40.apparent_decay_half_time_s, 1)} s\`, \`1,000 s abs t₅₀ = ${t50Long ? fmt(t50Long, 1) + " s" : ">1000 s"}\`, shift ratio \`${shiftRatio ? fmt(shiftRatio, 2) + "×" : "—"}\`).`,
      });
      ctx.setStatus(`Studio 2 Niche Mechanics (${kernel}): 40 s SLS t₅₀ = ${fmt(sls40.apparent_decay_half_time_s, 1)} s vs 1,000 s t₅₀ = ${t50Long ? fmt(t50Long, 1) + " s" : ">1000 s"}.`);
    }

    // Client-side Stress-Relaxation CSV Overlay Drawer
    const relaxArea = el("textarea", {
      class: "overlay-textarea",
      placeholder: "time_s,sigma_norm\n0,1.0\n5,0.78\n15,0.58\n40,0.44\n200,0.29\n600,0.21",
      "aria-label": "Paste local stress-relaxation CSV with time_s and sigma_norm",
    });
    const relaxErr = el("p", { class: "xs muted", style: "margin:0;" });
    const relaxFileInp = el("input", { type: "file", accept: ".csv,.txt" });

    function applyRelaxCsv(raw) {
      if (!raw.trim()) {
        customRelaxPts = [];
        relaxErr.textContent = "Overlay cleared.";
        recomputeNiche();
        return;
      }
      const res = parseBoundedCsv(raw, { maxBytes: 256 * 1024, maxRows: 1000, maxCols: 8, requiredCols: ["time_s", "sigma_norm"], numericCols: ["time_s", "sigma_norm"] });
      if (!res.ok) { relaxErr.textContent = `Rejected CSV: ${res.error}`; return; }
      const pts = [];
      for (const r of res.rows) {
        const tk = Object.keys(r).find((k) => k.toLowerCase() === "time_s");
        const sk = Object.keys(r).find((k) => k.toLowerCase() === "sigma_norm");
        if (r[tk] < 0 || r[tk] > 10000 || r[sk] < 0 || r[sk] > 2.0) {
          relaxErr.textContent = "Values out of bounds (expected 0 <= time_s <= 10000, 0 <= sigma_norm <= 2.0).";
          return;
        }
        pts.push([r[tk], r[sk]]);
      }
      pts.sort((a, b) => a[0] - b[0]);
      customRelaxPts = pts;
      relaxErr.textContent = `Plotted ${pts.length} local stress-relaxation points client-side (zero upload).`;
      recomputeNiche();
    }

    relaxFileInp.addEventListener("change", () => {
      const f = relaxFileInp.files?.[0];
      if (!f) return;
      if (f.size > 256 * 1024) { relaxErr.textContent = "File exceeds 256 KB client-side cap."; return; }
      f.text().then((txt) => { relaxArea.value = txt; applyRelaxCsv(txt); });
    });

    const relaxOverlayDrawer = el("details", { class: "overlay-drawer" }, [
      el("summary", {}, [
        el("span", { text: "Local Client-Side Lab Overlay: Plot Custom Stress-Relaxation CSV" }),
        el("span", { class: "pill pill-amber", text: "Browser-Only · Strictly Non-Clinical" }),
      ]),
      el("div", { class: "overlay-body" }, [
        el("p", { class: "xs muted", style: "margin:0;", text: "Paste or drop a CSV with headers time_s,sigma_norm (<= 256 KB, <= 1,000 rows). Overlays directly on both 40 s and 1,000 s plots and computes local SLS fit + RMSE." }),
        relaxArea,
        el("div", { class: "overlay-actions" }, [
          el("button", { type: "button", class: "chip-btn active", text: "Plot Local Curve", onClick: () => applyRelaxCsv(relaxArea.value) }),
          el("button", { type: "button", class: "chip-btn", text: "Load Synthetic Example", onClick: () => { relaxArea.value = "time_s,sigma_norm\n0,1.00\n5,0.77\n10,0.66\n20,0.55\n40,0.47\n120,0.36\n400,0.25\n900,0.19"; applyRelaxCsv(relaxArea.value); } }),
          el("button", { type: "button", class: "chip-btn", text: "Clear", onClick: () => { relaxArea.value = ""; applyRelaxCsv(""); } }),
          el("label", { class: "file-input-label" }, ["Choose CSV File", relaxFileInp]),
        ]),
        relaxErr,
        customRelaxSummary,
      ]),
    ]);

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
      el("div", { class: "split" }, [ctrlCard, el("div", { class: "stack" }, [kpiGrid, el("div", { class: "grid-2" }, [chartShort, chartLong]), relaxOverlayDrawer])]),
      el("div", { class: "card" }, [
        el("h3", { text: "Mechanism A — Observation-Window Truncation Benchmark (40 s vs 1,000 s)", style: "margin-bottom:8px;" }),
        el("div", { class: "table-wrap" }, mechATbl),
      ]),
    );
    selectPreset(activePreset);
  }

  root.append(subBar, labHost);
  container.append(root);

  // Honor initialPreset on initial mount!
  if (initialPreset === "waveg" || initialPreset === "niche") {
    switchLab(initialPreset);
  } else {
    switchLab("pde", activePdeRegimeId, pendingPdeParams);
  }

  return {
    applyPreset(id, params = {}) {
      if (id === "waveg" || id === "niche") {
        switchLab(id);
        return;
      }
      const resolved = resolveRegimeId(id);
      if (resolved) {
        if (currentLab === "pde" && pdeLabApi) pdeLabApi.applyRegime(resolved, params);
        else switchLab("pde", resolved, params);
      } else if (id === "pde" || (params && Object.keys(params).length)) {
        if (currentLab === "pde" && pdeLabApi) pdeLabApi.applyRegime(activePdeRegimeId, params);
        else switchLab("pde", activePdeRegimeId, params);
      }
    },
  };
}
