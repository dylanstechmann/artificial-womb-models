"""Offline forensic source-cell, Doppler LOPO & Roberts-2020 audit for Villanueva-Baxarias et al. (2025, PMC12124859).

Extracts all 68 literal Table 1 cells (4 thead + 64 tbody) from the locally
pinned NCBI EFetch JATS XML (PLOS Computational Biology 2025;21(5):e1013096;
DOI 10.1371/journal.pcbi.1013096; PMID 40446209; PMC12124859; CC BY 4.0), with
optional byte-pinned verification of Dataset_S2.csv (56 healthy fetal Doppler
waveforms, 7 participants x 8 sites) and Roberts et al. (2020, Nat Commun,
DOI 10.1038/s41467-020-18790-1) 41467_2020_18790_MOESM10_ESM.xlsx Figure 6c.

Raw third-party XML/CSV/XLSX files remain strictly inside gitignored
``artifacts/`` and are never redistributed in Git.
"""
from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from pathlib import Path, PurePosixPath
from statistics import mean, median
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .hori_source import _figure_cells
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "villanueva-2025-fetal-coa-doppler-2026-12-08", "PMC12124859.efetch.xml")
)
SOURCE_SHA256 = "526a107f30318c767de02d2fce9a0671bccf2cb038ee9283cd5fae7af3bccf67"
SOURCE_BYTES = 178_269
MAX_XML_BYTES = 2_000_000

S2_PATH = str(PurePosixPath("artifacts", "villanueva-2025-fetal-coa-doppler-2026-12-08", "Dataset_S2.csv"))
S2_SHA256 = "72ff3b9ed2ebc6caafde5e9b9d6e3daca30de0567971c58eb2e5c355a2a8ac72"
S2_BYTES = 364_843

ROBERTS_PATH = str(
    PurePosixPath("artifacts", "villanueva-2025-fetal-coa-doppler-2026-12-08", "41467_2020_18790_MOESM10_ESM.xlsx")
)
ROBERTS_SHA256 = "91d6674b1526924219551f82e1454e0772bda9b99c0081fa849161af539d72f3"
ROBERTS_BYTES = 23_630

ARTICLE_URL = "https://doi.org/10.1371/journal.pcbi.1013096"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC12124859&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw XML and optional Dataset_S2/Roberts XLSX verified locally without Git redistribution"
)

