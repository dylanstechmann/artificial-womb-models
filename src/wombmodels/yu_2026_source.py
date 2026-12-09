"""Offline forensic XML + MOESM5/6/7 (+ optional MOESM9) audit for Yu et al. (2026, PMC13752276).

Audits the locally pinned CC BY-NC-ND 4.0 NCBI EFetch JATS XML (0 XML table-wraps),
Supplementary Data 1-3 (MOESM5: 117 cells, MOESM6: 2,152 cells, MOESM7: 247 cells;
2,516 cells total), and optional bounded Source Data archive MOESM9_ESM.zip
(5,178,312 B; containing 'Source Data/Source Data 1 .xlsx' with 273,390 populated
cells across 29 sheets) for "Metabolically reprogrammed blastoids from totipotent-like
stem cells exhibit enhanced tissue-specific organ-like development and placental
formation" (Nature Communications 2026;17:11600; DOI 10.1038/s41467-026-78227-z;
PMID 43009485; PMC13752276; CC BY-NC-ND 4.0).

Raw third-party CC BY-NC-ND 4.0 XML, XLSX, and ZIP files remain strictly inside
gitignored ``artifacts/`` and are never redistributed in Git.
"""
from __future__ import annotations

import io
import math
import statistics
import zipfile
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .heyer_2025_source import two_tailed_t_pvalue
from .observations import validate_dataset
from .villanueva_source import fisher_exact_two_tailed_2x2

XML_PATH = str(
    PurePosixPath("artifacts", "blastoids-2026-metabolic-reprogramming-2026-12-08", "PMC13752276.efetch.xml")
)
XML_SHA256 = "c7bf5c0292794ba7b417bb815600413001a48e0723ea7f0a4b4f0abac9963f27"
XML_BYTES = 284_903

MOESM5_PATH = str(
    PurePosixPath("artifacts", "blastoids-2026-metabolic-reprogramming-2026-12-08", "41467_2026_78227_MOESM5_ESM.xlsx")
)
MOESM5_SHA256 = "b62f9fe6b685ca0d63aca593fdaad15652d10c0a5c6d69eb555b5793580ce851"
MOESM5_BYTES = 12_305

MOESM6_PATH = str(
    PurePosixPath("artifacts", "blastoids-2026-metabolic-reprogramming-2026-12-08", "41467_2026_78227_MOESM6_ESM.xlsx")
)
MOESM6_SHA256 = "e5d806c40d1c466df7340a4b9e8c1f8bd83fe01589a07089b3e65c0cd2995767"
MOESM6_BYTES = 48_653

MOESM7_PATH = str(
    PurePosixPath("artifacts", "blastoids-2026-metabolic-reprogramming-2026-12-08", "41467_2026_78227_MOESM7_ESM.xlsx")
)
MOESM7_SHA256 = "e4c819a3bfa90ef2b1b662a780adf7ad815b14c3425584a660f65ff50aeae9c4"
MOESM7_BYTES = 14_803

MOESM9_PATH = str(
    PurePosixPath("artifacts", "blastoids-2026-metabolic-reprogramming-2026-12-08", "41467_2026_78227_MOESM9_ESM.zip")
)
MOESM9_SHA256 = "6c8ae595e85072a0778292958cc0beb3790ff797772a059ff5cfec2d8d0e64ee"
MOESM9_BYTES = 5_178_312

MAX_SMALL_BYTES = 2_000_000
MAX_MOESM9_BYTES = 15_000_000
MAX_ZIP_ENTRIES = 256
MAX_XLSX_UNCOMPRESSED = 45_000_000
MAX_XLSX_MEMBER = 25_000_000

ARTICLE_URL = "https://doi.org/10.1038/s41467-026-78227-z"
XML_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC13752276&retmode=xml"
MOESM5_URL = "https://static-content.springer.com/esm/art%3A10.1038%2Fs41467-026-78227-z/MediaObjects/41467_2026_78227_MOESM5_ESM.xlsx"
MOESM6_URL = "https://static-content.springer.com/esm/art%3A10.1038%2Fs41467-026-78227-z/MediaObjects/41467_2026_78227_MOESM6_ESM.xlsx"
MOESM7_URL = "https://static-content.springer.com/esm/art%3A10.1038%2Fs41467-026-78227-z/MediaObjects/41467_2026_78227_MOESM7_ESM.xlsx"
MOESM9_URL = "https://static-content.springer.com/esm/art%3A10.1038%2Fs41467-026-78227-z/MediaObjects/41467_2026_78227_MOESM9_ESM.zip"

LICENSE_NOTE = "CC BY-NC-ND 4.0 Nat Commun article & supplements; verified locally only, never redistributed"

CITATION = (
    "Yu Y, Yin G, Ye X, Feng G, Li J, Liu C, Lu J, Jin K, Wang Z, Xu S, Wu X, Liu L. "
    "Metabolically reprogrammed blastoids from totipotent-like stem cells exhibit enhanced "
    "tissue-specific organ-like development and placental formation. "
    "Nature Communications. 2026;17:11600. "
    "DOI 10.1038/s41467-026-78227-z; PMID 43009485; PMC13752276."
)

_SHEET_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL_ATTR = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_MOESM9_SD1_MEMBER = "Source Data/Source Data 1 .xlsx"
_MOESM9_DETAIL_SHEETS = frozenset({
    "Fig 1d",
    "Fig 1e,f",
    "Fig 1k",
    "Fig 3c",
    "Fig 3e",
    "Fig 3f",
    "Fig 4g",
    "Fig 5f",
    "Fig 6b",
    "Fig 6e",
    "Fig 8b",
    "fig S2d",
})

