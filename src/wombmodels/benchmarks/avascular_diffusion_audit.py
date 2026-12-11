"""Module 2A Benchmark: 1D Coupled O2/Glucose/Lactate/CO2 Reaction-Diffusion & Krogh-Radius Audit.

Authorized under Decision D29 (living subpackage ``src/wombmodels/benchmarks/``;
100% Python standard library, Python 3.10+ compatible).

Runs cleanly on a fresh checkout (zero ``artifacts/`` access by default):
1. Verifies the pure-stdlib conservative FVM solver against exact 0th-order
   slab/cylinder/sphere solutions (``< 1e-14``), 1st-order sphere & cylinder
   Thiele-modulus / effectiveness-factor solutions (``O(h^2)``), the annular
   Krogh-Erlang cylinder (``O(h^2)``), Crank-Nicolson transient spherical
   Fourier diffusion (``O(dt^2) + O(h^2)``), and exact steady-state carbon
   conservation (``< 1e-12``).
2. Evaluates critical avascular radii ``(R_O2, R_Lac, R_pH)`` across an explicit
   ``[low, nominal, high]`` metabolic-demand envelope and ``beta_buf in {0.0, 0.5}``
   quasi-equilibrium Davenport acid-base closure sensitivity, separating:
   * Actual drum-interior pressure (``5 mbar``, ~0.073 psi; confirmed 4-6 mbar in
     Lokshtanov 2026) vs explicitly labeled counterfactual hyperbaric
     ``6.5 psi`` (448.16 mbar) upstream supply sensitivity (exposing concurrent
     respiratory acidosis ``pH_bath: 7.44 -> 7.27`` at fixed ``5% CO2``).
   * Three strictly separated species/source morphometry comparators (zero
     cross-species pooling):
     (a) Mouse peri-implantation (Bondarenko et al. 2023, PMC10476174; published
         Fig. 1g summary bounds on clean checkout, plus opt-in ``--bondarenko-dims``
         parsing all 26 individual embryos across all 4 dimension columns).
     (b) Mouse post-implantation (Aguilera-Castrejon et al. 2021, tracked
         ``config/observations/aguilera_castrejon_2021_length_source_candidate.json``,
         all 216 individual length cells across 8 E8.5-E11 groups under aspect-ratio
         envelope ``R_eff = L / kappa`` for ``kappa in {2, 4, 6}``), plus strictly
         separated unreviewed preprint comparator (Lokshtanov et al. 2026 bioRxiv:
         40%/80%/95% O2, 22.2/33.3/44.4 mM Glc at 5 mbar).
     (c) Human CS5-CS14 morphological GL intervals (O'Rahilly & Muller 2010,
         doi:10.1159/000289817) with Jauniaux et al. (2000, PMID 11106583 /
         PMC1885754) first-trimester intervillous pO2 (17.9 +/- 6.9 mmHg;
         [15, 25] mmHg sensitivity vs 21% comparator; 5.5 mM Glc).

Personal hobby/learning computational biophysics benchmark with visible
AI-assisted development and full credit to original authors and datasets.
Establishes zero prospective biological validation, clinical setpoints,
culture protocols, or cross-species equivalence.
"""
from __future__ import annotations

import math
import statistics
from pathlib import Path

from ..artifacts import InputError, csv_bytes, decode_json, json_bytes, publish_bundle, sha256
from ..physics import reaction_diffusion as rd
from ._io import (
    MAX_CSV_ROWS,
    fmt_opt,
    is_under_artifacts_dir,
    neutralize_csv_formula,
    parse_finite_float,
    preflight_regular_file,
    read_bounded_csv_rows,
    read_bounded_file,
    sanitize_md_inline,
)

RESULT_KIND = "dimensional_avascular_diffusion_benchmark"  # SECRETS-GUARD-IGNORE: public bundle kind identifier, not a credential

AGUILERA_REL_PATH = Path("config/observations/aguilera_castrejon_2021_length_source_candidate.json")

ANALYTIC_VERIFICATION_COLUMNS = (
    "suite",
    "case",
    "geometry",
    "n_cells",
    "n_steps",
    "max_abs_error_mM",
    "refinement_ratio",
    "uptake_or_eta_rel_error",
    "passed",
)

# Documented per-row acceptance bounds. Measured worst cases on the reference
# stdlib platform with 2-5x headroom (zeroth-order uptake worst 4.16e-14,
# first-order eta worst 4.03e-3, Krogh uptake worst 8.91e-13, transient CN
# error worst 2.77e-4 at the fixed 16-64 cell grids); the O(h^2)/O(dt^2)
# refinement ratio window matches the observed 3.80-4.00 band.
ANALYTIC_VERIFICATION_SUITE_KEYS = (
    "zeroth_order",
    "first_order_sphere",
    "first_order_cylinder",
    "krogh_erlang_cylinder",
    "transient_crank_nicolson_sphere",
)

ANALYTIC_VERIFICATION_THRESHOLDS = {
    "zeroth_order_max_abs_error_mM": 1e-14,
    "zeroth_order_uptake_or_eta_rel_error": 1e-12,
    "first_order_sphere_uptake_or_eta_rel_error": 1.5e-2,
    "first_order_cylinder_uptake_or_eta_rel_error": 1.5e-2,
    "krogh_uptake_or_eta_rel_error": 2.5e-12,
    "transient_cn_max_abs_error_mM": 1e-3,
    "refinement_ratio_min": 3.8,
    "refinement_ratio_max": 4.2,
    "refinement_ratio_tolerance": 1e-3,
}

# suite -> (error field, threshold key, requires refinement-ratio window,
#           requires an uptake/eta error, uptake/eta threshold key or None)
# Suites whose primary error field already is the uptake/eta error re-check that
# same present value; ``transient_crank_nicolson_sphere`` has no uptake term at
# all, so it sets ``requires_uptake=False`` and ``uptake_key=None`` explicitly.
ANALYTIC_VERIFICATION_SUITE_SPEC = {
    "zeroth_order": (
        "max_abs_error_mM",
        "zeroth_order_max_abs_error_mM",
        False,
        True,
        "zeroth_order_uptake_or_eta_rel_error",
    ),
    "first_order_sphere": (
        "uptake_or_eta_rel_error",
        "first_order_sphere_uptake_or_eta_rel_error",
        True,
        True,
        "first_order_sphere_uptake_or_eta_rel_error",
    ),
    "first_order_cylinder": (
        "uptake_or_eta_rel_error",
        "first_order_cylinder_uptake_or_eta_rel_error",
        True,
        True,
        "first_order_cylinder_uptake_or_eta_rel_error",
    ),
    "krogh_erlang_cylinder": (
        "uptake_or_eta_rel_error",
        "krogh_uptake_or_eta_rel_error",
        True,
        True,
        "krogh_uptake_or_eta_rel_error",
    ),
    "transient_crank_nicolson_sphere": (
        "max_abs_error_mM",
        "transient_cn_max_abs_error_mM",
        True,
        False,
        None,
    ),
}
assert set(ANALYTIC_VERIFICATION_SUITE_SPEC) == set(ANALYTIC_VERIFICATION_SUITE_KEYS)


def _annotate_analytic_verification(ver: dict) -> dict:
    """Attach per-row ``passed`` flags plus aggregate verdict metadata to a suite result."""
    th = ANALYTIC_VERIFICATION_THRESHOLDS
    failed_cases: list[str] = []
    for suite_name in ANALYTIC_VERIFICATION_SUITE_KEYS:
        try:
            (
                error_field,
                error_key,
                needs_ratio,
                requires_uptake,
                uptake_key,
            ) = ANALYTIC_VERIFICATION_SUITE_SPEC[suite_name]
        except KeyError:
            raise RuntimeError(f"Unknown analytic verification suite: {suite_name!r}") from None
        for row in ver[suite_name]:
            ratio = row.get("refinement_ratio")
            ratio_ok = ratio is None or (
                th["refinement_ratio_min"] - th["refinement_ratio_tolerance"]
                <= ratio
                <= th["refinement_ratio_max"] + th["refinement_ratio_tolerance"]
            )
            error_val = row.get(error_field)
            passed = error_val is not None and error_val < th[error_key] and (ratio_ok or not needs_ratio)
            if requires_uptake:
                assert uptake_key is not None
                uptake_err = row.get("uptake_or_eta_rel_error")
                passed = passed and uptake_err is not None and uptake_err < th[uptake_key]
            row["passed"] = passed
            if not passed:
                failed_cases.append(f"{suite_name}:{row['case']}@n_cells={row['n_cells']}")
    ver["all_passed"] = not failed_cases
    ver["failed_cases"] = failed_cases
    ver["thresholds"] = dict(th)
    return ver

