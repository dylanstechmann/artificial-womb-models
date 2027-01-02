"""Wave I Module 3D Benchmark Runner: Non-Biological Mock-Circulation-Loop (MCL)
Digital Twin, Benchtop DAQ CSV Ingestion & M15/T29 Failure-Injection Audit.

Authorized under Decision D29 (living subpackage ``src/wombmodels/benchmarks/``;
100% Python standard library, ``dependencies = []``). Supports two separated modes:
1. **Default clean-checkout mode** (no external benchtop files supplied):
   Validates the tracked vendor-neutral phantom schematic
   ``config/schematics/benchtop_mcl_phantom_v1.json`` and read-only T38 fixture,
   runs synthetic non-biological MCL M22 round-trip checks (nominal vs fouled/shunt),
   probe-lag/dead-time sensitivity, T29 common-cause/actuator-offset isolation,
   M15 continuity drills, and all 6 pinned verification gates. Never consults ``artifacts/``.
2. **Opt-in external benchtop telemetry mode** (``mcl_csv``, optional
   ``calibration_json``, optional ``rig_config_json``):
   Ingests real non-biological benchtop DAQ CSV logs through bounded fail-closed
   pure-stdlib readers, estimates empirical noise/AR(1)/drift, runs Module 3A/3B/3C
   residuals, and publishes an M22 discrepancy & redesign audit bundle without ever
   leaking host paths.

Strictly non-biological, non-clinical engineering software:
``scope = "non_biological_benchtop_mock_loop"``, ``biological_measurements = False``,
``clinical_setpoints = False``, ``procurement_authorized = False``,
``all_prices_null = True``, ``biological_gates_advanced = 0``.
"""
from __future__ import annotations

import platform
from pathlib import Path

from .. import __version__
from ..artifacts import (
    D29_BENCHMARK_SPECS,
    D29_TRACKED_INPUT_PATHS,
    MAX_JSON_BYTES,
    InputError,
    VerificationGateError,
    csv_bytes,
    json_bytes,
    publish_bundle,
    sha256,
)
from ..engineering import mcl_benchtop_bridge as mcl
from ..schematics import validate_layout
from ._io import (
    MAX_CSV_BYTES,
    MAX_CSV_ROWS,
    build_d29_provenance,
    fmt_opt,
    is_under_artifacts_dir,
    neutralize_csv_formula,
    read_bounded_csv_rows,
    read_bounded_json_object,
    resolve_validated_repo_root,
    sanitize_md_inline,
)

RESULT_KIND = "dimensional_benchtop_mcl_audit"  # SECRETS-GUARD-IGNORE: public bundle kind identifier, not a credential

PHANTOM_SCHEMATIC_REL = Path("config/schematics/benchtop_mcl_phantom_v1.json")
T38_FIXTURE_REL = Path(D29_TRACKED_INPUT_PATHS["t38_ovine_fixture"])

REQUIRED_PHANTOM_SENSOR_IDS: frozenset[str] = frozenset({
    "sensor_bulk_p_q",
    "sensor_secondary",
    "sensor_branch_q",
    "sensor_pre_remix",
    "sensor_temp_gas",
    "actuator_meter",
})

DISCREPANCY_CSV_COLUMNS: tuple[str, ...] = (
    "run_label",
    "source_mode",
    "rig_id",
    "fluid_id",
    "n_rows",
    "observability_regime",
    "calibration_applied",
    "hydraulic_dp_rmse_mmHg",
    "henry_po2_out_rmse_mmHg",
    "max_o2_transfer_residual_mL_per_s",
    "ekf_all_cov_psd",
    "ekf_mean_nis_per_dof",
    "ekf_f_shunt_hat",
    "ekf_fouling_scale_hat",
    "ekf_delta_r_loop_hat",
    "secondary_disagreement_samples",
    "actuator_offset_samples",
    "m22_discrepancy_verdict",
)

FAULT_MATRIX_CSV_COLUMNS: tuple[str, ...] = (
    "study",
    "case_id",
    "primary_metric_name",
    "primary_metric_value",
    "baseline_comparator_value",
    "detected_or_passed",
    "attribution_or_notes",
)


