"""Bounded synthetic habitat support-interface handoff.

This module consumes one explicit-path JSON document shaped like the synthetic
site-comparison report from the habitat resource sandbox. It maps only declared
dimensionless or normalized fields into a station-level bookkeeping summary.
It imports no habitat code, discovers no sibling repository, converts no units
and defines no life-support, culture-chamber or clinical quantity.
"""
from __future__ import annotations

import math
import os
import re
import stat
from pathlib import Path

from .artifacts import InputError, csv_bytes, decode_json, json_bytes, publish_bundle, sha256
from .exchange import NOTICE, number

INPUT_SCHEMA = "synthetic-habitat-support-interface-input/1"
SOURCE_SCHEMA = "synthetic-habitat-site-comparison/1"
RESULT_KIND = "dimensionless_habitat_support_interface"
MAX_INTERFACE_BYTES = 2_000_000
MAX_SITES = 64
MAX_LEDGER_CASES = 32
MAX_SCENARIO_LENGTH = 96
SCENARIO_PATTERN = re.compile(r"[A-Za-z0-9_.-]{1,%d}" % MAX_SCENARIO_LENGTH)
SUPPORT_FIELDS = (
    "service_fraction", "reserve_crossing", "shortfall_ratio",
    "atmosphere_crossing", "thermal_crossing", "maintenance_crossing",
)
OPTIONAL_INTERFACE_FIELDS = ("missing_channels", "channel_uncertainty")
MISSING_CHANNEL_STATE = "missing_channel"
SITE_FIELDS = ("scenario", "support_interface", "autonomy", "occupancy")
SUPPORT_STATES = (
    "shortfall", "reserve_crossing", "service_degraded", "ledger_crossing", "nominal",
)
ATTENTION_FLAGS = (
    "partial_service", "reserve_crossing", "shortfall",
    "atmosphere_crossing", "thermal_crossing", "maintenance_crossing",
)
CSV_COLUMNS = (
    "scenario", "service_fraction", "reserve_crossing", "shortfall_ratio",
    "atmosphere_crossing", "thermal_crossing", "maintenance_crossing",
    "support_state", "lumped_attention_flag",
)
BOUNDARIES = (
    "Synthetic bookkeeping only: this summary is not life-support validation.",
    "Not a culture-chamber specification: no atmosphere, thermal, maintenance, water, food, "
    "pressure, radiation, egress or occupancy setpoint is defined, checked or recommended.",
    "Habitat atmosphere, thermal and maintenance ledgers are invented schedules, not measurements, "
    "engineering analyses or certification evidence.",
    "No habitat code is imported and no sibling repository is discovered; only this explicit input "
    "file is read.",
    "No units are converted into biological quantities and no dimensionless value is mapped to "
    "gestational time, physiology or clinical outcome.",
    "No real habitat coupling, closed-loop control, device command or procurement action is produced.",
)
LIMITS = (
    "Every declared value is an invented dimensionless software quantity.",
    "The consumer maps only the declared support_interface block; sibling autonomy and occupancy "
    "ledgers are shape context and are not interpreted.",
    "A support state is a bookkeeping label derived from declared flags, not a safety, reliability "
    "or readiness assessment.",
    "No claim about complete gestation, surrogacy, congenital outcomes or life-support sufficiency "
    "is computed.",
)
MISSING_CHANNEL_LIMIT = (
    "A support channel whose input is absent stays an explicit missing marker: it is never "
    "imputed as zero or degraded, it is excluded from aggregate means, minima and maxima, and "
    "no uncertainty is assigned to it. Declared per-channel uncertainty is carried only for "
    "channels that declare a value."
)


def _boolean(value, label):
    if not isinstance(value, bool):
        raise InputError(f"{label} must be boolean")
    return value


def _missing_channels(interface: dict, index: int) -> list[str]:
    """Return the explicitly missing channels, preserving the canonical order."""
    declaration = interface.get("missing_channels")
    if declaration is None:
        undeclared = [name for name in SUPPORT_FIELDS if name not in interface]
        if undeclared:
            raise InputError(f"sites[{index}].support_interface must contain exactly: "
                             f"{', '.join(SUPPORT_FIELDS)}; undeclared: "
                             f"{', '.join(undeclared)}")
        return []
    label = f"sites[{index}].support_interface missing_channels"
    if not isinstance(declaration, list):
        raise InputError(f"{label} must be a list of support channel names")
    seen = set()
    for name in declaration:
        if not isinstance(name, str) or name not in SUPPORT_FIELDS:
            raise InputError(f"{label} must name declared support channels: "
                             f"{', '.join(SUPPORT_FIELDS)}")
        if name in seen:
            raise InputError(f"{label} must not repeat a channel: {name}")
        seen.add(name)
    missing = [name for name in SUPPORT_FIELDS if name in seen]
    for name in missing:
        if name in interface:
            raise InputError(f"sites[{index}].support_interface declares a value for the "
                             f"missing channel {name}; a missing channel input is never imputed")
    return missing


