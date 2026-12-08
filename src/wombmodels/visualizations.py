"""Standalone 3D views of published dimensionless and explicitly reviewed dimensional twin trajectories.

The viewer is a local HTML/SVG software artifact. It has no external resources,
network calls, machine controls or scientific interpretation. Legacy 17 twin
kinds stay strictly dimensionless and byte-identical; explicitly reviewed
synthetic dimensional ovine bundles publish ``dimensional_twin_3d_visualization``
with unit-labeled axes and non-clinical notices.
"""
from __future__ import annotations

import csv
import io
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

from .artifacts import InputError, json_bytes, publish_bundle, read_json, sha256
from .bundle_verification import verify_bundle
from .exchange import NOTICE

MAX_TRAJECTORY_BYTES = 12_000_000
MAX_TRAJECTORY_ROWS = 50_002
MAX_VARIANTS = 6
MAX_WORLDS = 4
MAX_MODES = 4
MAX_SERIES = 12
MAX_CONTENTION_SERIES = 24
SINGLE_WORLD_KINDS = {
    "dimensionless_whole_path_twin",
    "dimensionless_mechanical_twin",
    "dimensionless_reciprocal_twin",
}
MULTI_WORLD_KINDS = {
    "dimensionless_cue_divergence",
    "dimensionless_mechanical_cue",
    "dimensionless_shunt_redistribution",
}
MULTI_MODE_KINDS = {
    "dimensionless_sensor_failover",
    "dimensionless_common_cause_fault",
}
CONTENTION_KINDS = {
    "dimensionless_multi_unit_contention",
}
MULTI_MODE_TWO_UNIT_KINDS = {
    "dimensionless_transition_demand",
}
FIXED_TWO_WORLD_LOCAL_KINDS = {
    "dimensionless_station_observability",
}
EARLY_D12_KINDS = {
    "dimensionless_growth_scaling_theory",
    "dimensionless_spatial_delivery_theory",
    "dimensionless_growth_mechanics_theory",
}
FOUNDATIONAL_TRAJECTORY_KINDS = {
    "synthetic_exchange_software_fixture",
    "dimensionless_transport_theory",
    "dimensionless_mechanics_theory",
}
SOURCE_KINDS = (
    SINGLE_WORLD_KINDS
    | MULTI_WORLD_KINDS
    | MULTI_MODE_KINDS
    | CONTENTION_KINDS
    | MULTI_MODE_TWO_UNIT_KINDS
    | FIXED_TWO_WORLD_LOCAL_KINDS
    | EARLY_D12_KINDS
    | FOUNDATIONAL_TRAJECTORY_KINDS
)
COMMON_AXES = (
    "dimensionless_time", "size", "capacity_margin", "request_fraction",
    "served_fraction", "delivered_flux", "bulk_stock", "deep_receipt_rate",
    "cumulative_unserved", "progression", "reserve", "supplement",
    "controller_reading",
)
MECHANICAL_AXES = ("wall_load", "wall_stiffness", "wall_strain",
                   "wall_safety_margin", "wall_damage")
FAULT_AXES = (
    "commanded_supplement", "delivered_supplement", "nominal_bulk_stock",
    "fallback_active", "actuator_isolated",
)
CONTENTION_AXES = ("local_stock", "shared_reservoir")
CUE_AXES = (
    "competence_gate", "cue_level", "effective_cue",
    "cumulative_cue_dose", "lineage_maturation",
)
MECHANICAL_CUE_AXES = (
    "patterning_gate", "principal_strain_x", "principal_strain_y",
    "mean_biaxial_strain", "signed_strain_anisotropy", "abs_strain_anisotropy",
    "mechanotransduction_gain", "signed_bm_gradient", "abs_bm_gradient",
    "signed_axis_polarity", "abs_axis_polarity",
)
SHUNT_AXES = (
    "shunt_gate", "primary_perfusion_factor", "visceral_perfusion_factor",
    "edema_diversion_factor", "primary_receipt_rate", "visceral_receipt_rate",
    "edema_flux_rate", "total_organ_receipt", "primary_maturation",
    "visceral_maturation", "organ_asymmetry", "parenchymal_mass",
    "edema_mass", "apparent_mass", "edema_fraction",
)
GROWTH_SCALING_AXES = ("capacity", "demand", "tissue_stock")
SPATIAL_DELIVERY_AXES = (
    "compartment_1", "compartment_2", "compartment_3",
    "compartment_4", "compartment_5", "compartment_6",
)
GROWTH_MECHANICS_AXES = (
    "load", "stiffness", "equilibrium_strain",
    "strain", "safety_margin", "cumulative_damage",
)
EXCHANGE_AXES = (
    "substrate", "waste", "backup_reserve",
    "cumulative_input", "cumulative_conversion", "cumulative_clearance",
    "cumulative_reserve_use", "substrate_balance_residual",
    "waste_balance_residual", "total_balance_residual",
    "reserve_balance_residual", "sensor_sampled", "synthetic_sensor_fault",
)
TRANSPORT_THEORY_AXES = (
    "interface_state", "core_state", "interface_core_gradient",
    "boundary_exchange_flux", "intercompartment_flux", "loss_flux",
    "cumulative_net_boundary_exchange", "cumulative_loss", "accounting_residual",
)
MECHANICS_THEORY_AXES = (
    "applied_stress", "elastic_equilibrium_strain",
)
ALL_KNOWN_AXES = (
    COMMON_AXES + MECHANICAL_AXES + FAULT_AXES + CONTENTION_AXES + CUE_AXES
    + MECHANICAL_CUE_AXES + SHUNT_AXES
    + GROWTH_SCALING_AXES + SPATIAL_DELIVERY_AXES + GROWTH_MECHANICS_AXES
    + EXCHANGE_AXES + TRANSPORT_THEORY_AXES + MECHANICS_THEORY_AXES
)
BOOLEAN_COLUMNS_BY_KIND = {
    "dimensionless_sensor_failover": frozenset({"fallback_active"}),
    "dimensionless_common_cause_fault": frozenset({"fallback_active", "actuator_isolated"}),
}
UNIT_LABEL_BY_KIND = {
    "dimensionless_multi_unit_contention": frozenset({"A", "B"}),
    "dimensionless_transition_demand": frozenset({"A", "B"}),
    "dimensionless_station_observability": frozenset({"B"}),
}
COLORS = (
    "#1769aa", "#c43c39", "#16836f", "#8659a8", "#a66a00", "#bc477b",
    "#2b7a78", "#d95f02", "#4e79a7", "#59a14f", "#b07aa1", "#9c755f",
)
EXTENDED_COLORS = COLORS + (
    "#2f5d50", "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
    "#393b79", "#637939", "#8c6d31", "#843c39", "#7b4173", "#3182bd",
)
DEFAULT_AXES = ("dimensionless_time", "bulk_stock", "progression")
KIND_DEFAULT_AXES = {
    "dimensionless_sensor_failover": (
        "dimensionless_time", "controller_reading", "progression",
    ),
    "dimensionless_common_cause_fault": (
        "dimensionless_time", "controller_reading", "progression",
    ),
    "dimensionless_multi_unit_contention": (
        "dimensionless_time", "shared_reservoir", "progression",
    ),
    "dimensionless_transition_demand": (
        "dimensionless_time", "supplement", "progression",
    ),
    "dimensionless_station_observability": (
        "dimensionless_time", "wall_strain", "progression",
    ),
    "dimensionless_cue_divergence": ("dimensionless_time", "cue_level", "lineage_maturation"),
    "dimensionless_mechanical_cue": (
        "dimensionless_time", "signed_strain_anisotropy", "signed_axis_polarity",
    ),
    "dimensionless_shunt_redistribution": (
        "primary_maturation", "visceral_maturation", "edema_fraction",
    ),
    "dimensionless_growth_scaling_theory": (
        "dimensionless_time", "delivered_flux", "tissue_stock",
    ),
    "dimensionless_spatial_delivery_theory": (
        "dimensionless_time", "compartment_1", "compartment_3",
    ),
    "dimensionless_growth_mechanics_theory": (
        "dimensionless_time", "strain", "cumulative_damage",
    ),
    "synthetic_exchange_software_fixture": (
        "dimensionless_time", "substrate", "waste",
    ),
    "dimensionless_transport_theory": (
        "dimensionless_time", "interface_state", "core_state",
    ),
    "dimensionless_mechanics_theory": (
        "dimensionless_time", "applied_stress", "strain",
    ),
}


EXCHANGE_POWER_SOURCES = frozenset({"wall", "backup", "none"})
EXCHANGE_STRICT_BOOLEAN_COLUMNS = frozenset({"sensor_sampled", "synthetic_sensor_fault"})
EXCHANGE_NULLABLE_FLOAT_COLUMNS = frozenset({"sensor_reading", "oracle_sensor_residual"})
EXCHANGE_NUMERIC_AXES = tuple(
    name for name in EXCHANGE_AXES if name not in EXCHANGE_STRICT_BOOLEAN_COLUMNS
)
EXPECTED_EXCHANGE_COLUMNS = frozenset({
    "dimensionless_time",
    *EXCHANGE_AXES,
    "power_source",
    "sensor_reading",
    "oracle_sensor_residual",
    "software_alarm",
})