def _audit_phantom_schematic(layout: dict) -> dict[str, object]:
    """Verify the benchtop MCL phantom schematic disaggregates all required M14/T29/T38 ports."""
    validate_layout(layout)
    comp_ids = {str(c["id"]) for c in layout["components"]}
    conns = {(str(c["from"]), str(c["to"])) for c in layout.get("connections", [])}
    missing_ports = sorted(REQUIRED_PHANTOM_SENSOR_IDS - comp_ids)
    has_lumped_inline = "inline_sensors" in comp_ids
    # M22 offline audit node must never feed closed-loop control or actuators
    audit_feeds_control = any(
        src == "m22_bench_audit" and dst in {"t29_failover_ctrl", "pump_a", "pump_b", "gas_blender"}
        for src, dst in conns
    )
    if missing_ports:
        raise InputError(f"Benchtop phantom schematic missing disaggregated sensor ports: {', '.join(missing_ports)}")
    if has_lumped_inline:
        raise InputError("Benchtop phantom schematic must not contain lumped 'inline_sensors'")
    if audit_feeds_control:
        raise InputError("Benchtop phantom schematic m22_bench_audit must not feed closed-loop control")
    return {
        "title": str(layout["title"]),
        "n_components": len(comp_ids),
        "n_connections": len(conns),
        "disaggregated_sensor_ports_verified": True,
        "lumped_inline_sensors_absent": True,
        "m22_offline_isolation_verified": True,
        "required_sensor_ports": sorted(REQUIRED_PHANTOM_SENSOR_IDS),
    }


