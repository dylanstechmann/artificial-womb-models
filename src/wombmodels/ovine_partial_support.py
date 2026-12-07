"""Synthetic dimensional ovine partial-fetal-support numerical core.

This is an offline research software fixture for species Ovis aries with a
synthetic late-gestation scope label. Every fixture number is invented for
numerical conditioning. Nothing is biologically measured or calibrated, and
nothing predicts human gestation or supplies clinical/device setpoints.

Blood inventories use mL, pressures mmHg, flows mL/s, gas contents
mL-gas/dL, and gas inventories/rates mL-gas and mL-gas/s. Consequently the
content-to-inventory conversion is exactly ``0.01 * flow * content``. The
advection equations below use that factor; omitting it would mix dL and mL
and break the dimensional gas ledger.

The fixed umbilical-circuit volume is metadata only, never hidden storage.
CO2 is a linear content law, not bicarbonate, buffering, ventilation or full
acid-base physiology. The output-only pH surrogate never enters a derivative.
No state or return content is clipped: invalid, negative or reverse-flow
regimes fail closed instead.

The shared CLI and bounded reproduction runner expose this same numerical
core. Bundle verification establishes integrity only; exact replay establishes
deterministic software output for the same implementation and input bytes.
"""
from __future__ import annotations

import math
from pathlib import Path

from .artifacts import (InputError, csv_bytes, json_bytes, publish_bundle,
                        read_json, reproduction_plan)
from .numerics import output_times, require_finite

RESULT_KIND = "dimensional_ovine_partial_fetal_support"
QUALIFICATION_STATUS = "dimensional_software_checks_passed"
SPECIES = "Ovis aries"
SCOPE = "synthetic_late_gestation_partial_fetal_support"
NOTICE = (
    "Explicitly synthetic dimensional Ovis aries late-gestation partial-fetal-support "
    "software fixture; every number is invented for numerical conditioning, not a "
    "physiological target; no biological measurements, calibration, human prediction, "
    "clinical setpoints or machine control."
)
UNIT_CONTRACT = {
    "time": "s",
    "blood_volume": "mL",
    "pressure": "mmHg",
    "resistance": "mmHg_s_per_mL",
    "compliance": "mL_per_mmHg",
    "blood_flow": "mL_per_s",
    "gas_content": "mL_gas_per_dL",
    "gas_inventory": "mL_gas",
    "gas_rate": "mL_gas_per_s",
    "hemoglobin": "g_per_dL",
}
MAX_OUTPUT_INTERVALS = 50_000
MAX_TOTAL_SUBSTEPS = 2_000_000

STATE_NAMES = (
    "arterial_volume_mL", "venous_volume_mL",
    "arterial_o2_inventory_mL", "venous_o2_inventory_mL",
    "arterial_co2_inventory_mL", "venous_co2_inventory_mL",
    "transported_systemic_blood_mL", "transported_umbilical_blood_mL",
    "transported_cardiac_blood_mL", "fetal_o2_consumed_mL",
    "placental_o2_consumed_mL", "oxygenator_o2_added_mL",
    "fetal_co2_produced_mL", "placental_co2_produced_mL",
    "oxygenator_co2_removed_mL",
)
LEDGER_NAMES = STATE_NAMES[6:]
BLOOD_RESIDUALS = ("arterial_blood", "venous_blood", "total_blood")
GAS_RESIDUALS = ("global_o2", "global_co2")


def _fields(value, required, label):
    if not isinstance(value, dict) or set(value) != set(required):
        raise InputError(f"{label} must contain exactly: {', '.join(required)}")


def _number(value, label, low=0.0, high=1_000_000.0):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{label} must be a finite number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise InputError(f"{label} must be a finite number") from exc
    if not math.isfinite(result) or not low <= result <= high:
        raise InputError(f"{label} must lie in [{low}, {high}]")
    return result


def _integer(value, label, low, high):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise InputError(f"{label} must be an integer in [{low}, {high}]")
    return value


def _hill(po2_mmHg, p50_mmHg, exponent):
    if po2_mmHg == 0.0:
        return 0.0
    log_ratio = exponent * math.log(po2_mmHg / p50_mmHg)
    if log_ratio > 700.0:
        return 1.0
    if log_ratio < -745.0:
        return 0.0
    ratio_power = math.exp(log_ratio)
    return ratio_power / (1.0 + ratio_power)


def oxygen_content_components(po2_mmHg, hemoglobin_g_per_dL, p50_mmHg,
                              hill_exponent, alpha_dissolved):
    """Return Hb-bound, dissolved and total O2 content in mL O2/dL blood."""
    po2 = _number(po2_mmHg, "PO2", 0.0, 1_000_000.0)
    hb = _number(hemoglobin_g_per_dL, "hemoglobin", 0.0, 1_000.0)
    p50 = _number(p50_mmHg, "P50", 1e-12, 1_000_000.0)
    exponent = _number(hill_exponent, "Hill exponent", 1e-12, 100.0)
    alpha = _number(alpha_dissolved, "dissolved O2 coefficient", 0.0, 1_000.0)
    bound = 1.34 * hb * _hill(po2, p50, exponent)
    dissolved = alpha * po2
    return {"hb_bound_mL_per_dL": bound,
            "dissolved_mL_per_dL": dissolved,
            "total_mL_per_dL": math.fsum((bound, dissolved))}


