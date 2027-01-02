// Studio 6: Interactive 3D Trajectory Inspector (Upgraded Zero-Dep SVG Viewer + Client-Side CSV/JSON Inspector)
// Strictly segregates Synthetic Dimensional Ovine Twins (T36-T39) from Artificial Dimensionless Fixtures (T21, T29, T32-T35).

import { el, mountTrajectory3D, parseBoundedCsv, parseBoundedJson, isFiniteNumber } from "../charts.js";

const BUNDLE_CLI_HINT = {
  T36_ovine_partial_support: "wombmodels ovine-partial-support-model --config examples/ovine_partial_support_fixture.json --out artifacts/t36-explorer",
  T37_ovine_support_extensions: "wombmodels ovine-support-extensions-model --config examples/ovine_support_extensions_fixture.json --out artifacts/t37-explorer",
  T38_ovine_observability: "wombmodels ovine-observability-model --config examples/ovine_observability_fixture.json --out artifacts/t38-explorer",
  T39_ovine_handoff_compatibility: "wombmodels ovine-handoff-compatibility-model --config examples/ovine_handoff_compatibility_fixture.json --out artifacts/t39-explorer",
  T21_whole_path_twin: "wombmodels whole-path-twin --config examples/whole_path_twin_fixture.json --out artifacts/t21-explorer",
  T29_common_cause_fault: "wombmodels common-cause-fault-model --config examples/common_cause_fault_fixture.json --out artifacts/t29-explorer",
  T32_station_observability: "wombmodels station-observability-model --config examples/station_observability_fixture.json --out artifacts/t32-explorer",
  T33_cue_divergence: "wombmodels cue-divergence-model --config examples/cue_divergence_fixture.json --out artifacts/t33-explorer",
  T34_mechanical_cue: "wombmodels mechanical-cue-model --config examples/mechanical_cue_fixture.json --out artifacts/t34-explorer",
  T35_shunt_redistribution: "wombmodels shunt-redistribution-model --config examples/shunt_redistribution_fixture.json --out artifacts/t35-explorer",
};

