"""Wave C Module 2B: 13C Carbon-Partitioning & Flux-Identifiability Benchmark.

Pure Python standard library implementation (Python 3.10+, zero third-party
dependencies). Supports two cleanly separated execution modes:

1. **Default clean-checkout mode** (no optional workbook flags supplied):
   Never consults ``artifacts/`` (``artifacts_directory_consulted: false``).
   Runs all five mathematical identifiability proofs and synthetic recovery
   diagnostics from ``wombmodels.physics.metabolic_partitioning`` plus
   synthetic verification of G6P shuffling decomposition, PPP purine routing,
   and 3-compartment kinetic transfer ODEs.
2. **Opt-in local empirical analysis mode** (``--solmonson-fig2 <xlsx>`` and/or
   ``--solmonson-edfig5 <xlsx>``):
   Ingests the Solmonson et al. (2022, *Nature* 604:349-353, CC BY 4.0)
   supplementary source-data workbooks (``MOESM5`` Figure 2 and ``MOESM10``
   Extended Data Figure 5) through a bounded, DTD-rejecting, fail-closed pure
   stdlib OOXML reader that enforces zero formulas on every raw measurement
   cell (including shared-formula followers ``<f t="shared" si="..."/>`` where
   ``f.text is None``) and performs read-only formula auditing on derived rows
   without executing Excel formulas.

Personal hobby and learning project with visible AI-assisted development;
full credit to Solmonson et al. (2022, *Nature* 604:349-353, CC BY 4.0).
Outputs are computational/retrospective identifiability analyses and MUST NOT
be treated as clinical setpoints, prospective biological validation, or wet-lab
protocol instructions.
"""

from __future__ import annotations

import csv
import io
import math
import posixpath
import re
import urllib.parse
import xml.etree.ElementTree as ET
from xml.parsers import expat as pyexpat
import zipfile
import zlib
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from wombmodels.artifacts import InputError, json_bytes, publish_bundle, sha256
from wombmodels.benchmarks._io import (
    fmt_opt,
    is_under_artifacts_dir,
    neutralize_csv_formula,
    preflight_regular_file,
    read_bounded_file,
    sanitize_md_inline,
)
from wombmodels.physics import metabolic_partitioning as mp

RESULT_KIND = "dimensional_carbon_partitioning_benchmark"  # SECRETS-GUARD-IGNORE: public bundle kind identifier, not a credential

MAX_XLSX_BYTES = 32 * 1024 * 1024
MAX_XLSX_MEMBERS = 256
MAX_XLSX_UNCOMPRESSED_BYTES = 32 * 1024 * 1024
# Selected-worksheet bound: accumulated cells across the sheets actually read, charged
# when each ``<c>`` start is seen so the cap bounds open nested cell states as well as
# completed cells.
MAX_XLSX_CELLS = 500_000
# Bound on simultaneously open nested ``<c>`` elements. Each open cell keeps a state dict
# and detach stack slot, so an unbounded nesting chain would otherwise grow live memory
# even when every cell is a ref-less shell; 512 is far above real worksheet nesting.
MAX_XLSX_CELL_DEPTH = 512
MAX_XLSX_SHARED_STRINGS = 250_000
# Cumulative XML event budget across every parsed XML member of one workbook. Each
# event (start, end, comment or PI) costs one unit, plus one per attribute on a start
# event, plus one per namespace declaration. Sized to cover the full MAX_XLSX_CELLS and
# MAX_XLSX_SHARED_STRINGS caps in the worst 20-event cell shape (row+c+f+v+is+t with
# attribute-bearing f/is) and the measured 38-event two-run rich shared-string shape
# (si+r+rPr+five property children+t per run, attribute-bearing r/rPr), with headroom.
# The per-element attribute, cumulative namespace and element caps below still bound
# single-shape floods.
MAX_XLSX_XML_EVENTS = MAX_XLSX_CELLS * 20 + MAX_XLSX_SHARED_STRINGS * 40 + 100_000
# Total elements across every parsed member of one workbook, sized to cover the full
# MAX_XLSX_CELLS and MAX_XLSX_SHARED_STRINGS caps at 7 elements per selected cell (the
# measured worst two-cell row shape row+c+f+v+c+is+t) and 17 per measured two-run rich
# shared string (si, then r+rPr with five property children and t per run), with
# structural slack, so empty-element floods that carry no cells are bounded. The
# per-element attribute and cumulative namespace caps below bound single-shape floods.
MAX_XLSX_XML_ELEMENTS = MAX_XLSX_CELLS * 7 + MAX_XLSX_SHARED_STRINGS * 17 + 100_000
# Cumulative ``xmlns=``/``xmlns:`` declarations across every parsed member of one
# workbook; namespace declarations are invisible to ``len(elem.attrib)``, so an exact
# expat pre-pass counts them and they need their own cap.
MAX_XLSX_NAMESPACE_DECLS = 250_000
# Longest accepted namespace URI, in characters. Expanded names retain the URI per
# element, so a long URI multiplied across the full element cap would otherwise grow
# the DOM working set without bound.
MAX_XLSX_NAMESPACE_URI_CHARS = 256
# Per-element attribute cap, so one element with millions of attributes cannot pass.
MAX_XLSX_ATTRIBUTES_PER_ELEMENT = 250_000

_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

_CELL_REF_RE = re.compile(r"^([A-Z]{1,4})([1-9][0-9]*)$")
_DTD_ENTITY_RE = re.compile(rb"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)

IDENTIFIABILITY_THEOREM_COLUMNS: tuple[str, ...] = (
    "theorem_id",
    "passed",
    "primary_metric_name",
    "primary_metric_value",
    "secondary_metric_name",
    "secondary_metric_value",
    "statement",
)

TCA_FIT_COLUMNS: tuple[str, ...] = (
    "scope",
    "stratum_id",
    "n_specimens",
    "precursor_proxy",
    "observed_panel",
    "alpha_pdh",
    "phi_pc",
    "phi_unlab_oaa",
    "phi_gln",
    "phi_post_akg",
    "rmse",
    "effective_rank",
    "condition_number_jtj",
    "cit2_over_pyr3_rom",
    "cit2_over_pyr3_mor",
    "suc2_over_cit2_rom",
    "suc2_over_cit2_mor",
    "mal2_over_cit2_rom",
    "mal2_over_cit2_mor",
    "alpha_pdh_pos_skew_span",
    "alpha_pdh_lac_minus_pyr_shift",
)

KINETIC_G6P_COLUMNS: tuple[str, ...] = (
    "analysis_type",
    "source_sheet",
    "compartment_or_group",
    "time_or_stage",
    "n_samples",
    "metric_1_name",
    "metric_1_value",
    "metric_2_name",
    "metric_2_value",
    "metric_3_name",
    "metric_3_value",
    "note",
)


# ---------------------------------------------------------------------------
# Bounded Safe Pure-Stdlib OOXML Reader
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OoxmlCell:
    """Single parsed OOXML worksheet cell preserving formula metadata."""

    ref: str
    col: int
    row: int
    value: float | str | bool | None
    has_formula: bool
    formula_text: str | None
    formula_type: str | None
    formula_si: str | None
    formula_ref: str | None


@dataclass(frozen=True)
class OoxmlSheet:
    """Parsed OOXML worksheet keyed by ``(col_index_1based, row_index_1based)``."""

    name: str
    target_path: str
    cells: dict[tuple[int, int], OoxmlCell]
    max_col: int
    max_row: int


def _col_letters_to_index(letters: str) -> int:
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - 64)
    return idx


def _parse_cell_ref(ref: str) -> tuple[int, int]:
    m = _CELL_REF_RE.match(ref)
    if not m:
        raise InputError(f"Malformed OOXML cell reference: {ref!r}")
    return _col_letters_to_index(m.group(1)), int(m.group(2))


def _normalize_zip_member(path_text: str, label: str) -> str:
    cleaned = path_text.replace("\\", "/")
    if cleaned.startswith("/"):
        cleaned = cleaned.lstrip("/")
    if not cleaned or ".." in cleaned.split("/"):
        raise InputError(f"Unsafe OOXML archive path in {label}: {path_text!r}")
    norm = posixpath.normpath(cleaned)
    if norm.startswith("..") or norm.startswith("/"):
        raise InputError(f"Unsafe normalized OOXML path in {label}: {path_text!r}")
    return norm


class _XmlSecurityError(InputError):
    """Internal fail-closed sentinel raised when expat encounters a DTD or entity declaration."""


def _reject_dtd_declaration(data: bytes, label: str, member: str) -> None:
    """Fail closed on ``<!DOCTYPE``/``<!ENTITY`` in 8-bit or NUL-interleaved UTF-16 XML bytes."""
    if _DTD_ENTITY_RE.search(data.replace(b"\x00", b"")):
        raise InputError(f"XML DTD/ENTITY declaration rejected in {label} member {member!r}")


def _charge_namespace_declarations(
    data: bytes,
    *,
    label: str,
    member_name: str,
    event_counter: list[int],
    element_counter: list[int] | None = None,
    ns_counter: list[int] | None = None,
) -> None:
    """Charge the exact ``xmlns=``/``xmlns:`` declarations from an expat pre-pass.

    Namespace declarations are invisible to ``len(elem.attrib)`` and keyword counting
    misreads spaced ``xmlns = "u"`` or text ``xmlns=``, so a dedicated
    ``StartNamespaceDeclHandler`` pass counts them exactly before the real parse. The
    parser uses the same expat namespace mode and ``}`` expanded-name separator as
    ElementTree, so legal spaced URIs such as ``xmlns="urn:foo bar"`` and duplicate
    same-prefix declarations are accepted or rejected exactly as they are by ET.

    The pass is a fail-fast preflight: a ``StartElementHandler`` raises as soon as the
    cumulative element or per-element attribute cap is crossed, before a DOM is built,
    and over-long namespace URIs are rejected in the declaration handler so retained
    expanded names stay bounded. ``InputError`` from any handler propagates unchanged.
    UTF-16 payloads are parsed as-is so expat can honour the BOM/encoding declaration;
    the common UTF-8 path parses the NUL-stripped bytes.
    """
    normalized = data.replace(b"\x00", b"")
    parser = pyexpat.ParserCreate(namespace_separator="}")
    ns_count = 0
    ns = ns_counter if ns_counter is not None else [0]
    elems = element_counter if element_counter is not None else [0]

    def _count_decl(_prefix: str | None, uri: str | None) -> None:
        nonlocal ns_count
        ns_count += 1
        ns[0] += 1
        if uri is not None and len(uri) > MAX_XLSX_NAMESPACE_URI_CHARS:
            raise InputError(
                f"OOXML namespace URI exceeds {MAX_XLSX_NAMESPACE_URI_CHARS} characters "
                f"(observed {len(uri)}) in {label} at member {member_name!r}"
            )
        if ns[0] > MAX_XLSX_NAMESPACE_DECLS:
            raise InputError(
                f"OOXML namespace declaration limit exceeded (cumulative {ns[0]}, "
                f"limit {MAX_XLSX_NAMESPACE_DECLS}) in {label} at member {member_name!r}"
            )

    def _count_element(_name: str, attrs: dict[str, str]) -> None:
        elems[0] += 1
        if elems[0] > MAX_XLSX_XML_ELEMENTS:
            raise InputError(
                f"OOXML element limit exceeded ({MAX_XLSX_XML_ELEMENTS} elements) "
                f"in {label} at member {member_name!r}"
            )
        attr_count = len(attrs)
        if attr_count > MAX_XLSX_ATTRIBUTES_PER_ELEMENT:
            raise InputError(
                f"OOXML attribute limit exceeded: element carries {attr_count} attributes "
                f"(limit {MAX_XLSX_ATTRIBUTES_PER_ELEMENT}) in {label} at member {member_name!r}"
            )

    parser.StartNamespaceDeclHandler = _count_decl
    parser.StartElementHandler = _count_element
    try:
        parser.Parse(data if b"\x00" in data else normalized, True)
    except InputError:
        raise
    except (pyexpat.ExpatError, LookupError) as exc:
        raise InputError(f"Malformed XML in {label} member {member_name!r}: {exc}") from exc
    del parser
    event_counter[0] += ns_count
    if event_counter[0] > MAX_XLSX_XML_EVENTS:
        raise InputError(
            f"OOXML XML event budget exceeded ({MAX_XLSX_XML_EVENTS} events, attributes "
            f"counted) in {label} at member {member_name!r}"
        )


def _iterparse_counted(
    data: bytes,
    *,
    label: str,
    member_name: str,
    event_counter: list[int],
    element_counter: list[int] | None = None,
    ns_counter: list[int] | None = None,
    charge_namespaces: bool = True,
) -> Iterable[tuple[str, ET.Element]]:
    """Stream XML events while charging shared event, element and namespace budgets.

    Comments and processing instructions are charged as events. The element cap and the
    per-element attribute cap are evaluated on each emitted ``start`` event. When the
    namespace pre-pass runs it already counted and preflighted every element, so the
    element counter is restored to its prior cumulative value afterwards and the
    following parse does not double-count; namespace and event charges from the
    pre-pass remain.
    """
    elems = element_counter if element_counter is not None else [0]
    ns = ns_counter if ns_counter is not None else [0]
    if charge_namespaces:
        base_elems = elems[0]
        _charge_namespace_declarations(
            data,
            label=label,
            member_name=member_name,
            event_counter=event_counter,
            element_counter=elems,
            ns_counter=ns,
        )
        elems[0] = base_elems
    for event, elem in ET.iterparse(
        io.BytesIO(data), events=("start", "end", "comment", "pi")
    ):
        if event == "start":
            elems[0] += 1
            if elems[0] > MAX_XLSX_XML_ELEMENTS:
                raise InputError(
                    f"OOXML element limit exceeded ({MAX_XLSX_XML_ELEMENTS} elements) "
                    f"in {label} at member {member_name!r}"
                )
            attr_count = len(elem.attrib)
            if attr_count > MAX_XLSX_ATTRIBUTES_PER_ELEMENT:
                raise InputError(
                    f"OOXML attribute limit exceeded: element carries {attr_count} attributes "
                    f"(limit {MAX_XLSX_ATTRIBUTES_PER_ELEMENT}) in {label} at member {member_name!r}"
                )
            event_counter[0] += 1 + attr_count
        else:
            event_counter[0] += 1
        if event_counter[0] > MAX_XLSX_XML_EVENTS:
            raise InputError(
                f"OOXML XML event budget exceeded ({MAX_XLSX_XML_EVENTS} events, attributes "
                f"counted) in {label} at member {member_name!r}"
            )
        yield event, elem


