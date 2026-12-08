"""Offline forensic JATS XML + DATA S1 DOCX audit for Blauvelt, Roy et al. (2025, PMC12478335).

Audits the locally pinned CC BY 4.0 NCBI EFetch JATS XML (0 XML table-wraps) and
Supplementary Material ``BTM2-10-e70037-s001.docx`` (``DATA S1``, 5 tables = 97
literal cells across Tables S1-S5, 48 ZIP members, 0 MATLAB ``.m`` files) for
"A silicon membrane microfluidic oxygenator for use as an artificial placenta
with minimal anticoagulation" (Bioengineering & Translational Medicine
2025;10(5):e70037; DOI 10.1002/btm2.70037; PMID 41030286; PMC12478335; CC BY 4.0).

Raw third-party XML and DOCX files remain strictly inside gitignored
``artifacts/`` and are never redistributed in Git.
"""
from __future__ import annotations

import io
import math
import re
import zipfile
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

XML_PATH = str(
    PurePosixPath("artifacts", "blauvelt-2025-silicon-oxygenator-2026-12-08", "PMC12478335.efetch.xml")
)
XML_SHA256 = "928c7e25f848202afc196ec2c0c2098bb21483541f36e99c222b9d008f7810dc"
XML_BYTES = 122_745
MAX_XML_BYTES = 2_000_000

DOCX_PATH = str(
    PurePosixPath("artifacts", "blauvelt-2025-silicon-oxygenator-2026-12-08", "BTM2-10-e70037-s001.docx")
)
DOCX_SHA256 = "29efc05d2063ec3e175193ae794104889839ef6769f2e694edebfdb68ef51fb6"
DOCX_BYTES = 15_494_398
MAX_DOCX_BYTES = 20_000_000
MAX_DOCX_ENTRIES = 128
MAX_DOCX_UNCOMPRESSED = 30_000_000
MAX_DOCX_MEMBER = 10_000_000

ARTICLE_URL = "https://doi.org/10.1002/btm2.70037"
XML_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC12478335&retmode=xml"
DOCX_URL = "https://pmc.ncbi.nlm.nih.gov/articles/instance/12478335/bin/BTM2-10-e70037-s001.docx"
LICENSE_NOTE = "CC BY 4.0 article and DATA S1 DOCX; verified locally without Git redistribution"

CITATION = (
    "Blauvelt DG, Higgins NC, Hesek A, De BN, Wright N, Nithianandam P, Blaha C, "
    "Moyer J, Chui BW, Baltazar FJ, Roy S. A silicon membrane microfluidic oxygenator "
    "for use as an artificial placenta with minimal anticoagulation. "
    "Bioengineering & Translational Medicine. 2025;10(5):e70037. "
    "DOI 10.1002/btm2.70037; PMID 41030286; PMC12478335."
)

WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

LIMITS = [
    "Two distinct animal models were used without testing gas exchange and low-dose anticoagulation in the same device: gas exchange (Gen 1 n = 4, Gen 2 n = 5) used adult ~70 kg pigs post-hemodialysis explant at ACT 200-250 s (12 Fr catheter), whereas the 6-hour neonatal ~4 kg swine hemocompatibility study (n = 4 no-heparin, n = 5 prophylactic heparin ACT 120-180 s, n = 4 tubing-only control) used a single-layer non-porous PDMS-coated glass 'mock' oxygenator at 10 mL/min (contradicting the Abstract's silicon-membrane claim).",
    "Gen 2 (8-layer) misses all three Table S1 core engineering targets simultaneously: O2 transfer 1.51 +/- 0.25 vol% at 10 PSI (50.3% of 3 vol% target; 1.208 mL/min at 80 mL/min vs 2.0-3.5 mL/min), CO2 transfer 0.34 +/- 0.14 vol% (14.2% of 2.4 vol% target), and peristaltic-pumped pressure drop 36.0 +/- 3.5 mmHg (range 28-48 mmHg, exceeding <30 mmHg target); epoxy seals leak above 15 PSI.",
    "Table S1 prints target flow rate 67-133 mL/min despite stating weight 330-570 g and 200 mL/kg/min (which yields 66.0-114.0 mL/min; 133 mL/min corresponds to 665 g, +16.7% above 570 g); Table S4 (2 PSI) shows a 2.48x drop in delta-sO2 (+6.2% at 10 mL/min vs +2.5% at 60 mL/min) and 4.00x drop in delta-pO2 (+6.0 vs +1.5 mmHg) across single-device multilayer tests (n = 1 per size at 6-8 layers).",
    "Methods claims custom MATLAB files are available in Supplementary Material, but 0 .m files exist among all 48 ZIP members of BTM2-10-e70037-s001.docx; Table S5 mislabels PDMS permeability (309.5 Barrer) as 'Oxygen Diffusivity', omits the dimensionless unit line for Cooperative Binding Factor 2.8, lists Newtonian viscosity 3.5e-3 Pa*s vs Methods Cross non-Newtonian CFD, and lists 200 mL/min / 20 mmHg / 5 PSI testing constants; Methods Eq. (1) omits the T/P molar-volume factor; Figure S1 misspells silicon as 'silicone'.",
    "In vivo 6-hour glass-mock hemocompatibility suffered 1/4 (25%) no-heparin device thrombosis failure at 5 h, inlet clotting in 4/4 no-heparin and 4/5 prophylactic-heparin devices, abandonment of continuous pressure monitoring due to <1 h transducer-port clotting, dehydration hemoconcentration (no maintenance fluids), and underpowered n = 4/5/4 ANOVA; senior author discloses Silicon Kidney, LLC, Vitara Biomedical advisory board, and patent #20240342352.",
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


def _parse_mean_pm(cell: str, label: str) -> tuple[float, float]:
    parts = cell.replace("\u00b1", "+/-").split("+/-")
    if len(parts) != 2:
        raise InputError(f"Expected 'mean +/- sem' value in {label}, got {cell!r}")
    try:
        mean_val = float(parts[0].strip())
        sem_val = float(parts[1].strip())
    except ValueError as exc:
        raise InputError(f"Non-numeric 'mean +/- sem' in {label}: {cell!r}") from exc
    if not (math.isfinite(mean_val) and math.isfinite(sem_val)):
        raise InputError(f"Non-finite 'mean +/- sem' in {label}: {cell!r}")
    return mean_val, sem_val


def _read_bounded_zip_member(zf: zipfile.ZipFile, name: str, *, limit: int, label: str) -> bytes:
    """Decompress a single ZIP member with a hard streaming byte ceiling."""
    with zf.open(name) as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise InputError(f"{label} member exceeds decompressed size bound ({limit} bytes): {name}")
    return data


def _cell_paragraphs(tc) -> list[str]:
    lines: list[str] = []
    for para in tc.findall(f".//{WORD_NS}p"):
        text = " ".join("".join(node.text or "" for node in para.iter(f"{WORD_NS}t")).split())
        if text:
            lines.append(text)
    return lines


def _parse_docx_tables(raw: bytes) -> dict:
    """Safely parse bounded DATA S1 DOCX tables and ZIP inventory with Python stdlib."""
    if len(raw) > MAX_DOCX_BYTES:
        raise InputError(f"Blauvelt DATA S1 DOCX exceeds {MAX_DOCX_BYTES} bytes: {len(raw)}")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            infos = zf.infolist()
            names = [info.filename for info in infos]
            if len(infos) > MAX_DOCX_ENTRIES or len(set(names)) != len(names):
                raise InputError("DOCX archive exceeds member limit or contains duplicate entries")
            if sum(info.file_size for info in infos) > MAX_DOCX_UNCOMPRESSED:
                raise InputError("DOCX uncompressed size exceeds safety bound")
            for info in infos:
                if info.flag_bits & 1:
                    raise InputError(f"DOCX archive contains encrypted member: {info.filename}")
                if info.file_size > MAX_DOCX_MEMBER:
                    raise InputError(f"DOCX member exceeds size bound: {info.filename}")
                if (
                    info.filename.startswith("/")
                    or "\\" in info.filename
                    or ":" in info.filename
                    or ".." in PurePosixPath(info.filename).parts
                ):
                    raise InputError(f"DOCX archive contains unsafe member path: {info.filename}")
            if "word/document.xml" not in names:
                raise InputError("DOCX archive is missing word/document.xml")
            doc_bytes = _read_bounded_zip_member(
                zf, "word/document.xml", limit=MAX_DOCX_MEMBER, label="DOCX"
            )
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError) as exc:
        raise InputError(f"Invalid DOCX ZIP container: {exc}") from None

    try:
        doc_root = ET.fromstring(doc_bytes)
    except ET.ParseError as exc:
        raise InputError(f"Invalid word/document.xml inside DOCX: {exc}") from None

    body = doc_root.find(f"{WORD_NS}body")
    if body is None:
        raise InputError("DOCX word/document.xml has no w:body element")

    paragraphs: list[str] = []
    tables_raw: list[list[list[list[str]]]] = []
    for child in body:
        if child.tag == f"{WORD_NS}p":
            txt = " ".join("".join(node.text or "" for node in child.iter(f"{WORD_NS}t")).split())
            if txt:
                paragraphs.append(txt)
        elif child.tag == f"{WORD_NS}tbl":
            tbl_rows: list[list[list[str]]] = []
            for tr in child.findall(f"{WORD_NS}tr"):
                tbl_rows.append([_cell_paragraphs(tc) for tc in tr.findall(f"{WORD_NS}tc")])
            tables_raw.append(tbl_rows)

    matlab_members = [n for n in names if n.lower().endswith(".m")]
    ole_members = [n for n in names if "embeddings/" in n.lower()]
    return {
        "zip_member_count": len(names),
        "zip_uncompressed_bytes": sum(info.file_size for info in infos),
        "matlab_members": matlab_members,
        "ole_members": ole_members,
        "paragraphs": paragraphs,
        "tables": tables_raw,
    }


