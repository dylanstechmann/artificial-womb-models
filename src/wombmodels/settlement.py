"""Synthetic settlement-001 perfusion-interface & missing-channel rollup bridge.

AI-assisted personal hobby and learning module. It consumes a vendored
``settlement-scenario/1`` JSON document together with two explicit-path
``synthetic-habitat-support-interface-input/1`` fixtures (by default
``examples/habitat_occupancy_fixture.json`` and
``examples/habitat_farm_water_fixture.json``), runs the existing
``habitat_occupancy`` rollup over each fixture without altering any existing
fixture output, summarizes preserved missing-channel, undeclared-field, and
declared-uncertainty markers, and emits a canonical ``settlement-contribution/1``
document for ``artificial-womb-models`` (zone ``neonatal-support-research``).

Boundaries:
- Strictly non-clinical, dimensionless software bookkeeping only.
- No habitat code is imported and no sibling repository is discovered.
- Dimensional settlement resources stay ``not_assessed`` (``null``) whenever
  this repository provides only dimensionless software fixtures; values are
  never imputed and no clinical patient or chamber budgets are invented.
- ``BG-001..015`` remain UNRESOLVED and ``sustainability`` remains
  ``not_assessed``. No readiness percentage or biological safety score is
  emitted.
"""
from __future__ import annotations

import math
import os
import stat
import tempfile
from pathlib import Path

from .artifacts import InputError, csv_bytes, decode_json, json_bytes, publish_bundle, sha256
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

SCENARIO_SCHEMA = "settlement-scenario/1"
CONTRIBUTION_SCHEMA = "settlement-contribution/1"
RESULT_KIND = "dimensionless_settlement_perfusion_bridge"
REPO_NAME = "artificial-womb-models"
ZONE_ID = "neonatal-support-research"
MAX_SCENARIO_BYTES = 2_000_000

CANONICAL_RESOURCES = (
    "electricity_kwh_per_day",
    "water_l_per_day",
    "floor_area_m2",
    "crew_hours_per_day",
    "robot_hours_per_day",
    "drone_flight_minutes_per_day",
    "oxygen_kg_per_day",
    "consumables_kg_per_day",
    "food_kcal_per_day",
)

REQUIRED_SERVICES = (
    "perfusion_life_support_modeling",
    "power_and_water_utilities",
    "air_revitalization",
    "oxygen_transport_modeling",
    "evidence_desk",
)

VALID_RESOURCE_DIRECTIONS = frozenset({"demand", "supply"})
VALID_RESOURCE_STATUSES = frozenset({"derived", "declared_assumption", "not_assessed"})
VALID_SERVICE_DIRECTIONS = frozenset({"provides", "needs"})
VALID_SERVICE_STATUSES = frozenset(
    {"derived", "declared_assumption", "not_assessed", "evidence_only", "planned"}
)

REQUIRED_CONTRIBUTION_KEYS = frozenset({
    "schema",
    "scenario_id",
    "scenario_sha256",
    "repo",
    "zone_id",
    "site",
    "synthetic",
    "resources",
    "services",
    "dependencies",
    "gates",
    "generated_by",
})

GENERATED_BY_COMMAND = (
    "PYTHONPATH=src python3 -B -m wombmodels settlement-contribution "
    "--scenario examples/settlement-001/scenario.json "
    "--occupancy-fixture examples/habitat_occupancy_fixture.json "
    "--farm-water-fixture examples/habitat_farm_water_fixture.json "
    "--out examples/settlement-001/contribution.json"
)

BRIDGE_CSV_COLUMNS = (
    "fixture_role",
    "fixture_name",
    "scenario",
    "support_state",
    "n_autonomy_cases",
    "n_occupancy_cases",
    "missing_channels",
    "autonomy_undeclared_fields",
    "occupancy_undeclared_fields",
    "declared_uncertainty_channels",
    "max_coincident_channels",
    "n_correlated_cases",
)

BRIDGE_BOUNDARIES = (
    *OCCUPANCY_BOUNDARIES,
    "Settlement contribution bridge output is synthetic, AI-assisted hobby/learning "
    "bookkeeping only: BG-001..015 remain UNRESOLVED and sustainability remains "
    "not_assessed.",
    "Dimensionless fixture fields are never promoted into dimensional daily resource "
    "budgets or clinical patient allocations; unmodeled dimensional resources remain "
    "not_assessed (null).",
)

BRIDGE_LIMITS = (
    *OCCUPANCY_LIMITS,
    "No readiness percentage, biological safety score, clinical claim, or human gestation "
    "prediction is produced.",
    "Each rolled-up fixture and site keeps its own row and markers; no resource value "
    "is summed across sites or fixtures.",
)


