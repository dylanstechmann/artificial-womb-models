"""Offline source-cell audit for Kosaka et al. (2025, PMC13608272), without a model fit.

Extracts all 107 literal table cells across Tables 1-4 from the locally pinned
Europe PMC JATS XML of the CHOP EXTEND heparin-free Exp-Ox ovine study,
reconciles Table 4 individual run lengths and CT clot burdens against Table 1
and the abstract, and emits a candidate observation dataset validated through
``observations.validate_dataset``.

The primary article declares CC BY-NC-ND 4.0 (non-commercial, no derivatives).
Raw JATS bytes are verified locally in untracked ``artifacts/`` and are never
redistributed in version control. No physiological setpoint, clinical safety
claim, or biological gate movement is made.
"""
from __future__ import annotations

import math
import re
import statistics
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "kosaka-2025-heparin-free-2026-12-06", "PMC13608272.fullTextXML.xml")
)
SOURCE_SHA256 = "63089a15d2e437395b7cceee0c9e1e845674e05940626dde26be30e3ea488362"
SOURCE_BYTES = 114_029
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1097/mat.0000000000002624"
SOURCE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC13608272/fullTextXML"
LICENSE_NOTE = (
    "CC BY-NC-ND 4.0 article; non-commercial, no-derivatives; raw XML not redistributed; human review pending"
)

LIMITS = [
    "Twenty-seven fetal lambs were enrolled and 15 died before the 14-day requirement (55.6% pre-endpoint exclusion; Supplemental Digital Content Table 1 not bundled). Only the 12 completing animals (6 heparin, 6 heparin-free) are tabulated in Tables 1-4.",
    "The 'heparin-free' cohort used a pre-heparinized circuit and continuous low-dose heparin (0.25 IU/hour) at pre- and post-membrane blood draw ports in both studies; this is absence of systemic heparin infusion, not zero heparin exposure.",
    "Table 4 CT clot-burden evaluations are missing ('–', no studies performed) for Heparin Animals 2 and 3, so the reported Heparin clot-burden range (3.91-29.94%) has n=4 rather than n=6.",
    "Baseline imbalances exist in Table 1: male/female ratio (5/1 vs 1/5, p=0.040) and cannulation weight (0.82 ± 0.03 vs 0.93 ± 0.03 kg, p=0.028). Table 2 reports lower MAP (27.9 ± 0.5 vs 35.0 ± 0.4 mm Hg, p<0.0001) and lower heart rate (196.2 ± 1.5 vs 202.8 ± 1.3 bpm, p=0.005) in the heparin-free arm.",
    "Table 3 shows progressive thrombocytopenia (443.1 -> 139 -> 81 x 10^3/uL) and censored hypofibrinogenemia (< 50 mg/dL) in the heparin-free arm with shrinking sample counts (n=6 -> 4 -> 3), single-animal cells (‡), and upper-censored PTT exclusions (> 100 s, §).",
    "Animals were euthanized upon reaching study endpoints or persistent sub-physiologic blood flow; no neonatal transition, extubation, organ-growth histology benchmark, or postnatal developmental follow-up is reported.",
    "Source transcription is AI-assisted and remains a candidate for human review (CC BY-NC-ND 4.0 raw XML not redistributed). No author contact, physiological setpoint, clinical claim, or biological gate change is made.",
]

TABLE3_WINDOWS = (
    ("heparin", "Day 0", 6, "Heparin Day 0 (n = 6)"),
    ("heparin", "Days 7-16", 5, "Heparin Days 7-16 (n = 5)"),
    ("heparin", "Days 17-29", 5, "Heparin Days 17-29 (n = 5)"),
    ("heparin_free", "Day 0", 6, "Heparin-Free Day 0 (n = 6)"),
    ("heparin_free", "Days 7-16", 4, "Heparin-Free Days 7-16 (n = 4)"),
    ("heparin_free", "Days 17-24", 3, "Heparin-Free Days 17-24 (n = 3)"),
    ("reference", "Reference", None, "Reference (age-matched null-treatment ovine databank; n not stated)"),
)

