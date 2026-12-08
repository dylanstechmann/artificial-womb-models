"""Additive dimensional ovine support-change handoff compatibility counterexample (T39 / D28).

This offline research software fixture imports T37 (ovine_support_extensions.py)
and T36 (ovine_partial_support.py) read-only without modifying any pinned T36,
T37 or T38 file. It proves that a settled post-handoff state cannot verify that a
compatible support change was reached compatibly: four synthetic Ovis aries
partial-support worlds end at the identical final umbilical circuit resistance
``R_u = base + increment`` and share a bit-identical post-settle trajectory, while
the handoff-phase transient cost differs.

The four worlds differ only in how ``R_u(t)`` traverses the change window
``[change_window_start_s, change_window_end_s)``:

1. ``staged_change``: the increment is applied in equal sub-windows, one
   ``staged_substeps``-th at a time (the reference world).
2. ``abrupt_change``: the full increment is applied immediately at window start.
3. ``late_change``: the increment is deferred and applied only at window end.
4. ``overshoot_settle``: 1.5x the increment is applied during the window and the
   excess is released at window end.

Phase 1 integrates each world over ``0..settle_time_s`` at its own schedule with
all schedule breakpoints pinned as RK4 knots. Phase 2 continues every world from
the deep-copied phase-1 final state of ``staged_change`` on an identical grid
``settle_time_s..duration_s`` at the pinned final ``R_u``; post-settle bulk
channels are therefore exact IEEE 754 binary64 ``0.0`` differences while the
handoff metrics (peak arterial pressure, minimum effective exchange flow,
cumulative cerebral DO2) separate the worlds.

Every parameter and output is invented for numerical conditioning and structural
handoff-compatibility analysis only. Nothing here is biologically measured,
calibrated, clinical, priced, procurement-authorized, or predictive of human
gestation.
"""
from __future__ import annotations

import copy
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
    MAX_TOTAL_SUBSTEPS,
    QUALIFICATION_STATUS,
    SCOPE,
    SPECIES,
    _fields,
    _integer,
    _number,
)
from .ovine_support_extensions import (
    NOTICE as EXT_NOTICE,
    UNIT_CONTRACT,
    _assert_conservation,
    _conservation_residuals,
    _evaluate,
    _initial_state,
    _ledger_row,
    _trajectory_row,
    _validate as ext_validate,
    effective_systemic_resistance,
)
from .visualizations import DIMENSIONAL_AXIS_UNITS

RESULT_KIND = "dimensional_ovine_handoff_compatibility"
QUALIFICATION_FAILED_STATUS = "dimensional_software_checks_failed"
NOTICE = (
    "Explicitly synthetic dimensional Ovis aries support-change handoff compatibility "
    "counterexample software fixture (T39 / D28: staged_change, abrupt_change, late_change, "
    "overshoot_settle); every number is invented for numerical conditioning and "
    "transient-cost separation analysis, not a physiological target; no biological "
    "measurements, calibration, human prediction, clinical setpoints, pricing or "
    "procurement authorization."
)
EPSILON_S = 1e-12

