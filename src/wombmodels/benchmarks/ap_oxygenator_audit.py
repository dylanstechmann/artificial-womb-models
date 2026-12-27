"""Wave D Module 3A: Artificial Placenta Oxygenator, Cannulation Hydraulics & Hemolysis Benchmark.

Authorized under Decision D29 (living subpackage ``src/wombmodels/benchmarks/``;
100% Python standard library, Python 3.10+). Evaluates mechanistic membrane gas
exchange (Hill+Bohr O2, Davenport+Haldane CO2, Sherwood-Graetz + Barrer film
and membrane permeances, closed-form NTU-epsilon + 1D axial RK4 ODE), laminar
umbilical-cannulation hydraulics (VA vs VAA, term vs periviable allometric
scaling wall), wall-shear hemolysis power-law envelopes & exact ASTM F1841 NIH,
and multi-objective Pareto design frontiers.

Supports two cleanly separated execution modes:
1. **Default clean-checkout mode** (no optional external paths supplied):
   Reads only tracked repository anchors under ``config/observations/``
   (Schubert 2026 A-Maze-Ox, Omecinski 2023 Preemie-Ox, Assali 1960 early-human
   Fick uptake, Bonds 1986 combined FPU CO2, plus explicit qualitative-only
   exclusion of Weiner 1992). Never consults ``artifacts/``.
2. **Opt-in local forensic extension mode** (explicit ``--hoyos-xml``,
   ``--blauvelt-xml``, ``--blauvelt-docx``, ``--schubert-xml``,
   ``--heyer2025-xml``, and/or ``--heyer2026-xml``):
   Ingests locally pinned XML/DOCX files through bounded, DTD/entity-safe
   pure-stdlib readers without committing or redistributing third-party bytes.

Personal hobby and learning project with visible AI-assisted software
development; full credit to all cited primary authors and dataset creators.
Engineering benchmark only — establishes NO clinical setpoints, NO biological
validation, NO procurement authorization, and advances 0 biological/clinical
gates.
"""
from __future__ import annotations

import io
import math
import re
import statistics
import zipfile
from pathlib import Path
from typing import Mapping
import xml.etree.ElementTree as ET

from ..artifacts import (
    D29_TRACKED_INPUT_PATHS,
    MAX_JSON_BYTES,
    InputError,
    VerificationGateError,
    csv_bytes,
    json_bytes,
    publish_bundle,
    sha256,
)
from ..engineering import ap_oxygenator_hydraulics as ap
from ..physics._stats import critical_pearson_r, pearson_r_two_tailed_p, two_tailed_t_pvalue
from ._io import (
    build_d29_provenance,
    fmt_opt,
    is_under_artifacts_dir,
    neutralize_csv_formula,
    parse_finite_float,
    parse_safe_xml_bytes,
    preflight_regular_file,
    read_bounded_file,
    read_bounded_json_object,
    read_bounded_zip_member,
    resolve_validated_repo_root,
    sanitize_md_inline,
    validate_zip_archive,
)

RESULT_KIND = "dimensional_ap_oxygenator_benchmark"  # SECRETS-GUARD-IGNORE: public bundle kind identifier, not a credential

SCHUBERT_REL = Path(D29_TRACKED_INPUT_PATHS["schubert"])
OMECINSKI_REL = Path(D29_TRACKED_INPUT_PATHS["omecinski"])
ASSALI_REL = Path(D29_TRACKED_INPUT_PATHS["assali"])
BONDS_REL = Path(D29_TRACKED_INPUT_PATHS["bonds"])
WEINER_REL = Path(D29_TRACKED_INPUT_PATHS["weiner"])

MAX_XML_BYTES = 4_000_000
MAX_DOCX_BYTES = 20_000_000
MAX_DOCX_ENTRIES = 128
MAX_DOCX_UNCOMPRESSED = 30_000_000
MAX_DOCX_MEMBER = 10_000_000
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

PARETO_COLUMNS: tuple[str, ...] = (
    "reference_flow_label",
    "blood_flow_mL_min",
    "design_id",
    "membrane_kind",
    "cannulation_mode",
    "exchange_area_m2",
    "hydraulic_diameter_um",
    "oxygenator_priming_volume_mL",
    "circuit_priming_volume_mL",
    "oxygenator_delta_p_mmHg",
    "total_delta_p_mmHg",
    "o2_transfer_mL_per_L",
    "o2_transfer_mL_per_min",
    "co2_removal_mL_per_min",
    "outlet_so2_pct",
    "outlet_pco2_mmHg",
    "hemolysis_hi_zhang_single_pass",
    "hemolysis_hi_heuser_single_pass",
    "hemolysis_hi_giersiepen_single_pass",
    "predicted_nih_zhang_g_per_100L",
    "predicted_nih_giersiepen_g_per_100L",
    "hemolysis_loop_saturated_zhang",
    "hemolysis_loop_saturated_giersiepen",
    "pareto_non_dominated",
    "stiffness_auto_refined",
)

SPECIES_SENSITIVITY_COLUMNS: tuple[str, ...] = (
    "geometry_mode",
    "exchange_area_m2",
    "blood_flow_mL_min",
    "profile_id",
    "inlet_po2_mmHg",
    "inlet_so2_pct",
    "inlet_pco2_mmHg",
    "outlet_po2_mmHg",
    "outlet_so2_pct",
    "outlet_pco2_mmHg",
    "o2_transfer_mL_per_L",
    "o2_transfer_mL_per_min",
    "co2_removal_mL_per_L",
    "co2_removal_mL_per_min",
    "o2_mass_balance_rel_residual",
    "co2_mass_balance_rel_residual",
    "stiffness_auto_refined",
)

VERIFICATION_COLUMNS: tuple[str, ...] = (
    "case",
    "passed",
    "threshold",
    "summary_detail",
)


def _xml_text(node: ET.Element) -> str:
    return " ".join("".join(node.itertext()).split())


def _cond_map(obs: Mapping[str, object]) -> dict[str, object]:
    out: dict[str, object] = {}
    inner = obs.get("observation")
    if isinstance(inner, dict):
        for item in inner.get("measurement_conditions", []):
            if isinstance(item, dict) and isinstance(item.get("name"), str):
                out[item["name"]] = item.get("value")
    return out


# ---------------------------------------------------------------------------
# Tracked clean-checkout empirical anchor parsers
# ---------------------------------------------------------------------------


def _parse_int_cell(text: str, label: str, *, max_abs: int = 1_000_000) -> int:
    if not isinstance(text, str):
        raise InputError(f"Non-integer {label}: {text!r}")
    cleaned = text.replace(",", "").strip()
    digits = cleaned[1:] if cleaned[:1] in ("+", "-") else cleaned
    if not digits or not digits.isascii() or not digits.isdigit():
        raise InputError(f"Non-integer {label}: {text!r}")
    digits_nz = digits.lstrip("0") or "0"
    if len(digits_nz) > len(str(max_abs)):
        raise InputError(f"{label} exceeds integer bound (+/-{max_abs}): {len(digits_nz)} digits")
    try:
        val = int(cleaned)
    except (TypeError, ValueError) as exc:
        raise InputError(f"Non-integer {label}: {text!r}") from exc
    if abs(val) > max_abs:
        raise InputError(f"{label} exceeds integer bound (+/-{max_abs}): {val}")
    return val