def _is_non_empty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _read_regular_json(path: Path, label: str, max_bytes: int = MAX_SCENARIO_BYTES) -> tuple[dict, bytes]:
    candidate = Path(path)
    try:
        info = os.lstat(candidate)
    except OSError as exc:
        raise InputError(f"{label} is not readable: {candidate}") from exc
    if stat.S_ISLNK(info.st_mode):
        raise InputError(f"{label} must be a regular file, not a symlink")
    if not stat.S_ISREG(info.st_mode):
        raise InputError(f"{label} must be a regular file")
    if info.st_size > max_bytes:
        raise InputError(f"{label} exceeds the {max_bytes} byte limit")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(candidate, flags)
    except OSError as exc:
        raise InputError(f"{label} is not readable: {candidate}") from exc
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode):
            raise InputError(f"{label} must be a regular file")
        if opened.st_size > max_bytes:
            raise InputError(f"{label} exceeds the {max_bytes} byte limit")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            raw = stream.read(max_bytes + 1)
    finally:
        os.close(descriptor)
    if len(raw) > max_bytes:
        raise InputError(f"{label} exceeds the {max_bytes} byte limit")
    document = decode_json(raw)
    if not isinstance(document, dict):
        raise InputError(f"{label} must be a JSON object")
    return document, raw


def load_scenario(path: Path) -> tuple[dict, bytes, str]:
    """Read and validate a vendored ``settlement-scenario/1`` JSON file."""
    document, raw = _read_regular_json(path, "Settlement scenario")
    if document.get("schema") != SCENARIO_SCHEMA:
        raise InputError(f"Settlement scenario schema must be {SCENARIO_SCHEMA}")
    if not _is_non_empty_str(document.get("scenario_id")):
        raise InputError("Settlement scenario must declare a non-empty scenario_id")
    if document.get("synthetic") is not True:
        raise InputError("Settlement scenario must declare synthetic=true")
    sites = document.get("sites")
    if not isinstance(sites, list) or not sites or not all(_is_non_empty_str(s) for s in sites):
        raise InputError("Settlement scenario must declare a non-empty sites list")
    if len(set(sites)) != len(sites):
        raise InputError("Settlement scenario sites must not contain duplicates")
    default_site = document.get("default_site")
    if default_site not in sites:
        raise InputError("Settlement scenario default_site must appear in sites")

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
            raise InputError(f"Settlement scenario zones[{index}].zone_id must be a non-empty string")
        if zid in zone_map:
            raise InputError(f"Settlement scenario duplicates zone_id: {zid}")
        if not isinstance(repos, list) or not repos or not all(_is_non_empty_str(r) for r in repos):
            raise InputError(f"Settlement scenario zones[{index}].repos must be a non-empty string list")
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
            raise InputError(f"Settlement scenario services[{index}] requires service_id and provider_zone")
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


def _extract_farm_water_handoff(document: dict) -> dict | None:
    handoff = document.get("farm_water_handoff")
    if handoff is None:
        return None
    if not isinstance(handoff, dict):
        raise InputError("farm_water_handoff must be an object when present")
    schema = handoff.get("schema")
    if not _is_non_empty_str(schema):
        raise InputError("farm_water_handoff.schema must be a non-empty string")
    capacity = handoff.get("reservoir_capacity_l")
    if (
        isinstance(capacity, bool)
        or not isinstance(capacity, (int, float))
        or not math.isfinite(capacity)
        or capacity < 0
    ):
        raise InputError("farm_water_handoff.reservoir_capacity_l must be a finite non-negative number")
    report_sha = handoff.get("report_sha256")
    if report_sha is not None and not _is_non_empty_str(report_sha):
        raise InputError("farm_water_handoff.report_sha256 must be null or a non-empty string")
    note = handoff.get("note")
    if note is not None and not isinstance(note, str):
        raise InputError("farm_water_handoff.note must be a string when present")
    return {
        "schema": schema,
        "reservoir_capacity_l": float(capacity),
        "report_sha256": report_sha,
        "note": note,
    }


