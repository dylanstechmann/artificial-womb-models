"""Shared bounded safe I/O, CSV ingestion, and output sanitization for D29 benchmarks."""
from __future__ import annotations

import csv
import io
import math
import os
import posixpath
import xml.etree.ElementTree as ET
from xml.parsers import expat as pyexpat
import zipfile
import zlib
from pathlib import Path

from ..artifacts import (
    MAX_JSON_BYTES,
    InputError,
    check_tracked_containment,
    decode_json,
    open_regular_nofollow_fd,
    read_bounded_regular_file,
    resolve_repo_root as _artifacts_resolve_repo_root,
    resolve_validated_repo_root as _artifacts_resolve_validated_repo_root,
    validate_explicit_repo_root as _artifacts_validate_explicit_repo_root,
)
from ..physics._fitting import MAX_OBS_MAGNITUDE

MAX_CSV_BYTES = 16_000_000
MAX_CSV_ROWS = 50_000
MAX_CSV_COLS = 512
MAX_SERIES = 256
MAX_TIMEPOINTS_PER_SERIES = 5_000

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


def fmt_opt(value: float | None, spec: str = ".4f", fallback: str = "n/a") -> str:
    if value is None:
        return fallback
    return format(value, spec)


def sanitize_md_inline(value: str) -> str:
    """Sanitize untrusted string identifiers for safe Markdown inline/table rendering."""
    cleaned = []
    for ch in str(value):
        code = ord(ch)
        if ch in "\r\n\t":
            cleaned.append(" ")
        elif code < 0x20 or code == 0x7F:
            continue
        elif ch == "`":
            cleaned.append("'")
        elif ch == "|":
            cleaned.append("/")
        elif ch in "<>[]":
            cleaned.append("_")
        else:
            cleaned.append(ch)
    return " ".join("".join(cleaned).split())


def neutralize_csv_formula(value: str) -> str:
    """CWE-1236 spreadsheet formula neutralization for untrusted string/label CSV cells."""
    text = str(value)
    stripped = text.lstrip()
    if text.startswith(_FORMULA_PREFIXES) or (stripped and stripped[0] in ("=", "+", "-", "@")):
        return "'" + text
    return text


def preflight_regular_file(
    path: Path,
    label: str,
    *,
    max_bytes: int = MAX_CSV_BYTES,
    repo_root: Path | None = None,
    root_hint: bool = False,
) -> None:
    """Fast fail-closed preflight check on input path before expensive computation."""
    path_obj = Path(path)
    if repo_root is not None:
        check_tracked_containment(path_obj, repo_root, label)
    fd = open_regular_nofollow_fd(path_obj, label, root_hint=root_hint)
    try:
        st = os.fstat(fd)
        if st.st_size <= 0:
            raise InputError(f"{label} is empty")
        if st.st_size > max_bytes:
            raise InputError(f"{label} exceeds {max_bytes} byte limit")
    finally:
        os.close(fd)


def read_bounded_file(
    path: Path,
    label: str,
    *,
    max_bytes: int = MAX_CSV_BYTES,
    repo_root: Path | None = None,
    root_hint: bool = False,
) -> bytes:
    """Read a bounded regular non-symlink file safely (FIFO/TOCTOU-resistant)."""
    return read_bounded_regular_file(
        path, label, max_bytes=max_bytes, repo_root=repo_root, root_hint=root_hint
    )


