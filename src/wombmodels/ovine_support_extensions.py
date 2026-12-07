"""Synthetic dimensional ovine partial-fetal-support extensions numerical core (T37 / D26).

This is an additive offline research software fixture for species Ovis aries with
a synthetic late-gestation scope label. It extends T36 (ovine_partial_support.py)
without modifying any T36 file by adding:
1. Event-split umbilical circuit-resistance perturbation R_u(t) with knot pinning
   in fixed-step RK4 so discontinuous resistance steps preserve fourth-order convergence;
2. Conserved synthetic bicarbonate/buffer CO2 partitioning with fail-closed
   strictly monotonic bisection inversion;
3. Two-branch parallel cerebral/visceral systemic resistance split and a synthetic
   fetal umbilical gas-exchange bypass shunt fraction (f_shunt).

When all extension parameters are set to their neutral/zero values (zero resistance
perturbation, zero bicarbonate buffer capacity, parallel branch resistances matching
T36 systemic resistance, and zero shunt fraction), every shared blood, pressure,
flow, gas-content, partial-pressure, and cumulative-ledger quantity reduces to
T36 to machine precision.

Every fixture number is invented for numerical conditioning. Nothing is biologically
measured or calibrated, and nothing predicts human gestation or supplies clinical
or device setpoints.
"""
from __future__ import annotations

import math
from pathlib import Path

from .artifacts import (
    InputError,
    csv_bytes,
    json_bytes,
    publish_bundle,
    read_json,
    reproduction_plan,
)
from .numerics import output_times, require_finite
from .ovine_partial_support import (
    MAX_OUTPUT_INTERVALS,
    MAX_TOTAL_SUBSTEPS,
    QUALIFICATION_STATUS,
    SCOPE,
    SPECIES,
    UNIT_CONTRACT as BASE_UNIT_CONTRACT,
    _fields,
    _integer,
    _number,
    _ph_surrogate,
    compliance,
    constant_compliance_analytic,
    hemodynamic_flows,
    oxygen_content_components,
    po2_for_oxygen_content,
    pressure,
)

RESULT_KIND = "dimensional_ovine_support_extensions"
NOTICE = (
    "Explicitly synthetic dimensional Ovis aries late-gestation partial-fetal-support "
    "extensions software fixture (circuit-resistance perturbation, synthetic CO2 "
    "bicarbonate/buffer partitioning, cerebral/visceral branch split, and fetal shunt "
    "fraction); every number is invented for numerical conditioning, not a physiological "
    "target; no biological measurements, calibration, human prediction, clinical "
    "setpoints or machine control."
)
UNIT_CONTRACT = {
    **BASE_UNIT_CONTRACT,
    "fraction": "dimensionless_fraction",
}
KNOT_EPSILON_S = 1e-12

STATE_NAMES = (
    "arterial_volume_mL",
    "venous_volume_mL",
    "arterial_o2_inventory_mL",
    "venous_o2_inventory_mL",
    "arterial_co2_inventory_mL",
    "venous_co2_inventory_mL",
    "transported_systemic_blood_mL",
    "transported_umbilical_blood_mL",
    "transported_cardiac_blood_mL",
    "fetal_o2_consumed_mL",
    "placental_o2_consumed_mL",
    "oxygenator_o2_added_mL",
    "fetal_co2_produced_mL",
    "placental_co2_produced_mL",
    "oxygenator_co2_removed_mL",
    "transported_cerebral_blood_mL",
    "transported_visceral_blood_mL",
    "transported_effective_exchange_blood_mL",
    "transported_shunt_blood_mL",
)
LEDGER_NAMES = STATE_NAMES[6:]
BLOOD_RESIDUALS = (
    "arterial_blood",
    "venous_blood",
    "total_blood",
    "systemic_branch_blood",
    "umbilical_shunt_blood",
)
GAS_RESIDUALS = ("global_o2", "global_co2")


def co2_content_components(
    pco2_mmHg,
    solubility_mL_per_dL_per_mmHg,
    bicarbonate_capacity_mL_per_dL,
    bicarbonate_half_saturation_mmHg,
):
    """Return dissolved, synthetic bicarbonate/buffer, and total CO2 content in mL CO2/dL."""
    pco2 = _number(pco2_mmHg, "PCO2", 0.0, 1_000_000.0)
    k_co2 = _number(solubility_mL_per_dL_per_mmHg, "CO2 solubility", 1e-12, 1_000.0)
    b_max = _number(bicarbonate_capacity_mL_per_dL, "CO2 bicarbonate capacity", 0.0, 1_000.0)
    k_b = _number(bicarbonate_half_saturation_mmHg, "CO2 bicarbonate half-saturation", 1e-12, 1_000_000.0)
    dissolved = k_co2 * pco2
    bicarbonate = 0.0 if (b_max == 0.0 or pco2 == 0.0) else b_max * (pco2 / (k_b + pco2))
    return {
        "dissolved_mL_per_dL": dissolved,
        "bicarbonate_mL_per_dL": bicarbonate,
        "total_mL_per_dL": math.fsum((dissolved, bicarbonate)),
    }


