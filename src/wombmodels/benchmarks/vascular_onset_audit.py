"""Module 2C Benchmark Runner: Early Vascular-Onset & Perfusion-Diffusion-Shear-Starling Audit.

Authorized under Decision D29 (living subpackage ``src/wombmodels/benchmarks/``;
100% Python standard library, Python 3.10+ compatible, zero third-party
dependencies). Runs cleanly on a fresh checkout using only tracked repository
anchors (never consulting ``artifacts/``):

1. ``config/observations/aguilera_castrejon_2021_length_source_candidate.json``
   (``Mus musculus``, 216 individual E8.5-E11 embryo lengths across 8 groups)
2. ``config/observations/assali_1960_fetal_oxygen_uptake_candidate.json``
   (``Homo sapiens``, 16 early-human 14-28 wk oxygen-consumption records)
3. ``config/source_inventories/erlich_2019_placental_microct.json``
   (``Homo sapiens``, confocal terminal-villus geometric resistance reference)
4. ``config/source_inventories/machrafi_2026_human_umbilical_vein.json``
   (``Homo sapiens``, N = 88 first-trimester 11-14 wk umbilical-vein Doppler)

Strictly preserves species separation (``Mus musculus`` E8.5-E12.5 vs
``Homo sapiens`` CS8 / Week 3 -> Week 14-16; zero cross-species pooling) and
separates unreviewed preprints (``Lokshtanov 2026 bioRxiv``) from peer-reviewed
comparators.

Personal hobby and learning project with visible AI-assisted software
development; full credit to all cited primary authors and dataset creators.
Computational biophysics benchmark only — establishes NO prospective biological
validation, NO clinical setpoints, NO protocol instructions, NO procurement
authorization, and advances 0 biological or clinical gates.
"""
from __future__ import annotations

import math
import platform
import statistics
from pathlib import Path

from ..artifacts import (
    D29_BENCHMARK_SPECS,
    InputError,
    VerificationGateError,
    __version__,
    csv_bytes,
    json_bytes,
    publish_bundle,
    sha256,
)
from ..physics import reaction_diffusion as rd
from ..physics import vascular_onset as vo
from ._io import (
    build_d29_provenance,
    fmt_opt,
    neutralize_csv_formula,
    parse_finite_float,
    read_bounded_json_object,
    resolve_validated_repo_root,
    sanitize_md_inline,
)

RESULT_KIND = "dimensional_vascular_onset_benchmark"  # SECRETS-GUARD-IGNORE: public bundle kind identifier, not a credential

AGUILERA_REL = Path("config/observations/aguilera_castrejon_2021_length_source_candidate.json")
ASSALI_REL = Path("config/observations/assali_1960_fetal_oxygen_uptake_candidate.json")
ERLICH_INV_REL = Path("config/source_inventories/erlich_2019_placental_microct.json")
MACHRAFI_INV_REL = Path("config/source_inventories/machrafi_2026_human_umbilical_vein.json")

_DEVELOPMENTAL_STAGE = "early_vascular_onset_perfusion_diffusion_shear_starling_species_separated"

REGIME_CSV_COLUMNS: tuple[str, ...] = (
    "regime_id",
    "species",
    "source_tier",
    "stage_window",
    "carrier_profile_id",
    "beta_buf",
    "inlet_po2_mmHg",
    "r_cap_um",
    "r_krogh_um",
    "length_um",
    "flow_nL_per_min",
    "peclet_axial_o2",
    "damkohler_metabolic_o2",
    "transport_regime",
    "venous_po2_mmHg",
    "venous_so2_fraction",
    "o2_extraction_fraction",
    "min_tissue_o2_mM",
    "min_tissue_ph",
    "hypoxic_volume_fraction",
    "acidotic_volume_fraction",
    "max_species_mass_balance_rel_residual",
    "global_carbon_rel_residual",
)

MURRAY_STARLING_CSV_COLUMNS: tuple[str, ...] = (
    "sweep_kind",
    "case_id",
    "species",
    "stage_label",
    "driving_or_arterial_pressure_mmHg",
    "venous_pressure_mmHg",
    "vessel_or_root_diameter_mm",
    "target_or_root_flow_mL_per_min",
    "cannula_dp_mmHg",
    "cannula_dp_over_cardiac_head",
    "microfluidic_dp_mmHg",
    "wall_shear_Pa",
    "shear_status",
    "capillary_pressure_mmHg",
    "net_edema_rate_mL_per_min",
    "transient_15min_edema_mL",
    "jointly_feasible_or_edema_free",
)

# Attributed published summary constants (no raw third-party files redistributed)
JAUNIAUX_2000_TRANSITION = {
    "citation": (
        "Jauniaux E, Watson AL, Hempstock J, Bao YP, Skepper JN, Burton GJ. "
        "Onset of maternal arterial blood flow and placental oxidative stress. "
        "Am J Pathol. 2000;157(6):2111-2122. PMID 11106583; PMC1885754."
    ),
    "pre_unplugging_po2_mmHg": 17.9,
    "pre_unplugging_sd_mmHg": 6.9,
    "post_unplugging_po2_mmHg": 60.0,
    "transition_weeks": "10-12 gestational weeks",
    "physiological_glc_mM": 5.5,
    "physiological_pco2_mmHg": 38.0,
    "physiological_lac_mM": 1.0,
}

LOKSHTANOV_2026_PREPRINT_REF = {
    "citation": (
        "Lokshtanov et al. (2026) bioRxiv preprint doi:10.64898/2026.03.17.710314 "
        "(strictly unreviewed preprint; never pooled with peer-reviewed comparators)."
    ),
    "source_tier": "unreviewed_preprint",
    "drum_pressure_mbar": 5.0,
    "hyperoxia_f_o2": 0.95,
    "hyperoxia_glc_mM": 44.4,
    "terminal_phenotype_note": "E11.5-E12.5 enlarged heart, pericardial edema, internal tissue necrosis.",
}

ERLICH_2019_PUBLISHED_RESISTANCE_RANGE_MM3 = (3.5e7, 28.0e7)


# ---------------------------------------------------------------------------
# Tracked clean-checkout anchor loaders (fail-closed, zero artifacts/ access)
# ---------------------------------------------------------------------------


