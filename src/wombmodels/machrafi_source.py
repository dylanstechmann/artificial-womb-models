"""Offline source-cell and formula audit for Machrafi et al. (2026, PMC13607996 / S4.xlsx).

Audits the locally pinned CC BY 4.0 PLOS ONE JATS XML and experimental S4 Excel
workbook (pone.0358954.s004.xlsx) reporting 88 individual, same-fetus paired
first-trimester (79-98 dGA, 11-14 weeks) in-vivo human umbilical-vein pulsed-wave
Doppler measurements at two cord sites: placental insertion (PL, 5-15 mm from
placental insertion) and free-floating loop (FL, intermediate cord segment).

Extracts all 88 individual pregnancies (528 velocity observations + 88 explicit
same-fetus interface_sides measurement_pairs validated through
``observations.validate_dataset``), reconciles every cell against published
Table 2, and forensically documents the single-cell Excel formula defect
``H43 = D43-E36`` on Patient 35 (0.92 vs true 0.51 cm/s, flipping Patient 35's
J43 sign and shifting published Table 2 DeltaV_PL from 0.52 +/- 0.29 to
0.53 +/- 0.30 cm/s).

Raw XML and XLSX bytes remain strictly in gitignored ``artifacts/`` and are
never redistributed in Git. No physiological setpoint, flow-rate conversion,
clinical claim, or biological gate movement is made.
"""
from __future__ import annotations

import io
import math
import statistics
import zipfile
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

XML_PATH = str(
    PurePosixPath("artifacts", "machrafi-2026-human-umbilical-2026-12-06", "PMC13607996.fullTextXML.xml")
)
XML_SHA256 = "0ce84fbaef099398f32a86f5bfdc12216af64e113e179ed36f34da6d490e19bf"
XML_BYTES = 318_458

XLSX_PATH = str(
    PurePosixPath("artifacts", "machrafi-2026-human-umbilical-2026-12-06", "pone.0358954.s004.xlsx")
)
XLSX_SHA256 = "d0bf1922500f09fb004093e0a23c1f4575a9ec8f4a85197d1bd092c148350264"
XLSX_BYTES = 46_553

MAX_XML_BYTES = 2_000_000
MAX_XLSX_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1371/journal.pone.0358954"
XML_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC13607996/fullTextXML"
XLSX_URL = "https://journals.plos.org/plosone/article/file?type=supplementary&id=10.1371/journal.pone.0358954.s004"
LICENSE_NOTE = (
    "CC BY 4.0 PLOS ONE article & S4 workbook; raw files verified locally without Git redistribution; human review pending"
)

LIMITS = [
    "Cross-sectional first-trimester in-vivo human umbilical-vein Doppler study (N=88 singleton pregnancies at 79-98 dGA, ~11-14 weeks, CHU de Liege, Belgium; EUDRA CT B707-2020-0000-49); not an ex utero or artificial placenta intervention and provides no longitudinal per-fetus follow-up.",
    "Section 2.2 wording states '88 pregnant women were prospectively enrolled ... Twenty-six patients were excluded during follow-up due to poor ultrasound conditions, miscarriage, umbilical cord abnormalities, fetal anatomical anomalies, or delivery in another institution', while Table 2 and S4.xlsx contain N=88 analyzed rows; initial pre-exclusion denominator (implied 114 if 26 were excluded prior to the 88-row sheet) and per-cause exclusion counts are unresolved.",
    "Forensic formula defect in S4.xlsx cell H43 (Patient 35, 87 dGA): formula reads '=D43-E36' (6.47 - 5.55 = 0.92 cm/s) instead of '=D43-E43' (6.47 - 5.96 = 0.51 cm/s; +0.41 cm/s error). This propagates into Patient 35 cell J43 (-0.38 recorded vs true +0.03 cm/s, sign flip), published Table 2 DeltaV_PL (0.53 +/- 0.30 printed vs true 0.52 +/- 0.29 cm/s), and Section 3.2 paired oscillation delta (0.22 +/- 0.42 printed vs true 0.23 +/- 0.41 cm/s).",
    "Umbilical vein diameters (D_PL = 1.30 +/- 0.24 mm, D_FL = 1.29 +/- 0.22 mm) are reported only as group summaries in Section 3.2 text and are absent per fetus in S4.xlsx; velocities cannot be converted to volumetric blood flow (mL/min) without unverified diameter assumptions.",
    "Column B of S4.xlsx has an empty header (B1) and carries 81/88 populated 5-to-6-digit integer codes (7 blank) not documented in the manuscript; preserved in audit counts only without re-identification or date inference.",
    "Source transcription and formula audit are AI-assisted and remain candidates for human review. No author contact, physiological setpoint, flow-rate conversion, clinical claim, or biological gate change is made.",
]

