"""Consolidated unpriced measurement-capability ledger across T25 and T32-T35.

Pure verification and consolidation module (zero new physics or simulation
models). Strictly verifies five upstream receipt-backed bundles:
- T25 (`dimensionless_platform_requirements`): frozen 3-channel architecture-
  discrimination core (`wall_strain`, `deep_receipt_rate`, `progression`) plus
  5 stated non-requirements.
- T32 (`dimensionless_station_observability`): shared-station operational state
  and active-unit occupancy addendum (2 required, 1 insufficient).
- T33 (`dimensionless_cue_divergence`): stage-gated cue-timing and independent
  lineage-maturation addendum (2 required, 2 insufficient).
- T34 (`dimensionless_mechanical_cue`): signed biaxial wall strain and
  directional axis-polarity addendum (2 required, 3 insufficient).
- T35 (`dimensionless_shunt_redistribution`): branch-resolved primary/visceral
  maturation and fluid-partition edema addendum (3 required, 2 insufficient).

Verifies that every upstream bundle passes strict receipt integrity, that none
mutates T24/T25's frozen architecture-discrimination specification, that no
procurement or biological claim is asserted, and that every channel price is
explicitly ``null`` with zero computed price totals.
"""
from __future__ import annotations

from pathlib import Path

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, read_json, sha256
from .bundle_verification import verify_bundle
from .exchange import NOTICE

RESULT_KIND = "dimensionless_measurement_ledger"

ADDENDUM_SPECS = (
    (
        "t32",
        "T32",
        "dimensionless_station_observability",
        "station_observability_report.json",
        "U10_shared_station_contention",
        "Shared-station queue vs outage delay attribution (U10)",
    ),
    (
        "t33",
        "T33",
        "dimensionless_cue_divergence",
        "cue_divergence_report.json",
        "T18_failure_2_and_4a_cue_tissue_use",
        "T18 Competing Failure #2 (tissue-use failure) & #4a (temporal cue heterochrony)",
    ),
    (
        "t34",
        "T34",
        "dimensionless_mechanical_cue",
        "mechanical_cue_report.json",
        "T18_failure_4b_anisotropic_mechanics",
        "T18 Competing Failure #4b (anisotropic mechanical boundary-cueing & axis polarity)",
    ),
    (
        "t35",
        "T35",
        "dimensionless_shunt_redistribution",
        "shunt_redistribution_report.json",
        "T18_failure_3_shunt_edema",
        "T18 Competing Failure #3 (vascular/fluid dysfunction: circulatory shunting & edema)",
    ),
)

CHANNEL_COLUMNS = (
    "source_task",
    "tier",
    "channel",
    "requirement",
    "scope_or_compartment",
    "cadence",
    "calibration_required",
    "role_or_reason",
    "price",
)

TRACEABILITY_COLUMNS = (
    "failure_class_id",
    "failure_class_label",
    "verifying_tasks",
    "required_channels",
    "proven_insufficient_or_excluded_channels",
    "non_mutating_addendum_verified",
)


def _verify_upstream_bundle(bundle_dir: Path, expected_kind: str, report_name: str) -> tuple[dict, bytes, dict, bytes]:
    root = Path(bundle_dir)
    checked = verify_bundle(root, strict=True)
    if not checked["bytes_verified"]:
        raise InputError(f"Upstream {expected_kind} bundle failed strict verification: {'; '.join(checked['errors'])}")
    if checked["bundle_kind"] != expected_kind:
        raise InputError(
            f"Upstream bundle kind mismatch: expected {expected_kind!r}, got {checked['bundle_kind']!r}"
        )
    receipt, receipt_raw = read_json(root / "receipt.json")
    report_path = root / report_name
    if report_path.is_symlink() or not report_path.is_file():
        raise InputError(f"Upstream {expected_kind} bundle is missing {report_name}")
    report, report_raw = read_json(report_path)
    if report.get("result_kind") != expected_kind:
        raise InputError(f"Upstream report result_kind mismatch for {expected_kind}")
    if report.get("fixture_notice") != NOTICE:
        raise InputError(f"Upstream {expected_kind} lost the artificial-software notice")
    for flag in ("biological_measurements", "physiologically_calibrated", "human_gestation_prediction"):
        if report.get(flag) is not False:
            raise InputError(f"Upstream {expected_kind} must set {flag} to literal false")
    return receipt, receipt_raw, report, report_raw


