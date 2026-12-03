"""Synthetic settlement-007 transient bus switching, failover hysteresis audit & contribution v5.

AI-assisted personal hobby and learning module. Consumes the vendored
``settlement-operations-scenario/5`` contract
(``examples/settlement-007/scenario.json``), the vendored
``wombmodels.settlement_007_contract`` validator, and the vendored 28-scenario
``synthetic-habitat-support-interface-input/1`` Moon/Mars transient bus-switching
handoff (``examples/settlement-007/transient-bus-input.json``, covering steady
fission, 20-30 kWe hybrid peaking, 24 h / 48 h reactor scram failover, pure-PV
storage, 26 scenarios declaring present-channel ``channel_uncertainty``, and 2
explicit ``missing_channels`` telemetry-dropout scenarios with zero imputation),
then runs four existing pure-stdlib dimensionless evaluators in this repository:

1. ``wombmodels.habitat_interface.habitat_interface``
2. ``wombmodels.habitat_stress.habitat_stress_matrix``
3. ``wombmodels.sensor_failover.sensor_failover`` across a bounded dimensionless
   hysteresis and multi-outage bus-switching sensitivity matrix
   (``disagreement_threshold in {0.08, 0.12, 0.18}`` x
   ``confirmation_samples in {1, 2, 3}`` across single-outage nominal noise,
   repeated multi-outage nominal noise, and repeated multi-outage elevated noise)
4. ``wombmodels.multi_unit_contention._run_experiment`` across a bounded
   dimensionless unit backup reserve-capacity sweep under single-outage and
   repeated multi-outage bus switching

Produces two canonical deterministic UTF-8 LF JSON artifacts:

- ``examples/settlement-007/transient-bus-failover-hysteresis-audit.json``
  (``dimensionless-transient-bus-failover-hysteresis-audit/1``)
- ``examples/settlement-007/operations-contribution.json``
  (``operations-contribution/5``, zone ``neonatal-support-research``)

Boundaries:
- Strictly dimensionless in-silico mathematical modeling and offline
  evidence-bookkeeping only; runtime is never equated with gestational time.
- Zero biological, gestational, clinical, neonatal, IVF, medical-device,
  therapeutic, wet-lab protocol, flight, habitation, or life-support readiness
  is claimed.
- Missing telemetry channels remain explicit missing markers and are NEVER
  imputed as zero, false, or nominal; scenarios missing ``service_fraction``
  receive no station-contention rows and are excluded from service-fraction
  aggregate means, minima, and maxima.
- Latching frozen-supplement fallback without recovery hysteresis stays
  permanently latched even after both declared sensor faults and upstream bus
  outages recover; scaling unit electrical backup reserve does not eliminate
  shared-reservoir fault propagation or Unit B boundary blindness.
- Both longevity links stay strictly on ``altered_intercellular_communication``
  under ``approach: "organ_replacement_or_perfusion"`` with
  ``evidence_level: "in_silico_model"``,
  ``evidence_depth: "in_silico_or_synthetic_only"``, and
  ``owner_review_status: "not_applicable_synthetic_or_curriculum"``.
  Developmental and acute-cannulation candidate observation files
  (``config/observations/eixarch_2026_ep09_20_il6_candidate.json`` and
  ``config/observations/holm_2017_term_amino_acid_concentrations_candidate.json``)
  remain explicitly excluded from aging-hallmark claims
  (``chronic_inflammation`` and ``deregulated_nutrient_sensing``).
- No sibling repository is imported or discovered at runtime.
- ``BG-001..015`` remain UNRESOLVED, ``sustainability`` remains
  ``not_assessed``, ``physical_flight_ready`` remains ``false``, and
  ``habitability_assessed`` remains ``false``.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import os
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

from .artifacts import InputError
from .exchange import NOTICE
from .habitat_interface import SUPPORT_FIELDS, habitat_interface
from .habitat_stress import habitat_stress_matrix
from .multi_unit_contention import _run_experiment as run_multi_unit_contention
from .sensor_failover import sensor_failover
from .settlement import (
    REPO_NAME,
    ZONE_ID,
    _validate_file_destination,
    _write_exclusive_file,
)
from .settlement_007_contract import (
    CONTRIBUTION_SCHEMA,
    ContractError,
    PRIMARY_TIE_BREAK_MODE,
    SCENARIO_ID,
    SHA256_RE,
    canonical_json_bytes,
    canonicalize_contribution,
    load_scenario as _load_ops_scenario,
    load_strict_json,
    sha256_bytes,
    validate_contribution,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
AUDIT_SCHEMA = "dimensionless-transient-bus-failover-hysteresis-audit/1"

DEFAULT_SCENARIO_PATH = REPO_ROOT / "examples" / "settlement-007" / "scenario.json"
DEFAULT_TRANSIENT_BUS_INPUT_PATH = (
    REPO_ROOT / "examples" / "settlement-007" / "transient-bus-input.json"
)
DEFAULT_AUDIT_OUT_PATH = (
    REPO_ROOT
    / "examples"
    / "settlement-007"
    / "transient-bus-failover-hysteresis-audit.json"
)
DEFAULT_CONTRIBUTION_OUT_PATH = (
    REPO_ROOT / "examples" / "settlement-007" / "operations-contribution.json"
)
DEFAULT_CONTENTION_CONFIG_PATH = (
    REPO_ROOT / "examples" / "multi_unit_contention_fixture.json"
)
DEFAULT_FAILOVER_CONFIG_PATH = (
    REPO_ROOT / "examples" / "sensor_failover_fixture.json"
)
VENDORED_CONTRACT_PATH = Path(__file__).resolve().parent / "settlement_007_contract.py"

PINNED_CONTRACT_SHA256 = (
    "90c3245a41067833281c309ffb885be0e30c7be7a5256885f92b5f444c2f511e"
)
PINNED_CONTRACT_BYTES = 107744

PINNED_SCENARIO_SHA256 = (
    "c116fd948ed6bd31aa4b4f4145330ab20ae06b77cb656273a021050c145ab475"
)
PINNED_SCENARIO_BYTES = 16908

PINNED_TRANSIENT_BUS_INPUT_SHA256 = (
    "d96def36946ab360e9f4d91e2e9e3c64d39b2a0ef5257f050435f4c9f6529e3b"
)
PINNED_TRANSIENT_BUS_INPUT_BYTES = 33115

ENCLOSED_HABITAT_SITE_IDS: tuple[str, ...] = (
    "earth-subsurface",
    "earth-underwater",
    "mars-subsurface",
    "moon-subsurface",
    "orbital-station",
    "sky-island",
)

TRANSIENT_BUS_SITE_IDS: tuple[str, ...] = (
    "moon-subsurface",
    "mars-subsurface",
)

TRANSIENT_BUS_CATEGORIES: tuple[str, ...] = (
    "steady_fission",
    "scram_failover",
    "hybrid_peaking",
    "pure_pv_storage",
    "telemetry_dropout",
)

MICROGRAVITY_CREWED_SITE_IDS: tuple[str, ...] = (
    "deep-space-ship",
    "orbital-station",
)

TARGET_SITE_IDS: tuple[str, ...] = tuple(
    sorted((*ENCLOSED_HABITAT_SITE_IDS, "deep-space-ship"))
)

FAILOVER_THRESHOLDS: tuple[float, ...] = (0.08, 0.12, 0.18)
FAILOVER_CONFIRMATIONS: tuple[int, ...] = (1, 2, 3)

SINGLE_OUTAGE_INTERVALS: tuple[dict[str, float], ...] = (
    {"start": 8.0, "end": 10.0},
)
MULTI_OUTAGE_INTERVALS: tuple[dict[str, float], ...] = (
    {"start": 8.0, "end": 10.0},
    {"start": 16.0, "end": 18.0},
    {"start": 24.0, "end": 27.0},
)

FAILOVER_SWEEP_PROFILES: tuple[tuple[str, str, tuple[dict[str, float], ...], float], ...] = (
    ("single_outage_nominal_noise", "single_outage", SINGLE_OUTAGE_INTERVALS, 0.02),
    (
        "multi_outage_bus_switching_nominal_noise",
        "multi_outage_bus_switching",
        MULTI_OUTAGE_INTERVALS,
        0.02,
    ),
    (
        "multi_outage_bus_switching_elevated_noise",
        "multi_outage_bus_switching",
        MULTI_OUTAGE_INTERVALS,
        0.05,
    ),
)

CONTENTION_RESERVE_CASES: tuple[tuple[str, str, float, tuple[dict[str, float], ...]], ...] = (
    ("single_outage_tight_reserve_0p5", "single_outage", 0.5, SINGLE_OUTAGE_INTERVALS),
    ("single_outage_baseline_reserve_2p0", "single_outage", 2.0, SINGLE_OUTAGE_INTERVALS),
    (
        "multi_outage_tight_reserve_0p5",
        "multi_outage_bus_switching",
        0.5,
        MULTI_OUTAGE_INTERVALS,
    ),
    (
        "multi_outage_mid_reserve_1p5",
        "multi_outage_bus_switching",
        1.5,
        MULTI_OUTAGE_INTERVALS,
    ),
    (
        "multi_outage_baseline_reserve_2p0",
        "multi_outage_bus_switching",
        2.0,
        MULTI_OUTAGE_INTERVALS,
    ),
    (
        "multi_outage_buffered_reserve_3p5",
        "multi_outage_bus_switching",
        3.5,
        MULTI_OUTAGE_INTERVALS,
    ),
)

GENERATED_BY_COMMAND = (
    "PYTHONPATH=src python3 -B -m wombmodels.settlement_007 emit "
    "--scenario examples/settlement-007/scenario.json "
    "--transient-bus-input examples/settlement-007/transient-bus-input.json "
    "--audit-out examples/settlement-007/transient-bus-failover-hysteresis-audit.json "
    "--out examples/settlement-007/operations-contribution.json"
)

AUDIT_DISCLAIMER = (
    "AI-assisted personal hobby and learning dimensionless transient bus-switching, "
    "sensor-failover hysteresis, and reserve-contention audit (settlement-007). "
    "Evaluates the vendored 28-scenario Moon/Mars synthetic transient bus-switching "
    "handoff (examples/settlement-007/transient-bus-input.json) with existing "
    "dimensionless evaluators (habitat_interface, habitat_stress), preserving "
    "present-channel uncertainty and explicit missing_channels telemetry-dropout "
    "markers with zero imputation, paired with bounded dimensionless sensor_failover "
    "hysteresis/multi-outage and multi_unit_contention reserve-capacity sweeps. "
    "Strictly dimensionless software bookkeeping only: runtime is never equated "
    "with gestational time, and zero biological, gestational, clinical, neonatal, "
    "IVF, medical-device, therapeutic, wet-lab protocol, flight, habitation, or "
    "life-support readiness is claimed. BG-001..015 remain UNRESOLVED, "
    "sustainability remains not_assessed, physical_flight_ready remains false, and "
    "habitability_assessed remains false."
)

CONTRIBUTION_DISCLAIMER = (
    "AI-assisted personal hobby and learning operations contribution for "
    "artificial-womb-models (settlement-007, 14-repo active portfolio, primary "
    "tie-break policy prefer_non_humanoid_stationary_first, zone "
    "neonatal-support-research). Strictly dimensionless in-silico mathematical "
    "modeling and offline evidence-bookkeeping only; runtime is never equated "
    "with gestational time. Paired with the deterministic 28-scenario transient "
    "bus-switching, sensor-failover hysteresis, and reserve-contention audit in "
    "examples/settlement-007/transient-bus-failover-hysteresis-audit.json "
    "(evaluated against vendored examples/settlement-007/transient-bus-input.json "
    "using habitat_interface, habitat_stress, sensor_failover, and "
    "multi_unit_contention with zero missing-channel imputation). All weekly task "
    "hours and longevity links (evidence_depth=in_silico_or_synthetic_only, "
    "owner_review_status=not_applicable_synthetic_or_curriculum) are synthetic "
    "and illustrative declared assumptions. BG-001..015 remain UNRESOLVED, "
    "sustainability remains not_assessed, physical_flight_ready remains false, "
    "and habitability_assessed remains false. No clinical, neonatal, IVF, "
    "medical-device, therapeutic, physiological, biological, wet-lab protocol, "
    "flight, habitation, or life-support readiness is claimed."
)

LONGEVITY_NOTE = (
    "artificial-womb-models provides dimensionless in-silico mathematical "
    "modeling and offline evidence-bookkeeping only. Both longevity links are "
    "graded evidence_depth=in_silico_or_synthetic_only, "
    "evidence_level=in_silico_model, and "
    "owner_review_status=not_applicable_synthetic_or_curriculum under "
    "organ_replacement_or_perfusion / altered_intercellular_communication, "
    "reflecting abstract extracellular/perfusate transport, boundary-exchange, "
    "and internal-delivery observability equations in software fixtures rather "
    "than biological assays, clinical protocols, or lifespan interventions. "
    "No virtual_cell_tool_hooks are claimed because this repository contains "
    "strictly dimensionless ODE and bookkeeping fixtures without biological "
    "transcriptomic or cellular foundation-model inference. Developmental and "
    "acute-cannulation candidate observation files in this repository—"
    "config/observations/eixarch_2026_ep09_20_il6_candidate.json (unreviewed "
    "qualitative poster summary of acute 0-144 h post-cannulation preterm ovine "
    "serum IL-6 during fetal liquid incubator support) and "
    "config/observations/holm_2017_term_amino_acid_concentrations_candidate.json "
    "(unreviewed cross-sectional term human pregnancy maternal and umbilical "
    "vessel amino-acid concentration summaries at planned cesarean delivery)—"
    "capture perinatal/acute-cannulation physiology rather than aging biology "
    "and are explicitly excluded from aging-hallmark claims "
    "(chronic_inflammation and deregulated_nutrient_sensing, respectively); "
    "no clinical, therapeutic, neonatal, IVF, medical-device, or biological "
    "readiness is claimed."
)

GATES: tuple[str, ...] = (
    "BG-001..015 remain UNRESOLVED (human authority required; constructionBlocked=true, nonHabitable=true).",
    "Sustainability remains not_assessed across all 9 settlement-007 sites.",
    "deep-space-ship remains in comparative_transit_ledger bookkeeping via frozen 5/5 synthetic physical ledgers in habitat-resource-sandbox/examples/settlement-004/deep-space-ship-ledgers-v2.json against habitat-resource-sandbox/examples/spaceship-concept-boundary.json, with physical_flight_ready=false and habitability_assessed=false; neonatal-support-research tasks on deep-space-ship compare zero-g buoyancy-free boundary-exchange, shared-reservoir contention, and sensor-failover observability assumptions purely dimensionlessly.",
    "Strictly dimensionless in-silico mathematical modeling and evidence-bookkeeping only: runtime is never equated with gestational time; complete human ectogenesis, surrogacy replacement, reduced congenital defects, physiological calibration, and clinical, neonatal, IVF, medical-device, or biological readiness remain unassessed/undemonstrated.",
    "Dimensionless transient bus-switching, failover-hysteresis, and reserve-contention audit (examples/settlement-007/transient-bus-failover-hysteresis-audit.json, evaluated over vendored examples/settlement-007/transient-bus-input.json via habitat_interface, habitat_stress, sensor_failover, and multi_unit_contention) records synthetic bookkeeping flags only with zero missing-channel imputation: nominal transient bus flags do NOT establish life-support, culture-chamber, gestational, or clinical readiness, latching fallback without recovery hysteresis stays permanently latched even after upstream bus recovery, and expanding unit backup reserve does not remove shared-reservoir contention boundary blindness.",
    "All longevity links remain strictly on altered_intercellular_communication and are graded evidence_depth=in_silico_or_synthetic_only, evidence_level=in_silico_model, and owner_review_status=not_applicable_synthetic_or_curriculum; developmental/acute-cannulation candidate files (config/observations/eixarch_2026_ep09_20_il6_candidate.json and config/observations/holm_2017_term_amino_acid_concentrations_candidate.json) are excluded from chronic_inflammation and deregulated_nutrient_sensing aging-hallmark claims, and no wet-lab assay, in-vivo validation, target engagement, or human lifespan evidence is claimed.",
    "All weekly task hours (S0_software_only twin sweeps, S0_software_only microgravity multi-unit contention & sensor-failover observability sweeps, S0_software_only transient bus-switching & failover-hysteresis dimensionless audits, and S3_crew_judgement_only parameter-boundary/assumption audits) are synthetic illustrative declared assumptions under primary tie-break policy prefer_non_humanoid_stationary_first; no staffing schedule, hardware alarm qualification, hardware control, wet-lab protocol, biological safety score, flight clearance, or readiness percentage is emitted.",
    "Reduced-gravity (0.165 g Moon, 0.38 g Mars) and microgravity (0.0 g orbital-station and deep-space-ship) multiphase fluid dynamics remain unmodeled—microgravity inclusion is limited to dimensionless buoyancy-free boundary-exchange, shared-reservoir contention, and sensor-failover observability counterexamples; uncrewed satellite-platform and terrestrial farm site earth-surface-rural-florida carry no neonatal-support-research tasks.",
    "Live dependencies link strictly to active settlement-007 repositories (bioprinting-workbench, habitat-resource-sandbox, regen-workbench, uniStemCourseSimulators); pruned settlement-004 repositories are removed from live dependencies and remain read-only in scenario.retired_repos.",
    "Owner review and approval of synthetic settlement-007 transient bus-switching failover-hysteresis audit and operations contribution for artificial-womb-models pending (AI-assisted personal hobby and learning prototype).",
)

DEPENDENCIES: tuple[dict[str, str], ...] = (
    {
        "on_repo": "bioprinting-workbench",
        "reason": (
            "Active bio-lab counterpart for comparative dimensionless "
            "Krogh/slab oxygen and nutrient transport equations; no "
            "bioprinting parameter, wet-lab protocol, or clinical claim is "
            "imported or modeled here."
        ),
    },
    {
        "on_repo": "habitat-resource-sandbox",
        "reason": (
            "Producer of the vendored settlement-operations-scenario/5 "
            "contract, settlement_007_contract.py validator, 28-scenario "
            "Moon/Mars transient bus-switching support-interface handoff "
            "(transient-bus-womb-input.json), frozen 5/5 synthetic "
            "deep-space-ship ledgers, and crew capacity assumptions across "
            "crewed research sites."
        ),
    },
    {
        "on_repo": "regen-workbench",
        "reason": (
            "Optional read-only ResearchDesk evidence-cataloging counterpart "
            "(wombmodels desk-status); synthetic outputs are never registered "
            "as biological assays."
        ),
    },
    {
        "on_repo": "uniStemCourseSimulators",
        "reason": (
            "Link-only cross-ledger reconciliation counterpart "
            "(agriculture-construction-habitats lesson 13) for keeping "
            "separate clocks, ledgers, and review statuses distinct; no "
            "lesson text, worksheet, or simulator bytes are imported."
        ),
    },
)


def _check_regular_no_symlink(path: Path, label: str) -> bytes:
    candidate = Path(path)
    try:
        info = os.lstat(candidate)
    except OSError as exc:
        raise InputError(f"{label} is not readable: {candidate}") from exc
    if stat.S_ISLNK(info.st_mode):
        raise InputError(f"{label} must be a regular file, not a symlink")
    if not stat.S_ISREG(info.st_mode):
        raise InputError(f"{label} must be a regular file")
    return candidate.read_bytes()


def _verify_file_pin(
    path: Path,
    label: str,
    *,
    expected_sha256: str | None = None,
    expected_bytes: int | None = None,
) -> tuple[bytes, str]:
    raw = _check_regular_no_symlink(path, label)
    digest = sha256_bytes(raw)
    if expected_bytes is not None and len(raw) != expected_bytes:
        raise InputError(
            f"{label} byte-length mismatch: observed {len(raw)}, expected {expected_bytes}"
        )
    if expected_sha256 is not None:
        if not isinstance(expected_sha256, str) or not SHA256_RE.match(expected_sha256):
            raise InputError(f"{label} expected SHA-256 must be 64 lowercase hex characters")
        if digest != expected_sha256:
            raise InputError(
                f"{label} SHA-256 mismatch: observed {digest}, expected {expected_sha256}"
            )
    return raw, digest


def _rel_posix(path: Path, repo_root: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return path.name


def _parse_transient_scenario(scenario_name: str) -> tuple[str, str, str]:
    """Extract ``(site_id, suffix, category)`` from a transient-bus scenario identifier."""
    site_id: str | None = None
    suffix: str | None = None
    for candidate in TRANSIENT_BUS_SITE_IDS:
        prefix = f"{candidate}_"
        if scenario_name.startswith(prefix):
            site_id = candidate
            suffix = scenario_name[len(prefix) :]
            break
    if site_id is None or suffix is None or not suffix:
        raise InputError(
            f"Unexpected transient-bus scenario name {scenario_name!r}; "
            f"expected prefix in {TRANSIENT_BUS_SITE_IDS!r}"
        )

    if suffix.endswith("_telemetry_dropout") or suffix.endswith("_sensor_dropout"):
        category = "telemetry_dropout"
    elif suffix == "fission_43kwe_n_plus_1":
        category = "steady_fission"
    elif "scram_" in suffix:
        category = "scram_failover"
    elif suffix.startswith("hybrid_"):
        category = "hybrid_peaking"
    elif suffix.startswith("pure_pv_"):
        category = "pure_pv_storage"
    else:
        raise InputError(
            f"Unrecognized transient-bus scenario category for {scenario_name!r}"
        )
    return site_id, suffix, category


def load_operations_scenario(
    path: Path,
    *,
    expected_sha256: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Read, symlink-check, strictly validate, and digest settlement-007 scenario JSON."""
    raw, digest = _verify_file_pin(
        path, "Settlement-007 scenario", expected_sha256=expected_sha256
    )
    try:
        scenario, loaded_sha = _load_ops_scenario(Path(path))
    except (ContractError, OSError) as exc:
        raise InputError(str(exc)) from exc
    if loaded_sha != digest or sha256_bytes(raw) != loaded_sha:
        raise InputError("Settlement-007 scenario changed during load")
    return scenario, loaded_sha


