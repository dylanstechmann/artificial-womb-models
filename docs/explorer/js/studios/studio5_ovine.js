// Studio 5: Synthetic Ovine Observability (4-Regime FIM + Wave F Study 3.2 Banana Ridge)
// and Closed-Loop Supervisory Control (Multi-Fault, 100k Study 3.4B Landscape, Clickable 6 Counterexamples & AR(1)).

import { el, fmt, renderBarChart, renderLineChart, renderScatterChart, parseBoundedJson, isFiniteNumber } from "../charts.js";

const CHANNEL_LABELS_12 = [
  "P_art", "P_ven", "Q_umb", "pO₂_a", "pO₂_v", "pCO₂_a", "O₂_umb", "O₂_oxy",
  "Q_cer*", "DO₂_c*", "Q_eff*", "pO₂_p*",
];

export function initStudio5(container, data, ctx, initialPreset = null) {
  const s5 = data.studio_5_ovine_control;
  const ces = s5.colab_counterexamples || [];
  container.innerHTML = "";
  const root = el("div", { class: "stack" });

  // Prominent Synthetic Ovine Disclaimer Banner
  const ovineBanner = el("div", { class: "banner banner-amber" }, [
    el("p", { class: "banner-title" }, [
      el("span", { class: "pill pill-amber", text: "SYNTHETIC OVIS ARIES CONDITIONING FIXTURE" }),
      el("span", { class: "pill pill-rose", text: "oracle_ground_truth_available_in_deployment = false" }),
    ]),
    el("p", { text: s5.species_disclaimer }),
  ]);

  const subBar = el("div", { class: "subtab-bar" }, [el("span", { class: "bar-label", text: "Studio 5 Analysis" })]);
  const views = [
    { id: "ridge", label: "4-Regime Sensor Observability & Study 3.2 Banana Ridge (Twin A vs B)" },
    { id: "control", label: "Closed-Loop Control, 100k 3.4B Landscape & 6 Mined Counterexamples" },
  ];
  const vBtns = {};
  const host = el("div", { class: "stack" });
  let selectedCeIdx = 0;

  function resolveInitial(preset) {
    if (!preset || preset === "ridge") return { view: "ridge", ceIdx: 0, hashPreset: "ridge" };
    if (preset === "control" || preset === "landscape" || preset === "study34b") return { view: "control", ceIdx: 0, hashPreset: "control" };
    const idx = ces.findIndex((c) => c.file === preset || c.scenario_label === preset || c.file.startsWith(preset));
    if (idx >= 0) return { view: "control", ceIdx: idx, hashPreset: ces[idx].file };
    return { view: "ridge", ceIdx: 0, hashPreset: "ridge" };
  }

  function setView(id, ceIdx = null, hashPreset = null) {
    if (ceIdx !== null && ceIdx >= 0 && ceIdx < ces.length) selectedCeIdx = ceIdx;
    Object.entries(vBtns).forEach(([k, b]) => {
      b.classList.toggle("active", k === id);
      b.setAttribute("aria-pressed", String(k === id));
    });
    host.innerHTML = "";
    if (id === "ridge") mountObservabilityView(host);
    else mountControlView(host);
    ctx.syncPresetHash(hashPreset || id);
  }
  for (const v of views) {
    const b = el("button", { type: "button", class: "chip-btn", text: v.label });
    b.addEventListener("click", () => setView(v.id));
    vBtns[v.id] = b;
    subBar.append(b);
  }

  // ==================== VIEW A: 4-REGIME FIM + STUDY 3.2 BANANA RIDGE ====================
  function mountObservabilityView(parent) {
    const nuts = s5.wave_f_study_3_2_nuts;
    const kc = nuts.key_comparisons;
    const rt = kc.bulk_only_ridge_twins;
    const twA = rt.twin_a_witness;
    const twB = rt.twin_b_witness;

    let fimMode = "clean";
    const fimBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "FIM Sensor Availability" })]);
    const bClean = el("button", { type: "button", class: "chip-btn active", text: "Clean Sampling (All Steps)" });
    const bDrop = el("button", { type: "button", class: "chip-btn chip-warn", text: "50% Periodic Sensor Dropout (CRLB Inflation)" });
    fimBar.append(bClean, bDrop);

    const chartFim = el("div", { class: "chart-wrap" });
    const fimTableHost = el("div", { class: "table-wrap" });

    function drawFim() {
      bClean.classList.toggle("active", fimMode === "clean");
      bDrop.classList.toggle("active", fimMode === "dropout");
      const src = fimMode === "clean" ? s5.fim_4_regime.regimes : s5.fim_50pct_dropout.regimes;
      const keys = ["bulk_only", "bulk_plus_regional_do2", "bulk_plus_pre_remixing", "full_combined"];
      const labels = ["Bulk Only (8 ch)", "+Regional DO₂ (10 ch)", "+Pre-Remixing (10 ch)", "Full Combined (12 ch)"];

      renderBarChart(chartFim, {
        title: `4-Regime Fisher Information Matrix Rank (${fimMode === "clean" ? "Clean" : "50% Dropout"}) — Full 4/4 Requires Both Regional + Pre-Remixing`,
        yLabel: "Identifiable Parameter Rank (out of 4)",
        categories: labels,
        yMax: 4.5,
        series: [{
          name: "FIM Rank",
          values: keys.map((k) => src[k].effective_rank ?? src[k].expected_rank),
          colors: ["var(--rose)", "var(--amber)", "var(--amber)", "var(--emerald)"],
        }],
        showValues: true,
        valueFmt: (v) => `${v}/4`,
        height: 215,
      });

      fimTableHost.innerHTML = "";
      fimTableHost.append(el("table", { class: "data-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", { text: "Sensor Regime" }),
          el("th", { text: "Channels" }),
          el("th", { text: "FIM Rank" }),
          el("th", { text: "Condition #" }),
          el("th", { text: "CRLB σ(f_shunt)" }),
          el("th", { text: "CRLB σ(fouling)" }),
        ])),
        el("tbody", {}, keys.map((k, i) => {
          const r = src[k];
          return el("tr", {}, [
            el("td", { class: "small", text: labels[i] }),
            el("td", { class: "mono xs", text: String(r.channels?.length || "—") }),
            el("td", {}, el("span", { class: `pill ${(r.effective_rank ?? r.expected_rank) === 4 ? "pill-emerald" : "pill-rose"}`, text: `${r.effective_rank ?? r.expected_rank}/4` })),
            el("td", { class: "mono xs", text: r.condition_number ? fmt(r.condition_number, 1) : "∞ (Singular)" }),
            el("td", { class: "mono xs", text: r.crlb_std?.f_shunt ? fmt(r.crlb_std.f_shunt, 4) : "Unbounded" }),
            el("td", { class: "mono xs", text: r.crlb_std?.fouling_scale ? fmt(r.crlb_std.fouling_scale, 4) : "Unbounded" }),
          ]);
        })),
      ]));
    }
    bClean.addEventListener("click", () => { fimMode = "clean"; drawFim(); });
    bDrop.addEventListener("click", () => { fimMode = "dropout"; drawFim(); });

    const do2Ratio = twB.min_cerebral_do2_mL_per_s / twA.min_cerebral_do2_mL_per_s;
    const ridgeKpis = el("div", { class: "kpi-grid" }, [
      el("div", { class: "kpi kpi-danger" }, [el("span", { class: "kpi-label", text: "Bulk-Only Δ Log-Lik" }), el("span", { class: "kpi-val", text: `${fmt(rt.abs_bulk_only_log_likelihood_diff, 2)} nats` }), el("span", { class: "kpi-sub", text: "Nearly indistinguishable!" })]),
      el("div", { class: "kpi kpi-ok" }, [el("span", { class: "kpi-label", text: "Full-Combined Δ Log-Lik" }), el("span", { class: "kpi-val", text: `${fmt(rt.abs_full_combined_log_likelihood_diff, 1)} nats` }), el("span", { class: "kpi-sub", text: "Decisively separated!" })]),
      el("div", { class: "kpi kpi-rose" }, [el("span", { class: "kpi-label", text: "Hidden Cerebral DO₂ Ratio" }), el("span", { class: "kpi-val", text: `${fmt(do2Ratio, 2)}×` }), el("span", { class: "kpi-sub", text: `${fmt(twA.min_cerebral_do2_mL_per_s, 4)} vs ${fmt(twB.min_cerebral_do2_mL_per_s, 4)} mL/s` })]),
      el("div", { class: "kpi kpi-warn" }, [el("span", { class: "kpi-label", text: "Flow-Drift False Reassurance" }), el("span", { class: "kpi-val", text: `${fmt(kc.flow_drift_delta_r_u_shift_mmHg_s_per_mL, 3)}` }), el("span", { class: "kpi-sub", text: `True ΔR_u in 90% CI: ${kc.flow_drift_delta_r_u_true_in_90pct_ci}` })]),
    ]);

    const chartTwins = el("div", { class: "chart-wrap" });
    const ratios12 = twA.final_obs_12ch.map((a, i) => (Math.abs(a) > 1e-12 ? twB.final_obs_12ch[i] / a : 1));
    renderBarChart(chartTwins, {
      title: "Ridge Twin B / Twin A Ratio — Bulk Channels ≈ 1.00× (Blind) vs Regional/Pre-Remixing* (Up to 3.69×)",
      yLabel: "Ratio (Twin B / Twin A)",
      width: 720,
      categories: CHANNEL_LABELS_12,
      series: [{
        name: "Twin B / Twin A",
        values: ratios12,
        colors: ratios12.map((_, i) => (i < 8 ? "var(--muted)" : "var(--rose)")),
      }],
      showValues: true,
      valueFmt: (v) => `${fmt(v, 2)}×`,
      height: 235,
    });
    chartTwins.append(el("p", { class: "xs muted", style: "margin:4px 0 0;", text: "*Red bars = Regional DO₂ (Q_cer*, DO₂_c*) & Pre-Remixing (Q_eff*, pO₂_p*) channels that break the bulk-only ridge." }));

    const cellRows = Object.values(nuts.cells || {});
    const nutsTbl = el("table", { class: "data-table" }, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: "NUTS Cell (60k float64 draws)" }),
        el("th", { text: "Channels" }),
        el("th", { text: "corr(f_shunt, fouling)" }),
        el("th", { text: "Divergences" }),
        el("th", { text: "Min BFMI" }),
      ])),
      el("tbody", {}, cellRows.map((c) => el("tr", {}, [
        el("td", { class: "mono xs", text: c.cell_name }),
        el("td", { class: "mono xs", text: String(c.n_channels ?? "—") }),
        el("td", {}, el("span", { class: `pill ${Math.abs(c.corr_f_shunt_fouling_pearson || 0) > 0.9 ? "pill-rose" : "pill-emerald"}`, text: fmt(c.corr_f_shunt_fouling_pearson, 3) })),
        el("td", { class: "mono xs", text: String(c.divergences) }),
        el("td", { class: "mono xs", text: fmt(c.min_bfmi, 3) }),
      ]))),
    ]);

    parent.append(
      el("div", { class: "card stack" }, [fimBar, chartFim, fimTableHost]),
      el("div", { class: "card stack" }, [
        el("div", { class: "card-header" }, [
          el("h3", { text: "Wave F Study 3.2 — Bulk-Only Banana Ridge Twin A vs Twin B" }),
          el("span", { class: "pill pill-rose", text: `T39 Washout: ${fmt(kc.t39_post_settle_only_overshoot_contraction, 3)} post-settle vs ${fmt(kc.t39_full_window_overshoot_contraction, 3)} full` }),
        ]),
        ridgeKpis,
        el("div", { class: "grid-2" }, [
          el("div", { class: "card-subtle" }, [
            el("h4", { text: "Ridge Twin A (Low Shunt, Low Fouling, Low Cerebral Share)" }),
            el("p", { class: "mono xs", style: "margin:0;", text: `θ = [${twA.theta.map((x) => fmt(x, 3)).join(", ")}] · min cerebral DO₂ = ${fmt(twA.min_cerebral_do2_mL_per_s, 4)} mL/s · eff. exchange = ${fmt(twA.mean_effective_exchange_mL_per_s, 3)} mL/s` }),
          ]),
          el("div", { class: "card-subtle" }, [
            el("h4", { text: "Ridge Twin B (High Shunt, High Fouling, High Cerebral Share)" }),
            el("p", { class: "mono xs", style: "margin:0;", text: `θ = [${twB.theta.map((x) => fmt(x, 3)).join(", ")}] · min cerebral DO₂ = ${fmt(twB.min_cerebral_do2_mL_per_s, 4)} mL/s · eff. exchange = ${fmt(twB.mean_effective_exchange_mL_per_s, 3)} mL/s` }),
          ]),
        ]),
        chartTwins,
        el("div", { class: "table-wrap" }, nutsTbl),
      ]),
    );

    drawFim();
    ctx.setExport({
      json: () => ({ fim_4_regime: s5.fim_4_regime, wave_f_study_3_2_nuts: nuts }),
      csvRows: () => cellRows.map((c) => ({ cell: c.cell_name, n_channels: c.n_channels, corr_pearson: c.corr_f_shunt_fouling_pearson, divergences: c.divergences, min_bfmi: c.min_bfmi })),
      cliCommand: "wombmodels causal-state-estimation-benchmark --root . --out artifacts/state-estimation-explorer",
      briefMarkdown: () => `- **Active View:** Synthetic Ovine 4-Regime FIM (\`2 → 3/3 → 4\`) & Wave F Study 3.2 NUTS Banana Ridge (\`bulk_only |Δ log L| = ${fmt(rt.abs_bulk_only_log_likelihood_diff, 2)} nats\` vs \`full_combined ${fmt(rt.abs_full_combined_log_likelihood_diff, 1)} nats\`, hiding \`${fmt(do2Ratio, 2)}×\` cerebral DO₂; \`oracle_ground_truth_available_in_deployment = false\`).`,
    });
    ctx.setStatus("Studio 5 Observability: Bulk-only hides 3.69× cerebral DO₂ behind 0.72 nats; full-combined separates by 5,225 nats.");
  }

  // ==================== VIEW B: CLOSED-LOOP CONTROL, 100K LANDSCAPE & 6 COUNTEREXAMPLES ====================
  function mountControlView(parent) {
    // 1. Multi-Fault Policy Comparison
    const mf = s5.multi_fault_separation.regimes;
    const mfKeys = Object.keys(mf);
    let activeMf = mfKeys[0];
    const mfBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Multi-Fault Regime" })]);
    const mfBtns = {};
    const chartMf = el("div", { class: "chart-wrap" });
    const mfTblHost = el("div", { class: "table-wrap" });

    function drawMf() {
      Object.entries(mfBtns).forEach(([k, b]) => b.classList.toggle("active", k === activeMf));
      const pols = mf[activeMf].policies || {};
      const pNames = Object.keys(pols);
      renderBarChart(chartMf, {
        title: `Closed-Loop Composite Cost by Policy (${activeMf.replaceAll("_", " ")}) — Lower is Better`,
        yLabel: "Composite Cost",
        categories: pNames.map((n) => n.replace("observer_coupled_supervisory_", "sup_").replace("_baseline", "")),
        series: [{
          name: "Composite Cost",
          values: pNames.map((n) => pols[n].composite_closed_loop_cost),
          colors: pNames.map((n) => n.includes("full_combined") ? "var(--emerald)" : n.includes("reactive") ? "var(--rose)" : n.includes("oracle") ? "var(--cyan)" : "var(--amber)"),
        }],
        showValues: true,
        valueFmt: (v) => fmt(v, 2),
        height: 220,
      });

      mfTblHost.innerHTML = "";
      mfTblHost.append(el("table", { class: "data-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", { text: "Control Policy" }),
          el("th", { text: "Composite Cost" }),
          el("th", { text: "EKF Latent RMSE" }),
          el("th", { text: "Arterial pO₂ RMSE" }),
          el("th", { text: "Collapsed Runs" }),
        ])),
        el("tbody", {}, pNames.map((n) => {
          const p = pols[n];
          return el("tr", {}, [
            el("td", { class: "mono xs", text: n }),
            el("td", { class: "mono xs", text: fmt(p.composite_closed_loop_cost, 3) }),
            el("td", { class: "mono xs", text: p.ekf_latent_norm_rmse !== undefined ? fmt(p.ekf_latent_norm_rmse, 4) : "—" }),
            el("td", { class: "mono xs", text: fmt(p.arterial_po2_rmse_mmHg, 4) }),
            el("td", {}, el("span", { class: `pill ${(p.collapsed_runs || 0) > 0 ? "pill-rose" : "pill-emerald"}`, text: String(p.collapsed_runs ?? 0) })),
          ]);
        })),
      ]));
    }
    for (const k of mfKeys) {
      const b = el("button", { type: "button", class: "chip-btn", text: k.replaceAll("_", " ") });
      b.addEventListener("click", () => { activeMf = k; drawMf(); });
      mfBtns[k] = b;
      mfBar.append(b);
    }

    // 2. Wire Stranded Dataset: Wave F Study 3.4B 100,000-Scenario Adversarial Landscape
    const land = s5.study_3_4b_landscapes || {};
    const t38Land = land.t38_landscape_by_policy || {};
    const t39Land = land.t39_landscape_by_world || {};
    let landMetric = "p95_cost"; // p95_cost | median_cost
    const landBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "100k Landscape Metric" })]);
    const bP95 = el("button", { type: "button", class: "chip-btn active", text: "95th-Percentile Cost (Tail Risk)" });
    const bMed = el("button", { type: "button", class: "chip-btn", text: "Median Cost" });
    landBar.append(bP95, bMed);
    const chartLand = el("div", { class: "chart-wrap" });
    const landTblHost = el("div", { class: "table-wrap" });

    function drawLandscape34b() {
      bP95.classList.toggle("active", landMetric === "p95_cost");
      bMed.classList.toggle("active", landMetric === "median_cost");
      const worlds = Object.keys(t39Land);
      const cats = ["T38 Steady-State", ...worlds.map((w) => `T39 ${w.replaceAll("_", " ")}`)];
      const getVal = (polKey, catIdx) => {
        if (catIdx === 0) return t38Land[polKey]?.[landMetric] ?? 0;
        const wk = worlds[catIdx - 1];
        return t39Land[wk]?.by_policy?.[polKey]?.[landMetric] ?? 0;
      };
      renderBarChart(chartLand, {
        title: `Wave F Study 3.4B — ${(land.total_scenarios_evaluated || 100000).toLocaleString()}-Scenario Adversarial Sweep (${landMetric === "p95_cost" ? "p95 Tail Cost" : "Median Cost"})`,
        yLabel: landMetric === "p95_cost" ? "p95 Composite Cost" : "Median Composite Cost",
        categories: cats,
        series: [
          { name: "Open-Loop Baseline", color: "var(--accent)", values: cats.map((_, i) => getVal("open_loop_baseline", i)) },
          { name: "Oracle Bound [diagnostic_only]", color: "var(--cyan)", values: cats.map((_, i) => getVal("oracle_reference_bound", i)) },
          { name: "Reactive Bulk PI (Windup Risk)", color: "var(--rose)", values: cats.map((_, i) => getVal("reactive_bulk_pi", i)) },
        ],
        showValues: true,
        valueFmt: (v) => fmt(v, 1),
        height: 235,
      });

      const rows = [];
      for (const [pol, stats] of Object.entries(t38Land)) {
        rows.push({ regime: "T38 (80k sweep)", policy: pol, diag: Boolean(stats.diagnostic_only), med: stats.median_cost, p95: stats.p95_cost, collapses: stats.collapse_count ?? 0, extra: `mean min DO₂=${fmt(stats.mean_min_cerebral_do2_mL_per_s, 4)}` });
      }
      for (const [wk, wObj] of Object.entries(t39Land)) {
        for (const [pol, stats] of Object.entries(wObj.by_policy || {})) {
          rows.push({ regime: `T39 ${wk} (${(wObj.n_scenarios || 5000).toLocaleString()})`, policy: pol, diag: Boolean(stats.diagnostic_only), med: stats.median_cost, p95: stats.p95_cost, collapses: stats.collapse_count ?? 0, extra: "" });
        }
      }
      landTblHost.innerHTML = "";
      landTblHost.append(el("table", { class: "data-table" }, [
        el("thead", {}, el("tr", {}, [
          el("th", { text: "Sweep Slice" }),
          el("th", { text: "Policy" }),
          el("th", { text: "Median Cost" }),
          el("th", { text: "p95 Cost" }),
          el("th", { text: "Collapses" }),
          el("th", { text: "Notes" }),
        ])),
        el("tbody", {}, rows.map((r) => el("tr", {}, [
          el("td", { class: "mono xs", text: r.regime }),
          el("td", { class: "mono xs" }, [r.policy, r.diag ? el("span", { class: "pill pill-amber", style: "margin-left:6px;", text: "diagnostic_only" }) : null]),
          el("td", { class: "mono xs", text: fmt(r.med, 2) }),
          el("td", { class: "mono xs", text: fmt(r.p95, 2) }),
          el("td", {}, el("span", { class: `pill ${r.collapses > 0 ? "pill-rose" : "pill-emerald"}`, text: String(r.collapses) })),
          el("td", { class: "xs muted", text: r.extra || "—" }),
        ]))),
      ]));
    }
    bP95.addEventListener("click", () => { landMetric = "p95_cost"; drawLandscape34b(); });
    bMed.addEventListener("click", () => { landMetric = "median_cost"; drawLandscape34b(); });

    // 3. Clickable 6 Mined Colab Counterexamples + Inline JSON & Cost Inspector
    const ceInspector = el("div", { class: "card-subtle stack" });
    const ceRowEls = [];

    function renderCeInspector(idx, syncHash = false) {
      selectedCeIdx = idx;
      ceRowEls.forEach((tr, i) => tr.classList.toggle("row-selected", i === idx));
      const c = ces[idx];
      ceInspector.innerHTML = "";
      if (!c) return;
      if (syncHash) ctx.syncPresetHash(c.file);
      const r = c.replay || {};
      const cfg = c.config || {};
      const replayCmd = `wombmodels closed-loop-ap-control-benchmark --root . --scenario-config examples/colab_counterexamples/${c.file} --out artifacts/replay-${idx + 1}`;
      const chartCe = el("div", { class: "chart-wrap" });
      renderBarChart(chartCe, {
        title: `Counterexample #${idx + 1} Policy Cost Breakdown (${c.scenario_label})`,
        yLabel: "Composite Cost",
        categories: ["Open-Loop", "Reactive Bulk PI", "Sup. Bulk-Only", "Sup. Full", "Failover Guarded"],
        series: [{
          name: "Replay Cost",
          values: [
            r.open_loop_cost ?? 0,
            r.reactive_bulk_pi_cost ?? 0,
            r.supervisory_bulk_only_cost ?? 0,
            r.supervisory_full_combined_cost ?? 0,
            r.failover_guarded_cost ?? 0,
          ],
          colors: ["var(--muted)", "var(--rose)", "var(--amber)", "var(--cyan)", "var(--emerald)"],
        }],
        showValues: true,
        valueFmt: (v) => fmt(v, 2),
        height: 205,
      });

      const thetaStr = Array.isArray(cfg.theta_true) ? `[${cfg.theta_true.map((x) => fmt(x, 4)).join(", ")}]` : "—";
      ceInspector.append(
        el("div", { class: "card-header", style: "margin-bottom:4px;" }, [
          el("div", {}, [
            el("h4", { text: `Selected Counterexample Inspector — ${c.file}` }),
            el("div", { class: "scope-badges" }, [
              el("span", { class: "pill pill-amber", text: r.archetype || "counterexample" }),
              el("span", { class: "pill pill-neutral", text: `θ_true = ${thetaStr}` }),
              el("span", { class: "pill pill-neutral", text: `AR(1) ρ = ${cfg.ar1_rho} · k = ${cfg.confirm_samples}` }),
              r.failover_tripped ? el("span", { class: "pill pill-emerald", text: `Failover tripped @ ${r.detection_time_s ?? "—"} s` }) : null,
            ]),
          ]),
        ]),
        el("p", { class: "xs muted", style: "margin:0;", text: cfg.source_provenance || "" }),
        el("code", { class: "mono xs cli-code", text: replayCmd }),
        el("div", { class: "grid-2" }, [
          chartCe,
          el("pre", { class: "json-pre", text: JSON.stringify(cfg, null, 2) }),
        ]),
      );

      ctx.setExport({
        json: () => ({ selected_counterexample: c, study_3_4b_landscapes: land, multi_fault: s5.multi_fault_separation, pump_assist_pareto: s5.pump_assist_pareto, ar1: s5.ar1_persistence_10k }),
        csvRows: () => ces.map((x) => ({ file: x.file, archetype: x.replay?.archetype, open_loop: x.replay?.open_loop_cost, reactive_pi: x.replay?.reactive_bulk_pi_cost, supervisory_full: x.replay?.supervisory_full_combined_cost, failover_guarded: x.replay?.failover_guarded_cost })),
        cliCommand: replayCmd,
        briefMarkdown: () => [
          `- **Active Counterexample:** \`${c.file}\` (\`${r.archetype}\`; \`θ_true = ${thetaStr}\`; \`AR(1) ρ = ${cfg.ar1_rho}\`, \`k = ${cfg.confirm_samples}\`)`,
          `- **Verified Pure-Stdlib Replay Costs:** Open-Loop \`${fmt(r.open_loop_cost, 2)}\`, Reactive Bulk PI \`${fmt(r.reactive_bulk_pi_cost, 2)}\`, Supervisory Full \`${fmt(r.supervisory_full_combined_cost, 3)}\`, Failover Guarded \`${fmt(r.failover_guarded_cost, 3)}\` (\`failover_tripped = ${Boolean(r.failover_tripped)}\`).`,
          `- **Study 3.4B 100k Landscape:** \`${(land.total_scenarios_evaluated || 100000).toLocaleString()}\` synthetic Ovis aries scenarios evaluated (\`oracle_ground_truth_available_in_deployment = false\`).`,
        ].join("\n"),
      });
    }

    const ceTbl = el("table", { class: "data-table" }, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: "Mined Counterexample (Click Row to Inspect)" }),
        el("th", { text: "Archetype" }),
        el("th", { text: "Reactive Bulk PI Cost" }),
        el("th", { text: "Supervisory Bulk Cost" }),
        el("th", { text: "Supervisory Full Cost" }),
        el("th", { text: "Failover Guarded Cost" }),
      ])),
      el("tbody", {}, ces.map((c, idx) => {
        const r = c.replay || {};
        const tr = el("tr", { class: "row-clickable", tabindex: 0 }, [
          el("td", { class: "mono xs", text: c.file }),
          el("td", {}, el("span", { class: "pill pill-amber", text: r.archetype || "counterexample" })),
          el("td", { class: "mono xs", text: `${fmt(r.reactive_bulk_pi_cost, 2)}${r.reactive_bulk_pi_collapsed ? " [COLLAPSE]" : ""}` }),
          el("td", { class: "mono xs", text: fmt(r.supervisory_bulk_only_cost, 3) }),
          el("td", { class: "mono xs", text: fmt(r.supervisory_full_combined_cost, 3) }),
          el("td", { class: "mono xs", text: `${fmt(r.failover_guarded_cost, 3)}${r.failover_tripped ? " [TRIP]" : ""}` }),
        ]);
        tr.addEventListener("click", () => renderCeInspector(idx, true));
        tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); renderCeInspector(idx, true); } });
        ceRowEls.push(tr);
        return tr;
      })),
    ]);

    // 4. Client-Side Custom --scenario-config JSON Validator / Nearest-Counterexample Comparator
    const scArea = el("textarea", {
      class: "overlay-textarea",
      placeholder: '{"schema_version":1,"scenario_label":"custom_test","theta_true":[0.55,0.40,0.35,12.0],"ar1_rho":0.85,"confirm_samples":3,"dt_s":2.5,"horizon_s":30.0,"u_pump_max_mmHg":18.0}',
      "aria-label": "Paste custom scenario-config JSON to validate client-side",
    });
    const scOut = el("div");
    const scFileInp = el("input", { type: "file", accept: ".json,.txt" });

    function validateCustomScenario(raw) {
      scOut.innerHTML = "";
      if (!raw.trim()) return;
      const res = parseBoundedJson(raw, { maxBytes: 64 * 1024, maxDepth: 5 });
      if (!res.ok) { scOut.append(el("p", { class: "xs", style: "color:var(--rose);margin:0;", text: `Rejected JSON: ${res.error}` })); return; }
      const cfg = res.value;
      const errs = [];
      if (cfg?.schema_version !== 1) errs.push("schema_version must equal 1");
      if (!Array.isArray(cfg?.theta_true) || cfg.theta_true.length !== 4 || cfg.theta_true.some((x) => !isFiniteNumber(x))) {
        errs.push("theta_true must be a 4-number array [f_shunt, fouling, r_cer_share, delta_r_u]");
      }
      if (!isFiniteNumber(cfg?.ar1_rho) || cfg.ar1_rho < 0 || cfg.ar1_rho >= 1) errs.push("ar1_rho must be a finite number in [0, 1)");
      if (!Number.isInteger(cfg?.confirm_samples) || cfg.confirm_samples < 1 || cfg.confirm_samples > 10) errs.push("confirm_samples must be integer 1..10");
      if (!isFiniteNumber(cfg?.horizon_s) || cfg.horizon_s <= 0) errs.push("horizon_s must be a finite number > 0");
      if (cfg?.dt_s !== undefined && (!isFiniteNumber(cfg.dt_s) || cfg.dt_s <= 0)) errs.push("dt_s must be a finite number > 0");
      if (cfg?.u_pump_max_mmHg !== undefined && (!isFiniteNumber(cfg.u_pump_max_mmHg) || cfg.u_pump_max_mmHg < 0)) errs.push("u_pump_max_mmHg must be a finite number >= 0");
      if (errs.length) {
        scOut.append(el("p", { class: "xs", style: "color:var(--rose);margin:0;", text: `Validation failed: ${errs.join("; ")}` }));
        return;
      }
      // Find nearest mined counterexample in normalized theta_true space
      const scales = [1.0, 1.0, 1.0, 25.0];
      let nearest = null;
      let bestDist = Infinity;
      for (const c of ces) {
        const t = c.config?.theta_true;
        if (!Array.isArray(t) || t.length !== 4) continue;
        const d = Math.sqrt(t.reduce((acc, v, i) => acc + ((cfg.theta_true[i] - v) / scales[i]) ** 2, 0));
        if (d < bestDist) { bestDist = d; nearest = c; }
      }
      const lbl = String(cfg.scenario_label || "custom_scenario").replace(/[^A-Za-z0-9._-]/g, "_").slice(0, 48);
      scOut.append(
        el("div", { class: "banner banner-cyan" }, [
          el("p", { class: "banner-title", text: `VALID schema_version=1 Scenario Config (${lbl}) · Browser-Only Check` }),
          el("p", { text: nearest ? `Nearest mined Wave F counterexample: ${nearest.file} (${nearest.replay?.archetype}; normalized θ distance = ${fmt(bestDist, 3)}). Run locally with pure-stdlib verification:` : "Run locally with pure-stdlib verification:" }),
          el("code", { class: "mono xs cli-code", text: `wombmodels closed-loop-ap-control-benchmark --root . --scenario-config ${lbl}.json --out artifacts/replay-${lbl}` }),
        ]),
      );
    }

    scFileInp.addEventListener("change", () => {
      const f = scFileInp.files?.[0];
      if (!f) return;
      if (f.size > 64 * 1024) { scOut.textContent = "File exceeds 64 KB cap."; return; }
      f.text().then((txt) => { scArea.value = txt; validateCustomScenario(txt); });
    });

    const scenarioDrawer = el("details", { class: "overlay-drawer" }, [
      el("summary", {}, [
        el("span", { text: "Local Client-Side Validator: Check Custom --scenario-config JSON vs Mined Counterexamples" }),
        el("span", { class: "pill pill-amber", text: "Browser-Only · Strictly Non-Clinical" }),
      ]),
      el("div", { class: "overlay-body" }, [
        el("p", { class: "xs muted", style: "margin:0;", text: "Paste a schema_version=1 scenario JSON (<= 64 KB) to validate bounds, find the nearest Wave F mined counterexample, and generate a reproducible CLI replay command." }),
        scArea,
        el("div", { class: "overlay-actions" }, [
          el("button", { type: "button", class: "chip-btn active", text: "Validate Scenario JSON", onClick: () => validateCustomScenario(scArea.value) }),
          el("button", { type: "button", class: "chip-btn", text: "Load Active Counterexample", onClick: () => { if (ces[selectedCeIdx]) { scArea.value = JSON.stringify(ces[selectedCeIdx].config, null, 2); validateCustomScenario(scArea.value); } } }),
          el("button", { type: "button", class: "chip-btn", text: "Clear", onClick: () => { scArea.value = ""; scOut.innerHTML = ""; } }),
          el("label", { class: "file-input-label" }, ["Choose JSON File", scFileInp]),
        ]),
        scOut,
      ]),
    ]);

    // 5. Pump-Assist Cerebral Steal vs Hemolysis Pareto
    const paPts = s5.pump_assist_pareto.sweep_points || [];
    const chartPump = el("div", { class: "chart-wrap" });
    renderScatterChart(chartPump, {
      title: "Pump-Assist Sweep (u_pump 0 → 18 mmHg): Cerebral DO₂ Steal vs Giersiepen NIH",
      xLabel: "Giersiepen NIH (g / 100 L)",
      yLabel: "Min Cerebral DO₂ (mL/s)",
      connectLine: true,
      lineColor: "var(--rose)",
      points: paPts.map((pt) => ({
        x: pt.hemolysis?.laws?.giersiepen_1990?.nih_g_per_100L ?? 0,
        y: pt.min_cerebral_do2_mL_per_s,
        label: `u_pump = ${pt.u_pump_target_mmHg} mmHg · Q_umb = ${fmt(pt.mean_umbilical_flow_mL_per_s, 3)} mL/s`,
        color: pt.u_pump_target_mmHg >= 12 ? "var(--rose)" : "var(--cyan)",
        highlight: pt.u_pump_target_mmHg === 0 || pt.u_pump_target_mmHg === 18,
      })),
      height: 235,
    });

    // 6. AR(1) k=2 vs k=3 Persistence Sweep (10,000 replicates)
    let ar1Regime = "replay_default_3p0_sigma";
    const ar1Bar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "AR(1) 10k Threshold Regime" })]);
    const b3s = el("button", { type: "button", class: "chip-btn active", text: "Replay Default (3.0σ)" });
    const b18s = el("button", { type: "button", class: "chip-btn", text: "Calibrated (1.8σ)" });
    ar1Bar.append(b3s, b18s);
    const chartAr1 = el("div", { class: "chart-wrap" });

    function drawAr1() {
      b3s.classList.toggle("active", ar1Regime === "replay_default_3p0_sigma");
      b18s.classList.toggle("active", ar1Regime === "calibrated_1p8_sigma");
      const byRho = s5.ar1_persistence_10k.threshold_regimes[ar1Regime].by_rho || {};
      const rhos = Object.keys(byRho).sort();
      const rhoNum = (k) => Number(k.replace("rho_", ""));
      renderLineChart(chartAr1, {
        title: "AR(1) Confirmation Persistence (10,000 Replicates) — Null False-Alarm Rate (%) vs Autocorrelation ρ",
        xLabel: "AR(1) Noise Autocorrelation ρ",
        yLabel: "Null False-Alarm Rate (%)",
        series: [
          { name: "k = 2 samples", color: "var(--rose)", showDots: true, points: rhos.map((k) => [rhoNum(k), (byRho[k].k_2.null_false_alarm_rate || 0) * 100]) },
          { name: "k = 3 samples (sharper rejection)", color: "var(--emerald)", showDots: true, points: rhos.map((k) => [rhoNum(k), (byRho[k].k_3.null_false_alarm_rate || 0) * 100]) },
        ],
        height: 235,
      });
    }
    b3s.addEventListener("click", () => { ar1Regime = "replay_default_3p0_sigma"; drawAr1(); });
    b18s.addEventListener("click", () => { ar1Regime = "calibrated_1p8_sigma"; drawAr1(); });

    // 7. T39 4-World Handoff Comparison
    const t39Worlds = s5.t39_handoff_study.worlds || {};
    const t39Tbl = el("table", { class: "data-table" }, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: "T39 Handoff World" }),
        el("th", { text: "Open-Loop Cost" }),
        el("th", { text: "Supervisory Cost" }),
        el("th", { text: "Failover-Guarded Cost" }),
        el("th", { text: "False Failover Trips" }),
      ])),
      el("tbody", {}, Object.entries(t39Worlds).map(([wk, w]) => el("tr", {}, [
        el("td", { class: "mono xs", text: wk }),
        el("td", { class: "mono xs", text: fmt(w.open_loop_baseline?.composite_closed_loop_cost, 2) }),
        el("td", { class: "mono xs", text: fmt(w.observer_coupled_supervisory?.composite_closed_loop_cost, 2) }),
        el("td", { class: "mono xs", text: fmt(w.failover_guarded_supervisory?.composite_closed_loop_cost, 2) }),
        el("td", {}, el("span", { class: "pill pill-emerald", text: String(w.failover_guarded_supervisory?.failover_tripped ? 1 : 0) })),
      ]))),
    ]);

    parent.append(
      el("div", { class: "card stack" }, [mfBar, chartMf, mfTblHost]),
      el("div", { class: "card stack" }, [
        el("div", { class: "card-header" }, [
          el("h3", { text: `Wave F Study 3.4B — ${(land.total_scenarios_evaluated || 100000).toLocaleString()}-Scenario Adversarial Control Landscape` }),
          el("span", { class: "pill pill-amber", text: "oracle_reference_bound = diagnostic_only" }),
        ]),
        landBar,
        chartLand,
        landTblHost,
      ]),
      el("div", { class: "card stack" }, [
        el("div", { class: "card-header" }, [
          el("h3", { text: "6 Mined Wave F Adversarial Counterexamples (Click Any Row for Full JSON & Cost Replay)" }),
          el("span", { class: "pill pill-emerald", text: "Pure-Stdlib Verified" }),
        ]),
        el("div", { class: "table-wrap" }, ceTbl),
        ceInspector,
        scenarioDrawer,
      ]),
      el("div", { class: "grid-2" }, [
        el("div", { class: "card" }, [chartPump]),
        el("div", { class: "card stack" }, [ar1Bar, chartAr1]),
      ]),
      el("div", { class: "card" }, [
        el("h3", { text: "T39 Support-Change Handoff Shaping Across 4 Worlds (0/4 False Failover Trips)", style: "margin-bottom:8px;" }),
        el("div", { class: "table-wrap" }, t39Tbl),
      ]),
    );

    drawMf();
    drawLandscape34b();
    renderCeInspector(selectedCeIdx);
    drawAr1();
    ctx.setStatus("Studio 5 Closed-Loop Control: 100k Study 3.4B landscape & 6 clickable counterexamples loaded.");
  }

  root.append(ovineBanner, subBar, host);
  container.append(root);
  const initSpec = resolveInitial(initialPreset);
  setView(initSpec.view, initSpec.ceIdx, initSpec.hashPreset);

  return {
    applyPreset(id) {
      const spec = resolveInitial(id);
      setView(spec.view, spec.ceIdx, spec.hashPreset);
    },
  };
}