def pco2_for_co2_content(
    content_mL_per_dL,
    solubility_mL_per_dL_per_mmHg,
    bicarbonate_capacity_mL_per_dL,
    bicarbonate_half_saturation_mmHg,
    max_pco2_mmHg,
    pco2_tolerance_mmHg,
    content_tolerance_mL_per_dL,
    max_iterations,
):
    """Bounded fail-closed monotonic bisection inversion for synthetic CO2 partitioning."""
    target = _number(content_mL_per_dL, "CO2 content", 0.0, 1_000_000.0)
    k_co2 = _number(solubility_mL_per_dL_per_mmHg, "CO2 solubility", 1e-12, 1_000.0)
    b_max = _number(bicarbonate_capacity_mL_per_dL, "CO2 bicarbonate capacity", 0.0, 1_000.0)
    k_b = _number(bicarbonate_half_saturation_mmHg, "CO2 bicarbonate half-saturation", 1e-12, 1_000_000.0)
    upper = _number(max_pco2_mmHg, "PCO2 bracket maximum", 1e-12, 1_000_000.0)
    pressure_tolerance = _number(pco2_tolerance_mmHg, "PCO2 tolerance", 1e-15, upper)
    content_tolerance = _number(content_tolerance_mL_per_dL, "CO2 content tolerance", 1e-15, 1_000.0)
    iterations = _integer(max_iterations, "CO2 inversion max_iterations", 1, 10_000)

    high_content = co2_content_components(upper, k_co2, b_max, k_b)["total_mL_per_dL"]
    if target > high_content:
        raise InputError("CO2 inversion PCO2 bracket exhausted")
    if target == 0.0:
        return 0.0
    if target == high_content:
        return upper
    if b_max == 0.0:
        # Exact linear law reduction to T36 when synthetic bicarbonate capacity is zero.
        candidate = target / k_co2
        residual = abs(k_co2 * candidate - target)
        if residual <= content_tolerance:
            return candidate
        raise InputError("CO2 inversion content tolerance failed")

    low, high = 0.0, upper
    for _ in range(iterations):
        middle = (low + high) / 2.0
        content = co2_content_components(middle, k_co2, b_max, k_b)["total_mL_per_dL"]
        if content < target:
            low = middle
        else:
            high = middle
        if high - low <= pressure_tolerance:
            candidate = (low + high) / 2.0
            residual = abs(
                co2_content_components(candidate, k_co2, b_max, k_b)["total_mL_per_dL"] - target
            )
            if residual <= content_tolerance:
                return candidate
            raise InputError("CO2 inversion content tolerance failed")
    raise InputError("CO2 inversion iteration/tolerance budget exhausted")


def effective_systemic_resistance(systemic_branches: dict) -> float:
    """Parallel resistance R_s = 1 / (1/R_cer + 1/R_vis)."""
    r_cer = systemic_branches["cerebral_resistance_mmHg_s_per_mL"]
    r_vis = systemic_branches["visceral_resistance_mmHg_s_per_mL"]
    return 1.0 / (1.0 / r_cer + 1.0 / r_vis)


def umbilical_resistance_at(time_s: float, parameters: dict) -> float:
    """Right-continuous piecewise-constant umbilical circuit resistance R_u(t)."""
    base = parameters["hemodynamics"]["umbilical_resistance_mmHg_s_per_mL"]
    pert = parameters["resistance_perturbation"]
    delta = pert["delta_umbilical_resistance_mmHg_s_per_mL"]
    if delta == 0.0:
        return base
    if pert["start_s"] - KNOT_EPSILON_S <= time_s < pert["end_s"] - KNOT_EPSILON_S:
        return base + delta
    return base


def _active_event_knots(parameters: dict) -> list[float]:
    pert = parameters["resistance_perturbation"]
    if pert["delta_umbilical_resistance_mmHg_s_per_mL"] == 0.0:
        return []
    duration = parameters["duration_s"]
    knots: list[float] = []
    for t_knot in (pert["start_s"], pert["end_s"]):
        if KNOT_EPSILON_S < t_knot < duration - KNOT_EPSILON_S:
            if not any(abs(t_knot - existing) <= KNOT_EPSILON_S for existing in knots):
                knots.append(t_knot)
    knots.sort()
    return knots


def _merged_time_grid(parameters: dict) -> tuple[list[float], list[float]]:
    base_times = output_times(parameters["duration_s"], parameters["output_step_s"])
    knots = _active_event_knots(parameters)
    if not knots:
        return base_times, []
    merged = list(base_times)
    for knot in knots:
        if not any(abs(knot - t) <= KNOT_EPSILON_S for t in merged):
            merged.append(knot)
    merged.sort()
    return merged, knots


def piecewise_constant_compliance_analytic(time_s: float, parameters: dict) -> dict:
    """Exact chained two-volume affine trajectory across R_u(t) event knots for constant compliance."""
    target_t = _number(time_s, "analytic time", 0.0, parameters["duration_s"])
    hemo = parameters["hemodynamics"]
    if (
        hemo["arterial"]["compliance_volume_growth"] != 0.0
        or hemo["venous"]["compliance_volume_growth"] != 0.0
    ):
        raise InputError("Analytic hemodynamics requires constant compliance")
    r_s = effective_systemic_resistance(parameters["systemic_branches"])
    r_cer = parameters["systemic_branches"]["cerebral_resistance_mmHg_s_per_mL"]
    r_vis = parameters["systemic_branches"]["visceral_resistance_mmHg_s_per_mL"]
    f_shunt = parameters["fetal_shunt"]["shunt_fraction"]

    breakpoints = [0.0]
    for knot in _active_event_knots(parameters):
        if knot < target_t - KNOT_EPSILON_S:
            breakpoints.append(knot)
    breakpoints.append(target_t)

    va = hemo["arterial"]["initial_volume_mL"]
    vv = hemo["venous"]["initial_volume_mL"]
    last = None
    for seg_start, seg_end in zip(breakpoints, breakpoints[1:]):
        ru_seg = umbilical_resistance_at(seg_start, parameters)
        seg_hemo = {
            **hemo,
            "systemic_resistance_mmHg_s_per_mL": r_s,
            "umbilical_resistance_mmHg_s_per_mL": ru_seg,
        }
        last = constant_compliance_analytic(seg_end - seg_start, seg_hemo, va, vv)
        va = last["arterial_volume_mL"]
        vv = last["venous_volume_mL"]

    # Evaluate instantaneous flows at target_t using right-continuous R_u(target_t)
    ru_now = umbilical_resistance_at(target_t, parameters)
    pa = last["arterial_pressure_mmHg"]
    pv = last["venous_pressure_mmHg"]
    flows = hemodynamic_flows(
        pa,
        pv,
        r_s,
        ru_now,
        hemo["cardiac_resistance_mmHg_s_per_mL"],
        hemo["device_pressure_mmHg"],
        hemo["cardiac_pressure_mmHg"],
    )
    diff = pa - pv
    qu = flows["umbilical_mL_per_s"]
    return {
        "arterial_volume_mL": va,
        "venous_volume_mL": vv,
        "arterial_pressure_mmHg": pa,
        "venous_pressure_mmHg": pv,
        "pressure_difference_mmHg": diff,
        "umbilical_resistance_mmHg_s_per_mL": ru_now,
        "flows": {
            **flows,
            "cerebral_mL_per_s": diff / r_cer,
            "visceral_mL_per_s": diff / r_vis,
            "effective_exchange_umbilical_mL_per_s": (1.0 - f_shunt) * qu,
            "shunted_umbilical_mL_per_s": f_shunt * qu,
        },
    }


