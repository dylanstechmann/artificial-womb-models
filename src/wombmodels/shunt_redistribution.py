"""Vascular shunt-redistribution and edema-masking counterexample (T35).

Closes Competing Failure #3 ("Vascular/fluid dysfunction contributes —
circulatory shunting and edema") in the T18 whole-interval in silico design.
Conceptually motivated by fetal-lamb organ-mass discordance under artificial
placenta support (Usuda et al., 2023), porcine hydrops (Charest-Pekeski et al.,
2022; Kühle et al., 2024), and fetal-sheep ductus venosus shunting under
hyperoxia and phenylephrine (Minns et al., 2026), T35 couples a one-way
two-branch organ-perfusion and third-space fluid-edema observer to the
unmodified T21/T23 twin trajectories.

Three worlds are evaluated on every unmodified T21/T23 interface variant:
- balanced_perfusion: nominal split (w_p, 1 - w_p) between primary
  (brain-like) and visceral branches; zero third-space edema (E(t) == 0).
- shunt_redistribution: brain-sparing redistribution during [t_open, t_close)
  that shifts share delta_w from the visceral branch to the primary branch
  while conserving total internal receipt R_p + R_v == R_deep identically
  and conserving weighted apparent somatic mass identically, with E(t) == 0.
- edema_masked_hypoperfusion: uniform parenchymal hypoperfusion across both
  branches by factor (w_v - delta_w) / w_v during [t_open, t_close) — making
  visceral maturation bit-for-bit identical to shunt_redistribution — while
  third-space edema E(t) accrues from the unperfused fraction so that apparent
  somatic mass M_app = w_p * M_p + w_v * M_v + E and total combined receipt
  R_p + R_v + R_edema remain conserved identically across all three worlds.

Across all three worlds (3 world pairs):
- T21 fluidics, T23 wall mechanics, and T24's three-channel spec are
  bit-for-bit identical (0/3 pairs separated).
- Total combined receipt and apparent somatic mass are conserved to machine
  precision across all three worlds (0/3 pairs separated).
- Primary-organ-only maturation exhibits brain-sparing false reassurance in
  shunt_redistribution (strictly above balanced baseline while visceral
  maturation drops severely).
- Visceral-organ-only maturation separates 2/3 pairs (bit-for-bit identical
  between shunt_redistribution and edema_masked_hypoperfusion).
- Edema-fraction-only separates 2/3 pairs (bit-for-bit zero in both
  balanced_perfusion and shunt_redistribution).
- Organ-asymmetry-only (M_p - M_v) separates 2/3 pairs (bit-for-bit zero in
  both balanced_perfusion and edema_masked_hypoperfusion).
- Paired branch-resolved maturation (primary_maturation, visceral_maturation)
  plus fluid-partition observation (edema_fraction) separates all 3/3 world
  pairs with unambiguous mechanism attribution.

Every value is an invented dimensionless software quantity. No parameter
represents physiology, hemodynamic flow, ductus venosus shunting, organ weight,
edema volume, a device setpoint, or a clinical measurement.
"""
from __future__ import annotations

import math
from itertools import combinations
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

