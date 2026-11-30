"""Bounded multi-channel habitat support-stress bookkeeping matrix.

This module consumes one explicit-path JSON document matching
``synthetic-habitat-support-interface-input/1`` (compatible with both
independent and ``shared_bus_coupled`` site-comparison exports). It preserves
every individual declared support channel per site, counts coincident ledger
crossings and active failure channels without collapsing them into a readiness
or safety score, and applies synthetic dimensionless shared-station contention
bookkeeping multipliers across 1-station and 4-station scenarios.

It imports no habitat code, discovers no sibling repository, converts no units,
and defines no life-support, culture-chamber, gestational or clinical quantity.
"""
from __future__ import annotations

import math
from pathlib import Path

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, sha256
from .exchange import NOTICE
from .habitat_interface import (
    ATTENTION_FLAGS,
    BOUNDARIES,
    INPUT_SCHEMA,
    LIMITS,
    MAX_INTERFACE_BYTES,
    SOURCE_SCHEMA,
    SUPPORT_FIELDS,
    SUPPORT_STATES,
    _display,
    _read_interface,
    _site_summary,
    _validate,
)

RESULT_KIND = "dimensionless_habitat_multichannel_stress"
LEDGER_CHANNELS = ("atmosphere", "thermal", "maintenance")
STATION_SCENARIOS = (
    ("single_station_1x", 1),
    ("shared_station_4x", 4),
)
STATION_MULTIPLIER_LABEL = "dimensionless_bookkeeping_only"

SITE_CSV_COLUMNS = (
    "scenario",
    "service_fraction",
    "service_gap",
    "reserve_crossing",
    "shortfall_ratio",
    "atmosphere_crossing",
    "thermal_crossing",
    "maintenance_crossing",
    "support_state",
    "active_failure_channel_count",
    "coincident_ledger_crossings",
    "active_failure_channels",
    "lumped_attention_flag",
)

STATION_CSV_COLUMNS = (
    "scenario",
    "station_scenario",
    "station_count",
    "contention_multiplier",
    "bookkeeping_scope",
    "baseline_service_fraction",
    "baseline_service_gap",
    "scaled_service_gap",
    "effective_service_fraction",
    "baseline_shortfall_ratio",
    "scaled_shortfall_ratio",
    "active_failure_channel_count",
    "coincident_ledger_crossings",
    "service_gap_saturated",
    "shortfall_ratio_saturated",
)

STRESS_BOUNDARIES = (
    *BOUNDARIES,
    "Multi-channel failure counts and shared-station contention multipliers are "
    "dimensionless bookkeeping arithmetic only; they never form a readiness, "
    "safety, reliability, gestational or clinical score.",
)

STRESS_LIMITS = (
    *LIMITS,
    "Shared-station contention bookkeeping scales only declared dimensionless "
    "service_gap (1.0 - service_fraction) and shortfall_ratio across synthetic "
    "1-station and 4-station multipliers clamped to [0.0, 1.0]; it is not a "
    "queueing, fluidic, thermal or physical capacity model.",
    "Oracle monitoring ground truth is unavailable in real deployment; declared "
    "flags record scenario-level crossings whose event times can differ.",
)
MISSING_CHANNEL_STRESS_LIMIT = (
    "A support channel whose input is absent stays an explicit missing marker: it is "
    "never imputed as zero, false or degraded, it is excluded from active-failure "
    "counts and from aggregate means, minima and maxima, and a site missing "
    "service_fraction or shortfall_ratio receives no station-contention rows. "
    "Declared per-channel uncertainty is carried only for channels that declare a value."
)


def _clamp_unit(value: float) -> float:
    return min(1.0, max(0.0, value))