LIMITS = [
    "Strictly mouse (Mus musculus, 129xC57BL/6 mESCs & ICR pseudopregnant surrogates) G1/G2 stem-cell embryo model; human umbilical cord blood is used solely as a culture-medium serum supplement (IRB-2023-KY-001), with zero human blastoids, zero live births, and universal Day-5 post-transfer in vivo resorption (Supplementary Fig. 7b) plus reversed mesometrial attachment and dispersed blood-cell infiltration.",
    "In vitro gonad-like (BNCSY) and beating heart-like (Day-2 Bmp4+Nodal+CHIR; contractions gradually slowed and ceased) tissues require separate, mutually exclusive directed-differentiation systems rather than integrated whole-embryo organogenesis.",
    "XML Methods prints identical catalog number 'Tocris, 6070' for both NaB and PlaB, contradicting MOESM7 (Supplementary Data 3 rows 62-63: NaB = Sigma-Aldrich Cat# B5887, PlaB = Tocris Cat# 6070); MOESM5 duplicates 4 genes (Ak4, Cyb5a, Dld, Got2) across OXPHOS (80) and Glycolysis (34) lists; MOESM6 GO tables retain 144/182 (79.1%) upregulated and 72/82 (87.8%) downregulated terms with FDR q > 0.05.",
    "When optional MOESM9 Source Data 1 is verified: 79/290 (27.2%) blastoids/blastocysts across Fig 1e,f (31/145, max 135.1%) and Fig 3f (48/145, max 137.1%) have Nanog+ + Cdx2+ > DAPI; Fig 1d mixes a single-cohort Snanv count (88/126 = 69.84%) into a Results sentence listing 3-replicate unweighted means from fig S2d (where Snanv is 72.40% unweighted / 72.73% pooled) while PC-blastoids drop to 52.05% (76/146); Fig 8b decidua efficiency is non-significant (Con 28/287 = 9.76% pooled vs Snanv 57/440 = 12.95% pooled; Student p = 0.2485, Welch p = 0.2591, Fisher p = 0.1966) with zero in vivo E7.0-E8.5 embryo denominators in Source Data 1.",
    "CC BY-NC-ND 4.0 license: no raw third-party XML, XLSX, ZIP, or derivative content is redistributed in Git; all source bytes remain strictly in gitignored artifacts/.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _read_pinned(path: Path, expected_bytes: int, expected_sha: str, label: str, limit: int) -> bytes:
    if not path.exists():
        raise InputError(f"Yu 2026 {label} does not exist: {path}")
    if path.is_symlink():
        raise InputError(f"Yu 2026 {label} must not be a symlink: {path}")
    if not path.is_file():
        raise InputError(f"Yu 2026 {label} is not a regular file: {path}")
    size = path.stat().st_size
    if size > limit:
        raise InputError(f"Yu 2026 {label} exceeds {limit} bytes: {size}")
    raw = path.read_bytes()
    digest = sha256(raw)
    if len(raw) != expected_bytes or digest != expected_sha:
        raise InputError(
            f"Yu 2026 {label} does not match pinned revision "
            f"(expected {expected_bytes} bytes / {expected_sha}, got {len(raw)} bytes / {digest})"
        )
    return raw


def _read_bounded_zip_member(zf: zipfile.ZipFile, name: str, *, limit: int, label: str) -> bytes:
    """Decompress a single ZIP member with a hard streaming byte ceiling."""
    try:
        with zf.open(name) as stream:
            data = stream.read(limit + 1)
    except (KeyError, zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError) as exc:
        raise InputError(f"Yu 2026 {label} member read failed ({name}): {exc}") from None
    if len(data) > limit:
        raise InputError(f"Yu 2026 {label} member exceeds decompressed size bound ({limit} bytes): {name}")
    return data


def _open_bounded_zip(raw: bytes, *, label: str, max_uncompressed: int, max_member: int) -> zipfile.ZipFile:
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise InputError(f"Yu 2026 {label} is not a valid ZIP archive: {exc}") from None
    infos = zf.infolist()
    names = [info.filename for info in infos]
    if len(infos) > MAX_ZIP_ENTRIES or len(set(names)) != len(names):
        zf.close()
        raise InputError(f"Yu 2026 {label} exceeds entry bounds or has duplicate members")
    if sum(info.file_size for info in infos) > max_uncompressed:
        zf.close()
        raise InputError(f"Yu 2026 {label} uncompressed size exceeds bound")
    for info in infos:
        if info.flag_bits & 1:
            zf.close()
            raise InputError(f"Yu 2026 {label} contains encrypted member: {info.filename}")
        if info.file_size > max_member:
            zf.close()
            raise InputError(f"Yu 2026 {label} member exceeds size bound: {info.filename}")
        if (
            info.filename.startswith("/")
            or "\\" in info.filename
            or ":" in info.filename
            or ".." in PurePosixPath(info.filename).parts
        ):
            zf.close()
            raise InputError(f"Yu 2026 {label} contains unsafe member path: {info.filename}")
    return zf


def _read_xlsx_sheets(
    raw: bytes,
    label: str,
    *,
    detail_sheets: frozenset[str] | None = None,
    count_substring: str | None = None,
) -> tuple[
    dict[str, list[tuple[int, dict[str, tuple[str, str | None]]]]],
    dict[str, int],
    list[str],
    dict[str, int],
]:
    """Parse bounded OOXML workbook; counts populated cells (and optional substring hits) across all sheets."""
    needle = count_substring.lower() if count_substring else None
    try:
        with _open_bounded_zip(
            raw,
            label=label,
            max_uncompressed=MAX_XLSX_UNCOMPRESSED,
            max_member=MAX_XLSX_MEMBER,
        ) as zf:
            names = set(zf.namelist())
            shared = (
                [
                    "".join(si.itertext())
                    for si in ET.fromstring(
                        _read_bounded_zip_member(
                            zf, "xl/sharedStrings.xml", limit=MAX_XLSX_MEMBER, label=label
                        )
                    ).findall("m:si", _SHEET_NS)
                ]
                if "xl/sharedStrings.xml" in names
                else []
            )
            rels_raw = _read_bounded_zip_member(
                zf, "xl/_rels/workbook.xml.rels", limit=MAX_XLSX_MEMBER, label=label
            )
            rels: dict[str, str] = {}
            for rel in ET.fromstring(rels_raw):
                rid = rel.get("Id")
                target_attr = rel.get("Target")
                if rid and target_attr:
                    rels[rid] = target_attr
            wb_root = ET.fromstring(
                _read_bounded_zip_member(zf, "xl/workbook.xml", limit=MAX_XLSX_MEMBER, label=label)
            )
            sheet_order: list[str] = []
            extracted: dict[str, list[tuple[int, dict[str, tuple[str, str | None]]]]] = {}
            counts: dict[str, int] = {}
            substring_counts: dict[str, int] = {}
            for sh in wb_root.findall(".//m:sheet", _SHEET_NS):
                name = sh.get("name", "")
                sheet_order.append(name)
                rid = sh.get(_REL_ATTR)
                if not rid or rid not in rels:
                    raise InputError(f"Yu 2026 {label} XLSX structure invalid: missing relationship for {name!r}")
                target = rels[rid].lstrip("/")
                if "\\" in target or ":" in target or ".." in PurePosixPath(target).parts:
                    raise InputError(f"Yu 2026 {label} XLSX structure invalid: unsafe target {target!r}")
                xml_path = target if target.startswith("xl/") else f"xl/{target}"
                sroot = ET.fromstring(
                    _read_bounded_zip_member(zf, xml_path, limit=MAX_XLSX_MEMBER, label=label)
                )
                want_rows = detail_sheets is None or name in detail_sheets
                rows: list[tuple[int, dict[str, tuple[str, str | None]]]] = []
                cell_count = 0
                sub_hits = 0
                for row in sroot.findall(".//m:sheetData/m:row", _SHEET_NS):
                    row_map: dict[str, tuple[str, str | None]] = {}
                    for cell in row.findall("m:c", _SHEET_NS):
                        v_node = cell.find("m:v", _SHEET_NS)
                        is_node = cell.find("m:is", _SHEET_NS)
                        f_node = cell.find("m:f", _SHEET_NS)
                        if v_node is None and is_node is None and f_node is None:
                            continue
                        cell_count += 1
                        if not want_rows and needle is None:
                            continue
                        ctype = cell.get("t")
                        if ctype == "s" and v_node is not None:
                            if v_node.text is None:
                                raise InputError(f"Yu 2026 {label} XLSX structure invalid: empty sharedString index")
                            ss_idx = int(v_node.text)
                            if ss_idx < 0 or ss_idx >= len(shared):
                                raise InputError(
                                    f"Yu 2026 {label} XLSX structure invalid: sharedString index {ss_idx} out of range"
                                )
                            val = shared[ss_idx]
                        elif ctype == "inlineStr" and is_node is not None:
                            val = "".join(is_node.itertext())
                        else:
                            val = "" if v_node is None or v_node.text is None else v_node.text
                        if needle is not None and needle in val.lower():
                            sub_hits += 1
                        if want_rows:
                            col = "".join(ch for ch in cell.get("r", "") if ch.isalpha())
                            row_map[col] = (val, f_node.text if f_node is not None else None)
                    if want_rows and row_map:
                        rows.append((int(row.get("r", "0")), row_map))
                counts[name] = cell_count
                if needle is not None and sub_hits:
                    substring_counts[name] = sub_hits
                if want_rows:
                    extracted[name] = rows
            return extracted, counts, sheet_order, substring_counts
    except InputError:
        raise
    except (KeyError, ValueError, TypeError, IndexError, ET.ParseError) as exc:
        raise InputError(f"Yu 2026 {label} XLSX structure invalid: {exc}") from None


def _two_sample_tests(xs: list[float], ys: list[float]) -> dict:
    if len(xs) < 2 or len(ys) < 2:
        raise InputError("Two-sample t-test requires at least 2 observations per arm")
    if not all(math.isfinite(x) for x in xs) or not all(math.isfinite(y) for y in ys):
        raise InputError("Two-sample t-test inputs must all be finite")
    mx, my = statistics.mean(xs), statistics.mean(ys)
    sx, sy = statistics.stdev(xs), statistics.stdev(ys)
    nx, ny = len(xs), len(ys)
    vx, vy = (sx * sx) / nx, (sy * sy) / ny
    if vx + vy <= 0.0:
        raise InputError("Two-sample t-test requires non-zero variance in at least one arm")
    tw = (mx - my) / math.sqrt(vx + vy)
    dfw = ((vx + vy) ** 2) / ((vx * vx) / (nx - 1) + (vy * vy) / (ny - 1))
    pw = two_tailed_t_pvalue(tw, dfw)
    sp2 = ((nx - 1) * sx * sx + (ny - 1) * sy * sy) / (nx + ny - 2)
    if sp2 <= 0.0:
        raise InputError("Two-sample Student t-test requires positive pooled variance")
    ts = (mx - my) / math.sqrt(sp2 * (1.0 / nx + 1.0 / ny))
    ps = two_tailed_t_pvalue(ts, float(nx + ny - 2))
    return {
        "n_x": nx,
        "mean_x": round(mx, 4),
        "sd_x": round(sx, 4),
        "n_y": ny,
        "mean_y": round(my, 4),
        "sd_y": round(sy, 4),
        "student_t": round(ts, 4),
        "student_df": nx + ny - 2,
        "student_p_two_tailed": round(ps, 6),
        "welch_t": round(tw, 4),
        "welch_df": round(dfw, 4),
        "welch_p_two_tailed": round(pw, 6),
    }


def _try_finite_float(text: str) -> float | None:
    try:
        val = float(text)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _extract_lineage_blocks(rows: list[tuple[int, dict[str, tuple[str, str | None]]]]) -> list[dict]:
    blocks: list[dict] = []
    cur_label: str | None = None
    cur_items: list[tuple[float, float, float]] = []
    for _r, m in rows:
        a = m.get("A", ("", None))[0].strip()
        a_num = _try_finite_float(a) if a else None
        if a and a_num is None:
            if cur_items and cur_label is not None:
                blocks.append({"label": cur_label, "rows": cur_items})
                cur_items = []
            if (
                "Quantification" not in a
                and "Nanog+" not in a
                and "Comparision" not in a
                and "Blastocysts vs" not in a
            ):
                cur_label = a
        elif a_num is not None and "B" in m and "C" in m:
            b_num = _try_finite_float(m["B"][0].strip())
            c_num = _try_finite_float(m["C"][0].strip())
            if b_num is None or c_num is None:
                continue
            if c_num <= 0.0:
                raise InputError(f"Lineage block {cur_label!r} contains non-positive DAPI count: {c_num}")
            cur_items.append((a_num, b_num, c_num))
    if cur_items and cur_label is not None:
        blocks.append({"label": cur_label, "rows": cur_items})
    summaries: list[dict] = []
    for blk in blocks:
        items = blk["rows"]
        exceed = [x for x in items if x[0] + x[1] > x[2]]
        max_sum_ratio = max((x[0] + x[1]) / x[2] for x in items)
        summaries.append({
            "label": blk["label"],
            "n": len(items),
            "nanog_plus_cdx2_gt_dapi": len(exceed),
            "max_sum_over_dapi": round(max_sum_ratio, 4),
        })
    return summaries


def _audit_moesm9(moesm9_path: Path) -> dict:
    raw = _read_pinned(moesm9_path, MOESM9_BYTES, MOESM9_SHA256, "MOESM9 Source Data ZIP", MAX_MOESM9_BYTES)
    with _open_bounded_zip(
        raw,
        label="MOESM9 Source Data ZIP",
        max_uncompressed=15_000_000,
        max_member=10_000_000,
    ) as zf:
        members = zf.namelist()
        if _MOESM9_SD1_MEMBER not in members:
            raise InputError(f"MOESM9 archive missing expected workbook {_MOESM9_SD1_MEMBER!r}")
        sd1_raw = _read_bounded_zip_member(
            zf, _MOESM9_SD1_MEMBER, limit=10_000_000, label="MOESM9 Source Data ZIP"
        )

    sheets, counts, sheet_order, comp_by_sheet = _read_xlsx_sheets(
        sd1_raw,
        "MOESM9 Source Data 1",
        detail_sheets=_MOESM9_DETAIL_SHEETS,
        count_substring="comparision",
    )
    total_sd1_cells = sum(counts.values())
    if len(sheet_order) != 29 or total_sd1_cells != 273_390:
        raise InputError(
            f"Unexpected MOESM9 Source Data 1 layout: {len(sheet_order)} sheets, {total_sd1_cells} cells"
        )

    # 1. Fig 1e,f and Fig 3f Nanog+ + Cdx2+ > DAPI check
    f1ef_blocks = _extract_lineage_blocks(sheets["Fig 1e,f"])
    f3f_blocks = _extract_lineage_blocks(sheets["Fig 3f"])
    f1ef_total = sum(b["n"] for b in f1ef_blocks)
    f1ef_exceed = sum(b["nanog_plus_cdx2_gt_dapi"] for b in f1ef_blocks)
    f3f_total = sum(b["n"] for b in f3f_blocks)
    f3f_exceed = sum(b["nanog_plus_cdx2_gt_dapi"] for b in f3f_blocks)
    combined_total = f1ef_total + f3f_total
    combined_exceed = f1ef_exceed + f3f_exceed

    # 2. Fig 1d vs fig S2d vs Fig 3e
    f1d_map = {r: m for r, m in sheets["Fig 1d"]}
    f1d_con_n = int(f1d_map[4]["B"][0])
    f1d_con_tot = int(f1d_map[9]["B"][0])
    f1d_sn_n = int(f1d_map[4]["G"][0])
    f1d_sn_tot = int(f1d_map[9]["G"][0])

    s2d_groups: dict[str, list[tuple[int, int, float]]] = {}
    for _r, m in sheets["fig S2d"][2:]:
        g = m["A"][0].strip()
        s2d_groups.setdefault(g, []).append((int(m["B"][0]), int(m["C"][0]), float(m["D"][0])))
    s2d_con = s2d_groups["Con"]
    s2d_sn = s2d_groups["Sn\u03b1nv"]
    s2d_con_rep1_matches_f1d = (s2d_con[0][0], s2d_con[0][1]) == (f1d_con_n, f1d_con_tot)
    s2d_sn_unweighted_pct = round(statistics.mean(x[2] * 100.0 for x in s2d_sn), 2)
    s2d_sn_pooled_pct = round(sum(x[0] for x in s2d_sn) / sum(x[1] for x in s2d_sn) * 100.0, 2)
    s2d_s_unweighted_pct = round(statistics.mean(x[2] * 100.0 for x in s2d_groups["sodium oxamate (S)"]), 2)
    s2d_sna_unweighted_pct = round(statistics.mean(x[2] * 100.0 for x in s2d_groups["Sn\u03b1"]), 2)

    f3e_map = {r: m for r, m in sheets["Fig 3e"]}
    f3e_con_n, f3e_con_tot = int(f3e_map[4]["B"][0]), int(f3e_map[9]["B"][0])
    f3e_sn_n, f3e_sn_tot = int(f3e_map[4]["G"][0]), int(f3e_map[9]["G"][0])

    # 3. Fig 3c diameters
    c3c = [float(m["A"][0]) for _r, m in sheets["Fig 3c"][2:] if "A" in m and m["A"][0].replace(".", "").isdigit()]
    s3c = [float(m["B"][0]) for _r, m in sheets["Fig 3c"][2:] if "B" in m and m["B"][0].replace(".", "").isdigit()]
    fig3c_stats = _two_sample_tests(c3c, s3c)

    # 4. Fig 8b decidua efficiency (in vivo embryo transfer)
    f8b_map = {r: m for r, m in sheets["Fig 8b"]}
    f8b_con: list[tuple[int, int]] = []
    f8b_sn: list[tuple[int, int]] = []
    for r, m in sheets["Fig 8b"]:
        if 5 <= r <= 10:
            f8b_con.append((int(m["B"][0]), int(m["C"][0])))
        elif 11 <= r <= 16:
            f8b_sn.append((int(m["B"][0]), int(m["C"][0])))
    con_et_tot = sum(n for n, _ in f8b_con)
    con_dec_tot = sum(d for _, d in f8b_con)
    sn_et_tot = sum(n for n, _ in f8b_sn)
    sn_dec_tot = sum(d for _, d in f8b_sn)
    f8b_stats = _two_sample_tests(
        [d / n * 100.0 for n, d in f8b_con],
        [d / n * 100.0 for n, d in f8b_sn],
    )
    f8b_fisher_p = round(
        fisher_exact_two_tailed_2x2(con_dec_tot, con_et_tot - con_dec_tot, sn_dec_tot, sn_et_tot - sn_dec_tot),
        6,
    )
    f8b_printed_p = round(float(f8b_map[19]["B"][0]), 4)
    f8b_missing_row15_16_formulas = (
        f8b_map[15]["E"][1] is None and f8b_map[16]["D"][1] is None and f8b_map[16]["E"][1] is None
    )

    # 5. Fig 5f (maps to paper Fig 5e!), Fig 6b, Fig 6e, typos
    f5f_con = [float(m["A"][0]) for r, m in sheets["Fig 5f"] if 4 <= r <= 19]
    f5f_sn = [float(m["C"][0]) for r, m in sheets["Fig 5f"] if 4 <= r <= 19]
    f5f_stats = _two_sample_tests(f5f_con, f5f_sn)

    f6b_map = {r: m for r, m in sheets["Fig 6b"]}
    f6b_sn_stella = int(f6b_map[5]["B"][0])
    f6b_sn_gata4 = int(f6b_map[5]["C"][0])
    f6b_sn_total = int(f6b_map[5]["D"][0])
    f6b_hardcoded_row5_pcts = (f6b_map[5]["F"][1] is None and f6b_map[5]["H"][1] is None)

    f6e_map = {r: m for r, m in sheets["Fig 6e"]}
    f6e_sn_cy, f6e_sn_nu = int(f6e_map[3]["B"][0]), int(f6e_map[3]["C"][0])
    f6e_bl_cy, f6e_bl_nu = int(f6e_map[4]["B"][0]), int(f6e_map[4]["C"][0])
    f6e_fisher_p = round(fisher_exact_two_tailed_2x2(f6e_sn_cy, f6e_sn_nu, f6e_bl_cy, f6e_bl_nu), 6)
    f6e_precent_typo = (f6e_map[2]["F"][0] == "Precent (%)" and f6e_map[2]["H"][0] == "Precent (%)")

    f4g_lastoids_typo = sheets["Fig 4g"][1][1]["C"][0] == "ESC_Sn\u03b1nv_lastoids"
    all_sheets_comparision_hits = sum(comp_by_sheet.values())
    audited_sheets_comparision_hits = sum(
        cnt for sname, cnt in comp_by_sheet.items() if sname in _MOESM9_DETAIL_SHEETS
    )

    return {
        "status": "verified",
        "sha256": MOESM9_SHA256,
        "size_bytes": len(raw),
        "zip_member_count": len(members),
        "source_data_1_member": _MOESM9_SD1_MEMBER,
        "source_data_1_bytes": len(sd1_raw),
        "sheet_count": len(sheet_order),
        "total_populated_cells": total_sd1_cells,
        "fig1ef_blocks": f1ef_blocks,
        "fig3f_blocks": f3f_blocks,
        "combined_lineage_structures": combined_total,
        "combined_nanog_plus_cdx2_gt_dapi": combined_exceed,
        "combined_gt_dapi_pct": round(combined_exceed / combined_total * 100.0, 2),
        "fig1d_con": {"correct": f1d_con_n, "total": f1d_con_tot, "pct": round(f1d_con_n / f1d_con_tot * 100.0, 2)},
        "fig1d_snanv": {"correct": f1d_sn_n, "total": f1d_sn_tot, "pct": round(f1d_sn_n / f1d_sn_tot * 100.0, 2)},
        "figs2d_con_rep1_matches_fig1d": s2d_con_rep1_matches_f1d,
        "figs2d_snanv_unweighted_pct": s2d_sn_unweighted_pct,
        "figs2d_snanv_pooled_pct": s2d_sn_pooled_pct,
        "figs2d_s_unweighted_pct": s2d_s_unweighted_pct,
        "figs2d_sna_unweighted_pct": s2d_sna_unweighted_pct,
        "fig3e_con": {"correct": f3e_con_n, "total": f3e_con_tot, "pct": round(f3e_con_n / f3e_con_tot * 100.0, 2)},
        "fig3e_snanv": {"correct": f3e_sn_n, "total": f3e_sn_tot, "pct": round(f3e_sn_n / f3e_sn_tot * 100.0, 2)},
        "fig3c_diameter_stats": fig3c_stats,
        "fig8b_decidua_transfer": {
            "con_replicates": len(f8b_con),
            "con_transferred_total": con_et_tot,
            "con_decidua_total": con_dec_tot,
            "con_pooled_pct": round(con_dec_tot / con_et_tot * 100.0, 2),
            "snanv_replicates": len(f8b_sn),
            "snanv_transferred_total": sn_et_tot,
            "snanv_decidua_total": sn_dec_tot,
            "snanv_pooled_pct": round(sn_dec_tot / sn_et_tot * 100.0, 2),
            "transfer_size_min": min(n for n, _ in f8b_con + f8b_sn),
            "transfer_size_max": max(n for n, _ in f8b_con + f8b_sn),
            "printed_p_value": f8b_printed_p,
            "row15_16_formulas_missing": f8b_missing_row15_16_formulas,
            "replicate_t_tests": f8b_stats,
            "pooled_fisher_p_two_tailed": f8b_fisher_p,
        },
        "fig5f_tfap2c_stats": f5f_stats,
        "fig6b_snanv_pc_cells": {
            "stella_plus": f6b_sn_stella,
            "gata4_plus": f6b_sn_gata4,
            "total": f6b_sn_total,
            "row5_hardcoded_pct_formulas_missing": f6b_hardcoded_row5_pcts,
        },
        "fig6e_stella_localization": {
            "snanv_cytoplasmic": f6e_sn_cy,
            "snanv_nuclear": f6e_sn_nu,
            "blastocyst_cytoplasmic": f6e_bl_cy,
            "blastocyst_nuclear": f6e_bl_nu,
            "fisher_p_two_tailed": f6e_fisher_p,
            "precent_header_typo": f6e_precent_typo,
        },
        "fig4g_lastoids_typo": f4g_lastoids_typo,
        "all_sheets_comparision_typo_count": all_sheets_comparision_hits,
        "comparision_sheets_count": len(comp_by_sheet),
        "audited_sheets_comparision_typo_count": audited_sheets_comparision_hits,
    }


def audit_yu_2026_source(
    xml_path: Path,
    moesm5_path: Path,
    moesm6_path: Path,
    moesm7_path: Path,
    out_dir: Path,
    *,
    moesm9_path: Path | None = None,
) -> dict:
    """Audit pinned PMC13752276 XML + MOESM5/6/7 (+ optional MOESM9) offline."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    xml_raw = _read_pinned(Path(xml_path), XML_BYTES, XML_SHA256, "JATS XML", MAX_SMALL_BYTES)
    m5_raw = _read_pinned(Path(moesm5_path), MOESM5_BYTES, MOESM5_SHA256, "MOESM5 workbook", MAX_SMALL_BYTES)
    m6_raw = _read_pinned(Path(moesm6_path), MOESM6_BYTES, MOESM6_SHA256, "MOESM6 workbook", MAX_SMALL_BYTES)
    m7_raw = _read_pinned(Path(moesm7_path), MOESM7_BYTES, MOESM7_SHA256, "MOESM7 workbook", MAX_SMALL_BYTES)

    try:
        xml_root = ET.fromstring(xml_raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC13752276 XML: {exc}") from None

    if len(xml_root.findall(".//table-wrap")) != 0:
        raise InputError("Expected 0 XML table-wraps in PMC13752276")

    m5_sheets, m5_counts, _, _ = _read_xlsx_sheets(m5_raw, "MOESM5")
    m6_sheets, m6_counts, _, _ = _read_xlsx_sheets(m6_raw, "MOESM6")
    m7_sheets, m7_counts, m7_order, _ = _read_xlsx_sheets(m7_raw, "MOESM7")

    m5_total = sum(m5_counts.values())
    m6_total = sum(m6_counts.values())
    m7_total = sum(m7_counts.values())
    if (m5_total, m6_total, m7_total) != (117, 2_152, 247):
        raise InputError(f"Unexpected MOESM5/6/7 cell counts: {(m5_total, m6_total, m7_total)}")

    # Audit MOESM5 (OXPHOS vs Glycolysis gene overlap)
    s5 = m5_sheets["Sheet1"]
    oxphos_genes = [m["A"][0].strip() for r, m in s5 if 3 <= r <= 82]
    glyc_genes = [m["A"][0].strip() for r, m in s5 if r >= 84]
    m5_overlap = sorted(set(oxphos_genes) & set(glyc_genes))

    # Audit MOESM6 (DEGs p_val_adj < 0.05 verification & GO FDR q > 0.05 counts)
    up_rows = m6_sheets["Upregulated"][2:]
    dn_rows = m6_sheets["Downregulated"][2:]
    go_up_rows = m6_sheets["GO of upregulated genes"][2:]
    go_dn_rows = m6_sheets["GO of downregulated genes"][2:]
    up_all_padj_lt_0p05 = all(float(m["D"][0]) < 0.05 for _r, m in up_rows)
    dn_all_padj_lt_0p05 = all(float(m["D"][0]) < 0.05 for _r, m in dn_rows)
    q_cut = math.log10(0.05)
    go_up_nonsig = sum(1 for _r, m in go_up_rows if float(m["D"][0]) > q_cut)
    go_dn_nonsig = sum(1 for _r, m in go_dn_rows if float(m["D"][0]) > q_cut)

    # Audit MOESM7 (NaB vs PlaB catalog numbers)
    m7_sheet_name = m7_order[0]
    m7_rows = {r: m for r, m in m7_sheets[m7_sheet_name]}
    nab_catalog_m7 = f"{m7_rows[62]['B'][0]} {m7_rows[62]['C'][0]}"
    plab_catalog_m7 = f"{m7_rows[63]['B'][0]} {m7_rows[63]['C'][0]}"

    # Direct XML text checks
    xml_text = _text(xml_root)
    xml_nab_tocris_6070 = "0.2 mM NaB (Tocris, 6070)" in xml_text
    xml_plab_tocris_6070 = "2.5 nM PlaB (Tocris, 6070)" in xml_text
    xml_sulcg1_typo = "Sulcg1" in xml_text
    xml_day5_resorption = "exhibited varying degrees of resorption" in xml_text
    xml_beating_ceased = "before gradually slowing and ceasing" in xml_text
    xml_cord_blood_serum_only = "IRB-2023-KY-001" in xml_text and "Six- to eight-week-old ICR mice" in xml_text
    xml_summary_metrics_confirmed = all(
        tok in xml_text
        for tok in ("69.84%", "6.3%", "52.1%", "33.8%", "14.7%", "9.43%", "18.57%", "36.04%")
    )
    xml_jin_lowercase = any(
        "".join(gn.itertext()).strip() == "kairang"
        for gn in xml_root.findall('.//article-meta//contrib[@contrib-type="author"]//given-names')
    )

    moesm9_result = _audit_moesm9(Path(moesm9_path)) if moesm9_path is not None else {"status": "not_supplied"}
    has_moesm9 = moesm9_result["status"] == "verified"

    forensic_checks = [
        {
            "check_id": "mouse_only_g1_g2_scope_day5_resorption_and_separate_protocols",
            "status": "mouse_model_with_day5_resorption_confirmed",
            "detail": (
                f"Strictly Mus musculus mESCs and ICR surrogates (human cord blood is culture-medium serum only, "
                f"confirmed={xml_cord_blood_serum_only}); in vivo transfers show Day-5 resorption "
                f"(confirmed={xml_day5_resorption}) and reversed mesometrial attachment, while in vitro beating "
                f"heart-like structures ceased (confirmed={xml_beating_ceased}) and required separate protocols from BNCSY."
            ),
        },
        {
            "check_id": "methods_vs_moesm7_nab_tocris_6070_catalog_contradiction",
            "status": "catalog_number_contradiction_verified",
            "detail": (
                f"XML Methods prints '0.2 mM NaB (Tocris, 6070)' (present={xml_nab_tocris_6070}) alongside "
                f"'2.5 nM PlaB (Tocris, 6070)' (present={xml_plab_tocris_6070}), contradicting MOESM7 rows 62-63 "
                f"(NaB = '{nab_catalog_m7}'; PlaB = '{plab_catalog_m7}'); MOESM7 sheet name has trailing space {m7_sheet_name!r}."
            ),
        },
        {
            "check_id": "moesm5_duplicate_pathway_genes_and_sulcg1_typo",
            "status": "duplicate_genes_and_typo_verified",
            "detail": (
                f"MOESM5 lists {len(oxphos_genes)} OXPHOS and {len(glyc_genes)} Glycolysis gene rows ({len(oxphos_genes)+len(glyc_genes)} "
                f"entries) with {len(m5_overlap)} genes duplicated in both lists ({', '.join(m5_overlap)}); "
                f"XML prints 'Sulcg1' typo (present={xml_sulcg1_typo}) and lowercase author given-name 'kairang' (present={xml_jin_lowercase})."
            ),
        },
        {
            "check_id": "moesm6_go_fdr_nonsignificance_rate",
            "status": "high_nonsignificant_go_fdr_rate",
            "detail": (
                f"MOESM6 contains {len(up_rows)} upregulated (all p_val_adj<0.05={up_all_padj_lt_0p05}) and "
                f"{len(dn_rows)} downregulated (all p_val_adj<0.05={dn_all_padj_lt_0p05}) DEGs, "
                f"but {go_up_nonsig}/{len(go_up_rows)} ({go_up_nonsig/len(go_up_rows)*100:.1f}%) upregulated GO terms and "
                f"{go_dn_nonsig}/{len(go_dn_rows)} ({go_dn_nonsig/len(go_dn_rows)*100:.1f}%) downregulated GO terms fail FDR q < 0.05."
            ),
        },
    ]

    if has_moesm9:
        f8 = moesm9_result["fig8b_decidua_transfer"]
        f6b = moesm9_result["fig6b_snanv_pc_cells"]
        f6e = moesm9_result["fig6e_stella_localization"]
        f1ef_max_ratio = max(b["max_sum_over_dapi"] for b in moesm9_result["fig1ef_blocks"])
        f3f_max_ratio = max(b["max_sum_over_dapi"] for b in moesm9_result["fig3f_blocks"])
        f1ef_counts = "/".join(str(b["n"]) for b in moesm9_result["fig1ef_blocks"])
        f3f_counts = "/".join(str(b["n"]) for b in moesm9_result["fig3f_blocks"])
        forensic_checks.extend([
            {
                "check_id": "moesm9_fig1ef_fig3f_lineage_sum_exceeds_dapi",
                "status": "lineage_sum_exceeds_100pct_in_79_of_290_structures",
                "detail": (
                    f"Across Fig 1e,f and Fig 3f, Nanog+ + Cdx2+ > DAPI in {moesm9_result['combined_nanog_plus_cdx2_gt_dapi']}/"
                    f"{moesm9_result['combined_lineage_structures']} ({moesm9_result['combined_gt_dapi_pct']:.1f}%) structures "
                    f"(max sum/DAPI {f1ef_max_ratio:.4f} in Fig 1e,f [{f1ef_counts}] and {f3f_max_ratio:.4f} in Fig 3f [{f3f_counts}]) "
                    f"with zero replicate-ID column despite legends citing n = 4 biological replicates."
                ),
            },
            {
                "check_id": "moesm9_fig1d_vs_figs2d_mixing_and_pc_efficiency_drop",
                "status": "single_cohort_mixed_with_3rep_means",
                "detail": (
                    f"Fig 1d Con ({moesm9_result['fig1d_con']['correct']}/{moesm9_result['fig1d_con']['total']} = "
                    f"{moesm9_result['fig1d_con']['pct']:.2f}%) matches fig S2d Con rep 1 verbatim "
                    f"(match={moesm9_result['figs2d_con_rep1_matches_fig1d']}), while Results mixes fig S2d 3-rep unweighted means "
                    f"(S={moesm9_result['figs2d_s_unweighted_pct']:.2f}% vs 18.57%, Sn-alpha={moesm9_result['figs2d_sna_unweighted_pct']:.2f}% vs 36.04%) "
                    f"with Fig 1d Snanv {moesm9_result['fig1d_snanv']['correct']}/{moesm9_result['fig1d_snanv']['total']} = "
                    f"{moesm9_result['fig1d_snanv']['pct']:.2f}% instead of fig S2d Snanv "
                    f"({moesm9_result['figs2d_snanv_unweighted_pct']:.2f}% unweighted / {moesm9_result['figs2d_snanv_pooled_pct']:.2f}% pooled); "
                    f"PC-blastoids (Fig 3e) drop to {moesm9_result['fig3e_snanv']['correct']}/{moesm9_result['fig3e_snanv']['total']} = "
                    f"{moesm9_result['fig3e_snanv']['pct']:.2f}%."
                ),
            },
            {
                "check_id": "moesm9_fig8b_in_vivo_transfer_nonsignificance_and_attrition",
                "status": "nonsignificant_decidua_rate_and_missing_embryo_denominators",
                "detail": (
                    f"Fig 8b decidua efficiency: Con {f8['con_decidua_total']}/{f8['con_transferred_total']} "
                    f"({f8['con_pooled_pct']:.2f}% pooled, {f8['replicate_t_tests']['mean_x']:.2f}% unweighted) vs "
                    f"Snanv {f8['snanv_decidua_total']}/{f8['snanv_transferred_total']} ({f8['snanv_pooled_pct']:.2f}% pooled, "
                    f"{f8['replicate_t_tests']['mean_y']:.2f}% unweighted); non-significant (recomputed Student p={f8['replicate_t_tests']['student_p_two_tailed']:.4f} "
                    f"vs B19 printed p={f8['printed_p_value']:.4f}, Welch p={f8['replicate_t_tests']['welch_p_two_tailed']:.4f}, "
                    f"pooled Fisher p={f8['pooled_fisher_p_two_tailed']:.4f}; rows 15-16 missing formulas={f8['row15_16_formulas_missing']}), "
                    f"transfer size spans {f8['transfer_size_min']}-{f8['transfer_size_max']} (4.4x), and Source Data 1 lists 0 E7.0-E8.5 embryo denominators."
                ),
            },
            {
                "check_id": "moesm9_small_n_gonad_panel_shift_and_typos",
                "status": "panel_shift_small_n_and_typos_verified",
                "detail": (
                    f"Sheet 'Fig 5f' (Tfap2c+, n=16/arm, Student p={moesm9_result['fig5f_tfap2c_stats']['student_p_two_tailed']:.4f}) "
                    f"maps to paper Fig 5e; Fig 6b Snanv PC-blastoids has only {f6b['total']} total cells ({f6b['stella_plus']} Stella+, "
                    f"{f6b['gata4_plus']} Gata4+; row-5 pct formulas missing={f6b['row5_hardcoded_pct_formulas_missing']}); "
                    f"Fig 6e Stella+ localization Fisher p={f6e['fisher_p_two_tailed']:.4f} with 'Precent (%)' header={f6e['precent_header_typo']}; "
                    f"Fig 4g 'ESC_Snanv_lastoids'={moesm9_result['fig4g_lastoids_typo']}; "
                    f"{moesm9_result['all_sheets_comparision_typo_count']} 'Comparision' typos across {moesm9_result['comparision_sheets_count']}/"
                    f"{moesm9_result['sheet_count']} sheets ({moesm9_result['audited_sheets_comparision_typo_count']} in the 12 detail-audited sheets)."
                ),
            },
        ])

    xml_art_id = "yu2026-pmc13752276-efetch-xml"
    m5_art_id = "yu2026-moesm5-supp-data-1"
    m6_art_id = "yu2026-moesm6-supp-data-2"
    m7_art_id = "yu2026-moesm7-supp-data-3"
    m9_art_id = "yu2026-moesm9-source-data-zip"
    xml_src = {"uri": XML_URL, "license": LICENSE_NOTE, "sha256": XML_SHA256, "retrieved_on": "2026-12-08"}

    # Strictly scope MOESM9-derived details to runs where MOESM9 was actually verified
    if has_moesm9:
        f8 = moesm9_result["fig8b_decidua_transfer"]
        esc_sn_note = (
            f"Aggregate proportion reported in Results & Fig. 1d "
            f"({moesm9_result['fig1d_snanv']['correct']}/{moesm9_result['fig1d_snanv']['total']} = "
            f"{moesm9_result['fig1d_snanv']['pct']:.2f}%; fig S2d 3-rep unweighted mean = "
            f"{moesm9_result['figs2d_snanv_unweighted_pct']:.2f}%)."
        )
        esc_sn_lim = "Mouse ESC-blastoid model only; Results mixes Fig. 1d single-cohort 69.84% with fig S2d 3-replicate unweighted means."
        esc_con_note = (
            f"Aggregate proportion reported in Results & Fig. 1d "
            f"({moesm9_result['fig1d_con']['correct']}/{moesm9_result['fig1d_con']['total']} = "
            f"{moesm9_result['fig1d_con']['pct']:.2f}%, verbatim fig S2d rep 1)."
        )
        esc_con_lim = (
            f"Mouse ESC-blastoid comparator; single-cohort count "
            f"{moesm9_result['fig1d_con']['correct']}/{moesm9_result['fig1d_con']['total']} reused as fig S2d rep 1."
        )
        pc_sn_note = (
            f"Aggregate proportion reported in Results & Fig. 3e "
            f"({moesm9_result['fig3e_snanv']['correct']}/{moesm9_result['fig3e_snanv']['total']} = "
            f"{moesm9_result['fig3e_snanv']['pct']:.2f}%, -17.8 pp vs ESC-blastoids)."
        )
        pc_sn_lim = (
            f"Mouse PC-blastoid model; 52.1% proper patterning "
            f"({moesm9_result['fig3e_snanv']['correct']}/{moesm9_result['fig3e_snanv']['total']}), lower than 69.84% in ESC-blastoids."
        )
        pc_con_note = (
            f"Aggregate proportion reported in Results & Fig. 3e "
            f"({moesm9_result['fig3e_con']['correct']}/{moesm9_result['fig3e_con']['total']} = "
            f"{moesm9_result['fig3e_con']['pct']:.2f}%)."
        )
        et_sn_note = (
            f"Unweighted mean of n = {f8['snanv_replicates']} embryo-transfer experiments "
            f"({f8['replicate_t_tests']['mean_y']:.2f}% unweighted vs {f8['snanv_decidua_total']}/{f8['snanv_transferred_total']} = "
            f"{f8['snanv_pooled_pct']:.2f}% pooled; recomputed Student p = {f8['replicate_t_tests']['student_p_two_tailed']:.4f}, "
            f"Fig 8b B19 printed p = {f8['printed_p_value']:.4f} ns)."
        )
        et_sn_lim = (
            f"Non-significant vs control (recomputed Student p = {f8['replicate_t_tests']['student_p_two_tailed']:.4f}, "
            f"printed B19 p = {f8['printed_p_value']:.4f} ns); Day-5 post-transfer embryos undergo resorption; "
            f"Source Data 1 omits E7.0/E8.5 embryo denominators."
        )
        et_con_note = (
            f"Unweighted mean of n = {f8['con_replicates']} embryo-transfer experiments "
            f"({f8['replicate_t_tests']['mean_x']:.2f}% unweighted vs {f8['con_decidua_total']}/{f8['con_transferred_total']} = "
            f"{f8['con_pooled_pct']:.2f}% pooled)."
        )
    else:
        esc_sn_note = "Aggregate percentage reported in XML Results & Fig. 1d (69.84%; pass --moesm9 to verify per-structure denominators)."
        esc_sn_lim = "Mouse ESC-blastoid model only; JATS XML omits individual blastoid counts (pass --moesm9 to verify Source Data 1)."
        esc_con_note = "Aggregate percentage reported in XML Results & Fig. 1d (6.3%; pass --moesm9 to verify denominators)."
        esc_con_lim = "Mouse ESC-blastoid comparator; JATS XML omits per-replicate counts (pass --moesm9 to verify Source Data 1)."
        pc_sn_note = "Aggregate percentage reported in XML Results & Fig. 3e (52.1%; pass --moesm9 to verify denominators)."
        pc_sn_lim = "Mouse PC-blastoid model; 52.1% proper patterning in XML Results, lower than 69.84% in ESC-blastoids."
        pc_con_note = "Aggregate percentage reported in XML Results & Fig. 3e (33.8%; pass --moesm9 to verify denominators)."
        et_sn_note = "Unweighted mean across n = 6 embryo-transfer replicates reported in XML Results & Fig. 8b (14.7%, non-significant vs Con; pass --moesm9 to verify per-transfer counts)."
        et_sn_lim = "Non-significant vs control in XML Results & Fig. 8b; Day-5 post-transfer embryos undergo resorption; per-transfer denominators require --moesm9."
        et_con_note = "Unweighted mean across n = 6 embryo-transfer replicates reported in XML Results & Fig. 8b (9.43%; pass --moesm9 to verify per-transfer counts)."

    # Build schema-valid candidate observations (concise numeric metrics from XML; no NC-ND text redistribution)
    observations = [
        {
            "schema_version": 1,
            "record_id": "yu2026.esc_blastoid.snanv_lineage_efficiency",
            "evidence_status": "author_reported_summary",
            "species": "mouse",
            "stage_track": "preimplantation",
            "developmental_interval": {
                "label": "Mouse mESC blastoid day 5-6 (Cdx2+/Nanog+ lineage allocation)",
                "time_unit": "days",
                "start": 0.0,
                "end": 6.0,
                "stage_source_artifact_id": xml_art_id,
            },
            "model_system": {
                "kind": "embryo_model",
                "label": "Mus musculus (129xC57BL/6) Snanv-treated ESC-blastoids",
                "laboratory_id": "Nankai University",
            },
            "assay": {
                "name": "Cdx2 and Nanog immunofluorescence blastoid classification",
                "endpoint": "proper_cdx2_nanog_lineage_allocation_pct",
                "unit": "%",
                "measurement_role": "morphology",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "yu2026:esc_blastoids_snanv_fig1d",
                "parent_id": None,
                "hierarchy_note": esc_sn_note,
            },
            "observation": {
                "value": 69.84,
                "measurement_time": 5.5,
                "measurement_time_unit": "days_in_culture",
                "comparator_id": "yu2026.esc_blastoid.con_lineage_efficiency",
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": xml_art_id, **xml_src},
            "source_locator": "Results > Metabolic reprogramming efficiently promotes blastoid formation & Fig. 1d",
            "limitations": [esc_sn_lim],
        },
        {
            "schema_version": 1,
            "record_id": "yu2026.esc_blastoid.con_lineage_efficiency",
            "evidence_status": "author_reported_summary",
            "species": "mouse",
            "stage_track": "preimplantation",
            "developmental_interval": {
                "label": "Mouse mESC blastoid day 5-6 (Cdx2+/Nanog+ lineage allocation)",
                "time_unit": "days",
                "start": 0.0,
                "end": 6.0,
                "stage_source_artifact_id": xml_art_id,
            },
            "model_system": {
                "kind": "embryo_model",
                "label": "Mus musculus (129xC57BL/6) Control ESC-blastoids",
                "laboratory_id": "Nankai University",
            },
            "assay": {
                "name": "Cdx2 and Nanog immunofluorescence blastoid classification",
                "endpoint": "proper_cdx2_nanog_lineage_allocation_pct",
                "unit": "%",
                "measurement_role": "morphology",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "yu2026:esc_blastoids_con_fig1d",
                "parent_id": None,
                "hierarchy_note": esc_con_note,
            },
            "observation": {
                "value": 6.3,
                "measurement_time": 5.5,
                "measurement_time_unit": "days_in_culture",
                "comparator_id": None,
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": xml_art_id, **xml_src},
            "source_locator": "Results > Metabolic reprogramming efficiently promotes blastoid formation & Fig. 1d",
            "limitations": [esc_con_lim],
        },
        {
            "schema_version": 1,
            "record_id": "yu2026.pc_blastoid.snanv_lineage_efficiency",
            "evidence_status": "author_reported_summary",
            "species": "mouse",
            "stage_track": "preimplantation",
            "developmental_interval": {
                "label": "Mouse PC-blastoid day 6 (Cdx2+/Nanog+ lineage allocation)",
                "time_unit": "days",
                "start": 0.0,
                "end": 6.0,
                "stage_source_artifact_id": xml_art_id,
            },
            "model_system": {
                "kind": "embryo_model",
                "label": "Mus musculus PlaB+CA (PC) Snanv-treated blastoids",
                "laboratory_id": "Nankai University",
            },
            "assay": {
                "name": "Cdx2 and Nanog immunofluorescence PC-blastoid classification",
                "endpoint": "proper_cdx2_nanog_lineage_allocation_pct",
                "unit": "%",
                "measurement_role": "morphology",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "yu2026:pc_blastoids_snanv_fig3e",
                "parent_id": None,
                "hierarchy_note": pc_sn_note,
            },
            "observation": {
                "value": 52.1,
                "measurement_time": 6.0,
                "measurement_time_unit": "days_in_culture",
                "comparator_id": "yu2026.pc_blastoid.con_lineage_efficiency",
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": xml_art_id, **xml_src},
            "source_locator": "Results > Metabolically reprogrammed blastoids generated from PC-induced totipotent 2C-like cells & Fig. 3e",
            "limitations": [pc_sn_lim],
        },
        {
            "schema_version": 1,
            "record_id": "yu2026.pc_blastoid.con_lineage_efficiency",
            "evidence_status": "author_reported_summary",
            "species": "mouse",
            "stage_track": "preimplantation",
            "developmental_interval": {
                "label": "Mouse PC-blastoid day 6 (Cdx2+/Nanog+ lineage allocation)",
                "time_unit": "days",
                "start": 0.0,
                "end": 6.0,
                "stage_source_artifact_id": xml_art_id,
            },
            "model_system": {
                "kind": "embryo_model",
                "label": "Mus musculus PlaB+CA (PC) Control blastoids",
                "laboratory_id": "Nankai University",
            },
            "assay": {
                "name": "Cdx2 and Nanog immunofluorescence PC-blastoid classification",
                "endpoint": "proper_cdx2_nanog_lineage_allocation_pct",
                "unit": "%",
                "measurement_role": "morphology",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "yu2026:pc_blastoids_con_fig3e",
                "parent_id": None,
                "hierarchy_note": pc_con_note,
            },
            "observation": {
                "value": 33.8,
                "measurement_time": 6.0,
                "measurement_time_unit": "days_in_culture",
                "comparator_id": None,
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": xml_art_id, **xml_src},
            "source_locator": "Results > Metabolically reprogrammed blastoids generated from PC-induced totipotent 2C-like cells & Fig. 3e",
            "limitations": ["Mouse PC-blastoid comparator; control PC-blastoids arrest in vitro and fail to form placental structures in vivo."],
        },
        {
            "schema_version": 1,
            "record_id": "yu2026.in_vivo.snanv_pc_decidua_rate",
            "evidence_status": "author_reported_summary",
            "species": "mouse",
            "stage_track": "implantation_and_placentation",
            "developmental_interval": {
                "label": "Mouse E3.5 transfer + 4 d in vivo decidualization (ICR surrogates)",
                "time_unit": "days",
                "start": 3.5,
                "end": 7.5,
                "stage_source_artifact_id": xml_art_id,
            },
            "model_system": {
                "kind": "embryo_model",
                "label": "Mus musculus Snanv-treated PC-blastoids transferred into E3.5 ICR pseudopregnant mice",
                "laboratory_id": "Nankai University",
            },
            "assay": {
                "name": "In vivo decidualization efficiency 4 days post-transfer (Fig. 8b)",
                "endpoint": "decidua_formation_efficiency_pct",
                "unit": "%",
                "measurement_role": "viability",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "yu2026:in_vivo_et_snanv_6reps",
                "parent_id": None,
                "hierarchy_note": et_sn_note,
            },
            "observation": {
                "value": 14.7,
                "measurement_time": 7.5,
                "measurement_time_unit": "embryonic_day_equivalent",
                "comparator_id": "yu2026.in_vivo.con_pc_decidua_rate",
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": xml_art_id, **xml_src},
            "source_locator": "Results > In vivo development of PC-blastoids & Fig. 8b",
            "limitations": [et_sn_lim],
        },
        {
            "schema_version": 1,
            "record_id": "yu2026.in_vivo.con_pc_decidua_rate",
            "evidence_status": "author_reported_summary",
            "species": "mouse",
            "stage_track": "implantation_and_placentation",
            "developmental_interval": {
                "label": "Mouse E3.5 transfer + 4 d in vivo decidualization (ICR surrogates)",
                "time_unit": "days",
                "start": 3.5,
                "end": 7.5,
                "stage_source_artifact_id": xml_art_id,
            },
            "model_system": {
                "kind": "embryo_model",
                "label": "Mus musculus Control PC-blastoids transferred into E3.5 ICR pseudopregnant mice",
                "laboratory_id": "Nankai University",
            },
            "assay": {
                "name": "In vivo decidualization efficiency 4 days post-transfer (Fig. 8b)",
                "endpoint": "decidua_formation_efficiency_pct",
                "unit": "%",
                "measurement_role": "viability",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "yu2026:in_vivo_et_con_6reps",
                "parent_id": None,
                "hierarchy_note": et_con_note,
            },
            "observation": {
                "value": 9.43,
                "measurement_time": 7.5,
                "measurement_time_unit": "embryonic_day_equivalent",
                "comparator_id": None,
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": xml_art_id, **xml_src},
            "source_locator": "Results > In vivo development of PC-blastoids & Fig. 8b",
            "limitations": ["Mouse control PC-blastoid transfer arm; internal tissue resorption and no placental formation."],
        },
    ]

    if has_moesm9:
        f8 = moesm9_result["fig8b_decidua_transfer"]
        total_et = f8["con_transferred_total"] + f8["snanv_transferred_total"]
        total_reps = f8["con_replicates"] + f8["snanv_replicates"]
        cohort_coverage = [
            {
                "coverage_id": "yu2026.cov.in_vivo_et_decidua_and_resorption",
                "source_artifact_id": m9_art_id,
                "reported_group_label": "In vivo transfer of Control vs Snanv PC-blastoids into E3.5 pseudopregnant ICR mice",
                "group_label_status": "reported",
                "counted_entity_kind": "embryo",
                "counted_entity_label": "transferred mouse PC-blastoids and recovered decidua / snRNA-seq embryos",
                "endpoint_label": "Decidua formation at E3.5 + 4 d and post-implantation survival through E3.5 + 5 d",
                "population_frame": (
                    f"{total_et} transferred PC-blastoids across {total_reps} transfers "
                    f"({f8['con_transferred_total']} Control -> {f8['con_decidua_total']} decidua; "
                    f"{f8['snanv_transferred_total']} Snanv -> {f8['snanv_decidua_total']} decidua); "
                    f"exact E7.0/E8.5 embryo count omitted from Source Data 1; Day 5 resorption."
                ),
                "measurement_window": "E3.5 embryo transfer through E3.5 + 4 d / + 5 d",
                "cohort_window_status": "source_reported_common",
                "denominator": {
                    "value": total_et,
                    "value_status": "reported",
                    "reported_label": (
                        f"{total_et} PC-blastoids transferred across {total_reps} transfers "
                        f"({f8['con_transferred_total']} Control + {f8['snanv_transferred_total']} Snanv in MOESM9 Fig 8b)"
                    ),
                    "source_locator": "Results > In vivo development of PC-blastoids & MOESM9 Fig 8b",
                },
                "disposition_completeness": "partial",
                "categories_mutually_exclusive": "source_reported_yes",
                "categories_exhaustive": "source_reported_no",
                "selection_definition": "PC-blastoids manually picked on day 5-6 and transferred into E3.5 ICR pseudopregnant recipients; only 3 Snanv-derived embryos were profiled by snRNA-seq; Day-5 transfers exhibited varying degrees of resorption.",
                "selection_definition_source_locator": "Results > In vivo development of PC-blastoids",
                "selection_statements": [
                    {
                        "text": "Average implantation rates were 9.43% for the control group and 14.7% for the Snanv group, with no significant difference... On day 5 following transfer at E3.5... embryos exhibited varying degrees of resorption.",
                        "source_locator": "Results > In vivo development of PC-blastoids",
                    }
                ],
                "declarations": [
                    {
                        "category": "attached",
                        "value": f8["con_decidua_total"],
                        "value_status": "reported",
                        "quantity_kind": "count",
                        "scope": "within_denominator",
                        "reported_label": f"{f8['con_decidua_total']} decidua formed from {f8['con_transferred_total']} Control PC-blastoids ({f8['con_pooled_pct']:.2f}% pooled)",
                        "source_locator": "MOESM9 Fig 8b",
                    },
                    {
                        "category": "attached",
                        "value": f8["snanv_decidua_total"],
                        "value_status": "reported",
                        "quantity_kind": "count",
                        "scope": "within_denominator",
                        "reported_label": f"{f8['snanv_decidua_total']} decidua formed from {f8['snanv_transferred_total']} Snanv PC-blastoids ({f8['snanv_pooled_pct']:.2f}% pooled)",
                        "source_locator": "MOESM9 Fig 8b",
                    },
                    {
                        "category": "assessed",
                        "value": 3,
                        "value_status": "reported",
                        "quantity_kind": "count",
                        "scope": "within_denominator",
                        "reported_label": "3 Snanv-derived E3.5 + 4 d embryos profiled by snRNA-seq (2 full tri-lineage, 1 smaller with fewer cells)",
                        "source_locator": "Results > In vivo development of PC-blastoids (Fig. 8h)",
                    },
                ],
            }
        ]
    else:
        cohort_coverage = [
            {
                "coverage_id": "yu2026.cov.in_vivo_et_decidua_and_resorption",
                "source_artifact_id": xml_art_id,
                "reported_group_label": "In vivo transfer of Control vs Snanv PC-blastoids into E3.5 pseudopregnant ICR mice",
                "group_label_status": "reported",
                "counted_entity_kind": "embryo",
                "counted_entity_label": "transferred mouse PC-blastoids and recovered snRNA-seq embryos (XML-only run)",
                "endpoint_label": "Decidua formation at E3.5 + 4 d and post-implantation survival through E3.5 + 5 d",
                "population_frame": "JATS XML reports n = 6 transfer replicates per arm (9.43% Con vs 14.7% Snanv, ns), 3 snRNA-seq embryos in Fig. 8h, and Day-5 resorption; total transferred denominators are omitted from XML (pass --moesm9 to verify).",
                "measurement_window": "E3.5 embryo transfer through E3.5 + 4 d / + 5 d",
                "cohort_window_status": "unresolved",
                "denominator": {
                    "value": None,
                    "value_status": "not_reported",
                    "reported_label": "Total transferred PC-blastoid counts omitted from JATS XML (optional MOESM9 Source Data 1 not supplied in this run)",
                    "source_locator": "Results > In vivo development of PC-blastoids & Fig. 8b",
                },
                "disposition_completeness": "partial",
                "categories_mutually_exclusive": "unknown",
                "categories_exhaustive": "source_reported_no",
                "selection_definition": "PC-blastoids manually picked on day 5-6 and transferred into E3.5 ICR pseudopregnant recipients; only 3 Snanv-derived embryos were profiled by snRNA-seq; Day-5 transfers exhibited varying degrees of resorption.",
                "selection_definition_source_locator": "Results > In vivo development of PC-blastoids",
                "selection_statements": [
                    {
                        "text": "Average implantation rates were 9.43% for the control group and 14.7% for the Snanv group, with no significant difference... On day 5 following transfer at E3.5... embryos exhibited varying degrees of resorption.",
                        "source_locator": "Results > In vivo development of PC-blastoids",
                    }
                ],
                "declarations": [
                    {
                        "category": "assessed",
                        "value": 3,
                        "value_status": "reported",
                        "quantity_kind": "count",
                        "scope": "unresolved",
                        "reported_label": "3 Snanv-derived E3.5 + 4 d embryos profiled by snRNA-seq (2 full tri-lineage, 1 smaller with fewer cells)",
                        "source_locator": "Results > In vivo development of PC-blastoids (Fig. 8h)",
                    },
                ],
            }
        ]

    artifacts_list = [
        {
            "artifact_id": xml_art_id,
            **xml_src,
            "local_path": XML_PATH,
            "developmental_scope": {
                "species": "mouse",
                "stage_tracks": ["preimplantation", "implantation_and_placentation", "postimplantation_embryonic"],
                "time_unit": "days",
                "start": 0.0,
                "end": 14.0,
                "source_locator": "Results & Methods (mouse ESC/PC-blastoids in vitro to day 14 / in vivo E3.5 + 5 d)",
            },
        },
        {
            "artifact_id": m5_art_id,
            "uri": MOESM5_URL,
            "license": LICENSE_NOTE,
            "sha256": MOESM5_SHA256,
            "retrieved_on": "2026-12-08",
            "local_path": MOESM5_PATH,
        },
        {
            "artifact_id": m6_art_id,
            "uri": MOESM6_URL,
            "license": LICENSE_NOTE,
            "sha256": MOESM6_SHA256,
            "retrieved_on": "2026-12-08",
            "local_path": MOESM6_PATH,
        },
        {
            "artifact_id": m7_art_id,
            "uri": MOESM7_URL,
            "license": LICENSE_NOTE,
            "sha256": MOESM7_SHA256,
            "retrieved_on": "2026-12-08",
            "local_path": MOESM7_PATH,
        },
    ]
    if has_moesm9:
        artifacts_list.append({
            "artifact_id": m9_art_id,
            "uri": MOESM9_URL,
            "license": LICENSE_NOTE,
            "sha256": MOESM9_SHA256,
            "retrieved_on": "2026-12-08",
            "local_path": MOESM9_PATH,
        })

    run_limits = list(LIMITS) if has_moesm9 else [
        LIMITS[0],
        LIMITS[1],
        LIMITS[2],
        "Optional MOESM9 Source Data 1 archive was not supplied in this run; pass --moesm9 to verify per-structure lineage sums and Fig. 8b embryo-transfer denominators.",
        LIMITS[4],
        LIMITS[5],
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "yu-2026-blastoids-metabolic-reprogramming-candidate",
        "title": "Yu et al. (2026, Nat Commun, PMC13752276) mouse metabolically reprogrammed blastoids audit candidate",
        "source_revision": {
            "revision_id": "yu-2026-pmc13752276-audit-2026-12-08",
            "citation": CITATION,
            "source_kind": "peer_reviewed_animal",
            "source_url": ARTICLE_URL,
            "review_status": "candidate",
            "reviewer": "",
            "reviewed_on": None,
            "review_note": "",
        },
        "artifacts": artifacts_list,
        "observations": observations,
        "cohort_coverage": cohort_coverage,
        "measurement_pairs": [],
        "transitions": [],
        "limitations": run_limits,
    }
    validate_dataset(dataset)

    manifest = {
        "xml_path": XML_PATH,
        "xml_url": XML_URL,
        "xml_sha256": XML_SHA256,
        "xml_bytes": len(xml_raw),
        "moesm5_path": MOESM5_PATH,
        "moesm5_url": MOESM5_URL,
        "moesm5_sha256": MOESM5_SHA256,
        "moesm5_bytes": len(m5_raw),
        "moesm6_path": MOESM6_PATH,
        "moesm6_url": MOESM6_URL,
        "moesm6_sha256": MOESM6_SHA256,
        "moesm6_bytes": len(m6_raw),
        "moesm7_path": MOESM7_PATH,
        "moesm7_url": MOESM7_URL,
        "moesm7_sha256": MOESM7_SHA256,
        "moesm7_bytes": len(m7_raw),
        "optional_moesm9_status": moesm9_result["status"],
        "article_url": ARTICLE_URL,
        "license": LICENSE_NOTE,
        "external_source_required": True,
    }
    if has_moesm9:
        manifest["moesm9_path"] = MOESM9_PATH
        manifest["moesm9_url"] = MOESM9_URL
        manifest["moesm9_sha256"] = MOESM9_SHA256
        manifest["moesm9_bytes"] = moesm9_result["size_bytes"]
    manifest_raw = json_bytes(manifest)

    supp_total = m5_total + m6_total + m7_total
    report = {
        "schema_version": 1,
        "source_id": "yu_2026_pmc13752276",
        "doi": "10.1038/s41467-026-78227-z",
        "pmid": "43009485",
        "pmcid": "PMC13752276",
        "license": LICENSE_NOTE,
        "xml_sha256": XML_SHA256,
        "xml_bytes": len(xml_raw),
        "xml_table_wrap_count": 0,
        "workbook_cell_counts": {
            "moesm5_total": m5_total,
            "moesm6_sheets": m6_counts,
            "moesm6_total": m6_total,
            "moesm7_total": m7_total,
            "moesm5_6_7_total": supp_total,
        },
        "recomputed_checks": {
            "mouse_only_cord_blood_serum_confirmed": xml_cord_blood_serum_only,
            "day5_resorption_confirmed": xml_day5_resorption,
            "beating_ceased_confirmed": xml_beating_ceased,
            "xml_summary_metrics_confirmed": xml_summary_metrics_confirmed,
            "xml_nab_tocris_6070_confirmed": xml_nab_tocris_6070,
            "xml_plab_tocris_6070_confirmed": xml_plab_tocris_6070,
            "moesm7_nab_catalog": nab_catalog_m7,
            "moesm7_plab_catalog": plab_catalog_m7,
            "moesm7_sheet_name": m7_sheet_name,
            "moesm5_oxphos_count": len(oxphos_genes),
            "moesm5_glycolysis_count": len(glyc_genes),
            "moesm5_duplicate_genes": m5_overlap,
            "moesm6_upregulated_degs": len(up_rows),
            "moesm6_up_all_padj_lt_0p05": up_all_padj_lt_0p05,
            "moesm6_downregulated_degs": len(dn_rows),
            "moesm6_down_all_padj_lt_0p05": dn_all_padj_lt_0p05,
            "moesm6_go_up_total": len(go_up_rows),
            "moesm6_go_up_fdr_gt_0p05": go_up_nonsig,
            "moesm6_go_down_total": len(go_dn_rows),
            "moesm6_go_down_fdr_gt_0p05": go_dn_nonsig,
            "xml_sulcg1_typo_confirmed": xml_sulcg1_typo,
            "xml_jin_lowercase_given_name": xml_jin_lowercase,
            "moesm9_source_data_audit": moesm9_result,
        },
        "observation_count": len(observations),
        "cohort_coverage_count": len(cohort_coverage),
        "forensic_checks": forensic_checks,
        "human_review_status": "pending",
        "evidence_md_promoted": False,
        "model_calibration_performed": False,
        "limits": run_limits,
    }

    lines = [
        "# Yu et al. (2026, Nat Commun, PMC13752276) offline forensic source audit",
        "",
        f"Audited {5 if has_moesm9 else 4} pinned CC BY-NC-ND 4.0 files locally (`PMC13752276.efetch.xml`, `MOESM5` = **{m5_total}** cells, "
        f"`MOESM6` = **{m6_total:,}** cells, `MOESM7` = **{m7_total}** cells; total **{supp_total:,}** cells). "
        f"Optional `MOESM9_ESM.zip` status: `{moesm9_result['status']}`.",
        "No CC BY-NC-ND 4.0 source bytes or raw tables are redistributed in Git.",
        "",
        f"## Programmatic forensic checks ({len(forensic_checks)} catches)",
        "",
    ]
    for item in forensic_checks:
        lines.append(f"- **{item['check_id']}** (`{item['status']}`): {item['detail']}")
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in run_limits)

    metadata = {
        "source_sha256": MOESM6_SHA256,
        "xml_sha256": XML_SHA256,
        "source_review_status": "candidate",
        "n_endpoints": supp_total + (moesm9_result["total_populated_cells"] if has_moesm9 else 0),
        "n_reported_unit_ids": 0,
        "model_calibration_performed": False,
    }
    files = {
        "input_source_manifest.json": manifest_raw,
        "candidate_observations.json": json_bytes(dataset),
        "yu_2026_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    moesm9_flag = " --moesm9 <external-pinned-moesm9.zip>" if has_moesm9 else ""
    plan["command"] = (
        "wombmodels audit-yu-2026-source --xml <external-pinned-source.xml> "
        "--moesm5 <external-pinned-moesm5.xlsx> --moesm6 <external-pinned-moesm6.xlsx> "
        f"--moesm7 <external-pinned-moesm7.xlsx>{moesm9_flag} --out <new-dir>"
    )
    plan["inputs"] = [
        "input_source_manifest.json",
        (
            "external pinned PMC13752276 JATS XML, MOESM5/6/7 workbooks, and MOESM9 ZIP (not bundled)"
            if has_moesm9
            else "external pinned PMC13752276 JATS XML and MOESM5/6/7 workbooks (not bundled)"
        ),
    ]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=manifest_raw,
        files=files,
        metadata=metadata,
    )