def analyze_tracked_schubert_anchor(dataset: dict) -> dict[str, object]:
    """Analyze tracked Schubert 2026 A-Maze-Ox porcine-blood operating points & hydraulics."""
    o2_points: list[dict[str, object]] = []
    dp_dc_50: float | None = None
    dp_limit_exceeded_flow: float | None = None

    for rec in dataset.get("observations", []):
        if not isinstance(rec, dict):
            continue
        rid = str(rec.get("record_id", ""))
        obs_obj = rec.get("observation")
        val = obs_obj.get("value") if isinstance(obs_obj, dict) else None
        conds = _cond_map(rec)
        if rid.startswith("amazeox-o2-transfer-"):
            mode = str(conds.get("operating_mode", ""))
            flow = parse_finite_float(conds.get("blood_flow_rate"), f"{rid}.blood_flow_rate")
            ot = parse_finite_float(val, f"{rid}.value")
            if flow <= 0.0 or ot <= 0.0:
                raise InputError(f"Schubert 2026 record {rid} must have positive flow and O2 transfer")
            o2_points.append({
                "record_id": rid,
                "operating_mode": mode,
                "blood_flow_mL_min": flow,
                "reported_ot_mL_O2_per_L": ot,
                "reported_otr_mL_O2_per_min": round(ot * flow / 1000.0, 4),
            })
        elif rid == "amazeox-pressure-drop-dc-50":
            dp_dc_50 = parse_finite_float(val, f"{rid}.value")
        elif rid == "amazeox-pressure-limit-exceeded-dc-90":
            dp_limit_exceeded_flow = parse_finite_float(val, f"{rid}.value")

    if len(o2_points) != 5 or dp_dc_50 is None or dp_dc_50 <= 0.0 or dp_limit_exceeded_flow is None:
        raise InputError("Tracked Schubert 2026 candidate missing expected 5 O2 points or 2 hydraulic records")

    # SC -> DC switching gain at 125 mL/min
    sc125 = next(
        (p for p in o2_points if p["operating_mode"] == "SC" and p["blood_flow_mL_min"] == 125.0),
        None,
    )
    dc125 = next(
        (p for p in o2_points if p["operating_mode"] == "DC" and p["blood_flow_mL_min"] == 125.0),
        None,
    )
    if sc125 is None or dc125 is None:
        raise InputError("Tracked Schubert 2026 candidate missing SC/DC operating points at 125 mL/min")
    sc_to_dc_gain_pct = (dc125["reported_ot_mL_O2_per_L"] - sc125["reported_ot_mL_O2_per_L"]) / sc125["reported_ot_mL_O2_per_L"] * 100.0
    # Ideal area doubling with zero internal shunt gives ~100% O2 transfer gain in mass-transfer-limited regime;
    # observed +57.10% implies ~21.45% fractional area effectiveness shortfall (consistent with authors' wall-shunt hypothesis)
    implied_area_shortfall_fraction = max(0.0, 1.0 - (dc125["reported_ot_mL_O2_per_L"] / (2.0 * sc125["reported_ot_mL_O2_per_L"])))

    # Mechanistic comparison using adult porcine ISO 7199 blood (46.71 mmHg inlet pO2, 45 mmHg pCO2)
    porcine = ap.BLOOD_PROFILES["adult_porcine_iso7199"]
    sc_geom = ap.OxygenatorGeometry(
        name="amazeox_sc_reference",
        membrane_kind="hollow_fiber_pmp",
        exchange_area_m2=0.065,
        priming_volume_mL=5.0,
        hydraulic_diameter_m=280e-6,
        blood_path_length_m=0.035,
        membrane_thickness_m=50e-6,
        membrane_permeability_o2_barrer=120.0,
        membrane_permeability_co2_barrer=520.0,
        pressure_tortuosity_factor=2.5,
    )
    dc_geom = ap.OxygenatorGeometry(
        name="amazeox_dc_reference",
        membrane_kind="hollow_fiber_pmp",
        exchange_area_m2=0.130,
        priming_volume_mL=10.0,
        hydraulic_diameter_m=280e-6,
        blood_path_length_m=0.035,
        membrane_thickness_m=50e-6,
        membrane_permeability_o2_barrer=120.0,
        membrane_permeability_co2_barrer=520.0,
        shunt_bypass_fraction=round(implied_area_shortfall_fraction, 4),
        pressure_tortuosity_factor=2.5,
    )
    for pt in o2_points:
        g = sc_geom if pt["operating_mode"] == "SC" else dc_geom
        sim = ap.solve_oxygenator_axial_ode(
            g,
            porcine,
            blood_flow_mL_min=float(pt["blood_flow_mL_min"]),
            sweep_flow_mL_min=2.0 * float(pt["blood_flow_mL_min"]),
            inlet_po2_mmHg=46.71,
            inlet_pco2_mmHg=45.0,
            n_steps=40,
        )
        pt["mechanistic_porcine_ot_mL_O2_per_L"] = round(float(sim["o2_transfer_mL_per_L"]), 4)
        # Effective apparent KA [mL O2 / (s * mmHg)] assuming ~650 mmHg mean gas-blood driving delta-pO2
        otr_mL_s = float(pt["reported_otr_mL_O2_per_min"]) / 60.0
        pt["apparent_ka_o2_mL_s_mmHg"] = round(otr_mL_s / 650.0, 8)

    dc_resistance_mmHg_per_L_min = dp_dc_50 / (50.0 / 1000.0)
    linear_projected_flow_at_20_mmHg = (20.0 / dp_dc_50) * 50.0

    return {
        "dataset_id": dataset.get("dataset_id"),
        "species_tested": "adult_abattoir_porcine_blood_iso7199_in_vitro",
        "n_feasibility_tests": 1,
        "o2_operating_points": o2_points,
        "sc_to_dc_125_gain_pct_recomputed": round(sc_to_dc_gain_pct, 2),
        "implied_dc_area_shortfall_fraction": round(implied_area_shortfall_fraction, 4),
        "dc_dp_50_mL_min_mmHg": dp_dc_50,
        "dc_resistance_at_50_mmHg_per_L_min": round(dc_resistance_mmHg_per_L_min, 2),
        "linear_projected_20mmHg_flow_mL_min": round(linear_projected_flow_at_20_mmHg, 2),
        "reported_20mmHg_exceeded_flow_mL_min": dp_limit_exceeded_flow,
        "condition_unit_mismatch_preserved": "Results text prints 45.4 mmHg at '190 mmHg' vs Methods 50-190 mL/min sweep",
    }


def analyze_tracked_omecinski_anchor(dataset: dict) -> dict[str, object]:
    """Analyze tracked Omecinski 2023 Preemie-Ox adult-bovine in-vitro anchor."""
    by_id = {str(r.get("record_id")): r for r in dataset.get("observations", []) if isinstance(r, dict)}
    required_ids = (
        "omecinski2023-preemieox-vco2-aggregate",
        "omecinski2023-preemieox-blood-flow-context",
        "omecinski2023-preemieox-oxygen-saturation-summary",
        "omecinski2023-preemieox-resistance-summary",
        "omecinski2023-preemieox-priming-volume",
    )
    missing = [rid for rid in required_ids if rid not in by_id]
    if missing:
        raise InputError(f"Tracked Omecinski 2023 candidate missing records: {', '.join(missing)}")
    vco2 = parse_finite_float(by_id["omecinski2023-preemieox-vco2-aggregate"].get("observation", {}).get("value"), "omecinski vco2")
    q_ml_min = parse_finite_float(by_id["omecinski2023-preemieox-blood-flow-context"].get("observation", {}).get("value"), "omecinski blood_flow")
    so2_pct = parse_finite_float(by_id["omecinski2023-preemieox-oxygen-saturation-summary"].get("observation", {}).get("value"), "omecinski so2")
    r_mmHg_L_min = parse_finite_float(by_id["omecinski2023-preemieox-resistance-summary"].get("observation", {}).get("value"), "omecinski resistance")
    prime_mL = parse_finite_float(by_id["omecinski2023-preemieox-priming-volume"].get("observation", {}).get("value"), "omecinski prime")
    if q_ml_min <= 0.0:
        raise InputError(f"Omecinski 2023 blood flow must be positive, got {q_ml_min}")

    return {
        "dataset_id": dataset.get("dataset_id"),
        "species_tested": "adult_bovine_blood_in_vitro_and_fluid_analogue",
        "reported_vco2_mL_min": vco2,
        "reported_blood_flow_mL_min": q_ml_min,
        "implied_co2_removal_mL_per_L_blood": round(vco2 / (q_ml_min / 1000.0), 3),
        "reported_outlet_so2_pct": so2_pct,
        "reported_resistance_mmHg_per_L_min": r_mmHg_L_min,
        "reported_priming_volume_mL": prime_mL,
        "implied_dp_at_163_mL_min_mmHg": round(r_mmHg_L_min * (q_ml_min / 1000.0), 3),
        "implied_dp_at_66p6_mL_min_mmHg": round(r_mmHg_L_min * (66.6 / 1000.0), 3),
        "limitation_note": "Aggregate summaries with unidentified +/- type and unconfirmed PMC manuscript reuse rights; adult bovine blood only.",
    }


def analyze_tracked_assali_anchor(dataset: dict) -> dict[str, object]:
    """Cross-check Assali 1960 Table II early-human hysterotomy Fick O2 uptake (8 subjects)."""
    subjects: list[dict[str, object]] = []
    for rec in dataset.get("observations", []):
        rid = str(rec.get("record_id", ""))
        if not rid.endswith("-o2-uptake-total"):
            continue
        conds = _cond_map(rec)
        ga_wk = parse_finite_float(conds.get("gestational_age"), f"{rid}.gestational_age")
        weight_g = parse_finite_float(conds.get("fetal_weight"), f"{rid}.fetal_weight")
        if weight_g <= 0.0:
            raise InputError(f"Assali 1960 record {rid} must have positive fetal_weight")
        q_uv = parse_finite_float(conds.get("umbilical_vein_flow"), f"{rid}.umbilical_vein_flow")
        s_uv = parse_finite_float(conds.get("umbilical_vein_oxygen_saturation"), f"{rid}.so2_uv")
        s_ua = parse_finite_float(conds.get("umbilical_artery_oxygen_saturation"), f"{rid}.so2_ua")
        cap = parse_finite_float(conds.get("oxygen_capacity"), f"{rid}.oxygen_capacity")  # mL O2 / 100 mL blood
        reported_vo2 = parse_finite_float(rec.get("observation", {}).get("value"), f"{rid}.value")
        # Fick O2 uptake [mL/min] = Q [mL/min] * (Cap / 100) * ((s_UV - s_UA) / 100)
        fick_vo2 = q_uv * (cap / 100.0) * ((s_uv - s_ua) / 100.0)
        subjects.append({
            "record_id": rid,
            "gestational_age_wk": ga_wk,
            "fetal_weight_g": weight_g,
            "uv_flow_mL_min": q_uv,
            "so2_uv_pct": s_uv,
            "so2_ua_pct": s_ua,
            "o2_capacity_mL_per_100mL": cap,
            "reported_vo2_mL_min": reported_vo2,
            "recomputed_fick_vo2_mL_min": round(fick_vo2, 4),
            "abs_diff_mL_min": round(abs(fick_vo2 - reported_vo2), 4),
            "vo2_per_kg_mL_min_kg": round(fick_vo2 / (weight_g / 1000.0), 3),
        })
    if len(subjects) != 8:
        raise InputError(f"Expected 8 Assali 1960 Table II subjects, found {len(subjects)}")
    return {
        "dataset_id": dataset.get("dataset_id"),
        "species": "Homo sapiens (historical 1960 hysterotomy cases; approximate under vessel spasm)",
        "n_subjects": len(subjects),
        "gestational_age_range_wk": [min(s["gestational_age_wk"] for s in subjects), max(s["gestational_age_wk"] for s in subjects)],
        "weight_range_g": [min(s["fetal_weight_g"] for s in subjects), max(s["fetal_weight_g"] for s in subjects)],
        "max_fick_rounding_diff_mL_min": round(max(s["abs_diff_mL_min"] for s in subjects), 4),
        "median_vo2_mL_min_kg": round(statistics.median(s["vo2_per_kg_mL_min_kg"] for s in subjects), 3),
        "subjects": subjects,
    }


