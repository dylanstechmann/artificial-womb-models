"""Additive dimensional ovine multi-world observability counterexample (T38 / D27).

This offline research software fixture imports T37 (ovine_support_extensions.py)
and T36 (ovine_partial_support.py) read-only without modifying any pinned T36 or
T37 file. It runs four matched synthetic Ovis aries partial-support worlds under
exact IEEE 754 binary64 witnesses:

1. ``nominal_support``: baseline systemic branches ``(R_cer, R_vis)``, zero shunt
   (``f_shunt = 0``), and nominal synthetic oxygenator transfer parameters.
2. ``isoresistance_redistribution``: exact branch-resistance swap
   ``(R_cer, R_vis) -> (R_vis, R_cer)`` preserving total systemic resistance
   ``R_s`` and producing exact binary64 ``0.0`` difference on every bulk volume,
   pressure, systemic/umbilical/cardiac flow, blood-gas, pH-surrogate, remixed
   umbilical content, and device-transfer channel while inverting regional
   cerebral vs visceral perfusion and DO2.
3. ``umbilical_bypass_shunt``: baseline branches with dyadic umbilical gas-exchange
   bypass shunt ``f_shunt = 0.5`` and nominal oxygenator.
4. ``oxygenator_membrane_fouling``: baseline branches with ``f_shunt = 0`` and
   oxygenator transfer coefficients and caps scaled by dyadic ``0.5``, producing
   exact binary64 ``0.0`` difference against ``umbilical_bypass_shunt`` on every
   bulk volume, pressure, systemic/cerebral/visceral/total-umbilical/cardiac flow,
   regional DO2, blood-gas, pH-surrogate, remixed umbilical content, and device
   transfer channel while diverging cleanly on pre-remixing exchange channels
   (``effective_umbilical_o2_mL_per_dL`` and ``effective_exchange_umbilical_mL_per_s``).

Every parameter and output is invented for numerical conditioning and structural
observability analysis only. Nothing here is biologically measured, calibrated,
clinical, priced, procurement-authorized, or predictive of human gestation.
"""
from __future__ import annotations

import copy
from pathlib import Path

from .artifacts import (
    InputError,
    csv_bytes,
    json_bytes,
    publish_bundle,
    read_json,
    reproduction_plan,
)
from .ovine_partial_support import (
    QUALIFICATION_STATUS,
    SCOPE,
    SPECIES,
    _fields,
    _number,
)
from .ovine_support_extensions import (
    NOTICE as EXT_NOTICE,
    UNIT_CONTRACT,
    _integrate as ext_integrate,
    _validate as ext_validate,
    effective_systemic_resistance,
)
from .visualizations import DIMENSIONAL_AXIS_UNITS

RESULT_KIND = "dimensional_ovine_observability"
QUALIFICATION_FAILED_STATUS = "dimensional_software_checks_failed"
NOTICE = (
    "Explicitly synthetic dimensional Ovis aries multi-world observability counterexample "
    "software fixture (T38 / D27: nominal_support, isoresistance_redistribution, "
    "umbilical_bypass_shunt, oxygenator_membrane_fouling); every number is invented for "
    "numerical conditioning and channel-separation analysis, not a physiological target; "
    "no biological measurements, calibration, human prediction, clinical setpoints, "
    "pricing or procurement authorization."
)

WORLD_NAMES = (
    "nominal_support",
    "isoresistance_redistribution",
    "umbilical_bypass_shunt",
    "oxygenator_membrane_fouling",
)