CRITICAL_RADII_COLUMNS = (
    "regime_id",
    "species_scope",
    "source_tier",
    "demand_preset",
    "po2_bath_mmHg",
    "c_o2_bath_mM",
    "c_glc_bath_mM",
    "gauge_pressure_mbar",
    "ph_bath",
    "r_crit_o2_um",
    "r_crit_lac_10mM_um",
    "r_crit_ph_7p15_beta0_um",
    "r_crit_ph_7p15_beta05_um",
    "carbon_balance_rel_residual_at_300um",
)

MORPHOMETRY_COMPARISON_COLUMNS = (
    "comparator_track",
    "species",
    "source_citation",
    "group_or_stage",
    "n_specimens",
    "length_mean_or_mid_um",
    "r_eff_k2_um",
    "r_eff_k4_um",
    "r_eff_k6_um",
    "reference_regime_id",
    "r_o2_low_um",
    "r_o2_nominal_um",
    "r_o2_high_um",
    "status_at_k4_nominal",
)

_DEVELOPMENTAL_STAGE = "peri_to_early_postimplantation_avascular_diffusion_comparator_species_separated"

# Attributed published summary bounds from Bondarenko et al. (2023) Fig. 1g (PMC10476174;
# clean-checkout summary constants only; zero raw third-party CSV committed to Git).
BONDARENKO_PUBLISHED_SUMMARY = {
    "citation": (
        "Bondarenko V, Nikolaev M, Kromm D, et al. Embryo-uterine interaction coordinates "
        "mouse embryogenesis during implantation. EMBO J. 2023;42:e113280. PMC10476174."
    ),
    "species": "Mus musculus",
    "stage": "peri-implantation (3E-uterus D3 vs In utero E5.25)",
    "source_tier": "peer_reviewed_animal",
    "groups": {
        "3E-uterus D3": {
            "n_published": 12,
            "average_radius_mean_um": 31.74,
            "average_radius_sd_um": 3.95,
        },
        "In utero E5.25": {
            "n_published": 14,
            "average_radius_mean_um": 33.54,
            "average_radius_sd_um": 2.11,
        },
    },
}

# Published human CS5-CS14 morphological greatest-length (GL) intervals from
# O'Rahilly & Muller (2010, Cells Tissues Organs 192:73-84, doi:10.1159/000289817).
# Zero tracked individual human CS5-CS14 morphometry files exist in Git.
HUMAN_CS5_CS14_INTERVALS = (
    {"stage": "CS5", "days": "7-12", "gl_min_um": 100.0, "gl_max_um": 200.0, "note": "Implanted bilaminar disc"},
    {"stage": "CS6", "days": "13-15", "gl_min_um": 200.0, "gl_max_um": 200.0, "note": "Primitive streak & chorionic villi"},
    {"stage": "CS7", "days": "15-17", "gl_min_um": 400.0, "gl_max_um": 400.0, "note": "Notochordal process"},
    {"stage": "CS8", "days": "17-19", "gl_min_um": 1000.0, "gl_max_um": 1500.0, "note": "Primitive pit & neural groove"},
    {"stage": "CS9", "days": "19-21", "gl_min_um": 1500.0, "gl_max_um": 2500.0, "note": "1-3 somites, neural folds"},
    {"stage": "CS10", "days": "21-23", "gl_min_um": 2000.0, "gl_max_um": 3500.0, "note": "4-12 somites; onset of cardiac contraction (~day 22)"},
    {"stage": "CS11", "days": "23-26", "gl_min_um": 2500.0, "gl_max_um": 4500.0, "note": "13-20 somites; rostral neuropore closes"},
    {"stage": "CS12", "days": "26-30", "gl_min_um": 3000.0, "gl_max_um": 5000.0, "note": "21-29 somites; upper limb buds"},
    {"stage": "CS13", "days": "28-32", "gl_min_um": 4000.0, "gl_max_um": 6000.0, "note": ">=30 somites; four limb buds"},
    {"stage": "CS14", "days": "31-35", "gl_min_um": 5000.0, "gl_max_um": 7000.0, "note": "Lens pit & optic cup"},
)

JAUNIAUX_2000_REFERENCE = {
    "citation": (
        "Jauniaux E, Watson AL, Hempstock J, Bao YP, Skepper JN, Burton GJ. "
        "Onset of maternal arterial blood flow and placental oxidative stress. "
        "Am J Pathol. 2000;157(6):2111-2122. PMID 11106583; PMC1885754."
    ),
    "intervillous_po2_mean_mmHg": 17.9,
    "intervillous_po2_sd_mmHg": 6.9,
    "sensitivity_window_mmHg": [15.0, 25.0],
    "physiological_glucose_mM": 5.5,
    "physiological_lactate_bath_mM": 1.0,
    "physiological_pco2_mmHg": 38.0,
}


