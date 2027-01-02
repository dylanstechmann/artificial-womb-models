// Studio 1: Gestation Evidence & Failure-Wall Atlas + Platform Schematics

import { el, renderSchematicSvg } from "../charts.js";

const FAILURE_WALL_JUMPS = {
  aguilera2021: { studio: "diffusion", preset: "mouse_aguilera_21pct_5mbar", label: "Open Aguilera 5 mbar PDE in Studio 2 →" },
  lokshtanov2026: { studio: "diffusion", preset: "mouse_lokshtanov_preprint_80pct_33mM_5mbar", label: "Open Preprint 80% O₂ Acidosis in Studio 2 →" },
  mikoshiba2026: { studio: "diffusion", preset: "niche", label: "Open Module 1B Niche Mechanics in Studio 2 →" },
  erlich2019: { studio: "diffusion", preset: "human_jauniaux_17p9mmHg_5p5mM", label: "Open Human CS5–CS14 / 3D Krogh in Studio 2 →" },
  goh2023: { studio: "diffusion", preset: "human_jauniaux_17p9mmHg_5p5mM", label: "Open Human CS5–CS14 Diffusion Wall in Studio 2 →" },
  mole2026: { studio: "diffusion", preset: "human_jauniaux_17p9mmHg_5p5mM", label: "Open Human Diffusion Wall in Studio 2 →" },
  li2026: { studio: "diffusion", preset: "human_jauniaux_17p9mmHg_5p5mM", label: "Open Human Diffusion Wall in Studio 2 →" },
  song2026: { studio: "diffusion", preset: "human_jauniaux_17p9mmHg_5p5mM", label: "Open Human Diffusion Wall in Studio 2 →" },
  richards2025: { studio: "diffusion", preset: "human_jauniaux_17p9mmHg_5p5mM", label: "Open Human Diffusion Wall in Studio 2 →" },
  bower2026: { studio: "diffusion", preset: "human_jauniaux_17p9mmHg_5p5mM", label: "Open Human Diffusion Wall in Studio 2 →" },
  heggarty2025: { studio: "metabolism", preset: "placenta", label: "Open Ex-Vivo Placenta Benchmarks in Studio 3 →" },
  benoit2026: { studio: "metabolism", preset: "placenta", label: "Open Ex-Vivo Placenta Benchmarks in Studio 3 →" },
  ollivier2026: { studio: "metabolism", preset: "placenta", label: "Open Ex-Vivo Placenta Benchmarks in Studio 3 →" },
  loza2026: { studio: "metabolism", preset: "placenta", label: "Open Ex-Vivo Placenta Benchmarks in Studio 3 →" },
  schoenmakers2025: { studio: "metabolism", preset: "placenta", label: "Open Ex-Vivo Placenta Benchmarks in Studio 3 →" },
  bryant2025: { studio: "metabolism", preset: "placenta", label: "Open Ex-Vivo Placenta Benchmarks in Studio 3 →" },
  hoyos_banchon2025: { studio: "oxygenator", preset: "24wk_va_periviable_cliff", label: "Open VA/VAA d⁻⁴ Cannulation Cliff in Studio 4 →" },
  naseh2026: { studio: "oxygenator", preset: "24wk_va_periviable_cliff", label: "Open 536 g Periviable Scaling Wall in Studio 4 →" },
  heyer2026: { studio: "oxygenator", preset: "28wk_va_pmp_saturation", label: "Open 3-Law Hemolysis & NIH Audit in Studio 4 →" },
  machrafi2026: { studio: "oxygenator", preset: "24wk_vaa_pdms_feasible", label: "Open Umbilical Hydraulics in Studio 4 →" },
  charest_pekeski2022: { studio: "oxygenator", preset: "porcine_iso7199_benchtop", label: "Open Separated Porcine Comparator in Studio 4 →" },
  abrao_trad2023: { studio: "oxygenator", preset: "porcine_iso7199_benchtop", label: "Open Separated Porcine Comparator in Studio 4 →" },
  partridge2017: { studio: "ovine", preset: "ridge", label: "Open Synthetic Ovine Observability in Studio 5 →" },
  usuda2023: { studio: "ovine", preset: "ridge", label: "Open Synthetic Ovine Observability in Studio 5 →" },
  peers2024: { studio: "ovine", preset: "ridge", label: "Open Synthetic Ovine Observability in Studio 5 →" },
  kosaka2025: { studio: "ovine", preset: "control", label: "Open Ovine Closed-Loop & Failover in Studio 5 →" },
  castaldi2025: { studio: "ovine", preset: "control", label: "Open Ovine Handoff & Control in Studio 5 →" },
  cao2025: { studio: "ovine", preset: "control", label: "Open Ovine Resistance & Steal in Studio 5 →" },
  minns2026: { studio: "ovine", preset: "ridge", label: "Open Ovine Shunt Confounding in Studio 5 →" },
  morrison2026: { studio: "ovine", preset: "ridge", label: "Open Ovine Observability in Studio 5 →" },
  cohen2024: { studio: "ovine", preset: "control", label: "Open Ovine Control Context in Studio 5 →" },
};

