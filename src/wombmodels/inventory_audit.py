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
from .observations import validate_dataset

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
_FORBIDDEN_APPROVAL_STATES = {"approved", "accepted", "complete", "promoted", "verified"}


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

    for p in obs_paths:
        _require_safe_file(p, repo_root, f"observation dataset {p.name}")
        data, raw = read_json(p)
        validated = validate_dataset(data)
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
        _, raw = read_json(p)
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
    lines.extend([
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