def analyze_tracked_bonds_and_weiner_guards(bonds_ds: dict, weiner_ds: dict) -> dict[str, object]:
    """Preserve Bonds 1986 unresolved mass-denominator guard and Weiner 1992 qualitative-only exclusion."""
    b_obs_list = bonds_ds.get("observations")
    if not isinstance(b_obs_list, list) or not b_obs_list or not isinstance(b_obs_list[0], dict):
        raise InputError("Tracked Bonds 1986 candidate missing expected observations[0] object")
    b_inner = b_obs_list[0].get("observation")
    if not isinstance(b_inner, dict) or not isinstance(b_inner.get("summary_statistic"), dict):
        raise InputError("Tracked Bonds 1986 candidate missing observation summary_statistic")
    b_val = parse_finite_float(b_inner.get("value"), "bonds_1986 value")
    b_sem = parse_finite_float(b_inner["summary_statistic"].get("plus_minus"), "bonds_1986 sem")

    w_obs = weiner_ds.get("observations", [])
    numeric_w = [
        o for o in w_obs
        if isinstance(o.get("observation", {}).get("value"), (int, float))
        and not isinstance(o.get("observation", {}).get("value"), bool)
    ]
    if numeric_w:
        raise InputError("Expected Weiner 1992 candidate to contain qualitative text trends only")
    return {
        "bonds_1986_fpu_co2": {
            "dataset_id": bonds_ds.get("dataset_id"),
            "reported_value_mL_min_per_kg": b_val,
            "reported_sem": b_sem,
            "compartment": "combined_fetal_placental_unit_not_fetus_only",
            "mass_denominator_unresolved": True,
            "converted_to_absolute_mL_min": False,
            "guardrail": "Unresolved per-kg mass denominator prevents conversion to absolute fetal CO2 production mL/min.",
        },
        "weiner_1992_uv_trends": {
            "dataset_id": weiner_ds.get("dataset_id"),
            "excluded_from_numeric_fitting": True,
            "excluded_qualitative_only": True,
            "numeric_record_count": 0,
            "qualitative_trend_record_count": len(w_obs),
            "qualitative_directions": [str(o.get("record_id")) for o in w_obs],
            "guardrail": "PubMed/Ovid abstract reports directional trends only (0 numeric norms); explicitly excluded from numeric calibration.",
        },
    }


def build_species_sensitivity_table() -> list[dict[str, object]]:
    """Quantify species-separated O2/CO2 transfer across HbF vs adult porcine vs adult bovine blood."""
    rows: list[dict[str, object]] = []
    geoms = (
        (
            "SC_0p065m2",
            ap.OxygenatorGeometry(
                name="sc_0p065m2",
                membrane_kind="hollow_fiber_pmp",
                exchange_area_m2=0.065,
                priming_volume_mL=5.0,
                hydraulic_diameter_m=280e-6,
                blood_path_length_m=0.035,
                membrane_thickness_m=50e-6,
                membrane_permeability_o2_barrer=120.0,
                membrane_permeability_co2_barrer=520.0,
            ),
        ),
        (
            "DC_0p130m2",
            ap.OxygenatorGeometry(
                name="dc_0p130m2",
                membrane_kind="hollow_fiber_pmp",
                exchange_area_m2=0.130,
                priming_volume_mL=10.0,
                hydraulic_diameter_m=280e-6,
                blood_path_length_m=0.035,
                membrane_thickness_m=50e-6,
                membrane_permeability_o2_barrer=120.0,
                membrane_permeability_co2_barrer=520.0,
            ),
        ),
    )
    inlet_by_profile = {
        "human_fetal_hbf": (19.0, 51.0),
        "adult_porcine_iso7199": (46.71, 45.0),
        "adult_bovine_invitro": (40.0, 45.0),
    }
    for mode_label, geom in geoms:
        for q_flow in (50.0, 66.6, 110.4, 150.0):
            for pid, (p_o2_in, p_co2_in) in inlet_by_profile.items():
                prof = ap.BLOOD_PROFILES[pid]
                sol = ap.solve_oxygenator_axial_ode(
                    geom,
                    prof,
                    blood_flow_mL_min=q_flow,
                    sweep_flow_mL_min=2.0 * q_flow,
                    inlet_po2_mmHg=p_o2_in,
                    inlet_pco2_mmHg=p_co2_in,
                    n_steps=40,
                )
                rows.append({
                    "geometry_mode": mode_label,
                    "exchange_area_m2": geom.exchange_area_m2,
                    "blood_flow_mL_min": q_flow,
                    "profile_id": pid,
                    "inlet_po2_mmHg": p_o2_in,
                    "inlet_so2_pct": round(float(sol["inlet_so2_pct"]), 3),
                    "inlet_pco2_mmHg": p_co2_in,
                    "outlet_po2_mmHg": round(float(sol["outlet_po2_mmHg"]), 3),
                    "outlet_so2_pct": round(float(sol["outlet_so2_pct"]), 3),
                    "outlet_pco2_mmHg": round(float(sol["outlet_pco2_mmHg"]), 3),
                    "o2_transfer_mL_per_L": round(float(sol["o2_transfer_mL_per_L"]), 4),
                    "o2_transfer_mL_per_min": round(float(sol["o2_transfer_mL_per_min"]), 4),
                    "co2_removal_mL_per_L": round(float(sol["co2_removal_mL_per_L"]), 4),
                    "co2_removal_mL_per_min": round(float(sol["co2_removal_mL_per_min"]), 4),
                    "o2_mass_balance_rel_residual": float(sol["o2_mass_balance_rel_residual"]),
                    "co2_mass_balance_rel_residual": float(sol["co2_mass_balance_rel_residual"]),
                    "stiffness_auto_refined": bool(sol["stiffness_auto_refined"]),
                })
    return rows


# ---------------------------------------------------------------------------
# Opt-in local forensic extensions (bounded, DTD/entity-safe, NEVER auto-read)
# ---------------------------------------------------------------------------


_NESTED_TABLE_TAGS = frozenset({"table", "thead", "tbody", "tfoot", "tr"})


def _get_jats_table_trs(
    tw: ET.Element,
    label: str,
    *,
    max_rows: int = 2_000,
) -> tuple[list[ET.Element], list[ET.Element], list[ET.Element]]:
    """Extract direct ``<thead>``, ``<tbody>``, and ``<tfoot>``/bare ``<tr>`` elements safely.

    Rejects missing direct ``<table>``, excessive row counts, and nested table/row
    structures so recursive descendant queries cannot amplify ``_xml_text`` work.
    """
    tbl = tw.find("./table")
    if tbl is None:
        tbl = tw.find("./alternatives/table")
    if tbl is None:
        raise InputError(f"{label} table-wrap missing direct <table>")
    head_trs = tbl.findall("./thead/tr")
    body_trs = tbl.findall("./tbody/tr")
    other_trs = tbl.findall("./tfoot/tr") + tbl.findall("./tr")
    all_trs = head_trs + body_trs + other_trs
    if len(all_trs) > max_rows:
        raise InputError(f"{label} table exceeds maximum row cap ({max_rows})")
    for tr in all_trs:
        for desc in tr.iter():
            if desc is not tr and desc.tag in _NESTED_TABLE_TAGS:
                raise InputError(f"{label} table contains forbidden nested <{desc.tag}> element")
    return head_trs, body_trs, other_trs


def analyze_opt_in_hoyos_xml(xml_path: Path) -> tuple[bytes, dict[str, object]]:
    """Bounded DTD/entity-safe analysis of Hoyos Banchon 2025 (PMC12583208) Table 1 (15 cords)."""
    raw = read_bounded_file(xml_path, "Hoyos Banchon 2025 JATS XML", max_bytes=MAX_XML_BYTES)
    root = parse_safe_xml_bytes(raw, "Hoyos Banchon 2025 JATS XML", allow_external_doctype=True)
    tw = root.find(".//table-wrap[@id='T1']")
    if tw is None:
        raise InputError("Hoyos Banchon XML missing table-wrap[@id='T1']")
    _, body_trs, _ = _get_jats_table_trs(tw, "Hoyos Banchon 2025 Table 1", max_rows=64)
    if len(body_trs) != 15:
        raise InputError(f"Unexpected Hoyos Table 1 shape: {len(body_trs)} rows (expected 15x8)")
    rows = [[_xml_text(c) for c in list(tr)] for tr in body_trs]
    if any(len(r) != 8 for r in rows):
        raise InputError(f"Unexpected Hoyos Table 1 shape: {len(rows)} rows (expected 15x8)")

    measured: list[dict[str, object]] = []
    weights_g: list[int] = []
    failed_cords: list[int] = []
    for row_idx, r in enumerate(rows, start=1):
        cord_no = _parse_int_cell(r[0], f"Hoyos row {row_idx} cord_no")
        wt = _parse_int_cell(r[1], f"Hoyos row {row_idx} weight_g")
        if wt <= 0:
            raise InputError(f"Hoyos Cord #{cord_no} weight must be positive, got {wt}")
        weights_g.append(wt)
        if r[4] == "--" or r[5] == "--" or r[6] == "":
            failed_cords.append(cord_no)
            continue
        dp_v = _parse_int_cell(r[4], f"Hoyos Cord #{cord_no} dp_v")
        dp_a = _parse_int_cell(r[5], f"Hoyos Cord #{cord_no} dp_a")
        dp_tot = _parse_int_cell(r[6], f"Hoyos Cord #{cord_no} dp_tot")
        if dp_v + dp_a != dp_tot:
            raise InputError(f"Hoyos Cord #{cord_no} pressure additivity failed: {dp_v}+{dp_a}!={dp_tot}")
        measured.append({
            "cord_no": cord_no,
            "weight_g": wt,
            "dp_v_mmHg": dp_v,
            "dp_a_mmHg": dp_a,
            "dp_total_mmHg": dp_tot,
            "mode": r[7],
        })

    va = [m for m in measured if m["mode"] == "VA"]
    vaa = [m for m in measured if m["mode"] == "VAA"]
    if not va or not vaa:
        raise InputError("Hoyos Table 1 must contain at least one measured VA and one measured VAA cord")
    va_dpa = statistics.mean(int(m["dp_a_mmHg"]) for m in va)
    vaa_dpa = statistics.mean(int(m["dp_a_mmHg"]) for m in vaa)
    if va_dpa <= 0.0:
        raise InputError(f"Hoyos VA mean arterial pressure drop must be positive, got {va_dpa}")
    empirical_art_drop_pct = (vaa_dpa - va_dpa) / va_dpa * 100.0
    mean_wt = statistics.mean(weights_g)
    wall = ap.term_vs_periviable_scaling_wall(term_mass_g=mean_wt)

    return raw, {
        "n_table1_cords": len(rows),
        "n_measured_cords": len(measured),
        "failed_pressure_cords": failed_cords,
        "all_measured_additivity_exact": True,
        "mean_term_birth_weight_g": round(mean_wt, 1),
        "va_n": len(va),
        "vaa_n": len(vaa),
        "va_mean_dp_a_mmHg": round(va_dpa, 2),
        "vaa_mean_dp_a_mmHg": round(vaa_dpa, 2),
        "va_mean_dp_total_mmHg": round(statistics.mean(int(m["dp_total_mmHg"]) for m in va), 2),
        "vaa_mean_dp_total_mmHg": round(statistics.mean(int(m["dp_total_mmHg"]) for m in vaa), 2),
        "empirical_vaa_arterial_drop_pct": round(empirical_art_drop_pct, 1),
        "poiseuille_ideal_parallel_drop_pct": -50.0,
        "allometric_resistance_amplification_to_536g": round(float(wall["fixed_length_resistance_amplification_d_minus_4"]), 3),
    }


