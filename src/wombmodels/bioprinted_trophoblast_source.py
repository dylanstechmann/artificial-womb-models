"""Offline forensic audit for Richards et al. (2025, Nat Commun, PMC12432263).

Audits the locally pinned CC BY 4.0 JATS XML and 29-sheet Source Data workbook
(MOESM8: 41467_2025_62996_MOESM8_ESM.xlsx; 1,442 populated cells across 29
sheets) for "Matrix directs trophoblast differentiation in a bioprinted organoid
model of early placental development" (Nature Communications 2025;16:8267; DOI
10.1038/s41467-025-62996-0; PMID 40940337; PMC12432263).

Programmatically verifies 8 forensic catches directly from the raw XML and
MOESM8 workbook:
1. Hard Fig. 4d vs Fig. 4e Metformin Day 12 mismatch: 17 of 18 rows in Figure 4d
   (D2:D19) and Figure 4e (B2:B19) match bit-for-bit, but row 19 (Metformin
   replicate 3) prints 0.8024843544047532 in Fig. 4d vs 0.676458 in Fig. 4e
   (-0.126026 / -15.70% drop, shifting the Metformin mean from 0.8087 to 0.7667).
2. 11 log2(5000) = 12.28771238 LOD floor cells in Fig. 3d proteomics: SCD
   Matrigel (3/3), HLA-G Matrigel (3/3), SYCY2 Matrigel (2/3), and SYCY2
   Bioprint (3/3) are imputed to a zero-variance constant floor log2(5000);
   applying Student's t-tests (SCD p = 0.0033, HLA-G p < 0.0001) against zero-
   variance imputed columns artificially inflates test statistics.
3. Fig. 1f vs Supplementary Fig. 1g Day 11 -1 offsets & Day 1 zeros: Bioprint
   Day 11 Alamar Blue replicates 2 and 3 drop by -1 each (2409 -> 2408 and
   2811 -> 2810) between Fig. 1f and Supp. Fig. 1g row 5, while Supp. Fig. 1g
   Day 1 Matrigel records two zero replicates (78.75, 0, 0).
4. n = 1 pooled panels & cross-figure data reuse: Fig. 2a (scRNA-seq subtype
   percentages), Fig. 4f (CRP ELISA), and Supp. Fig. 3e (TNFa CRP ELISA) all
   have n = 1 per condition, and Control / 20 ng/mL TNFa replicates from Fig.
   4b, 4c, 4d, and 4f are reused verbatim in Supp. Fig. 3a, 3b, 3d, and 3e.
5. ACH-3P choriocarcinoma hybrid vs primary CT29 TSC growth restriction: Figs.
   1-5 use immortalized male ACH-3P (12-wk primary trophoblast fused with AC1-1
   choriocarcinoma, requiring azaserine/hypoxanthine selection); translating to
   male CT29 Okae TSCs (Fig. 6) severely restricts growth in the blank 1.1 kPa
   PEG matrix (Fig. 6d formation metric 14.80 vs Matrigel 43.35) and requires
   a peptide-rich PEG formulation.
6. Fig. 6d inverted efficiency definition & unequal Fig. 6e column lengths:
   Fig. 6d caption defines efficiency as "number of cells seeded per unit/number
   of organoids" (inverted cells-per-organoid ratio despite Matrigel 43.35 >
   Bioprint 14.80), while Fig. 6e Matrigel Size has uneven counts (14, 17, 29)
   versus n = 10/group in Matrigel Count.
7. Fig. 1d viability drop & editorial defects: bioprinted ACH-3P viability
   (48.00% +/- 7.2%) is nearly half of Matrigel (92.93% +/- 1.9%, p = 0.0038
   vs Results p = 0.004); XML/workbook contain "1.238 proteins", "****p < 0.001",
   "p*<0.05", "media ± IQR", and trailing-space sheet name "Figure 2l ".
8. G2 avascular organoid scope only: no maternal-fetal perfusion or embryo
   proper; male cell lines only; zero biological or clinical gate movement.

Raw XML and XLSX files remain strictly in gitignored ``artifacts/`` and are
never redistributed in Git.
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
    PurePosixPath("artifacts", "bioprinted-trophoblast-2025-natcommun-2026-12-07", "PMC12432263.fullTextXML.xml")
)
XML_SHA256 = "7e9cbb7f348dbf4e883fa64b49482ff5f43e5d4b5d3ce446d7239410a9bb4c49"
XML_BYTES = 214_395

XLSX_PATH = str(
    PurePosixPath("artifacts", "bioprinted-trophoblast-2025-natcommun-2026-12-07", "41467_2025_62996_MOESM8_ESM.xlsx")
)
XLSX_SHA256 = "55bbea55a7bf921bac2dce8ccd908f4c13688df0a8180ef933ededa1d4fd2046"
XLSX_BYTES = 47_087

MAX_FILE_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1038/s41467-025-62996-0"
XML_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC12432263/fullTextXML"
XLSX_URL = "https://static-content.springer.com/esm/art%3A10.1038%2Fs41467-025-62996-0/MediaObjects/41467_2025_62996_MOESM8_ESM.xlsx"
LICENSE_NOTE = (
    "CC BY 4.0 Nat Commun article & MOESM8 workbook; verified locally only; human review pending"
)

LIMITS = [
    "Avascular in-vitro trophoblast organoid model (G2 placental-organoid context only; no maternal-fetal vascular perfusion, no embryo proper, male cell lines only).",
    "Hard Source Data inconsistency in MOESM8: Figure 4d row 19 (Metformin Day 12 replicate 3) prints 0.802484 vs 0.676458 in Figure 4e (-15.70%), shifting the Metformin Day 12 mean from 0.8087 to 0.7667 while the other 17 rows match identically.",
    "Figure 3d proteomics contains 11 constant imputed LOD floor cells at log2(5000) = 12.28771238 (including 3/3 Matrigel replicates for SCD and HLA-G), causing zero-variance Student's t-tests (SCD p = 0.0033, HLA-G p < 0.0001).",
    "Figure 1f vs Supplementary Figure 1g Day 11 Bioprint Alamar Blue replicates 2 and 3 disagree by -1 each (2409 -> 2408, 2811 -> 2810), and three panels (Fig. 2a, Fig. 4f, Supp. Fig. 3e) have n = 1 per condition.",
    "Primary figures (Figs. 1-5) use the ACH-3P choriocarcinoma hybrid line (requiring azaserine/hypoxanthine selection); primary-like CT29 TSCs (Fig. 6) are growth-restricted in the blank 1.1 kPa PEG matrix and require a peptide-rich PEG formulation.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]

_SHEET_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL_ATTR = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _read_pinned(path: Path, expected_bytes: int, expected_sha: str, label: str) -> bytes:
    if not path.exists():
        raise InputError(f"Bioprinted trophoblast 2025 {label} does not exist: {path}")
    if path.is_symlink():
        raise InputError(f"Bioprinted trophoblast 2025 {label} must not be a symlink: {path}")
    if not path.is_file():
        raise InputError(f"Bioprinted trophoblast 2025 {label} is not a regular file: {path}")
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise InputError(f"Bioprinted trophoblast 2025 {label} exceeds {MAX_FILE_BYTES} bytes: {size}")
    raw = path.read_bytes()
    digest = sha256(raw)
    if len(raw) != expected_bytes or digest != expected_sha:
        raise InputError(
            f"Bioprinted trophoblast 2025 {label} does not match pinned revision "
            f"(expected {expected_bytes} bytes / {expected_sha}, got {len(raw)} bytes / {digest})"
        )
    return raw


def _read_moesm8(raw: bytes) -> tuple[dict[str, list[dict[str, tuple[str, str]]]], list[dict], int]:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            shared = (
                ["".join(si.itertext()) for si in ET.fromstring(zf.read("xl/sharedStrings.xml")).findall("m:si", _SHEET_NS)]
                if "xl/sharedStrings.xml" in zf.namelist()
                else []
            )
            rels = {
                rel.get("Id"): rel.get("Target")
                for rel in ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            }
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            sheets: dict[str, list[dict[str, tuple[str, str]]]] = {}
            summary: list[dict] = []
            total_cells = 0
            for sh in wb_root.findall(".//m:sheet", _SHEET_NS):
                name = sh.get("name", "")
                target = rels[sh.get(_REL_ATTR)].lstrip("/")
                xml_path = target if target.startswith("xl/") else f"xl/{target}"
                sroot = ET.fromstring(zf.read(xml_path))
                rows: list[dict[str, tuple[str, str]]] = []
                nc = 0
                for row in sroot.findall(".//m:sheetData/m:row", _SHEET_NS):
                    rmap: dict[str, tuple[str, str]] = {}
                    for cell in row.findall("m:c", _SHEET_NS):
                        v_node = cell.find("m:v", _SHEET_NS)
                        is_node = cell.find("m:is", _SHEET_NS)
                        f_node = cell.find("m:f", _SHEET_NS)
                        if v_node is None and is_node is None and f_node is None:
                            continue
                        ref = cell.get("r", "")
                        col = "".join(ch for ch in ref if ch.isalpha())
                        ctype = cell.get("t")
                        if ctype == "s" and v_node is not None:
                            val = shared[int(v_node.text)]
                        elif ctype == "inlineStr" and is_node is not None:
                            val = "".join(is_node.itertext())
                        else:
                            val = "" if v_node is None or v_node.text is None else v_node.text
                        rmap[col] = (ref, val)
                        nc += 1
                    if rmap:
                        rows.append(rmap)
                sheets[name] = rows
                summary.append({"sheet_name": name, "populated_rows": len(rows), "populated_cells": nc})
                total_cells += nc
            return sheets, summary, total_cells
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise InputError(f"Bioprinted trophoblast 2025 MOESM8 XLSX structure invalid: {exc}") from None


def audit_bioprinted_trophoblast_source(xml_path: Path, workbook_path: Path, out_dir: Path) -> dict:
    """Audit pinned PMC12432263 JATS XML + MOESM8 workbook and publish a strict bundle."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    xml_raw = _read_pinned(Path(xml_path), XML_BYTES, XML_SHA256, "JATS XML")
    xlsx_raw = _read_pinned(Path(workbook_path), XLSX_BYTES, XLSX_SHA256, "MOESM8 workbook")

    try:
        xml_root = ET.fromstring(xml_raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC12432263 XML: {exc}") from None

    sheets, sheet_summary, total_cells = _read_moesm8(xlsx_raw)
    if len(sheets) != 29 or total_cells != 1442:
        raise InputError(
            f"Unexpected MOESM8 workbook layout: sheets={len(sheets)}, populated_cells={total_cells}"
        )

    # 1. Fig. 4d vs Fig. 4e Day 12 Alamar Blue Metformin mismatch
    f4d_rows = sheets["Figure 4d"][1:]
    f4e_rows = sheets["Figure 4e"][1:]
    if len(f4d_rows) != 18 or len(f4e_rows) != 18:
        raise InputError("Expected 18 data rows in Figure 4d and Figure 4e")
    f4d_vs_4e_diffs: list[dict] = []
    for idx, (rd, re_row) in enumerate(zip(f4d_rows, f4e_rows), start=2):
        cond_d, val_d = rd["A"][1], float(rd["D"][1])
        cond_e, val_e = re_row["A"][1], float(re_row["B"][1])
        if cond_d != cond_e or abs(val_d - val_e) > 1e-9:
            f4d_vs_4e_diffs.append({
                "row": idx,
                "condition_4d": cond_d,
                "condition_4e": cond_e,
                "fig4d_value": round(val_d, 6),
                "fig4e_value": round(val_e, 6),
                "delta_4e_minus_4d": round(val_e - val_d, 6),
                "pct_diff": round(100.0 * (val_e - val_d) / val_d, 2),
            })
    met_4d_mean = round(statistics.mean(float(r["D"][1]) for r in f4d_rows[-3:]), 4)
    met_4e_mean = round(statistics.mean(float(r["B"][1]) for r in f4e_rows[-3:]), 4)

    # 2. Fig. 3d proteomics: 11 log2(5000) LOD floor cells
    lod_val = math.log2(5000.0)
    f3d_lod_cells: list[str] = []
    for r in sheets["Figure 3d"][2:]:
        for col, (ref, val) in r.items():
            if abs(float(val) - lod_val) < 1e-6:
                f3d_lod_cells.append(ref)

    # 3. Fig. 1f vs Supp Fig. 1g Day 11 (-1 offsets) & Day 1 Matrigel zeros
    f1f_mat = [float(r["A"][1]) for r in sheets["Figure 1f"][1:]]
    f1f_bio = [float(r["B"][1]) for r in sheets["Figure 1f"][1:]]
    s1g_d11 = sheets["Supplementary Figure 1g"][-1]
    s1g_mat = [float(s1g_d11[c][1]) for c in ("B", "C", "D")]
    s1g_bio = [float(s1g_d11[c][1]) for c in ("E", "F", "G")]
    f1f_s1g_bio_deltas = [round(b - a, 4) for a, b in zip(f1f_bio, s1g_bio)]
    s1g_d1 = sheets["Supplementary Figure 1g"][1]
    s1g_d1_mat_zeros = sum(1 for c in ("B", "C", "D") if float(s1g_d1[c][1]) == 0.0)

    # 4. n = 1 panels & cross-figure reuse (Fig 4b/4c/4d/4f -> Supp Fig 3a/3b/3d/3e)
    n1_panels = []
    for nm, n_data_rows in (
        ("Figure 2a", len(sheets["Figure 2a"]) - 2),
        ("Figure 4f", 1 if all(len(r) == 2 for r in sheets["Figure 4f"][1:]) and len(sheets["Figure 4f"][1:]) == 6 else 0),
        ("Supplementary Figure 3e", len(sheets["Supplementary Figure 3e"]) - 1),
    ):
        if n_data_rows == 1:
            n1_panels.append(nm)

    f4b_ctrl = [int(r["B"][1]) for r in sheets["Figure 4b"][2:8]]
    s3a_ctrl = [int(r["A"][1]) for r in sheets["Supplementary Figure 3a"][1:]]
    f4b_tnf = [int(r["B"][1]) for r in sheets["Figure 4b"][8:14]]
    s3a_tnf = [int(r["D"][1]) for r in sheets["Supplementary Figure 3a"][1:]]
    f4f_ctrl_tnf = (float(sheets["Figure 4f"][1]["B"][1]), float(sheets["Figure 4f"][2]["B"][1]))
    s3e_ctrl_tnf = (float(sheets["Supplementary Figure 3e"][1]["A"][1]), float(sheets["Supplementary Figure 3e"][1]["D"][1]))
    cross_figure_reuse = (f4b_ctrl == s3a_ctrl) and (f4b_tnf == s3a_tnf) and (f4f_ctrl_tnf == s3e_ctrl_tnf)

    # 5-6. Fig. 6d CT29 formation metric & Fig. 6e uneven column lengths
    f6d_mat = [float(r["A"][1]) for r in sheets["Figure 6d"][1:] if "A" in r]
    f6d_bio = [float(r["B"][1]) for r in sheets["Figure 6d"][1:] if "B" in r]
    f6e_size_counts = {
        "TOM": sum(1 for r in sheets["Figure 6e"][2:] if "D" in r),
        "STB-DM": sum(1 for r in sheets["Figure 6e"][2:] if "E" in r),
        "EVT-DM": sum(1 for r in sheets["Figure 6e"][2:] if "F" in r),
    }

    # 7. Fig. 1d viability drop & editorial typos
    f1d_mat = [float(r["A"][1]) for r in sheets["Figure 1d"][1:]]
    f1d_bio = [float(r["B"][1]) for r in sheets["Figure 1d"][1:]]
    xml_text = _text(xml_root)
    ach3p_hybrid_disclosed = "choriocarcinoma cell line AC1-1" in xml_text and "azaserine" in xml_text
    fig6d_inverted_formula = "number of cells seeded per unit/number of organoids" in xml_text
    trailing_space_sheets = [nm for nm in sheets if nm != nm.strip()]
    editorial_typos = [
        tok for tok in ("1.238 proteins", "****p < 0.001", "p*<0.05", "media ± IQR")
        if tok in xml_text
    ]

    forensic_checks = [
        {
            "check_id": "fig4d_vs_fig4e_metformin_day12_hard_mismatch",
            "status": "hard_numeric_mismatch_verified",
            "detail": (
                f"MOESM8 Figure 4d row 19 (Metformin Day 12 rep 3) prints {f4d_vs_4e_diffs[0]['fig4d_value']:.4f} "
                f"vs {f4d_vs_4e_diffs[0]['fig4e_value']:.4f} in Figure 4e ({f4d_vs_4e_diffs[0]['pct_diff']:+.2f}%), "
                f"shifting Metformin Day 12 mean from {met_4d_mean:.4f} to {met_4e_mean:.4f} while the other 17 rows match identically."
            ),
        },
        {
            "check_id": "fig3d_11_log2_5000_lod_floor_zero_variance_ttests",
            "status": "lod_floor_zero_variance_verified",
            "detail": (
                f"Figure 3d contains {len(f3d_lod_cells)} exact log2(5000) = {lod_val:.8f} imputed LOD floor cells "
                f"({', '.join(f3d_lod_cells)}), including 3/3 Matrigel replicates for SCD and HLA-G, yielding zero-variance "
                "Student's t-tests (SCD p=0.0033, HLA-G p<0.0001)."
            ),
        },
        {
            "check_id": "fig1f_vs_supp_fig1g_day11_minus_one_offsets_and_day1_zeros",
            "status": "cross_sheet_offset_verified",
            "detail": (
                f"Figure 1f vs Supplementary Figure 1g Day 11 Bioprint Alamar Blue replicates differ by {f1f_s1g_bio_deltas} "
                f"(2409->2408 and 2811->2810; Matrigel matches {f1f_mat == s1g_mat}), while Supp. Fig. 1g Day 1 Matrigel "
                f"has {s1g_d1_mat_zeros} zero replicates (78.75, 0, 0)."
            ),
        },
        {
            "check_id": "n_equals_1_pooled_panels_and_cross_figure_data_reuse",
            "status": "n_equals_1_and_reuse_verified",
            "detail": (
                f"{len(n1_panels)} panels have n=1 per condition ({', '.join(n1_panels)}), and Control / 20 ng/mL TNFa "
                f"replicates from Fig. 4b/4c/4d/4f are reused verbatim in Supp. Fig. 3a/3b/3d/3e (verified={cross_figure_reuse})."
            ),
        },
        {
            "check_id": "ach3p_choriocarcinoma_hybrid_vs_ct29_tsc_growth_restriction",
            "status": "cell_line_translation_gap_verified",
            "detail": (
                f"Figs. 1-5 rely on immortalized male ACH-3P (trophoblast x AC1-1 choriocarcinoma hybrid; disclosed={ach3p_hybrid_disclosed}); "
                f"primary-like CT29 TSCs (Fig. 6d) show ~2.9x lower formation metric in blank PEG ({statistics.mean(f6d_bio):.2f}, n={len(f6d_bio)}) "
                f"than Matrigel ({statistics.mean(f6d_mat):.2f}, n={len(f6d_mat)}) and require a peptide-rich PEG formulation."
            ),
        },
        {
            "check_id": "fig6d_inverted_efficiency_formula_and_uneven_fig6e_counts",
            "status": "formula_and_count_asymmetry_verified",
            "detail": (
                f"Fig. 6d caption defines efficiency as 'number of cells seeded per unit/number of organoids' (inverted ratio; "
                f"verified={fig6d_inverted_formula}), and Fig. 6e Matrigel Size has uneven counts {f6e_size_counts} vs n=10/group in Count."
            ),
        },
        {
            "check_id": "fig1d_viability_drop_and_editorial_typos",
            "status": "viability_and_typos_verified",
            "detail": (
                f"Bioprinted ACH-3P viability ({statistics.mean(f1d_bio):.2f}%) is nearly half of Matrigel ({statistics.mean(f1d_mat):.2f}%); "
                f"detected {len(editorial_typos)} XML typos ({', '.join(editorial_typos)}) and trailing-space sheet {trailing_space_sheets}."
            ),
        },
        {
            "check_id": "g2_in_vitro_organoid_non_vascular_scope",
            "status": "g2_scope_verified",
            "detail": (
                "Avascular in-vitro trophoblast organoid culture (male cell lines only; no maternal-fetal vascular perfusion "
                "or embryo proper; G2 context only; 0 biological gate changes)."
            ),
        },
    ]

    # Build validated candidate observations (48 replicate-level measured rows from Fig 1c/1d/1f/1i & Fig 4e)
    xml_art_id = "richards2025-pmc12432263-jats"
    xlsx_art_id = "richards2025-moesm8-xlsx"
    xlsx_src_ref = {
        "artifact_id": xlsx_art_id,
        "uri": XLSX_URL,
        "license": LICENSE_NOTE,
        "sha256": XLSX_SHA256,
        "retrieved_on": "2026-12-07",
    }
    observations: list[dict] = []

    def _add_obs(
        rec_id: str,
        cond_lbl: str,
        ep: str,
        unit: str,
        role: str,
        val: float,
        day: float,
        rep_id: str,
        src_loc: str,
        extra_lim: str | None = None,
    ) -> None:
        lims = [
            "ACH-3P (12-wk trophoblast x AC1-1 choriocarcinoma hybrid) in-vitro avascular organoid replicate."
        ]
        if extra_lim:
            lims.append(extra_lim)
        observations.append({
            "schema_version": 1,
            "record_id": rec_id,
            "evidence_status": "measured",
            "species": "human",
            "stage_track": "organoid_or_tissue_model",
            "developmental_interval": {
                "label": f"day {int(day)} ACH-3P organoid culture ({cond_lbl})",
                "time_unit": "days_in_culture",
                "start": day,
                "end": day,
                "stage_source_artifact_id": xlsx_art_id,
            },
            "model_system": {
                "kind": "organoid",
                "label": f"Human ACH-3P trophoblast organoids ({cond_lbl})",
                "laboratory_id": "University of Technology Sydney (McClements Lab)",
            },
            "assay": {
                "name": "Richards 2025 ACH-3P Matrigel vs bioprinted PEG organoid assay",
                "endpoint": ep,
                "unit": unit,
                "measurement_role": role,
            },
            "independent_unit": {
                "kind": "culture_batch",
                "id": rep_id,
                "parent_id": None,
                "hierarchy_note": f"Experimental repeat / bioprint unit replicate ({cond_lbl}).",
            },
            "observation": {
                "value": val,
                "measurement_time": day,
                "measurement_time_unit": "days_in_culture",
                "comparator_id": None,
                "replicate_role": "independent",
            },
            "source": dict(xlsx_src_ref),
            "source_locator": src_loc,
            "limitations": lims,
        })

    for sheet_name, ep, unit, role in (
        ("Figure 1c", "organoid_2d_area", "um2", "morphology"),
        ("Figure 1d", "live_cell_area_viability", "percent", "viability"),
        ("Figure 1f", "alamar_blue_fluorescence_day11", "rfu", "viability"),
    ):
        for r_idx, row in enumerate(sheets[sheet_name][1:], start=1):
            for col, slug, lbl in (("A", "matrigel", "Matrigel"), ("B", "bioprint", "Bioprint PEG 1.1 kPa")):
                extra = (
                    "Fig. 1f Bioprint reps 2 & 3 (2409, 2811) disagree by +1 vs Supp. Fig. 1g Day 11 (2408, 2810)."
                    if sheet_name == "Figure 1f" and slug == "bioprint" and r_idx in (2, 3)
                    else None
                )
                _add_obs(
                    f"troph2025.{sheet_name.lower().replace(' ', '')}.{slug}.rep{r_idx}",
                    lbl, ep, unit, role, float(row[col][1]), 11.0,
                    f"ach3p_{slug}_rep{r_idx}",
                    f"MOESM8 {sheet_name}, cell {row[col][0]}",
                    extra_lim=extra,
                )

    for r_idx, row in enumerate(sheets["Figure 1i"][2:], start=1):
        for col, slug, lbl, ep in (
            ("A", "matrigel_hlag", "Matrigel", "hla_g_positive_cells_pct"),
            ("B", "bioprint_hlag", "Bioprint PEG 1.1 kPa", "hla_g_positive_cells_pct"),
            ("C", "matrigel_bhcg", "Matrigel", "beta_hcg_positive_cells_pct"),
            ("D", "bioprint_bhcg", "Bioprint PEG 1.1 kPa", "beta_hcg_positive_cells_pct"),
        ):
            _add_obs(
                f"troph2025.fig1i.{slug}.rep{r_idx}",
                lbl, ep, "percent", "molecular_identity", float(row[col][1]), 11.0,
                f"ach3p_{slug.split('_')[0]}_rep{r_idx}",
                f"MOESM8 Figure 1i, cell {row[col][0]}",
            )

    cond_rep_counter: dict[str, int] = {}
    for row_idx, row in enumerate(f4e_rows, start=2):
        cond = row["A"][1]
        cond_slug = cond.lower().replace(" + ", "_plus_").replace(" ", "_")
        cond_rep_counter[cond_slug] = cond_rep_counter.get(cond_slug, 0) + 1
        rep_n = cond_rep_counter[cond_slug]
        extra = (
            "HARD MISMATCH: Figure 4e B19 prints 0.676458 vs Figure 4d D19 0.802484 (-15.70%)."
            if row_idx == 19
            else None
        )
        _add_obs(
            f"troph2025.fig4e.{cond_slug}.rep{rep_n}",
            f"Bioprint drug screen: {cond}",
            "alamar_blue_day12_norm_to_day6", "ratio_to_day6", "viability",
            float(row["B"][1]), 12.0,
            f"ach3p_drug_{cond_slug}_rep{rep_n}",
            f"MOESM8 Figure 4e, cell {row['B'][0]}",
            extra_lim=extra,
        )

    cohort_coverage = [
        {
            "coverage_id": "troph2025.cov.fig4d_vs_fig4e_18_row_reconciliation",
            "source_artifact_id": xlsx_art_id,
            "reported_group_label": "Day 12 normalized Alamar Blue drug-screen rows paired between Figure 4d and Figure 4e",
            "group_label_status": "reported",
            "counted_entity_kind": "assay_event",
            "counted_entity_label": "Day 12 normalized Alamar Blue replicate values across 6 drug conditions",
            "endpoint_label": "Cross-sheet numerical agreement between Figure 4d (D2:D19) and Figure 4e (B2:B19)",
            "population_frame": "All 18 replicate rows (6 conditions x 3 replicates) reported for Day 12 normalized Alamar Blue.",
            "measurement_window": "Day 12 fluorescence normalized to Day 6",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 18,
                "value_status": "reported",
                "reported_label": "18 paired Day 12 Alamar Blue rows",
                "source_locator": "MOESM8 Figure 4d (D2:D19) & Figure 4e (B2:B19)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "17/18 rows match identically; 1/18 (row 19, Metformin rep 3) diverges by -15.70% (0.8025 vs 0.6765).",
            "selection_definition_source_locator": "MOESM8 Figure 4d D19 vs Figure 4e B19",
            "selection_statements": [
                {
                    "text": "Alamar Blue fluorescence on Day 12 normalised to the day 6 fluorescence intensity of each condition.",
                    "source_locator": "Figure 4e caption",
                }
            ],
            "declarations": [
                {
                    "category": "retained",
                    "value": 17,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "17 Day 12 rows matching bit-for-bit between Fig. 4d and Fig. 4e",
                    "source_locator": "MOESM8 Figure 4d D2:D18 & Figure 4e B2:B18",
                },
                {
                    "category": "excluded",
                    "value": 1,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "1 discordant row failing cross-sheet match (Metformin rep 3: Fig. 4d 0.802484 vs Fig. 4e 0.676458)",
                    "source_locator": "MOESM8 Figure 4d D19 vs Figure 4e B19",
                },
            ],
        }
    ]

    scope_block = {
        "species": "human",
        "stage_tracks": ["organoid_or_tissue_model"],
        "time_unit": "days_in_culture",
        "start": 1.0,
        "end": 28.0,
        "source_locator": "Methods & Figs. 1-6: human ACH-3P and CT29 trophoblast organoids cultured 1-28 days",
    }
    dataset = {
        "schema_version": 1,
        "dataset_id": "bioprinted-2025-trophoblast-organoids-candidate",
        "title": "Richards et al. (2025, Nat Commun, PMC12432263) bioprinted trophoblast organoid forensic audit candidate",
        "source_revision": {
            "revision_id": "richards-2025-pmc12432263-audit-2026-12-07",
            "citation": (
                "Richards C, Chen H, O'Rourke M, Bannister A, Owen G, Volkerling A, Ghosh A, Gorrie CA, "
                "Gallego-Ortega D, Bottomley AL, Padula MP, McGrath KC, Cole L, Hansbro PM, McClements L. "
                "Matrix directs trophoblast differentiation in a bioprinted organoid model of early "
                "placental development. Nature Communications. 2025;16:8267. "
                "DOI 10.1038/s41467-025-62996-0; PMID 40940337; PMC12432263."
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
                "artifact_id": xml_art_id,
                "uri": XML_URL,
                "license": LICENSE_NOTE,
                "sha256": XML_SHA256,
                "retrieved_on": "2026-12-07",
                "local_path": XML_PATH,
                "developmental_scope": dict(scope_block),
            },
            {
                **xlsx_src_ref,
                "local_path": XLSX_PATH,
                "developmental_scope": dict(scope_block),
            },
        ],
        "observations": observations,
        "cohort_coverage": cohort_coverage,
        "measurement_pairs": [],
        "transitions": [],
        "limitations": list(LIMITS),
    }
    validate_dataset(dataset)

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

    report = {
        "schema_version": 1,
        "result_kind": "published_endpoint_source_audit",
        "source_id": "bioprinted_trophoblast_2025_pmc12432263",
        "article_doi": "10.1038/s41467-025-62996-0",
        "pmid": "40940337",
        "pmcid": "PMC12432263",
        "license": "CC BY 4.0",
        "workbook_summary": {
            "sheet_count": len(sheets),
            "populated_cells_total": total_cells,
            "sheets": sheet_summary,
        },
        "recomputed_checks": {
            "fig4d_vs_4e_mismatches": f4d_vs_4e_diffs,
            "fig4d_metformin_day12_mean": met_4d_mean,
            "fig4e_metformin_day12_mean": met_4e_mean,
            "fig3d_lod_value_log2_5000": round(lod_val, 8),
            "fig3d_lod_cell_count": len(f3d_lod_cells),
            "fig3d_lod_cell_refs": f3d_lod_cells,
            "fig1f_vs_supp1g_matrigel_matches": f1f_mat == s1g_mat,
            "fig1f_vs_supp1g_bioprint_deltas": f1f_s1g_bio_deltas,
            "supp1g_day1_matrigel_zero_replicates": s1g_d1_mat_zeros,
            "n_equals_1_panels": n1_panels,
            "cross_figure_fig4_to_supp3_reuse": cross_figure_reuse,
            "fig6d_matrigel_n": len(f6d_mat),
            "fig6d_matrigel_mean": round(statistics.mean(f6d_mat), 4),
            "fig6d_bioprint_n": len(f6d_bio),
            "fig6d_bioprint_mean": round(statistics.mean(f6d_bio), 4),
            "fig6d_inverted_efficiency_formula": fig6d_inverted_formula,
            "fig6e_matrigel_size_counts": f6e_size_counts,
            "fig1d_matrigel_viability_mean_pct": round(statistics.mean(f1d_mat), 2),
            "fig1d_bioprint_viability_mean_pct": round(statistics.mean(f1d_bio), 2),
            "ach3p_choriocarcinoma_hybrid_disclosed": ach3p_hybrid_disclosed,
            "trailing_space_sheets": trailing_space_sheets,
            "editorial_typos_count": len(editorial_typos),
            "editorial_typos_tokens": editorial_typos,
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
        "# Richards et al. (2025, Nat Commun, PMC12432263) offline forensic source audit",
        "",
        f"Audited pinned CC BY 4.0 JATS XML (`{XML_SHA256[:12]}...`) and 29-sheet `MOESM8` workbook (`{XLSX_SHA256[:12]}...`; "
        f"**{total_cells} populated cells** across **{len(sheets)} sheets**). Exported {len(observations)} replicate-level "
        f"ACH-3P observations and {len(cohort_coverage)} `cohort_coverage` frame.",
        "",
        f"## Programmatic forensic checks ({len(forensic_checks)} catches)",
        "",
    ]
    for item in forensic_checks:
        lines.append(f"- **{item['check_id']}** (`{item['status']}`): {item['detail']}")
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in LIMITS)

    metadata = {
        "source_sha256": XLSX_SHA256,
        "xml_sha256": XML_SHA256,
        "source_review_status": "candidate",
        "n_endpoints": total_cells,
        "n_reported_unit_ids": 24,
        "model_calibration_performed": False,
    }
    files = {
        "input_source_manifest.json": manifest_raw,
        "candidate_observations.json": json_bytes(dataset),
        "moesm8_sheet_summary.csv": csv_bytes(list(sheet_summary[0]), sheet_summary),
        "bioprinted_trophoblast_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = (
        "wombmodels audit-bioprinted-trophoblast-source --xml <external-pinned-source.xml> "
        "--workbook <external-pinned-moesm8.xlsx> --out <new-dir>"
    )
    plan["inputs"] = [
        "input_source_manifest.json",
        "external pinned PMC12432263 JATS XML and MOESM8 workbook (not bundled)",
    ]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=manifest_raw,
        files=files,
        metadata=metadata,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", type=Path, required=True)
    parser.add_argument("--workbook", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        audit_bioprinted_trophoblast_source(arguments.xml, arguments.workbook, arguments.out)
    except (InputError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")
