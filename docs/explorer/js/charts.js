// Reusable zero-dependency SVG charting, schematic, and 3D trajectory helpers.

const SVG_NS = "http://www.w3.org/2000/svg";

export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = String(v);
    else if (k === "html") node.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") {
      node.addEventListener(k.slice(2).toLowerCase(), v);
    } else if (v === true) node.setAttribute(k, "");
    else node.setAttribute(k, String(v));
  }
  const list = Array.isArray(children) ? children : [children];
  for (const c of list) {
    if (c === null || c === undefined || c === false) continue;
    node.append(typeof c === "string" ? document.createTextNode(c) : c);
  }
  return node;
}

export function svgEl(tag, attrs = {}, text = undefined) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined) continue;
    node.setAttribute(k, String(v));
  }
  if (text !== undefined) node.textContent = String(text);
  return node;
}

export function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function fmt(val, digits = 3) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  if (!Number.isFinite(val)) return val > 0 ? "∞" : "-∞";
  const abs = Math.abs(val);
  if (abs === 0) return "0";
  if (abs < 1e-3 || abs >= 1e5) return val.toExponential(2);
  return Number(val.toFixed(digits)).toString();
}

export function fmtSci(val, digits = 2) {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  return val.toExponential(digits);
}

export function downloadBlob(filename, content, mime = "application/json") {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function rowsToCsv(rows, columns = null) {
  if (!Array.isArray(rows) || !rows.length) return "";
  const cols = columns || Array.from(new Set(rows.flatMap((r) => Object.keys(r))));
  const cell = (v) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n\r]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
  };
  return [cols.join(","), ...rows.map((r) => cols.map((c) => cell(r[c])).join(","))].join("\n") + "\n";
}

function niceTicks(minVal, maxVal, count = 5) {
  if (!Number.isFinite(minVal) || !Number.isFinite(maxVal)) return [0, 1];
  if (minVal === maxVal) {
    const pad = Math.abs(minVal) * 0.1 || 1;
    minVal -= pad;
    maxVal += pad;
  }
  const span = maxVal - minVal;
  const rawStep = span / Math.max(1, count);
  const mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
  const norm = rawStep / mag;
  const step = (norm <= 1.5 ? 1 : norm <= 3 ? 2 : norm <= 7 ? 5 : 10) * mag;
  const start = Math.floor(minVal / step) * step;
  const ticks = [];
  for (let v = start; v <= maxVal + step * 0.5; v += step) {
    const rounded = Math.abs(v) < step * 1e-9 ? 0 : Number(v.toPrecision(10));
    if (rounded >= minVal - step * 0.01 && rounded <= maxVal + step * 0.01) {
      ticks.push(rounded);
    }
    if (ticks.length > 16) break;
  }
  return ticks.length >= 2 ? ticks : [minVal, maxVal];
}

function fmtTick(val, span) {
  if (!Number.isFinite(val)) return "—";
  if (Math.abs(val) < Math.max(span, 1e-12) * 1e-9) return "0";
  const aSpan = Math.abs(span || 1);
  if (aSpan < 0.002) return val.toExponential(1);
  if (aSpan < 0.08) return Number(val.toFixed(4)).toString();
  if (aSpan < 0.8) return Number(val.toFixed(3)).toString();
  return fmt(val, 2);
}

/**
 * Multi-series responsive SVG line chart.
 * config: { title, xLabel, yLabel, series: [{ name, color, dash, points: [[x,y]] }],
 *   xDomain?, yDomain?, yRefs?: [{ y, label, color, dash }], xRefs?: [{ x, label, color, dash }],
 *   width=640, height=260 }
 */
