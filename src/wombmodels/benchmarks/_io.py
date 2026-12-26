"""Shared bounded safe I/O, CSV ingestion, and output sanitization for D29 benchmarks."""
from __future__ import annotations

import csv
import errno
import io
import math
import os
import posixpath
import stat
import xml.etree.ElementTree as ET
from xml.parsers import expat as pyexpat
import zipfile
import zlib
from pathlib import Path

from ..artifacts import MAX_JSON_BYTES, InputError, decode_json
from ..physics._fitting import MAX_OBS_MAGNITUDE

MAX_CSV_BYTES = 16_000_000
MAX_CSV_ROWS = 50_000
MAX_SERIES = 256
MAX_TIMEPOINTS_PER_SERIES = 5_000

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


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
    stripped = text.lstrip(" ")
    if text.startswith(_FORMULA_PREFIXES) or (stripped and stripped[0] in ("=", "+", "-", "@")):
        return "'" + text
    return text


def _check_tracked_containment(path: Path, repo_root: Path, label: str) -> None:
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
    resolved_root = repo_root.resolve()
    try:
        resolved_path = path.resolve(strict=False)
    except OSError as exc:
        raise InputError(f"Unable to resolve {label}: {path.name}") from exc
    if not resolved_path.is_relative_to(resolved_root):
        raise InputError(f"{label} escapes repository root: {path.name}")


def _open_regular_nofollow_fd(
    path: Path,
    label: str,
    *,
    root_hint: bool = False,
) -> int:
    """Open a regular non-symlink file without blocking on FIFOs (O_NOFOLLOW | O_NONBLOCK)."""
    hint = " (verify --root points to a repository checkout)" if root_hint else ""
    if path.is_symlink():
        raise InputError(f"Expected regular non-symlink {label}: {path.name}")
    open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(os.fspath(path), open_flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise InputError(f"Expected regular non-symlink {label}: {path.name}") from None
        if exc.errno == errno.ENOENT:
            raise InputError(f"Missing {label}: {path.name}{hint}") from None
        if exc.errno == errno.EISDIR:
            raise InputError(f"Expected regular non-symlink {label} (got directory): {path.name}") from None
        raise InputError(f"Unable to open {label}: {path.name} ({exc.strerror or exc})") from None
    try:
        st = os.fstat(fd)
        if stat.S_ISDIR(st.st_mode):
            raise InputError(f"Expected regular non-symlink {label} (got directory): {path.name}")
        if not stat.S_ISREG(st.st_mode):
            raise InputError(f"Expected regular non-symlink {label} (non-regular file): {path.name}")
    except Exception:
        os.close(fd)
        raise
    return fd


def preflight_regular_file(
    path: Path,
    label: str,
    *,
    max_bytes: int = MAX_CSV_BYTES,
    repo_root: Path | None = None,
    root_hint: bool = False,
) -> None:
    """Fast fail-closed preflight check on input path before expensive computation."""
    if repo_root is not None:
        _check_tracked_containment(path, repo_root, label)
    fd = _open_regular_nofollow_fd(path, label, root_hint=root_hint)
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
    if repo_root is not None:
        _check_tracked_containment(path, repo_root, label)
    fd = _open_regular_nofollow_fd(path, label, root_hint=root_hint)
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


def read_bounded_csv_rows(
    path: Path,
    label: str,
    required_cols: set[str],
    *,
    max_bytes: int = MAX_CSV_BYTES,
    max_rows: int = MAX_CSV_ROWS,
    repo_root: Path | None = None,
    root_hint: bool = False,
) -> tuple[bytes, list[dict[str, str]]]:
    """Read and parse bounded UTF-8 CSV via ``io.StringIO(..., newline='')`` with row caps."""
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
        reader = csv.DictReader(io.StringIO(text, newline=""))
        fieldnames = reader.fieldnames
        if fieldnames is None or not required_cols <= set(fieldnames):
            missing = sorted(required_cols - set(fieldnames or ()))
            raise InputError(f"{label} missing required columns: {', '.join(missing)}")
        rows: list[dict[str, str]] = []
        for idx, row in enumerate(reader, start=2):
            if len(rows) >= max_rows:
                raise InputError(f"{label} exceeds maximum row limit ({max_rows})")
            if any(row.get(col) is None for col in required_cols):
                raise InputError(f"Truncated CSV row {idx} in {label}")
            rows.append(row)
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
    text: str,
    field_name: str,
    *,
    allow_negative: bool = False,
    max_abs: float = MAX_OBS_MAGNITUDE,
) -> float:
    try:
        val = float(text)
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
    """Resolve the repository root for tracked D29 benchmark inputs.

    An explicit ``repo_root`` (anything other than ``None`` or literal ``Path(".")``)
    is authoritative and returned unchanged so callers and tests can pin a specific
    checkout or probe missing-file errors. The literal ``.`` sentinel (the CLI
    default) auto-detects the package root containing ``pyproject.toml`` and
    ``config/`` (preferring ``Path(".")`` when CWD is already a checkout, and
    falling back to the package root otherwise).
    """
    if repo_root is not None and Path(repo_root) != Path("."):
        return Path(repo_root)
    cwd = Path(".")
    if (cwd / "pyproject.toml").is_file() and (cwd / "config").is_dir():
        return cwd
    resolved = Path(__file__).resolve()
    if len(resolved.parents) > 3:
        pkg_root = resolved.parents[3]
        if (pkg_root / "pyproject.toml").is_file() and (pkg_root / "config").is_dir():
            return pkg_root
    return cwd


def validate_explicit_repo_root(repo_root: Path | None) -> Path | None:
    """Return ``None`` for ``None`` or the ``'.'`` auto-detect sentinel; otherwise validate directory."""
    if repo_root is None:
        return None
    candidate = Path(repo_root)
    if candidate == Path("."):
        return None
    if candidate.is_symlink() or not candidate.is_dir():
        raise InputError(f"Repository root must be a non-symlink directory: {repo_root}")
    return candidate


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
    pkg_root = Path(__file__).resolve().parents[3]
    if (pkg_root / "pyproject.toml").is_file():
        if resolved.is_relative_to(pkg_root):
            return resolved.is_relative_to((pkg_root / "artifacts").resolve(strict=False))
    return any(part.lower() == "artifacts" for part in resolved.parent.parts)
