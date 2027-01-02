"""Unified Machine-Checkable Requirements-to-Verification Traceability Matrix (RTM).

Authorized under Decision D29 (100% Python standard library; strictly read-only
over ``config/program/roadmap.json``, ``config/schematics/*.json``,
``measurement_ledger.py``, ``dimensional_measurement_ledger.py``,
``D29_BENCHMARK_SPECS`` in ``artifacts.py``, and Wave F / Wave G receipts).

Capabilities:
1. Audits alignment of ``config/engineering/rtm_v1.json`` against pinned
   ``config/program/roadmap.json`` (``R01-R14`` [+ private ``R15``], ``G0-G8``
   [+ private ``G9``], ``M12-M23``, ``D29``) with zero biological/clinical gate
   advancement (``biological_gates_advanced: 0``).
2. Enforces the strict 3-tier verification split:
   - ``software_verified``
   - ``benchtop_mcl_testable_open``
   - ``biological_clinical_open_requires_wetlab``
   Rejects any claim that software or non-biological bench tests close
   biological/clinical gates (``G2-G6``, ``G8``).
3. Verifies every mapped repository file exists as a regular non-symlink file
   inside ``repo_root``, every mapped bundle kind exists in
   ``D29_BENCHMARK_SPECS`` / ``KNOWN_BUNDLE_KINDS``, and Wave F/G tracked
   receipts match actual disk SHA-256 digests.
4. Programmatically detects schematic-vs-observability drift across
   ``ectogenesis_platform_v1.json``, ``early_exchange_system_v2.json``, and
   ``whole_interval_system_v3.json``—specifically flagging lumped
   ``inline_sensors`` / ``sensors`` nodes against ``T38``/``3B``/``3C`` rank-2
   deficiency (``EXPECTED_FIM_RANKS["bulk_only"] == 2 < 4``)—while verifying
   zero ``research``-lane-to-``controller`` leakage edges.
5. Consolidates unpriced channels across ``T24/T25``, ``T32-T35``, ``T38-T39``,
   and Module ``3B``/``3C`` (including ``arterial_pressure_mmHg`` dual-role
   phase scoping and Module ``3B`` sigmas/CRLBs), enforcing
   ``all_prices_null: true``, ``procurement_authorized: false``,
   ``clinical_setpoints: false``, ``biological_gates_advanced: 0``.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from .. import acquisition_spec as t24
from .. import dimensional_measurement_ledger as dml
from .. import measurement_ledger as ml
from .. import ovine_handoff_compatibility as t39
from .. import ovine_observability as t38
from ..artifacts import (
    D29_BENCHMARK_SPECS,
    MAX_JSON_BYTES,
    InputError,
    check_tracked_containment,
    decode_json,
    open_regular_nofollow_fd,
    read_bounded_regular_file,
    sha256,
)
from ..bundle_verification import KNOWN_BUNDLE_KINDS
from ..engineering import causal_state_estimation as cse
from ..engineering import closed_loop_ap_control as cl

VALID_VERIFICATION_TIERS: frozenset[str] = frozenset({
    "software_verified",
    "benchtop_mcl_testable_open",
    "biological_clinical_open_requires_wetlab",
})

BIOLOGICAL_OR_CLINICAL_GATE_IDS: frozenset[str] = frozenset({
    "G2",
    "G3",
    "G4",
    "G5",
    "G6",
    "G8",
})

RTM_VERIFICATION_CHECK_IDS: tuple[str, ...] = (
    "roadmap_alignment_and_zero_gate_advancement",
    "three_tier_verification_split_enforced",
    "mapped_artifacts_bundles_and_wave_fg_receipts_verified",
    "schematic_vs_observability_drift_detected_and_isolation_verified",
    "unpriced_channel_ledger_and_dual_role_contract_verified",
    "non_clinical_guardrails_and_tamper_resistance_enforced",
)

# Read-only dimensionless addendum channel catalog mirroring T32-T35 modules & measurement_ledger.py
_DIMENSIONLESS_ADDENDUM_CHANNELS: tuple[dict[str, object], ...] = (
    {
        "source_task": "T32",
        "ledger_domain": "dimensionless_addendum",
        "channel": "station_operational_state",
        "unit": "categorical_state",
        "channel_group": "shared_station_observability",
        "requirement": "required",
        "phase_scoping_status": "required_u10_station_attribution",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": True,
        "price": None,
        "rationale": "Separates shared-station outage from active-service queue contention (U10).",
    },
    {
        "source_task": "T32",
        "ledger_domain": "dimensionless_addendum",
        "channel": "station_active_unit",
        "unit": "unit_id",
        "channel_group": "shared_station_observability",
        "requirement": "required",
        "phase_scoping_status": "required_u10_station_attribution",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": True,
        "price": None,
        "rationale": "Identifies occupying unit during shared-station queueing (U10).",
    },
    {
        "source_task": "T32",
        "ledger_domain": "dimensionless_addendum",
        "channel": "station_unavailable_flag",
        "unit": "binary_flag",
        "channel_group": "shared_station_observability",
        "requirement": "proven_insufficient_alone",
        "phase_scoping_status": "proven_insufficient_alone",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": False,
        "price": None,
        "rationale": "Lumps active service with outage; cannot distinguish queue contention from failure.",
    },
    {
        "source_task": "T33",
        "ledger_domain": "dimensionless_addendum",
        "channel": "cue_level",
        "unit": "dimensionless",
        "channel_group": "stage_gated_cue_timing",
        "requirement": "required",
        "phase_scoping_status": "required_t18_failure_2_4a",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": True,
        "price": None,
        "rationale": "Time-resolved stage-gated cue trajectory separating heterochrony from total dose.",
    },
    {
        "source_task": "T33",
        "ledger_domain": "dimensionless_addendum",
        "channel": "lineage_maturation",
        "unit": "dimensionless",
        "channel_group": "independent_lineage_readout",
        "requirement": "required",
        "phase_scoping_status": "required_t18_failure_2_4a",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": True,
        "price": None,
        "rationale": "Independent tissue-use/lineage maturation readout separate from bulk progression.",
    },
    {
        "source_task": "T33",
        "ledger_domain": "dimensionless_addendum",
        "channel": "cumulative_cue_dose",
        "unit": "dimensionless",
        "channel_group": "stage_gated_cue_timing",
        "requirement": "proven_insufficient_alone",
        "phase_scoping_status": "proven_insufficient_alone",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": False,
        "price": None,
        "rationale": "Identical cumulative dose delivered off-stage fails to separate temporal heterochrony.",
    },
    {
        "source_task": "T34",
        "ledger_domain": "dimensionless_addendum",
        "channel": "signed_strain_anisotropy",
        "unit": "dimensionless",
        "channel_group": "biaxial_wall_mechanics",
        "requirement": "required",
        "phase_scoping_status": "required_t18_failure_4b",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": True,
        "price": None,
        "rationale": "Signed biaxial wall-strain anisotropy required to detect axis inversion.",
    },
    {
        "source_task": "T34",
        "ledger_domain": "dimensionless_addendum",
        "channel": "signed_axis_polarity",
        "unit": "dimensionless",
        "channel_group": "directional_axis_polarity",
        "requirement": "required",
        "phase_scoping_status": "required_t18_failure_4b",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": True,
        "price": None,
        "rationale": "Signed directional axis polarity separates normal from inverted patterning.",
    },
    {
        "source_task": "T34",
        "ledger_domain": "dimensionless_addendum",
        "channel": "abs_strain_anisotropy_only",
        "unit": "dimensionless",
        "channel_group": "biaxial_wall_mechanics",
        "requirement": "proven_insufficient_alone",
        "phase_scoping_status": "proven_insufficient_alone",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": False,
        "price": None,
        "rationale": "Magnitude-only strain anisotropy masks sign inversion.",
    },
    {
        "source_task": "T35",
        "ledger_domain": "dimensionless_addendum",
        "channel": "primary_maturation",
        "unit": "dimensionless",
        "channel_group": "branch_resolved_maturation",
        "requirement": "required",
        "phase_scoping_status": "required_t18_failure_3",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": True,
        "price": None,
        "rationale": "Branch-resolved primary maturation separates circulatory shunting.",
    },
    {
        "source_task": "T35",
        "ledger_domain": "dimensionless_addendum",
        "channel": "visceral_maturation",
        "unit": "dimensionless",
        "channel_group": "branch_resolved_maturation",
        "requirement": "required",
        "phase_scoping_status": "required_t18_failure_3",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": True,
        "price": None,
        "rationale": "Visceral branch readout detects hypoperfusion masked by bulk flow.",
    },
    {
        "source_task": "T35",
        "ledger_domain": "dimensionless_addendum",
        "channel": "edema_fraction",
        "unit": "dimensionless",
        "channel_group": "fluid_partition",
        "requirement": "required",
        "phase_scoping_status": "required_t18_failure_3",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": True,
        "price": None,
        "rationale": "Separates interstitial edema mass gain from tissue growth.",
    },
    {
        "source_task": "T35",
        "ledger_domain": "dimensionless_addendum",
        "channel": "apparent_mass_and_total_receipt_only",
        "unit": "dimensionless",
        "channel_group": "bulk_boundary",
        "requirement": "proven_insufficient_alone",
        "phase_scoping_status": "proven_insufficient_alone",
        "ovine_obs_sigma": None,
        "fim_regime_membership": "n/a_dimensionless",
        "module_3c_disagreement_channel": False,
        "calibration_required": False,
        "price": None,
        "rationale": "Apparent body mass and total receipt mask shunting and edema.",
    },
)


# ---------------------------------------------------------------------------
# 1. Fail-closed schema, price-null & guardrail validation
# ---------------------------------------------------------------------------


_PRICE_AUDIT_EXEMPT_KEYS: frozenset[str] = frozenset({
    "all_prices_null",
    "null_price_fields_checked",
    "tamper_price_rejected",
})


def assert_all_prices_null(payload: object, label: str = "rtm") -> int:
    """Recursively reject any non-null price/prices field; return count of checked null price fields."""
    count = 0
    if isinstance(payload, Mapping):
        for key, item in payload.items():
            lowered = str(key).lower()
            tokens = set(lowered.split("_"))
            if lowered not in _PRICE_AUDIT_EXEMPT_KEYS and ("price" in tokens or "prices" in tokens):
                if item is not None:
                    raise InputError(f"{label} contains non-null price field {key!r}: {item!r}")
                count += 1
            count += assert_all_prices_null(item, f"{label}.{key}")
    elif isinstance(payload, (list, tuple)):
        for idx, item in enumerate(payload):
            count += assert_all_prices_null(item, f"{label}[{idx}]")
    return count


def validate_rtm_schema_and_guardrails(rtm_cfg: Mapping[str, object]) -> dict[str, object]:
    """Fail-closed validation of ``rtm_v1.json`` schema, 3-tier enums, prices, and guardrails."""
    if not isinstance(rtm_cfg, Mapping):
        raise InputError("RTM configuration must be a JSON object")
    if type(rtm_cfg.get("schema_version")) is not int or rtm_cfg["schema_version"] != 1:
        raise InputError(f"RTM schema_version must be integer 1, got {rtm_cfg.get('schema_version')!r}")

    required_top = (
        "rtm_id",
        "guardrails",
        "verification_tiers",
        "schematics_audit_contract",
        "wave_fg_receipts",
        "gates",
        "requirements",
        "milestones",
        "functional_allocations",
        "open_benchtop_test_queue",
    )
    for key in required_top:
        if key not in rtm_cfg:
            raise InputError(f"RTM configuration missing required top-level key: {key!r}")

    gr = rtm_cfg["guardrails"]
    if not isinstance(gr, Mapping):
        raise InputError("RTM guardrails must be a JSON object")
    expected_guardrails = {
        "all_prices_null": True,
        "procurement_authorized": False,
        "clinical_setpoints": False,
        "protocol_instruction": False,
        "cross_species_pooling": False,
        "biological_gates_advanced": 0,
        "biological_validation_claim": False,
        "simulation_only": True,
    }
    for gk, gv in expected_guardrails.items():
        if type(gr.get(gk)) is not type(gv) or gr.get(gk) != gv:
            raise InputError(f"RTM guardrail violation: {gk} must be {gv!r}, got {gr.get(gk)!r}")

    tiers = rtm_cfg["verification_tiers"]
    if not isinstance(tiers, Mapping) or set(tiers.keys()) != VALID_VERIFICATION_TIERS:
        raise InputError(
            f"RTM verification_tiers must exactly match {sorted(VALID_VERIFICATION_TIERS)}"
        )

    null_price_fields_checked = assert_all_prices_null(rtm_cfg, "rtm_v1")

    for section in ("gates", "requirements", "milestones", "functional_allocations"):
        rows = rtm_cfg[section]
        if not isinstance(rows, list) or not rows:
            raise InputError(f"RTM {section} must be a non-empty list")
        seen_ids: set[str] = set()
        for row in rows:
            if not isinstance(row, Mapping):
                raise InputError(f"RTM {section} item must be an object")
            rid = row.get("id")
            if not isinstance(rid, str) or not rid:
                raise InputError(f"RTM {section} item missing string id")
            if rid in seen_ids:
                raise InputError(f"Duplicate id {rid!r} in RTM {section}")
            seen_ids.add(rid)
            tier = row.get("verification_tier")
            if tier not in VALID_VERIFICATION_TIERS:
                raise InputError(f"Invalid verification_tier {tier!r} on {section} {rid!r}")

    queue = rtm_cfg["open_benchtop_test_queue"]
    if not isinstance(queue, list) or not queue:
        raise InputError("RTM open_benchtop_test_queue must be a non-empty list")
    queue_ids: set[str] = set()
    for item in queue:
        if not isinstance(item, Mapping):
            raise InputError("open_benchtop_test_queue entry must be an object")
        tid = item.get("test_id")
        if not isinstance(tid, str) or not tid or tid in queue_ids:
            raise InputError(f"Invalid or duplicate benchtop test_id: {tid!r}")
        queue_ids.add(tid)
        if item.get("verification_tier") != "benchtop_mcl_testable_open":
            raise InputError(f"Benchtop queue test {tid!r} must use tier 'benchtop_mcl_testable_open'")
        for flag in ("biological_measurements", "clinical_setpoints", "procurement_authorized"):
            if item.get(flag) is not False:
                raise InputError(f"Benchtop queue test {tid!r} must set {flag} to literal false")

    return {
        "schema_valid": True,
        "null_price_fields_checked": null_price_fields_checked,
        "benchtop_queue_ids": sorted(queue_ids),
    }


# ---------------------------------------------------------------------------
# 2. Roadmap alignment & strict 3-tier verification split enforcement
# ---------------------------------------------------------------------------


def audit_roadmap_alignment(
    rtm_cfg: Mapping[str, object],
    roadmap_cfg: Mapping[str, object],
) -> dict[str, object]:
    """Cross-check RTM entries strictly read-only against pinned ``config/program/roadmap.json``."""
    rm_reqs = {str(r["id"]): r for r in roadmap_cfg.get("requirements", [])}
    rm_gates = {str(g["id"]): g for g in roadmap_cfg.get("gates", [])}
    rm_miles = {str(m["id"]): m for m in roadmap_cfg.get("milestones", [])}
    rm_tasks = {str(t["id"]): t for t in roadmap_cfg.get("tasks", [])}
    rm_decisions = {str(d["id"]): d for d in roadmap_cfg.get("decision_log", [])}

    errors: list[str] = []
    if "D29" not in rm_decisions:
        errors.append("Pinned roadmap.json is missing Decision D29")

    # Verify gates G0-G8 (+ G9)
    rtm_gates = {str(g["id"]): g for g in rtm_cfg["gates"]}
    for gid in ("G0", "G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8"):
        if gid not in rm_gates:
            errors.append(f"roadmap.json missing required gate {gid}")
            continue
        if gid not in rtm_gates:
            errors.append(f"RTM missing required gate {gid}")
            continue
        g_rtm = rtm_gates[gid]
        g_rm = rm_gates[gid]
        if g_rtm["expected_roadmap_status"] != g_rm["status"]:
            errors.append(
                f"Gate {gid} status drift: RTM expects {g_rtm['expected_roadmap_status']!r}, "
                f"roadmap.json has {g_rm['status']!r}"
            )
        if g_rtm.get("biological_gate_advanced") is not False:
            errors.append(f"Gate {gid} illegally marks biological_gate_advanced != false")
        if gid in BIOLOGICAL_OR_CLINICAL_GATE_IDS and g_rtm["verification_tier"] != "biological_clinical_open_requires_wetlab":
            errors.append(
                f"Biological/clinical gate {gid} cannot use verification_tier={g_rtm['verification_tier']!r}"
            )

    # Verify requirements R01-R14 (+ R15)
    rtm_reqs = {str(r["id"]): r for r in rtm_cfg["requirements"]}
    req_rows: list[dict[str, object]] = []
    for rid in [f"R{i:02d}" for i in range(1, 15)] + (["R15"] if "R15" in rm_reqs else []):
        if rid not in rm_reqs:
            errors.append(f"roadmap.json missing requirement {rid}")
            continue
        if rid not in rtm_reqs:
            errors.append(f"RTM missing requirement {rid}")
            continue
        r_rm = rm_reqs[rid]
        r_rtm = rtm_reqs[rid]
        if r_rtm["gate_id"] != r_rm["gate_id"]:
            errors.append(f"Requirement {rid} gate_id mismatch: RTM={r_rtm['gate_id']} vs roadmap={r_rm['gate_id']}")
        if r_rtm["gate_id"] in BIOLOGICAL_OR_CLINICAL_GATE_IDS:
            if r_rtm["verification_tier"] != "biological_clinical_open_requires_wetlab":
                errors.append(
                    f"Requirement {rid} (gate {r_rtm['gate_id']}) illegally assigned tier {r_rtm['verification_tier']!r}"
                )
        for tid in r_rtm.get("roadmap_tasks", []):
            if tid not in rm_tasks:
                errors.append(f"Requirement {rid} references unknown roadmap task {tid!r}")
        req_rows.append({
            "item_type": "requirement",
            "id": rid,
            "title": str(r_rm["title"]),
            "gate_id": str(r_rm["gate_id"]),
            "roadmap_status": str(rm_gates[r_rm["gate_id"]]["status"]),
            "verification_tier": str(r_rtm["verification_tier"]),
            "software_evidence_present": bool(r_rtm["software_evidence_present"]),
            "benchtop_mcl_testable": bool(r_rtm["benchtop_mcl_testable"]),
            "requires_biological_wetlab": bool(r_rtm["requires_biological_wetlab"]),
            "roadmap_tasks": list(r_rtm.get("roadmap_tasks", [])),
            "mapped_d29_bundles": list(r_rtm.get("mapped_d29_bundles", [])),
            "mapped_other_bundles": list(r_rtm.get("mapped_other_bundles", [])),
            "mapped_files": list(r_rtm.get("mapped_files", [])),
            "schematic_component_ids": list(r_rtm.get("schematic_component_ids", [])),
            "open_benchtop_test_ids": list(r_rtm.get("open_benchtop_test_ids", [])),
            "out_of_scope_private_track": bool(r_rtm.get("out_of_scope_private_track", False)),
            "biological_gate_advanced": False,
            "price": None,
        })

    # Verify milestones M12-M23
    rtm_miles = {str(m["id"]): m for m in rtm_cfg["milestones"]}
    mile_rows: list[dict[str, object]] = []
    for mid in [f"M{i}" for i in range(12, 24)]:
        if mid not in rm_miles:
            errors.append(f"roadmap.json missing milestone {mid}")
            continue
        if mid not in rtm_miles:
            errors.append(f"RTM missing milestone {mid}")
            continue
        m_rm = rm_miles[mid]
        m_rtm = rtm_miles[mid]
        if m_rtm["gate_id"] != m_rm["gate_id"]:
            errors.append(f"Milestone {mid} gate_id mismatch: RTM={m_rtm['gate_id']} vs roadmap={m_rm['gate_id']}")
        if m_rtm["expected_roadmap_status"] != m_rm["status"]:
            errors.append(
                f"Milestone {mid} status drift: RTM={m_rtm['expected_roadmap_status']!r} vs roadmap={m_rm['status']!r}"
            )
        if m_rm.get("domain") in ("biological", "clinical") and m_rtm["verification_tier"] != "biological_clinical_open_requires_wetlab":
            errors.append(
                f"Biological/clinical milestone {mid} cannot use verification_tier={m_rtm['verification_tier']!r}"
            )
        mile_rows.append({
            "item_type": "milestone",
            "id": mid,
            "title": str(m_rm["title"]),
            "gate_id": str(m_rm["gate_id"]),
            "roadmap_status": str(m_rm["status"]),
            "verification_tier": str(m_rtm["verification_tier"]),
            "software_evidence_present": bool(m_rtm.get("mapped_d29_bundles") or m_rtm.get("mapped_files")),
            "benchtop_mcl_testable": bool(m_rtm.get("open_benchtop_test_ids")),
            "requires_biological_wetlab": bool(m_rtm["verification_tier"] == "biological_clinical_open_requires_wetlab"),
            "roadmap_tasks": [],
            "mapped_d29_bundles": list(m_rtm.get("mapped_d29_bundles", [])),
            "mapped_other_bundles": [],
            "mapped_files": list(m_rtm.get("mapped_files", [])),
            "schematic_component_ids": [],
            "open_benchtop_test_ids": list(m_rtm.get("open_benchtop_test_ids", [])),
            "out_of_scope_private_track": bool(m_rtm.get("out_of_scope_private_track", False)),
            "biological_gate_advanced": False,
            "price": None,
        })

    # Verify benchtop queue links point to valid requirements/milestones
    valid_req_ids = set(rtm_reqs.keys())
    valid_mile_ids = set(rtm_miles.keys())
    valid_queue_ids = {str(q["test_id"]) for q in rtm_cfg["open_benchtop_test_queue"]}
    for r_rtm in rtm_cfg["requirements"]:
        for tid in r_rtm.get("open_benchtop_test_ids", []):
            if tid not in valid_queue_ids:
                errors.append(f"Requirement {r_rtm['id']} references unknown benchtop test {tid!r}")
    for m_rtm in rtm_cfg["milestones"]:
        for tid in m_rtm.get("open_benchtop_test_ids", []):
            if tid not in valid_queue_ids:
                errors.append(f"Milestone {m_rtm['id']} references unknown benchtop test {tid!r}")
    for q in rtm_cfg["open_benchtop_test_queue"]:
        for rid in q.get("linked_requirements", []):
            if rid not in valid_req_ids:
                errors.append(f"Benchtop test {q['test_id']} references unknown requirement {rid!r}")
        for mid in q.get("linked_milestones", []):
            if mid not in valid_mile_ids:
                errors.append(f"Benchtop test {q['test_id']} references unknown milestone {mid!r}")

    all_rows = req_rows + mile_rows
    tier_counts = {tier: 0 for tier in sorted(VALID_VERIFICATION_TIERS)}
    for row in all_rows:
        tier_counts[str(row["verification_tier"])] += 1

    return {
        "aligned": not errors,
        "errors": errors,
        "roadmap_assessment_date": str(roadmap_cfg.get("assessment_date", "")),
        "n_requirements_audited": len(req_rows),
        "n_milestones_audited": len(mile_rows),
        "n_gates_audited": len(rtm_gates),
        "tier_counts": tier_counts,
        "biological_gates_advanced": 0,
        "matrix_rows": all_rows,
    }


# ---------------------------------------------------------------------------
# 3. Mapped File / Bundle / Wave F & G Receipt Integrity Verification
# ---------------------------------------------------------------------------


def _check_regular_tracked_file(repo_root: Path, rel_path: str, label: str) -> tuple[bool, str | None, int | None]:
    """Verify ``rel_path`` exists as a regular non-symlink file inside ``repo_root``."""
    p_rel = Path(rel_path)
    if p_rel.is_absolute() or ".." in p_rel.parts:
        return False, f"Unsafe relative path for {label}: {rel_path!r}", None
    target = repo_root / p_rel
    try:
        check_tracked_containment(target, repo_root, label)
        fd = open_regular_nofollow_fd(target, label, root_hint=True)
        try:
            st = os.fstat(fd)
            return True, None, int(st.st_size)
        finally:
            os.close(fd)
    except InputError as exc:
        return False, str(exc), None


def audit_mapped_artifacts_and_receipts(
    rtm_cfg: Mapping[str, object],
    repo_root: Path,
) -> dict[str, object]:
    """Verify every mapped file exists, every mapped bundle is registered, and Wave F/G receipts verify."""
    errors: list[str] = []
    files_checked: dict[str, dict[str, object]] = {}
    bundles_checked: dict[str, dict[str, object]] = {}

    def _collect_file(rel_path: str, source_label: str) -> None:
        if rel_path in files_checked:
            return
        ok, err, size_b = _check_regular_tracked_file(repo_root, rel_path, source_label)
        files_checked[rel_path] = {"exists": ok, "size_bytes": size_b, "error": err}
        if not ok:
            errors.append(f"Mapped file missing or unsafe ({source_label}): {rel_path} ({err})")

    for section in ("requirements", "milestones"):
        for item in rtm_cfg[section]:
            iid = str(item["id"])
            for rel_f in item.get("mapped_files", []):
                _collect_file(str(rel_f), f"{section}:{iid}")
            for bkind in item.get("mapped_d29_bundles", []):
                bk = str(bkind)
                in_d29 = bk in D29_BENCHMARK_SPECS
                bundles_checked[bk] = {"registry": "D29_BENCHMARK_SPECS", "registered": in_d29}
                if not in_d29:
                    errors.append(f"{section}:{iid} references unregistered D29 bundle kind: {bk!r}")
            for bkind in item.get("mapped_other_bundles", []):
                bk = str(bkind)
                in_known = bk in KNOWN_BUNDLE_KINDS
                bundles_checked[bk] = {"registry": "KNOWN_BUNDLE_KINDS", "registered": in_known}
                if not in_known:
                    errors.append(f"{section}:{iid} references unknown bundle kind: {bk!r}")

    for sch in rtm_cfg["schematics_audit_contract"]["schematics"]:
        _collect_file(str(sch["path"]), f"schematic:{sch['schematic_id']}")

    # Verify all registered D29_BENCHMARK_SPECS are referenced by the RTM
    referenced_d29 = {bk for bk, info in bundles_checked.items() if info["registry"] == "D29_BENCHMARK_SPECS"}
    missing_d29_coverage = sorted(set(D29_BENCHMARK_SPECS.keys()) - referenced_d29)
    if missing_d29_coverage:
        errors.append(f"RTM omits D29_BENCHMARK_SPECS bundle(s): {missing_d29_coverage}")

    # Verify Wave F & Wave G receipts cryptographically against tracked files on disk
    wave_receipts_audit: list[dict[str, object]] = []
    for entry in rtm_cfg["wave_fg_receipts"]:
        rec_rel = str(entry["receipt_path"])
        _collect_file(rec_rel, f"wave_receipt:{entry['wave_id']}")
        rec_path = repo_root / rec_rel
        try:
            rec_raw = read_bounded_regular_file(
                rec_path, f"Wave receipt {rec_rel}", max_bytes=MAX_JSON_BYTES, repo_root=repo_root, root_hint=True
            )
            rec_data = decode_json(rec_raw)
        except InputError as exc:
            errors.append(f"Failed to read Wave receipt {rec_rel}: {exc}")
            wave_receipts_audit.append({"wave_id": entry["wave_id"], "receipt_path": rec_rel, "verified": False})
            continue
        if not isinstance(rec_data, dict):
            errors.append(f"Wave receipt {rec_rel} is not a JSON object")
            continue
        if type(rec_data.get("schema_version")) is not int or rec_data["schema_version"] != 1:
            errors.append(f"Wave receipt {rec_rel} schema_version must be 1")
        if rec_data.get("wave_id") != entry["wave_id"]:
            errors.append(
                f"Wave receipt wave_id mismatch for {rec_rel}: expected {entry['wave_id']!r}, got {rec_data.get('wave_id')!r}"
            )
        rec_gr = rec_data.get("guardrails")
        if (
            not isinstance(rec_gr, dict)
            or type(rec_gr.get("biological_gates_advanced")) is not int
            or rec_gr.get("biological_gates_advanced") != 0
            or rec_gr.get("clinical_setpoints") is not False
            or rec_gr.get("procurement_authorized") is not False
        ):
            errors.append(f"Wave receipt {rec_rel} missing or non-compliant guardrails")
        tracked_key = str(entry["tracked_files_key"])
        tracked_map = rec_data.get(tracked_key)
        if not isinstance(tracked_map, dict) or not tracked_map:
            errors.append(f"Wave receipt {rec_rel} missing tracked files map {tracked_key!r}")
            continue
        mismatches: list[str] = []
        verified_count = 0
        for f_rel, f_meta in sorted(tracked_map.items()):
            try:
                f_raw = read_bounded_regular_file(
                    repo_root / f_rel, f"Wave tracked file {f_rel}", max_bytes=MAX_JSON_BYTES, repo_root=repo_root
                )
            except InputError as exc:
                mismatches.append(f"{f_rel}: {exc}")
                continue
            obs_sha = sha256(f_raw)
            if obs_sha != f_meta.get("sha256") or len(f_raw) != f_meta.get("bytes"):
                mismatches.append(f"{f_rel}: digest/size mismatch")
            else:
                verified_count += 1
        if mismatches:
            errors.extend(f"Wave receipt {rec_rel} mismatch: {m}" for m in mismatches)
        wave_receipts_audit.append({
            "wave_id": str(entry["wave_id"]),
            "receipt_path": rec_rel,
            "receipt_sha256": sha256(rec_raw),
            "tracked_files_verified": verified_count,
            "tracked_files_total": len(tracked_map),
            "guardrails": rec_data.get("guardrails", {}),
            "verified": not mismatches and rec_data.get("wave_id") == entry["wave_id"],
        })

    return {
        "all_verified": not errors,
        "errors": errors,
        "n_files_checked": len(files_checked),
        "n_bundles_checked": len(bundles_checked),
        "d29_specs_covered": len(referenced_d29),
        "d29_specs_total": len(D29_BENCHMARK_SPECS),
        "wave_fg_receipts": wave_receipts_audit,
        "files_checked": files_checked,
        "bundles_checked": bundles_checked,
    }


# ---------------------------------------------------------------------------
# 4. Programmatic Schematic-vs-Observability Drift Detection
# ---------------------------------------------------------------------------


def detect_schematic_observability_drift(
    rtm_cfg: Mapping[str, object],
    schematics_by_relpath: Mapping[str, Mapping[str, object]],
) -> dict[str, object]:
    """Programmatically detect schematic-vs-observability drift against T38/3B/3C rank-2 deficiency."""
    contract = rtm_cfg["schematics_audit_contract"]
    required_roles = tuple(str(r) for r in contract["required_disaggregated_sensor_roles"])
    m15_ids = tuple(str(c) for c in contract["m15_continuity_component_ids"])
    control_sinks = set(str(c) for c in contract["control_sink_component_ids"])

    bulk_rank = int(cse.EXPECTED_FIM_RANKS["bulk_only"])
    full_rank = int(cse.EXPECTED_FIM_RANKS["full_combined"])
    pre_remix_count = len(t38.PRE_REMIXING_EXCHANGE_CHANNELS)
    regional_count = len(t38.REGIONAL_DO2_CHANNELS)

    # Role token heuristics for checking whether a schematic explicitly models disaggregated sensing
    role_tokens = {
        "pre_remixing_exchange": ("pre_remix", "post_oxygenator", "effective_exchange"),
        "regional_do2": ("regional_do2", "cerebral", "visceral", "branch_flow", "twin_branch"),
        "redundant_secondary_sensors": ("secondary_sensor", "redundant_sensor", "dual_probe", "independent_secondary"),
        "metered_actuator_telemetry": ("actuator_meter", "metered_actuator", "pump_tach", "pump_current"),
    }

    per_schematic: list[dict[str, object]] = []
    drift_findings: list[dict[str, object]] = []
    isolation_violations: list[dict[str, object]] = []

    for sch_spec in contract["schematics"]:
        sid = str(sch_spec["schematic_id"])
        spath = str(sch_spec["path"])
        lumped_id = str(sch_spec["lumped_sensor_node_id"])
        has_research = bool(sch_spec["has_research_lane"])
        sch = schematics_by_relpath.get(spath)
        if not isinstance(sch, Mapping):
            raise InputError(f"Missing parsed schematic payload for {spath}")

        comps = sch.get("components", [])
        conns = sch.get("connections", [])
        comp_by_id = {str(c["id"]): c for c in comps if isinstance(c, Mapping) and "id" in c}
        sensing_nodes = [
            c for c in comps
            if isinstance(c, Mapping) and c.get("kind") == "sensing" and c.get("lane") != "research"
        ]
        operational_sensing_ids = [str(c["id"]) for c in sensing_nodes]
        lumped_present = lumped_id in comp_by_id and len(operational_sensing_ids) == 1

        # Check which disaggregated operational sensor roles exist in non-research components
        non_research_corpus = " ".join(
            f"{c.get('id', '')} {c.get('label', '')}".lower()
            for c in comps
            if isinstance(c, Mapping) and c.get("lane") != "research"
        )
        missing_roles: list[str] = []
        for role in required_roles:
            tokens = role_tokens.get(role, (role,))
            if not any(tok in non_research_corpus for tok in tokens):
                missing_roles.append(role)

        # Check research-to-control isolation (research lane must never route into controller/state_estimation)
        research_ids = {
            str(c["id"]) for c in comps if isinstance(c, Mapping) and c.get("lane") == "research"
        }
        leakage_edges: list[dict[str, str]] = []
        for edge in conns:
            if not isinstance(edge, Mapping):
                continue
            src = str(edge.get("from", ""))
            dst = str(edge.get("to", ""))
            if src in research_ids and dst in control_sinks:
                leak = {"schematic_id": sid, "from": src, "to": dst, "label": str(edge.get("label", ""))}
                leakage_edges.append(leak)
                isolation_violations.append(leak)

        # Check M15 continuity nodes present
        m15_present = [cid for cid in m15_ids if cid in comp_by_id]

        # Record lumped inline_sensors rank-2 drift finding
        is_rank2_drifted = bool(lumped_present and missing_roles)
        if is_rank2_drifted:
            drift_findings.append({
                "drift_id": f"{sid}_lumped_{lumped_id}_rank2_deficiency",
                "severity": "critical_observability_drift",
                "schematic_id": sid,
                "schematic_path": spath,
                "offending_component_id": lumped_id,
                "offending_component_label": str(comp_by_id[lumped_id].get("label", "")).replace("\n", " "),
                "bulk_only_fim_rank": bulk_rank,
                "required_full_fim_rank": full_rank,
                "missing_disaggregated_roles": list(missing_roles),
                "evidence_anchor": (
                    f"T38/Module 3B proves bulk-only lumped sensing has FIM rank {bulk_rank}/{full_rank}, "
                    f"requiring {pre_remix_count} pre-remixing channels and {regional_count} regional DO2 channels "
                    f"plus Module 3C redundant secondary sensors ({', '.join(cl.CONTROLLED_DISAGREE_CHANNELS)}) "
                    "and T29 metered-actuator telemetry."
                ),
                "remediation_benchtop_tests": ["MCL-BT-03", "MCL-BT-04", "MCL-BT-05"],
            })

        per_schematic.append({
            "schematic_id": sid,
            "path": spath,
            "component_count": len(comps),
            "connection_count": len(conns),
            "operational_sensing_node_ids": operational_sensing_ids,
            "lumped_sensor_node_detected": lumped_present,
            "missing_disaggregated_sensor_roles": missing_roles,
            "rank2_observability_drift_flagged": is_rank2_drifted,
            "has_research_lane": has_research,
            "research_component_count": len(research_ids),
            "research_to_control_leakage_edges": leakage_edges,
            "research_control_isolation_ok": not leakage_edges,
            "m15_continuity_components_declared": m15_present,
        })

    # Verify RTM functional_allocations v2/v3 component IDs actually exist in v2 or v3 schematics
    v2_v3_comp_ids: set[str] = set()
    for sch_spec in contract["schematics"]:
        if sch_spec["schematic_id"] in ("early_exchange_system_v2", "whole_interval_system_v3"):
            sch = schematics_by_relpath[str(sch_spec["path"])]
            for c in sch.get("components", []):
                v2_v3_comp_ids.add(str(c["id"]))

    unknown_fa_components: list[str] = []
    for fa in rtm_cfg["functional_allocations"]:
        for cid in fa.get("v2_v3_components", []):
            if cid not in v2_v3_comp_ids:
                unknown_fa_components.append(f"{fa['id']}:{cid}")

    return {
        "bulk_only_fim_rank": bulk_rank,
        "full_combined_fim_rank": full_rank,
        "schematics_audited": per_schematic,
        "drift_findings": drift_findings,
        "n_critical_observability_drifts": len(drift_findings),
        "research_to_control_isolation_violations": isolation_violations,
        "research_to_control_isolation_verified": not isolation_violations,
        "unknown_functional_allocation_components": unknown_fa_components,
    }


# ---------------------------------------------------------------------------
# 5. Unified Unpriced Channel Observability Contract (T24/T25 + T32-T39 + 3B/3C)
# ---------------------------------------------------------------------------


def build_unified_channel_observability_contract(
    t38_cfg: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Consolidate unpriced channels across T24/T25, T32-T35, T38-T39, and Module 3B/3C."""
    channels: list[dict[str, object]] = []

    # 1. T24/T25 frozen dimensionless core (from acquisition_spec.CHANNEL_CATALOG)
    t24_required_core = frozenset({"wall_strain", "deep_receipt_rate", "progression"})
    for ch_name, meta in t24.CHANNEL_CATALOG.items():
        is_req = ch_name in t24_required_core
        channels.append({
            "source_task": "T24/T25",
            "ledger_domain": "dimensionless_core",
            "channel": ch_name,
            "unit": "dimensionless",
            "channel_group": f"{meta['compartment']} ({meta['dmp']})",
            "requirement": "required" if is_req else "non_requirement",
            "phase_scoping_status": "frozen_t24_t25_required_core" if is_req else "t24_non_requirement",
            "ovine_obs_sigma": None,
            "fim_regime_membership": "n/a_dimensionless",
            "module_3c_disagreement_channel": False,
            "calibration_required": bool(is_req),
            "price": None,
            "rationale": f"T24/T25 {meta['kind']} in {meta['compartment']} (DMP={meta['dmp']}); instrumentable={ch_name in t24.INSTRUMENTABLE}.",
        })

    # 2. T32-T35 dimensionless measurement addenda (from measurement_ledger.py contract)
    for row in _DIMENSIONLESS_ADDENDUM_CHANNELS:
        channels.append(dict(row))

    # 3. Dimensional ovine channels (from T38, T39, and Module 3B/3C read-only catalogs)
    t38_json_rows, _t38_csv = t38._unpriced_channel_catalog()
    t39_json_rows, _t39_csv = t39._unpriced_channel_catalog()
    t38_by_ch = {str(r["channel"]): r for r in t38_json_rows}
    t39_by_ch = {str(r["channel"]): r for r in t39_json_rows}
    t38_req = {str(r["channel"]) for r in t38_json_rows if r["requirement"] == "required"}
    t39_req = {str(r["channel"]) for r in t39_json_rows if r["requirement"] == "required"}
    t38_bulk = set(t38.BULK_BOUNDARY_CHANNELS)
    disagree_set = set(cl.CONTROLLED_DISAGREE_CHANNELS)

    # Compute exact Module 3B full_combined CRLB ceiling if t38_cfg supplied
    fim_summary: dict[str, object] | None = None
    if t38_cfg is not None:
        sens = cse.compute_ovine_sensitivity_trajectories(dict(t38_cfg))
        fim_all = cse.compute_ovine_fim_and_crlb(dict(t38_cfg), sens_full=sens)
        full_reg = fim_all["regimes"]["full_combined"]
        bulk_reg = fim_all["regimes"]["bulk_only"]
        fim_summary = {
            "bulk_only_rank": int(bulk_reg["rank"]),
            "full_combined_rank": int(full_reg["rank"]),
            "full_combined_condition_number": float(full_reg["condition_number"]),
            "full_combined_crlb_std": dict(full_reg["crlb_std"]),
        }

    # Preserve deterministic union order: Module 3B 12 channels first, then any extra T38/T39 ledger channels
    dim_order: list[str] = list(cse.ALL_OVINE_OBS_CHANNELS)
    for ch in (*t38_by_ch.keys(), *t39_by_ch.keys()):
        if ch not in dim_order:
            dim_order.append(ch)

    for ch in dim_order:
        r38 = t38_by_ch.get(ch)
        r39 = t39_by_ch.get(ch)
        unit = str((r38 or r39 or {}).get("unit", ""))
        if not unit:
            if ch.endswith("_mmHg"):
                unit = "mmHg"
            elif ch.endswith("_mL_per_s"):
                unit = "mL/s"
            elif ch.endswith("_mL_per_dL"):
                unit = "mL/dL"
            else:
                unit = "dimensional_ovine"

        in_regimes = [
            reg_name for reg_name, reg_chs in cse.SENSOR_REGIME_CHANNELS.items() if ch in reg_chs
        ]
        # Determine dual-role phase scoping (mirroring dimensional_measurement_ledger.py)
        if ch in t39_req and ch in t38_bulk and ch not in t38_req:
            phase_status = "phase_scoped_dual_role"
            requirement = "required_transient_only"
            source_task = "T38/T39/Mod3B/3C"
            rationale = (
                f"{ch} is required during T39 handoff_transient to capture peak load, yet proven "
                "bulk-confounded (0.0 binary64 identical) during T38 steady-state & T39 post-settle."
            )
        elif ch in t38_req and ch in t39_req:
            phase_status = "required_across_steady_state_and_handoff"
            requirement = "required"
            source_task = "T38/T39/Mod3B/3C"
            rationale = str((r38 or r39)["rationale"])
        elif ch in t38_req:
            phase_status = "required_in_t38_steady_state"
            requirement = "required"
            source_task = "T38/Mod3B"
            rationale = str(r38["rationale"])
        elif ch in t39_req:
            phase_status = "required_in_t39_handoff_transient"
            requirement = "required"
            source_task = "T39/Mod3C"
            rationale = str(r39["rationale"])
        else:
            phase_status = "proven_insufficient_alone"
            requirement = "proven_insufficient_alone"
            source_task = "T38/T39/Mod3B" if (r38 or r39) else "Mod3B_bulk_context"
            rationale = str(
                (r38 or r39 or {}).get(
                    "rationale",
                    "Bulk boundary observation channel; rank-2 deficient without regional DO2 and pre-remixing channels.",
                )
            )

        if ch in t38.PRE_REMIXING_EXCHANGE_CHANNELS:
            grp = "pre_remixing_exchange"
        elif ch in t38.REGIONAL_DO2_CHANNELS:
            grp = "regional_do2"
        elif ch in t38_bulk:
            grp = "bulk_boundary"
        else:
            grp = str((r38 or r39 or {}).get("channel_group", (r39 or {}).get("group", "dimensional_ovine")))

        channels.append({
            "source_task": source_task,
            "ledger_domain": "dimensional_ovine_ledger",
            "channel": ch,
            "unit": unit,
            "channel_group": grp,
            "requirement": requirement,
            "phase_scoping_status": phase_status,
            "ovine_obs_sigma": float(cse.OVINE_OBS_SIGMAS[ch]) if ch in cse.OVINE_OBS_SIGMAS else None,
            "fim_regime_membership": ";".join(in_regimes) if in_regimes else "outside_12ch_ekf_vector",
            "module_3c_disagreement_channel": bool(ch in disagree_set),
            "calibration_required": bool(requirement != "non_requirement"),
            "price": None,
            "rationale": rationale,
        })

    dual_role = [c for c in channels if c["phase_scoping_status"] == "phase_scoped_dual_role"]
    all_prices_null = all(c["price"] is None for c in channels)

    return {
        "n_channels_total": len(channels),
        "n_dimensionless_channels": sum(1 for c in channels if c["ledger_domain"] != "dimensional_ovine_ledger"),
        "n_dimensional_channels": sum(1 for c in channels if c["ledger_domain"] == "dimensional_ovine_ledger"),
        "t32_t35_addenda_count": len(ml.ADDENDUM_SPECS),
        "dimensional_ledger_species": dml.SPECIES,
        "dual_role_channels": [c["channel"] for c in dual_role],
        "module_3b_fim_reference": fim_summary,
        "all_prices_null": all_prices_null,
        "procurement_authorized": False,
        "clinical_setpoints": False,
        "channels": channels,
    }