_NUMBER_RE = r"[0-9]+(?:\.[0-9]+)?"


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _split_endpoint_unit(label: str) -> tuple[str, str]:
    match = re.fullmatch(r"(.+) \(([^()]+)\)", label)
    if match:
        return match.group(1), match.group(2)
    return label, "dimensionless ratio; no unit printed"


def _parse_sem_or_value(literal: str) -> tuple[float | str | None, dict | None, list[str]]:
    """Parse exact Kosaka table syntax without coercing ratios or censored bounds."""
    notes = []
    clean = literal.strip()
    if clean in {"-", "\u2013", "\u2014"}:
        return None, None, ["source_dash_missing"]
    if clean.endswith("\u2021"):  # ‡ single animal
        notes.append("single_animal_dagger")
        clean = clean[:-1].strip()
    if clean.endswith("\u00a7"):  # § truncated at < 100 s
        notes.append("upper_censored_ptt_exclusion")
        clean = clean[:-1].strip()
    sem_match = re.fullmatch(rf"({_NUMBER_RE}) \u00b1 ({_NUMBER_RE})", clean)
    if sem_match:
        mean_val = float(sem_match.group(1))
        sem_val = float(sem_match.group(2))
        if not (math.isfinite(mean_val) and math.isfinite(sem_val)):
            raise InputError(f"Nonfinite value in literal {literal!r}")
        return mean_val, {
            "kind": "reported_plus_minus",
            "estimate": mean_val,
            "plus_minus": sem_val,
            "plus_minus_type": "standard_error",
        }, notes
    scalar_match = re.fullmatch(_NUMBER_RE, clean)
    if scalar_match:
        val = float(clean)
        if not math.isfinite(val):
            raise InputError(f"Nonfinite scalar in literal {literal!r}")
        return val, None, notes
    # Ratios ('5/1', '1/5') and censored bounds ('< 50', '> 100') stay exact text
    if re.fullmatch(r"[0-9]+/[0-9]+", clean) or re.fullmatch(rf"[<>] ?{_NUMBER_RE}", clean):
        notes.append("reported_non_scalar_text")
        return clean, None, notes
    raise InputError(f"Unsupported Kosaka table literal: {literal!r}")


def _make_source() -> dict:
    return {
        "artifact_id": "kosaka2025-extend-heparin-free-jats",
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }


def _model_label(group: str) -> str:
    if group == "heparin":
        return "Kosaka 2025 ovine EXTEND Exp-Ox heparin group (completed n=6 of 27 enrolled overall)"
    if group == "heparin_free":
        return "Kosaka 2025 ovine EXTEND Exp-Ox heparin-free group (completed n=6; 0.25 IU/h port heparin)"
    return "Kosaka 2025 age-matched null-treatment ovine databank reference"