const SPECIES_FAILURE_JUMPS = [
  { match: "Human", studio: "oxygenator", preset: "24wk_va_periviable_cliff", label: "Periviable d⁻⁴ Cliff (Studio 4) →" },
  { match: "Mouse", studio: "diffusion", preset: "mouse_aguilera_21pct_5mbar", label: "Avascular Diffusion & 3D (Studio 2) →" },
  { match: "Sheep", studio: "ovine", preset: "ridge", label: "Synthetic Ovine FIM & Ridge (Studio 5) →" },
  { match: "Pig", studio: "oxygenator", preset: "porcine_iso7199_benchtop", label: "Separated Porcine Blood (Studio 4) →" },
];

const GESTATIONAL_WALL_LINKS = [
  { label: "1. Niche Relaxation (40 s vs 1,000 s)", studio: "diffusion", preset: "niche" },
  { label: "2. Avascular Diffusion & 3D Krogh", studio: "diffusion", preset: "waveg" },
  { label: "3. ¹³C TCA & Ex-Vivo Placenta", studio: "metabolism", preset: "placenta" },
  { label: "4. Periviable d⁻⁴ AP Cannulation Cliff", studio: "oxygenator", preset: "24wk_va_periviable_cliff" },
  { label: "5. Bulk-Sensor Blindness (FIM 2→4)", studio: "ovine", preset: "ridge" },
];

