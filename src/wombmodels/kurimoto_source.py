"""Offline forensic source-cell audit for Kurimoto et al. (2025, PMC12571632).

Extracts all 268 literal cells across Table 1 (224 cells: 4 thead + 220 tbody)
and Table 2 (44 cells: 4 thead + 40 tbody) from the locally pinned NCBI EFetch
JATS XML of the single-center 22-23 week periviable NICU survival determinants
cohort study (Frontiers in Pediatrics 2025;13:1673565; DOI
10.3389/fped.2025.1673565; PMID 41181175; PMC12571632; CC BY 4.0).

Raw third-party XML files remain strictly inside gitignored ``artifacts/`` and
are never redistributed in Git.
"""
from __future__ import annotations

import math
import re
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset
from .villanueva_source import fisher_exact_two_tailed_2x2

SOURCE_PATH = str(
    PurePosixPath("artifacts", "kurimoto-2025-periviable-survival-2026-12-08", "PMC12571632.efetch.xml")
)
SOURCE_SHA256 = "74a485c938afb524c17ef581ee89ced8c2cdfc5cae18acf61878d1790b012028"
SOURCE_BYTES = 88_949
MAX_XML_BYTES = 2_000_000

ARTICLE_URL = "https://doi.org/10.3389/fped.2025.1673565"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC12571632&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw XML verified locally without Git redistribution"
)

CITATION = (
    "Kurimoto T, Tokuhisa T, Kibe M, Ohashi H, Hirakawa E, Maeda T, Kamitomo M. "
    "Determinants of survival in extremely preterm infants born at 22-23 weeks: a retrospective cohort study. "
    "Frontiers in Pediatrics. 2025;13:1673565. DOI 10.3389/fped.2025.1673565; PMID 41181175; PMC12571632."
)