def po2_for_oxygen_content(content_mL_per_dL, hemoglobin_g_per_dL, p50_mmHg,
                           hill_exponent, alpha_dissolved, max_po2_mmHg,
                           po2_tolerance_mmHg, content_tolerance_mL_per_dL,
                           max_iterations):
    """Bounded bisection inversion with explicit bracket/tolerance failures."""
    target = _number(content_mL_per_dL, "O2 content", 0.0, 1_000_000.0)
    upper = _number(max_po2_mmHg, "PO2 bracket maximum", 1e-12, 1_000_000.0)
    pressure_tolerance = _number(po2_tolerance_mmHg, "PO2 tolerance", 1e-15, upper)
    content_tolerance = _number(content_tolerance_mL_per_dL,
                                "O2 content tolerance", 1e-15, 1_000.0)
    iterations = _integer(max_iterations, "O2 inversion max_iterations", 1, 10_000)
    high_content = oxygen_content_components(
        upper, hemoglobin_g_per_dL, p50_mmHg, hill_exponent, alpha_dissolved,
    )["total_mL_per_dL"]
    if target > high_content:
        raise InputError("O2 inversion PO2 bracket exhausted")
    if target == 0.0:
        return 0.0
    if target == high_content:
        return upper
    low, high = 0.0, upper
    for _ in range(iterations):
        middle = (low + high) / 2.0
        content = oxygen_content_components(
            middle, hemoglobin_g_per_dL, p50_mmHg, hill_exponent, alpha_dissolved,
        )["total_mL_per_dL"]
        if content < target:
            low = middle
        else:
            high = middle
        if high - low <= pressure_tolerance:
            candidate = (low + high) / 2.0
            residual = abs(oxygen_content_components(
                candidate, hemoglobin_g_per_dL, p50_mmHg, hill_exponent,
                alpha_dissolved,
            )["total_mL_per_dL"] - target)
            if residual <= content_tolerance:
                return candidate
            raise InputError("O2 inversion content tolerance failed")
    raise InputError("O2 inversion iteration/tolerance budget exhausted")


def compliance(volume_mL, c0_mL_per_mmHg, volume_growth, reference_volume_mL):
    """Positive volume-dependent compliance; invalid states are not clipped."""
    volume = _number(volume_mL, "blood volume", 0.0, 1_000_000.0)
    c0 = _number(c0_mL_per_mmHg, "C0 compliance", 1e-12, 1_000_000.0)
    growth = _number(volume_growth, "compliance volume growth", 0.0, 1_000.0)
    reference = _number(reference_volume_mL, "reference volume", 1e-12, 1_000_000.0)
    if volume <= 0.0:
        raise InputError("Blood volume must be positive")
    result = c0 * (1.0 + growth * (volume / reference - 1.0))
    if not math.isfinite(result) or result <= 0.0:
        raise InputError("Volume-dependent compliance must be positive")
    return result


def pressure(volume_mL, unstressed_volume_mL, c0_mL_per_mmHg,
             volume_growth, reference_volume_mL):
    """P=(V-V_unstressed)/C(V), with fail-closed state validation."""
    volume = _number(volume_mL, "blood volume", 0.0, 1_000_000.0)
    unstressed = _number(unstressed_volume_mL, "unstressed volume", 0.0, 1_000_000.0)
    return (volume - unstressed) / compliance(
        volume, c0_mL_per_mmHg, volume_growth, reference_volume_mL,
    )


def hemodynamic_flows(pa_mmHg, pv_mmHg, systemic_resistance_mmHg_s_per_mL,
                      umbilical_resistance_mmHg_s_per_mL, cardiac_resistance_mmHg_s_per_mL,
                      device_pressure_mmHg, cardiac_pressure_mmHg):
    """Return the three signed flows; callers decide whether signs are supported."""
    difference = pa_mmHg - pv_mmHg
    return {
        "systemic_mL_per_s": difference / systemic_resistance_mmHg_s_per_mL,
        "umbilical_mL_per_s": (difference + device_pressure_mmHg) / umbilical_resistance_mmHg_s_per_mL,
        "cardiac_mL_per_s": (-difference + cardiac_pressure_mmHg) / cardiac_resistance_mmHg_s_per_mL,
    }