_SHEET_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _parse_s4_workbook(xlsx_raw: bytes) -> dict[int, dict[str, tuple[str, str | None]]]:
    if len(xlsx_raw) != XLSX_BYTES or len(xlsx_raw) > MAX_XLSX_BYTES or sha256(xlsx_raw) != XLSX_SHA256:
        raise InputError("Machrafi S4 workbook size/hash differs from the inspected pone.0358954.s004.xlsx revision")
    try:
        with zipfile.ZipFile(io.BytesIO(xlsx_raw)) as zf:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared = ["".join(si.itertext()) for si in ss_root.findall("m:si", _SHEET_NS)]
            sheet_root = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise InputError(f"Machrafi S4 workbook XML structure invalid: {exc}") from None

    rows: dict[int, dict[str, tuple[str, str | None]]] = {}
    for row in sheet_root.findall(".//m:sheetData/m:row", _SHEET_NS):
        rnum = int(row.get("r"))
        cells: dict[str, tuple[str, str | None]] = {}
        for cell in row.findall("m:c", _SHEET_NS):
            col = "".join(ch for ch in cell.get("r", "") if ch.isalpha())
            ctype = cell.get("t")
            formula = cell.find("m:f", _SHEET_NS)
            val_node = cell.find("m:v", _SHEET_NS)
            val = "" if val_node is None else (
                shared[int(val_node.text)] if ctype == "s" else (val_node.text or "")
            )
            if val != "" or formula is not None:
                cells[col] = (val, formula.text if formula is not None else None)
        if cells:
            rows[rnum] = cells
    return rows


def _parse_table2(xml_raw: bytes) -> list[dict]:
    if len(xml_raw) != XML_BYTES or len(xml_raw) > MAX_XML_BYTES or sha256(xml_raw) != XML_SHA256:
        raise InputError("Machrafi JATS XML size/hash differs from the inspected PMC13607996 revision")
    root = ET.fromstring(xml_raw)
    tw2 = root.find('.//table-wrap[@id="pone.0358954.t002"]')
    if tw2 is None:
        raise InputError("Expected Table 2 (pone.0358954.t002) missing from PMC13607996 XML")
    head = [[_text(c) for c in tr] for tr in tw2.findall("./table/thead/tr")]
    if head != [["Variable [units]", "N", "Mean", "SD", "Min", "Max"]]:
        raise InputError("Machrafi Table 2 header differs from inspected revision")
    body = [[_text(c) for c in tr] for tr in tw2.findall("./table/tbody/tr")]
    if len(body) != 9:
        raise InputError(f"Expected 9 Table 2 rows, got {len(body)}")
    parsed = []
    for row in body:
        if len(row) != 6:
            raise InputError("Machrafi Table 2 row does not have 6 cells")
        parsed.append({
            "variable_literal": row[0],
            "printed_n": int(row[1]),
            "printed_mean": row[2],
            "printed_sd": row[3],
            "printed_min": row[4],
            "printed_max": row[5],
        })
    return parsed


def _make_sources() -> tuple[dict, dict]:
    xml_source = {
        "artifact_id": "machrafi2026-pmc13607996-jats",
        "uri": XML_URL,
        "license": LICENSE_NOTE,
        "sha256": XML_SHA256,
        "retrieved_on": "2026-12-06",
    }
    xlsx_source = {
        "artifact_id": "machrafi2026-s4-xlsx",
        "uri": XLSX_URL,
        "license": LICENSE_NOTE,
        "sha256": XLSX_SHA256,
        "retrieved_on": "2026-12-06",
    }
    return xml_source, xlsx_source


def _format_like(value: float, literal: str) -> str:
    decimals = len(literal.split(".")[1]) if "." in literal else 0
    return f"{value:.{decimals}f}"