BULK_BOUNDARY_CHANNELS = (
    "arterial_volume_mL",
    "venous_volume_mL",
    "arterial_o2_inventory_mL",
    "venous_o2_inventory_mL",
    "arterial_co2_inventory_mL",
    "venous_co2_inventory_mL",
    "arterial_pressure_mmHg",
    "venous_pressure_mmHg",
    "arterial_compliance_mL_per_mmHg",
    "venous_compliance_mL_per_mmHg",
    "effective_systemic_resistance_mmHg_s_per_mL",
    "umbilical_resistance_mmHg_s_per_mL",
    "systemic_mL_per_s",
    "umbilical_mL_per_s",
    "cardiac_mL_per_s",
    "arterial_po2_mmHg",
    "arterial_pco2_mmHg",
    "arterial_o2_content_mL_per_dL",
    "arterial_co2_content_mL_per_dL",
    "venous_po2_mmHg",
    "venous_pco2_mmHg",
    "venous_o2_content_mL_per_dL",
    "venous_co2_content_mL_per_dL",
    "systemic_o2_mL_per_dL",
    "umbilical_o2_mL_per_dL",
    "systemic_co2_mL_per_dL",
    "umbilical_co2_mL_per_dL",
    "oxygenator_o2_mL_per_s",
    "oxygenator_co2_removal_mL_per_s",
    "pH_surrogate",
)

REGIONAL_DO2_CHANNELS = (
    "cerebral_mL_per_s",
    "visceral_mL_per_s",
    "cerebral_do2_mL_per_s",
    "visceral_do2_mL_per_s",
)

PRE_REMIXING_EXCHANGE_CHANNELS = (
    "effective_exchange_umbilical_mL_per_s",
    "effective_umbilical_o2_mL_per_dL",
    "effective_umbilical_co2_mL_per_dL",
)

PAIRWISE_COLUMNS = (
    "world_a",
    "world_b",
    "max_abs_diff_bulk_boundary",
    "max_abs_diff_regional_do2",
    "max_abs_diff_pre_remixing_exchange",
    "max_abs_diff_cerebral_do2_mL_per_s",
    "max_abs_diff_effective_umbilical_o2_mL_per_dL",
    "max_abs_diff_effective_exchange_umbilical_mL_per_s",
    "exact_binary64_bulk_identity",
    "separated_bulk_only",
    "separated_bulk_plus_regional_do2",
    "separated_bulk_plus_pre_remixing",
    "separated_combined_regional_and_pre_remixing",
)

UNPRICED_CHANNEL_COLUMNS = (
    "channel",
    "unit",
    "channel_group",
    "requirement",
    "resolves_confounded_pair",
    "calibration_required",
    "price",
    "procurement_authorized",
    "clinical_setpoints",
    "rationale",
)


def _validate(config: dict) -> tuple[dict, dict]:
    if not isinstance(config, dict):
        raise InputError("config must be a JSON object")
    required = (
        "schema_version",
        "fixture_notice",
        "species",
        "scope",
        "biological_measurements",
        "physiologically_calibrated",
        "human_gestation_prediction",
        "clinical_setpoints",
        "procurement_authorized",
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
        "observability_experiment",
    )
    _fields(config, required, "config")
    if config["schema_version"] != 1 or isinstance(config["schema_version"], bool):
        raise InputError("schema_version must be integer 1")
    if config["fixture_notice"] != NOTICE:
        raise InputError("fixture_notice must retain the synthetic T38 observability declaration")
    if config["species"] != SPECIES or config["scope"] != SCOPE:
        raise InputError("species/scope must be Ovis aries synthetic late-gestation partial support")
    for flag in (
        "biological_measurements",
        "physiologically_calibrated",
        "human_gestation_prediction",
        "clinical_setpoints",
        "procurement_authorized",
    ):
        if config[flag] is not False:
            raise InputError(f"{flag} must be false")

    raw_exp = config["observability_experiment"]
    _fields(
        raw_exp,
        ("separation_threshold", "shunt_bypass_fraction", "membrane_fouling_scale", "worlds"),
        "observability_experiment",
    )
    sep_tol = _number(raw_exp["separation_threshold"], "separation_threshold", 1e-12, 1.0)
    shunt_f = _number(raw_exp["shunt_bypass_fraction"], "shunt_bypass_fraction", 1e-6, 0.95)
    foul_scale = _number(raw_exp["membrane_fouling_scale"], "membrane_fouling_scale", 1e-6, 1.0 - 1e-6)
    if abs((1.0 - shunt_f) - foul_scale) > 1e-15:
        raise InputError(
            "membrane_fouling_scale must equal 1 - shunt_bypass_fraction for exact shunt/fouling equivalence"
        )
    if raw_exp["worlds"] != list(WORLD_NAMES):
        raise InputError(f"observability_experiment worlds must be exactly {list(WORLD_NAMES)}")

    base_ext_config = {
        key: copy.deepcopy(value)
        for key, value in config.items()
        if key not in {"procurement_authorized", "observability_experiment"}
    }
    base_ext_config["fixture_notice"] = EXT_NOTICE
    base_params = ext_validate(base_ext_config)

    if base_params["fetal_shunt"]["shunt_fraction"] != 0.0:
        raise InputError("nominal_support base fetal_shunt.shunt_fraction must be 0.0")
    r_cer = base_params["systemic_branches"]["cerebral_resistance_mmHg_s_per_mL"]
    r_vis = base_params["systemic_branches"]["visceral_resistance_mmHg_s_per_mL"]
    if r_cer == r_vis:
        raise InputError(
            "systemic_branches cerebral and visceral resistances must differ to construct isoresistance_redistribution"
        )
    if base_params["metabolism"]["placental_o2_consumption_mL_per_s"] != 0.0:
        raise InputError(
            "T38 exact pre-remixing counterexample requires metabolism.placental_o2_consumption_mL_per_s == 0.0"
        )
    if base_params["metabolism"]["placental_co2_production_mL_per_s"] != 0.0:
        raise InputError(
            "T38 exact pre-remixing counterexample requires metabolism.placental_co2_production_mL_per_s == 0.0"
        )

    experiment = {
        "separation_threshold": sep_tol,
        "shunt_bypass_fraction": shunt_f,
        "membrane_fouling_scale": foul_scale,
        "worlds": list(WORLD_NAMES),
    }
    return base_ext_config, experiment