def constant_compliance_analytic(time_s, hemodynamics, arterial_volume_mL,
                                 venous_volume_mL):
    """Exact two-volume affine trajectory for constant compliances.

    With D=Pa-Pv and K=1/Rs+1/Ru+1/Rc,
    D(t)=D_eq+(D(0)-D_eq)*exp(-K*(1/Ca+1/Cv)*t). The same exponential
    approaches the constant-flow equilibrium in each volume coordinate.
    """
    time = _number(time_s, "analytic time", 0.0, 1_000_000.0)
    va0 = _number(arterial_volume_mL, "initial arterial volume", 1e-12, 1_000_000.0)
    vv0 = _number(venous_volume_mL, "initial venous volume", 1e-12, 1_000_000.0)
    arterial, venous = hemodynamics["arterial"], hemodynamics["venous"]
    if arterial["compliance_volume_growth"] != 0.0 or venous["compliance_volume_growth"] != 0.0:
        raise InputError("Analytic hemodynamics requires constant compliance")
    ca, cv = arterial["compliance_mL_per_mmHg"], venous["compliance_mL_per_mmHg"]
    rs = hemodynamics["systemic_resistance_mmHg_s_per_mL"]
    ru = hemodynamics["umbilical_resistance_mmHg_s_per_mL"]
    rc = hemodynamics["cardiac_resistance_mmHg_s_per_mL"]
    p_device = hemodynamics["device_pressure_mmHg"]
    p_cardiac = hemodynamics["cardiac_pressure_mmHg"]
    pa0 = pressure(va0, arterial["unstressed_volume_mL"], ca, 0.0,
                   arterial["reference_volume_mL"])
    pv0 = pressure(vv0, venous["unstressed_volume_mL"], cv, 0.0,
                   venous["reference_volume_mL"])
    rate = 1.0 / rs + 1.0 / ru + 1.0 / rc
    drive = p_cardiac / rc - p_device / ru
    d_eq = drive / rate
    decay_rate = rate * (1.0 / ca + 1.0 / cv)
    total = va0 + vv0
    pv_eq = (total - arterial["unstressed_volume_mL"]
             - venous["unstressed_volume_mL"] - ca * d_eq) / (ca + cv)
    pa_eq = pv_eq + d_eq
    va_eq = arterial["unstressed_volume_mL"] + ca * pa_eq
    decay = math.exp(-decay_rate * time)
    va = va_eq + (va0 - va_eq) * decay
    vv = total - va
    pa = pressure(va, arterial["unstressed_volume_mL"], ca, 0.0,
                  arterial["reference_volume_mL"])
    pv = pressure(vv, venous["unstressed_volume_mL"], cv, 0.0,
                  venous["reference_volume_mL"])
    return {"arterial_volume_mL": va, "venous_volume_mL": vv,
            "arterial_pressure_mmHg": pa, "venous_pressure_mmHg": pv,
            "pressure_difference_mmHg": pa - pv,
            "equilibrium_pressure_difference_mmHg": d_eq,
            "decay_rate_per_s": decay_rate,
            "flows": hemodynamic_flows(pa, pv, rs, ru, rc, p_device, p_cardiac)}