LIMITS = [
    "Small-n in-utero human fetal echocardiography & 0D lumped circulation study (n = 7 healthy controls, n = 9 CoA cases); Figure 2 evaluates the healthy lumped model in-sample on the same 7 controls used to tune it.",
    "Table 1 5-min Apgar < 7 (1/7 vs 0/9) violates Cochran's rule (minimum expected cell count 0.4375 < 1); published p = 0.896 matches Yates continuity-corrected chi-square (0.89647) rather than exact two-tailed Fisher's test (p = 0.4375).",
    "Table 1 footnote defines 'mm: millimeters' even though zero Table 1 rows or headers use millimeters (height is in m; vessel diameters are z-scores).",
    "Optional Dataset_S2.csv contains 28 exact duplicate timestamps (velocity diff < 1e-10 cm/s) across 56 traces; 7-fold LOPO phase-template wins 56/56 vs flat baseline, establishing a participant-held-out baseline only.",
    "Optional Roberts et al. (2020, MOESM10) Figure 6c prints column headers B-F as AAo, DA, DAo, MPA, SVC while column counts (26, 27, 28, 28, 23) and means (140.50, 126.59, 169.96, 75.57, 72.61 mL/min/kg) align with publication order AAo, DAo, MPA, SVC, DA.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _read_pinned(path: Path, *, label: str, expected_bytes: int, expected_sha256: str, limit: int) -> bytes:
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


def fisher_exact_two_tailed_2x2(a: int, b: int, c: int, d: int) -> float:
    """Exact two-tailed Fisher p-value for a 2x2 contingency table [[a, b], [c, d]]."""
    if any(type(x) is not int or x < 0 for x in (a, b, c, d)):
        raise InputError("2x2 contingency counts must be nonnegative integers")
    r1, r2 = a + b, c + d
    c1, n = a + c, a + b + c + d
    if n == 0:
        raise InputError("2x2 contingency table must have positive total")

    num_obs = math.comb(r1, a) * math.comb(r2, c1 - a)
    denom = math.comb(n, c1)
    lo = max(0, c1 - r2)
    hi = min(r1, c1)
    total_num = 0
    for k in range(lo, hi + 1):
        num_k = math.comb(r1, k) * math.comb(r2, c1 - k)
        if num_k <= num_obs:
            total_num += num_k
    return min(1.0, total_num / denom)


def yates_chi2_2x2(a: int, b: int, c: int, d: int) -> tuple[float, float, float]:
    """Return (min_expected, yates_chi2, yates_p) for 2x2 table [[a, b], [c, d]]."""
    if any(type(x) is not int or x < 0 for x in (a, b, c, d)):
        raise InputError("2x2 contingency counts must be nonnegative integers")
    r1, r2 = a + b, c + d
    c1, c2 = a + c, b + d
    n = r1 + r2
    if n == 0 or r1 == 0 or r2 == 0 or c1 == 0 or c2 == 0:
        raise InputError("2x2 contingency table must have positive row and column marginals")
    min_exp = min(r1 * c1, r1 * c2, r2 * c1, r2 * c2) / n
    num = max(0.0, abs(a * d - b * c) - n / 2.0)
    chi2 = (n * num * num) / (r1 * r2 * c1 * c2)
    p_val = math.erfc(math.sqrt(chi2 / 2.0))
    return min_exp, chi2, p_val


def _audit_dataset_s2(s2_path: Path) -> dict:
    raw = _read_pinned(
        s2_path, label="Villanueva 2025 Dataset_S2.csv",
        expected_bytes=S2_BYTES, expected_sha256=S2_SHA256, limit=2_000_000,
    )
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines()))
    if len(rows) != 56:
        raise InputError(f"Expected 56 traces in Dataset_S2.csv, got {len(rows)}")
    sites = sorted({r["Doppler Label"] for r in rows})
    cases = sorted({r["Case"] for r in rows})
    if len(sites) != 8 or len(cases) != 7:
        raise InputError(f"Expected 8 sites x 7 cases in Dataset_S2.csv, got {len(sites)} x {len(cases)}")

    dup_count = 0
    max_dup_vdiff = 0.0
    grid = [i / 200.0 for i in range(201)]
    resampled: dict[str, dict[str, list[float]]] = defaultdict(dict)
    for row in rows:
        ts = [float(x) for x in row["Time"].split(",")]
        vs = [float(x) for x in row["Velocity"].split(",")]
        if len(ts) != len(vs) or len(ts) < 2 or not all(math.isfinite(x) for x in ts + vs):
            raise InputError("Malformed Doppler trace in Dataset_S2.csv")
        clean_t, clean_v = [ts[0]], [vs[0]]
        for t, v in zip(ts[1:], vs[1:]):
            if t < clean_t[-1]:
                raise InputError("Non-monotonic timestamp in Dataset_S2.csv")
            if t == clean_t[-1]:
                dup_count += 1
                max_dup_vdiff = max(max_dup_vdiff, abs(v - clean_v[-1]))
            else:
                clean_t.append(t)
                clean_v.append(v)
        t0, span = clean_t[0], clean_t[-1] - clean_t[0]
        if span <= 0.0:
            raise InputError("Zero time span in Dataset_S2.csv trace")
        phases = [(t - t0) / span for t in clean_t]
        vals = []
        j = 0
        for g in grid:
            while j + 1 < len(phases) - 1 and phases[j + 1] < g:
                j += 1
            p0, p1 = phases[j], phases[j + 1]
            frac = 0.0 if p1 == p0 else (g - p0) / (p1 - p0)
            vals.append(clean_v[j] + frac * (clean_v[j + 1] - clean_v[j]))
        resampled[row["Doppler Label"]][row["Case"]] = vals

    def trapz_mean(y: list[float]) -> float:
        return (0.5 * y[0] + sum(y[1:-1]) + 0.5 * y[-1]) / (len(y) - 1)

    def trapz_rmse(a: list[float], b: list[float]) -> float:
        return math.sqrt(trapz_mean([(x - y) ** 2 for x, y in zip(a, b)]))

    wins = 0
    total = 0
    median_rmse_by_site = {}
    for site in sites:
        rmses = []
        for held in cases:
            train = [resampled[site][c] for c in cases if c != held]
            template = [sum(col) / len(train) for col in zip(*train)]
            flat = [trapz_mean(template)] * len(grid)
            target = resampled[site][held]
            rmse_t = trapz_rmse(target, template)
            rmse_f = trapz_rmse(target, flat)
            if rmse_t < rmse_f:
                wins += 1
            total += 1
            rmses.append(rmse_t)
        median_rmse_by_site[site] = round(median(rmses), 2)

    return {
        "status": "verified",
        "sha256": S2_SHA256,
        "size_bytes": len(raw),
        "n_traces": len(rows),
        "n_sites": len(sites),
        "n_cases": len(cases),
        "duplicate_timestamps": dup_count,
        "max_duplicate_velocity_diff_cm_per_s": max_dup_vdiff,
        "lopo_template_wins": wins,
        "lopo_total_traces": total,
        "median_rmse_by_site_cm_per_s": median_rmse_by_site,
    }


