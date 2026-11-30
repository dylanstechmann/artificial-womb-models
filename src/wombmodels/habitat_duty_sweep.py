"""Bounded synthetic habitat station duty-cycle sweep bookkeeping.

This module consumes one explicit-path JSON document matching
``synthetic-habitat-support-interface-input/1`` through the same reader and
validator used by the habitat interface and multi-channel stress modules. It
reuses the existing stress-matrix site math and applies an internal,
dimensionless grid of declared duty fractions and shared-station contention
multipliers, producing only clamped dimensionless bookkeeping values.

It imports no habitat code, discovers no sibling repository, converts no units,
defines no measured duty cycle, schedule, capacity or biological quantity, and
emits no readiness, safety, reliability, gestational or clinical score.
"""
from __future__ import annotations

import math
from pathlib import Path

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, sha256
from .exchange import NOTICE
from .habitat_interface import (
    INPUT_SCHEMA,
    SOURCE_SCHEMA,
    SUPPORT_FIELDS,
    _read_interface,
    _validate,
)
from .habitat_stress import (
    LEDGER_CHANNELS,
    STATION_MULTIPLIER_LABEL,
    STRESS_BOUNDARIES,
    STRESS_LIMITS,
    _clamp_unit,
    _site_stress,
)

RESULT_KIND = "dimensionless_habitat_duty_cycle_sweep"
DUTY_FRACTIONS = (0.25, 0.5, 0.75, 1.0)
CONTENTION_MULTIPLIERS = (1, 2, 4)

DUTY_CSV_COLUMNS = (
    "scenario",
    "duty_fraction",
    "contention_multiplier",
    "declared_service_fraction",
    "duty_service_fraction",
    "duty_service_gap",
    "scaled_service_gap",
    "effective_service_fraction",
    "declared_shortfall_ratio",
    "duty_shortfall_ratio",
    "scaled_shortfall_ratio",
    "service_gap_saturated",
    "shortfall_ratio_saturated",
    "support_state",
    "active_failure_channel_count",
    "coincident_ledger_crossings",
)

DUTY_BOUNDARIES = (
    *STRESS_BOUNDARIES,
    "Duty fractions and contention multipliers are internal dimensionless sweep "
    "parameters; they are not measured station duty cycles, schedules, queueing "
    "models, physical capacities or reliability data.",
)

DUTY_LIMITS = (
    *STRESS_LIMITS,
    "The duty sweep rescales declared dimensionless service_fraction and "
    "shortfall_ratio arithmetic only; it defines no atmosphere, thermal, "
    "maintenance, water, food, power or occupancy setpoint, and no biological "
    "calibration or interpretation is produced.",
)

DUTY_FORMULAS = {
    "duty_service_fraction": "clamp(service_fraction * duty_fraction, 0.0, 1.0)",
    "duty_service_gap": "1.0 - duty_service_fraction",
    "scaled_service_gap": "clamp(duty_service_gap * contention_multiplier, 0.0, 1.0)",
    "effective_service_fraction": "clamp(1.0 - scaled_service_gap, 0.0, 1.0)",
    "duty_shortfall_ratio": "clamp(shortfall_ratio * duty_fraction, 0.0, 1.0)",
    "scaled_shortfall_ratio": "clamp(duty_shortfall_ratio * contention_multiplier, 0.0, 1.0)",
}


def _duty_cell(site_stress: dict, duty_fraction: float, multiplier: int) -> dict:
    duty_service = _clamp_unit(site_stress["service_fraction"] * duty_fraction)
    duty_gap = _clamp_unit(1.0 - duty_service)
    duty_shortfall = _clamp_unit(site_stress["shortfall_ratio"] * duty_fraction)
    raw_gap = duty_gap * multiplier
    scaled_gap = _clamp_unit(raw_gap)
    raw_shortfall = duty_shortfall * multiplier
    return {
        "duty_fraction": duty_fraction,
        "contention_multiplier": float(multiplier),
        "duty_service_fraction": duty_service,
        "duty_service_gap": duty_gap,
        "scaled_service_gap": scaled_gap,
        "effective_service_fraction": _clamp_unit(1.0 - scaled_gap),
        "duty_shortfall_ratio": duty_shortfall,
        "scaled_shortfall_ratio": _clamp_unit(raw_shortfall),
        "service_gap_saturated": raw_gap > 1.0,
        "shortfall_ratio_saturated": raw_shortfall > 1.0,
    }


def _extract_scope_note(document: dict) -> str | None:
    scope = document.get("scope")
    if isinstance(scope, dict) and isinstance(scope.get("note"), str):
        return scope["note"]
    return None


