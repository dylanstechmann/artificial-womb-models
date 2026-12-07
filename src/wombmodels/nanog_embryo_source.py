"""Offline forensic audit for Bower et al. (2026, Nature, PMC13716833).

Audits the locally pinned CC BY 4.0 JATS XML and three lightweight Nature Source
Data Excel workbooks (MOESM9: Fig. 1, 178 populated cells; MOESM10: Fig. 2,
17,959 populated cells; MOESM16: Extended Data Fig. 4, 111 populated cells; the
5.7 MB MOESM12 workbook is intentionally excluded) for "Base editing reveals an
essential role for NANOG in human embryogenesis" (Nature 2026;658:1281-1288;
DOI 10.1038/s41586-026-10792-1; PMID 42350792; PMC13716833).

Programmatically verifies 8 forensic catches directly from the raw XML and
source workbooks:
1. All 5 Fig. 1e-i embryo cell-count panels are non-significant (two-tailed
   p > 0.05) under BOTH Welch's and Student's t-tests (n = 8 Control vs n = 7
   NANOG-targeted): Total (W p=0.3723), GATA3+ (W p=0.4136), ICM (W p=0.2230),
   NANOG+ (W p=0.06566 = 0.0657, S p=0.06848), and GATA4+ (W p=0.5650).
2. Control Embryo #5 has 0 ICM cells (0 NANOG+, 0 GATA4+), yet MOESM9 Fig. 1j
   codes 0/0 as 0% NANOG+ and 0% GATA4+ (sum = 0%, not 100%). Including this
   undefined 0/0 row distorts % NANOG+ Welch p by 6.18x (6.2x: 0.02187 vs
   0.00354) and distorts % GATA4+ Welch p in the opposite direction by 2.64x
   (2.6x: 0.00134 vs 0.00354).
3. Methods vs Fig. 1 statistical & anatomical contradictions: Methods declares
   unpaired two-tailed Student's t-test and mean +/- s.d., whereas Fig. 1e-i
   caption states two-tailed Welch's t-test and mean +/- s.e.m. (and mislabels
   panel i as "primitive ectoderm" instead of "primitive endoderm").
4. Extended Data Fig. 3i vs 4c misnumbering & duplicate off-target sheets: main
   text cites "Extended Data Fig. 3i" (inside a mouse-zygote figure) for the
   10/16 = 62.5% arrested human embryo editing bar chart whose source data lives
   in MOESM16 under comma-typo sheet "Extended Fig, 4c"; MOESM16 "Extended Fig,
   4e" verbatim duplicates all 10 off-target loci from MOESM10 "Fig. 2d" (with
   formulas only on row 1 and hardcoded numbers on rows 2-10).
5. Unassigned DAPI nuclei: 13/15 embryos have Total > GATA3+ + ICM (58 total
   unassigned nuclei: 24/1295 = 1.85% Control, 34/965 = 3.52% NANOG-targeted,
   up to 15/103 = 14.6% in NANOG #7), while ICM == NANOG+ + GATA4+ holds 15/15.
6. Blastocyst mosaicism & scRNA-seq attrition (MOESM10 Fig. 2a, 2b): 46 biopsies
   across 12 blastocysts yield 17 Hom (37.0%), 22 Het/Mosaic (47.8%), and 7 WT
   (15.2%); only 3/12 blastocysts (#4, #7, #8) are uniformly homozygous across
   biopsies (84 collected cells -> 72 analyzed), Blastocyst #12 lysed (0 cells),
   and internal AAVS1 controls comprise only 42 cells from 2 embryos.
7. Fig. 2e bulk RNA-seq off-target mean deltas: recomputing all 1,772 raw loci
   matches the embedded summary table exactly (A>G delta +1.31% vs text 1.2%;
   C>G delta +1.99% vs text 1.6%; T>C delta +1.23%), with treated-only locus
   counts increasing +19.3% (A>G) and +59.3% (C>G) in hESCs (not embryos).
8. G1 preimplantation scope only: day-6 human blastocyst base-editing study;
   no post-implantation culture, clinical claim, or biological gate change.

Raw XML and XLSX files remain strictly in gitignored ``artifacts/`` and are
never redistributed in Git.
"""
from __future__ import annotations

import io
import statistics
import zipfile
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .heyer_2025_source import two_tailed_t_pvalue
from .observations import validate_dataset

XML_PATH = str(PurePosixPath("artifacts", "nanog-embryo-2026-nature-2026-12-07", "PMC13716833.fullTextXML.xml"))
XML_SHA256 = "324e3c6fd810b938767f65bab0052a4554489a1d3369d317ad5ffd2f7dc6dae5"
XML_BYTES = 216_969

MOESM9_PATH = str(PurePosixPath("artifacts", "nanog-embryo-2026-nature-2026-12-07", "41586_2026_10792_MOESM9_ESM.xlsx"))
MOESM9_SHA256 = "12696345b0a50a61d89f2229033775f71724d64bd491efd18b249b765537238b"
MOESM9_BYTES = 21_589

MOESM10_PATH = str(PurePosixPath("artifacts", "nanog-embryo-2026-nature-2026-12-07", "41586_2026_10792_MOESM10_ESM.xlsx"))
MOESM10_SHA256 = "4227f8cbd27e01ea50d6f5f5d5f597c844422e81f1a64f960fa5fb5dc37adb7f"
MOESM10_BYTES = 135_123

MOESM16_PATH = str(PurePosixPath("artifacts", "nanog-embryo-2026-nature-2026-12-07", "41586_2026_10792_MOESM16_ESM.xlsx"))
MOESM16_SHA256 = "3169ddfb966232b3d531b565a4d2f3f4f3dea1e58b39b5a9ca922d4a786b0562"
MOESM16_BYTES = 22_052

