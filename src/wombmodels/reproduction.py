"""Bounded offline reruns for supported synthetic dimensionless and explicitly reviewed dimensional bundle kinds.

This module never evaluates a bundle's command or executes bundle-supplied code.
It selects a constant trusted runner for the current package implementation. The
runner uses an isolated Python process, a scrubbed environment, a temporary
working directory, a timeout, and bounded stream capture. This is not a general
security sandbox for untrusted code.
"""
from __future__ import annotations

import argparse
import os
import platform
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

# The trusted runner is this current package file, never a path from a bundle.
# Direct execution with ``python -I`` needs the current source root added by the
# trusted runner itself; installed package imports use the normal package path.
if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from wombmodels import __version__, artifacts
from wombmodels.artifacts import (
    D29_BENCHMARK_SPECS,
    D29_OPT_IN_METADATA_FLAGS,
    D29_RERUN_ENTRY_POINTS,
    EMPIRICAL_BENCHMARK_BUNDLE_KINDS,
    MAX_JSON_BYTES,
    SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS,
    InputError,
    TrackedInputMissingError,
    VerificationGateError,
    decode_json,
    implementation_hashes,
    json_bytes,
    publish_bundle,
    read_bounded_regular_file,
    read_json,
    reproduction_plan,
    require_repo_root_dir,
    sha256,
    validate_explicit_repo_root,
)
from wombmodels.bundle_verification import MAX_FILE_BYTES, verify_bundle


RERUN_ENTRY_POINTS = {
    "synthetic_exchange_software_fixture": "simulate/1",
    "synthetic_exchange_observability_diagnostic": "identifiability/1",
    "dimensionless_transport_theory": "transport-model/1",
    "dimensionless_mechanics_theory": "mechanics-model/1",
    "dimensionless_transport_numerical_verification": "verify-transport/1",
    "dimensionless_mechanics_numerical_verification": "verify-mechanics/1",
    "dimensionless_transport_parameter_matrix_numerical_verification": "verify-transport-matrix/1",
    "dimensionless_transport_identifiability": "transport-identifiability/1",
    "dimensionless_collection_accounting": "collection-accounting/1",
    "dimensionless_growth_scaling_theory": "growth-scaling-model/1",
    "dimensionless_spatial_delivery_theory": "spatial-delivery-model/1",
    "dimensionless_growth_mechanics_theory": "growth-mechanics-model/1",
    "dimensionless_whole_path_twin": "whole-path-twin/1",
    "dimensionless_mechanical_twin": "mechanical-twin-model/1",
    "dimensionless_acquisition_spec": "acquisition-spec-model/1",
    "dimensionless_reciprocal_twin": "reciprocal-twin-model/1",
    "dimensionless_sensor_failover": "sensor-failover-model/1",
    "dimensionless_common_cause_fault": "common-cause-fault-model/1",
    "dimensionless_fault_detector_benchmark": "benchmark-fault-detectors/1",
    "dimensionless_alarm_persistence_benchmark": "benchmark-alarm-persistence/1",
    "dimensionless_multi_unit_contention": "multi-unit-contention-model/1",
    "dimensionless_transition_demand": "transition-demand-model/1",
    "dimensionless_station_observability": "station-observability/1",
    "dimensionless_cue_divergence": "cue-divergence/1",
    "dimensionless_mechanical_cue": "mechanical-cue/1",
    "dimensionless_shunt_redistribution": "shunt-redistribution/1",
    "dimensional_ovine_partial_fetal_support": "ovine-partial-support/1",
    "dimensional_ovine_support_extensions": "ovine-support-extensions/1",
    "dimensional_ovine_observability": "ovine-observability/1",
    "dimensional_ovine_handoff_compatibility": "ovine-handoff-compatibility/1",
    "dimensionless_platform_requirements": "platform-requirements-model/1",
    "synthetic_exchange_design_sweep": "design-sweep/1",
    "reviewed_evidence_map": "evidence-report/1",
    "developmental_observation_intake": "validate-observations/1",
    "mouse_embryo_length_split_audit": "audit-mouse-length-splits/1",
    "specimen_phenotype_intake": "validate-phenotypes/1",
    "machine_schematic": "schematics/1",
    "dimensionless_settlement_perfusion_bridge": "settlement-contribution/1",
    "dimensionless_habitat_occupancy_rollup": "habitat-occupancy-rollup/1",
    **D29_RERUN_ENTRY_POINTS,
}
_EXIT_CODE_FAILURE_CATEGORIES = {
    2: "input_or_staging_error",
    3: "tracked_repo_input_missing",
    4: "benchmark_verification_gate_failed",
    5: "os_error",
}
_D29_ENTRY_POINT_VALUES = frozenset(D29_RERUN_ENTRY_POINTS.values())
_D29_TRACKED_INPUT_PATHS: dict[str, frozenset[str]] = {
    kind: frozenset(spec.tracked_inputs) for kind, spec in D29_BENCHMARK_SPECS.items()
}
_D29_ZERO_TRACKED_INPUT_ENTRY_POINTS = frozenset(
    spec.entry_point for spec in D29_BENCHMARK_SPECS.values() if not spec.tracked_inputs
)
_STATE_EST_TRACKED_TOP_KEYS = frozenset({
    "t38_ovine_observability_fixture",
    "eliesen_2024_table_s3",
    "mandelbrot_2019_s1",
    "cross_sectional_eligibility_cards",
})
REPRODUCTION_BUNDLE_KIND = "synthetic_bundle_reproduction_check"  # SECRETS-GUARD-IGNORE: public schema identifier, not a credential
RERUN_TIMEOUT_SECONDS = 120
MAX_CAPTURED_STREAM_BYTES = 65_536
MAX_MISMATCH_DETAILS = 32
MAX_IMPLEMENTATION_MISMATCHES = 64