def _site_duty_grid(site: dict) -> dict:
    stress = _site_stress(site)
    cells = [
        _duty_cell(stress, duty_fraction, multiplier)
        for duty_fraction in DUTY_FRACTIONS
        for multiplier in CONTENTION_MULTIPLIERS
    ]
    grid = {
        "scenario": site["scenario"],
        "declared_service_fraction": stress["service_fraction"],
        "declared_service_gap": stress["service_gap"],
        "declared_shortfall_ratio": stress["shortfall_ratio"],
        "support_state": stress["support_state"],
        "active_failure_channel_count": stress["active_failure_channel_count"],
        "coincident_ledger_crossings": stress["coincident_ledger_crossings"],
        "cells": cells,
    }
    if stress.get("missing_channels"):
        grid["missing_channels"] = stress["missing_channels"]
    if stress.get("channel_uncertainty"):
        grid["channel_uncertainty"] = stress["channel_uncertainty"]
    return grid


def _subset_summary(cells: list[dict]) -> dict:
    effective = [cell["effective_service_fraction"] for cell in cells]
    return {
        "n_cells": len(cells),
        "mean_effective_service_fraction": math.fsum(effective) / len(effective),
        "min_effective_service_fraction": min(effective),
        "max_effective_service_fraction": max(effective),
        "max_scaled_service_gap": max(cell["scaled_service_gap"] for cell in cells),
        "max_scaled_shortfall_ratio": max(cell["scaled_shortfall_ratio"] for cell in cells),
        "n_cells_service_gap_saturated": sum(
            1 for cell in cells if cell["service_gap_saturated"]),
        "n_cells_shortfall_saturated": sum(
            1 for cell in cells if cell["shortfall_ratio_saturated"]),
    }


def _aggregate(sites: list[dict]) -> dict:
    all_cells = [cell for site in sites for cell in site["cells"]]
    aggregate = _subset_summary(all_cells)
    aggregate["n_sites"] = len(sites)
    aggregate["cells_per_site"] = len(sites[0]["cells"]) if sites else 0
    aggregate["total_cells"] = len(all_cells)
    aggregate["by_duty_fraction"] = {
        str(duty_fraction): _subset_summary(
            [cell for cell in all_cells if cell["duty_fraction"] == duty_fraction])
        for duty_fraction in DUTY_FRACTIONS
    }
    aggregate["by_contention_multiplier"] = {
        str(float(multiplier)): _subset_summary(
            [cell for cell in all_cells if cell["contention_multiplier"] == float(multiplier)])
        for multiplier in CONTENTION_MULTIPLIERS
    }
    return aggregate


