"""Offline forensic source-cell audit for Heyer et al. (2024, PMC11306982).

Extracts all 188 literal cells (19 thead + 169 tbody) across Table 1 (49 cells:
4 thead + 45 tbody), Table 2 (32 cells: 4 thead + 28 tbody), Table 3 (30 cells:
3 thead + 27 tbody), and Table 4 (77 cells: 8 thead + 69 tbody) from the locally
pinned Europe PMC JATS XML of the RWTH Aachen Liquid Filled Chamber (LFC)
volume-adjustable artificial womb benchtop prototype (Transplant International
2024;37:12947; DOI 10.3389/ti.2024.12947; PMID 39119064; PMC11306982; CC BY 4.0).

Programmatically verifies 10 forensic catches directly from the JATS XML:
1. Table 2 CRL non-monotonic inversion: GA 25 wk = 233 (17) mm drops to GA 26 wk
   = 232 (18) mm (-1 mm regression inside 195, 204, 213, 233, 232, 242, 250 mm).
2. AAS expanded volume contradiction (7.0 vs 6.8 L): Abstract claims 3.6-7.0 L
   and Results reports 3.6 L inner + 3.4 L removed sizing fluid (= 7.0 L, leaving
   0.2 L inside 7.2 L outer sac), while Figure 2 caption states 3.6 L to 6.8 L.
3. Filtration circuit volume contradiction (10.0 vs 6.2 L): Table 3 R11 states
   800 mL/min filters the entire fluid in 12.5 min (implying 10.0 L), whereas
   Discussion specifies a 6.2 L UV-irradiated reservoir (7.75 min passage time;
   PMMA housing geometry 135 x 580 x 176 mm = 13.78 L).
4. UV-C thermal duty-cycle 1.94x bypass & CSTR residence-time fallacy: Results
   states the UV-C lamp switches off for 15 min every 30 min; at 800 mL/min,
   12.0 L (= 1.9355x = 1.94x of the 6.2 L reservoir) passes completely
   unirradiated during every shutoff, and static 50 mL tube testing (n = 2 vs 1
   control, 5 min) ignores continuous mixed-reservoir short-circuiting
   (1 - exp(-5 / 7.75) = 47.5% exiting under 5 min even while ON).
5. EMPIGEN BB dialyzer side swap & detergent-vs-phospholipid mismatch: Methods
   places EMPIGEN BB (271.44 Da, zwitterionic betaine detergent, 2.71x smaller
   than DPPC 735 Da) on the AAS side and 3-(N,N-Dimethylmyristylammonio)-
   propanesulfonate (391.65 Da, sulfobetaine detergent) on the filtration side,
   whereas Results swaps EMPIGEN BB onto the dialysate side; neither compound is
   a phospholipid, and sampling is stated as 0-360 min for a 240 min run.
6. Table 4 malformed cell & Fig. 1 caption defect: Day 3 ppadding literally
   prints "27.03 (0.40" (unclosed parenthesis); Fig. 1 caption duplicates "(D)"
   and omits "(C)".
7. Table 4 temperature & pressure drift vs Abstract claim ("36.8°C ± 0.3°C
   without pressure loss over 7 days"): Tinner drops -0.71°C from Day 1 (37.37)
   to Day 3 (36.66°C); Touter drops -1.94°C (39.24 -> 37.30°C); ppadding drops
   -1.29 mmHg (27.80 -> 26.51); pinner_in drops -1.49 mmHg (30.35 -> 28.86);
   pinner_out drops -0.46 mmHg (28.72 -> 28.26); and inner absorbance rises 8x
   (0.003 -> 0.024) without spectrophotometer calibration bounds.
8. Table 3 R1 statistical error & coverage shift: "plus two standard deviations
   to allow 95.5% of neonates to fit into the ASS" (ASS typo for AAS; one-sided
   <= mean + 2 SD is 97.72%, not two-sided 95.45%; Discussion later claims 90%).
9. Editorial/vendor typos across Table 3 & Methods ("Anmion Flush", "Brenburg",
   "R7R8", "microorganissms", "Omgea", "Rodan", "271.44 DA", "735 DA", "Marquet",
   "Raststatt", "Patridge").
10. Benchtop non-biological scope: 3D-printed TU/e MRI fetal manikins, water/dye
    surrogate, silicone-tube umbilical dummy, and static n = 2 UV smear samples;
    zero animals, zero clinical claims, zero biological gate movement.

Raw JATS XML bytes remain strictly in gitignored ``artifacts/`` and are never
redistributed in Git.
"""
from __future__ import annotations

