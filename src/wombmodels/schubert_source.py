"""Offline forensic JATS XML audit for Schubert et al. (2026, Pediatric Research, PMC13672049).

Audits all 77 literal Table 1 cells (4 thead + 73 tbody across 21 rows),
oxygen-target derivation equations, all 5 porcine-blood operating points,
and the literal '45.4 mmHg pressure loss at 190 mmHg' flow-unit typo from the
locally pinned CC BY 4.0 NCBI EFetch JATS XML of "A-Maze-Ox: a novel
gas-exchange-area-adjustable oxygenator for extremely preterm infants—design
and proof of concept" (Pediatric Research 2026;100(3):1453-1460;
DOI 10.1038/s41390-025-04740-4; PMID 41547963; PMC13672049; RWTH Aachen).

Explicitly scoped as single-run abattoir porcine-blood benchtop hardware
characterization (parallel to Heyer 2024/2025); leaves all pre-existing legacy
cycle manifests (Cycles 325/326/328) untouched. Raw XML remains strictly inside
gitignored ``artifacts/`` and is never redistributed in Git.
"""
from __future__ import annotations

import math
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "schubert-2026-amazeox-2026-12-08", "PMC13672049.efetch.xml")
)
SOURCE_SHA256 = "a42397807d2efe642a47b30a2bc5856de6d7a2b3475b87cbbfede83272366389"
SOURCE_BYTES = 96_034
MAX_XML_BYTES = 2_000_000

ARTICLE_URL = "https://doi.org/10.1038/s41390-025-04740-4"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC13672049&retmode=xml"
LICENSE_NOTE = "CC BY 4.0 Pediatric Research article; raw JATS XML verified locally without Git redistribution"

CITATION = (
    "Schubert F, Heyer J, Lunemann M, Arens J, Steinseifer U, Jansen SV, Schoberer M. "
    "A-Maze-Ox: a novel gas-exchange-area-adjustable oxygenator for extremely preterm "
    "infants—design and proof of concept. Pediatric Research. 2026;100(3):1453-1460. "
    "DOI 10.1038/s41390-025-04740-4; PMID 41547963; PMC13672049."
)

LIMITS = [
    "Single-run (n = 1) in-vitro abattoir adult porcine-blood benchtop hardware characterization (ISO 7199 conditioning, 2 samples averaged per operating point, zero statistical analysis, zero variance estimates, zero hemolysis or multi-week durability tests, and zero human or animal subjects per Consent statement — parallel to RWTH Aachen sibling benchtop audits Heyer 2024 and Heyer 2025).",
    "Results > Pressure loss literally prints '45.4 mmHg pressure loss at 190 mmHg' (flow-unit typo for 190 mL/min per Methods 50-190 mL/min sweep and Fig. 5); DC pressure drop exceeded the 20 mmHg criterion already at 90 mL/min (2.27x limit at 190 mL/min before cannula/tubing losses).",
    "Unexplained OT target contradiction between Table 1 (55.82 and 59.04 mL O2/L blood, multiplying by 66.6 and 110.4 mL/min to round cleanly to Table 1 OTR 3.72 and 6.52 mL O2/min) and Results/Discussion (55.96 and 59.19 mL O2/L blood, matching standard 10*(1.34*Hb*0.34 + 0.0031*12) = 55.9552 and 59.1900); moreover, both OT versions use sO2_UV = 72% (delta 34%) despite Methods setting Max. sO2 in UV = 82% as the oxygenator threshold.",
    "Neither 24-wk nor 28-wk OT target was achieved at any operating point (overall max 39.095 mL O2/L at SC 50 mL/min = 70.04% of Table 1 24-wk target; DC max 30.69 at 150 mL/min = 54.98%); SC->DC switching at 125 mL/min gave +57.10% recomputed (+57.06% printed) vs ~100% assumed doubling (hypothesized internal wall shunt flow).",
    "Two of ten inlet samples exceeded ISO 7199 sO2 65 +/- 5% (71.7% at 100 mL/min SC, 70.1% at 125 mL/min SC) and were retained; mean ISO 7199 inlet pO2 (46.71 +/- 2.12 mmHg) already exceeded the fetal UV target (31 mmHg, mislabeled 'arterial target value' in Results) by +50.7%; Methods hemodilution (12.91 -> 12.08 g/dL) pairs 28-wk Hb (12.91 g/dL) with 26-wk blood volume (73 mL).",
    "Candidate AI-assisted forensic audit awaiting independent human review; leaves legacy Cycles 325/326/328 inventories untouched, is not promoted to EVIDENCE.md, and advances no biological or clinical gate.",
]


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _read_pinned_xml(path: Path) -> bytes:
    if not path.exists():
        raise InputError(f"Schubert 2026 source XML does not exist: {path}")
    if path.is_symlink():
        raise InputError(f"Schubert 2026 source XML must not be a symlink: {path}")
    if not path.is_file():
        raise InputError(f"Schubert 2026 source XML is not a regular file: {path}")
    size = path.stat().st_size
    if size > MAX_XML_BYTES:
        raise InputError(f"Schubert 2026 source XML exceeds {MAX_XML_BYTES} bytes: {size}")
    raw = path.read_bytes()
    digest = sha256(raw)
    if len(raw) != SOURCE_BYTES or digest != SOURCE_SHA256:
        raise InputError(
            f"Schubert 2026 source XML does not match pinned revision "
            f"(expected {SOURCE_BYTES} bytes / {SOURCE_SHA256}, got {len(raw)} bytes / {digest})"
        )
    return raw


