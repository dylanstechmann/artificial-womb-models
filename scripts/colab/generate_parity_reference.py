"""Pure-stdlib parity reference generator, counterexample finalizer & receipt tool for Wave F.

100% pure Python standard library (zero third-party imports). Generates the exact
pure-stdlib Stage 0 parity reference uploaded to Colab GPU Studies 3.4 and 3.2,
refines GPU-shortlisted adversarial counterexamples locally through Module 3C's
causal online EKF + failover simulator (`run_opt_in_scenario_replay`), sanitizes
host/VM paths out of tracked JSON summaries, and builds/verifies the deterministic
SHA-256 receipt in `config/colab_studies/wave_f_2026_12_29/receipt.json`.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

ROOT_DEFAULT = Path(__file__).resolve().parents[2]
if str(ROOT_DEFAULT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DEFAULT / "src"))

from wombmodels.artifacts import InputError, json_bytes, read_json, sha256  # noqa: E402
from wombmodels.engineering import _t37_t38_adapter as adapter  # noqa: E402
from wombmodels.engineering import ap_oxygenator_hydraulics as ap3a  # noqa: E402
from wombmodels.engineering import causal_state_estimation as cse3b  # noqa: E402
from wombmodels.engineering import closed_loop_ap_control as cl3c  # noqa: E402

WAVE_F_ID = "wave-f-colab-pareto-and-bayesian-identifiability-2026-12-29"

CORE_PINNED_INPUT_PATHS: tuple[str, ...] = (
    "src/wombmodels/engineering/ap_oxygenator_hydraulics.py",
    "src/wombmodels/engineering/_t37_t38_adapter.py",
    "src/wombmodels/engineering/causal_state_estimation.py",
    "src/wombmodels/engineering/closed_loop_ap_control.py",
    "src/wombmodels/benchmarks/closed_loop_control_audit.py",
    "examples/ovine_observability_fixture.json",
    "examples/ovine_handoff_compatibility_fixture.json",
)

DEFAULT_WAVE_F_TRACKED_PATHS: tuple[str, ...] = (
    "scripts/colab/generate_parity_reference.py",
    "scripts/colab/study_3_4_pareto_and_control_sweep.py",
    "scripts/colab/study_3_2_bayesian_nuts_identifiability.py",
    "config/colab_studies/wave_f_2026_12_29/study_3_4_pareto_summary.json",
    "config/colab_studies/wave_f_2026_12_29/study_3_2_nuts_identifiability_summary.json",
    "examples/colab_counterexamples/01_high_shunt_fouling_cerebral_steal_wall.json",
    "examples/colab_counterexamples/02_stealth_flow_bias_reactive_pi_collapse.json",
    "examples/colab_counterexamples/03_high_rho_ar1_failover_stress.json",
    "examples/colab_counterexamples/04_t39_overshoot_with_sensor_bias.json",
    "examples/colab_counterexamples/05_bulk_only_shunt_fouling_ridge_twin_a.json",
    "examples/colab_counterexamples/06_bulk_only_shunt_fouling_ridge_twin_b.json",
)

COUNTEREXAMPLE_FILENAMES: dict[str, str] = {
    "cerebral_steal": "01_high_shunt_fouling_cerebral_steal_wall.json",
    "stealth_bias_collapse": "02_stealth_flow_bias_reactive_pi_collapse.json",
    "high_rho_ar1": "03_high_rho_ar1_failover_stress.json",
    "t39_overshoot_bias": "04_t39_overshoot_with_sensor_bias.json",
    "ridge_twin_a": "05_bulk_only_shunt_fouling_ridge_twin_a.json",
    "ridge_twin_b": "06_bulk_only_shunt_fouling_ridge_twin_b.json",
}

STANDARD_GUARDRAILS: dict[str, object] = {
    "biological_gates_advanced": 0,
    "clinical_setpoints": False,
    "procurement_authorized": False,
    "cross_species_pooling": False,
    "oracle_ground_truth_available_in_deployment": False,
    "simulation_only": True,
}

_STRIP_KEYS: frozenset[str] = frozenset({
    "vm_id",
    "workspace_dir",
    "venv_dir",
    "local_path",
    "remote_path",
    "kernel_id",
    "cli_session_name",
    "host_path",
})

_FORBIDDEN_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"/content/"),
    re.compile(r"/workspace(?:/|$)"),
    re.compile(r"/home/[^/\s]+"),
    re.compile(r"/Users/[^/\s]+"),
    re.compile(r"[A-Za-z]:\\"),
    re.compile(r"\bgpu-(?:t4|l4|a100|h100|g4)-[a-z0-9-]+\b"),
)

# Exact 18 baseline geometries matching ap_oxygenator_hydraulics.run_ap_design_pareto_sweep
MODULE_3A_BASELINE_GRID: tuple[tuple[str, str, float, float, float, float, float, float], ...] = (
    ("pmp_compact_0p05_d220", "hollow_fiber_pmp", 0.05, 220.0, 28.0, 50.0, 120.0, 520.0),
    ("pmp_compact_0p065_d260", "hollow_fiber_pmp", 0.065, 260.0, 32.0, 50.0, 120.0, 520.0),
    ("pmp_thick_0p065_d260_m120", "hollow_fiber_pmp", 0.065, 260.0, 32.0, 120.0, 120.0, 520.0),
    ("pmp_dual_0p13_d260", "hollow_fiber_pmp", 0.13, 260.0, 32.0, 50.0, 120.0, 520.0),
    ("pmp_dual_0p13_d260_long", "hollow_fiber_pmp", 0.13, 260.0, 52.0, 80.0, 120.0, 520.0),
    ("pmp_dual_0p13_d360", "hollow_fiber_pmp", 0.13, 360.0, 36.0, 50.0, 120.0, 520.0),
    ("pmp_mid_0p18_d300", "hollow_fiber_pmp", 0.18, 300.0, 38.0, 50.0, 120.0, 520.0),
    ("pmp_mid_0p18_d300_thick", "hollow_fiber_pmp", 0.18, 300.0, 54.0, 110.0, 120.0, 520.0),
    ("pmp_mid_0p18_d420", "hollow_fiber_pmp", 0.18, 420.0, 40.0, 50.0, 120.0, 520.0),
    ("pmp_large_0p25_d340", "hollow_fiber_pmp", 0.25, 340.0, 42.0, 50.0, 120.0, 520.0),
    ("pmp_large_0p25_d480", "hollow_fiber_pmp", 0.25, 480.0, 44.0, 50.0, 120.0, 520.0),
    ("pdms_ufluid_0p04_d140", "microfluidic_pdms", 0.04, 140.0, 40.0, 40.0, 309.5, 1700.0),
    ("pdms_ufluid_0p06_d180", "microfluidic_pdms", 0.06, 180.0, 45.0, 40.0, 309.5, 1700.0),
    ("pdms_ufluid_0p08_d200", "microfluidic_pdms", 0.08, 200.0, 45.0, 40.0, 309.5, 1700.0),
    ("pdms_ufluid_0p08_d200_thick", "microfluidic_pdms", 0.08, 200.0, 65.0, 120.0, 309.5, 1700.0),
    ("pdms_ufluid_0p10_d240", "microfluidic_pdms", 0.10, 240.0, 50.0, 40.0, 309.5, 1700.0),
    ("pdms_ufluid_0p12_d280", "microfluidic_pdms", 0.12, 280.0, 50.0, 40.0, 309.5, 1700.0),
    ("pdms_ufluid_0p16_d320", "microfluidic_pdms", 0.16, 320.0, 55.0, 40.0, 309.5, 1700.0),
)


def evaluate_module_3a_unrounded(
    *,
    design_id: str,
    cohort: str,
    membrane_kind: str,
    cannulation_mode: str,
    blood_flow_mL_min: float,
    sweep_ratio: float,
    exchange_area_m2: float,
    hydraulic_diameter_um: float,
    blood_path_length_mm: float,
    membrane_thickness_um: float,
    arterial_cannula_id_mm: float,
    venous_cannula_id_mm: float,
    cannula_length_mm: float,
    n_steps: int = 40,
) -> dict[str, object]:
    """Evaluate one Module 3A human_fetal_hbf design with full unrounded float64 precision."""
    prof = ap3a.BLOOD_PROFILES["human_fetal_hbf"]
    if membrane_kind == "hollow_fiber_pmp":
        p_o2, p_co2, tort = 120.0, 520.0, 1.8
    elif membrane_kind == "microfluidic_pdms":
        p_o2, p_co2, tort = 309.5, 1700.0, 1.2
    else:
        raise InputError(f"Unsupported membrane_kind: {membrane_kind!r}")

    dh_m = hydraulic_diameter_um * 1e-6
    prime_mL = exchange_area_m2 * (dh_m / 4.0) * 1e6 + 2.0
    geom = ap3a.OxygenatorGeometry(
        name=design_id,
        membrane_kind=membrane_kind,
        exchange_area_m2=exchange_area_m2,
        priming_volume_mL=prime_mL,
        hydraulic_diameter_m=dh_m,
        blood_path_length_m=blood_path_length_mm * 1e-3,
        membrane_thickness_m=membrane_thickness_um * 1e-6,
        membrane_permeability_o2_barrer=p_o2,
        membrane_permeability_co2_barrer=p_co2,
        pressure_tortuosity_factor=tort,
    )
    gas = ap3a.solve_oxygenator_axial_ode(
        geom,
        prof,
        blood_flow_mL_min=blood_flow_mL_min,
        sweep_flow_mL_min=blood_flow_mL_min * sweep_ratio,
        inlet_po2_mmHg=19.0,
        inlet_pco2_mmHg=51.0,
        n_steps=n_steps,
    )
    hyd = ap3a._circuit_hydraulics_for_mode(
        cannulation_mode,
        blood_flow_mL_min=blood_flow_mL_min,
        arterial_cannula_id_mm=arterial_cannula_id_mm,
        arterial_cannula_length_mm=cannula_length_mm,
        venous_cannula_id_mm=venous_cannula_id_mm,
        venous_cannula_length_mm=cannula_length_mm,
        oxygenator=geom,
        viscosity_Pa_s=prof.viscosity_Pa_s,
    )
    exposures = [(float(s["wall_shear_Pa"]), float(s["residence_time_s"])) for s in hyd["segments"]]
    hemo = ap3a.hemolysis_sensitivity_envelope(
        exposures,
        hemoglobin_g_per_dL=prof.hemoglobin_g_per_dL,
        hematocrit_pct=prof.hematocrit_pct,
        blood_flow_mL_min=blood_flow_mL_min,
        circuit_volume_mL=float(hyd["circuit_priming_volume_mL"]),
        duration_min=240.0,
    )
    return {
        "design_id": design_id,
        "cohort": cohort,
        "profile_id": prof.profile_id,
        "membrane_kind": membrane_kind,
        "cannulation_mode": cannulation_mode,
        "blood_flow_mL_min": float(blood_flow_mL_min),
        "sweep_ratio": float(sweep_ratio),
        "exchange_area_m2": float(exchange_area_m2),
        "hydraulic_diameter_um": float(hydraulic_diameter_um),
        "blood_path_length_mm": float(blood_path_length_mm),
        "membrane_thickness_um": float(membrane_thickness_um),
        "arterial_cannula_id_mm": float(arterial_cannula_id_mm),
        "venous_cannula_id_mm": float(venous_cannula_id_mm),
        "cannula_length_mm": float(cannula_length_mm),
        "oxygenator_priming_volume_mL": float(prime_mL),
        "circuit_priming_volume_mL": float(hyd["circuit_priming_volume_mL"]),
        "oxygenator_delta_p_mmHg": float(hyd["oxygenator_dp_total_mmHg"]),
        "total_delta_p_mmHg": float(hyd["circuit_dp_total_mmHg"]),
        "o2_transfer_mL_per_L": float(gas["o2_transfer_mL_per_L"]),
        "o2_transfer_mL_per_min": float(gas["o2_transfer_mL_per_min"]),
        "co2_removal_mL_per_min": float(gas["co2_removal_mL_per_min"]),
        "outlet_so2_pct": float(gas["outlet_so2_pct"]),
        "outlet_po2_mmHg": float(gas["outlet_po2_mmHg"]),
        "outlet_pco2_mmHg": float(gas["outlet_pco2_mmHg"]),
        "outlet_ph": float(gas["outlet_ph"]),
        "n_steps_effective": int(gas["n_steps_effective"]),
        "stiffness_auto_refined": bool(gas["stiffness_auto_refined"]),
        "hemolysis_hi_zhang_single_pass": float(hemo["zhang_2011"]["single_pass_hi"]),
        "hemolysis_hi_heuser_single_pass": float(hemo["heuser_opitz_1980"]["single_pass_hi"]),
        "hemolysis_hi_giersiepen_single_pass": float(hemo["giersiepen_1990"]["single_pass_hi"]),
        "predicted_nih_zhang_g_per_100L": float(hemo["zhang_2011"]["predicted_nih_g_per_100L"]),
        "predicted_nih_heuser_g_per_100L": float(hemo["heuser_opitz_1980"]["predicted_nih_g_per_100L"]),
        "predicted_nih_giersiepen_g_per_100L": float(hemo["giersiepen_1990"]["predicted_nih_g_per_100L"]),
        "hemolysis_loop_saturated_zhang": bool(hemo["zhang_2011"]["loop_hi_saturated"]),
        "hemolysis_loop_saturated_heuser": bool(hemo["heuser_opitz_1980"]["loop_hi_saturated"]),
        "hemolysis_loop_saturated_giersiepen": bool(hemo["giersiepen_1990"]["loop_hi_saturated"]),
    }


def _simulate_t39_continuous_plateau(
    base_params: dict,
    times: Sequence[float],
    theta3: Sequence[float],
    peak_overshoot_extra_ru: float,
    *,
    substeps: int = 4,
) -> dict[str, object]:
    """Simulate continuous T39 plateau R_u(t): 10 (<15s), 22+extra ([15,35)s), 22 (>=35s)."""
    base_ru = float(base_params["hemodynamics"]["umbilical_resistance_mmHg_s_per_mL"])

    def _ru(t_s: float) -> float:
        if t_s < 15.0:
            return base_ru
        if t_s < 35.0:
            return 22.0 + float(peak_overshoot_extra_ru)
        return 22.0

    phys = list(adapter.t37_initial_state(base_params)[:6])
    states: list[list[float]] = [list(phys)]
    ru0 = _ru(float(times[0]))
    lat0 = (float(theta3[0]), float(theta3[1]), float(theta3[2]), ru0 - base_ru)
    obs: list[list[float]] = [
        adapter.ovine_actuated_observe(
            phys, lat0, base_params, adapter.ALL_OVINE_OBS_CHANNELS, r_u_override_mmHg_s_per_mL=ru0
        )
    ]
    for k in range(len(times) - 1):
        t_k = float(times[k])
        dt = float(times[k + 1]) - t_k
        ru_k = _ru(t_k)
        lat_k = (float(theta3[0]), float(theta3[1]), float(theta3[2]), ru_k - base_ru)
        phys, _ = adapter.ovine_actuated_step(
            phys, lat_k, dt, base_params, r_u_override_mmHg_s_per_mL=ru_k, substeps=substeps
        )
        ru_next = _ru(float(times[k + 1]))
        lat_next = (float(theta3[0]), float(theta3[1]), float(theta3[2]), ru_next - base_ru)
        states.append(list(phys))
        obs.append(
            adapter.ovine_actuated_observe(
                phys, lat_next, base_params, adapter.ALL_OVINE_OBS_CHANNELS, r_u_override_mmHg_s_per_mL=ru_next
            )
        )
    return {
        "theta3": [float(v) for v in theta3],
        "peak_overshoot_extra_ru": float(peak_overshoot_extra_ru),
        "times_s": [float(t) for t in times],
        "states_6": states,
        "observations_12ch": obs,
    }


def build_parity_reference(repo_root: Path) -> dict[str, object]:
    """Generate unrounded pure-stdlib parity targets across Modules 3A, 3B, 3C & T37/T38/T39."""
    t38_cfg, _ = read_json(repo_root / "examples" / "ovine_observability_fixture.json")
    t39_cfg, _ = read_json(repo_root / "examples" / "ovine_handoff_compatibility_fixture.json")
    base_t38 = adapter.validate_t38_base_params(t38_cfg)

    # 1. Module 3A: 18 baseline geometries x 2 cohorts + 2 stiff/saturated probes = 38 unrounded cases
    m3a_cases: list[dict[str, object]] = []
    for cohort, flow, mode, art_id, ven_id, clen in (
        ("24wk_VAA", 66.6, "VAA", 1.0, 1.4, 35.0),
        ("28wk_VA", 110.4, "VA", 1.0, 1.4, 35.0),
    ):
        for did, mkind, area, dh, plen, mem, _po2, _pco2 in MODULE_3A_BASELINE_GRID:
            m3a_cases.append(
                evaluate_module_3a_unrounded(
                    design_id=f"{cohort}_{did}",
                    cohort=cohort,
                    membrane_kind=mkind,
                    cannulation_mode=mode,
                    blood_flow_mL_min=flow,
                    sweep_ratio=2.0,
                    exchange_area_m2=area,
                    hydraulic_diameter_um=dh,
                    blood_path_length_mm=plen,
                    membrane_thickness_um=mem,
                    arterial_cannula_id_mm=art_id,
                    venous_cannula_id_mm=ven_id,
                    cannula_length_mm=clen,
                    n_steps=40,
                )
            )

    # Stiff-refined probe (high area, thin PDMS, low sweep ratio -> max_rate / 40 > 1.5, stiffness_auto_refined=True)
    m3a_cases.append(
        evaluate_module_3a_unrounded(
            design_id="probe_stiff_auto_refined_pdms",
            cohort="24wk_VAA",
            membrane_kind="microfluidic_pdms",
            cannulation_mode="VAA",
            blood_flow_mL_min=66.6,
            sweep_ratio=0.20,
            exchange_area_m2=0.45,
            hydraulic_diameter_um=100.0,
            blood_path_length_mm=20.0,
            membrane_thickness_um=25.0,
            arterial_cannula_id_mm=1.0,
            venous_cannula_id_mm=1.4,
            cannula_length_mm=35.0,
            n_steps=40,
        )
    )
    # High-shear saturated-loop probe inside 28wk_VA design box (narrow 0.65 mm VA cannula)
    m3a_cases.append(
        evaluate_module_3a_unrounded(
            design_id="probe_loop_saturated_va_periviable",
            cohort="28wk_VA",
            membrane_kind="hollow_fiber_pmp",
            cannulation_mode="VA",
            blood_flow_mL_min=110.4,
            sweep_ratio=2.0,
            exchange_area_m2=0.10,
            hydraulic_diameter_um=200.0,
            blood_path_length_mm=35.0,
            membrane_thickness_um=50.0,
            arterial_cannula_id_mm=0.65,
            venous_cannula_id_mm=0.95,
            cannula_length_mm=50.0,
            n_steps=40,
        )
    )

    # 2. T37/T38 8 actuated trajectories (both pinned ovine_actuated_step and fast_t37_actuated_step)
    t38_times = [5.0 * k for k in range(9)]  # 0..40 s
    actuated_specs = (
        ("nominal_zero_ctrl", (0.0, 1.0, 1.0 / 3.0, 0.0), 0.0, 0.0),
        ("m3b_nominal_zero_ctrl", (0.25, 0.75, 0.35, 3.0), 0.0, 0.0),
        ("m3b_severe_zero_ctrl", (0.45, 0.50, 0.45, 8.0), 0.0, 0.0),
        ("actuated_pump_6_gas_20", (0.25, 0.75, 0.35, 5.0), 20.0, 6.0),
        ("actuated_pump_12_gas_60", (0.30, 0.60, 0.40, 10.0), 60.0, 12.0),
        ("actuated_pump_15_gas_90", (0.15, 0.85, 0.33, 14.0), 90.0, 15.0),
        ("actuated_neg_gas_minus20", (0.10, 1.15, 0.28, 2.0), -20.0, 2.0),
        ("actuated_high_r_cer_share", (0.20, 0.80, 0.60, 6.0), 35.0, 8.0),
    )
    t37_trajs: list[dict[str, object]] = []
    init6 = list(adapter.t37_initial_state(base_t38)[:6])
    for name, theta, u_gas, u_pump in actuated_specs:
        phys_pin = list(init6)
        phys_fast = list(init6)
        states_pin = [list(phys_pin)]
        states_fast = [list(phys_fast)]
        obs_pin = [
            adapter.ovine_actuated_observe(
                phys_pin, theta, base_t38, adapter.ALL_OVINE_OBS_CHANNELS,
                u_gas_mmHg=u_gas, u_pump_mmHg=u_pump,
            )
        ]
        _, obs0_fast = adapter.fast_t37_actuated_rhs_and_observe(
            phys_fast, theta, base_t38, adapter.ALL_OVINE_OBS_CHANNELS,
            u_gas_mmHg=u_gas, u_pump_mmHg=u_pump,
        )
        obs_fast = [list(obs0_fast)]
        for k in range(len(t38_times) - 1):
            dt = t38_times[k + 1] - t38_times[k]
            phys_pin, _ = adapter.ovine_actuated_step(
                phys_pin, theta, dt, base_t38, u_gas_mmHg=u_gas, u_pump_mmHg=u_pump, substeps=2
            )
            phys_fast = adapter.fast_t37_actuated_step(
                phys_fast, theta, dt, base_t38, u_gas_mmHg=u_gas, u_pump_mmHg=u_pump, substeps=2
            )
            states_pin.append(list(phys_pin))
            states_fast.append(list(phys_fast))
            obs_pin.append(
                adapter.ovine_actuated_observe(
                    phys_pin, theta, base_t38, adapter.ALL_OVINE_OBS_CHANNELS,
                    u_gas_mmHg=u_gas, u_pump_mmHg=u_pump,
                )
            )
            _, of_k = adapter.fast_t37_actuated_rhs_and_observe(
                phys_fast, theta, base_t38, adapter.ALL_OVINE_OBS_CHANNELS,
                u_gas_mmHg=u_gas, u_pump_mmHg=u_pump,
            )
            obs_fast.append(list(of_k))
        t37_trajs.append({
            "case_id": name,
            "theta": [float(v) for v in theta],
            "u_gas_mmHg": float(u_gas),
            "u_pump_mmHg": float(u_pump),
            "times_s": t38_times,
            "substeps": 2,
            "states_pinned_6": states_pin,
            "states_fast_6": states_fast,
            "observations_pinned_12ch": obs_pin,
            "observations_fast_12ch": obs_fast,
        })

    # 3. All 4 pinned T39 handoff worlds on continuous 26-timestamp knot grid
    t39_worlds: list[dict[str, object]] = []
    base_t39, _exp_t39, t39_times, _ = adapter.t39_continuous_grid_and_schedule(t39_cfg, "staged_change")
    base_ru_t39 = float(base_t39["hemodynamics"]["umbilical_resistance_mmHg_s_per_mL"])
    for wname in adapter.T39_WORLD_NAMES:
        _, _, w_times, ru_fn = adapter.t39_continuous_grid_and_schedule(t39_cfg, wname)
        phys = list(adapter.t37_initial_state(base_t39)[:6])
        ru0 = float(ru_fn(float(w_times[0])))
        states = [list(phys)]
        obs = [
            adapter.ovine_actuated_observe(
                phys, (0.0, 1.0, 1.0 / 3.0, ru0 - base_ru_t39), base_t39,
                adapter.ALL_OVINE_OBS_CHANNELS, r_u_override_mmHg_s_per_mL=ru0,
            )
        ]
        ru_sched_vals = [ru0]
        for k in range(len(w_times) - 1):
            dt = float(w_times[k + 1]) - float(w_times[k])
            ru_k = float(ru_fn(float(w_times[k])))
            phys, _ = adapter.ovine_actuated_step(
                phys, (0.0, 1.0, 1.0 / 3.0, ru_k - base_ru_t39), dt, base_t39,
                r_u_override_mmHg_s_per_mL=ru_k, substeps=4,
            )
            ru_next = float(ru_fn(float(w_times[k + 1])))
            ru_sched_vals.append(ru_next)
            states.append(list(phys))
            obs.append(
                adapter.ovine_actuated_observe(
                    phys, (0.0, 1.0, 1.0 / 3.0, ru_next - base_ru_t39), base_t39,
                    adapter.ALL_OVINE_OBS_CHANNELS, r_u_override_mmHg_s_per_mL=ru_next,
                )
            )
        t39_worlds.append({
            "world": wname,
            "times_s": [float(t) for t in w_times],
            "ru_schedule": ru_sched_vals,
            "substeps": 4,
            "states_6": states,
            "observations_12ch": obs,
        })

    # 4. Continuous T39 overshoot plateau probes for Study 3.2 Cells 9-10
    t39_probes = [
        _simulate_t39_continuous_plateau(base_t39, t39_times, (0.15, 0.85, 0.35), extra, substeps=4)
        for extra in (0.0, 6.0, 10.0)
    ]

    # 5. Module 3C deterministic noiseless policy rollouts + synthetic ovine hemolysis probe
    m3c_times = [2.5 * k for k in range(13)]  # horizon 30 s, dt 2.5 s
    m3c_theta = (0.25, 0.70, 0.36, 6.0)
    m3c_bounds = cl3c.ActuatorBounds(u_pump_max_mmHg=18.0)
    m3c_nom_ref = cl3c._nominal_reference_trajectory(base_t38, m3c_times, substeps=2)
    m3c_rollouts: list[dict[str, object]] = []
    for pol in ("open_loop_baseline", "reactive_bulk_pi", "oracle_reference_bound"):
        res = cl3c.simulate_closed_loop_ap(
            base_t38,
            times=m3c_times,
            theta_true=m3c_theta,
            policy=pol,
            sensor_regime="full_combined" if pol == "oracle_reference_bound" else "bulk_only",
            nominal_ref=m3c_nom_ref,
            actuator_bounds=m3c_bounds,
            noise_seed=None,
            sensor_bias={"umbilical_mL_per_s": -0.08} if pol == "reactive_bulk_pi" else None,
            bias_onset_s=10.0,
            substeps=2,
        )
        m3c_rollouts.append({
            "policy": pol,
            "diagnostic_only": pol == "oracle_reference_bound",
            "theta_true": list(m3c_theta),
            "times_s": m3c_times,
            "u_pump_max_mmHg": 18.0,
            "sensor_bias": {"umbilical_mL_per_s": -0.08} if pol == "reactive_bulk_pi" else {},
            "bias_onset_s": 10.0,
            "collapsed": bool(res["collapsed"]),
            "composite_closed_loop_cost": float(res["composite_closed_loop_cost"]),
            "peak_arterial_pressure_mmHg": float(res["peak_arterial_pressure_mmHg"]),
            "min_cerebral_do2_mL_per_s": float(res["min_cerebral_do2_mL_per_s"]),
            "cumulative_cerebral_do2_mL": float(res["cumulative_cerebral_do2_mL"]),
            "cerebral_do2_rmse_mL_per_s": float(res["cerebral_do2_rmse_mL_per_s"]),
            "umbilical_flow_rmse_mL_per_s": float(res["umbilical_flow_rmse_mL_per_s"]),
            "peak_u_pump_mmHg": float(res["peak_u_pump_mmHg"]),
            "mean_u_pump_mmHg": float(res["mean_u_pump_mmHg"]),
            "peak_u_gas_mmHg": float(res["peak_u_gas_mmHg"]),
            "final_physical_state": [float(v) for v in res["final_physical_state"]],
            "hemolysis_giersiepen_hi": float(res["hemolysis"]["laws"]["giersiepen_1990"]["hi"]),
            "hemolysis_heuser_hi": float(res["hemolysis"]["laws"]["heuser_opitz_1980"]["hi"]),
            "hemolysis_zhang_hi": float(res["hemolysis"]["laws"]["zhang_2011"]["hi"]),
            "hemolysis_giersiepen_nih_g_per_100L": float(res["hemolysis"]["laws"]["giersiepen_1990"]["nih_g_per_100L"]),
            "hemolysis_zhang_nih_g_per_100L": float(res["hemolysis"]["laws"]["zhang_2011"]["nih_g_per_100L"]),
        })

    hemo_probe_dt = [2.5, 2.5, 5.0, 5.0]
    hemo_probe_qu = [0.55, 0.72, 0.90, 1.05]
    hemo_probe_up = [0.0, 4.0, 10.0, 16.0]
    hemo_probe = cl3c.compute_closed_loop_hemolysis_envelope(hemo_probe_dt, hemo_probe_qu, hemo_probe_up)

    # 6. Module 3B FIM/CRLB exact references
    fim_nom_full = cse3b.compute_ovine_fim_and_crlb(
        t38_cfg, theta_nominal=(0.25, 0.75, 0.35, 3.0), times=tuple(t38_times), dropout_step_stride=None
    )
    fim_nom_drop = cse3b.compute_ovine_fim_and_crlb(
        t38_cfg, theta_nominal=(0.25, 0.75, 0.35, 3.0), times=tuple(t38_times), dropout_step_stride=2
    )
    fim_sev_full = cse3b.compute_ovine_fim_and_crlb(
        t38_cfg, theta_nominal=(0.45, 0.50, 0.45, 8.0), times=tuple(t38_times), dropout_step_stride=None
    )

    def _compact_fim(fim_out: dict[str, object]) -> dict[str, object]:
        out: dict[str, object] = {}
        for rname, rdata in fim_out["regimes"].items():
            out[rname] = {
                "rank": int(rdata["rank"]),
                "condition_number": None if rdata["condition_number"] is None else float(rdata["condition_number"]),
                "crlb_std": {
                    k: (None if v is None else float(v))
                    for k, v in rdata["crlb_std"].items()
                },
            }
        return out

    return {
        "schema_version": 1,
        "wave_id": WAVE_F_ID,
        "guardrails": dict(STANDARD_GUARDRAILS),
        "ovine_obs_channels": list(adapter.ALL_OVINE_OBS_CHANNELS),
        "ovine_obs_sigmas": {k: float(v) for k, v in cse3b.OVINE_OBS_SIGMAS.items()},
        "synthetic_ovine_hemolysis_context": dict(cl3c.SYNTHETIC_OVINE_HEMOLYSIS_CONTEXT),
        "m3c_nominal_reference_30s_dt2p5": {
            k: [float(v) for v in vals] for k, vals in m3c_nom_ref.items()
        },
        "module_3a_unrounded_cases": m3a_cases,
        "t37_t38_actuated_trajectories": t37_trajs,
        "t39_handoff_worlds": t39_worlds,
        "t39_continuous_overshoot_probes": t39_probes,
        "module_3c_policy_rollouts": m3c_rollouts,
        "ovine_hemolysis_probe": {
            "step_dt_s": hemo_probe_dt,
            "step_qu_mL_per_s": hemo_probe_qu,
            "step_u_pump_mmHg": hemo_probe_up,
            "result": hemo_probe,
        },
        "module_3b_fim_crlb": {
            "nominal_full": _compact_fim(fim_nom_full),
            "nominal_50pct_dropout": _compact_fim(fim_nom_drop),
            "severe_full": _compact_fim(fim_sev_full),
        },
    }


def _strip_forbidden_keys(obj: object) -> object:
    if isinstance(obj, dict):
        return {
            k: _strip_forbidden_keys(v)
            for k, v in obj.items()
            if k not in _STRIP_KEYS
        }
    if isinstance(obj, list):
        return [_strip_forbidden_keys(item) for item in obj]
    return obj


def _assert_no_forbidden_strings_or_nonfinite(obj: object, path: str = "$") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            _assert_no_forbidden_strings_or_nonfinite(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_forbidden_strings_or_nonfinite(item, f"{path}[{idx}]")
    elif isinstance(obj, float):
        if not math.isfinite(obj):
            raise InputError(f"Non-finite float at {path}: {obj!r}")
    elif isinstance(obj, str):
        for pat in _FORBIDDEN_PATH_PATTERNS:
            if pat.search(obj):
                raise InputError(f"Host/Colab path or VM identifier leaked at {path}: {obj!r}")


def _assert_standard_guardrails(payload: Mapping[str, object]) -> None:
    guardrails = payload.get("guardrails")
    if not isinstance(guardrails, Mapping):
        raise InputError("Summary payload must include a 'guardrails' mapping")
    for key, expected in STANDARD_GUARDRAILS.items():
        if key not in guardrails or guardrails[key] != expected:
            raise InputError(f"Guardrail {key!r} must equal {expected!r}, got {guardrails.get(key)!r}")


def sanitize_summary_payload(payload: Mapping[str, object]) -> dict[str, object]:
    """Strip transient Colab/host metadata keys and enforce path-free non-clinical guardrails."""
    if not isinstance(payload, Mapping):
        raise InputError("Summary payload must be a JSON object")
    cleaned = _strip_forbidden_keys(dict(payload))
    assert isinstance(cleaned, dict)
    _assert_standard_guardrails(cleaned)
    _assert_no_forbidden_strings_or_nonfinite(cleaned)
    return cleaned


def _pick_best_candidate(
    t38_cfg: dict,
    t39_cfg: dict,
    candidates: Sequence[Mapping[str, object]],
    archetype: str,
) -> tuple[dict[str, object], dict[str, object]]:
    """Evaluate shortlisted GPU candidates through exact pure-stdlib Module 3C and pick sharpest valid case."""
    evaluated: list[tuple[tuple[float, ...], dict[str, object], dict[str, object]]] = []
    for raw in candidates:
        cfg = cl3c.validate_scenario_config(dict(raw))
        clean_in = _scenario_cfg_to_input_dict(cfg)
        replay = cl3c.run_opt_in_scenario_replay(t38_cfg, t39_cfg, clean_in)
        pols = replay["policies"]
        ol = pols["open_loop_baseline"]
        pi = pols["reactive_bulk_pi"]
        sup_b = pols["observer_coupled_supervisory_bulk_only"]
        sup_f = pols["observer_coupled_supervisory_full_combined"]
        fg = pols["failover_guarded_supervisory_full_combined"]

        if archetype == "cerebral_steal":
            # Prefer non-collapsed full supervisory beating open-loop and bulk-only under severe multi-fault
            score = (
                1.0 if not fg["collapsed"] and not sup_f["collapsed"] else 0.0,
                1.0 if float(sup_f["composite_closed_loop_cost"]) < float(sup_b["composite_closed_loop_cost"]) else 0.0,
                1.0 if float(sup_f["composite_closed_loop_cost"]) < float(ol["composite_closed_loop_cost"]) else 0.0,
                float(pi["composite_closed_loop_cost"]) - float(sup_f["composite_closed_loop_cost"]),
                float(sup_b["composite_closed_loop_cost"]) - float(sup_f["composite_closed_loop_cost"]),
            )
        elif archetype == "stealth_bias_collapse":
            # Prefer reactive_bulk_pi collapse or extreme windup while failover detects & bounds cost
            score = (
                1.0 if (not fg["collapsed"] and fg["failover_tripped"]) else 0.0,
                1.0 if pi["collapsed"] else 0.0,
                float(pi["composite_closed_loop_cost"]) - float(fg["composite_closed_loop_cost"]),
                -float(fg["composite_closed_loop_cost"]),
            )
        elif archetype == "high_rho_ar1":
            # High ar1_rho (>=0.90), confirm_samples=3, failover detects post-onset & beats reactive_bulk_pi
            det_t = fg["detection_time_s"]
            onset = float(cfg["bias_onset_s"])
            post_onset_det = (det_t is not None) and (float(det_t) >= onset - 1e-12)
            score = (
                1.0 if (not fg["collapsed"] and post_onset_det and float(cfg["ar1_rho"]) >= 0.90) else 0.0,
                float(pi["composite_closed_loop_cost"]) - float(fg["composite_closed_loop_cost"]),
                -float(fg["composite_closed_loop_cost"]),
            )
        elif archetype == "t39_overshoot_bias":
            det_t = fg["detection_time_s"]
            onset = float(cfg["bias_onset_s"])
            post_onset_det = (det_t is not None) and (float(det_t) >= onset - 1e-12)
            score = (
                1.0 if (cfg["handoff_world"] == "overshoot_settle" and not fg["collapsed"] and post_onset_det) else 0.0,
                float(pi["composite_closed_loop_cost"]) - float(fg["composite_closed_loop_cost"]),
                -float(fg["composite_closed_loop_cost"]),
            )
        else:
            raise InputError(f"Unsupported counterexample archetype: {archetype!r}")
        evaluated.append((score, cfg, replay))

    if not evaluated:
        raise InputError(f"No candidates provided for archetype {archetype!r}")
    evaluated.sort(key=lambda item: item[0], reverse=True)
    _, best_cfg, best_replay = evaluated[0]
    # Remove internal computed keys (effective_times_source, n_steps) so saved file matches schema input strictly
    clean_input = _scenario_cfg_to_input_dict(best_cfg)
    return clean_input, best_replay


def _scenario_cfg_to_input_dict(cfg: Mapping[str, object]) -> dict[str, object]:
    """Convert validated scenario dict back into minimal strict schema-v1 JSON input."""
    out: dict[str, object] = {
        "schema_version": 1,
        "scenario_label": str(cfg["scenario_label"]),
        "source_provenance": str(cfg["source_provenance"]),
        "theta_true": [float(v) for v in cfg["theta_true"]],
        "handoff_world": cfg["handoff_world"],
        "u_pump_max_mmHg": float(cfg["u_pump_max_mmHg"]),
        "u_gas_bounds_mmHg": [float(v) for v in cfg["u_gas_bounds_mmHg"]],
        "sensor_bias": {str(k): float(v) for k, v in cfg["sensor_bias"].items()},
        "bias_onset_s": float(cfg["bias_onset_s"]),
        "ar1_rho": float(cfg["ar1_rho"]),
        "confirm_samples": int(cfg["confirm_samples"]),
        "seed": int(cfg["seed"]),
    }
    if cfg["handoff_world"] is None:
        out["horizon_s"] = float(cfg["horizon_s"])
        out["dt_s"] = float(cfg["dt_s"])
    # Validate round-trip strictly
    cl3c.validate_scenario_config(out)
    return out


def finalize_counterexamples(
    repo_root: Path,
    summary_34: Mapping[str, object],
    candidates_34: Mapping[str, object],
    summary_32: Mapping[str, object],
    twins_32: Mapping[str, object],
    out_studies_dir: Path,
    out_counterexamples_dir: Path,
) -> list[dict[str, object]]:
    """Verify shortlisted Colab counterexamples locally via Module 3C and write compact tracked files."""
    t38_cfg, _ = read_json(repo_root / "examples" / "ovine_observability_fixture.json")
    t39_cfg, _ = read_json(repo_root / "examples" / "ovine_handoff_compatibility_fixture.json")

    out_studies_dir.mkdir(parents=True, exist_ok=True)
    out_counterexamples_dir.mkdir(parents=True, exist_ok=True)

    exported_summaries: list[dict[str, object]] = []
    # 1. Four Study 3.4B counterexamples refined through exact Module 3C online-EKF + failover replay
    by_arch = candidates_34.get("candidates_by_archetype")
    if not isinstance(by_arch, Mapping):
        raise InputError("candidates_34 missing 'candidates_by_archetype'")
    for arch in ("cerebral_steal", "stealth_bias_collapse", "high_rho_ar1", "t39_overshoot_bias"):
        raw_list = by_arch.get(arch)
        if not isinstance(raw_list, list) or not raw_list:
            raise InputError(f"candidates_34 missing non-empty list for archetype {arch!r}")
        best_input, best_replay = _pick_best_candidate(t38_cfg, t39_cfg, raw_list, arch)
        fname = COUNTEREXAMPLE_FILENAMES[arch]
        out_path = out_counterexamples_dir / fname
        out_path.write_bytes(json_bytes(best_input))
        pols = best_replay["policies"]
        exported_summaries.append({
            "archetype": arch,
            "file": f"examples/colab_counterexamples/{fname}",
            "scenario_label": best_input["scenario_label"],
            "open_loop_cost": float(pols["open_loop_baseline"]["composite_closed_loop_cost"]),
            "reactive_bulk_pi_cost": float(pols["reactive_bulk_pi"]["composite_closed_loop_cost"]),
            "reactive_bulk_pi_collapsed": bool(pols["reactive_bulk_pi"]["collapsed"]),
            "supervisory_bulk_only_cost": float(pols["observer_coupled_supervisory_bulk_only"]["composite_closed_loop_cost"]),
            "supervisory_full_combined_cost": float(pols["observer_coupled_supervisory_full_combined"]["composite_closed_loop_cost"]),
            "failover_guarded_cost": float(pols["failover_guarded_supervisory_full_combined"]["composite_closed_loop_cost"]),
            "failover_tripped": bool(pols["failover_guarded_supervisory_full_combined"]["failover_tripped"]),
            "detection_time_s": pols["failover_guarded_supervisory_full_combined"]["detection_time_s"],
        })

    # 2. Two Study 3.2 bulk_only posterior-ridge twins
    for twin_key in ("ridge_twin_a", "ridge_twin_b"):
        raw_cfg = twins_32.get(twin_key)
        if not isinstance(raw_cfg, Mapping):
            raise InputError(f"twins_32 missing {twin_key!r}")
        validated = cl3c.validate_scenario_config(dict(raw_cfg))
        clean_input = _scenario_cfg_to_input_dict(validated)
        replay = cl3c.run_opt_in_scenario_replay(t38_cfg, t39_cfg, clean_input)
        fname = COUNTEREXAMPLE_FILENAMES[twin_key]
        out_path = out_counterexamples_dir / fname
        out_path.write_bytes(json_bytes(clean_input))
        pols = replay["policies"]
        exported_summaries.append({
            "archetype": twin_key,
            "file": f"examples/colab_counterexamples/{fname}",
            "scenario_label": clean_input["scenario_label"],
            "open_loop_min_cerebral_do2": float(pols["open_loop_baseline"]["min_cerebral_do2_mL_per_s"]),
            "supervisory_bulk_only_cost": float(pols["observer_coupled_supervisory_bulk_only"]["composite_closed_loop_cost"]),
            "supervisory_full_combined_cost": float(pols["observer_coupled_supervisory_full_combined"]["composite_closed_loop_cost"]),
            "failover_guarded_cost": float(pols["failover_guarded_supervisory_full_combined"]["composite_closed_loop_cost"]),
        })

    # 3. Attach pure-stdlib finalized replay table and sanitize both tracked summaries
    s34_copy = dict(summary_34)
    s34_copy["local_stdlib_counterexample_replays"] = [
        row for row in exported_summaries if row["archetype"] not in ("ridge_twin_a", "ridge_twin_b")
    ]
    s34_clean = sanitize_summary_payload(s34_copy)
    (out_studies_dir / "study_3_4_pareto_summary.json").write_bytes(json_bytes(s34_clean))

    s32_copy = dict(summary_32)
    s32_copy["local_stdlib_ridge_twin_replays"] = [
        row for row in exported_summaries if row["archetype"] in ("ridge_twin_a", "ridge_twin_b")
    ]
    s32_clean = sanitize_summary_payload(s32_copy)
    (out_studies_dir / "study_3_2_nuts_identifiability_summary.json").write_bytes(json_bytes(s32_clean))

    return exported_summaries


def build_wave_f_receipt(
    repo_root: Path,
    tracked_rel_paths: Sequence[str] = DEFAULT_WAVE_F_TRACKED_PATHS,
) -> dict[str, object]:
    """Build deterministic, timestamp-free, host-path-free SHA-256 receipt for Wave F files."""
    tracked_hashes: dict[str, dict[str, object]] = {}
    for rel in sorted(set(tracked_rel_paths)):
        path = repo_root / rel
        if path.is_symlink() or not path.is_file():
            raise InputError(f"Missing or invalid tracked Wave F file: {rel}")
        raw = path.read_bytes()
        tracked_hashes[rel] = {
            "sha256": sha256(raw),
            "bytes": len(raw),
        }

    core_hashes: dict[str, dict[str, object]] = {}
    for rel in sorted(CORE_PINNED_INPUT_PATHS):
        path = repo_root / rel
        if path.is_symlink() or not path.is_file():
            raise InputError(f"Missing or invalid core pinned file: {rel}")
        raw = path.read_bytes()
        core_hashes[rel] = {
            "sha256": sha256(raw),
            "bytes": len(raw),
        }

    receipt: dict[str, object] = {
        "schema_version": 1,
        "wave_id": WAVE_F_ID,
        "kind": "external_colab_gpu_counterexample_receipt",
        "guardrails": dict(STANDARD_GUARDRAILS),
        "tracked_wave_f_files": tracked_hashes,
        "pinned_core_stdlib_inputs": core_hashes,
    }
    _assert_no_forbidden_strings_or_nonfinite(receipt)
    return receipt


def verify_wave_f_receipt(repo_root: Path, receipt_path: Path) -> dict[str, object]:
    """Strictly verify every SHA-256 digest and guardrail recorded in a Wave F receipt."""
    receipt, raw = read_json(receipt_path)
    if not isinstance(receipt, dict):
        raise InputError("Wave F receipt must be a JSON object")
    _assert_standard_guardrails(receipt)
    _assert_no_forbidden_strings_or_nonfinite(receipt)
    if b"timestamp" in raw.lower() or b"created_at" in raw.lower():
        raise InputError("Wave F receipt must remain deterministic and omit timestamps")

    mismatches: list[str] = []
    tracked = receipt.get("tracked_wave_f_files")
    core = receipt.get("pinned_core_stdlib_inputs")
    if not isinstance(tracked, dict) or not isinstance(core, dict):
        raise InputError("Wave F receipt missing tracked_wave_f_files or pinned_core_stdlib_inputs")
    missing_core = [k for k in CORE_PINNED_INPUT_PATHS if k not in core]
    if missing_core:
        raise InputError(f"Wave F receipt missing required core pinned inputs: {', '.join(missing_core)}")
    if not tracked:
        raise InputError("Wave F receipt tracked_wave_f_files must be non-empty")

    resolved_root = repo_root.resolve()
    for section_name, mapping in (("tracked", tracked), ("core", core)):
        for rel, info in sorted(mapping.items()):
            rel_p = Path(rel)
            if rel_p.is_absolute() or ".." in rel_p.parts or not rel_p.parts:
                mismatches.append(f"{section_name}:{rel}:unsafe_path")
                continue
            path = repo_root / rel_p
            if path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent != repo_root and repo_root in parent.parents):
                mismatches.append(f"{section_name}:{rel}:symlink")
                continue
            try:
                resolved_path = path.resolve(strict=False)
                if not resolved_path.is_relative_to(resolved_root):
                    mismatches.append(f"{section_name}:{rel}:outside_repo_root")
                    continue
            except OSError:
                mismatches.append(f"{section_name}:{rel}:resolve_error")
                continue
            if not path.is_file():
                mismatches.append(f"{section_name}:{rel}:missing")
                continue
            file_raw = path.read_bytes()
            if sha256(file_raw) != info.get("sha256") or len(file_raw) != info.get("bytes"):
                mismatches.append(f"{section_name}:{rel}:sha256_mismatch")

    if mismatches:
        raise InputError(f"Wave F receipt verification failed: {', '.join(mismatches)}")
    return {
        "all_files_match": True,
        "tracked_files_verified": len(tracked),
        "core_inputs_verified": len(core),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pure-stdlib Wave F Colab parity reference & receipt helper.")
    parser.add_argument("--root", type=Path, default=ROOT_DEFAULT, help="Repository root directory")
    parser.add_argument("--generate-ref", type=Path, help="Write Stage 0 parity_reference.json to this path")
    parser.add_argument("--finalize-counterexamples", action="store_true", help="Refine GPU candidates locally")
    parser.add_argument("--summary-34", type=Path)
    parser.add_argument("--candidates-34", type=Path)
    parser.add_argument("--summary-32", type=Path)
    parser.add_argument("--twins-32", type=Path)
    parser.add_argument("--out-studies-dir", type=Path, default=Path("config/colab_studies/wave_f_2026_12_29"))
    parser.add_argument("--out-counterexamples-dir", type=Path, default=Path("examples/colab_counterexamples"))
    parser.add_argument("--build-receipt", action="store_true", help="Build config/colab_studies/wave_f_2026_12_29/receipt.json")
    parser.add_argument("--verify-receipt", type=Path, help="Verify an existing Wave F receipt.json")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    if args.generate_ref is not None:
        ref = build_parity_reference(root)
        args.generate_ref.parent.mkdir(parents=True, exist_ok=True)
        raw = json_bytes(ref)
        args.generate_ref.write_bytes(raw)
        print(f"Wrote parity reference ({len(raw)} B, sha256={sha256(raw)[:16]})")

    if args.finalize_counterexamples:
        for req_name in ("summary_34", "candidates_34", "summary_32", "twins_32"):
            if getattr(args, req_name) is None:
                raise SystemExit(f"--finalize-counterexamples requires --{req_name.replace('_', '-')}")
        s34, _ = read_json(args.summary_34)
        c34, _ = read_json(args.candidates_34)
        s32, _ = read_json(args.summary_32)
        t32, _ = read_json(args.twins_32)
        out_studies = args.out_studies_dir if args.out_studies_dir.is_absolute() else root / args.out_studies_dir
        out_ce = args.out_counterexamples_dir if args.out_counterexamples_dir.is_absolute() else root / args.out_counterexamples_dir
        exported = finalize_counterexamples(root, s34, c34, s32, t32, out_studies, out_ce)
        print(f"Finalized {len(exported)} counterexamples and sanitized summaries.")

    if args.build_receipt:
        receipt = build_wave_f_receipt(root)
        out_studies = args.out_studies_dir if args.out_studies_dir.is_absolute() else root / args.out_studies_dir
        out_studies.mkdir(parents=True, exist_ok=True)
        receipt_path = out_studies / "receipt.json"
        raw = json_bytes(receipt)
        receipt_path.write_bytes(raw)
        print(f"Wrote receipt ({len(raw)} B, sha256={sha256(raw)[:16]})")

    if args.verify_receipt is not None:
        res = verify_wave_f_receipt(root, args.verify_receipt)
        print(json.dumps(res, sort_keys=True))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
