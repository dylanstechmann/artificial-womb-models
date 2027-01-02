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
from dataclasses import dataclass
from pathlib import Path

from . import __version__

MAX_JSON_BYTES = 16_000_000
MAX_JSON_DEPTH = 64
MAX_JSON_INTEGER_DIGITS = 256


D29_TRACKED_INPUT_PATHS: dict[str, str] = {
    "faure_bardon": "config/perfusion_observations/faure_bardon_2020_lmv_mbv_s1_source_cells.csv",
    "mandelbrot": "config/perfusion_observations/mandelbrot_2019_dolutegravir_s1_cached_values.csv",
    "eliesen": "config/perfusion_observations/eliesen_2024_tofacitinib_table_s3.csv",
    "ashley": "config/observations/ashley_2022_vitamin_d_perfusion_candidate.json",
    "aguilera": "config/observations/aguilera_castrejon_2021_length_source_candidate.json",
    "schubert": "config/observations/schubert_2026_amazeox_transfer_hydraulics_candidate.json",
    "omecinski": "config/observations/omecinski_2023_invitro_gas_exchange_candidate.json",
    "assali": "config/observations/assali_1960_fetal_oxygen_uptake_candidate.json",
    "bonds": "config/observations/bonds_1986_fetoplacental_co2_production_candidate.json",
    "weiner": "config/observations/weiner_1992_uv_gas_pressure_trends_candidate.json",
    "t38_ovine_fixture": "examples/ovine_observability_fixture.json",
    "t39_ovine_handoff_fixture": "examples/ovine_handoff_compatibility_fixture.json",
    "cao_2025_inventory": "config/source_inventories/cao_2025_extend_circuit_resistance.json",
    "castaldi_2025_inventory": "config/source_inventories/castaldi_2025_extend_cord_traction.json",
    "kosaka_2025_inventory": "config/source_inventories/kosaka_2025_heparin_free_extend.json",
    "charest_pekeski_2022_inventory": "config/source_inventories/charest_pekeski_2022_ap_pig_hemodynamics.json",
    "peers_2024_extend_table2": "config/observations/peers_2024_extend_table2_candidate.json",
    "peers_2024_iugr_table2_pilot": "config/observations/peers_2024_iugr_table2_pilot_candidate.json",
    "usuda_2023_case_table": "config/observations/usuda_2023_case_table_candidate.json",
    "usuda_2023_terminal_group": "config/observations/usuda_2023_terminal_group_candidate.json",
    "church_2018_lamb3_transition": "config/observations/church_2018_lamb3_transition_candidate.json",
    "ollivier_2026_aciclovir": "config/observations/ollivier_2026_aciclovir_antipyrine_perfusion_candidate.json",
    "benchtop_mcl_phantom_v1": "config/schematics/benchtop_mcl_phantom_v1.json",
    "erlich_2019_inventory": "config/source_inventories/erlich_2019_placental_microct.json",
    "machrafi_2026_inventory": "config/source_inventories/machrafi_2026_human_umbilical_vein.json",
    "wave_f_study_3_2_nuts": "config/colab_studies/wave_f_2026_12_29/study_3_2_nuts_identifiability_summary.json",
    "wave_f_study_3_4_pareto": "config/colab_studies/wave_f_2026_12_29/study_3_4_pareto_summary.json",
    "wave_g_study_3_1_3d_diffusion": "config/colab_studies/wave_g_2026_12_29/study_3_1_3d_diffusion_summary.json",
    "rtm_v1_config": "config/engineering/rtm_v1.json",
    "roadmap_json": "config/program/roadmap.json",
    "schematic_v1": "config/schematics/ectogenesis_platform_v1.json",
    "schematic_v2": "config/schematics/early_exchange_system_v2.json",
    "schematic_v3": "config/schematics/whole_interval_system_v3.json",
}


@dataclass(frozen=True)
class D29BenchmarkSpec:
    """Unified descriptor for one Decision D29 empirical benchmark bundle kind."""

    subcommand: str
    entry_point: str
    external_input_label: str
    opt_in_options: tuple[tuple[str, str, str], ...]
    tracked_inputs: tuple[str, ...]


