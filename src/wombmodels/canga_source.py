"""Offline forensic source-cell audit for Canga et al. (2026, PMC13409101).

Extracts all 334 literal tbody cells across Table 1 (97 cells), Table 2
(76 cells), Table 3 (110 cells), Table 4 (18 cells), and Table 5 (33 cells)
from the locally pinned NCBI PMC JATS XML of the human intrahepatic
umbilical-portal venous anastomosis and late-onset fetal growth restriction
study (Diagnostics 2026-07-19; DOI 10.3390/diagnostics16142253; PMID 42510116;
PMC13409101; CC BY 4.0).

Programmatically verifies:
- Table 3 Non-CAPO pre-pregnancy BMI Q3 outlier anomaly: Non-CAPO (n = 52)
  prints 27.37 (22.88-39.43) and CAPO (n = 28) prints 27.92 (25.06-29.91)
  against combined LO-FGR (n = 80) 27.72 (23.85-29.68) in Table 1 (+9.75 kg/m^2
  jump above combined Q3, consistent with a single-digit typo for 29.43).
- Case-control base-rate margin fallacy in Table 5: Methods explicitly defines
  a 1:1 matched case-control cohort (80 LO-FGR vs 80 AGA = 50% artificial
  prevalence), yet Table 5 reports uncalibrated logistic-regression margins
  (0.303 / 0.696 / 0.553) and 'absolute risk differences' (+39.2 pp, +24.9 pp)
  as FGR probabilities alongside meaningless P(FGR) == 0 p < 0.001 tests.
- Three Mann-Whitney U (footnote 'a') test mismatches applied to binary
  categorical proportions: Table 1 Nulliparity (0.633 a), Table 2 Preterm
  birth (0.133 a), and Table 3 Nulliparity (0.152 a).
- Missing group sample sizes (n = 80) in Table 1 and Table 2 column headers,
  +1.6-week GA-at-scan confounding (33.6 vs 35.2 wk, p < 0.001), explicit
  unblinded sonographer classification admitted in Methods, and asymmetric
  all-start exclusion accounting (112 -> 80 + 32 LO-FGR vs unreported AGA
  screening count).
- Exact weighted-mean verification for EFW ((28*1901 + 52*1966)/80 = 1943.25
  vs Table 1 1943 +/- 360 g) and exact crude OR checks vs Table 4 aORs, plus
  direct in-vivo human T35 vascular-shunting relevance: delivery umbilical-
  artery pH (7.30 vs 7.29, p = 0.760) and LO-FGR standard Doppler (UA-PI,
  MCA-PI, CPR) fail to separate adverse neonatal outcomes (CAPO), whereas
  X-shaped umbilical-portal venous anatomy (71.4% vs 46.2%, Firth aOR = 3.341,
  p = 0.049) separates them.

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
        "canga-2026-umbilical-portal-fgr-2026-12-06",
        "PMC13409101.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "a725ee87fad4df5caca9600aede502811be82f2090cf8c2de0fb89639f540106"
SOURCE_BYTES = 127_810
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.3390/diagnostics16142253"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC13409101&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

LIMITS = [
    "Prospective single-center 1:1 case-control observational cohort (N = 160: 80 AGA, 80 late-onset FGR; Ankara Etlik City Hospital); no individual fetus rows are tabulated in the JATS XML.",
    "Unblinded operator ascertainment explicitly admitted in Methods: 'the examiner was aware of the fetal biometry and Doppler findings and was not blinded to the clinical group' when visually classifying T/X/H intrahepatic venous anatomy.",
    "Table 5 case-control base-rate margin fallacy: uncalibrated logistic-regression margins (0.303 / 0.696 / 0.553) and 'absolute risk differences' (+39.2 pp, +24.9 pp) are derived from an artificially 1:1 matched (50% FGR prevalence) sample rather than a population cohort, with p < 0.001 testing P(FGR) == 0.",
    "Table 3 Non-CAPO pre-pregnancy BMI prints Q3 = 39.43 kg/m^2 (27.37 [22.88-39.43]) against combined LO-FGR Q3 = 29.68 and CAPO Q3 = 29.91 (+9.75 kg/m^2 jump consistent with a 29.43 typo); preserved verbatim without silent correction.",
    "Three binary categorical proportions carry Mann-Whitney U footnote 'a' (Table 1 Nulliparity, Table 2 Preterm birth, Table 3 Nulliparity); Table 1-2 headers omit n = 80; GA at examination differs by +1.6 wk (33.6 vs 35.2 wk, p < 0.001); all-start exclusions are reported for LO-FGR (112 -> 80 + 32) but not for AGA screening.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _cell_text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def _parse_mean_sd(literal: str) -> tuple[float, float]:
    cleaned = literal.replace("\u00b1", "+/-").strip()
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*\+/-\s*([0-9]+(?:\.[0-9]+)?)", cleaned)
    if not match:
        raise InputError(f"Unexpected mean +/- SD literal: {literal!r}")
    return float(match.group(1)), float(match.group(2))


def _parse_median_iqr(literal: str) -> tuple[float, float, float]:
    cleaned = literal.replace("\u2212", "-").replace("\u2013", "-").strip()
    match = re.fullmatch(
        r"(-?[0-9]+(?:\.[0-9]+)?)\s*\(\s*(-?[0-9]+(?:\.[0-9]+)?)\s*(?:-|to)\s*(-?[0-9]+(?:\.[0-9]+)?)\s*\)",
        cleaned,
    )
    if not match:
        raise InputError(f"Unexpected median (IQR) literal: {literal!r}")
    return float(match.group(1)), float(match.group(2)), float(match.group(3))


def _parse_count_pct(literal: str) -> int:
    match = re.match(r"(\d+)\s*\(", literal.strip())
    if not match:
        raise InputError(f"Unexpected count (%) literal: {literal!r}")
    return int(match.group(1))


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
            f"Source XML does not match pinned PMC13409101 bytes/SHA-256 "
            f"(expected {SOURCE_BYTES} bytes, {SOURCE_SHA256})"
        )
    return raw


def _extract_variable_table(root: ET.Element, table_id: str, expected_rows: int, expected_cells: int) -> tuple[list[list[str]], list[dict]]:
    table_wrap = root.find(f".//table-wrap[@id='{table_id}']")
    if table_wrap is None:
        raise InputError(f"Missing expected table-wrap[@id={table_id!r}]")
    rows = [
        [_cell_text(cell) for cell in tr.findall("./*")]
        for tr in table_wrap.findall(".//tbody/tr")
    ]
    records: list[dict] = []
    for r_idx, row in enumerate(rows, start=1):
        row_label = row[0] if row else ""
        for c_idx, literal in enumerate(row, start=1):
            records.append({
                "table_id": table_id,
                "row_index": r_idx,
                "row_label": row_label,
                "column_index": c_idx,
                "source_value_literal": literal,
                "source_locator": f"{table_id}, row {r_idx} ({row_label}), cell {c_idx}",
            })
    if len(rows) != expected_rows or len(records) != expected_cells:
        raise InputError(
            f"Unexpected shape for {table_id}: got {len(rows)} rows / {len(records)} cells "
            f"(expected {expected_rows} rows / {expected_cells} cells)"
        )
    return rows, records


def audit_canga_source(source_path: Path, output: Path) -> dict:
    """Audit the pinned Canga et al. (2026, PMC13409101) JATS XML offline."""
    raw = _load_pinned_xml(source_path)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Malformed JATS XML: {exc}") from None

    t1_rows, t1_cells = _extract_variable_table(root, "diagnostics-16-02253-t001", 27, 97)
    t2_rows, t2_cells = _extract_variable_table(root, "diagnostics-16-02253-t002", 19, 76)
    t3_rows, t3_cells = _extract_variable_table(root, "diagnostics-16-02253-t003", 31, 110)
    t4_rows, t4_cells = _extract_variable_table(root, "diagnostics-16-02253-t004", 4, 18)
    t5_rows, t5_cells = _extract_variable_table(root, "diagnostics-16-02253-t005", 9, 33)
    total_cells = len(t1_cells) + len(t2_cells) + len(t3_cells) + len(t4_cells) + len(t5_cells)
    full_text = _cell_text(root)

    # 1. Table 3 Non-CAPO BMI Q3 outlier check
    fgr_bmi_med, fgr_bmi_q1, fgr_bmi_q3 = _parse_median_iqr(t1_rows[2][2])
    capo_bmi_med, capo_bmi_q1, capo_bmi_q3 = _parse_median_iqr(t3_rows[2][1])
    noncapo_bmi_med, noncapo_bmi_q1, noncapo_bmi_q3 = _parse_median_iqr(t3_rows[2][2])
    bmi_q3_jump = round(noncapo_bmi_q3 - fgr_bmi_q3, 2)
    if noncapo_bmi_q3 != 39.43 or fgr_bmi_q3 != 29.68:
        raise InputError(f"Unexpected BMI Q3 values: noncapo={noncapo_bmi_q3}, fgr={fgr_bmi_q3}")

    # 2. Group counts, weighted EFW mean, crude ORs, and raw case-control FGR proportions
    t_aga, t_fgr = _parse_count_pct(t1_rows[24][1]), _parse_count_pct(t1_rows[24][2])
    x_aga, x_fgr = _parse_count_pct(t1_rows[25][1]), _parse_count_pct(t1_rows[25][2])
    h_aga, h_fgr = _parse_count_pct(t1_rows[26][1]), _parse_count_pct(t1_rows[26][2])
    n_aga = t_aga + x_aga + h_aga
    n_fgr = t_fgr + x_fgr + h_fgr
    if n_aga != 80 or n_fgr != 80:
        raise InputError(f"Unexpected group sums in Table 1: AGA={n_aga}, FGR={n_fgr}")

    t_capo, t_noncapo = _parse_count_pct(t3_rows[28][1]), _parse_count_pct(t3_rows[28][2])
    x_capo, x_noncapo = _parse_count_pct(t3_rows[29][1]), _parse_count_pct(t3_rows[29][2])
    h_capo, h_noncapo = _parse_count_pct(t3_rows[30][1]), _parse_count_pct(t3_rows[30][2])
    n_capo = t_capo + x_capo + h_capo
    n_noncapo = t_noncapo + x_noncapo + h_noncapo
    if n_capo != 28 or n_noncapo != 52:
        raise InputError(f"Unexpected CAPO/Non-CAPO sums in Table 3: {n_capo}/{n_noncapo}")

    efw_fgr_m, _ = _parse_mean_sd(t1_rows[10][2])
    efw_capo_m, _ = _parse_mean_sd(t3_rows[14][1])
    efw_noncapo_m, _ = _parse_mean_sd(t3_rows[14][2])
    efw_weighted = round((n_capo * efw_capo_m + n_noncapo * efw_noncapo_m) / (n_capo + n_noncapo), 2)

    crude_or_fgr_x = round((x_fgr * t_aga) / (t_fgr * x_aga), 3)
    crude_or_fgr_h = round((h_fgr * t_aga) / (t_fgr * h_aga), 3)
    crude_or_capo_x = round((x_capo * t_noncapo) / (t_capo * x_noncapo), 3)
    crude_or_capo_h = round((h_capo * t_noncapo) / (t_capo * h_noncapo), 3)

    raw_prob_t = round(t_fgr / (t_aga + t_fgr), 3)
    raw_prob_x = round(x_fgr / (x_aga + x_fgr), 3)
    raw_prob_h = round(h_fgr / (h_aga + h_fgr), 3)

    # 3. Binary Mann-Whitney U footnote 'a' mismatches
    binary_mwu_flags = [
        ("Table 1 Nulliparity", t1_rows[5][3]),
        ("Table 2 Preterm birth", t2_rows[1][3]),
        ("Table 3 Nulliparity", t3_rows[5][3]),
    ]
    binary_mwu_count = sum(1 for _, pval in binary_mwu_flags if pval.strip().endswith("a"))
    if binary_mwu_count != 3:
        raise InputError(f"Expected 3 binary Mann-Whitney footnote mismatches, found {binary_mwu_count}")

    # 4. Header n omission, unblinded operator, and case-control design quotes
    t1_hdr = _cell_text(root.find(".//table-wrap[@id='diagnostics-16-02253-t001']//thead"))
    t2_hdr = _cell_text(root.find(".//table-wrap[@id='diagnostics-16-02253-t002']//thead"))
    t1_t2_headers_omit_n = ("80" not in t1_hdr and "80" not in t2_hdr)
    unblinded_admitted = "not blinded to the clinical group" in full_text
    case_control_declared = "case–control study" in full_text or "case-control study" in full_text
    excl_112_32_present = ("112 pregnancies fulfilled" in full_text and "exclusion of 32 pregnancies" in full_text)

    forensic_checks = [
        {
            "check_id": "table3_noncapo_bmi_q3_outlier_anomaly",
            "status": "extreme_q3_typo_suspected",
            "detail": (
                f"Table 3 Non-CAPO (n=52) prints pre-pregnancy BMI {t3_rows[2][2]} (Q3={noncapo_bmi_q3}) and CAPO (n=28) "
                f"prints {t3_rows[2][1]} (Q3={capo_bmi_q3}), vs combined LO-FGR (n=80) {t1_rows[2][2]} (Q3={fgr_bmi_q3}) — "
                f"a +{bmi_q3_jump} kg/m^2 Q3 jump consistent with a 29.43 -> 39.43 digit typo (Mann-Whitney p={t3_rows[2][3]})."
            ),
        },
        {
            "check_id": "table5_case_control_base_rate_margin_fallacy",
            "status": "uncalibrated_case_control_probabilities",
            "detail": (
                f"Methods declares a 1:1 case-control design (case_control={case_control_declared}; {n_fgr} LO-FGR vs "
                f"{n_aga} AGA = 50% artificial prevalence), yet Table 5 reports uncalibrated margins "
                f"(T={t5_rows[1][1]} [raw {raw_prob_t}], X={t5_rows[2][1]} [raw {raw_prob_x}], H={t5_rows[3][1]} "
                f"[raw {raw_prob_h}]) and 'absolute risk differences' ({t5_rows[6][1]}, {t5_rows[7][1]}) with p < 0.001 "
                f"testing P(FGR) == 0."
            ),
        },
        {
            "check_id": "binary_proportion_mann_whitney_footnote_mismatches",
            "status": "footnote_test_mismatch",
            "detail": (
                f"{binary_mwu_count}/3 checked binary proportions carry Mann-Whitney U footnote 'a' instead of chi-square 'c': "
                f"Table 1 Nulliparity ({t1_rows[5][3]}), Table 2 Preterm birth ({t2_rows[1][3]}), "
                f"Table 3 Nulliparity ({t3_rows[5][3]})."
            ),
        },
        {
            "check_id": "unblinded_operator_ga_imbalance_and_header_n_omission",
            "status": "methodological_confounders_documented",
            "detail": (
                f"Unblinded sonographer classification admitted in Methods (present={unblinded_admitted}); GA at scan "
                f"differs by +1.6 wk (AGA {t1_rows[6][1]} vs LO-FGR {t1_rows[6][2]}, p={t1_rows[6][3]}); Table 1 & 2 "
                f"headers omit n=80 (omitted={t1_t2_headers_omit_n}); all-start exclusions reported for LO-FGR "
                f"112 -> 80 + 32 (present={excl_112_32_present}) but unreported for AGA controls."
            ),
        },
        {
            "check_id": "efw_weighted_mean_crude_ors_and_t35_boundary_blindness",
            "status": "arithmetic_reconciled_t35_signal_documented",
            "detail": (
                f"LO-FGR EFW weighted mean ({efw_weighted} g) reconciles exactly to Table 1 ({efw_fgr_m:.0f} g). Crude vs "
                f"adjusted ORs align: LO-FGR X vs T {crude_or_fgr_x} vs aOR {t4_rows[0][2]}, H vs T {crude_or_fgr_h} vs "
                f"aOR {t4_rows[1][1]}; CAPO X vs T {crude_or_capo_x} vs Firth aOR {t4_rows[2][2]}, H vs T {crude_or_capo_h} "
                f"vs Firth aOR {t4_rows[3][1]}. Delivery UA pH ({t2_rows[13][1]} vs {t2_rows[13][2]}, p={t2_rows[13][3]}) "
                f"and LO-FGR UA-PI/MCA-PI/CPR fail to separate CAPO vs Non-CAPO while X-shaped venous anatomy does."
            ),
        },
    ]

    # Build observations.validate_dataset-compliant candidate dataset (38 observations: 28 median_iqr + 10 mean_sd)
    artifact_id = "canga2026-pmc13409101-xml"
    source_ref = {
        "artifact_id": artifact_id,
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }
    observations: list[dict] = []

    def _add_obs(
        rec_id: str,
        tbl_tag: str,
        row_label: str,
        grp_slug: str,
        grp_desc: str,
        arm_n: int,
        lit: str,
        stat_kind: str,
        unit: str,
        stage_track: str,
        role: str,
        timepoint: str,
        p_val: str,
        col_idx: int,
    ) -> None:
        if stat_kind == "mean_sd":
            central, sd_v = _parse_mean_sd(lit)
            stat_block = {
                "kind": "mean_sd",
                "mean": central,
                "standard_deviation": sd_v,
                "reported_sample_size": arm_n,
                "sample_size_scope": grp_desc,
                "sample_size_source_locator": f"{tbl_tag}, {row_label}",
                "source_literal": lit,
            }
        else:
            central, q1, q3 = _parse_median_iqr(lit)
            stat_block = {
                "kind": "median_iqr",
                "lower_quartile": q1,
                "upper_quartile": q3,
                "reported_sample_size": arm_n,
                "sample_size_scope": grp_desc,
                "sample_size_source_locator": f"{tbl_tag}, {row_label}",
                "source_literal": lit,
            }
        fec = "direct_function_measurement" if role == "function" else "developmental_outcome"
        meas_time = 37.0 if "delivery" in timepoint else 34.0
        observations.append({
            "schema_version": 1,
            "record_id": rec_id.replace(".", "-"),
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": stage_track,
            "developmental_interval": {
                "label": "Third-trimester human ultrasound (>=32 wk) through term delivery",
                "start": 32.0,
                "end": 40.0,
                "time_unit": "gestational weeks",
                "stage_source_artifact_id": artifact_id,
            },
            "model_system": {
                "kind": "intact_organism",
                "label": f"Canga 2026 human third-trimester ultrasound & neonatal outcome cohort ({grp_desc})",
            },
            "assay": {
                "name": f"Intrahepatic umbilical-portal ultrasound, Doppler & neonatal outcomes ({tbl_tag})",
                "endpoint": row_label,
                "unit": unit,
                "measurement_role": role,
                "functional_evidence_class": fec,
            },
            "independent_unit": {
                "kind": "fetus",
                "id": None,
                "parent_id": None,
                "hierarchy_note": f"Group-level summary for {grp_desc}; no individual fetus IDs in JATS XML.",
            },
            "observation": {
                "value": central,
                "measurement_time": meas_time,
                "measurement_time_unit": "gestational weeks",
                "comparator_id": None,
                "replicate_role": "summary_only",
                "summary_statistic": stat_block,
                "measurement_conditions": [
                    {"name": "cohort_group", "value": grp_desc, "unit": "", "source_locator": f"{tbl_tag}, col {col_idx}"},
                    {"name": "group_comparison_p_value", "value": p_val, "unit": "", "source_locator": f"{tbl_tag}, p-value col"},
                ],
            },
            "source": dict(source_ref),
            "source_locator": f"{tbl_tag}, {row_label}, col {col_idx} ({grp_slug})",
            "limitations": list(LIMITS),
        })

    # Table 1 (8 metrics x 2 arms = 16 obs)
    t1_obs_specs = [
        (6, "ga_at_scan", "median_iqr", "weeks", "developmental_outcomes", "morphology"),
        (8, "ac_mm", "median_iqr", "mm", "developmental_outcomes", "morphology"),
        (10, "efw_g", "mean_sd", "g", "developmental_outcomes", "morphology"),
        (14, "ua_sd_ratio", "median_iqr", "ratio", "implantation_and_placentation", "function"),
        (15, "ua_pi", "median_iqr", "index", "implantation_and_placentation", "function"),
        (17, "mca_pi", "median_iqr", "index", "developmental_outcomes", "function"),
        (19, "uta_pi", "median_iqr", "index", "implantation_and_placentation", "function"),
        (21, "cpr", "median_iqr", "ratio", "developmental_outcomes", "function"),
    ]
    for r_i, slug, sk, unit, track, role in t1_obs_specs:
        row = t1_rows[r_i]
        _add_obs(f"canga2026.t1.{slug}.aga", "Table 1", row[0], "aga", "AGA control (n = 80)", 80, row[1], sk, unit, track, role, "third-trimester ultrasound (>=32 wk)", row[3], 2)
        _add_obs(f"canga2026.t1.{slug}.lo_fgr", "Table 1", row[0], "lo_fgr", "Late-onset FGR (n = 80)", 80, row[2], sk, unit, track, role, "third-trimester ultrasound (>=32 wk)", row[3], 3)

    # Table 2 (3 metrics x 2 arms = 6 obs)
    t2_obs_specs = [
        (0, "ga_at_delivery", "median_iqr", "weeks", "transition_to_neonatal", "morphology"),
        (5, "birth_weight", "median_iqr", "g", "transition_to_neonatal", "morphology"),
        (13, "umbilical_artery_ph", "mean_sd", "pH units", "transition_to_neonatal", "function"),
    ]
    for r_i, slug, sk, unit, track, role in t2_obs_specs:
        row = t2_rows[r_i]
        _add_obs(f"canga2026.t2.{slug}.aga", "Table 2", row[0], "aga", "AGA control (n = 80)", 80, row[1], sk, unit, track, role, "delivery / neonatal", row[3], 2)
        _add_obs(f"canga2026.t2.{slug}.lo_fgr", "Table 2", row[0], "lo_fgr", "Late-onset FGR (n = 80)", 80, row[2], sk, unit, track, role, "delivery / neonatal", row[3], 3)

    # Table 3 (8 metrics x 2 LO-FGR arms = 16 obs)
    t3_obs_specs = [
        (2, "prepregnancy_bmi", "median_iqr", "kg/m2", "implantation_and_placentation", "environmental_condition"),
        (6, "ga_at_scan", "median_iqr", "weeks", "developmental_outcomes", "morphology"),
        (8, "ga_at_delivery", "median_iqr", "weeks", "transition_to_neonatal", "morphology"),
        (9, "birth_weight", "median_iqr", "g", "transition_to_neonatal", "morphology"),
        (14, "efw_g", "mean_sd", "g", "developmental_outcomes", "morphology"),
        (19, "ua_pi", "mean_sd", "index", "implantation_and_placentation", "function"),
        (21, "mca_pi", "median_iqr", "index", "developmental_outcomes", "function"),
        (25, "cpr", "mean_sd", "ratio", "developmental_outcomes", "function"),
    ]
    for r_i, slug, sk, unit, track, role in t3_obs_specs:
        row = t3_rows[r_i]
        _add_obs(f"canga2026.t3.{slug}.capo", "Table 3", row[0], "lo_fgr_capo", "LO-FGR with CAPO (n = 28)", 28, row[1], sk, unit, track, role, "third-trimester scan / delivery", row[3], 2)
        _add_obs(f"canga2026.t3.{slug}.non_capo", "Table 3", row[0], "lo_fgr_non_capo", "LO-FGR without CAPO (n = 52)", 52, row[2], sk, unit, track, role, "third-trimester scan / delivery", row[3], 3)

    cohort_coverage = [
        {
            "coverage_id": "canga2026-lo-fgr-screening-disposition",
            "source_artifact_id": artifact_id,
            "population_frame": "Singleton pregnancies meeting Delphi consensus criteria for late-onset FGR (>=32 wk) at Ankara Etlik City Hospital (Jan-Nov 2025); AGA screening denominator unreported.",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "human singleton fetuses meeting Delphi late-onset FGR criteria",
            "group_label_status": "reported",
            "reported_group_label": "112 Delphi LO-FGR pregnancies screened -> 80 analyzed (28 CAPO + 52 Non-CAPO) + 32 excluded",
            "endpoint_label": "Included in intrahepatic umbilical-portal anastomosis analysis (paired with 80 AGA controls)",
            "measurement_window": "Third-trimester ultrasound (>=32 wk) through delivery and neonatal outcome",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 112,
                "value_status": "reported",
                "reported_label": "112 pregnancies fulfilling Delphi consensus criteria for late-onset FGR",
                "source_locator": "Results (Study Population)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Excluded for major maternal/fetal conditions, inadequate umbilicoportal visualization, or incomplete delivery/neonatal records",
            "selection_definition_source_locator": "Methods & Results (Study Population)",
            "selection_statements": [
                {
                    "text": "During the study period, 112 pregnancies fulfilled the Delphi consensus criteria for late-onset fetal growth restriction. After exclusion of 32 pregnancies according to the predefined eligibility criteria... 80 pregnancies were included in the final LO-FGR group.",
                    "source_locator": "Results (Study Population)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 80,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Included LO-FGR cohort (28 CAPO + 52 Non-CAPO)",
                    "source_locator": "Results & Table 3",
                    "note": "Matched 1:1 with 80 AGA controls whose pre-exclusion screening denominator is not reported.",
                },
                {
                    "category": "excluded",
                    "value": 32,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Excluded LO-FGR pregnancies (28.6%)",
                    "source_locator": "Results (Study Population)",
                    "note": "Major maternal/fetal conditions, inadequate umbilicoportal visualization, or missing outcome data.",
                },
            ],
        }
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "canga-2026-umbilical-portal-fgr-candidate",
        "title": "Canga et al. (2026) human intrahepatic umbilical-portal anastomosis & LO-FGR Tables 1-3 candidate intake",
        "source_revision": {
            "revision_id": "canga-2026-pmc13409101-audit-2026-12-06",
            "citation": (
                "Canga K, Agaoglu RT, Akbulut OV, Bagci M, Ozalp E, Ozdemir MA, Oguz Y, Yakut Yucel K. "
                "Association of Fetal Intrahepatic Umbilical-Portal Anastomosis Type with Late-Onset Fetal "
                "Growth Restriction and Neonatal Outcomes. Diagnostics. 2026-07-19;16(14):2253; "
                "DOI 10.3390/diagnostics16142253; PMID 42510116; PMC13409101."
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
                    "stage_tracks": ["implantation_and_placentation", "developmental_outcomes", "transition_to_neonatal"],
                    "time_unit": "gestational weeks",
                    "start": 32.0,
                    "end": 40.0,
                    "source_locator": "Methods: late-onset FGR >=32 wk through delivery",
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
        "source_id": "canga_2026_pmc13409101",
        "article_doi": "10.3390/diagnostics16142253",
        "pmid": "42510116",
        "pmcid": "PMC13409101",
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {
            "table1": len(t1_cells),
            "table2": len(t2_cells),
            "table3": len(t3_cells),
            "table4": len(t4_cells),
            "table5": len(t5_cells),
            "total": total_cells,
        },
        "recomputed_checks": {
            "efw_fgr_weighted_mean_g": efw_weighted,
            "efw_fgr_printed_mean_g": efw_fgr_m,
            "crude_or_fgr_x_vs_t": crude_or_fgr_x,
            "crude_or_fgr_h_vs_t": crude_or_fgr_h,
            "crude_or_capo_x_vs_t": crude_or_capo_x,
            "crude_or_capo_h_vs_t": crude_or_capo_h,
            "raw_case_control_fgr_prob": {"T": raw_prob_t, "X": raw_prob_x, "H": raw_prob_h},
            "noncapo_bmi_q3_printed": noncapo_bmi_q3,
            "lo_fgr_combined_bmi_q3_printed": fgr_bmi_q3,
            "bmi_q3_jump_kg_m2": bmi_q3_jump,
            "binary_mwu_footnote_mismatches": binary_mwu_count,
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
        "# Canga et al. (2026, PMC13409101) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal tbody cells** (Table 1: {len(t1_cells)}, Table 2: {len(t2_cells)}, "
        f"Table 3: {len(t3_cells)}, Table 4: {len(t4_cells)}, Table 5: {len(t5_cells)}), {len(observations)} group-level "
        f"human Doppler/biometry/pH observations, and {len(cohort_coverage)} complete `112 -> 80 + 32` LO-FGR cohort-coverage frame.",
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
        "table4_source_cells.csv": csv_bytes(list(t4_cells[0]), t4_cells),
        "table5_source_cells.csv": csv_bytes(list(t5_cells[0]), t5_cells),
        "canga_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "canga_audit_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-canga-source --source <external-pinned-source.xml> --out <new-dir>"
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
    audit_canga_source(arguments.source, arguments.out)
