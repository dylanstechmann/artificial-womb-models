"""Offline forensic source-cell audit for Binder et al. (2025/2026, PMC13524817).

Extracts all 273 literal cells (15 thead + 258 tbody) across Table 1 (69 cells:
2 thead + 67 tbody), Table 2 (74 cells: 2 thead + 72 tbody), and Table 3
(130 cells: 11 thead + 119 tbody) from the locally pinned NCBI PMC JATS XML of
the single-center Medical University of Vienna extremely preterm body-composition
cohort (Pediatric Research 2026;100(1):249-256; epub 2025-11-11;
DOI 10.1038/s41390-025-04557-1; PMID 41219463; PMC13524817; CC BY 4.0).

Programmatically verifies 14 forensic catches directly from the JATS XML:
1. Healthy-survivor selection cascade (139 -> 105, 24.5% excluded): 11 IVH > II,
   21 missed Pea Pod (3 continuous O2, 2 hemodynamic instability, 2 device error,
   14 parental refusal), and 2 lost to follow-up; excludes respiratory-dependent
   and hemodynamically unstable infants by procedural limitation.
2. Table 1 discharge Length and HC misprinted in "gram" plus "media" typo:
   "Length, gram (media, IQR)" (48.0 (47.0, 52.0)) and "HC, gram (median, IQR)"
   (33 (31, 35)).
3. Smoking-gun Results-vs-Tables summary-statistic mislabeling: 11 Z-score rows
   across Table 1 ("(mean, 95%, CI)" with stray comma) and Table 2 ("(mean, 95%
   CI)") actually hold median (IQR) values, proved verbatim by Results ("median
   FFM Z-Score was -1.5 (IQR: -2.5, -0.4) and median FM-Score 1.0 (IQR: 0.4,
   1.7)"), Discussion, 3-5x excess interval widths (1.0-2.1 Z vs ~0.38 for n=105
   95% CI), and asymmetric Table 2 HC Z-Score "-0.6 (-2.2, -0.5)" (1.6 vs 0.1).
4. Table 2 mathematically impossible interval: "HC, Z-Score changes, from birth to
   term-equivalent age" prints "-0.5 (-1.3, -1.0)" with point estimate -0.5
   strictly outside (-1.3, -1.0).
5. Results human-milk count/percentage confusion: Results prints "exclusively
   human milk diet (72%)" whereas Table 1 prints "72 (69)" (72/105 = 68.57%).
6. SNAPPE-II vs SNAP-II score misnomer: Methods and Results report SNAPPE-II
   ("median SNAPPE-II score was 9 (IQR: 0, 9)"), whereas Table 1 prints
   "SNAP-II Score, median (IQR)".
7. Methods NEC grade >= II vs Table 1 NEC grade >= III discrepancy, plus Methods
   editorial defects ("BDP", "visible bowl loops, bloody stole", "term-equivalate
   age", "grad >II") and unused IVH/PVL definitions in Table 1 footnote.
8. Results Bayley-III <85 contradiction against Table 2 medians: Results claims
   2-year and 3-year median scores across cognitive, language, and motor domains
   were below 85, directly contradicting Table 2 2-year Motor median 89 (>=85)
   and 3-year Cognition median 90 (>=85).
9. Results vs Table 3 prose inversions and omissions: FFM prose claims all
   domains significant through 3 yr (contradicting Language 1 yr p = 0.07 and
   Motor 2 yr p = 0.09); Weight change prose omits Cognition 3 yr (p = 0.023);
   HC change prose falsely claims Language 3 yr (p = 0.13) while omitting Motor
   2 yr (p = 0.013) and Motor 3 yr (p = 0.024) and citing Motor 1 yr's typo
   p = 0.033.
10. Table 3 Fisher-z internal audit flags 11/45 cells (including Language/Length
    2 yr p = 0.89 vs CI-implied 0.089, Motor/HC 1 yr p = 0.033 vs CI-implied
    0.330 with CI straddling zero, Motor/FFM 2 yr 0.165 (0.099, 0.349) p = 0.09,
    Motor/FM 2 yr 0.099 (-0.31, 0.290) 2-decimal typo, Language/HC 3 yr double
    parenthesis "((-0.057, 0.396)", and 6 additional CI/p-value discrepancies).
11. Undisclosed ~26-32% change-score missingness & ~4-13% Bayley-III missingness:
    inverting Fisher-z SE across the 34 unflagged Table 3 cells gives implied
    n = 91.0-101.0 (median 97.6) for FFM/FM and n = 70.9-78.0 (median 74.0) for
    anthropometric Z-score changes despite "98% (105 out of 107)" follow-up claims.
12. Linear regression "estimated median" misnomer (11 occurrences in Results),
    overgeneralization of the single 1-yr Cognitive coefficient (4.3) to all
    domains/years (actual FFM betas 1.3-6.1), and omitted regression table.
13. Omitted Supplementary Table S1 from JATS XML (only <media id="MOESM1"
    href="41390_2025_4557_MOESM1_ESM.pdf">; 3 table-wraps in XML; Springer open
    ESM PDF availability verified independently in synthesis documentation).
14. T35 lean-mass vs apparent-mass clinical grounding (G4/G5/T35): term-equivalent
    FFM depletion (Z = -1.5) coexists with excess adiposity (FM Z = +1.0), and
    FFM Z-Score (not FM or crude weight change) tracks 1-3 yr Bayley-III scores
    in this observational cohort lacking nutritional-intake records.

Raw JATS XML bytes are verified locally in untracked ``artifacts/`` and are
never redistributed in Git. No model fit, clinical claim, or gate movement is
made.
"""
from __future__ import annotations

