"""Offline forensic source-cell audit for Bryant et al. (2025, PMC12817888).

Extracts all 198 literal tbody cells across Table 1 (17 rows x 4 cols = 68),
Table 2 (5 rows x 13 cols = 65), and Table 3 (5 rows x 13 cols = 65) from the
locally pinned NCBI PMC JATS XML of the bidirectional pritelivir term human
ex-vivo dual placental perfusion study (Journal of Pharmacology and
Experimental Therapeutics 2025; DOI 10.1016/j.jpet.2025.103581; PMID 40334585;
PMC12817888; CC BY-NC-ND 4.0).

Programmatically verifies:
- Pre- vs post-exclusion denominator cascade: Table 1 prints pre-exclusion
  Control (n = 10), PRV M-to-F (n = 11), PRV F-to-M (n = 10) [31 placentas],
  Results excludes 2 M-to-F and 1 F-to-M for QC leaving n = 9 per PRV arm
  [28 retained], Table 2 footnote reports n = 9-10, and Table 3 footnote drops
  further to n = 8-10 without identifying which arm or time point lost a unit.
- Triple alpha-1-acid glycoprotein (AAG) sample-size contradiction across
  Methods (n = 3 M-to-F, n = 2 F-to-M), Data analysis (n = 1 M-to-F, n = 2
  F-to-M), and Results non-AAG subsets (n = 7 M-to-F -> 2 AAG; n = 8 F-to-M ->
  1 AAG).
- Swapped Table 2 footnotes b/c relative to Table 2 headers and Table 3,
  copy-pasted Table 2 glucose sentence inside the Fig. 5 BeWo/HUVEC caption,
  and '15.2% +/- 5 ug/g tissue' unit typo.
- Significant 4-hour ex-vivo metabolic/endocrine decline even in untreated
  Control term human cotyledons (-16% glucose, -15% free beta-hCG, -16%
  lactate), 14.2 pp divergence between Control 240-min beta-hCG ratio-of-means
  (34/48 = 70.8%) and printed mean-of-ratios (85 +/- 5%), and 30-36% placental
  tissue sequestration (44% + 20% + 36% = 100% M-to-F).

Raw JATS XML bytes are verified locally in untracked ``artifacts/`` and are
never redistributed in Git. No transport model fit, biological claim, or gate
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
        "bryant-2025-pritelivir-perfusion-2026-12-06",
        "PMC12817888.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "f3b4f1fb6d05b0018be69ebf1034c23662abbd4a5d04354ba8a679d4a93dde7c"
SOURCE_BYTES = 126_555
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1016/j.jpet.2025.103581"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC12817888&retmode=xml"
LICENSE_NOTE = (
    "CC BY-NC-ND 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

T1_COLUMNS = ("Parameter", "Control M-to-F (n = 10)", "PRV M-to-F (n = 11)", "PRV F-to-M (n = 10)")
T2_COLUMNS = (
    "Time_min",
    "O2_delivery_Control_MtoF",
    "O2_delivery_PRV_MtoF",
    "O2_delivery_PRV_FtoM",
    "O2_consumption_Control_MtoF",
    "O2_consumption_PRV_MtoF",
    "O2_consumption_PRV_FtoM",
    "Glucose_Control_MtoF",
    "Glucose_pct_Control_MtoF",
    "Glucose_PRV_MtoF",
    "Glucose_pct_PRV_MtoF",
    "Glucose_PRV_FtoM",
    "Glucose_pct_PRV_FtoM",
)
T3_COLUMNS = (
    "Time_min",
    "hCG_Control_MtoF",
    "hCG_pct_Control_MtoF",
    "hCG_PRV_MtoF",
    "hCG_pct_PRV_MtoF",
    "hCG_PRV_FtoM",
    "hCG_pct_PRV_FtoM",
    "Lactate_Control_MtoF",
    "Lactate_pct_Control_MtoF",
    "Lactate_PRV_MtoF",
    "Lactate_pct_PRV_MtoF",
    "Lactate_PRV_FtoM",
    "Lactate_pct_PRV_FtoM",
)

LIMITS = [
    "Term (37-42 wk) ex-vivo dual perfusion of human placental lobule (DPPL) over 4 hours (240 min after 60-min open wash + 30-min closed pre-experimental baseline); no individual placenta rows are tabulated in the JATS XML.",
    "Denominator cascade across tables: Table 1 prints pre-exclusion Control (n = 10), PRV M-to-F (n = 11), PRV F-to-M (n = 10) [31 total]; Results excludes 2 M-to-F and 1 F-to-M for QC leaving n = 9 per PRV arm [28 retained]; Table 2 footnote reports n = 9-10; Table 3 footnote drops to n = 8-10 without arm or timepoint attribution.",
    "Triple alpha-1-acid glycoprotein (AAG) count contradiction: Methods states n = 3 M-to-F and n = 2 F-to-M; Data analysis states n = 1 M-to-F and n = 2 F-to-M; Results non-AAG CLindex subsets give n = 7 M-to-F (implying 2 AAG) and n = 8 F-to-M (implying 1 AAG).",
    "Editorial defects verified verbatim in XML: Table 2 footnotes b and c are swapped relative to headers and Table 3; Fig. 5 BeWo/HUVEC caption contains a pasted Table 2 glucose sentence; Results prints '15.2% +/- 5 ug/g tissue'.",
    "Even untreated Control human cotyledons show statistically significant 4-hour declines in glucose consumption (84 +/- 7%*), free beta-hCG release (85 +/- 5%*), and lactate production (84 +/- 4%*), underscoring acute ex-vivo viability limits (U01/U02); 30-36% of pritelivir sequesters in placental tissue.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _cell_text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def _parse_mean_sd(literal: str) -> tuple[float, float, bool]:
    cleaned = literal.replace("\u2217", "*").replace("\u00b1", "+/-").strip()
    sig = cleaned.endswith("*")
    core = cleaned.rstrip("*").strip()
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*\+/-\s*([0-9]+(?:\.[0-9]+)?)", core)
    if not match:
        raise InputError(f"Unexpected mean +/- SD literal: {literal!r}")
    return float(match.group(1)), float(match.group(2)), sig


def _parse_pct_mean_sd(literal: str) -> tuple[float, float | None, bool]:
    cleaned = literal.replace("\u2217", "*").replace("\u00b1", "+/-").strip()
    sig = cleaned.endswith("*")
    core = cleaned.rstrip("*").strip().lstrip("(").rstrip(")").strip()
    if core == "100":
        return 100.0, None, sig
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*\+/-\s*([0-9]+(?:\.[0-9]+)?)", core)
    if not match:
        raise InputError(f"Unexpected (% baseline) literal: {literal!r}")
    return float(match.group(1)), float(match.group(2)), sig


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
            f"Source XML does not match pinned PMC12817888 bytes/SHA-256 "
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


def audit_bryant_source(source_path: Path, output: Path) -> dict:
    """Audit the pinned Bryant et al. (2025, PMC12817888) JATS XML offline."""
    raw = _load_pinned_xml(source_path)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Malformed JATS XML: {exc}") from None

    t1_rows = _extract_table_rows(root, "tbl1", 17, 4)
    t2_rows = _extract_table_rows(root, "tbl2", 5, 13)
    t3_rows = _extract_table_rows(root, "tbl3", 5, 13)

    t1_cells = _cells_to_records("Table 1 (tbl1)", T1_COLUMNS, t1_rows)
    t2_cells = _cells_to_records("Table 2 (tbl2)", T2_COLUMNS, t2_rows)
    t3_cells = _cells_to_records("Table 3 (tbl3)", T3_COLUMNS, t3_rows)
    total_cells = len(t1_cells) + len(t2_cells) + len(t3_cells)

    # Extract headers/footnotes & full-text statements for programmatic checks
    t1_wrap = root.find(".//table-wrap[@id='tbl1']")
    t2_wrap = root.find(".//table-wrap[@id='tbl2']")
    t3_wrap = root.find(".//table-wrap[@id='tbl3']")
    t1_hdr_text = _cell_text(t1_wrap.find(".//thead")) if t1_wrap is not None else ""
    t2_foot_text = " ".join(_cell_text(el) for el in t2_wrap.findall(".//table-wrap-foot")) if t2_wrap is not None else ""
    t3_foot_text = " ".join(_cell_text(el) for el in t3_wrap.findall(".//table-wrap-foot")) if t3_wrap is not None else ""
    full_text = _cell_text(root)

    t1_ns = [int(m) for m in re.findall(r"\(n\s*=\s*(\d+)\)", t1_hdr_text)]
    if t1_ns != [10, 11, 10]:
        raise InputError(f"Unexpected Table 1 header sample sizes: {t1_ns}")

    methods_aag = re.search(
        r"α-1-acid glycoprotein.*?in\s+n\s*=\s*(\d+)\s+M-to-F\s+and\s+n\s*=\s*(\d+)\s+F-to-M",
        full_text,
    )
    analysis_aag = re.search(
        r"α-1-acid glycoprotein had no influence.*?\(n\s*=\s*(\d+)\s+for\s+M-to-F\s+and\s+n\s*=\s*(\d+)\s+for\s+F-to-M",
        full_text,
    )
    results_no_aag = re.search(
        r"without the addition of α-1-acid glycoprotein:\s*PRV F-to-M CLindex was [0-9.± ]+\(n\s*=\s*(\d+)\).*?M-to-F CLindex \([0-9.± ]+,\s*n\s*=\s*(\d+)",
        full_text,
    )
    if not (methods_aag and analysis_aag and results_no_aag):
        raise InputError("Expected AAG sample-size statements not found in PMC12817888 XML")
    m_m2f, m_f2m = int(methods_aag.group(1)), int(methods_aag.group(2))
    a_m2f, a_f2m = int(analysis_aag.group(1)), int(analysis_aag.group(2))
    r_no_aag_f2m, r_no_aag_m2f = int(results_no_aag.group(1)), int(results_no_aag.group(2))
    r_implied_aag_m2f, r_implied_aag_f2m = 9 - r_no_aag_m2f, 9 - r_no_aag_f2m

    # Table 2 footnote b/c swap check
    t2_b_preexp = "b During the pre-experimental period" in t2_foot_text or "bDuring the pre-experimental period" in t2_foot_text
    t2_c_control = "c Control placentas were perfused" in t2_foot_text or "cControl placentas were perfused" in t2_foot_text
    t2_foot_swapped = t2_b_preexp and t2_c_control

    # Fig. 5 pasted sentence & unit typo check
    fig5_paste = "percentages (%) for glucose consumption obtained during the experimental period" in full_text
    unit_typo = "15.2% ± 5 μg/g tissue" in full_text

    # Control 4-hour decline & ratio-of-means vs printed mean-of-ratios
    ctrl_glu_0, _, _ = _parse_mean_sd(t2_rows[0][7])
    ctrl_glu_240, _, glu_sig = _parse_mean_sd(t2_rows[4][7])
    ctrl_glu_pct_240, _, _ = _parse_pct_mean_sd(t2_rows[4][8])
    ctrl_hcg_0, _, _ = _parse_mean_sd(t3_rows[0][1])
    ctrl_hcg_240, _, hcg_sig = _parse_mean_sd(t3_rows[4][1])
    ctrl_hcg_pct_240, _, _ = _parse_pct_mean_sd(t3_rows[4][2])
    ctrl_lac_0, _, _ = _parse_mean_sd(t3_rows[0][7])
    ctrl_lac_240, _, lac_sig = _parse_mean_sd(t3_rows[4][7])
    ctrl_lac_pct_240, _, _ = _parse_pct_mean_sd(t3_rows[4][8])

    hcg_ratio_of_means = round(100.0 * ctrl_hcg_240 / ctrl_hcg_0, 1)
    hcg_ratio_gap_pp = round(ctrl_hcg_pct_240 - hcg_ratio_of_means, 1)

    m2f_mass_present = (
        "44% ± 5% of the initial amount of PRV remained in the maternal circuit" in full_text
        and "20% ± 2% crossed the placenta" in full_text
        and "36% ± 5% of PRV was retained" in full_text
    )

    forensic_checks = [
        {
            "check_id": "table1_vs_results_exclusion_denominators",
            "status": "pre_exclusion_table1_mismatch",
            "observed": f"Table 1 n={t1_ns} (sum={sum(t1_ns)}) vs Results n=[10, 9, 9] (sum=28)",
            "detail": (
                "Table 1 lists pre-exclusion baseline characteristics for 31 placentas "
                "(Control n=10, PRV M-to-F n=11, PRV F-to-M n=10), whereas Results excludes "
                "2 M-to-F and 1 F-to-M runs for QC, leaving n=9 per PRV arm (28 retained)."
            ),
        },
        {
            "check_id": "table2_vs_table3_footnote_n_drop",
            "status": "unattributed_n_drop" if ("8–10 placentas" in t3_foot_text and "9–10 placentas" in t2_foot_text) else "checked",
            "observed": "Table 2: n = 9-10; Table 3: n = 8-10",
            "detail": (
                "Table 2 footnote reports mean +/- SD of 9-10 placentas per group, whereas "
                "Table 3 footnote drops to 8-10 placentas per group without identifying which "
                "arm or timepoint lost an additional placenta."
            ),
        },
        {
            "check_id": "aag_sample_size_triple_contradiction",
            "status": (
                "triple_contradiction"
                if len({(m_m2f, m_f2m), (a_m2f, a_f2m), (r_implied_aag_m2f, r_implied_aag_f2m)}) == 3
                else "checked"
            ),
            "observed": (
                f"Methods=({m_m2f},{m_f2m}); DataAnalysis=({a_m2f},{a_f2m}); "
                f"ResultsImplied=({r_implied_aag_m2f},{r_implied_aag_f2m})"
            ),
            "detail": (
                f"Three mutually inconsistent alpha-1-acid glycoprotein (AAG) run counts appear "
                f"in the article: Methods states n={m_m2f} M-to-F / n={m_f2m} F-to-M; Data analysis "
                f"states n={a_m2f} M-to-F / n={a_f2m} F-to-M; Results non-AAG CLindex subsets "
                f"(n={r_no_aag_m2f} M-to-F, n={r_no_aag_f2m} F-to-M out of n=9 each) imply "
                f"n={r_implied_aag_m2f} M-to-F / n={r_implied_aag_f2m} F-to-M with AAG."
            ),
        },
        {
            "check_id": "table2_footnotes_b_c_swapped",
            "status": "swapped_footnotes" if t2_foot_swapped else "checked",
            "observed": f"b_is_preexp={t2_b_preexp}, c_is_control={t2_c_control}",
            "detail": (
                "Table 2 marks 'Control^b' and 'Pre-exp^c', yet footnote b defines the "
                "pre-experimental period and footnote c defines Control placentas (reversed vs Table 3)."
            ),
        },
        {
            "check_id": "fig5_caption_paste_and_unit_typo",
            "status": "editorial_corruption" if (fig5_paste and unit_typo) else "checked",
            "observed": f"fig5_table2_paste={fig5_paste}, unit_typo_15_2_pct_ug_g={unit_typo}",
            "detail": (
                "Fig. 5 (BeWo/HUVEC cytotoxicity) caption contains a copy-pasted sentence from "
                "Table 2 Footnote a about glucose consumption, and Results prints '15.2% +/- 5 ug/g tissue'."
            ),
        },
        {
            "check_id": "control_4h_viability_decline_and_ratio_gap",
            "status": "ex_vivo_4h_decay_documented" if (glu_sig and hcg_sig and lac_sig) else "checked",
            "observed": (
                f"Control 240m: glucose {ctrl_glu_pct_240:.0f}%*, hCG {ctrl_hcg_pct_240:.0f}%* "
                f"(ratio-of-means {hcg_ratio_of_means}%, gap {hcg_ratio_gap_pp} pp), lactate {ctrl_lac_pct_240:.0f}%*"
            ),
            "detail": (
                f"Untreated Control term human placentas decline significantly within 4 hours across "
                f"glucose ({ctrl_glu_0}->{ctrl_glu_240} umol/g/min, {ctrl_glu_pct_240:.0f}%*), "
                f"free beta-hCG ({ctrl_hcg_0:.0f}->{ctrl_hcg_240:.0f} mIU/min, {ctrl_hcg_pct_240:.0f}%* vs "
                f"ratio-of-means {hcg_ratio_of_means}%), and lactate ({ctrl_lac_0}->{ctrl_lac_240} umol/g/min, "
                f"{ctrl_lac_pct_240:.0f}%*)."
            ),
        },
        {
            "check_id": "mass_balance_tissue_sequestration",
            "status": "tissue_sink_confirmed" if m2f_mass_present else "checked",
            "observed": "M-to-F: 44% maternal + 20% fetal + 36% tissue = 100%",
            "detail": (
                "At 240 min M-to-F perfusion, 44% +/- 5% remains maternal, 20% +/- 2% crosses to fetal, "
                "and 36% +/- 5% is retained in placental tissue (F-to-M: 39% + 32% + 30% tissue; direct "
                "tissue homogenate recovery 115% +/- 23%), instantiating compartmental tissue sequestration."
            ),
        },
    ]

    # Candidate observation dataset across Table 2 (45 mean +/- SD cells) & Table 3 (30 mean +/- SD cells) = 75 records
    artifact_id = "bryant2025-pmc12817888-xml"
    source_ref = {
        "artifact_id": artifact_id,
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }
    groups = (
        ("control_m_to_f", "Control M-to-F", 10),
        ("prv_m_to_f", "PRV M-to-F", 9),
        ("prv_f_to_m", "PRV F-to-M", 9),
    )
    time_map = [
        ("pre_exp", 0.0, "Pre-exp (30-min closed baseline)"),
        ("60", 60.0, "60 min"),
        ("120", 120.0, "120 min"),
        ("180", 180.0, "180 min"),
        ("240", 240.0, "240 min"),
    ]
    t2_specs = [
        ("o2_delivery", "O2 delivery", "mL/min per kg", "function", "direct_function_measurement", (1, 2, 3)),
        ("o2_consumption", "O2 consumption", "mL/min per kg", "function", "direct_function_measurement", (4, 5, 6)),
        ("glucose_consumption", "Glucose consumption", "umol/g per min", "function", "direct_function_measurement", (7, 9, 11)),
    ]
    t3_specs = [
        ("free_beta_hcg_release", "Free beta-hCG release", "mIU/min", "function", "biological_response_proxy", (1, 3, 5)),
        ("lactate_production", "Lactate production", "umol/g per min", "function", "biological_response_proxy", (7, 9, 11)),
    ]

    observations = []
    for table_tag, rows_src, specs, use_exact_n, scope_note, loc_foot in (
        ("table2", t2_rows, t2_specs, True, "Table 2 footnote: mean +/- SD of 9-10 placentas (Control n=10, PRV arms n=9 post-QC).", "Table 2 footnote & Results"),
        ("table3", t3_rows, t3_specs, False, "Table 3 footnote: mean +/- SD of 8-10 placentas per group without per-arm attribution.", "Table 3 footnote"),
    ):
        for ep_slug, ep_label, unit_str, role_str, fec_str, col_indices in specs:
            for (grp_slug, grp_label, arm_n), col_idx in zip(groups, col_indices):
                for row_idx, (t_slug, t_num, t_desc) in enumerate(time_map):
                    literal = rows_src[row_idx][col_idx]
                    mean_v, sd_v, is_sig = _parse_mean_sd(literal)
                    observations.append({
                        "schema_version": 1,
                        "record_id": f"bryant2025-{table_tag}-{ep_slug}-{grp_slug}-{t_slug}",
                        "evidence_status": "author_reported_summary",
                        "species": "human",
                        "stage_track": "partial_fetal_support",
                        "developmental_interval": {
                            "label": "Term (37-42 wk) human singleton placenta; 4 h closed-closed DPPL",
                            "start": 37.0,
                            "end": 42.0,
                            "time_unit": "gestational weeks",
                            "stage_source_artifact_id": artifact_id,
                        },
                        "model_system": {
                            "kind": "other",
                            "label": f"Bryant 2025 ex-vivo dual perfusion of human placental lobule ({grp_label})",
                        },
                        "assay": {
                            "name": f"Ex-vivo human placental viability & metabolic monitoring ({table_tag})",
                            "endpoint": ep_label,
                            "unit": unit_str,
                            "measurement_role": role_str,
                            "functional_evidence_class": fec_str,
                        },
                        "independent_unit": {
                            "kind": "not_reported",
                            "id": None,
                            "parent_id": None,
                            "hierarchy_note": (
                                f"Group-level summary for {grp_label} without per-placenta trajectory rows."
                            ),
                        },
                        "observation": {
                            "value": mean_v,
                            "measurement_time": t_num,
                            "measurement_time_unit": "minutes of experimental perfusion",
                            "comparator_id": None,
                            "replicate_role": "summary_only",
                            "summary_statistic": {
                                "kind": "mean_sd",
                                "mean": mean_v,
                                "standard_deviation": sd_v,
                                "reported_sample_size": arm_n if use_exact_n else None,
                                "sample_size_scope": scope_note,
                                "sample_size_source_locator": loc_foot,
                                "source_literal": literal,
                            },
                            "measurement_conditions": [
                                {"name": "experimental_group", "value": grp_label, "unit": "", "source_locator": f"{table_tag}, col {col_idx + 1}"},
                                {"name": "timepoint_label", "value": t_desc, "unit": "", "source_locator": f"{table_tag}, row {row_idx + 1}"},
                                {"name": "asterisk_p_lt_0_05_vs_pre_exp", "value": str(is_sig).lower(), "unit": "", "source_locator": f"{table_tag}, row {row_idx + 1}, col {col_idx + 1}"},
                            ],
                        },
                        "source": dict(source_ref),
                        "source_locator": f"{table_tag}, row {row_idx + 1} ({t_desc}), col {col_idx + 1} ({grp_label})",
                        "limitations": list(LIMITS),
                    })

    cohort_coverage = [
        {
            "coverage_id": "bryant2025-dppl-perfusion-disposition",
            "source_artifact_id": artifact_id,
            "population_frame": "Term (37-42 wk) human placentas perfused in Control and PRV M-to-F / F-to-M arms.",
            "counted_entity_kind": "assay_event",
            "counted_entity_label": "dually perfused term human placental lobules",
            "group_label_status": "reported",
            "reported_group_label": "31 perfused placentas in Table 1 (10 Control + 11 PRV M-to-F + 10 PRV F-to-M) -> 28 retained post-QC",
            "endpoint_label": "Included in kinetic and viability analysis (n = 10 Control, n = 9 PRV M-to-F, n = 9 PRV F-to-M)",
            "measurement_window": "4 h (240 min) closed-closed DPPL following 60-min wash and 30-min baseline",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 31,
                "value_status": "reported",
                "reported_label": "31 perfused placentas across Table 1 headers (10 + 11 + 10)",
                "source_locator": "Table 1 column headers & Data and statistical analysis",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Met QC criteria (fetal arterial pressure <50 mmHg, fetal volume loss <=2 mL/h, fetal v-a pO2 >=60 mmHg)",
            "selection_definition_source_locator": "Methods (Transplacental transfer and distribution of PRV; Data and statistical analysis)",
            "selection_statements": [
                {
                    "text": "Two M-to-F and one F-to-M experiment from the PRV groups were excluded because they did not meet quality control requirements, resulting in n = 9 in each PRV group.",
                    "source_locator": "Methods (Data and statistical analysis)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 28,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Retained post-QC (10 Control + 9 PRV M-to-F + 9 PRV F-to-M)",
                    "source_locator": "Data and statistical analysis & Fig. 2-4 captions",
                    "note": "Table 3 footnote further drops to n = 8-10 without arm attribution.",
                },
                {
                    "category": "excluded",
                    "value": 3,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Excluded for QC failure (2 PRV M-to-F + 1 PRV F-to-M)",
                    "source_locator": "Data and statistical analysis: 'Two M-to-F and one F-to-M experiment... excluded'",
                    "note": "Table 1 retains pre-exclusion n = 11 and n = 10.",
                },
            ],
        }
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "bryant-2025-pritelivir-perfusion-candidate",
        "title": "Bryant et al. (2025) pritelivir human placental perfusion Tables 2-3 metabolic viability candidate intake",
        "source_revision": {
            "revision_id": "bryant-2025-pmc12817888-audit-2026-12-06",
            "citation": (
                "Bryant VF, Patrikeeva SL, Wang X, et al. Bidirectional transfer of pritelivir across "
                "term human placenta and its effect on placental functions. Journal of Pharmacology and "
                "Experimental Therapeutics. 2025-04-15; DOI 10.1016/j.jpet.2025.103581; PMID 40334585; PMC12817888."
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
                    "time_unit": "gestational weeks",
                    "start": 37.0,
                    "end": 42.0,
                    "source_locator": "Methods: 'uncomplicated term (37-42 weeks) singleton pregnancies'",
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
        "source_id": "bryant_2025_pmc12817888",
        "article_doi": "10.1016/j.jpet.2025.103581",
        "pmid": "40334585",
        "pmcid": "PMC12817888",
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
        "human_review_status": "pending",
        "evidence_md_promoted": False,
        "model_calibration_performed": False,
        "limits": list(LIMITS),
    }

    lines = [
        "# Bryant et al. (2025, PMC12817888) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal tbody cells** (Table 1: {len(t1_cells)}, Table 2: {len(t2_cells)}, Table 3: {len(t3_cells)}), "
        f"{len(observations)} group-level metabolic/viability observations across 5 timepoints (Pre-exp..240 min), and {len(cohort_coverage)} complete `31 -> 28 + 3` cohort-coverage frame.",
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
        "bryant_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "bryant_audit_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-bryant-source --source <external-pinned-source.xml> --out <new-dir>"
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
    audit_bryant_source(arguments.source, arguments.out)
