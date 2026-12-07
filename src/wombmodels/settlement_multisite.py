"""Synthetic settlement-002 multi-site contribution and 7-site sensitivity matrix.

AI-assisted personal hobby and learning module. It consumes a vendored
``settlement-scenario/2`` JSON document together with two explicit-path
``synthetic-habitat-support-interface-input/1`` fixtures (by default
``examples/habitat_occupancy_fixture.json`` and
``examples/habitat_farm_water_fixture.json``), runs ``wombmodels.habitat_occupancy``
over each fixture without modifying any existing fixture or bundle, maps explicit
site-specific dimensionless gravity, power-outage, and atmosphere-outage boundary
flags across all 7 modeled sites (while preserving deferred sites such as
``deep-space-ship``), and emits:

1. A canonical ``settlement-contribution/2`` document for ``artificial-womb-models``
   (zone ``neonatal-support-research``) with all 9 canonical dimensional resources
   kept explicitly ``not_assessed`` (``null``) across all 7 sites
   (``evidence_or_dimensionless_only`` by design).
2. A canonical 7-site dimensionless sensitivity matrix
   (``dimensionless-settlement-site-sensitivity-matrix/1``) preserving
   ``missing_channels``, ``undeclared_field_cases``, ``channel_uncertainty``
   (restricted strictly to present channels), unlinked ``farm_water_handoff``
   metadata, and reduced-gravity/microgravity fluid-dynamics unmodeled status on
   Moon, Mars, orbital-station, and satellite-platform (``not_applicable`` on
   uncrewed ``satellite-platform``).

Boundaries:
- Strictly non-clinical, dimensionless software bookkeeping only.
- No sibling repository is imported or discovered at runtime.
- Zero cross-site summation, zero readiness percentages, zero biological safety
  scores, and zero imputed dimensional utility or clinical budgets.
- ``BG-001..015`` remain UNRESOLVED and ``sustainability`` remains
  ``not_assessed``.
"""
from __future__ import annotations

import math
from pathlib import Path

from .artifacts import InputError, json_bytes, sha256
from .exchange import NOTICE
from .habitat_interface import (
    SUPPORT_FIELDS,
    _read_interface,
    _site_summary,
    _validate,
)
from .habitat_occupancy import (
    OCCUPANCY_BOUNDARIES,
    OCCUPANCY_LIMITS,
    _build as _build_occupancy_rollup,
    _site_has_undeclared,
)
from .settlement import (
    CANONICAL_RESOURCES,
    REPO_NAME,
    REQUIRED_SERVICES,
    VALID_RESOURCE_DIRECTIONS,
    VALID_RESOURCE_STATUSES,
    VALID_SERVICE_DIRECTIONS,
    VALID_SERVICE_STATUSES,
    ZONE_ID,
    _extract_farm_water_handoff,
    _format_missing_note,
    _is_non_empty_str,
    _read_regular_json,
    _validate_file_destination,
    _write_exclusive_file,
)

SCENARIO_V2_SCHEMA = "settlement-scenario/2"
CONTRIBUTION_V2_SCHEMA = "settlement-contribution/2"
SENSITIVITY_MATRIX_SCHEMA = "dimensionless-settlement-site-sensitivity-matrix/1"

VALID_SITE_TIERS = frozenset({"priority_integrated", "comparative_exploration"})
VALID_APPLICABILITIES = frozenset({"applicable", "limited_envelope", "not_applicable"})

REQUIRED_SITE_META_KEYS = frozenset({
    "site_id",
    "title",
    "tier",
    "gravity_g",
    "atmosphere_mode",
    "resupply_mode",
    "source_fixture",
})
REQUIRED_CONTRIBUTION_V2_KEYS = frozenset({
    "schema",
    "scenario_id",
    "scenario_sha256",
    "repo",
    "zone_id",
    "synthetic",
    "site_profiles",
    "services",
    "dependencies",
    "gates",
    "generated_by",
})
REQUIRED_SITE_PROFILE_KEYS = frozenset({
    "site_id",
    "applicability",
    "applicability_note",
    "resources",
})

EXPECTED_SITE_IDS = (
    "earth-subsurface",
    "earth-underwater",
    "mars-subsurface",
    "moon-subsurface",
    "orbital-station",
    "satellite-platform",
    "sky-island",
)

GENERATED_BY_COMMAND = (
    "PYTHONPATH=src python3 -B -m wombmodels settlement-multisite "
    "--scenario examples/settlement-002/scenario.json "
    "--occupancy-fixture examples/habitat_occupancy_fixture.json "
    "--farm-water-fixture examples/habitat_farm_water_fixture.json "
    "--out examples/settlement-002/contribution.json "
    "--matrix-out examples/settlement-002/site-sensitivity-matrix.json"
)

SENSITIVITY_BOUNDARIES = (
    *OCCUPANCY_BOUNDARIES,
    "Multi-site sensitivity matrix output is synthetic, AI-assisted hobby/learning "
    "bookkeeping only: BG-001..015 remain UNRESOLVED, integrated deep-space-ship "
    "remains deferred, and sustainability remains not_assessed across all 7 sites.",
    "Dimensionless software fixture fields are never promoted into dimensional daily "
    "resource budgets, chamber utilities, or clinical patient allocations; all 9 "
    "canonical resources remain not_assessed (null) across all 7 modeled sites.",
    "Reduced-gravity (0.165 g Moon, 0.38 g Mars) and microgravity (0.0 g orbital "
    "station and satellite platform) fluid dynamics, multiphase gas-liquid transport, "
    "and developmental mechanics are explicitly unmodeled in artificial-womb-models.",
)

SENSITIVITY_LIMITS = (
    *OCCUPANCY_LIMITS,
    "No readiness percentage, biological safety score, clinical claim, or human "
    "gestation prediction is produced for any site.",
    "Zero cross-site summation: each of the 7 settlement sites and each rolled-up "
    "fixture scenario keeps its own un-summed dimensionless boundary row.",
    "The uncrewed or periodically tended satellite-platform is explicitly marked "
    "not_applicable for the neonatal-support-research zone.",
)

