"""Offline forensic source-cell audit for Castaldi, Davey, Flake et al. (2025, PMC12696492).

Extracts all 56 literal Table 1 cells (8 variable x maturation-stratum rows x
7 columns) from the locally pinned NCBI PMC JATS XML of the CHOP EXTEND
artificial-womb umbilical-cord-traction study (Frontiers in Medicine 2025;
DOI 10.3389/fmed.2025.1667607; PMID 41393128; PMC12696492; CC BY 4.0).

Preserves all reported mean +/- SEM values, bracketed intervals, t-statistics,
ANOVA statistics, and p-values verbatim, programmatically checks four concrete
statistical and reporting anomalies (N=3 lamb pseudoreplication across 29 trials,
asymmetric [min-max]-scale bracketed intervals mislabeled as 95% CIs, exact 2x
t-test vs ANOVA p-value mismatch on ANS-mature MACP plus t^2 != F on FHR, and
ANOVA column headers misprinted as '(t)' instead of '(F)'), and emits a
candidate observation dataset validated through ``observations.validate_dataset``.

Raw JATS XML bytes are verified locally in untracked ``artifacts/`` and are
never redistributed in Git. No hemodynamic model fit, setpoint, clinical claim,
or biological gate movement is made.
"""
from __future__ import annotations

import math
import re
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "castaldi-2025-extend-cord-traction-2026-12-06", "PMC12696492.fullTextXML.xml")
)
SOURCE_SHA256 = "1fa8a803415b337f536d7372900ebe285ebeccf31572348d87ecca8eb571ceda"
SOURCE_BYTES = 120_383
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.3389/fmed.2025.1667607"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC12696492&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

EXPECTED_THEAD = [
    ["Variable", "ANS-mature: beginning", "ANS-mature: peak FHR", "t-test", "ANOVA"],
    ["(t)", "(p)", "(t)", "(p)"],
    ["Variable", "ANS-immature: beginning", "ANS-immature: peak FHR", "t-test", "ANOVA"],
    ["(t)", "(p)", "(t)", "(p)"],
]

COL_HEADERS = (
    "Variable",
    "beginning",
    "peak_FHR",
    "t_test_stat",
    "t_test_p",
    "anova_stat_printed_as_t",
    "anova_p",
)

LIMITS = [
    "CHOP EXTEND artificial-womb experimental study of controlled umbilical cord traction in fetal lambs (29 experiments across only N = 3 fetal lambs: 24 ANS-mature >110 dGA, 5 ANS-immature <110 dGA); severe pseudoreplication because unclustered t-test and ANOVA treat repeated trials within 3 animals as independent observations (Section 2.3 cites a 1-animal one-sample power calculation).",
    "Table 1 Footnote c and Results 3.1 label the bracketed intervals '[lo-hi]' as '95% CI', yet every interval is strongly asymmetric around the mean and spans ~4-9x SEM (e.g., ANS-mature peak FHR 215 +/- 10 [167-287] = -48/+72 bpm; ANS-immature baseline MACP 29.9 +/- 5.4 [22.2-51.2] = -7.7/+21.3 mmHg), proving they cannot be symmetric mean +/- t*SEM 95% confidence intervals of the mean.",
    "Table 1 ANS-mature MACP prints t = -2.797 (t^2 = 7.823 vs ANOVA 7.825) with t-test p = 0.007 vs ANOVA p = 0.014 — an exact 2x one-tailed vs two-tailed discrepancy — whereas all six other testable rows print identical t-test and ANOVA p-values; ANS-mature FHR also shows t^2 = 68.10 vs printed ANOVA = 47.963.",
    "Table 1 subheaders (thead rows 2 and 4) misprint the ANOVA F-ratio statistic column as '(t)' instead of '(F)'.",
    "Biologically, in ANS-immature (<110 dGA) EXTEND lambs lacking mature sympathetic compensation, cord traction causes no FHR surge (173 -> 174 bpm, p = 0.770) while circuit blood flow drops (308 -> 291 mL/min, p = 0.014) and oxygen delivery DO2 drops (25.6 -> 23.4 mL/min/kg, p = 0.013) — relevant to U05/G3/T34 mechanical umbilical vulnerability.",
    "Per-animal / per-trial raw time series are not tabulated in the JATS XML (only arm-level summaries in Table 1; supplementary Table_1.DOCX is not redistributed here). No author contact, hemodynamic fit, clinical recommendation, or biological gate movement is made.",
]