_DECLARED_INPUTS = {
    "synthetic_exchange_software_fixture": ["input_config.json"],
    "synthetic_exchange_observability_diagnostic": [
        "source_manifest.json",
        "source_config.json",
        "source_trajectory.csv",
        "source_receipt.json",
    ],
    "dimensionless_transport_theory": ["input_config.json"],
    "dimensionless_mechanics_theory": ["input_config.json"],
    "dimensionless_transport_numerical_verification": ["input_config.json"],
    "dimensionless_mechanics_numerical_verification": ["input_config.json"],
    "dimensionless_transport_parameter_matrix_numerical_verification": ["input_config.json"],
    "dimensionless_transport_identifiability": ["input_config.json"],
    "dimensionless_collection_accounting": ["input_config.json"],
    "dimensionless_growth_scaling_theory": ["input_config.json"],
    "dimensionless_spatial_delivery_theory": ["input_config.json"],
    "dimensionless_growth_mechanics_theory": ["input_config.json"],
    "dimensionless_whole_path_twin": ["input_config.json"],
    "dimensionless_mechanical_twin": ["input_config.json"],
    "dimensionless_acquisition_spec": ["input_config.json"],
    "dimensionless_reciprocal_twin": ["input_config.json"],
    "dimensionless_sensor_failover": ["input_config.json"],
    "dimensionless_common_cause_fault": ["source_config.json"],
    "dimensionless_fault_detector_benchmark": ["source_config.json", "benchmark_plan.json"],
    "dimensionless_alarm_persistence_benchmark": ["source_config.json", "persistence_plan.json"],
    "dimensionless_multi_unit_contention": ["source_config.json"],
    "dimensionless_transition_demand": ["source_config.json"],
    "dimensionless_station_observability": ["source_config.json"],
    "dimensionless_cue_divergence": ["source_config.json"],
    "dimensionless_mechanical_cue": ["source_config.json"],
    "dimensionless_shunt_redistribution": ["source_config.json"],
    "dimensional_ovine_partial_fetal_support": ["input_config.json"],
    "dimensional_ovine_support_extensions": ["input_config.json"],
    "dimensional_ovine_observability": ["input_config.json"],
    "dimensional_ovine_handoff_compatibility": ["input_config.json"],
    "dimensionless_platform_requirements": ["input_config.json", "consumed_spec_report.json"],
    "synthetic_exchange_design_sweep": ["input_config.json", "sweep_plan.json"],
    "reviewed_evidence_map": ["input_ledger.json"],
    "developmental_observation_intake": ["input_dataset.json"],
    "mouse_embryo_length_split_audit": ["input_dataset.json"],
    "specimen_phenotype_intake": ["input_phenotypes.json"],
    "machine_schematic": ["layout_snapshot.json"],
    "dimensionless_settlement_perfusion_bridge": [
        "input_scenario.json",
        "input_occupancy_fixture.json",
        "input_farm_water_fixture.json",
    ],
    "dimensionless_habitat_occupancy_rollup": ["input_interface.json"],
    **{kind: ["input_manifest.json"] for kind in D29_BENCHMARK_SPECS},
}
_INPUT_MAPPINGS = {
    "synthetic_exchange_software_fixture": {"input_config.json": "config.json"},
    "synthetic_exchange_observability_diagnostic": {
        "source_config.json": "config.json",
        "source_trajectory.csv": "simulation/trajectory.csv",
        "source_receipt.json": "simulation/receipt.json",
    },
    "dimensionless_transport_theory": {"input_config.json": "config.json"},
    "dimensionless_mechanics_theory": {"input_config.json": "config.json"},
    "dimensionless_transport_numerical_verification": {"input_config.json": "config.json"},
    "dimensionless_mechanics_numerical_verification": {"input_config.json": "config.json"},
    "dimensionless_transport_parameter_matrix_numerical_verification": {"input_config.json": "config.json"},
    "dimensionless_transport_identifiability": {"input_config.json": "config.json"},
    "dimensionless_collection_accounting": {"input_config.json": "config.json"},
    "dimensionless_growth_scaling_theory": {"input_config.json": "config.json"},
    "dimensionless_spatial_delivery_theory": {"input_config.json": "config.json"},
    "dimensionless_growth_mechanics_theory": {"input_config.json": "config.json"},
    "dimensionless_whole_path_twin": {"input_config.json": "config.json"},
    "dimensionless_mechanical_twin": {"input_config.json": "config.json"},
    "dimensionless_acquisition_spec": {"input_config.json": "config.json"},
    "dimensionless_reciprocal_twin": {"input_config.json": "config.json"},
    "dimensionless_sensor_failover": {"input_config.json": "config.json"},
    "dimensionless_common_cause_fault": {"source_config.json": "config.json"},
    "dimensionless_fault_detector_benchmark": {
        "source_config.json": "config.json",
        "benchmark_plan.json": "benchmark_plan.json",
    },
    "dimensionless_alarm_persistence_benchmark": {
        "source_config.json": "config.json",
        "persistence_plan.json": "persistence_plan.json",
    },
    "dimensionless_multi_unit_contention": {"source_config.json": "config.json"},
    "dimensionless_transition_demand": {"source_config.json": "config.json"},
    "dimensionless_station_observability": {"source_config.json": "config.json"},
    "dimensionless_cue_divergence": {"source_config.json": "config.json"},
    "dimensionless_mechanical_cue": {"source_config.json": "config.json"},
    "dimensionless_shunt_redistribution": {"source_config.json": "config.json"},
    "dimensional_ovine_partial_fetal_support": {"input_config.json": "config.json"},
    "dimensional_ovine_support_extensions": {"input_config.json": "config.json"},
    "dimensional_ovine_observability": {"input_config.json": "config.json"},
    "dimensional_ovine_handoff_compatibility": {"input_config.json": "config.json"},
    "dimensionless_platform_requirements": {
        "input_config.json": "config.json",
        "consumed_spec_report.json": "spec/acquisition_spec_report.json",
    },
    "synthetic_exchange_design_sweep": {
        "input_config.json": "config.json",
        "sweep_plan.json": "sweep_plan.json",
    },
    "reviewed_evidence_map": {"input_ledger.json": "ledger.json"},
    "developmental_observation_intake": {"input_dataset.json": "dataset.json"},
    "mouse_embryo_length_split_audit": {"input_dataset.json": "dataset.json"},
    "specimen_phenotype_intake": {"input_phenotypes.json": "dataset.json"},
    "machine_schematic": {"layout_snapshot.json": "layout.json"},
    "dimensionless_settlement_perfusion_bridge": {
        "input_scenario.json": "scenario.json",
        "input_occupancy_fixture.json": "habitat_occupancy_fixture.json",
        "input_farm_water_fixture.json": "habitat_farm_water_fixture.json",
    },
    "dimensionless_habitat_occupancy_rollup": {"input_interface.json": "interface.json"},
    **{kind: {"input_manifest.json": "input_manifest.json"} for kind in D29_BENCHMARK_SPECS},
}
_EXPECTED_DECLARED_OUTPUTS = {
    "synthetic_exchange_software_fixture": {
        "input_config.json", "trajectory.csv", "simulation_summary.json", "REPORT.md",
        "reproduction_plan.json",
    },
    "synthetic_exchange_observability_diagnostic": {
        "source_manifest.json", "source_config.json", "source_trajectory.csv", "source_receipt.json",
        "observability_report.json", "interval_design.csv", "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_transport_theory": {
        "input_config.json", "transport_report.json", "transport_trajectory.csv",
        "well_mixed_reference.csv", "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_mechanics_theory": {
        "input_config.json", "mechanics_report.json", "mechanics_trajectory.csv",
        "elastic_reference.csv", "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_transport_numerical_verification": {
        "input_config.json", "finest_step_trajectory.csv", "numerical_verification_report.json",
        "transport_convergence.csv", "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_mechanics_numerical_verification": {
        "input_config.json", "mechanics_boundary_errors.csv", "mechanics_pointwise_errors.csv",
        "mechanics_verification_report.json", "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_transport_parameter_matrix_numerical_verification": {
        "input_config.json", "REPORT.md", "reproduction_plan.json",
        "transport_configured_baseline_finest_errors.csv",
        "transport_exchange_only_finest_errors.csv",
        "transport_high_mixing_finest_errors.csv",
        "transport_matrix_convergence.csv",
        "transport_matrix_report.json",
        "transport_matrix_scenario_configs.json",
        "transport_near_degenerate_finest_errors.csv",
        "transport_transfer_only_finest_errors.csv",
        "transport_unequal_coupled_finest_errors.csv",
        "transport_zero_dynamics_finest_errors.csv",
    },
    "dimensionless_transport_identifiability": {
        "input_config.json", "doubled_stationary_config.json", "equilibrium_contrasts.csv",
        "observation_contrasts.csv", "stationary_config.json", "swapped_config.json",
        "transport_identifiability_report.json", "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_collection_accounting": {
        "input_config.json", "accounting_report.json", "allocation_witnesses.csv",
        "observations.csv", "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_growth_scaling_theory": {
        "input_config.json", "growth_scaling_report.json", "trajectory.csv",
        "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_spatial_delivery_theory": {
        "input_config.json", "configured_trajectory.csv", "receipt_summary.csv",
        "spatial_delivery_report.json", "witness_trajectory.csv",
        "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_growth_mechanics_theory": {
        "input_config.json", "growth_mechanics_report.json",
        "trajectory_damage_witness.csv", "trajectory_fixed_stiffness.csv",
        "trajectory_paced.csv", "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_acquisition_spec": {
        "input_config.json", "acquisition_spec_report.json", "channel_requirements.csv",
        "noise_floor_sweep.csv", "pairwise_first_separated.csv", "units_per_cohort.csv",
        "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_platform_requirements": {
        "input_config.json", "consumed_spec_report.json", "line_items.csv",
        "non_requirements.csv", "route_comparison.csv", "platform_requirements_report.json",
        "REPORT.md", "reproduction_plan.json",
    },
    "synthetic_exchange_design_sweep": {
        "input_config.json", "sweep_plan.json", "design_sweep_report.json",
        "design_sweep.csv", "design_summaries.csv", "REPORT.md", "reproduction_plan.json",
    },
    "reviewed_evidence_map": {
        "input_ledger.json", "evidence_report.json", "sources.csv", "claims.csv", "stage_map.csv",
        "requirements.csv", "transitions.csv", "gestation_atlas.svg", "gestation_atlas.html",
        "REPORT.md", "reproduction_plan.json",
    },
    "developmental_observation_intake": {
        "input_dataset.json", "observation_intake_report.json", "observation_records.csv",
        "functional_contexts.csv", "interval_groups.csv", "transitions.csv",
        "measurement_pairs.csv", "source_files.csv", "unit_members.csv",
        "shared_unit_membership.csv", "source_interval_checks.csv", "cohort_coverage.csv",
        "cohort_dispositions.csv", "cohort_coverage_checks.csv", "source_scopes.csv",
        "REPORT.md", "reproduction_plan.json",
    },
    "mouse_embryo_length_split_audit": {
        "input_dataset.json", "splits.json", "REPORT.md", "reproduction_plan.json",
    },
    "specimen_phenotype_intake": {
        "input_phenotypes.json", "phenotype_report.json", "phenotype_outcomes.csv",
        "endpoint_groups.csv", "hierarchy.csv", "REPORT.md", "reproduction_plan.json",
    },
    "machine_schematic": {
        "layout_snapshot.json", "schematic.svg", "index.html", "reproduction_plan.json",
    },
    "dimensionless_settlement_perfusion_bridge": {
        "input_scenario.json", "input_occupancy_fixture.json", "input_farm_water_fixture.json",
        "contribution.json", "settlement_bridge_summary.json", "settlement_bridge_fixtures.csv",
        "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_habitat_occupancy_rollup": {
        "input_interface.json", "habitat_occupancy_summary.json", "habitat_occupancy_sites.csv",
        "habitat_occupancy_cases.csv", "REPORT.md", "reproduction_plan.json",
    },
    "dimensional_ovine_partial_fetal_support": {
        "input_config.json", "trajectory.csv", "cumulative_ledgers.csv",
        "ovine_partial_support_report.json", "REPORT.md", "reproduction_plan.json",
    },
    "dimensional_ovine_support_extensions": {
        "input_config.json", "trajectory.csv", "cumulative_ledgers.csv",
        "ovine_support_extensions_report.json", "REPORT.md", "reproduction_plan.json",
    },
    "dimensional_ovine_observability": {
        "input_config.json",
        "trajectory_nominal_support.csv",
        "trajectory_isoresistance_redistribution.csv",
        "trajectory_umbilical_bypass_shunt.csv",
        "trajectory_oxygenator_membrane_fouling.csv",
        "pairwise_observability.csv",
        "unpriced_dimensional_channels.csv",
        "ovine_observability_report.json",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "dimensional_ovine_handoff_compatibility": {
        "input_config.json",
        "trajectory_staged_change.csv",
        "trajectory_abrupt_change.csv",
        "trajectory_late_change.csv",
        "trajectory_overshoot_settle.csv",
        "handoff_metrics.csv",
        "pairwise_handoff_separation.csv",
        "unpriced_handoff_channels.csv",
        "ovine_handoff_compatibility_report.json",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "dimensional_placental_transport_benchmark": {
        "input_manifest.json",
        "placental_transport_report.json",
        "open_circuit_fits.csv",
        "closed_circuit_fits.csv",
        "profile_likelihood_ridges.csv",
        "ashley_mass_balance.csv",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "dimensional_niche_relaxation_benchmark": {
        "input_manifest.json",
        "niche_relaxation_report.json",
        "hold_window_comparison.csv",
        "ramp_convolution_convergence.csv",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "dimensional_avascular_diffusion_benchmark": {
        "input_manifest.json",
        "avascular_diffusion_report.json",
        "analytic_verification.csv",
        "critical_radii_envelope.csv",
        "morphometry_comparison.csv",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "dimensional_carbon_partitioning_benchmark": {
        "input_manifest.json",
        "carbon_partitioning_report.json",
        "identifiability_theorems.csv",
        "tca_fits_and_bounds.csv",
        "kinetic_and_g6p_summary.csv",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "dimensional_ap_oxygenator_benchmark": {
        "input_manifest.json",
        "ap_oxygenator_report.json",
        "pareto_design_space.csv",
        "species_sensitivity.csv",
        "verification_suite.csv",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "dimensional_causal_state_estimation_benchmark": {
        "input_manifest.json",
        "state_estimation_report.json",
        "fim_crlb_summary.csv",
        "filter_benchmark_summary.csv",
        "verification_suite.csv",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "dimensional_closed_loop_ap_control_benchmark": {
        "input_manifest.json",
        "closed_loop_ap_control_report.json",
        "policy_comparison_summary.csv",
        "handoff_closed_loop_summary.csv",
        "failover_ar1_summary.csv",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "dimensional_benchtop_mcl_audit": {
        "input_manifest.json",
        "benchtop_mcl_report.json",
        "mcl_discrepancy_summary.csv",
        "mcl_fault_injection_matrix.csv",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "dimensional_vascular_onset_benchmark": {
        "input_manifest.json",
        "vascular_onset_report.json",
        "vascular_onset_regimes.csv",
        "murray_shear_starling_sweep.csv",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "dimensional_oed_test_matrix_benchmark": {
        "input_manifest.json",
        "oed_matrix_report.json",
        "oed_test_matrix.csv",
        "sensor_addition_curve.csv",
        "REPORT.md",
        "reproduction_plan.json",
    },
    "engineering_requirements_traceability_audit": {
        "input_manifest.json",
        "rtm_report.json",
        "rtm_matrix.csv",
        "channel_observability_contract.csv",
        "open_benchtop_test_queue.csv",
        "REPORT.md",
        "reproduction_plan.json",
    },
}
_LEGACY_PRE_ATLAS_EVIDENCE_OUTPUTS = {
    "input_ledger.json", "evidence_report.json", "claims.csv", "stage_map.csv",
    "requirements.csv", "transitions.csv", "REPORT.md", "reproduction_plan.json",
}
_VARIANT_ONLY_OUTPUT_SPECS = {
    "dimensionless_whole_path_twin": {
        "input_config.json", "boundary_events.csv", "monitor_readings.csv",
        "whole_path_twin_report.json", "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_mechanical_twin": {
        "input_config.json", "boundary_events.csv", "mechanical_twin_report.json",
        "REPORT.md", "reproduction_plan.json",
    },
    "dimensionless_reciprocal_twin": {
        "input_config.json", "boundary_events.csv", "reciprocal_twin_report.json",
        "REPORT.md", "reproduction_plan.json",
    },
}
_VARIANT_WORLD_OUTPUT_SPECS = {
    "dimensionless_sensor_failover": (
        {
            "input_config.json", "sensor_failover_report.json",
            "sensor_observations.csv", "variant_comparisons.csv",
            "REPORT.md", "reproduction_plan.json",
        },
        "trajectory_",
        ("single_sensor", "independent_sensor_freeze"),
    ),
    "dimensionless_common_cause_fault": (
        {
            "source_config.json", "common_cause_fault_report.json",
            "fault_observations.csv", "REPORT.md", "reproduction_plan.json",
        },
        "trajectory_",
        ("single_sensor", "disagreement_freeze", "balance_augmented_freeze"),
    ),
    "dimensionless_station_observability": (
        {
            "source_config.json", "station_observability_events.csv",
            "station_observations.csv", "station_observability_report.json",
            "REPORT.md", "reproduction_plan.json",
        },
        "unit_b_local_",
        ("queue_only", "outage_only"),
    ),
    "dimensionless_cue_divergence": (
        {
            "source_config.json", "cue_divergence_summary.csv",
            "cue_divergence_report.json", "REPORT.md", "reproduction_plan.json",
        },
        "trajectory_",
        ("matched_baseline", "cue_mistimed", "tissue_use_impaired"),
    ),
    "dimensionless_mechanical_cue": (
        {
            "source_config.json", "mechanical_cue_summary.csv",
            "mechanical_cue_report.json", "REPORT.md", "reproduction_plan.json",
        },
        "trajectory_",
        (
            "anisotropic_aligned", "isotropic_matched_mean",
            "anisotropic_orthogonal", "mechanotransduction_impaired",
        ),
    ),
    "dimensionless_shunt_redistribution": (
        {
            "source_config.json", "shunt_redistribution_summary.csv",
            "shunt_redistribution_report.json", "REPORT.md", "reproduction_plan.json",
        },
        "trajectory_",
        ("balanced_perfusion", "shunt_redistribution", "edema_masked_hypoperfusion"),
    ),
}
_D29_COMMON_METADATA_FIELDS = frozenset({
    "decision_authorization",
    "species_and_material_scope",
    "developmental_stage",
    "execution_mode",
    "biological_gates_advanced",
    "biological_validation_claim",
    "clinical_setpoints",
    "procurement_authorized",
    "protocol_instruction",
    "cross_species_pooling",
    "author_contacted",
    "artifacts_directory_consulted",
    "scientific_review",
})
_D29_COMMON_LIMITATION_FIELDS = (
    "biological_validation_claim",
    "clinical_setpoints",
    "procurement_authorized",
    "protocol_instruction",
    "cross_species_pooling",
    "author_contacted",
    "artifacts_directory_consulted",
)
_RECEIPT_FIELDS = {
    "schema_version", "bundle_kind", "package_version", "python_version", "input_sha256",
    "implementation_sha256", "outputs", "metadata", "publication_contract",
}
_METADATA_FIELDS = {
    "synthetic_exchange_software_fixture": {
        "physiologically_calibrated", "biological_assay_performed", "human_gestation_prediction",
    },
    "synthetic_exchange_observability_diagnostic": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "config_sha256", "trajectory_sha256", "parent_receipt_sha256", "parent_receipt_file",
    },
    "dimensionless_transport_theory": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "input_sha256",
    },
    "dimensionless_mechanics_theory": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "input_sha256",
    },
    "dimensionless_transport_numerical_verification": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_refinement_levels", "n_total_timepoints",
    },
    "dimensionless_mechanics_numerical_verification": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_timepoints", "n_load_boundaries", "verification_passed",
    },
    "dimensionless_transport_parameter_matrix_numerical_verification": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_scenarios", "n_refinement_levels", "n_total_timepoints",
    },
    "dimensionless_transport_identifiability": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "structural_counterexample",
    },
    "dimensionless_collection_accounting": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "parameter_fitting_performed",
    },
    "dimensionless_growth_scaling_theory": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "structural_counterexample",
    },
    "dimensionless_spatial_delivery_theory": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "structural_counterexample",
    },
    "dimensionless_growth_mechanics_theory": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "structural_counterexample",
    },
    "dimensionless_whole_path_twin": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_variants", "n_intervals",
    },
    "dimensionless_mechanical_twin": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_variants", "n_intervals",
    },
    "dimensionless_acquisition_spec": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_required_channels", "n_variants",
    },
    "dimensionless_reciprocal_twin": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_variants",
    },
    "dimensionless_sensor_failover": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_variants", "n_modes",
    },
    "dimensionless_common_cause_fault": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_variants", "n_modes", "qualification_status",
    },
    "dimensionless_fault_detector_benchmark": {
        "replicates", "variant", "biological_measurements",
        "physiologically_calibrated", "human_gestation_prediction",
    },
    "dimensionless_alarm_persistence_benchmark": {
        "replicates", "variant", "biological_measurements",
        "physiologically_calibrated", "human_gestation_prediction",
    },
    "dimensionless_multi_unit_contention": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_variants", "n_modes", "qualification_status",
    },
    "dimensionless_transition_demand": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_variants", "n_modes", "qualification_status",
    },
    "dimensionless_station_observability": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_variants", "qualification_status", "procurement_authorized",
    },
    "dimensionless_cue_divergence": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_variants", "n_worlds", "qualification_status", "procurement_authorized",
    },
    "dimensionless_mechanical_cue": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_variants", "n_worlds", "qualification_status", "procurement_authorized",
    },
    "dimensionless_shunt_redistribution": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_variants", "n_worlds", "qualification_status", "procurement_authorized",
    },
    "dimensional_ovine_partial_fetal_support": {
        "species", "scope", "dimensional_fixture", "biological_measurements",
        "physiologically_calibrated", "human_gestation_prediction", "clinical_setpoints",
        "qualification_status", "fixed_umbilical_circuit_volume_mL",
    },
    "dimensional_ovine_support_extensions": {
        "species", "scope", "dimensional_fixture", "biological_measurements",
        "physiologically_calibrated", "human_gestation_prediction", "clinical_setpoints",
        "qualification_status", "fixed_umbilical_circuit_volume_mL",
    },
    "dimensional_ovine_observability": {
        "species", "scope", "dimensional_fixture", "n_variants", "biological_measurements",
        "physiologically_calibrated", "human_gestation_prediction", "clinical_setpoints",
        "procurement_authorized", "qualification_status", "fixed_umbilical_circuit_volume_mL",
    },
    "dimensional_ovine_handoff_compatibility": {
        "species", "scope", "dimensional_fixture", "n_variants", "biological_measurements",
        "physiologically_calibrated", "human_gestation_prediction", "clinical_setpoints",
        "procurement_authorized", "qualification_status", "fixed_umbilical_circuit_volume_mL",
    },
    "dimensionless_platform_requirements": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "n_line_items", "n_non_requirements", "n_routes",
    },
    "synthetic_exchange_design_sweep": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "source_config_sha256", "replicates_per_design", "n_synthetic_runs",
    },
    "reviewed_evidence_map": {
        "reviewed_on", "biological_assay_performed", "complete_human_gestation_demonstrated",
    },
    "developmental_observation_intake": {
        "dataset_id", "source_revision_id", "source_review_status",
        "n_cohort_coverage_records", "source_file_verification_status",
        "biological_assay_performed",
    },
    "mouse_embryo_length_split_audit": {
        "source_measurement_count", "records_with_reported_embryo_id",
        "source_revision_id", "source_review_status",
        "split_specimen_independence", "workbook_verification",
    },
    "specimen_phenotype_intake": {
        "source_review_status", "contains_synthetic_fixture",
        "biological_assay_performed", "effect_estimation",
    },
    "machine_schematic": {
        "title", "components", "connections", "asserts_biological_capability",
    },
    "dimensionless_settlement_perfusion_bridge": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "life_support_validation", "culture_chamber_specification", "real_habitat_coupling",
        "readiness_or_safety_score_emitted", "sustainability", "scenario_id", "scenario_sha256",
        "contribution_sha256", "contribution_bytes", "repo", "zone_id", "site",
        "occupancy_fixture_sha256", "farm_water_fixture_sha256",
        "per_fixture_missing_channels", "per_fixture_undeclared_field_cases",
        "per_fixture_channel_uncertainty",
    },
    "dimensionless_habitat_occupancy_rollup": {
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "life_support_validation", "culture_chamber_specification", "real_habitat_coupling",
        "readiness_or_safety_score_emitted", "undeclared_marker_policy",
        "n_sites", "n_autonomy_cases", "n_occupancy_cases", "source_schema",
    },
    "dimensional_placental_transport_benchmark": frozenset(
        _D29_COMMON_METADATA_FIELDS
        | {
            "species",
            "cross_lab_parameter_borrowing",
            "opt_in_mathiesen_supplied",
            "all_verification_gates_passed",
        }
    ),
    "dimensional_niche_relaxation_benchmark": frozenset(
        _D29_COMMON_METADATA_FIELDS
        | {
            "opt_in_guo_profile_supplied",
            "all_verification_gates_passed",
        }
    ),
    "dimensional_avascular_diffusion_benchmark": frozenset(
        _D29_COMMON_METADATA_FIELDS
        | {
            "opt_in_bondarenko_dims_supplied",
            "all_analytic_verifications_passed",
        }
    ),
    "dimensional_carbon_partitioning_benchmark": frozenset(
        _D29_COMMON_METADATA_FIELDS
        | {
            "opt_in_solmonson_fig2_supplied",
            "opt_in_solmonson_edfig5_supplied",
            "all_identifiability_theorems_passed",
        }
    ),
    "dimensional_ap_oxygenator_benchmark": frozenset(
        _D29_COMMON_METADATA_FIELDS
        | set(D29_OPT_IN_METADATA_FLAGS["dimensional_ap_oxygenator_benchmark"])
        | {
            "all_verification_gates_passed",
            "n_pareto_candidates_24wk",
            "n_pareto_frontier_24wk",
            "n_pareto_candidates_28wk",
            "n_pareto_frontier_28wk",
        }
    ),
    "dimensional_causal_state_estimation_benchmark": frozenset(
        _D29_COMMON_METADATA_FIELDS
        | set(D29_OPT_IN_METADATA_FLAGS["dimensional_causal_state_estimation_benchmark"])
        | {
            "oracle_ground_truth_available_in_deployment",
            "all_verification_gates_passed",
            "fim_rank_bulk_only",
            "fim_rank_full_combined",
            "n_tracked_perfusion_series",
            "n_cross_sectional_cards_rejected",
        }
    ),
    "dimensional_closed_loop_ap_control_benchmark": frozenset(
        _D29_COMMON_METADATA_FIELDS
        | set(D29_OPT_IN_METADATA_FLAGS["dimensional_closed_loop_ap_control_benchmark"])
        | {
            "oracle_ground_truth_available_in_deployment",
            "all_verification_gates_passed",
            "n_verification_gates",
            "n_handoff_worlds",
            "n_pump_pareto_points",
            "n_ar1_failover_cells",
        }
    ),
    "dimensional_benchtop_mcl_audit": frozenset(
        _D29_COMMON_METADATA_FIELDS
        | set(D29_OPT_IN_METADATA_FLAGS["dimensional_benchtop_mcl_audit"])
        | {
            "scope",
            "biological_measurements",
            "all_prices_null",
            "price_totals_computed",
            "oracle_ground_truth_available_in_deployment",
            "all_verification_gates_passed",
            "n_verification_gates",
            "n_working_fluids",
            "n_discrepancy_runs",
            "n_fault_matrix_rows",
        }
    ),
    "dimensional_vascular_onset_benchmark": frozenset(
        _D29_COMMON_METADATA_FIELDS
        | {
            "all_prices_null",
            "simulation_only",
            "all_verification_gates_passed",
            "n_regimes_evaluated",
            "n_murray_starling_rows",
        }
    ),
    "dimensional_oed_test_matrix_benchmark": frozenset(
        _D29_COMMON_METADATA_FIELDS
        | {
            "simulation_only",
            "all_prices_null",
            "all_verification_gates_passed",
            "n_verification_gates",
            "n_domains",
            "n_test_matrix_rows",
            "n_sensor_addition_steps",
        }
    ),
    "engineering_requirements_traceability_audit": frozenset(
        _D29_COMMON_METADATA_FIELDS
        | set(D29_OPT_IN_METADATA_FLAGS["engineering_requirements_traceability_audit"])
        | {
            "all_prices_null",
            "simulation_only",
            "all_verification_gates_passed",
            "n_verification_gates",
            "n_requirements_audited",
            "n_milestones_audited",
            "n_channels_contracted",
            "n_critical_observability_drifts",
            "n_open_benchtop_tests",
        }
    ),
}
_LEGACY_WAVE_BC_METADATA_FIELDS: dict[str, tuple[frozenset[str], ...]] = {
    "dimensional_placental_transport_benchmark": (
        frozenset({
            "decision_authorization",
            "species",
            "developmental_stage",
            "biological_validation_claim",
            "clinical_setpoints",
            "procurement_authorized",
            "protocol_instruction",
            "cross_lab_parameter_borrowing",
            "author_contacted",
            "artifacts_directory_consulted",
            "opt_in_mathiesen_supplied",
            "scientific_review",
        }),
    ),
    "dimensional_niche_relaxation_benchmark": (
        frozenset({
            "decision_authorization",
            "species_and_material_scope",
            "developmental_stage",
            "biological_validation_claim",
            "clinical_setpoints",
            "procurement_authorized",
            "protocol_instruction",
            "author_contacted",
            "artifacts_directory_consulted",
            "opt_in_guo_profile_supplied",
            "scientific_review",
        }),
        frozenset({
            "decision_authorization",
            "species_and_material_scope",
            "biological_validation_claim",
            "clinical_setpoints",
            "procurement_authorized",
            "protocol_instruction",
            "author_contacted",
            "artifacts_directory_consulted",
            "opt_in_guo_profile_supplied",
            "scientific_review",
        }),
    ),
    "dimensional_avascular_diffusion_benchmark": (
        frozenset({
            "decision_authorization",
            "species_and_material_scope",
            "developmental_stage",
            "biological_validation_claim",
            "clinical_setpoints",
            "procurement_authorized",
            "protocol_instruction",
            "cross_species_pooling",
            "author_contacted",
            "artifacts_directory_consulted",
            "opt_in_bondarenko_dims_supplied",
            "scientific_review",
            "all_analytic_verifications_passed",
        }),
    ),
    "dimensional_carbon_partitioning_benchmark": (
        frozenset(
            _D29_COMMON_METADATA_FIELDS
            | {
                "opt_in_solmonson_fig2_supplied",
                "opt_in_solmonson_edfig5_supplied",
                "all_identifiability_theorems_passed",
            }
        ),
    ),
}
_OPTIONAL_METADATA_FIELDS = {
    "dimensionless_fault_detector_benchmark": {
        "calibrate_thresholds",
        "compare_actuator_thresholds",
    },
    "dimensionless_habitat_occupancy_rollup": {
        "per_site_missing_channels",
        "per_site_undeclared_field_cases",
    },
}
_LIMITATION_FIELDS = {
    "synthetic_exchange_software_fixture": (
        "physiologically_calibrated", "biological_assay_performed", "human_gestation_prediction",
    ),
    "synthetic_exchange_observability_diagnostic": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_transport_theory": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_mechanics_theory": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_transport_numerical_verification": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_mechanics_numerical_verification": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_transport_parameter_matrix_numerical_verification": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_transport_identifiability": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_collection_accounting": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "parameter_fitting_performed",
    ),
    "dimensionless_growth_scaling_theory": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_spatial_delivery_theory": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_growth_mechanics_theory": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_whole_path_twin": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_mechanical_twin": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_acquisition_spec": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_reciprocal_twin": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_sensor_failover": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_common_cause_fault": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_fault_detector_benchmark": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_alarm_persistence_benchmark": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_multi_unit_contention": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_transition_demand": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "dimensionless_station_observability": (
        "biological_measurements", "physiologically_calibrated",
        "human_gestation_prediction", "procurement_authorized",
    ),
    "dimensionless_cue_divergence": (
        "biological_measurements", "physiologically_calibrated",
        "human_gestation_prediction", "procurement_authorized",
    ),
    "dimensionless_mechanical_cue": (
        "biological_measurements", "physiologically_calibrated",
        "human_gestation_prediction", "procurement_authorized",
    ),
    "dimensionless_shunt_redistribution": (
        "biological_measurements", "physiologically_calibrated",
        "human_gestation_prediction", "procurement_authorized",
    ),
    "dimensional_ovine_partial_fetal_support": (
        "biological_measurements", "physiologically_calibrated",
        "human_gestation_prediction", "clinical_setpoints",
    ),
    "dimensional_ovine_support_extensions": (
        "biological_measurements", "physiologically_calibrated",
        "human_gestation_prediction", "clinical_setpoints",
    ),
    "dimensional_ovine_observability": (
        "biological_measurements", "physiologically_calibrated",
        "human_gestation_prediction", "clinical_setpoints", "procurement_authorized",
    ),
    "dimensional_ovine_handoff_compatibility": (
        "biological_measurements", "physiologically_calibrated",
        "human_gestation_prediction", "clinical_setpoints", "procurement_authorized",
    ),
    "dimensionless_platform_requirements": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "synthetic_exchange_design_sweep": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
    ),
    "reviewed_evidence_map": (
        "biological_assay_performed", "complete_human_gestation_demonstrated",
    ),
    "developmental_observation_intake": (
        "biological_assay_performed",
    ),
    "mouse_embryo_length_split_audit": (),
    "specimen_phenotype_intake": (
        "biological_assay_performed",
    ),
    "machine_schematic": (
        "asserts_biological_capability",
    ),
    "dimensionless_settlement_perfusion_bridge": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "life_support_validation", "culture_chamber_specification", "real_habitat_coupling",
        "readiness_or_safety_score_emitted",
    ),
    "dimensionless_habitat_occupancy_rollup": (
        "biological_measurements", "physiologically_calibrated", "human_gestation_prediction",
        "life_support_validation", "culture_chamber_specification", "real_habitat_coupling",
        "readiness_or_safety_score_emitted",
    ),
    "dimensional_placental_transport_benchmark": (
        *_D29_COMMON_LIMITATION_FIELDS,
        "cross_lab_parameter_borrowing",
    ),
    "dimensional_niche_relaxation_benchmark": _D29_COMMON_LIMITATION_FIELDS,
    "dimensional_avascular_diffusion_benchmark": _D29_COMMON_LIMITATION_FIELDS,
    "dimensional_carbon_partitioning_benchmark": _D29_COMMON_LIMITATION_FIELDS,
    "dimensional_ap_oxygenator_benchmark": _D29_COMMON_LIMITATION_FIELDS,
    "dimensional_causal_state_estimation_benchmark": (
        *_D29_COMMON_LIMITATION_FIELDS,
        "oracle_ground_truth_available_in_deployment",
    ),
    "dimensional_closed_loop_ap_control_benchmark": (
        *_D29_COMMON_LIMITATION_FIELDS,
        "oracle_ground_truth_available_in_deployment",
    ),
    "dimensional_benchtop_mcl_audit": (
        *_D29_COMMON_LIMITATION_FIELDS,
        "biological_measurements",
        "price_totals_computed",
        "oracle_ground_truth_available_in_deployment",
    ),
    "dimensional_vascular_onset_benchmark": _D29_COMMON_LIMITATION_FIELDS,
    "dimensional_oed_test_matrix_benchmark": _D29_COMMON_LIMITATION_FIELDS,
    "engineering_requirements_traceability_audit": _D29_COMMON_LIMITATION_FIELDS,
}
_PUBLICATION_CONTRACT = "Exclusive directory; atomic files; receipt published last."
_INTERPRETATION_LIMITS = [
    "Exact reproduction establishes deterministic software output for the recorded implementation and inputs only.",
    "The payload-only diagnostic cannot override a full-inventory byte mismatch; no numeric tolerance is applied.",
    "The fixed runner is not a general untrusted-code sandbox and does not execute bundle-selected code or commands.",
    "No source authenticity, scientific review, biological measurement, physiological calibration, or human gestation prediction is established.",
    "Dimensional values in the ovine partial-support fixture are invented numerical-conditioning inputs, not measured physiology, clinical relevance, human prediction, or setpoints.",
]


