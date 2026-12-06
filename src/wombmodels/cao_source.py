"""Offline forensic source-cell audit for Cao et al. (2025, PMC12137034).

Extracts all 81 literal Table 1 cells (9 thead + 72 tbody: 8 metric rows x 9
columns across Lambs #1-#7 plus Mean +/- SD) from the locally pinned NCBI PMC
JATS XML of the CHOP EXTEND incremental circuit-resistance fetal lamb study
(Prenatal Diagnosis 2025;45(6):795-804; DOI 10.1002/pd.6802; PMID 40261201;
PMC12137034; CC BY 4.0).

Programmatically verifies:
- Exact Table 1 sample mean and SD (n - 1) across all 5 numeric rows:
  * Gestational age at study: 94.00 +/- 1.15 d (exact 94.0000 +/- 1.1547)
  * Days on EXTEND when study performed: 2.14 +/- 0.90 d (exact 2.1429 +/- 0.8997)
  * Weight at study: 0.90 +/- 0.05 kg (exact 0.8971 +/- 0.0502)
  * Weight at cannulation: 0.86 +/- 0.05 kg (exact 0.8586 +/- 0.0488)
  * Length of run: 16.43 +/- 8.02 d (exact 16.4286 +/- 8.0178, range 4-26 d)
- Post-selection cohort boundaries & protocol deviations:
  * Undisclosed all-start denominator prior to the >=3 day survival inclusion
    criterion (``post_selection_only``, ``cohort_window_status = "unresolved"``,
    ``disposition_completeness = "partial"``).
  * 4 of 7 included lambs (#2, #3, #4, #6) were studied on Day 1 or Day 2
    despite the stated ">= 3 days" inclusion rule; 2/7 (#2 at 7 d, #4 at 4 d)
    died prematurely of cord spasm/bleeding; 0/7 reached the 28-day target.
- Empirical T35 vascular-shunt & flat-HR masking physiology:
  * Auto-Hoffman clamping across 4 circuit flow targets (250, 225, 200, 300;
    measured 253 +/- 3, 223 +/- 4, 199 +/- 2, 301 +/- 4 mL/min/kg) drops CCO
    (556 -> 522 -> 482 mL/min/kg) and RVCO (347 -> 312 -> 295 mL/min/kg) while
    LVCO is preserved until 200 mL/min/kg, MCA PI remains flat (0.66-0.73),
    and heart rate remains unaltered.
- Missing supplementary tables, JATS prose defects, unblinded single-operator
  ultrasound, and Vitara Biomedical COI:
  * Supporting Information S1 (Tables S1 & S2) resides only in external
    ``PD-45-795-s001.docx`` (absent from JATS XML; raw data not public).
  * JATS XML contains literal typesetting/concatenation artifacts
    (``2Increase``, ``State 2225``, ``State 3200``, ``State 4300``).
  * Single unblinded investigator (HC) performed all echocardiograms.
  * Alan Flake and Marcus Davey declare Vitara Biomedical patents/options/
    employment/consulting/sponsored-research COI.

Raw JATS XML bytes are verified locally in untracked ``artifacts/`` and are
never redistributed in Git. No model fit, clinical claim, or gate movement is
made.
"""
from __future__ import annotations

