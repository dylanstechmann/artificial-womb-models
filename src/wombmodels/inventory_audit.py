"""Unified offline 90-day audit-readiness rollup across tracked evidence & candidate inventories.

Pure read-only verification and consolidation module (zero new physics models;
never accesses untracked ``artifacts/`` and never modifies ``EVIDENCE.md``).
Validates and indexes:
- Every tracked observation dataset card under ``config/observations/*.json``
  via ``observations.validate_dataset``;
- Every tracked source-inventory manifest under ``config/source_inventories/*.json``
  (plus CSV sidecar counts), asserting that zero unreviewed candidate manifests
  falsely claim human approval or ``EVIDENCE.md`` promotion;
- Every tracked perfusion-observation manifest under ``config/perfusion_observations/*.json``;
- The machine-readable reviewed evidence ledger ``config/evidence.json`` via
  ``evidence.validate_ledger``;
- Read-only Markdown table structural hygiene on ``EVIDENCE.md`` (detecting
  orphaned pipe-delimited rows sitting outside the main table without editing
  the ledger).

Because only tracked files under the declared repository root are read, the
published bundle is deterministic and byte-identical in both local and clean-
checkout environments. Passing checks establish repository integrity and audit
readiness only — never scientific acceptance or biological gate movement.
"""
from __future__ import annotations

import contextlib
import datetime
import io
import math
import os
import re
from pathlib import Path

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, read_json, sha256
from .evidence import validate_ledger
from .observations import (
    ASSESSMENT_CONTEXTS,
    COHORT_WINDOW_STATUSES,
    COUNTED_ENTITIES,
    COVERAGE_CATEGORIES,
    COVERAGE_VALUE_STATUSES,
    DISPOSITION_COMPLETENESS,
    EVIDENCE_STATUSES,
    FUNCTIONAL_EVIDENCE_CLASSES,
    FUNCTIONAL_PROCESSES,
    MEASUREMENT_PAIR_LINKAGE_BASES,
    MEASUREMENT_PAIR_TYPES,
    MEASUREMENT_ROLES,
    MODEL_KINDS,
    REPLICATE_ROLES,
    REVIEW_STATES,
    SOURCE_DECLARATION_STATES,
    SOURCE_KINDS,
    SPECIES,
    STAGE_TRACKS,
    UNIT_KINDS,
    validate_dataset,
)
from .phenotype_intake import OUTCOMES, POPULATIONS

RESULT_KIND = "evidence_inventory_audit"
MAX_MARKDOWN_BYTES = 2_000_000

OBS_COLUMNS = (
    "file",
    "dataset_id",
    "source_kind",
    "review_status",
    "observation_count",
    "measurement_pair_count",
    "cohort_coverage_count",
    "non_null_unit_id_count",
    "species",
    "sha256",
)

INV_COLUMNS = (
    "file",
    "review_classification",
    "review_status",
    "human_review",
    "doi_count",
    "pmcid_count",
    "sha256",
)

_DOI_RE = re.compile(r"(?<![0-9A-Za-z.])10\.\d{4,9}/(?:[^\s\"'<>()\[\]{}`&?#]|\([^\s\"'<>()\[\]{}`&?#]+\))+")
_PMCID_RE = re.compile(r"\bPMC\d{5,}\b")
_MD_LINK_RE = re.compile(r"\]\(([^)#\s]+\.md)\)")
_ANY_MD_LINK_RE = re.compile(r"\[[^\]]*\]\(((?:[^()\n]|\([^()\n]*\))+)\)")
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$", re.MULTILINE)
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_README_CMD_ROW_RE = re.compile(r"^\| `([a-z0-9-]+)` \|", re.MULTILINE)
_CLI_HELP_CMDS_RE = re.compile(r"\{([a-z0-9-]+(?:,[a-z0-9-]+)+)\}")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_FORBIDDEN_APPROVAL_STATES = {"approved", "accepted", "complete", "promoted", "verified"}
_ALLOWED_BIO_CLINICAL_GATE_STATES = {"not_established", "unassessed"}
_DOCMAP_UNLISTED = {"README.md", "DOCUMENT_MAP.md"}

SOURCE_INVENTORY_REF_KEYS = frozenset({
    "aggregate_table_csv",
    "assessment_path",
    "audit_doc",
    "audit_module",
    "audit_report",
    "availability_crosswalk",
    "candidate_dataset",
    "candidate_file",
    "candidate_intake",
    "candidate_intake_path",
    "candidate_observation_card",
    "candidate_observation_dataset",
    "candidate_path",
    "contract_path",
    "coronal_section_crosswalk_path",
    "crosswalk_note",
    "crosswalk_path",
    "csv_crosswalk_path",
    "csv_extract_path",
    "derived_summary_file",
    "fastq_manifest_path",
    "figure1_source_cell_ledger",
    "file_manifest_path",
    "function",
    "historical_inventory_path",
    "intake_note",
    "length_measurement_candidate_dataset",
    "paired_difference_summary_csv",
    "path",
    "report_path",
    "review_packet",
    "runtime_path",
    "sample_crosswalk_path",
    "schema_path",
    "screen_report",
    "source_screen",
    "standalone_in_vivo_record",
    "summary_doc",
    "summary_reconstruction_path",
    "table_path",
    "table_s1_source_cells",
    "test_path",
    "validator",
})
SOURCE_INVENTORY_LIST_REF_KEYS = frozenset({
    "validators",
})
SOURCE_INVENTORY_STR_OR_OBJECT_REF_KEYS = frozenset({
    "observation_intake",
    "perfusion_manifest",
    "source_inventory",
})
_EXTERNAL_UPSTREAM_REF_CONTAINERS = frozenset({
    "files_inspected",
    "analysis_code_repository",
    "segmentation_code_qualification",
    "companion_repository_metadata_only",
})
FORBIDDEN_REDISTRIBUTION_EXTENSIONS = frozenset({
    ".xml", ".xlsx", ".xls", ".docx", ".pdf", ".zip",
    ".7z", ".doc", ".gz", ".ods", ".ppt", ".pptx", ".rar", ".tar", ".tgz",
    ".stl", ".soft", ".pzfx", ".fastq", ".bam", ".mtx", ".h5ad",
})
_SKIP_WALK_DIRS = frozenset({
    "__pycache__",
    "artifacts",
    "tmp",
    ".venv",
    ".git",
    ".claude",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
})

SCHEMA_FILENAMES = (
    "cohort-coverage.schema.json",
    "developmental-observation.schema.json",
    "observation-dataset.schema.json",
    "phenotype-intake.schema.json",
)

