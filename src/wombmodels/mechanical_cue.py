"""Anisotropic mechanical boundary-cueing and axis-polarity counterexample (T34).

T22 and T23 modeled chamber-wall mechanics as a 1D isotropic scalar Kelvin-Voigt
strain and hidden damage. Conceptually motivated by mechanobiology showing that
anisotropic boundary compression can induce localized basement-membrane
accumulation and orient embryonic body-axis polarity (e.g., Mikoshiba et al.,
Science Advances 2026), T34 extends the unmodified T23 coupled mechanical twin
with a one-way biaxial strain tensor (principal_strain_x, principal_strain_y)
whose isotropic mean strain equals T23's scalar wall_strain identically.

Four worlds are evaluated on every unmodified T21/T23 interface variant:
- anisotropic_aligned: positive principal-axis compression during the
  patterning window (+alpha), intact mechanotransduction (gain = 1).
- isotropic_matched_mean: zero deviatoric anisotropy (alpha = 0) with the exact
  same isotropic mean wall strain as T23, intact mechanotransduction (gain = 1).
- anisotropic_orthogonal: 90-degree rotated principal compression (-alpha) with
  identical mean wall strain and identical scalar anisotropy magnitude, intact
  mechanotransduction (gain = 1).
- mechanotransduction_impaired: exact same signed biaxial strain tensor as
  anisotropic_aligned (+alpha), with zero mechanotransduction gain (gain = 0).

Across all four worlds (6 world pairs):
- T21 fluidics, T23 isotropic wall_strain/wall_damage and T24's three-channel
  spec are bit-for-bit identical (0/6 pairs separated).
- Unoriented anisotropy magnitude separates 3/6 pairs (collapsing all three
  anisotropic worlds).
- Signed biaxial strain anisotropy alone separates 5/6 pairs (blind to
  anisotropic_aligned vs mechanotransduction_impaired).
- Unsigned polarity magnitude alone separates 4/6 pairs (blind to aligned vs
  orthogonal AND isotropic vs mechanotransduction_impaired).
- Signed biological axis polarity alone separates 5/6 pairs (blind to
  isotropic_matched_mean vs mechanotransduction_impaired).
- Only paired signed biaxial strain and signed axis-polarity observation
  separates all 6/6 world pairs.

Every value is an invented dimensionless software quantity. No parameter
represents physiology, tissue modulus, Collagen IV concentration, a device
setpoint or a biological measurement.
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

RESULT_KIND = "dimensionless_mechanical_cue"
WORLDS = (
    "anisotropic_aligned",
    "isotropic_matched_mean",
    "anisotropic_orthogonal",
    "mechanotransduction_impaired",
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
    "patterning_gate", "principal_strain_x", "principal_strain_y",
    "mean_biaxial_strain", "signed_strain_anisotropy", "abs_strain_anisotropy",
    "mechanotransduction_gain", "signed_bm_gradient", "abs_bm_gradient",
    "signed_axis_polarity", "abs_axis_polarity",
)
SUMMARY_COLUMNS = (
    "variant", "world", "ground_truth_mechanism", "orientation_sign",
    "anisotropy_fraction", "mechanotransduction_gain", "max_mean_strain_trace_error",
    "terminal_wall_strain", "terminal_signed_bm_gradient",
    "terminal_signed_axis_polarity", "terminal_abs_axis_polarity",
)
T23_CONFIG_KEYS = (
    "schema_version", "fixture_notice", "dimensionless_time", "interval_boundaries",
    "growth", "scaling", "bulk", "internal", "control", "reserve", "outages",
    "monitor", "variants", "analysis", "wall",
)
MECHANISM_LABELS = {
    "anisotropic_aligned": "aligned_anisotropic_compression_intact_transduction",
    "isotropic_matched_mean": "isotropic_boundary_loss_of_symmetry_breaking",
    "anisotropic_orthogonal": "orthogonal_principal_axis_misorientation",
    "mechanotransduction_impaired": "intrinsic_mechanotransduction_impairment",
}


def _on_grid(value: float, step: float, label: str) -> float:
    scaled = value / step
    nearest = round(scaled)
    if abs(scaled - nearest) > 1e-9:
        raise InputError(f"{label} must fall on the output_step grid")
    return nearest * step


def _validate(config):
    """Validate through unmodified T23 plus mechanical_cue_experiment."""
    if not isinstance(config, dict):
        raise InputError("config must be a JSON object")
    fields(config, T23_CONFIG_KEYS + ("mechanical_cue_experiment",), "config")
    mechanical_config = {
        key: value for key, value in config.items() if key != "mechanical_cue_experiment"
    }
    fluidic, wall, couplings = _validate_mechanical(mechanical_config)
    duration, step = fluidic[:2]

    raw_exp = config["mechanical_cue_experiment"]
    fields(
        raw_exp,
        ("patterning_window", "anisotropy_fraction", "bm_accumulation_rate",
         "bm_decay", "polarity_rate", "polarity_decay", "separation_tolerance"),
        "mechanical_cue_experiment",
    )
    raw_win = raw_exp["patterning_window"]
    fields(raw_win, ("start", "end"), "patterning_window")
    win_start = _on_grid(
        number(raw_win["start"], "patterning_window start", 0.0, duration),
        step, "patterning_window start",
    )
    win_end = _on_grid(
        number(raw_win["end"], "patterning_window end", 0.0, duration),
        step, "patterning_window end",
    )
    if not (0.0 <= win_start < win_end < duration):
        raise InputError("patterning_window must satisfy 0 <= start < end < duration")

    experiment = {
        "window_start": win_start,
        "window_end": win_end,
        "anisotropy_fraction": number(
            raw_exp["anisotropy_fraction"], "anisotropy_fraction", 1e-3, 1.0 - 1e-6,
        ),
        "bm_accumulation_rate": number(
            raw_exp["bm_accumulation_rate"], "bm_accumulation_rate", 1e-6, 100.0,
        ),
        "bm_decay": number(raw_exp["bm_decay"], "bm_decay", 0.0, 100.0),
        "polarity_rate": number(raw_exp["polarity_rate"], "polarity_rate", 1e-6, 100.0),
        "polarity_decay": number(raw_exp["polarity_decay"], "polarity_decay", 0.0, 100.0),
        "separation_tolerance": number(
            raw_exp["separation_tolerance"], "separation_tolerance", 1e-12, 1.0,
        ),
    }
    return fluidic, wall, couplings, experiment


def _observer_substeps(step: float, experiment: dict) -> int:
    rate = max(
        experiment["bm_decay"], experiment["polarity_decay"],
        experiment["bm_accumulation_rate"], experiment["polarity_rate"], 1.0,
    )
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


def _world_parameters(world: str, experiment: dict) -> tuple[float, float, float]:
    """Return (orientation_sign, anisotropy_fraction, mechanotransduction_gain)."""
    alpha = experiment["anisotropy_fraction"]
    if world == "anisotropic_aligned":
        return 1.0, alpha, 1.0
    if world == "isotropic_matched_mean":
        return 0.0, 0.0, 1.0
    if world == "anisotropic_orthogonal":
        return -1.0, alpha, 1.0
    if world == "mechanotransduction_impaired":
        return 1.0, alpha, 0.0
    raise InputError(f"Unknown world {world!r}")


def analytic_constant_strain_polarity(
    time: float,
    window_start: float,
    window_end: float,
    signed_anisotropy_const: float,
    gain: float,
    bm_rate: float,
    bm_decay: float,
    polarity_rate: float,
    polarity_decay: float,
    receipt_ratio: float,
) -> tuple[float, float]:
    """Closed-form (B(t), P(t)) for constant strain and constant receipt_ratio u0."""
    if time <= window_start or signed_anisotropy_const == 0.0 or gain == 0.0:
        return 0.0, 0.0
    drive = bm_rate * gain * signed_anisotropy_const
    kp_u = polarity_rate * receipt_ratio

    def _window_solution(s: float) -> tuple[float, float]:
        if bm_decay == 0.0 and polarity_decay == 0.0:
            return drive * s, 0.5 * kp_u * drive * s * s
        if bm_decay == 0.0:
            b_val = drive * s
            p_val = kp_u * drive * (
                s / polarity_decay - (1.0 - math.exp(-polarity_decay * s)) / (polarity_decay ** 2)
            )
            return b_val, p_val
        b_val = (drive / bm_decay) * (1.0 - math.exp(-bm_decay * s))
        if polarity_decay == 0.0:
            p_val = (kp_u * drive / bm_decay) * (
                s - (1.0 - math.exp(-bm_decay * s)) / bm_decay
            )
            return b_val, p_val
        if math.isclose(bm_decay, polarity_decay, rel_tol=1e-12, abs_tol=1e-15):
            lam = bm_decay
            p_val = (kp_u * drive / (lam * lam)) * (1.0 - (1.0 + lam * s) * math.exp(-lam * s))
            return b_val, p_val
        p_val = (kp_u * drive / bm_decay) * (
            (1.0 - math.exp(-polarity_decay * s)) / polarity_decay
            - (math.exp(-bm_decay * s) - math.exp(-polarity_decay * s)) / (polarity_decay - bm_decay)
        )
        return b_val, p_val

    if time <= window_end:
        return _window_solution(time - window_start)

    b_c, p_c = _window_solution(window_end - window_start)
    tau = time - window_end
    b_val = b_c * math.exp(-bm_decay * tau)
    if bm_decay == 0.0 and polarity_decay == 0.0:
        p_val = p_c + kp_u * b_c * tau
    elif math.isclose(bm_decay, polarity_decay, rel_tol=1e-12, abs_tol=1e-15):
        p_val = (p_c + kp_u * b_c * tau) * math.exp(-polarity_decay * tau)
    else:
        p_val = (
            p_c * math.exp(-polarity_decay * tau)
            + kp_u * b_c * (math.exp(-bm_decay * tau) - math.exp(-polarity_decay * tau))
            / (polarity_decay - bm_decay)
        )
    return b_val, p_val


def _integrate_mechanical_cue(
    times: list[float],
    wall_strains: list[float],
    receipt_ratios: list[float],
    world: str,
    experiment: dict,
    substeps_per_step: int | None = None,
) -> list[dict]:
    """Advance the one-way biaxial mechanical-cue and axis-polarity observer."""
    win_start = experiment["window_start"]
    win_end = experiment["window_end"]
    k_b = experiment["bm_accumulation_rate"]
    lam_b = experiment["bm_decay"]
    k_p = experiment["polarity_rate"]
    lam_p = experiment["polarity_decay"]
    orient_sign, alpha, gain = _world_parameters(world, experiment)
    step = times[1] - times[0]
    substeps = (substeps_per_step if substeps_per_step is not None
                else _observer_substeps(step, experiment))

    bm = 0.0
    pol = 0.0
    rows = []
    for index, time in enumerate(times):
        gate = 1.0 if win_start <= time < win_end else 0.0
        eps = wall_strains[index]
        delta = orient_sign * alpha * gate * eps
        eps_x = eps + delta
        eps_y = eps - delta
        mean_eps = 0.5 * (eps_x + eps_y)
        signed_aniso = eps_x - eps_y
        rows.append({
            "dimensionless_time": time,
            "patterning_gate": gate,
            "principal_strain_x": eps_x,
            "principal_strain_y": eps_y,
            "mean_biaxial_strain": mean_eps,
            "signed_strain_anisotropy": signed_aniso,
            "abs_strain_anisotropy": abs(signed_aniso),
            "mechanotransduction_gain": gain,
            "signed_bm_gradient": bm,
            "abs_bm_gradient": abs(bm),
            "signed_axis_polarity": pol,
            "abs_axis_polarity": abs(pol),
        })
        if index + 1 == len(times):
            break
        span = times[index + 1] - time
        e0, e1 = wall_strains[index], wall_strains[index + 1]
        u0, u1 = receipt_ratios[index], receipt_ratios[index + 1]
        # Discontinuities lie strictly on grid boundaries, so gate is exact on [t_k, t_{k+1}).
        drive_coeff = k_b * gain * (2.0 * orient_sign * alpha * gate)
        dt = span / substeps
        for sub in range(substeps):
            s0 = sub / substeps
            sm = (sub + 0.5) / substeps
            s1 = (sub + 1) / substeps
            e_0 = e0 + s0 * (e1 - e0)
            e_m = e0 + sm * (e1 - e0)
            e_1 = e0 + s1 * (e1 - e0)
            u_0 = u0 + s0 * (u1 - u0)
            u_m = u0 + sm * (u1 - u0)
            u_1 = u0 + s1 * (u1 - u0)

            kb1 = drive_coeff * e_0 - lam_b * bm
            kp1 = k_p * bm * u_0 - lam_p * pol

            bm_2 = bm + 0.5 * dt * kb1
            pol_2 = pol + 0.5 * dt * kp1
            kb2 = drive_coeff * e_m - lam_b * bm_2
            kp2 = k_p * bm_2 * u_m - lam_p * pol_2

            bm_3 = bm + 0.5 * dt * kb2
            pol_3 = pol + 0.5 * dt * kp2
            kb3 = drive_coeff * e_m - lam_b * bm_3
            kp3 = k_p * bm_3 * u_m - lam_p * pol_3

            bm_4 = bm + dt * kb3
            pol_4 = pol + dt * kp3
            kb4 = drive_coeff * e_1 - lam_b * bm_4
            kp4 = k_p * bm_4 * u_1 - lam_p * pol_4

            bm += (dt / 6.0) * (kb1 + 2.0 * kb2 + 2.0 * kb3 + kb4)
            pol += (dt / 6.0) * (kp1 + 2.0 * kp2 + 2.0 * kp3 + kp4)
            require_finite((bm, pol))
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
        "scope": "operational biaxial mechanical-cue and axis-polarity observability addendum alongside T24/T25",
        "mutates_t24_t25_architecture_discrimination_spec": False,
        "calibration_required": True,
        "calibration_requirements": [
            "Calibrate signed biaxial principal wall strain axes against a fixed chamber orientation frame.",
            "Calibrate an independent same-unit directional embryonic axis-polarity readout separate from scalar wall strain, delivery and somatic progression.",
            "Verify empirically that isotropic scalar wall strain and unoriented anisotropy magnitudes cannot distinguish symmetry loss, axis misorientation and mechanotransduction failure.",
        ],
        "canonical_dimensionless_sampling_cadence": step,
        "channels": [
            {
                "channel": "signed_strain_anisotropy",
                "requirement": "required",
                "role": "signed biaxial principal wall strain difference (principal_strain_x - principal_strain_y)",
                "separates_all_six_pairs_alone": False,
                "separated_pair_count_in_counterexample": 5,
                "price": None,
            },
            {
                "channel": "signed_axis_polarity",
                "requirement": "required",
                "role": "independent same-unit directional embryonic axis-polarity readout",
                "separates_all_six_pairs_alone": False,
                "separated_pair_count_in_counterexample": 5,
                "price": None,
            },
            {
                "channel": "t23_isotropic_wall_strain_only",
                "requirement": "insufficient",
                "role": "scalar mean wall strain (T23/T24) without directional biaxial components",
                "separated_pair_count_in_counterexample": 0,
                "price": None,
            },
            {
                "channel": "abs_strain_anisotropy_only",
                "requirement": "insufficient",
                "role": "unoriented anisotropy magnitude |principal_strain_x - principal_strain_y|",
                "separated_pair_count_in_counterexample": 3,
                "price": None,
            },
            {
                "channel": "abs_axis_polarity_only",
                "requirement": "insufficient",
                "role": "unsigned biological polarity magnitude |signed_axis_polarity|",
                "separated_pair_count_in_counterexample": 4,
                "price": None,
            },
        ],
        "total_price": None,
        "procurement_authorized": False,
        "biological_validation_claim": False,
    }


def mechanical_cue(config_path: Path, output: Path) -> dict:
    """Publish the T34 anisotropic mechanical boundary-cueing and polarity bundle."""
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
        wall_strains = [row["wall_strain"] for row in coupled]
        receipt_ratios = [
            min(1.0, row["deep_receipt_rate"] / (scaling["demand_coefficient"] * row["size"]))
            for row in coupled
        ]

        world_trajectories = {}
        t23_hashes = {}
        trace_errors = {}
        for world in WORLDS:
            obs_rows = _integrate_mechanical_cue(times, wall_strains, receipt_ratios, world, experiment)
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
            trace_err = max(
                abs(row["mean_biaxial_strain"] - row["wall_strain"]) for row in merged_rows
            )
            trace_errors[world] = trace_err
            files[f"trajectory_{world}_{name}.csv"] = csv_bytes(list(TRAJECTORY_COLUMNS), merged_rows)

            orient_sign, alpha, gain = _world_parameters(world, experiment)
            term = merged_rows[-1]
            summary_rows.append({
                "variant": name,
                "world": world,
                "ground_truth_mechanism": MECHANISM_LABELS[world],
                "orientation_sign": orient_sign,
                "anisotropy_fraction": alpha,
                "mechanotransduction_gain": gain,
                "max_mean_strain_trace_error": trace_err,
                "terminal_wall_strain": term["wall_strain"],
                "terminal_signed_bm_gradient": term["signed_bm_gradient"],
                "terminal_signed_axis_polarity": term["signed_axis_polarity"],
                "terminal_abs_axis_polarity": term["abs_axis_polarity"],
            })

        t23_identical = len(set(t23_hashes.values())) == 1
        trace_conserved = all(err <= 1e-14 for err in trace_errors.values())
        t24_sep = _pairwise_separation(world_trajectories, T24_CHANNELS, tol)
        abs_aniso_sep = _pairwise_separation(world_trajectories, ("abs_strain_anisotropy",), tol)
        signed_aniso_sep = _pairwise_separation(world_trajectories, ("signed_strain_anisotropy",), tol)
        abs_pol_sep = _pairwise_separation(world_trajectories, ("abs_axis_polarity",), tol)
        signed_pol_sep = _pairwise_separation(world_trajectories, ("signed_axis_polarity",), tol)
        paired_sep = _pairwise_separation(
            world_trajectories, ("signed_strain_anisotropy", "signed_axis_polarity"), tol,
        )

        # Verify exact antisymmetry (aligned vs orthogonal) and exact zero identity (isotropic vs impaired)
        max_antisymmetry_err = max(
            abs(a["signed_axis_polarity"] + b["signed_axis_polarity"])
            for a, b in zip(
                world_trajectories["anisotropic_aligned"],
                world_trajectories["anisotropic_orthogonal"],
            )
        )
        antisymmetry_exact = max_antisymmetry_err <= 1e-14
        aligned_vs_impaired_tensor_identical = all(
            a["principal_strain_x"] == b["principal_strain_x"]
            and a["principal_strain_y"] == b["principal_strain_y"]
            and a["signed_strain_anisotropy"] == b["signed_strain_anisotropy"]
            for a, b in zip(
                world_trajectories["anisotropic_aligned"],
                world_trajectories["mechanotransduction_impaired"],
            )
        )
        isotropic_vs_impaired_polarity_identical = all(
            a["signed_axis_polarity"] == 0.0 and b["signed_axis_polarity"] == 0.0
            for a, b in zip(
                world_trajectories["isotropic_matched_mean"],
                world_trajectories["mechanotransduction_impaired"],
            )
        )
        term_pol_aligned = world_trajectories["anisotropic_aligned"][-1]["signed_axis_polarity"]

        checks = (
            t23_identical
            and trace_conserved
            and not t24_sep["separates_any_pair"]
            and abs_aniso_sep["separated_pair_count"] == 3
            and signed_aniso_sep["separated_pair_count"] == 5
            and not signed_aniso_sep["separates_all_pairs"]
            and abs_pol_sep["separated_pair_count"] == 4
            and signed_pol_sep["separated_pair_count"] == 5
            and not signed_pol_sep["separates_all_pairs"]
            and paired_sep["separates_all_pairs"]
            and paired_sep["separated_pair_count"] == 6
            and antisymmetry_exact
            and aligned_vs_impaired_tensor_identical
            and isotropic_vs_impaired_polarity_identical
            and term_pol_aligned > tol
        )
        all_checks = all_checks and checks
        variant_reports.append({
            "variant": name,
            "t21_canonical_fluidic_unchanged": True,
            "t23_local_bitwise_identical": t23_identical,
            "t23_local_sha256": t23_hashes["anisotropic_aligned"],
            "mean_strain_trace_conserved": trace_conserved,
            "max_mean_strain_trace_error": max(trace_errors.values()),
            "terminal_signed_axis_polarity": {
                world: world_trajectories[world][-1]["signed_axis_polarity"] for world in WORLDS
            },
            "terminal_abs_axis_polarity": {
                world: world_trajectories[world][-1]["abs_axis_polarity"] for world in WORLDS
            },
            "max_antisymmetry_error": max_antisymmetry_err,
            "aligned_vs_impaired_tensor_bitwise_identical": aligned_vs_impaired_tensor_identical,
            "isotropic_vs_impaired_polarity_bitwise_zero": isotropic_vs_impaired_polarity_identical,
            "t24_channels_separation": t24_sep,
            "abs_anisotropy_only_separation": abs_aniso_sep,
            "signed_anisotropy_only_separation": signed_aniso_sep,
            "abs_polarity_only_separation": abs_pol_sep,
            "signed_polarity_only_separation": signed_pol_sep,
            "paired_signed_tensor_and_polarity_separation": paired_sep,
            "counterexample_verified": checks,
        })

    status = ("dimensionless_software_checks_passed" if all_checks
              else "dimensionless_software_checks_failed")
    report = {
        "schema_version": 1,
        "notice": NOTICE,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "model_family": "anisotropic_mechanical_boundary_cueing_and_axis_polarity_counterexample",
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
        "abs_anisotropy_only_separates_all_pairs": all(
            item["abs_anisotropy_only_separation"]["separates_all_pairs"] for item in variant_reports
        ),
        "signed_anisotropy_only_separates_all_pairs": all(
            item["signed_anisotropy_only_separation"]["separates_all_pairs"] for item in variant_reports
        ),
        "abs_polarity_only_separates_all_pairs": all(
            item["abs_polarity_only_separation"]["separates_all_pairs"] for item in variant_reports
        ),
        "signed_polarity_only_separates_all_pairs": all(
            item["signed_polarity_only_separation"]["separates_all_pairs"] for item in variant_reports
        ),
        "paired_signed_tensor_and_polarity_separates_all_pairs": all(
            item["paired_signed_tensor_and_polarity_separation"]["separates_all_pairs"]
            for item in variant_reports
        ),
        "counterexample_verified": all_checks,
        "mechanical_cue_contract": {
            "patterning_window": [experiment["window_start"], experiment["window_end"]],
            "anisotropy_fraction": experiment["anisotropy_fraction"],
            "bm_accumulation_rate": experiment["bm_accumulation_rate"],
            "bm_decay": experiment["bm_decay"],
            "polarity_rate": experiment["polarity_rate"],
            "polarity_decay": experiment["polarity_decay"],
            "worlds": list(WORLDS),
        },
        "variants": variant_reports,
        "measurement_addendum": _measurement_addendum(step),
        "interpretation": [
            "All T21 fluidics, T23 isotropic wall_strain/wall_damage and T24 three-channel trajectories are bit-for-bit identical across all four worlds (0/6 pairs separated), and mean biaxial strain equals T23 wall_strain to machine precision.",
            "Unoriented anisotropy magnitude separates 3/6 pairs (blind to orthogonal misorientation and mechanotransduction impairment).",
            "Signed biaxial strain anisotropy alone separates 5/6 pairs (blind to anisotropic_aligned vs mechanotransduction_impaired, which share an identical biaxial tensor).",
            "Unsigned polarity magnitude alone separates 4/6 pairs (blind to aligned vs orthogonal and isotropic vs impaired).",
            "Signed axis polarity alone separates 5/6 pairs (blind to isotropic_matched_mean vs mechanotransduction_impaired, both zero).",
            "Only paired signed biaxial wall strain and independent signed biological axis-polarity observation separate all 6/6 world pairs.",
        ],
        "limits": [
            "Every strain, anisotropy, basement-membrane gradient and axis-polarity quantity is an invented dimensionless software construct.",
            "This counterexample is motivated conceptually by peri-implantation mechanobiology (e.g., Mikoshiba et al. 2026) without physiological calibration, material modulus, or mechanistic equivalence.",
            "The addendum does not mutate T24/T25's frozen architecture-discrimination specification or T32/T33 operational addenda.",
            "Both required directional channels require specialist calibration; this fixture establishes no biological assay, hardware reliability, or clinical claim.",
            "All prices remain null; no procurement, external contact, machine control, or biological/clinical gate movement is authorized.",
        ],
    }
    files["mechanical_cue_summary.csv"] = csv_bytes(list(SUMMARY_COLUMNS), summary_rows)
    files["mechanical_cue_report.json"] = json_bytes(report)

    lines = [
        "# Anisotropic mechanical boundary-cueing and axis-polarity counterexample (T34)",
        "",
        NOTICE,
        "",
        "| Variant | Aligned polarity | Orthogonal polarity | Isotropic polarity | Impaired polarity | Trace error | Paired separates 6/6 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for item in variant_reports:
        p = item["terminal_signed_axis_polarity"]
        lines.append(
            f"| {item['variant']} | {p['anisotropic_aligned']:.12f} | "
            f"{p['anisotropic_orthogonal']:.12f} | {p['isotropic_matched_mean']:.12f} | "
            f"{p['mechanotransduction_impaired']:.12f} | {item['max_mean_strain_trace_error']:.2e} | "
            f"{item['paired_signed_tensor_and_polarity_separation']['separates_all_pairs']} |"
        )
    lines.extend([
        "",
        f"t24_channels_separate: {report['t24_channels_separate']}",
        f"abs_anisotropy_only_separates_all_pairs: {report['abs_anisotropy_only_separates_all_pairs']}",
        f"signed_anisotropy_only_separates_all_pairs: {report['signed_anisotropy_only_separates_all_pairs']}",
        f"abs_polarity_only_separates_all_pairs: {report['abs_polarity_only_separates_all_pairs']}",
        f"signed_polarity_only_separates_all_pairs: {report['signed_polarity_only_separates_all_pairs']}",
        f"paired_signed_tensor_and_polarity_separates_all_pairs: {report['paired_signed_tensor_and_polarity_separates_all_pairs']}",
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