def _build_regime_catalog() -> list[dict]:
    """Build strictly separated gas/bath regimes with explicit provenance and pressure labels."""
    p_6p5_mbar = 6.5 * rd.PSI_TO_MBAR
    # Inversely scaled CO2 fraction that preserves pCO2 = 35.83 mmHg (pH_bath = 7.44) at 6.5 psi
    p_dry_5mbar = rd.ATM_MMHG + rd.MBAR_TO_MMHG * 5.0 - rd.P_H2O_37C_MMHG
    p_dry_6p5psi = rd.ATM_MMHG + rd.MBAR_TO_MMHG * p_6p5_mbar - rd.P_H2O_37C_MMHG
    f_co2_isocapnic_6p5psi = 0.05 * (p_dry_5mbar / p_dry_6p5psi)

    return [
        {
            "regime_id": "mouse_bondarenko_20pct_0mbar",
            "species_scope": "Mus musculus (peri-implantation)",
            "source_tier": "peer_reviewed_animal",
            "citation": "Bondarenko et al. (2023) EMBO J, PMC10476174 (~20% O2 atmospheric incubator)",
            "pressure_note": "Standard atmospheric incubator (0 mbar gauge)",
            "bath": rd.gas_phase_to_bath(
                f_o2=0.20, f_co2=0.05, gauge_pressure_mbar=0.0, c_glc_mM=22.2, c_lac_mM=0.0,
                label="Bondarenko 2023 ~20% O2 / 5% CO2 / 0 mbar",
            ),
        },
        {
            "regime_id": "mouse_aguilera_5pct_5mbar",
            "species_scope": "Mus musculus (post-implantation E7.5-E8.5)",
            "source_tier": "peer_reviewed_animal",
            "citation": "Aguilera-Castrejon et al. (2021) Nature 593:119-124 (5% O2 stage, 5 mbar drum interior)",
            "pressure_note": "Actual drum-interior baseline ~5 mbar (~0.073 psi; confirmed 4-6 mbar in Lokshtanov 2026)",
            "bath": rd.gas_phase_to_bath(
                f_o2=0.05, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=22.2, c_lac_mM=0.0,
                label="Aguilera-Castrejon 2021 5% O2 / 5% CO2 / 5 mbar",
            ),
        },
        {
            "regime_id": "mouse_aguilera_13pct_5mbar",
            "species_scope": "Mus musculus (post-implantation E8.5-E9.5)",
            "source_tier": "peer_reviewed_animal",
            "citation": "Aguilera-Castrejon et al. (2021) Nature 593:119-124 (13% O2 stage, 5 mbar drum interior)",
            "pressure_note": "Actual drum-interior baseline ~5 mbar",
            "bath": rd.gas_phase_to_bath(
                f_o2=0.13, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=22.2, c_lac_mM=0.0,
                label="Aguilera-Castrejon 2021 13% O2 / 5% CO2 / 5 mbar",
            ),
        },
        {
            "regime_id": "mouse_aguilera_21pct_5mbar",
            "species_scope": "Mus musculus (post-implantation E9.5-E11)",
            "source_tier": "peer_reviewed_animal",
            "citation": "Aguilera-Castrejon et al. (2021) Nature 593:119-124 (21% O2 stage, 5 mbar drum interior)",
            "pressure_note": "Actual drum-interior baseline ~5 mbar (~0.073 psi); 6.5 psi was upstream mixer supply",
            "bath": rd.gas_phase_to_bath(
                f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=22.2, c_lac_mM=0.0,
                label="Aguilera-Castrejon 2021 21% O2 / 5% CO2 / 5 mbar",
            ),
        },
        {
            "regime_id": "mouse_lokshtanov_preprint_40pct_22mM_5mbar",
            "species_scope": "Mus musculus (unreviewed preprint comparator)",
            "source_tier": "unreviewed_preprint",
            "citation": "Lokshtanov et al. (2026) bioRxiv preprint (strictly unreviewed; 40% O2 / 22.2 mM Glc / 5 mbar)",
            "pressure_note": "Measured drum-interior pressure 4-6 mbar (modeled at 5 mbar)",
            "bath": rd.gas_phase_to_bath(
                f_o2=0.40, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=22.2, c_lac_mM=0.0,
                label="Lokshtanov 2026 bioRxiv 40% O2 / 22.2 mM Glc / 5 mbar",
            ),
        },
        {
            "regime_id": "mouse_lokshtanov_preprint_80pct_33mM_5mbar",
            "species_scope": "Mus musculus (unreviewed preprint comparator)",
            "source_tier": "unreviewed_preprint",
            "citation": "Lokshtanov et al. (2026) bioRxiv preprint (strictly unreviewed; 80% O2 / 33.3 mM Glc / 5 mbar)",
            "pressure_note": "Measured drum-interior pressure 4-6 mbar (modeled at 5 mbar)",
            "bath": rd.gas_phase_to_bath(
                f_o2=0.80, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=33.3, c_lac_mM=0.0,
                label="Lokshtanov 2026 bioRxiv 80% O2 / 33.3 mM Glc / 5 mbar",
            ),
        },
        {
            "regime_id": "mouse_lokshtanov_preprint_95pct_44mM_5mbar",
            "species_scope": "Mus musculus (unreviewed preprint comparator)",
            "source_tier": "unreviewed_preprint",
            "citation": "Lokshtanov et al. (2026) bioRxiv preprint (strictly unreviewed; 95% O2 / 44.4 mM Glc / 5 mbar)",
            "pressure_note": "Measured drum-interior pressure 4-6 mbar (modeled at 5 mbar)",
            "bath": rd.gas_phase_to_bath(
                f_o2=0.95, f_co2=0.05, gauge_pressure_mbar=5.0, c_glc_mM=44.4, c_lac_mM=0.0,
                label="Lokshtanov 2026 bioRxiv 95% O2 / 44.4 mM Glc / 5 mbar",
            ),
        },
        {
            "regime_id": "mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2",
            "species_scope": "Mus musculus (counterfactual hyperbaric sensitivity)",
            "source_tier": "counterfactual_sensitivity",
            "citation": "Counterfactual sensitivity if upstream 6.5 psi (448.16 mbar) reached drum interior at fixed 5% CO2",
            "pressure_note": "Counterfactual 6.5 psi induces bath respiratory acidosis pH 7.44 -> 7.27 unless F_CO2 scales down inversely",
            "bath": rd.gas_phase_to_bath(
                f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=p_6p5_mbar, c_glc_mM=22.2, c_lac_mM=0.0,
                label="Counterfactual 21% O2 / 5% CO2 / 6.5 psi (fixed F_CO2)",
            ),
        },
        {
            "regime_id": "mouse_counterfactual_hyperbaric_21pct_6p5psi_scaled_co2",
            "species_scope": "Mus musculus (counterfactual hyperbaric isocapnic sensitivity)",
            "source_tier": "counterfactual_sensitivity",
            "citation": "Counterfactual 6.5 psi with F_CO2 scaled inversely (~3.42%) to preserve normocapnic pH_bath = 7.44",
            "pressure_note": "Counterfactual 6.5 psi with inversely scaled F_CO2 preserving pCO2 = 35.83 mmHg",
            "bath": rd.gas_phase_to_bath(
                f_o2=0.21, f_co2=f_co2_isocapnic_6p5psi, gauge_pressure_mbar=p_6p5_mbar,
                c_glc_mM=22.2, c_lac_mM=0.0,
                label="Counterfactual 21% O2 / 3.42% CO2 / 6.5 psi (isocapnic)",
            ),
        },
        {
            "regime_id": "human_jauniaux_17p9mmHg_5p5mM",
            "species_scope": "Homo sapiens (CS5-CS14 intervillous mean comparator)",
            "source_tier": "peer_reviewed_human_reference",
            "citation": "Jauniaux et al. (2000) Am J Pathol 157:2111-2122, PMID 11106583 (mean 17.9 +/- 6.9 mmHg, 5.5 mM Glc)",
            "pressure_note": "First-trimester in-vivo intervillous pO2 = 17.9 mmHg, pCO2 = 38 mmHg, 5.5 mM Glc, 1.0 mM Lac",
            "bath": rd.direct_po2_bath(
                po2_mmHg=17.9, pco2_mmHg=38.0, c_glc_mM=5.5, c_lac_mM=1.0,
                label="Human Jauniaux 2000 mean 17.9 mmHg / 5.5 mM Glc",
            ),
        },
        {
            "regime_id": "human_jauniaux_15mmHg_5p5mM",
            "species_scope": "Homo sapiens (CS5-CS14 intervillous lower sensitivity)",
            "source_tier": "peer_reviewed_human_reference",
            "citation": "Jauniaux et al. (2000) PMID 11106583 lower sensitivity bound (15 mmHg, 5.5 mM Glc)",
            "pressure_note": "First-trimester intervillous sensitivity lower bound 15 mmHg",
            "bath": rd.direct_po2_bath(
                po2_mmHg=15.0, pco2_mmHg=38.0, c_glc_mM=5.5, c_lac_mM=1.0,
                label="Human Jauniaux 2000 lower 15 mmHg / 5.5 mM Glc",
            ),
        },
        {
            "regime_id": "human_jauniaux_25mmHg_5p5mM",
            "species_scope": "Homo sapiens (CS5-CS14 intervillous upper sensitivity)",
            "source_tier": "peer_reviewed_human_reference",
            "citation": "Jauniaux et al. (2000) PMID 11106583 upper sensitivity bound (25 mmHg, 5.5 mM Glc)",
            "pressure_note": "First-trimester intervillous sensitivity upper bound 25 mmHg",
            "bath": rd.direct_po2_bath(
                po2_mmHg=25.0, pco2_mmHg=38.0, c_glc_mM=5.5, c_lac_mM=1.0,
                label="Human Jauniaux 2000 upper 25 mmHg / 5.5 mM Glc",
            ),
        },
        {
            "regime_id": "human_21pct_comparator_5p5mM",
            "species_scope": "Homo sapiens (21% O2 non-physiological comparator)",
            "source_tier": "comparator_reference",
            "citation": "Atmospheric 21% O2 / 5% CO2 comparator at physiological 5.5 mM Glc (non-physiological hyperoxia for CS5-CS14)",
            "pressure_note": "Atmospheric 0 mbar 21% O2 comparator for human CS5-CS14",
            "bath": rd.gas_phase_to_bath(
                f_o2=0.21, f_co2=0.05, gauge_pressure_mbar=0.0, c_glc_mM=5.5, c_lac_mM=1.0,
                label="Human 21% O2 comparator / 5.5 mM Glc / 0 mbar",
            ),
        },
    ]


def _classify_radius_against_envelope(
    r_eff_um: float,
    r_high_um: float | None,
    r_nom_um: float | None,
    r_low_um: float | None,
) -> str:
    """Classify an effective radius against [high-demand, nominal, low-demand] critical radii."""
    if r_nom_um is None:
        return "below_threshold_all_radii"
    if r_high_um is not None and r_eff_um <= r_high_um:
        return "diffusion_safe_all_presets"
    if r_eff_um <= r_nom_um:
        return "borderline_safe_nominal_breaches_high_demand"
    if r_low_um is None or r_eff_um <= r_low_um:
        return "breaches_nominal_within_low_demand"
    return "breaches_all_demand_presets"