SITE_BOUNDARY_SPECS: dict[str, dict] = {
    "earth-subsurface": {
        "applicability": "applicable",
        "crewed_habitat_context": True,
        "applicability_note": (
            "Priority 1.0 g terrestrial subsurface reference site for dimensionless "
            "perfusion, exchange, and habitat-occupancy support-interface software "
            "modeling (strictly non-clinical; all 9 dimensional resources remain "
            "not_assessed, BG-001..015 unresolved, and sustainability not_assessed)."
        ),
        "gravity_regime": "earth_1g_baseline",
        "fluid_dynamics_status": "earth_1g_dimensionless_reference_only",
        "reduced_or_microgravity_unmodeled": False,
        "gravity_unmodeled_phenomena": [
            "dimensional_fluid_mechanics_and_physiological_calibration_unmodeled",
        ],
        "gravity_note": (
            "1.0 g terrestrial baseline matches the nominal gravity context of the "
            "dimensionless software fixtures; physical fluid calibration and biological "
            "fidelity remain unmodeled."
        ),
        "power_exposure_mode": "subsurface_wall_power_and_backup_reserve_outage_envelope",
        "power_channel_evaluation_status": "dimensionless_fixture_mapped",
        "power_note": (
            "Maps directly to dimensionless wall-power interruption and finite backup "
            "reserve outage channels without asserting dimensional kWh/day demand."
        ),
        "atmosphere_exposure_mode": "enclosed_subsurface_scrubber_and_o2_makeup_dependency",
        "integrated_atmosphere_ledger_in_scenario": True,
        "atmosphere_note": (
            "Scenario includes an integrated subsurface atmosphere ledger; this repo "
            "contributes dimensionless atmosphere-crossing and oxygen_makeup_enabled "
            "bookkeeping only, with O2 mass flow kept not_assessed."
        ),
        "resupply_note": (
            "Local and optional surface resupply context; farm_water_handoff remains "
            "an unlinked shape reference (report_sha256: null) and spare unit masses "
            "remain not_assessed."
        ),
    },
    "earth-underwater": {
        "applicability": "limited_envelope",
        "crewed_habitat_context": True,
        "applicability_note": (
            "1.0 g comparative underwater site in a limited dimensionless modeling "
            "envelope: surface-umbilical power/water interruption and pressurized "
            "subsea gas-exchange boundaries are unmodeled, and the standalone scenario "
            "fixture carries no integrated atmosphere or maintenance ledger (strictly "
            "non-clinical; all 9 dimensional resources remain not_assessed)."
        ),
        "gravity_regime": "earth_1g_baseline",
        "fluid_dynamics_status": "earth_1g_dimensionless_reference_only",
        "reduced_or_microgravity_unmodeled": False,
        "gravity_unmodeled_phenomena": [
            "dimensional_fluid_mechanics_and_physiological_calibration_unmodeled",
            "pressurized_subsea_ambient_pressure_and_gas_solubility",
        ],
        "gravity_note": (
            "1.0 g terrestrial gravity holds, so reduced-gravity fluidics mismatch is "
            "not triggered, but pressurized subsea ambient pressure, dissolved-gas "
            "solubility, and physical fluid calibration remain unmodeled."
        ),
        "power_exposure_mode": "surface_umbilical_power_interruption_envelope",
        "power_channel_evaluation_status": "dimensionless_fixture_mapped",
        "power_note": (
            "Interruptible surface umbilical power feed maps only to dimensionless "
            "reserve-crossing and shortfall indicators; subsea bus sizing and outage "
            "duration budgets remain not_assessed."
        ),
        "atmosphere_exposure_mode": "pressurized_subsea_umbilical_atmosphere_unintegrated",
        "integrated_atmosphere_ledger_in_scenario": False,
        "atmosphere_note": (
            "Pressurized subsea umbilical atmosphere and hyperbaric gas-handling "
            "boundaries have no integrated atmosphere ledger in the comparative "
            "fixture; dimensional O2 demand remains not_assessed."
        ),
        "resupply_note": (
            "Interruptible surface umbilical resupply; unlinked farm_water_handoff "
            "and unmodeled spare unit masses remain explicit gaps."
        ),
    },
    "mars-subsurface": {
        "applicability": "limited_envelope",
        "crewed_habitat_context": True,
        "applicability_note": (
            "Priority subsurface site at 0.38 g in a limited dimensionless modeling "
            "envelope: reduced-gravity fluid dynamics, multiphase gas-liquid transport, "
            "hydrostatic scaling, and hypogravity developmental mechanics are unmodeled "
            "in artificial-womb-models, alongside pressurized thin-CO2 external "
            "atmosphere-outage and infrequent transfer-window boundaries (strictly "
            "non-clinical; all 9 dimensional resources remain not_assessed)."
        ),
        "gravity_regime": "reduced_gravity",
        "fluid_dynamics_status": "unmodeled_reduced_gravity_fluid_dynamics",
        "reduced_or_microgravity_unmodeled": True,
        "gravity_unmodeled_phenomena": [
            "reduced_gravity_buoyancy_and_convection",
            "multiphase_gas_liquid_separation_at_0_38g",
            "hydrostatic_pressure_head_scaling",
            "hypogravity_developmental_and_wall_mechanics",
        ],
        "gravity_note": (
            "0.38 g Martian gravity places perfusion fluidics, bubble separation, "
            "hydrostatic gradients, and mechanical accommodation outside the uncalibrated "
            "1.0 g dimensionless fixtures; reduced-gravity fluid dynamics are unmodeled."
        ),
        "power_exposure_mode": "mars_subsurface_generation_and_long_transfer_reserve_envelope",
        "power_channel_evaluation_status": "dimensionless_fixture_mapped",
        "power_note": (
            "Subsurface Mars power outages and multi-channel reserve/shortfall stress "
            "are represented only by dimensionless occupancy-rollup markers; dimensional "
            "kWh/day demand remains not_assessed."
        ),
        "atmosphere_exposure_mode": "pressurized_thin_co2_external_zero_ambient_o2_boundary",
        "integrated_atmosphere_ledger_in_scenario": True,
        "atmosphere_note": (
            "Scenario includes a Mars subsurface atmosphere ledger, but external thin "
            "CO2 offers zero breathable ambient O2 fallback during atmosphere outages; "
            "only dimensionless crossing markers are mapped and O2 demand is not_assessed."
        ),
        "resupply_note": (
            "Infrequent interplanetary transfer windows leave spare-part unit masses, "
            "consumables logistics, and unlinked farm_water_handoff as open boundaries."
        ),
    },
    "moon-subsurface": {
        "applicability": "limited_envelope",
        "crewed_habitat_context": True,
        "applicability_note": (
            "Priority subsurface site at 0.165 g in a limited dimensionless modeling "
            "envelope: reduced-gravity fluid dynamics, multiphase degassing, convective "
            "transport, and hypogravity developmental mechanics are unmodeled in "
            "artificial-womb-models, alongside pressurized vacuum-external atmosphere-"
            "outage and extended lunar-night power/resupply boundaries (strictly "
            "non-clinical; all 9 dimensional resources remain not_assessed)."
        ),
        "gravity_regime": "reduced_gravity",
        "fluid_dynamics_status": "unmodeled_reduced_gravity_fluid_dynamics",
        "reduced_or_microgravity_unmodeled": True,
        "gravity_unmodeled_phenomena": [
            "reduced_gravity_buoyancy_and_convection",
            "multiphase_gas_liquid_separation_at_0_165g",
            "hydrostatic_pressure_head_scaling",
            "hypogravity_developmental_and_wall_mechanics",
        ],
        "gravity_note": (
            "0.165 g lunar gravity alters buoyancy-driven convection, degassing, and "
            "hydrostatic head well beyond dimensionless software fixtures; reduced-"
            "gravity fluid dynamics are explicitly unmodeled."
        ),
        "power_exposure_mode": "lunar_night_and_extended_reserve_outage_envelope",
        "power_channel_evaluation_status": "dimensionless_fixture_mapped",
        "power_note": (
            "Extended lunar-night power and thermal outage exposure is tracked only as "
            "dimensionless reserve/shortfall/missing-channel markers; dimensional "
            "electricity and storage budgets remain not_assessed."
        ),
        "atmosphere_exposure_mode": "pressurized_vacuum_external_zero_ambient_pressure_boundary",
        "integrated_atmosphere_ledger_in_scenario": True,
        "atmosphere_note": (
            "Scenario includes a Moon subsurface atmosphere ledger under external vacuum; "
            "atmosphere outages carry zero ambient pressure fallback, while this repo "
            "emits dimensionless crossing flags only and keeps O2 mass not_assessed."
        ),
        "resupply_note": (
            "Periodic orbital resupply leaves consumables masses and unlinked "
            "farm_water_handoff (report_sha256: null) explicitly not_assessed."
        ),
    },
    "orbital-station": {
        "applicability": "limited_envelope",
        "crewed_habitat_context": True,
        "applicability_note": (
            "Comparative 0.0 g pressurized orbital station in a limited dimensionless "
            "modeling envelope: microgravity fluid dynamics (zero buoyancy, capillary-"
            "dominated two-phase flow, non-buoyant degassing) and microgravity "
            "developmental mechanics are unmodeled, and the standalone orbital fixture "
            "omits integrated atmosphere and maintenance ledgers (strictly non-clinical; "
            "all 9 dimensional resources remain not_assessed)."
        ),
        "gravity_regime": "microgravity",
        "fluid_dynamics_status": "unmodeled_microgravity_fluid_dynamics",
        "reduced_or_microgravity_unmodeled": True,
        "gravity_unmodeled_phenomena": [
            "zero_buoyancy_microgravity_convection",
            "capillary_dominated_two_phase_perfusion",
            "non_buoyant_gas_liquid_degassing",
            "microgravity_developmental_and_wall_mechanics",
        ],
        "gravity_note": (
            "0.0 g microgravity removes buoyancy-driven phase separation and natural "
            "convection; microgravity fluid dynamics and developmental mechanics are "
            "completely unmodeled in artificial-womb-models."
        ),
        "power_exposure_mode": "intermittent_orbital_power_window_envelope",
        "power_channel_evaluation_status": "dimensionless_fixture_mapped",
        "power_note": (
            "Intermittent external orbital power windows map only to abstract "
            "dimensionless service-fraction and reserve-crossing flags; orbital power "
            "budgets remain not_assessed."
        ),
        "atmosphere_exposure_mode": "pressurized_microgravity_atmosphere_ledger_unintegrated",
        "integrated_atmosphere_ledger_in_scenario": False,
        "atmosphere_note": (
            "Pressurized microgravity atmosphere depends on forced ventilation and "
            "closed-loop scrubbing without an integrated atmosphere ledger in the "
            "standalone orbital fixture; dimensional O2 demand remains not_assessed."
        ),
        "resupply_note": (
            "Periodic cargo-vehicle resupply leaves fluidics consumables mass, "
            "water-recovery sizing, and unlinked farm_water_handoff not_assessed."
        ),
    },
    "satellite-platform": {
        "applicability": "not_applicable",
        "crewed_habitat_context": False,
        "applicability_note": (
            "Not applicable: uncrewed or periodically tended 0.0 g microgravity "
            "satellite platform with eclipse-cycling power windows, minimal resupply, "
            "no resident crewed medical-research habitat zone, and unmodeled "
            "microgravity fluid dynamics (all 9 dimensional resources remain not_assessed)."
        ),
        "gravity_regime": "microgravity",
        "fluid_dynamics_status": "not_applicable_uncrewed_microgravity_unmodeled",
        "reduced_or_microgravity_unmodeled": True,
        "gravity_unmodeled_phenomena": [
            "zero_buoyancy_microgravity_convection",
            "capillary_dominated_two_phase_perfusion",
            "non_buoyant_gas_liquid_degassing",
            "uncrewed_platform_no_habitable_perfusion_zone",
        ],
        "gravity_note": (
            "0.0 g uncrewed satellite platform: microgravity fluid dynamics are "
            "unmodeled and the neonatal-support-research zone is not applicable to an "
            "uncrewed platform."
        ),
        "power_exposure_mode": "not_applicable_uncrewed_eclipse_cycling",
        "power_channel_evaluation_status": "not_applicable_uncrewed",
        "power_note": (
            "Eclipse-cycling power windows on an uncrewed satellite platform are "
            "outside the crewed perfusion-support research zone (not_applicable; "
            "dimensional electricity demand remains not_assessed)."
        ),
        "atmosphere_exposure_mode": "not_applicable_uncrewed_no_habitable_atmosphere_zone",
        "integrated_atmosphere_ledger_in_scenario": False,
        "atmosphere_note": (
            "Uncrewed/tended satellite platform carries no continuous habitable "
            "atmosphere zone or integrated O2 ledger; marked not_applicable with "
            "dimensional O2 demand kept not_assessed."
        ),
        "resupply_note": (
            "Minimal eclipse-cycling resupply on an uncrewed platform; neonatal-"
            "support-research zone is not_applicable and farm_water_handoff remains "
            "unlinked (report_sha256: null)."
        ),
    },
    "sky-island": {
        "applicability": "limited_envelope",
        "crewed_habitat_context": True,
        "applicability_note": (
            "1.0 g comparative high-altitude sky-island site in a limited dimensionless "
            "modeling envelope: intermittent wind-power outages, atmospheric "
            "condensation water dependence, high-altitude ambient pressure/thermal "
            "enclosure boundaries, and absence of an integrated atmosphere/maintenance "
            "ledger are unmodeled (strictly non-clinical; all 9 dimensional resources "
            "remain not_assessed)."
        ),
        "gravity_regime": "earth_1g_baseline",
        "fluid_dynamics_status": "earth_1g_dimensionless_reference_only",
        "reduced_or_microgravity_unmodeled": False,
        "gravity_unmodeled_phenomena": [
            "dimensional_fluid_mechanics_and_physiological_calibration_unmodeled",
            "high_altitude_low_ambient_pressure_and_thermal_enclosure",
        ],
        "gravity_note": (
            "1.0 g gravity holds on the high-altitude platform, avoiding hypogravity "
            "fluidics mismatch, while low ambient pressure, thermal enclosure swings, "
            "and physical fluid calibration remain unmodeled."
        ),
        "power_exposure_mode": "intermittent_wind_generation_outage_envelope",
        "power_channel_evaluation_status": "dimensionless_fixture_mapped",
        "power_note": (
            "Intermittent wind-generation power outages map only to dimensionless "
            "service-fraction and reserve-crossing channels; dimensional kWh/day "
            "storage and load budgets remain not_assessed."
        ),
        "atmosphere_exposure_mode": "high_altitude_enclosure_atmosphere_ledger_unintegrated",
        "integrated_atmosphere_ledger_in_scenario": False,
        "atmosphere_note": (
            "High-altitude wind/condensation comparative fixture has no integrated "
            "atmosphere or O2 ledger; pressure-enclosure gas exchange is unmodeled and "
            "dimensional O2 demand remains not_assessed."
        ),
        "resupply_note": (
            "Intermittent wind and atmospheric condensation water context; unlinked "
            "farm_water_handoff (report_sha256: null) and unmodeled spare unit masses "
            "remain explicit gaps."
        ),
    },
}