DIMENSIONAL_SOURCE_KINDS = frozenset({
    "dimensional_ovine_partial_fetal_support",
    "dimensional_ovine_support_extensions",
    "dimensional_ovine_observability",
    "dimensional_ovine_handoff_compatibility",
})
DIMENSIONAL_TEXT_COLUMNS = frozenset({"phase"})
DIMENSIONAL_HANDOFF_PHASES = frozenset({"handoff", "post_settle"})
DIMENSIONAL_RESULT_KIND = "dimensional_twin_3d_visualization"
DIMENSIONAL_NOTICE = (
    "Synthetic dimensional Ovis aries partial-fetal-support 3D trajectory view; "
    "declared units are invented for numerical conditioning only and do not imply "
    "biological measurement, physiological calibration, clinical relevance, human "
    "prediction, setpoints or machine control."
)
DIMENSIONAL_NULLABLE_FLOAT_COLUMNS = frozenset({"pH_surrogate"})
DIMENSIONAL_AXIS_UNITS = {
    "time_s": "s",
    "arterial_volume_mL": "mL",
    "venous_volume_mL": "mL",
    "arterial_o2_inventory_mL": "mL gas",
    "venous_o2_inventory_mL": "mL gas",
    "arterial_co2_inventory_mL": "mL gas",
    "venous_co2_inventory_mL": "mL gas",
    "arterial_pressure_mmHg": "mmHg",
    "venous_pressure_mmHg": "mmHg",
    "arterial_compliance_mL_per_mmHg": "mL/mmHg",
    "venous_compliance_mL_per_mmHg": "mL/mmHg",
    "effective_systemic_resistance_mmHg_s_per_mL": "mmHg*s/mL",
    "umbilical_resistance_mmHg_s_per_mL": "mmHg*s/mL",
    "shunt_fraction": "fraction",
    "systemic_mL_per_s": "mL/s",
    "cerebral_mL_per_s": "mL/s",
    "visceral_mL_per_s": "mL/s",
    "umbilical_mL_per_s": "mL/s",
    "effective_exchange_umbilical_mL_per_s": "mL/s",
    "shunted_umbilical_mL_per_s": "mL/s",
    "cardiac_mL_per_s": "mL/s",
    "cerebral_do2_mL_per_s": "mL gas/s",
    "visceral_do2_mL_per_s": "mL gas/s",
    "arterial_po2_mmHg": "mmHg",
    "arterial_pco2_mmHg": "mmHg",
    "arterial_o2_content_mL_per_dL": "mL gas/dL",
    "arterial_co2_content_mL_per_dL": "mL gas/dL",
    "arterial_o2_hb_bound_mL_per_dL": "mL gas/dL",
    "arterial_o2_dissolved_mL_per_dL": "mL gas/dL",
    "arterial_o2_total_mL_per_dL": "mL gas/dL",
    "arterial_co2_dissolved_mL_per_dL": "mL gas/dL",
    "arterial_co2_bicarbonate_mL_per_dL": "mL gas/dL",
    "arterial_co2_total_mL_per_dL": "mL gas/dL",
    "venous_po2_mmHg": "mmHg",
    "venous_pco2_mmHg": "mmHg",
    "venous_o2_content_mL_per_dL": "mL gas/dL",
    "venous_co2_content_mL_per_dL": "mL gas/dL",
    "venous_o2_hb_bound_mL_per_dL": "mL gas/dL",
    "venous_o2_dissolved_mL_per_dL": "mL gas/dL",
    "venous_o2_total_mL_per_dL": "mL gas/dL",
    "venous_co2_dissolved_mL_per_dL": "mL gas/dL",
    "venous_co2_bicarbonate_mL_per_dL": "mL gas/dL",
    "venous_co2_total_mL_per_dL": "mL gas/dL",
    "systemic_o2_mL_per_dL": "mL gas/dL",
    "cerebral_o2_mL_per_dL": "mL gas/dL",
    "visceral_o2_mL_per_dL": "mL gas/dL",
    "effective_umbilical_o2_mL_per_dL": "mL gas/dL",
    "umbilical_o2_mL_per_dL": "mL gas/dL",
    "systemic_co2_mL_per_dL": "mL gas/dL",
    "cerebral_co2_mL_per_dL": "mL gas/dL",
    "visceral_co2_mL_per_dL": "mL gas/dL",
    "effective_umbilical_co2_mL_per_dL": "mL gas/dL",
    "umbilical_co2_mL_per_dL": "mL gas/dL",
    "oxygenator_o2_mL_per_s": "mL gas/s",
    "oxygenator_co2_removal_mL_per_s": "mL gas/s",
    "pH_surrogate": "diagnostic pH units",
}
DIMENSIONAL_OVINE_AXES = tuple(DIMENSIONAL_AXIS_UNITS)
DIMENSIONAL_KIND_DEFAULT_AXES = {
    "dimensional_ovine_partial_fetal_support": (
        "time_s", "arterial_po2_mmHg", "arterial_pco2_mmHg",
    ),
    "dimensional_ovine_support_extensions": (
        "time_s", "umbilical_mL_per_s", "arterial_pco2_mmHg",
    ),
    "dimensional_ovine_observability": (
        "time_s", "cerebral_do2_mL_per_s", "effective_umbilical_o2_mL_per_dL",
    ),
    "dimensional_ovine_handoff_compatibility": (
        "time_s", "arterial_pressure_mmHg", "cerebral_do2_mL_per_s",
    ),
}


def _read_verified_csv_bytes(path, expected):
    if path.is_symlink():
        raise InputError("Trajectory must not be a symlink")
    with path.open("rb") as stream:
        raw = stream.read(MAX_TRAJECTORY_BYTES + 1)
    if len(raw) > MAX_TRAJECTORY_BYTES:
        raise InputError("Trajectory CSV exceeds the 12 MB limit")
    if sha256(raw) != expected.get("sha256") or len(raw) != expected.get("size_bytes"):
        raise InputError(f"Trajectory does not match the source receipt: {path.name}")
    return raw


def _read_trajectory(path, expected, *, boolean_columns=frozenset(), unit_labels=None):
    raw = _read_verified_csv_bytes(path, expected)
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)) or "dimensionless_time" not in columns:
            raise InputError("Trajectory needs unique columns and dimensionless_time")
        numeric_columns = [
            name for name in columns if not (unit_labels is not None and name == "unit")
        ]
        rows = []
        previous = -1.0
        for row in reader:
            if len(rows) >= MAX_TRAJECTORY_ROWS or None in row:
                raise InputError("Trajectory has too many rows or malformed columns")
            values = {}
            for name, text in row.items():
                if text is None:
                    raise InputError("Trajectory has a missing field")
                if unit_labels is not None and name == "unit":
                    if text not in unit_labels:
                        raise InputError(f"Trajectory unit label is invalid: {text!r}")
                    continue
                if name in boolean_columns:
                    if text == "True":
                        value = 1.0
                    elif text == "False":
                        value = 0.0
                    else:
                        raise InputError(f"Trajectory boolean flag {name} must be True or False")
                else:
                    value = float(text)
                    if not math.isfinite(value):
                        raise InputError("Trajectory values must be finite")
                values[name] = value
            if values["dimensionless_time"] <= previous:
                raise InputError("Trajectory times must be strictly increasing")
            previous = values["dimensionless_time"]
            rows.append(values)
    except InputError:
        raise
    except (UnicodeError, csv.Error, TypeError, ValueError, OverflowError):
        raise InputError("Trajectory must be bounded UTF-8 numeric CSV") from None
    if len(rows) < 2:
        raise InputError("Trajectory needs at least two samples")
    return raw, rows, numeric_columns


def _load_early_d12_series(root, kind, outputs):
    if kind == "dimensionless_growth_scaling_theory":
        expected = outputs.get("trajectory.csv")
        if expected is None:
            raise InputError("Source growth-scaling bundle is missing trajectory.csv")
        raw, rows, columns = _read_trajectory(root / "trajectory.csv", expected)
        if ("tissue_stock_configured" not in columns
                or "tissue_stock_witness" not in columns
                or "tissue_stock" in columns):
            raise InputError(
                "Source growth-scaling trajectory must declare tissue_stock_configured "
                "and tissue_stock_witness without tissue_stock"
            )
        dropped = {"tissue_stock_configured", "tissue_stock_witness"}
        shared_columns = [col for col in columns if col not in dropped] + ["tissue_stock"]
        series = []
        for trace_name, source_col in (
            ("configured", "tissue_stock_configured"),
            ("witness", "tissue_stock_witness"),
        ):
            trace_rows = []
            for row in rows:
                entry = {key: value for key, value in row.items() if key not in dropped}
                entry["tissue_stock"] = row[source_col]
                trace_rows.append(entry)
            series.append({"name": trace_name, "rows": trace_rows,
                           "columns": shared_columns, "raw": raw})
        return series

    if kind == "dimensionless_spatial_delivery_theory":
        required = (("configured", "configured_trajectory.csv"),
                    ("witness", "witness_trajectory.csv"))
        series = []
        for trace_name, filename in required:
            expected = outputs.get(filename)
            if expected is None:
                raise InputError(f"Source spatial-delivery bundle is missing {filename}")
            raw, rows, columns = _read_trajectory(root / filename, expected)
            series.append({"name": trace_name, "rows": rows, "columns": columns, "raw": raw})
        return series

    series = []
    for filename, expected in sorted(outputs.items()):
        if not filename.startswith("trajectory_") or not filename.endswith(".csv"):
            continue
        name = filename[len("trajectory_"):-len(".csv")]
        if not name:
            raise InputError("Trajectory variant name must not be empty")
        raw, rows, columns = _read_trajectory(root / filename, expected)
        series.append({"name": name, "rows": rows, "columns": columns, "raw": raw})
    if len(series) != 3 or {item["name"] for item in series} != {"paced", "fixed_stiffness", "damage_witness"}:
        raise InputError(
            "Source growth-mechanics bundle must declare paced, fixed_stiffness, "
            "and damage_witness trajectories"
        )
    return series