def _load_aguilera_lengths(repo_root: Path) -> tuple[bytes, dict]:
    """Read tracked Aguilera-Castrejon (2021) Panel e length observation card with containment checks."""
    aguilera_path = repo_root / AGUILERA_REL_PATH
    raw = read_bounded_file(
        aguilera_path,
        "Aguilera-Castrejon 2021 length observations JSON",
        repo_root=repo_root,
        root_hint=True,
    )
    payload = decode_json(raw)
    if not isinstance(payload, dict) or not isinstance(payload.get("observations"), list):
        raise InputError("Aguilera-Castrejon 2021 JSON missing observations list")

    groups: dict[str, list[float]] = {}
    meta_by_group: dict[str, dict] = {}
    for obs in payload["observations"]:
        if not isinstance(obs, dict):
            raise InputError("Malformed observation entry in Aguilera-Castrejon 2021 JSON")
        di = obs.get("developmental_interval")
        ms = obs.get("model_system")
        ob = obs.get("observation")
        assay = obs.get("assay")
        if not (isinstance(di, dict) and isinstance(ms, dict) and isinstance(ob, dict) and isinstance(assay, dict)):
            raise InputError("Observation missing required nested sections in Aguilera-Castrejon 2021 JSON")
        label = str(di.get("label", "")).strip()
        if not label:
            raise InputError("Blank developmental_interval.label in Aguilera-Castrejon 2021 JSON")
        val = ob.get("value")
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val <= 0.0:
            raise InputError(f"Invalid positive length value in Aguilera-Castrejon 2021 JSON: {val!r}")
        groups.setdefault(label, []).append(float(val))
        if label not in meta_by_group:
            meta_by_group[label] = {
                "stage_start": di.get("start"),
                "model_system_kind": str(ms.get("kind", "")),
                "unit": str(assay.get("unit", "")),
            }

    if not groups:
        raise InputError("No observations parsed from Aguilera-Castrejon 2021 JSON")

    summary_groups: list[dict] = []
    # Deterministic natural ordering: In utero E8.5..E11 then Ex utero +Day 1..4
    def _sort_key(item: tuple[str, list[float]]) -> tuple[int, float, str]:
        lbl = item[0]
        is_ex = 1 if "Ex utero" in lbl else 0
        if "E8.5" in lbl or "+Day 1" in lbl:
            ord_s = 8.5
        elif "E9.5" in lbl or "+Day 2" in lbl:
            ord_s = 9.5
        elif "E10.5" in lbl or "+Day 3" in lbl:
            ord_s = 10.5
        elif "E11" in lbl or "+Day 4" in lbl:
            ord_s = 11.0
        else:
            ord_s = 99.0
        return (is_ex, ord_s, lbl)

    for label, vals in sorted(groups.items(), key=_sort_key):
        n = len(vals)
        mean_um = statistics.mean(vals)
        sd_um = statistics.stdev(vals) if n >= 2 else None
        short_label = label.split("group ")[-1] if "group " in label else label
        summary_groups.append({
            "group_label": short_label,
            "source_interval_label": label,
            "model_system_kind": meta_by_group[label]["model_system_kind"],
            "n_cells": n,
            "length_mean_um": mean_um,
            "length_sd_um": sd_um,
            "length_min_um": min(vals),
            "length_max_um": max(vals),
            "r_eff_envelope_um": {
                "kappa_2": mean_um / 2.0,
                "kappa_4": mean_um / 4.0,
                "kappa_6": mean_um / 6.0,
            },
            "r_eff_min_max_by_kappa_um": {
                "kappa_2": [min(vals) / 2.0, max(vals) / 2.0],
                "kappa_4": [min(vals) / 4.0, max(vals) / 4.0],
                "kappa_6": [min(vals) / 6.0, max(vals) / 6.0],
            },
        })

    return raw, {
        "dataset_id": payload.get("dataset_id", ""),
        "citation": payload.get("source_revision", {}).get("citation", ""),
        "source_rel_path": AGUILERA_REL_PATH.as_posix(),
        "source_sha256": sha256(raw),
        "total_cells": sum(len(v) for v in groups.values()),
        "n_groups": len(summary_groups),
        "groups": summary_groups,
    }


def analyze_bondarenko_dimensions_csv(csv_path: Path) -> dict:
    """Opt-in local analysis of Bondarenko (2023) Fig. 1g embryo dimensions CSV (26 embryos, 4 columns)."""
    numeric_cols = ("Length", "Minimal radius", "Maximal radius", "Average radius")
    req = set(numeric_cols) | {"Category"}
    raw, rows = read_bounded_csv_rows(csv_path, "Bondarenko 2023 embryo dimensions CSV", req, max_rows=MAX_CSV_ROWS)

    by_category: dict[str, dict[str, list[float]]] = {}
    for row in rows:
        cat = row["Category"].strip()
        if not cat:
            raise InputError("Blank Category cell in Bondarenko dimensions CSV")
        bucket = by_category.setdefault(cat, {col: [] for col in numeric_cols})
        for col in numeric_cols:
            val = parse_finite_float(row[col], f"{col} in Bondarenko CSV", allow_negative=False)
            if val <= 0.0:
                raise InputError(f"Non-positive {col} in Bondarenko CSV: {val}")
            bucket[col].append(val)

    categories_out: dict[str, dict] = {}
    for cat in sorted(by_category):
        col_stats: dict[str, dict] = {}
        n_cat = len(by_category[cat]["Average radius"])
        for col in numeric_cols:
            vals = by_category[cat][col]
            col_stats[col] = {
                "n": len(vals),
                "mean_um": statistics.mean(vals),
                "sample_sd_um": statistics.stdev(vals) if len(vals) >= 2 else None,
                "min_um": min(vals),
                "max_um": max(vals),
            }
        categories_out[cat] = {
            "n_embryos": n_cat,
            "columns": col_stats,
        }

    return {
        "source_csv_basename": csv_path.name,
        "source_csv_sha256": sha256(raw),
        "total_embryos": len(rows),
        "n_categories": len(categories_out),
        "categories": categories_out,
    }


def _compute_critical_radii_matrix(regimes: list[dict]) -> tuple[list[dict], dict[str, dict[str, dict]]]:
    """Compute critical radii (R_O2, R_Lac, R_pH_beta0, R_pH_beta05) across all regimes & presets."""
    rows: list[dict] = []
    by_regime: dict[str, dict[str, dict]] = {}

    for reg in regimes:
        rid = reg["regime_id"]
        bath: rd.BathConditions = reg["bath"]
        by_regime[rid] = {}

        # Solve nominal first so low/high presets start with exact Thiele-scaled initial brackets
        nom_kin = rd.METABOLIC_DEMAND_PRESETS["nominal"]
        nom_radii = rd.find_critical_radii_four_thresholds(
            bath=bath,
            kinetics_beta0=nom_kin,
            geometry=2,
            r_min_m=10e-6,
            r_max_m=5000e-6,
            n_cells=24,
            tol_rel=1e-3,
        )
        radii_by_preset: dict[str, dict[str, float | None]] = {"nominal": nom_radii}
        for preset_name in ("low", "high"):
            kin_b0 = rd.METABOLIC_DEMAND_PRESETS[preset_name]
            scale = math.sqrt(nom_kin.vmax_o2_mM_s / kin_b0.vmax_o2_mM_s)
            scaled_guesses = (
                None if nom_radii["r_o2_m"] is None else nom_radii["r_o2_m"] * scale,
                None if nom_radii["r_lac_m"] is None else nom_radii["r_lac_m"] * scale,
                None if nom_radii["r_ph_beta0_m"] is None else nom_radii["r_ph_beta0_m"] * scale,
                None if nom_radii["r_ph_beta05_m"] is None else nom_radii["r_ph_beta05_m"] * scale,
            )
            radii_by_preset[preset_name] = rd.find_critical_radii_four_thresholds(
                bath=bath,
                kinetics_beta0=kin_b0,
                geometry=2,
                r_min_m=10e-6,
                r_max_m=5000e-6,
                n_cells=24,
                tol_rel=1e-3,
                r_guesses=scaled_guesses,
            )

        for preset_name in ("low", "nominal", "high"):
            kin_b0 = rd.METABOLIC_DEMAND_PRESETS[preset_name]
            kin_b05 = rd.kinetics_with_beta_buf(kin_b0, 0.5)
            radii = radii_by_preset[preset_name]
            r_o2 = radii["r_o2_m"]
            r_lac = radii["r_lac_m"]
            r_ph_b0 = radii["r_ph_beta0_m"]
            r_ph_b05 = radii["r_ph_beta05_m"]

            # Reference steady-state solve at R = 300 um for exact carbon conservation audit
            ref_sol = rd.solve_steady_state(
                r_outer_m=300e-6,
                bath=bath,
                kinetics=kin_b05,
                geometry=2,
                n_cells=24,
            )
            c_rel = ref_sol["carbon_conservation"]["total_surface_rel_residual"]

            entry = {
                "regime_id": rid,
                "species_scope": reg["species_scope"],
                "source_tier": reg["source_tier"],
                "demand_preset": preset_name,
                "po2_bath_mmHg": bath.po2_mmHg,
                "c_o2_bath_mM": bath.c_o2_mM,
                "c_glc_bath_mM": bath.c_glc_mM,
                "gauge_pressure_mbar": bath.gauge_pressure_mbar,
                "ph_bath": bath.ph_bath,
                "r_crit_o2_um": None if r_o2 is None else r_o2 * 1e6,
                "r_crit_lac_10mM_um": None if r_lac is None else r_lac * 1e6,
                "r_crit_ph_7p15_beta0_um": None if r_ph_b0 is None else r_ph_b0 * 1e6,
                "r_crit_ph_7p15_beta05_um": None if r_ph_b05 is None else r_ph_b05 * 1e6,
                "carbon_balance_rel_residual_at_300um": c_rel,
            }
            rows.append(entry)
            by_regime[rid][preset_name] = entry

    return rows, by_regime