def _validate(config: dict) -> dict:
    required = (
        "schema_version",
        "fixture_notice",
        "species",
        "scope",
        "biological_measurements",
        "physiologically_calibrated",
        "human_gestation_prediction",
        "clinical_setpoints",
        "units",
        "time",
        "hemodynamics",
        "resistance_perturbation",
        "systemic_branches",
        "fetal_shunt",
        "initial_content",
        "oxygen",
        "co2",
        "metabolism",
        "device",
        "diagnostics",
        "tolerances",
    )
    _fields(config, required, "config")
    if config["schema_version"] != 1 or isinstance(config["schema_version"], bool):
        raise InputError("schema_version must be integer 1")
    if config["fixture_notice"] != NOTICE:
        raise InputError("fixture_notice must retain the synthetic dimensional extensions declaration")
    if config["species"] != SPECIES or config["scope"] != SCOPE:
        raise InputError("species/scope must be Ovis aries synthetic late-gestation partial support")
    for flag in (
        "biological_measurements",
        "physiologically_calibrated",
        "human_gestation_prediction",
        "clinical_setpoints",
    ):
        if config[flag] is not False:
            raise InputError(f"{flag} must be false")
    _fields(config["units"], tuple(UNIT_CONTRACT), "units")
    if config["units"] != UNIT_CONTRACT:
        raise InputError("units must retain the exact dimensional unit contract")

    _fields(config["time"], ("duration_s", "output_step_s", "substeps_per_output"), "time")
    duration = _number(config["time"]["duration_s"], "duration_s", 1e-6, 1000.0)
    step = _number(config["time"]["output_step_s"], "output_step_s", 1e-6, duration)
    substeps = _integer(config["time"]["substeps_per_output"], "substeps_per_output", 1, 256)
    if duration / step > MAX_OUTPUT_INTERVALS:
        raise InputError(f"At most {MAX_OUTPUT_INTERVALS} output intervals are permitted")

    raw_hemo = config["hemodynamics"]
    hemo_fields = (
        "arterial",
        "venous",
        "umbilical_resistance_mmHg_s_per_mL",
        "cardiac_resistance_mmHg_s_per_mL",
        "device_pressure_mmHg",
        "cardiac_pressure_mmHg",
        "fixed_umbilical_circuit_volume_mL",
    )
    _fields(raw_hemo, hemo_fields, "hemodynamics")
    compartment_fields = (
        "initial_volume_mL",
        "unstressed_volume_mL",
        "compliance_mL_per_mmHg",
        "compliance_volume_growth",
        "reference_volume_mL",
    )
    hemo: dict = {}
    for name in ("arterial", "venous"):
        _fields(raw_hemo[name], compartment_fields, f"{name} hemodynamics")
        item = {
            "initial_volume_mL": _number(raw_hemo[name]["initial_volume_mL"], f"{name} initial volume", 1e-9, 1e6),
            "unstressed_volume_mL": _number(raw_hemo[name]["unstressed_volume_mL"], f"{name} unstressed volume", 0.0, 1e6),
            "compliance_mL_per_mmHg": _number(raw_hemo[name]["compliance_mL_per_mmHg"], f"{name} C0", 1e-9, 1e6),
            "compliance_volume_growth": _number(raw_hemo[name]["compliance_volume_growth"], f"{name} compliance growth", 0.0, 100.0),
            "reference_volume_mL": _number(raw_hemo[name]["reference_volume_mL"], f"{name} reference volume", 1e-9, 1e6),
        }
        pressure(
            item["initial_volume_mL"],
            item["unstressed_volume_mL"],
            item["compliance_mL_per_mmHg"],
            item["compliance_volume_growth"],
            item["reference_volume_mL"],
        )
        hemo[name] = item
    for name, label in (
        ("umbilical_resistance_mmHg_s_per_mL", "umbilical resistance"),
        ("cardiac_resistance_mmHg_s_per_mL", "cardiac resistance"),
    ):
        hemo[name] = _number(raw_hemo[name], label, 1e-9, 1e6)
    hemo["device_pressure_mmHg"] = _number(raw_hemo["device_pressure_mmHg"], "device pressure", -1000.0, 1000.0)
    hemo["cardiac_pressure_mmHg"] = _number(raw_hemo["cardiac_pressure_mmHg"], "cardiac pressure", -1000.0, 1000.0)
    hemo["fixed_umbilical_circuit_volume_mL"] = _number(
        raw_hemo["fixed_umbilical_circuit_volume_mL"], "fixed circuit volume", 0.0, 1e6
    )

    _fields(
        config["resistance_perturbation"],
        ("start_s", "end_s", "delta_umbilical_resistance_mmHg_s_per_mL"),
        "resistance_perturbation",
    )
    raw_pert = config["resistance_perturbation"]
    pert_start = _number(raw_pert["start_s"], "resistance perturbation start_s", 0.0, duration)
    pert_end = _number(raw_pert["end_s"], "resistance perturbation end_s", pert_start, duration)
    pert_delta = _number(
        raw_pert["delta_umbilical_resistance_mmHg_s_per_mL"],
        "resistance perturbation delta",
        0.0,
        1e6,
    )
    if pert_delta > 0.0 and pert_end - pert_start <= 2.0 * KNOT_EPSILON_S:
        raise InputError(
            "Nonzero resistance perturbation requires end_s > start_s + 2 * KNOT_EPSILON_S"
        )
    resistance_perturbation = {
        "start_s": pert_start,
        "end_s": pert_end,
        "delta_umbilical_resistance_mmHg_s_per_mL": pert_delta,
    }

    _fields(
        config["systemic_branches"],
        (
            "cerebral_resistance_mmHg_s_per_mL",
            "visceral_resistance_mmHg_s_per_mL",
            "cerebral_o2_consumption_fraction",
            "cerebral_co2_production_fraction",
        ),
        "systemic_branches",
    )
    raw_branches = config["systemic_branches"]
    systemic_branches = {
        "cerebral_resistance_mmHg_s_per_mL": _number(
            raw_branches["cerebral_resistance_mmHg_s_per_mL"], "cerebral resistance", 1e-9, 1e6
        ),
        "visceral_resistance_mmHg_s_per_mL": _number(
            raw_branches["visceral_resistance_mmHg_s_per_mL"], "visceral resistance", 1e-9, 1e6
        ),
        "cerebral_o2_consumption_fraction": _number(
            raw_branches["cerebral_o2_consumption_fraction"], "cerebral O2 consumption fraction", 0.0, 1.0
        ),
        "cerebral_co2_production_fraction": _number(
            raw_branches["cerebral_co2_production_fraction"], "cerebral CO2 production fraction", 0.0, 1.0
        ),
    }

    _fields(config["fetal_shunt"], ("shunt_fraction",), "fetal_shunt")
    fetal_shunt = {
        "shunt_fraction": _number(config["fetal_shunt"]["shunt_fraction"], "fetal shunt_fraction", 0.0, 0.95),
    }

    _fields(
        config["oxygen"],
        (
            "hemoglobin_g_per_dL",
            "p50_mmHg",
            "hill_exponent",
            "alpha_dissolved_mL_per_dL_per_mmHg",
            "inversion",
        ),
        "oxygen",
    )
    raw_o2 = config["oxygen"]
    _fields(
        raw_o2["inversion"],
        ("max_po2_mmHg", "po2_tolerance_mmHg", "content_tolerance_mL_per_dL", "max_iterations"),
        "O2 inversion",
    )
    oxygen = {
        "hemoglobin_g_per_dL": _number(raw_o2["hemoglobin_g_per_dL"], "hemoglobin", 0.0, 1000.0),
        "p50_mmHg": _number(raw_o2["p50_mmHg"], "P50", 1e-9, 1e6),
        "hill_exponent": _number(raw_o2["hill_exponent"], "Hill exponent", 1e-6, 100.0),
        "alpha_dissolved_mL_per_dL_per_mmHg": _number(
            raw_o2["alpha_dissolved_mL_per_dL_per_mmHg"], "dissolved O2 coefficient", 0.0, 1000.0
        ),
        "max_po2_mmHg": _number(raw_o2["inversion"]["max_po2_mmHg"], "PO2 bracket", 1e-9, 1e6),
        "po2_tolerance_mmHg": _number(raw_o2["inversion"]["po2_tolerance_mmHg"], "PO2 tolerance", 1e-12, 1e3),
        "content_tolerance_mL_per_dL": _number(
            raw_o2["inversion"]["content_tolerance_mL_per_dL"], "O2 content tolerance", 1e-15, 100.0
        ),
        "max_iterations": _integer(raw_o2["inversion"]["max_iterations"], "O2 inversion max_iterations", 1, 10_000),
    }

    _fields(
        config["co2"],
        (
            "solubility_mL_per_dL_per_mmHg",
            "bicarbonate_capacity_mL_per_dL",
            "bicarbonate_half_saturation_mmHg",
            "inversion",
        ),
        "co2",
    )
    raw_co2 = config["co2"]
    _fields(
        raw_co2["inversion"],
        ("max_pco2_mmHg", "pco2_tolerance_mmHg", "content_tolerance_mL_per_dL", "max_iterations"),
        "CO2 inversion",
    )
    co2 = {
        "solubility_mL_per_dL_per_mmHg": _number(
            raw_co2["solubility_mL_per_dL_per_mmHg"], "CO2 solubility", 1e-9, 1000.0
        ),
        "bicarbonate_capacity_mL_per_dL": _number(
            raw_co2["bicarbonate_capacity_mL_per_dL"], "CO2 bicarbonate capacity", 0.0, 1000.0
        ),
        "bicarbonate_half_saturation_mmHg": _number(
            raw_co2["bicarbonate_half_saturation_mmHg"], "CO2 bicarbonate half-saturation", 1e-9, 1e6
        ),
        "max_pco2_mmHg": _number(raw_co2["inversion"]["max_pco2_mmHg"], "PCO2 bracket", 1e-9, 1e6),
        "pco2_tolerance_mmHg": _number(raw_co2["inversion"]["pco2_tolerance_mmHg"], "PCO2 tolerance", 1e-12, 1e3),
        "content_tolerance_mL_per_dL": _number(
            raw_co2["inversion"]["content_tolerance_mL_per_dL"], "CO2 content tolerance", 1e-15, 100.0
        ),
        "max_iterations": _integer(
            raw_co2["inversion"]["max_iterations"], "CO2 inversion max_iterations", 1, 10_000
        ),
    }

    _fields(
        config["initial_content"],
        (
            "arterial_o2_mL_per_dL",
            "venous_o2_mL_per_dL",
            "arterial_co2_mL_per_dL",
            "venous_co2_mL_per_dL",
        ),
        "initial_content",
    )
    initial_content = {name: _number(value, name, 0.0, 1000.0) for name, value in config["initial_content"].items()}
    rate_names = (
        "fetal_o2_consumption_mL_per_s",
        "fetal_co2_production_mL_per_s",
        "placental_o2_consumption_mL_per_s",
        "placental_co2_production_mL_per_s",
    )
    _fields(config["metabolism"], rate_names, "metabolism")
    metabolism = {name: _number(value, name, 0.0, 100.0) for name, value in config["metabolism"].items()}
    device_fields = (
        "po2_mmHg",
        "pco2_mmHg",
        "o2_transfer_coefficient_mL_per_s_per_mmHg",
        "co2_removal_coefficient_mL_per_s_per_mmHg",
        "max_o2_transfer_mL_per_s",
        "max_co2_removal_mL_per_s",
    )
    _fields(config["device"], device_fields, "device")
    raw_device = config["device"]
    device = {
        "po2_mmHg": _number(raw_device["po2_mmHg"], "device PO2", 0.0, 1e6),
        "pco2_mmHg": _number(raw_device["pco2_mmHg"], "device PCO2", 0.0, 1e6),
    }
    for name in device_fields[2:]:
        device[name] = _number(raw_device[name], name, 0.0, 100.0)
    _fields(config["diagnostics"], ("pH_reference", "pco2_reference_mmHg"), "diagnostics")
    diagnostics = {
        "pH_reference": _number(config["diagnostics"]["pH_reference"], "pH reference", 0.0, 14.0),
        "pco2_reference_mmHg": _number(config["diagnostics"]["pco2_reference_mmHg"], "PCO2 reference", 1e-9, 1e6),
    }
    _fields(config["tolerances"], ("blood_conservation_mL", "gas_conservation_mL"), "tolerances")
    tolerances = {name: _number(value, name, 1e-15, 1e-3) for name, value in config["tolerances"].items()}
    return {
        "duration_s": duration,
        "output_step_s": step,
        "substeps": substeps,
        "hemodynamics": hemo,
        "resistance_perturbation": resistance_perturbation,
        "systemic_branches": systemic_branches,
        "fetal_shunt": fetal_shunt,
        "initial_content": initial_content,
        "oxygen": oxygen,
        "co2": co2,
        "metabolism": metabolism,
        "device": device,
        "diagnostics": diagnostics,
        "tolerances": tolerances,
        "units": dict(UNIT_CONTRACT),
    }