def _load_aguilera_anchor(repo_root: Path) -> dict[str, object]:
    raw, payload = read_bounded_json_object(
        repo_root / AGUILERA_REL,
        "Aguilera-Castrejon 2021 tracked length JSON",
        repo_root=repo_root,
        root_hint=True,
    )
    obs_list = payload.get("observations")
    if not isinstance(obs_list, list) or not obs_list:
        raise InputError("Aguilera-Castrejon 2021 JSON missing non-empty observations list")
    groups: dict[str, list[float]] = {}
    for obs in obs_list:
        if not isinstance(obs, dict):
            raise InputError("Malformed Aguilera-Castrejon 2021 observation entry")
        di = obs.get("developmental_interval")
        ob = obs.get("observation")
        if not isinstance(di, dict) or not isinstance(ob, dict):
            raise InputError("Aguilera-Castrejon 2021 observation missing nested fields")
        label = str(di.get("label", "")).strip()
        if not label:
            raise InputError("Blank developmental_interval.label in Aguilera-Castrejon 2021 JSON")
        val = parse_finite_float(ob.get("value"), f"Aguilera.{label}", allow_negative=False)
        if val <= 0.0:
            raise InputError(f"Non-positive Aguilera-Castrejon length value: {val}")
        groups.setdefault(label, []).append(val)
    summary = {
        lbl: {
            "n_cells": len(vals),
            "mean_um": statistics.mean(vals),
            "r_eff_k4_um": statistics.mean(vals) / 4.0,
        }
        for lbl, vals in sorted(groups.items())
    }
    return {
        "rel_path": AGUILERA_REL.as_posix(),
        "sha256": sha256(raw),
        "dataset_id": str(payload.get("dataset_id", "")),
        "total_cells": sum(len(v) for v in groups.values()),
        "n_groups": len(groups),
        "groups": summary,
    }


def _load_assali_anchor(repo_root: Path) -> dict[str, object]:
    raw, payload = read_bounded_json_object(
        repo_root / ASSALI_REL,
        "Assali 1960 tracked fetal oxygen uptake JSON",
        repo_root=repo_root,
        root_hint=True,
    )
    obs_list = payload.get("observations")
    if not isinstance(obs_list, list) or not obs_list:
        raise InputError("Assali 1960 JSON missing non-empty observations list")
    total_rows: list[dict[str, object]] = []
    norm_rows: list[dict[str, object]] = []
    for obs in obs_list:
        if not isinstance(obs, dict):
            raise InputError("Malformed Assali 1960 observation entry")
        rid = str(obs.get("record_id", ""))
        di = obs.get("developmental_interval")
        ob = obs.get("observation")
        if not isinstance(di, dict) or not isinstance(ob, dict):
            raise InputError(f"Assali 1960 record {rid} missing nested fields")
        val = parse_finite_float(ob.get("value"), f"Assali.{rid}", allow_negative=False)
        lbl = str(di.get("label", ""))
        entry = {"record_id": rid, "interval_label": lbl, "value": val}
        if rid.endswith("-total"):
            total_rows.append(entry)
        elif rid.endswith("-normalized"):
            norm_rows.append(entry)
    if len(total_rows) != 8 or len(norm_rows) != 8:
        raise InputError(
            f"Assali 1960 JSON expected 8 total and 8 normalized records, got {len(total_rows)}/{len(norm_rows)}"
        )
    early_14_16 = [
        float(r["value"])
        for r in total_rows
        if any(wk in str(r["interval_label"]) for wk in ("14 weeks", "15 weeks", "16 weeks"))
    ]
    if not early_14_16:
        raise InputError("Assali 1960 JSON missing 14-16 week human fetal O2 records")
    return {
        "rel_path": ASSALI_REL.as_posix(),
        "sha256": sha256(raw),
        "dataset_id": str(payload.get("dataset_id", "")),
        "n_subjects": len(total_rows),
        "early_14_16wk_o2_uptake_min_mL_min": min(early_14_16),
        "early_14_16wk_o2_uptake_max_mL_min": max(early_14_16),
        "all_total_o2_rows": total_rows,
        "all_normalized_o2_rows": norm_rows,
    }


def _load_erlich_inventory_anchor(repo_root: Path) -> dict[str, object]:
    raw, payload = read_bounded_json_object(
        repo_root / ERLICH_INV_REL,
        "Erlich 2019 tracked source inventory JSON",
        repo_root=repo_root,
        root_hint=True,
    )
    if payload.get("source_id") != "erlich_2019_pmc6469945":
        raise InputError("Unexpected source_id in Erlich 2019 inventory JSON")
    return {
        "rel_path": ERLICH_INV_REL.as_posix(),
        "sha256": sha256(raw),
        "source_id": str(payload["source_id"]),
        "citation": str(payload.get("citation", "")),
        "doi": str(payload.get("doi", "")),
        "resistance_over_viscosity_min_mm_minus_3": ERLICH_2019_PUBLISHED_RESISTANCE_RANGE_MM3[0],
        "resistance_over_viscosity_max_mm_minus_3": ERLICH_2019_PUBLISHED_RESISTANCE_RANGE_MM3[1],
    }


def _load_machrafi_inventory_anchor(repo_root: Path) -> dict[str, object]:
    raw, payload = read_bounded_json_object(
        repo_root / MACHRAFI_INV_REL,
        "Machrafi 2026 tracked source inventory JSON",
        repo_root=repo_root,
        root_hint=True,
    )
    cohort = payload.get("cohort_disposition")
    forensics = payload.get("forensic_findings")
    if not isinstance(cohort, dict) or not isinstance(forensics, dict):
        raise InputError("Machrafi 2026 inventory JSON missing cohort_disposition or forensic_findings")
    n_preg = int(cohort.get("analyzed_pregnancies_n", 0))
    if n_preg != 88:
        raise InputError(f"Expected Machrafi 2026 N=88 cohort, got {n_preg}")
    diam_block = forensics.get("vein_diameters_group_only_in_text", {})
    d_pl_text = str(diam_block.get("D_PL_mm", ""))
    if not d_pl_text.startswith("1.30"):
        raise InputError(f"Unexpected Machrafi 2026 D_PL_mm field: {d_pl_text!r}")
    return {
        "rel_path": MACHRAFI_INV_REL.as_posix(),
        "sha256": sha256(raw),
        "analyzed_pregnancies_n": n_preg,
        "gestational_age_weeks_text": str(cohort.get("gestational_age_weeks_text", "")),
        "umbilical_vein_d_pl_mm": 1.30,
        "umbilical_vein_d_fl_mm": 1.29,
        "citation": str(payload.get("source", {}).get("citation", "")),
    }