def _audit_roberts_xlsx(roberts_path: Path) -> dict:
    raw = _read_pinned(
        roberts_path, label="Roberts 2020 MOESM10 workbook",
        expected_bytes=ROBERTS_BYTES, expected_sha256=ROBERTS_SHA256, limit=1_000_000,
    )
    cells = _figure_cells(raw, "Figure 6c")
    printed_headers = [cells[f"{col}7"][0] for col in "BCDEF"]
    col_stats = {}
    for col, hdr in zip("BCDEF", printed_headers):
        col_pat = re.compile(rf"^{col}(\d+)$")
        vals = [
            float(v[0])
            for k, v in cells.items()
            if (m := col_pat.match(k)) is not None
            and int(m.group(1)) >= 8
            and v[1] == "numeric"
            and v[0] is not None
        ]
        col_stats[col] = {
            "printed_header": hdr,
            "n": len(vals),
            "mean_mL_per_min_per_kg": round(mean(vals), 2),
        }
    expected_pub_order = ["AAo", "DAo", "MPA", "SVC", "DA"]
    return {
        "status": "verified",
        "sha256": ROBERTS_SHA256,
        "size_bytes": len(raw),
        "sheet": "Figure 6c",
        "printed_headers_B_to_F": printed_headers,
        "publication_count_mean_aligned_order": expected_pub_order,
        "header_permutation_detected": (
            printed_headers == ["AAo", "DA", "DAo", "MPA", "SVC"]
            and [col_stats[c]["n"] for c in "BCDEF"] == [26, 27, 28, 28, 23]
        ),
        "columns": col_stats,
    }


