"""Stage-gated developmental-cue and tissue-use divergence counterexample (T33).

T24 established three channels that separate the interface variants in the
whole-path mechanical twin: chamber-wall strain, internal deep receipt rate and
scalar progression. T33 tests a distinct U04 / T18 failure mode: stage-gated
environmental/signaling cue mistiming (heterochrony) versus intrinsic
tissue-use impairment in a downstream lineage maturation branch.

Across three worlds on every unmodified T21/T23 interface variant:
- matched_baseline: aligned cue inside the competence window, intact tissue use.
- cue_mistimed: exact same total integrated cue dose, spread beyond the
  competence window at reduced amplitude (fraction f inside the window),
  intact tissue use.
- tissue_use_impaired: exact same time-resolved cue trajectory as
  matched_baseline, with impaired tissue-use conversion efficiency f.

Because the maturation observer is one-way coupled to the unmodified T23 twin,
all T21 boundary fluidics, T23 wall channels and T24 scalar progression series
are bit-for-bit identical across all three worlds, and total cumulative cue
dose is exactly conserved. A time-resolved cue sensor alone misses intrinsic
tissue-use impairment; an independent maturation readout alone cannot separate
cue mistiming from tissue-use impairment (their maturation series are bit-for-
bit identical); only paired time-resolved cue and independent maturation
observation separates all three worlds.

Every value is an invented dimensionless software quantity. No parameter
represents physiology, developmental days, oxygen tension, a device setpoint
or a biological measurement.
"""
from __future__ import annotations

import math
from pathlib import Path

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, read_json, sha256
from .exchange import NOTICE, fields, number
from .mechanical_twin import (
    FLUIDIC_COLUMNS,
    _coupled_variant_run,
    _validate as _validate_mechanical,
)
from .numerics import require_finite
from .whole_path_twin import MAX_TOTAL_SUBSTEPS, SUBSTEP_RATE_TARGET, _variant_run

RESULT_KIND = "dimensionless_cue_divergence"
WORLDS = ("matched_baseline", "cue_mistimed", "tissue_use_impaired")
WORLD_PAIRS = (
    ("matched_baseline", "cue_mistimed"),
    ("matched_baseline", "tissue_use_impaired"),
    ("cue_mistimed", "tissue_use_impaired"),
)
T23_LOCAL_COLUMNS = (
    "dimensionless_time", "size", "capacity_margin", "request_fraction",
    "served_fraction", "delivered_flux", "bulk_stock", "deep_receipt_rate",
    "cumulative_unserved", "progression", "reserve", "supplement",
    "controller_reading", "wall_load", "wall_stiffness", "wall_strain",
    "wall_safety_margin", "wall_damage",
)
T24_CHANNELS = ("wall_strain", "deep_receipt_rate", "progression")
TRAJECTORY_COLUMNS = T23_LOCAL_COLUMNS + (
    "competence_gate", "cue_level", "cumulative_cue_dose",
    "tissue_use_efficiency", "lineage_maturation", "maturation_shortfall",
)
SUMMARY_COLUMNS = (
    "variant", "world", "ground_truth_mechanism", "pulse_start", "pulse_end",
    "pulse_amplitude", "tissue_use_efficiency", "terminal_cumulative_cue_dose",
    "terminal_progression", "terminal_wall_strain", "terminal_lineage_maturation",
    "terminal_maturation_shortfall", "relative_maturation_fraction",
)
T23_CONFIG_KEYS = (
    "schema_version", "fixture_notice", "dimensionless_time", "interval_boundaries",
    "growth", "scaling", "bulk", "internal", "control", "reserve", "outages",
    "monitor", "variants", "analysis", "wall",
)
MECHANISM_LABELS = {
    "matched_baseline": "aligned_cue_intact_use",
    "cue_mistimed": "stage_gated_cue_mistiming",
    "tissue_use_impaired": "intrinsic_tissue_use_impairment",
}


def _on_grid(value: float, step: float, label: str) -> float:
    scaled = value / step
    nearest = round(scaled)
    if abs(scaled - nearest) > 1e-9:
        raise InputError(f"{label} must fall on the output_step grid")
    return nearest * step