def _validate_destination(output: Path, source: Path) -> Path:
    destination = Path(output).absolute()
    if destination.exists() or destination.is_symlink():
        raise InputError("Rerun output must be a new, non-symlink directory")
    if destination.name in {"", ".", ".."} or destination.parent == destination:
        raise InputError("Rerun output destination is invalid")
    for ancestor in (destination.parent, *destination.parent.parents):
        if ancestor.is_symlink():
            raise InputError("Rerun output destination has a symlinked parent")
        if ancestor.exists() and not ancestor.is_dir():
            raise InputError("Rerun output parent is not a directory")
    try:
        destination.resolve(strict=False).relative_to(Path(source).resolve())
    except ValueError:
        pass
    else:
        raise InputError("Rerun output cannot be created inside the source bundle")
    return destination


def _require_exact_root_inventory(root: Path, receipt: dict):
    outputs = _validated_output_inventory(receipt, "Bundle receipt")
    remaining = set(outputs) | {"receipt.json"}
    with os.scandir(root) as entries:
        for entry in entries:
            if entry.name not in remaining:
                raise InputError("Bundle directory inventory contains unsafe or undeclared entries")
            remaining.remove(entry.name)
    if remaining:
        raise InputError("Bundle directory inventory contains unsafe or undeclared entries")