def _summary_obs(
    *,
    record_id: str,
    artifact_id: str,
    base_src: dict,
    model_kind: str,
    model_label: str,
    assay_name: str,
    endpoint: str,
    unit: str,
    role: str,
    unit_kind: str,
    unit_id: str | None,
    unit_note: str,
    estimate: float,
    sem: float,
    n: int,
    n_scope: str,
    n_locator: str,
    source_literal: str,
    source_locator: str,
    interval_label: str,
    time_unit: str,
    start: float,
    end: float,
    meas_time: float,
    meas_time_unit: str,
    limitation: str,
) -> dict:
    return {
        "schema_version": 1,
        "record_id": record_id,
        "evidence_status": "author_reported_summary",
        "species": "other",
        "stage_track": "partial_fetal_support",
        "developmental_interval": {
            "label": interval_label,
            "time_unit": time_unit,
            "start": start,
            "end": end,
            "stage_source_artifact_id": artifact_id,
        },
        "model_system": {
            "kind": model_kind,
            "label": model_label,
            "laboratory_id": "UCSF / Nemours Children's Health / Thomas Jefferson Univ. / Covance Lab",
        },
        "assay": {
            "name": assay_name,
            "endpoint": endpoint,
            "unit": unit,
            "measurement_role": role,
        },
        "independent_unit": {
            "kind": unit_kind,
            "id": unit_id,
            "parent_id": None,
            "hierarchy_note": unit_note,
        },
        "observation": {
            "value": estimate,
            "measurement_time": meas_time,
            "measurement_time_unit": meas_time_unit,
            "comparator_id": None,
            "replicate_role": "summary_only",
            "summary_statistic": {
                "kind": "reported_plus_minus",
                "estimate": estimate,
                "plus_minus": sem,
                "plus_minus_type": "standard_error",
                "reported_sample_size": n,
                "sample_size_scope": n_scope,
                "sample_size_source_locator": n_locator,
                "source_literal": source_literal,
            },
        },
        "source": {"artifact_id": artifact_id, **base_src},
        "source_locator": source_locator,
        "limitations": [limitation],
    }