def _initial_state(parameters: dict) -> list[float]:
    hemo, content = parameters["hemodynamics"], parameters["initial_content"]
    va, vv = hemo["arterial"]["initial_volume_mL"], hemo["venous"]["initial_volume_mL"]
    return [
        va,
        vv,
        content["arterial_o2_mL_per_dL"] * va * 0.01,
        content["venous_o2_mL_per_dL"] * vv * 0.01,
        content["arterial_co2_mL_per_dL"] * va * 0.01,
        content["venous_co2_mL_per_dL"] * vv * 0.01,
        0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
        0.0, 0.0, 0.0, 0.0,
    ]


def _evaluate(state: list[float], parameters: dict, *, umbilical_resistance_mmHg_s_per_mL: float):
    """Dimensional RHS and diagnostics for one state at a pinned regime R_u; never clips."""
    if len(state) != len(STATE_NAMES):
        raise InputError("State dimension mismatch")
    require_finite(state)
    if any(value < 0.0 for value in state[2:]):
        raise InputError("Gas inventories and cumulative ledgers must be nonnegative")
    hemo = parameters["hemodynamics"]
    branches = parameters["systemic_branches"]
    f_shunt = parameters["fetal_shunt"]["shunt_fraction"]
    va, vv = state[0], state[1]
    arterial, venous = hemo["arterial"], hemo["venous"]
    ca = compliance(va, arterial["compliance_mL_per_mmHg"], arterial["compliance_volume_growth"], arterial["reference_volume_mL"])
    cv = compliance(vv, venous["compliance_mL_per_mmHg"], venous["compliance_volume_growth"], venous["reference_volume_mL"])
    pa = (va - arterial["unstressed_volume_mL"]) / ca
    pv = (vv - venous["unstressed_volume_mL"]) / cv
    diff = pa - pv

    r_cer = branches["cerebral_resistance_mmHg_s_per_mL"]
    r_vis = branches["visceral_resistance_mmHg_s_per_mL"]
    r_s = effective_systemic_resistance(branches)
    q_cer = diff / r_cer
    q_vis = diff / r_vis
    qs = math.fsum((q_cer, q_vis))
    ru = umbilical_resistance_mmHg_s_per_mL
    qu = (diff + hemo["device_pressure_mmHg"]) / ru
    qc = (-diff + hemo["cardiac_pressure_mmHg"]) / hemo["cardiac_resistance_mmHg_s_per_mL"]
    q_shunt = f_shunt * qu
    q_u_eff = (1.0 - f_shunt) * qu
    flows = {
        "systemic_mL_per_s": qs,
        "cerebral_mL_per_s": q_cer,
        "visceral_mL_per_s": q_vis,
        "umbilical_mL_per_s": qu,
        "effective_exchange_umbilical_mL_per_s": q_u_eff,
        "shunted_umbilical_mL_per_s": q_shunt,
        "cardiac_mL_per_s": qc,
    }
    for name, value in flows.items():
        if value < 0.0:
            raise InputError(f"Unsupported reverse flow in {name}")

    oxygen = parameters["oxygen"]
    o2_inv = (
        oxygen["hemoglobin_g_per_dL"],
        oxygen["p50_mmHg"],
        oxygen["hill_exponent"],
        oxygen["alpha_dissolved_mL_per_dL_per_mmHg"],
        oxygen["max_po2_mmHg"],
        oxygen["po2_tolerance_mmHg"],
        oxygen["content_tolerance_mL_per_dL"],
        oxygen["max_iterations"],
    )
    o2_content = {}
    o2_components = {}
    po2 = {}
    for label, volume, inventory in (("arterial", va, state[2]), ("venous", vv, state[3])):
        content = inventory / (volume * 0.01)
        if content < 0.0:
            raise InputError(f"Negative {label} O2 content")
        o2_content[label] = content
        po2[label] = po2_for_oxygen_content(content, *o2_inv)
        o2_components[label] = oxygen_content_components(
            po2[label],
            oxygen["hemoglobin_g_per_dL"],
            oxygen["p50_mmHg"],
            oxygen["hill_exponent"],
            oxygen["alpha_dissolved_mL_per_dL_per_mmHg"],
        )

    co2_cfg = parameters["co2"]
    co2_inv = (
        co2_cfg["solubility_mL_per_dL_per_mmHg"],
        co2_cfg["bicarbonate_capacity_mL_per_dL"],
        co2_cfg["bicarbonate_half_saturation_mmHg"],
        co2_cfg["max_pco2_mmHg"],
        co2_cfg["pco2_tolerance_mmHg"],
        co2_cfg["content_tolerance_mL_per_dL"],
        co2_cfg["max_iterations"],
    )
    co2_content = {}
    co2_components = {}
    pco2 = {}
    for label, volume, inventory in (("arterial", va, state[4]), ("venous", vv, state[5])):
        content = inventory / (volume * 0.01)
        if content < 0.0:
            raise InputError(f"Negative {label} CO2 content")
        co2_content[label] = content
        pco2[label] = pco2_for_co2_content(content, *co2_inv)
        co2_components[label] = co2_content_components(
            pco2[label],
            co2_cfg["solubility_mL_per_dL_per_mmHg"],
            co2_cfg["bicarbonate_capacity_mL_per_dL"],
            co2_cfg["bicarbonate_half_saturation_mmHg"],
        )

    metabolism, device = parameters["metabolism"], parameters["device"]
    fetal_o2 = metabolism["fetal_o2_consumption_mL_per_s"]
    fetal_co2 = metabolism["fetal_co2_production_mL_per_s"]
    cer_o2 = branches["cerebral_o2_consumption_fraction"] * fetal_o2
    vis_o2 = (1.0 - branches["cerebral_o2_consumption_fraction"]) * fetal_o2
    cer_co2 = branches["cerebral_co2_production_fraction"] * fetal_co2
    vis_co2 = (1.0 - branches["cerebral_co2_production_fraction"]) * fetal_co2
    plac_o2 = metabolism["placental_o2_consumption_mL_per_s"]
    plac_co2 = metabolism["placental_co2_production_mL_per_s"]

    # Non-shunted umbilical fraction (1 - f_shunt) contacts the oxygenator exchange surface.
    exchange_scale = 1.0 - f_shunt
    device_o2 = exchange_scale * min(
        device["max_o2_transfer_mL_per_s"],
        device["o2_transfer_coefficient_mL_per_s_per_mmHg"] * max(0.0, device["po2_mmHg"] - po2["arterial"]),
    )
    device_co2 = exchange_scale * min(
        device["max_co2_removal_mL_per_s"],
        device["co2_removal_coefficient_mL_per_s_per_mmHg"] * max(0.0, pco2["arterial"] - device["pco2_mmHg"]),
    )

    def branch_return(flow, arterial_content, external_rate, branch_label):
        if flow == 0.0:
            if external_rate != 0.0:
                raise InputError(f"Zero {branch_label} flow cannot carry a nonzero gas source/sink")
            return arterial_content
        return arterial_content + external_rate / (flow * 0.01)

    return_content = {
        "systemic_o2_mL_per_dL": branch_return(qs, o2_content["arterial"], -fetal_o2, "systemic"),
        "cerebral_o2_mL_per_dL": branch_return(q_cer, o2_content["arterial"], -cer_o2, "cerebral"),
        "visceral_o2_mL_per_dL": branch_return(q_vis, o2_content["arterial"], -vis_o2, "visceral"),
        "effective_umbilical_o2_mL_per_dL": branch_return(q_u_eff, o2_content["arterial"], device_o2 - plac_o2, "effective umbilical"),
        "umbilical_o2_mL_per_dL": branch_return(qu, o2_content["arterial"], device_o2 - plac_o2, "umbilical"),
        "systemic_co2_mL_per_dL": branch_return(qs, co2_content["arterial"], fetal_co2, "systemic"),
        "cerebral_co2_mL_per_dL": branch_return(q_cer, co2_content["arterial"], cer_co2, "cerebral"),
        "visceral_co2_mL_per_dL": branch_return(q_vis, co2_content["arterial"], vis_co2, "visceral"),
        "effective_umbilical_co2_mL_per_dL": branch_return(q_u_eff, co2_content["arterial"], plac_co2 - device_co2, "effective umbilical"),
        "umbilical_co2_mL_per_dL": branch_return(qu, co2_content["arterial"], plac_co2 - device_co2, "umbilical"),
    }
    for name, value in return_content.items():
        if value < 0.0:
            raise InputError(f"Negative return content: {name}")

    derivative = [0.0] * len(STATE_NAMES)
    derivative[0] = math.fsum((qc, -qs, -qu))
    derivative[1] = math.fsum((qs, qu, -qc))
    derivative[2] = math.fsum((
        qc * o2_content["venous"] * 0.01,
        -qs * o2_content["arterial"] * 0.01,
        -qu * o2_content["arterial"] * 0.01,
    ))
    derivative[3] = math.fsum((
        qs * o2_content["arterial"] * 0.01,
        -fetal_o2,
        qu * o2_content["arterial"] * 0.01,
        device_o2,
        -plac_o2,
        -qc * o2_content["venous"] * 0.01,
    ))
    derivative[4] = math.fsum((
        qc * co2_content["venous"] * 0.01,
        -qs * co2_content["arterial"] * 0.01,
        -qu * co2_content["arterial"] * 0.01,
    ))
    derivative[5] = math.fsum((
        qs * co2_content["arterial"] * 0.01,
        fetal_co2,
        qu * co2_content["arterial"] * 0.01,
        plac_co2,
        -device_co2,
        -qc * co2_content["venous"] * 0.01,
    ))
    derivative[6:19] = [
        qs, qu, qc,
        fetal_o2, plac_o2, device_o2,
        fetal_co2, plac_co2, device_co2,
        q_cer, q_vis, q_u_eff, q_shunt,
    ]
    require_finite(derivative)
    details = {
        "arterial_pressure_mmHg": pa,
        "venous_pressure_mmHg": pv,
        "arterial_compliance_mL_per_mmHg": ca,
        "venous_compliance_mL_per_mmHg": cv,
        "effective_systemic_resistance_mmHg_s_per_mL": r_s,
        "umbilical_resistance_mmHg_s_per_mL": ru,
        "shunt_fraction": f_shunt,
        "flows": flows,
        "cerebral_do2_mL_per_s": q_cer * o2_content["arterial"] * 0.01,
        "visceral_do2_mL_per_s": q_vis * o2_content["arterial"] * 0.01,
        "o2_content": o2_content,
        "o2_components": o2_components,
        "po2": po2,
        "co2_content": co2_content,
        "co2_components": co2_components,
        "pco2": pco2,
        "return_content": return_content,
        "oxygenator_o2_mL_per_s": device_o2,
        "oxygenator_co2_removal_mL_per_s": device_co2,
    }
    return derivative, details