def extract_kosaka(raw: bytes) -> tuple[list[dict], dict, list[dict]]:
    """Extract all 107 table cells (Tables 1-4), validated candidate dataset, and Table 4 reconciliation."""
    if len(raw) != SOURCE_BYTES or len(raw) > MAX_XML_BYTES or sha256(raw) != SOURCE_SHA256:
        raise InputError("Kosaka source size/hash differs from the inspected PMC13608272 revision")
    root = ET.fromstring(raw)
    tables = {node.get("id"): node for node in root.findall(".//table-wrap")}
    for expected_id in ("T1", "T2", "T3", "T4"):
        if expected_id not in tables:
            raise InputError(f"Expected Kosaka table {expected_id} missing from JATS XML")

    # Verify structural anchors before transcribing cells
    t1_head = [[_text(c) for c in tr] for tr in tables["T1"].findall("./table/thead/tr")]
    if t1_head != [["", "Heparin(n = 6)", "Heparin-Free(n = 6)", "p Value"]]:
        raise InputError("Kosaka Table 1 header differs from inspected revision")
    t2_head = [[_text(c) for c in tr] for tr in tables["T2"].findall("./table/thead/tr")]
    if t2_head != [["", "Heparin(n = 6)", "Heparin-Free(n = 6)", "p Value*", "Reference\u2020"]]:
        raise InputError("Kosaka Table 2 header differs from inspected revision")
    t4_head = [[_text(c) for c in tr] for tr in tables["T4"].findall("./table/thead/tr")]
    if t4_head != [["Study", "Number", "Clot Burden (%)", "Length of Run (Days)",
                    "Oxygen Transfer Efficiency (%)*"]]:
        raise InputError("Kosaka Table 4 header differs from inspected revision")

    full_text = _text(root)
    if "A total of 27 animals were enrolled; 15 died before the requisite 14 day period" not in full_text:
        raise InputError("Expected 27-enrolled / 15-excluded Results sentence missing")

    source = _make_source()
    cells: list[dict] = []
    observations: list[dict] = []

    # ---- Table 1: Study Group Characteristics (6 rows x 2 groups = 12 cells) ----
    t1_rows = [[_text(c) for c in tr] for tr in tables["T1"].findall("./table/tbody/tr")]
    if len(t1_rows) != 6:
        raise InputError("Kosaka Table 1 row count differs")
    t1_printed_runs: dict[str, str] = {}
    for row_idx, row in enumerate(t1_rows, 1):
        if len(row) != 4:
            raise InputError("Kosaka Table 1 row does not have 4 cells")
        label, hep_lit, hf_lit, p_lit = row
        endpoint, unit = _split_endpoint_unit(label)
        if label == "Length of run (days)":
            t1_printed_runs["heparin"] = hep_lit
            t1_printed_runs["heparin_free"] = hf_lit
        for group, literal in (("heparin", hep_lit), ("heparin_free", hf_lit)):
            val, summary, notes = _parse_sem_or_value(literal)
            record_id = f"kosaka2025-t1-row{row_idx:02d}-{group}"
            locator = f"Table 1, row {row_idx}: {label}; {'Heparin' if group == 'heparin' else 'Heparin-Free'} (n = 6)"
            cells.append({
                "record_id": record_id, "table_id": "T1", "tbody_row": row_idx,
                "group": group, "animal_number": "", "time_window": "study_level",
                "source_endpoint_literal": label, "source_value_literal": literal,
                "source_p_literal": p_lit, "source_reference_literal": "",
                "reported_unit": unit, "reported_n": 6, "qualification_notes": ";".join(notes),
                "source_locator": locator,
            })
            obs_payload: dict = {
                "value": val, "measurement_time": None,
                "measurement_time_unit": "study cohort summary (91-93 dGA start; >=14 d completers)",
                "comparator_id": "kosaka2025-heparin-group" if group == "heparin_free" else None,
                "replicate_role": "summary_only",
                "measurement_conditions": [
                    {"name": "source_group", "value": group, "unit": "", "source_locator": locator},
                ],
            }
            if summary is not None:
                summary.update({
                    "reported_sample_size": 6,
                    "sample_size_scope": "Completing animals (>=14 d) only; 15 of 27 enrolled lambs died pre-14 d and were excluded.",
                    "sample_size_source_locator": "Table 1 column header (n = 6) and Results paragraph 1 (27 enrolled, 15 excluded).",
                    "source_literal": literal,
                })
                obs_payload["summary_statistic"] = summary
            observations.append({
                "schema_version": 1, "record_id": record_id,
                "evidence_status": "author_reported_summary", "species": "ovine",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": "91-93 dGA entry through >=14 d EXTEND completer necropsy (15/27 excluded)",
                    "start": None, "end": None, "time_unit": "gestational days",
                    "stage_source_artifact_id": source["artifact_id"],
                },
                "model_system": {"kind": "intact_organism", "label": _model_label(group)},
                "assay": {
                    "name": "Published study-group characteristic summary (Table 1)",
                    "endpoint": endpoint, "unit": unit,
                    "measurement_role": "morphology" if "Weight" in label else "other",
                    "functional_evidence_class": "developmental_outcome" if "Weight at necropsy" in label else "other",
                },
                "independent_unit": {
                    "kind": "not_reported", "id": None, "parent_id": None,
                    "hierarchy_note": "Table 1 reports arm-level mean ± SEM across 6 completing lambs; individual IDs are in Table 4 only.",
                },
                "observation": obs_payload, "source": dict(source),
                "source_locator": locator, "limitations": list(LIMITS),
            })

    # ---- Table 2: Hemodynamic, Oxygen, CO2, Hematologic, Metabolic (12 rows x 2 groups = 24 cells) ----
    t2_rows = [[_text(c) for c in tr] for tr in tables["T2"].findall("./table/tbody/tr")]
    if len(t2_rows) != 12:
        raise InputError("Kosaka Table 2 row count differs")
    for row_idx, row in enumerate(t2_rows, 1):
        if len(row) != 5:
            raise InputError("Kosaka Table 2 row does not have 5 cells")
        label, hep_lit, hf_lit, p_lit, ref_lit = row
        endpoint, unit = _split_endpoint_unit(label)
        is_direct = "Blood flow" in label or "Post-membrane oxygen" in label
        for group, literal in (("heparin", hep_lit), ("heparin_free", hf_lit)):
            val, summary, notes = _parse_sem_or_value(literal)
            record_id = f"kosaka2025-t2-row{row_idx:02d}-{group}"
            locator = f"Table 2, row {row_idx}: {label}; {'Heparin' if group == 'heparin' else 'Heparin-Free'} (n = 6)"
            cells.append({
                "record_id": record_id, "table_id": "T2", "tbody_row": row_idx,
                "group": group, "animal_number": "", "time_window": "across_study_period",
                "source_endpoint_literal": label, "source_value_literal": literal,
                "source_p_literal": p_lit, "source_reference_literal": ref_lit,
                "reported_unit": unit, "reported_n": 6, "qualification_notes": ";".join(notes),
                "source_locator": locator,
            })
            conds = [{"name": "source_group", "value": group, "unit": "", "source_locator": locator}]
            if ref_lit:
                conds.append({
                    "name": "source_reference_band", "value": ref_lit, "unit": unit,
                    "source_locator": f"Table 2 Reference column, row {row_idx}",
                })
            obs_payload = {
                "value": val, "measurement_time": None,
                "measurement_time_unit": "mean across study period (repeated measures per lamb; exact count unstated)",
                "comparator_id": "kosaka2025-heparin-group" if group == "heparin_free" else None,
                "replicate_role": "summary_only",
                "measurement_conditions": conds,
            }
            if summary is not None:
                summary.update({
                    "reported_sample_size": 6,
                    "sample_size_scope": "Six completing animals per arm; repeated-measurement denominator across the study period is not stated.",
                    "sample_size_source_locator": "Table 2 header (n = 6) and footnote ('mean ± SEM across the study period').",
                    "source_literal": literal,
                })
                obs_payload["summary_statistic"] = summary
            observations.append({
                "schema_version": 1, "record_id": record_id,
                "evidence_status": "author_reported_summary", "species": "ovine",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": "Across EXTEND support period in 12 completing lambs (91-93 dGA start)",
                    "start": None, "end": None, "time_unit": "days on support",
                    "stage_source_artifact_id": source["artifact_id"],
                },
                "model_system": {"kind": "intact_organism", "label": _model_label(group)},
                "assay": {
                    "name": "Published hemodynamic/gas/metabolic summary (Table 2)",
                    "endpoint": endpoint, "unit": unit,
                    "measurement_role": "function" if is_direct else "other",
                    "functional_evidence_class": (
                        "direct_function_measurement" if is_direct else "biological_response_proxy"
                    ),
                },
                "independent_unit": {
                    "kind": "not_reported", "id": None, "parent_id": None,
                    "hierarchy_note": "Pooled across-run group mean ± SEM; no per-animal or per-day paired gas rows.",
                },
                "observation": obs_payload, "source": dict(source),
                "source_locator": locator, "limitations": list(LIMITS),
            })

    # ---- Table 3: CBC and Coagulation Profile (5 analyte rows x 7 columns = 35 cells) ----
    t3_rows = [[_text(c) for c in tr] for tr in tables["T3"].findall("./table/tbody/tr")]
    analyte_rows = [r for r in t3_rows if any(cell != "" for cell in r[1:])]
    if len(analyte_rows) != 5:
        raise InputError("Kosaka Table 3 analyte row count differs")
    for row_idx, row in enumerate(analyte_rows, 1):
        if len(row) != 8:
            raise InputError("Kosaka Table 3 analyte row does not have 8 cells")
        label = row[0]
        endpoint, unit = _split_endpoint_unit(label)
        for col_idx, ((group, window_label, col_n, col_loc), literal) in enumerate(
            zip(TABLE3_WINDOWS, row[1:]), 1
        ):
            val, summary, notes = _parse_sem_or_value(literal)
            win_slug = re.sub(r"[^a-z0-9]+", "_", window_label.lower()).strip("_")
            record_id = f"kosaka2025-t3-row{row_idx:02d}-{group}-{win_slug}"
            locator = f"Table 3, analyte row {row_idx}: {label}; {col_loc}"
            effective_n = 1 if "single_animal_dagger" in notes else col_n
            cells.append({
                "record_id": record_id, "table_id": "T3", "tbody_row": row_idx,
                "group": group, "animal_number": "", "time_window": window_label,
                "source_endpoint_literal": label, "source_value_literal": literal,
                "source_p_literal": "", "source_reference_literal": "",
                "reported_unit": unit, "reported_n": effective_n if effective_n is not None else "",
                "qualification_notes": ";".join(notes), "source_locator": locator,
            })
            conds = [
                {"name": "source_group", "value": group, "unit": "", "source_locator": locator},
                {"name": "sampling_window", "value": window_label, "unit": "", "source_locator": locator},
            ]
            if notes:
                conds.append({
                    "name": "source_footnote_flag", "value": ",".join(notes), "unit": "",
                    "source_locator": "Table 3 footnotes (†, ‡, §)",
                })
            obs_payload = {
                "value": val, "measurement_time": None,
                "measurement_time_unit": f"Table 3 sampling window ({window_label})",
                "comparator_id": "kosaka2025-heparin-group" if group == "heparin_free" else None,
                "replicate_role": "summary_only",
                "measurement_conditions": conds,
            }
            if summary is not None:
                summary.update({
                    "reported_sample_size": effective_n,
                    "sample_size_scope": (
                        "Table 3 column header count (with footnote § excluding one animal with PTT > 100 s where marked)"
                        if effective_n is not None
                        else "Reference ovine databank sample size not stated in Table 3."
                    ),
                    "sample_size_source_locator": f"Table 3 header: {col_loc}",
                    "source_literal": literal,
                })
                obs_payload["summary_statistic"] = summary
            observations.append({
                "schema_version": 1, "record_id": record_id,
                "evidence_status": "author_reported_summary", "species": "ovine",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": f"Table 3 coagulation/CBC window: {window_label}",
                    "start": None, "end": None, "time_unit": "days on EXTEND support",
                    "stage_source_artifact_id": source["artifact_id"],
                },
                "model_system": {"kind": "intact_organism", "label": _model_label(group)},
                "assay": {
                    "name": "Published CBC/coagulation summary (Table 3)",
                    "endpoint": endpoint, "unit": unit,
                    "measurement_role": "adverse_effect" if label in {
                        "Platelet count (103/µl)", "Fibrinogen (mg/dl)", "D-Dimer (ng/ml)"
                    } else "other",
                    "functional_evidence_class": "biological_response_proxy",
                },
                "independent_unit": {
                    "kind": "not_reported", "id": None, "parent_id": None,
                    "hierarchy_note": "Window-level summary (or unnumbered single-animal cell ‡); not linked to Table 4 animal IDs.",
                },
                "observation": obs_payload, "source": dict(source),
                "source_locator": locator, "limitations": list(LIMITS),
            })

    # ---- Table 4: Individual Exp-Ox Evaluation (12 lambs x 3 endpoints = 36 cells) ----
    t4_trs = tables["T4"].findall("./table/tbody/tr")
    if len(t4_trs) != 12:
        raise InputError("Kosaka Table 4 row count differs")
    current_group = None
    t4_by_group: dict[str, dict[str, list[float]]] = {
        "heparin": {"runs": [], "clot": [], "ote": []},
        "heparin_free": {"runs": [], "clot": [], "ote": []},
    }
    for row_idx, tr in enumerate(t4_trs, 1):
        raw_cells = [_text(c) for c in tr]
        if len(raw_cells) == 5:
            study_label, num_str, clot_lit, run_lit, ote_lit = raw_cells
            if study_label == "Heparin":
                current_group = "heparin"
            elif study_label == "Heparin-free":
                current_group = "heparin_free"
            else:
                raise InputError(f"Unexpected Table 4 Study label: {study_label!r}")
        elif len(raw_cells) == 4 and current_group is not None:
            num_str, clot_lit, run_lit, ote_lit = raw_cells
        else:
            raise InputError("Unexpected Kosaka Table 4 row structure")

        animal_num = int(num_str)
        if animal_num != row_idx:
            raise InputError(f"Table 4 animal numbering mismatch: row {row_idx} has {animal_num}")
        unit_id = f"kosaka2025-lamb-{animal_num:02d}"
        endpoints = (
            ("clot_burden", "Clot Burden (%)", "%", clot_lit, "durability", "other"),
            ("length_of_run", "Length of Run (Days)", "days", run_lit, "durability", "other"),
            ("oxygen_transfer_efficiency", "Oxygen Transfer Efficiency (%)", "%", ote_lit,
             "function", "direct_function_measurement"),
        )
        for slug, label, unit, literal, m_role, fe_class in endpoints:
            val, summary, notes = _parse_sem_or_value(literal)
            if isinstance(val, float):
                if slug == "length_of_run":
                    t4_by_group[current_group]["runs"].append(val)
                elif slug == "clot_burden":
                    t4_by_group[current_group]["clot"].append(val)
                elif slug == "oxygen_transfer_efficiency":
                    t4_by_group[current_group]["ote"].append(val)
            record_id = f"kosaka2025-t4-lamb{animal_num:02d}-{slug}"
            locator = f"Table 4, Animal {animal_num} ({current_group}): {label}"
            cells.append({
                "record_id": record_id, "table_id": "T4", "tbody_row": row_idx,
                "group": current_group, "animal_number": animal_num, "time_window": "terminal_or_run_summary",
                "source_endpoint_literal": label, "source_value_literal": literal,
                "source_p_literal": "", "source_reference_literal": "",
                "reported_unit": unit, "reported_n": 1 if val is not None else 0,
                "qualification_notes": ";".join(notes), "source_locator": locator,
            })
            obs_payload = {
                "value": val, "measurement_time": None,
                "measurement_time_unit": (
                    "post-run Exp-Ox CT scan" if slug == "clot_burden"
                    else "completed run duration" if slug == "length_of_run"
                    else "per-animal mean ± SEM across run (sample count unstated)"
                ),
                "comparator_id": "kosaka2025-heparin-group" if current_group == "heparin_free" else None,
                "replicate_role": "summary_only" if summary is not None else "independent",
                "measurement_conditions": [
                    {"name": "source_group", "value": current_group, "unit": "", "source_locator": locator},
                ],
            }
            if summary is not None:
                summary.update({
                    "reported_sample_size": None,
                    "sample_size_scope": "Within-animal repeated oxygen-transfer sample count over the run is not stated in Table 4.",
                    "sample_size_source_locator": f"Table 4, Animal {animal_num}, Oxygen Transfer Efficiency column",
                    "source_literal": literal,
                })
                obs_payload["summary_statistic"] = summary
            elif val is None:
                obs_payload["missingness_reason"] = (
                    "Table 4 prints '–' ('no studies performed'); CT clot-burden measurement omitted for this animal."
                )
            observations.append({
                "schema_version": 1, "record_id": record_id,
                "evidence_status": "author_reported_summary", "species": "ovine",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": "Individual completed lamb run (>=14 d completer subset from 91-93 dGA entry)",
                    "start": None, "end": None, "time_unit": "days on EXTEND support",
                    "stage_source_artifact_id": source["artifact_id"],
                },
                "model_system": {"kind": "intact_organism", "label": _model_label(current_group)},
                "assay": {
                    "name": "Published individual Exp-Ox evaluation (Table 4)",
                    "endpoint": label, "unit": unit,
                    "measurement_role": m_role,
                    "functional_evidence_class": fe_class,
                },
                "independent_unit": {
                    "kind": "fetus", "id": unit_id, "parent_id": None,
                    "hierarchy_note": "Table 4 assigns per-animal IDs 1-12 within the 12-animal completer subset; unlinked to the 15 excluded animals.",
                },
                "observation": obs_payload, "source": dict(source),
                "source_locator": locator, "limitations": list(LIMITS),
            })

    if len(cells) != 107 or len(observations) != 107:
        raise InputError(f"Expected 107 Kosaka source cells, got {len(cells)}")

    # ---- Arithmetic reconciliation of Table 4 individual rows against Table 1 & Abstract ----
    reconciliation = []
    for group in ("heparin", "heparin_free"):
        runs = t4_by_group[group]["runs"]
        clots = t4_by_group[group]["clot"]
        run_mean = statistics.mean(runs)
        run_sem = statistics.stdev(runs) / math.sqrt(len(runs))
        reconciliation.append({
            "group": group,
            "run_length_n": len(runs),
            "recomputed_run_mean_days": round(run_mean, 6),
            "recomputed_run_sem_days": round(run_sem, 6),
            "recomputed_run_rounded_1dp": f"{run_mean:.1f} \u00b1 {run_sem:.1f}",
            "table1_printed_run_literal": t1_printed_runs[group],
            "matches_table1_1dp": f"{run_mean:.1f} \u00b1 {run_sem:.1f}" == t1_printed_runs[group],
            "clot_burden_assessed_n": len(clots),
            "clot_burden_missing_n": 6 - len(clots),
            "recomputed_clot_min_pct": min(clots),
            "recomputed_clot_max_pct": max(clots),
            "recomputed_clot_mean_pct": round(statistics.mean(clots), 6),
            "abstract_clot_range_pct": "3.91-29.94%" if group == "heparin" else "1.28-11.77%",
            "matches_abstract_range": (
                f"{min(clots):.2f}-{max(clots):.2f}%"
                == ("3.91-29.94%" if group == "heparin" else "1.28-11.77%")
            ),
        })

    artifact = {**source, "local_path": SOURCE_PATH}
    dataset = {
        "schema_version": 1,
        "dataset_id": "kosaka2025-extend-heparin-free-candidate",
        "title": "Kosaka et al. (2025) EXTEND heparin-free Exp-Ox ovine study — Tables 1-4 source-cell intake",
        "source_revision": {
            "revision_id": "kosaka2025-pmc13608272-jats-2026-12-06",
            "citation": (
                "Kosaka S, Wangmo U, Heffelfinger M, et al. (2025), ASAIO Journal "
                "(2025-12-18). DOI 10.1097/mat.0000000000002624; PMID 41408546; PMC13608272."
            ),
            "source_kind": "peer_reviewed_animal",
            "source_url": ARTICLE_URL,
            "review_status": "candidate",
            "reviewer": "",
            "reviewed_on": None,
            "review_note": "",
        },
        "artifacts": [artifact],
        "observations": observations,
        "transitions": [],
        "measurement_pairs": [],
        "limitations": list(LIMITS),
    }
    validate_dataset(dataset)
    return cells, dataset, reconciliation