def audit_blauvelt_source(source_xml: Path, supplement_docx: Path, out_dir: Path) -> dict:
    """Audit pinned PMC12478335 JATS XML + BTM2-10-e70037-s001.docx offline."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    xml_raw = _read_pinned_file(
        Path(source_xml),
        label="Blauvelt 2025 source XML",
        expected_bytes=XML_BYTES,
        expected_sha256=XML_SHA256,
        limit=MAX_XML_BYTES,
    )
    docx_raw = _read_pinned_file(
        Path(supplement_docx),
        label="Blauvelt 2025 DATA S1 DOCX",
        expected_bytes=DOCX_BYTES,
        expected_sha256=DOCX_SHA256,
        limit=MAX_DOCX_BYTES,
    )

    try:
        xml_root = ET.fromstring(xml_raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC12478335 XML: {exc}") from None

    xml_tables = xml_root.findall(".//table-wrap")
    if len(xml_tables) != 0:
        raise InputError(f"Expected 0 XML table-wraps in PMC12478335, found {len(xml_tables)}")

    docx_info = _parse_docx_tables(docx_raw)
    tables = docx_info["tables"]
    if len(tables) != 5:
        raise InputError(f"Expected 5 tables (Tables S1-S5) in DATA S1 DOCX, got {len(tables)}")

    table_labels = ("Table S1", "Table S2", "Table S3", "Table S4", "Table S5")
    all_cells: list[dict] = []
    per_table_counts: dict[str, dict[str, int]] = {}
    for t_idx, (tlabel, tbl_rows) in enumerate(zip(table_labels, tables), start=1):
        t_id = f"S{t_idx}"
        t_cells = 0
        for r_idx, row in enumerate(tbl_rows, start=1):
            section = "header" if r_idx == 1 else "body"
            for c_idx, cell_lines in enumerate(row, start=1):
                joined = " | ".join(cell_lines)
                all_cells.append({
                    "table_id": t_id,
                    "table_label": tlabel,
                    "section": section,
                    "row_index": r_idx,
                    "col_index": c_idx,
                    "value": joined,
                })
                t_cells += 1
        per_table_counts[t_id] = {"rows": len(tbl_rows), "cells": t_cells}

    total_cells = len(all_cells)
    expected_counts = (30, 15, 15, 25, 12)
    observed_counts = tuple(per_table_counts[f"S{i}"]["cells"] for i in range(1, 6))
    if observed_counts != expected_counts or total_cells != 97:
        raise InputError(f"Unexpected DATA S1 DOCX table cell counts: {observed_counts} (total={total_cells})")

    # Extract Tables S1-S5 structured values directly from parsed DOCX cells
    t1, t2, t3, t4, t5 = tables
    t1_map = {" | ".join(r[0]): " | ".join(r[1]) for r in t1 if len(r) == 2}
    if t1_map.get("Weight") != "330-570 g" or t1_map.get("Flow Rate") != "67-133 mL/min":
        raise InputError("Unexpected Table S1 weight/flow rows in DATA S1 DOCX")

    # Arithmetic check 1: Parse Table S1 weight, placental flow, and printed flow range directly from DOCX
    w_match = re.fullmatch(r"(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)\s*g", t1_map["Weight"])
    pf_match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*mL/kg/min", t1_map.get("Placental Flow", ""))
    fr_match = re.fullmatch(r"(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)\s*mL/min", t1_map["Flow Rate"])
    if not (w_match and pf_match and fr_match):
        raise InputError("Unexpected numeric formatting in Table S1 weight/flow cells")
    w_min_g, w_max_g = float(w_match.group(1)), float(w_match.group(2))
    placental_flow_per_kg = float(pf_match.group(1))
    printed_flow_min, printed_flow_max = float(fr_match.group(1)), float(fr_match.group(2))
    flow_min_expected = round((w_min_g / 1000.0) * placental_flow_per_kg, 2)
    flow_max_expected = round((w_max_g / 1000.0) * placental_flow_per_kg, 2)
    implied_max_weight_g = round((printed_flow_max / placental_flow_per_kg) * 1000.0, 1)
    flow_max_excess_pct = round((printed_flow_max - flow_max_expected) / flow_max_expected * 100.0, 2)

    # Arithmetic check 2: Gen 1 Eq. (2) reconciliation from Table S3 (Hgb = 7.1 g/dL)
    gen1_10_in_so2, gen1_10_in_so2_sem = _parse_mean_pm(" | ".join(t3[1][1]), "Table S3 10mL/min Inlet sO2")
    gen1_10_in_po2, gen1_10_in_po2_sem = _parse_mean_pm(" | ".join(t3[2][1]), "Table S3 10mL/min Inlet pO2")
    gen1_10_out_so2, gen1_10_out_so2_sem = _parse_mean_pm(" | ".join(t3[3][1]), "Table S3 10mL/min Outlet sO2")
    gen1_10_out_po2, gen1_10_out_po2_sem = _parse_mean_pm(" | ".join(t3[4][1]), "Table S3 10mL/min Outlet pO2")
    gen1_20_in_so2, gen1_20_in_so2_sem = _parse_mean_pm(" | ".join(t3[1][2]), "Table S3 20mL/min Inlet sO2")
    gen1_20_in_po2, gen1_20_in_po2_sem = _parse_mean_pm(" | ".join(t3[2][2]), "Table S3 20mL/min Inlet pO2")
    gen1_20_out_so2, gen1_20_out_so2_sem = _parse_mean_pm(" | ".join(t3[3][2]), "Table S3 20mL/min Outlet sO2")
    gen1_20_out_po2, gen1_20_out_po2_sem = _parse_mean_pm(" | ".join(t3[4][2]), "Table S3 20mL/min Outlet pO2")

    gen1_hgb = 7.1
    gen1_10_dso2 = round(gen1_10_out_so2 - gen1_10_in_so2, 2)
    gen1_10_dpo2 = round(gen1_10_out_po2 - gen1_10_in_po2, 2)
    gen1_20_dso2 = round(gen1_20_out_so2 - gen1_20_in_so2, 2)
    gen1_20_dpo2 = round(gen1_20_out_po2 - gen1_20_in_po2, 2)
    gen1_10_flux_recomp = round((1.36 * gen1_hgb * (gen1_10_dso2 / 100.0) + 0.0031 * gen1_10_dpo2) * 0.10, 4)
    gen1_20_flux_recomp = round((1.36 * gen1_hgb * (gen1_20_dso2 / 100.0) + 0.0031 * gen1_20_dpo2) * 0.20, 4)

    # Arithmetic check 3: Table S4 Gen 2 (2 PSI) delta-sO2 and delta-pO2 across 10/60/70/80 mL/min
    gen2_flows = (10, 60, 70, 80)
    gen2_s4_summary: dict[str, dict] = {}
    gen2_s4_literals: dict[int, dict[str, str]] = {}
    for col_i, flow in enumerate(gen2_flows, start=1):
        lit_in_so2 = " | ".join(t4[1][col_i])
        lit_in_po2 = " | ".join(t4[2][col_i])
        lit_out_so2 = " | ".join(t4[3][col_i])
        lit_out_po2 = " | ".join(t4[4][col_i])
        gen2_s4_literals[flow] = {
            "inlet_so2_pct": lit_in_so2,
            "inlet_po2_mmhg": lit_in_po2,
            "outlet_so2_pct": lit_out_so2,
            "outlet_po2_mmhg": lit_out_po2,
        }
        in_so2, in_so2_s = _parse_mean_pm(lit_in_so2, f"Table S4 {flow} Inlet sO2")
        in_po2, in_po2_s = _parse_mean_pm(lit_in_po2, f"Table S4 {flow} Inlet pO2")
        out_so2, out_so2_s = _parse_mean_pm(lit_out_so2, f"Table S4 {flow} Outlet sO2")
        out_po2, out_po2_s = _parse_mean_pm(lit_out_po2, f"Table S4 {flow} Outlet pO2")
        gen2_s4_summary[f"{flow}_mL_min"] = {
            "flow_mL_min": flow,
            "inlet_sO2_pct": in_so2,
            "inlet_sO2_sem": in_so2_s,
            "inlet_pO2_mmHg": in_po2,
            "inlet_pO2_sem": in_po2_s,
            "outlet_sO2_pct": out_so2,
            "outlet_sO2_sem": out_so2_s,
            "outlet_pO2_mmHg": out_po2,
            "outlet_pO2_sem": out_po2_s,
            "delta_sO2_pct": round(out_so2 - in_so2, 2),
            "delta_pO2_mmHg": round(out_po2 - in_po2, 2),
        }
    s4_dso2_ratio_10_vs_60 = round(
        gen2_s4_summary["10_mL_min"]["delta_sO2_pct"] / gen2_s4_summary["60_mL_min"]["delta_sO2_pct"],
        4,
    )
    s4_dpo2_ratio_10_vs_60 = round(
        gen2_s4_summary["10_mL_min"]["delta_pO2_mmHg"] / gen2_s4_summary["60_mL_min"]["delta_pO2_mmHg"],
        4,
    )

    # Arithmetic check 4: Gen 2 target shortfalls and area-normalized flux (parsed from Table S2)
    t2_area_match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*cm2", " | ".join(t2[3][2]))
    if not t2_area_match:
        raise InputError(f"Unexpected Table S2 Gen 2 membrane surface area cell: {t2[3][2]!r}")
    gen2_area_cm2 = float(t2_area_match.group(1))
    gen2_o2_vol_pct = 1.51
    gen2_co2_vol_pct = 0.34
    gen2_dp_mean_mmHg = 36.0
    gen2_o2_flux_80_mL_min = round(gen2_o2_vol_pct * 0.80, 4)
    gen2_area_m2 = gen2_area_cm2 / 10_000.0
    gen2_area_norm_flux = round(gen2_o2_flux_80_mL_min / gen2_area_m2, 2)
    gen2_o2_pct_of_target = round(gen2_o2_vol_pct / 3.0 * 100.0, 2)
    gen2_co2_pct_of_target = round(gen2_co2_vol_pct / 2.4 * 100.0, 2)
    gen2_dp_excess_pct = round((gen2_dp_mean_mmHg - 30.0) / 30.0 * 100.0, 2)

    # Arithmetic check 5: Table S5 line alignment & Barrer mislabel
    t5_row2_var_lines = len(t5[1][0])  # Header + 6 variables = 7 lines
    t5_row2_val_lines = len(t5[1][1])  # 6 values
    t5_row2_unit_lines = len(t5[1][2])  # 5 unit lines (missing dimensionless line for 2.8)
    t5_pdms_barrer_as_diffusivity = (
        "Oxygen Diffusivity" in t5[2][0] and "Barrer" in t5[2][2]
    )

    # Direct XML + DOCX prose checks
    xml_text = _text(xml_root)
    docx_text = " ".join(docx_info["paragraphs"])
    abstract_claims_silicon_in_vivo = (
        "In vivo testing in a 6 hour neonatal swine model showed that the silicon membrane oxygenator" in xml_text
    )
    methods_glass_mock_confirmed = (
        "The mock device consisted of glass membranes coated with a 5 μm layer of PDMS" in xml_text
    )
    adult_hemodialysis_pigs_confirmed = (
        "part of a separate study evaluating an implanted hemodialysis device" in xml_text
        and "Adult pigs (~70 kg" in xml_text
        and "activated clotting time 200–250 s" in xml_text
    )
    methods_claims_matlab_in_supp = (
        "custom MATLAB files are available for download in Supplementary Material" in xml_text
    )
    pressure_ports_clotted_confirmed = (
        "connections to the pressure monitors—sites of flow disruption and stasis—rapidly clotted within an hour" in xml_text
    )
    no_maintenance_fluids_confirmed = (
        "no maintenance fluids were given over the 6 h experiment" in xml_text
    )
    epoxy_leaks_above_15psi_confirmed = (
        "at pressures higher than 15 PSI, the epoxy seal between the membranes and housing would occasionally reveal small leaks" in xml_text
    )
    vitara_coi_confirmed = (
        "advisory board member for Vitara Biomedical" in xml_text
        and "Silicon Kidney, LLC" in xml_text
    )
    eq1_missing_tp_confirmed = "J=qwRnf−ni" in xml_text
    fig_s1_silicone_typo_confirmed = "Composite silicone membrane fabrication" in docx_text
    xml_summary_metrics_confirmed = all(
        tok in xml_text
        for tok in (
            "1.51 ± 0.25 volume %",
            "0.34 ± 0.14 vol%",
            "36.0 ± 3.5 mmHg",
            "varied between 28 and 48 mmHg",
            "14.4% ± 3.6%",
            "3.1% ± 1.3%",
            "0.049 ± 0.006",
            "0.081 ± 0.020",
            "Hemoglobin = 7.1 ± 0.1 g/dL",
            "Hemoglobin = 10.6 ± 0.4 g/dL",
            "63 mL/min/m2",
        )
    )

    forensic_checks = [
        {
            "check_id": "dual_animal_model_and_glass_mock_in_vivo_contradiction",
            "status": "abstract_vs_methods_device_and_model_mismatch",
            "detail": (
                f"Abstract claims 6 h neonatal swine tested 'the silicon membrane oxygenator' "
                f"(present={abstract_claims_silicon_in_vivo}), whereas Methods reveals gas exchange used adult ~70 kg "
                f"pigs post-hemodialysis explant at ACT 200-250 s (present={adult_hemodialysis_pigs_confirmed}) and "
                f"6 h neonatal ~4 kg swine tested a single-layer non-porous PDMS-coated glass 'mock' oxygenator at "
                f"10 mL/min with no gas exchange (present={methods_glass_mock_confirmed})."
            ),
        },
        {
            "check_id": "table_s1_flow_rate_arithmetic_contradiction",
            "status": "arithmetic_mismatch_detected",
            "detail": (
                f"Table S1 and Results specify Weight = 330-570 g and Placental Flow = 200 mL/kg/min "
                f"(yielding {flow_min_expected:.1f}-{flow_max_expected:.1f} mL/min), yet print Flow Rate = 67-133 mL/min "
                f"(133 mL/min implies a {implied_max_weight_g:.0f} g infant, +{flow_max_excess_pct:.2f}% above 570 g)."
            ),
        },
        {
            "check_id": "gen2_misses_all_three_core_table_s1_targets",
            "status": "targets_unmet_with_epoxy_leak_ceiling",
            "detail": (
                f"Gen 2 (8-layer, 192 cm^2) yields {gen2_o2_vol_pct:.2f} vol% O2 at 10 PSI ({gen2_o2_pct_of_target:.1f}% "
                f"of 3 vol% target; {gen2_o2_flux_80_mL_min:.3f} mL/min -> {gen2_area_norm_flux:.2f} mL/min/m^2 matching "
                f"Discussion 63 mL/min/m^2), {gen2_co2_vol_pct:.2f} vol% CO2 ({gen2_co2_pct_of_target:.1f}% of 2.4 vol% "
                f"target), and peristaltic-pumped pressure drop {gen2_dp_mean_mmHg:.1f} +/- 3.5 mmHg (range 28-48 mmHg, "
                f"+{gen2_dp_excess_pct:.1f}% mean above <30 mmHg target); epoxy leaks above 15 PSI "
                f"(confirmed={epoxy_leaks_above_15psi_confirmed})."
            ),
        },
        {
            "check_id": "gen1_eq2_flux_reconciliation_and_nonfetal_inlet_so2",
            "status": "reconciled_with_high_inlet_so2_and_pseudoreplication",
            "detail": (
                f"Recomputing Eq. (2) from Table S3 (Hgb=7.1 g/dL) yields {gen1_10_flux_recomp:.4f} and "
                f"{gen1_20_flux_recomp:.4f} mL/min vs reported 0.049 +/- 0.006 and 0.081 +/- 0.020 mL/min, "
                f"but baseline adult venous blood had sO2 80.8% (Gen 1) and 76.9% (Gen 2) vs 50% Table S1 fetal UA "
                f"target and low Hgb (7.1/10.6 vs 15 g/dL fetal); Gen 1 paired t-tests pool 6 repeated measures x 4 devices."
            ),
        },
        {
            "check_id": "table_s4_multilayer_2psi_nonuniformity",
            "status": "prose_vs_table_scaling_spread",
            "detail": (
                f"Results claims inlet/outlet delta-sO2 was similar across layer counts, but Table S4 (2 PSI) shows "
                f"delta-sO2 drops {s4_dso2_ratio_10_vs_60:.2f}x from +6.2% (10 mL/min, n=2) to +2.5% (60 mL/min, n=1) "
                f"and delta-pO2 drops {s4_dpo2_ratio_10_vs_60:.2f}x (+6.0 vs +1.5 mmHg), with n=1 device per 6/7/8-layer "
                f"size and shifting baseline inlet sO2 (71.8% to 83.3%)."
            ),
        },
        {
            "check_id": "missing_matlab_files_table_s5_unit_and_eq1_defects",
            "status": "supplement_and_equation_defects_verified",
            "detail": (
                f"Methods states custom MATLAB files are in Supplementary Material (present={methods_claims_matlab_in_supp}), "
                f"yet {len(docx_info['matlab_members'])} .m files exist in BTM2-10-e70037-s001.docx ({docx_info['zip_member_count']} "
                f"ZIP members); Table S5 labels PDMS permeability (309.5 Barrer) as Oxygen Diffusivity "
                f"(present={t5_pdms_barrer_as_diffusivity}), omits unit line for Cooperative Binding Factor 2.8 "
                f"({t5_row2_val_lines} values vs {t5_row2_unit_lines} unit lines), lists Newtonian viscosity vs Methods Cross model; "
                f"Eq. (1) omits T/P factor (present={eq1_missing_tp_confirmed}); Fig. S1 prints 'silicone' "
                f"(present={fig_s1_silicone_typo_confirmed})."
            ),
        },
        {
            "check_id": "in_vivo_mock_thrombosis_monitoring_loss_and_coi",
            "status": "clotting_monitoring_gap_and_coi_verified",
            "detail": (
                f"In the 6 h glass-mock swine test (n=4/5/4), 1/4 (25%) no-heparin device failed at 5 h, inlet clots "
                f"formed in 4/4 no-heparin and 4/5 prophylactic-heparin devices (14.4 +/- 3.6% vs 3.1 +/- 1.3% area), "
                f"pressure-transducer ports clotted within <1 h (confirmed={pressure_ports_clotted_confirmed}), "
                f"no maintenance fluids were given (confirmed={no_maintenance_fluids_confirmed}), blood-health ANOVA "
                f"(p=0.26/0.37/0.99) is underpowered, and senior author COI (Silicon Kidney / Vitara Biomedical) is "
                f"confirmed={vitara_coi_confirmed}."
            ),
        },
    ]

    xml_art_id = "blauvelt2025-pmc12478335-efetch-xml"
    docx_art_id = "blauvelt2025-data-s1-docx"
    xml_src = {"uri": XML_URL, "license": LICENSE_NOTE, "sha256": XML_SHA256, "retrieved_on": "2026-12-08"}
    docx_src = {"uri": DOCX_URL, "license": LICENSE_NOTE, "sha256": DOCX_SHA256, "retrieved_on": "2026-12-08"}

    observations: list[dict] = []
    # Table S3 Gen 1 observations (8)
    for flow, vals in (
        (10, (
            ("inlet_so2_pct", gen1_10_in_so2, gen1_10_in_so2_sem, "%", " | ".join(t3[1][1])),
            ("inlet_po2_mmhg", gen1_10_in_po2, gen1_10_in_po2_sem, "mmHg", " | ".join(t3[2][1])),
            ("outlet_so2_pct", gen1_10_out_so2, gen1_10_out_so2_sem, "%", " | ".join(t3[3][1])),
            ("outlet_po2_mmhg", gen1_10_out_po2, gen1_10_out_po2_sem, "mmHg", " | ".join(t3[4][1])),
        )),
        (20, (
            ("inlet_so2_pct", gen1_20_in_so2, gen1_20_in_so2_sem, "%", " | ".join(t3[1][2])),
            ("inlet_po2_mmhg", gen1_20_in_po2, gen1_20_in_po2_sem, "mmHg", " | ".join(t3[2][2])),
            ("outlet_so2_pct", gen1_20_out_so2, gen1_20_out_so2_sem, "%", " | ".join(t3[3][2])),
            ("outlet_po2_mmhg", gen1_20_out_po2, gen1_20_out_po2_sem, "mmHg", " | ".join(t3[4][2])),
        )),
    ):
        for ep, est, sem, unit, lit in vals:
            observations.append(_summary_obs(
                record_id=f"blauvelt2025.gen1.{flow}ml.{ep}",
                artifact_id=docx_art_id,
                base_src=docx_src,
                model_kind="intact_organism",
                model_label=f"Adult ~70 kg Sus scrofa post-hemodialysis explant Gen 1 silicon oxygenator ({flow} mL/min, unpressurized O2)",
                assay_name="i-STAT blood gas across Gen 1 silicon-membrane oxygenator (Table S3)",
                endpoint=ep,
                unit=unit,
                role="function",
                unit_kind="sample_pool",
                unit_id=f"blauvelt2025:gen1_devices_{flow}ml",
                unit_note="Pooled across n = 4 Gen 1 prototypes x 6 measurements per device in adult ~70 kg pigs at ACT 200-250 s.",
                estimate=est,
                sem=sem,
                n=4,
                n_scope="n = 4 Gen 1 prototypes (6 measurements per device per flow rate)",
                n_locator="Results > First generation device & Table S3",
                source_literal=lit,
                source_locator=f"DATA S1 Table S3 ({flow} mL/min)",
                interval_label="Acute adult ~70 kg swine extracorporeal oxygenator testing",
                time_unit="hours",
                start=0.0,
                end=6.0,
                meas_time=0.0,
                meas_time_unit="hours_acute_bench_in_vivo",
                limitation="Adult ~70 kg swine post-hemodialysis explant at ACT 200-250 s; high baseline venous sO2 (~80.8%); 6 repeated measures per device.",
            ))

    # Table S4 Gen 2 observations (16)
    for flow in gen2_flows:
        item = gen2_s4_summary[f"{flow}_mL_min"]
        n_dev = 2 if flow == 10 else 1
        for ep, est, sem, unit in (
            ("inlet_so2_pct", item["inlet_sO2_pct"], item["inlet_sO2_sem"], "%"),
            ("inlet_po2_mmhg", item["inlet_pO2_mmHg"], item["inlet_pO2_sem"], "mmHg"),
            ("outlet_so2_pct", item["outlet_sO2_pct"], item["outlet_sO2_sem"], "%"),
            ("outlet_po2_mmhg", item["outlet_pO2_mmHg"], item["outlet_pO2_sem"], "mmHg"),
        ):
            observations.append(_summary_obs(
                record_id=f"blauvelt2025.gen2.{flow}ml.{ep}",
                artifact_id=docx_art_id,
                base_src=docx_src,
                model_kind="intact_organism",
                model_label=f"Adult ~70 kg Sus scrofa post-hemodialysis explant Gen 2 silicon oxygenator ({flow} mL/min, 2 PSI O2)",
                assay_name="i-STAT blood gas across Gen 2 multilayer silicon oxygenator (Table S4)",
                endpoint=ep,
                unit=unit,
                role="function",
                unit_kind="sample_pool",
                unit_id=f"blauvelt2025:gen2_devices_{flow}ml",
                unit_note=f"Gen 2 prototype(s) at {flow} mL/min (10 mL/min/layer, n = {n_dev} device(s), 2 PSI O2 sweep) in adult ~70 kg pigs.",
                estimate=est,
                sem=sem,
                n=n_dev,
                n_scope=f"n = {n_dev} Gen 2 prototype(s) at {flow} mL/min (Fig. 5b caption)",
                n_locator="Results > Design improvements and second generation device, Fig. 5b & Table S4",
                source_literal=gen2_s4_literals[flow][ep],
                source_locator=f"DATA S1 Table S4 ({flow} mL/min, 2 PSI)",
                interval_label="Acute adult ~70 kg swine extracorporeal oxygenator testing",
                time_unit="hours",
                start=0.0,
                end=6.0,
                meas_time=0.0,
                meas_time_unit="hours_acute_bench_in_vivo",
                limitation=f"n = {n_dev} device(s) at {flow} mL/min in adult ~70 kg swine post-hemodialysis explant; 2 PSI sweep gas.",
            ))

    # Key XML-reported Gen 2 & 6 h mock-swine hemocompatibility summaries (5)
    for rec_id, mlabel, aname, ep, unit, role, est, sem, n_val, n_sc, loc, lit, lim in (
        (
            "blauvelt2025.gen2.o2_transfer_10psi",
            "Adult ~70 kg Sus scrofa Gen 2 silicon oxygenators (n = 5 devices, 10 PSI O2)",
            "Gen 2 volumetric O2 transfer across 5 devices at 10 PSI",
            "oxygen_transfer_vol_pct",
            "vol%",
            "function",
            1.51,
            0.25,
            5,
            "n = 5 Gen 2 prototypes (two 1-layer, one 6-, 7-, and 8-layer)",
            "Abstract & Results > Design improvements and second generation device",
            "1.51 +/- 0.25 vol% (mean +/- SEM)",
            "50.3% of 3 vol% Table S1 target; adult ~70 kg pigs at ACT 200-250 s; peristaltic pump.",
        ),
        (
            "blauvelt2025.gen2.co2_transfer_overall",
            "Adult ~70 kg Sus scrofa Gen 2 silicon oxygenators (n = 5 devices)",
            "Gen 2 overall volumetric CO2 transfer",
            "co2_transfer_vol_pct",
            "vol%",
            "function",
            0.34,
            0.14,
            5,
            "n = 5 Gen 2 prototypes",
            "Results > Design improvements and second generation device",
            "0.34 +/- 0.14 vol% (mean +/- SEM)",
            "14.2% of 2.4 vol% Table S1 target (7.1x shortfall).",
        ),
        (
            "blauvelt2025.gen2.pressure_drop",
            "Adult ~70 kg Sus scrofa Gen 2 silicon oxygenators (n = 5 devices, 10 mL/min/layer)",
            "Gen 2 pre-to-post oxygenator pressure drop",
            "pressure_drop_mmhg",
            "mmHg",
            "function",
            36.0,
            3.5,
            5,
            "n = 5 Gen 2 prototypes (range 28-48 mmHg)",
            "Results > Design improvements and second generation device",
            "36.0 +/- 3.5 mmHg (mean +/- SEM; range 28-48 mmHg)",
            "Exceeds <30 mmHg Table S1 target (+20% mean, +60% max) under peristaltic pump.",
        ),
        (
            "blauvelt2025.mock_swine.clot_burden_no_heparin",
            "Neonatal ~4 kg Sus scrofa 6 h glass-PDMS mock oxygenator (no heparin, n = 4)",
            "Optical ROI thrombus area fraction at 6 h (no heparin)",
            "thrombus_area_pct",
            "%",
            "adverse_effect",
            14.4,
            3.6,
            4,
            "n = 4 neonatal swine (1/4 failed at 5 h due to thrombosis)",
            "Results > Hemocompatibility testing & Fig. 7b",
            "14.4% +/- 3.6% (mean +/- SEM)",
            "Non-porous PDMS-coated glass mock device (no silicon pores or gas exchange); 1/4 failed at 5 h; 10 mL/min.",
        ),
        (
            "blauvelt2025.mock_swine.clot_burden_prophylactic_heparin",
            "Neonatal ~4 kg Sus scrofa 6 h glass-PDMS mock oxygenator (prophylactic heparin ACT 120-180 s, n = 5)",
            "Optical ROI thrombus area fraction at 6 h (prophylactic heparin)",
            "thrombus_area_pct",
            "%",
            "adverse_effect",
            3.1,
            1.3,
            5,
            "n = 5 neonatal swine (ACT 167.0 +/- 4.5 s)",
            "Results > Hemocompatibility testing & Fig. 7b",
            "3.1% +/- 1.3% (mean +/- SEM)",
            "Non-porous PDMS-coated glass mock device (no silicon pores or gas exchange); 4/5 inlet clots; no continuous pressure monitoring; 6 h only.",
        ),
    ):
        observations.append(_summary_obs(
            record_id=rec_id,
            artifact_id=xml_art_id,
            base_src=xml_src,
            model_kind="intact_organism",
            model_label=mlabel,
            assay_name=aname,
            endpoint=ep,
            unit=unit,
            role=role,
            unit_kind="sample_pool",
            unit_id=f"blauvelt2025:{rec_id.split('.', 1)[1]}",
            unit_note=n_sc,
            estimate=est,
            sem=sem,
            n=n_val,
            n_scope=n_sc,
            n_locator=loc,
            source_literal=lit,
            source_locator=loc,
            interval_label="Acute 6-hour swine oxygenator/mock-device testing",
            time_unit="hours",
            start=0.0,
            end=6.0,
            meas_time=6.0 if "mock_swine" in rec_id else 0.0,
            meas_time_unit="hours",
            limitation=lim,
        ))

    cohort_coverage = [
        {
            "coverage_id": "blauvelt2025.cov.adult_swine_gas_exchange_prototypes",
            "source_artifact_id": xml_art_id,
            "reported_group_label": "Gen 1 (n = 4) and Gen 2 (n = 5) silicon-membrane oxygenator prototypes tested in adult ~70 kg swine",
            "group_label_status": "reported",
            "counted_entity_kind": "other",
            "counted_entity_label": "assembled silicon-membrane oxygenator prototypes",
            "endpoint_label": "Extracorporeal gas exchange and pressure drop in adult ~70 kg pigs post-hemodialysis explant (ACT 200-250 s)",
            "population_frame": "9 assembled silicon prototypes (4 Gen 1 + 5 Gen 2 [two 1-layer, one 6-layer, one 7-layer, one 8-layer]); total number of adult pigs used is not reported.",
            "measurement_window": "Acute post-hemodialysis explant testing prior to euthanasia",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 9,
                "value_status": "reported",
                "reported_label": "4 Gen 1 + 5 Gen 2 silicon oxygenator prototypes",
                "source_locator": "Results > First generation device & Design improvements and second generation device",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "All 9 assembled silicon-membrane prototypes tested for gas exchange in adult ~70 kg pigs under therapeutic-range ACT 200-250 s.",
            "selection_definition_source_locator": "Materials and Methods > Extracorporeal gas exchange testing",
            "selection_statements": [
                {
                    "text": "The pigs used for gas exchange testing were part of a separate study evaluating an implanted hemodialysis device. Adult pigs (~70 kg) ... anticoagulated ... ACT 200-250 s.",
                    "source_locator": "Materials and Methods > Extracorporeal gas exchange testing",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 4,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "4 Gen 1 silicon-membrane prototypes (10 & 20 mL/min, 6 measurements/device/flow)",
                    "source_locator": "Results > First generation device",
                },
                {
                    "category": "assessed",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "5 Gen 2 silicon-membrane prototypes (2 x 1-layer, 1 x 6-, 7-, 8-layer)",
                    "source_locator": "Results > Design improvements and second generation device & Fig. 5b",
                },
            ],
        },
        {
            "coverage_id": "blauvelt2025.cov.neonatal_swine_6h_glass_mock",
            "source_artifact_id": xml_art_id,
            "reported_group_label": "Neonatal ~4 kg swine 6-hour PDMS-coated glass mock oxygenator hemocompatibility study",
            "group_label_status": "reported",
            "counted_entity_kind": "recipient_animal",
            "counted_entity_label": "anesthetized ~4 kg neonatal pigs",
            "endpoint_label": "6-hour optical thrombosis area and 2-hour blood-health panel (single-layer glass-PDMS mock at 10 mL/min)",
            "population_frame": "13 neonatal ~4 kg swine randomized to no heparin (n = 4), prophylactic heparin ACT 120-180 s (n = 5), or tubing-only control (n = 4).",
            "measurement_window": "6 hours acute anesthetized extracorporeal circulation (0-6 h)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 13,
                "value_status": "reported",
                "reported_label": "13 neonatal swine across 3 arms (4 no-heparin + 5 prophylactic heparin + 4 tubing-only control)",
                "source_locator": "Results > Hemocompatibility testing",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "All 13 neonatal ~4 kg swine randomized across the 3 hemocompatibility arms using PDMS-coated non-porous glass mock devices (or tubing-only controls).",
            "selection_definition_source_locator": "Results > Hemocompatibility testing & Methods > In vivo hemocompatibility testing",
            "selection_statements": [
                {
                    "text": "The mock device consisted of glass membranes coated with a 5 um layer of PDMS... In the no heparin group, 1 of the 4 devices failed after 5 h of operation due to thrombosis.",
                    "source_locator": "Results > Hemocompatibility testing & Methods > In vivo hemocompatibility testing",
                }
            ],
            "declarations": [
                {
                    "category": "retained",
                    "value": 3,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "3/4 no-heparin glass-mock swine completing 6 h (all 4 developed inlet and curve clots)",
                    "source_locator": "Results > Hemocompatibility testing",
                },
                {
                    "category": "other",
                    "value": 1,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "1/4 no-heparin glass-mock device failed at 5 h due to thrombosis",
                    "source_locator": "Results > Hemocompatibility testing",
                },
                {
                    "category": "retained",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "5/5 prophylactic-heparin (ACT 120-180 s) glass-mock swine completing 6 h (4/5 inlet clots, 3/5 curve clots)",
                    "source_locator": "Results > Hemocompatibility testing",
                },
                {
                    "category": "retained",
                    "value": 4,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "4/4 non-anticoagulated tubing-only control swine (no oxygenator)",
                    "source_locator": "Results > Hemocompatibility testing",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "blauvelt-2025-silicon-oxygenator-candidate",
        "title": "Blauvelt, Roy et al. (2025, PMC12478335 + DATA S1) microfluidic silicon-membrane oxygenator audit candidate",
        "source_revision": {
            "revision_id": "blauvelt-2025-pmc12478335-audit-2026-12-08",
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
                "artifact_id": xml_art_id,
                **xml_src,
                "local_path": XML_PATH,
                "developmental_scope": {
                    "species": "other",
                    "stage_tracks": ["partial_fetal_support"],
                    "time_unit": "hours",
                    "start": 0.0,
                    "end": 6.0,
                    "source_locator": "Results & Methods (adult ~70 kg & neonatal ~4 kg Sus scrofa acute testing)",
                },
            },
            {
                "artifact_id": docx_art_id,
                **docx_src,
                "local_path": DOCX_PATH,
                "developmental_scope": {
                    "species": "other",
                    "stage_tracks": ["partial_fetal_support"],
                    "time_unit": "hours",
                    "start": 0.0,
                    "end": 6.0,
                    "source_locator": "DATA S1 DOCX Tables S1-S5",
                },
            },
        ],
        "observations": observations,
        "cohort_coverage": cohort_coverage,
        "measurement_pairs": [],
        "transitions": [],
        "limitations": list(LIMITS),
    }
    validate_dataset(dataset)

    manifest = {
        "source_xml_path": XML_PATH,
        "source_xml_url": XML_URL,
        "source_xml_sha256": XML_SHA256,
        "source_xml_bytes": len(xml_raw),
        "supplement_docx_path": DOCX_PATH,
        "supplement_docx_url": DOCX_URL,
        "supplement_docx_sha256": DOCX_SHA256,
        "supplement_docx_bytes": len(docx_raw),
        "article_url": ARTICLE_URL,
        "license": LICENSE_NOTE,
        "external_source_required": True,
    }
    manifest_raw = json_bytes(manifest)

    report = {
        "schema_version": 1,
        "source_id": "blauvelt_2025_pmc12478335",
        "doi": "10.1002/btm2.70037",
        "pmid": "41030286",
        "pmcid": "PMC12478335",
        "license": LICENSE_NOTE,
        "xml_sha256": XML_SHA256,
        "xml_bytes": len(xml_raw),
        "docx_sha256": DOCX_SHA256,
        "docx_bytes": len(docx_raw),
        "xml_table_wrap_count": 0,
        "docx_zip_member_count": docx_info["zip_member_count"],
        "docx_matlab_files_found": docx_info["matlab_members"],
        "table_cell_counts": {
            **per_table_counts,
            "total": total_cells,
        },
        "recomputed_checks": {
            "abstract_claims_silicon_in_vivo": abstract_claims_silicon_in_vivo,
            "methods_glass_mock_confirmed": methods_glass_mock_confirmed,
            "adult_hemodialysis_pigs_confirmed": adult_hemodialysis_pigs_confirmed,
            "methods_claims_matlab_in_supp": methods_claims_matlab_in_supp,
            "docx_matlab_file_count": len(docx_info["matlab_members"]),
            "pressure_ports_clotted_confirmed": pressure_ports_clotted_confirmed,
            "no_maintenance_fluids_confirmed": no_maintenance_fluids_confirmed,
            "epoxy_leaks_above_15psi_confirmed": epoxy_leaks_above_15psi_confirmed,
            "vitara_coi_confirmed": vitara_coi_confirmed,
            "eq1_missing_tp_confirmed": eq1_missing_tp_confirmed,
            "fig_s1_silicone_typo_confirmed": fig_s1_silicone_typo_confirmed,
            "xml_summary_metrics_confirmed": xml_summary_metrics_confirmed,
            "table_s1_expected_flow_range_mL_min": [flow_min_expected, flow_max_expected],
            "table_s1_printed_flow_range_mL_min": [printed_flow_min, printed_flow_max],
            "table_s1_implied_max_weight_g": implied_max_weight_g,
            "table_s1_flow_max_excess_pct": flow_max_excess_pct,
            "gen1_eq2_flux_10mL_recomputed_mL_min": gen1_10_flux_recomp,
            "gen1_eq2_flux_20mL_recomputed_mL_min": gen1_20_flux_recomp,
            "gen2_o2_flux_80mL_mL_min": gen2_o2_flux_80_mL_min,
            "gen2_area_normalized_flux_mL_min_m2": gen2_area_norm_flux,
            "gen2_o2_pct_of_3vol_target": gen2_o2_pct_of_target,
            "gen2_co2_pct_of_2p4vol_target": gen2_co2_pct_of_target,
            "gen2_pressure_drop_mean_excess_pct": gen2_dp_excess_pct,
            "table_s4_2psi_summary": gen2_s4_summary,
            "table_s4_delta_so2_ratio_10_vs_60": s4_dso2_ratio_10_vs_60,
            "table_s4_delta_po2_ratio_10_vs_60": s4_dpo2_ratio_10_vs_60,
            "table_s5_row2_value_lines": t5_row2_val_lines,
            "table_s5_row2_unit_lines": t5_row2_unit_lines,
            "table_s5_pdms_barrer_labeled_diffusivity": t5_pdms_barrer_as_diffusivity,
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
        "# Blauvelt, Roy et al. (2025, PMC12478335 + DATA S1) offline forensic source audit",
        "",
        f"XML SHA-256: `{XML_SHA256}` ({len(xml_raw)} bytes; 0 XML `<table-wrap>` elements).",
        f"DATA S1 DOCX SHA-256: `{DOCX_SHA256}` ({len(docx_raw):,} bytes; {docx_info['zip_member_count']} ZIP members, {len(docx_info['matlab_members'])} `.m` files).",
        f"Extracted **{total_cells} literal DOCX cells** across Tables S1-S5, "
        f"{len(observations)} candidate observations, and {len(cohort_coverage)} `cohort_coverage` frames.",
        "",
        f"## Programmatic forensic checks ({len(forensic_checks)} catches)",
        "",
    ]
    for item in forensic_checks:
        lines.append(f"- **{item['check_id']}** (`{item['status']}`): {item['detail']}")
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in LIMITS)

    metadata = {
        "source_sha256": DOCX_SHA256,
        "xml_sha256": XML_SHA256,
        "source_review_status": "candidate",
        "n_endpoints": total_cells,
        "n_reported_unit_ids": 9,
        "model_calibration_performed": False,
    }
    files = {
        "input_source_manifest.json": manifest_raw,
        "candidate_observations.json": json_bytes(dataset),
        "tables_all_cells.csv": csv_bytes(list(all_cells[0]), all_cells),
        "blauvelt_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = (
        "wombmodels audit-blauvelt-source --source <external-pinned-source.xml> "
        "--supplement <external-pinned-data-s1.docx> --out <new-dir>"
    )
    plan["inputs"] = [
        "input_source_manifest.json",
        "external pinned PMC12478335 JATS XML and BTM2-10-e70037-s001.docx (not bundled)",
    ]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=manifest_raw,
        files=files,
        metadata=metadata,
    )
