"""Reproducible bundles with exclusive destinations and receipt-last publication."""
from __future__ import annotations

import csv
import errno
import hashlib
import io
import json
import math
import os
import platform
import shutil
import stat
import tempfile
import time
from pathlib import Path

from . import __version__

MAX_JSON_BYTES = 16_000_000
MAX_JSON_DEPTH = 64
MAX_JSON_INTEGER_DIGITS = 256
EMPIRICAL_BENCHMARK_BUNDLE_KINDS = frozenset({
    "dimensional_placental_transport_benchmark",
    "dimensional_niche_relaxation_benchmark",
    "dimensional_avascular_diffusion_benchmark",
    "dimensional_carbon_partitioning_benchmark",
    "dimensional_ap_oxygenator_benchmark",
    "dimensional_causal_state_estimation_benchmark",
})
D29_RERUN_ENTRY_POINTS = {
    "dimensional_placental_transport_benchmark": "placental-transport-benchmark/1",
    "dimensional_niche_relaxation_benchmark": "niche-relaxation-benchmark/1",
    "dimensional_avascular_diffusion_benchmark": "avascular-diffusion-benchmark/1",
    "dimensional_carbon_partitioning_benchmark": "carbon-partitioning-benchmark/1",
    "dimensional_ap_oxygenator_benchmark": "ap-oxygenator-benchmark/1",
    "dimensional_causal_state_estimation_benchmark": "causal-state-estimation-benchmark/1",
}
D29_OPT_IN_METADATA_FLAGS = {
    "dimensional_placental_transport_benchmark": ("opt_in_mathiesen_supplied",),
    "dimensional_niche_relaxation_benchmark": ("opt_in_guo_profile_supplied",),
    "dimensional_avascular_diffusion_benchmark": ("opt_in_bondarenko_dims_supplied",),
    "dimensional_carbon_partitioning_benchmark": (
        "opt_in_solmonson_fig2_supplied",
        "opt_in_solmonson_edfig5_supplied",
    ),
    "dimensional_ap_oxygenator_benchmark": (
        "opt_in_hoyos_xml_supplied",
        "opt_in_blauvelt_xml_supplied",
        "opt_in_blauvelt_docx_supplied",
        "opt_in_schubert_xml_supplied",
        "opt_in_heyer2025_xml_supplied",
        "opt_in_heyer2026_xml_supplied",
    ),
    "dimensional_causal_state_estimation_benchmark": (
        "opt_in_mathiesen_supplied",
        "opt_in_villanueva_s2_supplied",
    ),
}
SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS = frozenset({
    "dimensional_ovine_partial_fetal_support",
    "dimensional_ovine_support_extensions",
    "dimensional_ovine_observability",
    "dimensional_ovine_handoff_compatibility",
    "dimensional_twin_3d_visualization",
    "dimensional_measurement_ledger",
})
DIMENSIONAL_BUNDLE_KINDS = (
    SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS | EMPIRICAL_BENCHMARK_BUNDLE_KINDS
)


class InputError(ValueError):
    """A bounded input contract was not met."""


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False,
                       allow_nan=False) + "\n").encode("utf-8")