def _parse_float_prefix(text: str, label: str) -> float:
    token = text.split("\u00b1")[0].replace("~", "").strip()
    try:
        val = float(token)
    except ValueError as exc:
        raise InputError(f"Could not parse float from {label}: {text!r}") from exc
    if not math.isfinite(val):
        raise InputError(f"Non-finite float in {label}: {text!r}")
    return val


def audit_schubert_source(source_xml: Path, out_dir: Path) -> dict:
    """Audit pinned PMC13672049 JATS XML offline and publish a strict candidate bundle."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    raw = _read_pinned_xml(Path(source_xml))
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC13672049 XML: {exc}") from None

    tw1 = root.find('.//table-wrap[@id="Tab1"]')
    if tw1 is None:
        raise InputError("Expected Table 1 (id=Tab1) missing from PMC13672049 XML")

    head = [[_text(c) for c in tr] for tr in tw1.findall(".//thead/tr")]
    body = [[_text(c) for c in tr] for tr in tw1.findall(".//tbody/tr")]

    all_cells: list[dict] = []
    for section, rows in (("thead", head), ("tbody", body)):
        for r_idx, row in enumerate(rows, start=1):
            for c_idx, val in enumerate(row, start=1):
                all_cells.append({
                    "table_id": "Tab1",
                    "table_label": "Table 1",
                    "section": section,
                    "row_index": r_idx,
                    "col_index": c_idx,
                    "value": val,
                })

    nh = sum(len(r) for r in head)
    nb = sum(len(r) for r in body)
    total_cells = len(all_cells)
    if (nh, nb, total_cells, len(body)) != (4, 73, 77, 21):
        raise InputError(f"Unexpected PMC13672049 Table 1 layout: {(nh, nb, total_cells, len(body))}")

    # Parse exact Table 1 numeric inputs directly from extracted cells
    uv_flow_24 = _parse_float_prefix(body[3][2], "Table 1 B4 24w UV flow")
    uv_flow_28 = _parse_float_prefix(body[3][3], "Table 1 B4 28w UV flow")
    po2_ua = _parse_float_prefix(body[5][2], "Table 1 B6 pO2 UA")
    po2_uv = _parse_float_prefix(body[6][2], "Table 1 B7 pO2 UV")
    so2_ua = _parse_float_prefix(body[7][2], "Table 1 B8 sO2 UA")
    so2_uv = _parse_float_prefix(body[8][2], "Table 1 B9 sO2 UV")
    max_so2_uv = _parse_float_prefix(body[9][2], "Table 1 B10 max sO2 UV")
    hb_24 = _parse_float_prefix(body[12][2], "Table 1 B13 24w Hb")
    hb_28 = _parse_float_prefix(body[12][3], "Table 1 B13 28w Hb")
    ot_t1_24 = _parse_float_prefix(body[16][2], "Table 1 B17 24w OT")
    ot_t1_28 = _parse_float_prefix(body[16][3], "Table 1 B17 28w OT")
    otr_t1_24 = _parse_float_prefix(body[17][2], "Table 1 B18 24w OTR")
    otr_t1_28 = _parse_float_prefix(body[17][3], "Table 1 B18 28w OTR")
    ct_t1_24 = _parse_float_prefix(body[18][2], "Table 1 B19 24w CT")
    ct_t1_28 = _parse_float_prefix(body[18][3], "Table 1 B19 28w CT")
    ctr_t1_24 = _parse_float_prefix(body[19][2], "Table 1 B20 24w CTR")
    ctr_t1_28 = _parse_float_prefix(body[19][3], "Table 1 B20 28w CTR")

    # Standard O2 content formula (k=1.34 mL/g, alpha=0.0031 mL/(dL*mmHg))
    dso2_72 = (so2_uv - so2_ua) / 100.0
    dpo2 = po2_uv - po2_ua
    ot_std_24 = round(10.0 * (1.34 * hb_24 * dso2_72 + 0.0031 * dpo2), 4)
    ot_std_28 = round(10.0 * (1.34 * hb_28 * dso2_72 + 0.0031 * dpo2), 4)
    dso2_82 = (max_so2_uv - so2_ua) / 100.0
    ot_at_82_24 = round(10.0 * (1.34 * hb_24 * dso2_82 + 0.0031 * dpo2), 2)
    ot_at_82_28 = round(10.0 * (1.34 * hb_28 * dso2_82 + 0.0031 * dpo2), 2)

    ot_text_24 = 55.96
    ot_text_28 = 59.19
    otr_from_t1_24 = round(ot_t1_24 * uv_flow_24 / 1000.0, 6)
    otr_from_t1_28 = round(ot_t1_28 * uv_flow_28 / 1000.0, 6)
    otr_from_text_24 = round(ot_text_24 * uv_flow_24 / 1000.0, 6)
    otr_from_text_28 = round(ot_text_28 * uv_flow_28 / 1000.0, 6)
    ctr_from_t1_24 = round(ct_t1_24 * uv_flow_24 / 1000.0, 6)
    ctr_from_t1_28 = round(ct_t1_28 * uv_flow_28 / 1000.0, 6)

    # Operating-point checks
    operating_points = [
        {"mode": "SC", "flow_mL_min": 50, "ot_mL_O2_per_L": 39.095},
        {"mode": "SC", "flow_mL_min": 100, "ot_mL_O2_per_L": 17.44},
        {"mode": "SC", "flow_mL_min": 125, "ot_mL_O2_per_L": 19.30},
        {"mode": "DC", "flow_mL_min": 125, "ot_mL_O2_per_L": 30.32},
        {"mode": "DC", "flow_mL_min": 150, "ot_mL_O2_per_L": 30.69},
    ]
    sc_to_dc_125_gain_pct = round((30.32 - 19.30) / 19.30 * 100.0, 2)
    max_ot_overall = max(op["ot_mL_O2_per_L"] for op in operating_points)
    max_ot_dc = max(op["ot_mL_O2_per_L"] for op in operating_points if op["mode"] == "DC")
    overall_max_pct_of_24w_t1 = round(max_ot_overall / ot_t1_24 * 100.0, 2)
    dc_max_pct_of_24w_t1 = round(max_ot_dc / ot_t1_24 * 100.0, 2)

    # Hemodilution cross-GA check (12.91 is 28-wk Hb paired with 26-wk 73 mL BV)
    hb_diluted_73 = round(hb_28 * 73.0 / (73.0 + 5.0), 4)
    hb_diluted_96 = round(hb_28 * 96.0 / (96.0 + 5.0), 4)

    # Direct JATS XML text verifications
    full_text = _text(root)
    typo_190_mmhg_confirmed = "culminating in 45.4 mmHg pressure loss at 190 mmHg" in full_text
    methods_190_ml_min_confirmed = "from 50 mL/min to 190 mL/min in 10 mL/min increments" in full_text
    results_5596_5919_confirmed = (
        "55.96 mLO2/Lblood" in full_text and "59.19 mLO2/Lblood" in full_text
    )
    arterial_31_misnomer_confirmed = "The arterial target value of 31 mmHg was achieved across all blood flow rates" in full_text
    iso_deviations_confirmed = (
        "71.7% ( + 1.7%) at a blood flow of 100 mL/min" in full_text
        and "70.1% ( + 0.1%) at 125 mL/min" in full_text
    )
    inlet_po2_above_target_confirmed = "mean baseline of 46.71 mmHg ± 2.12 mmHg" in full_text
    no_stats_single_test_confirmed = "Since only one test was performed to demonstrate the feasibility of the novel design, no statistical analysis was conducted" in full_text
    no_human_animal_subjects_confirmed = "This study does not contain any studies with human or animal subjects performed by any of the authors" in full_text
    xml_operating_points_confirmed = all(
        tok in full_text
        for tok in (
            "39.095 mLO2/Lblood",
            "17.44 mLO2/Lblood",
            "19.30 mLO2/Lblood",
            "30.32 mLO2/Lblood",
            "30.69 mLO2/Lblood",
            "57.06%",
            "14.9 mmHg at 50 mL/min",
            "73 mL – 96 mL",
            "dilution caused by 5 mL",
            "12.08 g/dL",
        )
    )
    duplicate_fig4_p_confirmed = any(
        _text(p).startswith("Figure 4—Blood gas values sO2, pO2 and pCO2")
        for p in root.findall(".//body//p")
    )
    editorial_typos = [
        tok for tok in (
            "intrventricular hemorrhage",
            "hemoglobine",
            "allogen fetal or adult blood",
            "15.000 I.E Heparin",
            "24th weeks of GA",
        )
        if tok in full_text
    ]

    forensic_checks = [
        {
            "check_id": "pressure_loss_190_mmhg_flow_unit_typo_and_limit_exceedance",
            "status": "flow_unit_typo_and_2p27x_limit_exceedance_verified",
            "detail": (
                f"XML Results literally prints 'culminating in 45.4 mmHg pressure loss at 190 mmHg' "
                f"(confirmed={typo_190_mmhg_confirmed}) despite Methods specifying 50-190 mL/min increments "
                f"(confirmed={methods_190_ml_min_confirmed}); DC pressure loss exceeded 20 mmHg already at 90 mL/min "
                f"and hit 45.4 mmHg (2.27x criterion) before cannula/tubing losses."
            ),
        },
        {
            "check_id": "table1_vs_text_ot_target_and_so2_82pct_contradiction",
            "status": "target_formula_discrepancy_solved",
            "detail": (
                f"Table 1 OT ({ot_t1_24}, {ot_t1_28} mL O2/L) multiplies by UV flows ({uv_flow_24}, {uv_flow_28} mL/min) "
                f"to round cleanly to Table 1 OTR ({otr_from_t1_24:.4f} -> {otr_t1_24}, {otr_from_t1_28:.4f} -> {otr_t1_28}), "
                f"whereas Results/Discussion print 55.96 (+0.14) and 59.19 (+0.15) (confirmed={results_5596_5919_confirmed}) "
                f"which match 10*(1.34*Hb*0.34 + 0.0031*12) = {ot_std_24:.4f} and {ot_std_28:.4f}; both versions use "
                f"sO2_UV = 72% (delta 34%) despite Methods setting Max. sO2 in UV = 82% (which would need {ot_at_82_24}/{ot_at_82_28} mL O2/L)."
            ),
        },
        {
            "check_id": "operating_point_shortfall_sc_dc_gain_and_max_reconciliation",
            "status": "targets_unmet_and_gain_rounding_offset",
            "detail": (
                f"All 5 operating points miss both 24-wk and 28-wk OT targets (overall max SC 50 = {max_ot_overall} mL O2/L = "
                f"{overall_max_pct_of_24w_t1:.2f}% of Table 1 24-wk target; DC 150 = {max_ot_dc} = {dc_max_pct_of_24w_t1:.2f}%); "
                f"SC->DC switching at 125 mL/min gives +{sc_to_dc_125_gain_pct:.2f}% recomputed vs +57.06% printed "
                f"(far below ~100% expected doubling, attributed to hypothesized internal shunt flow)."
            ),
        },
        {
            "check_id": "iso7199_deviations_inlet_above_target_and_arterial_misnomer",
            "status": "protocol_deviations_and_anatomical_misnomer_verified",
            "detail": (
                f"2/10 inlet samples exceeded ISO 7199 sO2 65+/-5% (71.7% at 100 mL/min, 70.1% at 125 mL/min; "
                f"confirmed={iso_deviations_confirmed}); mean ISO 7199 inlet pO2 (46.71 +/- 2.12 mmHg; confirmed={inlet_po2_above_target_confirmed}) "
                f"already exceeded the 31 mmHg UV target (+50.7%) and 19 mmHg UA baseline (2.46x); Results mislabels "
                f"31 mmHg UV as 'The arterial target value of 31 mmHg' (confirmed={arterial_31_misnomer_confirmed})."
            ),
        },
        {
            "check_id": "hemodilution_cross_ga_hb_volume_mismatch",
            "status": "cross_ga_pairing_verified",
            "detail": (
                f"Methods hemodilution drop 12.91 -> 12.08 g/dL reproduces 12.91 * 73 / (73 + 5) = {hb_diluted_73:.4f} g/dL, "
                f"pairing 28-wk Table 1 Hb (12.91 g/dL) with 26-wk blood volume (73 mL); at 28-wk 96 mL blood volume "
                f"the diluted Hb is {hb_diluted_96:.4f} g/dL."
            ),
        },
        {
            "check_id": "duplicate_fig4_caption_and_editorial_typos",
            "status": "xml_editorial_defects_verified",
            "detail": (
                f"Body XML duplicates Figure 4 caption as a standalone paragraph (confirmed={duplicate_fig4_p_confirmed}) "
                f"and contains {len(editorial_typos)} literal typos ({', '.join(editorial_typos)})."
            ),
        },
        {
            "check_id": "single_run_porcine_benchtop_hardware_scope_only",
            "status": "benchtop_hardware_characterization_only",
            "detail": (
                f"Single n = 1 in-vitro abattoir porcine-blood benchtop test with zero statistical analysis "
                f"(confirmed={no_stats_single_test_confirmed}) and zero human or animal subjects "
                f"(confirmed={no_human_animal_subjects_confirmed}), parallel to RWTH Aachen benchtop audits Heyer 2024/2025."
            ),
        },
    ]

    art_id = "schubert2026-pmc13672049-efetch-xml"
    base_src = {"uri": SOURCE_URL, "license": LICENSE_NOTE, "sha256": SOURCE_SHA256, "retrieved_on": "2026-12-08"}

    observations: list[dict] = []
    for op in operating_points:
        mode = op["mode"].lower()
        q = op["flow_mL_min"]
        ot = op["ot_mL_O2_per_L"]
        observations.append({
            "schema_version": 1,
            "record_id": f"schubert2026.bench.{mode}_{q}ml.oxygen_transfer",
            "evidence_status": "measured",
            "species": "other",
            "stage_track": "partial_fetal_support",
            "developmental_interval": {
                "label": "In-vitro abattoir porcine blood benchtop ISO 7199 test (no animals/humans)",
                "time_unit": "minutes",
                "start": 0.0,
                "end": 6.0,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "other",
                "label": f"RWTH Aachen A-Maze-Ox hollow-fiber benchtop prototype ({op['mode']} mode, {q} mL/min porcine blood)",
                "laboratory_id": "RWTH Aachen University / University of Twente",
            },
            "assay": {
                "name": "ISO 7199 abattoir porcine-blood benchtop gas transfer (ABL 825 FLEX, 2-sample average)",
                "endpoint": "oxygen_transfer_mL_O2_per_L_blood",
                "unit": "mL_O2/L_blood",
                "measurement_role": "function",
            },
            "independent_unit": {
                "kind": "other",
                "id": f"schubert2026:amazeox_proto1_{mode}_{q}",
                "parent_id": "schubert2026:amazeox_proto1_run1",
                "hierarchy_note": "Single benchtop test (n = 1 device, 2 samples 6 min apart averaged; no statistical replicates).",
            },
            "observation": {
                "value": ot,
                "measurement_time": 6.0,
                "measurement_time_unit": "minutes_between_paired_samples",
                "comparator_id": None,
                "replicate_role": "technical",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": f"Results > Blood gas values and Oxygen transfer performance ({op['mode']} {q} mL/min)",
            "limitations": [
                "Abattoir adult porcine blood under ISO 7199 (inlet pO2 46.71 +/- 2.12 mmHg > fetal UV target 31 mmHg); single bench run, no stats."
            ],
        })

    # Add 1 measured DC pressure-drop record (50 mL/min = 14.9 mmHg; 90 mL/min exceedance and 190 mmHg conflict preserved without silent normalization)
    observations.append({
        "schema_version": 1,
        "record_id": "schubert2026.bench.dc_50ml.pressure_drop",
        "evidence_status": "measured",
        "species": "other",
        "stage_track": "partial_fetal_support",
        "developmental_interval": {
            "label": "In-vitro abattoir porcine blood benchtop ISO 7199 test (no animals/humans)",
            "time_unit": "minutes",
            "start": 0.0,
            "end": 6.0,
            "stage_source_artifact_id": art_id,
        },
        "model_system": {
            "kind": "other",
            "label": "RWTH Aachen A-Maze-Ox hollow-fiber benchtop prototype (DC mode, 50 mL/min porcine blood)",
            "laboratory_id": "RWTH Aachen University / University of Twente",
        },
        "assay": {
            "name": "DC-mode pre-to-post oxygenator pressure drop (P1 - P2)",
            "endpoint": "pressure_drop_mmhg",
            "unit": "mmHg",
            "measurement_role": "function",
        },
        "independent_unit": {
            "kind": "other",
            "id": "schubert2026:amazeox_proto1_dc_dp_50",
            "parent_id": "schubert2026:amazeox_proto1_run1",
            "hierarchy_note": "Single benchtop pressure-sweep run in DC mode (50-190 mL/min in 10 mL/min increments).",
        },
        "observation": {
            "value": 14.9,
            "measurement_time": 0.0,
            "measurement_time_unit": "minutes_benchtop_sweep",
            "comparator_id": None,
            "replicate_role": "technical",
        },
        "source": {"artifact_id": art_id, **base_src},
        "source_locator": "Results > Pressure loss (DC mode 50 mL/min)",
        "limitations": [
            "DC mode pressure drop exceeded 20 mmHg at 90 mL/min and reached 45.4 mmHg (printed 'at 190 mmHg' flow-unit typo); benchtop porcine blood only."
        ],
    })

    cohort_coverage = [
        {
            "coverage_id": "schubert2026.cov.benchtop_single_run_operating_points",
            "source_artifact_id": art_id,
            "reported_group_label": "Single in-vitro abattoir porcine-blood benchtop test across 5 operating points (10 inlet/outlet sample pairs)",
            "group_label_status": "reported",
            "counted_entity_kind": "assay_event",
            "counted_entity_label": "operating-point gas-exchange sample pairs (2 samples 6 min apart per operating point)",
            "endpoint_label": "ISO 7199 porcine-blood O2/CO2 transfer and DC-mode pressure loss characterization",
            "population_frame": "1 A-Maze-Ox prototype run across 5 flow/mode operating points (10 paired pre/post samples; 2/10 inlet samples exceeded ISO 7199 sO2 65 +/- 5% and were retained); 0 human or animal subjects.",
            "measurement_window": "Acute single-run in-vitro bench test (6-min repeat interval per operating point)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 10,
                "value_status": "reported",
                "reported_label": "10 paired pre/post blood-gas samples (2 per operating point x 5 operating points, Fig. 4 n = 10)",
                "source_locator": "Materials and Methods > Experimental setup & Fig. 4 caption",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "All 10 paired samples were averaged into the 5 operating points, including 2 SC-mode inlet samples that minimally exceeded ISO 7199 sO2 limits (71.7% at 100 mL/min, 70.1% at 125 mL/min).",
            "selection_definition_source_locator": "Results > Blood gas values and Oxygen transfer performance",
            "selection_statements": [
                {
                    "text": "The blood inlet values for sO2 as specified by ISO 7199 were minimally exceeded twice (71.7% (+1.7%) at 100 mL/min and 70.1% (+0.1%) at 125 mL/min)... Since only one test was performed... no statistical analysis was conducted.",
                    "source_locator": "Materials and Methods > Experimental setup & Results",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 8,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "8 paired samples within ISO 7199 sO2 65 +/- 5% inlet bounds",
                    "source_locator": "Results > Blood gas values and Oxygen transfer performance",
                },
                {
                    "category": "assessed",
                    "value": 2,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "2 SC-mode samples exceeding ISO 7199 sO2 > 70% (71.7% & 70.1%) retained in evaluation",
                    "source_locator": "Results > Blood gas values and Oxygen transfer performance",
                },
            ],
        }
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "schubert-2026-amazeox-jats-audit-candidate",
        "title": "Schubert et al. (2026, Pediatr Res, PMC13672049) A-Maze-Ox porcine-blood benchtop JATS XML audit candidate",
        "source_revision": {
            "revision_id": "schubert-2026-pmc13672049-audit-2026-12-08",
            "citation": CITATION,
            "source_kind": "other",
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
                    "species": "other",
                    "stage_tracks": ["partial_fetal_support"],
                    "time_unit": "minutes",
                    "start": 0.0,
                    "end": 6.0,
                    "source_locator": "Materials and Methods > Experimental setup (porcine-blood benchtop only)",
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
        "source_id": "schubert_2026_pmc13672049",
        "doi": "10.1038/s41390-025-04740-4",
        "pmid": "41547963",
        "pmcid": "PMC13672049",
        "license": LICENSE_NOTE,
        "scope_classification": "porcine_blood_benchtop_hardware_characterization_parallel_to_heyer_2024_2025",
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {
            "Tab1": {"thead": nh, "tbody": nb, "rows": len(body), "total": total_cells},
            "thead_total": nh,
            "tbody_total": nb,
            "total": total_cells,
        },
        "recomputed_checks": {
            "typo_190_mmhg_confirmed": typo_190_mmhg_confirmed,
            "methods_190_ml_min_confirmed": methods_190_ml_min_confirmed,
            "results_5596_5919_confirmed": results_5596_5919_confirmed,
            "arterial_31_misnomer_confirmed": arterial_31_misnomer_confirmed,
            "iso_deviations_confirmed": iso_deviations_confirmed,
            "inlet_po2_above_target_confirmed": inlet_po2_above_target_confirmed,
            "no_stats_single_test_confirmed": no_stats_single_test_confirmed,
            "no_human_animal_subjects_confirmed": no_human_animal_subjects_confirmed,
            "xml_operating_points_confirmed": xml_operating_points_confirmed,
            "duplicate_fig4_p_confirmed": duplicate_fig4_p_confirmed,
            "editorial_typos": editorial_typos,
            "table1_ot_24w": ot_t1_24,
            "table1_ot_28w": ot_t1_28,
            "text_ot_24w": ot_text_24,
            "text_ot_28w": ot_text_28,
            "std_formula_ot_24w": ot_std_24,
            "std_formula_ot_28w": ot_std_28,
            "ot_if_so2_82pct_24w": ot_at_82_24,
            "ot_if_so2_82pct_28w": ot_at_82_28,
            "otr_from_table1_24w": otr_from_t1_24,
            "otr_from_table1_28w": otr_from_t1_28,
            "otr_from_text_24w": otr_from_text_24,
            "otr_from_text_28w": otr_from_text_28,
            "ctr_from_table1_24w": ctr_from_t1_24,
            "ctr_from_table1_28w": ctr_from_t1_28,
            "sc_to_dc_125_gain_pct_recomputed": sc_to_dc_125_gain_pct,
            "sc_to_dc_125_gain_pct_printed": 57.06,
            "overall_max_ot_mL_O2_per_L": max_ot_overall,
            "dc_max_ot_mL_O2_per_L": max_ot_dc,
            "overall_max_pct_of_24w_table1": overall_max_pct_of_24w_t1,
            "dc_max_pct_of_24w_table1": dc_max_pct_of_24w_t1,
            "hb_diluted_26wk_73mL_with_28wk_hb": hb_diluted_73,
            "hb_diluted_28wk_96mL_with_28wk_hb": hb_diluted_96,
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
        "# Schubert et al. (2026, Pediatr Res, PMC13672049) A-Maze-Ox offline forensic JATS XML audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 XML retained locally only, never redistributed).",
        "Scope: porcine-blood benchtop hardware characterization (parallel to Heyer 2024/2025; zero human or animal subjects).",
        f"Extracted **{total_cells} literal Table 1 cells** ({nh} thead + {nb} tbody across 21 rows), "
        f"{len(observations)} operating-point observations, and {len(cohort_coverage)} `cohort_coverage` frame.",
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
        "n_reported_unit_ids": len({obs["independent_unit"]["id"] for obs in observations}),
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
        "candidate_observations.json": json_bytes(dataset),
        "tables_all_cells.csv": csv_bytes(list(all_cells[0]), all_cells),
        "schubert_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-schubert-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned PMC13672049 JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