_SCHEMA_ENUM_EXPECTATIONS: tuple[tuple[str, tuple[str, ...], frozenset[str] | set[str]], ...] = (
    ("cohort-coverage.schema.json", ("properties", "group_label_status", "enum"), {"reported", "not_reported", "ambiguous"}),
    ("cohort-coverage.schema.json", ("properties", "counted_entity_kind", "enum"), COUNTED_ENTITIES),
    ("cohort-coverage.schema.json", ("properties", "denominator", "properties", "value_status", "enum"), COVERAGE_VALUE_STATUSES),
    ("cohort-coverage.schema.json", ("properties", "declarations", "items", "properties", "category", "enum"), COVERAGE_CATEGORIES),
    ("cohort-coverage.schema.json", ("properties", "declarations", "items", "properties", "scope", "enum"), {"within_denominator", "outside_denominator", "unresolved"}),
    ("cohort-coverage.schema.json", ("properties", "declarations", "items", "properties", "quantity_kind", "enum"), {"count", "percentage", "other"}),
    ("cohort-coverage.schema.json", ("properties", "declarations", "items", "properties", "value_status", "enum"), COVERAGE_VALUE_STATUSES),
    ("cohort-coverage.schema.json", ("properties", "cohort_window_status", "enum"), COHORT_WINDOW_STATUSES),
    ("cohort-coverage.schema.json", ("properties", "disposition_completeness", "enum"), DISPOSITION_COMPLETENESS),
    ("cohort-coverage.schema.json", ("properties", "categories_mutually_exclusive", "enum"), SOURCE_DECLARATION_STATES),
    ("cohort-coverage.schema.json", ("properties", "categories_exhaustive", "enum"), SOURCE_DECLARATION_STATES),
    ("developmental-observation.schema.json", ("properties", "evidence_status", "enum"), EVIDENCE_STATUSES),
    ("developmental-observation.schema.json", ("properties", "species", "enum"), SPECIES),
    ("developmental-observation.schema.json", ("properties", "stage_track", "enum"), STAGE_TRACKS),
    ("developmental-observation.schema.json", ("properties", "model_system", "properties", "kind", "enum"), MODEL_KINDS),
    ("developmental-observation.schema.json", ("properties", "assay", "properties", "measurement_role", "enum"), MEASUREMENT_ROLES),
    ("developmental-observation.schema.json", ("properties", "assay", "properties", "functional_evidence_class", "enum"), FUNCTIONAL_EVIDENCE_CLASSES),
    ("developmental-observation.schema.json", ("properties", "assay", "properties", "functional_context", "properties", "process", "enum"), FUNCTIONAL_PROCESSES),
    ("developmental-observation.schema.json", ("properties", "assay", "properties", "functional_context", "properties", "assessment_context", "enum"), ASSESSMENT_CONTEXTS),
    ("developmental-observation.schema.json", ("properties", "independent_unit", "properties", "kind", "enum"), UNIT_KINDS),
    ("developmental-observation.schema.json", ("properties", "independent_unit", "properties", "members", "items", "properties", "kind", "enum"), UNIT_KINDS - {"sample_pool", "not_reported"}),
    ("developmental-observation.schema.json", ("properties", "observation", "properties", "replicate_role", "enum"), REPLICATE_ROLES),
    ("developmental-observation.schema.json", ("properties", "observation", "properties", "summary_statistic", "properties", "kind", "enum"), {"median_iqr", "mean_sd", "reported_plus_minus"}),
    ("developmental-observation.schema.json", ("properties", "observation", "properties", "summary_statistic", "properties", "plus_minus_type", "enum"), {"standard_deviation", "standard_error", "confidence_interval", "measurement_uncertainty", "not_reported"}),
    ("observation-dataset.schema.json", ("properties", "source_revision", "properties", "source_kind", "enum"), SOURCE_KINDS),
    ("observation-dataset.schema.json", ("properties", "source_revision", "properties", "review_status", "enum"), REVIEW_STATES),
    ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "developmental_scope", "properties", "species", "enum"), SPECIES),
    ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "developmental_scope", "properties", "stage_tracks", "items", "enum"), STAGE_TRACKS),
    ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "source_resolution", "properties", "version_type", "enum"), {"published_version", "accepted_manuscript", "author_manuscript", "preprint", "repository_record", "unknown"}),
    ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "source_resolution", "properties", "access_status", "enum"), {"full_text_free_to_read", "metadata_only", "restricted", "unknown"}),
    ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "source_resolution", "properties", "oa_subset_status", "enum"), {"included", "not_included", "not_checked", "not_applicable"}),
    ("observation-dataset.schema.json", ("properties", "artifacts", "items", "properties", "source_resolution", "properties", "reuse_status", "enum"), {"explicit_license", "not_confirmed", "permission_required", "public_domain"}),
    ("observation-dataset.schema.json", ("properties", "transitions", "items", "properties", "continuity_status", "enum"), {"demonstrated", "contradicted", "not_reported"}),
    ("observation-dataset.schema.json", ("properties", "measurement_pairs", "items", "properties", "pair_type", "enum"), MEASUREMENT_PAIR_TYPES),
    ("observation-dataset.schema.json", ("properties", "measurement_pairs", "items", "properties", "linkage_basis", "enum"), MEASUREMENT_PAIR_LINKAGE_BASES),
    ("phenotype-intake.schema.json", ("$defs", "condition", "properties", "role", "enum"), {"comparator", "exposure", "other"}),
    ("phenotype-intake.schema.json", ("$defs", "outcome", "properties", "status", "enum"), OUTCOMES),
    ("phenotype-intake.schema.json", ("$defs", "cohort", "properties", "population", "enum"), POPULATIONS),
    ("phenotype-intake.schema.json", ("$defs", "cohort", "properties", "selection_frame", "enum"), {"reported_complete", "partial", "not_reported"}),
)


def _has_symlink_component(root: Path, rel_path: Path, cache: dict[Path, bool] | None = None) -> bool:
    """Return True if any path component from root down through rel_path is a symlink."""
    cur = root
    for part in rel_path.parts:
        if part in ("", "."):
            continue
        cur = cur / part
        if cache is not None and cur in cache:
            is_link = cache[cur]
        else:
            is_link = cur.is_symlink()
            if cache is not None:
                cache[cur] = is_link
        if is_link:
            return True
    return False


def _strip_fenced_code_blocks(text: str) -> str:
    """Remove CommonMark backtick (```) and tilde (~~~) fenced code blocks line-by-line."""
    out_lines: list[str] = []
    fence_char: str | None = None
    fence_len = 0
    for line in text.splitlines(keepends=True):
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        if fence_char is None:
            if indent <= 3:
                match = re.match(r"^(`{3,}|~{3,})(.*)$", stripped.rstrip("\r\n"))
                if match:
                    marker, info = match.group(1), match.group(2)
                    if not (marker[0] == "`" and "`" in info):
                        fence_char = marker[0]
                        fence_len = len(marker)
                        continue
            out_lines.append(line)
        else:
            if indent <= 3:
                close_match = re.match(
                    rf"^{re.escape(fence_char)}{{{fence_len},}}[ \t]*$",
                    stripped.rstrip("\r\n"),
                )
                if close_match:
                    fence_char = None
                    fence_len = 0
    return "".join(out_lines)


def _require_safe_file(path: Path, root: Path, label: str) -> Path:
    if path.is_symlink() or not path.is_file():
        raise InputError(f"{label} must be a regular non-symlink file: {path.name}")
    resolved_root = root.resolve()
    try:
        path.resolve().relative_to(resolved_root)
    except ValueError as exc:
        raise InputError(f"{label} escapes audited root: {path.name}") from exc
    return path


def _require_safe_dir(path: Path, root: Path, label: str) -> Path:
    if path.is_symlink() or not path.is_dir():
        raise InputError(f"{label} must be a non-symlink directory")
    resolved_root = root.resolve()
    try:
        path.resolve().relative_to(resolved_root)
    except ValueError as exc:
        raise InputError(f"{label} escapes audited root") from exc
    return path


def _collect_identifiers(obj: object, dois: set[str], pmcids: set[str]):
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_identifiers(v, dois, pmcids)
    elif isinstance(obj, list):
        for item in obj:
            _collect_identifiers(item, dois, pmcids)
    elif isinstance(obj, str):
        for match in _DOI_RE.finditer(obj):
            doi = match.group(0).rstrip(".,;:")
            while doi.endswith(")") and doi.count(")") > doi.count("("):
                doi = doi[:-1]
            dois.add(doi.lower())
        for m in _PMCID_RE.findall(obj):
            pmcids.add(m)


def _audit_evidence_md_table(text: str) -> dict:
    """Read-only structural check for orphaned Markdown pipe rows in EVIDENCE.md."""
    lines = text.splitlines()
    table_start = None
    table_end = None
    in_table = False
    orphaned: list[dict] = []

    for idx, line in enumerate(lines, 1):
        is_pipe = line.lstrip().startswith("|")
        if table_start is None:
            if is_pipe:
                table_start = idx
                table_end = idx
                in_table = True
        elif in_table:
            if is_pipe:
                table_end = idx
            else:
                in_table = False
        else:
            if is_pipe:
                orphaned.append({
                    "line": idx,
                    "snippet": line.strip()[:90],
                })

    return {
        "total_lines": len(lines),
        "primary_table_start_line": table_start,
        "primary_table_end_line": table_end,
        "orphaned_pipe_row_count": len(orphaned),
        "orphaned_pipe_rows": orphaned,
        "clean_single_table": table_start is not None and len(orphaned) == 0,
    }


def _audit_document_map(repo_root: Path, manifest_files: dict[str, dict]) -> dict:
    """Read-only completeness check on DOCUMENT_MAP.md when present in repo_root."""
    doc_map_path = repo_root / "DOCUMENT_MAP.md"
    if not doc_map_path.exists() and not doc_map_path.is_symlink():
        return {"status": "not_present_in_root"}
    _require_safe_file(doc_map_path, repo_root, "DOCUMENT_MAP.md")
    with doc_map_path.open("rb") as fh:
        raw = fh.read(MAX_MARKDOWN_BYTES + 1)
    if len(raw) > MAX_MARKDOWN_BYTES:
        raise InputError("DOCUMENT_MAP.md exceeds bounded audit limit")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InputError("DOCUMENT_MAP.md must be valid UTF-8") from exc
    manifest_files["DOCUMENT_MAP.md"] = {"sha256": sha256(raw), "size_bytes": len(raw)}

    linked = _MD_LINK_RE.findall(text)
    root_docs = sorted(
        p.name
        for p in repo_root.glob("*.md")
        if p.name not in _DOCMAP_UNLISTED and not p.is_symlink() and p.is_file()
    )
    missing_from_map = [name for name in root_docs if name not in linked]
    duplicate_links = sorted({name for name in linked if linked.count(name) > 1})
    broken_links = sorted({
        name
        for name in linked
        if (repo_root / name).is_symlink() or not (repo_root / name).is_file()
    })
    return {
        "status": "audited",
        "root_markdown_count": len(root_docs),
        "linked_count": len(linked),
        "missing_from_map": missing_from_map,
        "duplicate_links": duplicate_links,
        "broken_links": broken_links,
        "clean": not missing_from_map and not duplicate_links and not broken_links,
    }


