"""Dimensionless actuator-alarm confirmation and AR(1) persistence benchmark.

Ports the offline confirmation-window and correlated-meter-noise stress study
into a self-contained, strictly dimensionless standard-library module with zero
archived zip inputs and zero modifications to pinned ``common_cause_fault.py``
or ``fault_benchmark.py``.

At 4x simulated noise on the supplied common-cause fault fixture:
1. Fits the ``separate_actuator`` threshold multipliers directly in-memory via
   ``fault_benchmark._fit_policies`` on disjoint no-fault calibration controls.
2. Evaluates three confirmation rules (``current`` two-sample combined streak,
   ``separate_two`` two-sample separate actuator streak, and ``separate_three``
   three-sample separate actuator streak) across paired no-fault controls and
   three dimensionless actuator-offset durations ``(0.5, 1.0, 3.0)`` under
   stationary Gaussian AR(1) actuator meter noise with lag-one autocorrelation
   ``rho in (0.0, 0.5, 0.9)``.
3. Reports both endpoint-inclusive detection credit and strictly before-end
   confirmation counts alongside paired control false alarms.

Every quantity is artificial and dimensionless. Nothing here carries physical
units, physiological calibration, clinical setpoints, or hardware validation.
"""
from __future__ import annotations

import math
import random
from collections import Counter
from pathlib import Path
from statistics import median

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, read_json
from .common_cause_fault import _fault_run, _validate_experiment
from .exchange import NOTICE
from .fault_benchmark import (
    CALIBRATION_CONTROLS,
    MAX_REPLICATES as FAULT_BENCHMARK_MAX_REPLICATES,
    THRESHOLD_MULTIPLIERS,
    _fit_policies,
    _integration_rate,
    _noise_inputs,
    _scale_thresholds,
    _schedules,
    _score_event,
)
from .numerics import output_times
from .whole_path_twin import SUBSTEP_RATE_TARGET

RESULT_KIND = "dimensionless_alarm_persistence_benchmark"
DEFAULT_REPLICATES = 12
MAX_REPLICATES = 512
MAX_PERSISTENCE_SUBSTEPS = 3_500_000
NOISE_MULTIPLIER = 4
POLICIES = ("current", "separate_two", "separate_three")
CORRELATIONS = (0.0, 0.5, 0.9)
OFFSET_DURATIONS = (0.5, 1.0, 3.0)

CONFIRMATION_RUN_COLUMNS = (
    "replicate",
    "noise_seed",
    "rho",
    "case",
    "offset_duration",
    "start",
    "end",
    "current_alarm",
    "current_outcome",
    "current_delay",
    "current_before_end",
    "separate_two_alarm",
    "separate_two_outcome",
    "separate_two_delay",
    "separate_two_before_end",
    "separate_three_alarm",
    "separate_three_outcome",
    "separate_three_delay",
    "separate_three_before_end",
)

SUMMARY_COLUMNS = (
    "rho",
    "case",
    "offset_duration",
    "rule",
    "runs",
    "false_alarms",
    "endpoint_inclusive_detections",
    "before_end_detections",
    "median_detection_delay",
)

SCORING_NOTE = (
    "Each replicate shares one held-out reshuffled actuator-offset onset and four "
    "disjoint Gaussian noise streams across the paired no-fault control, three "
    "dimensionless offset durations (0.5, 1.0, 3.0), three AR(1) lag-one "
    "correlations (0.0, 0.5, 0.9), and all three confirmation rules. Endpoint-inclusive "
    "detection requires first confirmation inside [start, end] and strictly before any "
    "confirmation in the matched control. Before-end detection further requires "
    "first confirmation strictly before end in dimensionless time. Every quantity is "
    "dimensionless; no physical time units or clinical alarm limits are implied."
)

LIMITS = [
    "All times, thresholds, durations, noise standard deviations, and AR(1) correlations are artificial dimensionless software quantities.",
    "Fitted 4x-noise separate_actuator multipliers reflect the synthetic fixture's no-fault control calibration grid only, not hardware alarm tuning or clinical safety margins.",
    "Pre-fallback first-alarm evaluation relies on identical pre-confirmation trajectories across rules; post-alarm closed-loop dynamics and multi-fault interactions are not modeled here.",
    "Passing strict verification and exact-byte replay establishes deterministic dimensionless software execution only, never biological or clinical validity.",
]