def _validate(config):
    required = ("schema_version", "fixture_notice", "species", "scope",
                "biological_measurements", "physiologically_calibrated",
                "human_gestation_prediction", "clinical_setpoints", "units",
                "time", "hemodynamics", "initial_content", "oxygen", "co2",
                "metabolism", "device", "diagnostics", "tolerances")
    _fields(config, required, "config")
    if config["schema_version"] != 1 or isinstance(config["schema_version"], bool):
        raise InputError("schema_version must be integer 1")
    if config["fixture_notice"] != NOTICE:
        raise InputError("fixture_notice must retain the synthetic dimensional declaration")
    if config["species"] != SPECIES or config["scope"] != SCOPE:
        raise InputError("species/scope must be Ovis aries synthetic late-gestation partial support")
    for flag in ("biological_measurements", "physiologically_calibrated",
                 "human_gestation_prediction", "clinical_setpoints"):
        if config[flag] is not False:
            raise InputError(f"{flag} must be false")
    _fields(config["units"], tuple(UNIT_CONTRACT), "units")
    if config["units"] != UNIT_CONTRACT:
        raise InputError("units must retain the exact dimensional unit contract")

    _fields(config["time"], ("duration_s", "output_step_s", "substeps_per_output"), "time")
    duration = _number(config["time"]["duration_s"], "duration_s", 1e-6, 1000.0)
    step = _number(config["time"]["output_step_s"], "output_step_s", 1e-6, duration)
    substeps = _integer(config["time"]["substeps_per_output"],
                        "substeps_per_output", 1, 256)
    if duration / step > MAX_OUTPUT_INTERVALS:
        raise InputError(f"At most {MAX_OUTPUT_INTERVALS} output intervals are permitted")

    raw_hemo = config["hemodynamics"]
    hemo_fields = ("arterial", "venous", "systemic_resistance_mmHg_s_per_mL",
                   "umbilical_resistance_mmHg_s_per_mL", "cardiac_resistance_mmHg_s_per_mL",
                   "device_pressure_mmHg", "cardiac_pressure_mmHg",
                   "fixed_umbilical_circuit_volume_mL")
    _fields(raw_hemo, hemo_fields, "hemodynamics")
    compartment_fields = ("initial_volume_mL", "unstressed_volume_mL",
                          "compliance_mL_per_mmHg", "compliance_volume_growth",
                          "reference_volume_mL")
    hemo = {}
    for name in ("arterial", "venous"):
        _fields(raw_hemo[name], compartment_fields, f"{name} hemodynamics")
        item = {
            "initial_volume_mL": _number(raw_hemo[name]["initial_volume_mL"],
                                         f"{name} initial volume", 1e-9, 1e6),
            "unstressed_volume_mL": _number(raw_hemo[name]["unstressed_volume_mL"],
                                            f"{name} unstressed volume", 0.0, 1e6),
            "compliance_mL_per_mmHg": _number(raw_hemo[name]["compliance_mL_per_mmHg"],
                                               f"{name} C0", 1e-9, 1e6),
            "compliance_volume_growth": _number(raw_hemo[name]["compliance_volume_growth"],
                                                 f"{name} compliance growth", 0.0, 100.0),
            "reference_volume_mL": _number(raw_hemo[name]["reference_volume_mL"],
                                            f"{name} reference volume", 1e-9, 1e6),
        }
        pressure(item["initial_volume_mL"], item["unstressed_volume_mL"],
                 item["compliance_mL_per_mmHg"], item["compliance_volume_growth"],
                 item["reference_volume_mL"])
        hemo[name] = item
    for name, label in (("systemic_resistance_mmHg_s_per_mL", "systemic resistance"),
                        ("umbilical_resistance_mmHg_s_per_mL", "umbilical resistance"),
                        ("cardiac_resistance_mmHg_s_per_mL", "cardiac resistance")):
        hemo[name] = _number(raw_hemo[name], label, 1e-9, 1e6)
    hemo["device_pressure_mmHg"] = _number(raw_hemo["device_pressure_mmHg"],
                                             "device pressure", -1000.0, 1000.0)
    hemo["cardiac_pressure_mmHg"] = _number(raw_hemo["cardiac_pressure_mmHg"],
                                              "cardiac pressure", -1000.0, 1000.0)
    hemo["fixed_umbilical_circuit_volume_mL"] = _number(
        raw_hemo["fixed_umbilical_circuit_volume_mL"], "fixed circuit volume", 0.0, 1e6)

    _fields(config["oxygen"],
            ("hemoglobin_g_per_dL", "p50_mmHg", "hill_exponent",
             "alpha_dissolved_mL_per_dL_per_mmHg", "inversion"), "oxygen")
    raw_o2 = config["oxygen"]
    _fields(raw_o2["inversion"],
            ("max_po2_mmHg", "po2_tolerance_mmHg",
             "content_tolerance_mL_per_dL", "max_iterations"), "O2 inversion")
    oxygen = {
        "hemoglobin_g_per_dL": _number(raw_o2["hemoglobin_g_per_dL"], "hemoglobin", 0.0, 1000.0),
        "p50_mmHg": _number(raw_o2["p50_mmHg"], "P50", 1e-9, 1e6),
        "hill_exponent": _number(raw_o2["hill_exponent"], "Hill exponent", 1e-6, 100.0),
        "alpha_dissolved_mL_per_dL_per_mmHg": _number(
            raw_o2["alpha_dissolved_mL_per_dL_per_mmHg"], "dissolved O2 coefficient", 0.0, 1000.0),
        "max_po2_mmHg": _number(raw_o2["inversion"]["max_po2_mmHg"], "PO2 bracket", 1e-9, 1e6),
        "po2_tolerance_mmHg": _number(raw_o2["inversion"]["po2_tolerance_mmHg"],
                                       "PO2 tolerance", 1e-12, 1e3),
        "content_tolerance_mL_per_dL": _number(
            raw_o2["inversion"]["content_tolerance_mL_per_dL"], "O2 content tolerance", 1e-15, 100.0),
        "max_iterations": _integer(raw_o2["inversion"]["max_iterations"],
                                   "O2 inversion max_iterations", 1, 10_000),
    }
    _fields(config["co2"], ("solubility_mL_per_dL_per_mmHg",), "co2")
    co2 = {"solubility_mL_per_dL_per_mmHg": _number(
        config["co2"]["solubility_mL_per_dL_per_mmHg"], "CO2 solubility", 1e-9, 1000.0)}

    _fields(config["initial_content"],
            ("arterial_o2_mL_per_dL", "venous_o2_mL_per_dL",
             "arterial_co2_mL_per_dL", "venous_co2_mL_per_dL"), "initial_content")
    initial_content = {name: _number(value, name, 0.0, 1000.0)
                       for name, value in config["initial_content"].items()}
    rate_names = ("fetal_o2_consumption_mL_per_s", "fetal_co2_production_mL_per_s",
                  "placental_o2_consumption_mL_per_s", "placental_co2_production_mL_per_s")
    _fields(config["metabolism"], rate_names, "metabolism")
    metabolism = {name: _number(value, name, 0.0, 100.0)
                  for name, value in config["metabolism"].items()}
    device_fields = ("po2_mmHg", "pco2_mmHg", "o2_transfer_coefficient_mL_per_s_per_mmHg",
                     "co2_removal_coefficient_mL_per_s_per_mmHg",
                     "max_o2_transfer_mL_per_s", "max_co2_removal_mL_per_s")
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
        "pco2_reference_mmHg": _number(config["diagnostics"]["pco2_reference_mmHg"],
                                        "PCO2 reference", 1e-9, 1e6),
    }
    _fields(config["tolerances"], ("blood_conservation_mL", "gas_conservation_mL"), "tolerances")
    tolerances = {name: _number(value, name, 1e-15, 1e-3)
                  for name, value in config["tolerances"].items()}
    return {"duration_s": duration, "output_step_s": step, "substeps": substeps,
            "hemodynamics": hemo, "initial_content": initial_content,
            "oxygen": oxygen, "co2": co2, "metabolism": metabolism,
            "device": device, "diagnostics": diagnostics, "tolerances": tolerances,
            "units": dict(UNIT_CONTRACT)}