# ---------------------------------------------------------------------------
# Strictly species-separated biophysical studies
# ---------------------------------------------------------------------------


def _run_species_separated_perfusion_regimes() -> dict[str, object]:
    """Evaluate axial-radial Krogh Da/Pe cliffs strictly separated by species & review tier."""
    kin_b0 = rd.METABOLIC_DEMAND_PRESETS["nominal"]
    kin_b05 = rd.kinetics_with_beta_buf(kin_b0, 0.5)
    mouse_bath_21 = rd.gas_phase_to_bath(f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=22.2, c_lac_mM=0.0)
    mouse_bath_95 = rd.gas_phase_to_bath(f_o2=0.95, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=44.4, c_lac_mM=0.0)

    specs: list[dict[str, object]] = [
        # --- Track 1: Mus musculus (E8.5-E12.5) ---
        {
            "regime_id": "mouse_aguilera_e95_well_perfused_21pct",
            "species": "Mus musculus",
            "source_tier": "peer_reviewed_animal",
            "stage_window": "E9.5_vitelline_onset_21pct_5mbar",
            "carrier_id": "mouse_embryonic_e95_e125",
            "beta_buf": 0.5,
            "po2_mmHg": mouse_bath_21.po2_mmHg,
            "pco2_mmHg": mouse_bath_21.pco2_mmHg,
            "glc_mM": 22.2,
            "lac_mM": 0.0,
            "r_cap_um": 5.0,
            "r_krogh_um": 50.0,
            "length_um": 300.0,
            "flow_nL_min": 10.0,
        },
        {
            "regime_id": "mouse_aguilera_e105_mixed_perfusion_21pct",
            "species": "Mus musculus",
            "source_tier": "peer_reviewed_animal",
            "stage_window": "E10.5_mixed_Da_Pe_21pct_5mbar",
            "carrier_id": "mouse_embryonic_e95_e125",
            "beta_buf": 0.5,
            "po2_mmHg": mouse_bath_21.po2_mmHg,
            "pco2_mmHg": mouse_bath_21.pco2_mmHg,
            "glc_mM": 22.2,
            "lac_mM": 0.0,
            "r_cap_um": 5.0,
            "r_krogh_um": 50.0,
            "length_um": 300.0,
            "flow_nL_min": 1.0,
        },
        {
            "regime_id": "mouse_aguilera_e11_flow_limited_collapse_21pct",
            "species": "Mus musculus",
            "source_tier": "peer_reviewed_animal",
            "stage_window": "E11_vitelline_lag_flow_limited_21pct_5mbar",
            "carrier_id": "mouse_embryonic_e95_e125",
            "beta_buf": 0.5,
            "po2_mmHg": mouse_bath_21.po2_mmHg,
            "pco2_mmHg": mouse_bath_21.pco2_mmHg,
            "glc_mM": 22.2,
            "lac_mM": 0.0,
            "r_cap_um": 5.0,
            "r_krogh_um": 50.0,
            "length_um": 300.0,
            "flow_nL_min": 0.4,
        },
        {
            "regime_id": "mouse_lokshtanov_preprint_e125_95pct_well_perfused",
            "species": "Mus musculus",
            "source_tier": "unreviewed_preprint",
            "stage_window": "E12.5_hyperoxia_95pct_5mbar_adequate_flow",
            "carrier_id": "mouse_embryonic_e95_e125",
            "beta_buf": 0.5,
            "po2_mmHg": mouse_bath_95.po2_mmHg,
            "pco2_mmHg": mouse_bath_95.pco2_mmHg,
            "glc_mM": 44.4,
            "lac_mM": 0.0,
            "r_cap_um": 5.0,
            "r_krogh_um": 50.0,
            "length_um": 300.0,
            "flow_nL_min": 5.0,
        },
        {
            "regime_id": "mouse_lokshtanov_preprint_e125_95pct_flow_limited_collapse",
            "species": "Mus musculus",
            "source_tier": "unreviewed_preprint",
            "stage_window": "E12.5_hyperoxia_95pct_5mbar_flow_lag_internal_necrosis_wall",
            "carrier_id": "mouse_embryonic_e95_e125",
            "beta_buf": 0.5,
            "po2_mmHg": mouse_bath_95.po2_mmHg,
            "pco2_mmHg": mouse_bath_95.pco2_mmHg,
            "glc_mM": 44.4,
            "lac_mM": 0.0,
            "r_cap_um": 5.0,
            "r_krogh_um": 50.0,
            "length_um": 300.0,
            "flow_nL_min": 0.4,
        },
        # --- Track 2: Homo sapiens (CS8 / Week 3 -> Week 14-16) ---
        {
            "regime_id": "human_cs10_week4_pre_unplugging_flow_limited",
            "species": "Homo sapiens",
            "source_tier": "peer_reviewed_human_reference",
            "stage_window": "CS10_wk4_pre_unplugging_17p9mmHg_low_cardiac_onset_flow",
            "carrier_id": "human_embryonic_early_fetal_hbf",
            "beta_buf": 0.5,
            "po2_mmHg": 17.9,
            "pco2_mmHg": 38.0,
            "glc_mM": 5.5,
            "lac_mM": 1.0,
            "r_cap_um": 5.0,
            "r_krogh_um": 55.0,
            "length_um": 300.0,
            "flow_nL_min": 0.8,
        },
        {
            "regime_id": "human_week8_10_pre_unplugging_17p9mmHg_nominal",
            "species": "Homo sapiens",
            "source_tier": "peer_reviewed_human_reference",
            "stage_window": "Wk8_10_pre_unplugging_Jauniaux_17p9mmHg",
            "carrier_id": "human_embryonic_early_fetal_hbf",
            "beta_buf": 0.5,
            "po2_mmHg": 17.9,
            "pco2_mmHg": 38.0,
            "glc_mM": 5.5,
            "lac_mM": 1.0,
            "r_cap_um": 5.0,
            "r_krogh_um": 50.0,
            "length_um": 300.0,
            "flow_nL_min": 3.0,
        },
        {
            "regime_id": "human_week12_14_post_unplugging_60mmHg_nominal",
            "species": "Homo sapiens",
            "source_tier": "peer_reviewed_human_reference",
            "stage_window": "Wk12_14_post_unplugging_Jauniaux_60mmHg_Machrafi_window",
            "carrier_id": "human_embryonic_early_fetal_hbf",
            "beta_buf": 0.5,
            "po2_mmHg": 60.0,
            "pco2_mmHg": 38.0,
            "glc_mM": 5.5,
            "lac_mM": 1.0,
            "r_cap_um": 5.0,
            "r_krogh_um": 50.0,
            "length_um": 300.0,
            "flow_nL_min": 3.0,
        },
        {
            "regime_id": "human_week12_14_post_unplugging_60mmHg_beta0_sensitivity",
            "species": "Homo sapiens",
            "source_tier": "peer_reviewed_human_reference",
            "stage_window": "Wk12_14_post_unplugging_60mmHg_beta0_closure_check",
            "carrier_id": "human_embryonic_early_fetal_hbf",
            "beta_buf": 0.0,
            "po2_mmHg": 60.0,
            "pco2_mmHg": 38.0,
            "glc_mM": 5.5,
            "lac_mM": 1.0,
            "r_cap_um": 5.0,
            "r_krogh_um": 50.0,
            "length_um": 300.0,
            "flow_nL_min": 3.0,
        },
        {
            "regime_id": "human_week14_16_assali_scale_high_flow_60mmHg",
            "species": "Homo sapiens",
            "source_tier": "peer_reviewed_human_reference",
            "stage_window": "Wk14_16_Assali_0p3_0p7mL_min_villus_perfusion",
            "carrier_id": "human_embryonic_early_fetal_hbf",
            "beta_buf": 0.5,
            "po2_mmHg": 60.0,
            "pco2_mmHg": 38.0,
            "glc_mM": 5.5,
            "lac_mM": 1.0,
            "r_cap_um": 5.0,
            "r_krogh_um": 50.0,
            "length_um": 300.0,
            "flow_nL_min": 10.0,
        },
    ]

    mouse_rows: list[dict[str, object]] = []
    human_rows: list[dict[str, object]] = []
    all_rows: list[dict[str, object]] = []
    max_sp_res = 0.0
    max_c_res = 0.0

    for sp in specs:
        carrier = vo.CARRIER_PROFILES[str(sp["carrier_id"])]
        if carrier.species != sp["species"]:
            raise InputError(f"Cross-species carrier mismatch in regime {sp['regime_id']}")
        kin = kin_b05 if float(sp["beta_buf"]) > 0.0 else kin_b0
        sol = vo.solve_axial_radial_krogh(
            r_cap_m=float(sp["r_cap_um"]) * 1e-6,
            r_krogh_m=float(sp["r_krogh_um"]) * 1e-6,
            length_m=float(sp["length_um"]) * 1e-6,
            flow_m3_s=float(sp["flow_nL_min"]) * 1e-12 / 60.0,
            carrier=carrier,
            inlet_po2_mmHg=float(sp["po2_mmHg"]),
            inlet_pco2_mmHg=float(sp["pco2_mmHg"]),
            inlet_glc_mM=float(sp["glc_mM"]),
            inlet_lac_mM=float(sp["lac_mM"]),
            kinetics=kin,
            n_axial=14,
            n_radial=14,
        )
        max_sp_res = max(max_sp_res, float(sol["max_species_mass_balance_rel_residual"]))
        max_c_res = max(max_c_res, float(sol["global_carbon_rel_residual"]))
        rec = {
            "regime_id": str(sp["regime_id"]),
            "species": str(sp["species"]),
            "source_tier": str(sp["source_tier"]),
            "stage_window": str(sp["stage_window"]),
            "carrier_profile_id": str(sp["carrier_id"]),
            "beta_buf": float(sp["beta_buf"]),
            **sol,
        }
        all_rows.append(rec)
        if rec["species"] == "Mus musculus":
            mouse_rows.append(rec)
        else:
            human_rows.append(rec)

    return {
        "mouse_mus_musculus_regimes": mouse_rows,
        "human_homo_sapiens_regimes": human_rows,
        "all_regimes": all_rows,
        "max_species_mass_balance_rel_residual": max_sp_res,
        "max_global_carbon_rel_residual": max_c_res,
    }