def _read_declared_input(root: Path, receipt: dict, name: str) -> bytes:
    outputs = _validated_output_inventory(receipt, "Source receipt")
    entry = outputs.get(name)
    if entry is None:
        raise InputError("A declared rerun input has no receipt entry")
    try:
        raw = read_bounded_regular_file(
            root / name, "declared rerun input", max_bytes=min(entry["size_bytes"], MAX_FILE_BYTES),
        )
    except (InputError, OSError):
        raise InputError("A declared rerun input could not be read as a bounded regular file") from None
    if entry["sha256"] != sha256(raw) or entry["size_bytes"] != len(raw):
        raise InputError("A declared rerun input changed during preflight")
    return raw


def _is_digest(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(
        character in "0123456789abcdef" for character in value)


def _validated_output_inventory(receipt: dict, description: str) -> dict:
    """Validate every output container and value before any nested access."""
    outputs = receipt.get("outputs")
    if not isinstance(outputs, dict):
        raise InputError(f"{description} outputs must be an object")
    for name, entry in outputs.items():
        if not isinstance(entry, dict):
            raise InputError(f"{description} output {name!r} must be an object")
        if set(entry) != {"sha256", "size_bytes"}:
            raise InputError(f"{description} output {name!r} has invalid fields")
        if not _is_digest(entry.get("sha256")):
            raise InputError(f"{description} output {name!r} has an invalid SHA-256")
        size = entry.get("size_bytes")
        if type(size) is not int or size < 0:
            raise InputError(f"{description} output {name!r} has an invalid byte count")
    return outputs


def _implementation_comparison(receipt: dict) -> tuple[dict, bool]:
    stored = receipt.get("implementation_sha256")
    if not isinstance(stored, dict):
        stored = {}
    current = implementation_hashes()
    mismatches = []
    for name, current_hash in sorted(current.items()):
        stored_hash = stored.get(name)
        if stored_hash != current_hash:
            mismatches.append({
                "implementation": name,
                "stored_sha256": stored_hash if _is_digest(stored_hash) else None,
                "current_sha256": current_hash,
            })
    unexpected_count = len(set(stored) - set(current))
    match = not mismatches and unexpected_count == 0 and receipt.get("package_version") == __version__
    details = {
        "stored_implementation_count": len(stored),
        "current_implementation_count": len(current),
        "unexpected_stored_implementation_count": unexpected_count,
        "mismatch_count": len(mismatches) + unexpected_count,
        "mismatches": mismatches[:MAX_IMPLEMENTATION_MISMATCHES],
        "mismatch_details_omitted": max(0, len(mismatches) - MAX_IMPLEMENTATION_MISMATCHES),
    }
    return details, match


def _validate_version_metadata(container: dict, description: str):
    for field in ("package_version", "python_version"):
        value = container.get(field)
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,127}", value):
            raise InputError(f"{description} {field} is not safe deterministic version metadata")


def _validate_limitations(metadata: dict, kind: str, description: str):
    for field in _LIMITATION_FIELDS[kind]:
        if metadata.get(field) is not False:
            raise InputError(f"{description} {field} must be the literal boolean false")


def _is_safe_implementation_key(key: object) -> bool:
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_./-]{1,256}", key):
        return False
    if key.startswith("/") or "//" in key:
        return False
    return all(part not in {"", ".", ".."} for part in key.split("/"))


def _validate_archived_implementation(receipt: dict, source_receipt: dict | None = None):
    stored = receipt.get("implementation_sha256")
    if not isinstance(stored, dict) or not stored:
        raise InputError("Parent receipt implementation inventory is invalid")
    if source_receipt is not None and isinstance(source_receipt.get("implementation_sha256"), dict):
        expected_keys = set(source_receipt["implementation_sha256"])
    else:
        expected_keys = set(implementation_hashes())
    if set(stored) != expected_keys or any(not _is_safe_implementation_key(key) for key in stored):
        raise InputError("Parent receipt implementation inventory is invalid")
    if any(not _is_digest(value) for value in stored.values()):
        raise InputError("Parent receipt implementation hashes must be lowercase SHA-256 values")


def _validate_identifiability_bindings(receipt: dict, inputs: dict[str, bytes]):
    try:
        manifest, _ = read_json_from_bytes(inputs["source_manifest.json"])
        parent, _ = read_json_from_bytes(inputs["source_receipt.json"])
    except InputError:
        raise InputError("Identifiability ancestry inputs are malformed") from None
    config_hash = sha256(inputs["source_config.json"])
    trajectory_hash = sha256(inputs["source_trajectory.csv"])
    parent_hash = sha256(inputs["source_receipt.json"])
    if (receipt.get("input_sha256") != sha256(inputs["source_manifest.json"])
            or manifest.get("analysis") != "dimensionless_exchange_observability_v2"
            or manifest.get("config_sha256") != config_hash
            or manifest.get("trajectory_sha256") != trajectory_hash
            or manifest.get("simulation_receipt_sha256") != parent_hash):
        raise InputError("Identifiability source manifest does not bind the staged inputs")
    parent_outputs = _validated_output_inventory(parent, "Parent receipt")
    parent_metadata = parent.get("metadata")
    if not isinstance(parent_metadata, dict):
        raise InputError("Parent receipt metadata must be an object")
    if (set(parent) != _RECEIPT_FIELDS
            or set(parent_metadata) != _METADATA_FIELDS["synthetic_exchange_software_fixture"]
            or parent.get("schema_version") != 1
            or parent.get("bundle_kind") != "synthetic_exchange_software_fixture"):
        raise InputError("Identifiability parent receipt has an invalid structure")
    _validate_version_metadata(parent, "Parent receipt")
    if any(parent.get(field) != receipt.get(field)
           for field in ("package_version", "python_version")):
        raise InputError("Parent receipt version metadata does not match the source receipt")
    _validate_archived_implementation(parent, receipt)
    if (parent.get("publication_contract") != _PUBLICATION_CONTRACT
            or set(parent_outputs) != _EXPECTED_DECLARED_OUTPUTS["synthetic_exchange_software_fixture"]):
        raise InputError("Parent receipt does not match the simulation publication contract")
    _validate_limitations(parent_metadata, "synthetic_exchange_software_fixture",
                          "Parent receipt metadata")
    configuration = parent_outputs["input_config.json"]
    trajectory = parent_outputs["trajectory.csv"]
    if (parent.get("input_sha256") != config_hash
            or configuration["sha256"] != config_hash
            or configuration["size_bytes"] != len(inputs["source_config.json"])
            or trajectory["sha256"] != trajectory_hash
            or trajectory["size_bytes"] != len(inputs["source_trajectory.csv"])):
        raise InputError("Identifiability parent receipt does not bind the staged inputs")
    metadata = receipt.get("metadata")
    if not isinstance(metadata, dict):
        raise InputError("Source receipt metadata must be an object")
    if (metadata.get("config_sha256") != config_hash
            or metadata.get("trajectory_sha256") != trajectory_hash
            or metadata.get("parent_receipt_sha256") != parent_hash
            or metadata.get("parent_receipt_file") != "source_receipt.json"):
        raise InputError("Identifiability receipt ancestry metadata is inconsistent")


def read_json_from_bytes(raw: bytes) -> tuple[dict, bytes]:
    """Decode an already bounded declared input through the package JSON contract."""
    from wombmodels.artifacts import decode_json
    value = decode_json(raw)
    if not isinstance(value, dict):
        raise InputError("Input JSON must be an object")
    return value, raw


def _validated_variants(config: dict, metadata: dict) -> list[str]:
    variants = config.get("variants")
    if not isinstance(variants, dict) or not variants:
        raise InputError("Source configuration has no valid variants table")
    for name in variants:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", name):
            raise InputError("Source configuration has an invalid variant name")
    if type(metadata.get("n_variants")) is not int or metadata["n_variants"] != len(variants):
        raise InputError("Source receipt n_variants does not match source configuration")
    return sorted(variants)


def _validate_qualification_status(kind: str, metadata: dict):
    if "qualification_status" in _METADATA_FIELDS[kind]:
        if kind in {
            "dimensional_ovine_observability",
            "dimensional_ovine_handoff_compatibility",
        }:
            allowed = {
                "dimensional_software_checks_passed",
                "dimensional_software_checks_failed",
            }
        elif kind in SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS:
            allowed = {"dimensional_software_checks_passed"}
        else:
            allowed = {
                "dimensionless_software_checks_passed",
                "dimensionless_software_checks_failed",
            }
        if metadata.get("qualification_status") not in allowed:
            raise InputError("Source receipt qualification_status is invalid")