def read_bounded_csv_rows(
    path: Path,
    label: str,
    required_cols: set[str],
    *,
    optional_cols: set[str] | None = None,
    max_bytes: int = MAX_CSV_BYTES,
    max_rows: int = MAX_CSV_ROWS,
    repo_root: Path | None = None,
    root_hint: bool = False,
) -> tuple[bytes, list[dict[str, str]]]:
    """Read and parse bounded UTF-8 CSV via ``csv.reader`` with column/row caps and projection."""
    raw = read_bounded_file(
        path, label, max_bytes=max_bytes, repo_root=repo_root, root_hint=root_hint
    )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InputError(f"{label} must be valid UTF-8 text") from exc
    if "\x00" in text:
        raise InputError(f"Malformed CSV syntax in {label}: embedded NUL byte")
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        header = next(reader, None)
        if header is None:
            raise InputError(f"{label} missing required columns: {', '.join(sorted(required_cols))}")
        if len(header) > MAX_CSV_COLS:
            raise InputError(f"{label} exceeds maximum column limit ({MAX_CSV_COLS})")
        header_set = set(header)
        if not required_cols <= header_set:
            missing = sorted(required_cols - header_set)
            raise InputError(f"{label} missing required columns: {', '.join(missing)}")
        proj_cols = (
            required_cols | (optional_cols & header_set)
            if optional_cols is not None
            else required_cols
        )
        proj_indices: dict[str, int] = {}
        for col in sorted(proj_cols):
            if header.count(col) > 1:
                kind = "required" if col in required_cols else "optional"
                raise InputError(f"{label} has duplicate {kind} column: {col}")
            proj_indices[col] = header.index(col)
        rows: list[dict[str, str]] = []
        for idx, row in enumerate(reader, start=2):
            if len(rows) >= max_rows:
                raise InputError(f"{label} exceeds maximum row limit ({max_rows})")
            if len(row) > MAX_CSV_COLS:
                raise InputError(f"{label} row {idx} exceeds maximum column limit ({MAX_CSV_COLS})")
            if any(pos >= len(row) for pos in proj_indices.values()):
                raise InputError(f"Truncated CSV row {idx} in {label}")
            rows.append({col: row[pos] for col, pos in proj_indices.items()})
    except csv.Error as exc:
        raise InputError(f"Malformed CSV syntax in {label}: {exc}") from exc
    if not rows:
        raise InputError(f"{label} has no data rows")
    return raw, rows