RESULT_KIND = "dimensionless_shunt_redistribution"
WORLDS = (
    "balanced_perfusion",
    "shunt_redistribution",
    "edema_masked_hypoperfusion",
)
WORLD_PAIRS = tuple(combinations(WORLDS, 2))
T23_LOCAL_COLUMNS = (
    "dimensionless_time", "size", "capacity_margin", "request_fraction",
    "served_fraction", "delivered_flux", "bulk_stock", "deep_receipt_rate",
    "cumulative_unserved", "progression", "reserve", "supplement",
    "controller_reading", "wall_load", "wall_stiffness", "wall_strain",
    "wall_safety_margin", "wall_damage",
)
T24_CHANNELS = ("wall_strain", "deep_receipt_rate", "progression")
TRAJECTORY_COLUMNS = T23_LOCAL_COLUMNS + (
    "shunt_gate", "primary_perfusion_factor", "visceral_perfusion_factor",
    "edema_diversion_factor", "primary_receipt_rate", "visceral_receipt_rate",
    "edema_flux_rate", "total_organ_receipt", "primary_maturation",
    "visceral_maturation", "organ_asymmetry", "parenchymal_mass",
    "edema_mass", "apparent_mass", "edema_fraction",
)
SUMMARY_COLUMNS = (
    "variant", "world", "ground_truth_mechanism", "primary_branch_weight",
    "shunt_shift", "max_receipt_conservation_error",
    "max_apparent_mass_conservation_error", "terminal_primary_maturation",
    "terminal_visceral_maturation", "terminal_organ_asymmetry",
    "terminal_parenchymal_mass", "terminal_edema_mass",
    "terminal_apparent_mass", "terminal_edema_fraction",
)
T23_CONFIG_KEYS = (
    "schema_version", "fixture_notice", "dimensionless_time", "interval_boundaries",
    "growth", "scaling", "bulk", "internal", "control", "reserve", "outages",
    "monitor", "variants", "analysis", "wall",
)
MECHANISM_LABELS = {
    "balanced_perfusion": "balanced_nominal_branch_perfusion_no_edema",
    "shunt_redistribution": "brain_sparing_shunt_redistribution_no_edema",
    "edema_masked_hypoperfusion": "uniform_parenchymal_hypoperfusion_masked_by_edema",
}


def _on_grid(value: float, step: float, label: str) -> float:
    scaled = value / step
    nearest = round(scaled)
    if abs(scaled - nearest) > 1e-9:
        raise InputError(f"{label} must fall on the output_step grid")
    return nearest * step


def _validate(config):
    """Validate through unmodified T23 plus shunt_experiment."""
    if not isinstance(config, dict):
        raise InputError("config must be a JSON object")
    fields(config, T23_CONFIG_KEYS + ("shunt_experiment",), "config")
    mechanical_config = {
        key: value for key, value in config.items() if key != "shunt_experiment"
    }
    fluidic, wall, couplings = _validate_mechanical(mechanical_config)
    duration, step = fluidic[:2]

    raw_exp = config["shunt_experiment"]
    fields(
        raw_exp,
        ("shunt_window", "primary_branch_weight", "shunt_shift",
         "maturation_rate", "turnover_rate", "separation_tolerance"),
        "shunt_experiment",
    )
    raw_win = raw_exp["shunt_window"]
    fields(raw_win, ("start", "end"), "shunt_window")
    win_start = _on_grid(
        number(raw_win["start"], "shunt_window start", 0.0, duration),
        step, "shunt_window start",
    )
    win_end = _on_grid(
        number(raw_win["end"], "shunt_window end", 0.0, duration),
        step, "shunt_window end",
    )
    if not (0.0 <= win_start < win_end < duration):
        raise InputError("shunt_window must satisfy 0 <= start < end < duration")

    w_p = number(raw_exp["primary_branch_weight"], "primary_branch_weight", 0.05, 0.90)
    w_v = 1.0 - w_p
    shunt_shift = number(raw_exp["shunt_shift"], "shunt_shift", 1e-3, w_v - 1e-3)

    experiment = {
        "window_start": win_start,
        "window_end": win_end,
        "primary_branch_weight": w_p,
        "visceral_branch_weight": w_v,
        "shunt_shift": shunt_shift,
        "maturation_rate": number(raw_exp["maturation_rate"], "maturation_rate", 1e-6, 100.0),
        "turnover_rate": number(raw_exp["turnover_rate"], "turnover_rate", 0.0, 100.0),
        "separation_tolerance": number(
            raw_exp["separation_tolerance"], "separation_tolerance", 1e-12, 1.0,
        ),
    }
    return fluidic, wall, couplings, experiment


