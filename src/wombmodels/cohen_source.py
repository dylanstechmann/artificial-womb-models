"""Offline forensic source-cell & optional GEO/ENA audit for Cohen et al. (2024, PMC11582712).

Extracts all 134 literal cells across Table 1 (84 cells: 9 thead + 75 tbody) and
Table 2 (50 cells: 5 thead + 45 tbody) from the locally pinned NCBI EFetch JATS
XML of the CHOP EXTEND preterm lamb brain RNA-seq study (Scientific Reports
2024;14:28922; DOI 10.1038/s41598-024-79095-7; PMID 39572605; PMC11582712;
CC BY-NC-ND 4.0), with optional byte-pinned verification of GEO GSE275228
(family.soft), ENA PRJNA1149839 (normalized ena.tsv), and
GSE275228_rawStarCounts.csv.gz.

Raw third-party XML/SOFT/TSV/GZ files remain strictly inside gitignored
``artifacts/`` and are never redistributed in Git.
"""
from __future__ import annotations

import csv
import gzip
import io
import math
from collections import defaultdict
from pathlib import Path, PurePosixPath
from statistics import mean
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "cohen-2024-extend-brain-rnaseq-2026-12-08", "PMC11582712.efetch.xml")
)
SOURCE_SHA256 = "4d0918cd5b03d03b1c39562e403102fb026551b4302fbf55fd5c3da6aa0500ed"
SOURCE_BYTES = 152_564
MAX_XML_BYTES = 2_000_000

SOFT_PATH = str(PurePosixPath("artifacts", "cohen-2024-extend-brain-rnaseq-2026-12-08", "family.soft"))
SOFT_SHA256 = "6cc5808a58d80e0e0d73fb0987643cb5b86d92018052adea5d280db408ba0ccb"
SOFT_BYTES = 155_313

ENA_PATH = str(PurePosixPath("artifacts", "cohen-2024-extend-brain-rnaseq-2026-12-08", "ena.tsv"))
ENA_SHA256 = "fcce305a8f5f62e184b6ba493e81cb192bd439b111e254ff436f0aada04b4bdb"
ENA_BYTES = 11_037

COUNTS_PATH = str(
    PurePosixPath("artifacts", "cohen-2024-extend-brain-rnaseq-2026-12-08", "GSE275228_rawStarCounts.csv.gz")
)
COUNTS_SHA256 = "5d83331eb23ee9f0947103ac6012e31099f62040c6e7a65025ed4d830fcdb1f8"
COUNTS_BYTES = 1_259_511

ARTICLE_URL = "https://doi.org/10.1038/s41598-024-79095-7"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC11582712&retmode=xml"
LICENSE_NOTE = (
    "CC BY-NC-ND 4.0 article; raw XML and optional GEO/ENA counts verified locally without Git redistribution"
)