WORLD_NAMES = (
    "staged_change",
    "abrupt_change",
    "late_change",
    "overshoot_settle",
)
REFERENCE_WORLD = "staged_change"
PRIMARY_STATE_NAMES = (
    "arterial_volume_mL",
    "venous_volume_mL",
    "arterial_o2_inventory_mL",
    "venous_o2_inventory_mL",
    "arterial_co2_inventory_mL",
    "venous_co2_inventory_mL",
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

DERIVED_METRIC_NAMES = (
    "peak_pressure_excess_mmHg",
    "min_exchange_deficit_mL_per_s",
    "cumulative_cerebral_do2_deficit_mL",
)
TOLERANCE_KEYS = (
    "peak_arterial_pressure_excess_mmHg",
    "min_effective_exchange_deficit_mL_per_s",
    "cumulative_cerebral_do2_deficit_mL",
)
TOLERANCE_TO_DERIVED = dict(zip(TOLERANCE_KEYS, DERIVED_METRIC_NAMES))

HANDOFF_METRIC_COLUMNS = (
    "world",
    "peak_arterial_pressure_mmHg",
    "min_effective_exchange_umbilical_mL_per_s",
    "cumulative_cerebral_do2_mL",
    "cumulative_effective_exchange_blood_mL",
    "max_umbilical_resistance_mmHg_s_per_mL",
    "settle_arterial_pressure_mmHg",
    *DERIVED_METRIC_NAMES,
    "within_tolerance",
)

PAIRWISE_COLUMNS = (
    "world_a",
    "world_b",
    "max_abs_diff_bulk_boundary",
    "max_abs_diff_regional_do2",
    "max_abs_diff_pre_remixing_exchange",
    "max_abs_diff_cerebral_do2_mL_per_s",
    "max_abs_diff_effective_exchange_umbilical_mL_per_s",
    "post_settle_bulk_max_abs_diff",
    "exact_handoff_bulk_identity",
    "separated_bulk_only",
    "separated_bulk_plus_regional_do2",
    "separated_bulk_plus_pre_remixing",
    "separated_combined_regional_and_pre_remixing",
    "post_settle_exact_binary64_identity",
)

UNPRICED_CHANNEL_COLUMNS = (
    "channel",
    "unit",
    "group",
    "requirement",
    "separator_pair",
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
        "handoff_experiment",
    )
    _fields(config, required, "config")
    if config["schema_version"] != 1 or isinstance(config["schema_version"], bool):
        raise InputError("schema_version must be integer 1")
    if config["fixture_notice"] != NOTICE:
        raise InputError("fixture_notice must retain the synthetic T39 handoff declaration")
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

    raw_time = config["time"]
    if not isinstance(raw_time, dict) or "duration_s" not in raw_time:
        raise InputError("time.duration_s is required")
    duration = _number(raw_time["duration_s"], "duration_s", 1e-6, 1000.0)
    raw_exp = config["handoff_experiment"]
    _fields(
        raw_exp,
        (
            "change_window_start_s",
            "change_window_end_s",
            "resistance_increment_mmHg_s_per_mL",
            "staged_substeps",
            "settle_time_s",
            "post_settle_seed_world",
            "separation_threshold",
            "compatibility_tolerance",
            "worlds",
        ),
        "handoff_experiment",
    )
    start = _number(raw_exp["change_window_start_s"], "change_window_start_s", 0.0, duration)
    if 0.0 < start <= 2.0 * EPSILON_S:
        raise InputError("change_window_start_s must be 0.0 or exceed 2 * EPSILON_S")
    end = _number(raw_exp["change_window_end_s"], "change_window_end_s", start, duration)
    if end <= start + 2.0 * EPSILON_S:
        raise InputError("change_window_end_s must exceed change_window_start_s")
    if end >= duration - 2.0 * EPSILON_S:
        raise InputError("change_window_end_s must be below duration_s")
    increment = _number(
        raw_exp["resistance_increment_mmHg_s_per_mL"],
        "resistance_increment_mmHg_s_per_mL",
        1e-12,
        1e6,
    )
    staged_substeps = _integer(raw_exp["staged_substeps"], "staged_substeps", 2, 32)
    if (end - start) / staged_substeps <= 2.0 * EPSILON_S:
        raise InputError("Each staged change sub-window must exceed 2 * EPSILON_S")
    settle = _number(raw_exp["settle_time_s"], "settle_time_s", end, duration)
    if settle > end and settle - end <= 2.0 * EPSILON_S:
        raise InputError(
            "settle_time_s must equal change_window_end_s or exceed it by more than 2 * EPSILON_S"
        )
    if settle >= duration - 2.0 * EPSILON_S:
        raise InputError("settle_time_s must be below duration_s to leave a post-settle phase")
    if raw_exp["post_settle_seed_world"] != REFERENCE_WORLD:
        raise InputError(f"post_settle_seed_world must be exactly {REFERENCE_WORLD!r}")
    sep_tol = _number(raw_exp["separation_threshold"], "separation_threshold", 1e-12, 1.0)
    raw_tol = raw_exp["compatibility_tolerance"]
    _fields(raw_tol, TOLERANCE_KEYS, "compatibility_tolerance")
    tolerance = {
        TOLERANCE_TO_DERIVED[name]: _number(
            raw_tol[name], f"compatibility_tolerance.{name}", 1e-12, 1e6
        )
        for name in TOLERANCE_KEYS
    }
    if raw_exp["worlds"] != list(WORLD_NAMES):
        raise InputError(f"handoff_experiment worlds must be exactly {list(WORLD_NAMES)}")

    base_ext_config = {
        key: copy.deepcopy(value)
        for key, value in config.items()
        if key not in {"procurement_authorized", "handoff_experiment"}
    }
    base_ext_config["fixture_notice"] = EXT_NOTICE
    base_params = ext_validate(base_ext_config)

    if base_params["resistance_perturbation"]["delta_umbilical_resistance_mmHg_s_per_mL"] != 0.0:
        raise InputError(
            "base resistance_perturbation.delta_umbilical_resistance_mmHg_s_per_mL must be 0.0"
        )
    if base_params["fetal_shunt"]["shunt_fraction"] != 0.0:
        raise InputError("base fetal_shunt.shunt_fraction must be 0.0")

    experiment = {
        "change_window_start_s": start,
        "change_window_end_s": end,
        "resistance_increment_mmHg_s_per_mL": increment,
        "staged_substeps": staged_substeps,
        "settle_time_s": settle,
        "post_settle_seed_world": REFERENCE_WORLD,
        "separation_threshold": sep_tol,
        "compatibility_tolerance": tolerance,
        "worlds": list(WORLD_NAMES),
    }
    return base_ext_config, experiment


def schedule_resistance(world: str, time_s: float, parameters: dict, experiment: dict) -> float:
    """Right-continuous world-specific umbilical circuit resistance R_u(t).

    With ``base = hemodynamics.umbilical_resistance_mmHg_s_per_mL``,
    ``final = base + resistance_increment_mmHg_s_per_mL`` and window
    ``[start, end)`` split into ``staged_substeps`` equal sub-windows:

    - ``t < start``: base for every world.
    - ``start <= t < end``:
      ``staged_change`` returns ``base + increment * (floor((t-start)*n/elapsed) + 1) / n``
      (one further sub-window increment at each sub-window boundary, so the last
      sub-window already carries the full increment);
      ``abrupt_change`` returns ``final``; ``late_change`` returns base;
      ``overshoot_settle`` returns ``base + 1.5 * increment``.
    - ``t >= end``: final for every world.

    The schedule is deterministic and right-continuous at each breakpoint, and
    every breakpoint is pinned in the RK4 grid.
    """
    if world not in WORLD_NAMES:
        raise InputError(f"unknown handoff world: {world}")
    if isinstance(time_s, bool) or not isinstance(time_s, (int, float)) or not math.isfinite(time_s) or time_s < 0.0:
        raise InputError(f"time_s must be a finite nonnegative number, got {time_s!r}")
    base = parameters["hemodynamics"]["umbilical_resistance_mmHg_s_per_mL"]
    increment = experiment["resistance_increment_mmHg_s_per_mL"]
    final = base + increment
    start = experiment["change_window_start_s"]
    end = experiment["change_window_end_s"]
    if time_s >= end - EPSILON_S:
        return final
    if time_s < start - EPSILON_S:
        return base
    if world == "abrupt_change":
        return final
    if world == "late_change":
        return base
    if world == "overshoot_settle":
        return base + 1.5 * increment
    elapsed = end - start
    sub = _integer(experiment["staged_substeps"], "staged_substeps", 2, 32)
    index = 0
    for k in range(1, sub):
        if time_s >= start + elapsed * k / sub - EPSILON_S:
            index = k
        else:
            break
    return base + increment * (index + 1) / sub


def _schedule_breakpoints(experiment: dict) -> list[float]:
    start = experiment["change_window_start_s"]
    end = experiment["change_window_end_s"]
    elapsed = end - start
    knots = [start, end]
    for index in range(1, experiment["staged_substeps"]):
        knots.append(start + elapsed * index / experiment["staged_substeps"])
    return sorted({knot for knot in knots if 0.0 < knot < experiment["settle_time_s"]})


def _phase_one_grid(parameters: dict, experiment: dict) -> list[float]:
    settle = experiment["settle_time_s"]
    times = output_times(settle, parameters["output_step_s"])
    for knot in _schedule_breakpoints(experiment):
        matched = False
        for idx in range(1, len(times) - 1):
            if abs(knot - times[idx]) <= EPSILON_S:
                times[idx] = knot
                matched = True
                break
        if not matched and not (abs(knot - times[0]) <= EPSILON_S or abs(knot - times[-1]) <= EPSILON_S):
            times.append(knot)
    times.sort()
    return times


def _phase_two_grid(parameters: dict, experiment: dict) -> list[float]:
    settle = experiment["settle_time_s"]
    duration = parameters["duration_s"]
    span = duration - settle
    raw = [settle + offset for offset in output_times(span, parameters["output_step_s"])]
    raw[0] = settle
    raw[-1] = duration
    times = [raw[0]]
    for value in raw[1:-1]:
        if times[-1] < value < duration - EPSILON_S:
            times.append(value)
    if times[-1] >= duration:
        raise InputError("Post-settle phase grid must be strictly increasing")
    times.append(duration)
    return times


def _rk4_step_with_cerebral_do2(
    state: list[float],
    step_s: float,
    parameters: dict,
    *,
    umbilical_resistance_mmHg_s_per_mL: float,
) -> tuple[list[float], float]:
    """Advance state by one RK4 substep and accumulate O(h^4) cerebral DO2 quadrature."""
    ru = umbilical_resistance_mmHg_s_per_mL
    first, d1 = _evaluate(state, parameters, umbilical_resistance_mmHg_s_per_mL=ru)
    second, d2 = _evaluate(
        [v + 0.5 * step_s * r for v, r in zip(state, first)],
        parameters,
        umbilical_resistance_mmHg_s_per_mL=ru,
    )
    third, d3 = _evaluate(
        [v + 0.5 * step_s * r for v, r in zip(state, second)],
        parameters,
        umbilical_resistance_mmHg_s_per_mL=ru,
    )
    fourth, d4 = _evaluate(
        [v + step_s * r for v, r in zip(state, third)],
        parameters,
        umbilical_resistance_mmHg_s_per_mL=ru,
    )
    result = [
        v + step_s * (a + 2.0 * b + 2.0 * c + d) / 6.0
        for v, a, b, c, d in zip(state, first, second, third, fourth)
    ]
    do2_increment = (
        step_s
        * (
            d1["cerebral_do2_mL_per_s"]
            + 2.0 * d2["cerebral_do2_mL_per_s"]
            + 2.0 * d3["cerebral_do2_mL_per_s"]
            + d4["cerebral_do2_mL_per_s"]
        )
        / 6.0
    )
    require_finite(result)
    require_finite([do2_increment])
    return result, do2_increment


def _integrate_phase(
    world: str,
    parameters: dict,
    experiment: dict,
    times: list[float],
    initial_state: list[float],
    phase: str,
    budget_left: int,
    *,
    substeps: int | None = None,
) -> dict:
    if len(times) < 2:
        raise InputError("Handoff integration phase needs at least two grid times")
    count = parameters["substeps"] if substeps is None else _integer(substeps, "substeps override", 1, 256)
    work = (len(times) - 1) * count
    if work > budget_left:
        raise InputError(f"Integration exceeds the {MAX_TOTAL_SUBSTEPS}-substep budget")
    state = list(initial_state)
    initial = list(initial_state)
    # Cumulative ledger columns carry phase-1 history into phase 2, so the raw
    # residual identity is re-based to the phase start and only drift is bounded.
    baseline = _conservation_residuals(initial, initial)
    rows, ledger_rows, do2_increments = [], [], []
    max_residuals = {
        name: 0.0
        for name in (
            "arterial_blood",
            "venous_blood",
            "total_blood",
            "systemic_branch_blood",
            "umbilical_shunt_blood",
            "global_o2",
            "global_co2",
        )
    }

    for index, time in enumerate(times):
        ru_here = schedule_resistance(world, time, parameters, experiment)
        _, details = _evaluate(state, parameters, umbilical_resistance_mmHg_s_per_mL=ru_here)
        residuals = _conservation_residuals(state, initial)
        drift = {name: value - baseline[name] for name, value in residuals.items()}
        _assert_conservation(drift, parameters["tolerances"])
        for name, value in drift.items():
            max_residuals[name] = max(max_residuals[name], abs(value))
        row = _trajectory_row(time, state, details, parameters)
        row["phase"] = phase
        rows.append(row)
        ledger_rows.append(_ledger_row(time, state, drift))
        if index == len(times) - 1:
            break
        substep = (times[index + 1] - time) / count
        for _ in range(count):
            state, do2_inc = _rk4_step_with_cerebral_do2(
                state, substep, parameters, umbilical_resistance_mmHg_s_per_mL=ru_here
            )
            do2_increments.append(do2_inc)
            _evaluate(state, parameters, umbilical_resistance_mmHg_s_per_mL=ru_here)
            residuals = _conservation_residuals(state, initial)
            drift = {name: value - baseline[name] for name, value in residuals.items()}
            _assert_conservation(drift, parameters["tolerances"])
            for name, value in drift.items():
                max_residuals[name] = max(max_residuals[name], abs(value))
    return {
        "rows": rows,
        "ledger_rows": ledger_rows,
        "max_residuals": max_residuals,
        "final_state": state,
        "cumulative_cerebral_do2_mL": math.fsum(do2_increments),
        "work": work,
    }


def _handoff_metrics(
    rows: list[dict],
    ledger_rows: list[dict],
    cumulative_cerebral_do2_mL: float,
) -> dict:
    return {
        "peak_arterial_pressure_mmHg": max(row["arterial_pressure_mmHg"] for row in rows),
        "min_effective_exchange_umbilical_mL_per_s": min(
            row["effective_exchange_umbilical_mL_per_s"] for row in rows
        ),
        "cumulative_cerebral_do2_mL": cumulative_cerebral_do2_mL,
        "cumulative_effective_exchange_blood_mL": ledger_rows[-1][
            "transported_effective_exchange_blood_mL"
        ],
        "max_umbilical_resistance_mmHg_s_per_mL": max(
            row["umbilical_resistance_mmHg_s_per_mL"] for row in rows
        ),
        "settle_arterial_pressure_mmHg": rows[-1]["arterial_pressure_mmHg"],
    }


def _derived_metrics(reference: dict, metrics: dict) -> dict:
    return {
        "peak_pressure_excess_mmHg": metrics["peak_arterial_pressure_mmHg"]
        - reference["peak_arterial_pressure_mmHg"],
        "min_exchange_deficit_mL_per_s": reference["min_effective_exchange_umbilical_mL_per_s"]
        - metrics["min_effective_exchange_umbilical_mL_per_s"],
        "cumulative_cerebral_do2_deficit_mL": reference["cumulative_cerebral_do2_mL"]
        - metrics["cumulative_cerebral_do2_mL"],
    }


def _max_abs_diff(rows_a: list[dict], rows_b: list[dict], channels: tuple[str, ...]) -> float:
    if len(rows_a) != len(rows_b):
        raise InputError("World trajectories must share identical sample counts")
    peak = 0.0
    for row_a, row_b in zip(rows_a, rows_b):
        for channel in channels:
            value_a, value_b = row_a[channel], row_b[channel]
            if value_a is None or value_b is None:
                if value_a is not value_b:
                    raise InputError(f"Nullable channel mismatch on {channel}")
                continue
            delta = abs(value_a - value_b)
            if delta > peak:
                peak = delta
    return peak


def _unpriced_channel_catalog() -> tuple[list[dict], list[dict]]:
    entries = [
        (
            "cerebral_do2_mL_per_s",
            "regional_do2",
            "required",
            "staged_change vs abrupt_change/late_change/overshoot_settle",
            True,
            "Handoff-phase cerebral oxygen delivery integrates the transient pressure/flow path; a settled final umbilical resistance alone cannot recover how much DO2 the change window cost.",
        ),
        (
            "effective_exchange_umbilical_mL_per_s",
            "pre_remixing_exchange",
            "required",
            "staged_change vs abrupt_change/overshoot_settle",
            True,
            "Pre-remixing exchange-path flow captures the handoff dip when the full increment (or 1.5x overshoot) lands before the staged sub-windows; the identical post-settle state hides it.",
        ),
        (
            "arterial_pressure_mmHg",
            "transient",
            "required",
            "staged_change vs abrupt_change/late_change/overshoot_settle",
            True,
            "Peak arterial pressure during the change window exposes the transient load of an abrupt, deferred or overshooting increment even though settle pressure is identical.",
        ),
        (
            "umbilical_o2_mL_per_dL",
            "bulk_boundary",
            "proven_insufficient_alone",
            "none (binary64 identical across all four post-settle worlds)",
            False,
            "Post-remixing circuit return O2 content is bit-identical after settle because every world shares the same seeded state and pinned final resistance.",
        ),
        (
            "pH_surrogate",
            "bulk_boundary",
            "proven_insufficient_alone",
            "none (binary64 identical across all four post-settle worlds)",
            False,
            "Output-only venous PCO2 surrogate is bit-identical after settle and does not retain handoff history.",
        ),
        (
            "oxygenator_o2_mL_per_s",
            "bulk_boundary",
            "proven_insufficient_alone",
            "none (binary64 identical across all four post-settle worlds)",
            False,
            "Net device O2 transfer is bit-identical after settle; the oxygenator sees only the shared final state.",
        ),
        (
            "umbilical_resistance_mmHg_s_per_mL",
            "bulk_boundary",
            "proven_insufficient_alone",
            "none (final value is identical by construction)",
            False,
            "The final R_u is identical across all four worlds by construction, so the settled resistance cannot reveal whether the change was staged, abrupt, late or overshooting.",
        ),
    ]
    json_rows, csv_rows = [], []
    for channel, group, requirement, separator_pair, calibration, rationale in entries:
        unit = DIMENSIONAL_AXIS_UNITS[channel]
        record = {
            "channel": channel,
            "unit": unit,
            "group": group,
            "requirement": requirement,
            "separator_pair": separator_pair,
            "calibration_required": calibration,
            "price": None,
            "procurement_authorized": False,
            "clinical_setpoints": False,
            "rationale": rationale,
        }
        json_rows.append(record)
        csv_rows.append({**record, "price": "null"})
    return json_rows, csv_rows


def ovine_handoff_compatibility(config_path: Path, output: Path) -> dict:
    """Publish a deterministic T39 handoff-compatibility bundle, receipt last."""
    config, raw = read_json(Path(config_path))
    base_ext_config, experiment = _validate(config)
    parameters = ext_validate(base_ext_config)

    probe_state = _initial_state(parameters)
    _, probe_details = _evaluate(
        probe_state,
        parameters,
        umbilical_resistance_mmHg_s_per_mL=parameters["hemodynamics"]["umbilical_resistance_mmHg_s_per_mL"],
    )
    axis_columns = list(_trajectory_row(0.0, probe_state, probe_details, parameters))
    unmapped = [column for column in axis_columns if column not in DIMENSIONAL_AXIS_UNITS]
    if unmapped:
        raise InputError(f"Unmapped dimensional trajectory column(s): {', '.join(unmapped)}")
    if axis_columns != list(DIMENSIONAL_AXIS_UNITS.keys()):
        raise InputError("Trajectory columns must match the declared dimensional axis order")

    handoff_grid = _phase_one_grid(parameters, experiment)
    post_grid = _phase_two_grid(parameters, experiment)
    budget = MAX_TOTAL_SUBSTEPS
    handoff_runs = {}
    for world in WORLD_NAMES:
        handoff_runs[world] = _integrate_phase(
            world,
            parameters,
            experiment,
            handoff_grid,
            _initial_state(parameters),
            "handoff",
            budget,
        )
        budget -= handoff_runs[world]["work"]
        if budget < 0:
            raise InputError(f"Integration exceeds the {MAX_TOTAL_SUBSTEPS}-substep budget")

    seed = copy.deepcopy(handoff_runs[REFERENCE_WORLD]["final_state"])
    for world in WORLD_NAMES:
        handoff_runs[world]["post_settle"] = _integrate_phase(
            world,
            parameters,
            experiment,
            post_grid,
            copy.deepcopy(seed),
            "post_settle",
            budget,
        )
        budget -= handoff_runs[world]["post_settle"]["work"]
        if budget < 0:
            raise InputError(f"Integration exceeds the {MAX_TOTAL_SUBSTEPS}-substep budget")

    runs = {
        world: {
            "rows": handoff_runs[world]["rows"] + handoff_runs[world]["post_settle"]["rows"][1:],
            "handoff_rows": handoff_runs[world]["rows"],
            "post_rows": handoff_runs[world]["post_settle"]["rows"][1:],
            "ledger_rows": handoff_runs[world]["ledger_rows"]
            + handoff_runs[world]["post_settle"]["ledger_rows"][1:],
            "max_residuals": {
                name: max(
                    handoff_runs[world]["max_residuals"][name],
                    handoff_runs[world]["post_settle"]["max_residuals"][name],
                )
                for name in handoff_runs[world]["max_residuals"]
            },
        }
        for world in WORLD_NAMES
    }
    seam_projection = {
        world: {
            name: seed[idx] - handoff_runs[world]["final_state"][idx]
            for idx, name in enumerate(PRIMARY_STATE_NAMES)
        }
        for world in WORLD_NAMES
    }
    metrics = {
        world: _handoff_metrics(
            runs[world]["handoff_rows"],
            handoff_runs[world]["ledger_rows"],
            handoff_runs[world]["cumulative_cerebral_do2_mL"],
        )
        for world in WORLD_NAMES
    }
    reference_metrics = metrics[REFERENCE_WORLD]
    derived = {
        world: _derived_metrics(reference_metrics, metrics[world]) for world in WORLD_NAMES
    }
    tolerance = experiment["compatibility_tolerance"]
    within_tolerance = {
        world: all(derived[world][name] <= tolerance[name] for name in DERIVED_METRIC_NAMES)
        for world in WORLD_NAMES
    }
    violations = {
        world: [name for name in DERIVED_METRIC_NAMES if derived[world][name] > tolerance[name]]
        for world in WORLD_NAMES
    }
    sep_tol = experiment["separation_threshold"]
    separated = {
        world: any(derived[world][name] > sep_tol for name in DERIVED_METRIC_NAMES)
        for world in WORLD_NAMES
    }

    pairwise_rows = []
    for index, world_a in enumerate(WORLD_NAMES):
        for world_b in WORLD_NAMES[index + 1:]:
            handoff_a, handoff_b = runs[world_a]["handoff_rows"], runs[world_b]["handoff_rows"]
            post_a, post_b = runs[world_a]["post_rows"], runs[world_b]["post_rows"]
            d_bulk = _max_abs_diff(handoff_a, handoff_b, BULK_BOUNDARY_CHANNELS)
            d_reg = _max_abs_diff(handoff_a, handoff_b, REGIONAL_DO2_CHANNELS)
            d_pre = _max_abs_diff(handoff_a, handoff_b, PRE_REMIXING_EXCHANGE_CHANNELS)
            d_cer = _max_abs_diff(handoff_a, handoff_b, ("cerebral_do2_mL_per_s",))
            d_ex = _max_abs_diff(handoff_a, handoff_b, ("effective_exchange_umbilical_mL_per_s",))
            d_post = _max_abs_diff(post_a, post_b, BULK_BOUNDARY_CHANNELS)
            pairwise_rows.append({
                "world_a": world_a,
                "world_b": world_b,
                "max_abs_diff_bulk_boundary": d_bulk,
                "max_abs_diff_regional_do2": d_reg,
                "max_abs_diff_pre_remixing_exchange": d_pre,
                "max_abs_diff_cerebral_do2_mL_per_s": d_cer,
                "max_abs_diff_effective_exchange_umbilical_mL_per_s": d_ex,
                "post_settle_bulk_max_abs_diff": d_post,
                "exact_handoff_bulk_identity": d_bulk == 0.0,
                "separated_bulk_only": d_bulk > sep_tol,
                "separated_bulk_plus_regional_do2": d_bulk > sep_tol or d_reg > sep_tol,
                "separated_bulk_plus_pre_remixing": d_bulk > sep_tol or d_pre > sep_tol,
                "separated_combined_regional_and_pre_remixing": d_reg > sep_tol or d_pre > sep_tol,
                "post_settle_exact_binary64_identity": d_post == 0.0,
            })

    final_rows = {world: runs[world]["rows"][-1] for world in WORLD_NAMES}
    final_identical = all(
        final_rows[world] == final_rows[REFERENCE_WORLD] for world in WORLD_NAMES
    )
    post_all_zero = all(row["post_settle_exact_binary64_identity"] for row in pairwise_rows)
    staged_within = within_tolerance[REFERENCE_WORLD]
    non_staged_violate = all(
        bool(violations[world]) for world in WORLD_NAMES if world != REFERENCE_WORLD
    )
    all_separated = all(
        separated[world] for world in WORLD_NAMES if world != REFERENCE_WORLD
    )
    counterexample_verified = bool(
        post_all_zero and final_identical and staged_within and non_staged_violate and all_separated
    )
    qualification_status = (
        QUALIFICATION_STATUS if counterexample_verified else QUALIFICATION_FAILED_STATUS
    )

    exact_witnesses = {
        "post_settle_bulk_pairs_exact_zero": post_all_zero,
        "post_settle_bulk_max_diff": max(
            row["post_settle_bulk_max_abs_diff"] for row in pairwise_rows
        ),
        "final_rows_bit_identical": final_identical,
        "staged_within_tolerance": staged_within,
        "non_staged_worlds_violating_tolerance": [
            world for world in WORLD_NAMES if world != REFERENCE_WORLD and violations[world]
        ],
        "separated_worlds": [
            world for world in WORLD_NAMES if world != REFERENCE_WORLD and separated[world]
        ],
    }

    channels_json, channels_csv = _unpriced_channel_catalog()
    fixed_circuit_vol = parameters["hemodynamics"]["fixed_umbilical_circuit_volume_mL"]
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

    worlds_report = {}
    for world in WORLD_NAMES:
        worlds_report[world] = {
            "resistance_increment_mmHg_s_per_mL": experiment["resistance_increment_mmHg_s_per_mL"],
            "effective_systemic_resistance_mmHg_s_per_mL": effective_systemic_resistance(
                parameters["systemic_branches"]
            ),
            "phase1_schedule": (
                "staged_subwindows" if world == "staged_change"
                else "abrupt_at_start" if world == "abrupt_change"
                else "deferred_to_end" if world == "late_change"
                else "1.5x_then_release_at_end"
            ),
            "n_handoff_samples": len(runs[world]["handoff_rows"]),
            "n_post_settle_samples": len(runs[world]["post_rows"]),
            "handoff_metrics": metrics[world],
            "derived_metrics": derived[world],
            "within_tolerance": within_tolerance[world],
            "tolerance_violations": violations[world],
            "final_umbilical_resistance_mmHg_s_per_mL": final_rows[world][
                "umbilical_resistance_mmHg_s_per_mL"
            ],
            "final_arterial_pressure_mmHg": final_rows[world]["arterial_pressure_mmHg"],
            "event_knots_s": _schedule_breakpoints(experiment),
            "end_to_end_continuous_trajectory": world == REFERENCE_WORLD,
            "phase_seam_projection_delta": seam_projection[world],
            "maximum_absolute_conservation_residuals_mL": runs[world]["max_residuals"],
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
        "n_trajectory_columns": len(axis_columns),
        "trajectory_text_columns": ["phase"],
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "qualification_status": qualification_status,
        "counterexample_verified": counterexample_verified,
        "fixed_umbilical_circuit_volume_mL": fixed_circuit_vol,
        "handoff_experiment": copy.deepcopy(experiment),
        "reference_world": REFERENCE_WORLD,
        "worlds": worlds_report,
        "compatibility": {
            "within_tolerance": within_tolerance,
            "tolerance_violations": violations,
            "separated_from_reference": separated,
            "final_state_identical": final_identical,
            "post_settle_bulk_exact_zero": post_all_zero,
        },
        "exact_binary64_witnesses": exact_witnesses,
        "channel_sets": {
            "bulk_and_circuit_boundary": list(BULK_BOUNDARY_CHANNELS),
            "regional_do2": list(REGIONAL_DO2_CHANNELS),
            "pre_remixing_exchange": list(PRE_REMIXING_EXCHANGE_CHANNELS),
        },
        "pairwise_handoff_separation": pairwise_rows,
        "unpriced_handoff_channels": {
            "total_price": None,
            "price_totals_computed": False,
            "procurement_authorized": False,
            "clinical_setpoints": False,
            "calibration_required": True,
            "mutates_t36_t37_or_t38": False,
            "channels": channels_json,
        },
        "limits": [
            "All dimensional parameters, initial gas contents, resistances, increments and transfer rates are invented for numerical conditioning and structural handoff analysis only.",
            "This fixture does not calibrate ovine physiology, recommend clinical monitoring hardware, authorize procurement, estimate prices, or predict human gestation.",
            "Post-settle exact IEEE 754 binary64 identity holds because every world is continued over [settle_time_s, duration_s] from the same deep-copied staged_change state at the same pinned final resistance; only staged_change is end-to-end continuous across the seam, while counterfactual worlds disclose explicit nonzero phase_seam_projection_delta values across the six primary ODE state variables.",
            "Passing strict verification, exact replay, and offline 3D visualization establishes deterministic software execution only, never scientific validity.",
        ],
    }

    lines = [
        "# Synthetic dimensional ovine support-change handoff compatibility counterexample (T39 / D28)",
        "",
        NOTICE,
        "",
        f"- Species: `{SPECIES}` | Scope: `{SCOPE}`",
        f"- Worlds simulated: `{len(WORLD_NAMES)}` ({', '.join(f'`{w}`' for w in WORLD_NAMES)})",
        f"- Change window (s): `[{experiment['change_window_start_s']:g}, {experiment['change_window_end_s']:g})` | settle (s): `{experiment['settle_time_s']:g}` | increment: `{experiment['resistance_increment_mmHg_s_per_mL']:g} mmHg*s/mL`",
        f"- Post-settle seed world: `{REFERENCE_WORLD}` | Separation threshold: `{sep_tol:g}`",
        f"- Counterexample verified: `{counterexample_verified}` | Post-settle exact binary64 bulk identity: `{post_all_zero}`",
        "",
        "## Handoff metrics (phase 1 only; reference `staged_change`)",
        "",
        "| World | Peak pressure (mmHg) | Min effective exchange (mL/s) | Cumulative cerebral DO2 (mL) | Peak excess (mmHg) | Exchange deficit (mL/s) | DO2 deficit (mL) | Within tolerance | Violations |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | --- |",
    ]
    for world in WORLD_NAMES:
        item = metrics[world]
        calc = derived[world]
        lines.append(
            f"| `{world}` | `{item['peak_arterial_pressure_mmHg']:.6e}` "
            f"| `{item['min_effective_exchange_umbilical_mL_per_s']:.6e}` "
            f"| `{item['cumulative_cerebral_do2_mL']:.6e}` "
            f"| `{calc['peak_pressure_excess_mmHg']:.6e}` "
            f"| `{calc['min_exchange_deficit_mL_per_s']:.6e}` "
            f"| `{calc['cumulative_cerebral_do2_deficit_mL']:.6e}` "
            f"| `{within_tolerance[world]}` "
            f"| {', '.join(violations[world]) or 'none'} |"
        )
    lines.extend([
        "",
        "## Pairwise handoff separation (6 world pairs)",
        "",
        "| World A | World B | Handoff bulk max diff | Regional DO2 max diff | Pre-remixing max diff | Post-settle bulk max diff | Exact post-settle 0.0 |",
        "| --- | --- | ---: | ---: | ---: | ---: | :---: |",
    ])
    for row in pairwise_rows:
        lines.append(
            f"| `{row['world_a']}` | `{row['world_b']}` "
            f"| `{row['max_abs_diff_bulk_boundary']:.6e}` "
            f"| `{row['max_abs_diff_regional_do2']:.6e}` "
            f"| `{row['max_abs_diff_pre_remixing_exchange']:.6e}` "
            f"| `{row['post_settle_bulk_max_abs_diff']:.6e}` "
            f"| `{row['post_settle_exact_binary64_identity']}` |"
        )
    lines.extend([
        "",
        "## Phase-seam projection disclosure (`t = settle_time_s` common seed)",
        "",
        "| World | End-to-end continuous | ΔVa (mL) | ΔVv (mL) | ΔO2_a (mL) | ΔO2_v (mL) | ΔCO2_a (mL) | ΔCO2_v (mL) |",
        "| --- | :---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for world in WORLD_NAMES:
        delta = seam_projection[world]
        lines.append(
            f"| `{world}` | `{world == REFERENCE_WORLD}` "
            f"| `{delta['arterial_volume_mL']:.6e}` "
            f"| `{delta['venous_volume_mL']:.6e}` "
            f"| `{delta['arterial_o2_inventory_mL']:.6e}` "
            f"| `{delta['venous_o2_inventory_mL']:.6e}` "
            f"| `{delta['arterial_co2_inventory_mL']:.6e}` "
            f"| `{delta['venous_co2_inventory_mL']:.6e}` |"
        )
    lines.extend(["", "## Unpriced handoff channel ledger (`price: null`, `procurement_authorized: false`)", ""])
    lines.append("| Channel | Unit | Requirement | Separates |")
    lines.append("| --- | --- | --- | --- |")
    for channel in channels_json:
        lines.append(
            f"| `{channel['channel']}` | `{channel['unit']}` | `{channel['requirement']}` "
            f"| {channel['separator_pair']} |"
        )
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in report["limits"])

    files = {
        "input_config.json": raw,
        **{
            f"trajectory_{world}.csv": csv_bytes(
                [*axis_columns, "phase"], runs[world]["rows"]
            )
            for world in WORLD_NAMES
        },
        "handoff_metrics.csv": csv_bytes(list(HANDOFF_METRIC_COLUMNS), [
            {"world": world, **metrics[world], **derived[world], "within_tolerance": within_tolerance[world]}
            for world in WORLD_NAMES
        ]),
        "pairwise_handoff_separation.csv": csv_bytes(list(PAIRWISE_COLUMNS), pairwise_rows),
        "unpriced_handoff_channels.csv": csv_bytes(list(UNPRICED_CHANNEL_COLUMNS), channels_csv),
        "ovine_handoff_compatibility_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan(RESULT_KIND, files, metadata)
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(Path(output), kind=RESULT_KIND, input_raw=raw, files=files, metadata=metadata)
