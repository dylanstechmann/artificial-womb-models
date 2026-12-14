"""Module 3B Benchmark Runner: Causal State Estimation, EKF/UKF & FIM/CRLB Observability.

Authorized under Decision D29 (living subpackage ``src/wombmodels/benchmarks/``;
100% Python standard library). Executes clean-checkout verification and real
tracked closed-circuit perfusion state estimation using only committed repository
files, with strictly opt-in local extensions for ``Mathiesen 2020`` and
``Villanueva-Baxarias 2025 Dataset_S2.csv``.

Engineering observability and state-estimation software benchmark only:
establishes no biological validation, clinical setpoints, physiological targets,
protocol instructions, or procurement authorization. Oracle ground-truth states
exist only in synthetic validation and are never available in deployment.
"""
from __future__ import annotations

import statistics
from pathlib import Path

from ..artifacts import (
    MAX_JSON_BYTES,
    InputError,
    csv_bytes,
    decode_json,
    json_bytes,
    publish_bundle,
    sha256,
)
from ..engineering import causal_state_estimation as cse
from ._io import (
    build_d29_provenance,
    fmt_opt,
    is_under_artifacts_dir,
    neutralize_csv_formula,
    parse_finite_float,
    preflight_regular_file,
    read_bounded_csv_rows,
    read_bounded_file,
    resolve_repo_root,
    sanitize_md_inline,
)

RESULT_KIND = "dimensional_causal_state_estimation_benchmark"  # SECRETS-GUARD-IGNORE: public bundle kind identifier, not a credential
MAX_DOPPLER_SAMPLES = 5_000

T38_FIXTURE_REL = Path("examples/ovine_observability_fixture.json")
ELIESEN_REL = Path("config/perfusion_observations/eliesen_2024_tofacitinib_table_s3.csv")
MANDELBROT_REL = Path("config/perfusion_observations/mandelbrot_2019_dolutegravir_s1_cached_values.csv")

CROSS_SECTIONAL_CARD_RELS: tuple[tuple[str, Path], ...] = (
    ("peers_2024_extend_table2", Path("config/observations/peers_2024_extend_table2_candidate.json")),
    ("peers_2024_iugr_table2_pilot", Path("config/observations/peers_2024_iugr_table2_pilot_candidate.json")),
    ("usuda_2023_case_table", Path("config/observations/usuda_2023_case_table_candidate.json")),
    ("usuda_2023_terminal_group", Path("config/observations/usuda_2023_terminal_group_candidate.json")),
    ("church_2018_lamb3_transition", Path("config/observations/church_2018_lamb3_transition_candidate.json")),
    ("ollivier_2026_aciclovir", Path("config/observations/ollivier_2026_aciclovir_antipyrine_perfusion_candidate.json")),
)

FIM_CSV_COLUMNS = (
    "dropout_mode",
    "regime",
    "n_channels",
    "active_steps",
    "rank",
    "expected_rank",
    "full_rank",
    "condition_number",
    "min_eigenvalue",
    "max_eigenvalue",
    "crlb_f_shunt",
    "crlb_fouling_scale",
    "crlb_r_cer_share",
    "crlb_delta_r_u",
)

FILTER_CSV_COLUMNS = (
    "domain",
    "dataset_or_scenario",
    "unit_label",
    "filter_kind",
    "mode",
    "all_cov_psd",
    "min_cov_eigenvalue",
    "mean_nis_per_dof",
    "mean_nees_per_dof",
    "primary_rmse",
    "heldout_dropout_rmse",
)

VERIFICATION_CSV_COLUMNS = (
    "check_id",
    "passed",
    "summary_metric",
)


def _load_tracked_json(root: Path, rel: Path, label: str) -> tuple[bytes, dict]:
    path = root / rel
    raw = read_bounded_file(path, label, max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True)
    data = decode_json(raw)
    if not isinstance(data, dict):
        raise InputError(f"Expected JSON object in {label}: {rel.as_posix()}")
    return raw, data


