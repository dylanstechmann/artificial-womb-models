"""Phase-scoped consolidated unpriced dimensional measurement ledger across T36-T39.

Pure verification and consolidation module (zero new physics, differential
equations, or simulation models; honors Decision D24). Strictly verifies four
upstream receipt-backed synthetic dimensional Ovis aries bundles:
- T36 (``dimensional_ovine_partial_fetal_support``): conserved dimensional
  oxygen/CO2/pressure-flow foundation.
- T37 (``dimensional_ovine_support_extensions``): additive event-split R_u(t),
  conserved synthetic CO2 buffer partitioning, cerebral/visceral branches, and
  fetal umbilical bypass shunt.
- T38 (``dimensional_ovine_observability``): 4-world steady-state / matched-
  resistance observability counterexample (exact IEEE 754 binary64 bulk
  confounding for isoresistance redistribution and shunt vs membrane fouling).
- T39 (``dimensional_ovine_handoff_compatibility``): 4-world support-change
  handoff compatibility counterexample (transient handoff separation vs exact
  binary64 post-settle bulk identity).

Normalizes T38 (``channel_group``, ``resolves_confounded_pair``) and T39
(``group``, ``separator_pair``) unpriced channel tables into one phase-scoped
unpriced dimensional ledger while explicitly preserving cross-regime scoping —
notably that ``arterial_pressure_mmHg`` is required during T39's transient
handoff phase yet proven bulk-confounded (0.0 binary64 identical) during T38
steady-state and T39 post-settle phases.

Every channel price is explicitly ``null`` with zero monetary totals, zero
procurement authorization, zero clinical setpoints, and zero biological or
human-gestation claims.
"""
from __future__ import annotations

import csv
import io
import math
import re
from pathlib import Path

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, read_json, sha256
from .bundle_verification import verify_bundle
from .ovine_handoff_compatibility import (
    NOTICE as T39_NOTICE,
    RESULT_KIND as T39_KIND,
    UNPRICED_CHANNEL_COLUMNS as T39_CHANNEL_CSV_COLUMNS,
    WORLD_NAMES as T39_WORLD_NAMES,
)
from .ovine_observability import (
    NOTICE as T38_NOTICE,
    RESULT_KIND as T38_KIND,
    UNPRICED_CHANNEL_COLUMNS as T38_CHANNEL_CSV_COLUMNS,
    WORLD_NAMES as T38_WORLD_NAMES,
)
from .ovine_partial_support import (
    BLOOD_RESIDUALS as T36_BLOOD_RESIDUALS,
    GAS_RESIDUALS as T36_GAS_RESIDUALS,
    NOTICE as T36_NOTICE,
    QUALIFICATION_STATUS,
    RESULT_KIND as T36_KIND,
    SCOPE,
    SPECIES,
)
from .ovine_support_extensions import (
    BLOOD_RESIDUALS as T37_BLOOD_RESIDUALS,
    GAS_RESIDUALS as T37_GAS_RESIDUALS,
    NOTICE as T37_NOTICE,
    RESULT_KIND as T37_KIND,
)
from .visualizations import DIMENSIONAL_AXIS_UNITS

RESULT_KIND = "dimensional_measurement_ledger"  # SECRETS-GUARD-IGNORE: public bundle kind identifier, not a credential
NOTICE = (
    "Pure verification and phase-scoped unpriced measurement-ledger rollup over "
    "strictly verified synthetic dimensional Ovis aries bundles (T36-T39); zero "
    "new physics models, zero biological measurements or physiological calibration, "
    "zero human-gestation predictions, zero clinical setpoints, zero prices, and "
    "zero procurement authorization."
)

ALLOWED_REQUIREMENTS = frozenset({"required", "proven_insufficient_alone"})
ALLOWED_CHANNEL_GROUPS = frozenset({
    "bulk_boundary",
    "pre_remixing_exchange",
    "regional_do2",
    "transient",
})

CHANNEL_COLUMNS = (
    "source_task",
    "phase_regime",
    "channel",
    "unit",
    "channel_group",
    "requirement",
    "resolves_or_separates",
    "phase_scoping_status",
    "calibration_required",
    "price",
    "procurement_authorized",
    "clinical_setpoints",
    "rationale",
)

TRACEABILITY_COLUMNS = (
    "regime_id",
    "source_task",
    "phase_regime",
    "regime_label",
    "required_channels",
    "proven_insufficient_channels",
    "arterial_pressure_mmHg_status",
    "conservation_verified",
    "counterexample_or_witness_verified",
    "exact_binary64_bulk_confounding_witnessed",
)


_KEY_TOKEN_RE = re.compile(r"[^a-z0-9]+")


def _check_unpriced_dict(value: object, label: str) -> None:
    """Recursively reject any non-null price field anywhere inside an upstream payload."""
    if isinstance(value, dict):
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered == "price_totals_computed":
                if item is not False:
                    raise InputError(f"{label} contains non-false {key!r}: {item!r}")
            elif lowered == "all_prices_null":
                if item is not True:
                    raise InputError(f"{label} contains non-true {key!r}: {item!r}")
            else:
                tokens = _KEY_TOKEN_RE.split(lowered)
                if any(tok in {"price", "prices"} for tok in tokens):
                    if item is not None:
                        raise InputError(f"{label} contains non-null price field {key!r}: {item!r}")
            _check_unpriced_dict(item, label)
    elif isinstance(value, list):
        for item in value:
            _check_unpriced_dict(item, label)