def _is_valid_nonneg_number(value: object) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and value >= 0
    )


def load_scenario_v2(path: Path) -> tuple[dict, bytes, str]:
    """Read and validate a vendored ``settlement-scenario/2`` JSON file."""
    document, raw = _read_regular_json(path, "Settlement scenario v2")
    if document.get("schema") != SCENARIO_V2_SCHEMA:
        raise InputError(f"Settlement scenario schema must be {SCENARIO_V2_SCHEMA}")
    if not _is_non_empty_str(document.get("scenario_id")):
        raise InputError("Settlement scenario must declare a non-empty scenario_id")
    if document.get("synthetic") is not True:
        raise InputError("Settlement scenario must declare synthetic=true")
    if not _is_non_empty_str(document.get("disclaimer")):
        raise InputError("Settlement scenario must declare a non-empty disclaimer")

    horizon = document.get("horizon_days")
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon <= 0:
        raise InputError("Settlement scenario horizon_days must be a positive integer")
    population = document.get("population")
    if (
        not isinstance(population, dict)
        or isinstance(population.get("residents"), bool)
        or not isinstance(population.get("residents"), int)
        or population["residents"] <= 0
    ):
        raise InputError("Settlement scenario population.residents must be a positive integer")

    resources = document.get("resources")
    if (
        not isinstance(resources, list)
        or not all(_is_non_empty_str(item) for item in resources)
        or len(set(resources)) != len(resources)
    ):
        raise InputError("Settlement scenario resources must be unique non-empty strings")
    missing_resources = [res for res in CANONICAL_RESOURCES if res not in resources]
    if missing_resources:
        raise InputError(
            "Settlement scenario missing canonical resources: " + ", ".join(missing_resources)
        )

    sites = document.get("sites")
    if not isinstance(sites, list) or not sites:
        raise InputError("Settlement scenario must declare a non-empty sites list")
    seen_sites: set[str] = set()
    for index, site in enumerate(sites):
        if not isinstance(site, dict):
            raise InputError(f"Settlement scenario sites[{index}] must be an object")
        if set(site.keys()) != REQUIRED_SITE_META_KEYS:
            raise InputError(
                f"Settlement scenario sites[{index}] must have exact keys "
                f"{sorted(REQUIRED_SITE_META_KEYS)}"
            )
        sid = site["site_id"]
        if not _is_non_empty_str(sid):
            raise InputError(f"Settlement scenario sites[{index}].site_id must be non-empty")
        if sid in seen_sites:
            raise InputError(f"Settlement scenario duplicates site_id: {sid}")
        seen_sites.add(sid)
        if site["tier"] not in VALID_SITE_TIERS:
            raise InputError(f"Settlement scenario sites[{index}].tier invalid: {site['tier']}")
        if not _is_valid_nonneg_number(site["gravity_g"]):
            raise InputError(
                f"Settlement scenario sites[{index}].gravity_g must be finite and non-negative"
            )
        for field in ("title", "atmosphere_mode", "resupply_mode", "source_fixture"):
            if not _is_non_empty_str(site[field]):
                raise InputError(f"Settlement scenario sites[{index}].{field} must be non-empty")
        if sid not in SITE_BOUNDARY_SPECS:
            raise InputError(f"Unsupported site_id in settlement-scenario/2: {sid}")
    missing_sites = [sid for sid in EXPECTED_SITE_IDS if sid not in seen_sites]
    if missing_sites:
        raise InputError(
            "Settlement scenario missing required sites: " + ", ".join(missing_sites)
        )

    deferred = document.get("deferred_sites")
    if not isinstance(deferred, list):
        raise InputError("Settlement scenario deferred_sites must be a list")
    for index, item in enumerate(deferred):
        if not isinstance(item, dict):
            raise InputError(f"Settlement scenario deferred_sites[{index}] must be an object")
        for field in ("site_id", "status", "boundary_ref", "reason"):
            if not _is_non_empty_str(item.get(field)):
                raise InputError(
                    f"Settlement scenario deferred_sites[{index}].{field} must be non-empty"
                )

    zones = document.get("zones")
    if not isinstance(zones, list) or not zones:
        raise InputError("Settlement scenario must declare a non-empty zones list")
    zone_map: dict[str, set[str]] = {}
    for index, zone in enumerate(zones):
        if not isinstance(zone, dict):
            raise InputError(f"Settlement scenario zones[{index}] must be an object")
        zid = zone.get("zone_id")
        repos = zone.get("repos")
        if not _is_non_empty_str(zid):
            raise InputError(f"Settlement scenario zones[{index}].zone_id must be non-empty")
        if zid in zone_map:
            raise InputError(f"Settlement scenario duplicates zone_id: {zid}")
        if not isinstance(repos, list) or not repos or not all(_is_non_empty_str(r) for r in repos):
            raise InputError(
                f"Settlement scenario zones[{index}].repos must be a non-empty string list"
            )
        zone_map[zid] = set(repos)
    if ZONE_ID not in zone_map or REPO_NAME not in zone_map[ZONE_ID]:
        raise InputError(
            f"Settlement scenario must declare repo {REPO_NAME!r} under zone {ZONE_ID!r}"
        )

    services = document.get("services")
    if not isinstance(services, list) or not services:
        raise InputError("Settlement scenario must declare a non-empty services list")
    service_providers: dict[str, str] = {}
    for index, svc in enumerate(services):
        if not isinstance(svc, dict):
            raise InputError(f"Settlement scenario services[{index}] must be an object")
        sid = svc.get("service_id")
        provider = svc.get("provider_zone")
        if not _is_non_empty_str(sid) or not _is_non_empty_str(provider):
            raise InputError(
                f"Settlement scenario services[{index}] requires service_id and provider_zone"
            )
        if sid in service_providers:
            raise InputError(f"Settlement scenario duplicates service_id: {sid}")
        service_providers[sid] = provider
    missing_services = [sid for sid in REQUIRED_SERVICES if sid not in service_providers]
    if missing_services:
        raise InputError(
            "Settlement scenario missing required services: " + ", ".join(missing_services)
        )
    if service_providers["perfusion_life_support_modeling"] != ZONE_ID:
        raise InputError(
            "Settlement scenario service perfusion_life_support_modeling must be owned by "
            f"{ZONE_ID!r}"
        )

    return document, raw, sha256(raw)