def _observer_substeps(step: float, experiment: dict) -> int:
    w_p = experiment["primary_branch_weight"]
    max_factor = 1.0 + experiment["shunt_shift"] / w_p
    rate = max(experiment["turnover_rate"], experiment["maturation_rate"] * max_factor, 1.0)
    return max(1, math.ceil(step * rate / SUBSTEP_RATE_TARGET))


def _check_work_budget(fluidic, wall, experiment):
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
    obs_steps = len(variants) * len(WORLDS) * n_intervals * _observer_substeps(step, experiment)
    if max(fluidic_steps, wall_steps, obs_steps) > MAX_TOTAL_SUBSTEPS:
        raise InputError(f"Integration exceeds the {MAX_TOTAL_SUBSTEPS}-substep budget")


def _world_coefficients(world: str, gate: float, experiment: dict) -> tuple[float, float, float]:
    """Return (primary_perfusion_factor, visceral_perfusion_factor, edema_diversion_factor)."""
    w_p = experiment["primary_branch_weight"]
    w_v = experiment["visceral_branch_weight"]
    dw = experiment["shunt_shift"]
    rho = 1.0 - gate * (dw / w_v)
    if world == "balanced_perfusion":
        return 1.0, 1.0, 0.0
    if world == "shunt_redistribution":
        return 1.0 + gate * (dw / w_p), rho, 0.0
    if world == "edema_masked_hypoperfusion":
        return rho, rho, 1.0 - rho
    raise InputError(f"Unknown world {world!r}")


def _advance_linear_segment(initial: float, forcing: float, decay: float, span: float) -> float:
    if span <= 0.0:
        return initial
    if decay == 0.0:
        return initial + forcing * span
    decay_factor = math.exp(-decay * span)
    return initial * decay_factor + (forcing / decay) * (1.0 - decay_factor)


def analytic_constant_receipt_shunt(
    time: float,
    window_start: float,
    window_end: float,
    world: str,
    primary_branch_weight: float,
    shunt_shift: float,
    maturation_rate: float,
    turnover_rate: float,
    receipt_ratio: float,
) -> tuple[float, float, float]:
    """Closed-form (M_primary(t), M_visceral(t), E(t)) for constant receipt_ratio q0."""
    exp = {
        "primary_branch_weight": primary_branch_weight,
        "visceral_branch_weight": 1.0 - primary_branch_weight,
        "shunt_shift": shunt_shift,
    }
    cp_pre, cv_pre, ce_pre = _world_coefficients(world, 0.0, exp)
    cp_win, cv_win, ce_win = _world_coefficients(world, 1.0, exp)
    segments = [
        (0.0, window_start, cp_pre, cv_pre, ce_pre),
        (window_start, window_end, cp_win, cv_win, ce_win),
        (window_end, float("inf"), cp_pre, cv_pre, ce_pre),
    ]
    m_p = 0.0
    m_v = 0.0
    edema = 0.0
    for start, end, c_p, c_v, c_e in segments:
        if time <= start:
            break
        span = min(time, end) - start
        m_p = _advance_linear_segment(m_p, maturation_rate * c_p * receipt_ratio, turnover_rate, span)
        m_v = _advance_linear_segment(m_v, maturation_rate * c_v * receipt_ratio, turnover_rate, span)
        edema = _advance_linear_segment(edema, maturation_rate * c_e * receipt_ratio, turnover_rate, span)
    return m_p, m_v, edema