def _parse_iso_date(value: object) -> datetime.date | None:
    if not isinstance(value, str) or not _ISO_DATE_RE.fullmatch(value):
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def _audit_roadmap_structure(register: dict) -> dict:
    """Pure structural and DAG integrity audit of roadmap.json without reading artifacts/."""
    sections = ("requirements", "gates", "milestones", "achievements", "tasks", "uncertainties", "decision_log")
    errors: list[str] = []
    seen_ids: set[str] = set()
    duplicate_ids: set[str] = set()
    section_items: dict[str, list[dict]] = {}

    for sec in sections:
        raw_list = register.get(sec)
        if raw_list is None:
            section_items[sec] = []
            continue
        if not isinstance(raw_list, list):
            errors.append(f"section {sec} must be a list")
            section_items[sec] = []
            continue
        valid_dicts: list[dict] = []
        for idx, item in enumerate(raw_list):
            if not isinstance(item, dict):
                errors.append(f"{sec}[{idx}] must be an object")
                continue
            valid_dicts.append(item)
            item_id = item.get("id")
            if not isinstance(item_id, str) or not item_id.strip():
                errors.append(f"{sec}[{idx}] missing string id")
                continue
            if item_id in seen_ids:
                duplicate_ids.add(item_id)
                errors.append(f"duplicate id {item_id}")
            else:
                seen_ids.add(item_id)
        section_items[sec] = valid_dicts

    gate_ids = {g["id"] for g in section_items["gates"] if isinstance(g.get("id"), str)}
    uncertainty_ids = {u["id"] for u in section_items["uncertainties"] if isinstance(u.get("id"), str)}
    milestone_ids = {m["id"] for m in section_items["milestones"] if isinstance(m.get("id"), str)}
    tasks = section_items["tasks"]
    task_edges: dict[str, list[str]] = {}
    for t in tasks:
        tid_val = t.get("id")
        if isinstance(tid_val, str) and tid_val.strip():
            deps_val = t.get("depends_on")
            bucket = task_edges.setdefault(tid_val, [])
            if isinstance(deps_val, list):
                for dep in deps_val:
                    if isinstance(dep, str):
                        bucket.append(dep)
    task_ids = set(task_edges)

    for req in section_items["requirements"]:
        gid = req.get("gate_id")
        if gid not in gate_ids:
            errors.append(f"requirement {req.get('id')} references unknown gate_id {gid!r}")
    for ms in section_items["milestones"]:
        gid = ms.get("gate_id")
        if gid not in gate_ids:
            errors.append(f"milestone {ms.get('id')} references unknown gate_id {gid!r}")

    max_cap: float | None = None
    for task in tasks:
        tid = str(task.get("id", "<unknown>"))
        gid = task.get("gate_id")
        if gid not in gate_ids:
            errors.append(f"task {tid} references unknown gate_id {gid!r}")
        uid = task.get("uncertainty_id")
        if uid not in uncertainty_ids:
            errors.append(f"task {tid} references unknown uncertainty_id {uid!r}")
        cap = task.get("agent_hour_cap")
        if (
            isinstance(cap, bool)
            or not isinstance(cap, (int, float))
            or not math.isfinite(cap)
            or not 0 < cap <= 48
        ):
            errors.append(f"task {tid} has invalid agent_hour_cap {cap!r} (must be in (0, 48])")
        else:
            max_cap = float(cap) if max_cap is None else max(max_cap, float(cap))
        deps = task.get("depends_on")
        if not isinstance(deps, list) or len(deps) > 20:
            errors.append(f"task {tid} depends_on must be a list of at most 20 items")
        else:
            if len(set(d for d in deps if isinstance(d, str))) != len(deps):
                errors.append(f"task {tid} has duplicate or non-string dependencies")
            for dep in deps:
                if not isinstance(dep, str):
                    errors.append(f"task {tid} dependency {dep!r} must be a string")
                elif dep not in task_ids and dep not in milestone_ids:
                    errors.append(f"task {tid} references unknown dependency {dep!r}")

    # 3-color DFS for task DAG acyclicity
    color: dict[str, int] = {}  # 0/absent=unvisited, 1=visiting, 2=done
    dag_acyclic = True

    def _dfs(node: str, stack: list[str]) -> None:
        nonlocal dag_acyclic
        color[node] = 1
        for dep in task_edges[node]:
            if dep in task_ids:
                state = color.get(dep, 0)
                if state == 1:
                    dag_acyclic = False
                    cycle = " -> ".join(stack[stack.index(dep):] + [dep])
                    errors.append(f"task dependency cycle detected: {cycle}")
                elif state == 0:
                    _dfs(dep, stack + [dep])
        color[node] = 2

    for tid in sorted(task_ids):
        if color.get(tid, 0) == 0:
            _dfs(tid, [tid])

    raw_dec_log = register.get("decision_log")
    decision_log_malformed = (
        (raw_dec_log is not None and not isinstance(raw_dec_log, list))
        or (isinstance(raw_dec_log, list) and len(section_items["decision_log"]) != len(raw_dec_log))
    )
    has_assessment_key = "assessment_date" in register
    raw_assessment = register.get("assessment_date")
    assessment_date_obj = _parse_iso_date(raw_assessment) if has_assessment_key else None
    if has_assessment_key and assessment_date_obj is None:
        errors.append(f"invalid assessment_date {raw_assessment!r} (expected YYYY-MM-DD)")

    has_invalid_decision_date = False
    dated_decisions: list[datetime.date] = []
    undated_decisions: list[dict] = []
    for dec in section_items["decision_log"]:
        if "date" in dec:
            parsed = _parse_iso_date(dec["date"])
            if parsed is None:
                has_invalid_decision_date = True
                errors.append(
                    f"decision {dec.get('id')} has invalid date {dec['date']!r} (expected YYYY-MM-DD)"
                )
            else:
                dated_decisions.append(parsed)
        else:
            undated_decisions.append(dec)

    if dated_decisions and undated_decisions:
        has_invalid_decision_date = True
        for dec in undated_decisions:
            errors.append(f"decision {dec.get('id')} is missing date (expected YYYY-MM-DD)")

    max_decision_date: str | None = None
    assessment_date_current: bool | None = None
    if dated_decisions:
        max_dec_obj = max(dated_decisions)
        max_decision_date = max_dec_obj.isoformat()
        if not has_assessment_key:
            errors.append(
                f"missing assessment_date while decision_log contains dated entries through {max_decision_date}"
            )
            assessment_date_current = False
        elif assessment_date_obj is None:
            assessment_date_current = False
        elif assessment_date_obj < max_dec_obj:
            errors.append(
                f"assessment_date {raw_assessment} precedes latest decision_log date {max_decision_date}"
            )
            assessment_date_current = False
        else:
            assessment_date_current = not has_invalid_decision_date and not decision_log_malformed
    elif has_invalid_decision_date or decision_log_malformed:
        assessment_date_current = False
    elif has_assessment_key:
        assessment_date_current = assessment_date_obj is not None

    return {
        "status": "audited",
        "unique_ids_checked": len(seen_ids),
        "duplicate_ids": sorted(duplicate_ids),
        "tasks_checked": len(tasks),
        "dag_acyclic": dag_acyclic,
        "max_agent_hour_cap_observed": max_cap,
        "assessment_date": raw_assessment if isinstance(raw_assessment, str) else None,
        "max_decision_log_date": max_decision_date,
        "assessment_date_gte_max_decision_date": assessment_date_current,
        "errors": sorted(set(errors)),
        "clean": len(errors) == 0,
    }