def _build_world_configs(base_ext_config: dict, experiment: dict) -> dict[str, dict]:
    shunt_f = experiment["shunt_bypass_fraction"]
    foul_scale = experiment["membrane_fouling_scale"]

    nominal = copy.deepcopy(base_ext_config)

    redistribution = copy.deepcopy(base_ext_config)
    r_cer = redistribution["systemic_branches"]["cerebral_resistance_mmHg_s_per_mL"]
    r_vis = redistribution["systemic_branches"]["visceral_resistance_mmHg_s_per_mL"]
    redistribution["systemic_branches"]["cerebral_resistance_mmHg_s_per_mL"] = r_vis
    redistribution["systemic_branches"]["visceral_resistance_mmHg_s_per_mL"] = r_cer

    shunt = copy.deepcopy(base_ext_config)
    shunt["fetal_shunt"]["shunt_fraction"] = shunt_f

    fouling = copy.deepcopy(base_ext_config)
    fouling["fetal_shunt"]["shunt_fraction"] = 0.0
    for key in (
        "o2_transfer_coefficient_mL_per_s_per_mmHg",
        "co2_removal_coefficient_mL_per_s_per_mmHg",
        "max_o2_transfer_mL_per_s",
        "max_co2_removal_mL_per_s",
    ):
        fouling["device"][key] = fouling["device"][key] * foul_scale

    return {
        "nominal_support": nominal,
        "isoresistance_redistribution": redistribution,
        "umbilical_bypass_shunt": shunt,
        "oxygenator_membrane_fouling": fouling,
    }


def _max_abs_diff(rows_a: list[dict], rows_b: list[dict], channels: tuple[str, ...]) -> float:
    if len(rows_a) != len(rows_b):
        raise InputError("World trajectories must share identical sample counts")
    peak = 0.0
    for row_a, row_b in zip(rows_a, rows_b):
        for ch in channels:
            va, vb = row_a[ch], row_b[ch]
            if va is None or vb is None:
                if va is not vb:
                    raise InputError(f"Nullable channel mismatch on {ch}")
                continue
            delta = abs(va - vb)
            if delta > peak:
                peak = delta
    return peak


