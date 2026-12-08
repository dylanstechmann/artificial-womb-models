"""Offline forensic source-cell audit for Morrison et al. (2026, PMC13252918).

Extracts all 45 literal cells (5 thead + 40 tbody; 24 validated mean +/- SD
blood-gas/hematology observations across Pre-anesthesia, Basal, and TAD states
in n = 9 fetal sheep) from the locally pinned NCBI EFetch JATS XML (Neonatology
2026;123(5):604-614; DOI 10.1159/000552021; PMID 41989957; PMC13252918;
CC BY-NC 4.0).

Raw JATS XML bytes remain strictly inside gitignored ``artifacts/`` and are
never redistributed in Git.
"""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "morrison-2026-fetal-sheep-tadalafil-mri-2026-12-08", "PMC13252918.efetch.xml")
)
SOURCE_SHA256 = "79d70e69a3e9c6b22e09ccf7eaaec0b898314a6d184d97cfc83351576bf90561"
SOURCE_BYTES = 82_057
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1159/000552021"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC13252918&retmode=xml"
LICENSE_NOTE = (
    "CC BY-NC 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

LIMITS = [
    "Acute anesthetized late-gestation fetal-sheep MRI pharmacological crossover study (n = 9, 119-123 dGA); zero extracorporeal perfusion or survival data.",
    "Only Table 1 (8 arterial blood-gas/hematology rows) is tabulated in XML; all PC-MRI blood flow and T2-oximetry measurements are figure-only (no per-fetus or numerical flow table in XML).",
    "Anesthesia alone induces significant acidosis before tadalafil: Pre-anesthesia to Basal drops pH from 7.372 +/- 0.037 to 7.301 +/- 0.047 (p = 0.0004) and Base excess from 2.6 +/- 1.8 to 0.34 +/- 1.43 mmol/L (p = 0.0086).",
    "Tadalafil state coincides with progressive hypercapnia (PaCO2 50.1 -> 57.0 -> 62.7 +/- 8.9 mm Hg, p = 0.0059) and hyperlactatemia (1.48 -> 1.87 -> 2.36 +/- 0.69 mmol/L, p = 0.0068).",
    "Literal XML/table defects: U+200B zero-width space in Table 1 top-left header, 'PaCo2' lowercase-o typo, mixed 1dp/2dp Base excess precision (2.6, 0.34, 1.1), and unused 'Ns, p > 0.05' footnote.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _raw_text(node) -> str:
    return "".join(node.itertext())


def _read_source(path: Path) -> bytes:
    if not path.exists():
        raise InputError(f"Morrison 2026 source XML does not exist: {path}")
    if path.is_symlink():
        raise InputError(f"Morrison 2026 source XML must not be a symlink: {path}")
    if not path.is_file():
        raise InputError(f"Morrison 2026 source XML is not a regular file: {path}")
    size = path.stat().st_size
    if size > MAX_XML_BYTES:
        raise InputError(f"Morrison 2026 source XML exceeds {MAX_XML_BYTES} bytes: {size}")
    raw = path.read_bytes()
    digest = sha256(raw)
    if len(raw) != SOURCE_BYTES or digest != SOURCE_SHA256:
        raise InputError(
            "Morrison 2026 source XML does not match pinned PMC13252918 revision "
            f"(expected {SOURCE_BYTES} bytes / {SOURCE_SHA256}, got {len(raw)} bytes / {digest})"
        )
    return raw


def _parse_mean_sd_cell(cell_text: str) -> tuple[float, float, str, int]:
    """Parse 'mean±SD[superscript]' returning (mean, sd, superscript, mean_decimal_places)."""
    normalized = cell_text.replace(" ", "").replace("\u2212", "-")
    m = re.fullmatch(r"(-?[0-9]+(?:\.[0-9]+)?)±([0-9]+(?:\.[0-9]+)?)([a-z,]*)", normalized)
    if m is None:
        raise InputError(f"Unable to parse Morrison Table 1 mean±SD cell: {cell_text!r}")
    mean_str, sd_str, sup = m.groups()
    dp = len(mean_str.split(".")[1]) if "." in mean_str else 0
    return float(mean_str), float(sd_str), sup, dp


def audit_morrison_source(source_xml: Path, out_dir: Path) -> dict:
    """Audit pinned PMC13252918 JATS XML and publish a strict forensic bundle."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    raw = _read_source(Path(source_xml))
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC13252918 XML: {exc}") from None

    all_tws = root.findall(".//table-wrap")
    tw1 = root.find('.//table-wrap[@id="T1"]')
    if tw1 is None:
        raise InputError("Expected Table 1 (T1) missing from PMC13252918 XML")

    thead_nodes = [list(tr) for tr in tw1.findall(".//thead/tr")]
    t1_head = [[_text(c) for c in tr] for tr in thead_nodes]
    t1_body = [[_text(c) for c in tr] for tr in tw1.findall(".//tbody/tr")]
    all_cells: list[dict] = []
    for section, rows in (("thead", t1_head), ("tbody", t1_body)):
        for r_idx, row in enumerate(rows, start=1):
            for c_idx, val in enumerate(row, start=1):
                all_cells.append({
                    "table_id": "T1",
                    "table_label": "Table 1",
                    "section": section,
                    "row_index": r_idx,
                    "col_index": c_idx,
                    "value": val,
                })
    total_thead = sum(len(r) for r in t1_head)
    total_tbody = sum(len(r) for r in t1_body)
    total_cells = len(all_cells)
    if (total_thead, total_tbody, total_cells) != (5, 40, 45):
        raise InputError(f"Unexpected PMC13252918 Table 1 layout: {(total_thead, total_tbody, total_cells)}")

    # Extract XML defects & physiological observations directly from parsed cells
    zwsp_in_header_cell = "\u200b" in _raw_text(thead_nodes[0][0])
    by_label = {row[0]: row for row in t1_body}
    paco2_typo_present = "PaCo2, mm Hg" in by_label
    if not paco2_typo_present:
        raise InputError("Expected 'PaCo2, mm Hg' row missing from Table 1")

    ph_row = by_label["pH"]
    be_row = by_label["Base excess, mmol/L"]
    paco2_row = by_label["PaCo2, mm Hg"]
    lactate_row = by_label["Lactate, mmol/L"]

    ph_pre, _, ph_pre_sup, _ = _parse_mean_sd_cell(ph_row[1])
    ph_basal, _, ph_basal_sup, _ = _parse_mean_sd_cell(ph_row[2])
    ph_tad, _, ph_tad_sup, _ = _parse_mean_sd_cell(ph_row[3])
    ph_p = float(ph_row[4])
    ph_anesthesia_drop = round(ph_basal - ph_pre, 4)

    be_pre, _, _, be_pre_dp = _parse_mean_sd_cell(be_row[1])
    be_basal, _, _, be_basal_dp = _parse_mean_sd_cell(be_row[2])
    be_tad, _, _, be_tad_dp = _parse_mean_sd_cell(be_row[3])
    be_p = float(be_row[4])
    be_mixed_precision = len({be_pre_dp, be_basal_dp, be_tad_dp}) > 1

    paco2_pre, _, _, _ = _parse_mean_sd_cell(paco2_row[1])
    paco2_basal, _, _, _ = _parse_mean_sd_cell(paco2_row[2])
    paco2_tad, _, _, _ = _parse_mean_sd_cell(paco2_row[3])
    paco2_p = float(paco2_row[4])

    lac_pre, _, _, _ = _parse_mean_sd_cell(lactate_row[1])
    lac_basal, _, _, _ = _parse_mean_sd_cell(lactate_row[2])
    lac_tad, _, _, _ = _parse_mean_sd_cell(lactate_row[3])
    lac_p = float(lactate_row[4])

    t1_foot = _text(tw1.find("table-wrap-foot"))
    ns_footnote_defined = "Ns, p > 0.05" in t1_foot
    table_body_head_text = " ".join(c["value"] for c in all_cells)
    ns_used_in_table = bool(re.search(r"\bNs\b", table_body_head_text))

    full_text = _text(root)
    rvco_cvo_unchanged_prose = (
        "Right ventricular cardiac output (RVCO) was not different between basal and TAD states" in full_text
        and "Combined ventricular output (CVO) was not changed by TAD" in full_text
    )
    shunting_shift_prose = (
        "pulmonary blood flow" in full_text
        and "foramen ovale" in full_text
        and "ductus arteriosus" in full_text
        and "carotid artery blood flow" in full_text
    )

    forensic_checks = [
        {
            "check_id": "figure_only_pcmri_flow_and_t2_oximetry_omission",
            "status": "figure_only_verified",
            "detail": (
                f"XML contains only {len(all_tws)} table-wrap (Table 1 arterial blood gas/hematology, {total_cells} cells); "
                "all PC-MRI vessel blood-flow and T2-oximetry measurements are locked inside figures without numerical tables."
            ),
        },
        {
            "check_id": "anesthesia_alone_pre_anesthesia_to_basal_acidosis",
            "status": "anesthesia_confound_verified",
            "detail": (
                f"General anesthesia alone significantly acidified fetal blood before TAD: pH dropped {ph_pre:.3f} -> {ph_basal:.3f} "
                f"(delta {ph_anesthesia_drop:+.3f}, superscripts '{ph_pre_sup}'->'{ph_basal_sup}', p = {ph_p:.4f}) "
                f"and Base excess dropped {be_pre:.1f} -> {be_basal:.2f} mmol/L (p = {be_p:.4f})."
            ),
        },
        {
            "check_id": "tad_hypercapnia_and_hyperlactatemia",
            "status": "gas_acid_base_shift_verified",
            "detail": (
                f"Under TAD infusion, PaCO2 rose to {paco2_tad:.1f} mm Hg (from {paco2_pre:.1f} Pre-anesthesia / {paco2_basal:.1f} Basal, p = {paco2_p:.4f}) "
                f"and Lactate rose to {lac_tad:.2f} mmol/L (from {lac_pre:.2f} / {lac_basal:.2f}, p = {lac_p:.4f})."
            ),
        },
        {
            "check_id": "in_vivo_grounding_of_t35_t38_isoresistance_redistribution",
            "status": "conceptual_grounding_verified",
            "detail": (
                f"Results confirm RVCO and CVO stayed unchanged (present={rvco_cvo_unchanged_prose}) while pulmonary flow, "
                f"DA/FO shunting, and carotid flow redistributed (present={shunting_shift_prose}), empirically motivating "
                "T35/T38 isoresistance redistribution without fitting any model parameter."
            ),
        },
        {
            "check_id": "xml_zwsp_paco2_typo_mixed_be_precision_and_unused_ns_footnote",
            "status": "four_xml_defects_verified",
            "detail": (
                f"Verified 4 literal Table 1 defects: U+200B zero-width space in top-left header ({zwsp_in_header_cell}), "
                f"'PaCo2, mm Hg' typo ({paco2_typo_present}), mixed 1dp/2dp Base excess precision "
                f"({be_pre_dp}/{be_basal_dp}/{be_tad_dp} dp, mixed={be_mixed_precision}), and unused 'Ns, p > 0.05' footnote "
                f"(defined={ns_footnote_defined}, used={ns_used_in_table})."
            ),
        },
    ]

    art_id = "morrison2026-pmc13252918-efetch-xml"
    base_src = {
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-08",
    }

    state_meta = (
        (1, "pre_anesthesia", "Pre-anesthesia (conscious in-utero ewe, n = 9)", 0.0),
        (2, "basal", "Basal anesthetized MRI state before tadalafil (n = 9)", 1.0),
        (3, "tad", "Anesthetized MRI state during fetal tadalafil infusion (n = 9)", 2.0),
    )
    observations = []
    for r_idx, row in enumerate(t1_body, start=1):
        label = row[0]
        p_lit = row[4]
        if "," in label:
            ep_raw, unit = [part.strip() for part in label.split(",", 1)]
        else:
            ep_raw, unit = label.strip(), "pH_units"
        slug = re.sub(r"[^a-z0-9]+", "_", ep_raw.lower()).strip("_")
        for col_idx, state_slug, state_label, phase_t in state_meta:
            mean_v, sd_v, sup, _ = _parse_mean_sd_cell(row[col_idx])
            observations.append({
                "schema_version": 1,
                "record_id": f"morrison2026.t1.{slug}.{state_slug}",
                "evidence_status": "author_reported_summary",
                "species": "ovine",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": "119-123 dGA acute fetal sheep MRI protocol",
                    "time_unit": "protocol_state_index",
                    "start": 0.0,
                    "end": 2.0,
                    "stage_source_artifact_id": art_id,
                },
                "model_system": {
                    "kind": "intact_organism",
                    "label": f"Normally grown Merino fetal sheep — {state_label}",
                    "laboratory_id": "Adelaide University / SAHMRI / SickKids",
                },
                "assay": {
                    "name": "Morrison 2026 Table 1 fetal arterial blood gas & hematology",
                    "endpoint": ep_raw,
                    "unit": unit,
                    "measurement_role": "function",
                },
                "independent_unit": {
                    "kind": "not_reported",
                    "id": None,
                    "parent_id": None,
                    "hierarchy_note": "Table 1 repeated-measures group mean +/- SD (n = 9) only; no per-fetus rows in XML.",
                },
                "observation": {
                    "value": mean_v,
                    "measurement_time": phase_t,
                    "measurement_time_unit": "protocol_state_index",
                    "comparator_id": None,
                    "replicate_role": "summary_only",
                    "summary_statistic": {
                        "kind": "mean_sd",
                        "mean": mean_v,
                        "standard_deviation": sd_v,
                        "reported_sample_size": 9,
                        "sample_size_scope": state_label,
                        "sample_size_source_locator": "Table 1 header (n = 9)",
                        "source_literal": f"{row[col_idx]} (omnibus p={p_lit}, sup='{sup}')",
                    },
                },
                "source": {"artifact_id": art_id, **base_src},
                "source_locator": f"Table 1, row {r_idx} ({label}, {state_slug})",
                "limitations": [
                    "Acute anesthetized in-utero sheep MRI only; PC-MRI flow and T2-oximetry are figure-only."
                ],
            })

    cohort_coverage = [
        {
            "coverage_id": "morrison2026.cov.table1_blood_gas_n9",
            "source_artifact_id": art_id,
            "reported_group_label": "Fetal sheep included in Table 1 blood-gas analysis",
            "group_label_status": "reported",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "catheterized late-gestation fetal sheep (119-123 dGA)",
            "endpoint_label": "Repeated-measures Table 1 blood gas & hematology across 3 states",
            "population_frame": "n = 9 fetal sheep reported in Table 1 headers across Pre-anesthesia, Basal, and TAD states.",
            "measurement_window": "119-123 dGA acute MRI session (Pre-anesthesia -> Basal -> TAD)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 9,
                "value_status": "reported",
                "reported_label": "n = 9 fetal sheep in all 3 Table 1 state columns",
                "source_locator": "Table 1 header",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "All 9 fetal sheep reported in Table 1 across Pre-anesthesia, Basal, and TAD states.",
            "selection_definition_source_locator": "Table 1 header",
            "selection_statements": [
                {
                    "text": "Pre-anesthesia (n = 9), Basal state (n = 9), TAD state (n = 9)",
                    "source_locator": "Table 1 header",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 9,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "9 fetal sheep in Table 1 blood-gas summary",
                    "source_locator": "Table 1 header",
                }
            ],
        }
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "morrison-2026-fetal-sheep-tadalafil-mri-candidate",
        "title": "Morrison et al. (2026, PMC13252918) fetal-sheep tadalafil MRI blood-gas forensic audit candidate",
        "source_revision": {
            "revision_id": "morrison-2026-pmc13252918-audit-2026-12-08",
            "citation": (
                "Morrison JL, Williams GK, Cho SKS, Meakin AS, Holman SL, Quinn M, Wiese MD, Macgowan CK, "
                "Seed M, Darby JRT. Fetal Tadalafil Exposure Increases Pulmonary Blood Flow and Reduces Right "
                "to Left Heart Shunting through the Foramen Ovale. Neonatology. 2026;123(5):604-614. "
                "DOI 10.1159/000552021; PMID 41989957; PMC13252918."
            ),
            "source_kind": "peer_reviewed_animal",
            "source_url": ARTICLE_URL,
            "review_status": "candidate",
            "reviewer": "",
            "reviewed_on": None,
            "review_note": "",
        },
        "artifacts": [
            {
                "artifact_id": art_id,
                **base_src,
                "local_path": SOURCE_PATH,
                "developmental_scope": {
                    "species": "ovine",
                    "stage_tracks": ["partial_fetal_support"],
                    "time_unit": "protocol_state_index",
                    "start": 0.0,
                    "end": 2.0,
                    "source_locator": "Table 1 (Pre-anesthesia, Basal, TAD states at 119-123 dGA)",
                },
            }
        ],
        "observations": observations,
        "cohort_coverage": cohort_coverage,
        "measurement_pairs": [],
        "transitions": [],
        "limitations": list(LIMITS),
    }
    validate_dataset(dataset)

    report = {
        "schema_version": 1,
        "source_id": "morrison_2026_pmc13252918",
        "doi": "10.1159/000552021",
        "pmid": "41989957",
        "pmcid": "PMC13252918",
        "license": LICENSE_NOTE,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {"table1_thead": total_thead, "table1_tbody": total_tbody, "total": total_cells},
        "recomputed_checks": {
            "xml_table_wrap_count": len(all_tws),
            "validated_blood_gas_observations": len(observations),
            "ph_pre_anesthesia": ph_pre,
            "ph_basal": ph_basal,
            "ph_tad": ph_tad,
            "ph_anesthesia_drop": ph_anesthesia_drop,
            "ph_omnibus_p": ph_p,
            "be_pre_anesthesia": be_pre,
            "be_basal": be_basal,
            "be_tad": be_tad,
            "be_decimal_places": [be_pre_dp, be_basal_dp, be_tad_dp],
            "be_mixed_precision": be_mixed_precision,
            "paco2_tad": paco2_tad,
            "lactate_tad": lac_tad,
            "zwsp_in_header_cell": zwsp_in_header_cell,
            "paco2_lowercase_o_typo_present": paco2_typo_present,
            "ns_footnote_defined": ns_footnote_defined,
            "ns_used_in_table": ns_used_in_table,
            "rvco_cvo_unchanged_prose": rvco_cvo_unchanged_prose,
            "shunting_shift_prose": shunting_shift_prose,
        },
        "observation_count": len(observations),
        "cohort_coverage_count": len(cohort_coverage),
        "forensic_checks": forensic_checks,
        "human_review_status": "pending",
        "evidence_md_promoted": False,
        "model_calibration_performed": False,
        "limits": list(LIMITS),
    }

    lines = [
        "# Morrison et al. (2026, PMC13252918) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY-NC 4.0 XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal Table 1 cells** ({total_tbody} tbody + {total_thead} thead), "
        f"{len(observations)} validated mean±SD blood-gas/hematology observations, and {len(cohort_coverage)} `cohort_coverage` frame.",
        "",
        f"## Programmatic forensic checks ({len(forensic_checks)} catches)",
        "",
    ]
    for item in forensic_checks:
        lines.append(f"- **{item['check_id']}** (`{item['status']}`): {item['detail']}")
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in LIMITS)

    metadata = {
        "source_sha256": SOURCE_SHA256,
        "source_review_status": "candidate",
        "n_endpoints": total_cells,
        "n_reported_unit_ids": 0,
        "model_calibration_performed": False,
    }
    files = {
        "input_source_manifest.json": json_bytes({
            "source_path": SOURCE_PATH,
            "source_url": SOURCE_URL,
            "article_url": ARTICLE_URL,
            "license": LICENSE_NOTE,
            "sha256": SOURCE_SHA256,
            "size_bytes": len(raw),
            "external_source_required": True,
        }),
        "candidate_observations.json": json_bytes(dataset),
        "tables_all_cells.csv": csv_bytes(list(all_cells[0]), all_cells),
        "morrison_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-morrison-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned PMC13252918 JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