def _initial_state(parameters):
    hemo, content = parameters["hemodynamics"], parameters["initial_content"]
    va, vv = hemo["arterial"]["initial_volume_mL"], hemo["venous"]["initial_volume_mL"]
    return [va, vv,
            content["arterial_o2_mL_per_dL"] * va * 0.01,
            content["venous_o2_mL_per_dL"] * vv * 0.01,
            content["arterial_co2_mL_per_dL"] * va * 0.01,
            content["venous_co2_mL_per_dL"] * vv * 0.01,
            0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]


def _evaluate(state, parameters):
    """Dimensional RHS and diagnostics for one state; no clipping is performed."""
    if len(state) != len(STATE_NAMES):
        raise InputError("State dimension mismatch")
    require_finite(state)
    if any(value < 0.0 for value in state[2:]):
        raise InputError("Gas inventories and cumulative ledgers must be nonnegative")
    hemo = parameters["hemodynamics"]
    va, vv = state[0], state[1]
    arterial, venous = hemo["arterial"], hemo["venous"]
    ca = compliance(va, arterial["compliance_mL_per_mmHg"],
                    arterial["compliance_volume_growth"], arterial["reference_volume_mL"])
    cv = compliance(vv, venous["compliance_mL_per_mmHg"],
                    venous["compliance_volume_growth"], venous["reference_volume_mL"])
    pa = (va - arterial["unstressed_volume_mL"]) / ca
    pv = (vv - venous["unstressed_volume_mL"]) / cv
    flows = hemodynamic_flows(
        pa, pv, hemo["systemic_resistance_mmHg_s_per_mL"], hemo["umbilical_resistance_mmHg_s_per_mL"],
        hemo["cardiac_resistance_mmHg_s_per_mL"], hemo["device_pressure_mmHg"],
        hemo["cardiac_pressure_mmHg"],
    )
    for name, value in flows.items():
        if value < 0.0:
            raise InputError(f"Unsupported reverse flow in {name}")
    qs, qu, qc = (flows["systemic_mL_per_s"], flows["umbilical_mL_per_s"],
                  flows["cardiac_mL_per_s"])

    oxygen = parameters["oxygen"]
    inversion = (oxygen["hemoglobin_g_per_dL"], oxygen["p50_mmHg"],
                 oxygen["hill_exponent"], oxygen["alpha_dissolved_mL_per_dL_per_mmHg"],
                 oxygen["max_po2_mmHg"], oxygen["po2_tolerance_mmHg"],
                 oxygen["content_tolerance_mL_per_dL"], oxygen["max_iterations"])
    contents = {}
    components = {}
    po2 = {}
    for label, volume, inventory in (("arterial", va, state[2]), ("venous", vv, state[3])):
        content = inventory / (volume * 0.01)
        if content < 0.0:
            raise InputError(f"Negative {label} O2 content")
        contents[label] = content
        po2[label] = po2_for_oxygen_content(content, *inversion)
        components[label] = oxygen_content_components(
            po2[label], oxygen["hemoglobin_g_per_dL"], oxygen["p50_mmHg"],
            oxygen["hill_exponent"], oxygen["alpha_dissolved_mL_per_dL_per_mmHg"],
        )
    k_co2 = parameters["co2"]["solubility_mL_per_dL_per_mmHg"]
    co2_content = {"arterial": state[4] / (va * 0.01), "venous": state[5] / (vv * 0.01)}
    if min(co2_content.values()) < 0.0:
        raise InputError("Negative CO2 content")
    pco2 = {label: value / k_co2 for label, value in co2_content.items()}

    metabolism, device = parameters["metabolism"], parameters["device"]
    fetal_o2 = metabolism["fetal_o2_consumption_mL_per_s"]
    fetal_co2 = metabolism["fetal_co2_production_mL_per_s"]
    plac_o2 = metabolism["placental_o2_consumption_mL_per_s"]
    plac_co2 = metabolism["placental_co2_production_mL_per_s"]
    device_o2 = min(device["max_o2_transfer_mL_per_s"],
                    device["o2_transfer_coefficient_mL_per_s_per_mmHg"]
                    * max(0.0, device["po2_mmHg"] - po2["arterial"]))
    device_co2 = min(device["max_co2_removal_mL_per_s"],
                     device["co2_removal_coefficient_mL_per_s_per_mmHg"]
                     * max(0.0, pco2["arterial"] - device["pco2_mmHg"]))

    def systemic_return(arterial_content, external_rate):
        if qs == 0.0:
            if external_rate != 0.0:
                raise InputError("Zero systemic flow cannot carry a nonzero gas source/sink")
            return arterial_content
        return arterial_content + external_rate / (qs * 0.01)

    def umbilical_return(arterial_content, external_rate):
        if qu == 0.0:
            if external_rate != 0.0:
                raise InputError("Zero umbilical flow cannot carry a nonzero gas source/sink")
            return arterial_content
        return arterial_content + external_rate / (qu * 0.01)

    return_content = {
        "systemic_o2_mL_per_dL": systemic_return(contents["arterial"], -fetal_o2),
        "umbilical_o2_mL_per_dL": umbilical_return(contents["arterial"], device_o2 - plac_o2),
        "systemic_co2_mL_per_dL": systemic_return(co2_content["arterial"], fetal_co2),
        "umbilical_co2_mL_per_dL": umbilical_return(co2_content["arterial"], plac_co2 - device_co2),
    }
    for name, value in return_content.items():
        if value < 0.0:
            raise InputError(f"Negative return content: {name}")

    derivative = [0.0] * len(STATE_NAMES)
    derivative[0] = math.fsum((qc, -qs, -qu))
    derivative[1] = math.fsum((qs, qu, -qc))
    # Donor-path advection: cardiac venous->arterial, systemic and umbilical
    # arterial->venous. The 0.01 factor converts mL/dL times mL/s to mL/s.
    derivative[2] = math.fsum((qc * contents["venous"] * 0.01,
                               -qs * contents["arterial"] * 0.01,
                               -qu * contents["arterial"] * 0.01))
    derivative[3] = math.fsum((qs * contents["arterial"] * 0.01, -fetal_o2,
                               qu * contents["arterial"] * 0.01, device_o2, -plac_o2,
                               -qc * contents["venous"] * 0.01))
    derivative[4] = math.fsum((qc * co2_content["venous"] * 0.01,
                               -qs * co2_content["arterial"] * 0.01,
                               -qu * co2_content["arterial"] * 0.01))
    derivative[5] = math.fsum((qs * co2_content["arterial"] * 0.01, fetal_co2,
                               qu * co2_content["arterial"] * 0.01, plac_co2, -device_co2,
                               -qc * co2_content["venous"] * 0.01))
    derivative[6:15] = [qs, qu, qc, fetal_o2, plac_o2, device_o2,
                        fetal_co2, plac_co2, device_co2]
    require_finite(derivative)
    details = {"arterial_pressure_mmHg": pa, "venous_pressure_mmHg": pv,
               "arterial_compliance_mL_per_mmHg": ca,
               "venous_compliance_mL_per_mmHg": cv, "flows": flows,
               "o2_content": contents, "o2_components": components, "po2": po2,
               "co2_content": co2_content, "pco2": pco2,
               "return_content": return_content,
               "oxygenator_o2_mL_per_s": device_o2,
               "oxygenator_co2_removal_mL_per_s": device_co2}
    return derivative, details