def _channel_uncertainty(interface: dict, present: list[str], index: int,
                         scenario: str) -> dict:
    """Return declared dimensionless per-channel uncertainty for present channels only."""
    block = interface.get("channel_uncertainty")
    if block is None:
        return {}
    label = f"sites[{index}].support_interface channel_uncertainty"
    if not isinstance(block, dict):
        raise InputError(f"{label} must be an object keyed by declared support channels")
    for name in block:
        if name not in present:
            raise InputError(f"{label} names a channel that is not declared for {scenario}: "
                             f"{name}; a missing channel input is never imputed")
    return {name: number(block[name], f"{scenario} channel_uncertainty {name}", 0.0, 1.0)
            for name in SUPPORT_FIELDS if name in block}


def _read_interface(path: Path) -> tuple[dict, bytes]:
    candidate = Path(path)
    try:
        info = os.lstat(candidate)
    except OSError as exc:
        raise InputError(f"Habitat interface input is not readable: {candidate}") from exc
    if stat.S_ISLNK(info.st_mode):
        raise InputError("Habitat interface input must be a regular file, not a symlink")
    if not stat.S_ISREG(info.st_mode):
        raise InputError("Habitat interface input must be a regular file")
    if info.st_size > MAX_INTERFACE_BYTES:
        raise InputError(f"Habitat interface input exceeds the {MAX_INTERFACE_BYTES} byte limit")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(candidate, flags)
    except OSError as exc:
        raise InputError(f"Habitat interface input is not readable: {candidate}") from exc
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode):
            raise InputError("Habitat interface input must be a regular file")
        if opened.st_size > MAX_INTERFACE_BYTES:
            raise InputError(f"Habitat interface input exceeds the {MAX_INTERFACE_BYTES} byte limit")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            raw = stream.read(MAX_INTERFACE_BYTES + 1)
    finally:
        os.close(descriptor)
    if len(raw) > MAX_INTERFACE_BYTES:
        raise InputError(f"Habitat interface input exceeds the {MAX_INTERFACE_BYTES} byte limit")
    document = decode_json(raw)
    if not isinstance(document, dict):
        raise InputError("Habitat interface input must be a JSON object")
    return document, raw