def _rollup_fixture(path: Path, fixture_role: str) -> tuple[dict, bytes, list[dict]]:
    """Run ``habitat_occupancy`` rollup and summarize missing/undeclared/uncertainty markers."""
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
    csv_rows: list[dict] = []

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

        csv_rows.append({
            "fixture_role": fixture_role,
            "fixture_name": fixture_name,
            "scenario": scenario,
            "support_state": rolled_site["support_state"],
            "n_autonomy_cases": rolled_site["autonomy"]["n_cases"],
            "n_occupancy_cases": rolled_site["occupancy"]["n_cases"],
            "missing_channels": ";".join(missing),
            "autonomy_undeclared_fields": ";".join(sorted(autonomy_undeclared)),
            "occupancy_undeclared_fields": ";".join(sorted(occupancy_undeclared)),
            "declared_uncertainty_channels": ";".join(sorted(uncertainty)),
            "max_coincident_channels": rolled_site["correlation"]["max_coincident_channels"],
            "n_correlated_cases": len(rolled_site["correlation"]["correlated_cases"]),
        })

    aggregate = report["aggregate"]
    summary = {
        "fixture_role": fixture_role,
        "fixture_name": fixture_name,
        "input_sha256": report["input_sha256"],
        "source_context": dict(report["source_context"]),
        "n_sites": aggregate["n_sites"],
        "support_state_counts": dict(aggregate["support_state_counts"]),
        "total_autonomy_cases": aggregate["total_autonomy_cases"],
        "total_occupancy_cases": aggregate["total_occupancy_cases"],
        "missing_channel_markers": {
            "n_sites_with_missing_channels": len(missing_channels_by_site),
            "per_site_missing_channels": missing_channels_by_site,
            "missing_channel_site_counts": missing_channel_site_counts,
        },
        "undeclared_field_markers": {
            "n_sites_with_undeclared_ledger_fields": aggregate["n_sites_with_undeclared_ledger_fields"],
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
        "cross_site_summation": False,
    }
    return summary, raw, csv_rows


def _format_missing_note(summary: dict) -> str:
    per_site = summary["missing_channel_markers"]["per_site_missing_channels"]
    if not per_site:
        return "0 missing-channel sites"
    parts = [f"{site}({','.join(channels)})" for site, channels in sorted(per_site.items())]
    return f"{len(per_site)} missing-channel site(s): {'; '.join(parts)}"


def _validate_contribution(contribution: dict, scenario: dict, scenario_sha256: str) -> None:
    """Strictly validate the emitted ``settlement-contribution/1`` object before publication."""
    keys = set(contribution.keys())
    if keys != REQUIRED_CONTRIBUTION_KEYS:
        raise InputError(
            f"Contribution keys mismatch: missing={sorted(REQUIRED_CONTRIBUTION_KEYS - keys)}, "
            f"extra={sorted(keys - REQUIRED_CONTRIBUTION_KEYS)}"
        )
    if contribution["schema"] != CONTRIBUTION_SCHEMA:
        raise InputError(f"Contribution schema must be {CONTRIBUTION_SCHEMA}")
    if contribution["scenario_id"] != scenario["scenario_id"]:
        raise InputError("Contribution scenario_id mismatch")
    if contribution["scenario_sha256"] != scenario_sha256:
        raise InputError("Contribution scenario_sha256 mismatch")
    if contribution["synthetic"] is not True:
        raise InputError("Contribution synthetic must be true")
    if contribution["repo"] != REPO_NAME or contribution["zone_id"] != ZONE_ID:
        raise InputError("Contribution repo/zone_id mismatch")
    if contribution["site"] not in scenario["sites"]:
        raise InputError("Contribution site must appear in scenario.sites")
    if not _is_non_empty_str(contribution["generated_by"]):
        raise InputError("Contribution generated_by must be a non-empty string")

    seen_resources: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()
    for index, entry in enumerate(contribution["resources"]):
        if set(entry.keys()) != {"resource", "direction", "value", "status", "basis", "source_ref"}:
            raise InputError(f"resources[{index}] has unexpected keys")
        res = entry["resource"]
        direction = entry["direction"]
        status = entry["status"]
        value = entry["value"]
        if res not in CANONICAL_RESOURCES:
            raise InputError(f"resources[{index}].resource is not canonical: {res}")
        if direction not in VALID_RESOURCE_DIRECTIONS:
            raise InputError(f"resources[{index}].direction invalid: {direction}")
        pair = (res, direction)
        if pair in seen_pairs:
            raise InputError(f"Duplicate resource/direction pair: {pair}")
        seen_pairs.add(pair)
        seen_resources.add(res)
        if status not in VALID_RESOURCE_STATUSES:
            raise InputError(f"resources[{index}].status invalid: {status}")
        if status == "not_assessed":
            if value is not None:
                raise InputError(f"resources[{index}].value must be null when status is not_assessed")
        else:
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value < 0
            ):
                raise InputError(f"resources[{index}].value must be a finite non-negative number")
        if not _is_non_empty_str(entry["basis"]) or not _is_non_empty_str(entry["source_ref"]):
            raise InputError(f"resources[{index}] requires non-empty basis and source_ref")
    if seen_resources != set(CANONICAL_RESOURCES):
        raise InputError("Contribution resources must cover all 9 canonical resources")

    zone_ids = {zone["zone_id"] for zone in scenario["zones"]}
    canonical_services = {svc["service_id"] for svc in scenario["services"]}
    seen_svcs: set[tuple[str, str, str | None]] = set()
    for index, svc in enumerate(contribution["services"]):
        if set(svc.keys()) != {"service_id", "direction", "counterpart_zone", "status", "description"}:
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


