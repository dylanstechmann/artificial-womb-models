// Studio 1: Gestation Evidence & Failure-Wall Atlas + Platform Schematics

import { el, renderSchematicSvg } from "../charts.js";

export function initStudio1(container, data, ctx) {
  const s1 = data.studio_1_evidence_atlas;
  const sum = s1.summary;
  const chasm = sum.human_unbridged_chasm;

  let activeSubView = "atlas"; // atlas | transitions | schematics
  let searchQ = "";
  let selectedSpecies = "ALL";
  let measuredOnly = false;
  let selectedSource = s1.sources[0] || null;
  let activeSchematicIdx = 0;

  container.innerHTML = "";
  const root = el("div", { class: "stack" });

  // 1. Prominent Week 3 -> Week 22 Human Chasm Banner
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
    ctx.syncPresetHash(id);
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
        el("a", { class: "ghost-link", href: s.url, target: "_blank", rel: "noopener noreferrer", text: "Open Source ↗" }),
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
        speciesCardsHost.append(el("div", { class: "card" }, [
          el("div", { class: "card-header" }, [
            el("h3", { text: spItem.species_group }),
            el("span", { class: "pill pill-neutral", text: `${spItem.measured_sources} measured · ${spItem.non_measured_sources} non-measured` }),
          ]),
          el("p", { class: "small muted", style: "margin:0;", text: spItem.failure_wall_summary }),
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
    });
    ctx.setStatus("Studio 1: Viewing 5 human transition edges (0/5 demonstrated) and 13 curated claims.");
  }

  function renderSchematicsView() {
    const pickBar = el("div", { class: "preset-bar" }, [el("span", { class: "bar-label", text: "Schematic Revision" })]);
    const stageHost = el("div", { class: "schematic-stage" });
    const inspectorCard = el("div", { class: "card-subtle" });
    const notesList = el("ul", { class: "small muted", style: "margin:8px 0 0;padding-left:20px;" });

    const btns = [];
    function drawSchematic(idx) {
      activeSchematicIdx = idx;
      btns.forEach((b, i) => b.classList.toggle("active", i === idx));
      const sch = s1.schematics[idx];
      const byId = Object.fromEntries(sch.layout.components.map((c) => [c.id, c]));

      const showComp = (comp) => {
        inspectorCard.innerHTML = "";
        if (!comp) {
          inspectorCard.append(el("p", { class: "small muted", style: "margin:0;", text: "Click any module box in the concept schematic to inspect its lane, category, and incoming/outgoing fluidic, signal, control, or service links." }));
          return;
        }
        const incoming = (sch.layout.connections || []).filter((c) => c.to === comp.id);
        const outgoing = (sch.layout.connections || []).filter((c) => c.from === comp.id);
        const lane = sch.layout.lanes.find((l) => l.id === comp.lane);
        inspectorCard.append(
          el("div", { class: "scope-badges", style: "margin-bottom:6px;" }, [
            el("strong", { text: comp.label.replaceAll("\n", " ") }),
            el("span", { class: "pill pill-accent", text: `kind: ${comp.kind}` }),
            el("span", { class: "pill pill-neutral", text: `lane: ${lane ? lane.label : comp.lane}` }),
          ]),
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

      ctx.setExport({
        json: () => sch,
        csvRows: () => sch.layout.components.map((c) => ({ schematic: sch.id, id: c.id, lane: c.lane, kind: c.kind, label: c.label.replaceAll("\n", " ") })),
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
  setSubView("atlas");

  return {
    applyPreset(id) {
      if (subBtns[id]) setSubView(id);
    },
  };
}
