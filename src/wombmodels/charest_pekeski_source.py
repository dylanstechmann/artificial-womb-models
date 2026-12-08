"""Offline forensic source-cell audit for Charest-Pekeski et al. (2022, PMC9356302).

Extracts all 183 literal cells across Table 1 (48 cells: 28 thead + 20 tbody)
and Table 2 (135 cells: 9 thead + 126 tbody) from the locally pinned NCBI
EFetch JATS XML of the preterm Yucatan miniature pig centrifugal-pump vs
pumpless artificial-placenta hemodynamic study (Frontiers in Physiology
2022;13:925772; DOI 10.3389/fphys.2022.925772; PMID 35941934; PMC9356302;
CC BY 4.0).

Raw third-party XML files remain strictly inside gitignored ``artifacts/`` and
are never redistributed in Git.
"""
from __future__ import annotations

import statistics
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "charest-pekeski-2022-ap-pig-hemodynamics-2026-12-08", "PMC9356302.efetch.xml")
)
SOURCE_SHA256 = "56beed7a888008c53471eff3dcbdc01bc22b2f98015bab9cb9e39e32c6805cae"
SOURCE_BYTES = 195_702
MAX_XML_BYTES = 2_000_000

ARTICLE_URL = "https://doi.org/10.3389/fphys.2022.925772"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC9356302&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw XML verified locally without Git redistribution"
)

CITATION = (
    "Charest-Pekeski AJ, Cho SKS, Aujla T, Sun L, Floh AA, McVey MJ, Sheta A, Estrada M, "
    "Crawford-Lean L, Foreman C, Mroczek D, Belik J, Saini BS, Lim JM, Moir OJ, Lee FT, "
    "Quinn M, Darby JRT, Seed M, Morrison JL, Haller C. "
    "Impact of the Addition of a Centrifugal Pump in a Preterm Miniature Pig Model of the Artificial Placenta. "
    "Frontiers in Physiology. 2022;13:925772. DOI 10.3389/fphys.2022.925772; PMID 35941934; PMC9356302."
)