export function renderLineChart(container, config) {
  container.innerHTML = "";
  const W = config.width || 640;
  const H = config.height || 240;
  const pad = { top: 14, right: 20, bottom: 42, left: 62 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  if (config.title) {
    container.append(el("p", { class: "chart-title", text: config.title }));
  }

  const allPts = (config.series || []).flatMap((s) => s.points || []).filter((p) => Number.isFinite(p[0]) && Number.isFinite(p[1]));
  if (!allPts.length) {
    container.append(el("p", { class: "muted small", text: "No finite curve points to display." }));
    return;
  }

  let xMin = config.xDomain ? config.xDomain[0] : Math.min(...allPts.map((p) => p[0]));
  let xMax = config.xDomain ? config.xDomain[1] : Math.max(...allPts.map((p) => p[0]));
  let yMin = config.yDomain ? config.yDomain[0] : Math.min(...allPts.map((p) => p[1]));
  let yMax = config.yDomain ? config.yDomain[1] : Math.max(...allPts.map((p) => p[1]));
  for (const r of config.yRefs || []) {
    if (!config.yDomain && Number.isFinite(r.y)) {
      yMin = Math.min(yMin, r.y);
      yMax = Math.max(yMax, r.y);
    }
  }
  if (xMin === xMax) { xMin -= 1; xMax += 1; }
  if (yMin === yMax) { yMin -= 0.5; yMax += 0.5; }
  const yPad = (yMax - yMin) * 0.08;
  if (!config.yDomain) { yMin -= yPad; yMax += yPad; }

  const sx = (x) => pad.left + ((x - xMin) / (xMax - xMin)) * plotW;
  const sy = (y) => pad.top + plotH - ((y - yMin) / (yMax - yMin)) * plotH;

  const svg = svgEl("svg", {
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": config.title || "Line chart",
  });
  svg.append(svgEl("title", {}, config.title || "Line chart"));

  const ySpan = yMax - yMin;
  const xSpan = xMax - xMin;
  const yTicks = niceTicks(yMin, yMax, 4);
  for (const yt of yTicks) {
    const py = sy(yt);
    if (py < pad.top - 2 || py > pad.top + plotH + 2) continue;
    svg.append(svgEl("line", { x1: pad.left, y1: py, x2: W - pad.right, y2: py, stroke: "var(--chart-grid)", "stroke-width": 1 }));
    svg.append(svgEl("text", { x: pad.left - 7, y: py + 4, "text-anchor": "end", "font-size": 10.5, fill: "var(--muted)", "font-family": "var(--font-mono)" }, fmtTick(yt, ySpan)));
  }

  const xTicks = niceTicks(xMin, xMax, 5);
  for (const xt of xTicks) {
    const px = sx(xt);
    if (px < pad.left - 2 || px > W - pad.right + 2) continue;
    svg.append(svgEl("line", { x1: px, y1: pad.top, x2: px, y2: pad.top + plotH, stroke: "var(--chart-grid)", "stroke-width": 1 }));
    svg.append(svgEl("text", { x: px, y: pad.top + plotH + 16, "text-anchor": "middle", "font-size": 10.5, fill: "var(--muted)", "font-family": "var(--font-mono)" }, fmtTick(xt, xSpan)));
  }

  // Axes
  svg.append(svgEl("rect", { x: pad.left, y: pad.top, width: plotW, height: plotH, fill: "none", stroke: "var(--chart-axis)", "stroke-width": 1 }));

  if (config.xLabel) {
    svg.append(svgEl("text", { x: pad.left + plotW / 2, y: H - 7, "text-anchor": "middle", "font-size": 11, fill: "var(--muted)" }, config.xLabel));
  }
  if (config.yLabel) {
    svg.append(svgEl("text", {
      x: 14, y: pad.top + plotH / 2, "text-anchor": "middle", "font-size": 11, fill: "var(--muted)",
      transform: `rotate(-90 14 ${pad.top + plotH / 2})`,
    }, config.yLabel));
  }

  // Reference lines
  for (const ref of config.yRefs || []) {
    const py = sy(ref.y);
    if (py < pad.top || py > pad.top + plotH) continue;
    svg.append(svgEl("line", {
      x1: pad.left, y1: py, x2: W - pad.right, y2: py,
      stroke: ref.color || "var(--rose)", "stroke-width": 1.3, "stroke-dasharray": ref.dash || "5 4",
    }));
    if (ref.label) {
      svg.append(svgEl("text", {
        x: W - pad.right - 4, y: py - 4, "text-anchor": "end",
        "font-size": 10, "font-weight": 600, fill: ref.color || "var(--rose)", "font-family": "var(--font-mono)",
      }, ref.label));
    }
  }
  for (const ref of config.xRefs || []) {
    const px = sx(ref.x);
    if (px < pad.left || px > W - pad.right) continue;
    svg.append(svgEl("line", {
      x1: px, y1: pad.top, x2: px, y2: pad.top + plotH,
      stroke: ref.color || "var(--amber)", "stroke-width": 1.3, "stroke-dasharray": ref.dash || "5 4",
    }));
    if (ref.label) {
      svg.append(svgEl("text", {
        x: px + 4, y: pad.top + 13, "font-size": 10, "font-weight": 600,
        fill: ref.color || "var(--amber)", "font-family": "var(--font-mono)",
      }, ref.label));
    }
  }

  // Series paths
  for (const s of config.series || []) {
    const pts = (s.points || []).filter((p) => Number.isFinite(p[0]) && Number.isFinite(p[1]));
    if (!pts.length) continue;
    const d = pts.map((p, i) => `${i === 0 ? "M" : "L"}${sx(p[0]).toFixed(2)} ${sy(p[1]).toFixed(2)}`).join(" ");
    svg.append(svgEl("path", {
      d, fill: "none", stroke: s.color || "var(--accent)",
      "stroke-width": s.width || 2.3, "stroke-dasharray": s.dash || null,
      "stroke-linejoin": "round", "stroke-linecap": "round",
    }));
    if (s.showDots && pts.length <= 28) {
      for (const p of pts) {
        svg.append(svgEl("circle", { cx: sx(p[0]).toFixed(2), cy: sy(p[1]).toFixed(2), r: 3.2, fill: s.color || "var(--accent)" }));
      }
    }
  }

  container.append(svg);
  if ((config.series || []).length > 0) {
    const leg = el("div", { class: "chart-legend" });
    for (const s of config.series) {
      leg.append(el("span", { class: "legend-item" }, [
        el("span", {
          class: "legend-swatch",
          style: `background:${s.color || "var(--accent)"};${s.dash ? "border-top:2px dashed " + s.color + ";background:transparent;height:0;" : ""}`,
        }),
        s.name,
      ]));
    }
    container.append(leg);
  }
}

/**
 * Grouped or single-series SVG bar chart (vertical).
 * config: { title, yLabel, categories: [str], series: [{ name, color, values: [num|null] }],
 *   yMax?, width=640, height=250, valueFmt? }
 */
export function renderBarChart(container, config) {
  container.innerHTML = "";
  const W = config.width || 640;
  const H = config.height || 230;
  const pad = { top: config.showValues ? 22 : 14, right: 18, bottom: 44, left: 60 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  if (config.title) {
    container.append(el("p", { class: "chart-title", text: config.title }));
  }

  const cats = config.categories || [];
  const series = config.series || [];
  if (!cats.length || !series.length) {
    container.append(el("p", { class: "muted small", text: "No bar data available." }));
    return;
  }

  const allVals = series.flatMap((s) => s.values).filter((v) => Number.isFinite(v));
  const headroom = config.showValues ? 1.22 : 1.12;
  const maxVal = config.yMax !== undefined ? config.yMax : Math.max(1e-9, ...allVals) * headroom;
  const minVal = config.yMin !== undefined ? config.yMin : Math.min(0, ...allVals);
  const sy = (v) => pad.top + plotH - ((v - minVal) / (maxVal - minVal || 1)) * plotH;
  const y0 = sy(0);

  const svg = svgEl("svg", {
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": config.title || "Bar chart",
  });
  svg.append(svgEl("title", {}, config.title || "Bar chart"));

  const ySpan = maxVal - minVal;
  for (const yt of niceTicks(minVal, maxVal, 4)) {
    const py = sy(yt);
    if (py < pad.top - 2 || py > pad.top + plotH + 2) continue;
    svg.append(svgEl("line", { x1: pad.left, y1: py, x2: W - pad.right, y2: py, stroke: "var(--chart-grid)", "stroke-width": 1 }));
    svg.append(svgEl("text", { x: pad.left - 7, y: py + 4, "text-anchor": "end", "font-size": 10.5, fill: "var(--muted)", "font-family": "var(--font-mono)" }, fmtTick(yt, ySpan)));
  }

  svg.append(svgEl("line", { x1: pad.left, y1: y0, x2: W - pad.right, y2: y0, stroke: "var(--chart-axis)", "stroke-width": 1.2 }));
  if (config.yLabel) {
    svg.append(svgEl("text", {
      x: 14, y: pad.top + plotH / 2, "text-anchor": "middle", "font-size": 11, fill: "var(--muted)",
      transform: `rotate(-90 14 ${pad.top + plotH / 2})`,
    }, config.yLabel));
  }

  const groupW = plotW / cats.length;
  const innerW = groupW * 0.76;
  const barW = Math.max(4, innerW / series.length - 2);
  const valFormatter = config.valueFmt || ((v) => fmt(v, 2));

  cats.forEach((cat, ci) => {
    const gx = pad.left + ci * groupW + (groupW - innerW) / 2;
    series.forEach((s, si) => {
      const v = s.values[ci];
      if (!Number.isFinite(v)) return;
      const bx = gx + si * (barW + 2);
      const by = v >= 0 ? sy(v) : y0;
      const bh = Math.max(1.5, Math.abs(sy(v) - y0));
      const rect = svgEl("rect", {
        x: bx.toFixed(1), y: by.toFixed(1), width: barW.toFixed(1), height: bh.toFixed(1),
        rx: 2.5, fill: s.colors ? s.colors[ci] : (s.color || "var(--accent)"),
      });
      rect.append(svgEl("title", {}, `${cat} · ${s.name}: ${valFormatter(v)}`));
      svg.append(rect);
      if (config.showValues && cats.length * series.length <= 16) {
        svg.append(svgEl("text", {
          x: (bx + barW / 2).toFixed(1), y: (by - 4).toFixed(1),
          "text-anchor": "middle", "font-size": 9.5, "font-family": "var(--font-mono)", fill: "var(--fg)",
        }, valFormatter(v)));
      }
    });
    const labelY = pad.top + plotH + 15;
    const shortCat = cat.length > 18 && cats.length > 5 ? cat.slice(0, 16) + "…" : cat;
    svg.append(svgEl("text", {
      x: (pad.left + (ci + 0.5) * groupW).toFixed(1), y: labelY,
      "text-anchor": "middle", "font-size": cats.length > 8 ? 9.5 : 10.5, fill: "var(--muted)",
    }, shortCat));
  });

  container.append(svg);
  if (series.length > 1) {
    const leg = el("div", { class: "chart-legend" });
    for (const s of series) {
      leg.append(el("span", { class: "legend-item" }, [
        el("span", { class: "legend-dot", style: `background:${s.color || "var(--accent)"}` }),
        s.name,
      ]));
    }
    container.append(leg);
  }
}

/**
 * Interactive 2D scatter / Pareto plot with optional click handler.
 * points: [{ x, y, label, color, r?, highlight?, data? }]
 */
export function renderScatterChart(container, config) {
  container.innerHTML = "";
  const W = config.width || 620;
  const H = config.height || 245;
  const pad = { top: 14, right: 20, bottom: 42, left: 66 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  if (config.title) {
    container.append(el("p", { class: "chart-title", text: config.title }));
  }

  const pts = (config.points || []).filter((p) => Number.isFinite(p.x) && Number.isFinite(p.y));
  if (!pts.length) {
    container.append(el("p", { class: "muted small", text: "No scatter points to display." }));
    return;
  }

  let xMin = Math.min(...pts.map((p) => p.x));
  let xMax = Math.max(...pts.map((p) => p.x));
  let yMin = Math.min(...pts.map((p) => p.y));
  let yMax = Math.max(...pts.map((p) => p.y));
  const xp = (xMax - xMin || 1) * 0.08;
  const yp = (yMax - yMin || 1) * 0.12;
  xMin -= xp; xMax += xp; yMin -= yp; yMax += yp;
  const sx = (x) => pad.left + ((x - xMin) / (xMax - xMin)) * plotW;
  const sy = (y) => pad.top + plotH - ((y - yMin) / (yMax - yMin)) * plotH;

  const svg = svgEl("svg", {
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": config.title || "Scatter plot",
  });
  svg.append(svgEl("title", {}, config.title || "Scatter plot"));

  const ySpan = yMax - yMin;
  const xSpan = xMax - xMin;
  for (const yt of niceTicks(yMin, yMax, 4)) {
    const py = sy(yt);
    svg.append(svgEl("line", { x1: pad.left, y1: py, x2: W - pad.right, y2: py, stroke: "var(--chart-grid)", "stroke-width": 1 }));
    svg.append(svgEl("text", { x: pad.left - 7, y: py + 4, "text-anchor": "end", "font-size": 10.5, fill: "var(--muted)", "font-family": "var(--font-mono)" }, fmtTick(yt, ySpan)));
  }
  for (const xt of niceTicks(xMin, xMax, 5)) {
    const px = sx(xt);
    svg.append(svgEl("line", { x1: px, y1: pad.top, x2: px, y2: pad.top + plotH, stroke: "var(--chart-grid)", "stroke-width": 1 }));
    svg.append(svgEl("text", { x: px, y: pad.top + plotH + 16, "text-anchor": "middle", "font-size": 10.5, fill: "var(--muted)", "font-family": "var(--font-mono)" }, fmtTick(xt, xSpan)));
  }
  svg.append(svgEl("rect", { x: pad.left, y: pad.top, width: plotW, height: plotH, fill: "none", stroke: "var(--chart-axis)", "stroke-width": 1 }));
  if (config.xLabel) svg.append(svgEl("text", { x: pad.left + plotW / 2, y: H - 7, "text-anchor": "middle", "font-size": 11, fill: "var(--muted)" }, config.xLabel));
  if (config.yLabel) {
    svg.append(svgEl("text", {
      x: 14, y: pad.top + plotH / 2, "text-anchor": "middle", "font-size": 11, fill: "var(--muted)",
      transform: `rotate(-90 14 ${pad.top + plotH / 2})`,
    }, config.yLabel));
  }

  if (config.connectLine) {
    const sorted = [...pts].sort((a, b) => a.x - b.x);
    const d = sorted.map((p, i) => `${i === 0 ? "M" : "L"}${sx(p.x).toFixed(2)} ${sy(p.y).toFixed(2)}`).join(" ");
    svg.append(svgEl("path", { d, fill: "none", stroke: config.lineColor || "var(--accent)", "stroke-width": 1.8, "stroke-dasharray": "4 3" }));
  }

  const readout = el("p", { class: "mono xs muted", style: "margin:6px 0 0;min-height:1.3em;", text: config.hint || "Hover or click a point to inspect." });

  for (const p of pts) {
    const cx = sx(p.x);
    const cy = sy(p.y);
    const c = svgEl("circle", {
      cx: cx.toFixed(1), cy: cy.toFixed(1), r: p.r || (p.highlight ? 6.5 : 4.8),
      fill: p.color || "var(--accent)",
      stroke: p.highlight ? "var(--fg)" : "var(--surface)",
      "stroke-width": p.highlight ? 2.2 : 1.2,
      style: config.onSelect ? "cursor:pointer;" : "",
    });
    c.append(svgEl("title", {}, `${p.label}: (${fmt(p.x, 3)}, ${fmt(p.y, 3)})`));
    c.addEventListener("pointerenter", () => {
      readout.textContent = `${p.label} — ${config.xLabel || "X"}: ${fmt(p.x, 3)} · ${config.yLabel || "Y"}: ${fmt(p.y, 3)}`;
    });
    if (config.onSelect) {
      c.addEventListener("click", () => config.onSelect(p));
    }
    svg.append(c);
  }

  container.append(svg, readout);
  if (config.legend) {
    const leg = el("div", { class: "chart-legend" });
    for (const item of config.legend) {
      leg.append(el("span", { class: "legend-item" }, [
        el("span", { class: "legend-dot", style: `background:${item.color}` }),
        item.label,
      ]));
    }
    container.append(leg);
  }
}

/**
 * Interactive theme-adaptive platform schematic renderer (from config/schematics/*.json).
 */
export function renderSchematicSvg(container, schematic, onSelectComponent) {
  container.innerHTML = "";
  const layout = schematic.layout;
  const W = layout.canvas.width;
  const H = layout.canvas.height;
  const CW = 200;
  const CH = 56;
  const LPAD = 28;
  const kindColors = schematic.kind_colors || {};
  const connStyles = schematic.connection_styles || {};

  const svg = svgEl("svg", {
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": layout.title,
  });
  svg.append(svgEl("title", {}, layout.title));

  const defs = svgEl("defs");
  const marker = svgEl("marker", {
    id: `arrow-${schematic.id}`, viewBox: "0 0 10 10", refX: 9, refY: 5,
    markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse",
  });
  marker.append(svgEl("path", { d: "M 0 0 L 10 5 L 0 10 z", fill: "var(--muted)" }));
  defs.append(marker);
  svg.append(defs);

  svg.append(svgEl("text", { x: W / 2, y: 28, "text-anchor": "middle", "font-size": 18, "font-weight": 700, fill: "var(--fg)" }, layout.title));

  const byId = Object.fromEntries(layout.components.map((c) => [c.id, c]));

  for (const lane of layout.lanes) {
    const members = layout.components.filter((c) => c.lane === lane.id);
    if (!members.length) continue;
    const top = Math.min(...members.map((c) => c.y)) - LPAD;
    const bottom = Math.max(...members.map((c) => c.y)) + CH + LPAD;
    svg.append(svgEl("rect", {
      x: 8, y: top, width: W - 16, height: bottom - top, rx: 10,
      fill: "var(--surface-2)", stroke: "var(--border)", "stroke-width": 1.2,
    }));
    svg.append(svgEl("text", { x: 18, y: top + 19, "font-size": 12.5, "font-weight": 700, fill: "var(--muted)" }, lane.label));
  }

  for (const conn of layout.connections || []) {
    const src = byId[conn.from];
    const tgt = byId[conn.to];
    if (!src || !tgt) continue;
    const forward = tgt.x >= src.x;
    const x1 = forward ? src.x + CW : src.x;
    const y1 = src.y + CH / 2;
    const x2 = forward ? tgt.x : tgt.x + CW;
    const y2 = tgt.y + CH / 2;
    const st = connStyles[conn.kind || "flow"] || ["#0f7b6c", "none"];
    svg.append(svgEl("line", {
      x1, y1, x2, y2, stroke: st[0], "stroke-width": 2,
      "stroke-dasharray": st[1] === "none" ? null : st[1],
      "marker-end": `url(#arrow-${schematic.id})`, opacity: 0.85,
    }));
    if (conn.label) {
      svg.append(svgEl("text", {
        x: (x1 + x2) / 2, y: (y1 + y2) / 2 - 5, "text-anchor": "middle",
        "font-size": 10.5, fill: "var(--muted)",
      }, conn.label));
    }
  }

  for (const comp of layout.components) {
    const color = kindColors[comp.kind] || "#0d7a5f";
    const g = svgEl("g", { class: "schem-node", tabindex: 0, role: "button", "aria-label": comp.label.replaceAll("\n", " ") });
    g.append(svgEl("rect", {
      x: comp.x, y: comp.y, width: CW, height: CH, rx: 10,
      fill: "var(--surface)", stroke: color, "stroke-width": 2.4,
    }));
    const lines = comp.label.split("\n");
    const startY = comp.y + CH / 2 - (lines.length - 1) * 7.5 + 4;
    lines.forEach((ln, idx) => {
      g.append(svgEl("text", {
        x: comp.x + CW / 2, y: startY + idx * 15, "text-anchor": "middle",
        "font-size": 12, "font-weight": 500, fill: "var(--fg)",
      }, ln));
    });
    const activate = () => {
      svg.querySelectorAll(".schem-node.selected").forEach((n) => n.classList.remove("selected"));
      g.classList.add("selected");
      if (onSelectComponent) onSelectComponent(comp);
    };
    g.addEventListener("click", activate);
    g.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); activate(); }
    });
    svg.append(g);
  }

  container.append(svg);
}