def _require_nonbool_finite_float(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{label} must be a finite number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise InputError(f"{label} must be a finite number") from exc
    if not math.isfinite(result):
        raise InputError(f"{label} must be finite")
    return result


def _extract_channel_set(channel_sets: object, key: str, task_id: str) -> set[str]:
    if not isinstance(channel_sets, dict):
        raise InputError(f"Upstream {task_id} report is missing channel_sets object")
    raw = channel_sets.get(key)
    if not isinstance(raw, list) or not raw:
        raise InputError(f"Upstream {task_id} report is missing channel_sets.{key}")
    result: set[str] = set()
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise InputError(f"Upstream {task_id} channel_sets.{key} must contain non-empty strings")
        result.add(item)
    return result


def _extract_tolerances(input_config: dict, task_id: str) -> tuple[float, float]:
    tolerances = input_config.get("tolerances")
    if not isinstance(tolerances, dict):
        raise InputError(f"Upstream {task_id} input_config.json is missing tolerances")
    blood_tol = _require_nonbool_finite_float(
        tolerances.get("blood_conservation_mL"),
        f"{task_id} tolerances.blood_conservation_mL",
    )
    gas_tol = _require_nonbool_finite_float(
        tolerances.get("gas_conservation_mL"),
        f"{task_id} tolerances.gas_conservation_mL",
    )
    if not (1e-15 <= blood_tol <= 1e-3):
        raise InputError(f"Upstream {task_id} blood_conservation_mL tolerance out of bounds: {blood_tol!r}")
    if not (1e-15 <= gas_tol <= 1e-3):
        raise InputError(f"Upstream {task_id} gas_conservation_mL tolerance out of bounds: {gas_tol!r}")
    return blood_tol, gas_tol


def _verify_conservation_residuals(
    residuals: object,
    *,
    blood_keys: tuple[str, ...],
    gas_keys: tuple[str, ...],
    blood_tol: float,
    gas_tol: float,
    label: str,
) -> dict:
    if not isinstance(residuals, dict):
        raise InputError(f"{label} maximum_absolute_conservation_residuals_mL must be an object")
    expected_keys = set(blood_keys) | set(gas_keys)
    if set(residuals) != expected_keys:
        raise InputError(
            f"{label} conservation residual keys mismatch: expected {sorted(expected_keys)}, "
            f"got {sorted(residuals)}"
        )
    max_blood = 0.0
    for key in blood_keys:
        val = _require_nonbool_finite_float(residuals[key], f"{label} residual {key}")
        if val < 0.0 or val > blood_tol:
            raise InputError(
                f"{label} blood conservation residual {key}={val!r} exceeds tolerance {blood_tol!r}"
            )
        max_blood = max(max_blood, val)
    max_gas = 0.0
    for key in gas_keys:
        val = _require_nonbool_finite_float(residuals[key], f"{label} residual {key}")
        if val < 0.0 or val > gas_tol:
            raise InputError(
                f"{label} gas conservation residual {key}={val!r} exceeds tolerance {gas_tol!r}"
            )
        max_gas = max(max_gas, val)
    return {
        "max_blood_residual_mL": max_blood,
        "max_gas_residual_mL": max_gas,
        "blood_tolerance_mL": blood_tol,
        "gas_tolerance_mL": gas_tol,
        "within_tolerance": True,
    }


def _verify_upstream_bundle(
    bundle_dir: Path,
    *,
    task_id: str,
    expected_kind: str,
    report_name: str,
    expected_notice: str,
    require_procurement_flag: bool,
) -> tuple[dict, bytes, dict, bytes, dict, bytes]:
    root = Path(bundle_dir)
    if root.is_symlink() or not root.is_dir():
        raise InputError(f"Upstream {task_id} bundle directory must be a non-symlink directory")
    checked = verify_bundle(root, strict=True)
    if not checked["bytes_verified"]:
        raise InputError(
            f"Upstream {task_id} ({expected_kind}) bundle failed strict verification: "
            f"{'; '.join(checked['errors'])}"
        )
    if checked["bundle_kind"] != expected_kind:
        raise InputError(
            f"Upstream {task_id} bundle kind mismatch: expected {expected_kind!r}, "
            f"got {checked['bundle_kind']!r}"
        )

    receipt_path = root / "receipt.json"
    if receipt_path.is_symlink() or not receipt_path.is_file():
        raise InputError(f"Upstream {task_id} bundle is missing regular receipt.json")
    receipt, receipt_raw = read_json(receipt_path)
    outputs = receipt.get("outputs") if isinstance(receipt.get("outputs"), dict) else {}

    for required_file in (report_name, "input_config.json"):
        if required_file not in outputs:
            raise InputError(f"Upstream {task_id} receipt does not declare {required_file}")
        file_path = root / required_file
        if file_path.is_symlink() or not file_path.is_file():
            raise InputError(f"Upstream {task_id} bundle is missing regular {required_file}")

    report, report_raw = read_json(root / report_name)
    input_config, input_config_raw = read_json(root / "input_config.json")
    if receipt.get("input_sha256") != sha256(input_config_raw):
        raise InputError(f"Upstream {task_id} receipt input_sha256 disagrees with input_config.json")

    if type(report.get("schema_version")) is not int or report["schema_version"] != 1:
        raise InputError(f"Upstream {task_id} report schema_version must be integer 1")
    if report.get("result_kind") != expected_kind:
        raise InputError(f"Upstream {task_id} report result_kind mismatch for {expected_kind}")
    if report.get("fixture_notice") != expected_notice:
        raise InputError(f"Upstream {task_id} report lost the synthetic dimensional fixture notice")
    if report.get("species") != SPECIES or report.get("scope") != SCOPE:
        raise InputError(f"Upstream {task_id} report must declare species={SPECIES!r} and scope={SCOPE!r}")
    if report.get("qualification_status") != QUALIFICATION_STATUS:
        raise InputError(
            f"Upstream {task_id} qualification_status must be {QUALIFICATION_STATUS!r}, "
            f"got {report.get('qualification_status')!r}"
        )

    false_flags = (
        "biological_measurements",
        "physiologically_calibrated",
        "human_gestation_prediction",
        "clinical_setpoints",
    )
    for flag in false_flags:
        if report.get(flag) is not False:
            raise InputError(f"Upstream {task_id} report must set {flag} to literal false")

    if require_procurement_flag:
        if report.get("procurement_authorized") is not False:
            raise InputError(f"Upstream {task_id} report must set procurement_authorized to literal false")
        if report.get("dimensional_fixture") is not True:
            raise InputError(f"Upstream {task_id} report must set dimensional_fixture to literal true")
    elif "procurement_authorized" in report and report["procurement_authorized"] is not False:
        raise InputError(f"Upstream {task_id} report procurement_authorized must be literal false")

    if "biological_validation_claim" in report and report["biological_validation_claim"] is not False:
        raise InputError(f"Upstream {task_id} report biological_validation_claim must be literal false")

    metadata = receipt.get("metadata")
    if not isinstance(metadata, dict):
        raise InputError(f"Upstream {task_id} receipt metadata must be an object")
    if metadata.get("species") != SPECIES or metadata.get("scope") != SCOPE:
        raise InputError(f"Upstream {task_id} receipt metadata species/scope mismatch")
    if metadata.get("dimensional_fixture") is not True:
        raise InputError(f"Upstream {task_id} receipt metadata must set dimensional_fixture to literal true")
    if metadata.get("qualification_status") != QUALIFICATION_STATUS:
        raise InputError(f"Upstream {task_id} receipt metadata qualification_status mismatch")
    for flag in false_flags:
        if metadata.get(flag) is not False:
            raise InputError(f"Upstream {task_id} receipt metadata must set {flag} to literal false")
    if require_procurement_flag and metadata.get("procurement_authorized") is not False:
        raise InputError(f"Upstream {task_id} receipt metadata must set procurement_authorized to literal false")
    if "procurement_authorized" in metadata and metadata["procurement_authorized"] is not False:
        raise InputError(f"Upstream {task_id} receipt metadata procurement_authorized must be literal false")
    if "biological_validation_claim" in metadata and metadata["biological_validation_claim"] is not False:
        raise InputError(f"Upstream {task_id} receipt metadata biological_validation_claim must be literal false")

    if input_config.get("species") != SPECIES or input_config.get("scope") != SCOPE:
        raise InputError(f"Upstream {task_id} input_config.json species/scope mismatch")
    if input_config.get("fixture_notice") != expected_notice:
        raise InputError(f"Upstream {task_id} input_config.json lost the synthetic dimensional fixture notice")
    for flag in false_flags:
        if input_config.get(flag) is not False:
            raise InputError(f"Upstream {task_id} input_config.json must set {flag} to literal false")
    if require_procurement_flag and input_config.get("procurement_authorized") is not False:
        raise InputError(f"Upstream {task_id} input_config.json must set procurement_authorized to literal false")
    if "procurement_authorized" in input_config and input_config["procurement_authorized"] is not False:
        raise InputError(f"Upstream {task_id} input_config.json procurement_authorized must be literal false")
    if (
        "biological_validation_claim" in input_config
        and input_config["biological_validation_claim"] is not False
    ):
        raise InputError(f"Upstream {task_id} input_config.json biological_validation_claim must be literal false")

    _check_unpriced_dict(report, f"{task_id} {report_name}")
    _check_unpriced_dict(receipt, f"{task_id} receipt.json")
    _check_unpriced_dict(input_config, f"{task_id} input_config.json")
    return receipt, receipt_raw, report, report_raw, input_config, input_config_raw


def _verify_and_normalize_channels(
    *,
    root: Path,
    receipt: dict,
    catalog: object,
    csv_name: str,
    csv_columns: tuple[str, ...],
    group_key: str,
    pair_key: str,
    mutation_guard_key: str,
    task_id: str,
    required_phase_regime: str,
    insufficient_phase_regime: str,
) -> tuple[list[dict], bytes]:
    if not isinstance(catalog, dict):
        raise InputError(f"Upstream {task_id} is missing unpriced channel catalog object")
    if "total_price" not in catalog or catalog["total_price"] is not None:
        raise InputError(f"Upstream {task_id} catalog must explicitly declare total_price as null")
    if catalog.get("price_totals_computed") is not False:
        raise InputError(f"Upstream {task_id} catalog price_totals_computed must be literal false")
    if catalog.get("procurement_authorized") is not False:
        raise InputError(f"Upstream {task_id} catalog procurement_authorized must be literal false")
    if catalog.get("clinical_setpoints") is not False:
        raise InputError(f"Upstream {task_id} catalog clinical_setpoints must be literal false")
    if catalog.get("calibration_required") is not True:
        raise InputError(f"Upstream {task_id} catalog calibration_required must be literal true")
    if catalog.get(mutation_guard_key) is not False:
        raise InputError(f"Upstream {task_id} catalog {mutation_guard_key} must be literal false")
    _check_unpriced_dict(catalog, f"{task_id} channel catalog")

    raw_channels = catalog.get("channels")
    if not isinstance(raw_channels, list) or not raw_channels:
        raise InputError(f"Upstream {task_id} channel catalog must contain a non-empty channels list")

    outputs = receipt.get("outputs", {})
    if csv_name not in outputs:
        raise InputError(f"Upstream {task_id} receipt does not declare {csv_name}")
    csv_path = root / csv_name
    if csv_path.is_symlink() or not csv_path.is_file():
        raise InputError(f"Upstream {task_id} bundle is missing regular {csv_name}")
    csv_raw = csv_path.read_bytes()
    try:
        csv_text = csv_raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InputError(f"Upstream {task_id} {csv_name} must be valid UTF-8") from exc
    reader = csv.DictReader(io.StringIO(csv_text, newline=""))
    if reader.fieldnames != list(csv_columns):
        raise InputError(
            f"Upstream {task_id} {csv_name} columns mismatch: expected {list(csv_columns)}, "
            f"got {reader.fieldnames}"
        )
    csv_rows = list(reader)
    if len(csv_rows) != len(raw_channels):
        raise InputError(
            f"Upstream {task_id} {csv_name} row count ({len(csv_rows)}) does not match "
            f"JSON catalog ({len(raw_channels)})"
        )

    seen_channels: set[str] = set()
    normalized: list[dict] = []
    for idx, (entry, csv_row) in enumerate(zip(raw_channels, csv_rows)):
        if not isinstance(entry, dict):
            raise InputError(f"Upstream {task_id} channel[{idx}] must be an object")
        channel = entry.get("channel")
        if not isinstance(channel, str) or not channel.strip():
            raise InputError(f"Upstream {task_id} channel[{idx}] has invalid channel name")
        if channel in seen_channels:
            raise InputError(f"Upstream {task_id} channel catalog contains duplicate channel {channel!r}")
        seen_channels.add(channel)

        expected_unit = DIMENSIONAL_AXIS_UNITS.get(channel)
        unit = entry.get("unit")
        if expected_unit is None or unit != expected_unit:
            raise InputError(
                f"Upstream {task_id} channel {channel!r} unit mismatch: expected {expected_unit!r}, got {unit!r}"
            )

        group = entry.get(group_key)
        if not isinstance(group, str) or group not in ALLOWED_CHANNEL_GROUPS:
            raise InputError(f"Upstream {task_id} channel {channel!r} has invalid {group_key}={group!r}")

        requirement = entry.get("requirement")
        if requirement not in ALLOWED_REQUIREMENTS:
            raise InputError(
                f"Upstream {task_id} channel {channel!r} has invalid requirement {requirement!r}"
            )

        pair_desc = entry.get(pair_key)
        if not isinstance(pair_desc, str) or not pair_desc.strip():
            raise InputError(f"Upstream {task_id} channel {channel!r} is missing {pair_key}")

        cal_req = entry.get("calibration_required")
        if not isinstance(cal_req, bool):
            raise InputError(f"Upstream {task_id} channel {channel!r} calibration_required must be boolean")
        if requirement == "required" and cal_req is not True:
            raise InputError(f"Upstream {task_id} required channel {channel!r} must require calibration")

        if "price" not in entry or entry["price"] is not None:
            raise InputError(f"Upstream {task_id} channel {channel!r} must explicitly declare price as null")
        if entry.get("procurement_authorized") is not False:
            raise InputError(f"Upstream {task_id} channel {channel!r} procurement_authorized must be literal false")
        if entry.get("clinical_setpoints") is not False:
            raise InputError(f"Upstream {task_id} channel {channel!r} clinical_setpoints must be literal false")

        rationale = entry.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip():
            raise InputError(f"Upstream {task_id} channel {channel!r} is missing rationale")

        # Reject malformed CSV rows (extra trailing columns or truncated rows).
        if None in csv_row or any(val is None for val in csv_row.values()):
            raise InputError(
                f"Upstream {task_id} {csv_name} row {idx + 1} has wrong column count"
            )

        # Cross-check CSV row against JSON row and enforce null price in CSV too.
        if (
            csv_row.get("channel") != channel
            or csv_row.get("unit") != unit
            or csv_row.get(group_key) != group
            or csv_row.get("requirement") != requirement
            or csv_row.get(pair_key) != pair_desc
            or csv_row.get("calibration_required") != str(cal_req)
            or csv_row.get("procurement_authorized") != "False"
            or csv_row.get("clinical_setpoints") != "False"
            or csv_row.get("rationale") != rationale
        ):
            raise InputError(
                f"Upstream {task_id} {csv_name} row for {channel!r} disagrees with JSON report catalog"
            )
        csv_price = (csv_row.get("price") or "").strip().lower()
        if csv_price not in {"", "null"}:
            raise InputError(
                f"Upstream {task_id} {csv_name} row for {channel!r} carries non-null price {csv_row.get('price')!r}"
            )

        phase_regime = required_phase_regime if requirement == "required" else insufficient_phase_regime
        normalized.append({
            "source_task": task_id,
            "phase_regime": phase_regime,
            "channel": channel,
            "unit": unit,
            "channel_group": group,
            "requirement": requirement,
            "resolves_or_separates": pair_desc.strip(),
            "phase_scoping_status": "",
            "calibration_required": cal_req,
            "price": None,
            "procurement_authorized": False,
            "clinical_setpoints": False,
            "rationale": rationale.strip(),
        })

    return normalized, csv_raw


def _verify_world_residuals(
    worlds: object,
    *,
    expected_world_names: tuple[str, ...],
    blood_tol: float,
    gas_tol: float,
    task_id: str,
) -> dict:
    if not isinstance(worlds, dict):
        raise InputError(f"Upstream {task_id} report must contain a worlds object")
    if set(worlds) != set(expected_world_names):
        raise InputError(
            f"Upstream {task_id} worlds mismatch: expected {list(expected_world_names)}, "
            f"got {sorted(worlds)}"
        )
    max_blood = 0.0
    max_gas = 0.0
    for world_name in expected_world_names:
        world = worlds[world_name]
        if not isinstance(world, dict):
            raise InputError(f"Upstream {task_id} world {world_name!r} must be an object")
        summary = _verify_conservation_residuals(
            world.get("maximum_absolute_conservation_residuals_mL"),
            blood_keys=T37_BLOOD_RESIDUALS,
            gas_keys=T37_GAS_RESIDUALS,
            blood_tol=blood_tol,
            gas_tol=gas_tol,
            label=f"{task_id}:{world_name}",
        )
        max_blood = max(max_blood, summary["max_blood_residual_mL"])
        max_gas = max(max_gas, summary["max_gas_residual_mL"])
    return {
        "worlds_checked": len(expected_world_names),
        "max_blood_residual_mL": max_blood,
        "max_gas_residual_mL": max_gas,
        "blood_tolerance_mL": blood_tol,
        "gas_tolerance_mL": gas_tol,
        "within_tolerance": True,
    }


def _check_output_outside_inputs(output: Path, input_dirs: tuple[Path, ...]) -> None:
    out_abs = Path(output).absolute()
    if out_abs.exists() or out_abs.is_symlink():
        raise InputError(f"Output already exists: {out_abs}")
    out_resolved = out_abs.resolve(strict=False)
    for src_dir in input_dirs:
        if src_dir.is_symlink() or not src_dir.is_dir():
            continue
        src_resolved = src_dir.resolve()
        try:
            out_resolved.relative_to(src_resolved)
        except ValueError:
            continue
        raise InputError("Write dimensional-measurement-ledger output outside upstream bundle directories")


def dimensional_measurement_ledger(
    *,
    t36_dir: Path,
    t37_dir: Path,
    t38_dir: Path,
    t39_dir: Path,
    output: Path,
) -> dict:
    """Strictly verify T36-T39 bundles and publish one phase-scoped unpriced dimensional ledger."""
    t36_path = Path(t36_dir)
    t37_path = Path(t37_dir)
    t38_path = Path(t38_dir)
    t39_path = Path(t39_dir)
    _check_output_outside_inputs(Path(output), (t36_path, t37_path, t38_path, t39_path))

    # 1. Strictly verify T36 foundational dimensional ovine core
    _, t36_rec_raw, t36_rep, t36_rep_raw, t36_cfg, t36_cfg_raw = _verify_upstream_bundle(
        t36_path,
        task_id="T36",
        expected_kind=T36_KIND,
        report_name="ovine_partial_support_report.json",
        expected_notice=T36_NOTICE,
        require_procurement_flag=False,
    )
    t36_btol, t36_gtol = _extract_tolerances(t36_cfg, "T36")
    t36_conservation = _verify_conservation_residuals(
        t36_rep.get("maximum_absolute_conservation_residuals_mL"),
        blood_keys=T36_BLOOD_RESIDUALS,
        gas_keys=T36_GAS_RESIDUALS,
        blood_tol=t36_btol,
        gas_tol=t36_gtol,
        label="T36",
    )

    # 2. Strictly verify T37 additive dimensional ovine extensions
    _, t37_rec_raw, t37_rep, t37_rep_raw, t37_cfg, t37_cfg_raw = _verify_upstream_bundle(
        t37_path,
        task_id="T37",
        expected_kind=T37_KIND,
        report_name="ovine_support_extensions_report.json",
        expected_notice=T37_NOTICE,
        require_procurement_flag=False,
    )
    t37_btol, t37_gtol = _extract_tolerances(t37_cfg, "T37")
    t37_conservation = _verify_conservation_residuals(
        t37_rep.get("maximum_absolute_conservation_residuals_mL"),
        blood_keys=T37_BLOOD_RESIDUALS,
        gas_keys=T37_GAS_RESIDUALS,
        blood_tol=t37_btol,
        gas_tol=t37_gtol,
        label="T37",
    )

    # 3. Strictly verify T38 4-world dimensional ovine observability counterexample
    t38_rec, t38_rec_raw, t38_rep, t38_rep_raw, t38_cfg, t38_cfg_raw = _verify_upstream_bundle(
        t38_path,
        task_id="T38",
        expected_kind=T38_KIND,
        report_name="ovine_observability_report.json",
        expected_notice=T38_NOTICE,
        require_procurement_flag=True,
    )
    if t38_rep.get("counterexample_verified") is not True:
        raise InputError("Upstream T38 counterexample_verified must be literal true")
    t38_btol, t38_gtol = _extract_tolerances(t38_cfg, "T38")
    t38_conservation = _verify_world_residuals(
        t38_rep.get("worlds"),
        expected_world_names=T38_WORLD_NAMES,
        blood_tol=t38_btol,
        gas_tol=t38_gtol,
        task_id="T38",
    )
    t38_witnesses = t38_rep.get("exact_binary64_witnesses")
    if not isinstance(t38_witnesses, dict):
        raise InputError("Upstream T38 report is missing exact_binary64_witnesses")
    if t38_witnesses.get("binary64_exact_confounding_verified") is not True:
        raise InputError("Upstream T38 binary64_exact_confounding_verified must be literal true")
    t38_iso_bulk = _require_nonbool_finite_float(
        t38_witnesses.get("isoresistance_redistribution_bulk_max_diff"),
        "T38 isoresistance_redistribution_bulk_max_diff",
    )
    t38_iso_pre = _require_nonbool_finite_float(
        t38_witnesses.get("isoresistance_redistribution_pre_remixing_max_diff"),
        "T38 isoresistance_redistribution_pre_remixing_max_diff",
    )
    t38_iso_cer = _require_nonbool_finite_float(
        t38_witnesses.get("isoresistance_redistribution_cerebral_do2_max_diff"),
        "T38 isoresistance_redistribution_cerebral_do2_max_diff",
    )
    t38_shunt_bulk = _require_nonbool_finite_float(
        t38_witnesses.get("shunt_vs_fouling_bulk_max_diff"),
        "T38 shunt_vs_fouling_bulk_max_diff",
    )
    t38_shunt_reg = _require_nonbool_finite_float(
        t38_witnesses.get("shunt_vs_fouling_regional_do2_max_diff"),
        "T38 shunt_vs_fouling_regional_do2_max_diff",
    )
    t38_shunt_o2 = _require_nonbool_finite_float(
        t38_witnesses.get("shunt_vs_fouling_effective_umbilical_o2_max_diff"),
        "T38 shunt_vs_fouling_effective_umbilical_o2_max_diff",
    )
    t38_shunt_q = _require_nonbool_finite_float(
        t38_witnesses.get("shunt_vs_fouling_effective_exchange_flow_max_diff"),
        "T38 shunt_vs_fouling_effective_exchange_flow_max_diff",
    )
    if t38_iso_bulk != 0.0 or t38_shunt_bulk != 0.0 or t38_iso_pre != 0.0 or t38_shunt_reg != 0.0:
        raise InputError("Upstream T38 exact confounding witnesses must be exact binary64 0.0")
    t38_exp = t38_cfg.get("observability_experiment")
    if not isinstance(t38_exp, dict):
        raise InputError("Upstream T38 input_config.json is missing observability_experiment")
    t38_sep_tol = _require_nonbool_finite_float(
        t38_exp.get("separation_threshold"),
        "T38 separation_threshold",
    )
    if not (1e-12 <= t38_sep_tol <= 1.0):
        raise InputError(f"Upstream T38 separation_threshold out of bounds: {t38_sep_tol!r}")
    if t38_iso_cer <= t38_sep_tol or t38_shunt_o2 <= t38_sep_tol or t38_shunt_q <= t38_sep_tol:
        raise InputError("Upstream T38 separating witnesses must exceed separation_threshold")

    t38_sep = t38_rep.get("pairwise_separation_counts")
    if not isinstance(t38_sep, dict):
        raise InputError("Upstream T38 report is missing pairwise_separation_counts")
    expected_t38_sep = {
        "total_world_pairs": 6,
        "bulk_and_circuit_boundary_only": 4,
        "bulk_plus_regional_do2": 5,
        "bulk_plus_pre_remixing_exchange": 5,
        "combined_regional_do2_and_pre_remixing_exchange": 6,
    }
    for sep_key, expected_count in expected_t38_sep.items():
        observed = t38_sep.get(sep_key)
        if type(observed) is not int or observed != expected_count:
            raise InputError(
                f"Upstream T38 pairwise_separation_counts failed expected 4/5/5/6 witness: {t38_sep!r}"
            )

    t38_bulk_set = _extract_channel_set(t38_rep.get("channel_sets"), "bulk_and_circuit_boundary", "T38")

    t38_channels, t38_csv_raw = _verify_and_normalize_channels(
        root=t38_path,
        receipt=t38_rec,
        catalog=t38_rep.get("unpriced_dimensional_channels"),
        csv_name="unpriced_dimensional_channels.csv",
        csv_columns=T38_CHANNEL_CSV_COLUMNS,
        group_key="channel_group",
        pair_key="resolves_confounded_pair",
        mutation_guard_key="mutates_t24_t25_or_t36_t37",
        task_id="T38",
        required_phase_regime="steady_state_observability",
        insufficient_phase_regime="steady_state_observability",
    )

    # 4. Strictly verify T39 4-world dimensional ovine handoff-compatibility counterexample
    t39_rec, t39_rec_raw, t39_rep, t39_rep_raw, t39_cfg, t39_cfg_raw = _verify_upstream_bundle(
        t39_path,
        task_id="T39",
        expected_kind=T39_KIND,
        report_name="ovine_handoff_compatibility_report.json",
        expected_notice=T39_NOTICE,
        require_procurement_flag=True,
    )
    if t39_rep.get("counterexample_verified") is not True:
        raise InputError("Upstream T39 counterexample_verified must be literal true")
    if (
        "compatibility_counterexample_verified" in t39_rep
        and t39_rep["compatibility_counterexample_verified"] is not True
    ):
        raise InputError("Upstream T39 compatibility_counterexample_verified must be literal true when present")
    t39_btol, t39_gtol = _extract_tolerances(t39_cfg, "T39")
    t39_conservation = _verify_world_residuals(
        t39_rep.get("worlds"),
        expected_world_names=T39_WORLD_NAMES,
        blood_tol=t39_btol,
        gas_tol=t39_gtol,
        task_id="T39",
    )
    t39_compat = t39_rep.get("compatibility")
    if not isinstance(t39_compat, dict):
        raise InputError("Upstream T39 report is missing compatibility summary")
    if (
        t39_compat.get("final_state_identical") is not True
        or t39_compat.get("post_settle_bulk_exact_zero") is not True
    ):
        raise InputError("Upstream T39 compatibility must confirm final_state_identical and post_settle_bulk_exact_zero")
    t39_ref_world = t39_rep.get("reference_world")
    if t39_ref_world != "staged_change":
        raise InputError(f"Upstream T39 reference_world must be 'staged_change', got {t39_ref_world!r}")
    t39_non_staged = [w for w in T39_WORLD_NAMES if w != t39_ref_world]
    t39_within = t39_compat.get("within_tolerance")
    t39_separated = t39_compat.get("separated_from_reference")
    if (
        not isinstance(t39_within, dict)
        or t39_within.get(t39_ref_world) is not True
        or any(t39_within.get(w) is not False for w in t39_non_staged)
    ):
        raise InputError("Upstream T39 compatibility.within_tolerance must pass staged_change and fail all non-staged worlds")
    if (
        not isinstance(t39_separated, dict)
        or t39_separated.get(t39_ref_world) is not False
        or any(t39_separated.get(w) is not True for w in t39_non_staged)
    ):
        raise InputError("Upstream T39 compatibility.separated_from_reference must separate all non-staged worlds")

    t39_witnesses = t39_rep.get("exact_binary64_witnesses")
    if not isinstance(t39_witnesses, dict):
        raise InputError("Upstream T39 report is missing exact_binary64_witnesses")
    if (
        t39_witnesses.get("post_settle_bulk_pairs_exact_zero") is not True
        or t39_witnesses.get("final_rows_bit_identical") is not True
        or t39_witnesses.get("staged_within_tolerance") is not True
        or t39_witnesses.get("non_staged_worlds_violating_tolerance") != t39_non_staged
        or t39_witnesses.get("separated_worlds") != t39_non_staged
    ):
        raise InputError("Upstream T39 exact_binary64_witnesses did not confirm settled-identity counterexample")
    t39_post_bulk = _require_nonbool_finite_float(
        t39_witnesses.get("post_settle_bulk_max_diff"),
        "T39 post_settle_bulk_max_diff",
    )
    if t39_post_bulk != 0.0:
        raise InputError("Upstream T39 post_settle_bulk_max_diff must be exact binary64 0.0")

    t39_bulk_set = _extract_channel_set(t39_rep.get("channel_sets"), "bulk_and_circuit_boundary", "T39")

    t39_channels, t39_csv_raw = _verify_and_normalize_channels(
        root=t39_path,
        receipt=t39_rec,
        catalog=t39_rep.get("unpriced_handoff_channels"),
        csv_name="unpriced_handoff_channels.csv",
        csv_columns=T39_CHANNEL_CSV_COLUMNS,
        group_key="group",
        pair_key="separator_pair",
        mutation_guard_key="mutates_t36_t37_or_t38",
        task_id="T39",
        required_phase_regime="handoff_transient",
        insufficient_phase_regime="post_settle",
    )

    # 5. Annotate cross-regime phase scoping explicitly (especially arterial_pressure_mmHg)
    t38_required_names = [c["channel"] for c in t38_channels if c["requirement"] == "required"]
    t38_insuff_names = [c["channel"] for c in t38_channels if c["requirement"] == "proven_insufficient_alone"]
    t39_required_names = [c["channel"] for c in t39_channels if c["requirement"] == "required"]
    t39_insuff_names = [c["channel"] for c in t39_channels if c["requirement"] == "proven_insufficient_alone"]

    t38_req_set = set(t38_required_names)
    t38_insuff_set = set(t38_insuff_names)
    t39_req_set = set(t39_required_names)
    t39_insuff_set = set(t39_insuff_names)

    t38_req_groups = {c["channel_group"] for c in t38_channels if c["requirement"] == "required"}
    if not {"regional_do2", "pre_remixing_exchange"} <= t38_req_groups:
        raise InputError(
            "Upstream T38 must classify required channels across both regional_do2 and pre_remixing_exchange"
        )
    if not t38_insuff_set or not (t38_insuff_set <= t38_bulk_set):
        raise InputError(
            "Upstream T38 proven_insufficient_alone channels must be non-empty and lie within bulk_and_circuit_boundary"
        )
    if t38_req_set & t38_bulk_set:
        raise InputError(
            f"Upstream T38 cannot classify bulk-confounded channel(s) as required: {sorted(t38_req_set & t38_bulk_set)}"
        )
    if not t39_insuff_set or not (t39_insuff_set <= t39_bulk_set):
        raise InputError(
            "Upstream T39 proven_insufficient_alone channels must be non-empty and lie within bulk_and_circuit_boundary"
        )

    if "arterial_pressure_mmHg" not in t39_req_set:
        raise InputError("Upstream T39 must classify arterial_pressure_mmHg as required during handoff_transient")
    if "arterial_pressure_mmHg" not in t38_bulk_set or "arterial_pressure_mmHg" not in t39_bulk_set:
        raise InputError("Upstream T38 and T39 must include arterial_pressure_mmHg in bulk_and_circuit_boundary")

    consolidated_channels = t38_channels + t39_channels
    dual_role_channels: list[dict] = []
    seen_dual: set[str] = set()

    for rec in consolidated_channels:
        ch = rec["channel"]
        if rec["requirement"] == "required":
            in_bulk_confounded = (
                rec["source_task"] == "T39"
                and ch in t38_bulk_set
                and ch in t39_bulk_set
                and ch not in t38_req_set
            )
            if in_bulk_confounded:
                rec["phase_scoping_status"] = "phase_scoped_dual_role"
                if ch not in seen_dual:
                    seen_dual.add(ch)
                    dual_role_channels.append({
                        "channel": ch,
                        "unit": rec["unit"],
                        "required_phase_regimes": ["T39:handoff_transient"],
                        "proven_bulk_confounded_phase_regimes": [
                            "T38:steady_state_observability",
                            "T39:post_settle",
                        ],
                        "t38_isoresistance_bulk_max_abs_diff": t38_iso_bulk,
                        "t38_shunt_vs_fouling_bulk_max_abs_diff": t38_shunt_bulk,
                        "t39_post_settle_bulk_max_abs_diff": t39_post_bulk,
                        "exact_binary64_confounded_outside_transient": True,
                        "price": None,
                        "calibration_required": True,
                        "scoping_summary": (
                            f"{ch} is required during T39's transient handoff phase to capture "
                            "peak pressure load across staged, abrupt, late, and overshoot schedules, "
                            "yet is proven bulk-confounded (0.0 binary64 identical) during T38 "
                            "steady-state observability (both confounded failure pairs) and T39 "
                            "post-settle phases (all 6 world pairs)."
                        ),
                    })
            elif ch in t38_req_set and ch in t39_req_set:
                rec["phase_scoping_status"] = "required_across_steady_state_and_handoff"
            elif ch in t38_req_set:
                rec["phase_scoping_status"] = "required_in_t38_steady_state"
            else:
                rec["phase_scoping_status"] = "required_in_t39_handoff_transient"
        else:
            rec["phase_scoping_status"] = "proven_insufficient_alone"

    # Build deduplicated unique-channel summaries preserving deterministic first-seen order
    unique_required: list[dict] = []
    req_by_name: dict[str, dict] = {}
    for rec in consolidated_channels:
        if rec["requirement"] != "required":
            continue
        ch = rec["channel"]
        tag = f"{rec['source_task']}:{rec['phase_regime']}"
        if ch not in req_by_name:
            summary = {
                "channel": ch,
                "unit": rec["unit"],
                "channel_groups": [rec["channel_group"]],
                "required_in_regimes": [tag],
                "bulk_confounded_in_regimes": (
                    ["T38:steady_state_observability", "T39:post_settle"]
                    if rec["phase_scoping_status"] == "phase_scoped_dual_role"
                    else []
                ),
                "phase_scoping_status": rec["phase_scoping_status"],
                "calibration_required": True,
                "price": None,
                "procurement_authorized": False,
                "clinical_setpoints": False,
            }
            req_by_name[ch] = summary
            unique_required.append(summary)
        else:
            if rec["channel_group"] not in req_by_name[ch]["channel_groups"]:
                req_by_name[ch]["channel_groups"].append(rec["channel_group"])
            if tag not in req_by_name[ch]["required_in_regimes"]:
                req_by_name[ch]["required_in_regimes"].append(tag)

    unique_insufficient: list[dict] = []
    insuff_by_name: dict[str, dict] = {}
    for rec in consolidated_channels:
        if rec["requirement"] != "proven_insufficient_alone":
            continue
        ch = rec["channel"]
        tag = f"{rec['source_task']}:{rec['phase_regime']}"
        if ch not in insuff_by_name:
            summary = {
                "channel": ch,
                "unit": rec["unit"],
                "channel_group": rec["channel_group"],
                "proven_insufficient_in_regimes": [tag],
                "price": None,
                "procurement_authorized": False,
                "clinical_setpoints": False,
            }
            insuff_by_name[ch] = summary
            unique_insufficient.append(summary)
        else:
            if tag not in insuff_by_name[ch]["proven_insufficient_in_regimes"]:
                insuff_by_name[ch]["proven_insufficient_in_regimes"].append(tag)

    # Build 5-row phase/regime traceability table spanning T36, T37, T38, T39 handoff, and T39 post-settle
    traceability_rows = [
        {
            "regime_id": "T36_dimensional_core_foundation",
            "source_task": "T36",
            "phase_regime": "foundational_core",
            "regime_label": "Synthetic dimensional Ovis aries oxygen/CO2/pressure-flow foundation (conserved RK4)",
            "required_channels": "",
            "proven_insufficient_channels": "",
            "arterial_pressure_mmHg_status": "core_state_output_no_counterexample",
            "conservation_verified": True,
            "counterexample_or_witness_verified": True,
            "exact_binary64_bulk_confounding_witnessed": False,
        },
        {
            "regime_id": "T37_dimensional_extensions_foundation",
            "source_task": "T37",
            "phase_regime": "foundational_extensions",
            "regime_label": "Event-split R_u(t), synthetic CO2 buffer, cerebral/visceral branches & fetal bypass shunt",
            "required_channels": "",
            "proven_insufficient_channels": "",
            "arterial_pressure_mmHg_status": "extension_state_output_no_counterexample",
            "conservation_verified": True,
            "counterexample_or_witness_verified": True,
            "exact_binary64_bulk_confounding_witnessed": False,
        },
        {
            "regime_id": "T38_steady_state_observability",
            "source_task": "T38",
            "phase_regime": "steady_state_observability",
            "regime_label": "4-world matched-resistance observability (isoresistance swap & shunt vs membrane fouling)",
            "required_channels": ",".join(t38_required_names),
            "proven_insufficient_channels": ",".join(t38_insuff_names),
            "arterial_pressure_mmHg_status": "proven_bulk_confounded_0.0_binary64_identical",
            "conservation_verified": True,
            "counterexample_or_witness_verified": True,
            "exact_binary64_bulk_confounding_witnessed": True,
        },
        {
            "regime_id": "T39_handoff_transient",
            "source_task": "T39",
            "phase_regime": "handoff_transient",
            "regime_label": "4-world support-change transient handoff phase (staged vs abrupt/late/overshoot R_u schedule)",
            "required_channels": ",".join(t39_required_names),
            "proven_insufficient_channels": "",
            "arterial_pressure_mmHg_status": "required_transient_separator",
            "conservation_verified": True,
            "counterexample_or_witness_verified": True,
            "exact_binary64_bulk_confounding_witnessed": False,
        },
        {
            "regime_id": "T39_post_settle",
            "source_task": "T39",
            "phase_regime": "post_settle",
            "regime_label": "4-world post-settle phase (identical final R_u & common post-settle seed; hides handoff history)",
            "required_channels": "",
            "proven_insufficient_channels": ",".join(t39_insuff_names),
            "arterial_pressure_mmHg_status": "proven_bulk_confounded_0.0_binary64_identical",
            "conservation_verified": True,
            "counterexample_or_witness_verified": True,
            "exact_binary64_bulk_confounding_witnessed": True,
        },
    ]

    upstream_manifest = {
        "schema_version": 1,
        "upstream_bundles": {
            "T36": {
                "bundle_kind": T36_KIND,
                "receipt_sha256": sha256(t36_rec_raw),
                "report_file": "ovine_partial_support_report.json",
                "report_sha256": sha256(t36_rep_raw),
                "input_config_sha256": sha256(t36_cfg_raw),
            },
            "T37": {
                "bundle_kind": T37_KIND,
                "receipt_sha256": sha256(t37_rec_raw),
                "report_file": "ovine_support_extensions_report.json",
                "report_sha256": sha256(t37_rep_raw),
                "input_config_sha256": sha256(t37_cfg_raw),
            },
            "T38": {
                "bundle_kind": T38_KIND,
                "receipt_sha256": sha256(t38_rec_raw),
                "report_file": "ovine_observability_report.json",
                "report_sha256": sha256(t38_rep_raw),
                "input_config_sha256": sha256(t38_cfg_raw),
                "channel_csv_file": "unpriced_dimensional_channels.csv",
                "channel_csv_sha256": sha256(t38_csv_raw),
            },
            "T39": {
                "bundle_kind": T39_KIND,
                "receipt_sha256": sha256(t39_rec_raw),
                "report_file": "ovine_handoff_compatibility_report.json",
                "report_sha256": sha256(t39_rep_raw),
                "input_config_sha256": sha256(t39_cfg_raw),
                "channel_csv_file": "unpriced_handoff_channels.csv",
                "channel_csv_sha256": sha256(t39_csv_raw),
            },
        },
    }
    manifest_raw = json_bytes(upstream_manifest)

    required_entries = [c for c in consolidated_channels if c["requirement"] == "required"]
    insufficient_entries = [c for c in consolidated_channels if c["requirement"] == "proven_insufficient_alone"]

    report = {
        "schema_version": 1,
        "notice": NOTICE,
        "fixture_notice": NOTICE,
        "result_kind": RESULT_KIND,
        "species": SPECIES,
        "scope": SCOPE,
        "dimensional_fixture": True,
        "zero_new_physics_models": True,
        "upstream_bundles_unmutated": True,
        "biological_measurements": False,
        "physiologically_calibrated": False,
        "human_gestation_prediction": False,
        "biological_validation_claim": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "price_totals_computed": False,
        "all_prices_null": all(c["price"] is None for c in consolidated_channels),
        "counts": {
            "upstream_bundles_verified": len(upstream_manifest["upstream_bundles"]),
            "normalized_channel_entries": len(consolidated_channels),
            "required_channel_entries": len(required_entries),
            "proven_insufficient_entries": len(insufficient_entries),
            "unique_required_channels": len(unique_required),
            "unique_proven_insufficient_channels": len(unique_insufficient),
            "unique_cataloged_channels": len({c["channel"] for c in consolidated_channels}),
            "phase_scoped_dual_role_channels": len(dual_role_channels),
            "phase_regimes_covered": len(traceability_rows),
        },
        "upstream_bundles": {
            "T36": {
                **upstream_manifest["upstream_bundles"]["T36"],
                "qualification_status": t36_rep["qualification_status"],
                "conservation": t36_conservation,
            },
            "T37": {
                **upstream_manifest["upstream_bundles"]["T37"],
                "qualification_status": t37_rep["qualification_status"],
                "conservation": t37_conservation,
            },
            "T38": {
                **upstream_manifest["upstream_bundles"]["T38"],
                "qualification_status": t38_rep["qualification_status"],
                "counterexample_verified": True,
                "binary64_exact_confounding_verified": True,
                "pairwise_separation_counts": dict(t38_sep),
                "conservation": t38_conservation,
            },
            "T39": {
                **upstream_manifest["upstream_bundles"]["T39"],
                "qualification_status": t39_rep["qualification_status"],
                "counterexample_verified": True,
                "post_settle_bulk_exact_zero": True,
                "final_state_identical": True,
                "staged_within_tolerance": True,
                "conservation": t39_conservation,
            },
        },
        "phase_scoped_dual_role_channels": dual_role_channels,
        "unique_required_channels": unique_required,
        "unique_proven_insufficient_channels": unique_insufficient,
        "consolidated_channels": consolidated_channels,
        "phase_regime_traceability": traceability_rows,
        "limits": [
            "Pure verification and phase-scoped consolidation rollup over strictly verified T36-T39 bundles; introduces zero new differential equations or physics models (Decision D24 compliant).",
            "Channel requirements are explicitly phase- and regime-scoped: arterial_pressure_mmHg is required during T39's transient handoff phase yet proven bulk-confounded (0.0 binary64 identical) during T38 steady-state observability and T39 post-settle phases.",
            "Every channel price is null by construction (all_prices_null = true, price_totals_computed = false); no vendor quote, monetary sum, budget, clinical setpoint, or procurement route is computed or authorized.",
            "Dimensional units (s, mL, mmHg, mL/s, mL/dL, mL_gas/s) belong solely to synthetic Ovis aries numerical-conditioning fixtures (D25-D28); they do not imply physiological calibration, clinical relevance, human prediction, or biological gate movement.",
        ],
    }

    channels_csv = [{**rec, "price": "null"} for rec in consolidated_channels]
    dual_labels = ", ".join(f"`{d['channel']}`" for d in dual_role_channels)

    lines = [
        "# Phase-scoped unpriced dimensional measurement ledger (T36–T39)",
        "",
        NOTICE,
        "",
        f"- **Species / scope:** `{SPECIES}` / `{SCOPE}`",
        f"- **Upstream strictly verified bundles:** `{report['counts']['upstream_bundles_verified']}` (T36, T37, T38, T39)",
        f"- **Normalized channel entries:** `{report['counts']['normalized_channel_entries']}` "
        f"(`{report['counts']['required_channel_entries']}` required across `{report['counts']['unique_required_channels']}` unique required channels; "
        f"`{report['counts']['proven_insufficient_entries']}` cataloged `proven_insufficient_alone` across "
        f"`{report['counts']['unique_proven_insufficient_channels']}` unique insufficient channels)",
        f"- **Phase-scoped dual-role channels:** `{report['counts']['phase_scoped_dual_role_channels']}` "
        f"({dual_labels})",
        "- **Price & non-clinical discipline:** `all_prices_null = True`, `price_totals_computed = False`, "
        "`procurement_authorized = False`, `clinical_setpoints = False`, `biological_validation_claim = False`",
        "",
        "## Phase-scoped dual-role channel warning",
        "",
    ]
    for item in dual_role_channels:
        lines.append(f"- **`{item['channel']}` (`{item['unit']}`):** {item['scoping_summary']}")
    lines.extend([
        "",
        "## Consolidated required dimensional channels (phase-scoped; all prices `null`)",
        "",
        "| Source | Phase / regime | Channel | Unit | Group | Phase scoping | Resolves / separates | Price |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ])
    for ch in required_entries:
        lines.append(
            f"| {ch['source_task']} | `{ch['phase_regime']}` | `{ch['channel']}` | `{ch['unit']}` | "
            f"`{ch['channel_group']}` | `{ch['phase_scoping_status']}` | {ch['resolves_or_separates']} | `null` |"
        )
    lines.extend([
        "",
        "## Cataloged `proven_insufficient_alone` dimensional channels",
        "",
        "| Source | Phase / regime | Channel | Unit | Blind spot / confounding witness |",
        "| --- | --- | --- | --- | --- |",
    ])
    for ch in insufficient_entries:
        lines.append(
            f"| {ch['source_task']} | `{ch['phase_regime']}` | `{ch['channel']}` | `{ch['unit']}` | "
            f"{ch['resolves_or_separates']} |"
        )
    lines.extend([
        "",
        "## Phase / regime traceability (T36–T39)",
        "",
        "| Regime ID | Task | Phase | Required channels | Insufficient channels | `arterial_pressure_mmHg` status | Exact 0.0 bulk witness |",
        "| --- | --- | --- | --- | --- | --- | :---: |",
    ])
    for row in traceability_rows:
        lines.append(
            f"| `{row['regime_id']}` | {row['source_task']} | `{row['phase_regime']}` | "
            f"`{row['required_channels'] or 'none'}` | `{row['proven_insufficient_channels'] or 'none'}` | "
            f"`{row['arterial_pressure_mmHg_status']}` | `{row['exact_binary64_bulk_confounding_witnessed']}` |"
        )
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in report["limits"])

    files = {
        "upstream_receipts_manifest.json": manifest_raw,
        "consolidated_dimensional_channels.csv": csv_bytes(list(CHANNEL_COLUMNS), channels_csv),
        "phase_regime_traceability.csv": csv_bytes(list(TRACEABILITY_COLUMNS), traceability_rows),
        "dimensional_measurement_ledger_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    return publish_bundle(
        output,
        kind=RESULT_KIND,
        input_raw=manifest_raw,
        files=files,
        metadata={
            "species": SPECIES,
            "scope": SCOPE,
            "dimensional_fixture": True,
            "zero_new_physics_models": True,
            "biological_measurements": False,
            "physiologically_calibrated": False,
            "human_gestation_prediction": False,
            "biological_validation_claim": False,
            "clinical_setpoints": False,
            "procurement_authorized": False,
            "price_totals_computed": False,
            "all_prices_null": True,
            "n_upstream_bundles": len(upstream_manifest["upstream_bundles"]),
            "n_normalized_channel_entries": len(consolidated_channels),
            "n_unique_required_channels": len(unique_required),
            "n_unique_proven_insufficient_channels": len(unique_insufficient),
            "n_phase_scoped_dual_role_channels": len(dual_role_channels),
        },
    )