def _rk4_step(state, step_s, parameters):
    first, _ = _evaluate(state, parameters)
    second, _ = _evaluate([value + 0.5 * step_s * rate
                           for value, rate in zip(state, first)], parameters)
    third, _ = _evaluate([value + 0.5 * step_s * rate
                          for value, rate in zip(state, second)], parameters)
    fourth, _ = _evaluate([value + step_s * rate
                          for value, rate in zip(state, third)], parameters)
    result = [value + step_s * (a + 2.0 * b + 2.0 * c + d) / 6.0
              for value, a, b, c, d in zip(state, first, second, third, fourth)]
    require_finite(result)
    return result


def _conservation_residuals(state, initial):
    arterial_blood = math.fsum((state[0], -initial[0], -state[8], state[6], state[7]))
    venous_blood = math.fsum((state[1], -initial[1], -state[6], -state[7], state[8]))
    total_blood = math.fsum((state[0], state[1], -initial[0], -initial[1]))
    global_o2 = math.fsum((state[2], state[3], -initial[2], -initial[3],
                           -state[11], state[9], state[10]))
    global_co2 = math.fsum((state[4], state[5], -initial[4], -initial[5],
                            -state[12], -state[13], state[14]))
    return {"arterial_blood": arterial_blood, "venous_blood": venous_blood,
            "total_blood": total_blood, "global_o2": global_o2, "global_co2": global_co2}