def build_settlement_bridge(
    scenario_path: Path,
    occupancy_fixture: Path,
    farm_water_fixture: Path,
    *,
    generated_by: str = GENERATED_BY_COMMAND,
) -> tuple[dict, dict, dict[str, bytes], list[dict]]:
    """Run ``habitat_occupancy`` on both fixtures and build bridge + contribution dicts."""
    scenario, scenario_raw, scenario_sha256 = load_scenario(scenario_path)
    occ_summary, occ_raw, occ_rows = _rollup_fixture(occupancy_fixture, "occupancy_rollup")
    farm_summary, farm_raw, farm_rows = _rollup_fixture(farm_water_fixture, "farm_water_interface")

    occ_name = occ_summary["fixture_name"]
    farm_name = farm_summary["fixture_name"]
    occ_undeclared_sites = occ_summary["undeclared_field_markers"][
        "n_sites_with_undeclared_ledger_fields"
    ]
    farm_undeclared_sites = farm_summary["undeclared_field_markers"][
        "n_sites_with_undeclared_ledger_fields"
    ]
    occ_missing_note = _format_missing_note(occ_summary)
    farm_missing_note = _format_missing_note(farm_summary)
    occ_uncertainty_sites = occ_summary["channel_uncertainty_markers"][
        "n_sites_with_channel_uncertainty"
    ]
    farm_uncertainty_sites = farm_summary["channel_uncertainty_markers"][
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

    total_sites = occ_summary["n_sites"] + farm_summary["n_sites"]
    total_autonomy_cases = (
        occ_summary["total_autonomy_cases"] + farm_summary["total_autonomy_cases"]
    )
    total_occupancy_cases = (
        occ_summary["total_occupancy_cases"] + farm_summary["total_occupancy_cases"]
    )
    total_missing_sites = (
        occ_summary["missing_channel_markers"]["n_sites_with_missing_channels"]
        + farm_summary["missing_channel_markers"]["n_sites_with_missing_channels"]
    )
    total_undeclared_sites = occ_undeclared_sites + farm_undeclared_sites
    total_uncertainty_sites = occ_uncertainty_sites + farm_uncertainty_sites

    resources = [
        {
            "resource": "electricity_kwh_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"Rolled up {occ_name} ({occ_summary['n_sites']} synthetic sites, "
                f"{occ_summary['total_autonomy_cases']} autonomy / "
                f"{occ_summary['total_occupancy_cases']} occupancy cases; {occ_missing_note}; "
                f"{occ_undeclared_sites} site(s) with undeclared ledger fields preserved explicitly) "
                f"and {farm_name} ({farm_summary['n_sites']} synthetic sites, "
                f"{farm_summary['total_autonomy_cases']} autonomy / "
                f"{farm_summary['total_occupancy_cases']} occupancy cases; {farm_missing_note}). "
                "All unmet energy_kwh and treatment_energy_kwh entries in those fixtures are "
                "invented dimensionless software quantities (never summed across sites), and "
                "COMPUTE_CALIBRATION_T07_MEASUREMENTS_2026-10-11.json records wall seconds only "
                "without electrical power telemetry; dimensional daily electricity demand is "
                "not_assessed and never imputed (no clinical or chamber power budget)."
            ),
            "source_ref": (
                f"examples/{occ_name}; examples/{farm_name}; "
                "COMPUTE_CALIBRATION_T07_MEASUREMENTS_2026-10-11.json"
            ),
        },
        {
            "resource": "water_l_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"Rolled up {occ_name} ({occ_undeclared_sites} site(s) with undeclared water_l / "
                f"ledger markers preserved without imputation) and {farm_name} "
                f"({farm_summary['n_sites']} separate site rows; {handoff_note}; farm minute "
                "clock kept separate and never joined or summed across sites). All water_l, "
                "reclaimed_water_l, and unmet_withdrawal_l fields are invented dimensionless "
                "software quantities; dimensional daily water demand is not_assessed and never "
                "imputed (no clinical or perfusion fluid budget)."
            ),
            "source_ref": f"examples/{occ_name}; examples/{farm_name}",
        },
        {
            "resource": "floor_area_m2",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                "SYSTEM_DESIGN.md and config/schematics/ectogenesis_platform_v1.json present "
                "conceptual functional architectures with unresolved physical dimensions, and "
                "platform-requirements-model emits dimensionless capability worksheets only. "
                "Zone floor area is not_assessed and not imputed."
            ),
            "source_ref": "SYSTEM_DESIGN.md; examples/platform_requirements_fixture.json",
        },
        {
            "resource": "crew_hours_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                "COMPUTE_CALIBRATION_T07_2026-10-11.md records that researcher and AI-agent hours "
                "are unmeasured and unverified, and station-observability-model / "
                "habitat-occupancy-rollup produce dimensionless software bookkeeping rather than "
                "staffing schedules. Daily crew hours remain not_assessed and not imputed."
            ),
            "source_ref": "COMPUTE_CALIBRATION_T07_2026-10-11.md; examples/station_observability_fixture.json",
        },
        {
            "resource": "robot_hours_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                "config/schematics/ectogenesis_platform_v1.json depicts conceptual robotic "
                "servicing with human override, but artificial-womb-models defines no hardware "
                "servicing schedule or robot-hours budget. Daily robot hours remain not_assessed."
            ),
            "source_ref": "SYSTEM_DESIGN.md; config/schematics/ectogenesis_platform_v1.json",
        },
        {
            "resource": "drone_flight_minutes_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                "artificial-womb-models covers offline dimensionless exchange, perfusion evidence, "
                "and habitat support-interface bookkeeping only; aerial drone flight minutes are "
                "outside repository scope and remain not_assessed."
            ),
            "source_ref": "docs/CROSS_PROJECT_LINKS.md",
        },
        {
            "resource": "oxygen_kg_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"Both rolled-up fixtures declare oxygen_makeup_enabled="
                f"{str(occ_summary['source_context']['oxygen_makeup_enabled']).lower()}/"
                f"{str(farm_summary['source_context']['oxygen_makeup_enabled']).lower()} as "
                f"synthetic context and track dimensionless atmosphere crossings "
                f"({occ_name}: {occ_atmo_active} active site(s), {occ_atmo_undeclared} site(s) "
                f"with undeclared atmosphere channel; {farm_name}: {farm_atmo_active} active "
                "site(s)), while exchange_fixture.json uses dimensionless stocks only. No "
                "dimensional O2 mass flow or clinical/physiological oxygen consumption budget "
                "is defined or imputed."
            ),
            "source_ref": f"examples/{occ_name}; examples/{farm_name}; examples/exchange_fixture.json",
        },
        {
            "resource": "consumables_kg_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"habitat_occupancy.py rolls up boolean spare_deliveries_enabled flags "
                f"({occ_name}: {occ_spares['enabled']} enabled, {occ_spares['disabled']} disabled, "
                f"{occ_spares['undeclared']} undeclared; {farm_name}: {farm_spares['enabled']} "
                f"enabled, {farm_spares['disabled']} disabled, {farm_spares['undeclared']} "
                "undeclared) without unit masses, and platform-requirements-model leaves prices "
                "and material masses unknown. Daily consumables mass remains not_assessed."
            ),
            "source_ref": (
                f"examples/{occ_name}; examples/{farm_name}; "
                "examples/platform_requirements_fixture.json"
            ),
        },
        {
            "resource": "food_kcal_per_day",
            "direction": "demand",
            "value": None,
            "status": "not_assessed",
            "basis": (
                f"habitat_occupancy.py rolls up dimensionless unmet food_kg fields across "
                f"{occ_name} ({occ_undeclared_sites} site(s) with explicit undeclared markers) "
                f"and {farm_name} ({farm_summary['total_autonomy_cases']} autonomy cases) with "
                "no kcal/kg conversion and no resident dietary model in artificial-womb-models. "
                "Daily food kcal demand remains not_assessed."
            ),
            "source_ref": f"examples/{occ_name}; examples/{farm_name}",
        },
    ]

    services = [
        {
            "service_id": "perfusion_life_support_modeling",
            "direction": "provides",
            "counterpart_zone": "medical-research",
            "status": "derived",
            "description": (
                "Dimensionless perfusion, exchange, and habitat-occupancy support-interface "
                f"rollup modeling (synthetic non-clinical research only; bridged {total_sites} "
                f"sites, {total_autonomy_cases} autonomy cases, and {total_occupancy_cases} "
                f"occupancy cases across {occ_name} and {farm_name}, preserving "
                f"{total_missing_sites} missing-channel site(s), {total_undeclared_sites} "
                f"undeclared-ledger site(s), and {total_uncertainty_sites} declared "
                "channel-uncertainty site(s) without emitting readiness or clinical safety scores)."
            ),
        },
        {
            "service_id": "power_and_water_utilities",
            "direction": "needs",
            "counterpart_zone": "life-support",
            "status": "planned",
            "description": (
                "Needs dimensional electrical bus and bulk/recycled water utility coupling from "
                "life-support beyond the current dimensionless synthetic-habitat-support-interface-input/1 "
                "bookkeeping fixtures; real habitat coupling remains open work."
            ),
        },
        {
            "service_id": "air_revitalization",
            "direction": "needs",
            "counterpart_zone": "life-support",
            "status": "planned",
            "description": (
                "Needs dimensional O2 replenishment and CO2 scrubbing supply from life-support "
                "beyond the synthetic oxygen_makeup_enabled context and dimensionless atmosphere "
                "crossing markers rolled up from examples/habitat_occupancy_fixture.json."
            ),
        },
        {
            "service_id": "oxygen_transport_modeling",
            "direction": "needs",
            "counterpart_zone": "bio-lab",
            "status": "planned",
            "description": (
                "Needs comparative diffusion-reaction oxygen transport modeling from bio-lab "
                "to complement artificial-womb-models's dimensionless two-compartment transport "
                "and spatial-delivery fixtures (non-clinical modeling only)."
            ),
        },
        {
            "service_id": "evidence_desk",
            "direction": "needs",
            "counterpart_zone": "medical-research",
            "status": "evidence_only",
            "description": (
                "Needs reproducible cross-study evidence cataloging and SHA-256 verification via "
                "medical-research (aligned with optional read-only wombmodels desk-status discovery; "
                "synthetic outputs are never registered as biological assays)."
            ),
        },
    ]

    dependencies = [
        {
            "on_repo": "habitat-resource-sandbox",
            "reason": (
                "Link-only producer of the synthetic-habitat-support-interface-input/1 document "
                "shape consumed by habitat-interface, habitat-stress-matrix, habitat-duty-sweep, "
                "habitat-occupancy-rollup, and settlement-contribution; dimensional power, water, "
                "and atmosphere coupling remains open work."
            ),
        },
        {
            "on_repo": "rural-florida-agriculture",
            "reason": (
                "Link-only shape reference for farm_water_handoff in "
                "examples/habitat_farm_water_fixture.json (report_sha256 remains null; farm "
                "minute clock stays separate and is never summed across sites)."
            ),
        },
        {
            "on_repo": "organoid-oxygen-lab",
            "reason": (
                "Bio-lab oxygen transport and diffusion-reaction modeling counterpart for the "
                "oxygen_transport_modeling service need (non-clinical research modeling only)."
            ),
        },
        {
            "on_repo": "regen-workbench",
            "reason": (
                "Optional read-only ResearchDesk bridge (wombmodels desk-status) and evidence_desk "
                "cataloging counterpart for ectogenesis blueprint discovery without registering "
                "synthetic outputs as biological assays."
            ),
        },
    ]

    gates = [
        "Owner review and approval of synthetic settlement-001 scenario and artificial-womb-models contribution pending.",
        "BG-001..015 remain UNRESOLVED (human authority required; constructionBlocked=true, nonHabitable=true).",
        "Sustainability remains not_assessed across all modeled sites.",
        "Strictly non-clinical dimensionless software modeling only: complete human ectogenesis, surrogacy replacement, reduced congenital defects, physiological calibration, and biological/clinical readiness remain unassessed/undemonstrated.",
        "No readiness percentage, biological safety score, or imputed dimensional resource budget is emitted; missing support channels, undeclared ledger fields, and unlinked farm_water_handoff report_sha256 remain explicit gaps.",
        "No real habitat coupling, closed-loop hardware control, device specification, or live clinical protocol is established.",
    ]

    contribution = {
        "schema": CONTRIBUTION_SCHEMA,
        "scenario_id": scenario["scenario_id"],
        "scenario_sha256": scenario_sha256,
        "repo": REPO_NAME,
        "zone_id": ZONE_ID,
        "site": scenario["default_site"],
        "synthetic": True,
        "resources": resources,
        "services": services,
        "dependencies": dependencies,
        "gates": gates,
        "generated_by": generated_by,
    }
    _validate_contribution(contribution, scenario, scenario_sha256)

    open_gaps = [
        "All 9 dimensional settlement resources remain not_assessed (null); this repository provides dimensionless software fixtures only.",
        "BG-001..015 remain UNRESOLVED and sustainability remains not_assessed.",
    ]
    if total_missing_sites > 0:
        open_gaps.append(
            f"{total_missing_sites} rolled-up site(s) declare explicit missing_channels markers "
            "(never imputed as zero, false, clear, or degraded)."
        )
    if total_undeclared_sites > 0:
        open_gaps.append(
            f"{total_undeclared_sites} rolled-up site(s) preserve explicit undeclared ledger "
            "field markers with affected case indices (never back-filled)."
        )
    if farm_handoff is not None and farm_handoff["report_sha256"] is None:
        open_gaps.append(
            f"{farm_name} farm_water_handoff.report_sha256 is null (unlinked shape reference only)."
        )

    bridge_report = {
        "schema_version": 1,
        "notice": NOTICE,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "scenario_id": scenario["scenario_id"],
        "scenario_sha256": scenario_sha256,
        "repo": REPO_NAME,
        "zone_id": ZONE_ID,
        "site": scenario["default_site"],
        "synthetic": True,
        "sustainability": "not_assessed",
        "fixtures": [occ_summary, farm_summary],
        "marker_summary": {
            "n_fixtures": 2,
            "total_sites_audited": total_sites,
            "total_autonomy_cases_audited": total_autonomy_cases,
            "total_occupancy_cases_audited": total_occupancy_cases,
            "n_sites_with_missing_channels": total_missing_sites,
            "n_sites_with_undeclared_ledger_fields": total_undeclared_sites,
            "n_sites_with_channel_uncertainty": total_uncertainty_sites,
            "missing_channel_site_inventory": {
                "occupancy_rollup": occ_summary["missing_channel_markers"]["per_site_missing_channels"],
                "farm_water_interface": farm_summary["missing_channel_markers"]["per_site_missing_channels"],
            },
            "undeclared_field_site_inventory": {
                "occupancy_rollup": occ_summary["undeclared_field_markers"]["per_site_undeclared_field_cases"],
                "farm_water_interface": farm_summary["undeclared_field_markers"]["per_site_undeclared_field_cases"],
            },
            "channel_uncertainty_site_inventory": {
                "occupancy_rollup": occ_summary["channel_uncertainty_markers"]["per_site_channel_uncertainty"],
                "farm_water_interface": farm_summary["channel_uncertainty_markers"]["per_site_channel_uncertainty"],
            },
            "farm_water_handoff_links": {
                "occupancy_rollup": occ_summary["farm_water_handoff"],
                "farm_water_interface": farm_summary["farm_water_handoff"],
            },
        },
        "interface_bookkeeping_checks": {
            "fixtures_validated": True,
            "missing_channels_preserved_explicitly": True,
            "undeclared_fields_preserved_explicitly": True,
            "uncertainty_restricted_to_present_channels": True,
            "cross_site_summation": False,
            "dimensionless_only_no_clinical_units": True,
            "readiness_or_safety_score_emitted": False,
            "dimensional_resources_assessed": 0,
            "dimensional_resources_not_assessed": len(CANONICAL_RESOURCES),
            "open_interface_gaps": open_gaps,
        },
        "boundaries": list(BRIDGE_BOUNDARIES),
        "limits": list(BRIDGE_LIMITS),
    }

    raw_inputs = {
        "input_scenario.json": scenario_raw,
        "input_occupancy_fixture.json": occ_raw,
        "input_farm_water_fixture.json": farm_raw,
    }
    return bridge_report, contribution, raw_inputs, [*occ_rows, *farm_rows]