/**
 * Upgraded interactive zero-dep 3D SVG trajectory viewer (ported & enhanced from visualizations.py).
 */
export function mountTrajectory3D(container, bundle) {
  container.innerHTML = "";
  const axes = bundle.axes;
  const units = bundle.axis_units || {};
  const series = bundle.series;
  const colors = bundle.colors || ["#0369a1", "#be123c", "#0d7a5f", "#6d28d9", "#b45309", "#15803d"];
  const defaults = (bundle.default_axes || axes.slice(0, 3)).map((a) => Math.max(0, axes.indexOf(a)));

  const axisLabel = (idx) => {
    const raw = axes[idx];
    const u = units[raw];
    return u ? `${raw.replaceAll("_", " ")} [${u}]` : raw.replaceAll("_", " ");
  };

  let yaw = -0.65;
  let pitch = 0.48;
  let zoom = 1.0;
  let drag = null;
  const visible = series.map(() => true);

  const selX = el("select", { class: "inline-select", "aria-label": "X axis" });
  const selY = el("select", { class: "inline-select", "aria-label": "Y axis" });
  const selZ = el("select", { class: "inline-select", "aria-label": "Z axis" });
  axes.forEach((_, idx) => {
    selX.append(new Option(axisLabel(idx), String(idx)));
    selY.append(new Option(axisLabel(idx), String(idx)));
    selZ.append(new Option(axisLabel(idx), String(idx)));
  });
  selX.value = String(defaults[0] ?? 0);
  selY.value = String(defaults[1] ?? Math.min(1, axes.length - 1));
  selZ.value = String(defaults[2] ?? Math.min(2, axes.length - 1));

  const inspectVar = el("select", { class: "inline-select", "aria-label": "Inspect trace" });
  series.forEach((s, i) => inspectVar.append(new Option(s.name, String(i))));
  const maxSamples = Math.max(1, series[0]?.points?.length || 1);
  const sampleRange = el("input", { type: "range", min: 1, max: maxSamples, value: 1, "aria-label": "Sample index scrubber" });
  const sampleNum = el("input", { type: "number", class: "inline-input", min: 1, max: maxSamples, value: 1, style: "max-width:96px;", "aria-label": "Sample number" });
  const sampleReadout = el("p", { class: "mono xs", style: "margin:6px 0 0;min-height:1.4em;", "aria-live": "polite" });
  const hoverReadout = el("p", { class: "mono xs muted", style: "margin:4px 0 0;min-height:1.3em;", text: "Drag to rotate · Scroll to zoom · Arrow keys rotate · +/− zoom · Hover trace for values." });

  const svg = svgEl("svg", {
    class: "viewer3d-svg",
    viewBox: "0 0 960 560",
    role: "img",
    "aria-label": `3D trajectories for ${bundle.title}`,
    tabindex: 0,
  });

  const corners = [];
  for (const x of [-1, 1]) for (const y of [-1, 1]) for (const z of [-1, 1]) corners.push([x, y, z]);
  const edges = corners.flatMap((a, i) => corners.slice(i + 1).filter((b) => a.filter((v, k) => v !== b[k]).length === 1).map((b) => [a, b]));

  const extent = (axisIdx) => {
    let lo = Infinity, hi = -Infinity;
    for (const s of series) {
      for (const p of s.points) {
        const v = p[axisIdx];
        if (Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
      }
    }
    return [lo, hi];
  };
  const norm = (val, [lo, hi]) => (lo === hi ? 0 : 2 * ((val - lo) / (hi - lo)) - 1);
  const project = ([x, y, z]) => {
    const h = x * Math.cos(yaw) - y * Math.sin(yaw);
    const d = x * Math.sin(yaw) + y * Math.cos(yaw);
    const v = z * Math.cos(pitch) - d * Math.sin(pitch);
    return [480 + h * 290 * zoom, 300 - v * 155 * zoom];
  };

  let hoverMarker = null;
  let sampleMarker = null;
  let curAxes = [];
  let curExtents = [];

  const fmtPoint = (row, aList) => aList.map((a, i) => `${"XYZ"[i]} ${axes[a]}=${fmt(row[a], 4)}${units[axes[a]] ? " " + units[axes[a]] : ""}`).join(" · ");

  function drawSample() {
    if (sampleMarker) { sampleMarker.remove(); sampleMarker = null; }
    const vi = Number(inspectVar.value);
    const s = series[vi];
    if (!s || !visible[vi]) { sampleReadout.textContent = "Trace hidden."; return; }
    const idx = Math.max(1, Math.min(s.points.length, Number(sampleNum.value) || 1));
    sampleRange.value = String(idx);
    sampleNum.value = String(idx);
    const row = s.points[idx - 1];
    const pt = project(curAxes.map((a, k) => norm(row[a], curExtents[k])));
    sampleMarker = svgEl("circle", {
      cx: pt[0].toFixed(2), cy: pt[1].toFixed(2), r: 8,
      fill: "none", stroke: colors[vi % colors.length], "stroke-width": 3, "pointer-events": "none",
    });
    svg.append(sampleMarker);
    sampleReadout.textContent = `${s.name} · Sample ${idx}/${s.points.length} · ${fmtPoint(row, curAxes)}`;
  }

  function draw() {
    svg.innerHTML = "";
    hoverMarker = null;
    sampleMarker = null;
    curAxes = [Number(selX.value), Number(selY.value), Number(selZ.value)];
    curExtents = curAxes.map(extent);

    for (const [a, b] of edges) {
      const p = project(a), q = project(b);
      svg.append(svgEl("line", { x1: p[0].toFixed(1), y1: p[1].toFixed(1), x2: q[0].toFixed(1), y2: q[1].toFixed(1), stroke: "var(--chart-grid)", "stroke-width": 1.1 }));
    }

    svg.append(svgEl("text", { x: 24, y: 28, "font-size": 15, "font-weight": 700, fill: "var(--fg)" },
      `${bundle.title} · ${bundle.dimensional ? "Synthetic Dimensional Units (Normalized Projection)" : "Dimensionless Projection"}`));
    svg.append(svgEl("text", { x: 24, y: 49, "font-size": 11.5, fill: "var(--muted)", "font-family": "var(--font-mono)" },
      curAxes.map((a, i) => `${"XYZ"[i]}: ${axisLabel(a)}`).join("  |  ")));

    series.forEach((s, i) => {
      if (!visible[i]) return;
      const color = colors[i % colors.length];
      const pts = s.points.map((row) => project(curAxes.map((a, k) => norm(row[a], curExtents[k]))));
      const d = pts.map((p, j) => `${j ? "L" : "M"}${p[0].toFixed(2)} ${p[1].toFixed(2)}`).join(" ");
      svg.append(svgEl("path", { d, fill: "none", stroke: color, "stroke-width": 2.4, "stroke-linejoin": "round", "stroke-linecap": "round" }));

      const stride = Math.max(1, Math.floor(pts.length / 60));
      pts.forEach((pt, j) => {
        if (j % stride !== 0 && j !== pts.length - 1) return;
        const hit = svgEl("circle", { cx: pt[0].toFixed(1), cy: pt[1].toFixed(1), r: 6.5, fill: "transparent" });
        hit.addEventListener("pointerenter", () => {
          if (hoverMarker) hoverMarker.remove();
          hoverMarker = svgEl("circle", { cx: pt[0].toFixed(1), cy: pt[1].toFixed(1), r: 5.5, fill: "var(--surface)", stroke: color, "stroke-width": 2.8, "pointer-events": "none" });
          svg.append(hoverMarker);
          hoverReadout.textContent = `${s.name} [#${j + 1}] · ${fmtPoint(s.points[j], curAxes)}`;
        });
        svg.append(hit);
      });
      const last = pts[pts.length - 1];
      svg.append(svgEl("circle", { cx: last[0].toFixed(1), cy: last[1].toFixed(1), r: 4, fill: color, "pointer-events": "none" }));
    });
    drawSample();
  }

  const resetBtn = el("button", { type: "button", class: "chip-btn", text: "Reset View" });
  resetBtn.addEventListener("click", () => {
    yaw = -0.65; pitch = 0.48; zoom = 1.0;
    selX.value = String(defaults[0] ?? 0);
    selY.value = String(defaults[1] ?? Math.min(1, axes.length - 1));
    selZ.value = String(defaults[2] ?? Math.min(2, axes.length - 1));
    draw();
  });
  const dlBtn = el("button", { type: "button", class: "chip-btn", text: "Download SVG" });
  dlBtn.addEventListener("click", () => {
    downloadBlob(`${bundle.id}_3d.svg`, new XMLSerializer().serializeToString(svg), "image/svg+xml");
  });

  [selX, selY, selZ].forEach((s) => s.addEventListener("change", draw));
  inspectVar.addEventListener("change", () => {
    const len = Math.max(1, series[Number(inspectVar.value)]?.points?.length || 1);
    sampleRange.max = String(len);
    sampleNum.max = String(len);
    sampleRange.value = "1";
    sampleNum.value = "1";
    drawSample();
  });
  sampleRange.addEventListener("input", () => { sampleNum.value = sampleRange.value; drawSample(); });
  sampleNum.addEventListener("input", () => { sampleRange.value = sampleNum.value; drawSample(); });

  svg.addEventListener("pointerdown", (e) => {
    if (e.target.tagName === "circle") return;
    drag = { x: e.clientX, y: e.clientY };
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener("pointermove", (e) => {
    if (!drag) return;
    yaw += (e.clientX - drag.x) * 0.008;
    pitch = Math.max(-1.4, Math.min(1.4, pitch + (e.clientY - drag.y) * 0.008));
    drag = { x: e.clientX, y: e.clientY };
    draw();
  });
  svg.addEventListener("pointerup", () => { drag = null; });
  svg.addEventListener("pointercancel", () => { drag = null; });
  svg.addEventListener("wheel", (e) => {
    e.preventDefault();
    zoom = Math.max(0.45, Math.min(2.5, zoom * Math.exp(-e.deltaY * 0.001)));
    draw();
  }, { passive: false });
  svg.addEventListener("keydown", (e) => {
    const ops = {
      ArrowLeft: () => { yaw -= 0.1; },
      ArrowRight: () => { yaw += 0.1; },
      ArrowUp: () => { pitch = Math.min(1.4, pitch + 0.1); },
      ArrowDown: () => { pitch = Math.max(-1.4, pitch - 0.1); },
      "+": () => { zoom = Math.min(2.5, zoom * 1.1); },
      "=": () => { zoom = Math.min(2.5, zoom * 1.1); },
      "-": () => { zoom = Math.max(0.45, zoom / 1.1); },
    };
    if (ops[e.key]) { e.preventDefault(); ops[e.key](); draw(); }
  });

  const variantRow = el("div", { class: "variant-toggles" });
  series.forEach((s, i) => {
    const cb = el("input", { type: "checkbox", checked: true });
    cb.addEventListener("change", () => { visible[i] = cb.checked; draw(); });
    variantRow.append(el("label", { class: "variant-toggle" }, [
      cb,
      el("span", { class: "legend-dot", style: `background:${colors[i % colors.length]}` }),
      s.name,
    ]));
  });

  const ctrlGrid = el("div", { class: "ctrl-row", style: "margin-bottom:10px;" }, [
    el("div", { class: "ctrl" }, [el("span", { class: "xs muted", text: "X Axis" }), selX]),
    el("div", { class: "ctrl" }, [el("span", { class: "xs muted", text: "Y Axis" }), selY]),
    el("div", { class: "ctrl" }, [el("span", { class: "xs muted", text: "Z Axis" }), selZ]),
    el("div", { class: "ctrl", style: "justify-content:flex-end;flex-direction:row;align-items:flex-end;gap:6px;" }, [resetBtn, dlBtn]),
  ]);

  const scrubberBox = el("div", { class: "card-subtle", style: "margin-top:10px;" }, [
    el("div", { class: "ctrl-row", style: "align-items:center;" }, [
      el("div", { class: "ctrl" }, [el("span", { class: "xs muted", text: "Inspect Trace" }), inspectVar]),
      el("div", { class: "ctrl" }, [
        el("span", { class: "xs muted", text: "Sample Index Scrubber" }),
        el("div", { style: "display:flex;gap:8px;align-items:center;" }, [sampleRange, sampleNum]),
      ]),
    ]),
    sampleReadout,
  ]);

  container.append(ctrlGrid, variantRow, el("div", { style: "margin-top:10px;" }, [svg]), hoverReadout, scrubberBox);
  draw();
}