def _rollup_fixture_detailed(path: Path, fixture_role: str) -> dict:
    """Run ``habitat_occupancy`` rollup and preserve per-scenario dimensionless signals."""
    document, raw = _read_interface(path)
    validated = _validate(document)
    report, _case_rows = _build_occupancy_rollup(validated, document, raw)
    fixture_name = Path(path).name

    missing_channels_by_site: dict[str, list[str]] = {}
    channel_uncertainty_by_site: dict[str, dict[str, float]] = {}
    undeclared_fields_by_site: dict[str, dict[str, dict[str, list[int]]]] = {}
    undeclared_unmet_by_site: dict[str, dict[str, list[int]]] = {}
    missing_channel_site_counts = {channel: 0 for channel in SUPPORT_FIELDS}

    spare_enabled = 0
    spare_disabled = 0
    spare_undeclared = 0
    reserve_or_shortfall_sites: list[str] = []
    per_scenario_signals: list[dict] = []

    for validated_site, rolled_site in zip(validated["sites"], report["sites"]):
        scenario = rolled_site["scenario"]
        iface_summary = _site_summary(validated_site)

        missing = list(iface_summary.get("missing_channels", []))
        if missing:
            missing_channels_by_site[scenario] = missing
            for channel in missing:
                missing_channel_site_counts[channel] += 1

        uncertainty = dict(iface_summary.get("channel_uncertainty", {}))
        if uncertainty:
            for channel in uncertainty:
                if channel in missing:
                    raise InputError(
                        f"{fixture_name}:{scenario} assigns uncertainty to missing channel {channel}"
                    )
            channel_uncertainty_by_site[scenario] = uncertainty

        autonomy_undeclared = dict(rolled_site["autonomy"]["undeclared_field_cases"])
        occupancy_undeclared = dict(rolled_site["occupancy"]["undeclared_field_cases"])
        if _site_has_undeclared(rolled_site):
            undeclared_fields_by_site[scenario] = {
                "autonomy": autonomy_undeclared,
                "occupancy": occupancy_undeclared,
            }

        unmet_undeclared = {
            res_name: list(rolled_site["autonomy"]["unmet"][res_name]["undeclared_cases"])
            for res_name in ("energy_kwh", "water_l", "food_kg")
            if rolled_site["autonomy"]["unmet"][res_name]["undeclared_cases"]
        }
        if unmet_undeclared:
            undeclared_unmet_by_site[scenario] = unmet_undeclared

        spares = rolled_site["occupancy"]["spare_deliveries_enabled"]
        spare_enabled += len(spares["enabled_cases"])
        spare_disabled += len(spares["disabled_cases"])
        spare_undeclared += len(spares["undeclared_cases"])

        reserve_flag = validated_site["reserve_crossing"] is True
        shortfall_val = validated_site["shortfall_ratio"]
        shortfall_active = shortfall_val is not None and shortfall_val > 0.0
        if reserve_flag or shortfall_active:
            reserve_or_shortfall_sites.append(scenario)

        per_scenario_signals.append({
            "scenario": scenario,
            "support_state": rolled_site["support_state"],
            "service_fraction": validated_site["service_fraction"],
            "reserve_crossing": validated_site["reserve_crossing"],
            "shortfall_ratio": validated_site["shortfall_ratio"],
            "atmosphere_crossing": validated_site["atmosphere_crossing"],
            "thermal_crossing": validated_site["thermal_crossing"],
            "maintenance_crossing": validated_site["maintenance_crossing"],
            "missing_channels": missing,
            "channel_uncertainty": uncertainty,
            "n_autonomy_cases": rolled_site["autonomy"]["n_cases"],
            "n_occupancy_cases": rolled_site["occupancy"]["n_cases"],
            "autonomy_undeclared_field_cases": autonomy_undeclared,
            "occupancy_undeclared_field_cases": occupancy_undeclared,
            "max_coincident_channels": rolled_site["correlation"]["max_coincident_channels"],
            "n_correlated_cases": len(rolled_site["correlation"]["correlated_cases"]),
        })

    aggregate = report["aggregate"]
    return {
        "fixture_role": fixture_role,
        "fixture_name": fixture_name,
        "input_sha256": report["input_sha256"],
        "source_context": dict(report["source_context"]),
        "n_sites": aggregate["n_sites"],
        "support_state_counts": dict(aggregate["support_state_counts"]),
        "total_autonomy_cases": aggregate["total_autonomy_cases"],
        "total_occupancy_cases": aggregate["total_occupancy_cases"],
        "reserve_or_shortfall_sites": reserve_or_shortfall_sites,
        "missing_channel_markers": {
            "n_sites_with_missing_channels": len(missing_channels_by_site),
            "per_site_missing_channels": missing_channels_by_site,
            "missing_channel_site_counts": missing_channel_site_counts,
        },
        "undeclared_field_markers": {
            "n_sites_with_undeclared_ledger_fields": aggregate[
                "n_sites_with_undeclared_ledger_fields"
            ],
            "per_site_undeclared_field_cases": undeclared_fields_by_site,
            "per_site_undeclared_unmet_resources": undeclared_unmet_by_site,
            "channel_undeclared_site_counts": dict(aggregate["channel_undeclared_site_counts"]),
        },
        "channel_uncertainty_markers": {
            "n_sites_with_channel_uncertainty": len(channel_uncertainty_by_site),
            "per_site_channel_uncertainty": channel_uncertainty_by_site,
        },
        "correlated_multichannel": {
            "n_sites_with_correlated_multichannel_cases": aggregate[
                "n_sites_with_correlated_multichannel_cases"
            ],
            "total_cases_with_multiple_active_channels": aggregate[
                "total_cases_with_multiple_active_channels"
            ],
            "max_coincident_channels": aggregate["max_coincident_channels"],
            "active_channel_site_counts": dict(aggregate["active_channel_site_counts"]),
        },
        "spare_deliveries_counts": {
            "enabled": spare_enabled,
            "disabled": spare_disabled,
            "undeclared": spare_undeclared,
        },
        "farm_water_handoff": _extract_farm_water_handoff(document),
        "per_scenario_dimensionless_signals": per_scenario_signals,
        "cross_site_summation": False,
    }