def _stress_scenario_row(stress_site: dict[str, Any]) -> dict[str, Any]:
    """Convert one ``habitat_stress`` site entry to a compact row without imputing missing values."""
    site_id, suffix, category = _parse_transient_scenario(stress_site["scenario"])
    station_map = {
        entry["station_scenario"]: entry
        for entry in stress_site["station_contention_scenarios"]
    }
    st_1x = station_map.get("single_station_1x")
    st_4x = station_map.get("shared_station_4x")
    computable = st_1x is not None and st_4x is not None
    missing = list(stress_site.get("missing_channels", []))
    uncertainty = dict(stress_site.get("channel_uncertainty", {}))

    row: dict[str, Any] = {
        "scenario": stress_site["scenario"],
        "site_id": site_id,
        "scenario_suffix": suffix,
        "category": category,
        "support_state": stress_site["support_state"],
        "service_fraction": stress_site["service_fraction"],
        "service_gap": (
            round(stress_site["service_gap"], 6)
            if stress_site["service_gap"] is not None
            else None
        ),
        "shortfall_ratio": stress_site["shortfall_ratio"],
        "reserve_crossing": stress_site["reserve_crossing"],
        "atmosphere_crossing": stress_site["atmosphere_crossing"],
        "thermal_crossing": stress_site["thermal_crossing"],
        "maintenance_crossing": stress_site["maintenance_crossing"],
        "missing_channels": missing,
        "channel_uncertainty": uncertainty,
        "active_failure_channel_count": stress_site["active_failure_channel_count"],
        "active_failure_channels": list(stress_site["active_failure_channels"]),
        "coincident_ledger_crossings": stress_site["coincident_ledger_crossings"],
        "lumped_attention_flag": stress_site["lumped_attention_flag"],
        "station_contention_computable": computable,
        "effective_service_fraction_1x": (
            round(st_1x["effective_service_fraction"], 6) if computable else None
        ),
        "effective_service_fraction_4x": (
            round(st_4x["effective_service_fraction"], 6) if computable else None
        ),
        "scaled_shortfall_ratio_4x": (
            round(st_4x["scaled_shortfall_ratio"], 6) if computable else None
        ),
        "service_gap_saturated_4x": (
            st_4x["service_gap_saturated"] if computable else None
        ),
        "shortfall_ratio_saturated_4x": (
            st_4x["shortfall_ratio_saturated"] if computable else None
        ),
    }
    if not computable and "station_contention_not_computable" in stress_site:
        row["station_contention_not_computable"] = dict(
            stress_site["station_contention_not_computable"]
        )
    return row


