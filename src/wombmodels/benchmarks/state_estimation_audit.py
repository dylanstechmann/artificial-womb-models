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
    D29_TRACKED_INPUT_PATHS,
    MAX_JSON_BYTES,
    InputError,
    VerificationGateError,
    csv_bytes,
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
    read_bounded_json_object,
    resolve_validated_repo_root,
    sanitize_md_inline,
)
from ._perfusion_io import (
    ELIESEN_REL,
    MANDELBROT_REL,
    MathiesenPerfusionData,
    load_eliesen_perfusion_csv,
    load_mandelbrot_perfusion_csv,
    load_mathiesen_perfusion_csv,
)

RESULT_KIND = "dimensional_causal_state_estimation_benchmark"  # SECRETS-GUARD-IGNORE: public bundle kind identifier, not a credential
MAX_DOPPLER_SAMPLES = 5_000
MAX_TOTAL_DOPPLER_SAMPLES = 50_000

T38_FIXTURE_REL = Path(D29_TRACKED_INPUT_PATHS["t38_ovine_fixture"])

CROSS_SECTIONAL_CARD_RELS: tuple[tuple[str, Path], ...] = (
    ("peers_2024_extend_table2", Path(D29_TRACKED_INPUT_PATHS["peers_2024_extend_table2"])),
    ("peers_2024_iugr_table2_pilot", Path(D29_TRACKED_INPUT_PATHS["peers_2024_iugr_table2_pilot"])),
    ("usuda_2023_case_table", Path(D29_TRACKED_INPUT_PATHS["usuda_2023_case_table"])),
    ("usuda_2023_terminal_group", Path(D29_TRACKED_INPUT_PATHS["usuda_2023_terminal_group"])),
    ("church_2018_lamb3_transition", Path(D29_TRACKED_INPUT_PATHS["church_2018_lamb3_transition"])),
    ("ollivier_2026_aciclovir", Path(D29_TRACKED_INPUT_PATHS["ollivier_2026_aciclovir"])),
)

# Known cross-sectional / endpoint-only observation cards tracked in config/observations/
# that must never be fed into longitudinal state estimation.
KNOWN_CROSS_SECTIONAL_CARDS: dict[str, str] = {
    "peers2024-extend-table2-candidate": (
        "Cross-sectional animal-level EXTEND Table 2 summary (baseline/terminal endpoints only; "
        "no within-animal longitudinal time series)."
    ),
    "peers2024-iugr-table2-pilot-candidate": (
        "Cross-sectional IUGR EXTEND pilot Table 2 summary (no longitudinal time series)."
    ),
    "usuda2023-case-table-candidate": (
        "Cross-sectional per-case APT survival/endpoint Table 4 summary (no longitudinal time series)."
    ),
    "usuda2023-terminal-group-candidate": (
        "Terminal group-summary table only (no individual longitudinal time series)."
    ),
    "church2018-ap-lamb3-transition-candidate": (
        "Single-interval support duration and outcome Table 1 summary (no longitudinal time series)."
    ),
    "ollivier2026-aciclovir-antipyrine-perfusion-candidate": (
        "Endpoint-only Table S1 aciclovir/antipyrine ratio table (no longitudinal concentration trajectory)."
    ),
}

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
    "specimen_or_seed_label",
    "rmse_unit",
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


def _load_eliesen_series(root: Path) -> tuple[bytes, list[dict[str, object]], dict[str, object]]:
    el_data = load_eliesen_perfusion_csv(
        root / ELIESEN_REL,
        repo_root=root,
        root_hint=True,
    )
    if len(el_data.series) != 3:
        raise InputError(f"Expected 3 Eliesen 2024 placentas, found {len(el_data.series)}")
    return el_data.raw, el_data.series, el_data.control_summary


def _load_mandelbrot_series(root: Path) -> tuple[bytes, list[dict[str, object]]]:
    mb_data = load_mandelbrot_perfusion_csv(
        root / MANDELBROT_REL,
        repo_root=root,
        root_hint=True,
        require_antipyrine=False,
        allow_optional_dtg_status=False,
    )
    if len(mb_data.series) != 5:
        raise InputError(f"Expected 5 Mandelbrot 2019 placentas, found {len(mb_data.series)}")
    return mb_data.raw, mb_data.series