def _report(validated: dict, document: dict, raw: bytes) -> dict:
    sites = [_site_duty_grid(site) for site in validated["sites"]]
    return {
        "schema_version": 1,
        "notice": NOTICE,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "bookkeeping_scope": STATION_MULTIPLIER_LABEL,
        "readiness_or_safety_score_emitted": False,
        "interface_contract": (
            "synthetic site-comparison-style duty-cycle sweep; declared "
            "dimensionless fields and internal dimensionless grid only"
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
        "ledger_channels": list(LEDGER_CHANNELS),
        "duty_fractions": list(DUTY_FRACTIONS),
        "contention_multipliers": [float(multiplier) for multiplier in CONTENTION_MULTIPLIERS],
        "cells_per_site": len(DUTY_FRACTIONS) * len(CONTENTION_MULTIPLIERS),
        "sweep_contract": {
            "bookkeeping_scope": STATION_MULTIPLIER_LABEL,
            "not_gestational_or_clinical": True,
            "not_a_physical_capacity_or_safety_model": True,
            "not_a_measured_duty_cycle": True,
            "formulas": dict(DUTY_FORMULAS),
        },
        "sites": sites,
        "aggregate": _aggregate(sites),
        "boundaries": list(DUTY_BOUNDARIES),
        "limits": list(DUTY_LIMITS),
    }


def _cell_rows(sites: list[dict]) -> list[dict]:
    rows = []
    for site in sites:
        for cell in site["cells"]:
            rows.append({
                "scenario": site["scenario"],
                "duty_fraction": cell["duty_fraction"],
                "contention_multiplier": cell["contention_multiplier"],
                "declared_service_fraction": site["declared_service_fraction"],
                "duty_service_fraction": cell["duty_service_fraction"],
                "duty_service_gap": cell["duty_service_gap"],
                "scaled_service_gap": cell["scaled_service_gap"],
                "effective_service_fraction": cell["effective_service_fraction"],
                "declared_shortfall_ratio": site["declared_shortfall_ratio"],
                "duty_shortfall_ratio": cell["duty_shortfall_ratio"],
                "scaled_shortfall_ratio": cell["scaled_shortfall_ratio"],
                "service_gap_saturated": cell["service_gap_saturated"],
                "shortfall_ratio_saturated": cell["shortfall_ratio_saturated"],
                "support_state": site["support_state"],
                "active_failure_channel_count": site["active_failure_channel_count"],
                "coincident_ledger_crossings": site["coincident_ledger_crossings"],
            })
    return rows


def _render_report(report: dict) -> bytes:
    sites = report["sites"]
    aggregate = report["aggregate"]
    lines = [
        "# Synthetic habitat station duty-cycle sweep",
        "",
        NOTICE,
        "",
        "Bookkeeping scope: `dimensionless_bookkeeping_only`. Declared service "
        "fractions and shortfall ratios are rescaled over an internal duty-fraction "
        "and contention-multiplier grid; no readiness, safety or clinical score is computed.",
        "",
        "## Per-site duty-cycle grid",
        "",
        "| Scenario | Duty fraction | Multiplier | Duty service fraction | Scaled service gap | Effective service fraction | Scaled shortfall ratio |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for site in sites:
        for cell in site["cells"]:
            lines.append(
                f"| {site['scenario']} | {cell['duty_fraction']} | "
                f"{cell['contention_multiplier']} | {cell['duty_service_fraction']} | "
                f"{cell['scaled_service_gap']} | {cell['effective_service_fraction']} | "
                f"{cell['scaled_shortfall_ratio']} |"
            )
    lines.extend([
        "",
        "## Aggregate",
        "",
        f"- n_sites: {aggregate['n_sites']}",
        f"- cells_per_site: {aggregate['cells_per_site']}",
        f"- total_cells: {aggregate['total_cells']}",
        f"- mean_effective_service_fraction: {aggregate['mean_effective_service_fraction']}",
        f"- min_effective_service_fraction: {aggregate['min_effective_service_fraction']}",
        f"- max_effective_service_fraction: {aggregate['max_effective_service_fraction']}",
        f"- max_scaled_service_gap: {aggregate['max_scaled_service_gap']}",
        f"- max_scaled_shortfall_ratio: {aggregate['max_scaled_shortfall_ratio']}",
        f"- n_cells_service_gap_saturated: {aggregate['n_cells_service_gap_saturated']}",
        f"- n_cells_shortfall_saturated: {aggregate['n_cells_shortfall_saturated']}",
        "",
        "### By duty fraction",
        "",
    ])
    for duty_fraction, summary in aggregate["by_duty_fraction"].items():
        lines.append(
            f"- duty_fraction {duty_fraction}: mean_effective_service_fraction="
            f"{summary['mean_effective_service_fraction']}, max_scaled_service_gap="
            f"{summary['max_scaled_service_gap']}")
    lines.extend(["", "### By contention multiplier", ""])
    for multiplier, summary in aggregate["by_contention_multiplier"].items():
        lines.append(
            f"- multiplier {multiplier}: mean_effective_service_fraction="
            f"{summary['mean_effective_service_fraction']}, max_scaled_service_gap="
            f"{summary['max_scaled_service_gap']}")
    lines.extend(["", "## Boundaries", ""])
    lines.extend(f"- {item}" for item in report["boundaries"])
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in report["limits"])
    return ("\n".join(lines) + "\n").encode("utf-8")


def habitat_duty_sweep(input_path: Path, output: Path) -> dict:
    """Publish a bounded synthetic habitat duty-cycle sweep bundle from one JSON file."""
    document, raw = _read_interface(input_path)
    validated = _validate(document)
    for site in validated["sites"]:
        blocked = [name for name in ("service_fraction", "shortfall_ratio")
                   if site[name] is None]
        if blocked:
            raise InputError(
                f"habitat-duty-sweep cannot rescale missing channels for "
                f"{site['scenario']}: {', '.join(blocked)}; missing channel inputs "
                "are never imputed")
    report = _report(validated, document, raw)
    sites = report["sites"]
    files = {
        "input_interface.json": raw,
        "duty_sweep_summary.json": json_bytes(report),
        "duty_sweep_cells.csv": csv_bytes(list(DUTY_CSV_COLUMNS), _cell_rows(sites)),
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
            "cells_per_site": report["cells_per_site"],
            "total_cells": len(sites) * report["cells_per_site"],
            "duty_fractions": list(DUTY_FRACTIONS),
            "contention_multipliers": [float(multiplier) for multiplier in CONTENTION_MULTIPLIERS],
            "source_schema": SOURCE_SCHEMA,
            "preserved_support_channels": list(SUPPORT_FIELDS),
            "per_site_declared_channels": {
                site["scenario"]: {
                    "service_fraction": site["declared_service_fraction"],
                    "service_gap": site["declared_service_gap"],
                    "shortfall_ratio": site["declared_shortfall_ratio"],
                    "support_state": site["support_state"],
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
    uncertainty_sites = [site for site in sites if site.get("channel_uncertainty")]
    if uncertainty_sites:
        metadata["per_site_channel_uncertainty"] = {
            site["scenario"]: site["channel_uncertainty"] for site in uncertainty_sites}
    return publish_bundle(
        output,
        kind=RESULT_KIND,
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
