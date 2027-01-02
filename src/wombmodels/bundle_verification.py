"""Verify a published model bundle after it has been copied somewhere else.

The verifier reads only the bundle directory, uses the Python standard library,
and never consults the machine that produced the bundle. It reports three
separate statuses and never merges them:

* ``bytes_verified``    — do the files match the receipt's hashes and sizes?
* ``ancestry_resolved`` — does the recorded parent receipt travel with the
  bundle and match the hash this bundle declares for it?
* ``scientific_review`` — always ``not_established_by_this_tool``.

A fourth status, ``reproduction``, is always ``not_attempted``: verifying bytes
is not rerunning a model. The bundle's reproduction plan records what a rerun
would additionally require.
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import platform
import re
import reprlib
import stat
import tempfile
from collections.abc import Sequence
from itertools import islice
from pathlib import Path

from .artifacts import (
    DIMENSIONAL_BUNDLE_KINDS,
    EMPIRICAL_BENCHMARK_BUNDLE_KINDS,
    MAX_JSON_BYTES,
    SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS,
    InputError,
    decode_json,
    read_json,
    sha256,
)

MAX_FILE_BYTES = 50_000_000
MAX_FILES = 500
_MAX_DIRECTORY_ENTRIES = 2 * MAX_FILES + 1
_MAX_OUTPUT_NAME_LEN = 255
_MAX_UNDECLARED_MESSAGES = 50
_HASH_CHUNK_BYTES = 65_536
SHA256_HEX = re.compile(r"[0-9a-f]{64}")
STATUS_NOT_REVIEWED = "not_established_by_this_tool"
# Names from earlier releases stay listed so bundles published then still verify.
KNOWN_BUNDLE_KINDS = frozenset({
    "research_program_status",
    "machine_schematic",
    "synthetic_exchange_software_fixture",
    "synthetic_exchange_observability_diagnostic",
    "synthetic_bundle_reproduction_check",
    "synthetic_exchange_design_sweep",
    "reviewed_evidence_ledger_report",
    "reviewed_evidence_map",
    "evidence_inventory_audit",
    "developmental_observation_dataset_report",
    "developmental_observation_intake",
    "mouse_embryo_length_split_audit",
    "specimen_phenotype_intake",
    "published_endpoint_source_audit",
    "functional_readout_source_audit",
    "native_placental_source_recovery",
    "human_placental_perfusion_observation_audit",
    "niche_mechanics_development_source_audit",
    "yolk_sac_functional_source_audit",
    "developmental_boundary_source_linkage_audit",
    "early_interface_source_linkage_audit",
    "dimensionless_transport_theory",
    "dimensionless_transport_identifiability",
    "dimensionless_collection_accounting",
    "dimensionless_mechanics_theory",
    "dimensionless_transport_numerical_verification",
    "dimensionless_transport_regime_matrix_verification",
    "dimensionless_transport_parameter_matrix_numerical_verification",
    "dimensionless_mechanics_numerical_verification",
    "dimensionless_growth_scaling_theory",
    "dimensionless_spatial_delivery_theory",
    "dimensionless_whole_path_twin",
    "dimensionless_growth_mechanics_theory",
    "dimensionless_mechanical_twin",
    "dimensionless_reciprocal_twin",
    "dimensionless_sensor_failover",
    "dimensionless_common_cause_fault",
    "dimensionless_fault_detector_benchmark",
    "dimensionless_alarm_persistence_benchmark",
    "dimensionless_twin_3d_visualization",
    "dimensionless_acquisition_spec",
    "dimensionless_platform_requirements",
    "dimensionless_multi_unit_contention",
    "dimensionless_transition_demand",
    "dimensionless_station_observability",
    "dimensionless_cue_divergence",
    "dimensionless_mechanical_cue",
    "dimensionless_shunt_redistribution",
    "dimensionless_measurement_ledger",
    "dimensionless_habitat_support_interface",
    "dimensionless_habitat_multichannel_stress",
    "dimensionless_habitat_duty_cycle_sweep",
    "dimensionless_habitat_occupancy_rollup",
    "dimensionless_settlement_perfusion_bridge",
}) | DIMENSIONAL_BUNDLE_KINDS
DIMENSIONLESS_BUNDLE_KINDS = frozenset({
    "synthetic_exchange_software_fixture",
    "synthetic_exchange_observability_diagnostic",
    "synthetic_bundle_reproduction_check",
    "synthetic_exchange_design_sweep",
    "dimensionless_transport_theory",
    "dimensionless_transport_identifiability",
    "dimensionless_collection_accounting",
    "dimensionless_mechanics_theory",
    "dimensionless_transport_numerical_verification",
    "dimensionless_transport_regime_matrix_verification",
    "dimensionless_transport_parameter_matrix_numerical_verification",
    "dimensionless_mechanics_numerical_verification",
    "dimensionless_growth_scaling_theory",
    "dimensionless_spatial_delivery_theory",
    "dimensionless_whole_path_twin",
    "dimensionless_growth_mechanics_theory",
    "dimensionless_mechanical_twin",
    "dimensionless_reciprocal_twin",
    "dimensionless_sensor_failover",
    "dimensionless_common_cause_fault",
    "dimensionless_fault_detector_benchmark",
    "dimensionless_alarm_persistence_benchmark",
    "dimensionless_twin_3d_visualization",
    "dimensionless_acquisition_spec",
    "dimensionless_platform_requirements",
    "dimensionless_multi_unit_contention",
    "dimensionless_transition_demand",
    "dimensionless_station_observability",
    "dimensionless_cue_divergence",
    "dimensionless_mechanical_cue",
    "dimensionless_shunt_redistribution",
    "dimensionless_measurement_ledger",
    "dimensionless_habitat_support_interface",
    "dimensionless_habitat_multichannel_stress",
    "dimensionless_habitat_duty_cycle_sweep",
    "dimensionless_habitat_occupancy_rollup",
    "dimensionless_settlement_perfusion_bridge",
})


def _is_valid_output_name(name: object) -> bool:
    if not isinstance(name, str) or not name or len(name) > _MAX_OUTPUT_NAME_LEN:
        return False
    if "/" in name or "\\" in name:
        return False
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in name):
        return False
    return Path(name).name == name and name not in {".", "..", "receipt.json"}


def _receipt_structure_errors(receipt: dict) -> list[str]:
    errors = []
    if type(receipt.get("schema_version")) is not int or receipt["schema_version"] != 1:
        errors.append("receipt schema_version must be 1")
    kind = receipt.get("bundle_kind")
    if not isinstance(kind, str) or not kind:
        errors.append("receipt bundle_kind must be a non-empty string")
    for field in ("package_version", "python_version"):
        if not isinstance(receipt.get(field), str) or not receipt[field]:
            errors.append(f"receipt {field} must be a non-empty string")
    input_hash = receipt.get("input_sha256")
    if not isinstance(input_hash, str) or not SHA256_HEX.fullmatch(input_hash):
        errors.append("receipt input_sha256 must be a lowercase hexadecimal SHA-256 digest")
    implementation = receipt.get("implementation_sha256")
    if not isinstance(implementation, dict) or not implementation:
        errors.append("receipt implementation_sha256 must record the publishing implementation")
    elif len(implementation) > MAX_FILES:
        errors.append(f"receipt implementation_sha256 declares more than {MAX_FILES} entries")
    else:
        bad_impl_count = 0
        omitted_impl = 0
        for source, digest in implementation.items():
            if not isinstance(digest, str) or not SHA256_HEX.fullmatch(digest):
                if bad_impl_count < _MAX_CHECK_ITEM_ERRORS:
                    errors.append(
                        f"receipt implementation_sha256 has a malformed digest for {_preview_value(source)}"
                    )
                    bad_impl_count += 1
                else:
                    omitted_impl += 1
        if omitted_impl:
            errors.append(
                f"receipt implementation_sha256 has additional malformed digests ({omitted_impl} omitted)"
            )
    outputs = receipt.get("outputs")
    if not isinstance(outputs, dict) or not outputs:
        errors.append("receipt outputs must list at least one file")
        return errors
    if len(outputs) > MAX_FILES:
        errors.append(f"receipt declares more than {MAX_FILES} outputs")
        return errors
    for name, entry in sorted(outputs.items()):
        if not _is_valid_output_name(name):
            errors.append(f"receipt output name is not a simple filename: {_preview_value(name)}")
            continue
        if not isinstance(entry, dict):
            errors.append(f"receipt output {_preview_value(name)} must be an object")
            continue
        if not isinstance(entry.get("sha256"), str) or not SHA256_HEX.fullmatch(entry["sha256"]):
            errors.append(f"receipt output {_preview_value(name)} needs a 64-character sha256")
        if type(entry.get("size_bytes")) is not int or entry["size_bytes"] < 0:
            errors.append(f"receipt output {_preview_value(name)} needs a byte count")
    return errors


_PLACENTAL_KIND = "dimensional_placental_transport_benchmark"
_NICHE_KIND = "dimensional_niche_relaxation_benchmark"
_AVASCULAR_KIND = "dimensional_avascular_diffusion_benchmark"
_CARBON_KIND = "dimensional_carbon_partitioning_benchmark"
_AP_OXY_KIND = "dimensional_ap_oxygenator_benchmark"
_STATE_EST_KIND = "dimensional_causal_state_estimation_benchmark"
_CLOSED_LOOP_KIND = "dimensional_closed_loop_ap_control_benchmark"
_BENCHTOP_MCL_KIND = "dimensional_benchtop_mcl_audit"
_VASCULAR_ONSET_KIND = "dimensional_vascular_onset_benchmark"
_OED_MATRIX_KIND = "dimensional_oed_test_matrix_benchmark"
_RTM_AUDIT_KIND = "engineering_requirements_traceability_audit"
_GATE_REPORTS = {
    _PLACENTAL_KIND: (
        "placental_transport_report.json",
        "all_verification_gates_passed",
        "verification_suite",
    ),
    _NICHE_KIND: (
        "niche_relaxation_report.json",
        "all_verification_gates_passed",
        "verification_suite",
    ),
    _AP_OXY_KIND: (
        "ap_oxygenator_report.json",
        "all_verification_gates_passed",
        "verification_suite",
    ),
    _STATE_EST_KIND: (
        "state_estimation_report.json",
        "all_verification_gates_passed",
        "verification_suite",
    ),
    _CLOSED_LOOP_KIND: (
        "closed_loop_ap_control_report.json",
        "all_verification_gates_passed",
        "verification_suite",
    ),
    _BENCHTOP_MCL_KIND: (
        "benchtop_mcl_report.json",
        "all_verification_gates_passed",
        "verification_suite",
    ),
    _VASCULAR_ONSET_KIND: (
        "vascular_onset_report.json",
        "all_verification_gates_passed",
        "verification_suite",
    ),
    _OED_MATRIX_KIND: (
        "oed_matrix_report.json",
        "all_verification_gates_passed",
        "verification_suite",
    ),
    _RTM_AUDIT_KIND: (
        "rtm_report.json",
        "all_verification_gates_passed",
        "verification_suite",
    ),
    _CARBON_KIND: (
        "carbon_partitioning_report.json",
        "all_identifiability_theorems_passed",
        "clean_checkout_identifiability_suite",
    ),
    _AVASCULAR_KIND: (
        "avascular_diffusion_report.json",
        "all_analytic_verifications_passed",
        "analytic_verification",
    ),
}
_GATE_REPORT_NAMES = frozenset(report for report, _, _ in _GATE_REPORTS.values())
_CHECKLIST_GATE_CASES = {
    _PLACENTAL_KIND: frozenset({
        "faure_bardon_ftr_identity",
        "eliesen_closed_circuit_conservation",
        "mandelbrot_closed_circuit_conservation",
        "ashley_4part_mass_conservation",
    }),
    _NICHE_KIND: frozenset({
        "prony2_ramp_analytic_accuracy",
        "kww_ramp_quadrature_convergence",
        "synthetic_recovery_4of4_bic_and_rmse",
        "poroelastic_vs_window_truncation_scaling",
    }),
    _AP_OXY_KIND: frozenset({
        "linear_henry_ntu_rk4_o4_convergence",
        "coupled_gas_mass_conservation",
        "hill_bohr_and_davenport_haldane_inversion",
        "poiseuille_vaa_halving_and_allometric_scaling",
        "hemolysis_subdivision_invariance_and_nih_units",
        "pareto_frontier_dominance_invariant",
    }),
    _STATE_EST_KIND: frozenset({
        "linear_gaussian_ekf_ukf_exact_kalman_equivalence",
        "fim_rank_progression_2_3_3_4_and_crlb",
        "ekf_ukf_covariance_psd_and_calibration",
        "sensor_dropout_crlb_and_rmse_degradation",
        "cross_sectional_dataset_eligibility_rejection",
        "real_tracked_perfusion_ekf_ukf_convergence",
    }),
    _CLOSED_LOOP_KIND: frozenset({
        "zero_control_reduces_to_t37_t39_exact",
        "observer_separation_full_beats_bulk_on_hidden_faults",
        "pump_assist_hemolysis_and_steal_tradeoff_monotone",
        "sensor_bias_failover_bounds_windup_vs_reactive_pi",
        "handoff_closed_loop_shaping_preserves_conservation_and_ordering",
        "safety_bounds_and_non_clinical_guardrails_enforced",
    }),
    _BENCHTOP_MCL_KIND: frozenset({
        "hb0_henry_ntu_matches_module_3a_exact",
        "zero_lag_deadtime_exact_reduction_and_lag_compensation",
        "m22_csv_ingestion_empirical_noise_and_ekf_audit",
        "t29_common_cause_and_actuator_offset_separation",
        "m15_continuity_transients_monotone_and_attributed",
        "adversarial_inputs_and_non_clinical_guardrails_enforced",
    }),
    _OED_MATRIX_KIND: frozenset({
        "fim_eigen_and_oed_monotonicity_exact",
        "mod_1b_and_2a_discrimination_walls_verified",
        "mod_2b_panel_rank_5_and_glutamate_separation_verified",
        "mod_3a_mock_loop_separation_and_astm_draw_bound_verified",
        "mod_3b_3c_greedy_sensor_curve_t39_knots_and_ar1_k3_verified",
        "non_clinical_guardrails_and_adversarial_rejection_enforced",
    }),
    _RTM_AUDIT_KIND: frozenset({
        "roadmap_alignment_and_zero_gate_advancement",
        "three_tier_verification_split_enforced",
        "mapped_artifacts_bundles_and_wave_fg_receipts_verified",
        "schematic_vs_observability_drift_detected_and_isolation_verified",
        "unpriced_channel_ledger_and_dual_role_contract_verified",
        "non_clinical_guardrails_and_tamper_resistance_enforced",
    }),
}
_CHECKLIST_SUITE_KEYS = frozenset({"all_passed", "failed_cases", "checks"})
_VASCULAR_ONSET_CHECK_IDS = frozenset({
    "zero_flow_reduces_to_module_2a_krogh_exact",
    "renkin_crone_axial_rk4_fourth_order",
    "murray_law_minimum_dissipation_stationary",
    "coupled_mass_and_carbon_conservation",
    "starling_edema_and_shear_window_monotone",
    "species_separation_and_non_clinical_guardrails_enforced",
})
_VASCULAR_ONSET_SUITE_KEYS = frozenset({"all_passed", "failed_checks", "check_ids", "checks"})
_CARBON_THEOREM_IDS = frozenset({
    "T1_flux_scale_invariance",
    "T2_kinetic_turnover_pool_confounding",
    "T3_pre_vs_post_akgdh_confounding_without_glutamate",
    "T4_spectral_conditioning_and_profile_bounds",
    "T5_synthetic_recovery_and_nuisance_bands",
})
_CARBON_SUITE_KEYS = frozenset({"all_passed", "failed_cases", "n_theorems", "theorems"})
_AVASCULAR_SUITE_ROW_COUNTS = {
    "zeroth_order": 3,
    "first_order_sphere": 4,
    "first_order_cylinder": 4,
    "krogh_erlang_cylinder": 4,
    "transient_crank_nicolson_sphere": 3,
}
_AVASCULAR_SUITE_SIDE_KEYS = frozenset({"all_passed", "failed_cases", "thresholds"})


_MAX_CHECK_ITEM_ERRORS = 5

_BOUNDED_REPR = reprlib.Repr()
_BOUNDED_REPR.maxlevel = 3
_BOUNDED_REPR.maxdict = 4
_BOUNDED_REPR.maxlist = 4
_BOUNDED_REPR.maxtuple = 4
_BOUNDED_REPR.maxset = 4
_BOUNDED_REPR.maxfrozenset = 4
_BOUNDED_REPR.maxdeque = 4
_BOUNDED_REPR.maxarray = 4
_BOUNDED_REPR.maxstring = 80
_BOUNDED_REPR.maxlong = 40
_BOUNDED_REPR.maxother = 80


def _preview_value(value: object, *, max_len: int = 80) -> str:
    if isinstance(value, str):
        pre_truncated = len(value) > max_len
        rendered = repr(value[: max_len + 1])
    else:
        pre_truncated = False
        rendered = _BOUNDED_REPR.repr(value)
    rendered = " ".join(rendered.splitlines())
    if len(rendered) > max_len:
        return rendered[: max(0, max_len - 3)] + "..."
    if pre_truncated and not rendered.endswith("..."):
        return rendered[: max(0, max_len - 3)] + "..."
    return rendered


def _report_safe_text(value: str) -> str:
    """Replace lone surrogate code points, such as undecodable filesystem bytes."""
    return "".join(
        "\ufffd" if 0xD800 <= ord(ch) <= 0xDFFF else ch
        for ch in value
    )


def _preview_text(value: object, *, max_len: int = 64) -> str:
    if isinstance(value, str):
        sample_limit = max(max_len * 4, max_len + 1)
        pre_truncated = len(value) > sample_limit
        raw = _report_safe_text(value[:sample_limit])
    else:
        pre_truncated = False
        raw = _BOUNDED_REPR.repr(value)
    cleaned = "".join(
        ch if ord(ch) >= 0x20 and ord(ch) != 0x7F else " "
        for ch in raw
    )
    rendered = " ".join(cleaned.split())
    if len(rendered) > max_len:
        return rendered[: max(0, max_len - 3)] + "..."
    if pre_truncated:
        if not rendered:
            return "..."
        return rendered[: max(0, max_len - 3)] + "..."
    return rendered


def _preview_sequence(
    items: Sequence[object],
    *,
    max_items: int = 5,
    max_item_len: int = 64,
    quoted: bool = True,
    brackets: bool = True,
) -> str:
    formatter = _preview_value if quoted else _preview_text
    parts = [formatter(item, max_len=max_item_len) for item in items[:max_items]]
    extra = "" if len(items) <= max_items else f" (+{len(items) - max_items} more)"
    body = ", ".join(parts)
    return f"[{body}]{extra}" if brackets else f"{body}{extra}"


def _suite_row_failures(suite: dict) -> tuple[list[str], int]:
    """Return case-row labels whose recorded verdict is not ``True``, and a row count.

    Row containers in published reports are lists of case objects (avascular) or
    objects of theorem objects (carbon); scalar side fields are ignored.
    """
    offenders: list[str] = []
    rows = 0
    for key, value in suite.items():
        if key in {"all_passed", "failed_cases", "failed_checks", "check_ids"}:
            continue
        if isinstance(value, dict):
            candidates = [value] if "passed" in value else [
                row for row in value.values() if isinstance(row, dict)]
        elif isinstance(value, list):
            candidates = value
        else:
            continue
        rows += len(candidates)
        for row in candidates:
            if not isinstance(row, dict):
                offenders.append(
                    _preview_text(key, max_len=64) if len(offenders) < _MAX_CHECK_ITEM_ERRORS else ""
                )
            elif row.get("passed") is not True:
                if len(offenders) < _MAX_CHECK_ITEM_ERRORS:
                    offenders.append(
                        _preview_text(
                            row.get("case") or row.get("check_id") or row.get("theorem_id") or key,
                            max_len=64,
                        )
                    )
                else:
                    offenders.append("")
    return offenders, rows


def _suite_shape_errors(kind: str, report_name: str, suite_name: str, suite: dict) -> list[str]:
    """Check the pinned evidence shape so deleted rows cannot pass as a smaller clean suite."""
    errors = []
    if kind in _CHECKLIST_GATE_CASES:
        expected_cases = _CHECKLIST_GATE_CASES[kind]
        unexpected_suite_keys = sorted(set(suite) - _CHECKLIST_SUITE_KEYS)
        if unexpected_suite_keys:
            errors.append(
                f"{report_name} {suite_name} has unexpected suite keys "
                f"{_preview_sequence(unexpected_suite_keys)}"
            )
        if "failed_cases" not in suite or not isinstance(suite.get("failed_cases"), list):
            errors.append(
                f"{report_name} {suite_name}.failed_cases must be a list "
                f"(observed {type(suite.get('failed_cases')).__name__ if 'failed_cases' in suite else 'missing'})")
        checks = suite.get("checks")
        if not isinstance(checks, list):
            errors.append(
                f"{report_name} {suite_name}.checks must be a list of check objects "
                f"(observed {type(checks).__name__})")
            return errors
        seen_cases: list[str] = []
        item_errors = 0
        omitted_item_errors = False
        for idx, item in enumerate(checks):
            if not isinstance(item, dict):
                if item_errors < _MAX_CHECK_ITEM_ERRORS:
                    errors.append(
                        f"{report_name} {suite_name}.checks[{idx}] must be an object "
                        f"(observed {type(item).__name__})"
                    )
                    item_errors += 1
                else:
                    omitted_item_errors = True
                continue
            cid = item.get("case")
            if not isinstance(cid, str) or not cid:
                if item_errors < _MAX_CHECK_ITEM_ERRORS:
                    errors.append(f"{report_name} {suite_name}.checks[{idx}] must declare string case")
                    item_errors += 1
                else:
                    omitted_item_errors = True
                continue
            if "passed" not in item:
                if item_errors < _MAX_CHECK_ITEM_ERRORS:
                    errors.append(
                        f"{report_name} {suite_name}.checks.{_preview_value(cid)} must declare a passed verdict"
                    )
                    item_errors += 1
                else:
                    omitted_item_errors = True
            seen_cases.append(cid)
        if omitted_item_errors:
            errors.append(f"{report_name} {suite_name}.checks: additional invalid check entries omitted")
        if len(seen_cases) != len(set(seen_cases)):
            errors.append(f"{report_name} {suite_name}.checks contains duplicate case ids")
        missing = sorted(expected_cases - set(seen_cases))
        extra = sorted(set(seen_cases) - expected_cases)
        if missing or extra:
            errors.append(
                f"{report_name} {suite_name}.checks case ids must match pinned cases "
                f"(missing {_preview_sequence(missing)}, unexpected {_preview_sequence(extra)})"
            )
        return errors
    if kind == _VASCULAR_ONSET_KIND:
        unexpected_suite_keys = sorted(set(suite) - _VASCULAR_ONSET_SUITE_KEYS)
        if unexpected_suite_keys:
            errors.append(
                f"{report_name} {suite_name} has unexpected suite keys "
                f"{_preview_sequence(unexpected_suite_keys)}"
            )
        if "failed_checks" not in suite or not isinstance(suite.get("failed_checks"), list):
            errors.append(
                f"{report_name} {suite_name}.failed_checks must be a list "
                f"(observed {type(suite.get('failed_checks')).__name__ if 'failed_checks' in suite else 'missing'})"
            )
        declared_ids = suite.get("check_ids")
        if (
            not isinstance(declared_ids, list)
            or not all(isinstance(cid, str) and cid for cid in declared_ids)
            or len(declared_ids) != len(set(declared_ids))
            or set(declared_ids) != _VASCULAR_ONSET_CHECK_IDS
        ):
            errors.append(
                f"{report_name} {suite_name}.check_ids must match the six pinned check ids"
            )
        checks = suite.get("checks")
        if not isinstance(checks, list):
            errors.append(
                f"{report_name} {suite_name}.checks must be a list of check objects "
                f"(observed {type(checks).__name__})"
            )
            return errors
        seen_ids: list[str] = []
        item_errors = 0
        omitted_item_errors = False
        for idx, item in enumerate(checks):
            if not isinstance(item, dict):
                if item_errors < _MAX_CHECK_ITEM_ERRORS:
                    errors.append(
                        f"{report_name} {suite_name}.checks[{idx}] must be an object "
                        f"(observed {type(item).__name__})"
                    )
                    item_errors += 1
                else:
                    omitted_item_errors = True
                continue
            cid = item.get("check_id")
            if not isinstance(cid, str) or not cid:
                if item_errors < _MAX_CHECK_ITEM_ERRORS:
                    errors.append(f"{report_name} {suite_name}.checks[{idx}] must declare string check_id")
                    item_errors += 1
                else:
                    omitted_item_errors = True
                continue
            if "passed" not in item:
                if item_errors < _MAX_CHECK_ITEM_ERRORS:
                    errors.append(
                        f"{report_name} {suite_name}.checks.{_preview_value(cid)} must declare a passed verdict"
                    )
                    item_errors += 1
                else:
                    omitted_item_errors = True
            seen_ids.append(cid)
        if omitted_item_errors:
            errors.append(f"{report_name} {suite_name}.checks: additional invalid check entries omitted")
        if len(seen_ids) != len(set(seen_ids)):
            errors.append(f"{report_name} {suite_name}.checks contains duplicate check_id entries")
        missing = sorted(_VASCULAR_ONSET_CHECK_IDS - set(seen_ids))
        extra = sorted(set(seen_ids) - _VASCULAR_ONSET_CHECK_IDS)
        if missing or extra:
            errors.append(
                f"{report_name} {suite_name}.checks check_id values must match pinned cases "
                f"(missing {_preview_sequence(missing)}, unexpected {_preview_sequence(extra)})"
            )
        return errors
    if kind == _CARBON_KIND:
        theorems = suite.get("theorems")
        if not isinstance(theorems, dict):
            errors.append(
                f"{report_name} {suite_name}.theorems must be an object keyed by theorem ids "
                f"(observed {type(theorems).__name__})")
        else:
            missing = sorted(_CARBON_THEOREM_IDS - set(theorems))
            extra = sorted(set(theorems) - _CARBON_THEOREM_IDS)
            if missing or extra:
                errors.append(
                    f"{report_name} {suite_name}.theorems theorem ids must be exactly the five pinned ids "
                    f"(missing {_preview_sequence(missing)}, unexpected {_preview_sequence(extra)})"
                )
            for theorem_id in sorted(_CARBON_THEOREM_IDS & set(theorems)):
                value = theorems[theorem_id]
                if not isinstance(value, dict):
                    errors.append(
                        f"{report_name} {suite_name}.theorems.{theorem_id} must be an object "
                        f"with a passed verdict (observed {type(value).__name__})")
                    continue
                if "passed" not in value:
                    errors.append(
                        f"{report_name} {suite_name}.theorems.{theorem_id} must be an object "
                        f"with a passed verdict")
                if value.get("theorem_id") != theorem_id:
                    errors.append(
                        f"{report_name} {suite_name}.theorems.{theorem_id}.theorem_id must equal {theorem_id}")
        unexpected_suite_keys = sorted(set(suite) - _CARBON_SUITE_KEYS)
        if unexpected_suite_keys:
            errors.append(
                f"{report_name} {suite_name} has unexpected suite keys "
                f"{_preview_sequence(unexpected_suite_keys)}"
            )
        n_theorems = suite.get("n_theorems")
        if type(n_theorems) is not int or n_theorems != 5:
            errors.append(
                f"{report_name} {suite_name}.n_theorems must be 5 (observed {_preview_value(n_theorems)})"
            )
        return errors
    observed = [key for key in suite if key not in _AVASCULAR_SUITE_SIDE_KEYS]
    missing = sorted(set(_AVASCULAR_SUITE_ROW_COUNTS) - set(observed))
    extra = sorted(set(observed) - set(_AVASCULAR_SUITE_ROW_COUNTS))
    if missing or extra:
        errors.append(
            f"{report_name} {suite_name} suite keys must be exactly the five analytic row containers "
            f"(missing {_preview_sequence(missing)}, unexpected {_preview_sequence(extra)})"
        )
    for case, expected in _AVASCULAR_SUITE_ROW_COUNTS.items():
        value = suite.get(case)
        if not isinstance(value, list):
            errors.append(f"{report_name} {suite_name}.{case} row container must be a list")
        elif len(value) != expected:
            errors.append(
                f"{report_name} {suite_name}.{case} row counts must be {expected} (observed {len(value)})")
    return errors


def _is_pre_wave_d_implementation(implementation_sha256: object) -> bool:
    """Return True when a non-empty implementation hash map predates Wave D (no engineering/ keys)."""
    return (
        isinstance(implementation_sha256, dict)
        and bool(implementation_sha256)
        and not any(
            isinstance(key, str) and key.startswith("src/wombmodels/engineering/")
            for key in implementation_sha256
        )
    )


def _legacy_pre_wave_d_gate_message(
    report_name: str,
    flag_name: str,
    suite_name: str,
    *,
    strict: bool = False,
) -> str:
    if strict:
        return (
            f"{report_name} predates Wave D verification gate fields "
            f"({flag_name}, {suite_name}); --strict requires Wave D published verification gates "
            "(regenerate with the benchmark command in reproduction_plan.json to publish Wave D "
            "verification gates, or omit --strict)"
        )
    return (
        f"{report_name} predates Wave D verification gate fields "
        f"({flag_name}, {suite_name}); legacy compatibility warning only"
    )


def _gate_report_readiness_errors(
    report_name: str,
    outputs: dict,
    files: dict,
    decoded_reports: dict[str, dict] | None,
) -> tuple[list[str], dict | None]:
    """Validate that a benchmark gate report exists, is hash-verified, and decodes to a JSON dict."""
    errors: list[str] = []
    if report_name not in outputs:
        errors.append(
            f"benchmark gate report {report_name} is missing: receipt outputs do not declare it"
        )
        return errors, None
    result = files.get(report_name)
    if result is None:
        errors.append(f"declared benchmark gate report {report_name} has no verification result")
        return errors, None
    if result.get("symlink"):
        errors.append(f"benchmark gate report {report_name} is a symlink")
        return errors, None
    if not result.get("present"):
        errors.append(f"benchmark gate report {report_name} is missing from the bundle")
        return errors, None
    if result.get("read") is False:
        if result.get("read_reason") == "too_large":
            errors.append(f"benchmark gate report {report_name} exceeds the read limit")
        else:
            errors.append(f"benchmark gate report {report_name} is not readable from disk")
        return errors, None
    if not result.get("hash_match"):
        errors.append(f"benchmark gate report {report_name} bytes do not match the receipt hash")
    if not result.get("size_match"):
        errors.append(f"benchmark gate report {report_name} byte count does not match the receipt")
    if not (result.get("hash_match") and result.get("size_match")):
        return errors, None
    report = (decoded_reports or {}).get(report_name)
    if not isinstance(report, dict):
        errors.append(f"benchmark gate report {report_name} is hash-verified but not bounded readable JSON")
        return errors, None
    return errors, report


def _published_gate_errors(
        kind: str, metadata: dict, outputs: dict, files: dict,
        warnings: list[str], *, strict: bool = False,
        allow_legacy_pre_wave_d_gates: bool = False,
        decoded_reports: dict[str, dict] | None = None,
        implementation_sha256: object = None) -> list[str]:
    """Check a benchmark's receipt gate against the hash-pinned report that records it.

    The receipt flag alone is metadata a forger can flip. A gated bundle must
    declare its report, carry matching bytes, agree on its kind, preserve the
    pinned suite shape, and embed consistent verdicts in the report's suite, its
    top-level flag, and receipt metadata. Bytes are decoded from the read
    performed by the output loop, never reopened.
    """
    errors = []
    if not isinstance(kind, str) or kind not in _GATE_REPORTS:
        for report_name in sorted(_GATE_REPORT_NAMES & set(outputs)):
            errors.append(
                f"receipt bundle_kind {_preview_value(kind)} is not a gated benchmark kind "
                f"but receipt outputs declare gate report {report_name}")
        return errors
    report_name, flag_name, suite_name = _GATE_REPORTS[kind]
    predates_wave_d = (
        kind in {_PLACENTAL_KIND, _NICHE_KIND}
        and _is_pre_wave_d_implementation(implementation_sha256)
    )
    meta_flag_missing = flag_name not in metadata
    flag_present = not meta_flag_missing
    flag = None
    if meta_flag_missing:
        if not predates_wave_d:
            errors.append(f"receipt metadata {flag_name} must be true but the key is missing")
    else:
        flag = metadata[flag_name]
        if flag is not True:
            errors.append(
                f"receipt metadata {flag_name} must be true (observed {_preview_value(flag)})"
            )

    def _fail_with_missing_meta_if_pending() -> list[str]:
        if meta_flag_missing and predates_wave_d:
            errors.append(f"receipt metadata {flag_name} must be true but the key is missing")
        return errors

    readiness_errors, report = _gate_report_readiness_errors(
        report_name, outputs, files, decoded_reports
    )
    if readiness_errors or report is None:
        errors.extend(readiness_errors)
        return _fail_with_missing_meta_if_pending()
    report_bundle_kind = report.get("bundle_kind")
    report_alt_kind = report.get("kind")
    report_kind = report_bundle_kind if "bundle_kind" in report else report_alt_kind
    if report_kind != kind:
        errors.append(
            f"benchmark gate report {report_name} kind {_preview_value(report_kind)} "
            f"does not match receipt bundle_kind {_preview_value(kind)}"
        )
    conflicting_kinds = "bundle_kind" in report and "kind" in report and report_bundle_kind != report_alt_kind
    if conflicting_kinds:
        errors.append(
            f"benchmark gate report {report_name} has conflicting bundle_kind "
            f"{_preview_value(report_bundle_kind)} vs kind {_preview_value(report_alt_kind)}"
        )
    if (
        predates_wave_d
        and meta_flag_missing
        and report_kind == kind
        and not conflicting_kinds
        and suite_name not in report
        and flag_name not in report
    ):
        require_wave_d_gates = strict and not allow_legacy_pre_wave_d_gates
        message = _legacy_pre_wave_d_gate_message(
            report_name, flag_name, suite_name, strict=require_wave_d_gates
        )
        (errors if require_wave_d_gates else warnings).append(message)
        return errors
    if meta_flag_missing and predates_wave_d:
        errors.append(f"receipt metadata {flag_name} must be true but the key is missing")
    suite = report.get(suite_name)
    if not isinstance(suite, dict):
        errors.append(f"{report_name} has no object field {suite_name}")
        return errors
    errors.extend(_suite_shape_errors(kind, report_name, suite_name, suite))
    suite_passed = suite.get("all_passed")
    if suite_passed is not True:
        errors.append(
            f"{report_name} {suite_name}.all_passed must be true (observed {_preview_value(suite_passed)})"
        )
    if flag_present and suite_passed != flag:
        errors.append(
            f"{report_name} {suite_name}.all_passed disagrees with receipt metadata {flag_name} "
            f"({_preview_value(suite_passed)} vs {_preview_value(flag)})")
    if "failed_cases" in suite:
        failed_cases_val = suite["failed_cases"]
        if not isinstance(failed_cases_val, list):
            if kind not in _CHECKLIST_GATE_CASES:
                errors.append(
                    f"{report_name} {suite_name}.failed_cases must be empty "
                    f"(observed {type(failed_cases_val).__name__})")
        elif failed_cases_val:
            errors.append(
                f"{report_name} {suite_name}.failed_cases must be empty "
                f"(observed {_preview_sequence(failed_cases_val, max_items=5, max_item_len=80)})")
    if "failed_checks" in suite:
        failed_checks_val = suite["failed_checks"]
        if not isinstance(failed_checks_val, list):
            if kind != _VASCULAR_ONSET_KIND:
                errors.append(
                    f"{report_name} {suite_name}.failed_checks must be empty "
                    f"(observed {type(failed_checks_val).__name__})")
        elif failed_checks_val:
            errors.append(
                f"{report_name} {suite_name}.failed_checks must be empty "
                f"(observed {_preview_sequence(failed_checks_val, max_items=5, max_item_len=80)})")
    offenders, rows = _suite_row_failures(suite)
    if not rows:
        errors.append(f"{report_name} {suite_name} records no case rows")
    elif offenders:
        errors.append(
            f"{report_name} {suite_name} has rows without passed true: "
            f"{_preview_sequence(offenders, max_items=5, max_item_len=64, quoted=False, brackets=False)}"
        )
    if flag_name not in report:
        message = (
            f"{report_name} {flag_name} is missing: the report predates the flag or it was stripped")
        (errors if strict else warnings).append(message)
    else:
        top = report[flag_name]
        if top is not True:
            errors.append(f"{report_name} {flag_name} must be true (observed {_preview_value(top)})")
        if suite_passed is not None and top != suite_passed:
            errors.append(
                f"{report_name} {flag_name} disagrees with {suite_name}.all_passed "
                f"({_preview_value(top)} vs {_preview_value(suite_passed)})")
    return errors


_ORIGINAL_PATH_READ_BYTES = Path.read_bytes


def _hash_bundle_output_stream(
    path: Path,
    *,
    buffer_json: bool,
) -> tuple[str, dict, bytes | None]:
    """Safely open and stream-hash one declared output without following symlinks or blocking on FIFOs."""
    if path.is_symlink():
        return "symlink", {"present": False, "symlink": True}, None
    if type(path).read_bytes is not _ORIGINAL_PATH_READ_BYTES:
        if not path.is_file():
            return "missing", {"present": False}, None
        try:
            size = path.stat().st_size
        except OSError:
            return "read_error", {"present": True, "read": False, "read_reason": "read_error"}, None
        if size > MAX_FILE_BYTES:
            return (
                "too_large",
                {"present": True, "bytes": size, "read": False, "read_reason": "too_large"},
                None,
            )
        try:
            raw = path.read_bytes()
        except OSError:
            return "read_error", {"present": True, "read": False, "read_reason": "read_error"}, None
        if len(raw) > MAX_FILE_BYTES:
            return (
                "too_large",
                {"present": True, "bytes": len(raw), "read": False, "read_reason": "too_large"},
                None,
            )
        json_raw = raw if (buffer_json and len(raw) <= MAX_JSON_BYTES) else None
        return "ok", {"present": True, "bytes": len(raw), "sha256": sha256(raw)}, json_raw
    open_flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    try:
        fd = os.open(os.fspath(path), open_flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            return "symlink", {"present": False, "symlink": True}, None
        if exc.errno in (errno.ENOENT, errno.ENOTDIR, errno.EISDIR) or (
            os.name == "nt" and exc.errno == errno.EACCES and path.is_dir()
        ):
            return "missing", {"present": False}, None
        return "read_error", {"present": True, "read": False, "read_reason": "read_error"}, None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            os.close(fd)
            return "missing", {"present": False}, None
        if st.st_size > MAX_FILE_BYTES:
            os.close(fd)
            return (
                "too_large",
                {"present": True, "bytes": st.st_size, "read": False, "read_reason": "too_large"},
                None,
            )
    except OSError:
        os.close(fd)
        return "read_error", {"present": True, "read": False, "read_reason": "read_error"}, None

    hasher = hashlib.sha256()
    total_bytes = 0
    buffered: bytearray | None = bytearray() if buffer_json else None
    try:
        with os.fdopen(fd, "rb") as stream:
            while True:
                chunk = stream.read(_HASH_CHUNK_BYTES)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_FILE_BYTES:
                    return (
                        "too_large",
                        {"present": True, "bytes": total_bytes, "read": False, "read_reason": "too_large"},
                        None,
                    )
                hasher.update(chunk)
                if buffered is not None:
                    if len(buffered) + len(chunk) <= MAX_JSON_BYTES:
                        buffered.extend(chunk)
                    else:
                        buffered = None
    except OSError:
        return "read_error", {"present": True, "read": False, "read_reason": "read_error"}, None
    return "ok", {"present": True, "bytes": total_bytes, "sha256": hasher.hexdigest()}, (
        bytes(buffered) if buffered is not None else None
    )


def verify_bundle(
    directory: Path,
    *,
    strict: bool = False,
    allow_legacy_pre_wave_d_gates: bool = False,
) -> dict:
    """Return a verification report for one published bundle directory.

    Parameters
    ----------
    directory:
        Published bundle directory containing ``receipt.json``.
    strict:
        Additionally fails on undeclared top-level entries (including symlinks and
        subdirectories), bundle kinds this package does not publish, and legacy
        pre-Wave-D placental/niche bundles that omit Wave D verification gate
        fields unless ``allow_legacy_pre_wave_d_gates=True``.
    allow_legacy_pre_wave_d_gates:
        Python-only compatibility escape hatch for pre-Wave-D placental/niche
        bundles that predate ``all_verification_gates_passed`` /
        ``verification_suite``; when True, strict mode downgrades only that
        pre-Wave-D gate omission to a warning while still enforcing all other
        strict checks (undeclared entries, unknown kinds, and Wave D+ gates).
    """
    root = Path(directory)
    if root.is_symlink() or not root.is_dir():
        raise InputError(f"Bundle directory does not exist: {root}")
    receipt_path = root / "receipt.json"
    if receipt_path.is_symlink() or not receipt_path.is_file():
        raise InputError(f"Bundle has no receipt.json: {root}")
    try:
        receipt, receipt_raw = read_json(receipt_path)
    except InputError as exc:
        raise InputError(f"Bundle receipt is not readable bounded JSON: {exc}") from None

    errors = _receipt_structure_errors(receipt)
    warnings: list[str] = []
    kind = receipt.get("bundle_kind")
    if isinstance(kind, str) and kind not in KNOWN_BUNDLE_KINDS:
        message = f"receipt declares a bundle kind this package does not publish: {_preview_value(kind)}"
        (errors if strict else warnings).append(message)

    outputs = receipt.get("outputs") if isinstance(receipt.get("outputs"), dict) else {}
    files: dict[str, dict] = {}
    decoded_reports: dict[str, dict] = {}
    plan = {}
    # A directory outside the inventory budget cannot be verified in either
    # mode. Check the budget before opening any receipt-listed outputs.
    with os.scandir(root) as iterator:
        entries = list(islice(iterator, _MAX_DIRECTORY_ENTRIES + 1))
    inventory_over_limit = len(entries) > _MAX_DIRECTORY_ENTRIES
    if inventory_over_limit:
        errors.append(f"bundle directory exceeds the {_MAX_DIRECTORY_ENTRIES} entry limit")
        entries = []
    if not inventory_over_limit and len(outputs) <= MAX_FILES:
        for name, entry in sorted(outputs.items()):
            if not _is_valid_output_name(name):
                continue
            path = root / name
            need_json = name == "reproduction_plan.json" or name in _GATE_REPORT_NAMES
            status, file_info, raw_json = _hash_bundle_output_stream(path, buffer_json=need_json)
            if status == "symlink":
                errors.append(f"declared output is a symlink: {name}")
                files[name] = file_info
                continue
            if status == "missing":
                errors.append(f"declared output is missing from the bundle: {name}")
                files[name] = file_info
                continue
            if status == "too_large":
                errors.append(f"declared output exceeds the {MAX_FILE_BYTES} byte read limit: {name}")
                files[name] = file_info
                continue
            if status == "read_error":
                errors.append(f"declared output is not readable: {name}")
                files[name] = file_info
                continue
            digest = file_info["sha256"]
            size_bytes = file_info["bytes"]
            declared = entry if isinstance(entry, dict) else {}
            hash_match = digest == declared.get("sha256")
            size_match = type(declared.get("size_bytes")) is int and size_bytes == declared["size_bytes"]
            if not hash_match:
                errors.append(f"output bytes do not match the receipt hash: {name}")
            if not size_match:
                errors.append(f"output byte count does not match the receipt: {name}")
            result = {
                "present": True,
                "bytes": size_bytes,
                "sha256": digest,
                "hash_match": hash_match,
                "size_match": size_match,
            }
            if name in _GATE_REPORT_NAMES and hash_match and size_match and raw_json is not None:
                try:
                    decoded_report = decode_json(raw_json)
                    if not isinstance(decoded_report, dict):
                        raise InputError("Input JSON must be an object")
                    decoded_reports[name] = decoded_report
                except InputError:
                    pass
            files[name] = result
            if name == "reproduction_plan.json" and hash_match and size_match:
                if raw_json is None:
                    errors.append("reproduction_plan.json is not readable bounded JSON")
                else:
                    try:
                        decoded = decode_json(raw_json)
                        if not isinstance(decoded, dict):
                            raise InputError("Input JSON must be an object")
                        plan = decoded
                    except InputError:
                        errors.append("reproduction_plan.json is not readable bounded JSON")

    undeclared_files: list[str] = []
    undeclared_other_entries: list[str] = []
    undeclared_msg_count = 0
    undeclared_msg_omitted = 0
    for path in sorted(entries, key=lambda entry: entry.name):
        raw_name = path.name
        if raw_name == "receipt.json" or raw_name in outputs:
            continue
        name = _report_safe_text(raw_name)
        safe_name = _preview_text(raw_name, max_len=_MAX_OUTPUT_NAME_LEN)
        try:
            regular_file = path.is_file(follow_symlinks=False)
        except OSError:
            # Match Path.is_file() fail-closed behavior for entries that disappear
            # or cannot be inspected during the scan.
            regular_file = False
        if regular_file:
            if len(undeclared_files) < MAX_FILES:
                undeclared_files.append(name)
            message = f"bundle holds a file the receipt does not declare: {safe_name}"
        else:
            if len(undeclared_other_entries) < MAX_FILES:
                undeclared_other_entries.append(name)
            message = f"bundle holds an entry the receipt does not declare: {safe_name}"
        if undeclared_msg_count < _MAX_UNDECLARED_MESSAGES:
            (errors if strict else warnings).append(message)
            undeclared_msg_count += 1
        else:
            undeclared_msg_omitted += 1
    if undeclared_msg_omitted:
        (errors if strict else warnings).append(
            f"bundle holds {undeclared_msg_omitted} additional undeclared entries (omitted)"
        )

    metadata = receipt.get("metadata") if isinstance(receipt.get("metadata"), dict) else {}
    if not inventory_over_limit:
        errors.extend(
            _published_gate_errors(
                kind,
                metadata,
                outputs,
                files,
                warnings,
                strict=strict,
                allow_legacy_pre_wave_d_gates=allow_legacy_pre_wave_d_gates,
                decoded_reports=decoded_reports,
                implementation_sha256=receipt.get("implementation_sha256"),
            )
        )
    parent_file = metadata.get("parent_receipt_file")
    parent_hash = metadata.get("parent_receipt_sha256")
    ancestry_parent = (
        parent_file
        if parent_file is None or (isinstance(parent_file, str) and len(parent_file) <= _MAX_OUTPUT_NAME_LEN)
        else _preview_value(parent_file, max_len=256)
    )
    ancestry_hash = (
        parent_hash
        if parent_hash is None or (isinstance(parent_hash, str) and len(parent_hash) <= _MAX_OUTPUT_NAME_LEN)
        else _preview_value(parent_hash, max_len=256)
    )
    ancestry = {"declared_parent_receipt": ancestry_parent, "declared_parent_sha256": ancestry_hash}
    if parent_file is None and parent_hash is None:
        ancestry_status = "no_parent_declared"
    elif inventory_over_limit:
        ancestry_status = "unresolved"
    elif not isinstance(parent_file, str) or not isinstance(parent_hash, str):
        errors.append("bundle declares a parent receipt without both a filename and a hash")
        ancestry_status = "unresolved"
    else:
        result = files.get(parent_file)
        if result is None:
            errors.append(f"declared parent receipt is not a receipt-listed output: {_preview_value(parent_file)}")
            ancestry_status = "unresolved"
        elif not result.get("present"):
            errors.append(f"declared parent receipt is absent from the bundle: {parent_file}")
            ancestry_status = "unresolved"
        elif result.get("sha256") != parent_hash:
            errors.append(f"declared parent receipt hash does not match the archived bytes: {parent_file}")
            ancestry_status = "unresolved"
        elif not (result.get("hash_match") and result.get("size_match")):
            errors.append(f"archived parent receipt disagrees with its output inventory: {parent_file}")
            ancestry_status = "unresolved"
        else:
            ancestry_status = "resolved"
            ancestry["observed_parent_sha256"] = result["sha256"]

    if (not inventory_over_limit
            and "reproduction_plan.json" not in outputs
            and "reproduction_plan.json" not in undeclared_files
            and "reproduction_plan.json" not in undeclared_other_entries):
        warnings.append("bundle has no reproduction_plan.json; it predates recorded plans")

    limits = [
        "Matching hashes establish bundle integrity only. They do not establish numerical accuracy, "
        "parameter identifiability, or any biological conclusion.",
        "Byte verification does not establish source transcription, reuse rights, analysis eligibility, "
        "measurement validity, or biological interpretation.",
        "Ancestry resolution compares the parent receipt carried inside this bundle with the hash this "
        "bundle declares. It cannot authenticate the original run environment.",
        "This command never reruns a model.",
    ]
    if isinstance(kind, str) and kind in EMPIRICAL_BENCHMARK_BUNDLE_KINDS:
        limits.insert(3, "This retrospective dimensional biophysical benchmark preserves explicit source units and "
                      "partial-identifiability/nuisance-parameter uncertainty bounds under Decision D29; it implies "
                      "no prospective biological validation, clinical relevance, physiological setpoints, or complete human gestation.")
    elif isinstance(kind, str) and kind in SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS:
        limits.insert(3, "This synthetic ovine partial-support fixture carries dimensional units for numerical conditioning only; "
                      "those units imply no biological measurement, physiological calibration, clinical relevance, human prediction or setpoints.")
    elif isinstance(kind, str) and kind in DIMENSIONLESS_BUNDLE_KINDS:
        limits.insert(3, "Every fixture value in this package is dimensionless. Verification says nothing about human "
                      "gestation, surrogacy or congenital outcomes.")

    return {
        "schema_version": 1,
        "bundle": root.name,
        "bundle_kind": kind,
        "bytes_verified": not errors,
        "ancestry_resolved": ancestry_status,
        "scientific_review": STATUS_NOT_REVIEWED,
        "reproduction": "not_attempted",
        "receipt_sha256": sha256(receipt_raw),
        "package_version_at_publication": receipt.get("package_version"),
        "python_version_at_publication": receipt.get("python_version"),
        "declared_dependencies": plan.get("declared_dependencies"),
        "rerun_command": plan.get("command"),
        "inventory": {"declared_outputs": len(outputs), "verified_outputs":
                      sum(1 for item in files.values() if item.get("hash_match") and item.get("size_match")),
                      "undeclared_files": undeclared_files,
                      "undeclared_other_entries": undeclared_other_entries},
        "ancestry": ancestry,
        "files": files,
        "errors": errors,
        "warnings": warnings,
        "limits": limits,
    }


def verification_receipt(directory: Path, *, strict: bool = False) -> dict:
    """Wrap a verification report with environment and identity details.

    Repeated calls at one path are deterministic for the same bundle bytes and
    interpreter. The input path is location metadata, so relocation can change
    receipt content. No timestamp is recorded.
    """
    root = Path(directory)
    report = verify_bundle(root, strict=strict)
    inventory = report["inventory"]
    return {
        "schema": "wombmodels-verification-receipt/1",
        "directory": str(root),
        "bundle_kind": report["bundle_kind"],
        "python_implementation": platform.python_implementation(),
        "python_version": platform.python_version(),
        "strict": strict,
        "declared_output_count": inventory["declared_outputs"],
        "verified_output_count": inventory["verified_outputs"],
        "verification": report,
    }


def verification_receipt_bytes(receipt: dict) -> bytes:
    """Serialize a verification receipt deterministically for stdout or publication."""
    return (json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def _validate_receipt_destination(directory: Path, destination: Path) -> Path:
    """Reject invalid destinations before reading or verifying bundle content."""
    target = Path(destination).absolute()
    if target.exists() or target.is_symlink():
        raise InputError(f"Verification receipt destination already exists: {target}")
    if target.name in {"", ".", ".."} or target.parent == target:
        raise InputError("Verification receipt destination is invalid")
    for ancestor in (target.parent, *target.parent.parents):
        if ancestor.is_symlink():
            raise InputError("Verification receipt destination has a symlinked parent")
        if not ancestor.is_dir():
            raise InputError("Verification receipt destination parent is not a directory")
    try:
        target.resolve(strict=False).relative_to(Path(directory).resolve())
    except ValueError:
        pass
    else:
        raise InputError("Write the verification receipt outside the bundle directory")
    return target


def publish_verification_receipt(directory: Path, destination: Path, *, strict: bool = False) -> dict:
    """Verify a bundle and exclusively publish its receipt at a new external file."""
    target = _validate_receipt_destination(directory, destination)
    receipt = verification_receipt(directory, strict=strict)
    encoded = verification_receipt_bytes(receipt)
    with tempfile.TemporaryDirectory(prefix=".verification-", dir=target.parent) as temporary:
        staged = Path(temporary) / "receipt.json"
        staged.write_bytes(encoded)
        try:
            os.link(staged, target)
        except FileExistsError as exc:
            raise InputError(f"Verification receipt destination already exists: {target}") from exc
    return receipt


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Emit a machine-readable verification receipt for one published bundle directory.")
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.json_out is not None:
            receipt = publish_verification_receipt(args.directory, args.json_out, strict=args.strict)
            print(f"receipt written to {args.json_out}")
        else:
            receipt = verification_receipt(args.directory, strict=args.strict)
            print(verification_receipt_bytes(receipt).decode("utf-8"), end="")
    except (InputError, OSError) as exc:
        parser.error(str(exc))
    return 0 if receipt["verification"]["bytes_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