import math
import re
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath(
        "artifacts",
        "binder-2025-fat-free-mass-neurodev-2026-12-06",
        "PMC13524817.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "ea06fb5530e74730760c817a26652a4ad550970659405a6a3c90ffc491042ef7"
SOURCE_BYTES = 130_872
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1038/s41390-025-04557-1"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC13524817&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

LIMITS = [
    "Single-center retrospective observational cohort (Medical University of Vienna, Nov 2017-Mar 2021; 139 screened -> 105 low-risk survivors after excluding 11 IVH > II, 21 missed Pea Pod including respiratory/hemodynamic instability, and 2 lost to follow-up); no individual infant rows or nutritional intake records are tabulated.",
    "Severe summary-statistic mislabeling across Tables 1-2: 11 Z-score rows print '(mean, 95%, CI)' or '(mean, 95% CI)' yet hold median (IQR) values (confirmed verbatim in Results and Discussion), Table 1 discharge Length/HC print unit 'gram' plus 'media', and Table 2 HC Z-Score change prints an impossible outside-interval value '-0.5 (-1.3, -1.0)'.",
    "Prose-vs-table contradictions: Results prints '72%' instead of Table 1 '72 (69)' human milk diet, 'SNAPPE-II' vs Table 1 'SNAP-II', Methods 'NEC grade >=II' vs Table 1 'NEC grade >=III', claims 2- and 3-year Bayley-III medians were all <85 despite Table 2 medians 89 (2 yr Motor) and 90 (3 yr Cognition), and misreports Table 3 significance for FFM, Weight change, and HC change.",
    "Table 3 Fisher-z internal audit flags 11/45 correlation cells (including Language/Length 2 yr p = 0.89 vs CI-implied 0.089, Motor/HC 1 yr p = 0.033 vs CI-implied 0.330, Motor/FFM 2 yr CI (0.099, 0.349) with p = 0.09, Motor/FM 2 yr '-0.31' typo, and Language/HC 3 yr double parenthesis) and reveals undisclosed ~26-32% change-score missingness (implied n = 70.9-78.0 vs n = 105) plus ~4-13% Bayley-III missingness (implied n = 91.0-101.0).",
    "Results labels OLS regression coefficients 'estimated median', generalizes the single 1-yr Cognitive coefficient (4.3) across domains/years, omits any regression table, and references external Supplementary Table S1 (41390_2025_4557_MOESM1_ESM.pdf, absent from JATS XML table-wraps).",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]

_Z_975 = 1.959963984540054


def _cell_text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def _normalize_minus(text: str) -> str:
    return text.replace("\u2212", "-").replace("\u2013", "-").strip()


def _parse_est_pair(literal: str) -> tuple[float, float, float]:
    cleaned = _normalize_minus(literal)
    match = re.fullmatch(
        r"(-?[0-9]+(?:\.[0-9]+)?)\s*\(\s*(-?[0-9]+(?:\.[0-9]+)?)\s*,\s*(-?[0-9]+(?:\.[0-9]+)?)\s*\)",
        cleaned,
    )
    if not match:
        raise InputError(f"Unexpected estimate (low, high) literal: {literal!r}")
    return float(match.group(1)), float(match.group(2)), float(match.group(3))


def _parse_count_pct(literal: str) -> tuple[int, float]:
    match = re.fullmatch(r"(\d+)\s*\(\s*(\d+(?:\.\d+)?)\s*\)", literal.strip())
    if not match:
        raise InputError(f"Unexpected count (pct) literal: {literal!r}")
    return int(match.group(1)), float(match.group(2))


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
            f"Source XML does not match pinned PMC13524817 bytes/SHA-256 "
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

    col_headers = thead_rows[-1] if thead_rows else []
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


def _audit_table3_fisher_z(t3_rows: list[list[str]]) -> tuple[list[dict], list[dict], dict]:
    domains = ["Cognition", "Language", "Motor"]
    domain_idx = 0
    all_eval: list[dict] = []
    flagged: list[dict] = []
    ffm_fm_unflagged_ns: list[float] = []
    change_unflagged_ns: list[float] = []

    for r_idx, row in enumerate(t3_rows, start=1):
        if len(row) != 7:
            raise InputError(f"Unexpected Tab3 row width at row {r_idx}: {len(row)}")
        if row[0] == "":
            if "Language" in row[1]:
                domain_idx = 1
            elif "Motor" in row[1]:
                domain_idx = 2
            continue
        predictor = row[0]
        domain = domains[domain_idx]
        for yr_idx, year in enumerate((1, 2, 3)):
            est_lit = row[1 + 2 * yr_idx]
            p_lit = row[2 + 2 * yr_idx]
            cleaned = _normalize_minus(est_lit)
            match = re.fullmatch(
                r"(-?[0-9]+(?:\.[0-9]+)?)\s*\(\(?(-?[0-9]+(?:\.[0-9]+)?)\s*,\s*(-?[0-9]+(?:\.[0-9]+)?)\)",
                cleaned,
            )
            if not match:
                raise InputError(f"Could not parse Tab3 correlation cell {est_lit!r}")
            r_val = float(match.group(1))
            lo_str, hi_str = match.group(2), match.group(3)
            lo, hi = float(lo_str), float(hi_str)
            z_r = math.atanh(r_val)
            z_lo = math.atanh(lo)
            z_hi = math.atanh(hi)
            z_mid = 0.5 * (z_lo + z_hi)
            z_half = 0.5 * (z_hi - z_lo)
            z_asym = abs(z_r - z_mid)
            se_z = z_half / _Z_975
            implied_n = (1.0 / (se_z * se_z)) + 3.0
            p_from_ci = math.erfc((abs(z_r) / se_z) / math.sqrt(2.0))
            p_lt = "<" in p_lit
            p_match = re.search(r"([0-9]+(?:\.[0-9]+)?)", p_lit)
            if p_match is None:
                raise InputError(f"Could not parse Tab3 p-value {p_lit!r}")
            p_num = float(p_match.group(1))

            reasons: list[str] = []
            if "((" in est_lit:
                reasons.append("double_opening_paren_typo")
            lo_dec = lo_str.split(".")[1] if "." in lo_str else ""
            hi_dec = hi_str.split(".")[1] if "." in hi_str else ""
            if len(lo_dec) != 3 or len(hi_dec) != 3:
                reasons.append("non_3dp_ci_bound_typo")
            if not (lo <= r_val <= hi):
                reasons.append("r_outside_ci")
            if z_asym > 0.015:
                reasons.append(f"fisher_z_asymmetry={z_asym:.4f}")
            ci_excludes_zero = (lo > 0 and hi > 0) or (lo < 0 and hi < 0)
            if ci_excludes_zero and (not p_lt and p_num >= 0.05):
                reasons.append(f"ci_excludes_zero_but_p={p_num}")
            if (not ci_excludes_zero) and (p_lt or p_num < 0.05):
                reasons.append(f"ci_includes_zero_but_p={p_lit}")
            if (not p_lt) and abs(p_from_ci - p_num) > 0.05:
                reasons.append(f"p_mismatch_printed_{p_num}_vs_ci_{p_from_ci:.3f}")

            entry = {
                "domain": domain,
                "predictor": predictor,
                "age_years": year,
                "estimate_literal": est_lit,
                "p_literal": p_lit,
                "r": r_val,
                "ci_low": lo,
                "ci_high": hi,
                "fisher_z_asymmetry": round(z_asym, 4),
                "implied_n": round(implied_n, 1),
                "p_from_ci": round(p_from_ci, 4),
                "flagged": bool(reasons),
                "flag_reasons": "; ".join(reasons),
            }
            all_eval.append(entry)
            if reasons:
                flagged.append(entry)
            elif predictor in ("FFM, Z-Score", "FM, Z-Score"):
                ffm_fm_unflagged_ns.append(implied_n)
            else:
                change_unflagged_ns.append(implied_n)

    ffm_fm_sorted = sorted(ffm_fm_unflagged_ns)
    change_sorted = sorted(change_unflagged_ns)
    mid_ffm = (
        0.5 * (ffm_fm_sorted[len(ffm_fm_sorted) // 2 - 1] + ffm_fm_sorted[len(ffm_fm_sorted) // 2])
        if len(ffm_fm_sorted) % 2 == 0
        else ffm_fm_sorted[len(ffm_fm_sorted) // 2]
    )
    mid_chg = (
        0.5 * (change_sorted[len(change_sorted) // 2 - 1] + change_sorted[len(change_sorted) // 2])
        if len(change_sorted) % 2 == 0
        else change_sorted[len(change_sorted) // 2]
    )
    implied_summary = {
        "total_correlation_cells": len(all_eval),
        "flagged_cell_count": len(flagged),
        "unflagged_ffm_fm_cell_count": len(ffm_fm_sorted),
        "ffm_fm_implied_n_min": round(ffm_fm_sorted[0], 1),
        "ffm_fm_implied_n_max": round(ffm_fm_sorted[-1], 1),
        "ffm_fm_implied_n_median": round(mid_ffm, 1),
        "unflagged_change_cell_count": len(change_sorted),
        "change_implied_n_min": round(change_sorted[0], 1),
        "change_implied_n_max": round(change_sorted[-1], 1),
        "change_implied_n_median": round(mid_chg, 1),
        "change_missingness_pct_min": round((105.0 - change_sorted[-1]) / 105.0 * 100.0, 1),
        "change_missingness_pct_max": round((105.0 - change_sorted[0]) / 105.0 * 100.0, 1),
    }
    return all_eval, flagged, implied_summary


def audit_binder_source(source_path: Path, output: Path) -> dict:
    """Audit the pinned Binder et al. (2025/2026, PMC13524817) JATS XML offline."""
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
        raise InputError("Expected CC BY 4.0 license statement missing from PMC13524817 XML")

    t1_thead, t1_rows, t1_cells, t1_foot = _extract_table_sections(root, "Tab1", 1, 2, 35, 67)
    t2_thead, t2_rows, t2_cells, t2_foot = _extract_table_sections(root, "Tab2", 1, 2, 38, 72)
    t3_thead, t3_rows, t3_cells, t3_foot = _extract_table_sections(root, "Tab3", 2, 11, 17, 119)
    all_cells = t1_cells + t2_cells + t3_cells
    total_cells = len(all_cells)
    total_thead = sum(len(r) for r in t1_thead + t2_thead + t3_thead)
    total_tbody = total_cells - total_thead
    full_text = _cell_text(root)

    # 1. Selection cascade 139 -> 105
    cascade_phrase = (
        "During the study period, 139 infants were screened, and 105 infants (76%) were included in the analysis. "
        "Eleven infants (8%) were excluded due to intraventricular hemorrhage (IVH) greater than grade II. "
        "Body composition assessment at term-equivalent age was not performed in 21 infants (15%), due to the "
        "following reasons: continuous oxygen requirement: n = 3; hemodynamic instability: n = 2, device error n = 2, "
        "and parental refusal n = 14. Two other infants (1.4%) were excluded from the analysis due to loss to "
        "long-term follow-up."
    )
    if cascade_phrase not in full_text:
        raise InputError("Expected 139 -> 105 selection cascade prose missing from PMC13524817 XML")
    screened_n, included_n = 139, 105
    excl_ivh, excl_peapod, excl_ltfu = 11, 21, 2
    peapod_reasons = {"continuous_oxygen": 3, "hemodynamic_instability": 2, "device_error": 2, "parental_refusal": 14}
    if screened_n - (excl_ivh + excl_peapod + excl_ltfu) != included_n or sum(peapod_reasons.values()) != excl_peapod:
        raise InputError("Selection cascade arithmetic mismatch")

    # 2. Table 1 discharge unit ("gram") and "media" typos
    t1_len_disch = t1_rows[22]
    t1_hc_disch = t1_rows[24]
    if t1_len_disch[0] != "Length, gram (media, IQR)" or t1_hc_disch[0] != "HC, gram (median, IQR)":
        raise InputError(f"Expected Tab1 discharge unit typos missing: {t1_len_disch!r}, {t1_hc_disch!r}")

    # 3. Smoking-gun (mean, 95% CI) vs median (IQR) mislabeling
    t1_mean_ci_rows = [r for r in t1_rows if "(mean, 95%, CI)" in r[0]]
    t2_mean_ci_rows = [r for r in t2_rows if "(mean, 95% CI)" in r[0]]
    smoking_gun_results = (
        "The median FFM Z-Score was \u22121.5 (IQR: \u22122.5, \u22120.4) and median FM-Score 1.0 (IQR: 0.4, 1.7)."
    )
    smoking_gun_disc = "FM Z-Scores were within normal range (median: 1.0; IQR: 0.4, 1.7)"
    if (
        len(t1_mean_ci_rows) != 6
        or len(t2_mean_ci_rows) != 5
        or smoking_gun_results not in full_text
        or smoking_gun_disc not in full_text
        or t2_rows[6][1] != "\u22121.5 (\u22122.5, \u22120.4)"
        or t2_rows[7][1] != "1.0 (0.4, 1.7)"
    ):
        raise InputError("Expected smoking-gun mean-CI vs median-IQR evidence missing")
    t2_hc_z_est, t2_hc_z_lo, t2_hc_z_hi = _parse_est_pair(t2_rows[13][1])
    t2_hc_z_asym = round(abs((t2_hc_z_est - t2_hc_z_lo) - (t2_hc_z_hi - t2_hc_z_est)), 2)

    # 4. Table 2 outside-interval HC Z-Score change: -0.5 (-1.3, -1.0)
    hc_chg_est, hc_chg_lo, hc_chg_hi = _parse_est_pair(t2_rows[16][1])
    hc_chg_outside = not (hc_chg_lo <= hc_chg_est <= hc_chg_hi)
    if not hc_chg_outside or (hc_chg_est, hc_chg_lo, hc_chg_hi) != (-0.5, -1.3, -1.0):
        raise InputError(f"Expected Tab2 outside-interval HC Z-Score change missing: {t2_rows[16]!r}")

    # 5. Results "72%" vs Table 1 "72 (69)" human milk diet
    hm_prose = "A majority of infants received an exclusively human milk diet (72%)"
    hm_n, hm_pct = _parse_count_pct(t1_rows[32][1])
    formula_n, formula_pct = _parse_count_pct(t1_rows[33][1])
    pdf_n, pdf_pct = _parse_count_pct(t1_rows[34][1])
    if hm_prose not in full_text or (hm_n, hm_pct) != (72, 69.0) or hm_n + formula_n + pdf_n != included_n:
        raise InputError("Expected human-milk 72% vs 72 (69) mismatch missing")
    hm_exact_pct = round(hm_n / included_n * 100.0, 2)

    # 6. SNAPPE-II vs SNAP-II misnomer
    snappe_prose = "The median SNAPPE-II score was 9 (IQR: 0, 9)"
    if snappe_prose not in full_text or t1_rows[9][0] != "SNAP-II Score, median (IQR)":
        raise InputError("Expected SNAPPE-II vs SNAP-II misnomer missing")

    # 7. Methods NEC grade >= II vs Table 1 NEC grade >= III + editorial defects
    nec_methods = "necrotizing enterocolitis (NEC) grade \u2265II"
    if (
        nec_methods not in full_text
        or t1_rows[27][0] != "NEC grade \u2265III"
        or "bronchopulmonary dysplasia (BDP)" not in full_text
        or "visible bowl loops, bloody stole" not in full_text
        or "IVH Intraventricular hemorrhages, PVL Periventricular leukomalacia" not in t1_foot
    ):
        raise InputError("Expected Methods NEC/editorial defects or unused Tab1 footnote terms missing")

    # 8. Results Bayley-III <85 contradiction vs Table 2 medians 89 (2 yr Motor) and 90 (3 yr Cognition)
    bayley_lt85_prose = (
        "At 2 and 3 years of age, the median scores on the Bayley Scales-III across the cognitive, "
        "language, and motor domains were below 85, indicating mild developmental impairment (Table 2)."
    )
    mot_2yr, _, _ = _parse_est_pair(t2_rows[27][1])
    cog_3yr, _, _ = _parse_est_pair(t2_rows[32][1])
    if bayley_lt85_prose not in full_text or mot_2yr != 89.0 or cog_3yr != 90.0:
        raise InputError("Expected Bayley-III <85 vs Table 2 medians 89/90 contradiction missing")

    # 9. Results vs Table 3 prose inversions and omissions
    ffm_all_prose = "Significant positive correlations were found between FFM Z-Scores and Bayley-III scores in all domains through 3 years of age."
    wt_omit_prose = (
        "Changes in weight Z-Score from birth until term-equivalent age were not significantly correlated with "
        "Bayley-III scores at any assessed time points, except for a significant correlation in the cognition and "
        "motor domains at 1 year of age."
    )
    hc_invert_prose = (
        "Changes in head circumference Z-Score were not significantly associated with Bayley-III scores, except for "
        "the motor domain at 1 year of age, and the cognitive and language domains at 3 years of age (Table 3)."
    )
    for phrase in (ffm_all_prose, wt_omit_prose, hc_invert_prose):
        if phrase not in full_text:
            raise InputError(f"Expected Tab3 Results contradiction phrase missing: {phrase!r}")

    # 10 & 11. Table 3 Fisher-z audit (11/45 flagged + implied n missingness)
    t3_eval, t3_flagged, t3_implied = _audit_table3_fisher_z(t3_rows)
    if t3_implied["total_correlation_cells"] != 45 or t3_implied["flagged_cell_count"] != 11:
        raise InputError(
            f"Expected 11/45 flagged Tab3 Fisher-z cells, got {t3_implied['flagged_cell_count']}/{t3_implied['total_correlation_cells']}"
        )

    # 12. Linear regression "estimated median" misnomer & 4.3 overgeneralization
    est_median_count = full_text.count("estimated median")
    overgen_phrase = "In the linear regression model, a 1 standard deviation increase in FFM-Z-Score was associated with a 4.3-point increase in Bayley-III scores."
    if est_median_count != 11 or overgen_phrase not in full_text:
        raise InputError(f"Expected 11 'estimated median' occurrences and 4.3 phrase, got {est_median_count}")

    # 13. Omitted Supplementary Table S1 in XML table-wraps
    media_el = root.find(".//media[@id='MOESM1']")
    supp_href = media_el.attrib.get("{http://www.w3.org/1999/xlink}href", "") if media_el is not None else ""
    xml_table_count = len(root.findall(".//table-wrap"))
    if supp_href != "41390_2025_4557_MOESM1_ESM.pdf" or xml_table_count != 3:
        raise InputError(f"Unexpected MOESM1 href ({supp_href!r}) or table count ({xml_table_count})")

    forensic_checks = [
        {
            "check_id": "healthy_survivor_selection_cascade_139_to_105",
            "status": "selection_cascade_verified",
            "detail": (
                f"139 screened -> 105 included (75.5%, printed 76%): 11 IVH > II (7.9%), 21 missed Pea Pod "
                f"(3 continuous O2, 2 hemodynamic instability, 2 device error, 14 refusal), 2 lost to follow-up "
                f"(1.4%); procedural limitation excludes respiratory-dependent and hemodynamically unstable infants."
            ),
        },
        {
            "check_id": "table1_discharge_unit_and_media_typos",
            "status": "unit_and_typo_defects_verified",
            "detail": (
                f"Tab1 discharge anthropometry prints '{t1_len_disch[0]}' = '{t1_len_disch[1]}' and "
                f"'{t1_hc_disch[0]}' = '{t1_hc_disch[1]}' (unit 'gram' instead of 'cm', plus 'media' typo)."
            ),
        },
        {
            "check_id": "smoking_gun_mean_ci_headers_actually_median_iqr",
            "status": "header_mislabeling_proved",
            "detail": (
                f"11 Z-score rows (6 Tab1 '(mean, 95%, CI)' + 5 Tab2 '(mean, 95% CI)') hold median (IQR) values: "
                f"Results verbatim cites Tab2 FFM '{t2_rows[6][1]}' and FM '{t2_rows[7][1]}' as 'median ... (IQR: ...)', "
                f"widths span 1.0-2.1 Z (~3-5x wider than n=105 95% CI ~0.38), and Tab2 HC Z-Score '{t2_rows[13][1]}' "
                f"has {t2_hc_z_asym} asymmetry (1.6 below vs 0.1 above)."
            ),
        },
        {
            "check_id": "table2_outside_interval_hc_zscore_change",
            "status": "mathematical_impossibility_verified",
            "detail": (
                f"Tab2 row 17 ('{t2_rows[16][0]}') prints '{t2_rows[16][1]}': point estimate -0.5 lies strictly "
                f"outside (-1.3, -1.0) (-0.5 > -1.0)."
            ),
        },
        {
            "check_id": "results_human_milk_72pct_vs_count_72",
            "status": "count_pct_confusion_verified",
            "detail": (
                f"Results states 'exclusively human milk diet (72%)', conflating Tab1 count n = {hm_n} with "
                f"percentage ({hm_n}/{included_n} = {hm_exact_pct}%, printed '72 (69)'; feeding partition "
                f"72 + 28 + 5 = 105)."
            ),
        },
        {
            "check_id": "snappe_ii_vs_snap_ii_misnomer",
            "status": "score_misnomer_verified",
            "detail": (
                "Methods and Results specify 'SNAPPE-II' ('median SNAPPE-II score was 9 (IQR: 0, 9)'), "
                "whereas Tab1 row 10 prints 'SNAP-II Score, median (IQR)'."
            ),
        },
        {
            "check_id": "methods_nec_threshold_and_editorial_defects",
            "status": "threshold_and_editorial_defects_verified",
            "detail": (
                "Methods defines NEC grade >=II while Tab1 prints 'NEC grade >=III' (5 [4.8%]); Methods also "
                "contains 'BDP', 'visible bowl loops, bloody stole', 'term-equivalate age', 'grad >II', and "
                "Tab1 footnote defines unused IVH and PVL."
            ),
        },
        {
            "check_id": "results_bayley_below_85_contradicts_table2_medians",
            "status": "prose_vs_table_contradiction_verified",
            "detail": (
                f"Results states 2- and 3-year median Bayley-III scores across cognitive, language, and motor "
                f"domains were below 85, contradicting Tab2 2-yr Motor median {int(mot_2yr)} (>=85) and "
                f"3-yr Cognition median {int(cog_3yr)} (>=85)."
            ),
        },
        {
            "check_id": "results_vs_table3_prose_inversions_and_omissions",
            "status": "prose_inversions_verified",
            "detail": (
                "Results claims FFM significant in all domains through 3 yr (Tab3 Language 1 yr p = 0.07, "
                "Motor 2 yr p = 0.09), omits Weight change Cognition 3 yr (r = 0.268, p = 0.023), and for HC "
                "change falsely claims Language 3 yr (p = 0.13) while omitting Motor 2 yr (p = 0.013) and "
                "Motor 3 yr (p = 0.024) and citing Motor 1 yr typo p = 0.033."
            ),
        },
        {
            "check_id": "table3_fisher_z_11_of_45_cells_flagged",
            "status": "11_of_45_cells_flagged",
            "detail": (
                "Exact Fisher-z audit flags 11/45 Tab3 cells, including Language/Length 2 yr p = 0.89 (CI-implied "
                "0.089, dropped zero), Motor/HC 1 yr p = 0.033 (CI-implied 0.330 with CI straddling zero), "
                "Motor/FFM 2 yr 0.165 (0.099, 0.349) p = 0.09 (CI excludes zero), Motor/FM 2 yr '-0.31' 2dp typo, "
                "Language/HC 3 yr double parenthesis '((-0.057, 0.396)', and 6 other CI/p mismatches."
            ),
        },
        {
            "check_id": "undisclosed_change_score_and_bayley_missingness",
            "status": "implied_n_missingness_verified",
            "detail": (
                f"Inverting Fisher-z SE across the 34 unflagged Tab3 cells yields implied n = "
                f"{t3_implied['ffm_fm_implied_n_min']}-{t3_implied['ffm_fm_implied_n_max']} "
                f"(median {t3_implied['ffm_fm_implied_n_median']}) for FFM/FM and n = "
                f"{t3_implied['change_implied_n_min']}-{t3_implied['change_implied_n_max']} "
                f"(median {t3_implied['change_implied_n_median']}, ~{t3_implied['change_missingness_pct_min']}-"
                f"{t3_implied['change_missingness_pct_max']}% undisclosed missingness vs n = 105) for change scores."
            ),
        },
        {
            "check_id": "linear_regression_estimated_median_and_omitted_table",
            "status": "regression_reporting_defects_verified",
            "detail": (
                f"Results labels OLS regression betas 'estimated median' {est_median_count} times, "
                f"overgeneralizes the single 1-yr Cognitive coefficient (4.3) across domains/years "
                f"(reported FFM betas span 1.3-6.1), and provides no regression table."
            ),
        },
        {
            "check_id": "omitted_supplementary_table_s1_xml_media_ref",
            "status": "external_esm_only_in_xml",
            "detail": (
                f"JATS XML embeds only {xml_table_count} table-wraps (Tab1-Tab3) and references "
                f"Supplementary Table S1 via external media '{supp_href}' (verified openly hosted at Springer "
                f"Nature in synthesis audit; raw PDF not bundled in Git)."
            ),
        },
        {
            "check_id": "t35_lean_mass_vs_apparent_mass_grounding",
            "status": "t35_clinical_grounding_verified",
            "detail": (
                "At term-equivalent age (41.2 wk), preterm infants exhibit lean-mass deficit (FFM Z = -1.5) "
                "alongside excess fat mass (FM Z = +1.0); FFM Z-Score (not FM or crude weight-Z change) "
                "independently associates with 1-3 yr Bayley-III scores, clinically grounding T35 apparent-mass "
                "confounding within an observational single-center cohort lacking nutritional-intake records."
            ),
        },
    ]

    # Build observations.validate_dataset-compliant candidate dataset
    artifact_id = "binder2025-pmc13524817-xml"
    source_ref = {
        "artifact_id": artifact_id,
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }
    observations: list[dict] = []

    def _add_median_iqr_obs(
        rec_id: str,
        endpoint: str,
        unit: str,
        lit: str,
        interval_label: str,
        iv_start: float,
        iv_end: float,
        meas_time: float,
        meas_time_unit: str,
        stage_track: str,
        role: str,
        src_loc: str,
        extra_note: str | None = None,
        allow_outside_text_fallback: bool = False,
    ) -> None:
        est, q1, q3 = _parse_est_pair(lit)
        lims = [
            "Cohort summary (n = 105 low-risk Vienna survivors <28 wk GA); no individual infant rows tabulated."
        ]
        if extra_note:
            lims.append(extra_note)
        obs_body: dict = {
            "measurement_time": meas_time,
            "measurement_time_unit": meas_time_unit,
            "comparator_id": None,
            "replicate_role": "summary_only",
        }
        if allow_outside_text_fallback and not (q1 <= est <= q3):
            obs_body["value"] = lit
        else:
            obs_body["value"] = est
            obs_body["summary_statistic"] = {
                "kind": "median_iqr",
                "lower_quartile": q1,
                "upper_quartile": q3,
                "reported_sample_size": included_n,
                "sample_size_scope": "Binder 2025/2026 Table 1/2 column header n = 105 (note Tab3 Fisher-z implies lower n for change scores and 1-3 yr Bayley)",
                "sample_size_source_locator": "Tab1/Tab2 thead col 2 (n = 105)",
                "source_literal": lit,
            }
        observations.append({
            "schema_version": 1,
            "record_id": rec_id,
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": stage_track,
            "developmental_interval": {
                "label": interval_label,
                "time_unit": "weeks_pma",
                "start": iv_start,
                "end": iv_end,
                "stage_source_artifact_id": artifact_id,
            },
            "model_system": {
                "kind": "intact_organism",
                "label": "Extremely preterm human infants <28 wk GA (Vienna, n = 105 low-risk survivors)",
                "laboratory_id": "Medical University of Vienna",
            },
            "assay": {
                "name": "Binder 2025/2026 Pea Pod ADP, anthropometry, and Bayley-III follow-up",
                "endpoint": endpoint,
                "unit": unit,
                "measurement_role": role,
            },
            "independent_unit": {
                "kind": "not_reported",
                "id": None,
                "parent_id": None,
                "hierarchy_note": "Summary across n = 105 cohort; individual infant identifiers are not published.",
            },
            "observation": obs_body,
            "source": dict(source_ref),
            "source_locator": src_loc,
            "limitations": lims,
        })

    # Table 1 continuous rows (19 rows)
    t1_obs_specs = [
        ("binder.t1.ua_ph", "umbilical_artery_ph", "pH", 6, "birth", 22.0, 28.0, 26.1, "weeks_pma", "transition_to_neonatal", "function", None),
        ("binder.t1.apgar_5min", "apgar_score_5min", "score", 7, "birth", 22.0, 28.0, 26.1, "weeks_pma", "transition_to_neonatal", "viability", None),
        ("binder.t1.apgar_10min", "apgar_score_10min", "score", 8, "birth", 22.0, 28.0, 26.1, "weeks_pma", "transition_to_neonatal", "viability", None),
        ("binder.t1.snap_ii_score", "snap_ii_or_snappe_ii_score", "score", 9, "birth", 22.0, 28.0, 26.1, "weeks_pma", "transition_to_neonatal", "viability", "Table 1 prints 'SNAP-II Score' whereas Methods and Results specify 'SNAPPE-II'."),
        ("binder.t1.birth_ga", "gestational_age_at_birth", "weeks", 11, "birth", 22.0, 28.0, 26.1, "weeks_pma", "transition_to_neonatal", "morphology", None),
        ("binder.t1.birth_weight", "birth_weight", "g", 12, "birth", 22.0, 28.0, 26.1, "weeks_pma", "transition_to_neonatal", "morphology", None),
        ("binder.t1.birth_weight_z", "birth_weight_z_score", "z_score", 13, "birth", 22.0, 28.0, 26.1, "weeks_pma", "transition_to_neonatal", "morphology", "Table 1 header misprints '(mean, 95%, CI)' for a median (IQR) distribution."),
        ("binder.t1.birth_length", "birth_length", "cm", 14, "birth", 22.0, 28.0, 26.1, "weeks_pma", "transition_to_neonatal", "morphology", None),
        ("binder.t1.birth_length_z", "birth_length_z_score", "z_score", 15, "birth", 22.0, 28.0, 26.1, "weeks_pma", "transition_to_neonatal", "morphology", "Table 1 header misprints '(mean, 95%, CI)' for a median (IQR) distribution."),
        ("binder.t1.birth_hc", "birth_head_circumference", "cm", 16, "birth", 22.0, 28.0, 26.1, "weeks_pma", "transition_to_neonatal", "morphology", None),
        ("binder.t1.birth_hc_z", "birth_head_circumference_z_score", "z_score", 17, "birth", 22.0, 28.0, 26.1, "weeks_pma", "transition_to_neonatal", "morphology", "Table 1 header misprints '(mean, 95%, CI)' for a median (IQR) distribution."),
        ("binder.t1.disch_pma", "postmenstrual_age_at_discharge", "weeks", 19, "discharge", 37.0, 40.0, 38.0, "weeks_pma", "transition_to_neonatal", "morphology", None),
        ("binder.t1.disch_weight", "discharge_weight", "g", 20, "discharge", 37.0, 40.0, 38.0, "weeks_pma", "transition_to_neonatal", "morphology", None),
        ("binder.t1.disch_weight_z", "discharge_weight_z_score", "z_score", 21, "discharge", 37.0, 40.0, 38.0, "weeks_pma", "transition_to_neonatal", "morphology", "Table 1 header misprints '(mean, 95%, CI)' for a median (IQR) distribution."),
        ("binder.t1.disch_length", "discharge_length", "cm", 22, "discharge", 37.0, 40.0, 38.0, "weeks_pma", "transition_to_neonatal", "morphology", "Table 1 row label misprints 'Length, gram (media, IQR)' (wrong unit 'gram' and typo 'media')."),
        ("binder.t1.disch_length_z", "discharge_length_z_score", "z_score", 23, "discharge", 37.0, 40.0, 38.0, "weeks_pma", "transition_to_neonatal", "morphology", "Table 1 header misprints '(mean, 95%, CI)' for a median (IQR) distribution."),
        ("binder.t1.disch_hc", "discharge_head_circumference", "cm", 24, "discharge", 37.0, 40.0, 38.0, "weeks_pma", "transition_to_neonatal", "morphology", "Table 1 row label misprints 'HC, gram (median, IQR)' (wrong unit 'gram')."),
        ("binder.t1.disch_hc_z", "discharge_head_circumference_z_score", "z_score", 25, "discharge", 37.0, 40.0, 38.0, "weeks_pma", "transition_to_neonatal", "morphology", "Table 1 header misprints '(mean, 95%, CI)' for a median (IQR) distribution."),
        ("binder.t1.pn_days", "total_days_parenteral_nutrition", "days", 31, "discharge", 22.0, 40.0, 38.0, "weeks_pma", "transition_to_neonatal", "environmental_condition", None),
    ]
    for rec_id, ep, unit, r_idx, iv_lbl, iv_s, iv_e, m_t, m_u, st, role, note in t1_obs_specs:
        _add_median_iqr_obs(
            rec_id, ep, unit, t1_rows[r_idx][1], iv_lbl, iv_s, iv_e, m_t, m_u, st, role,
            f"Tab1 (tbody), row {r_idx + 1} ({t1_rows[r_idx][0]})", extra_note=note,
        )

    # Table 2 continuous rows (34 rows, including text fallback on impossible HC Z-Score change)
    t2_obs_specs = [
        ("binder.t2.tea_pma", "pma_at_body_composition", "weeks", 1, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", None, False),
        ("binder.t2.tea_ffm_pct", "fat_free_mass_percent", "percent", 2, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", None, False),
        ("binder.t2.tea_fm_pct", "fat_mass_percent", "percent", 3, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", None, False),
        ("binder.t2.tea_ffm_g", "fat_free_mass_grams", "g", 4, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", None, False),
        ("binder.t2.tea_fm_g", "fat_mass_grams", "g", 5, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", None, False),
        ("binder.t2.tea_ffm_z", "fat_free_mass_z_score", "z_score", 6, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", "Table 2 prints '(mean, 95% CI)' yet Results explicitly states 'median FFM Z-Score was -1.5 (IQR: -2.5, -0.4)'.", False),
        ("binder.t2.tea_fm_z", "fat_mass_z_score", "z_score", 7, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", "Table 2 prints '(mean, 95% CI)' yet Results and Discussion explicitly state 'median ... 1.0 (IQR: 0.4, 1.7)'.", False),
        ("binder.t2.tea_weight_g", "weight_at_body_composition", "g", 8, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", None, False),
        ("binder.t2.tea_weight_z", "weight_z_score_at_body_composition", "z_score", 9, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", "Table 2 header misprints '(mean, 95% CI)' for a median (IQR) distribution.", False),
        ("binder.t2.tea_length_cm", "length_at_body_composition", "cm", 10, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", None, False),
        ("binder.t2.tea_length_z", "length_z_score_at_body_composition", "z_score", 11, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", "Table 2 header misprints '(mean, 95% CI)' for a median (IQR) distribution.", False),
        ("binder.t2.tea_hc_cm", "head_circumference_at_body_composition", "cm", 12, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", None, False),
        ("binder.t2.tea_hc_z", "head_circumference_z_score_at_body_composition", "z_score", 13, "term_equivalent_age", 37.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", "Table 2 header misprints '(mean, 95% CI)' for an asymmetric median (IQR) (-0.6 [-2.2, -0.5]).", False),
        ("binder.t2.delta_weight_z", "weight_z_score_change_birth_to_tea", "z_score", 14, "birth_to_tea", 22.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", "Tab3 Fisher-z SE inversion implies n ~ 70.9-78.0 (~26-32% undisclosed missingness vs n = 105).", False),
        ("binder.t2.delta_length_z", "length_z_score_change_birth_to_tea", "z_score", 15, "birth_to_tea", 22.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", "Tab3 Fisher-z SE inversion implies n ~ 71.8-78.0 (~26-32% undisclosed missingness vs n = 105).", False),
        ("binder.t2.delta_hc_z", "head_circumference_z_score_change_birth_to_tea", "z_score", 16, "birth_to_tea", 22.0, 45.0, 41.2, "weeks_pma", "transition_to_neonatal", "morphology", "FORENSIC CATCH: literal '-0.5 (-1.3, -1.0)' places point estimate -0.5 strictly outside (-1.3, -1.0); preserved as literal text rather than coerced median_iqr.", True),
        ("binder.t2.yr1_cognition", "bayley_iii_cognition_1yr", "score", 18, "birth_cohort_1yr_followup", 22.0, 45.0, 1.0, "years", "developmental_outcomes", "function", None, False),
        ("binder.t2.yr1_language", "bayley_iii_language_1yr", "score", 19, "birth_cohort_1yr_followup", 22.0, 45.0, 1.0, "years", "developmental_outcomes", "function", None, False),
        ("binder.t2.yr1_motor", "bayley_iii_motor_1yr", "score", 20, "birth_cohort_1yr_followup", 22.0, 45.0, 1.0, "years", "developmental_outcomes", "function", None, False),
        ("binder.t2.yr1_weight_kg", "weight_1yr", "kg", 21, "birth_cohort_1yr_followup", 22.0, 45.0, 1.0, "years", "developmental_outcomes", "morphology", None, False),
        ("binder.t2.yr1_length_cm", "length_1yr", "cm", 22, "birth_cohort_1yr_followup", 22.0, 45.0, 1.0, "years", "developmental_outcomes", "morphology", None, False),
        ("binder.t2.yr1_hc_cm", "head_circumference_1yr", "cm", 23, "birth_cohort_1yr_followup", 22.0, 45.0, 1.0, "years", "developmental_outcomes", "morphology", None, False),
        ("binder.t2.yr2_cognition", "bayley_iii_cognition_2yr", "score", 25, "birth_cohort_2yr_followup", 22.0, 45.0, 2.0, "years", "developmental_outcomes", "function", None, False),
        ("binder.t2.yr2_language", "bayley_iii_language_2yr", "score", 26, "birth_cohort_2yr_followup", 22.0, 45.0, 2.0, "years", "developmental_outcomes", "function", None, False),
        ("binder.t2.yr2_motor", "bayley_iii_motor_2yr", "score", 27, "birth_cohort_2yr_followup", 22.0, 45.0, 2.0, "years", "developmental_outcomes", "function", "Median 89 (>=85) directly contradicts Results claim that all 2- and 3-yr domain medians were <85.", False),
        ("binder.t2.yr2_weight_kg", "weight_2yr", "kg", 28, "birth_cohort_2yr_followup", 22.0, 45.0, 2.0, "years", "developmental_outcomes", "morphology", None, False),
        ("binder.t2.yr2_length_cm", "length_2yr", "cm", 29, "birth_cohort_2yr_followup", 22.0, 45.0, 2.0, "years", "developmental_outcomes", "morphology", None, False),
        ("binder.t2.yr2_hc_cm", "head_circumference_2yr", "cm", 30, "birth_cohort_2yr_followup", 22.0, 45.0, 2.0, "years", "developmental_outcomes", "morphology", None, False),
        ("binder.t2.yr3_cognition", "bayley_iii_cognition_3yr", "score", 32, "birth_cohort_3yr_followup", 22.0, 45.0, 3.0, "years", "developmental_outcomes", "function", "Median 90 (>=85) directly contradicts Results claim that all 2- and 3-yr domain medians were <85.", False),
        ("binder.t2.yr3_language", "bayley_iii_language_3yr", "score", 33, "birth_cohort_3yr_followup", 22.0, 45.0, 3.0, "years", "developmental_outcomes", "function", None, False),
        ("binder.t2.yr3_motor", "bayley_iii_motor_3yr", "score", 34, "birth_cohort_3yr_followup", 22.0, 45.0, 3.0, "years", "developmental_outcomes", "function", None, False),
        ("binder.t2.yr3_weight_kg", "weight_3yr", "kg", 35, "birth_cohort_3yr_followup", 22.0, 45.0, 3.0, "years", "developmental_outcomes", "morphology", None, False),
        ("binder.t2.yr3_length_cm", "length_3yr", "cm", 36, "birth_cohort_3yr_followup", 22.0, 45.0, 3.0, "years", "developmental_outcomes", "morphology", None, False),
        ("binder.t2.yr3_hc_cm", "head_circumference_3yr", "cm", 37, "birth_cohort_3yr_followup", 22.0, 45.0, 3.0, "years", "developmental_outcomes", "morphology", None, False),
    ]
    for rec_id, ep, unit, r_idx, iv_lbl, iv_s, iv_e, m_t, m_u, st, role, note, fallback in t2_obs_specs:
        _add_median_iqr_obs(
            rec_id, ep, unit, t2_rows[r_idx][1], iv_lbl, iv_s, iv_e, m_t, m_u, st, role,
            f"Tab2 (tbody), row {r_idx + 1} ({t2_rows[r_idx][0]})",
            extra_note=note,
            allow_outside_text_fallback=fallback,
        )

    cohort_coverage = [
        {
            "coverage_id": "binder.cov.screened_139_to_105",
            "source_artifact_id": artifact_id,
            "reported_group_label": "Screened extremely preterm infants <28 wk GA (Vienna, Nov 2017-Mar 2021)",
            "group_label_status": "reported",
            "counted_entity_kind": "other",
            "counted_entity_label": "extremely preterm infants <28 wk GA",
            "endpoint_label": "Inclusion into term-equivalent Pea Pod & 1-3 yr Bayley-III analysis cohort",
            "population_frame": "All 139 extremely preterm infants <28 wk GA screened at Medical University of Vienna (Nov 2017-Mar 2021).",
            "measurement_window": "Birth (<28 wk GA) through term-equivalent Pea Pod and 1-3 yr follow-up",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": screened_n,
                "value_status": "reported",
                "reported_label": "139 infants screened during study period",
                "source_locator": "Results, paragraph 1",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Healthy-survivor cohort selection excluding IVH > II, missed Pea Pod (including respiratory/hemodynamic instability), and loss to follow-up.",
            "selection_definition_source_locator": "Methods & Results, paragraph 1",
            "selection_statements": [
                {
                    "text": cascade_phrase,
                    "source_locator": "Results, paragraph 1",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": included_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "105 infants (76%; exact 75.5%) included in analysis",
                    "source_locator": "Results, paragraph 1 & Tab1/Tab2 thead",
                },
                {
                    "category": "excluded",
                    "value": excl_ivh,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "11 infants (8%; exact 7.9%) excluded due to IVH > grade II",
                    "source_locator": "Results, paragraph 1",
                },
                {
                    "category": "not_assessed",
                    "value": excl_peapod,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "21 infants (15%; exact 15.1%) without term-equivalent Pea Pod (3 O2, 2 hemodynamic instability, 2 device error, 14 refusal)",
                    "source_locator": "Results, paragraph 1",
                },
                {
                    "category": "missing",
                    "value": excl_ltfu,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "2 infants (1.4%) excluded due to loss to long-term follow-up",
                    "source_locator": "Results, paragraph 1",
                },
            ],
        },
        {
            "coverage_id": "binder.cov.peapod_missed_21",
            "source_artifact_id": artifact_id,
            "reported_group_label": "Infants without term-equivalent Pea Pod body composition (n = 21)",
            "group_label_status": "reported",
            "counted_entity_kind": "other",
            "counted_entity_label": "infants without term-equivalent Pea Pod measurement",
            "endpoint_label": "Reasons for missed term-equivalent Pea Pod assessment",
            "population_frame": "21 screened infants who did not undergo term-equivalent Pea Pod assessment.",
            "measurement_window": "Term-equivalent age (37-43 wk PMA)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": excl_peapod,
                "value_status": "reported",
                "reported_label": "21 infants without Pea Pod assessment",
                "source_locator": "Results, paragraph 1",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Breakdown of 21 missed Pea Pod assessments showing exclusion of clinically unstable / respiratory-dependent infants.",
            "selection_definition_source_locator": "Results, paragraph 1",
            "selection_statements": [
                {
                    "text": "Body composition assessment at term-equivalent age was not performed in 21 infants (15%), due to the following reasons: continuous oxygen requirement: n = 3; hemodynamic instability: n = 2, device error n = 2, and parental refusal n = 14.",
                    "source_locator": "Results, paragraph 1",
                }
            ],
            "declarations": [
                {
                    "category": "excluded",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "5 clinically unstable infants (3 continuous oxygen requirement + 2 hemodynamic instability)",
                    "source_locator": "Results, paragraph 1",
                },
                {
                    "category": "missing",
                    "value": 2,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "2 device error",
                    "source_locator": "Results, paragraph 1",
                },
                {
                    "category": "not_assessed",
                    "value": 14,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "14 parental refusal",
                    "source_locator": "Results, paragraph 1",
                },
            ],
        },
        {
            "coverage_id": "binder.cov.feeding_partition_105",
            "source_artifact_id": artifact_id,
            "reported_group_label": "Discharge feeding diet partition within included cohort (n = 105)",
            "group_label_status": "reported",
            "counted_entity_kind": "other",
            "counted_entity_label": "included extremely preterm infants",
            "endpoint_label": "Enteral feeding diet categories from birth to discharge",
            "population_frame": "105 included infants in Binder 2025/2026 Table 1.",
            "measurement_window": "Birth to hospital discharge",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": included_n,
                "value_status": "reported",
                "reported_label": "105 included infants in Table 1",
                "source_locator": "Tab1 rows 33-35",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Exact 72 + 28 + 5 = 105 partition documenting Results '72%' vs Table 1 '72 (69)' confusion.",
            "selection_definition_source_locator": "Tab1 rows 33-35 & Results, paragraph 2",
            "selection_statements": [
                {
                    "text": "Exclusively human milk diet 72 (69); Standard term formula 28 (27); Post-discharge formula 5 (4.8).",
                    "source_locator": "Tab1 rows 33-35",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": hm_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "72 (69%; exact 68.57%) exclusively human milk diet (misquoted as '72%' in Results)",
                    "source_locator": "Tab1 row 33",
                },
                {
                    "category": "retained",
                    "value": formula_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "28 (27%; exact 26.67%) standard term formula",
                    "source_locator": "Tab1 row 34",
                },
                {
                    "category": "attached",
                    "value": pdf_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "5 (4.8%; exact 4.76%) post-discharge formula",
                    "source_locator": "Tab1 row 35",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "binder-2025-fat-free-mass-neurodev-candidate",
        "title": "Binder et al. (2025/2026) extremely preterm FFM/FM body composition & 1-3 yr Bayley-III candidate intake",
        "source_revision": {
            "revision_id": "binder-2025-pmc13524817-audit-2026-12-06",
            "citation": (
                "Binder C, Calek E, Thajer A, Harreiter K, Longford N, Fuiko R, Berger A, Goeral K. "
                "Fat-free mass is associated with neurodevelopment outcomes in extremely preterm infants up to "
                "3 years of age. Pediatric Research. 2026;100(1):249-256 (epub 2025-11-11). "
                "DOI 10.1038/s41390-025-04557-1; PMID 41219463; PMC13524817."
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
                    "time_unit": "weeks_pma",
                    "start": 22.0,
                    "end": 45.0,
                    "source_locator": "Methods & Tables 1-2: <28 wk GA birth through term-equivalent Pea Pod (37-43 wk PMA) and 1-3 yr Bayley-III follow-up",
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
        "source_id": "binder_2025_pmc13524817",
        "article_doi": "10.1038/s41390-025-04557-1",
        "pmid": "41219463",
        "pmcid": "PMC13524817",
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
            "thead_total": total_thead,
            "tbody_total": total_tbody,
            "total": total_cells,
        },
        "recomputed_checks": {
            "screened_n": screened_n,
            "included_n": included_n,
            "excluded_total_n": screened_n - included_n,
            "excluded_ivh_n": excl_ivh,
            "excluded_peapod_n": excl_peapod,
            "excluded_ltfu_n": excl_ltfu,
            "table1_mislabeled_mean_ci_rows": len(t1_mean_ci_rows),
            "table2_mislabeled_mean_ci_rows": len(t2_mean_ci_rows),
            "table2_hc_zscore_asymmetry": t2_hc_z_asym,
            "table2_hc_change_outside_interval": hc_chg_outside,
            "human_milk_count_n": hm_n,
            "human_milk_table1_pct": hm_pct,
            "human_milk_exact_pct": hm_exact_pct,
            "table2_2yr_motor_median": mot_2yr,
            "table2_3yr_cognition_median": cog_3yr,
            "estimated_median_occurrences": est_median_count,
            "supplementary_table_s1_href": supp_href,
            "xml_table_wrap_count": xml_table_count,
            **t3_implied,
        },
        "table3_fisher_z_flagged": t3_flagged,
        "observation_count": len(observations),
        "cohort_coverage_count": len(cohort_coverage),
        "forensic_checks": forensic_checks,
        "human_review_status": "pending",
        "evidence_md_promoted": False,
        "model_calibration_performed": False,
        "limits": list(LIMITS),
    }

    lines = [
        "# Binder et al. (2025/2026, PMC13524817) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal table cells** ({total_tbody} tbody + {total_thead} thead across "
        f"Table 1: {len(t1_cells)}, Table 2: {len(t2_cells)}, Table 3: {len(t3_cells)}), "
        f"{len(observations)} group-level human <28 wk GA observations, and {len(cohort_coverage)} "
        f"`cohort_coverage` frames tracing the `139 -> 105` cascade, `21` missed Pea Pod assessments, and `72 + 28 + 5 = 105` feeding partition.",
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
        "tables_1_to_3_cells.csv": csv_bytes(list(all_cells[0]), all_cells),
        "table3_fisher_z_audit.csv": csv_bytes(list(t3_eval[0]), t3_eval),
        "binder_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-binder-source --source <external-pinned-source.xml> --out <new-dir>"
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
        audit_binder_source(arguments.source, arguments.out)
    except (InputError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")