def _station_scenarios(site_stress: dict) -> list[dict]:
    service_fraction = site_stress["service_fraction"]
    service_gap = site_stress["service_gap"]
    shortfall_ratio = site_stress["shortfall_ratio"]
    results = []
    for name, station_count in STATION_SCENARIOS:
        multiplier = float(station_count)
        raw_gap = service_gap * multiplier
        scaled_gap = _clamp_unit(raw_gap)
        effective_service = _clamp_unit(1.0 - scaled_gap)
        raw_shortfall = shortfall_ratio * multiplier
        scaled_shortfall = _clamp_unit(raw_shortfall)
        results.append({
            "station_scenario": name,
            "station_count": station_count,
            "contention_multiplier": multiplier,
            "bookkeeping_scope": STATION_MULTIPLIER_LABEL,
            "not_gestational_or_clinical": True,
            "baseline_service_fraction": service_fraction,
            "baseline_service_gap": service_gap,
            "unclamped_service_gap": raw_gap,
            "scaled_service_gap": scaled_gap,
            "effective_service_fraction": effective_service,
            "service_gap_saturated": raw_gap > 1.0,
            "baseline_shortfall_ratio": shortfall_ratio,
            "unclamped_shortfall_ratio": raw_shortfall,
            "scaled_shortfall_ratio": scaled_shortfall,
            "shortfall_ratio_saturated": raw_shortfall > 1.0,
        })
    return results


def _site_stress(site: dict) -> dict:
    base = _site_summary(site)
    service_fraction = site["service_fraction"]
    shortfall_ratio = site["shortfall_ratio"]
    service_gap = None if service_fraction is None else _clamp_unit(1.0 - service_fraction)
    ledger_crossings = base["ledger_crossings"]
    coincident_ledger_crossings = sum(
        1 for name in LEDGER_CHANNELS if ledger_crossings[name] is True)
    active_failure_channels = list(base["attention_flags"])
    uncertainty = site["channel_uncertainty"]
    channel_states = {
        "service_fraction": {
            "declared_value": service_fraction,
            "service_gap": service_gap,
            "active_failure": service_fraction is not None and service_fraction < 1.0,
            "flag_name": "partial_service",
            "status": base["station_channels"]["service"],
        },
        "reserve_crossing": {
            "declared_value": site["reserve_crossing"],
            "active_failure": site["reserve_crossing"] is True,
            "flag_name": "reserve_crossing",
            "status": base["station_channels"]["reserve"],
        },
        "shortfall_ratio": {
            "declared_value": shortfall_ratio,
            "active_failure": shortfall_ratio is not None and shortfall_ratio > 0.0,
            "flag_name": "shortfall",
            "status": base["station_channels"]["shortfall"],
        },
        "atmosphere_crossing": {
            "declared_value": site["atmosphere_crossing"],
            "active_failure": site["atmosphere_crossing"] is True,
            "flag_name": "atmosphere_crossing",
            "status": ("missing" if site["atmosphere_crossing"] is None
                       else "crossed" if site["atmosphere_crossing"] else "clear"),
        },
        "thermal_crossing": {
            "declared_value": site["thermal_crossing"],
            "active_failure": site["thermal_crossing"] is True,
            "flag_name": "thermal_crossing",
            "status": ("missing" if site["thermal_crossing"] is None
                       else "crossed" if site["thermal_crossing"] else "clear"),
        },
        "maintenance_crossing": {
            "declared_value": site["maintenance_crossing"],
            "active_failure": site["maintenance_crossing"] is True,
            "flag_name": "maintenance_crossing",
            "status": ("missing" if site["maintenance_crossing"] is None
                       else "crossed" if site["maintenance_crossing"] else "clear"),
        },
    }
    for name in site["missing_channels"]:
        channel_states[name]["missing"] = True
    for name, value in uncertainty.items():
        channel_states[name]["declared_uncertainty"] = value
    item = {
        "scenario": site["scenario"],
        "service_fraction": service_fraction,
        "service_gap": service_gap,
        "reserve_crossing": site["reserve_crossing"],
        "shortfall_ratio": shortfall_ratio,
        "atmosphere_crossing": site["atmosphere_crossing"],
        "thermal_crossing": site["thermal_crossing"],
        "maintenance_crossing": site["maintenance_crossing"],
        "ledger_crossings": ledger_crossings,
        "support_state": base["support_state"],
        "station_channels": base["station_channels"],
        "channels": channel_states,
        "active_failure_channels": active_failure_channels,
        "active_failure_channel_count": len(active_failure_channels),
        "coincident_ledger_crossings": coincident_ledger_crossings,
        "lumped_attention_flag": base["lumped_attention_flag"],
    }
    if site["missing_channels"]:
        item["missing_channels"] = list(site["missing_channels"])
    if uncertainty:
        item["channel_uncertainty"] = dict(uncertainty)
    if service_gap is None or shortfall_ratio is None:
        item["station_contention_scenarios"] = []
        item["station_contention_not_computable"] = {
            "reason": "missing channel inputs are never imputed",
            "missing_channels": [name for name in ("service_fraction", "shortfall_ratio")
                                 if site[name] is None],
        }
    else:
        item["station_contention_scenarios"] = _station_scenarios(item)
    return item