def _load_foundational_series(root, kind, outputs):
    if kind == "synthetic_exchange_software_fixture":
        expected = outputs.get("trajectory.csv")
        if expected is None:
            raise InputError("Source exchange bundle is missing trajectory.csv")
        raw = _read_verified_csv_bytes(root / "trajectory.csv", expected)
        try:
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
            columns = reader.fieldnames or []
            if len(columns) != len(set(columns)) or not EXPECTED_EXCHANGE_COLUMNS.issubset(columns):
                raise InputError(
                    "Exchange trajectory needs unique columns containing all 18 expected fields"
                )
            rows = []
            previous = -1.0
            for row in reader:
                if len(rows) >= MAX_TRAJECTORY_ROWS or None in row:
                    raise InputError("Trajectory has too many rows or malformed columns")
                if any(text is None for text in row.values()):
                    raise InputError("Trajectory has a missing field")
                if row["power_source"] not in EXCHANGE_POWER_SOURCES:
                    raise InputError(
                        f"Exchange trajectory power_source is invalid: {row['power_source']!r}"
                    )
                if row["software_alarm"] not in {"", "True", "False"}:
                    raise InputError(
                        "Exchange trajectory software_alarm must be empty, True, or False"
                    )
                for col in EXCHANGE_NULLABLE_FLOAT_COLUMNS:
                    text = row[col]
                    if text != "":
                        value = float(text)
                        if not math.isfinite(value):
                            raise InputError("Trajectory values must be finite")
                values = {}
                for col in ("dimensionless_time", *EXCHANGE_NUMERIC_AXES):
                    value = float(row[col])
                    if not math.isfinite(value):
                        raise InputError("Trajectory values must be finite")
                    values[col] = value
                for col in EXCHANGE_STRICT_BOOLEAN_COLUMNS:
                    text = row[col]
                    if text == "True":
                        values[col] = 1.0
                    elif text == "False":
                        values[col] = 0.0
                    else:
                        raise InputError(f"Trajectory boolean flag {col} must be True or False")
                if values["dimensionless_time"] <= previous:
                    raise InputError("Trajectory times must be strictly increasing")
                previous = values["dimensionless_time"]
                rows.append(values)
        except InputError:
            raise
        except (UnicodeError, csv.Error, TypeError, ValueError, OverflowError):
            raise InputError("Trajectory must be bounded UTF-8 exchange CSV") from None
        if len(rows) < 2:
            raise InputError("Trajectory needs at least two samples")
        return [{
            "name": "exchange_fixture",
            "rows": rows,
            "columns": ["dimensionless_time", *EXCHANGE_AXES],
            "raw": raw,
        }]

    if kind == "dimensionless_transport_theory":
        expected = outputs.get("transport_trajectory.csv")
        if expected is None:
            raise InputError("Source transport bundle is missing transport_trajectory.csv")
        raw, rows, columns = _read_trajectory(root / "transport_trajectory.csv", expected)
        return [{"name": "two_compartment", "rows": rows, "columns": columns, "raw": raw}]

    expected = outputs.get("mechanics_trajectory.csv")
    if expected is None:
        raise InputError("Source mechanics bundle is missing mechanics_trajectory.csv")
    raw, rows, columns = _read_trajectory(root / "mechanics_trajectory.csv", expected)
    return [{"name": "kelvin_voigt_wall", "rows": rows, "columns": columns, "raw": raw}]


def _read_dimensional_trajectory(path, expected, *, kind=None):
    raw = _read_verified_csv_bytes(path, expected)
    allow_phase = kind == "dimensional_ovine_handoff_compatibility"
    allowed_text_columns = DIMENSIONAL_TEXT_COLUMNS if allow_phase else frozenset()
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)) or "time_s" not in columns:
            raise InputError("Dimensional trajectory needs unique columns and time_s")
        unknown = [
            name for name in columns
            if name not in DIMENSIONAL_AXIS_UNITS and name not in allowed_text_columns
        ]
        if unknown:
            raise InputError(f"Dimensional trajectory declares unmapped unit column(s): {', '.join(unknown)}")
        if allow_phase and "phase" not in columns:
            raise InputError("Dimensional handoff trajectory requires phase column")
        rows = []
        phases = []
        excluded_nullable = set()
        previous = None
        for row in reader:
            if len(rows) >= MAX_TRAJECTORY_ROWS or None in row:
                raise InputError("Dimensional trajectory has too many rows or malformed columns")
            values = {}
            for name, text in row.items():
                if text is None:
                    raise InputError("Dimensional trajectory has a missing field")
                if name in allowed_text_columns:
                    if name == "phase":
                        if text not in DIMENSIONAL_HANDOFF_PHASES:
                            raise InputError(f"Dimensional handoff trajectory has invalid phase: {text!r}")
                        phases.append(text)
                    continue
                if name in DIMENSIONAL_NULLABLE_FLOAT_COLUMNS and text == "":
                    excluded_nullable.add(name)
                    continue
                value = float(text)
                if not math.isfinite(value):
                    raise InputError(f"Dimensional trajectory value must be finite: {name}")
                values[name] = value
            if values["time_s"] < 0.0 or (previous is not None and values["time_s"] <= previous):
                raise InputError("Dimensional trajectory times must be nonnegative and strictly increasing")
            previous = values["time_s"]
            rows.append(values)
    except InputError:
        raise
    except (UnicodeError, csv.Error, TypeError, ValueError, OverflowError):
        raise InputError("Dimensional trajectory must be bounded UTF-8 numeric CSV") from None
    if len(rows) < 2:
        raise InputError("Dimensional trajectory needs at least two samples")
    if allow_phase:
        if "handoff" not in phases or "post_settle" not in phases:
            raise InputError("Dimensional handoff trajectory requires non-empty handoff and post_settle phases")
        seen_post_settle = False
        for phase in phases:
            if phase == "post_settle":
                seen_post_settle = True
            elif seen_post_settle:
                raise InputError(
                    "Dimensional handoff trajectory phases must transition monotonically from handoff to post_settle"
                )
    plottable_columns = [
        col for col in columns
        if col not in excluded_nullable and col not in allowed_text_columns
    ]
    if excluded_nullable:
        for row in rows:
            for col in excluded_nullable:
                row.pop(col, None)
    return raw, rows, plottable_columns, excluded_nullable


def _load_dimensional_series(root, kind, metadata, outputs):
    if (metadata.get("dimensional_fixture") is not True
            or metadata.get("species") != "Ovis aries"
            or metadata.get("biological_measurements") is not False
            or metadata.get("physiologically_calibrated") is not False
            or metadata.get("human_gestation_prediction") is not False
            or metadata.get("clinical_setpoints") is not False):
        raise InputError("Dimensional source receipt violates synthetic non-clinical metadata contract")
    if kind in {
        "dimensional_ovine_observability",
        "dimensional_ovine_handoff_compatibility",
    } and metadata.get("procurement_authorized") is not False:
        raise InputError(
            "Dimensional observability or handoff source receipt must keep procurement_authorized false"
        )
    multi_files = sorted(
        name for name in outputs
        if name.startswith("trajectory_") and name.endswith(".csv")
    )
    has_single = "trajectory.csv" in outputs
    if has_single and multi_files:
        raise InputError("Dimensional bundle cannot mix trajectory.csv and trajectory_*.csv")
    if kind in {
        "dimensional_ovine_observability",
        "dimensional_ovine_handoff_compatibility",
    } and not multi_files:
        raise InputError(
            "Dimensional observability or handoff bundle requires trajectory_*.csv world files"
        )
    series = []
    if multi_files:
        if len(multi_files) > MAX_SERIES:
            raise InputError(f"Dimensional bundle exceeds the {MAX_SERIES}-series 3D visualization limit")
        declared_variants = metadata.get("n_variants")
        if declared_variants is None and kind in {
            "dimensional_ovine_observability",
            "dimensional_ovine_handoff_compatibility",
        }:
            raise InputError(
                "Dimensional observability or handoff source receipt must declare integer n_variants"
            )
        if kind == "dimensional_ovine_handoff_compatibility":
            expected_worlds = {
                "staged_change", "abrupt_change", "late_change", "overshoot_settle",
            }
            if type(declared_variants) is not int or declared_variants != 4:
                raise InputError("Dimensional handoff source receipt n_variants must be 4")
            names = {filename[len("trajectory_"):-len(".csv")] for filename in multi_files}
            if names != expected_worlds:
                raise InputError(
                    f"Dimensional handoff bundle requires the four handoff world trajectories; got {sorted(names)}"
                )
        if declared_variants is not None:
            if isinstance(declared_variants, bool) or not isinstance(declared_variants, int) or declared_variants != len(multi_files):
                raise InputError("Dimensional source receipt n_variants does not match trajectory_*.csv count")
        for filename in multi_files:
            name = filename[len("trajectory_"):-len(".csv")]
            if not name:
                raise InputError("Trajectory variant name must not be empty")
            raw, rows, columns, excluded = _read_dimensional_trajectory(
                root / filename, outputs[filename], kind=kind
            )
            series.append({"name": name, "rows": rows, "columns": columns, "raw": raw, "excluded_nullable": excluded})
    elif has_single:
        trace_name = (
            "ovine_partial_support"
            if kind == "dimensional_ovine_partial_fetal_support"
            else "ovine_support_extensions"
        )
        raw, rows, columns, excluded = _read_dimensional_trajectory(
            root / "trajectory.csv", outputs["trajectory.csv"], kind=kind
        )
        series.append({"name": trace_name, "rows": rows, "columns": columns, "raw": raw, "excluded_nullable": excluded})
    else:
        raise InputError("Dimensional source bundle is missing trajectory.csv or trajectory_*.csv")
    return series