def build_settlement_contribution(
    scenario_path: Path,
    occupancy_fixture: Path,
    farm_water_fixture: Path,
    *,
    generated_by: str = GENERATED_BY_COMMAND,
) -> dict:
    """Return the validated canonical ``settlement-contribution/1`` object."""
    _bridge, contribution, _raw_inputs, _rows = build_settlement_bridge(
        scenario_path,
        occupancy_fixture,
        farm_water_fixture,
        generated_by=generated_by,
    )
    return contribution


def _render_bridge_report(bridge_report: dict, contribution: dict) -> bytes:
    lines = [
        f"# Settlement perfusion-interface & missing-channel rollup bridge (`{bridge_report['scenario_id']}`)",
        "",
        NOTICE,
        "",
        "AI-assisted synthetic hobby/learning bridge report. `BG-001..015` remain UNRESOLVED "
        "and `sustainability` remains `not_assessed`. No readiness percentage, biological safety "
        "score, clinical claim, or imputed dimensional resource budget is emitted.",
        "",
        "## Rolled-up fixtures",
        "",
        "| Role | Fixture | Sites | Autonomy cases | Occupancy cases | Missing-channel sites | Undeclared-ledger sites | Uncertainty sites | Max coincident channels |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for fixture in bridge_report["fixtures"]:
        lines.append(
            f"| {fixture['fixture_role']} | `{fixture['fixture_name']}` | "
            f"{fixture['n_sites']} | {fixture['total_autonomy_cases']} | "
            f"{fixture['total_occupancy_cases']} | "
            f"{fixture['missing_channel_markers']['n_sites_with_missing_channels']} | "
            f"{fixture['undeclared_field_markers']['n_sites_with_undeclared_ledger_fields']} | "
            f"{fixture['channel_uncertainty_markers']['n_sites_with_channel_uncertainty']} | "
            f"{fixture['correlated_multichannel']['max_coincident_channels']} |"
        )
    lines.extend([
        "",
        "## Preserved missing-channel, undeclared-field, and uncertainty markers",
        "",
    ])
    for fixture in bridge_report["fixtures"]:
        lines.append(f"### `{fixture['fixture_name']}` (`{fixture['input_sha256']}`)")
        lines.append("")
        missing_map = fixture["missing_channel_markers"]["per_site_missing_channels"]
        if missing_map:
            for site, channels in sorted(missing_map.items()):
                lines.append(f"- Missing channels ({site}): {', '.join(channels)}")
        else:
            lines.append("- Missing channels: none declared")
        undeclared_map = fixture["undeclared_field_markers"]["per_site_undeclared_field_cases"]
        if undeclared_map:
            for site, ledgers in sorted(undeclared_map.items()):
                for ledger_name in ("autonomy", "occupancy"):
                    for field_name, indices in sorted(ledgers[ledger_name].items()):
                        lines.append(
                            f"- Undeclared {ledger_name} field ({site}): `{field_name}` "
                            f"in cases [{', '.join(str(i) for i in indices)}]"
                        )
        else:
            lines.append("- Undeclared ledger fields: none")
        unc_map = fixture["channel_uncertainty_markers"]["per_site_channel_uncertainty"]
        if unc_map:
            for site, channels in sorted(unc_map.items()):
                formatted = ", ".join(f"{k}={v}" for k, v in sorted(channels.items()))
                lines.append(f"- Declared channel uncertainty ({site}): {formatted}")
        else:
            lines.append("- Declared channel uncertainty: none declared")
        handoff = fixture["farm_water_handoff"]
        if handoff is not None:
            lines.append(
                f"- Farm water handoff shape reference: schema=`{handoff['schema']}`, "
                f"reservoir_capacity_l={handoff['reservoir_capacity_l']}, "
                f"report_sha256={'null' if handoff['report_sha256'] is None else handoff['report_sha256']}"
            )
        lines.append("")

    lines.extend([
        "## Contribution resource statuses",
        "",
        "| Resource | Direction | Value | Status |",
        "| --- | --- | --- | --- |",
    ])
    for item in contribution["resources"]:
        display_val = "null" if item["value"] is None else str(item["value"])
        lines.append(
            f"| `{item['resource']}` | {item['direction']} | {display_val} | `{item['status']}` |"
        )
    lines.extend(["", "## Open interface gaps", ""])
    lines.extend(f"- {gap}" for gap in bridge_report["interface_bookkeeping_checks"]["open_interface_gaps"])
    lines.extend(["", "## Boundaries", ""])
    lines.extend(f"- {item}" for item in bridge_report["boundaries"])
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in bridge_report["limits"])
    return ("\n".join(lines) + "\n").encode("utf-8")


