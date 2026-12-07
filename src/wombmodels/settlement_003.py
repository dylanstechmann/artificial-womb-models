"""Synthetic settlement-003 operations & longevity contribution emitter.

AI-assisted personal hobby and learning module. It consumes the vendored
``settlement-operations-scenario/1`` contract (``examples/settlement-003/scenario.json``)
together with the vendored ``wombmodels.settlement_operations`` validator and emits
the canonical ``operations-contribution/1`` document for ``artificial-womb-models``
(zone ``neonatal-support-research``).

Boundaries:
- Strictly dimensionless in-silico mathematical modeling and offline
  evidence-bookkeeping only.
- No sibling repository is imported or discovered at runtime.
- All weekly task hours and longevity links are synthetic, illustrative declared
  assumptions. ``capabilities`` is explicitly empty (``[]``).
- ``BG-001..015`` remain UNRESOLVED, ``sustainability`` remains ``not_assessed``,
  and ``deep-space-ship`` remains ``exploratory_deferred``.
- No clinical, neonatal, medical-device, therapeutic, physiological, biological,
  wet-lab protocol, habitation, or life-support readiness is claimed.
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

from .artifacts import InputError
from .settlement import (
    REPO_NAME,
    ZONE_ID,
    _validate_file_destination,
    _write_exclusive_file,
)
from .settlement_operations import (
    CONTRIBUTION_SCHEMA,
    OperationsError,
    canonical_json_bytes,
    canonicalize_contribution,
    load_scenario as _load_ops_scenario,
    sha256_bytes,
    validate_contribution,
)

CREWED_RESEARCH_SITE_IDS: tuple[str, ...] = (
    "earth-subsurface",
    "earth-underwater",
    "mars-subsurface",
    "moon-subsurface",
    "orbital-station",
    "sky-island",
)

GENERATED_BY_COMMAND = (
    "PYTHONPATH=src python3 -B -m wombmodels emit-settlement-003 "
    "--scenario examples/settlement-003/scenario.json "
    "--out examples/settlement-003/operations-contribution.json"
)

CONTRIBUTION_DISCLAIMER = (
    "AI-assisted personal hobby and learning operations contribution for "
    "artificial-womb-models (zone neonatal-support-research). Strictly "
    "dimensionless in-silico mathematical modeling and evidence-bookkeeping "
    "only. All weekly task hours and longevity links are synthetic and "
    "illustrative declared assumptions. BG-001..015 remain UNRESOLVED, "
    "sustainability remains not_assessed, and deep-space-ship remains "
    "exploratory_deferred. No clinical, neonatal, medical-device, "
    "therapeutic, physiological, biological, wet-lab protocol, habitation, "
    "or life-support readiness is claimed."
)

LONGEVITY_NOTE = (
    "artificial-womb-models provides dimensionless in-silico mathematical "
    "modeling and offline evidence-bookkeeping only. Longevity links to "
    "altered_intercellular_communication under organ_replacement_or_perfusion "
    "reflect abstract extracellular/perfusate transport, boundary-exchange, "
    "and internal-delivery observability equations in software fixtures "
    "rather than biological assays, clinical protocols, or lifespan "
    "interventions; no clinical, therapeutic, neonatal, medical-device, or "
    "biological readiness is claimed."
)

GATES: tuple[str, ...] = (
    "BG-001..015 remain UNRESOLVED (human authority required; constructionBlocked=true, nonHabitable=true).",
    "Sustainability remains not_assessed across all 9 settlement-003 sites.",
    "Integrated deep-space-ship remains exploratory_deferred pending the five physical ledgers recorded in examples/spaceship-concept-boundary.json.",
    "Strictly dimensionless in-silico mathematical modeling and evidence-bookkeeping only: complete human ectogenesis, surrogacy replacement, reduced congenital defects, physiological calibration, and clinical, neonatal, medical-device, or biological readiness remain unassessed/undemonstrated.",
    "All weekly task hours (S0_software_only simulation sweeps and S3_crew_judgement_only parameter-boundary/assumption audits) are synthetic illustrative declared assumptions; no staffing schedule, hardware control, wet-lab protocol, biological safety score, or readiness percentage is emitted.",
    "Reduced-gravity (0.165 g Moon, 0.38 g Mars) and microgravity (0.0 g orbital-station) fluid dynamics remain unmodeled; uncrewed satellite-platform and terrestrial farm site earth-surface-rural-florida carry no neonatal-support-research tasks.",
    "Owner review and approval of synthetic settlement-003 operations contribution for artificial-womb-models pending (AI-assisted personal hobby and learning prototype).",
)

DEPENDENCIES: tuple[dict[str, str], ...] = (
    {
        "on_repo": "habitat-resource-sandbox",
        "reason": (
            "Producer of the vendored settlement-operations-scenario/1 contract, "
            "settlement_operations.py validator, and crew capacity assumptions "
            "across crewed research sites."
        ),
    },
    {
        "on_repo": "open-perfusion-rig",
        "reason": (
            "Link-only hardware perfusion context in the bio-lab zone; no "
            "firmware, hardware specification, physiological setpoint, or "
            "device control is imported or modeled here."
        ),
    },
    {
        "on_repo": "organoid-oxygen-lab",
        "reason": (
            "Bio-lab diffusion-reaction oxygen transport modeling counterpart "
            "for comparative non-clinical transport equations."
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
)


def load_operations_scenario(path: Path) -> tuple[dict, str]:
    """Read, symlink-check, strictly validate, and digest settlement-003 scenario JSON."""
    candidate = Path(path)
    try:
        info = os.lstat(candidate)
    except OSError as exc:
        raise InputError(f"Settlement-003 scenario is not readable: {candidate}") from exc
    if stat.S_ISLNK(info.st_mode):
        raise InputError("Settlement-003 scenario must be a regular file, not a symlink")
    if not stat.S_ISREG(info.st_mode):
        raise InputError("Settlement-003 scenario must be a regular file")
    try:
        return _load_ops_scenario(candidate)
    except (OperationsError, OSError) as exc:
        raise InputError(str(exc)) from exc


def build_settlement_003(
    scenario_path: Path,
    *,
    repo_root: Path | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> tuple[dict, str]:
    """Build and validate the canonical ``operations-contribution/1`` object."""
    scenario, scenario_sha256 = load_operations_scenario(scenario_path)
    declared_sites = {site["site_id"] for site in scenario["sites"]}
    missing_sites = [sid for sid in CREWED_RESEARCH_SITE_IDS if sid not in declared_sites]
    if missing_sites:
        raise InputError(
            "Settlement-003 scenario missing expected crewed research sites: "
            + ", ".join(missing_sites)
        )

    tasks = [
        {
            "task_id": f"{REPO_NAME}:perfusion-exchange-twin-sweeps",
            "title": "Dimensionless in-silico perfusion and exchange twin simulation sweeps",
            "zone_id": ZONE_ID,
            "site_ids": list(CREWED_RESEARCH_SITE_IDS),
            "required_skills": ["data_review_evidence"],
            "safety_class": "S0_software_only",
            "hours_per_week": "2",
            "status": "declared_assumption",
            "source_ref": "src/wombmodels/whole_path_twin.py",
            "longevity_hallmarks": ["altered_intercellular_communication"],
        },
        {
            "task_id": f"{REPO_NAME}:parameter-boundary-assumption-audit",
            "title": "Dimensionless parameter-boundary, identifiability, and assumption audit",
            "zone_id": ZONE_ID,
            "site_ids": list(CREWED_RESEARCH_SITE_IDS),
            "required_skills": ["data_review_evidence"],
            "safety_class": "S3_crew_judgement_only",
            "hours_per_week": "1",
            "status": "declared_assumption",
            "source_ref": "THEORETICAL_MODELS.md",
            "longevity_hallmarks": ["altered_intercellular_communication"],
        },
    ]

    longevity_links = [
        {
            "link_id": f"{REPO_NAME}:dimensionless-perfusate-boundary-exchange",
            "hallmarks": ["altered_intercellular_communication"],
            "approach": "organ_replacement_or_perfusion",
            "evidence_level": "in_silico_model",
            "description": (
                "Dimensionless in-silico two-compartment mathematical modeling "
                "of extracellular/perfusate transport and boundary-to-core "
                "exchange equations using abstract accounting stocks only; "
                "explores exchange-rate transfer and structural identifiability "
                "limits with no clinical, therapeutic, aging-intervention, "
                "physiological-calibration, or neonatal hardware claim."
            ),
            "source_ref": "src/wombmodels/developmental_models.py",
        },
        {
            "link_id": f"{REPO_NAME}:dimensionless-spatial-delivery-observability",
            "hallmarks": ["altered_intercellular_communication"],
            "approach": "organ_replacement_or_perfusion",
            "evidence_level": "in_silico_model",
            "description": (
                "Dimensionless in-silico compartment-chain boundary-exchange "
                "and observability counterexamples testing when boundary-only "
                "perfusate readouts cannot distinguish served from unserved "
                "abstract internal compartments; strictly abstract mathematical "
                "modeling with no clinical, therapeutic, or neonatal hardware "
                "claim."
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
        contribution, scenario, scenario_sha256, repo_root=repo_root
    ):
        raise InputError("Built invalid settlement-003 contribution: " + "; ".join(errors))
    return contribution, scenario_sha256


def emit_settlement_003(
    scenario_path: Path,
    out_path: Path,
    *,
    repo_root: Path | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> dict:
    """Build, validate, and exclusively write canonical ``operations-contribution/1`` JSON."""
    target = _validate_file_destination(out_path)
    contribution, scenario_sha256 = build_settlement_003(
        scenario_path,
        repo_root=repo_root,
        generated_by=generated_by,
    )
    payload = canonical_json_bytes(contribution)
    digest = sha256_bytes(payload)
    _write_exclusive_file(target, payload)
    return {
        "schema": contribution["schema"],
        "scenario_id": contribution["scenario_id"],
        "scenario_sha256": scenario_sha256,
        "repo": contribution["repo"],
        "zone_id": contribution["zone_id"],
        "tasks_count": len(contribution["tasks"]),
        "capabilities_count": len(contribution["capabilities"]),
        "longevity_links_count": len(contribution["longevity_links"]),
        "contribution_out": str(out_path),
        "contribution_sha256": digest,
        "contribution_bytes": len(payload),
    }