def load_twin_bundle(directory):
    root = Path(directory)
    checked = verify_bundle(root, strict=True)
    if not checked["bytes_verified"]:
        raise InputError("Source twin bundle fails strict verification: " + "; ".join(checked["errors"]))
    kind = checked["bundle_kind"]
    if kind not in SOURCE_KINDS and kind not in DIMENSIONAL_SOURCE_KINDS:
        raise InputError(
            "3D visualization requires a whole-path, mechanical, reciprocal, "
            "sensor-failover, common-cause-fault, multi-unit-contention, "
            "transition-demand, station-observability, cue-divergence, "
            "mechanical-cue, shunt-redistribution, growth-scaling, "
            "spatial-delivery, growth-mechanics, exchange-fixture, "
            "transport-theory, mechanics-theory, ovine-partial-support, "
            "ovine-support-extensions, ovine-observability, or ovine-handoff-compatibility "
            "twin bundle"
        )
    receipt, receipt_raw = read_json(root / "receipt.json")
    metadata = receipt.get("metadata", {})
    outputs = receipt.get("outputs", {})
    if kind in DIMENSIONAL_SOURCE_KINDS:
        series = _load_dimensional_series(root, kind, metadata, outputs)
        excluded_nullable = sorted(set().union(*(item["excluded_nullable"] for item in series)))
        axes = [name for name in DIMENSIONAL_OVINE_AXES
                if all(name in item["columns"] for item in series)]
        if len(axes) < 3:
            raise InputError("Dimensional trajectories need at least three shared finite numeric axes")
        axis_units = {axis: DIMENSIONAL_AXIS_UNITS[axis] for axis in axes}
        return {
            "kind": kind,
            "dimensional": True,
            "species": metadata["species"],
            "scope": metadata.get("scope"),
            "receipt": receipt,
            "receipt_raw": receipt_raw,
            "series": series,
            "axes": axes,
            "axis_units": axis_units,
            "excluded_nullable_axes": excluded_nullable,
        }
    if kind in FOUNDATIONAL_TRAJECTORY_KINDS:
        series = _load_foundational_series(root, kind, outputs)
    elif kind in EARLY_D12_KINDS:
        series = _load_early_d12_series(root, kind, outputs)
    else:
        variants = metadata.get("n_variants")
        if isinstance(variants, bool) or not isinstance(variants, int) or not 2 <= variants <= MAX_VARIANTS:
            raise InputError("Source receipt has an invalid variant count")
        series_limit = MAX_SERIES
        if kind in MULTI_WORLD_KINDS:
            worlds = metadata.get("n_worlds")
            if isinstance(worlds, bool) or not isinstance(worlds, int) or not 1 <= worlds <= MAX_WORLDS:
                raise InputError("Source receipt has an invalid world count")
            expected_series = variants * worlds
        elif kind in MULTI_MODE_KINDS:
            modes = metadata.get("n_modes")
            if isinstance(modes, bool) or not isinstance(modes, int) or not 1 <= modes <= MAX_MODES:
                raise InputError("Source receipt has an invalid mode count")
            expected_series = variants * modes
        elif kind in CONTENTION_KINDS:
            modes = metadata.get("n_modes")
            if isinstance(modes, bool) or not isinstance(modes, int) or not 1 <= modes <= 2:
                raise InputError("Source receipt has an invalid mode count")
            cfg, _ = read_json(root / "source_config.json")
            exp = cfg.get("contention_experiment") if isinstance(cfg, dict) else None
            cfg_modes = exp.get("modes") if isinstance(exp, dict) else None
            faults = exp.get("unit_a_faults") if isinstance(exp, dict) else None
            if (not isinstance(cfg_modes, list) or len(cfg_modes) != modes
                    or len(set(cfg_modes)) != len(cfg_modes)
                    or not set(cfg_modes).issubset({"isolated", "shared"})
                    or not isinstance(faults, list) or len(faults) > 8):
                raise InputError("Source contention configuration has invalid modes or faults")
            expected_series = 0
            if "isolated" in cfg_modes:
                expected_series += variants * 2
            if "shared" in cfg_modes:
                fault_kinds = set()
                for item in faults:
                    if not isinstance(item, dict) or not isinstance(item.get("kind"), str) or not item["kind"]:
                        raise InputError("Source contention configuration has invalid fault kind")
                    fault_kinds.add(item["kind"])
                expected_series += variants * len(fault_kinds) * 2
            series_limit = MAX_CONTENTION_SERIES
        elif kind in MULTI_MODE_TWO_UNIT_KINDS:
            modes = metadata.get("n_modes")
            if isinstance(modes, bool) or not isinstance(modes, int) or not 1 <= modes <= MAX_MODES:
                raise InputError("Source receipt has an invalid mode count")
            expected_series = variants * modes * 2
        elif kind in FIXED_TWO_WORLD_LOCAL_KINDS:
            expected_series = variants * 2
        else:
            expected_series = variants
        if not 2 <= expected_series <= series_limit:
            raise InputError(f"Source receipt exceeds the {series_limit}-series 3D visualization limit")
        prefix = "unit_b_local_" if kind in FIXED_TWO_WORLD_LOCAL_KINDS else "trajectory_"
        boolean_columns = BOOLEAN_COLUMNS_BY_KIND.get(kind, frozenset())
        unit_labels = UNIT_LABEL_BY_KIND.get(kind)
        series = []
        for filename, expected in sorted(outputs.items()):
            if not filename.startswith(prefix) or not filename.endswith(".csv"):
                continue
            name = filename[len(prefix):-len(".csv")]
            if not name:
                raise InputError("Trajectory variant name must not be empty")
            raw, rows, columns = _read_trajectory(
                root / filename,
                expected,
                boolean_columns=boolean_columns,
                unit_labels=unit_labels,
            )
            series.append({"name": name, "rows": rows, "columns": columns, "raw": raw})
        if len(series) != expected_series:
            raise InputError("Source trajectory count does not match its receipt")
    axes = [name for name in ALL_KNOWN_AXES
            if all(name in item["columns"] for item in series)]
    if len(axes) < 3:
        raise InputError("Trajectories need at least three shared numeric axes")
    return {"kind": kind, "receipt": receipt,
            "receipt_raw": receipt_raw, "series": series, "axes": axes}


def _extent(series, axis):
    low = min(row[axis] for item in series for row in item["rows"])
    high = max(row[axis] for item in series for row in item["rows"])
    return low, high


def _normalize(value, low, high):
    if low == high:
        return 0.0
    if math.isinf(high - low):
        # Halve before subtracting when the span exceeds the float range.
        value, low, high = value / 2, low / 2, high / 2
    return 2 * ((value - low) / (high - low)) - 1


def _project(point, extents, yaw=-0.65, pitch=0.48, width=1000, height=650):
    normalized = [_normalize(value, low, high)
                  for value, (low, high) in zip(point, extents)]
    return _project_normalized(normalized, yaw, pitch, width, height)


def _project_normalized(point, yaw=-0.65, pitch=0.48, width=1000, height=650):
    x, y, z = point
    horizontal = x * math.cos(yaw) - y * math.sin(yaw)
    depth = x * math.sin(yaw) + y * math.cos(yaw)
    vertical = z * math.cos(pitch) - depth * math.sin(pitch)
    return (width / 2 + horizontal * width * 0.32,
            height * 0.53 - vertical * height * 0.26)


def _default_axes(available, kind=None):
    target = DIMENSIONAL_KIND_DEFAULT_AXES.get(kind, KIND_DEFAULT_AXES.get(kind, DEFAULT_AXES))
    preferred = [axis for axis in target if axis in available]
    return (preferred + [axis for axis in available if axis not in preferred])[:3]


def _dimensional_axis_label(axis, axis_units):
    return f"{axis} [{axis_units[axis]}]"