def _analyze_loaded_mathiesen(math_data: MathiesenPerfusionData) -> tuple[bytes, dict[str, object]]:
    raw = math_data.raw
    runs_by_analyte = math_data.runs_by_analyte
    excluded_runs = math_data.excluded_runs
    row_filter_counts = math_data.row_filter_counts

    results_by_analyte: dict[str, list[dict[str, object]]] = {"Cortisol": [], "Tryptophan": []}
    for analyte in ("Cortisol", "Tryptophan"):
        for run in runs_by_analyte[analyte]:
            pid = str(run["perfusion_id"])
            filt = cse.filter_closed_circuit_perfusion_series(
                times_min=run["times_min"],
                c_maternal=run["c_maternal"],
                c_fetal=run["c_fetal"],
                label=f"Mathiesen_{analyte}_run{pid}",
                unit="nM",
            )
            filt["perfusion_id"] = pid
            filt["antagonist"] = str(run["antagonist"])
            results_by_analyte[analyte].append(filt)

    def _summarize_analyte(items: list[dict[str, object]]) -> dict[str, object]:
        none_kloss = [it["paired_ekf"]["final_k_loss_per_min"] for it in items if it["antagonist"] == "none"]
        carb_kloss = [it["paired_ekf"]["final_k_loss_per_min"] for it in items if it["antagonist"] == "carbenoxolone"]
        all_psd: bool | None = (
            all(
                it["paired_ekf"]["all_cov_psd"]
                and it["paired_ukf"]["all_cov_psd"]
                and it["fetal_dropout_ekf"]["all_cov_psd"]
                and it["fetal_dropout_ukf"]["all_cov_psd"]
                for it in items
            )
            if items
            else None
        )
        return {
            "n_runs_filtered": len(items),
            "all_cov_psd": all_psd,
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
        "n_skipped_runs": len(excluded_runs),
        "skipped_runs": excluded_runs,
        "row_filter_counts": row_filter_counts,
        "cortisol": _summarize_analyte(results_by_analyte["Cortisol"]),
        "tryptophan": _summarize_analyte(results_by_analyte["Tryptophan"]),
    }


def analyze_opt_in_mathiesen(path: Path) -> tuple[bytes, dict[str, object]]:
    """Run closed-circuit EKF & UKF on opt-in local Mathiesen 2020 cell_observations.csv."""
    return _analyze_loaded_mathiesen(load_mathiesen_perfusion_csv(path))


def _load_villanueva_s2_waveforms(
    path: Path,
) -> tuple[bytes, list[tuple[str, str, list[float], list[float]]], int]:
    """Parse and validate opt-in Villanueva-Baxarias 2025 Dataset_S2.csv waveforms fail-closed."""
    required_cols = {"Case", "Doppler Label", "Time", "Velocity"}
    raw, rows = read_bounded_csv_rows(
        path,
        "Villanueva-Baxarias 2025 Dataset_S2.csv",
        required_cols,
        max_rows=500,
        max_bytes=8 * 1024 * 1024,
    )
    parsed_waveforms: list[tuple[str, str, list[float], list[float]]] = []
    total_samples = 0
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
        total_samples += len(t_tokens)
        if total_samples > MAX_TOTAL_DOPPLER_SAMPLES:
            raise InputError(
                f"Villanueva Dataset_S2 cumulative samples exceed maximum budget "
                f"({MAX_TOTAL_DOPPLER_SAMPLES}) at row {idx + 2}"
            )
        times_s = [parse_finite_float(tok, f"Dataset_S2 row {idx + 2} Time") for tok in t_tokens]
        vels = [parse_finite_float(tok, f"Dataset_S2 row {idx + 2} Velocity", allow_negative=True) for tok in v_tokens]
        if len(times_s) < 6:
            raise InputError(f"Doppler waveform {case_id}/{d_label} requires >= 6 samples, got {len(times_s)}")
        for k in range(1, len(times_s)):
            if times_s[k] < times_s[k - 1]:
                raise InputError(f"Non-monotonic Doppler time at index {k} in {case_id}/{d_label}")
        parsed_waveforms.append((case_id, d_label, times_s, vels))
    return raw, parsed_waveforms, total_samples


