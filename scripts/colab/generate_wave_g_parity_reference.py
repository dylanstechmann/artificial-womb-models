"""Pure-stdlib parity reference generator, sanitizer & SHA-256 receipt tool for Wave G.

100% pure Python standard library (zero third-party imports). Generates the exact
pure-stdlib Stage 0 parity reference and 1D denominators uploaded to Colab Study 3.1
(3D coupled reaction-diffusion & villous/Krogh micro-geometry validation of Module 2A),
sanitizes host/VM paths out of tracked JSON summaries, and builds/verifies the
deterministic SHA-256 receipt in ``config/colab_studies/wave_g_2026_12_29/receipt.json``.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path

ROOT_DEFAULT = Path(__file__).resolve().parents[2]
if str(ROOT_DEFAULT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DEFAULT / "src"))

from wombmodels.artifacts import InputError, json_bytes, read_json, sha256  # noqa: E402
from wombmodels.benchmarks import avascular_diffusion_audit as ada  # noqa: E402
from wombmodels.physics import reaction_diffusion as rd  # noqa: E402

WAVE_G_ID = "wave-g-colab-3d-reaction-diffusion-validation-2026-12-29"
MAX_TRACKED_WAVE_G_JSON_BYTES = 250_000

CORE_PINNED_INPUT_PATHS: tuple[str, ...] = (
    "src/wombmodels/physics/reaction_diffusion.py",
    "src/wombmodels/physics/_fitting.py",
    "src/wombmodels/benchmarks/avascular_diffusion_audit.py",
    "config/observations/aguilera_castrejon_2021_length_source_candidate.json",
)

DEFAULT_WAVE_G_TRACKED_PATHS: tuple[str, ...] = (
    "scripts/colab/generate_wave_g_parity_reference.py",
    "scripts/colab/study_3_1_3d_reaction_diffusion.py",
    "config/colab_studies/wave_g_2026_12_29/study_3_1_3d_diffusion_summary.json",
)

WAVE_G_GUARDRAILS: dict[str, object] = {
    "biological_gates_advanced": 0,
    "clinical_setpoints": False,
    "procurement_authorized": False,
    "protocol_instruction": False,
    "cross_species_pooling": False,
    "simulation_only": True,
}

_STRIP_KEYS: frozenset[str] = frozenset({
    "vm_id",
    "workspace_dir",
    "venv_dir",
    "local_path",
    "remote_path",
    "kernel_id",
    "cli_session_name",
    "host_path",
})

_FORBIDDEN_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"/content/"),
    re.compile(r"/workspace(?:/|$)"),
    re.compile(r"/home/[^/\s]+"),
    re.compile(r"/Users/[^/\s]+"),
    re.compile(r"[A-Za-z]:\\"),
    re.compile(r"\bgpu-(?:t4|l4|a100|h100|g4)-[a-z0-9-]+\b"),
)

# 12 pointwise reaction/Jacobian states spanning anoxia, hypoxia, normoxia, and glucose depletion
POINTWISE_REACTION_STATES: tuple[tuple[float, float, str], ...] = (
    (0.0, 0.0, "nominal"),
    (0.0, 5.5, "nominal"),
    (1e-4, 5.5, "nominal"),
    (0.005, 5.5, "nominal"),
    (0.025, 5.5, "nominal"),
    (0.203, 22.2, "nominal"),
    (0.005, 0.25, "nominal"),
    (0.015, 0.50, "nominal"),
    (0.50, 44.4, "nominal"),
    (0.002, 1.0, "low"),
    (0.050, 10.0, "high"),
    (0.950, 44.4, "high"),
)

# 20 Davenport pH states spanning physiological, hypercapnic, and severe lactic acidosis
DAVENPORT_PH_STATES: tuple[tuple[float, float, float, float], ...] = (
    # (c_co2_mM, delta_lac_mM, hco3_bath_mM, ph_bath)
    (1.096, 0.0, 24.0, 7.440),
    (1.096, 2.0, 24.0, 7.440),
    (1.096, 5.0, 24.0, 7.440),
    (1.096, 10.0, 24.0, 7.440),
    (1.096, 18.0, 24.0, 7.440),
    (1.096, 26.0, 24.0, 7.440),
    (1.500, 0.0, 24.0, 7.440),
    (1.500, 6.0, 24.0, 7.440),
    (1.500, 12.0, 24.0, 7.440),
    (2.200, 0.0, 24.0, 7.440),
    (2.200, 10.0, 24.0, 7.440),
    (3.500, 15.0, 24.0, 7.440),
    (1.1628, 0.0, 24.0, 7.4146),
    (1.1628, 4.0, 24.0, 7.4146),
    (1.1628, 9.5, 24.0, 7.4146),
    (1.615, 0.0, 24.0, 7.272),
    (1.615, 5.0, 24.0, 7.272),
    (1.615, 11.0, 24.0, 7.272),
    (0.800, -1.0, 24.0, 7.440),
    (5.000, 30.0, 24.0, 7.440),
)

KEY_CRITICAL_RADII_REGIMES: tuple[str, ...] = (
    "mouse_bondarenko_20pct_0mbar",
    "mouse_aguilera_5pct_5mbar",
    "mouse_aguilera_13pct_5mbar",
    "mouse_aguilera_21pct_5mbar",
    "mouse_lokshtanov_preprint_40pct_22mM_5mbar",
    "mouse_lokshtanov_preprint_80pct_33mM_5mbar",
    "mouse_lokshtanov_preprint_95pct_44mM_5mbar",
    "mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2",
    "mouse_counterfactual_hyperbaric_21pct_6p5psi_scaled_co2",
    "human_jauniaux_17p9mmHg_5p5mM",
    "human_jauniaux_15mmHg_5p5mM",
    "human_jauniaux_25mmHg_5p5mM",
)


def _strip_forbidden_keys(obj: object) -> object:
    if isinstance(obj, Mapping):
        out: dict[str, object] = {}
        for k, v in obj.items():
            ks = str(k)
            if ks in _STRIP_KEYS:
                continue
            out[ks] = _strip_forbidden_keys(v)
        return out
    if isinstance(obj, list):
        return [_strip_forbidden_keys(v) for v in obj]
    if isinstance(obj, tuple):
        return [_strip_forbidden_keys(v) for v in obj]
    return obj


def _assert_no_forbidden_strings_or_nonfinite(obj: object, path: str = "$") -> None:
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            ks = str(k)
            if ks in _STRIP_KEYS:
                raise InputError(f"Forbidden host/VM key {ks!r} at {path}")
            for pat in _FORBIDDEN_PATH_PATTERNS:
                if pat.search(ks):
                    raise InputError(
                        f"Forbidden host/Colab path pattern {pat.pattern!r} matched key {ks!r} at {path}"
                    )
            _assert_no_forbidden_strings_or_nonfinite(v, f"{path}.{ks}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            _assert_no_forbidden_strings_or_nonfinite(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        for pat in _FORBIDDEN_PATH_PATTERNS:
            if pat.search(obj):
                raise InputError(f"Forbidden host/Colab path pattern {pat.pattern!r} matched at {path}")
    elif isinstance(obj, float):
        if not math.isfinite(obj):
            raise InputError(f"Non-finite float {obj!r} at {path}")


def _assert_wave_g_guardrails(payload: Mapping[str, object]) -> None:
    guard = payload.get("guardrails")
    if not isinstance(guard, Mapping):
        raise InputError("Missing required 'guardrails' mapping")
    for k, expected in WAVE_G_GUARDRAILS.items():
        actual = guard.get(k)
        if type(actual) is not type(expected) or actual != expected:
            raise InputError(f"Guardrail {k!r} must equal {expected!r}, got {actual!r}")


def sanitize_wave_g_payload(payload: Mapping[str, object]) -> dict[str, object]:
    """Strip forbidden VM/host keys, reject path leaks/non-finite numbers, and enforce guardrails."""
    cleaned = _strip_forbidden_keys(dict(payload))
    assert isinstance(cleaned, dict)
    _assert_wave_g_guardrails(cleaned)
    _assert_no_forbidden_strings_or_nonfinite(cleaned)
    return cleaned


def _bath_to_dict(bath: rd.BathConditions) -> dict[str, object]:
    return asdict(bath)


def _mouse_krogh_bath(base_mouse_bath: rd.BathConditions, po2_mmHg: float, label: str) -> rd.BathConditions:
    """Build strictly mouse-track capillary bath preserving 5 mbar CO2/pH and 22.2 mM Glc."""
    c_o2 = rd.ALPHA_O2_MM_PER_MMHG * po2_mmHg
    bath = rd.BathConditions(
        c_o2_mM=c_o2,
        c_glc_mM=base_mouse_bath.c_glc_mM,
        c_lac_mM=base_mouse_bath.c_lac_mM,
        c_co2_mM=base_mouse_bath.c_co2_mM,
        p_abs_mmHg=base_mouse_bath.p_abs_mmHg,
        p_dry_mmHg=base_mouse_bath.p_dry_mmHg,
        po2_mmHg=po2_mmHg,
        pco2_mmHg=base_mouse_bath.pco2_mmHg,
        hco3_bath_mM=base_mouse_bath.hco3_bath_mM,
        ph_bath=base_mouse_bath.ph_bath,
        beta_nb_mM_per_pH=base_mouse_bath.beta_nb_mM_per_pH,
        pk1_prime=base_mouse_bath.pk1_prime,
        gauge_pressure_mbar=base_mouse_bath.gauge_pressure_mbar,
        label=label,
    )
    bath.validate()
    return bath


def build_wave_g_parity_reference(repo_root: Path) -> dict[str, object]:
    """Generate exact pure-stdlib Module 2A parity targets and 1D denominators for Study 3.1."""
    root = repo_root.resolve()
    regimes_raw = ada._build_regime_catalog()
    regimes_by_id: dict[str, dict[str, object]] = {}
    regimes_out: list[dict[str, object]] = []
    for entry in regimes_raw:
        rid = str(entry["regime_id"])
        bath: rd.BathConditions = entry["bath"]
        rec = {
            "regime_id": rid,
            "species_scope": str(entry["species_scope"]),
            "source_tier": str(entry["source_tier"]),
            "citation": str(entry["citation"]),
            "pressure_note": str(entry["pressure_note"]),
            "bath": _bath_to_dict(bath),
        }
        regimes_out.append(rec)
        regimes_by_id[rid] = entry

    # 1. Pointwise reaction & Jacobian probes (Stage 0A)
    rxn_probes: list[dict[str, object]] = []
    for c_o2, c_glc, preset in POINTWISE_REACTION_STATES:
        kin = rd.METABOLIC_DEMAND_PRESETS[preset]
        q_o2, q_gly, dqo_do, dqo_dg, dnglc_do, dnglc_dg = rd._reaction_rates_and_jacobian(c_o2, c_glc, kin)
        rxn_probes.append({
            "c_o2_mM": c_o2,
            "c_glc_mM": c_glc,
            "preset": preset,
            "q_o2": q_o2,
            "q_gly": q_gly,
            "dq_o2_do2": dqo_do,
            "dq_o2_dglc": dqo_dg,
            "dnglc_do2": dnglc_do,
            "dnglc_dglc": dnglc_dg,
        })

    # 2. Davenport pH probes (Stage 0A)
    ph_probes: list[dict[str, object]] = []
    for c_co2, dlac, hco3_b, ph_b in DAVENPORT_PH_STATES:
        ph_val, abs_res = rd.solve_davenport_ph(
            c_co2,
            dlac,
            hco3_bath_mM=hco3_b,
            ph_bath=ph_b,
            beta_nb_mM_per_pH=rd.DEFAULT_BETA_NB_MM_PER_PH,
            pk1_prime=rd.PK1_PRIME_37C,
        )
        ph_probes.append({
            "c_co2_mM": c_co2,
            "delta_lac_mM": dlac,
            "hco3_bath_mM": hco3_b,
            "ph_bath": ph_b,
            "ph": ph_val,
            "abs_residual": abs_res,
        })

    # 3. Stage 0 analytic baselines (0B & 0C)
    d_o2 = rd.DEFAULT_D_O2_M2_S
    c_bath_0 = 0.203
    r_out_0 = 200e-6
    q0_0 = 0.015
    zeroth_out: dict[str, dict[str, object]] = {}
    for geom, gname in ((0, "slab"), (1, "cylinder"), (2, "sphere")):
        r_sample = [r_out_0 * k / 4.0 for k in range(5)]
        prof = rd.analytic_zeroth_order(r_sample, r_out_0, c_bath_0, d_o2, q0_0, geom)
        zeroth_out[gname] = {
            "geometry": geom,
            "r_outer_m": r_out_0,
            "c_bath_mM": c_bath_0,
            "d_m2_s": d_o2,
            "q0_mM_s": q0_0,
            "r_sample_m": r_sample,
            "c_sample_mM": prof,
            "center_c_mM": prof[0],
        }

    k1_sph = 0.5
    r_sample_1 = [r_out_0 * k / 4.0 for k in range(5)]
    prof_1, phi_1, eta_1 = rd.analytic_first_order_sphere(r_sample_1, r_out_0, c_bath_0, d_o2, k1_sph)
    r_cap_k = 5e-6
    r_krogh_k = 60e-6
    q0_k = 0.025
    r_sample_k = [r_cap_k + (r_krogh_k - r_cap_k) * k / 4.0 for k in range(5)]
    prof_k = rd.analytic_krogh_erlang_cylinder(r_sample_k, r_cap_k, r_krogh_k, c_bath_0, d_o2, q0_k)

    stage0_analytic = {
        "zeroth_order": zeroth_out,
        "first_order_sphere": {
            "r_outer_m": r_out_0,
            "c_bath_mM": c_bath_0,
            "d_m2_s": d_o2,
            "k1_per_s": k1_sph,
            "thiele_phi": phi_1,
            "eta_exact": eta_1,
            "r_sample_m": r_sample_1,
            "c_sample_mM": prof_1,
            "center_c_mM": prof_1[0],
        },
        "krogh_erlang_cylinder": {
            "r_cap_m": r_cap_k,
            "r_krogh_m": r_krogh_k,
            "c_cap_mM": c_bath_0,
            "d_m2_s": d_o2,
            "q0_mM_s": q0_k,
            "r_sample_m": r_sample_k,
            "c_sample_mM": prof_k,
            "outer_c_mM": prof_k[-1],
        },
    }

    # 4. Stage 0D coupled nonlinear 1D sphere references (n_cells = 128, beta_buf = 0.0 and 0.5)
    bath_m21: rd.BathConditions = regimes_by_id["mouse_aguilera_21pct_5mbar"]["bath"]
    kin_nom_b0 = rd.METABOLIC_DEMAND_PRESETS["nominal"]
    kin_nom_b05 = rd.kinetics_with_beta_buf(kin_nom_b0, 0.5)
    nl_1d_sphere: dict[str, dict[str, object]] = {}
    for r_um in (200, 300):
        sol_b0 = rd.solve_steady_state(
            r_outer_m=r_um * 1e-6,
            bath=bath_m21,
            kinetics=kin_nom_b0,
            geometry=2,
            n_cells=128,
        )
        sol_b05 = rd.solve_steady_state(
            r_outer_m=r_um * 1e-6,
            bath=bath_m21,
            kinetics=kin_nom_b05,
            geometry=2,
            n_cells=128,
        )
        nl_1d_sphere[f"r_{r_um}um"] = {
            "r_outer_m": r_um * 1e-6,
            "n_cells": 128,
            "regime_id": "mouse_aguilera_21pct_5mbar",
            "min_o2_mM": float(sol_b05["min_o2_mM"]),
            "min_glc_mM": float(sol_b05["min_glc_mM"]),
            "max_lac_mM": float(sol_b05["max_lac_mM"]),
            "max_co2_beta0_mM": float(sol_b0["max_co2_mM"]),
            "max_co2_beta05_mM": float(sol_b05["max_co2_mM"]),
            "min_ph_beta0": float(sol_b0["min_ph"]),
            "min_ph_beta05": float(sol_b05["min_ph"]),
            "hypoxic_volume_fraction": float(sol_b05["hypoxic_volume_fraction"]),
            "total_surface_fluxes_beta05": dict(sol_b05["total_surface_fluxes_mol_per_s"]),
            "carbon_balance_rel_residual": float(sol_b05["carbon_conservation"]["total_surface_rel_residual"]),
        }

    # 5. 1D critical radii across slab (0), cylinder (1), sphere (2) for key regimes (n_cells = 48, tol_rel = 1e-4)
    crit_1d: dict[str, dict[str, dict[str, float | None]]] = {}
    for rid in KEY_CRITICAL_RADII_REGIMES:
        bath: rd.BathConditions = regimes_by_id[rid]["bath"]
        geoms = (0, 1, 2) if rid in ("mouse_aguilera_21pct_5mbar", "human_jauniaux_17p9mmHg_5p5mM") else (1, 2)
        gmap: dict[str, dict[str, float | None]] = {}
        for g in geoms:
            gname = {0: "slab", 1: "cylinder", 2: "sphere"}[g]
            res = rd.find_critical_radii_four_thresholds(
                bath=bath,
                kinetics_beta0=kin_nom_b0,
                geometry=g,
                r_min_m=10e-6,
                r_max_m=5000e-6,
                n_cells=48,
                tol_rel=1e-4,
            )
            gmap[gname] = {
                "r_o2_um": None if res["r_o2_m"] is None else res["r_o2_m"] * 1e6,
                "r_lac_um": None if res["r_lac_m"] is None else res["r_lac_m"] * 1e6,
                "r_ph_beta0_um": None if res["r_ph_beta0_m"] is None else res["r_ph_beta0_m"] * 1e6,
                "r_ph_beta05_um": None if res["r_ph_beta05_m"] is None else res["r_ph_beta05_m"] * 1e6,
            }
        # Also store Module 2A exact n_cells=24 spherical values for direct benchmark provenance
        res_m2a = rd.find_critical_radii_four_thresholds(
            bath=bath,
            kinetics_beta0=kin_nom_b0,
            geometry=2,
            r_min_m=10e-6,
            r_max_m=5000e-6,
            n_cells=24,
            tol_rel=1e-3,
        )
        gmap["sphere_m2a_n24"] = {
            "r_o2_um": None if res_m2a["r_o2_m"] is None else res_m2a["r_o2_m"] * 1e6,
            "r_lac_um": None if res_m2a["r_lac_m"] is None else res_m2a["r_lac_m"] * 1e6,
            "r_ph_beta0_um": None if res_m2a["r_ph_beta0_m"] is None else res_m2a["r_ph_beta0_m"] * 1e6,
            "r_ph_beta05_um": None if res_m2a["r_ph_beta05_m"] is None else res_m2a["r_ph_beta05_m"] * 1e6,
        }
        crit_1d[rid] = gmap

    # 6. Morphometry anchors (Aguilera-Castrejon 2021 tracked 216 cells, Bondarenko 2023, Human CS5-CS14)
    _, ag_data = ada._load_aguilera_lengths(root)
    morphometry = {
        "bondarenko_2023": dict(ada.BONDARENKO_PUBLISHED_SUMMARY),
        "aguilera_2021": ag_data,
        "human_cs5_cs14": [dict(row) for row in ada.HUMAN_CS5_CS14_INTERVALS],
        "jauniaux_2000": dict(ada.JAUNIAUX_2000_REFERENCE),
    }

    # 7. Strictly species-separated 1D circular Krogh baselines (Study 3.1D)
    human_cap_bath = rd.direct_po2_bath(
        po2_mmHg=30.0,
        pco2_mmHg=38.0,
        c_glc_mM=5.5,
        c_lac_mM=1.0,
        label="Human capillary reference 30 mmHg / 5.5 mM Glc / 38 mmHg pCO2",
    )
    mouse_cap_bath = _mouse_krogh_bath(
        bath_m21,
        po2_mmHg=50.0,
        label="Mouse capillary reference 50 mmHg / 22.2 mM Glc / 35.83 mmHg pCO2 (5 mbar)",
    )
    krogh_baselines: dict[str, dict[str, object]] = {}
    for track_key, species, cap_bath, axial_hi, axial_lo in (
        ("human_capillary_track", "Homo sapiens", human_cap_bath, 40.0, 18.0),
        ("mouse_capillary_track", "Mus musculus", mouse_cap_bath, 60.0, 25.0),
    ):
        by_rk: dict[str, dict[str, object]] = {}
        for rk_um in (40, 60, 80):
            sol_k = rd.solve_steady_state(
                r_inner_m=5e-6,
                r_outer_m=rk_um * 1e-6,
                bath=cap_bath,
                kinetics=kin_nom_b05,
                geometry=1,
                n_cells=64,
            )
            by_rk[str(rk_um)] = {
                "r_cap_um": 5.0,
                "r_krogh_um": float(rk_um),
                "min_o2_mM": float(sol_k["min_o2_mM"]),
                "min_glc_mM": float(sol_k["min_glc_mM"]),
                "max_lac_mM": float(sol_k["max_lac_mM"]),
                "max_co2_mM": float(sol_k["max_co2_mM"]),
                "min_ph": float(sol_k["min_ph"]),
                "hypoxic_volume_fraction": float(sol_k["hypoxic_volume_fraction"]),
                "carbon_balance_rel_residual": float(sol_k["carbon_conservation"]["total_surface_rel_residual"]),
            }
        krogh_baselines[track_key] = {
            "species": species,
            "bath": _bath_to_dict(cap_bath),
            "axial_po2_gradient_mmHg": [axial_hi, axial_lo],
            "by_r_krogh_um": by_rk,
        }

    ref: dict[str, object] = {
        "schema_version": 1,
        "wave_id": WAVE_G_ID,
        "guardrails": dict(WAVE_G_GUARDRAILS),
        "constants": {
            "ALPHA_O2_MM_PER_MMHG": rd.ALPHA_O2_MM_PER_MMHG,
            "ALPHA_CO2_MM_PER_MMHG": rd.ALPHA_CO2_MM_PER_MMHG,
            "P_H2O_37C_MMHG": rd.P_H2O_37C_MMHG,
            "PK1_PRIME_37C": rd.PK1_PRIME_37C,
            "ATM_MMHG": rd.ATM_MMHG,
            "MBAR_TO_MMHG": rd.MBAR_TO_MMHG,
            "PSI_TO_MBAR": rd.PSI_TO_MBAR,
            "DEFAULT_HCO3_BATH_MM": rd.DEFAULT_HCO3_BATH_MM,
            "DEFAULT_BETA_NB_MM_PER_PH": rd.DEFAULT_BETA_NB_MM_PER_PH,
            "DEFAULT_D_O2_M2_S": rd.DEFAULT_D_O2_M2_S,
            "DEFAULT_D_GLC_M2_S": rd.DEFAULT_D_GLC_M2_S,
            "DEFAULT_D_LAC_M2_S": rd.DEFAULT_D_LAC_M2_S,
            "DEFAULT_D_CO2_M2_S": rd.DEFAULT_D_CO2_M2_S,
            "DEFAULT_O2_HYPOXIA_THRESHOLD_MM": rd.DEFAULT_O2_HYPOXIA_THRESHOLD_MM,
            "DEFAULT_GLC_DEPLETION_THRESHOLD_MM": rd.DEFAULT_GLC_DEPLETION_THRESHOLD_MM,
            "DEFAULT_LAC_TOXICITY_THRESHOLD_MM": rd.DEFAULT_LAC_TOXICITY_THRESHOLD_MM,
            "DEFAULT_PH_ACIDOSIS_THRESHOLD": rd.DEFAULT_PH_ACIDOSIS_THRESHOLD,
        },
        "metabolic_presets": {k: asdict(v) for k, v in rd.METABOLIC_DEMAND_PRESETS.items()},
        "regimes": regimes_out,
        "pointwise_reaction_probes": rxn_probes,
        "davenport_ph_probes": ph_probes,
        "stage0_analytic": stage0_analytic,
        "stage0_nonlinear_1d_sphere": nl_1d_sphere,
        "critical_radii_1d": crit_1d,
        "morphometry": morphometry,
        "krogh_1d_baselines": krogh_baselines,
    }
    _assert_no_forbidden_strings_or_nonfinite(ref)
    return ref


def _validate_contained_regular_file(repo_root: Path, resolved_root: Path, rel: str) -> Path:
    rel_p = Path(rel)
    if rel_p.is_absolute() or ".." in rel_p.parts or not rel_p.parts:
        raise InputError(f"Unsafe relative path in Wave G receipt: {rel!r}")
    path = repo_root / rel_p
    if path.is_symlink() or any(
        parent.is_symlink()
        for parent in path.parents
        if parent != repo_root and repo_root in parent.parents
    ):
        raise InputError(f"Symlink path not permitted in Wave G receipt: {rel!r}")
    resolved_path = path.resolve(strict=False)
    if not resolved_path.is_relative_to(resolved_root):
        raise InputError(f"Path escapes repository root: {rel!r}")
    if not path.is_file():
        raise InputError(f"Missing or non-regular file: {rel!r}")
    return path


def build_wave_g_receipt(
    repo_root: Path,
    tracked_rel_paths: Sequence[str] = DEFAULT_WAVE_G_TRACKED_PATHS,
) -> dict[str, object]:
    """Build deterministic, timestamp-free, host-path-free SHA-256 receipt for Wave G files."""
    resolved_root = repo_root.resolve()
    tracked_hashes: dict[str, dict[str, object]] = {}
    for rel in sorted(set(tracked_rel_paths)):
        path = _validate_contained_regular_file(repo_root, resolved_root, rel)
        raw = path.read_bytes()
        tracked_hashes[rel] = {
            "sha256": sha256(raw),
            "bytes": len(raw),
        }

    core_hashes: dict[str, dict[str, object]] = {}
    for rel in sorted(CORE_PINNED_INPUT_PATHS):
        path = _validate_contained_regular_file(repo_root, resolved_root, rel)
        raw = path.read_bytes()
        core_hashes[rel] = {
            "sha256": sha256(raw),
            "bytes": len(raw),
        }

    receipt: dict[str, object] = {
        "schema_version": 1,
        "wave_id": WAVE_G_ID,
        "kind": "external_colab_3d_reaction_diffusion_receipt",
        "guardrails": dict(WAVE_G_GUARDRAILS),
        "tracked_wave_g_files": tracked_hashes,
        "pinned_core_stdlib_inputs": core_hashes,
    }
    _assert_no_forbidden_strings_or_nonfinite(receipt)
    return receipt


def verify_wave_g_receipt(repo_root: Path, receipt_path: Path) -> dict[str, object]:
    """Strictly verify every SHA-256 digest, containment rule, size cap, and guardrail in a Wave G receipt."""
    receipt, raw = read_json(receipt_path)
    if not isinstance(receipt, dict):
        raise InputError("Wave G receipt must be a JSON object")
    schema_version = receipt.get("schema_version")
    if type(schema_version) is not int or schema_version != 1:
        raise InputError(f"Wave G receipt schema_version must be 1, got {schema_version!r}")
    if receipt.get("wave_id") != WAVE_G_ID:
        raise InputError(f"Wave G receipt wave_id mismatch: {receipt.get('wave_id')!r}")
    if receipt.get("kind") != "external_colab_3d_reaction_diffusion_receipt":
        raise InputError(f"Wave G receipt kind mismatch: {receipt.get('kind')!r}")
    _assert_wave_g_guardrails(receipt)
    _assert_no_forbidden_strings_or_nonfinite(receipt)
    raw_lower = raw.lower()
    if b"timestamp" in raw_lower or b"created_at" in raw_lower or b"generated_at" in raw_lower:
        raise InputError("Wave G receipt must remain deterministic and omit timestamps")

    tracked = receipt.get("tracked_wave_g_files")
    core = receipt.get("pinned_core_stdlib_inputs")
    if not isinstance(tracked, dict) or not isinstance(core, dict):
        raise InputError("Wave G receipt missing tracked_wave_g_files or pinned_core_stdlib_inputs")
    missing_core = [k for k in CORE_PINNED_INPUT_PATHS if k not in core]
    if missing_core:
        raise InputError(f"Wave G receipt missing required core pinned inputs: {', '.join(missing_core)}")
    missing_tracked = [k for k in DEFAULT_WAVE_G_TRACKED_PATHS if k not in tracked]
    if missing_tracked:
        raise InputError(f"Wave G receipt missing required tracked Wave G files: {', '.join(missing_tracked)}")

    mismatches: list[str] = []
    resolved_root = repo_root.resolve()
    total_tracked_json_bytes = len(raw)

    for section_name, mapping in (("tracked", tracked), ("core", core)):
        for rel, info in sorted(mapping.items()):
            if not isinstance(info, Mapping):
                mismatches.append(f"{section_name}:{rel}:invalid_entry")
                continue
            try:
                path = _validate_contained_regular_file(repo_root, resolved_root, str(rel))
            except InputError as exc:
                mismatches.append(f"{section_name}:{rel}:{exc}")
                continue
            file_raw = path.read_bytes()
            if sha256(file_raw) != info.get("sha256") or len(file_raw) != info.get("bytes"):
                mismatches.append(f"{section_name}:{rel}:sha256_mismatch")
            if section_name == "tracked" and str(rel).endswith(".json"):
                total_tracked_json_bytes += len(file_raw)

    if total_tracked_json_bytes >= MAX_TRACKED_WAVE_G_JSON_BYTES:
        mismatches.append(
            f"json_budget_exceeded:{total_tracked_json_bytes}>={MAX_TRACKED_WAVE_G_JSON_BYTES}"
        )

    if mismatches:
        raise InputError(f"Wave G receipt verification failed: {', '.join(mismatches)}")
    return {
        "all_files_match": True,
        "tracked_files_verified": len(tracked),
        "core_inputs_verified": len(core),
        "total_tracked_json_bytes": total_tracked_json_bytes,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pure-stdlib Wave G Colab parity reference & receipt helper.")
    parser.add_argument("--root", type=Path, default=ROOT_DEFAULT, help="Repository root directory")
    parser.add_argument("--generate-ref", type=Path, help="Write Stage 0 parity_reference_wave_g.json to this path")
    parser.add_argument(
        "--sanitize-summary",
        nargs=2,
        metavar=("IN_JSON", "OUT_JSON"),
        type=Path,
        help="Sanitize a Colab summary JSON and write compact canonical JSON",
    )
    parser.add_argument("--build-receipt", action="store_true", help="Build Wave G receipt.json")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("config/colab_studies/wave_g_2026_12_29/receipt.json"),
        help="Output path for --build-receipt",
    )
    parser.add_argument("--verify-receipt", type=Path, help="Verify an existing Wave G receipt.json")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    if args.generate_ref is not None:
        ref = build_wave_g_parity_reference(root)
        args.generate_ref.parent.mkdir(parents=True, exist_ok=True)
        raw = json_bytes(ref)
        args.generate_ref.write_bytes(raw)
        print(f"Wrote Wave G parity reference ({len(raw)} B, sha256={sha256(raw)[:16]})")

    if args.sanitize_summary is not None:
        in_path, out_path = args.sanitize_summary
        payload, _ = read_json(in_path)
        if not isinstance(payload, dict):
            raise SystemExit("Summary JSON must be an object")
        cleaned = sanitize_wave_g_payload(payload)
        raw = json_bytes(cleaned)
        if len(raw) >= MAX_TRACKED_WAVE_G_JSON_BYTES:
            raise SystemExit(f"Sanitized summary exceeds {MAX_TRACKED_WAVE_G_JSON_BYTES} B: {len(raw)} B")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(raw)
        print(f"Wrote sanitized summary ({len(raw)} B, sha256={sha256(raw)[:16]})")

    if args.build_receipt:
        receipt = build_wave_g_receipt(root)
        out_path = args.out if args.out.is_absolute() else root / args.out
        out_path.parent.mkdir(parents=True, exist_ok=True)
        raw = json_bytes(receipt)
        out_path.write_bytes(raw)
        print(f"Wrote Wave G receipt ({len(raw)} B, sha256={sha256(raw)[:16]})")

    if args.verify_receipt is not None:
        res = verify_wave_g_receipt(root, args.verify_receipt)
        print(json.dumps(res, sort_keys=True))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