def _safe_parse_xml(
    data: bytes,
    label: str,
    member_name: str,
    *,
    event_counter: list[int] | None = None,
    element_counter: list[int] | None = None,
    ns_counter: list[int] | None = None,
) -> ET.Element:
    """Parse XML fail-closed, rejecting DTD/ENTITY declarations in ANY encoding (incl. UTF-16)."""
    _reject_dtd_declaration(data, label, member_name)
    counter = event_counter if event_counter is not None else [0]
    ns = ns_counter if ns_counter is not None else [0]
    elems = element_counter if element_counter is not None else [0]
    base_elems = elems[0]
    _charge_namespace_declarations(
        data,
        label=label,
        member_name=member_name,
        event_counter=counter,
        element_counter=elems,
        ns_counter=ns,
    )
    # The pre-pass already counted and preflighted this member's elements; restore the
    # prior cumulative value so the following iterparse does not double-count.
    elems[0] = base_elems
    checker = pyexpat.ParserCreate()

    def _reject_dtd(*_args: object, **_kwargs: object) -> None:
        raise _XmlSecurityError(
            f"XML DTD/ENTITY declaration rejected in {label} member {member_name!r}"
        )

    checker.StartDoctypeDeclHandler = _reject_dtd
    checker.EntityDeclHandler = _reject_dtd
    checker.UnparsedEntityDeclHandler = _reject_dtd
    checker.NotationDeclHandler = _reject_dtd
    checker.ExternalEntityRefHandler = lambda *_args: 0
    try:
        checker.Parse(data, True)
        del checker
        root: ET.Element | None = None
        for event, elem in _iterparse_counted(
            data,
            label=label,
            member_name=member_name,
            event_counter=counter,
            element_counter=elems,
            ns_counter=ns,
            charge_namespaces=False,
        ):
            if event == "start" and root is None:
                root = elem
        if root is None:
            raise ET.ParseError("no element found")
        return root
    except InputError:
        raise
    except (pyexpat.ExpatError, ET.ParseError, LookupError, ValueError) as exc:
        raise InputError(f"Malformed XML in {label} member {member_name!r}: {exc}") from exc


def _read_bounded_zip_member(
    zf: zipfile.ZipFile,
    member_name: str,
    *,
    budget: list[int],
    label: str,
) -> bytes:
    """Read a ZIP member with per-member & cumulative decompressed caps + DTD rejection."""
    try:
        info = zf.getinfo(member_name)
    except KeyError as exc:
        raise InputError(f"Missing required OOXML member {member_name!r} in {label}") from exc

    if info.flag_bits & 0x1:
        raise InputError(f"Encrypted OOXML member not permitted in {label}: {member_name!r}")
    if info.file_size > MAX_XLSX_UNCOMPRESSED_BYTES:
        raise InputError(
            f"OOXML member {member_name!r} exceeds uncompressed limit "
            f"({MAX_XLSX_UNCOMPRESSED_BYTES} bytes) in {label}"
        )

    chunks: list[bytes] = []
    member_total = 0
    try:
        with zf.open(info, "r") as stream:
            while True:
                remaining = MAX_XLSX_UNCOMPRESSED_BYTES - budget[0]
                read_size = min(65536, max(1, remaining + 1))
                chunk = stream.read(read_size)
                if not chunk:
                    break
                member_total += len(chunk)
                budget[0] += len(chunk)
                if member_total > MAX_XLSX_UNCOMPRESSED_BYTES or budget[0] > MAX_XLSX_UNCOMPRESSED_BYTES:
                    raise InputError(
                        f"OOXML decompressed payload exceeds {MAX_XLSX_UNCOMPRESSED_BYTES} byte cap in {label}"
                    )
                chunks.append(chunk)
    except InputError:
        raise
    except (
        zipfile.BadZipFile,
        NotImplementedError,
        zlib.error,
        EOFError,
        RuntimeError,
        OSError,
        ValueError,
    ) as exc:
        raise InputError(
            f"Corrupt or unreadable OOXML member {member_name!r} in {label}: {exc}"
        ) from exc
    data = b"".join(chunks)
    _reject_dtd_declaration(data, label, member_name)
    return data


def read_safe_ooxml_workbook(
    path: Path,
    label: str,
    *,
    required_sheets: Sequence[str] | None = None,
) -> tuple[bytes, dict[str, OoxmlSheet]]:
    """Read an ``.xlsx`` workbook safely using bounded pure-stdlib ``zipfile`` + ``ElementTree``.

    Security & integrity guarantees:
    * Compressed archive size ``<= 32 MB`` (via ``read_bounded_file``, non-symlink regular file).
    * Archive member count ``<= 256``, no encrypted entries, no path traversal.
    * Per-member and cumulative decompressed XML bytes ``<= 32 MB``.
    * At most ``MAX_XLSX_CELLS`` cells across the selected worksheets (including
      ref-less ``<c/>`` shells), charged at each ``<c>`` start so the bound applies
      before any cell state is allocated and also caps a deep open-cell chain; at most
      ``MAX_XLSX_CELL_DEPTH`` cells may be open at once. Worksheets stream through
      ``iterparse`` so a large sheet never materializes as a second full DOM.
    * At most ``MAX_XLSX_ATTRIBUTES_PER_ELEMENT`` attributes on any single element
      and ``MAX_XLSX_XML_ELEMENTS`` elements across every parsed member, both evaluated
      on each emitted ``start`` event; at most ``MAX_XLSX_NAMESPACE_DECLS`` cumulative
      ``xmlns=``/``xmlns:`` declarations and ``MAX_XLSX_NAMESPACE_URI_CHARS`` characters
      per namespace URI. An exact expat pre-pass runs before any DOM is built for a
      member and fails fast on an element or attribute flood and on the cumulative
      namespace budget; it uses the same expat namespace mode and ``}`` separator as
      ElementTree, so acceptance and rejection are identical to ET, duplicate
      same-prefix declarations included. Plus a cumulative ``MAX_XLSX_XML_EVENTS``
      event budget that charges each event (start, end, comment or PI), every attribute
      a start event carries and every namespace declaration; the caps cover 7 elements
      and 20 events per measured worst two-cell row plus 17/38 per measured two-run rich
      shared string; these are the effective bounds against element floods (e.g.
      millions of empty rows or ``<a/>`` runs) that carry no cells. Worst-case time
      stays linear (about a minute at the 7.85M element cap), while live memory stays
      bounded: every ended element is detached from its true parent and cleared, so
      only the open ancestor chain plus the open cell state stack is retained and
      everything closed is dropped rather than held until the member ends.
    * Rejects ``<!DOCTYPE`` and ``<!ENTITY`` declarations before XML parsing.
    * Records ``has_formula`` on every open ancestor whenever a descendant ``<f>`` sits
      under a cell, so shared-formula followers (``<f t="shared" si="..."/>`` with no
      text) and nested formula markers are caught fail-closed. Only the innermost open
      cell captures formula text/type/si/ref, and only from direct children, first-wins;
      ``<v>`` capture is direct-child and first-wins, the ``<is>`` flag is sticky, every
      captured descendant ``<t>`` text is joined (a duplicate ``<is>`` concatenates its
      runs), and ``t="shared"`` without ``<is>`` falls through to the plain numeric branch
      (the ``<v>`` is parsed literally, not resolved through the shared-string table).
      Nested ``<c>`` wrappers push their own cell state, so an inner cell never
      drops its outer cell. A cell may omit ``r`` only when it is formula-free (leaf or
      wrapper): ref-less formula-free cells are accepted, but any direct value they carry
      is dropped (and unvalidated); a ref-less wrapper cell above any descendant formula
      is rejected at cell
      end, as is a ref-less cell that carries a formula of its own, so a formula can never
      disappear with an address-less shell. Duplicate coordinates are merged rather than
      overwritten: the last present value wins, and a value-less later duplicate never clears
      an earlier value; a typed empty (``str``/``e``) counts as value-less, while an empty
      ``<is/>`` yields ``""`` and counts as present. Formula presence is OR-ed, and
      formula metadata is the first non-None value from either side, so a raw outer wrapper
      cannot erase an inner value or formula at the same ref. A nested
      ``<row>`` inside an open cell is not supported and fails at row end with the
      unclosed-cell-state error.
    """
    try:
        return _read_safe_ooxml_workbook_impl(path, label, required_sheets=required_sheets)
    except MemoryError:
        raise InputError(f"Workbook is too large to read in memory: {label}") from None