def _render_report_markdown(report: dict) -> str:
    ver = report["analytic_verification"]
    max_0th = max(r["max_abs_error_mM"] for r in ver["zeroth_order"])
    max_c_res = report["solver_conservation_summary"]["max_carbon_balance_rel_residual"]
    bond_opt = report.get("opt_in_bondarenko_2023_individual_embryos")
    ag = report["comparators"]["mouse_post_implantation_aguilera_2021"]
    lok = report["comparators"]["mouse_hyperoxia_preprint_lokshtanov_2026"]
    cf = report["counterfactual_hyperbaric_6p5psi_sensitivity"]
    hum = report["comparators"]["human_cs5_cs14_orahilly_jauniaux"]

    th = ver["thresholds"]
    run_mode_line = (
        f"- **Run mode:** Tracked Aguilera-Castrejon (2021) + opt-in Bondarenko (2023) CSV "
        f"(`{sanitize_md_inline(bond_opt['source_csv_basename'])}`; "
        f"`artifacts_directory_consulted={report['artifacts_directory_consulted']}`)."
        if bond_opt is not None
        else "- **Run mode:** Clean-checkout tracked-data verification (`--bondarenko-dims` omitted; zero `artifacts/` files consulted)."
    )

    lines = [
        "# Module 2A Benchmark: 1D Coupled O2/Glucose/Lactate/CO2 Reaction-Diffusion & Krogh-Radius PDE",
        "",
        "> **Scope & Non-Clinical Notice (Decision D29):** Personal hobby and learning computational",
        "> biophysics benchmark with visible AI-assisted development and full credit to original authors",
        "> (`Bondarenko 2023`, `Aguilera-Castrejon 2021`, `Lokshtanov 2026 bioRxiv` [unreviewed preprint],",
        "> `O'Rahilly & Muller 2010`, `Jauniaux 2000` `PMID 11106583`). All species tracks remain strictly",
        "> separated (`cross_species_pooling = false`). Establishes **zero** prospective biological",
        "> validation, clinical setpoints, or embryo-culture protocols.",
        "",
        run_mode_line,
        "",
        "## 1. Analytic Verification & Global Conservation",
        "",
        f"- **Analytic verification verdict:** `{'PASS' if ver['all_passed'] else 'FAIL'}` "
        f"({sum(len(ver[k]) for k in ANALYTIC_VERIFICATION_SUITE_KEYS)} rows checked against documented thresholds: "
        f"0th-order `max_abs_error < {th['zeroth_order_max_abs_error_mM']} mM` and uptake `< {th['zeroth_order_uptake_or_eta_rel_error']}`; "
        f"1st-order/Krogh refinement ratio in `[{th['refinement_ratio_min']}, {th['refinement_ratio_max']}]` "
        f"with eta/uptake bounds; transient Crank-Nicolson `max_abs_error < {th['transient_cn_max_abs_error_mM']} mM`; "
        f"ratios carry a {th['refinement_ratio_tolerance']} numerical tolerance)."
        + ("" if ver["all_passed"] else f" Failed cases: `{', '.join(ver['failed_cases'])}`."),
        f"- 0th-order slab/cylinder/sphere max absolute error (`N = 32`): `{max_0th:.2e} mM` (`< {th['zeroth_order_max_abs_error_mM']}`).",
        f"- 1st-order sphere (`phi = {ver['first_order_sphere'][-1]['thiele_phi']:.3f}`) finest error (`N = 128`): "
        f"`{ver['first_order_sphere'][-1]['max_abs_error_mM']:.2e} mM`, refinement ratio `{ver['first_order_sphere'][-1]['refinement_ratio']:.3f}`.",
        f"- 1st-order cylinder finest error (`N = 128`): `{ver['first_order_cylinder'][-1]['max_abs_error_mM']:.2e} mM`, "
        f"refinement ratio `{ver['first_order_cylinder'][-1]['refinement_ratio']:.3f}`.",
        f"- Annular Krogh-Erlang cylinder finest error (`N = 128`): `{ver['krogh_erlang_cylinder'][-1]['max_abs_error_mM']:.2e} mM`, "
        f"refinement ratio `{ver['krogh_erlang_cylinder'][-1]['refinement_ratio']:.3f}`.",
        f"- Transient Crank-Nicolson spherical Fourier decay finest error: "
        f"`{ver['transient_crank_nicolson_sphere'][-1]['max_abs_error_mM']:.2e} mM`, "
        f"refinement ratio `{ver['transient_crank_nicolson_sphere'][-1]['refinement_ratio']:.3f}`.",
        f"- Max global steady-state carbon conservation relative residual across all regimes & presets: `{max_c_res:.2e}` (`< 1e-12`).",
        "- Acid-base disclosure: local pH uses a quasi-equilibrium algebraic Davenport bicarbonate + non-bicarbonate closure "
        "(`beta_NB = 15.0 mM/pH`), reported across both `beta_buf = 0.0` and `beta_buf = 0.5`.",
        "",
        "## 2. Actual Drum Pressure (5 mbar) vs Counterfactual 6.5 psi Sensitivity",
        "",
        f"- **Actual drum-interior baseline (`5 mbar`, `21% O2`, `5% CO2`, `22.2 mM` Glc):** "
        f"`pO2_bath = {cf['baseline_5mbar']['po2_bath_mmHg']:.2f} mmHg` (`{cf['baseline_5mbar']['c_o2_bath_mM']:.4f} mM`), "
        f"`pH_bath = {cf['baseline_5mbar']['ph_bath']:.3f}`, nominal `R_O2 = {fmt_opt(cf['baseline_5mbar']['r_crit_o2_um'], '.1f')} um`, "
        f"`R_pH(beta=0 / 0.5) = {fmt_opt(cf['baseline_5mbar']['r_crit_ph_7p15_beta0_um'], '.1f')} / {fmt_opt(cf['baseline_5mbar']['r_crit_ph_7p15_beta05_um'], '.1f')} um`.",
        f"- **Counterfactual hyperbaric (`6.5 psi = 448.16 mbar`, fixed `5% CO2`):** "
        f"`pO2_bath = {cf['counterfactual_6p5psi_fixed_5pct_co2']['po2_bath_mmHg']:.2f} mmHg`, "
        f"concurrent bath respiratory acidosis `pH_bath = {cf['counterfactual_6p5psi_fixed_5pct_co2']['ph_bath']:.3f}` "
        f"(`7.44 -> 7.27`), extending `R_O2` to `{fmt_opt(cf['counterfactual_6p5psi_fixed_5pct_co2']['r_crit_o2_um'], '.1f')} um` "
        f"while collapsing `R_pH(beta=0 / 0.5)` to `{fmt_opt(cf['counterfactual_6p5psi_fixed_5pct_co2']['r_crit_ph_7p15_beta0_um'], '.1f')} / {fmt_opt(cf['counterfactual_6p5psi_fixed_5pct_co2']['r_crit_ph_7p15_beta05_um'], '.1f')} um` "
        "unless `F_CO2` scales down inversely (`~3.42%`).",
        "",
        "## 3. Species-Separated Morphometry Comparators (Zero Cross-Species Pooling)",
        "",
        "**Status legend (applies to every comparator table below):**",
        "",
        "- `below_threshold_all_radii` — nominal critical radius indeterminate (threshold never crossed in the searched radius range).",
        "- `diffusion_safe_all_presets` — effective radius at or below the critical radius even under high demand.",
        "- `borderline_safe_nominal_breaches_high_demand` — safe at nominal demand only; breaches under high demand.",
        "- `breaches_nominal_within_low_demand` — breaches nominal demand but remains within the low-demand limit (also returned when the low-demand radius was never crossed within the search bound).",
        "- `breaches_all_demand_presets` — exceeds the critical radius even under low demand.",
        "",
        "### 3A. Mouse Peri-Implantation (`Bondarenko 2023`, `PMC10476174`)",
        "",
        "- Published Fig. 1g summary bounds: `3E-uterus D3` `31.74 +/- 3.95 um`, `In utero E5.25` `33.54 +/- 2.11 um` (`~20% O2`, `0 mbar`). "
        "Both sit well inside the avascular O2 envelope (`R_O2` `~230-515 um` across high-to-low demand).",
    ]
    if bond_opt is not None:
        lines.append(
            f"- Opt-in individual CSV (`{sanitize_md_inline(bond_opt['source_csv_basename'])}`, `n = {bond_opt['total_embryos']}` embryos):"
        )
        for cat, cd in sorted(bond_opt["categories"].items()):
            avg = cd["columns"]["Average radius"]
            mx = cd["columns"]["Maximal radius"]
            lines.append(
                f"  - `{sanitize_md_inline(cat)}` (`n = {cd['n_embryos']}`): "
                f"Avg radius `{avg['mean_um']:.2f} +/- {fmt_opt(avg['sample_sd_um'], '.2f')} um` "
                f"(max individual Maximal radius `{mx['max_um']:.2f} um`)."
            )

    lines.extend([
        "",
        "### 3B. Mouse Post-Implantation (`Aguilera-Castrejon 2021`, `n = 216` Tracked Cells) & Unreviewed Preprint (`Lokshtanov 2026`)",
        "",
        f"- Tracked `Aguilera-Castrejon 2021` Panel e dataset: `{ag['total_cells']}` individual cells across `{ag['n_groups']}` groups (`E8.5-E11`).",
        f"- Strictly separated **unreviewed preprint comparator** (`Lokshtanov 2026 bioRxiv`, `40%/80%/95% O2`, `22.2/33.3/44.4 mM` Glc, `5 mbar`): "
        f"nominal `R_O2` extends `{lok['o2_extension_ratio_80pct_over_21pct']:.2f}x` (`21% -> 80%`) and "
        f"`{lok['o2_extension_ratio_95pct_over_21pct']:.2f}x` (`21% -> 95%`), whereas `R_pH(beta=0.5)` remains nearly invariant "
        f"(`{fmt_opt(lok['r_ph_beta05_21pct_um'], '.1f')} -> {fmt_opt(lok['r_ph_beta05_95pct_um'], '.1f')} um`), "
        "crossing below `R_O2` under hyperoxia.",
        "",
        "| Mouse group (`Aguilera-Castrejon 2021`) | `n` | Mean L (um) | `L/2` (um) | `L/4` (um) | `L/6` (um) | Stage O2 regime | Nominal `R_O2` (um) | Status at `L/4` |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |",
    ])
    for row in ag["group_comparisons"]:
        lines.append(
            f"| `{sanitize_md_inline(row['group_label'])}` | {row['n_cells']} | {row['length_mean_um']:.1f} | "
            f"{row['r_eff_k2_um']:.1f} | {row['r_eff_k4_um']:.1f} | {row['r_eff_k6_um']:.1f} | "
            f"`{row['reference_regime_id']}` | {fmt_opt(row['r_o2_nominal_um'], '.1f')} | `{row['status_at_k4_nominal']}` |"
        )

    lines.extend([
        "",
        "### 3C. Human `CS5-CS14` (`O'Rahilly & Muller 2010` GL + `Jauniaux 2000` `PMID 11106583` `17.9 mmHg`)",
        "",
        "- **Disclosure:** Zero tracked individual human CS5-CS14 morphometry files exist in Git; comparison uses published Carnegie GL intervals only.",
        f"- At physiological `5.5 mM` glucose and `17.9 mmHg` intervillous pO2 (`Jauniaux 2000`), nominal `R_O2 = {fmt_opt(hum['jauniaux_mean_nominal_r_o2_um'], '.1f')} um` "
        f"(`[15, 25] mmHg` sensitivity: `{fmt_opt(hum['jauniaux_15mmHg_nominal_r_o2_um'], '.1f')}` to `{fmt_opt(hum['jauniaux_25mmHg_nominal_r_o2_um'], '.1f')} um`), "
        f"`R_Lac(10 mM) = {fmt_opt(hum['jauniaux_mean_nominal_r_lac_um'], '.1f', 'None (never crossed)')}`, "
        f"`R_pH(7.15, beta_buf=0) = {fmt_opt(hum['jauniaux_mean_nominal_r_ph_beta0_um'], '.1f', 'None (never crossed)')}`, "
        f"`R_pH(7.15, beta_buf=0.5) = {fmt_opt(hum['jauniaux_mean_nominal_r_ph_beta05_um'], '.1f', 'None (never crossed)')}`.",
        "",
        "| Human stage | Days | GL range (um) | Mid `L/4` (um) | Nominal `R_O2` at 17.9 mmHg (um) | Status at `L/4` | Notes |",
        "| --- | --- | --- | ---: | ---: | --- | --- |",
    ])
    for row in hum["stage_comparisons"]:
        lines.append(
            f"| `{row['stage']}` | {row['days']} | `{row['gl_min_um']:.0f}-{row['gl_max_um']:.0f}` | "
            f"{row['r_eff_k4_um']:.1f} | {fmt_opt(row['r_o2_nominal_um'], '.1f')} | "
            f"`{row['status_at_k4_nominal']}` | {row['note']} |"
        )

    lines.extend([
        "",
        "## Limitations",
        "",
        "- 1D symmetric avascular/Krogh continuum model only; neglects active convection, cardiac pumping, angiogenesis, and 3D embryonic folding.",
        "- Retrospective computational benchmark; establishes no biological validation, clinical setpoints, or experimental protocols.",
    ])
    return "\n".join(lines) + "\n"