D29_BENCHMARK_SPECS: dict[str, D29BenchmarkSpec] = {
    "dimensional_placental_transport_benchmark": D29BenchmarkSpec(
        subcommand="placental-transport-benchmark",
        entry_point="placental-transport-benchmark/1",
        external_input_label="external opt-in local CSV (not bundled)",
        opt_in_options=(
            (
                "opt_in_mathiesen_supplied",
                "--mathiesen",
                "<external-mathiesen-cell-observations.csv>",
            ),
        ),
        tracked_inputs=(
            D29_TRACKED_INPUT_PATHS["faure_bardon"],
            D29_TRACKED_INPUT_PATHS["mandelbrot"],
            D29_TRACKED_INPUT_PATHS["eliesen"],
            D29_TRACKED_INPUT_PATHS["ashley"],
        ),
    ),
    "dimensional_niche_relaxation_benchmark": D29BenchmarkSpec(
        subcommand="niche-relaxation-benchmark",
        entry_point="niche-relaxation-benchmark/1",
        external_input_label="external opt-in local CSV (not bundled)",
        opt_in_options=(
            (
                "opt_in_guo_profile_supplied",
                "--guo-profile",
                "<external-guo-profile-cells.csv>",
            ),
        ),
        tracked_inputs=(),
    ),
    "dimensional_avascular_diffusion_benchmark": D29BenchmarkSpec(
        subcommand="avascular-diffusion-benchmark",
        entry_point="avascular-diffusion-benchmark/1",
        external_input_label="external opt-in local CSV (not bundled)",
        opt_in_options=(
            (
                "opt_in_bondarenko_dims_supplied",
                "--bondarenko-dims",
                "<external-bondarenko-embryo-dimensions.csv>",
            ),
        ),
        tracked_inputs=(
            D29_TRACKED_INPUT_PATHS["aguilera"],
        ),
    ),
    "dimensional_carbon_partitioning_benchmark": D29BenchmarkSpec(
        subcommand="carbon-partitioning-benchmark",
        entry_point="carbon-partitioning-benchmark/1",
        external_input_label="external opt-in local workbook (not bundled)",
        opt_in_options=(
            (
                "opt_in_solmonson_fig2_supplied",
                "--solmonson-fig2",
                "<external-solmonson-source-fig2.xlsx>",
            ),
            (
                "opt_in_solmonson_edfig5_supplied",
                "--solmonson-edfig5",
                "<external-solmonson-source-edfig5.xlsx>",
            ),
        ),
        tracked_inputs=(),
    ),
    "dimensional_ap_oxygenator_benchmark": D29BenchmarkSpec(
        subcommand="ap-oxygenator-benchmark",
        entry_point="ap-oxygenator-benchmark/1",
        external_input_label="external opt-in local XML/DOCX (not bundled)",
        opt_in_options=(
            ("opt_in_hoyos_xml_supplied", "--hoyos-xml", "<external-hoyos-2025.xml>"),
            ("opt_in_blauvelt_xml_supplied", "--blauvelt-xml", "<external-blauvelt-2025.xml>"),
            ("opt_in_blauvelt_docx_supplied", "--blauvelt-docx", "<external-blauvelt-2025.docx>"),
            ("opt_in_schubert_xml_supplied", "--schubert-xml", "<external-schubert-2026.xml>"),
            ("opt_in_heyer2025_xml_supplied", "--heyer2025-xml", "<external-heyer-2025.xml>"),
            ("opt_in_heyer2026_xml_supplied", "--heyer2026-xml", "<external-heyer-2026.xml>"),
        ),
        tracked_inputs=(
            D29_TRACKED_INPUT_PATHS["schubert"],
            D29_TRACKED_INPUT_PATHS["omecinski"],
            D29_TRACKED_INPUT_PATHS["assali"],
            D29_TRACKED_INPUT_PATHS["bonds"],
            D29_TRACKED_INPUT_PATHS["weiner"],
        ),
    ),
    "dimensional_causal_state_estimation_benchmark": D29BenchmarkSpec(
        subcommand="causal-state-estimation-benchmark",
        entry_point="causal-state-estimation-benchmark/1",
        external_input_label="external opt-in local CSV (not bundled)",
        opt_in_options=(
            (
                "opt_in_mathiesen_supplied",
                "--mathiesen",
                "<external-mathiesen-cell-observations.csv>",
            ),
            (
                "opt_in_villanueva_s2_supplied",
                "--villanueva-s2",
                "<external-villanueva-dataset-s2.csv>",
            ),
        ),
        tracked_inputs=(
            D29_TRACKED_INPUT_PATHS["t38_ovine_fixture"],
            D29_TRACKED_INPUT_PATHS["eliesen"],
            D29_TRACKED_INPUT_PATHS["mandelbrot"],
            D29_TRACKED_INPUT_PATHS["peers_2024_extend_table2"],
            D29_TRACKED_INPUT_PATHS["peers_2024_iugr_table2_pilot"],
            D29_TRACKED_INPUT_PATHS["usuda_2023_case_table"],
            D29_TRACKED_INPUT_PATHS["usuda_2023_terminal_group"],
            D29_TRACKED_INPUT_PATHS["church_2018_lamb3_transition"],
            D29_TRACKED_INPUT_PATHS["ollivier_2026_aciclovir"],
        ),
    ),
    "dimensional_closed_loop_ap_control_benchmark": D29BenchmarkSpec(
        subcommand="closed-loop-ap-control-benchmark",
        entry_point="closed-loop-ap-control-benchmark/1",
        external_input_label="external opt-in local scenario JSON / XML (not bundled)",
        opt_in_options=(
            (
                "opt_in_scenario_config_supplied",
                "--scenario-config",
                "<external-scenario-config.json>",
            ),
            ("opt_in_cao_xml_supplied", "--cao-xml", "<external-cao-2025.xml>"),
            ("opt_in_castaldi_xml_supplied", "--castaldi-xml", "<external-castaldi-2025.xml>"),
            ("opt_in_kosaka_xml_supplied", "--kosaka-xml", "<external-kosaka-2025.xml>"),
            ("opt_in_charest_xml_supplied", "--charest-xml", "<external-charest-pekeski-2022.xml>"),
        ),
        tracked_inputs=(
            D29_TRACKED_INPUT_PATHS["t38_ovine_fixture"],
            D29_TRACKED_INPUT_PATHS["t39_ovine_handoff_fixture"],
            D29_TRACKED_INPUT_PATHS["cao_2025_inventory"],
            D29_TRACKED_INPUT_PATHS["castaldi_2025_inventory"],
            D29_TRACKED_INPUT_PATHS["kosaka_2025_inventory"],
            D29_TRACKED_INPUT_PATHS["charest_pekeski_2022_inventory"],
        ),
    ),
    "dimensional_benchtop_mcl_audit": D29BenchmarkSpec(
        subcommand="benchtop-mcl-audit",
        entry_point="benchtop-mcl-audit/1",
        external_input_label="external opt-in benchtop MCL CSV / calibration / rig JSON (not bundled)",
        opt_in_options=(
            (
                "opt_in_mcl_csv_supplied",
                "--mcl-csv",
                "<external-benchtop-mcl.csv>",
            ),
            (
                "opt_in_calibration_json_supplied",
                "--calibration-json",
                "<external-calibration-record.json>",
            ),
            (
                "opt_in_rig_config_json_supplied",
                "--rig-config",
                "<external-rig-config.json>",
            ),
        ),
        tracked_inputs=(
            D29_TRACKED_INPUT_PATHS["benchtop_mcl_phantom_v1"],
            D29_TRACKED_INPUT_PATHS["t38_ovine_fixture"],
        ),
    ),
    "dimensional_vascular_onset_benchmark": D29BenchmarkSpec(
        subcommand="vascular-onset-benchmark",
        entry_point="vascular-onset-benchmark/1",
        external_input_label="external opt-in input (not bundled)",
        opt_in_options=(),
        tracked_inputs=(
            D29_TRACKED_INPUT_PATHS["aguilera"],
            D29_TRACKED_INPUT_PATHS["assali"],
            D29_TRACKED_INPUT_PATHS["erlich_2019_inventory"],
            D29_TRACKED_INPUT_PATHS["machrafi_2026_inventory"],
        ),
    ),
    "dimensional_oed_test_matrix_benchmark": D29BenchmarkSpec(
        subcommand="oed-test-matrix-benchmark",
        entry_point="oed-test-matrix-benchmark/1",
        external_input_label="external opt-in input (not bundled)",
        opt_in_options=(),
        tracked_inputs=(
            D29_TRACKED_INPUT_PATHS["t38_ovine_fixture"],
            D29_TRACKED_INPUT_PATHS["t39_ovine_handoff_fixture"],
            D29_TRACKED_INPUT_PATHS["ashley"],
            D29_TRACKED_INPUT_PATHS["wave_f_study_3_2_nuts"],
            D29_TRACKED_INPUT_PATHS["wave_f_study_3_4_pareto"],
            D29_TRACKED_INPUT_PATHS["wave_g_study_3_1_3d_diffusion"],
        ),
    ),
    "engineering_requirements_traceability_audit": D29BenchmarkSpec(
        subcommand="rtm-audit",
        entry_point="rtm-audit/1",
        external_input_label="external opt-in RTM config JSON (not bundled)",
        opt_in_options=(
            (
                "opt_in_rtm_config_supplied",
                "--rtm-config",
                "<external-rtm-config.json>",
            ),
        ),
        tracked_inputs=(
            D29_TRACKED_INPUT_PATHS["rtm_v1_config"],
            D29_TRACKED_INPUT_PATHS["roadmap_json"],
            D29_TRACKED_INPUT_PATHS["t38_ovine_fixture"],
            D29_TRACKED_INPUT_PATHS["schematic_v1"],
            D29_TRACKED_INPUT_PATHS["schematic_v2"],
            D29_TRACKED_INPUT_PATHS["schematic_v3"],
        ),
    ),
}