def _read_safe_ooxml_workbook_impl(
    path: Path,
    label: str,
    *,
    required_sheets: Sequence[str] | None = None,
) -> tuple[bytes, dict[str, OoxmlSheet]]:
    raw = read_bounded_file(path, label, max_bytes=MAX_XLSX_BYTES)
    try:
        zf_ctx = zipfile.ZipFile(io.BytesIO(raw), "r")
    except (zipfile.BadZipFile, NotImplementedError, ValueError) as exc:
        raise InputError(f"Malformed or unsupported OOXML ZIP archive in {label}") from exc

    with zf_ctx as zf:
        infos = zf.infolist()
        if not infos:
            raise InputError(f"Empty OOXML archive in {label}")
        if len(infos) > MAX_XLSX_MEMBERS:
            raise InputError(f"OOXML archive exceeds {MAX_XLSX_MEMBERS} member limit in {label}")
        seen_norm_names: set[str] = set()
        for info in infos:
            norm_name = _normalize_zip_member(info.filename, label)
            if norm_name in seen_norm_names:
                raise InputError(f"Duplicate OOXML archive member rejected in {label}: {info.filename!r}")
            seen_norm_names.add(norm_name)
            if info.flag_bits & 0x1:
                raise InputError(f"Encrypted OOXML entry rejected in {label}: {info.filename!r}")
            if info.file_size > MAX_XLSX_UNCOMPRESSED_BYTES:
                raise InputError(f"OOXML entry exceeds uncompressed size cap in {label}: {info.filename!r}")

        budget = [0]
        event_counter = [0]
        element_counter = [0]
        ns_counter = [0]
        names_set = set(zf.namelist())

        # Shared strings (optional in valid OOXML); streamed with a hard entry cap.
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names_set:
            ss_bytes = _read_bounded_zip_member(zf, "xl/sharedStrings.xml", budget=budget, label=label)
            ss_root: ET.Element | None = None
            si_tag = f"{{{_MAIN_NS}}}si"
            ss_t_tag = f"{{{_MAIN_NS}}}t"
            try:
                for ss_event, ss_elem in _iterparse_counted(
                    ss_bytes,
                    label=label,
                    member_name="xl/sharedStrings.xml",
                    event_counter=event_counter,
                    element_counter=element_counter,
                    ns_counter=ns_counter,
                ):
                    if ss_event == "start" and ss_root is None:
                        ss_root = ss_elem
                    if ss_event != "end" or ss_elem.tag != si_tag:
                        continue
                    if len(shared_strings) >= MAX_XLSX_SHARED_STRINGS:
                        raise InputError(
                            f"OOXML shared string table exceeds {MAX_XLSX_SHARED_STRINGS} "
                            f"entry limit in {label}"
                        )
                    shared_strings.append("".join(t.text or "" for t in ss_elem.iter(ss_t_tag)))
                    ss_elem.clear()
                    ss_root.clear()
            except InputError:
                raise
            except (ET.ParseError, LookupError, ValueError) as exc:
                raise InputError(
                    f"Malformed XML in {label} member 'xl/sharedStrings.xml': {exc}"
                ) from exc

        # Workbook & relationships
        wb_bytes = _read_bounded_zip_member(zf, "xl/workbook.xml", budget=budget, label=label)
        rels_bytes = _read_bounded_zip_member(zf, "xl/_rels/workbook.xml.rels", budget=budget, label=label)
        wb_root = _safe_parse_xml(
            wb_bytes,
            label,
            "xl/workbook.xml",
            event_counter=event_counter,
            element_counter=element_counter,
            ns_counter=ns_counter,
        )
        rels_root = _safe_parse_xml(
            rels_bytes,
            label,
            "xl/_rels/workbook.xml.rels",
            event_counter=event_counter,
            element_counter=element_counter,
            ns_counter=ns_counter,
        )

        rel_map: dict[str, str] = {}
        for rel in rels_root.findall(f"{{{_PKG_REL_NS}}}Relationship"):
            rid = rel.attrib.get("Id")
            target = rel.attrib.get("Target")
            tmode = (rel.attrib.get("TargetMode") or "").strip().lower()
            if tmode == "external":
                raise InputError(f"External OOXML relationship target rejected in {label}: {target!r}")
            if rid and target:
                decoded_t = urllib.parse.unquote(target)
                if decoded_t.startswith("/"):
                    norm_t = _normalize_zip_member(decoded_t, label)
                else:
                    norm_t = _normalize_zip_member(posixpath.join("xl", decoded_t), label)
                if not norm_t.startswith("xl/"):
                    raise InputError(f"OOXML worksheet relationship escapes xl/ in {label}: {target!r}")
                rel_map[rid] = norm_t

        sheet_targets: dict[str, str] = {}
        for sh in wb_root.findall(f"{{{_MAIN_NS}}}sheets/{{{_MAIN_NS}}}sheet"):
            sname = sh.attrib.get("name")
            rid = sh.attrib.get(f"{{{_REL_NS}}}id")
            if sname and rid and rid in rel_map:
                sheet_targets[sname] = rel_map[rid]

        if required_sheets is not None:
            missing = [s for s in required_sheets if s not in sheet_targets]
            if missing:
                raise InputError(f"{label} missing required worksheet(s): {', '.join(missing)}")
            selected = list(required_sheets)
        else:
            selected = list(sheet_targets.keys())

        c_tag = f"{{{_MAIN_NS}}}c"
        f_tag = f"{{{_MAIN_NS}}}f"
        v_tag = f"{{{_MAIN_NS}}}v"
        t_tag = f"{{{_MAIN_NS}}}t"
        is_tag = f"{{{_MAIN_NS}}}is"
        row_tag = f"{{{_MAIN_NS}}}row"
        sheet_data_tag = f"{{{_MAIN_NS}}}sheetData"

        sheets_out: dict[str, OoxmlSheet] = {}
        cell_total = 0
        for sname in selected:
            tgt = sheet_targets[sname]
            sh_bytes = _read_bounded_zip_member(zf, tgt, budget=budget, label=label)
            _reject_dtd_declaration(sh_bytes, label, tgt)

            cells: dict[tuple[int, int], OoxmlCell] = {}
            max_col = 0
            max_row = 0
            sheet_root: ET.Element | None = None
            sheet_data: ET.Element | None = None
            current_row: ET.Element | None = None
            stack: list[ET.Element] = []
            cell_stack: list[ET.Element] = []
            cell_states: list[dict] = []
            try:
                for event, c_elem in _iterparse_counted(
                    sh_bytes,
                    label=label,
                    member_name=tgt,
                    event_counter=event_counter,
                    element_counter=element_counter,
                    ns_counter=ns_counter,
                ):
                    if event == "start":
                        if sheet_root is None:
                            sheet_root = c_elem
                            root_ns = c_elem.tag[: c_elem.tag.rindex("}") + 1] if c_elem.tag.startswith("{") else ""
                            sheet_data_tag = f"{root_ns}sheetData"
                            row_tag = f"{root_ns}row"
                            c_tag = f"{root_ns}c"
                            f_tag = f"{root_ns}f"
                            v_tag = f"{root_ns}v"
                            t_tag = f"{root_ns}t"
                            is_tag = f"{root_ns}is"
                        stack.append(c_elem)
                        parent = stack[-2] if len(stack) >= 2 else None
                        if c_elem.tag == sheet_data_tag:
                            sheet_data = c_elem
                        elif c_elem.tag == row_tag:
                            current_row = c_elem
                        elif c_elem.tag == c_tag:
                            cell_total += 1
                            if cell_total > MAX_XLSX_CELLS:
                                raise InputError(
                                    f"OOXML selected worksheets exceed {MAX_XLSX_CELLS} cell limit in {label}"
                                )
                            depth = len(cell_stack)
                            if depth >= MAX_XLSX_CELL_DEPTH:
                                raise InputError(
                                    f"OOXML open cell nesting exceeds {MAX_XLSX_CELL_DEPTH} "
                                    f"levels deep at {sname} ({label})"
                                )
                            cell_stack.append(c_elem)
                            cell_states.append(
                                {
                                    "has_v": False,
                                    "v_text": None,
                                    "v_elem": None,
                                    "has_formula": False,
                                    "f_text": None,
                                    "f_type": None,
                                    "f_si": None,
                                    "f_ref": None,
                                    "f_elem": None,
                                    "has_is": False,
                                    "t_parts": [],
                                }
                            )
                        elif cell_stack:
                            state = cell_states[-1]
                            if c_elem.tag == f_tag:
                                if not state["has_formula"]:
                                    for open_state in cell_states:
                                        open_state["has_formula"] = True
                                if parent is cell_stack[-1] and state["f_elem"] is None:
                                    state["f_elem"] = c_elem
                                    state["f_type"] = c_elem.attrib.get("t")
                                    state["f_si"] = c_elem.attrib.get("si")
                                    state["f_ref"] = c_elem.attrib.get("ref")
                            elif parent is cell_stack[-1]:
                                if c_elem.tag == v_tag:
                                    if not state["has_v"]:
                                        state["has_v"] = True
                                        state["v_elem"] = c_elem
                                elif c_elem.tag == is_tag:
                                    state["has_is"] = True
                        continue
                    if event in ("comment", "pi"):
                        if stack:
                            try:
                                stack[-1].remove(c_elem)
                            except ValueError:
                                pass
                        c_elem.clear()
                        continue
                    parent = stack[-2] if len(stack) >= 2 else None
                    if cell_stack and c_elem is cell_stack[-1]:
                        state = cell_states.pop()
                        cell_stack.pop()
                        ref = c_elem.attrib.get("r")
                        if not ref:
                            if state["has_formula"]:
                                raise InputError(
                                    f"Unaddressed formula cell without 'r' attribute in {sname} ({label})"
                                )
                        else:
                            try:
                                col_i, row_i = _parse_cell_ref(ref)
                            except (ValueError, IndexError) as exc:
                                raise InputError(
                                    f"Malformed OOXML cell reference {ref!r} at {sname} in {label}"
                                ) from exc
                            if col_i > max_col:
                                max_col = col_i
                            if row_i > max_row:
                                max_row = row_i

                            ctype = c_elem.attrib.get("t")

                            val: float | str | bool | None = None
                            if ctype == "s":
                                if state["has_v"] and state["v_text"] is not None:
                                    try:
                                        s_idx = int(state["v_text"])
                                        if s_idx < 0:
                                            raise ValueError(f"negative shared string index {s_idx}")
                                        val = shared_strings[s_idx]
                                    except (ValueError, IndexError) as exc:
                                        raise InputError(
                                            f"Invalid shared string index at {sname}!{ref} in {label}"
                                        ) from exc
                            elif ctype == "inlineStr":
                                if state["has_is"]:
                                    val = "".join(state["t_parts"])
                            elif ctype == "shared" and state["has_is"]:
                                val = "".join(state["t_parts"])
                            elif ctype == "b":
                                if state["has_v"] and state["v_text"] is not None:
                                    val = state["v_text"].strip() == "1"
                            elif ctype == "str":
                                if state["has_v"]:
                                    val = state["v_text"]
                            elif ctype == "e":
                                if state["has_v"]:
                                    val = state["v_text"]
                            else:
                                if state["has_v"] and state["v_text"] is not None:
                                    txt = state["v_text"].strip()
                                    if txt != "":
                                        try:
                                            num = float(txt)
                                            val = num if math.isfinite(num) else txt
                                        except ValueError:
                                            val = txt

                            previous = cells.get((col_i, row_i))
                            if previous is not None:
                                cells[(col_i, row_i)] = OoxmlCell(
                                    ref=ref,
                                    col=col_i,
                                    row=row_i,
                                    value=previous.value if val is None else val,
                                    has_formula=previous.has_formula or state["has_formula"],
                                    formula_text=(
                                        previous.formula_text
                                        if previous.formula_text is not None
                                        else state["f_text"]
                                    ),
                                    formula_type=(
                                        previous.formula_type
                                        if previous.formula_type is not None
                                        else state["f_type"]
                                    ),
                                    formula_si=(
                                        previous.formula_si
                                        if previous.formula_si is not None
                                        else state["f_si"]
                                    ),
                                    formula_ref=(
                                        previous.formula_ref
                                        if previous.formula_ref is not None
                                        else state["f_ref"]
                                    ),
                                )
                            else:
                                cells[(col_i, row_i)] = OoxmlCell(
                                    ref=ref,
                                    col=col_i,
                                    row=row_i,
                                    value=val,
                                    has_formula=state["has_formula"],
                                    formula_text=state["f_text"],
                                    formula_type=state["f_type"],
                                    formula_si=state["f_si"],
                                    formula_ref=state["f_ref"],
                                )
                    elif c_elem is current_row:
                        current_row = None
                        if cell_stack or cell_states:
                            raise InputError(
                                f"OOXML row ends with unclosed cell state in {sname} ({label})"
                            )
                        c_elem.clear()
                        if sheet_data is not None:
                            sheet_data.clear()
                        else:
                            sheet_root.clear()
                    elif cell_states:
                        state = cell_states[-1]
                        if c_elem is state["f_elem"]:
                            state["f_text"] = c_elem.text
                        elif c_elem is state["v_elem"]:
                            state["v_text"] = c_elem.text
                        elif c_elem.tag == t_tag:
                            state["t_parts"].append(c_elem.text or "")
                    if parent is not None:
                        try:
                            parent.remove(c_elem)
                        except ValueError:
                            pass
                    c_elem.clear()
                    if stack:
                        stack.pop()
            except InputError:
                raise
            except (ET.ParseError, LookupError, ValueError) as exc:
                raise InputError(f"Malformed XML in {label} member {tgt!r}: {exc}") from exc

            sheets_out[sname] = OoxmlSheet(
                name=sname,
                target_path=tgt,
                cells=cells,
                max_col=max_col,
                max_row=max_row,
            )

    return raw, sheets_out


def _require_raw_float(sheet: OoxmlSheet, col: int, row: int, context: str) -> float:
    """Fail-closed raw measurement cell reader: rejects missing, non-numeric, and ANY formula cell."""
    cell = sheet.cells.get((col, row))
    if cell is None:
        raise InputError(f"Missing raw measurement cell at {sheet.name} (col={col}, row={row}) for {context}")
    if cell.has_formula:
        raise InputError(
            f"Formula cell rejected in raw measurement region at {sheet.name}!{cell.ref} "
            f"(type={cell.formula_type!r}, si={cell.formula_si!r}, text={cell.formula_text!r}) for {context}"
        )
    if isinstance(cell.value, bool) or not isinstance(cell.value, (int, float)):
        raise InputError(
            f"Non-numeric raw measurement at {sheet.name}!{cell.ref}: {cell.value!r} for {context}"
        )
    f = float(cell.value)
    if not math.isfinite(f):
        raise InputError(f"Non-finite raw measurement at {sheet.name}!{cell.ref} for {context}")
    return f


def _optional_raw_text(sheet: OoxmlSheet, col: int, row: int) -> str | None:
    cell = sheet.cells.get((col, row))
    if cell is None or cell.value is None:
        return None
    if cell.has_formula:
        raise InputError(f"Unexpected formula in header cell {sheet.name}!{cell.ref}")
    return str(cell.value).strip()


def _audit_formula_region(sheet: OoxmlSheet, min_row: int, max_row: int) -> dict:
    """Read-only formula audit over a row range (tracks shared-formula masters & followers)."""
    masters: dict[str, dict] = {}
    formula_cells = 0
    shared_masters = 0
    shared_followers = 0
    plain_formulas = 0
    rows_with_formulas: set[int] = set()

    for (_, r), cell in sorted(sheet.cells.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if r < min_row or r > max_row or not cell.has_formula:
            continue
        formula_cells += 1
        rows_with_formulas.add(r)
        if cell.formula_type == "shared":
            if cell.formula_text is not None:
                shared_masters += 1
                if cell.formula_si is not None:
                    masters[cell.formula_si] = {
                        "master_cell": cell.ref,
                        "ref_range": cell.formula_ref,
                        "formula_text": cell.formula_text,
                    }
            else:
                shared_followers += 1
        else:
            plain_formulas += 1

    return {
        "row_range": [min_row, max_row],
        "total_formula_cells": formula_cells,
        "plain_formulas": plain_formulas,
        "shared_formula_masters": shared_masters,
        "shared_formula_followers": shared_followers,
        "formula_rows": sorted(rows_with_formulas),
        "shared_masters_index": masters,
        "formulas_executed": False,
    }


def _mean_and_sd(vals: Sequence[float]) -> dict[str, float | int | None]:
    n = len(vals)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None}
    mu = sum(vals) / n
    if n == 1:
        return {"n": 1, "mean": mu, "sd": None}
    var = sum((x - mu) ** 2 for x in vals) / (n - 1)
    return {"n": n, "mean": mu, "sd": math.sqrt(var)}


def _mean_mid(mids: Sequence[Sequence[float]]) -> tuple[float, ...]:
    n = len(mids)
    if n == 0:
        raise InputError("Cannot average empty MID list")
    k = len(mids[0])
    raw = [sum(m[i] for m in mids) / n for i in range(k)]
    tot = sum(raw)
    if tot <= 0.0:
        raise InputError("Averaged MID sums to non-positive value")
    return tuple(x / tot for x in raw)


# ---------------------------------------------------------------------------
# Opt-in Solmonson 2022 Figure 2 (MOESM5) Empirical Parser
# ---------------------------------------------------------------------------


def analyze_solmonson_fig2_xlsx(xlsx_path: Path) -> dict:
    """Ingest & analyze ``solmonson-source-fig2.xlsx`` (Solmonson et al. 2022, CC BY 4.0)."""
    try:
        return _analyze_solmonson_fig2_xlsx_impl(xlsx_path)
    except MemoryError:
        raise InputError(
            "Solmonson 2022 Figure 2 workbook is too large to analyze in memory: "
            f"{Path(xlsx_path).absolute()}"
        ) from None