def _validate(config):
    """Validate through the unmodified T23 mechanical-twin contract plus cue_experiment."""
    if not isinstance(config, dict):
        raise InputError("config must be a JSON object")
    fields(config, T23_CONFIG_KEYS + ("cue_experiment",), "config")
    mechanical_config = {key: value for key, value in config.items() if key != "cue_experiment"}
    fluidic, wall, couplings = _validate_mechanical(mechanical_config)
    duration, step = fluidic[:2]

    raw_cue = config["cue_experiment"]
    fields(
        raw_cue,
        ("competence_window", "cue_amplitude", "mistimed_overlap_fraction",
         "maturation_rate", "maturation_decay", "separation_tolerance"),
        "cue_experiment",
    )
    raw_window = raw_cue["competence_window"]
    fields(raw_window, ("start", "end"), "competence_window")
    win_start = _on_grid(
        number(raw_window["start"], "competence_window start", 0.0, duration),
        step, "competence_window start",
    )
    win_end = _on_grid(
        number(raw_window["end"], "competence_window end", 0.0, duration),
        step, "competence_window end",
    )
    if not (0.0 <= win_start < win_end < duration):
        raise InputError("competence_window must satisfy 0 <= start < end < duration")

    cue_amplitude = number(raw_cue["cue_amplitude"], "cue_amplitude", 1e-6, 100.0)
    overlap = number(
        raw_cue["mistimed_overlap_fraction"], "mistimed_overlap_fraction", 1e-3, 1.0 - 1e-6,
    )
    window_width = win_end - win_start
    raw_mistimed_end = win_start + window_width / overlap
    if raw_mistimed_end > duration + 1e-9:
        raise InputError(
            "cue_mistimed widened pulse exceeds simulation duration; "
            "increase duration or mistimed_overlap_fraction"
        )
    mistimed_end = _on_grid(raw_mistimed_end, step, "cue_mistimed pulse end")
    if mistimed_end > duration + 1e-12:
        raise InputError("cue_mistimed pulse end exceeds duration")
    if abs(window_width / (mistimed_end - win_start) - overlap) > 1e-9:
        raise InputError("mistimed_overlap_fraction must divide competence window onto the output grid")

    maturation_rate = number(raw_cue["maturation_rate"], "maturation_rate", 1e-6, 100.0)
    maturation_decay = number(raw_cue["maturation_decay"], "maturation_decay", 0.0, 100.0)
    separation_tolerance = number(
        raw_cue["separation_tolerance"], "separation_tolerance", 1e-12, 1.0,
    )
    cue_experiment = {
        "window_start": win_start,
        "window_end": win_end,
        "window_width": window_width,
        "mistimed_end": mistimed_end,
        "cue_amplitude": cue_amplitude,
        "mistimed_overlap_fraction": overlap,
        "expected_total_cue_dose": cue_amplitude * window_width,
        "maturation_rate": maturation_rate,
        "maturation_decay": maturation_decay,
        "separation_tolerance": separation_tolerance,
    }
    return fluidic, wall, couplings, cue_experiment


def _maturation_substeps(step: float, cue_experiment: dict) -> int:
    rate = max(cue_experiment["maturation_decay"], cue_experiment["maturation_rate"], 1.0)
    return max(1, math.ceil(step * rate / SUBSTEP_RATE_TARGET))


def _check_work_budget(fluidic, wall, cue_experiment):
    duration, step, _boundaries, growth, _scaling, bulk, internal, control = fluidic[:8]
    variants = fluidic[14]
    max_serve = max(variant["serve_rate"] for variant in variants.values())
    fluidic_rate = max(bulk["washout"] + bulk["transfer"], internal["use"],
                       internal["repair"], control["gain"], max_serve, 1e-6)
    fluidic_steps = duration * fluidic_rate / SUBSTEP_RATE_TARGET
    wall_rate = (wall["stiffness_coefficient"]
                 * (1.0 + growth["linear_rate"] * duration) ** wall["stiffness_exponent"]
                 / wall["viscosity"])
    wall_steps = duration * wall_rate / SUBSTEP_RATE_TARGET
    n_intervals = round(duration / step)
    maturation_steps = len(variants) * len(WORLDS) * n_intervals * _maturation_substeps(
        step, cue_experiment,
    )
    if max(fluidic_steps, wall_steps, maturation_steps) > MAX_TOTAL_SUBSTEPS:
        raise InputError(f"Integration exceeds the {MAX_TOTAL_SUBSTEPS}-substep budget")