def _assert_conservation(residuals, tolerances):
    for name in BLOOD_RESIDUALS:
        if abs(residuals[name]) > tolerances["blood_conservation_mL"]:
            raise InputError(f"Blood conservation residual exceeded: {name}")
    for name in GAS_RESIDUALS:
        if abs(residuals[name]) > tolerances["gas_conservation_mL"]:
            raise InputError(f"Gas conservation residual exceeded: {name}")


def _ph_surrogate(venous_pco2_mmHg, diagnostics):
    # JSON has no portable -Infinity. Zero PCO2 is explicitly undefined rather
    # than clipped to a positive value. This diagnostic never enters the RHS.
    if venous_pco2_mmHg == 0.0:
        return None
    return diagnostics["pH_reference"] - math.log10(
        venous_pco2_mmHg / diagnostics["pco2_reference_mmHg"])


def _trajectory_row(time_s, state, details, parameters):
    row = {"time_s": time_s,
           "arterial_volume_mL": state[0], "venous_volume_mL": state[1],
           "arterial_o2_inventory_mL": state[2], "venous_o2_inventory_mL": state[3],
           "arterial_co2_inventory_mL": state[4], "venous_co2_inventory_mL": state[5]}
    for name in ("arterial_pressure_mmHg", "venous_pressure_mmHg",
                 "arterial_compliance_mL_per_mmHg", "venous_compliance_mL_per_mmHg"):
        row[name] = details[name]
    for name, value in details["flows"].items():
        row[name] = value
    for compartment in ("arterial", "venous"):
        row[f"{compartment}_po2_mmHg"] = details["po2"][compartment]
        row[f"{compartment}_pco2_mmHg"] = details["pco2"][compartment]
        row[f"{compartment}_o2_content_mL_per_dL"] = details["o2_content"][compartment]
        row[f"{compartment}_co2_content_mL_per_dL"] = details["co2_content"][compartment]
        for component, value in details["o2_components"][compartment].items():
            row[f"{compartment}_o2_{component}"] = value
    row.update(details["return_content"])
    row["oxygenator_o2_mL_per_s"] = details["oxygenator_o2_mL_per_s"]
    row["oxygenator_co2_removal_mL_per_s"] = details["oxygenator_co2_removal_mL_per_s"]
    row["pH_surrogate"] = _ph_surrogate(details["pco2"]["venous"], parameters["diagnostics"])
    return row


def _ledger_row(time_s, state, residuals):
    row = {"time_s": time_s}
    row.update({name: value for name, value in zip(LEDGER_NAMES, state[6:])})
    row.update({f"{name}_residual_mL": value for name, value in residuals.items()})
    return row


def _integrate(parameters, substeps=None):
    count = parameters["substeps"] if substeps is None else _integer(
        substeps, "substeps override", 1, 256)
    times = output_times(parameters["duration_s"], parameters["output_step_s"])
    intervals = len(times) - 1
    work = intervals * count
    if work > MAX_TOTAL_SUBSTEPS:
        raise InputError(f"Integration exceeds the {MAX_TOTAL_SUBSTEPS}-substep budget")
    state = _initial_state(parameters)
    initial = state[:]
    _evaluate(state, parameters)
    rows, ledger_rows = [], []
    max_residuals = {name: 0.0 for name in BLOOD_RESIDUALS + GAS_RESIDUALS}
    for index, time in enumerate(times):
        _, details = _evaluate(state, parameters)
        residuals = _conservation_residuals(state, initial)
        _assert_conservation(residuals, parameters["tolerances"])
        for name, value in residuals.items():
            max_residuals[name] = max(max_residuals[name], abs(value))
        rows.append(_trajectory_row(time, state, details, parameters))
        ledger_rows.append(_ledger_row(time, state, residuals))
        if index == intervals:
            break
        substep = (times[index + 1] - time) / count
        for _ in range(count):
            state = _rk4_step(state, substep, parameters)
            _evaluate(state, parameters)
            residuals = _conservation_residuals(state, initial)
            _assert_conservation(residuals, parameters["tolerances"])
            for name, value in residuals.items():
                max_residuals[name] = max(max_residuals[name], abs(value))
    return {"rows": rows, "ledger_rows": ledger_rows,
            "max_residuals": max_residuals, "substeps": count, "work": work}


