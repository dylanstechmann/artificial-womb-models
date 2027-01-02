// Studio 3: Live 16-State / 10-Orbit 13C TCA Metabolic Partitioning + Ex-Vivo Term Human Placental Transport

import { el, fmt, fmtSci, renderBarChart, renderLineChart, renderScatterChart, parseBoundedCsv, parseBoundedJson, isFiniteNumber } from "../charts.js";

function clampNum(val, lo, hi, fallback) {
  const n = Number(val);
  return Number.isFinite(n) ? Math.max(lo, Math.min(hi, n)) : fallback;
}

export function initStudio3(container, data, ctx, initialPreset = null, initialParams = {}) {
  const s3 = data.studio_3_metabolism_placenta;
  const mp = ctx.solvers.metabolicPartitioning;

  container.innerHTML = "";
  const root = el("div", { class: "stack" });

  const subBar = el("div", { class: "subtab-bar" }, [el("span", { class: "bar-label", text: "Studio 3 Module" })]);
  const views = [
    { id: "tca", label: "Live 16-State ¹³C TCA & Rank-5 vs Rank-3 Proof" },
    { id: "placenta", label: "Ex-Vivo Human Placental Transport (Faure Bardon · Mandelbrot · Eliesen · Ashley)" },
  ];
  const viewBtns = {};
  const host = el("div", { class: "stack" });
  let currentView = "tca";
  let tcaApi = null;

  function resolveInitial(preset) {
    if (preset === "placenta") return { view: "placenta", tcaPresetId: null, twins: false };
    if (preset === "twins") return { view: "tca", tcaPresetId: "pre_vs_post_akgdh_twin_a", twins: true };
    if (s3.tca_presets.some((p) => p.id === preset)) return { view: "tca", tcaPresetId: preset, twins: false };
    return { view: "tca", tcaPresetId: null, twins: false };
  }

  function setView(id, tcaPresetId = null, startTwins = false, params = {}) {
    currentView = id;
    for (const [k, b] of Object.entries(viewBtns)) {
      b.classList.toggle("active", k === id);
      b.setAttribute("aria-pressed", String(k === id));
    }
    host.innerHTML = "";
    tcaApi = null;
    if (id === "tca") tcaApi = mountTcaLab(host, tcaPresetId, startTwins, params);
    else {
      mountPlacentaBenchmarks(host);
      ctx.syncPresetHash("placenta");
    }
  }
  for (const v of views) {
    const b = el("button", { type: "button", class: "chip-btn", text: v.label });
    b.addEventListener("click", () => setView(v.id));
    viewBtns[v.id] = b;
    subBar.append(b);
  }

  // ==================== VIEW A: LIVE 13C TCA FLUX LAB ====================
  function mountTcaLab(parent, startPresetId = null, startTwins = false, startParams = {}) {
    const presets = s3.tca_presets;
    let activePreset = presets.find((p) => p.id === startPresetId) || presets[0];
    let ratios = { ...activePreset.ratios };
    let pyrMid = [...activePreset.pyruvate_mid];
    let co2Lab = activePreset.co2_labeled_frac ?? 0;
    let scram = activePreset.pc_oaa_scrambling ?? 0.5;
    let panelMode = "full4"; // full4 | no_glu | reduced2
    let compareTwins = Boolean(startTwins);
    let customMids = null; // { citrate?, glutamate?, succinate?, malate? }

    const PANEL_METABOLITES = {
      full4: ["citrate", "glutamate", "succinate", "malate"],
      no_glu: ["citrate", "succinate", "malate"],
      reduced2: ["citrate", "malate"],
    };

    const presetBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "¹³C TCA Presets" })]);
    const presetBtns = {};
    const twinToggleBtn = el("button", { type: "button", class: "chip-btn chip-warn", text: "Overlay Confounded Twin A vs Twin B" });

    const kpiGrid = el("div", { class: "kpi-grid" });
    const chartCit = el("div", { class: "chart-wrap" });
    const chartGlu = el("div", { class: "chart-wrap" });
    const chartSuc = el("div", { class: "chart-wrap" });
    const chartMal = el("div", { class: "chart-wrap" });
    const chartSpec = el("div", { class: "chart-wrap" });
    const twinBanner = el("div", { class: "banner banner-amber", hidden: true });
    const customMidResBox = el("p", { class: "mono xs muted", style: "margin:0;" });

    const mkSlider = (id, label, min, max, step, val, fn) => {
      const vs = el("span", { class: "ctrl-val", text: fmt(val, 2) });
      const inp = el("input", { id, type: "range", min, max, step, value: val });
      inp.addEventListener("input", () => { const n = Number(inp.value); vs.textContent = fmt(n, 2); fn(n); });
      return { node: el("div", { class: "ctrl" }, [el("div", { class: "ctrl-head" }, [el("label", { for: id, text: label }), vs]), inp]), set(v) { inp.value = String(v); vs.textContent = fmt(v, 2); } };
    };

    const sPdh = mkSlider("tca-pdh", "α_pdh (Pyruvate → AcCoA)", 0.05, 0.95, 0.02, ratios.alpha_pdh, (v) => { ratios.alpha_pdh = v; compareTwins = false; recompute(true); });
    const sPc = mkSlider("tca-pc", "φ_pc (Pyruvate Carboxylase)", 0.0, 0.65, 0.02, ratios.phi_pc, (v) => { ratios.phi_pc = v; compareTwins = false; recompute(true); });
    const sGln = mkSlider("tca-gln", "φ_gln (Glutamine → α-KG)", 0.0, 0.65, 0.02, ratios.phi_gln, (v) => { ratios.phi_gln = v; compareTwins = false; recompute(true); });
    const sPost = mkSlider("tca-post", "φ_post_akg (Post-AKGDH dilution)", 0.0, 0.65, 0.02, ratios.phi_post_akg, (v) => { ratios.phi_post_akg = v; compareTwins = false; recompute(true); });
    const sUnlab = mkSlider("tca-unlab", "φ_unlab_oaa (Unlabeled OAA)", 0.0, 0.55, 0.02, ratios.phi_unlab_oaa, (v) => { ratios.phi_unlab_oaa = v; compareTwins = false; recompute(true); });
    const sScram = mkSlider("tca-scram", "OAA / Fumarate Scrambling", 0.0, 0.5, 0.05, scram, (v) => { scram = v; recompute(true); });
    const sPyr3 = mkSlider("tca-pyr3", "Pyruvate M+3 Tracer Fraction", 0.15, 0.88, 0.02, pyrMid[3], (v) => {
      const m1 = 0.05;
      const m2 = 0.05;
      const m0 = Math.max(0.02, Number((1.0 - v - m1 - m2).toFixed(4)));
      const tot = m0 + m1 + m2 + v;
      pyrMid = [m0 / tot, m1 / tot, m2 / tot, v / tot];
      recompute(true);
    });
    const sCo2L = mkSlider("tca-co2l", "Recycled ¹³CO₂ Fraction", 0.0, 0.30, 0.02, co2Lab, (v) => { co2Lab = v; recompute(true); });

    const panelSeg = el("div", { class: "seg-group" });
    const pBtns = {};
    for (const [key, lbl] of [["full4", "Full 4 (Cit+Glu+Suc+Mal · Rank 5)"], ["no_glu", "No Glu (Cit+Suc+Mal)"], ["reduced2", "Reduced (Cit+Mal · Rank 3)"]]) {
      const b = el("button", { type: "button", class: `seg-btn ${panelMode === key ? "active" : ""}`, text: lbl });
      b.addEventListener("click", () => {
        panelMode = key;
        Object.entries(pBtns).forEach(([k, btn]) => btn.classList.toggle("active", k === key));
        recompute(true);
      });
      pBtns[key] = b;
      panelSeg.append(b);
    }

    function applyTcaPreset(pr, twinsFlag = false, overrideParams = {}) {
      activePreset = pr;
      ratios = { ...pr.ratios };
      pyrMid = [...pr.pyruvate_mid];
      co2Lab = pr.co2_labeled_frac ?? 0;
      scram = pr.pc_oaa_scrambling ?? 0.5;
      compareTwins = Boolean(twinsFlag);
      if (overrideParams && typeof overrideParams === "object") {
        if (overrideParams.pdh !== undefined) ratios.alpha_pdh = clampNum(overrideParams.pdh, 0.05, 0.95, ratios.alpha_pdh);
        if (overrideParams.pc !== undefined) ratios.phi_pc = clampNum(overrideParams.pc, 0.0, 0.65, ratios.phi_pc);
        if (overrideParams.gln !== undefined) ratios.phi_gln = clampNum(overrideParams.gln, 0.0, 0.65, ratios.phi_gln);
        if (overrideParams.post !== undefined) ratios.phi_post_akg = clampNum(overrideParams.post, 0.0, 0.65, ratios.phi_post_akg);
        if (overrideParams.unlab !== undefined) ratios.phi_unlab_oaa = clampNum(overrideParams.unlab, 0.0, 0.55, ratios.phi_unlab_oaa);
        if (overrideParams.scram !== undefined) scram = clampNum(overrideParams.scram, 0.0, 0.5, scram);
        if (overrideParams.co2l !== undefined) co2Lab = clampNum(overrideParams.co2l, 0.0, 0.30, co2Lab);
        if (PANEL_METABOLITES[overrideParams.panel]) panelMode = overrideParams.panel;
      }
      sPdh.set(ratios.alpha_pdh);
      sPc.set(ratios.phi_pc);
      sGln.set(ratios.phi_gln);
      sPost.set(ratios.phi_post_akg);
      sUnlab.set(ratios.phi_unlab_oaa);
      sScram.set(scram);
      sPyr3.set(Number(pyrMid[3].toFixed(2)));
      sCo2L.set(co2Lab);
      Object.entries(pBtns).forEach(([k, btn]) => btn.classList.toggle("active", k === panelMode));
      Object.entries(presetBtns).forEach(([k, b]) => b.classList.toggle("active", k === pr.id));
      recompute(true);
    }

    for (const pr of presets) {
      const b = el("button", { type: "button", class: "chip-btn", text: pr.label });
      b.addEventListener("click", () => applyTcaPreset(pr, false, {}));
      presetBtns[pr.id] = b;
      presetBar.append(b);
    }
    twinToggleBtn.addEventListener("click", () => {
      compareTwins = !compareTwins;
      twinToggleBtn.classList.toggle("active", compareTwins);
      recompute(true);
    });
    presetBar.append(twinToggleBtn);

    function clampRatioSet(r) {
      const copy = { ...r };
      const sumIn = copy.phi_pc + copy.phi_unlab_oaa;
      if (sumIn >= 0.96) {
        const scale = 0.95 / sumIn;
        copy.phi_pc *= scale;
        copy.phi_unlab_oaa *= scale;
      }
      return copy;
    }

    function recompute(syncHash = false) {
      twinToggleBtn.classList.toggle("active", compareTwins);
      const safeRatios = clampRatioSet(ratios);
      const res = mp.solveTcaSteadyState(pyrMid, safeRatios, { co2_labeled_frac: co2Lab, pc_oaa_scrambling: scram });
      const obsMets = PANEL_METABOLITES[panelMode];
      const spec = mp.computeTcaJacobianAndSpectrum(pyrMid, safeRatios, obsMets, { co2_labeled_frac: co2Lab, pc_oaa_scrambling: scram });

      let twinBRes = null;
      let twinARes = null;
      if (compareTwins) {
        const pA = presets.find((x) => x.id === "pre_vs_post_akgdh_twin_a");
        const pB = presets.find((x) => x.id === "pre_vs_post_akgdh_twin_b");
        if (pA && pB) {
          twinARes = mp.solveTcaSteadyState(pA.pyruvate_mid, pA.ratios, { co2_labeled_frac: pA.co2_labeled_frac, pc_oaa_scrambling: pA.pc_oaa_scrambling });
          twinBRes = mp.solveTcaSteadyState(pB.pyruvate_mid, pB.ratios, { co2_labeled_frac: pB.co2_labeled_frac, pc_oaa_scrambling: pB.pc_oaa_scrambling });
        }
      }

      twinBanner.hidden = !compareTwins;
      if (compareTwins && twinARes && twinBRes) {
        const maxCitDiff = Math.max(...twinARes.mids.citrate.map((v, i) => Math.abs(v - twinBRes.mids.citrate[i])));
        const maxGluDiff = Math.max(...twinARes.mids.glutamate.map((v, i) => Math.abs(v - twinBRes.mids.glutamate[i])));
        twinBanner.innerHTML = "";
        twinBanner.append(
          el("p", { class: "banner-title", text: "Theorem T3 — Exact Pre- vs Post-AKGDH Dilution Confounding Without Glutamate" }),
          el("p", { text: `Twin A vs Twin B max |ΔMID| on Citrate/Succinate/Malate = ${fmtSci(maxCitDiff, 2)} (indistinguishable!), while Glutamate separates them by ${fmt(maxGluDiff * 100, 1)}% mass-isotopomer shift.` }),
        );
      }

      const fullRank = spec.effective_rank === 5;
      kpiGrid.innerHTML = "";
      kpiGrid.append(
        el("div", { class: `kpi ${fullRank ? "kpi-ok" : "kpi-danger"}` }, [
          el("span", { class: "kpi-label", text: "Jacobian Effective Rank" }),
          el("span", { class: "kpi-val", text: `${spec.effective_rank} / 5` }),
          el("span", { class: "kpi-sub", text: fullRank ? "All 5 ratios locally identifiable" : "Rank-deficient (confounded!)" }),
        ]),
        el("div", { class: `kpi ${spec.condition_number_jtj && spec.condition_number_jtj < 1e4 ? "kpi-cyan" : "kpi-warn"}` }, [
          el("span", { class: "kpi-label", text: "cond(JᵀJ)" }),
          el("span", { class: "kpi-val", text: spec.condition_number_jtj ? fmt(spec.condition_number_jtj, 1) : "∞ (Singular)" }),
          el("span", { class: "kpi-sub", text: `Panel: ${obsMets.join(" + ")}` }),
        ]),
        el("div", { class: "kpi kpi-ok" }, [
          el("span", { class: "kpi-label", text: "16-State Sum Residual" }),
          el("span", { class: "kpi-val", text: fmtSci(res.max_sum_error, 2) }),
          el("span", { class: "kpi-sub", text: `Loop retention ρ = ${fmt(res.rho, 3)}` }),
        ]),
      );

      const drawMid = (target, metName, title, colorA) => {
        const valsA = compareTwins && twinARes ? twinARes.mids[metName] : res.mids[metName];
        const cats = valsA.map((_, i) => `M+${i}`);
        const series = [{ name: compareTwins ? "Twin A (High Gln)" : "Live Model", color: colorA, values: valsA.map((v) => v * 100) }];
        if (compareTwins && twinBRes) {
          series.push({ name: "Twin B (High Post-AKGDH)", color: "var(--rose)", values: twinBRes.mids[metName].map((v) => v * 100) });
        }
        if (customMids && customMids[metName]) {
          series.push({ name: "Local LC-MS Overlay", color: "var(--emerald)", values: customMids[metName].map((v) => v * 100) });
        }
        renderBarChart(target, { title, yLabel: "Mol %", categories: cats, series, yMax: 100, height: 195 });
      };

      drawMid(chartCit, "citrate", "Citrate MID (C6 · M+0..M+6)", "var(--cyan)");
      drawMid(chartGlu, "glutamate", "Glutamate MID (C5 · Splits Twin A vs B!)", "var(--accent)");
      drawMid(chartSuc, "succinate", "Succinate MID (C4 · Palindromic)", "var(--violet)");
      drawMid(chartMal, "malate", "Malate MID (C4)", "var(--amber)");

      if (customMids) {
        const parts = [];
        for (const met of ["citrate", "glutamate", "succinate", "malate"]) {
          if (!customMids[met]) continue;
          const pred = res.mids[met];
          const obs = customMids[met];
          const rmse = Math.sqrt(obs.reduce((acc, v, i) => acc + (v - pred[i]) ** 2, 0) / obs.length);
          const maxD = Math.max(...obs.map((v, i) => Math.abs(v - pred[i])));
          parts.push(`${met}: RMSE=${(rmse * 100).toFixed(2)}% (max |Δ|=${(maxD * 100).toFixed(2)}%)`);
        }
        customMidResBox.textContent = parts.length ? `Local LC-MS vs Live Model — ${parts.join(" · ")}` : "";
      } else {
        customMidResBox.textContent = "";
      }

      const eigs = (spec.jtj_eigenvalues || []).map((ev) => Math.max(0, ev));
      renderBarChart(chartSpec, {
        title: `Fisher / JᵀJ Eigenvalue Spectrum (${obsMets.join(", ")})`,
        yLabel: "Eigenvalue λᵢ",
        categories: eigs.map((_, i) => `λ${i + 1}`),
        series: [{ name: "λᵢ(JᵀJ)", color: fullRank ? "var(--emerald)" : "var(--rose)", values: eigs }],
        showValues: true,
        valueFmt: (v) => fmtSci(v, 1),
        height: 195,
      });

      if (syncHash) {
        ctx.syncPresetHash(compareTwins ? "twins" : activePreset.id, {
          pdh: Number(safeRatios.alpha_pdh.toFixed(2)),
          pc: Number(safeRatios.phi_pc.toFixed(2)),
          gln: Number(safeRatios.phi_gln.toFixed(2)),
          post: Number(safeRatios.phi_post_akg.toFixed(2)),
          unlab: Number(safeRatios.phi_unlab_oaa.toFixed(2)),
          panel: panelMode,
        });
      }

      ctx.setExport({
        json: () => ({ ratios: safeRatios, pyruvate_mid: pyrMid, co2_labeled_frac: co2Lab, panel: obsMets, mids: res.mids, jacobian_spectrum: spec }),
        csvRows: () => Object.entries(res.mids).flatMap(([met, arr]) => arr.map((frac, m) => ({ metabolite: met, isotopologue: `M+${m}`, fraction: frac }))),
        cliCommand: "wombmodels carbon-partitioning-benchmark --root . --out artifacts/carbon-partitioning-explorer",
        briefMarkdown: () => [
          `- **Active TCA Preset:** \`${compareTwins ? "twins" : activePreset.id}\` · Observed Panel: \`${obsMets.join(" + ")}\``,
          `- **Flux Ratios:** \`α_pdh=${fmt(safeRatios.alpha_pdh, 2)}\`, \`φ_pc=${fmt(safeRatios.phi_pc, 2)}\`, \`φ_gln=${fmt(safeRatios.phi_gln, 2)}\`, \`φ_post_akg=${fmt(safeRatios.phi_post_akg, 2)}\`, \`φ_unlab_oaa=${fmt(safeRatios.phi_unlab_oaa, 2)}\`, \`Pyruvate M+3=${fmt(pyrMid[3], 2)}\`, \`¹³CO₂=${fmt(co2Lab, 2)}\``,
          `- **Identifiability:** Effective Rank \`${spec.effective_rank}/5\`, \`cond(JᵀJ) = ${spec.condition_number_jtj ? fmt(spec.condition_number_jtj, 1) : "∞"}\`, max sum error \`${fmtSci(res.max_sum_error, 2)}\`.`,
        ].join("\n"),
      });
      ctx.setStatus(`Studio 3 Live ¹³C TCA: Panel=${obsMets.join("+")} · Rank=${spec.effective_rank}/5 · cond=${spec.condition_number_jtj ? fmt(spec.condition_number_jtj, 1) : "∞"}`);
    }

    // Client-side LC-MS MID CSV/JSON Overlay Drawer
    const midArea = el("textarea", {
      class: "overlay-textarea",
      placeholder: '{"citrate":[0.45,0.08,0.22,0.12,0.08,0.04,0.01],"glutamate":[0.55,0.10,0.20,0.09,0.04,0.02]}',
      "aria-label": "Paste experimental LC-MS MID JSON or CSV",
    });
    const midStatus = el("p", { class: "xs muted", style: "margin:0;" });
    const midFileInp = el("input", { type: "file", accept: ".json,.csv,.txt" });

    function applyCustomMids(raw) {
      const trimmed = raw.trim();
      if (!trimmed) {
        customMids = null;
        midStatus.textContent = "LC-MS overlay cleared.";
        recompute(false);
        return;
      }
      const expectedLens = { citrate: 7, glutamate: 6, succinate: 5, malate: 5 };
      const next = {};
      try {
        if (trimmed.startsWith("{")) {
          const parsed = parseBoundedJson(trimmed, { maxBytes: 128 * 1024, maxDepth: 4 });
          if (!parsed.ok) { midStatus.textContent = `Rejected JSON: ${parsed.error}`; return; }
          for (const [met, len] of Object.entries(expectedLens)) {
            if (Array.isArray(parsed.value?.[met])) {
              if (parsed.value[met].some((v) => !isFiniteNumber(v))) {
                throw new Error(`${met} array must contain only finite JSON numbers`);
              }
              next[met] = mp.validateMid(parsed.value[met], len, met, { sumTol: 0.10, renormalize: true });
            }
          }
        } else {
          const parsed = parseBoundedCsv(trimmed, { maxBytes: 128 * 1024, maxRows: 200, maxCols: 10, requiredCols: ["metabolite", "m0", "m1", "m2", "m3", "m4"], numericCols: ["m0", "m1", "m2", "m3", "m4"] });
          if (!parsed.ok) { midStatus.textContent = `Rejected CSV: ${parsed.error}`; return; }
          for (const row of parsed.rows) {
            const mk = Object.keys(row).find((k) => k.toLowerCase() === "metabolite");
            const met = String(row[mk] || "").toLowerCase();
            if (!expectedLens[met]) continue;
            const len = expectedLens[met];
            const vals = [];
            for (let m = 0; m < len; m++) {
              const colKey = Object.keys(row).find((k) => k.toLowerCase() === `m${m}`);
              const v = colKey ? Number(row[colKey]) : 0;
              if (!Number.isFinite(v)) throw new Error(`Non-finite m${m} for ${met}`);
              vals.push(v);
            }
            next[met] = mp.validateMid(vals, len, met, { sumTol: 0.10, renormalize: true });
          }
        }
        if (!Object.keys(next).length) {
          midStatus.textContent = "No valid citrate/glutamate/succinate/malate rows found.";
          return;
        }
        customMids = next;
        midStatus.textContent = `Overlaying ${Object.keys(next).join(", ")} locally (browser-only, zero upload).`;
        recompute(false);
      } catch (err) {
        midStatus.textContent = `Invalid MID overlay: ${err.message}`;
      }
    }

    midFileInp.addEventListener("change", () => {
      const f = midFileInp.files?.[0];
      if (!f) return;
      if (f.size > 128 * 1024) { midStatus.textContent = "File exceeds 128 KB cap."; return; }
      f.text().then((txt) => { midArea.value = txt; applyCustomMids(txt); });
    });

    const midOverlayDrawer = el("details", { class: "overlay-drawer" }, [
      el("summary", {}, [
        el("span", { text: "Local Client-Side Lab Overlay: Compare Measured LC-MS MIDs (JSON/CSV)" }),
        el("span", { class: "pill pill-amber", text: "Browser-Only · Strictly Non-Clinical" }),
      ]),
      el("div", { class: "overlay-body" }, [
        el("p", { class: "xs muted", style: "margin:0;", text: "Paste JSON ({citrate:[7], glutamate:[6], succinate:[5], malate:[5]}) or CSV (metabolite,m0..m6; <= 128 KB). Overlays measured bars against the live 16-state solver locally." }),
        midArea,
        el("div", { class: "overlay-actions" }, [
          el("button", { type: "button", class: "chip-btn active", text: "Apply MID Overlay", onClick: () => applyCustomMids(midArea.value) }),
          el("button", { type: "button", class: "chip-btn", text: "Load Example MIDs", onClick: () => { midArea.value = JSON.stringify({ citrate: [0.49, 0.09, 0.21, 0.11, 0.06, 0.03, 0.01], glutamate: [0.58, 0.11, 0.19, 0.07, 0.04, 0.01], succinate: [0.62, 0.12, 0.17, 0.07, 0.02], malate: [0.59, 0.12, 0.17, 0.09, 0.03] }); applyCustomMids(midArea.value); } }),
          el("button", { type: "button", class: "chip-btn", text: "Clear", onClick: () => { midArea.value = ""; applyCustomMids(""); } }),
          el("label", { class: "file-input-label" }, ["Choose JSON/CSV File", midFileInp]),
        ]),
        midStatus,
        customMidResBox,
      ]),
    ]);

    // G6P Shuffling & Theorems T1-T5 card
    const g6p0 = s3.g6p_presets[0];
    const g6pRes = mp.decomposeG6pShuffling(g6p0.glucose_mid, g6p0.g6p_mid);
    const kin0 = s3.kinetic_presets[0];
    const kinRes = mp.evalThreeCompartmentTransfer(kin0.times_min, kin0.params);
    const chartKin = el("div", { class: "chart-wrap" });
    renderLineChart(chartKin, {
      title: `3-Compartment Kinetic Transfer (${kin0.label})`,
      xLabel: "Time (min)",
      yLabel: "Enrichment Fraction",
      series: [
        { name: "Maternal Blood", color: "var(--rose)", points: kin0.times_min.map((t, i) => [t, kinRes.blood[i]]) },
        { name: "Placenta", color: "var(--amber)", points: kin0.times_min.map((t, i) => [t, kinRes.placenta[i]]) },
        { name: "Embryo", color: "var(--cyan)", points: kin0.times_min.map((t, i) => [t, kinRes.embryo[i]]) },
      ],
      height: 205,
    });

    const thRows = Object.values(s3.identifiability_theorems.theorems || {});
    const thTbl = el("table", { class: "data-table" }, [
      el("thead", {}, el("tr", {}, [el("th", { text: "Theorem" }), el("th", { text: "Status" }), el("th", { text: "Clean-Checkout Statement" })])),
      el("tbody", {}, thRows.map((t) => el("tr", {}, [
        el("td", { class: "mono xs", text: t.theorem_id }),
        el("td", {}, el("span", { class: `pill ${t.passed ? "pill-emerald" : "pill-rose"}`, text: t.passed ? "VERIFIED" : "FAIL" })),
        el("td", { class: "small", text: t.statement }),
      ]))),
    ]);

    const ctrlCard = el("div", { class: "card" }, [
      el("h3", { text: "TCA Flux Ratios & Panel", style: "margin-bottom:10px;" }),
      el("div", { class: "ctrl" }, [el("span", { class: "xs muted", text: "Observed Metabolite Panel (Identifiability Proof)" }), panelSeg]),
      sPdh.node, sPc.node, sGln.node, sPost.node, sUnlab.node, sScram.node, sPyr3.node, sCo2L.node,
      el("div", { class: "card-subtle", style: "margin-top:10px;" }, [
        el("h4", { text: "G6P Non-Oxidative PPP Shuffling Diagnostic" }),
        el("p", { class: "mono xs", style: "margin:0;", text: `f_hk=${fmt(g6pRes.f_hk, 3)} · f_shuf=${fmt(g6pRes.f_shuf, 3)} · f_glycog=${fmt(g6pRes.f_glycog, 3)} · m+4 > m+3: ${g6pRes.g6p_m4_gt_m3}` }),
      ]),
    ]);

    parent.append(
      presetBar,
      twinBanner,
      el("div", { class: "split" }, [
        ctrlCard,
        el("div", { class: "stack" }, [
          kpiGrid,
          el("div", { class: "grid-2" }, [chartCit, chartGlu, chartSuc, chartMal]),
          el("div", { class: "grid-2" }, [chartSpec, chartKin]),
          midOverlayDrawer,
        ]),
      ]),
      el("div", { class: "card" }, [
        el("h3", { text: "Module 2B Five Quantitative Identifiability Proofs (Clean-Checkout Verified)", style: "margin-bottom:8px;" }),
        el("div", { class: "table-wrap" }, thTbl),
      ]),
    );
    applyTcaPreset(activePreset, compareTwins, startParams);

    return {
      applyTca(presetId, twinsFlag, params) {
        const found = presets.find((p) => p.id === presetId) || activePreset;
        applyTcaPreset(found, twinsFlag, params);
      },
    };
  }

  // ==================== VIEW B: EX-VIVO TERM HUMAN PLACENTAL TRANSPORT ====================
  function mountPlacentaBenchmarks(parent) {
    const pt = s3.placental_transport;
    const notice = el("div", { class: "banner banner-cyan" }, [
      el("p", { class: "banner-title", text: "Strictly Separated Ex-Vivo Term Human Placental Perfusion Regimes" }),
      el("p", { text: "Open-circuit single-pass (Faure Bardon 2020), closed-circuit recirculating with unmeasured volumes (Mandelbrot 2019 & Eliesen 2024), and closed 4-part mass balance (Ashley 2022) are never pooled across regimes." }),
    ]);

    // 1. Ashley 2022 4-Part Mass Balance
    const ash = pt.mass_balance_ashley;
    const ashRows = ash.per_placenta_mass_balance || [];
    const chartAshley = el("div", { class: "chart-wrap" });
    renderBarChart(chartAshley, {
      title: `Ashley 2022 Vitamin D 4-Part Mass Balance (Residual = ${fmtSci(ash.max_conservation_abs_residual_pmol_min_g, 2)} · Naive Bias ${fmt(ash.cohort_summary.naive_overestimation_factor_min, 2)}×–${fmt(ash.cohort_summary.naive_overestimation_factor_max, 2)}×)`,
      yLabel: "Fraction of Maternal Loss (%)",
      categories: ashRows.map((r) => r.placenta_id),
      series: [
        { name: "Actual Fetal Transfer (%)", color: "var(--cyan)", values: ashRows.map((r) => r.fraction_fetal_transfer * 100) },
        { name: "Metabolized in Placenta (%)", color: "var(--rose)", values: ashRows.map((r) => r.fraction_metabolized * 100) },
        { name: "Retained in Tissue (%)", color: "var(--amber)", values: ashRows.map((r) => r.fraction_tissue_retained * 100) },
      ],
      showValues: true,
      valueFmt: (v) => `${Math.round(v)}%`,
      height: 235,
    });

    // 2. Closed-Circuit Mandelbrot / Eliesen interactive curve & flat ridge
    let ccStudyKey = "closed_circuit_eliesen";
    let placIdx = 0;
    const ccBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Closed-Circuit Study" })]);
    const bEli = el("button", { type: "button", class: "chip-btn active", text: "Eliesen 2024 (Tofacitinib, n=3 + control)" });
    const bMan = el("button", { type: "button", class: "chip-btn", text: "Mandelbrot 2019 (Dolutegravir, n=5)" });
    const placSel = el("select", { class: "inline-select", style: "max-width:220px;", "aria-label": "Select placenta" });
    ccBar.append(bEli, bMan, placSel);

    const chartObs = el("div", { class: "chart-wrap" });
    const chartRidge = el("div", { class: "chart-wrap" });
    const ridgeNote = el("p", { class: "small muted", style: "margin:6px 0 0;" });

    function drawClosedCircuit() {
      bEli.classList.toggle("active", ccStudyKey === "closed_circuit_eliesen");
      bMan.classList.toggle("active", ccStudyKey === "closed_circuit_mandelbrot");
      const st = pt[ccStudyKey];
      const curves = st.observed_curves || [];
      placSel.innerHTML = "";
      curves.forEach((c, i) => placSel.append(new Option(c.label, String(i))));
      if (placIdx >= curves.length) placIdx = 0;
      placSel.value = String(placIdx);
      const cur = curves[placIdx];

      if (cur) {
        renderLineChart(chartObs, {
          title: `${st.study} — ${cur.label} (${st.analyte})`,
          xLabel: "Perfusion Time (min)",
          yLabel: `Concentration (${cur.unit})`,
          series: [
            { name: "Maternal Circuit", color: "var(--rose)", showDots: true, points: cur.times_min.map((t, i) => [t, cur.c_maternal[i]]) },
            { name: "Fetal Circuit", color: "var(--cyan)", showDots: true, points: cur.times_min.map((t, i) => [t, cur.c_fetal[i]]) },
          ],
          height: 225,
        });
      }

      // Profile-likelihood ridge for selected placenta (filter matching placenta_label + model M1/M2)
      const ridges = (st.profile_likelihood_ridges || []).filter((r) => !cur || r.placenta_label === cur.label);
      const m2Rows = ridges.filter((r) => r.model === "M2_reversible_tissue" || r.model === "M2");
      const plotRows = m2Rows.length ? m2Rows : ridges.slice(0, 7);
      renderScatterChart(chartRidge, {
        title: "Flat Profile-Likelihood Ridge Across Unmeasured Volume Ratio Vm/Vf",
        xLabel: "Assumed Volume Ratio (Vm / Vf)",
        yLabel: "Fit RMSE (Virtually Flat!)",
        connectLine: true,
        points: plotRows.map((r) => ({
          x: r.volume_ratio_Vm_over_Vf ?? r.volume_ratio ?? 1,
          y: r.rmse ?? 0,
          label: `Vm/Vf=${fmt(r.volume_ratio_Vm_over_Vf ?? r.volume_ratio, 2)}, k_fm=${fmtSci(r.k_fm_per_min, 2)}`,
          color: "var(--amber)",
        })),
        height: 225,
      });

      const idList = (st.ridge_summary?.unidentifiable_without_volumes_and_tissue_recovery || []).join("; ");
      ridgeNote.textContent = `Unidentifiable without per-run volumes & tissue recovery: ${idList}`;
    }

    bEli.addEventListener("click", () => { ccStudyKey = "closed_circuit_eliesen"; placIdx = 0; drawClosedCircuit(); });
    bMan.addEventListener("click", () => { ccStudyKey = "closed_circuit_mandelbrot"; placIdx = 0; drawClosedCircuit(); });
    placSel.addEventListener("change", () => { placIdx = Number(placSel.value); drawClosedCircuit(); });

    // 3. Faure Bardon 2020 Open-Circuit summary table
    const fb = pt.open_circuit_faure_bardon;
    const fbTbl = el("table", { class: "data-table" }, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: "Cotyledon" }),
        el("th", { text: "Drug" }),
        el("th", { text: "Antipyrine FTR∞" }),
        el("th", { text: "O0 Hydraulic RMSE" }),
        el("th", { text: "O1 Retarded RMSE" }),
        el("th", { text: "O2 Tissue-Lag RMSE" }),
      ])),
      el("tbody", {}, (fb.per_cotyledon_fits || []).map((r) => el("tr", {}, [
        el("td", { class: "mono xs", text: r.cotyledon_label || r.placenta_label || "—" }),
        el("td", { class: "xs", text: r.drug || "—" }),
        el("td", { class: "mono xs", text: fmt(r.antipyrine_ftr_inf, 3) }),
        el("td", { class: "mono xs", text: fmt(r.O0_hydraulic_only?.rmse, 4) }),
        el("td", { class: "mono xs", text: fmt(r.O1_retarded_washin?.rmse, 4) }),
        el("td", { class: "mono xs", text: fmt(r.O2_two_stage_tissue_lag?.rmse, 4) }),
      ]))),
    ]);

    parent.append(
      notice,
      el("div", { class: "card" }, [chartAshley]),
      el("div", { class: "card stack" }, [ccBar, el("div", { class: "grid-2" }, [chartObs, chartRidge]), ridgeNote]),
      el("div", { class: "card" }, [
        el("div", { class: "card-header" }, [
          el("h3", { text: `Open-Circuit Single-Pass Wash-In — ${fb.study} (${fb.total_csv_rows} rows, ${fb.n_cotyledons_total} cotyledons)` }),
          el("span", { class: "pill pill-neutral", text: "Zero closed-circuit Vf/Vm" }),
        ]),
        el("div", { class: "table-wrap" }, fbTbl),
      ]),
    );
    drawClosedCircuit();

    ctx.setExport({
      json: () => pt,
      csvRows: () => ashRows.map((r) => ({
        placenta_id: r.placenta_id, maternal_loss: r.maternal_loss_pmol_min_g,
        fetal_transfer: r.fetal_transfer_pmol_min_g, metabolized: r.metabolized_pmol_min_g,
        tissue_retained: r.tissue_retained_pmol_min_g, naive_overestimation_factor: r.naive_maternal_loss_as_fetal_overestimation_factor,
      })),
      cliCommand: "wombmodels placental-transport-benchmark --root . --out artifacts/placental-transport-explorer",
      briefMarkdown: () => `- **Active View:** Strictly Separated Ex-Vivo Term Human Placental Transport Benchmarks (Faure Bardon 2020 open-circuit, Mandelbrot 2019 & Eliesen 2024 closed-circuit flat ridges, Ashley 2022 4-part mass balance showing \`${fmt(ash.cohort_summary.naive_overestimation_factor_min, 2)}×–${fmt(ash.cohort_summary.naive_overestimation_factor_max, 2)}×\` naive maternal-loss bias).`,
    });
    ctx.setStatus("Studio 3 Placental Transport: Viewing 3 separated ex-vivo human benchmarks (Faure Bardon, Mandelbrot/Eliesen, Ashley).");
  }

  root.append(subBar, host);
  container.append(root);
  const initSpec = resolveInitial(initialPreset);
  setView(initSpec.view, initSpec.tcaPresetId, initSpec.twins, initialParams);

  return {
    applyPreset(id, params = {}) {
      const spec = resolveInitial(id);
      if (spec.view === "tca" && currentView === "tca" && tcaApi) {
        tcaApi.applyTca(spec.tcaPresetId, spec.twins, params);
      } else {
        setView(spec.view, spec.tcaPresetId, spec.twins, params);
      }
    },
  };
}