def analyze_opt_in_blauvelt_files(
    xml_path: Path | None,
    docx_path: Path | None,
) -> tuple[dict[str, bytes], dict[str, object]]:
    """Bounded DTD/entity-safe analysis of Blauvelt/Roy 2025 (PMC12478335 + DATA S1 DOCX)."""
    raws: dict[str, bytes] = {}
    summary: dict[str, object] = {}

    if xml_path is not None:
        raw_xml = read_bounded_file(xml_path, "Blauvelt 2025 JATS XML", max_bytes=MAX_XML_BYTES)
        root = parse_safe_xml_bytes(raw_xml, "Blauvelt 2025 JATS XML", allow_external_doctype=True)
        txt = _xml_text(root)
        raws["blauvelt_xml"] = raw_xml
        summary["xml_table_wrap_count"] = len(root.findall(".//table-wrap"))
        summary["dual_model_adult_70kg_vs_neonatal_mock_confirmed"] = (
            ("70" in txt or "adult" in txt.lower()) and ("mock" in txt.lower() or "non-porous" in txt.lower())
        )

    if docx_path is not None:
        raw_docx = read_bounded_file(docx_path, "Blauvelt 2025 DATA S1 DOCX", max_bytes=MAX_DOCX_BYTES)
        raws["blauvelt_docx"] = raw_docx
        try:
            with zipfile.ZipFile(io.BytesIO(raw_docx)) as zf:
                names = validate_zip_archive(
                    zf,
                    max_entries=MAX_DOCX_ENTRIES,
                    max_member_bytes=MAX_DOCX_MEMBER,
                    max_uncompressed=MAX_DOCX_UNCOMPRESSED,
                    label="Blauvelt DOCX",
                )
                if "word/document.xml" not in names:
                    raise InputError("Blauvelt DOCX missing word/document.xml")
                doc_bytes = read_bounded_zip_member(
                    zf,
                    "word/document.xml",
                    max_member_bytes=MAX_DOCX_MEMBER,
                    max_total_uncompressed=MAX_DOCX_UNCOMPRESSED,
                    budget=[0],
                    label="Blauvelt DOCX",
                )
        except InputError:
            raise
        except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, EOFError, OSError, MemoryError) as exc:
            raise InputError(f"Invalid Blauvelt DOCX archive: {exc}") from None

        doc_root = parse_safe_xml_bytes(doc_bytes, "Blauvelt word/document.xml", allow_external_doctype=False)
        body = doc_root.find(f"{WORD_NS}body")
        if body is None:
            raise InputError("Blauvelt DOCX missing w:body")
        tables = body.findall(f"{WORD_NS}tbl")
        cell_count = sum(len(tr.findall(f"{WORD_NS}tc")) for tbl in tables for tr in tbl.findall(f"{WORD_NS}tr"))
        matlab_files = [n for n in names if n.lower().endswith(".m")]

        if not tables:
            raise InputError("Blauvelt DOCX missing Table S1")
        t1_map: dict[str, str] = {}
        for tr in tables[0].findall(f"{WORD_NS}tr"):
            tcs = tr.findall(f"{WORD_NS}tc")
            if len(tcs) >= 2:
                k_txt = _xml_text(tcs[0])
                v_txt = _xml_text(tcs[1])
                if k_txt:
                    t1_map[k_txt] = v_txt
        w_match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*g", t1_map.get("Weight", ""))
        pf_match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*mL/kg/min", t1_map.get("Placental Flow", ""))
        fr_match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*mL/min", t1_map.get("Flow Rate", ""))
        missing_s1 = [
            label
            for label, matched in (
                ("Weight", w_match),
                ("Placental Flow", pf_match),
                ("Flow Rate", fr_match),
            )
            if not matched
        ]
        if missing_s1:
            raise InputError(
                "Blauvelt DOCX Table S1 missing/unmatched expected cells: "
                + ", ".join(missing_s1)
            )
        w_min_g = parse_finite_float(w_match.group(1), "Blauvelt Table S1 Weight min")
        w_max_g = parse_finite_float(w_match.group(2), "Blauvelt Table S1 Weight max")
        pf_rate = parse_finite_float(pf_match.group(1), "Blauvelt Table S1 Placental Flow")
        printed_flow_min = parse_finite_float(fr_match.group(1), "Blauvelt Table S1 Flow Rate min")
        printed_flow_max = parse_finite_float(fr_match.group(2), "Blauvelt Table S1 Flow Rate max")
        if pf_rate <= 0.0:
            raise InputError(f"Blauvelt DOCX Table S1 Placental Flow must be positive, got {pf_rate}")
        computed_flow_min = round((w_min_g / 1000.0) * pf_rate, 2)
        computed_flow_max = round((w_max_g / 1000.0) * pf_rate, 2)
        implied_upper_weight_g = round((printed_flow_max / pf_rate) * 1000.0, 1)
        if not (
            math.isfinite(computed_flow_min)
            and math.isfinite(computed_flow_max)
            and math.isfinite(implied_upper_weight_g)
        ):
            raise InputError(
                "Blauvelt DOCX Table S1 derived flow/weight values overflowed finite float bounds"
            )

        # Mechanistic PDMS silicon-membrane Gen 2 check (309.5 Barrer PDMS permeability)
        pdms_k_o2 = ap.barrer_to_permeance_mL_m2_s_mmHg(309.5, 40e-6)
        summary.update({
            "docx_zip_member_count": len(names),
            "docx_table_count": len(tables),
            "docx_literal_cell_count": cell_count,
            "docx_matlab_m_file_count": len(matlab_files),
            "pdms_309p5_barrer_at_40um_permeance_mL_m2_s_mmHg": round(pdms_k_o2, 6),
            "table_s1_flow_mismatch_check": {
                "weight_range_g": [w_min_g, w_max_g],
                "stated_rate_mL_kg_min": pf_rate,
                "computed_flow_range_mL_min": [computed_flow_min, computed_flow_max],
                "printed_flow_range_mL_min": [printed_flow_min, printed_flow_max],
                "implied_upper_weight_g": implied_upper_weight_g,
            },
        })
    return raws, summary


def analyze_opt_in_schubert_xml(xml_path: Path) -> tuple[bytes, dict[str, object]]:
    """Bounded DTD/entity-safe analysis of Schubert 2026 (PMC13672049) JATS XML Table 1."""
    raw = read_bounded_file(xml_path, "Schubert 2026 JATS XML", max_bytes=MAX_XML_BYTES)
    root = parse_safe_xml_bytes(raw, "Schubert 2026 JATS XML", allow_external_doctype=True)
    tw1 = root.find('.//table-wrap[@id="Tab1"]')
    if tw1 is None:
        raise InputError("Schubert 2026 XML missing table-wrap[@id='Tab1']")
    head_trs, body_trs, _ = _get_jats_table_trs(tw1, "Schubert 2026 Table 1")
    total_cells = sum(len(list(tr)) for tr in head_trs) + sum(len(list(tr)) for tr in body_trs)
    full_text = _xml_text(root)
    return raw, {
        "table1_total_cells": total_cells,
        "table1_body_rows": len(body_trs),
        "flow_unit_typo_45p4_at_190_mmHg_confirmed": "culminating in 45.4 mmHg pressure loss at 190 mmHg" in full_text,
        "text_ot_targets_55p96_59p19_confirmed": "55.96 mLO2/Lblood" in full_text and "59.19 mLO2/Lblood" in full_text,
        "single_test_no_stats_confirmed": "no statistical analysis was conducted" in full_text,
    }


