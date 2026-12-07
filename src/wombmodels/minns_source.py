"""Offline source-cell audit for Minns et al. (2026, PMC13669406), without a model fit.

Extracts all 28 literal Table 1 cells (7 blood-gas/acid-base/hematologic rows x
4 conditions) from the locally pinned Europe PMC JATS XML of the SickKids /
University of South Australia fetal-sheep MRI hyperoxia and phenylephrine
shunting study (Biology of Reproduction 2026; 115(4):1281-1291), preserves
reported mean +/- SD values, Bonferroni post-hoc superscripts, omnibus P-values,
and sample-size shifts verbatim, and emits a candidate observation dataset
validated through ``observations.validate_dataset``.

Although the primary article declares CC BY 4.0, raw JATS bytes are verified
locally in untracked ``artifacts/`` and are never redistributed in Git. No
physiological setpoint, hemodynamic model fit, clinical claim, or biological
gate movement is made.
"""
from __future__ import annotations

import math
import re
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "minns-2026-fetal-sheep-mri-2026-12-06", "PMC13669406.fullTextXML.xml")
)
SOURCE_SHA256 = "e9b5c9ca3a0407d037512c34f22c468354faf4c95cd3aa3760be4826f1e114c1"
SOURCE_BYTES = 144_343
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1093/biolre/ioag165"
SOURCE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC13669406/fullTextXML"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

CONDITIONS = (
    ("conscious", "Conscious(n = 7)", 7,
     "Pre-anesthesia conscious fetal femoral-artery blood gas (n = 7; one sample missing due to technical issues)"),
    ("normoxia", "Normoxia(n = 8)", 8,
     "Anesthetized MRI normoxia baseline (n = 8; maternal O2 titrated toward conscious physiology)"),
    ("hyperoxia", "Hyperoxia(n = 8)", 8,
     "Anesthetized MRI maternal hyperoxia (n = 8)"),
    ("hyperoxia_pe", "Hyperoxia + PE(n = 8)", 8,
     "Anesthetized MRI maternal hyperoxia plus fetal phenylephrine infusion (n = 8)"),
)

LIMITS = [
    "Acute anesthetized in-utero fetal sheep MRI study (n = 8 Merino singleton fetuses: 3 males, 5 females; catheterized 116-117 dGA; scanned under maternal diazepam/ketamine/isoflurane anesthesia at 120-124 dGA [Methods text states 123-124 dGA]); not an artificial placenta or chronic ectogenesis trial.",
    "Conscious -> MRI Normoxia anesthesia induction itself lowers arterial pH significantly (7.381 ± 0.015a -> 7.292 ± 0.042b, P < 0.0001) and shifts PaCO2 (50.3 -> 54.7 mmHg) and lactate (1.40 -> 1.93 mmol/L) before hyperoxia or phenylephrine is administered.",
    "Table 1 Conscious blood-gas denominator is n = 7 (one sample missing due to technical issues), and Figure 3 Hyperoxia + PE vessel-flow denominator drops to n = 7 (incomplete vessel acquisition in one fetus).",
    "Table 1 Lactate prints omnibus mixed-effect P = 0.0082 while every condition carries the identical Bonferroni letter 'a' (1.40 ± 0.37a, 1.93 ± 0.46a, 1.94 ± 0.50a, 2.73 ± 1.01a), indicating no pairwise contrast survived Bonferroni correction despite the significant omnibus P-value.",
    "Per-fetus raw blood-gas and MRI flow/oximetry tables are not bundled in the published JATS XML (Figures 1-4 are plotted graphics; Data Availability notes MRI images are available upon request; no author contacted). Only Table 1's 28 arm-level mean ± SD cells are extracted here.",
    "Directly illustrates T35's core discrimination theme empirically in fetal sheep: Hyperoxia + phenylephrine increases arterial PaO2 (18.5 -> 31.2 mmHg), SaO2 (54.6 -> 74.8%), ductus venosus flow, and overall fetal DO2, yet decreases carotid flow and cerebral DO2 while ductus venosus/umbilical vein shunt proportion remains unchanged.",
    "Source transcription is AI-assisted and remains a candidate for human review. No author contact, physiological setpoint, clinical claim, or biological gate change is made.",
]

_NUMBER_RE = r"[0-9]+(?:\.[0-9]+)?"


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _split_endpoint_unit(label: str) -> tuple[str, str]:
    match = re.fullmatch(r"(.+) \(([^()]+)\)", label)
    if match:
        return match.group(1), match.group(2)
    if label == "pH":
        return "pH", "pH units"
    return label, "dimensionless; no unit printed"


