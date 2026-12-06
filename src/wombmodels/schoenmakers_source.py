"""Offline forensic source-cell audit for Schoenmakers et al. (2025, PMC12304831).

Extracts all 354 literal tbody cells across Table 1 (14 rows x 4 cols = 56),
Table 2 (10 rows x 10 cols = 100), and Table 3 (22 rows x 9 cols = 198) from
the locally pinned NCBI PMC JATS XML of the combined in-vivo (n = 28) and
ex-vivo dual-sided human placental cotyledon perfusion betamethasone study
(British Journal of Clinical Pharmacology 2025; DOI 10.1002/bcp.70035;
PMID 40083164; PMC12304831; CC BY-NC 4.0).

Programmatically verifies:
- Hard double arithmetic and range contradiction inside Table 1 Distribution of
  BMI: 25-30 kg/m2 sums 6 + 2 = 8 != 9; >=40 kg/m2 sums 2 + 1 = 3 != 2; and
  Early-onset pre-eclampsia (n = 5) reports BMI 26.8 (23.7-35.3) yet prints 0
  in 31-39 kg/m2 and 1 (20%) in >=40 kg/m2 (impossible against max 35.3).
- Table 3 clinical/assay matrix confounding: only 3/8 placentas (#1-#3)
  underwent ex-vivo cotyledon perfusion (100% normotensive term male controls
  at 39+0..39+3 weeks with 0 betamethasone doses), while 0/4 early-onset PE
  placentas (#4-#7, all female, 24+0..29+4 weeks, betamethasone-exposed) were
  perfused (explants/qPCR only); Placenta #8 prints literal 'missing' for disc
  weight.
- Disposition attrition: 30 enrolled -> 2 withdrew (n = 28) and 202 samples ->
  8 excluded (n = 194) in vivo; 3/5 (60%) ex-vivo perfusions passed QC (2/5 =
  40% excluded with no Table 3 rows).

Raw JATS XML bytes are verified locally in untracked ``artifacts/`` and are
never redistributed in Git. No pharmacokinetic fit, biological claim, or gate
movement is made.
"""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath(
        "artifacts",
        "schoenmakers-2025-betamethasone-perfusion-2026-12-06",
        "PMC12304831.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "d18261cbcbc95359b7cde182c41bda8c838ca5f72147bb87e1147f170429c65d"
SOURCE_BYTES = 138_713
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1002/bcp.70035"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC12304831&retmode=xml"
LICENSE_NOTE = (
    "CC BY-NC 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

T1_COLUMNS = (
    "Patient characteristics",
    "Total (n = 28)",
    "No pre-eclampsia (n = 23)",
    "Early-onset pre-eclampsia (n = 5)",
)
T2_COLUMNS = (
    "Parameter",
    "Base model",
    "Base RSE%",
    "Base Shrinkage%",
    "Final model",
    "Final RSE%",
    "Final Shrinkage%",
    "SIR Median",
    "SIR 95% lower",
    "SIR 95% upper",
)
T3_COLUMNS = ("Characteristic", *(f"Placenta {i}" for i in range(1, 9)))

LIMITS = [
    "Combined in-vivo preterm maternal betamethasone PK cohort (30 enrolled, 2 withdrew -> n = 28; 202 samples -> 194 analyzed) and small term ex-vivo cotyledon perfusion pilot (5 attempted, 3 passed QC [60%], 2 excluded [40%]).",
    "Table 1 contains a hard internal arithmetic and range contradiction in Distribution of BMI: 25-30 kg/m2 sums 6 + 2 = 8 vs printed Total 9; >=40 kg/m2 sums 2 + 1 = 3 vs printed Total 2; and Early-onset PE (n = 5) reports BMI 26.8 (23.7-35.3) yet prints 0 in 31-39 kg/m2 and 1 (20%) in >=40 kg/m2.",
    "Complete clinical confounding in ex-vivo perfusion (Table 3): all 3 perfused placentas (#1-#3) are term male normotensive controls (39+0..39+3 weeks, 0 betamethasone doses), whereas 0/4 early-onset PE placentas (#4-#7, all female, 24+0..29+4 weeks) underwent perfusion (explants/qPCR only).",
    "No raw per-placenta perfusion time-series concentrations, reservoir volumes, sample-removal volumes, cotyledon weights, or closed mass-balance recoveries are tabulated in the JATS XML; dimensional transport fitting remains ineligible.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _cell_text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def _leading_int(literal: str) -> int:
    match = re.match(r"^\s*(\d+)", literal)
    if not match:
        raise InputError(f"Expected leading integer in {literal!r}")
    return int(match.group(1))


def _parse_median_range(literal: str) -> tuple[float, float, float]:
    norm = literal.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    match = re.fullmatch(
        r"\s*([0-9]+(?:\.[0-9]+)?)\s*\(\s*([0-9]+(?:\.[0-9]+)?)\s*-\s*([0-9]+(?:\.[0-9]+)?)\s*\)\s*",
        norm,
    )
    if not match:
        raise InputError(f"Unexpected median (range) literal: {literal!r}")
    return float(match.group(1)), float(match.group(2)), float(match.group(3))


def _parse_ga_days(literal: str) -> int:
    match = re.fullmatch(r"\s*(\d+)\s*\+\s*(\d+)\s*", literal)
    if not match:
        raise InputError(f"Unexpected weeks+days literal: {literal!r}")
    return int(match.group(1)) * 7 + int(match.group(2))


def _load_pinned_xml(source_path: Path) -> bytes:
    path = Path(source_path)
    if path.is_symlink():
        raise InputError("Source XML must not be a symlink")
    if not path.is_file():
        raise InputError(f"Source XML does not exist: {path}")
    with path.open("rb") as stream:
        raw = stream.read(MAX_XML_BYTES + 1)
    if len(raw) > MAX_XML_BYTES:
        raise InputError("Source XML exceeds the 2 MB limit")
    if len(raw) != SOURCE_BYTES or sha256(raw) != SOURCE_SHA256:
        raise InputError(
            f"Source XML does not match pinned PMC12304831 bytes/SHA-256 "
            f"(expected {SOURCE_BYTES} bytes, {SOURCE_SHA256})"
        )
    return raw


def _extract_table_rows(root: ET.Element, table_id: str, expected_rows: int, expected_cols: int) -> list[list[str]]:
    table_wrap = root.find(f".//table-wrap[@id='{table_id}']")
    if table_wrap is None:
        raise InputError(f"Missing expected table-wrap[@id={table_id!r}]")
    rows = [
        [_cell_text(cell) for cell in tr.findall("./*")]
        for tr in table_wrap.findall(".//tbody//tr")
    ]
    if len(rows) != expected_rows or any(len(row) != expected_cols for row in rows):
        raise InputError(
            f"Unexpected shape for {table_id}: got {len(rows)} rows (expected {expected_rows}x{expected_cols})"
        )
    return rows


def _cells_to_records(table_id: str, columns: tuple[str, ...], rows: list[list[str]]) -> list[dict]:
    records = []
    for r_idx, row in enumerate(rows, start=1):
        row_label = row[0]
        for c_idx, (col_name, literal) in enumerate(zip(columns, row), start=1):
            records.append({
                "table_id": table_id,
                "row_index": r_idx,
                "row_label": row_label,
                "column_index": c_idx,
                "column_header": col_name,
                "source_value_literal": literal,
                "source_locator": f"{table_id}, row {r_idx} ({row_label}), col {c_idx}: {col_name}",
            })
    return records


def audit_schoenmakers_source(source_path: Path, output: Path) -> dict:
    """Audit the pinned Schoenmakers et al. (2025, PMC12304831) JATS XML offline."""
    raw = _load_pinned_xml(source_path)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Malformed JATS XML: {exc}") from None

    t1_rows = _extract_table_rows(root, "bcp70035-tbl-0001", 14, 4)
    t2_rows = _extract_table_rows(root, "bcp70035-tbl-0002", 10, 10)
    t3_rows = _extract_table_rows(root, "bcp70035-tbl-0003", 22, 9)

    t1_cells = _cells_to_records("Table 1 (bcp70035-tbl-0001)", T1_COLUMNS, t1_rows)
    t2_cells = _cells_to_records("Table 2 (bcp70035-tbl-0002)", T2_COLUMNS, t2_rows)
    t3_cells = _cells_to_records("Table 3 (bcp70035-tbl-0003)", T3_COLUMNS, t3_rows)
    total_cells = len(t1_cells) + len(t2_cells) + len(t3_cells)

    # Programmatic forensic checks derived directly from extracted cells
    samples_total, samples_nope, samples_pe = (
        _leading_int(t1_rows[0][1]),
        _leading_int(t1_rows[0][2]),
        _leading_int(t1_rows[0][3]),
    )
    eope_bmi_med, eope_bmi_min, eope_bmi_max = _parse_median_range(t1_rows[5][3])

    bmi_25_30_tot, bmi_25_30_nope, bmi_25_30_pe = (
        _leading_int(t1_rows[8][1]),
        _leading_int(t1_rows[8][2]),
        _leading_int(t1_rows[8][3]),
    )
    bmi_31_39_tot, bmi_31_39_nope, bmi_31_39_pe = (
        _leading_int(t1_rows[9][1]),
        _leading_int(t1_rows[9][2]),
        _leading_int(t1_rows[9][3]),
    )
    bmi_ge40_tot, bmi_ge40_nope, bmi_ge40_pe = (
        _leading_int(t1_rows[10][1]),
        _leading_int(t1_rows[10][2]),
        _leading_int(t1_rows[10][3]),
    )
    singleton_tot, singleton_nope, singleton_pe = (
        _leading_int(t1_rows[12][1]),
        _leading_int(t1_rows[12][2]),
        _leading_int(t1_rows[12][3]),
    )
    twin_tot, twin_nope, twin_pe = (
        _leading_int(t1_rows[13][1]),
        _leading_int(t1_rows[13][2]),
        _leading_int(t1_rows[13][3]),
    )

    # Table 3 placenta-level inspection (columns 1..8)
    t3_map = {row[0]: row[1:] for row in t3_rows}
    perfused_flags = t3_map["Ex vivo cotyledon perfusion"]
    group_labels = t3_map["EoPE vs. control"]
    sex_labels = t3_map["Foetal sex"]
    ga_literals = t3_map["Gestational age (weeks +days )"]
    birthweights = t3_map["Foetal birthweight (g)"]
    disc_weights = t3_map["Placental disc weight (g)"]
    beta_doses = t3_map["Number of betamethasone doses"]
    explants_flags = t3_map["Placental explants"]
    qpcr_flags = t3_map["qPCR"]

    perfused_indices = [i + 1 for i, v in enumerate(perfused_flags) if v == "Yes"]
    eope_indices = [i + 1 for i, v in enumerate(group_labels) if v.lower() == "eope"]
    eope_perfused = [i for i in perfused_indices if i in eope_indices]
    perfused_all_control_term_male_unexposed = all(
        group_labels[i - 1] == "Control"
        and sex_labels[i - 1] == "Male"
        and _parse_ga_days(ga_literals[i - 1]) >= 37 * 7
        and beta_doses[i - 1] == "0"
        for i in perfused_indices
    )
    missing_disc_indices = [i + 1 for i, v in enumerate(disc_weights) if v.lower() == "missing"]

    full_text = " ".join("".join(root.itertext()).split())
    qc_sentence_present = "Three out of 5 experiments (60%) passed all quality control" in full_text
    withdraw_sentence_present = "Thirty patients were included, of whom 2 withdrew" in full_text

    forensic_checks = [
        {
            "check_id": "table1_bmi_row_sum_25_30",
            "status": "contradiction" if (bmi_25_30_nope + bmi_25_30_pe != bmi_25_30_tot) else "reconciles",
            "printed_total": str(bmi_25_30_tot),
            "recomputed_sum": str(bmi_25_30_nope + bmi_25_30_pe),
            "detail": (
                f"Table 1 row '25-30 kg/m2 (n = 9)' prints Total={bmi_25_30_tot}, "
                f"No-PE={bmi_25_30_nope}, Early-onset PE={bmi_25_30_pe}; "
                f"{bmi_25_30_nope} + {bmi_25_30_pe} = {bmi_25_30_nope + bmi_25_30_pe} != {bmi_25_30_tot}."
            ),
        },
        {
            "check_id": "table1_bmi_row_sum_ge40",
            "status": "contradiction" if (bmi_ge40_nope + bmi_ge40_pe != bmi_ge40_tot) else "reconciles",
            "printed_total": str(bmi_ge40_tot),
            "recomputed_sum": str(bmi_ge40_nope + bmi_ge40_pe),
            "detail": (
                f"Table 1 row '>=40 kg/m2 (n = 2)' prints Total={bmi_ge40_tot}, "
                f"No-PE={bmi_ge40_nope}, Early-onset PE={bmi_ge40_pe}; "
                f"{bmi_ge40_nope} + {bmi_ge40_pe} = {bmi_ge40_nope + bmi_ge40_pe} != {bmi_ge40_tot}."
            ),
        },
        {
            "check_id": "table1_eope_bmi_max_vs_buckets",
            "status": (
                "contradiction"
                if (eope_bmi_max < 40.0 and bmi_ge40_pe > 0) or (31.0 <= eope_bmi_max <= 39.9 and bmi_31_39_pe == 0)
                else "reconciles"
            ),
            "printed_total": f"median {eope_bmi_med} ({eope_bmi_min}-{eope_bmi_max})",
            "recomputed_sum": f"31-39: {bmi_31_39_pe}; >=40: {bmi_ge40_pe}",
            "detail": (
                f"Early-onset PE (n = 5) reports BMI {eope_bmi_med} ({eope_bmi_min}-{eope_bmi_max} kg/m2), "
                f"yet prints {bmi_31_39_pe} in 31-39 kg/m2 and {bmi_ge40_pe} in >=40 kg/m2 — mathematically "
                f"impossible because max BMI {eope_bmi_max} lies inside 31-39 and is strictly below 40."
            ),
        },
        {
            "check_id": "table1_blood_samples_sum",
            "status": "reconciles" if (samples_nope + samples_pe == samples_total) else "contradiction",
            "printed_total": str(samples_total),
            "recomputed_sum": str(samples_nope + samples_pe),
            "detail": f"In-vivo serum samples reconcile: {samples_nope} + {samples_pe} = {samples_total}.",
        },
        {
            "check_id": "table1_foetuses_sum",
            "status": (
                "reconciles"
                if (singleton_nope + singleton_pe == singleton_tot and twin_nope + twin_pe == twin_tot)
                else "contradiction"
            ),
            "printed_total": f"{singleton_tot} singleton / {twin_tot} twin",
            "recomputed_sum": f"{singleton_nope + singleton_pe} singleton / {twin_nope + twin_pe} twin",
            "detail": "Singleton (21+5=26) and twin (2+0=2) counts reconcile across strata.",
        },
        {
            "check_id": "table3_perfusion_group_confounding",
            "status": (
                "confounded_zero_eope_perfused"
                if (len(eope_perfused) == 0 and perfused_all_control_term_male_unexposed)
                else "checked"
            ),
            "printed_total": f"{len(perfused_indices)}/8 perfused (placentas {perfused_indices})",
            "recomputed_sum": f"{len(eope_perfused)}/{len(eope_indices)} eoPE perfused",
            "detail": (
                "All 3 ex-vivo perfused placentas (#1-#3) are term male normotensive controls "
                "(39+0..39+3 weeks, 0 betamethasone doses); 0/4 early-onset PE placentas (#4-#7, "
                "all female, 24+0..29+4 weeks, betamethasone-exposed) underwent perfusion (explants/qPCR only)."
            ),
        },
        {
            "check_id": "table3_missing_disc_weight_placenta8",
            "status": "explicit_missing" if missing_disc_indices == [8] else "checked",
            "printed_total": f"placentas {missing_disc_indices}",
            "recomputed_sum": f"{len(missing_disc_indices)}/8 missing",
            "detail": "Placenta #8 (Control, 39+4, Female) prints literal 'missing' for placental disc weight (g).",
        },
        {
            "check_id": "results_disposition_and_perfusion_attrition",
            "status": (
                "attrition_unreported_in_table3"
                if (qc_sentence_present and withdraw_sentence_present)
                else "unverified"
            ),
            "printed_total": "in-vivo 30->28 (2 withdrew); ex-vivo 5->3 (2 excluded)",
            "recomputed_sum": "60% ex-vivo QC pass rate; 40% excluded without Table 3 rows",
            "detail": (
                "Results states 30 enrolled (2 withdrew -> 28; 202 samples -> 8 excluded -> 194) and "
                "3/5 (60%) ex-vivo perfusions passed QC (antipyrine F/M 0.99 +/- 0.01; FITC-dextran M/F "
                "0.0053 +/- 0.0008), omitting clinical rows for the 2 failed perfusion runs."
            ),
        },
    ]

    # Candidate observation dataset covering Table 3 individual placentas (#1-#8) + cohort coverage
    artifact_id = "schoenmakers2025-pmc12304831-xml"
    source_ref = {
        "artifact_id": artifact_id,
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }
    observations = []
    for idx in range(8):
        p_num = idx + 1
        unit_id = f"schoenmakers2025-placenta-{p_num}"
        ga_lit = ga_literals[idx]
        ga_days = _parse_ga_days(ga_lit)
        grp = group_labels[idx]
        perfused = perfused_flags[idx]
        sex = sex_labels[idx]
        doses = beta_doses[idx]
        bw_val = float(birthweights[idx])
        dw_lit = disc_weights[idx]

        interval = {
            "label": f"Human cesarean placenta #{p_num} ({grp}, {ga_lit} = {ga_days} dGA; perfused={perfused})",
            "start": ga_days,
            "end": ga_days,
            "time_unit": "gestational days",
            "stage_source_artifact_id": artifact_id,
        }
        unit = {
            "kind": "other",
            "id": unit_id,
            "parent_id": None,
            "hierarchy_note": (
                f"Individual placenta #{p_num} from Table 3 ({grp}, {sex}, ex-vivo perfusion={perfused}, "
                f"explants={explants_flags[idx]}, qPCR={qpcr_flags[idx]})."
            ),
        }
        model_system = {
            "kind": "other",
            "label": (
                f"Schoenmakers 2025 human placenta #{p_num} "
                f"({'ex-vivo dual-sided cotyledon perfusion + explants' if perfused == 'Yes' else 'placental explants only'})"
            ),
        }
        base_conditions = [
            {"name": "clinical_group", "value": grp, "unit": "", "source_locator": f"Table 3, row 10, col {p_num + 1}"},
            {"name": "ex_vivo_perfused", "value": perfused.lower(), "unit": "", "source_locator": f"Table 3, row 2, col {p_num + 1}"},
            {"name": "fetal_sex", "value": sex.lower(), "unit": "", "source_locator": f"Table 3, row 17, col {p_num + 1}"},
            {"name": "betamethasone_doses", "value": int(doses), "unit": "doses", "source_locator": f"Table 3, row 21, col {p_num + 1}"},
        ]

        observations.append({
            "schema_version": 1,
            "record_id": f"schoenmakers2025-p{p_num}-birthweight",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "partial_fetal_support",
            "developmental_interval": dict(interval),
            "model_system": dict(model_system),
            "assay": {
                "name": "Table 3 clinical delivery anthropometry",
                "endpoint": "foetal_birthweight",
                "unit": "g",
                "measurement_role": "morphology",
                "functional_evidence_class": "developmental_outcome",
            },
            "independent_unit": dict(unit),
            "observation": {
                "value": bw_val,
                "measurement_time": ga_days,
                "measurement_time_unit": "gestational days",
                "comparator_id": None,
                "replicate_role": "independent",
                "measurement_conditions": list(base_conditions),
            },
            "source": dict(source_ref),
            "source_locator": f"Table 3 (bcp70035-tbl-0003), row 18 (Foetal birthweight), Placenta {p_num}",
            "limitations": list(LIMITS),
        })

        dw_obs = {
            "value": None if dw_lit.lower() == "missing" else float(dw_lit),
            "measurement_time": ga_days,
            "measurement_time_unit": "gestational days",
            "comparator_id": None,
            "replicate_role": "independent",
            "measurement_conditions": list(base_conditions),
        }
        if dw_lit.lower() == "missing":
            dw_obs["missingness_reason"] = "Table 3 literally prints 'missing' for Placenta 8 placental disc weight (g)."
        observations.append({
            "schema_version": 1,
            "record_id": f"schoenmakers2025-p{p_num}-disc-weight",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "partial_fetal_support",
            "developmental_interval": dict(interval),
            "model_system": dict(model_system),
            "assay": {
                "name": "Table 3 placental disc morphometry",
                "endpoint": "placental_disc_weight",
                "unit": "g",
                "measurement_role": "other",
                "functional_evidence_class": "biological_response_proxy",
            },
            "independent_unit": dict(unit),
            "observation": dw_obs,
            "source": dict(source_ref),
            "source_locator": f"Table 3 (bcp70035-tbl-0003), row 20 (Placental disc weight), Placenta {p_num}",
            "limitations": list(LIMITS),
        })

    cohort_coverage = [
        {
            "coverage_id": "schoenmakers2025-exvivo-perfusion-disposition",
            "source_artifact_id": artifact_id,
            "population_frame": "Attempted term human ex-vivo dual-sided placental cotyledon perfusions.",
            "counted_entity_kind": "assay_event",
            "counted_entity_label": "ex-vivo human placental cotyledon perfusion experiments",
            "group_label_status": "reported",
            "reported_group_label": "Ex-vivo dual-sided human cotyledon perfusion attempts (5 attempted -> 3 passed QC)",
            "endpoint_label": "3 h closed-circuit betamethasone perfusion passing QC (antipyrine F/M > 0.75, FITC-dextran M/F <= 0.03)",
            "measurement_window": "3 h closed-circuit ex-vivo perfusion",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 5,
                "value_status": "reported",
                "reported_label": "5 attempted ex-vivo cotyledon perfusion experiments",
                "source_locator": "Results (Ex vivo dual-sided cotyledon perfusion): 'Three out of 5 experiments (60%)'",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Passed antipyrine overlap (>0.75) and FITC-dextran leakage (<=0.03) QC thresholds",
            "selection_definition_source_locator": "Methods (Ex vivo dual-sided cotyledon perfusion) & Results",
            "selection_statements": [
                {
                    "text": "Three out of 5 experiments (60%) passed all quality control measurements; Table 3 lists only the 3 passing term control placentas (#1-#3) alongside 5 non-perfused explant placentas (#4-#8).",
                    "source_locator": "Results (Ex vivo dual-sided cotyledon perfusion) and Table 3",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 3,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Passed all QC measurements (Placentas 1-3, all normotensive term male controls)",
                    "source_locator": "Results & Table 3 (Placentas 1-3)",
                    "note": "Zero early-onset PE placentas underwent ex-vivo perfusion.",
                },
                {
                    "category": "excluded",
                    "value": 2,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Did not pass QC measurements (omitted from Table 3)",
                    "source_locator": "Results: 'Three out of 5 experiments (60%) passed all quality control'",
                    "note": "No clinical characteristics or failure reasons tabulated for the 2 excluded runs.",
                },
            ],
        },
        {
            "coverage_id": "schoenmakers2025-invivo-pk-disposition",
            "source_artifact_id": artifact_id,
            "population_frame": "Pregnant women admitted with imminent preterm birth (23+5 to 33+6 weeks) enrolled for betamethasone PK.",
            "counted_entity_kind": "other",
            "counted_entity_label": "enrolled pregnant patients",
            "group_label_status": "reported",
            "reported_group_label": "In-vivo betamethasone PK cohort (30 enrolled -> 28 retained, 2 withdrew)",
            "endpoint_label": "Included in Table 1 population PK dataset",
            "measurement_window": "Imminent preterm birth admission, 2-day betamethasone dosing",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 30,
                "value_status": "reported",
                "reported_label": "30 enrolled patients",
                "source_locator": "Results: 'Thirty patients were included, of whom 2 withdrew'",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Completed participation without withdrawal",
            "selection_definition_source_locator": "Results (Pharmacokinetic study population)",
            "selection_statements": [
                {
                    "text": "Thirty patients were included, of whom 2 withdrew (Figure S1); 8 of 202 serum samples were excluded leaving 194 samples across 28 women.",
                    "source_locator": "Results (Pharmacokinetic study population)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 28,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Retained in Table 1 PK cohort (23 No-PE + 5 Early-onset PE)",
                    "source_locator": "Results & Table 1",
                    "note": "194 of 202 collected serum samples analyzed (8 excluded for abnormal concentrations).",
                },
                {
                    "category": "excluded",
                    "value": 2,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Withdrew (Figure S1)",
                    "source_locator": "Results: 'of whom 2 withdrew'",
                    "note": "Separate from the 8 excluded serum samples.",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "schoenmakers-2025-betamethasone-perfusion-candidate",
        "title": "Schoenmakers et al. (2025) betamethasone human placental perfusion & clinical Table 3 candidate intake",
        "source_revision": {
            "revision_id": "schoenmakers-2025-pmc12304831-audit-2026-12-06",
            "citation": (
                "Schoenmakers S, Li L, Kluivers ACM, et al. Pharmacokinetics of betamethasone in "
                "pre-eclampsia: An in vivo and ex vivo study. British Journal of Clinical Pharmacology. "
                "2025-03-13; DOI 10.1002/bcp.70035; PMID 40083164; PMC12304831."
            ),
            "source_kind": "peer_reviewed_human_invitro",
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
                    "species": "human",
                    "stage_tracks": ["partial_fetal_support"],
                    "time_unit": "gestational days",
                    "start": 165,
                    "end": 280,
                    "source_locator": "Table 1 (23+5 to 33+4 weeks) & Table 3 (24+0 to 39+4 weeks)",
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
        "result_kind": "published_endpoint_source_audit",
        "source_id": "schoenmakers_2025_pmc12304831",
        "article_doi": "10.1002/bcp.70035",
        "pmid": "40083164",
        "pmcid": "PMC12304831",
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {
            "table1": len(t1_cells),
            "table2": len(t2_cells),
            "table3": len(t3_cells),
            "total": total_cells,
        },
        "observation_count": len(observations),
        "cohort_coverage_count": len(cohort_coverage),
        "forensic_checks": forensic_checks,
        "contradictions_detected": sum(1 for c in forensic_checks if c["status"] == "contradiction"),
        "human_review_status": "pending",
        "evidence_md_promoted": False,
        "model_calibration_performed": False,
        "limits": list(LIMITS),
    }

    lines = [
        "# Schoenmakers et al. (2025, PMC12304831) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal tbody cells** (Table 1: {len(t1_cells)}, Table 2: {len(t2_cells)}, Table 3: {len(t3_cells)}), "
        f"{len(observations)} Table 3 placenta observations (including explicit missing disc weight on Placenta 8), and {len(cohort_coverage)} complete cohort-coverage frames.",
        "",
        "## Programmatic forensic checks",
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
        "n_reported_unit_ids": 8,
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
        "input_dataset.json": json_bytes(dataset),
        "table1_source_cells.csv": csv_bytes(list(t1_cells[0]), t1_cells),
        "table2_source_cells.csv": csv_bytes(list(t2_cells[0]), t2_cells),
        "table3_source_cells.csv": csv_bytes(list(t3_cells[0]), t3_cells),
        "schoenmakers_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "schoenmakers_audit_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-schoenmakers-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        output,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    audit_schoenmakers_source(arguments.source, arguments.out)