def _rk4_step(state: list[float], step_s: float, parameters: dict, *, umbilical_resistance_mmHg_s_per_mL: float) -> list[float]:
    ru = umbilical_resistance_mmHg_s_per_mL
    first, _ = _evaluate(state, parameters, umbilical_resistance_mmHg_s_per_mL=ru)
    second, _ = _evaluate([v + 0.5 * step_s * r for v, r in zip(state, first)], parameters, umbilical_resistance_mmHg_s_per_mL=ru)
    third, _ = _evaluate([v + 0.5 * step_s * r for v, r in zip(state, second)], parameters, umbilical_resistance_mmHg_s_per_mL=ru)
    fourth, _ = _evaluate([v + step_s * r for v, r in zip(state, third)], parameters, umbilical_resistance_mmHg_s_per_mL=ru)
    result = [v + step_s * (a + 2.0 * b + 2.0 * c + d) / 6.0 for v, a, b, c, d in zip(state, first, second, third, fourth)]
    require_finite(result)
    return result


def _conservation_residuals(state: list[float], initial: list[float]) -> dict[str, float]:
    return {
        "arterial_blood": math.fsum((state[0], -initial[0], -state[8], state[6], state[7])),
        "venous_blood": math.fsum((state[1], -initial[1], -state[6], -state[7], state[8])),
        "total_blood": math.fsum((state[0], state[1], -initial[0], -initial[1])),
        "systemic_branch_blood": math.fsum((state[6], -state[15], -state[16])),
        "umbilical_shunt_blood": math.fsum((state[7], -state[17], -state[18])),
        "global_o2": math.fsum((state[2], state[3], -initial[2], -initial[3], -state[11], state[9], state[10])),
        "global_co2": math.fsum((state[4], state[5], -initial[4], -initial[5], -state[12], -state[13], state[14])),
    }