def first_alarms(observations: list[dict]) -> dict[str, float | None]:
    """Return the first dimensionless confirmation time for each alarm rule."""
    alarms: dict[str, float | None] = dict.fromkeys(POLICIES)
    combined_streak = sensor_streak = actuator_streak = 0
    for row in observations:
        sensor = bool(row["disagreement_triggered"] or row["balance_triggered"])
        actuator = bool(row["actuator_triggered"])
        combined_streak = combined_streak + 1 if sensor or actuator else 0
        sensor_streak = sensor_streak + 1 if sensor else 0
        actuator_streak = actuator_streak + 1 if actuator else 0
        confirmations = (
            combined_streak >= 2,
            sensor_streak >= 2 or actuator_streak >= 2,
            sensor_streak >= 2 or actuator_streak >= 3,
        )
        for policy, confirmed in zip(POLICIES, confirmations):
            if confirmed and alarms[policy] is None:
                alarms[policy] = row["dimensionless_time"]
    return alarms


def _finite_number(value, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise InputError(f"{label} must be a finite real number, got {value!r}")
    return float(value)


def meter_noise(innovations: list[float], correlation: float) -> list[float]:
    """Generate a stationary Gaussian AR(1) stream preserving marginal variance."""
    if not innovations:
        raise InputError("AR(1) meter noise requires at least one innovation sample")
    if isinstance(correlation, bool) or not isinstance(correlation, (int, float)):
        raise InputError("AR(1) correlation must be a finite float in [0.0, 1.0)")
    if not math.isfinite(correlation) or not 0.0 <= correlation < 1.0:
        raise InputError(f"AR(1) correlation must lie in [0.0, 1.0), got {correlation}")
    clean = [_finite_number(item, "AR(1) innovation") for item in innovations]
    values = [clean[0]]
    scale = math.sqrt(1.0 - correlation * correlation)
    for innovation in clean[1:]:
        values.append(correlation * values[-1] + scale * innovation)
    return values


def measure_alarms(
    observations: list[dict],
    noise: list[float],
    threshold: float,
) -> dict[str, float | None]:
    """Overlay dimensionless AR(1) actuator meter noise and score first confirmations."""
    if len(observations) != len(noise):
        raise InputError("AR(1) meter noise length must match observation count")
    limit = _finite_number(threshold, "actuator threshold")
    if limit < 0.0:
        raise InputError(f"actuator threshold must be nonnegative, got {threshold!r}")
    records = []
    for row, raw_error in zip(observations, noise):
        error = _finite_number(raw_error, "AR(1) meter noise sample")
        metered = row["delivered_supplement"] + error
        residual = abs(metered - row["commanded_supplement"])
        records.append({**row, "actuator_triggered": residual > limit})
    return first_alarms(records)


def _summarize_persistence(rows: list[dict]) -> list[dict]:
    groups: dict[tuple[float, str, float | None, str], dict] = {}
    for row in rows:
        rho = row["rho"]
        case = row["case"]
        duration = row["offset_duration"]
        for rule in POLICIES:
            key = (rho, case, duration, rule)
            bucket = groups.setdefault(
                key,
                {"counts": Counter(), "delays": []},
            )
            bucket["counts"]["runs"] += 1
            outcome = row[f"{rule}_outcome"]
            if outcome == "false_alarm":
                bucket["counts"]["false_alarms"] += 1
            if outcome == "detected":
                bucket["counts"]["endpoint_inclusive"] += 1
                if row[f"{rule}_before_end"]:
                    bucket["counts"]["before_end"] += 1
                delay = row[f"{rule}_delay"]
                if delay is not None:
                    bucket["delays"].append(delay)

    summary = []
    sort_order = {rule: idx for idx, rule in enumerate(POLICIES)}
    for (rho, case, duration, rule), bucket in sorted(
        groups.items(),
        key=lambda item: (
            item[0][0],
            0 if item[0][1] == "control" else 1,
            -1.0 if item[0][2] is None else item[0][2],
            sort_order[item[0][3]],
        ),
    ):
        counts = bucket["counts"]
        delays = bucket["delays"]
        summary.append({
            "rho": rho,
            "case": case,
            "offset_duration": duration,
            "rule": rule,
            "runs": counts["runs"],
            "false_alarms": counts["false_alarms"] if case == "control" else None,
            "endpoint_inclusive_detections": counts["endpoint_inclusive"] if case == "offset" else None,
            "before_end_detections": counts["before_end"] if case == "offset" else None,
            "median_detection_delay": median(delays) if case == "offset" and delays else None,
        })
    return summary


def _markdown_report(report: dict) -> bytes:
    fit = report["fitted_policy"]
    lines = [
        "# Dimensionless actuator-alarm confirmation and AR(1) persistence benchmark",
        "",
        NOTICE,
        "",
        report["scoring"],
        "",
        "## In-memory 4x-noise separate-actuator threshold fit",
        "",
        f"- Fitted policy: `{fit['threshold_policy']}` on `balance_augmented_freeze` (`{fit['calibration_controls']}` disjoint no-fault controls starting at seed `{fit['calibration_seed_start']}`)",
        f"- Threshold multipliers: `sensor={fit['sensor_threshold_multiplier']}x`, `actuator={fit['actuator_threshold_multiplier']}x` (`calibration_target_met={fit['calibration_target_met']}`)",
        f"- Effective thresholds (dimensionless): disagreement `{fit['disagreement_threshold']:g}`, balance `{fit['balance_threshold']:g}`, actuator `{fit['actuator_threshold']:g}`",
        f"- Noise standard deviations at `4x` (dimensionless): sensor `{report['sensor_noise_sd']:g}`, actuator meter `{report['actuator_noise_sd']:g}`",
        f"- Replicates: `{report['replicates']}` (evaluation seeds starting at `{report['evaluation_seed_start']}`; `{report['calibration_runs']}` calibration + `{report['evaluation_runs']}` evaluation = `{report['simulation_runs']}` ODE runs)",
        "",
        "## Control false alarms by AR(1) lag-one correlation",
        "",
        "| AR(1) rho | Current (2-sample combined) | Separate 2-sample actuator | Separate 3-sample actuator |",
        "| ---: | ---: | ---: | ---: |",
    ]
    for rho_str, counts in report["control_false_alarms_by_rho"].items():
        n = report["replicates"]
        lines.append(
            f"| `{rho_str}` | `{counts['current']}/{n}` | `{counts['separate_two']}/{n}` | `{counts['separate_three']}/{n}` |"
        )
    lines.extend([
        "",
        "## Actuator-offset detections: before-end (endpoint-inclusive)",
        "",
        "| AR(1) rho | Offset duration (dimensionless units) | Current | Separate 2-sample | Separate 3-sample |",
        "| ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in report["offset_detections_by_rho_and_duration"]:
        lines.append(
            f"| `{row['rho']}` | `{row['offset_duration']}` "
            f"| `{row['current']['before_end']} ({row['current']['endpoint_inclusive']})` "
            f"| `{row['separate_two']['before_end']} ({row['separate_two']['endpoint_inclusive']})` "
            f"| `{row['separate_three']['before_end']} ({row['separate_three']['endpoint_inclusive']})` |"
        )
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {limit}" for limit in report["limits"])
    return ("\n".join(lines) + "\n").encode("utf-8")


def benchmark_alarm_persistence(
    config_path: Path,
    output: Path,
    *,
    replicates: int = DEFAULT_REPLICATES,
) -> dict:
    """Run the strictly dimensionless 4x-noise alarm confirmation & AR(1) persistence benchmark."""
    if type(replicates) is not int or not 1 <= replicates <= MAX_REPLICATES:
        raise InputError(f"replicates must be an integer in [1, {MAX_REPLICATES}]")

    config, raw = read_json(Path(config_path))
    parsed, experiment, templates = _validate_experiment(config)
    (
        duration,
        step,
        boundaries,
        growth,
        scaling,
        bulk,
        internal,
        control,
        reserve,
        outages,
        cadence,
        noise_sd,
        seed,
        monitor_faults,
        variants,
        _,
    ) = parsed

    if "synthetic" not in variants:
        raise InputError("The alarm persistence benchmark requires the synthetic variant")
    if experiment["confirmation_samples"] != 2:
        raise InputError("The alarm persistence benchmark requires base confirmation_samples == 2")
    offset_template = next((t for t in templates if t["kind"] == "actuator_offset"), None)
    if offset_template is None:
        raise InputError("The alarm persistence benchmark requires an actuator_offset fault template")

    times = output_times(duration, step)
    for width in OFFSET_DURATIONS:
        steps_float = width / step
        if steps_float < 1.0 - 1e-9 or abs(steps_float - round(steps_float)) > 1e-9:
            raise InputError(
                f"Offset duration {width} must be a positive integer multiple of output_step {step}"
            )

    variant = variants["synthetic"]
    grid = (duration, step, boundaries)
    n_calibration = CALIBRATION_CONTROLS * len(THRESHOLD_MULTIPLIERS) * 2
    n_evaluation = replicates * (1 + len(OFFSET_DURATIONS))
    n_runs = n_calibration + n_evaluation
    rate = _integration_rate(variant, bulk, internal, control, reserve)
    per_run = (len(times) - 1) * (1 + math.ceil(step * rate / SUBSTEP_RATE_TARGET)) + 3 * len(outages)
    if n_runs * per_run > MAX_PERSISTENCE_SUBSTEPS:
        raise InputError(
            f"Alarm persistence benchmark exceeds the {MAX_PERSISTENCE_SUBSTEPS}-substep work budget"
        )

    # Validate held-out onset schedule before running ODE integrations so invalid
    # grids fail closed cleanly without performing unnecessary simulation work.
    schedule_templates = [
        (
            {**t, "end": t["start"] + max(t["end"] - t["start"], max(OFFSET_DURATIONS))}
            if t["kind"] == "actuator_offset"
            else t
        )
        for t in templates
    ]
    schedules = _schedules(schedule_templates, times, step, f"meter-persistence/{seed}", replicates)
    max_width = max(OFFSET_DURATIONS)
    for events in schedules:
        onset = next(e for e in events if e["kind"] == "actuator_offset")["start"]
        if onset + max_width > times[-1] + 1e-9:
            raise InputError("Scheduled actuator_offset window exceeds dimensionless_time duration")

    # Reserve disjoint 4-stream blocks beyond the fixture, fault_benchmark
    # calibration/evaluation blocks, and the confirmation block.
    first_seed = max(abs(seed + offset) for offset in range(4)) + 1
    calibration_start = first_seed + 4 * FAULT_BENCHMARK_MAX_REPLICATES
    evaluation_start = (
        calibration_start
        + 4 * CALIBRATION_CONTROLS
        + 4 * (2 * FAULT_BENCHMARK_MAX_REPLICATES + MAX_REPLICATES)
    )

    sensor_sd = noise_sd * NOISE_MULTIPLIER
    meter_sd = experiment["actuator_noise_sd"] * NOISE_MULTIPLIER
    common = (growth, scaling, bulk, internal, control, reserve, outages, cadence, sensor_sd)

    # Step 1: Fit 4x-noise separate_actuator multipliers in-memory on 12 disjoint controls.
    scaled_for_fit = {**experiment, "actuator_noise_sd": meter_sd}
    calibration_inputs = _noise_inputs(common, monitor_faults, calibration_start, CALIBRATION_CONTROLS)
    fitted_policies, _ = _fit_policies(
        variant,
        grid,
        "balance_augmented_freeze",
        scaled_for_fit,
        calibration_inputs,
        NOISE_MULTIPLIER,
        compare_actuator=True,
    )
    separate_policy = next(
        p for p in fitted_policies if p["threshold_policy"] == "separate_actuator"
    )
    eval_settings = _scale_thresholds({**experiment, "actuator_noise_sd": 0.0}, separate_policy)
    actuator_threshold = eval_settings["actuator_threshold"]

    def _simulate_trace(run_seed: int, event: dict | None) -> list[dict]:
        # Pre-fallback observations depend only on samples before a rule confirms,
        # so single_sensor exposes the common pre-confirmation trajectory for all rules.
        _, observations = _fault_run(
            "synthetic",
            variant,
            (*common, run_seed, monitor_faults),
            duration,
            step,
            boundaries,
            "single_sensor",
            eval_settings,
            [] if event is None else [event],
        )
        return observations

    # Step 2: Run paired no-fault controls and three dimensionless offset durations
    # across AR(1) lag-one correlations (0.0, 0.5, 0.9).
    width_steps = {width: round(width / step) for width in OFFSET_DURATIONS}
    run_rows: list[dict] = []
    for index, events in enumerate(schedules):
        replicate = index + 1
        run_seed = evaluation_start + 4 * index
        original_offset = next(e for e in events if e["kind"] == "actuator_offset")
        onset = original_offset["start"]
        onset_idx = round(onset / step)
        case_specs: list[tuple[float | None, dict | None]] = [(None, None)]
        for width in OFFSET_DURATIONS:
            end_idx = onset_idx + width_steps[width]
            if end_idx >= len(times):
                raise InputError("Scheduled actuator_offset window exceeds dimensionless_time grid")
            case_specs.append((width, {**original_offset, "end": times[end_idx]}))
        traces = [_simulate_trace(run_seed, event) for _, event in case_specs]
        rng = random.Random(run_seed + 3)
        innovations = [rng.gauss(0.0, meter_sd) for _ in times]

        for rho in CORRELATIONS:
            noise = meter_noise(innovations, rho)
            control_alarms = measure_alarms(traces[0], noise, actuator_threshold)
            for (width, event), observations in zip(case_specs, traces):
                is_control = event is None
                record: dict = {
                    "replicate": replicate,
                    "noise_seed": run_seed,
                    "rho": rho,
                    "case": "control" if is_control else "offset",
                    "offset_duration": None if is_control else width,
                    "start": None if is_control else onset,
                    "end": None if is_control else event["end"],
                }
                alarms = (
                    control_alarms
                    if is_control
                    else measure_alarms(observations, noise, actuator_threshold)
                )
                for rule in POLICIES:
                    alarm = alarms[rule]
                    if is_control:
                        outcome = "quiet" if alarm is None else "false_alarm"
                        delay = None
                        before_end = None
                    else:
                        outcome, delay = _score_event(alarm, control_alarms[rule], onset, event["end"])
                        before_end = outcome == "detected" and alarm is not None and alarm < event["end"]
                    record[f"{rule}_alarm"] = alarm
                    record[f"{rule}_outcome"] = outcome
                    record[f"{rule}_delay"] = delay
                    record[f"{rule}_before_end"] = before_end
                run_rows.append(record)

    summary_rows = _summarize_persistence(run_rows)

    control_false_alarms_by_rho = {}
    for rho in CORRELATIONS:
        rho_key = f"{rho:g}"
        control_false_alarms_by_rho[rho_key] = {
            rule: next(
                row["false_alarms"]
                for row in summary_rows
                if row["rho"] == rho and row["case"] == "control" and row["rule"] == rule
            )
            for rule in POLICIES
        }

    offset_detections_by_rho_and_duration = []
    for rho in CORRELATIONS:
        for width in OFFSET_DURATIONS:
            entry: dict = {"rho": rho, "offset_duration": width}
            for rule in POLICIES:
                match = next(
                    row
                    for row in summary_rows
                    if row["rho"] == rho
                    and row["case"] == "offset"
                    and row["offset_duration"] == width
                    and row["rule"] == rule
                )
                entry[rule] = {
                    "endpoint_inclusive": match["endpoint_inclusive_detections"],
                    "before_end": match["before_end_detections"],
                    "median_detection_delay": match["median_detection_delay"],
                }
            offset_detections_by_rho_and_duration.append(entry)

    metadata = {
        "replicates": replicates,
        "variant": "synthetic",
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
    }
    persistence_plan = {
        "schema_version": 1,
        "replicates": replicates,
    }
    report = {
        "schema_version": 1,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        **metadata,
        "noise_multiplier": NOISE_MULTIPLIER,
        "sensor_noise_sd": sensor_sd,
        "actuator_noise_sd": meter_sd,
        "correlations": list(CORRELATIONS),
        "offset_durations": list(OFFSET_DURATIONS),
        "policies": list(POLICIES),
        "fitted_policy": {
            "threshold_policy": separate_policy["threshold_policy"],
            "sensor_threshold_multiplier": separate_policy["sensor_threshold_multiplier"],
            "actuator_threshold_multiplier": separate_policy["actuator_threshold_multiplier"],
            "calibration_target_met": separate_policy["calibration_target_met"],
            "disagreement_threshold": eval_settings["disagreement_threshold"],
            "balance_threshold": eval_settings["balance_threshold"],
            "actuator_threshold": actuator_threshold,
            "calibration_controls": CALIBRATION_CONTROLS,
            "calibration_seed_start": calibration_start,
        },
        "evaluation_seed_start": evaluation_start,
        "calibration_runs": n_calibration,
        "evaluation_runs": n_evaluation,
        "simulation_runs": n_runs,
        "scoring": SCORING_NOTE,
        "control_false_alarms_by_rho": control_false_alarms_by_rho,
        "offset_detections_by_rho_and_duration": offset_detections_by_rho_and_duration,
        "summary_rows": summary_rows,
        "limits": LIMITS,
    }

    files = {
        "source_config.json": raw,
        "persistence_plan.json": json_bytes(persistence_plan),
        "confirmation_runs.csv": csv_bytes(list(CONFIRMATION_RUN_COLUMNS), run_rows),
        "persistence_summary.csv": csv_bytes(list(SUMMARY_COLUMNS), summary_rows),
        "alarm_persistence_report.json": json_bytes(report),
        "REPORT.md": _markdown_report(report),
    }
    return publish_bundle(
        Path(output),
        kind=RESULT_KIND,
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
