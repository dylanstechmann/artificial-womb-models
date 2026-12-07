"""Offline forensic source-cell audit for Hoyos Banchon et al. (2025, PMC12583208).

Extracts all 120 literal tbody cells across Table 1 (15 cords x 8 columns)
from the locally pinned NCBI PMC JATS XML of the ex vivo reperfused human
umbilical-cord ECMO cannulation study (Front. Bioeng. Biotechnol. 2025;
DOI 10.3389/fbioe.2025.1663442; PMID 41194980; PMC12583208; CC BY 4.0).

Programmatically verifies:
- Exact pressure-drop additivity (Delta_pV + Delta_pA == Delta_pTotal) on all
  14/14 measured cords (#1-10, #12-15; range 52-211 mmHg, mean 116.5 mmHg),
  recomputing Delta_pA (50.93 +/- 27.70 [printed 51 +/- 27] mmHg) and Delta_pV
  (65.57 +/- 24.64 [printed 66 +/- 24] mmHg), and VA (n = 5, mean Delta_pTotal
  145.0 mmHg, Delta_pA 80.2 mmHg) vs VAA (n = 9 measured, mean Delta_pTotal
  100.7 mmHg, Delta_pA 34.7 mmHg, -57% arterial drop).
- All-start harvesting and secondary ECMO cannulation attrition cascade:
  67 harvested -> 20 (<15 cm) + 2 (maternal infection) + 2 (handling mistakes);
  43 terminally cannulated - 28 training = 15 (22.4%) included in validation;
  14 (20.9%) pressure-measured; secondary ECMO cannulation on 15 cords -> 5 VAA
  (33%, 7.5% of 67) + 5 VA (33%) + 5 failed (33%); 9/10 achieved 70 +/- 10 mL/min
  at 49.6 +/- 2.8 mmHg.
- Cord #11 (2,970 g, 37.00 wk, F, VAA) missing pressure literals ('--', '--', '')
  matching Results prose ("In one experiment (No. 11), the pressure measurement
  failed"), and off-seventh gestational-age decimals on Cord #8 (39.27 wk vs
  2/7 = 0.29) and Cord #15 (38.83 wk vs 6/7 = 0.86).
- Results-vs-Discussion cannulation-time discrepancy ("minimum cannulation time
  was 2.5 min" / max 9.4 min in Results vs "fastest cannulation time was
  measured to be 2.45 min ... required maximum duration of 3 min" in Discussion),
  alongside term-cord birth weights (mean 3,343.3 g, ~6.2x the 536 g 22-23 wk
  baseline) and supraphysiological circuit pressure drops (52-211 mmHg vs
  ~30-40 mmHg mid-gestation fetal MAP).

Raw JATS XML bytes are verified locally in untracked ``artifacts/`` and are
never redistributed in Git. No model fit, clinical claim, or gate movement is
made.
"""
from __future__ import annotations

