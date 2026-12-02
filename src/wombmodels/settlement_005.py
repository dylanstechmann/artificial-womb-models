"""Synthetic settlement-005 operations & longevity contribution emitter.

AI-assisted personal hobby and learning module. It consumes the vendored
``settlement-operations-scenario/3`` contract (``examples/settlement-005/scenario.json``)
together with the vendored ``wombmodels.settlement_005_contract`` validator and emits
the canonical ``operations-contribution/3`` document for ``artificial-womb-models``
(zone ``neonatal-support-research``).

Boundaries:
- Strictly dimensionless in-silico mathematical modeling and offline
  evidence-bookkeeping only; runtime is never equated with gestational time.
- No sibling repository is imported or discovered at runtime.
- All weekly task hours and longevity links are synthetic, illustrative declared
  assumptions. ``capabilities`` is explicitly empty (``[]``).
- ``deep-space-ship`` remains in ``comparative_transit_ledger`` bookkeeping via
  frozen 5/5 synthetic physical ledgers in
  ``habitat-resource-sandbox/examples/settlement-004/deep-space-ship-ledgers-v2.json``
  against ``habitat-resource-sandbox/examples/spaceship-concept-boundary.json``,
  with ``physical_flight_ready=false`` and ``habitability_assessed=false``.
- Adds an ``S0_software_only`` task backed by existing pure-stdlib modules
  (``src/wombmodels/multi_unit_contention.py`` and
  ``src/wombmodels/sensor_failover.py``) for dimensionless microgravity
  multi-unit shared-reservoir contention and sensor-failover observability
  sweeps across ``orbital-station`` and ``deep-space-ship`` (``1`` h/wk per
  site, ``required_skills: ["data_review_evidence"]``,
  ``longevity_hallmarks: []``).
- Both longevity links remain strictly on ``altered_intercellular_communication``
  under ``approach: "organ_replacement_or_perfusion"`` with
  ``evidence_level: "in_silico_model"``,
  ``evidence_depth: "in_silico_or_synthetic_only"``, and
  ``owner_review_status: "not_applicable_synthetic_or_curriculum"``.
  Developmental and acute-cannulation candidate observation files
  (``config/observations/eixarch_2026_ep09_20_il6_candidate.json`` and
  ``config/observations/holm_2017_term_amino_acid_concentrations_candidate.json``)
  are explicitly excluded from aging-hallmark claims
  (``chronic_inflammation`` / ``deregulated_nutrient_sensing``).
- Live dependencies link strictly to active ``settlement-005`` repositories
  (``bioprinting-workbench``, ``habitat-resource-sandbox``, ``regen-workbench``,
  ``uniStemCourseSimulators``), removing retired ``settlement-004`` repositories
  (``open-perfusion-rig``, ``organoid-oxygen-lab``).
- ``BG-001..015`` remain UNRESOLVED, ``sustainability`` remains ``not_assessed``,
  ``physical_flight_ready`` remains ``false``, and ``habitability_assessed``
  remains ``false``.
- No clinical, neonatal, IVF, medical-device, therapeutic, physiological,
  biological, wet-lab protocol, flight, habitation, or life-support readiness
  is claimed.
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
from .settlement_005_contract import (
    CONTRIBUTION_SCHEMA,
    OperationsError,
    canonical_json_bytes,
    canonicalize_contribution,
    load_scenario as _load_ops_scenario,
    sha256_bytes,
    validate_contribution,
)

ENCLOSED_HABITAT_SITE_IDS: tuple[str, ...] = (
    "earth-subsurface",
    "earth-underwater",
    "mars-subsurface",
    "moon-subsurface",
    "orbital-station",
    "sky-island",
)

MICROGRAVITY_CREWED_SITE_IDS: tuple[str, ...] = (
    "deep-space-ship",
    "orbital-station",
)

TARGET_SITE_IDS: tuple[str, ...] = tuple(
    sorted((*ENCLOSED_HABITAT_SITE_IDS, "deep-space-ship"))
)

GENERATED_BY_COMMAND = (
    "PYTHONPATH=src python3 -B -m wombmodels emit-settlement-005 "
    "--scenario examples/settlement-005/scenario.json "
    "--out examples/settlement-005/operations-contribution.json"
)

CONTRIBUTION_DISCLAIMER = (
    "AI-assisted personal hobby and learning operations contribution for "
    "artificial-womb-models (settlement-005, 14-repo active portfolio, zone "
    "neonatal-support-research). Strictly dimensionless in-silico mathematical "
    "modeling and offline evidence-bookkeeping only; runtime is never equated "
    "with gestational time. All weekly task hours—including deep-space-ship "
    "comparative zero-g buoyancy-free boundary-exchange assumption comparisons "
    "and orbital-station/deep-space-ship dimensionless multi-unit contention "
    "and sensor-failover observability sweeps—and longevity links "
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
    "Sustainability remains not_assessed across all 9 settlement-005 sites.",
    "deep-space-ship remains in comparative_transit_ledger bookkeeping via frozen 5/5 synthetic physical ledgers in habitat-resource-sandbox/examples/settlement-004/deep-space-ship-ledgers-v2.json against habitat-resource-sandbox/examples/spaceship-concept-boundary.json, with physical_flight_ready=false and habitability_assessed=false; neonatal-support-research tasks on deep-space-ship compare zero-g buoyancy-free boundary-exchange, shared-reservoir contention, and sensor-failover observability assumptions purely dimensionlessly.",
    "Strictly dimensionless in-silico mathematical modeling and evidence-bookkeeping only: runtime is never equated with gestational time; complete human ectogenesis, surrogacy replacement, reduced congenital defects, physiological calibration, and clinical, neonatal, IVF, medical-device, or biological readiness remain unassessed/undemonstrated.",
    "All longevity links remain strictly on altered_intercellular_communication and are graded evidence_depth=in_silico_or_synthetic_only, evidence_level=in_silico_model, and owner_review_status=not_applicable_synthetic_or_curriculum; developmental/acute-cannulation candidate files (config/observations/eixarch_2026_ep09_20_il6_candidate.json and config/observations/holm_2017_term_amino_acid_concentrations_candidate.json) are excluded from chronic_inflammation and deregulated_nutrient_sensing aging-hallmark claims, and no wet-lab assay, in-vivo validation, target engagement, or human lifespan evidence is claimed.",
    "All weekly task hours (S0_software_only twin sweeps, S0_software_only microgravity multi-unit contention & sensor-failover observability sweeps backed by src/wombmodels/multi_unit_contention.py and src/wombmodels/sensor_failover.py, and S3_crew_judgement_only parameter-boundary/assumption audits) are synthetic illustrative declared assumptions; no staffing schedule, hardware alarm qualification, hardware control, wet-lab protocol, biological safety score, flight clearance, or readiness percentage is emitted.",
    "Reduced-gravity (0.165 g Moon, 0.38 g Mars) and microgravity (0.0 g orbital-station and deep-space-ship) multiphase fluid dynamics remain unmodeled—microgravity inclusion is limited to dimensionless buoyancy-free boundary-exchange, shared-reservoir contention, and sensor-failover observability counterexamples; uncrewed satellite-platform and terrestrial farm site earth-surface-rural-florida carry no neonatal-support-research tasks.",
    "Live dependencies link strictly to active settlement-005 repositories (bioprinting-workbench, habitat-resource-sandbox, regen-workbench, uniStemCourseSimulators); pruned settlement-004 repositories are removed from live dependencies and remain read-only in scenario.retired_repos.",
    "Owner review and approval of synthetic settlement-005 operations contribution for artificial-womb-models pending (AI-assisted personal hobby and learning prototype).",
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
            "Producer of the vendored settlement-operations-scenario/3 "
            "contract, settlement_005_contract.py validator, frozen 5/5 "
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


def load_operations_scenario(path: Path) -> tuple[dict, str]:
    """Read, symlink-check, strictly validate, and digest settlement-005 scenario JSON."""
    candidate = Path(path)
    try:
        info = os.lstat(candidate)
    except OSError as exc:
        raise InputError(f"Settlement-005 scenario is not readable: {candidate}") from exc
    if stat.S_ISLNK(info.st_mode):
        raise InputError("Settlement-005 scenario must be a regular file, not a symlink")
    if not stat.S_ISREG(info.st_mode):
        raise InputError("Settlement-005 scenario must be a regular file")
    try:
        return _load_ops_scenario(candidate)
    except (OperationsError, OSError) as exc:
        raise InputError(str(exc)) from exc


def build_settlement_005(
    scenario_path: Path,
    *,
    repo_root: Path | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> tuple[dict, str]:
    """Build and validate the canonical ``operations-contribution/3`` object."""
    scenario, scenario_sha256 = load_operations_scenario(scenario_path)
    declared_sites = {site["site_id"] for site in scenario["sites"]}
    missing_sites = [sid for sid in TARGET_SITE_IDS if sid not in declared_sites]
    if missing_sites:
        raise InputError(
            "Settlement-005 scenario missing expected target sites: "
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
        raise InputError("Built invalid settlement-005 contribution: " + "; ".join(errors))
    return contribution, scenario_sha256


def emit_settlement_005(
    scenario_path: Path,
    out_path: Path,
    *,
    repo_root: Path | None = None,
    generated_by: str = GENERATED_BY_COMMAND,
) -> dict:
    """Build, validate, and exclusively write canonical ``operations-contribution/3`` JSON."""
    target = _validate_file_destination(out_path)
    contribution, scenario_sha256 = build_settlement_005(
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
        "dependencies_count": len(contribution["dependencies"]),
        "contribution_out": str(out_path),
        "contribution_sha256": digest,
        "contribution_bytes": len(payload),
    }
