// Main application shell: theme persistence, WCAG tablist routing, URL-hash state,
// zero-backend JSON/CSV export, provenance manifest, and lazy studio mounting.

import { el, downloadBlob, rowsToCsv } from "./charts.js";
import * as solvers from "./solvers/index.js";
import { initStudio1 } from "./studios/studio1_evidence.js";
import { initStudio2 } from "./studios/studio2_diffusion.js";
import { initStudio3 } from "./studios/studio3_metabolism.js";
import { initStudio4 } from "./studios/studio4_oxygenator.js";
import { initStudio5 } from "./studios/studio5_ovine.js";
import { initStudio6 } from "./studios/studio6_trajectories.js";

const STUDIO_REGISTRY = {
  evidence: { mountId: "mount-evidence", panelId: "panel-evidence", tabId: "tab-evidence", init: initStudio1 },
  diffusion: { mountId: "mount-diffusion", panelId: "panel-diffusion", tabId: "tab-diffusion", init: initStudio2 },
  metabolism: { mountId: "mount-metabolism", panelId: "panel-metabolism", tabId: "tab-metabolism", init: initStudio3 },
  oxygenator: { mountId: "mount-oxygenator", panelId: "panel-oxygenator", tabId: "tab-oxygenator", init: initStudio4 },
  ovine: { mountId: "mount-ovine", panelId: "panel-ovine", tabId: "tab-ovine", init: initStudio5 },
  trajectories: { mountId: "mount-trajectories", panelId: "panel-trajectories", tabId: "tab-trajectories", init: initStudio6 },
};

const state = {
  data: null,
  activeStudio: "evidence",
  mounted: new Set(),
  exportByStudio: {},
  studioHandles: {},
};

function setupThemeToggle() {
  const btn = document.getElementById("theme-toggle");
  const label = document.getElementById("theme-label");
  const meta = document.querySelector('meta[name="color-scheme"]');

  const apply = (theme, persist = false) => {
    document.documentElement.dataset.theme = theme;
    if (meta) meta.content = theme;
    btn.setAttribute("aria-pressed", String(theme === "dark"));
    label.textContent = theme === "dark" ? "Light" : "Dark";
    btn.setAttribute("aria-label", theme === "dark" ? "Switch to light theme" : "Switch to dark theme");
    if (persist) {
      try { localStorage.setItem("awm-theme", theme); } catch (_) {}
    }
  };

  apply(document.documentElement.dataset.theme === "dark" ? "dark" : "light", false);
  btn.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    apply(next, true);
  });
}

function parseHash() {
  const raw = (window.location.hash || "").replace(/^#/, "");
  const params = new URLSearchParams(raw);
  const studio = params.get("studio");
  const preset = params.get("preset");
  return {
    studio: studio && STUDIO_REGISTRY[studio] ? studio : "evidence",
    preset: preset || null,
  };
}

function writeHash(studio, preset = null) {
  const params = new URLSearchParams();
  params.set("studio", studio);
  if (preset) params.set("preset", preset);
  const next = "#" + params.toString();
  if (window.location.hash !== next) {
    try { history.replaceState(null, "", next); } catch (_) {}
  }
}

function setStatus(msg) {
  const node = document.getElementById("live-status");
  if (node) node.textContent = msg;
}

function makeStudioContext(studioKey) {
  return {
    solvers,
    setStatus,
    syncPresetHash(presetId) {
      if (state.activeStudio === studioKey) writeHash(studioKey, presetId);
    },
    setExport(payload) {
      state.exportByStudio[studioKey] = payload;
    },
  };
}

function activateStudio(studioKey, presetId = null, updateUrl = true) {
  if (!STUDIO_REGISTRY[studioKey]) studioKey = "evidence";
  state.activeStudio = studioKey;

  const tabs = Array.from(document.querySelectorAll('[role="tab"][data-studio]'));
  for (const tab of tabs) {
    const isSel = tab.dataset.studio === studioKey;
    tab.setAttribute("aria-selected", String(isSel));
    tab.tabIndex = isSel ? 0 : -1;
  }
  for (const [key, cfg] of Object.entries(STUDIO_REGISTRY)) {
    const panel = document.getElementById(cfg.panelId);
    if (panel) panel.hidden = key !== studioKey;
  }

  if (state.data && !state.mounted.has(studioKey)) {
    const cfg = STUDIO_REGISTRY[studioKey];
    const mount = document.getElementById(cfg.mountId);
    try {
      state.studioHandles[studioKey] = cfg.init(mount, state.data, makeStudioContext(studioKey), presetId) || {};
      state.mounted.add(studioKey);
    } catch (err) {
      mount.innerHTML = "";
      mount.append(el("div", { class: "alert-error", text: `Failed to initialize studio "${studioKey}": ${err.message}` }));
      console.error(err);
    }
  } else if (presetId && state.studioHandles[studioKey]?.applyPreset) {
    state.studioHandles[studioKey].applyPreset(presetId);
  } else if (state.mounted.has(studioKey)) {
    const activeTab = document.getElementById(STUDIO_REGISTRY[studioKey].tabId);
    if (activeTab) setStatus(`Viewing Studio ${activeTab.textContent.trim().replace(/\s+/g, " ")}.`);
  }

  if (updateUrl) writeHash(studioKey, presetId);
}

function setupTabKeyboardNav() {
  const tablist = document.querySelector('[role="tablist"]');
  const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
  tabs.forEach((tab, idx) => {
    tab.addEventListener("click", () => activateStudio(tab.dataset.studio));
    tab.addEventListener("keydown", (e) => {
      let nextIdx = null;
      if (e.key === "ArrowRight") nextIdx = (idx + 1) % tabs.length;
      else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + tabs.length) % tabs.length;
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = tabs.length - 1;
      if (nextIdx !== null) {
        e.preventDefault();
        tabs[nextIdx].focus();
        activateStudio(tabs[nextIdx].dataset.studio);
      }
    });
  });
}