def _validate(document: dict) -> dict:
    for key in ("schema", "source_schema", "days", "duration_hours",
                "oxygen_makeup_enabled", "sites"):
        if key not in document:
            raise InputError(f"Habitat interface input must declare {key}")
    if document["schema"] != INPUT_SCHEMA:
        raise InputError(f"Habitat interface schema must be {INPUT_SCHEMA}")
    if document["source_schema"] != SOURCE_SCHEMA:
        raise InputError(f"Habitat interface source_schema must be {SOURCE_SCHEMA}")
    days = document["days"]
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 10_000:
        raise InputError("days must be an integer in [1, 10000]")
    duration = number(document["duration_hours"], "duration_hours", 24, 240_000)
    if duration != days * 24:
        raise InputError("duration_hours must equal days * 24")
    oxygen_makeup = _boolean(document["oxygen_makeup_enabled"], "oxygen_makeup_enabled")
    sites = document["sites"]
    if not isinstance(sites, list) or not 1 <= len(sites) <= MAX_SITES:
        raise InputError(f"sites must be a list of 1-{MAX_SITES} entries")
    seen = set()
    validated = []
    for index, site in enumerate(sites):
        if not isinstance(site, dict):
            raise InputError(f"sites[{index}] must be an object")
        if set(site) != set(SITE_FIELDS):
            raise InputError(f"sites[{index}] must contain exactly: {', '.join(SITE_FIELDS)}")
        scenario = site["scenario"]
        if not isinstance(scenario, str) or not SCENARIO_PATTERN.fullmatch(scenario):
            raise InputError(f"sites[{index}].scenario must be a non-empty identifier of at most "
                             f"{MAX_SCENARIO_LENGTH} characters using A-Z, a-z, 0-9, "
                             "underscore, dot or hyphen")
        if scenario in seen:
            raise InputError(f"scenario names must be unique: {scenario}")
        seen.add(scenario)
        for ledger in ("autonomy", "occupancy"):
            cases = site[ledger]
            if not isinstance(cases, list) or len(cases) > MAX_LEDGER_CASES:
                raise InputError(f"sites[{index}].{ledger} must be a list of at most "
                                 f"{MAX_LEDGER_CASES} cases")
        interface = site["support_interface"]
        if not isinstance(interface, dict):
            raise InputError(f"sites[{index}].support_interface must be an object")
        unexpected = sorted(set(interface) - set(SUPPORT_FIELDS) - set(OPTIONAL_INTERFACE_FIELDS))
        if unexpected:
            raise InputError(f"sites[{index}].support_interface must contain exactly: "
                             f"{', '.join(SUPPORT_FIELDS)} plus optional "
                             f"{', '.join(OPTIONAL_INTERFACE_FIELDS)}; unexpected: "
                             f"{', '.join(unexpected)}")
        missing = _missing_channels(interface, index)
        present = [name for name in SUPPORT_FIELDS if name not in missing]
        undeclared = [name for name in present if name not in interface]
        if undeclared:
            raise InputError(f"sites[{index}].support_interface must contain exactly: "
                             f"{', '.join(SUPPORT_FIELDS)} unless missing_channels marks a "
                             f"channel missing; undeclared: {', '.join(undeclared)}")
        uncertainty = _channel_uncertainty(interface, present, index, scenario)
        validated.append({
            "scenario": scenario,
            "missing_channels": missing,
            "channel_uncertainty": uncertainty,
            "service_fraction": (number(interface["service_fraction"],
                                        f"{scenario} service_fraction", 0.0, 1.0)
                                 if "service_fraction" in interface else None),
            "reserve_crossing": (_boolean(interface["reserve_crossing"],
                                          f"{scenario} reserve_crossing")
                                 if "reserve_crossing" in interface else None),
            "shortfall_ratio": (number(interface["shortfall_ratio"],
                                       f"{scenario} shortfall_ratio", 0.0, 1.0)
                                if "shortfall_ratio" in interface else None),
            "atmosphere_crossing": (_boolean(interface["atmosphere_crossing"],
                                             f"{scenario} atmosphere_crossing")
                                    if "atmosphere_crossing" in interface else None),
            "thermal_crossing": (_boolean(interface["thermal_crossing"],
                                          f"{scenario} thermal_crossing")
                                 if "thermal_crossing" in interface else None),
            "maintenance_crossing": (_boolean(interface["maintenance_crossing"],
                                              f"{scenario} maintenance_crossing")
                                     if "maintenance_crossing" in interface else None),
        })
    return {
        "days": days,
        "duration_hours": duration,
        "oxygen_makeup_enabled": oxygen_makeup,
        "sites": validated,
    }


def _site_summary(site: dict) -> dict:
    missing = list(site["missing_channels"])
    service_fraction = site["service_fraction"]
    reserve_crossing = site["reserve_crossing"]
    shortfall_ratio = site["shortfall_ratio"]
    ledger = {
        "atmosphere": site["atmosphere_crossing"],
        "thermal": site["thermal_crossing"],
        "maintenance": site["maintenance_crossing"],
    }
    ledger_crossed = any(value is True for value in ledger.values())
    if missing:
        state = MISSING_CHANNEL_STATE
    elif shortfall_ratio > 0:
        state = "shortfall"
    elif reserve_crossing:
        state = "reserve_crossing"
    elif service_fraction < 1.0:
        state = "service_degraded"
    elif ledger_crossed:
        state = "ledger_crossing"
    else:
        state = "nominal"
    flags = {
        "partial_service": service_fraction is not None and service_fraction < 1.0,
        "reserve_crossing": reserve_crossing is True,
        "shortfall": shortfall_ratio is not None and shortfall_ratio > 0,
        **{f"{name}_crossing": value is True for name, value in ledger.items()},
    }
    item = {
        "scenario": site["scenario"],
        "service_fraction": service_fraction,
        "reserve_crossing": reserve_crossing,
        "shortfall_ratio": shortfall_ratio,
        "ledger_crossings": ledger,
        "support_state": state,
        "station_channels": {
            "service": ("missing" if service_fraction is None
                        else "complete" if service_fraction >= 1.0 else "partial"),
            "reserve": ("missing" if reserve_crossing is None
                        else "crossed" if reserve_crossing else "intact"),
            "shortfall": ("missing" if shortfall_ratio is None
                          else "declared" if shortfall_ratio > 0 else "none"),
            "ledger": ("missing" if any(value is None for value in ledger.values())
                       else "crossed" if ledger_crossed else "clear"),
        },
        "attention_flags": [name for name in ATTENTION_FLAGS if flags[name]],
        "lumped_attention_flag": any(flags.values()),
    }
    if missing:
        item["missing_channels"] = missing
    if site["channel_uncertainty"]:
        item["channel_uncertainty"] = dict(site["channel_uncertainty"])
    return item