_NUM = r"[0-9]+(?:\.[0-9]+)?"


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _parse_signed(literal: str) -> float:
    clean = literal.strip().replace("\u2212", "-")
    val = float(clean)
    if not math.isfinite(val):
        raise InputError(f"Nonfinite numeric statistic: {literal!r}")
    return val


def _parse_p(literal: str) -> tuple[float | None, bool]:
    clean = literal.strip()
    if clean.startswith("<"):
        return float(clean[1:]), True
    val = float(clean)
    if not math.isfinite(val):
        raise InputError(f"Nonfinite p-value: {literal!r}")
    return val, False


def _parse_mean_sem_bracket(literal: str) -> tuple[float, float, float, float]:
    match = re.fullmatch(
        rf"({_NUM})\s*\u00b1\s*({_NUM})\s*\[({_NUM})[\u2013-]({_NUM})\]",
        literal.strip(),
    )
    if not match:
        raise InputError(f"Unsupported Castaldi Table 1 literal: {literal!r}")
    mean_v, sem_v, lo_v, hi_v = (float(match.group(i)) for i in range(1, 5))
    if not all(math.isfinite(x) for x in (mean_v, sem_v, lo_v, hi_v)) or sem_v < 0.0 or lo_v > hi_v:
        raise InputError(f"Invalid summary numbers in literal: {literal!r}")
    return mean_v, sem_v, lo_v, hi_v


def _split_var_unit(label: str) -> tuple[str, str]:
    match = re.fullmatch(r"(.+?)\s*\(([^()]+)\)", label.strip())
    if not match:
        raise InputError(f"Cannot split variable and unit from {label!r}")
    return match.group(1).strip(), match.group(2).strip()


def _make_source() -> dict:
    return {
        "artifact_id": "castaldi2025-extend-cord-traction-jats",
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }


