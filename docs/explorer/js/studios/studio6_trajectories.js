// Studio 6: Interactive 3D Trajectory Inspector (Upgraded Zero-Dep SVG Viewer)
// Strictly segregates Synthetic Dimensional Ovine Twins (T36-T39) from Artificial Dimensionless Fixtures (T21, T29, T32-T35).

import { el, mountTrajectory3D } from "../charts.js";

export function initStudio6(container, data, ctx, initialPreset) {
  const s6 = data.studio_6_trajectory_3d;
  container.innerHTML = "";
  const root = el("div", { class: "stack" });

  let regime = "dimensional"; // dimensional | dimensionless
  let activeId = s6.dimensional_bundles[0]?.id || "";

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
        activeId = b.id;
        renderBundlePickerAndViewer();
      });
      bundleBar.append(btn);
    }

    const bundle = list.find((b) => b.id === activeId) || list[0];
    if (!bundle) return;

    viewerHeader.innerHTML = "";
    viewerHeader.append(
      el("div", {}, [
        el("h3", { text: bundle.title }),
        el("p", { class: "small muted", style: "margin:4px 0 0;", text: bundle.subtitle }),
      ]),
      el("div", { class: "scope-badges" }, [
        el("span", { class: "pill pill-neutral", text: `${bundle.series.length} trace${bundle.series.length === 1 ? "" : "s"}` }),
        el("span", { class: "pill pill-neutral", text: `${bundle.axes.length} observables` }),
        el("span", { class: `pill ${bundle.dimensional ? "pill-amber" : "pill-cyan"}`, text: bundle.species }),
      ]),
    );

    mountTrajectory3D(viewerHost, bundle);
    ctx.syncPresetHash(bundle.id);

    ctx.setExport({
      json: () => bundle,
      csvRows: () => bundle.series.flatMap((s) =>
        s.points.map((pt, idx) => {
          const row = { bundle: bundle.id, trace: s.name, sample: idx + 1 };
          bundle.axes.forEach((ax, k) => { row[ax] = pt[k]; });
          return row;
        })
      ),
    });
    ctx.setStatus(`Studio 6 3D Viewer: ${bundle.title} (${bundle.series.length} traces × ${bundle.axes.length} axes).`);
  }

  bDim.addEventListener("click", () => { regime = "dimensional"; renderBundlePickerAndViewer(); });
  bLess.addEventListener("click", () => { regime = "dimensionless"; renderBundlePickerAndViewer(); });

  root.append(regimeBar, noticeBox, bundleBar, viewerCard);
  container.append(root);

  if (initialPreset) {
    if (s6.dimensionless_bundles.some((b) => b.id === initialPreset)) {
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
      if (s6.dimensionless_bundles.some((b) => b.id === id)) { regime = "dimensionless"; activeId = id; renderBundlePickerAndViewer(); }
      else if (s6.dimensional_bundles.some((b) => b.id === id)) { regime = "dimensional"; activeId = id; renderBundlePickerAndViewer(); }
    },
  };
}