def _parse_rig_config_override(payload: dict) -> mcl.MCLRigConfig:
    """Validate optional external non-biological MCL rig JSON fail-closed."""
    allowed = {
        "schema_version",
        "scope",
        "rig_id",
        "fluid_id",
        "temperature_c",
        "r_branch1_mmHg_s_per_mL",
        "r_branch2_mmHg_s_per_mL",
        "r_loop_base_mmHg_s_per_mL",
        "pump_head_nominal_mmHg",
        "sweep_f_o2",
        "sweep_f_co2",
        "sweep_flow_mL_min",
        "biological_measurements",
        "clinical_setpoints",
        "procurement_authorized",
        "all_prices_null",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise InputError(f"Opt-in rig config contains unsupported keys: {', '.join(unknown)}")
    if payload.get("schema_version") != 1 or isinstance(payload.get("schema_version"), bool):
        raise InputError("Opt-in rig config schema_version must be integer 1")
    if payload.get("scope") != mcl.SCOPE_NON_BIOLOGICAL:
        raise InputError(f"Opt-in rig config scope must be {mcl.SCOPE_NON_BIOLOGICAL!r}")
    for flag in ("biological_measurements", "clinical_setpoints", "procurement_authorized"):
        if payload.get(flag) is not False:
            raise InputError(f"Opt-in rig config must set {flag} to literal false")
    mcl._assert_unpriced_recursive(payload, "opt_in_rig_config")
    raw_fluid_id = payload.get("fluid_id", "glycerol_38pct_37c")
    if not isinstance(raw_fluid_id, str) or raw_fluid_id not in mcl.MCL_FLUID_PROFILES:
        raise InputError(f"Opt-in rig config unknown or non-string fluid_id: {raw_fluid_id!r}")
    fl_ref = mcl.MCL_FLUID_PROFILES[raw_fluid_id]
    return mcl.MCLRigConfig(
        rig_id=mcl._clean_text(payload.get("rig_id", "opt_in_benchtop_rig"), "rig_config.rig_id", 128),
        fluid_id=raw_fluid_id,
        temperature_c=mcl._validate_finite_float(
            payload.get("temperature_c", fl_ref.temperature_ref_c),
            "rig_config.temperature_c",
            positive=True,
            max_abs=55.0,
        ),
        r_branch1_mmHg_s_per_mL=mcl._validate_finite_float(
            payload.get("r_branch1_mmHg_s_per_mL", 24.0),
            "rig_config.r_branch1_mmHg_s_per_mL",
            positive=True,
            max_abs=1e4,
        ),
        r_branch2_mmHg_s_per_mL=mcl._validate_finite_float(
            payload.get("r_branch2_mmHg_s_per_mL", 12.0),
            "rig_config.r_branch2_mmHg_s_per_mL",
            positive=True,
            max_abs=1e4,
        ),
        r_loop_base_mmHg_s_per_mL=mcl._validate_finite_float(
            payload.get("r_loop_base_mmHg_s_per_mL", 14.0),
            "rig_config.r_loop_base_mmHg_s_per_mL",
            positive=True,
            max_abs=1e4,
        ),
        pump_head_nominal_mmHg=mcl._validate_finite_float(
            payload.get("pump_head_nominal_mmHg", 36.0),
            "rig_config.pump_head_nominal_mmHg",
            positive=True,
            max_abs=500.0,
        ),
        sweep_f_o2=mcl._validate_finite_float(
            payload.get("sweep_f_o2", 0.40),
            "rig_config.sweep_f_o2",
            nonneg=True,
            max_abs=1.0,
        ),
        sweep_f_co2=mcl._validate_finite_float(
            payload.get("sweep_f_co2", 0.0),
            "rig_config.sweep_f_co2",
            nonneg=True,
            max_abs=1.0,
        ),
        sweep_flow_mL_min=mcl._validate_finite_float(
            payload.get("sweep_flow_mL_min", 200.0),
            "rig_config.sweep_flow_mL_min",
            nonneg=True,
            max_abs=1e5,
        ),
    )


def _discrepancy_row(audit: dict[str, object], source_mode: str) -> dict[str, object]:
    m3a = audit["module_3a_residuals"]  # type: ignore[index]
    m3b = audit["module_3b_ekf"]  # type: ignore[index]
    lat = m3b["final_latent_estimate"]  # type: ignore[index]
    fl = audit["rig_fault_flags"]  # type: ignore[index]
    return {
        "run_label": neutralize_csv_formula(str(audit["run_label"])),
        "source_mode": neutralize_csv_formula(source_mode),
        "rig_id": neutralize_csv_formula(str(audit["rig_id"])),
        "fluid_id": neutralize_csv_formula(str(audit["fluid_id"])),
        "n_rows": int(audit["n_rows"]),
        "observability_regime": neutralize_csv_formula(str(audit["observability_regime"])),
        "calibration_applied": "true" if audit["calibration_applied"] else "false",
        "hydraulic_dp_rmse_mmHg": f"{float(m3a['hydraulic_dp_rmse_mmHg']):.6f}",
        "henry_po2_out_rmse_mmHg": f"{float(m3a['henry_po2_out_rmse_mmHg']):.6f}",
        "max_o2_transfer_residual_mL_per_s": f"{float(m3a['max_o2_transfer_residual_mL_per_s']):.6e}",
        "ekf_all_cov_psd": "true" if m3b["all_cov_psd"] else "false",
        "ekf_mean_nis_per_dof": fmt_opt(m3b["mean_nis_per_dof"], ".6f", fallback=""),
        "ekf_f_shunt_hat": f"{float(lat['f_shunt']):.6f}",
        "ekf_fouling_scale_hat": f"{float(lat['fouling_scale']):.6f}",
        "ekf_delta_r_loop_hat": f"{float(lat['delta_r_loop_mmHg_s_per_mL']):.6f}",
        "secondary_disagreement_samples": int(fl["secondary_disagreement_samples"]),
        "actuator_offset_samples": int(fl["actuator_offset_samples"]),
        "m22_discrepancy_verdict": neutralize_csv_formula(str(audit["m22_discrepancy_verdict"])),
    }


def _build_fault_matrix_rows(
    lag_study: dict[str, object],
    t29_study: dict[str, object],
    m15_study: dict[str, object],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for item in lag_study["sweep_rows"]:  # type: ignore[index]
        rows.append({
            "study": "study_a_probe_lag_deadtime",
            "case_id": neutralize_csv_formula(str(item["case_id"])),
            "primary_metric_name": "lag_compensated_ekf_fluid_rmse_mmHg",
            "primary_metric_value": f"{float(item['lag_compensated_ekf_fluid_rmse_mmHg']):.6f}",
            "baseline_comparator_value": f"{float(item['naive_ekf_fluid_rmse_mmHg']):.6f}",
            "detected_or_passed": "true" if item["all_cov_psd"] else "false",
            "attribution_or_notes": neutralize_csv_formula(
                f"tau_po2={item['tau_po2_s']}s, V_dead={item['tubing_dead_volume_mL']}mL, "
                f"naive_NIS={float(item['naive_ekf_mean_nis_per_dof']):.3f}, "
                f"comp_NIS={float(item['lag_compensated_ekf_mean_nis_per_dof']):.3f}"
            ),
        })
    for case in t29_study["fault_cases"]:  # type: ignore[index]
        rows.append({
            "study": "study_b_t29_common_cause_actuator",
            "case_id": neutralize_csv_formula(str(case["fault_class"])),
            "primary_metric_name": "t29_augmented_detected",
            "primary_metric_value": "1" if case["t29_augmented_detected"] else "0",
            "baseline_comparator_value": "1" if case["pairwise_only_detected"] else "0",
            "detected_or_passed": "true" if case["t29_augmented_detected"] else "false",
            "attribution_or_notes": neutralize_csv_formula(f"attribution={case['t29_attribution']}"),
        })
    pf = m15_study["pump_failover"]  # type: ignore[index]
    gs = m15_study["gas_supply_interruption"]  # type: ignore[index]
    th = m15_study["thermal_excursion"]  # type: ignore[index]
    rows.extend([
        {
            "study": "study_c_m15_continuity",
            "case_id": "pump_a_to_pump_b_hot_standby",
            "primary_metric_name": "hot_standby_min_q_loop_mL_per_s",
            "primary_metric_value": f"{float(pf['hot_standby_min_q_loop_mL_per_s']):.6f}",
            "baseline_comparator_value": f"{float(pf['no_standby_min_q_loop_mL_per_s']):.6f}",
            "detected_or_passed": "true",
            "attribution_or_notes": "hot standby bounds flow drop vs no_standby",
        },
        {
            "study": "study_c_m15_continuity",
            "case_id": "gas_supply_backup_switchover",
            "primary_metric_name": "backup_switch_min_po2_in_mmHg",
            "primary_metric_value": f"{float(gs['backup_switch_min_po2_in_mmHg']):.6f}",
            "baseline_comparator_value": f"{float(gs['unmonitored_min_po2_in_mmHg']):.6f}",
            "detected_or_passed": "true",
            "attribution_or_notes": "4 s backup gas switch bounds pO2 depletion vs 20 s outage",
        },
        {
            "study": "study_c_m15_continuity",
            "case_id": "thermal_excursion_viscosity_comp",
            "primary_metric_name": "temp_compensated_delta_r_error",
            "primary_metric_value": f"{float(th['temperature_compensated_delta_r_error_mmHg_s_per_mL']):.6e}",
            "baseline_comparator_value": f"{float(th['uncompensated_false_delta_r_mmHg_s_per_mL']):.6f}",
            "detected_or_passed": "true",
            "attribution_or_notes": "mu(T) compensation eliminates false clotting delta_R_u alarm",
        },
    ])
    return rows


def _render_report_md(report: dict[str, object]) -> str:
    suite = report["verification_suite"]  # type: ignore[index]
    lag = report["study_a_probe_lag_deadtime"]  # type: ignore[index]
    t29 = report["study_b_t29_common_cause_actuator"]  # type: ignore[index]
    m15 = report["study_c_m15_continuity"]  # type: ignore[index]
    lines = [
        "# Module 3D: Non-Biological Mock-Circulation-Loop (MCL) Digital Twin & Benchtop M22 Audit",
        "",
        "> **Research & Non-Clinical Boundary:** Personal hobby and learning open research software developed with AI assistance under Decision **D29** (`100%` pure Python stdlib). Strictly **non-biological** benchtop mock-circulation-loop engineering (`scope: non_biological_benchtop_mock_loop`, water & 38 wt% aqueous glycerol, `Hb = 0 g/dL`). **Zero** biological or clinical gates advanced (`biological_gates_advanced: 0`, `biological_measurements: false`, `clinical_setpoints: false`, `procurement_authorized: false`, `all_prices_null: true`).",
        "",
        "## Verification Gates",
        "",
        f"- **All verification gates passed:** `{suite['all_passed']}` (`{len(mcl.MCL_VERIFICATION_CHECK_IDS) - len(suite['failed_cases'])}/{len(mcl.MCL_VERIFICATION_CHECK_IDS)}`)",
        "",
        "| Check ID | Passed | Key Evidence |",
        "| --- | --- | --- |",
    ]
    by_id = {str(c["case"]): c for c in suite["checks"]}
    for cid in mcl.MCL_VERIFICATION_CHECK_IDS:
        ch = by_id[cid]
        if cid == "hb0_henry_ntu_matches_module_3a_exact":
            detail = (
                f"Henry vs 3A err `{float(ch['max_henry_ntu_vs_3a_mmHg_err']):.2e} mmHg`, "
                f"VAA err `{float(ch['vaa_viscous_ratio_err']):.2e}`, vol res `{float(ch['max_volume_conservation_residual_mL']):.2e} mL`"
            )
        elif cid == "zero_lag_deadtime_exact_reduction_and_lag_compensation":
            detail = (
                f"zero-lag diff `{float(ch['zero_lag_reduction_max_diff']):.1e}`, "
                f"slow probe RMSE `{float(ch['slow_probe_compensated_rmse_mmHg']):.3f}` vs naive `{float(ch['slow_probe_naive_rmse_mmHg']):.3f} mmHg`"
            )
        elif cid == "m22_csv_ingestion_empirical_noise_and_ekf_audit":
            detail = (
                f"nominal `{ch['nominal_verdict']}` (`{float(ch['nominal_po2_rmse_mmHg']):.2f} mmHg`) vs "
                f"discrepant `{ch['discrepant_verdict']}` (`{float(ch['discrepant_po2_rmse_mmHg']):.2f} mmHg`)"
            )
        elif cid == "t29_common_cause_and_actuator_offset_separation":
            detail = (
                f"T29-augmented `{ch['t29_augmented_detected_faults']}/3` vs pairwise-only "
                f"`{ch['pairwise_detected_faults']}/3` (`{ch['false_alarms']}` false alarms)"
            )
        elif cid == "m15_continuity_transients_monotone_and_attributed":
            th_pair = ch["thermal_uncomp_vs_comp_delta_r"]
            detail = (
                f"thermal uncomp `{float(th_pair[0]):.2f}` vs comp `{float(th_pair[1]):.2e} mmHg·s/mL`; "
                f"pump & gas standby monotone"
            )
        else:
            detail = f"`{ch['rejected_adversarial_inputs']}/{ch['total_adversarial_checks']}` adversarial rejections; all prices `null`"
        lines.append(f"| `{cid}` | `{ch['passed']}` | {detail} |")

    lines.extend([
        "",
        "## Study A: Tubing Dead-Time & Probe Lag Sweep (Naive vs. Lag-Compensated EKF)",
        "",
        "| Case | `tau_po2` (s) | `V_dead` (mL) | Naive NIS/dof | Naive RMSE (mmHg) | Comp NIS/dof | Comp RMSE (mmHg) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in lag["sweep_rows"]:
        lines.append(
            f"| `{row['case_id']}` | {float(row['tau_po2_s']):.1f} | {float(row['tubing_dead_volume_mL']):.1f} | "
            f"{float(row['naive_ekf_mean_nis_per_dof']):.3f} | {float(row['naive_ekf_fluid_rmse_mmHg']):.3f} | "
            f"{float(row['lag_compensated_ekf_mean_nis_per_dof']):.3f} | {float(row['lag_compensated_ekf_fluid_rmse_mmHg']):.3f} |"
        )

    lines.extend([
        "",
        "## Study B: Dimensional T29 Common-Cause Sensor & Actuator-Offset Fault Isolation",
        "",
        "| Fault Class | Pairwise Only | T29 Balance+Meter | Attribution |",
        "| --- | --- | --- | --- |",
    ])
    for case in t29["fault_cases"]:
        lines.append(
            f"| `{case['fault_class']}` | `{case['pairwise_only_detected']}` | "
            f"`{case['t29_augmented_detected']}` | `{case['t29_attribution']}` |"
        )

    pf = m15["pump_failover"]
    gs = m15["gas_supply_interruption"]
    th = m15["thermal_excursion"]
    lines.extend([
        "",
        "## Study C: M15 Resource-Continuity Drills",
        "",
        f"- **Pump A -> Pump B hot standby:** min `Q_loop` `{float(pf['hot_standby_min_q_loop_mL_per_s']):.4f}` vs no-standby `{float(pf['no_standby_min_q_loop_mL_per_s']):.4f} mL/s`.",
        f"- **Sweep-gas backup switchover:** min `pO2_in` `{float(gs['backup_switch_min_po2_in_mmHg']):.3f}` vs unmonitored `{float(gs['unmonitored_min_po2_in_mmHg']):.3f} mmHg`.",
        f"- **Thermal bath `-10 C` excursion:** uncompensated false `delta_R_u = {float(th['uncompensated_false_delta_r_mmHg_s_per_mL']):.3f} mmHg·s/mL` vs `mu(T)`-compensated `{float(th['temperature_compensated_delta_r_error_mmHg_s_per_mL']):.2e} mmHg·s/mL`.",
    ])

    if report.get("opt_in_benchtop_audit") is not None:
        oa = report["opt_in_benchtop_audit"]  # type: ignore[assignment]
        lbl = sanitize_md_inline(str(oa["run_label"]))
        verdict = sanitize_md_inline(str(oa["m22_discrepancy_verdict"]))
        m3a = oa["module_3a_residuals"]
        m3b = oa["module_3b_ekf"]
        lines.extend([
            "",
            f"## Opt-In Benchtop DAQ CSV M22 Audit (`{lbl}`)",
            "",
            f"- **Discrepancy verdict:** `{verdict}` (`observability_regime = {oa['observability_regime']}`, `n_rows = {oa['n_rows']}`, `calibration_applied = {oa['calibration_applied']}`)",
            f"- **Module 3A residuals:** hydraulic `dP` RMSE `{float(m3a['hydraulic_dp_rmse_mmHg']):.4f} mmHg`, Henry `pO2_out` RMSE `{float(m3a['henry_po2_out_rmse_mmHg']):.4f} mmHg`",
            f"- **Module 3B EKF:** `all_cov_psd = {m3b['all_cov_psd']}`, `mean_nis_per_dof = {fmt_opt(m3b['mean_nis_per_dof'], '.4f')}`",
        ])

    lines.extend([
        "",
        "## Limitations",
        "",
        "- Strictly non-biological water / 38 wt% aqueous glycerol benchtop engineering software (`Hb = 0 g/dL`); zero biological tissue, zero blood-damage calibration, zero clinical setpoints, zero vendor pricing (`all_prices_null = true`, `procurement_authorized = false`).",
        "- Passing all 6 verification gates and benchtop M22 checks qualifies metrology/reliability software consistency only and advances zero biological or clinical gates (`G1`–`G8`).",
        "",
    ])
    return "\n".join(lines)


def _fallback_reproduction_plan(
    *,
    files: dict[str, bytes],
    opt_in_active: bool,
    opt_flags: dict[str, bool],
) -> dict[str, object]:
    parts = ["wombmodels benchtop-mcl-audit --root <repo-root>"]
    if opt_flags["opt_in_mcl_csv_supplied"]:
        parts.append("--mcl-csv <external-benchtop-mcl.csv>")
    if opt_flags["opt_in_calibration_json_supplied"]:
        parts.append("--calibration-json <external-calibration-record.json>")
    if opt_flags["opt_in_rig_config_json_supplied"]:
        parts.append("--rig-config <external-rig-config.json>")
    parts.append("--out <new-dir>")
    return {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        "package_version": __version__,
        "python_version": platform.python_version(),
        "declared_dependencies": ["python>=3.10 standard library only"],
        "command": " ".join(parts),
        "inputs": (
            ["input_manifest.json", "external opt-in benchtop MCL CSV / calibration JSON (not bundled)"]
            if opt_in_active
            else ["input_manifest.json"]
        ),
        "parent_bundle_receipt": None,
        "expected_outputs": sorted({*files, "reproduction_plan.json", "receipt.json"}),
        "limits": [
            "Matching hashes establish bundle integrity only, not physical calibration or biological validity.",
            "Non-biological benchtop mock-circulation-loop engineering benchmark (water/glycerol, Hb = 0 g/dL); advances 0 biological/clinical gates, sets clinical_setpoints = false, procurement_authorized = false, all_prices_null = true.",
        ],
    }


def run_benchtop_mcl_audit(
    repo_root: Path | None,
    output: Path,
    *,
    mcl_csv: Path | None = None,
    calibration_json: Path | None = None,
    rig_config_json: Path | None = None,
) -> dict[str, object]:
    """Run Module 3D non-biological MCL benchtop audit & failure-injection suite and publish bundle."""
    raw_root, root = resolve_validated_repo_root(repo_root)

    # 1. Load tracked inputs strictly read-only from repo_root
    phantom_raw, phantom_layout = read_bounded_json_object(
        root / PHANTOM_SCHEMATIC_REL,
        "benchtop MCL phantom schematic v1",
        max_bytes=MAX_JSON_BYTES,
        repo_root=root,
        root_hint=True,
    )
    phantom_audit = _audit_phantom_schematic(phantom_layout)

    t38_raw, t38_cfg = read_bounded_json_object(
        root / T38_FIXTURE_REL,
        "T38 ovine observability fixture (read-only Module 3C cross-check)",
        max_bytes=MAX_JSON_BYTES,
        repo_root=root,
        root_hint=True,
    )

    # 2. Fast-fail opt-in external inputs BEFORE running simulations (symlink/size/col/schema guarded)
    opt_in_manifest: dict[str, dict[str, object]] = {}
    artifacts_consulted = False

    def _record_opt_in(key: str, path: Path, raw: bytes) -> None:
        nonlocal artifacts_consulted
        if is_under_artifacts_dir(path, repo_root=raw_root):
            artifacts_consulted = True
        opt_in_manifest[key] = {
            "filename": path.name,
            "size_bytes": len(raw),
            "sha256": sha256(raw),
        }

    preloaded_cal: dict[str, object] | None = None
    if calibration_json is not None:
        cal_path = Path(calibration_json)
        cal_raw, cal_payload = read_bounded_json_object(
            cal_path, "opt-in benchtop calibration JSON", max_bytes=MAX_JSON_BYTES
        )
        preloaded_cal = mcl.validate_calibration_record(cal_payload)
        _record_opt_in("calibration_json", cal_path, cal_raw)

    preloaded_rig: mcl.MCLRigConfig | None = None
    if rig_config_json is not None:
        rig_path = Path(rig_config_json)
        rig_raw, rig_payload = read_bounded_json_object(
            rig_path, "opt-in benchtop rig config JSON", max_bytes=MAX_JSON_BYTES
        )
        preloaded_rig = _parse_rig_config_override(rig_payload)
        _record_opt_in("rig_config_json", rig_path, rig_raw)

    preloaded_csv: tuple[Path, dict[str, object]] | None = None
    if mcl_csv is not None:
        csv_path = Path(mcl_csv)
        csv_raw, raw_rows = read_bounded_csv_rows(
            csv_path,
            "opt-in benchtop MCL CSV",
            set(mcl.MCL_CSV_REQUIRED_COLUMNS),
            optional_cols=set(mcl.MCL_CSV_OPTIONAL_COLUMNS),
            max_bytes=MAX_CSV_BYTES,
            max_rows=MAX_CSV_ROWS,
        )
        parsed_csv = mcl.parse_mcl_telemetry_rows(raw_rows, label="opt-in benchtop MCL CSV")
        preloaded_csv = (csv_path, parsed_csv)
        _record_opt_in("mcl_csv", csv_path, csv_raw)

    # 3. Execute clean-checkout non-biological MCL studies & 6-gate verification suite
    ref_rig = mcl.MCLRigConfig()
    syn_nom_rows = mcl.generate_synthetic_benchtop_csv_rows(ref_rig, fouling_scale=1.0, f_shunt=0.0)
    syn_nom_audit = mcl.audit_mcl_telemetry_run(
        mcl.parse_mcl_telemetry_rows(syn_nom_rows, label="synthetic_nominal_mcl"),
        rig=ref_rig,
        run_label="synthetic_nominal_mcl",
    )
    syn_disc_rows = mcl.generate_synthetic_benchtop_csv_rows(
        ref_rig, fouling_scale=0.35, f_shunt=0.35, noise_seed=20270199
    )
    syn_disc_audit = mcl.audit_mcl_telemetry_run(
        mcl.parse_mcl_telemetry_rows(syn_disc_rows, label="synthetic_fouled_shunt_mcl"),
        rig=ref_rig,
        run_label="synthetic_fouled_shunt_mcl",
    )
    study_a = mcl.run_probe_lag_deadtime_study(ref_rig)
    study_b = mcl.run_t29_common_cause_fault_study(ref_rig)
    study_c = mcl.run_m15_continuity_fault_study(ref_rig)
    verification_suite = mcl.run_mcl_verification_suite(
        t38_cfg,
        lag_study=study_a,
        t29_study=study_b,
        m15_study=study_c,
        synthetic_nominal_audit=syn_nom_audit,
        synthetic_discrepant_audit=syn_disc_audit,
    )

    opt_in_audit: dict[str, object] | None = None
    if preloaded_csv is not None:
        csv_path, parsed_csv = preloaded_csv
        opt_in_audit = mcl.audit_mcl_telemetry_run(
            parsed_csv,
            rig=preloaded_rig,
            calibration=preloaded_cal,
            run_label=csv_path.stem,
        )

    any_opt_in = bool(opt_in_manifest)
    execution_mode = "opt_in_benchtop_telemetry" if any_opt_in else "clean_checkout_non_biological_mcl"
    opt_flags = {
        "opt_in_mcl_csv_supplied": mcl_csv is not None,
        "opt_in_calibration_json_supplied": calibration_json is not None,
        "opt_in_rig_config_json_supplied": rig_config_json is not None,
    }

    tracked_manifest = {
        "benchtop_mcl_phantom_v1_schematic": {
            "path": PHANTOM_SCHEMATIC_REL.as_posix(),
            "size_bytes": len(phantom_raw),
            "sha256": sha256(phantom_raw),
        },
        "t38_ovine_observability_fixture": {
            "path": T38_FIXTURE_REL.as_posix(),
            "size_bytes": len(t38_raw),
            "sha256": sha256(t38_raw),
        },
    }
    input_manifest = {
        "schema_version": 1,
        "benchmark": RESULT_KIND,
        "mode": execution_mode,
        "tracked_inputs": tracked_manifest,
        "opt_in_external_inputs": opt_in_manifest,
    }

    top_prov, meta_prov = build_d29_provenance(
        species_and_material_scope=(
            "Non-biological benchtop mock circulation loop (water and 38 wt% aqueous glycerol "
            "blood-analog, Hb = 0 g/dL) with read-only Module 3A/3B/3C engine verification; "
            "zero biological material, zero animal or human experiments"
        ),
        developmental_stage="non_biological_benchtop_mock_loop_engineering_verification",
        execution_mode=execution_mode,
        artifacts_directory_consulted=artifacts_consulted,
        credits=[
            "NIST Chemistry WebBook / IAPWS water thermophysical reference properties",
            "Cheng (2008) Ind Eng Chem Res 47:3285-3288 aqueous glycerol viscosity/density formula",
            "Sander (2015) Atmos Chem Phys 15:4399-4981 Henry's law O2/CO2 solubility constants",
            "ISO 7199 & ASTM F1841 non-clinical gas-exchanger / mock-loop engineering testing concepts",
        ],
        extra_guardrails={
            "scope": mcl.SCOPE_NON_BIOLOGICAL,
            "biological_measurements": False,
            "all_prices_null": True,
            "price_totals_computed": False,
            "simulation_only": not any_opt_in,
            "oracle_ground_truth_available_in_deployment": False,
        },
    )

    fluid_table = {
        fid: {
            "fluid_id": fl.fluid_id,
            "temperature_ref_c": fl.temperature_ref_c,
            "density_kg_m3": fl.density_kg_m3,
            "viscosity_Pa_s": fl.viscosity_Pa_s,
            "alpha_o2_mL_dL_mmHg": fl.alpha_o2_mL_dL_mmHg,
            "alpha_co2_mL_dL_mmHg": fl.alpha_co2_mL_dL_mmHg,
            "hemoglobin_g_per_dL": fl.hemoglobin_g_per_dL,
            "non_biological": fl.non_biological,
        }
        for fid, fl in mcl.MCL_FLUID_PROFILES.items()
    }

    report: dict[str, object] = {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        "benchmark_id": "module_3d_non_biological_mcl_benchtop_bridge",
        "scope": mcl.SCOPE_NON_BIOLOGICAL,
        "biological_measurements": False,
        "all_prices_null": True,
        "price_totals_computed": False,
        "oracle_ground_truth_available_in_deployment": False,
        **top_prov,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "working_fluid_profiles": fluid_table,
        "phantom_schematic_audit": phantom_audit,
        "verification_suite": verification_suite,
        "synthetic_m22_roundtrip": {
            "nominal_consistent": syn_nom_audit,
            "fouled_shunt_discrepant": syn_disc_audit,
        },
        "study_a_probe_lag_deadtime": study_a,
        "study_b_t29_common_cause_actuator": study_b,
        "study_c_m15_continuity": study_c,
        "opt_in_benchtop_audit": opt_in_audit,
        **opt_flags,
    }

    disc_rows = [
        _discrepancy_row(syn_nom_audit, "clean_checkout_synthetic"),
        _discrepancy_row(syn_disc_audit, "clean_checkout_synthetic"),
    ]
    if opt_in_audit is not None:
        disc_rows.append(_discrepancy_row(opt_in_audit, "opt_in_benchtop_csv"))
    fault_rows = _build_fault_matrix_rows(study_a, study_b, study_c)

    input_manifest_raw = json_bytes(input_manifest)
    files: dict[str, bytes] = {
        "input_manifest.json": input_manifest_raw,
        "benchtop_mcl_report.json": json_bytes(report),
        "mcl_discrepancy_summary.csv": csv_bytes(list(DISCREPANCY_CSV_COLUMNS), disc_rows),
        "mcl_fault_injection_matrix.csv": csv_bytes(list(FAULT_MATRIX_CSV_COLUMNS), fault_rows),
        "REPORT.md": _render_report_md(report).encode("utf-8"),
    }
    if RESULT_KIND not in D29_BENCHMARK_SPECS:
        files["reproduction_plan.json"] = json_bytes(
            _fallback_reproduction_plan(files=files, opt_in_active=any_opt_in, opt_flags=opt_flags)
        )

    metadata = {
        **meta_prov,
        **opt_flags,
        "scope": mcl.SCOPE_NON_BIOLOGICAL,
        "biological_measurements": False,
        "all_prices_null": True,
        "price_totals_computed": False,
        "oracle_ground_truth_available_in_deployment": False,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "n_verification_gates": len(mcl.MCL_VERIFICATION_CHECK_IDS),
        "n_working_fluids": len(mcl.MCL_FLUID_PROFILES),
        "n_discrepancy_runs": len(disc_rows),
        "n_fault_matrix_rows": len(fault_rows),
    }

    receipt = publish_bundle(
        output,
        kind=RESULT_KIND,
        input_raw=input_manifest_raw,
        files=files,
        metadata=metadata,
    )
    if not verification_suite["all_passed"]:
        raise VerificationGateError(
            "Benchtop MCL audit verification gate(s) failed: "
            + ", ".join(verification_suite["failed_cases"])
            + f" (bundle published for diagnosis at {output})"
        )
    return receipt


benchtop_mcl_audit = run_benchtop_mcl_audit