export function initStudio6(container, data, ctx, initialPreset = null) {
  const s6 = data.studio_6_trajectory_3d;
  container.innerHTML = "";
  const root = el("div", { class: "stack" });

  let regime = "dimensional"; // dimensional | dimensionless
  let activeId = s6.dimensional_bundles[0]?.id || "";
  let customLocalBundle = null;

  const regimeBar = el("div", { class: "subtab-bar" }, [
    el("span", { class: "bar-label", text: "Strictly Segregated Unit Regime" }),
  ]);
  const bDim = el("button", { type: "button", class: "chip-btn chip-warn active", text: `Synthetic Dimensional Ovis aries Twins (${s6.dimensional_bundles.length}: T36–T39)` });
  const bLess = el("button", { type: "button", class: "chip-btn", text: `Artificial Dimensionless Fixtures (${s6.dimensionless_bundles.length}: T21, T29, T32–T35)` });
  regimeBar.append(bDim, bLess);

  const noticeBox = el("div", { class: "banner banner-amber" });
  const bundleBar = el("div", { class: "preset-bar" });
  const viewerCard = el("div", { class: "card stack" });
  const viewerHeader = el("div", { class: "card-header" });
  const viewerHost = el("div");
  viewerCard.append(viewerHeader, viewerHost);

  function bundlesForRegime() {
    return regime === "dimensional" ? s6.dimensional_bundles : s6.dimensionless_bundles;
  }

  function renderBundlePickerAndViewer() {
    bDim.classList.toggle("active", regime === "dimensional");
    bLess.classList.toggle("active", regime === "dimensionless");
    bDim.setAttribute("aria-pressed", String(regime === "dimensional"));
    bLess.setAttribute("aria-pressed", String(regime === "dimensionless"));

    noticeBox.className = `banner ${regime === "dimensional" ? "banner-amber" : "banner-cyan"}`;
    noticeBox.innerHTML = "";
    noticeBox.append(
      el("p", { class: "banner-title" }, [
        el("span", { class: `pill ${regime === "dimensional" ? "pill-amber" : "pill-cyan"}`, text: regime === "dimensional" ? "DIMENSIONAL CONDITIONING UNITS" : "UNITLESS DIMENSIONLESS FIXTURE" }),
        regime === "dimensional" ? "Synthetic Ovis aries Partial-Support & Handoff Twins" : "Artificial Dimensionless Software Counterexamples",
      ]),
      el("p", { text: regime === "dimensional" ? s6.notice_dimensional : s6.notice_dimensionless }),
    );

    const list = bundlesForRegime();
    if (!list.some((b) => b.id === activeId)) {
      activeId = list[0]?.id || "";
    }

    bundleBar.innerHTML = "";
    bundleBar.append(el("span", { class: "bar-label", text: "Curated Bundle" }));
    for (const b of list) {
      const btn = el("button", {
        type: "button",
        class: `chip-btn ${b.id === activeId ? "active" : ""}`,
        text: b.title,
      });
      btn.addEventListener("click", () => {
        customLocalBundle = null;
        activeId = b.id;
        renderBundlePickerAndViewer();
      });
      bundleBar.append(btn);
    }

    const bundle = customLocalBundle || list.find((b) => b.id === activeId) || list[0];
    if (!bundle) return;

    viewerHeader.innerHTML = "";
    viewerHeader.append(
      el("div", {}, [
        el("h3", { text: bundle.title }),
        el("p", { class: "small muted", style: "margin:4px 0 0;", text: bundle.subtitle }),
      ]),
      el("div", { class: "scope-badges" }, [
        customLocalBundle ? el("span", { class: "pill pill-rose", text: "LOCAL CLIENT-SIDE FILE · UNVERIFIED / NON-CLINICAL" }) : null,
        el("span", { class: "pill pill-neutral", text: `${bundle.series.length} trace${bundle.series.length === 1 ? "" : "s"}` }),
        el("span", { class: "pill pill-neutral", text: `${bundle.axes.length} observables` }),
        el("span", { class: `pill ${bundle.dimensional ? "pill-amber" : "pill-cyan"}`, text: bundle.species }),
      ]),
    );

    mountTrajectory3D(viewerHost, bundle);
    if (!customLocalBundle) ctx.syncPresetHash(bundle.id);

    ctx.setExport({
      json: () => bundle,
      csvRows: () => bundle.series.flatMap((s) =>
        s.points.map((pt, idx) => {
          const row = { bundle: bundle.id, trace: s.name, sample: idx + 1 };
          bundle.axes.forEach((ax, k) => { row[ax] = pt[k]; });
          return row;
        })
      ),
      cliCommand: BUNDLE_CLI_HINT[bundle.id] || "wombmodels visualize-twin --bundle artifacts/<bundle> --out artifacts/view-3d",
      briefMarkdown: () => `- **Active 3D Trajectory Bundle:** \`${bundle.id}\` (${bundle.title}; \`${bundle.series.length}\` traces × \`${bundle.axes.length}\` observables; \`species = ${bundle.species}\`; \`dimensional = ${bundle.dimensional}\`).`,
    });
    ctx.setStatus(`Studio 6 3D Viewer: ${bundle.title} (${bundle.series.length} traces × ${bundle.axes.length} axes).`);
  }

  // Client-side local trajectory CSV / JSON inspector drawer
  const csvArea = el("textarea", {
    class: "overlay-textarea",
    placeholder: "trace,time_s,pressure_mmHg,flow_mL_min,po2_mmHg\nrun_A,0,28.0,65.0,19.2\nrun_A,10,29.5,66.2,34.5\nrun_A,20,30.1,66.5,48.0",
    "aria-label": "Paste local trajectory CSV (>= 3 numeric columns) or bundle JSON",
  });
  const localMsg = el("p", { class: "xs muted", style: "margin:0;" });
  const localFileInp = el("input", { type: "file", accept: ".csv,.json,.txt" });

  function parseLocalTrajectory(raw) {
    const trimmed = raw.trim();
    if (!trimmed) {
      customLocalBundle = null;
      localMsg.textContent = "Returned to curated repository bundles.";
      renderBundlePickerAndViewer();
      return;
    }
    if (trimmed.startsWith("{")) {
      const parsed = parseBoundedJson(trimmed, { maxBytes: 256 * 1024, maxDepth: 6 });
      if (!parsed.ok) { localMsg.textContent = `Rejected JSON: ${parsed.error}`; return; }
      const obj = parsed.value;
      if (!Array.isArray(obj?.axes) || obj.axes.length < 3 || !Array.isArray(obj?.series) || !obj.series.length) {
        localMsg.textContent = "JSON bundle must contain axes (>=3 strings) and non-empty series ([{ name, points }]).";
        return;
      }
      const nAx = obj.axes.length;
      const cleanSeries = [];
      for (const s of obj.series.slice(0, 12)) {
        if (!Array.isArray(s?.points) || !s.points.length) continue;
        const pts = [];
        for (const pt of s.points.slice(0, 1500)) {
          if (!Array.isArray(pt) || pt.length !== nAx || pt.some((v) => !isFiniteNumber(v))) {
            localMsg.textContent = "Every series point must be a finite JSON number array matching axes length.";
            return;
          }
          pts.push([...pt]);
        }
        cleanSeries.push({ name: String(s.name || `trace_${cleanSeries.length + 1}`).slice(0, 48), points: pts });
      }
      if (!cleanSeries.length) { localMsg.textContent = "No valid numeric traces found in JSON."; return; }
      customLocalBundle = {
        id: "local_client_bundle",
        title: String(obj.title || "Local Client-Side Trajectory Bundle").slice(0, 80),
        subtitle: "Loaded strictly in your browser (zero upload, unverified local file, strictly non-clinical).",
        dimensional: Boolean(obj.dimensional),
        species: "local_unverified_overlay",
        axes: obj.axes.map((a) => String(a).slice(0, 40)),
        default_axes: obj.axes.slice(0, 3).map((a) => String(a).slice(0, 40)),
        series: cleanSeries,
      };
      localMsg.textContent = `Loaded local JSON trajectory (${cleanSeries.length} traces × ${nAx} axes; browser-only).`;
      renderBundlePickerAndViewer();
      return;
    }

    const parsed = parseBoundedCsv(trimmed, { maxBytes: 256 * 1024, maxRows: 1500, maxCols: 24 });
    if (!parsed.ok) { localMsg.textContent = `Rejected CSV: ${parsed.error}`; return; }
    const traceCol = parsed.headers.find((h) => ["trace", "series", "variant", "world", "run"].includes(h.toLowerCase()));
    const numericCols = parsed.headers.filter((h) => h !== traceCol && parsed.rows.every((r) => r[h] !== "" && Number.isFinite(Number(r[h]))));
    if (numericCols.length < 3) {
      localMsg.textContent = `Need at least 3 numeric columns for 3D plotting (found ${numericCols.length}).`;
      return;
    }
    const grouped = new Map();
    for (const r of parsed.rows) {
      const tName = traceCol ? String(r[traceCol] || "trace_1").slice(0, 48) : "local_trace";
      if (!grouped.has(tName)) {
        if (grouped.size >= 12) { localMsg.textContent = "Exceeded 12-trace client-side limit."; return; }
        grouped.set(tName, []);
      }
      grouped.get(tName).push(numericCols.map((c) => Number(r[c])));
    }
    customLocalBundle = {
      id: "local_client_csv",
      title: "Local Client-Side CSV Trajectory",
      subtitle: "Loaded strictly in your browser (zero upload, unverified local CSV, strictly non-clinical).",
      dimensional: false,
      species: "local_unverified_overlay",
      axes: numericCols.map((c) => c.slice(0, 40)),
      default_axes: numericCols.slice(0, 3).map((c) => c.slice(0, 40)),
      series: Array.from(grouped.entries()).map(([name, points]) => ({ name, points })),
    };
    localMsg.textContent = `Loaded local CSV (${grouped.size} trace(s) × ${parsed.rows.length} rows × ${numericCols.length} numeric axes; browser-only).`;
    renderBundlePickerAndViewer();
  }

  localFileInp.addEventListener("change", () => {
    const f = localFileInp.files?.[0];
    if (!f) return;
    if (f.size > 256 * 1024) { localMsg.textContent = "File exceeds 256 KB client-side cap."; return; }
    f.text().then((txt) => { csvArea.value = txt; parseLocalTrajectory(txt); });
  });

  const localDrawer = el("details", { class: "overlay-drawer" }, [
    el("summary", {}, [
      el("span", { text: "Local Client-Side Inspector: Load Custom Trajectory CSV or Bundle JSON into 3D Viewer" }),
      el("span", { class: "pill pill-amber", text: "Browser-Only · Strictly Non-Clinical" }),
    ]),
    el("div", { class: "overlay-body" }, [
      el("p", { class: "xs muted", style: "margin:0;", text: "Paste or drop a trajectory CSV (>= 3 numeric columns, optional trace column; <= 256 KB, <= 1,500 rows) or JSON bundle. Stays 100% in browser." }),
      csvArea,
      el("div", { class: "overlay-actions" }, [
        el("button", { type: "button", class: "chip-btn active", text: "Plot in 3D Viewer", onClick: () => parseLocalTrajectory(csvArea.value) }),
        el("button", { type: "button", class: "chip-btn", text: "Load Mock-Loop Example", onClick: () => { csvArea.value = "trace,time_s,pressure_mmHg,flow_mL_min,po2_mmHg\nrun_baseline,0,26,65,20\nrun_baseline,5,27,66,33\nrun_baseline,10,27.5,66.2,45\nrun_baseline,15,27.8,66.4,54\nrun_clamp,0,26,65,20\nrun_clamp,5,39,52,29\nrun_clamp,10,44,48,36\nrun_clamp,15,45,47,41"; parseLocalTrajectory(csvArea.value); } }),
        el("button", { type: "button", class: "chip-btn", text: "Return to Curated Bundles", onClick: () => { csvArea.value = ""; parseLocalTrajectory(""); } }),
        el("label", { class: "file-input-label" }, ["Choose CSV/JSON File", localFileInp]),
      ]),
      localMsg,
    ]),
  ]);

  bDim.addEventListener("click", () => { customLocalBundle = null; regime = "dimensional"; renderBundlePickerAndViewer(); });
  bLess.addEventListener("click", () => { customLocalBundle = null; regime = "dimensionless"; renderBundlePickerAndViewer(); });

  root.append(regimeBar, noticeBox, bundleBar, viewerCard, localDrawer);
  container.append(root);

  if (initialPreset) {
    if (initialPreset === "dimensionless") regime = "dimensionless";
    else if (initialPreset === "dimensional") regime = "dimensional";
    else if (s6.dimensionless_bundles.some((b) => b.id === initialPreset)) {
      regime = "dimensionless";
      activeId = initialPreset;
    } else if (s6.dimensional_bundles.some((b) => b.id === initialPreset)) {
      regime = "dimensional";
      activeId = initialPreset;
    }
  }
  renderBundlePickerAndViewer();

  return {
    applyPreset(id) {
      customLocalBundle = null;
      if (id === "dimensionless") { regime = "dimensionless"; renderBundlePickerAndViewer(); }
      else if (id === "dimensional") { regime = "dimensional"; renderBundlePickerAndViewer(); }
      else if (s6.dimensionless_bundles.some((b) => b.id === id)) { regime = "dimensionless"; activeId = id; renderBundlePickerAndViewer(); }
      else if (s6.dimensional_bundles.some((b) => b.id === id)) { regime = "dimensional"; activeId = id; renderBundlePickerAndViewer(); }
    },
  };
}
