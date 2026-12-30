#!/usr/bin/env python3
"""Deterministic pure-stdlib exporter for the artificial-womb-models 6-Studio Live Explorer.

Generates ``docs/explorer/data/explorer_data.json`` directly from tracked clean-checkout
repository data, Wave F/G SHA-256-pinned Colab summaries, and real ``wombmodels``
computations (zero third-party dependencies, zero ``artifacts/`` access, zero host paths).

Usage:
    PYTHONPATH=src python3 -B scripts/build_explorer_data.py
    PYTHONPATH=src python3 -B scripts/build_explorer_data.py --check
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from wombmodels import (
    common_cause_fault,
    cue_divergence,
    evidence,
    mechanical_cue,
    ovine_handoff_compatibility,
    ovine_observability,
    ovine_partial_support,
    ovine_support_extensions,
    schematics,
    shunt_redistribution,
    station_observability,
    visualizations,
    whole_path_twin,
)
from wombmodels.artifacts import D29_TRACKED_INPUT_PATHS, read_json, sha256
from wombmodels.benchmarks import (
    avascular_diffusion_audit as ada,
    guo_relaxation_audit as gra,
    placental_transport as pt,
)
from wombmodels.engineering import (
    ap_oxygenator_hydraulics as ap3a,
    causal_state_estimation as cse,
    closed_loop_ap_control as clc,
)
from wombmodels.physics import (
    metabolic_partitioning as mp,
    reaction_diffusion as rd,
)

DEFAULT_OUT = ROOT / "docs" / "explorer" / "data" / "explorer_data.json"

NON_CLINICAL_HOBBY_NOTICE = (
    "Personal hobby and learning open research software developed with substantial "
    "assistance from AI coding tools. Every interactive solver and precomputed benchmark "
    "evaluates computational/mathematical model behavior only — never prospective biological "
    "validation, clinical readiness, physiological setpoints, hardware assembly, or "
    "embryo-culture protocols. Complete human gestation, surrogacy replacement, and fewer "
    "congenital defects remain unassessed/undemonstrated (0/5 human transitions demonstrated, "
    "0/3 protected claims demonstrated; independent external specialist review T05/T06 pending)."
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sanitize_floats(obj):
    """Ensure finite JSON-safe values recursively (fail-closed on NaN/Inf)."""
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError(f"Non-finite float encountered during explorer export: {obj!r}")
        return 0.0 if obj == 0.0 else obj
    if isinstance(obj, dict):
        return {str(k): _sanitize_floats(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_floats(v) for v in obj]
    return obj


def _round_compact(val: float, sig: int = 7) -> float:
    if val == 0.0:
        return 0.0
    return float(f"{val:.{sig}g}")


def _verify_roadmap_pins(repo_root: Path) -> tuple[int, bool]:
    rm_path = repo_root / "config" / "program" / "roadmap.json"
    rm = json.loads(rm_path.read_bytes())
    pins: list[tuple[str, str]] = []

    def walk(node):
        if isinstance(node, dict):
            if "sha256" in node:
                rel = node.get("path") or node.get("file") or node.get("rel_path")
                if isinstance(rel, str) and not rel.startswith("artifacts/"):
                    pins.append((rel, str(node["sha256"])))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(rm)
    all_ok = True
    for rel, expected in pins:
        target = repo_root / rel
        if not target.is_file() or _sha256_file(target) != expected:
            all_ok = False
    return len(pins), all_ok


def _build_studio_1(repo_root: Path, tracked_hashes: dict[str, str]) -> dict:
    ev_path = repo_root / "config" / "evidence.json"
    ledger, raw = read_json(ev_path)
    evidence.validate_ledger(ledger)
    tracked_hashes["config/evidence.json"] = sha256(raw)
    summary = evidence._build_atlas_summary(ledger)

    species_buckets: dict[str, list[dict]] = {}
    short_labels: dict[str, str] = {}
    sources_out: list[dict] = []
    for src in ledger["sources"]:
        sp_group = evidence.classify_species_group(src["species"])
        kind = src["kind"]
        fill, stroke, dash, kind_label = evidence._SOURCE_KIND_STYLE[kind]
        short_lbl = evidence._short_source_label(src)
        short_labels[src["id"]] = short_lbl
        species_buckets.setdefault(sp_group, []).append(src)
        sources_out.append({
            "id": src["id"],
            "evidence_md_row": src.get("evidence_md_row"),
            "title": src["title"],
            "short_label": short_lbl,
            "kind": kind,
            "kind_label": kind_label,
            "measured": kind in evidence.MEASURED_SOURCE_KINDS,
            "color_fill": fill,
            "color_stroke": stroke,
            "border_dash": dash,
            "review_tier": src.get("review_tier", "owner_reviewed_external_pending"),
            "species_group": sp_group,
            "species": src["species"],
            "stage_ids": list(src["stage_ids"]),
            "interval": src["interval"],
            "failure_wall": src.get("failure_wall", ""),
            "boundary": src["boundary"],
            "url": src["url"],
        })

    species_order = [
        sp for sp in evidence.SPECIES_GROUP_ORDER if sp in species_buckets
    ] + sorted(sp for sp in species_buckets if sp not in evidence.SPECIES_GROUP_ORDER)

    species_summary = []
    for sp in species_order:
        sp_sources = species_buckets[sp]
        measured_n = sum(1 for s in sp_sources if s["kind"] in evidence.MEASURED_SOURCE_KINDS)
        stages_covered = sorted({sid for s in sp_sources for sid in s["stage_ids"]})
        species_summary.append({
            "species_group": sp,
            "total_sources": len(sp_sources),
            "measured_sources": measured_n,
            "non_measured_sources": len(sp_sources) - measured_n,
            "stages_covered": stages_covered,
            "failure_wall_summary": evidence._summarize_species_failure_walls(
                sp, sp_sources, summary, short_labels
            ),
        })

    schematics_out = []
    for sid, rel in (
        ("v1_platform", "config/schematics/ectogenesis_platform_v1.json"),
        ("v2_early_exchange", "config/schematics/early_exchange_system_v2.json"),
        ("v3_whole_interval", "config/schematics/whole_interval_system_v3.json"),
    ):
        p = repo_root / rel
        layout, sraw = schematics.load_layout(p)
        tracked_hashes[rel] = sha256(sraw)
        schematics_out.append({
            "id": sid,
            "file": rel,
            "title": layout["title"],
            "layout": layout,
            "kind_colors": dict(schematics.KIND_COLORS),
            "connection_styles": {k: {"color": v[0], "dash": v[1]} for k, v in schematics.CONNECTION_STYLES.items()},
        })

    claims_out = [
        {**c, "protected": c["id"] in evidence.PROTECTED_CLAIMS}
        for c in ledger["claims"]
    ]

    return {
        "reviewed_on": ledger["reviewed_on"],
        "review_tier": ledger.get("review_tier", "owner_reviewed_external_pending"),
        "scope": ledger["scope"],
        "summary": summary,
        "stages": ledger["stages"],
        "species_summary": species_summary,
        "sources": sources_out,
        "transitions": ledger["transitions"],
        "claims": claims_out,
        "requirements": ledger["requirements"],
        "schematics": schematics_out,
    }


def _build_studio_2(repo_root: Path, tracked_hashes: dict[str, str]) -> dict:
    # 1. All 13 exact regimes from avascular_diffusion_audit
    regimes_out = []
    for r in ada._build_regime_catalog():
        b = r["bath"]
        regimes_out.append({
            "regime_id": r["regime_id"],
            "species_scope": r["species_scope"],
            "source_tier": r["source_tier"],
            "citation": r["citation"],
            "pressure_note": r["pressure_note"],
            "bath": {
                "c_o2_mM": b.c_o2_mM,
                "c_glc_mM": b.c_glc_mM,
                "c_lac_mM": b.c_lac_mM,
                "c_co2_mM": b.c_co2_mM,
                "po2_mmHg": b.po2_mmHg,
                "pco2_mmHg": b.pco2_mmHg,
                "p_abs_mmHg": b.p_abs_mmHg,
                "p_dry_mmHg": b.p_dry_mmHg,
                "hco3_bath_mM": b.hco3_bath_mM,
                "ph_bath": b.ph_bath,
                "beta_nb_mM_per_pH": b.beta_nb_mM_per_pH,
                "pk1_prime": b.pk1_prime,
                "gauge_pressure_mbar": b.gauge_pressure_mbar,
                "label": b.label,
            },
        })

    # 2. Tracked Aguilera-Castrejon 2021 216-cell morphometry
    ag_raw, ag_summary = ada._load_aguilera_lengths(repo_root)
    tracked_hashes[str(ada.AGUILERA_REL_PATH)] = sha256(ag_raw)

    # 3. Wave G Study 3.1 3D reaction-diffusion summary
    wave_g_rel = "config/colab_studies/wave_g_2026_12_29/study_3_1_3d_diffusion_summary.json"
    wave_g_raw = (repo_root / wave_g_rel).read_bytes()
    tracked_hashes[wave_g_rel] = sha256(wave_g_raw)
    wave_g = json.loads(wave_g_raw)

    # 4. Module 1B niche relaxation benchmark summary
    niche_bench = gra.run_synthetic_verification_and_mechanism_comparison()

    metabolic_presets = {
        name: {
            "vmax_o2_mM_s": kin.vmax_o2_mM_s,
            "km_o2_mM": kin.km_o2_mM,
            "km_glc_ox_mM": kin.km_glc_ox_mM,
            "v_gly_aerobic_mM_s": kin.v_gly_aerobic_mM_s,
            "v_gly_pasteur_mM_s": kin.v_gly_pasteur_mM_s,
            "kp_o2_mM": kin.kp_o2_mM,
            "km_glc_gly_mM": kin.km_glc_gly_mM,
            "rq_ox": kin.rq_ox,
            "beta_buf": kin.beta_buf,
        }
        for name, kin in rd.METABOLIC_DEMAND_PRESETS.items()
    }

    return {
        "reaction_diffusion_regimes": regimes_out,
        "metabolic_presets": metabolic_presets,
        "comparators": {
            "bondarenko_2023": ada.BONDARENKO_PUBLISHED_SUMMARY,
            "aguilera_2021": ag_summary,
            "human_cs5_cs14": {
                "intervals": list(ada.HUMAN_CS5_CS14_INTERVALS),
                "jauniaux_2000": ada.JAUNIAUX_2000_REFERENCE,
            },
        },
        "wave_g_3d_study": {
            "study_id": wave_g["study_id"],
            "compute_provenance": wave_g["compute_provenance"],
            "max_global_carbon_rel_residual": wave_g["max_global_carbon_rel_residual"],
            "stage0_parity": wave_g["stage0_parity"],
            "morphometry": wave_g["study_3_1a_morphometry"],
            "pressure_hyperoxia": wave_g["study_3_1b_pressure_hyperoxia"],
            "heterogeneity_occlusion": wave_g["study_3_1c_heterogeneity_occlusion"],
            "krogh_arrays": wave_g["study_3_1d_krogh_arrays"],
        },
        "niche_mechanics": {
            "guo_methods_geometry": gra.GUO_METHODS_GEOMETRY,
            "guo_reported_scales_s": gra.GUO_REPORTED_SUMMARY_SCALES_S,
            "benchmark_summary": niche_bench,
            "interactive_presets": [
                {
                    "id": "guo_window_truncation_prony2",
                    "label": "Multi-mode Hydrogel (40 s vs 1,000 s Window Truncation)",
                    "description": "Demonstrates how fitting SLS over a 40 s hold truncates slow relaxation modes vs a 1,000 s hold.",
                    "kernel": "prony2",
                    "params": {"g_inf": 0.15, "w1": 0.40, "tau1_s": 14.0, "tau2_s": 280.0, "t_ramp_s": 4.0},
                },
                {
                    "id": "poroelastic_macro_vs_micro",
                    "label": "Poroelastic Drainage Scaling (tau ~ L^2 / D)",
                    "description": "Compares macro compression disc vs local indentation drainage length L.",
                    "kernel": "poroelastic",
                    "params": {"g_inf": 0.20, "length_um": 500.0, "diffusivity_m2_s": 1.0e-9, "t_ramp_s": 4.0},
                },
                {
                    "id": "kww_broad_spectrum",
                    "label": "KWW Stretched Exponential (Broad Spectrum)",
                    "description": "Stretched relaxation exponent beta = 0.55 capturing heterogeneous hydrogel network dynamics.",
                    "kernel": "kww",
                    "params": {"g_inf": 0.18, "tau_s": 45.0, "beta": 0.55, "t_ramp_s": 4.0},
                },
            ],
        },
    }


def _build_studio_3(repo_root: Path, tracked_hashes: dict[str, str]) -> dict:
    # 1. Module 2B clean-checkout identifiability proof suite (T1..T5)
    ident_suite = mp.run_clean_checkout_identifiability_suite()

    # 2. Benchmark 2A real ex-vivo human placental transport outputs (strictly separated regimes)
    fb_rel = str(pt.FAURE_BARDON_REL)
    el_rel = str(pt.ELIESEN_REL)
    ma_rel = str(pt.MANDELBROT_REL)
    ash_rel = str(pt.ASHLEY_REL)
    for rel in (fb_rel, el_rel, ma_rel, ash_rel):
        tracked_hashes[rel] = _sha256_file(repo_root / rel)

    fb = pt.analyze_faure_bardon_open_circuit(repo_root / fb_rel, repo_root=repo_root)
    el = pt.analyze_eliesen_closed_circuit(repo_root / el_rel, repo_root=repo_root)
    ma = pt.analyze_mandelbrot_closed_circuit(repo_root / ma_rel, repo_root=repo_root)
    ash = pt.analyze_ashley_mass_balance(repo_root / ash_rel, repo_root=repo_root)

    # Compact time-series observations from Eliesen & Mandelbrot for plotting
    el_series = pt.load_eliesen_perfusion_csv(repo_root / el_rel, repo_root=repo_root)
    ma_series = pt.load_mandelbrot_perfusion_csv(repo_root / ma_rel, repo_root=repo_root)

    def _compact_closed_study(study_res: dict, raw_loaded) -> dict:
        curves = []
        for s in raw_loaded.series:
            curves.append({
                "label": s["label"],
                "unit": s["unit"],
                "times_min": list(s["times_min"]),
                "c_maternal": list(s["c_maternal"]),
                "c_fetal": list(s["c_fetal"]),
            })
        return {
            "study": study_res["study"],
            "analyte": study_res["analyte"],
            "concentration_unit": study_res["concentration_unit"],
            "regime": study_res["regime"],
            "volume_ratio_grid": study_res["volume_ratio_grid"],
            "per_placenta_fits": study_res["per_placenta_fits"],
            "lopo_cv": study_res["lopo_cv"],
            "ridge_summary": study_res["ridge_summary"],
            "profile_likelihood_ridges": study_res["profile_likelihood_ridges"],
            "system_control_sorption": study_res.get("system_control_sorption"),
            "observed_curves": curves,
        }

    tca_presets = [
        {
            "id": "balanced_midgestation_u13c_glc",
            "label": "Balanced Midgestation [U-13C]Glc (Rank 5 Full vs Rank 3 Reduced)",
            "description": "Nominal 5-parameter TCA partitioning inspired by Solmonson 2022 mouse E9.5-E10.5 tracing.",
            "pyruvate_mid": [0.40, 0.05, 0.05, 0.50],
            "ratios": {"alpha_pdh": 0.65, "phi_pc": 0.15, "phi_unlab_oaa": 0.10, "phi_gln": 0.25, "phi_post_akg": 0.15},
            "co2_labeled_frac": 0.0,
            "pc_oaa_scrambling": 0.5,
        },
        {
            "id": "high_pc_anaplerosis",
            "label": "High Pyruvate Carboxylase Anaplerosis (PC-Dominant)",
            "description": "Elevated PC entry boosts Citrate m+3 / Malate m+3 relative to PDH-only m+2.",
            "pyruvate_mid": [0.30, 0.05, 0.05, 0.60],
            "ratios": {"alpha_pdh": 0.55, "phi_pc": 0.40, "phi_unlab_oaa": 0.05, "phi_gln": 0.15, "phi_post_akg": 0.10},
            "co2_labeled_frac": 0.0,
            "pc_oaa_scrambling": 0.5,
        },
        {
            "id": "pre_vs_post_akgdh_twin_a",
            "label": "Confounded Dilution Twin A (High Gln, Low Post-AKGDH)",
            "description": "Matches Twin B on Cit/Suc/Mal to <1e-14 (same (1-phi_gln)*(1-phi_post_akg)=0.54); ONLY Glutamate separates them!",
            "pyruvate_mid": [0.40, 0.05, 0.05, 0.50],
            "ratios": {"alpha_pdh": 0.65, "phi_pc": 0.15, "phi_unlab_oaa": 0.10, "phi_gln": 0.40, "phi_post_akg": 0.10},
            "co2_labeled_frac": 0.0,
            "pc_oaa_scrambling": 0.5,
        },
        {
            "id": "pre_vs_post_akgdh_twin_b",
            "label": "Confounded Dilution Twin B (Low Gln, High Post-AKGDH)",
            "description": "Exact same (1-0.10)*(1-0.40)=0.54 succinate dilution as Twin A; Cit/Suc/Mal identical, Glutamate diverges!",
            "pyruvate_mid": [0.40, 0.05, 0.05, 0.50],
            "ratios": {"alpha_pdh": 0.65, "phi_pc": 0.15, "phi_unlab_oaa": 0.10, "phi_gln": 0.10, "phi_post_akg": 0.40},
            "co2_labeled_frac": 0.0,
            "pc_oaa_scrambling": 0.5,
        },
    ]

    return {
        "tca_presets": tca_presets,
        "g6p_presets": [
            {
                "id": "direct_hk_plus_ppp_shuffling",
                "label": "Embryo G6P with Non-Oxidative PPP Shuffling (m+4 > m+3)",
                "glucose_mid": [0.42, 0.01, 0.01, 0.01, 0.01, 0.02, 0.52],
                "g6p_mid": [0.48, 0.01, 0.02, 0.03, 0.07, 0.03, 0.36],
            },
            {
                "id": "glycogenolysis_dilution",
                "label": "Heavy Unlabeled Glycogenolysis Dilution",
                "glucose_mid": [0.40, 0.01, 0.01, 0.01, 0.01, 0.02, 0.54],
                "g6p_mid": [0.76, 0.005, 0.005, 0.01, 0.015, 0.005, 0.20],
            },
        ],
        "kinetic_presets": [
            {
                "id": "serial_litter_transfer",
                "label": "Blood -> Placenta -> Embryo (Serial Litter Cohorts)",
                "times_min": [0, 5, 10, 15, 30, 45, 60, 90, 120, 180],
                "params": {"e_inf": 0.55, "k_b": 0.06, "k_bp": 0.045, "gamma_bp": 0.90, "k_pe": 0.035, "gamma_pe": 0.85},
            },
        ],
        "identifiability_theorems": ident_suite,
        "placental_transport": {
            "open_circuit_faure_bardon": {
                "study": fb["study"],
                "regime": fb["regime"],
                "total_csv_rows": fb["total_csv_rows"],
                "n_cotyledons_total": fb["n_cotyledons_total"],
                "group_summaries": fb["group_summaries"],
                "per_cotyledon_fits": fb["per_cotyledon_fits"],
                "physical_limitations": fb["physical_limitations"],
            },
            "closed_circuit_mandelbrot": _compact_closed_study(ma, ma_series),
            "closed_circuit_eliesen": _compact_closed_study(el, el_series),
            "mass_balance_ashley": {
                "study": ash["study"],
                "analyte": ash["analyte"],
                "regime": ash["regime"],
                "n_placentas": ash["n_placentas"],
                "conservation_closed_within_1e12": ash["conservation_closed_within_1e12"],
                "max_conservation_abs_residual_pmol_min_g": ash["max_conservation_abs_residual_pmol_min_g"],
                "cohort_summary": ash["cohort_summary"],
                "per_placenta_mass_balance": ash["per_placenta_mass_balance"],
            },
        },
    }


def _build_studio_4(repo_root: Path, tracked_hashes: dict[str, str]) -> dict:
    s34_rel = "config/colab_studies/wave_f_2026_12_29/study_3_4_pareto_summary.json"
    s34_raw = (repo_root / s34_rel).read_bytes()
    tracked_hashes[s34_rel] = sha256(s34_raw)
    s34 = json.loads(s34_raw)

    pareto_24 = ap3a.run_ap_design_pareto_sweep(blood_flow_mL_min=66.6, cannulation_mode="VAA")
    pareto_28 = ap3a.run_ap_design_pareto_sweep(blood_flow_mL_min=110.4, cannulation_mode="VAA")
    scaling_wall = ap3a.term_vs_periviable_scaling_wall()
    heyer_audit = ap3a.compute_astm_nih(
        delta_pfhb_mg_dL=54.33,
        circuit_volume_mL=55.0,
        hematocrit_pct=30.0,
        blood_flow_mL_min=70.0,
        duration_min=180.0,
        unreplaced_draw_total_mL=5.0,
    )

    profiles_out = {
        pid: {
            "profile_id": p.profile_id,
            "species": p.species,
            "hemoglobin_g_per_dL": p.hemoglobin_g_per_dL,
            "hematocrit_pct": p.hematocrit_pct,
            "p50_ref_mmHg": p.p50_ref_mmHg,
            "hill_n": p.hill_n,
            "ph_ref": p.ph_ref,
            "bohr_dlog10_p50_dph": p.bohr_dlog10_p50_dph,
            "buffer_beta_mM_per_pH": p.buffer_beta_mM_per_pH,
            "haldane_span_mL_per_dL": p.haldane_span_mL_per_dL,
        }
        for pid, p in ap3a.BLOOD_PROFILES.items()
    }
    laws_out = {
        lid: {
            "law_id": law.law_id,
            "citation": law.citation,
            "c_coeff": law.c_coeff,
            "alpha_shear": law.alpha_shear,
            "beta_time": law.beta_time,
        }
        for lid, law in ap3a.HEMOLYSIS_LAWS.items()
    }

    design_presets = [
        {
            "id": "24wk_vaa_pdms_feasible",
            "label": "24-wk Human HbF · VAA · Microfluidic PDMS (E2 Feasible)",
            "description": "Dual-arterial cannulation at 66.6 mL/min keeps ΔP and hemolysis well inside exploratory E2 bounds.",
            "params": {
                "profile": "human_fetal_hbf", "membrane_kind": "microfluidic_pdms",
                "exchange_area_m2": 0.10, "hydraulic_diameter_um": 240.0, "blood_path_length_mm": 50.0,
                "membrane_thickness_um": 40.0, "blood_flow_mL_min": 66.6, "sweep_ratio": 2.0,
                "inlet_po2_mmHg": 19.0, "inlet_pco2_mmHg": 51.0, "cannulation_mode": "VAA",
                "arterial_cannula_id_mm": 1.0, "venous_cannula_id_mm": 1.4, "cannula_length_mm": 35.0,
            },
        },
        {
            "id": "24wk_va_periviable_cliff",
            "label": "24-wk Periviable Cliff (ID = 0.87 mm · VA vs VAA)",
            "description": "At Naseh 2026 536 g scaled arterial ID (0.87 mm), single-artery VA hits 0/7,813 E1 feasibility while VAA preserves 278/7,814.",
            "params": {
                "profile": "human_fetal_hbf", "membrane_kind": "microfluidic_pdms",
                "exchange_area_m2": 0.08, "hydraulic_diameter_um": 200.0, "blood_path_length_mm": 45.0,
                "membrane_thickness_um": 40.0, "blood_flow_mL_min": 66.6, "sweep_ratio": 2.5,
                "inlet_po2_mmHg": 19.0, "inlet_pco2_mmHg": 51.0, "cannulation_mode": "VA",
                "arterial_cannula_id_mm": 0.87, "venous_cannula_id_mm": 1.35, "cannula_length_mm": 35.0,
            },
        },
        {
            "id": "28wk_va_pmp_saturation",
            "label": "28-wk High-Flow VA · Hollow-Fiber PMP (Hemolysis Wall)",
            "description": "At 110.4 mL/min in single-artery VA (0.85 mm ID), wall shear spikes sharply and triggers Giersiepen loop saturation.",
            "params": {
                "profile": "human_fetal_hbf", "membrane_kind": "hollow_fiber_pmp",
                "exchange_area_m2": 0.18, "hydraulic_diameter_um": 300.0, "blood_path_length_mm": 38.0,
                "membrane_thickness_um": 50.0, "blood_flow_mL_min": 110.4, "sweep_ratio": 2.0,
                "inlet_po2_mmHg": 19.0, "inlet_pco2_mmHg": 51.0, "cannulation_mode": "VA",
                "arterial_cannula_id_mm": 0.85, "venous_cannula_id_mm": 1.4, "cannula_length_mm": 40.0,
            },
        },
        {
            "id": "porcine_iso7199_benchtop",
            "label": "Adult Porcine ISO 7199 Benchtop (Schubert 2026 Comparator)",
            "description": "Strictly separated adult porcine blood profile (P50 = 31 mmHg vs fetal HbF 19.5 mmHg).",
            "params": {
                "profile": "adult_porcine_iso7199", "membrane_kind": "hollow_fiber_pmp",
                "exchange_area_m2": 0.13, "hydraulic_diameter_um": 260.0, "blood_path_length_mm": 32.0,
                "membrane_thickness_um": 50.0, "blood_flow_mL_min": 70.0, "sweep_ratio": 2.0,
                "inlet_po2_mmHg": 46.7, "inlet_pco2_mmHg": 45.0, "cannulation_mode": "VAA",
                "arterial_cannula_id_mm": 1.4, "venous_cannula_id_mm": 2.0, "cannula_length_mm": 40.0,
            },
        },
    ]

    return {
        "blood_profiles": profiles_out,
        "hemolysis_laws": laws_out,
        "design_presets": design_presets,
        "pareto_18_grid_24wk": pareto_24,
        "pareto_18_grid_28wk": pareto_28,
        "scaling_wall": scaling_wall,
        "heyer_2025_nih_audit": {
            "citation": "Heyer et al. (2025) PMC12417390 — reproduces Eq. 1 1,000x unit error & 9.091% prime depletion",
            "neonatal_audit": heyer_audit,
        },
        "wave_f_study_3_4a": s34["study_3_4a_module_3a_pareto"],
    }


def _build_studio_5(repo_root: Path, tracked_hashes: dict[str, str]) -> dict:
    t38_rel = "examples/ovine_observability_fixture.json"
    t39_rel = "examples/ovine_handoff_compatibility_fixture.json"
    s32_rel = "config/colab_studies/wave_f_2026_12_29/study_3_2_nuts_identifiability_summary.json"
    s34_rel = "config/colab_studies/wave_f_2026_12_29/study_3_4_pareto_summary.json"
    for rel in (t38_rel, t39_rel, s32_rel, s34_rel):
        tracked_hashes[rel] = _sha256_file(repo_root / rel)

    t38_cfg = json.loads((repo_root / t38_rel).read_bytes())
    t39_cfg = json.loads((repo_root / t39_rel).read_bytes())
    s32 = json.loads((repo_root / s32_rel).read_bytes())
    s34 = json.loads((repo_root / s34_rel).read_bytes())

    fim_full = cse.compute_ovine_fim_and_crlb(t38_cfg)
    fim_drop = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=2)

    multi_fault = clc.run_multi_fault_separation_study(t38_cfg)
    pump_pareto = clc.run_pump_assist_pareto_study(t38_cfg)
    handoff_study = clc.run_handoff_closed_loop_study(t39_cfg)

    # Pair all 6 counterexample configs with their verified Wave F pure-stdlib replays
    replays_by_label = {}
    for rep in s34.get("local_stdlib_counterexample_replays", []):
        replays_by_label[rep["scenario_label"]] = rep
    for rep in s32.get("local_stdlib_ridge_twin_replays", []):
        replays_by_label[rep["scenario_label"]] = rep

    counterexamples = []
    ce_dir = repo_root / "examples" / "colab_counterexamples"
    for p in sorted(ce_dir.glob("*.json")):
        rel = p.relative_to(repo_root).as_posix()
        raw = p.read_bytes()
        tracked_hashes[rel] = sha256(raw)
        cfg = json.loads(raw)
        lbl = cfg["scenario_label"]
        counterexamples.append({
            "file": p.name,
            "scenario_label": lbl,
            "config": cfg,
            "replay": replays_by_label.get(lbl),
        })

    # Compact Study 3.2 (omit bulky raw realized_crn_observations arrays to keep bundle lean)
    s32_compact = {
        "study_id": s32["study_id"],
        "species": s32["species"],
        "compute_provenance": s32["compute_provenance"],
        "stage0_parity": s32["stage0_parity"],
        "key_comparisons": s32["key_comparisons"],
        "cells": s32["cells"],
    }

    return {
        "species_disclaimer": (
            "Synthetic dimensional Ovis aries conditioning fixture (T36–T39, Modules 3B–3C, "
            "Wave F Studies 3.2 & 3.4B). All dimensional units are invented for numerical "
            "conditioning only — NOT measured ovine physiology, NOT clinical setpoints, and "
            "oracle_ground_truth_available_in_deployment = false."
        ),
        "fim_4_regime": fim_full,
        "fim_50pct_dropout": fim_drop,
        "wave_f_study_3_2_nuts": s32_compact,
        "multi_fault_separation": multi_fault,
        "pump_assist_pareto": pump_pareto,
        "t39_handoff_study": handoff_study,
        "ar1_persistence_10k": s34["study_3_4b_module_3c_adversarial_sweep"]["ar1_persistence_sweep_10k"],
        "study_3_4b_landscapes": {
            "total_scenarios_evaluated": s34["study_3_4b_module_3c_adversarial_sweep"]["total_scenarios_evaluated"],
            "t38_landscape_by_policy": s34["study_3_4b_module_3c_adversarial_sweep"]["t38_landscape_by_policy"],
            "t39_landscape_by_world": s34["study_3_4b_module_3c_adversarial_sweep"]["t39_landscape_by_world"],
        },
        "colab_counterexamples": counterexamples,
    }


def _export_trajectory_bundle(
    *,
    bundle_id: str,
    title: str,
    subtitle: str,
    runner,
    config_rel: str,
    repo_root: Path,
    tracked_hashes: dict[str, str],
    keep_axes: tuple[str, ...] | None = None,
    max_points: int = 100,
) -> dict:
    cfg_path = repo_root / config_rel
    tracked_hashes[config_rel] = _sha256_file(cfg_path)
    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td) / bundle_id
        runner(cfg_path, out_dir)
        src = visualizations.load_twin_bundle(out_dir)

    all_axes = list(src["axes"])
    default_axes = list(visualizations._default_axes(all_axes, src["kind"]))
    if keep_axes is not None:
        selected = []
        for ax in default_axes + list(keep_axes):
            if ax in all_axes and ax not in selected:
                selected.append(ax)
        axes = selected
    else:
        axes = all_axes

    palette = list(
        visualizations.EXTENDED_COLORS
        if len(src["series"]) > len(visualizations.COLORS)
        else visualizations.COLORS
    )
    series_out = []
    for item in src["series"]:
        rows = item["rows"]
        n = len(rows)
        if n > max_points:
            stride = max(1, (n - 1) // (max_points - 1))
            idxs = list(range(0, n, stride))
            if idxs[-1] != n - 1:
                idxs.append(n - 1)
            rows = [rows[i] for i in idxs]
        pts = [[_round_compact(float(r[ax]), 6) for ax in axes] for r in rows]
        series_out.append({"name": item["name"], "points": pts})

    out = {
        "id": bundle_id,
        "title": title,
        "subtitle": subtitle,
        "bundle_kind": src["kind"],
        "dimensional": bool(src.get("dimensional", False)),
        "species": src.get("species", "dimensionless_software_fixture"),
        "default_axes": default_axes,
        "axes": axes,
        "colors": palette[: len(series_out)],
        "series": series_out,
    }
    if src.get("dimensional"):
        out["axis_units"] = {ax: src["axis_units"][ax] for ax in axes}
    return out


def _build_studio_6(repo_root: Path, tracked_hashes: dict[str, str]) -> dict:
    dim_keep = (
        "time_s",
        "arterial_pressure_mmHg",
        "venous_pressure_mmHg",
        "umbilical_mL_per_s",
        "effective_exchange_umbilical_mL_per_s",
        "cerebral_mL_per_s",
        "cerebral_do2_mL_per_s",
        "visceral_do2_mL_per_s",
        "arterial_po2_mmHg",
        "arterial_pco2_mmHg",
        "venous_po2_mmHg",
        "effective_umbilical_o2_mL_per_dL",
        "oxygenator_o2_mL_per_s",
        "umbilical_resistance_mmHg_s_per_mL",
    )

    dimensional_specs = [
        (
            "T36_ovine_partial_support",
            "T36 · Ovine Partial Fetal Support",
            "Baseline synthetic dimensional O2/CO2/pressure-flow twin (Ovis aries conditioning units).",
            ovine_partial_support.ovine_partial_support,
            "examples/ovine_partial_support_fixture.json",
            dim_keep,
        ),
        (
            "T37_ovine_support_extensions",
            "T37 · Ovine Support Extensions",
            "Adds event-split R_u(t) clamping, bicarbonate CO2 buffer, cerebral/visceral split, and fetal shunt.",
            ovine_support_extensions.ovine_support_extensions,
            "examples/ovine_support_extensions_fixture.json",
            dim_keep,
        ),
        (
            "T38_ovine_observability",
            "T38 · 4-World Ovine Observability Counterexample",
            "Exact binary64 bulk confounding across isoresistance swap & shunt-vs-fouling worlds.",
            ovine_observability.ovine_observability,
            "examples/ovine_observability_fixture.json",
            dim_keep,
        ),
        (
            "T39_ovine_handoff_compatibility",
            "T39 · 4-World Ovine Handoff Compatibility",
            "Staged vs abrupt vs late vs overshoot support-change handoffs converging to identical post-settle bulk state.",
            ovine_handoff_compatibility.ovine_handoff_compatibility,
            "examples/ovine_handoff_compatibility_fixture.json",
            dim_keep,
        ),
    ]

    dimensionless_specs = [
        (
            "T21_whole_path_twin",
            "T21 · Whole-Path System Twin",
            "Living-interface vs staged vs synthetic replacement variants across early exchange.",
            whole_path_twin.whole_path_twin,
            "examples/whole_path_twin_fixture.json",
            ("dimensionless_time", "bulk_stock", "progression", "size", "capacity_margin", "delivered_flux", "deep_receipt_rate", "reserve"),
        ),
        (
            "T29_common_cause_fault",
            "T29 · Common-Cause Sensor & Actuator Fault",
            "Shared-reference sensor drift and supplement-actuator fault fallback comparison.",
            common_cause_fault.common_cause_fault,
            "examples/common_cause_fault_fixture.json",
            ("dimensionless_time", "controller_reading", "progression", "bulk_stock", "commanded_supplement", "delivered_supplement", "fallback_active", "actuator_isolated"),
        ),
        (
            "T32_station_observability",
            "T32 · Shared-Station Observability",
            "Identical unit-local traces masking queueing vs station outage without operational channels.",
            station_observability.station_observability,
            "examples/station_observability_fixture.json",
            ("dimensionless_time", "wall_strain", "progression", "bulk_stock", "served_fraction", "wall_damage"),
        ),
        (
            "T33_cue_divergence",
            "T33 · Developmental Cue Divergence",
            "Conserved cumulative cue dosing hiding stage-gated cue mistiming vs tissue-use impairment.",
            cue_divergence.cue_divergence,
            "examples/cue_divergence_fixture.json",
            ("dimensionless_time", "cue_level", "lineage_maturation", "competence_gate", "effective_cue", "cumulative_cue_dose"),
        ),
        (
            "T34_mechanical_cue",
            "T34 · Anisotropic Mechanical Cueing",
            "Conserved isotropic mean wall strain masking loss of anisotropy & 90-degree axis misorientation.",
            mechanical_cue.mechanical_cue,
            "examples/mechanical_cue_fixture.json",
            ("dimensionless_time", "signed_strain_anisotropy", "signed_axis_polarity", "mean_biaxial_strain", "principal_strain_x", "principal_strain_y"),
        ),
        (
            "T35_shunt_redistribution",
            "T35 · Shunt Redistribution & Edema Masking",
            "Conserved apparent mass & aggregate receipt masking brain-sparing shunting and edema.",
            shunt_redistribution.shunt_redistribution,
            "examples/shunt_redistribution_fixture.json",
            ("primary_maturation", "visceral_maturation", "edema_fraction", "dimensionless_time", "apparent_mass", "parenchymal_mass", "organ_asymmetry"),
        ),
    ]

    dim_bundles = [
        _export_trajectory_bundle(
            bundle_id=bid,
            title=title,
            subtitle=sub,
            runner=fn,
            config_rel=cfg,
            repo_root=repo_root,
            tracked_hashes=tracked_hashes,
            keep_axes=axes,
        )
        for bid, title, sub, fn, cfg, axes in dimensional_specs
    ]
    dimless_bundles = [
        _export_trajectory_bundle(
            bundle_id=bid,
            title=title,
            subtitle=sub,
            runner=fn,
            config_rel=cfg,
            repo_root=repo_root,
            tracked_hashes=tracked_hashes,
            keep_axes=axes,
        )
        for bid, title, sub, fn, cfg, axes in dimensionless_specs
    ]

    return {
        "notice_dimensional": visualizations.DIMENSIONAL_NOTICE,
        "notice_dimensionless": (
            "Artificial dimensionless software trajectories (T21, T29, T32–T35). "
            "Axes carry zero physical units and imply no biological calibration or clinical relevance."
        ),
        "dimensional_bundles": dim_bundles,
        "dimensionless_bundles": dimless_bundles,
    }


def build_explorer_payload(repo_root: Path = ROOT) -> dict:
    tracked_hashes: dict[str, str] = {}
    pin_count, pins_ok = _verify_roadmap_pins(repo_root)
    if not pins_ok:
        raise RuntimeError("One or more tracked config/program/roadmap.json SHA-256 pins failed verification")

    payload = {
        "schema_version": 1,
        "explorer_id": "artificial-womb-models-live-explorer",
        "guardrails": {
            "biological_gates_advanced": 0,
            "clinical_setpoints": False,
            "procurement_authorized": False,
            "protocol_instruction": False,
            "cross_species_pooling": False,
            "oracle_ground_truth_available_in_deployment": False,
            "simulation_only": True,
            "artifacts_directory_consulted": False,
            "non_clinical_hobby_notice": NON_CLINICAL_HOBBY_NOTICE,
        },
        "studio_1_evidence_atlas": _build_studio_1(repo_root, tracked_hashes),
        "studio_2_diffusion_niche": _build_studio_2(repo_root, tracked_hashes),
        "studio_3_metabolism_placenta": _build_studio_3(repo_root, tracked_hashes),
        "studio_4_ap_oxygenator": _build_studio_4(repo_root, tracked_hashes),
        "studio_5_ovine_control": _build_studio_5(repo_root, tracked_hashes),
        "studio_6_trajectory_3d": _build_studio_6(repo_root, tracked_hashes),
        "provenance": {
            "source_files_sha256": dict(sorted(tracked_hashes.items())),
            "roadmap_pinned_files_count": pin_count,
            "roadmap_pins_verified_clean": pins_ok,
        },
    }
    return _sanitize_floats(payload)


def serialize_payload(payload: dict) -> bytes:
    return (json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return str(path)


def compare_explorer_payloads(
    existing_obj,
    rebuilt_obj,
    *,
    rel_tol: float = 1e-4,
    abs_tol: float = 1e-9,
    max_errors: int = 10,
) -> tuple[list[str], float, int]:
    """Verify exact structural/provenance/non-float identity and bounded cross-runtime float parity.

    CPython 3.12 switched ``sum()`` to compensated summation, shifting derivative-free
    numerical optimizers in ``wombmodels`` by up to ~1e-5 relative compared to CPython
    3.10/3.11 while leaving every SHA-256 provenance pin, schema key, string, integer,
    and boolean byte-identical.
    """
    errors: list[str] = []
    max_rel_diff = 0.0
    float_diff_count = 0

    def walk(a, b, path: str) -> None:
        nonlocal max_rel_diff, float_diff_count
        if len(errors) >= max_errors:
            return
        if type(a) is not type(b):
            errors.append(f"{path}: type mismatch ({type(a).__name__} != {type(b).__name__})")
            return
        if isinstance(a, dict):
            if a.keys() != b.keys():
                missing = sorted(set(b) - set(a))
                extra = sorted(set(a) - set(b))
                errors.append(f"{path}: key mismatch (missing={missing[:5]}, extra={extra[:5]})")
                return
            for k in sorted(a):
                walk(a[k], b[k], f"{path}.{k}")
            return
        if isinstance(a, list):
            if len(a) != len(b):
                errors.append(f"{path}: list length mismatch ({len(a)} != {len(b)})")
                return
            for i, (x, y) in enumerate(zip(a, b)):
                walk(x, y, f"{path}[{i}]")
            return
        if isinstance(a, float):
            if a != b:
                float_diff_count += 1
                denom = max(abs(a), abs(b))
                if denom >= abs_tol:
                    rel = abs(a - b) / denom
                    if rel > max_rel_diff:
                        max_rel_diff = rel
                if not math.isclose(a, b, rel_tol=rel_tol, abs_tol=abs_tol):
                    errors.append(f"{path}: float drift ({a!r} != {b!r})")
            return
        if a != b:
            errors.append(f"{path}: value mismatch ({a!r} != {b!r})")

    walk(existing_obj, rebuilt_obj, "$")
    return errors, max_rel_diff, float_diff_count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build or check deterministic explorer_data.json.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output JSON path.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail if committed file differs structurally, in provenance/non-floats, or beyond cross-runtime float tolerance.",
    )
    parser.add_argument(
        "--strict-bytes",
        action="store_true",
        help="With --check, require exact byte-for-byte SHA-256 identity (same Python/libm runtime).",
    )
    args = parser.parse_args(argv)

    payload = build_explorer_payload(ROOT)
    encoded = serialize_payload(payload)
    digest = sha256(encoded)
    disp = _display_path(args.out)

    if args.check:
        if not args.out.is_file():
            sys.stderr.write(f"FAIL: missing {disp}\n")
            return 1
        existing = args.out.read_bytes()
        if existing == encoded:
            print(f"OK: {disp} exact deterministic match ({len(encoded):,} B, sha256={digest[:16]})")
            return 0
        if args.strict_bytes:
            sys.stderr.write(
                f"FAIL: {disp} byte mismatch (existing={sha256(existing)[:16]} != rebuilt={digest[:16]})\n"
            )
            return 1
        try:
            existing_obj = json.loads(existing.decode("utf-8"))
        except Exception as exc:
            sys.stderr.write(f"FAIL: {disp} is not valid UTF-8 JSON ({exc})\n")
            return 1
        if serialize_payload(existing_obj) != existing:
            sys.stderr.write(f"FAIL: {disp} is not canonically formatted JSON; re-run build_explorer_data.py\n")
            return 1
        errors, max_rel, n_diffs = compare_explorer_payloads(existing_obj, payload)
        if errors:
            sys.stderr.write(
                f"FAIL: {disp} is stale (existing={sha256(existing)[:16]} != rebuilt={digest[:16]}):\n"
            )
            for err in errors:
                sys.stderr.write(f"  - {err}\n")
            return 1
        print(
            f"OK: {disp} verified structurally & numerically equivalent "
            f"({len(existing):,} B; {n_diffs} cross-runtime float diffs, max_rel={max_rel:.2e})"
        )
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(encoded)
    print(f"WROTE: {disp} ({len(encoded):,} B, sha256={digest[:16]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