LIMITS = [
    "Small-n CHOP EXTEND ovine brain bulk RNA-seq cohort (n = 5 EXTEND vs n = 2 Late pre-term 127 dGA controls and n = 2 early 106-107 dGA Preterm controls); endpoint necropsy tissue only, no postnatal survival or functional neurodevelopment.",
    "Severe sex confounding: 4/5 EXTEND lambs are Female whereas 0/2 Late pre-term controls are Female (2/2 Male; early controls 1/2 Female).",
    "2/5 (40%) EXTEND lambs experienced severe adverse events or unmodeled co-interventions per Table 1 footnotes: 2798L1 died at day 16 of Bacillus sepsis in biobag fluid; 0270L1 underwent a 2x sildenafil dose-finding study, cord bleed requiring transfusion, and fatal transfusion reaction at day 20.",
    "Cannulation weights span 1.80x (1.32-2.38 kg) across 105-110 dGA EXTEND lambs while control weights are NA; cerebellum early control collapses to n = 1 after low-read-count QC exclusion of #2933 (H4).",
    "Within basal ganglia, Table 2 reports 65 DEGs (41 down, 24 up) for EXTEND vs Late pre-term controls versus 0 DEGs against early Pre-term controls; optional GSE275228 count audit shows Lamb A (mean L1 distance early 0.388759 vs late 0.391086, 2/4 pairs favoring late) is a near-tie slightly closer to early controls.",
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


def _audit_geo_ena_counts(soft_path: Path, ena_path: Path, counts_path: Path) -> dict:
    soft_raw = _read_pinned_file(
        soft_path, label="Cohen 2024 GSE275228 family.soft",
        expected_bytes=SOFT_BYTES, expected_sha256=SOFT_SHA256, limit=2_000_000,
    )
    ena_raw = _read_pinned_file(
        ena_path, label="Cohen 2024 PRJNA1149839 ena.tsv",
        expected_bytes=ENA_BYTES, expected_sha256=ENA_SHA256, limit=1_000_000,
    )
    counts_raw = _read_pinned_file(
        counts_path, label="Cohen 2024 GSE275228_rawStarCounts.csv.gz",
        expected_bytes=COUNTS_BYTES, expected_sha256=COUNTS_SHA256, limit=5_000_000,
    )

    by_gsm: dict[str, dict] = {}
    current_gsm: str | None = None
    for line in soft_raw.decode("utf-8").splitlines():
        if line.startswith("^SAMPLE = "):
            current_gsm = line.split(" = ", 1)[1]
            by_gsm[current_gsm] = {"gsm": current_gsm}
        elif current_gsm is not None and line.startswith("!Sample_title = "):
            by_gsm[current_gsm]["column"] = line.rsplit(", ", 1)[1]
        elif current_gsm is not None and line.startswith("!Sample_characteristics_ch1 = "):
            k, v = line.split(" = ", 1)[1].split(": ", 1)
            by_gsm[current_gsm][k] = v

    runs = list(csv.DictReader(ena_raw.decode("utf-8").splitlines(), delimiter="\t"))
    aliases = [r["sample_alias"] for r in runs]
    if len(aliases) != 36 or len(set(aliases)) != 36 or set(aliases) != set(by_gsm):
        raise InputError("GEO GSE275228 and ENA PRJNA1149839 do not link 1-to-1 across 36 preparations")
    for row in runs:
        by_gsm[row["sample_alias"]].update(run=row["run_accession"], biosample=row["sample_accession"])

    meta = sorted(by_gsm.values(), key=lambda r: r["column"])
    with gzip.open(io.BytesIO(counts_raw), "rt", encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        cols = next(reader)[1:]
        if len(cols) != 36 or sorted(cols) != [s["column"] for s in meta]:
            raise InputError("STAR count columns do not match the 36 GEO/ENA preparations")
        idx = {c: i for i, c in enumerate(cols)}
        genes: set[str] = set()
        counts: list[list[int]] = []
        for gene, *values in reader:
            row_vals = [int(v) for v in values]
            if gene in genes or len(row_vals) != 36 or min(row_vals) < 0:
                raise InputError(f"Malformed STAR count row: {gene}")
            genes.add(gene)
            counts.append(row_vals)

    totals = [sum(col) for col in zip(*counts)]
    for sample in meta:
        sample["assigned_gene_counts"] = totals[idx[sample["column"]]]
        sample["paper_qc"] = "excluded_low_counts" if sample["column"] == "H4" else "retained"

    min_sample = min(meta, key=lambda s: s["assigned_gene_counts"])
    retained_samples = [s for s in meta if s["paper_qc"] == "retained"]

    # Three balanced brain regions (excluding cerebellum which has only 1 retained early control)
    subset = [s for s in meta if s["tissue"] != "cerebellum"]
    profiles: dict[str, list[float]] = {s["column"]: [] for s in subset}
    for row_vals in counts:
        cpm = {k: row_vals[idx[k]] * 1_000_000.0 / totals[idx[k]] for k in profiles}
        if sum(v >= 1.0 for v in cpm.values()) >= 4:
            for k, v in cpm.items():
                profiles[k].append(math.log2(v + 1.0))

    by_region: dict[str, list[dict]] = defaultdict(list)
    for s in subset:
        by_region[s["tissue"]].append(s)

    anim_dists: dict[str, dict[tuple[str, str], list[float]]] = defaultdict(lambda: defaultdict(list))
    for items in by_region.values():
        for s in items:
            if s["experimental group"] == "Experimental":
                for o in items:
                    if o["experimental group"] != "Experimental":
                        d = mean(abs(a - b) for a, b in zip(profiles[s["column"]], profiles[o["column"]]))
                        anim_dists[s["sheep"]][(o["experimental group"], o["sheep"])].append(d)

    animals = []
    for animal, comps in sorted(anim_dists.items()):
        early_refs = [mean(v) for (g, _), v in comps.items() if g == "Pre-term ctrl"]
        late_refs = [mean(v) for (g, _), v in comps.items() if g == "Late pre-term ctrl"]
        animals.append({
            "animal": animal,
            "regions_compared": 3,
            "mean_distance_early": round(mean(early_refs), 6),
            "mean_distance_late": round(mean(late_refs), 6),
            "reference_pairs_favoring_late_of_four": sum(l < e for l in late_refs for e in early_refs),
        })

    return {
        "status": "verified",
        "geo_sample_count": len(meta),
        "ena_run_count": len(runs),
        "retained_sample_count": len(retained_samples),
        "lowest_count_column": min_sample["column"],
        "lowest_count_gsm": min_sample["gsm"],
        "lowest_count_total": min_sample["assigned_gene_counts"],
        "lowest_count_tissue": min_sample["tissue"],
        "lowest_count_group": min_sample["experimental group"],
        "star_gene_rows": len(genes),
        "cpm_filtered_genes": len(next(iter(profiles.values()))),
        "animals_three_region_distances": animals,
        "lamb_a_tie_check": next(a for a in animals if a["animal"] == "A"),
        "optional_artifact_hashes": {
            "family.soft": {"sha256": SOFT_SHA256, "size_bytes": len(soft_raw)},
            "ena.tsv": {"sha256": ENA_SHA256, "size_bytes": len(ena_raw)},
            "GSE275228_rawStarCounts.csv.gz": {"sha256": COUNTS_SHA256, "size_bytes": len(counts_raw)},
        },
    }


def audit_cohen_source(
    source_xml: Path,
    out_dir: Path,
    *,
    soft_path: Path | None = None,
    ena_path: Path | None = None,
    counts_path: Path | None = None,
) -> dict:
    """Audit pinned PMC11582712 JATS XML (+ optional GSE275228/ENA counts) offline."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    opt_paths = (soft_path, ena_path, counts_path)
    if any(p is not None for p in opt_paths) and not all(p is not None for p in opt_paths):
        raise InputError("Optional GEO/ENA RNA-seq verification requires --soft, --ena, and --counts together")

    raw = _read_pinned_file(
        Path(source_xml),
        label="Cohen 2024 source XML",
        expected_bytes=SOURCE_BYTES,
        expected_sha256=SOURCE_SHA256,
        limit=MAX_XML_BYTES,
    )
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC11582712 XML: {exc}") from None

    tw1 = root.find('.//table-wrap[@id="Tab1"]')
    tw2 = root.find('.//table-wrap[@id="Tab2"]')
    if tw1 is None or tw2 is None:
        raise InputError("Expected Tab1 and Tab2 missing from PMC11582712 XML")

    all_cells: list[dict] = []
    counts_by_table = {}
    parsed_tables = {}
    for tid, tlabel, tw in (("Tab1", "Table 1", tw1), ("Tab2", "Table 2", tw2)):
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
    if (total_thead, total_tbody, total_cells) != (14, 120, 134):
        raise InputError(f"Unexpected PMC11582712 Table 1-2 layout: {(total_thead, total_tbody, total_cells)}")

    # Parse Table 1 animal rows (carry forward merged rowspan Category column)
    t1_animals = []
    current_category = ""
    for r_idx, row in enumerate(parsed_tables["Tab1"][1], start=1):
        if len(row) == 9:
            current_category = row[0]
            rest = row[1:]
        elif len(row) == 8:
            rest = row
        else:
            raise InputError(f"Unexpected Table 1 row {r_idx} column count: {len(row)}")
        t1_animals.append({
            "row_index": r_idx,
            "category": current_category,
            "animal_id": rest[0],
            "surgery_date": rest[1],
            "breed": rest[2],
            "sex": rest[3],
            "ega_cannulation": rest[4],
            "weight_cannulation_kg": rest[5],
            "duration_extend_days": rest[6],
            "ega_necropsy_days": int(rest[7]),
        })

    extend_animals = [a for a in t1_animals if a["category"] == "EXTEND"]
    late_controls = [a for a in t1_animals if a["category"] == "Late pre-term control"]
    early_controls = [a for a in t1_animals if a["category"] == "Preterm control"]

    extend_female = sum(a["sex"] == "F" for a in extend_animals)
    late_female = sum(a["sex"] == "F" for a in late_controls)
    early_female = sum(a["sex"] == "F" for a in early_controls)

    extend_weights = [float(a["weight_cannulation_kg"]) for a in extend_animals]
    weight_min, weight_max = min(extend_weights), max(extend_weights)
    weight_span_ratio = round(weight_max / weight_min, 4)

    t1_foot = _text(tw1.find("table-wrap-foot"))
    sepsis_lamb = next((a for a in extend_animals if a["duration_extend_days"].endswith("a")), None)
    sildenafil_lamb = next((a for a in extend_animals if a["duration_extend_days"].endswith("b")), None)
    if sepsis_lamb is None or sildenafil_lamb is None:
        raise InputError("Expected Table 1 footnoted adverse-event lambs (16a, 20b) missing")
    adverse_events_n = 2
    adverse_events_pct = round(100.0 * adverse_events_n / len(extend_animals), 2)

    # Parse Table 2 DEG rows (carry forward merged rowspan Section column)
    t2_rows = []
    current_sec = ""
    for r_idx, row in enumerate(parsed_tables["Tab2"][1], start=1):
        if len(row) == 5:
            current_sec = row[0]
            rest = row[1:]
        elif len(row) == 4:
            rest = row
        else:
            raise InputError(f"Unexpected Table 2 row {r_idx} column count: {len(row)}")
        down = int(rest[1].replace(",", ""))
        up = int(rest[2].replace(",", ""))
        notsig = int(rest[3].replace(",", ""))
        t2_rows.append({
            "row_index": r_idx,
            "section": current_sec,
            "comparison": rest[0],
            "down": down,
            "up": up,
            "notsig": notsig,
            "row_sum": down + up + notsig,
            "total_degs": down + up,
        })

    rows_summing_16332 = sum(r["row_sum"] == 16_332 for r in t2_rows)
    bg_vs_late = next(
        r for r in t2_rows
        if r["section"] == "Within basal ganglia" and "Late" in r["comparison"]
    )
    bg_vs_early = next(
        r for r in t2_rows
        if r["section"] == "Within basal ganglia" and "Late" not in r["comparison"]
    )
    all_vs_late = next(
        r for r in t2_rows
        if r["section"] == "All brain sections" and "Late" in r["comparison"]
    )

    full_text = _text(root)
    h4_xml_exclusion_present = (
        "preterm cerebellum sample from #2933 was excluded from analysis due to a low number of read counts"
        in full_text
    )

    geo_ena_result = (
        _audit_geo_ena_counts(Path(soft_path), Path(ena_path), Path(counts_path))
        if soft_path is not None
        else {"status": "not_supplied"}
    )

    forensic_checks = [
        {
            "check_id": "sex_confounding_extend_vs_late_controls",
            "status": "confounded",
            "detail": (
                f"EXTEND is {extend_female}/{len(extend_animals)} Female ({100*extend_female/len(extend_animals):.0f}%), "
                f"whereas Late pre-term 127 dGA controls are {late_female}/{len(late_controls)} Female (2/2 Male) "
                f"and early 106-107 dGA Preterm controls are {early_female}/{len(early_controls)} Female."
            ),
        },
        {
            "check_id": "extend_40pct_severe_adverse_events_and_sildenafil_cointervention",
            "status": "adverse_cointervention_in_40pct",
            "detail": (
                f"{adverse_events_n}/{len(extend_animals)} ({adverse_events_pct:.0f}%) EXTEND lambs had fatal adverse events "
                f"or unmodeled interventions in Table 1 footnotes: {sepsis_lamb['animal_id']} ({sepsis_lamb['duration_extend_days']} d, "
                f"Bacillus biobag sepsis death) and {sildenafil_lamb['animal_id']} ({sildenafil_lamb['duration_extend_days']} d, "
                f"uncontrolled 2x sildenafil dose-finding study, cord bleed, and fatal transfusion reaction)."
            ),
        },
        {
            "check_id": "cannulation_weight_1p80x_span_and_missing_control_weights",
            "status": "heterogeneous_weights",
            "detail": (
                f"EXTEND cannulation weights span {weight_min:.2f}-{weight_max:.2f} kg ({weight_span_ratio:.2f}x) "
                f"across 105-110 dGA; all {len(late_controls) + len(early_controls)} control lambs record 'NA' for weight."
            ),
        },
        {
            "check_id": "table2_exact_16332_gene_sums_and_basal_ganglia_inversion",
            "status": "verified_with_basal_ganglia_divergence",
            "detail": (
                f"{rows_summing_16332}/{len(t2_rows)} Table 2 rows sum exactly to 16,332 genes. "
                f"All-sections EXTEND vs Late shows {all_vs_late['total_degs']} DEGs ({all_vs_late['down']} down, {all_vs_late['up']} up), "
                f"and Within basal ganglia shows {bg_vs_late['total_degs']} DEGs ({bg_vs_late['down']} down, {bg_vs_late['up']} up) "
                f"vs Late pre-term controls versus {bg_vs_early['total_degs']} DEGs vs early Pre-term controls."
            ),
        },
        {
            "check_id": "preterm_control_2933_h4_cerebellum_qc_exclusion",
            "status": "verified_n1_cerebellum_early_control",
            "detail": (
                f"XML explicitly reports exclusion of #2933 preterm control cerebellum due to low read counts "
                f"(present={h4_xml_exclusion_present}), leaving 35/36 retained preparations and n = 1 early control in cerebellum."
            ),
        },
    ]
    if geo_ena_result["status"] == "verified":
        lamb_a = geo_ena_result["lamb_a_tie_check"]
        forensic_checks.append({
            "check_id": "geo_ena_36_to_35_linkage_and_lamb_a_distance_tie",
            "status": "verified_from_raw_counts",
            "detail": (
                f"Exact 1-to-1 GEO<->ENA linkage across {geo_ena_result['geo_sample_count']} preparations "
                f"({geo_ena_result['retained_sample_count']} retained after {geo_ena_result['lowest_count_column']} "
                f"[{geo_ena_result['lowest_count_gsm']}, {geo_ena_result['lowest_count_total']:,} counts] exclusion); "
                f"across {geo_ena_result['cpm_filtered_genes']:,} CPM-filtered genes in 3 balanced regions, Lamb A has "
                f"mean distance early={lamb_a['mean_distance_early']:.6f} vs late={lamb_a['mean_distance_late']:.6f} "
                f"({lamb_a['reference_pairs_favoring_late_of_four']}/4 pairs favoring late)."
            ),
        })

    art_id = "cohen2024-pmc11582712-efetch-xml"
    base_src = {
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-08",
    }

    observations = []
    for a in t1_animals:
        aid = a["animal_id"]
        aid_slug = aid.lower()
        model_kind = "other" if a["category"] == "EXTEND" else "intact_organism"
        observations.append({
            "schema_version": 1,
            "record_id": f"cohen2024.lamb.{aid_slug}.ega_necropsy",
            "evidence_status": "measured",
            "species": "ovine",
            "stage_track": "partial_fetal_support",
            "developmental_interval": {
                "label": f"{a['category']} necropsy at {a['ega_necropsy_days']} dGA",
                "time_unit": "days_gestation",
                "start": float(a["ega_cannulation"]) if a["ega_cannulation"] != "NA" else float(a["ega_necropsy_days"]),
                "end": float(a["ega_necropsy_days"]),
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": model_kind,
                "label": f"Suffolk fetal sheep ({a['category']}, sex={a['sex']})",
                "laboratory_id": "Duke University / Children's Hospital of Philadelphia (CHOP) EXTEND",
            },
            "assay": {
                "name": "Cohen 2024 Table 1 animal metadata & brain RNA-seq necropsy cohort",
                "endpoint": "estimated_gestational_age_at_necropsy",
                "unit": "days",
                "measurement_role": "other",
            },
            "independent_unit": {
                "kind": "fetus",
                "id": f"cohen2024:{aid}",
                "parent_id": None,
                "hierarchy_note": f"Individual Suffolk fetal lamb #{aid} ({a['category']}, sex={a['sex']}).",
            },
            "observation": {
                "value": float(a["ega_necropsy_days"]),
                "measurement_time": float(a["ega_necropsy_days"]),
                "measurement_time_unit": "days_gestation",
                "comparator_id": None,
                "replicate_role": "independent",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": f"Table 1, row {a['row_index']} ({aid})",
            "limitations": [
                "Endpoint necropsy brain RNA-seq only; no postnatal survival or functional assessment."
            ],
        })
        if a["weight_cannulation_kg"] != "NA":
            observations.append({
                "schema_version": 1,
                "record_id": f"cohen2024.lamb.{aid_slug}.weight_cannulation",
                "evidence_status": "measured",
                "species": "ovine",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": f"EXTEND cannulation at {a['ega_cannulation']} dGA",
                    "time_unit": "days_gestation",
                    "start": float(a["ega_cannulation"]),
                    "end": float(a["ega_necropsy_days"]),
                    "stage_source_artifact_id": art_id,
                },
                "model_system": {
                    "kind": "other",
                    "label": f"Suffolk fetal sheep (EXTEND, sex={a['sex']})",
                    "laboratory_id": "Duke University / Children's Hospital of Philadelphia (CHOP) EXTEND",
                },
                "assay": {
                    "name": "Cohen 2024 Table 1 cannulation weight",
                    "endpoint": "weight_at_cannulation",
                    "unit": "kg",
                    "measurement_role": "morphology",
                },
                "independent_unit": {
                    "kind": "fetus",
                    "id": f"cohen2024:{aid}",
                    "parent_id": None,
                    "hierarchy_note": f"Individual EXTEND lamb #{aid} (duration={a['duration_extend_days']} d).",
                },
                "observation": {
                    "value": float(a["weight_cannulation_kg"]),
                    "measurement_time": float(a["ega_cannulation"]),
                    "measurement_time_unit": "days_gestation",
                    "comparator_id": None,
                    "replicate_role": "independent",
                },
                "source": {"artifact_id": art_id, **base_src},
                "source_locator": f"Table 1, row {a['row_index']} ({aid})",
                "limitations": [
                    "Weight spans 1.80x across 5 EXTEND lambs; control lamb weights are NA."
                ],
            })

    cohort_coverage = [
        {
            "coverage_id": "cohen2024.cov.extend_adverse_events_5",
            "source_artifact_id": art_id,
            "reported_group_label": "EXTEND fetal lambs analyzed in Table 1",
            "group_label_status": "reported",
            "counted_entity_kind": "fetus",
            "counted_entity_label": "EXTEND Suffolk fetal lambs",
            "endpoint_label": "Uncomplicated completion vs footnote-documented severe adverse event / co-intervention",
            "population_frame": "5 EXTEND lambs listed in Table 1 (pre-selection total enrolled cohort undisclosed).",
            "measurement_window": "16-22 days EXTEND support (105-128 dGA)",
            "cohort_window_status": "unresolved",
            "denominator": {
                "value": len(extend_animals),
                "value_status": "reported",
                "reported_label": "5 EXTEND lambs in Table 1",
                "source_locator": "Table 1",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "3/5 lambs completed without footnote-documented fatal adverse events; 2/5 (2798L1 sepsis, 0270L1 sildenafil + cord bleed + transfusion reaction) died of severe events.",
            "selection_definition_source_locator": "Table 1 & footnotes a, b",
            "selection_statements": [
                {
                    "text": t1_foot,
                    "source_locator": "Table 1 footnote",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 3,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "3 EXTEND lambs without Table 1 adverse-event footnotes (5016L1, 0319L1, 3596L1)",
                    "source_locator": "Table 1",
                },
                {
                    "category": "other",
                    "value": 2,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "2 EXTEND lambs with fatal sepsis (2798L1) or sildenafil/bleed/transfusion reaction (0270L1)",
                    "source_locator": "Table 1 footnotes a, b",
                },
            ],
        },
        {
            "coverage_id": "cohen2024.cov.rnaseq_preparations_36_to_35",
            "source_artifact_id": art_id,
            "reported_group_label": "Brain-region RNA-seq preparations across 9 lambs x 4 regions",
            "group_label_status": "reported",
            "counted_entity_kind": "other",
            "counted_entity_label": "brain-region RNA-seq preparations",
            "endpoint_label": "RNA-seq QC retention",
            "population_frame": "36 tissue samples (9 lambs x 4 brain sections: basal ganglia, cerebellum, hippocampus, motor cortex).",
            "measurement_window": "Necropsy bulk RNA-seq (106-128 dGA)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 36,
                "value_status": "reported",
                "reported_label": "36 tissue preparations (9 lambs x 4 brain sections)",
                "source_locator": "Table 1 & Results (Transcriptome analysis)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "1 preterm control cerebellum sample (#2933 / H4) excluded for low read counts; 35 retained.",
            "selection_definition_source_locator": "Results (Transcriptome analysis)",
            "selection_statements": [
                {
                    "text": "One sample, a control preterm cerebellum sample from #2933 was excluded from analysis due to a low number of read counts (QC criteria).",
                    "source_locator": "Results",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 35,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "35 retained brain-region RNA-seq preparations",
                    "source_locator": "Results",
                },
                {
                    "category": "excluded",
                    "value": 1,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "1 excluded preterm control cerebellum sample (#2933 / H4)",
                    "source_locator": "Results",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "cohen-2024-extend-brain-rnaseq-candidate",
        "title": "Cohen et al. (2024, PMC11582712) CHOP EXTEND preterm lamb brain RNA-seq forensic audit candidate",
        "source_revision": {
            "revision_id": "cohen-2024-pmc11582712-audit-2026-12-08",
            "citation": (
                "Cohen JL, De Bie F, Viaene AN, O'Grady N, Rentas S, Coons B, Moon JK, Monson EE, "
                "Myers RA, Kalish JM, Flake AW. Extrauterine support of pre-term lambs achieves similar "
                "transcriptomic profiling to late pre-term lamb brains. Scientific Reports. 2024;14:28922. "
                "DOI 10.1038/s41598-024-79095-7; PMID 39572605; PMC11582712."
            ),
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
                    "species": "ovine",
                    "stage_tracks": ["partial_fetal_support"],
                    "time_unit": "days_gestation",
                    "start": 105.0,
                    "end": 128.0,
                    "source_locator": "Table 1 (105-110 dGA cannulation; 106-128 dGA necropsy)",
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
        "source_id": "cohen_2024_pmc11582712",
        "doi": "10.1038/s41598-024-79095-7",
        "pmid": "39572605",
        "pmcid": "PMC11582712",
        "license": LICENSE_NOTE,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {**counts_by_table, "thead_total": total_thead, "tbody_total": total_tbody, "total": total_cells},
        "recomputed_checks": {
            "extend_n": len(extend_animals),
            "late_control_n": len(late_controls),
            "early_control_n": len(early_controls),
            "extend_female_n": extend_female,
            "late_control_female_n": late_female,
            "early_control_female_n": early_female,
            "extend_adverse_events_n": adverse_events_n,
            "extend_adverse_events_pct": adverse_events_pct,
            "sepsis_animal_id": sepsis_lamb["animal_id"],
            "sildenafil_animal_id": sildenafil_lamb["animal_id"],
            "extend_weight_min_kg": weight_min,
            "extend_weight_max_kg": weight_max,
            "extend_weight_span_ratio": weight_span_ratio,
            "table2_rows_total": len(t2_rows),
            "table2_rows_summing_16332": rows_summing_16332,
            "basal_ganglia_degs_vs_late": bg_vs_late["total_degs"],
            "basal_ganglia_degs_vs_early": bg_vs_early["total_degs"],
            "all_sections_degs_vs_late": all_vs_late["total_degs"],
            "h4_xml_exclusion_present": h4_xml_exclusion_present,
            "geo_ena_counts_audit": geo_ena_result,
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
        "# Cohen et al. (2024, PMC11582712) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY-NC-ND 4.0 XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal Table 1–2 cells** ({total_tbody} tbody + {total_thead} thead), "
        f"{len(observations)} individual lamb observations, and {len(cohort_coverage)} `cohort_coverage` frames.",
        f"Optional GEO/ENA/STAR raw counts audit status: `{geo_ena_result['status']}`.",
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
        "n_reported_unit_ids": len(t1_animals),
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
            "optional_geo_ena_counts": geo_ena_result["status"],
        }),
        "candidate_observations.json": json_bytes(dataset),
        "tables_all_cells.csv": csv_bytes(list(all_cells[0]), all_cells),
        "cohen_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-cohen-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned PMC11582712 JATS XML (and optional GSE275228/PRJNA1149839 files; not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