EMPIRICAL_BENCHMARK_BUNDLE_KINDS = frozenset(D29_BENCHMARK_SPECS)
D29_RERUN_ENTRY_POINTS = {
    kind: spec.entry_point for kind, spec in D29_BENCHMARK_SPECS.items()
}
D29_OPT_IN_METADATA_FLAGS = {
    kind: tuple(flag for flag, _, _ in spec.opt_in_options)
    for kind, spec in D29_BENCHMARK_SPECS.items()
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


class TrackedInputMissingError(InputError):
    """Raised when required repository checkout root or tracked inputs are missing."""


class VerificationGateError(InputError):
    """Raised when verification gates/theorems fail after diagnostic bundle publication."""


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


def _validate_json_unicode(value: object) -> None:
    """Reject escaped surrogates that survived JSON decoding as lone code points."""
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise InputError("Input JSON contains an unpaired Unicode surrogate") from None
    elif isinstance(value, dict):
        for key, item in value.items():
            _validate_json_unicode(key)
            _validate_json_unicode(item)
    elif isinstance(value, list):
        for item in value:
            _validate_json_unicode(item)


def decode_json(raw: bytes):
    """Decode bounded UTF-8 JSON without duplicate keys, nonfinite numbers, or lone surrogates."""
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

        value = json.loads(decoded, parse_constant=reject_constant,
                           parse_float=finite_float, parse_int=bounded_integer,
                           object_pairs_hook=unique_object)
        # Strict UTF-8 decoding already rules out literal surrogates. Only JSON
        # Unicode escapes can introduce one (ordinary paired escapes still work).
        if "\\u" in decoded:
            _validate_json_unicode(value)
        return value
    except InputError:
        raise
    except (ValueError, RecursionError, OverflowError) as exc:
        raise InputError("Input must be valid bounded UTF-8 JSON") from exc


_ORIGINAL_PATH_OPEN = Path.open


def _open_regular_nofollow(file_path: str) -> int:
    path_obj = Path(file_path)
    open_flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    try:
        fd = os.open(file_path, open_flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise InputError(f"Input JSON must be a regular non-symlink file: {path_obj.name}") from None
        if exc.errno == errno.EISDIR or (
            os.name == "nt" and exc.errno == errno.EACCES and path_obj.is_dir()
        ):
            raise InputError(f"Input JSON must be a regular file: {path_obj.name}") from None
        raise
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise InputError(f"Input JSON must be a regular file: {path_obj.name}")
    except Exception:
        os.close(fd)
        raise
    return fd


def check_tracked_containment(path: Path, repo_root: Path, label: str) -> None:
    """Reject symlinked path components between ``repo_root`` and ``path`` and root escapes."""
    root_abs = repo_root.absolute()
    path_abs = path.absolute()
    try:
        rel = path_abs.relative_to(root_abs)
    except ValueError as exc:
        raise InputError(f"{label} escapes repository root: {path.name}") from exc
    if ".." in rel.parts:
        raise InputError(f"Parent directory traversal not permitted for {label}: {path.name}")
    cur = root_abs
    for part in rel.parts[:-1]:
        cur = cur / part
        if cur.is_symlink():
            raise InputError(f"Symlinked directory not permitted for {label}: {cur.name}")
    if path.is_symlink():
        raise InputError(f"Expected regular non-symlink {label}: {path.name}")
    try:
        resolved_root = repo_root.resolve()
        resolved_path = path.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise InputError(f"Unable to resolve {label}: {path.name}") from exc
    if not resolved_path.is_relative_to(resolved_root):
        raise InputError(f"{label} escapes repository root: {path.name}")


def open_regular_nofollow_fd(
    path: Path,
    label: str = "file",
    *,
    root_hint: bool = False,
) -> int:
    """Open a regular non-symlink file without blocking on FIFOs (O_NOFOLLOW | O_NONBLOCK | O_BINARY)."""
    path_obj = Path(path)
    hint = " (verify --root points to a repository checkout)" if root_hint else ""
    if path_obj.is_symlink():
        raise InputError(f"Expected regular non-symlink {label}: {path_obj.name}")
    open_flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    try:
        fd = os.open(os.fspath(path_obj), open_flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise InputError(f"Expected regular non-symlink {label}: {path_obj.name}") from None
        if exc.errno == errno.ENOENT:
            if root_hint:
                raise TrackedInputMissingError(f"Missing {label}: {path_obj.name}{hint}") from None
            raise InputError(f"Missing {label}: {path_obj.name}") from None
        if exc.errno == errno.EISDIR or (
            os.name == "nt" and exc.errno == errno.EACCES and path_obj.is_dir()
        ):
            raise InputError(f"Expected regular non-symlink {label} (got directory): {path_obj.name}") from None
        raise InputError(f"Unable to open {label}: {path_obj.name} ({exc.strerror or exc})") from None
    try:
        st = os.fstat(fd)
        if stat.S_ISDIR(st.st_mode):
            raise InputError(f"Expected regular non-symlink {label} (got directory): {path_obj.name}")
        if not stat.S_ISREG(st.st_mode):
            raise InputError(f"Expected regular non-symlink {label} (non-regular file): {path_obj.name}")
    except Exception:
        os.close(fd)
        raise
    return fd


def read_bounded_regular_file(
    path: Path,
    label: str = "file",
    *,
    max_bytes: int = MAX_JSON_BYTES,
    repo_root: Path | None = None,
    root_hint: bool = False,
) -> bytes:
    """Read a bounded regular non-symlink file safely (FIFO/TOCTOU-resistant)."""
    path_obj = Path(path)
    if repo_root is not None:
        check_tracked_containment(path_obj, repo_root, label)
    fd = open_regular_nofollow_fd(path_obj, label, root_hint=root_hint)
    try:
        st = os.fstat(fd)
        if st.st_size > max_bytes:
            raise InputError(f"{label} exceeds {max_bytes} byte limit")
    except Exception:
        os.close(fd)
        raise
    with os.fdopen(fd, "rb") as stream:
        raw = stream.read(max_bytes + 1)
    if not raw:
        raise InputError(f"{label} is empty")
    if len(raw) > max_bytes:
        raise InputError(f"{label} exceeds {max_bytes} byte limit")
    return raw


def resolve_repo_root(
    repo_root: Path | None = None,
    *,
    anchor: str | Path | None = None,
    parent_levels: int = 2,
) -> Path:
    """Resolve the repository root for tracked D29 benchmark inputs.

    An explicit ``repo_root`` (anything other than ``None`` or literal ``Path(".")``)
    is authoritative and returned unchanged so callers and tests can pin a specific
    checkout or probe missing-file errors. ``None`` or the literal ``.`` sentinel
    auto-detects the package root containing ``pyproject.toml`` and ``config/``
    (preferring ``Path(".")`` when CWD is already a checkout, and falling back to
    the package root when present and safe for shallow ``__file__`` paths).
    """
    if repo_root is not None and Path(repo_root) != Path("."):
        return Path(repo_root)
    cwd = Path(".")
    if (cwd / "pyproject.toml").is_file() and (cwd / "config").is_dir():
        return cwd
    anchor_path = Path(__file__ if anchor is None else anchor)
    try:
        resolved = anchor_path.resolve()
    except OSError:
        return cwd
    if parent_levels >= 0 and len(resolved.parents) > parent_levels:
        pkg_root = resolved.parents[parent_levels]
        if (pkg_root / "pyproject.toml").is_file() and (pkg_root / "config").is_dir():
            return pkg_root
    return cwd


def require_repo_root_dir(
    path: Path,
    *,
    display: object | None = None,
    missing_message: str | None = None,
) -> Path:
    """Validate that ``path`` is an existing non-symlink repository root directory."""
    candidate = Path(path)
    shown = candidate if display is None else display
    if candidate.is_symlink():
        raise InputError(f"Repository root must be a non-symlink directory: {shown}")
    if not candidate.exists():
        raise TrackedInputMissingError(
            missing_message
            if missing_message is not None
            else f"Repository root directory does not exist: {shown}"
        )
    if not candidate.is_dir():
        raise InputError(f"Repository root must be a non-symlink directory: {shown}")
    return candidate


def validate_explicit_repo_root(repo_root: Path | None) -> Path | None:
    """Return ``None`` for ``None`` or the ``'.'`` auto-detect sentinel; otherwise validate directory."""
    if repo_root is None:
        return None
    candidate = Path(repo_root)
    if candidate == Path("."):
        return None
    return require_repo_root_dir(candidate, display=repo_root)


def resolve_validated_repo_root(
    repo_root: Path | None = None,
    *,
    anchor: str | Path | None = None,
    parent_levels: int = 2,
) -> tuple[Path | None, Path]:
    """Validate an explicit root (if given) and resolve the final non-symlink checkout root.

    Returns ``(raw_root, resolved_root)``, where ``raw_root`` is ``None`` for auto-detection
    (``None`` or ``Path(".")``) or the validated explicit ``Path`` otherwise.
    """
    raw_root = validate_explicit_repo_root(repo_root)
    resolved = resolve_repo_root(raw_root, anchor=anchor, parent_levels=parent_levels)
    if raw_root is None:
        require_repo_root_dir(resolved, display=repo_root if repo_root is not None else resolved)
    return raw_root, resolved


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
    root = directory.parents[1] if len(directory.parents) > 1 else None
    if root is not None:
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


def _d29_opt_in_active(kind: str, metadata: dict) -> tuple[bool, bool]:
    flags = D29_OPT_IN_METADATA_FLAGS[kind]
    any_specific = any(metadata.get(flag) for flag in flags)
    generic = bool(metadata.get("opt_in_external_input_supplied")) and not any_specific
    return any_specific, generic


def _d29_reproduction_command(kind: str, metadata: dict) -> str:
    spec = D29_BENCHMARK_SPECS[kind]
    _, generic = _d29_opt_in_active(kind, metadata)
    parts = [f"wombmodels {spec.subcommand} --root <repo-root>"]
    for meta_flag, cli_flag, placeholder in spec.opt_in_options:
        if metadata.get(meta_flag) or generic:
            parts.append(f"{cli_flag} {placeholder}")
    parts.append("--out <new-dir>")
    return " ".join(parts)


def _d29_reproduction_inputs(kind: str, metadata: dict) -> list[str]:
    any_specific, generic = _d29_opt_in_active(kind, metadata)
    if any_specific or generic:
        return ["input_manifest.json", D29_BENCHMARK_SPECS[kind].external_input_label]
    return ["input_manifest.json"]


def reproduction_plan(kind: str, files: dict[str, bytes], metadata: dict) -> dict:
    """Describe what rerunning this bundle would require, without absolute paths.

    The plan travels inside the bundle so a relocated copy stays self-describing.
    Verifying bytes and rerunning the model are separate statuses; neither
    establishes that a model is biologically valid.
    """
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
        **{
            d29_kind: _d29_reproduction_command(d29_kind, metadata)
            for d29_kind in D29_BENCHMARK_SPECS
        },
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
                   else _d29_reproduction_inputs(kind, metadata) if kind in EMPIRICAL_BENCHMARK_BUNDLE_KINDS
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