def _unpriced_channel_catalog() -> tuple[list[dict], list[dict]]:
    entries = [
        (
            "cerebral_do2_mL_per_s",
            "regional_do2",
            "required",
            "nominal_support vs isoresistance_redistribution",
            True,
            "Separates isoresistance cerebral/visceral flow redistribution when bulk pressures, total systemic flow, blood gases, and circuit transfers are binary64 identical.",
        ),
        (
            "visceral_do2_mL_per_s",
            "regional_do2",
            "required",
            "nominal_support vs isoresistance_redistribution",
            True,
            "Complementary systemic-branch O2 delivery confirming reciprocal redistribution (1:2 <-> 2:1) rather than global O2 drop.",
        ),
        (
            "effective_umbilical_o2_mL_per_dL",
            "pre_remixing_exchange",
            "required",
            "umbilical_bypass_shunt vs oxygenator_membrane_fouling",
            True,
            "Pre-remixing post-oxygenator O2 content distinguishes bypass shunting of a healthy membrane from global membrane fouling when remixed umbilical and systemic gases are binary64 identical.",
        ),
        (
            "effective_exchange_umbilical_mL_per_s",
            "pre_remixing_exchange",
            "required",
            "umbilical_bypass_shunt vs oxygenator_membrane_fouling",
            True,
            "Direct pre-remixing exchange-path flow separates f_shunt=0.5 bypass from full-flow membrane fouling at identical total umbilical flow.",
        ),
        (
            "arterial_po2_mmHg",
            "bulk_boundary",
            "proven_insufficient_alone",
            "none (confounds both isoresistance_redistribution and shunt-vs-fouling)",
            False,
            "Binary64 identical (0.0 diff) across both confounded failure pairs; separates only 4/6 world pairs.",
        ),
        (
            "umbilical_o2_mL_per_dL",
            "bulk_boundary",
            "proven_insufficient_alone",
            "none (confounds both isoresistance_redistribution and shunt-vs-fouling)",
            False,
            "Post-remixing circuit return O2 content is binary64 identical (0.0 diff) between bypass shunting and matched membrane fouling.",
        ),
        (
            "umbilical_mL_per_s",
            "bulk_boundary",
            "proven_insufficient_alone",
            "none (identical across all four matched-resistance worlds)",
            False,
            "Total umbilical flow is binary64 identical across all four worlds because total systemic and umbilical resistances are preserved.",
        ),
        (
            "oxygenator_o2_mL_per_s",
            "bulk_boundary",
            "proven_insufficient_alone",
            "none (confounds both isoresistance_redistribution and shunt-vs-fouling)",
            False,
            "Net device O2 transfer rate is binary64 identical between f_shunt=0.5 bypass and 0.5x membrane fouling.",
        ),
        (
            "pH_surrogate",
            "bulk_boundary",
            "proven_insufficient_alone",
            "none (confounds both isoresistance_redistribution and shunt-vs-fouling)",
            False,
            "Output-only venous PCO2 surrogate is binary64 identical across both confounded failure pairs.",
        ),
    ]
    json_rows, csv_rows = [], []
    for channel, group, req, resolves, cal, rationale in entries:
        unit = DIMENSIONAL_AXIS_UNITS[channel]
        rec = {
            "channel": channel,
            "unit": unit,
            "channel_group": group,
            "requirement": req,
            "resolves_confounded_pair": resolves,
            "calibration_required": cal,
            "price": None,
            "procurement_authorized": False,
            "clinical_setpoints": False,
            "rationale": rationale,
        }
        json_rows.append(rec)
        csv_rows.append({**rec, "price": "null"})
    return json_rows, csv_rows