def _audit_roadmap_tracked_pins(repo_root: Path, manifest_files: dict[str, dict]) -> tuple[dict, dict]:
    """Read-only audit of tracked (non-artifacts/) roadmap.json SHA-256 pins, bio/clinical gates, and DAG structure."""
    roadmap_path = repo_root / "config" / "program" / "roadmap.json"
    if not roadmap_path.exists() and not roadmap_path.is_symlink():
        return {"status": "not_present_in_root"}, {"status": "not_present_in_root"}
    _require_safe_file(roadmap_path, repo_root, "config/program/roadmap.json")
    register, raw = read_json(roadmap_path)
    manifest_files["config/program/roadmap.json"] = {"sha256": sha256(raw), "size_bytes": len(raw)}

    gates = register.get("gates")
    if not isinstance(gates, list):
        raise InputError("config/program/roadmap.json must contain a gates list")
    bio_clinical_checked = 0
    bio_clinical_advanced = 0
    for gate in gates:
        if not isinstance(gate, dict):
            raise InputError("Roadmap gate entry must be an object")
        domain = gate.get("domain")
        if domain in {"biological", "clinical"}:
            bio_clinical_checked += 1
            status = gate.get("status")
            if status not in _ALLOWED_BIO_CLINICAL_GATE_STATES:
                bio_clinical_advanced += 1
                raise InputError(
                    f"Biological/clinical gate {gate.get('id')} declares non-baseline status: {status!r}"
                )

    tracked_matched = 0
    tracked_mismatches: list[dict] = []
    untracked_skipped = 0
    resolved_root = repo_root.resolve()
    symlink_cache: dict[Path, bool] = {}
    for section in ("achievements", "milestones", "tasks", "decision_log", "decisions"):
        items = register.get(section, [])
        if not isinstance(items, list):
            raise InputError(f"Roadmap section {section} must be a list")
        for item in items:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("id", ""))
            for ev in item.get("evidence", []):
                if not isinstance(ev, dict):
                    continue
                rel_path = ev.get("path")
                expected_sha = ev.get("sha256")
                if not isinstance(rel_path, str) or not rel_path:
                    raise InputError(f"Roadmap evidence entry for {item_id} has invalid path")
                if rel_path.startswith("artifacts/"):
                    untracked_skipped += 1
                    continue
                rel_obj = Path(rel_path)
                if rel_obj.is_absolute() or ".." in rel_obj.parts:
                    raise InputError(f"Roadmap tracked pin path escapes repo root: {rel_path}")
                if _has_symlink_component(repo_root, rel_obj, symlink_cache):
                    raise InputError(f"Roadmap tracked pin must not be a symlink: {rel_path}")
                target = repo_root / rel_obj
                try:
                    target.resolve().relative_to(resolved_root)
                except ValueError as exc:
                    raise InputError(f"Roadmap tracked pin escapes audited root: {rel_path}") from exc
                if not target.is_file():
                    tracked_mismatches.append({
                        "item_id": item_id,
                        "path": rel_path,
                        "expected_sha256": expected_sha,
                        "observed_sha256": None,
                        "status": "missing",
                    })
                    continue
                observed_sha = sha256(target.read_bytes())
                if observed_sha == expected_sha:
                    tracked_matched += 1
                else:
                    tracked_mismatches.append({
                        "item_id": item_id,
                        "path": rel_path,
                        "expected_sha256": expected_sha,
                        "observed_sha256": observed_sha,
                        "status": "hash_mismatch",
                    })

    tracked_checked = tracked_matched + len(tracked_mismatches)
    pins_audit = {
        "status": "audited",
        "tracked_pins_checked": tracked_checked,
        "tracked_pins_matched": tracked_matched,
        "tracked_pin_mismatches": tracked_mismatches,
        "all_tracked_match": len(tracked_mismatches) == 0,
        "untracked_artifact_pins_skipped": untracked_skipped,
        "biological_clinical_gates_checked": bio_clinical_checked,
        "biological_gates_advanced": bio_clinical_advanced,
    }
    structure_audit = _audit_roadmap_structure(register)
    return pins_audit, structure_audit


def _resolve_schema_path(doc: dict, path: tuple[str, ...]):
    cur: object = doc
    for part in path:
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _audit_schemas(repo_root: Path, manifest_files: dict[str, dict]) -> dict:
    """Read-only hash and 1:1 runtime enum parity audit across schemas/*.json when present."""
    schemas_dir = repo_root / "schemas"
    if not schemas_dir.exists() and not schemas_dir.is_symlink():
        return {"status": "not_present_in_root"}
    _require_safe_dir(schemas_dir, repo_root, "schemas")

    parsed_schemas: dict[str, dict] = {}
    for name in SCHEMA_FILENAMES:
        schema_path = _require_safe_file(schemas_dir / name, repo_root, f"schemas/{name}")
        data, raw = read_json(schema_path)
        manifest_files[f"schemas/{name}"] = {"sha256": sha256(raw), "size_bytes": len(raw)}
        parsed_schemas[name] = data

    enum_mismatches: list[dict] = []
    for schema_name, path_tuple, expected_values in _SCHEMA_ENUM_EXPECTATIONS:
        field_path = ".".join(path_tuple)
        expected_set = set(expected_values)
        raw_enum = _resolve_schema_path(parsed_schemas[schema_name], path_tuple)
        if not isinstance(raw_enum, list) or not all(isinstance(item, str) for item in raw_enum):
            enum_mismatches.append({
                "schema": schema_name,
                "field": field_path,
                "missing_in_schema": sorted(expected_set),
                "extra_in_schema": [],
                "error": "missing_or_invalid_enum_list",
            })
            continue
        actual_set = set(raw_enum)
        if actual_set != expected_set or len(raw_enum) != len(actual_set):
            entry = {
                "schema": schema_name,
                "field": field_path,
                "missing_in_schema": sorted(expected_set - actual_set),
                "extra_in_schema": sorted(actual_set - expected_set),
            }
            if len(raw_enum) != len(actual_set):
                entry["error"] = "duplicate_enum_values"
            enum_mismatches.append(entry)

    enum_mismatches.sort(key=lambda item: (item["schema"], item["field"]))
    return {
        "status": "audited",
        "schema_count": len(SCHEMA_FILENAMES),
        "schemas_checked": list(SCHEMA_FILENAMES),
        "enum_surfaces_checked": len(_SCHEMA_ENUM_EXPECTATIONS),
        "enum_mismatches": enum_mismatches,
        "clean": len(enum_mismatches) == 0,
    }


def _collect_inventory_ref_entries(
    obj: object,
    prefix: str,
    out: list[tuple[str, str, object, str]],
) -> None:
    if isinstance(obj, dict):
        for key in sorted(obj):
            if key in _EXTERNAL_UPSTREAM_REF_CONTAINERS:
                continue
            val = obj[key]
            field_path = f"{prefix}.{key}" if prefix else key
            if key in SOURCE_INVENTORY_REF_KEYS:
                out.append((key, field_path, val, "str"))
            elif key in SOURCE_INVENTORY_LIST_REF_KEYS:
                out.append((key, field_path, val, "list_or_str"))
            elif key in SOURCE_INVENTORY_STR_OR_OBJECT_REF_KEYS and not isinstance(val, dict):
                out.append((key, field_path, val, "str"))
            _collect_inventory_ref_entries(val, field_path, out)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _collect_inventory_ref_entries(item, f"{prefix}[{idx}]", out)


def _audit_json_internal_refs(
    repo_root: Path,
    records: list[tuple[str, dict]],
    *,
    label: str = "Source inventory",
) -> dict:
    """Audit tracked internal relative path references (str and list[str]) with #fragment/::symbol stripping."""
    resolved_root = repo_root.resolve()
    checked_refs = 0
    missing_refs: list[dict] = []
    symlink_cache: dict[Path, bool] = {}
    file_check_cache: dict[str, bool] = {}

    for inv_rel, data in sorted(records, key=lambda item: item[0]):
        entries: list[tuple[str, str, object, str]] = []
        _collect_inventory_ref_entries(data, "", entries)
        for key, field_path, val, mode in entries:
            if val is None:
                continue
            if mode == "list_or_str" and isinstance(val, list):
                items = [(f"{field_path}[{idx}]", elem) for idx, elem in enumerate(val)]
            else:
                items = [(field_path, val)]
            for item_field_path, item_val in items:
                if not isinstance(item_val, str):
                    raise InputError(f"{label} {inv_rel} field {item_field_path} must be a string path")
                raw_ref = item_val.strip()
                if not raw_ref:
                    raise InputError(f"{label} {inv_rel} field {item_field_path} must not be empty")
                lower_ref = raw_ref.lower()
                if lower_ref.startswith(("http://", "https://")):
                    continue
                stripped_ref = raw_ref.split("#", 1)[0].split("::", 1)[0].strip()
                if not stripped_ref:
                    raise InputError(f"{label} {inv_rel} field {item_field_path} must not be empty")
                raw_obj = Path(raw_ref)
                rel_obj = Path(stripped_ref)
                if raw_obj.is_absolute() or ".." in raw_obj.parts or rel_obj.is_absolute() or ".." in rel_obj.parts:
                    raise InputError(f"{label} {inv_rel} ref escapes repo root: {raw_ref}")
                if rel_obj.parts and rel_obj.parts[0] == "artifacts":
                    continue
                rel_posix = rel_obj.as_posix()
                if rel_posix in file_check_cache:
                    is_regular_file = file_check_cache[rel_posix]
                else:
                    if _has_symlink_component(repo_root, rel_obj, symlink_cache):
                        raise InputError(f"{label} {inv_rel} ref must not be a symlink: {rel_posix}")
                    target = repo_root / rel_obj
                    try:
                        target.resolve().relative_to(resolved_root)
                    except ValueError as exc:
                        raise InputError(
                            f"{label} {inv_rel} ref escapes audited root: {rel_posix}"
                        ) from exc
                    is_regular_file = target.is_file()
                    file_check_cache[rel_posix] = is_regular_file
                checked_refs += 1
                if not is_regular_file:
                    missing_refs.append({
                        "inventory": inv_rel,
                        "key": key,
                        "field_path": item_field_path,
                        "path": rel_posix,
                    })

    missing_refs.sort(key=lambda item: (item["inventory"], item["field_path"], item["path"]))
    return {
        "status": "audited",
        "checked_refs": checked_refs,
        "missing_refs": missing_refs,
        "clean": len(missing_refs) == 0,
    }