def analytic_constant_receipt_maturation(
    time: float,
    window_start: float,
    window_end: float,
    cue_amplitude: float,
    efficiency: float,
    maturation_rate: float,
    maturation_decay: float,
    receipt_ratio: float,
) -> float:
    """Closed-form solution of dM/dt = k*eta*g(t)*c(t)*u0 - lambda*M for constant u0."""
    if time <= window_start:
        return 0.0
    drive = maturation_rate * (efficiency * cue_amplitude) * receipt_ratio
    active_end = min(time, window_end)
    elapsed_in_window = active_end - window_start
    if maturation_decay == 0.0:
        maturation = drive * elapsed_in_window
    else:
        maturation = (drive / maturation_decay) * (
            1.0 - math.exp(-maturation_decay * elapsed_in_window)
        )
    if time > window_end and maturation_decay > 0.0:
        maturation *= math.exp(-maturation_decay * (time - window_end))
    return maturation


def _world_parameters(world: str, cue_experiment: dict) -> tuple[float, float, float, float]:
    win_start = cue_experiment["window_start"]
    win_end = cue_experiment["window_end"]
    amp = cue_experiment["cue_amplitude"]
    overlap = cue_experiment["mistimed_overlap_fraction"]
    if world == "matched_baseline":
        return win_start, win_end, amp, 1.0
    if world == "cue_mistimed":
        return win_start, cue_experiment["mistimed_end"], overlap * amp, 1.0
    if world == "tissue_use_impaired":
        return win_start, win_end, amp, overlap
    raise InputError(f"Unknown world {world!r}")