def _load_eliesen_series(root: Path) -> tuple[bytes, list[dict[str, object]], dict[str, object]]:
    path = root / ELIESEN_REL
    required = {
        "measurement_status",
        "measurement_time",
        "value_numeric",
        "unit_role",
        "perfusion_label",
        "compartment",
    }
    raw, rows = read_bounded_csv_rows(
        path,
        "Eliesen 2024 Table S3 CSV",
        required,
        max_rows=2_000,
        repo_root=root,
        root_hint=True,
    )
    by_label: dict[str, dict[float, dict[str, float]]] = {}
    control_pts: list[tuple[float, float]] = []
    for row in rows:
        status = (row.get("measurement_status") or "").strip()
        if status != "reported_numeric":
            continue
        t_min = parse_finite_float(row.get("measurement_time", ""), "Eliesen time_min")
        val = parse_finite_float(row.get("value_numeric", ""), "Eliesen value_numeric")
        role = (row.get("unit_role") or "").strip()
        if role == "no_placenta_system_control":
            control_pts.append((t_min, val))
            continue
        if role != "placenta_perfusion":
            continue
        label = (row.get("perfusion_label") or "").strip()
        comp = (row.get("compartment") or "").strip().lower()
        side = "maternal" if "maternal" in comp else "fetal" if "fetal" in comp else ""
        if not label or not side:
            continue
        by_label.setdefault(label, {}).setdefault(t_min, {})[side] = val

    series_out: list[dict[str, object]] = []
    for label in sorted(by_label):
        times_sorted = sorted(by_label[label])
        c_m = [by_label[label][t].get("maternal") for t in times_sorted]
        c_f = [by_label[label][t].get("fetal") for t in times_sorted]
        series_out.append({
            "study": "eliesen_2024_tofacitinib",
            "label": label,
            "unit": "nM",
            "times_min": times_sorted,
            "c_maternal": c_m,
            "c_fetal": c_f,
        })
    control_pts.sort()
    control_summary = {
        "n_points": len(control_pts),
        "times_min": [t for t, _ in control_pts],
        "values_nM": [v for _, v in control_pts],
        "first_nM": control_pts[0][1] if control_pts else None,
        "last_nM": control_pts[-1][1] if control_pts else None,
    }
    if len(series_out) != 3:
        raise InputError(f"Expected 3 Eliesen 2024 placentas, found {len(series_out)}")
    return raw, series_out, control_summary


def _load_mandelbrot_series(root: Path) -> tuple[bytes, list[dict[str, object]]]:
    path = root / MANDELBROT_REL
    required = {
        "perfusion_label",
        "measurement_time_min_numeric",
        "dtg_maternal_ng_ml_measurement_status",
        "dtg_fetal_ng_ml_measurement_status",
        "dtg_maternal_ng_ml_value_numeric",
        "dtg_fetal_ng_ml_value_numeric",
    }
    raw, rows = read_bounded_csv_rows(
        path,
        "Mandelbrot 2019 S1 CSV",
        required,
        max_rows=2_000,
        repo_root=root,
        root_hint=True,
    )
    by_label: dict[str, list[tuple[float, float | None, float | None]]] = {}
    for row in rows:
        label = (row.get("perfusion_label") or "").strip()
        if not label:
            continue
        t_raw = (row.get("measurement_time_min_numeric") or "").strip()
        if not t_raw:
            continue
        t_min = parse_finite_float(t_raw, "Mandelbrot time_min")
        m_status = (row.get("dtg_maternal_ng_ml_measurement_status") or "").strip()
        f_status = (row.get("dtg_fetal_ng_ml_measurement_status") or "").strip()
        c_m = (
            parse_finite_float(row.get("dtg_maternal_ng_ml_value_numeric", ""), "Mandelbrot DTG maternal")
            if m_status == "reported_numeric"
            else None
        )
        c_f = (
            parse_finite_float(row.get("dtg_fetal_ng_ml_value_numeric", ""), "Mandelbrot DTG fetal")
            if f_status == "reported_numeric"
            else None
        )
        by_label.setdefault(label, []).append((t_min, c_m, c_f))

    series_out: list[dict[str, object]] = []
    for label in sorted(by_label):
        pts = sorted(by_label[label], key=lambda item: item[0])
        series_out.append({
            "study": "mandelbrot_2019_dolutegravir",
            "label": label,
            "unit": "ng/mL",
            "times_min": [p[0] for p in pts],
            "c_maternal": [p[1] for p in pts],
            "c_fetal": [p[2] for p in pts],
        })
    if len(series_out) != 5:
        raise InputError(f"Expected 5 Mandelbrot 2019 placentas, found {len(series_out)}")
    return raw, series_out