def _audit_source_inventory_refs(
    repo_root: Path,
    inv_records: list[tuple[str, dict]],
) -> dict:
    """Audit internal relative path references declared across config/source_inventories/*.json."""
    return _audit_json_internal_refs(repo_root, inv_records, label="Source inventory")


def _audit_non_redistribution(repo_root: Path) -> dict:
    """Scan top-level regular files and all non-skipped directories for forbidden extensions."""
    scanned_files = 0
    forbidden_files: list[str] = []

    for entry in sorted(repo_root.iterdir(), key=lambda p: p.name):
        if entry.is_symlink():
            continue
        if entry.is_file():
            scanned_files += 1
            if entry.suffix.lower() in FORBIDDEN_REDISTRIBUTION_EXTENSIONS:
                forbidden_files.append(entry.name)
            continue
        if not entry.is_dir():
            continue
        if entry.name in _SKIP_WALK_DIRS or entry.name.endswith(".egg-info"):
            continue
        for dirpath, dirnames, filenames in os.walk(entry, topdown=True, followlinks=False):
            dir_obj = Path(dirpath)
            dirnames[:] = sorted(
                d
                for d in dirnames
                if d not in _SKIP_WALK_DIRS
                and not d.endswith(".egg-info")
                and not (dir_obj / d).is_symlink()
            )
            for fname in sorted(filenames):
                fpath = dir_obj / fname
                if fpath.is_symlink() or not fpath.is_file():
                    continue
                scanned_files += 1
                if fpath.suffix.lower() in FORBIDDEN_REDISTRIBUTION_EXTENSIONS:
                    forbidden_files.append(fpath.relative_to(repo_root).as_posix())

    forbidden_files.sort()
    return {
        "status": "audited",
        "scanned_files": scanned_files,
        "forbidden_extensions": sorted(FORBIDDEN_REDISTRIBUTION_EXTENSIONS),
        "forbidden_files": forbidden_files,
        "clean": len(forbidden_files) == 0,
    }


def _clean_heading_for_slug(raw_heading: str) -> str:
    """Strip Markdown links, inline HTML, and emphasis while preserving literal underscores."""
    heading = re.sub(r"\[([^\]]+)\]\((?:[^()\n]|\([^()\n]*\))+\)", r"\1", raw_heading)
    parts: list[str] = []
    pos = 0
    for code_match in _INLINE_CODE_RE.finditer(heading):
        plain = heading[pos:code_match.start()]
        plain = re.sub(r"</?[A-Za-z][^>]*>", "", plain)
        plain = plain.replace("*", "")
        plain = re.sub(r"(?<!\w)_+|_+(?!\w)", "", plain)
        parts.append(plain)
        parts.append(code_match.group(0)[1:-1])
        pos = code_match.end()
    tail = heading[pos:]
    tail = re.sub(r"</?[A-Za-z][^>]*>", "", tail)
    tail = tail.replace("*", "")
    tail = re.sub(r"(?<!\w)_+|_+(?!\w)", "", tail)
    parts.append(tail)
    return "".join(parts).strip().lower()


def _extract_markdown_heading_slugs(text: str) -> set[str]:
    """Compute GitHub-compatible heading anchor slugs for all ATX headings outside code fences."""
    stripped = _strip_fenced_code_blocks(text)
    seen: dict[str, int] = {}
    slugs: set[str] = set()
    for match in _MD_HEADING_RE.finditer(stripped):
        heading = _clean_heading_for_slug(match.group(2))
        base = re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", heading))
        if not base:
            continue
        slug = base
        if slug in slugs:
            suffix = seen.get(base, 0) + 1
            while f"{base}-{suffix}" in slugs:
                suffix += 1
            seen[base] = suffix
            slug = f"{base}-{suffix}"
        else:
            seen.setdefault(base, 0)
        slugs.add(slug)
    return slugs


def _parse_md_link_target(raw_target: str) -> tuple[str, str | None]:
    target = raw_target.strip()
    if target.startswith("<") and ">" in target:
        target = target[1:target.index(">")].strip()
    else:
        title_match = re.match(r'^(\S+?)\s+(?:"[^"]*"|\'[^\']*\')\s*$', target)
        if title_match:
            target = title_match.group(1)
    if "#" in target:
        path_part, anchor = target.split("#", 1)
        return path_part.strip(), anchor.strip()
    return target.strip(), None


def _audit_markdown_links(repo_root: Path) -> dict:
    """Read-only verification of relative Markdown links and #anchor slugs across root, docs/, and config/program/."""
    resolved_root = repo_root.resolve()
    doc_candidates: dict[str, Path] = {}

    for p in sorted(repo_root.glob("*.md"), key=lambda item: item.name):
        if p.is_file() or p.is_symlink():
            doc_candidates[p.name] = p

    docs_dir = repo_root / "docs"
    if docs_dir.exists() or docs_dir.is_symlink():
        _require_safe_dir(docs_dir, repo_root, "docs")
        for p in sorted(docs_dir.glob("*.md"), key=lambda item: item.name):
            if p.is_file() or p.is_symlink():
                doc_candidates[f"docs/{p.name}"] = p

    prog_dir = repo_root / "config" / "program"
    if prog_dir.exists() or prog_dir.is_symlink():
        _require_safe_dir(prog_dir, repo_root, "config/program")
        for p in sorted(prog_dir.glob("*.md"), key=lambda item: item.name):
            if p.is_file() or p.is_symlink():
                doc_candidates[f"config/program/{p.name}"] = p

    doc_texts: dict[str, str] = {}
    doc_slugs: dict[str, set[str]] = {}
    for doc_rel in sorted(doc_candidates):
        doc_path = _require_safe_file(doc_candidates[doc_rel], repo_root, doc_rel)
        with doc_path.open("rb") as fh:
            raw = fh.read(MAX_MARKDOWN_BYTES + 1)
        if len(raw) > MAX_MARKDOWN_BYTES:
            raise InputError(f"{doc_rel} exceeds bounded audit limit")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise InputError(f"{doc_rel} must be valid UTF-8") from exc
        doc_texts[doc_rel] = text
        doc_slugs[doc_rel] = _extract_markdown_heading_slugs(text)

    checked_docs = len(doc_texts)
    checked_links = 0
    checked_anchors = 0
    broken_links: list[dict] = []
    symlink_cache: dict[Path, bool] = {}
    target_status_cache: dict[str, tuple[str, Path | None, bool]] = {}

    def _target_slugs(target_path: Path, target_rel: str) -> set[str]:
        if target_rel in doc_slugs:
            return doc_slugs[target_rel]
        with target_path.open("rb") as fh:
            raw_t = fh.read(MAX_MARKDOWN_BYTES + 1)
        if len(raw_t) > MAX_MARKDOWN_BYTES:
            raise InputError(f"{target_rel} exceeds bounded audit limit")
        try:
            txt_t = raw_t.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise InputError(f"{target_rel} must be valid UTF-8") from exc
        slugs_t = _extract_markdown_heading_slugs(txt_t)
        doc_slugs[target_rel] = slugs_t
        return slugs_t

    def _resolve_target_status(norm_rel: str) -> tuple[str, Path | None, bool]:
        if norm_rel in target_status_cache:
            return target_status_cache[norm_rel]
        rel_obj = Path(norm_rel)
        if norm_rel != "." and _has_symlink_component(repo_root, rel_obj, symlink_cache):
            result = ("symlink_target", None, False)
            target_status_cache[norm_rel] = result
            return result
        candidate = repo_root if norm_rel == "." else repo_root / rel_obj
        try:
            candidate.resolve().relative_to(resolved_root)
        except ValueError:
            result = ("escapes_repo_root", None, False)
            target_status_cache[norm_rel] = result
            return result
        if not candidate.exists():
            result = ("missing_target", None, False)
            target_status_cache[norm_rel] = result
            return result
        is_md_file = candidate.is_file() and candidate.suffix.lower() == ".md"
        result = ("ok", candidate, is_md_file)
        target_status_cache[norm_rel] = result
        return result

    for doc_rel in sorted(doc_texts):
        text = doc_texts[doc_rel]
        stripped = _INLINE_CODE_RE.sub("", _strip_fenced_code_blocks(text))
        doc_rel_dir = Path(doc_rel).parent

        for match in _ANY_MD_LINK_RE.finditer(stripped):
            raw_link = match.group(1).strip()
            if not raw_link:
                continue
            lower_raw = raw_link.lower()
            if lower_raw.startswith(("http://", "https://", "mailto:", "file://")):
                continue
            target, anchor = _parse_md_link_target(raw_link)
            if not target and anchor is not None:
                if not anchor:
                    continue
                checked_links += 1
                checked_anchors += 1
                if anchor.lower() not in doc_slugs[doc_rel]:
                    broken_links.append({
                        "doc": doc_rel,
                        "target": f"#{anchor}",
                        "reason": "missing_anchor",
                    })
                continue
            if not target:
                continue
            lower_target = target.lower()
            if lower_target.startswith(("http://", "https://", "mailto:", "file://")):
                continue

            if Path(target).is_absolute():
                checked_links += 1
                broken_links.append({
                    "doc": doc_rel,
                    "target": Path(target).name or "<absolute>",
                    "reason": "absolute_path",
                })
                continue

            norm_rel = os.path.normpath((doc_rel_dir / target).as_posix())
            target_parts = Path(target).parts
            has_traversal_after_artifacts = (
                "artifacts" in target_parts
                and ".." in target_parts[target_parts.index("artifacts") + 1 :]
            )
            if (norm_rel == "artifacts" or norm_rel.startswith("artifacts/")) and not has_traversal_after_artifacts:
                continue

            checked_links += 1
            if norm_rel == ".." or norm_rel.startswith("../"):
                broken_links.append({
                    "doc": doc_rel,
                    "target": target,
                    "reason": "escapes_repo_root",
                })
                continue

            status, candidate, is_md_file = _resolve_target_status(norm_rel)
            if status != "ok":
                broken_links.append({
                    "doc": doc_rel,
                    "target": target,
                    "reason": status,
                })
                continue

            if anchor and is_md_file and candidate is not None:
                checked_anchors += 1
                target_slugs = _target_slugs(candidate, norm_rel)
                if anchor.lower() not in target_slugs:
                    broken_links.append({
                        "doc": doc_rel,
                        "target": f"{target}#{anchor}",
                        "reason": "missing_anchor",
                    })

    broken_links.sort(key=lambda item: (item["doc"], item["target"], item["reason"]))
    return {
        "status": "audited",
        "checked_docs": checked_docs,
        "checked_links": checked_links,
        "checked_anchors": checked_anchors,
        "broken_links": broken_links,
        "clean": len(broken_links) == 0,
    }