export function initStudio1(container, data, ctx, initialPreset = null) {
  const s1 = data.studio_1_evidence_atlas;
  const sum = s1.summary;
  const chasm = sum.human_unbridged_chasm;

  let activeSubView = "atlas"; // atlas | transitions | schematics
  let searchQ = "";
  let selectedSpecies = "ALL";
  let measuredOnly = false;
  let selectedSource = s1.sources[0] || null;
  let activeSchematicIdx = 0;

  function resolvePresetTarget(id) {
    if (!id) return null;
    if (id === "atlas" || id === "transitions" || id === "schematics") {
      return { subView: id, schematicIdx: null };
    }
    const schIdx = s1.schematics.findIndex((sch) => sch.id === id);
    if (schIdx >= 0) {
      return { subView: "schematics", schematicIdx: schIdx };
    }
    return null;
  }

  const initResolved = resolvePresetTarget(initialPreset);
  if (initResolved) {
    activeSubView = initResolved.subView;
    if (initResolved.schematicIdx !== null) activeSchematicIdx = initResolved.schematicIdx;
  }

  container.innerHTML = "";
  const root = el("div", { class: "stack" });

  // 1. Prominent Week 3 -> Week 22 Human Chasm Banner + Cross-Studio Failure-Wall Jump Bar
  const wallJumpBar = el("div", { class: "preset-bar", style: "margin-top:4px;" }, [
    el("span", { class: "bar-label", text: "Jump From Wall to Live Physics" }),
    ...GESTATIONAL_WALL_LINKS.map((w) => {
      const btn = el("button", { type: "button", class: "chip-btn", text: w.label });
      btn.addEventListener("click", () => ctx.navigateTo(w.studio, w.preset));
      return btn;
    }),
  ]);

  const chasmBanner = el("div", { class: "banner banner-rose" }, [
    el("p", { class: "banner-title" }, [
      el("span", { class: "pill pill-rose", text: "UNBRIDGED HUMAN CHASM" }),
      `${chasm.from_boundary}  ⟶  ${chasm.to_boundary}`,
    ]),
    el("p", {}, [
      `Living ex-utero human support sources spanning this gap: `,
      el("strong", { class: "mono", text: `${chasm.living_ex_utero_human_support_sources_in_chasm}` }),
      ` · Human transition continuity demonstrated: `,
      el("strong", { class: "mono", text: `${sum.human_transitions_demonstrated}/${sum.human_transitions_total}` }),
      ` · Protected claims established: `,
      el("strong", { class: "mono", text: `${sum.protected_claims_demonstrated}/3` }),
      ` · Review tier: `,
      el("span", { class: "mono", text: `${s1.review_tier} (reviewed ${s1.reviewed_on})` }),
      `.`,
    ]),
    chasm.non_support_observational_snapshots_only?.length
      ? el("p", { class: "xs muted", text: `Non-support observational snapshots only: ${chasm.non_support_observational_snapshots_only.join("; ")}` })
      : null,
    wallJumpBar,
  ]);

  // 2. Sub-view navigation
  const subBar = el("div", { class: "subtab-bar" }, [el("span", { class: "bar-label", text: "Studio 1 View" })]);
  const subDefs = [
    { id: "atlas", label: `Species × Stage Matrix (${sum.source_count} sources)` },
    { id: "transitions", label: `Human Transitions (${sum.human_transitions_demonstrated}/${sum.human_transitions_total}) & Claims` },
    { id: "schematics", label: `Platform Concept Schematics (v1 / v2 / v3)` },
  ];
  const subBtns = {};
  const viewHost = el("div", { class: "stack" });

  function setSubView(id) {
    activeSubView = id;
    for (const [k, b] of Object.entries(subBtns)) {
      b.classList.toggle("active", k === id);
      b.setAttribute("aria-pressed", String(k === id));
    }
    renderSubView();
    if (id !== "schematics") ctx.syncPresetHash(id);
  }

  for (const def of subDefs) {
    const b = el("button", { type: "button", class: "chip-btn", text: def.label, "aria-pressed": "false" });
    b.addEventListener("click", () => setSubView(def.id));
    subBtns[def.id] = b;
    subBar.append(b);
  }

  function filteredSources() {
    const q = searchQ.trim().toLowerCase();
    return s1.sources.filter((src) => {
      if (selectedSpecies !== "ALL" && src.species_group !== selectedSpecies) return false;
      if (measuredOnly && !src.measured) return false;
      if (!q) return true;
      return `${src.title} ${src.species} ${src.kind_label} ${src.interval} ${src.failure_wall || ""} ${src.boundary}`.toLowerCase().includes(q);
    });
  }

  function renderSourceDetail(host) {
    host.innerHTML = "";
    if (!selectedSource) {
      host.append(el("p", { class: "muted small", text: "Select any source pill in the matrix or failure-wall table to inspect its exact interval, boundary, and source link." }));
      return;
    }
    const s = selectedSource;
    const jump = FAILURE_WALL_JUMPS[s.id] || null;
    const headerRight = el("div", { class: "header-actions" });
    if (jump && ctx.navigateTo) {
      const jumpBtn = el("button", { type: "button", class: "chip-btn active", text: jump.label });
      jumpBtn.addEventListener("click", () => ctx.navigateTo(jump.studio, jump.preset));
      headerRight.append(jumpBtn);
    }
    headerRight.append(el("a", { class: "ghost-link", href: s.url, target: "_blank", rel: "noopener noreferrer", text: "Open Source ↗" }));

    host.append(
      el("div", { class: "card-header" }, [
        el("div", {}, [
          el("h3", { text: s.title }),
          el("div", { class: "scope-badges", style: "margin-top:6px;" }, [
            el("span", { class: `pill ${s.measured ? "pill-emerald" : "pill-amber"}`, text: s.kind_label }),
            el("span", { class: "pill pill-cyan", text: s.species_group }),
            el("span", { class: "pill pill-neutral", text: s.review_tier }),
          ]),
        ]),
        headerRight,
      ]),
      el("div", { class: "grid-2" }, [
        el("div", { class: "card-subtle" }, [
          el("h4", { text: "Species & Reported Interval (Unconverted)" }),
          el("p", { class: "small", style: "margin:0 0 4px;", text: `${s.species}` }),
          el("p", { class: "mono xs muted", style: "margin:0;", text: s.interval }),
        ]),
        el("div", { class: "card-subtle" }, [
          el("h4", { text: "Stages Covered" }),
          el("div", { class: "scope-badges" }, s.stage_ids.map((sid) => {
            const st = s1.stages.find((x) => x.id === sid);
            return el("span", { class: "pill pill-neutral", text: st ? st.label : sid });
          })),
        ]),
      ]),
      s.failure_wall
        ? el("div", { class: "banner banner-rose", style: "margin-top:10px;" }, [
            el("p", { class: "banner-title", text: "Failure Wall / Bottleneck" }),
            el("p", { text: s.failure_wall }),
          ])
        : null,
      el("div", { class: "card-subtle", style: "margin-top:10px;" }, [
        el("h4", { text: "Epistemic Boundary" }),
        el("p", { class: "small", style: "margin:0;", text: s.boundary }),
      ]),
    );
  }

  function renderAtlasView() {
    const matches = filteredSources();
    const detailCard = el("div", { class: "card" });

    // Filter controls
    const searchInput = el("input", {
      type: "search",
      class: "inline-input",
      placeholder: "Filter 54 sources by author, species, or failure wall…",
      value: searchQ,
      style: "max-width:360px;",
      "aria-label": "Search curated evidence sources",
    });
    searchInput.addEventListener("input", () => {
      searchQ = searchInput.value;
      updateMatrixAndTable();
    });

    const measCb = el("input", { type: "checkbox", checked: measuredOnly });
    measCb.addEventListener("change", () => {
      measuredOnly = measCb.checked;
      updateMatrixAndTable();
    });

    const spChips = el("div", { class: "filter-bar" }, [el("span", { class: "bar-label", text: "Species" })]);
    const allGroups = ["ALL", ...s1.species_summary.map((x) => x.species_group)];
    const spBtns = [];
    for (const grp of allGroups) {
      const shortName = grp === "ALL" ? `All (${sum.source_count})` : `${grp.split(" (")[0]} (${sum.species_group_counts[grp] || 0})`;
      const btn = el("button", { type: "button", class: `chip-btn ${selectedSpecies === grp ? "active" : ""}`, text: shortName });
      btn.addEventListener("click", () => {
        selectedSpecies = grp;
        spBtns.forEach((x) => x.btn.classList.toggle("active", x.grp === grp));
        updateMatrixAndTable();
      });
      spBtns.push({ grp, btn });
      spChips.append(btn);
    }

    const filterCard = el("div", { class: "card stack" }, [
      el("div", { class: "filter-bar", style: "justify-content:space-between;" }, [
        searchInput,
        el("label", { class: "variant-toggle" }, [measCb, "Measured peer-reviewed sources only (exclude preprints/announcements/press)"]),
      ]),
      spChips,
    ]);

    const matrixHost = el("div", { class: "card" });
    const speciesCardsHost = el("div", { class: "grid-2" });

    function updateMatrixAndTable() {
      const filtered = filteredSources();
      const filteredSet = new Set(filtered.map((x) => x.id));
      ctx.setStatus(`Studio 1: Showing ${filtered.length}/${s1.sources.length} curated sources (strict species separation).`);

      // Build species x stage matrix
      const visibleSpecies = selectedSpecies === "ALL"
        ? s1.species_summary.map((x) => x.species_group)
        : [selectedSpecies];

      const thead = el("thead", {}, el("tr", {}, [
        el("th", { text: "Species Band (Never Pooled)" }),
        ...s1.stages.map((st) => el("th", { text: st.label })),
      ]));

      const tbody = el("tbody");
      for (const sp of visibleSpecies) {
        const tr = el("tr", {}, [el("th", { text: sp })]);
        for (const st of s1.stages) {
          const cellSources = filtered.filter((s) => s.species_group === sp && s.stage_ids.includes(st.id));
          const isHumanChasmCell = sp.startsWith("Human") && (st.id === "complete-gestation" || (st.id === "postimplantation-embryonic" && cellSources.every((s) => !s.measured || s.kind === "peer_reviewed_human_invivo_observational")));
          const td = el("td", { class: isHumanChasmCell && !cellSources.length ? "matrix-cell-chasm" : "" });
          if (!cellSources.length) {
            td.append(el("span", { class: "xs muted", text: st.id === "complete-gestation" ? "0 (undemonstrated)" : "—" }));
          } else {
            for (const src of cellSources) {
              const btn = el("button", {
                type: "button",
                class: `source-pill-btn ${src.measured ? "" : "non-measured"} ${selectedSource?.id === src.id ? "active" : ""}`,
                text: src.short_label,
                title: `${src.title} [${src.kind_label}]`,
              });
              btn.addEventListener("click", () => {
                selectedSource = src;
                matrixHost.querySelectorAll(".source-pill-btn.active").forEach((n) => n.classList.remove("active"));
                btn.classList.add("active");
                renderSourceDetail(detailCard);
              });
              td.append(btn);
            }
          }
          tr.append(td);
        }
        tbody.append(tr);
      }

      matrixHost.innerHTML = "";
      matrixHost.append(
        el("div", { class: "card-header" }, [
          el("h3", { text: `Species × Stage Coverage Matrix (${filtered.length} matching)` }),
          el("span", { class: "xs muted", text: "Solid border = peer-reviewed measured · Dashed border = preprint/announcement/governance · Click any pill to inspect" }),
        ]),
        el("div", { class: "table-wrap", style: "max-height:none;" }, el("table", { class: "matrix-table" }, [thead, tbody])),
      );

      // Species Failure-Wall Cards
      speciesCardsHost.innerHTML = "";
      for (const spItem of s1.species_summary) {
        if (selectedSpecies !== "ALL" && spItem.species_group !== selectedSpecies) continue;
        const spJump = SPECIES_FAILURE_JUMPS.find((j) => spItem.species_group.startsWith(j.match));
        const spJumpBtn = spJump && ctx.navigateTo
          ? el("button", {
              type: "button",
              class: "chip-btn",
              style: "margin-top:8px;",
              text: spJump.label,
              onClick: () => ctx.navigateTo(spJump.studio, spJump.preset),
            })
          : null;
        speciesCardsHost.append(el("div", { class: "card" }, [
          el("div", { class: "card-header" }, [
            el("h3", { text: spItem.species_group }),
            el("span", { class: "pill pill-neutral", text: `${spItem.measured_sources} measured · ${spItem.non_measured_sources} non-measured` }),
          ]),
          el("p", { class: "small muted", style: "margin:0;", text: spItem.failure_wall_summary }),
          spJumpBtn,
        ]));
      }

      if (selectedSource && !filteredSet.has(selectedSource.id) && filtered.length) {
        selectedSource = filtered[0];
      }
      renderSourceDetail(detailCard);

      ctx.setExport({
        json: () => ({ summary: sum, filtered_sources: filtered }),
        csvRows: () => filtered.map((x) => ({
          id: x.id, species_group: x.species_group, kind: x.kind, measured: x.measured,
          stages: x.stage_ids.join(";"), title: x.title, interval: x.interval,
          failure_wall: x.failure_wall || "", boundary: x.boundary, url: x.url,
        })),
        cliCommand: "wombmodels evidence-report --ledger config/evidence.json --out artifacts/evidence-explorer",
        briefMarkdown: () => [
          `- **Active View:** Species × Stage Matrix (${filtered.length}/${s1.sources.length} sources matching; species filter = \`${selectedSpecies}\`, measured_only = \`${measuredOnly}\`)`,
          `- **Human Chasm:** \`${chasm.from_boundary}\` → \`${chasm.to_boundary}\` (\`${chasm.living_ex_utero_human_support_sources_in_chasm}\` living ex-utero human support sources; \`${sum.human_transitions_demonstrated}/${sum.human_transitions_total}\` transitions demonstrated; \`${sum.protected_claims_demonstrated}/3\` protected claims)`,
          selectedSource ? `- **Selected Source:** ${selectedSource.title} (\`${selectedSource.species_group}\`, \`${selectedSource.kind_label}\`)` : "",
        ].filter(Boolean).join("\n"),
      });
    }

    viewHost.append(filterCard, matrixHost, detailCard, el("h3", { class: "section-title", text: "Species-Specific Failure-Wall Summaries (No Cross-Species Pooling)" }), speciesCardsHost);
    updateMatrixAndTable();
  }

  function renderTransitionsView() {
    const transTbl = el("table", { class: "data-table" }, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: "Human Transition Edge" }),
        el("th", { text: "Continuity State" }),
        el("th", { text: "Required Same-Unit Observation" }),
        el("th", { text: "Boundary" }),
      ])),
      el("tbody", {}, s1.transitions.map((t) => el("tr", {}, [
        el("td", { class: "mono xs", text: `${t.from_stage_id} → ${t.to_stage_id}` }),
        el("td", {}, el("span", { class: "pill pill-rose", text: t.continuity_state })),
        el("td", { class: "small", text: t.required_observation }),
        el("td", { class: "small muted", text: t.boundary }),
      ]))),
    ]);

    const claimsTbl = el("table", { class: "data-table" }, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: "Claim" }),
        el("th", { text: "Status" }),
        el("th", { text: "Species / Interval" }),
        el("th", { text: "Boundary" }),
      ])),
      el("tbody", {}, s1.claims.map((c) => el("tr", {}, [
        el("td", {}, [
          c.protected ? el("span", { class: "pill pill-rose", style: "margin-right:6px;", text: "PROTECTED" }) : null,
          el("span", { class: "small", text: c.text }),
        ]),
        el("td", {}, el("span", { class: `pill ${c.status === "source_reported" ? "pill-emerald" : c.status === "undemonstrated" || c.status === "unassessed" ? "pill-rose" : "pill-amber"}`, text: c.status })),
        el("td", { class: "xs mono", text: `${c.species} · ${c.interval}` }),
        el("td", { class: "small muted", text: c.boundary }),
      ]))),
    ]);

    viewHost.append(
      el("div", { class: "card" }, [
        el("div", { class: "card-header" }, [
          el("h3", { text: `Human Gestational Transition Continuity (${sum.human_transitions_demonstrated}/${sum.human_transitions_total} demonstrated)` }),
          el("span", { class: "pill pill-rose", text: "5/5 not_reported" }),
        ]),
        el("div", { class: "table-wrap" }, transTbl),
      ]),
      el("div", { class: "card" }, [
        el("div", { class: "card-header" }, [
          el("h3", { text: `Curated Claims & Protected Ambition Gates (${s1.claims.length} claims)` }),
          el("span", { class: "pill pill-amber", text: "0/3 protected claims established" }),
        ]),
        el("div", { class: "table-wrap" }, claimsTbl),
      ]),
    );

    ctx.setExport({
      json: () => ({ transitions: s1.transitions, claims: s1.claims, requirements: s1.requirements }),
      csvRows: () => s1.claims.map((c) => ({ id: c.id, protected: c.protected, status: c.status, species: c.species, interval: c.interval, text: c.text, boundary: c.boundary })),
      cliCommand: "wombmodels evidence-report --ledger config/evidence.json --out artifacts/evidence-explorer",
      briefMarkdown: () => `- **Active View:** Human Transitions (\`${sum.human_transitions_demonstrated}/${sum.human_transitions_total}\` demonstrated; \`5/5 not_reported\`) & Claims (\`${s1.claims.length}\` curated, \`0/3\` protected claims established).`,
    });
    ctx.setStatus("Studio 1: Viewing 5 human transition edges (0/5 demonstrated) and 13 curated claims.");
  }

  function renderSchematicsView() {
    const pickBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Schematic Revision" })]);
    const obsAlertBox = el("div", { class: "banner banner-amber" });
    const stageHost = el("div", { class: "schematic-stage" });
    const inspectorCard = el("div", { class: "card-subtle" });
    const notesList = el("ul", { class: "small muted", style: "margin:8px 0 0;padding-left:20px;" });

    const btns = [];
    function drawSchematic(idx) {
      activeSchematicIdx = idx;
      btns.forEach((b, i) => b.classList.toggle("active", i === idx));
      const sch = s1.schematics[idx];
      const byId = Object.fromEntries(sch.layout.components.map((c) => [c.id, c]));
      const hasLumpedInlineSensors = sch.layout.components.some((c) => c.id === "inline_sensors" || c.id === "sensors");

      obsAlertBox.hidden = !hasLumpedInlineSensors;
      if (hasLumpedInlineSensors) {
        obsAlertBox.innerHTML = "";
        const sensorNodeId = sch.layout.components.find((c) => c.id === "inline_sensors" || c.id === "sensors")?.id || "inline_sensors";
        obsAlertBox.append(
          el("p", { class: "banner-title" }, [
            el("span", { class: "pill pill-amber", text: "OBSERVABILITY DRIFT FLAG" }),
            `Lumped "${sensorNodeId}" node proven rank-deficient (FIM 2/4) in T38 / Modules 3B–3C`,
          ]),
          el("p", { text: `In concept schematic ${sch.id}, a single lumped bulk in-line sensor array leaves umbilical shunt vs membrane fouling and cerebral/visceral redistribution structurally confounded (0.72 nats bulk vs 5,225 nats full, hiding 3.69× cerebral DO₂). Full 4/4 observability requires separate pre-remixing post-oxygenator, regional-branch, and redundant channels.` }),
          ctx.navigateTo
            ? el("div", { style: "margin-top:4px;" }, [
                el("button", {
                  type: "button",
                  class: "chip-btn chip-warn active",
                  text: "Inspect FIM 2→4 & Banana Ridge Proof in Studio 5 →",
                  onClick: () => ctx.navigateTo("ovine", "ridge"),
                }),
              ])
            : null,
        );
      }

      const showComp = (comp) => {
        inspectorCard.innerHTML = "";
        if (!comp) {
          inspectorCard.append(el("p", { class: "small muted", style: "margin:0;", text: "Click any module box in the concept schematic to inspect its lane, category, and incoming/outgoing fluidic, signal, control, or service links." }));
          return;
        }
        const incoming = (sch.layout.connections || []).filter((c) => c.to === comp.id);
        const outgoing = (sch.layout.connections || []).filter((c) => c.from === comp.id);
        const lane = sch.layout.lanes.find((l) => l.id === comp.lane);
        const isLumpedSensor = comp.id === "inline_sensors" || comp.id === "sensors";
        inspectorCard.append(
          el("div", { class: "scope-badges", style: "margin-bottom:6px;" }, [
            el("strong", { text: comp.label.replaceAll("\n", " ") }),
            el("span", { class: "pill pill-accent", text: `kind: ${comp.kind}` }),
            el("span", { class: "pill pill-neutral", text: `lane: ${lane ? lane.label : comp.lane}` }),
            isLumpedSensor ? el("span", { class: "pill pill-rose", text: "FIM RANK-DEFICIENT (2/4) IF LUMPED" }) : null,
          ]),
          isLumpedSensor
            ? el("p", { class: "xs", style: "margin:0 0 8px;color:var(--rose);", text: "Audit caveat: T38, Module 3B (FIM/CRLB), and Wave F Study 3.2 prove that lumped bulk sensors cannot separate shunt from oxygenator fouling or cerebral redistribution without pre-remixing + regional-branch channels." })
            : null,
          el("div", { class: "grid-2" }, [
            el("div", {}, [
              el("h4", { text: `Incoming Links (${incoming.length})` }),
              incoming.length
                ? el("ul", { class: "xs", style: "margin:0;padding-left:18px;" }, incoming.map((c) => el("li", { text: `${byId[c.from]?.label.replaceAll("\n", " ") || c.from} —[${c.kind}: ${c.label || ""}]→` })))
                : el("p", { class: "xs muted", style: "margin:0;", text: "None" }),
            ]),
            el("div", {}, [
              el("h4", { text: `Outgoing Links (${outgoing.length})` }),
              outgoing.length
                ? el("ul", { class: "xs", style: "margin:0;padding-left:18px;" }, outgoing.map((c) => el("li", { text: `→[${c.kind}: ${c.label || ""}]→ ${byId[c.to]?.label.replaceAll("\n", " ") || c.to}` })))
                : el("p", { class: "xs muted", style: "margin:0;", text: "None" }),
            ]),
          ]),
        );
      };

      renderSchematicSvg(stageHost, sch, showComp);
      showComp(null);
      notesList.innerHTML = "";
      for (const n of sch.layout.notes || []) notesList.append(el("li", { text: n }));

      ctx.syncPresetHash(sch.id);
      ctx.setExport({
        json: () => sch,
        csvRows: () => sch.layout.components.map((c) => ({ schematic: sch.id, id: c.id, lane: c.lane, kind: c.kind, label: c.label.replaceAll("\n", " ") })),
        cliCommand: `python3 -m wombmodels.schematics --config ${sch.file} --out artifacts/schematic-${sch.id}`,
        briefMarkdown: () => `- **Active Concept Schematic:** \`${sch.id}\` (${sch.title}; \`${sch.layout.components.length}\` modules, \`${sch.layout.connections.length}\` links; concept planning only).\n- **Observability Audit Flag:** Lumped \`inline_sensors\`/\`sensors\` is proven FIM rank-deficient (\`2/4\`) in \`T38\` / Module \`3B\` / Study \`3.2\`.`,
      });
      ctx.setStatus(`Studio 1: Viewing ${sch.title} (${sch.layout.components.length} modules, ${sch.layout.connections.length} links — concept planning only).`);
    }

    s1.schematics.forEach((sch, i) => {
      const b = el("button", { type: "button", class: "chip-btn", text: `${sch.id.replaceAll("_", " ")} (${sch.layout.components.length} modules)` });
      b.addEventListener("click", () => drawSchematic(i));
      btns.push(b);
      pickBar.append(b);
    });

    viewHost.append(
      el("div", { class: "card stack" }, [
        pickBar,
        obsAlertBox,
        stageHost,
        inspectorCard,
        el("div", {}, [el("h4", { text: "Concept Architecture Boundary Notes" }), notesList]),
      ]),
    );
    drawSchematic(activeSchematicIdx);
  }

  function renderSubView() {
    viewHost.innerHTML = "";
    if (activeSubView === "atlas") renderAtlasView();
    else if (activeSubView === "transitions") renderTransitionsView();
    else renderSchematicsView();
  }

  root.append(chasmBanner, subBar, viewHost);
  container.append(root);
  setSubView(activeSubView);

  return {
    applyPreset(id) {
      const resolved = resolvePresetTarget(id);
      if (!resolved) return;
      if (resolved.schematicIdx !== null) activeSchematicIdx = resolved.schematicIdx;
      setSubView(resolved.subView);
    },
  };
}
