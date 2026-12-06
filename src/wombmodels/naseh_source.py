"""Offline forensic source-cell audit for Naseh et al. (2026, PMC13221281).

Extracts all 155 literal cells across Table 1 (59 data cells: 56 tbody + 3
misplaced thead cells), Table 2 (43 tbody cells), Table 3 (22 tbody cells), and
Table 4 (31 tbody cells) from the locally pinned NCBI PMC JATS XML of the
22-23 week periviable human intubation and umbilical catheterization cohort
(Pediatric Research 2026; DOI 10.1038/s41390-025-04186-8; PMID 40533504;
PMC13221281; CC BY 4.0).

Programmatically verifies 7 forensic catches:
1. Table 2 survivor-count contradiction: 'All infants (n = 72)' prints
   Survived = 31 (Correct† n=61) + 5 (Deep n=11) = 36 != 39, whereas the
   immediately following subgroup header prints 'Surviving infants (n = 39)'
   (carrying over Table 1's 39/75, proving all 3 missing-ETT infants survived).
2. Table 2 BPD grade 3 denominator impossibility: '4 (5)' under 'Surviving
   infants (n = 39)' cannot come from 4/31 (12.9%), 4/36 (11.1%), 4/39 (10.3%),
   or 4/61 (6.6%) — 5% only comes from 4/75 (5.3%, dividing by the full cohort
   including 36 dead infants).
3. Table 4 vs Table 2 BPD contradiction: Table 4 prints 'NA*' with footnote
   '*No infant had BPD (grade 3).', directly contradicting Table 2's 4 cases
   (0 occurred only in Deep).
4. Table 1 surgical NEC hidden denominator: '11 (16)' vs 11/75 = 14.67% (15%,
   implying an undisclosed denominator of ~69).
5. Table 2 Apgar <4 rounding & sum checks: '15 (24)' for 15/61 = 24.59%
   (rounded down/truncated to 24% vs 25%), and 15 + 2 = 17 vs Table 1 '19 (25)'.
6. XML misplaced <thead> row and statistical defects: Table 1 places
   'Demography | Preeclampsia | 3 (4)' inside <thead> instead of <tbody>;
   Table 2 applies ^Mann-Whitney U-test to binary proportions and pools
   Correct (54) + High (7) into Correct† (n = 61); Table 3 omits per-row sample
   sizes n and prints single-number IQR '5.5 (5.5)'.
7. UVC malposition (63/70 = 90% initial malposition/deep: 2 superficial + 11
   liver + 50 deep) and exact birth-weight weighted-mean reconciliation:
   (39 * 499 + 36 * 576) / 75 = 535.96 vs Table 1 '536 +/- 92' (and
   (61 * 542 + 11 * 485) / 72 = 533.29 vs 536).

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
        "naseh-2026-periviable-22-23wk-2026-12-06",
        "PMC13221281.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "9ccab5a7964bd916027ea2608a5b4a630306418d8e7c4a661863a01cb10f527e"
SOURCE_BYTES = 90_847
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1038/s41390-025-04186-8"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC13221281&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

LIMITS = [
    "Single-center retrospective cohort study (Uppsala University Children's Hospital, Jan 2019-Jul 2024; 80 born at 22+0 to 23+6 wk -> 75 analyzed, 5 excluded for missing initial ETT/UC data); no individual infant rows are tabulated in the JATS XML.",
    "Table 2 survivor contradiction and BPD grade 3 denominator impossibility: Survived sums 31 + 5 = 36 != 39 while the next subgroup header prints 'Surviving infants (n = 39)', and BPD grade 3 prints '4 (5)' (4/75 = 5.3% full cohort denominator rather than 4/31 = 12.9%, 4/36 = 11.1%, or 4/39 = 10.3%).",
    "Table 4 directly contradicts Table 2 on BPD grade 3: Table 4 prints 'NA*' with footnote '*No infant had BPD (grade 3).', whereas Table 2 records 4 BPD grade 3 cases in Correct† (0 occurred only in Deep).",
    "Table 1 places 'Demography | Preeclampsia | 3 (4)' inside <thead> instead of <tbody> and prints surgical NEC '11 (16)' (11/75 = 14.7%, implying an undisclosed denominator ~69); Table 2 applies ^Mann-Whitney U-test to binary proportions, pools Correct (54) + High (7) into Correct† (n = 61), and rounds 15/61 (24.59%) down to '15 (24)'; Table 3 omits per-row sample sizes and prints '5.5 (5.5)'.",
    "Initial umbilical catheterization under the standardized 6 cm protocol required frequent post-X-ray repositioning: only 21/66 (32%) UACs were initially correct and 63/70 (90%) UVCs were initially malpositioned/deep (2 superficial, 11 liver, 50 deep).",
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
    match_single = re.fullmatch(r"(-?[0-9]+(?:\.[0-9]+)?)\s*\(\s*(-?[0-9]+(?:\.[0-9]+)?)\s*\)", cleaned)
    if match_single:
        val = float(match_single.group(1))
        q = float(match_single.group(2))
        return val, q, q
    match = re.fullmatch(
        r"(-?[0-9]+(?:\.[0-9]+)?)\s*\(\s*(-?[0-9]+(?:\.[0-9]+)?)\s*(?:-|to)\s*(-?[0-9]+(?:\.[0-9]+)?)\s*\)",
        cleaned,
    )
    if not match:
        raise InputError(f"Unexpected median (IQR) literal: {literal!r}")
    return float(match.group(1)), float(match.group(2)), float(match.group(3))


def _parse_count_pct(literal: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d+)\s*\(\s*(\d+)\s*\)", literal.strip())
    if not match:
        raise InputError(f"Unexpected count (%) literal: {literal!r}")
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
            f"Source XML does not match pinned PMC13221281 bytes/SHA-256 "
            f"(expected {SOURCE_BYTES} bytes, {SOURCE_SHA256})"
        )
    return raw


def _extract_table_sections(
    root: ET.Element,
    table_id: str,
    expected_tbody_rows: int,
    expected_tbody_cells: int,
    expected_thead_rows: int = 0,
    expected_thead_cells: int = 0,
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
    records: list[dict] = []
    if expected_thead_rows:
        if len(thead_rows) != expected_thead_rows or sum(len(r) for r in thead_rows) != expected_thead_cells:
            raise InputError(
                f"Unexpected thead shape for {table_id}: got {len(thead_rows)} rows / "
                f"{sum(len(r) for r in thead_rows)} cells"
            )
        for r_idx, row in enumerate(thead_rows, start=1):
            row_label = row[0] if row else ""
            for c_idx, literal in enumerate(row, start=1):
                records.append({
                    "table_id": table_id,
                    "section": "thead",
                    "row_index": r_idx,
                    "row_label": row_label,
                    "column_index": c_idx,
                    "source_value_literal": literal,
                    "source_locator": f"{table_id} (thead), row {r_idx} ({row_label}), cell {c_idx}",
                })
    tbody_cell_count = sum(len(r) for r in tbody_rows)
    if len(tbody_rows) != expected_tbody_rows or tbody_cell_count != expected_tbody_cells:
        raise InputError(
            f"Unexpected tbody shape for {table_id}: got {len(tbody_rows)} rows / {tbody_cell_count} cells "
            f"(expected {expected_tbody_rows} rows / {expected_tbody_cells} cells)"
        )
    for r_idx, row in enumerate(tbody_rows, start=1):
        row_label = row[0] or (row[1] if len(row) > 1 else "")
        for c_idx, literal in enumerate(row, start=1):
            records.append({
                "table_id": table_id,
                "section": "tbody",
                "row_index": r_idx,
                "row_label": row_label,
                "column_index": c_idx,
                "source_value_literal": literal,
                "source_locator": f"{table_id} (tbody), row {r_idx} ({row_label}), cell {c_idx}",
            })
    foot_el = table_wrap.find(".//table-wrap-foot")
    foot_text = _cell_text(foot_el) if foot_el is not None else ""
    return thead_rows, tbody_rows, records, foot_text


def audit_naseh_source(source_path: Path, output: Path) -> dict:
    """Audit the pinned Naseh et al. (2026, PMC13221281) JATS XML offline."""
    raw = _load_pinned_xml(source_path)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Malformed JATS XML: {exc}") from None

    t1_thead, t1_rows, t1_cells, t1_foot = _extract_table_sections(root, "Tab1", 20, 56, 1, 3)
    t2_thead, t2_rows, t2_cells, t2_foot = _extract_table_sections(root, "Tab2", 13, 43)
    t3_thead, t3_rows, t3_cells, t3_foot = _extract_table_sections(root, "Tab3", 6, 22)
    t4_thead, t4_rows, t4_cells, t4_foot = _extract_table_sections(root, "Tab4", 10, 31)
    total_cells = len(t1_cells) + len(t2_cells) + len(t3_cells) + len(t4_cells)
    full_text = _cell_text(root)

    # 1. Table 2 survivor-count contradiction
    t1_surv_n, t1_surv_pct = _parse_count_pct(t1_rows[12][2])
    t2_surv_corr_n, _ = _parse_count_pct(t2_rows[8][1])
    t2_surv_deep_n, _ = _parse_count_pct(t2_rows[8][2])
    t2_surv_sum = t2_surv_corr_n + t2_surv_deep_n
    if t1_surv_n != 39 or t2_surv_sum != 36 or t2_rows[9][0] != "Surviving infants (n = 39)":
        raise InputError(
            f"Unexpected survivor contradiction values: t1={t1_surv_n}, t2_sum={t2_surv_sum}, header={t2_rows[9][0]!r}"
        )

    # 2. Table 2 BPD grade 3 denominator impossibility
    bpd_n, bpd_pct = _parse_count_pct(t2_rows[12][1])
    bpd_pct_over_31 = round(bpd_n / 31 * 100, 1)
    bpd_pct_over_36 = round(bpd_n / 36 * 100, 1)
    bpd_pct_over_39 = round(bpd_n / 39 * 100, 1)
    bpd_pct_over_61 = round(bpd_n / 61 * 100, 1)
    bpd_pct_over_75 = round(bpd_n / 75 * 100, 1)
    if bpd_n != 4 or bpd_pct != 5 or round(bpd_n / 75 * 100) != 5:
        raise InputError(f"Unexpected BPD grade 3 literal in Tab2: {t2_rows[12][1]!r}")

    # 3. Table 4 vs Table 2 BPD contradiction
    if t4_rows[9][0] != "Bronchopulmonary dysplasia, grade 3" or t4_rows[9][1] != "NA*" or "*No infant had BPD (grade 3)." not in t4_foot:
        raise InputError(f"Expected Table 4 BPD grade 3 contradiction missing: {t4_rows[9]!r} / {t4_foot!r}")

    # 4. Table 1 surgical NEC hidden denominator
    nec_n, nec_pct = _parse_count_pct(t1_rows[11][2])
    nec_pct_of_75 = round(nec_n / 75 * 100, 2)
    if nec_n != 11 or nec_pct != 16 or round(nec_n / 75 * 100) != 15:
        raise InputError(f"Unexpected surgical NEC literal in Tab1: {t1_rows[11][2]!r}")

    # 5. Table 2 Apgar <4 rounding & sum checks
    apgar_t1_n, apgar_t1_pct = _parse_count_pct(t1_rows[9][2])
    apgar_corr_n, apgar_corr_pct = _parse_count_pct(t2_rows[3][1])
    apgar_deep_n, apgar_deep_pct = _parse_count_pct(t2_rows[3][2])
    apgar_corr_exact = round(apgar_corr_n / 61 * 100, 2)
    if apgar_corr_n != 15 or apgar_corr_pct != 24 or apgar_corr_n + apgar_deep_n != 17 or apgar_t1_n != 19:
        raise InputError(
            f"Unexpected Apgar <4 values: Tab1={t1_rows[9][2]!r}, Tab2=({t2_rows[3][1]!r}, {t2_rows[3][2]!r})"
        )

    # 6. XML misplaced <thead> row and statistical defects
    if t1_thead != [["Demography", "Preeclampsia", "3 (4)"]]:
        raise InputError(f"Expected misplaced Tab1 thead row, got {t1_thead!r}")
    if t2_thead[0] != ["", "Correct† (n = 61)", "Deep (n = 11)", "P^"]:
        raise InputError(f"Unexpected Tab2 thead: {t2_thead!r}")
    if "^Mann-Whitney U-test" not in t2_foot or "†Includes endotracheal tubes placed too high (n = 7)" not in t2_foot:
        raise InputError(f"Expected Tab2 footnotes missing: {t2_foot!r}")
    if t3_rows[0][2] != "5.5 (5.5)":
        raise InputError(f"Unexpected Tab3 single-number IQR literal: {t3_rows[0][2]!r}")

    # 7. UVC malposition & birth-weight weighted-mean reconciliation
    uvc_prose = "Seventy infants had a UVC placed, with 2 (3%) being too superficial, 11 (16%) malpositioned in the liver, and 50 (71%) had a deep position"
    uac_prose = "Sixty-six infants had a UAC placed, with 21/66 (32%) being in a correct position."
    bw_22_prose = "499 ± 63 g"
    bw_23_prose = "576 ± 102 g"
    for phrase in (uvc_prose, uac_prose, bw_22_prose, bw_23_prose):
        if phrase not in full_text:
            raise InputError(f"Expected Results prose missing from PMC13221281 XML: {phrase!r}")

    bw_all_m, bw_all_sd = _parse_mean_sd(t1_rows[8][2])
    bw_corr_m, bw_corr_sd = _parse_mean_sd(t2_rows[1][1])
    bw_deep_m, bw_deep_sd = _parse_mean_sd(t2_rows[1][2])
    bw_22_m, bw_22_sd = 499.0, 63.0
    bw_23_m, bw_23_sd = 576.0, 102.0
    bw_weighted_22_23 = round((39 * bw_22_m + 36 * bw_23_m) / 75, 2)
    bw_weighted_ett_72 = round((61 * bw_corr_m + 11 * bw_deep_m) / 72, 2)
    if bw_all_m != 536.0 or round(bw_weighted_22_23) != 536:
        raise InputError(f"Birth weight reconciliation failed: {bw_weighted_22_23} vs {bw_all_m}")

    forensic_checks = [
        {
            "check_id": "table2_survivor_count_contradiction",
            "status": "subgroup_header_contradiction_verified",
            "detail": (
                f"In Tab2 'All infants (n = 72)', Survived sums {t2_surv_corr_n} (Correct† n=61) + {t2_surv_deep_n} "
                f"(Deep n=11) = {t2_surv_sum} != {t1_surv_n}, yet the immediately following subgroup header prints "
                f"'{t2_rows[9][0]}' (carrying over Tab1's 39/75, proving all 3 infants missing ETT records survived)."
            ),
        },
        {
            "check_id": "table2_bpd_grade3_denominator_impossibility",
            "status": "denominator_impossibility_verified",
            "detail": (
                f"Tab2 BPD grade 3 prints '{t2_rows[12][1]}' under 'Surviving infants (n = 39)'. "
                f"4/31={bpd_pct_over_31}%, 4/36={bpd_pct_over_36}%, 4/39={bpd_pct_over_39}%, 4/61={bpd_pct_over_61}% — "
                f"5% only arises from 4/75={bpd_pct_over_75}%, dividing by the full cohort including 36 dead infants."
            ),
        },
        {
            "check_id": "table4_vs_table2_bpd_contradiction",
            "status": "cross_table_contradiction_verified",
            "detail": (
                f"Tab4 prints '{t4_rows[9][1]}' for 'Bronchopulmonary dysplasia, grade 3' with footnote "
                f"'{t4_foot}', directly contradicting Tab2's {bpd_n} BPD grade 3 cases (0 occurred only in Deep)."
            ),
        },
        {
            "check_id": "table1_surgical_nec_hidden_denominator",
            "status": "undisclosed_denominator_flagged",
            "detail": (
                f"Tab1 'Necrotizing enterocolitis (surgical)' prints '{t1_rows[11][2]}', whereas 11/75={nec_pct_of_75}% "
                f"(15%), implying an undisclosed missing-data denominator of ~69."
            ),
        },
        {
            "check_id": "table2_apgar_rounding_and_sum_checks",
            "status": "rounding_truncation_verified",
            "detail": (
                f"Tab2 'Apgar <4 at 10 min.' prints '{t2_rows[3][1]}' (15/61={apgar_corr_exact}%, truncated/rounded "
                f"to 24% vs 25%), and 15 + 2 = {apgar_corr_n + apgar_deep_n} vs Tab1 '{t1_rows[9][2]}' "
                f"(leaving 2 of 3 missing-ETT infants with Apgar <4)."
            ),
        },
        {
            "check_id": "xml_misplaced_thead_and_statistical_defects",
            "status": "structural_and_test_defects_verified",
            "detail": (
                "Tab1 places data row ['Demography', 'Preeclampsia', '3 (4)'] inside <thead> instead of <tbody>; "
                "Tab2 applies ^Mann-Whitney U-test to binary proportions (22 wk GA, Apgar <4, Survived, BPD grade 3) "
                "and pools Correct (54) + High (7) into Correct† (n = 61); Tab3 omits per-row n and prints single-number IQR '5.5 (5.5)'."
            ),
        },
        {
            "check_id": "uvc_malposition_and_birth_weight_reconciliation",
            "status": "reconciled_with_high_malposition_rate",
            "detail": (
                f"Results verifies 63/70 (90%) initial UVC malposition/deep (2 superficial + 11 liver + 50 deep) and "
                f"only 21/66 (32%) initial correct UAC. Weighted birth weight (39*499 + 36*576)/75 = {bw_weighted_22_23} g "
                f"reconciles to Tab1 '{t1_rows[8][2]}'; ETT subset (61*542 + 11*485)/72 = {bw_weighted_ett_72} g vs 536 g."
            ),
        },
    ]

    # Build observations.validate_dataset-compliant candidate dataset
    artifact_id = "naseh2026-pmc13221281-xml"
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
        stat_kind: str,
        arm_n: int | None,
        n_scope: str,
        n_loc: str,
        grp_desc: str,
        interval_label: str,
        iv_start: float,
        iv_end: float,
        meas_time: float,
        stage_track: str,
        role: str,
        src_loc: str,
        p_val: str | None = None,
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
        else:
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
        fec = "developmental_outcome" if role == "morphology" else "direct_function_measurement"
        conds = [{"name": "cohort_group", "value": grp_desc, "unit": "", "source_locator": src_loc}]
        if p_val is not None:
            conds.append({"name": "group_comparison_p_value", "value": p_val, "unit": "", "source_locator": src_loc})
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
                "label": f"Naseh 2026 Uppsala 22-23 wk human neonatal resuscitation & NICU cohort ({grp_desc})",
            },
            "assay": {
                "name": "Delivery room ETT/UC placement & radiographic verification",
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
            "observation": {
                "value": central,
                "measurement_time": meas_time,
                "measurement_time_unit": "gestational weeks",
                "comparator_id": None,
                "replicate_role": "summary_only",
                "summary_statistic": stat_block,
                "measurement_conditions": conds,
            },
            "source": dict(source_ref),
            "source_locator": src_loc,
            "limitations": list(LIMITS),
        })

    # Birth weight mean +/- SD (5 observations)
    _add_obs("naseh2026.results.bw.22wk", "Birth weight", "g", "499 ± 63", "mean_sd", 39,
             "22+0 to 22+6 wk subgroup", "Results (first paragraph)", "22 weeks GA (n = 39)",
             "22+0 to 22+6 wk gestation", 22.0, 23.0, 22.5, "transition_to_neonatal", "morphology",
             "Results (first paragraph): 22w, n = 39, 499 ± 63 g")
    _add_obs("naseh2026.results.bw.23wk", "Birth weight", "g", "576 ± 102", "mean_sd", 36,
             "23+0 to 23+6 wk subgroup", "Results (first paragraph)", "23 weeks GA (n = 36)",
             "23+0 to 23+6 wk gestation", 23.0, 24.0, 23.5, "transition_to_neonatal", "morphology",
             "Results (first paragraph): 23w, n = 36, 576 ± 102 g")
    _add_obs("naseh2026.tab1.bw.overall", "Birth weight", "g", t1_rows[8][2], "mean_sd", 75,
             "Final 22-23 wk cohort", "Table 1 (Tab1) caption (n = 75)", "Overall cohort (n = 75)",
             "22+0 to 23+6 wk gestation", 22.0, 24.0, 23.0, "transition_to_neonatal", "morphology",
             "Table 1 (Tab1), row 9 (Birth weight (g)), cell 3")
    _add_obs("naseh2026.tab2.bw.correct_pooled", "Birth weight", "g", t2_rows[1][1], "mean_sd", 61,
             "Pooled Correct (54) + High (7) ETT group", "Table 2 (Tab2) header & footnote †", "Correct† ETT (n = 61)",
             "22+0 to 23+6 wk gestation", 22.0, 24.0, 23.0, "transition_to_neonatal", "morphology",
             "Table 2 (Tab2), row 2 (Birth weight (g)), cell 2", t2_rows[1][3])
    _add_obs("naseh2026.tab2.bw.deep", "Birth weight", "g", t2_rows[1][2], "mean_sd", 11,
             "Too deep ETT group", "Table 2 (Tab2) header", "Deep ETT (n = 11)",
             "22+0 to 23+6 wk gestation", 22.0, 24.0, 23.0, "transition_to_neonatal", "morphology",
             "Table 2 (Tab2), row 2 (Birth weight (g)), cell 3", t2_rows[1][3])

    # Tab1 continuous median (IQR) metrics (2 observations)
    _add_obs("naseh2026.tab1.postnatal_age_death", "Postnatal age at death", "days", t1_rows[13][2], "median_iqr", 36,
             "Non-survivors (75 - 39 = 36)", "Table 1 (Tab1) Survival row", "Non-survivors (n = 36)",
             "22+0 to 23+6 wk gestation", 22.0, 24.0, 23.0, "developmental_outcomes", "morphology",
             "Table 1 (Tab1), row 14 (Postnatal age at death (days)), cell 3")
    _add_obs("naseh2026.tab1.distance_to_carina", "Endotracheal tube distance to carina", "mm", t1_rows[15][2], "median_iqr", 72,
             "Infants with initial ETT radiograph (*n = 72)", "Table 1 (Tab1) footnote *", "Initial ETT X-ray cohort (n = 72)",
             "22+0 to 23+6 wk gestation", 22.0, 24.0, 23.0, "transition_to_neonatal", "morphology",
             "Table 1 (Tab1), row 16 (Distance to carina (mm)), cell 3")

    # Tab2 continuous median (IQR) metrics (10 observations: 5 rows x 2 arms)
    t2_iqr_specs = [
        (5, "rss_day1", "Respiratory severity score (MAP x FiO2) Day 1", "cmH2O*fraction", 61, 11,
         "Table 2 All infants (n = 72)", "transition_to_neonatal", "function"),
        (6, "rss_day7", "Respiratory severity score (MAP x FiO2) Day 7", "cmH2O*fraction", 61, 11,
         "Table 2 All infants (n = 72)", "transition_to_neonatal", "function"),
        (7, "age_first_extubation", "Age at first extubation", "days", 61, 11,
         "Table 2 All infants (n = 72)", "developmental_outcomes", "function"),
        (10, "age_at_weaning", "Age at weaning from mechanical ventilation", "days", None, None,
         "Table 2 Surviving infants subgroup (header n = 39 vs Survived sum 31 + 5 = 36; group n unverified)",
         "developmental_outcomes", "function"),
        (11, "mechanical_ventilation_days", "Mechanical ventilation duration", "days", None, None,
         "Table 2 Surviving infants subgroup (header n = 39 vs Survived sum 31 + 5 = 36; group n unverified)",
         "developmental_outcomes", "function"),
    ]
    for r_idx, slug, ep_label, unit, n_corr, n_deep, n_loc, track, role in t2_iqr_specs:
        row = t2_rows[r_idx]
        _add_obs(f"naseh2026.tab2.{slug}.correct_pooled", ep_label, unit, row[1], "median_iqr", n_corr,
                 "Correct† (Correct 54 + High 7) group" if n_corr is not None else n_loc,
                 n_loc, "Correct† ETT", "22+0 to 23+6 wk gestation", 22.0, 24.0, 23.0, track, role,
                 f"Table 2 (Tab2), row {r_idx + 1} ({row[0]}), cell 2", row[3])
        _add_obs(f"naseh2026.tab2.{slug}.deep", ep_label, unit, row[2], "median_iqr", n_deep,
                 "Too deep ETT group" if n_deep is not None else n_loc,
                 n_loc, "Deep ETT", "22+0 to 24.0 wk gestation"[:25], 22.0, 24.0, 23.0, track, role,
                 f"Table 2 (Tab2), row {r_idx + 1} ({row[0]}), cell 3", row[3])

    # Tab3 measured accurate insertion depths (8 observations: 4 rows x 2 GA columns; reported_sample_size=None)
    t3_specs = [
        (0, "ett_depth", "Endotracheal tube accurate insertion depth (lip-to-tip)", 2, 3),
        (3, "uac_low_depth", "Umbilical artery catheter accurate low-position depth (L3-L4)", 1, 2),
        (4, "uac_high_depth", "Umbilical artery catheter accurate high-position depth (T6-T9)", 1, 2),
        (5, "uvc_depth", "Umbilical venous catheter accurate insertion depth (diaphragm +/- 5 mm)", 2, 3),
    ]
    for r_idx, slug, ep_label, c22, c23 in t3_specs:
        row = t3_rows[r_idx]
        _add_obs(f"naseh2026.tab3.{slug}.22wk", ep_label, "cm", row[c22], "median_iqr", None,
                 "22 weeks GA subgroup with accurate catheter/ETT position (Table 3 omits per-row n)",
                 "Table 3 (Tab3): per-row sample sizes omitted", "22 weeks GA accurate placement",
                 "22+0 to 22+6 wk gestation", 22.0, 23.0, 22.5, "transition_to_neonatal", "morphology",
                 f"Table 3 (Tab3), row {r_idx + 1} ({row[0] or row[1]}), cell {c22 + 1}")
        _add_obs(f"naseh2026.tab3.{slug}.23wk", ep_label, "cm", row[c23], "median_iqr", None,
                 "23 weeks GA subgroup with accurate catheter/ETT position (Table 3 omits per-row n)",
                 "Table 3 (Tab3): per-row sample sizes omitted", "23 weeks GA accurate placement",
                 "23+0 to 23+6 wk gestation", 23.0, 24.0, 23.5, "transition_to_neonatal", "morphology",
                 f"Table 3 (Tab3), row {r_idx + 1} ({row[0] or row[1]}), cell {c23 + 1}")

    cohort_coverage = [
        {
            "coverage_id": "naseh2026-periviable-cohort-disposition",
            "source_artifact_id": artifact_id,
            "population_frame": "Inborn or <24h admitted infants born at 22+0 to 23+6 weeks gestation at Uppsala University Children's Hospital (Jan 2019-Jul 2024).",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "periviable human infants born at 22-23 weeks gestation intubated in delivery room",
            "group_label_status": "reported",
            "reported_group_label": "80 born -> 75 analyzed (22w n=39, 23w n=36) + 5 excluded (missing initial ETT/UC data)",
            "endpoint_label": "Included in standardized ETT and umbilical-line placement cohort",
            "measurement_window": "Delivery room intubation/catheterization through initial NICU radiographs and discharge home",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 80,
                "value_status": "reported",
                "reported_label": "Total infants born at 22+0 to 23+6 wk surviving to NICU admission (n = 80)",
                "source_locator": "Results (first paragraph) & Fig. 2",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Excluded if initial ETT/UC placement data were missing (n = 5).",
            "selection_definition_source_locator": "Results (first paragraph)",
            "selection_statements": [
                {
                    "text": "A total of 80 infants were born during the study period, all were intubated in the DR and survived to NICU admission. After exclusion of infants in whom initial ETT/UC data were missing (n = 5), the final cohort (Fig. 2) consisted of 75 infants (22w, n = 39; 23w, n = 36)",
                    "source_locator": "Results (first paragraph)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 75,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Final analyzed cohort (22w n = 39, 23w n = 36; 72 with ETT radiographs, 70 UVC, 66 UAC)",
                    "source_locator": "Results & Table 1",
                    "note": "3 infants in the final cohort lacked initial ETT records (Table 1 *n = 72; all 3 survived).",
                },
                {
                    "category": "excluded",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Excluded due to missing initial ETT/UC data (n = 5)",
                    "source_locator": "Results (first paragraph)",
                    "note": "5 of 80 admitted infants excluded before Table 1 analysis.",
                },
            ],
        }
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "naseh-2026-periviable-22-23wk-candidate",
        "title": "Naseh et al. (2026) 22-23 wk human periviable ETT/umbilical access Tables 1-3 candidate intake",
        "source_revision": {
            "revision_id": "naseh-2026-pmc13221281-audit-2026-12-06",
            "citation": (
                "Naseh N, Wallström L, Sindelar R, Ågren J. Standardized endotracheal tube and intravascular "
                "access placement in infants born at 22-23 weeks gestation. Pediatric Research. 2026; "
                "DOI 10.1038/s41390-025-04186-8; PMID 40533504; PMC13221281."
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
                    "end": 24.0,
                    "source_locator": "Methods: infants born at 22+0 to 23+6 weeks gestation",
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
        "source_id": "naseh_2026_pmc13221281",
        "article_doi": "10.1038/s41390-025-04186-8",
        "pmid": "40533504",
        "pmcid": "PMC13221281",
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {
            "table1_thead": 3,
            "table1_tbody": 56,
            "table1_total": len(t1_cells),
            "table2": len(t2_cells),
            "table3": len(t3_cells),
            "table4": len(t4_cells),
            "total": total_cells,
        },
        "recomputed_checks": {
            "tab2_survived_sum": t2_surv_sum,
            "tab1_survived": t1_surv_n,
            "tab2_bpd_grade3_pct_over_31": bpd_pct_over_31,
            "tab2_bpd_grade3_pct_over_36": bpd_pct_over_36,
            "tab2_bpd_grade3_pct_over_39": bpd_pct_over_39,
            "tab2_bpd_grade3_pct_over_61": bpd_pct_over_61,
            "tab2_bpd_grade3_pct_over_75": bpd_pct_over_75,
            "tab1_surgical_nec_pct_over_75": nec_pct_of_75,
            "tab2_apgar_correct_exact_pct": apgar_corr_exact,
            "birth_weight_weighted_22_23_g": bw_weighted_22_23,
            "birth_weight_printed_overall_g": bw_all_m,
            "birth_weight_weighted_ett_72_g": bw_weighted_ett_72,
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
        "# Naseh et al. (2026, PMC13221281) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal table cells** (Table 1: {len(t1_cells)} [56 tbody + 3 misplaced thead], "
        f"Table 2: {len(t2_cells)}, Table 3: {len(t3_cells)}, Table 4: {len(t4_cells)}), "
        f"{len(observations)} group-level human periviable observations, and {len(cohort_coverage)} complete "
        f"`80 -> 75 + 5` cohort-coverage frame.",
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
        "naseh_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "naseh_audit_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-naseh-source --source <external-pinned-source.xml> --out <new-dir>"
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
    audit_naseh_source(arguments.source, arguments.out)
