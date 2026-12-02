"""Synthetic settlement-006 6-habitat bus-closure audit & operations contribution v4.

AI-assisted personal hobby and learning module. Consumes the vendored
``settlement-operations-scenario/4`` contract
(``examples/settlement-006/scenario.json``), the vendored
``wombmodels.settlement_006_contract`` validator, and the vendored
``synthetic-habitat-support-interface-input/1`` electrical bus-closure handoff
(``examples/settlement-006/habitat-bus-closure-input.json``, 20 scenarios
across the 6 enclosed habitats plus ``satellite-platform`` comparing
``baseline_unmitigated``, ``led_only_4p0``, and ``bus_closed``), then runs four
existing pure-stdlib dimensionless evaluators in this repository:

1. ``wombmodels.habitat_interface.habitat_interface``
2. ``wombmodels.habitat_stress.habitat_stress_matrix``
3. ``wombmodels.multi_unit_contention._run_experiment``
4. ``wombmodels.sensor_failover.sensor_failover``

Produces two canonical deterministic UTF-8 LF JSON artifacts:

- ``examples/settlement-006/habitat-bus-closure-audit.json``
  (``dimensionless-habitat-bus-closure-audit/1``)
- ``examples/settlement-006/operations-contribution.json``
  (``operations-contribution/4``, zone ``neonatal-support-research``)

Boundaries:
- Strictly dimensionless in-silico mathematical modeling and offline
  evidence-bookkeeping only; runtime is never equated with gestational time.
- Zero biological, gestational, clinical, neonatal, IVF, medical-device,
  therapeutic, wet-lab protocol, flight, habitation, or life-support readiness
  is claimed.
- Closing an upstream synthetic electrical bus (``bus_closed`` -> ``nominal``)
  eliminates external bus-shortfall flags in synthetic bookkeeping only; it
  does NOT eliminate internal shared-reservoir fault propagation, boundary
  blindness (``multi_unit_contention``), or independent-sensor disagreement
  non-isolation (``sensor_failover``).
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
import json
import os
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

from .artifacts import InputError
from .exchange import NOTICE
from .habitat_interface import habitat_interface
from .habitat_stress import habitat_stress_matrix
from .multi_unit_contention import _run_experiment as run_multi_unit_contention
from .sensor_failover import sensor_failover
from .settlement import (
    REPO_NAME,
    ZONE_ID,
    _validate_file_destination,
    _write_exclusive_file,
)
from .settlement_006_contract import (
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
AUDIT_SCHEMA = "dimensionless-habitat-bus-closure-audit/1"

DEFAULT_SCENARIO_PATH = REPO_ROOT / "examples" / "settlement-006" / "scenario.json"
DEFAULT_BUS_CLOSURE_INPUT_PATH = (
    REPO_ROOT / "examples" / "settlement-006" / "habitat-bus-closure-input.json"
)
DEFAULT_AUDIT_OUT_PATH = (
    REPO_ROOT / "examples" / "settlement-006" / "habitat-bus-closure-audit.json"
)
DEFAULT_CONTRIBUTION_OUT_PATH = (
    REPO_ROOT / "examples" / "settlement-006" / "operations-contribution.json"
)
DEFAULT_CONTENTION_CONFIG_PATH = (
    REPO_ROOT / "examples" / "multi_unit_contention_fixture.json"
)
DEFAULT_FAILOVER_CONFIG_PATH = (
    REPO_ROOT / "examples" / "sensor_failover_fixture.json"
)
VENDORED_CONTRACT_PATH = Path(__file__).resolve().parent / "settlement_006_contract.py"

PINNED_CONTRACT_SHA256 = (
    "334ecabac318a5b1de02e80c9c0de48862f680bea3ca8269428d02e5cadc6aca"
)
PINNED_CONTRACT_BYTES = 96957

PINNED_SCENARIO_SHA256 = (
    "ede4fbba0218b1fc2a05c4cf329e0730f952c81094161a45395d13ed16e92ff8"
)
PINNED_SCENARIO_BYTES = 16069

PINNED_BUS_CLOSURE_INPUT_SHA256 = (
    "65369136972a829e452bd9c7ebedd6944e25ca7f573c1a20d3eff4e41eb4cd55"
)
PINNED_BUS_CLOSURE_INPUT_BYTES = 21522

ENCLOSED_HABITAT_SITE_IDS: tuple[str, ...] = (
    "earth-subsurface",
    "earth-underwater",
    "mars-subsurface",
    "moon-subsurface",
    "orbital-station",
    "sky-island",
)

BUS_CLOSURE_AUDIT_SITE_IDS: tuple[str, ...] = (
    "earth-subsurface",
    "moon-subsurface",
    "mars-subsurface",
    "earth-underwater",
    "orbital-station",
    "sky-island",
    "satellite-platform",
)

BUS_CLOSURE_REGIMES: tuple[str, ...] = (
    "baseline_unmitigated",
    "led_only_4p0",
    "bus_closed",
)

MICROGRAVITY_CREWED_SITE_IDS: tuple[str, ...] = (
    "deep-space-ship",
    "orbital-station",
)

TARGET_SITE_IDS: tuple[str, ...] = tuple(
    sorted((*ENCLOSED_HABITAT_SITE_IDS, "deep-space-ship"))
)

GENERATED_BY_COMMAND = (
    "PYTHONPATH=src python3 -B -m wombmodels.settlement_006 emit "
    "--scenario examples/settlement-006/scenario.json "
    "--bus-closure-input examples/settlement-006/habitat-bus-closure-input.json "
    "--audit-out examples/settlement-006/habitat-bus-closure-audit.json "
    "--out examples/settlement-006/operations-contribution.json"
)

AUDIT_DISCLAIMER = (
    "AI-assisted personal hobby and learning dimensionless habitat bus-closure "
    "stress, contention, and sensor-failover audit (settlement-006). Evaluates "
    "the vendored 20-scenario synthetic electrical bus-closure handoff "
    "(examples/settlement-006/habitat-bus-closure-input.json) with existing "
    "dimensionless evaluators (habitat_interface, habitat_stress, "
    "multi_unit_contention, sensor_failover). Strictly dimensionless software "
    "bookkeeping only: runtime is never equated with gestational time, and "
    "zero biological, gestational, clinical, neonatal, IVF, medical-device, "
    "therapeutic, wet-lab protocol, flight, habitation, or life-support "
    "readiness is claimed. BG-001..015 remain UNRESOLVED, sustainability "
    "remains not_assessed, physical_flight_ready remains false, and "
    "habitability_assessed remains false."
)

CONTRIBUTION_DISCLAIMER = (
    "AI-assisted personal hobby and learning operations contribution for "
    "artificial-womb-models (settlement-006, 14-repo active portfolio, primary "
    "tie-break policy prefer_non_humanoid_stationary_first, zone "
    "neonatal-support-research). Strictly dimensionless in-silico mathematical "
    "modeling and offline evidence-bookkeeping only; runtime is never equated "
    "with gestational time. Paired with the deterministic 20-scenario "
    "dimensionless habitat bus-closure audit in "
    "examples/settlement-006/habitat-bus-closure-audit.json (evaluated against "
    "vendored examples/settlement-006/habitat-bus-closure-input.json using "
    "habitat_interface, habitat_stress, multi_unit_contention, and "
    "sensor_failover). All weekly task hours and longevity links "
    "(evidence_depth=in_silico_or_synthetic_only, "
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
    "Developmental and acute-cannulation candidate observation files in this "
    "repository—config/observations/eixarch_2026_ep09_20_il6_candidate.json "
    "(unreviewed qualitative poster summary of acute 0-144 h post-cannulation "
    "preterm ovine serum IL-6 during fetal liquid incubator support) and "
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
    "Sustainability remains not_assessed across all 9 settlement-006 sites.",
    "deep-space-ship remains in comparative_transit_ledger bookkeeping via frozen 5/5 synthetic physical ledgers in habitat-resource-sandbox/examples/settlement-004/deep-space-ship-ledgers-v2.json against habitat-resource-sandbox/examples/spaceship-concept-boundary.json, with physical_flight_ready=false and habitability_assessed=false; neonatal-support-research tasks on deep-space-ship compare zero-g buoyancy-free boundary-exchange, shared-reservoir contention, and sensor-failover observability assumptions purely dimensionlessly.",
    "Strictly dimensionless in-silico mathematical modeling and evidence-bookkeeping only: runtime is never equated with gestational time; complete human ectogenesis, surrogacy replacement, reduced congenital defects, physiological calibration, and clinical, neonatal, IVF, medical-device, or biological readiness remain unassessed/undemonstrated.",
    "Dimensionless 6-habitat + satellite bus-closure audit (examples/settlement-006/habitat-bus-closure-audit.json, evaluated over vendored examples/settlement-006/habitat-bus-closure-input.json via habitat_interface, habitat_stress, multi_unit_contention, and sensor_failover) records synthetic bookkeeping flags only: bus_closed nominal flags do NOT establish life-support, culture-chamber, gestational, or clinical readiness and do NOT remove internal shared-reservoir contention boundary blindness or independent-sensor non-isolation.",
    "All longevity links remain strictly on altered_intercellular_communication and are graded evidence_depth=in_silico_or_synthetic_only, evidence_level=in_silico_model, and owner_review_status=not_applicable_synthetic_or_curriculum; developmental/acute-cannulation candidate files (config/observations/eixarch_2026_ep09_20_il6_candidate.json and config/observations/holm_2017_term_amino_acid_concentrations_candidate.json) are excluded from chronic_inflammation and deregulated_nutrient_sensing aging-hallmark claims, and no wet-lab assay, in-vivo validation, target engagement, or human lifespan evidence is claimed.",
    "All weekly task hours (S0_software_only twin sweeps, S0_software_only microgravity multi-unit contention & sensor-failover observability sweeps, S0_software_only 6-habitat bus-closure dimensionless stress audits, and S3_crew_judgement_only parameter-boundary/assumption audits) are synthetic illustrative declared assumptions under primary tie-break policy prefer_non_humanoid_stationary_first; no staffing schedule, hardware alarm qualification, hardware control, wet-lab protocol, biological safety score, flight clearance, or readiness percentage is emitted.",
    "Reduced-gravity (0.165 g Moon, 0.38 g Mars) and microgravity (0.0 g orbital-station and deep-space-ship) multiphase fluid dynamics remain unmodeled—microgravity inclusion is limited to dimensionless buoyancy-free boundary-exchange, shared-reservoir contention, and sensor-failover observability counterexamples; uncrewed satellite-platform and terrestrial farm site earth-surface-rural-florida carry no neonatal-support-research tasks.",
    "Live dependencies link strictly to active settlement-006 repositories (bioprinting-workbench, habitat-resource-sandbox, regen-workbench, uniStemCourseSimulators); pruned settlement-004 repositories are removed from live dependencies and remain read-only in scenario.retired_repos.",
    "Owner review and approval of synthetic settlement-006 habitat bus-closure audit and operations contribution for artificial-womb-models pending (AI-assisted personal hobby and learning prototype).",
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
            "Producer of the vendored settlement-operations-scenario/4 "
            "contract, settlement_006_contract.py validator, 20-scenario "
            "dimensionless 6-habitat + satellite bus-closure support-interface "
            "handoff (habitat-bus-closure-womb-input.json), frozen 5/5 "
            "synthetic deep-space-ship ledgers, and crew capacity assumptions "
            "across crewed research sites."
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


def _parse_scenario_site_and_regime(scenario_name: str) -> tuple[str, str]:
    for regime in BUS_CLOSURE_REGIMES:
        suffix = f"_{regime}"
        if scenario_name.endswith(suffix):
            return scenario_name[: -len(suffix)], regime
    raise InputError(
        f"Unexpected bus-closure scenario name {scenario_name!r}; "
        f"expected suffix in {BUS_CLOSURE_REGIMES!r}"
    )


def load_operations_scenario(
    path: Path,
    *,
    expected_sha256: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Read, symlink-check, strictly validate, and digest settlement-006 scenario JSON."""
    raw, digest = _verify_file_pin(
        path, "Settlement-006 scenario", expected_sha256=expected_sha256
    )
    try:
        scenario, loaded_sha = _load_ops_scenario(Path(path))
    except (ContractError, OSError) as exc:
        raise InputError(str(exc)) from exc
    if loaded_sha != digest or sha256_bytes(raw) != loaded_sha:
        raise InputError("Settlement-006 scenario changed during load")
    return scenario, loaded_sha