def ovine_observability(config_path: Path, output: Path) -> dict:
    """Publish a deterministic T38 dimensional multi-world observability bundle, receipt last."""
    config, raw = read_json(Path(config_path))
    base_ext_config, experiment = _validate(config)
    world_configs = _build_world_configs(base_ext_config, experiment)

    world_params = {name: ext_validate(cfg) for name, cfg in world_configs.items()}
    world_runs = {name: ext_integrate(params) for name, params in world_params.items()}

    # Verify every trajectory column is mapped in DIMENSIONAL_AXIS_UNITS (T37 exact contract).
    expected_columns = list(world_runs[WORLD_NAMES[0]]["rows"][0])
    unmapped = [col for col in expected_columns if col not in DIMENSIONAL_AXIS_UNITS]
    if unmapped:
        raise InputError(f"Unmapped dimensional trajectory column(s): {', '.join(unmapped)}")

    sep_tol = experiment["separation_threshold"]
    pairwise_rows: list[dict] = []
    for i, world_a in enumerate(WORLD_NAMES):
        for world_b in WORLD_NAMES[i + 1:]:
            rows_a = world_runs[world_a]["rows"]
            rows_b = world_runs[world_b]["rows"]
            d_bulk = _max_abs_diff(rows_a, rows_b, BULK_BOUNDARY_CHANNELS)
            d_reg = _max_abs_diff(rows_a, rows_b, REGIONAL_DO2_CHANNELS)
            d_pre = _max_abs_diff(rows_a, rows_b, PRE_REMIXING_EXCHANGE_CHANNELS)
            d_cer_do2 = _max_abs_diff(rows_a, rows_b, ("cerebral_do2_mL_per_s",))
            d_eff_o2 = _max_abs_diff(rows_a, rows_b, ("effective_umbilical_o2_mL_per_dL",))
            d_eff_q = _max_abs_diff(rows_a, rows_b, ("effective_exchange_umbilical_mL_per_s",))
            sep_bulk = d_bulk > sep_tol
            sep_bulk_reg = sep_bulk or d_reg > sep_tol
            sep_bulk_pre = sep_bulk or d_pre > sep_tol
            sep_combined = d_reg > sep_tol or d_pre > sep_tol
            pairwise_rows.append({
                "world_a": world_a,
                "world_b": world_b,
                "max_abs_diff_bulk_boundary": d_bulk,
                "max_abs_diff_regional_do2": d_reg,
                "max_abs_diff_pre_remixing_exchange": d_pre,
                "max_abs_diff_cerebral_do2_mL_per_s": d_cer_do2,
                "max_abs_diff_effective_umbilical_o2_mL_per_dL": d_eff_o2,
                "max_abs_diff_effective_exchange_umbilical_mL_per_s": d_eff_q,
                "exact_binary64_bulk_identity": d_bulk == 0.0,
                "separated_bulk_only": sep_bulk,
                "separated_bulk_plus_regional_do2": sep_bulk_reg,
                "separated_bulk_plus_pre_remixing": sep_bulk_pre,
                "separated_combined_regional_and_pre_remixing": sep_combined,
            })

    total_pairs = len(pairwise_rows)
    separation_counts = {
        "total_world_pairs": total_pairs,
        "bulk_and_circuit_boundary_only": sum(r["separated_bulk_only"] for r in pairwise_rows),
        "bulk_plus_regional_do2": sum(r["separated_bulk_plus_regional_do2"] for r in pairwise_rows),
        "bulk_plus_pre_remixing_exchange": sum(r["separated_bulk_plus_pre_remixing"] for r in pairwise_rows),
        "combined_regional_do2_and_pre_remixing_exchange": sum(
            r["separated_combined_regional_and_pre_remixing"] for r in pairwise_rows
        ),
    }

    pair_lookup = {(r["world_a"], r["world_b"]): r for r in pairwise_rows}
    w12 = pair_lookup[("nominal_support", "isoresistance_redistribution")]
    w34 = pair_lookup[("umbilical_bypass_shunt", "oxygenator_membrane_fouling")]
    exact_witnesses = {
        "isoresistance_redistribution_bulk_max_diff": w12["max_abs_diff_bulk_boundary"],
        "isoresistance_redistribution_pre_remixing_max_diff": w12["max_abs_diff_pre_remixing_exchange"],
        "isoresistance_redistribution_cerebral_do2_max_diff": w12["max_abs_diff_cerebral_do2_mL_per_s"],
        "shunt_vs_fouling_bulk_max_diff": w34["max_abs_diff_bulk_boundary"],
        "shunt_vs_fouling_regional_do2_max_diff": w34["max_abs_diff_regional_do2"],
        "shunt_vs_fouling_effective_umbilical_o2_max_diff": w34["max_abs_diff_effective_umbilical_o2_mL_per_dL"],
        "shunt_vs_fouling_effective_exchange_flow_max_diff": w34["max_abs_diff_effective_exchange_umbilical_mL_per_s"],
        "binary64_exact_confounding_verified": (
            w12["max_abs_diff_bulk_boundary"] == 0.0
            and w12["max_abs_diff_pre_remixing_exchange"] == 0.0
            and w34["max_abs_diff_bulk_boundary"] == 0.0
            and w34["max_abs_diff_regional_do2"] == 0.0
        ),
    }

    counterexample_verified = (
        exact_witnesses["binary64_exact_confounding_verified"]
        and separation_counts["bulk_and_circuit_boundary_only"] == 4
        and separation_counts["bulk_plus_regional_do2"] == 5
        and separation_counts["bulk_plus_pre_remixing_exchange"] == 5
        and separation_counts["combined_regional_do2_and_pre_remixing_exchange"] == 6
    )

    channels_json, channels_csv = _unpriced_channel_catalog()
    fixed_circuit_vol = world_params["nominal_support"]["hemodynamics"]["fixed_umbilical_circuit_volume_mL"]
    qualification_status = (
        QUALIFICATION_STATUS if counterexample_verified else QUALIFICATION_FAILED_STATUS
    )
    metadata = {
        "species": SPECIES,
        "scope": SCOPE,
        "dimensional_fixture": True,
        "n_variants": len(WORLD_NAMES),
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "qualification_status": qualification_status,
        "fixed_umbilical_circuit_volume_mL": fixed_circuit_vol,
    }

    report = {
        "schema_version": 1,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "species": SPECIES,
        "scope": SCOPE,
        "units": dict(UNIT_CONTRACT),
        "dimensional_fixture": True,
        "n_variants": len(WORLD_NAMES),
        "n_trajectory_columns": len(expected_columns),
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "qualification_status": qualification_status,
        "counterexample_verified": counterexample_verified,
        "fixed_umbilical_circuit_volume_mL": fixed_circuit_vol,
        "observability_experiment": dict(experiment),
        "worlds": {
            name: {
                "cerebral_resistance_mmHg_s_per_mL": world_params[name]["systemic_branches"]["cerebral_resistance_mmHg_s_per_mL"],
                "visceral_resistance_mmHg_s_per_mL": world_params[name]["systemic_branches"]["visceral_resistance_mmHg_s_per_mL"],
                "effective_systemic_resistance_mmHg_s_per_mL": effective_systemic_resistance(world_params[name]["systemic_branches"]),
                "shunt_fraction": world_params[name]["fetal_shunt"]["shunt_fraction"],
                "device_o2_transfer_coefficient_mL_per_s_per_mmHg": world_params[name]["device"]["o2_transfer_coefficient_mL_per_s_per_mmHg"],
                "device_co2_removal_coefficient_mL_per_s_per_mmHg": world_params[name]["device"]["co2_removal_coefficient_mL_per_s_per_mmHg"],
                "device_max_o2_transfer_mL_per_s": world_params[name]["device"]["max_o2_transfer_mL_per_s"],
                "device_max_co2_removal_mL_per_s": world_params[name]["device"]["max_co2_removal_mL_per_s"],
                "n_samples": len(world_runs[name]["rows"]),
                "event_knots_s": world_runs[name]["event_knots_s"],
                "maximum_absolute_conservation_residuals_mL": world_runs[name]["max_residuals"],
            }
            for name in WORLD_NAMES
        },
        "channel_sets": {
            "bulk_and_circuit_boundary": list(BULK_BOUNDARY_CHANNELS),
            "regional_do2": list(REGIONAL_DO2_CHANNELS),
            "pre_remixing_exchange": list(PRE_REMIXING_EXCHANGE_CHANNELS),
        },
        "pairwise_separation_counts": separation_counts,
        "exact_binary64_witnesses": exact_witnesses,
        "pairwise_observability": pairwise_rows,
        "unpriced_dimensional_channels": {
            "total_price": None,
            "price_totals_computed": False,
            "procurement_authorized": False,
            "clinical_setpoints": False,
            "calibration_required": True,
            "mutates_t24_t25_or_t36_t37": False,
            "channels": channels_json,
        },
        "limits": [
            "All dimensional parameters, initial gas contents, resistances, and transfer rates are invented for numerical conditioning and structural observability analysis only.",
            "This fixture does not calibrate ovine physiology, recommend clinical monitoring hardware, authorize procurement, estimate prices, or predict human gestation.",
            "Exact IEEE 754 binary64 confounding holds for these matched synthetic parameterizations (swapped branch resistances and dyadic 0.5 shunt/fouling scaling with zero placental metabolism); real biological shunting and fouling involve additional nonlinearities not modeled here.",
            "Passing strict verification, exact replay, and offline 3D visualization establishes deterministic software execution only, never scientific validity.",
        ],
    }

    lines = [
        "# Synthetic dimensional ovine multi-world observability counterexample (T38 / D27)",
        "",
        NOTICE,
        "",
        f"- Species: `{SPECIES}` | Scope: `{SCOPE}`",
        f"- Worlds simulated: `{len(WORLD_NAMES)}` ({', '.join(f'`{w}`' for w in WORLD_NAMES)})",
        f"- Trajectory columns per world: `{len(expected_columns)}` (all mapped in `DIMENSIONAL_AXIS_UNITS`)",
        f"- Separation threshold: `{sep_tol:g}` | Counterexample verified: `{counterexample_verified}`",
        f"- Exact IEEE 754 binary64 confounding verified: `{exact_witnesses['binary64_exact_confounding_verified']}`",
        "",
        "## Pairwise separation summary (6 world pairs)",
        "",
        f"- Bulk & circuit-boundary channels only: **{separation_counts['bulk_and_circuit_boundary_only']} / {total_pairs}**",
        f"- Bulk + regional DO2 channels: **{separation_counts['bulk_plus_regional_do2']} / {total_pairs}**",
        f"- Bulk + pre-remixing exchange channels: **{separation_counts['bulk_plus_pre_remixing_exchange']} / {total_pairs}**",
        f"- Combined regional DO2 + pre-remixing exchange: **{separation_counts['combined_regional_do2_and_pre_remixing_exchange']} / {total_pairs}**",
        "",
        "| World A | World B | Bulk max diff | Regional DO2 max diff | Pre-remixing max diff | Bulk exact 0.0 | Bulk only | +Regional | +Pre-remix | Combined |",
        "| --- | --- | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for row in pairwise_rows:
        lines.append(
            f"| `{row['world_a']}` | `{row['world_b']}` | `{row['max_abs_diff_bulk_boundary']:.6e}` "
            f"| `{row['max_abs_diff_regional_do2']:.6e}` | `{row['max_abs_diff_pre_remixing_exchange']:.6e}` "
            f"| `{row['exact_binary64_bulk_identity']}` | `{row['separated_bulk_only']}` "
            f"| `{row['separated_bulk_plus_regional_do2']}` | `{row['separated_bulk_plus_pre_remixing']}` "
            f"| `{row['separated_combined_regional_and_pre_remixing']}` |"
        )
    lines.extend(["", "## Unpriced dimensional channel ledger (`price: null`, `procurement_authorized: false`)", ""])
    lines.append("| Channel | Unit | Requirement | Resolves |")
    lines.append("| --- | --- | --- | --- |")
    for ch in channels_json:
        lines.append(f"| `{ch['channel']}` | `{ch['unit']}` | `{ch['requirement']}` | {ch['resolves_confounded_pair']} |")
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in report["limits"])

    files = {
        "input_config.json": raw,
        **{
            f"trajectory_{name}.csv": csv_bytes(expected_columns, world_runs[name]["rows"])
            for name in WORLD_NAMES
        },
        "pairwise_observability.csv": csv_bytes(list(PAIRWISE_COLUMNS), pairwise_rows),
        "unpriced_dimensional_channels.csv": csv_bytes(list(UNPRICED_CHANNEL_COLUMNS), channels_csv),
        "ovine_observability_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan(RESULT_KIND, files, metadata)
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(Path(output), kind=RESULT_KIND, input_raw=raw, files=files, metadata=metadata)