def analyze_opt_in_heyer2025_xml(xml_path: Path) -> tuple[bytes, dict[str, object]]:
    """Bounded DTD/entity-safe analysis of Heyer 2025 (PMC12417390) hemolysis XML."""
    raw = read_bounded_file(xml_path, "Heyer 2025 JATS XML", max_bytes=MAX_XML_BYTES)
    root = parse_safe_xml_bytes(raw, "Heyer 2025 JATS XML", allow_external_doctype=True)
    tw1 = root.find('.//table-wrap[@id="T1"]')
    if tw1 is None:
        raise InputError("Heyer 2025 XML missing table-wrap[@id='T1']")
    head_trs, body_trs, other_trs = _get_jats_table_trs(tw1, "Heyer 2025 Table 1")
    cells = sum(len(list(tr)) for tr in (head_trs + body_trs + other_trs))
    t1_col1_vals = [_xml_text(tr[1]).lower() for tr in body_trs if len(tr) >= 2]
    full_text = _xml_text(root)
    eq1 = root.find('.//disp-formula[@id="disp-formula1"]')
    if eq1 is None:
        raise InputError("Heyer 2025 XML missing disp-formula[@id='disp-formula1']")
    eq1_mfracs = [el for el in eq1.iter() if el.tag.endswith("}mfrac") or el.tag == "mfrac"]
    if eq1_mfracs and len(list(eq1_mfracs[0])) >= 2:
        eq1_denom_text = _xml_text(list(eq1_mfracs[0])[1])
        eq1_has_1000 = "1000" in eq1_denom_text and "Q" in eq1_denom_text
    else:
        eq1_has_1000 = "1000" in _xml_text(eq1)

    # Parse published summary stats and circuit parameters directly from Results/Methods XML text
    num_pat = r"[0-9.]+(?:[eE][+-]?[0-9]+)?"
    neo_m = re.search(
        rf"mean NIH of the neonatal blood was calculated to be ({num_pat}) g 100 L[-−]1 \(SD ({num_pat})\)",
        full_text,
    )
    por_m = re.search(
        rf"mean NIH of porcine blood was determined to be ({num_pat}) g 100 L[-−]1 \(SD ({num_pat})\)",
        full_text,
    )
    dpf_m = re.search(
        rf"mean delta of the free plasma hemoglobin \(dpfHb\) values were ({num_pat}) mg dl[-−]1 \(SD ({num_pat})\) "
        rf"for porcine and ({num_pat}) mg dl[-−]1 \(SD ({num_pat})\) for neonatal blood",
        full_text,
    )
    prime_m = re.search(rf"priming volume of ({num_pat})\s*ml", full_text, re.I)
    sample_m = re.search(
        rf"Samples of ({num_pat})\s*ml were taken at (0 min, 60 min, 90 min, 120 min and 240 min)",
        full_text,
    )
    missing_fields = [
        name
        for name, matched in (
            ("neonatal_nih", neo_m),
            ("porcine_nih", por_m),
            ("dpfhb", dpf_m),
            ("priming_volume", prime_m),
            ("sample_times", sample_m),
        )
        if not matched
    ]
    if missing_fields:
        raise InputError(
            "Heyer 2025 XML missing expected published summary fields: "
            + ", ".join(missing_fields)
        )
    por_count_m = re.search(
        r"\b(\d{1,6})\s+experiments?\s+with\s+porcine\s+blood[^.]{0,120}?"
        r"from\s+which\s+(\d{1,6})\s+were\s+excluded.{0,160}?"
        r"resulted\s+in\s+n\s*=\s*(\d{1,6})\b",
        full_text,
        re.IGNORECASE | re.DOTALL,
    )
    if not por_count_m:
        raise InputError(
            "Heyer 2025 XML missing expected published summary fields: porcine_experiment_count"
        )

    m1 = parse_finite_float(neo_m.group(1), "Heyer 2025 neonatal NIH mean")
    s1 = parse_finite_float(neo_m.group(2), "Heyer 2025 neonatal NIH SD")
    m2 = parse_finite_float(por_m.group(1), "Heyer 2025 porcine NIH mean")
    s2 = parse_finite_float(por_m.group(2), "Heyer 2025 porcine NIH SD")
    por_dpf_mean = parse_finite_float(dpf_m.group(1), "Heyer 2025 porcine dpfHb")
    neo_dpf_mean = parse_finite_float(dpf_m.group(3), "Heyer 2025 neonatal dpfHb")
    n1 = sum(1 for val in t1_col1_vals if val != "excluded")
    _parse_int_cell(por_count_m.group(1), "Heyer 2025 porcine total experiments")
    _parse_int_cell(por_count_m.group(2), "Heyer 2025 porcine excluded experiments")
    n2 = _parse_int_cell(por_count_m.group(3), "Heyer 2025 porcine n")
    if n1 < 2 or n2 < 2:
        raise InputError(f"Heyer 2025 XML sample sizes must be >= 2, got neonatal={n1}, porcine={n2}")

    priming_vol_ml = parse_finite_float(prime_m.group(1), "Heyer 2025 priming volume")
    sample_vol_ml = parse_finite_float(sample_m.group(1), "Heyer 2025 sample volume")
    sample_times_min = [
        _parse_int_cell(t, "Heyer 2025 sample_time_min")
        for t in re.findall(r"(\d+)\s*min", sample_m.group(2))
    ]
    if len(sample_times_min) < 2:
        raise InputError(f"Heyer 2025 XML must list at least 2 sample times, got {sample_times_min}")
    duration_min = float(max(sample_times_min) - sample_times_min[1])
    if not math.isfinite(duration_min) or duration_min <= 0.0:
        raise InputError(
            f"Heyer 2025 XML derived duration_min must be positive, got {duration_min} from {sample_times_min}"
        )
    total_drawn_ml = sample_vol_ml * len(sample_times_min)
    if not math.isfinite(total_drawn_ml):
        raise InputError("Heyer 2025 XML total drawn volume is non-finite")

    # Exact Welch t-test recomputation from parsed XML summary statistics
    try:
        v1 = (s1 * s1) / n1
        v2 = (s2 * s2) / n2
        v_sum = v1 + v2
        if not math.isfinite(v_sum) or v_sum <= 0.0:
            raise InputError("Heyer 2025 parsed variances must be positive and finite")
        v1_sq_div = (v1 * v1) / (n1 - 1)
        v2_sq_div = (v2 * v2) / (n2 - 1)
        denom_df = v1_sq_div + v2_sq_div
        if not math.isfinite(denom_df) or denom_df <= 0.0:
            raise InputError("Heyer 2025 Welch degrees-of-freedom denominator underflowed or overflowed")
        t_w = (m1 - m2) / math.sqrt(v_sum)
        df_w = (v_sum * v_sum) / denom_df
    except (OverflowError, ZeroDivisionError) as exc:
        raise InputError(f"Heyer 2025 Welch t-test numerical overflow/underflow: {exc}") from None
    if not (math.isfinite(t_w) and math.isfinite(df_w) and df_w > 0.0):
        raise InputError("Heyer 2025 Welch t-test produced non-finite statistic or degrees of freedom")
    p2_w = two_tailed_t_pvalue(t_w, df_w)

    # Fixed protocol constants from Methods (not extracted from parsed XML sentence): Hct=30%, Q=70 mL/min.
    protocol_hematocrit_pct = 30.0
    protocol_blood_flow_mL_min = 70.0
    nih_neo_audit = ap.compute_astm_nih(
        delta_pfhb_mg_dL=neo_dpf_mean,
        circuit_volume_mL=priming_vol_ml,
        hematocrit_pct=protocol_hematocrit_pct,
        blood_flow_mL_min=protocol_blood_flow_mL_min,
        duration_min=duration_min,
        unreplaced_draw_total_mL=total_drawn_ml,
    )
    nih_por_audit = ap.compute_astm_nih(
        delta_pfhb_mg_dL=por_dpf_mean,
        circuit_volume_mL=priming_vol_ml,
        hematocrit_pct=protocol_hematocrit_pct,
        blood_flow_mL_min=protocol_blood_flow_mL_min,
        duration_min=duration_min,
        unreplaced_draw_total_mL=total_drawn_ml,
    )
    return raw, {
        "table1_cells": cells,
        "parsed_neonatal_n": n1,
        "parsed_porcine_n": n2,
        "parsed_neonatal_nih_mean_g_per_100L": m1,
        "parsed_porcine_nih_mean_g_per_100L": m2,
        "parsed_neonatal_dpfhb_mg_dL": neo_dpf_mean,
        "parsed_porcine_dpfhb_mg_dL": por_dpf_mean,
        "protocol_hematocrit_pct": protocol_hematocrit_pct,
        "protocol_blood_flow_mL_min": protocol_blood_flow_mL_min,
        "derived_duration_min": duration_min,
        "recomputed_neonatal_nih_from_dpfhb_g_per_100L": round(nih_neo_audit["nih_g_per_100L"], 4),
        "recomputed_porcine_nih_from_dpfhb_g_per_100L": round(nih_por_audit["nih_g_per_100L"], 4),
        "eq1_has_erroneous_1000_denominator": eq1_has_1000,
        "welch_t": round(t_w, 5),
        "welch_df": round(df_w, 4),
        "welch_p_one_tailed": round(p2_w / 2.0, 5),
        "welch_p_two_tailed": round(p2_w, 5),
        "two_tailed_fails_0p05": p2_w >= 0.05,
        "prime_depletion_pct_5_of_55mL": round(nih_neo_audit["prime_depletion_pct"], 3),
        "eq1_unit_error_factor": nih_neo_audit["eq1_error_factor"],
        "nucleated_rbc_error_present": "neonatal red blood cells have a nucleus" in full_text.lower(),
    }