def _analyze_solmonson_fig2_xlsx_impl(xlsx_path: Path) -> dict:
    req_sheets = ("Figure 2b", "Figure 2c", "Figure 2d", "Figure 2e", "Figure 2f")
    raw, sheets = read_safe_ooxml_workbook(
        xlsx_path,
        "Solmonson 2022 Figure 2 source workbook",
        required_sheets=req_sheets,
    )

    # Confirm zero formula cells anywhere across all 5 sheets (fail-closed)
    formula_counts = {
        sname: sum(1 for c in sh.cells.values() if c.has_formula)
        for sname, sh in sheets.items()
    }
    if any(cnt > 0 for cnt in formula_counts.values()):
        raise InputError(f"Unexpected formula cell(s) in Figure 2 workbook: {formula_counts}")

    # --- Figure 2b: [U-13C]glucose Blood -> Placenta -> Embryo transfer (0..180 min) ---
    sh2b = sheets["Figure 2b"]
    blocks_2b = (
        ("blood", 1, 2, 3, 4),
        ("placenta", 12, 13, 14, 15),
        ("embryo", 23, 24, 25, 26),
    )
    glc_by_comp_time: dict[str, dict[float, list[float]]] = {
        "blood": defaultdict(list),
        "placenta": defaultdict(list),
        "embryo": defaultdict(list),
    }
    glc_labeled_by_comp_time: dict[str, dict[float, list[float]]] = {
        "blood": defaultdict(list),
        "placenta": defaultdict(list),
        "embryo": defaultdict(list),
    }
    counts_2b: dict[str, int] = {}
    for cname, r_tis, r_time, r_sid, r_m0 in blocks_2b:
        n_cols = 0
        for col in range(3, sh2b.max_col + 1):
            sid = _optional_raw_text(sh2b, col, r_sid)
            if sid is None:
                continue
            t_min = _require_raw_float(sh2b, col, r_time, f"Fig2b {cname} time")
            mid = [_require_raw_float(sh2b, col, r_m0 + k, f"Fig2b {cname} Glc m+{k}") for k in range(7)]
            v_mid = mp.validate_mid(mid, 7, f"Fig2b {cname} {sid}")
            glc_by_comp_time[cname][t_min].append(v_mid[6])
            glc_labeled_by_comp_time[cname][t_min].append(1.0 - v_mid[0])
            n_cols += 1
        counts_2b[cname] = n_cols

    times_2b = sorted(
        set(glc_by_comp_time["blood"]) | set(glc_by_comp_time["placenta"]) | set(glc_by_comp_time["embryo"])
    )
    b_m6 = [_mean_and_sd(glc_by_comp_time["blood"].get(t, []))["mean"] for t in times_2b]
    p_m6 = [_mean_and_sd(glc_by_comp_time["placenta"].get(t, []))["mean"] for t in times_2b]
    e_m6 = [_mean_and_sd(glc_by_comp_time["embryo"].get(t, []))["mean"] for t in times_2b]
    fit_2b = mp.fit_three_compartment_transfer(
        times_2b, b_m6, p_m6, e_m6, tracer_name="[U-13C]glucose (m+6)"
    )

    fig2b_timepoints = [
        {
            "time_min": t,
            "blood_m6": _mean_and_sd(glc_by_comp_time["blood"].get(t, [])),
            "placenta_m6": _mean_and_sd(glc_by_comp_time["placenta"].get(t, [])),
            "embryo_m6": _mean_and_sd(glc_by_comp_time["embryo"].get(t, [])),
            "embryo_labeled": _mean_and_sd(glc_labeled_by_comp_time["embryo"].get(t, [])),
        }
        for t in times_2b
    ]

    # --- Figure 2c: [U-13C]Glutamine transfer (0..240 min), preserving E17 source quirk ---
    sh2c = sheets["Figure 2c"]
    blocks_2c = (
        ("blood", 1, 2, 3, 4, 10),
        ("placenta", 17, 18, 19, 20, 26),
        ("embryo", 33, 34, 35, 36, 42),
    )
    gln_by_comp_time: dict[str, dict[float, list[float]]] = {
        "blood": defaultdict(list),
        "placenta": defaultdict(list),
        "embryo": defaultdict(list),
    }
    glu_m5_by_comp_time: dict[str, dict[float, list[float]]] = {
        "blood": defaultdict(list),
        "placenta": defaultdict(list),
        "embryo": defaultdict(list),
    }
    counts_2c: dict[str, int] = {}
    fig2c_quirks: list[dict] = []
    for cname, r_tis, r_time, r_sid, r_gln0, r_glu0 in blocks_2c:
        n_cols = 0
        expected_label = cname.upper()
        for col in range(3, sh2c.max_col + 1):
            sid = _optional_raw_text(sh2c, col, r_sid)
            if sid is None:
                continue
            raw_tis = _optional_raw_text(sh2c, col, r_tis)
            if raw_tis is not None and raw_tis.upper() != expected_label:
                cell_tis = sh2c.cells.get((col, r_tis))
                fig2c_quirks.append(
                    {
                        "sheet": "Figure 2c",
                        "cell_ref": cell_tis.ref if cell_tis else f"col{col}_R{r_tis}",
                        "raw_tissue_header": raw_tis,
                        "expected_block_tissue": expected_label,
                        "sample_id": sid,
                        "handling": (
                            "Assigned to block compartment by row position and sample ID; "
                            "raw source-workbook header mismatch preserved verbatim for audit."
                        ),
                    }
                )
            t_min = _require_raw_float(sh2c, col, r_time, f"Fig2c {cname} time")
            gln_mid = [_require_raw_float(sh2c, col, r_gln0 + k, f"Fig2c {cname} Gln m+{k}") for k in range(6)]
            glu_mid = [_require_raw_float(sh2c, col, r_glu0 + k, f"Fig2c {cname} Glu m+{k}") for k in range(6)]
            v_gln = mp.validate_mid(gln_mid, 6, f"Fig2c {cname} Gln {sid}")
            v_glu = mp.validate_mid(glu_mid, 6, f"Fig2c {cname} Glu {sid}")
            gln_by_comp_time[cname][t_min].append(v_gln[5])
            glu_m5_by_comp_time[cname][t_min].append(v_glu[5])
            n_cols += 1
        counts_2c[cname] = n_cols

    times_2c = sorted(
        set(gln_by_comp_time["blood"]) | set(gln_by_comp_time["placenta"]) | set(gln_by_comp_time["embryo"])
    )
    b_q5 = [_mean_and_sd(gln_by_comp_time["blood"].get(t, []))["mean"] for t in times_2c]
    p_q5 = [_mean_and_sd(gln_by_comp_time["placenta"].get(t, []))["mean"] for t in times_2c]
    e_q5 = [_mean_and_sd(gln_by_comp_time["embryo"].get(t, []))["mean"] for t in times_2c]
    fit_2c = mp.fit_three_compartment_transfer(
        times_2c, b_q5, p_q5, e_q5, tracer_name="[U-13C]glutamine (m+5)"
    )

    fig2c_timepoints = [
        {
            "time_min": t,
            "blood_gln_m5": _mean_and_sd(gln_by_comp_time["blood"].get(t, [])),
            "placenta_gln_m5": _mean_and_sd(gln_by_comp_time["placenta"].get(t, [])),
            "embryo_gln_m5": _mean_and_sd(gln_by_comp_time["embryo"].get(t, [])),
            "embryo_glu_m5": _mean_and_sd(glu_m5_by_comp_time["embryo"].get(t, [])),
        }
        for t in times_2c
    ]

    # --- Figure 2d: G6P vs Glucose full-MID shuffling (0..180 min) ---
    sh2d = sheets["Figure 2d"]
    blocks_2d = (
        ("placenta", 2, 3, 4, 11),
        ("embryo", 20, 21, 22, 29),
    )
    g6p_decomp_by_comp: dict[str, dict[str, dict]] = {}
    counts_2d: dict[str, int] = {}
    for cname, r_time, r_sid, r_glc0, r_g6p0 in blocks_2d:
        glc_by_t: dict[float, list[tuple[float, ...]]] = defaultdict(list)
        g6p_by_t: dict[float, list[tuple[float, ...]]] = defaultdict(list)
        n_cols = 0
        for col in range(3, sh2d.max_col + 1):
            sid = _optional_raw_text(sh2d, col, r_sid)
            if sid is None:
                continue
            t_min = _require_raw_float(sh2d, col, r_time, f"Fig2d {cname} time")
            glc_m = mp.validate_mid(
                [_require_raw_float(sh2d, col, r_glc0 + k, f"Fig2d {cname} Glc m+{k}") for k in range(7)],
                7,
                f"Fig2d {cname} Glc {sid}",
            )
            g6p_m = mp.validate_mid(
                [_require_raw_float(sh2d, col, r_g6p0 + k, f"Fig2d {cname} G6P m+{k}") for k in range(7)],
                7,
                f"Fig2d {cname} G6P {sid}",
            )
            glc_by_t[t_min].append(glc_m)
            g6p_by_t[t_min].append(g6p_m)
            n_cols += 1
        counts_2d[cname] = n_cols
        comp_out: dict[str, dict] = {}
        for t_min in sorted(glc_by_t):
            if t_min <= 0.0:
                continue
            glc_mean = _mean_mid(glc_by_t[t_min])
            g6p_mean = _mean_mid(g6p_by_t[t_min])
            dec = mp.decompose_g6p_shuffling(glc_mean, g6p_mean)
            dec["n_samples"] = len(glc_by_t[t_min])
            dec["time_min"] = t_min
            comp_out[f"{int(t_min)}min"] = dec
        g6p_decomp_by_comp[cname] = comp_out

    # --- Figure 2e: E10.5 [U-13C]glucose PPP & purine routing ---
    sh2e = sheets["Figure 2e"]
    fig2e_groups: dict[str, dict[str, list[tuple[float, ...]]]] = {
        "embryo": defaultdict(list),
        "placenta": defaultdict(list),
    }
    for col in range(3, sh2e.max_col + 1):
        sid = _optional_raw_text(sh2e, col, 3)
        if sid is None:
            continue
        tis = (_optional_raw_text(sh2e, col, 2) or "").lower()
        if tis not in fig2e_groups:
            raise InputError(f"Unexpected tissue in Figure 2e col {col}: {tis!r}")
        fig2e_groups[tis]["glucose"].append(
            mp.validate_mid(
                [_require_raw_float(sh2e, col, 4 + k, f"Fig2e Glc m+{k}") for k in range(7)],
                7,
                f"Fig2e Glc {sid}",
            )
        )
        fig2e_groups[tis]["r5p"].append(
            mp.validate_mid(
                [_require_raw_float(sh2e, col, 11 + k, f"Fig2e R5P m+{k}") for k in range(6)],
                6,
                f"Fig2e R5P {sid}",
            )
        )
        fig2e_groups[tis]["IMP"].append(
            mp.validate_mid(
                [_require_raw_float(sh2e, col, 17 + k, f"Fig2e IMP m+{k}") for k in range(11)],
                11,
                f"Fig2e IMP {sid}",
            )
        )
        fig2e_groups[tis]["AMP"].append(
            mp.validate_mid(
                [_require_raw_float(sh2e, col, 28 + k, f"Fig2e AMP m+{k}") for k in range(11)],
                11,
                f"Fig2e AMP {sid}",
            )
        )
        fig2e_groups[tis]["guanosine_monophosphate"].append(
            mp.validate_mid(
                [_require_raw_float(sh2e, col, 39 + k, f"Fig2e guanosine_monophosphate m+{k}") for k in range(11)],
                11,
                f"Fig2e guanosine_monophosphate {sid}",
            )
        )

    fig2e_analysis: dict[str, dict] = {}
    for tis in ("embryo", "placenta"):
        grp = fig2e_groups[tis]
        res = mp.analyze_ppp_purine_routing(
            _mean_mid(grp["glucose"]),
            _mean_mid(grp["r5p"]),
            {
                "IMP": _mean_mid(grp["IMP"]),
                "AMP": _mean_mid(grp["AMP"]),
                "guanosine_monophosphate": _mean_mid(grp["guanosine_monophosphate"]),
            },
        )
        res["n_samples"] = len(grp["glucose"])
        fig2e_analysis[tis] = res

    # --- Figure 2f: E10.5 [gamma-15N]glutamine purine amide-N incorporation ---
    sh2f = sheets["Figure 2f"]
    fig2f_groups: dict[str, dict[str, list[tuple[float, ...]]]] = {
        "embryo": defaultdict(list),
        "placenta": defaultdict(list),
    }
    for col in range(3, sh2f.max_col + 1):
        sid = _optional_raw_text(sh2f, col, 3)
        if sid is None:
            continue
        tis = (_optional_raw_text(sh2f, col, 1) or "").lower()
        if tis not in fig2f_groups:
            raise InputError(f"Unexpected tissue in Figure 2f col {col}: {tis!r}")
        fig2f_groups[tis]["glutamine"].append(
            mp.validate_mid(
                [_require_raw_float(sh2f, col, 4 + k, f"Fig2f Gln m+{k}") for k in range(3)],
                3,
                f"Fig2f Gln {sid}",
            )
        )
        fig2f_groups[tis]["AMP"].append(
            mp.validate_mid(
                [_require_raw_float(sh2f, col, 7 + k, f"Fig2f AMP m+{k}") for k in range(6)],
                6,
                f"Fig2f AMP {sid}",
            )
        )
        fig2f_groups[tis]["guanosine_monophosphate"].append(
            mp.validate_mid(
                [_require_raw_float(sh2f, col, 13 + k, f"Fig2f guanosine_monophosphate m+{k}") for k in range(6)],
                6,
                f"Fig2f guanosine_monophosphate {sid}",
            )
        )
        fig2f_groups[tis]["IMP"].append(
            mp.validate_mid(
                [_require_raw_float(sh2f, col, 19 + k, f"Fig2f IMP m+{k}") for k in range(5)],
                5,
                f"Fig2f IMP {sid}",
            )
        )

    fig2f_summary: dict[str, dict] = {}
    for tis in ("embryo", "placenta"):
        grp = fig2f_groups[tis]
        gln_m = _mean_mid(grp["glutamine"])
        amp_m = _mean_mid(grp["AMP"])
        guanosine_m = _mean_mid(grp["guanosine_monophosphate"])
        imp_m = _mean_mid(grp["IMP"])
        gln_m1 = gln_m[1]
        fig2f_summary[tis] = {
            "n_samples": len(grp["glutamine"]),
            "glutamine_m1": gln_m1,
            "glutamine_labeled": 1.0 - gln_m[0],
            "AMP_labeled": 1.0 - amp_m[0],
            "AMP_m1": amp_m[1],
            "AMP_m2": amp_m[2],
            "guanosine_monophosphate_labeled": 1.0 - guanosine_m[0],
            "guanosine_monophosphate_m1": guanosine_m[1],
            "guanosine_monophosphate_m2": guanosine_m[2],
            "IMP_labeled": 1.0 - imp_m[0],
            "IMP_m1": imp_m[1],
            "IMP_m2": imp_m[2],
            "guanosine_monophosphate_labeled_over_gln_m1": ((1.0 - guanosine_m[0]) / gln_m1) if gln_m1 > 1e-12 else None,
            "IMP_labeled_over_gln_m1": ((1.0 - imp_m[0]) / gln_m1) if gln_m1 > 1e-12 else None,
        }

    return {
        "source_xlsx_basename": xlsx_path.name,
        "source_xlsx_sha256": sha256(raw),
        "raw_formula_cells_detected": 0,
        "figure_2b_glucose_transfer": {
            "sample_counts": counts_2b,
            "timepoints": fig2b_timepoints,
            "kinetic_fit": fit_2b,
        },
        "figure_2c_glutamine_transfer": {
            "sample_counts": counts_2c,
            "source_quirks": fig2c_quirks,
            "timepoints": fig2c_timepoints,
            "kinetic_fit": fit_2c,
        },
        "figure_2d_g6p_shuffling": {
            "sample_counts": counts_2d,
            "decompositions": g6p_decomp_by_comp,
        },
        "figure_2e_ppp_purine_routing": fig2e_analysis,
        "figure_2f_15n_glutamine": fig2f_summary,
    }


# ---------------------------------------------------------------------------
# Opt-in Solmonson 2022 Extended Data Fig 5 (MOESM10) Empirical Parser
# ---------------------------------------------------------------------------


