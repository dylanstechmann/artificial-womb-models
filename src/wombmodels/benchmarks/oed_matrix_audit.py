"""Benchmark Runner: OED & Falsifiable Discriminating-Experiment Matrix Synthesizer.

Authorized under Decision D29 (living subpackage ``src/wombmodels/benchmarks/``;
100% Python standard library). Executes strictly read-only synthesis over existing
D29 models (Modules 1B, 2A-placental, 2A-diffusion, 2B, 3A, 3B, 3C) and tracked
Wave F / Wave G JSON summaries under ``config/colab_studies/``.

Publishes a deterministic, receipt-backed bundle
(``dimensional_oed_test_matrix_benchmark``):
- ``input_manifest.json``
- ``oed_matrix_report.json``
- ``oed_test_matrix.csv``
- ``sensor_addition_curve.csv``
- ``REPORT.md``
- ``reproduction_plan.json``
- ``receipt.json``

Mathematical model-discrimination tables only:
``protocol_instruction: false``, ``clinical_setpoints: false``,
``procurement_authorized: false``, ``cross_species_pooling: false``,
``biological_gates_advanced: 0``, ``simulation_only: true``.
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
from ..benchmarks import placental_transport as pt
from ..engineering import experimental_design as oed
from ._io import (
    build_d29_provenance,
    fmt_opt,
    neutralize_csv_formula,
    read_bounded_json_object,
    resolve_validated_repo_root,
)

RESULT_KIND = "dimensional_oed_test_matrix_benchmark"  # SECRETS-GUARD-IGNORE: public bundle kind identifier

T38_FIXTURE_REL = Path(D29_TRACKED_INPUT_PATHS["t38_ovine_fixture"])
T39_FIXTURE_REL = Path(D29_TRACKED_INPUT_PATHS["t39_ovine_handoff_fixture"])
ASHLEY_OBS_REL = Path(D29_TRACKED_INPUT_PATHS["ashley"])
WAVE_F_NUTS_REL = Path("config/colab_studies/wave_f_2026_12_29/study_3_2_nuts_identifiability_summary.json")
WAVE_F_PARETO_REL = Path("config/colab_studies/wave_f_2026_12_29/study_3_4_pareto_summary.json")
WAVE_G_DIFF_REL = Path("config/colab_studies/wave_g_2026_12_29/study_3_1_3d_diffusion_summary.json")

OED_MATRIX_CSV_COLUMNS: tuple[str, ...] = (
    "design_id",
    "domain",
    "species_and_material_scope",
    "perturbation_summary",
    "observables_summary",
    "competing_models",
    "param_dim",
    "effective_rank",
    "full_rank",
    "log_det_fim",
    "log_det_fim_regularized",
    "a_opt_trace_cov",
    "e_opt_min_eig",
    "condition_number",
    "delta_nll",
    "delta_bic",
    "exceeds_delta_nll_3p84",
    "recommended_discriminator",
    "protocol_instruction",
    "clinical_setpoints",
    "procurement_authorized",
    "simulation_only",
    "price",
    "note",
)

SENSOR_ADDITION_CSV_COLUMNS: tuple[str, ...] = (
    "step",
    "added_channel",
    "n_channels",
    "active_channels",
    "effective_rank",
    "full_rank",
    "log_det_fim",
    "log_det_fim_regularized",
    "delta_log_det_regularized",
    "a_opt_trace_cov",
    "e_opt_min_eig",
    "condition_number",
    "crlb_f_shunt",
    "crlb_fouling_scale",
    "crlb_r_cer_share",
    "crlb_delta_r_u",
)


def _format_oed_matrix_rows(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    formatted: list[dict[str, object]] = []
    for row in rows:
        formatted.append({
            "design_id": neutralize_csv_formula(str(row["design_id"])),
            "domain": neutralize_csv_formula(str(row["domain"])),
            "species_and_material_scope": neutralize_csv_formula(str(row["species_and_material_scope"])),
            "perturbation_summary": neutralize_csv_formula(str(row["perturbation_summary"])),
            "observables_summary": neutralize_csv_formula(str(row["observables_summary"])),
            "competing_models": neutralize_csv_formula(str(row["competing_models"])),
            "param_dim": int(row["param_dim"]),
            "effective_rank": int(row["effective_rank"]),
            "full_rank": "true" if row["full_rank"] else "false",
            "log_det_fim": fmt_opt(row["log_det_fim"], ".6f", fallback=""),
            "log_det_fim_regularized": f"{float(row['log_det_fim_regularized']):.6f}",
            "a_opt_trace_cov": fmt_opt(row["a_opt_trace_cov"], ".6e", fallback=""),
            "e_opt_min_eig": f"{float(row['e_opt_min_eig']):.6e}",
            "condition_number": fmt_opt(row["condition_number"], ".4f", fallback=""),
            "delta_nll": f"{float(row['delta_nll']):.6f}",
            "delta_bic": f"{float(row['delta_bic']):.6f}",
            "exceeds_delta_nll_3p84": "true" if row["exceeds_delta_nll_3p84"] else "false",
            "recommended_discriminator": "true" if row["recommended_discriminator"] else "false",
            "protocol_instruction": "false",
            "clinical_setpoints": "false",
            "procurement_authorized": "false",
            "simulation_only": "true",
            "price": "",
            "note": neutralize_csv_formula(str(row["note"])),
        })
    return formatted


def _format_sensor_curve_rows(curve: list[dict[str, object]]) -> list[dict[str, object]]:
    formatted: list[dict[str, object]] = []
    for row in curve:
        formatted.append({
            "step": int(row["step"]),
            "added_channel": neutralize_csv_formula(str(row["added_channel"])),
            "n_channels": int(row["n_channels"]),
            "active_channels": neutralize_csv_formula(";".join(str(c) for c in row["active_channels"])),
            "effective_rank": int(row["effective_rank"]),
            "full_rank": "true" if row["full_rank"] else "false",
            "log_det_fim": fmt_opt(row["log_det_fim"], ".6f", fallback=""),
            "log_det_fim_regularized": f"{float(row['log_det_fim_regularized']):.6f}",
            "delta_log_det_regularized": f"{float(row['delta_log_det_regularized']):.6f}",
            "a_opt_trace_cov": fmt_opt(row["a_opt_trace_cov"], ".6e", fallback=""),
            "e_opt_min_eig": f"{float(row['e_opt_min_eig']):.6e}",
            "condition_number": fmt_opt(row["condition_number"], ".4f", fallback=""),
            "crlb_f_shunt": fmt_opt(row["crlb_f_shunt"], ".6f", fallback=""),
            "crlb_fouling_scale": fmt_opt(row["crlb_fouling_scale"], ".6f", fallback=""),
            "crlb_r_cer_share": fmt_opt(row["crlb_r_cer_share"], ".6f", fallback=""),
            "crlb_delta_r_u": fmt_opt(row["crlb_delta_r_u"], ".6f", fallback=""),
        })
    return formatted


def _render_report_md(report: dict[str, object]) -> str:
    suite = report["verification_suite"]
    domains = report["domains"]
    lines = [
        "# OED & Falsifiable Discriminating-Experiment Matrix Benchmark (`oed-test-matrix-benchmark`)",
        "",
        "> **Research & Framing Boundary:** Personal hobby and learning open research software developed with AI assistance under Decision **D29** (`100%` pure Python stdlib). Synthesizes strictly mathematical model-discrimination tables across existing read-only D29 modules (`1B`, `2A-placental`, `2A-diffusion`, `2B`, `3A`, `3B/3C`) and Wave F/G summaries. **Zero** biological or clinical gates advanced (`protocol_instruction: false`, `clinical_setpoints: false`, `procurement_authorized: false`, `cross_species_pooling: false`, `biological_gates_advanced: 0`, `simulation_only: true`).",
        "",
        "## Verification Gates (`6/6` Pinned Checks)",
        "",
        f"- **All verification gates passed:** `{suite['all_passed']}` (`{len(oed.OED_VERIFICATION_CHECK_IDS) - len(suite['failed_cases'])}/{len(oed.OED_VERIFICATION_CHECK_IDS)}`)",
        "",
        "| Check ID | Passed |",
        "| --- | --- |",
    ]
    for ch in suite["checks"]:
        lines.append(f"| `{ch['case']}` | `{ch['passed']}` |")

    lines.extend([
        "",
        "## Cross-Domain Falsifiable Test Matrix Summary",
        "",
        "| Design ID | Domain | Rank | `log det FIM` | `cond(FIM)` | `Delta NLL` | `Delta BIC` | Recommended |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ])
    for row in report["oed_test_matrix"]:
        lines.append(
            f"| `{row['design_id']}` | `{row['domain']}` | `{row['effective_rank']}/{row['param_dim']}` | "
            f"{fmt_opt(row['log_det_fim'], '.3f', fallback='singular')} | "
            f"{fmt_opt(row['condition_number'], '.2f', fallback='inf')} | "
            f"{float(row['delta_nll']):.2f} | {float(row['delta_bic']):.2f} | "
            f"`{row['recommended_discriminator']}` |"
        )

    lines.extend([
        "",
        "## Domain 6: Greedy D-Optimal Sensor Addition Curve (`bulk_only` -> `full_combined`)",
        "",
        "| Step | Added Channel | `n_ch` | Rank | `log det(FIM+eps*I)` | `cond(FIM)` | `CRLB(f_shunt)` | `CRLB(fouling)` | `CRLB(r_cer)` | `CRLB(delta_r_u)` |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for s in report["sensor_addition_curve"]:
        lines.append(
            f"| {int(s['step'])} | `{s['added_channel']}` | {int(s['n_channels'])} | {int(s['effective_rank'])}/4 | "
            f"{float(s['log_det_fim_regularized']):.3f} | {fmt_opt(s['condition_number'], '.2f', fallback='inf')} | "
            f"{fmt_opt(s['crlb_f_shunt'], '.4f', fallback='inf')} | "
            f"{fmt_opt(s['crlb_fouling_scale'], '.4f', fallback='inf')} | "
            f"{fmt_opt(s['crlb_r_cer_share'], '.4f', fallback='inf')} | "
            f"{fmt_opt(s['crlb_delta_r_u'], '.4f', fallback='inf')} |"
        )

    d1 = domains["mod_1b_niche_mechanics"]
    d2 = domains["mod_2a_placental_transport"]
    d3 = domains["mod_2a_avascular_diffusion"]
    d4 = domains["mod_2b_metabolic_partitioning"]
    d5 = domains["mod_3a_ap_oxygenator_hydraulics"]
    d6 = domains["mod_3b_3c_estimation_and_control"]
    lines.extend([
        "",
        "## Key Quantitative Anchors by Domain",
        "",
        f"- **Mod 1B (`niche_mechanics.py`):** Probe pair `3 um` vs `15 um` yields exact `{float(d1['poroelastic_scaling_ratio']):.1f}x` poroelastic vs `{float(d1['viscoelastic_scaling_ratio']):.1f}x` viscoelastic scaling (`tau_poro`: `{float(d1['tau_poro_3um_s']):.1f} s` -> `{float(d1['tau_poro_15um_s']):.1f} s`); `T_hold >= 500-1000 s` eliminates short-hold truncation bias.",
        f"- **Mod 2A-placental (`placental_transport.py`):** Tracked `Ashley 2022` (`n = {d2['ashley_2022_tracked_anchor']['n_placentas']}`) 4-part mass balance closes to `{float(d2['ashley_2022_tracked_anchor']['max_conservation_abs_residual_pmol_min_g']):.2e}` while naive maternal-loss proxies overestimate fetal delivery by `{float(d2['ashley_2022_tracked_anchor']['naive_overestimation_factor_min']):.2f}x-{float(d2['ashley_2022_tracked_anchor']['naive_overestimation_factor_max']):.2f}x`.",
        f"- **Mod 2A-diffusion (`reaction_diffusion.py` + Wave G):** Isocapnic `{float(d3['isocapnic_co2_fraction_pct']):.2f}%` CO2 restores `pH_bath` from `{float(d3['bath_ph_comparison']['hyperbaric_6p5psi_fixed_5pct_co2']):.4f}` to `{float(d3['bath_ph_comparison']['hyperbaric_6p5psi_isocapnic_3p42pct_co2']):.4f}`, matching Wave G's `33.3%-37.6%` acidotic-yet-normoxic curved-C regime (`b = 600 um`).",
        f"- **Mod 2B (`metabolic_partitioning.py`):** Full `Cit+Glu+Suc+Mal` panel attains exact rank `5` (`cond = {float(d4['designs'][-1]['jtj_condition_number']):.2f}`), whereas `Cit+Mal` (rank `3`) and `Cit+Suc+Mal` (rank `4`, no Glu) leave T3 confounded (`Delta NLL = 0.0`).",
        f"- **Mod 3A (`ap_oxygenator_hydraulics.py`, strictly non-biological `Hb=0`):** Multi-flow Wilson & hydraulic sweeps break single-flow rank-1 collinearity (`rank 1 -> 2`) for `(k_blood, k_mem)` and `(R_visc, K_minor)` with every recommended draw `< 5%` of `{float(d5['designs'][1]['v_prime_mL']):.1f} mL` prime (`Giersiepen/Zhang HI ratio = {float(d5['hemolysis_three_law_discrimination']['giersiepen_over_zhang_ratio']):.2f}x`).",
        f"- **Mod 3B/3C (`causal_state_estimation.py`, `closed_loop_ap_control.py` + Wave F):** Greedy sensor addition drives rank `2 -> 4` (`cond = {float(d6['sensor_addition_curve'][-1]['condition_number']):.2f}`); `T39` Phase-1 knots (`Delta NLL = {float(d6['t39_phase1_vs_post_settle']['phase1_discrimination']['delta_nll']):.1f}`) avoid post-settle washout (`{float(d6['t39_phase1_vs_post_settle']['post_settle_discrimination']['delta_nll']):.3f}`, Wave F contraction `0.0376 -> 0.9325`); AR(1) `k = 3` reduces null false alarms across all tested `rho` against Cell 6 stealth flow drift.",
        "",
        "## Limitations & Non-Clinical Boundary",
        "",
        "- Every table here is a mathematical model-discrimination design computed over existing D29 software fixtures (`simulation_only: true`, `protocol_instruction: false`).",
        "- Species and material scopes remain strictly separated (`cross_species_pooling: false`); no wet-lab culture protocol, clinical setpoint, or procurement action is authorized.",
        "",
    ])
    return "\n".join(lines)


def oed_test_matrix_benchmark(
    repo_root: Path | None,
    output: Path,
) -> dict[str, object]:
    """Run the 6-domain OED test-matrix benchmark and publish a deterministic receipt bundle."""
    _raw_root, root = resolve_validated_repo_root(repo_root)

    # 1. Load tracked inputs strictly read-only from validated repo_root
    t38_raw, t38_cfg = read_bounded_json_object(
        root / T38_FIXTURE_REL, "T38 ovine observability fixture", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    t39_raw, t39_cfg = read_bounded_json_object(
        root / T39_FIXTURE_REL, "T39 ovine handoff fixture", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    ashley_raw, _ashley_json = read_bounded_json_object(
        root / ASHLEY_OBS_REL, "Ashley 2022 tracked observation JSON", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    wf_nuts_raw, wf_nuts = read_bounded_json_object(
        root / WAVE_F_NUTS_REL, "Wave F Study 3.2 NUTS summary", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    wf_pareto_raw, wf_pareto = read_bounded_json_object(
        root / WAVE_F_PARETO_REL, "Wave F Study 3.4 Pareto summary", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )
    wg_diff_raw, wg_diff = read_bounded_json_object(
        root / WAVE_G_DIFF_REL, "Wave G Study 3.1 3D diffusion summary", max_bytes=MAX_JSON_BYTES, repo_root=root, root_hint=True
    )

    ashley_analysis = pt.analyze_ashley_mass_balance(root / ASHLEY_OBS_REL, repo_root=root)

    # 2. Synthesize 6-domain OED matrix & run 6 pinned verification gates
    oed_data = oed.synthesize_all_domains_oed_matrix(
        t38_cfg=t38_cfg,
        t39_cfg=t39_cfg,
        ashley_analysis=ashley_analysis,
        wave_f_nuts_summary=wf_nuts,
        wave_f_pareto_summary=wf_pareto,
        wave_g_summary=wg_diff,
    )
    verification_suite = oed.run_oed_verification_suite(oed_data)

    # 3. Assemble tracked input manifest & provenance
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
        "ashley_2022_vitamin_d_perfusion": {
            "path": ASHLEY_OBS_REL.as_posix(),
            "size_bytes": len(ashley_raw),
            "sha256": sha256(ashley_raw),
        },
        "wave_f_study_3_2_nuts_summary": {
            "path": WAVE_F_NUTS_REL.as_posix(),
            "size_bytes": len(wf_nuts_raw),
            "sha256": sha256(wf_nuts_raw),
        },
        "wave_f_study_3_4_pareto_summary": {
            "path": WAVE_F_PARETO_REL.as_posix(),
            "size_bytes": len(wf_pareto_raw),
            "sha256": sha256(wf_pareto_raw),
        },
        "wave_g_study_3_1_3d_diffusion_summary": {
            "path": WAVE_G_DIFF_REL.as_posix(),
            "size_bytes": len(wg_diff_raw),
            "sha256": sha256(wg_diff_raw),
        },
    }
    input_manifest = {
        "schema_version": 1,
        "benchmark": RESULT_KIND,
        "mode": "clean_checkout_tracked_anchors",
        "tracked_inputs": tracked_manifest,
        "opt_in_external_inputs": {},
    }

    top_prov, meta_prov = build_d29_provenance(
        species_and_material_scope=(
            "Strictly separated mathematical OED synthesis across 6 D29 domains: inert hydrogel/murine niche mechanics "
            "(1B), Homo sapiens ex-vivo cotyledon (2A-placental), separated Mus musculus & Homo sapiens avascular "
            "diffusion (2A-diffusion + Wave G), Mus musculus 13C TCA network (2B), strictly non-biological Hb=0 mock "
            "circulation loop (3A), and synthetic Ovis aries T38/T39 estimation & control (3B/3C + Wave F); zero "
            "cross-species pooling"
        ),
        developmental_stage="cross_domain_mathematical_model_discrimination_oed",
        execution_mode="clean_checkout_tracked_anchors",
        artifacts_directory_consulted=False,
        credits=[
            "Decision D29 pure-stdlib models (Modules 1B, 2A, 2B, 3A, 3B, 3C) and tracked Wave F / Wave G summaries",
            "Ashley et al. (2022, eLife 11:e71094) 4-part human placental mass balance",
            "Aguilera-Castrejon et al. (2021), Jauniaux et al. (2000), Solmonson et al. (2022)",
            "Hemolysis laws: Giersiepen et al. (1990), Heuser & Opitz (1980), Zhang et al. (2011); ASTM F1841",
        ],
        extra_guardrails={
            "simulation_only": True,
            "all_prices_null": True,
            "mathematical_model_discrimination_only": True,
        },
    )

    report: dict[str, object] = {
        "schema_version": 1,
        "bundle_kind": RESULT_KIND,
        "benchmark_id": "oed_falsifiable_discriminating_experiment_matrix",
        **top_prov,
        "simulation_only": True,
        "all_prices_null": True,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "verification_suite": verification_suite,
        "domains": oed_data["domains"],
        "oed_test_matrix": oed_data["oed_test_matrix"],
        "sensor_addition_curve": oed_data["sensor_addition_curve"],
    }

    input_manifest_raw = json_bytes(input_manifest)
    report_raw = json_bytes(report)
    matrix_csv = csv_bytes(list(OED_MATRIX_CSV_COLUMNS), _format_oed_matrix_rows(oed_data["oed_test_matrix"]))
    curve_csv = csv_bytes(list(SENSOR_ADDITION_CSV_COLUMNS), _format_sensor_curve_rows(oed_data["sensor_addition_curve"]))
    report_md = _render_report_md(report).encode("utf-8")

    metadata = {
        **meta_prov,
        "simulation_only": True,
        "all_prices_null": True,
        "all_verification_gates_passed": bool(verification_suite["all_passed"]),
        "n_verification_gates": len(oed.OED_VERIFICATION_CHECK_IDS),
        "n_domains": len(oed.OED_DOMAIN_IDS),
        "n_test_matrix_rows": len(oed_data["oed_test_matrix"]),
        "n_sensor_addition_steps": len(oed_data["sensor_addition_curve"]),
    }

    receipt = publish_bundle(
        output,
        kind=RESULT_KIND,
        input_raw=input_manifest_raw,
        files={
            "input_manifest.json": input_manifest_raw,
            "oed_matrix_report.json": report_raw,
            "oed_test_matrix.csv": matrix_csv,
            "sensor_addition_curve.csv": curve_csv,
            "REPORT.md": report_md,
        },
        metadata=metadata,
    )
    if not verification_suite["all_passed"]:
        raise VerificationGateError(
            "OED test-matrix verification gate(s) failed: "
            + ", ".join(verification_suite["failed_cases"])
            + f" (bundle published for diagnosis at {output})"
        )
    return receipt