def _run_murray_shear_and_starling_sweeps(
    *,
    machrafi_d_uv_mm: float,
) -> dict[str, object]:
    """Evaluate Murray microvascular trees, non-cannulability walls & Starling edema sweeps."""
    # 1. Human terminal-villus Murray tree compared against Erlich 2019 confocal R/mu range (3.5-28.0e7 mm^-3)
    erlich_murray_trees: list[dict[str, object]] = []
    for label, r_root_um, n_gen, dp_mmHg in (
        ("human_early_villus_tree_wk8_10", 24.0, 5, 1.0),
        ("human_mid_villus_tree_wk12_14", 20.0, 6, 1.8),
        ("human_term_villus_comparator_erlich_scale", 16.0, 6, 2.5),
    ):
        tree = vo.evaluate_murray_tree(
            root_radius_m=r_root_um * 1e-6,
            n_generations=n_gen,
            branching_factor=2,
            murray_exponent=3.0,
            length_over_radius=25.0,
            viscosity_Pa_s=vo.CARRIER_PROFILES["human_embryonic_early_fetal_hbf"].viscosity_Pa_s,
            driving_pressure_mmHg=dp_mmHg,
        )
        r_over_mu = float(tree["geometric_resistance_R_over_mu_mm_minus_3"])
        erlich_murray_trees.append({
            "case_id": label,
            "species": "Homo sapiens",
            "root_radius_um": r_root_um,
            "n_generations": n_gen,
            "driving_pressure_mmHg": dp_mmHg,
            "terminal_radius_um": tree["terminal_radius_um"],
            "terminal_vessel_count": tree["terminal_vessel_count"],
            "root_flow_uL_per_min": tree["root_flow_uL_per_min"],
            "wall_shear_Pa": tree["root_wall_shear_Pa"],
            "all_generations_in_shear_window": tree["all_generations_in_shear_window"],
            "geometric_resistance_R_over_mu_mm_minus_3": r_over_mu,
            "within_erlich_2019_published_band": (
                ERLICH_2019_PUBLISHED_RESISTANCE_RANGE_MM3[0]
                <= r_over_mu
                <= ERLICH_2019_PUBLISHED_RESISTANCE_RANGE_MM3[1]
            ),
            "priming_volume_uL": tree["priming_volume_uL"],
        })

    # 2. Non-cannulability vs parallel microfluidic interface sweep (species-separated)
    interface_specs = [
        # Mus musculus (E9.5 -> E12.5)
        ("mouse_e95_vitelline_wall", "Mus musculus", "E9.5_vitelline", 0.010, 1.0, 0.09, 10.0, 1, 64, 25.0, 2.0, 2.4e-3),
        ("mouse_e11_vitelline_wall", "Mus musculus", "E11_vitelline", 0.050, 2.0, 0.14, 15.0, 1, 128, 30.0, 3.0, 2.4e-3),
        ("mouse_e125_vitelline_wall", "Mus musculus", "E12.5_vitelline_lokshtanov_window", 0.120, 3.0, 0.18, 15.0, 1, 256, 35.0, 3.0, 2.4e-3),
        # Homo sapiens (Wk 5 -> Wk 16; anchored to Machrafi D_UV = 1.30 mm & Assali 14-16 wk)
        ("human_wk5_cs14_chorionic_wall", "Homo sapiens", "Wk5_CS14_early_vascular", 0.080, 2.5, 0.15, 20.0, 2, 256, 30.0, 4.0, 2.8e-3),
        ("human_wk10_pre_unplugging_wall", "Homo sapiens", "Wk10_chorionic_umbilical", 1.500, 8.0, 0.50, 25.0, 2, 1024, 45.0, 5.0, 2.8e-3),
        ("human_wk12_14_machrafi_umbilical", "Homo sapiens", "Wk12_14_Machrafi_Duv_1p30mm", 6.000, 14.0, machrafi_d_uv_mm, 30.0, 2, 2048, 55.0, 6.0, 2.8e-3),
        ("human_wk16_assali_early_fetal", "Homo sapiens", "Wk16_Assali_0p7mL_O2_min_scale", 14.000, 18.0, 1.55, 35.0, 2, 4096, 60.0, 6.0, 2.8e-3),
    ]
    interface_rows: list[dict[str, object]] = []
    sweep_csv_rows: list[dict[str, object]] = []

    for cid, sp, stg, q_ml, p_head, d_v, l_can, n_can, n_ch, r_ch, l_ch, mu in interface_specs:
        res = vo.evaluate_cannulation_vs_microfluidic_wall(
            target_flow_mL_min=q_ml,
            cardiac_head_mmHg=p_head,
            vessel_id_mm=d_v,
            cannula_length_mm=l_can,
            n_parallel_cannulas=n_can,
            microfluidic_channels=n_ch,
            microfluidic_channel_radius_um=r_ch,
            microfluidic_channel_length_mm=l_ch,
            viscosity_Pa_s=mu,
        )
        row = {"case_id": cid, "species": sp, "stage_label": stg, **res}
        interface_rows.append(row)
        sweep_csv_rows.append({
            "sweep_kind": "cannulation_vs_microfluidic",
            "case_id": cid,
            "species": sp,
            "stage_label": stg,
            "driving_or_arterial_pressure_mmHg": f"{p_head:.2f}",
            "venous_pressure_mmHg": "",
            "vessel_or_root_diameter_mm": f"{d_v:.3f}",
            "target_or_root_flow_mL_per_min": f"{q_ml:.4f}",
            "cannula_dp_mmHg": f"{float(res['cannula_dp_mmHg']):.3f}",
            "cannula_dp_over_cardiac_head": f"{float(res['cannula_dp_over_cardiac_head']):.3f}",
            "microfluidic_dp_mmHg": f"{float(res['microfluidic_dp_mmHg']):.4f}",
            "wall_shear_Pa": f"{float(res['microfluidic_wall_shear_Pa']):.4f}",
            "shear_status": str(res["microfluidic_shear_status"]),
            "capillary_pressure_mmHg": "",
            "net_edema_rate_mL_per_min": "",
            "transient_15min_edema_mL": "",
            "jointly_feasible_or_edema_free": "true" if res["microfluidic_jointly_feasible"] else "false",
        })

    # 3. Starling transcapillary pericardial/interstitial edema sweeps (species-separated)
    mouse_starling = vo.StarlingParameters(
        lp_s_mL_per_min_mmHg=0.004,
        sigma_reflection=0.80,
        pi_c_mmHg=vo.CARRIER_PROFILES["mouse_embryonic_e95_e125"].oncotic_pi_c_mmHg,
        pi_i_mmHg=1.5,
        p_i0_mmHg=0.0,
        k_lymph_mL_per_min_mmHg=0.002,
        j_lymph_max_mL_per_min=0.003,
        interstitial_compliance_mL_per_mmHg=0.10,
        alpha_post_capillary=0.25,
    )
    human_starling = vo.StarlingParameters(
        lp_s_mL_per_min_mmHg=0.020,
        sigma_reflection=0.82,
        pi_c_mmHg=vo.CARRIER_PROFILES["human_embryonic_early_fetal_hbf"].oncotic_pi_c_mmHg,
        pi_i_mmHg=2.0,
        p_i0_mmHg=0.0,
        k_lymph_mL_per_min_mmHg=0.010,
        j_lymph_max_mL_per_min=0.025,
        interstitial_compliance_mL_per_mmHg=0.60,
        alpha_post_capillary=0.25,
    )

    starling_rows: list[dict[str, object]] = []
    for sp, stg, pa, pv_list, st_p in (
        ("Mus musculus", "E11_E125_pericardial_effusion_venous_sweep", 6.0, (1.0, 2.5, 4.0, 5.5), mouse_starling),
        ("Homo sapiens", "Wk10_14_interstitial_hydrops_venous_sweep", 14.0, (1.5, 4.0, 6.5, 9.0), human_starling),
    ):
        for pv in pv_list:
            cid = f"starling_{'mouse' if sp == 'Mus musculus' else 'human'}_pa{pa:.0f}_pv{pv:.1f}".replace(".", "p")
            st_eval = vo.evaluate_starling_filtration(p_arterial_mmHg=pa, p_venous_mmHg=pv, params=st_p)
            tr_eval = vo.solve_starling_interstitial_transient(
                p_arterial_mmHg=pa, p_venous_mmHg=pv, params=st_p, duration_min=15.0, n_steps=60
            )
            rec = {
                "case_id": cid,
                "species": sp,
                "stage_label": stg,
                **st_eval,
                "transient_15min_delta_v_mL": float(tr_eval["delta_v_interstitial_rk4_mL"]),
                "transient_15min_lymph_saturated": bool(tr_eval["lymph_saturated"]),
            }
            starling_rows.append(rec)
            sweep_csv_rows.append({
                "sweep_kind": "starling_venous_edema",
                "case_id": cid,
                "species": sp,
                "stage_label": stg,
                "driving_or_arterial_pressure_mmHg": f"{pa:.2f}",
                "venous_pressure_mmHg": f"{pv:.2f}",
                "vessel_or_root_diameter_mm": "",
                "target_or_root_flow_mL_per_min": "",
                "cannula_dp_mmHg": "",
                "cannula_dp_over_cardiac_head": "",
                "microfluidic_dp_mmHg": "",
                "wall_shear_Pa": "",
                "shear_status": "",
                "capillary_pressure_mmHg": f"{float(st_eval['p_capillary_mmHg']):.3f}",
                "net_edema_rate_mL_per_min": f"{float(st_eval['net_edema_accumulation_mL_per_min']):.6f}",
                "transient_15min_edema_mL": f"{float(tr_eval['delta_v_interstitial_rk4_mL']):.6f}",
                "jointly_feasible_or_edema_free": "false" if st_eval["edema_active"] else "true",
            })

    return {
        "erlich_comparable_murray_trees": erlich_murray_trees,
        "cannulation_vs_microfluidic_wall": interface_rows,
        "starling_venous_edema_sweeps": starling_rows,
        "sweep_csv_rows": sweep_csv_rows,
    }