def parse_safe_xml_bytes(
    raw: bytes,
    label: str,
    *,
    allow_external_doctype: bool = False,
    max_elements: int = 250_000,
    max_depth: int = 256,
    max_attrs_per_element: int = 512,
    max_total_attrs: int = 250_000,
    max_namespaces: int = 10_000,
    max_namespace_uri_len: int = 512,
    max_comments_and_pis: int = 10_000,
) -> ET.Element:
    """Parse XML bytes fail-closed in a single-pass ``pyexpat`` + ``ET.TreeBuilder`` parse.

    Rejects all entity declarations, unparsed entities, external entity references,
    notations, and inline DTD internal subsets (``<!DOCTYPE ... [ ... ]>``), and
    bounds element count, nesting depth, per-element & cumulative attributes,
    namespace declarations/URI length, and comments/processing instructions inline
    while constructing the ElementTree DOM via ``ET.TreeBuilder``. When
    ``allow_external_doctype`` is True (for NCBI/PMC JATS XML headers that carry a
    read-only public DTD identifier without an internal subset), an external-only
    ``<!DOCTYPE`` header is permitted while parameter-entity parsing stays disabled.
    """
    if not raw:
        raise InputError(f"{label} XML payload is empty")
    elem_count = 0
    depth = 0
    total_attrs = 0
    ns_count = 0
    misc_count = 0
    builder = ET.TreeBuilder()

    def _reject_entity(*_args, **_kwargs):
        raise InputError(f"{label} rejected: XML entity/notation declarations are forbidden")

    def _reject_ext_ref(*_args, **_kwargs):
        raise InputError(f"{label} rejected: external XML entity references are forbidden")

    def _on_doctype(_name, _sysid, _pubid, has_internal_subset):
        if has_internal_subset or not allow_external_doctype:
            raise InputError(f"{label} rejected: forbidden XML DOCTYPE declaration")

    def _on_start(name, attrs):
        nonlocal elem_count, depth, total_attrs
        elem_count += 1
        if elem_count > max_elements:
            raise InputError(f"{label} exceeds XML element cap ({max_elements})")
        depth += 1
        if depth > max_depth:
            raise InputError(f"{label} exceeds XML nesting depth cap ({max_depth})")
        n_attrs = len(attrs)
        if n_attrs > max_attrs_per_element:
            raise InputError(f"{label} exceeds per-element attribute cap ({max_attrs_per_element})")
        total_attrs += n_attrs
        if total_attrs > max_total_attrs:
            raise InputError(f"{label} exceeds cumulative XML attribute cap ({max_total_attrs})")
        tag = "{" + name if "}" in name else name
        if attrs:
            fixed_attrs = {("{" + k if "}" in k else k): v for k, v in attrs.items()}
        else:
            fixed_attrs = {}
        builder.start(tag, fixed_attrs)

    def _on_end(name):
        nonlocal depth
        if depth > 0:
            depth -= 1
        builder.end("{" + name if "}" in name else name)

    def _on_namespace(_prefix, uri):
        nonlocal ns_count
        ns_count += 1
        if ns_count > max_namespaces:
            raise InputError(f"{label} exceeds XML namespace declaration cap ({max_namespaces})")
        if uri is not None and len(uri) > max_namespace_uri_len:
            raise InputError(f"{label} exceeds XML namespace URI length cap ({max_namespace_uri_len})")

    def _on_misc(*_args):
        nonlocal misc_count
        misc_count += 1
        if misc_count > max_comments_and_pis:
            raise InputError(f"{label} exceeds XML comment/PI cap ({max_comments_and_pis})")

    parser = pyexpat.ParserCreate(namespace_separator="}")
    parser.buffer_text = True
    parser.SetParamEntityParsing(pyexpat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.StartDoctypeDeclHandler = _on_doctype
    parser.EntityDeclHandler = _reject_entity
    parser.UnparsedEntityDeclHandler = _reject_entity
    parser.NotationDeclHandler = _reject_entity
    parser.ExternalEntityRefHandler = _reject_ext_ref
    parser.StartElementHandler = _on_start
    parser.EndElementHandler = _on_end
    parser.CharacterDataHandler = builder.data
    parser.StartNamespaceDeclHandler = _on_namespace
    parser.CommentHandler = _on_misc
    parser.ProcessingInstructionHandler = _on_misc
    try:
        parser.Parse(raw, True)
        root = builder.close()
    except InputError:
        raise
    except (pyexpat.ExpatError, ET.ParseError, LookupError) as exc:
        raise InputError(f"Malformed XML in {label}: {exc}") from None
    except MemoryError:
        raise InputError(f"XML payload too large to parse in memory: {label}") from None
    if root is None:
        raise InputError(f"Malformed XML in {label}: no root element found")
    return root


def validate_zip_archive(
    zf: zipfile.ZipFile,
    *,
    max_entries: int,
    max_member_bytes: int,
    max_uncompressed: int,
    label: str,
) -> list[str]:
    """Validate ZIP archive entry count, path safety, uniqueness, encryption, and declared sizes."""
    infos = zf.infolist()
    if not infos:
        raise InputError(f"Empty archive in {label}")
    if len(infos) > max_entries:
        raise InputError(f"{label} exceeds {max_entries} member limit")
    seen_norm: set[str] = set()
    names: list[str] = []
    total_declared = 0
    for info in infos:
        name = info.filename
        if name.startswith("/") or "\\" in name or ":" in name:
            raise InputError(f"Unsafe ZIP member path in {label}: {name!r}")
        if not name or "\x00" in name or ".." in name.split("/"):
            raise InputError(f"Unsafe ZIP member path in {label}: {name!r}")
        norm = posixpath.normpath(name)
        if not norm or norm == "." or norm.startswith("..") or norm.startswith("/"):
            raise InputError(f"Unsafe normalized ZIP member path in {label}: {name!r}")
        if norm in seen_norm:
            raise InputError(f"Duplicate ZIP member rejected in {label}: {name!r}")
        seen_norm.add(norm)
        if info.flag_bits & 0x1:
            raise InputError(f"Encrypted ZIP member rejected in {label}: {name!r}")
        if info.file_size < 0 or info.file_size > max_member_bytes:
            raise InputError(
                f"ZIP member {name!r} exceeds uncompressed size cap ({max_member_bytes} bytes) in {label}"
            )
        total_declared += info.file_size
        if total_declared > max_uncompressed:
            raise InputError(
                f"{label} exceeds total uncompressed size cap ({max_uncompressed} bytes)"
            )
        names.append(name)
    return names


def read_bounded_zip_member(
    zf: zipfile.ZipFile,
    member_name: str,
    *,
    max_member_bytes: int,
    max_total_uncompressed: int,
    budget: list[int],
    label: str,
) -> bytes:
    """Read a ZIP member with per-member and cumulative decompressed byte caps."""
    try:
        info = zf.getinfo(member_name)
    except KeyError as exc:
        raise InputError(f"Missing required archive member {member_name!r} in {label}") from exc

    if info.flag_bits & 0x1:
        raise InputError(f"Encrypted archive member not permitted in {label}: {member_name!r}")
    if info.file_size < 0 or info.file_size > max_member_bytes:
        raise InputError(
            f"Archive member {member_name!r} exceeds uncompressed limit "
            f"({max_member_bytes} bytes) in {label}"
        )

    chunks: list[bytes] = []
    member_total = 0
    try:
        with zf.open(info, "r") as stream:
            while True:
                rem_member = max_member_bytes - member_total
                rem_total = max_total_uncompressed - budget[0]
                remaining = rem_member if rem_member < rem_total else rem_total
                if remaining < 0:
                    raise InputError(
                        f"Archive decompressed payload exceeds {max_total_uncompressed} byte cap in {label}"
                    )
                read_size = min(65536, remaining + 1)
                chunk = stream.read(read_size)
                if not chunk:
                    break
                member_total += len(chunk)
                budget[0] += len(chunk)
                if member_total > max_member_bytes:
                    raise InputError(
                        f"Archive member {member_name!r} exceeds uncompressed limit "
                        f"({max_member_bytes} bytes) in {label}"
                    )
                if budget[0] > max_total_uncompressed:
                    raise InputError(
                        f"Archive decompressed payload exceeds {max_total_uncompressed} byte cap in {label}"
                    )
                chunks.append(chunk)
    except InputError:
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        NotImplementedError,
        zlib.error,
        EOFError,
        RuntimeError,
        OSError,
        ValueError,
    ) as exc:
        raise InputError(
            f"Corrupt or unreadable archive member {member_name!r} in {label}: {exc}"
        ) from exc
    return b"".join(chunks)


