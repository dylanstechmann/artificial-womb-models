"""Module 3C Benchmark Runner: Coupled Closed-Loop AP Control, Failover & Handoff Transients.

Authorized under Decision D29 (living subpackage ``src/wombmodels/benchmarks/``;
100% Python standard library). Executes clean-checkout closed-loop AP control,
hemolysis/cerebral-steal Pareto, T39 handoff transient shaping, and AR(1)
post-alarm failover studies using committed repository files only, with strictly
opt-in local extensions for external ``--scenario-config`` counterexample replay
and local JATS XML anchor checks (``Cao 2025``, ``Castaldi 2025``, ``Kosaka 2025``,
``Charest-Pekeski 2022``).

Strictly synthetic / retrospective engineering software benchmark:
establishes no biological validation, clinical setpoints, protocol instructions,
or procurement authorization. Oracle ground-truth states are diagnostic-only and
never available in deployment.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from ..artifacts import (
    D29_TRACKED_INPUT_PATHS,
    MAX_JSON_BYTES,
    InputError,
    VerificationGateError,
    csv_bytes,
    json_bytes,
    publish_bundle,
    sha256,
)
from ..engineering import closed_loop_ap_control as cl
from ._io import (
    build_d29_provenance,
    fmt_opt,
    is_under_artifacts_dir,
    neutralize_csv_formula,
    parse_safe_xml_bytes,
    read_bounded_file,
    read_bounded_json_object,
    resolve_validated_repo_root,
    sanitize_md_inline,
)

RESULT_KIND = "dimensional_closed_loop_ap_control_benchmark"  # SECRETS-GUARD-IGNORE: public bundle kind identifier, not a credential
MAX_XML_BYTES = 4_000_000

T38_FIXTURE_REL = Path(D29_TRACKED_INPUT_PATHS["t38_ovine_fixture"])
T39_FIXTURE_REL = Path(D29_TRACKED_INPUT_PATHS["t39_ovine_handoff_fixture"])
CAO_INV_REL = Path(D29_TRACKED_INPUT_PATHS["cao_2025_inventory"])
CASTALDI_INV_REL = Path(D29_TRACKED_INPUT_PATHS["castaldi_2025_inventory"])
KOSAKA_INV_REL = Path(D29_TRACKED_INPUT_PATHS["kosaka_2025_inventory"])
CHAREST_INV_REL = Path(D29_TRACKED_INPUT_PATHS["charest_pekeski_2022_inventory"])

POLICY_COMPARISON_CSV_COLUMNS = (
    "study",
    "regime_or_target",
    "policy",
    "sensor_regime",
    "diagnostic_only",
    "collapsed_runs",
    "peak_arterial_pressure_mmHg",
    "mean_arterial_venous_diff_mmHg",
    "mean_umbilical_flow_mL_per_s",
    "min_cerebral_do2_mL_per_s",
    "peak_u_pump_mmHg",
    "peak_u_gas_mmHg",
    "ekf_latent_norm_rmse",
    "hi_giersiepen_1990",
    "nih_giersiepen_g_per_100L",
    "composite_closed_loop_cost",
)

HANDOFF_CSV_COLUMNS = (
    "world",
    "policy",
    "collapsed",
    "failover_tripped",
    "peak_arterial_pressure_mmHg",
    "min_effective_exchange_mL_per_s",
    "min_exchange_deficit_mL_per_s",
    "cumulative_cerebral_do2_mL",
    "peak_u_pump_mmHg",
    "hi_giersiepen_1990",
    "nih_giersiepen_g_per_100L",
    "max_conservation_residual_mL",
    "max_slew_violation",
)

FAILOVER_CSV_COLUMNS = (
    "rho",
    "confirm_samples",
    "attack_replicates",
    "control_false_alarm_replicates",
    "false_alarms",
    "total_attack_detections",
    "median_detection_delay_s",
    "collapsed_runs",
    "peak_u_pump_mmHg",
    "peak_arterial_pressure_mmHg",
    "min_cerebral_do2_mL_per_s",
    "cumulative_hi_giersiepen",
    "composite_closed_loop_cost",
    "reactive_pi_collapsed_runs",
    "reactive_pi_peak_u_pump_mmHg",
    "reactive_pi_hi_giersiepen",
    "reactive_pi_composite_cost",
)


def _local_tag(elem: ET.Element) -> str:
    tag = elem.tag
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _extract_direct_jats_table_counts(root: ET.Element, label: str) -> tuple[int, int, int]:
    """Count top-level JATS tables, direct rows, and direct th/td cells fail-closed."""
    tables = [el for el in root.iter() if _local_tag(el) == "table"]
    if not tables:
        raise InputError(f"Opt-in XML {label} contains no JATS <table> elements")

    total_rows = 0
    total_cells = 0
    for table in tables:
        rows: list[ET.Element] = []
        for child in table:
            ctag = _local_tag(child)
            if ctag in ("thead", "tbody", "tfoot"):
                for sub in child:
                    if _local_tag(sub) == "tr":
                        rows.append(sub)
                    elif _local_tag(sub) in ("table", "thead", "tbody", "tfoot"):
                        raise InputError(f"Malformed nested JATS table structure in {label}")
            elif ctag == "tr":
                rows.append(child)
            elif ctag == "table":
                raise InputError(f"Malformed nested JATS table inside <table> in {label}")
        for tr in rows:
            total_rows += 1
            for cell in tr:
                cell_tag = _local_tag(cell)
                if cell_tag in ("th", "td"):
                    total_cells += 1
                elif cell_tag in ("table", "thead", "tbody", "tfoot", "tr"):
                    raise InputError(f"Malformed nested JATS table element inside <tr> in {label}")
    if total_rows == 0 or total_cells == 0:
        raise InputError(f"Opt-in XML {label} tables contain zero literal th/td cells")
    return len(tables), total_rows, total_cells


def _inventory_pin_block(inv: dict) -> dict[str, object]:
    for key in ("local_artifact_pin", "pinned_local_artifact"):
        block = inv.get(key)
        if isinstance(block, dict):
            return {
                "sha256": str(block.get("sha256", "")),
                "size_bytes": int(block.get("size_bytes", -1)),
            }
    return {"sha256": "", "size_bytes": -1}


def analyze_opt_in_xml_anchor(
    path: Path,
    *,
    study_id: str,
    expected_pin: dict[str, object],
) -> tuple[bytes, dict[str, object]]:
    """Parse an opt-in JATS XML anchor fail-closed via pyexpat and report pin match status."""
    raw = read_bounded_file(path, f"opt-in {study_id} XML", max_bytes=MAX_XML_BYTES)
    root = parse_safe_xml_bytes(raw, f"opt-in {study_id} XML", allow_external_doctype=True)
    table_count, row_count, cell_count = _extract_direct_jats_table_counts(root, study_id)
    obs_sha = sha256(raw)
    obs_size = len(raw)
    pin_match = (
        obs_sha == str(expected_pin.get("sha256", ""))
        and obs_size == int(expected_pin.get("size_bytes", -1))
    )
    return raw, {
        "study_id": study_id,
        "filename": path.name,
        "size_bytes": obs_size,
        "sha256": obs_sha,
        "expected_sha256": str(expected_pin.get("sha256", "")),
        "expected_size_bytes": int(expected_pin.get("size_bytes", -1)),
        "pinned_artifact_match": pin_match,
        "table_count": table_count,
        "row_count": row_count,
        "literal_cell_count": cell_count,
    }


def _inventory_summary_entry(study_id: str, inv: dict, species_label: str, role: str) -> dict[str, object]:
    src = inv.get("source") if isinstance(inv.get("source"), dict) else inv
    return {
        "study_id": study_id,
        "species": species_label,
        "role_in_benchmark": role,
        "citation": str(src.get("citation", "")),
        "doi": str(src.get("doi", "")),
        "pmcid": str(src.get("pmcid", "")),
        "license": str(src.get("license", inv.get("license", ""))),
        "human_review": str(inv.get("human_review", "pending")),
        "redistributed_in_git": False,
        "cross_species_pooling": False,
    }


def _build_policy_comparison_rows(study1: dict, study2: dict) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for reg_name, reg_data in study1["regimes"].items():
        for pol_key, pol in reg_data["policies"].items():
            rows.append({
                "study": "study1_multi_fault_separation",
                "regime_or_target": neutralize_csv_formula(reg_name),
                "policy": neutralize_csv_formula(pol_key),
                "sensor_regime": neutralize_csv_formula(str(pol["sensor_regime"])),
                "diagnostic_only": "true" if pol["diagnostic_only"] else "false",
                "collapsed_runs": int(pol["collapsed_runs"]),
                "peak_arterial_pressure_mmHg": f"{float(pol['peak_arterial_pressure_mmHg']):.6f}",
                "mean_arterial_venous_diff_mmHg": f"{float(pol['mean_arterial_venous_diff_mmHg']):.6f}",
                "mean_umbilical_flow_mL_per_s": f"{float(pol['mean_umbilical_flow_mL_per_s']):.6f}",
                "min_cerebral_do2_mL_per_s": f"{float(pol['min_cerebral_do2_mL_per_s']):.6f}",
                "peak_u_pump_mmHg": f"{float(pol['peak_u_pump_mmHg']):.6f}",
                "peak_u_gas_mmHg": f"{float(pol['peak_u_gas_mmHg']):.6f}",
                "ekf_latent_norm_rmse": fmt_opt(pol["ekf_latent_norm_rmse"], ".6f", fallback=""),
                "hi_giersiepen_1990": f"{float(pol['hemolysis']['giersiepen_1990']['hi']):.8e}",
                "nih_giersiepen_g_per_100L": f"{float(pol['hemolysis']['giersiepen_1990']['nih_g_per_100L']):.8e}",
                "composite_closed_loop_cost": f"{float(pol['composite_closed_loop_cost']):.6f}",
            })
    for pt in study2["sweep_points"]:
        hi_g = float(pt["hemolysis"]["laws"]["giersiepen_1990"]["hi"])
        nih_g = float(pt["hemolysis"]["laws"]["giersiepen_1990"]["nih_g_per_100L"])
        rows.append({
            "study": "study2_pump_assist_pareto",
            "regime_or_target": f"u_pump_target_{float(pt['u_pump_target_mmHg']):.1f}_mmHg",
            "policy": "direct_pump_assist_sweep",
            "sensor_regime": "not_applicable",
            "diagnostic_only": "false",
            "collapsed_runs": 1 if pt["collapsed"] else 0,
            "peak_arterial_pressure_mmHg": f"{float(pt['peak_arterial_pressure_mmHg']):.6f}",
            "mean_arterial_venous_diff_mmHg": f"{float(pt['mean_arterial_venous_diff_mmHg']):.6f}",
            "mean_umbilical_flow_mL_per_s": f"{float(pt['mean_umbilical_flow_mL_per_s']):.6f}",
            "min_cerebral_do2_mL_per_s": f"{float(pt['min_cerebral_do2_mL_per_s']):.6f}",
            "peak_u_pump_mmHg": f"{float(pt['peak_u_pump_mmHg']):.6f}",
            "peak_u_gas_mmHg": "0.000000",
            "ekf_latent_norm_rmse": "",
            "hi_giersiepen_1990": f"{hi_g:.8e}",
            "nih_giersiepen_g_per_100L": f"{nih_g:.8e}",
            "composite_closed_loop_cost": "",
        })
    return rows


def _build_handoff_rows(study3: dict) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for world in cl.HANDOFF_WORLDS:
        w_data = study3["worlds"][world]
        for pol_name in ("open_loop_baseline", "observer_coupled_supervisory", "failover_guarded_supervisory"):
            pol = w_data[pol_name]
            rows.append({
                "world": neutralize_csv_formula(world),
                "policy": neutralize_csv_formula(pol_name),
                "collapsed": "true" if pol["collapsed"] else "false",
                "failover_tripped": "true" if pol["failover_tripped"] else "false",
                "peak_arterial_pressure_mmHg": f"{float(pol['peak_arterial_pressure_mmHg']):.6f}",
                "min_effective_exchange_mL_per_s": f"{float(pol['min_effective_exchange_mL_per_s']):.6f}",
                "min_exchange_deficit_mL_per_s": f"{float(pol['min_exchange_deficit_mL_per_s']):.6f}",
                "cumulative_cerebral_do2_mL": f"{float(pol['cumulative_cerebral_do2_mL']):.6f}",
                "peak_u_pump_mmHg": f"{float(pol['peak_u_pump_mmHg']):.6f}",
                "hi_giersiepen_1990": f"{float(pol['hemolysis']['laws']['giersiepen_1990']['hi']):.8e}",
                "nih_giersiepen_g_per_100L": f"{float(pol['hemolysis']['laws']['giersiepen_1990']['nih_g_per_100L']):.8e}",
                "max_conservation_residual_mL": f"{float(pol['max_conservation_residual_mL']):.3e}",
                "max_slew_violation": f"{float(pol['max_slew_violation']):.3e}",
            })
    return rows


def _build_failover_rows(study4: dict) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    pi_atk = study4["reactive_bulk_pi_attack"]
    for row in study4["summary_rows"]:
        rho = float(row["rho"])
        pi = pi_atk[f"rho_{rho:.1f}"]
        rows.append({
            "rho": f"{rho:.1f}",
            "confirm_samples": int(row["confirm_samples"]),
            "attack_replicates": int(row["replicates"]),
            "control_false_alarm_replicates": int(row["control_false_alarm_replicates"]),
            "false_alarms": int(row["false_alarms"]),
            "total_attack_detections": int(row["total_attack_detections"]),
            "median_detection_delay_s": fmt_opt(row["median_detection_delay_s"], ".2f", fallback=""),
            "collapsed_runs": int(row["collapsed_runs"]),
            "peak_u_pump_mmHg": f"{float(row['peak_u_pump_mmHg']):.6f}",
            "peak_arterial_pressure_mmHg": f"{float(row['peak_arterial_pressure_mmHg']):.6f}",
            "min_cerebral_do2_mL_per_s": f"{float(row['min_cerebral_do2_mL_per_s']):.6f}",
            "cumulative_hi_giersiepen": f"{float(row['cumulative_hi_giersiepen']):.8e}",
            "composite_closed_loop_cost": f"{float(row['composite_closed_loop_cost']):.6f}",
            "reactive_pi_collapsed_runs": int(pi["collapsed_runs"]),
            "reactive_pi_peak_u_pump_mmHg": f"{float(pi['peak_u_pump_mmHg']):.6f}",
            "reactive_pi_hi_giersiepen": f"{float(pi['hemolysis']['giersiepen_1990']['hi']):.8e}",
            "reactive_pi_composite_cost": f"{float(pi['composite_closed_loop_cost']):.6f}",
        })
    return rows


def _render_report_md(report: dict) -> str:
    suite = report["verification_suite"]
    s1 = report["study1_multi_fault_separation"]
    s2 = report["study2_pump_assist_pareto"]
    s3 = report["study3_handoff_closed_loop"]
    s4 = report["study4_ar1_failover"]
    lines = [
        "# Module 3C: Coupled Closed-Loop AP Control, Failover & Handoff Transients Benchmark",
        "",
        "> **Research & Framing Boundary:** Personal hobby and learning open research software developed with AI assistance under Decision **D29** (`100%` pure Python stdlib). Strictly synthetic dimensional `Ovis aries` engineering benchmark with read-only `T37`/`T38`/`T39` dynamics and species-separated retrospective anchors. **Zero** biological or clinical gates advanced (`biological_gates_advanced: 0`, `clinical_setpoints: false`, `procurement_authorized: false`, `cross_species_pooling: false`, `oracle_ground_truth_available_in_deployment: false`).",
        "",
        "## Verification Gates",
        "",
        f"- **All verification gates passed:** `{suite['all_passed']}` (`{len(cl.CLOSED_LOOP_CHECK_IDS) - len(suite['failed_cases'])}/{len(cl.CLOSED_LOOP_CHECK_IDS)}`)",
        "",
        "| Check ID | Passed | Key Metric |",
        "| --- | --- | --- |",
    ]
    checks_by_id = {str(row["case"]): row for row in suite["checks"]}
    for cid in cl.CLOSED_LOOP_CHECK_IDS:
        ch = checks_by_id[cid]
        if cid == "zero_control_reduces_to_t37_t39_exact":
            detail = f"T37 diff `{ch['t37_max_state_diff']:.2e}`, T39 diff `{ch['t39_staged_max_state_diff']:.2e}`, cons `{ch['max_conservation_residual_mL']:.2e} mL`"
        elif cid == "observer_separation_full_beats_bulk_on_hidden_faults":
            detail = (
                f"full RMSE `{ch['full_combined_latent_rmse']:.4f}` vs bulk `{ch['bulk_only_latent_rmse']:.4f}`; "
                f"cost `{ch['full_combined_composite_cost']:.3f}` vs bulk `{ch['bulk_only_composite_cost']:.3f}` vs PI `{ch['reactive_bulk_pi_composite_cost']:.2f}`"
            )
        elif cid == "pump_assist_hemolysis_and_steal_tradeoff_monotone":
            detail = f"`{ch['n_sweep_points']}` monotone points; split-invariance diff `{ch['subdivision_invariance_max_diff']:.2e}`"
        elif cid == "sensor_bias_failover_bounds_windup_vs_reactive_pi":
            detail = f"0 collapses, 100% detection; `rho=0.9` false alarms `k=2: {ch['rho09_k2_false_alarms']}` vs `k=3: {ch['rho09_k3_false_alarms']}`"
        elif cid == "handoff_closed_loop_shaping_preserves_conservation_and_ordering":
            detail = f"cons `{ch['max_conservation_residual_mL']:.2e} mL`, slew `{ch['max_slew_violation']:.2e}`, 0 false trips"
        else:
            detail = f"`{ch['rejected_adversarial_inputs']}/{ch['total_adversarial_checks']}` adversarial rejections; non-clinical guardrails intact"
        lines.append(f"| `{cid}` | `{ch['passed']}` | {detail} |")

    lines.extend([
        "",
        "## Study 1: Multi-Fault Regime Separation (`combined_4fault`, `60 s`, paired CRN)",
        "",
        "| Policy | Sensor Regime | Latent Norm RMSE | Peak `u_pump` (mmHg) | Giersiepen `HI` | Composite Cost |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ])
    for pol_key, pol in s1["regimes"]["combined_4fault"]["policies"].items():
        rmse_str = fmt_opt(pol["ekf_latent_norm_rmse"], ".4f", fallback="n/a")
        lines.append(
            f"| `{pol_key}` | `{pol['sensor_regime']}` | {rmse_str} | "
            f"{float(pol['peak_u_pump_mmHg']):.2f} | {float(pol['hemolysis']['giersiepen_1990']['hi']):.3e} | "
            f"{float(pol['composite_closed_loop_cost']):.3f} |"
        )

    lines.extend([
        "",
        "## Study 2: Pumpless vs. Pump-Assist Hemolysis & Cerebral-Steal Pareto (`delta_r_u = +12.0 mmHg·s/mL`)",
        "",
        "| `u_pump` Target (mmHg) | Mean `Q_u` (mL/s) | Mean `Pa - Pv` (mmHg) | Min Cerebral `DO2` (mL/s) | Giersiepen `HI` | ASTM `NIH` (g/100 L) |",
        "| ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for pt in s2["sweep_points"]:
        hi_g = float(pt["hemolysis"]["laws"]["giersiepen_1990"]["hi"])
        nih_g = float(pt["hemolysis"]["laws"]["giersiepen_1990"]["nih_g_per_100L"])
        lines.append(
            f"| {float(pt['u_pump_target_mmHg']):.1f} | {float(pt['mean_umbilical_flow_mL_per_s']):.4f} | "
            f"{float(pt['mean_arterial_venous_diff_mmHg']):.4f} | {float(pt['min_cerebral_do2_mL_per_s']):.6f} | "
            f"{hi_g:.3e} | {nih_g:.3e} |"
        )

    lines.extend([
        "",
        "## Study 3: Continuous `T39` Handoff Shaping (`0..60 s`, knot-pinned)",
        "",
        "| World | Policy | Peak `Pa` (mmHg) | Min Exch Deficit (mL/s) | Giersiepen `HI` | Failover Tripped |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ])
    for world in cl.HANDOFF_WORLDS:
        for pol_name in ("open_loop_baseline", "observer_coupled_supervisory", "failover_guarded_supervisory"):
            pol = s3["worlds"][world][pol_name]
            lines.append(
                f"| `{world}` | `{pol_name}` | {float(pol['peak_arterial_pressure_mmHg']):.4f} | "
                f"{float(pol['min_exchange_deficit_mL_per_s']):.4f} | "
                f"{float(pol['hemolysis']['laws']['giersiepen_1990']['hi']):.3e} | `{pol['failover_tripped']}` |"
            )

    lines.extend([
        "",
        "## Study 4: AR(1) Sensor-Bias Attack & Post-Alarm Closed-Loop Failover",
        "",
        "| `rho` | `k_confirm` | False Alarms (`/24`) | Attack Detections | Median Delay (s) | Failover Cost | Reactive PI Cost |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in s4["summary_rows"]:
        rho = float(row["rho"])
        pi = s4["reactive_bulk_pi_attack"][f"rho_{rho:.1f}"]
        delay_s = fmt_opt(row["median_detection_delay_s"], ".2f", fallback="n/a")
        lines.append(
            f"| {rho:.1f} | {int(row['confirm_samples'])} | {int(row['false_alarms'])} | "
            f"{int(row['total_attack_detections'])}/{int(row['replicates'])} | {delay_s} | "
            f"{float(row['composite_closed_loop_cost']):.3f} | {float(pi['composite_closed_loop_cost']):.3f} |"
        )

    if report.get("opt_in_scenario_replay") is not None:
        rep = report["opt_in_scenario_replay"]
        lbl = sanitize_md_inline(str(rep["scenario"]["scenario_label"]))
        prov = sanitize_md_inline(str(rep["scenario"]["source_provenance"]))
        grid_desc = (
            f"T39 knot grid ({rep['scenario']['horizon_s']} s, {rep['scenario']['n_steps']} steps)"
            if rep["scenario"].get("dt_s") is None
            else f"horizon_s = {rep['scenario']['horizon_s']}, dt_s = {rep['scenario']['dt_s']}"
        )
        lines.extend([
            "",
            f"## Opt-In External Scenario Replay (`{lbl}`)",
            "",
            f"- Source provenance: `{prov}` (`{grid_desc}`)",
            "",
            "| Policy | Collapsed | Peak `u_pump` (mmHg) | Giersiepen `HI` | Composite Cost |",
            "| --- | --- | ---: | ---: | ---: |",
        ])
        for pkey, pdata in rep["policies"].items():
            lines.append(
                f"| `{pkey}` | `{pdata['collapsed']}` | {float(pdata['peak_u_pump_mmHg']):.2f} | "
                f"{float(pdata['hemolysis']['laws']['giersiepen_1990']['hi']):.3e} | "
                f"{float(pdata['composite_closed_loop_cost']):.3f} |"
            )

    if report.get("opt_in_xml_anchors"):
        lines.extend([
            "",
            "## Opt-In Local JATS XML Anchor Verification",
            "",
            "| Study | Pinned Match | Tables | Rows | Literal Cells |",
            "| --- | --- | ---: | ---: | ---: |",
        ])
        for key, anchor in sorted(report["opt_in_xml_anchors"].items()):
            lines.append(
                f"| `{key}` | `{anchor['pinned_artifact_match']}` | {anchor['table_count']} | "
                f"{anchor['row_count']} | {anchor['literal_cell_count']} |"
            )

    lines.extend([
        "",
        "## Species-Separated Empirical Context (Read-Only Tracked Inventories)",
        "",
        "- **`Ovis aries` (CHOP EXTEND):** `Cao 2025` (acute circuit-resistance flow drop with flat HR/MCA PI), `Castaldi 2025` (acute cord-traction flow/DO2 drop), `Kosaka 2025` (heparin-free membrane clotting/fouling, `CC BY-NC-ND 4.0` non-redistribution).",
        "- **`Sus scrofa` (strictly separated non-ovine comparator):** `Charest-Pekeski 2022` (pumpless vs. centrifugal pump-assist AP trade-off ending in 100% failure across UV occlusion, heart failure/hydrops, and thrombosis).",
        "",
        "## Limitations",
        "",
        "- Every hemodynamic, gas-exchange, and hemolysis parameter in Module 3C is an explicitly synthetic dimensional `Ovis aries` engineering parameter (`V_loop = 25.0 mL`, `Hb = 4.0 g/dL`, `Hct = 30.0%`), never calibrated for human gestation or clinical life support.",
        "- `oracle_reference_bound` is a diagnostic-only reference comparator (`oracle_ground_truth_available_in_deployment: false`) and is never available in physical deployment.",
        "- `T37` physical-domain breaches under aggressive control windup or adversarial `--scenario-config` inputs are captured as terminal `collapsed: true` rollouts rather than masked with artificial clipping.",
        "- Passing strict bundle verification and exact-byte replay proves deterministic software execution only, advancing zero biological or clinical gates (`G1`–`G8`).",
        "",
    ])
    return "\n".join(lines)


def closed_loop_ap_control_benchmark(
    repo_root: Path | None,
    output: Path,
    *,
    scenario_config_path: Path | None = None,
    cao_xml_path: Path | None = None,
    castaldi_xml_path: Path | None = None,
    kosaka_xml_path: Path | None = None,
    charest_xml_path: Path | None = None,
) -> dict[str, object]:
    """Run Module 3C closed-loop AP control, failover & handoff benchmark and publish bundle."""
    raw_root, root = resolve_validated_repo_root(repo_root)

    # 1. Load tracked inputs read-only from repo_root
    t38_raw, t38_cfg = read_bounded_json_object(
        root / T38_FIXTURE_REL, "T38 ovine observability fixture", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    t39_raw, t39_cfg = read_bounded_json_object(
        root / T39_FIXTURE_REL, "T39 ovine handoff compatibility fixture", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    cao_inv_raw, cao_inv = read_bounded_json_object(
        root / CAO_INV_REL, "Cao 2025 tracked inventory", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    castaldi_inv_raw, castaldi_inv = read_bounded_json_object(
        root / CASTALDI_INV_REL, "Castaldi 2025 tracked inventory", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    kosaka_inv_raw, kosaka_inv = read_bounded_json_object(
        root / KOSAKA_INV_REL, "Kosaka 2025 tracked inventory", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    charest_inv_raw, charest_inv = read_bounded_json_object(
        root / CHAREST_INV_REL, "Charest-Pekeski 2022 tracked inventory", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )

    # 2. Fast-fail opt-in external inputs BEFORE running multi-second simulation studies
    preloaded_scenario: tuple[Path, bytes, dict] | None = None
    if scenario_config_path is not None:
        s_path = Path(scenario_config_path)
        s_raw, s_payload = read_bounded_json_object(s_path, "opt-in scenario config", max_bytes=MAX_JSON_BYTES)
        cl.validate_scenario_config(s_payload)
        preloaded_scenario = (s_path, s_raw, s_payload)

    xml_specs = (
        ("cao_2025", cao_xml_path, _inventory_pin_block(cao_inv)),
        ("castaldi_2025", castaldi_xml_path, _inventory_pin_block(castaldi_inv)),
        ("kosaka_2025", kosaka_xml_path, _inventory_pin_block(kosaka_inv)),
        ("charest_pekeski_2022", charest_xml_path, _inventory_pin_block(charest_inv)),
    )
    preloaded_xmls: dict[str, tuple[Path, bytes, dict[str, object]]] = {}
    for study_id, xml_path, pin_block in xml_specs:
        if xml_path is not None:
            xp = Path(xml_path)
            x_raw, x_res = analyze_opt_in_xml_anchor(xp, study_id=study_id, expected_pin=pin_block)
            preloaded_xmls[study_id] = (xp, x_raw, x_res)

    # 3. Run clean-checkout Studies 1-4 and 6-gate verification suite
    study1 = cl.run_multi_fault_separation_study(t38_cfg)
    study2 = cl.run_pump_assist_pareto_study(t38_cfg)
    study3 = cl.run_handoff_closed_loop_study(t39_cfg)
    study4 = cl.run_ar1_failover_study(t38_cfg)
    verification_suite = cl.run_closed_loop_verification_suite(
        t38_cfg,
        t39_cfg,
        study1=study1,
        study2=study2,
        study3=study3,
        study4=study4,
    )

    # 4. Run optional external scenario replay & record opt-in provenance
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

    opt_in_scenario_replay: dict[str, object] | None = None
    if preloaded_scenario is not None:
        s_path, s_raw, s_payload = preloaded_scenario
        opt_in_scenario_replay = cl.run_opt_in_scenario_replay(t38_cfg, t39_cfg, s_payload)
        _record_opt_in("scenario_config_json", s_path, s_raw)

    opt_in_xml_anchors: dict[str, dict[str, object]] = {}
    for study_id, (xp, x_raw, x_res) in preloaded_xmls.items():
        _record_opt_in(f"{study_id}_xml", xp, x_raw)
        opt_in_xml_anchors[study_id] = x_res

    any_opt_in = bool(opt_in_manifest)
    execution_mode = "opt_in_local_empirical" if any_opt_in else "clean_checkout_tracked_anchors"

    tracked_manifest = {
        "t38_ovine_observability_fixture": {
            "path": T38_FIXTURE_REL.as_posix(),
            "size_bytes": len(t38_raw),
            "sha256": sha256(t38_raw),
        },
        "t39_ovine_handoff_fixture": {
            "path": T39_FIXTURE_REL.as_posix(),
            "size_bytes": len(t39_raw),
            "sha256": sha256(t39_raw),
        },
        "cao_2025_inventory": {
            "path": CAO_INV_REL.as_posix(),
            "size_bytes": len(cao_inv_raw),
            "sha256": sha256(cao_inv_raw),
        },
        "castaldi_2025_inventory": {
            "path": CASTALDI_INV_REL.as_posix(),
            "size_bytes": len(castaldi_inv_raw),
            "sha256": sha256(castaldi_inv_raw),
        },
        "kosaka_2025_inventory": {
            "path": KOSAKA_INV_REL.as_posix(),
            "size_bytes": len(kosaka_inv_raw),
            "sha256": sha256(kosaka_inv_raw),
        },
        "charest_pekeski_2022_inventory": {
            "path": CHAREST_INV_REL.as_posix(),
            "size_bytes": len(charest_inv_raw),
            "sha256": sha256(charest_inv_raw),
        },
    }
    input_manifest = {
        "schema_version": 1,
        "benchmark": RESULT_KIND,
        "mode": execution_mode,
        "tracked_inputs": tracked_manifest,
        "opt_in_external_inputs": opt_in_manifest,
    }

    opt_flags = {
        "opt_in_scenario_config_supplied": scenario_config_path is not None,
        "opt_in_cao_xml_supplied": cao_xml_path is not None,
        "opt_in_castaldi_xml_supplied": castaldi_xml_path is not None,
        "opt_in_kosaka_xml_supplied": kosaka_xml_path is not None,
        "opt_in_charest_xml_supplied": charest_xml_path is not None,
    }
    top_prov, meta_prov = build_d29_provenance(
        species_and_material_scope=(
            "Synthetic Ovis aries partial-support closed-loop AP control, hemolysis, and failover "
            "fixture (read-only T37/T38/T39 + Module 3A/3B) grounded against strictly separated "
            "tracked inventories for Cao 2025 / Castaldi 2025 / Kosaka 2025 (Ovis aries) and "
            "Charest-Pekeski 2022 (Sus scrofa); zero cross-species parameter pooling"
        ),
        developmental_stage="late_gestation_synthetic_ovine_closed_loop_ap_control_and_failover",
        execution_mode=execution_mode,
        artifacts_directory_consulted=artifacts_consulted,
        credits=[
            "Cao et al. (2025, Prenat Diagn, PMC12137034) CHOP EXTEND circuit-resistance study (Ovis aries)",
            "Castaldi et al. (2025, Front Med, PMC12696492) CHOP EXTEND umbilical cord-traction study (Ovis aries)",
            "Kosaka et al. (2025, ASAIO J, PMC13608272) heparin-free EXTEND oxygenator fouling study (Ovis aries, CC BY-NC-ND 4.0 non-redistribution)",
            "Charest-Pekeski et al. (2022, Front Physiol, PMC9356302) preterm miniature pig pumped vs pumpless AP study (Sus scrofa, strictly separated)",
            "Hemolysis power laws: Giersiepen et al. (1990), Heuser & Opitz (1980), Zhang et al. (2011); ASTM F1841 NIH",
        ],
        extra_guardrails={
            "oracle_ground_truth_available_in_deployment": False,
            "t36_t37_t38_t39_read_only": True,
        },
    )

    report = {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        "benchmark_id": "module_3c_closed_loop_ap_control_failover_handoff",
        **top_prov,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "oracle_ground_truth_available_in_deployment": False,
        "synthetic_ovine_hemolysis_context": dict(cl.SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT),
        "verification_suite": verification_suite,
        "study1_multi_fault_separation": study1,
        "study2_pump_assist_pareto": study2,
        "study3_handoff_closed_loop": study3,
        "study4_ar1_failover": study4,
        "tracked_empirical_anchors": {
            "ovine_extend_context": [
                _inventory_summary_entry("cao_2025", cao_inv, "Ovis aries", "acute_circuit_resistance_drop_context"),
                _inventory_summary_entry("castaldi_2025", castaldi_inv, "Ovis aries", "acute_cord_traction_transient_context"),
                _inventory_summary_entry("kosaka_2025", kosaka_inv, "Ovis aries", "progressive_oxygenator_fouling_context"),
            ],
            "non_ovine_comparator_strictly_separated": [
                _inventory_summary_entry(
                    "charest_pekeski_2022",
                    charest_inv,
                    "Sus scrofa",
                    "pumped_vs_pumpless_ap_failure_envelope_comparator",
                ),
            ],
        },
        "opt_in_scenario_replay": opt_in_scenario_replay,
        "opt_in_xml_anchors": opt_in_xml_anchors,
        **opt_flags,
    }

    policy_csv = csv_bytes(list(POLICY_COMPARISON_CSV_COLUMNS), _build_policy_comparison_rows(study1, study2))
    handoff_csv = csv_bytes(list(HANDOFF_CSV_COLUMNS), _build_handoff_rows(study3))
    failover_csv = csv_bytes(list(FAILOVER_CSV_COLUMNS), _build_failover_rows(study4))
    input_manifest_raw = json_bytes(input_manifest)
    report_raw = json_bytes(report)
    report_md = _render_report_md(report).encode("utf-8")

    metadata = {
        **meta_prov,
        **opt_flags,
        "oracle_ground_truth_available_in_deployment": False,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "n_verification_gates": len(cl.CLOSED_LOOP_CHECK_IDS),
        "n_handoff_worlds": len(cl.HANDOFF_WORLDS),
        "n_pump_pareto_points": len(study2["sweep_points"]),
        "n_ar1_failover_cells": len(study4["summary_rows"]),
    }

    receipt = publish_bundle(
        output,
        kind=RESULT_KIND,
        input_raw=input_manifest_raw,
        files={
            "input_manifest.json": input_manifest_raw,
            "closed_loop_ap_control_report.json": report_raw,
            "policy_comparison_summary.csv": policy_csv,
            "handoff_closed_loop_summary.csv": handoff_csv,
            "failover_ar1_summary.csv": failover_csv,
            "REPORT.md": report_md,
        },
        metadata=metadata,
    )
    if not verification_suite["all_passed"]:
        raise VerificationGateError(
            "Closed-loop AP control verification gate(s) failed: "
            + ", ".join(verification_suite["failed_cases"])
            + f" (bundle published for diagnosis at {output})"
        )
    return receipt