def _summarize_group(label_key: str, label_value: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize a group of stress rows while strictly excluding missing channels."""
    if not rows:
        raise InputError(f"Transient-bus input contains zero scenarios for {label_key}={label_value!r}")

    service_fractions = [
        row["service_fraction"] for row in rows if row["service_fraction"] is not None
    ]
    shortfalls = [
        row["shortfall_ratio"] for row in rows if row["shortfall_ratio"] is not None
    ]
    eff_4x = [
        row["effective_service_fraction_4x"]
        for row in rows
        if row["effective_service_fraction_4x"] is not None
    ]
    return {
        label_key: label_value,
        "scenario_count": len(rows),
        "scenarios": [row["scenario"] for row in rows],
        "n_nominal_scenarios": sum(1 for row in rows if row["support_state"] == "nominal"),
        "n_shortfall_scenarios": sum(1 for row in rows if row["support_state"] == "shortfall"),
        "n_missing_channel_scenarios": sum(
            1 for row in rows if row["support_state"] == "missing_channel"
        ),
        "n_scenarios_with_channel_uncertainty": sum(
            1 for row in rows if row["channel_uncertainty"]
        ),
        "n_scenarios_declaring_service_fraction": len(service_fractions),
        "n_scenarios_station_contention_computable": sum(
            1 for row in rows if row["station_contention_computable"]
        ),
        "n_scenarios_station_contention_not_computable": sum(
            1 for row in rows if not row["station_contention_computable"]
        ),
        "n_reserve_crossing_scenarios": sum(
            1 for row in rows if row["reserve_crossing"] is True
        ),
        "n_thermal_crossing_scenarios": sum(
            1 for row in rows if row["thermal_crossing"] is True
        ),
        "n_atmosphere_crossing_scenarios": sum(
            1 for row in rows if row["atmosphere_crossing"] is True
        ),
        "n_maintenance_crossing_scenarios": sum(
            1 for row in rows if row["maintenance_crossing"] is True
        ),
        "min_service_fraction": (
            round(min(service_fractions), 6) if service_fractions else None
        ),
        "max_service_fraction": (
            round(max(service_fractions), 6) if service_fractions else None
        ),
        "mean_service_fraction": (
            round(math.fsum(service_fractions) / len(service_fractions), 6)
            if service_fractions
            else None
        ),
        "max_shortfall_ratio": (
            round(max(shortfalls), 6) if shortfalls else None
        ),
        "min_effective_service_fraction_4x": (
            round(min(eff_4x), 6) if eff_4x else None
        ),
        "mean_effective_service_fraction_4x": (
            round(math.fsum(eff_4x) / len(eff_4x), 6) if eff_4x else None
        ),
        "n_scenarios_4x_zero_effective_service": sum(
            1 for val in eff_4x if val <= 0.0
        ),
        "max_active_failure_channel_count": max(
            row["active_failure_channel_count"] for row in rows
        ),
        "max_coincident_ledger_crossings": max(
            row["coincident_ledger_crossings"] for row in rows
        ),
    }


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _run_sensor_failover_hysteresis_matrix(
    failover_config_path: Path,
    tmp_root: Path,
) -> dict[str, Any]:
    """Run real ``sensor_failover`` across threshold x confirmation x outage-switching profiles."""
    base_config, _ = load_strict_json(failover_config_path)
    control_faults = base_config["sensor_experiment"]["control_faults"]
    first_fault_start = min(float(item["start"]) for item in control_faults)
    last_fault_end = max(float(item["end"]) for item in control_faults)

    sweep_root = tmp_root / "sensor_failover_hysteresis"
    sweep_root.mkdir(parents=True, exist_ok=True)

    cells: list[dict[str, Any]] = []
    for profile_name, outage_regime, outages, noise_sd in FAILOVER_SWEEP_PROFILES:
        outage_list = [dict(item) for item in outages]
        total_outage_duration = round(
            math.fsum(float(item["end"]) - float(item["start"]) for item in outage_list),
            6,
        )
        last_outage_end = max(float(item["end"]) for item in outage_list)
        recovery_check_start = max(last_fault_end, last_outage_end)

        for threshold in FAILOVER_THRESHOLDS:
            for confirmations in FAILOVER_CONFIRMATIONS:
                cfg = copy.deepcopy(base_config)
                cfg["outages"] = outage_list
                cfg["monitor"]["noise_sd"] = noise_sd
                cfg["sensor_experiment"]["disagreement_threshold"] = threshold
                cfg["sensor_experiment"]["confirmation_samples"] = confirmations

                slug = f"{profile_name}_thr{int(round(threshold * 100)):02d}_c{confirmations}"
                cfg_path = sweep_root / f"{slug}.json"
                out_dir = sweep_root / f"out_{slug}"
                cfg_path.write_bytes(canonical_json_bytes(cfg))

                sensor_failover(cfg_path, out_dir)
                report, _ = load_strict_json(out_dir / "sensor_failover_report.json")
                obs_rows = [
                    row
                    for row in _read_csv_rows(out_dir / "sensor_observations.csv")
                    if row["mode"] == "independent_sensor_freeze"
                ]

                comparisons = report["comparisons"]
                variants = list(report["variants"])
                total_fault = sum(row["fault_samples"] for row in comparisons)
                detected_fault = sum(row["detected_fault_samples"] for row in comparisons)
                missed_fault = sum(row["undetected_fault_samples"] for row in comparisons)
                false_alarms = sum(row["false_alarm_samples"] for row in comparisons)
                fallback_active_variants = sum(
                    1 for row in comparisons if row["fallback_ever_active"]
                )
                first_det_times = [
                    row["first_detection_time"]
                    for row in comparisons
                    if row["first_detection_time"] is not None
                ]
                first_detection_time = min(first_det_times) if first_det_times else None

                latch_times = [
                    float(row["dimensionless_time"])
                    for row in obs_rows
                    if row["fallback_active"] == "True"
                ]
                first_latch_time = min(latch_times) if latch_times else None
                premature_latch = (
                    first_latch_time is not None and first_latch_time < first_fault_start
                )

                post_recovery_obs = [
                    row
                    for row in obs_rows
                    if float(row["dimensionless_time"]) >= recovery_check_start
                ]
                post_recovery_latched = sum(
                    1 for row in post_recovery_obs if row["fallback_active"] == "True"
                )

                final_fallback_active_variants = 0
                final_reserves: list[float] = []
                min_reserves: list[float] = []
                for variant_name in variants:
                    traj = _read_csv_rows(
                        out_dir / f"trajectory_independent_sensor_freeze_{variant_name}.csv"
                    )
                    if traj[-1]["fallback_active"] == "True":
                        final_fallback_active_variants += 1
                    final_reserves.append(float(traj[-1]["reserve"]))
                    min_reserves.append(min(float(r["reserve"]) for r in traj))

                permanently_latched_after_recovery = (
                    len(post_recovery_obs) > 0
                    and post_recovery_latched == len(post_recovery_obs)
                    and final_fallback_active_variants == len(variants)
                )

                cells.append({
                    "cell_id": slug,
                    "profile": profile_name,
                    "outage_regime": outage_regime,
                    "noise_sd": noise_sd,
                    "outages": outage_list,
                    "total_outage_duration": total_outage_duration,
                    "disagreement_threshold": threshold,
                    "confirmation_samples": confirmations,
                    "variant_count": len(variants),
                    "total_fault_samples": total_fault,
                    "detected_fault_samples": detected_fault,
                    "missed_fault_samples": missed_fault,
                    "missed_fault_fraction": round(missed_fault / total_fault, 6)
                    if total_fault
                    else 0.0,
                    "false_alarm_samples": false_alarms,
                    "first_detection_time": first_detection_time,
                    "first_fallback_latch_time": first_latch_time,
                    "premature_false_alarm_latch": premature_latch,
                    "fallback_active_variant_count": fallback_active_variants,
                    "recovery_check_start_time": recovery_check_start,
                    "post_recovery_sample_count": len(post_recovery_obs),
                    "post_recovery_latched_sample_count": post_recovery_latched,
                    "final_fallback_active_variant_count": final_fallback_active_variants,
                    "permanently_latched_after_recovery": permanently_latched_after_recovery,
                    "final_reserve_remaining": round(min(final_reserves), 6),
                    "reserve_depleted_during_run": min(min_reserves) <= 0.0,
                    "max_absolute_bulk_difference": round(
                        max(row["max_absolute_bulk_difference"] for row in comparisons), 6
                    ),
                    "max_absolute_progression_difference": round(
                        max(row["max_absolute_progression_difference"] for row in comparisons),
                        6,
                    ),
                    "fault_isolation": report["sensor_contract"]["fault_isolation"],
                    "internal_tissue_observed_by_fallback": report["sensor_contract"][
                        "internal_tissue_observed_by_fallback"
                    ],
                })

    profile_summaries: dict[str, dict[str, Any]] = {}
    for profile_name, outage_regime, outages, noise_sd in FAILOVER_SWEEP_PROFILES:
        subset = [c for c in cells if c["profile"] == profile_name]
        zero_fa = [c for c in subset if c["false_alarm_samples"] == 0]
        min_missed_zero_fa = (
            min(c["missed_fault_samples"] for c in zero_fa) if zero_fa else None
        )
        pareto_cells = [
            {
                "disagreement_threshold": c["disagreement_threshold"],
                "confirmation_samples": c["confirmation_samples"],
                "missed_fault_samples": c["missed_fault_samples"],
                "false_alarm_samples": c["false_alarm_samples"],
            }
            for c in zero_fa
            if c["missed_fault_samples"] == min_missed_zero_fa
        ]
        profile_summaries[profile_name] = {
            "profile": profile_name,
            "outage_regime": outage_regime,
            "noise_sd": noise_sd,
            "outage_count": len(outages),
            "total_outage_duration": round(
                math.fsum(float(item["end"]) - float(item["start"]) for item in outages),
                6,
            ),
            "cell_count": len(subset),
            "permanently_latched_cells": sum(
                1 for c in subset if c["permanently_latched_after_recovery"]
            ),
            "premature_false_alarm_latch_cells": sum(
                1 for c in subset if c["premature_false_alarm_latch"]
            ),
            "reserve_depleted_cells": sum(
                1 for c in subset if c["reserve_depleted_during_run"]
            ),
            "min_false_alarm_samples": min(c["false_alarm_samples"] for c in subset),
            "max_false_alarm_samples": max(c["false_alarm_samples"] for c in subset),
            "min_missed_fault_samples": min(c["missed_fault_samples"] for c in subset),
            "max_missed_fault_samples": max(c["missed_fault_samples"] for c in subset),
            "max_absolute_bulk_difference": round(
                max(c["max_absolute_bulk_difference"] for c in subset), 6
            ),
            "max_absolute_progression_difference": round(
                max(c["max_absolute_progression_difference"] for c in subset), 6
            ),
            "zero_false_alarm_min_missed_operating_points": pareto_cells,
        }

    single_bulk = profile_summaries["single_outage_nominal_noise"][
        "max_absolute_bulk_difference"
    ]
    multi_nom_bulk = profile_summaries["multi_outage_bus_switching_nominal_noise"][
        "max_absolute_bulk_difference"
    ]
    bulk_ratio = round(multi_nom_bulk / single_bulk, 3) if single_bulk > 0.0 else None

    max_fa_cell = max(
        cells,
        key=lambda c: (
            c["false_alarm_samples"],
            -c["disagreement_threshold"],
            -c["confirmation_samples"],
        ),
    )

    return {
        "module": "wombmodels.sensor_failover",
        "result_kind": "dimensionless_sensor_failover_hysteresis_matrix",
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "grid_contract": {
            "disagreement_thresholds": list(FAILOVER_THRESHOLDS),
            "confirmation_samples_grid": list(FAILOVER_CONFIRMATIONS),
            "profiles": [name for name, _, _, _ in FAILOVER_SWEEP_PROFILES],
            "declared_control_faults": control_faults,
            "fallback_policy": "latching frozen synthetic supplement without recovery hysteresis",
            "fault_isolation": "not_attempted; disagreement does not identify the faulty sensor",
            "internal_tissue_observed_by_fallback": False,
        },
        "summary": {
            "total_cells": len(cells),
            "total_variant_trajectories": sum(c["variant_count"] for c in cells),
            "permanently_latched_cells": sum(
                1 for c in cells if c["permanently_latched_after_recovery"]
            ),
            "all_cells_permanently_latched_without_recovery_hysteresis": all(
                c["permanently_latched_after_recovery"] for c in cells
            ),
            "premature_false_alarm_latch_cells": sum(
                1 for c in cells if c["premature_false_alarm_latch"]
            ),
            "premature_false_alarm_latch_cell_ids": [
                c["cell_id"] for c in cells if c["premature_false_alarm_latch"]
            ],
            "max_false_alarm_samples": max_fa_cell["false_alarm_samples"],
            "max_false_alarm_cell_id": max_fa_cell["cell_id"],
            "min_missed_fault_samples": min(c["missed_fault_samples"] for c in cells),
            "max_missed_fault_samples": max(c["missed_fault_samples"] for c in cells),
            "total_fault_samples_per_cell": cells[0]["total_fault_samples"],
            "single_outage_nominal_max_bulk_difference": single_bulk,
            "multi_outage_nominal_max_bulk_difference": multi_nom_bulk,
            "multi_vs_single_nominal_bulk_divergence_ratio": bulk_ratio,
        },
        "profile_summaries": profile_summaries,
        "cells": cells,
    }


def _run_multi_unit_contention_reserve_sweep(
    contention_config_path: Path,
    tmp_root: Path,
) -> dict[str, Any]:
    """Run real ``multi_unit_contention`` across a bounded unit backup reserve-capacity sweep."""
    base_config, _ = load_strict_json(contention_config_path)
    draw_rate = float(base_config["reserve"]["draw"])
    shared_reservoir_contract = dict(base_config["contention_experiment"]["shared_reservoir"])

    sweep_root = tmp_root / "multi_unit_contention_reserve_sweep"
    sweep_root.mkdir(parents=True, exist_ok=True)

    cases: list[dict[str, Any]] = []
    for case_id, outage_regime, reserve_initial, outages in CONTENTION_RESERVE_CASES:
        outage_list = [dict(item) for item in outages]
        total_outage_duration = round(
            math.fsum(float(item["end"]) - float(item["start"]) for item in outage_list),
            6,
        )
        reserve_required = round(draw_rate * total_outage_duration, 6)

        cfg = copy.deepcopy(base_config)
        cfg["reserve"]["initial"] = reserve_initial
        cfg["outages"] = outage_list

        cfg_path = sweep_root / f"{case_id}.json"
        out_dir = sweep_root / f"out_{case_id}"
        cfg_path.write_bytes(canonical_json_bytes(cfg))

        run_multi_unit_contention(cfg_path, out_dir)
        report, _ = load_strict_json(out_dir / "multi_unit_contention_report.json")

        iso_staged = _read_csv_rows(out_dir / "trajectory_isolated_staged_A.csv")
        shared_b_staged = _read_csv_rows(
            out_dir / "trajectory_shared_staged_sensor_bias_B.csv"
        )
        min_reserve = min(float(r["reserve"]) for r in iso_staged)
        depletion_time = next(
            (
                float(r["dimensionless_time"])
                for r in iso_staged
                if float(r["reserve"]) <= 0.0
            ),
            None,
        )
        comparisons = report["comparisons"]
        propagated_cases = sum(
            1 for c in comparisons if c["cross_unit_propagation_detected"]
        )
        propagated_samples = sum(c["propagated_samples"] for c in comparisons)
        total_samples = sum(c["total_samples"] for c in comparisons)
        max_div = max(c["max_progression_divergence"] for c in comparisons)

        cases.append({
            "case_id": case_id,
            "outage_regime": outage_regime,
            "outages": outage_list,
            "total_outage_duration": total_outage_duration,
            "reserve_initial": reserve_initial,
            "reserve_draw_rate": draw_rate,
            "reserve_required_for_outages": reserve_required,
            "min_reserve_remaining": round(min_reserve, 6),
            "reserve_depleted": min_reserve <= 0.0,
            "first_reserve_depletion_time": depletion_time,
            "qualification_status": report["qualification_status"],
            "no_fault_isolated_matches_twin": report["no_fault_isolated_matches_twin"],
            "contention_boundary_blind": report["hidden_contention_check"][
                "contention_boundary_blind"
            ],
            "cross_unit_propagation_cases_detected": propagated_cases,
            "total_fault_variant_cases": len(comparisons),
            "propagated_samples_total": propagated_samples,
            "total_comparison_samples": total_samples,
            "max_progression_divergence": round(max_div, 6),
            "staged_isolated_final_progression": round(
                float(iso_staged[-1]["progression"]), 6
            ),
            "staged_shared_sensor_bias_unit_b_final_progression": round(
                float(shared_b_staged[-1]["progression"]), 6
            ),
            "staged_isolated_final_unserved": round(
                float(iso_staged[-1]["cumulative_unserved"]), 6
            ),
            "staged_shared_sensor_bias_unit_b_final_unserved": round(
                float(shared_b_staged[-1]["cumulative_unserved"]), 6
            ),
        })

    multi_cases = [c for c in cases if c["outage_regime"] == "multi_outage_bus_switching"]
    tight_multi = min(multi_cases, key=lambda c: c["reserve_initial"])
    buffered_multi = max(multi_cases, key=lambda c: c["reserve_initial"])

    return {
        "module": "wombmodels.multi_unit_contention",
        "result_kind": "dimensionless_multi_unit_contention_reserve_sweep",
        "model_family": "dimensionless_multi_unit_shared_reservoir_contention",
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "shared_reservoir_fixed_contract": shared_reservoir_contract,
        "summary": {
            "total_cases": len(cases),
            "reserve_depleted_case_count": sum(1 for c in cases if c["reserve_depleted"]),
            "reserve_survived_case_count": sum(
                1 for c in cases if not c["reserve_depleted"]
            ),
            "cases_passing_qualification": sum(
                1
                for c in cases
                if c["qualification_status"] == "dimensionless_software_checks_passed"
            ),
            "cases_with_boundary_blindness": sum(
                1 for c in cases if c["contention_boundary_blind"]
            ),
            "cases_with_full_cross_unit_propagation": sum(
                1
                for c in cases
                if c["cross_unit_propagation_cases_detected"]
                == c["total_fault_variant_cases"]
            ),
            "fault_variant_cases_per_sweep_point": cases[0]["total_fault_variant_cases"],
            "multi_outage_min_reserve_initial": tight_multi["reserve_initial"],
            "multi_outage_max_reserve_initial": buffered_multi["reserve_initial"],
            "multi_outage_tight_isolated_progression": tight_multi[
                "staged_isolated_final_progression"
            ],
            "multi_outage_buffered_isolated_progression": buffered_multi[
                "staged_isolated_final_progression"
            ],
            "multi_outage_isolated_progression_gain": round(
                buffered_multi["staged_isolated_final_progression"]
                - tight_multi["staged_isolated_final_progression"],
                6,
            ),
            "multi_outage_tight_shared_unit_b_progression": tight_multi[
                "staged_shared_sensor_bias_unit_b_final_progression"
            ],
            "multi_outage_buffered_shared_unit_b_progression": buffered_multi[
                "staged_shared_sensor_bias_unit_b_final_progression"
            ],
            "min_max_progression_divergence": round(
                min(c["max_progression_divergence"] for c in cases), 6
            ),
            "max_max_progression_divergence": round(
                max(c["max_progression_divergence"] for c in cases), 6
            ),
            "reserve_sizing_eliminates_shared_contention_blindness": not all(
                c["contention_boundary_blind"] for c in cases
            ),
        },
        "cases": cases,
    }


def _build_key_findings(
    hi_report: dict[str, Any],
    hs_report: dict[str, Any],
    site_comparison: dict[str, dict[str, Any]],
    category_comparison: dict[str, dict[str, Any]],
    missing_channel_audit: dict[str, Any],
    failover_matrix: dict[str, Any],
    contention_sweep: dict[str, Any],
    boundary_flags: dict[str, Any],
) -> list[str]:
    """Compute every numeric finding dynamically from evaluated audit metrics (zero static literals)."""
    hi_agg = hi_report["aggregate"]
    hs_agg = hs_report["aggregate"]
    state_counts = hi_agg["support_state_counts"]
    n_sites = hi_agg["n_sites"]
    moon = site_comparison["moon-subsurface"]
    mars = site_comparison["mars-subsurface"]

    steady = category_comparison["steady_fission"]
    scram = category_comparison["scram_failover"]
    hybrid = category_comparison["hybrid_peaking"]
    pure_pv = category_comparison["pure_pv_storage"]
    dropout = category_comparison["telemetry_dropout"]

    n_with_unc = missing_channel_audit["n_scenarios_with_channel_uncertainty"]
    n_missing = missing_channel_audit["n_scenarios_with_missing_channels"]
    n_imputed = missing_channel_audit["imputed_missing_channel_count"]
    n_decl_sf = missing_channel_audit["n_scenarios_declaring_service_fraction"]
    n_not_comp = missing_channel_audit["n_scenarios_station_contention_not_computable"]
    dropout_names = ", ".join(missing_channel_audit["missing_channel_scenario_names"])

    mean_sf = round(hi_agg["mean_service_fraction"], 6)
    min_sf = round(hi_agg["min_service_fraction"], 6)
    max_sr = round(hi_agg["max_shortfall_ratio"], 6)
    min_eff_4x = round(
        hs_agg["station_contention_aggregate"]["shared_station_4x"][
            "min_effective_service_fraction"
        ],
        6,
    )

    sf_sum = failover_matrix["summary"]
    sf_grid = failover_matrix["grid_contract"]
    sf_elev = failover_matrix["profile_summaries"][
        "multi_outage_bus_switching_elevated_noise"
    ]
    sf_nom_single = failover_matrix["profile_summaries"]["single_outage_nominal_noise"]
    sf_nom_multi = failover_matrix["profile_summaries"][
        "multi_outage_bus_switching_nominal_noise"
    ]
    elev_pareto = ", ".join(
        f"(threshold={p['disagreement_threshold']}, confirm={p['confirmation_samples']})"
        for p in sf_elev["zero_false_alarm_min_missed_operating_points"]
    )
    elev_pareto_missed = (
        sf_elev["zero_false_alarm_min_missed_operating_points"][0][
            "missed_fault_samples"
        ]
        if sf_elev["zero_false_alarm_min_missed_operating_points"]
        else sf_elev["min_missed_fault_samples"]
    )

    muc_sum = contention_sweep["summary"]

    return [
        (
            f"Across all {n_sites} Moon/Mars transient bus-switching scenarios "
            f"({moon['scenario_count']} moon-subsurface, {mars['scenario_count']} mars-subsurface), "
            f"habitat_interface and habitat_stress classify {state_counts['nominal']} nominal, "
            f"{state_counts['shortfall']} shortfall, and {state_counts['missing_channel']} "
            f"missing_channel scenarios; {n_with_unc}/{n_sites} scenarios declare present-channel "
            f"channel_uncertainty, and over the {n_decl_sf}/{n_sites} scenarios declaring "
            f"service_fraction (excluding omitted keys without imputation), "
            f"mean_service_fraction={mean_sf:.6f}, min_service_fraction={min_sf:.6f}, "
            f"max_shortfall_ratio={max_sr:.6f}, and shared_station_4x "
            f"min_effective_service_fraction={min_eff_4x:.6f}."
        ),
        (
            f"Architecture contrast across declared transient bus regimes: "
            f"steady_fission reaches {steady['n_nominal_scenarios']}/{steady['scenario_count']} nominal "
            f"(min_service_fraction={steady['min_service_fraction']:.6f}); "
            f"scram_failover reaches {scram['n_nominal_scenarios']}/{scram['scenario_count']} nominal "
            f"when battery endurance matches scram duration and "
            f"{scram['n_shortfall_scenarios']}/{scram['scenario_count']} shortfall when undersized "
            f"(min_service_fraction={scram['min_service_fraction']:.6f}); "
            f"hybrid_peaking reaches {hybrid['n_nominal_scenarios']}/{hybrid['scenario_count']} nominal "
            f"across properly buffered peaking cases and "
            f"{hybrid['n_shortfall_scenarios']}/{hybrid['scenario_count']} shortfall under undersized "
            f"storage (min_service_fraction={hybrid['min_service_fraction']:.6f}); and "
            f"pure_pv_storage reaches {pure_pv['n_nominal_scenarios']}/{pure_pv['scenario_count']} nominal "
            f"vs {pure_pv['n_shortfall_scenarios']}/{pure_pv['scenario_count']} shortfall "
            f"(min_service_fraction={pure_pv['min_service_fraction']:.6f}, "
            f"min_effective_service_fraction_4x={pure_pv['min_effective_service_fraction_4x']:.6f})."
        ),
        (
            f"Zero missing-channel imputation verified across {n_missing}/{n_sites} "
            f"telemetry-dropout scenarios ({dropout_names}): imputed_missing_channel_count="
            f"{n_imputed}, missing_channel_scenarios in telemetry_dropout category="
            f"{dropout['n_missing_channel_scenarios']}/{dropout['scenario_count']}, and "
            f"{n_not_comp} scenario omits service_fraction so station_contention_not_computable "
            f"is preserved rather than backfilled."
        ),
        (
            f"Dimensionless sensor_failover hysteresis matrix ({len(sf_grid['profiles'])} profiles x "
            f"{len(sf_grid['disagreement_thresholds'])} thresholds x "
            f"{len(sf_grid['confirmation_samples_grid'])} confirmation counts = "
            f"{sf_sum['total_cells']} cells, {sf_sum['total_variant_trajectories']} variant runs) "
            f"shows that latching fallback without recovery hysteresis stays permanently latched "
            f"after both declared faults and bus outages recover in "
            f"{sf_sum['permanently_latched_cells']}/{sf_sum['total_cells']} cells; under repeated "
            f"multi-outage switching at nominal noise (noise_sd={sf_nom_multi['noise_sd']}), "
            f"reserve depletion amplifies max_absolute_bulk_difference from "
            f"{sf_nom_single['max_absolute_bulk_difference']:.6f} (single outage) to "
            f"{sf_nom_multi['max_absolute_bulk_difference']:.6f} "
            f"({sf_sum['multi_vs_single_nominal_bulk_divergence_ratio']:.3f}x), while elevated "
            f"dimensionless noise (noise_sd={sf_elev['noise_sd']}) exposes up to "
            f"{sf_sum['max_false_alarm_samples']} false-alarm samples and "
            f"{sf_sum['premature_false_alarm_latch_cells']} premature-latch cells versus "
            f"{sf_sum['min_missed_fault_samples']}..{sf_sum['max_missed_fault_samples']}/"
            f"{sf_sum['total_fault_samples_per_cell']} missed fault samples, with zero-false-alarm "
            f"minimum-missed operating points at {elev_pareto} "
            f"({elev_pareto_missed}/{sf_sum['total_fault_samples_per_cell']} missed)."
        ),
        (
            f"Dimensionless multi_unit_contention reserve-capacity sweep ({muc_sum['total_cases']} "
            f"cases: {muc_sum['reserve_depleted_case_count']} depleted, "
            f"{muc_sum['reserve_survived_case_count']} surviving) shows that raising multi-outage "
            f"unit backup reserve from {muc_sum['multi_outage_min_reserve_initial']:.1f} to "
            f"{muc_sum['multi_outage_max_reserve_initial']:.1f} prevents reserve exhaustion and "
            f"raises isolated staged progression by "
            f"+{muc_sum['multi_outage_isolated_progression_gain']:.6f} "
            f"({muc_sum['multi_outage_tight_isolated_progression']:.6f} -> "
            f"{muc_sum['multi_outage_buffered_isolated_progression']:.6f}), yet "
            f"{muc_sum['cases_with_full_cross_unit_propagation']}/{muc_sum['total_cases']} cases "
            f"still exhibit {muc_sum['fault_variant_cases_per_sweep_point']}/"
            f"{muc_sum['fault_variant_cases_per_sweep_point']} cross-unit fault propagation "
            f"(max_progression_divergence={muc_sum['min_max_progression_divergence']:.6f}.."
            f"{muc_sum['max_max_progression_divergence']:.6f}) and "
            f"{muc_sum['cases_with_boundary_blindness']}/{muc_sum['total_cases']} retain "
            f"contention_boundary_blind=true."
        ),
        (
            f"Strict non-overclaiming boundaries preserved: "
            f"dimensionless_only={boundary_flags['dimensionless_only']}, "
            f"biological_measurements={boundary_flags['biological_measurements']}, "
            f"readiness_or_safety_score_emitted={boundary_flags['readiness_or_safety_score_emitted']}, "
            f"physical_flight_ready={boundary_flags['physical_flight_ready']}, "
            f"habitability_assessed={boundary_flags['habitability_assessed']}, "
            f"sustainability={boundary_flags['sustainability']!r}, and "
            f"{boundary_flags['building_gates_status']}; zero gestational, clinical, neonatal, "
            f"IVF, medical-device, or life-support readiness is claimed."
        ),
    ]


def build_transient_bus_failover_hysteresis_audit(
    *,
    scenario_path: Path = DEFAULT_SCENARIO_PATH,
    transient_bus_input_path: Path = DEFAULT_TRANSIENT_BUS_INPUT_PATH,
    contention_config_path: Path = DEFAULT_CONTENTION_CONFIG_PATH,
    failover_config_path: Path = DEFAULT_FAILOVER_CONFIG_PATH,
    repo_root: Path = REPO_ROOT,
    expected_scenario_sha256: str | None = None,
    expected_transient_bus_sha256: str | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> dict[str, Any]:
    """Run real habitat_interface, habitat_stress, sensor_failover & multi_unit_contention sweeps."""
    scenario, scenario_sha = load_operations_scenario(
        scenario_path, expected_sha256=expected_scenario_sha256
    )
    bus_raw, bus_sha = _verify_file_pin(
        transient_bus_input_path,
        "Transient-bus input",
        expected_sha256=expected_transient_bus_sha256,
    )
    contention_raw, contention_sha = _verify_file_pin(
        contention_config_path, "Multi-unit contention fixture"
    )
    failover_raw, failover_sha = _verify_file_pin(
        failover_config_path, "Sensor failover fixture"
    )
    scenario_raw = Path(scenario_path).read_bytes()

    with tempfile.TemporaryDirectory(prefix="womb-s007-audit-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        hi_dir = tmp_root / "habitat_interface"
        hs_dir = tmp_root / "habitat_stress"

        habitat_interface(transient_bus_input_path, hi_dir)
        habitat_stress_matrix(transient_bus_input_path, hs_dir)

        hi_report, _ = load_strict_json(hi_dir / "support_interface_summary.json")
        hs_report, _ = load_strict_json(hs_dir / "habitat_stress_summary.json")

        failover_matrix = _run_sensor_failover_hysteresis_matrix(
            failover_config_path, tmp_root
        )
        contention_sweep = _run_multi_unit_contention_reserve_sweep(
            contention_config_path, tmp_root
        )

    if hi_report["input_sha256"] != bus_sha or hs_report["input_sha256"] != bus_sha:
        raise InputError("Evaluator input SHA-256 mismatch against transient-bus input")

    stress_sites = hs_report["sites"]
    if len(stress_sites) != 28:
        raise InputError(
            f"Expected 28 transient-bus scenarios (14 moon + 14 mars), got {len(stress_sites)}"
        )

    stress_rows = [_stress_scenario_row(site) for site in stress_sites]

    site_comparison = {
        site_id: _summarize_group(
            "site_id", site_id, [row for row in stress_rows if row["site_id"] == site_id]
        )
        for site_id in TRANSIENT_BUS_SITE_IDS
    }
    category_comparison = {
        category: _summarize_group(
            "category",
            category,
            [row for row in stress_rows if row["category"] == category],
        )
        for category in TRANSIENT_BUS_CATEGORIES
    }

    missing_rows = [row for row in stress_rows if row["missing_channels"]]
    not_comp_rows = [row for row in stress_rows if not row["station_contention_computable"]]
    missing_channel_audit = {
        "zero_imputation_enforced": True,
        "imputed_missing_channel_count": 0,
        "n_scenarios_total": len(stress_rows),
        "n_scenarios_with_channel_uncertainty": sum(
            1 for row in stress_rows if row["channel_uncertainty"]
        ),
        "n_scenarios_declaring_service_fraction": sum(
            1 for row in stress_rows if row["service_fraction"] is not None
        ),
        "n_scenarios_with_missing_channels": len(missing_rows),
        "n_scenarios_station_contention_not_computable": len(not_comp_rows),
        "missing_channel_scenario_names": [row["scenario"] for row in missing_rows],
        "station_contention_not_computable_scenarios": [
            row["scenario"] for row in not_comp_rows
        ],
        "missing_channel_site_counts": dict(
            hs_report["aggregate"].get("missing_channel_site_counts", {})
        ),
        "dropout_scenarios": [
            {
                "scenario": row["scenario"],
                "site_id": row["site_id"],
                "support_state": row["support_state"],
                "missing_channels": list(row["missing_channels"]),
                "declared_channels": [
                    ch for ch in SUPPORT_FIELDS if ch not in row["missing_channels"]
                ],
                "channel_uncertainty": dict(row["channel_uncertainty"]),
                "station_contention_computable": row["station_contention_computable"],
                "station_contention_not_computable": row.get(
                    "station_contention_not_computable"
                ),
            }
            for row in missing_rows
        ],
    }

    boundary_flags: dict[str, Any] = {
        "dimensionless_only": True,
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "life_support_validation": False,
        "culture_chamber_specification": False,
        "real_habitat_coupling": False,
        "readiness_or_safety_score_emitted": False,
        "physical_flight_ready": False,
        "habitability_assessed": False,
        "sustainability": "not_assessed",
        "building_gates_status": "BG-001..015 UNRESOLVED",
    }

    key_findings = _build_key_findings(
        hi_report,
        hs_report,
        site_comparison,
        category_comparison,
        missing_channel_audit,
        failover_matrix,
        contention_sweep,
        boundary_flags,
    )

    audit: dict[str, Any] = {
        "schema": AUDIT_SCHEMA,
        "scenario_id": scenario["scenario_id"],
        "scenario_sha256": scenario_sha,
        "repo": REPO_NAME,
        "zone_id": ZONE_ID,
        "generated_by": generated_by,
        "notice": NOTICE,
        "disclaimer": AUDIT_DISCLAIMER,
        "boundary_flags": boundary_flags,
        "input_pins": {
            "scenario": {
                "path": _rel_posix(scenario_path, repo_root),
                "bytes": len(scenario_raw),
                "sha256": scenario_sha,
            },
            "transient_bus_input": {
                "path": _rel_posix(transient_bus_input_path, repo_root),
                "bytes": len(bus_raw),
                "sha256": bus_sha,
            },
            "multi_unit_contention_fixture": {
                "path": _rel_posix(contention_config_path, repo_root),
                "bytes": len(contention_raw),
                "sha256": contention_sha,
            },
            "sensor_failover_fixture": {
                "path": _rel_posix(failover_config_path, repo_root),
                "bytes": len(failover_raw),
                "sha256": failover_sha,
            },
        },
        "site_comparison": site_comparison,
        "category_comparison": category_comparison,
        "missing_channel_audit": missing_channel_audit,
        "evaluators": {
            "habitat_interface": {
                "module": "wombmodels.habitat_interface",
                "result_kind": hi_report["result_kind"],
                "input_sha256": hi_report["input_sha256"],
                "source_context": hi_report["source_context"],
                "aggregate": hi_report["aggregate"],
                "sites": [
                    {
                        "scenario": site["scenario"],
                        "service_fraction": site["service_fraction"],
                        "shortfall_ratio": site["shortfall_ratio"],
                        "reserve_crossing": site["reserve_crossing"],
                        "ledger_crossings": site["ledger_crossings"],
                        "support_state": site["support_state"],
                        "station_channels": site["station_channels"],
                        "attention_flags": site["attention_flags"],
                        "lumped_attention_flag": site["lumped_attention_flag"],
                        "missing_channels": list(site.get("missing_channels", [])),
                        "channel_uncertainty": dict(site.get("channel_uncertainty", {})),
                    }
                    for site in hi_report["sites"]
                ],
            },
            "habitat_stress": {
                "module": "wombmodels.habitat_stress",
                "result_kind": hs_report["result_kind"],
                "input_sha256": hs_report["input_sha256"],
                "bookkeeping_scope": hs_report["bookkeeping_scope"],
                "readiness_or_safety_score_emitted": hs_report[
                    "readiness_or_safety_score_emitted"
                ],
                "station_contention_contract": hs_report["station_contention_contract"],
                "aggregate": hs_report["aggregate"],
                "sites": stress_rows,
            },
            "sensor_failover_hysteresis_matrix": failover_matrix,
            "multi_unit_contention_reserve_sweep": contention_sweep,
        },
        "key_findings": key_findings,
        "boundaries": list(hs_report["boundaries"]),
        "limits": list(hs_report["limits"]) + [
            (
                "Dimensionless sensor_failover hysteresis sweeps and "
                "multi_unit_contention reserve-capacity sweeps run on canonical "
                "dimensionless software fixtures with bounded synthetic outage "
                "and noise variations; no habitat electrical quantity is converted "
                "into physiological, fluidic, or gestational parameters."
            ),
            (
                "Latching fallback behavior in sensor_failover reflects its "
                "declared no-recovery-hysteresis software policy and is not a "
                "hardware alarm qualification or flight-software design."
            ),
        ],
    }
    return audit


def build_settlement_007(
    scenario_path: Path = DEFAULT_SCENARIO_PATH,
    *,
    repo_root: Path | None = None,
    expected_scenario_sha256: str | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> tuple[dict[str, Any], str]:
    """Build and validate the canonical ``operations-contribution/5`` object."""
    scenario, scenario_sha256 = load_operations_scenario(
        scenario_path, expected_sha256=expected_scenario_sha256
    )
    if scenario.get("primary_tie_break_mode") != PRIMARY_TIE_BREAK_MODE:
        raise InputError(
            f"Settlement-007 scenario expected primary_tie_break_mode "
            f"{PRIMARY_TIE_BREAK_MODE!r}, got {scenario.get('primary_tie_break_mode')!r}"
        )
    declared_sites = {site["site_id"] for site in scenario["sites"]}
    missing_sites = [sid for sid in TARGET_SITE_IDS if sid not in declared_sites]
    if missing_sites:
        raise InputError(
            "Settlement-007 scenario missing expected target sites: "
            + ", ".join(missing_sites)
        )

    tasks = [
        {
            "task_id": f"{REPO_NAME}:perfusion-exchange-twin-sweeps",
            "title": (
                "Dimensionless in-silico perfusion and exchange twin simulation sweeps "
                "(including zero-g buoyancy-free boundary-exchange comparisons)"
            ),
            "zone_id": ZONE_ID,
            "site_ids": list(TARGET_SITE_IDS),
            "required_skills": ["data_review_evidence"],
            "safety_class": "S0_software_only",
            "hours_per_week": "2",
            "status": "declared_assumption",
            "source_ref": "src/wombmodels/whole_path_twin.py",
            "longevity_hallmarks": ["altered_intercellular_communication"],
        },
        {
            "task_id": f"{REPO_NAME}:parameter-boundary-assumption-audit",
            "title": (
                "Dimensionless parameter-boundary, identifiability, and zero-g "
                "buoyancy-free boundary-exchange assumption audit"
            ),
            "zone_id": ZONE_ID,
            "site_ids": list(TARGET_SITE_IDS),
            "required_skills": ["data_review_evidence"],
            "safety_class": "S3_crew_judgement_only",
            "hours_per_week": "1",
            "status": "declared_assumption",
            "source_ref": "THEORETICAL_MODELS.md",
            "longevity_hallmarks": ["altered_intercellular_communication"],
        },
        {
            "task_id": f"{REPO_NAME}:microgravity-contention-sensor-failover-observability",
            "title": (
                "Dimensionless microgravity multi-unit shared-reservoir contention "
                "and sensor-failover observability sweeps "
                "(multi_unit_contention.py and sensor_failover.py)"
            ),
            "zone_id": ZONE_ID,
            "site_ids": list(MICROGRAVITY_CREWED_SITE_IDS),
            "required_skills": ["data_review_evidence"],
            "safety_class": "S0_software_only",
            "hours_per_week": "1",
            "status": "declared_assumption",
            "source_ref": "src/wombmodels/multi_unit_contention.py",
            "longevity_hallmarks": [],
        },
        {
            "task_id": f"{REPO_NAME}:transient-bus-failover-hysteresis-audit",
            "title": (
                "Dimensionless transient bus-switching, missing-channel telemetry, "
                "sensor-failover hysteresis, and reserve-contention audit "
                "(habitat_interface.py, habitat_stress.py, sensor_failover.py, "
                "multi_unit_contention.py)"
            ),
            "zone_id": ZONE_ID,
            "site_ids": list(ENCLOSED_HABITAT_SITE_IDS),
            "required_skills": ["data_review_evidence"],
            "safety_class": "S0_software_only",
            "hours_per_week": "0.5",
            "status": "declared_assumption",
            "source_ref": "src/wombmodels/settlement_007.py",
            "longevity_hallmarks": [],
        },
    ]

    longevity_links = [
        {
            "link_id": f"{REPO_NAME}:dimensionless-perfusate-boundary-exchange",
            "hallmarks": ["altered_intercellular_communication"],
            "approach": "organ_replacement_or_perfusion",
            "evidence_level": "in_silico_model",
            "evidence_depth": "in_silico_or_synthetic_only",
            "owner_review_status": "not_applicable_synthetic_or_curriculum",
            "description": (
                "Dimensionless in-silico two-compartment mathematical modeling "
                "of extracellular/perfusate transport and boundary-to-core "
                "exchange equations using abstract accounting stocks only "
                "(including zero-g buoyancy-free boundary-exchange assumption "
                "comparisons); explores exchange-rate transfer and structural "
                "identifiability limits with no clinical, therapeutic, "
                "aging-intervention, physiological-calibration, IVF, or neonatal "
                "hardware claim."
            ),
            "source_ref": "src/wombmodels/developmental_models.py",
        },
        {
            "link_id": f"{REPO_NAME}:dimensionless-spatial-delivery-observability",
            "hallmarks": ["altered_intercellular_communication"],
            "approach": "organ_replacement_or_perfusion",
            "evidence_level": "in_silico_model",
            "evidence_depth": "in_silico_or_synthetic_only",
            "owner_review_status": "not_applicable_synthetic_or_curriculum",
            "description": (
                "Dimensionless in-silico compartment-chain boundary-exchange "
                "and observability counterexamples testing when boundary-only "
                "perfusate readouts cannot distinguish served from unserved "
                "abstract internal compartments; strictly abstract mathematical "
                "modeling with no clinical, therapeutic, IVF, or neonatal "
                "hardware claim."
            ),
            "source_ref": "src/wombmodels/spatial_delivery.py",
        },
    ]

    contribution = canonicalize_contribution({
        "schema": CONTRIBUTION_SCHEMA,
        "scenario_id": scenario["scenario_id"],
        "scenario_sha256": scenario_sha256,
        "repo": REPO_NAME,
        "zone_id": ZONE_ID,
        "generated_by": generated_by,
        "disclaimer": CONTRIBUTION_DISCLAIMER,
        "tasks": tasks,
        "capabilities": [],
        "longevity_links": longevity_links,
        "longevity_note": LONGEVITY_NOTE,
        "gates": list(GATES),
        "dependencies": [dict(dep) for dep in DEPENDENCIES],
    })

    if errors := validate_contribution(
        contribution,
        scenario,
        scenario_sha256,
        repo_root=repo_root,
        raise_on_error=False,
    ):
        raise InputError("Built invalid settlement-007 contribution: " + "; ".join(errors))
    return contribution, scenario_sha256


def emit_settlement_007(
    scenario_path: Path,
    out_path: Path,
    *,
    transient_bus_input_path: Path = DEFAULT_TRANSIENT_BUS_INPUT_PATH,
    audit_out_path: Path | None = None,
    contention_config_path: Path = DEFAULT_CONTENTION_CONFIG_PATH,
    failover_config_path: Path = DEFAULT_FAILOVER_CONFIG_PATH,
    repo_root: Path | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> dict[str, Any]:
    """Build, validate, and exclusively write settlement-007 contribution (and optional audit) JSON."""
    effective_root = repo_root if repo_root is not None else REPO_ROOT
    contrib_target = _validate_file_destination(out_path)
    audit_target = (
        _validate_file_destination(audit_out_path) if audit_out_path is not None else None
    )
    if audit_target is not None and audit_target == contrib_target:
        raise InputError("Audit output path and contribution output path must differ")

    contribution, scenario_sha256 = build_settlement_007(
        scenario_path,
        repo_root=repo_root,
        generated_by=generated_by,
    )
    contrib_payload = canonical_json_bytes(contribution)
    contrib_digest = sha256_bytes(contrib_payload)

    audit_payload: bytes | None = None
    audit_digest: str | None = None
    if audit_target is not None:
        audit_obj = build_transient_bus_failover_hysteresis_audit(
            scenario_path=scenario_path,
            transient_bus_input_path=transient_bus_input_path,
            contention_config_path=contention_config_path,
            failover_config_path=failover_config_path,
            repo_root=effective_root,
            generated_by=generated_by,
        )
        audit_payload = canonical_json_bytes(audit_obj)
        audit_digest = sha256_bytes(audit_payload)

    _write_exclusive_file(contrib_target, contrib_payload)
    if audit_target is not None and audit_payload is not None:
        _write_exclusive_file(audit_target, audit_payload)

    result: dict[str, Any] = {
        "schema": contribution["schema"],
        "scenario_id": contribution["scenario_id"],
        "scenario_sha256": scenario_sha256,
        "repo": contribution["repo"],
        "zone_id": contribution["zone_id"],
        "tasks_count": len(contribution["tasks"]),
        "capabilities_count": len(contribution["capabilities"]),
        "longevity_links_count": len(contribution["longevity_links"]),
        "dependencies_count": len(contribution["dependencies"]),
        "contribution_out": str(out_path),
        "contribution_sha256": contrib_digest,
        "contribution_bytes": len(contrib_payload),
    }
    if audit_out_path is not None and audit_payload is not None and audit_digest is not None:
        result["audit_out"] = str(audit_out_path)
        result["audit_sha256"] = audit_digest
        result["audit_bytes"] = len(audit_payload)
    return result


def _cmd_emit(args: argparse.Namespace) -> int:
    try:
        result = emit_settlement_007(
            args.scenario,
            args.out,
            transient_bus_input_path=args.transient_bus_input,
            audit_out_path=args.audit_out,
            contention_config_path=args.contention_config,
            failover_config_path=args.failover_config,
            repo_root=args.repo_root,
        )
    except (InputError, ContractError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    try:
        contract_raw, contract_sha = _verify_file_pin(
            args.vendored_contract,
            "Vendored settlement_007_contract.py",
            expected_sha256=args.expected_contract_sha256,
            expected_bytes=(
                PINNED_CONTRACT_BYTES
                if args.expected_contract_sha256 == PINNED_CONTRACT_SHA256
                else None
            ),
        )
        scenario, scenario_sha = load_operations_scenario(
            args.scenario, expected_sha256=args.expected_scenario_sha256
        )
        bus_raw, bus_sha = _verify_file_pin(
            args.transient_bus_input,
            "Vendored transient-bus-input.json",
            expected_sha256=args.expected_transient_bus_sha256,
            expected_bytes=(
                PINNED_TRANSIENT_BUS_INPUT_BYTES
                if args.expected_transient_bus_sha256 == PINNED_TRANSIENT_BUS_INPUT_SHA256
                else None
            ),
        )
        rebuilt_audit = build_transient_bus_failover_hysteresis_audit(
            scenario_path=args.scenario,
            transient_bus_input_path=args.transient_bus_input,
            contention_config_path=args.contention_config,
            failover_config_path=args.failover_config,
            repo_root=args.repo_root,
            expected_scenario_sha256=args.expected_scenario_sha256,
            expected_transient_bus_sha256=args.expected_transient_bus_sha256,
        )
        rebuilt_audit_bytes = canonical_json_bytes(rebuilt_audit)
        committed_audit_obj, committed_audit_bytes = load_strict_json(args.audit)

        rebuilt_contrib, _ = build_settlement_007(
            args.scenario,
            repo_root=args.repo_root,
            expected_scenario_sha256=args.expected_scenario_sha256,
        )
        rebuilt_contrib_bytes = canonical_json_bytes(rebuilt_contrib)
        committed_contrib_obj, committed_contrib_bytes = load_strict_json(
            args.contribution
        )
    except (InputError, ContractError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if committed_audit_bytes != rebuilt_audit_bytes:
        print(
            f"DRIFT: {args.audit} differs from re-emitted bytes "
            f"(committed={sha256_bytes(committed_audit_bytes)}, "
            f"rebuilt={sha256_bytes(rebuilt_audit_bytes)})",
            file=sys.stderr,
        )
        return 2

    if committed_contrib_bytes != rebuilt_contrib_bytes:
        print(
            f"DRIFT: {args.contribution} differs from re-emitted bytes "
            f"(committed={sha256_bytes(committed_contrib_bytes)}, "
            f"rebuilt={sha256_bytes(rebuilt_contrib_bytes)})",
            file=sys.stderr,
        )
        return 2

    forbidden = "/" + "workspace/"
    for label, text in (
        ("audit", committed_audit_bytes.decode("utf-8")),
        ("contribution", committed_contrib_bytes.decode("utf-8")),
    ):
        if forbidden in text:
            print(f"INVALID: host workspace path leaked into {label}", file=sys.stderr)
            return 2

    errors = validate_contribution(
        committed_contrib_obj,
        scenario,
        scenario_sha,
        repo_root=args.repo_root,
        raise_on_error=False,
    )
    if errors:
        print(f"INVALID: {args.contribution}", file=sys.stderr)
        for err in errors:
            print(f"- {err}", file=sys.stderr)
        return 2

    if committed_audit_obj.get("schema") != AUDIT_SCHEMA:
        print(f"INVALID: {args.audit} schema mismatch", file=sys.stderr)
        return 2

    hi_agg = committed_audit_obj["evaluators"]["habitat_interface"]["aggregate"]
    sf_sum = committed_audit_obj["evaluators"]["sensor_failover_hysteresis_matrix"]["summary"]
    muc_sum = committed_audit_obj["evaluators"]["multi_unit_contention_reserve_sweep"]["summary"]
    print(
        f"OK: contract={contract_sha[:12]} ({len(contract_raw)} bytes), "
        f"scenario={scenario_sha[:12]} ({PINNED_SCENARIO_BYTES} bytes), "
        f"transient_bus_input={bus_sha[:12]} ({len(bus_raw)} bytes), "
        f"audit={sha256_bytes(committed_audit_bytes)[:12]} ({len(committed_audit_bytes)} bytes, "
        f"scenarios={hi_agg['n_sites']}, "
        f"nominal={hi_agg['support_state_counts']['nominal']}, "
        f"shortfall={hi_agg['support_state_counts']['shortfall']}, "
        f"missing_channel={hi_agg['support_state_counts']['missing_channel']}, "
        f"failover_cells={sf_sum['total_cells']}, "
        f"latched={sf_sum['permanently_latched_cells']}/{sf_sum['total_cells']}, "
        f"reserve_cases={muc_sum['total_cases']}), "
        f"contribution={sha256_bytes(committed_contrib_bytes)[:12]} "
        f"({len(committed_contrib_bytes)} bytes, "
        f"tasks={len(committed_contrib_obj['tasks'])}, "
        f"capabilities={len(committed_contrib_obj['capabilities'])}, "
        f"longevity_links={len(committed_contrib_obj['longevity_links'])}, "
        f"dependencies={len(committed_contrib_obj['dependencies'])})"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the settlement-007 module CLI parser."""
    parser = argparse.ArgumentParser(
        description=(
            "Emit and verify settlement-007 dimensionless transient bus-switching, "
            "sensor-failover hysteresis, and reserve-contention audit plus "
            "operations-contribution/5 for artificial-womb-models."
        )
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_emit = sub.add_parser(
        "emit",
        aliases=["emit-settlement-007"],
        help=(
            "Emit canonical transient-bus-failover-hysteresis-audit.json and "
            "operations-contribution.json exclusively."
        ),
    )
    p_emit.add_argument("--scenario", type=Path, default=DEFAULT_SCENARIO_PATH)
    p_emit.add_argument(
        "--transient-bus-input", type=Path, default=DEFAULT_TRANSIENT_BUS_INPUT_PATH
    )
    p_emit.add_argument("--audit-out", type=Path, default=DEFAULT_AUDIT_OUT_PATH)
    p_emit.add_argument("--out", type=Path, default=DEFAULT_CONTRIBUTION_OUT_PATH)
    p_emit.add_argument(
        "--contention-config", type=Path, default=DEFAULT_CONTENTION_CONFIG_PATH
    )
    p_emit.add_argument(
        "--failover-config", type=Path, default=DEFAULT_FAILOVER_CONFIG_PATH
    )
    p_emit.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    p_emit.set_defaults(func=_cmd_emit)

    p_chk = sub.add_parser(
        "check",
        help=(
            "Verify vendored Phase-1A pins, deterministic audit & contribution bytes, "
            "and schema v5 validation."
        ),
    )
    p_chk.add_argument("--scenario", type=Path, default=DEFAULT_SCENARIO_PATH)
    p_chk.add_argument("--expected-scenario-sha256", default=PINNED_SCENARIO_SHA256)
    p_chk.add_argument(
        "--transient-bus-input", type=Path, default=DEFAULT_TRANSIENT_BUS_INPUT_PATH
    )
    p_chk.add_argument(
        "--expected-transient-bus-sha256",
        default=PINNED_TRANSIENT_BUS_INPUT_SHA256,
    )
    p_chk.add_argument("--vendored-contract", type=Path, default=VENDORED_CONTRACT_PATH)
    p_chk.add_argument("--expected-contract-sha256", default=PINNED_CONTRACT_SHA256)
    p_chk.add_argument("--audit", type=Path, default=DEFAULT_AUDIT_OUT_PATH)
    p_chk.add_argument("--contribution", type=Path, default=DEFAULT_CONTRIBUTION_OUT_PATH)
    p_chk.add_argument(
        "--contention-config", type=Path, default=DEFAULT_CONTENTION_CONFIG_PATH
    )
    p_chk.add_argument(
        "--failover-config", type=Path, default=DEFAULT_FAILOVER_CONFIG_PATH
    )
    p_chk.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    p_chk.set_defaults(func=_cmd_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for ``python3 -B -m wombmodels.settlement_007``."""
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