def read_bounded_json_object(
    path: Path,
    label: str,
    *,
    max_bytes: int = MAX_JSON_BYTES,
    repo_root: Path | None = None,
    root_hint: bool = False,
) -> tuple[bytes, dict]:
    """Read a bounded regular non-symlink JSON file and require a top-level JSON object."""
    raw = read_bounded_file(
        path, label, max_bytes=max_bytes, repo_root=repo_root, root_hint=root_hint
    )
    data = decode_json(raw)
    if not isinstance(data, dict):
        raise InputError(f"Expected JSON object in {label}: {path.name}")
    return raw, data


def parse_finite_float(
    text: object,
    field_name: str,
    *,
    allow_negative: bool = False,
    max_abs: float = MAX_OBS_MAGNITUDE,
) -> float:
    if isinstance(text, bool):
        raise InputError(f"Non-numeric {field_name}: {text!r}")
    try:
        val = float(text)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise InputError(f"Non-numeric {field_name}: {text!r}") from exc
    if not math.isfinite(val):
        raise InputError(f"Nonfinite {field_name}: {text!r}")
    if not allow_negative and val < 0.0:
        raise InputError(f"Negative {field_name}: {val}")
    if abs(val) > max_abs:
        raise InputError(f"{field_name} exceeds finite magnitude bound ({max_abs:.1e}): {val}")
    return val