def _site_resources(
    site_meta: dict,
    spec: dict,
    occ_summary: dict,
    farm_summary: dict,
) -> list[dict]:
    """Build all 9 canonical resource entries for one site, strictly ``not_assessed``."""
    sid = site_meta["site_id"]
    gravity_g = site_meta["gravity_g"]
    applicability = spec["applicability"]
    occ_name = occ_summary["fixture_name"]
    farm_name = farm_summary["fixture_name"]
    occ_missing_note = _format_missing_note(occ_summary)
    farm_missing_note = _format_missing_note(farm_summary)
    occ_undeclared = occ_summary["undeclared_field_markers"][
        "n_sites_with_undeclared_ledger_fields"
    ]
    occ_uncertainty = occ_summary["channel_uncertainty_markers"][
        "n_sites_with_channel_uncertainty"
    ]
    farm_uncertainty = farm_summary["channel_uncertainty_markers"][
        "n_sites_with_channel_uncertainty"
    ]
    occ_atmo_active = occ_summary["correlated_multichannel"]["active_channel_site_counts"][
        "atmosphere"
    ]
    occ_atmo_undeclared = occ_summary["undeclared_field_markers"][
        "channel_undeclared_site_counts"
    ]["atmosphere"]
    farm_atmo_active = farm_summary["correlated_multichannel"]["active_channel_site_counts"][
        "atmosphere"
    ]
    occ_spares = occ_summary["spare_deliveries_counts"]
    farm_spares = farm_summary["spare_deliveries_counts"]
    farm_handoff = farm_summary["farm_water_handoff"]
    if farm_handoff is not None:
        handoff_note = (
            f"farm_water_handoff schema={farm_handoff['schema']} "
            f"reservoir_capacity_l={farm_handoff['reservoir_capacity_l']} "
            f"report_sha256={'null' if farm_handoff['report_sha256'] is None else farm_handoff['report_sha256']}"
        )
    else:
        handoff_note = "no farm_water_handoff block declared"

    gravity_flag = (
        f"reduced-gravity/microgravity fluid dynamics unmodeled at {gravity_g} g"
        if spec["reduced_or_microgravity_unmodeled"]
        else f"1.0 g dimensionless reference only (fluid mechanics uncalibrated)"
    )
    site_prefix = (
        f"[{sid}; {applicability}; {gravity_g} g; {gravity_flag}]"
    )
    matrix_ref = "examples/settlement-002/site-sensitivity-matrix.json"

    return [
        {
            "resource": "electricity_kwh_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"{site_prefix} Power-outage axis={spec['power_exposure_mode']}. "
                f"Rolled up {occ_name} ({occ_summary['n_sites']} synthetic scenarios; "
                f"{occ_missing_note}; {occ_undeclared} undeclared-ledger scenario(s); "
                f"{occ_uncertainty} declared uncertainty scenario(s)) and {farm_name} "
                f"({farm_summary['n_sites']} synthetic scenarios; {farm_missing_note}; "
                f"{farm_uncertainty} declared uncertainty scenario(s)). All unmet energy_kwh "
                "entries are invented dimensionless software quantities (zero cross-site "
                "summation), and COMPUTE_CALIBRATION_T07_MEASUREMENTS_2026-10-11.json records "
                "wall seconds only; dimensional daily electricity demand is not_assessed."
            ),
            "source_ref": (
                f"{matrix_ref}; examples/{occ_name}; examples/{farm_name}; "
                "COMPUTE_CALIBRATION_T07_MEASUREMENTS_2026-10-11.json"
            ),
        },
        {
            "resource": "water_l_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"{site_prefix} Resupply mode={site_meta['resupply_mode']}. Rolled up "
                f"{occ_name} ({occ_undeclared} scenario(s) with explicit undeclared water_l / "
                f"ledger markers) and {farm_name} ({handoff_note}; farm minute clock kept "
                "separate and never joined or summed across sites). All water_l, "
                "reclaimed_water_l, and unmet_withdrawal_l values are invented dimensionless "
                "quantities; dimensional daily water demand is not_assessed (no clinical or "
                "perfusion fluid budget)."
            ),
            "source_ref": f"{matrix_ref}; examples/{occ_name}; examples/{farm_name}",
        },
        {
            "resource": "floor_area_m2",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"{site_prefix} SYSTEM_DESIGN.md and "
                "config/schematics/ectogenesis_platform_v1.json present conceptual functional "
                "architectures with unresolved physical dimensions, and "
                "platform-requirements-model emits dimensionless capability worksheets only. "
                "Site floor area is not_assessed and not imputed."
            ),
            "source_ref": f"{matrix_ref}; SYSTEM_DESIGN.md; examples/platform_requirements_fixture.json",
        },
        {
            "resource": "crew_hours_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"{site_prefix} COMPUTE_CALIBRATION_T07_2026-10-11.md records that researcher "
                "and AI-agent hours are unmeasured and unverified, and "
                "station-observability-model / habitat-occupancy-rollup produce dimensionless "
                "software bookkeeping rather than site staffing schedules. Daily crew hours "
                "remain not_assessed and not imputed."
            ),
            "source_ref": (
                f"{matrix_ref}; COMPUTE_CALIBRATION_T07_2026-10-11.md; "
                "examples/station_observability_fixture.json"
            ),
        },
        {
            "resource": "robot_hours_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"{site_prefix} config/schematics/ectogenesis_platform_v1.json depicts "
                "conceptual robotic servicing with human override, but artificial-womb-models "
                "defines no hardware servicing schedule or site robot-hours budget. Daily "
                "robot hours remain not_assessed."
            ),
            "source_ref": (
                f"{matrix_ref}; SYSTEM_DESIGN.md; "
                "config/schematics/ectogenesis_platform_v1.json"
            ),
        },
        {
            "resource": "drone_flight_minutes_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"{site_prefix} artificial-womb-models covers offline dimensionless exchange, "
                "perfusion evidence, and habitat support-interface bookkeeping only; aerial "
                "drone flight minutes are outside repository scope across all 7 sites and "
                "remain not_assessed."
            ),
            "source_ref": f"{matrix_ref}; docs/CROSS_PROJECT_LINKS.md",
        },
        {
            "resource": "oxygen_kg_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"{site_prefix} Atmosphere-outage axis={spec['atmosphere_exposure_mode']} "
                f"(scenario atmosphere_mode={site_meta['atmosphere_mode']}, "
                f"integrated_atmosphere_ledger={str(spec['integrated_atmosphere_ledger_in_scenario']).lower()}). "
                f"Rolled-up fixtures declare oxygen_makeup_enabled="
                f"{str(occ_summary['source_context']['oxygen_makeup_enabled']).lower()}/"
                f"{str(farm_summary['source_context']['oxygen_makeup_enabled']).lower()} and "
                f"dimensionless atmosphere crossings ({occ_name}: {occ_atmo_active} active, "
                f"{occ_atmo_undeclared} undeclared; {farm_name}: {farm_atmo_active} active), "
                "while exchange_fixture.json uses dimensionless stocks only. Dimensional O2 "
                "mass flow remains not_assessed and never imputed."
            ),
            "source_ref": (
                f"{matrix_ref}; examples/{occ_name}; examples/{farm_name}; "
                "examples/exchange_fixture.json"
            ),
        },
        {
            "resource": "consumables_kg_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"{site_prefix} Resupply mode={site_meta['resupply_mode']}. "
                f"habitat_occupancy.py rolls up boolean spare_deliveries_enabled flags "
                f"({occ_name}: {occ_spares['enabled']} enabled, {occ_spares['disabled']} "
                f"disabled, {occ_spares['undeclared']} undeclared; {farm_name}: "
                f"{farm_spares['enabled']} enabled, {farm_spares['disabled']} disabled, "
                f"{farm_spares['undeclared']} undeclared) without unit masses, and "
                "platform-requirements-model leaves prices and material masses unknown. "
                "Daily consumables mass remains not_assessed."
            ),
            "source_ref": (
                f"{matrix_ref}; examples/{occ_name}; examples/{farm_name}; "
                "examples/platform_requirements_fixture.json"
            ),
        },
        {
            "resource": "food_kcal_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"{site_prefix} habitat_occupancy.py rolls up dimensionless unmet food_kg "
                f"fields across {occ_name} ({occ_undeclared} scenario(s) with explicit "
                f"undeclared markers) and {farm_name} ({farm_summary['total_autonomy_cases']} "
                "autonomy cases) with no kcal/kg conversion and no resident dietary model in "
                "artificial-womb-models. Daily food kcal demand remains not_assessed."
            ),
            "source_ref": f"{matrix_ref}; examples/{occ_name}; examples/{farm_name}",
        },
    ]