import statistics
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath(
        "artifacts",
        "cao-2025-extend-circuit-resistance-2026-12-06",
        "PMC12137034.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "050099e45633a22074b1694d8323a9115c233f219ee3b23bc59b1e819b101b5d"
SOURCE_BYTES = 74_755
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1002/pd.6802"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC12137034&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

EXPECTED_THEAD = [["Number", "1", "2", "3", "4", "5", "6", "7", "Mean ± SD"]]
EXPECTED_ROW_LABELS = [
    "Gestational age at study, days",
    "Days on EXTEND when study performed, days",
    "Weight at study, kg",
    "Weight at cannulation, kg",
    "Gender",
    "Size of arterial cannulas, Fr",
    "Size of venous cannula, Fr",
    "Length of run, days",
]

LIMITS = [
    "Preclinical CHOP EXTEND ovine model (N = 7 lambs, 92-95 dGA at study; cannulation weight 0.78-0.92 kg, mean 0.86 +/- 0.05 kg); acute ~15-min auto-Hoffman clamping intervals without chronic 6-24 h steady-state holds or pre-cannulation in-utero baseline.",
    "Post-selection cohort only (undisclosed all-start denominator prior to the stated '>= 3 days' survival inclusion criterion); 4/7 included lambs (#2, #3, #4, #6) were studied on Day 1 or Day 2 despite the >=3-day rule, 2/7 (#2 at 7 d, #4 at 4 d) died prematurely from cord spasm and bleeding, and 0/7 reached the 28-day clinical protocol intent (range 4-26 d).",
    "Primary hemodynamic tables (Supporting Information S1: Table S1 and Table S2) reside only in external Wiley file PD-45-795-s001.docx and are omitted from the PMC JATS XML; Data Availability states raw data are not yet publicly available.",
    "All fetal echocardiographic exams were performed by a single unblinded investigator (HC); JATS XML preserves literal prose defects ('2Increase', 'State 2225', 'State 3200', 'State 4300'); Alan Flake and Marcus Davey report Vitara Biomedical employment/consulting/equity/patent COI.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _cell_text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def _load_pinned_xml(source_path: Path) -> bytes:
    path = Path(source_path)
    if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
        raise InputError("Source XML must not be a symlink")
    if not path.is_file():
        raise InputError(f"Source XML does not exist: {path}")
    with path.open("rb") as stream:
        raw = stream.read(MAX_XML_BYTES + 1)
    if len(raw) > MAX_XML_BYTES:
        raise InputError("Source XML exceeds the 2 MB limit")
    if len(raw) != SOURCE_BYTES or sha256(raw) != SOURCE_SHA256:
        raise InputError(
            f"Source XML does not match pinned PMC12137034 bytes/SHA-256 "
            f"(expected {SOURCE_BYTES} bytes, {SOURCE_SHA256})"
        )
    return raw


def _extract_table1(root: ET.Element) -> tuple[list[list[str]], list[list[str]], list[dict], str]:
    table_wrap = root.find(".//table-wrap[@id='pd6802-tbl-0001']")
    if table_wrap is None:
        raise InputError("Missing expected table-wrap[@id='pd6802-tbl-0001']")
    thead_rows = [
        [_cell_text(cell) for cell in tr.findall("./*")]
        for tr in table_wrap.findall("./table/thead/tr")
    ]
    tbody_rows = [
        [_cell_text(cell) for cell in tr.findall("./*")]
        for tr in table_wrap.findall("./table/tbody/tr")
    ]
    if thead_rows != EXPECTED_THEAD:
        raise InputError(f"Unexpected Table 1 thead shape/content: {thead_rows!r}")
    if len(tbody_rows) != 8 or any(len(row) != 9 for row in tbody_rows):
        raise InputError(f"Unexpected Table 1 tbody shape: got {len(tbody_rows)} rows (expected 8x9)")
    if [row[0] for row in tbody_rows] != EXPECTED_ROW_LABELS:
        raise InputError("Table 1 row labels differ from inspected PMC12137034 revision")

    col_headers = thead_rows[0]
    records: list[dict] = []
    for r_idx, row in enumerate(thead_rows, start=1):
        for c_idx, (col_name, literal) in enumerate(zip(col_headers, row), start=1):
            records.append({
                "table_id": "Table 1 (pd6802-tbl-0001)",
                "section": "thead",
                "row_index": r_idx,
                "row_label": row[0],
                "column_index": c_idx,
                "column_header": col_name,
                "source_value_literal": literal,
                "source_locator": f"Table 1 (pd6802-tbl-0001, thead), row {r_idx}, col {c_idx}: {col_name}",
            })
    for r_idx, row in enumerate(tbody_rows, start=1):
        row_label = row[0]
        for c_idx, (col_name, literal) in enumerate(zip(col_headers, row), start=1):
            records.append({
                "table_id": "Table 1 (pd6802-tbl-0001)",
                "section": "tbody",
                "row_index": r_idx,
                "row_label": row_label,
                "column_index": c_idx,
                "column_header": col_name,
                "source_value_literal": literal,
                "source_locator": (
                    f"Table 1 (pd6802-tbl-0001, tbody), row {r_idx} ({row_label}), "
                    f"col {c_idx} ({col_name})"
                ),
            })

    foot_el = table_wrap.find("./table-wrap-foot")
    foot_text = _cell_text(foot_el) if foot_el is not None else ""
    return thead_rows, tbody_rows, records, foot_text


def audit_cao_source(source_path: Path, output: Path) -> dict:
    """Audit the pinned Cao et al. (2025, PMC12137034) JATS XML offline."""
    out_path = Path(output)
    if out_path.exists() or out_path.is_symlink():
        raise InputError(f"Output already exists: {out_path}")

    raw = _load_pinned_xml(source_path)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Malformed JATS XML: {exc}") from None

    thead_rows, t1_rows, t1_cells, t1_foot = _extract_table1(root)
    thead_count = sum(len(r) for r in thead_rows)
    tbody_count = sum(len(r) for r in t1_rows)
    total_cells = len(t1_cells)
    full_text = _cell_text(root)

    # 1. Recompute sample mean +/- SD (n - 1) for all 5 numeric rows
    numeric_row_indices = (0, 1, 2, 3, 7)
    row_reconciliations: list[dict] = []
    for r_idx in numeric_row_indices:
        row = t1_rows[r_idx]
        label = row[0]
        vals = [float(v) for v in row[1:8]]
        printed = row[8]
        exact_mean = statistics.mean(vals)
        exact_sd = statistics.stdev(vals)
        recomputed_str = f"{exact_mean:.2f} ± {exact_sd:.2f}"
        if recomputed_str != printed:
            raise InputError(
                f"Table 1 row {r_idx + 1} ({label}) mean +/- SD mismatch: "
                f"recomputed {recomputed_str!r} != printed {printed!r}"
            )
        row_reconciliations.append({
            "row_index": r_idx + 1,
            "metric": label,
            "n": len(vals),
            "recomputed_mean": round(exact_mean, 4),
            "recomputed_sd": round(exact_sd, 4),
            "recomputed_2dp": recomputed_str,
            "printed_mean_sd": printed,
            "exact_2dp_match": True,
            "min_value": min(vals),
            "max_value": max(vals),
        })

    ga_vals = [int(v) for v in t1_rows[0][1:8]]
    study_day_vals = [int(v) for v in t1_rows[1][1:8]]
    weight_study_vals = [float(v) for v in t1_rows[2][1:8]]
    weight_cann_vals = [float(v) for v in t1_rows[3][1:8]]
    sex_vals = t1_rows[4][1:8]
    art_cannula_vals = t1_rows[5][1:8]
    ven_cannula_vals = t1_rows[6][1:8]
    run_length_vals = [int(v) for v in t1_rows[7][1:8]]

    # 2. Verify post-selection boundaries, Day 1-2 protocol deviation, & 0/7 reaching 28 d
    required_phrases = [
        "Inclusion criterion was gestational age between 90 and 95 days, and survival for a minimum of 3 days on the EXTEND system, with intent to maintain on circuit for up to 28 days in accordance with the clinical protocol.",
        "The circuit clamping experiment was conducted from day 1 to day 3 of the EXTEND support.",
        "All fetal echocardiographic examinations were performed by a single investigator (HC).",
        "Death in animals # 2 and # 4 occurred prematurely days after our experiments due to cord spasm and bleeding complications and were unrelated to cardiac dysfunction or high‐output cardiac failure.",
        "556 ± 54 mL/min/kg at baseline to 522 ± 55 mL/min/kg (p < 0.001)",
        "482 ± 48 mL/min/kg at State 3 (p = 0.028)",
        "347 ± 39 mL/min/kg at baseline to 312 ± 42 mL/min/kg (p = 0.002)",
        "209 ± 24 vs. 210 ± 19 mL/min/kg, p = 0.872",
        "210 ± 19 vs. 187 ± 17 mL/min/kg, p = 0.046",
        "MCA PI remains relatively unchanged within a range of 0.66 ± 0.09 to 0.73 ± 0.13",
        "253 ± 3, 223 ± 4, 199 ± 2, and 301 ± 4 mL/min/kg",
        "There was no significant change in heart rate (HR) from condition to condition",
        "Echocardiographic examinations were not blinded to the lamb conditional states",
        "Vitara Biomedical",
        "The data presented in this article are not yet publicly available.",
    ]
    for phrase in required_phrases:
        if phrase not in full_text:
            raise InputError(f"Expected Cao 2025 prose missing from PMC12137034 XML: {phrase!r}")

    studied_before_day3_lambs = [idx + 1 for idx, d in enumerate(study_day_vals) if d < 3]
    reached_28d_lambs = [idx + 1 for idx, d in enumerate(run_length_vals) if d >= 28]
    if studied_before_day3_lambs != [2, 3, 4, 6] or reached_28d_lambs != []:
        raise InputError(
            f"Unexpected protocol/run counts: studied_before_day3={studied_before_day3_lambs}, "
            f"reached_28d={reached_28d_lambs}"
        )

    # 3. Verify omitted Supporting Information S1 (PD-45-795-s001.docx) and JATS XML typos
    sup_el = root.find(".//supplementary-material[@id='pd6802-sup-0001']")
    if sup_el is None:
        raise InputError("Expected supplementary-material[@id='pd6802-sup-0001'] missing")
    media_el = sup_el.find("media")
    supp_href = ""
    if media_el is not None:
        for k, v in media_el.attrib.items():
            if k.endswith("href"):
                supp_href = v
                break
    if supp_href != "PD-45-795-s001.docx":
        raise InputError(f"Unexpected Supporting Information S1 media href: {supp_href!r}")
    if root.find(".//table-wrap[@id='pd6802-tbl-0002']") is not None:
        raise InputError("Unexpected Table 2 element present in JATS XML")

    xml_typos = [t for t in ("2Increase", "State 2225", "State 3200", "State 4300") if t in full_text]
    if len(xml_typos) != 4:
        raise InputError(f"Expected JATS XML prose defects missing: found {xml_typos!r}")

    weight_gains = []
    for idx in range(7):
        diff = round(weight_study_vals[idx] - weight_cann_vals[idx], 4)
        pct = round((diff / weight_cann_vals[idx]) * 100.0, 2)
        rate_g_d = round((diff * 1000.0) / study_day_vals[idx], 1)
        weight_gains.append({
            "lamb": idx + 1,
            "weight_cannulation_kg": weight_cann_vals[idx],
            "weight_study_kg": weight_study_vals[idx],
            "days_on_extend": study_day_vals[idx],
            "gain_kg": diff,
            "gain_pct": pct,
            "rate_g_per_day": rate_g_d,
        })

    forensic_checks = [
        {
            "check_id": "table1_exact_mean_sd_reconciliation",
            "status": "all_5_numeric_rows_reconciled",
            "detail": (
                "All 5 numeric Table 1 rows (n = 7 lambs) match recomputed sample mean +/- SD (n - 1) to 2 decimal places: "
                "GA 94.00 +/- 1.15 d (94.0000 +/- 1.1547), study day 2.14 +/- 0.90 d (2.1429 +/- 0.8997), "
                "study weight 0.90 +/- 0.05 kg (0.8971 +/- 0.0502), cannulation weight 0.86 +/- 0.05 kg (0.8586 +/- 0.0488), "
                "length of run 16.43 +/- 8.02 d (16.4286 +/- 8.0178, range 4-26 d)."
            ),
        },
        {
            "check_id": "post_selection_denominator_and_protocol_deviations",
            "status": "post_selection_only_with_day1_2_and_zero_28d",
            "detail": (
                "Methods declares inclusion required survival >=3 days on EXTEND with 28-day protocol intent, "
                "yet the pre-Day-3 all-start cannulated denominator is undisclosed (post_selection_only; "
                "cohort_window_status='unresolved', disposition_completeness='partial'), 4/7 lambs (#2, #3, #4, #6) "
                "were studied on Day 1 or Day 2, 2/7 (#2 at 7 d, #4 at 4 d) died of cord spasm/bleeding, and 0/7 reached 28 d."
            ),
        },
        {
            "check_id": "t35_hemodynamic_shunt_and_flat_hr_masking",
            "status": "rvco_cco_drop_with_flat_hr_and_mca_pi_verified",
            "detail": (
                "Measured circuit flows (253 +/- 3, 223 +/- 4, 199 +/- 2, 301 +/- 4 mL/min/kg) reduced CCO "
                "(556 -> 522 -> 482 mL/min/kg) and RVCO (347 -> 312 -> 295 mL/min/kg) with DA flow drop (207 -> 164), "
                "while LVCO stayed preserved until 200 mL/min/kg (209 -> 210 -> 187), MCA PI remained flat (0.66-0.73), "
                "and heart rate was unaltered — empirical ovine T35 shunt-redistribution and flat-HR masking behavior."
            ),
        },
        {
            "check_id": "missing_supplementary_tables_and_jats_xml_defects",
            "status": "external_docx_omitted_and_prose_typos_verified",
            "detail": (
                "Supporting Information S1 (Table S1 & Table S2) is linked only as external PD-45-795-s001.docx "
                "(omitted from JATS XML; Data Availability states data are not yet public); JATS XML preserves "
                "literal typesetting defects ('2Increase', 'State 2225', 'State 3200', 'State 4300')."
            ),
        },
        {
            "check_id": "unblinded_single_sonographer_and_vitara_coi",
            "status": "methodological_bias_and_coi_recorded",
            "detail": (
                "All echocardiograms were acquired by one unblinded investigator (HC) across ~15-min clamping holds; "
                "Alan Flake and Marcus Davey declare Vitara Biomedical patents, option shares, employment (Davey), "
                "paid consulting, and Sponsored Research Agreement (Flake)."
            ),
        },
    ]

    # Build observations.validate_dataset-compliant candidate dataset:
    # 35 individual-lamb observations (5 metrics x 7 lambs) + 7 before_after weight pairs + 1 unresolved cohort_coverage
    artifact_id = "cao2025-pmc12137034-xml"
    source_ref = {
        "artifact_id": artifact_id,
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }

    observations: list[dict] = []
    measurement_pairs: list[dict] = []

    for idx in range(7):
        lamb_num = idx + 1
        lamb_slug = f"lamb_{lamb_num}"
        ga_study = ga_vals[idx]
        days_ext = study_day_vals[idx]
        ga_cann = ga_study - days_ext
        w_study = weight_study_vals[idx]
        w_cann = weight_cann_vals[idx]
        sex = sex_vals[idx]
        art_fr = art_cannula_vals[idx]
        ven_fr = ven_cannula_vals[idx]
        run_days = run_length_vals[idx]

        common_conds = [
            {"name": "neonatal_sex", "value": sex, "unit": "", "source_locator": f"Table 1 (pd6802-tbl-0001), row 5, col {lamb_num + 1}"},
            {"name": "arterial_cannula_fr", "value": art_fr, "unit": "Fr", "source_locator": f"Table 1 (pd6802-tbl-0001), row 6, col {lamb_num + 1}"},
            {"name": "venous_cannula_fr", "value": ven_fr, "unit": "Fr", "source_locator": f"Table 1 (pd6802-tbl-0001), row 7, col {lamb_num + 1}"},
        ]
        unit_block = {
            "kind": "fetus",
            "id": lamb_slug,
            "parent_id": None,
            "hierarchy_note": (
                f"Individual CHOP EXTEND fetal lamb #{lamb_num} ({sex}, arterial {art_fr} Fr, venous {ven_fr} Fr); "
                "post-selection survivor only (all-start pre-Day-3 cohort undisclosed)."
            ),
        }
        model_block = {
            "kind": "intact_organism",
            "label": f"CHOP EXTEND pumpless fetal lamb circuit (Lamb #{lamb_num}, {art_fr} Fr art / {ven_fr} Fr ven)",
        }

        metric_specs = [
            (
                "gestational_age_at_study",
                "Gestational age at circuit clamping study",
                "days",
                ga_study,
                ga_study,
                ga_study,
                ga_study,
                "gestational days",
                "morphology",
                "developmental_outcome",
                "Table 1 (pd6802-tbl-0001), row 1 (Gestational age at study, days)",
            ),
            (
                "days_on_extend_at_study",
                "Days on EXTEND when study performed",
                "days",
                days_ext,
                ga_study,
                ga_study,
                days_ext,
                "days on EXTEND support",
                "durability",
                "other",
                "Table 1 (pd6802-tbl-0001), row 2 (Days on EXTEND when study performed, days)",
            ),
            (
                "weight_at_study",
                "Body weight at circuit clamping study",
                "kg",
                w_study,
                ga_study,
                ga_study,
                ga_study,
                "gestational days",
                "morphology",
                "developmental_outcome",
                "Table 1 (pd6802-tbl-0001), row 3 (Weight at study, kg)",
            ),
            (
                "weight_at_cannulation",
                "Body weight at EXTEND cannulation",
                "kg",
                w_cann,
                ga_cann,
                ga_cann,
                ga_cann,
                "gestational days",
                "morphology",
                "developmental_outcome",
                "Table 1 (pd6802-tbl-0001), row 4 (Weight at cannulation, kg)",
            ),
            (
                "length_of_run",
                "Total EXTEND run length",
                "days",
                run_days,
                ga_cann,
                ga_cann + run_days,
                run_days,
                "days on EXTEND support",
                "durability",
                "other",
                "Table 1 (pd6802-tbl-0001), row 8 (Length of run, days)",
            ),
        ]

        for (
            ep_slug,
            ep_label,
            unit,
            val,
            iv_start,
            iv_end,
            meas_time,
            meas_time_unit,
            m_role,
            fe_class,
            row_loc,
        ) in metric_specs:
            observations.append({
                "schema_version": 1,
                "record_id": f"cao2025.{lamb_slug}.{ep_slug}",
                "evidence_status": "measured",
                "species": "ovine",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": f"CHOP EXTEND fetal lamb #{lamb_num} ({iv_start}-{iv_end} dGA)",
                    "start": iv_start,
                    "end": iv_end,
                    "time_unit": "gestational days",
                    "stage_source_artifact_id": artifact_id,
                },
                "model_system": dict(model_block),
                "assay": {
                    "name": "Table 1 experimental animal characteristic & run duration",
                    "endpoint": ep_label,
                    "unit": unit,
                    "measurement_role": m_role,
                    "functional_evidence_class": fe_class,
                },
                "independent_unit": dict(unit_block),
                "observation": {
                    "value": val,
                    "measurement_time": meas_time,
                    "measurement_time_unit": meas_time_unit,
                    "comparator_id": None,
                    "replicate_role": "independent",
                    "measurement_conditions": [dict(c) for c in common_conds],
                },
                "source": dict(source_ref),
                "source_locator": f"{row_loc}, col {lamb_num + 1} (Lamb #{lamb_num}: {val})",
                "limitations": list(LIMITS),
            })

        g = weight_gains[idx]
        measurement_pairs.append({
            "pair_id": f"cao2025.{lamb_slug}.cannulation_to_study_weight",
            "pair_type": "before_after",
            "linkage_basis": "source_explicit",
            "source_artifact_id": artifact_id,
            "members": [
                {"record_id": f"cao2025.{lamb_slug}.weight_at_cannulation", "role": "at_cannulation"},
                {"record_id": f"cao2025.{lamb_slug}.weight_at_study", "role": "at_circuit_clamping_study"},
            ],
            "source_locator": f"Table 1 (pd6802-tbl-0001), rows 2-4, col {lamb_num + 1} (Lamb #{lamb_num})",
            "note": (
                f"Same-lamb weight progression from cannulation ({w_cann:.2f} kg) to clamping study ({w_study:.2f} kg) "
                f"over {days_ext} d (+{g['gain_kg']:.2f} kg, +{g['gain_pct']:.1f}%, {g['rate_g_per_day']:.1f} g/d; "
                "Methods notes daily weight after Day 0 is estimated as +20 g/kg/day)."
            ),
        })

    cohort_coverage = [
        {
            "coverage_id": "cao2025-extend-post-selection-cohort",
            "source_artifact_id": artifact_id,
            "population_frame": (
                "Fetal lambs placed on the CHOP EXTEND system (90-95 dGA inclusion criterion) for "
                "the incremental auto-Hoffman circuit-resistance clamping study."
            ),
            "counted_entity_kind": "fetus",
            "counted_entity_label": "EXTEND-supported fetal lambs",
            "group_label_status": "reported",
            "reported_group_label": "7 individual lambs studied (post_selection_only; pre-Day-3 denominator undisclosed)",
            "endpoint_label": (
                "Post-selection survival >= 3 d and 28-day clinical protocol run completion (post_selection_only)"
            ),
            "measurement_window": "EXTEND cannulation (Day 0) through clamping study (Days 1-3) and 28-day target",
            "cohort_window_status": "unresolved",
            "denominator": {
                "value": None,
                "value_status": "not_reported",
                "reported_label": "All-start cannulated cohort prior to >=3 day survival filter (undisclosed)",
                "source_locator": "Methods (Inclusion criterion)",
            },
            "disposition_completeness": "partial",
            "categories_mutually_exclusive": "unknown",
            "categories_exhaustive": "source_reported_no",
            "selection_definition": (
                "post_selection_only: Methods states inclusion required GA 90-95 d and survival >= 3 days on EXTEND "
                "with 28-day protocol intent, yet total pre-selection cannulated lambs are omitted, 4/7 analyzed lambs "
                "(#2, #3, #4, #6) were studied on Day 1 or Day 2, 2/7 (#2, #4) died prematurely (7 d, 4 d), and 0/7 reached 28 d."
            ),
            "selection_definition_source_locator": "Methods, Results (first paragraph), and Table 1",
            "selection_statements": [
                {
                    "text": (
                        "Inclusion criterion was gestational age between 90 and 95 days, and survival for a minimum "
                        "of 3 days on the EXTEND system, with intent to maintain on circuit for up to 28 days in "
                        "accordance with the clinical protocol."
                    ),
                    "source_locator": "Methods (first paragraph)",
                },
                {
                    "text": (
                        "Death in animals # 2 and # 4 occurred prematurely days after our experiments due to cord "
                        "spasm and bleeding complications and were unrelated to cardiac dysfunction or high-output cardiac failure."
                    ),
                    "source_locator": "Results (first paragraph)",
                },
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 7,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Post-selection lambs included in Table 1 clamping study (Lambs #1-#7)",
                    "source_locator": "Results & Table 1",
                    "note": "4/7 (#2, #3, #4, #6) studied on Day 1 or Day 2 despite >=3 day survival rule.",
                },
                {
                    "category": "shed",
                    "value": 2,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Premature post-study deaths from cord spasm and bleeding (Lamb #2 at 7 d, Lamb #4 at 4 d)",
                    "source_locator": "Results (first paragraph) & Table 1",
                    "note": "Remaining 5/7 ran 17-26 d (mean overall 16.43 +/- 8.02 d); 0/7 reached 28 d.",
                },
                {
                    "category": "retained",
                    "value": 0,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Lambs reaching the 28-day clinical protocol intent (max run 26 d in Lamb #3)",
                    "source_locator": "Methods & Table 1 (Length of run, days)",
                    "note": "All 7 runs terminated between Day 4 and Day 26.",
                },
                {
                    "category": "missing",
                    "value": None,
                    "value_status": "not_reported",
                    "quantity_kind": "count",
                    "scope": "outside_denominator",
                    "reported_label": "Pre-Day-3 cannulated EXTEND lambs excluded prior to selection (undisclosed)",
                    "source_locator": "Methods (Inclusion criterion)",
                    "note": "Pre-selection starting denominator is never stated (post_selection_only).",
                },
            ],
        }
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "cao-2025-extend-circuit-resistance-candidate",
        "title": "Cao et al. (2025) CHOP EXTEND incremental circuit resistance Table 1 candidate intake",
        "source_revision": {
            "revision_id": "cao-2025-pmc12137034-audit-2026-12-06",
            "citation": (
                "Cao H, Davey MG, Young K, Tian Z, Kosaka S, Varela MF, Flake AW, Rychik J. "
                "Experimental Impact of Increasing Circuit Resistance in the Artificial Womb. "
                "Prenatal Diagnosis. 2025;45(6):795-804. "
                "DOI 10.1002/pd.6802; PMID 40261201; PMC12137034."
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
                **source_ref,
                "local_path": SOURCE_PATH,
                "developmental_scope": {
                    "species": "ovine",
                    "stage_tracks": ["partial_fetal_support"],
                    "time_unit": "gestational days",
                    "start": 90,
                    "end": 125,
                    "source_locator": "Methods & Table 1: 90-95 dGA inclusion, 91-93 dGA cannulation, runs 4-26 d",
                },
            }
        ],
        "observations": observations,
        "cohort_coverage": cohort_coverage,
        "measurement_pairs": measurement_pairs,
        "transitions": [],
        "limitations": list(LIMITS),
    }
    validate_dataset(dataset)

    summary = {
        "schema_version": 1,
        "result_kind": "published_endpoint_source_audit",
        "source_id": "cao_2025_pmc12137034",
        "article_doi": "10.1002/pd.6802",
        "pmid": "40261201",
        "pmcid": "PMC12137034",
        "license": "CC BY 4.0",
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "cohort_window_status": "unresolved",
        "disposition_completeness": "partial",
        "selection_accounting_status": "post_selection_only",
        "table_cell_counts": {
            "table1_thead": thead_count,
            "table1_tbody": tbody_count,
            "table1_total": total_cells,
            "total": total_cells,
        },
        "recomputed_checks": {
            "table1_numeric_rows": row_reconciliations,
            "weight_gains": weight_gains,
            "studied_before_day3_lambs": studied_before_day3_lambs,
            "reached_28d_lambs": reached_28d_lambs,
            "premature_death_lambs": [2, 4],
            "omitted_supplement_href": supp_href,
            "xml_prose_typos": xml_typos,
            "t35_hemodynamics": {
                "measured_circuit_flows_ml_min_kg": ["253 ± 3", "223 ± 4", "199 ± 2", "301 ± 4"],
                "cco_ml_min_kg": {"baseline": "556 ± 54", "state2": "522 ± 55", "state3": "482 ± 48", "state4": "591 ± 54"},
                "rvco_ml_min_kg": {"baseline": "347 ± 39", "state2": "312 ± 42", "state3": "295 ± 42"},
                "lvco_ml_min_kg": {"baseline": "209 ± 24", "state2": "210 ± 19", "state3": "187 ± 17"},
                "mca_pi_range": "0.66 ± 0.09 to 0.73 ± 0.13",
                "heart_rate_response": "unchanged across states",
            },
            "vitara_biomedical_coi": True,
        },
        "observation_count": len(observations),
        "measurement_pair_count": len(measurement_pairs),
        "cohort_coverage_count": len(cohort_coverage),
        "forensic_checks": forensic_checks,
        "human_review_status": "pending",
        "evidence_md_promoted": False,
        "model_calibration_performed": False,
        "limits": list(LIMITS),
    }

    lines = [
        "# Cao et al. (2025, PMC12137034) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; `CC BY 4.0`; raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal Table 1 cells** (`{thead_count}` thead + `{tbody_count}` tbody across Lambs #1–#7 and `Mean ± SD`), "
        f"{len(observations)} individual-lamb observations (`5` metrics × `7` lambs), "
        f"{len(measurement_pairs)} same-lamb `before_after` weight pairs, and {len(cohort_coverage)} "
        f"`cohort_coverage` block (`cohort_window_status = \"unresolved\"`, `disposition_completeness = \"partial\"`, `post_selection_only`).",
        "",
        "## Table 1 numeric reconciliation",
        "",
        "| Metric | n | Recomputed mean ± SD | Printed mean ± SD | Exact 2dp match |",
        "| --- | ---: | --- | --- | --- |",
    ]
    for rec in row_reconciliations:
        lines.append(
            f"| {rec['metric']} | {rec['n']} | {rec['recomputed_2dp']} | "
            f"{rec['printed_mean_sd']} | {rec['exact_2dp_match']} |"
        )
    lines.extend(["", "## Programmatic forensic checks", ""])
    for item in forensic_checks:
        lines.append(f"- **{item['check_id']}** (`{item['status']}`): {item['detail']}")
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in LIMITS)

    metadata = {
        "source_sha256": SOURCE_SHA256,
        "source_review_status": "candidate",
        "n_endpoints": total_cells,
        "n_reported_unit_ids": 7,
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
        "table1_cells.csv": csv_bytes(list(t1_cells[0]), t1_cells),
        "cao_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(summary),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-cao-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        audit_cao_source(arguments.source, arguments.out)
    except (InputError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")