def _assert_conservation(residuals: dict[str, float], tolerances: dict[str, float]) -> None:
    for name in BLOOD_RESIDUALS:
        if abs(residuals[name]) > tolerances["blood_conservation_mL"]:
            raise InputError(f"Blood conservation residual exceeded: {name}")
    for name in GAS_RESIDUALS:
        if abs(residuals[name]) > tolerances["gas_conservation_mL"]:
            raise InputError(f"Gas conservation residual exceeded: {name}")


def _trajectory_row(time_s: float, state: list[float], details: dict, parameters: dict) -> dict:
    row = {
        "time_s": time_s,
        "arterial_volume_mL": state[0],
        "venous_volume_mL": state[1],
        "arterial_o2_inventory_mL": state[2],
        "venous_o2_inventory_mL": state[3],
        "arterial_co2_inventory_mL": state[4],
        "venous_co2_inventory_mL": state[5],
    }
    for name in (
        "arterial_pressure_mmHg",
        "venous_pressure_mmHg",
        "arterial_compliance_mL_per_mmHg",
        "venous_compliance_mL_per_mmHg",
        "effective_systemic_resistance_mmHg_s_per_mL",
        "umbilical_resistance_mmHg_s_per_mL",
        "shunt_fraction",
    ):
        row[name] = details[name]
    for name, value in details["flows"].items():
        row[name] = value
    row["cerebral_do2_mL_per_s"] = details["cerebral_do2_mL_per_s"]
    row["visceral_do2_mL_per_s"] = details["visceral_do2_mL_per_s"]
    for compartment in ("arterial", "venous"):
        row[f"{compartment}_po2_mmHg"] = details["po2"][compartment]
        row[f"{compartment}_pco2_mmHg"] = details["pco2"][compartment]
        row[f"{compartment}_o2_content_mL_per_dL"] = details["o2_content"][compartment]
        row[f"{compartment}_co2_content_mL_per_dL"] = details["co2_content"][compartment]
        for component, value in details["o2_components"][compartment].items():
            row[f"{compartment}_o2_{component}"] = value
        for component, value in details["co2_components"][compartment].items():
            row[f"{compartment}_co2_{component}"] = value
    row.update(details["return_content"])
    row["oxygenator_o2_mL_per_s"] = details["oxygenator_o2_mL_per_s"]
    row["oxygenator_co2_removal_mL_per_s"] = details["oxygenator_co2_removal_mL_per_s"]
    row["pH_surrogate"] = _ph_surrogate(details["pco2"]["venous"], parameters["diagnostics"])
    return row