def audit_kosaka_source(source_path: Path, output: Path) -> dict:
    """Publish a strict, receipt-verified source-cell audit bundle for Kosaka et al. (2025)."""
    path = Path(source_path)
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file():
        raise InputError("Source must be a regular nonsymlink file")
    with path.open("rb") as stream:
        raw = stream.read(MAX_XML_BYTES + 1)
    cells, dataset, reconciliation = extract_kosaka(raw)

    qualification = {
        "review_status": "candidate",
        "human_review": "pending",
        "license": LICENSE_NOTE,
        "enrolled_animals_total": 27,
        "excluded_pre_14d_deaths": 15,
        "completed_analyzed_animals": 12,
        "completed_heparin_n": 6,
        "completed_heparin_free_n": 6,
        "n_table_cells_extracted": len(cells),
        "n_missing_cells": sum(1 for r in dataset["observations"] if r["observation"]["value"] is None),
        "n_individual_animal_ids": 12,
        "table4_reconciliation_all_matched": all(
            row["matches_table1_1dp"] and row["matches_abstract_range"] for row in reconciliation
        ),
        "n_transitions": 0,
        "n_measurement_pairs": 0,
        "limits": list(LIMITS),
    }

    lines = [
        "# Kosaka et al. (2025, PMC13608272) EXTEND heparin-free Exp-Ox source-cell audit",
        "",
        "AI-assisted extraction; **human source review pending**. No author contacted. "
        "Raw JATS XML declares CC BY-NC-ND 4.0 and is verified locally without redistribution.",
        "",
        f"Source: [Kosaka et al., ASAIO J 2025-12-18]({ARTICLE_URL}) (`PMC13608272`, PMID `41408546`).",
        "",
        "## Starting-cohort disposition (R02 boundary)",
        "",
        "- **Enrolled:** 27 fetal lambs (91–93 dGA).",
        "- **Excluded pre-14 days:** 15 animals died before the 14-day threshold (55.6% attrition; details in external Supplemental Digital Content Table 1, not bundled).",
        "- **Completed & tabulated:** 12 animals (6 heparin, 6 heparin-free), all euthanized at study endpoint or persistent sub-physiologic flow (no neonatal transition or postnatal follow-up).",
        "- **Residual heparin exposure:** Methods report a pre-heparinized circuit plus continuous low-dose heparin (`0.25 IU/hour`) at pre- and post-membrane draw ports in both studies.",
        "",
        "## Table 4 arithmetic reconciliation",
        "",
        "| Group | Run length n | Recomputed mean ± SEM | Table 1 printed | Matches | CT clot assessed n (missing) | Recomputed CT range | Abstract range | Matches |",
        "| --- | ---: | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in reconciliation:
        lines.append(
            f"| {row['group']} | {row['run_length_n']} | {row['recomputed_run_rounded_1dp']} | "
            f"{row['table1_printed_run_literal']} | {row['matches_table1_1dp']} | "
            f"{row['clot_burden_assessed_n']} ({row['clot_burden_missing_n']} missing) | "
            f"{row['recomputed_clot_min_pct']:.2f}-{row['recomputed_clot_max_pct']:.2f}% | "
            f"{row['abstract_clot_range_pct']} | {row['matches_abstract_range']} |"
        )
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in LIMITS)

    metadata = {
        "source_sha256": SOURCE_SHA256,
        "source_review_status": "candidate",
        "n_endpoints": len(cells),
        "n_reported_unit_ids": 12,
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
        "endpoint_cells.csv": csv_bytes(list(cells[0]), cells),
        "table4_reconciliation.csv": csv_bytes(list(reconciliation[0]), reconciliation),
        "qualification.json": json_bytes(qualification),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-kosaka-source --source <external-pinned-source.xml> --out <new-dir>"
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
    audit_kosaka_source(arguments.source, arguments.out)