def _validate_file_destination(destination: Path) -> Path:
    target = Path(destination).absolute()
    if target.exists() or target.is_symlink():
        raise InputError(f"Contribution output already exists: {target}")
    if target.name in {"", ".", ".."} or target.parent == target:
        raise InputError("Contribution output destination is invalid")
    for ancestor in (target.parent, *target.parent.parents):
        if ancestor.is_symlink():
            raise InputError("Contribution output destination has a symlinked parent")
        if ancestor.exists() and not ancestor.is_dir():
            raise InputError("Contribution output destination parent is not a directory")
    return target


def _write_exclusive_file(target: Path, payload: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".settlement-", dir=target.parent) as temporary:
        staged = Path(temporary) / "contribution.json"
        staged.write_bytes(payload)
        try:
            os.link(staged, target)
        except FileExistsError as exc:
            raise InputError(f"Contribution output already exists: {target}") from exc


def emit_settlement_contribution(
    scenario_path: Path,
    occupancy_fixture: Path,
    farm_water_fixture: Path,
    *,
    out_path: Path | None = None,
    bundle_out: Path | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> dict:
    """Run the rollup bridge and exclusively publish contribution JSON and/or receipt-backed bundle."""
    if out_path is None and bundle_out is None:
        raise InputError("Specify at least one of --out or --bundle-out")
    target_file = _validate_file_destination(out_path) if out_path is not None else None
    target_bundle = Path(bundle_out).absolute() if bundle_out is not None else None
    if target_bundle is not None:
        if target_bundle.exists() or target_bundle.is_symlink():
            raise InputError(f"Output already exists: {target_bundle}")
        for ancestor in (target_bundle.parent, *target_bundle.parent.parents):
            if ancestor.is_symlink():
                raise InputError("Bundle output destination has a symlinked parent")
            if ancestor.exists() and not ancestor.is_dir():
                raise InputError("Bundle output destination parent is not a directory")
    if target_file is not None and target_bundle is not None:
        if target_file == target_bundle:
            raise InputError("--out and --bundle-out must be distinct paths")
        try:
            target_file.relative_to(target_bundle)
        except ValueError:
            pass
        else:
            raise InputError("Write --out outside --bundle-out")

    bridge_report, contribution, raw_inputs, csv_rows = build_settlement_bridge(
        scenario_path,
        occupancy_fixture,
        farm_water_fixture,
        generated_by=generated_by,
    )
    contribution_bytes = json_bytes(contribution)
    contribution_digest = sha256(contribution_bytes)

    receipt = None
    if target_bundle is not None:
        files = {
            **raw_inputs,
            "contribution.json": contribution_bytes,
            "settlement_bridge_summary.json": json_bytes(bridge_report),
            "settlement_bridge_fixtures.csv": csv_bytes(list(BRIDGE_CSV_COLUMNS), csv_rows),
            "REPORT.md": _render_bridge_report(bridge_report, contribution),
        }
        metadata = {
            "biological_measurements": False,
            "physiologically_calibrated": False,
            "human_gestation_prediction": False,
            "life_support_validation": False,
            "culture_chamber_specification": False,
            "real_habitat_coupling": False,
            "readiness_or_safety_score_emitted": False,
            "sustainability": "not_assessed",
            "scenario_id": bridge_report["scenario_id"],
            "scenario_sha256": bridge_report["scenario_sha256"],
            "contribution_sha256": contribution_digest,
            "contribution_bytes": len(contribution_bytes),
            "repo": REPO_NAME,
            "zone_id": ZONE_ID,
            "site": bridge_report["site"],
            "occupancy_fixture_sha256": bridge_report["fixtures"][0]["input_sha256"],
            "farm_water_fixture_sha256": bridge_report["fixtures"][1]["input_sha256"],
            "per_fixture_missing_channels": bridge_report["marker_summary"][
                "missing_channel_site_inventory"
            ],
            "per_fixture_undeclared_field_cases": bridge_report["marker_summary"][
                "undeclared_field_site_inventory"
            ],
            "per_fixture_channel_uncertainty": bridge_report["marker_summary"][
                "channel_uncertainty_site_inventory"
            ],
        }
        receipt = publish_bundle(
            target_bundle,
            kind="dimensionless_settlement_perfusion_bridge",
            input_raw=raw_inputs["input_scenario.json"],
            files=files,
            metadata=metadata,
        )

    if target_file is not None:
        _write_exclusive_file(target_file, contribution_bytes)

    return {
        "scenario_id": bridge_report["scenario_id"],
        "scenario_sha256": bridge_report["scenario_sha256"],
        "contribution_out": str(out_path) if out_path is not None else None,
        "contribution_sha256": contribution_digest,
        "contribution_bytes": len(contribution_bytes),
        "bundle_out": str(bundle_out) if bundle_out is not None else None,
        "bundle_kind": receipt["bundle_kind"] if receipt is not None else None,
        "receipt": receipt,
    }