import statistics
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath(
        "artifacts",
        "hoyos-banchon-2025-umbilical-ecmo-2026-12-06",
        "PMC12583208.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "858dff05b9797e9b9d31c2165b363287470b78bfbfc65619db7dbd59ce3de9bb"
SOURCE_BYTES = 88_894
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.3389/fbioe.2025.1663442"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC12583208&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

T1_COLUMNS = (
    "No.",
    "Child_weight_g",
    "GA_wk",
    "Gender",
    "Delta_pV_mmHg",
    "Delta_pA_mmHg",
    "Delta_pTotal_mmHg",
    "Vessels_cannulated",
)

LIMITS = [
    "Ex vivo bench study using term cesarean-section human umbilical cords (37.00-39.71 wk GA, mean birth weight 3,343.3 g; ~6.2x the 536 g 22-23 wk periviable human baseline); no intact preterm fetus or chronic support.",
    "All-start attrition: 67 cords harvested -> 24 pre-cannulation exclusions (20 <15 cm, 2 maternal infection, 2 handling mistakes) + 28 preliminary training -> 15 (22.4%) in validation study, 14 (20.9%) with pressure measurements (Cord #11 pressure failed), and 5/67 (7.5%) full three-vessel VAA secondary ECMO cannulation.",
    "Circuit pressure drops remain supraphysiological (52-211 mmHg total, mean 116.5 mmHg; 49.6 +/- 2.8 mmHg over secondary ECMO loop) under continuous non-pulsatile centrifugal pumping with 2.5% papaverine, 15,000 IU/L heparin, and cable-tie/acrylic compression-tape fixation.",
    "Cord #8 (39.27 wk) and Cord #15 (38.83 wk) deviate from exact n/7 week decimals; Results reports minimum VAA cannulation time 2.5 min (max 9.4 min) whereas Discussion reports 2.45 min against a 3 min safety target.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _cell_text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def _load_pinned_xml(source_path: Path) -> bytes:
    path = Path(source_path)
    if path.is_symlink():
        raise InputError("Source XML must not be a symlink")
    if not path.is_file():
        raise InputError(f"Source XML does not exist: {path}")
    with path.open("rb") as stream:
        raw = stream.read(MAX_XML_BYTES + 1)
    if len(raw) > MAX_XML_BYTES:
        raise InputError("Source XML exceeds the 2 MB limit")
    if len(raw) != SOURCE_BYTES or sha256(raw) != SOURCE_SHA256:
        raise InputError(
            f"Source XML does not match pinned PMC12583208 bytes/SHA-256 "
            f"(expected {SOURCE_BYTES} bytes, {SOURCE_SHA256})"
        )
    return raw


def _extract_t1_rows(root: ET.Element) -> list[list[str]]:
    table_wrap = root.find(".//table-wrap[@id='T1']")
    if table_wrap is None:
        raise InputError("Missing expected table-wrap[@id='T1']")
    rows = [
        [_cell_text(cell) for cell in tr.findall("./*")]
        for tr in table_wrap.findall(".//tbody/tr")
    ]
    if len(rows) != 15 or any(len(row) != 8 for row in rows):
        raise InputError(f"Unexpected shape for T1: got {len(rows)} rows (expected 15x8)")
    return rows


def _cells_to_records(rows: list[list[str]]) -> list[dict]:
    records = []
    for r_idx, row in enumerate(rows, start=1):
        cord_no = row[0]
        for c_idx, (col_name, literal) in enumerate(zip(T1_COLUMNS, row), start=1):
            records.append({
                "table_id": "Table 1 (T1)",
                "row_index": r_idx,
                "cord_no": cord_no,
                "column_index": c_idx,
                "column_header": col_name,
                "source_value_literal": literal,
                "source_locator": f"Table 1 (T1), row {r_idx} (Cord #{cord_no}), col {c_idx}: {col_name}",
            })
    return records


def audit_hoyos_banchon_source(source_path: Path, output: Path) -> dict:
    """Audit the pinned Hoyos Banchon et al. (2025, PMC12583208) JATS XML offline."""
    raw = _load_pinned_xml(source_path)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Malformed JATS XML: {exc}") from None

    t1_rows = _extract_t1_rows(root)
    t1_cells = _cells_to_records(t1_rows)
    total_cells = len(t1_cells)
    full_text = _cell_text(root)

    # 1. Pressure-drop additivity & group means (14 measured cords; Cord #11 failed)
    measured_rows: list[tuple[int, int, int, int, str]] = []
    weights_g: list[int] = []
    ga_deviations: list[dict] = []

    for row in t1_rows:
        cord_num = int(row[0])
        weight_g = int(row[1].replace(",", ""))
        weights_g.append(weight_g)
        ga_wk = float(row[2])
        rem = ga_wk - int(ga_wk)
        nearest_seventh = round(rem * 7.0) / 7.0
        dev = abs(rem - nearest_seventh)
        if dev > 0.015:
            ga_deviations.append({
                "cord_no": cord_num,
                "ga_literal": row[2],
                "nearest_seventh_decimal": round(int(ga_wk) + nearest_seventh, 4),
                "deviation": round(dev, 4),
            })

        dp_v_lit, dp_a_lit, dp_tot_lit = row[4], row[5], row[6]
        if cord_num == 11:
            if (dp_v_lit, dp_a_lit, dp_tot_lit) != ("--", "--", ""):
                raise InputError(
                    f"Expected Cord #11 missing pressure literals ('--', '--', ''), got {(dp_v_lit, dp_a_lit, dp_tot_lit)!r}"
                )
            continue
        dp_v = int(dp_v_lit)
        dp_a = int(dp_a_lit)
        dp_tot = int(dp_tot_lit)
        if dp_v + dp_a != dp_tot:
            raise InputError(
                f"Pressure additivity mismatch on Cord #{cord_num}: {dp_v} + {dp_a} != {dp_tot}"
            )
        measured_rows.append((cord_num, dp_v, dp_a, dp_tot, row[7]))

    if len(measured_rows) != 14:
        raise InputError(f"Expected 14 measured cords, found {len(measured_rows)}")

    dp_v_vals = [r[1] for r in measured_rows]
    dp_a_vals = [r[2] for r in measured_rows]
    dp_tot_vals = [r[3] for r in measured_rows]
    dp_v_mean = round(statistics.mean(dp_v_vals), 2)
    dp_v_sd = round(statistics.stdev(dp_v_vals), 2)
    dp_a_mean = round(statistics.mean(dp_a_vals), 2)
    dp_a_sd = round(statistics.stdev(dp_a_vals), 2)
    dp_tot_mean = round(statistics.mean(dp_tot_vals), 2)
    dp_tot_min, dp_tot_max = min(dp_tot_vals), max(dp_tot_vals)

    va_rows = [r for r in measured_rows if r[4] == "VA"]
    vaa_rows = [r for r in measured_rows if r[4] == "VAA"]
    if len(va_rows) != 5 or len(vaa_rows) != 9:
        raise InputError(f"Expected 5 VA and 9 VAA measured cords, got VA={len(va_rows)}, VAA={len(vaa_rows)}")

    va_dptot_mean = round(statistics.mean(r[3] for r in va_rows), 1)
    va_dpa_mean = round(statistics.mean(r[2] for r in va_rows), 1)
    vaa_dptot_mean = round(statistics.mean(r[3] for r in vaa_rows), 1)
    vaa_dpa_mean = round(statistics.mean(r[2] for r in vaa_rows), 1)
    vaa_arterial_drop_pct = round(((vaa_dpa_mean - va_dpa_mean) / va_dpa_mean) * 100.0, 1)

    if dp_tot_min != 52 or dp_tot_max != 211 or dp_tot_mean != 116.5:
        raise InputError(f"Unexpected total pressure summary: min={dp_tot_min}, max={dp_tot_max}, mean={dp_tot_mean}")
    if "51 ± 27 mmHg" not in full_text or "66 mmHg ±24 mmHg" not in full_text:
        raise InputError("Expected printed mean +/- SD pressure strings missing from XML Results")

    # 2. All-start harvesting & secondary ECMO cannulation attrition
    required_attrition_phrases = [
        "A total number of 67 umbilical cords were harvested.",
        "20 (29,8%) of the donated umbilical cords were excluded since they did not meet the length criteria of >15 cm.",
        "Two cords (3.0%) were excluded due to maternal infections, and an additional two (3.0%) due to handling mistakes",
        "43 cords were cannulated terminally of which 28 cords were used for preliminary training purposes.",
        "This resulted in n = 15 umbilical cords being included in the validation study.",
        "ECMO cannulation of both arteries and one vein was successful in five cases (33%), cannulation of one vein and one artery in another five cases (33%), and cannulation failed in the remaining five cases (33%).",
        "a blood-flow rate of 70 ± 10 mL/min over the newly established secondary cannulation loop was achieved in nine cases (90%).",
        "mean total pressure loss at this flow rate was 49.6 mmHg ±2.8 mmHg",
    ]
    for phrase in required_attrition_phrases:
        if phrase not in full_text:
            raise InputError(f"Expected attrition prose missing from PMC12583208 XML: {phrase!r}")

    if 20 + 2 + 2 + 28 + 15 != 67 or 5 + 5 + 5 != 15:
        raise InputError("All-start harvesting or secondary ECMO attrition arithmetic failed")

    # 3. Cord #11 missing pressures & off-seventh GA decimals
    cord11_prose = "In one experiment (No. 11), the pressure measurement failed" in full_text
    if not cord11_prose:
        raise InputError("Expected Cord #11 failure prose missing from PMC12583208 XML")
    if [d["cord_no"] for d in ga_deviations] != [8, 15]:
        raise InputError(f"Expected off-seventh GA decimals on Cords #8 and #15, got {ga_deviations!r}")

    # 4. Results vs Discussion cannulation-time discrepancy & term-vs-periviable scale
    results_time_phrase = "the maximum recorded cannulation time was 9.4 min, and the minimum cannulation time was 2.5 min."
    discussion_time_phrase = "The fastest cannulation time was measured to be 2.45 min for all three vessels, showing that the required maximum duration of 3 min for cannulation is feasible."
    if results_time_phrase not in full_text or discussion_time_phrase not in full_text:
        raise InputError("Expected Results or Discussion cannulation-time phrase missing from PMC12583208 XML")

    mean_weight_g = round(statistics.mean(weights_g), 1)
    sd_weight_g = round(statistics.stdev(weights_g), 1)

    forensic_checks = [
        {
            "check_id": "pressure_drop_additivity_and_means",
            "status": "additivity_verified_supraphysiological",
            "detail": (
                f"14/14 measured cords (#1-10, #12-15) satisfy exact Delta_pV + Delta_pA == Delta_pTotal "
                f"(range {dp_tot_min}-{dp_tot_max} mmHg, mean {dp_tot_mean} mmHg). Recomputed Delta_pA = "
                f"{dp_a_mean} +/- {dp_a_sd} mmHg (printed 51 +/- 27 mmHg) and Delta_pV = {dp_v_mean} +/- {dp_v_sd} mmHg "
                f"(printed 66 +/- 24 mmHg). VA (n=5) mean Delta_pTotal={va_dptot_mean} mmHg, Delta_pA={va_dpa_mean} mmHg "
                f"vs VAA (n=9) mean Delta_pTotal={vaa_dptot_mean} mmHg, Delta_pA={vaa_dpa_mean} mmHg ({vaa_arterial_drop_pct}% arterial drop)."
            ),
        },
        {
            "check_id": "all_start_harvesting_and_ecmo_attrition",
            "status": "severe_all_start_attrition_verified",
            "detail": (
                "67 cords harvested -> 20 (<15 cm) + 2 (maternal infection) + 2 (handling mistakes) excluded; "
                "43 terminally cannulated - 28 preliminary training = 15 (22.4% of 67) included in validation study; "
                "14 (20.9%) pressure-measured. Secondary ECMO cannulation on 15 cords: 5 VAA (33%, 7.5% of 67) + "
                "5 VA (33%) + 5 failed (33%); 9/10 (90%) achieved 70 +/- 10 mL/min at 49.6 +/- 2.8 mmHg."
            ),
        },
        {
            "check_id": "cord11_missing_pressures_and_off_seventh_ga_decimals",
            "status": "missing_measurement_and_ga_decimals_flagged",
            "detail": (
                f"Cord #11 (2,970 g, 37.00 wk, F, VAA) carries literal ('--', '--', '') matching Results prose "
                f"('In one experiment (No. 11), the pressure measurement failed'). Exactly two cords deviate from "
                f"n/7 week fractions by >0.015: Cord #8 ({t1_rows[7][2]} vs 2/7=0.29) and Cord #15 ({t1_rows[14][2]} vs 6/7=0.86)."
            ),
        },
        {
            "check_id": "results_vs_discussion_cannulation_time_discrepancy",
            "status": "text_discrepancy_and_term_scale_gap",
            "detail": (
                f"Results states minimum VAA cannulation time was 2.5 min (max 9.4 min), whereas Discussion states "
                f"fastest cannulation time was 2.45 min against a 3 min maximum threshold. All 15 cords are term "
                f"(37.00-39.71 wk, mean birth weight {mean_weight_g} +/- {sd_weight_g} g, ~6.2x the 536 g 22-23 wk baseline) "
                f"with supraphysiological circuit pressure losses ({dp_tot_min}-{dp_tot_max} mmHg vs ~30-40 mmHg fetal MAP)."
            ),
        },
    ]

    # Build observations.validate_dataset-compliant candidate intake:
    # 57 independent individual-unit observations (15 birth weights + 42 pressure-loss endpoints)
    # + 14 same-cord interface_sides measurement_pairs + 2 complete cohort_coverage blocks.
    artifact_id = "hoyos-banchon2025-pmc12583208-xml"
    source_ref = {
        "artifact_id": artifact_id,
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-06",
    }

    observations: list[dict] = []
    measurement_pairs: list[dict] = []

    for row in t1_rows:
        cord_num = int(row[0])
        cord_slug = f"cord_{cord_num:02d}"
        weight_lit = row[1]
        weight_val = int(weight_lit.replace(",", ""))
        ga_lit = row[2]
        ga_wk = float(ga_lit)
        sex = row[3]
        vessels = row[7]
        unit_desc = f"Cord #{cord_num} ({vessels}, {sex}, GA {ga_lit} wk)"

        observations.append({
            "schema_version": 1,
            "record_id": f"hoyos2025.{cord_slug}.birth_weight",
            "evidence_status": "measured",
            "species": "human",
            "stage_track": "transition_to_neonatal",
            "developmental_interval": {
                "label": f"Term human cesarean umbilical cord ({ga_lit} wk GA)",
                "start": ga_wk,
                "end": ga_wk,
                "time_unit": "gestational weeks",
                "stage_source_artifact_id": artifact_id,
            },
            "model_system": {
                "kind": "tissue_construct",
                "label": f"Ex vivo reperfused human umbilical cord ({vessels} terminal cannulation)",
            },
            "assay": {
                "name": "Table 1 donor newborn birth weight",
                "endpoint": "Child birth weight",
                "unit": "g",
                "measurement_role": "morphology",
                "functional_evidence_class": "developmental_outcome",
            },
            "independent_unit": {
                "kind": "vessel_construct",
                "id": cord_slug,
                "parent_id": None,
                "hierarchy_note": f"Individual donated human umbilical cord {unit_desc}.",
            },
            "observation": {
                "value": weight_val,
                "measurement_time": ga_wk,
                "measurement_time_unit": "gestational weeks",
                "comparator_id": None,
                "replicate_role": "independent",
                "measurement_conditions": [
                    {"name": "vessels_cannulated", "value": vessels, "unit": "", "source_locator": f"Table 1 (T1), row {cord_num}, col 8"},
                    {"name": "neonatal_sex", "value": sex, "unit": "", "source_locator": f"Table 1 (T1), row {cord_num}, col 4"},
                ],
            },
            "source": dict(source_ref),
            "source_locator": f"Table 1 (T1), row {cord_num} (Cord #{cord_num}), col 2: Child weight ({weight_lit})",
            "limitations": list(LIMITS),
        })

        if cord_num == 11:
            continue

        dpv_val, dpa_val, dptot_val = int(row[4]), int(row[5]), int(row[6])
        pressure_specs = [
            ("dpv", "Umbilical vein pressure loss (ΔpV)", dpv_val, 5),
            ("dpa", "Umbilical artery pressure loss (ΔpA)", dpa_val, 6),
            ("dptotal", "Total umbilical circuit pressure loss (ΔpTotal)", dptot_val, 7),
        ]
        for ep_slug, ep_label, val, col_idx in pressure_specs:
            observations.append({
                "schema_version": 1,
                "record_id": f"hoyos2025.{cord_slug}.{ep_slug}",
                "evidence_status": "measured",
                "species": "human",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": f"Term human umbilical cord perfused at 24-wk flow target ({ga_lit} wk GA)",
                    "start": ga_wk,
                    "end": ga_wk,
                    "time_unit": "gestational weeks",
                    "stage_source_artifact_id": artifact_id,
                },
                "model_system": {
                    "kind": "tissue_construct",
                    "label": f"Ex vivo reperfused human umbilical cord ({vessels} terminal cannulation)",
                },
                "assay": {
                    "name": "Ex vivo autologous placental-blood perfusion pressure drop at ~70 mL/min (Table 1)",
                    "endpoint": ep_label,
                    "unit": "mmHg",
                    "measurement_role": "function",
                    "functional_evidence_class": "direct_function_measurement",
                },
                "independent_unit": {
                    "kind": "vessel_construct",
                    "id": cord_slug,
                    "parent_id": None,
                    "hierarchy_note": f"Individual donated human umbilical cord {unit_desc}.",
                },
                "observation": {
                    "value": val,
                    "measurement_time": ga_wk,
                    "measurement_time_unit": "gestational weeks",
                    "comparator_id": None,
                    "replicate_role": "independent",
                    "measurement_conditions": [
                        {"name": "vessels_cannulated", "value": vessels, "unit": "", "source_locator": f"Table 1 (T1), row {cord_num}, col 8"},
                        {"name": "target_perfusion_flow", "value": 70, "unit": "mL/min", "source_locator": "Methods & Results (71.2 +/- 3.9 mL/min)"},
                    ],
                },
                "source": dict(source_ref),
                "source_locator": f"Table 1 (T1), row {cord_num} (Cord #{cord_num}), col {col_idx}: {T1_COLUMNS[col_idx - 1]} ({val})",
                "limitations": list(LIMITS),
            })

        measurement_pairs.append({
            "pair_id": f"hoyos2025.{cord_slug}.vein_artery_pair",
            "pair_type": "interface_sides",
            "linkage_basis": "source_explicit",
            "source_artifact_id": artifact_id,
            "members": [
                {"record_id": f"hoyos2025.{cord_slug}.dpv", "role": "umbilical_vein"},
                {"record_id": f"hoyos2025.{cord_slug}.dpa", "role": "umbilical_artery"},
            ],
            "source_locator": f"Table 1 (T1), row {cord_num} (Cord #{cord_num}, {vessels})",
            "note": (
                f"Same-cord venous (Delta_pV={dpv_val} mmHg) and arterial (Delta_pA={dpa_val} mmHg) pressure loss "
                f"summing to Delta_pTotal={dptot_val} mmHg during continuous non-pulsatile reperfusion."
            ),
        })

    cohort_coverage = [
        {
            "coverage_id": "hoyos2025-all-start-harvesting-cascade",
            "source_artifact_id": artifact_id,
            "population_frame": "Human term cesarean-section umbilical cords harvested at RWTH Aachen cBMB for CORDLUA ex vivo ECMO cannulation validation.",
            "counted_entity_kind": "other",
            "counted_entity_label": "donated human umbilical cords",
            "group_label_status": "reported",
            "reported_group_label": "67 harvested -> 15 included in validation (14 pressure-measured) + 52 excluded/training",
            "endpoint_label": "Included in ex vivo reperfusion validation study (Table 1)",
            "measurement_window": "Immediate post-cesarean harvest through 15 min constant target flow (70 +/- 10 mL/min)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 67,
                "value_status": "reported",
                "reported_label": "Total harvested human umbilical cords (n = 67)",
                "source_locator": "Results (first paragraph)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Excluded for length <15 cm (20), maternal infection (2), handling mistakes (2), or allocated to preliminary harvesting/terminal-cannulation training (28).",
            "selection_definition_source_locator": "Methods & Results",
            "selection_statements": [
                {
                    "text": "A total number of 67 umbilical cords were harvested. 20 (29,8%) of the donated umbilical cords were excluded since they did not meet the length criteria of >15 cm. Two cords (3.0%) were excluded due to maternal infections, and an additional two (3.0%) due to handling mistakes in the cannulation process. 43 cords were cannulated terminally of which 28 cords were used for preliminary training purposes. This resulted in n = 15 umbilical cords being included in the validation study.",
                    "source_locator": "Results (first paragraph)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 15,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Included in validation study (14 pressure-measured; Cord #11 pressure failed)",
                    "source_locator": "Results & Table 1",
                    "note": "22.4% of 67 harvested cords (14/67 = 20.9% with pressure-loss data).",
                },
                {
                    "category": "excluded",
                    "value": 52,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Excluded pre-cannulation (24) or used for preliminary training (28)",
                    "source_locator": "Results (first paragraph)",
                    "note": "20 (<15 cm) + 2 (maternal infection) + 2 (handling mistakes) + 28 (preliminary training) = 52.",
                },
            ],
        },
        {
            "coverage_id": "hoyos2025-secondary-ecmo-cannulation-disposition",
            "source_artifact_id": artifact_id,
            "population_frame": "Validation-study human umbilical cords (n = 15) undergoing secondary large-bore 8 Fr ECMO cannulation during reperfusion.",
            "counted_entity_kind": "other",
            "counted_entity_label": "reperfused validation-study human umbilical cords",
            "group_label_status": "reported",
            "reported_group_label": "15 validation cords -> 5 VAA (33%) + 5 VA (33%) + 5 failed (33%)",
            "endpoint_label": "Secondary large-bore ECMO cannulation outcome",
            "measurement_window": "Secondary ECMO cannulation immediately following primary target-flow validation",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 15,
                "value_status": "reported",
                "reported_label": "Validation-study umbilical cords attempted (n = 15)",
                "source_locator": "Results (Validation study)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Attempted secondary 8 Fr ECMO cannulation of both umbilical arteries and umbilical vein (VAA), one artery and vein (VA), or failed.",
            "selection_definition_source_locator": "Results (Validation study)",
            "selection_statements": [
                {
                    "text": "ECMO-cannulation was attempted on all 15 umbilical cords directly after the primary goal of reperfusion was reached. ECMO cannulation of both arteries and one vein was successful in five cases (33%), cannulation of one vein and one artery in another five cases (33%), and cannulation failed in the remaining five cases (33%).",
                    "source_locator": "Results (Validation study)",
                }
            ],
            "declarations": [
                {
                    "category": "retained",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Full VAA secondary ECMO cannulation (both arteries + vein; 33%, 7.5% of 67 harvested)",
                    "source_locator": "Results (Validation study)",
                    "note": "All three umbilical vessels cannulated with 8 Fr Medtronic DLP cannulae.",
                },
                {
                    "category": "assessed",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Partial VA secondary ECMO cannulation (one artery + vein; 33%)",
                    "source_locator": "Results (Validation study)",
                    "note": "9 of 10 VAA/VA cases achieved 70 +/- 10 mL/min over secondary loop at 49.6 +/- 2.8 mmHg.",
                },
                {
                    "category": "excluded",
                    "value": 5,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "Failed secondary ECMO cannulation (33%)",
                    "source_locator": "Results (Validation study)",
                    "note": "Cannulation failed in 5 of 15 validation cords.",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "hoyos-banchon-2025-umbilical-ecmo-candidate",
        "title": "Hoyos Banchon et al. (2025) ex vivo human umbilical cord ECMO cannulation Table 1 candidate intake",
        "source_revision": {
            "revision_id": "hoyos-banchon-2025-pmc12583208-audit-2026-12-06",
            "citation": (
                "Hoyos Banchon C, Heyer J, van Haren JS, Orlikowsky T, Steinseifer U, Jansen SV, Schoberer M. "
                "Reperfused human umbilical cords as an ex vivo model for ECMO cannulation in artificial placenta "
                "technology. Front. Bioeng. Biotechnol. 2025;13:1663442. "
                "DOI 10.3389/fbioe.2025.1663442; PMID 41194980; PMC12583208."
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
                **source_ref,
                "local_path": SOURCE_PATH,
                "developmental_scope": {
                    "species": "human",
                    "stage_tracks": ["partial_fetal_support", "transition_to_neonatal"],
                    "time_unit": "gestational weeks",
                    "start": 37.0,
                    "end": 40.0,
                    "source_locator": "Table 1 & Discussion: term human umbilical cords 37.00-39.71 wk GA",
                },
            }
        ],
        "observations": observations,
        "cohort_coverage": cohort_coverage,
        "measurement_pairs": measurement_pairs,
        "transitions": [],
        "limitations": list(LIMITS),
    }
    validate_dataset(dataset)

    report = {
        "schema_version": 1,
        "result_kind": "published_endpoint_source_audit",
        "source_id": "hoyos_banchon_2025_pmc12583208",
        "article_doi": "10.3389/fbioe.2025.1663442",
        "pmid": "41194980",
        "pmcid": "PMC12583208",
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {
            "table1": len(t1_cells),
            "total": total_cells,
        },
        "recomputed_checks": {
            "measured_cords_count": len(measured_rows),
            "all_measured_additivity_exact": True,
            "delta_pv_mean_mmhg": dp_v_mean,
            "delta_pv_sd_mmhg": dp_v_sd,
            "delta_pa_mean_mmhg": dp_a_mean,
            "delta_pa_sd_mmhg": dp_a_sd,
            "delta_ptotal_mean_mmhg": dp_tot_mean,
            "delta_ptotal_range_mmhg": [dp_tot_min, dp_tot_max],
            "va_mean_delta_ptotal_mmhg": va_dptot_mean,
            "va_mean_delta_pa_mmhg": va_dpa_mean,
            "vaa_mean_delta_ptotal_mmhg": vaa_dptot_mean,
            "vaa_mean_delta_pa_mmhg": vaa_dpa_mean,
            "vaa_vs_va_arterial_drop_pct": vaa_arterial_drop_pct,
            "birth_weight_mean_g": mean_weight_g,
            "birth_weight_sd_g": sd_weight_g,
            "off_seventh_ga_cords": ga_deviations,
        },
        "observation_count": len(observations),
        "measurement_pair_count": len(measurement_pairs),
        "cohort_coverage_count": len(cohort_coverage),
        "forensic_checks": forensic_checks,
        "human_review_status": "pending",
        "evidence_md_promoted": False,
        "model_calibration_performed": False,
        "limits": list(LIMITS),
    }

    lines = [
        "# Hoyos Banchon et al. (2025, PMC12583208) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal tbody cells** (Table 1: 15 cords x 8 columns), "
        f"{len(observations)} individual cord observations (15 birth weights + 42 pressure-loss endpoints), "
        f"{len(measurement_pairs)} same-cord `interface_sides` pairs, and {len(cohort_coverage)} complete "
        f"`cohort_coverage` blocks (`67 -> 15 + 52` harvesting and `15 -> 5 + 5 + 5` ECMO cannulation).",
        "",
        "## Programmatic forensic checks",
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
        "n_reported_unit_ids": 15,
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
        "table1_source_cells.csv": csv_bytes(list(t1_cells[0]), t1_cells),
        "hoyos_banchon_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "hoyos_banchon_audit_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-hoyos-banchon-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        output,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    audit_hoyos_banchon_source(arguments.source, arguments.out)