def _channel_role(ch: dict) -> str:
    role = ch.get("role")
    if isinstance(role, str) and role.strip():
        return role.strip()
    parts = []
    if isinstance(ch.get("values"), list):
        parts.append("states=" + "/".join(str(v) for v in ch["values"]))
    if ch.get("independent_of_occupancy") is True:
        parts.append("independent of service occupancy")
    if ch.get("independent_of_operational_state") is True:
        parts.append("independent of station operational state")
    if ch.get("lumps_active_service_with_outage") is True:
        parts.append("lumps active service with outage (blind to queue vs outage)")
    if parts:
        return "; ".join(parts)
    raise InputError(f"Upstream channel {ch.get('channel')!r} lacks role/description fields")


def _check_unpriced_dict(value: object, label: str):
    """Reject any non-null price field anywhere inside an upstream payload."""
    if isinstance(value, dict):
        for key, item in value.items():
            lowered = key.lower()
            if lowered == "price" or lowered.endswith("_price"):
                if item is not None:
                    raise InputError(f"{label} contains non-null price field {key!r}: {item!r}")
            _check_unpriced_dict(item, label)
    elif isinstance(value, list):
        for item in value:
            _check_unpriced_dict(item, label)


def measurement_ledger(
    *,
    platform_dir: Path,
    t32_dir: Path,
    t33_dir: Path,
    t34_dir: Path,
    t35_dir: Path,
    output: Path,
) -> dict:
    """Verify T25 and T32-T35 bundles and publish one unpriced measurement-capability ledger."""
    _, p_rec_raw, p_rep, p_rep_raw = _verify_upstream_bundle(
        platform_dir, "dimensionless_platform_requirements", "platform_requirements_report.json",
    )
    if p_rep.get("price_totals_computed") is not False:
        raise InputError("Upstream T25 platform worksheet must set price_totals_computed to false")
    _check_unpriced_dict(p_rep, "T25 platform_requirements")

    line_items = p_rep.get("line_items")
    non_requirements = p_rep.get("non_requirements")
    if not isinstance(line_items, list) or not line_items:
        raise InputError("Upstream T25 platform worksheet has no required line_items")
    if not isinstance(non_requirements, list):
        raise InputError("Upstream T25 platform worksheet has invalid non_requirements")

    upstream_manifest = {
        "schema_version": 1,
        "upstream_bundles": {
            "T25": {
                "bundle_kind": "dimensionless_platform_requirements",
                "receipt_sha256": sha256(p_rec_raw),
                "report_file": "platform_requirements_report.json",
                "report_sha256": sha256(p_rep_raw),
                "consumed_t24_spec_sha256": p_rep["source_spec"]["report_sha256"],
            },
        },
    }

    channels_json: list[dict] = []
    channels_csv: list[dict] = []

    for item in line_items:
        if item.get("price") is not None:
            raise InputError(f"T25 channel {item.get('channel')!r} carries non-null price")
        rec = {
            "source_task": "T24/T25",
            "tier": "frozen_t24_t25_core",
            "channel": item["channel"],
            "requirement": "required",
            "scope_or_compartment": f"{item['compartment']} ({item['dmp']})",
            "cadence": item["sampling_cadence"],
            "calibration_required": True,
            "role_or_reason": item["capability_class"],
            "price": None,
        }
        channels_json.append(rec)
        channels_csv.append({**rec, "price": ""})

    for item in non_requirements:
        rec = {
            "source_task": "T24/T25",
            "tier": "frozen_t24_t25_core",
            "channel": item["channel"],
            "requirement": "non_requirement",
            "scope_or_compartment": f"{item['compartment']} ({item['dmp']})",
            "cadence": "",
            "calibration_required": False,
            "role_or_reason": f"{item['excluded_reason']}: {item['note']}",
            "price": None,
        }
        channels_json.append(rec)
        channels_csv.append({**rec, "price": ""})

    traceability_rows: list[dict] = [
        {
            "failure_class_id": "T18_failure_1_delivery_lag",
            "failure_class_label": "T18 Competing Failure #1 (internal delivery lag & wall accommodation)",
            "verifying_tasks": "T19,T20,T21,T22,T23,T24,T25",
            "required_channels": ",".join(item["channel"] for item in line_items),
            "proven_insufficient_or_excluded_channels": ",".join(
                item["channel"] for item in non_requirements
            ),
            "non_mutating_addendum_verified": True,
        },
    ]

    addendum_dirs = {
        "t32": t32_dir,
        "t33": t33_dir,
        "t34": t34_dir,
        "t35": t35_dir,
    }
    calibration_requirements: list[dict] = []

    for key, task_id, kind, report_name, failure_id, failure_label in ADDENDUM_SPECS:
        _, rec_raw, rep, rep_raw = _verify_upstream_bundle(addendum_dirs[key], kind, report_name)
        if rep.get("qualification_status") != "dimensionless_software_checks_passed":
            raise InputError(f"Upstream {task_id} bundle did not pass software qualification checks")
        if rep.get("counterexample_verified") is not True:
            raise InputError(f"Upstream {task_id} counterexample_verified must be literal true")
        addendum = rep.get("measurement_addendum")
        if not isinstance(addendum, dict):
            raise InputError(f"Upstream {task_id} is missing measurement_addendum")
        if addendum.get("mutates_t24_t25_architecture_discrimination_spec") is not False:
            raise InputError(f"Upstream {task_id} addendum must not mutate T24/T25")
        if addendum.get("calibration_required") is not True:
            raise InputError(f"Upstream {task_id} addendum must require calibration")
        if addendum.get("procurement_authorized") is not False:
            raise InputError(f"Upstream {task_id} addendum must set procurement_authorized to false")
        if addendum.get("total_price") is not None:
            raise InputError(f"Upstream {task_id} addendum total_price must be null")
        _check_unpriced_dict(addendum, f"{task_id} measurement_addendum")

        upstream_manifest["upstream_bundles"][task_id] = {
            "bundle_kind": kind,
            "receipt_sha256": sha256(rec_raw),
            "report_file": report_name,
            "report_sha256": sha256(rep_raw),
        }

        cadence = addendum["canonical_dimensionless_sampling_cadence"]
        scope = addendum["scope"]
        for req_text in addendum.get("calibration_requirements", []):
            calibration_requirements.append({"source_task": task_id, "requirement": req_text})

        req_names = []
        insuff_names = []
        for ch in addendum["channels"]:
            req = ch.get("requirement")
            if req not in {"required", "insufficient"}:
                raise InputError(f"Upstream {task_id} channel {ch.get('channel')!r} has invalid requirement {req!r}")
            if ch.get("price") is not None:
                raise InputError(f"Upstream {task_id} channel {ch.get('channel')!r} carries non-null price")
            if req == "required":
                req_names.append(ch["channel"])
            else:
                insuff_names.append(ch["channel"])
            rec = {
                "source_task": task_id,
                "tier": "operational_addendum",
                "channel": ch["channel"],
                "requirement": req,
                "scope_or_compartment": scope,
                "cadence": cadence,
                "calibration_required": req == "required",
                "role_or_reason": _channel_role(ch),
                "price": None,
            }
            channels_json.append(rec)
            channels_csv.append({**rec, "price": ""})

        traceability_rows.append({
            "failure_class_id": failure_id,
            "failure_class_label": failure_label,
            "verifying_tasks": task_id,
            "required_channels": ",".join(req_names),
            "proven_insufficient_or_excluded_channels": ",".join(insuff_names),
            "non_mutating_addendum_verified": True,
        })

    required_channels = [c for c in channels_json if c["requirement"] == "required"]
    excluded_or_insufficient = [c for c in channels_json if c["requirement"] != "required"]
    core_required = [c for c in required_channels if c["tier"] == "frozen_t24_t25_core"]
    addendum_required = [c for c in required_channels if c["tier"] == "operational_addendum"]

    manifest_raw = json_bytes(upstream_manifest)
    report = {
        "schema_version": 1,
        "notice": NOTICE,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "biological_validation_claim": False,
        "procurement_authorized": False,
        "price_totals_computed": False,
        "all_prices_null": all(c["price"] is None for c in channels_json),
        "t24_t25_core_unmutated": True,
        "counts": {
            "upstream_bundles_verified": len(upstream_manifest["upstream_bundles"]),
            "frozen_core_required_channels": len(core_required),
            "operational_addendum_required_channels": len(addendum_required),
            "required_channels_combined": len(required_channels),
            "excluded_or_insufficient_channels": len(excluded_or_insufficient),
            "competing_failure_classes_covered": len(traceability_rows),
        },
        "upstream_bundles": upstream_manifest["upstream_bundles"],
        "required_channels": required_channels,
        "excluded_or_insufficient_channels": excluded_or_insufficient,
        "competing_failure_traceability": traceability_rows,
        "calibration_requirements": calibration_requirements,
        "limits": [
            "Pure verification and consolidation rollup over existing dimensionless T25 and T32-T35 bundles; introduces no new physical or biological model.",
            "T24/T25's frozen three-channel architecture-discrimination core remains unmutated; T32-T35 operational addenda are preserved as separate non-mutating layers.",
            "Every channel price is null by construction; no monetary sum, budget, vendor quote, procurement route, or external engagement is computed or authorized.",
            "Every required channel needs specialist physical calibration before any hardware quotation or biological experiment; no biological or clinical gate advances.",
        ],
    }

    lines = [
        "# Consolidated unpriced measurement-capability ledger (T24/T25 + T32–T35)",
        "",
        NOTICE,
        "",
        f"- **Upstream strictly verified bundles:** `{report['counts']['upstream_bundles_verified']}` (T25, T32, T33, T34, T35)",
        f"- **Required channels:** `{report['counts']['required_channels_combined']}` "
        f"(`{report['counts']['frozen_core_required_channels']}` frozen T24/T25 core + "
        f"`{report['counts']['operational_addendum_required_channels']}` operational addendum channels)",
        f"- **Explicitly excluded / proven-insufficient channels:** `{report['counts']['excluded_or_insufficient_channels']}`",
        "- **Price discipline:** `all_prices_null = True`, `price_totals_computed = False`, `procurement_authorized = False`",
        "",
        "## Required channels (all prices null; calibration required)",
        "",
        "| Source | Tier | Channel | Cadence | Role | Price |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for ch in required_channels:
        lines.append(
            f"| {ch['source_task']} | {ch['tier']} | `{ch['channel']}` | "
            f"{ch['cadence']} | {ch['role_or_reason']} | `null` |"
        )
    lines.extend([
        "",
        "## Excluded and proven-insufficient channels",
        "",
        "| Source | Channel | Classification | Reason / blind spot |",
        "| --- | --- | --- | --- |",
    ])
    for ch in excluded_or_insufficient:
        lines.append(
            f"| {ch['source_task']} | `{ch['channel']}` | `{ch['requirement']}` | {ch['role_or_reason']} |"
        )
    lines.extend([
        "",
        "## T18 competing-failure & U10 traceability matrix",
        "",
        "| Failure class | Verifying tasks | Required channels | Insufficient / excluded |",
        "| --- | --- | --- | --- |",
    ])
    for row in traceability_rows:
        lines.append(
            f"| {row['failure_class_label']} | {row['verifying_tasks']} | "
            f"`{row['required_channels']}` | `{row['proven_insufficient_or_excluded_channels']}` |"
        )
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in report["limits"])

    files = {
        "upstream_receipts_manifest.json": manifest_raw,
        "consolidated_channels.csv": csv_bytes(list(CHANNEL_COLUMNS), channels_csv),
        "competing_failure_traceability.csv": csv_bytes(list(TRACEABILITY_COLUMNS), traceability_rows),
        "measurement_ledger_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    return publish_bundle(
        output,
        kind=RESULT_KIND,
        input_raw=manifest_raw,
        files=files,
        metadata={
            "biological_measurements": False,
            "physiologically_calibrated": False,
            "human_gestation_prediction": False,
            "procurement_authorized": False,
            "price_totals_computed": False,
            "n_upstream_bundles": len(upstream_manifest["upstream_bundles"]),
            "n_required_channels": len(required_channels),
            "n_insufficient_channels": len(excluded_or_insufficient),
        },
    )