def _aggregate(sites: list[dict]) -> dict:
    fractions = [site["service_fraction"] for site in sites
                 if site["service_fraction"] is not None]
    shortfalls = [site["shortfall_ratio"] for site in sites
                  if site["shortfall_ratio"] is not None]
    counts = {state: 0 for state in SUPPORT_STATES}
    for site in sites:
        state = site["support_state"]
        if state not in counts:
            counts[state] = 0
        counts[state] += 1
    aggregate = {
        "n_sites": len(sites),
        "mean_service_fraction": (math.fsum(fractions) / len(fractions)
                                  if fractions else None),
        "min_service_fraction": min(fractions) if fractions else None,
        "max_shortfall_ratio": max(shortfalls) if shortfalls else None,
        "any_reserve_crossing": any(site["reserve_crossing"] is True for site in sites),
        "n_shortfall_sites": sum(
            1 for site in sites
            if site["shortfall_ratio"] is not None and site["shortfall_ratio"] > 0),
        "n_ledger_crossing_sites": sum(
            1 for site in sites if any(value is True for value in site["ledger_crossings"].values())),
        "n_lumped_attention_sites": sum(
            1 for site in sites if site["lumped_attention_flag"]),
        "support_state_counts": counts,
        "n_sites_by_flag": {
            flag: sum(flag in site["attention_flags"] for site in sites)
            for flag in ATTENTION_FLAGS
        },
        "n_sites_with_multiple_flags": sum(len(site["attention_flags"]) > 1 for site in sites),
    }
    if any(site.get("missing_channels") for site in sites):
        aggregate["n_sites_with_missing_channels"] = sum(
            1 for site in sites if site.get("missing_channels"))
        aggregate["missing_channel_site_counts"] = {
            channel: sum(channel in site.get("missing_channels", []) for site in sites)
            for channel in SUPPORT_FIELDS
        }
        aggregate["missing_channel_scenarios"] = {
            channel: [site["scenario"] for site in sites
                      if channel in site.get("missing_channels", [])]
            for channel in SUPPORT_FIELDS
        }
    return aggregate


def _report(validated: dict, raw: bytes) -> dict:
    sites = [_site_summary(site) for site in validated["sites"]]
    limits = list(LIMITS)
    if any(site.get("missing_channels") for site in sites):
        limits.append(MISSING_CHANNEL_LIMIT)
    return {
        "schema_version": 1,
        "notice": NOTICE,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "interface_contract": (
            "synthetic site-comparison-style handoff; declared dimensionless fields only"
        ),
        "source_schema": SOURCE_SCHEMA,
        "input_sha256": sha256(raw),
        "source_context": {
            "days": validated["days"],
            "duration_hours": validated["duration_hours"],
            "oxygen_makeup_enabled": validated["oxygen_makeup_enabled"],
        },
        "sites": sites,
        "aggregate": _aggregate(sites),
        "station_framing": {
            "analogy": (
                "Synthetic station-level support channels in the spirit of the T32 "
                "observability addendum."
            ),
            "independent_channels": ["service", "reserve", "shortfall", "ledger"],
            "lumped_attention_flag": (
                "Collapses every declared channel; retained to show that one busy-or-not "
                "flag loses which support channel moved."
            ),
            "not_a_station_model": True,
        },
        "boundaries": list(BOUNDARIES),
        "limits": limits,
    }


def _display(value):
    return "missing" if value is None else value


