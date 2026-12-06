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

_DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>)\]]+")
_PMCID_RE = re.compile(r"\bPMC\d{5,}\b")
_MD_LINK_RE = re.compile(r"\]\(([^)#\s]+\.md)\)")
_FORBIDDEN_APPROVAL_STATES = {"approved", "accepted", "complete", "promoted", "verified"}
_ALLOWED_BIO_CLINICAL_GATE_STATES = {"not_established", "unassessed"}
_DOCMAP_UNLISTED = {"README.md", "DOCUMENT_MAP.md"}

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
        for m in _DOI_RE.findall(obj):
            dois.add(m.rstrip(".,;"))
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


def _audit_roadmap_tracked_pins(repo_root: Path, manifest_files: dict[str, dict]) -> dict:
    """Read-only audit of tracked (non-artifacts/) roadmap.json SHA-256 pins and bio/clinical gates."""
    roadmap_path = repo_root / "config" / "program" / "roadmap.json"
    if not roadmap_path.exists() and not roadmap_path.is_symlink():
        return {"status": "not_present_in_root"}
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
    for section in ("achievements", "milestones", "tasks", "decisions"):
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
                target = repo_root / rel_obj
                if target.is_symlink():
                    raise InputError(f"Roadmap tracked pin must not be a symlink: {rel_path}")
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
    return {
        "status": "audited",
        "tracked_pins_checked": tracked_checked,
        "tracked_pins_matched": tracked_matched,
        "tracked_pin_mismatches": tracked_mismatches,
        "all_tracked_match": len(tracked_mismatches) == 0,
        "untracked_artifact_pins_skipped": untracked_skipped,
        "biological_clinical_gates_checked": bio_clinical_checked,
        "biological_gates_advanced": bio_clinical_advanced,
    }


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
    perf_json_paths = sorted(p for p in perf_dir.iterdir() if p.suffix == ".json")
    perf_csv_paths = sorted(p for p in perf_dir.iterdir() if p.suffix == ".csv")
    for p in perf_json_paths:
        _require_safe_file(p, repo_root, f"perfusion observation manifest {p.name}")
        perf_data, raw = read_json(p)
        _collect_identifiers(perf_data, all_corpus_dois, all_corpus_pmcids)
        manifest_files[f"config/perfusion_observations/{p.name}"] = {
            "sha256": sha256(raw), "size_bytes": len(raw),
        }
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

    # 6. Optional read-only governance checks (DOCUMENT_MAP.md + tracked roadmap.json pins + schemas/*.json)
    doc_map_audit = _audit_document_map(repo_root, manifest_files)
    roadmap_audit = _audit_roadmap_tracked_pins(repo_root, manifest_files)
    schemas_audit = _audit_schemas(repo_root, manifest_files)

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
            "schemas": schemas_audit,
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
    if schemas_audit.get("status") == "audited":
        lines.append(
            f"- **`schemas/*.json` enum parity:** `clean = {schemas_audit['clean']}` "
            f"(`{schemas_audit['schema_count']}` schemas, "
            f"`{schemas_audit['enum_surfaces_checked']}` enum surfaces checked, "
            f"`{len(schemas_audit['enum_mismatches'])}` mismatches)"
        )
    else:
        lines.append("- **`schemas/*.json` enum parity:** `not_present_in_root`")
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
