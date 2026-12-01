"""Bounded synthetic habitat autonomy/occupancy ledger rollup.

This module consumes one explicit-path JSON document matching
``synthetic-habitat-support-interface-input/1`` (source schema
``synthetic-habitat-site-comparison/1``) through the same reader and validator
used by the habitat interface module. It rolls up the declared autonomy and
occupancy ledger entries that the support-interface summary keeps as shape
context only. Every field an entry does not declare stays an explicit
undeclared marker: it is never imputed as zero, false, clear or nominal, and it
is excluded from declared totals, first-event minima and coincidence counts.

It imports no habitat code, discovers no sibling repository, converts no units
and defines no life-support, culture-chamber, occupancy, gestational or
clinical quantity.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, sha256
from .exchange import NOTICE, number
from .habitat_interface import (
    BOUNDARIES,
    INPUT_SCHEMA,
    SOURCE_SCHEMA,
    _read_interface,
    _site_summary,
    _validate,
)

RESULT_KIND = "dimensionless_habitat_occupancy_rollup"

AUTONOMY_CASE_FIELDS = (
    "mode",
    "external_receipts",
    "first_shortfall_hour",
    "first_shortfall_resources",
    "unmet",
)
AUTONOMY_OPTIONAL_FIELDS = ("local_water_collection",)
UNMET_RESOURCES = ("energy_kwh", "water_l", "food_kg")
COLLECTION_NUMERIC_FIELDS = (
    "cost_kwh_per_l", "potential_l", "collected_l", "uncollected_l",
    "requested_kwh", "served_kwh",
)
OCCUPANCY_CASE_FIELDS = (
    "spare_deliveries_enabled",
    "first_service_loss_hour",
    "first_oxygen_floor_hour",
    "first_carbon_dioxide_ceiling_hour",
    "first_over_temperature_hour",
    "first_under_temperature_hour",
    "reclaimed_water_l",
    "treatment_energy_kwh",
    "internal_hydroponic_alternative",
    "farm_replay_alternative",
)
OCCUPANCY_CHANNELS = (
    ("atmosphere", ("first_oxygen_floor_hour", "first_carbon_dioxide_ceiling_hour")),
    ("thermal", ("first_over_temperature_hour", "first_under_temperature_hour")),
    ("maintenance", ("first_service_loss_hour",)),
)
CHANNEL_NAMES = tuple(name for name, _fields in OCCUPANCY_CHANNELS)
IDENTIFIER_PATTERN = re.compile(r"[A-Za-z0-9_.-]{1,96}")
MAX_SUBSYSTEMS = 16
MAX_HOUR = 240_000.0
MAX_AMOUNT = 1_000_000_000.0
MAX_RECEIPTS = 10_000

SITE_CSV_COLUMNS = (
    "scenario",
    "support_state",
    "missing_channels",
    "n_autonomy_cases",
    "n_occupancy_cases",
    "autonomy_undeclared_case_count",
    "occupancy_undeclared_case_count",
    "active_channel_count",
    "max_coincident_channels",
    "n_correlated_cases",
    "declared_unmet_energy_kwh_total",
    "declared_unmet_water_l_total",
    "declared_unmet_food_kg_total",
)

CASE_CSV_COLUMNS = (
    "scenario",
    "ledger",
    "case",
    "declared_fields",
    "undeclared_fields",
    "active_channels",
    "undeclared_channels",
    "declared_shortfall_resources",
)

OCCUPANCY_BOUNDARIES = (
    *BOUNDARIES,
    "Autonomy and occupancy ledger rollups are declared dimensionless bookkeeping only: "
    "they are not schedules, measurements, occupancy studies, life-support analyses or "
    "reliability evidence, and no readiness, safety or clinical score is computed.",
)

UNDECLARED_MARKER_LIMIT = (
    "A ledger field that an entry does not declare stays an explicit undeclared marker: "
    "it is never imputed as zero, false, clear or nominal, it is excluded from declared "
    "totals, first-event minima and coincidence counts, and the affected case index is "
    "recorded. A declared total combines only the cases that declare that field; it is "
    "not a site total and no undeclared case is back-filled."
)

OCCUPANCY_LIMITS = (
    "Every declared value is an invented dimensionless software quantity.",
    "The rollup interprets only the declared autonomy and occupancy ledger entries; it "
    "defines no atmosphere, thermal, maintenance, water, food, power, occupancy or "
    "gestational setpoint and no biological calibration.",
    "A ledger state is a bookkeeping label derived from declared fields, not a safety, "
    "reliability, occupancy or readiness assessment.",
    "No claim about complete gestation, surrogacy, congenital outcomes or life-support "
    "sufficiency is computed.",
    UNDECLARED_MARKER_LIMIT,
)


def _identifier(value, label):
    if not isinstance(value, str) or not IDENTIFIER_PATTERN.fullmatch(value):
        raise InputError(
            f"{label} must be a non-empty identifier of at most 96 characters using "
            "A-Z, a-z, 0-9, underscore, dot or hyphen")
    return value


def _hour(value, label):
    value = number(value, label, 0.0, MAX_HOUR)
    return int(value) if value.is_integer() else value


def _hour_or_none(value, label):
    if value is None:
        return None
    return _hour(value, label)


def _amount(value, label):
    return number(value, label, 0.0, MAX_AMOUNT)


def _receipts(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_RECEIPTS:
        raise InputError(f"{label} must be an integer in [0, {MAX_RECEIPTS}]")
    return value


def _object_with(value, allowed, label):
    if not isinstance(value, dict):
        raise InputError(f"{label} must be an object")
    unexpected = sorted(set(value) - set(allowed))
    if unexpected:
        raise InputError(f"{label} must contain only: {', '.join(allowed)}; "
                         f"unexpected: {', '.join(unexpected)}")
    return value


def _block(value, validators, label):
    block = _object_with(value, validators.keys(), label)
    return {"declared": frozenset(block),
            "values": {name: validators[name](block[name], f"{label} {name}")
                       for name in validators if name in block}}


def _unmet_block(value, label):
    block = _object_with(value, UNMET_RESOURCES, label)
    return {"declared": frozenset(block),
            "values": {name: _amount(block[name], f"{label} {name}")
                       for name in UNMET_RESOURCES if name in block}}


def _shortfall_resources(value, label):
    if not isinstance(value, list):
        raise InputError(f"{label} must be a list of declared resource names")
    seen = set()
    for name in value:
        if not isinstance(name, str) or name not in UNMET_RESOURCES:
            raise InputError(f"{label} must name declared resources: "
                             f"{', '.join(UNMET_RESOURCES)}")
        if name in seen:
            raise InputError(f"{label} must not repeat a resource: {name}")
        seen.add(name)
    return [name for name in UNMET_RESOURCES if name in seen]


def _collection_block(value, label):
    return _block(value, {
        **{name: _amount for name in COLLECTION_NUMERIC_FIELDS},
        "first_limited_hour": _hour_or_none,
    }, label)


def _service_loss_block(value, label):
    if not isinstance(value, dict):
        raise InputError(f"{label} must be an object keyed by declared subsystems")
    if len(value) > MAX_SUBSYSTEMS:
        raise InputError(f"{label} must declare at most {MAX_SUBSYSTEMS} subsystems")
    declared = frozenset(value)
    values = {}
    for name in sorted(value):
        _identifier(name, f"{label} subsystem name")
        values[name] = _hour_or_none(value[name], f"{label} {name}")
    return {"declared": declared, "values": values}


def _validate_autonomy_case(case, label):
    if not isinstance(case, dict):
        raise InputError(f"{label} must be an object")
    allowed = set(AUTONOMY_CASE_FIELDS) | set(AUTONOMY_OPTIONAL_FIELDS)
    unexpected = sorted(set(case) - allowed)
    if unexpected:
        raise InputError(f"{label} must contain only: "
                         f"{', '.join(AUTONOMY_CASE_FIELDS + AUTONOMY_OPTIONAL_FIELDS)}; "
                         f"unexpected: {', '.join(unexpected)}")
    values = {}
    if "mode" in case:
        values["mode"] = _identifier(case["mode"], f"{label} mode")
    if "external_receipts" in case:
        values["external_receipts"] = _receipts(case["external_receipts"],
                                                f"{label} external_receipts")
    if "first_shortfall_hour" in case:
        values["first_shortfall_hour"] = _hour_or_none(
            case["first_shortfall_hour"], f"{label} first_shortfall_hour")
    if "first_shortfall_resources" in case:
        values["first_shortfall_resources"] = _shortfall_resources(
            case["first_shortfall_resources"], f"{label} first_shortfall_resources")
    if "unmet" in case:
        values["unmet"] = _unmet_block(case["unmet"], f"{label} unmet")
    if "local_water_collection" in case:
        values["local_water_collection"] = _collection_block(
            case["local_water_collection"], f"{label} local_water_collection")
    return {"declared": frozenset(case), "values": values}


def _validate_occupancy_case(case, label):
    if not isinstance(case, dict):
        raise InputError(f"{label} must be an object")
    unexpected = sorted(set(case) - set(OCCUPANCY_CASE_FIELDS))
    if unexpected:
        raise InputError(f"{label} must contain only: "
                         f"{', '.join(OCCUPANCY_CASE_FIELDS)}; unexpected: "
                         f"{', '.join(unexpected)}")
    values = {}
    if "spare_deliveries_enabled" in case:
        value = case["spare_deliveries_enabled"]
        if not isinstance(value, bool):
            raise InputError(f"{label} spare_deliveries_enabled must be boolean")
        values["spare_deliveries_enabled"] = value
    if "first_service_loss_hour" in case:
        values["first_service_loss_hour"] = _service_loss_block(
            case["first_service_loss_hour"], f"{label} first_service_loss_hour")
    for name in ("first_oxygen_floor_hour", "first_carbon_dioxide_ceiling_hour",
                 "first_over_temperature_hour", "first_under_temperature_hour"):
        if name in case:
            values[name] = _hour_or_none(case[name], f"{label} {name}")
    if "reclaimed_water_l" in case:
        values["reclaimed_water_l"] = _amount(case["reclaimed_water_l"],
                                              f"{label} reclaimed_water_l")
    if "treatment_energy_kwh" in case:
        values["treatment_energy_kwh"] = _amount(case["treatment_energy_kwh"],
                                                 f"{label} treatment_energy_kwh")
    if "internal_hydroponic_alternative" in case:
        values["internal_hydroponic_alternative"] = _block(
            case["internal_hydroponic_alternative"],
            {"unmet_withdrawal_l": _amount, "first_shortfall_hour": _hour_or_none},
            f"{label} internal_hydroponic_alternative")
    if "farm_replay_alternative" in case:
        values["farm_replay_alternative"] = _block(
            case["farm_replay_alternative"],
            {"receipts_l": _amount, "pending_transfer_l": _amount,
             "unmet_withdrawal_l": _amount, "first_shortfall_minute": _hour_or_none},
            f"{label} farm_replay_alternative")
    return {"declared": frozenset(case), "values": values}


def _field(case, name):
    return name in case["declared"], case["values"].get(name)


def _nested_field(case, block_name, field_name):
    if block_name not in case["declared"]:
        return False, None
    block = case["values"][block_name]
    if field_name not in block["declared"]:
        return False, None
    return True, block["values"][field_name]


def _numeric_rollup(cases, getter):
    declared_case_count = 0
    undeclared_cases = []
    values = []
    for index, case in enumerate(cases):
        declared, value = getter(case)
        if not declared:
            undeclared_cases.append(index)
            continue
        declared_case_count += 1
        if value is not None:
            values.append(value)
    return {
        "declared_total": math.fsum(values) if values else None,
        "declared_case_count": declared_case_count,
        "undeclared_cases": undeclared_cases,
    }


def _event_rollup(cases, getter, value_key):
    declared_case_count = 0
    undeclared_cases = []
    events = []
    for index, case in enumerate(cases):
        declared, value = getter(case)
        if not declared:
            undeclared_cases.append(index)
            continue
        declared_case_count += 1
        if value is not None:
            events.append(value)
    return {
        "declared_case_count": declared_case_count,
        "undeclared_cases": undeclared_cases,
        "declared_event_count": len(events),
        value_key: min(events) if events else None,
    }


def _undeclared_field_cases(cases, fields):
    inventory = {}
    for field in fields:
        missing = [index for index, case in enumerate(cases) if field not in case["declared"]]
        if missing:
            inventory[field] = missing
    return inventory


def _mode_rollup(cases):
    modes = []
    undeclared_cases = []
    for index, case in enumerate(cases):
        if "mode" not in case["declared"]:
            undeclared_cases.append(index)
        elif case["values"]["mode"] not in modes:
            modes.append(case["values"]["mode"])
    return {
        "declared_modes": modes,
        "declared_case_count": len(cases) - len(undeclared_cases),
        "undeclared_cases": undeclared_cases,
    }


def _resources_rollup(cases):
    undeclared_cases = [index for index, case in enumerate(cases)
                        if "first_shortfall_resources" not in case["declared"]]
    resource_case_counts = {name: 0 for name in UNMET_RESOURCES}
    shortfall_cases = 0
    multiple_cases = 0
    for case in cases:
        if "first_shortfall_resources" not in case["declared"]:
            continue
        resources = case["values"]["first_shortfall_resources"]
        if resources:
            shortfall_cases += 1
        if len(resources) > 1:
            multiple_cases += 1
        for name in resources:
            resource_case_counts[name] += 1
    return {
        "declared_case_count": len(cases) - len(undeclared_cases),
        "undeclared_cases": undeclared_cases,
        "resource_case_counts": resource_case_counts,
        "declared_shortfall_case_count": shortfall_cases,
        "n_cases_with_multiple_shortfall_resources": multiple_cases,
    }


def _autonomy_rollup(cases):
    rollup = {
        "n_cases": len(cases),
        "undeclared_field_cases": _undeclared_field_cases(cases, AUTONOMY_CASE_FIELDS),
        "modes": _mode_rollup(cases),
        "external_receipts": _numeric_rollup(
            cases, lambda case: _field(case, "external_receipts")),
        "first_shortfall_hour": _event_rollup(
            cases, lambda case: _field(case, "first_shortfall_hour"), "first_hour"),
        "first_shortfall_resources": _resources_rollup(cases),
        "unmet": {name: _numeric_rollup(
            cases, lambda case, resource=name: _nested_field(case, "unmet", resource))
            for name in UNMET_RESOURCES},
    }
    if any("local_water_collection" in case["declared"] for case in cases):
        rollup["local_water_collection"] = {
            "declared_case_count": sum(
                1 for case in cases if "local_water_collection" in case["declared"]),
            "undeclared_cases": [index for index, case in enumerate(cases)
                                 if "local_water_collection" not in case["declared"]],
            **{name: _numeric_rollup(
                cases, lambda case, field=name: _nested_field(
                    case, "local_water_collection", field))
               for name in COLLECTION_NUMERIC_FIELDS},
            "first_limited_hour": _event_rollup(
                cases, lambda case: _nested_field(
                    case, "local_water_collection", "first_limited_hour"),
                "first_hour"),
        }
    return rollup


def _channel_state(case, fields):
    declared = [name for name in fields if name in case["declared"]]
    if not declared:
        return "undeclared", None
    first = None
    crossed = False
    for name in declared:
        value = case["values"][name]
        if name == "first_service_loss_hour":
            hours = [hour for hour in value["values"].values() if hour is not None]
            if hours:
                crossed = True
                first = min(hours) if first is None else min(first, min(hours))
        elif value is not None:
            crossed = True
            first = value if first is None else min(first, value)
    return ("crossed" if crossed else "clear"), first


def _channel_rollup(cases, fields):
    declared_case_count = 0
    crossed_case_count = 0
    undeclared_cases = []
    first_crossings = []
    for index, case in enumerate(cases):
        state, first = _channel_state(case, fields)
        if state == "undeclared":
            undeclared_cases.append(index)
            continue
        declared_case_count += 1
        if state == "crossed":
            crossed_case_count += 1
            first_crossings.append(first)
    return {
        "declared_case_count": declared_case_count,
        "undeclared_cases": undeclared_cases,
        "crossed_case_count": crossed_case_count,
        "first_crossing_hour": min(first_crossings) if first_crossings else None,
    }


def _spare_deliveries_rollup(cases):
    enabled_cases = []
    disabled_cases = []
    undeclared_cases = []
    for index, case in enumerate(cases):
        if "spare_deliveries_enabled" not in case["declared"]:
            undeclared_cases.append(index)
        elif case["values"]["spare_deliveries_enabled"]:
            enabled_cases.append(index)
        else:
            disabled_cases.append(index)
    return {
        "declared_case_count": len(cases) - len(undeclared_cases),
        "undeclared_cases": undeclared_cases,
        "enabled_cases": enabled_cases,
        "disabled_cases": disabled_cases,
    }


def _occupancy_rollup(cases):
    return {
        "n_cases": len(cases),
        "undeclared_field_cases": _undeclared_field_cases(cases, OCCUPANCY_CASE_FIELDS),
        "spare_deliveries_enabled": _spare_deliveries_rollup(cases),
        "channels": {name: _channel_rollup(cases, fields)
                     for name, fields in OCCUPANCY_CHANNELS},
        "reclaimed_water_l": _numeric_rollup(
            cases, lambda case: _field(case, "reclaimed_water_l")),
        "treatment_energy_kwh": _numeric_rollup(
            cases, lambda case: _field(case, "treatment_energy_kwh")),
        "internal_hydroponic_alternative": {
            "declared_case_count": sum(
                1 for case in cases if "internal_hydroponic_alternative" in case["declared"]),
            "undeclared_cases": [index for index, case in enumerate(cases)
                                 if "internal_hydroponic_alternative" not in case["declared"]],
            "unmet_withdrawal_l": _numeric_rollup(
                cases, lambda case: _nested_field(
                    case, "internal_hydroponic_alternative", "unmet_withdrawal_l")),
            "first_shortfall_hour": _event_rollup(
                cases, lambda case: _nested_field(
                    case, "internal_hydroponic_alternative", "first_shortfall_hour"),
                "first_hour"),
        },
        "farm_replay_alternative": {
            "declared_case_count": sum(
                1 for case in cases if "farm_replay_alternative" in case["declared"]),
            "undeclared_cases": [index for index, case in enumerate(cases)
                                 if "farm_replay_alternative" not in case["declared"]],
            "receipts_l": _numeric_rollup(
                cases, lambda case: _nested_field(
                    case, "farm_replay_alternative", "receipts_l")),
            "pending_transfer_l": _numeric_rollup(
                cases, lambda case: _nested_field(
                    case, "farm_replay_alternative", "pending_transfer_l")),
            "unmet_withdrawal_l": _numeric_rollup(
                cases, lambda case: _nested_field(
                    case, "farm_replay_alternative", "unmet_withdrawal_l")),
            "first_shortfall_minute": _event_rollup(
                cases, lambda case: _nested_field(
                    case, "farm_replay_alternative", "first_shortfall_minute"),
                "first_minute"),
        },
    }


def _correlation(cases):
    active_channel_case_counts = {name: 0 for name in CHANNEL_NAMES}
    no_active = 0
    single_active = 0
    multiple_active = 0
    correlated_cases = []
    cases_with_undeclared_channels = []
    max_coincident_channels = 0
    for index, case in enumerate(cases):
        active = []
        undeclared = []
        for name, fields in OCCUPANCY_CHANNELS:
            state, _first = _channel_state(case, fields)
            if state == "crossed":
                active.append(name)
                active_channel_case_counts[name] += 1
            elif state == "undeclared":
                undeclared.append(name)
        if len(active) > max_coincident_channels:
            max_coincident_channels = len(active)
        if undeclared:
            cases_with_undeclared_channels.append({"case": index, "channels": undeclared})
        if not active:
            if len(undeclared) < len(OCCUPANCY_CHANNELS):
                no_active += 1
        elif len(active) == 1:
            single_active += 1
        else:
            multiple_active += 1
            correlated_cases.append({"case": index, "channels": active})
    return {
        "active_channel_case_counts": active_channel_case_counts,
        "n_cases_no_active_channels": no_active,
        "n_cases_single_active_channel": single_active,
        "n_cases_multiple_active_channels": multiple_active,
        "max_coincident_channels": max_coincident_channels,
        "correlated_cases": correlated_cases,
        "cases_with_undeclared_channels": cases_with_undeclared_channels,
    }


def _declared_shortfall_resources(case):
    resources = set()
    if "first_shortfall_resources" in case["declared"]:
        resources.update(case["values"]["first_shortfall_resources"])
    if "unmet" in case["declared"]:
        unmet = case["values"]["unmet"]
        for name in UNMET_RESOURCES:
            if name in unmet["declared"] and unmet["values"][name] > 0:
                resources.add(name)
    return [name for name in UNMET_RESOURCES if name in resources]


def _autonomy_case_row(scenario, index, case):
    declared = [name for name in AUTONOMY_CASE_FIELDS if name in case["declared"]]
    undeclared = [name for name in AUTONOMY_CASE_FIELDS if name not in case["declared"]]
    return {
        "scenario": scenario,
        "ledger": "autonomy",
        "case": index,
        "declared_fields": ";".join(declared),
        "undeclared_fields": ";".join(undeclared),
        "active_channels": "",
        "undeclared_channels": "",
        "declared_shortfall_resources": ";".join(_declared_shortfall_resources(case)),
    }


def _occupancy_case_row(scenario, index, case):
    declared = [name for name in OCCUPANCY_CASE_FIELDS if name in case["declared"]]
    undeclared = [name for name in OCCUPANCY_CASE_FIELDS if name not in case["declared"]]
    active = []
    undeclared_channels = []
    for name, fields in OCCUPANCY_CHANNELS:
        state, _first = _channel_state(case, fields)
        if state == "crossed":
            active.append(name)
        elif state == "undeclared":
            undeclared_channels.append(name)
    return {
        "scenario": scenario,
        "ledger": "occupancy",
        "case": index,
        "declared_fields": ";".join(declared),
        "undeclared_fields": ";".join(undeclared),
        "active_channels": ";".join(active),
        "undeclared_channels": ";".join(undeclared_channels),
        "declared_shortfall_resources": "",
    }


def _undeclared_case_count(undeclared_field_cases):
    return len({index for indices in undeclared_field_cases.values() for index in indices})


def _display_total(value):
    return "undeclared" if value is None else value


def _display_hour(value, declared_case_count):
    if value is not None:
        return value
    return "undeclared" if declared_case_count == 0 else "none"


def _site_rows(sites):
    rows = []
    for site in sites:
        autonomy = site["autonomy"]
        occupancy = site["occupancy"]
        rows.append({
            "scenario": site["scenario"],
            "support_state": site["support_state"],
            "missing_channels": ";".join(site.get("missing_channels", [])),
            "n_autonomy_cases": autonomy["n_cases"],
            "n_occupancy_cases": occupancy["n_cases"],
            "autonomy_undeclared_case_count": _undeclared_case_count(
                autonomy["undeclared_field_cases"]),
            "occupancy_undeclared_case_count": _undeclared_case_count(
                occupancy["undeclared_field_cases"]),
            "active_channel_count": sum(
                1 for name in CHANNEL_NAMES
                if occupancy["channels"][name]["crossed_case_count"]),
            "max_coincident_channels": site["correlation"]["max_coincident_channels"],
            "n_correlated_cases": len(site["correlation"]["correlated_cases"]),
            "declared_unmet_energy_kwh_total": _display_total(
                autonomy["unmet"]["energy_kwh"]["declared_total"]),
            "declared_unmet_water_l_total": _display_total(
                autonomy["unmet"]["water_l"]["declared_total"]),
            "declared_unmet_food_kg_total": _display_total(
                autonomy["unmet"]["food_kg"]["declared_total"]),
        })
    return rows


def _site_rollup(validated_site, autonomy_cases, occupancy_cases):
    summary = _site_summary(validated_site)
    item = {
        "scenario": validated_site["scenario"],
        "support_state": summary["support_state"],
        "autonomy": _autonomy_rollup(autonomy_cases),
        "occupancy": _occupancy_rollup(occupancy_cases),
        "correlation": _correlation(occupancy_cases),
    }
    if summary.get("missing_channels"):
        item["missing_channels"] = list(summary["missing_channels"])
    return item


def _site_has_undeclared(site):
    return bool(site["autonomy"]["undeclared_field_cases"]
                or site["occupancy"]["undeclared_field_cases"])


def _aggregate(sites):
    state_counts = {}
    for site in sites:
        state = site["support_state"]
        state_counts[state] = state_counts.get(state, 0) + 1
    active_site_counts = {name: 0 for name in CHANNEL_NAMES}
    undeclared_site_counts = {name: 0 for name in CHANNEL_NAMES}
    for site in sites:
        for name in CHANNEL_NAMES:
            channel = site["occupancy"]["channels"][name]
            if channel["crossed_case_count"]:
                active_site_counts[name] += 1
            if channel["undeclared_cases"]:
                undeclared_site_counts[name] += 1
    return {
        "n_sites": len(sites),
        "support_state_counts": state_counts,
        "n_sites_with_autonomy_cases": sum(1 for site in sites
                                           if site["autonomy"]["n_cases"]),
        "n_sites_with_occupancy_cases": sum(1 for site in sites
                                            if site["occupancy"]["n_cases"]),
        "n_sites_with_undeclared_ledger_fields": sum(1 for site in sites
                                                     if _site_has_undeclared(site)),
        "n_sites_with_correlated_multichannel_cases": sum(
            1 for site in sites if site["correlation"]["correlated_cases"]),
        "total_autonomy_cases": sum(site["autonomy"]["n_cases"] for site in sites),
        "total_occupancy_cases": sum(site["occupancy"]["n_cases"] for site in sites),
        "total_cases_with_multiple_active_channels": sum(
            site["correlation"]["n_cases_multiple_active_channels"] for site in sites),
        "max_coincident_channels": max(
            (site["correlation"]["max_coincident_channels"] for site in sites), default=0),
        "active_channel_site_counts": active_site_counts,
        "channel_undeclared_site_counts": undeclared_site_counts,
        "cross_site_summation": False,
    }


def _extract_scope_note(document):
    scope = document.get("scope")
    if isinstance(scope, dict) and isinstance(scope.get("note"), str):
        return scope["note"]
    return None


def _build(validated, document, raw):
    sites = []
    case_rows = []
    for index, (validated_site, raw_site) in enumerate(
            zip(validated["sites"], document["sites"])):
        scenario = validated_site["scenario"]
        autonomy_cases = [
            _validate_autonomy_case(case, f"sites[{index}].autonomy[{case_index}]")
            for case_index, case in enumerate(raw_site["autonomy"])]
        occupancy_cases = [
            _validate_occupancy_case(case, f"sites[{index}].occupancy[{case_index}]")
            for case_index, case in enumerate(raw_site["occupancy"])]
        sites.append(_site_rollup(validated_site, autonomy_cases, occupancy_cases))
        case_rows.extend(_autonomy_case_row(scenario, case_index, case)
                         for case_index, case in enumerate(autonomy_cases))
        case_rows.extend(_occupancy_case_row(scenario, case_index, case)
                         for case_index, case in enumerate(occupancy_cases))
    report = {
        "schema_version": 1,
        "notice": NOTICE,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "interface_contract": (
            "synthetic site-comparison-style autonomy/occupancy ledger rollup; "
            "declared dimensionless fields only"
        ),
        "input_schema": INPUT_SCHEMA,
        "source_schema": SOURCE_SCHEMA,
        "input_sha256": sha256(raw),
        "source_context": {
            "days": validated["days"],
            "duration_hours": validated["duration_hours"],
            "oxygen_makeup_enabled": validated["oxygen_makeup_enabled"],
            "scope_note": _extract_scope_note(document),
        },
        "rollup_contract": {
            "declared_fields_only": True,
            "undeclared_marker_policy": (
                "explicit; never imputed as zero, false, clear or nominal"),
            "cross_site_summation": False,
            "readiness_or_safety_score_emitted": False,
        },
        "sites": sites,
        "aggregate": _aggregate(sites),
        "boundaries": list(OCCUPANCY_BOUNDARIES),
        "limits": list(OCCUPANCY_LIMITS),
    }
    return report, case_rows


def _render_report(report):
    sites = report["sites"]
    aggregate = report["aggregate"]
    lines = [
        "# Synthetic habitat autonomy/occupancy ledger rollup",
        "",
        NOTICE,
        "",
        "Declared dimensionless bookkeeping only. Every field an entry does not declare "
        "stays an explicit undeclared marker; it is never imputed as zero, false, clear "
        "or nominal, and no readiness, safety or clinical score is computed.",
        "",
        "## Per-site ledger rollup",
        "",
        "| Scenario | Support state | Autonomy cases | Occupancy cases | Unmet energy | Unmet water | Unmet food | Active channels | Max coincident | Correlated cases |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for site in sites:
        autonomy = site["autonomy"]
        occupancy = site["occupancy"]
        lines.append(
            f"| {site['scenario']} | {site['support_state']} | {autonomy['n_cases']} | "
            f"{occupancy['n_cases']} | "
            f"{_display_total(autonomy['unmet']['energy_kwh']['declared_total'])} | "
            f"{_display_total(autonomy['unmet']['water_l']['declared_total'])} | "
            f"{_display_total(autonomy['unmet']['food_kg']['declared_total'])} | "
            f"{sum(1 for name in CHANNEL_NAMES if occupancy['channels'][name]['crossed_case_count'])} | "
            f"{site['correlation']['max_coincident_channels']} | "
            f"{len(site['correlation']['correlated_cases'])} |")
    lines.extend([
        "",
        "## Per-channel occupancy crossings",
        "",
        "| Scenario | Channel | Declared cases | Crossed cases | First crossing hour | Undeclared cases |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ])
    for site in sites:
        for name in CHANNEL_NAMES:
            channel = site["occupancy"]["channels"][name]
            undeclared = ", ".join(str(index) for index in channel["undeclared_cases"])
            lines.append(
                f"| {site['scenario']} | {name} | {channel['declared_case_count']} | "
                f"{channel['crossed_case_count']} | "
                f"{_display_hour(channel['first_crossing_hour'], channel['declared_case_count'])} | "
                f"{undeclared or 'none'} |")
    lines.extend(["", "## Correlated multi-channel cases", ""])
    any_correlated = False
    for site in sites:
        for entry in site["correlation"]["correlated_cases"]:
            any_correlated = True
            lines.append(f"- {site['scenario']} case {entry['case']}: "
                         f"{', '.join(entry['channels'])}")
    if not any_correlated:
        lines.append("- none")
    lines.extend(["", "## Undeclared markers (never imputed)", ""])
    any_undeclared = False
    for site in sites:
        for ledger in ("autonomy", "occupancy"):
            for field, cases in site[ledger]["undeclared_field_cases"].items():
                any_undeclared = True
                lines.append(f"- {site['scenario']} {ledger} {field}: undeclared in cases "
                             f"[{', '.join(str(index) for index in cases)}]")
    if not any_undeclared:
        lines.append("- none")
    lines.extend([
        "",
        "## Aggregate",
        "",
        f"- n_sites: {aggregate['n_sites']}",
        f"- total_autonomy_cases: {aggregate['total_autonomy_cases']}",
        f"- total_occupancy_cases: {aggregate['total_occupancy_cases']}",
        f"- n_sites_with_undeclared_ledger_fields: "
        f"{aggregate['n_sites_with_undeclared_ledger_fields']}",
        f"- n_sites_with_correlated_multichannel_cases: "
        f"{aggregate['n_sites_with_correlated_multichannel_cases']}",
        f"- total_cases_with_multiple_active_channels: "
        f"{aggregate['total_cases_with_multiple_active_channels']}",
        f"- max_coincident_channels: {aggregate['max_coincident_channels']}",
        "",
        "### Active channel site counts",
        "",
    ])
    for name in CHANNEL_NAMES:
        lines.append(f"- {name}: {aggregate['active_channel_site_counts'][name]}")
    lines.extend([
        "",
        "No declared total, first-event minimum or coincidence count sums across sites; "
        "each site keeps its own row and case indices.",
        "",
        "## Boundaries",
        "",
    ])
    lines.extend(f"- {item}" for item in report["boundaries"])
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in report["limits"])
    return ("\n".join(lines) + "\n").encode("utf-8")


def habitat_occupancy_rollup(input_path: Path, output: Path) -> dict:
    """Publish a bounded synthetic autonomy/occupancy ledger rollup from one JSON file."""
    document, raw = _read_interface(input_path)
    validated = _validate(document)
    report, case_rows = _build(validated, document, raw)
    sites = report["sites"]
    files = {
        "input_interface.json": raw,
        "habitat_occupancy_summary.json": json_bytes(report),
        "habitat_occupancy_sites.csv": csv_bytes(list(SITE_CSV_COLUMNS), _site_rows(sites)),
        "habitat_occupancy_cases.csv": csv_bytes(list(CASE_CSV_COLUMNS), case_rows),
        "REPORT.md": _render_report(report),
    }
    aggregate = report["aggregate"]
    metadata = {
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "life_support_validation": False,
        "culture_chamber_specification": False,
        "real_habitat_coupling": False,
        "readiness_or_safety_score_emitted": False,
        "undeclared_marker_policy": "explicit",
        "n_sites": len(sites),
        "n_autonomy_cases": aggregate["total_autonomy_cases"],
        "n_occupancy_cases": aggregate["total_occupancy_cases"],
        "source_schema": SOURCE_SCHEMA,
    }
    missing_sites = [site for site in sites if site.get("missing_channels")]
    if missing_sites:
        metadata["per_site_missing_channels"] = {
            site["scenario"]: site["missing_channels"] for site in missing_sites}
    undeclared_sites = [site for site in sites if _site_has_undeclared(site)]
    if undeclared_sites:
        metadata["per_site_undeclared_field_cases"] = {
            site["scenario"]: {
                "autonomy": site["autonomy"]["undeclared_field_cases"],
                "occupancy": site["occupancy"]["undeclared_field_cases"],
            }
            for site in undeclared_sites
        }
    return publish_bundle(
        output,
        kind="dimensionless_habitat_occupancy_rollup",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