def render_dimensional_svg(series, axes, axis_units):
    extents = [_extent(series, axis) for axis in axes]
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 650" '
        'role="img" aria-label="Three-dimensional synthetic dimensional ovine twin trajectory view">',
        '<rect width="1000" height="650" fill="#f7f9fc"/>',
        '<text x="36" y="42" font-family="sans-serif" font-size="23" font-weight="600" fill="#172536">Synthetic dimensional ovine twin trajectories</text>',
        '<text x="36" y="68" font-family="sans-serif" font-size="14" fill="#526174">Static 3D projection with declared synthetic units; open index.html for interactive rotation and axis selection.</text>',
    ]
    corners = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    edges = [(a, b) for index, a in enumerate(corners) for b in corners[index + 1:]
             if sum(x != y for x, y in zip(a, b)) == 1]
    for start, end in edges:
        one = _project_normalized(start)
        two = _project_normalized(end)
        parts.append(f'<line x1="{one[0]:.3f}" y1="{one[1]:.3f}" x2="{two[0]:.3f}" y2="{two[1]:.3f}" stroke="#c7d0dc" stroke-width="1"/>')
    palette = EXTENDED_COLORS if len(series) > len(COLORS) else COLORS
    for index, item in enumerate(series):
        points = [_project([row[axis] for axis in axes], extents) for row in item["rows"]]
        path = " ".join(f"{'M' if i == 0 else 'L'} {x:.3f} {y:.3f}" for i, (x, y) in enumerate(points))
        color = palette[index % len(palette)]
        parts.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
        x, y = points[-1]
        parts.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="4" fill="{color}"/>')
        if len(series) <= 6:
            legend_x, legend_y, legend_size = 36 + (index % 3) * 300, 580 + (index // 3) * 25, 15
        elif len(series) <= 12:
            legend_x, legend_y, legend_size = 36 + (index % 3) * 315, 556 + (index // 3) * 17, 11
        else:
            legend_x, legend_y, legend_size = 24 + (index % 4) * 242, 540 + (index // 4) * 14, 9
        parts.append(f'<text x="{legend_x}" y="{legend_y}" font-family="sans-serif" font-size="{legend_size}" fill="{color}">{escape(item["name"])}</text>')
    labels = [
        f"X: {_dimensional_axis_label(axes[0], axis_units)}",
        f"Y: {_dimensional_axis_label(axes[1], axis_units)}",
        f"Z: {_dimensional_axis_label(axes[2], axis_units)}",
    ]
    parts.append(f'<text x="36" y="105" font-family="sans-serif" font-size="14" fill="#526174">{escape("  |  ".join(labels))}</text>')
    parts.append('<text x="36" y="635" font-family="sans-serif" font-size="12" fill="#68788a">Synthetic dimensional Ovis aries software fixture; units are for numerical conditioning only, not calibration, clinical relevance or machine control.</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def render_dimensional_html(source):
    axes = source["axes"]
    axis_units = source["axis_units"]
    axis_labels = [_dimensional_axis_label(axis, axis_units) for axis in axes]
    defaults = [axes.index(axis) for axis in _default_axes(axes, source.get("kind"))]
    palette = EXTENDED_COLORS if len(source["series"]) > len(COLORS) else COLORS
    data = {
        "axes": axes,
        "axis_units": axis_units,
        "axis_labels": axis_labels,
        "defaults": defaults,
        "colors": palette,
        "series": [
            {
                "name": item["name"],
                "points": [[row[axis] for axis in axes] for row in item["rows"]],
            }
            for item in source["series"]
        ],
    }
    encoded = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    options = "".join(
        f'<option value="{index}">{escape(axis.replace("_", " "))} [{escape(axis_units[axis])}]</option>'
        for index, axis in enumerate(axes)
    )
    variants = "".join(
        f'<label class="variant"><input type="checkbox" data-variant="{index}" checked> '
        f'<span style="--color:{palette[index % len(palette)]}"></span>{escape(item["name"])}</label>'
        for index, item in enumerate(source["series"])
    )
    template = r'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Synthetic dimensional ovine twin 3D trajectories</title>
<style>
:root{color-scheme:light;font-family:system-ui,-apple-system,sans-serif;color:#172536;background:#f3f6fa}
*{box-sizing:border-box}body{margin:0;padding:28px}main{max-width:1250px;margin:auto}h1{font-size:26px;margin:0 0 8px}p{line-height:1.5;color:#526174}.notice{background:#fff8df;border:1px solid #e6d79b;padding:12px 16px;border-radius:8px;font-size:14px}.panel{background:white;border:1px solid #d9e0e9;border-radius:12px;padding:18px;margin-top:18px;box-shadow:0 3px 14px #1725360a}.controls{display:flex;flex-wrap:wrap;gap:14px;align-items:end}.control{display:grid;gap:5px;font-size:13px;color:#526174}select,button{font:inherit;padding:8px 10px;border:1px solid #bcc8d6;border-radius:6px;background:white;color:#172536}button{cursor:pointer}button:hover{background:#edf3f9}.variants{display:flex;gap:14px;flex-wrap:wrap;margin-top:16px}.variant{display:flex;align-items:center;gap:6px;font-size:14px}.variant span{width:12px;height:12px;border-radius:50%;background:var(--color)}#plot{display:block;width:100%;height:auto;min-height:360px;background:#f7f9fc;border-radius:8px;margin-top:16px;touch-action:none;cursor:grab}#plot:active{cursor:grabbing}.hint{font-size:13px;margin-bottom:0}#readout{font-variant-numeric:tabular-nums;font-size:13px;min-height:1.5em}noscript{display:block;margin-top:16px}a{color:#1769aa}@media(max-width:650px){body{padding:14px}.controls{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}.control,.control select{min-width:0}.panel{padding:12px}h1{font-size:22px}}
.inspector{margin:16px 0 0;padding:12px 0 0;border:0;border-top:1px solid #d9e0e9;min-width:0}
.inspector legend{padding:0 8px 0 0;font-size:14px;font-weight:600}
.inspector select,.inspector input{width:100%;min-width:0}
.inspector input{font:inherit;color:#172536;background:white;border:1px solid #bcc8d6;border-radius:6px;padding:8px 10px}
#sample-values{font-size:13px;font-variant-numeric:tabular-nums;margin:8px 0 0}
#sample-values:empty{margin:0}
</style></head><body><main>
<h1>Synthetic dimensional ovine twin trajectories in 3D</h1>
<p>Explore the published synthetic dimensional software trajectories with explicit unit labels. Each axis is scaled independently for visibility; distances between axes are not physical distances.</p>
<div class="notice">__NOTICE__</div>
<section class="panel" aria-label="3D trajectory controls">
<div class="controls">
<label class="control">X axis<select id="x">__OPTIONS__</select></label>
<label class="control">Y axis<select id="y">__OPTIONS__</select></label>
<label class="control">Z axis<select id="z">__OPTIONS__</select></label>
<button id="reset" type="button">Reset view</button><button id="download" type="button">Download SVG</button>
</div>
<div class="variants" aria-label="Visible series">__VARIANTS__</div>
<fieldset class="inspector">
<legend>Inspect samples</legend>
<div class="controls">
<label class="control">Series<select id="inspect-variant"><option value="">Choose a series</option></select></label>
<label class="control"><span id="sample-label">Sample</span><input id="inspect-sample" type="number" min="1" step="1" disabled></label>
</div>
<p id="sample-values" aria-live="polite"></p>
</fieldset>
<svg id="plot" viewBox="0 0 1000 650" role="img" aria-labelledby="plot-title plot-desc" tabindex="0">
<title id="plot-title">Interactive three-dimensional synthetic dimensional ovine twin trajectories</title><desc id="plot-desc">Drag to rotate, use the mouse wheel to zoom, or use arrow keys to rotate and plus or minus to zoom.</desc>
</svg>
<p id="readout" aria-live="polite"></p>
<p class="hint">Drag to rotate · Scroll to zoom · Arrow keys rotate · +/− zoom · Hover a trajectory for values and declared units. <a href="trajectory.svg">Static SVG preview</a></p>
<noscript>JavaScript is disabled. Use the <a href="trajectory.svg">static 3D SVG preview</a>; no network access is needed.</noscript>
</section>
</main><script id="trajectory-data" type="application/json">__DATA__</script>
<script>
'use strict';
const data=JSON.parse(document.getElementById('trajectory-data').textContent);
const svg=document.getElementById('plot'), NS='http://www.w3.org/2000/svg';
const selectors=['x','y','z'].map(id=>document.getElementById(id));
let yaw=-0.65,pitch=0.48,zoom=1,drag=null,hoverMarker=null;
const readout=document.getElementById('readout');
const visible=data.series.map(()=>true);
const inspectVariant=document.getElementById('inspect-variant');
const inspectSample=document.getElementById('inspect-sample');
const sampleLabel=document.getElementById('sample-label');
const sampleValues=document.getElementById('sample-values');
const inspectOptions=data.series.map((series,index)=>new Option(series.name,String(index)));
inspectVariant.append(...inspectOptions);
let sampleMarker=null,displayedAxes=[],displayedExtents=[];
function node(name,attrs,text){const e=document.createElementNS(NS,name);for(const [k,v] of Object.entries(attrs||{}))e.setAttribute(k,v);if(text!==undefined)e.textContent=text;return e;}
function extent(axis){let lo=Infinity,hi=-Infinity;for(const s of data.series)for(const p of s.points){lo=Math.min(lo,p[axis]);hi=Math.max(hi,p[axis]);}return[lo,hi];}
function normalize(value,[low,high]){
 if(low===high)return 0;
 if(!Number.isFinite(high-low)){value/=2;low/=2;high/=2;}
 return 2*((value-low)/(high-low))-1;
}
function project([x,y,z]){
 const horizontal=x*Math.cos(yaw)-y*Math.sin(yaw),depth=x*Math.sin(yaw)+y*Math.cos(yaw);
 const vertical=z*Math.cos(pitch)-depth*Math.sin(pitch);
 return[500+horizontal*320*zoom,344.5-vertical*169*zoom];
}
const corners=[];
for(const x of[-1,1])for(const y of[-1,1])for(const z of[-1,1])corners.push([x,y,z]);
const edges=corners.flatMap((a,i)=>corners.slice(i+1)
 .filter(b=>a.filter((value,axis)=>value!==b[axis]).length===1).map(b=>[a,b]));
function clearHover(){
 if(hoverMarker)hoverMarker.remove();
 hoverMarker=null;
 readout.textContent='';
}
function axisValues(row,axes){
 return axes.map((axis,i)=>'XYZ'[i]+' '+data.axis_labels[axis]+' = '+row[axis]).join(' · ');
}
function showHover(series,color,index,point,axes){
 clearHover();
 hoverMarker=node('circle',{cx:point[0],cy:point[1],r:6,fill:'white',stroke:color,'stroke-width':3,'pointer-events':'none'});
 svg.append(hoverMarker);
 readout.textContent=series.name+' · '+axisValues(series.points[index],axes);
}
function showSample(){
 if(sampleMarker)sampleMarker.remove();
 sampleMarker=null;
 const variant=inspectVariant.value===''?null:Number(inspectVariant.value);
 const sample=inspectSample.valueAsNumber;
 const series=variant===null?null:data.series[variant];
 let message='';
 if(series&&Number.isInteger(sample)&&sample>=1&&sample<=series.points.length){
  const row=series.points[sample-1];
  const point=project(displayedAxes.map((axis,i)=>normalize(row[axis],displayedExtents[i])));
  sampleMarker=node('circle',{cx:point[0],cy:point[1],r:8,fill:'none',stroke:data.colors[variant],'stroke-width':3,'pointer-events':'none',class:'sample-marker'});
  svg.append(sampleMarker);
  message=series.name+' · Sample '+sample+' of '+series.points.length+' · '+axisValues(row,displayedAxes);
 }else if(series&&(inspectSample.value!==''||inspectSample.validity.badInput)){
  message='Enter a whole sample number from 1 to '+inspectSample.max+'.';
 }
 if(sampleValues.textContent!==message)sampleValues.textContent=message;
}
function resetSample(){
 const selected=inspectVariant.value!=='';
 const count=selected?data.series[Number(inspectVariant.value)].points.length:0;
 inspectSample.disabled=!selected;
 inspectSample.max=selected?String(count):'';
 inspectSample.value=selected?'1':'';
 sampleLabel.textContent=selected?'Sample (1–'+count+')':'Sample';
 showSample();
}
function draw(){
 clearHover();
 const axes=selectors.map(s=>Number(s.value)),extents=axes.map(extent);
 displayedAxes=axes;displayedExtents=extents;
 svg.querySelectorAll('.generated').forEach(e=>e.remove());
 for(const [a,b] of edges){const p=project(a),q=project(b);svg.append(node('line',{x1:p[0],y1:p[1],x2:q[0],y2:q[1],stroke:'#c7d0dc','stroke-width':1,class:'generated'}));}
 const title=node('text',{x:32,y:36,'font-size':19,'font-weight':600,fill:'#172536',class:'generated'},'3D projection · independently normalized synthetic dimensional axes');svg.append(title);
 const labels=node('text',{x:32,y:62,'font-size':14,fill:'#526174',class:'generated'},axes.map((a,i)=>'XYZ'[i]+': '+data.axis_labels[a]).join('  |  '));svg.append(labels);
 data.series.forEach((s,i)=>{if(!visible[i])return;const points=s.points.map(p=>project(axes.map((a,k)=>normalize(p[a],extents[k]))));const d=points.map((p,j)=>(j?'L':'M')+p[0].toFixed(2)+' '+p[1].toFixed(2)).join(' ');const path=node('path',{d,fill:'none',stroke:data.colors[i],'stroke-width':2.5,'stroke-linejoin':'round','stroke-linecap':'round',class:'generated'});svg.append(path);
  const stride=Math.max(1,Math.floor(points.length/80));
  points.forEach((point,j)=>{
   if(j%stride!==0&&j!==points.length-1)return;
   const dot=node('circle',{cx:point[0],cy:point[1],r:7,fill:'transparent',class:'generated'});
   dot.addEventListener('pointerenter',()=>showHover(s,data.colors[i],j,point,axes));
   dot.addEventListener('pointerleave',clearHover);
   svg.append(dot);
  });
  const end=points[points.length-1];svg.append(node('circle',{cx:end[0],cy:end[1],r:4,fill:data.colors[i],'pointer-events':'none',class:'generated'}));});
 showSample();
}
function reset(){yaw=-.65;pitch=.48;zoom=1;selectors.forEach((s,i)=>s.value=data.defaults[i]);visible.fill(true);document.querySelectorAll('[data-variant]').forEach(c=>c.checked=true);inspectOptions.forEach(option=>option.disabled=false);inspectVariant.value='';resetSample();draw();}
selectors.forEach(s=>s.addEventListener('change',draw));document.getElementById('reset').addEventListener('click',reset);
inspectVariant.addEventListener('change',resetSample);
inspectSample.addEventListener('input',showSample);
document.querySelectorAll('[data-variant]').forEach(c=>c.addEventListener('change',()=>{
 const index=Number(c.dataset.variant);
 visible[index]=c.checked;
 inspectOptions[index].disabled=!c.checked;
 if(!c.checked&&inspectVariant.value===c.dataset.variant){inspectVariant.value='';resetSample();}
 draw();
}));
svg.addEventListener('pointerdown',e=>{if(e.target.tagName==='circle')return;drag={x:e.clientX,y:e.clientY};svg.setPointerCapture(e.pointerId);});
svg.addEventListener('pointermove',e=>{if(!drag)return;yaw+=(e.clientX-drag.x)*.008;pitch=Math.max(-1.4,Math.min(1.4,pitch+(e.clientY-drag.y)*.008));drag={x:e.clientX,y:e.clientY};draw();});
svg.addEventListener('pointerup',()=>drag=null);svg.addEventListener('pointercancel',()=>drag=null);
svg.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.45,Math.min(2.5,zoom*Math.exp(-e.deltaY*.001)));draw();},{passive:false});
svg.addEventListener('keydown',e=>{const keys={ArrowLeft:()=>yaw-=.1,ArrowRight:()=>yaw+=.1,ArrowUp:()=>pitch=Math.min(1.4,pitch+.1),ArrowDown:()=>pitch=Math.max(-1.4,pitch-.1),'+':()=>zoom=Math.min(2.5,zoom*1.1),'=':()=>zoom=Math.min(2.5,zoom*1.1),'-':()=>zoom=Math.max(.45,zoom/1.1)};if(keys[e.key]){e.preventDefault();keys[e.key]();draw();}});
document.getElementById('download').addEventListener('click',()=>{const blob=new Blob([new XMLSerializer().serializeToString(svg)],{type:'image/svg+xml'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='dimensional-ovine-twin-view.svg';a.click();setTimeout(()=>URL.revokeObjectURL(url),0);});
reset();
</script></body></html>
'''
    return (template.replace("__NOTICE__", escape(DIMENSIONAL_NOTICE))
            .replace("__OPTIONS__", options).replace("__VARIANTS__", variants)
            .replace("__DATA__", encoded))


def render_svg(series, axes=DEFAULT_AXES):
    extents = [_extent(series, axis) for axis in axes]
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 650" '
        'role="img" aria-label="Three-dimensional dimensionless twin trajectory view">',
        '<rect width="1000" height="650" fill="#f7f9fc"/>',
        '<text x="36" y="42" font-family="sans-serif" font-size="23" font-weight="600" fill="#172536">Dimensionless twin trajectories</text>',
        '<text x="36" y="68" font-family="sans-serif" font-size="14" fill="#526174">Static 3D projection; open index.html for interactive rotation and axis selection.</text>',
    ]
    corners = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    edges = [(a, b) for index, a in enumerate(corners) for b in corners[index + 1:]
             if sum(x != y for x, y in zip(a, b)) == 1]
    for start, end in edges:
        one = _project_normalized(start)
        two = _project_normalized(end)
        parts.append(f'<line x1="{one[0]:.3f}" y1="{one[1]:.3f}" x2="{two[0]:.3f}" y2="{two[1]:.3f}" stroke="#c7d0dc" stroke-width="1"/>')
    palette = EXTENDED_COLORS if len(series) > len(COLORS) else COLORS
    for index, item in enumerate(series):
        points = [_project([row[axis] for axis in axes], extents) for row in item["rows"]]
        path = " ".join(f"{'M' if i == 0 else 'L'} {x:.3f} {y:.3f}" for i, (x, y) in enumerate(points))
        color = palette[index % len(palette)]
        parts.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
        x, y = points[-1]
        parts.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="4" fill="{color}"/>')
        if len(series) <= 6:
            legend_x, legend_y, legend_size = 36 + (index % 3) * 300, 580 + (index // 3) * 25, 15
        elif len(series) <= 12:
            legend_x, legend_y, legend_size = 36 + (index % 3) * 315, 556 + (index // 3) * 17, 11
        else:
            legend_x, legend_y, legend_size = 24 + (index % 4) * 242, 540 + (index // 4) * 14, 9
        parts.append(f'<text x="{legend_x}" y="{legend_y}" font-family="sans-serif" font-size="{legend_size}" fill="{color}">{escape(item["name"])}</text>')
    labels = [f"X: {axes[0]}", f"Y: {axes[1]}", f"Z: {axes[2]}"]
    parts.append(f'<text x="36" y="105" font-family="sans-serif" font-size="14" fill="#526174">{escape("  |  ".join(labels))}</text>')
    parts.append('<text x="36" y="635" font-family="sans-serif" font-size="12" fill="#68788a">Artificial dimensionless software fixture; not biological data or a machine-control view.</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def render_html(source):
    axes = source["axes"]
    defaults = [axes.index(axis) for axis in _default_axes(axes, source.get("kind"))]
    palette = EXTENDED_COLORS if len(source["series"]) > len(COLORS) else COLORS
    data = {"axes": axes, "defaults": defaults, "colors": palette,
            "series": [{"name": item["name"],
                        "points": [[row[axis] for axis in axes] for row in item["rows"]]}
                       for item in source["series"]]}
    encoded = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    options = "".join(f'<option value="{index}">{escape(axis.replace("_", " "))}</option>'
                      for index, axis in enumerate(axes))
    variants = "".join(
        f'<label class="variant"><input type="checkbox" data-variant="{index}" checked> '
        f'<span style="--color:{palette[index % len(palette)]}"></span>{escape(item["name"])}</label>'
        for index, item in enumerate(source["series"]))
    template = r'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dimensionless twin 3D trajectories</title>
<style>
:root{color-scheme:light;font-family:system-ui,-apple-system,sans-serif;color:#172536;background:#f3f6fa}
*{box-sizing:border-box}body{margin:0;padding:28px}main{max-width:1250px;margin:auto}h1{font-size:26px;margin:0 0 8px}p{line-height:1.5;color:#526174}.notice{background:#fff8df;border:1px solid #e6d79b;padding:12px 16px;border-radius:8px;font-size:14px}.panel{background:white;border:1px solid #d9e0e9;border-radius:12px;padding:18px;margin-top:18px;box-shadow:0 3px 14px #1725360a}.controls{display:flex;flex-wrap:wrap;gap:14px;align-items:end}.control{display:grid;gap:5px;font-size:13px;color:#526174}select,button{font:inherit;padding:8px 10px;border:1px solid #bcc8d6;border-radius:6px;background:white;color:#172536}button{cursor:pointer}button:hover{background:#edf3f9}.variants{display:flex;gap:14px;flex-wrap:wrap;margin-top:16px}.variant{display:flex;align-items:center;gap:6px;font-size:14px}.variant span{width:12px;height:12px;border-radius:50%;background:var(--color)}#plot{display:block;width:100%;height:auto;min-height:360px;background:#f7f9fc;border-radius:8px;margin-top:16px;touch-action:none;cursor:grab}#plot:active{cursor:grabbing}.hint{font-size:13px;margin-bottom:0}.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)}#readout{font-variant-numeric:tabular-nums;font-size:13px;min-height:1.5em}noscript{display:block;margin-top:16px}a{color:#1769aa}@media(max-width:650px){body{padding:14px}.controls{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}.control,.control select{min-width:0}.panel{padding:12px}h1{font-size:22px}}
.inspector{margin:16px 0 0;padding:12px 0 0;border:0;border-top:1px solid #d9e0e9;min-width:0}
.inspector legend{padding:0 8px 0 0;font-size:14px;font-weight:600}
.inspector select,.inspector input{width:100%;min-width:0}
.inspector input{font:inherit;color:#172536;background:white;border:1px solid #bcc8d6;border-radius:6px;padding:8px 10px}
#sample-values{font-size:13px;font-variant-numeric:tabular-nums;margin:8px 0 0}
#sample-values:empty{margin:0}
</style></head><body><main>
<h1>Dimensionless twin trajectories in 3D</h1>
<p>Explore the published software trajectories as three selected quantities. Each axis is scaled independently for visibility; distances between axes are not physical distances.</p>
<div class="notice">__NOTICE__ No biological measurements, physiological calibration, health assessment or machine-control output.</div>
<section class="panel" aria-label="3D trajectory controls">
<div class="controls">
<label class="control">X axis<select id="x">__OPTIONS__</select></label>
<label class="control">Y axis<select id="y">__OPTIONS__</select></label>
<label class="control">Z axis<select id="z">__OPTIONS__</select></label>
<button id="reset" type="button">Reset view</button><button id="download" type="button">Download SVG</button>
</div>
<div class="variants" aria-label="Visible variants">__VARIANTS__</div>
<fieldset class="inspector">
<legend>Inspect samples</legend>
<div class="controls">
<label class="control">Variant<select id="inspect-variant"><option value="">Choose a variant</option></select></label>
<label class="control"><span id="sample-label">Sample</span><input id="inspect-sample" type="number" min="1" step="1" disabled></label>
</div>
<p id="sample-values" aria-live="polite"></p>
</fieldset>
<svg id="plot" viewBox="0 0 1000 650" role="img" aria-labelledby="plot-title plot-desc" tabindex="0">
<title id="plot-title">Interactive three-dimensional twin trajectories</title><desc id="plot-desc">Drag to rotate, use the mouse wheel to zoom, or use arrow keys to rotate and plus or minus to zoom.</desc>
</svg>
<p id="readout" aria-live="polite"></p>
<p class="hint">Drag to rotate · Scroll to zoom · Arrow keys rotate · +/− zoom · Hover a trajectory for values. <a href="trajectory.svg">Static SVG preview</a></p>
<noscript>JavaScript is disabled. Use the <a href="trajectory.svg">static 3D SVG preview</a>; no network access is needed.</noscript>
</section>
</main><script id="trajectory-data" type="application/json">__DATA__</script>
<script>
'use strict';
const data=JSON.parse(document.getElementById('trajectory-data').textContent);
const svg=document.getElementById('plot'), NS='http://www.w3.org/2000/svg';
const selectors=['x','y','z'].map(id=>document.getElementById(id));
let yaw=-0.65,pitch=0.48,zoom=1,drag=null,hoverMarker=null;
const readout=document.getElementById('readout');
const visible=data.series.map(()=>true);
const inspectVariant=document.getElementById('inspect-variant');
const inspectSample=document.getElementById('inspect-sample');
const sampleLabel=document.getElementById('sample-label');
const sampleValues=document.getElementById('sample-values');
const inspectOptions=data.series.map((series,index)=>new Option(series.name,String(index)));
inspectVariant.append(...inspectOptions);
let sampleMarker=null,displayedAxes=[],displayedExtents=[];
function node(name,attrs,text){const e=document.createElementNS(NS,name);for(const [k,v] of Object.entries(attrs||{}))e.setAttribute(k,v);if(text!==undefined)e.textContent=text;return e;}
function extent(axis){let lo=Infinity,hi=-Infinity;for(const s of data.series)for(const p of s.points){lo=Math.min(lo,p[axis]);hi=Math.max(hi,p[axis]);}return[lo,hi];}
function normalize(value,[low,high]){
 if(low===high)return 0;
 if(!Number.isFinite(high-low)){value/=2;low/=2;high/=2;}
 return 2*((value-low)/(high-low))-1;
}
function project([x,y,z]){
 const horizontal=x*Math.cos(yaw)-y*Math.sin(yaw),depth=x*Math.sin(yaw)+y*Math.cos(yaw);
 const vertical=z*Math.cos(pitch)-depth*Math.sin(pitch);
 return[500+horizontal*320*zoom,344.5-vertical*169*zoom];
}
const corners=[];
for(const x of[-1,1])for(const y of[-1,1])for(const z of[-1,1])corners.push([x,y,z]);
const edges=corners.flatMap((a,i)=>corners.slice(i+1)
 .filter(b=>a.filter((value,axis)=>value!==b[axis]).length===1).map(b=>[a,b]));
function clearHover(){
 if(hoverMarker)hoverMarker.remove();
 hoverMarker=null;
 readout.textContent='';
}
function showHover(series,color,index,point,axes){
 clearHover();
 hoverMarker=node('circle',{cx:point[0],cy:point[1],r:6,fill:'white',stroke:color,'stroke-width':3,'pointer-events':'none'});
 svg.append(hoverMarker);
 readout.textContent=series.name+' · '+axisValues(series.points[index],axes);
}
function axisValues(row,axes){
 return axes.map((axis,i)=>'XYZ'[i]+' '+data.axes[axis]+' = '+row[axis]).join(' · ');
}
function showSample(){
 if(sampleMarker)sampleMarker.remove();
 sampleMarker=null;
 const variant=inspectVariant.value===''?null:Number(inspectVariant.value);
 const sample=inspectSample.valueAsNumber;
 const series=variant===null?null:data.series[variant];
 let message='';
 if(series&&Number.isInteger(sample)&&sample>=1&&sample<=series.points.length){
  const row=series.points[sample-1];
  const point=project(displayedAxes.map((axis,i)=>normalize(row[axis],displayedExtents[i])));
  sampleMarker=node('circle',{cx:point[0],cy:point[1],r:8,fill:'none',stroke:data.colors[variant],'stroke-width':3,'pointer-events':'none',class:'sample-marker'});
  svg.append(sampleMarker);
  message=series.name+' · Sample '+sample+' of '+series.points.length+' · '+axisValues(row,displayedAxes);
 }else if(series&&(inspectSample.value!==''||inspectSample.validity.badInput)){
  message='Enter a whole sample number from 1 to '+inspectSample.max+'.';
 }
 if(sampleValues.textContent!==message)sampleValues.textContent=message;
}
function resetSample(){
 const selected=inspectVariant.value!=='';
 const count=selected?data.series[Number(inspectVariant.value)].points.length:0;
 inspectSample.disabled=!selected;
 inspectSample.max=selected?String(count):'';
 inspectSample.value=selected?'1':'';
 sampleLabel.textContent=selected?'Sample (1–'+count+')':'Sample';
 showSample();
}
function draw(){
 clearHover();
 const axes=selectors.map(s=>Number(s.value)),extents=axes.map(extent);
 displayedAxes=axes;displayedExtents=extents;
 svg.querySelectorAll('.generated').forEach(e=>e.remove());
 for(const [a,b] of edges){const p=project(a),q=project(b);svg.append(node('line',{x1:p[0],y1:p[1],x2:q[0],y2:q[1],stroke:'#c7d0dc','stroke-width':1,class:'generated'}));}
 const title=node('text',{x:32,y:36,'font-size':19,'font-weight':600,fill:'#172536',class:'generated'},'3D projection · independently normalized axes');svg.append(title);
 const labels=node('text',{x:32,y:62,'font-size':14,fill:'#526174',class:'generated'},axes.map((a,i)=>'XYZ'[i]+': '+data.axes[a]).join('  |  '));svg.append(labels);
 data.series.forEach((s,i)=>{if(!visible[i])return;const points=s.points.map(p=>project(axes.map((a,k)=>normalize(p[a],extents[k]))));const d=points.map((p,j)=>(j?'L':'M')+p[0].toFixed(2)+' '+p[1].toFixed(2)).join(' ');const path=node('path',{d,fill:'none',stroke:data.colors[i],'stroke-width':2.5,'stroke-linejoin':'round','stroke-linecap':'round',class:'generated'});svg.append(path);
  const stride=Math.max(1,Math.floor(points.length/80));
  points.forEach((point,j)=>{
   if(j%stride!==0&&j!==points.length-1)return;
   const dot=node('circle',{cx:point[0],cy:point[1],r:7,fill:'transparent',class:'generated'});
   dot.addEventListener('pointerenter',()=>showHover(s,data.colors[i],j,point,axes));
   dot.addEventListener('pointerleave',clearHover);
   svg.append(dot);
  });
  const end=points[points.length-1];svg.append(node('circle',{cx:end[0],cy:end[1],r:4,fill:data.colors[i],'pointer-events':'none',class:'generated'}));});
 showSample();
}
function reset(){yaw=-.65;pitch=.48;zoom=1;selectors.forEach((s,i)=>s.value=data.defaults[i]);visible.fill(true);document.querySelectorAll('[data-variant]').forEach(c=>c.checked=true);inspectOptions.forEach(option=>option.disabled=false);inspectVariant.value='';resetSample();draw();}
selectors.forEach(s=>s.addEventListener('change',draw));document.getElementById('reset').addEventListener('click',reset);
inspectVariant.addEventListener('change',resetSample);
inspectSample.addEventListener('input',showSample);
document.querySelectorAll('[data-variant]').forEach(c=>c.addEventListener('change',()=>{
 const index=Number(c.dataset.variant);
 visible[index]=c.checked;
 inspectOptions[index].disabled=!c.checked;
 if(!c.checked&&inspectVariant.value===c.dataset.variant){inspectVariant.value='';resetSample();}
 draw();
}));
svg.addEventListener('pointerdown',e=>{if(e.target.tagName==='circle')return;drag={x:e.clientX,y:e.clientY};svg.setPointerCapture(e.pointerId);});
svg.addEventListener('pointermove',e=>{if(!drag)return;yaw+=(e.clientX-drag.x)*.008;pitch=Math.max(-1.4,Math.min(1.4,pitch+(e.clientY-drag.y)*.008));drag={x:e.clientX,y:e.clientY};draw();});
svg.addEventListener('pointerup',()=>drag=null);svg.addEventListener('pointercancel',()=>drag=null);
svg.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.45,Math.min(2.5,zoom*Math.exp(-e.deltaY*.001)));draw();},{passive:false});
svg.addEventListener('keydown',e=>{const keys={ArrowLeft:()=>yaw-=.1,ArrowRight:()=>yaw+=.1,ArrowUp:()=>pitch=Math.min(1.4,pitch+.1),ArrowDown:()=>pitch=Math.max(-1.4,pitch-.1),'+':()=>zoom=Math.min(2.5,zoom*1.1),'=':()=>zoom=Math.min(2.5,zoom*1.1),'-':()=>zoom=Math.max(.45,zoom/1.1)};if(keys[e.key]){e.preventDefault();keys[e.key]();draw();}});
document.getElementById('download').addEventListener('click',()=>{const blob=new Blob([new XMLSerializer().serializeToString(svg)],{type:'image/svg+xml'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='twin-trajectory-view.svg';a.click();setTimeout(()=>URL.revokeObjectURL(url),0);});
reset();
</script></body></html>
'''
    return (template.replace("__NOTICE__", escape(NOTICE))
            .replace("__OPTIONS__", options).replace("__VARIANTS__", variants)
            .replace("__DATA__", encoded))


def publish_visualization(bundle, output):
    source = load_twin_bundle(bundle)
    if source.get("dimensional"):
        default_axes = _default_axes(source["axes"], source["kind"])
        svg = render_dimensional_svg(source["series"], default_axes, source["axis_units"])
        files = {
            "index.html": render_dimensional_html(source).encode("utf-8"),
            "trajectory.svg": svg.encode("utf-8"),
            "source_receipt.json": source["receipt_raw"],
            "visualization_report.json": json_bytes({
                "schema_version": 1,
                "result_kind": DIMENSIONAL_RESULT_KIND,
                "fixture_notice": DIMENSIONAL_NOTICE,
                "dimensional_fixture": True,
                "species": source["species"],
                "scope": source["scope"],
                "source_bundle_kind": source["kind"],
                "source_receipt_sha256": sha256(source["receipt_raw"]),
                "source_strictly_verified": True,
                "variants": [item["name"] for item in source["series"]],
                "axes": source["axes"],
                "axis_units": source["axis_units"],
                "excluded_nullable_axes": source["excluded_nullable_axes"],
                "samples_per_variant": {item["name"]: len(item["rows"]) for item in source["series"]},
                "external_resources": False,
                "biological_measurements": False,
                "physiologically_calibrated": False,
                "human_gestation_prediction": False,
                "clinical_setpoints": False,
                "limits": [
                    "Three selected synthetic dimensional quantities are independently normalized for display while preserving explicit unit labels.",
                    "Projection, rotation and zoom change presentation only, not model values or scientific meaning.",
                    "Declared units are synthetic numerical-conditioning labels only; this view is not calibrated physiology, biological data, a clinical setpoint or a machine-control interface.",
                ],
            }),
            "reproduction_plan.json": json_bytes({
                "schema_version": 1,
                "bundle_kind": DIMENSIONAL_RESULT_KIND,
                "declared_dependencies": ["Python standard library and this project; browser for optional interaction"],
                "command": "wombmodels visualize-twin --bundle <source-twin-bundle> --out <new-dir>",
                "inputs": ["source_receipt.json", "receipt-declared source trajectory CSV files (not duplicated)"],
                "expected_outputs": ["index.html", "receipt.json", "reproduction_plan.json",
                                     "source_receipt.json", "trajectory.svg", "visualization_report.json"],
                "limits": [
                    "Source integrity is checked before rendering; visualization does not rerun or validate the model.",
                    "Every displayed value carries synthetic dimensional units for numerical conditioning only; units imply no biological measurement, physiological calibration, clinical relevance, human prediction or setpoints.",
                ],
            }),
        }
        return publish_bundle(
            Path(output),
            kind="dimensional_twin_3d_visualization",
            input_raw=source["receipt_raw"],
            files=files,
            metadata={
                "dimensional_fixture": True,
                "species": source["species"],
                "biological_measurements": False,
                "physiologically_calibrated": False,
                "human_gestation_prediction": False,
                "clinical_setpoints": False,
                "n_variants": len(source["series"]),
                "parent_receipt_file": "source_receipt.json",
                "parent_receipt_sha256": sha256(source["receipt_raw"]),
            },
        )
    svg = render_svg(source["series"], _default_axes(source["axes"], source["kind"]))
    files = {
        "index.html": render_html(source).encode("utf-8"),
        "trajectory.svg": svg.encode("utf-8"),
        "source_receipt.json": source["receipt_raw"],
        "visualization_report.json": json_bytes({
            "schema_version": 1,
            "result_kind": "dimensionless_twin_3d_visualization",
            "fixture_notice": NOTICE,
            "source_bundle_kind": source["kind"],
            "source_receipt_sha256": sha256(source["receipt_raw"]),
            "source_strictly_verified": True,
            "variants": [item["name"] for item in source["series"]],
            "axes": source["axes"],
            "samples_per_variant": {item["name"]: len(item["rows"]) for item in source["series"]},
            "external_resources": False,
            "biological_measurements": False,
            "physiologically_calibrated": False,
            "human_gestation_prediction": False,
            "limits": [
                "Three selected dimensionless quantities are independently normalized for display.",
                "Projection, rotation and zoom change presentation only, not model values or scientific meaning.",
                "This is a software trajectory view, not biological data, a physical reconstruction or a machine-control interface.",
            ],
        }),
        "reproduction_plan.json": json_bytes({
            "schema_version": 1,
            "bundle_kind": "dimensionless_twin_3d_visualization",
            "declared_dependencies": ["Python standard library and this project; browser for optional interaction"],
            "command": "wombmodels visualize-twin --bundle <source-twin-bundle> --out <new-dir>",
            "inputs": ["source_receipt.json", "receipt-declared source trajectory CSV files (not duplicated)"],
            "expected_outputs": ["index.html", "receipt.json", "reproduction_plan.json",
                                 "source_receipt.json", "trajectory.svg", "visualization_report.json"],
            "limits": ["Source integrity is checked before rendering; visualization does not rerun or validate the model.",
                       "Every displayed value is dimensionless and synthetic."],
        }),
    }
    return publish_bundle(Path(output), kind="dimensionless_twin_3d_visualization",
                          input_raw=source["receipt_raw"], files=files,
                          metadata={"biological_measurements": False,
                                    "physiologically_calibrated": False,
                                    "human_gestation_prediction": False,
                                    "n_variants": len(source["series"]),
                                    "parent_receipt_file": "source_receipt.json",
                                    "parent_receipt_sha256": sha256(source["receipt_raw"])})


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    publish_visualization(args.bundle, args.out)