def analyze_opt_in_mathiesen(path: Path) -> tuple[bytes, dict[str, object]]:
    """Run closed-circuit EKF & UKF on opt-in local Mathiesen 2020 cell_observations.csv."""
    required_cols = {"analyte", "compartment", "time_min", "perfusion_id", "antagonist", "source_ok_hours", "window_status", "value_nM"}
    raw, rows = read_bounded_csv_rows(path, "Mathiesen 2020 cell_observations.csv", required_cols, max_rows=20_000)

    # Group paired (maternal, fetal) observations strictly within valid OK duration window
    grouped: dict[tuple[str, str], dict[str, object]] = {}
    for row in rows:
        analyte = (row.get("analyte") or "").strip()
        if analyte not in ("Cortisol", "Tryptophan"):
            continue
        win = (row.get("window_status") or "").strip()
        if win != "within_source_reported_ok_duration":
            continue
        t_str = (row.get("time_min") or "").strip()
        val_str = (row.get("value_nM") or "").strip()
        if not t_str or not val_str:
            continue
        t_min = parse_finite_float(t_str, "Mathiesen time_min")
        val = parse_finite_float(val_str, "Mathiesen value_nM")
        pid = (row.get("perfusion_id") or "").strip()
        antag = (row.get("antagonist") or "").strip()
        comp = (row.get("compartment") or "").strip().lower()
        if comp not in ("maternal", "fetal"):
            continue
        entry = grouped.setdefault(
            (analyte, pid),
            {"analyte": analyte, "perfusion_id": pid, "antagonist": antag, "points": {}},
        )
        entry["points"].setdefault(t_min, {})[comp] = val

    results_by_analyte: dict[str, list[dict[str, object]]] = {"Cortisol": [], "Tryptophan": []}
    skipped_runs: list[dict[str, object]] = []
    for (analyte, pid), info in sorted(
        grouped.items(),
        key=lambda kv: (kv[0][0], 0 if kv[0][1].isdigit() else 1, int(kv[0][1]) if kv[0][1].isdigit() else 0, kv[0][1]),
    ):
        pts_map: dict[float, dict[str, float]] = info["points"]
        paired_times = sorted(t for t, sides in pts_map.items() if "maternal" in sides and "fetal" in sides)
        if len(paired_times) < 5:
            skipped_runs.append({
                "analyte": analyte,
                "perfusion_id": pid,
                "antagonist": info["antagonist"],
                "n_paired_points": len(paired_times),
                "reason": "fewer_than_5_paired_timepoints",
            })
            continue
        c_m = [pts_map[t]["maternal"] for t in paired_times]
        c_f = [pts_map[t]["fetal"] for t in paired_times]
        filt = cse.filter_closed_circuit_perfusion_series(
            times_min=paired_times,
            c_maternal=c_m,
            c_fetal=c_f,
            label=f"Mathiesen_{analyte}_run{pid}",
            unit="nM",
        )
        filt["perfusion_id"] = pid
        filt["antagonist"] = info["antagonist"]
        results_by_analyte[analyte].append(filt)

    def _summarize_analyte(items: list[dict[str, object]]) -> dict[str, object]:
        none_kloss = [it["paired_ekf"]["final_k_loss_per_min"] for it in items if it["antagonist"] == "none"]
        carb_kloss = [it["paired_ekf"]["final_k_loss_per_min"] for it in items if it["antagonist"] == "carbenoxolone"]
        return {
            "n_runs_filtered": len(items),
            "all_cov_psd": all(
                it["paired_ekf"]["all_cov_psd"]
                and it["paired_ukf"]["all_cov_psd"]
                and it["fetal_dropout_ekf"]["all_cov_psd"]
                and it["fetal_dropout_ukf"]["all_cov_psd"]
                for it in items
            ),
            "median_paired_ekf_fetal_rmse_nM": statistics.median(it["paired_ekf"]["fetal_rmse"] for it in items) if items else None,
            "median_paired_ukf_fetal_rmse_nM": statistics.median(it["paired_ukf"]["fetal_rmse"] for it in items) if items else None,
            "median_dropout_ekf_heldout_fetal_rmse_nM": statistics.median(it["fetal_dropout_ekf"]["heldout_fetal_rmse"] for it in items) if items else None,
            "median_dropout_ukf_heldout_fetal_rmse_nM": statistics.median(it["fetal_dropout_ukf"]["heldout_fetal_rmse"] for it in items) if items else None,
            "median_none_k_loss_per_min": statistics.median(none_kloss) if none_kloss else None,
            "median_carbenoxolone_k_loss_per_min": statistics.median(carb_kloss) if carb_kloss else None,
            "runs": items,
        }

    return raw, {
        "source": "Mathiesen et al. (2020) ex-vivo human placental cortisol/tryptophan perfusion (opt-in local CSV)",
        "n_skipped_runs": len(skipped_runs),
        "skipped_runs": skipped_runs,
        "cortisol": _summarize_analyte(results_by_analyte["Cortisol"]),
        "tryptophan": _summarize_analyte(results_by_analyte["Tryptophan"]),
    }