def _expected_outputs_for_bundle(kind: str, inputs: dict[str, bytes], metadata: dict) -> set[str]:
    if kind in _EXPECTED_DECLARED_OUTPUTS:
        if kind == "dimensionless_acquisition_spec":
            config, _ = read_json_from_bytes(inputs["input_config.json"])
            _validated_variants(config, metadata)
            if type(metadata.get("n_required_channels")) is not int or metadata["n_required_channels"] < 0:
                raise InputError("Source receipt n_required_channels is invalid")
        elif kind in {"dimensionless_transport_theory", "dimensionless_mechanics_theory"}:
            if metadata.get("input_sha256") != sha256(inputs["input_config.json"]):
                raise InputError("Source receipt metadata input_sha256 does not bind input_config.json")
        elif kind in {
            "dimensionless_transport_identifiability",
            "dimensionless_growth_scaling_theory",
            "dimensionless_spatial_delivery_theory",
            "dimensionless_growth_mechanics_theory",
        }:
            if metadata.get("structural_counterexample") is not True:
                raise InputError("Source receipt structural_counterexample must be literal true")
        elif kind == "dimensionless_transport_numerical_verification":
            if any(type(metadata.get(f)) is not int or metadata[f] <= 0 for f in ("n_refinement_levels", "n_total_timepoints")):
                raise InputError("Source receipt numerical verification counts are invalid")
        elif kind == "dimensionless_mechanics_numerical_verification":
            if any(type(metadata.get(f)) is not int or metadata[f] <= 0 for f in ("n_timepoints", "n_load_boundaries")):
                raise InputError("Source receipt mechanics verification counts are invalid")
            if type(metadata.get("verification_passed")) is not bool:
                raise InputError("Source receipt verification_passed must be boolean")
        elif kind == "dimensionless_transport_parameter_matrix_numerical_verification":
            if any(type(metadata.get(f)) is not int or metadata[f] <= 0 for f in ("n_scenarios", "n_refinement_levels", "n_total_timepoints")):
                raise InputError("Source receipt matrix verification counts are invalid")
        elif kind in SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS:
            _validate_qualification_status(kind, metadata)
            circuit_volume = metadata.get("fixed_umbilical_circuit_volume_mL")
            if (metadata.get("species") != "Ovis aries"
                    or metadata.get("scope") != "synthetic_late_gestation_partial_fetal_support"
                    or metadata.get("dimensional_fixture") is not True
                    or isinstance(circuit_volume, bool)
                    or not isinstance(circuit_volume, (int, float))
                    or not 0.0 <= circuit_volume <= 1_000_000.0):
                raise InputError("Source receipt dimensional ovine fixture metadata is invalid")
            if kind == "dimensional_ovine_observability":
                if type(metadata.get("n_variants")) is not int or metadata["n_variants"] != 4:
                    raise InputError("Source receipt dimensional ovine observability n_variants must be 4")
            if kind == "dimensional_ovine_handoff_compatibility":
                if type(metadata.get("n_variants")) is not int or metadata["n_variants"] != 4:
                    raise InputError("Source receipt dimensional ovine handoff compatibility n_variants must be 4")
        return _EXPECTED_DECLARED_OUTPUTS[kind]

    if kind == "dimensionless_fault_detector_benchmark":
        from wombmodels.fault_benchmark import MAX_REPLICATES
        replicates = metadata.get("replicates")
        if type(replicates) is not int or not 1 <= replicates <= MAX_REPLICATES:
            raise InputError("Fault benchmark metadata has an invalid replicates count")
        if metadata.get("variant") != "synthetic":
            raise InputError("Fault benchmark metadata variant must be synthetic")
        if "calibrate_thresholds" in metadata and metadata["calibrate_thresholds"] is not True:
            raise InputError("Fault benchmark metadata calibrate_thresholds must be literal true when present")
        if "compare_actuator_thresholds" in metadata and metadata["compare_actuator_thresholds"] is not True:
            raise InputError("Fault benchmark metadata compare_actuator_thresholds must be literal true when present")
        calibrate = metadata.get("calibrate_thresholds", False) is True
        compare_actuator = metadata.get("compare_actuator_thresholds", False) is True
        if calibrate and compare_actuator:
            raise InputError("Fault benchmark metadata cannot enable both threshold comparisons")
        plan_obj, _ = read_json_from_bytes(inputs["benchmark_plan.json"])
        if (set(plan_obj) != {"schema_version", "replicates", "calibrate_thresholds", "compare_actuator_thresholds"}
                or type(plan_obj.get("schema_version")) is not int or plan_obj["schema_version"] != 1
                or type(plan_obj.get("replicates")) is not int or plan_obj["replicates"] != replicates
                or type(plan_obj.get("calibrate_thresholds")) is not bool
                or type(plan_obj.get("compare_actuator_thresholds")) is not bool
                or plan_obj["calibrate_thresholds"] != calibrate
                or plan_obj["compare_actuator_thresholds"] != compare_actuator):
            raise InputError("Fault benchmark plan disagrees with receipt metadata")
        core = {
            "source_config.json", "benchmark_plan.json",
            "benchmark_runs.csv", "benchmark_report.json",
            "REPORT.md", "reproduction_plan.json",
        }
        if calibrate or compare_actuator:
            core.add("calibration_runs.csv")
        return core

    if kind == "dimensionless_alarm_persistence_benchmark":
        from wombmodels.alarm_persistence import MAX_REPLICATES as ALARM_MAX_REPLICATES
        replicates = metadata.get("replicates")
        if type(replicates) is not int or not 1 <= replicates <= ALARM_MAX_REPLICATES:
            raise InputError("Alarm persistence benchmark metadata has an invalid replicates count")
        if metadata.get("variant") != "synthetic":
            raise InputError("Alarm persistence benchmark metadata variant must be synthetic")
        plan_obj, _ = read_json_from_bytes(inputs["persistence_plan.json"])
        if (not isinstance(plan_obj, dict)
                or set(plan_obj) != {"schema_version", "replicates"}
                or type(plan_obj.get("schema_version")) is not int or plan_obj["schema_version"] != 1
                or type(plan_obj.get("replicates")) is not int or plan_obj["replicates"] != replicates):
            raise InputError("Alarm persistence benchmark plan disagrees with receipt metadata")
        return {
            "source_config.json",
            "persistence_plan.json",
            "confirmation_runs.csv",
            "persistence_summary.csv",
            "alarm_persistence_report.json",
            "REPORT.md",
            "reproduction_plan.json",
        }

    cfg_name = _DECLARED_INPUTS[kind][0]
    config, _ = read_json_from_bytes(inputs[cfg_name])
    variants = _validated_variants(config, metadata)
    _validate_qualification_status(kind, metadata)

    if kind in _VARIANT_ONLY_OUTPUT_SPECS:
        if "n_intervals" in _METADATA_FIELDS[kind]:
            boundaries = config.get("interval_boundaries")
            if not isinstance(boundaries, list) or type(metadata.get("n_intervals")) is not int or metadata["n_intervals"] != len(boundaries) + 1:
                raise InputError("Source receipt n_intervals does not match source configuration")
        return _VARIANT_ONLY_OUTPUT_SPECS[kind] | {f"trajectory_{name}.csv" for name in variants}

    if kind in _VARIANT_WORLD_OUTPUT_SPECS:
        core_files, prefix, worlds = _VARIANT_WORLD_OUTPUT_SPECS[kind]
        if "n_worlds" in _METADATA_FIELDS[kind]:
            if type(metadata.get("n_worlds")) is not int or metadata["n_worlds"] != len(worlds):
                raise InputError("Source receipt n_worlds does not match fixed world count")
        if "n_modes" in _METADATA_FIELDS[kind]:
            if type(metadata.get("n_modes")) is not int or metadata["n_modes"] != len(worlds):
                raise InputError("Source receipt n_modes does not match fixed mode count")
        return core_files | {f"{prefix}{world}_{name}.csv" for world in worlds for name in variants}

    if kind == "dimensionless_transition_demand":
        exp = config.get("transition_experiment")
        modes = exp.get("modes") if isinstance(exp, dict) else None
        if not isinstance(modes, list) or not 1 <= len(modes) <= 2 or any(m not in {"dedicated", "shared_serial"} for m in modes):
            raise InputError("Source configuration has invalid transition_experiment modes")
        if type(metadata.get("n_modes")) is not int or metadata["n_modes"] != len(modes):
            raise InputError("Source receipt n_modes does not match transition_experiment modes")
        core = {
            "source_config.json", "transition_demand_events.csv",
            "transition_demand_report.json", "REPORT.md", "reproduction_plan.json",
        }
        return core | {f"trajectory_{mode}_{name}_{unit}.csv" for mode in modes for name in variants for unit in ("A", "B")}

    if kind == "dimensionless_multi_unit_contention":
        exp = config.get("contention_experiment")
        modes = exp.get("modes") if isinstance(exp, dict) else None
        faults = exp.get("unit_a_faults") if isinstance(exp, dict) else None
        if not isinstance(modes, list) or not 1 <= len(modes) <= 2 or any(m not in {"isolated", "shared"} for m in modes):
            raise InputError("Source configuration has invalid contention_experiment modes")
        if not isinstance(faults, list) or not faults:
            raise InputError("Source configuration has invalid contention_experiment unit_a_faults")
        fault_labels = []
        for item in faults:
            fk = item.get("kind") if isinstance(item, dict) else None
            if fk not in {"none", "sensor_bias", "actuator_offset"}:
                raise InputError("Source configuration has invalid contention fault kind")
            fault_labels.append(fk)
        if type(metadata.get("n_modes")) is not int or metadata["n_modes"] != len(modes):
            raise InputError("Source receipt n_modes does not match contention_experiment modes")
        core = {
            "source_config.json", "contention_observations.csv",
            "multi_unit_contention_report.json", "REPORT.md", "reproduction_plan.json",
        }
        extra = set()
        if "isolated" in modes:
            extra |= {f"trajectory_isolated_{name}_{unit}.csv" for name in variants for unit in ("A", "B")}
        if "shared" in modes:
            extra |= {f"trajectory_shared_{name}_{fl}_{unit}.csv" for name in variants for fl in fault_labels for unit in ("A", "B")}
        return core | extra

    raise InputError(f"Bundle kind has no output specification: {kind}")


def _parse_tracked_entry_dict(value: object, label: str) -> tuple[str, str, int | None]:
    if not isinstance(value, dict):
        raise InputError(f"D29 benchmark {label} must be an object")
    rel = value.get("path")
    digest = value.get("sha256")
    size = value.get("size_bytes")
    if not isinstance(rel, str) or not _is_digest(digest):
        raise InputError(f"D29 benchmark {label} entry is invalid")
    if size is not None and (type(size) is not int or size < 0):
        raise InputError(f"D29 benchmark {label} size_bytes is invalid")
    return rel, digest, size


def _collect_tracked_input_entries(
    kind: str,
    tracked: object,
    *,
    require_complete: bool = True,
) -> list[tuple[str, str, int | None]]:
    """Extract and strictly allowlist (rel_path, expected_sha256, expected_size_bytes)."""
    allowed = _D29_TRACKED_INPUT_PATHS[kind]
    if not allowed:
        if tracked is None:
            return []
        if not isinstance(tracked, dict):
            raise InputError("D29 benchmark input_manifest.json tracked_inputs must be an object")
        if tracked:
            raise InputError(f"D29 benchmark {kind} forbids tracked_inputs entries")
        return []
    if not isinstance(tracked, dict) or not tracked:
        raise InputError(
            f"D29 benchmark {kind} input_manifest.json tracked_inputs must be a non-empty object"
        )
    entries: list[tuple[str, str, int | None]] = []
    if kind == "dimensional_causal_state_estimation_benchmark":
        if not set(tracked) <= _STATE_EST_TRACKED_TOP_KEYS:
            raise InputError(
                f"D29 benchmark {kind} tracked_inputs contains unexpected top-level keys"
            )
        cards = tracked.get("cross_sectional_eligibility_cards")
        if "cross_sectional_eligibility_cards" in tracked and not isinstance(cards, dict):
            raise InputError(
                f"D29 benchmark {kind} tracked_inputs.cross_sectional_eligibility_cards must be an object"
            )
        flat_count = sum(
            len(value) if key == "cross_sectional_eligibility_cards" else 1
            for key, value in tracked.items()
        )
        if flat_count > len(allowed):
            raise InputError(
                f"D29 benchmark {kind} tracked_inputs exceeds maximum entry count ({len(allowed)})"
            )
        for key, value in sorted(tracked.items()):
            if key == "cross_sectional_eligibility_cards":
                for sub_key, sub_val in sorted(value.items()):
                    if not isinstance(sub_key, str) or not sub_key:
                        raise InputError(
                            "D29 benchmark nested tracked_inputs key must be a non-empty string"
                        )
                    entries.append(
                        _parse_tracked_entry_dict(sub_val, f"nested tracked_inputs {key}.{sub_key}")
                    )
            else:
                entries.append(_parse_tracked_entry_dict(value, f"tracked_inputs {key!r}"))
    else:
        if len(tracked) > len(allowed):
            raise InputError(
                f"D29 benchmark {kind} tracked_inputs exceeds maximum entry count ({len(allowed)})"
            )
        for key, value in sorted(tracked.items()):
            if not isinstance(key, str) or not key:
                raise InputError("D29 benchmark tracked_inputs key must be a non-empty string")
            if isinstance(value, str):
                if not _is_digest(value):
                    raise InputError(f"D29 benchmark tracked_inputs digest is invalid for {key!r}")
                entries.append((key, value, None))
            elif isinstance(value, dict):
                entries.append(_parse_tracked_entry_dict(value, f"tracked_inputs {key!r}"))
            else:
                raise InputError(f"D29 benchmark tracked_inputs entry has invalid type for {key!r}")

    seen_rels: set[str] = set()
    for rel, _, _ in entries:
        if not _is_safe_implementation_key(rel):
            raise InputError(f"D29 benchmark tracked_inputs contains an unsafe relative path: {rel!r}")
        if rel not in allowed:
            raise InputError(f"D29 benchmark {kind} tracked_inputs contains unlisted path: {rel!r}")
        if rel in seen_rels:
            raise InputError(f"D29 benchmark {kind} tracked_inputs contains duplicate path: {rel!r}")
        seen_rels.add(rel)
    if require_complete and seen_rels != allowed:
        missing = sorted(allowed - seen_rels)
        raise InputError(
            f"D29 benchmark {kind} tracked_inputs is missing required paths: {missing!r}"
        )
    return entries


def _verify_tracked_inputs(
    tracked: object,
    repo_root: Path | None,
    kind: str,
    *,
    require_complete: bool = True,
) -> None:
    entries = _collect_tracked_input_entries(kind, tracked, require_complete=require_complete)
    if not entries:
        return
    if repo_root is None:
        raise TrackedInputMissingError(
            f"D29 benchmark repository root is unavailable for tracked-input check: {kind}"
        )
    require_repo_root_dir(
        repo_root,
        missing_message=(
            f"D29 benchmark repository root is unavailable for tracked-input check: {kind}"
        ),
    )

    for rel, expected_digest, expected_size in entries:
        target = repo_root.joinpath(*rel.split("/"))
        try:
            raw = read_bounded_regular_file(
                target,
                f"tracked input {rel}",
                max_bytes=MAX_JSON_BYTES,
                repo_root=repo_root,
                root_hint=True,
            )
        except TrackedInputMissingError:
            raise
        except InputError as exc:
            raise InputError(
                f"D29 benchmark tracked input verification failed for {kind} ({rel}): {exc}"
            ) from None
        if sha256(raw) != expected_digest or (expected_size is not None and len(raw) != expected_size):
            raise InputError(
                f"D29 benchmark tracked input SHA-256 mismatch for {kind} ({rel}); "
                "ambient checkout drifted from recorded input_manifest.json"
            )