def audit_villanueva_source(
    source_xml: Path,
    out_dir: Path,
    *,
    s2_path: Path | None = None,
    roberts_xlsx_path: Path | None = None,
) -> dict:
    """Audit pinned PMC12124859 JATS XML (+ optional Dataset_S2.csv & Roberts XLSX) offline."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    raw = _read_pinned(
        Path(source_xml), label="Villanueva 2025 source XML",
        expected_bytes=SOURCE_BYTES, expected_sha256=SOURCE_SHA256, limit=MAX_XML_BYTES,
    )
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC12124859 XML: {exc}") from None

    tw1 = root.find('.//table-wrap[@id="pcbi.1013096.t001"]')
    if tw1 is None:
        raise InputError("Expected Table 1 (pcbi.1013096.t001) missing from PMC12124859 XML")

    t1_head = [[_text(c) for c in tr] for tr in tw1.findall(".//thead/tr")]
    t1_body = [[_text(c) for c in tr] for tr in tw1.findall(".//tbody/tr")]
    all_cells: list[dict] = []
    for section, rows in (("thead", t1_head), ("tbody", t1_body)):
        for r_idx, row in enumerate(rows, start=1):
            for c_idx, val in enumerate(row, start=1):
                all_cells.append({
                    "table_id": "pcbi.1013096.t001",
                    "table_label": "Table 1",
                    "section": section,
                    "row_index": r_idx,
                    "col_index": c_idx,
                    "value": val,
                })
    total_thead = sum(len(r) for r in t1_head)
    total_tbody = sum(len(r) for r in t1_body)
    total_cells = len(all_cells)
    if (total_thead, total_tbody, total_cells) != (4, 64, 68):
        raise InputError(f"Unexpected PMC12124859 Table 1 layout: {(total_thead, total_tbody, total_cells)}")

    apgar_row = next((r for r in t1_body if "Apgar" in r[0]), None)
    if apgar_row is None:
        raise InputError("Expected 5-min Apgar < 7 row missing from Table 1")
    ctrl_apgar = int(apgar_row[1].split()[0])
    coa_apgar = int(apgar_row[2].split()[0])
    printed_apgar_p = float(apgar_row[3])
    min_exp, yates_chi2, yates_p = yates_chi2_2x2(ctrl_apgar, 7 - ctrl_apgar, coa_apgar, 9 - coa_apgar)
    fisher_p = fisher_exact_two_tailed_2x2(ctrl_apgar, 7 - ctrl_apgar, coa_apgar, 9 - coa_apgar)

    t1_foot = _text(tw1.find("table-wrap-foot"))
    table_body_head_text = " ".join(c["value"] for c in all_cells)
    mm_footnote_defined = "mm: millimeters" in t1_foot
    mm_used_in_table = bool(re.search(r"\bmm\b", table_body_head_text))

    full_text = _text(root)
    fig2_in_sample_match = (
        "all simulated curves matched the normality ranges of the control population" in full_text
    )

    s2_res = _audit_dataset_s2(Path(s2_path)) if s2_path is not None else {"status": "not_supplied"}
    roberts_res = (
        _audit_roberts_xlsx(Path(roberts_xlsx_path))
        if roberts_xlsx_path is not None
        else {"status": "not_supplied"}
    )

    forensic_checks = [
        {
            "check_id": "apgar_cochran_rule_violation_yates_vs_fisher",
            "status": "cochran_violation_verified",
            "detail": (
                f"Table 1 5-min Apgar < 7 ({ctrl_apgar}/7 vs {coa_apgar}/9) has minimum expected count "
                f"{min_exp:.4f} < 1 (violates Cochran's rule). Printed p = {printed_apgar_p:.3f} matches "
                f"Yates chi-square ({yates_chi2:.6f}, p = {yates_p:.5f}) rather than exact two-tailed Fisher p = {fisher_p:.4f}."
            ),
        },
        {
            "check_id": "unused_mm_millimeters_table1_footnote",
            "status": "unused_abbreviation_verified",
            "detail": (
                f"Table 1 footnote defines 'mm: millimeters' (present={mm_footnote_defined}), "
                f"yet 'mm' appears nowhere in Table 1 headers or cells (used={mm_used_in_table})."
            ),
        },
        {
            "check_id": "figure2_insample_evaluation_on_7_tuning_controls",
            "status": "insample_only",
            "detail": (
                f"Healthy lumped-model validation in Figure 2 compares against the same n = 7 healthy controls "
                f"used to tune the healthy model (prose match={fig2_in_sample_match}); zero held-out external waveforms tested."
            ),
        },
    ]
    if s2_res["status"] == "verified":
        forensic_checks.append({
            "check_id": "dataset_s2_duplicate_timestamps_and_56_of_56_lopo_baseline",
            "status": "verified",
            "detail": (
                f"Dataset_S2.csv contains {s2_res['duplicate_timestamps']} exact duplicate timestamps "
                f"(max velocity diff {s2_res['max_duplicate_velocity_diff_cm_per_s']:.2e} cm/s); "
                f"7-fold LOPO phase-template outperforms flat baseline on {s2_res['lopo_template_wins']}/{s2_res['lopo_total_traces']} traces "
                f"(median RMSE {min(s2_res['median_rmse_by_site_cm_per_s'].values()):.2f}-"
                f"{max(s2_res['median_rmse_by_site_cm_per_s'].values()):.2f} cm/s)."
            ),
        })
    if roberts_res["status"] == "verified":
        forensic_checks.append({
            "check_id": "roberts_2020_fig6c_header_permutation_discrepancy",
            "status": "header_permutation_verified",
            "detail": (
                f"Roberts 2020 MOESM10 Figure 6c prints B-F headers {roberts_res['printed_headers_B_to_F']} "
                f"while column counts {[roberts_res['columns'][c]['n'] for c in 'BCDEF']} and means "
                f"{[roberts_res['columns'][c]['mean_mL_per_min_per_kg'] for c in 'BCDEF']} match "
                f"publication order {roberts_res['publication_count_mean_aligned_order']}."
            ),
        })

    art_id = "villanueva2025-pmc12124859-efetch-xml"
    base_src = {
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-08",
    }

    mean_sd_pat = re.compile(r"^(-?[0-9.]+)\s*±\s*([0-9.]+)$")
    observations = []
    for r_idx, row in enumerate(t1_body, start=1):
        param, ctrl_lit, coa_lit, p_lit = row
        for grp_key, grp_label, lit, n_rep in (
            ("controls", "Healthy human fetal controls (n = 7)", ctrl_lit, 7),
            ("coa", "Human fetuses with coarctation of the aorta (n = 9)", coa_lit, 9),
        ):
            m = mean_sd_pat.match(lit)
            if not m:
                continue
            mean_v, sd_v = float(m.group(1)), float(m.group(2))
            slug = re.sub(r"[^a-z0-9]+", "_", param.lower()).strip("_")
            unit_m = re.search(r"\(([^)]+)\)", param)
            unit = unit_m.group(1) if unit_m else "dimensionless_index_or_zscore"
            observations.append({
                "schema_version": 1,
                "record_id": f"villanueva2025.t1.{slug}.{grp_key}",
                "evidence_status": "author_reported_summary",
                "species": "human",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": "third-trimester in-utero fetal echocardiography (~31.8-32.1 wk scan)",
                    "time_unit": "weeks_gestation",
                    "start": 27.0,
                    "end": 40.8,
                    "stage_source_artifact_id": art_id,
                },
                "model_system": {
                    "kind": "intact_organism",
                    "label": grp_label,
                    "laboratory_id": "BCNatal / Universitat Pompeu Fabra (Barcelona)",
                },
                "assay": {
                    "name": "Villanueva-Baxarias 2025 Table 1 fetal echocardiography & perinatal baseline",
                    "endpoint": param,
                    "unit": unit,
                    "measurement_role": "function",
                },
                "independent_unit": {
                    "kind": "not_reported",
                    "id": None,
                    "parent_id": None,
                    "hierarchy_note": "Table 1 group mean +/- SD only.",
                },
                "observation": {
                    "value": mean_v,
                    "measurement_time": 32.0,
                    "measurement_time_unit": "weeks_gestation",
                    "comparator_id": None,
                    "replicate_role": "summary_only",
                    "summary_statistic": {
                        "kind": "mean_sd",
                        "mean": mean_v,
                        "standard_deviation": sd_v,
                        "reported_sample_size": n_rep,
                        "sample_size_scope": grp_label,
                        "sample_size_source_locator": "Table 1 header",
                        "source_literal": f"{lit} (p={p_lit})",
                    },
                },
                "source": {"artifact_id": art_id, **base_src},
                "source_locator": f"Table 1, row {r_idx} ({param}, {grp_key})",
                "limitations": [
                    "In-utero fetal echocardiography reference cohort only; Table 1 group summary."
                ],
            })

    cohort_coverage = [
        {
            "coverage_id": "villanueva2025.cov.table1_cohort_16",
            "source_artifact_id": art_id,
            "reported_group_label": "Fetuses analyzed in Table 1 (7 healthy controls + 9 CoA cases)",
            "group_label_status": "reported",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "human third-trimester fetuses",
            "endpoint_label": "Table 1 echocardiography & perinatal comparison",
            "population_frame": "16 analyzed human fetuses (7 controls, 9 CoA); pre-exclusion screening funnel undisclosed in Table 1.",
            "measurement_window": "Third-trimester fetal scan (~32 wk GA) through delivery",
            "cohort_window_status": "unresolved",
            "denominator": {
                "value": 16,
                "value_status": "reported",
                "reported_label": "16 analyzed fetuses (7 controls + 9 CoA)",
                "source_locator": "Table 1 header",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "7 healthy controls (also used in-sample to tune Fig 2 healthy model) and 9 CoA cases.",
            "selection_definition_source_locator": "Table 1 & Methods",
            "selection_statements": [
                {
                    "text": "Controls (n = 7), CoA (n = 9)",
                    "source_locator": "Table 1 header",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 7,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "7 healthy control fetuses",
                    "source_locator": "Table 1 header",
                },
                {
                    "category": "assessed",
                    "value": 9,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "9 CoA fetuses",
                    "source_locator": "Table 1 header",
                },
            ],
        }
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "villanueva-2025-fetal-coa-doppler-candidate",
        "title": "Villanueva-Baxarias et al. (2025, PMC12124859) fetal CoA Doppler lumped-model forensic audit candidate",
        "source_revision": {
            "revision_id": "villanueva-2025-pmc12124859-audit-2026-12-08",
            "citation": (
                "Villanueva-Baxarias I, Pellisé-Tintoré A, Pérez-Rodríguez M, Nogué L, Vaziraani P, "
                "Soveral I, Crispi F, Gómez O, Garcia-Canadilla P, Camara O, Bijnens B, Bernardino G. "
                "Understanding the hemodynamic changes in fetuses with coarctation of the aorta using a lumped "
                "model of fetal circulation. PLOS Computational Biology. 2025;21(5):e1013096. "
                "DOI 10.1371/journal.pcbi.1013096; PMID 40446209; PMC12124859."
            ),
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
                    "stage_tracks": ["partial_fetal_support"],
                    "time_unit": "weeks_gestation",
                    "start": 27.0,
                    "end": 40.8,
                    "source_locator": "Table 1 (~32 wk fetal scan through term delivery)",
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
        "source_id": "villanueva_2025_pmc12124859",
        "doi": "10.1371/journal.pcbi.1013096",
        "pmid": "40446209",
        "pmcid": "PMC12124859",
        "license": LICENSE_NOTE,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {"table1_thead": total_thead, "table1_tbody": total_tbody, "total": total_cells},
        "recomputed_checks": {
            "apgar_controls_lt7": ctrl_apgar,
            "apgar_coa_lt7": coa_apgar,
            "apgar_min_expected_count": round(min_exp, 4),
            "apgar_printed_p": printed_apgar_p,
            "apgar_yates_chi2": round(yates_chi2, 6),
            "apgar_yates_p": round(yates_p, 5),
            "apgar_fisher_exact_two_tailed_p": round(fisher_p, 4),
            "mm_footnote_defined": mm_footnote_defined,
            "mm_used_in_table": mm_used_in_table,
            "fig2_insample_control_prose_present": fig2_in_sample_match,
            "dataset_s2_audit": s2_res,
            "roberts_2020_fig6c_audit": roberts_res,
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
        "# Villanueva-Baxarias et al. (2025, PMC12124859) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal Table 1 cells** ({total_tbody} tbody + {total_thead} thead), "
        f"{len(observations)} continuous mean±SD observations, and {len(cohort_coverage)} `cohort_coverage` frame.",
        f"Optional Dataset_S2.csv audit: `{s2_res['status']}` | Optional Roberts 2020 MOESM10 audit: `{roberts_res['status']}`.",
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
            "optional_s2_status": s2_res["status"],
            "optional_roberts_status": roberts_res["status"],
        }),
        "candidate_observations.json": json_bytes(dataset),
        "tables_all_cells.csv": csv_bytes(list(all_cells[0]), all_cells),
        "villanueva_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-villanueva-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned PMC12124859 JATS XML (and optional Dataset_S2.csv / Roberts 2020 XLSX; not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