def _summarize_regime(regime: str, stress_sites: list[dict[str, Any]]) -> dict[str, Any]:
    matching = [
        site
        for site in stress_sites
        if _parse_scenario_site_and_regime(site["scenario"])[1] == regime
    ]
    if not matching:
        raise InputError(f"Bus-closure input contains zero scenarios for regime {regime!r}")

    service_fractions = [site["service_fraction"] for site in matching]
    shortfalls = [site["shortfall_ratio"] for site in matching]
    eff_4x = [
        entry["effective_service_fraction"]
        for site in matching
        for entry in site["station_contention_scenarios"]
        if entry["station_scenario"] == "shared_station_4x"
    ]
    sat_4x_count = sum(
        1
        for site in matching
        for entry in site["station_contention_scenarios"]
        if entry["station_scenario"] == "shared_station_4x" and entry["service_gap_saturated"]
    )
    nominal_count = sum(1 for site in matching if site["support_state"] == "nominal")
    shortfall_count = sum(1 for site in matching if site["support_state"] == "shortfall")
    thermal_count = sum(1 for site in matching if site["thermal_crossing"] is True)
    atmosphere_count = sum(1 for site in matching if site["atmosphere_crossing"] is True)
    reserve_count = sum(1 for site in matching if site["reserve_crossing"] is True)
    maintenance_count = sum(1 for site in matching if site["maintenance_crossing"] is True)

    return {
        "regime": regime,
        "scenario_count": len(matching),
        "sites": [_parse_scenario_site_and_regime(site["scenario"])[0] for site in matching],
        "n_nominal_scenarios": nominal_count,
        "n_shortfall_scenarios": shortfall_count,
        "n_reserve_crossing_scenarios": reserve_count,
        "n_thermal_crossing_scenarios": thermal_count,
        "n_atmosphere_crossing_scenarios": atmosphere_count,
        "n_maintenance_crossing_scenarios": maintenance_count,
        "min_service_fraction": round(min(service_fractions), 6),
        "max_service_fraction": round(max(service_fractions), 6),
        "mean_service_fraction": round(sum(service_fractions) / len(service_fractions), 6),
        "max_shortfall_ratio": round(max(shortfalls), 6),
        "min_effective_service_fraction_4x": round(min(eff_4x), 6),
        "mean_effective_service_fraction_4x": round(sum(eff_4x) / len(eff_4x), 6),
        "n_scenarios_4x_service_gap_saturated": sat_4x_count,
        "max_active_failure_channel_count": max(
            site["active_failure_channel_count"] for site in matching
        ),
        "max_coincident_ledger_crossings": max(
            site["coincident_ledger_crossings"] for site in matching
        ),
    }