def _integrate_shunt_observer(
    times: list[float],
    deep_receipts: list[float],
    receipt_ratios: list[float],
    world: str,
    experiment: dict,
    substeps_per_step: int | None = None,
) -> list[dict]:
    """Advance the one-way two-branch organ-perfusion and edema-masking observer."""
    win_start = experiment["window_start"]
    win_end = experiment["window_end"]
    w_p = experiment["primary_branch_weight"]
    w_v = experiment["visceral_branch_weight"]
    k_m = experiment["maturation_rate"]
    lam = experiment["turnover_rate"]
    step = times[1] - times[0]
    substeps = (substeps_per_step if substeps_per_step is not None
                else _observer_substeps(step, experiment))

    m_p = 0.0
    m_v = 0.0
    edema = 0.0
    rows = []
    for index, time in enumerate(times):
        gate = 1.0 if win_start <= time < win_end else 0.0
        c_p, c_v, c_e = _world_coefficients(world, gate, experiment)
        receipt = deep_receipts[index]
        r_p = w_p * c_p * receipt
        r_v = w_v * c_v * receipt
        r_e = c_e * receipt
        r_tot = r_p + r_v + r_e
        parenchyma = w_p * m_p + w_v * m_v
        apparent = parenchyma + edema
        edema_frac = (edema / apparent) if apparent > 0.0 else 0.0
        rows.append({
            "dimensionless_time": time,
            "shunt_gate": gate,
            "primary_perfusion_factor": c_p,
            "visceral_perfusion_factor": c_v,
            "edema_diversion_factor": c_e,
            "primary_receipt_rate": r_p,
            "visceral_receipt_rate": r_v,
            "edema_flux_rate": r_e,
            "total_organ_receipt": r_tot,
            "primary_maturation": m_p,
            "visceral_maturation": m_v,
            "organ_asymmetry": m_p - m_v,
            "parenchymal_mass": parenchyma,
            "edema_mass": edema,
            "apparent_mass": apparent,
            "edema_fraction": edema_frac,
        })
        if index + 1 == len(times):
            break
        span = times[index + 1] - time
        q0, q1 = receipt_ratios[index], receipt_ratios[index + 1]
        # Window boundaries lie strictly on the output grid, so gate is exact on [t_k, t_{k+1}).
        dt = span / substeps
        for sub in range(substeps):
            s0 = sub / substeps
            sm = (sub + 0.5) / substeps
            s1 = (sub + 1) / substeps
            q_0 = q0 + s0 * (q1 - q0)
            q_m = q0 + sm * (q1 - q0)
            q_1 = q0 + s1 * (q1 - q0)

            kp1 = k_m * c_p * q_0 - lam * m_p
            kv1 = k_m * c_v * q_0 - lam * m_v
            ke1 = k_m * c_e * q_0 - lam * edema

            kp2 = k_m * c_p * q_m - lam * (m_p + 0.5 * dt * kp1)
            kv2 = k_m * c_v * q_m - lam * (m_v + 0.5 * dt * kv1)
            ke2 = k_m * c_e * q_m - lam * (edema + 0.5 * dt * ke1)

            kp3 = k_m * c_p * q_m - lam * (m_p + 0.5 * dt * kp2)
            kv3 = k_m * c_v * q_m - lam * (m_v + 0.5 * dt * kv2)
            ke3 = k_m * c_e * q_m - lam * (edema + 0.5 * dt * ke2)

            kp4 = k_m * c_p * q_1 - lam * (m_p + dt * kp3)
            kv4 = k_m * c_v * q_1 - lam * (m_v + dt * kv3)
            ke4 = k_m * c_e * q_1 - lam * (edema + dt * ke3)

            m_p += (dt / 6.0) * (kp1 + 2.0 * kp2 + 2.0 * kp3 + kp4)
            m_v += (dt / 6.0) * (kv1 + 2.0 * kv2 + 2.0 * kv3 + kv4)
            edema += (dt / 6.0) * (ke1 + 2.0 * ke2 + 2.0 * ke3 + ke4)
            require_finite((m_p, m_v, edema))
    return rows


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
        "scope": "operational branch-resolved organ-perfusion and fluid-edema observability addendum alongside T24/T25",
        "mutates_t24_t25_architecture_discrimination_spec": False,
        "calibration_required": True,
        "calibration_requirements": [
            "Calibrate independent branch-resolved perfusion/maturation readouts covering both primary (brain-like) and visceral compartments rather than relying on bulk receipt or primary-branch adequacy floors.",
            "Calibrate an independent fluid-partition / third-space edema readout separate from total apparent somatic mass or bulk body weight.",
            "Verify empirically that apparent somatic mass and combined deep receipt remain blind to both internal circulatory shunting and edema-masked parenchymal hypoperfusion.",
        ],
        "canonical_dimensionless_sampling_cadence": step,
        "channels": [
            {
                "channel": "primary_maturation",
                "requirement": "required",
                "role": "branch-resolved primary-organ maturation readout paired with visceral_maturation to detect brain-sparing sign inversion",
                "exhibits_false_reassurance_under_deficit_floor": True,
                "price": None,
            },
            {
                "channel": "visceral_maturation",
                "requirement": "required",
                "role": "branch-resolved visceral-organ maturation readout detecting redistributed hypoperfusion",
                "separates_all_three_pairs_alone": False,
                "separated_pair_count_in_counterexample": 2,
                "price": None,
            },
            {
                "channel": "edema_fraction",
                "requirement": "required",
                "role": "independent fluid-partition readout separating parenchymal accretion from third-space edema",
                "separates_all_three_pairs_alone": False,
                "separated_pair_count_in_counterexample": 2,
                "price": None,
            },
            {
                "channel": "apparent_mass_and_total_receipt_only",
                "requirement": "insufficient",
                "role": "aggregate somatic weight and combined internal receipt (conserved across balanced, shunted, and edematous worlds)",
                "separated_pair_count_in_counterexample": 0,
                "price": None,
            },
            {
                "channel": "organ_asymmetry_only",
                "requirement": "insufficient",
                "role": "primary-minus-visceral asymmetry without fluid partition (blind to symmetric edema-masked hypoperfusion)",
                "separated_pair_count_in_counterexample": 2,
                "price": None,
            },
        ],
        "total_price": None,
        "procurement_authorized": False,
        "biological_validation_claim": False,
    }