def _ledger_row(time_s: float, state: list[float], residuals: dict[str, float]) -> dict:
    row = {"time_s": time_s}
    row.update({name: value for name, value in zip(LEDGER_NAMES, state[6:])})
    row.update({f"{name}_residual_mL": value for name, value in residuals.items()})
    return row


def _integrate(parameters: dict, substeps: int | None = None) -> dict:
    count = parameters["substeps"] if substeps is None else _integer(substeps, "substeps override", 1, 256)
    times, knots = _merged_time_grid(parameters)
    intervals = len(times) - 1
    work = intervals * count
    if work > MAX_TOTAL_SUBSTEPS:
        raise InputError(f"Integration exceeds the {MAX_TOTAL_SUBSTEPS}-substep budget")
    state = _initial_state(parameters)
    initial = state[:]
    _evaluate(state, parameters, umbilical_resistance_mmHg_s_per_mL=umbilical_resistance_at(times[0], parameters))
    rows, ledger_rows = [], []
    max_residuals = {name: 0.0 for name in BLOOD_RESIDUALS + GAS_RESIDUALS}

    for index, time in enumerate(times):
        ru_here = umbilical_resistance_at(time, parameters)
        _, details = _evaluate(state, parameters, umbilical_resistance_mmHg_s_per_mL=ru_here)
        residuals = _conservation_residuals(state, initial)
        _assert_conservation(residuals, parameters["tolerances"])
        for name, value in residuals.items():
            max_residuals[name] = max(max_residuals[name], abs(value))
        rows.append(_trajectory_row(time, state, details, parameters))
        ledger_rows.append(_ledger_row(time, state, residuals))
        if index == intervals:
            break
        # Pinned knot-free interval [time, times[index + 1]]: constant regime R_u(time^+).
        substep = (times[index + 1] - time) / count
        for _ in range(count):
            state = _rk4_step(state, substep, parameters, umbilical_resistance_mmHg_s_per_mL=ru_here)
            _evaluate(state, parameters, umbilical_resistance_mmHg_s_per_mL=ru_here)
            residuals = _conservation_residuals(state, initial)
            _assert_conservation(residuals, parameters["tolerances"])
            for name, value in residuals.items():
                max_residuals[name] = max(max_residuals[name], abs(value))
    return {
        "rows": rows,
        "ledger_rows": ledger_rows,
        "max_residuals": max_residuals,
        "substeps": count,
        "work": work,
        "event_knots_s": knots,
    }