def analyze_opt_in_villanueva_s2(path: Path) -> tuple[bytes, dict[str, object]]:
    """Run kinematic EKF & UKF across all opt-in Villanueva-Baxarias 2025 Dataset_S2.csv Doppler traces."""
    required_cols = {"Case", "Doppler Label", "Time", "Velocity"}
    raw, rows = read_bounded_csv_rows(
        path,
        "Villanueva-Baxarias 2025 Dataset_S2.csv",
        required_cols,
        max_rows=500,
        max_bytes=8 * 1024 * 1024,
    )

    traces: list[dict[str, object]] = []
    cases_seen: set[str] = set()
    labels_seen: set[str] = set()
    total_dup_timestamps = 0
    waveforms_with_dups = 0

    for idx, row in enumerate(rows):
        case_id = (row.get("Case") or "").strip()
        d_label = (row.get("Doppler Label") or "").strip()
        t_tokens = [tok.strip() for tok in (row.get("Time") or "").split(",") if tok.strip()]
        v_tokens = [tok.strip() for tok in (row.get("Velocity") or "").split(",") if tok.strip()]
        if not case_id or not d_label or not t_tokens or len(t_tokens) != len(v_tokens):
            raise InputError(f"Malformed Villanueva Dataset_S2 row {idx + 2}: length mismatch or empty fields")
        if len(t_tokens) > MAX_DOPPLER_SAMPLES:
            raise InputError(
                f"Villanueva Dataset_S2 row {idx + 2} exceeds maximum sample cap ({MAX_DOPPLER_SAMPLES})"
            )
        times_s = [parse_finite_float(tok, f"Dataset_S2 row {idx + 2} Time") for tok in t_tokens]
        vels = [parse_finite_float(tok, f"Dataset_S2 row {idx + 2} Velocity", allow_negative=True) for tok in v_tokens]
        cases_seen.add(case_id)
        labels_seen.add(d_label)
        res = cse.filter_doppler_waveform(
            times_s=times_s,
            velocities=vels,
            case_id=case_id,
            doppler_label=d_label,
            dropout_stride=3,
        )
        if res["duplicate_timestamp_count"] > 0:
            waveforms_with_dups += 1
            total_dup_timestamps += int(res["duplicate_timestamp_count"])
        traces.append(res)

    return raw, {
        "source": "Villanueva-Baxarias et al. (2025) PMC12124859 Dataset_S2.csv fetal CoA Doppler waveforms (opt-in local CSV)",
        "n_waveforms": len(traces),
        "n_cases": len(cases_seen),
        "n_doppler_labels": len(labels_seen),
        "cases": sorted(cases_seen),
        "doppler_labels": sorted(labels_seen),
        "waveforms_with_duplicate_timestamps": waveforms_with_dups,
        "total_duplicate_timestamps_preserved": total_dup_timestamps,
        "all_cov_psd": all(tr["all_cov_psd"] for tr in traces),
        "median_full_ekf_rmse": statistics.median(tr["full_ekf_rmse"] for tr in traces),
        "median_dropout_heldout_ekf_rmse": statistics.median(tr["dropout_heldout_ekf_rmse"] for tr in traces),
        "median_dropout_heldout_ukf_rmse": statistics.median(tr["dropout_heldout_ukf_rmse"] for tr in traces),
        "max_dropout_ekf_vs_ukf_diff": max(tr["dropout_ekf_vs_ukf_max_abs_diff"] for tr in traces),
        "waveforms": traces,
    }