def extract_machrafi(xml_raw: bytes, xlsx_raw: bytes) -> tuple[list[dict], dict, list[dict], list[dict]]:
    """Extract all 88 patients, validated 528-obs/88-pair dataset, Table 2 reconciliation, and formula audit."""
    table2 = _parse_table2(xml_raw)
    rows = _parse_s4_workbook(xlsx_raw)

    expected_header = {
        "A": "N patientes", "C": "AG/J", "D": "VS PL", "E": "VD PL",
        "F": "VS  FL", "G": "VD FL", "H": "(VS-VD)_PL", "I": "(VS-VD)_FL",
        "J": "DELTA_(FL-PL)(VS-VD)", "K": "MeanVelocity_PL", "L": "MeanVelocity_FL",
        "M": "DELTA_(FL-PL)(MeanVelocity)",
    }
    header_row = {col: rows[1][col][0] for col in expected_header if col in rows.get(1, {})}
    if header_row != expected_header or "B" in rows.get(1, {}):
        raise InputError("Machrafi S4.xlsx header row differs from inspected revision")

    xml_source, xlsx_source = _make_sources()
    patient_rows: list[dict] = []
    formula_findings: list[dict] = []
    observations: list[dict] = []
    measurement_pairs: list[dict] = []

    col_series: dict[str, list[float]] = {
        "ag": [], "vs_pl": [], "vd_pl": [], "vs_fl": [], "vd_fl": [],
        "dv_pl_sheet": [], "dv_pl_true": [], "dv_fl": [],
        "vmean_pl": [], "vmean_fl": [], "delta_dv_sheet": [], "delta_dv_true": [],
        "delta_vmean": [],
    }
    col_b_populated = 0

    for rnum in range(9, 97):
        row = rows.get(rnum)
        if not row or "A" not in row:
            raise InputError(f"Expected Machrafi patient row {rnum} missing")
        pid = int(row["A"][0])
        if pid != rnum - 8:
            raise InputError(f"Patient ID sequence mismatch at row {rnum}: got {pid}")
        if "B" in row and row["B"][0] != "":
            col_b_populated += 1

        ag = float(row["C"][0])
        vs_pl = float(row["D"][0])
        vd_pl = float(row["E"][0])
        vs_fl = float(row["F"][0])
        vd_fl = float(row["G"][0])
        dv_pl_sheet, h_formula = float(row["H"][0]), row["H"][1]
        dv_fl_sheet, i_formula = float(row["I"][0]), row["I"][1]
        delta_dv_sheet, j_formula = float(row["J"][0]), row["J"][1]
        vmean_pl_sheet, k_formula = float(row["K"][0]), row["K"][1]
        vmean_fl_sheet, l_formula = float(row["L"][0]), row["L"][1]
        delta_vmean_sheet, m_formula = float(row["M"][0]), row["M"][1]

        for val in (ag, vs_pl, vd_pl, vs_fl, vd_fl, dv_pl_sheet, dv_fl_sheet,
                    delta_dv_sheet, vmean_pl_sheet, vmean_fl_sheet, delta_vmean_sheet):
            if not math.isfinite(val):
                raise InputError(f"Nonfinite numeric cell at row {rnum}")

        dv_pl_true = vs_pl - vd_pl
        dv_fl_true = vs_fl - vd_fl
        delta_dv_true = dv_fl_true - dv_pl_true
        vmean_pl_true = 0.5 * (vs_pl + vd_pl)
        vmean_fl_true = 0.5 * (vs_fl + vd_fl)
        delta_vmean_true = vmean_fl_true - vmean_pl_true

        checks = (
            ("H", "(VS-VD)_PL", f"D{rnum}-E{rnum}", h_formula or "", dv_pl_sheet, dv_pl_true),
            ("I", "(VS-VD)_FL", f"F{rnum}-G{rnum}", i_formula or "", dv_fl_sheet, dv_fl_true),
            ("J", "DELTA_(FL-PL)(VS-VD)", f"I{rnum}-H{rnum}", j_formula or "", delta_dv_sheet, delta_dv_true),
            ("K", "MeanVelocity_PL", f"0.5*(D{rnum}+E{rnum})", k_formula or "", vmean_pl_sheet, vmean_pl_true),
            ("L", "MeanVelocity_FL", f"0.5*(F{rnum}+G{rnum})", l_formula or "", vmean_fl_sheet, vmean_fl_true),
            ("M", "DELTA_(FL-PL)(MeanVelocity)", f"L{rnum}-K{rnum}", m_formula or "", delta_vmean_sheet, delta_vmean_true),
        )
        for col_letter, col_label, expected_expr, actual_formula, recorded, recomputed in checks:
            if abs(recorded - recomputed) > 1e-9:
                formula_findings.append({
                    "sheet_row": rnum,
                    "patient_id": pid,
                    "cell_ref": f"{col_letter}{rnum}",
                    "column_label": col_label,
                    "expected_formula": expected_expr,
                    "recorded_formula": actual_formula,
                    "recorded_value": round(recorded, 6),
                    "recomputed_from_raw_inputs": round(recomputed, 6),
                    "error_recorded_minus_true": round(recorded - recomputed, 6),
                    "sign_flipped": (recorded < 0 < recomputed) or (recomputed < 0 < recorded),
                })

        for key, val in (
            ("ag", ag), ("vs_pl", vs_pl), ("vd_pl", vd_pl), ("vs_fl", vs_fl), ("vd_fl", vd_fl),
            ("dv_pl_sheet", dv_pl_sheet), ("dv_pl_true", dv_pl_true), ("dv_fl", dv_fl_sheet),
            ("vmean_pl", vmean_pl_sheet), ("vmean_fl", vmean_fl_sheet),
            ("delta_dv_sheet", delta_dv_sheet), ("delta_dv_true", delta_dv_true),
            ("delta_vmean", delta_vmean_sheet),
        ):
            col_series[key].append(val)

        patient_rows.append({
            "sheet_row": rnum,
            "patient_id": pid,
            "unlabelled_col_b_present": "B" in row and row["B"][0] != "",
            "gestational_age_days": int(ag),
            "vs_pl_cm_s": vs_pl,
            "vd_pl_cm_s": vd_pl,
            "vs_fl_cm_s": vs_fl,
            "vd_fl_cm_s": vd_fl,
            "dv_pl_sheet_cm_s": round(dv_pl_sheet, 6),
            "dv_pl_true_cm_s": round(dv_pl_true, 6),
            "dv_fl_cm_s": round(dv_fl_sheet, 6),
            "vmean_pl_cm_s": round(vmean_pl_sheet, 6),
            "vmean_fl_cm_s": round(vmean_fl_sheet, 6),
            "delta_vmean_fl_minus_pl_cm_s": round(delta_vmean_sheet, 6),
            "fl_exceeds_pl_mean": vmean_fl_sheet > vmean_pl_sheet,
            "h_formula_defect": abs(dv_pl_sheet - dv_pl_true) > 1e-9,
        })

        unit_id = f"machrafi2026-patient-{pid:02d}"
        endpoints = (
            ("vs_pl", "Placental-insertion umbilical vein systolic maximum velocity (VS,PL)",
             vs_pl, "placental_insertion_5_15mm", f"S4.xlsx Data!D{rnum}"),
            ("vd_pl", "Placental-insertion umbilical vein diastolic minimum velocity (VD,PL)",
             vd_pl, "placental_insertion_5_15mm", f"S4.xlsx Data!E{rnum}"),
            ("vmean_pl", "Placental-insertion umbilical vein time-averaged velocity (Vmean,PL)",
             round(vmean_pl_true, 6), "placental_insertion_5_15mm", f"S4.xlsx Data!K{rnum}"),
            ("vs_fl", "Free-floating-loop umbilical vein systolic maximum velocity (VS,FL)",
             vs_fl, "free_floating_loop_mid_cord", f"S4.xlsx Data!F{rnum}"),
            ("vd_fl", "Free-floating-loop umbilical vein diastolic minimum velocity (VD,FL)",
             vd_fl, "free_floating_loop_mid_cord", f"S4.xlsx Data!G{rnum}"),
            ("vmean_fl", "Free-floating-loop umbilical vein time-averaged velocity (Vmean,FL)",
             round(vmean_fl_true, 6), "free_floating_loop_mid_cord", f"S4.xlsx Data!L{rnum}"),
        )
        for slug, endpoint_label, val, site_label, locator in endpoints:
            observations.append({
                "schema_version": 1,
                "record_id": f"machrafi2026-p{pid:02d}-{slug}",
                "evidence_status": "measured",
                "species": "human",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": "First-trimester in-vivo human ultrasound (79-98 dGA, CRL-dated)",
                    "start": int(ag),
                    "end": int(ag),
                    "time_unit": "gestational days",
                    "stage_source_artifact_id": xlsx_source["artifact_id"],
                },
                "model_system": {
                    "kind": "intact_organism",
                    "label": "In-vivo human singleton pregnancy (CHU de Liege prospective Doppler cohort, N=88)",
                },
                "assay": {
                    "name": "Pulsed-wave umbilical-vein Doppler ultrasound (insonation angle < 20 deg)",
                    "endpoint": endpoint_label,
                    "unit": "cm/s",
                    "measurement_role": "function",
                    "functional_evidence_class": "direct_function_measurement",
                },
                "independent_unit": {
                    "kind": "fetus",
                    "id": unit_id,
                    "parent_id": None,
                    "hierarchy_note": f"S4.xlsx row {rnum} (N patientes = {pid}); paired PL and FL sites in the same fetus.",
                },
                "observation": {
                    "value": val,
                    "measurement_time": int(ag),
                    "measurement_time_unit": "gestational days",
                    "comparator_id": f"machrafi2026-p{pid:02d}-vmean_pl" if slug == "vmean_fl" else None,
                    "replicate_role": "independent",
                    "measurement_conditions": [
                        {"name": "sampling_site", "value": site_label, "unit": "", "source_locator": locator},
                    ],
                },
                "source": dict(xlsx_source),
                "source_locator": locator,
                "limitations": list(LIMITS),
            })

        measurement_pairs.append({
            "pair_id": f"machrafi2026-p{pid:02d}-pl-fl-pair",
            "pair_type": "interface_sides",
            "linkage_basis": "source_explicit",
            "source_artifact_id": xlsx_source["artifact_id"],
            "members": [
                {"record_id": f"machrafi2026-p{pid:02d}-vmean_pl", "role": "placental_insertion_umbilical_vein"},
                {"record_id": f"machrafi2026-p{pid:02d}-vmean_fl", "role": "free_floating_loop_umbilical_vein"},
            ],
            "source_locator": f"S4.xlsx Data!A{rnum}:M{rnum} (Patient {pid}, AG={int(ag)} dGA)",
            "note": (
                "Same-fetus paired placental-insertion (PL) and free-floating-loop (FL) umbilical-vein "
                "Doppler velocities from a single first-trimester ultrasound examination."
            ),
        })

    # Reconcile all 9 Table 2 rows against S4.xlsx (sheet values AND true recomputed values)
    table2_map = [
        ("ag", "ag"),
        ("vs_pl", "vs_pl"),
        ("vd_pl", "vd_pl"),
        ("vs_fl", "vs_fl"),
        ("vd_fl", "vd_fl"),
        ("dv_pl_sheet", "dv_pl_true"),
        ("dv_fl", "dv_fl"),
        ("vmean_pl", "vmean_pl"),
        ("vmean_fl", "vmean_fl"),
    ]
    reconciliation: list[dict] = []
    for t2_row, (sheet_key, true_key) in zip(table2, table2_map):
        s_vals = col_series[sheet_key]
        t_vals = col_series[true_key]
        s_mean, s_sd = statistics.mean(s_vals), statistics.stdev(s_vals)
        t_mean, t_sd = statistics.mean(t_vals), statistics.stdev(t_vals)
        sheet_matches_mean = _format_like(s_mean, t2_row["printed_mean"]) == t2_row["printed_mean"]
        sheet_matches_sd = _format_like(s_sd, t2_row["printed_sd"]) == t2_row["printed_sd"]
        true_matches_mean = _format_like(t_mean, t2_row["printed_mean"]) == t2_row["printed_mean"]
        true_matches_sd = _format_like(t_sd, t2_row["printed_sd"]) == t2_row["printed_sd"]
        reconciliation.append({
            "variable_literal": t2_row["variable_literal"],
            "printed_n": t2_row["printed_n"],
            "workbook_n": len(s_vals),
            "printed_mean": t2_row["printed_mean"],
            "sheet_mean": round(s_mean, 6),
            "true_mean": round(t_mean, 6),
            "printed_sd": t2_row["printed_sd"],
            "sheet_sd": round(s_sd, 6),
            "true_sd": round(t_sd, 6),
            "printed_min": t2_row["printed_min"],
            "workbook_min": round(min(t_vals), 6),
            "printed_max": t2_row["printed_max"],
            "workbook_max": round(max(t_vals), 6),
            "sheet_matches_printed_mean_and_sd": sheet_matches_mean and sheet_matches_sd,
            "true_matches_printed_mean_and_sd": true_matches_mean and true_matches_sd,
        })

    if len(patient_rows) != 88 or len(observations) != 528 or len(measurement_pairs) != 88:
        raise InputError("Machrafi extraction count invariant violated")
    if col_b_populated != 81:
        raise InputError(f"Expected 81 populated unlabelled Column B cells, got {col_b_populated}")

    dataset = {
        "schema_version": 1,
        "dataset_id": "machrafi2026-human-umbilical-vein-candidate",
        "title": "Machrafi et al. (2026) first-trimester human umbilical-vein Doppler — S4.xlsx paired intake (N=88)",
        "source_revision": {
            "revision_id": "machrafi2026-pmc13607996-s4-2026-12-06",
            "citation": (
                "Machrafi H, Capelle X, Grandfils S, Vanlinthout C, Kridelka F, Dauby PC (2026), "
                "PLOS ONE 21(9):e0358954 (2026-09-24). DOI 10.1371/journal.pone.0358954; "
                "PMID 42784647; PMC13607996."
            ),
            "source_kind": "peer_reviewed_human_invivo",
            "source_url": ARTICLE_URL,
            "review_status": "candidate",
            "reviewer": "",
            "reviewed_on": None,
            "review_note": "",
        },
        "artifacts": [
            {**xml_source, "local_path": XML_PATH},
            {**xlsx_source, "local_path": XLSX_PATH},
        ],
        "observations": observations,
        "transitions": [],
        "measurement_pairs": measurement_pairs,
        "limitations": list(LIMITS),
    }
    validate_dataset(dataset)
    return patient_rows, dataset, reconciliation, formula_findings