def _render_report_markdown(report: dict[str, object]) -> str:
    ver = report["verification_suite"]
    regimes = report["perfusion_diffusion_regimes"]
    ms = report["murray_shear_and_starling"]
    lines: list[str] = [
        "# Module 2C Benchmark Report: Early Vascular-Onset & Perfusion-Diffusion-Wall-Shear-Starling Coupling",
        "",
        "- **Decision scope:** Decision **D29** pure Python standard-library computational biophysics benchmark (`dependencies = []`).",
        "- **Framing & attribution:** Personal hobby and learning open research software developed with visible AI assistance; full credit to cited primary authors (`Aguilera-Castrejon et al. 2021`, `Jauniaux et al. 2000`, `Assali et al. 1960`, `Erlich et al. 2019`, `Machrafi et al. 2026`, `Murray 1926`, `Renkin 1959`, `Crone 1963`, `Starling 1896`, and strictly separated unreviewed preprint `Lokshtanov et al. 2026 bioRxiv`).",
        "- **Non-clinical guardrails:** `biological_gates_advanced: 0`, `biological_validation_claim: false`, `clinical_setpoints: false`, `procurement_authorized: false`, `protocol_instruction: false`, `cross_species_pooling: false`, `all_prices_null: true`, `simulation_only: true`, `artifacts_directory_consulted: false`.",
        "",
        "## 1. Pinned 6-Gate Mathematical Verification Suite",
        "",
        f"- **All 6 gates passed:** `{ver['all_passed']}`",
        "",
        "| Gate ID | Passed | Threshold |",
        "| --- | --- | --- |",
    ]
    for chk in ver["checks"]:  # type: ignore[index]
        lines.append(
            f"| `{sanitize_md_inline(str(chk['check_id']))}` | `{chk['passed']}` | "
            f"{sanitize_md_inline(str(chk['threshold']))} |"
        )

    lines.extend([
        "",
        "## 2. Strictly Species-Separated Axial-Radial Perfusion-Diffusion Regimes (`Da/Pe` Cliff)",
        "",
        f"- Max species blood-to-tissue mass-balance relative residual: `{regimes['max_species_mass_balance_rel_residual']:.3e}`",
        f"- Max global steady-state carbon stoichiometry relative residual: `{regimes['max_global_carbon_rel_residual']:.3e}`",
        "",
        "| Regime ID | Species | Source Tier | `pO2_in` (mmHg) | `Q` (nL/min) | `Da_met` | Regime | `pO2_ven` (mmHg) | `min O2` (mM) | `min pH` | Hypoxic % |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |",
    ])
    for r in regimes["all_regimes"]:  # type: ignore[index]
        lines.append(
            f"| `{sanitize_md_inline(str(r['regime_id']))}` | {sanitize_md_inline(str(r['species']))} | "
            f"`{sanitize_md_inline(str(r['source_tier']))}` | {float(r['inlet_po2_mmHg']):.1f} | "
            f"{float(r['flow_nL_per_min']):.2f} | {float(r['damkohler_metabolic_o2']):.3f} | "
            f"`{sanitize_md_inline(str(r['transport_regime']))}` | {float(r['venous_po2_mmHg']):.2f} | "
            f"{float(r['min_tissue_o2_mM']):.5f} | {float(r['min_tissue_ph']):.3f} | "
            f"{100.0 * float(r['hypoxic_volume_fraction']):.1f}% |"
        )

    lines.extend([
        "",
        "*Note on Bohr-effect buffering:* In low-`pO2` pre-unplugging human regimes (e.g., `17.9 mmHg`, on the steep slope of fetal HbF), tissue lactic-acid and `CO2` export lowers capillary blood `pH` and right-shifts `P50`; this Bohr unloading sustains venous dissolved `pO2` nearly flat (`17.9 -> 17.85 mmHg`) even as hemoglobin saturation `sO2` falls and net `O2` extraction into tissue remains strongly positive.",
        "",
        "## 3. Non-Cannulability Wall vs. Parallel Microfluidic Early Interface (Endothelial Shear `[0.1, 1.5] Pa`)",
        "",
        "| Case ID | Species | Vessel ID (mm) | Cardiac Head (mmHg) | Rigid Cannula `dP / Head` | Microfluidic `dP` (mmHg) | Microfluidic Shear (Pa) | Jointly Feasible |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ])
    for row in ms["cannulation_vs_microfluidic_wall"]:  # type: ignore[index]
        lines.append(
            f"| `{sanitize_md_inline(str(row['case_id']))}` | {sanitize_md_inline(str(row['species']))} | "
            f"{float(row['vessel_id_mm']):.3f} | {float(row['cardiac_head_mmHg']):.1f} | "
            f"{float(row['cannula_dp_over_cardiac_head']):.2f}x | {float(row['microfluidic_dp_mmHg']):.4f} | "
            f"{float(row['microfluidic_wall_shear_Pa']):.3f} | `{row['microfluidic_jointly_feasible']}` |"
        )

    lines.extend([
        "",
        "## 4. Starling Transcapillary Filtration & Venous-Congestion Edema Sweep",
        "",
        "| Case ID | Species | `P_a` (mmHg) | `P_v` (mmHg) | `P_c` (mmHg) | Net Edema Rate (mL/min) | 15-min Interstitial `dV` (mL) | Edema Active |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ])
    for row in ms["starling_venous_edema_sweeps"]:  # type: ignore[index]
        lines.append(
            f"| `{sanitize_md_inline(str(row['case_id']))}` | {sanitize_md_inline(str(row['species']))} | "
            f"{float(row['p_arterial_mmHg']):.1f} | {float(row['p_venous_mmHg']):.1f} | "
            f"{float(row['p_capillary_mmHg']):.2f} | {float(row['net_edema_accumulation_mL_per_min']):.6f} | "
            f"{float(row['transient_15min_delta_v_mL']):.6f} | `{row['edema_active']}` |"
        )

    lines.extend([
        "",
        "## 5. Limitations & Non-Clinical Boundary",
        "",
        "- Steady-state laminar Poiseuille/Murray hydraulics and 1D axial-radial Krogh cylinders neglect pulsatile Windkessel compliance, red-cell Fahraeus-Lindqvist plasma skimming, angiogenesis kinetics, and active endocrine signaling.",
        "- All embryonic carrier, Starling hydraulic-conductivity, and metabolic-demand presets are literature-bounded reference envelopes for comparative mathematical scaling — not physiological calibration, clinical setpoints, or wet-lab culture protocols (`biological_gates_advanced: 0`).",
        "",
    ])
    return "\n".join(lines)


def run_vascular_onset_benchmark(
    repo_root: Path | None,
    out_dir: Path,
) -> dict[str, object]:
    """Execute Module 2C cleanly on tracked repository anchors and publish atomic receipt bundle."""
    _, root = resolve_validated_repo_root(repo_root)
    out_path = Path(out_dir)

    # 1. Read & verify all 4 tracked clean-checkout anchors (never consults artifacts/)
    aguilera = _load_aguilera_anchor(root)
    assali = _load_assali_anchor(root)
    erlich = _load_erlich_inventory_anchor(root)
    machrafi = _load_machrafi_inventory_anchor(root)

    # 2. Build canonical provenance & guardrails (zero host paths)
    exec_mode = "clean_checkout_tracked_anchors_species_separated"
    prov_report, prov_meta = build_d29_provenance(
        species_and_material_scope=(
            "species_separated_mus_musculus_e8p5_e12p5_and_homo_sapiens_wk3_wk16_vascular_onset_comparators"
        ),
        developmental_stage=_DEVELOPMENTAL_STAGE,
        execution_mode=exec_mode,
        artifacts_directory_consulted=False,
        credits=[
            "Aguilera-Castrejon et al. (2021, Nature 593:119-124) — mouse E8.5-E11 length dataset.",
            "Lokshtanov et al. (2026, bioRxiv unreviewed preprint) — strictly separated mouse E11.5-E12.5 hyperoxia comparator.",
            "Jauniaux et al. (2000, Am J Pathol 157:2111-2122, PMID 11106583) — human Weeks 8-14 intervillous pO2 unplugging transition.",
            "Erlich et al. (2019, Sci Adv 5:eaav6326, PMC6469945) — human terminal-villus confocal microvascular resistance reference.",
            "Machrafi et al. (2026, PLOS ONE 21:e0358954, PMC13607996) — N = 88 first-trimester 11-14 wk human umbilical-vein Doppler.",
            "Assali et al. (1960, Am J Obstet Gynecol 79:86-98, PMID 13794853) — 14-28 wk human fetal oxygen consumption.",
        ],
        extra_guardrails={
            "all_prices_null": True,
            "simulation_only": True,
        },
    )
    prov_report["all_prices_null"] = True
    prov_report["simulation_only"] = True
    prov_meta["all_prices_null"] = True
    prov_meta["simulation_only"] = True

    # 3. Run all 6 pinned mathematical verification gates
    ver_suite = vo.run_vascular_onset_verification_suite(guardrail_flags=prov_report["guardrails"])  # type: ignore[arg-type]

    # 4. Run strictly species-separated biophysical sweeps
    regimes_out = _run_species_separated_perfusion_regimes()
    murray_starling_out = _run_murray_shear_and_starling_sweeps(
        machrafi_d_uv_mm=float(machrafi["umbilical_vein_d_pl_mm"]),
    )

    # Confirm regimes also close mass & carbon conservation < 1e-12
    regimes_conserved = (
        float(regimes_out["max_species_mass_balance_rel_residual"]) < 1e-12
        and float(regimes_out["max_global_carbon_rel_residual"]) < 1e-12
    )
    all_passed = bool(ver_suite["all_passed"]) and regimes_conserved

    input_manifest = {
        "schema_version": 1,
        "benchmark": RESULT_KIND,
        "mode": exec_mode,
        "tracked_inputs": {
            AGUILERA_REL.as_posix(): aguilera["sha256"],
            ASSALI_REL.as_posix(): assali["sha256"],
            ERLICH_INV_REL.as_posix(): erlich["sha256"],
            MACHRAFI_INV_REL.as_posix(): machrafi["sha256"],
        },
        "opt_in_external_inputs": {},
    }
    input_raw = json_bytes(input_manifest)

    report: dict[str, object] = {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        **prov_report,
        "verification_suite": ver_suite,
        "all_verification_gates_passed": all_passed,
        "regimes_conservation_closed_within_1e12": regimes_conserved,
        "tracked_anchors": {
            "mus_musculus_aguilera_2021": aguilera,
            "mus_musculus_lokshtanov_2026_preprint_summary": LOKSHTANOV_2026_PREPRINT_REF,
            "homo_sapiens_jauniaux_2000_transition": JAUNIAUX_2000_TRANSITION,
            "homo_sapiens_erlich_2019_inventory": erlich,
            "homo_sapiens_machrafi_2026_inventory": machrafi,
            "homo_sapiens_assali_1960": assali,
        },
        "perfusion_diffusion_regimes": regimes_out,
        "murray_shear_and_starling": {
            "erlich_comparable_murray_trees": murray_starling_out["erlich_comparable_murray_trees"],
            "cannulation_vs_microfluidic_wall": murray_starling_out["cannulation_vs_microfluidic_wall"],
            "starling_venous_edema_sweeps": murray_starling_out["starling_venous_edema_sweeps"],
        },
        "limitations": [
            "Steady-state laminar Poiseuille/Murray hydraulics and 1D axial-radial Krogh models omit pulsatile compliance, red-cell plasma skimming, and biological angiogenesis signaling.",
            "Species tracks (Mus musculus E8.5-E12.5 vs Homo sapiens Week 3-16) and unreviewed preprints (Lokshtanov 2026 bioRxiv) are strictly separated with zero cross-species pooling.",
            "No prospective biological validation, physiological calibration, clinical setpoints, culture protocols, or biological/clinical gate advancement is established.",
        ],
    }

    regime_csv_rows = [
        {
            "regime_id": neutralize_csv_formula(str(r["regime_id"])),
            "species": neutralize_csv_formula(str(r["species"])),
            "source_tier": neutralize_csv_formula(str(r["source_tier"])),
            "stage_window": neutralize_csv_formula(str(r["stage_window"])),
            "carrier_profile_id": neutralize_csv_formula(str(r["carrier_profile_id"])),
            "beta_buf": f"{float(r['beta_buf']):.2f}",
            "inlet_po2_mmHg": f"{float(r['inlet_po2_mmHg']):.3f}",
            "r_cap_um": f"{float(r['r_cap_um']):.2f}",
            "r_krogh_um": f"{float(r['r_krogh_um']):.2f}",
            "length_um": f"{float(r['length_um']):.2f}",
            "flow_nL_per_min": f"{float(r['flow_nL_per_min']):.3f}",
            "peclet_axial_o2": f"{float(r['peclet_axial_o2']):.4f}",
            "damkohler_metabolic_o2": f"{float(r['damkohler_metabolic_o2']):.4f}",
            "transport_regime": str(r["transport_regime"]),
            "venous_po2_mmHg": f"{float(r['venous_po2_mmHg']):.4f}",
            "venous_so2_fraction": f"{float(r['venous_so2_fraction']):.5f}",
            "o2_extraction_fraction": f"{float(r['o2_extraction_fraction']):.5f}",
            "min_tissue_o2_mM": f"{float(r['min_tissue_o2_mM']):.6f}",
            "min_tissue_ph": f"{float(r['min_tissue_ph']):.4f}",
            "hypoxic_volume_fraction": f"{float(r['hypoxic_volume_fraction']):.5f}",
            "acidotic_volume_fraction": f"{float(r['acidotic_volume_fraction']):.5f}",
            "max_species_mass_balance_rel_residual": f"{float(r['max_species_mass_balance_rel_residual']):.3e}",
            "global_carbon_rel_residual": f"{float(r['global_carbon_rel_residual']):.3e}",
        }
        for r in regimes_out["all_regimes"]  # type: ignore[index]
    ]

    report_md = _render_report_markdown(report)
    files: dict[str, bytes] = {
        "input_manifest.json": input_raw,
        "vascular_onset_report.json": json_bytes(report),
        "vascular_onset_regimes.csv": csv_bytes(list(REGIME_CSV_COLUMNS), regime_csv_rows),
        "murray_shear_starling_sweep.csv": csv_bytes(
            list(MURRAY_STARLING_CSV_COLUMNS), murray_starling_out["sweep_csv_rows"]  # type: ignore[arg-type]
        ),
        "REPORT.md": report_md.encode("utf-8"),
    }
    if RESULT_KIND not in D29_BENCHMARK_SPECS:
        plan_payload = {
            "schema_version": 1,
            "bundle_kind": RESULT_KIND,
            "package_version": __version__,
            "python_version": platform.python_version(),
            "declared_dependencies": ["python>=3.10 standard library only"],
            "command": "wombmodels vascular-onset-benchmark --root <repo-root> --out <new-dir>",
            "inputs": ["input_manifest.json"],
            "parent_bundle_receipt": None,
            "expected_outputs": sorted({*files, "reproduction_plan.json", "receipt.json"}),
            "limits": [
                "Matching hashes establish bundle integrity only, not numerical correctness, "
                "parameter identifiability or biological validity.",
                "This retrospective dimensional biophysical benchmark preserves explicit SI and clinical-equivalent "
                "units and strict species separation under Decision D29; it establishes no prospective biological "
                "validation, clinical relevance, physiological setpoints, culture protocols, or complete human gestation.",
                "Verification never reruns the model. A rerun needs the recorded package version and "
                "the exact inputs listed above.",
            ],
        }
        files["reproduction_plan.json"] = json_bytes(plan_payload)

    metadata = {
        **prov_meta,
        "all_verification_gates_passed": all_passed,
        "n_regimes_evaluated": len(regime_csv_rows),
        "n_murray_starling_rows": len(murray_starling_out["sweep_csv_rows"]),  # type: ignore[arg-type]
    }
    receipt = publish_bundle(out_path, kind=RESULT_KIND, input_raw=input_raw, files=files, metadata=metadata)
    if not all_passed:
        raise VerificationGateError(
            "Module 2C verification gates failed: "
            + ", ".join(ver_suite["failed_checks"])  # type: ignore[arg-type]
            + "; bundle published for diagnosis"
        )
    return receipt


vascular_onset_benchmark = run_vascular_onset_benchmark