def _site_regime_row(stress_site: dict[str, Any]) -> dict[str, Any]:
    station_map = {
        entry["station_scenario"]: entry
        for entry in stress_site["station_contention_scenarios"]
    }
    st_1x = station_map["single_station_1x"]
    st_4x = station_map["shared_station_4x"]
    return {
        "scenario": stress_site["scenario"],
        "support_state": stress_site["support_state"],
        "service_fraction": stress_site["service_fraction"],
        "service_gap": round(stress_site["service_gap"], 6),
        "shortfall_ratio": stress_site["shortfall_ratio"],
        "reserve_crossing": stress_site["reserve_crossing"],
        "atmosphere_crossing": stress_site["atmosphere_crossing"],
        "thermal_crossing": stress_site["thermal_crossing"],
        "maintenance_crossing": stress_site["maintenance_crossing"],
        "active_failure_channel_count": stress_site["active_failure_channel_count"],
        "active_failure_channels": list(stress_site["active_failure_channels"]),
        "coincident_ledger_crossings": stress_site["coincident_ledger_crossings"],
        "lumped_attention_flag": stress_site["lumped_attention_flag"],
        "effective_service_fraction_1x": round(st_1x["effective_service_fraction"], 6),
        "effective_service_fraction_4x": round(st_4x["effective_service_fraction"], 6),
        "scaled_shortfall_ratio_4x": round(st_4x["scaled_shortfall_ratio"], 6),
        "service_gap_saturated_4x": st_4x["service_gap_saturated"],
        "shortfall_ratio_saturated_4x": st_4x["shortfall_ratio_saturated"],
    }