def _ratio_summaries(
    num_vals: Sequence[float],
    den_vals: Sequence[float],
) -> dict[str, float | int | None]:
    """Compute BOTH ratio-of-means and mean-of-ratios (with sample SD) on paired specimens."""
    if len(num_vals) != len(den_vals) or not num_vals:
        return {
            "n": 0,
            "ratio_of_means": None,
            "mean_of_ratios": None,
            "sd_of_ratios": None,
        }
    mean_num = sum(num_vals) / len(num_vals)
    mean_den = sum(den_vals) / len(den_vals)
    rom = (mean_num / mean_den) if abs(mean_den) > 1e-12 else None
    indiv = [n / d for n, d in zip(num_vals, den_vals) if abs(d) > 1e-12]
    mor_stats = _mean_and_sd(indiv)
    return {
        "n": len(num_vals),
        "n_valid_ratios": len(indiv),
        "ratio_of_means": rom,
        "mean_of_ratios": mor_stats["mean"],
        "sd_of_ratios": mor_stats["sd"],
    }


def analyze_solmonson_edfig5_xlsx(xlsx_path: Path) -> dict:
    """Ingest & analyze ``solmonson-source-edfig5.xlsx`` (Solmonson et al. 2022, CC BY 4.0)."""
    try:
        return _analyze_solmonson_edfig5_xlsx_impl(xlsx_path)
    except MemoryError:
        raise InputError(
            "Solmonson 2022 Extended Data Figure 5 workbook is too large to analyze in memory: "
            f"{Path(xlsx_path).absolute()}"
        ) from None


def _analyze_solmonson_edfig5_xlsx_impl(xlsx_path: Path) -> dict:
    req_sheets = ("Extended Data 5d", "Extended Data 5g")
    raw, sheets = read_safe_ooxml_workbook(
        xlsx_path,
        "Solmonson 2022 Extended Data Figure 5 source workbook",
        required_sheets=req_sheets,
    )

    # -----------------------------------------------------------------------
    # 1. Extended Data 5d: Glucose transfer + read-only formula audit
    # -----------------------------------------------------------------------
    sh5d = sheets["Extended Data 5d"]
    ed5d_formula_audit = _audit_formula_region(sh5d, 1, sh5d.max_row)

    # Audit specific source-workbook formula anomalies read-only (never evaluating formulas)
    b22_label = _optional_raw_text(sh5d, 2, 22)
    b23_label = _optional_raw_text(sh5d, 2, 23)
    c22_cell = sh5d.cells.get((3, 22))
    c23_cell = sh5d.cells.get((3, 23))
    c22_formula = c22_cell.formula_text if c22_cell else None
    c23_formula = c23_cell.formula_text if c23_cell else None
    b22_inverted = bool(
        b22_label
        and "blood/placenta" in b22_label.lower()
        and c22_formula
        and "20/" in c22_formula
        and "$C9" in c22_formula.upper()
    )
    b23_inverted = bool(
        b23_label
        and "blood/placenta" in b23_label.lower()
        and c23_formula
        and "19/" in c23_formula
        and "$C8" in c23_formula.upper()
    )
    b22_b23_inverted = bool(b22_inverted and b23_inverted)

    # Audit cross-specimen / cross-genotype denominator formulas in Block 3 (DB79/DC79)
    cross_denom_anomalies: list[dict] = []
    for col in range(3, sh5d.max_col + 1):
        c79 = sh5d.cells.get((col, 79))
        if c79 is None or not c79.has_formula or not c79.formula_text:
            continue
        m_div = re.match(r"^([A-Z]+)76/([A-Z]+)65$", c79.formula_text.replace("$", "").strip())
        if m_div and m_div.group(1) != m_div.group(2):
            num_col = _col_letters_to_index(m_div.group(1))
            den_col = _col_letters_to_index(m_div.group(2))
            cross_denom_anomalies.append(
                {
                    "cell_ref": c79.ref,
                    "formula_text": c79.formula_text,
                    "embryo_sample_id": _optional_raw_text(sh5d, num_col, 68),
                    "embryo_genotype": _optional_raw_text(sh5d, num_col, 69),
                    "denominator_placenta_sample_id": _optional_raw_text(sh5d, den_col, 57),
                    "denominator_placenta_genotype": _optional_raw_text(sh5d, den_col, 58),
                }
            )

    def _parse_5d_paired_block(
        stage: str,
        r_p_sid: int,
        r_p_geno: int,
        r_p_m0: int,
        r_e_sid: int,
        r_e_geno: int,
        r_e_m0: int,
    ) -> dict:
        by_geno: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        geno_counts_placenta: dict[str, int] = defaultdict(int)
        geno_counts_embryo: dict[str, int] = defaultdict(int)
        paired_count = 0
        unpaired_placenta_only = 0
        unpaired_embryo_only = 0
        question_mark_records: list[dict] = []

        for col in range(3, sh5d.max_col + 1):
            p_sid = _optional_raw_text(sh5d, col, r_p_sid)
            e_sid = _optional_raw_text(sh5d, col, r_e_sid)
            p_geno = _optional_raw_text(sh5d, col, r_p_geno)
            e_geno = _optional_raw_text(sh5d, col, r_e_geno)

            has_p = p_sid is not None and p_geno is not None
            has_e = e_sid is not None and e_geno is not None
            if not has_p and not has_e:
                continue

            if has_p:
                p_mid = mp.validate_mid(
                    [_require_raw_float(sh5d, col, r_p_m0 + k, f"ED5d {stage} P Glc m+{k}") for k in range(7)],
                    7,
                    f"ED5d {stage} P {p_sid}",
                )
                geno_counts_placenta[p_geno] += 1
            else:
                p_mid = None

            if has_e:
                e_mid = mp.validate_mid(
                    [_require_raw_float(sh5d, col, r_e_m0 + k, f"ED5d {stage} E Glc m+{k}") for k in range(7)],
                    7,
                    f"ED5d {stage} E {e_sid}",
                )
                geno_counts_embryo[e_geno] += 1
            else:
                e_mid = None

            if p_mid is not None and e_mid is not None:
                paired_count += 1
                g_key = p_geno if p_geno == e_geno else f"{p_geno}_vs_{e_geno}"
                by_geno[g_key]["p_m6"].append(p_mid[6])
                by_geno[g_key]["e_m6"].append(e_mid[6])
                by_geno[g_key]["p_sum"].append(1.0 - p_mid[0])
                by_geno[g_key]["e_sum"].append(1.0 - e_mid[0])
                if p_geno == "?" or e_geno == "?":
                    question_mark_records.append(
                        {
                            "col_index": col,
                            "placenta_sample_id": p_sid,
                            "placenta_genotype": p_geno,
                            "embryo_sample_id": e_sid,
                            "embryo_genotype": e_geno,
                            "embryo_m6_over_placenta_m6": (e_mid[6] / p_mid[6]) if p_mid[6] > 1e-12 else None,
                        }
                    )
            elif p_mid is not None:
                unpaired_placenta_only += 1
            elif e_mid is not None:
                unpaired_embryo_only += 1

        strata_out = {}
        for g_key in sorted(by_geno):
            grp = by_geno[g_key]
            strata_out[g_key] = {
                "n_paired": len(grp["p_m6"]),
                "embryo_over_placenta_m6": _ratio_summaries(grp["e_m6"], grp["p_m6"]),
                "embryo_over_placenta_total_labeled": _ratio_summaries(grp["e_sum"], grp["p_sum"]),
            }
        return {
            "stage": stage,
            "n_paired_specimens": paired_count,
            "n_unpaired_placenta_only": unpaired_placenta_only,
            "n_unpaired_embryo_only": unpaired_embryo_only,
            "placenta_genotype_counts": dict(sorted(geno_counts_placenta.items())),
            "embryo_genotype_counts": dict(sorted(geno_counts_embryo.items())),
            "question_mark_genotype_records": question_mark_records,
            "paired_transfer_by_genotype": strata_out,
        }

    # Block 1: E9.5 Blood -> Placenta raw MIDs
    b1_blood_m6: list[float] = []
    b1_blood_sum: list[float] = []
    for col in range(3, sh5d.max_col + 1):
        sid = _optional_raw_text(sh5d, col, 1)
        if sid is None:
            continue
        mid = mp.validate_mid(
            [_require_raw_float(sh5d, col, 2 + k, f"ED5d B1 Blood Glc m+{k}") for k in range(7)],
            7,
            f"ED5d B1 Blood {sid}",
        )
        b1_blood_m6.append(mid[6])
        b1_blood_sum.append(1.0 - mid[0])

    b1_plac_by_geno: dict[str, list[float]] = defaultdict(list)
    for col in range(3, sh5d.max_col + 1):
        sid = _optional_raw_text(sh5d, col, 11)
        geno = _optional_raw_text(sh5d, col, 12)
        if sid is None or geno is None:
            continue
        mid = mp.validate_mid(
            [_require_raw_float(sh5d, col, 13 + k, f"ED5d B1 Placenta Glc m+{k}") for k in range(7)],
            7,
            f"ED5d B1 Placenta {sid}",
        )
        b1_plac_by_geno[geno].append(mid[6])

    ed5d_block2_e95 = _parse_5d_paired_block("E9.5", 32, 33, 34, 43, 44, 45)
    ed5d_block3_e105 = _parse_5d_paired_block("E10.5", 57, 58, 59, 68, 69, 70)

    # -----------------------------------------------------------------------
    # 2. Extended Data 5g: All 139 placentas (E9.5/E10.5 x WT/HET/MUT) + 16-state TCA fits
    # -----------------------------------------------------------------------
    sh5g = sheets["Extended Data 5g"]
    # Fail-closed check: zero formula cells in raw measurement region rows 1..53
    raw_5g_formula_audit = _audit_formula_region(sh5g, 1, 53)
    if raw_5g_formula_audit["total_formula_cells"] > 0:
        raise InputError(
            f"Formula cell(s) detected in ED 5g raw region R1..R53: "
            f"{raw_5g_formula_audit['total_formula_cells']}"
        )
    derived_5g_formula_audit = _audit_formula_region(sh5g, 54, sh5g.max_row)

    # Map metabolite -> (start_row, n_bins) dynamically from columns A/B in R5..R53
    metab_rows: dict[str, dict[int, int]] = defaultdict(dict)
    for r in range(5, 54):
        comp_name = _optional_raw_text(sh5g, 1, r)
        if not comp_name:
            continue
        lbl_f = _require_raw_float(sh5g, 2, r, f"ED5g label row {r}")
        metab_rows[comp_name.upper()][int(round(lbl_f))] = r

    expected_metabs = {
        "PYRUVATE": 4,
        "LACTATE": 4,
        "SUCCINATE": 5,
        "MALATE": 5,
        "ASPARTATE": 5,
        "GLUTAMATE": 6,
        "GLUTAMINE": 6,
        "CITRATE": 7,
        "GLUCOSE": 7,
    }
    for mname, nbins in expected_metabs.items():
        if mname not in metab_rows or len(metab_rows[mname]) != nbins:
            raise InputError(f"ED 5g missing expected raw isotopomer rows for {mname}")

    strata_specimens: dict[tuple[str, str], list[dict]] = defaultdict(list)
    natural_abundance_clamped_cells: list[dict] = []
    total_placentas = 0
    for col in range(3, sh5g.max_col + 1):
        sid = _optional_raw_text(sh5g, col, 4)
        if sid is None:
            continue
        day = _optional_raw_text(sh5g, col, 1)
        tissue = _optional_raw_text(sh5g, col, 2)
        geno = _optional_raw_text(sh5g, col, 3)
        if not day or not geno:
            raise InputError(f"ED 5g col {col} ({sid}) missing Day or Genotype")

        mids_spec: dict[str, tuple[float, ...]] = {}
        for mname, nbins in expected_metabs.items():
            row_map = metab_rows[mname]
            raw_vals: list[float] = []
            for k in range(nbins):
                r_k = row_map[k]
                val = _require_raw_float(sh5g, col, r_k, f"ED5g {sid} {mname} m+{k}")
                if val < 0.0:
                    cell_k = sh5g.cells.get((col, r_k))
                    natural_abundance_clamped_cells.append(
                        {
                            "cell_ref": cell_k.ref if cell_k else f"col{col}_R{r_k}",
                            "sample_id": sid,
                            "metabolite": mname,
                            "isotopomer": f"m+{k}",
                            "raw_value": val,
                        }
                    )
                raw_vals.append(val)
            mids_spec[mname.lower()] = mp.validate_mid(
                raw_vals, nbins, f"ED5g {sid} {mname}", neg_tol=0.01
            )

        strata_specimens[(day, geno)].append(
            {
                "sample_id": sid,
                "day": day,
                "tissue": tissue or "PLACENTA",
                "genotype": geno,
                "mids": mids_spec,
            }
        )
        total_placentas += 1

    # Analyze each (Day, Genotype) stratum in deterministic canonical order
    canonical_order = [
        ("E9.5", "WT"),
        ("E9.5", "HET"),
        ("E9.5", "MUT"),
        ("E10.5", "WT"),
        ("E10.5", "HET"),
        ("E10.5", "MUT"),
    ]
    all_keys = canonical_order + sorted(k for k in strata_specimens if k not in canonical_order)
    ed5g_strata_out: dict[str, dict] = {}
    for day, geno in all_keys:
        specs = strata_specimens.get((day, geno))
        if not specs:
            continue
        stratum_id = f"{day}_{geno}"
        mean_mids = {
            mname: _mean_mid([sp["mids"][mname] for sp in specs])
            for mname in ("pyruvate", "lactate", "citrate", "glutamate", "succinate", "malate", "aspartate", "glucose")
        }

        # Both ratio-of-means and mean-of-ratios across all specimens in the stratum
        ratios_emp = {
            "cit2_over_pyr3": _ratio_summaries(
                [sp["mids"]["citrate"][2] for sp in specs],
                [sp["mids"]["pyruvate"][3] for sp in specs],
            ),
            "cit2_over_lac3": _ratio_summaries(
                [sp["mids"]["citrate"][2] for sp in specs],
                [sp["mids"]["lactate"][3] for sp in specs],
            ),
            "glu2_over_cit2": _ratio_summaries(
                [sp["mids"]["glutamate"][2] for sp in specs],
                [sp["mids"]["citrate"][2] for sp in specs],
            ),
            "suc2_over_cit2": _ratio_summaries(
                [sp["mids"]["succinate"][2] for sp in specs],
                [sp["mids"]["citrate"][2] for sp in specs],
            ),
            "mal2_over_cit2": _ratio_summaries(
                [sp["mids"]["malate"][2] for sp in specs],
                [sp["mids"]["citrate"][2] for sp in specs],
            ),
            "asp2_over_cit2": _ratio_summaries(
                [sp["mids"]["aspartate"][2] for sp in specs],
                [sp["mids"]["citrate"][2] for sp in specs],
            ),
        }

        obs_tca = {
            "citrate": mean_mids["citrate"],
            "glutamate": mean_mids["glutamate"],
            "succinate": mean_mids["succinate"],
            "malate": mean_mids["malate"],
        }
        tca_fit = mp.fit_tca_flux_ratios(
            mean_mids["pyruvate"],
            obs_tca,
            sigma_mid=0.01,
            compute_profile_bounds=True,
        )
        nuisance = mp.compute_nuisance_bands(
            mean_mids["pyruvate"],
            obs_tca,
            lactate_mid=mean_mids["lactate"],
            baseline_fit=tca_fit,
        )

        ed5g_strata_out[stratum_id] = {
            "day": day,
            "genotype": geno,
            "n_specimens": len(specs),
            "mean_mids": {k: list(v) for k, v in mean_mids.items()},
            "empirical_ratios": ratios_emp,
            "tca_fit_pyruvate_proxy": tca_fit,
            "nuisance_bands": nuisance,
        }

    # Explicit E10.5 MUT vs WT diagnostic contrast (Cit2/Pyr3 inversion vs precursor-invariant Suc2/Cit2 & Mal2/Cit2)
    e105_contrast: dict | None = None
    if "E10.5_WT" in ed5g_strata_out and "E10.5_MUT" in ed5g_strata_out:
        wt = ed5g_strata_out["E10.5_WT"]
        mut = ed5g_strata_out["E10.5_MUT"]
        wt_c2p3 = wt["empirical_ratios"]["cit2_over_pyr3"]["ratio_of_means"]
        mut_c2p3 = mut["empirical_ratios"]["cit2_over_pyr3"]["ratio_of_means"]
        wt_c2l3 = wt["empirical_ratios"]["cit2_over_lac3"]["ratio_of_means"]
        mut_c2l3 = mut["empirical_ratios"]["cit2_over_lac3"]["ratio_of_means"]
        wt_p3 = wt["mean_mids"]["pyruvate"][3]
        mut_p3 = mut["mean_mids"]["pyruvate"][3]
        wt_s2c2 = wt["empirical_ratios"]["suc2_over_cit2"]["ratio_of_means"]
        mut_s2c2 = mut["empirical_ratios"]["suc2_over_cit2"]["ratio_of_means"]
        wt_m2c2 = wt["empirical_ratios"]["mal2_over_cit2"]["ratio_of_means"]
        mut_m2c2 = mut["empirical_ratios"]["mal2_over_cit2"]["ratio_of_means"]
        inverts_up = bool(mut_c2p3 is not None and wt_c2p3 is not None and mut_c2p3 > wt_c2p3)
        downstream_drops = bool(
            mut_s2c2 is not None
            and wt_s2c2 is not None
            and mut_m2c2 is not None
            and wt_m2c2 is not None
            and mut_s2c2 < wt_s2c2
            and mut_m2c2 < wt_m2c2
        )
        e105_contrast = {
            "wt_cit2_over_pyr3_rom": wt_c2p3,
            "mut_cit2_over_pyr3_rom": mut_c2p3,
            "wt_cit2_over_pyr3_mor": wt["empirical_ratios"]["cit2_over_pyr3"]["mean_of_ratios"],
            "mut_cit2_over_pyr3_mor": mut["empirical_ratios"]["cit2_over_pyr3"]["mean_of_ratios"],
            "wt_cit2_over_lac3_rom": wt_c2l3,
            "mut_cit2_over_lac3_rom": mut_c2l3,
            "wt_pyr_m3": wt_p3,
            "mut_pyr_m3": mut_p3,
            "wt_suc2_over_cit2_rom": wt_s2c2,
            "mut_suc2_over_cit2_rom": mut_s2c2,
            "wt_mal2_over_cit2_rom": wt_m2c2,
            "mut_mal2_over_cit2_rom": mut_m2c2,
            "cit2_over_pyr3_inverts_upward_in_mut": inverts_up,
            "precursor_invariant_suc2_and_mal2_drop_in_mut": downstream_drops,
            "diagnostic_interpretation": (
                f"At E10.5, bulk placental Pyruvate m+3 shifts from {wt_p3:.3f} (WT) to {mut_p3:.3f} (MUT) "
                f"while Citrate m+2 / Lactate m+3 moves from {fmt_opt(wt_c2l3, '.3f')} to {fmt_opt(mut_c2l3, '.3f')}; "
                f"naive Cit2/Pyr3 shifts from {fmt_opt(wt_c2p3, '.3f')} to {fmt_opt(mut_c2p3, '.3f')} RoM "
                f"(inverts_upward={inverts_up}), whereas precursor-invariant downstream TCA ratios "
                f"Suc2/Cit2 ({fmt_opt(wt_s2c2, '.3f')} -> {fmt_opt(mut_s2c2, '.3f')}) and "
                f"Mal2/Cit2 ({fmt_opt(wt_m2c2, '.3f')} -> {fmt_opt(mut_m2c2, '.3f')}) "
                f"isolate the downstream TCA dilution shift (both_drop={downstream_drops})."
            ),
        }

    return {
        "source_xlsx_basename": xlsx_path.name,
        "source_xlsx_sha256": sha256(raw),
        "extended_data_5d": {
            "formula_audit": ed5d_formula_audit,
            "b22_b23_label_formula_inversion_detected": b22_b23_inverted,
            "b22_audit": {"label": b22_label, "c22_formula": c22_formula},
            "b23_audit": {"label": b23_label, "c23_formula": c23_formula},
            "cross_specimen_denominator_anomalies": cross_denom_anomalies,
            "block1_e95_blood_to_placenta": {
                "n_blood": len(b1_blood_m6),
                "blood_m6": _mean_and_sd(b1_blood_m6),
                "blood_total_labeled": _mean_and_sd(b1_blood_sum),
                "placenta_m6_by_genotype": {
                    g: _mean_and_sd(vals) for g, vals in sorted(b1_plac_by_geno.items())
                },
            },
            "block2_e95_placenta_to_embryo": ed5d_block2_e95,
            "block3_e105_placenta_to_embryo": ed5d_block3_e105,
        },
        "extended_data_5g": {
            "total_placentas": total_placentas,
            "raw_region_formula_cells": raw_5g_formula_audit["total_formula_cells"],
            "natural_abundance_clamped_cells": natural_abundance_clamped_cells,
            "derived_region_formula_audit": derived_5g_formula_audit,
            "strata": ed5g_strata_out,
            "e105_mut_vs_wt_contrast": e105_contrast,
        },
    }