LIMITS = [
    "Single-center retrospective Japanese NICU cohort (2006-2023; 187 analyzed, 2 excluded for critical pulmonary stenosis or tetralogy of Fallot -> 185 included: 121 survivors, 64 deaths); 100% (185/185) were intubated in the delivery room for RDS, reflecting an actively resuscitated NICU denominator rather than all live births.",
    "Paradoxical gestational-age survival parity: 22-week survival (38/57 = 66.7%) slightly exceeds 23-week survival (83/128 = 64.8%, Fisher exact p = 0.867), reflecting active-resuscitation selection rather than absence of gestational-age risk.",
    "Table 1 fetal presentation counts omit 11/185 (5.9%) infants (Cephalic + Breech sum to 116/121 = 95.9% in survivors and 58/64 = 90.6% in deaths), and NRFS exact two-tailed Fisher p = 0.5773 (25/121 vs 16/64) diverges from reported p = 0.67 (+0.093).",
    "Table 2 multivariable logistic regression enters 10 predictors on 64 deaths (EPV = 6.4 < 10 heuristic, yielding ultra-wide CIs such as NEC OR 18.9 [3.63-98.77]), mixes baseline delivery predictors with post-birth NICU complications while omitting birth weight (p = 0.0001 in Table 1), and lists Apgar 5-min OR = 1.3 (95% CI 0.99-1.60, p = 0.052) with no directionality label despite higher Table 1 Apgar in survivors (CI geometric mean 1.26 vs reported 1.3).",
    "Editorial/precision inconsistencies in XML: 'Ritdrine' typo for Ritodrine, Methods labels cohort birth-weight IQR (475-601 g) as 'range' even though mortality Q1 is 435 g and survival Q3 is 621 g, and Discussion prints unrounded ORs/p-values (FIP 4.14 p=0.027, Cesarean 0.32, SGA p=0.0046, IVH p=0.0072) versus 1-decimal Table 2 values.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _read_pinned_file(path: Path, *, label: str, expected_bytes: int, expected_sha256: str, limit: int) -> bytes:
    if not path.exists():
        raise InputError(f"{label} does not exist: {path}")
    if path.is_symlink():
        raise InputError(f"{label} must not be a symlink: {path}")
    if not path.is_file():
        raise InputError(f"{label} is not a regular file: {path}")
    size = path.stat().st_size
    if size > limit:
        raise InputError(f"{label} exceeds {limit} bytes: {size}")
    raw = path.read_bytes()
    digest = sha256(raw)
    if len(raw) != expected_bytes or digest != expected_sha256:
        raise InputError(
            f"{label} does not match pinned revision "
            f"(expected {expected_bytes} bytes / {expected_sha256}, got {len(raw)} bytes / {digest})"
        )
    return raw


def _parse_count_pct(cell: str) -> tuple[int, float]:
    if cell == "0":
        return 0, 0.0
    match = re.fullmatch(r"(\d+)\s*\(([\d.]+)\)", cell)
    if not match:
        raise InputError(f"Expected count (pct) cell, got {cell!r}")
    return int(match.group(1)), float(match.group(2))


def audit_kurimoto_source(source_xml: Path, out_dir: Path) -> dict:
    """Audit pinned PMC12571632 JATS XML (Tables 1-2, 268 literal cells) offline."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    raw = _read_pinned_file(
        Path(source_xml),
        label="Kurimoto 2025 source XML",
        expected_bytes=SOURCE_BYTES,
        expected_sha256=SOURCE_SHA256,
        limit=MAX_XML_BYTES,
    )
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC12571632 XML: {exc}") from None

    tw1 = root.find('.//table-wrap[@id="T1"]')
    tw2 = root.find('.//table-wrap[@id="T2"]')
    if tw1 is None or tw2 is None:
        raise InputError("Expected T1 and T2 missing from PMC12571632 XML")

    all_cells: list[dict] = []
    counts_by_table = {}
    parsed_tables = {}
    for tid, tlabel, tw in (("T1", "Table 1", tw1), ("T2", "Table 2", tw2)):
        head = [[_text(c) for c in tr] for tr in tw.findall(".//thead/tr")]
        body = [[_text(c) for c in tr] for tr in tw.findall(".//tbody/tr")]
        parsed_tables[tid] = (head, body)
        nh = sum(len(r) for r in head)
        nb = sum(len(r) for r in body)
        counts_by_table[tid] = {"thead": nh, "tbody": nb, "total": nh + nb}
        for section, rows in (("thead", head), ("tbody", body)):
            for r_idx, row in enumerate(rows, start=1):
                for c_idx, val in enumerate(row, start=1):
                    all_cells.append({
                        "table_id": tid,
                        "table_label": tlabel,
                        "section": section,
                        "row_index": r_idx,
                        "col_index": c_idx,
                        "value": val,
                    })

    total_thead = sum(v["thead"] for v in counts_by_table.values())
    total_tbody = sum(v["tbody"] for v in counts_by_table.values())
    total_cells = len(all_cells)
    if (total_thead, total_tbody, total_cells) != (8, 260, 268):
        raise InputError(f"Unexpected PMC12571632 Table 1-2 layout: {(total_thead, total_tbody, total_cells)}")

    t1_map = {row[0]: row for row in parsed_tables["T1"][1]}
    n_surv, pct_surv = _parse_count_pct(t1_map["Variables"][1])
    n_mort, pct_mort = _parse_count_pct(t1_map["Variables"][2])
    n_total = n_surv + n_mort

    ga22_surv, _ = _parse_count_pct(t1_map["Gestational age (22 GW)"][1])
    ga22_mort, _ = _parse_count_pct(t1_map["Gestational age (22 GW)"][2])
    ga22_total = ga22_surv + ga22_mort
    ga23_surv = n_surv - ga22_surv
    ga23_mort = n_mort - ga22_mort
    ga23_total = ga23_surv + ga23_mort
    ga22_survival_pct = round(100.0 * ga22_surv / ga22_total, 2)
    ga23_survival_pct = round(100.0 * ga23_surv / ga23_total, 2)
    ga22_vs_23_fisher_p = round(fisher_exact_two_tailed_2x2(ga22_surv, ga22_mort, ga23_surv, ga23_mort), 4)

    ceph_surv, _ = _parse_count_pct(t1_map["Cephalic presentation"][1])
    ceph_mort, _ = _parse_count_pct(t1_map["Cephalic presentation"][2])
    breech_surv, _ = _parse_count_pct(t1_map["Breech presentation"][1])
    breech_mort, _ = _parse_count_pct(t1_map["Breech presentation"][2])
    pres_missing_surv = n_surv - (ceph_surv + breech_surv)
    pres_missing_mort = n_mort - (ceph_mort + breech_mort)
    pres_missing_total = pres_missing_surv + pres_missing_mort

    nrfs_surv, _ = _parse_count_pct(t1_map["NRFS"][1])
    nrfs_mort, _ = _parse_count_pct(t1_map["NRFS"][2])
    nrfs_reported_p = float(t1_map["NRFS"][3])
    nrfs_exact_fisher_p = round(
        fisher_exact_two_tailed_2x2(nrfs_surv, n_surv - nrfs_surv, nrfs_mort, n_mort - nrfs_mort), 4
    )

    rds_surv, _ = _parse_count_pct(t1_map["RDS"][1])
    rds_mort, _ = _parse_count_pct(t1_map["RDS"][2])
    ritdrine_typo_present = "Ritdrine" in t1_map

    # Parse Table 2 logistic regression rows
    t2_rows = []
    for row in parsed_tables["T2"][1]:
        or_val = float(row[1])
        lo_str, hi_str = row[2].replace("\u2013", "-").split("-")
        ci_lo, ci_hi = float(lo_str), float(hi_str)
        geom = math.sqrt(ci_lo * ci_hi)
        se = (math.log(ci_hi) - math.log(ci_lo)) / (2.0 * 1.959963984540054)
        z = math.log(or_val) / se
        p_wald = math.erfc(abs(z) / math.sqrt(2.0))
        t2_rows.append({
            "variable": row[0],
            "reported_or": or_val,
            "ci_low": ci_lo,
            "ci_high": ci_hi,
            "ci_width_ratio": round(ci_hi / ci_lo, 2),
            "ci_geom_mean": round(geom, 4),
            "or_minus_geom": round(or_val - geom, 4),
            "reported_p": row[3],
            "wald_p_from_reported_or": round(p_wald, 4),
        })

    n_predictors = len(t2_rows)
    epv = round(n_mort / n_predictors, 2)
    apgar_row = next(r for r in t2_rows if "Apgar" in r["variable"])
    nec_row = next(r for r in t2_rows if r["variable"] == "NEC")
    sga_surv, _ = _parse_count_pct(t1_map["SGA"][1])
    sga_mort, _ = _parse_count_pct(t1_map["SGA"][2])

    full_text = _text(root)
    initial_187_present = "analyzed data from 187 infants" in full_text
    bw_iqr_mislabeled_as_range = "median birth weight of the cohort was 547 g (range: 475–601 g)" in full_text
    discussion_precision_diff = "OR: 4.14, 95% CI: 1.17–14.60, p = 0.027" in full_text

    forensic_checks = [
        {
            "check_id": "cohort_187_to_185_active_resuscitation_and_22wk_vs_23wk_parity",
            "status": "selection_denominator_and_ga_parity",
            "detail": (
                f"Methods states 187 analyzed (present={initial_187_present}) minus 2 cardiac exclusions -> {n_total} included "
                f"({n_surv} survivors [{pct_surv}%], {n_mort} deaths [{pct_mort}%]), with {rds_surv + rds_mort}/{n_total} (100%) RDS/intubated; "
                f"22-wk survival ({ga22_surv}/{ga22_total} = {ga22_survival_pct:.2f}%) exceeds 23-wk survival ({ga23_surv}/{ga23_total} = {ga23_survival_pct:.2f}%, Fisher p={ga22_vs_23_fisher_p})."
            ),
        },
        {
            "check_id": "table1_presentation_missing_11_infants_and_nrfs_fisher_p_discrepancy",
            "status": "denominator_gap_and_pvalue_discrepancy",
            "detail": (
                f"Cephalic + Breech sum to {ceph_surv + breech_surv}/{n_surv} (missing {pres_missing_surv}) in survivors and "
                f"{ceph_mort + breech_mort}/{n_mort} (missing {pres_missing_mort}) in deaths ({pres_missing_total}/{n_total} = {100*pres_missing_total/n_total:.1f}% unaccounted); "
                f"NRFS ({nrfs_surv}/{n_surv} vs {nrfs_mort}/{n_mort}) has exact two-tailed Fisher p={nrfs_exact_fisher_p} vs reported p={nrfs_reported_p}."
            ),
        },
        {
            "check_id": "table2_apgar_5min_or_direction_and_wald_inconsistency",
            "status": "unlabeled_direction_and_ci_asymmetry",
            "detail": (
                f"Table 1 shows higher 5-min Apgar in survivors (6 [5-7] vs 6 [4-7], p=0.007), yet Table 2 mortality model lists "
                f"Apgar 5-min OR={apgar_row['reported_or']} (95% CI {apgar_row['ci_low']}-{apgar_row['ci_high']}, reported p={apgar_row['reported_p']}) "
                f"with no directionality label; CI geometric mean is {apgar_row['ci_geom_mean']:.4f} (diff {apgar_row['or_minus_geom']:+.4f}, Wald p from 1.3 = {apgar_row['wald_p_from_reported_or']})."
            ),
        },
        {
            "check_id": "table2_low_epv_6p4_extreme_ci_widths_and_mediator_mixing",
            "status": "underpowered_multivariable_model",
            "detail": (
                f"{n_predictors} predictors fitted on {n_mort} mortality events gives EPV={epv} (<10 heuristic), producing extreme CI widths "
                f"(NEC OR={nec_row['reported_or']} [{nec_row['ci_low']}-{nec_row['ci_high']}], {nec_row['ci_width_ratio']}x ratio), "
                f"mixing baseline predictors with post-birth NICU complications while omitting birth weight (Table 1 p=0.0001)."
            ),
        },
        {
            "check_id": "xml_editorial_and_iqr_range_mislabeling",
            "status": "verified_reporting_defects",
            "detail": (
                f"Table 1 misspells Ritodrine as 'Ritdrine' (present={ritdrine_typo_present}); Methods labels birth-weight IQR 475-601 g "
                f"as 'range' despite group quartiles spanning 435-621 g (present={bw_iqr_mislabeled_as_range}); Discussion prints unrounded "
                f"FIP OR=4.14 p=0.027 vs Table 2 4.1 p=0.03 (present={discussion_precision_diff})."
            ),
        },
    ]

    art_id = "kurimoto2025-pmc12571632-efetch-xml"
    base_src = {
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-08",
    }

    observations = [
        {
            "schema_version": 1,
            "record_id": "kurimoto2025.cohort.survival_22_23wk_pct",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "transition_to_neonatal",
            "developmental_interval": {
                "label": "Actively resuscitated 22-23 wk extremely preterm human NICU cohort (2006-2023)",
                "time_unit": "weeks_gestation",
                "start": 22.0,
                "end": 23.9,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "intact_organism",
                "label": "Human extremely preterm infants (22-23 wk GA, single Japanese tertiary NICU, N = 185)",
                "laboratory_id": "Kagoshima City Hospital Perinatal Medical Center",
            },
            "assay": {
                "name": "Kurimoto 2025 Table 1 survival-to-discharge baseline",
                "endpoint": "survival_percentage_22_23wk",
                "unit": "percent",
                "measurement_role": "viability",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "kurimoto2025:cohort_185",
                "parent_id": None,
                "hierarchy_note": "185 actively resuscitated 22-23 wk infants (121 survivors, 64 deaths; 2 congenital heart exclusions from 187).",
            },
            "observation": {
                "value": float(pct_surv),
                "measurement_time": 23.0,
                "measurement_time_unit": "weeks_gestation",
                "comparator_id": None,
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": "Table 1, row 1 (121/185 = 65.4%)",
            "limitations": [
                "Single-center actively resuscitated NICU denominator (100% delivery-room intubated); excludes delivery-room non-resuscitated births and 2 congenital cardiac anomalies."
            ],
        },
        {
            "schema_version": 1,
            "record_id": "kurimoto2025.ga22.survival_pct",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "transition_to_neonatal",
            "developmental_interval": {
                "label": "22-week subgroup (n = 57)",
                "time_unit": "weeks_gestation",
                "start": 22.0,
                "end": 22.9,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "intact_organism",
                "label": "Human 22-wk GA subgroup (38 survived, 19 died)",
                "laboratory_id": "Kagoshima City Hospital Perinatal Medical Center",
            },
            "assay": {
                "name": "Kurimoto 2025 Table 1 22-week survival rate",
                "endpoint": "survival_percentage_22wk",
                "unit": "percent",
                "measurement_role": "viability",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "kurimoto2025:ga22_57",
                "parent_id": "kurimoto2025:cohort_185",
                "hierarchy_note": "57 infants born at 22 weeks (38 survivors, 19 deaths).",
            },
            "observation": {
                "value": float(ga22_survival_pct),
                "measurement_time": 22.0,
                "measurement_time_unit": "weeks_gestation",
                "comparator_id": None,
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": "Table 1, row 2 (38 vs 19)",
            "limitations": ["22-week survival (66.7%) exceeds 23-week survival (64.8%), reflecting resuscitation selection."],
        },
        {
            "schema_version": 1,
            "record_id": "kurimoto2025.ga23.survival_pct",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "transition_to_neonatal",
            "developmental_interval": {
                "label": "23-week subgroup (n = 128)",
                "time_unit": "weeks_gestation",
                "start": 23.0,
                "end": 23.9,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "intact_organism",
                "label": "Human 23-wk GA subgroup (83 survived, 45 died)",
                "laboratory_id": "Kagoshima City Hospital Perinatal Medical Center",
            },
            "assay": {
                "name": "Kurimoto 2025 Table 1 23-week survival rate",
                "endpoint": "survival_percentage_23wk",
                "unit": "percent",
                "measurement_role": "viability",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "kurimoto2025:ga23_128",
                "parent_id": "kurimoto2025:cohort_185",
                "hierarchy_note": "128 infants born at 23 weeks (83 survivors, 45 deaths).",
            },
            "observation": {
                "value": float(ga23_survival_pct),
                "measurement_time": 23.0,
                "measurement_time_unit": "weeks_gestation",
                "comparator_id": None,
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": "Table 1, rows 1-2 (83 vs 45)",
            "limitations": ["Single-center 18-year retrospective NICU standard-of-care comparator; not artificial placenta data."],
        },
        {
            "schema_version": 1,
            "record_id": "kurimoto2025.sga.adjusted_mortality_or",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "transition_to_neonatal",
            "developmental_interval": {
                "label": "Multivariable logistic regression mortality predictor (22-23 wk, n = 185, 64 deaths)",
                "time_unit": "weeks_gestation",
                "start": 22.0,
                "end": 23.9,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "intact_organism",
                "label": f"Human 22-23 wk SGA subgroup ({sga_surv} survived, {sga_mort} died)",
                "laboratory_id": "Kagoshima City Hospital Perinatal Medical Center",
            },
            "assay": {
                "name": "Kurimoto 2025 Table 2 multivariable logistic regression",
                "endpoint": "sga_mortality_odds_ratio",
                "unit": "odds_ratio",
                "measurement_role": "adverse_effect",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "kurimoto2025:sga_23",
                "parent_id": "kurimoto2025:cohort_185",
                "hierarchy_note": "23 SGA infants (<=10th percentile) across 185 included infants (9 survivors, 14 deaths).",
            },
            "observation": {
                "value": float(t2_rows[0]["reported_or"]),
                "measurement_time": 23.0,
                "measurement_time_unit": "weeks_gestation",
                "comparator_id": None,
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": "Table 2, row 1 (OR 5.8, 95% CI 1.72-19.55, p = 0.005)",
            "limitations": ["10-predictor model on 64 deaths (EPV = 6.4); mixes baseline and post-birth mediators."],
        },
    ]

    cohort_coverage = [
        {
            "coverage_id": "kurimoto2025.cov.cohort_187_to_185",
            "source_artifact_id": art_id,
            "reported_group_label": "Extremely preterm 22-23 wk NICU infants (2006-2023)",
            "group_label_status": "reported",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "extremely preterm human infants (22-23 wk GA)",
            "endpoint_label": "Cohort inclusion after congenital cardiac exclusions",
            "population_frame": "187 infants born at 22-23 wk GA analyzed at a single Japanese tertiary care center (2006-2023).",
            "measurement_window": "Birth through NICU discharge/mortality (22-23 wk GA)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 187,
                "value_status": "reported",
                "reported_label": "187 infants born at 22-23 weeks analyzed in Methods",
                "source_locator": "Methods (Study design and population)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "2 infants with critical pulmonary stenosis or tetralogy of Fallot excluded; 185 included (121 survivors, 64 deaths).",
            "selection_definition_source_locator": "Methods & Table 1",
            "selection_statements": [
                {
                    "text": "This retrospective cohort study analyzed data from 187 infants born at 22-23 weeks of gestation at a tertiary care center between January 2006 and December 2023. Infants with critical pulmonary stenosis or tetralogy of Fallot were excluded. Of the included infants, 57 (30.8%) were born at 22 weeks, and 128 (69.2%) were born at 23 weeks of gestation.",
                    "source_locator": "Methods",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": n_total,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "185 included 22-23 wk infants (121 survivors, 64 deaths)",
                    "source_locator": "Table 1",
                },
                {
                    "category": "excluded",
                    "value": 2,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "2 infants excluded for critical pulmonary stenosis or tetralogy of Fallot",
                    "source_locator": "Methods",
                },
            ],
        },
        {
            "coverage_id": "kurimoto2025.cov.presentation_185_missing_11",
            "source_artifact_id": art_id,
            "reported_group_label": "Fetal presentation completeness in Table 1 (N = 185)",
            "group_label_status": "reported",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "included 22-23 wk infants with tabulated fetal presentation",
            "endpoint_label": "Cephalic vs Breech presentation accounting",
            "population_frame": "185 included 22-23 wk infants in Table 1.",
            "measurement_window": "Delivery presentation (22-23 wk GA)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": n_total,
                "value_status": "reported",
                "reported_label": "185 included infants in Table 1",
                "source_locator": "Table 1",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "174 infants tabulated as Cephalic (115) or Breech (59); 11 infants (5 survivors, 6 deaths) omitted from presentation rows.",
            "selection_definition_source_locator": "Table 1 (Cephalic & Breech presentation)",
            "selection_statements": [
                {
                    "text": "Table 1 reports Cephalic presentation 76 (62.8%) / 39 (60.9%) and Breech presentation 40 (33.1%) / 19 (29.7%), leaving 5/121 survivors and 6/64 deaths unaccounted.",
                    "source_locator": "Table 1",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": n_total - pres_missing_total,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "174 infants classified as Cephalic or Breech presentation",
                    "source_locator": "Table 1",
                },
                {
                    "category": "missing",
                    "value": pres_missing_total,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "11 infants (5 survivors, 6 deaths) without tabulated presentation in Table 1",
                    "source_locator": "Table 1",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "kurimoto-2025-periviable-survival-candidate",
        "title": "Kurimoto et al. (2025, PMC12571632) 22-23 wk periviable NICU survival determinants audit candidate",
        "source_revision": {
            "revision_id": "kurimoto-2025-pmc12571632-audit-2026-12-08",
            "citation": CITATION,
            "source_kind": "peer_reviewed_human_invivo",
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
                    "time_unit": "weeks_gestation",
                    "start": 22.0,
                    "end": 23.9,
                    "source_locator": "Table 1 & Table 2 (22-23 wk GA retrospective NICU cohort)",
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
        "source_id": "kurimoto_2025_pmc12571632",
        "doi": "10.3389/fped.2025.1673565",
        "pmid": "41181175",
        "pmcid": "PMC12571632",
        "license": LICENSE_NOTE,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {**counts_by_table, "thead_total": total_thead, "tbody_total": total_tbody, "total": total_cells},
        "recomputed_checks": {
            "cohort_initial_n": 187,
            "cohort_included_n": n_total,
            "n_survival": n_surv,
            "n_mortality": n_mort,
            "ga22_total": ga22_total,
            "ga22_survival_pct": ga22_survival_pct,
            "ga23_total": ga23_total,
            "ga23_survival_pct": ga23_survival_pct,
            "ga22_vs_23_fisher_p": ga22_vs_23_fisher_p,
            "rds_total_n": rds_surv + rds_mort,
            "presentation_missing_surv": pres_missing_surv,
            "presentation_missing_mort": pres_missing_mort,
            "presentation_missing_total": pres_missing_total,
            "nrfs_exact_fisher_p": nrfs_exact_fisher_p,
            "nrfs_reported_p": nrfs_reported_p,
            "table2_predictors_n": n_predictors,
            "table2_epv": epv,
            "apgar_5min_regression_check": apgar_row,
            "nec_regression_check": nec_row,
            "ritdrine_typo_present": ritdrine_typo_present,
            "bw_iqr_mislabeled_as_range": bw_iqr_mislabeled_as_range,
            "discussion_precision_diff": discussion_precision_diff,
            "table2_checks": t2_rows,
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
        "# Kurimoto et al. (2025, PMC12571632) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal Table 1–2 cells** ({total_tbody} tbody + {total_thead} thead), "
        f"{len(observations)} cohort-summary observations, and {len(cohort_coverage)} `cohort_coverage` frames.",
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
        "n_reported_unit_ids": n_total,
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
        "kurimoto_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-kurimoto-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned PMC12571632 JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