def _load_rerun_source(bundle: Path, *, repo_root: Path | None = None) -> dict:
    root = Path(bundle)
    if root.is_symlink() or not root.is_dir():
        raise InputError(f"Bundle directory does not exist: {root}")
    receipt_path = root / "receipt.json"
    if receipt_path.is_symlink() or not receipt_path.is_file():
        raise InputError(f"Bundle has no receipt.json: {root}")
    try:
        receipt, receipt_raw = read_json(receipt_path)
    except (InputError, OSError) as exc:
        raise InputError(f"Bundle receipt is not readable bounded JSON: {exc}") from None
    implementation, implementation_match = _implementation_comparison(receipt)
    verification = verify_bundle(
        root,
        strict=True,
        allow_legacy_pre_wave_d_gates=not implementation_match,
    )
    if not verification["bytes_verified"]:
        raise InputError("Source bundle failed strict verification")
    if verification["receipt_sha256"] != sha256(receipt_raw):
        raise InputError("Source bundle receipt changed during preflight")
    kind = receipt.get("bundle_kind")
    if not isinstance(kind, str) or kind not in RERUN_ENTRY_POINTS:
        raise InputError(f"Bundle kind is not supported for rerun: {kind}")
    if set(receipt) != _RECEIPT_FIELDS:
        raise InputError("Source receipt does not match the fixed synthetic bundle inventory")
    outputs = _validated_output_inventory(receipt, "Source receipt")
    metadata = receipt.get("metadata")
    if not isinstance(metadata, dict):
        raise InputError("Source receipt metadata must be an object")
    if receipt.get("publication_contract") != _PUBLICATION_CONTRACT:
        raise InputError("Source receipt does not match the fixed synthetic bundle inventory")
    required_meta = _METADATA_FIELDS[kind]
    optional_meta = _OPTIONAL_METADATA_FIELDS.get(kind, set())
    legacy_meta_sets = _LEGACY_WAVE_BC_METADATA_FIELDS.get(kind, ())
    legacy_metadata_used = False
    if required_meta <= set(metadata) <= (required_meta | optional_meta):
        pass
    elif not implementation_match and any(set(metadata) == ks for ks in legacy_meta_sets):
        legacy_metadata_used = True
    else:
        raise InputError("Source receipt does not match the fixed synthetic bundle inventory")
    if kind in EMPIRICAL_BENCHMARK_BUNDLE_KINDS:
        opt_flags = D29_OPT_IN_METADATA_FLAGS.get(kind, ())
        active_flags = [flag for flag in opt_flags if metadata.get(flag) is not False]
        if active_flags:
            raise InputError(
                f"D29 benchmark bundles run with external opt-in inputs cannot be rerun standalone: {kind} "
                f"(active flags: {', '.join(active_flags)}); "
                "re-run the command in reproduction_plan.json with the required external input flags"
            )
        if metadata.get("artifacts_directory_consulted") is not False:
            raise InputError(
                f"D29 benchmark bundles that consulted artifacts/ cannot be rerun standalone: {kind}"
            )
    if kind in _EXPECTED_DECLARED_OUTPUTS:
        allowed_output_sets = [_EXPECTED_DECLARED_OUTPUTS[kind]]
        if kind == "reviewed_evidence_map" and not implementation_match:
            allowed_output_sets.append(_LEGACY_PRE_ATLAS_EVIDENCE_OUTPUTS)
        if set(outputs) not in allowed_output_sets:
            raise InputError("Source receipt does not match the fixed synthetic bundle inventory")
    _validate_version_metadata(receipt, "Source receipt")
    if legacy_metadata_used:
        for field in _LIMITATION_FIELDS[kind]:
            if field in metadata and metadata.get(field) is not False:
                raise InputError(f"Source receipt metadata {field} must be the literal boolean false")
    else:
        _validate_limitations(metadata, kind, "Source receipt metadata")
    required_ancestry = ("resolved" if kind == "synthetic_exchange_observability_diagnostic"
                         else "no_parent_declared")
    if verification["ancestry_resolved"] != required_ancestry:
        raise InputError("Source bundle ancestry does not meet the rerun contract")
    _require_exact_root_inventory(root, receipt)
    plan, plan_raw = read_json_from_bytes(_read_declared_input(root, receipt, "reproduction_plan.json"))
    _validate_version_metadata(plan, "Source reproduction plan")
    if kind == "mouse_embryo_length_split_audit":
        if metadata.get("workbook_verification") != {"status": "not_supplied"}:
            raise InputError(
                "Mouse length split bundles verified against an external --workbook cannot be rerun standalone"
            )
    declared_files = {name: b"" for name in outputs if name != "reproduction_plan.json"}
    expected_plan = reproduction_plan(kind, declared_files, metadata)
    # Receipt-bound versions keep the structural plan check separate from the
    # reportable package/implementation compatibility result.
    expected_plan["package_version"] = receipt["package_version"]
    expected_plan["python_version"] = receipt["python_version"]
    if implementation_match:
        if plan != expected_plan:
            raise InputError("Source reproduction plan does not match the fixed rerun contract")
        if plan.get("entry_point") != RERUN_ENTRY_POINTS[kind]:
            raise InputError("Source reproduction plan entry_point does not match the fixed rerun contract")
    elif kind in EMPIRICAL_BENCHMARK_BUNDLE_KINDS:
        legacy_plan = {
            k: v for k, v in expected_plan.items()
            if k not in {"entry_point", "input_mapping", "report_kind"}
        }
        allowed_plans = [expected_plan, legacy_plan]
        if kind == "dimensional_niche_relaxation_benchmark":
            legacy_niche_cmd = legacy_plan["command"].replace(
                "niche-relaxation-benchmark --root <repo-root> ",
                "niche-relaxation-benchmark ",
                1,
            )
            allowed_plans.append({**legacy_plan, "command": legacy_niche_cmd})
        if plan not in allowed_plans:
            raise InputError("Source reproduction plan does not match the fixed rerun contract")
    elif plan != expected_plan:
        raise InputError("Source reproduction plan does not match the fixed rerun contract")
    inputs = {name: _read_declared_input(root, receipt, name) for name in _DECLARED_INPUTS[kind]}
    expected_outputs = _expected_outputs_for_bundle(kind, inputs, metadata)
    if (
        kind == "reviewed_evidence_map"
        and not implementation_match
        and set(outputs) == _LEGACY_PRE_ATLAS_EVIDENCE_OUTPUTS
    ):
        expected_outputs = _LEGACY_PRE_ATLAS_EVIDENCE_OUTPUTS
    if set(outputs) != expected_outputs:
        raise InputError("Source receipt does not match the fixed synthetic bundle inventory")
    if kind == "synthetic_exchange_software_fixture":
        if receipt.get("input_sha256") != sha256(inputs["input_config.json"]):
            raise InputError("Simulation receipt does not bind its declared configuration")
    elif kind == "synthetic_exchange_observability_diagnostic":
        _validate_identifiability_bindings(receipt, inputs)
    else:
        cfg_name = _DECLARED_INPUTS[kind][0]
        if receipt.get("input_sha256") != sha256(inputs[cfg_name]):
            raise InputError("Bundle receipt does not bind its declared source configuration")
    if kind == "synthetic_exchange_design_sweep":
        replicates = metadata.get("replicates_per_design")
        if isinstance(replicates, bool) or not isinstance(replicates, int) or not 1 <= replicates <= 20:
            raise InputError("Design sweep metadata has an invalid replicates_per_design")
        if metadata.get("source_config_sha256") != sha256(inputs["input_config.json"]):
            raise InputError("Design sweep metadata does not bind its declared configuration")
        sweep_plan = decode_json(inputs["sweep_plan.json"])
        if (not isinstance(sweep_plan, dict)
                or isinstance(sweep_plan.get("replicates_per_design"), bool)
                or sweep_plan.get("replicates_per_design") != replicates):
            raise InputError("Design sweep plan replicates_per_design disagrees with receipt metadata")
    elif kind == "developmental_observation_intake":
        if metadata.get("source_file_verification_status") != "not_requested":
            raise InputError("Observation intake bundles verified against external --source-root files cannot be rerun standalone")
    elif kind == "mouse_embryo_length_split_audit":
        from wombmodels.mouse_length_splits import DATASET_SHA256
        if (metadata.get("source_review_status") != "candidate"
                or metadata.get("split_specimen_independence") != "unresolved"
                or type(metadata.get("records_with_reported_embryo_id")) is not int
                or metadata.get("records_with_reported_embryo_id") != 0
                or type(metadata.get("source_measurement_count")) is not int
                or metadata.get("source_measurement_count") <= 0
                or not isinstance(metadata.get("source_revision_id"), str)
                or not metadata["source_revision_id"]):
            raise InputError("Mouse length split audit receipt metadata violates the pinned candidate contract")
        if sha256(inputs["input_dataset.json"]) != DATASET_SHA256:
            raise InputError("Mouse length split audit input_dataset.json does not match the pinned DATASET_SHA256")
    elif kind == "specimen_phenotype_intake":
        if metadata.get("effect_estimation") != "not_performed":
            raise InputError("Phenotype intake receipt must keep effect_estimation as not_performed")
        pheno_report = decode_json(_read_declared_input(root, receipt, "phenotype_report.json"))
        sfv = pheno_report.get("source_file_verification") if isinstance(pheno_report, dict) else None
        if not isinstance(sfv, dict) or sfv.get("status") != "not_requested":
            raise InputError("Phenotype intake bundles verified against external --source-root files cannot be rerun standalone")
    elif kind == "dimensionless_settlement_perfusion_bridge":
        from wombmodels.settlement import GENERATED_BY_COMMAND
        if metadata.get("sustainability") != "not_assessed":
            raise InputError("Settlement bridge receipt must keep sustainability as not_assessed")
        if (metadata.get("scenario_sha256") != sha256(inputs["input_scenario.json"])
                or metadata.get("occupancy_fixture_sha256") != sha256(inputs["input_occupancy_fixture.json"])
                or metadata.get("farm_water_fixture_sha256") != sha256(inputs["input_farm_water_fixture.json"])):
            raise InputError("Settlement bridge metadata hashes do not bind its declared inputs")
        contrib = decode_json(_read_declared_input(root, receipt, "contribution.json"))
        if not isinstance(contrib, dict) or contrib.get("generated_by") != GENERATED_BY_COMMAND:
            raise InputError("Settlement bridge bundles with non-default generated_by strings cannot be rerun standalone")
        bridge_summary = decode_json(_read_declared_input(root, receipt, "settlement_bridge_summary.json"))
        fixtures_meta = bridge_summary.get("fixtures") if isinstance(bridge_summary, dict) else None
        if (not isinstance(fixtures_meta, list) or len(fixtures_meta) != 2
                or fixtures_meta[0].get("fixture_name") != "habitat_occupancy_fixture.json"
                or fixtures_meta[1].get("fixture_name") != "habitat_farm_water_fixture.json"):
            raise InputError("Settlement bridge bundles with non-canonical fixture filenames cannot be rerun standalone")
    elif kind == "dimensionless_habitat_occupancy_rollup":
        if metadata.get("undeclared_marker_policy") != "explicit":
            raise InputError("Habitat occupancy rollup receipt must keep undeclared_marker_policy as explicit")
    resolved_repo_root: Path | None = None
    if kind in EMPIRICAL_BENCHMARK_BUNDLE_KINDS:
        if (
            metadata.get("decision_authorization") != "D29"
            or (not legacy_metadata_used and (
                type(metadata.get("biological_gates_advanced")) is not int
                or metadata.get("biological_gates_advanced") != 0
            ))
            or metadata.get("scientific_review") != "not_established_by_this_tool"
        ):
            raise InputError(f"D29 benchmark receipt metadata violates D29 guardrails: {kind}")
        manifest_obj, _ = read_json_from_bytes(inputs["input_manifest.json"])
        if manifest_obj.get("benchmark") != kind:
            raise InputError(f"D29 benchmark input_manifest.json benchmark disagrees with {kind}")
        if manifest_obj.get("opt_in_external_inputs") != {}:
            raise InputError(
                f"D29 benchmark bundles with opt_in_external_inputs cannot be rerun standalone: {kind}"
            )
        explicit_repo_root = validate_explicit_repo_root(repo_root)
        allowed_tracked = _D29_TRACKED_INPUT_PATHS[kind]
        if implementation_match:
            if not allowed_tracked:
                _verify_tracked_inputs(
                    manifest_obj.get("tracked_inputs"),
                    None,
                    kind,
                    require_complete=True,
                )
                resolved_repo_root = (
                    explicit_repo_root.resolve() if explicit_repo_root is not None else None
                )
            else:
                candidate_root = (
                    explicit_repo_root
                    if explicit_repo_root is not None
                    else artifacts.resolve_repo_root(Path("."))
                )
                if explicit_repo_root is None:
                    require_repo_root_dir(
                        candidate_root,
                        missing_message=(
                            f"D29 benchmark repository root is unavailable for tracked-input check: {kind}"
                        ),
                    )
                resolved_repo_root = candidate_root.resolve()
                _verify_tracked_inputs(
                    manifest_obj.get("tracked_inputs"),
                    resolved_repo_root,
                    kind,
                    require_complete=True,
                )
        else:
            _collect_tracked_input_entries(
                kind,
                manifest_obj.get("tracked_inputs"),
                require_complete=False,
            )
    return {
        "root": root,
        "kind": kind,
        "entry_point": RERUN_ENTRY_POINTS[kind],
        "receipt": receipt,
        "receipt_raw": receipt_raw,
        "plan_raw": plan_raw,
        "inputs": inputs,
        "verification": verification,
        "implementation": implementation,
        "implementation_match": implementation_match,
        "repo_root": resolved_repo_root,
    }


def _safe_staged_path(staging: Path, relative: str) -> Path:
    path = Path(relative)
    if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        raise InputError("Fixed staging mapping contains an unsafe path")
    destination = staging / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() or destination.is_symlink():
        raise InputError("Staging destination already exists")
    return destination


def _stage_inputs(source: dict, staging: Path) -> dict:
    kind = source["kind"]
    entries = []
    for name, relative in sorted(_INPUT_MAPPINGS[kind].items()):
        raw = source["inputs"][name]
        destination = _safe_staged_path(staging, relative)
        with destination.open("xb") as stream:
            stream.write(raw)
        entries.append({"source": name, "staged": relative,
                        "sha256": sha256(raw), "size_bytes": len(raw)})
    return {"schema_version": 1, "entry_point": source["entry_point"], "inputs": entries}


def _empty_stream_summary() -> dict:
    return {"captured_sha256": sha256(b""), "captured_size_bytes": 0,
            "total_bytes_observed": 0, "truncated": False}