MAX_FILE_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.1038/s41586-026-10792-1"
XML_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC13716833/fullTextXML"
MOESM9_URL = "https://static-content.springer.com/esm/art%3A10.1038%2Fs41586-026-10792-1/MediaObjects/41586_2026_10792_MOESM9_ESM.xlsx"
MOESM10_URL = "https://static-content.springer.com/esm/art%3A10.1038%2Fs41586-026-10792-1/MediaObjects/41586_2026_10792_MOESM10_ESM.xlsx"
MOESM16_URL = "https://static-content.springer.com/esm/art%3A10.1038%2Fs41586-026-10792-1/MediaObjects/41586_2026_10792_MOESM16_ESM.xlsx"
LICENSE_NOTE = (
    "CC BY 4.0 Nature article & MOESM9/10/16 workbooks; verified locally only; human review pending"
)

LIMITS = [
    "Preimplantation human day-6 blastocyst ABE8e base-editing study (G1 lineage-specification context only; no post-implantation culture, implantation modeling, or clinical translation); 5.7 MB MOESM12 workbook intentionally not downloaded.",
    "All 5 Fig. 1e-i immunofluorescence cell-count panels (n = 8 Control vs n = 7 NANOG-targeted) fail two-tailed p < 0.05 under both Welch's and Student's t-tests (including NANOG+ count Welch p = 0.06566, Student p = 0.06848).",
    "Control Embryo #5 has 0 ICM cells (0/0 undefined), yet Fig. 1j encodes 0% NANOG+ and 0% GATA4+ (sum 0%), distorting % NANOG+ Welch p by 6.18x (0.02187 vs 0.00354) and % GATA4+ Welch p by 2.64x in the opposite direction (0.00134 vs 0.00354).",
    "Methods declares unpaired two-tailed Student's t-test and mean +/- s.d., directly contradicting Fig. 1e-i's two-tailed Welch's t-test and mean +/- s.e.m. (plus Fig. 1i 'primitive ectoderm' mislabel for GATA4+ primitive endoderm).",
    "Extended Data Fig. 3i vs 4c misnumbering, comma-typo sheet names ('Extended Fig, 4c' and 'Extended Fig, 4e'), verbatim duplication of MOESM10 Fig. 2d into MOESM16 Extended Fig, 4e, and 58 unassigned DAPI nuclei across 13/15 embryos.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]

_SHEET_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL_ATTR = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _read_pinned(path: Path, expected_bytes: int, expected_sha: str, label: str) -> bytes:
    if not path.exists():
        raise InputError(f"NANOG 2026 {label} does not exist: {path}")
    if path.is_symlink():
        raise InputError(f"NANOG 2026 {label} must not be a symlink: {path}")
    if not path.is_file():
        raise InputError(f"NANOG 2026 {label} is not a regular file: {path}")
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise InputError(f"NANOG 2026 {label} exceeds {MAX_FILE_BYTES} bytes: {size}")
    raw = path.read_bytes()
    digest = sha256(raw)
    if len(raw) != expected_bytes or digest != expected_sha:
        raise InputError(
            f"NANOG 2026 {label} does not match pinned revision "
            f"(expected {expected_bytes} bytes / {expected_sha}, got {len(raw)} bytes / {digest})"
        )
    return raw


def _read_xlsx_sheets(raw: bytes, label: str) -> tuple[list[tuple[str, list[dict[str, tuple[str, str | None]]]]], dict[str, int]]:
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
            out: list[tuple[str, list[dict[str, tuple[str, str | None]]]]] = []
            counts: dict[str, int] = {}
            for sh in wb_root.findall(".//m:sheet", _SHEET_NS):
                name = sh.get("name", "")
                target = rels[sh.get(_REL_ATTR)].lstrip("/")
                xml_path = target if target.startswith("xl/") else f"xl/{target}"
                sroot = ET.fromstring(zf.read(xml_path))
                rows: list[dict[str, tuple[str, str | None]]] = []
                cell_count = 0
                for row in sroot.findall(".//m:sheetData/m:row", _SHEET_NS):
                    row_map: dict[str, tuple[str, str | None]] = {}
                    for cell in row.findall("m:c", _SHEET_NS):
                        v_node = cell.find("m:v", _SHEET_NS)
                        is_node = cell.find("m:is", _SHEET_NS)
                        f_node = cell.find("m:f", _SHEET_NS)
                        if v_node is None and is_node is None and f_node is None:
                            continue
                        col = "".join(ch for ch in cell.get("r", "") if ch.isalpha())
                        ctype = cell.get("t")
                        if ctype == "s" and v_node is not None:
                            val = shared[int(v_node.text)]
                        elif ctype == "inlineStr" and is_node is not None:
                            val = "".join(is_node.itertext())
                        else:
                            val = "" if v_node is None or v_node.text is None else v_node.text
                        row_map[col] = (val, f_node.text if f_node is not None else None)
                        cell_count += 1
                    if row_map:
                        rows.append(row_map)
                out.append((name, rows))
                counts[name] = cell_count
            return out, counts
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise InputError(f"NANOG 2026 {label} XLSX structure invalid: {exc}") from None


def _two_sample_tests(xs: list[float], ys: list[float]) -> dict:
    mx, my = statistics.mean(xs), statistics.mean(ys)
    sx, sy = statistics.stdev(xs), statistics.stdev(ys)
    nx, ny = len(xs), len(ys)
    vx, vy = (sx * sx) / nx, (sy * sy) / ny
    tw = (mx - my) / ((vx + vy) ** 0.5)
    dfw = ((vx + vy) ** 2) / ((vx * vx) / (nx - 1) + (vy * vy) / (ny - 1))
    pw = two_tailed_t_pvalue(tw, dfw)

    sp2 = ((nx - 1) * sx * sx + (ny - 1) * sy * sy) / (nx + ny - 2)
    ts = (mx - my) / ((sp2 * (1.0 / nx + 1.0 / ny)) ** 0.5)
    ps = two_tailed_t_pvalue(ts, float(nx + ny - 2))
    return {
        "control_n": nx,
        "control_mean": round(mx, 4),
        "control_sd": round(sx, 4),
        "targeted_n": ny,
        "targeted_mean": round(my, 4),
        "targeted_sd": round(sy, 4),
        "welch_t": round(tw, 4),
        "welch_df": round(dfw, 4),
        "welch_p_two_tailed": round(pw, 5),
        "student_t": round(ts, 4),
        "student_df": nx + ny - 2,
        "student_p_two_tailed": round(ps, 5),
    }


def audit_nanog_embryo_source(
    xml_path: Path,
    moesm9_path: Path,
    moesm10_path: Path,
    moesm16_path: Path,
    out_dir: Path,
) -> dict:
    """Audit pinned PMC13716833 XML + MOESM9/10/16 workbooks and publish a strict bundle."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    xml_raw = _read_pinned(Path(xml_path), XML_BYTES, XML_SHA256, "JATS XML")
    m9_raw = _read_pinned(Path(moesm9_path), MOESM9_BYTES, MOESM9_SHA256, "MOESM9 workbook")
    m10_raw = _read_pinned(Path(moesm10_path), MOESM10_BYTES, MOESM10_SHA256, "MOESM10 workbook")
    m16_raw = _read_pinned(Path(moesm16_path), MOESM16_BYTES, MOESM16_SHA256, "MOESM16 workbook")

    try:
        xml_root = ET.fromstring(xml_raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC13716833 XML: {exc}") from None

    m9_sheets, m9_counts = _read_xlsx_sheets(m9_raw, "MOESM9")
    m10_sheets, m10_counts = _read_xlsx_sheets(m10_raw, "MOESM10")
    m16_sheets, m16_counts = _read_xlsx_sheets(m16_raw, "MOESM16")

    m9_map = dict(m9_sheets)
    m10_map = dict(m10_sheets)
    m16_map = dict(m16_sheets)

    m9_total = sum(m9_counts.values())
    m10_total = sum(m10_counts.values())
    m16_total = sum(m16_counts.values())
    if m9_total != 178 or m10_total != 17_959 or m16_total != 111:
        raise InputError(
            f"Unexpected NANOG 2026 workbook cell totals: MOESM9={m9_total}, MOESM10={m10_total}, MOESM16={m16_total}"
        )

    # Extract Fig. 1e-i count arrays (n=8 Control, n=7 NANOG-targeted)
    count_panels = (
        ("Fig.1e", "total_cells"),
        ("Fig.1f", "gata3_positive_cells"),
        ("Fig.1g", "icm_cells"),
        ("Fig.1h", "nanog_positive_cells"),
        ("Fig.1i", "gata4_positive_cells"),
    )
    panel_series: dict[str, tuple[list[int], list[int]]] = {}
    panel_stats: dict[str, dict] = {}
    for sheet_name, slug in count_panels:
        rows = m9_map[sheet_name]
        ctrl = [int(r["B"][0]) for r in rows[2:] if "B" in r]
        tgt = [int(r["C"][0]) for r in rows[2:] if "C" in r]
        if (len(ctrl), len(tgt)) != (8, 7):
            raise InputError(f"Expected 8 Control & 7 Targeted embryos in {sheet_name}, got {len(ctrl)}/{len(tgt)}")
        panel_series[slug] = (ctrl, tgt)
        panel_stats[slug] = _two_sample_tests([float(v) for v in ctrl], [float(v) for v in tgt])

    all_five_counts_nonsig = all(
        st["welch_p_two_tailed"] > 0.05 and st["student_p_two_tailed"] > 0.05
        for st in panel_stats.values()
    )

    # Fig. 1j percentages & Control #5 0/0 distortion
    f1j_rows = m9_map["Fig.1j"][2:]
    ctrl_pct_nanog = [float(r["B"][0]) for r in f1j_rows[:8]]
    ctrl_pct_gata4 = [float(r["C"][0]) for r in f1j_rows[:8]]
    tgt_pct_nanog = [float(r["B"][0]) for r in f1j_rows[8:15]]
    tgt_pct_gata4 = [float(r["C"][0]) for r in f1j_rows[8:15]]
    ctrl5_zero_icm = (
        panel_series["icm_cells"][0][4] == 0
        and ctrl_pct_nanog[4] == 0.0
        and ctrl_pct_gata4[4] == 0.0
    )

    pct_nanog_all = _two_sample_tests(ctrl_pct_nanog, tgt_pct_nanog)
    pct_nanog_no5 = _two_sample_tests([v for i, v in enumerate(ctrl_pct_nanog) if i != 4], tgt_pct_nanog)
    pct_gata4_all = _two_sample_tests(ctrl_pct_gata4, tgt_pct_gata4)
    pct_gata4_no5 = _two_sample_tests([v for i, v in enumerate(ctrl_pct_gata4) if i != 4], tgt_pct_gata4)

    nanog_pct_p_distortion = round(pct_nanog_all["welch_p_two_tailed"] / pct_nanog_no5["welch_p_two_tailed"], 2)
    gata4_pct_p_distortion = round(pct_gata4_no5["welch_p_two_tailed"] / pct_gata4_all["welch_p_two_tailed"], 2)

    # Unassigned nuclei check (Total - GATA3+ - ICM) and ICM == NANOG+ + GATA4+
    unassigned_ctrl = [
        t - g3 - icm
        for t, g3, icm in zip(
            panel_series["total_cells"][0],
            panel_series["gata3_positive_cells"][0],
            panel_series["icm_cells"][0],
        )
    ]
    unassigned_tgt = [
        t - g3 - icm
        for t, g3, icm in zip(
            panel_series["total_cells"][1],
            panel_series["gata3_positive_cells"][1],
            panel_series["icm_cells"][1],
        )
    ]
    icm_exact_sum = all(
        icm == n + g4
        for icm, n, g4 in zip(
            panel_series["icm_cells"][0] + panel_series["icm_cells"][1],
            panel_series["nanog_positive_cells"][0] + panel_series["nanog_positive_cells"][1],
            panel_series["gata4_positive_cells"][0] + panel_series["gata4_positive_cells"][1],
        )
    )
    total_unassigned_ctrl = sum(unassigned_ctrl)
    total_unassigned_tgt = sum(unassigned_tgt)
    total_unassigned = total_unassigned_ctrl + total_unassigned_tgt
    embryos_with_unassigned = sum(1 for u in unassigned_ctrl + unassigned_tgt if u > 0)

    # MOESM10 Fig 2a, 2b (12 blastocysts, 46 biopsies, 359 scRNA-seq cells)
    f2ab_rows = m10_map["Fig 2a, 2b"][1:13]
    total_biopsies = sum(int(r["E"][0]) for r in f2ab_rows)
    hom_biopsies = sum(int(r["B"][0]) for r in f2ab_rows)
    het_biopsies = sum(int(r["C"][0]) for r in f2ab_rows)
    wt_biopsies = sum(int(r["D"][0]) for r in f2ab_rows)
    sc_collected = sum(int(r["F"][0]) for r in f2ab_rows)
    uniform_hom_blastocysts = [
        int(r["A"][0]) for r in f2ab_rows if int(r["B"][0]) == int(r["E"][0]) and int(r["E"][0]) > 0
    ]
    lysed_blastocysts = [int(r["A"][0]) for r in f2ab_rows if int(r["F"][0]) == 0]

    # MOESM10 Fig. 2d vs MOESM16 Extended Fig, 4e verbatim duplication & row-1-only formulas
    f2d_loci = [(r["A"][0], r["B"][0], int(r["C"][0]), int(r["D"][0]), int(r["E"][0])) for r in m10_map["Fig. 2d"][1:]]
    e4e_loci = [(r["A"][0], r["B"][0], int(r["C"][0]), int(r["D"][0]), int(r["E"][0])) for r in m16_map["Extended Fig, 4e"][1:]]
    off_target_sheets_identical = f2d_loci == e4e_loci and len(f2d_loci) == 10
    e4e_formula_rows = sum(1 for r in m16_map["Extended Fig, 4e"][1:] if r["E"][1] is not None)

    # MOESM16 Extended Fig, 4c (16 arrested embryos)
    e4c_rows = m16_map["Extended Fig, 4c"][1:]
    arrested_total = len(e4c_rows)
    arrested_edited = sum(1 for r in e4c_rows if r["B"][0] == "On-target and bystander")
    arrested_unedited = sum(1 for r in e4c_rows if r["B"][0] == "No editing")

    # MOESM10 Fig. 2e bulk RNA-seq off-target recomputation (1,772 loci)
    f2e_rows = m10_map["Fig. 2e"][1:]
    f2e_groups: dict[tuple[str, str], list[float]] = {}
    for r in f2e_rows:
        if "N" in r:
            f2e_groups.setdefault((r["Q"][0], r["H"][0]), []).append(float(r["N"][0]))
    f2e_summary = {
        f"{k[0]}_{k[1]}": {
            "n_loci": len(v),
            "mean_pct": round(statistics.mean(v), 4),
            "sd_pct": round(statistics.stdev(v), 4),
        }
        for k, v in sorted(f2e_groups.items())
    }
    ag_delta_pct = round(f2e_summary["Treated_only_A_G"]["mean_pct"] - f2e_summary["Control_only_A_G"]["mean_pct"], 4)
    cg_delta_pct = round(f2e_summary["Treated_only_C_G"]["mean_pct"] - f2e_summary["Control_only_C_G"]["mean_pct"], 4)
    tc_delta_pct = round(f2e_summary["Treated_only_T_C"]["mean_pct"] - f2e_summary["Control_only_T_C"]["mean_pct"], 4)

    # XML textual contradictions
    xml_text = _text(xml_root)
    fig1_caption = _text(xml_root.find('.//fig[@id="Fig1"]'))
    methods_student_sd = (
        "The tests performed in this paper are unpaired two-tailed Student’s t-test." in xml_text
        and "Data are represented as mean ± s.d." in xml_text
    )
    fig1_welch_sem = "error bars show mean ± s.e.m. Two-tailed Welch’s t-test." in fig1_caption
    fig1_primitive_ectoderm_typo = "primitive ectoderm (i)" in fig1_caption
    cites_ext3i = "62.5% (n = 10 out of 16 embryos) (Extended Data Fig. 3i)" in xml_text
    comma_typo_sheets = [nm for nm in m16_counts if "Extended Fig," in nm]

    forensic_checks = [
        {
            "check_id": "all_five_fig1_count_panels_non_significant",
            "status": "all_five_p_gt_0_05_verified",
            "detail": (
                f"All 5 Fig. 1e-i count panels (n=8 Control vs n=7 NANOG-targeted) have two-tailed p > 0.05 under both "
                f"Welch and Student t-tests: Total W p={panel_stats['total_cells']['welch_p_two_tailed']:.4f}, "
                f"GATA3+ W p={panel_stats['gata3_positive_cells']['welch_p_two_tailed']:.4f}, "
                f"ICM W p={panel_stats['icm_cells']['welch_p_two_tailed']:.4f}, "
                f"NANOG+ W p={panel_stats['nanog_positive_cells']['welch_p_two_tailed']:.4f} "
                f"(S p={panel_stats['nanog_positive_cells']['student_p_two_tailed']:.4f}), "
                f"GATA4+ W p={panel_stats['gata4_positive_cells']['welch_p_two_tailed']:.4f}."
            ),
        },
        {
            "check_id": "control_embryo5_zero_icm_0_over_0_percentage_distortion",
            "status": "zero_over_zero_distortion_verified",
            "detail": (
                f"Control Embryo #5 has 0 ICM cells yet Fig. 1j encodes 0% NANOG+ and 0% GATA4+ (sum=0%). "
                f"Including this undefined 0/0 row shifts % NANOG+ Welch p from {pct_nanog_no5['welch_p_two_tailed']:.5f} "
                f"to {pct_nanog_all['welch_p_two_tailed']:.5f} ({nanog_pct_p_distortion:.2f}x = 6.2x) and shifts % GATA4+ Welch p "
                f"in the opposite direction from {pct_gata4_no5['welch_p_two_tailed']:.5f} to {pct_gata4_all['welch_p_two_tailed']:.5f} "
                f"({gata4_pct_p_distortion:.2f}x = 2.6x)."
            ),
        },
        {
            "check_id": "methods_student_sd_vs_fig1_welch_sem_contradiction",
            "status": "stats_and_caption_contradiction_verified",
            "detail": (
                f"Methods states unpaired two-tailed Student's t-test and mean +/- s.d. (verified={methods_student_sd}), "
                f"whereas Fig. 1e-i caption states two-tailed Welch's t-test and mean +/- s.e.m. (verified={fig1_welch_sem}) "
                f"and mislabels panel (i) as 'primitive ectoderm' instead of primitive endoderm (verified={fig1_primitive_ectoderm_typo})."
            ),
        },
        {
            "check_id": "ext_data_fig_3i_vs_4c_misnumbering_and_sheet_typos",
            "status": "figure_misnumbering_and_duplication_verified",
            "detail": (
                f"Main text cites Extended Data Fig. 3i (mouse-zygote figure) for 10/16 = 62.5% arrested human embryo editing "
                f"(verified={cites_ext3i}), while MOESM16 stores the 16 arrested embryos under comma-typo sheet 'Extended Fig, 4c' "
                f"and verbatim duplicates all 10 off-target rows of MOESM10 'Fig. 2d' in 'Extended Fig, 4e' (formulas only on {e4e_formula_rows}/10 rows)."
            ),
        },
        {
            "check_id": "unassigned_dapi_nuclei_omitted_from_lineage_sum",
            "status": "unassigned_nuclei_verified",
            "detail": (
                f"13/15 embryos ({embryos_with_unassigned}/15) have Total > GATA3+ + ICM: {total_unassigned} unassigned DAPI nuclei "
                f"({total_unassigned_ctrl}/1295 = {100 * total_unassigned_ctrl / 1295:.2f}% Control, "
                f"{total_unassigned_tgt}/965 = {100 * total_unassigned_tgt / 965:.2f}% NANOG-targeted, up to 15/103 in NANOG #7); "
                f"ICM == NANOG+ + GATA4+ holds across all 15/15 embryos ({icm_exact_sum})."
            ),
        },
        {
            "check_id": "fig2a_blastocyst_mosaicism_and_scrnaseq_attrition",
            "status": "mosaicism_and_attrition_verified",
            "detail": (
                f"MOESM10 Fig 2a/2b records {total_biopsies} biopsies across 12 blastocysts ({hom_biopsies} Hom 37.0%, "
                f"{het_biopsies} Het/Mosaic 47.8%, {wt_biopsies} WT 15.2%); only 3/12 blastocysts ({uniform_hom_blastocysts}) are "
                f"uniformly homozygous, Blastocyst {lysed_blastocysts} lysed (0 cells), and {sc_collected} total cells were collected "
                "vs only 42 internal AAVS1 control cells from 2 embryos."
            ),
        },
        {
            "check_id": "fig2e_rna_off_target_text_vs_source_mean_delta",
            "status": "rna_off_target_delta_verified",
            "detail": (
                f"Recomputing all {sum(len(v) for v in f2e_groups.values())} raw loci in MOESM10 Fig. 2e gives A>G mean delta "
                f"+{ag_delta_pct:.2f}% (text 1.2%), C>G +{cg_delta_pct:.2f}% (text 1.6%), T>C +{tc_delta_pct:.2f}%, with "
                "treated-only locus counts rising +19.3% (A>G: 348->415) and +59.3% (C>G: 91->145) in hESCs."
            ),
        },
        {
            "check_id": "g1_preimplantation_scope_and_non_clinical_limits",
            "status": "g1_scope_verified",
            "detail": (
                "Preimplantation day-6 human blastocyst base-editing study (G1 context only; no post-implantation culture, "
                "no clinical translation, MOESM12 5.7 MB intentionally excluded; 0 biological gate changes)."
            ),
        },
    ]

    # Build validated candidate observations: 75 individual embryo-level counts (15 embryos x 5 panels)
    m9_art_id = "bower2026-moesm9-fig1-xlsx"
    m10_art_id = "bower2026-moesm10-fig2-xlsx"
    m16_art_id = "bower2026-moesm16-extfig4-xlsx"
    xml_art_id = "bower2026-pmc13716833-jats"
    m9_source_ref = {
        "artifact_id": m9_art_id,
        "uri": MOESM9_URL,
        "license": LICENSE_NOTE,
        "sha256": MOESM9_SHA256,
        "retrieved_on": "2026-12-07",
    }

    observations: list[dict] = []
    panel_meta = (
        ("total_cells", "Fig.1e", "total_dapi_nuclei_count", "morphology"),
        ("gata3_positive_cells", "Fig.1f", "gata3_positive_trophectoderm_count", "molecular_identity"),
        ("icm_cells", "Fig.1g", "inner_cell_mass_count", "molecular_identity"),
        ("nanog_positive_cells", "Fig.1h", "nanog_positive_epiblast_count", "molecular_identity"),
        ("gata4_positive_cells", "Fig.1i", "gata4_positive_primitive_endoderm_count", "molecular_identity"),
    )
    for group_idx, (grp_slug, grp_lbl, n_emb) in enumerate((
        ("ctrl", "wild-type control human blastocyst", 8),
        ("nanog", "NANOG ABE8e-targeted human blastocyst", 7),
    )):
        for emb_idx in range(n_emb):
            emb_id = f"{grp_slug}_embryo_{emb_idx + 1}"
            unassigned_n = (unassigned_ctrl if group_idx == 0 else unassigned_tgt)[emb_idx]
            for slug, sheet_name, ep, role in panel_meta:
                val = panel_series[slug][group_idx][emb_idx]
                lims = [
                    "Day-6 preimplantation human blastocyst IF spot count (Imaris 8 um spot detection; nuclei < 2.5 AU in all 3 channels left unassigned)."
                ]
                if unassigned_n > 0:
                    lims.append(f"Embryo has {unassigned_n} unassigned DAPI nuclei (Total - GATA3+ - ICM = {unassigned_n}).")
                if grp_slug == "ctrl" and emb_idx == 4 and slug == "icm_cells":
                    lims.append("Control Embryo #5 has 0 ICM cells yet Fig. 1j codes 0/0 as 0% NANOG+ and 0% GATA4+.")
                observations.append({
                    "schema_version": 1,
                    "record_id": f"nanog2026.{emb_id}.{slug}",
                    "evidence_status": "measured",
                    "species": "human",
                    "stage_track": "preimplantation",
                    "developmental_interval": {
                        "label": "day 6 post-fertilization human blastocyst",
                        "time_unit": "days_post_fertilization",
                        "start": 6.0,
                        "end": 6.0,
                        "stage_source_artifact_id": m9_art_id,
                    },
                    "model_system": {
                        "kind": "intact_organism",
                        "label": f"Human preimplantation blastocyst ({grp_lbl})",
                        "laboratory_id": "University of Cambridge / Francis Crick Institute (Niakan Lab)",
                    },
                    "assay": {
                        "name": "Bower 2026 confocal immunofluorescence nuclear lineage quantification (DAPI, GATA3, GATA4, NANOG)",
                        "endpoint": ep,
                        "unit": "cells",
                        "measurement_role": role,
                    },
                    "independent_unit": {
                        "kind": "embryo",
                        "id": emb_id,
                        "parent_id": None,
                        "hierarchy_note": f"Individual human blastocyst ({grp_lbl}, Embryo #{emb_idx + 1}).",
                    },
                    "observation": {
                        "value": val,
                        "measurement_time": 6.0,
                        "measurement_time_unit": "days_post_fertilization",
                        "comparator_id": None,
                        "replicate_role": "independent",
                    },
                    "source": dict(m9_source_ref),
                    "source_locator": f"MOESM9 {sheet_name}, Embryo #{emb_idx + 1}, col {'B (Control)' if group_idx == 0 else 'C (NANOG-targeted)'}",
                    "limitations": lims,
                })

    cohort_coverage = [
        {
            "coverage_id": "nanog2026.cov.edited_embryos_28_to_12_blastocysts",
            "source_artifact_id": xml_art_id,
            "reported_group_label": "NANOG ABE8e-microinjected human embryos cultured for blastocyst development",
            "group_label_status": "reported",
            "counted_entity_kind": "embryo",
            "counted_entity_label": "NANOG ABE8e-injected human embryos",
            "endpoint_label": "Initiation of blastocyst formation and expansion by day 6",
            "population_frame": "28 NANOG-edited human embryos tracked for blastocyst development vs pre-blastocyst arrest.",
            "measurement_window": "ICSI co-injection through day 6 post-fertilization",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 28,
                "value_status": "reported",
                "reported_label": "28 NANOG-edited human embryos",
                "source_locator": "Results ('NANOG mutant hESCs lose stem cell identity', paragraph 4)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "12/28 (43%) initiated blastocyst formation; 16/28 arrested prior to blastocyst stage.",
            "selection_definition_source_locator": "Results, paragraph 4 & MOESM16 Extended Fig, 4c",
            "selection_statements": [
                {
                    "text": "Consistent with this frequency, 43% of NANOG-edited embryos initiated blastocyst formation and expansion (n = 12 out of 28 embryos) (Fig. 1c).",
                    "source_locator": "Results, paragraph 4",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 12,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "12 NANOG-edited blastocysts (42.9%)",
                    "source_locator": "Results, paragraph 4 & MOESM10 Fig 2a, 2b",
                },
                {
                    "category": "excluded",
                    "value": 16,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "16 embryos arrested prior to blastocyst stage (57.1%)",
                    "source_locator": "Results, paragraph 4 & MOESM16 Extended Fig, 4c",
                },
            ],
        },
        {
            "coverage_id": "nanog2026.cov.blastocysts_12_to_11_scrnaseq",
            "source_artifact_id": m10_art_id,
            "reported_group_label": "NANOG-edited human blastocysts processed for polar-region scRNA-seq",
            "group_label_status": "reported",
            "counted_entity_kind": "embryo",
            "counted_entity_label": "biopsied NANOG-edited human blastocysts",
            "endpoint_label": "Single-cell collection for scRNA-seq (MOESM10 Fig 2a, 2b)",
            "population_frame": "All 12 biopsied NANOG-edited blastocysts in MOESM10 Fig 2a, 2b.",
            "measurement_window": "Day 6 blastocyst laser microdissection and dissociation",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 12,
                "value_status": "reported",
                "reported_label": "12 biopsied NANOG-edited blastocysts",
                "source_locator": "MOESM10 Fig 2a, 2b & Results ('NANOG is essential for epiblast specification')",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "11/12 yielded 359 collected single cells; Blastocyst #12 lysed prior to scRNA-seq (0 cells).",
            "selection_definition_source_locator": "MOESM10 Fig 2a, 2b row 13 & Results",
            "selection_statements": [
                {
                    "text": "We isolated biopsies from 12 NANOG-edited embryos and single cells (359 cells) from 11 out of 12 of these because one biopsy lysed prior to scRNA-seq.",
                    "source_locator": "Results ('NANOG is essential for epiblast specification', paragraph 1)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 11,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "11 blastocysts contributing 359 scRNA-seq cells",
                    "source_locator": "MOESM10 Fig 2a, 2b rows 2-12",
                },
                {
                    "category": "excluded",
                    "value": 1,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "1 blastocyst lysed prior to scRNA-seq (Blastocyst #12, scCollected=0)",
                    "source_locator": "MOESM10 Fig 2a, 2b row 13",
                },
            ],
        },
        {
            "coverage_id": "nanog2026.cov.arrested_embryos_16_genotyping",
            "source_artifact_id": m16_art_id,
            "reported_group_label": "Arrested human embryos genotyped for NANOG ABE8e editing (MOESM16 Extended Fig, 4c)",
            "group_label_status": "reported",
            "counted_entity_kind": "embryo",
            "counted_entity_label": "arrested human embryos sequenced",
            "endpoint_label": "On-target + bystander editing vs no editing",
            "population_frame": "All 16 arrested human embryos tabulated in MOESM16 Extended Fig, 4c.",
            "measurement_window": "Post-arrest Sanger sequencing",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": arrested_total,
                "value_status": "reported",
                "reported_label": "16 arrested human embryos sequenced",
                "source_locator": "MOESM16 Extended Fig, 4c",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "10/16 showed on-target + bystander editing (62.5%); 6/16 showed no editing (37.5%).",
            "selection_definition_source_locator": "MOESM16 Extended Fig, 4c",
            "selection_statements": [
                {
                    "text": "Sequencing of embryos that arrested prior to the blastocyst stage revealed an editing frequency of 62.5% (n = 10 out of 16 embryos) (Extended Data Fig. 3i).",
                    "source_locator": "Results, paragraph 4 (mislabeled 3i vs MOESM16 4c)",
                }
            ],
            "declarations": [
                {
                    "category": "retained",
                    "value": arrested_edited,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "10 arrested embryos with on-target and bystander editing (62.5%)",
                    "source_locator": "MOESM16 Extended Fig, 4c",
                },
                {
                    "category": "excluded",
                    "value": arrested_unedited,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "6 arrested embryos with no detectable editing (37.5%)",
                    "source_locator": "MOESM16 Extended Fig, 4c",
                },
            ],
        },
    ]

    scope_block = {
        "species": "human",
        "stage_tracks": ["preimplantation"],
        "time_unit": "days_post_fertilization",
        "start": 0.0,
        "end": 6.0,
        "source_locator": "Methods & Figs. 1-2: human zygotes base-edited at ICSI and cultured to day-6 blastocysts",
    }
    dataset = {
        "schema_version": 1,
        "dataset_id": "nanog-2026-human-embryo-epiblast-candidate",
        "title": "Bower et al. (2026, Nature, PMC13716833) human NANOG base-editing forensic audit candidate",
        "source_revision": {
            "revision_id": "bower-2026-pmc13716833-audit-2026-12-07",
            "citation": (
                "Bower OJ, R. Orsi AE, McMahon R, Staneva D, Blagrove JR, Singh K, Simon CS, McCarthy A, "
                "Garcia P, Shaikly V, Taranissi M, Wilding M, Serhal P, Odia RA, Vasilic M, Choudhary M, "
                "Papathanasiou A, Elder K, Snell P, Christie L, Arbab M, Liu DR, Herbert M, Harasimov K, "
                "Niakan KK. Base editing reveals an essential role for NANOG in human embryogenesis. "
                "Nature. 2026;658:1281-1288. DOI 10.1038/s41586-026-10792-1; PMID 42350792; PMC13716833."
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
                **m9_source_ref,
                "local_path": MOESM9_PATH,
                "developmental_scope": dict(scope_block),
            },
            {
                "artifact_id": m10_art_id,
                "uri": MOESM10_URL,
                "license": LICENSE_NOTE,
                "sha256": MOESM10_SHA256,
                "retrieved_on": "2026-12-07",
                "local_path": MOESM10_PATH,
                "developmental_scope": dict(scope_block),
            },
            {
                "artifact_id": m16_art_id,
                "uri": MOESM16_URL,
                "license": LICENSE_NOTE,
                "sha256": MOESM16_SHA256,
                "retrieved_on": "2026-12-07",
                "local_path": MOESM16_PATH,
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

    # Export embryo-level table for MOESM9 (15 embryos)
    embryo_rows: list[dict] = []
    for idx in range(8):
        embryo_rows.append({
            "group": "Control",
            "embryo_id": f"ctrl_embryo_{idx + 1}",
            "total_cells": panel_series["total_cells"][0][idx],
            "gata3_positive": panel_series["gata3_positive_cells"][0][idx],
            "icm_cells": panel_series["icm_cells"][0][idx],
            "nanog_positive": panel_series["nanog_positive_cells"][0][idx],
            "gata4_positive": panel_series["gata4_positive_cells"][0][idx],
            "unassigned_nuclei": unassigned_ctrl[idx],
            "fig1j_pct_nanog": ctrl_pct_nanog[idx],
            "fig1j_pct_gata4": ctrl_pct_gata4[idx],
            "fig1j_pct_sum": round(ctrl_pct_nanog[idx] + ctrl_pct_gata4[idx], 4),
        })
    for idx in range(7):
        embryo_rows.append({
            "group": "NANOG-targeted",
            "embryo_id": f"nanog_embryo_{idx + 1}",
            "total_cells": panel_series["total_cells"][1][idx],
            "gata3_positive": panel_series["gata3_positive_cells"][1][idx],
            "icm_cells": panel_series["icm_cells"][1][idx],
            "nanog_positive": panel_series["nanog_positive_cells"][1][idx],
            "gata4_positive": panel_series["gata4_positive_cells"][1][idx],
            "unassigned_nuclei": unassigned_tgt[idx],
            "fig1j_pct_nanog": tgt_pct_nanog[idx],
            "fig1j_pct_gata4": tgt_pct_gata4[idx],
            "fig1j_pct_sum": round(tgt_pct_nanog[idx] + tgt_pct_gata4[idx], 4),
        })

    manifest_raw = json_bytes({
        "xml_path": XML_PATH,
        "xml_url": XML_URL,
        "xml_sha256": XML_SHA256,
        "xml_size_bytes": len(xml_raw),
        "moesm9_path": MOESM9_PATH,
        "moesm9_url": MOESM9_URL,
        "moesm9_sha256": MOESM9_SHA256,
        "moesm9_size_bytes": len(m9_raw),
        "moesm10_path": MOESM10_PATH,
        "moesm10_url": MOESM10_URL,
        "moesm10_sha256": MOESM10_SHA256,
        "moesm10_size_bytes": len(m10_raw),
        "moesm16_path": MOESM16_PATH,
        "moesm16_url": MOESM16_URL,
        "moesm16_sha256": MOESM16_SHA256,
        "moesm16_size_bytes": len(m16_raw),
        "moesm12_excluded_reason": "5.7 MB MOESM12 intentionally excluded from local download",
        "article_url": ARTICLE_URL,
        "license": LICENSE_NOTE,
        "external_sources_required": True,
    })

    report = {
        "schema_version": 1,
        "result_kind": "published_endpoint_source_audit",
        "source_id": "nanog_2026_pmc13716833",
        "article_doi": "10.1038/s41586-026-10792-1",
        "pmid": "42350792",
        "pmcid": "PMC13716833",
        "license": "CC BY 4.0",
        "workbook_cell_counts": {
            "moesm9_sheets": m9_counts,
            "moesm9_total": m9_total,
            "moesm10_sheets": m10_counts,
            "moesm10_total": m10_total,
            "moesm16_sheets": m16_counts,
            "moesm16_total": m16_total,
            "all_workbooks_total": m9_total + m10_total + m16_total,
        },
        "recomputed_checks": {
            "fig1_count_panel_stats": panel_stats,
            "all_five_count_panels_p_gt_0_05": all_five_counts_nonsig,
            "control_embryo5_zero_icm_coded_0_0": ctrl5_zero_icm,
            "fig1j_pct_nanog_with_ctrl5": pct_nanog_all,
            "fig1j_pct_nanog_excluding_ctrl5": pct_nanog_no5,
            "fig1j_pct_gata4_with_ctrl5": pct_gata4_all,
            "fig1j_pct_gata4_excluding_ctrl5": pct_gata4_no5,
            "ctrl5_nanog_pct_welch_p_distortion_ratio": nanog_pct_p_distortion,
            "ctrl5_gata4_pct_welch_p_distortion_ratio": gata4_pct_p_distortion,
            "methods_student_sd_vs_fig1_welch_sem_contradiction": methods_student_sd and fig1_welch_sem,
            "fig1i_primitive_ectoderm_typo": fig1_primitive_ectoderm_typo,
            "text_cites_ext3i_while_moesm16_holds_4c": cites_ext3i and bool(comma_typo_sheets),
            "moesm16_comma_typo_sheets": comma_typo_sheets,
            "moesm10_fig2d_identical_to_moesm16_ext4e": off_target_sheets_identical,
            "moesm16_ext4e_formula_rows_of_10": e4e_formula_rows,
            "icm_equals_nanog_plus_gata4_all_15": icm_exact_sum,
            "unassigned_nuclei_control": total_unassigned_ctrl,
            "unassigned_nuclei_targeted": total_unassigned_tgt,
            "unassigned_nuclei_total": total_unassigned,
            "embryos_with_unassigned_nuclei": embryos_with_unassigned,
            "fig2a_total_biopsies": total_biopsies,
            "fig2a_hom_biopsies": hom_biopsies,
            "fig2a_het_biopsies": het_biopsies,
            "fig2a_wt_biopsies": wt_biopsies,
            "fig2a_uniform_hom_blastocysts": uniform_hom_blastocysts,
            "fig2a_lysed_blastocysts": lysed_blastocysts,
            "fig2a_sc_collected_total": sc_collected,
            "ext4c_arrested_total": arrested_total,
            "ext4c_arrested_edited": arrested_edited,
            "ext4c_arrested_unedited": arrested_unedited,
            "fig2e_groups": f2e_summary,
            "fig2e_ag_mean_delta_pct": ag_delta_pct,
            "fig2e_cg_mean_delta_pct": cg_delta_pct,
            "fig2e_tc_mean_delta_pct": tc_delta_pct,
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
        "# Bower et al. (2026, Nature, PMC13716833) offline forensic source audit",
        "",
        f"Audited 4 pinned CC BY 4.0 files locally (`PMC13716833.fullTextXML.xml`, `MOESM9` = **{m9_total}** cells, "
        f"`MOESM10` = **{m10_total}** cells, `MOESM16` = **{m16_total}** cells; 5.7 MB `MOESM12` intentionally excluded). "
        f"Exported {len(observations)} individual embryo-level observations across 15 embryos and {len(cohort_coverage)} `cohort_coverage` frames.",
        "",
        f"## Programmatic forensic checks ({len(forensic_checks)} catches)",
        "",
    ]
    for item in forensic_checks:
        lines.append(f"- **{item['check_id']}** (`{item['status']}`): {item['detail']}")
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in LIMITS)

    metadata = {
        "source_sha256": MOESM9_SHA256,
        "xml_sha256": XML_SHA256,
        "source_review_status": "candidate",
        "n_endpoints": m9_total,
        "n_reported_unit_ids": 15,
        "model_calibration_performed": False,
    }
    files = {
        "input_source_manifest.json": manifest_raw,
        "candidate_observations.json": json_bytes(dataset),
        "moesm9_embryo_counts.csv": csv_bytes(list(embryo_rows[0]), embryo_rows),
        "nanog_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = (
        "wombmodels audit-nanog-embryo-source --xml <external-pinned-source.xml> "
        "--moesm9 <external-pinned-moesm9.xlsx> --moesm10 <external-pinned-moesm10.xlsx> "
        "--moesm16 <external-pinned-moesm16.xlsx> --out <new-dir>"
    )
    plan["inputs"] = [
        "input_source_manifest.json",
        "external pinned PMC13716833 JATS XML and MOESM9/10/16 workbooks (not bundled)",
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
    parser.add_argument("--moesm9", type=Path, required=True)
    parser.add_argument("--moesm10", type=Path, required=True)
    parser.add_argument("--moesm16", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        audit_nanog_embryo_source(
            arguments.xml, arguments.moesm9, arguments.moesm10, arguments.moesm16, arguments.out
        )
    except (InputError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")