def analyze_opt_in_heyer2026_xml(xml_path: Path) -> tuple[bytes, dict[str, object]]:
    """Bounded DTD/entity-safe analysis of Heyer 2026 (PMC13593832) umbilical hemolysis XML."""
    raw = read_bounded_file(xml_path, "Heyer 2026 JATS XML", max_bytes=MAX_XML_BYTES)
    root = parse_safe_xml_bytes(raw, "Heyer 2026 JATS XML", allow_external_doctype=True)
    tw1 = root.find('.//table-wrap[@id="T1"]')
    if tw1 is None:
        raise InputError("Heyer 2026 XML missing table-wrap[@id='T1']")
    head_trs, body_trs, _ = _get_jats_table_trs(tw1, "Heyer 2026 Table 1")
    first_cells = list(body_trs[0]) if body_trs else []
    if len(first_cells) != 6:
        raise InputError(f"Heyer 2026 XML Table 1 expected exactly 6 columns, got {len(first_cells)}")
    r_vals: list[float] = []
    for idx, cell in enumerate(first_cells[1:], start=1):
        r_val = parse_finite_float(
            _xml_text(cell).replace("\u2212", "-"),
            f"Heyer 2026 Table 1 r[{idx}]",
            allow_negative=True,
            max_abs=1.0,
        )
        if not (-1.0 < r_val < 1.0):
            raise InputError(f"Heyer 2026 Pearson r[{idx}] out of (-1, 1): {r_val}")
        r_vals.append(r_val)
    p_vals = [round(pearson_r_two_tailed_p(r, 5), 4) for r in r_vals]
    crit_r = round(critical_pearson_r(5, 0.05), 4)
    full_text = _xml_text(root)
    return raw, {
        "table1_cells": sum(len(list(tr)) for tr in head_trs) + sum(len(list(tr)) for tr in body_trs),
        "n_hemolysis_cords": 5,
        "df": 3,
        "pearson_r_values": r_vals,
        "exact_two_tailed_p_values": p_vals,
        "critical_abs_r_alpha_0p05": crit_r,
        "all_five_nonsignificant": all(p >= 0.05 for p in p_vals),
        "hematoma_2_of_7_terminations_confirmed": "two were excluded from the hemolysis testing due to the formation of a hematoma" in full_text,
    }


# ---------------------------------------------------------------------------
# Main benchmark orchestrator & strict bundle publication
# ---------------------------------------------------------------------------