def ovine_support_extensions(config_path: Path, output: Path) -> dict:
    """Publish a deterministic T37 synthetic dimensional extensions bundle, receipt last."""
    config, raw = read_json(Path(config_path))
    parameters = _validate(config)
    integrated = _integrate(parameters)
    rows, ledger_rows = integrated["rows"], integrated["ledger_rows"]
    final = rows[-1]
    metadata = {
        "species": SPECIES,
        "scope": SCOPE,
        "dimensional_fixture": True,
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "clinical_setpoints": False,
        "qualification_status": QUALIFICATION_STATUS,
        "fixed_umbilical_circuit_volume_mL": parameters["hemodynamics"]["fixed_umbilical_circuit_volume_mL"],
    }
    report = {
        "schema_version": 1,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "species": SPECIES,
        "scope": SCOPE,
        "units": dict(UNIT_CONTRACT),
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "clinical_setpoints": False,
        "qualification_status": QUALIFICATION_STATUS,
        "n_samples": len(rows),
        "integration": {
            "method": "event-split fixed-step RK4 with pinned resistance knots",
            "substeps_per_output": integrated["substeps"],
            "accepted_substeps": integrated["work"],
            "maximum_substeps": MAX_TOTAL_SUBSTEPS,
            "event_knots_s": integrated["event_knots_s"],
            "terminal_interval": "shortened to the exact duration when off-grid",
            "cumulative_terms": "advanced on the same RK4 schedule as the state",
        },
        "extensions_summary": {
            "effective_systemic_resistance_mmHg_s_per_mL": effective_systemic_resistance(parameters["systemic_branches"]),
            "cerebral_resistance_mmHg_s_per_mL": parameters["systemic_branches"]["cerebral_resistance_mmHg_s_per_mL"],
            "visceral_resistance_mmHg_s_per_mL": parameters["systemic_branches"]["visceral_resistance_mmHg_s_per_mL"],
            "umbilical_resistance_perturbation": dict(parameters["resistance_perturbation"]),
            "bicarbonate_capacity_mL_per_dL": parameters["co2"]["bicarbonate_capacity_mL_per_dL"],
            "bicarbonate_half_saturation_mmHg": parameters["co2"]["bicarbonate_half_saturation_mmHg"],
            "shunt_fraction": parameters["fetal_shunt"]["shunt_fraction"],
        },
        "maximum_absolute_conservation_residuals_mL": integrated["max_residuals"],
        "final_state": {
            name: final[name]
            for name in (
                "arterial_volume_mL",
                "venous_volume_mL",
                "arterial_o2_inventory_mL",
                "venous_o2_inventory_mL",
                "arterial_co2_inventory_mL",
                "venous_co2_inventory_mL",
            )
        },
        "fixed_umbilical_circuit_volume_mL": parameters["hemodynamics"]["fixed_umbilical_circuit_volume_mL"],
        "model_equations": {
            "pressure": "P=(V-V_unstressed)/C(V); C=C0*(1+g*(V/Vref-1)); C must remain positive",
            "blood": "dVa=Qc-Qs-Qu; dVv=Qs+Qu-Qc; Qs=Qcer+Qvis; Qu=Qu_eff+Qshunt",
            "resistance_perturbation": "Ru(t)=Ru0+delta_Ru on [start_s, end_s), Ru0 otherwise; knots pinned in RK4",
            "co2_partitioning": "C_CO2=k_CO2*PCO2 + B_max*PCO2/(K_B+PCO2); fail-closed monotonic bisection inversion",
            "shunt_scaling": "Qu_eff=(1-f_shunt)*Qu; Qshunt=f_shunt*Qu; oxygenator transfer scales with (1-f_shunt)",
            "gas_advection": "each advective inventory term is 0.01*Q*content (mL gas/s)",
            "global_o2": "d(O2a+O2v)/dt=oxygenator_O2-fetal_O2-placental_O2",
            "global_co2": "d(CO2a+CO2v)/dt=fetal_CO2+placental_CO2-oxygenator_CO2_removal",
            "pH_surrogate": "pH_reference-log10(PCO2_venous/PCO2_reference); output only",
        },
        "limits": [
            "All parameters and initial values are invented for numerical conditioning, not physiological targets.",
            "This is not calibrated ovine physiology, a clinical controller, a human-gestation prediction or a source of clinical setpoints.",
            "Synthetic CO2 bicarbonate/buffer partitioning is a saturable algebraic curve, not Henderson-Hasselbalch electrolyte, Bohr/Haldane, renal or full acid-base physiology.",
            "The two-branch systemic split and fetal shunt fraction are synthetic lumped flow partitions, not calibrated fetal cerebral autoregulation or ductus venosus/foramen ovale hemodynamics.",
            "The pH surrogate is an output-only diagnostic and has no dynamic feedback.",
            "The fixed circuit volume is metadata and is not a hidden blood-storage compartment.",
        ],
    }
    plan = reproduction_plan(
        RESULT_KIND,
        {
            "input_config.json": raw,
            "trajectory.csv": b"",
            "cumulative_ledgers.csv": b"",
            "ovine_support_extensions_report.json": b"",
            "REPORT.md": b"",
        },
        metadata,
    )
    lines = [
        "# Synthetic dimensional ovine partial-fetal-support extensions (T37 / D26)",
        "",
        NOTICE,
        "",
        f"- Species: {SPECIES}",
        f"- Scope: {SCOPE}",
        "- Units: seconds, mL blood, mmHg, mL blood/s, mL gas/dL, mL gas/s and dimensionless fractions.",
        f"- Pinned R_u(t) event knots (s): {integrated['event_knots_s']}",
        "",
        "## Conserved equations",
        "",
        "Blood: `dVa=Qc-Qs-Qu`, `dVv=Qs+Qu-Qc`, `Qs=Qcer+Qvis`, `Qu=Qu_eff+Qshunt`.",
        "O2: `d(O2a+O2v)/dt=device_O2-fetal_O2-placental_O2`.",
        "CO2: `d(CO2a+CO2v)/dt=fetal_CO2+placental_CO2-device_CO2_removal` with synthetic `C_CO2 = k_CO2*PCO2 + B_max*PCO2/(K_B+PCO2)`.",
        "Every advective gas-inventory term includes the dimensional `0.01*Q*content` factor.",
        "",
        "## Maximum absolute conservation residuals (mL)",
        "",
    ]
    lines.extend(f"- {name}: {value:.6g}" for name, value in integrated["max_residuals"].items())
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in report["limits"])
    files = {
        "input_config.json": raw,
        "trajectory.csv": csv_bytes(list(rows[0]), rows),
        "cumulative_ledgers.csv": csv_bytes(list(ledger_rows[0]), ledger_rows),
        "ovine_support_extensions_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
        "reproduction_plan.json": json_bytes(plan),
    }
    return publish_bundle(Path(output), kind=RESULT_KIND, input_raw=raw, files=files, metadata=metadata)