def _validate_contribution_v2(
    contribution: dict,
    scenario: dict,
    scenario_sha256: str,
) -> None:
    """Strictly validate the emitted ``settlement-contribution/2`` object."""
    keys = set(contribution.keys())
    if keys != REQUIRED_CONTRIBUTION_V2_KEYS:
        raise InputError(
            f"Contribution v2 keys mismatch: missing={sorted(REQUIRED_CONTRIBUTION_V2_KEYS - keys)}, "
            f"extra={sorted(keys - REQUIRED_CONTRIBUTION_V2_KEYS)}"
        )
    if contribution["schema"] != CONTRIBUTION_V2_SCHEMA:
        raise InputError(f"Contribution schema must be {CONTRIBUTION_V2_SCHEMA}")
    if contribution["scenario_id"] != scenario["scenario_id"]:
        raise InputError("Contribution scenario_id mismatch")
    if contribution["scenario_sha256"] != scenario_sha256:
        raise InputError("Contribution scenario_sha256 mismatch")
    if contribution["synthetic"] is not True:
        raise InputError("Contribution synthetic must be true")
    if contribution["repo"] != REPO_NAME or contribution["zone_id"] != ZONE_ID:
        raise InputError("Contribution repo/zone_id mismatch")
    if not _is_non_empty_str(contribution["generated_by"]):
        raise InputError("Contribution generated_by must be a non-empty string")

    expected_sites = sorted(s["site_id"] for s in scenario["sites"])
    site_profiles = contribution["site_profiles"]
    if not isinstance(site_profiles, list) or len(site_profiles) != len(expected_sites):
        raise InputError(f"site_profiles must contain {len(expected_sites)} entries")
    observed_sites = [sp.get("site_id") for sp in site_profiles if isinstance(sp, dict)]
    if observed_sites != expected_sites:
        raise InputError(
            f"site_profiles must be sorted by site_id {expected_sites}, got {observed_sites}"
        )

    for sp_idx, sp in enumerate(site_profiles):
        if set(sp.keys()) != REQUIRED_SITE_PROFILE_KEYS:
            raise InputError(f"site_profiles[{sp_idx}] has unexpected keys")
        if sp["applicability"] not in VALID_APPLICABILITIES:
            raise InputError(f"site_profiles[{sp_idx}].applicability invalid")
        if not _is_non_empty_str(sp["applicability_note"]):
            raise InputError(f"site_profiles[{sp_idx}].applicability_note must be non-empty")
        seen_resources: set[str] = set()
        seen_pairs: set[tuple[str, str]] = set()
        for r_idx, entry in enumerate(sp["resources"]):
            if set(entry.keys()) != {
                "resource",
                "direction",
                "value",
                "status",
                "basis",
                "source_ref",
            }:
                raise InputError(f"site_profiles[{sp_idx}].resources[{r_idx}] has unexpected keys")
            res = entry["resource"]
            direction = entry["direction"]
            status = entry["status"]
            value = entry["value"]
            if res not in CANONICAL_RESOURCES:
                raise InputError(f"Unknown resource {res!r}")
            if direction not in VALID_RESOURCE_DIRECTIONS:
                raise InputError(f"Invalid direction {direction!r}")
            pair = (res, direction)
            if pair in seen_pairs:
                raise InputError(f"Duplicate resource/direction pair {pair} in {sp['site_id']}")
            seen_pairs.add(pair)
            seen_resources.add(res)
            if status not in VALID_RESOURCE_STATUSES:
                raise InputError(f"Invalid resource status {status!r}")
            if status != "not_assessed" or value is not None:
                raise InputError(
                    "artificial-womb-models is evidence_or_dimensionless_only: "
                    f"{sp['site_id']}.{res} must stay not_assessed with value=null"
                )
            if not _is_non_empty_str(entry["basis"]) or not _is_non_empty_str(entry["source_ref"]):
                raise InputError(f"{sp['site_id']}.{res} requires non-empty basis and source_ref")
        if seen_resources != set(CANONICAL_RESOURCES):
            raise InputError(f"{sp['site_id']} must cover all 9 canonical resources")

    zone_ids = {zone["zone_id"] for zone in scenario["zones"]}
    canonical_services = {svc["service_id"] for svc in scenario["services"]}
    seen_svcs: set[tuple[str, str, str | None]] = set()
    for index, svc in enumerate(contribution["services"]):
        if set(svc.keys()) != {
            "service_id",
            "direction",
            "counterpart_zone",
            "status",
            "description",
        }:
            raise InputError(f"services[{index}] has unexpected keys")
        sid = svc["service_id"]
        direction = svc["direction"]
        counterpart = svc["counterpart_zone"]
        status = svc["status"]
        if sid not in canonical_services:
            raise InputError(f"services[{index}].service_id is not canonical: {sid}")
        if direction not in VALID_SERVICE_DIRECTIONS:
            raise InputError(f"services[{index}].direction invalid: {direction}")
        if counterpart is not None and counterpart not in zone_ids:
            raise InputError(f"services[{index}].counterpart_zone invalid: {counterpart}")
        if status not in VALID_SERVICE_STATUSES:
            raise InputError(f"services[{index}].status invalid: {status}")
        if not _is_non_empty_str(svc["description"]):
            raise InputError(f"services[{index}].description must be non-empty")
        key = (sid, direction, counterpart)
        if key in seen_svcs:
            raise InputError(f"Duplicate service entry: {key}")
        seen_svcs.add(key)

    seen_deps: set[tuple[str, str]] = set()
    for index, dep in enumerate(contribution["dependencies"]):
        if set(dep.keys()) != {"on_repo", "reason"}:
            raise InputError(f"dependencies[{index}] must have keys on_repo and reason")
        if not _is_non_empty_str(dep["on_repo"]) or not _is_non_empty_str(dep["reason"]):
            raise InputError(f"dependencies[{index}] requires non-empty on_repo and reason")
        pair = (dep["on_repo"], dep["reason"])
        if pair in seen_deps:
            raise InputError(f"Duplicate dependency: {pair}")
        seen_deps.add(pair)

    gates = contribution["gates"]
    if not isinstance(gates, list) or not all(_is_non_empty_str(g) for g in gates):
        raise InputError("Contribution gates must be a list of non-empty strings")
    if len(set(gates)) != len(gates):
        raise InputError("Contribution gates must not contain duplicates")