def resolve_repo_root(repo_root: Path | None) -> Path:
    """Resolve the repository root for tracked D29 benchmark inputs."""
    return _artifacts_resolve_repo_root(repo_root, anchor=__file__, parent_levels=3)


def validate_explicit_repo_root(repo_root: Path | None) -> Path | None:
    """Return ``None`` for ``None`` or the ``'.'`` auto-detect sentinel; otherwise validate directory."""
    return _artifacts_validate_explicit_repo_root(repo_root)


def resolve_validated_repo_root(repo_root: Path | None) -> tuple[Path | None, Path]:
    """Validate an explicit root (if given) and resolve the final non-symlink checkout root."""
    return _artifacts_resolve_validated_repo_root(repo_root, anchor=__file__, parent_levels=3)


def build_d29_provenance(
    *,
    species_and_material_scope: str,
    developmental_stage: str,
    execution_mode: str,
    artifacts_directory_consulted: bool,
    credits: list[str],
    extra_guardrails: dict[str, object] | None = None,
) -> tuple[dict[str, object], dict[str, object]]:
    """Return canonical aligned ``(report_fields, metadata_fields)`` for D29 benchmarks."""
    scientific_review = "not_established_by_this_tool"
    guardrails: dict[str, object] = {
        "biological_gates_advanced": 0,
        "biological_validation_claim": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "protocol_instruction": False,
        "cross_species_pooling": False,
        "author_contacted": False,
        "artifacts_directory_consulted": bool(artifacts_directory_consulted),
    }
    if extra_guardrails:
        guardrails.update(extra_guardrails)
    common_scalars: dict[str, object] = {
        "decision_authorization": "D29",
        "species_and_material_scope": species_and_material_scope,
        "developmental_stage": developmental_stage,
        "execution_mode": execution_mode,
        "biological_gates_advanced": 0,
        "biological_validation_claim": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "protocol_instruction": False,
        "cross_species_pooling": False,
        "author_contacted": False,
        "artifacts_directory_consulted": bool(artifacts_directory_consulted),
        "scientific_review": scientific_review,
    }
    report_fields: dict[str, object] = {
        **common_scalars,
        "attribution": {
            "project_framing": "Personal hobby and learning project with visible AI-assisted software development.",
            "credits": list(credits),
        },
        "guardrails": guardrails,
    }
    return report_fields, dict(common_scalars)


def is_under_artifacts_dir(path: Path, repo_root: Path | None = None) -> bool:
    """Return True if ``path`` resolves inside the repository ``artifacts`` directory.

    When ``repo_root`` is supplied it is authoritative: the result is True only if ``path``
    resolves under ``<repo_root>/artifacts``, regardless of any ``artifacts`` segments
    elsewhere in the path. With ``repo_root=None`` the package root is derived when a
    ``pyproject.toml`` is present; a path inside that root is judged only by containment in
    the root's ``artifacts`` directory, while a path outside any known root falls back to a
    case-insensitive ``artifacts`` path-segment heuristic. The literal ``.`` (the CLI
    default) means automatic package-root detection rather than an authoritative root.
    """
    if repo_root is not None and Path(repo_root) == Path("."):
        repo_root = None
    resolved = path.resolve(strict=False)
    if repo_root is not None:
        resolved_root = repo_root.resolve(strict=False)
        return resolved.is_relative_to((resolved_root / "artifacts").resolve(strict=False))
    resolved_mod = Path(__file__).resolve()
    if len(resolved_mod.parents) > 3:
        pkg_root = resolved_mod.parents[3]
        if (pkg_root / "pyproject.toml").is_file():
            if resolved.is_relative_to(pkg_root):
                return resolved.is_relative_to((pkg_root / "artifacts").resolve(strict=False))
    return any(part.lower() == "artifacts" for part in resolved.parent.parts)
