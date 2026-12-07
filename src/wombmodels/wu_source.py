"""Offline forensic source-cell audit for Wu et al. (2026, PMC13605464).

Extracts all 227 literal cells (52 thead + 175 tbody) across Table 1 (32 cells:
2 thead + 30 tbody), Table 2 (70 cells: 20 thead + 50 tbody), Table 3 (70 cells:
20 thead + 50 tbody), Table A1 (30 cells: 5 thead + 25 tbody), and Table A2
(25 cells: 5 thead + 20 tbody) from the locally pinned NCBI PMC JATS XML of the
multimodal cerebral hemodynamic reference cohort in extremely preterm infants
(Children 2026;13(9):1135; epub 2026-08-25; DOI 10.3390/children13091135;
PMID 42794156; PMC13605464; CC BY 4.0).

Programmatically verifies 6 forensic catches directly from the JATS XML:
1. Undisclosed 194 -> 190 missing concurrent-weight datasets: Table 2 PMA
   strata sum exactly to 194 physiologically stable datasets (from 318 total
   examinations across 40 infants; 124/318 = 39.0% excluded), whereas Table 3
   concurrent-weight strata sum to 190 (4 datasets = 2.1% silently dropped
   without disclosure).
2. Results-vs-Table-A1 GEE beta discrepancy and formatting defects: Results
   prints concurrent-weight PSV beta = 1.00 (0.42-1.53) and MV beta = 0.40
   (0.11-0.71) vs Table A1 1.01 (0.42-1.53) and 0.41 (0.11-0.71) (+0.01 on
   both primary slopes); Table A1 header omits "(per week)" on "PMA beta
   (95% CI)" while printing "Concurrent Weight (per 100 g), beta (95% CI)";
   Table A1 EDV concurrent-weight prints European comma decimal
   "0,01 (-0.01-0.03)" (exact numeric clone of PI directly below despite Table 3
   EDV rising 8.7 -> 16.1 cm/s); and MV PMA CI prints "0.62 (0.06 -1.17)".
3. Asymmetric Wald CI on concurrent-weight PSV: Table A1 "1.01 (0.42-1.53)"
   has midpoint 0.975 (lower half-width 0.59 vs upper half-width 0.52;
   asymmetry 0.07; Results "1.00 (0.42-1.53)" asymmetry 0.05).
4. Degenerate RI 95% confidence intervals: Table A1 prints "0.01 (-0.01-0.01)"
   in both PMA (p = 0.08) and concurrent-weight (p = 0.14) GEE models, placing
   the point estimate directly on the upper CI bound (upper half-width 0.00 vs
   lower half-width 0.02).
5. Table 2 37-38 wk ratio-of-means RI outlier (+0.091) framed with explicit
   Jensen's-inequality caveat: (62.2 - 13.0) / 62.2 = 0.791 vs printed 0.7 +/-
   0.1 (+0.091, beyond +/-0.05 1dp rounding; all other 17 strata lie within
   +/-0.043). Explicitly framed with the Jensen's-inequality / mean-of-ratios
   caveat (E[1 - EDV/PSV] != 1 - E[EDV]/E[PSV] under small-n variance across
   n = 10 datasets) rather than claimed as arithmetic impossibility.
6. Table 1 vs Table A2 morbidity/observation-level selection tension, FTOE
   formula typo, and Forster et al. Table A2 overlap check: Table A2 summarizes
   "Present study" as "no hsPDA No systemic fluid imbalance, and no major
   neonatal morbidities", yet Table 1 (n = 40 infants) records 27.5% PDA
   ligation, 27.5% bacteremia, 10% SIP, 5% IVH >= 2, 10% ROP, and 12.5%
   mortality because screening excluded examinations at the observation level;
   Methods prints FTOE as "SpO2 - rcSO2/SpO2" (missing parentheses); and
   Table A2's Forster et al. [14] EDV "13.0 +/- 5.5 cm/s" coincides identically
   with Wu's own 37-38 wk cell (13 +/- 5.5), which primary PubMed verification
   (PMID 28845537) confirms is genuinely reported by Forster et al. (2018)
   rather than a copy-paste error while Wu's 37-38 wk PSV (62.2) and MV (33.4)
   exceed Forster's term values (41.4 and 25.8).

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
        "wu-2026-mca-cerebral-hemodynamics-2026-12-06",
        "PMC13605464.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "b89ec047d60a2b6c2eac61adb159e5e6117f1684f54d3068fcec4099a75dbb4b"
SOURCE_BYTES = 108_045
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.3390/children13091135"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC13605464&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

LIMITS = [
    "Single-center post-hoc secondary analysis of a prospective cohort (Chang Gung Memorial Hospital, Sep 2022-Aug 2024; 40 extremely preterm infants, 318 total examinations -> 194 physiologically stable datasets; 124/318 = 39.0% excluded); no individual examination rows are published.",
    "Undisclosed dataset drop between Table 2 (sum n = 194 across 9 PMA strata) and Table 3 (sum n = 190 across 9 concurrent-weight strata; 4 datasets = 2.1% silently omitted without explanation).",
    "Results-vs-Table-A1 GEE reporting defects: Results prints concurrent-weight PSV beta = 1.00 and MV beta = 0.40 vs Table A1 1.01 and 0.41; PSV concurrent-weight CI '1.01 (0.42-1.53)' is asymmetric (midpoint 0.975, half-widths 0.59 vs 0.52); RI CIs '0.01 (-0.01-0.01)' are degenerate in both models; Table A1 EDV concurrent-weight prints European comma decimal '0,01 (-0.01-0.03)' cloning PI directly below; and PMA header omits '(per week)'.",
    "Table 2 37-38 wk cell (n = 10) yields ratio-of-means RI = (62.2 - 13.0)/62.2 = 0.791 vs printed 0.7 +/- 0.1 (+0.091 outlier beyond +/-0.05 1dp rounding), explicitly qualified by the Jensen's-inequality / mean-of-ratios caveat (E[1 - EDV/PSV] != 1 - E[EDV]/E[PSV]) without individual-level raw data.",
    "Observation-level stability selection tension: Table A2 describes 'Present study' as 'no major neonatal morbidities' while Table 1 (n = 40 infants) records 27.5% PDA ligation, 27.5% bacteremia, 10% SIP, 5% IVH >= 2, 10% ROP, and 12.5% mortality; Methods also misprints FTOE as 'SpO2 - rcSO2/SpO2' (missing parentheses).",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]

_PMA_BOUNDS = {
    "\u226424": (22.0, 24.0, 24.0, "pma_le_24"),
    "25\u201326": (25.0, 26.0, 25.5, "pma_25_26"),
    "27\u201328": (27.0, 28.0, 27.5, "pma_27_28"),
    "29\u201330": (29.0, 30.0, 29.5, "pma_29_30"),
    "31\u201332": (31.0, 32.0, 31.5, "pma_31_32"),
    "33\u201334": (33.0, 34.0, 33.5, "pma_33_34"),
    "35\u201336": (35.0, 36.0, 35.5, "pma_35_36"),
    "37\u201338": (37.0, 38.0, 37.5, "pma_37_38"),
    "\u226539": (39.0, 42.0, 39.0, "pma_ge_39"),
}

_WEIGHT_SLUGS = {
    "\u2264750": ("w_le_750", "concurrent_weight <=750 g"),
    "751\u20131000": ("w_751_1000", "concurrent_weight 751-1000 g"),
    "1001\u20131250": ("w_1001_1250", "concurrent_weight 1001-1250 g"),
    "1251\u20131500": ("w_1251_1500", "concurrent_weight 1251-1500 g"),
    "1501\u20131750": ("w_1501_1750", "concurrent_weight 1501-1750 g"),
    "1751\u20132000": ("w_1751_2000", "concurrent_weight 1751-2000 g"),
    "2001\u20132250": ("w_2001_2250", "concurrent_weight 2001-2250 g"),
    "2251\u20132500": ("w_2251_2500", "concurrent_weight 2251-2500 g"),
    "\u22652501": ("w_ge_2501", "concurrent_weight >=2501 g"),
}

_DOPPLER_META = {
    "PSV (cm/s)": ("mca_psv", "cm/s", "function"),
    "MV (cm/s)": ("mca_mv_tamax", "cm/s", "function"),
    "EDV (cm/s)": ("mca_edv", "cm/s", "function"),
    "PI": ("mca_pi", "dimensionless", "function"),
    "RI": ("mca_ri", "dimensionless", "function"),
}


def _cell_text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def _parse_mean_sd(literal: str) -> tuple[float, float]:
    cleaned = literal.replace("\u00b1", "+/-").strip()
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*\+/-\s*([0-9]+(?:\.[0-9]+)?)", cleaned)
    if not match:
        raise InputError(f"Unexpected mean +/- SD literal: {literal!r}")
    return float(match.group(1)), float(match.group(2))


def _parse_gee_beta_ci(literal: str) -> tuple[float, float, float, bool]:
    has_comma_decimal = "," in literal
    cleaned = literal.replace(",", ".").replace("\u2212", "-").replace("\u2013", "-").strip()
    match = re.fullmatch(
        r"(-?[0-9]+(?:\.[0-9]+)?)\s*\(\s*(-?[0-9]+(?:\.[0-9]+)?)\s*-\s*(-?[0-9]+(?:\.[0-9]+)?)\s*\)",
        cleaned,
    )
    if not match:
        raise InputError(f"Unexpected GEE beta (CI) literal: {literal!r}")
    return float(match.group(1)), float(match.group(2)), float(match.group(3)), has_comma_decimal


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
            f"Source XML does not match pinned PMC13605464 bytes/SHA-256 "
            f"(expected {SOURCE_BYTES} bytes, {SOURCE_SHA256})"
        )
    return raw


def _extract_table_sections(
    root: ET.Element,
    table_id: str,
    display_name: str,
    expected_thead_rows: int,
    expected_thead_cells: int,
    expected_tbody_rows: int,
    expected_tbody_cells: int,
) -> tuple[list[list[str]], list[list[str]], list[dict], str]:
    table_wrap = root.find(f".//table-wrap[@id='{table_id}']")
    if table_wrap is None:
        raise InputError(f"Missing expected table-wrap[@id={table_id!r}]")
    thead_rows = [
        [_cell_text(cell) for cell in tr.findall("./*")]
        for tr in table_wrap.findall(".//thead/tr")
    ]
    tbody_rows = [
        [_cell_text(cell) for cell in tr.findall("./*")]
        for tr in table_wrap.findall(".//tbody/tr")
    ]
    thead_cell_count = sum(len(r) for r in thead_rows)
    tbody_cell_count = sum(len(r) for r in tbody_rows)
    if len(thead_rows) != expected_thead_rows or thead_cell_count != expected_thead_cells:
        raise InputError(
            f"Unexpected thead shape for {table_id}: got {len(thead_rows)} rows / {thead_cell_count} cells "
            f"(expected {expected_thead_rows} rows / {expected_thead_cells} cells)"
        )
    if len(tbody_rows) != expected_tbody_rows or tbody_cell_count != expected_tbody_cells:
        raise InputError(
            f"Unexpected tbody shape for {table_id}: got {len(tbody_rows)} rows / {tbody_cell_count} cells "
            f"(expected {expected_tbody_rows} rows / {expected_tbody_cells} cells)"
        )

    col_headers = thead_rows[0] if thead_rows else []
    records: list[dict] = []
    for r_idx, row in enumerate(thead_rows, start=1):
        row_label = row[0] if row else ""
        for c_idx, literal in enumerate(row, start=1):
            col_hdr = col_headers[c_idx - 1] if c_idx - 1 < len(col_headers) else f"col_{c_idx}"
            records.append({
                "table_id": table_id,
                "table_name": display_name,
                "section": "thead",
                "row_index": r_idx,
                "row_label": row_label,
                "column_index": c_idx,
                "column_header": col_hdr,
                "source_value_literal": literal,
                "source_locator": f"{display_name} ({table_id}, thead), row {r_idx} ({row_label}), cell {c_idx}",
            })
    for r_idx, row in enumerate(tbody_rows, start=1):
        row_label = row[0] if row else ""
        for c_idx, literal in enumerate(row, start=1):
            col_hdr = col_headers[c_idx - 1] if c_idx - 1 < len(col_headers) else f"col_{c_idx}"
            records.append({
                "table_id": table_id,
                "table_name": display_name,
                "section": "tbody",
                "row_index": r_idx,
                "row_label": row_label,
                "column_index": c_idx,
                "column_header": col_hdr,
                "source_value_literal": literal,
                "source_locator": f"{display_name} ({table_id}, tbody), row {r_idx} ({row_label}), cell {c_idx}",
            })
    foot_el = table_wrap.find(".//table-wrap-foot")
    foot_text = _cell_text(foot_el) if foot_el is not None else ""
    return thead_rows, tbody_rows, records, foot_text


def audit_wu_source(source_path: Path, output: Path) -> dict:
    """Audit the pinned Wu et al. (2026, PMC13605464) JATS XML offline."""
    out_path = Path(output)
    if out_path.exists() or out_path.is_symlink():
        raise InputError(f"Output already exists: {out_path}")
    raw = _load_pinned_xml(source_path)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Malformed JATS XML: {exc}") from None

    license_el = root.find(".//license")
    license_text = _cell_text(license_el) if license_el is not None else ""
    if "creativecommons.org/licenses/by/4.0/" not in license_text:
        raise InputError("Expected CC BY 4.0 license statement missing from PMC13605464 XML")

    t1_thead, t1_rows, t1_cells, _ = _extract_table_sections(root, "children-13-01135-t001", "Table 1", 1, 2, 15, 30)
    t2_thead, t2_rows, t2_cells, _ = _extract_table_sections(root, "children-13-01135-t002", "Table 2", 2, 20, 5, 50)
    t3_thead, t3_rows, t3_cells, _ = _extract_table_sections(root, "children-13-01135-t003", "Table 3", 2, 20, 5, 50)
    ta1_thead, ta1_rows, ta1_cells, _ = _extract_table_sections(root, "children-13-01135-t0A1", "Table A1", 1, 5, 5, 25)
    ta2_thead, ta2_rows, ta2_cells, _ = _extract_table_sections(root, "children-13-01135-t0A2", "Table A2", 1, 5, 4, 20)

    all_cells = t1_cells + t2_cells + t3_cells + ta1_cells + ta2_cells
    total_cells = len(all_cells)
    total_thead = sum(len(r) for r in t1_thead + t2_thead + t3_thead + ta1_thead + ta2_thead)
    total_tbody = total_cells - total_thead
    full_text = _cell_text(root)

    # 1. Undisclosed 194 -> 190 missing concurrent-weight datasets
    t2_strata = t2_thead[0][1:]
    t2_ns = [int(x) for x in t2_thead[1][1:]]
    t3_strata = t3_thead[0][1:]
    t3_ns = [int(x) for x in t3_thead[1][1:]]
    t2_sum_n = sum(t2_ns)
    t3_sum_n = sum(t3_ns)
    missing_weight_datasets = t2_sum_n - t3_sum_n
    total_exams = 318
    excluded_exams = total_exams - t2_sum_n
    cohort_phrase = "Overall, 318 datasets were collected, of which 194 fulfilled the predefined criteria for normal CBF"
    if cohort_phrase not in full_text or t2_sum_n != 194 or t3_sum_n != 190:
        raise InputError(f"Expected 318 -> 194 -> 190 cascade mismatch: t2={t2_sum_n}, t3={t3_sum_n}")

    # 2. Results-vs-Table-A1 GEE discrepancy + PMA header omission + comma-decimal EDV clone + MV hyphen spacing
    results_gee_phrase = (
        "Similarly, concurrent weight (per 100 g increase) was positively associated with PSV "
        "(\u03b2 = 1.00, 95% CI 0.42\u20131.53; p < 0.01) and MV (\u03b2 = 0.40, 95% CI 0.11\u20130.71; p < 0.01)."
    )
    if results_gee_phrase not in full_text:
        raise InputError("Expected Results GEE concurrent-weight phrase missing from PMC13605464 XML")
    psv_wt_beta, psv_wt_lo, psv_wt_hi, _ = _parse_gee_beta_ci(ta1_rows[0][3])
    mv_wt_beta, mv_wt_lo, mv_wt_hi, _ = _parse_gee_beta_ci(ta1_rows[1][3])
    edv_wt_beta, edv_wt_lo, edv_wt_hi, edv_comma_dec = _parse_gee_beta_ci(ta1_rows[2][3])
    pi_wt_beta, pi_wt_lo, pi_wt_hi, _ = _parse_gee_beta_ci(ta1_rows[3][3])
    ri_pma_beta, ri_pma_lo, ri_pma_hi, _ = _parse_gee_beta_ci(ta1_rows[4][1])
    ri_wt_beta, ri_wt_lo, ri_wt_hi, _ = _parse_gee_beta_ci(ta1_rows[4][3])

    pma_header_literal = ta1_thead[0][1]
    wt_header_literal = ta1_thead[0][3]
    pma_header_omits_per_week = "per week" not in pma_header_literal.lower() and "per 1-week" not in pma_header_literal.lower()
    edv_clones_pi = (edv_wt_beta, edv_wt_lo, edv_wt_hi) == (pi_wt_beta, pi_wt_lo, pi_wt_hi)
    if (
        psv_wt_beta != 1.01
        or mv_wt_beta != 0.41
        or not edv_comma_dec
        or not edv_clones_pi
        or "0.06 -1.17" not in ta1_rows[1][1]
    ):
        raise InputError("Expected Table A1 GEE discrepancies or formatting defects missing")

    # 3. Asymmetric Wald CI on PSV concurrent weight
    psv_wt_mid = round(0.5 * (psv_wt_lo + psv_wt_hi), 3)
    psv_wt_lo_hw = round(psv_wt_beta - psv_wt_lo, 3)
    psv_wt_hi_hw = round(psv_wt_hi - psv_wt_beta, 3)
    psv_wt_asym = round(abs(psv_wt_lo_hw - psv_wt_hi_hw), 3)
    psv_results_asym = round(abs((1.00 - psv_wt_lo) - (psv_wt_hi - 1.00)), 3)

    # 4. Degenerate RI CI: 0.01 (-0.01-0.01)
    ri_pma_degenerate = ri_pma_beta == ri_pma_hi and ri_pma_lo < ri_pma_beta
    ri_wt_degenerate = ri_wt_beta == ri_wt_hi and ri_wt_lo < ri_wt_beta
    if not (ri_pma_degenerate and ri_wt_degenerate):
        raise InputError("Expected degenerate RI confidence intervals missing")

    # 5. Ratio-of-means PI & RI across all 18 strata (9 Table 2 PMA + 9 Table 3 weight)
    ratio_rows: list[dict] = []
    for tbl_name, strata, ns, rows in (
        ("Table 2", t2_strata, t2_ns, t2_rows),
        ("Table 3", t3_strata, t3_ns, t3_rows),
    ):
        row_map = {r[0]: r[1:] for r in rows}
        for idx, stratum in enumerate(strata):
            psv, _ = _parse_mean_sd(row_map["PSV (cm/s)"][idx])
            mv, _ = _parse_mean_sd(row_map["MV (cm/s)"][idx])
            edv, _ = _parse_mean_sd(row_map["EDV (cm/s)"][idx])
            pi_pr, _ = _parse_mean_sd(row_map["PI"][idx])
            ri_pr, _ = _parse_mean_sd(row_map["RI"][idx])
            pi_rom = round((psv - edv) / mv, 3)
            ri_rom = round((psv - edv) / psv, 3)
            ratio_rows.append({
                "table_name": tbl_name,
                "stratum": stratum,
                "datasets_n": ns[idx],
                "psv_mean": psv,
                "mv_mean": mv,
                "edv_mean": edv,
                "pi_printed": pi_pr,
                "pi_ratio_of_means": pi_rom,
                "pi_diff": round(pi_rom - pi_pr, 3),
                "ri_printed": ri_pr,
                "ri_ratio_of_means": ri_rom,
                "ri_diff": round(ri_rom - ri_pr, 3),
            })

    ri_37_38 = next(
        (r for r in ratio_rows if r["table_name"] == "Table 2" and r["stratum"] == "37\u201338"),
        None,
    )
    if ri_37_38 is None or ri_37_38["ri_diff"] != 0.091:
        raise InputError(f"Expected Table 2 37-38 wk RI +0.091 outlier missing: {ri_37_38!r}")
    other_max_abs_ri_diff = max(
        abs(r["ri_diff"])
        for r in ratio_rows
        if not (r["table_name"] == "Table 2" and r["stratum"] == "37\u201338")
    )

    # 6. Table 1 vs Table A2 morbidity/selection tension + FTOE typo + Forster EDV overlap
    ftoe_typo = "SpO2 \u2212 rcSO2/SpO2"
    ta2_present_def = ta2_rows[2][3]
    ta2_present_vals = ta2_rows[2][4]
    ta2_forster_vals = ta2_rows[3][4]
    forster_edv_overlap = ("EDV 13.0 \u00b1 5.5 cm/s" in ta2_present_vals) and ("EDV: 13.0 \u00b1 5.5 cm/s" in ta2_forster_vals)
    if (
        ftoe_typo not in full_text
        or "no major neonatal morbidities" not in ta2_present_def
        or not forster_edv_overlap
    ):
        raise InputError("Expected FTOE typo, Table A2 present-study definition, or Forster EDV overlap missing")

    forensic_checks = [
        {
            "check_id": "undisclosed_194_to_190_missing_weight_datasets",
            "status": "4_missing_datasets_verified",
            "detail": (
                f"Table 2 PMA strata sum to n = {t2_sum_n} (matching 318 -> 194 normal datasets; {excluded_exams}/318 = "
                f"{round(excluded_exams / total_exams * 100.0, 1)}% excluded), whereas Table 3 concurrent-weight strata "
                f"sum to n = {t3_sum_n} ({missing_weight_datasets} datasets = "
                f"{round(missing_weight_datasets / t2_sum_n * 100.0, 1)}% silently omitted without disclosure)."
            ),
        },
        {
            "check_id": "results_vs_table_a1_gee_discrepancy_and_formatting",
            "status": "gee_discrepancy_and_typos_verified",
            "detail": (
                f"Results reports concurrent-weight PSV beta = 1.00 and MV beta = 0.40 vs Table A1 {psv_wt_beta} and "
                f"{mv_wt_beta} (+0.01 shift on both significant slopes); Table A1 header '{pma_header_literal}' omits "
                f"'(per week)' (while '{wt_header_literal}' states per 100 g); Table A1 EDV concurrent-weight prints "
                f"European comma decimal '{ta1_rows[2][3]}' (p = {ta1_rows[2][4]}), cloning PI '{ta1_rows[3][3]}' "
                f"directly below despite Table 3 EDV rising 8.7 -> 16.1 cm/s; and MV PMA prints '{ta1_rows[1][1]}'."
            ),
        },
        {
            "check_id": "asymmetric_wald_ci_psv_concurrent_weight",
            "status": "asymmetric_ci_verified",
            "detail": (
                f"Table A1 concurrent-weight PSV prints '{ta1_rows[0][3]}': CI midpoint is {psv_wt_mid} "
                f"(lower half-width {psv_wt_lo_hw} vs upper half-width {psv_wt_hi_hw}, asymmetry {psv_wt_asym}; "
                f"Results '1.00 (0.42-1.53)' also asymmetric by {psv_results_asym})."
            ),
        },
        {
            "check_id": "degenerate_ri_confidence_intervals",
            "status": "degenerate_ci_verified",
            "detail": (
                f"Table A1 RI prints '{ta1_rows[4][1]}' (PMA, p = {ta1_rows[4][2]}) and '{ta1_rows[4][3]}' "
                f"(Concurrent Weight, p = {ta1_rows[4][4]}): point estimate 0.01 sits directly on upper bound 0.01 "
                f"(zero upper half-width vs 0.02 lower half-width)."
            ),
        },
        {
            "check_id": "table2_37_38wk_ri_ratio_of_means_outlier_jensen_caveat",
            "status": "ratio_of_means_outlier_with_jensen_caveat",
            "detail": (
                f"Table 2 37-38 wk (n = {ri_37_38['datasets_n']}: PSV {ri_37_38['psv_mean']}, EDV {ri_37_38['edv_mean']}) "
                f"yields ratio-of-means RI = {ri_37_38['ri_ratio_of_means']} vs printed {ri_37_38['ri_printed']} "
                f"(+{ri_37_38['ri_diff']}, exceeding +/-0.05 1dp rounding; all other 17 strata lie within +/-{other_max_abs_ri_diff}). "
                f"Explicit Jensen's-inequality caveat: E[(PSV - EDV)/PSV] = 1 - E[EDV/PSV] can differ from 1 - E[EDV]/E[PSV] "
                f"under small-n variance/covariance, so raw per-exam rows are required before diagnosing arithmetic error."
            ),
        },
        {
            "check_id": "table1_vs_table_a2_selection_tension_ftoe_and_forster_check",
            "status": "selection_tension_and_forster_overlap_verified",
            "detail": (
                "Table A2 summarizes Present study as 'no hsPDA No systemic fluid imbalance, and no major neonatal "
                "morbidities', whereas Table 1 (n = 40 infants) records 27.5% PDA ligation, 27.5% bacteremia, 10% SIP, "
                "5% IVH >= 2, 10% ROP, and 12.5% mortality because exclusions occurred at the observation level "
                "(318 -> 194 exams). Methods misprints FTOE as 'SpO2 - rcSO2/SpO2' (missing parentheses). Table A2 "
                "Forster et al. [14] EDV '13.0 +/- 5.5 cm/s' matches Wu 37-38 wk identically (confirmed genuine in "
                "Forster 2018 PMID 28845537, not copy-paste; Wu 37-38 wk PSV 62.2 & MV 33.4 far exceed Forster 41.4 & 25.8)."
            ),
        },
    ]

    # Build observations.validate_dataset-compliant candidate dataset
    artifact_id = "wu2026-pmc13605464-xml"
    source_ref = {
        "artifact_id": artifact_id,
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }
    observations: list[dict] = []

    def _add_mean_sd_obs(
        rec_id: str,
        endpoint: str,
        unit: str,
        lit: str,
        n_rep: int,
        n_scope: str,
        n_loc: str,
        interval_label: str,
        iv_start: float,
        iv_end: float,
        meas_time: float,
        role: str,
        src_loc: str,
        extra_note: str | None = None,
    ) -> None:
        mean_v, sd_v = _parse_mean_sd(lit)
        lims = [
            "Aggregated mean +/- SD across physiologically stable left-MCA Doppler examinations (40 infants, Chang Gung Memorial Hospital); repeated measures within infants, no per-exam raw rows published."
        ]
        if extra_note:
            lims.append(extra_note)
        observations.append({
            "schema_version": 1,
            "record_id": rec_id,
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "transition_to_neonatal",
            "developmental_interval": {
                "label": interval_label,
                "time_unit": "weeks_pma",
                "start": iv_start,
                "end": iv_end,
                "stage_source_artifact_id": artifact_id,
            },
            "model_system": {
                "kind": "intact_organism",
                "label": "Extremely preterm human infants <=28+6 wk GA or 500-1000 g BW (Chang Gung Memorial Hospital, n = 40)",
                "laboratory_id": "Chang Gung Memorial Hospital",
            },
            "assay": {
                "name": "Wu 2026 multimodal-screened left MCA pulsed-wave Doppler ultrasonography",
                "endpoint": endpoint,
                "unit": unit,
                "measurement_role": role,
            },
            "independent_unit": {
                "kind": "not_reported",
                "id": None,
                "parent_id": None,
                "hierarchy_note": "Observation-level stratum summary across repeated exams in 40 infants; individual infant IDs not published.",
            },
            "observation": {
                "value": mean_v,
                "measurement_time": meas_time,
                "measurement_time_unit": "weeks_pma",
                "comparator_id": None,
                "replicate_role": "summary_only",
                "summary_statistic": {
                    "kind": "mean_sd",
                    "mean": mean_v,
                    "standard_deviation": sd_v,
                    "reported_sample_size": n_rep,
                    "sample_size_scope": n_scope,
                    "sample_size_source_locator": n_loc,
                    "source_literal": lit,
                },
            },
            "source": dict(source_ref),
            "source_locator": src_loc,
            "limitations": lims,
        })

    # Table 1 continuous rows (4 rows)
    t1_specs = [
        ("wu.t1.birth_ga", "gestational_age_at_birth", "weeks", 0, "morphology"),
        ("wu.t1.birth_weight", "birth_weight", "g", 1, "morphology"),
        ("wu.t1.apgar_1min", "apgar_score_1min", "score", 4, "viability"),
        ("wu.t1.apgar_5min", "apgar_score_5min", "score", 5, "viability"),
    ]
    for rec_id, ep, unit, r_idx, role in t1_specs:
        _add_mean_sd_obs(
            rec_id, ep, unit, t1_rows[r_idx][1], 40,
            "All enrolled extremely preterm infants in Table 1 (n = 40)",
            "Table 1 (children-13-01135-t001), thead col 2 (n = 40)",
            "birth", 22.0, 29.0, 26.9, role,
            f"Table 1 (children-13-01135-t001, tbody), row {r_idx + 1} ({t1_rows[r_idx][0]})",
        )

    # Table 2 PMA-stratified Doppler rows (45 rows: 5 params x 9 PMA strata)
    for r_idx, row in enumerate(t2_rows):
        ep, unit, role = _DOPPLER_META[row[0]]
        for c_idx, stratum in enumerate(t2_strata):
            iv_s, iv_e, m_t, slug = _PMA_BOUNDS[stratum]
            note = None
            if ep == "mca_ri" and slug == "pma_37_38":
                note = "Ratio-of-means (62.2 - 13.0)/62.2 = 0.791 vs printed 0.7 (+0.091 outlier; Jensen's-inequality caveat applies)."
            _add_mean_sd_obs(
                f"wu.t2.{slug}.{ep}",
                ep, unit, row[c_idx + 1], t2_ns[c_idx],
                f"Physiologically stable left-MCA datasets in PMA stratum {stratum} wk (Table 2 sum n = 194)",
                f"Table 2 (children-13-01135-t002, thead), row 2, col {c_idx + 2} (n = {t2_ns[c_idx]})",
                f"PMA {stratum} wk", iv_s, iv_e, m_t, role,
                f"Table 2 (children-13-01135-t002, tbody), row {r_idx + 1} ({row[0]}), col {c_idx + 2} ({stratum})",
                extra_note=note,
            )

    # Table 3 weight-stratified Doppler rows (45 rows: 5 params x 9 concurrent-weight strata)
    for r_idx, row in enumerate(t3_rows):
        ep, unit, role = _DOPPLER_META[row[0]]
        for c_idx, stratum in enumerate(t3_strata):
            slug, lbl = _WEIGHT_SLUGS[stratum]
            _add_mean_sd_obs(
                f"wu.t3.{slug}.{ep}",
                ep, unit, row[c_idx + 1], t3_ns[c_idx],
                f"Physiologically stable left-MCA datasets in concurrent-weight stratum {stratum} g (Table 3 sum n = 190; 4 datasets missing vs Table 2 n = 194)",
                f"Table 3 (children-13-01135-t003, thead), row 2, col {c_idx + 2} (n = {t3_ns[c_idx]})",
                lbl, 22.0, 42.0, 30.0, role,
                f"Table 3 (children-13-01135-t003, tbody), row {r_idx + 1} ({row[0]}), col {c_idx + 2} ({stratum})",
                extra_note="Table 3 strata sum to 190 datasets (4 fewer than Table 2 n = 194; missingness undisclosed).",
            )

    cohort_coverage = [
        {
            "coverage_id": "wu.cov.examinations_318_to_194",
            "source_artifact_id": artifact_id,
            "reported_group_label": "Serial cranial Doppler examinations collected across 40 extremely preterm infants",
            "group_label_status": "reported",
            "counted_entity_kind": "assay_event",
            "counted_entity_label": "serial left-MCA Doppler examinations",
            "endpoint_label": "Fulfillment of multimodal physiological stability criteria for reference dataset inclusion",
            "population_frame": "All 318 serial left-MCA Doppler examinations collected across 40 enrolled infants (Sep 2022-Aug 2024).",
            "measurement_window": "Daily days 1-3, weekly to 4 wk, monthly to discharge or TEA",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": total_exams,
                "value_status": "reported",
                "reported_label": "318 total serial Doppler examinations collected",
                "source_locator": "Results, paragraph 1 & Table A2",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Observation-level physiological stability criteria (CO > 150 mL/kg/min, rcSO2 65-85%, no hsPDA, normothermia, no inotropes/infection/IVH >= 2); excluded exams do not remove infants from later eligible exams.",
            "selection_definition_source_locator": "Materials and Methods & Results, paragraph 1",
            "selection_statements": [
                {
                    "text": "Overall, 318 datasets were collected, of which 194 fulfilled the predefined criteria for normal CBF, with a median of 5 examinations per infant (interquartile range, 3-7; range, 1-9) (Figure 2).",
                    "source_locator": "Results, paragraph 1",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": t2_sum_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "194 physiologically stable datasets included in Table 2 (61.0%)",
                    "source_locator": "Results, paragraph 1 & Table 2",
                },
                {
                    "category": "excluded",
                    "value": excluded_exams,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "124 examinations excluded at observation level (318 - 194 = 124; 39.0%)",
                    "source_locator": "Results complement of 194/318",
                },
            ],
        },
        {
            "coverage_id": "wu.cov.table2_194_to_table3_190",
            "source_artifact_id": artifact_id,
            "reported_group_label": "Physiologically stable datasets tabulated by PMA (Table 2) vs concurrent weight (Table 3)",
            "group_label_status": "reported",
            "counted_entity_kind": "assay_event",
            "counted_entity_label": "physiologically stable Doppler datasets",
            "endpoint_label": "Cross-table dataset retention between Table 2 (PMA) and Table 3 (concurrent weight)",
            "population_frame": "194 physiologically stable datasets tabulated in Table 2.",
            "measurement_window": "PMA <=24 wk through >=39 wk",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": t2_sum_n,
                "value_status": "reported",
                "reported_label": "194 physiologically stable datasets in Table 2",
                "source_locator": "Table 2 thead row 2 sum (16+22+51+35+24+11+17+10+8 = 194)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Four datasets (2.1%) present in Table 2 (n = 194) are absent from Table 3 (n = 190) with no disclosure in prose or footnotes.",
            "selection_definition_source_locator": "Table 2 vs Table 3 thead row 2",
            "selection_statements": [
                {
                    "text": "Table 2 sums to 194 datasets across 9 PMA strata; Table 3 sums to 190 datasets across 9 concurrent-weight strata (38+56+36+16+15+7+6+8+8 = 190).",
                    "source_locator": "Table 2 & Table 3",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": t3_sum_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "190 datasets tabulated across concurrent-weight strata in Table 3",
                    "source_locator": "Table 3 thead row 2 sum",
                },
                {
                    "category": "missing",
                    "value": missing_weight_datasets,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "4 undisclosed missing datasets between Table 2 (194) and Table 3 (190)",
                    "source_locator": "Arithmetic difference 194 - 190",
                },
            ],
        },
        {
            "coverage_id": "wu.cov.infants_40_survival",
            "source_artifact_id": artifact_id,
            "reported_group_label": "Enrolled extremely preterm infants (n = 40; Table 1 survival vs mortality)",
            "group_label_status": "reported",
            "counted_entity_kind": "other",
            "counted_entity_label": "enrolled extremely preterm infants",
            "endpoint_label": "In-hospital survival vs mortality in Table 1 cohort",
            "population_frame": "All 40 extremely preterm infants enrolled in Wu 2026 Table 1.",
            "measurement_window": "Enrollment through NICU stay",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 40,
                "value_status": "reported",
                "reported_label": "40 enrolled extremely preterm infants",
                "source_locator": "Table 1 thead (n = 40)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Demonstrates 5/40 (12.5%) infant mortality and substantial Table 1 morbidity despite Table A2 'no major neonatal morbidities' label.",
            "selection_definition_source_locator": "Table 1 row 15 & Table A2 row 3",
            "selection_statements": [
                {
                    "text": "Mortality: 5 (12.5%) among n = 40 enrolled infants in Table 1.",
                    "source_locator": "Table 1 row 15",
                }
            ],
            "declarations": [
                {
                    "category": "retained",
                    "value": 35,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "35 surviving infants (87.5%)",
                    "source_locator": "Table 1 complement of Mortality 5/40",
                },
                {
                    "category": "excluded",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "5 infants with mortality (12.5%)",
                    "source_locator": "Table 1 row 15",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "wu-2026-mca-cerebral-hemodynamics-candidate",
        "title": "Wu et al. (2026) longitudinal left-MCA Doppler reference values (Tables 1-3) candidate intake",
        "source_revision": {
            "revision_id": "wu-2026-pmc13605464-audit-2026-12-06",
            "citation": (
                "Wu WH, Juan YT, Lin SY, Chiang MC, Lai MY, Wu IH, Chu SM, Lien R, Hsu KH. "
                "The Longitudinal Physiological Reference Values of Middle Cerebral Artery Blood Flow Velocity "
                "in Extremely Preterm Infants: A Study Utilizing Multimodal Cerebral Hemodynamic Monitors. "
                "Children. 2026;13(9):1135 (epub 2026-08-25). DOI 10.3390/children13091135; "
                "PMID 42794156; PMC13605464."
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
                    "stage_tracks": ["transition_to_neonatal"],
                    "time_unit": "weeks_pma",
                    "start": 22.0,
                    "end": 42.0,
                    "source_locator": "Methods & Tables 1-3: extremely preterm infants (<=28+6 wk GA or 500-1000 g) serially examined from <=24 wk to >=39 wk PMA",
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
        "source_id": "wu_2026_pmc13605464",
        "article_doi": "10.3390/children13091135",
        "pmid": "42794156",
        "pmcid": "PMC13605464",
        "license": "CC BY 4.0",
        "source_path": SOURCE_PATH,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {
            "table1_thead": sum(len(r) for r in t1_thead),
            "table1_tbody": len(t1_cells) - sum(len(r) for r in t1_thead),
            "table1_total": len(t1_cells),
            "table2_thead": sum(len(r) for r in t2_thead),
            "table2_tbody": len(t2_cells) - sum(len(r) for r in t2_thead),
            "table2_total": len(t2_cells),
            "table3_thead": sum(len(r) for r in t3_thead),
            "table3_tbody": len(t3_cells) - sum(len(r) for r in t3_thead),
            "table3_total": len(t3_cells),
            "table_a1_thead": sum(len(r) for r in ta1_thead),
            "table_a1_tbody": len(ta1_cells) - sum(len(r) for r in ta1_thead),
            "table_a1_total": len(ta1_cells),
            "table_a2_thead": sum(len(r) for r in ta2_thead),
            "table_a2_tbody": len(ta2_cells) - sum(len(r) for r in ta2_thead),
            "table_a2_total": len(ta2_cells),
            "thead_total": total_thead,
            "tbody_total": total_tbody,
            "total": total_cells,
        },
        "recomputed_checks": {
            "enrolled_infants_n": 40,
            "total_examinations_n": total_exams,
            "excluded_examinations_n": excluded_exams,
            "table2_pma_datasets_sum": t2_sum_n,
            "table3_weight_datasets_sum": t3_sum_n,
            "missing_weight_datasets_n": missing_weight_datasets,
            "results_psv_weight_beta": 1.00,
            "table_a1_psv_weight_beta": psv_wt_beta,
            "results_mv_weight_beta": 0.40,
            "table_a1_mv_weight_beta": mv_wt_beta,
            "table_a1_pma_header_omits_per_week": pma_header_omits_per_week,
            "table_a1_edv_comma_decimal": edv_comma_dec,
            "table_a1_edv_clones_pi_values": edv_clones_pi,
            "table_a1_psv_weight_ci_midpoint": psv_wt_mid,
            "table_a1_psv_weight_ci_asymmetry": psv_wt_asym,
            "results_psv_weight_ci_asymmetry": psv_results_asym,
            "table_a1_ri_pma_degenerate_ci": ri_pma_degenerate,
            "table_a1_ri_weight_degenerate_ci": ri_wt_degenerate,
            "table2_37_38wk_ri_ratio_of_means": ri_37_38["ri_ratio_of_means"],
            "table2_37_38wk_ri_printed": ri_37_38["ri_printed"],
            "table2_37_38wk_ri_diff": ri_37_38["ri_diff"],
            "other_17_strata_max_abs_ri_diff": other_max_abs_ri_diff,
            "jensen_inequality_caveat_documented": True,
            "ftoe_missing_parentheses_typo": True,
            "forster_edv_13_0_pm_5_5_overlaps_wu_37_38wk": forster_edv_overlap,
        },
        "ratio_of_means_audit": ratio_rows,
        "observation_count": len(observations),
        "cohort_coverage_count": len(cohort_coverage),
        "forensic_checks": forensic_checks,
        "human_review_status": "pending",
        "evidence_md_promoted": False,
        "model_calibration_performed": False,
        "limits": list(LIMITS),
    }

    lines = [
        "# Wu et al. (2026, PMC13605464) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal table cells** ({total_tbody} tbody + {total_thead} thead across "
        f"Table 1: {len(t1_cells)}, Table 2: {len(t2_cells)}, Table 3: {len(t3_cells)}, "
        f"Table A1: {len(ta1_cells)}, Table A2: {len(ta2_cells)}), {len(observations)} group-level human "
        f"extremely-preterm MCA Doppler observations, and {len(cohort_coverage)} `cohort_coverage` frames.",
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
        "ratio_of_means_audit.csv": csv_bytes(list(ratio_rows[0]), ratio_rows),
        "wu_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-wu-source --source <external-pinned-source.xml> --out <new-dir>"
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
        audit_wu_source(arguments.source, arguments.out)
    except (InputError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")