def _integrate_maturation(
    times: list[float],
    receipt_ratios: list[float],
    world: str,
    cue_experiment: dict,
    substeps_per_step: int | None = None,
) -> list[dict]:
    """Advance the one-way stage-gated maturation observer over the twin output grid."""
    win_start = cue_experiment["window_start"]
    win_end = cue_experiment["window_end"]
    k_mat = cue_experiment["maturation_rate"]
    decay = cue_experiment["maturation_decay"]
    pulse_start, pulse_end, pulse_amp, eta_use = _world_parameters(world, cue_experiment)
    step = times[1] - times[0]
    substeps = (substeps_per_step if substeps_per_step is not None
                else _maturation_substeps(step, cue_experiment))

    maturation = 0.0
    results = []
    for index, time in enumerate(times):
        gate = 1.0 if win_start <= time < win_end else 0.0
        cue_level = pulse_amp if pulse_start <= time < pulse_end else 0.0
        cumulative_dose = pulse_amp * max(0.0, min(time, pulse_end) - pulse_start)
        results.append({
            "dimensionless_time": time,
            "competence_gate": gate,
            "cue_level": cue_level,
            "cumulative_cue_dose": cumulative_dose,
            "tissue_use_efficiency": eta_use,
            "lineage_maturation": maturation,
        })
        if index + 1 == len(times):
            break
        span = times[index + 1] - time
        u0 = receipt_ratios[index]
        u1 = receipt_ratios[index + 1]
        # Discontinuities lie strictly on grid points, so gate and cue_level
        # evaluated at the left endpoint are exact constants on [t_k, t_{k+1}).
        effective_drive = k_mat * gate * (eta_use * cue_level)
        dt = span / substeps
        for sub in range(substeps):
            s0 = sub / substeps
            s_mid = (sub + 0.5) / substeps
            s1 = (sub + 1) / substeps
            u_start = u0 + s0 * (u1 - u0)
            u_mid = u0 + s_mid * (u1 - u0)
            u_end = u0 + s1 * (u1 - u0)
            k1 = effective_drive * u_start - decay * maturation
            k2 = effective_drive * u_mid - decay * (maturation + 0.5 * dt * k1)
            k3 = effective_drive * u_mid - decay * (maturation + 0.5 * dt * k2)
            k4 = effective_drive * u_end - decay * (maturation + dt * k3)
            maturation += (dt / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
            require_finite((maturation,))
    return results


def _max_abs_diff(rows_a: list[dict], rows_b: list[dict], column: str) -> float:
    return max(abs(a[column] - b[column]) for a, b in zip(rows_a, rows_b))


def _pairwise_separation(by_world: dict[str, list[dict]], columns: tuple[str, ...], tol: float) -> dict:
    pairs = {}
    for first, second in WORLD_PAIRS:
        max_diff = max(_max_abs_diff(by_world[first], by_world[second], col) for col in columns)
        pairs[f"{first}__vs__{second}"] = {
            "max_abs_diff": max_diff,
            "separates": max_diff > tol,
        }
    return {
        "pairs": pairs,
        "separated_pair_count": sum(1 for item in pairs.values() if item["separates"]),
        "total_pair_count": len(WORLD_PAIRS),
        "separates_all_pairs": all(item["separates"] for item in pairs.values()),
        "separates_any_pair": any(item["separates"] for item in pairs.values()),
    }


def _measurement_addendum(step: float) -> dict:
    return {
        "schema_version": 1,
        "scope": "operational developmental-cue and tissue-use observability addendum alongside T24/T25",
        "mutates_t24_t25_architecture_discrimination_spec": False,
        "calibration_required": True,
        "calibration_requirements": [
            "Calibrate time-resolved environmental/signaling cue channels on a clock synchronized to developmental stage.",
            "Calibrate an independent same-unit organ/lineage maturation readout separate from bulk transfer, wall strain and scalar somatic progression.",
            "Verify empirically that cumulative cue dosing and scalar progression cannot substitute for paired cue-timing and lineage-maturation measurements.",
        ],
        "canonical_dimensionless_sampling_cadence": step,
        "channels": [
            {
                "channel": "cue_level",
                "requirement": "required",
                "role": "time-resolved stage-indexed environmental or signaling cue channel",
                "separates_mistimed_from_aligned": True,
                "separates_all_three_worlds_alone": False,
                "price": None,
            },
            {
                "channel": "lineage_maturation",
                "requirement": "required",
                "role": "independent same-unit organ/lineage maturation readout separate from bulk delivery and scalar progression",
                "separates_impaired_from_baseline": True,
                "separates_all_three_worlds_alone": False,
                "price": None,
            },
            {
                "channel": "cumulative_cue_dose",
                "requirement": "insufficient",
                "role": "lumped total integrated cue dose over the full support interval",
                "separates_any_world_pair": False,
                "price": None,
            },
            {
                "channel": "t24_scalar_channels_only",
                "requirement": "insufficient",
                "role": "T24 wall_strain, deep_receipt_rate and scalar progression without cue-timing or lineage-maturation channels",
                "separates_any_world_pair": False,
                "price": None,
            },
        ],
        "total_price": None,
        "procurement_authorized": False,
        "biological_validation_claim": False,
    }


def cue_divergence(config_path: Path, output: Path) -> dict:
    """Publish the T33 stage-gated cue-timing and tissue-use divergence bundle."""
    config, raw = read_json(config_path)
    fluidic, wall, couplings, cue_experiment = _validate(config)
    (duration, step, boundaries, growth, scaling, bulk, internal, control,
     reserve, outages, cadence, noise_sd, seed, monitor_faults, base_variants, _analysis) = fluidic
    shared = (growth, scaling, bulk, internal, control, reserve, outages,
              cadence, noise_sd, seed, monitor_faults)
    variants = {name: dict(base_variants[name], wall_coupling=couplings[name])
                for name in base_variants}
    _check_work_budget(fluidic, wall, cue_experiment)

    tol = cue_experiment["separation_tolerance"]
    overlap = cue_experiment["mistimed_overlap_fraction"]
    expected_dose = cue_experiment["expected_total_cue_dose"]
    files = {"source_config.json": raw}
    summary_rows = []
    variant_reports = []
    all_checks = True

    for name in sorted(variants):
        canonical = _variant_run(name, base_variants[name], shared, duration, step, boundaries)[0]
        coupled = _coupled_variant_run(name, variants[name], shared, duration, step, boundaries, wall)[0]
        if any(row[col] != ref[col] for row, ref in zip(coupled, canonical) for col in FLUIDIC_COLUMNS):
            raise InputError("Coupled wall run changed T21 canonical fluidic trajectory")

        times = [row["dimensionless_time"] for row in coupled]
        receipt_ratios = [
            min(1.0, row["deep_receipt_rate"] / (scaling["demand_coefficient"] * row["size"]))
            for row in coupled
        ]
        world_obs = {
            world: _integrate_maturation(times, receipt_ratios, world, cue_experiment)
            for world in WORLDS
        }
        baseline_maturation = [item["lineage_maturation"] for item in world_obs["matched_baseline"]]

        world_trajectories = {}
        t23_hashes = {}
        for world in WORLDS:
            rows = []
            for base_row, obs_row, base_m in zip(coupled, world_obs[world], baseline_maturation):
                merged = {col: base_row[col] for col in T23_LOCAL_COLUMNS}
                merged["competence_gate"] = obs_row["competence_gate"]
                merged["cue_level"] = obs_row["cue_level"]
                merged["cumulative_cue_dose"] = obs_row["cumulative_cue_dose"]
                merged["tissue_use_efficiency"] = obs_row["tissue_use_efficiency"]
                merged["lineage_maturation"] = obs_row["lineage_maturation"]
                merged["maturation_shortfall"] = base_m - obs_row["lineage_maturation"]
                rows.append(merged)
            world_trajectories[world] = rows
            t23_csv = csv_bytes(
                list(T23_LOCAL_COLUMNS),
                [{col: row[col] for col in T23_LOCAL_COLUMNS} for row in rows],
            )
            t23_hashes[world] = sha256(t23_csv)
            files[f"trajectory_{world}_{name}.csv"] = csv_bytes(list(TRAJECTORY_COLUMNS), rows)

            pulse_start, pulse_end, pulse_amp, eta_use = _world_parameters(world, cue_experiment)
            terminal = rows[-1]
            base_terminal_m = baseline_maturation[-1]
            rel_fraction = (terminal["lineage_maturation"] / base_terminal_m
                            if base_terminal_m > 0 else 0.0)
            summary_rows.append({
                "variant": name,
                "world": world,
                "ground_truth_mechanism": MECHANISM_LABELS[world],
                "pulse_start": pulse_start,
                "pulse_end": pulse_end,
                "pulse_amplitude": pulse_amp,
                "tissue_use_efficiency": eta_use,
                "terminal_cumulative_cue_dose": terminal["cumulative_cue_dose"],
                "terminal_progression": terminal["progression"],
                "terminal_wall_strain": terminal["wall_strain"],
                "terminal_lineage_maturation": terminal["lineage_maturation"],
                "terminal_maturation_shortfall": terminal["maturation_shortfall"],
                "relative_maturation_fraction": rel_fraction,
            })

        t23_identical = len(set(t23_hashes.values())) == 1
        t24_sep = _pairwise_separation(world_trajectories, T24_CHANNELS, tol)
        cue_sep = _pairwise_separation(world_trajectories, ("cue_level",), tol)
        mat_sep = _pairwise_separation(world_trajectories, ("lineage_maturation",), tol)
        paired_sep = _pairwise_separation(
            world_trajectories, ("cue_level", "lineage_maturation"), tol,
        )

        terminal_doses = {
            world: world_trajectories[world][-1]["cumulative_cue_dose"] for world in WORLDS
        }
        dose_conserved = all(abs(dose - expected_dose) <= 1e-12 for dose in terminal_doses.values())
        terminal_dose_max_diff = max(
            abs(terminal_doses[a] - terminal_doses[b]) for a, b in WORLD_PAIRS
        )
        terminal_dose_separates = terminal_dose_max_diff > tol

        cue_base_imp_identical = all(
            a["cue_level"] == b["cue_level"]
            for a, b in zip(
                world_trajectories["matched_baseline"],
                world_trajectories["tissue_use_impaired"],
            )
        )
        mat_mis_imp_identical = all(
            a["lineage_maturation"] == b["lineage_maturation"]
            for a, b in zip(
                world_trajectories["cue_mistimed"],
                world_trajectories["tissue_use_impaired"],
            )
        )
        max_scaling_error = max(
            abs(imp["lineage_maturation"] - overlap * base["lineage_maturation"])
            for base, imp in zip(
                world_trajectories["matched_baseline"],
                world_trajectories["tissue_use_impaired"],
            )
        )
        linear_scaling_exact = max_scaling_error <= 1e-12
        base_terminal_m = world_trajectories["matched_baseline"][-1]["lineage_maturation"]
        impaired_terminal_m = world_trajectories["tissue_use_impaired"][-1]["lineage_maturation"]
        shortfall_terminal = base_terminal_m - impaired_terminal_m

        checks = (
            t23_identical
            and not t24_sep["separates_any_pair"]
            and dose_conserved
            and not terminal_dose_separates
            and cue_base_imp_identical
            and not cue_sep["separates_all_pairs"]
            and cue_sep["separated_pair_count"] == 2
            and mat_mis_imp_identical
            and not mat_sep["separates_all_pairs"]
            and mat_sep["separated_pair_count"] == 2
            and paired_sep["separates_all_pairs"]
            and linear_scaling_exact
            and base_terminal_m > 0.0
            and shortfall_terminal > tol
        )
        all_checks = all_checks and checks
        variant_reports.append({
            "variant": name,
            "t21_canonical_fluidic_unchanged": True,
            "t23_local_bitwise_identical": t23_identical,
            "t23_local_sha256": t23_hashes["matched_baseline"],
            "terminal_cumulative_cue_dose": terminal_doses,
            "cumulative_cue_dose_conserved": dose_conserved,
            "terminal_cumulative_cue_dose_separates": terminal_dose_separates,
            "terminal_lineage_maturation": {
                world: world_trajectories[world][-1]["lineage_maturation"] for world in WORLDS
            },
            "terminal_maturation_shortfall": shortfall_terminal,
            "max_linear_scaling_error": max_scaling_error,
            "baseline_vs_impaired_cue_bitwise_identical": cue_base_imp_identical,
            "mistimed_vs_impaired_maturation_bitwise_identical": mat_mis_imp_identical,
            "t24_channels_separation": t24_sep,
            "cue_only_separation": cue_sep,
            "maturation_only_separation": mat_sep,
            "paired_cue_and_maturation_separation": paired_sep,
            "counterexample_verified": checks,
        })

    status = ("dimensionless_software_checks_passed" if all_checks
              else "dimensionless_software_checks_failed")
    report = {
        "schema_version": 1,
        "notice": NOTICE,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "model_family": "stage_gated_cue_timing_and_tissue_use_divergence_counterexample",
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "qualification_status": status,
        "t21_t23_canonical_unchanged": all(
            item["t21_canonical_fluidic_unchanged"] and item["t23_local_bitwise_identical"]
            for item in variant_reports
        ),
        "t24_channels_separate": any(
            item["t24_channels_separation"]["separates_any_pair"] for item in variant_reports
        ),
        "terminal_cumulative_cue_dose_separates": any(
            item["terminal_cumulative_cue_dose_separates"] for item in variant_reports
        ),
        "cue_only_separates_all_pairs": all(
            item["cue_only_separation"]["separates_all_pairs"] for item in variant_reports
        ),
        "maturation_only_separates_all_pairs": all(
            item["maturation_only_separation"]["separates_all_pairs"] for item in variant_reports
        ),
        "paired_cue_and_maturation_separates_all_pairs": all(
            item["paired_cue_and_maturation_separation"]["separates_all_pairs"]
            for item in variant_reports
        ),
        "counterexample_verified": all_checks,
        "cue_contract": {
            "competence_window": [cue_experiment["window_start"], cue_experiment["window_end"]],
            "mistimed_pulse_window": [cue_experiment["window_start"], cue_experiment["mistimed_end"]],
            "cue_amplitude": cue_experiment["cue_amplitude"],
            "mistimed_overlap_fraction": overlap,
            "expected_total_cue_dose": expected_dose,
            "maturation_rate": cue_experiment["maturation_rate"],
            "maturation_decay": cue_experiment["maturation_decay"],
            "worlds": list(WORLDS),
        },
        "variants": variant_reports,
        "measurement_addendum": _measurement_addendum(step),
        "interpretation": [
            "All T21 boundary fluidics, T23 wall channels and T24 scalar progression series are bit-for-bit identical across all three worlds on every interface variant.",
            "Total integrated cue dose is exactly conserved across all three worlds, so cumulative dosing cannot detect cue mistiming or tissue-use impairment.",
            "A time-resolved cue sensor alone separates cue_mistimed from aligned worlds but cannot detect tissue_use_impaired (identical cue_level to matched_baseline).",
            "An independent lineage maturation readout alone separates matched_baseline from both failure worlds but cannot attribute cause (cue_mistimed and tissue_use_impaired produce bit-for-bit identical lineage_maturation trajectories).",
            "Only paired time-resolved cue monitoring and independent same-unit lineage maturation observation separate all three worlds.",
        ],
        "limits": [
            "Every time, cue, competence-window, efficiency and maturation value is an invented dimensionless software quantity.",
            "This counterexample is motivated conceptually by developmental cue-timing and tissue-use literature (U04) without physiological calibration or mechanistic equivalence.",
            "The addendum does not mutate T24/T25's frozen architecture-discrimination specification.",
            "Both required operational channels require specialist calibration; this fixture establishes no biological assay, sensor reliability or clinical claim.",
            "All prices remain null; no procurement, external contact, machine control or biological/clinical gate movement is authorized.",
        ],
    }
    files["cue_divergence_summary.csv"] = csv_bytes(list(SUMMARY_COLUMNS), summary_rows)
    files["cue_divergence_report.json"] = json_bytes(report)

    lines = [
        "# Stage-gated developmental-cue and tissue-use divergence (T33)",
        "",
        NOTICE,
        "",
        "| Variant | Total cue dose (all 3 worlds) | Baseline maturation | Mistimed maturation | Impaired maturation | Shortfall | Paired separates 3/3 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for item in variant_reports:
        m = item["terminal_lineage_maturation"]
        lines.append(
            f"| {item['variant']} | {item['terminal_cumulative_cue_dose']['matched_baseline']} | "
            f"{m['matched_baseline']:.12f} | {m['cue_mistimed']:.12f} | "
            f"{m['tissue_use_impaired']:.12f} | {item['terminal_maturation_shortfall']:.12f} | "
            f"{item['paired_cue_and_maturation_separation']['separates_all_pairs']} |"
        )
    lines.extend([
        "",
        f"t24_channels_separate: {report['t24_channels_separate']}",
        f"terminal_cumulative_cue_dose_separates: {report['terminal_cumulative_cue_dose_separates']}",
        f"cue_only_separates_all_pairs: {report['cue_only_separates_all_pairs']}",
        f"maturation_only_separates_all_pairs: {report['maturation_only_separates_all_pairs']}",
        f"paired_cue_and_maturation_separates_all_pairs: {report['paired_cue_and_maturation_separates_all_pairs']}",
        "",
        *report["interpretation"],
        "",
        "## Limits",
        "",
    ])
    lines.extend(f"- {item}" for item in report["limits"])
    files["REPORT.md"] = ("\n".join(lines) + "\n").encode("utf-8")

    return publish_bundle(
        output,
        kind=RESULT_KIND,
        input_raw=raw,
        files=files,
        metadata={
            "biological_measurements": False,
            "physiologically_calibrated": False,
            "human_gestation_prediction": False,
            "n_variants": len(variant_reports),
            "n_worlds": len(WORLDS),
            "qualification_status": status,
            "procurement_authorized": False,
        },
    )
