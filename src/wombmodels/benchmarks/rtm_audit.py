"""Benchmark Runner: Unified Machine-Checkable Requirements-to-Verification Traceability Matrix (RTM).

Authorized under Decision D29 (living subpackage ``src/wombmodels/benchmarks/``;
100% Python standard library). Strictly read-only over pinned
``config/program/roadmap.json``, ``config/schematics/*.json``,
``config/engineering/rtm_v1.json``, channel ledgers, ``D29_BENCHMARK_SPECS``,
and Wave F / Wave G receipts.

Publishes a deterministic, receipt-backed bundle
(``engineering_requirements_traceability_audit``):
- ``input_manifest.json``
- ``rtm_report.json``
- ``rtm_matrix.csv``
- ``channel_observability_contract.csv``
- ``open_benchtop_test_queue.csv``
- ``REPORT.md``
- ``reproduction_plan.json``
- ``receipt.json``

Enforces ``all_prices_null: true``, ``procurement_authorized: false``,
``clinical_setpoints: false``, ``protocol_instruction: false``,
``cross_species_pooling: false``, ``biological_gates_advanced: 0``.
"""
from __future__ import annotations

from pathlib import Path

from ..artifacts import (
    D29_TRACKED_INPUT_PATHS,
    MAX_JSON_BYTES,
    VerificationGateError,
    csv_bytes,
    json_bytes,
    publish_bundle,
    sha256,
)
from ..engineering import requirements_traceability as rtm
from ._io import (
    build_d29_provenance,
    fmt_opt,
    is_under_artifacts_dir,
    neutralize_csv_formula,
    read_bounded_json_object,
    resolve_validated_repo_root,
)

RESULT_KIND = "engineering_requirements_traceability_audit"  # SECRETS-GUARD-IGNORE: public bundle kind identifier

RTM_CONFIG_REL = Path("config/engineering/rtm_v1.json")
ROADMAP_REL = Path("config/program/roadmap.json")
T38_FIXTURE_REL = Path(D29_TRACKED_INPUT_PATHS["t38_ovine_fixture"])

RTM_MATRIX_CSV_COLUMNS: tuple[str, ...] = (
    "item_type",
    "id",
    "title",
    "gate_id",
    "roadmap_status",
    "verification_tier",
    "software_evidence_present",
    "benchtop_mcl_testable",
    "requires_biological_wetlab",
    "roadmap_tasks",
    "mapped_d29_bundles",
    "mapped_other_bundles",
    "mapped_files",
    "schematic_component_ids",
    "open_benchtop_test_ids",
    "out_of_scope_private_track",
    "biological_gate_advanced",
    "price",
)

CHANNEL_CONTRACT_CSV_COLUMNS: tuple[str, ...] = (
    "source_task",
    "ledger_domain",
    "channel",
    "unit",
    "channel_group",
    "requirement",
    "phase_scoping_status",
    "ovine_obs_sigma",
    "fim_regime_membership",
    "module_3c_disagreement_channel",
    "calibration_required",
    "price",
    "rationale",
)

BENCHTOP_QUEUE_CSV_COLUMNS: tuple[str, ...] = (
    "test_id",
    "title",
    "linked_requirements",
    "linked_milestones",
    "linked_d29_module",
    "verification_tier",
    "working_fluid_or_phantom",
    "falsifiable_pass_criterion",
    "closes_schematic_drift",
    "biological_measurements",
    "clinical_setpoints",
    "procurement_authorized",
    "price",
)