def build_settlement_multisite(
    scenario_path: Path,
    occupancy_fixture: Path,
    farm_water_fixture: Path,
    *,
    generated_by: str = GENERATED_BY_COMMAND,
) -> tuple[dict, dict]:
    """Build the validated ``settlement-contribution/2`` and 7-site sensitivity matrix."""
    scenario, _scenario_raw, scenario_sha256 = load_scenario_v2(scenario_path)
    occ_summary = _rollup_fixture_detailed(occupancy_fixture, "occupancy_rollup")
    farm_summary = _rollup_fixture_detailed(farm_water_fixture, "farm_water_interface")

    occ_name = occ_summary["fixture_name"]
    farm_name = farm_summary["fixture_name"]
    occ_missing_sites = occ_summary["missing_channel_markers"]["n_sites_with_missing_channels"]
    farm_missing_sites = farm_summary["missing_channel_markers"]["n_sites_with_missing_channels"]
    occ_undeclared_sites = occ_summary["undeclared_field_markers"][
        "n_sites_with_undeclared_ledger_fields"
    ]
    farm_undeclared_sites = farm_summary["undeclared_field_markers"][
        "n_sites_with_undeclared_ledger_fields"
    ]
    occ_uncertainty_sites = occ_summary["channel_uncertainty_markers"][
        "n_sites_with_channel_uncertainty"
    ]
    farm_uncertainty_sites = farm_summary["channel_uncertainty_markers"][
        "n_sites_with_channel_uncertainty"
    ]
    farm_handoff = farm_summary["farm_water_handoff"]
    unlinked_handoff = farm_handoff is not None and farm_handoff["report_sha256"] is None

    total_fixture_scenarios = occ_summary["n_sites"] + farm_summary["n_sites"]
    total_autonomy_cases = (
        occ_summary["total_autonomy_cases"] + farm_summary["total_autonomy_cases"]
    )
    total_occupancy_cases = (
        occ_summary["total_occupancy_cases"] + farm_summary["total_occupancy_cases"]
    )
    total_missing_scenarios = occ_missing_sites + farm_missing_sites
    total_undeclared_scenarios = occ_undeclared_sites + farm_undeclared_sites
    total_uncertainty_scenarios = occ_uncertainty_sites + farm_uncertainty_sites

    sorted_site_metas = sorted(scenario["sites"], key=lambda item: item["site_id"])
    site_profiles: list[dict] = []
    matrix_sites: list[dict] = []
    applicability_counts = {"applicable": 0, "limited_envelope": 0, "not_applicable": 0}

    for site_meta in sorted_site_metas:
        sid = site_meta["site_id"]
        spec = SITE_BOUNDARY_SPECS[sid]
        applicability = spec["applicability"]
        applicability_counts[applicability] += 1

        site_profiles.append({
            "site_id": sid,
            "applicability": applicability,
            "applicability_note": spec["applicability_note"],
            "resources": _site_resources(site_meta, spec, occ_summary, farm_summary),
        })

        matrix_sites.append({
            "site_id": sid,
            "title": site_meta["title"],
            "tier": site_meta["tier"],
            "gravity_g": site_meta["gravity_g"],
            "atmosphere_mode": site_meta["atmosphere_mode"],
            "resupply_mode": site_meta["resupply_mode"],
            "source_fixture": site_meta["source_fixture"],
            "applicability": applicability,
            "applicability_note": spec["applicability_note"],
            "crewed_habitat_context": spec["crewed_habitat_context"],
            "gravity_regime": spec["gravity_regime"],
            "fluid_dynamics_gravity_status": spec["fluid_dynamics_status"],
            "reduced_or_microgravity_fluid_dynamics_unmodeled": spec[
                "reduced_or_microgravity_unmodeled"
            ],
            "physical_fluid_calibration_status": "not_calibrated_dimensionless_only",
            "sensitivity_axes": {
                "gravity": {
                    "gravity_g": site_meta["gravity_g"],
                    "regime": spec["gravity_regime"],
                    "fluid_dynamics_status": spec["fluid_dynamics_status"],
                    "reduced_or_microgravity_unmodeled": spec["reduced_or_microgravity_unmodeled"],
                    "unmodeled_phenomena": list(spec["gravity_unmodeled_phenomena"]),
                    "note": spec["gravity_note"],
                },
                "power_outage": {
                    "exposure_mode": spec["power_exposure_mode"],
                    "channel_evaluation_status": spec["power_channel_evaluation_status"],
                    "relevant_fixture_channels": [
                        "service_fraction",
                        "reserve_crossing",
                        "shortfall_ratio",
                    ],
                    "fixture_observed_markers": {
                        "occupancy_rollup_reserve_or_shortfall_scenarios": list(
                            occ_summary["reserve_or_shortfall_sites"]
                        ),
                        "farm_water_reserve_or_shortfall_scenarios": list(
                            farm_summary["reserve_or_shortfall_sites"]
                        ),
                        "occupancy_rollup_missing_channel_scenarios": sorted(
                            occ_summary["missing_channel_markers"]["per_site_missing_channels"]
                        ),
                        "farm_water_missing_channel_scenarios": sorted(
                            farm_summary["missing_channel_markers"]["per_site_missing_channels"]
                        ),
                        "declared_channel_uncertainty_scenarios": {
                            "occupancy_rollup": sorted(
                                occ_summary["channel_uncertainty_markers"][
                                    "per_site_channel_uncertainty"
                                ]
                            ),
                            "farm_water_interface": sorted(
                                farm_summary["channel_uncertainty_markers"][
                                    "per_site_channel_uncertainty"
                                ]
                            ),
                        },
                    },
                    "dimensional_power_budget_status": "not_assessed",
                    "note": spec["power_note"],
                },
                "atmosphere_outage": {
                    "atmosphere_mode": site_meta["atmosphere_mode"],
                    "exposure_mode": spec["atmosphere_exposure_mode"],
                    "integrated_atmosphere_ledger_in_scenario": spec[
                        "integrated_atmosphere_ledger_in_scenario"
                    ],
                    "relevant_fixture_channels": ["atmosphere_crossing"],
                    "fixture_observed_markers": {
                        "occupancy_oxygen_makeup_enabled": occ_summary["source_context"][
                            "oxygen_makeup_enabled"
                        ],
                        "farm_water_oxygen_makeup_enabled": farm_summary["source_context"][
                            "oxygen_makeup_enabled"
                        ],
                        "occupancy_atmosphere_active_scenarios": occ_summary[
                            "correlated_multichannel"
                        ]["active_channel_site_counts"]["atmosphere"],
                        "occupancy_atmosphere_undeclared_scenarios": occ_summary[
                            "undeclared_field_markers"
                        ]["channel_undeclared_site_counts"]["atmosphere"],
                        "farm_water_atmosphere_active_scenarios": farm_summary[
                            "correlated_multichannel"
                        ]["active_channel_site_counts"]["atmosphere"],
                    },
                    "dimensional_o2_budget_status": "not_assessed",
                    "note": spec["atmosphere_note"],
                },
                "resupply_and_water_handoff": {
                    "resupply_mode": site_meta["resupply_mode"],
                    "farm_water_handoff_linked": (
                        farm_handoff is not None and farm_handoff["report_sha256"] is not None
                    ),
                    "farm_water_handoff_schema": (
                        farm_handoff["schema"] if farm_handoff is not None else None
                    ),
                    "farm_water_handoff_report_sha256": (
                        farm_handoff["report_sha256"] if farm_handoff is not None else None
                    ),
                    "spare_deliveries_unit_masses_status": "not_assessed",
                    "note": spec["resupply_note"],
                },
            },
            "preserved_fixture_boundary_flags": {
                "missing_channels_preserved": True,
                "undeclared_field_cases_preserved": True,
                "channel_uncertainty_restricted_to_present_channels": True,
                "farm_water_handoff_unlinked": unlinked_handoff,
                "dimensional_resources_all_not_assessed": True,
                "readiness_percentage_emitted": False,
                "biological_safety_score_emitted": False,
            },
        })

    services = [
        {
            "service_id": "perfusion_life_support_modeling",
            "direction": "provides",
            "counterpart_zone": "medical-research",
            "status": "derived",
            "description": (
                "Dimensionless 7-site gravity, power-outage, and atmosphere-outage "
                "sensitivity matrix plus perfusion/exchange and habitat-occupancy "
                "support-interface rollup modeling (synthetic non-clinical research only; "
                f"mapped {len(site_profiles)} sites "
                f"[{applicability_counts['applicable']} applicable, "
                f"{applicability_counts['limited_envelope']} limited_envelope, "
                f"{applicability_counts['not_applicable']} not_applicable] from "
                f"{total_fixture_scenarios} fixture scenarios, {total_autonomy_cases} "
                f"autonomy cases, and {total_occupancy_cases} occupancy cases across "
                f"{occ_name} and {farm_name}, preserving {total_missing_scenarios} "
                f"missing-channel scenario(s), {total_undeclared_scenarios} "
                f"undeclared-ledger scenario(s), and {total_uncertainty_scenarios} declared "
                "channel-uncertainty scenario(s) with zero cross-site summation and zero "
                "readiness or clinical safety scores)."
            ),
        },
        {
            "service_id": "power_and_water_utilities",
            "direction": "needs",
            "counterpart_zone": "life-support",
            "status": "planned",
            "description": (
                "Needs dimensional site-specific electrical bus and bulk/recycled water "
                "utility coupling from life-support across crewed sites beyond the current "
                "dimensionless synthetic-habitat-support-interface-input/1 bookkeeping "
                "fixtures; real habitat coupling remains open work."
            ),
        },
        {
            "service_id": "air_revitalization",
            "direction": "needs",
            "counterpart_zone": "life-support",
            "status": "planned",
            "description": (
                "Needs dimensional O2 replenishment and CO2 scrubbing supply from "
                "life-support across crewed sites beyond the synthetic "
                "oxygen_makeup_enabled context and dimensionless atmosphere crossing "
                "markers rolled up from examples/habitat_occupancy_fixture.json."
            ),
        },
        {
            "service_id": "oxygen_transport_modeling",
            "direction": "needs",
            "counterpart_zone": "bio-lab",
            "status": "planned",
            "description": (
                "Needs comparative diffusion-reaction oxygen transport modeling from "
                "bio-lab to complement artificial-womb-models's dimensionless "
                "two-compartment transport and spatial-delivery fixtures across gravity "
                "regimes (non-clinical modeling only)."
            ),
        },
        {
            "service_id": "evidence_desk",
            "direction": "needs",
            "counterpart_zone": "medical-research",
            "status": "evidence_only",
            "description": (
                "Needs reproducible cross-study evidence cataloging and SHA-256 "
                "verification via medical-research (aligned with optional read-only "
                "wombmodels desk-status discovery; synthetic outputs are never registered "
                "as biological assays)."
            ),
        },
    ]

    dependencies = [
        {
            "on_repo": "habitat-resource-sandbox",
            "reason": (
                "Link-only producer of the settlement-scenario/2 7-site contract and the "
                "synthetic-habitat-support-interface-input/1 document shape consumed by "
                "habitat-occupancy-rollup and settlement-multisite; dimensional power, "
                "water, and atmosphere coupling remains open work."
            ),
        },
        {
            "on_repo": "rural-florida-agriculture",
            "reason": (
                "Link-only shape reference for farm_water_handoff in "
                "examples/habitat_farm_water_fixture.json (report_sha256 remains null; "
                "farm minute clock stays separate and is never summed across sites)."
            ),
        },
        {
            "on_repo": "organoid-oxygen-lab",
            "reason": (
                "Bio-lab oxygen transport and diffusion-reaction modeling counterpart for "
                "the oxygen_transport_modeling service need (non-clinical research modeling only)."
            ),
        },
        {
            "on_repo": "regen-workbench",
            "reason": (
                "Optional read-only ResearchDesk bridge (wombmodels desk-status) and "
                "evidence_desk cataloging counterpart for ectogenesis blueprint discovery "
                "without registering synthetic outputs as biological assays."
            ),
        },
    ]

    gates = [
        "Owner review and approval of synthetic settlement-002 7-site scenario, sensitivity matrix, and artificial-womb-models contribution pending.",
        "BG-001..015 remain UNRESOLVED (human authority required; constructionBlocked=true, nonHabitable=true).",
        "Sustainability remains not_assessed across all 7 modeled sites.",
        "Integrated deep-space-ship remains explicitly deferred pending the five physical ledgers recorded in examples/spaceship-concept-boundary.json.",
        "Strictly non-clinical dimensionless software modeling only: complete human ectogenesis, surrogacy replacement, reduced congenital defects, physiological calibration, and biological/clinical readiness remain unassessed/undemonstrated.",
        "Reduced-gravity (0.165 g Moon, 0.38 g Mars) and microgravity (0.0 g orbital-station, satellite-platform) fluid dynamics, multiphase transport, and developmental mechanics remain unmodeled; uncrewed satellite-platform is not_applicable.",
        "No readiness percentage, biological safety score, cross-site summation, or imputed dimensional resource budget is emitted; missing support channels, undeclared ledger fields, declared per-channel uncertainties, and unlinked farm_water_handoff report_sha256 remain explicit gaps.",
        "No real habitat coupling, closed-loop hardware control, device specification, or live clinical protocol is established.",
    ]

    contribution = {
        "schema": CONTRIBUTION_V2_SCHEMA,
        "scenario_id": scenario["scenario_id"],
        "scenario_sha256": scenario_sha256,
        "repo": REPO_NAME,
        "zone_id": ZONE_ID,
        "synthetic": True,
        "site_profiles": site_profiles,
        "services": services,
        "dependencies": dependencies,
        "gates": gates,
        "generated_by": generated_by,
    }
    _validate_contribution_v2(contribution, scenario, scenario_sha256)

    reduced_or_micro_sites = [
        item["site_id"]
        for item in matrix_sites
        if item["reduced_or_microgravity_fluid_dynamics_unmodeled"]
    ]
    not_applicable_sites = [
        item["site_id"]
        for item in matrix_sites
        if item["applicability"] == "not_applicable"
    ]

    sensitivity_matrix = {
        "schema": SENSITIVITY_MATRIX_SCHEMA,
        "scenario_id": scenario["scenario_id"],
        "scenario_sha256": scenario_sha256,
        "repo": REPO_NAME,
        "zone_id": ZONE_ID,
        "synthetic": True,
        "sustainability": "not_assessed",
        "notice": NOTICE,
        "deferred_sites": [dict(item) for item in scenario["deferred_sites"]],
        "fixture_rollups": [occ_summary, farm_summary],
        "marker_inventory": {
            "missing_channel_site_inventory": {
                "occupancy_rollup": occ_summary["missing_channel_markers"][
                    "per_site_missing_channels"
                ],
                "farm_water_interface": farm_summary["missing_channel_markers"][
                    "per_site_missing_channels"
                ],
            },
            "undeclared_field_site_inventory": {
                "occupancy_rollup": occ_summary["undeclared_field_markers"][
                    "per_site_undeclared_field_cases"
                ],
                "farm_water_interface": farm_summary["undeclared_field_markers"][
                    "per_site_undeclared_field_cases"
                ],
            },
            "channel_uncertainty_site_inventory": {
                "occupancy_rollup": occ_summary["channel_uncertainty_markers"][
                    "per_site_channel_uncertainty"
                ],
                "farm_water_interface": farm_summary["channel_uncertainty_markers"][
                    "per_site_channel_uncertainty"
                ],
            },
            "farm_water_handoff_links": {
                "occupancy_rollup": occ_summary["farm_water_handoff"],
                "farm_water_interface": farm_summary["farm_water_handoff"],
            },
            "unlinked_farm_water_handoff_detected": unlinked_handoff,
        },
        "sites": matrix_sites,
        "bookkeeping_invariants": {
            "site_count": len(matrix_sites),
            "applicability_counts": applicability_counts,
            "reduced_or_microgravity_unmodeled_sites": reduced_or_micro_sites,
            "not_applicable_sites": not_applicable_sites,
            "cross_site_summation": False,
            "readiness_percentage_emitted": False,
            "biological_safety_score_emitted": False,
            "dimensionless_only_no_clinical_units": True,
            "all_canonical_resources_not_assessed_across_all_sites": True,
            "total_not_assessed_resource_entries": len(matrix_sites) * len(CANONICAL_RESOURCES),
            "total_assessed_resource_entries": 0,
            "missing_channels_preserved_explicitly": True,
            "undeclared_field_cases_preserved_explicitly": True,
            "channel_uncertainty_restricted_to_present_channels": True,
            "farm_water_handoff_report_sha256_preserved_null": unlinked_handoff,
            "bg_gates_status": "BG-001..015 UNRESOLVED",
            "sustainability": "not_assessed",
        },
        "boundaries": list(SENSITIVITY_BOUNDARIES),
        "limits": list(SENSITIVITY_LIMITS),
        "generated_by": generated_by,
    }
    return contribution, sensitivity_matrix