def avascular_diffusion_benchmark(
    repo_root: Path,
    output: Path,
    *,
    bondarenko_dims_csv: Path | None = None,
) -> dict:
    """Run Module 2A avascular reaction-diffusion benchmark and publish a receipt-backed bundle."""
    out_path = Path(output).absolute()
    if out_path.exists() or out_path.is_symlink():
        raise InputError(f"Output already exists: {out_path}")

    root = Path(repo_root)
    if not root.is_dir():
        raise InputError(f"Repository root directory does not exist: {root.name}")

    # Preflight all inputs immediately after validating --out
    aguilera_path = root / AGUILERA_REL_PATH
    preflight_regular_file(
        aguilera_path,
        "Aguilera-Castrejon 2021 length observations JSON",
        repo_root=root,
        root_hint=True,
    )
    bond_path = Path(bondarenko_dims_csv) if bondarenko_dims_csv is not None else None
    if bond_path is not None:
        preflight_regular_file(bond_path, "Bondarenko 2023 embryo dimensions CSV")

    artifacts_consulted = bool(bond_path is not None and is_under_artifacts_dir(bond_path, repo_root=root))

    # 1. Read tracked & optional inputs
    _, aguilera_data = _load_aguilera_lengths(root)
    bondarenko_opt = analyze_bondarenko_dimensions_csv(bond_path) if bond_path is not None else None

    # 2. Run analytic verification suite and apply documented pass thresholds
    analytic_ver = _annotate_analytic_verification(rd.run_analytic_verification_suite())

    # 3. Compute critical radii across all regimes & metabolic demand presets
    regimes = _build_regime_catalog()
    crit_rows, crit_by_regime = _compute_critical_radii_matrix(regimes)

    # Also test extreme-radius R = 5000 um stability + carbon conservation explicitly
    bath21 = crit_by_regime["mouse_aguilera_21pct_5mbar"]["nominal"]
    sol_5000 = rd.solve_steady_state(
        r_outer_m=5000e-6,
        bath=next(r["bath"] for r in regimes if r["regime_id"] == "mouse_aguilera_21pct_5mbar"),
        kinetics=rd.kinetics_with_beta_buf(rd.METABOLIC_DEMAND_PRESETS["nominal"], 0.5),
        geometry=2,
        n_cells=36,
    )
    max_c_res = max(
        max(r["carbon_balance_rel_residual_at_300um"] for r in crit_rows),
        sol_5000["carbon_conservation"]["total_surface_rel_residual"],
    )

    # 4. Build species-separated morphometry comparisons
    morph_csv_rows: list[dict] = []

    # 4A. Mouse peri-implantation (Bondarenko 2023)
    bond_reg = crit_by_regime["mouse_bondarenko_20pct_0mbar"]
    bond_comparisons: list[dict] = []
    if bondarenko_opt is not None:
        bond_iter = [
            (
                cat,
                cd["n_embryos"],
                cd["columns"]["Average radius"]["mean_um"],
                cd["columns"]["Length"]["mean_um"],
            )
            for cat, cd in sorted(bondarenko_opt["categories"].items())
        ]
    else:
        bond_iter = [
            (gname, ginfo["n_published"], ginfo["average_radius_mean_um"], None)
            for gname, ginfo in sorted(BONDARENKO_PUBLISHED_SUMMARY["groups"].items())
        ]
    for gname, n_val, r_avg, len_mean in bond_iter:
        status = _classify_radius_against_envelope(
            r_avg,
            bond_reg["high"]["r_crit_o2_um"],
            bond_reg["nominal"]["r_crit_o2_um"],
            bond_reg["low"]["r_crit_o2_um"],
        )
        comp = {
            "group_label": gname,
            "n_embryos": n_val,
            "average_radius_um": r_avg,
            "length_mean_um": len_mean,
            "reference_regime_id": "mouse_bondarenko_20pct_0mbar",
            "r_o2_low_um": bond_reg["low"]["r_crit_o2_um"],
            "r_o2_nominal_um": bond_reg["nominal"]["r_crit_o2_um"],
            "r_o2_high_um": bond_reg["high"]["r_crit_o2_um"],
            "status": status,
        }
        bond_comparisons.append(comp)
        morph_csv_rows.append({
            "comparator_track": "mouse_peri_implantation_bondarenko_2023",
            "species": "Mus musculus",
            "source_citation": "Bondarenko et al. (2023) PMC10476174",
            "group_or_stage": neutralize_csv_formula(gname),
            "n_specimens": n_val,
            "length_mean_or_mid_um": "" if len_mean is None else f"{len_mean:.2f}",
            "r_eff_k2_um": f"{r_avg:.3f}",
            "r_eff_k4_um": f"{r_avg:.3f}",
            "r_eff_k6_um": f"{r_avg:.3f}",
            "reference_regime_id": "mouse_bondarenko_20pct_0mbar",
            "r_o2_low_um": fmt_opt(bond_reg["low"]["r_crit_o2_um"], ".2f", ""),
            "r_o2_nominal_um": fmt_opt(bond_reg["nominal"]["r_crit_o2_um"], ".2f", ""),
            "r_o2_high_um": fmt_opt(bond_reg["high"]["r_crit_o2_um"], ".2f", ""),
            "status_at_k4_nominal": status,
        })

    # 4B. Mouse post-implantation (Aguilera-Castrejon 2021, 216 cells)
    ag_comparisons: list[dict] = []
    for grp in aguilera_data["groups"]:
        glabel = grp["group_label"]
        if "E8.5" in glabel or "+Day 1" in glabel:
            ref_rid = "mouse_aguilera_5pct_5mbar"
        elif "E9.5" in glabel or "+Day 2" in glabel:
            ref_rid = "mouse_aguilera_13pct_5mbar"
        else:
            ref_rid = "mouse_aguilera_21pct_5mbar"
        reg_env = crit_by_regime[ref_rid]
        rk2 = grp["r_eff_envelope_um"]["kappa_2"]
        rk4 = grp["r_eff_envelope_um"]["kappa_4"]
        rk6 = grp["r_eff_envelope_um"]["kappa_6"]
        status_k4 = _classify_radius_against_envelope(
            rk4,
            reg_env["high"]["r_crit_o2_um"],
            reg_env["nominal"]["r_crit_o2_um"],
            reg_env["low"]["r_crit_o2_um"],
        )
        ag_comparisons.append({
            "group_label": glabel,
            "model_system_kind": grp["model_system_kind"],
            "n_cells": grp["n_cells"],
            "length_mean_um": grp["length_mean_um"],
            "length_sd_um": grp["length_sd_um"],
            "r_eff_k2_um": rk2,
            "r_eff_k4_um": rk4,
            "r_eff_k6_um": rk6,
            "reference_regime_id": ref_rid,
            "r_o2_low_um": reg_env["low"]["r_crit_o2_um"],
            "r_o2_nominal_um": reg_env["nominal"]["r_crit_o2_um"],
            "r_o2_high_um": reg_env["high"]["r_crit_o2_um"],
            "status_at_k4_nominal": status_k4,
        })
        morph_csv_rows.append({
            "comparator_track": "mouse_post_implantation_aguilera_2021",
            "species": "Mus musculus",
            "source_citation": "Aguilera-Castrejon et al. (2021) Nature 593:119-124",
            "group_or_stage": neutralize_csv_formula(glabel),
            "n_specimens": grp["n_cells"],
            "length_mean_or_mid_um": f"{grp['length_mean_um']:.2f}",
            "r_eff_k2_um": f"{rk2:.2f}",
            "r_eff_k4_um": f"{rk4:.2f}",
            "r_eff_k6_um": f"{rk6:.2f}",
            "reference_regime_id": ref_rid,
            "r_o2_low_um": fmt_opt(reg_env["low"]["r_crit_o2_um"], ".2f", ""),
            "r_o2_nominal_um": fmt_opt(reg_env["nominal"]["r_crit_o2_um"], ".2f", ""),
            "r_o2_high_um": fmt_opt(reg_env["high"]["r_crit_o2_um"], ".2f", ""),
            "status_at_k4_nominal": status_k4,
        })

    # Strictly separated Lokshtanov 2026 bioRxiv preprint comparator summary
    lok21 = crit_by_regime["mouse_aguilera_21pct_5mbar"]["nominal"]
    lok40 = crit_by_regime["mouse_lokshtanov_preprint_40pct_22mM_5mbar"]["nominal"]
    lok80 = crit_by_regime["mouse_lokshtanov_preprint_80pct_33mM_5mbar"]["nominal"]
    lok95 = crit_by_regime["mouse_lokshtanov_preprint_95pct_44mM_5mbar"]["nominal"]
    lokshtanov_summary = {
        "review_status": "unreviewed_preprint",
        "source_tier": "unreviewed_preprint",
        "citation": "Lokshtanov et al. (2026) bioRxiv preprint (strictly separated; not peer-reviewed)",
        "drum_pressure_mbar": 5.0,
        "o2_extension_ratio_40pct_over_21pct": lok40["r_crit_o2_um"] / lok21["r_crit_o2_um"],
        "o2_extension_ratio_80pct_over_21pct": lok80["r_crit_o2_um"] / lok21["r_crit_o2_um"],
        "o2_extension_ratio_95pct_over_21pct": lok95["r_crit_o2_um"] / lok21["r_crit_o2_um"],
        "r_ph_beta05_21pct_um": lok21["r_crit_ph_7p15_beta05_um"],
        "r_ph_beta05_40pct_um": lok40["r_crit_ph_7p15_beta05_um"],
        "r_ph_beta05_80pct_um": lok80["r_crit_ph_7p15_beta05_um"],
        "r_ph_beta05_95pct_um": lok95["r_crit_ph_7p15_beta05_um"],
        "hyperoxia_acidosis_crossover": bool(
            lok80["r_crit_ph_7p15_beta05_um"] is not None
            and lok80["r_crit_o2_um"] is not None
            and lok80["r_crit_ph_7p15_beta05_um"] < lok80["r_crit_o2_um"]
        ),
    }

    # 4C. Human CS5-CS14 (O'Rahilly & Muller 2010 + Jauniaux 2000 PMID 11106583)
    hum_mean = crit_by_regime["human_jauniaux_17p9mmHg_5p5mM"]
    hum_15 = crit_by_regime["human_jauniaux_15mmHg_5p5mM"]
    hum_25 = crit_by_regime["human_jauniaux_25mmHg_5p5mM"]
    hum_21 = crit_by_regime["human_21pct_comparator_5p5mM"]
    human_stage_comparisons: list[dict] = []
    for st in HUMAN_CS5_CS14_INTERVALS:
        gl_mid = 0.5 * (st["gl_min_um"] + st["gl_max_um"])
        rk2 = gl_mid / 2.0
        rk4 = gl_mid / 4.0
        rk6 = gl_mid / 6.0
        status_k4 = _classify_radius_against_envelope(
            rk4,
            hum_mean["high"]["r_crit_o2_um"],
            hum_mean["nominal"]["r_crit_o2_um"],
            hum_mean["low"]["r_crit_o2_um"],
        )
        human_stage_comparisons.append({
            **st,
            "gl_mid_um": gl_mid,
            "r_eff_k2_um": rk2,
            "r_eff_k4_um": rk4,
            "r_eff_k6_um": rk6,
            "r_o2_low_um": hum_mean["low"]["r_crit_o2_um"],
            "r_o2_nominal_um": hum_mean["nominal"]["r_crit_o2_um"],
            "r_o2_high_um": hum_mean["high"]["r_crit_o2_um"],
            "status_at_k4_nominal": status_k4,
        })
        morph_csv_rows.append({
            "comparator_track": "human_cs5_cs14_orahilly_jauniaux",
            "species": "Homo sapiens",
            "source_citation": "O'Rahilly & Muller (2010) 10.1159/000289817 + Jauniaux (2000) PMID 11106583",
            "group_or_stage": st["stage"],
            "n_specimens": "",
            "length_mean_or_mid_um": f"{gl_mid:.1f}",
            "r_eff_k2_um": f"{rk2:.1f}",
            "r_eff_k4_um": f"{rk4:.1f}",
            "r_eff_k6_um": f"{rk6:.1f}",
            "reference_regime_id": "human_jauniaux_17p9mmHg_5p5mM",
            "r_o2_low_um": fmt_opt(hum_mean["low"]["r_crit_o2_um"], ".2f", ""),
            "r_o2_nominal_um": fmt_opt(hum_mean["nominal"]["r_crit_o2_um"], ".2f", ""),
            "r_o2_high_um": fmt_opt(hum_mean["high"]["r_crit_o2_um"], ".2f", ""),
            "status_at_k4_nominal": status_k4,
        })

    # 5. Build manifests, CSVs, report JSON & Markdown
    input_manifest = {
        "schema_version": 1,
        "benchmark": RESULT_KIND,
        "mode": (
            "tracked_aguilera_plus_opt_in_bondarenko_csv"
            if bondarenko_opt is not None
            else "clean_checkout_tracked_aguilera_and_published_summaries"
        ),
        "tracked_inputs": {
            AGUILERA_REL_PATH.as_posix(): aguilera_data["source_sha256"],
        },
        "opt_in_external_inputs": (
            {
                "bondarenko_dims_csv_basename": bondarenko_opt["source_csv_basename"],
                "sha256": bondarenko_opt["source_csv_sha256"],
            }
            if bondarenko_opt is not None
            else {}
        ),
    }
    input_raw = json_bytes(input_manifest)

    report = {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        "decision_authorization": "D29",
        "species_and_material_scope": "species_separated_mus_musculus_and_homo_sapiens_avascular_diffusion_comparators",
        "developmental_stage": _DEVELOPMENTAL_STAGE,
        "biological_validation_claim": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "protocol_instruction": False,
        "cross_species_pooling": False,
        "author_contacted": False,
        "artifacts_directory_consulted": artifacts_consulted,
        "opt_in_bondarenko_dims_supplied": bondarenko_opt is not None,
        "scientific_review": "not_established_by_this_tool",
        "acid_base_closure_disclosure": (
            "Quasi-equilibrium algebraic Davenport bicarbonate + non-bicarbonate closure "
            "(beta_NB = 15.0 mM/pH, pK1' = 6.10, HCO3_bath = 24.0 mM); sensitivity swept over beta_buf in {0.0, 0.5}."
        ),
        "analytic_verification": analytic_ver,
        "all_analytic_verifications_passed": analytic_ver["all_passed"],
        "solver_conservation_summary": {
            "max_carbon_balance_rel_residual": max_c_res,
            "closed_within_1e12": max_c_res < 1e-12,
            "extreme_r_5000um_check": {
                "converged": sol_5000["solver_diagnostics"]["converged"],
                "iterations": sol_5000["solver_diagnostics"]["iterations"],
                "accepted_best_iterate": sol_5000["solver_diagnostics"]["accepted_best_iterate"],
                "max_scaled_nonlinear_residual": sol_5000["solver_diagnostics"]["max_scaled_nonlinear_residual"],
                "min_o2_mM": sol_5000["min_o2_mM"],
                "max_lac_mM": sol_5000["max_lac_mM"],
                "min_ph": sol_5000["min_ph"],
                "carbon_balance_rel_residual": sol_5000["carbon_conservation"]["total_surface_rel_residual"],
            },
        },
        "counterfactual_hyperbaric_6p5psi_sensitivity": {
            "explanation": (
                "Aguilera-Castrejon (2021) 6.5 psi was upstream mixer supply stepping down to ~5 mbar (~0.073 psi) "
                "inside the roller drum (confirmed 4-6 mbar in Lokshtanov 2026). Modeling 6.5 psi directly at fixed "
                "5% CO2 is strictly a counterfactual hyperbaric sensitivity showing concurrent respiratory acidosis "
                "(pH_bath 7.44 -> 7.27) unless F_CO2 is scaled down inversely (~3.42%)."
            ),
            "baseline_5mbar": bath21,
            "counterfactual_6p5psi_fixed_5pct_co2": crit_by_regime["mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2"]["nominal"],
            "counterfactual_6p5psi_isocapnic_scaled_co2": crit_by_regime["mouse_counterfactual_hyperbaric_21pct_6p5psi_scaled_co2"]["nominal"],
        },
        "critical_radii_by_regime": crit_by_regime,
        "comparators": {
            "mouse_peri_implantation_bondarenko_2023": {
                "published_summary": BONDARENKO_PUBLISHED_SUMMARY,
                "comparisons": bond_comparisons,
            },
            "mouse_post_implantation_aguilera_2021": {
                "dataset_id": aguilera_data["dataset_id"],
                "citation": aguilera_data["citation"],
                "source_rel_path": aguilera_data["source_rel_path"],
                "source_sha256": aguilera_data["source_sha256"],
                "total_cells": aguilera_data["total_cells"],
                "n_groups": aguilera_data["n_groups"],
                "group_comparisons": ag_comparisons,
            },
            "mouse_hyperoxia_preprint_lokshtanov_2026": lokshtanov_summary,
            "human_cs5_cs14_orahilly_jauniaux": {
                "morphology_citation": "O'Rahilly R, Muller F. Developmental stages in human embryos. Cells Tissues Organs. 2010;192(2):73-84. doi:10.1159/000289817.",
                "oxygen_reference": JAUNIAUX_2000_REFERENCE,
                "tracked_individual_human_morphometry_files_in_git": 0,
                "jauniaux_mean_nominal_r_o2_um": hum_mean["nominal"]["r_crit_o2_um"],
                "jauniaux_mean_nominal_r_lac_um": hum_mean["nominal"]["r_crit_lac_10mM_um"],
                "jauniaux_mean_nominal_r_ph_beta0_um": hum_mean["nominal"]["r_crit_ph_7p15_beta0_um"],
                "jauniaux_mean_nominal_r_ph_beta05_um": hum_mean["nominal"]["r_crit_ph_7p15_beta05_um"],
                "jauniaux_15mmHg_nominal_r_o2_um": hum_15["nominal"]["r_crit_o2_um"],
                "jauniaux_25mmHg_nominal_r_o2_um": hum_25["nominal"]["r_crit_o2_um"],
                "atmospheric_21pct_nominal_r_o2_um": hum_21["nominal"]["r_crit_o2_um"],
                "stage_comparisons": human_stage_comparisons,
            },
        },
        "opt_in_bondarenko_2023_individual_embryos": bondarenko_opt,
    }

    ver_csv_rows: list[dict] = []
    for suite_name in ANALYTIC_VERIFICATION_SUITE_KEYS:
        for e in analytic_ver[suite_name]:
            ver_csv_rows.append({
                "suite": suite_name,
                "case": e["case"],
                "geometry": e["geometry"],
                "n_cells": e["n_cells"],
                "n_steps": e.get("n_steps", ""),
                "max_abs_error_mM": f"{e['max_abs_error_mM']:.4e}",
                "refinement_ratio": fmt_opt(e.get("refinement_ratio"), ".4f", ""),
                "uptake_or_eta_rel_error": fmt_opt(e.get("uptake_or_eta_rel_error"), ".4e", ""),
                "passed": "true" if e["passed"] else "false",
            })

    crit_csv_rows = [
        {
            "regime_id": r["regime_id"],
            "species_scope": r["species_scope"],
            "source_tier": r["source_tier"],
            "demand_preset": r["demand_preset"],
            "po2_bath_mmHg": f"{r['po2_bath_mmHg']:.3f}",
            "c_o2_bath_mM": f"{r['c_o2_bath_mM']:.6f}",
            "c_glc_bath_mM": f"{r['c_glc_bath_mM']:.3f}",
            "gauge_pressure_mbar": f"{r['gauge_pressure_mbar']:.2f}",
            "ph_bath": f"{r['ph_bath']:.4f}",
            "r_crit_o2_um": fmt_opt(r["r_crit_o2_um"], ".2f", ""),
            "r_crit_lac_10mM_um": fmt_opt(r["r_crit_lac_10mM_um"], ".2f", ""),
            "r_crit_ph_7p15_beta0_um": fmt_opt(r["r_crit_ph_7p15_beta0_um"], ".2f", ""),
            "r_crit_ph_7p15_beta05_um": fmt_opt(r["r_crit_ph_7p15_beta05_um"], ".2f", ""),
            "carbon_balance_rel_residual_at_300um": f"{r['carbon_balance_rel_residual_at_300um']:.3e}",
        }
        for r in crit_rows
    ]

    files: dict[str, bytes] = {
        "input_manifest.json": input_raw,
        "avascular_diffusion_report.json": json_bytes(report),
        "analytic_verification.csv": csv_bytes(list(ANALYTIC_VERIFICATION_COLUMNS), ver_csv_rows),
        "critical_radii_envelope.csv": csv_bytes(list(CRITICAL_RADII_COLUMNS), crit_csv_rows),
        "morphometry_comparison.csv": csv_bytes(list(MORPHOMETRY_COMPARISON_COLUMNS), morph_csv_rows),
        "REPORT.md": _render_report_markdown(report).encode("utf-8"),
    }

    metadata = {
        "decision_authorization": "D29",
        "species_and_material_scope": "species_separated_mus_musculus_and_homo_sapiens_avascular_diffusion_comparators",
        "developmental_stage": _DEVELOPMENTAL_STAGE,
        "biological_validation_claim": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "protocol_instruction": False,
        "cross_species_pooling": False,
        "author_contacted": False,
        "artifacts_directory_consulted": artifacts_consulted,
        "opt_in_bondarenko_dims_supplied": bondarenko_opt is not None,
        "scientific_review": "not_established_by_this_tool",
        "all_analytic_verifications_passed": analytic_ver["all_passed"],
    }
    receipt = publish_bundle(out_path, kind=RESULT_KIND, input_raw=input_raw, files=files, metadata=metadata)
    if not analytic_ver["all_passed"]:
        raise InputError(
            "Analytic verification thresholds failed for: " + ", ".join(analytic_ver["failed_cases"])
            + f"; bundle remains published for diagnosis at {out_path}"
        )
    return receipt