def _format_rtm_matrix_rows(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for r in rows:
        out.append({
            "item_type": neutralize_csv_formula(str(r["item_type"])),
            "id": neutralize_csv_formula(str(r["id"])),
            "title": neutralize_csv_formula(str(r["title"])),
            "gate_id": neutralize_csv_formula(str(r["gate_id"])),
            "roadmap_status": neutralize_csv_formula(str(r["roadmap_status"])),
            "verification_tier": neutralize_csv_formula(str(r["verification_tier"])),
            "software_evidence_present": "true" if r["software_evidence_present"] else "false",
            "benchtop_mcl_testable": "true" if r["benchtop_mcl_testable"] else "false",
            "requires_biological_wetlab": "true" if r["requires_biological_wetlab"] else "false",
            "roadmap_tasks": neutralize_csv_formula(";".join(str(x) for x in r["roadmap_tasks"])),
            "mapped_d29_bundles": neutralize_csv_formula(";".join(str(x) for x in r["mapped_d29_bundles"])),
            "mapped_other_bundles": neutralize_csv_formula(";".join(str(x) for x in r["mapped_other_bundles"])),
            "mapped_files": neutralize_csv_formula(";".join(str(x) for x in r["mapped_files"])),
            "schematic_component_ids": neutralize_csv_formula(";".join(str(x) for x in r["schematic_component_ids"])),
            "open_benchtop_test_ids": neutralize_csv_formula(";".join(str(x) for x in r["open_benchtop_test_ids"])),
            "out_of_scope_private_track": "true" if r["out_of_scope_private_track"] else "false",
            "biological_gate_advanced": "false",
            "price": "",
        })
    return out


def _format_channel_contract_rows(channels: list[dict[str, object]]) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for c in channels:
        out.append({
            "source_task": neutralize_csv_formula(str(c["source_task"])),
            "ledger_domain": neutralize_csv_formula(str(c["ledger_domain"])),
            "channel": neutralize_csv_formula(str(c["channel"])),
            "unit": neutralize_csv_formula(str(c["unit"])),
            "channel_group": neutralize_csv_formula(str(c["channel_group"])),
            "requirement": neutralize_csv_formula(str(c["requirement"])),
            "phase_scoping_status": neutralize_csv_formula(str(c["phase_scoping_status"])),
            "ovine_obs_sigma": fmt_opt(c["ovine_obs_sigma"], ".6g", fallback=""),
            "fim_regime_membership": neutralize_csv_formula(str(c["fim_regime_membership"])),
            "module_3c_disagreement_channel": "true" if c["module_3c_disagreement_channel"] else "false",
            "calibration_required": "true" if c["calibration_required"] else "false",
            "price": "",
            "rationale": neutralize_csv_formula(str(c["rationale"])),
        })
    return out


def _format_benchtop_queue_rows(queue: list[dict[str, object]]) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for q in queue:
        out.append({
            "test_id": neutralize_csv_formula(str(q["test_id"])),
            "title": neutralize_csv_formula(str(q["title"])),
            "linked_requirements": neutralize_csv_formula(";".join(str(x) for x in q["linked_requirements"])),
            "linked_milestones": neutralize_csv_formula(";".join(str(x) for x in q["linked_milestones"])),
            "linked_d29_module": neutralize_csv_formula(str(q["linked_d29_module"])),
            "verification_tier": neutralize_csv_formula(str(q["verification_tier"])),
            "working_fluid_or_phantom": neutralize_csv_formula(str(q["working_fluid_or_phantom"])),
            "falsifiable_pass_criterion": neutralize_csv_formula(str(q["falsifiable_pass_criterion"])),
            "closes_schematic_drift": "true" if q["closes_schematic_drift"] else "false",
            "biological_measurements": "false",
            "clinical_setpoints": "false",
            "procurement_authorized": "false",
            "price": "",
        })
    return out


def _render_report_md(report: dict[str, object]) -> str:
    suite = report["verification_suite"]
    rm = report["roadmap_alignment"]
    art = report["artifacts_and_receipts"]
    sch = report["schematic_observability_audit"]
    chc = report["channel_observability_contract"]
    lines = [
        "# Unified Engineering Requirements-to-Verification Traceability Matrix (`rtm-audit`)",
        "",
        "> **Research & Framing Boundary:** Personal hobby and learning open research software developed with AI assistance under Decision **D29** (`100%` pure Python stdlib). Strictly read-only traceability audit over `config/program/roadmap.json`, `config/schematics/*.json`, unpriced channel ledgers, `D29_BENCHMARK_SPECS`, and Wave F/G receipts. **Zero** biological or clinical gates advanced (`all_prices_null: true`, `procurement_authorized: false`, `clinical_setpoints: false`, `protocol_instruction: false`, `biological_gates_advanced: 0`).",
        "",
        "## Verification Gates (`6/6` Pinned Checks)",
        "",
        f"- **All verification gates passed:** `{suite['all_passed']}` (`{len(rtm.RTM_VERIFICATION_CHECK_IDS) - len(suite['failed_cases'])}/{len(rtm.RTM_VERIFICATION_CHECK_IDS)}`)",
        "",
        "| Check ID | Passed |",
        "| --- | --- |",
    ]
    for ch in suite["checks"]:
        lines.append(f"| `{ch['case']}` | `{ch['passed']}` |")

    lines.extend([
        "",
        "## 3-Tier Verification Split Summary",
        "",
        "| Verification Tier | Count (`R01-R15` + `M12-M23`) | Meaning |",
        "| --- | ---: | --- |",
        f"| `software_verified` | {rm['tier_counts']['software_verified']} | Deterministic software/model verification only (zero physical or biological proof) |",
        f"| `benchtop_mcl_testable_open` | {rm['tier_counts']['benchtop_mcl_testable_open']} | Physically testable on zero-biology water/glycerol MCL or inert phantom (open) |",
        f"| `biological_clinical_open_requires_wetlab` | {rm['tier_counts']['biological_clinical_open_requires_wetlab']} | Requires empirical wet-lab/clinical/specialist validation (never advanced by software) |",
        "",
        "## Programmatic Schematic-vs-Observability Drift Findings",
        "",
        f"- **Research-lane-to-control isolation verified:** `{sch['research_to_control_isolation_verified']}` (`0` leakage edges across `v2` & `v3`)",
        f"- **Critical observability drifts detected:** `{sch['n_critical_observability_drifts']}` (against `T38`/`3B`/`3C` bulk-only FIM rank `{sch['bulk_only_fim_rank']}/{sch['full_combined_fim_rank']}`)",
        "",
        "| Drift ID | Schematic | Lumped Node | Missing Disaggregated Roles | Remediation Tests |",
        "| --- | --- | --- | --- | --- |",
    ])
    for d in sch["drift_findings"]:
        lines.append(
            f"| `{d['drift_id']}` | `{d['schematic_id']}` | `{d['offending_component_id']}` | "
            f"`{', '.join(d['missing_disaggregated_roles'])}` | `{', '.join(d['remediation_benchtop_tests'])}` |"
        )

    lines.extend([
        "",
        "## Mapped Artifacts, Bundles & Wave F/G Receipt Integrity",
        "",
        f"- Tracked files verified on disk (regular non-symlink): `{art['n_files_checked']}`",
        f"- `D29_BENCHMARK_SPECS` coverage: `{art['d29_specs_covered']}/{art['d29_specs_total']}`",
        f"- Channel observability contract: `{chc['n_channels_total']}` total channels (`{chc['n_dimensionless_channels']}` dimensionless + `{chc['n_dimensional_channels']}` dimensional), `all_prices_null = {chc['all_prices_null']}`, dual-role channels = `{', '.join(chc['dual_role_channels'])}`",
        "",
        "| Wave ID | Receipt Verified | Tracked Files Verified |",
        "| --- | --- | ---: |",
    ])
    for w in art["wave_fg_receipts"]:
        lines.append(
            f"| `{w['wave_id']}` | `{w['verified']}` | `{w['tracked_files_verified']}/{w['tracked_files_total']}` |"
        )

    lines.extend([
        "",
        "## Open Non-Biological Benchtop Test Queue (`price: null`)",
        "",
        "| Test ID | Linked Reqs / Milestones | Closes Schematic Drift | Non-Biological Medium / Phantom |",
        "| --- | --- | --- | --- |",
    ])
    for q in report["open_benchtop_test_queue"]:
        linked = f"{','.join(q['linked_requirements'])} / {','.join(q['linked_milestones'])}"
        lines.append(
            f"| `{q['test_id']}` | `{linked}` | `{q['closes_schematic_drift']}` | {q['working_fluid_or_phantom']} |"
        )

    lines.extend([
        "",
        "## Limitations & Non-Clinical Boundary",
        "",
        "- Passing `rtm-audit` proves internal software traceability, unpriced ledger integrity, and drift detection only; zero biological or clinical gates advance (`biological_gates_advanced: 0`).",
        "- All channel and benchtop entries carry literal `price: null` (`all_prices_null: true`, `procurement_authorized: false`).",
        "",
    ])
    return "\n".join(lines)


def rtm_audit(
    repo_root: Path | None,
    output: Path,
    *,
    rtm_config_path: Path | None = None,
) -> dict[str, object]:
    """Run the machine-checkable RTM audit and publish a deterministic receipt bundle."""
    raw_root, root = resolve_validated_repo_root(repo_root)

    # 1. Load RTM config, pinned roadmap.json, T38 fixture, and schematics read-only
    artifacts_consulted = False
    if rtm_config_path is None:
        rtm_raw, rtm_cfg = read_bounded_json_object(
            root / RTM_CONFIG_REL, "RTM v1 config", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
        )
        rtm_manifest_path = RTM_CONFIG_REL.as_posix()
    else:
        rtm_p = Path(rtm_config_path)
        rtm_raw, rtm_cfg = read_bounded_json_object(
            rtm_p, "custom RTM config", max_bytes=MAX_JSON_BYTES
        )
        rtm_manifest_path = rtm_p.name
        artifacts_consulted = is_under_artifacts_dir(rtm_p, repo_root=raw_root)

    roadmap_raw, roadmap_cfg = read_bounded_json_object(
        root / ROADMAP_REL, "pinned roadmap.json", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    t38_raw, t38_cfg = read_bounded_json_object(
        root / T38_FIXTURE_REL, "T38 ovine observability fixture", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )

    # Fast-fail validate RTM structure before reading schematics
    rtm.validate_rtm_schema_and_guardrails(rtm_cfg)

    schematics_by_rel: dict[str, dict] = {}
    schematics_manifest: dict[str, dict[str, object]] = {}
    for sch_spec in rtm_cfg["schematics_audit_contract"]["schematics"]:
        spath = str(sch_spec["path"])
        s_raw, s_obj = read_bounded_json_object(
            root / spath, f"schematic {sch_spec['schematic_id']}", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
        )
        schematics_by_rel[spath] = s_obj
        schematics_manifest[str(sch_spec["schematic_id"])] = {
            "path": spath,
            "size_bytes": len(s_raw),
            "sha256": sha256(s_raw),
        }

    # 2. Run RTM audit & 6 pinned verification gates
    audit_result = rtm.evaluate_rtm_audit(
        rtm_cfg=rtm_cfg,
        roadmap_cfg=roadmap_cfg,
        schematics_by_relpath=schematics_by_rel,
        repo_root=root,
        t38_cfg=t38_cfg,
    )
    verification_suite = rtm.run_rtm_verification_suite(
        audit_result,
        rtm_cfg=rtm_cfg,
        roadmap_cfg=roadmap_cfg,
        repo_root=root,
    )

    # 3. Assemble input manifest & provenance
    opt_in_rtm = rtm_config_path is not None
    tracked_inputs_manifest: dict[str, dict[str, object]] = {
        "roadmap_json": {
            "path": ROADMAP_REL.as_posix(),
            "size_bytes": len(roadmap_raw),
            "sha256": sha256(roadmap_raw),
        },
        "t38_ovine_observability_fixture": {
            "path": T38_FIXTURE_REL.as_posix(),
            "size_bytes": len(t38_raw),
            "sha256": sha256(t38_raw),
        },
    }
    for sid, smeta in sorted(schematics_manifest.items()):
        tracked_inputs_manifest[f"schematic_{sid}"] = smeta
    opt_in_manifest: dict[str, dict[str, object]] = {}
    if opt_in_rtm:
        opt_in_manifest["rtm_config"] = {
            "filename": rtm_manifest_path,
            "size_bytes": len(rtm_raw),
            "sha256": sha256(rtm_raw),
        }
    else:
        tracked_inputs_manifest["rtm_config"] = {
            "path": rtm_manifest_path,
            "size_bytes": len(rtm_raw),
            "sha256": sha256(rtm_raw),
        }
    input_manifest = {
        "schema_version": 1,
        "benchmark": RESULT_KIND,
        "mode": "opt_in_custom_rtm_config" if opt_in_rtm else "clean_checkout_tracked_anchors",
        "tracked_inputs": tracked_inputs_manifest,
        "opt_in_external_inputs": opt_in_manifest,
    }

    top_prov, meta_prov = build_d29_provenance(
        species_and_material_scope=(
            "Program-level requirements traceability matrix spanning dimensionless (T24/T25, T32-T35), "
            "synthetic dimensional Ovis aries (T36-T39, Modules 3B/3C), strictly non-biological MCL (Module 3A), "
            "and separated species-specific D29 empirical benchmarks (1B, 2A, 2B); zero cross-species pooling"
        ),
        developmental_stage="engineering_requirements_traceability_and_observability_contract",
        execution_mode="opt_in_custom_rtm_config" if opt_in_rtm else "clean_checkout_tracked_anchors",
        artifacts_directory_consulted=artifacts_consulted,
        credits=[
            "Pinned program register config/program/roadmap.json (R01-R15, G0-G9, M12-M23, T01-T39, D29)",
            "Whole-system schematics v1/v2/v3 and WHOLE_SYSTEM_INSILICO_DESIGN_2026-10-17.md (F1-F12)",
            "Unpriced measurement ledgers (measurement_ledger.py, dimensional_measurement_ledger.py) and D29_BENCHMARK_SPECS",
            "Tracked Wave F and Wave G external GPU validation receipts",
        ],
        extra_guardrails={
            "all_prices_null": True,
            "simulation_only": True,
            "roadmap_read_only": True,
        },
    )

    merged_guardrails = {
        **audit_result["guardrails"],
        **top_prov["guardrails"],
    }
    report: dict[str, object] = {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        "benchmark_id": "engineering_requirements_traceability_matrix_v1",
        **audit_result,
        **top_prov,
        "guardrails": merged_guardrails,
        "all_prices_null": True,
        "simulation_only": True,
        "opt_in_rtm_config_supplied": opt_in_rtm,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "verification_suite": verification_suite,
    }

    input_manifest_raw = json_bytes(input_manifest)
    report_raw = json_bytes(report)
    rtm_csv = csv_bytes(
        list(RTM_MATRIX_CSV_COLUMNS),
        _format_rtm_matrix_rows(audit_result["roadmap_alignment"]["matrix_rows"]),
    )
    channel_csv = csv_bytes(
        list(CHANNEL_CONTRACT_CSV_COLUMNS),
        _format_channel_contract_rows(audit_result["channel_observability_contract"]["channels"]),
    )
    queue_csv = csv_bytes(
        list(BENCHTOP_QUEUE_CSV_COLUMNS),
        _format_benchtop_queue_rows(audit_result["open_benchtop_test_queue"]),
    )
    report_md = _render_report_md(report).encode("utf-8")

    metadata = {
        **meta_prov,
        "opt_in_rtm_config_supplied": opt_in_rtm,
        "all_prices_null": True,
        "simulation_only": True,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "n_verification_gates": len(rtm.RTM_VERIFICATION_CHECK_IDS),
        "n_requirements_audited": int(audit_result["roadmap_alignment"]["n_requirements_audited"]),
        "n_milestones_audited": int(audit_result["roadmap_alignment"]["n_milestones_audited"]),
        "n_channels_contracted": int(audit_result["channel_observability_contract"]["n_channels_total"]),
        "n_critical_observability_drifts": int(audit_result["schematic_observability_audit"]["n_critical_observability_drifts"]),
        "n_open_benchtop_tests": len(audit_result["open_benchtop_test_queue"]),
    }

    receipt = publish_bundle(
        output,
        kind=RESULT_KIND,
        input_raw=input_manifest_raw,
        files={
            "input_manifest.json": input_manifest_raw,
            "rtm_report.json": report_raw,
            "rtm_matrix.csv": rtm_csv,
            "channel_observability_contract.csv": channel_csv,
            "open_benchtop_test_queue.csv": queue_csv,
            "REPORT.md": report_md,
        },
        metadata=metadata,
    )
    if not verification_suite["all_passed"]:
        raise VerificationGateError(
            "RTM verification gate(s) failed: "
            + ", ".join(verification_suite["failed_cases"])
            + f" (bundle published for diagnosis at {output})"
        )
    return receipt