def csv_bytes(columns: list[str], rows: list[dict]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def decode_json(raw: bytes):
    """Decode bounded UTF-8 JSON without duplicate keys or nonfinite numbers."""
    if len(raw) > MAX_JSON_BYTES:
        raise InputError("Input JSON exceeds the 16 MB limit")
    try:
        decoded = raw.decode("utf-8")
        # Bound container nesting independently of the Python JSON decoder's
        # implementation and recursion behavior. JSON syntax within strings,
        # including escaped quotes and backslashes, does not add nesting.
        depth = 0
        in_string = escaped = False
        for character in decoded:
            if in_string:
                if escaped:
                    escaped = False
                elif character == "\\":
                    escaped = True
                elif character == '"':
                    in_string = False
            elif character == '"':
                in_string = True
            elif character in "[{":
                depth += 1
                if depth > MAX_JSON_DEPTH:
                    raise InputError(f"Input JSON exceeds the {MAX_JSON_DEPTH}-level nesting limit")
            elif character in "]}":
                depth -= 1

        def reject_constant(value):
            raise InputError(f"Nonfinite JSON number: {value}")

        def finite_float(value):
            result = float(value)
            if not math.isfinite(result):
                raise InputError("Nonfinite JSON number")
            return result

        def bounded_integer(value):
            if len(value.lstrip("-")) > MAX_JSON_INTEGER_DIGITS:
                raise InputError(f"JSON integers must have at most {MAX_JSON_INTEGER_DIGITS} digits")
            return int(value)

        def unique_object(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise InputError(f"Duplicate JSON field: {key}")
                result[key] = value
            return result

        return json.loads(decoded, parse_constant=reject_constant,
                          parse_float=finite_float, parse_int=bounded_integer,
                          object_pairs_hook=unique_object)
    except InputError:
        raise
    except (ValueError, RecursionError, OverflowError) as exc:
        raise InputError("Input must be valid bounded UTF-8 JSON") from exc


_ORIGINAL_PATH_OPEN = Path.open


def _open_regular_nofollow(file_path: str) -> int:
    open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(file_path, open_flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise InputError(f"Input JSON must be a regular non-symlink file: {Path(file_path).name}") from None
        raise
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise InputError(f"Input JSON must be a regular file: {Path(file_path).name}")
    except Exception:
        os.close(fd)
        raise
    return fd


def read_json(path: Path) -> tuple[dict, bytes]:
    path_obj = Path(path)
    if type(path_obj).open is not _ORIGINAL_PATH_OPEN:
        with path_obj.open("rb") as stream:
            raw = stream.read(MAX_JSON_BYTES + 1)
    else:
        fd = _open_regular_nofollow(os.fspath(path_obj))
        with os.fdopen(fd, "rb") as stream:
            raw = stream.read(MAX_JSON_BYTES + 1)
    value = decode_json(raw)
    if not isinstance(value, dict):
        raise InputError("Input JSON must be an object")
    return value, raw


_SHA256_RACY_WINDOW_NS = 2_000_000_000
_SHA256_STAT_CACHE: dict[str, tuple[tuple[int, int, int, int, int], str]] = {}


def _stat_sig(st: os.stat_result) -> tuple[int, int, int, int, int]:
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _sha256_file(path_str: str, st: os.stat_result, now_ns: int) -> str:
    """Hash a regular file in chunks, reusing a stat-validated digest only outside the racy window."""
    sig = _stat_sig(st)
    cache_allowed = os.name != "nt" and st.st_ino != 0
    stable = (
        cache_allowed
        and (now_ns - st.st_mtime_ns) > _SHA256_RACY_WINDOW_NS
        and (now_ns - st.st_ctime_ns) > _SHA256_RACY_WINDOW_NS
    )
    if stable:
        cached = _SHA256_STAT_CACHE.get(path_str)
        if cached is not None and cached[0] == sig:
            return cached[1]
    else:
        _SHA256_STAT_CACHE.pop(path_str, None)
    open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path_str, open_flags)
    try:
        st_before = os.fstat(fd)
        if not stat.S_ISREG(st_before.st_mode):
            raise InputError(f"Implementation source is not a regular file: {Path(path_str).name}")
    except Exception:
        os.close(fd)
        raise
    hasher = hashlib.sha256()
    with os.fdopen(fd, "rb") as stream:
        while True:
            chunk = stream.read(65_536)
            if not chunk:
                break
            hasher.update(chunk)
        st_after = os.fstat(stream.fileno())
    digest = hasher.hexdigest()
    before_sig = _stat_sig(st_before)
    after_sig = _stat_sig(st_after)
    can_cache = (
        os.name != "nt"
        and st_before.st_ino != 0
        and before_sig == after_sig
        and (now_ns - st_before.st_mtime_ns) > _SHA256_RACY_WINDOW_NS
        and (now_ns - st_before.st_ctime_ns) > _SHA256_RACY_WINDOW_NS
    )
    if can_cache:
        if len(_SHA256_STAT_CACHE) >= 4096:
            _SHA256_STAT_CACHE.clear()
        _SHA256_STAT_CACHE[path_str] = (before_sig, digest)
    else:
        _SHA256_STAT_CACHE.pop(path_str, None)
    return digest


def _python_implementation_hashes(directory: Path, *, prefix: str = "src/wombmodels") -> dict[str, str]:
    """Recursively hash non-symlink Python modules under ``directory``, skipping ``__pycache__``."""
    root_path = os.fspath(directory)
    if not os.path.isdir(root_path):
        return {}
    now_ns = time.time_ns()
    collected: dict[str, str] = {}

    def walk(current_dir: str, rel_prefix: str) -> None:
        child_dirs: list[tuple[str, str]] = []
        with os.scandir(current_dir) as entries:
            for entry in entries:
                if entry.is_symlink():
                    continue
                name = entry.name
                if entry.is_dir(follow_symlinks=False):
                    if name != "__pycache__":
                        child_dirs.append((entry.path, f"{rel_prefix}{name}/"))
                elif name.endswith(".py") and entry.is_file(follow_symlinks=False):
                    st = entry.stat(follow_symlinks=False)
                    collected[f"{prefix}/{rel_prefix}{name}"] = _sha256_file(entry.path, st, now_ns)
        for child_path, child_prefix in child_dirs:
            walk(child_path, child_prefix)

    walk(root_path, "")
    return dict(sorted(collected.items()))


def implementation_hashes() -> dict[str, str]:
    directory = Path(__file__).parent
    result = _python_implementation_hashes(directory)
    root = directory.parents[1]
    now_ns = time.time_ns()
    schemas_dir = os.fspath(root / "schemas")
    if os.path.isdir(schemas_dir):
        schema_items: dict[str, str] = {}
        with os.scandir(schemas_dir) as entries:
            for entry in entries:
                if entry.name.endswith(".json") and not entry.is_symlink() and entry.is_file(follow_symlinks=False):
                    st = entry.stat(follow_symlinks=False)
                    schema_items[f"schemas/{entry.name}"] = _sha256_file(entry.path, st, now_ns)
        for key in sorted(schema_items):
            result[key] = schema_items[key]
    project = os.fspath(root / "pyproject.toml")
    if os.path.isfile(project) and not os.path.islink(project):
        result["pyproject.toml"] = _sha256_file(project, os.lstat(project), now_ns)
    return result


def reproduction_plan(kind: str, files: dict[str, bytes], metadata: dict) -> dict:
    """Describe what rerunning this bundle would require, without absolute paths.

    The plan travels inside the bundle so a relocated copy stays self-describing.
    Verifying bytes and rerunning the model are separate statuses; neither
    establishes that a model is biologically valid.
    """
    _ap_any_specific = any(
        metadata.get(flag) for flag in D29_OPT_IN_METADATA_FLAGS["dimensional_ap_oxygenator_benchmark"]
    )
    _ap_generic = bool(metadata.get("opt_in_external_input_supplied")) and not _ap_any_specific
    _se_any_specific = any(
        metadata.get(flag) for flag in D29_OPT_IN_METADATA_FLAGS["dimensional_causal_state_estimation_benchmark"]
    )
    _se_generic = bool(metadata.get("opt_in_external_input_supplied")) and not _se_any_specific
    command = {
        "synthetic_exchange_software_fixture":
            "python -I -B <trusted-wombmodels-reproduction-runner> --entry-point simulate/1 --staged <staged-input-directory> --out <new-output-directory>",
        "synthetic_exchange_observability_diagnostic":
            "python -I -B <trusted-wombmodels-reproduction-runner> --entry-point identifiability/1 --staged <staged-input-directory> --out <new-output-directory>",
        "synthetic_exchange_design_sweep": "wombmodels design-sweep --config <config.json> --out <new-dir>",
        "reviewed_evidence_ledger_report": "wombmodels evidence-report --ledger <evidence.json> --out <new-dir>",
        "evidence_inventory_audit": "wombmodels audit-inventory --root <repo-root> --out <new-dir>",
        "developmental_observation_dataset_report":
            "wombmodels validate-observations --dataset <dataset.json> --out <new-dir>",
        "developmental_observation_intake":
            "wombmodels validate-observations --dataset <input_dataset.json> --out <new-dir>",
        "mouse_embryo_length_split_audit":
            "wombmodels audit-mouse-length-splits --dataset <input_dataset.json> --out <new-dir>",
        "yolk_sac_functional_source_audit":
            "wombmodels audit-yolk-sac-source --workbook <external-pinned-source.xlsx> --out <new-dir>",
        "developmental_boundary_source_linkage_audit":
            "wombmodels audit-boundary-source --archive <external-pinned-source.zip> --out <new-dir>",
        "specimen_phenotype_intake":
            "wombmodels validate-phenotypes --dataset <input_phenotypes.json> --source-root <external-source-dir> --out <new-dir>",
        "published_endpoint_source_audit":
            "wombmodels audit-hori-source --workbook <external-pinned-source.xlsx> --out <new-dir>",
        "functional_readout_source_audit":
            "wombmodels audit-fattahi-source --workbook <external-pinned-source.xlsx> --out <new-dir>",
        "native_placental_source_recovery":
            "wombmodels audit-roelofsen-source --supplement <external-pinned-source.docx> --out <new-dir>",
        "human_placental_perfusion_observation_audit":
            "wombmodels audit-mathiesen-source --article <external-pinned-article.html> --workbook <external-pinned-observations.xlsx> --table1 <external-pinned-run-map.png> --success-table <external-pinned-selection.docx> --s3-table <external-pinned-unit-key-screen.docx> --out <new-dir>",
        "niche_mechanics_development_source_audit":
            "wombmodels audit-guo-source --workbook <external-pinned-source.xlsx> --out <new-dir>",
        "early_interface_source_linkage_audit":
            "wombmodels audit-crest-linkage --sdrf <external-pinned-source.sdrf.txt> --archive <external-pinned-code.zip> --out <new-dir>",
        "dimensionless_transport_theory": "wombmodels transport-model --config <config.json> --out <new-dir>",
        "dimensionless_transport_identifiability": "wombmodels transport-identifiability --config <input_config.json> --out <new-dir>",
        "dimensionless_collection_accounting": "wombmodels collection-accounting --config <input_config.json> --out <new-dir>",
        "dimensionless_mechanics_theory": "wombmodels mechanics-model --config <config.json> --out <new-dir>",
        "reviewed_evidence_map": "wombmodels evidence-report --ledger <input_ledger.json> --out <new-dir>",
        "dimensionless_transport_numerical_verification":
            "wombmodels verify-transport --config <input_config.json> --out <new-dir>",
        "dimensionless_transport_parameter_matrix_numerical_verification":
            "wombmodels verify-transport-matrix --config <input_config.json> --out <new-dir>",
        "dimensionless_transport_regime_matrix_verification":
            "wombmodels verify-transport-matrix --config <input_config.json> --out <new-dir>",
        "dimensionless_mechanics_numerical_verification":
            "wombmodels verify-mechanics --config <input_config.json> --out <new-dir>",
        "dimensionless_growth_scaling_theory":
            "wombmodels growth-scaling-model --config <input_config.json> --out <new-dir>",
        "dimensionless_spatial_delivery_theory":
            "wombmodels spatial-delivery-model --config <input_config.json> --out <new-dir>",
        "dimensionless_whole_path_twin": "wombmodels whole-path-twin --config <input_config.json> --out <new-dir>",
        "dimensionless_growth_mechanics_theory":
            "wombmodels growth-mechanics-model --config <input_config.json> --out <new-dir>",
        "dimensionless_mechanical_twin":
            "wombmodels mechanical-twin-model --config <input_config.json> --out <new-dir>",
        "dimensionless_reciprocal_twin":
            "wombmodels reciprocal-twin-model --config <input_config.json> --out <new-dir>",
        "dimensionless_sensor_failover":
            "wombmodels sensor-failover-model --config <input_config.json> --out <new-dir>",
        "dimensionless_common_cause_fault":
            "wombmodels common-cause-fault-model --config <input_config.json> --out <new-dir>",
        "dimensionless_fault_detector_benchmark": (
            "wombmodels benchmark-fault-detectors --config source_config.json "
            f"--replicates {metadata.get('replicates', 12)} "
            f"{'--calibrate-thresholds ' if metadata.get('calibrate_thresholds') else ''}"
            f"{'--compare-actuator-thresholds ' if metadata.get('compare_actuator_thresholds') else ''}--out <new-dir>"
        ),
        "dimensionless_alarm_persistence_benchmark": (
            "wombmodels benchmark-alarm-persistence --config source_config.json "
            f"--replicates {metadata.get('replicates', 12)} --out <new-dir>"
        ),
        "dimensionless_twin_3d_visualization":
            "wombmodels visualize-twin --bundle <source-twin-bundle> --out <new-dir>",
        "dimensional_twin_3d_visualization":
            "wombmodels visualize-twin --bundle <source-twin-bundle> --out <new-dir>",
        "dimensionless_acquisition_spec":
            "wombmodels acquisition-spec-model --config <input_config.json> --out <new-dir>",
        "dimensionless_platform_requirements":
            "wombmodels platform-requirements-model --config <input_config.json> --spec <acquisition-spec-bundle> --out <new-dir>",
        "dimensionless_multi_unit_contention":
            "wombmodels multi-unit-contention-model --config <config.json> --out <new-dir>",
        "dimensionless_transition_demand":
            "wombmodels transition-demand-model --config <config.json> --out <new-dir>",
        "dimensionless_station_observability":
            "wombmodels station-observability-model --config <config.json> --out <new-dir>",
        "dimensionless_cue_divergence":
            "wombmodels cue-divergence-model --config <config.json> --out <new-dir>",
        "dimensionless_mechanical_cue":
            "wombmodels mechanical-cue-model --config <config.json> --out <new-dir>",
        "dimensionless_shunt_redistribution":
            "wombmodels shunt-redistribution-model --config <config.json> --out <new-dir>",
        "dimensional_ovine_partial_fetal_support":
            "python -I -B <trusted-wombmodels-reproduction-runner> --entry-point ovine-partial-support/1 --staged <staged-input-directory> --out <new-output-directory>",
        "dimensional_ovine_support_extensions":
            "python -I -B <trusted-wombmodels-reproduction-runner> --entry-point ovine-support-extensions/1 --staged <staged-input-directory> --out <new-output-directory>",
        "dimensional_ovine_observability":
            "python -I -B <trusted-wombmodels-reproduction-runner> --entry-point ovine-observability/1 --staged <staged-input-directory> --out <new-output-directory>",
        "dimensional_ovine_handoff_compatibility":
            "python -I -B <trusted-wombmodels-reproduction-runner> --entry-point ovine-handoff-compatibility/1 --staged <staged-input-directory> --out <new-output-directory>",
        "dimensionless_measurement_ledger":
            "wombmodels measurement-ledger --platform <t25-bundle> --t32 <t32-bundle> --t33 <t33-bundle> --t34 <t34-bundle> --t35 <t35-bundle> --out <new-dir>",
        "dimensional_measurement_ledger":
            "wombmodels dimensional-measurement-ledger --t36 <t36-bundle> --t37 <t37-bundle> --t38 <t38-bundle> --t39 <t39-bundle> --out <new-dir>",
        "dimensional_placental_transport_benchmark": (
            "wombmodels placental-transport-benchmark --root <repo-root> "
            "--mathiesen <external-mathiesen-cell-observations.csv> --out <new-dir>"
            if (metadata.get("opt_in_mathiesen_supplied") or metadata.get("opt_in_external_input_supplied"))
            else "wombmodels placental-transport-benchmark --root <repo-root> --out <new-dir>"
        ),
        "dimensional_niche_relaxation_benchmark": (
            "wombmodels niche-relaxation-benchmark --root <repo-root> "
            "--guo-profile <external-guo-profile-cells.csv> --out <new-dir>"
            if (metadata.get("opt_in_guo_profile_supplied") or metadata.get("opt_in_external_input_supplied"))
            else "wombmodels niche-relaxation-benchmark --root <repo-root> --out <new-dir>"
        ),
        "dimensional_avascular_diffusion_benchmark": (
            "wombmodels avascular-diffusion-benchmark --root <repo-root> "
            "--bondarenko-dims <external-bondarenko-embryo-dimensions.csv> --out <new-dir>"
            if (metadata.get("opt_in_bondarenko_dims_supplied") or metadata.get("opt_in_external_input_supplied"))
            else "wombmodels avascular-diffusion-benchmark --root <repo-root> --out <new-dir>"
        ),
        "dimensional_carbon_partitioning_benchmark": (
            "wombmodels carbon-partitioning-benchmark --root <repo-root> "
            "--solmonson-fig2 <external-solmonson-source-fig2.xlsx> "
            "--solmonson-edfig5 <external-solmonson-source-edfig5.xlsx> --out <new-dir>"
            if (
                (metadata.get("opt_in_solmonson_fig2_supplied") and metadata.get("opt_in_solmonson_edfig5_supplied"))
                or metadata.get("opt_in_external_input_supplied")
            )
            else (
                "wombmodels carbon-partitioning-benchmark --root <repo-root> "
                "--solmonson-fig2 <external-solmonson-source-fig2.xlsx> --out <new-dir>"
                if metadata.get("opt_in_solmonson_fig2_supplied")
                else (
                    "wombmodels carbon-partitioning-benchmark --root <repo-root> "
                    "--solmonson-edfig5 <external-solmonson-source-edfig5.xlsx> --out <new-dir>"
                    if metadata.get("opt_in_solmonson_edfig5_supplied")
                    else "wombmodels carbon-partitioning-benchmark --root <repo-root> --out <new-dir>"
                )
            )
        ),
        "dimensional_ap_oxygenator_benchmark": (
            "wombmodels ap-oxygenator-benchmark --root <repo-root>"
            + (" --hoyos-xml <external-hoyos-2025.xml>" if (metadata.get("opt_in_hoyos_xml_supplied") or _ap_generic) else "")
            + (" --blauvelt-xml <external-blauvelt-2025.xml>" if (metadata.get("opt_in_blauvelt_xml_supplied") or _ap_generic) else "")
            + (" --blauvelt-docx <external-blauvelt-2025.docx>" if (metadata.get("opt_in_blauvelt_docx_supplied") or _ap_generic) else "")
            + (" --schubert-xml <external-schubert-2026.xml>" if (metadata.get("opt_in_schubert_xml_supplied") or _ap_generic) else "")
            + (" --heyer2025-xml <external-heyer-2025.xml>" if (metadata.get("opt_in_heyer2025_xml_supplied") or _ap_generic) else "")
            + (" --heyer2026-xml <external-heyer-2026.xml>" if (metadata.get("opt_in_heyer2026_xml_supplied") or _ap_generic) else "")
            + " --out <new-dir>"
        ),
        "dimensional_causal_state_estimation_benchmark": (
            "wombmodels causal-state-estimation-benchmark --root <repo-root>"
            + (" --mathiesen <external-mathiesen-cell-observations.csv>" if (metadata.get("opt_in_mathiesen_supplied") or _se_generic) else "")
            + (" --villanueva-s2 <external-villanueva-dataset-s2.csv>" if (metadata.get("opt_in_villanueva_s2_supplied") or _se_generic) else "")
            + " --out <new-dir>"
        ),
        "dimensionless_habitat_support_interface":
            "wombmodels habitat-interface <interface-input.json> --out <new-dir>",
        "dimensionless_habitat_multichannel_stress":
            "wombmodels habitat-stress-matrix <interface-input.json> --out <new-dir>",
        "dimensionless_habitat_duty_cycle_sweep":
            "wombmodels habitat-duty-sweep <interface-input.json> --out <new-dir>",
        "dimensionless_habitat_occupancy_rollup":
            "wombmodels habitat-occupancy-rollup <interface-input.json> --out <new-dir>",
        "dimensionless_settlement_perfusion_bridge":
            "wombmodels settlement-contribution --scenario <scenario.json> --occupancy-fixture <habitat_occupancy_fixture.json> --farm-water-fixture <habitat_farm_water_fixture.json> --bundle-out <new-dir>",
        "machine_schematic":
            "python -m wombmodels.schematics --config <layout.json> --out <new-dir>",
        "research_program_status":
            "python -m wombmodels.program_status --register <input_register.json> --root <project-root> --out <new-dir>",
        "synthetic_bundle_reproduction_check":
            "wombmodels verify-bundle --bundle <reproduction-report-bundle> --strict",
    }.get(kind)
    parent = metadata.get("parent_receipt_file")
    plan = {
        "schema_version": 1,
        "bundle_kind": kind,
        "package_version": __version__,
        "python_version": platform.python_version(),
        "declared_dependencies": ["python>=3.10 standard library only"],
        "command": command or f"no recorded command template for bundle kind {kind}",
        "inputs": (["input_source_manifest.json", "external pinned source workbook (not bundled)"]
                   if kind in {"published_endpoint_source_audit", "functional_readout_source_audit", "niche_mechanics_development_source_audit", "yolk_sac_functional_source_audit"} else
                   ["input_source_manifest.json", "external pinned source supplement (not bundled)"]
                   if kind == "native_placental_source_recovery" else
                   ["input_source_manifest.json", "external pinned article, data workbook, run table and selection table (not bundled)"]
                   if kind == "human_placental_perfusion_observation_audit" else
                   ["input_source_manifest.json", "external pinned source archive (not bundled)"]
                   if kind == "developmental_boundary_source_linkage_audit" else
                   ["input_source_manifest.json", "external pinned SDRF and code archive (not bundled)"]
                   if kind == "early_interface_source_linkage_audit" else
                   ["input_phenotypes.json", "external source files for optional byte verification (not bundled)"]
                   if kind == "specimen_phenotype_intake" else
                   ["input_config.json"] if kind in {"dimensionless_transport_identifiability", "dimensionless_collection_accounting", "dimensional_ovine_partial_fetal_support", "dimensional_ovine_support_extensions", "dimensional_ovine_observability", "dimensional_ovine_handoff_compatibility"} else
                   ["input_dataset.json"] if kind in {"developmental_observation_intake", "mouse_embryo_length_split_audit"}
                   else ["input_scenario.json", "input_occupancy_fixture.json", "input_farm_water_fixture.json"]
                   if kind == "dimensionless_settlement_perfusion_bridge"
                   else ["upstream_receipts_manifest.json"] if kind in {"dimensionless_measurement_ledger", "dimensional_measurement_ledger"}
                   else ["inventory_audit_manifest.json"] if kind == "evidence_inventory_audit"
                   else (
                       ["input_manifest.json", "external opt-in local workbook (not bundled)"]
                       if (
                           kind == "dimensional_carbon_partitioning_benchmark"
                           and (
                               metadata.get("opt_in_solmonson_fig2_supplied")
                               or metadata.get("opt_in_solmonson_edfig5_supplied")
                               or metadata.get("opt_in_external_input_supplied")
                           )
                       )
                       else ["input_manifest.json", "external opt-in local XML/DOCX (not bundled)"]
                       if (
                           kind == "dimensional_ap_oxygenator_benchmark"
                           and (
                               metadata.get("opt_in_hoyos_xml_supplied")
                               or metadata.get("opt_in_blauvelt_xml_supplied")
                               or metadata.get("opt_in_blauvelt_docx_supplied")
                               or metadata.get("opt_in_schubert_xml_supplied")
                               or metadata.get("opt_in_heyer2025_xml_supplied")
                               or metadata.get("opt_in_heyer2026_xml_supplied")
                               or metadata.get("opt_in_external_input_supplied")
                           )
                       )
                       else ["input_manifest.json", "external opt-in local CSV (not bundled)"]
                       if (
                           (
                               kind == "dimensional_placental_transport_benchmark"
                               and (metadata.get("opt_in_mathiesen_supplied") or metadata.get("opt_in_external_input_supplied"))
                           )
                           or (
                               kind == "dimensional_niche_relaxation_benchmark"
                               and (metadata.get("opt_in_guo_profile_supplied") or metadata.get("opt_in_external_input_supplied"))
                           )
                           or (
                               kind == "dimensional_avascular_diffusion_benchmark"
                               and (metadata.get("opt_in_bondarenko_dims_supplied") or metadata.get("opt_in_external_input_supplied"))
                           )
                           or (
                               kind == "dimensional_causal_state_estimation_benchmark"
                               and (
                                   metadata.get("opt_in_mathiesen_supplied")
                                   or metadata.get("opt_in_villanueva_s2_supplied")
                                   or metadata.get("opt_in_external_input_supplied")
                               )
                           )
                       )
                       else ["input_manifest.json"]
                   ) if kind in EMPIRICAL_BENCHMARK_BUNDLE_KINDS
                   else ["input_interface.json"] if "input_interface.json" in files
                   else ["source_config.json"] if "source_config.json" in files else []),
        "parent_bundle_receipt": parent,
        # The plan lists itself and the receipt: a reviewer checking a relocated
        # bundle should see the complete published file set.
        "expected_outputs": sorted({*files, "reproduction_plan.json", "receipt.json"}),
        "limits": [
            "Matching hashes establish bundle integrity only, not numerical correctness, "
            "parameter identifiability or biological validity.",
            ("Concept layout only; not a build specification or evidence of biological capability."
             if kind == "machine_schematic" else
             "Reviewed evidence ledger only; preserves species/stage boundaries and establishes no complete human gestation."
             if kind == "reviewed_evidence_map" else
             "Source audit/intake preserves reported units; it does not establish measurement validity, rights, analysis eligibility or predict human gestation."
             if kind in {"developmental_observation_intake", "mouse_embryo_length_split_audit", "published_endpoint_source_audit", "functional_readout_source_audit", "native_placental_source_recovery", "human_placental_perfusion_observation_audit", "niche_mechanics_development_source_audit", "yolk_sac_functional_source_audit", "developmental_boundary_source_linkage_audit", "early_interface_source_linkage_audit", "specimen_phenotype_intake", "evidence_inventory_audit"} else
             "This retrospective dimensional biophysical benchmark preserves explicit source units and partial-identifiability/nuisance-parameter uncertainty bounds under Decision D29; it establishes no prospective biological validation, clinical relevance, physiological setpoints, or complete human gestation."
             if kind in EMPIRICAL_BENCHMARK_BUNDLE_KINDS else
             "This synthetic Ovis aries partial-support fixture uses explicit seconds, mL, mmHg and gas-content units only for dimensional numerical conditioning; units do not imply measurement, physiological calibration, clinical relevance, human prediction or setpoints."
             if kind in SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS else
             "Every value in these fixtures is dimensionless. Nothing here predicts human gestation."),
            "Verification never reruns the model. A rerun needs the recorded package version and "
            "the exact inputs listed above.",
        ],
    }
    rerun_contracts = {
        "synthetic_exchange_software_fixture": (
            "simulate/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "synthetic_exchange_observability_diagnostic": (
            "identifiability/1",
            ["source_manifest.json", "source_config.json", "source_trajectory.csv", "source_receipt.json"],
            {"source_config.json": "config.json",
             "source_trajectory.csv": "simulation/trajectory.csv",
             "source_receipt.json": "simulation/receipt.json"}),
        "dimensionless_transport_theory": (
            "transport-model/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_mechanics_theory": (
            "mechanics-model/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_transport_numerical_verification": (
            "verify-transport/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_mechanics_numerical_verification": (
            "verify-mechanics/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_transport_parameter_matrix_numerical_verification": (
            "verify-transport-matrix/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_transport_identifiability": (
            "transport-identifiability/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_collection_accounting": (
            "collection-accounting/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_growth_scaling_theory": (
            "growth-scaling-model/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_spatial_delivery_theory": (
            "spatial-delivery-model/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_growth_mechanics_theory": (
            "growth-mechanics-model/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_whole_path_twin": (
            "whole-path-twin/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_mechanical_twin": (
            "mechanical-twin-model/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_acquisition_spec": (
            "acquisition-spec-model/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_reciprocal_twin": (
            "reciprocal-twin-model/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_sensor_failover": (
            "sensor-failover-model/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_common_cause_fault": (
            "common-cause-fault-model/1", ["source_config.json"], {"source_config.json": "config.json"}),
        "dimensionless_fault_detector_benchmark": (
            "benchmark-fault-detectors/1",
            ["source_config.json", "benchmark_plan.json"],
            {"source_config.json": "config.json", "benchmark_plan.json": "benchmark_plan.json"}),
        "dimensionless_alarm_persistence_benchmark": (
            "benchmark-alarm-persistence/1",
            ["source_config.json", "persistence_plan.json"],
            {"source_config.json": "config.json", "persistence_plan.json": "persistence_plan.json"}),
        "dimensionless_multi_unit_contention": (
            "multi-unit-contention-model/1", ["source_config.json"], {"source_config.json": "config.json"}),
        "dimensionless_transition_demand": (
            "transition-demand-model/1", ["source_config.json"], {"source_config.json": "config.json"}),
        "dimensionless_station_observability": (
            "station-observability/1", ["source_config.json"], {"source_config.json": "config.json"}),
        "dimensionless_cue_divergence": (
            "cue-divergence/1", ["source_config.json"], {"source_config.json": "config.json"}),
        "dimensionless_mechanical_cue": (
            "mechanical-cue/1", ["source_config.json"], {"source_config.json": "config.json"}),
        "dimensionless_shunt_redistribution": (
            "shunt-redistribution/1", ["source_config.json"], {"source_config.json": "config.json"}),
        "dimensional_ovine_partial_fetal_support": (
            "ovine-partial-support/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensional_ovine_support_extensions": (
            "ovine-support-extensions/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensional_ovine_observability": (
            "ovine-observability/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensional_ovine_handoff_compatibility": (
            "ovine-handoff-compatibility/1", ["input_config.json"], {"input_config.json": "config.json"}),
        "dimensionless_platform_requirements": (
            "platform-requirements-model/1",
            ["input_config.json", "consumed_spec_report.json"],
            {"input_config.json": "config.json",
             "consumed_spec_report.json": "spec/acquisition_spec_report.json"}),
        "synthetic_exchange_design_sweep": (
            "design-sweep/1",
            ["input_config.json", "sweep_plan.json"],
            {"input_config.json": "config.json", "sweep_plan.json": "sweep_plan.json"}),
        "reviewed_evidence_map": (
            "evidence-report/1", ["input_ledger.json"], {"input_ledger.json": "ledger.json"}),
        "developmental_observation_intake": (
            "validate-observations/1", ["input_dataset.json"], {"input_dataset.json": "dataset.json"}),
        "specimen_phenotype_intake": (
            "validate-phenotypes/1", ["input_phenotypes.json"], {"input_phenotypes.json": "dataset.json"}),
        "machine_schematic": (
            "schematics/1", ["layout_snapshot.json"], {"layout_snapshot.json": "layout.json"}),
        "dimensionless_settlement_perfusion_bridge": (
            "settlement-contribution/1",
            ["input_scenario.json", "input_occupancy_fixture.json", "input_farm_water_fixture.json"],
            {"input_scenario.json": "scenario.json",
             "input_occupancy_fixture.json": "habitat_occupancy_fixture.json",
             "input_farm_water_fixture.json": "habitat_farm_water_fixture.json"}),
        "dimensionless_habitat_occupancy_rollup": (
            "habitat-occupancy-rollup/1",
            ["input_interface.json"],
            {"input_interface.json": "interface.json"}),
    }
    workbook_verification = metadata.get("workbook_verification")
    if workbook_verification is None or (
        isinstance(workbook_verification, dict)
        and workbook_verification.get("status") in {None, "not_supplied"}
    ):
        rerun_contracts["mouse_embryo_length_split_audit"] = (
            "audit-mouse-length-splits/1",
            ["input_dataset.json"],
            {"input_dataset.json": "dataset.json"},
        )
    if metadata.get("artifacts_directory_consulted") is not True and not metadata.get("opt_in_external_input_supplied"):
        for d29_kind, d29_entry_point in D29_RERUN_ENTRY_POINTS.items():
            if not any(metadata.get(flag) for flag in D29_OPT_IN_METADATA_FLAGS[d29_kind]):
                rerun_contracts[d29_kind] = (
                    d29_entry_point,
                    ["input_manifest.json"],
                    {"input_manifest.json": "input_manifest.json"},
                )
    if kind in rerun_contracts:
        entry_point, inputs, input_mapping = rerun_contracts[kind]
        plan.update(entry_point=entry_point, inputs=inputs, input_mapping=input_mapping,
                    report_kind="synthetic_bundle_reproduction_check")
    return plan


def publish_bundle(output: Path, *, kind: str, input_raw: bytes,
                   files: dict[str, bytes], metadata: dict) -> dict:
    """Publish individual files atomically; receipt.json commits a complete bundle.

    A fresh directory is reserved using mkdir (exclusive on every supported OS).
    Files are hard-linked from a sibling staging directory, so no existing file
    can be overwritten. A failed publication leaves no valid receipt. Consumers
    must require and verify the receipt before using a bundle.
    """
    raw_output = Path(output)
    if raw_output.name in {"", ".", ".."}:
        raise InputError(f"Output destination is invalid: {output}")
    output = raw_output.absolute()
    if output.name in {"", ".", ".."} or output.parent == output:
        raise InputError(f"Output destination is invalid: {output}")
    if output.exists() or output.is_symlink():
        raise InputError(f"Output already exists: {output}")
    system_roots: set[Path] = set()
    for base in (
        Path.cwd().absolute(),
        Path(tempfile.gettempdir()).absolute(),
        Path(__file__).absolute().parents[2],
    ):
        system_roots.add(base)
        system_roots.update(base.parents)
    if os.name == "posix":
        mac_tmp = Path("/tmp")
        if mac_tmp.is_symlink() and mac_tmp.resolve() == Path("/private/tmp"):
            system_roots.add(mac_tmp)
    for ancestor in (output.parent, *output.parent.parents):
        if ancestor not in system_roots and ancestor.is_symlink():
            raise InputError(f"Output destination has a symlinked parent: {ancestor}")
        if ancestor.exists() and not ancestor.is_dir():
            raise InputError(f"Output destination parent is not a directory: {ancestor}")
    if not files or any(Path(name).name != name or name in {".", "..", "receipt.json"}
                        for name in files):
        raise InputError("Bundle artifact names must be simple non-receipt filenames")
    if "reproduction_plan.json" not in files:
        files = {**files, "reproduction_plan.json": json_bytes(reproduction_plan(kind, files, metadata))}
    receipt = {"schema_version": 1, "bundle_kind": kind,
               "package_version": __version__, "python_version": platform.python_version(),
               "input_sha256": sha256(input_raw),
               "implementation_sha256": implementation_hashes(),
               "outputs": {name: {"sha256": sha256(raw), "size_bytes": len(raw)}
                           for name, raw in sorted(files.items())},
               "metadata": metadata,
               "publication_contract": "Exclusive directory; atomic files; receipt published last."}
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{output.name}-", dir=output.parent))
    try:
        for name, raw in files.items():
            (staging / name).write_bytes(raw)
        (staging / "receipt.json").write_bytes(json_bytes(receipt))
        try:
            output.mkdir()
        except FileExistsError as exc:
            raise InputError(f"Output already exists: {output}") from exc
        for name in sorted(files):
            os.link(staging / name, output / name)
        os.link(staging / "receipt.json", output / "receipt.json")
    finally:
        shutil.rmtree(staging)
    return receipt