def _parse_mean_sd_bonferroni(literal: str) -> tuple[float, float, str]:
    """Parse exact Minns Table 1 'mean ± SD[letters]' syntax without dropping letters."""
    clean = literal.strip()
    match = re.fullmatch(rf"({_NUMBER_RE}) \u00b1 ({_NUMBER_RE})([a-z]*)", clean)
    if not match:
        raise InputError(f"Unsupported Minns Table 1 literal: {literal!r}")
    mean_val = float(match.group(1))
    sd_val = float(match.group(2))
    letters = match.group(3)
    if not (math.isfinite(mean_val) and math.isfinite(sd_val)) or sd_val < 0.0:
        raise InputError(f"Nonfinite or negative SD in literal {literal!r}")
    return mean_val, sd_val, letters


def _make_source() -> dict:
    return {
        "artifact_id": "minns2026-fetal-sheep-mri-jats",
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }


def extract_minns(raw: bytes) -> tuple[list[dict], dict, list[dict]]:
    """Extract all 28 Table 1 cells, validated candidate dataset, and condition-shift diagnostics."""
    if len(raw) != SOURCE_BYTES or len(raw) > MAX_XML_BYTES or sha256(raw) != SOURCE_SHA256:
        raise InputError("Minns source size/hash differs from the inspected PMC13669406 revision")
    root = ET.fromstring(raw)
    tables = {node.get("id"): node for node in root.findall(".//table-wrap")}
    if "TB1" not in tables:
        raise InputError("Expected Minns Table 1 (TB1) missing from JATS XML")

    t1 = tables["TB1"]
    thead_rows = [[_text(c) for c in tr] for tr in t1.findall("./table/thead/tr")]
    expected_head = [
        ["", "", "MRI", ""],
        ["", "Conscious(n = 7)", "Normoxia(n = 8)", "Hyperoxia(n = 8)", "Hyperoxia + PE(n = 8)", "P-value"],
    ]
    if thead_rows != expected_head:
        raise InputError("Minns Table 1 header differs from inspected revision")

    full_text = _text(root)
    if "One blood gas sample is missing in the conscious state due to technical issues." not in full_text:
        raise InputError("Expected Conscious n=7 missing-sample footnote missing")
    if "complete vessel acquisition was not achieved for one fetus" not in full_text:
        raise InputError("Expected Figure 3 n=7 technical-limitation note missing")

    tbody_rows = [[_text(c) for c in tr] for tr in t1.findall("./table/tbody/tr")]
    if len(tbody_rows) != 7:
        raise InputError(f"Expected 7 rows in Minns Table 1, got {len(tbody_rows)}")

    source = _make_source()
    cells: list[dict] = []
    observations: list[dict] = []
    diagnostics: list[dict] = []

    for row_idx, row in enumerate(tbody_rows, 1):
        if len(row) != 6:
            raise InputError("Minns Table 1 row does not have 6 cells")
        label = row[0]
        p_lit = row[5]
        endpoint, unit = _split_endpoint_unit(label)
        slug = re.sub(r"[^a-z0-9]+", "_", endpoint.lower()).strip("_")

        parsed_means: dict[str, float] = {}
        parsed_letters: dict[str, str] = {}
        for (cond_slug, cond_header, cond_n, cond_desc), literal in zip(CONDITIONS, row[1:5]):
            mean_val, sd_val, letters = _parse_mean_sd_bonferroni(literal)
            parsed_means[cond_slug] = mean_val
            parsed_letters[cond_slug] = letters
            record_id = f"minns2026-t1-row{row_idx:02d}-{slug}-{cond_slug}"
            locator = f"Table 1 (TB1), row {row_idx}: {label}; {cond_header}"
            notes = []
            if cond_slug == "conscious":
                notes.append("one_missing_sample_technical_issues")
            if letters:
                notes.append(f"bonferroni_group:{letters}")
            if endpoint == "Lactate" and p_lit == "0.0082":
                notes.append("omnibus_significant_but_identical_bonferroni_letters")
            cells.append({
                "record_id": record_id,
                "table_id": "TB1",
                "tbody_row": row_idx,
                "condition": cond_slug,
                "condition_header": cond_header,
                "source_endpoint_literal": label,
                "source_value_literal": literal,
                "parsed_mean": mean_val,
                "parsed_sd": sd_val,
                "bonferroni_group_letters": letters,
                "source_p_literal": p_lit,
                "reported_unit": unit,
                "reported_n": cond_n,
                "qualification_notes": ";".join(notes),
                "source_locator": locator,
            })

            conds = [
                {"name": "experimental_state", "value": cond_slug, "unit": "", "source_locator": locator},
                {"name": "omnibus_mixed_effect_p", "value": p_lit, "unit": "",
                 "source_locator": f"Table 1 (TB1), row {row_idx}, P-value column"},
            ]
            if letters:
                conds.append({
                    "name": "bonferroni_group_letters", "value": letters, "unit": "",
                    "source_locator": locator,
                })
            is_oxygen = endpoint in {"PaO2", "SaO2"}
            is_acid_base = endpoint in {"pH", "Lactate", "PaCO2"}
            observations.append({
                "schema_version": 1,
                "record_id": record_id,
                "evidence_status": "author_reported_summary",
                "species": "ovine",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": "In-utero fetal sheep MRI protocol (120-124 dGA; catheterized 116-117 dGA)",
                    "start": 120,
                    "end": 124,
                    "time_unit": "gestational days",
                    "stage_source_artifact_id": source["artifact_id"],
                },
                "model_system": {
                    "kind": "intact_organism",
                    "label": f"Minns 2026 in-utero Merino fetal sheep — {cond_desc}",
                },
                "assay": {
                    "name": "RAPIDPOINT 500 fetal femoral-artery blood gas (39 C corrected; Table 1)",
                    "endpoint": endpoint,
                    "unit": unit,
                    "measurement_role": (
                        "function" if is_oxygen else "adverse_effect" if is_acid_base else "other"
                    ),
                    "functional_evidence_class": (
                        "direct_function_measurement" if is_oxygen else "biological_response_proxy"
                    ),
                },
                "independent_unit": {
                    "kind": "not_reported",
                    "id": None,
                    "parent_id": None,
                    "hierarchy_note": (
                        "Table 1 reports condition-level mean ± SD across n=7 (Conscious) or n=8 (MRI) "
                        "fetal sheep; per-fetus raw blood-gas values are not tabulated in the JATS XML."
                    ),
                },
                "observation": {
                    "value": mean_val,
                    "measurement_time": None,
                    "measurement_time_unit": "prior to commencement of each MRI scan state",
                    "comparator_id": (
                        None if cond_slug == "conscious"
                        else f"minns2026-t1-row{row_idx:02d}-{slug}-conscious"
                        if cond_slug == "normoxia"
                        else f"minns2026-t1-row{row_idx:02d}-{slug}-normoxia"
                    ),
                    "replicate_role": "summary_only",
                    "summary_statistic": {
                        "kind": "mean_sd",
                        "mean": mean_val,
                        "standard_deviation": sd_val,
                        "reported_sample_size": cond_n,
                        "sample_size_scope": (
                            "Conscious state n=7 of 8 singleton fetal sheep (one sample missing due to technical issues)."
                            if cond_slug == "conscious"
                            else "All n=8 singleton fetal sheep (3 males, 5 females) during anesthetized MRI state."
                        ),
                        "sample_size_source_locator": f"Table 1 header ({cond_header}) and Table 1 footnote.",
                        "source_literal": literal,
                    },
                    "measurement_conditions": conds,
                },
                "source": dict(source),
                "source_locator": locator,
                "limitations": list(LIMITS),
            })

        distinct_letters = sorted(set(parsed_letters.values()) - {""})
        diagnostics.append({
            "endpoint": endpoint,
            "unit": unit,
            "omnibus_p_literal": p_lit,
            "conscious_mean": parsed_means["conscious"],
            "normoxia_mean": parsed_means["normoxia"],
            "hyperoxia_mean": parsed_means["hyperoxia"],
            "hyperoxia_pe_mean": parsed_means["hyperoxia_pe"],
            "delta_anesthesia_normoxia_minus_conscious": round(
                parsed_means["normoxia"] - parsed_means["conscious"], 6,
            ),
            "delta_hyperoxia_pe_minus_normoxia": round(
                parsed_means["hyperoxia_pe"] - parsed_means["normoxia"], 6,
            ),
            "delta_hyperoxia_pe_minus_conscious": round(
                parsed_means["hyperoxia_pe"] - parsed_means["conscious"], 6,
            ),
            "bonferroni_letters_sequence": ",".join(
                parsed_letters[c[0]] or "-" for c in CONDITIONS
            ),
            "omnibus_sig_no_posthoc_letter_split": (
                p_lit not in {"0.6767"} and len(distinct_letters) <= 1
            ),
        })

    if len(cells) != 28 or len(observations) != 28:
        raise InputError(f"Expected 28 Minns Table 1 cells, got {len(cells)}")

    artifact = {**source, "local_path": SOURCE_PATH}
    dataset = {
        "schema_version": 1,
        "dataset_id": "minns2026-fetal-sheep-mri-shunt-candidate",
        "title": "Minns et al. (2026) fetal sheep MRI hyperoxia + phenylephrine — Table 1 source-cell intake",
        "source_revision": {
            "revision_id": "minns2026-pmc13669406-jats-2026-12-06",
            "citation": (
                "Minns JA, Darby JRT, Cho SKS, Saini BS, Holman SL, Macgowan CK, Seed M, Morrison JL "
                "(2026), Biology of Reproduction 115(4):1281-1291 (epub 2026-08-04). "
                "DOI 10.1093/biolre/ioag165; PMID 42550489; PMC13669406."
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
    return cells, dataset, diagnostics


def audit_minns_source(source_path: Path, output: Path) -> dict:
    """Publish a strict, receipt-verified source-cell audit bundle for Minns et al. (2026)."""
    path = Path(source_path)
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file():
        raise InputError("Source must be a regular nonsymlink file")
    with path.open("rb") as stream:
        raw = stream.read(MAX_XML_BYTES + 1)
    cells, dataset, diagnostics = extract_minns(raw)

    lactate_flag = any(
        row["endpoint"] == "Lactate" and row["omnibus_sig_no_posthoc_letter_split"]
        for row in diagnostics
    )
    qualification = {
        "review_status": "candidate",
        "human_review": "pending",
        "license": LICENSE_NOTE,
        "cohort_total_fetuses": 8,
        "cohort_sex_breakdown": {"male": 3, "female": 5},
        "table1_conscious_n": 7,
        "table1_mri_states_n": 8,
        "figure3_hyperoxia_pe_n": 7,
        "n_table1_cells_extracted": len(cells),
        "n_endpoints": 7,
        "n_conditions": 4,
        "lactate_omnibus_sig_without_posthoc_letter_split": lactate_flag,
        "gestational_age_text_variance": {
            "abstract": "120-124 days gestation",
            "mri_protocol_methods": "123-124d GA",
        },
        "raw_per_fetus_table_in_jats": False,
        "n_transitions": 0,
        "n_measurement_pairs": 0,
        "limits": list(LIMITS),
    }

    lines = [
        "# Minns et al. (2026, PMC13669406) fetal-sheep MRI hyperoxia/shunting source-cell audit",
        "",
        "AI-assisted extraction; **human source review pending**. No author contacted. "
        "Primary article declares CC BY 4.0; raw JATS XML is verified locally without Git redistribution.",
        "",
        f"Source: [Minns et al., Biol Reprod 2026]({ARTICLE_URL}) (`PMC13669406`, PMID `42550489`).",
        "",
        "## Table 1 blood-gas and acid-base condition-shift summary (28 cells)",
        "",
        "| Endpoint (unit) | Conscious (n=7) | Normoxia (n=8) | Hyperoxia (n=8) | Hyperoxia + PE (n=8) | Omnibus P | Bonferroni letters | Delta (Anesthesia) | Delta (H+PE vs Conscious) |",
        "| --- | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: |",
    ]
    for row in diagnostics:
        lines.append(
            f"| {row['endpoint']} ({row['unit']}) | {row['conscious_mean']} | {row['normoxia_mean']} | "
            f"{row['hyperoxia_mean']} | {row['hyperoxia_pe_mean']} | {row['omnibus_p_literal']} | "
            f"{row['bonferroni_letters_sequence']} | {row['delta_anesthesia_normoxia_minus_conscious']:+.3f} | "
            f"{row['delta_hyperoxia_pe_minus_conscious']:+.3f} |"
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
        "endpoint_cells.csv": csv_bytes(list(cells[0]), cells),
        "condition_diagnostics.csv": csv_bytes(list(diagnostics[0]), diagnostics),
        "qualification.json": json_bytes(qualification),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-minns-source --source <external-pinned-source.xml> --out <new-dir>"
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
    audit_minns_source(arguments.source, arguments.out)