def emit_settlement_multisite(
    scenario_path: Path,
    occupancy_fixture: Path,
    farm_water_fixture: Path,
    *,
    out_path: Path | None = None,
    matrix_out: Path | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> dict:
    """Build and exclusively write ``settlement-contribution/2`` and/or sensitivity matrix JSON."""
    if out_path is None and matrix_out is None:
        raise InputError("Specify at least one of --out or --matrix-out")
    target_contrib = _validate_file_destination(out_path) if out_path is not None else None
    target_matrix = _validate_file_destination(matrix_out) if matrix_out is not None else None
    if target_contrib is not None and target_matrix is not None and target_contrib == target_matrix:
        raise InputError("--out and --matrix-out must be distinct paths")

    contribution, sensitivity_matrix = build_settlement_multisite(
        scenario_path,
        occupancy_fixture,
        farm_water_fixture,
        generated_by=generated_by,
    )
    contrib_bytes = json_bytes(contribution)
    matrix_bytes = json_bytes(sensitivity_matrix)
    contrib_digest = sha256(contrib_bytes)
    matrix_digest = sha256(matrix_bytes)

    if target_matrix is not None:
        _write_exclusive_file(target_matrix, matrix_bytes)
    if target_contrib is not None:
        _write_exclusive_file(target_contrib, contrib_bytes)

    return {
        "scenario_id": contribution["scenario_id"],
        "scenario_sha256": contribution["scenario_sha256"],
        "site_count": len(contribution["site_profiles"]),
        "applicability_counts": sensitivity_matrix["bookkeeping_invariants"][
            "applicability_counts"
        ],
        "contribution_out": str(out_path) if out_path is not None else None,
        "contribution_sha256": contrib_digest,
        "contribution_bytes": len(contrib_bytes),
        "matrix_out": str(matrix_out) if matrix_out is not None else None,
        "matrix_sha256": matrix_digest,
        "matrix_bytes": len(matrix_bytes),
    }