def _execute_entry_point(
    entry_point: str,
    staging: Path,
    output: Path,
    *,
    timeout: float,
    repo_root: Path | None = None,
) -> dict:
    """Execute only the current trusted runner with bounded captured output."""
    if entry_point not in set(RERUN_ENTRY_POINTS.values()):
        return {"outcome": "start_error", "returncode": None,
                "stdout": _empty_stream_summary(), "stderr": _empty_stream_summary()}
    command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()),
               "--entry-point", entry_point, "--staged", str(staging), "--out", str(output)]
    if entry_point in _D29_ENTRY_POINT_VALUES and repo_root is not None:
        command.extend(["--repo-root", str(Path(repo_root).resolve())])
    environment = {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
    try:
        process = subprocess.Popen(
            command, cwd=str(staging), env=environment,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            bufsize=0,
        )
    except OSError:
        return {"outcome": "start_error", "returncode": None,
                "stdout": _empty_stream_summary(), "stderr": _empty_stream_summary()}

    overflow = threading.Event()
    states_lock = threading.Lock()
    states: dict[str, dict] = {
        "stdout": _empty_stream_summary(),
        "stderr": _empty_stream_summary(),
    }
    streams: dict[str, threading.Thread] = {}
    pipes = {"stdout": getattr(process, "stdout", None), "stderr": getattr(process, "stderr", None)}

    def consume(stream, name: str):
        captured = bytearray()
        total = 0
        try:
            while True:
                try:
                    chunk = stream.read(65_536)
                except (OSError, ValueError):
                    break
                if not chunk:
                    break
                total += len(chunk)
                remaining = MAX_CAPTURED_STREAM_BYTES - len(captured)
                if remaining > 0:
                    captured.extend(chunk[:remaining])
                if total > MAX_CAPTURED_STREAM_BYTES:
                    overflow.set()
                    break
        finally:
            try:
                stream.close()
            except (OSError, ValueError):
                pass
            with states_lock:
                states[name] = {
                    "captured_sha256": sha256(bytes(captured)),
                    "captured_size_bytes": len(captured),
                    "total_bytes_observed": total,
                    "truncated": total > len(captured),
                }

    reaped = False
    outcome = None
    returncode = None
    try:
        for name, stream in (("stdout", pipes["stdout"]), ("stderr", pipes["stderr"])):
            thread = threading.Thread(target=consume, args=(stream, name), daemon=True)
            thread.start()
            streams[name] = thread

        deadline = time.monotonic() + timeout
        while True:
            if overflow.is_set():
                try:
                    process.kill()
                except OSError:
                    pass
                outcome = "output_limit"
                try:
                    returncode = process.wait(timeout=5.0)
                    reaped = True
                except subprocess.TimeoutExpired:
                    returncode = process.poll() if hasattr(process, "poll") else None
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                try:
                    process.kill()
                except OSError:
                    pass
                outcome = "timeout"
                try:
                    returncode = process.wait(timeout=5.0)
                    reaped = True
                except subprocess.TimeoutExpired:
                    returncode = process.poll() if hasattr(process, "poll") else None
                break
            try:
                returncode = process.wait(timeout=min(0.05, remaining))
                reaped = True
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        if not reaped:
            alive = process.poll() is None if hasattr(process, "poll") else True
            if alive:
                terminate_fn = getattr(process, "terminate", None) or getattr(process, "kill", None)
                if callable(terminate_fn):
                    try:
                        terminate_fn()
                    except OSError:
                        pass
                try:
                    process.wait(timeout=2.0)
                    reaped = True
                except Exception:
                    kill_fn = getattr(process, "kill", None)
                    if callable(kill_fn):
                        try:
                            kill_fn()
                        except OSError:
                            pass
                    try:
                        process.wait(timeout=5.0)
                        reaped = True
                    except Exception:
                        pass
            else:
                try:
                    process.wait(timeout=5.0)
                    reaped = True
                except Exception:
                    pass
        for thread in streams.values():
            thread.join(timeout=2.0)
        for name, pipe in pipes.items():
            thread = streams.get(name)
            if thread is not None and thread.is_alive():
                continue
            close_fn = getattr(pipe, "close", None)
            if callable(close_fn) and not getattr(pipe, "closed", False):
                try:
                    close_fn()
                except (OSError, ValueError):
                    pass
    if outcome is None and overflow.is_set():
        outcome = "output_limit"
    if outcome is None:
        outcome = "completed" if returncode == 0 else "nonzero_exit"
    with states_lock:
        stream_states = {name: dict(summary) for name, summary in states.items()}
    result = {"outcome": outcome, "returncode": returncode, **stream_states}
    if outcome == "nonzero_exit":
        result["failure_category"] = _EXIT_CODE_FAILURE_CATEGORIES.get(
            returncode, "child_execution_failed"
        )
    return result


def _inventory(files: dict[str, bytes]) -> dict:
    return {"count": len(files), "files": {
        name: {"sha256": sha256(raw), "size_bytes": len(raw)}
        for name, raw in sorted(files.items())
    }}


def _compare_inventories(expected_inventory: dict, actual_inventory: dict,
                         input_names: set[str]) -> dict:
    expected = expected_inventory["files"]
    actual = actual_inventory["files"]
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    changed = sorted(name for name in set(expected) & set(actual) if expected[name] != actual[name])
    mismatch_names = sorted(set(missing) | set(extra) | set(changed))
    details = []
    for name in mismatch_names[:MAX_MISMATCH_DETAILS]:
        reason = "missing" if name in missing else "extra" if name in extra else "changed"
        details.append({"name": name, "reason": reason,
                        "expected": expected.get(name), "actual": actual.get(name)})
    excluded = set(input_names) | {"reproduction_plan.json", "receipt.json"}
    payload_expected = {name: entry for name, entry in expected.items() if name not in excluded}
    payload_actual = {name: entry for name, entry in actual.items() if name not in excluded}
    payload_missing = sorted(set(payload_expected) - set(payload_actual))
    payload_extra = sorted(set(payload_actual) - set(payload_expected))
    payload_changed = sorted(name for name in set(payload_expected) & set(payload_actual)
                             if payload_expected[name] != payload_actual[name])
    payload = {
        "exact_match": not (payload_missing or payload_extra or payload_changed),
        "expected_count": len(payload_expected),
        "actual_count": len(payload_actual),
        "expected_inventory": {"count": len(payload_expected), "files": payload_expected},
        "actual_inventory": {"count": len(payload_actual), "files": payload_actual},
        "missing": payload_missing[:MAX_MISMATCH_DETAILS],
        "extra": payload_extra[:MAX_MISMATCH_DETAILS],
        "changed": payload_changed[:MAX_MISMATCH_DETAILS],
        "interpretation": "Payload-only equality is diagnostic and cannot override exact full-inventory failure.",
    }
    return {
        "exact_match": not mismatch_names,
        "expected_inventory": expected_inventory,
        "actual_inventory": actual_inventory,
        "missing": missing[:MAX_MISMATCH_DETAILS],
        "extra": extra[:MAX_MISMATCH_DETAILS],
        "changed": changed[:MAX_MISMATCH_DETAILS],
        "mismatch_count": len(mismatch_names),
        "mismatch_details": details,
        "mismatch_details_omitted": max(0, len(mismatch_names) - MAX_MISMATCH_DETAILS),
        "payload_diagnostic": payload,
    }


def _compare_output_bytes(expected: dict[str, bytes], actual: dict[str, bytes],
                          input_names: set[str]) -> dict:
    """Compare complete exact-byte inventories and a separate payload diagnostic."""
    return _compare_inventories(_inventory(expected), _inventory(actual), input_names)


def _source_inventory(source: dict) -> dict:
    files = {name: {"sha256": entry["sha256"], "size_bytes": entry["size_bytes"]}
             for name, entry in sorted(source["receipt"]["outputs"].items())}
    files["receipt.json"] = {"sha256": sha256(source["receipt_raw"]),
                             "size_bytes": len(source["receipt_raw"])}
    return {"count": len(files), "files": files}


def _actual_inventory(actual: Path, kind: str, ancestry: str) -> dict:
    verification = verify_bundle(actual, strict=True)
    if (not verification["bytes_verified"] or verification["bundle_kind"] != kind
            or verification["ancestry_resolved"] != ancestry):
        raise InputError("Generated bundle failed strict verification")
    receipt, receipt_raw = read_json(actual / "receipt.json")
    _require_exact_root_inventory(actual, receipt)
    files = {name: {"sha256": entry["sha256"], "size_bytes": entry["size_bytes"]}
             for name, entry in sorted(receipt["outputs"].items())}
    files["receipt.json"] = {"sha256": sha256(receipt_raw), "size_bytes": len(receipt_raw)}
    return {"count": len(files), "files": files}


def _markdown_report(report: dict) -> bytes:
    comparison = report["comparison"]
    execution = report.get("execution") if isinstance(report.get("execution"), dict) else {}
    exec_outcome = execution.get("outcome")
    failure_category = execution.get("failure_category")
    generated_bundle_error = execution.get("generated_bundle_error")
    lines = [
        "# Synthetic bundle reproduction check",
        "",
        f"- Status: `{report['reproduction_status']}`",
        f"- Source kind: `{report['source_bundle_kind']}`",
        f"- Entry point: `{report['entry_point']}`",
        f"- Source receipt SHA-256: `{report['source_receipt_sha256']}`",
        f"- Source plan SHA-256: `{report['source_plan_sha256']}`",
        f"- Stored/current package: `{report['stored_package_version']}` / `{report['current_package_version']}`",
        f"- Stored/current Python: `{report['stored_python_version']}` / `{report['current_python_version']}`",
        f"- Implementation match: `{report['implementation_match']}`",
    ]
    if exec_outcome:
        lines.append(f"- Execution outcome: `{exec_outcome}`")
    if failure_category:
        lines.append(f"- Execution failure category: `{failure_category}`")
    if generated_bundle_error:
        lines.append(f"- Generated bundle error: `{generated_bundle_error}`")
    lines.extend([
        f"- Expected/actual full-inventory files: {comparison['expected_inventory']['count']} / {comparison['actual_inventory']['count']}",
        f"- Missing/extra/changed mismatches: {len(comparison['missing'])} / {len(comparison['extra'])} / {len(comparison['changed'])} (bounded lists)",
        f"- Payload-only exact match (diagnostic only): `{report['payload_diagnostic']['exact_match']}`",
        "",
        "## Interpretation limits",
        "",
    ])
    lines.extend(f"- {item}" for item in report["interpretation_limits"])
    return ("\n".join(lines) + "\n").encode("utf-8")


def _publish_reproduction_report(source: dict, output: Path, manifest: dict,
                                 report: dict) -> dict:
    files = {
        "source_bundle_receipt.json": source["receipt_raw"],
        "source_reproduction_plan.json": source["plan_raw"],
        "rerun_input_manifest.json": json_bytes(manifest),
        **source["inputs"],
        "reproduction_report.json": json_bytes(report),
        "REPORT.md": _markdown_report(report),
    }
    metadata = {
        "source_bundle_kind": source["kind"],
        "source_receipt_sha256": report["source_receipt_sha256"],
        "source_plan_sha256": report["source_plan_sha256"],
        "entry_point": source["entry_point"],
        "reproduction_status": report["reproduction_status"],
        "scientific_review": "not_established_by_this_tool",
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
    }
    plan = reproduction_plan(REPRODUCTION_BUNDLE_KIND, files, metadata)
    plan.update({
        "command": "wombmodels verify-bundle --bundle <reproduction-report-bundle> --strict",
        "inputs": ["source_bundle_receipt.json", "source_reproduction_plan.json",
                   "rerun_input_manifest.json", *sorted(source["inputs"])],
        "expected_outputs": sorted({*files, "reproduction_plan.json", "receipt.json"}),
        "limits": [*plan["limits"],
                   "A reproduction report is verified as evidence and is not recursively rerunnable."],
    })
    files["reproduction_plan.json"] = json_bytes(plan)
    publish_bundle(output, kind=REPRODUCTION_BUNDLE_KIND, input_raw=source["receipt_raw"],
                   files=files, metadata=metadata)
    return report


def rerun_bundle(bundle: Path, output: Path, *, repo_root: Path | None = None) -> dict:
    """Strictly verify, conditionally rerun, compare, and publish a report.

    For Decision D29 empirical benchmarks that consume tracked repository files,
    ``repo_root`` specifies the checkout root used for pre-spawn tracked-input
    SHA-256 verification and passed to the isolated child runner (required when
    running from an installed wheel outside a checkout; zero-tracked-input
    benchmarks do not require it). Passing ``None`` or ``Path(".")`` auto-detects
    the checkout.
    """
    destination = _validate_destination(Path(output), Path(bundle))
    source = _load_rerun_source(Path(bundle), repo_root=repo_root)
    expected_inventory = _source_inventory(source)
    with tempfile.TemporaryDirectory(prefix="wombmodels-rerun-") as temporary:
        workspace = Path(temporary)
        staging = workspace / "inputs"
        actual = workspace / "actual"
        staging.mkdir()
        manifest = _stage_inputs(source, staging)
        execution = {
            "outcome": "not_attempted_implementation_mismatch",
            "returncode": None,
            "stdout": _empty_stream_summary(),
            "stderr": _empty_stream_summary(),
        }
        generated_bundle_bytes_verified = False
        if source["implementation_match"]:
            try:
                if source.get("repo_root") is not None:
                    execution = _execute_entry_point(
                        source["entry_point"],
                        staging,
                        actual,
                        timeout=RERUN_TIMEOUT_SECONDS,
                        repo_root=source["repo_root"],
                    )
                else:
                    execution = _execute_entry_point(
                        source["entry_point"],
                        staging,
                        actual,
                        timeout=RERUN_TIMEOUT_SECONDS,
                    )
            except OSError:
                execution = {"outcome": "start_error", "returncode": None,
                             "stdout": _empty_stream_summary(), "stderr": _empty_stream_summary()}
        if not source["implementation_match"]:
            status = "could_not_run"
            comparison = _compare_inventories(expected_inventory, {"count": 0, "files": {}},
                                              set(source["inputs"]))
        elif execution["outcome"] != "completed":
            status = "could_not_run"
            comparison = _compare_inventories(expected_inventory, {"count": 0, "files": {}},
                                              set(source["inputs"]))
        else:
            try:
                actual_inventory = _actual_inventory(actual, source["kind"],
                                                     source["verification"]["ancestry_resolved"])
            except (InputError, OSError):
                status = "could_not_run"
                execution = {**execution, "generated_bundle_error": "strict_verification_failed"}
                comparison = _compare_inventories(expected_inventory, {"count": 0, "files": {}},
                                                  set(source["inputs"]))
            else:
                generated_bundle_bytes_verified = True
                comparison = _compare_inventories(expected_inventory, actual_inventory,
                                                  set(source["inputs"]))
                status = "reproduced_exact" if comparison["exact_match"] else "not_reproduced"
        report = {
            "schema_version": 1,
            "report_kind": REPRODUCTION_BUNDLE_KIND,
            "source_bundle_kind": source["kind"],
            "source_receipt_sha256": sha256(source["receipt_raw"]),
            "source_plan_sha256": sha256(source["plan_raw"]),
            "entry_point": source["entry_point"],
            "reproduction_status": status,
            "bytes_verified": True,
            "ancestry_resolved": source["verification"]["ancestry_resolved"],
            "stored_package_version": source["receipt"].get("package_version"),
            "current_package_version": __version__,
            "stored_python_version": source["receipt"].get("python_version"),
            "current_python_version": platform.python_version(),
            "implementation_match": source["implementation_match"],
            "implementation": source["implementation"],
            "generated_bundle_bytes_verified": generated_bundle_bytes_verified,
            "expected_inventory": comparison["expected_inventory"],
            "actual_inventory": comparison["actual_inventory"],
            "comparison": comparison,
            "payload_diagnostic": comparison["payload_diagnostic"],
            "execution": execution,
            "scientific_review": "not_established_by_this_tool",
            "biological_measurements": False,
            "physiologically_calibrated": False,
            "human_gestation_prediction": False,
            "interpretation_limits": _INTERPRETATION_LIMITS,
        }
        return _publish_reproduction_report(source, destination, manifest, report)


def _classify_input_error(exc: InputError) -> int:
    if isinstance(exc, VerificationGateError):
        return 4
    if isinstance(exc, TrackedInputMissingError):
        return 3
    return 2


def _runner_main(argv=None) -> int:
    """Trusted process target; arguments are supplied only by _execute_entry_point."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--entry-point", required=True, choices=set(RERUN_ENTRY_POINTS.values()))
    parser.add_argument("--staged", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--repo-root", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        if args.entry_point == "simulate/1":
            from wombmodels.exchange import simulate
            simulate(args.staged / "config.json", args.out)
        elif args.entry_point == "identifiability/1":
            from wombmodels.identifiability import analyze
            analyze(args.staged / "config.json", args.staged / "simulation" / "trajectory.csv", args.out)
        elif args.entry_point == "transport-model/1":
            from wombmodels.developmental_models import simulate_transport
            simulate_transport(args.staged / "config.json", args.out)
        elif args.entry_point == "mechanics-model/1":
            from wombmodels.developmental_models import simulate_mechanics
            simulate_mechanics(args.staged / "config.json", args.out)
        elif args.entry_point == "verify-transport/1":
            from wombmodels.numerical_verification import verify_transport_accuracy
            verify_transport_accuracy(args.staged / "config.json", args.out)
        elif args.entry_point == "verify-mechanics/1":
            from wombmodels.numerical_verification import verify_mechanics_accuracy
            verify_mechanics_accuracy(args.staged / "config.json", args.out)
        elif args.entry_point == "verify-transport-matrix/1":
            from wombmodels.numerical_verification import verify_transport_matrix
            verify_transport_matrix(args.staged / "config.json", args.out)
        elif args.entry_point == "transport-identifiability/1":
            from wombmodels.transport_identifiability import transport_identifiability
            transport_identifiability(args.staged / "config.json", args.out)
        elif args.entry_point == "collection-accounting/1":
            from wombmodels.collection_accounting import collection_accounting
            collection_accounting(args.staged / "config.json", args.out)
        elif args.entry_point == "growth-scaling-model/1":
            from wombmodels.growth_scaling import growth_scaling
            growth_scaling(args.staged / "config.json", args.out)
        elif args.entry_point == "spatial-delivery-model/1":
            from wombmodels.spatial_delivery import spatial_delivery
            spatial_delivery(args.staged / "config.json", args.out)
        elif args.entry_point == "growth-mechanics-model/1":
            from wombmodels.growth_mechanics import growth_mechanics
            growth_mechanics(args.staged / "config.json", args.out)
        elif args.entry_point == "whole-path-twin/1":
            from wombmodels.whole_path_twin import whole_path_twin
            whole_path_twin(args.staged / "config.json", args.out)
        elif args.entry_point == "mechanical-twin-model/1":
            from wombmodels.mechanical_twin import mechanical_twin
            mechanical_twin(args.staged / "config.json", args.out)
        elif args.entry_point == "acquisition-spec-model/1":
            from wombmodels.acquisition_spec import acquisition_spec
            acquisition_spec(args.staged / "config.json", args.out)
        elif args.entry_point == "reciprocal-twin-model/1":
            from wombmodels.reciprocal_twin import reciprocal_twin
            reciprocal_twin(args.staged / "config.json", args.out)
        elif args.entry_point == "sensor-failover-model/1":
            from wombmodels.sensor_failover import sensor_failover
            sensor_failover(args.staged / "config.json", args.out)
        elif args.entry_point == "common-cause-fault-model/1":
            from wombmodels.common_cause_fault import common_cause_fault
            common_cause_fault(args.staged / "config.json", args.out)
        elif args.entry_point == "benchmark-fault-detectors/1":
            from wombmodels.fault_benchmark import MAX_REPLICATES, benchmark_fault_detectors
            bplan, _ = read_json(args.staged / "benchmark_plan.json")
            if (not isinstance(bplan, dict)
                    or set(bplan) != {"schema_version", "replicates", "calibrate_thresholds", "compare_actuator_thresholds"}
                    or type(bplan.get("schema_version")) is not int or bplan["schema_version"] != 1
                    or type(bplan.get("replicates")) is not int or not 1 <= bplan["replicates"] <= MAX_REPLICATES
                    or type(bplan.get("calibrate_thresholds")) is not bool
                    or type(bplan.get("compare_actuator_thresholds")) is not bool
                    or (bplan["calibrate_thresholds"] and bplan["compare_actuator_thresholds"])):
                raise InputError("Staged fault benchmark plan is invalid")
            benchmark_fault_detectors(
                args.staged / "config.json",
                args.out,
                replicates=bplan["replicates"],
                calibrate_thresholds=bplan["calibrate_thresholds"],
                compare_actuator_thresholds=bplan["compare_actuator_thresholds"],
            )
        elif args.entry_point == "benchmark-alarm-persistence/1":
            from wombmodels.alarm_persistence import (
                MAX_REPLICATES as ALARM_MAX_REPLICATES,
                benchmark_alarm_persistence,
            )
            pplan, _ = read_json(args.staged / "persistence_plan.json")
            if (not isinstance(pplan, dict)
                    or set(pplan) != {"schema_version", "replicates"}
                    or type(pplan.get("schema_version")) is not int or pplan["schema_version"] != 1
                    or type(pplan.get("replicates")) is not int
                    or not 1 <= pplan["replicates"] <= ALARM_MAX_REPLICATES):
                raise InputError("Staged alarm persistence benchmark plan is invalid")
            benchmark_alarm_persistence(
                args.staged / "config.json",
                args.out,
                replicates=pplan["replicates"],
            )
        elif args.entry_point == "multi-unit-contention-model/1":
            from wombmodels.multi_unit_contention import _run_experiment as run_multi_unit_contention
            run_multi_unit_contention(args.staged / "config.json", args.out)
        elif args.entry_point == "transition-demand-model/1":
            from wombmodels.transition_demand import transition_demand
            transition_demand(args.staged / "config.json", args.out)
        elif args.entry_point == "station-observability/1":
            from wombmodels.station_observability import station_observability
            station_observability(args.staged / "config.json", args.out)
        elif args.entry_point == "cue-divergence/1":
            from wombmodels.cue_divergence import cue_divergence
            cue_divergence(args.staged / "config.json", args.out)
        elif args.entry_point == "mechanical-cue/1":
            from wombmodels.mechanical_cue import mechanical_cue
            mechanical_cue(args.staged / "config.json", args.out)
        elif args.entry_point == "shunt-redistribution/1":
            from wombmodels.shunt_redistribution import shunt_redistribution
            shunt_redistribution(args.staged / "config.json", args.out)
        elif args.entry_point == "ovine-partial-support/1":
            from wombmodels.ovine_partial_support import ovine_partial_support
            ovine_partial_support(args.staged / "config.json", args.out)
        elif args.entry_point == "ovine-support-extensions/1":
            from wombmodels.ovine_support_extensions import ovine_support_extensions
            ovine_support_extensions(args.staged / "config.json", args.out)
        elif args.entry_point == "ovine-observability/1":
            from wombmodels.ovine_observability import ovine_observability
            ovine_observability(args.staged / "config.json", args.out)
        elif args.entry_point == "ovine-handoff-compatibility/1":
            from wombmodels.ovine_handoff_compatibility import ovine_handoff_compatibility
            ovine_handoff_compatibility(args.staged / "config.json", args.out)
        elif args.entry_point == "platform-requirements-model/1":
            from wombmodels.platform_requirements import platform_requirements
            platform_requirements(args.staged / "config.json", args.staged / "spec", args.out)
        elif args.entry_point == "design-sweep/1":
            from wombmodels.design_sweep import sweep
            sweep_plan, _ = read_json(args.staged / "sweep_plan.json")
            replicates = sweep_plan.get("replicates_per_design") if isinstance(sweep_plan, dict) else None
            if isinstance(replicates, bool) or not isinstance(replicates, int) or not 1 <= replicates <= 20:
                raise InputError("Staged design sweep plan has invalid replicates_per_design")
            sweep(args.staged / "config.json", args.out, replicates=replicates)
        elif args.entry_point == "evidence-report/1":
            from wombmodels.evidence import evidence_report
            evidence_report(args.staged / "ledger.json", args.out)
        elif args.entry_point == "validate-observations/1":
            from wombmodels.observations import observation_report
            observation_report(args.staged / "dataset.json", args.out, source_root=None)
        elif args.entry_point == "audit-mouse-length-splits/1":
            from wombmodels.mouse_length_splits import audit_mouse_length_splits
            audit_mouse_length_splits(args.staged / "dataset.json", args.out)
        elif args.entry_point == "validate-phenotypes/1":
            from wombmodels.phenotype_intake import phenotype_report
            phenotype_report(args.staged / "dataset.json", args.out, source_root=None)
        elif args.entry_point == "schematics/1":
            from wombmodels.schematics import publish_schematic
            publish_schematic(args.staged / "layout.json", args.out)
        elif args.entry_point == "settlement-contribution/1":
            from wombmodels.settlement import emit_settlement_contribution
            emit_settlement_contribution(
                args.staged / "scenario.json",
                args.staged / "habitat_occupancy_fixture.json",
                args.staged / "habitat_farm_water_fixture.json",
                bundle_out=args.out,
            )
        elif args.entry_point == "habitat-occupancy-rollup/1":
            from wombmodels.habitat_occupancy import habitat_occupancy_rollup
            habitat_occupancy_rollup(args.staged / "interface.json", args.out)
        elif args.entry_point in _D29_ENTRY_POINT_VALUES:
            if args.entry_point in _D29_ZERO_TRACKED_INPUT_ENTRY_POINTS:
                repo_root = args.repo_root
            else:
                repo_root = (
                    args.repo_root
                    if args.repo_root is not None
                    else artifacts.resolve_repo_root(Path("."))
                )
            if args.entry_point == "placental-transport-benchmark/1":
                from wombmodels.benchmarks.placental_transport import placental_transport_benchmark
                placental_transport_benchmark(repo_root, args.out)
            elif args.entry_point == "niche-relaxation-benchmark/1":
                from wombmodels.benchmarks.guo_relaxation_audit import niche_relaxation_benchmark
                niche_relaxation_benchmark(args.out, repo_root=repo_root)
            elif args.entry_point == "avascular-diffusion-benchmark/1":
                from wombmodels.benchmarks.avascular_diffusion_audit import avascular_diffusion_benchmark
                avascular_diffusion_benchmark(repo_root, args.out)
            elif args.entry_point == "carbon-partitioning-benchmark/1":
                from wombmodels.benchmarks.carbon_partitioning_audit import carbon_partitioning_benchmark
                carbon_partitioning_benchmark(args.out, repo_root=repo_root)
            elif args.entry_point == "ap-oxygenator-benchmark/1":
                from wombmodels.benchmarks.ap_oxygenator_audit import ap_oxygenator_benchmark
                ap_oxygenator_benchmark(repo_root, args.out)
            elif args.entry_point == "causal-state-estimation-benchmark/1":
                from wombmodels.benchmarks.state_estimation_audit import causal_state_estimation_benchmark
                causal_state_estimation_benchmark(repo_root, args.out)
            elif args.entry_point == "closed-loop-ap-control-benchmark/1":
                from wombmodels.benchmarks.closed_loop_control_audit import closed_loop_ap_control_benchmark
                closed_loop_ap_control_benchmark(repo_root, args.out)
            elif args.entry_point == "benchtop-mcl-audit/1":
                from wombmodels.benchmarks.mcl_benchtop_audit import benchtop_mcl_audit
                benchtop_mcl_audit(repo_root, args.out)
            elif args.entry_point == "vascular-onset-benchmark/1":
                from wombmodels.benchmarks.vascular_onset_audit import vascular_onset_benchmark
                vascular_onset_benchmark(repo_root, args.out)
            elif args.entry_point == "oed-test-matrix-benchmark/1":
                from wombmodels.benchmarks.oed_matrix_audit import oed_test_matrix_benchmark
                oed_test_matrix_benchmark(repo_root, args.out)
            elif args.entry_point == "rtm-audit/1":
                from wombmodels.benchmarks.rtm_audit import rtm_audit
                rtm_audit(repo_root, args.out)
            else:
                raise InputError(f"Unsupported rerun entry point: {args.entry_point}")
        else:
            raise InputError(f"Unsupported rerun entry point: {args.entry_point}")
    except InputError as exc:
        code = _classify_input_error(exc)
        if code == 4:
            print("trusted rerun benchmark verification gate failed", file=sys.stderr)
        elif code == 3:
            print("trusted rerun tracked repository root or input file is missing", file=sys.stderr)
        else:
            print("trusted rerun rejected its staged inputs or destination", file=sys.stderr)
        return code
    except OSError:
        print("trusted rerun encountered an operating system error", file=sys.stderr)
        return 5
    return 0


if __name__ == "__main__":
    raise SystemExit(_runner_main())
