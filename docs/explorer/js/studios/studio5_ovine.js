// Studio 5: Synthetic Ovine Observability (4-Regime FIM + Wave F Study 3.2 Banana Ridge)
// and Closed-Loop Supervisory Control (Multi-Fault, 6 Mined Counterexamples, Pump-Assist Pareto, AR(1) Persistence).

import { el, fmt, fmtSci, renderBarChart, renderLineChart, renderScatterChart } from "../charts.js";

const CHANNEL_LABELS_12 = [
  "P_art", "P_ven", "Q_umb", "pO₂_a", "pO₂_v", "pCO₂_a", "O₂_umb", "O₂_oxy",
  "Q_cer*", "DO₂_c*", "Q_eff*", "pO₂_p*",
];

export function initStudio5(container, data, ctx) {
  const s5 = data.studio_5_ovine_control;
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
    { id: "control", label: "Closed-Loop Control, 6 Mined Counterexamples & Pump/AR(1) Pareto" },
  ];
  const vBtns = {};
  const host = el("div", { class: "stack" });

  function setView(id) {
    Object.entries(vBtns).forEach(([k, b]) => {
      b.classList.toggle("active", k === id);
      b.setAttribute("aria-pressed", String(k === id));
    });
    host.innerHTML = "";
    if (id === "ridge") mountObservabilityView(host);
    else mountControlView(host);
    ctx.syncPresetHash(id);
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

    let fimMode = "clean"; // clean | dropout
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

    // Ridge Twin A vs Twin B Spotlight
    const do2Ratio = twB.min_cerebral_do2_mL_per_s / twA.min_cerebral_do2_mL_per_s;
    const ridgeKpis = el("div", { class: "kpi-grid" }, [
      el("div", { class: "kpi kpi-danger" }, [el("span", { class: "kpi-label", text: "Bulk-Only Δ Log-Lik" }), el("span", { class: "kpi-val", text: `${fmt(rt.abs_bulk_only_log_likelihood_diff, 2)} nats` }), el("span", { class: "kpi-sub", text: "Nearly indistinguishable!" })]),
      el("div", { class: "kpi kpi-ok" }, [el("span", { class: "kpi-label", text: "Full-Combined Δ Log-Lik" }), el("span", { class: "kpi-val", text: `${fmt(rt.abs_full_combined_log_likelihood_diff, 1)} nats` }), el("span", { class: "kpi-sub", text: "Decisively separated!" })]),
      el("div", { class: "kpi kpi-rose" }, [el("span", { class: "kpi-label", text: "Hidden Cerebral DO₂ Ratio" }), el("span", { class: "kpi-val", text: `${fmt(do2Ratio, 2)}×` }), el("span", { class: "kpi-sub", text: `${fmt(twA.min_cerebral_do2_mL_per_s, 4)} vs ${fmt(twB.min_cerebral_do2_mL_per_s, 4)} mL/s` })]),
      el("div", { class: "kpi kpi-warn" }, [el("span", { class: "kpi-label", text: "Flow-Drift False Reassurance" }), el("span", { class: "kpi-val", text: `${fmt(kc.flow_drift_delta_r_u_shift_mmHg_s_per_mL, 3)}` }), el("span", { class: "kpi-sub", text: `True ΔR_u in 90% CI: ${kc.flow_drift_delta_r_u_true_in_90pct_ci}` })]),
    ]);

    // Compare normalized observations (ratio Twin B / Twin A) across all 12 channels!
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

    // 10-Cell NUTS Posterior Table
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
    });
    ctx.setStatus("Studio 5 Observability: Bulk-only hides 3.69× cerebral DO₂ behind 0.72 nats; full-combined separates by 5,225 nats.");
  }

  // ==================== VIEW B: CLOSED-LOOP CONTROL, 6 COUNTEREXAMPLES & AR(1) ====================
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
        yLabel: "Composite Cost (log-comparable)",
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

    // 2. 6 Mined Colab Counterexamples
    const ces = s5.colab_counterexamples || [];
    const ceTbl = el("table", { class: "data-table" }, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: "Mined Counterexample" }),
        el("th", { text: "Archetype" }),
        el("th", { text: "Reactive Bulk PI Cost" }),
        el("th", { text: "Supervisory Bulk Cost" }),
        el("th", { text: "Supervisory Full Cost" }),
        el("th", { text: "Failover Guarded Cost" }),
      ])),
      el("tbody", {}, ces.map((c) => {
        const r = c.replay || {};
        return el("tr", {}, [
          el("td", { class: "mono xs", text: c.file }),
          el("td", {}, el("span", { class: "pill pill-amber", text: r.archetype || "counterexample" })),
          el("td", { class: "mono xs", text: `${fmt(r.reactive_bulk_pi_cost, 2)}${r.reactive_bulk_pi_collapsed ? " [COLLAPSE]" : ""}` }),
          el("td", { class: "mono xs", text: fmt(r.supervisory_bulk_only_cost, 3) }),
          el("td", { class: "mono xs", text: fmt(r.supervisory_full_combined_cost, 3) }),
          el("td", { class: "mono xs", text: `${fmt(r.failover_guarded_cost, 3)}${r.failover_tripped ? " [TRIP]" : ""}` }),
        ]);
      })),
    ]);

    // 3. Pump-Assist Cerebral Steal vs Hemolysis Pareto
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

    // 4. AR(1) k=2 vs k=3 Persistence Sweep (10,000 replicates)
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
        title: `AR(1) Confirmation Persistence (10,000 Replicates) — Null False-Alarm Rate (%) vs Autocorrelation ρ`,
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

    // 5. T39 4-World Handoff Comparison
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
      el("div", { class: "card" }, [
        el("h3", { text: "6 Mined Wave F Adversarial Counterexamples (Pure-Stdlib Verified Replays)", style: "margin-bottom:8px;" }),
        el("div", { class: "table-wrap" }, ceTbl),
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
    drawAr1();
    ctx.setExport({
      json: () => ({ multi_fault: s5.multi_fault_separation, counterexamples: ces, pump_assist_pareto: s5.pump_assist_pareto, ar1: s5.ar1_persistence_10k }),
      csvRows: () => ces.map((c) => ({ file: c.file, archetype: c.replay?.archetype, open_loop: c.replay?.open_loop_cost, reactive_pi: c.replay?.reactive_bulk_pi_cost, supervisory_full: c.replay?.supervisory_full_combined_cost, failover_guarded: c.replay?.failover_guarded_cost })),
    });
    ctx.setStatus("Studio 5 Closed-Loop Control: Full-combined supervisory control cuts 4-fault cost & avoids reactive PI collapse.");
  }

  root.append(ovineBanner, subBar, host);
  container.append(root);
  setView("ridge");

  return {
    applyPreset(id) {
      if (vBtns[id]) setView(id);
    },
  };
}