def build_habitat_bus_closure_audit(
    *,
    scenario_path: Path = DEFAULT_SCENARIO_PATH,
    bus_closure_input_path: Path = DEFAULT_BUS_CLOSURE_INPUT_PATH,
    contention_config_path: Path = DEFAULT_CONTENTION_CONFIG_PATH,
    failover_config_path: Path = DEFAULT_FAILOVER_CONFIG_PATH,
    repo_root: Path = REPO_ROOT,
    expected_scenario_sha256: str | None = None,
    expected_bus_closure_sha256: str | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> dict[str, Any]:
    """Run real habitat_interface, habitat_stress, multi_unit_contention & sensor_failover evaluators."""
    scenario, scenario_sha = load_operations_scenario(
        scenario_path, expected_sha256=expected_scenario_sha256
    )
    bus_raw, bus_sha = _verify_file_pin(
        bus_closure_input_path,
        "Habitat bus-closure input",
        expected_sha256=expected_bus_closure_sha256,
    )
    contention_raw, contention_sha = _verify_file_pin(
        contention_config_path, "Multi-unit contention fixture"
    )
    failover_raw, failover_sha = _verify_file_pin(
        failover_config_path, "Sensor failover fixture"
    )
    scenario_raw = Path(scenario_path).read_bytes()

    with tempfile.TemporaryDirectory(prefix="womb-s006-audit-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        hi_dir = tmp_root / "habitat_interface"
        hs_dir = tmp_root / "habitat_stress"
        muc_dir = tmp_root / "multi_unit_contention"
        sf_dir = tmp_root / "sensor_failover"

        habitat_interface(bus_closure_input_path, hi_dir)
        habitat_stress_matrix(bus_closure_input_path, hs_dir)
        run_multi_unit_contention(contention_config_path, muc_dir)
        sensor_failover(failover_config_path, sf_dir)

        hi_report, _ = load_strict_json(hi_dir / "support_interface_summary.json")
        hs_report, _ = load_strict_json(hs_dir / "habitat_stress_summary.json")
        muc_report, _ = load_strict_json(muc_dir / "multi_unit_contention_report.json")
        sf_report, _ = load_strict_json(sf_dir / "sensor_failover_report.json")

    if hi_report["input_sha256"] != bus_sha or hs_report["input_sha256"] != bus_sha:
        raise InputError("Evaluator input SHA-256 mismatch against bus-closure input")

    stress_sites = hs_report["sites"]
    if len(stress_sites) != 20:
        raise InputError(
            f"Expected 20 bus-closure scenarios (6 enclosed x 3 + satellite x 2), got {len(stress_sites)}"
        )

    by_site_and_regime: dict[str, dict[str, dict[str, Any]]] = {}
    for site_entry in stress_sites:
        site_id, regime = _parse_scenario_site_and_regime(site_entry["scenario"])
        by_site_and_regime.setdefault(site_id, {})[regime] = site_entry

    per_site_progression: list[dict[str, Any]] = []
    for site_id in BUS_CLOSURE_AUDIT_SITE_IDS:
        regimes_map = by_site_and_regime.get(site_id)
        if not regimes_map or "baseline_unmitigated" not in regimes_map or "bus_closed" not in regimes_map:
            raise InputError(f"Missing baseline_unmitigated or bus_closed scenario for site {site_id!r}")
        base_row = _site_regime_row(regimes_map["baseline_unmitigated"])
        closed_row = _site_regime_row(regimes_map["bus_closed"])
        led_entry = regimes_map.get("led_only_4p0")
        led_row = _site_regime_row(led_entry) if led_entry is not None else None
        per_site_progression.append({
            "site_id": site_id,
            "neonatal_support_research_site_applicability": (
                "not_applicable_uncrewed_platform"
                if site_id == "satellite-platform"
                else "crewed_enclosed_habitat_dimensionless_only"
            ),
            "baseline_unmitigated": base_row,
            "led_only_4p0": led_row,
            "led_only_4p0_note": (
                "not_applicable_uncrewed_no_cea_led_load"
                if led_row is None
                else "shortfall_and_4x_saturation_persist_under_led_only_4p0"
            ),
            "bus_closed": closed_row,
            "delta_service_fraction_led_only_vs_baseline": (
                round(led_row["service_fraction"] - base_row["service_fraction"], 6)
                if led_row is not None
                else None
            ),
            "delta_service_fraction_bus_closed_vs_baseline": round(
                closed_row["service_fraction"] - base_row["service_fraction"], 6
            ),
            "bus_closure_clears_external_interface_flags": (
                closed_row["support_state"] == "nominal"
                and closed_row["active_failure_channel_count"] == 0
                and not closed_row["service_gap_saturated_4x"]
            ),
        })

    regime_summary = {
        regime: _summarize_regime(regime, stress_sites) for regime in BUS_CLOSURE_REGIMES
    }

    muc_propagated_cases = sum(
        1 for row in muc_report["comparisons"] if row["cross_unit_propagation_detected"]
    )
    sf_fallback_variants = sum(
        1 for row in sf_report["comparisons"] if row["fallback_ever_active"]
    )
    sf_total_fault_samples = sum(row["fault_samples"] for row in sf_report["comparisons"])
    sf_detected_fault_samples = sum(
        row["detected_fault_samples"] for row in sf_report["comparisons"]
    )
    sf_false_alarm_samples = sum(
        row["false_alarm_samples"] for row in sf_report["comparisons"]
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
        "boundary_flags": {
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
        },
        "input_pins": {
            "scenario": {
                "path": _rel_posix(scenario_path, repo_root),
                "bytes": len(scenario_raw),
                "sha256": scenario_sha,
            },
            "habitat_bus_closure_input": {
                "path": _rel_posix(bus_closure_input_path, repo_root),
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
        "regime_comparison": regime_summary,
        "per_site_closure_progression": per_site_progression,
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
                "sites": [_site_regime_row(site) for site in stress_sites],
            },
            "multi_unit_contention": {
                "module": "wombmodels.multi_unit_contention",
                "result_kind": muc_report["result_kind"],
                "model_family": muc_report["model_family"],
                "qualification_status": muc_report["qualification_status"],
                "no_fault_isolated_matches_twin": muc_report[
                    "no_fault_isolated_matches_twin"
                ],
                "biological_measurements": muc_report["biological_measurements"],
                "physiologically_calibrated": muc_report["physiologically_calibrated"],
                "human_gestation_prediction": muc_report["human_gestation_prediction"],
                "modes": muc_report["modes"],
                "variants": muc_report["variants"],
                "fault_contract": muc_report["fault_contract"],
                "hidden_contention_check": muc_report["hidden_contention_check"],
                "cross_unit_propagation_cases_detected": muc_propagated_cases,
                "total_fault_variant_cases": len(muc_report["comparisons"]),
                "comparisons": muc_report["comparisons"],
            },
            "sensor_failover": {
                "module": "wombmodels.sensor_failover",
                "result_kind": sf_report["result_kind"],
                "biological_measurements": sf_report["biological_measurements"],
                "physiologically_calibrated": sf_report["physiologically_calibrated"],
                "human_gestation_prediction": sf_report["human_gestation_prediction"],
                "modes": sf_report["modes"],
                "variants": sf_report["variants"],
                "sensor_contract": sf_report["sensor_contract"],
                "declared_control_faults": sf_report["declared_control_faults"],
                "fallback_active_variant_count": sf_fallback_variants,
                "total_fault_samples_across_variants": sf_total_fault_samples,
                "detected_fault_samples_across_variants": sf_detected_fault_samples,
                "false_alarm_samples_across_variants": sf_false_alarm_samples,
                "comparisons": sf_report["comparisons"],
            },
        },
        "key_findings": [
            (
                "All 7 baseline_unmitigated scenarios (6 enclosed habitats plus "
                "uncrewed satellite-platform) sit in support_state='shortfall' "
                "with reserve_crossing=true and thermal_crossing=true; "
                "service_fraction spans 0.117158 (moon-subsurface) to 0.309587 "
                "(orbital-station) across the 6 enclosed habitats (0.810922 on "
                "satellite-platform), and all 6 enclosed habitats saturate to "
                "effective_service_fraction=0.0 under shared_station_4x "
                "dimensionless contention bookkeeping."
            ),
            (
                "LED-only 4.0 umol/J mitigation (led_only_4p0 across the 6 "
                "enclosed habitats) raises service_fraction by only +0.009833 "
                "(moon-subsurface) to +0.019420 (orbital-station); all 6 "
                "enclosed habitats remain in support_state='shortfall' with "
                "thermal_crossing=true (and atmosphere_crossing=true on "
                "earth-underwater and sky-island) and all 6 still saturate to "
                "effective_service_fraction=0.0 under shared_station_4x."
            ),
            (
                "All 7 bus_closed scenarios reach support_state='nominal' "
                "(service_fraction=1.0, shortfall_ratio=0.0, 0 active failure "
                "channels, 0 coincident ledger crossings, 0% 4x saturation) in "
                "dimensionless habitat_interface and habitat_stress bookkeeping."
            ),
            (
                "External bus closure does NOT eliminate internal unit-level "
                "observability or shared-reservoir fault risks: "
                "multi_unit_contention confirms cross-unit propagation in 6/6 "
                "variant-fault cases with contention_boundary_blind=true "
                "(qualification_status='dimensionless_software_checks_passed'), "
                "and sensor_failover latches frozen-supplement fallback across "
                "3/3 variants (8/10 fault samples detected per variant, 0 false "
                "alarms) with fault_isolation='not_attempted' and "
                "internal_tissue_observed_by_fallback=false."
            ),
            (
                "Strictly dimensionless software bookkeeping only: zero "
                "biological, gestational, clinical, neonatal, IVF, "
                "medical-device, flight, habitation, or life-support readiness "
                "is claimed; uncrewed satellite-platform remains not_applicable "
                "for neonatal-support-research tasks and deep-space-ship "
                "remains comparative_transit_ledger (physical_flight_ready=false, "
                "habitability_assessed=false)."
            ),
        ],
        "boundaries": list(hs_report["boundaries"]),
        "limits": list(hs_report["limits"]) + [
            (
                "Multi-unit shared-reservoir contention and sensor-failover "
                "evaluations run on their canonical dimensionless software "
                "fixtures alongside the 20-scenario bus-closure interface audit; "
                "no habitat electrical quantity is converted into physiological, "
                "fluidic, or gestational parameters."
            ),
            (
                "Uncrewed satellite-platform is retained in the bus-closure "
                "audit purely as a comparison row from the vendored input handoff "
                "and carries no neonatal-support-research tasks."
            ),
        ],
    }
    return audit


def build_settlement_006(
    scenario_path: Path = DEFAULT_SCENARIO_PATH,
    *,
    repo_root: Path | None = None,
    expected_scenario_sha256: str | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> tuple[dict[str, Any], str]:
    """Build and validate the canonical ``operations-contribution/4`` object."""
    scenario, scenario_sha256 = load_operations_scenario(
        scenario_path, expected_sha256=expected_scenario_sha256
    )
    if scenario.get("primary_tie_break_mode") != PRIMARY_TIE_BREAK_MODE:
        raise InputError(
            f"Settlement-006 scenario expected primary_tie_break_mode "
            f"{PRIMARY_TIE_BREAK_MODE!r}, got {scenario.get('primary_tie_break_mode')!r}"
        )
    declared_sites = {site["site_id"] for site in scenario["sites"]}
    missing_sites = [sid for sid in TARGET_SITE_IDS if sid not in declared_sites]
    if missing_sites:
        raise InputError(
            "Settlement-006 scenario missing expected target sites: "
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
            "task_id": f"{REPO_NAME}:habitat-bus-closure-dimensionless-stress-audit",
            "title": (
                "Dimensionless 6-habitat electrical bus-closure support-interface, "
                "multi-channel stress, contention, and sensor-failover audit "
                "(habitat_interface.py, habitat_stress.py, multi_unit_contention.py, "
                "sensor_failover.py)"
            ),
            "zone_id": ZONE_ID,
            "site_ids": list(ENCLOSED_HABITAT_SITE_IDS),
            "required_skills": ["data_review_evidence"],
            "safety_class": "S0_software_only",
            "hours_per_week": "0.5",
            "status": "declared_assumption",
            "source_ref": "src/wombmodels/settlement_006.py",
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
        raise InputError("Built invalid settlement-006 contribution: " + "; ".join(errors))
    return contribution, scenario_sha256


def emit_settlement_006(
    scenario_path: Path,
    out_path: Path,
    *,
    bus_closure_input_path: Path = DEFAULT_BUS_CLOSURE_INPUT_PATH,
    audit_out_path: Path | None = None,
    contention_config_path: Path = DEFAULT_CONTENTION_CONFIG_PATH,
    failover_config_path: Path = DEFAULT_FAILOVER_CONFIG_PATH,
    repo_root: Path | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> dict[str, Any]:
    """Build, validate, and exclusively write settlement-006 contribution (and optional audit) JSON."""
    effective_root = repo_root if repo_root is not None else REPO_ROOT
    contrib_target = _validate_file_destination(out_path)
    audit_target = (
        _validate_file_destination(audit_out_path) if audit_out_path is not None else None
    )
    if audit_target is not None and audit_target == contrib_target:
        raise InputError("Audit output path and contribution output path must differ")

    contribution, scenario_sha256 = build_settlement_006(
        scenario_path,
        repo_root=repo_root,
        generated_by=generated_by,
    )
    contrib_payload = canonical_json_bytes(contribution)
    contrib_digest = sha256_bytes(contrib_payload)

    audit_payload: bytes | None = None
    audit_digest: str | None = None
    if audit_target is not None:
        audit_obj = build_habitat_bus_closure_audit(
            scenario_path=scenario_path,
            bus_closure_input_path=bus_closure_input_path,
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
        result = emit_settlement_006(
            args.scenario,
            args.out,
            bus_closure_input_path=args.bus_closure_input,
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
            "Vendored settlement_006_contract.py",
            expected_sha256=args.expected_contract_sha256,
            expected_bytes=PINNED_CONTRACT_BYTES if args.expected_contract_sha256 == PINNED_CONTRACT_SHA256 else None,
        )
        scenario, scenario_sha = load_operations_scenario(
            args.scenario, expected_sha256=args.expected_scenario_sha256
        )
        bus_raw, bus_sha = _verify_file_pin(
            args.bus_closure_input,
            "Vendored habitat-bus-closure-input.json",
            expected_sha256=args.expected_bus_closure_sha256,
            expected_bytes=PINNED_BUS_CLOSURE_INPUT_BYTES if args.expected_bus_closure_sha256 == PINNED_BUS_CLOSURE_INPUT_SHA256 else None,
        )
        rebuilt_audit = build_habitat_bus_closure_audit(
            scenario_path=args.scenario,
            bus_closure_input_path=args.bus_closure_input,
            contention_config_path=args.contention_config,
            failover_config_path=args.failover_config,
            repo_root=args.repo_root,
            expected_scenario_sha256=args.expected_scenario_sha256,
            expected_bus_closure_sha256=args.expected_bus_closure_sha256,
        )
        rebuilt_audit_bytes = canonical_json_bytes(rebuilt_audit)
        committed_audit_obj, committed_audit_bytes = load_strict_json(args.audit)

        rebuilt_contrib, _ = build_settlement_006(
            args.scenario,
            repo_root=args.repo_root,
            expected_scenario_sha256=args.expected_scenario_sha256,
        )
        rebuilt_contrib_bytes = canonical_json_bytes(rebuilt_contrib)
        committed_contrib_obj, committed_contrib_bytes = load_strict_json(args.contribution)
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

    print(
        f"OK: contract={contract_sha[:12]} ({len(contract_raw)} bytes), "
        f"scenario={scenario_sha[:12]} ({PINNED_SCENARIO_BYTES} bytes), "
        f"bus_input={bus_sha[:12]} ({len(bus_raw)} bytes), "
        f"audit={sha256_bytes(committed_audit_bytes)[:12]} ({len(committed_audit_bytes)} bytes, "
        f"scenarios={committed_audit_obj['evaluators']['habitat_interface']['aggregate']['n_sites']}, "
        f"nominal={committed_audit_obj['evaluators']['habitat_interface']['aggregate']['support_state_counts']['nominal']}, "
        f"shortfall={committed_audit_obj['evaluators']['habitat_interface']['aggregate']['support_state_counts']['shortfall']}), "
        f"contribution={sha256_bytes(committed_contrib_bytes)[:12]} ({len(committed_contrib_bytes)} bytes, "
        f"tasks={len(committed_contrib_obj['tasks'])}, "
        f"capabilities={len(committed_contrib_obj['capabilities'])}, "
        f"longevity_links={len(committed_contrib_obj['longevity_links'])}, "
        f"dependencies={len(committed_contrib_obj['dependencies'])})"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the settlement-006 module CLI parser."""
    parser = argparse.ArgumentParser(
        description=(
            "Emit and verify settlement-006 dimensionless 6-habitat bus-closure audit "
            "and operations-contribution/4 for artificial-womb-models."
        )
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_emit = sub.add_parser(
        "emit",
        aliases=["emit-settlement-006"],
        help="Emit canonical habitat-bus-closure-audit.json and operations-contribution.json exclusively.",
    )
    p_emit.add_argument("--scenario", type=Path, default=DEFAULT_SCENARIO_PATH)
    p_emit.add_argument("--bus-closure-input", type=Path, default=DEFAULT_BUS_CLOSURE_INPUT_PATH)
    p_emit.add_argument("--audit-out", type=Path, default=DEFAULT_AUDIT_OUT_PATH)
    p_emit.add_argument("--out", type=Path, default=DEFAULT_CONTRIBUTION_OUT_PATH)
    p_emit.add_argument("--contention-config", type=Path, default=DEFAULT_CONTENTION_CONFIG_PATH)
    p_emit.add_argument("--failover-config", type=Path, default=DEFAULT_FAILOVER_CONFIG_PATH)
    p_emit.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    p_emit.set_defaults(func=_cmd_emit)

    p_chk = sub.add_parser(
        "check",
        help="Verify vendored Phase-1 pins, deterministic audit & contribution bytes, and schema v4 validation.",
    )
    p_chk.add_argument("--scenario", type=Path, default=DEFAULT_SCENARIO_PATH)
    p_chk.add_argument("--expected-scenario-sha256", default=PINNED_SCENARIO_SHA256)
    p_chk.add_argument("--bus-closure-input", type=Path, default=DEFAULT_BUS_CLOSURE_INPUT_PATH)
    p_chk.add_argument("--expected-bus-closure-sha256", default=PINNED_BUS_CLOSURE_INPUT_SHA256)
    p_chk.add_argument("--vendored-contract", type=Path, default=VENDORED_CONTRACT_PATH)
    p_chk.add_argument("--expected-contract-sha256", default=PINNED_CONTRACT_SHA256)
    p_chk.add_argument("--audit", type=Path, default=DEFAULT_AUDIT_OUT_PATH)
    p_chk.add_argument("--contribution", type=Path, default=DEFAULT_CONTRIBUTION_OUT_PATH)
    p_chk.add_argument("--contention-config", type=Path, default=DEFAULT_CONTENTION_CONFIG_PATH)
    p_chk.add_argument("--failover-config", type=Path, default=DEFAULT_FAILOVER_CONFIG_PATH)
    p_chk.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    p_chk.set_defaults(func=_cmd_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for ``python3 -B -m wombmodels.settlement_006``."""
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