def shunt_redistribution(config_path: Path, output: Path) -> dict:
    """Publish the T35 vascular shunt-redistribution and edema-masking bundle."""
    config, raw = read_json(config_path)
    fluidic, wall, couplings, experiment = _validate(config)
    (duration, step, boundaries, growth, scaling, bulk, internal, control,
     reserve, outages, cadence, noise_sd, seed, monitor_faults, base_variants, _analysis) = fluidic
    shared = (growth, scaling, bulk, internal, control, reserve, outages,
              cadence, noise_sd, seed, monitor_faults)
    variants = {name: dict(base_variants[name], wall_coupling=couplings[name])
                for name in base_variants}
    _check_work_budget(fluidic, wall, experiment)

    tol = experiment["separation_tolerance"]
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
        deep_receipts = [row["deep_receipt_rate"] for row in coupled]
        receipt_ratios = [
            row["deep_receipt_rate"] / (scaling["demand_coefficient"] * row["size"])
            for row in coupled
        ]

        world_trajectories = {}
        t23_hashes = {}
        receipt_errors = {}
        for world in WORLDS:
            obs_rows = _integrate_shunt_observer(times, deep_receipts, receipt_ratios, world, experiment)
            merged_rows = []
            for base_row, obs_row in zip(coupled, obs_rows):
                merged = {col: base_row[col] for col in T23_LOCAL_COLUMNS}
                for col in TRAJECTORY_COLUMNS:
                    if col not in merged:
                        merged[col] = obs_row[col]
                merged_rows.append(merged)
            world_trajectories[world] = merged_rows
            t23_csv = csv_bytes(
                list(T23_LOCAL_COLUMNS),
                [{col: row[col] for col in T23_LOCAL_COLUMNS} for row in merged_rows],
            )
            t23_hashes[world] = sha256(t23_csv)
            receipt_errors[world] = max(
                abs(row["total_organ_receipt"] - row["deep_receipt_rate"]) for row in merged_rows
            )
            files[f"trajectory_{world}_{name}.csv"] = csv_bytes(list(TRAJECTORY_COLUMNS), merged_rows)

        balanced_rows = world_trajectories["balanced_perfusion"]
        mass_errors = {
            world: _max_abs_diff(world_trajectories[world], balanced_rows, "apparent_mass")
            for world in WORLDS
        }
        for world in WORLDS:
            term = world_trajectories[world][-1]
            summary_rows.append({
                "variant": name,
                "world": world,
                "ground_truth_mechanism": MECHANISM_LABELS[world],
                "primary_branch_weight": experiment["primary_branch_weight"],
                "shunt_shift": experiment["shunt_shift"],
                "max_receipt_conservation_error": receipt_errors[world],
                "max_apparent_mass_conservation_error": mass_errors[world],
                "terminal_primary_maturation": term["primary_maturation"],
                "terminal_visceral_maturation": term["visceral_maturation"],
                "terminal_organ_asymmetry": term["organ_asymmetry"],
                "terminal_parenchymal_mass": term["parenchymal_mass"],
                "terminal_edema_mass": term["edema_mass"],
                "terminal_apparent_mass": term["apparent_mass"],
                "terminal_edema_fraction": term["edema_fraction"],
            })

        t23_identical = len(set(t23_hashes.values())) == 1
        receipt_conserved = all(err <= 1e-14 for err in receipt_errors.values())
        apparent_mass_conserved = all(err <= 1e-14 for err in mass_errors.values())

        t24_sep = _pairwise_separation(world_trajectories, T24_CHANNELS, tol)
        aggregate_sep = _pairwise_separation(
            world_trajectories, ("total_organ_receipt", "apparent_mass"), tol,
        )
        visceral_sep = _pairwise_separation(world_trajectories, ("visceral_maturation",), tol)
        edema_sep = _pairwise_separation(world_trajectories, ("edema_fraction",), tol)
        asymmetry_sep = _pairwise_separation(world_trajectories, ("organ_asymmetry",), tol)
        paired_sep = _pairwise_separation(
            world_trajectories, ("primary_maturation", "visceral_maturation", "edema_fraction"), tol,
        )

        # Bitwise exactness of blind-spot pairs and brain-sparing false reassurance
        shunt_vs_edema_visceral_identical = all(
            a["visceral_maturation"] == b["visceral_maturation"]
            for a, b in zip(
                world_trajectories["shunt_redistribution"],
                world_trajectories["edema_masked_hypoperfusion"],
            )
        )
        balanced_vs_shunt_edema_zero = all(
            a["edema_mass"] == 0.0 and b["edema_mass"] == 0.0
            and a["edema_fraction"] == 0.0 and b["edema_fraction"] == 0.0
            for a, b in zip(
                world_trajectories["balanced_perfusion"],
                world_trajectories["shunt_redistribution"],
            )
        )
        balanced_vs_edema_asymmetry_zero = all(
            a["organ_asymmetry"] == 0.0 and b["organ_asymmetry"] == 0.0
            for a, b in zip(
                world_trajectories["balanced_perfusion"],
                world_trajectories["edema_masked_hypoperfusion"],
            )
        )
        bal_term = balanced_rows[-1]
        shunt_term = world_trajectories["shunt_redistribution"][-1]
        edema_term = world_trajectories["edema_masked_hypoperfusion"][-1]
        primary_false_reassurance = (
            shunt_term["primary_maturation"] > bal_term["primary_maturation"] + tol
            and shunt_term["visceral_maturation"] < bal_term["visceral_maturation"] - tol
            and edema_term["primary_maturation"] < bal_term["primary_maturation"] - tol
            and edema_term["edema_fraction"] > tol
        )

        checks = (
            t23_identical
            and receipt_conserved
            and apparent_mass_conserved
            and not t24_sep["separates_any_pair"]
            and not aggregate_sep["separates_any_pair"]
            and visceral_sep["separated_pair_count"] == 2
            and not visceral_sep["separates_all_pairs"]
            and edema_sep["separated_pair_count"] == 2
            and not edema_sep["separates_all_pairs"]
            and asymmetry_sep["separated_pair_count"] == 2
            and not asymmetry_sep["separates_all_pairs"]
            and paired_sep["separates_all_pairs"]
            and paired_sep["separated_pair_count"] == 3
            and shunt_vs_edema_visceral_identical
            and balanced_vs_shunt_edema_zero
            and balanced_vs_edema_asymmetry_zero
            and primary_false_reassurance
        )
        all_checks = all_checks and checks
        variant_reports.append({
            "variant": name,
            "t21_canonical_fluidic_unchanged": True,
            "t23_local_bitwise_identical": t23_identical,
            "t23_local_sha256": t23_hashes["balanced_perfusion"],
            "receipt_conserved": receipt_conserved,
            "max_receipt_conservation_error": max(receipt_errors.values()),
            "apparent_mass_conserved": apparent_mass_conserved,
            "max_apparent_mass_conservation_error": max(mass_errors.values()),
            "shunt_vs_edema_visceral_bitwise_identical": shunt_vs_edema_visceral_identical,
            "balanced_vs_shunt_edema_bitwise_zero": balanced_vs_shunt_edema_zero,
            "balanced_vs_edema_asymmetry_bitwise_zero": balanced_vs_edema_asymmetry_zero,
            "primary_false_reassurance_verified": primary_false_reassurance,
            "terminal_primary_maturation": {
                world: world_trajectories[world][-1]["primary_maturation"] for world in WORLDS
            },
            "terminal_visceral_maturation": {
                world: world_trajectories[world][-1]["visceral_maturation"] for world in WORLDS
            },
            "terminal_edema_fraction": {
                world: world_trajectories[world][-1]["edema_fraction"] for world in WORLDS
            },
            "terminal_apparent_mass": {
                world: world_trajectories[world][-1]["apparent_mass"] for world in WORLDS
            },
            "t24_channels_separation": t24_sep,
            "aggregate_receipt_and_apparent_mass_separation": aggregate_sep,
            "visceral_only_separation": visceral_sep,
            "edema_only_separation": edema_sep,
            "organ_asymmetry_only_separation": asymmetry_sep,
            "paired_branch_and_edema_separation": paired_sep,
            "counterexample_verified": checks,
        })

    status = ("dimensionless_software_checks_passed" if all_checks
              else "dimensionless_software_checks_failed")
    report = {
        "schema_version": 1,
        "notice": NOTICE,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "model_family": "vascular_shunt_redistribution_and_edema_masking_counterexample",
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
        "aggregate_receipt_and_apparent_mass_separate": any(
            item["aggregate_receipt_and_apparent_mass_separation"]["separates_any_pair"]
            for item in variant_reports
        ),
        "primary_false_reassurance_verified": all(
            item["primary_false_reassurance_verified"] for item in variant_reports
        ),
        "visceral_only_separates_all_pairs": all(
            item["visceral_only_separation"]["separates_all_pairs"] for item in variant_reports
        ),
        "edema_only_separates_all_pairs": all(
            item["edema_only_separation"]["separates_all_pairs"] for item in variant_reports
        ),
        "organ_asymmetry_only_separates_all_pairs": all(
            item["organ_asymmetry_only_separation"]["separates_all_pairs"] for item in variant_reports
        ),
        "paired_branch_and_edema_separates_all_pairs": all(
            item["paired_branch_and_edema_separation"]["separates_all_pairs"]
            for item in variant_reports
        ),
        "counterexample_verified": all_checks,
        "shunt_contract": {
            "shunt_window": [experiment["window_start"], experiment["window_end"]],
            "primary_branch_weight": experiment["primary_branch_weight"],
            "visceral_branch_weight": experiment["visceral_branch_weight"],
            "shunt_shift": experiment["shunt_shift"],
            "maturation_rate": experiment["maturation_rate"],
            "turnover_rate": experiment["turnover_rate"],
            "worlds": list(WORLDS),
        },
        "variants": variant_reports,
        "measurement_addendum": _measurement_addendum(step),
        "interpretation": [
            "All T21 fluidics, T23 wall mechanics, and T24 three-channel trajectories are bit-for-bit identical across all three worlds (0/3 pairs separated).",
            "Total combined organ/fluid receipt and total apparent somatic mass are conserved to machine precision across balanced_perfusion, shunt_redistribution, and edema_masked_hypoperfusion (0/3 pairs separated).",
            "Primary-organ-only maturation produces brain-sparing false reassurance under a deficit floor: shunt_redistribution raises primary_maturation strictly above balanced_perfusion while depleting visceral_maturation.",
            "Visceral-organ-only maturation separates 2/3 pairs (bit-for-bit identical between shunt_redistribution and edema_masked_hypoperfusion).",
            "Edema-fraction-only separates 2/3 pairs (bit-for-bit zero in both balanced_perfusion and shunt_redistribution).",
            "Organ-asymmetry-only (primary_maturation - visceral_maturation) separates 2/3 pairs (bit-for-bit zero in both balanced_perfusion and edema_masked_hypoperfusion).",
            "Only paired branch-resolved maturation (primary_maturation, visceral_maturation) plus independent fluid-partition observation (edema_fraction) separate all 3/3 world pairs with unambiguous cause attribution.",
        ],
        "limits": [
            "Every perfusion factor, organ-maturation state, apparent mass, and edema fraction is an invented dimensionless software construct.",
            "This counterexample is motivated conceptually by fetal-lamb organ-mass discordance (Usuda et al., 2023), porcine hydrops (Charest-Pekeski et al., 2022; Kühle et al., 2024), and fetal-sheep ductus venosus shunting (Minns et al., 2026) without physiological calibration or hemodynamic equivalence.",
            "The addendum does not mutate T24/T25's frozen architecture-discrimination specification or T32/T33/T34 operational addenda.",
            "All required branch-resolved and fluid-partition channels require specialist calibration; this fixture establishes no biological assay, imaging validity, hardware reliability, or clinical claim.",
            "All prices remain null; no procurement, external contact, machine control, or biological/clinical gate movement is authorized.",
        ],
    }
    files["shunt_redistribution_summary.csv"] = csv_bytes(list(SUMMARY_COLUMNS), summary_rows)
    files["shunt_redistribution_report.json"] = json_bytes(report)

    lines = [
        "# Vascular shunt-redistribution and edema-masking counterexample (T35)",
        "",
        NOTICE,
        "",
        "| Variant | Balanced M_p=M_v | Shunt M_p (reassured!) | Shunt/Edema M_v | Edema M_p | Edema fraction | Apparent-mass err | Paired 3/3 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for item in variant_reports:
        mp = item["terminal_primary_maturation"]
        mv = item["terminal_visceral_maturation"]
        ef = item["terminal_edema_fraction"]
        lines.append(
            f"| {item['variant']} | {mp['balanced_perfusion']:.12f} | "
            f"{mp['shunt_redistribution']:.12f} | {mv['shunt_redistribution']:.12f} | "
            f"{mp['edema_masked_hypoperfusion']:.12f} | {ef['edema_masked_hypoperfusion']:.12f} | "
            f"{item['max_apparent_mass_conservation_error']:.2e} | "
            f"{item['paired_branch_and_edema_separation']['separates_all_pairs']} |"
        )
    lines.extend([
        "",
        f"t24_channels_separate: {report['t24_channels_separate']}",
        f"aggregate_receipt_and_apparent_mass_separate: {report['aggregate_receipt_and_apparent_mass_separate']}",
        f"primary_false_reassurance_verified: {report['primary_false_reassurance_verified']}",
        f"visceral_only_separates_all_pairs: {report['visceral_only_separates_all_pairs']}",
        f"edema_only_separates_all_pairs: {report['edema_only_separates_all_pairs']}",
        f"organ_asymmetry_only_separates_all_pairs: {report['organ_asymmetry_only_separates_all_pairs']}",
        f"paired_branch_and_edema_separates_all_pairs: {report['paired_branch_and_edema_separates_all_pairs']}",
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