def _audit_cli_readme_parity(repo_root: Path) -> dict:
    """Read-only parity check between live CLI commands and README.md Command reference."""
    readme_path = repo_root / "README.md"
    if not readme_path.exists() and not readme_path.is_symlink():
        return {"status": "not_present_in_root"}
    _require_safe_file(readme_path, repo_root, "README.md")
    with readme_path.open("rb") as fh:
        raw = fh.read(MAX_MARKDOWN_BYTES + 1)
    if len(raw) > MAX_MARKDOWN_BYTES:
        raise InputError("README.md exceeds bounded audit limit")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InputError("README.md must be valid UTF-8") from exc

    # Lazy import prevents circular import with cli.py top-level import of audit_inventory.
    from .cli import main as cli_main

    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            cli_main(["--help"])
    except SystemExit:
        pass
    match = _CLI_HELP_CMDS_RE.search(buf.getvalue())
    if match is None:
        raise InputError("Could not extract CLI command list from --help")
    cli_commands = sorted(set(match.group(1).split(",")))

    start_heading = "### Command reference"
    end_heading = "### Source audits and intake notes"
    start_idx = text.find(start_heading)
    end_idx = text.find(end_heading)
    if start_idx == -1 or end_idx == -1 or end_idx <= start_idx:
        return {
            "status": "audited",
            "clean": False,
            "error": "missing_command_reference_section",
            "cli_command_count": len(cli_commands),
            "readme_command_count": 0,
            "missing_from_readme": cli_commands,
            "extra_in_readme": [],
        }

    reference = text[start_idx:end_idx]
    documented = sorted(set(_README_CMD_ROW_RE.findall(reference)))
    documented_set = set(documented)
    cli_set = set(cli_commands)

    missing_from_readme = sorted(
        cmd for cmd in cli_set if cmd not in documented_set or f"| `{cmd}` |" not in reference
    )
    extra_in_readme = sorted(documented_set - cli_set)

    return {
        "status": "audited",
        "cli_command_count": len(cli_set),
        "readme_command_count": len(documented_set),
        "missing_from_readme": missing_from_readme,
        "extra_in_readme": extra_in_readme,
        "clean": not missing_from_readme and not extra_in_readme,
    }