def extract_castaldi(raw: bytes) -> tuple[list[dict], list[dict], dict]:
    """Extract all 56 literal Table 1 cells, statistical checks, and validated candidate dataset."""
    if len(raw) != SOURCE_BYTES or len(raw) > MAX_XML_BYTES or sha256(raw) != SOURCE_SHA256:
        raise InputError("Castaldi source size/hash differs from the inspected PMC12696492 revision")
    root = ET.fromstring(raw)
    t1 = root.find(".//table-wrap[@id='tab1']")
    if t1 is None:
        raise InputError("Expected Castaldi Table 1 (tab1) missing from JATS XML")

    thead = [[_text(c) for c in tr] for tr in t1.findall("./table/thead/tr")]
    if thead != EXPECTED_THEAD:
        raise InputError(f"Castaldi Table 1 header differs from inspected revision: {thead!r}")

    full_text = _text(root)
    for phrase in (
        "Twenty-nine experiments were performed on three fetal lambs",
        "one animal would be necessary",
        "mean \u00b1 S.E.M., and confidence interval 95%",
    ):
        if phrase not in full_text:
            raise InputError(f"Expected Castaldi qualification phrase missing: {phrase!r}")

    tbody = [[_text(c) for c in tr] for tr in t1.findall("./table/tbody/tr")]
    if len(tbody) != 8:
        raise InputError(f"Expected 8 data rows in Castaldi Table 1, got {len(tbody)}")

    source = _make_source()
    cells: list[dict] = []
    stat_checks: list[dict] = []
    observations: list[dict] = []
    measurement_pairs: list[dict] = []

    for row_idx, row in enumerate(tbody, 1):
        if len(row) != 7:
            raise InputError(f"Castaldi Table 1 row {row_idx} does not have 7 cells")
        stratum = "ans_mature" if row_idx <= 4 else "ans_immature"
        stratum_label = "ANS-mature (>110 dGA; 24 trials)" if stratum == "ans_mature" else "ANS-immature (<110 dGA; 5 trials)"
        n_trials = 24 if stratum == "ans_mature" else 5
        ga_start, ga_end = (110, 145) if stratum == "ans_mature" else (90, 110)

        var_lit, beg_lit, peak_lit, t_lit, tp_lit, f_lit, fp_lit = row
        var_name, unit = _split_var_unit(var_lit)
        var_slug = var_name.lower().replace("\u2082", "2")
        base_loc = f"Table 1 (tab1), tbody row {row_idx} ({stratum_label}: {var_lit})"

        for col_idx, (col_name, literal) in enumerate(zip(COL_HEADERS, row), 1):
            cells.append({
                "record_id": f"castaldi2025-t1-r{row_idx:02d}-c{col_idx:02d}",
                "table_id": "tab1",
                "stratum": stratum,
                "tbody_row": row_idx,
                "column_index": col_idx,
                "column_name": col_name,
                "source_variable_literal": var_lit,
                "source_value_literal": literal,
                "source_locator": f"{base_loc}, col {col_idx} ({col_name})",
            })

        b_mean, b_sem, b_lo, b_hi = _parse_mean_sem_bracket(beg_lit)
        p_mean, p_sem, p_lo, p_hi = _parse_mean_sem_bracket(peak_lit)
        t_val = _parse_signed(t_lit)
        f_val = _parse_signed(f_lit)
        tp_val, tp_lt = _parse_p(tp_lit)
        fp_val, fp_lt = _parse_p(fp_lit)

        t_sq = t_val * t_val
        t_sq_minus_f = t_sq - f_val
        p_ratio_mismatch = (
            not tp_lt and not fp_lt and tp_val is not None and fp_val is not None
            and abs(tp_val - fp_val) > 1e-6
        )
        b_asym = abs((b_mean - b_lo) - (b_hi - b_mean))
        p_asym = abs((p_mean - p_lo) - (p_hi - p_mean))
        b_hw_sem = ((b_hi - b_lo) / 2.0) / b_sem if b_sem > 0 else 0.0
        p_hw_sem = ((p_hi - p_lo) / 2.0) / p_sem if p_sem > 0 else 0.0

        stat_checks.append({
            "stratum": stratum,
            "variable": var_slug,
            "unit": unit,
            "reported_trials_n": n_trials,
            "beginning_mean": b_mean,
            "beginning_sem": b_sem,
            "beginning_bracket_lo": b_lo,
            "beginning_bracket_hi": b_hi,
            "beginning_asymmetry": round(b_asym, 4),
            "beginning_halfwidth_over_sem": round(b_hw_sem, 3),
            "peak_mean": p_mean,
            "peak_sem": p_sem,
            "peak_bracket_lo": p_lo,
            "peak_bracket_hi": p_hi,
            "peak_asymmetry": round(p_asym, 4),
            "peak_halfwidth_over_sem": round(p_hw_sem, 3),
            "delta_peak_minus_beginning": round(p_mean - b_mean, 4),
            "t_stat": t_val,
            "t_squared": round(t_sq, 4),
            "printed_anova_stat": f_val,
            "t_squared_minus_anova": round(t_sq_minus_f, 4),
            "t_test_p_literal": tp_lit,
            "anova_p_literal": fp_lit,
            "p_value_discrepancy_flagged": p_ratio_mismatch,
            "t_sq_vs_anova_large_gap": abs(t_sq_minus_f) > 0.05,
            "bracket_incompatible_with_symmetric_95ci": (
                b_asym > 0.1 * b_sem or p_asym > 0.1 * p_sem or b_hw_sem > 3.5 or p_hw_sem > 3.5
            ),
        })

        beg_id = f"castaldi2025-{stratum}-{var_slug}-beginning"
        peak_id = f"castaldi2025-{stratum}-{var_slug}-peak"
        for rec_id, phase, mean_v, sem_v, lit in (
            (beg_id, "beginning", b_mean, b_sem, beg_lit),
            (peak_id, "peak_fhr", p_mean, p_sem, peak_lit),
        ):
            observations.append({
                "schema_version": 1,
                "record_id": rec_id,
                "evidence_status": "author_reported_summary",
                "species": "ovine",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": f"CHOP EXTEND fetal lamb umbilical cord traction ({stratum_label})",
                    "start": ga_start,
                    "end": ga_end,
                    "time_unit": "gestational days",
                    "stage_source_artifact_id": source["artifact_id"],
                },
                "model_system": {
                    "kind": "intact_organism",
                    "label": f"Castaldi 2025 CHOP EXTEND ovine artificial-womb cohort ({stratum_label}; N=3 lambs total)",
                },
                "assay": {
                    "name": f"EXTEND circuit telemetry during umbilical cord traction ({var_lit}, Table 1)",
                    "endpoint": var_slug,
                    "unit": unit,
                    "measurement_role": "function",
                    "functional_evidence_class": "direct_function_measurement",
                },
                "independent_unit": {
                    "kind": "not_reported",
                    "id": None,
                    "parent_id": None,
                    "hierarchy_note": (
                        f"Table 1 pools {n_trials} repeated traction trials across only N = 3 total EXTEND "
                        "fetal lambs without per-lamb clustering or individual animal IDs."
                    ),
                },
                "observation": {
                    "value": mean_v,
                    "measurement_time": None,
                    "measurement_time_unit": f"cord traction phase: {phase}",
                    "comparator_id": None if phase == "beginning" else beg_id,
                    "replicate_role": "summary_only",
                    "summary_statistic": {
                        "kind": "reported_plus_minus",
                        "estimate": mean_v,
                        "plus_minus": sem_v,
                        "plus_minus_type": "standard_error",
                        "reported_sample_size": n_trials,
                        "sample_size_scope": (
                            f"{n_trials} repeated cord-traction experiments within N = 3 total fetal lambs "
                            "(trial-level count, NOT independent animals)."
                        ),
                        "sample_size_source_locator": "Abstract (Population or sample) and Table 1 Footnotes b-c",
                        "source_literal": lit,
                    },
                    "measurement_conditions": [
                        {"name": "maturation_stratum", "value": stratum, "unit": "", "source_locator": base_loc},
                        {"name": "traction_phase", "value": phase, "unit": "", "source_locator": base_loc},
                        {"name": "printed_t_test_p", "value": tp_lit, "unit": "", "source_locator": f"{base_loc}, col 5"},
                        {"name": "printed_anova_p", "value": fp_lit, "unit": "", "source_locator": f"{base_loc}, col 7"},
                    ],
                },
                "source": dict(source),
                "source_locator": f"{base_loc}, {'col 2 (beginning)' if phase == 'beginning' else 'col 3 (peak FHR)'}",
                "limitations": list(LIMITS),
            })

        measurement_pairs.append({
            "pair_id": f"castaldi2025-{stratum}-{var_slug}-before-after",
            "pair_type": "before_after",
            "linkage_basis": "source_explicit",
            "source_artifact_id": source["artifact_id"],
            "members": [
                {"record_id": beg_id, "role": "beginning"},
                {"record_id": peak_id, "role": "peak_fhr"},
            ],
            "source_locator": base_loc,
            "note": (
                f"Arm-level beginning-vs-peak traction summary pair for {var_lit} in {stratum_label} "
                "(pooled over repeated trials across N = 3 lambs; no individual lamb IDs)."
            ),
        })

    cohort_coverage = [
        {
            "coverage_id": "castaldi2025-extend-traction-trials-vs-animals",
            "source_artifact_id": source["artifact_id"],
            "population_frame": "CHOP EXTEND artificial-womb fetal lambs undergoing controlled umbilical cord traction experiments.",
            "counted_entity_kind": "assay_event",
            "counted_entity_label": "Repeated umbilical cord traction experiments across N = 3 fetal lambs",
            "group_label_status": "reported",
            "reported_group_label": "29 traction experiments on 3 EXTEND lambs (24 ANS-mature >110 dGA; 5 ANS-immature <110 dGA)",
            "endpoint_label": "FHR, MACP, circuit blood flow, and oxygen delivery response to umbilical cord traction",
            "measurement_window": "Beginning to peak FHR during controlled umbilical cord traction on EXTEND",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 29,
                "value_status": "reported",
                "reported_label": "Twenty-nine experiments performed on three fetal lambs",
                "source_locator": "Abstract (Population or sample)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Strata split at 110 days gestational age: ANS-immature (<110 dGA) vs ANS-mature (>110 dGA).",
            "selection_definition_source_locator": "Abstract and Table 1 Footnote b",
            "selection_statements": [
                {
                    "text": "29 repeated trials were performed across only N = 3 fetal lambs; exact trials-per-lamb breakdown is not tabulated in Table 1.",
                    "source_locator": "Abstract and Materials & Methods 2.3",
                },
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 24,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "ANS-mature traction experiments (>110 dGA)",
                    "source_locator": "Abstract (Population or sample)",
                    "note": "Repeated trials pooled across the N = 3 fetal lamb cohort; unclustered p-values.",
                },
                {
                    "category": "assessed",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "ANS-immature traction experiments (<110 dGA)",
                    "source_locator": "Abstract (Population or sample)",
                    "note": "No FHR surge, but significant drops in circuit FLOW (308->291 mL/min) and DO2 (25.6->23.4 mL/min/kg).",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "castaldi2025-extend-cord-traction-table1-candidate",
        "title": "Castaldi, Davey, Flake et al. (2025, PMC12696492) CHOP EXTEND cord-traction Table 1 audit (candidate)",
        "source_revision": {
            "revision_id": "castaldi2025-pmc12696492-jats-2026-12-06",
            "citation": (
                "Castaldi MA, Castaldi SG, Mosquera MS, Hwang G, Heffelfinger M, Weilerstein A, "
                "Davey MG, Flake AW (2025), Frontiers in Medicine (2025-11-04). "
                "DOI 10.3389/fmed.2025.1667607; PMID 41393128; PMC12696492."
            ),
            "source_kind": "peer_reviewed_animal",
            "source_url": ARTICLE_URL,
            "review_status": "candidate",
            "reviewer": "",
            "reviewed_on": None,
            "review_note": "",
        },
        "artifacts": [{**source, "local_path": SOURCE_PATH}],
        "cohort_coverage": cohort_coverage,
        "measurement_pairs": measurement_pairs,
        "transitions": [],
        "observations": observations,
        "limitations": list(LIMITS),
    }
    validate_dataset(dataset)
    return cells, stat_checks, dataset


def audit_castaldi_source(source_path: Path, output: Path) -> dict:
    """Audit locally pinned PMC12696492 XML and publish a strict receipt-backed bundle."""
    path = Path(source_path)
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file():
        raise InputError(f"Castaldi XML source must be a regular non-symlink file: {path}")
    with path.open("rb") as stream:
        raw = stream.read(MAX_XML_BYTES + 1)
    cells, stat_checks, dataset = extract_castaldi(raw)

    report = {
        "schema_version": 1,
        "review_status": "candidate",
        "human_review": "pending",
        "author_contacted": False,
        "model_calibration_performed": False,
        "biological_validation_claim": False,
        "source": {
            "citation": (
                "Castaldi MA, Castaldi SG, Mosquera MS, Hwang G, Heffelfinger M, Weilerstein A, "
                "Davey MG, Flake AW. Fetal heart and surroundings: umbilical cord traction triggers "
                "sympathetic heart rate surge in fetal lambs in the artificial womb. Frontiers in Medicine. 2025-11-04."
            ),
            "doi": "10.3389/fmed.2025.1667607",
            "pmid": "41393128",
            "pmcid": "PMC12696492",
            "article_url": ARTICLE_URL,
            "source_url": SOURCE_URL,
            "license": LICENSE_NOTE,
            "sha256": SOURCE_SHA256,
            "size_bytes": len(raw),
        },
        "counts": {
            "fetal_lambs_n": 3,
            "total_traction_experiments": 29,
            "ans_mature_experiments": 24,
            "ans_immature_experiments": 5,
            "table1_literal_cells": len(cells),
            "validated_observations": len(dataset["observations"]),
            "validated_measurement_pairs": len(dataset["measurement_pairs"]),
            "cohort_coverage_records": len(dataset["cohort_coverage"]),
            "rows_with_p_value_discrepancy": sum(1 for r in stat_checks if r["p_value_discrepancy_flagged"]),
            "rows_with_t_sq_vs_anova_gap": sum(1 for r in stat_checks if r["t_sq_vs_anova_large_gap"]),
            "rows_with_bracket_incompatible_with_95ci": sum(
                1 for r in stat_checks if r["bracket_incompatible_with_symmetric_95ci"]
            ),
        },
        "forensic_findings": {
            "pseudoreplication": "29 trials pooled across only N = 3 fetal lambs with unclustered t-test/ANOVA.",
            "anova_header_misprint_t_instead_of_f": True,
            "macp_exact_2x_p_mismatch": "ANS-mature MACP prints t=-2.797 (t^2=7.823 vs F=7.825) with t-test p=0.007 vs ANOVA p=0.014.",
            "fhr_t_sq_vs_anova_mismatch": "ANS-mature FHR prints t=-8.252 (t^2=68.10) vs ANOVA=47.963.",
            "asymmetric_brackets_mislabeled_as_95ci": True,
            "ans_immature_uncompensated_flow_do2_drop": {
                "fhr_bpm": "173 -> 174 (p=0.770)",
                "flow_ml_min": "308 -> 291 (p=0.014)",
                "do2_ml_min_kg": "25.6 -> 23.4 (p=0.013)",
            },
        },
        "statistical_checks": stat_checks,
        "limits": list(LIMITS),
    }

    lines = [
        "# Castaldi, Davey, Flake et al. (2025, PMC12696492) CHOP EXTEND cord-traction Table 1 audit",
        "",
        "AI-assisted forensic extraction; **human source review pending**. No author contacted. "
        "Primary article declares CC BY 4.0; raw JATS XML is verified locally without Git redistribution.",
        "",
        f"Source: [Castaldi et al., Frontiers in Medicine 2025]({ARTICLE_URL}) (`PMC12696492`, PMID `41393128`).",
        "",
        "- **Cohort vs trial pseudoreplication:** `29` repeated traction experiments across only **`N = 3`** EXTEND fetal lambs (`24` ANS-mature `>110 dGA`; `5` ANS-immature `<110 dGA`).",
        "- **Four forensic catches in Table 1 (`56` literal cells):** (1) unclustered tests over `N = 3` lambs; (2) asymmetric `[min-max]`-scale intervals (`4-9x SEM`) mislabeled as `95% CI`; (3) ANS-mature `MACP` `t-test p = 0.007` vs `ANOVA p = 0.014` (exact 2x mismatch at `t^2 = 7.823 ≈ F = 7.825`) plus `FHR` `t^2 = 68.10` vs `ANOVA 47.963`; (4) ANOVA statistic subheader misprinted as `(t)` instead of `(F)`.",
        "",
        "## Table 1 statistical reconciliation (8 rows, 56 literal cells)",
        "",
        "| Stratum | Variable (unit) | Beginning | Peak FHR | Delta | `t` | `t^2` | Printed ANOVA (`(t)`) | `t-test p` | `ANOVA p` | Flags |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |",
    ]
    for r in stat_checks:
        flags = []
        if r["p_value_discrepancy_flagged"]:
            flags.append("2x_p_mismatch")
        if r["t_sq_vs_anova_large_gap"]:
            flags.append("t_sq_ne_anova")
        if r["bracket_incompatible_with_symmetric_95ci"]:
            flags.append("non_95ci_bracket")
        lines.append(
            f"| {r['stratum']} | {r['variable']} ({r['unit']}) | "
            f"{r['beginning_mean']} ± {r['beginning_sem']} [{r['beginning_bracket_lo']}-{r['beginning_bracket_hi']}] | "
            f"{r['peak_mean']} ± {r['peak_sem']} [{r['peak_bracket_lo']}-{r['peak_bracket_hi']}] | "
            f"{r['delta_peak_minus_beginning']:+.2f} | {r['t_stat']} | {r['t_squared']} | "
            f"{r['printed_anova_stat']} | {r['t_test_p_literal']} | {r['anova_p_literal']} | "
            f"{','.join(flags) or 'none'} |"
        )
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in LIMITS)

    metadata = {
        "source_sha256": SOURCE_SHA256,
        "source_review_status": "candidate",
        "n_endpoints": len(cells),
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
        "table1_source_cells.csv": csv_bytes(list(cells[0]), cells),
        "table1_statistical_checks.csv": csv_bytes(list(stat_checks[0]), stat_checks),
        "castaldi_audit_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-castaldi-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        output, kind="published_endpoint_source_audit", input_raw=raw,
        files=files, metadata=metadata,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    audit_castaldi_source(arguments.source, arguments.out)