function setupExports() {
  document.getElementById("btn-export-json").addEventListener("click", () => {
    const exp = state.exportByStudio[state.activeStudio];
    if (!exp || !exp.json) {
      setStatus("Nothing exportable in current studio yet.");
      return;
    }
    const payload = {
      explorer_id: state.data?.explorer_id,
      studio: state.activeStudio,
      guardrails: state.data?.guardrails,
      exported_at_client_iso: new Date().toISOString(),
      data: typeof exp.json === "function" ? exp.json() : exp.json,
    };
    downloadBlob(`awm_${state.activeStudio}_export.json`, JSON.stringify(payload, null, 2) + "\n", "application/json");
    setStatus(`Exported awm_${state.activeStudio}_export.json`);
  });

  document.getElementById("btn-export-csv").addEventListener("click", () => {
    const exp = state.exportByStudio[state.activeStudio];
    const rows = exp && (typeof exp.csvRows === "function" ? exp.csvRows() : exp.csvRows);
    if (!rows || !rows.length) {
      setStatus("No tabular CSV rows registered for this studio.");
      return;
    }
    downloadBlob(`awm_${state.activeStudio}_export.csv`, rowsToCsv(rows), "text/csv;charset=utf-8");
    setStatus(`Exported awm_${state.activeStudio}_export.csv (${rows.length} rows)`);
  });
}

function renderProvenance(data) {
  const g = data.guardrails || {};
  const p = data.provenance || {};
  const s1 = data.studio_1_evidence_atlas?.summary || {};

  const noticeEl = document.getElementById("scope-notice");
  if (noticeEl && g.non_clinical_hobby_notice) noticeEl.textContent = g.non_clinical_hobby_notice;

  const pinPill = document.getElementById("pill-roadmap-pins");
  if (pinPill) {
    pinPill.textContent = `${p.roadmap_pinned_files_count ?? 105}/${p.roadmap_pinned_files_count ?? 105} Roadmap Pins ${p.roadmap_pins_verified_clean ? "Clean" : "Check"}`;
  }

  const statSources = document.getElementById("stat-sources");
  const statSourcesSub = document.getElementById("stat-sources-sub");
  if (statSources && s1.source_count) {
    statSources.textContent = String(s1.source_count);
    statSourcesSub.textContent = `${s1.measured_source_count} measured · ${s1.non_measured_source_count} non-measured`;
  }

  const summary = document.getElementById("provenance-summary");
  const entries = Object.entries(p.source_files_sha256 || {});
  if (summary) {
    summary.textContent = `${entries.length} SHA-256 pinned source files · biological_gates_advanced=${g.biological_gates_advanced}`;
  }

  const body = document.getElementById("provenance-body");
  if (!body) return;
  body.innerHTML = "";
  const guardGrid = el("div", { class: "kpi-grid", style: "margin-bottom:12px;" }, [
    el("div", { class: "kpi kpi-ok" }, [el("span", { class: "kpi-label", text: "biological_gates_advanced" }), el("span", { class: "kpi-val", text: String(g.biological_gates_advanced) })]),
    el("div", { class: "kpi kpi-ok" }, [el("span", { class: "kpi-label", text: "clinical_setpoints" }), el("span", { class: "kpi-val", text: String(g.clinical_setpoints) })]),
    el("div", { class: "kpi kpi-ok" }, [el("span", { class: "kpi-label", text: "cross_species_pooling" }), el("span", { class: "kpi-val", text: String(g.cross_species_pooling) })]),
    el("div", { class: "kpi kpi-ok" }, [el("span", { class: "kpi-label", text: "artifacts_consulted" }), el("span", { class: "kpi-val", text: String(g.artifacts_directory_consulted) })]),
  ]);

  const tbl = el("table", { class: "data-table" }, [
    el("thead", {}, el("tr", {}, [el("th", { text: "Tracked Input File" }), el("th", { text: "SHA-256 Digest" })])),
    el("tbody", {}, entries.map(([path, hash]) => el("tr", {}, [
      el("td", { class: "mono xs", text: path }),
      el("td", { class: "mono xs muted", text: hash }),
    ]))),
  ]);
  body.append(guardGrid, el("div", { class: "table-wrap" }, tbl));
}

async function boot() {
  setupThemeToggle();
  setupTabKeyboardNav();
  setupExports();

  const errBox = document.getElementById("load-error");
  try {
    const resp = await fetch("./data/explorer_data.json");
    if (!resp.ok) throw new Error(`HTTP ${resp.status} loading ./data/explorer_data.json`);
    state.data = await resp.json();
    renderProvenance(state.data);

    const { studio, preset } = parseHash();
    activateStudio(studio, preset, false);
    setStatus(`Loaded ${state.data.studio_1_evidence_atlas.summary.source_count} sources, 4 live float64 solvers, and 6 studios.`);

    window.addEventListener("hashchange", () => {
      const next = parseHash();
      activateStudio(next.studio, next.preset, false);
    });
  } catch (err) {
    errBox.hidden = false;
    errBox.textContent = `Could not load ./data/explorer_data.json (${err.message}). Serve docs/explorer over a local HTTP server (e.g. python3 -m http.server --directory docs/explorer 8080) or GitHub Pages.`;
    setStatus("Data load failed — see error notice above.");
  }
}

boot();
