"""Offline source-cell audit for Loza et al. (2026, PMC13505339), without a model fit.

Extracts all 30 literal Table 1 cells (5 individually perfused term human
placentas x 6 columns) from the locally pinned Europe PMC / NCBI PMC JATS XML
of the UConn ex-vivo human placental perfusion study of onabotulinumtoxinA
(Pregnancy / Wiley 2026; DOI 10.1002/pmf2.70363; PMID 42643799), preserves
all reported individual trial metadata verbatim, records the complete n=7 ->
5 retained + 2 excluded cohort disposition, preserves the asymmetric maternal
sampling (Trials 4 and 5 only) and missing fetal-sample time points reported in
Figure 3, and emits a candidate observation dataset validated through
``observations.validate_dataset``.

The article declares CC BY-NC 4.0; raw JATS XML bytes are verified locally in
untracked ``artifacts/`` and are never redistributed in Git. No transport model
fit, clinical claim, or biological gate movement is made.
"""
from __future__ import annotations

import math
import re
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "loza-2026-human-perfusion-2026-12-06", "PMC13505339.fullTextXML.xml")
)
SOURCE_SHA256 = "9db1ed9a243081dcf425794017ce764c6e103e90064b7f6859944771a80124f0"
SOURCE_BYTES = 55_322
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1002/pmf2.70363"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC13505339&retmode=xml"
LICENSE_NOTE = (
    "CC BY-NC 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

EXPECTED_HEADERS = [
    "Perfusion ID",
    "Gestational age (weeks/days)",
    "Time from birth to cannulation (minutes)",
    "pH maternal/fetal reservoirs",
    "Antipyrine/onabotulinumtoxinA dosing",
    "Fetal artery pressure (mmHg)",
]

LIMITS = [
    "Term ex-vivo human placental cotyledon perfusion pilot (37w0d-39w5d scheduled cesarean deliveries, UConn John Dempsey Hospital; closed-circuit 3 h perfusion with Hank's balanced salts solution, fetal flow 4 mL/min, maternal flow 12 mL/min); not developmental support or continuous gestation.",
    "Complete starting-cohort disposition is explicitly reported: 7 placentas collected, 5 met perfusion criteria (71.4%), and 2 were excluded (1 unsuccessful fetal vasculature cannulation; 1 inability to maintain fetal artery pressure within 10-70 mmHg).",
    "Maternal reservoir samples were collected ONLY in Trials 4 and 5 (n = 2 of 5 perfusions), so paired maternal-fetal antipyrine and drug trajectories are absent for Trials 1-3.",
    "Figure 3 caption explicitly documents three missing fetal-sample time points: Trial 1 fetal sample (30 min), Trial 4 fetal sample (30 min), and Trial 5 fetal sample (60 min).",
    "Results note an unexplained Trial 2 antipyrine anomaly ('increased steadily over 90 min, followed by a sharp decline in concentration before reaching a steady state'), without paired maternal Trial 2 sampling to separate barrier leak from assay variance.",
    "Table 1 reports per-trial clinical/physiological metadata only; quantitative antipyrine concentrations (plot-only in Figure 3), reservoir volumes, cotyledon weights/surface areas, fluid-loss volumes, and mass-balance recoveries are not tabulated, preventing dimensional transfer fitting.",
    "OnabotulinumtoxinA was below the ELISA lower limit of detection (~40-50 pg/mL) in all fetal samples; this is a single large-protein (~900 kDa) non-transfer observation, not a general barrier-transfer model.",
    "Source transcription is AI-assisted and remains a candidate for human review. No author contact, model fit, clinical recommendation, or biological gate movement is made.",
]

_NUM = r"[0-9]+(?:\.[0-9]+)?"


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _parse_ga_days(literal: str) -> int:
    match = re.fullmatch(r"([0-9]+)w([0-6])d", literal.strip())
    if not match:
        raise InputError(f"Unsupported gestational age literal: {literal!r}")
    return int(match.group(1)) * 7 + int(match.group(2))


def _parse_mean_sd(literal: str) -> tuple[float, float]:
    match = re.fullmatch(rf"({_NUM})\s*\u00b1\s*({_NUM})", literal.strip())
    if not match:
        raise InputError(f"Unsupported mean +/- SD literal: {literal!r}")
    mean_val = float(match.group(1))
    sd_val = float(match.group(2))
    if not (math.isfinite(mean_val) and math.isfinite(sd_val)) or sd_val < 0.0:
        raise InputError(f"Nonfinite or negative SD in literal {literal!r}")
    return mean_val, sd_val


def _parse_dual_ph(literal: str) -> tuple[float, float, float, float]:
    parts = [p.strip() for p in literal.split("/")]
    if len(parts) != 2:
        raise InputError(f"Unsupported maternal/fetal pH literal: {literal!r}")
    m_mean, m_sd = _parse_mean_sd(parts[0])
    f_mean, f_sd = _parse_mean_sd(parts[1])
    return m_mean, m_sd, f_mean, f_sd


def _make_source() -> dict:
    return {
        "artifact_id": "loza2026-human-perfusion-jats",
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }


def extract_loza(raw: bytes) -> tuple[list[dict], list[dict], dict]:
    """Extract all 30 literal Table 1 cells, per-trial summary rows, and validated dataset."""
    if len(raw) != SOURCE_BYTES or len(raw) > MAX_XML_BYTES or sha256(raw) != SOURCE_SHA256:
        raise InputError("Loza source size/hash differs from the inspected PMC13505339 revision")
    root = ET.fromstring(raw)
    tables = {node.get("id"): node for node in root.findall(".//table-wrap")}
    if "pmf270363-tbl-0001" not in tables:
        raise InputError("Expected Loza Table 1 (pmf270363-tbl-0001) missing from JATS XML")

    t1 = tables["pmf270363-tbl-0001"]
    header_rows = [[_text(c) for c in tr] for tr in t1.findall("./table/thead/tr")]
    if header_rows != [EXPECTED_HEADERS]:
        raise InputError(f"Loza Table 1 header differs from inspected revision: {header_rows!r}")

    full_text = _text(root)
    for phrase in (
        "Seven placentas were collected: five met criteria for successful perfusion.",
        "Maternal samples collected in Trials 4 and 5 were analyzed in the same manner.",
        "Trial 1 fetal sample (30 min), Trial 4 fetal sample (30 min), Trial 5 fetal sample (60 min).",
    ):
        if phrase not in full_text:
            raise InputError(f"Expected Loza qualification phrase missing: {phrase!r}")

    tbody_rows = [[_text(c) for c in tr] for tr in t1.findall("./table/tbody/tr")]
    if len(tbody_rows) != 5:
        raise InputError(f"Expected 5 trials in Loza Table 1, got {len(tbody_rows)}")

    source = _make_source()
    cells: list[dict] = []
    trial_summaries: list[dict] = []
    observations: list[dict] = []
    measurement_pairs: list[dict] = []

    for row_idx, row in enumerate(tbody_rows, 1):
        if len(row) != 6:
            raise InputError(f"Loza Table 1 row {row_idx} does not have 6 cells")
        trial_id, ga_lit, cann_lit, ph_lit, dose_lit, press_lit = row
        if trial_id != f"Trial {row_idx}":
            raise InputError(f"Unexpected Loza trial ID {trial_id!r} at row {row_idx}")

        ga_days = _parse_ga_days(ga_lit)
        cann_min = int(cann_lit)
        m_ph_mean, m_ph_sd, f_ph_mean, f_ph_sd = _parse_dual_ph(ph_lit)
        press_mean, press_sd = _parse_mean_sd(press_lit)
        maternal_sampled = row_idx in {4, 5}
        trial_slug = f"trial_{row_idx}"
        unit_id = f"loza2026-placenta-{trial_slug}"
        base_locator = f"Table 1 (pmf270363-tbl-0001), row {row_idx} ({trial_id})"

        for col_idx, (col_header, literal) in enumerate(zip(EXPECTED_HEADERS, row), 1):
            cells.append({
                "record_id": f"loza2026-t1-r{row_idx:02d}-c{col_idx:02d}",
                "table_id": "pmf270363-tbl-0001",
                "tbody_row": row_idx,
                "column_index": col_idx,
                "trial_id": trial_id,
                "column_header": col_header,
                "source_value_literal": literal,
                "source_locator": f"{base_locator}, col {col_idx}: {col_header}",
            })

        trial_summaries.append({
            "trial_id": trial_id,
            "gestational_age_literal": ga_lit,
            "gestational_age_days": ga_days,
            "cannulation_latency_min": cann_min,
            "maternal_ph_mean": m_ph_mean,
            "maternal_ph_sd": m_ph_sd,
            "fetal_ph_mean": f_ph_mean,
            "fetal_ph_sd": f_ph_sd,
            "dosing_literal": dose_lit,
            "fetal_artery_pressure_mean_mmhg": press_mean,
            "fetal_artery_pressure_sd_mmhg": press_sd,
            "maternal_reservoir_sampled": maternal_sampled,
        })

        common_interval = {
            "label": f"Term human scheduled cesarean placenta ({ga_lit}, {ga_days} dGA); 3 h closed-circuit ex-vivo perfusion",
            "start": ga_days,
            "end": ga_days,
            "time_unit": "gestational days",
            "stage_source_artifact_id": source["artifact_id"],
        }
        common_unit = {
            "kind": "other",
            "id": unit_id,
            "parent_id": None,
            "hierarchy_note": (
                f"Individual successfully perfused term human placental cotyledon ({trial_id}); "
                f"maternal reservoir sampled={'yes' if maternal_sampled else 'no (Trials 4-5 only)'}."
            ),
        }
        common_model = {
            "kind": "other",
            "label": f"Loza 2026 ex-vivo human term placental cotyledon perfusion ({trial_id})",
        }

        # 1. Cannulation latency (single per-trial value)
        observations.append({
            "schema_version": 1,
            "record_id": f"loza2026-{trial_slug}-cannulation-time",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "partial_fetal_support",
            "developmental_interval": dict(common_interval),
            "model_system": dict(common_model),
            "assay": {
                "name": "Ex-vivo placental cotyledon cannulation timing (Table 1)",
                "endpoint": "Time from birth to cannulation",
                "unit": "minutes",
                "measurement_role": "other",
                "functional_evidence_class": "biological_response_proxy",
            },
            "independent_unit": dict(common_unit),
            "observation": {
                "value": float(cann_min),
                "measurement_time": 0.0,
                "measurement_time_unit": "minutes from perfusion start",
                "comparator_id": None,
                "replicate_role": "independent",
                "measurement_conditions": [
                    {"name": "gestational_age", "value": ga_lit, "unit": "weeks/days",
                     "source_locator": f"{base_locator}, col 2"},
                    {"name": "dosing", "value": dose_lit, "unit": "",
                     "source_locator": f"{base_locator}, col 5"},
                ],
            },
            "source": dict(source),
            "source_locator": f"{base_locator}, col 3: Time from birth to cannulation (minutes)",
            "limitations": list(LIMITS),
        })

        # 2 & 3. Maternal & fetal reservoir pH (within-trial mean +/- SD across 15-min checks)
        m_ph_id = f"loza2026-{trial_slug}-maternal-ph"
        f_ph_id = f"loza2026-{trial_slug}-fetal-ph"
        for rec_id, side_label, mean_v, sd_v in (
            (m_ph_id, "maternal_reservoir_ph", m_ph_mean, m_ph_sd),
            (f_ph_id, "fetal_reservoir_ph", f_ph_mean, f_ph_sd),
        ):
            observations.append({
                "schema_version": 1,
                "record_id": rec_id,
                "evidence_status": "author_reported_summary",
                "species": "human",
                "stage_track": "partial_fetal_support",
                "developmental_interval": dict(common_interval),
                "model_system": dict(common_model),
                "assay": {
                    "name": "Reservoir pH monitored every 15 min over 3 h perfusion (Table 1)",
                    "endpoint": side_label,
                    "unit": "pH units",
                    "measurement_role": "function",
                    "functional_evidence_class": "direct_function_measurement",
                },
                "independent_unit": dict(common_unit),
                "observation": {
                    "value": mean_v,
                    "measurement_time": None,
                    "measurement_time_unit": "every 15 min over 3 h closed-circuit perfusion",
                    "comparator_id": None,
                    "replicate_role": "summary_only",
                    "summary_statistic": {
                        "kind": "mean_sd",
                        "mean": mean_v,
                        "standard_deviation": sd_v,
                        "reported_sample_size": 1,
                        "sample_size_scope": (
                            f"Within-{trial_id} repeated 15-min pH readings over the 3 h perfusion "
                            "(exact count of 15-min readings per trial not separately tabulated)."
                        ),
                        "sample_size_source_locator": f"{base_locator}, col 4; Methods 2.2",
                        "source_literal": ph_lit,
                    },
                    "measurement_conditions": [
                        {"name": "dosing", "value": dose_lit, "unit": "",
                         "source_locator": f"{base_locator}, col 5"},
                        {"name": "maternal_reservoir_sampled_for_analytes",
                         "value": str(maternal_sampled).lower(), "unit": "",
                         "source_locator": "Methods 2.3 and Figure 4 caption"},
                    ],
                },
                "source": dict(source),
                "source_locator": f"{base_locator}, col 4: pH maternal/fetal reservoirs",
                "limitations": list(LIMITS),
            })

        measurement_pairs.append({
            "pair_id": f"loza2026-{trial_slug}-maternal-fetal-ph-pair",
            "pair_type": "interface_sides",
            "linkage_basis": "source_explicit",
            "source_artifact_id": source["artifact_id"],
            "members": [
                {"record_id": m_ph_id, "role": "maternal_reservoir"},
                {"record_id": f_ph_id, "role": "fetal_reservoir"},
            ],
            "source_locator": f"{base_locator}, col 4: pH maternal/fetal reservoirs",
            "note": (
                f"Table 1 row {row_idx} ({trial_id}) explicitly reports maternal and fetal reservoir "
                "pH for the same perfused human placental cotyledon."
            ),
        })

        # 4. Fetal artery pressure (within-trial mean +/- SD)
        observations.append({
            "schema_version": 1,
            "record_id": f"loza2026-{trial_slug}-fetal-artery-pressure",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "partial_fetal_support",
            "developmental_interval": dict(common_interval),
            "model_system": dict(common_model),
            "assay": {
                "name": "Fetal artery inflow pressure monitored every 15 min at 4 mL/min (Table 1)",
                "endpoint": "fetal_artery_pressure",
                "unit": "mmHg",
                "measurement_role": "function",
                "functional_evidence_class": "direct_function_measurement",
            },
            "independent_unit": dict(common_unit),
            "observation": {
                "value": press_mean,
                "measurement_time": None,
                "measurement_time_unit": "every 15 min over 3 h closed-circuit perfusion",
                "comparator_id": None,
                "replicate_role": "summary_only",
                "summary_statistic": {
                    "kind": "mean_sd",
                    "mean": press_mean,
                    "standard_deviation": press_sd,
                    "reported_sample_size": 1,
                    "sample_size_scope": (
                        f"Within-{trial_id} repeated 15-min fetal arterial pressure readings "
                        "(checkpoint window >10 and <70 mmHg; exact reading count not tabulated)."
                    ),
                    "sample_size_source_locator": f"{base_locator}, col 6; Methods 2.2",
                    "source_literal": press_lit,
                },
                "measurement_conditions": [
                    {"name": "fetal_flow_rate", "value": "4", "unit": "mL/min",
                     "source_locator": "Methods 2.2"},
                    {"name": "maternal_flow_rate", "value": "12", "unit": "mL/min",
                     "source_locator": "Methods 2.2"},
                ],
            },
            "source": dict(source),
            "source_locator": f"{base_locator}, col 6: Fetal artery pressure (mmHg)",
            "limitations": list(LIMITS),
        })

    cohort_coverage = [
        {
            "coverage_id": "loza2026-all-collected-placentas-disposition",
            "source_artifact_id": source["artifact_id"],
            "population_frame": "Term uncomplicated singleton placentas collected after scheduled cesarean delivery (UConn John Dempsey Hospital).",
            "counted_entity_kind": "other",
            "counted_entity_label": "Collected human term placentas attempted for ex-vivo cotyledon perfusion",
            "group_label_status": "reported",
            "reported_group_label": "All collected placentas (n = 7)",
            "endpoint_label": "Successful 3 h ex-vivo human placental cotyledon perfusion",
            "measurement_window": "Delivery through cannulation (<=30 min), 40 min pre-phase, and 3 h closed-circuit perfusion",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 7,
                "value_status": "reported",
                "reported_label": "Seven placentas collected after scheduled cesarean delivery",
                "source_locator": "Methods 2.1 and Results opening paragraph",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Three integrity checkpoints: no macroscopic rupture with confirmed fetal vein flow; fetal artery pressure >10 and <70 mmHg; maternal/fetal reservoir pH 7.2-7.4.",
            "selection_definition_source_locator": "Methods 2.2 (Checkpoints 1-3) and Results opening paragraph",
            "selection_statements": [
                {
                    "text": "Seven placentas were collected: five met criteria for successful perfusion (Trials 1-5); two were excluded (1 failed fetal vasculature cannulation; 1 inability to maintain fetal artery pressure).",
                    "source_locator": "Results opening paragraph",
                },
            ],
            "declarations": [
                {
                    "category": "retained",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Successfully perfused placentas (Trials 1-5)",
                    "source_locator": "Results opening paragraph; Table 1",
                    "note": "Only Trials 4 and 5 (n = 2) included maternal-reservoir analyte sampling.",
                },
                {
                    "category": "excluded",
                    "value": 2,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Placentas excluded when perfusion integrity could not be established",
                    "source_locator": "Results opening paragraph",
                    "note": "1 unsuccessful fetal vasculature cannulation; 1 inability to maintain fetal arterial pressure within physiologic range.",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "loza2026-human-placental-perfusion-table1-candidate",
        "title": "Loza et al. (2026, PMC13505339) Table 1 individual ex-vivo human placental perfusion audit (candidate)",
        "source_revision": {
            "revision_id": "loza2026-pmc13505339-jats-2026-12-06",
            "citation": (
                "Loza A, Lotfi A, Wagner R, Aksenov A, Shields A (2026), Pregnancy "
                "(epub 2026-08-25). DOI 10.1002/pmf2.70363; PMID 42643799; PMC13505339."
            ),
            "source_kind": "peer_reviewed_human_invitro",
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
    return cells, trial_summaries, dataset


def audit_loza_source(source_path: Path, output: Path) -> dict:
    """Audit locally pinned PMC13505339 XML and publish a strict receipt-backed bundle."""
    path = Path(source_path)
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file():
        raise InputError(f"Loza XML source must be a regular non-symlink file: {path}")
    with path.open("rb") as stream:
        raw = stream.read(MAX_XML_BYTES + 1)
    cells, trials, dataset = extract_loza(raw)

    report = {
        "schema_version": 1,
        "review_status": "candidate",
        "human_review": "pending",
        "author_contacted": False,
        "model_calibration_performed": False,
        "biological_validation_claim": False,
        "source": {
            "citation": "Loza A, Lotfi A, Wagner R, Aksenov A, Shields A. Xenobiotic transfer of onabotulinumtoxinA using an ex vivo human placental perfusion model: A pilot study. Pregnancy. 2026; DOI: 10.1002/pmf2.70363.",
            "doi": "10.1002/pmf2.70363",
            "pmid": "42643799",
            "pmcid": "PMC13505339",
            "article_url": ARTICLE_URL,
            "source_url": SOURCE_URL,
            "license": LICENSE_NOTE,
            "sha256": SOURCE_SHA256,
            "size_bytes": len(raw),
        },
        "counts": {
            "placentas_collected": 7,
            "placentas_retained": 5,
            "placentas_excluded": 2,
            "maternal_analyte_sampled_trials": 2,
            "table1_literal_cells": len(cells),
            "validated_observations": len(dataset["observations"]),
            "validated_measurement_pairs": len(dataset["measurement_pairs"]),
            "cohort_coverage_records": len(dataset["cohort_coverage"]),
            "missing_fetal_timepoints_reported_in_fig3": 3,
        },
        "perfusion_comparability_gaps": {
            "antipyrine_concentrations_tabulated": False,
            "per_cotyledon_volumes_tabulated": False,
            "cotyledon_weight_or_surface_area_tabulated": False,
            "fluid_loss_or_mass_balance_tabulated": False,
            "maternal_sampling_asymmetry": "Maternal samples analyzed only in Trials 4 and 5 (n = 2 of 5).",
            "missing_fetal_timepoints": [
                "Trial 1 fetal sample (30 min)",
                "Trial 4 fetal sample (30 min)",
                "Trial 5 fetal sample (60 min)",
            ],
            "trial_2_antipyrine_anomaly": (
                "Results report steady antipyrine rise over 90 min followed by a sharp decline "
                "before steady state in Trial 2, with no Trial 2 maternal reservoir sample."
            ),
        },
        "trials": trials,
        "limits": list(LIMITS),
    }

    lines = [
        "# Loza et al. (2026, PMC13505339) human ex-vivo placental perfusion Table 1 audit",
        "",
        "AI-assisted extraction; **human source review pending**. No author contacted. "
        "Primary article declares CC BY-NC 4.0; raw JATS XML is verified locally without Git redistribution.",
        "",
        f"Source: [Loza et al., Pregnancy 2026]({ARTICLE_URL}) (`PMC13505339`, PMID `42643799`).",
        "",
        "- **All-start cohort disposition:** `7` collected → `5` retained (`71.4%`) + `2` excluded (`1` failed fetal cannulation, `1` inability to maintain fetal arterial pressure).",
        "- **Maternal sampling asymmetry:** Maternal reservoir analytes collected in `2/5` trials only (`Trial 4` and `Trial 5`).",
        "- **Missing fetal time points (Figure 3 caption):** `Trial 1 (30 min)`, `Trial 4 (30 min)`, `Trial 5 (60 min)`.",
        "- **Perfusion comparability gap:** Zero tabulated antipyrine concentrations, reservoir volumes, cotyledon weights/areas, or mass-balance recoveries.",
        "",
        "## Table 1 individual trials (30 literal cells)",
        "",
        "| Trial | GA (dGA) | Cannulation (min) | Maternal pH | Fetal pH | Dosing | Fetal artery pressure (mmHg) | Maternal sampled |",
        "| --- | --- | ---: | --- | --- | --- | --- | --- |",
    ]
    for tr in trials:
        lines.append(
            f"| {tr['trial_id']} | {tr['gestational_age_literal']} ({tr['gestational_age_days']}) | "
            f"{tr['cannulation_latency_min']} | {tr['maternal_ph_mean']:.2f} ± {tr['maternal_ph_sd']:.2f} | "
            f"{tr['fetal_ph_mean']:.2f} ± {tr['fetal_ph_sd']:.2f} | {tr['dosing_literal']} | "
            f"{tr['fetal_artery_pressure_mean_mmhg']:.0f} ± {tr['fetal_artery_pressure_sd_mmhg']:.0f} | "
            f"{'yes' if tr['maternal_reservoir_sampled'] else 'no'} |"
        )
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in LIMITS)

    metadata = {
        "source_sha256": SOURCE_SHA256,
        "source_review_status": "candidate",
        "n_endpoints": len(cells),
        "n_reported_unit_ids": len(trials),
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
        "trial_summaries.csv": csv_bytes(list(trials[0]), trials),
        "loza_audit_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-loza-source --source <external-pinned-source.xml> --out <new-dir>"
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
    audit_loza_source(arguments.source, arguments.out)