def ap_oxygenator_benchmark(
    repo_root: Path | None,
    output: Path,
    *,
    hoyos_xml: Path | None = None,
    blauvelt_xml: Path | None = None,
    blauvelt_docx: Path | None = None,
    schubert_xml: Path | None = None,
    heyer2025_xml: Path | None = None,
    heyer2026_xml: Path | None = None,
) -> dict:
    """Run Module 3A Artificial Placenta Oxygenator, Hydraulics & Hemolysis Benchmark."""
    out_path = Path(output).absolute()
    if out_path.exists() or out_path.is_symlink():
        raise InputError(f"Output already exists: {out_path}")
    raw_root, root = resolve_validated_repo_root(repo_root)

    # Fast fail-closed preflight of all tracked and opt-in files before expensive sweeps
    tracked_specs = (
        ("schubert_2026_candidate", SCHUBERT_REL),
        ("omecinski_2023_candidate", OMECINSKI_REL),
        ("assali_1960_candidate", ASSALI_REL),
        ("bonds_1986_candidate", BONDS_REL),
        ("weiner_1992_candidate", WEINER_REL),
    )
    for label, rel in tracked_specs:
        preflight_regular_file(
            root / rel, label, max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
        )

    opt_paths: dict[str, tuple[Path | None, int]] = {
        "hoyos_xml": (hoyos_xml, MAX_XML_BYTES),
        "blauvelt_xml": (blauvelt_xml, MAX_XML_BYTES),
        "blauvelt_docx": (blauvelt_docx, MAX_DOCX_BYTES),
        "schubert_xml": (schubert_xml, MAX_XML_BYTES),
        "heyer2025_xml": (heyer2025_xml, MAX_XML_BYTES),
        "heyer2026_xml": (heyer2026_xml, MAX_XML_BYTES),
    }
    for name, (p, cap) in opt_paths.items():
        if p is not None:
            preflight_regular_file(Path(p), f"opt-in {name}", max_bytes=cap)

    # 1. Parse and validate opt-in XML/DOCX inputs up front so malformed opt-in files fail fast
    opt_in_extensions: dict[str, object] = {}
    opt_in_manifest: dict[str, dict[str, object]] = {}
    artifacts_consulted = False

    def _record_opt_in(key: str, path: Path, raw: bytes) -> None:
        nonlocal artifacts_consulted
        if is_under_artifacts_dir(path, repo_root=raw_root):
            artifacts_consulted = True
        opt_in_manifest[key] = {
            "filename": path.name,
            "size_bytes": len(raw),
            "sha256": sha256(raw),
        }

    if hoyos_xml is not None:
        h_raw, h_res = analyze_opt_in_hoyos_xml(Path(hoyos_xml))
        _record_opt_in("hoyos_xml", Path(hoyos_xml), h_raw)
        opt_in_extensions["hoyos_banchon_2025"] = h_res
    if blauvelt_xml is not None or blauvelt_docx is not None:
        b_raws, b_res = analyze_opt_in_blauvelt_files(
            Path(blauvelt_xml) if blauvelt_xml is not None else None,
            Path(blauvelt_docx) if blauvelt_docx is not None else None,
        )
        if blauvelt_xml is not None:
            _record_opt_in("blauvelt_xml", Path(blauvelt_xml), b_raws["blauvelt_xml"])
        if blauvelt_docx is not None:
            _record_opt_in("blauvelt_docx", Path(blauvelt_docx), b_raws["blauvelt_docx"])
        opt_in_extensions["blauvelt_roy_2025"] = b_res
    if schubert_xml is not None:
        s_raw, s_res = analyze_opt_in_schubert_xml(Path(schubert_xml))
        _record_opt_in("schubert_xml", Path(schubert_xml), s_raw)
        opt_in_extensions["schubert_2026_jats_xml"] = s_res
    if heyer2025_xml is not None:
        h25_raw, h25_res = analyze_opt_in_heyer2025_xml(Path(heyer2025_xml))
        _record_opt_in("heyer2025_xml", Path(heyer2025_xml), h25_raw)
        opt_in_extensions["heyer_2025_hemolysis"] = h25_res
    if heyer2026_xml is not None:
        h26_raw, h26_res = analyze_opt_in_heyer2026_xml(Path(heyer2026_xml))
        _record_opt_in("heyer2026_xml", Path(heyer2026_xml), h26_raw)
        opt_in_extensions["heyer_2026_umbilical_hemolysis"] = h26_res

    # 2. Compute 24-wk Pareto sweep once and pass into pinned 6-check verification suite
    #    (diagnostic bundle is always published before raising on any gate failure).
    pareto_24wk = ap.run_ap_design_pareto_sweep(
        blood_flow_mL_min=66.6,
        cannulation_mode="VAA",
        arterial_cannula_id_mm=1.0,
        venous_cannula_id_mm=1.4,
        cannula_length_mm=35.0,
    )
    verification_suite = ap.run_ap_engineering_verification_suite(pareto_24wk_sweep=pareto_24wk)

    # 3. Load & analyze tracked clean-checkout anchors
    sch_raw, sch_ds = read_bounded_json_object(
        root / SCHUBERT_REL, "schubert_2026_candidate", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    ome_raw, ome_ds = read_bounded_json_object(
        root / OMECINSKI_REL, "omecinski_2023_candidate", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    ass_raw, ass_ds = read_bounded_json_object(
        root / ASSALI_REL, "assali_1960_candidate", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    bon_raw, bon_ds = read_bounded_json_object(
        root / BONDS_REL, "bonds_1986_candidate", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    wei_raw, wei_ds = read_bounded_json_object(
        root / WEINER_REL, "weiner_1992_candidate", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )

    tracked_anchors = {
        "schubert_2026_amazeox": analyze_tracked_schubert_anchor(sch_ds),
        "omecinski_2023_preemieox": analyze_tracked_omecinski_anchor(ome_ds),
        "assali_1960_early_human_fick": analyze_tracked_assali_anchor(ass_ds),
        **analyze_tracked_bonds_and_weiner_guards(bon_ds, wei_ds),
    }

    # 4. Mechanistic engineering analyses
    species_rows = build_species_sensitivity_table()
    scaling_wall = ap.term_vs_periviable_scaling_wall()
    va_vs_vaa_24wk = ap.circuit_hydraulics_va_vs_vaa(
        blood_flow_mL_min=66.6,
        arterial_cannula_id_mm=1.0,
        arterial_cannula_length_mm=35.0,
        venous_cannula_id_mm=1.4,
        venous_cannula_length_mm=35.0,
    )
    pareto_28wk = ap.run_ap_design_pareto_sweep(
        blood_flow_mL_min=110.4,
        cannulation_mode="VAA",
        arterial_cannula_id_mm=1.15,
        venous_cannula_id_mm=1.6,
        cannula_length_mm=35.0,
    )

    any_opt_in = bool(opt_in_manifest)
    execution_mode = "opt_in_local_empirical" if any_opt_in else "clean_checkout_tracked_anchors"

    tracked_manifest = {
        "schubert_2026_candidate": {"path": SCHUBERT_REL.as_posix(), "size_bytes": len(sch_raw), "sha256": sha256(sch_raw)},
        "omecinski_2023_candidate": {"path": OMECINSKI_REL.as_posix(), "size_bytes": len(ome_raw), "sha256": sha256(ome_raw)},
        "assali_1960_candidate": {"path": ASSALI_REL.as_posix(), "size_bytes": len(ass_raw), "sha256": sha256(ass_raw)},
        "bonds_1986_candidate": {"path": BONDS_REL.as_posix(), "size_bytes": len(bon_raw), "sha256": sha256(bon_raw)},
        "weiner_1992_candidate": {"path": WEINER_REL.as_posix(), "size_bytes": len(wei_raw), "sha256": sha256(wei_raw)},
    }
    input_manifest = {
        "schema_version": 1,
        "benchmark": RESULT_KIND,
        "mode": execution_mode,
        "tracked_inputs": tracked_manifest,
        "opt_in_external_inputs": opt_in_manifest,
    }

    report_prov, meta_prov = build_d29_provenance(
        species_and_material_scope=(
            "strictly_species_separated_human_fetal_hbf_vs_adult_porcine_iso7199_vs_adult_bovine_ap_oxygenator_engineering"
        ),
        developmental_stage=(
            "periviable_22_28wk_reference_scaling_and_ex_vivo_term_cord_benchtop_anchors"
        ),
        execution_mode=execution_mode,
        artifacts_directory_consulted=artifacts_consulted,
        credits=[
            "Schubert et al. (2026) Pediatr Res 100(3):1453-1460 (A-Maze-Ox, CC BY 4.0)",
            "Omecinski et al. (2023) ASAIO J 69(2):e86-e92 (Preemie-Ox)",
            "Assali et al. (1960) Am J Obstet Gynecol 79:86-98 (early human fetal Fick O2)",
            "Bonds et al. (1986) J Dev Physiol 8(1):49-54 (fetal-placental unit CO2)",
            "Weiner et al. (1992) Obstet Gynecol 79:713-718 (qualitative UV trends; explicitly excluded from numeric fit)",
            "Hoyos Banchon et al. (2025) Front Bioeng Biotechnol 13:1663442 (CC BY 4.0; opt-in)",
            "Blauvelt, Roy et al. (2025) Bioeng Transl Med 10(5):e70037 (CC BY 4.0; opt-in)",
            "Heyer et al. (2025) Front Pediatr 13:1616084 & Heyer et al. (2026) Front Bioeng Biotechnol 14:1860486 (CC BY 4.0; opt-in)",
            "Giersiepen (1990), Heuser & Opitz (1980), Zhang (2011) shear hemolysis correlations",
        ],
    )

    opt_flags = {
        "opt_in_hoyos_xml_supplied": hoyos_xml is not None,
        "opt_in_blauvelt_xml_supplied": blauvelt_xml is not None,
        "opt_in_blauvelt_docx_supplied": blauvelt_docx is not None,
        "opt_in_schubert_xml_supplied": schubert_xml is not None,
        "opt_in_heyer2025_xml_supplied": heyer2025_xml is not None,
        "opt_in_heyer2026_xml_supplied": heyer2026_xml is not None,
    }

    report = {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        **report_prov,
        **opt_flags,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "verification_suite": verification_suite,
        "tracked_empirical_anchors": tracked_anchors,
        "species_blood_gas_sensitivity": {
            "n_rows": len(species_rows),
            "n_stiffness_auto_refined": sum(1 for r in species_rows if r["stiffness_auto_refined"]),
            "cross_species_pooling": False,
            "rows": species_rows,
        },
        "cannulation_hydraulics": {
            "va_vs_vaa_24wk_reference": {
                "VA_arterial_dp_mmHg": round(float(va_vs_vaa_24wk["VA"]["arterial_dp_total_mmHg"]), 4),
                "VAA_arterial_dp_mmHg": round(float(va_vs_vaa_24wk["VAA"]["arterial_dp_total_mmHg"]), 4),
                "vaa_over_va_viscous_arterial_ratio": round(float(va_vs_vaa_24wk["vaa_over_va_viscous_arterial_ratio"]), 6),
                "vaa_arterial_total_drop_pct": round(float(va_vs_vaa_24wk["vaa_arterial_total_drop_pct"]), 2),
            },
            "term_vs_periviable_scaling_wall": scaling_wall,
        },
        "pareto_design_sweeps": {
            "reference_24wk_66p6_mL_min": pareto_24wk,
            "reference_28wk_110p4_mL_min": pareto_28wk,
        },
        "opt_in_local_extensions": opt_in_extensions,
        "limitations": [
            "Pure-stdlib mechanistic systems-engineering model & retrospective anchor benchmark only; establishes NO biological validation, clinical setpoints, or procurement authorization.",
            "Species blood-gas profiles (human fetal HbF, adult porcine ISO 7199, adult bovine) are strictly separated and never pooled.",
            "Weiner et al. (1992) contains qualitative directional trends only and is explicitly excluded from numeric fitting; Bonds et al. (1986) retains its unresolved per-kg mass denominator.",
            "Power-law hemolysis indices (Giersiepen 1990, Heuser-Opitz 1980, Zhang 2011) span orders of magnitude and represent sensitivity envelopes only, not validated neonatal RBC fragility curves.",
            "Advances 0 biological or clinical gates (G1-G8 unchanged); no author was contacted.",
        ],
    }

    # Build CSV payloads with formula neutralization on string labels
    pareto_csv_rows: list[dict[str, object]] = []
    for label, sw in (
        ("reference_24wk_66p6_mL_min", pareto_24wk),
        ("reference_28wk_110p4_mL_min", pareto_28wk),
    ):
        for cand in sw["candidates"]:
            pareto_csv_rows.append({
                "reference_flow_label": neutralize_csv_formula(label),
                "blood_flow_mL_min": sw["blood_flow_mL_min"],
                "design_id": neutralize_csv_formula(str(cand["design_id"])),
                "membrane_kind": neutralize_csv_formula(str(cand["membrane_kind"])),
                "cannulation_mode": neutralize_csv_formula(str(cand["cannulation_mode"])),
                **{
                    k: cand[k]
                    for k in PARETO_COLUMNS
                    if k not in {"reference_flow_label", "blood_flow_mL_min", "design_id", "membrane_kind", "cannulation_mode"}
                },
            })

    species_csv_rows = [
        {
            **r,
            "geometry_mode": neutralize_csv_formula(str(r["geometry_mode"])),
            "profile_id": neutralize_csv_formula(str(r["profile_id"])),
        }
        for r in species_rows
    ]

    ver_csv_rows = [
        {
            "case": neutralize_csv_formula(str(c["case"])),
            "passed": c["passed"],
            "threshold": neutralize_csv_formula(str(c["threshold"])),
            "summary_detail": neutralize_csv_formula(
                ", ".join(f"{k}={v}" for k, v in c.items() if k not in {"case", "passed", "threshold"})
            ),
        }
        for c in verification_suite["checks"]
    ]

    n_total_checks = len(verification_suite["checks"])
    n_passed_checks = sum(1 for c in verification_suite["checks"] if c["passed"])
    sch_anchor = tracked_anchors["schubert_2026_amazeox"]
    ome_anchor = tracked_anchors["omecinski_2023_preemieox"]
    ass_anchor = tracked_anchors["assali_1960_early_human_fick"]
    bon_anchor = tracked_anchors["bonds_1986_fpu_co2"]
    wei_anchor = tracked_anchors["weiner_1992_uv_trends"]

    def _observed_summary(check: dict[str, object]) -> str:
        items = [
            f"{k}={v:.3e}" if isinstance(v, float) else f"{k}={v}"
            for k, v in check.items()
            if k not in {"case", "passed", "threshold"}
        ]
        return sanitize_md_inline(", ".join(items)) if items else "n/a"

    def _hemo_highlight(label: str, sw: dict[str, object]) -> str:
        cands = sw["candidates"]
        z_hi = [float(c["hemolysis_hi_zhang_single_pass"]) for c in cands]
        g_hi = [float(c["hemolysis_hi_giersiepen_single_pass"]) for c in cands]
        z_sat = sum(1 for c in cands if c.get("hemolysis_loop_saturated_zhang"))
        g_sat = sum(1 for c in cands if c.get("hemolysis_loop_saturated_giersiepen"))
        return (
            f"  - Hemolysis envelope ({label}, `human_fetal_hbf`, `240-min` recirculating multi-pass loop vs single-pass HI): "
            f"Zhang single-pass HI `{min(z_hi):.2e}`-`{max(z_hi):.2e}` (`240-min` loop `HI>=1.0` saturated: `{z_sat}/{len(cands)}`); "
            f"Giersiepen single-pass HI `{min(g_hi):.2e}`-`{max(g_hi):.2e}` (`240-min` loop `HI>=1.0` saturated: `{g_sat}/{len(cands)}`)."
        )

    sp_ref = [r for r in species_rows if r["blood_flow_mL_min"] == 66.6]
    sp_by_mode: dict[str, dict[str, dict[str, object]]] = {}
    for r in sp_ref:
        sp_by_mode.setdefault(str(r["geometry_mode"]), {})[str(r["profile_id"])] = r

    md_lines = [
        "# Module 3A: Artificial Placenta Oxygenator, Cannulation Hydraulics & Hemolysis Pareto Benchmark",
        "",
        "> **Scope & Non-Clinical Notice (Decision D29):** Personal hobby and learning computational",
        "> engineering benchmark with visible AI-assisted software development and full credit to primary",
        "> authors. Species blood-gas profiles (`human_fetal_hbf`, `adult_porcine_iso7199`, `adult_bovine_invitro`)",
        "> are strictly separated (`cross_species_pooling: false`). Establishes **zero** biological validation,",
        "> clinical setpoints, protocol instructions, procurement authorization, or gate advancement.",
        "",
        f"- **Bundle kind:** `{RESULT_KIND}` (`Decision D29`, `execution_mode`: `{sanitize_md_inline(execution_mode)}`)",
        f"- **Verification suite:** `all_verification_gates_passed = {verification_suite['all_passed']}` (`{n_passed_checks}/{n_total_checks}` pinned checks passed)",
        f"- **Guardrails:** `biological_gates_advanced: 0`, `biological_validation_claim: false`, `clinical_setpoints: false`, `procurement_authorized: false`, `cross_species_pooling: false`, `artifacts_directory_consulted: {str(artifacts_consulted).lower()}`",
        "",
        "## 1. Pinned Analytic, Conservation & Scaling Verification",
        "",
        "| Check | Passed | Threshold | Observed |",
        "| --- | --- | --- | --- |",
    ]
    for c in verification_suite["checks"]:
        md_lines.append(
            f"| `{sanitize_md_inline(str(c['case']))}` | `{c['passed']}` | "
            f"{sanitize_md_inline(str(c['threshold']))} | {_observed_summary(c)} |"
        )
    md_lines.extend([
        "",
        "## 2. Umbilical Cannulation Scaling Wall (Term 3,343.3 g vs Periviable 536.0 g)",
        "",
        f"- Mass ratio: `{scaling_wall['mass_ratio_term_over_periviable']:.3f}x`; isometric lumen diameter scale: `{scaling_wall['isometric_diameter_scale']:.4f}x`",
        f"- Fixed-length viscous resistance amplification (`d^-4`): **`{scaling_wall['fixed_length_resistance_amplification_d_minus_4']:.2f}x`**; proportional-length amplification: **`{scaling_wall['proportional_length_resistance_amplification']:.2f}x`**",
        f"- Dual-artery `VAA` vs single-artery `VA` viscous arterial pressure ratio: **`{va_vs_vaa_24wk['vaa_over_va_viscous_arterial_ratio']:.4f}`** (`-50.0%` viscous; `{va_vs_vaa_24wk['vaa_arterial_total_drop_pct']:.1f}%` including minor kinetic losses)",
        "",
        "## 3. Multi-Objective Pareto Frontier, Species Sensitivity & Hemolysis Highlights",
        "",
        f"- **Minimize objectives:** `{', '.join(pareto_24wk['minimize_objectives'])}`",
        f"- **Maximize objectives:** `{', '.join(pareto_24wk['maximize_objectives'])}`",
        f"- `24-wk` reference flow (`66.6 mL/min`, `VAA`): `{pareto_24wk['n_pareto_frontier']}/{pareto_24wk['n_candidates']}` non-dominated designs (`stiffness_auto_refined`: `{pareto_24wk['n_stiffness_auto_refined']}/{pareto_24wk['n_candidates']}`)",
        _hemo_highlight("24-wk", pareto_24wk),
        f"- `28-wk` reference flow (`110.4 mL/min`, `VAA`): `{pareto_28wk['n_pareto_frontier']}/{pareto_28wk['n_candidates']}` non-dominated designs (`stiffness_auto_refined`: `{pareto_28wk['n_stiffness_auto_refined']}/{pareto_28wk['n_candidates']}`)",
        _hemo_highlight("28-wk", pareto_28wk),
        f"- Species blood-gas sensitivity grid: `{len(species_rows)}` runs (`stiffness_auto_refined`: `{report['species_blood_gas_sensitivity']['n_stiffness_auto_refined']}/{len(species_rows)}`).",
    ])
    for mode_label in ("SC_0p065m2", "DC_0p130m2"):
        grp = sp_by_mode.get(mode_label, {})
        if {"human_fetal_hbf", "adult_porcine_iso7199", "adult_bovine_invitro"} <= set(grp):
            md_lines.append(
                f"- Species O2 transfer at `66.6 mL/min` (`{mode_label}`): "
                f"HbF `{grp['human_fetal_hbf']['o2_transfer_mL_per_L']:.2f}`, "
                f"porcine `{grp['adult_porcine_iso7199']['o2_transfer_mL_per_L']:.2f}`, "
                f"bovine `{grp['adult_bovine_invitro']['o2_transfer_mL_per_L']:.2f} mL O2/L`."
            )
    md_lines.extend([
        f"- **Companion files:** `ap_oxygenator_report.json` (full structured payload), `pareto_design_space.csv` (all candidates & loop-saturation flags), `species_sensitivity.csv` (strictly separated species grid), `verification_suite.csv` ({n_total_checks} pinned checks).",
        "",
        "## 4. Tracked Anchors & Opt-In Extensions",
        "",
        f"- **Schubert 2026 A-Maze-Ox (tracked):** `{len(sch_anchor['o2_operating_points'])}` porcine O2 points, recomputed SC->DC gain at `125 mL/min` = `+{sch_anchor['sc_to_dc_125_gain_pct_recomputed']:.2f}%`, DC `50 mL/min` `ΔP = {sch_anchor['dc_dp_50_mL_min_mmHg']} mmHg`",
        f"- **Omecinski 2023 Preemie-Ox (tracked):** `vCO2 = {ome_anchor['reported_vco2_mL_min']} mL/min` at `{ome_anchor['reported_blood_flow_mL_min']} mL/min`, `R = {ome_anchor['reported_resistance_mmHg_per_L_min']} mmHg/(L/min)`, `V_prime = {ome_anchor['reported_priming_volume_mL']} mL`",
        f"- **Assali 1960 (tracked):** `{ass_anchor['n_subjects']}` early-human subjects, max Fick rounding diff `{fmt_opt(ass_anchor['max_fick_rounding_diff_mL_min'])} mL/min`",
        f"- **Bonds 1986 & Weiner 1992 guards:** Bonds unresolved mass denominator preserved (`{bon_anchor['reported_value_mL_min_per_kg']} +/- {bon_anchor['reported_sem']} mL/min/kg` FPU); Weiner explicitly excluded (`qualitative_only`, `{wei_anchor['numeric_record_count']}` numeric records)",
        f"- **Opt-in local extensions active:** `{sanitize_md_inline(', '.join(sorted(opt_in_extensions)) or 'none')}`",
    ])
    if "hoyos_banchon_2025" in opt_in_extensions:
        hy = opt_in_extensions["hoyos_banchon_2025"]
        md_lines.append(
            f"  - **Hoyos Banchon 2025:** `{hy['n_measured_cords']}/{hy['n_table1_cords']}` cords measured (`failed={hy['failed_pressure_cords']}`), empirical VAA arterial drop `{hy['empirical_vaa_arterial_drop_pct']:.1f}%` vs `-50.0%` ideal Poiseuille."
        )
    if "blauvelt_roy_2025" in opt_in_extensions:
        bl = opt_in_extensions["blauvelt_roy_2025"]
        parts: list[str] = []
        if "xml_table_wrap_count" in bl:
            parts.append(f"XML `{bl['xml_table_wrap_count']}` table-wraps")
        if "docx_literal_cell_count" in bl:
            parts.append(f"DOCX `{bl['docx_literal_cell_count']}` cells, `{bl['docx_matlab_m_file_count']}` `.m` files")
        detail = "; ".join(parts) if parts else "present"
        md_lines.append(f"  - **Blauvelt/Roy 2025:** {detail}.")
    if "schubert_2026_jats_xml" in opt_in_extensions:
        sx = opt_in_extensions["schubert_2026_jats_xml"]
        md_lines.append(
            f"  - **Schubert 2026 JATS XML:** Table 1 `{sx['table1_total_cells']}` cells, flow-unit typo confirmed=`{sx['flow_unit_typo_45p4_at_190_mmHg_confirmed']}`."
        )
    if "heyer_2025_hemolysis" in opt_in_extensions:
        h25 = opt_in_extensions["heyer_2025_hemolysis"]
        md_lines.append(
            f"  - **Heyer 2025 hemolysis:** neonatal `n={h25['parsed_neonatal_n']}` vs porcine `n={h25['parsed_porcine_n']}`, derived `duration_min={h25['derived_duration_min']:.1f}` min (`Hct={h25['protocol_hematocrit_pct']}%`, `Q={h25['protocol_blood_flow_mL_min']} mL/min`), two-tailed Welch `p={h25['welch_p_two_tailed']:.5f}`, Eq. 1 `1000x` error=`{h25['eq1_has_erroneous_1000_denominator']}`."
        )
    if "heyer_2026_umbilical_hemolysis" in opt_in_extensions:
        h26 = opt_in_extensions["heyer_2026_umbilical_hemolysis"]
        md_lines.append(
            f"  - **Heyer 2026 umbilical hemolysis:** `n={h26['n_hemolysis_cords']}` (`df={h26['df']}`), all five Pearson `r` non-significant=`{h26['all_five_nonsignificant']}`, hematoma terminations confirmed=`{h26['hematoma_2_of_7_terminations_confirmed']}`."
        )
    md_lines.extend([
        "",
        "## Limitations",
        "",
    ])
    for lim in report["limitations"]:
        md_lines.append(f"- {lim}")
    md_lines.append("")

    input_raw = json_bytes(input_manifest)
    files = {
        "ap_oxygenator_report.json": json_bytes(report),
        "input_manifest.json": input_raw,
        "pareto_design_space.csv": csv_bytes(PARETO_COLUMNS, pareto_csv_rows),
        "species_sensitivity.csv": csv_bytes(SPECIES_SENSITIVITY_COLUMNS, species_csv_rows),
        "verification_suite.csv": csv_bytes(VERIFICATION_COLUMNS, ver_csv_rows),
        "REPORT.md": "\n".join(md_lines).encode("utf-8"),
    }
    metadata = {
        **meta_prov,
        **opt_flags,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "n_pareto_candidates_24wk": pareto_24wk["n_candidates"],
        "n_pareto_frontier_24wk": pareto_24wk["n_pareto_frontier"],
        "n_pareto_candidates_28wk": pareto_28wk["n_candidates"],
        "n_pareto_frontier_28wk": pareto_28wk["n_pareto_frontier"],
    }
    receipt = publish_bundle(
        out_path,
        kind=RESULT_KIND,
        input_raw=input_raw,
        files=files,
        metadata=metadata,
    )
    if not verification_suite["all_passed"]:
        raise VerificationGateError(
            "Module 3A AP engineering verification gate(s) failed: "
            + ", ".join(verification_suite["failed_cases"])
            + f" (bundle published for diagnosis at {out_path})"
        )
    return receipt