def ovine_partial_support(config_path: Path, output: Path) -> dict:
    """Publish a deterministic synthetic dimensional bundle, receipt last."""
    config, raw = read_json(Path(config_path))
    parameters = _validate(config)
    integrated = _integrate(parameters)
    rows, ledger_rows = integrated["rows"], integrated["ledger_rows"]
    final = rows[-1]
    metadata = {"species": SPECIES, "scope": SCOPE, "dimensional_fixture": True,
                "biological_measurements": False, "physiologically_calibrated": False,
                "human_gestation_prediction": False, "clinical_setpoints": False,
                "qualification_status": QUALIFICATION_STATUS,
                "fixed_umbilical_circuit_volume_mL":
                    parameters["hemodynamics"]["fixed_umbilical_circuit_volume_mL"]}
    report = {
        "schema_version": 1, "fixture_notice": NOTICE, "result_kind": RESULT_KIND,
        "species": SPECIES, "scope": SCOPE, "units": dict(UNIT_CONTRACT),
        "biological_measurements": False, "physiologically_calibrated": False,
        "human_gestation_prediction": False, "clinical_setpoints": False,
        "qualification_status": QUALIFICATION_STATUS,
        "n_samples": len(rows),
        "integration": {"method": "fixed-step RK4", "substeps_per_output": integrated["substeps"],
                        "accepted_substeps": integrated["work"],
                        "maximum_substeps": MAX_TOTAL_SUBSTEPS,
                        "terminal_interval": "shortened to the exact duration when off-grid",
                        "cumulative_terms": "advanced on the same RK4 schedule as the state"},
        "maximum_absolute_conservation_residuals_mL": integrated["max_residuals"],
        "final_state": {name: final[name] for name in (
            "arterial_volume_mL", "venous_volume_mL", "arterial_o2_inventory_mL",
            "venous_o2_inventory_mL", "arterial_co2_inventory_mL", "venous_co2_inventory_mL")},
        "fixed_umbilical_circuit_volume_mL":
            parameters["hemodynamics"]["fixed_umbilical_circuit_volume_mL"],
        "model_equations": {
            "pressure": "P=(V-V_unstressed)/C(V); C=C0*(1+g*(V/Vref-1)); C must remain positive",
            "blood": "dVa=Qc-Qs-Qu; dVv=Qs+Qu-Qc",
            "gas_advection": "each advective inventory term is 0.01*Q*content (mL gas/s)",
            "global_o2": "d(O2a+O2v)/dt=oxygenator_O2-fetal_O2-placental_O2",
            "global_co2": "d(CO2a+CO2v)/dt=fetal_CO2+placental_CO2-oxygenator_CO2_removal",
            "device": "bounded coefficient times nonnegative relevant PO2/PCO2 gradient; zero gradient gives zero transfer",
            "pH_surrogate": "pH_reference-log10(PCO2_venous/PCO2_reference); output only",
        },
        "limits": [
            "All parameters and initial values are invented for numerical conditioning, not physiological targets.",
            "This is not calibrated ovine physiology, a clinical controller, a human-gestation prediction or a source of clinical setpoints.",
            "CO2 uses a linear content law; bicarbonate, buffering, ventilation and full acid-base physiology are absent.",
            "The pH surrogate is an output-only diagnostic and has no dynamic feedback.",
            "No growth, organ maturation, neonatal transition, shunts, multi-unit operation, hardware endpoint or empirical fitting is modeled.",
            "The fixed circuit volume is metadata and is not a hidden blood-storage compartment.",
        ],
    }
    plan = reproduction_plan(RESULT_KIND, {
        "input_config.json": raw, "trajectory.csv": b"", "cumulative_ledgers.csv": b"",
        "ovine_partial_support_report.json": b"", "REPORT.md": b"",
    }, metadata)
    lines = ["# Synthetic dimensional ovine partial-fetal-support core", "", NOTICE, "",
             f"- Species: {SPECIES}", f"- Scope: {SCOPE}",
             "- Units: seconds, mL blood, mmHg, mL blood/s, mL gas/dL and mL gas/s.", "",
             "## Conserved equations", "",
             "Blood: `dVa=Qc-Qs-Qu`, `dVv=Qs+Qu-Qc`.",
             "O2: `d(O2a+O2v)/dt=device_O2-fetal_O2-placental_O2`.",
             "CO2: `d(CO2a+CO2v)/dt=fetal_CO2+placental_CO2-device_CO2_removal`.",
             "Every advective gas-inventory term includes the dimensional `0.01*Q*content` factor.", "",
             "## Maximum absolute conservation residuals (mL)", ""]
    lines.extend(f"- {name}: {value:.6g}" for name, value in integrated["max_residuals"].items())
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in report["limits"])
    files = {"input_config.json": raw,
             "trajectory.csv": csv_bytes(list(rows[0]), rows),
             "cumulative_ledgers.csv": csv_bytes(list(ledger_rows[0]), ledger_rows),
             "ovine_partial_support_report.json": json_bytes(report),
             "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
             "reproduction_plan.json": json_bytes(plan)}
    return publish_bundle(Path(output), kind=RESULT_KIND, input_raw=raw,
                          files=files, metadata=metadata)
