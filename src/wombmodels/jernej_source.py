"""Offline forensic source-cell audit for Jernej et al. (2026, PMC12956549).

Extracts all 252 literal cells (12 thead + 240 tbody) across Table 1 (64 cells:
4 thead + 60 tbody), Table 2 (126 cells: 4 thead + 122 tbody), and Table 3
(62 cells: 4 thead + 58 tbody) from the locally pinned NCBI PMC JATS XML of the
single-center matched SGA vs AGA cohort born <= 600 g birth weight (Pediatric
Research 2026;99(2):567-572; DOI 10.1038/s41390-025-04202-x; PMID 40550891;
PMC12956549; CC BY 4.0).

Programmatically verifies 7 forensic catches:
1. Hard FGR follow-up impossibility (38 > 37): Results states 50% (37/74) of
   FGR infants survived to discharge, yet Long-term outcome states "Within FGR
   patients, 39% (15/38) had favourable outcome and 15% presented with severe
   impairment", conflating total SGA Bayley-III n = 38 with the FGR subset
   whose maximum survivors is 37 (plus non-integer 15% * 38 = 5.7).
2. Fourteen undisclosed percentage-denominator / rounding mismatches across
   Tables 1-2 (7 in Table 1, 7 in Table 2), including +6.0 pp AGA BPD
   inflation ("22 (31%)" vs 22/88 = 25.00%, implied denominator ~71.0) and
   +13.0 pp SGA foetal distress ("35 (47%)" vs 35/103 = 33.98%, ~74.5).
3. 1:1 sex-matching discordance and rounding error: Methods requires 1:1
   matching by GA, sex, and birth year, yet Table 2 prints 49 (48%) SGA males
   vs 53 (52%) AGA males (4 discordant pairs; 53/103 = 51.46% rounds to 51%).
4. Table 3 summary-statistic mislabeling & 15-point Bayley-III norm shift:
   Table 3 footnote declares "n (%), median (IQR); ... based on German norms",
   yet German Cognition/Language/Motor print mean +/- SD (78 +/- 15.8 vs
   91 +/- 20.5) while American norms print median (IQR) (93 (80-104) vs
   103 (93-110), +14 to +15 points higher in SGA).
5. Results prose table mis-citation & CP rounding: survival is cited as
   "(p < 0.001; Table 1)" instead of Table 2, and AGA cerebral palsy prints
   "6 AGA (10%)" when 6/67 = 8.96% (rounds to 9%).
6. Long-term survivor attrition & omitted supplement: 20/58 (34.5%) SGA and
   21/88 (23.9%) AGA survivors lack Bayley-III follow-up, and "Supplementary
   Table S1" is cited twice in Results while absent from the JATS XML.
7. Weight-vs-GA survival paradox (G4/G5): at matched GA (25+5 wk), SGA
   survival is 58/103 (56%) vs AGA 88/103 (85%), whereas inside 501-600 g
   (overlapping Naseh 2026's 536 +/- 92 g), AGA survival drops to 43% (6/14;
   median GA 23+4 wk) vs ~77% ("34% higher") in SGA (median GA 26+2 wk).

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
        "jernej-2026-sub600g-sga-outcomes-2026-12-06",
        "PMC12956549.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "a4a64721c4801333e32bbec2ad629995ccf5b1c58a896a67b27140783bdf633c"
SOURCE_BYTES = 99_608
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1038/s41390-025-04202-x"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC12956549&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

LIMITS = [
    "Single-center retrospective GA/sex/year-matched cohort study (Medical University of Vienna, May 2012-Dec 2022; 186 NICU admissions <=600 g -> 112 <10th pct -> 103 matched SGA vs 103 AGA controls); no individual infant rows are tabulated in the JATS XML.",
    "Hard FGR follow-up impossibility (38 > 37): Results states 37/74 (50%) of FGR infants survived to discharge, yet Long-term outcome prints '15/38' (39%) favourable and '15%' severe impairment (conflating total SGA Bayley-III n = 38 with the FGR subset whose maximum survivors is 37, and 15% * 38 = 5.7).",
    "Fourteen undisclosed percentage-denominator / rounding mismatches across Tables 1-2 (7 in Table 1, 7 in Table 2), including AGA BPD '22 (31%)' vs 22/88 = 25.00% (+6.0 pp inflation, implied denominator ~71.0) and SGA foetal distress '35 (47%)' vs 35/103 = 33.98% (implied ~74.5), plus 1:1 sex-matching discordance (49 vs 53 males; 53/103 = 51.46% rounded to 52%).",
    "Table 3 footnote declares median (IQR) and German norms only, yet German Bayley-III scores print mean +/- SD while American norms print median (IQR) (+14 to +15 points higher in SGA); Results mis-cites Table 1 for Table 2 survival, rounds 6/67 AGA CP (8.96%) to 10%, and cites Supplementary Table S1 (absent from JATS XML).",
    "Long-term survivor attrition (20/58 = 34.5% SGA and 21/88 = 23.9% AGA missing 2-3 yr Bayley-III follow-up) and 501-600 g weight-vs-GA survival paradox (AGA 6/14 = 43% at 23+4 wk vs SGA ~77% at 26+2 wk).",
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


def _parse_count_pct(literal: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"(\d+)\s*\(\s*(\d+)%\s*\)", literal.strip())
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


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
            f"Source XML does not match pinned PMC12956549 bytes/SHA-256 "
            f"(expected {SOURCE_BYTES} bytes, {SOURCE_SHA256})"
        )
    return raw


def _extract_table_sections(
    root: ET.Element,
    table_id: str,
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
                "section": "thead",
                "row_index": r_idx,
                "row_label": row_label,
                "column_index": c_idx,
                "column_header": col_hdr,
                "source_value_literal": literal,
                "source_locator": f"{table_id} (thead), row {r_idx} ({row_label}), cell {c_idx}",
            })
    for r_idx, row in enumerate(tbody_rows, start=1):
        row_label = row[0] if row else ""
        for c_idx, literal in enumerate(row, start=1):
            col_hdr = col_headers[c_idx - 1] if c_idx - 1 < len(col_headers) else f"col_{c_idx}"
            records.append({
                "table_id": table_id,
                "section": "tbody",
                "row_index": r_idx,
                "row_label": row_label,
                "column_index": c_idx,
                "column_header": col_hdr,
                "source_value_literal": literal,
                "source_locator": f"{table_id} (tbody), row {r_idx} ({row_label}), cell {c_idx}",
            })
    foot_el = table_wrap.find(".//table-wrap-foot")
    foot_text = _cell_text(foot_el) if foot_el is not None else ""
    return thead_rows, tbody_rows, records, foot_text


def audit_jernej_source(source_path: Path, output: Path) -> dict:
    """Audit the pinned Jernej et al. (2026, PMC12956549) JATS XML offline."""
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
        raise InputError("Expected CC BY 4.0 license statement missing from PMC12956549 XML")

    t1_thead, t1_rows, t1_cells, t1_foot = _extract_table_sections(root, "Tab1", 1, 4, 16, 60)
    t2_thead, t2_rows, t2_cells, t2_foot = _extract_table_sections(root, "Tab2", 1, 4, 33, 122)
    t3_thead, t3_rows, t3_cells, t3_foot = _extract_table_sections(root, "Tab3", 1, 4, 16, 58)
    all_cells = t1_cells + t2_cells + t3_cells
    total_cells = len(all_cells)
    total_thead = len(t1_thead[0]) + len(t2_thead[0]) + len(t3_thead[0])
    total_tbody = total_cells - total_thead
    full_text = _cell_text(root)

    # 1. Hard FGR follow-up impossibility (38 > 37)
    fgr_surv_phrase = "Overall, of the 74 SGA neonates (73%) who met the criteria for FGR 50% (37/74) survived until discharge (Supplementary Table S1)."
    fgr_fu_phrase = "Within FGR patients, 39% (15/38) had favourable outcome and 15% presented with severe impairment."
    if fgr_surv_phrase not in full_text or fgr_fu_phrase not in full_text:
        raise InputError("Expected FGR survival or follow-up prose missing from PMC12956549 XML")
    fgr_total_n = 74
    fgr_survivors_n = 37
    fgr_followup_fav_n = 15
    fgr_followup_denom_n = 38
    if not (fgr_followup_denom_n > fgr_survivors_n):
        raise InputError("Expected FGR follow-up impossibility 38 > 37 not observed")
    fgr_noninteger_severe_count = round(0.15 * fgr_followup_denom_n, 2)

    # 2. Fourteen percentage-denominator / rounding mismatches across Tables 1-2
    pct_mismatches: list[dict] = []
    for tbl_name, rows, default_sga, default_aga in (
        ("Tab1", t1_rows, 103, 103),
        ("Tab2", t2_rows, 103, 103),
    ):
        for r_idx, row in enumerate(rows):
            if len(row) < 3:
                continue
            for col_idx, arm, base_n in ((1, "SGA", default_sga), (2, "AGA", default_aga)):
                denom = base_n
                if tbl_name == "Tab2" and r_idx >= 17:
                    denom = 58 if arm == "SGA" else 88
                parsed = _parse_count_pct(row[col_idx])
                if parsed is None:
                    continue
                k, printed_pct = parsed
                exact_pct = k / denom * 100.0
                if printed_pct not in (round(exact_pct), int(exact_pct + 0.5)):
                    implied = round(k / (printed_pct / 100.0), 1) if printed_pct > 0 else None
                    pct_mismatches.append({
                        "table_id": tbl_name,
                        "row_index": r_idx + 1,
                        "row_label": row[0],
                        "arm": arm,
                        "count": k,
                        "header_denominator": denom,
                        "printed_pct": printed_pct,
                        "expected_pct": round(exact_pct, 2),
                        "pp_inflation": round(printed_pct - exact_pct, 2),
                        "implied_denominator": implied,
                        "source_value_literal": row[col_idx],
                    })
    if len(pct_mismatches) != 14:
        raise InputError(f"Expected 14 Table 1-2 percentage mismatches, found {len(pct_mismatches)}")
    aga_bpd_mismatch = next(
        (m for m in pct_mismatches if m["table_id"] == "Tab2" and m["row_label"] == "BPD" and m["arm"] == "AGA"),
        None,
    )
    if aga_bpd_mismatch is None or aga_bpd_mismatch["count"] != 22 or aga_bpd_mismatch["printed_pct"] != 31:
        raise InputError("Expected Tab2 AGA BPD 22 (31%) mismatch missing")

    # 3. 1:1 sex-matching discordance & AGA male rounding error
    sga_male_parsed = _parse_count_pct(t2_rows[0][1])
    aga_male_parsed = _parse_count_pct(t2_rows[0][2])
    if sga_male_parsed != (49, 48) or aga_male_parsed != (53, 52):
        raise InputError(f"Unexpected sex row values in Tab2: {t2_rows[0]!r}")
    sex_discordant_pairs = abs(aga_male_parsed[0] - sga_male_parsed[0])
    aga_male_exact_pct = round(53 / 103 * 100.0, 2)

    # 4. Table 3 summary-statistic mislabeling & 15-point Bayley-III norm shift
    if "Data are shown as n (%), median (IQR); Neurodevelopmental data is based on German norms." not in t3_foot:
        raise InputError(f"Expected Tab3 footnote missing: {t3_foot!r}")
    cog_ger_sga, _ = _parse_mean_sd(t3_rows[1][1])
    cog_ger_aga, _ = _parse_mean_sd(t3_rows[1][2])
    lang_ger_sga, _ = _parse_mean_sd(t3_rows[3][1])
    lang_ger_aga, _ = _parse_mean_sd(t3_rows[3][2])
    mot_ger_sga, _ = _parse_mean_sd(t3_rows[5][1])
    mot_ger_aga, _ = _parse_mean_sd(t3_rows[5][2])
    cog_us_sga, _, _ = _parse_median_iqr(t3_rows[7][1])
    cog_us_aga, _, _ = _parse_median_iqr(t3_rows[7][2])
    lang_us_sga, _, _ = _parse_median_iqr(t3_rows[8][1])
    lang_us_aga, _, _ = _parse_median_iqr(t3_rows[8][2])
    mot_us_sga, _, _ = _parse_median_iqr(t3_rows[9][1])
    mot_us_aga, _, _ = _parse_median_iqr(t3_rows[9][2])
    sga_cog_norm_shift = round(cog_us_sga - cog_ger_sga, 1)
    sga_lang_norm_shift = round(lang_us_sga - lang_ger_sga, 1)
    sga_mot_norm_shift = round(mot_us_sga - mot_ger_sga, 1)

    # 5. Results prose table mis-citation & CP rounding
    survival_miscite = "A total of 56% (58/103) of SGA neonates survived until discharge, compared to 85% (88/103) of AGA neonates (p < 0.001; Table 1)."
    cp_prose = "CP was present in seven patients, 1 SGA (3%) and 6 AGA (10%)."
    if survival_miscite not in full_text or cp_prose not in full_text:
        raise InputError("Expected survival table mis-citation or CP prose missing from PMC12956549 XML")
    aga_cp_exact_pct = round(6 / 67 * 100.0, 2)

    # 6. Long-term survivor attrition & omitted supplement
    sga_surv_parsed = _parse_count_pct(t2_rows[15][1])
    aga_surv_parsed = _parse_count_pct(t2_rows[15][2])
    if sga_surv_parsed != (58, 56) or aga_surv_parsed != (88, 85):
        raise InputError(f"Unexpected survival row in Tab2: {t2_rows[15]!r}")
    sga_fu_n = 38
    aga_fu_n = 67
    sga_missing_fu = 58 - sga_fu_n
    aga_missing_fu = 88 - aga_fu_n
    sga_attrition_pct = round(sga_missing_fu / 58 * 100.0, 1)
    aga_attrition_pct = round(aga_missing_fu / 88 * 100.0, 1)
    supp_cited_count = full_text.count("Supplementary Table S1")
    xml_table_count = len(root.findall(".//table-wrap"))
    if supp_cited_count < 2 or xml_table_count != 3:
        raise InputError(f"Unexpected supplement citation ({supp_cited_count}) or table count ({xml_table_count})")

    # 7. Weight-vs-GA survival paradox (G4/G5) & selection cascade
    aga_501_600_phrase = "In the AGA group, survival rate was 43% (6/14) for neonates with 501-600 g birthweight. In this subgroup, median GA was 26 + 2 weeks in SGA vs. 23 + 4 weeks in AGA neonates (p < 0.001, Supplementary Table S1)."
    sga_higher_phrase = "survival rate was 34% higher in SGA compared to AGA patients"
    cascade_phrase = "At our centre, 95% (=186 patients) of all live births ≤600 g birthweight were immediately admitted to the neonatal intensive care unit (NICU) during the study-period, including those who died after unsuccessful resuscitation efforts shortly after birth. Of them 60% (n = 112) had a birthweight <10th percentile. Only 5% received comfort care. Of those patients, seven were excluded based on mentioned exclusion criteria and two neonates could not be matched, resulting in the final study cohort of 103 SGA patients."
    for phrase in (aga_501_600_phrase, sga_higher_phrase, cascade_phrase):
        if phrase not in full_text:
            raise InputError(f"Expected Results/Discussion phrase missing from PMC12956549 XML: {phrase!r}")

    forensic_checks = [
        {
            "check_id": "fgr_followup_impossibility_38_gt_37",
            "status": "mathematical_impossibility_verified",
            "detail": (
                f"Results reports {fgr_survivors_n}/{fgr_total_n} (50%) FGR infants survived to discharge, "
                f"yet Long-term outcome states '15/{fgr_followup_denom_n}' (39%) favourable and '15%' severe "
                f"impairment (38 > 37 max FGR survivors, conflating total SGA Bayley-III n = 38 with FGR; "
                f"15% * 38 = {fgr_noninteger_severe_count})."
            ),
        },
        {
            "check_id": "undisclosed_denominator_mismatches_tables_1_to_2",
            "status": "14_mismatches_verified",
            "detail": (
                f"14 cells across Tables 1-2 (7 Tab1, 7 Tab2) disagree with their printed column n "
                f"(103 / 58 / 88), including Tab2 AGA BPD '{t2_rows[22][2]}' vs 22/88 = {aga_bpd_mismatch['expected_pct']}% "
                f"(+{aga_bpd_mismatch['pp_inflation']} pp inflation, implied denom ~{aga_bpd_mismatch['implied_denominator']}) "
                f"and Tab1 SGA foetal distress '{t1_rows[4][1]}' vs 35/103 = 33.98% (implied ~74.5)."
            ),
        },
        {
            "check_id": "sex_matching_discordance_and_rounding",
            "status": "matching_discordance_and_rounding_verified",
            "detail": (
                f"Methods requires 1:1 matching by GA, sex, and birth year, yet Tab2 prints "
                f"'{t2_rows[0][1]}' SGA vs '{t2_rows[0][2]}' AGA males ({sex_discordant_pairs} discordant pairs; "
                f"53/103 = {aga_male_exact_pct}% rounds to 51%, not 52%)."
            ),
        },
        {
            "check_id": "table3_stat_mislabeling_and_norm_shift",
            "status": "footnote_contradiction_and_15pt_shift_verified",
            "detail": (
                f"Tab3 footnote declares 'median (IQR)' and German norms only, yet German Bayley-III rows print "
                f"mean +/- SD (Cognition {cog_ger_sga} vs {cog_ger_aga}, Language {lang_ger_sga} vs {lang_ger_aga}, "
                f"Motor {mot_ger_sga} vs {mot_ger_aga}) while American norms print median (IQR) "
                f"(SGA norm shift +{sga_cog_norm_shift} Cognition, +{sga_lang_norm_shift} Language, +{sga_mot_norm_shift} Motor)."
            ),
        },
        {
            "check_id": "results_table_miscitation_and_cp_rounding",
            "status": "miscitation_and_rounding_error_verified",
            "detail": (
                f"Results cites survival '(p < 0.001; Table 1)' when Survival is in Table 2, and prints "
                f"'6 AGA (10%)' for cerebral palsy whereas 6/67 = {aga_cp_exact_pct}% (rounds to 9%)."
            ),
        },
        {
            "check_id": "bayley_survivor_attrition_and_missing_supplement",
            "status": "attrition_and_omitted_supplement_verified",
            "detail": (
                f"{sga_missing_fu}/58 ({sga_attrition_pct}%) SGA and {aga_missing_fu}/88 ({aga_attrition_pct}%) AGA "
                f"survivors lack 2-3 yr Bayley-III follow-up; 'Supplementary Table S1' is cited {supp_cited_count} times "
                f"in Results while only {xml_table_count} table-wraps (Tables 1-3) exist in the JATS XML."
            ),
        },
        {
            "check_id": "weight_vs_ga_survival_paradox_g4_g5",
            "status": "paradox_and_cascade_verified",
            "detail": (
                "At matched GA (25+5 wk), SGA survival is 58/103 (56%) vs AGA 88/103 (85%), whereas within "
                "501-600 g (overlapping Naseh 2026's 536 +/- 92 g), AGA survival drops to 6/14 (43%, median GA 23+4 wk) "
                "vs ~77% ('34% higher') in SGA (median GA 26+2 wk). Selection cascade 186 NICU -> 112 SGA -> 103 matched."
            ),
        },
    ]

    # Build observations.validate_dataset-compliant candidate dataset
    artifact_id = "jernej2026-pmc12956549-xml"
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
        endpoint: str,
        unit: str,
        lit: str,
        stat_kind: str | None,
        arm_n: int | None,
        n_scope: str,
        n_loc: str,
        grp_desc: str,
        interval_label: str,
        iv_start: float,
        iv_end: float,
        meas_time: float,
        meas_time_unit: str,
        stage_track: str,
        role: str,
        src_loc: str,
        p_val: str | None = None,
        extra_note: str | None = None,
    ) -> None:
        if stat_kind == "mean_sd":
            central, sd_v = _parse_mean_sd(lit)
            stat_block = {
                "kind": "mean_sd",
                "mean": central,
                "standard_deviation": sd_v,
                "reported_sample_size": arm_n,
                "sample_size_scope": n_scope,
                "sample_size_source_locator": n_loc,
                "source_literal": lit,
            }
        elif stat_kind == "median_iqr":
            central, q1, q3 = _parse_median_iqr(lit)
            stat_block = {
                "kind": "median_iqr",
                "lower_quartile": q1,
                "upper_quartile": q3,
                "reported_sample_size": arm_n,
                "sample_size_scope": n_scope,
                "sample_size_source_locator": n_loc,
                "source_literal": lit,
            }
        else:
            match = re.match(r"([0-9]+(?:\.[0-9]+)?)", lit.strip())
            if not match:
                raise InputError(f"Expected leading numeric value in literal: {lit!r}")
            central = float(match.group(1))
            stat_block = None

        fec = "developmental_outcome" if role == "morphology" else "direct_function_measurement"
        conds = [{"name": "cohort_group", "value": grp_desc, "unit": "", "source_locator": src_loc}]
        if p_val is not None and p_val.strip():
            conds.append({"name": "group_comparison_p_value", "value": p_val, "unit": "", "source_locator": src_loc})
        if stat_block is None:
            conds.append({"name": "source_summary_literal", "value": lit, "unit": unit, "source_locator": src_loc})
        if extra_note is not None:
            conds.append({"name": "summary_statistic_note", "value": extra_note, "unit": "", "source_locator": src_loc})

        obs_block: dict = {
            "value": central,
            "measurement_time": meas_time,
            "measurement_time_unit": meas_time_unit,
            "comparator_id": None,
            "replicate_role": "summary_only",
            "measurement_conditions": conds,
        }
        if stat_block is not None:
            obs_block["summary_statistic"] = stat_block

        observations.append({
            "schema_version": 1,
            "record_id": rec_id,
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": stage_track,
            "developmental_interval": {
                "label": interval_label,
                "start": iv_start,
                "end": iv_end,
                "time_unit": "gestational weeks",
                "stage_source_artifact_id": artifact_id,
            },
            "model_system": {
                "kind": "intact_organism",
                "label": f"Jernej 2026 Medical University of Vienna <=600 g SGA vs matched AGA cohort ({grp_desc})",
            },
            "assay": {
                "name": "Retrospective NICU electronic records & 2-3 yr Bayley-III assessment",
                "endpoint": endpoint,
                "unit": unit,
                "measurement_role": role,
                "functional_evidence_class": fec,
            },
            "independent_unit": {
                "kind": "fetus",
                "id": None,
                "parent_id": None,
                "hierarchy_note": f"Group-level summary for {grp_desc}; no individual infant IDs in JATS XML.",
            },
            "observation": obs_block,
            "source": dict(source_ref),
            "source_locator": src_loc,
            "limitations": list(LIMITS),
        })

    # Table 1 continuous antenatal rows (3 rows x 2 arms = 6 observations)
    t1_specs = [
        (0, "maternal_age", "Maternal age at birth", "years", 103, 103,
         "Full matched cohort (n = 103 per arm)", "Table 1 (Tab1) column headers"),
        (8, "pprom_days_before_birth", "pPROM latency (days before birth)", "days", 11, 54,
         "Infants with pPROM (SGA n = 11, AGA n = 54)", "Table 1 (Tab1), pPROM row"),
        (9, "ga_at_pprom", "Gestational age at pPROM", "gestational weeks", 11, 54,
         "Infants with pPROM (SGA n = 11, AGA n = 54)", "Table 1 (Tab1), pPROM row"),
    ]
    for r_idx, slug, ep_label, unit, n_sga, n_aga, scope_note, n_loc in t1_specs:
        row = t1_rows[r_idx]
        _add_obs(f"jernej2026.tab1.{slug}.sga", ep_label, unit, row[1], "median_iqr", n_sga,
                 f"SGA {scope_note}", n_loc, "SGA (<=600 g, <10th pct)",
                 "22+0 to 31+1 wk GA birth cohort", 22.0, 32.0, 25.7, "gestational weeks",
                 "transition_to_neonatal", "morphology",
                 f"Table 1 (Tab1), row {r_idx + 1} ({row[0]}), cell 2", row[3])
        _add_obs(f"jernej2026.tab1.{slug}.aga", ep_label, unit, row[2], "median_iqr", n_aga,
                 f"AGA {scope_note}", n_loc, "AGA (matched, 25th-75th pct)",
                 "22+0 to 31+1 wk GA birth cohort", 22.0, 32.0, 25.7, "gestational weeks",
                 "transition_to_neonatal", "morphology",
                 f"Table 1 (Tab1), row {r_idx + 1} ({row[0]}), cell 3", row[3])

    # Table 2 GA at birth (median (range) per footnote b -> no typed median_iqr; 2 observations)
    _add_obs("jernej2026.tab2.ga_at_birth.sga", "Gestational age at birth", "gestational weeks",
             t2_rows[1][1], None, 103, "SGA matched cohort (n = 103)", "Table 2 (Tab2) header",
             "SGA (<=600 g, <10th pct)", "22+0 to 31+1 wk GA birth cohort", 22.0, 32.0,
             25.7, "gestational weeks", "transition_to_neonatal", "morphology",
             f"Table 2 (Tab2), row 2 ({t2_rows[1][0]}), cell 2", t2_rows[1][3],
             extra_note="Table 2 footnote b declares median (range); omitted from typed median_iqr")
    _add_obs("jernej2026.tab2.ga_at_birth.aga", "Gestational age at birth", "gestational weeks",
             t2_rows[1][2], None, 103, "AGA matched cohort (n = 103)", "Table 2 (Tab2) header",
             "AGA (matched, 25th-75th pct)", "22+0 to 31+1 wk GA birth cohort", 22.0, 32.0,
             25.7, "gestational weeks", "transition_to_neonatal", "morphology",
             f"Table 2 (Tab2), row 2 ({t2_rows[1][0]}), cell 3", t2_rows[1][3],
             extra_note="Table 2 footnote b declares median (range); omitted from typed median_iqr")

    # Table 2 GA-stratified birthweight 22+ (no IQR; 2 observations) and 23+..29+ (14 observations)
    bw22_row = t2_rows[2]
    _add_obs("jernej2026.tab2.bw_ga22.sga", "Birthweight at GA 22+", "g", bw22_row[1], None, None,
             "GA 22+ subgroup (per-GA-week n omitted from Table 2)", "Table 2 (Tab2): per-GA-week n omitted",
             "SGA GA 22+ subgroup", "22+0 to 22+6 wk gestation", 22.0, 23.0, 22.5, "gestational weeks",
             "transition_to_neonatal", "morphology",
             f"Table 2 (Tab2), row 3 ({bw22_row[0]}), cell 2", bw22_row[3],
             extra_note="Printed as '430 (-)' without IQR/range")
    _add_obs("jernej2026.tab2.bw_ga22.aga", "Birthweight at GA 22+", "g", bw22_row[2], None, None,
             "GA 22+ subgroup (per-GA-week n omitted from Table 2)", "Table 2 (Tab2): per-GA-week n omitted",
             "AGA GA 22+ subgroup", "22+0 to 22+6 wk gestation", 22.0, 23.0, 22.5, "gestational weeks",
             "transition_to_neonatal", "morphology",
             f"Table 2 (Tab2), row 3 ({bw22_row[0]}), cell 3", bw22_row[3],
             extra_note="Printed as '510 (-)' without IQR/range")

    for offset, ga_wk in enumerate(range(23, 30), start=3):
        row = t2_rows[offset]
        iv_start = float(ga_wk)
        iv_end = float(ga_wk + 1)
        meas_t = ga_wk + 0.5
        _add_obs(f"jernej2026.tab2.bw_ga{ga_wk}.sga", f"Birthweight at GA {ga_wk}+", "g",
                 row[1], "median_iqr", None,
                 f"GA {ga_wk}+ subgroup (per-GA-week n omitted from Table 2)",
                 "Table 2 (Tab2): per-GA-week n omitted", f"SGA GA {ga_wk}+ subgroup",
                 f"{ga_wk}+0 to {ga_wk}+6 wk gestation", iv_start, iv_end, meas_t, "gestational weeks",
                 "transition_to_neonatal", "morphology",
                 f"Table 2 (Tab2), row {offset + 1} ({row[0]}), cell 2", "<0.001")
        _add_obs(f"jernej2026.tab2.bw_ga{ga_wk}.aga", f"Birthweight at GA {ga_wk}+", "g",
                 row[2], "median_iqr", None,
                 f"GA {ga_wk}+ subgroup (per-GA-week n omitted from Table 2)",
                 "Table 2 (Tab2): per-GA-week n omitted", f"AGA GA {ga_wk}+ subgroup",
                 f"{ga_wk}+0 to {ga_wk}+6 wk gestation", iv_start, iv_end, meas_t, "gestational weeks",
                 "transition_to_neonatal", "morphology",
                 f"Table 2 (Tab2), row {offset + 1} ({row[0]}), cell 3", "<0.001")

    # Table 2 birth percentiles & umbilical artery pH (4 rows x 2 arms = 8 observations)
    t2_birth_specs = [
        (10, "birthweight_percentile", "Birthweight percentile (Fenton 2013)", "percentile", "morphology"),
        (11, "birth_length_percentile", "Birth length percentile (Fenton 2013)", "percentile", "morphology"),
        (12, "birth_hc_percentile", "Birth head circumference percentile (Fenton 2013)", "percentile", "morphology"),
        (13, "umbilical_artery_ph", "Umbilical artery pH", "pH units", "function"),
    ]
    for r_idx, slug, ep_label, unit, role in t2_birth_specs:
        row = t2_rows[r_idx]
        _add_obs(f"jernej2026.tab2.{slug}.sga", ep_label, unit, row[1], "median_iqr", 103,
                 "SGA matched cohort (n = 103)", "Table 2 (Tab2) header", "SGA (<=600 g, <10th pct)",
                 "22+0 to 31+1 wk GA birth cohort", 22.0, 32.0, 25.7, "gestational weeks",
                 "transition_to_neonatal", role,
                 f"Table 2 (Tab2), row {r_idx + 1} ({row[0]}), cell 2", row[3])
        _add_obs(f"jernej2026.tab2.{slug}.aga", ep_label, unit, row[2], "median_iqr", 103,
                 "AGA matched cohort (n = 103)", "Table 2 (Tab2) header", "AGA (matched, 25th-75th pct)",
                 "22+0 to 31+1 wk GA birth cohort", 22.0, 32.0, 25.7, "gestational weeks",
                 "transition_to_neonatal", role,
                 f"Table 2 (Tab2), row {r_idx + 1} ({row[0]}), cell 3", row[3])

    # Table 2 Discharge in detail (8 rows x 2 arms = 16 observations)
    t2_discharge_specs = [
        (25, "discharge_dol", "Day of life at discharge", "days", "developmental_outcomes"),
        (26, "discharge_ga", "Gestational age at discharge", "gestational weeks", "developmental_outcomes"),
        (27, "discharge_weight", "Weight at discharge", "g", "developmental_outcomes"),
        (28, "discharge_length", "Length at discharge", "cm", "developmental_outcomes"),
        (29, "discharge_hc", "Head circumference at discharge", "cm", "developmental_outcomes"),
        (30, "discharge_weight_pct", "Weight percentile at discharge", "percentile", "developmental_outcomes"),
        (31, "discharge_length_pct", "Length percentile at discharge", "percentile", "developmental_outcomes"),
        (32, "discharge_hc_pct", "Head circumference percentile at discharge", "percentile", "developmental_outcomes"),
    ]
    for r_idx, slug, ep_label, unit, track in t2_discharge_specs:
        row = t2_rows[r_idx]
        _add_obs(f"jernej2026.tab2.{slug}.sga", ep_label, unit, row[1], "median_iqr", 58,
                 "SGA survivors to discharge (n = 58)", "Table 2 (Tab2) Morbidities in survivors header",
                 "SGA survivors (n = 58)", "22+0 wk birth through NICU discharge", 22.0, 44.0,
                 40.4, "gestational weeks", track, "morphology",
                 f"Table 2 (Tab2), row {r_idx + 1} ({row[0]}), cell 2", row[3])
        _add_obs(f"jernej2026.tab2.{slug}.aga", ep_label, unit, row[2], "median_iqr", 88,
                 "AGA survivors to discharge (n = 88)", "Table 2 (Tab2) Morbidities in survivors header",
                 "AGA survivors (n = 88)", "22+0 wk birth through NICU discharge", 22.0, 44.0,
                 38.1, "gestational weeks", track, "morphology",
                 f"Table 2 (Tab2), row {r_idx + 1} ({row[0]}), cell 3", row[3])

    # Table 3 Bayley-III neurodevelopmental outcomes (7 continuous rows x 2 arms = 14 observations)
    t3_specs = [
        (0, "bayley_age_months", "Age at Bayley-III testing", "months postnatal", "median_iqr"),
        (1, "bayley_cognition_german", "Bayley-III Cognition Composite Score (German norms)", "score", "mean_sd"),
        (3, "bayley_language_german", "Bayley-III Language Composite Score (German norms)", "score", "mean_sd"),
        (5, "bayley_motor_german", "Bayley-III Motor Composite Score (German norms)", "score", "mean_sd"),
        (7, "bayley_cognition_american", "Bayley-III Cognition Composite Score (American norms)", "score", "median_iqr"),
        (8, "bayley_language_american", "Bayley-III Language Composite Score (American norms)", "score", "median_iqr"),
        (9, "bayley_motor_american", "Bayley-III Motor Composite Score (American norms)", "score", "median_iqr"),
    ]
    for r_idx, slug, ep_label, unit, stat_kind in t3_specs:
        row = t3_rows[r_idx]
        _add_obs(f"jernej2026.tab3.{slug}.sga", ep_label, unit, row[1], stat_kind, 38,
                 "SGA survivors evaluated with Bayley-III at 2-3 yr (n = 38/58)", "Table 3 (Tab3) header",
                 "SGA Bayley-III follow-up (n = 38)", "22+0 to 31+1 wk birth cohort (2-3 yr follow-up)",
                 22.0, 32.0, 33.0, "months postnatal", "developmental_outcomes", "morphology",
                 f"Table 3 (Tab3), row {r_idx + 1} ({row[0]}), cell 2", row[3])
        _add_obs(f"jernej2026.tab3.{slug}.aga", ep_label, unit, row[2], stat_kind, 67,
                 "AGA survivors evaluated with Bayley-III at 2-3 yr (n = 67/88)", "Table 3 (Tab3) header",
                 "AGA Bayley-III follow-up (n = 67)", "22+0 to 31+1 wk birth cohort (2-3 yr follow-up)",
                 22.0, 32.0, 33.3, "months postnatal", "developmental_outcomes", "morphology",
                 f"Table 3 (Tab3), row {r_idx + 1} ({row[0]}), cell 3", row[3])

    cohort_coverage = [
        {
            "coverage_id": "jernej2026-sga-selection-cascade",
            "source_artifact_id": artifact_id,
            "population_frame": "Inborn neonates <=600 g birth weight admitted to Medical University of Vienna NICU (May 2012-Dec 2022; 186/ ~196 live births [95%]) with birthweight <10th percentile (60%, n = 112).",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "human neonates <=600 g birth weight and <10th Fenton percentile",
            "group_label_status": "reported",
            "reported_group_label": "112 SGA NICU admissions -> 103 matched SGA + 7 excluded + 2 unmatched",
            "endpoint_label": "Included in matched SGA study cohort (1:1 matched to AGA by GA, sex, birth year)",
            "measurement_window": "Birth at >=22+0 wk GA through NICU matching",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 112,
                "value_status": "reported",
                "reported_label": "NICU-admitted neonates <=600 g with birthweight <10th percentile (60% of 186 NICU admissions)",
                "source_locator": "Results (first paragraph)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Excluded for GA < 22+0, prepartum comfort care, or major congenital/chromosomal anomalies (n = 7), or inability to match 1:1 with AGA control (n = 2).",
            "selection_definition_source_locator": "Methods & Results (first paragraph)",
            "selection_statements": [
                {
                    "text": "At our centre, 95% (=186 patients) of all live births <=600 g birthweight were immediately admitted to the neonatal intensive care unit (NICU) during the study-period... Of them 60% (n = 112) had a birthweight <10th percentile. Only 5% received comfort care. Of those patients, seven were excluded based on mentioned exclusion criteria and two neonates could not be matched, resulting in the final study cohort of 103 SGA patients.",
                    "source_locator": "Results (first paragraph)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 103,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Final matched SGA study cohort (n = 103)",
                    "source_locator": "Results (first paragraph) & Table 1",
                },
                {
                    "category": "excluded",
                    "value": 7,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Excluded based on exclusion criteria (n = 7)",
                    "source_locator": "Results (first paragraph)",
                },
                {
                    "category": "not_assessed",
                    "value": 2,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Could not be matched 1:1 with AGA control (n = 2)",
                    "source_locator": "Results (first paragraph)",
                },
            ],
        },
        {
            "coverage_id": "jernej2026-sga-survival-to-discharge",
            "source_artifact_id": artifact_id,
            "population_frame": "Matched SGA study cohort (n = 103, birthweight <=600 g, <10th percentile).",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "SGA neonates <=600 g birth weight",
            "group_label_status": "reported",
            "reported_group_label": "SGA GROUP n = 103 -> 58 survived (56%) + 45 died before discharge",
            "endpoint_label": "Survival until NICU discharge",
            "measurement_window": "Birth through NICU discharge or death",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 103,
                "value_status": "reported",
                "reported_label": "Matched SGA cohort (n = 103)",
                "source_locator": "Table 2 (Tab2) header & Survival row",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Survival until discharge vs in-hospital mortality.",
            "selection_definition_source_locator": "Methods & Table 2",
            "selection_statements": [
                {
                    "text": "A total of 56% (58/103) of SGA neonates survived until discharge, compared to 85% (88/103) of AGA neonates (p < 0.001; Table 1).",
                    "source_locator": "Results (note: mis-cites Table 1 instead of Table 2)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 58,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "SGA survived until discharge (n = 58, 56%)",
                    "source_locator": "Table 2 (Tab2), Survival until discharge",
                },
                {
                    "category": "excluded",
                    "value": 45,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "SGA died prior to discharge (103 - 58 = 45)",
                    "source_locator": "Table 2 (Tab2), complement of Survival until discharge",
                },
            ],
        },
        {
            "coverage_id": "jernej2026-aga-survival-to-discharge",
            "source_artifact_id": artifact_id,
            "population_frame": "GA/sex/year-matched AGA control cohort (n = 103, 25th-75th birthweight percentile).",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "GA-matched AGA control neonates",
            "group_label_status": "reported",
            "reported_group_label": "AGA GROUP n = 103 -> 88 survived (85%) + 15 died before discharge",
            "endpoint_label": "Survival until NICU discharge",
            "measurement_window": "Birth through NICU discharge or death",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 103,
                "value_status": "reported",
                "reported_label": "Matched AGA cohort (n = 103)",
                "source_locator": "Table 2 (Tab2) header & Survival row",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Survival until discharge vs in-hospital mortality.",
            "selection_definition_source_locator": "Methods & Table 2",
            "selection_statements": [
                {
                    "text": "A total of 56% (58/103) of SGA neonates survived until discharge, compared to 85% (88/103) of AGA neonates (p < 0.001; Table 1).",
                    "source_locator": "Results (note: mis-cites Table 1 instead of Table 2)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 88,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "AGA survived until discharge (n = 88, 85%)",
                    "source_locator": "Table 2 (Tab2), Survival until discharge",
                },
                {
                    "category": "excluded",
                    "value": 15,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "AGA died prior to discharge (103 - 88 = 15)",
                    "source_locator": "Table 2 (Tab2), complement of Survival until discharge",
                },
            ],
        },
        {
            "coverage_id": "jernej2026-sga-bayley-followup",
            "source_artifact_id": artifact_id,
            "population_frame": "SGA neonates surviving to NICU discharge (n = 58).",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "SGA NICU survivors eligible for 2-3 yr Bayley-III assessment",
            "group_label_status": "reported",
            "reported_group_label": "58 SGA survivors -> 38 evaluated (66%) + 20 missing follow-up (34.5%)",
            "endpoint_label": "2-3 yr Bayley-III neurodevelopmental follow-up",
            "measurement_window": "NICU discharge to 2-3 yr Bayley-III testing",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 58,
                "value_status": "reported",
                "reported_label": "SGA survivors until discharge (n = 58)",
                "source_locator": "Table 2 (Tab2) Morbidities in survivors header",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Survivors assessed with Bayley-III at 2-3 yr vs missing follow-up.",
            "selection_definition_source_locator": "Results & Table 3 (Tab3)",
            "selection_statements": [
                {
                    "text": "Neurodevelopmental outcome was available in 66% of SGA and 76% of AGA survivors, as shown in Table 3.",
                    "source_locator": "Results (Long-term outcome)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 38,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "SGA Bayley-III evaluated (n = 38; 38/58 = 65.5%)",
                    "source_locator": "Table 3 (Tab3) header",
                },
                {
                    "category": "missing",
                    "value": 20,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "SGA survivors missing Bayley-III follow-up (58 - 38 = 20; 34.5%)",
                    "source_locator": "Table 2 (n = 58) minus Table 3 (n = 38)",
                },
            ],
        },
        {
            "coverage_id": "jernej2026-aga-bayley-followup",
            "source_artifact_id": artifact_id,
            "population_frame": "AGA control neonates surviving to NICU discharge (n = 88).",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "AGA NICU survivors eligible for 2-3 yr Bayley-III assessment",
            "group_label_status": "reported",
            "reported_group_label": "88 AGA survivors -> 67 evaluated (76%) + 21 missing follow-up (23.9%)",
            "endpoint_label": "2-3 yr Bayley-III neurodevelopmental follow-up",
            "measurement_window": "NICU discharge to 2-3 yr Bayley-III testing",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 88,
                "value_status": "reported",
                "reported_label": "AGA survivors until discharge (n = 88)",
                "source_locator": "Table 2 (Tab2) Morbidities in survivors header",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Survivors assessed with Bayley-III at 2-3 yr vs missing follow-up.",
            "selection_definition_source_locator": "Results & Table 3 (Tab3)",
            "selection_statements": [
                {
                    "text": "Neurodevelopmental outcome was available in 66% of SGA and 76% of AGA survivors, as shown in Table 3.",
                    "source_locator": "Results (Long-term outcome)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 67,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "AGA Bayley-III evaluated (n = 67; 67/88 = 76.1%)",
                    "source_locator": "Table 3 (Tab3) header",
                },
                {
                    "category": "missing",
                    "value": 21,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "AGA survivors missing Bayley-III follow-up (88 - 67 = 21; 23.9%)",
                    "source_locator": "Table 2 (n = 88) minus Table 3 (n = 67)",
                },
            ],
        },
        {
            "coverage_id": "jernej2026-fgr-survival-frame",
            "source_artifact_id": artifact_id,
            "population_frame": "SGA neonates meeting antenatal FGR criteria (n = 74 out of 103 SGA).",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "SGA neonates meeting Aplin et al. FGR criteria",
            "group_label_status": "reported",
            "reported_group_label": "74 FGR SGA neonates -> 37 survived (50%) + 37 died (follow-up prose impossibly cites 15/38)",
            "endpoint_label": "Survival until NICU discharge in FGR subset",
            "measurement_window": "Birth through NICU discharge",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 74,
                "value_status": "reported",
                "reported_label": "SGA neonates with FGR (n = 74; Table 1 prints '74 (73%)')",
                "source_locator": "Table 1 (Tab1) FGR row & Results",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "FGR survival to discharge (37/74 = 50%), creating a hard upper bound of 37 for any FGR follow-up denominator (contradicting Results '15/38').",
            "selection_definition_source_locator": "Results",
            "selection_statements": [
                {
                    "text": "Overall, of the 74 SGA neonates (73%) who met the criteria for FGR 50% (37/74) survived until discharge (Supplementary Table S1).",
                    "source_locator": "Results",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 37,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "FGR infants surviving to discharge (37/74 = 50%)",
                    "source_locator": "Results",
                    "note": "Long-term outcome prose impossibly prints '15/38' (38 > 37 max FGR survivors).",
                },
                {
                    "category": "excluded",
                    "value": 37,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "FGR infants who died prior to discharge (74 - 37 = 37)",
                    "source_locator": "Results complement of 37/74",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "jernej-2026-sub600g-sga-outcomes-candidate",
        "title": "Jernej et al. (2026) <=600 g SGA vs matched AGA human outcomes Tables 1-3 candidate intake",
        "source_revision": {
            "revision_id": "jernej-2026-pmc12956549-audit-2026-12-06",
            "citation": (
                "Jernej R, Fuiko R, Binder J, Kiss H, Klebermass-Schrehof K, Grill A, Berger A, Goeral K. "
                "Impact of being small for gestational age in neonates born below 600 g birth weight. "
                "Pediatric Research. 2026;99(2):567-572. DOI 10.1038/s41390-025-04202-x; "
                "PMID 40550891; PMC12956549."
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
                    "stage_tracks": ["transition_to_neonatal", "developmental_outcomes"],
                    "time_unit": "gestational weeks",
                    "start": 22.0,
                    "end": 44.0,
                    "source_locator": "Methods & Table 2: >=22+0 wk birth (22.6-31.1 wk) through NICU discharge (up to 43.7 wk GA) and 2-3 yr follow-up",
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
        "source_id": "jernej_2026_pmc12956549",
        "article_doi": "10.1038/s41390-025-04202-x",
        "pmid": "40550891",
        "pmcid": "PMC12956549",
        "license": "CC BY 4.0",
        "source_path": SOURCE_PATH,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {
            "table1_thead": len(t1_thead[0]),
            "table1_tbody": len(t1_cells) - len(t1_thead[0]),
            "table1_total": len(t1_cells),
            "table2_thead": len(t2_thead[0]),
            "table2_tbody": len(t2_cells) - len(t2_thead[0]),
            "table2_total": len(t2_cells),
            "table3_thead": len(t3_thead[0]),
            "table3_tbody": len(t3_cells) - len(t3_thead[0]),
            "table3_total": len(t3_cells),
            "thead_total": total_thead,
            "tbody_total": total_tbody,
            "total": total_cells,
        },
        "recomputed_checks": {
            "fgr_total_n": fgr_total_n,
            "fgr_survivors_n": fgr_survivors_n,
            "fgr_followup_fav_n": fgr_followup_fav_n,
            "fgr_followup_printed_denom_n": fgr_followup_denom_n,
            "fgr_followup_impossibility_38_gt_37": fgr_followup_denom_n > fgr_survivors_n,
            "fgr_noninteger_severe_15pct_of_38": fgr_noninteger_severe_count,
            "undisclosed_denominator_mismatch_count": len(pct_mismatches),
            "aga_bpd_printed_pct": aga_bpd_mismatch["printed_pct"],
            "aga_bpd_expected_pct": aga_bpd_mismatch["expected_pct"],
            "aga_bpd_implied_denominator": aga_bpd_mismatch["implied_denominator"],
            "sex_discordant_pairs": sex_discordant_pairs,
            "aga_male_exact_pct": aga_male_exact_pct,
            "bayley_sga_norm_shift_cognition": sga_cog_norm_shift,
            "bayley_sga_norm_shift_language": sga_lang_norm_shift,
            "bayley_sga_norm_shift_motor": sga_mot_norm_shift,
            "aga_cp_exact_pct": aga_cp_exact_pct,
            "sga_bayley_missing_n": sga_missing_fu,
            "sga_bayley_attrition_pct": sga_attrition_pct,
            "aga_bayley_missing_n": aga_missing_fu,
            "aga_bayley_attrition_pct": aga_attrition_pct,
            "supplementary_table_s1_citations": supp_cited_count,
            "xml_table_wrap_count": xml_table_count,
        },
        "undisclosed_denominator_mismatches": pct_mismatches,
        "observation_count": len(observations),
        "cohort_coverage_count": len(cohort_coverage),
        "forensic_checks": forensic_checks,
        "human_review_status": "pending",
        "evidence_md_promoted": False,
        "model_calibration_performed": False,
        "limits": list(LIMITS),
    }

    lines = [
        "# Jernej et al. (2026, PMC12956549) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal table cells** ({total_tbody} tbody + {total_thead} thead across "
        f"Table 1: {len(t1_cells)}, Table 2: {len(t2_cells)}, Table 3: {len(t3_cells)}), "
        f"{len(observations)} group-level human <=600 g SGA/AGA observations, and {len(cohort_coverage)} "
        f"`cohort_coverage` frames tracing the `186 -> 112 -> 103 -> 58/88 -> 38/67` and `74 -> 37` cascades.",
        "",
        "## Programmatic forensic checks (7 catches)",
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
        "tables_1_to_3_cells.csv": csv_bytes(list(all_cells[0]), all_cells),
        "jernej_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-jernej-source --source <external-pinned-source.xml> --out <new-dir>"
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
        audit_jernej_source(arguments.source, arguments.out)
    except (InputError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")