LIMITS = [
    "Preterm Yucatan miniature pig (Sus scrofa) non-randomized historical comparison (2022 pumped AP n = 13 vs 2021 pumpless AP n = 12) with baseline GA (p = 0.04) and body-weight (p < 0.0001) confounding; 0/13 pumped animals achieved planned long-term survival or postnatal transition.",
    "Table 1 vs Table 2 baseline weight range contradiction: Table 1 prints pumped maintained body weight as '616 +/- 139 (390-890)', whereas the 13 individual animals in Table 2 range from 390 to 820 g (70 g max-range overstatement in Table 1).",
    "Table 2 post-AP weight rounding and missingness: recomputing the n = 9 recorded post-AP weights gives 791.22 +/- 271.48 g vs published '792 +/- 272 (n = 9)', while 4/13 (30.8%) animals have NA post-AP weight.",
    "Severe selection attrition and denominator collapse: only 13/89 (14.6%) total pumped-arm fetal pigs (13/32 = 40.6% of cannulated) were maintained on AP, and only 12/77 (15.6%) total (12/68 = 17.6% of cannulated; weight recorded in only n = 7/12) in the pumpless comparator.",
    "Extreme right-skewed survival (46.4 +/- 46.8 h, SD > mean, median 36.7 h, range 3.4-177.8 h) and hydrops-confounded weight gain: Delta Weight (280 +/- 277 g, n = 5/13) is dominated by edematous fluid accumulation including Pig 7 (+696 g / +145.0% over 177.8 h, terminated for 'Hydrops, cardiac dysfunction').",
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


def audit_charest_pekeski_source(source_xml: Path, out_dir: Path) -> dict:
    """Audit pinned PMC9356302 JATS XML (Tables 1-2, 183 literal cells) offline."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    raw = _read_pinned_file(
        Path(source_xml),
        label="Charest-Pekeski 2022 source XML",
        expected_bytes=SOURCE_BYTES,
        expected_sha256=SOURCE_SHA256,
        limit=MAX_XML_BYTES,
    )
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC9356302 XML: {exc}") from None

    tw1 = root.find('.//table-wrap[@id="T1"]')
    tw2 = root.find('.//table-wrap[@id="T2"]')
    if tw1 is None or tw2 is None:
        raise InputError("Expected T1 and T2 missing from PMC9356302 XML")

    all_cells: list[dict] = []
    counts_by_table = {}
    parsed_tables = {}
    for tid, tlabel, tw in (("T1", "TABLE 1", tw1), ("T2", "TABLE 2", tw2)):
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
    if (total_thead, total_tbody, total_cells) != (37, 146, 183):
        raise InputError(f"Unexpected PMC9356302 Table 1-2 layout: {(total_thead, total_tbody, total_cells)}")

    # Parse Table 1 counts & weight cell
    t1_head_r4 = parsed_tables["T1"][0][3]
    t1_body_wt = parsed_tables["T1"][1][0]
    pumped_maintained_n = int(t1_head_r4[1])
    pumped_cannulated_failed_n = int(t1_head_r4[3])
    pumped_not_attempted_n = int(t1_head_r4[4])
    pumpless_maintained_n = int(t1_head_r4[5])
    pumpless_cannulated_failed_n = int(t1_head_r4[7])
    pumpless_not_attempted_n = int(t1_head_r4[8])
    pumped_total_n = pumped_maintained_n + pumped_cannulated_failed_n + pumped_not_attempted_n
    pumpless_total_n = pumpless_maintained_n + pumpless_cannulated_failed_n + pumpless_not_attempted_n
    pumped_cannulation_success_pct = round(
        100.0 * pumped_maintained_n / (pumped_maintained_n + pumped_cannulated_failed_n), 2
    )
    pumpless_cannulation_success_pct = round(
        100.0 * pumpless_maintained_n / (pumpless_maintained_n + pumpless_cannulated_failed_n), 2
    )
    t1_pumped_wt_cell = t1_body_wt[1]
    t1_claims_max_890 = "390–890" in t1_pumped_wt_cell

    # Parse Table 2 individual 13 pumped pigs + summary row
    t2_body = parsed_tables["T2"][1]
    if len(t2_body) != 14:
        raise InputError(f"Expected 14 tbody rows in Table 2 (13 pigs + summary), got {len(t2_body)}")
    pigs = []
    for idx, row in enumerate(t2_body[:13], start=1):
        pigs.append({
            "pig_index": idx,
            "ga_before_days": int(row[0]),
            "ga_after_days": int(row[1]),
            "duration_hours": float(row[2]),
            "weight_before_g": int(row[3]),
            "weight_after_g": None if row[4] == "NA" else int(row[4]),
            "delta_weight_g": None if row[5] in ("NA", "E") else int(row[5]),
            "delta_weight_code": row[5],
            "sex": row[6],
            "reason_for_termination": row[7],
            "oxygenator": row[8],
        })
    summary_row = t2_body[13]

    wt_before_vals = [p["weight_before_g"] for p in pigs]
    wt_after_vals = [p["weight_after_g"] for p in pigs if p["weight_after_g"] is not None]
    delta_wt_vals = [p["delta_weight_g"] for p in pigs if p["delta_weight_g"] is not None]
    dur_vals = [p["duration_hours"] for p in pigs]

    wt_before_min, wt_before_max = min(wt_before_vals), max(wt_before_vals)
    wt_before_mean = round(statistics.mean(wt_before_vals), 2)
    wt_before_sd = round(statistics.stdev(wt_before_vals), 2)
    wt_after_mean = round(statistics.mean(wt_after_vals), 2)
    wt_after_sd = round(statistics.stdev(wt_after_vals), 2)
    delta_wt_mean = round(statistics.mean(delta_wt_vals), 2)
    delta_wt_sd = round(statistics.stdev(delta_wt_vals), 2)
    dur_mean = round(statistics.mean(dur_vals), 2)
    dur_sd = round(statistics.stdev(dur_vals), 2)
    dur_median = round(statistics.median(dur_vals), 2)

    hydrops_pig = next(p for p in pigs if "Hydrops" in p["reason_for_termination"])
    hydrops_gain_pct = round(100.0 * hydrops_pig["delta_weight_g"] / hydrops_pig["weight_before_g"], 2)

    uv_occlusion_n = sum("occluded UV flow" in p["reason_for_termination"] for p in pigs)
    cardiac_or_hydrops_n = sum(
        ("Heart failure" in p["reason_for_termination"] or "Hydrops" in p["reason_for_termination"])
        for p in pigs
    )
    mech_equip_n = sum(
        ("Mechanical failure" in p["reason_for_termination"] or "Equipment failure" in p["reason_for_termination"])
        for p in pigs
    )
    thrombosis_n = sum("Thrombosis" in p["reason_for_termination"] for p in pigs)
    male_n = sum(p["sex"] == "M" for p in pigs)
    female_n = sum(p["sex"] == "F" for p in pigs)
    na_sex_n = sum(p["sex"] == "NA" for p in pigs)

    forensic_checks = [
        {
            "check_id": "table1_vs_table2_max_baseline_weight_contradiction_890_vs_820",
            "status": "discrepancy_70g_range_error",
            "detail": (
                f"Table 1 reports pumped maintained body weight as '{t1_pumped_wt_cell}' (max 890 g, present={t1_claims_max_890}), "
                f"whereas the 13 individual Table 2 pigs span {wt_before_min}-{wt_before_max} g (mean {wt_before_mean:.2f} +/- {wt_before_sd:.2f} g; 70 g discrepancy)."
            ),
        },
        {
            "check_id": "table2_post_weight_rounding_and_31pct_missingness",
            "status": "rounding_discrepancy_and_missingness",
            "detail": (
                f"Recomputing Table 2 post-AP weight across n = {len(wt_after_vals)} non-NA pigs gives {wt_after_mean:.2f} +/- {wt_after_sd:.2f} g "
                f"versus published summary '{summary_row[4]}' (mean 791.22 rounded up to 792); {13 - len(wt_after_vals)}/13 ({100*(13-len(wt_after_vals))/13:.1f}%) post-AP weights are NA."
            ),
        },
        {
            "check_id": "selection_attrition_14p6pct_overall_and_40p6pct_cannulated",
            "status": "high_selection_attrition",
            "detail": (
                f"Pumped AP maintained {pumped_maintained_n}/{pumped_total_n} ({100*pumped_maintained_n/pumped_total_n:.1f}%) total fetal pigs "
                f"and {pumped_maintained_n}/{pumped_maintained_n + pumped_cannulated_failed_n} ({pumped_cannulation_success_pct:.1f}%) cannulated pigs "
                f"(vs pumpless {pumpless_maintained_n}/{pumpless_total_n} = {100*pumpless_maintained_n/pumpless_total_n:.1f}% total, "
                f"{pumpless_maintained_n}/{pumpless_maintained_n + pumpless_cannulated_failed_n} = {pumpless_cannulation_success_pct:.1f}% cannulated, with 5/12 pumpless weights missing)."
            ),
        },
        {
            "check_id": "right_skewed_duration_and_hydrops_inflated_weight_gain",
            "status": "hydrops_confounded_weight_gain",
            "detail": (
                f"Duration is strongly right-skewed (mean {dur_mean:.2f} +/- SD {dur_sd:.2f} h, SD > mean; median {dur_median:.1f} h, range {min(dur_vals):.1f}-{max(dur_vals):.1f} h). "
                f"Delta Weight ({delta_wt_mean:.2f} +/- {delta_wt_sd:.2f} g, n = {len(delta_wt_vals)}/13) is inflated by edematous hydrops in Pig {hydrops_pig['pig_index']} "
                f"(+{hydrops_pig['delta_weight_g']} g = +{hydrops_gain_pct:.1f}% over {hydrops_pig['duration_hours']} h; terminated for '{hydrops_pig['reason_for_termination']}')."
            ),
        },
        {
            "check_id": "zero_planned_survival_and_75pct_male_sex_skew",
            "status": "all_13_terminated_for_failure",
            "detail": (
                f"All 13/13 pumped pigs terminated for acute failure (UV occlusion {uv_occlusion_n}, heart failure/hydrops {cardiac_or_hydrops_n}, "
                f"mechanical/equipment {mech_equip_n}, thrombosis {thrombosis_n}); known sex is {male_n}/{male_n + female_n} ({100*male_n/(male_n+female_n):.1f}%) male ({na_sex_n} NA)."
            ),
        },
    ]

    art_id = "charest-pekeski2022-pmc9356302-efetch-xml"
    base_src = {
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-08",
    }

    observations = []
    for p in pigs:
        pid = p["pig_index"]
        observations.append({
            "schema_version": 1,
            "record_id": f"charest2022.pig{pid:02d}.ap_duration_hours",
            "evidence_status": "measured",
            "species": "other",
            "stage_track": "partial_fetal_support",
            "developmental_interval": {
                "label": f"Preterm Yucatan miniature pig pumped AP ({p['ga_before_days']}-{p['ga_after_days']} dGA)",
                "time_unit": "days_gestation",
                "start": float(p["ga_before_days"]),
                "end": float(p["ga_after_days"]),
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "other",
                "label": f"Sus scrofa (preterm Yucatan miniature pig, pumped AP, ox={p['oxygenator']}, sex={p['sex']})",
                "laboratory_id": "Hospital for Sick Children (SickKids), Toronto",
            },
            "assay": {
                "name": "Charest-Pekeski 2022 Table 2 pumped AP support duration",
                "endpoint": "duration_on_pumped_ap",
                "unit": "hours",
                "measurement_role": "durability",
            },
            "independent_unit": {
                "kind": "fetus",
                "id": f"charest2022:pumped_pig_{pid:02d}",
                "parent_id": None,
                "hierarchy_note": f"Pumped AP fetal pig #{pid} (termination: {p['reason_for_termination']}).",
            },
            "observation": {
                "value": float(p["duration_hours"]),
                "measurement_time": float(p["ga_after_days"]),
                "measurement_time_unit": "days_gestation",
                "comparator_id": None,
                "replicate_role": "independent",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": f"Table 2, row {pid}",
            "limitations": [
                f"Terminated at {p['duration_hours']} h due to: {p['reason_for_termination']}."
            ],
        })
        observations.append({
            "schema_version": 1,
            "record_id": f"charest2022.pig{pid:02d}.weight_before_g",
            "evidence_status": "measured",
            "species": "other",
            "stage_track": "partial_fetal_support",
            "developmental_interval": {
                "label": f"Preterm Yucatan miniature pig baseline cannulation ({p['ga_before_days']} dGA)",
                "time_unit": "days_gestation",
                "start": float(p["ga_before_days"]),
                "end": float(p["ga_after_days"]),
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "other",
                "label": f"Sus scrofa (preterm Yucatan miniature pig, pumped AP, ox={p['oxygenator']}, sex={p['sex']})",
                "laboratory_id": "Hospital for Sick Children (SickKids), Toronto",
            },
            "assay": {
                "name": "Charest-Pekeski 2022 Table 2 baseline fetal body weight",
                "endpoint": "weight_before_ap",
                "unit": "g",
                "measurement_role": "morphology",
            },
            "independent_unit": {
                "kind": "fetus",
                "id": f"charest2022:pumped_pig_{pid:02d}",
                "parent_id": None,
                "hierarchy_note": f"Pumped AP fetal pig #{pid} baseline weight before AP initiation.",
            },
            "observation": {
                "value": float(p["weight_before_g"]),
                "measurement_time": float(p["ga_before_days"]),
                "measurement_time_unit": "days_gestation",
                "comparator_id": None,
                "replicate_role": "independent",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": f"Table 2, row {pid}",
            "limitations": [
                "Table 1 misprints upper baseline range as 890 g vs true Table 2 max 820 g."
            ],
        })

    cohort_coverage = [
        {
            "coverage_id": "charest2022.cov.pumped_arm_89_fetuses",
            "source_artifact_id": art_id,
            "reported_group_label": "Pumped AP circuit arm (19 sows, 89 fetal pigs)",
            "group_label_status": "reported",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "preterm Yucatan miniature pig fetuses (pumped AP arm)",
            "endpoint_label": "Cannulation attempt and maintenance on pumped AP circuit",
            "population_frame": "89 fetal pigs from 19 sows allocated to the pumped AP study (Table 1).",
            "measurement_window": "93-108 dGA delivery and cannulation",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": pumped_total_n,
                "value_status": "reported",
                "reported_label": "89 fetal pigs in pumped AP circuit arm",
                "source_locator": "Table 1 & Results (Support Times)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "13 maintained on pumped AP, 19 cannulated but not maintained due to perioperative complications, 57 cannulation not attempted.",
            "selection_definition_source_locator": "Table 1 & Results",
            "selection_statements": [
                {
                    "text": "Nineteen sows and 89 fetal pigs were used for pumped AP experiments (Table 1). A total of 32 fetal pigs were cannulated and transitioned to the AP.",
                    "source_locator": "Results",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": pumped_maintained_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "13 fetal pigs maintained on pumped AP circuit (Table 2)",
                    "source_locator": "Table 1 & Table 2",
                },
                {
                    "category": "excluded",
                    "value": pumped_cannulated_failed_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "19 fetal pigs cannulated but not maintained on pumped AP",
                    "source_locator": "Table 1",
                },
                {
                    "category": "not_assessed",
                    "value": pumped_not_attempted_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "57 fetal pigs where cannulation was not attempted",
                    "source_locator": "Table 1",
                },
            ],
        },
        {
            "coverage_id": "charest2022.cov.pumpless_comparator_77_fetuses",
            "source_artifact_id": art_id,
            "reported_group_label": "Historical pumpless AP comparator (Charest-Pekeski et al., 2021; 77 fetal pigs)",
            "group_label_status": "reported",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "preterm Yucatan miniature pig fetuses (pumpless AP comparator)",
            "endpoint_label": "Cannulation attempt and maintenance on pumpless AP circuit",
            "population_frame": "77 fetal pigs from historical pumpless AP cohort reported in Table 1.",
            "measurement_window": "93-112 dGA delivery and cannulation",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": pumpless_total_n,
                "value_status": "reported",
                "reported_label": "77 fetal pigs in pumpless AP comparator",
                "source_locator": "Table 1",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "12 maintained on pumpless AP (weights reported for only n = 7), 56 cannulated not maintained (weights n = 52), 9 cannulation not attempted.",
            "selection_definition_source_locator": "Table 1",
            "selection_statements": [
                {
                    "text": "Summary of fetal pigs from pumped and pumpless AP circuits (Charest-Pekeski et al., 2021).",
                    "source_locator": "Table 1 caption",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": pumpless_maintained_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "12 fetal pigs maintained on pumpless AP (weights recorded in n = 7)",
                    "source_locator": "Table 1",
                },
                {
                    "category": "excluded",
                    "value": pumpless_cannulated_failed_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "56 fetal pigs cannulated but not maintained on pumpless AP",
                    "source_locator": "Table 1",
                },
                {
                    "category": "not_assessed",
                    "value": pumpless_not_attempted_n,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "9 fetal pigs where cannulation was not attempted",
                    "source_locator": "Table 1",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "charest-pekeski-2022-ap-pig-hemodynamics-candidate",
        "title": "Charest-Pekeski et al. (2022, PMC9356302) preterm miniature pig pumped vs pumpless AP audit candidate",
        "source_revision": {
            "revision_id": "charest-pekeski-2022-pmc9356302-audit-2026-12-08",
            "citation": CITATION,
            "source_kind": "peer_reviewed_animal",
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
                    "species": "other",
                    "stage_tracks": ["partial_fetal_support"],
                    "time_unit": "days_gestation",
                    "start": 93.0,
                    "end": 112.0,
                    "source_locator": "Table 1 & Table 2 (93-112 dGA Yucatan miniature pigs)",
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
        "source_id": "charest_pekeski_2022_pmc9356302",
        "doi": "10.3389/fphys.2022.925772",
        "pmid": "35941934",
        "pmcid": "PMC9356302",
        "license": LICENSE_NOTE,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {**counts_by_table, "thead_total": total_thead, "tbody_total": total_tbody, "total": total_cells},
        "recomputed_checks": {
            "pumped_total_n": pumped_total_n,
            "pumped_maintained_n": pumped_maintained_n,
            "pumped_cannulated_failed_n": pumped_cannulated_failed_n,
            "pumped_not_attempted_n": pumped_not_attempted_n,
            "pumped_cannulation_success_pct": pumped_cannulation_success_pct,
            "pumpless_total_n": pumpless_total_n,
            "pumpless_maintained_n": pumpless_maintained_n,
            "pumpless_cannulation_success_pct": pumpless_cannulation_success_pct,
            "table1_claims_max_890": t1_claims_max_890,
            "table2_weight_before_min_g": wt_before_min,
            "table2_weight_before_max_g": wt_before_max,
            "table2_weight_before_mean_g": wt_before_mean,
            "table2_weight_before_sd_g": wt_before_sd,
            "table2_weight_after_n": len(wt_after_vals),
            "table2_weight_after_mean_g": wt_after_mean,
            "table2_weight_after_sd_g": wt_after_sd,
            "table2_delta_weight_n": len(delta_wt_vals),
            "table2_delta_weight_mean_g": delta_wt_mean,
            "table2_delta_weight_sd_g": delta_wt_sd,
            "table2_duration_mean_h": dur_mean,
            "table2_duration_sd_h": dur_sd,
            "table2_duration_median_h": dur_median,
            "hydrops_pig_index": hydrops_pig["pig_index"],
            "hydrops_weight_gain_g": hydrops_pig["delta_weight_g"],
            "hydrops_weight_gain_pct": hydrops_gain_pct,
            "termination_breakdown": {
                "uv_occlusion": uv_occlusion_n,
                "heart_failure_or_hydrops": cardiac_or_hydrops_n,
                "mechanical_or_equipment": mech_equip_n,
                "thrombosis": thrombosis_n,
            },
            "sex_breakdown": {"male": male_n, "female": female_n, "na": na_sex_n},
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
        "# Charest-Pekeski et al. (2022, PMC9356302) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal Table 1–2 cells** ({total_tbody} tbody + {total_thead} thead), "
        f"{len(observations)} individual pig observations, and {len(cohort_coverage)} `cohort_coverage` frames.",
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
        "n_reported_unit_ids": len(pigs),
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
        "charest_pekeski_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-charest-pekeski-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned PMC9356302 JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
