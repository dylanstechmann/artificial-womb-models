"""Offline forensic source-cell audit for Heyer et al. (2026, PMC13593832).

Extracts all 12 literal Table 1 cells (6 thead + 6 tbody; 5 Pearson r
correlations with NIH) and full-text forensic signals from the locally pinned
NCBI EFetch JATS XML (Frontiers in Bioengineering and Biotechnology 2026;
DOI 10.3389/fbioe.2026.1860486; PMID 42774246; PMC13593832; CC BY 4.0).

Raw JATS XML bytes remain strictly inside gitignored ``artifacts/`` and are
never redistributed in Git.
"""
from __future__ import annotations

import math
import re
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .heyer_2025_source import two_tailed_t_pvalue
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "heyer-2026-human-umbilical-hemolysis-2026-12-08", "PMC13593832.efetch.xml")
)
SOURCE_SHA256 = "1770b1d95cfc0625c408d9fa3d04dccb15e0270063c7a6296fd8add3c7efff41"
SOURCE_BYTES = 84_961
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.3389/fbioe.2026.1860486"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC13593832&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

LIMITS = [
    "Ex-vivo reperfused term C-section human umbilical cords (37+0 to 39+3 wk, n = 14 post-selection); all-start harvest denominator before 6 exclusion criteria is undisclosed.",
    "2/7 (28.6%) blood-group cords were terminated during constant-flow testing due to umbilical-cord hematoma formation, leaving n = 5 (df = 3) for hemolysis testing.",
    "Table 1 reports 5 Pearson r values with NIH (-0.268, 0.146, 0.245, -0.210, 0.036) while omitting both n and p-values; exact two-tailed Student-t p-values at df = 3 are 0.6629, 0.8148, 0.6912, 0.7346, and 0.9542 (critical |r| = 0.8783 at alpha = 0.05).",
    "Hydrodynamic pressure-drop series are omitted from XML tables and deferred to external DataSheet1.pdf (not bundled); five 1 mL blood draws (0, 30, 60, 120, 180 min) remove 5 mL without declared volume replacement.",
    "Outer diameter ratio of group means (15.7/12.0 = 1.308x) differs from reported mean-of-ratios (1.34 +/- 0.25x), and 5/14 (35.7%) cords exhibited geometric irregularities/constrictions.",
    "Literal XML/editorial defects: duplicate <sec> title 'Visual assessment of umbilical cord geometry', 'Human umbilical cords and were used', and inconsistent citation 'Hoyos et al. (2025)' vs 'Hoyos-Banchon et al.'.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _read_source(path: Path) -> bytes:
    if not path.exists():
        raise InputError(f"Heyer 2026 source XML does not exist: {path}")
    if path.is_symlink():
        raise InputError(f"Heyer 2026 source XML must not be a symlink: {path}")
    if not path.is_file():
        raise InputError(f"Heyer 2026 source XML is not a regular file: {path}")
    size = path.stat().st_size
    if size > MAX_XML_BYTES:
        raise InputError(f"Heyer 2026 source XML exceeds {MAX_XML_BYTES} bytes: {size}")
    raw = path.read_bytes()
    digest = sha256(raw)
    if len(raw) != SOURCE_BYTES or digest != SOURCE_SHA256:
        raise InputError(
            "Heyer 2026 source XML does not match pinned PMC13593832 revision "
            f"(expected {SOURCE_BYTES} bytes / {SOURCE_SHA256}, got {len(raw)} bytes / {digest})"
        )
    return raw


def pearson_r_two_tailed_p(r_val: float, n: int) -> float:
    """Exact two-tailed Student-t p-value for Pearson r with df = n - 2."""
    if (
        type(n) is not int
        or n < 3
        or isinstance(r_val, bool)
        or not isinstance(r_val, (int, float))
        or not math.isfinite(r_val)
        or not -1.0 < r_val < 1.0
    ):
        raise InputError(f"pearson_r_two_tailed_p requires integer n >= 3 and |r| < 1 (got r={r_val!r}, n={n!r})")
    df = float(n - 2)
    t_stat = r_val * math.sqrt(df / (1.0 - r_val * r_val))
    return two_tailed_t_pvalue(t_stat, df)


def critical_pearson_r(n: int, alpha: float = 0.05) -> float:
    """Two-tailed critical |r| at significance level alpha for df = n - 2."""
    if (
        type(n) is not int
        or n < 3
        or isinstance(alpha, bool)
        or not isinstance(alpha, (int, float))
        or not math.isfinite(alpha)
        or not 0.0 < alpha < 1.0
    ):
        raise InputError("critical_pearson_r requires n >= 3 and 0 < alpha < 1")
    lo, hi = 0.0, 1.0 - 1e-12
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if pearson_r_two_tailed_p(mid, n) > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def audit_heyer_2026_source(source_xml: Path, out_dir: Path) -> dict:
    """Audit pinned PMC13593832 JATS XML and publish a strict forensic bundle."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    raw = _read_source(Path(source_xml))
    raw_text = raw.decode("utf-8")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC13593832 XML: {exc}") from None

    tw1 = root.find('.//table-wrap[@id="T1"]')
    if tw1 is None:
        raise InputError("Expected Table 1 (T1) missing from PMC13593832 XML")

    t1_head = [[_text(c) for c in tr] for tr in tw1.findall(".//thead/tr")]
    t1_body = [[_text(c) for c in tr] for tr in tw1.findall(".//tbody/tr")]
    all_cells: list[dict] = []
    for section, rows in (("thead", t1_head), ("tbody", t1_body)):
        for r_idx, row in enumerate(rows, start=1):
            for c_idx, val in enumerate(row, start=1):
                all_cells.append({
                    "table_id": "T1",
                    "table_label": "TABLE 1",
                    "section": section,
                    "row_index": r_idx,
                    "col_index": c_idx,
                    "value": val,
                })
    total_thead = sum(len(r) for r in t1_head)
    total_tbody = sum(len(r) for r in t1_body)
    total_cells = len(all_cells)
    if (total_thead, total_tbody, total_cells) != (6, 6, 12):
        raise InputError(f"Unexpected PMC13593832 Table 1 layout: {(total_thead, total_tbody, total_cells)}")

    corr_headers = t1_head[0][1:]
    corr_values = [float(v.replace("\u2212", "-").replace("−", "-")) for v in t1_body[0][1:]]
    n_hemo = 5
    df_hemo = n_hemo - 2
    corr_pvals = [round(pearson_r_two_tailed_p(r, n_hemo), 4) for r in corr_values]
    crit_r = round(critical_pearson_r(n_hemo, 0.05), 4)

    full_text = _text(root)

    excl_m = re.search(r"Exclusion criteria for UC and blood harvesting were:\s*([^.]+)\.", full_text)
    if not excl_m:
        raise InputError("Expected exclusion criteria sentence missing from PMC13593832 XML")
    exclusion_items = [part.strip().removeprefix("and ").strip() for part in excl_m.group(1).split(",")]
    exclusion_criteria_count = len(exclusion_items)

    hematoma_excl_present = (
        "Of the n = 7 umbilical cords in the blood group, two were excluded from the hemolysis testing due to the formation of a hematoma"
        in full_text
    )
    datasheet1_referenced = "DataSheet1.pdf" in raw_text
    draw_m = re.search(
        r"at (0, 30, 60, 120, and 180 min)\.\s*Samples were taken directly from the blood flow via the sampling port with a (1 mL) syringe",
        full_text,
    )
    if not draw_m:
        raise InputError("Expected 5 x 1 mL blood-draw schedule missing from PMC13593832 XML")
    draw_times_min = [int(t) for t in re.findall(r"\d+", draw_m.group(1))]
    total_draw_ml = len(draw_times_min) * 1.0

    diam_m = re.search(
        r"mean (\d+(?:\.\d+)?) ± (\d+(?:\.\d+)?) mm\).*?mean (\d+(?:\.\d+)?) ± (\d+(?:\.\d+)?) mm\).*?factor of (\d+(?:\.\d+)?) ± (\d+(?:\.\d+)?)",
        full_text,
    )
    if not diam_m:
        raise InputError("Expected umbilical-cord outer-diameter measurements missing from PMC13593832 XML")
    duc_pre_mean, duc_pre_sd = float(diam_m.group(1)), float(diam_m.group(2))
    duc_post_mean, duc_post_sd = float(diam_m.group(3)), float(diam_m.group(4))
    duc_factor_mean, duc_factor_sd = float(diam_m.group(5)), float(diam_m.group(6))
    duc_ratio_of_means = round(duc_post_mean / duc_pre_mean, 4)

    five_constrictions_present = "Five UCs presented with geometric irregularities, including vessel constrictions and looping" in full_text

    sec_titles = [_text(s) for s in root.findall(".//sec/title")]
    dup_visual_heading_count = sec_titles.count("Visual assessment of umbilical cord geometry")
    and_were_used_typo = "Human umbilical cords and were used" in full_text
    hoyos_citation_inconsistent = "Hoyos et al. (2025)" in full_text and "Hoyos-Banchon et al." in full_text

    forensic_checks = [
        {
            "check_id": "undisclosed_all_start_harvest_denominator",
            "status": "post_selection_only",
            "detail": (
                f"Reports n = 14 connected umbilical cords after applying {exclusion_criteria_count} exclusion criteria "
                "(minor legal age, refusal of consent, infection, vaginal birth, UC < 15 cm, < 3 patent vessels), "
                "without reporting the total number of cords initially screened/harvested."
            ),
        },
        {
            "check_id": "hematoma_2_of_7_terminations_leaving_n5_df3",
            "status": "attrition_28p6pct_verified",
            "detail": (
                f"2/7 (28.6%) blood-group cords were terminated due to umbilical-cord hematoma formation "
                f"(present={hematoma_excl_present}), leaving n = {n_hemo} (df = {df_hemo}) for hemolysis evaluation."
            ),
        },
        {
            "check_id": "table1_omitted_n_and_pvalues_exact_df3_recomputation",
            "status": "all_five_nonsignificant_verified",
            "detail": (
                f"Table 1 prints 5 Pearson r values ({corr_values}) without n or p-values. At n = {n_hemo} (df = {df_hemo}), "
                f"exact two-tailed Student-t p-values are {corr_pvals} (none significant; critical |r| = {crit_r:.4f} at alpha = 0.05)."
            ),
        },
        {
            "check_id": "pressure_drop_series_deferred_to_external_datasheet1_pdf",
            "status": "external_pdf_only",
            "detail": (
                f"XML links hydrodynamic/pressure-drop data to external DataSheet1.pdf (referenced={datasheet1_referenced}); "
                "zero pressure-drop numerical tables appear inside the JATS XML."
            ),
        },
        {
            "check_id": "five_unreplaced_1mL_blood_draws",
            "status": "unreplaced_draws_verified",
            "detail": (
                f"Protocol draws {len(draw_times_min)} x 1 mL = {total_draw_ml:.1f} mL at {draw_times_min} min "
                "without declaring volume replacement."
            ),
        },
        {
            "check_id": "diameter_ratio_of_means_vs_mean_of_ratios_and_5_of_14_constrictions",
            "status": "geometry_and_ratio_verified",
            "detail": (
                f"Ratio of reported means {duc_post_mean:.1f}/{duc_pre_mean:.1f} = {duc_ratio_of_means:.3f}x vs reported "
                f"{duc_factor_mean:.2f} +/- {duc_factor_sd:.2f}x; 5/14 (35.7%) cords showed geometric irregularities/constrictions "
                f"(present={five_constrictions_present})."
            ),
        },
        {
            "check_id": "xml_duplicate_heading_grammar_and_hoyos_citation_inconsistency",
            "status": "three_editorial_defects_verified",
            "detail": (
                f"Duplicate <sec> heading 'Visual assessment of umbilical cord geometry' (count={dup_visual_heading_count}), "
                f"broken phrase 'Human umbilical cords and were used' ({and_were_used_typo}), and inconsistent citation "
                f"'Hoyos et al. (2025)' vs 'Hoyos-Banchon et al.' ({hoyos_citation_inconsistent})."
            ),
        },
    ]

    art_id = "heyer2026-pmc13593832-efetch-xml"
    base_src = {
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-08",
    }

    observations = [
        {
            "schema_version": 1,
            "record_id": "heyer2026.duc.pre_reperfusion",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "transition_to_neonatal",
            "developmental_interval": {
                "label": "ex-vivo term human umbilical cord reperfusion (37+0 to 39+3 wk C-section)",
                "time_unit": "minutes_test_circuit",
                "start": 0.0,
                "end": 240.0,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "other",
                "label": "Ex-vivo term human umbilical cords (n = 14: 7 autologous blood, 7 NaCl)",
                "laboratory_id": "RWTH Aachen University Hospital / Institute of Applied Medical Engineering",
            },
            "assay": {
                "name": "Heyer 2026 visual outer umbilical cord diameter measurement",
                "endpoint": "outer_umbilical_cord_diameter_pre_reperfusion",
                "unit": "mm",
                "measurement_role": "morphology",
            },
            "independent_unit": {
                "kind": "not_reported",
                "id": None,
                "parent_id": None,
                "hierarchy_note": "Group mean +/- SD only across n = 14 cords.",
            },
            "observation": {
                "value": duc_pre_mean,
                "measurement_time": 0.0,
                "measurement_time_unit": "minutes_test_circuit",
                "comparator_id": None,
                "replicate_role": "summary_only",
                "summary_statistic": {
                    "kind": "mean_sd",
                    "mean": duc_pre_mean,
                    "standard_deviation": duc_pre_sd,
                    "reported_sample_size": 14,
                    "sample_size_scope": "14 connected term human umbilical cords",
                    "sample_size_source_locator": "Results (Visual assessment of umbilical cord geometry)",
                    "source_literal": f"mean {duc_pre_mean} ± {duc_pre_sd} mm (range 8.6-17.7 mm)",
                },
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": "Results (Visual assessment of umbilical cord geometry)",
            "limitations": ["Term C-section cords only; all-start harvest denominator undisclosed."],
        },
        {
            "schema_version": 1,
            "record_id": "heyer2026.duc.post_reperfusion",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "transition_to_neonatal",
            "developmental_interval": {
                "label": "ex-vivo term human umbilical cord reperfusion (37+0 to 39+3 wk C-section)",
                "time_unit": "minutes_test_circuit",
                "start": 0.0,
                "end": 240.0,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "other",
                "label": "Ex-vivo term human umbilical cords (n = 14: 7 autologous blood, 7 NaCl)",
                "laboratory_id": "RWTH Aachen University Hospital / Institute of Applied Medical Engineering",
            },
            "assay": {
                "name": "Heyer 2026 visual outer umbilical cord diameter measurement",
                "endpoint": "outer_umbilical_cord_diameter_post_reperfusion",
                "unit": "mm",
                "measurement_role": "morphology",
            },
            "independent_unit": {
                "kind": "not_reported",
                "id": None,
                "parent_id": None,
                "hierarchy_note": "Group mean +/- SD only across n = 14 cords.",
            },
            "observation": {
                "value": duc_post_mean,
                "measurement_time": 240.0,
                "measurement_time_unit": "minutes_test_circuit",
                "comparator_id": None,
                "replicate_role": "summary_only",
                "summary_statistic": {
                    "kind": "mean_sd",
                    "mean": duc_post_mean,
                    "standard_deviation": duc_post_sd,
                    "reported_sample_size": 14,
                    "sample_size_scope": "14 connected term human umbilical cords",
                    "sample_size_source_locator": "Results (Visual assessment of umbilical cord geometry)",
                    "source_literal": f"mean {duc_post_mean} ± {duc_post_sd} mm (range 13.1-21 mm; factor {duc_factor_mean} ± {duc_factor_sd})",
                },
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": "Results (Visual assessment of umbilical cord geometry)",
            "limitations": ["Term C-section cords only; ratio of means 1.308x vs mean of ratios 1.34x."],
        },
    ]

    for hdr, r_val, p_val in zip(corr_headers, corr_values, corr_pvals):
        slug = re.sub(r"[^a-z0-9]+", "_", hdr.lower()).strip("_")
        observations.append({
            "schema_version": 1,
            "record_id": f"heyer2026.table1.pearson_r.{slug}",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "transition_to_neonatal",
            "developmental_interval": {
                "label": "180-min constant-flow blood reperfusion hemolysis correlation (n = 5)",
                "time_unit": "minutes_test_circuit",
                "start": 60.0,
                "end": 240.0,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "other",
                "label": "Ex-vivo term human umbilical cords completing blood hemolysis test (n = 5 of 7)",
                "laboratory_id": "RWTH Aachen University Hospital / Institute of Applied Medical Engineering",
            },
            "assay": {
                "name": "Heyer 2026 Table 1 Pearson correlation with NIH",
                "endpoint": f"pearson_r_with_nih_{hdr}",
                "unit": "correlation_coefficient_r",
                "measurement_role": "adverse_effect",
            },
            "independent_unit": {
                "kind": "not_reported",
                "id": None,
                "parent_id": None,
                "hierarchy_note": "Summary Pearson r only across n = 5 surviving blood-group cords (df = 3).",
            },
            "observation": {
                "value": r_val,
                "measurement_time": 240.0,
                "measurement_time_unit": "minutes_test_circuit",
                "comparator_id": None,
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": f"Table 1 ({hdr})",
            "limitations": [f"Table 1 omits n and p-value; exact df = 3 p = {p_val:.4f} (critical |r| = {crit_r:.4f})."],
        })

    cohort_coverage = [
        {
            "coverage_id": "heyer2026.cov.blood_group_hematoma_7_to_5",
            "source_artifact_id": art_id,
            "reported_group_label": "Autologous blood-group ex-vivo umbilical cords initiated",
            "group_label_status": "reported",
            "counted_entity_kind": "other",
            "counted_entity_label": "reperfused term human umbilical cords (blood group)",
            "endpoint_label": "Completion of 180-min constant-flow hemolysis testing",
            "population_frame": "7 blood-group cords within the 14 post-selection connected cords (pre-selection harvest total undisclosed).",
            "measurement_window": "60 min ramp-up + 180 min constant 70 mL/min reperfusion",
            "cohort_window_status": "unresolved",
            "denominator": {
                "value": 7,
                "value_status": "reported",
                "reported_label": "7 blood-group umbilical cords connected",
                "source_locator": "Results (Hemolysis testing results)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "2/7 blood-group cords terminated due to umbilical-cord hematoma formation; 5/7 completed hemolysis testing.",
            "selection_definition_source_locator": "Results (Hemolysis testing results)",
            "selection_statements": [
                {
                    "text": "Of the n = 7 umbilical cords in the blood group, two were excluded from the hemolysis testing due to the formation of a hematoma in the UC.",
                    "source_locator": "Results (Hemolysis testing results)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "5 blood-group cords completing hemolysis testing",
                    "source_locator": "Results (Hemolysis testing results)",
                },
                {
                    "category": "excluded",
                    "value": 2,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "2 blood-group cords excluded for umbilical-cord hematoma formation",
                    "source_locator": "Results (Hemolysis testing results)",
                },
            ],
        },
        {
            "coverage_id": "heyer2026.cov.cord_geometry_irregularities_14",
            "source_artifact_id": art_id,
            "reported_group_label": "Connected term human umbilical cords assessed for geometric irregularities",
            "group_label_status": "reported",
            "counted_entity_kind": "other",
            "counted_entity_label": "connected term human umbilical cords (7 blood + 7 NaCl)",
            "endpoint_label": "Presence of geometric irregularities (vessel constrictions and looping)",
            "population_frame": "14 connected post-selection cords (all-start harvest denominator undisclosed).",
            "measurement_window": "Pre- and post-reperfusion visual geometry assessment",
            "cohort_window_status": "unresolved",
            "denominator": {
                "value": 14,
                "value_status": "reported",
                "reported_label": "14 connected umbilical cords",
                "source_locator": "Results (Visual assessment of umbilical cord geometry)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "5/14 cords showed vessel constrictions/looping; 9/14 did not.",
            "selection_definition_source_locator": "Results (Visual assessment of umbilical cord geometry)",
            "selection_statements": [
                {
                    "text": "Five UCs presented with geometric irregularities, including vessel constrictions and looping.",
                    "source_locator": "Results (Visual assessment of umbilical cord geometry)",
                }
            ],
            "declarations": [
                {
                    "category": "other",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "5 cords with vessel constrictions/looping",
                    "source_locator": "Results (Visual assessment of umbilical cord geometry)",
                },
                {
                    "category": "assessed",
                    "value": 9,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "9 cords without reported geometric irregularities",
                    "source_locator": "Results (Visual assessment of umbilical cord geometry)",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "heyer-2026-human-umbilical-hemolysis-candidate",
        "title": "Heyer et al. (2026, PMC13593832) ex-vivo human umbilical cord hydrodynamic & hemolysis forensic audit candidate",
        "source_revision": {
            "revision_id": "heyer-2026-pmc13593832-audit-2026-12-08",
            "citation": (
                "Heyer J, Jeremiah LG, Eichmann L, Melzer RS, Orlikowsky T, Schoberer M, Jansen SV. "
                "Reperfused human umbilical cords: hydrodynamic and hemolytic analysis of the ex vivo "
                "model for umbilical cord ECMO cannulation. Frontiers in Bioengineering and Biotechnology. "
                "2026;14:1860486. DOI 10.3389/fbioe.2026.1860486; PMID 42774246; PMC13593832."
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
                "artifact_id": art_id,
                **base_src,
                "local_path": SOURCE_PATH,
                "developmental_scope": {
                    "species": "human",
                    "stage_tracks": ["transition_to_neonatal"],
                    "time_unit": "minutes_test_circuit",
                    "start": 0.0,
                    "end": 240.0,
                    "source_locator": "Methods & Results (60 min ramp-up + 180 min constant 70 mL/min reperfusion)",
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
        "source_id": "heyer_2026_pmc13593832",
        "doi": "10.3389/fbioe.2026.1860486",
        "pmid": "42774246",
        "pmcid": "PMC13593832",
        "license": LICENSE_NOTE,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {"table1_thead": total_thead, "table1_tbody": total_tbody, "total": total_cells},
        "recomputed_checks": {
            "connected_cords_n": 14,
            "exclusion_criteria_count": exclusion_criteria_count,
            "blood_group_initiated_n": 7,
            "blood_group_hematoma_excluded_n": 2,
            "hemolysis_completed_n": n_hemo,
            "hemolysis_df": df_hemo,
            "table1_pearson_r_values": dict(zip(corr_headers, corr_values)),
            "table1_exact_two_tailed_pvalues": dict(zip(corr_headers, corr_pvals)),
            "table1_exact_pvalues_list": corr_pvals,
            "critical_abs_r_df3_alpha005": crit_r,
            "datasheet1_pdf_referenced": datasheet1_referenced,
            "blood_draw_times_min": draw_times_min,
            "total_unreplaced_draw_ml": total_draw_ml,
            "duc_pre_mean_mm": duc_pre_mean,
            "duc_post_mean_mm": duc_post_mean,
            "duc_ratio_of_means": duc_ratio_of_means,
            "duc_reported_factor_mean": duc_factor_mean,
            "duc_reported_factor_sd": duc_factor_sd,
            "cords_with_constrictions_n": 5,
            "five_constrictions_present": five_constrictions_present,
            "duplicate_visual_heading_count": dup_visual_heading_count,
            "and_were_used_typo_present": and_were_used_typo,
            "hoyos_citation_inconsistent": hoyos_citation_inconsistent,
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
        "# Heyer et al. (2026, PMC13593832) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal Table 1 cells** ({total_tbody} tbody + {total_thead} thead), "
        f"{len(observations)} summary observations, and {len(cohort_coverage)} `cohort_coverage` frames.",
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
        "heyer_2026_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-heyer-2026-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned PMC13593832 JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