def run_state_estimation_benchmark(
    out_dir: str | Path,
    *,
    repo_root: str | Path = ".",
    mathiesen_csv: str | Path | None = None,
    villanueva_s2_csv: str | Path | None = None,
) -> dict:
    """Run Module 3B causal state-estimation benchmark and publish a receipt-backed bundle."""
    out_path = Path(out_dir).absolute()
    if out_path.exists() or out_path.is_symlink():
        raise InputError(f"Output already exists: {out_path}")
    raw_root = Path(repo_root)
    root = resolve_repo_root(raw_root)
    if root.is_symlink() or not root.is_dir():
        raise InputError(f"Repository root must be a non-symlink directory: {repo_root}")

    if mathiesen_csv is not None:
        preflight_regular_file(Path(mathiesen_csv), "Mathiesen 2020 cell_observations.csv")
    if villanueva_s2_csv is not None:
        preflight_regular_file(
            Path(villanueva_s2_csv),
            "Villanueva-Baxarias 2025 Dataset_S2.csv",
            max_bytes=8 * 1024 * 1024,
        )

    # 1. Load clean-checkout tracked inputs
    t38_raw, t38_cfg = _load_tracked_json(root, T38_FIXTURE_REL, "T38 ovine observability fixture")
    eli_raw, eli_series, eli_ctrl = _load_eliesen_series(root)
    man_raw, man_series = _load_mandelbrot_series(root)

    cross_sectional_payloads: dict[str, dict] = {}
    cross_sectional_manifest: dict[str, dict[str, object]] = {}
    for card_key, rel in CROSS_SECTIONAL_CARD_RELS:
        c_raw, c_obj = _load_tracked_json(root, rel, f"Cross-sectional card {card_key}")
        cross_sectional_payloads[card_key] = c_obj
        cross_sectional_manifest[card_key] = {
            "path": rel.as_posix(),
            "size_bytes": len(c_raw),
            "sha256": sha256(c_raw),
            "dataset_id": c_obj.get("dataset_id", ""),
        }

    # 2. Run read-only T37/T38 FIM/CRLB (full + 50% dropout) & EKF/UKF Monte Carlo benchmark
    fim_full = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=None)
    fim_dropout = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=2)
    ovine_bench = cse.run_ovine_ekf_ukf_benchmark(t38_cfg)

    # 3. Run real tracked closed-circuit placental perfusion EKF & UKF (Eliesen n=3 + Mandelbrot n=5)
    tracked_perf_results: list[dict[str, object]] = []
    for item in eli_series + man_series:
        res = cse.filter_closed_circuit_perfusion_series(
            times_min=item["times_min"],
            c_maternal=item["c_maternal"],
            c_fetal=item["c_fetal"],
            label=f"{item['study']}:{item['label']}",
            unit=str(item["unit"]),
        )
        res["study"] = item["study"]
        res["placenta_label"] = item["label"]
        tracked_perf_results.append(res)

    # 4. Run pinned 6-check verification suite (reusing computed FIM/benchmark objects)
    verification_suite = cse.run_state_estimation_verification_suite(
        t38_cfg,
        cross_sectional_payloads=cross_sectional_payloads,
        tracked_perfusion_series=tracked_perf_results,
        fim_full_result=fim_full,
        fim_dropout_result=fim_dropout,
        ekf_ukf_benchmark=ovine_bench,
    )

    # 5. Optional local empirical time-series extensions
    opt_in_extensions: dict[str, object] = {}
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

    if mathiesen_csv is not None:
        m_path = Path(mathiesen_csv)
        m_raw, m_res = analyze_opt_in_mathiesen(m_path)
        _record_opt_in("mathiesen_csv", m_path, m_raw)
        opt_in_extensions["mathiesen_2020_perfusion"] = m_res

    if villanueva_s2_csv is not None:
        v_path = Path(villanueva_s2_csv)
        v_raw, v_res = analyze_opt_in_villanueva_s2(v_path)
        _record_opt_in("villanueva_s2_csv", v_path, v_raw)
        opt_in_extensions["villanueva_2025_doppler_s2"] = v_res

    any_opt_in = bool(opt_in_manifest)
    execution_mode = "opt_in_local_empirical" if any_opt_in else "clean_checkout_tracked_anchors"

    tracked_manifest = {
        "t38_ovine_observability_fixture": {
            "path": T38_FIXTURE_REL.as_posix(),
            "size_bytes": len(t38_raw),
            "sha256": sha256(t38_raw),
        },
        "eliesen_2024_table_s3": {
            "path": ELIESEN_REL.as_posix(),
            "size_bytes": len(eli_raw),
            "sha256": sha256(eli_raw),
        },
        "mandelbrot_2019_s1": {
            "path": MANDELBROT_REL.as_posix(),
            "size_bytes": len(man_raw),
            "sha256": sha256(man_raw),
        },
        "cross_sectional_eligibility_cards": cross_sectional_manifest,
    }
    input_manifest = {
        "schema_version": 1,
        "benchmark": RESULT_KIND,
        "mode": execution_mode,
        "tracked_inputs": tracked_manifest,
        "opt_in_external_inputs": opt_in_manifest,
    }

    opt_flags = {
        "opt_in_mathiesen_supplied": mathiesen_csv is not None,
        "opt_in_villanueva_s2_supplied": villanueva_s2_csv is not None,
    }
    top_prov, meta_prov = build_d29_provenance(
        species_and_material_scope=(
            "Synthetic Ovis aries partial-support observability fixture (read-only T37/T38) "
            "+ strictly separated retrospective ex-vivo human placental perfusion "
            "(Eliesen 2024, Mandelbrot 2019, opt-in Mathiesen 2020) "
            "+ opt-in human fetal CoA Doppler waveforms (Villanueva-Baxarias 2025 Dataset_S2); "
            "zero cross-species parameter pooling"
        ),
        developmental_stage="late_gestation_synthetic_ovine_and_term_human_perfusion_and_fetal_doppler",
        execution_mode=execution_mode,
        artifacts_directory_consulted=artifacts_consulted,
        credits=[
            "Eliesen et al. (2024) ex-vivo human placental tofacitinib perfusion Table S3",
            "Mandelbrot et al. (2019) ex-vivo human placental dolutegravir/antipyrine perfusion S1 Table",
            "Mathiesen et al. (2020) ex-vivo human placental cortisol/tryptophan perfusion (opt-in local CSV)",
            "Villanueva-Baxarias et al. (2025, PLOS Comput Biol, PMC12124859) fetal CoA Doppler Dataset_S2.csv (opt-in local CSV)",
            "Cross-sectional eligibility boundaries: Peers de Nieuwburgh et al. (2024), Usuda et al. (2023), Church et al. (2018), Ollivier et al. (2026)",
        ],
        extra_guardrails={
            "oracle_ground_truth_available_in_deployment": False,
            "t36_t37_t38_read_only": True,
        },
    )

    report = {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        "benchmark_id": "module_3b_causal_state_estimation_ekf_ukf_fim_crlb",
        **top_prov,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "oracle_ground_truth_available_in_deployment": False,
        "verification_suite": verification_suite,
        "ovine_fim_crlb_full": fim_full,
        "ovine_fim_crlb_50pct_dropout": fim_dropout,
        "ovine_ekf_ukf_monte_carlo": ovine_bench,
        "tracked_perfusion_state_estimation": {
            "eliesen_2024_no_placenta_control": eli_ctrl,
            "series": tracked_perf_results,
        },
        "opt_in_local_extensions": opt_in_extensions,
        **opt_flags,
    }

    # Build CSV summaries
    fim_csv_rows: list[dict[str, object]] = []
    for drop_label, fim_obj in (("none", fim_full), ("50pct_step_dropout", fim_dropout)):
        for reg_name in cse.SENSOR_REGIME_CHANNELS:
            reg = fim_obj["regimes"][reg_name]
            crlb = reg["crlb_std"]
            fim_csv_rows.append({
                "dropout_mode": drop_label,
                "regime": reg_name,
                "n_channels": reg["n_channels"],
                "active_steps": reg["active_measurement_steps"],
                "rank": reg["rank"],
                "expected_rank": reg["expected_rank"],
                "full_rank": reg["full_rank"],
                "condition_number": fmt_opt(reg["condition_number"], ".4f"),
                "min_eigenvalue": fmt_opt(reg["min_eigenvalue"], ".6e"),
                "max_eigenvalue": fmt_opt(reg["max_eigenvalue"], ".6e"),
                "crlb_f_shunt": fmt_opt(crlb["f_shunt"], ".6f"),
                "crlb_fouling_scale": fmt_opt(crlb["fouling_scale"], ".6f"),
                "crlb_r_cer_share": fmt_opt(crlb["r_cer_share"], ".6f"),
                "crlb_delta_r_u": fmt_opt(crlb["delta_r_u_mmHg_s_per_mL"], ".6f"),
            })

    filter_csv_rows: list[dict[str, object]] = []
    for scen_name, scen in ovine_bench["scenarios"].items():
        for f_kind in ("ekf", "ukf"):
            fs = scen[f_kind]
            filter_csv_rows.append({
                "domain": "synthetic_ovine_t38",
                "dataset_or_scenario": scen_name,
                "unit_label": f"n_seeds={fs['n_seeds']}",
                "filter_kind": f_kind,
                "mode": "50pct_dropout" if scen["dropout_step_stride"] else "full_steps",
                "all_cov_psd": fs["all_cov_psd"],
                "min_cov_eigenvalue": fmt_opt(fs["min_cov_eigenvalue"], ".6e"),
                "mean_nis_per_dof": fmt_opt(fs["mean_nis_per_dof"], ".4f"),
                "mean_nees_per_dof": fmt_opt(fs["mean_nees_per_dof"], ".4f"),
                "primary_rmse": fmt_opt(fs["normalized_latent_rmse"], ".6f"),
                "heldout_dropout_rmse": "",
            })
    for item in tracked_perf_results:
        for f_kind, p_key, d_key in (
            ("ekf", "paired_ekf", "fetal_dropout_ekf"),
            ("ukf", "paired_ukf", "fetal_dropout_ukf"),
        ):
            filter_csv_rows.append({
                "domain": "tracked_human_perfusion",
                "dataset_or_scenario": neutralize_csv_formula(str(item["study"])),
                "unit_label": neutralize_csv_formula(str(item["placenta_label"])),
                "filter_kind": f_kind,
                "mode": "paired_vs_fetal_dropout",
                "all_cov_psd": bool(item[p_key]["all_cov_psd"] and item[d_key]["all_cov_psd"]),
                "min_cov_eigenvalue": fmt_opt(min(item[p_key]["min_cov_eigenvalue"], item[d_key]["min_cov_eigenvalue"]), ".6e"),
                "mean_nis_per_dof": fmt_opt(item[p_key]["mean_nis_per_dof"], ".4f"),
                "mean_nees_per_dof": "",
                "primary_rmse": fmt_opt(item[p_key]["fetal_rmse"], ".6f"),
                "heldout_dropout_rmse": fmt_opt(item[d_key]["heldout_fetal_rmse"], ".6f"),
            })

    checks_by_id = {row["case"]: row for row in verification_suite["checks"]}
    ver_csv_rows: list[dict[str, object]] = []
    for cid in cse.STATE_ESTIMATION_CHECK_IDS:
        ck = checks_by_id[cid]
        if cid == "linear_gaussian_ekf_ukf_exact_kalman_equivalence":
            metric = f"ekf_err={ck['ekf_max_mean_err']:.2e}; ukf_err={ck['ukf_max_mean_err']:.2e}"
        elif cid == "fim_rank_progression_2_3_3_4_and_crlb":
            metric = f"ranks={ck['observed_ranks']}; cond={ck['full_combined_condition_number']:.2f}"
        elif cid == "ekf_ukf_covariance_psd_and_calibration":
            metric = f"ekf_nis={ck['ekf_mean_nis_per_dof']:.3f}; ukf_nis={ck['ukf_mean_nis_per_dof']:.3f}"
        elif cid == "sensor_dropout_crlb_and_rmse_degradation":
            min_r = min(ck["crlb_inflation_ratios_50pct_dropout"].values())
            metric = f"min_crlb_inflation={min_r:.3f}x"
        elif cid == "cross_sectional_dataset_eligibility_rejection":
            metric = f"rejected={ck['cards_rejected']}/{ck['cards_checked']}"
        else:
            metric = f"tracked_series={ck['n_tracked_series']}; all_psd={ck['all_cov_psd']}"
        ver_csv_rows.append({
            "check_id": cid,
            "passed": ck["passed"],
            "summary_metric": neutralize_csv_formula(metric),
        })

    # Build human-readable REPORT.md
    full_crlb = fim_full["regimes"]["full_combined"]["crlb_std"]
    md_lines = [
        "# Module 3B: Causal State Estimation (Continuous-Discrete EKF/UKF) & Structural Observability (FIM/CRLB) Benchmark",
        "",
        f"- **Execution mode:** `{sanitize_md_inline(execution_mode)}` (`artifacts_directory_consulted={artifacts_consulted}`)",
        "- **Guardrails:** `decision_authorization=D29`, `biological_gates_advanced=0`, `biological_validation_claim=False`, `clinical_setpoints=False`, `procurement_authorized=False`, `cross_species_pooling=False`, `oracle_ground_truth_available_in_deployment=False`",
        f"- **Pinned 6-check verification suite:** `all_passed={verification_suite['all_passed']}` (`{len(cse.STATE_ESTIMATION_CHECK_IDS) - len(verification_suite['failed_cases'])}/{len(cse.STATE_ESTIMATION_CHECK_IDS)}`)",
        "",
        "## 1. Read-Only T37/T38 4-Regime Fisher Information Matrix (FIM) & CRLB",
        "",
        "| Sensor Regime | Channels | Rank | Expected | Full Rank | Cond. Number | CRLB `f_shunt` | CRLB `fouling` | CRLB `r_cer_share` | CRLB `delta_r_u` |",
        "| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for reg_name in cse.SENSOR_REGIME_CHANNELS:
        reg = fim_full["regimes"][reg_name]
        c = reg["crlb_std"]
        md_lines.append(
            f"| `{sanitize_md_inline(reg_name)}` | `{reg['n_channels']}` | `{reg['rank']}` | `{reg['expected_rank']}` | "
            f"`{reg['full_rank']}` | `{fmt_opt(reg['condition_number'], '.2f')}` | "
            f"`{fmt_opt(c['f_shunt'], '.5f')}` | `{fmt_opt(c['fouling_scale'], '.5f')}` | "
            f"`{fmt_opt(c['r_cer_share'], '.5f')}` | `{fmt_opt(c['delta_r_u_mmHg_s_per_mL'], '.5f')}` |"
        )
    md_lines.extend([
        "",
        "## 2. Continuous-Discrete EKF vs. Scaled UKF Monte Carlo Calibration & 50% Dropout",
        "",
        "| Scenario | EKF Norm RMSE | UKF Norm RMSE | EKF NIS/dof | UKF NIS/dof | EKF NEES/dof* | UKF NEES/dof* | All SPD |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ])
    for scen_name, scen in ovine_bench["scenarios"].items():
        e, u = scen["ekf"], scen["ukf"]
        md_lines.append(
            f"| `{sanitize_md_inline(scen_name)}` | `{e['normalized_latent_rmse']:.4f}` | `{u['normalized_latent_rmse']:.4f}` | "
            f"`{e['mean_nis_per_dof']:.3f}` | `{u['mean_nis_per_dof']:.3f}` | "
            f"`{e['mean_nees_per_dof']:.3f}` | `{u['mean_nees_per_dof']:.3f}` | "
            f"`{bool(e['all_cov_psd'] and u['all_cov_psd'])}` |"
        )
    md_lines.extend([
        "",
        "*Note: NEES uses synthetic simulator ground truth solely for offline filter-calibration verification (`oracle_ground_truth_available_in_deployment = False`).*",
        "",
        "## 3. Dataset Eligibility Guard & Real Tracked Perfusion EKF/UKF",
        "",
        f"- **Cross-sectional cards rejected fail-closed:** `{checks_by_id['cross_sectional_dataset_eligibility_rejection']['cards_rejected']}/{checks_by_id['cross_sectional_dataset_eligibility_rejection']['cards_checked']}` (`Peers 2024` ×2, `Usuda 2023` ×2, `Church 2018`, `Ollivier 2026`)",
        f"- **Tracked closed-circuit ex-vivo human perfusion series filtered:** `{len(tracked_perf_results)}` (`Eliesen 2024` `n = 3` + `Mandelbrot 2019` `n = 5`; `all_cov_psd = {checks_by_id['real_tracked_perfusion_ekf_ukf_convergence']['all_cov_psd']}`)",
        f"- **Opt-in local extensions active:** `{sanitize_md_inline(', '.join(sorted(opt_in_extensions)) or 'none')}`",
    ])
    if "villanueva_2025_doppler_s2" in opt_in_extensions:
        vs2 = opt_in_extensions["villanueva_2025_doppler_s2"]
        md_lines.append(
            f"- **Villanueva-Baxarias 2025 `Dataset_S2.csv`:** `{vs2['n_waveforms']}` waveforms (`{vs2['n_cases']}` cases × `{vs2['n_doppler_labels']}` Doppler sites), `{vs2['total_duplicate_timestamps_preserved']}` exact `dt == 0.0` duplicate timestamps preserved across `{vs2['waveforms_with_duplicate_timestamps']}` valve traces, `all_cov_psd = {vs2['all_cov_psd']}`, median 30%-dropout held-out EKF RMSE `{fmt_opt(vs2['median_dropout_heldout_ekf_rmse'], '.3f')}`."
        )
    if "mathiesen_2020_perfusion" in opt_in_extensions:
        m20 = opt_in_extensions["mathiesen_2020_perfusion"]
        md_lines.append(
            f"- **Mathiesen 2020 `cell_observations.csv`:** Cortisol `{m20['cortisol']['n_runs_filtered']}` runs + Tryptophan `{m20['tryptophan']['n_runs_filtered']}` runs filtered (`{m20['n_skipped_runs']}` skipped `< 5` paired points); Cortisol median `k_loss` `none = {fmt_opt(m20['cortisol']['median_none_k_loss_per_min'], '.5f')}` vs `carbenoxolone = {fmt_opt(m20['cortisol']['median_carbenoxolone_k_loss_per_min'], '.5f')} /min`."
        )
    md_lines.extend([
        "",
        f"- **Full-combined synthetic CRLB reference:** `f_shunt={fmt_opt(full_crlb['f_shunt'], '.5f')}`, `fouling={fmt_opt(full_crlb['fouling_scale'], '.5f')}`, `r_cer_share={fmt_opt(full_crlb['r_cer_share'], '.5f')}`, `delta_r_u={fmt_opt(full_crlb['delta_r_u_mmHg_s_per_mL'], '.5f')} mmHg*s/mL`.",
        "",
        "> Personal hobby and learning project with visible AI-assisted software development. Offline engineering state-estimation and observability benchmark only; no clinical setpoints, biological validation, or gate advancement.",
        "",
    ])

    input_raw = json_bytes(input_manifest)
    files = {
        "state_estimation_report.json": json_bytes(report),
        "input_manifest.json": input_raw,
        "fim_crlb_summary.csv": csv_bytes(FIM_CSV_COLUMNS, fim_csv_rows),
        "filter_benchmark_summary.csv": csv_bytes(FILTER_CSV_COLUMNS, filter_csv_rows),
        "verification_suite.csv": csv_bytes(VERIFICATION_CSV_COLUMNS, ver_csv_rows),
        "REPORT.md": "\n".join(md_lines).encode("utf-8"),
    }
    metadata = {
        **meta_prov,
        **opt_flags,
        "oracle_ground_truth_available_in_deployment": False,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "fim_rank_bulk_only": fim_full["regimes"]["bulk_only"]["rank"],
        "fim_rank_full_combined": fim_full["regimes"]["full_combined"]["rank"],
        "n_tracked_perfusion_series": len(tracked_perf_results),
        "n_cross_sectional_cards_rejected": checks_by_id[
            "cross_sectional_dataset_eligibility_rejection"
        ]["cards_rejected"],
    }
    receipt = publish_bundle(
        out_path,
        kind=RESULT_KIND,
        input_raw=input_raw,
        files=files,
        metadata=metadata,
    )
    if not verification_suite["all_passed"]:
        raise InputError(
            "State estimation verification gate(s) failed: "
            + ", ".join(verification_suite["failed_cases"])
            + f" (bundle published for diagnosis at {out_path})"
        )
    return receipt