def _analyze_loaded_villanueva_s2(
    raw: bytes,
    parsed_waveforms: list[tuple[str, str, list[float], list[float]]],
    total_samples: int,
) -> tuple[bytes, dict[str, object]]:
    traces: list[dict[str, object]] = []
    cases_seen: set[str] = set()
    labels_seen: set[str] = set()
    total_dup_timestamps = 0
    waveforms_with_dups = 0
    for case_id, d_label, times_s, vels in parsed_waveforms:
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
        "total_samples": total_samples,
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


def analyze_opt_in_villanueva_s2(path: Path) -> tuple[bytes, dict[str, object]]:
    """Run kinematic EKF & UKF across all opt-in Villanueva-Baxarias 2025 Dataset_S2.csv Doppler traces."""
    raw, parsed_waveforms, total_samples = _load_villanueva_s2_waveforms(path)
    return _analyze_loaded_villanueva_s2(raw, parsed_waveforms, total_samples)


def causal_state_estimation_benchmark(
    repo_root: str | Path | None,
    output: str | Path,
    *,
    mathiesen_csv: str | Path | None = None,
    villanueva_s2_csv: str | Path | None = None,
) -> dict:
    """Run Module 3B causal state-estimation benchmark and publish a receipt-backed bundle."""
    out_path = Path(output).absolute()
    if out_path.exists() or out_path.is_symlink():
        raise InputError(f"Output already exists: {out_path}")
    raw_root, root = resolve_validated_repo_root(Path(repo_root) if repo_root is not None else None)

    # Fast fail-closed validation and parsing of opt-in CSVs before multi-second Monte Carlo runs
    preloaded_math: tuple[Path, MathiesenPerfusionData] | None = None
    preloaded_vill: tuple[Path, bytes, list[tuple[str, str, list[float], list[float]]], int] | None = None
    if mathiesen_csv is not None:
        m_path = Path(mathiesen_csv)
        preflight_regular_file(m_path, "Mathiesen 2020 cell_observations.csv")
        preloaded_math = (m_path, load_mathiesen_perfusion_csv(m_path))
    if villanueva_s2_csv is not None:
        v_path = Path(villanueva_s2_csv)
        preflight_regular_file(
            v_path,
            "Villanueva-Baxarias 2025 Dataset_S2.csv",
            max_bytes=8 * 1024 * 1024,
        )
        v_raw, v_waveforms, v_total = _load_villanueva_s2_waveforms(v_path)
        preloaded_vill = (v_path, v_raw, v_waveforms, v_total)

    # 1. Load clean-checkout tracked inputs
    t38_raw, t38_cfg = read_bounded_json_object(
        root / T38_FIXTURE_REL,
        "T38 ovine observability fixture",
        max_bytes=MAX_JSON_BYTES,
        repo_root=root,
        root_hint=True,
    )
    eli_raw, eli_series, eli_ctrl = _load_eliesen_series(root)
    man_raw, man_series = _load_mandelbrot_series(root)

    cross_sectional_payloads: dict[str, dict] = {}
    cross_sectional_manifest: dict[str, dict[str, object]] = {}
    for card_key, rel in CROSS_SECTIONAL_CARD_RELS:
        c_raw, c_obj = read_bounded_json_object(
            root / rel,
            f"Cross-sectional card {card_key}",
            max_bytes=MAX_JSON_BYTES,
            repo_root=root,
            root_hint=True,
        )
        cross_sectional_payloads[card_key] = c_obj
        cross_sectional_manifest[card_key] = {
            "path": rel.as_posix(),
            "size_bytes": len(c_raw),
            "sha256": sha256(c_raw),
            "dataset_id": c_obj.get("dataset_id", ""),
        }

    # 2. Run read-only T37/T38 FIM/CRLB (full + 50% dropout) & EKF/UKF Monte Carlo benchmark
    sens_full = cse.compute_ovine_sensitivity_trajectories(t38_cfg)
    fim_full = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=None, sens_full=sens_full)
    fim_dropout = cse.compute_ovine_fim_and_crlb(t38_cfg, dropout_step_stride=2, sens_full=sens_full)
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
        known_cross_sectional_ids=KNOWN_CROSS_SECTIONAL_CARDS,
        min_cross_sectional_cards=len(CROSS_SECTIONAL_CARD_RELS),
        min_tracked_perfusion_series=len(eli_series) + len(man_series),
    )

    # 5. Optional local empirical time-series extensions (parsed fail-closed above)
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

    if preloaded_math is not None:
        m_path, m_data = preloaded_math
        m_raw, m_res = _analyze_loaded_mathiesen(m_data)
        _record_opt_in("mathiesen_csv", m_path, m_raw)
        opt_in_extensions["mathiesen_2020_perfusion"] = m_res

    if preloaded_vill is not None:
        v_path, v_raw_in, v_waveforms, v_total = preloaded_vill
        v_raw, v_res = _analyze_loaded_villanueva_s2(v_raw_in, v_waveforms, v_total)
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
        "limitations": [
            "Offline engineering state-estimation and observability benchmark only; establishes NO biological validation, clinical setpoints, physiological targets, protocol instructions, or procurement authorization.",
            "Oracle ground-truth states exist solely inside the synthetic T37/T38 ovine calibration benchmark and are never available in deployment (oracle_ground_truth_available_in_deployment = false).",
            "Synthetic ovine dynamics (T37/T38) and retrospective human placental perfusion / fetal Doppler datasets remain strictly separated with zero cross-species parameter pooling.",
            "Cross-sectional and endpoint-only observation cards are rejected fail-closed as ineligible for causal state estimation.",
            "Retrospective perfusion EKF/UKF runs track concentration dynamics in reported source units (nM, ng/mL) without estimating unmeasured compartment volumes or physical permeability; Doppler traces preserve exact dt == 0.0 duplicate timestamps in source velocity units.",
            "Advances 0 biological or clinical gates (G1-G8 unchanged); no author was contacted.",
        ],
    }

    # Build CSV summaries (empty string fallback for missing numeric CSV cells)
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
                "condition_number": fmt_opt(reg["condition_number"], ".4f", ""),
                "min_eigenvalue": fmt_opt(reg["min_eigenvalue"], ".6e", ""),
                "max_eigenvalue": fmt_opt(reg["max_eigenvalue"], ".6e", ""),
                "crlb_f_shunt": fmt_opt(crlb["f_shunt"], ".6f", ""),
                "crlb_fouling_scale": fmt_opt(crlb["fouling_scale"], ".6f", ""),
                "crlb_r_cer_share": fmt_opt(crlb["r_cer_share"], ".6f", ""),
                "crlb_delta_r_u": fmt_opt(crlb["delta_r_u_mmHg_s_per_mL"], ".6f", ""),
            })

    filter_csv_rows: list[dict[str, object]] = []
    for scen_name, scen in ovine_bench["scenarios"].items():
        for f_kind in ("ekf", "ukf"):
            fs = scen[f_kind]
            filter_csv_rows.append({
                "domain": "synthetic_ovine_t38",
                "dataset_or_scenario": scen_name,
                "specimen_or_seed_label": f"n_seeds={fs['n_seeds']}",
                "rmse_unit": "normalized_prior_std",
                "filter_kind": f_kind,
                "mode": "50pct_dropout" if scen["dropout_step_stride"] else "full_steps",
                "all_cov_psd": fs["all_cov_psd"],
                "min_cov_eigenvalue": fmt_opt(fs["min_cov_eigenvalue"], ".6e", ""),
                "mean_nis_per_dof": fmt_opt(fs["mean_nis_per_dof"], ".4f", ""),
                "mean_nees_per_dof": fmt_opt(fs["mean_nees_per_dof"], ".4f", ""),
                "primary_rmse": fmt_opt(fs["normalized_latent_rmse"], ".6f", ""),
                "heldout_dropout_rmse": "",
            })
    for item in tracked_perf_results:
        for f_kind, p_key, d_key in (
            ("ekf", "paired_ekf", "fetal_dropout_ekf"),
            ("ukf", "paired_ukf", "fetal_dropout_ukf"),
        ):
            eigs = [v for v in (item[p_key]["min_cov_eigenvalue"], item[d_key]["min_cov_eigenvalue"]) if v is not None]
            filter_csv_rows.append({
                "domain": "tracked_human_perfusion",
                "dataset_or_scenario": neutralize_csv_formula(str(item["study"])),
                "specimen_or_seed_label": neutralize_csv_formula(str(item["placenta_label"])),
                "rmse_unit": neutralize_csv_formula(str(item["unit"])),
                "filter_kind": f_kind,
                "mode": "paired_vs_fetal_dropout",
                "all_cov_psd": bool(item[p_key]["all_cov_psd"] and item[d_key]["all_cov_psd"]),
                "min_cov_eigenvalue": fmt_opt(min(eigs) if eigs else None, ".6e", ""),
                "mean_nis_per_dof": fmt_opt(item[p_key]["mean_nis_per_dof"], ".4f", ""),
                "mean_nees_per_dof": "",
                "primary_rmse": fmt_opt(item[p_key]["fetal_rmse"], ".6f", ""),
                "heldout_dropout_rmse": fmt_opt(item[d_key]["heldout_fetal_rmse"], ".6f", ""),
            })
    if "mathiesen_2020_perfusion" in opt_in_extensions:
        m20 = opt_in_extensions["mathiesen_2020_perfusion"]
        for analyte_key in ("cortisol", "tryptophan"):
            for item in m20[analyte_key]["runs"]:
                for f_kind, p_key, d_key in (
                    ("ekf", "paired_ekf", "fetal_dropout_ekf"),
                    ("ukf", "paired_ukf", "fetal_dropout_ukf"),
                ):
                    eigs = [
                        v
                        for v in (item[p_key]["min_cov_eigenvalue"], item[d_key]["min_cov_eigenvalue"])
                        if v is not None
                    ]
                    filter_csv_rows.append({
                        "domain": "opt_in_mathiesen_2020_perfusion",
                        "dataset_or_scenario": f"mathiesen_2020_{analyte_key}",
                        "specimen_or_seed_label": neutralize_csv_formula(
                            f"run-{item['perfusion_id']} ({item['antagonist']})"
                        ),
                        "rmse_unit": "nM",
                        "filter_kind": f_kind,
                        "mode": "paired_vs_fetal_dropout",
                        "all_cov_psd": bool(item[p_key]["all_cov_psd"] and item[d_key]["all_cov_psd"]),
                        "min_cov_eigenvalue": fmt_opt(min(eigs) if eigs else None, ".6e", ""),
                        "mean_nis_per_dof": fmt_opt(item[p_key]["mean_nis_per_dof"], ".4f", ""),
                        "mean_nees_per_dof": "",
                        "primary_rmse": fmt_opt(item[p_key]["fetal_rmse"], ".6f", ""),
                        "heldout_dropout_rmse": fmt_opt(item[d_key]["heldout_fetal_rmse"], ".6f", ""),
                    })
    if "villanueva_2025_doppler_s2" in opt_in_extensions:
        vs2 = opt_in_extensions["villanueva_2025_doppler_s2"]
        for tr in vs2["waveforms"]:
            filter_csv_rows.append({
                "domain": "opt_in_villanueva_2025_doppler_s2",
                "dataset_or_scenario": neutralize_csv_formula(str(tr["doppler_label"])),
                "specimen_or_seed_label": neutralize_csv_formula(str(tr["case_id"])),
                "rmse_unit": "cm/s (source velocity unit)",
                "filter_kind": "ekf",
                "mode": "full_vs_stride3_dropout",
                "all_cov_psd": bool(tr["ekf_full_all_cov_psd"] and tr["ekf_dropout_all_cov_psd"]),
                "min_cov_eigenvalue": "",
                "mean_nis_per_dof": fmt_opt(tr["full_ekf_mean_nis_per_dof"], ".4f", ""),
                "mean_nees_per_dof": "",
                "primary_rmse": fmt_opt(tr["full_ekf_rmse"], ".6f", ""),
                "heldout_dropout_rmse": fmt_opt(tr["dropout_heldout_ekf_rmse"], ".6f", ""),
            })
            filter_csv_rows.append({
                "domain": "opt_in_villanueva_2025_doppler_s2",
                "dataset_or_scenario": neutralize_csv_formula(str(tr["doppler_label"])),
                "specimen_or_seed_label": neutralize_csv_formula(str(tr["case_id"])),
                "rmse_unit": "cm/s (source velocity unit)",
                "filter_kind": "ukf",
                "mode": "stride3_dropout",
                "all_cov_psd": bool(tr["ukf_dropout_all_cov_psd"]),
                "min_cov_eigenvalue": "",
                "mean_nis_per_dof": fmt_opt(tr["ukf_dropout_mean_nis_per_dof"], ".4f", ""),
                "mean_nees_per_dof": "",
                "primary_rmse": "",
                "heldout_dropout_rmse": fmt_opt(tr["dropout_heldout_ukf_rmse"], ".6f", ""),
            })

    checks_by_id = {row["case"]: row for row in verification_suite["checks"]}
    ver_csv_rows: list[dict[str, object]] = []
    for cid in cse.STATE_ESTIMATION_CHECK_IDS:
        ck = checks_by_id[cid]
        if cid == "linear_gaussian_ekf_ukf_exact_kalman_equivalence":
            metric = f"ekf_err={fmt_opt(ck['ekf_max_mean_err'], '.2e')}; ukf_err={fmt_opt(ck['ukf_max_mean_err'], '.2e')}"
        elif cid == "fim_rank_progression_2_3_3_4_and_crlb":
            ranks_str = ", ".join(
                f"{reg}={ck['observed_ranks'][reg]}"
                for reg in cse.SENSOR_REGIME_CHANNELS
                if reg in ck["observed_ranks"]
            )
            metric = f"ranks=({ranks_str}); cond={fmt_opt(ck['full_combined_condition_number'], '.2f')}"
        elif cid == "ekf_ukf_covariance_psd_and_calibration":
            metric = f"ekf_nis={fmt_opt(ck['ekf_mean_nis_per_dof'], '.3f')}; ukf_nis={fmt_opt(ck['ukf_mean_nis_per_dof'], '.3f')}"
        elif cid == "sensor_dropout_crlb_and_rmse_degradation":
            valid_ratios = [r for r in ck["crlb_inflation_ratios_50pct_dropout"].values() if r is not None]
            min_r = min(valid_ratios) if valid_ratios else None
            metric = f"min_crlb_inflation={fmt_opt(min_r, '.3f')}x" if min_r is not None else "min_crlb_inflation=n/a"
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
    n_total_checks = len(cse.STATE_ESTIMATION_CHECK_IDS)
    n_passed_checks = n_total_checks - len(verification_suite["failed_cases"])
    drop_ratios = checks_by_id["sensor_dropout_crlb_and_rmse_degradation"]["crlb_inflation_ratios_50pct_dropout"]

    eli_runs = [r for r in tracked_perf_results if r["study"] == "eliesen_2024_tofacitinib"]
    man_runs = [r for r in tracked_perf_results if r["study"] == "mandelbrot_2019_dolutegravir"]

    def _perf_highlight(study_label: str, items: list[dict[str, object]], unit: str) -> str:
        paired_ekf = [r["paired_ekf"]["fetal_rmse"] for r in items if r["paired_ekf"]["fetal_rmse"] is not None]
        drop_ekf = [r["fetal_dropout_ekf"]["heldout_fetal_rmse"] for r in items if r["fetal_dropout_ekf"]["heldout_fetal_rmse"] is not None]
        return (
            f"  - {study_label} (`n={len(items)}`): median paired EKF fetal RMSE "
            f"`{fmt_opt(statistics.median(paired_ekf) if paired_ekf else None, '.3f')} {unit}`, "
            f"held-out dropout EKF RMSE `{fmt_opt(statistics.median(drop_ekf) if drop_ekf else None, '.3f')} {unit}`."
        )

    md_lines = [
        "# Module 3B: Causal State Estimation (Continuous-Discrete EKF/UKF) & Structural Observability (FIM/CRLB) Benchmark",
        "",
        "> **Scope & Non-Clinical Notice (Decision D29):** Personal hobby and learning offline",
        "> engineering state-estimation and observability benchmark with visible AI-assisted software",
        "> development. Synthetic ovine dynamics (`T37/T38`) and retrospective human placental perfusion",
        "> / fetal Doppler series remain strictly separated (`cross_species_pooling=False`). Establishes",
        "> **zero** biological validation, clinical setpoints, physiological targets, protocol instructions,",
        "> or gate advancement. Oracle ground-truth states exist solely inside synthetic calibration.",
        "",
        f"- **Execution mode:** `{sanitize_md_inline(execution_mode)}` (`artifacts_directory_consulted={artifacts_consulted}`)",
        "- **Guardrails:** `decision_authorization=D29`, `biological_gates_advanced=0`, `biological_validation_claim=False`, `clinical_setpoints=False`, `procurement_authorized=False`, `cross_species_pooling=False`, `oracle_ground_truth_available_in_deployment=False`",
        f"- **Pinned 6-check verification suite:** `all_verification_gates_passed={bool(verification_suite['all_passed'])}` (`{n_passed_checks}/{n_total_checks}` passed)",
        "",
        "## 1. Read-Only T37/T38 4-Regime Fisher Information Matrix (FIM) & CRLB",
        "",
        "| Sensor Regime | Channels | Rank | Expected | Full Rank | Cond. Number | CRLB `f_shunt` | CRLB `fouling` | CRLB `r_cer_share` | CRLB `delta_r_u` (mmHg*s/mL) |",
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
            f"| `{sanitize_md_inline(scen_name)}` | `{fmt_opt(e['normalized_latent_rmse'], '.4f')}` | `{fmt_opt(u['normalized_latent_rmse'], '.4f')}` | "
            f"`{fmt_opt(e['mean_nis_per_dof'], '.3f')}` | `{fmt_opt(u['mean_nis_per_dof'], '.3f')}` | "
            f"`{fmt_opt(e['mean_nees_per_dof'], '.3f')}` | `{fmt_opt(u['mean_nees_per_dof'], '.3f')}` | "
            f"`{bool(e['all_cov_psd'] and u['all_cov_psd'])}` |"
        )
    md_lines.extend([
        "",
        f"Monte Carlo calibration uses `n_seeds={ovine_bench['n_seeds']}` paired Common Random Numbers (CRN) seeds; "
        "`Norm RMSE` divides each of the 4 latent parameter RMSEs by its prior standard deviation before taking the "
        "root-mean-square (`rmse_unit=normalized_prior_std` in `filter_benchmark_summary.csv`), and "
        f"`Diagnostic Filter Counters` below are cumulative sums across all `{ovine_bench['n_seeds']}` seeds.",
        "",
        "*Note: NEES uses synthetic simulator ground truth solely for offline filter-calibration verification (`oracle_ground_truth_available_in_deployment = False`).*",
        "",
        "### Diagnostic Filter Counters",
        "",
        "| Scenario | Filter | `state_bound_clamps` | `cholesky_jitter_fallbacks` | `sigma_ray_secant_evals` | `sigma_degenerate_fallbacks` |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ])
    for scen_name, scen in ovine_bench["scenarios"].items():
        for f_kind in ("ekf", "ukf"):
            fs = scen[f_kind]
            md_lines.append(
                f"| `{sanitize_md_inline(scen_name)}` | `{f_kind}` | `{fs['state_bound_clamps']}` | "
                f"`{fs['cholesky_jitter_fallbacks']}` | `{fs['sigma_ray_secant_evals']}` | `{fs['sigma_degenerate_fallbacks']}` |"
            )
    md_lines.extend([
        "",
        f"## 3. Pinned {n_total_checks}-Check Verification Summary",
        "",
        "| Check ID | Passed | Summary Metric |",
        "| --- | --- | --- |",
    ])
    for vrow in ver_csv_rows:
        md_lines.append(
            f"| `{sanitize_md_inline(str(vrow['check_id']))}` | `{vrow['passed']}` | `{sanitize_md_inline(str(vrow['summary_metric']))}` |"
        )
    md_lines.extend([
        "",
        "- **50%-dropout CRLB inflation ratios (`full_combined`):** "
        + ", ".join(
            f"`{pname}={fmt_opt(drop_ratios.get(pname), '.3f')}x`"
            for pname in cse.LATENT_PARAM_NAMES
        ),
        f"- **Full-combined synthetic CRLB reference:** `f_shunt={fmt_opt(full_crlb['f_shunt'], '.5f')}`, `fouling={fmt_opt(full_crlb['fouling_scale'], '.5f')}`, `r_cer_share={fmt_opt(full_crlb['r_cer_share'], '.5f')}`, `delta_r_u={fmt_opt(full_crlb['delta_r_u_mmHg_s_per_mL'], '.5f')} mmHg*s/mL`.",
        "",
        "## 4. Dataset Eligibility Guard & Real Tracked Perfusion EKF/UKF",
        "",
        f"- **Cross-sectional cards rejected fail-closed:** `{checks_by_id['cross_sectional_dataset_eligibility_rejection']['cards_rejected']}/{checks_by_id['cross_sectional_dataset_eligibility_rejection']['cards_checked']}` (`Peers 2024` ×2, `Usuda 2023` ×2, `Church 2018`, `Ollivier 2026`)",
        f"- **Tracked closed-circuit ex-vivo human perfusion series filtered:** `{len(tracked_perf_results)}` (`Eliesen 2024` `n = 3` + `Mandelbrot 2019` `n = 5`; `all_cov_psd = {checks_by_id['real_tracked_perfusion_ekf_ukf_convergence']['all_cov_psd']}`)",
        _perf_highlight("Eliesen 2024 tofacitinib", eli_runs, "nM"),
        _perf_highlight("Mandelbrot 2019 dolutegravir", man_runs, "ng/mL"),
        f"- **Opt-in local extensions active:** `{sanitize_md_inline(', '.join(sorted(opt_in_extensions)) or 'none')}`",
    ])
    if "villanueva_2025_doppler_s2" in opt_in_extensions:
        vs2 = opt_in_extensions["villanueva_2025_doppler_s2"]
        md_lines.append(
            f"  - **Villanueva-Baxarias 2025 `Dataset_S2.csv`:** `{vs2['n_waveforms']}` waveforms (`{vs2['n_cases']}` cases × `{vs2['n_doppler_labels']}` Doppler sites, `{vs2['total_samples']}` samples), `{vs2['total_duplicate_timestamps_preserved']}` exact `dt == 0.0` duplicate timestamps preserved across `{vs2['waveforms_with_duplicate_timestamps']}` traces, `all_cov_psd = {vs2['all_cov_psd']}`, median stride-3 (~33%)-dropout held-out EKF RMSE `{fmt_opt(vs2['median_dropout_heldout_ekf_rmse'], '.3f')} cm/s`."
        )
    if "mathiesen_2020_perfusion" in opt_in_extensions:
        m20 = opt_in_extensions["mathiesen_2020_perfusion"]
        rfc = m20["row_filter_counts"]
        md_lines.append(
            f"  - **Mathiesen 2020 `cell_observations.csv`:** Cortisol `{m20['cortisol']['n_runs_filtered']}` runs (`all_cov_psd={m20['cortisol']['all_cov_psd']}`) + Tryptophan `{m20['tryptophan']['n_runs_filtered']}` runs (`all_cov_psd={m20['tryptophan']['all_cov_psd']}`) filtered (`{m20['n_skipped_runs']}` skipped `< 5` paired points; `{rfc['total_csv_rows']}` CSV rows -> `{rfc['fitted_paired_cells']}` fitted paired cells); Cortisol median `k_loss` `none = {fmt_opt(m20['cortisol']['median_none_k_loss_per_min'], '.5f')}` vs `carbenoxolone = {fmt_opt(m20['cortisol']['median_carbenoxolone_k_loss_per_min'], '.5f')} /min`."
        )
    md_lines.extend([
        f"- **Companion files:** `state_estimation_report.json` (full structured payload), `input_manifest.json` (input hashes & mode), `fim_crlb_summary.csv` (4-regime FIM/CRLB), `filter_benchmark_summary.csv` (all synthetic, tracked, and opt-in filter rows with `specimen_or_seed_label` and `rmse_unit`), `verification_suite.csv` ({n_total_checks} pinned checks).",
        "",
        "## Limitations",
        "",
    ])
    for lim in report["limitations"]:
        md_lines.append(f"- {lim}")
    md_lines.append("")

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
        raise VerificationGateError(
            "State estimation verification gate(s) failed: "
            + ", ".join(verification_suite["failed_cases"])
            + f" (bundle published for diagnosis at {out_path})"
        )
    return receipt


def run_state_estimation_benchmark(
    out_dir: str | Path,
    *,
    repo_root: str | Path | None = ".",
    mathiesen_csv: str | Path | None = None,
    villanueva_s2_csv: str | Path | None = None,
) -> dict:
    """Compatibility wrapper delegating to ``causal_state_estimation_benchmark``."""
    return causal_state_estimation_benchmark(
        repo_root,
        out_dir,
        mathiesen_csv=mathiesen_csv,
        villanueva_s2_csv=villanueva_s2_csv,
    )