def _rows(sites: list[dict]) -> list[dict]:
    return [{
        "scenario": site["scenario"],
        "service_fraction": _display(site["service_fraction"]),
        "reserve_crossing": _display(site["reserve_crossing"]),
        "shortfall_ratio": _display(site["shortfall_ratio"]),
        "atmosphere_crossing": _display(site["ledger_crossings"]["atmosphere"]),
        "thermal_crossing": _display(site["ledger_crossings"]["thermal"]),
        "maintenance_crossing": _display(site["ledger_crossings"]["maintenance"]),
        "support_state": site["support_state"],
        "lumped_attention_flag": site["lumped_attention_flag"],
    } for site in sites]


def habitat_interface(input_path: Path, output: Path) -> dict:
    """Publish a bounded synthetic support-interface summary from one JSON file."""
    document, raw = _read_interface(input_path)
    validated = _validate(document)
    report = _report(validated, raw)
    sites = report["sites"]
    lines = [
        "# Synthetic habitat support-interface handoff", "", NOTICE, "",
        "| Scenario | Service fraction | Reserve crossing | Shortfall ratio | State | Lumped flag | Flags over the scenario |",
        "| --- | ---: | --- | ---: | --- | --- | --- |",
    ]
    for site in sites:
        lines.append(
            f"| {site['scenario']} | {_display(site['service_fraction'])} | "
            f"{_display(site['reserve_crossing'])} | {_display(site['shortfall_ratio'])} | "
            f"{site['support_state']} | {site['lumped_attention_flag']} | "
            f"{', '.join(site['attention_flags']) or 'none'} |")
    aggregate = report["aggregate"]
    lines.extend([
        "", "## Aggregate", "",
        f"- n_sites: {aggregate['n_sites']}",
        f"- mean_service_fraction: {_display(aggregate['mean_service_fraction'])}",
        f"- min_service_fraction: {_display(aggregate['min_service_fraction'])}",
        f"- max_shortfall_ratio: {_display(aggregate['max_shortfall_ratio'])}",
        f"- any_reserve_crossing: {aggregate['any_reserve_crossing']}",
        f"- n_shortfall_sites: {aggregate['n_shortfall_sites']}",
        f"- n_ledger_crossing_sites: {aggregate['n_ledger_crossing_sites']}",
        f"- n_lumped_attention_sites: {aggregate['n_lumped_attention_sites']}",
        f"- Sites with multiple flags over the scenario: {aggregate['n_sites_with_multiple_flags']}",
        "", "Each flag counts a site once. Flags on the same site can occur at different times.",
    ])
    if aggregate.get("n_sites_with_missing_channels"):
        lines.extend([
            "",
            f"- n_sites_with_missing_channels: {aggregate['n_sites_with_missing_channels']}",
            f"- missing_channel_site_counts: {aggregate['missing_channel_site_counts']}",
            "",
            "Sites with a missing channel input are excluded from the aggregate means, "
            "minima and maxima; a missing channel is never imputed as zero or degraded.",
        ])
    lines.extend([
        "", "## Boundaries", "",
    ])
    lines.extend(f"- {item}" for item in report["boundaries"])
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in report["limits"])
    files = {
        "input_interface.json": raw,
        "support_interface_summary.json": json_bytes(report),
        "support_interface_sites.csv": csv_bytes(list(CSV_COLUMNS), _rows(sites)),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    metadata = {
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "life_support_validation": False,
        "culture_chamber_specification": False,
        "real_habitat_coupling": False,
        "n_sites": len(sites),
        "source_schema": SOURCE_SCHEMA,
    }
    missing_sites = [site for site in sites if site.get("missing_channels")]
    if missing_sites:
        metadata["per_site_missing_channels"] = {
            site["scenario"]: site["missing_channels"] for site in missing_sites}
        metadata["per_site_channel_status"] = {
            site["scenario"]: {channel: ("missing" if channel in site["missing_channels"]
                                         else "declared")
                               for channel in SUPPORT_FIELDS}
            for site in missing_sites
        }
        metadata["n_sites_with_missing_channels"] = len(missing_sites)
        metadata["missing_channel_site_counts"] = aggregate["missing_channel_site_counts"]
    uncertainty_sites = [site for site in sites if site.get("channel_uncertainty")]
    if uncertainty_sites:
        metadata["per_site_channel_uncertainty"] = {
            site["scenario"]: site["channel_uncertainty"] for site in uncertainty_sites}
    return publish_bundle(
        output, kind="dimensionless_habitat_support_interface", input_raw=raw, files=files,
        metadata=metadata)