def _aggregate(sites: list[dict]) -> dict:
    fractions = [site["service_fraction"] for site in sites
                 if site["service_fraction"] is not None]
    gaps = [site["service_gap"] for site in sites if site["service_gap"] is not None]
    shortfalls = [site["shortfall_ratio"] for site in sites
                  if site["shortfall_ratio"] is not None]
    state_counts = {state: 0 for state in SUPPORT_STATES}
    for site in sites:
        state = site["support_state"]
        if state not in state_counts:
            state_counts[state] = 0
        state_counts[state] += 1
    per_channel_active_sites = {
        flag: sum(1 for site in sites if flag in site["active_failure_channels"])
        for flag in ATTENTION_FLAGS
    }
    per_channel_scenarios = {
        flag: [site["scenario"] for site in sites if flag in site["active_failure_channels"]]
        for flag in ATTENTION_FLAGS
    }
    station_summaries = {}
    for name, station_count in STATION_SCENARIOS:
        entries = [
            entry
            for site in sites
            for entry in site["station_contention_scenarios"]
            if entry["station_scenario"] == name
        ]
        eff_fractions = [entry["effective_service_fraction"] for entry in entries]
        scaled_gaps = [entry["scaled_service_gap"] for entry in entries]
        scaled_shortfalls = [entry["scaled_shortfall_ratio"] for entry in entries]
        station_summaries[name] = {
            "station_count": station_count,
            "contention_multiplier": float(station_count),
            "bookkeeping_scope": STATION_MULTIPLIER_LABEL,
            "mean_effective_service_fraction": (math.fsum(eff_fractions) / len(eff_fractions)
                                                if eff_fractions else None),
            "min_effective_service_fraction": min(eff_fractions) if eff_fractions else None,
            "max_scaled_service_gap": max(scaled_gaps) if scaled_gaps else None,
            "max_scaled_shortfall_ratio": max(scaled_shortfalls) if scaled_shortfalls else None,
            "n_sites_service_gap_saturated": sum(
                1 for entry in entries if entry["service_gap_saturated"]),
            "n_sites_shortfall_saturated": sum(
                1 for entry in entries if entry["shortfall_ratio_saturated"]),
        }
    def has_missing_channels(site: dict) -> bool:
        return bool(site.get("missing_channels"))
    aggregate = {
        "n_sites": len(sites),
        "mean_service_fraction": (math.fsum(fractions) / len(fractions)
                                  if fractions else None),
        "min_service_fraction": min(fractions) if fractions else None,
        "mean_service_gap": math.fsum(gaps) / len(gaps) if gaps else None,
        "max_service_gap": max(gaps) if gaps else None,
        "max_shortfall_ratio": max(shortfalls) if shortfalls else None,
        "max_active_failure_channel_count": max(
            site["active_failure_channel_count"] for site in sites),
        "max_coincident_ledger_crossings": max(
            site["coincident_ledger_crossings"] for site in sites),
        "n_nominal_sites": sum(
            1 for site in sites
            if site["active_failure_channel_count"] == 0
            and not has_missing_channels(site)),
        "n_single_channel_failure_sites": sum(
            1 for site in sites
            if site["active_failure_channel_count"] == 1
            and not has_missing_channels(site)),
        "n_multichannel_failure_sites": sum(
            1 for site in sites
            if site["active_failure_channel_count"] > 1
            and not has_missing_channels(site)),
        "n_all_ledger_channels_crossed_sites": sum(
            1 for site in sites if site["coincident_ledger_crossings"] == len(LEDGER_CHANNELS)),
        "support_state_counts": state_counts,
        "active_failure_sites_by_channel": per_channel_active_sites,
        "active_failure_scenarios_by_channel": per_channel_scenarios,
        "station_contention_aggregate": station_summaries,
    }
    if any(has_missing_channels(site) for site in sites):
        aggregate["n_sites_with_missing_channels"] = sum(
            1 for site in sites if has_missing_channels(site))
        aggregate["n_sites_all_channels_missing"] = sum(
            1 for site in sites
            if len(site.get("missing_channels", [])) == len(SUPPORT_FIELDS))
        aggregate["missing_channel_site_counts"] = {
            channel: sum(channel in site.get("missing_channels", []) for site in sites)
            for channel in SUPPORT_FIELDS
        }
        aggregate["missing_channel_scenarios"] = {
            channel: [site["scenario"] for site in sites
                      if channel in site.get("missing_channels", [])]
            for channel in SUPPORT_FIELDS
        }
        aggregate["n_sites_station_contention_not_computable"] = sum(
            1 for site in sites if site.get("station_contention_not_computable"))
    return aggregate


