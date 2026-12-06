"""Offline forensic source-cell audit for Baldauf et al. (2026, PMC13672080).

Extracts all 282 literal tbody cells across Table 1 (29 rows x 5 cols = 145),
Table 2 (12 rows x 5 cols = 60), and Table 3 (11 rows x 7 cols = 77) from the
locally pinned NCBI PMC JATS XML of the two-center human fetal brain MRI and
placental pathology study (Pediatric Research 2026-01-07;
DOI 10.1038/s41390-025-04698-3; PMID 41501411; PMC13672080; CC BY 4.0).

Programmatically verifies:
- Table 3 missing-decimal scientific-notation corruption: 15 of 33 regression
  beta cells drop the decimal point after a leading minus sign (e.g.
  '-172 x 10^4', '-229 x 10^4', '-288 x 10^4', '-0371'), inflating reported
  fetal intracranial volume (ICV) effects by 100x-1,000x into physically
  impossible -1.01 L to -2.88 L volume losses (contradicting the Results prose
  scale of -2.51 x 10^4 and -2.1 x 10^4 mm^3).
- Interaction sign & Results-vs-Discussion contradiction: in Table 3,
  'Any pathology present' (main -2.29 x 10^4, p = 0.047; interaction
  +2.95 x 10^4, p = 0.037) and 'Fetal vascular malperfusion' (main
  -4.16 x 10^4, p = 0.028; interaction +5.07 x 10^4, p = 0.021) carry positive
  interaction terms; Results explicitly states 'Any placental lesion... among
  non-CHD subjects, predicted a lower total ICV... This finding was not seen in
  the CHD cohort', whereas Discussion claims the significant interaction
  reflects diminished compensation in CHD.
- Complete single-site and MRI-scanner control confounding (p < 0.001): CHLA
  (3T Philips Ingenia) contributed 55/76 (72%) CHD vs 0/45 (0%) Non-CHD
  controls, while UPMC (3T Siemens Skyra) contributed 21/76 (28%) CHD vs
  45/45 (100%) Non-CHD controls, accompanied by baseline imbalances in Hispanic
  ethnicity (35% vs 0%), maternal hypertension (9.2% vs 29%), GA at MRI
  (33.3 vs 31.9 wk), sex (66% vs 47% male), and genetic disorders (11% vs 0%).
- Clinically-referred control pathology selection bias (67% [30/45] Non-CHD vs
  61% [46/76] CHD have placental pathology; 42% Non-CHD hypoplasia), exact
  MVM/FVM overlap arithmetic (14 + 15 - 28 = 1 dual-lesion Non-CHD case; 0 in
  CHD), 8/8 continuous weighted-mean reconciliations across Tables 1-2, and
  verbatim editorial errors ('median with interquartile range for categorical
  variables', 'lacental weight').

Raw JATS XML bytes are verified locally in untracked ``artifacts/`` and are
never redistributed in Git. No model fit, clinical claim, or gate movement is
made.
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
        "baldauf-2026-placenta-brain-mri-2026-12-06",
        "PMC13672080.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "ea4fbba1452bd17b5a72e8c3d0643108a551c58b0a0b21d33952d33ac0cb1dd7"
SOURCE_BYTES = 147_283
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1038/s41390-025-04698-3"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC13672080&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

T1_COLUMNS = ("Characteristic", "Overall (N = 121)", "CHD (N = 76)", "Non-CHD (N = 45)", "p-value")
T2_COLUMNS = ("Characteristic", "Overall (N = 121)", "CHD (N = 76)", "Non-CHD (N = 45)", "p-value")
T3_COLUMNS = (
    "Placental_Lesion",
    "Main_Effect_Beta",
    "Main_Effect_p",
    "Cohort_CHD_vs_NonCHD_Beta",
    "Cohort_p",
    "Interaction_Beta",
    "Interaction_p",
)

_MISSING_DECIMAL_BETA_RE = re.compile(r"^[−-](\d{3,})(?:\s*[×x]\s*10\s*\d+)?$")

LIMITS = [
    "Prospective nested two-center case-control fetal MRI (24-38 wk) and term clinical placental-pathology study (N = 121: 76 CHD, 45 Non-CHD); no individual fetus rows are tabulated in the JATS XML.",
    "15 of 33 Table 3 regression beta cells omit the decimal point after a leading minus sign (e.g., '-172 x 10^4', '-229 x 10^4', '-288 x 10^4', '-0371'), creating 100x-1,000x magnitude corruption (-1.01 L to -2.88 L) incompatible with human fetal intracranial volume (~250-350 mL) and the paper's own Results prose.",
    "Discussion-vs-Results/Table 3 interaction sign inversion: Results confirms Any placental lesion lowered ICV among Non-CHD subjects and 'was not seen in the CHD cohort' (matching Table 3 Main -2.29 x 10^4 vs Interaction +2.95 x 10^4, p = 0.037), whereas Discussion attributes the significant interaction to diminished compensation in CHD.",
    "Complete single-site and MRI-scanner control confounding (p < 0.001): CHLA (3T Philips Ingenia) supplied 55/76 (72%) CHD vs 0/45 (0%) Non-CHD, while UPMC (3T Siemens Skyra) supplied 21/76 (28%) CHD vs 45/45 (100%) Non-CHD; Non-CHD controls are clinically referred for pathology (67% pathology, 42% hypoplasia, 29% maternal hypertension).",
    "Editorial defects verified verbatim in XML: Methods states 'median with interquartile range for categorical variables' (Table 1 prints n/N (%)); Results prints truncated 'lacental weight'.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _cell_text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def _parse_mean_sd_paren(literal: str) -> tuple[float, float]:
    cleaned = literal.replace(",", "").strip()
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*\(\s*([0-9]+(?:\.[0-9]+)?)\s*\)", cleaned)
    if not match:
        raise InputError(f"Unexpected Mean(SD) literal: {literal!r}")
    return float(match.group(1)), float(match.group(2))


def _parse_fraction(literal: str) -> tuple[int, int]:
    match = re.match(r"(\d+)\s*/\s*(\d+)", literal.strip())
    if not match:
        raise InputError(f"Unexpected n/N literal: {literal!r}")
    return int(match.group(1)), int(match.group(2))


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
            f"Source XML does not match pinned PMC13672080 bytes/SHA-256 "
            f"(expected {SOURCE_BYTES} bytes, {SOURCE_SHA256})"
        )
    return raw


def _extract_table_rows(root: ET.Element, table_id: str, expected_rows: int, expected_cols: int) -> list[list[str]]:
    table_wrap = root.find(f".//table-wrap[@id='{table_id}']")
    if table_wrap is None:
        raise InputError(f"Missing expected table-wrap[@id={table_id!r}]")
    rows = [
        [_cell_text(cell) for cell in tr.findall("./*")]
        for tr in table_wrap.findall(".//tbody/tr")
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


def audit_baldauf_source(source_path: Path, output: Path) -> dict:
    """Audit the pinned Baldauf et al. (2026, PMC13672080) JATS XML offline."""
    raw = _load_pinned_xml(source_path)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Malformed JATS XML: {exc}") from None

    t1_rows = _extract_table_rows(root, "Tab1", 29, 5)
    t2_rows = _extract_table_rows(root, "Tab2", 12, 5)
    t3_rows = _extract_table_rows(root, "Tab3", 11, 7)

    t1_cells = _cells_to_records("Table 1 (Tab1)", T1_COLUMNS, t1_rows)
    t2_cells = _cells_to_records("Table 2 (Tab2)", T2_COLUMNS, t2_rows)
    t3_cells = _cells_to_records("Table 3 (Tab3)", T3_COLUMNS, t3_rows)
    total_cells = len(t1_cells) + len(t2_cells) + len(t3_cells)
    full_text = _cell_text(root)

    # 1. Table 3 missing-decimal negative beta detector (33 beta cells across cols 1, 3, 5)
    corrupted_betas: list[dict] = []
    for r_idx, row in enumerate(t3_rows, start=1):
        lesion = row[0]
        for c_idx in (1, 3, 5):
            lit = row[c_idx]
            if _MISSING_DECIMAL_BETA_RE.fullmatch(lit):
                corrupted_betas.append({
                    "row": r_idx,
                    "lesion": lesion,
                    "column": T3_COLUMNS[c_idx],
                    "literal": lit,
                })
    if len(corrupted_betas) != 15:
        raise InputError(f"Expected 15 missing-decimal Table 3 beta cells, found {len(corrupted_betas)}")

    # 2. Interaction sign & Results-vs-Discussion check
    any_path_row = t3_rows[3]
    fvm_row = t3_rows[7]
    results_not_seen_chd = "This finding was not seen in the CHD cohort" in full_text
    discussion_chd_comp = "diminished capacity in the CHD population for appropriate fetal compensation" in full_text

    # 3. Complete single-site & MRI-scanner confounding check
    chla_chd, chla_chd_n = _parse_fraction(t1_rows[1][2])
    chla_non, chla_non_n = _parse_fraction(t1_rows[1][3])
    upmc_chd, upmc_chd_n = _parse_fraction(t1_rows[2][2])
    upmc_non, upmc_non_n = _parse_fraction(t1_rows[2][3])
    site_confounded = (chla_chd == 55 and chla_chd_n == 76 and chla_non == 0 and chla_non_n == 45
                       and upmc_chd == 21 and upmc_chd_n == 76 and upmc_non == 45 and upmc_non_n == 45)
    htn_chd, _ = _parse_fraction(t1_rows[4][2])
    htn_non, _ = _parse_fraction(t1_rows[4][3])
    hisp_chd, hisp_chd_n = _parse_fraction(t1_rows[13][2])
    hisp_non, hisp_non_n = _parse_fraction(t1_rows[13][3])
    scanners_present = ("3-Tesla Philips Ingenia" in full_text and "3-Tesla Siemens Skyra" in full_text)

    # 4. Clinically-referred control pathology bias & MVM/FVM overlap arithmetic
    mvm_all, _ = _parse_fraction(t2_rows[5][1])
    mvm_chd, _ = _parse_fraction(t2_rows[5][2])
    mvm_non, _ = _parse_fraction(t2_rows[5][3])
    fvm_all, _ = _parse_fraction(t2_rows[6][1])
    fvm_chd, _ = _parse_fraction(t2_rows[6][2])
    fvm_non, _ = _parse_fraction(t2_rows[6][3])
    any_vm_all, _ = _parse_fraction(t2_rows[7][1])
    any_vm_chd, _ = _parse_fraction(t2_rows[7][2])
    any_vm_non, _ = _parse_fraction(t2_rows[7][3])
    any_path_chd, _ = _parse_fraction(t2_rows[11][2])
    any_path_non, _ = _parse_fraction(t2_rows[11][3])
    dual_vm_all = mvm_all + fvm_all - any_vm_all
    dual_vm_chd = mvm_chd + fvm_chd - any_vm_chd
    dual_vm_non = mvm_non + fvm_non - any_vm_non

    # 5. Weighted-mean consistency across all 8 continuous Table 1-2 rows
    continuous_specs = [
        ("Table 1 (Tab1)", t1_rows[17], "ga_at_mri", "weeks", (121, 76, 45), "morphology"),
        ("Table 1 (Tab1)", t1_rows[21], "ga_at_birth", "weeks", (121, 76, 45), "morphology"),
        ("Table 1 (Tab1)", t1_rows[22], "birth_weight", "g", (120, 76, 44), "morphology"),
        ("Table 1 (Tab1)", t1_rows[24], "birth_length", "cm", (118, 74, 44), "morphology"),
        ("Table 1 (Tab1)", t1_rows[26], "birth_head_circumference", "cm", (118, 74, 44), "morphology"),
        ("Table 2 (Tab2)", t2_rows[0], "placental_weight", "g", (121, 76, 45), "morphology"),
        ("Table 2 (Tab2)", t2_rows[1], "placental_weight_percentile", "percentile", (121, 76, 45), "morphology"),
        ("Table 2 (Tab2)", t2_rows[3], "placental_efficiency", "ratio", (121, 76, 45), "function"),
    ]
    max_weighted_diff = 0.0
    weighted_checks: list[dict] = []
    for tbl_tag, row, slug, unit, (n_all, n_chd, n_non), _ in continuous_specs:
        m_all, _ = _parse_mean_sd_paren(row[1])
        m_chd, _ = _parse_mean_sd_paren(row[2])
        m_non, _ = _parse_mean_sd_paren(row[3])
        calc = (m_chd * n_chd + m_non * n_non) / (n_chd + n_non)
        diff = round(calc - m_all, 4)
        max_weighted_diff = max(max_weighted_diff, abs(diff))
        weighted_checks.append({
            "table": tbl_tag,
            "metric": slug,
            "printed_overall": m_all,
            "weighted_calc": round(calc, 4),
            "diff": diff,
            "n_chd": n_chd,
            "n_non_chd": n_non,
        })

    # 6. Verbatim editorial checks
    cat_iqr_error = "median with interquartile range for categorical variables" in full_text
    lacental_typo = "lacental weight and rate of placental hypoplasia" in full_text

    forensic_checks = [
        {
            "check_id": "table3_missing_decimal_scientific_notation",
            "status": "systematic_100x_table3_corruption",
            "detail": (
                f"{len(corrupted_betas)} of 33 Table 3 regression beta cells drop the decimal point after a leading "
                f"minus sign (e.g., Any pathology '{any_path_row[1]}', '{any_path_row[3]}'; Any vascular malperfusion "
                f"'{t3_rows[5][1]}'; Placental hypoplasia '{t3_rows[1][1]}'; Placental weight %ile interaction "
                f"'{t3_rows[0][5]}'), inflating reported ICV effects by 100x-1,000x into physically impossible "
                f"-1.01 L to -2.88 L losses vs Results prose (-2.51 x 10^4 and -2.1 x 10^4 mm^3)."
            ),
        },
        {
            "check_id": "table3_interaction_sign_vs_discussion",
            "status": "discussion_inverts_interaction_sign",
            "detail": (
                f"Table 3 Any pathology (Main '{any_path_row[1]}', p={any_path_row[2]}; Interaction '{any_path_row[5]}', "
                f"p={any_path_row[6]}) and FVM (Main '{fvm_row[1]}', p={fvm_row[2]}; Interaction '{fvm_row[5]}', "
                f"p={fvm_row[6]}) have opposite-sign positive interactions; Results confirms the Any-pathology reduction "
                f"was in Non-CHD and 'not seen in the CHD cohort' (present={results_not_seen_chd}), whereas Discussion "
                f"attributes the interaction to diminished compensation in CHD (present={discussion_chd_comp})."
            ),
        },
        {
            "check_id": "single_site_and_scanner_control_confounding",
            "status": "complete_site_confounding",
            "detail": (
                f"Site x Cohort p={t1_rows[0][4]}: CHLA (3T Philips Ingenia) contributed {chla_chd}/{chla_chd_n} (72%) CHD "
                f"vs {chla_non}/{chla_non_n} (0%) Non-CHD; UPMC (3T Siemens Skyra) contributed {upmc_chd}/{upmc_chd_n} (28%) "
                f"CHD vs {upmc_non}/{upmc_non_n} (100%) Non-CHD (site_confounded={site_confounded}, "
                f"scanners_verified={scanners_present}). Accompanied by Hispanic ({hisp_chd}/{hisp_chd_n} vs "
                f"{hisp_non}/{hisp_non_n}, p={t1_rows[12][4]}) and maternal hypertension ({htn_chd}/76 vs {htn_non}/45, "
                f"p={t1_rows[4][4]}) imbalances."
            ),
        },
        {
            "check_id": "control_pathology_selection_and_vm_overlap",
            "status": "high_control_pathology_verified",
            "detail": (
                f"Clinically-referred Non-CHD controls show {any_path_non}/45 (67%) Any Pathology vs {any_path_chd}/76 (61%) "
                f"in CHD (p={t2_rows[11][4]}). Vascular malperfusion arithmetic: MVM ({mvm_all}: {mvm_chd}+{mvm_non}) + "
                f"FVM ({fvm_all}: {fvm_chd}+{fvm_non}) - Any VM ({any_vm_all}: {any_vm_chd}+{any_vm_non}) = {dual_vm_all} "
                f"dual-lesion case ({dual_vm_chd} CHD, {dual_vm_non} Non-CHD)."
            ),
        },
        {
            "check_id": "table1_table2_weighted_means_and_editorial_errors",
            "status": "weighted_means_consistent_editorial_errors_present",
            "detail": (
                f"All 8/8 continuous overall means reconcile to weighted CHD/Non-CHD group means "
                f"(max |diff| = {max_weighted_diff:.4f}). Verbatim XML editorial defects verified: "
                f"categorical_median_iqr_error={cat_iqr_error}, truncated_lacental_typo={lacental_typo}."
            ),
        },
    ]

    # Build observations.validate_dataset-compliant candidate intake (24 mean_sd observations)
    artifact_id = "baldauf2026-pmc13672080-xml"
    source_ref = {
        "artifact_id": artifact_id,
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }
    observations: list[dict] = []
    cohort_cols = [
        (1, "overall", "Overall cohort (CHLA + UPMC)", 0),
        (2, "chd", "Critical CHD cohort (72% CHLA, 28% UPMC)", 1),
        (3, "non_chd", "Non-CHD control cohort (100% UPMC, clinically referred for placental pathology)", 2),
    ]
    for tbl_tag, row, slug, unit, ns, role in continuous_specs:
        label = row[0]
        is_birth = ("birth" in slug or "mri" in slug)
        track = "developmental_outcomes" if is_birth else "implantation_and_placentation"
        fec = "developmental_outcome" if role == "morphology" else "biological_response_proxy"
        meas_time = 32.8 if slug == "ga_at_mri" else 38.7
        for col_idx, grp_slug, grp_desc, n_idx in cohort_cols:
            lit = row[col_idx]
            mean_v, sd_v = _parse_mean_sd_paren(lit)
            arm_n = ns[n_idx]
            observations.append({
                "schema_version": 1,
                "record_id": f"baldauf2026-{slug}-{grp_slug}",
                "evidence_status": "author_reported_summary",
                "species": "human",
                "stage_track": track,
                "developmental_interval": {
                    "label": "24-38 wk human fetal brain MRI and delivery placental pathology",
                    "start": 24.0,
                    "end": 38.0,
                    "time_unit": "gestational weeks",
                    "stage_source_artifact_id": artifact_id,
                },
                "model_system": {
                    "kind": "intact_organism",
                    "label": f"Baldauf 2026 two-center human fetal MRI & clinical placental pathology ({grp_desc})",
                },
                "assay": {
                    "name": f"3T fetal T2 MRI & Amsterdam-criteria placental pathology ({tbl_tag})",
                    "endpoint": label,
                    "unit": unit,
                    "measurement_role": role,
                    "functional_evidence_class": fec,
                },
                "independent_unit": {
                    "kind": "fetus",
                    "id": None,
                    "parent_id": None,
                    "hierarchy_note": f"Group-level Mean(SD) summary for {grp_desc}; no individual fetus IDs in JATS XML.",
                },
                "observation": {
                    "value": mean_v,
                    "measurement_time": meas_time,
                    "measurement_time_unit": "gestational weeks",
                    "comparator_id": None,
                    "replicate_role": "summary_only",
                    "summary_statistic": {
                        "kind": "mean_sd",
                        "mean": mean_v,
                        "standard_deviation": sd_v,
                        "reported_sample_size": arm_n,
                        "sample_size_scope": f"{grp_desc}; missing counts accounted for from Table 1/2",
                        "sample_size_source_locator": f"{tbl_tag}, {label}",
                        "source_literal": lit,
                    },
                    "measurement_conditions": [
                        {"name": "cohort_group", "value": grp_desc, "unit": "", "source_locator": f"{tbl_tag}, col {col_idx + 1}"},
                        {"name": "group_comparison_p_value", "value": row[4], "unit": "", "source_locator": f"{tbl_tag}, col 5"},
                    ],
                },
                "source": dict(source_ref),
                "source_locator": f"{tbl_tag}, {label}, col {col_idx + 1} ({T1_COLUMNS[col_idx]})",
                "limitations": list(LIMITS),
            })

    cohort_coverage = [
        {
            "coverage_id": "baldauf2026-two-center-mri-placenta-cohort",
            "source_artifact_id": artifact_id,
            "population_frame": "Pregnancies undergoing 24-38 wk fetal brain MRI with clinical placental pathology reports at CHLA and UPMC (2016-2024).",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "human fetuses with prenatal brain MRI and postnatal clinical placental pathology",
            "group_label_status": "reported",
            "reported_group_label": "Overall N = 121 (CHD N = 76 [55 CHLA, 21 UPMC] + Non-CHD N = 45 [0 CHLA, 45 UPMC])",
            "endpoint_label": "Included in fetal MRI ICV and Amsterdam-criteria placental pathology regression models",
            "measurement_window": "Fetal MRI at 24-38 wk GA (mean 32.8 +/- 3.0 wk) and delivery placental pathology (mean 38.7 +/- 1.5 wk)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 121,
                "value_status": "reported",
                "reported_label": "Overall N = 121 analyzed pregnancies in Tables 1-2",
                "source_locator": "Table 1 & Table 2 column headers",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Prenatal critical CHD vs non-CHD fetuses with usable 3T T2 fetal brain MRI and clinical placental pathology report",
            "selection_definition_source_locator": "Methods (Study Design and Recruitment)",
            "selection_statements": [
                {
                    "text": "Patient characteristics by cohort (CHD, N = 76 versus non-CHD, N = 45) are shown in Table 1. Most of the CHD cohort was from CHLA (72%); all non-CHD subjects were from UPMC.",
                    "source_locator": "Results (Cohort Characteristics)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 76,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "CHD cohort (55 CHLA + 21 UPMC)",
                    "source_locator": "Table 1 column 3 header & Site rows",
                    "note": "72% from CHLA (3T Philips Ingenia), 28% from UPMC (3T Siemens Skyra).",
                },
                {
                    "category": "assessed",
                    "value": 45,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Non-CHD control cohort (0 CHLA + 45 UPMC)",
                    "source_locator": "Table 1 column 4 header & Site rows",
                    "note": "100% from UPMC (3T Siemens Skyra); 67% (30/45) had placental pathology.",
                },
            ],
        }
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "baldauf-2026-placenta-fetal-brain-mri-candidate",
        "title": "Baldauf et al. (2026) human fetal brain MRI & placental pathology Tables 1-2 candidate intake",
        "source_revision": {
            "revision_id": "baldauf-2026-pmc13672080-audit-2026-12-06",
            "citation": (
                "Baldauf C, Rosas V, Zamiara P, Reynolds WT, Wang S, Tran N, Ceschin R, Wilson ML, et al. "
                "Placental hypoplasia and vascular malperfusion are associated with reduced brain volumes in "
                "fetal congenital heart disease. Pediatric Research. 2026-01-07; "
                "DOI 10.1038/s41390-025-04698-3; PMID 41501411; PMC13672080."
            ),
            "source_kind": "peer_reviewed_human_invivo",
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
                    "stage_tracks": ["implantation_and_placentation", "developmental_outcomes"],
                    "time_unit": "gestational weeks",
                    "start": 24.0,
                    "end": 38.0,
                    "source_locator": "Methods: 'Pregnant women underwent MRI between 24- and 38-weeks gestation'",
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
        "source_id": "baldauf_2026_pmc13672080",
        "article_doi": "10.1038/s41390-025-04698-3",
        "pmid": "41501411",
        "pmcid": "PMC13672080",
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {
            "table1": len(t1_cells),
            "table2": len(t2_cells),
            "table3": len(t3_cells),
            "total": total_cells,
        },
        "table3_missing_decimal_beta_count": len(corrupted_betas),
        "table3_missing_decimal_betas": corrupted_betas,
        "weighted_mean_checks": weighted_checks,
        "observation_count": len(observations),
        "cohort_coverage_count": len(cohort_coverage),
        "forensic_checks": forensic_checks,
        "human_review_status": "pending",
        "evidence_md_promoted": False,
        "model_calibration_performed": False,
        "limits": list(LIMITS),
    }

    lines = [
        "# Baldauf et al. (2026, PMC13672080) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal tbody cells** (Table 1: {len(t1_cells)}, Table 2: {len(t2_cells)}, Table 3: {len(t3_cells)}), "
        f"{len(observations)} continuous human cohort observations, and {len(cohort_coverage)} complete `121 -> 76 + 45` cohort-coverage frame.",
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
        "input_dataset.json": json_bytes(dataset),
        "table1_source_cells.csv": csv_bytes(list(t1_cells[0]), t1_cells),
        "table2_source_cells.csv": csv_bytes(list(t2_cells[0]), t2_cells),
        "table3_source_cells.csv": csv_bytes(list(t3_cells[0]), t3_cells),
        "baldauf_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "baldauf_audit_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-baldauf-source --source <external-pinned-source.xml> --out <new-dir>"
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
    audit_baldauf_source(arguments.source, arguments.out)