# ---------------------------------------------------------------------------
# CSV / Markdown Formatting & Main Benchmark Entrypoint
# ---------------------------------------------------------------------------


def _write_csv_text(columns: Sequence[str], rows: Sequence[dict]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(columns), extrasaction="raise", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        safe_row = {}
        for col in columns:
            val = row.get(col, "")
            if val is None:
                safe_row[col] = ""
            elif isinstance(val, bool):
                safe_row[col] = "true" if val else "false"
            elif isinstance(val, (int, float)):
                safe_row[col] = repr(val) if isinstance(val, float) else str(val)
            else:
                safe_row[col] = neutralize_csv_formula(str(val))
        writer.writerow(safe_row)
    return buf.getvalue()


def _build_report_markdown(report: dict) -> str:
    suite = report["clean_checkout_identifiability_suite"]
    theorems = suite["theorems"]
    t1 = theorems["T1_flux_scale_invariance"]
    t2 = theorems["T2_kinetic_turnover_pool_confounding"]
    t3 = theorems["T3_pre_vs_post_akgdh_confounding_without_glutamate"]
    t4 = theorems["T4_spectral_conditioning_and_profile_bounds"]
    t5 = theorems["T5_synthetic_recovery_and_nuisance_bands"]

    lines = [
        "# Wave C (Module 2B): 13C Carbon-Partitioning & Flux-Identifiability Benchmark",
        "",
        "> **Scope & Attribution:** Personal hobby and learning computational biophysics benchmark",
        "> developed with visible AI-assisted software engineering. Full credit to Solmonson et al.",
        "> (2022, *Nature* 604:349-353, CC BY 4.0) for the mouse midgestation 13C/15N tracing",
        "> datasets. All results are computational and retrospective identifiability analyses:",
        "> `biological_gates_advanced = 0`, `biological_validation_claim = false`,",
        "> `clinical_setpoints = false`, `protocol_instruction = false`, `cross_species_pooling = false`.",
        "",
        "## 1. Execution Mode & Non-Redistribution Guardrails",
        "",
        f"- **Mode:** `{sanitize_md_inline(report['execution_mode'])}`",
        f"- **artifacts_directory_consulted:** `{str(report['guardrails']['artifacts_directory_consulted']).lower()}`",
        f"- **Opt-in Figure 2 workbook supplied:** `{str(report['inputs']['opt_in_solmonson_fig2_supplied']).lower()}`",
        f"- **Opt-in Extended Data Fig 5 workbook supplied:** `{str(report['inputs']['opt_in_solmonson_edfig5_supplied']).lower()}`",
        "",
        "## 2. Five Mathematical Identifiability Proofs (Clean-Checkout Suite)",
        "",
        f"- **all_identifiability_theorems_passed:** `{str(suite['all_passed']).lower()}`",
        "",
        "| Theorem | Passed | Primary Diagnostic | Secondary Diagnostic |",
        "| --- | --- | --- | --- |",
        (
            f"| `T1_flux_scale_invariance` | `{t1['passed']}` | "
            f"`max_abs_mid_diff = {t1['max_abs_mid_diff']:.3e}` | "
            f"`first_turn_err = {t1['first_turn_analytic_max_abs_error']:.3e}` |"
        ),
        (
            f"| `T2_kinetic_turnover_pool_confounding` | `{t2['passed']}` | "
            f"`max_abs_traj_diff = {t2['max_abs_trajectory_diff']:.3e}` | `scales = [0.5, 1.0, 2.0, 5.0]` |"
        ),
        (
            f"| `T3_pre_vs_post_akgdh_confounding` | `{t3['passed']}` | "
            f"`cit_suc_mal_diff = {t3['max_abs_diff_cit_suc_mal']:.3e}` | "
            f"`glu_diff = {t3['max_abs_diff_glutamate']:.4f}` |"
        ),
        (
            f"| `T4_spectral_conditioning` | `{t4['passed']}` | "
            f"`full_rank = {t4['full_panel_cit_glu_suc_mal']['effective_rank']}/5 "
            f"(cond = {fmt_opt(t4['full_panel_cit_glu_suc_mal']['condition_number_jtj'], '.2f')})` | "
            f"`cit_mal_rank = {t4['reduced_panel_cit_mal_only']['effective_rank']}/5 "
            f"(lmin = {t4['reduced_panel_cit_mal_only']['lambda_min']:.2e})` |"
        ),
        (
            f"| `T5_recovery_and_nuisance_bands` | `{t5['passed']}` | "
            f"`max_rec_err = {t5['max_param_recovery_error']:.3e}` | "
            f"`alpha_pdh_lac_shift = {t5['nuisance_bands']['precursor_compartment_comparison']['param_shift_lac_minus_pyr']['alpha_pdh']:+.4f}` |"
        ),
        "",
    ]

    fig2 = report.get("opt_in_solmonson_fig2")
    if fig2 is not None:
        p2b = fig2["figure_2b_glucose_transfer"]["kinetic_fit"]["fitted_params"]
        p2c = fig2["figure_2c_glutamine_transfer"]["kinetic_fit"]["fitted_params"]
        g6p_p = fig2["figure_2d_g6p_shuffling"]["decompositions"]["placenta"].get("180min", {})
        g6p_e = fig2["figure_2d_g6p_shuffling"]["decompositions"]["embryo"].get("180min", {})
        lines.extend(
            [
                "## 3. Opt-In Solmonson 2022 Figure 2 Analysis (Destructive Cross-Sectional Cohorts)",
                "",
                f"- **Figure 2b `[U-13C]glucose` 3-compartment transfer (`0-180 min`):** "
                f"`e_inf = {p2b['e_inf']:.4f}`, `gamma_bp = {p2b['gamma_bp']:.4f}`, "
                f"`gamma_pe = {p2b['gamma_pe']:.4f}`, `RMSE = {fig2['figure_2b_glucose_transfer']['kinetic_fit']['rmse']:.4f}` "
                "(destructive serial litter sampling, NOT longitudinal same-embryo trajectories).",
                f"- **Figure 2c `[U-13C]glutamine` 3-compartment transfer (`0-240 min`):** "
                f"`e_inf = {p2c['e_inf']:.4f}`, `gamma_bp = {p2c['gamma_bp']:.4f}`, "
                f"`gamma_pe = {p2c['gamma_pe']:.4f}`, `RMSE = {fig2['figure_2c_glutamine_transfer']['kinetic_fit']['rmse']:.4f}`; "
                f"source quirks logged: `{len(fig2['figure_2c_glutamine_transfer']['source_quirks'])}` (including `E17` `'BLOOD'` inside `PLACENTA` block).",
                f"- **Figure 2d G6P shuffling at `180 min`:** "
                f"Placenta `f_HK = {fmt_opt(g6p_p.get('f_hk'))}`, `f_shuf = {fmt_opt(g6p_p.get('f_shuf'))}`, `m+4 > m+3 = {g6p_p.get('g6p_m4_gt_m3')}`; "
                f"Embryo `f_HK = {fmt_opt(g6p_e.get('f_hk'))}`, `f_shuf = {fmt_opt(g6p_e.get('f_shuf'))}`, `m+4 > m+3 = {g6p_e.get('g6p_m4_gt_m3')}`.",
                "",
            ]
        )

    ed5 = report.get("opt_in_solmonson_edfig5")
    if ed5 is not None:
        ed5d = ed5["extended_data_5d"]
        ed5g = ed5["extended_data_5g"]
        contrast = ed5g.get("e105_mut_vs_wt_contrast") or {}
        lines.extend(
            [
                "## 4. Opt-In Solmonson 2022 Extended Data Fig 5 Analysis (Read-Only Formula Audit + 139 Placentas)",
                "",
                f"- **ED 5d formula audit (read-only):** `B22/B23` `'Blood/Placenta'` label vs `Placenta/Blood` formula inversion detected = "
                f"`{ed5d['b22_b23_label_formula_inversion_detected']}`; cross-specimen/cross-genotype denominator mismatches detected = "
                f"`{len(ed5d['cross_specimen_denominator_anomalies'])}` (`DB79/DC79`); E10.5 `'?'` genotype records preserved = "
                f"`{len(ed5d['block3_e105_placenta_to_embryo']['question_mark_genotype_records'])}`.",
                f"- **ED 5g cohort:** `{ed5g['total_placentas']}` placentas across `E9.5`/`E10.5` x `WT`/`HET`/`MUT`; "
                f"raw measurement formula cells = `{ed5g['raw_region_formula_cells']}` (fail-closed verified); "
                f"derived-row formula cells audited read-only = `{ed5g['derived_region_formula_audit']['total_formula_cells']}` "
                f"(`{ed5g['derived_region_formula_audit']['shared_formula_masters']}` shared masters, "
                f"`{ed5g['derived_region_formula_audit']['shared_formula_followers']}` shared followers).",
            ]
        )
        if contrast:
            lines.append(
                f"- **E10.5 `MUT` vs `WT` precursor-dilution inversion:** "
                f"`Cit2/Pyr3` RoM `{fmt_opt(contrast.get('wt_cit2_over_pyr3_rom'), '.3f')} -> {fmt_opt(contrast.get('mut_cit2_over_pyr3_rom'), '.3f')}` "
                f"(MoR `{fmt_opt(contrast.get('wt_cit2_over_pyr3_mor'), '.3f')} -> {fmt_opt(contrast.get('mut_cit2_over_pyr3_mor'), '.3f')}`), "
                f"while precursor-invariant `Suc2/Cit2` drops `{fmt_opt(contrast.get('wt_suc2_over_cit2_rom'), '.3f')} -> {fmt_opt(contrast.get('mut_suc2_over_cit2_rom'), '.3f')}` "
                f"and `Mal2/Cit2` drops `{fmt_opt(contrast.get('wt_mal2_over_cit2_rom'), '.3f')} -> {fmt_opt(contrast.get('mut_mal2_over_cit2_rom'), '.3f')}`."
            )
        lines.append("")

    lines.extend(
        [
            "## Limitations",
            "",
            "- Retrospective computational identifiability only: no prospective biological validation and no clinical setpoints.",
            "- Formula cells are audited read-only and never executed, so derived values are trusted exactly as stored (except the logged ED5g AR38 natural-abundance clamp).",
            "- Opt-in Solmonson 2022 cohorts are destructive cross-sectional serial-litter samples, not longitudinal same-embryo trajectories.",
            "- Scope is mouse midgestation E9.5/E10.5 placenta and embryo under Decision D29; nothing here extrapolates to human gestation.",
            "",
        ]
    )
    return "\n".join(lines) + "\n"


def _build_input_manifest(exec_mode: str, fig2_data: dict | None, ed5_data: dict | None) -> dict:
    """Assemble the location-independent input manifest with flat opt-in workbook provenance."""
    manifest: dict[str, object] = {
        "schema_version": 1,
        "benchmark": RESULT_KIND,
        "mode": exec_mode,
        "tracked_inputs": {},
    }
    if fig2_data is not None:
        manifest["solmonson_fig2_basename"] = fig2_data["source_xlsx_basename"]
        manifest["solmonson_fig2_sha256"] = fig2_data["source_xlsx_sha256"]
        manifest["solmonson_fig2_license"] = (
            "CC BY 4.0 (Solmonson et al. 2022, Nature 604:349-353, MOESM5)"
        )
    if ed5_data is not None:
        manifest["solmonson_edfig5_basename"] = ed5_data["source_xlsx_basename"]
        manifest["solmonson_edfig5_sha256"] = ed5_data["source_xlsx_sha256"]
        manifest["solmonson_edfig5_license"] = (
            "CC BY 4.0 (Solmonson et al. 2022, Nature 604:349-353, MOESM10)"
        )
    return manifest


def carbon_partitioning_benchmark(
    output: Path,
    *,
    solmonson_fig2_xlsx: Path | None = None,
    solmonson_edfig5_xlsx: Path | None = None,
    repo_root: Path | None = None,
) -> dict:
    """Run Module 2B 13C carbon-partitioning & identifiability benchmark and publish bundle."""
    try:
        return _carbon_partitioning_benchmark_impl(
            output,
            solmonson_fig2_xlsx=solmonson_fig2_xlsx,
            solmonson_edfig5_xlsx=solmonson_edfig5_xlsx,
            repo_root=repo_root,
        )
    except MemoryError:
        raise InputError(
            f"Carbon partitioning benchmark is too large to compute in memory: {Path(output).absolute()}"
        ) from None


def _carbon_partitioning_benchmark_impl(
    output: Path,
    *,
    solmonson_fig2_xlsx: Path | None = None,
    solmonson_edfig5_xlsx: Path | None = None,
    repo_root: Path | None = None,
) -> dict:
    out_path = Path(output).absolute()
    if out_path.exists() or out_path.is_symlink():
        raise InputError(f"Output already exists: {out_path}")

    if repo_root is not None and Path(repo_root) == Path("."):
        # The CLI default "." is an auto-detect sentinel, not an authoritative root.
        repo_root = None
    elif repo_root is not None:
        explicit_root = Path(repo_root)
        if explicit_root.is_symlink() or not explicit_root.is_dir():
            raise InputError(f"Repository root must be a non-symlink directory: {repo_root}")

    fig2_path = Path(solmonson_fig2_xlsx) if solmonson_fig2_xlsx is not None else None
    ed5_path = Path(solmonson_edfig5_xlsx) if solmonson_edfig5_xlsx is not None else None

    # Preflight all opt-in inputs immediately after validating --out
    if fig2_path is not None:
        preflight_regular_file(
            fig2_path,
            "Solmonson 2022 Figure 2 source workbook",
            max_bytes=MAX_XLSX_BYTES,
        )
    if ed5_path is not None:
        preflight_regular_file(
            ed5_path,
            "Solmonson 2022 Extended Data Figure 5 source workbook",
            max_bytes=MAX_XLSX_BYTES,
        )

    artifacts_consulted = bool(
        (fig2_path is not None and is_under_artifacts_dir(fig2_path, repo_root=repo_root))
        or (ed5_path is not None and is_under_artifacts_dir(ed5_path, repo_root=repo_root))
    )

    # 1. Clean-checkout mathematical identifiability & synthetic recovery suite
    ident_suite = mp.run_clean_checkout_identifiability_suite()

    # Synthetic verification of G6P shuffling, PPP purine routing, and 3-compartment transfer
    syn_g6p = mp.decompose_g6p_shuffling(
        (0.60, 0.02, 0.01, 0.02, 0.01, 0.02, 0.32),
        (0.75, 0.01, 0.02, 0.03, 0.05, 0.02, 0.12),
    )
    syn_ppp = mp.analyze_ppp_purine_routing(
        (0.60, 0.02, 0.01, 0.02, 0.01, 0.02, 0.32),
        (0.85, 0.01, 0.02, 0.01, 0.01, 0.10),
        {
            "IMP": (0.80, 0.01, 0.02, 0.01, 0.01, 0.11, 0.02, 0.01, 0.01, 0.0, 0.0),
            "guanosine_monophosphate": (0.78, 0.01, 0.02, 0.01, 0.01, 0.12, 0.03, 0.01, 0.01, 0.0, 0.0),
        },
    )
    syn_times = [0.0, 30.0, 60.0, 120.0, 180.0]
    syn_traj = mp.eval_three_compartment_transfer(
        syn_times, e_inf=0.35, k_b=0.05, k_bp=0.04, gamma_bp=0.90, k_pe=0.03, gamma_pe=0.95
    )
    syn_kinetic_fit = mp.fit_three_compartment_transfer(
        syn_times, syn_traj["blood"], syn_traj["placenta"], syn_traj["embryo"], tracer_name="synthetic_verification"
    )

    # 2. Optional empirical analyses (zero artifacts/ consultation unless explicitly passed)
    fig2_data = analyze_solmonson_fig2_xlsx(fig2_path) if fig2_path is not None else None
    ed5_data = analyze_solmonson_edfig5_xlsx(ed5_path) if ed5_path is not None else None

    if fig2_data is not None and ed5_data is not None:
        exec_mode = "clean_checkout_suite_plus_opt_in_solmonson_fig2_and_edfig5"
    elif fig2_data is not None:
        exec_mode = "clean_checkout_suite_plus_opt_in_solmonson_fig2"
    elif ed5_data is not None:
        exec_mode = "clean_checkout_suite_plus_opt_in_solmonson_edfig5"
    else:
        exec_mode = "clean_checkout_mathematical_identifiability_only"

    # 3. Assemble CSV tables
    th = ident_suite["theorems"]
    theorem_rows = [
        {
            "theorem_id": "T1_flux_scale_invariance",
            "passed": th["T1_flux_scale_invariance"]["passed"],
            "primary_metric_name": "max_abs_mid_diff",
            "primary_metric_value": th["T1_flux_scale_invariance"]["max_abs_mid_diff"],
            "secondary_metric_name": "first_turn_analytic_max_abs_error",
            "secondary_metric_value": th["T1_flux_scale_invariance"]["first_turn_analytic_max_abs_error"],
            "statement": th["T1_flux_scale_invariance"]["statement"],
        },
        {
            "theorem_id": "T2_kinetic_turnover_pool_confounding",
            "passed": th["T2_kinetic_turnover_pool_confounding"]["passed"],
            "primary_metric_name": "max_abs_trajectory_diff",
            "primary_metric_value": th["T2_kinetic_turnover_pool_confounding"]["max_abs_trajectory_diff"],
            "secondary_metric_name": "n_scales_tested",
            "secondary_metric_value": len(th["T2_kinetic_turnover_pool_confounding"]["scales_tested"]),
            "statement": th["T2_kinetic_turnover_pool_confounding"]["statement"],
        },
        {
            "theorem_id": "T3_pre_vs_post_akgdh_confounding_without_glutamate",
            "passed": th["T3_pre_vs_post_akgdh_confounding_without_glutamate"]["passed"],
            "primary_metric_name": "max_abs_diff_cit_suc_mal",
            "primary_metric_value": th["T3_pre_vs_post_akgdh_confounding_without_glutamate"]["max_abs_diff_cit_suc_mal"],
            "secondary_metric_name": "max_abs_diff_glutamate",
            "secondary_metric_value": th["T3_pre_vs_post_akgdh_confounding_without_glutamate"]["max_abs_diff_glutamate"],
            "statement": th["T3_pre_vs_post_akgdh_confounding_without_glutamate"]["statement"],
        },
        {
            "theorem_id": "T4_spectral_conditioning_and_profile_bounds",
            "passed": th["T4_spectral_conditioning_and_profile_bounds"]["passed"],
            "primary_metric_name": "full_panel_condition_number_jtj",
            "primary_metric_value": th["T4_spectral_conditioning_and_profile_bounds"]["full_panel_cit_glu_suc_mal"]["condition_number_jtj"],
            "secondary_metric_name": "cit_mal_only_lambda_min",
            "secondary_metric_value": th["T4_spectral_conditioning_and_profile_bounds"]["reduced_panel_cit_mal_only"]["lambda_min"],
            "statement": th["T4_spectral_conditioning_and_profile_bounds"]["statement"],
        },
        {
            "theorem_id": "T5_synthetic_recovery_and_nuisance_bands",
            "passed": th["T5_synthetic_recovery_and_nuisance_bands"]["passed"],
            "primary_metric_name": "max_param_recovery_error",
            "primary_metric_value": th["T5_synthetic_recovery_and_nuisance_bands"]["max_param_recovery_error"],
            "secondary_metric_name": "alpha_pdh_lac_minus_pyr_shift",
            "secondary_metric_value": th["T5_synthetic_recovery_and_nuisance_bands"]["nuisance_bands"]["precursor_compartment_comparison"]["param_shift_lac_minus_pyr"]["alpha_pdh"],
            "statement": th["T5_synthetic_recovery_and_nuisance_bands"]["statement"],
        },
    ]

    t4 = th["T4_spectral_conditioning_and_profile_bounds"]
    t5 = th["T5_synthetic_recovery_and_nuisance_bands"]
    t5_rec = t5["recovered"]
    t5_nb = t5["nuisance_bands"]
    tca_rows: list[dict] = [
        {
            "scope": "synthetic_clean_checkout",
            "stratum_id": "full_panel_cit_glu_suc_mal",
            "n_specimens": 1,
            "precursor_proxy": "pyruvate",
            "observed_panel": "citrate+glutamate+succinate+malate",
            "alpha_pdh": t5_rec["alpha_pdh"],
            "phi_pc": t5_rec["phi_pc"],
            "phi_unlab_oaa": t5_rec["phi_unlab_oaa"],
            "phi_gln": t5_rec["phi_gln"],
            "phi_post_akg": t5_rec["phi_post_akg"],
            "rmse": t4["full_panel_cit_glu_suc_mal"]["rmse"],
            "effective_rank": t4["full_panel_cit_glu_suc_mal"]["effective_rank"],
            "condition_number_jtj": t4["full_panel_cit_glu_suc_mal"]["condition_number_jtj"],
            "cit2_over_pyr3_rom": None,
            "cit2_over_pyr3_mor": None,
            "suc2_over_cit2_rom": None,
            "suc2_over_cit2_mor": None,
            "mal2_over_cit2_rom": None,
            "mal2_over_cit2_mor": None,
            "alpha_pdh_pos_skew_span": t5_nb["positional_skew_band"]["alpha_pdh"]["span"],
            "alpha_pdh_lac_minus_pyr_shift": t5_nb["precursor_compartment_comparison"]["param_shift_lac_minus_pyr"]["alpha_pdh"],
        },
        {
            "scope": "synthetic_clean_checkout",
            "stratum_id": "reduced_panel_cit_mal_only",
            "n_specimens": 1,
            "precursor_proxy": "pyruvate",
            "observed_panel": "citrate+malate",
            "alpha_pdh": t4["reduced_panel_cit_mal_only"]["profile_bounds_95"]["alpha_pdh"]["estimate"],
            "phi_pc": t4["reduced_panel_cit_mal_only"]["profile_bounds_95"]["phi_pc"]["estimate"],
            "phi_unlab_oaa": t4["reduced_panel_cit_mal_only"]["profile_bounds_95"]["phi_unlab_oaa"]["estimate"],
            "phi_gln": t4["reduced_panel_cit_mal_only"]["profile_bounds_95"]["phi_gln"]["estimate"],
            "phi_post_akg": t4["reduced_panel_cit_mal_only"]["profile_bounds_95"]["phi_post_akg"]["estimate"],
            "rmse": t4["reduced_panel_cit_mal_only"]["rmse"],
            "effective_rank": t4["reduced_panel_cit_mal_only"]["effective_rank"],
            "condition_number_jtj": t4["reduced_panel_cit_mal_only"]["condition_number_jtj"],
            "cit2_over_pyr3_rom": None,
            "cit2_over_pyr3_mor": None,
            "suc2_over_cit2_rom": None,
            "suc2_over_cit2_mor": None,
            "mal2_over_cit2_rom": None,
            "mal2_over_cit2_mor": None,
            "alpha_pdh_pos_skew_span": None,
            "alpha_pdh_lac_minus_pyr_shift": None,
        },
    ]

    if ed5_data is not None:
        for sid, sdata in ed5_data["extended_data_5g"]["strata"].items():
            fit = sdata["tca_fit_pyruvate_proxy"]
            fr = fit["fitted_ratios"]
            er = sdata["empirical_ratios"]
            nb = sdata["nuisance_bands"]
            tca_rows.append(
                {
                    "scope": "opt_in_solmonson_ed5g_placenta",
                    "stratum_id": sid,
                    "n_specimens": sdata["n_specimens"],
                    "precursor_proxy": "pyruvate",
                    "observed_panel": "citrate+glutamate+succinate+malate",
                    "alpha_pdh": fr["alpha_pdh"],
                    "phi_pc": fr["phi_pc"],
                    "phi_unlab_oaa": fr["phi_unlab_oaa"],
                    "phi_gln": fr["phi_gln"],
                    "phi_post_akg": fr["phi_post_akg"],
                    "rmse": fit["rmse"],
                    "effective_rank": fit["spectrum"]["effective_rank"],
                    "condition_number_jtj": fit["spectrum"]["condition_number_jtj"],
                    "cit2_over_pyr3_rom": er["cit2_over_pyr3"]["ratio_of_means"],
                    "cit2_over_pyr3_mor": er["cit2_over_pyr3"]["mean_of_ratios"],
                    "suc2_over_cit2_rom": er["suc2_over_cit2"]["ratio_of_means"],
                    "suc2_over_cit2_mor": er["suc2_over_cit2"]["mean_of_ratios"],
                    "mal2_over_cit2_rom": er["mal2_over_cit2"]["ratio_of_means"],
                    "mal2_over_cit2_mor": er["mal2_over_cit2"]["mean_of_ratios"],
                    "alpha_pdh_pos_skew_span": nb["positional_skew_band"]["alpha_pdh"]["span"],
                    "alpha_pdh_lac_minus_pyr_shift": nb["precursor_compartment_comparison"]["param_shift_lac_minus_pyr"]["alpha_pdh"],
                }
            )

    kinetic_g6p_rows: list[dict] = [
        {
            "analysis_type": "synthetic_g6p_shuffling",
            "source_sheet": "synthetic",
            "compartment_or_group": "synthetic_embryo",
            "time_or_stage": "steady_state",
            "n_samples": 1,
            "metric_1_name": "f_hk",
            "metric_1_value": syn_g6p["f_hk"],
            "metric_2_name": "f_shuf",
            "metric_2_value": syn_g6p["f_shuf"],
            "metric_3_name": "f_glycog",
            "metric_3_value": syn_g6p["f_glycog"],
            "note": f"g6p_m4_gt_m3={syn_g6p['g6p_m4_gt_m3']}",
        },
        {
            "analysis_type": "synthetic_3comp_transfer",
            "source_sheet": "synthetic",
            "compartment_or_group": "blood_placenta_embryo",
            "time_or_stage": "0-180min",
            "n_samples": 15,
            "metric_1_name": "gamma_bp",
            "metric_1_value": syn_kinetic_fit["fitted_params"]["gamma_bp"],
            "metric_2_name": "gamma_pe",
            "metric_2_value": syn_kinetic_fit["fitted_params"]["gamma_pe"],
            "metric_3_name": "rmse",
            "metric_3_value": syn_kinetic_fit["rmse"],
            "note": "destructive_cross_sectional_verification",
        },
    ]

    if fig2_data is not None:
        p2b = fig2_data["figure_2b_glucose_transfer"]["kinetic_fit"]
        p2c = fig2_data["figure_2c_glutamine_transfer"]["kinetic_fit"]
        kinetic_g6p_rows.append(
            {
                "analysis_type": "opt_in_kinetic_transfer",
                "source_sheet": "Figure 2b",
                "compartment_or_group": "[U-13C]glucose",
                "time_or_stage": "0-180min",
                "n_samples": sum(fig2_data["figure_2b_glucose_transfer"]["sample_counts"].values()),
                "metric_1_name": "gamma_bp",
                "metric_1_value": p2b["fitted_params"]["gamma_bp"],
                "metric_2_name": "gamma_pe",
                "metric_2_value": p2b["fitted_params"]["gamma_pe"],
                "metric_3_name": "rmse",
                "metric_3_value": p2b["rmse"],
                "note": "destructive_serial_litter_cohorts",
            }
        )
        kinetic_g6p_rows.append(
            {
                "analysis_type": "opt_in_kinetic_transfer",
                "source_sheet": "Figure 2c",
                "compartment_or_group": "[U-13C]glutamine",
                "time_or_stage": "0-240min",
                "n_samples": sum(fig2_data["figure_2c_glutamine_transfer"]["sample_counts"].values()),
                "metric_1_name": "gamma_bp",
                "metric_1_value": p2c["fitted_params"]["gamma_bp"],
                "metric_2_name": "gamma_pe",
                "metric_2_value": p2c["fitted_params"]["gamma_pe"],
                "metric_3_name": "rmse",
                "metric_3_value": p2c["rmse"],
                "note": f"destructive_serial_litter_cohorts; quirks={len(fig2_data['figure_2c_glutamine_transfer']['source_quirks'])}",
            }
        )
        for comp, tmap in fig2_data["figure_2d_g6p_shuffling"]["decompositions"].items():
            for tlabel, dec in tmap.items():
                kinetic_g6p_rows.append(
                    {
                        "analysis_type": "opt_in_g6p_shuffling",
                        "source_sheet": "Figure 2d",
                        "compartment_or_group": comp,
                        "time_or_stage": tlabel,
                        "n_samples": dec["n_samples"],
                        "metric_1_name": "f_hk",
                        "metric_1_value": dec["f_hk"],
                        "metric_2_name": "f_shuf",
                        "metric_2_value": dec["f_shuf"],
                        "metric_3_name": "f_glycog",
                        "metric_3_value": dec["f_glycog"],
                        "note": f"g6p_m4_gt_m3={dec['g6p_m4_gt_m3']}",
                    }
                )
        for comp, p2e in fig2_data["figure_2e_ppp_purine_routing"].items():
            kinetic_g6p_rows.append(
                {
                    "analysis_type": "opt_in_ppp_purine_routing",
                    "source_sheet": "Figure 2e",
                    "compartment_or_group": comp,
                    "time_or_stage": "E10.5",
                    "n_samples": p2e["n_samples"],
                    "metric_1_name": "r5p_m5_over_labeled",
                    "metric_1_value": p2e["r5p_m5_over_labeled"],
                    "metric_2_name": "IMP_gt_m5_share",
                    "metric_2_value": p2e["purines"]["IMP"]["gt_m5_share_of_labeled"],
                    "metric_3_name": "guanosine_mp_gt_m5_share",
                    "metric_3_value": p2e["purines"]["guanosine_monophosphate"]["gt_m5_share_of_labeled"],
                    "note": "E10.5 [U-13C]glucose PPP ribose & purine ring",
                }
            )

    if ed5_data is not None:
        for bkey, stage in (
            ("block2_e95_placenta_to_embryo", "E9.5"),
            ("block3_e105_placenta_to_embryo", "E10.5"),
        ):
            blk = ed5_data["extended_data_5d"][bkey]
            for geno, gdat in blk["paired_transfer_by_genotype"].items():
                kinetic_g6p_rows.append(
                    {
                        "analysis_type": "opt_in_ed5d_transfer",
                        "source_sheet": "Extended Data 5d",
                        "compartment_or_group": f"embryo_over_placenta_{geno}",
                        "time_or_stage": stage,
                        "n_samples": gdat["n_paired"],
                        "metric_1_name": "m6_ratio_of_means",
                        "metric_1_value": gdat["embryo_over_placenta_m6"]["ratio_of_means"],
                        "metric_2_name": "m6_mean_of_ratios",
                        "metric_2_value": gdat["embryo_over_placenta_m6"]["mean_of_ratios"],
                        "metric_3_name": "total_labeled_rom",
                        "metric_3_value": gdat["embryo_over_placenta_total_labeled"]["ratio_of_means"],
                        "note": f"paired_only; B22_B23_inverted={ed5_data['extended_data_5d']['b22_b23_label_formula_inversion_detected']}",
                    }
                )

    # Location-independent: identical workbook bytes at any path yield identical manifest bytes.
    # The builder returns flat provenance; the published manifest keeps the established
    # container so existing consumers and CI keep byte-identical manifests.
    flat_manifest = _build_input_manifest(exec_mode, fig2_data, ed5_data)
    input_manifest = {
        key: flat_manifest[key]
        for key in ("schema_version", "benchmark", "mode", "tracked_inputs")
    }
    input_manifest["opt_in_external_inputs"] = {
        key: value for key, value in flat_manifest.items() if key.startswith("solmonson_")
    }

    species_scope = "mus_musculus_midgestation_13c_15n_carbon_partitioning_and_identifiability"
    dev_stage = "mouse_e9p5_e10p5_placenta_and_embryo_plus_synthetic_identifiability"
    scientific_review = "not_established_by_this_tool"

    report = {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        "decision_authorization": "D29",
        "species_and_material_scope": species_scope,
        "developmental_stage": dev_stage,
        "biological_gates_advanced": 0,
        "biological_validation_claim": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "protocol_instruction": False,
        "cross_species_pooling": False,
        "author_contacted": False,
        "artifacts_directory_consulted": artifacts_consulted,
        "opt_in_solmonson_fig2_supplied": fig2_data is not None,
        "opt_in_solmonson_edfig5_supplied": ed5_data is not None,
        "scientific_review": scientific_review,
        "kind": RESULT_KIND,
        "wave": "Wave C (Module 2B, Core G2 Biophysics)",
        "execution_mode": exec_mode,
        "attribution": {
            "project_framing": "Personal hobby and learning project with visible AI-assisted software development.",
            "credits": [
                "Solmonson et al. (2022, Nature 604:349-353, CC BY 4.0) — mouse midgestation [U-13C]glucose, [U-13C]glutamine, and [gamma-15N]glutamine tracing datasets (MOESM5, MOESM10)."
            ],
        },
        "guardrails": {
            "biological_gates_advanced": 0,
            "biological_validation_claim": False,
            "clinical_setpoints": False,
            "procurement_authorized": False,
            "protocol_instruction": False,
            "cross_species_pooling": False,
            "author_contacted": False,
            "artifacts_directory_consulted": artifacts_consulted,
            "formulas_executed": False,
        },
        "inputs": {
            "opt_in_solmonson_fig2_supplied": fig2_data is not None,
            "opt_in_solmonson_edfig5_supplied": ed5_data is not None,
        },
        "clean_checkout_identifiability_suite": ident_suite,
        "all_identifiability_theorems_passed": ident_suite["all_passed"],
        "synthetic_auxiliary_verifications": {
            "g6p_shuffling": syn_g6p,
            "ppp_purine_routing": syn_ppp,
            "three_compartment_transfer_recovery": syn_kinetic_fit,
        },
        "opt_in_solmonson_fig2": fig2_data,
        "opt_in_solmonson_edfig5": ed5_data,
    }

    md_text = _build_report_markdown(report)
    th_csv = _write_csv_text(IDENTIFIABILITY_THEOREM_COLUMNS, theorem_rows)
    tca_csv = _write_csv_text(TCA_FIT_COLUMNS, tca_rows)
    kin_csv = _write_csv_text(KINETIC_G6P_COLUMNS, kinetic_g6p_rows)

    input_raw = json_bytes(input_manifest)
    files: dict[str, bytes] = {
        "input_manifest.json": input_raw,
        "carbon_partitioning_report.json": json_bytes(report),
        "identifiability_theorems.csv": th_csv.encode("utf-8"),
        "tca_fits_and_bounds.csv": tca_csv.encode("utf-8"),
        "kinetic_and_g6p_summary.csv": kin_csv.encode("utf-8"),
        "REPORT.md": md_text.encode("utf-8"),
    }

    metadata = {
        "decision_authorization": "D29",
        "species_and_material_scope": species_scope,
        "developmental_stage": dev_stage,
        "execution_mode": exec_mode,
        "all_identifiability_theorems_passed": ident_suite["all_passed"],
        "biological_gates_advanced": 0,
        "biological_validation_claim": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "protocol_instruction": False,
        "cross_species_pooling": False,
        "author_contacted": False,
        "artifacts_directory_consulted": artifacts_consulted,
        "opt_in_solmonson_fig2_supplied": fig2_data is not None,
        "opt_in_solmonson_edfig5_supplied": ed5_data is not None,
        "scientific_review": scientific_review,
    }
    receipt = publish_bundle(
        out_path,
        kind=RESULT_KIND,
        input_raw=input_raw,
        files=files,
        metadata=metadata,
    )
    if not ident_suite["all_passed"]:
        failed_theorems = sorted(
            tid for tid, theorem in ident_suite["theorems"].items() if not theorem["passed"]
        )
        raise InputError(
            "Identifiability theorem(s) failed: "
            + (", ".join(failed_theorems) if failed_theorems else "all_passed=false")
            + f" (bundle remains published for diagnosis at {out_path})"
        )
    return receipt