def audit_inventory(root: Path, output: Path) -> dict:
    """Audit all tracked observation cards, source inventories, evidence.json, and EVIDENCE.md."""
    repo_root = Path(root)
    if repo_root.is_symlink() or not repo_root.is_dir():
        raise InputError(f"Repository root must be a non-symlink directory: {repo_root}")

    obs_dir = _require_safe_dir(repo_root / "config" / "observations", repo_root, "config/observations")
    inv_dir = _require_safe_dir(repo_root / "config" / "source_inventories", repo_root, "config/source_inventories")
    perf_dir = _require_safe_dir(
        repo_root / "config" / "perfusion_observations", repo_root, "config/perfusion_observations"
    )
    ev_json_path = _require_safe_file(repo_root / "config" / "evidence.json", repo_root, "config/evidence.json")
    ev_md_path = _require_safe_file(repo_root / "EVIDENCE.md", repo_root, "EVIDENCE.md")

    manifest_files: dict[str, dict] = {}

    # 1. Validate every tracked observation card under config/observations/*.json
    obs_rows: list[dict] = []
    obs_paths = sorted(p for p in obs_dir.iterdir() if p.suffix == ".json")
    if not obs_paths:
        raise InputError("config/observations contains no JSON datasets")
    total_obs = 0
    total_pairs = 0
    total_cov = 0
    total_non_null_units = 0
    all_species: dict[str, int] = {}
    all_source_kinds: dict[str, int] = {}
    all_corpus_dois: set[str] = set()
    all_corpus_pmcids: set[str] = set()

    for p in obs_paths:
        _require_safe_file(p, repo_root, f"observation dataset {p.name}")
        data, raw = read_json(p)
        validated = validate_dataset(data)
        _collect_identifiers(data, all_corpus_dois, all_corpus_pmcids)
        rel = f"config/observations/{p.name}"
        digest = sha256(raw)
        manifest_files[rel] = {"sha256": digest, "size_bytes": len(raw)}

        obs_list = validated["observations"]
        n_obs = len(obs_list)
        n_pairs = len(data.get("measurement_pairs", []))
        n_cov = len(data.get("cohort_coverage", []))
        n_units = sum(
            1 for rec in obs_list
            if isinstance(rec.get("independent_unit"), dict) and rec["independent_unit"].get("id") is not None
        )
        species_set = sorted({rec["species"] for rec in obs_list})
        for rec in obs_list:
            sp = rec["species"]
            all_species[sp] = all_species.get(sp, 0) + 1
        src_kind = data["source_revision"]["source_kind"]
        rev_status = data["source_revision"]["review_status"]
        all_source_kinds[src_kind] = all_source_kinds.get(src_kind, 0) + 1

        total_obs += n_obs
        total_pairs += n_pairs
        total_cov += n_cov
        total_non_null_units += n_units

        obs_rows.append({
            "file": p.name,
            "dataset_id": data["dataset_id"],
            "source_kind": src_kind,
            "review_status": rev_status,
            "observation_count": n_obs,
            "measurement_pair_count": n_pairs,
            "cohort_coverage_count": n_cov,
            "non_null_unit_id_count": n_units,
            "species": ",".join(species_set),
            "sha256": digest,
        })

    # 2. Audit every tracked source inventory under config/source_inventories/*.json (+ CSV sidecars)
    inv_rows: list[dict] = []
    inv_records: list[tuple[str, dict]] = []
    inv_json_paths = sorted(p for p in inv_dir.iterdir() if p.suffix == ".json")
    inv_csv_paths = sorted(p for p in inv_dir.iterdir() if p.suffix == ".csv")
    if not inv_json_paths:
        raise InputError("config/source_inventories contains no JSON manifests")

    explicit_candidate_count = 0
    legacy_cycle_count = 0
    unique_dois: set[str] = set()
    unique_pmcids: set[str] = set()

    for p in inv_json_paths:
        _require_safe_file(p, repo_root, f"source inventory {p.name}")
        data, raw = read_json(p)
        rel = f"config/source_inventories/{p.name}"
        digest = sha256(raw)
        manifest_files[rel] = {"sha256": digest, "size_bytes": len(raw)}
        inv_records.append((rel, data))

        hr = data.get("human_review")
        rs = data.get("review_status")
        promo = data.get("evidence_md_promoted")
        if promo is True or data.get("promoted") is True:
            raise InputError(f"Candidate source inventory falsely asserts promotion: {p.name}")
        if hr is True or (isinstance(hr, str) and hr.strip().lower() in _FORBIDDEN_APPROVAL_STATES):
            raise InputError(f"Candidate source inventory falsely asserts human_review approval: {p.name}")
        if isinstance(rs, str) and rs.strip().lower() in _FORBIDDEN_APPROVAL_STATES:
            raise InputError(f"Candidate source inventory falsely asserts review_status approval: {p.name}")

        if rs is not None or hr is not None:
            classification = "explicit_candidate_pending"
            explicit_candidate_count += 1
        else:
            classification = "legacy_cycle_manifest"
            legacy_cycle_count += 1

        row_dois: set[str] = set()
        row_pmcids: set[str] = set()
        _collect_identifiers(data, row_dois, row_pmcids)
        unique_dois |= row_dois
        unique_pmcids |= row_pmcids
        all_corpus_dois |= row_dois
        all_corpus_pmcids |= row_pmcids

        inv_rows.append({
            "file": p.name,
            "review_classification": classification,
            "review_status": "" if rs is None else str(rs),
            "human_review": "" if hr is None else str(hr),
            "doi_count": len(row_dois),
            "pmcid_count": len(row_pmcids),
            "sha256": digest,
        })

    for p in inv_csv_paths:
        _require_safe_file(p, repo_root, f"source inventory CSV {p.name}")
        raw = p.read_bytes()
        manifest_files[f"config/source_inventories/{p.name}"] = {
            "sha256": sha256(raw), "size_bytes": len(raw),
        }

    # 3. Audit tracked perfusion observation manifests (+ CSV sidecars)
    perf_records: list[tuple[str, dict]] = []
    perf_json_paths = sorted(p for p in perf_dir.iterdir() if p.suffix == ".json")
    perf_csv_paths = sorted(p for p in perf_dir.iterdir() if p.suffix == ".csv")
    for p in perf_json_paths:
        _require_safe_file(p, repo_root, f"perfusion observation manifest {p.name}")
        perf_data, raw = read_json(p)
        _collect_identifiers(perf_data, all_corpus_dois, all_corpus_pmcids)
        perf_rel = f"config/perfusion_observations/{p.name}"
        manifest_files[perf_rel] = {
            "sha256": sha256(raw), "size_bytes": len(raw),
        }
        perf_records.append((perf_rel, perf_data))
    for p in perf_csv_paths:
        _require_safe_file(p, repo_root, f"perfusion observation CSV {p.name}")
        raw = p.read_bytes()
        manifest_files[f"config/perfusion_observations/{p.name}"] = {
            "sha256": sha256(raw), "size_bytes": len(raw),
        }

    # 4. Validate config/evidence.json
    ev_data, ev_raw = read_json(ev_json_path)
    ev_validated = validate_ledger(ev_data)
    manifest_files["config/evidence.json"] = {"sha256": sha256(ev_raw), "size_bytes": len(ev_raw)}
    human_transitions = [
        t for t in ev_validated.get("transitions", [])
        if t.get("species") == "human"
    ]
    all_human_transitions_unreported = bool(human_transitions) and all(
        t.get("continuity_state") == "not_reported" for t in human_transitions
    )

    # 5. Read-only structural Markdown table hygiene check on EVIDENCE.md
    with ev_md_path.open("rb") as fh:
        ev_md_raw = fh.read(MAX_MARKDOWN_BYTES + 1)
    if len(ev_md_raw) > MAX_MARKDOWN_BYTES:
        raise InputError("EVIDENCE.md exceeds bounded audit limit")
    try:
        ev_md_text = ev_md_raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InputError("EVIDENCE.md must be valid UTF-8") from exc
    manifest_files["EVIDENCE.md"] = {"sha256": sha256(ev_md_raw), "size_bytes": len(ev_md_raw)}
    ev_md_hygiene = _audit_evidence_md_table(ev_md_text)

    # 6. Optional read-only governance checks (v5: DOCUMENT_MAP.md + tracked roadmap.json pins & DAG + schemas + internal refs + non-redistribution + markdown/anchors + CLI parity)
    doc_map_audit = _audit_document_map(repo_root, manifest_files)
    roadmap_audit, roadmap_structure_audit = _audit_roadmap_tracked_pins(repo_root, manifest_files)
    schemas_audit = _audit_schemas(repo_root, manifest_files)
    source_inventory_refs_audit = _audit_source_inventory_refs(repo_root, inv_records)
    perfusion_observation_refs_audit = _audit_json_internal_refs(
        repo_root, perf_records, label="Perfusion observation manifest"
    )
    non_redistribution_audit = _audit_non_redistribution(repo_root)
    markdown_links_audit = _audit_markdown_links(repo_root)
    cli_readme_parity_audit = _audit_cli_readme_parity(repo_root)

    manifest_obj = {
        "schema_version": 1,
        "audited_file_count": len(manifest_files),
        "files": {k: manifest_files[k] for k in sorted(manifest_files)},
    }
    manifest_raw = json_bytes(manifest_obj)

    report = {
        "schema_version": 1,
        "result_kind": RESULT_KIND,
        "scientific_review": "not_established_by_this_tool",
        "biological_validation_claim": False,
        "evidence_md_modified": False,
        "artifacts_directory_consulted": False,
        "counts": {
            "audited_tracked_files": len(manifest_files),
            "observation_cards_valid": len(obs_rows),
            "total_observations": total_obs,
            "total_measurement_pairs": total_pairs,
            "total_cohort_coverage_records": total_cov,
            "total_non_null_independent_unit_ids": total_non_null_units,
            "source_inventory_jsons": len(inv_rows),
            "source_inventory_csvs": len(inv_csv_paths),
            "source_inventories_explicit_candidate": explicit_candidate_count,
            "source_inventories_legacy_cycle": legacy_cycle_count,
            "unique_dois_indexed_in_inventories": len(unique_dois),
            "unique_pmcids_indexed_in_inventories": len(unique_pmcids),
            "unique_dois_across_all_tracked_evidence": len(all_corpus_dois),
            "unique_pmcids_across_all_tracked_evidence": len(all_corpus_pmcids),
            "perfusion_observation_jsons": len(perf_json_paths),
            "perfusion_observation_csvs": len(perf_csv_paths),
            "evidence_json_sources": len(ev_validated.get("sources", [])),
            "evidence_json_claims": len(ev_validated.get("claims", [])),
            "evidence_json_human_transitions": len(human_transitions),
        },
        "species_observation_counts": dict(sorted(all_species.items())),
        "observation_source_kind_counts": dict(sorted(all_source_kinds.items())),
        "evidence_ledger_summary": {
            "reviewed_on": ev_validated.get("reviewed_on"),
            "all_human_transitions_not_reported": all_human_transitions_unreported,
            "evidence_md_table_hygiene": ev_md_hygiene,
        },
        "governance_checks": {
            "document_map": doc_map_audit,
            "roadmap_tracked_pins": roadmap_audit,
            "roadmap_structure": roadmap_structure_audit,
            "schemas": schemas_audit,
            "source_inventory_refs": source_inventory_refs_audit,
            "perfusion_observation_refs": perfusion_observation_refs_audit,
            "non_redistribution": non_redistribution_audit,
            "markdown_links": markdown_links_audit,
            "cli_readme_parity": cli_readme_parity_audit,
        },
        "limits": [
            "Read-only structural and schema audit of tracked repository evidence files only; untracked artifacts/ are never consulted.",
            "All tracked observation cards and source inventories remain candidate records awaiting independent human scientific review unless explicitly marked otherwise.",
            "Passing schema validation and inventory checks establishes file and format integrity only — never source transcription accuracy, reuse rights, clinical readiness, or biological gate movement.",
            "EVIDENCE.md is never modified by this command; detected structural formatting defects are reported for human-reviewed remediation.",
        ],
    }

    lines = [
        "# Tracked Evidence & Candidate-Inventory Audit Rollup (90-Day Audit Readiness)",
        "",
        "Read-only deterministic audit of tracked repository evidence files. "
        "`scientific_review: not_established_by_this_tool`; `evidence_md_modified: false`; "
        "`artifacts_directory_consulted: false`.",
        "",
        "## Corpus summary",
        "",
        f"- **Tracked files audited:** `{report['counts']['audited_tracked_files']}`",
        f"- **Observation cards (`config/observations/*.json`):** `{report['counts']['observation_cards_valid']}` valid "
        f"(`{total_obs}` observations, `{total_pairs}` measurement pairs, `{total_cov}` cohort-coverage records, "
        f"`{total_non_null_units}` observations with non-null `independent_unit.id`)",
        f"- **Source inventories (`config/source_inventories/`):** `{len(inv_rows)}` JSON manifests "
        f"(`{explicit_candidate_count}` explicit candidate/pending, `{legacy_cycle_count}` legacy cycle manifests; "
        f"zero falsely promoted) + `{len(inv_csv_paths)}` CSV tables; "
        f"`{len(unique_dois)}` unique DOIs and `{len(unique_pmcids)}` unique PMCIDs indexed",
        f"- **Perfusion observation files (`config/perfusion_observations/`):** `{len(perf_json_paths)}` JSON manifests + `{len(perf_csv_paths)}` CSV tables",
        f"- **Reviewed machine ledger (`config/evidence.json`):** `reviewed_on = {ev_validated.get('reviewed_on')}`, "
        f"`{len(ev_validated.get('sources', []))}` sources, `{len(ev_validated.get('claims', []))}` claims, "
        f"`{len(human_transitions)}` human transition edges (`all_not_reported = {all_human_transitions_unreported}`)",
        "",
        "## Read-only `EVIDENCE.md` Markdown table hygiene",
        "",
        f"- **Primary table span:** lines `{ev_md_hygiene['primary_table_start_line']}`–`{ev_md_hygiene['primary_table_end_line']}` "
        f"(of `{ev_md_hygiene['total_lines']}` total lines)",
        f"- **Orphaned pipe-delimited rows outside main table:** `{ev_md_hygiene['orphaned_pipe_row_count']}`",
    ]
    for orphan in ev_md_hygiene["orphaned_pipe_rows"]:
        lines.append(f"  - Line `{orphan['line']}`: `{orphan['snippet']}`")
    lines.extend(["", "## Governance & tracked-pin checks", ""])
    if doc_map_audit.get("status") == "audited":
        lines.append(
            f"- **`DOCUMENT_MAP.md` coverage:** `clean = {doc_map_audit['clean']}` "
            f"(`{doc_map_audit['root_markdown_count']}` root docs, `{doc_map_audit['linked_count']}` links, "
            f"`{len(doc_map_audit['missing_from_map'])}` missing, "
            f"`{len(doc_map_audit['duplicate_links'])}` duplicate, "
            f"`{len(doc_map_audit['broken_links'])}` broken)"
        )
    else:
        lines.append("- **`DOCUMENT_MAP.md` coverage:** `not_present_in_root`")
    if roadmap_audit.get("status") == "audited":
        lines.append(
            f"- **`config/program/roadmap.json` tracked pins:** "
            f"`{roadmap_audit['tracked_pins_matched']}/{roadmap_audit['tracked_pins_checked']}` matched "
            f"(`all_tracked_match = {roadmap_audit['all_tracked_match']}`, "
            f"`{roadmap_audit['untracked_artifact_pins_skipped']}` untracked `artifacts/` pins skipped); "
            f"biological/clinical gates checked `{roadmap_audit['biological_clinical_gates_checked']}` "
            f"(`biological_gates_advanced = {roadmap_audit['biological_gates_advanced']}`)"
        )
    else:
        lines.append("- **`config/program/roadmap.json` tracked pins:** `not_present_in_root`")
    if roadmap_structure_audit.get("status") == "audited":
        date_summary = (
            f", `assessment_date ({roadmap_structure_audit['assessment_date']}) >= "
            f"max(decision_log.date) ({roadmap_structure_audit['max_decision_log_date']}) = "
            f"{roadmap_structure_audit['assessment_date_gte_max_decision_date']}`"
            if roadmap_structure_audit.get("max_decision_log_date") is not None
            else ""
        )
        lines.append(
            f"- **`config/program/roadmap.json` structural/DAG check:** `clean = {roadmap_structure_audit['clean']}` "
            f"(`{roadmap_structure_audit['unique_ids_checked']}` unique IDs, "
            f"`{roadmap_structure_audit['tasks_checked']}` tasks, "
            f"`dag_acyclic = {roadmap_structure_audit['dag_acyclic']}`"
            f"{date_summary}, "
            f"`{len(roadmap_structure_audit['errors'])}` errors)"
        )
    else:
        lines.append("- **`config/program/roadmap.json` structural/DAG check:** `not_present_in_root`")
    if schemas_audit.get("status") == "audited":
        lines.append(
            f"- **`schemas/*.json` enum parity:** `clean = {schemas_audit['clean']}` "
            f"(`{schemas_audit['schema_count']}` schemas, "
            f"`{schemas_audit['enum_surfaces_checked']}` enum surfaces checked, "
            f"`{len(schemas_audit['enum_mismatches'])}` mismatches)"
        )
    else:
        lines.append("- **`schemas/*.json` enum parity:** `not_present_in_root`")
    lines.append(
        f"- **Source inventory internal refs:** `clean = {source_inventory_refs_audit['clean']}` "
        f"(`{source_inventory_refs_audit['checked_refs']}` refs checked, "
        f"`{len(source_inventory_refs_audit['missing_refs'])}` missing)"
    )
    lines.append(
        f"- **Perfusion observation internal refs:** `clean = {perfusion_observation_refs_audit['clean']}` "
        f"(`{perfusion_observation_refs_audit['checked_refs']}` refs checked, "
        f"`{len(perfusion_observation_refs_audit['missing_refs'])}` missing)"
    )
    lines.append(
        f"- **Non-redistribution scan (all non-skipped repo directories):** `clean = {non_redistribution_audit['clean']}` "
        f"(`{non_redistribution_audit['scanned_files']}` files scanned, "
        f"`{len(non_redistribution_audit['forbidden_files'])}` forbidden)"
    )
    lines.append(
        f"- **Markdown relative links & `#anchor` slugs (root + `docs/*.md` + `config/program/*.md`):** "
        f"`clean = {markdown_links_audit['clean']}` "
        f"(`{markdown_links_audit['checked_docs']}` docs, "
        f"`{markdown_links_audit['checked_links']}` links checked, "
        f"`{markdown_links_audit['checked_anchors']}` anchors checked, "
        f"`{len(markdown_links_audit['broken_links'])}` broken)"
    )
    if cli_readme_parity_audit.get("status") == "audited":
        lines.append(
            f"- **CLI / `README.md` command parity:** `clean = {cli_readme_parity_audit['clean']}` "
            f"(`{cli_readme_parity_audit['cli_command_count']}` CLI commands, "
            f"`{cli_readme_parity_audit['readme_command_count']}` documented, "
            f"`{len(cli_readme_parity_audit['missing_from_readme'])}` missing, "
            f"`{len(cli_readme_parity_audit['extra_in_readme'])}` extra)"
        )
    else:
        lines.append("- **CLI / `README.md` command parity:** `not_present_in_root`")
    lines.extend([
        f"- **Cross-surface identifiers (observations + inventories + perfusion):** "
        f"`{len(all_corpus_dois)}` unique DOIs, `{len(all_corpus_pmcids)}` unique PMCIDs",
        "",
        "## Observation cards by species",
        "",
        "| Species | Observations |",
        "| --- | ---: |",
    ])
    for sp, cnt in sorted(all_species.items()):
        lines.append(f"| `{sp}` | {cnt} |")
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in report["limits"])

    files = {
        "inventory_audit_manifest.json": manifest_raw,
        "observation_cards_summary.csv": csv_bytes(list(OBS_COLUMNS), obs_rows),
        "source_inventories_summary.csv": csv_bytes(list(INV_COLUMNS), inv_rows),
        "inventory_audit_report.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    return publish_bundle(
        output,
        kind=RESULT_KIND,
        input_raw=manifest_raw,
        files=files,
        metadata={
            "scientific_review": "not_established_by_this_tool",
            "biological_validation_claim": False,
            "evidence_md_modified": False,
            "n_observation_cards": len(obs_rows),
            "n_source_inventories": len(inv_rows),
            "n_evidence_md_orphaned_rows": ev_md_hygiene["orphaned_pipe_row_count"],
        },
    )