def _extract_scope_note(document: dict) -> str | None:
    scope = document.get("scope")
    if isinstance(scope, dict) and isinstance(scope.get("note"), str):
        return scope["note"]
    return None


def _report(validated: dict, document: dict, raw: bytes) -> dict:
    sites = [_site_stress(site) for site in validated["sites"]]
    aggregate = _aggregate(sites)
    return {
        "schema_version": 1,
        "notice": NOTICE,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "bookkeeping_scope": STATION_MULTIPLIER_LABEL,
        "readiness_or_safety_score_emitted": False,
        "interface_contract": (
            "synthetic site-comparison-style multi-channel stress matrix; "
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
        "declared_support_channels": list(SUPPORT_FIELDS),
        "declared_failure_flags": list(ATTENTION_FLAGS),
        "ledger_channels": list(LEDGER_CHANNELS),
        "station_contention_contract": {
            "bookkeeping_scope": STATION_MULTIPLIER_LABEL,
            "not_gestational_or_clinical": True,
            "not_a_physical_capacity_or_safety_model": True,
            "scenarios": [
                {
                    "station_scenario": name,
                    "station_count": count,
                    "contention_multiplier": float(count),
                }
                for name, count in STATION_SCENARIOS
            ],
            "formulas": {
                "service_gap": "1.0 - service_fraction",
                "scaled_service_gap": "clamp(service_gap * contention_multiplier, 0.0, 1.0)",
                "effective_service_fraction": "clamp(1.0 - scaled_service_gap, 0.0, 1.0)",
                "scaled_shortfall_ratio": "clamp(shortfall_ratio * contention_multiplier, 0.0, 1.0)",
            },
        },
        "sites": sites,
        "aggregate": aggregate,
        "boundaries": list(STRESS_BOUNDARIES),
        "limits": (list(STRESS_LIMITS) + [MISSING_CHANNEL_STRESS_LIMIT]
                   if any(site.get("missing_channels") for site in sites)
                   else list(STRESS_LIMITS)),
    }


def _site_rows(sites: list[dict]) -> list[dict]:
    return [
        {
            "scenario": site["scenario"],
            "service_fraction": _display(site["service_fraction"]),
            "service_gap": _display(site["service_gap"]),
            "reserve_crossing": _display(site["reserve_crossing"]),
            "shortfall_ratio": _display(site["shortfall_ratio"]),
            "atmosphere_crossing": _display(site["atmosphere_crossing"]),
            "thermal_crossing": _display(site["thermal_crossing"]),
            "maintenance_crossing": _display(site["maintenance_crossing"]),
            "support_state": site["support_state"],
            "active_failure_channel_count": site["active_failure_channel_count"],
            "coincident_ledger_crossings": site["coincident_ledger_crossings"],
            "active_failure_channels": ";".join(site["active_failure_channels"]),
            "lumped_attention_flag": site["lumped_attention_flag"],
        }
        for site in sites
    ]


def _station_rows(sites: list[dict]) -> list[dict]:
    rows = []
    for site in sites:
        for entry in site["station_contention_scenarios"]:
            rows.append({
                "scenario": site["scenario"],
                "station_scenario": entry["station_scenario"],
                "station_count": entry["station_count"],
                "contention_multiplier": entry["contention_multiplier"],
                "bookkeeping_scope": entry["bookkeeping_scope"],
                "baseline_service_fraction": entry["baseline_service_fraction"],
                "baseline_service_gap": entry["baseline_service_gap"],
                "scaled_service_gap": entry["scaled_service_gap"],
                "effective_service_fraction": entry["effective_service_fraction"],
                "baseline_shortfall_ratio": entry["baseline_shortfall_ratio"],
                "scaled_shortfall_ratio": entry["scaled_shortfall_ratio"],
                "active_failure_channel_count": site["active_failure_channel_count"],
                "coincident_ledger_crossings": site["coincident_ledger_crossings"],
                "service_gap_saturated": entry["service_gap_saturated"],
                "shortfall_ratio_saturated": entry["shortfall_ratio_saturated"],
            })
    return rows


def _render_report(report: dict) -> bytes:
    sites = report["sites"]
    aggregate = report["aggregate"]
    lines = [
        "# Synthetic habitat multi-channel support-stress matrix",
        "",
        NOTICE,
        "",
        "Bookkeeping scope: `dimensionless_bookkeeping_only`. Every declared support "
        "channel is preserved individually; no readiness, safety or clinical score is computed.",
        "",
        "## Per-site channel breakdown",
        "",
        "| Scenario | Service fraction | Service gap | Reserve | Shortfall | Atmosphere | Thermal | Maintenance | Active channels | Coincident ledgers | Support state |",
        "| --- | ---: | ---: | --- | ---: | --- | --- | --- | ---: | ---: | --- |",
    ]
    for site in sites:
        lines.append(
            f"| {site['scenario']} | {_display(site['service_fraction'])} | "
            f"{_display(site['service_gap'])} | "
            f"{_display(site['reserve_crossing'])} | {_display(site['shortfall_ratio'])} | "
            f"{_display(site['atmosphere_crossing'])} | {_display(site['thermal_crossing'])} | "
            f"{_display(site['maintenance_crossing'])} | {site['active_failure_channel_count']} | "
            f"{site['coincident_ledger_crossings']} | {site['support_state']} |"
        )
    lines.extend([
        "",
        "## Active failure channel inventory",
        "",
    ])
    for site in sites:
        active = ", ".join(site["active_failure_channels"]) or "none"
        suffix = ""
        if site.get("missing_channels"):
            suffix = f", missing_channels={', '.join(site['missing_channels'])}"
        lines.append(
            f"- {site['scenario']}: {active} "
            f"(count={site['active_failure_channel_count']}, "
            f"coincident_ledger_crossings={site['coincident_ledger_crossings']}{suffix})"
        )
    lines.extend([
        "",
        "## Synthetic shared-station contention bookkeeping (`dimensionless_bookkeeping_only`)",
        "",
        "| Scenario | Station scenario | Multiplier | Effective service fraction | Scaled service gap | Scaled shortfall ratio |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ])
    for site in sites:
        for entry in site["station_contention_scenarios"]:
            lines.append(
                f"| {site['scenario']} | {entry['station_scenario']} | "
                f"{entry['contention_multiplier']} | {entry['effective_service_fraction']} | "
                f"{entry['scaled_service_gap']} | {entry['scaled_shortfall_ratio']} |"
            )
    not_computable = [site for site in sites if site.get("station_contention_not_computable")]
    if not_computable:
        names = ", ".join(site["scenario"] for site in not_computable)
        lines.extend([
            "",
            f"No station-contention rows for: {names}. A missing service_fraction or "
            "shortfall_ratio is never imputed.",
        ])
    lines.extend([
        "",
        "## Aggregate",
        "",
        f"- n_sites: {aggregate['n_sites']}",
        f"- n_nominal_sites: {aggregate['n_nominal_sites']}",
        f"- n_single_channel_failure_sites: {aggregate['n_single_channel_failure_sites']}",
        f"- n_multichannel_failure_sites: {aggregate['n_multichannel_failure_sites']}",
        f"- n_all_ledger_channels_crossed_sites: {aggregate['n_all_ledger_channels_crossed_sites']}",
        f"- mean_service_fraction: {_display(aggregate['mean_service_fraction'])}",
        f"- min_service_fraction: {_display(aggregate['min_service_fraction'])}",
        f"- max_service_gap: {_display(aggregate['max_service_gap'])}",
        f"- max_shortfall_ratio: {_display(aggregate['max_shortfall_ratio'])}",
        f"- max_active_failure_channel_count: {aggregate['max_active_failure_channel_count']}",
        f"- max_coincident_ledger_crossings: {aggregate['max_coincident_ledger_crossings']}",
    ])
    if aggregate.get("n_sites_with_missing_channels"):
        lines.extend([
            f"- n_sites_with_missing_channels: {aggregate['n_sites_with_missing_channels']}",
            f"- n_sites_all_channels_missing: {aggregate['n_sites_all_channels_missing']}",
            f"- missing_channel_site_counts: {aggregate['missing_channel_site_counts']}",
            f"- n_sites_station_contention_not_computable: "
            f"{aggregate['n_sites_station_contention_not_computable']}",
            "",
            "Sites with a missing channel input are excluded from the nominal, "
            "single-channel and multichannel failure counts and from the aggregate means, "
            "minima and maxima; a missing channel is never imputed as zero, false or degraded.",
        ])
    lines.extend([
        "",
        "### Active failure site counts by channel",
        "",
    ])
    for flag in ATTENTION_FLAGS:
        lines.append(f"- {flag}: {aggregate['active_failure_sites_by_channel'][flag]}")
    lines.extend(["", "## Boundaries", ""])
    lines.extend(f"- {item}" for item in report["boundaries"])
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in report["limits"])
    return ("\n".join(lines) + "\n").encode("utf-8")


def habitat_stress_matrix(input_path: Path, output: Path) -> dict:
    """Publish a bounded multi-channel support-stress matrix bundle from one JSON file."""
    document, raw = _read_interface(input_path)
    validated = _validate(document)
    report = _report(validated, document, raw)
    sites = report["sites"]
    aggregate = report["aggregate"]
    files = {
        "input_interface.json": raw,
        "habitat_stress_summary.json": json_bytes(report),
        "habitat_stress_sites.csv": csv_bytes(list(SITE_CSV_COLUMNS), _site_rows(sites)),
        "habitat_stress_stations.csv": csv_bytes(list(STATION_CSV_COLUMNS), _station_rows(sites)),
        "REPORT.md": _render_report(report),
    }
    metadata = {
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "life_support_validation": False,
        "culture_chamber_specification": False,
        "real_habitat_coupling": False,
        "readiness_or_safety_score_emitted": False,
        "bookkeeping_scope": STATION_MULTIPLIER_LABEL,
        "n_sites": len(sites),
        "source_schema": SOURCE_SCHEMA,
        "preserved_support_channels": list(SUPPORT_FIELDS),
        "active_failure_sites_by_channel": aggregate["active_failure_sites_by_channel"],
        "per_site_active_failure_channels": {
            site["scenario"]: site["active_failure_channels"] for site in sites
        },
        "per_site_channel_values": {
            site["scenario"]: {
                "service_fraction": site["service_fraction"],
                "service_gap": site["service_gap"],
                "reserve_crossing": site["reserve_crossing"],
                "shortfall_ratio": site["shortfall_ratio"],
                "atmosphere_crossing": site["atmosphere_crossing"],
                "thermal_crossing": site["thermal_crossing"],
                "maintenance_crossing": site["maintenance_crossing"],
                "active_failure_channel_count": site["active_failure_channel_count"],
                "coincident_ledger_crossings": site["coincident_ledger_crossings"],
            }
            for site in sites
        },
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
        metadata["n_sites_with_missing_channels"] = aggregate["n_sites_with_missing_channels"]
        metadata["missing_channel_site_counts"] = aggregate["missing_channel_site_counts"]
    uncertainty_sites = [site for site in sites if site.get("channel_uncertainty")]
    if uncertainty_sites:
        metadata["per_site_channel_uncertainty"] = {
            site["scenario"]: site["channel_uncertainty"] for site in uncertainty_sites}
    return publish_bundle(
        output,
        kind="dimensionless_habitat_multichannel_stress",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