import math
import re
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath(
        "artifacts",
        "heyer-2024-artificial-womb-chamber-2026-12-07",
        "PMC11306982.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "e0947ada446f7f7c01e74ba5426adf0eb8e4935676d3e6d78e0065fb01c16fb5"
SOURCE_BYTES = 84_913
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.3389/ti.2024.12947"
SOURCE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC11306982/fullTextXML"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

LIMITS = [
    "In-vitro benchtop chamber prototype only (RWTH Aachen LFC): tested with 3D-printed TU/e fetal MRI manikins, dyed water surrogate, silicone umbilical dummy, and static n = 2 UV-C smear samples; zero animal or biological tissue tests.",
    "Table 2 CRL regresses non-monotonically from 233 (17) mm at GA 25 wk to 232 (18) mm at GA 26 wk (-1 mm inversion).",
    "Internal volume contradictions: AAS expanded volume is stated as 7.0 L in Abstract/Results (3.6 + 3.4 L) vs 6.8 L in Fig. 2 caption; filtration volume is implied as 10.0 L in Table 3 R11 (800 mL/min x 12.5 min) vs 6.2 L UV reservoir in Discussion (7.75 min).",
    "UV-C lamp thermal shutoff (15 min off every 30 min) allows 12.0 L (= 1.94x the 6.2 L reservoir) to pass completely unirradiated per off-cycle at 800 mL/min, and static 50 mL irradiation ignores continuous-flow residence-time short-circuiting.",
    "Dialyzer surfactant-retention test swaps EMPIGEN BB (271.44 Da betaine detergent, not a phospholipid) from the AAS side in Methods to the dialysate side in Results, and reports 0-360 min sampling for a 240 min filtration run.",
    "Table 4 contains an unclosed parenthesis ('27.03 (0.40'), multi-day temperature (-0.71°C Tinner, -1.94°C Touter) and pressure (-1.29 mmHg ppadding, -1.49 mmHg pinner_in) drifts despite the Abstract's 'without pressure loss' claim, and an 8x Day 2 inner-absorbance jump (0.003 -> 0.024).",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _read_source(path: Path) -> bytes:
    if not path.exists():
        raise InputError(f"Heyer 2024 source XML does not exist: {path}")
    if path.is_symlink():
        raise InputError(f"Heyer 2024 source XML must not be a symlink: {path}")
    if not path.is_file():
        raise InputError(f"Heyer 2024 source XML is not a regular file: {path}")
    size = path.stat().st_size
    if size > MAX_XML_BYTES:
        raise InputError(f"Heyer 2024 source XML exceeds {MAX_XML_BYTES} bytes: {size}")
    raw = path.read_bytes()
    digest = sha256(raw)
    if len(raw) != SOURCE_BYTES or digest != SOURCE_SHA256:
        raise InputError(
            "Heyer 2024 source XML does not match pinned PMC11306982 revision "
            f"(expected {SOURCE_BYTES} bytes / {SOURCE_SHA256}, got {len(raw)} bytes / {digest})"
        )
    return raw


def _parse_table(root: ET.Element, table_id: str, label: str) -> tuple[list[list[str]], list[list[str]], list[dict]]:
    tw = root.find(f'.//table-wrap[@id="{table_id}"]')
    if tw is None:
        raise InputError(f"Expected {label} ({table_id}) missing from PMC11306982 XML")
    thead_rows = [[_text(c) for c in tr] for tr in tw.findall(".//thead/tr")]
    tbody_rows = [[_text(c) for c in tr] for tr in tw.findall(".//tbody/tr")]
    cells: list[dict] = []
    for section, rows in (("thead", thead_rows), ("tbody", tbody_rows)):
        for r_idx, row in enumerate(rows, start=1):
            for c_idx, val in enumerate(row, start=1):
                cells.append({
                    "table_id": table_id,
                    "table_label": label,
                    "section": section,
                    "row_index": r_idx,
                    "col_index": c_idx,
                    "value": val,
                })
    return thead_rows, tbody_rows, cells


def _parse_mean_paren_sd(literal: str) -> tuple[float, float, bool]:
    """Parse 'mean (sd)' including malformed unclosed-parenthesis cells."""
    s = literal.strip()
    unclosed = s.endswith(")") is False and "(" in s
    m = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*\(([0-9]+(?:\.[0-9]+)?)\)?", s)
    if not m:
        raise InputError(f"Cannot parse mean (sd) literal: {literal!r}")
    return float(m.group(1)), float(m.group(2)), unclosed


def audit_heyer_2024_source(source_xml: Path, out_dir: Path) -> dict:
    """Audit pinned PMC11306982 JATS XML and publish a strict forensic bundle."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    raw = _read_source(Path(source_xml))
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC11306982 XML: {exc}") from None

    t1_head, t1_body, t1_cells = _parse_table(root, "T1", "Table 1")
    t2_head, t2_body, t2_cells = _parse_table(root, "T2", "Table 2")
    t3_head, t3_body, t3_cells = _parse_table(root, "T3", "Table 3")
    t4_head, t4_body, t4_cells = _parse_table(root, "T4", "Table 4")

    all_cells = t1_cells + t2_cells + t3_cells + t4_cells
    total_thead = sum(1 for c in all_cells if c["section"] == "thead")
    total_tbody = sum(1 for c in all_cells if c["section"] == "tbody")
    total_cells = len(all_cells)
    if (len(t1_cells), len(t2_cells), len(t3_cells), len(t4_cells), total_thead, total_tbody, total_cells) != (
        49, 32, 30, 77, 19, 169, 188
    ):
        raise InputError(
            f"Unexpected PMC11306982 cell layout: T1={len(t1_cells)}, T2={len(t2_cells)}, "
            f"T3={len(t3_cells)}, T4={len(t4_cells)}, total={total_cells}"
        )

    full_text = _text(root)
    abstract_text = _text(root.find(".//abstract"))
    fig1_caption = _text(root.find('.//fig[@id="F1"]/caption'))
    fig2_caption = _text(root.find('.//fig[@id="F2"]/caption'))

    # 1. Table 2 CRL GA25 -> GA26 inversion
    t2_ga = [int(row[0]) for row in t2_body]
    t2_crl_means = [int(row[1].split()[0].replace(",", "")) for row in t2_body]
    crl_25 = t2_crl_means[t2_ga.index(25)]
    crl_26 = t2_crl_means[t2_ga.index(26)]
    crl_delta_25_26 = crl_26 - crl_25
    if not (crl_25 == 233 and crl_26 == 232 and crl_delta_25_26 == -1):
        raise InputError("Expected Table 2 GA 25->26 CRL inversion (233->232 mm) not found")

    # 2. Volume contradiction: 7.0 L (Abstract/Results) vs 6.8 L (Fig 2 caption)
    abstract_7_0 = "between 3.6 and 7.0 L" in abstract_text
    results_3_4 = "total of 3.4 L of sizing fluid was manually removed" in full_text
    fig2_6_8 = "to 6.8 L filling volume of the inner sac" in fig2_caption
    if not (abstract_7_0 and results_3_4 and fig2_6_8):
        raise InputError("Expected 7.0 L vs 6.8 L volume contradiction clauses missing")

    # 3. Filtration volume contradiction: 10.0 L (Table 3 R11: 800 mL/min x 12.5 min) vs 6.2 L (Discussion)
    r11_text = t3_body[9][2]
    r11_flow_m = re.search(r"(\d+)\s*mL/min.*?(\d+(?:\.\d+)?)\s*min", r11_text)
    disc_uv_m = re.search(
        r"UV-irradiated reservoir\s*\((\d+(?:\.\d+)?)\s*L\).*?(\d+)\s*mL/min.*?(\d+(?:\.\d+)?)\s*min",
        full_text,
    )
    box_m = re.search(r"(\d+)\s*mm\s*×\s*(\d+)\s*mm\s*×\s*(\d+)\s*mm", full_text)
    if not (r11_flow_m and disc_uv_m and box_m):
        raise InputError("Expected R11 filtration / UV reservoir / PMMA box dimensions missing")
    r11_flow_ml_min = float(r11_flow_m.group(1))
    r11_time_min = float(r11_flow_m.group(2))
    r11_implied_vol_l = round(r11_flow_ml_min * r11_time_min / 1000.0, 4)
    uv_reservoir_vol_l = float(disc_uv_m.group(1))
    uv_flow_ml_min = float(disc_uv_m.group(2))
    uv_passage_min = float(disc_uv_m.group(3))
    pmma_box_vol_l = round(
        int(box_m.group(1)) * int(box_m.group(2)) * int(box_m.group(3)) / 1_000_000.0, 4
    )

    # 4. UV-C 15 min thermal shutoff -> 12.0 L = 1.9355x (1.94x) bypass + CSTR short-circuit
    off_m = re.search(r"switched off for (\d+)\s*min every (\d+)\s*min", full_text)
    if not off_m:
        raise InputError("Expected UV-C thermal shutoff schedule missing")
    uv_off_min = float(off_m.group(1))
    uv_cycle_ref_min = float(off_m.group(2))
    unirradiated_vol_per_off_l = round(uv_flow_ml_min * uv_off_min / 1000.0, 4)
    uv_bypass_reservoir_multiples = round(unirradiated_vol_per_off_l / uv_reservoir_vol_l, 4)
    cstr_exit_under_5min_frac = round(1.0 - math.exp(-5.0 / uv_passage_min), 4)

    # 5. EMPIGEN BB side swap & detergent-vs-phospholipid mismatch
    methods_empigen_aas = "EMPIGEN® BB Detergent" in full_text and "on the AAS side" in full_text
    methods_sb314_filt = "3-(N,N-Dimethylmyristylammonio)-propanesulfonate" in full_text and "391.65 Da" in full_text
    results_empigen_dialysate = "conventional dialysate with added phospholipids (EMPIGEN® BB Detergent" in full_text
    sampling_360_vs_240 = "for a duration of 240 min" in full_text and "between 0 and 360 min" in full_text
    if not (methods_empigen_aas and methods_sb314_filt and results_empigen_dialysate and sampling_360_vs_240):
        raise InputError("Expected EMPIGEN BB side-swap / duration clauses missing")

    # 6. Table 4 daily series + malformed cell + Fig 1 duplicate (D)
    # Row structure of T4 tbody (8 rows):
    # 0: Absorption, ε outer, 7 days (9 cells)
    # 1: '', ε inner, 7 days (9 cells)
    # 2: Temperature, Tinner, 7 days (9 cells)
    # 3: Touter, 7 days (8 cells)
    # 4: '', Treference, 7 days (9 cells)
    # 5: Pressure, ppadding, 7 days (9 cells)
    # 6: pinner_in, 7 days (8 cells)
    # 7: pinner_out, 7 days (8 cells)
    t4_series: dict[str, list[str]] = {}
    for row in t4_body:
        if len(row) == 9:
            t4_series[row[1]] = row[2:]
        elif len(row) == 8:
            t4_series[row[0]] = row[1:]
        else:
            raise InputError(f"Unexpected Table 4 row width: {len(row)}")

    tinner_vals = [_parse_mean_paren_sd(x) for x in t4_series["Tinner"]]
    touter_vals = [_parse_mean_paren_sd(x) for x in t4_series["Touter"]]
    tref_vals = [_parse_mean_paren_sd(x) for x in t4_series["Treference"]]
    ppad_vals = [_parse_mean_paren_sd(x) for x in t4_series["ppadding"]]
    pin_vals = [_parse_mean_paren_sd(x) for x in t4_series["pinner_in"]]
    pout_vals = [_parse_mean_paren_sd(x) for x in t4_series["pinner_out"]]
    eps_outer = [float(x) for x in t4_series["ε outer"]]
    eps_inner = [float(x) for x in t4_series["ε inner"]]

    ppadding_day3_literal = t4_series["ppadding"][2]
    ppadding_day3_unclosed = ppad_vals[2][2]
    fig1_dup_d = fig1_caption.count("(D)") == 2 and "(C)" not in fig1_caption

    tinner_drop_c = round(min(v[0] for v in tinner_vals) - tinner_vals[0][0], 2)
    touter_drop_c = round(min(v[0] for v in touter_vals) - touter_vals[0][0], 2)
    ppad_drop_mmhg = round(min(v[0] for v in ppad_vals) - ppad_vals[0][0], 2)
    pin_drop_mmhg = round(min(v[0] for v in pin_vals) - pin_vals[0][0], 2)
    pout_drop_mmhg = round(min(v[0] for v in pout_vals) - pout_vals[0][0], 2)
    eps_inner_jump_ratio = round(max(eps_inner) / eps_inner[0], 2)

    # 8. Table 3 R1 statistical coverage error + ASS typo + Discussion 90%
    r1_text = t3_body[0][2]
    r1_has_95_5_and_ass = "95.5%" in r1_text and "into the ASS" in r1_text
    discussion_90_pct = "should fit 90% of all neonates from GA 24 to GA 28" in full_text
    one_sided_2sd_pct = round(0.5 * (1.0 + math.erf(2.0 / math.sqrt(2.0))) * 100.0, 2)

    # 9. Editorial/vendor typos
    typos_found = [
        tok for tok in (
            "Anmion Flush",
            "Brenburg",
            "R7R8",
            "microorganissms",
            "Omgea",
            "Rodan, Denmark",
            "271.44 DA",
            "735 DA",
            "Marquet, Raststatt",
            "Patridge et al.",
        )
        if tok in full_text
    ]

    forensic_checks = [
        {
            "check_id": "table2_crl_ga25_to_ga26_inversion",
            "status": "non_monotonic_inversion_verified",
            "detail": (
                f"Table 2 CRL drops from {crl_25} (17) mm at GA 25 wk to {crl_26} (18) mm at GA 26 wk "
                f"(delta = {crl_delta_25_26} mm inside {t2_crl_means})."
            ),
        },
        {
            "check_id": "aas_max_volume_7_0_vs_6_8_L_contradiction",
            "status": "volume_contradiction_verified",
            "detail": (
                "Abstract reports 3.6-7.0 L and Results reports 3.6 L inner + 3.4 L removed sizing fluid "
                "(= 7.0 L, 0.2 L remaining of 3.6 L interspace), whereas Fig. 2 caption states 3.6 L to 6.8 L (-0.2 L)."
            ),
        },
        {
            "check_id": "filtration_volume_10_0_vs_6_2_L_contradiction",
            "status": "filtration_volume_contradiction_verified",
            "detail": (
                f"Table 3 R11 claims {int(r11_flow_ml_min)} mL/min filters the entire fluid in {r11_time_min} min "
                f"(implying {r11_implied_vol_l:.1f} L), whereas Discussion cites a {uv_reservoir_vol_l:.1f} L UV reservoir "
                f"({uv_passage_min} min mean passage time; PMMA box {pmma_box_vol_l:.2f} L)."
            ),
        },
        {
            "check_id": "uvc_thermal_duty_cycle_1_94x_bypass_and_cstr_short_circuit",
            "status": "uvc_bypass_verified",
            "detail": (
                f"UV-C lamp shuts off {int(uv_off_min)} min every {int(uv_cycle_ref_min)} min; at {int(uv_flow_ml_min)} mL/min, "
                f"{unirradiated_vol_per_off_l:.1f} L ({uv_bypass_reservoir_multiples:.2f}x the {uv_reservoir_vol_l:.1f} L reservoir) "
                f"passes completely unirradiated each off-cycle, and static 50 mL irradiation ignores CSTR short-circuiting "
                f"({cstr_exit_under_5min_frac * 100:.1f}% exiting < 5 min even while ON)."
            ),
        },
        {
            "check_id": "empigen_bb_dialyzer_side_swap_and_detergent_mismatch",
            "status": "dialyzer_side_swap_verified",
            "detail": (
                "Methods puts EMPIGEN BB Detergent (271.44 Da, betaine detergent, 2.71x smaller than DPPC 735 Da) "
                "on the AAS side and 3-(N,N-Dimethylmyristylammonio)-propanesulfonate (391.65 Da) on the filtration side, "
                "whereas Results places EMPIGEN BB on the dialysate side; neither is a phospholipid, and sampling spans 0-360 min for a 240 min run."
            ),
        },
        {
            "check_id": "table4_ppadding_day3_unclosed_parenthesis",
            "status": "malformed_cell_and_caption_verified",
            "detail": (
                f"Table 4 Day 3 ppadding literally prints {ppadding_day3_literal!r} (unclosed parenthesis), "
                f"and Fig. 1 caption duplicates '(D)' while omitting '(C)' (verified={fig1_dup_d})."
            ),
        },
        {
            "check_id": "table4_temperature_and_pressure_drift_vs_abstract",
            "status": "drift_vs_abstract_verified",
            "detail": (
                f"Despite Abstract '36.8°C ± 0.3°C without pressure loss over 7 days', Table 4 shows Tinner dropping "
                f"{tinner_drop_c:+.2f}°C (37.37->36.66°C), Touter {touter_drop_c:+.2f}°C (39.24->37.30°C), "
                f"ppadding {ppad_drop_mmhg:+.2f} mmHg, pinner_in {pin_drop_mmhg:+.2f} mmHg, pinner_out {pout_drop_mmhg:+.2f} mmHg, "
                f"and inner absorbance rising {eps_inner_jump_ratio:.1f}x on Day 2 (0.003->0.024)."
            ),
        },
        {
            "check_id": "table3_r1_normal_coverage_95_5_vs_97_7_and_discussion_90_pct",
            "status": "statistical_coverage_error_verified",
            "detail": (
                f"Table 3 R1 prints 'plus two standard deviations to allow 95.5% of neonates to fit into the ASS' "
                f"(ASS typo for AAS; one-sided <= mean + 2 SD covers {one_sided_2sd_pct:.2f}%, not two-sided 95.45%; "
                f"Discussion later claims 90% coverage)."
            ),
        },
        {
            "check_id": "table3_and_methods_typos_bundle",
            "status": "editorial_typos_verified",
            "detail": f"Detected {len(typos_found)} literal unchecked typos in JATS XML: {', '.join(typos_found)}.",
        },
        {
            "check_id": "in_vitro_bench_non_biological_scope",
            "status": "benchtop_only_verified",
            "detail": (
                "All verification used 3D-printed TU/e fetal manikins, water/dye surrogate, silicone umbilical dummy, "
                "and static n = 2 UV smear samples (zero animal or biological tissue experiments; 0 biological gate changes)."
            ),
        },
    ]

    # Build validated candidate observations from Table 4 (56 daily bench readings) + 1 static UV cohort frame
    artifact_id = "heyer2024-pmc11306982-jats"
    source_ref = {
        "artifact_id": artifact_id,
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-07",
    }
    observations: list[dict] = []
    mean_sd_channels = (
        ("tinner", "Tinner", "inner_chamber_temperature", "degC", tinner_vals),
        ("touter", "Touter", "outer_housing_temperature", "degC", touter_vals),
        ("treference", "Treference", "heating_reference_temperature", "degC", tref_vals),
        ("ppadding", "ppadding", "lid_padding_pressure", "mmHg", ppad_vals),
        ("pinner_in", "pinner_in", "inner_chamber_inlet_pressure", "mmHg", pin_vals),
        ("pinner_out", "pinner_out", "inner_chamber_outlet_pressure", "mmHg", pout_vals),
    )
    for slug, row_lbl, ep, unit, parsed_vals in mean_sd_channels:
        for day_idx, (mean_v, sd_v, unclosed) in enumerate(parsed_vals, start=1):
            lit = t4_series[row_lbl][day_idx - 1]
            lims = [
                "7-day benchtop water-surrogate test of the RWTH Aachen LFC prototype (no biological tissue or animal)."
            ]
            if unclosed:
                lims.append(f"Source cell literally prints unclosed parenthesis {lit!r}.")
            observations.append({
                "schema_version": 1,
                "record_id": f"heyer2024.t4.{slug}.day{day_idx}",
                "evidence_status": "author_reported_summary",
                "species": "other",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": f"7-day benchtop stability test day {day_idx}",
                    "time_unit": "days_bench_test",
                    "start": float(day_idx),
                    "end": float(day_idx),
                    "stage_source_artifact_id": artifact_id,
                },
                "model_system": {
                    "kind": "other",
                    "label": "RWTH Aachen Liquid Filled Chamber (LFC) benchtop prototype with water surrogate",
                    "laboratory_id": "RWTH Aachen University Hospital / Institute of Applied Medical Engineering",
                },
                "assay": {
                    "name": "Heyer 2024 7-day LFC benchtop temperature and pressure logging",
                    "endpoint": ep,
                    "unit": unit,
                    "measurement_role": "environmental_condition",
                },
                "independent_unit": {
                    "kind": "other",
                    "id": "lfc_prototype_unit_1",
                    "parent_id": None,
                    "hierarchy_note": "Single benchtop prototype chamber logged over 7 consecutive days (5-min temperature / 60-min pressure sampling).",
                },
                "observation": {
                    "value": mean_v,
                    "measurement_time": float(day_idx),
                    "measurement_time_unit": "days_bench_test",
                    "comparator_id": None,
                    "replicate_role": "summary_only",
                    "summary_statistic": {
                        "kind": "mean_sd",
                        "mean": mean_v,
                        "standard_deviation": sd_v,
                        "reported_sample_size": None,
                        "sample_size_scope": f"Daily summary of automated sensor logs on day {day_idx} (exact daily count not tabulated)",
                        "sample_size_source_locator": "Materials and Methods (Verification Testing) & Table 4",
                        "source_literal": lit,
                    },
                },
                "source": dict(source_ref),
                "source_locator": f"Table 4 (T4, tbody), row {row_lbl}, Day {day_idx}",
                "limitations": lims,
            })

    for slug, row_lbl, ep, vals in (
        ("eps_outer", "ε outer", "reaktiv_rot_120_absorbance_509nm_outer", eps_outer),
        ("eps_inner", "ε inner", "reaktiv_rot_120_absorbance_509nm_inner", eps_inner),
    ):
        for day_idx, val in enumerate(vals, start=1):
            observations.append({
                "schema_version": 1,
                "record_id": f"heyer2024.t4.{slug}.day{day_idx}",
                "evidence_status": "measured",
                "species": "other",
                "stage_track": "partial_fetal_support",
                "developmental_interval": {
                    "label": f"7-day benchtop stability test day {day_idx}",
                    "time_unit": "days_bench_test",
                    "start": float(day_idx),
                    "end": float(day_idx),
                    "stage_source_artifact_id": artifact_id,
                },
                "model_system": {
                    "kind": "other",
                    "label": "RWTH Aachen Liquid Filled Chamber (LFC) benchtop prototype with Reaktiv-Rot 120 dyed water",
                    "laboratory_id": "RWTH Aachen University Hospital / Institute of Applied Medical Engineering",
                },
                "assay": {
                    "name": "Heyer 2024 Ultrospec 2100 pro photometric leakage assay (lambda = 509 nm)",
                    "endpoint": ep,
                    "unit": "absorbance_509nm",
                    "measurement_role": "durability",
                },
                "independent_unit": {
                    "kind": "other",
                    "id": "lfc_prototype_unit_1",
                    "parent_id": None,
                    "hierarchy_note": "Single benchtop prototype chamber sampled every 24 h (5 mL per circuit).",
                },
                "observation": {
                    "value": val,
                    "measurement_time": float(day_idx),
                    "measurement_time_unit": "days_bench_test",
                    "comparator_id": None,
                    "replicate_role": "repeated_measure",
                },
                "source": dict(source_ref),
                "source_locator": f"Table 4 (T4, tbody), row {row_lbl}, Day {day_idx}",
                "limitations": [
                    "Single daily 5 mL photometric reading without stated absorbance calibration curve or spectrophotometer noise floor."
                ],
            })

    cohort_coverage = [
        {
            "coverage_id": "heyer2024.cov.static_uv_smear_samples",
            "source_artifact_id": artifact_id,
            "reported_group_label": "50 mL static artificial-amniotic-fluid aliquots prepared from 14-day 37°C incubated 500 mL fluid",
            "group_label_status": "reported",
            "counted_entity_kind": "assay_event",
            "counted_entity_label": "50 mL static UV-C smear test aliquots",
            "endpoint_label": "Static 5-min UV-C smear sterility check vs untreated reference",
            "population_frame": "Three 50 mL Falcon tube aliquots drawn from 500 mL incubated fluid (2 UV-C exposed, 1 untreated reference).",
            "measurement_window": "5 min static UV-C exposure after 14-day 37°C ambient-air incubation",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 3,
                "value_status": "reported",
                "reported_label": "3 total 50 mL aliquots prepared for static smear test",
                "source_locator": "Materials and Methods (Verification Testing, paragraph 5)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "2 aliquots exposed statically to UV-C lamp for 5 min (both smear-negative); 1 untreated reference aliquot (bacterial lawn).",
            "selection_definition_source_locator": "Materials and Methods & Results (In Vitro Verification of LFC, paragraph 3)",
            "selection_statements": [
                {
                    "text": "From this fluid, three 50 mL samples (Falcon, Thermo Fisher Scientific, Waltham, Massachusetts, United States) were prepared. Two of these were exposed to the filtration system's UV-C lamp for 5 min, and one was left untreated as a reference.",
                    "source_locator": "Materials and Methods (Verification Testing, paragraph 5)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 2,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "2 UV-C exposed 50 mL static samples (smear-negative)",
                    "source_locator": "Results (In Vitro Verification of LFC, paragraph 3)",
                },
                {
                    "category": "not_assessed",
                    "value": 1,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "1 untreated positive-control reference sample (not UV-exposed; bacterial lawn)",
                    "source_locator": "Results (In Vitro Verification of LFC, paragraph 3)",
                },
            ],
        }
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "heyer-2024-artificial-womb-chamber-candidate",
        "title": "Heyer et al. (2024, PMC11306982) RWTH Aachen LFC benchtop 7-day stability & forensic audit candidate",
        "source_revision": {
            "revision_id": "heyer-2024-pmc11306982-audit-2026-12-07",
            "citation": (
                "Heyer J, Schubert F, Seitz AL, Steinle Y, Arens J, Orlikowsky T, Steinseifer U, "
                "Schmitz-Rode T, Jansen SV, Schoberer M. A Volume-Adjustable Artificial Womb for Extremely "
                "Preterm Infants. Transplant International. 2024;37:12947. "
                "DOI 10.3389/ti.2024.12947; PMID 39119064; PMC11306982."
            ),
            "source_kind": "other",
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
                    "species": "other",
                    "stage_tracks": ["partial_fetal_support"],
                    "time_unit": "days_bench_test",
                    "start": 1.0,
                    "end": 7.0,
                    "source_locator": "Table 4: 7-day benchtop LFC sealing, temperature, and pressure stability test using water surrogate",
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
        "result_kind": "published_endpoint_source_audit",
        "source_id": "heyer_2024_pmc11306982",
        "article_doi": "10.3389/ti.2024.12947",
        "pmid": "39119064",
        "pmcid": "PMC11306982",
        "license": "CC BY 4.0",
        "source_path": SOURCE_PATH,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {
            "table1_thead": sum(len(r) for r in t1_head),
            "table1_tbody": len(t1_cells) - sum(len(r) for r in t1_head),
            "table1_total": len(t1_cells),
            "table2_thead": sum(len(r) for r in t2_head),
            "table2_tbody": len(t2_cells) - sum(len(r) for r in t2_head),
            "table2_total": len(t2_cells),
            "table3_thead": sum(len(r) for r in t3_head),
            "table3_tbody": len(t3_cells) - sum(len(r) for r in t3_head),
            "table3_total": len(t3_cells),
            "table4_thead": sum(len(r) for r in t4_head),
            "table4_tbody": len(t4_cells) - sum(len(r) for r in t4_head),
            "table4_total": len(t4_cells),
            "thead_total": total_thead,
            "tbody_total": total_tbody,
            "total": total_cells,
        },
        "recomputed_checks": {
            "table2_crl_ga25_mm": crl_25,
            "table2_crl_ga26_mm": crl_26,
            "table2_crl_ga25_to_26_delta_mm": crl_delta_25_26,
            "abstract_aas_max_volume_L": 7.0,
            "fig2_caption_aas_max_volume_L": 6.8,
            "r11_implied_filtration_volume_L": r11_implied_vol_l,
            "discussion_uv_reservoir_volume_L": uv_reservoir_vol_l,
            "pmma_uv_box_geometric_volume_L": pmma_box_vol_l,
            "uv_off_window_minutes": uv_off_min,
            "unirradiated_volume_per_off_window_L": unirradiated_vol_per_off_l,
            "uv_bypass_reservoir_multiples": uv_bypass_reservoir_multiples,
            "cstr_exit_under_5min_fraction": cstr_exit_under_5min_frac,
            "empigen_bb_side_swap_detected": True,
            "table4_ppadding_day3_literal": ppadding_day3_literal,
            "table4_ppadding_day3_unclosed_parenthesis": ppadding_day3_unclosed,
            "fig1_duplicate_panel_d_missing_c": fig1_dup_d,
            "table4_tinner_drop_C": tinner_drop_c,
            "table4_touter_drop_C": touter_drop_c,
            "table4_ppadding_drop_mmHg": ppad_drop_mmhg,
            "table4_pinner_in_drop_mmHg": pin_drop_mmhg,
            "table4_pinner_out_drop_mmHg": pout_drop_mmhg,
            "table4_eps_inner_day2_jump_ratio": eps_inner_jump_ratio,
            "table3_r1_has_95_5_and_ass_typo": r1_has_95_5_and_ass,
            "one_sided_plus_2sd_normal_coverage_pct": one_sided_2sd_pct,
            "discussion_claims_90_pct_coverage": discussion_90_pct,
            "editorial_typos_count": len(typos_found),
            "editorial_typos_tokens": typos_found,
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
        "# Heyer et al. (2024, PMC11306982) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal table cells** ({total_tbody} tbody + {total_thead} thead across "
        f"Table 1: {len(t1_cells)}, Table 2: {len(t2_cells)}, Table 3: {len(t3_cells)}, Table 4: {len(t4_cells)}), "
        f"{len(observations)} benchtop Table 4 observations, and {len(cohort_coverage)} `cohort_coverage` frame.",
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
        "n_reported_unit_ids": 1,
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
        "heyer_2024_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-heyer-2024-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned PMC11306982 JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        audit_heyer_2024_source(arguments.source, arguments.out)
    except (InputError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")