def audit_machrafi_source(xml_path: Path, workbook_path: Path, output: Path) -> dict:
    """Publish a strict, receipt-verified forensic audit bundle for Machrafi et al. (2026)."""
    for path, label in ((Path(xml_path), "XML"), (Path(workbook_path), "Workbook")):
        if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file():
            raise InputError(f"{label} source must be a regular nonsymlink file")
    with Path(xml_path).open("rb") as stream:
        xml_raw = stream.read(MAX_XML_BYTES + 1)
    with Path(workbook_path).open("rb") as stream:
        xlsx_raw = stream.read(MAX_XLSX_BYTES + 1)

    patient_rows, dataset, reconciliation, formula_findings = extract_machrafi(xml_raw, xlsx_raw)

    fl_gt_pl = sum(1 for row in patient_rows if row["fl_exceeds_pl_mean"])
    qualification = {
        "review_status": "candidate",
        "human_review": "pending",
        "license": LICENSE_NOTE,
        "n_patients": len(patient_rows),
        "n_observations": len(dataset["observations"]),
        "n_measurement_pairs": len(dataset["measurement_pairs"]),
        "gestational_age_range_days": [
            min(r["gestational_age_days"] for r in patient_rows),
            max(r["gestational_age_days"] for r in patient_rows),
        ],
        "vmean_fl_gt_pl_count": fl_gt_pl,
        "vmean_fl_lt_pl_count": len(patient_rows) - fl_gt_pl,
        "unlabelled_col_b_populated": sum(1 for r in patient_rows if r["unlabelled_col_b_present"]),
        "unlabelled_col_b_blank": sum(1 for r in patient_rows if not r["unlabelled_col_b_present"]),
        "formula_discrepancy_count": len(formula_findings),
        "h43_formula_defect_detected": any(f["cell_ref"] == "H43" for f in formula_findings),
        "j43_sign_flip_detected": any(f["cell_ref"] == "J43" and f["sign_flipped"] for f in formula_findings),
        "table2_all_sheet_stats_reconcile": all(
            r["sheet_matches_printed_mean_and_sd"] for r in reconciliation
        ),
        "table2_true_stats_differ_on_dv_pl": any(
            not r["true_matches_printed_mean_and_sd"] for r in reconciliation
        ),
        "limits": list(LIMITS),
    }

    lines = [
        "# Machrafi et al. (2026, PMC13607996 / S4.xlsx) first-trimester human umbilical-vein Doppler audit",
        "",
        "AI-assisted forensic extraction; **human source review pending**. No author contacted. "
        "Primary article and S4.xlsx declare CC BY 4.0 and are verified locally without Git redistribution.",
        "",
        f"Source: [Machrafi et al., PLOS ONE 2026-09-24]({ARTICLE_URL}) (`PMC13607996`, PMID `42784647`).",
        "",
        f"- **Patients:** `N = {len(patient_rows)}` individual first-trimester human pregnancies (`79–98 dGA`, ~11–14 weeks).",
        f"- **Paired velocity acceleration (`Vmean,FL > Vmean,PL`):** `{fl_gt_pl}/{len(patient_rows)}` fetuses ({100.0 * fl_gt_pl / len(patient_rows):.1f}%).",
        f"- **Formula discrepancies caught:** `{len(formula_findings)}` cells (`H43 = D43-E36` and propagated `J43` sign flip on Patient 35).",
        "",
        "## Table 2 reconciliation (sheet values vs true recomputed raw inputs)",
        "",
        "| Variable | Printed Mean ± SD | Sheet Mean ± SD | True Mean ± SD | Sheet Matches | True Matches |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in reconciliation:
        lines.append(
            f"| {row['variable_literal']} | {row['printed_mean']} ± {row['printed_sd']} | "
            f"{row['sheet_mean']:.4f} ± {row['sheet_sd']:.4f} | "
            f"{row['true_mean']:.4f} ± {row['true_sd']:.4f} | "
            f"{row['sheet_matches_printed_mean_and_sd']} | {row['true_matches_printed_mean_and_sd']} |"
        )
    lines.extend(["", "## Formula audit findings", ""])
    for item in formula_findings:
        lines.append(
            f"- `{item['cell_ref']}` (Patient {item['patient_id']}, {item['column_label']}): "
            f"recorded `{item['recorded_value']}` (formula `{item['recorded_formula'] or 'value'}`) "
            f"vs true `{item['recomputed_from_raw_inputs']}` (expected `{item['expected_formula']}`, "
            f"error `{item['error_recorded_minus_true']:+.4f}`, sign_flipped=`{item['sign_flipped']}`)."
        )
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in LIMITS)

    manifest_raw = json_bytes({
        "xml_path": XML_PATH,
        "xml_url": XML_URL,
        "xml_sha256": XML_SHA256,
        "xml_size_bytes": len(xml_raw),
        "workbook_path": XLSX_PATH,
        "workbook_url": XLSX_URL,
        "workbook_sha256": XLSX_SHA256,
        "workbook_size_bytes": len(xlsx_raw),
        "article_url": ARTICLE_URL,
        "license": LICENSE_NOTE,
        "external_sources_required": True,
    })
    metadata = {
        "source_sha256": XLSX_SHA256,
        "xml_sha256": XML_SHA256,
        "source_review_status": "candidate",
        "n_endpoints": len(dataset["observations"]),
        "n_reported_unit_ids": len(patient_rows),
        "n_measurement_pairs": len(dataset["measurement_pairs"]),
        "model_calibration_performed": False,
    }
    files = {
        "input_source_manifest.json": manifest_raw,
        "input_dataset.json": json_bytes(dataset),
        "patient_rows.csv": csv_bytes(list(patient_rows[0]), patient_rows),
        "table2_reconciliation.csv": csv_bytes(list(reconciliation[0]), reconciliation),
        "formula_audit.csv": csv_bytes(list(formula_findings[0]), formula_findings),
        "qualification.json": json_bytes(qualification),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = (
        "wombmodels audit-machrafi-source --xml <external-pinned-source.xml> "
        "--workbook <external-pinned-s4.xlsx> --out <new-dir>"
    )
    plan["inputs"] = [
        "input_source_manifest.json",
        "external pinned PMC13607996 JATS XML and pone.0358954.s004.xlsx (not bundled)",
    ]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        output, kind="published_endpoint_source_audit", input_raw=manifest_raw,
        files=files, metadata=metadata,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", type=Path, required=True)
    parser.add_argument("--workbook", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    audit_machrafi_source(arguments.xml, arguments.workbook, arguments.out)