# ---------------------------------------------------------------------------
# 6. Master RTM Audit & Six Pinned Verification Gates
# ---------------------------------------------------------------------------


def evaluate_rtm_audit(
    *,
    rtm_cfg: Mapping[str, object],
    roadmap_cfg: Mapping[str, object],
    schematics_by_relpath: Mapping[str, Mapping[str, object]],
    repo_root: Path,
    t38_cfg: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Run complete machine-checkable RTM audit across roadmap, schematics, ledgers, and receipts."""
    schema_check = validate_rtm_schema_and_guardrails(rtm_cfg)
    roadmap_audit = audit_roadmap_alignment(rtm_cfg, roadmap_cfg)
    artifacts_audit = audit_mapped_artifacts_and_receipts(rtm_cfg, repo_root)
    schematic_audit = detect_schematic_observability_drift(rtm_cfg, schematics_by_relpath)
    channel_contract = build_unified_channel_observability_contract(t38_cfg=t38_cfg)

    return {
        "rtm_id": str(rtm_cfg["rtm_id"]),
        "guardrails": dict(rtm_cfg["guardrails"]),
        "schema_validation": schema_check,
        "roadmap_alignment": roadmap_audit,
        "artifacts_and_receipts": artifacts_audit,
        "schematic_observability_audit": schematic_audit,
        "channel_observability_contract": channel_contract,
        "open_benchtop_test_queue": [dict(q) for q in rtm_cfg["open_benchtop_test_queue"]],
    }


def run_rtm_verification_suite(
    audit_result: Mapping[str, object],
    *,
    rtm_cfg: Mapping[str, object],
    roadmap_cfg: Mapping[str, object],
    repo_root: Path,
) -> dict[str, object]:
    """Run all 6 pinned verification gates for the unified RTM auditor."""
    checks: list[dict[str, object]] = []

    rm = audit_result["roadmap_alignment"]
    art = audit_result["artifacts_and_receipts"]
    sch = audit_result["schematic_observability_audit"]
    chc = audit_result["channel_observability_contract"]
    gr = audit_result["guardrails"]

    # Gate 1: Roadmap alignment & zero biological/clinical gate advancement
    g1_pass = bool(
        rm["aligned"]
        and rm["biological_gates_advanced"] == 0
        and rm["n_requirements_audited"] >= 14
        and rm["n_milestones_audited"] == 12
        and rm["n_gates_audited"] >= 9
    )
    checks.append({
        "case": "roadmap_alignment_and_zero_gate_advancement",
        "passed": g1_pass,
        "n_requirements_audited": rm["n_requirements_audited"],
        "n_milestones_audited": rm["n_milestones_audited"],
        "n_gates_audited": rm["n_gates_audited"],
        "errors": list(rm["errors"]),
    })

    # Gate 2: Strict 3-tier verification split enforced
    tc = rm["tier_counts"]
    g2_pass = bool(
        set(tc.keys()) == VALID_VERIFICATION_TIERS
        and tc["software_verified"] >= 1
        and tc["benchtop_mcl_testable_open"] >= 1
        and tc["biological_clinical_open_requires_wetlab"] >= 1
        and all(row["verification_tier"] in VALID_VERIFICATION_TIERS for row in rm["matrix_rows"])
        and all(not row["biological_gate_advanced"] for row in rm["matrix_rows"])
    )
    checks.append({
        "case": "three_tier_verification_split_enforced",
        "passed": g2_pass,
        "tier_counts": dict(tc),
    })

    # Gate 3: Mapped files, D29/KNOWN bundle kinds, and Wave F/G receipt hashes verified
    wave_all_ok = all(bool(w.get("verified")) for w in art["wave_fg_receipts"]) and len(art["wave_fg_receipts"]) == 2
    g3_pass = bool(
        art["all_verified"]
        and art["d29_specs_covered"] == art["d29_specs_total"]
        and wave_all_ok
    )
    checks.append({
        "case": "mapped_artifacts_bundles_and_wave_fg_receipts_verified",
        "passed": g3_pass,
        "n_files_checked": art["n_files_checked"],
        "d29_specs_covered": art["d29_specs_covered"],
        "d29_specs_total": art["d29_specs_total"],
        "wave_fg_receipts_verified": wave_all_ok,
        "errors": list(art["errors"]),
    })

    # Gate 4: Schematic-vs-observability drift programmatically detected (v2 & v3 inline_sensors) + isolation
    flagged_ids = {str(d["schematic_id"]) for d in sch["drift_findings"]}
    g4_pass = bool(
        "early_exchange_system_v2" in flagged_ids
        and "whole_interval_system_v3" in flagged_ids
        and sch["bulk_only_fim_rank"] == 2
        and sch["full_combined_fim_rank"] == 4
        and sch["research_to_control_isolation_verified"]
        and not sch["unknown_functional_allocation_components"]
    )
    checks.append({
        "case": "schematic_vs_observability_drift_detected_and_isolation_verified",
        "passed": g4_pass,
        "flagged_schematics": sorted(flagged_ids),
        "n_critical_observability_drifts": sch["n_critical_observability_drifts"],
        "research_to_control_isolation_verified": sch["research_to_control_isolation_verified"],
    })

    # Gate 5: Unpriced channel ledger & arterial_pressure_mmHg dual-role contract verified
    g5_pass = bool(
        chc["all_prices_null"] is True
        and chc["procurement_authorized"] is False
        and chc["clinical_setpoints"] is False
        and "arterial_pressure_mmHg" in chc["dual_role_channels"]
        and chc["n_dimensionless_channels"] >= 20
        and chc["n_dimensional_channels"] >= 14
        and (
            chc["module_3b_fim_reference"] is None
            or (
                chc["module_3b_fim_reference"]["bulk_only_rank"] == 2
                and chc["module_3b_fim_reference"]["full_combined_rank"] == 4
                and abs(float(chc["module_3b_fim_reference"]["full_combined_condition_number"]) - 1292.1471) < 0.1
            )
        )
    )
    checks.append({
        "case": "unpriced_channel_ledger_and_dual_role_contract_verified",
        "passed": g5_pass,
        "n_channels_total": chc["n_channels_total"],
        "dual_role_channels": list(chc["dual_role_channels"]),
        "all_prices_null": chc["all_prices_null"],
    })

    # Gate 6: Non-clinical guardrails & negative tamper resistance self-check
    guardrails_ok = (
        gr.get("all_prices_null") is True
        and gr.get("procurement_authorized") is False
        and gr.get("clinical_setpoints") is False
        and gr.get("protocol_instruction") is False
        and gr.get("cross_species_pooling") is False
        and gr.get("biological_gates_advanced") == 0
        and gr.get("simulation_only") is True
        and assert_all_prices_null(audit_result, "audit_result") >= 20
    )

    # Probe 1: non-null price rejected
    tamper_price_rejected = False
    try:
        assert_all_prices_null({"price": 125.0}, "tamper_price")
    except InputError:
        tamper_price_rejected = True

    # Probe 2: forged biological gate advancement rejected by roadmap alignment
    tampered_gates_cfg = dict(rtm_cfg)
    tampered_gates_cfg["gates"] = [
        {**g, "verification_tier": "software_verified"} if g["id"] == "G2" else dict(g)
        for g in rtm_cfg["gates"]
    ]
    tamper_gate_detected = not audit_roadmap_alignment(tampered_gates_cfg, roadmap_cfg)["aligned"]

    # Probe 3: missing mapped file detected
    tampered_files_cfg = dict(rtm_cfg)
    tampered_files_cfg["requirements"] = [
        {**r, "mapped_files": ["does/not/exist_tamper_probe.py"]} if r["id"] == "R01" else dict(r)
        for r in rtm_cfg["requirements"]
    ]
    tamper_file_detected = not audit_mapped_artifacts_and_receipts(tampered_files_cfg, repo_root)["all_verified"]

    g6_pass = bool(guardrails_ok and tamper_price_rejected and tamper_gate_detected and tamper_file_detected)
    checks.append({
        "case": "non_clinical_guardrails_and_tamper_resistance_enforced",
        "passed": g6_pass,
        "guardrails_intact": guardrails_ok,
        "tamper_price_rejected": tamper_price_rejected,
        "tamper_gate_detected": tamper_gate_detected,
        "tamper_file_detected": tamper_file_detected,
    })

    failed = [str(c["case"]) for c in checks if not c["passed"]]
    return {
        "all_passed": not failed,
        "failed_cases": failed,
        "checks": checks,
    }
