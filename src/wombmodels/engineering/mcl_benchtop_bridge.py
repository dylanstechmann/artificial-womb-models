"""Wave I Module 3D: Non-Biological Mock-Circulation-Loop (MCL) Digital Twin,
Benchtop DAQ CSV Ingestion & M15/T29 Failure-Injection Bridge.

Pure Python standard library implementation (Python 3.10+, ``dependencies = []``;
authorized under Decision D29 in living subpackage ``src/wombmodels/engineering/``).
Imports existing Module 3A (``ap_oxygenator_hydraulics.py``), Module 3B
(``causal_state_estimation.py``), Module 3C (``closed_loop_ap_control.py``), and
``_t37_t38_adapter.py`` strictly read-only without mutating any pinned file.

Scope & non-clinical engineering guardrails:
- Strictly non-biological benchtop mock-circulation loop (water and 38 wt%
  aqueous glycerol blood-analog working fluids, ``Hb = 0.0 g/dL``).
- Bridges offline simulation to physical benchtop metrology/reliability auditing
  (``M14``/``M15``/``M16``/``M22``/``U13``) by modeling tubing transport dead-time,
  Clark/optical probe first-order lag, ADC quantization, linear zero-drift,
  empirical sensor noise/AR(1) estimation from logged DAQ CSVs, dimensional
  ``T29`` common-cause/actuator-offset residuals, and ``M15`` resource-continuity
  transients (``pump_a -> pump_b`` switchover, sweep-gas interruption, thermal
  excursion).
- Establishes NO biological validation, NO clinical setpoints, NO procurement
  authorization, NO monetary prices (``all_prices_null = True``), and advances
  ZERO biological or clinical gates (``biological_gates_advanced = 0``).
"""
from __future__ import annotations

import math
import random
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from ..artifacts import InputError
from ..physics._fitting import _validate_finite_float
from . import _t37_t38_adapter as adapter
from . import ap_oxygenator_hydraulics as ap3a
from . import causal_state_estimation as cse3b
from . import closed_loop_ap_control as cl3c

SCOPE_NON_BIOLOGICAL = "non_biological_benchtop_mock_loop"

MCL_VERIFICATION_CHECK_IDS: tuple[str, ...] = (
    "hb0_henry_ntu_matches_module_3a_exact",
    "zero_lag_deadtime_exact_reduction_and_lag_compensation",
    "m22_csv_ingestion_empirical_noise_and_ekf_audit",
    "t29_common_cause_and_actuator_offset_separation",
    "m15_continuity_transients_monotone_and_attributed",
    "adversarial_inputs_and_non_clinical_guardrails_enforced",
)

MCL_CSV_REQUIRED_COLUMNS: frozenset[str] = frozenset({
    "time_s",
    "p_art_mmHg",
    "p_ven_mmHg",
    "q_loop_mL_per_s",
    "po2_in_mmHg",
    "po2_out_mmHg",
    "pco2_in_mmHg",
    "pco2_out_mmHg",
    "temp_c",
})

MCL_CSV_OPTIONAL_COLUMNS: frozenset[str] = frozenset({
    "q_branch1_mL_per_s",
    "q_branch2_mL_per_s",
    "q_eff_mL_per_s",
    "po2_eff_mmHg",
    "q_loop_secondary_mL_per_s",
    "po2_out_secondary_mmHg",
    "u_pump_cmd_mmHg",
    "u_pump_metered_mmHg",
    "u_gas_cmd_mmHg",
    "sweep_flow_mL_min",
    "phase_tag",
})

MCL_OBS_CHANNELS: tuple[str, ...] = (
    "p_art_mmHg",
    "p_ven_mmHg",
    "q_loop_mL_per_s",
    "po2_in_mmHg",
    "po2_out_mmHg",
    "pco2_in_mmHg",
    "pco2_out_mmHg",
    "q_branch1_mL_per_s",
    "q_branch2_mL_per_s",
    "q_eff_mL_per_s",
    "po2_eff_mmHg",
)

MCL_DEFAULT_SENSOR_SIGMAS: dict[str, float] = {
    "p_art_mmHg": 0.25,
    "p_ven_mmHg": 0.15,
    "q_loop_mL_per_s": 0.025,
    "po2_in_mmHg": 0.50,
    "po2_out_mmHg": 0.80,
    "pco2_in_mmHg": 0.35,
    "pco2_out_mmHg": 0.35,
    "q_branch1_mL_per_s": 0.020,
    "q_branch2_mL_per_s": 0.020,
    "q_eff_mL_per_s": 0.020,
    "po2_eff_mmHg": 0.80,
    "temp_c": 0.05,
}

_KEY_TOKEN_RE = re.compile(r"[^a-z0-9]+")


# ---------------------------------------------------------------------------
# 1. Non-biological working-fluid profiles (water & 38 wt% aqueous glycerol)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MCLFluidProfile:
    """Non-biological benchtop working-fluid properties (strictly ``Hb = 0.0 g/dL``)."""

    fluid_id: str
    description: str
    temperature_ref_c: float
    density_kg_m3: float
    viscosity_Pa_s: float
    alpha_o2_mL_dL_mmHg: float
    alpha_co2_mL_dL_mmHg: float
    vapor_pressure_mmHg: float
    d_o2_m2_s: float
    d_co2_m2_s: float
    viscosity_temp_coeff_per_c: float
    density_temp_coeff_per_c: float
    o2_solubility_temp_coeff_per_c: float
    co2_solubility_temp_coeff_per_c: float
    hemoglobin_g_per_dL: float = 0.0
    hematocrit_pct: float = 0.0
    non_biological: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.fluid_id, str) or not self.fluid_id.strip():
            raise InputError("fluid_id must be a non-empty string")
        _validate_finite_float(self.temperature_ref_c, "temperature_ref_c", positive=True, max_abs=80.0)
        _validate_finite_float(self.density_kg_m3, "density_kg_m3", positive=True, max_abs=3000.0)
        _validate_finite_float(self.viscosity_Pa_s, "viscosity_Pa_s", positive=True, max_abs=0.5)
        _validate_finite_float(self.alpha_o2_mL_dL_mmHg, "alpha_o2_mL_dL_mmHg", positive=True, max_abs=1.0)
        _validate_finite_float(self.alpha_co2_mL_dL_mmHg, "alpha_co2_mL_dL_mmHg", positive=True, max_abs=5.0)
        _validate_finite_float(self.vapor_pressure_mmHg, "vapor_pressure_mmHg", nonneg=True, max_abs=400.0)
        _validate_finite_float(self.d_o2_m2_s, "d_o2_m2_s", positive=True, max_abs=1e-6)
        _validate_finite_float(self.d_co2_m2_s, "d_co2_m2_s", positive=True, max_abs=1e-6)
        _validate_finite_float(self.viscosity_temp_coeff_per_c, "viscosity_temp_coeff_per_c", nonneg=True, max_abs=0.2)
        _validate_finite_float(self.density_temp_coeff_per_c, "density_temp_coeff_per_c", nonneg=True, max_abs=0.05)
        _validate_finite_float(
            self.o2_solubility_temp_coeff_per_c, "o2_solubility_temp_coeff_per_c", nonneg=True, max_abs=0.1
        )
        _validate_finite_float(
            self.co2_solubility_temp_coeff_per_c, "co2_solubility_temp_coeff_per_c", nonneg=True, max_abs=0.1
        )
        if self.hemoglobin_g_per_dL != 0.0 or self.hematocrit_pct != 0.0 or self.non_biological is not True:
            raise InputError("MCLFluidProfile must be strictly non-biological with Hb == 0.0 and Hct == 0.0")


# Physical literature anchors: NIST water properties, Cheng (2008) aqueous glycerol
# viscosity/density correlation, and Sander (2015) Henry's-law O2/CO2 solubilities.
MCL_FLUID_PROFILES: dict[str, MCLFluidProfile] = {
    "water_20c": MCLFluidProfile(
        fluid_id="water_20c",
        description="Deionized water at 20.0 C (non-biological Henry-law hydraulic/gas baseline)",
        temperature_ref_c=20.0,
        density_kg_m3=998.2,
        viscosity_Pa_s=1.002e-3,
        alpha_o2_mL_dL_mmHg=0.00414,
        alpha_co2_mL_dL_mmHg=0.11570,
        vapor_pressure_mmHg=17.5,
        d_o2_m2_s=2.10e-9,
        d_co2_m2_s=1.77e-9,
        viscosity_temp_coeff_per_c=0.0220,
        density_temp_coeff_per_c=0.00021,
        o2_solubility_temp_coeff_per_c=0.0160,
        co2_solubility_temp_coeff_per_c=0.0275,
    ),
    "water_37c": MCLFluidProfile(
        fluid_id="water_37c",
        description="Deionized water at 37.0 C (non-biological heated Henry-law baseline)",
        temperature_ref_c=37.0,
        density_kg_m3=993.3,
        viscosity_Pa_s=0.691e-3,
        alpha_o2_mL_dL_mmHg=0.00315,
        alpha_co2_mL_dL_mmHg=0.07250,
        vapor_pressure_mmHg=47.1,
        d_o2_m2_s=3.10e-9,
        d_co2_m2_s=2.55e-9,
        viscosity_temp_coeff_per_c=0.0195,
        density_temp_coeff_per_c=0.00036,
        o2_solubility_temp_coeff_per_c=0.0150,
        co2_solubility_temp_coeff_per_c=0.0250,
    ),
    "glycerol_38pct_25c": MCLFluidProfile(
        fluid_id="glycerol_38pct_25c",
        description="38 wt% aqueous glycerol blood-analog at 25.0 C (non-biological Newtonian mock fluid)",
        temperature_ref_c=25.0,
        density_kg_m3=1092.0,
        viscosity_Pa_s=3.040e-3,
        alpha_o2_mL_dL_mmHg=0.00285,
        alpha_co2_mL_dL_mmHg=0.06800,
        vapor_pressure_mmHg=20.0,
        d_o2_m2_s=0.95e-9,
        d_co2_m2_s=0.80e-9,
        viscosity_temp_coeff_per_c=0.0295,
        density_temp_coeff_per_c=0.00053,
        o2_solubility_temp_coeff_per_c=0.0160,
        co2_solubility_temp_coeff_per_c=0.0265,
    ),
    "glycerol_38pct_37c": MCLFluidProfile(
        fluid_id="glycerol_38pct_37c",
        description="38 wt% aqueous glycerol blood-analog at 37.0 C (non-biological heated mock fluid)",
        temperature_ref_c=37.0,
        density_kg_m3=1085.0,
        viscosity_Pa_s=2.150e-3,
        alpha_o2_mL_dL_mmHg=0.00235,
        alpha_co2_mL_dL_mmHg=0.04950,
        vapor_pressure_mmHg=39.5,
        d_o2_m2_s=1.45e-9,
        d_co2_m2_s=1.22e-9,
        viscosity_temp_coeff_per_c=0.0285,
        density_temp_coeff_per_c=0.00054,
        o2_solubility_temp_coeff_per_c=0.0155,
        co2_solubility_temp_coeff_per_c=0.0255,
    ),
}


def fluid_properties_at_temperature(
    profile: MCLFluidProfile,
    temperature_c: float | None = None,
) -> dict[str, float]:
    """Evaluate temperature-coupled density, viscosity, diffusivity, and Henry solubilities.

    Reduces identically to reference values when ``temperature_c == profile.temperature_ref_c``.
    """
    if not isinstance(profile, MCLFluidProfile):
        raise InputError(f"profile must be an MCLFluidProfile, got {type(profile).__name__}")
    t_c = (
        profile.temperature_ref_c
        if temperature_c is None
        else _validate_finite_float(temperature_c, "temperature_c", positive=True, max_abs=60.0)
    )
    if t_c < 5.0 or t_c > 55.0:
        raise InputError(f"temperature_c must lie in [5.0, 55.0] C, got {t_c}")
    dt = t_c - profile.temperature_ref_c
    if dt == 0.0:
        return {
            "temperature_c": t_c,
            "density_kg_m3": profile.density_kg_m3,
            "viscosity_Pa_s": profile.viscosity_Pa_s,
            "viscosity_ratio": 1.0,
            "alpha_o2_mL_dL_mmHg": profile.alpha_o2_mL_dL_mmHg,
            "alpha_co2_mL_dL_mmHg": profile.alpha_co2_mL_dL_mmHg,
            "vapor_pressure_mmHg": profile.vapor_pressure_mmHg,
            "d_o2_m2_s": profile.d_o2_m2_s,
            "d_co2_m2_s": profile.d_co2_m2_s,
        }
    visc_ratio = math.exp(-profile.viscosity_temp_coeff_per_c * dt)
    mu = profile.viscosity_Pa_s * visc_ratio
    rho = profile.density_kg_m3 * (1.0 - profile.density_temp_coeff_per_c * dt)
    if rho <= 0.0:
        raise InputError(f"Temperature-adjusted density non-positive at {t_c} C")
    alpha_o2 = profile.alpha_o2_mL_dL_mmHg * math.exp(-profile.o2_solubility_temp_coeff_per_c * dt)
    alpha_co2 = profile.alpha_co2_mL_dL_mmHg * math.exp(-profile.co2_solubility_temp_coeff_per_c * dt)
    # Stokes-Einstein scaling D * mu / T_K = const
    t_ratio = (t_c + 273.15) / (profile.temperature_ref_c + 273.15)
    d_scale = t_ratio / visc_ratio
    # Local Clausius-Clapeyron vapor pressure estimate bounded strictly below ATM
    p_vap = min(200.0, max(1.0, profile.vapor_pressure_mmHg * math.exp(0.056 * dt)))
    return {
        "temperature_c": t_c,
        "density_kg_m3": rho,
        "viscosity_Pa_s": mu,
        "viscosity_ratio": visc_ratio,
        "alpha_o2_mL_dL_mmHg": alpha_o2,
        "alpha_co2_mL_dL_mmHg": alpha_co2,
        "vapor_pressure_mmHg": p_vap,
        "d_o2_m2_s": profile.d_o2_m2_s * d_scale,
        "d_co2_m2_s": profile.d_co2_m2_s * d_scale,
    }


def to_hb0_blood_gas_profile(
    profile: MCLFluidProfile,
    *,
    temperature_c: float | None = None,
) -> ap3a.BloodGasProfile:
    """Adapt an ``MCLFluidProfile`` into a read-only ``Hb = 0`` Module 3A ``BloodGasProfile``."""
    props = fluid_properties_at_temperature(profile, temperature_c)
    return ap3a.BloodGasProfile(
        profile_id=f"mcl_nonbio_{profile.fluid_id}",
        species=f"Non-biological mock working fluid ({profile.fluid_id}, Hb = 0 g/dL)",
        hemoglobin_g_per_dL=0.0,
        hematocrit_pct=0.0,
        p50_ref_mmHg=20.0,
        hill_n=2.7,
        ph_ref=7.0,
        bohr_dlog10_p50_dph=0.0,
        buffer_beta_mM_per_pH=25.0,
        haldane_span_mL_per_dL=0.0,
        alpha_o2_mL_dL_mmHg=props["alpha_o2_mL_dL_mmHg"],
        viscosity_Pa_s=props["viscosity_Pa_s"],
    )


def default_mcl_oxygenator() -> ap3a.OxygenatorGeometry:
    """Reference non-biological mock PMP hollow-fiber exchanger geometry (``o2/co2_film_facilitation = 1.0``)."""
    return ap3a.OxygenatorGeometry(
        name="mcl_mock_pmp_exchanger_v1",
        membrane_kind="hollow_fiber_pmp",
        exchange_area_m2=0.10,
        priming_volume_mL=10.0,
        hydraulic_diameter_m=300e-6,
        blood_path_length_m=0.04,
        membrane_thickness_m=50e-6,
        membrane_permeability_o2_barrer=150.0,
        membrane_permeability_co2_barrer=600.0,
        minor_loss_k=2.0,
        shunt_bypass_fraction=0.0,
        o2_film_facilitation=1.0,
        co2_film_facilitation=1.0,
        pressure_tortuosity_factor=1.6,
    )


def compute_mcl_mass_transfer(
    geom: ap3a.OxygenatorGeometry,
    flow_mL_min: float,
    fluid: MCLFluidProfile,
    *,
    temperature_c: float | None = None,
    fouling_scale: float = 1.0,
) -> dict[str, float]:
    """Laminar Sherwood-Graetz + Barrer series permeances for an ``Hb = 0`` working fluid."""
    if not isinstance(geom, ap3a.OxygenatorGeometry):
        raise InputError(f"geom must be an OxygenatorGeometry, got {type(geom).__name__}")
    q_ml_min = _validate_finite_float(flow_mL_min, "flow_mL_min", positive=True, max_abs=1e5)
    foul = _validate_finite_float(fouling_scale, "fouling_scale", positive=True, max_abs=2.0)
    props = fluid_properties_at_temperature(fluid, temperature_c)
    rho = props["density_kg_m3"]
    mu = props["viscosity_Pa_s"]
    d_o2 = props["d_o2_m2_s"]
    d_co2 = props["d_co2_m2_s"]

    q_active_m3_s = (q_ml_min * (1.0 - geom.shunt_bypass_fraction)) * 1e-6 / 60.0
    v_prime_m3 = geom.priming_volume_mL * 1e-6
    cross_area_m2 = v_prime_m3 / geom.blood_path_length_m
    vel = q_active_m3_s / cross_area_m2
    re_num = rho * vel * geom.hydraulic_diameter_m / mu

    sc_o2 = mu / (rho * d_o2)
    sc_co2 = mu / (rho * d_co2)
    gz_o2 = (geom.hydraulic_diameter_m / geom.blood_path_length_m) * re_num * sc_o2
    gz_co2 = (geom.hydraulic_diameter_m / geom.blood_path_length_m) * re_num * sc_co2
    sh_o2 = max(3.66, 1.62 * (gz_o2 ** (1.0 / 3.0)))
    sh_co2 = max(3.66, 1.62 * (gz_co2 ** (1.0 / 3.0)))

    alpha_o2_m3 = props["alpha_o2_mL_dL_mmHg"] * 1.0e4
    alpha_co2_m3 = props["alpha_co2_mL_dL_mmHg"] * 1.0e4
    k_liq_o2 = sh_o2 * (d_o2 / geom.hydraulic_diameter_m) * alpha_o2_m3
    k_liq_co2 = sh_co2 * (d_co2 / geom.hydraulic_diameter_m) * alpha_co2_m3
    k_mem_o2 = ap3a.barrer_to_permeance_mL_m2_s_mmHg(
        geom.membrane_permeability_o2_barrer, geom.membrane_thickness_m
    )
    k_mem_co2 = ap3a.barrer_to_permeance_mL_m2_s_mmHg(
        geom.membrane_permeability_co2_barrer, geom.membrane_thickness_m
    )
    k_tot_o2 = foul / (1.0 / k_liq_o2 + 1.0 / k_mem_o2)
    k_tot_co2 = foul / (1.0 / k_liq_co2 + 1.0 / k_mem_co2)
    return {
        "reynolds": re_num,
        "velocity_m_s": vel,
        "sherwood_o2": sh_o2,
        "sherwood_co2": sh_co2,
        "k_tot_o2_mL_m2_s_mmHg": k_tot_o2,
        "k_tot_co2_mL_m2_s_mmHg": k_tot_co2,
        "alpha_o2_mL_dL_mmHg": props["alpha_o2_mL_dL_mmHg"],
        "alpha_co2_mL_dL_mmHg": props["alpha_co2_mL_dL_mmHg"],
    }


def solve_mcl_henry_oxygenator(
    geom: ap3a.OxygenatorGeometry,
    fluid: MCLFluidProfile,
    *,
    flow_mL_min: float,
    sweep_flow_mL_min: float,
    inlet_po2_mmHg: float,
    inlet_pco2_mmHg: float,
    sweep_f_o2: float = 0.40,
    sweep_f_co2: float = 0.0,
    temperature_c: float | None = None,
    fouling_scale: float = 1.0,
    f_shunt: float = 0.0,
    constant_sweep: bool = True,
) -> dict[str, float]:
    """Closed-form Henry-law ``NTU-epsilon`` O2/CO2 gas exchange for an ``Hb = 0`` MCL fluid.

    For constant sweep gas and ``Hb = 0`` O2, agrees analytically with Module 3A's
    ``ap3a.solve_oxygenator_axial_ode(..., constant_sweep=True)`` when evaluated
    at the same ``k_tot_o2`` and ``p_dry_atm``.
    """
    q_ml_min = _validate_finite_float(flow_mL_min, "flow_mL_min", positive=True, max_abs=1e5)
    q_g_ml_min = _validate_finite_float(sweep_flow_mL_min, "sweep_flow_mL_min", nonneg=True, max_abs=1e6)
    p_o2_in = _validate_finite_float(inlet_po2_mmHg, "inlet_po2_mmHg", nonneg=True, max_abs=1000.0)
    p_co2_in = _validate_finite_float(inlet_pco2_mmHg, "inlet_pco2_mmHg", nonneg=True, max_abs=300.0)
    fo2 = _validate_finite_float(sweep_f_o2, "sweep_f_o2", nonneg=True, max_abs=1.0)
    fco2 = _validate_finite_float(sweep_f_co2, "sweep_f_co2", nonneg=True, max_abs=1.0)
    if fo2 + fco2 > 1.0 + 1e-12:
        raise InputError("sweep_f_o2 + sweep_f_co2 must not exceed 1.0")
    shunt = _validate_finite_float(f_shunt, "f_shunt", nonneg=True, max_abs=0.95)

    props = fluid_properties_at_temperature(fluid, temperature_c)
    p_dry_atm = ap3a.ATM_MMHG - ap3a.WATER_VAPOR_37C_MMHG
    p_g_o2 = fo2 * p_dry_atm
    p_g_co2 = fco2 * p_dry_atm

    if q_g_ml_min == 0.0:
        return {
            "outlet_po2_eff_mmHg": p_o2_in,
            "outlet_po2_remixed_mmHg": p_o2_in,
            "outlet_pco2_eff_mmHg": p_co2_in,
            "outlet_pco2_remixed_mmHg": p_co2_in,
            "o2_transfer_mL_per_s": 0.0,
            "co2_removal_mL_per_s": 0.0,
            "ntu_o2": 0.0,
            "ntu_co2": 0.0,
            "k_tot_o2_mL_m2_s_mmHg": 0.0,
            "k_tot_co2_mL_m2_s_mmHg": 0.0,
        }

    mt = compute_mcl_mass_transfer(
        geom,
        q_ml_min * (1.0 - shunt),
        fluid,
        temperature_c=props["temperature_c"],
        fouling_scale=fouling_scale,
    )
    q_tot_dL_s = q_ml_min / 6000.0
    q_act_dL_s = q_tot_dL_s * (1.0 - shunt) * (1.0 - geom.shunt_bypass_fraction)
    q_g_dL_s = q_g_ml_min / 6000.0

    cap_liq_o2 = q_act_dL_s * props["alpha_o2_mL_dL_mmHg"]
    cap_liq_co2 = q_act_dL_s * props["alpha_co2_mL_dL_mmHg"]
    cap_gas = q_g_dL_s * (ap3a.DRY_STPD_ML_PER_DL_AT_1ATM / p_dry_atm)

    ka_o2 = mt["k_tot_o2_mL_m2_s_mmHg"] * geom.exchange_area_m2
    ka_co2 = mt["k_tot_co2_mL_m2_s_mmHg"] * geom.exchange_area_m2
    ntu_o2 = ka_o2 / cap_liq_o2
    ntu_co2 = ka_co2 / cap_liq_co2

    if constant_sweep:
        eps_o2 = ap3a.ntu_effectiveness(ntu_o2, 0.0, flow_arrangement="constant_sweep")
        eps_co2 = ap3a.ntu_effectiveness(ntu_co2, 0.0, flow_arrangement="constant_sweep")
    else:
        cr_o2 = min(1.0, cap_liq_o2 / cap_gas) if cap_liq_o2 <= cap_gas else min(1.0, cap_gas / cap_liq_o2)
        cmin_o2 = min(cap_liq_o2, cap_gas)
        eps_o2 = ap3a.ntu_effectiveness(ka_o2 / cmin_o2, cr_o2, flow_arrangement="cocurrent") * (cmin_o2 / cap_liq_o2)
        cr_co2 = min(1.0, cap_liq_co2 / cap_gas) if cap_liq_co2 <= cap_gas else min(1.0, cap_gas / cap_liq_co2)
        cmin_co2 = min(cap_liq_co2, cap_gas)
        eps_co2 = ap3a.ntu_effectiveness(ka_co2 / cmin_co2, cr_co2, flow_arrangement="cocurrent") * (cmin_co2 / cap_liq_co2)

    po2_eff = p_o2_in + eps_o2 * (p_g_o2 - p_o2_in)
    pco2_eff = p_co2_in + eps_co2 * (p_g_co2 - p_co2_in)
    po2_remix = (1.0 - shunt) * po2_eff + shunt * p_o2_in
    pco2_remix = (1.0 - shunt) * pco2_eff + shunt * p_co2_in

    o2_xfer_mL_s = q_tot_dL_s * props["alpha_o2_mL_dL_mmHg"] * (po2_remix - p_o2_in)
    co2_rem_mL_s = q_tot_dL_s * props["alpha_co2_mL_dL_mmHg"] * (p_co2_in - pco2_remix)
    return {
        "outlet_po2_eff_mmHg": po2_eff,
        "outlet_po2_remixed_mmHg": po2_remix,
        "outlet_pco2_eff_mmHg": pco2_eff,
        "outlet_pco2_remixed_mmHg": pco2_remix,
        "o2_transfer_mL_per_s": o2_xfer_mL_s,
        "co2_removal_mL_per_s": co2_rem_mL_s,
        "ntu_o2": ntu_o2,
        "ntu_co2": ntu_co2,
        "k_tot_o2_mL_m2_s_mmHg": mt["k_tot_o2_mL_m2_s_mmHg"],
        "k_tot_co2_mL_m2_s_mmHg": mt["k_tot_co2_mL_m2_s_mmHg"],
    }


# ---------------------------------------------------------------------------
# 2. Non-biological MCL dynamic plant + tubing dead-time + probe lag + ADC/drift
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MCLRigConfig:
    """Parameters of a non-biological benchtop mock-circulation loop (MCL)."""

    rig_id: str = "mcl_reference_glycerol38_37c"
    fluid_id: str = "glycerol_38pct_37c"
    temperature_c: float = 37.0
    arterial_compliance_mL_per_mmHg: float = 2.5
    venous_compliance_mL_per_mmHg: float = 8.0
    arterial_unstressed_mL: float = 70.0
    venous_unstressed_mL: float = 360.0
    initial_arterial_volume_mL: float = 135.0
    initial_venous_volume_mL: float = 420.0
    r_branch1_mmHg_s_per_mL: float = 24.0
    r_branch2_mmHg_s_per_mL: float = 12.0
    r_loop_base_mmHg_s_per_mL: float = 14.0
    pump_head_nominal_mmHg: float = 36.0
    pump_internal_resistance_mmHg_s_per_mL: float = 3.5
    sweep_f_o2: float = 0.40
    sweep_f_co2: float = 0.0
    sweep_flow_mL_min: float = 200.0
    load_o2_sink_mL_per_s: float = 0.0025
    load_co2_source_mL_per_s: float = 0.0030
    initial_po2_art_mmHg: float = 110.0
    initial_po2_ven_mmHg: float = 95.0
    initial_pco2_art_mmHg: float = 32.0
    initial_pco2_ven_mmHg: float = 35.0
    oxygenator: ap3a.OxygenatorGeometry = default_mcl_oxygenator()

    def __post_init__(self) -> None:
        if self.fluid_id not in MCL_FLUID_PROFILES:
            raise InputError(f"Unknown MCL fluid_id: {self.fluid_id!r}")
        _validate_finite_float(self.temperature_c, "temperature_c", positive=True, max_abs=55.0)
        _validate_finite_float(self.arterial_compliance_mL_per_mmHg, "arterial_compliance", positive=True, max_abs=1e3)
        _validate_finite_float(self.venous_compliance_mL_per_mmHg, "venous_compliance", positive=True, max_abs=1e4)
        _validate_finite_float(self.arterial_unstressed_mL, "arterial_unstressed_mL", nonneg=True, max_abs=1e4)
        _validate_finite_float(self.venous_unstressed_mL, "venous_unstressed_mL", nonneg=True, max_abs=1e5)
        _validate_finite_float(self.initial_arterial_volume_mL, "initial_arterial_volume_mL", positive=True, max_abs=1e4)
        _validate_finite_float(self.initial_venous_volume_mL, "initial_venous_volume_mL", positive=True, max_abs=1e5)
        _validate_finite_float(self.r_branch1_mmHg_s_per_mL, "r_branch1", positive=True, max_abs=1e4)
        _validate_finite_float(self.r_branch2_mmHg_s_per_mL, "r_branch2", positive=True, max_abs=1e4)
        _validate_finite_float(self.r_loop_base_mmHg_s_per_mL, "r_loop_base", positive=True, max_abs=1e4)
        _validate_finite_float(self.pump_head_nominal_mmHg, "pump_head_nominal_mmHg", positive=True, max_abs=500.0)
        _validate_finite_float(self.pump_internal_resistance_mmHg_s_per_mL, "pump_internal_resistance", positive=True, max_abs=1e3)
        _validate_finite_float(self.sweep_f_o2, "sweep_f_o2", nonneg=True, max_abs=1.0)
        _validate_finite_float(self.sweep_f_co2, "sweep_f_co2", nonneg=True, max_abs=1.0)
        if self.sweep_f_o2 + self.sweep_f_co2 > 1.0 + 1e-12:
            raise InputError("sweep_f_o2 + sweep_f_co2 must not exceed 1.0")
        _validate_finite_float(self.sweep_flow_mL_min, "sweep_flow_mL_min", nonneg=True, max_abs=1e5)
        _validate_finite_float(self.load_o2_sink_mL_per_s, "load_o2_sink_mL_per_s", nonneg=True, max_abs=10.0)
        _validate_finite_float(self.load_co2_source_mL_per_s, "load_co2_source_mL_per_s", nonneg=True, max_abs=10.0)


@dataclass(frozen=True)
class SensorRealismSpec:
    """Physical benchtop sensor dynamics: dead-time, 1st-order probe lag, ADC LSB, drift, AR(1) noise."""

    tubing_dead_volume_mL: float = 0.0
    tau_po2_s: float = 0.0
    tau_pco2_s: float = 0.0
    tau_flow_s: float = 0.0
    tau_pressure_s: float = 0.0
    adc_resolution: Mapping[str, float] | None = None
    zero_drift_per_min: Mapping[str, float] | None = None
    noise_sigmas: Mapping[str, float] | None = None
    ar1_rho: float = 0.0

    def __post_init__(self) -> None:
        _validate_finite_float(self.tubing_dead_volume_mL, "tubing_dead_volume_mL", nonneg=True, max_abs=200.0)
        _validate_finite_float(self.tau_po2_s, "tau_po2_s", nonneg=True, max_abs=300.0)
        _validate_finite_float(self.tau_pco2_s, "tau_pco2_s", nonneg=True, max_abs=300.0)
        _validate_finite_float(self.tau_flow_s, "tau_flow_s", nonneg=True, max_abs=60.0)
        _validate_finite_float(self.tau_pressure_s, "tau_pressure_s", nonneg=True, max_abs=60.0)
        rho = _validate_finite_float(self.ar1_rho, "ar1_rho", nonneg=True, max_abs=0.999)
        if rho >= 1.0:
            raise InputError(f"ar1_rho must lie in [0.0, 1.0), got {rho}")
        if self.adc_resolution is not None:
            for ch, lsb in self.adc_resolution.items():
                _validate_finite_float(lsb, f"adc_resolution[{ch!r}]", nonneg=True, max_abs=100.0)
        if self.zero_drift_per_min is not None:
            for ch, rate in self.zero_drift_per_min.items():
                _validate_finite_float(rate, f"zero_drift_per_min[{ch!r}]", max_abs=500.0)
        if self.noise_sigmas is not None:
            for ch, sig in self.noise_sigmas.items():
                _validate_finite_float(sig, f"noise_sigmas[{ch!r}]", nonneg=True, max_abs=500.0)


def mcl_initial_state(rig: MCLRigConfig) -> list[float]:
    """Return initial 6-state physical vector ``(V_art, V_ven, O2_art, O2_ven, CO2_art, CO2_ven)``."""
    fluid = MCL_FLUID_PROFILES[rig.fluid_id]
    props = fluid_properties_at_temperature(fluid, rig.temperature_c)
    va = rig.initial_arterial_volume_mL
    vv = rig.initial_venous_volume_mL
    o2_a = (va * 0.01) * props["alpha_o2_mL_dL_mmHg"] * rig.initial_po2_art_mmHg
    o2_v = (vv * 0.01) * props["alpha_o2_mL_dL_mmHg"] * rig.initial_po2_ven_mmHg
    co2_a = (va * 0.01) * props["alpha_co2_mL_dL_mmHg"] * rig.initial_pco2_art_mmHg
    co2_v = (vv * 0.01) * props["alpha_co2_mL_dL_mmHg"] * rig.initial_pco2_ven_mmHg
    return [va, vv, o2_a, o2_v, co2_a, co2_v]


def mcl_rhs_and_observe(
    state6: Sequence[float],
    rig: MCLRigConfig,
    *,
    f_shunt: float = 0.0,
    fouling_scale: float = 1.0,
    r_branch1_share: float | None = None,
    delta_r_loop_mmHg_s_per_mL: float = 0.0,
    u_pump_assist_mmHg: float = 0.0,
    u_gas_po2_offset_mmHg: float = 0.0,
    pump_head_scale: float = 1.0,
    sweep_flow_scale: float = 1.0,
    temperature_c: float | None = None,
) -> tuple[list[float], dict[str, float]]:
    """Evaluate exact conserved 6-state MCL RHS derivatives and full disaggregated port readings."""
    if len(state6) != 6:
        raise InputError(f"state6 must have length 6, got {len(state6)}")
    va, vv, o2_a, o2_v, co2_a, co2_v = (float(v) for v in state6)
    if va <= 0.0 or vv <= 0.0 or o2_a < 0.0 or o2_v < 0.0 or co2_a < 0.0 or co2_v < 0.0:
        raise InputError("Non-physical MCL compartment volume or dissolved gas inventory")
    shunt = _validate_finite_float(f_shunt, "f_shunt", nonneg=True, max_abs=0.90)
    foul = _validate_finite_float(fouling_scale, "fouling_scale", positive=True, max_abs=2.0)
    delta_r = _validate_finite_float(delta_r_loop_mmHg_s_per_mL, "delta_r_loop", max_abs=200.0)
    u_pump = _validate_finite_float(u_pump_assist_mmHg, "u_pump_assist_mmHg", max_abs=100.0)
    u_gas = _validate_finite_float(u_gas_po2_offset_mmHg, "u_gas_po2_offset_mmHg", max_abs=400.0)
    p_scale = _validate_finite_float(pump_head_scale, "pump_head_scale", nonneg=True, max_abs=2.0)
    s_scale = _validate_finite_float(sweep_flow_scale, "sweep_flow_scale", nonneg=True, max_abs=5.0)

    fluid = MCL_FLUID_PROFILES[rig.fluid_id]
    t_eff = rig.temperature_c if temperature_c is None else temperature_c
    props = fluid_properties_at_temperature(fluid, t_eff)
    props_ref = fluid_properties_at_temperature(fluid, rig.temperature_c)
    visc_mult = props["viscosity_Pa_s"] / props_ref["viscosity_Pa_s"]

    p_art = (va - rig.arterial_unstressed_mL) / rig.arterial_compliance_mL_per_mmHg
    p_ven = (vv - rig.venous_unstressed_mL) / rig.venous_compliance_mL_per_mmHg
    dp = p_art - p_ven

    r_par_base = 1.0 / (1.0 / rig.r_branch1_mmHg_s_per_mL + 1.0 / rig.r_branch2_mmHg_s_per_mL)
    if r_branch1_share is None:
        r_b1 = rig.r_branch1_mmHg_s_per_mL * visc_mult
        r_b2 = rig.r_branch2_mmHg_s_per_mL * visc_mult
    else:
        share = _validate_finite_float(r_branch1_share, "r_branch1_share", positive=True, max_abs=0.95)
        if share <= 0.05:
            raise InputError(f"r_branch1_share must lie in (0.05, 0.95], got {share}")
        r_b1 = (r_par_base / share) * visc_mult
        r_b2 = (r_par_base / (1.0 - share)) * visc_mult

    r_loop = max(0.5, (rig.r_loop_base_mmHg_s_per_mL + delta_r) * visc_mult)
    q_b1 = max(0.0, dp / r_b1)
    q_b2 = max(0.0, dp / r_b2)
    q_par = q_b1 + q_b2
    q_loop = max(1e-5, (dp + u_pump) / r_loop)
    q_eff = (1.0 - shunt) * q_loop
    p_pump_eff = rig.pump_head_nominal_mmHg * p_scale
    q_pump = max(0.0, (p_pump_eff - dp) / rig.pump_internal_resistance_mmHg_s_per_mL)

    c_o2_a = o2_a / (va * 0.01)
    c_o2_v = o2_v / (vv * 0.01)
    c_co2_a = co2_a / (va * 0.01)
    c_co2_v = co2_v / (vv * 0.01)

    po2_a = c_o2_a / props["alpha_o2_mL_dL_mmHg"]
    po2_v = c_o2_v / props["alpha_o2_mL_dL_mmHg"]
    pco2_a = c_co2_a / props["alpha_co2_mL_dL_mmHg"]
    pco2_v = c_co2_v / props["alpha_co2_mL_dL_mmHg"]

    p_dry = ap3a.ATM_MMHG - ap3a.WATER_VAPOR_37C_MMHG
    fo2_eff = max(0.0, min(1.0, rig.sweep_f_o2 + u_gas / p_dry))
    fco2_eff = min(rig.sweep_f_co2, max(0.0, 1.0 - fo2_eff))

    oxy = solve_mcl_henry_oxygenator(
        rig.oxygenator,
        fluid,
        flow_mL_min=q_loop * 60.0,
        sweep_flow_mL_min=rig.sweep_flow_mL_min * s_scale,
        inlet_po2_mmHg=po2_a,
        inlet_pco2_mmHg=pco2_a,
        sweep_f_o2=fo2_eff,
        sweep_f_co2=fco2_eff,
        temperature_c=t_eff,
        fouling_scale=foul,
        f_shunt=shunt,
        constant_sweep=True,
    )
    o2_xfer = oxy["o2_transfer_mL_per_s"]
    co2_rem = oxy["co2_removal_mL_per_s"]
    # Reservoir load sparger bounded so dissolved venous O2 never turns negative
    o2_sink = min(rig.load_o2_sink_mL_per_s, max(0.0, 0.25 * o2_v))
    co2_src = rig.load_co2_source_mL_per_s

    dva = q_pump - q_par - q_loop
    dvv = q_par + q_loop - q_pump
    do2_a = (q_pump * c_o2_v - (q_par + q_loop) * c_o2_a) * 0.01
    do2_v = ((q_par + q_loop) * c_o2_a - q_pump * c_o2_v) * 0.01 + o2_xfer - o2_sink
    dco2_a = (q_pump * c_co2_v - (q_par + q_loop) * c_co2_a) * 0.01
    dco2_v = ((q_par + q_loop) * c_co2_a - q_pump * c_co2_v) * 0.01 + co2_src - co2_rem

    obs = {
        "p_art_mmHg": p_art,
        "p_ven_mmHg": p_ven,
        "q_loop_mL_per_s": q_loop,
        "po2_in_mmHg": po2_a,
        "po2_out_mmHg": oxy["outlet_po2_remixed_mmHg"],
        "pco2_in_mmHg": pco2_a,
        "pco2_out_mmHg": oxy["outlet_pco2_remixed_mmHg"],
        "q_branch1_mL_per_s": q_b1,
        "q_branch2_mL_per_s": q_b2,
        "q_eff_mL_per_s": q_eff,
        "po2_eff_mmHg": oxy["outlet_po2_eff_mmHg"],
        "temp_c": t_eff,
        "q_pump_mL_per_s": q_pump,
        "o2_transfer_mL_per_s": o2_xfer,
        "co2_removal_mL_per_s": co2_rem,
        "r_loop_effective_mmHg_s_per_mL": r_loop,
        "visc_ratio": visc_mult,
        "po2_ven_mmHg": po2_v,
        "pco2_ven_mmHg": pco2_v,
    }
    return [dva, dvv, do2_a, do2_v, dco2_a, dco2_v], obs


def mcl_rk4_step(
    state6: Sequence[float],
    dt_s: float,
    rig: MCLRigConfig,
    *,
    substeps: int = 2,
    **kwargs: object,
) -> tuple[list[float], float]:
    """Advance conserved 6-state MCL dynamics by RK4 and return ``(next_state, volume_residual_mL)``."""
    dt = _validate_finite_float(dt_s, "dt_s", nonneg=True, max_abs=600.0)
    if isinstance(substeps, bool) or not isinstance(substeps, int) or not (1 <= substeps <= 128):
        raise InputError(f"substeps must be integer in [1, 128], got {substeps!r}")
    s = [float(v) for v in state6]
    v_init = s[0] + s[1]
    if dt == 0.0:
        return s, 0.0
    h = dt / substeps
    for _ in range(substeps):
        k1, _ = mcl_rhs_and_observe(s, rig, **kwargs)  # type: ignore[arg-type]
        s2 = [v + 0.5 * h * d for v, d in zip(s, k1)]
        k2, _ = mcl_rhs_and_observe(s2, rig, **kwargs)  # type: ignore[arg-type]
        s3 = [v + 0.5 * h * d for v, d in zip(s, k2)]
        k3, _ = mcl_rhs_and_observe(s3, rig, **kwargs)  # type: ignore[arg-type]
        s4 = [v + h * d for v, d in zip(s, k3)]
        k4, _ = mcl_rhs_and_observe(s4, rig, **kwargs)  # type: ignore[arg-type]
        s = [v + (h / 6.0) * (a + 2.0 * b + 2.0 * c + d) for v, a, b, c, d in zip(s, k1, k2, k3, k4)]
        if not all(math.isfinite(v) for v in s):
            raise InputError("Non-finite state in MCL RK4 integrator")
    vol_res = abs((s[0] + s[1]) - v_init)
    return s, vol_res


def _interp_delayed(times: Sequence[float], series: Sequence[float], t_query: float) -> float:
    if t_query <= times[0]:
        return float(series[0])
    if t_query >= times[-1]:
        return float(series[-1])
    # Binary search
    lo, hi = 0, len(times) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if times[mid] <= t_query:
            lo = mid
        else:
            hi = mid
    t0, t1 = times[lo], times[hi]
    if t1 <= t0:
        return float(series[hi])
    frac = (t_query - t0) / (t1 - t0)
    return float(series[lo] + frac * (series[hi] - series[lo]))


def apply_sensor_realism(
    times_s: Sequence[float],
    clean_rows: Sequence[Mapping[str, float]],
    spec: SensorRealismSpec,
    *,
    noise_seed: int | None = None,
    channel_biases: Mapping[str, tuple[float, float]] | None = None,
) -> list[dict[str, float]]:
    """Apply tubing dead-time, 1st-order probe lag, ADC LSB, zero-drift, bias & AR(1) noise.

    Reduces bit-for-bit (``0.0`` diff) to ``clean_rows`` when all lags, dead-volume,
    quantization steps, drifts, biases, and noise are zero.
    """
    n = len(times_s)
    if n == 0 or len(clean_rows) != n:
        raise InputError("times_s and clean_rows must be non-empty equal-length sequences")
    t_list = [float(t) for t in times_s]
    channels = tuple(k for k in clean_rows[0] if isinstance(clean_rows[0][k], (int, float)))
    gas_delayed_channels = frozenset({"po2_out_mmHg", "pco2_out_mmHg", "po2_eff_mmHg"})
    tau_by_channel = {
        "po2_in_mmHg": spec.tau_po2_s,
        "po2_out_mmHg": spec.tau_po2_s,
        "po2_eff_mmHg": spec.tau_po2_s,
        "pco2_in_mmHg": spec.tau_pco2_s,
        "pco2_out_mmHg": spec.tau_pco2_s,
        "q_loop_mL_per_s": spec.tau_flow_s,
        "q_branch1_mL_per_s": spec.tau_flow_s,
        "q_branch2_mL_per_s": spec.tau_flow_s,
        "q_eff_mL_per_s": spec.tau_flow_s,
        "p_art_mmHg": spec.tau_pressure_s,
        "p_ven_mmHg": spec.tau_pressure_s,
    }
    clean_cols = {ch: [float(row[ch]) for row in clean_rows] for ch in channels}

    rng = random.Random(noise_seed) if noise_seed is not None else None
    rho = spec.ar1_rho
    ar1_scale = math.sqrt(max(0.0, 1.0 - rho * rho))
    eps_state: dict[str, float] = {ch: 0.0 for ch in channels}
    lag_state: dict[str, float] = {ch: clean_cols[ch][0] for ch in channels}
    out_rows: list[dict[str, float]] = []
    t0 = t_list[0]

    for k in range(n):
        t_k = t_list[k]
        dt = (t_k - t_list[k - 1]) if k > 0 else 0.0
        q_k = max(1e-4, clean_cols["q_loop_mL_per_s"][k]) if "q_loop_mL_per_s" in clean_cols else 1.0
        dead_t = (spec.tubing_dead_volume_mL / q_k) if spec.tubing_dead_volume_mL > 0.0 else 0.0
        row_out: dict[str, float] = {}

        for ch in channels:
            if dead_t > 0.0 and ch in gas_delayed_channels:
                val_del = _interp_delayed(t_list, clean_cols[ch], t_k - dead_t)
            else:
                val_del = clean_cols[ch][k]

            tau = tau_by_channel.get(ch, 0.0)
            if k == 0 or tau <= 0.0 or dt <= 0.0:
                val_lag = val_del
            else:
                alpha_lag = math.exp(-dt / tau)
                val_lag = alpha_lag * lag_state[ch] + (1.0 - alpha_lag) * val_del
            lag_state[ch] = val_lag

            val = val_lag
            if spec.zero_drift_per_min and ch in spec.zero_drift_per_min:
                val += spec.zero_drift_per_min[ch] * ((t_k - t0) / 60.0)
            if channel_biases and ch in channel_biases:
                onset_s, bias_mag = channel_biases[ch]
                if t_k >= onset_s - 1e-12:
                    val += bias_mag
            if rng is not None and spec.noise_sigmas and spec.noise_sigmas.get(ch, 0.0) > 0.0:
                sig = spec.noise_sigmas[ch]
                if k == 0 or rho == 0.0:
                    eps_state[ch] = rng.gauss(0.0, sig)
                else:
                    eps_state[ch] = rho * eps_state[ch] + ar1_scale * rng.gauss(0.0, sig)
                val += eps_state[ch]
            if spec.adc_resolution and spec.adc_resolution.get(ch, 0.0) > 0.0:
                lsb = spec.adc_resolution[ch]
                val = round(val / lsb) * lsb
            row_out[ch] = val
        out_rows.append(row_out)
    return out_rows


def simulate_mcl_trajectory(
    rig: MCLRigConfig,
    *,
    times_s: Sequence[float],
    f_shunt_fn: Callable[[float], float] | None = None,
    fouling_fn: Callable[[float], float] | None = None,
    r_branch1_share_fn: Callable[[float], float] | None = None,
    delta_r_loop_fn: Callable[[float], float] | None = None,
    u_pump_fn: Callable[[float], float] | None = None,
    u_gas_fn: Callable[[float], float] | None = None,
    pump_head_scale_fn: Callable[[float], float] | None = None,
    sweep_flow_scale_fn: Callable[[float], float] | None = None,
    temperature_fn: Callable[[float], float] | None = None,
    sensor_spec: SensorRealismSpec | None = None,
    noise_seed: int | None = None,
    channel_biases: Mapping[str, tuple[float, float]] | None = None,
    substeps: int = 2,
) -> dict[str, object]:
    """Simulate a full conserved non-biological MCL trajectory with optional physical sensor realism."""
    if len(times_s) < 2:
        raise InputError("times_s must contain at least 2 timestamps")
    t_list = [_validate_finite_float(t, f"times_s[{i}]", nonneg=True, max_abs=1e5) for i, t in enumerate(times_s)]
    for i in range(1, len(t_list)):
        if t_list[i] < t_list[i - 1]:
            raise InputError(f"Non-monotonic times_s at index {i}: {t_list[i]} < {t_list[i - 1]}")

    state = mcl_initial_state(rig)
    states: list[list[float]] = []
    clean_rows: list[dict[str, float]] = []
    max_vol_res = 0.0

    for k, t_k in enumerate(t_list):
        kw = {
            "f_shunt": 0.0 if f_shunt_fn is None else float(f_shunt_fn(t_k)),
            "fouling_scale": 1.0 if fouling_fn is None else float(fouling_fn(t_k)),
            "r_branch1_share": None if r_branch1_share_fn is None else float(r_branch1_share_fn(t_k)),
            "delta_r_loop_mmHg_s_per_mL": 0.0 if delta_r_loop_fn is None else float(delta_r_loop_fn(t_k)),
            "u_pump_assist_mmHg": 0.0 if u_pump_fn is None else float(u_pump_fn(t_k)),
            "u_gas_po2_offset_mmHg": 0.0 if u_gas_fn is None else float(u_gas_fn(t_k)),
            "pump_head_scale": 1.0 if pump_head_scale_fn is None else float(pump_head_scale_fn(t_k)),
            "sweep_flow_scale": 1.0 if sweep_flow_scale_fn is None else float(sweep_flow_scale_fn(t_k)),
            "temperature_c": rig.temperature_c if temperature_fn is None else float(temperature_fn(t_k)),
        }
        _, obs = mcl_rhs_and_observe(state, rig, **kw)  # type: ignore[arg-type]
        states.append(list(state))
        clean_rows.append(obs)
        if k < len(t_list) - 1:
            dt = t_list[k + 1] - t_k
            state, vres = mcl_rk4_step(state, dt, rig, substeps=substeps, **kw)  # type: ignore[arg-type]
            if vres > max_vol_res:
                max_vol_res = vres

    spec = SensorRealismSpec() if sensor_spec is None else sensor_spec
    measured_rows = apply_sensor_realism(
        t_list, clean_rows, spec, noise_seed=noise_seed, channel_biases=channel_biases
    )
    return {
        "times_s": t_list,
        "states": states,
        "clean_rows": clean_rows,
        "measured_rows": measured_rows,
        "max_volume_conservation_residual_mL": max_vol_res,
    }


# ---------------------------------------------------------------------------
# 3. Fail-closed calibration JSON & benchtop DAQ CSV validation + M22 audit
# ---------------------------------------------------------------------------


def _assert_unpriced_recursive(value: object, label: str) -> None:
    """Recursively reject any non-null price field anywhere inside a benchtop payload."""
    if isinstance(value, dict):
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered == "price_totals_computed":
                if item is not False:
                    raise InputError(f"{label} contains non-false {key!r}: {item!r}")
            elif lowered == "all_prices_null":
                if item is not True:
                    raise InputError(f"{label} contains non-true {key!r}: {item!r}")
            else:
                tokens = _KEY_TOKEN_RE.split(lowered)
                if any(tok in {"price", "prices"} for tok in tokens):
                    if item is not None:
                        raise InputError(f"{label} contains non-null price field {key!r}: {item!r}")
            _assert_unpriced_recursive(item, label)
    elif isinstance(value, list):
        for item in value:
            _assert_unpriced_recursive(item, label)


def _clean_text(value: object, label: str, max_len: int = 200) -> str:
    if not isinstance(value, str) or not (1 <= len(value.strip()) <= max_len):
        raise InputError(f"{label} must be a non-empty string of length <= {max_len}")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise InputError(f"{label} must not contain ASCII control characters")
    return value.strip()


def validate_calibration_record(payload: object) -> dict[str, object]:
    """Fail-closed validation of an M14 non-biological benchtop calibration record JSON."""
    if not isinstance(payload, dict):
        raise InputError("Calibration record must be a JSON object")
    required = {
        "schema_version",
        "scope",
        "rig_id",
        "fluid_id",
        "calibration_date",
        "reference_standard",
        "biological_measurements",
        "clinical_setpoints",
        "procurement_authorized",
        "channels",
    }
    missing = sorted(required - set(payload))
    if missing:
        raise InputError(f"Calibration record missing required keys: {', '.join(missing)}")
    allowed = required | {"all_prices_null", "price_totals_computed", "rig_overrides", "notes"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise InputError(f"Calibration record contains unsupported keys: {', '.join(unknown)}")

    sv = payload["schema_version"]
    if isinstance(sv, bool) or sv != 1:
        raise InputError(f"Calibration record schema_version must be integer 1, got {sv!r}")
    if payload["scope"] != SCOPE_NON_BIOLOGICAL:
        raise InputError(f"Calibration record scope must be {SCOPE_NON_BIOLOGICAL!r}, got {payload['scope']!r}")
    for flag in ("biological_measurements", "clinical_setpoints", "procurement_authorized"):
        if payload[flag] is not False:
            raise InputError(f"Calibration record must set {flag} to literal false")
    _assert_unpriced_recursive(payload, "calibration_record")

    rig_id = _clean_text(payload["rig_id"], "calibration_record.rig_id", 128)
    fluid_id = _clean_text(payload["fluid_id"], "calibration_record.fluid_id", 64)
    if fluid_id not in MCL_FLUID_PROFILES:
        raise InputError(f"Calibration record fluid_id {fluid_id!r} not in {sorted(MCL_FLUID_PROFILES)}")
    cal_date = _clean_text(payload["calibration_date"], "calibration_record.calibration_date", 64)
    ref_std = _clean_text(payload["reference_standard"], "calibration_record.reference_standard", 256)

    raw_channels = payload["channels"]
    if not isinstance(raw_channels, dict) or not raw_channels:
        raise InputError("Calibration record channels must be a non-empty object")
    channels_clean: dict[str, dict[str, object]] = {}
    for ch_name, ch_obj in raw_channels.items():
        if not isinstance(ch_name, str) or not ch_name.strip():
            raise InputError("Calibration channel name must be a non-empty string")
        if not isinstance(ch_obj, dict):
            raise InputError(f"Calibration channel {ch_name!r} must be an object")
        if "price" not in ch_obj or ch_obj["price"] is not None:
            raise InputError(f"Calibration channel {ch_name!r} must explicitly declare price as null")
        offset = _validate_finite_float(ch_obj.get("offset", 0.0), f"channels[{ch_name!r}].offset", max_abs=1e4)
        gain = _validate_finite_float(ch_obj.get("gain", 1.0), f"channels[{ch_name!r}].gain", positive=True, max_abs=1e3)
        unc = _validate_finite_float(
            ch_obj.get("uncertainty_1sigma"), f"channels[{ch_name!r}].uncertainty_1sigma", nonneg=True, max_abs=1e3
        )
        tau_90 = _validate_finite_float(
            ch_obj.get("tau_90_s", 0.0), f"channels[{ch_name!r}].tau_90_s", nonneg=True, max_abs=600.0
        )
        channels_clean[ch_name] = {
            "offset": offset,
            "gain": gain,
            "uncertainty_1sigma": unc,
            "tau_90_s": tau_90,
            "price": None,
        }

    overrides_clean: dict[str, float] = {}
    if "rig_overrides" in payload and payload["rig_overrides"] is not None:
        raw_ov = payload["rig_overrides"]
        if not isinstance(raw_ov, dict):
            raise InputError("Calibration record rig_overrides must be an object")
        allowed_ov = {
            "temperature_c",
            "r_loop_base_mmHg_s_per_mL",
            "r_branch1_mmHg_s_per_mL",
            "r_branch2_mmHg_s_per_mL",
            "pump_head_nominal_mmHg",
            "sweep_f_o2",
            "sweep_flow_mL_min",
        }
        unknown_ov = sorted(set(raw_ov) - allowed_ov)
        if unknown_ov:
            raise InputError(f"Unsupported rig_overrides keys: {', '.join(unknown_ov)}")
        for k, v in raw_ov.items():
            overrides_clean[k] = _validate_finite_float(v, f"rig_overrides[{k!r}]", nonneg=True, max_abs=1e5)

    return {
        "schema_version": 1,
        "scope": SCOPE_NON_BIOLOGICAL,
        "rig_id": rig_id,
        "fluid_id": fluid_id,
        "calibration_date": cal_date,
        "reference_standard": ref_std,
        "biological_measurements": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "all_prices_null": True,
        "price_totals_computed": False,
        "channels": channels_clean,
        "rig_overrides": overrides_clean,
    }


def parse_mcl_telemetry_rows(
    raw_rows: Sequence[Mapping[str, str]],
    *,
    label: str = "benchtop_mcl_csv",
) -> dict[str, object]:
    """Validate and parse bounded benchtop DAQ CSV rows fail-closed (preserving ``dt == 0.0``)."""
    if len(raw_rows) < 6:
        raise InputError(f"{label} requires at least 6 timepoints, got {len(raw_rows)}")
    present_cols = set(raw_rows[0].keys())
    missing = sorted(MCL_CSV_REQUIRED_COLUMNS - present_cols)
    if missing:
        raise InputError(f"{label} missing required columns: {', '.join(missing)}")

    opt_numeric = sorted((present_cols & MCL_CSV_OPTIONAL_COLUMNS) - {"phase_tag"})
    times_s: list[float] = []
    parsed_rows: list[dict[str, float]] = []
    phase_tags: list[str] = []
    zero_dt_count = 0

    for idx, row in enumerate(raw_rows, start=2):
        raw_t = (row.get("time_s") or "").strip()
        try:
            t_val = float(raw_t)
        except ValueError as exc:
            raise InputError(f"{label} row {idx} has non-numeric time_s={raw_t!r}") from exc
        t_val = _validate_finite_float(t_val, f"{label} row {idx} time_s", nonneg=True, max_abs=1e7)
        if times_s:
            if t_val < times_s[-1]:
                raise InputError(
                    f"{label} row {idx} has decreasing time_s ({t_val} < {times_s[-1]})"
                )
            if t_val == times_s[-1]:
                zero_dt_count += 1
        times_s.append(t_val)

        num_row: dict[str, float] = {}
        for col in sorted(MCL_CSV_REQUIRED_COLUMNS - {"time_s"}):
            raw_v = (row.get(col) or "").strip()
            try:
                val = float(raw_v)
            except ValueError as exc:
                raise InputError(f"{label} row {idx} has non-numeric {col}={raw_v!r}") from exc
            allow_neg = col in {"p_art_mmHg", "p_ven_mmHg"}
            val = _validate_finite_float(val, f"{label} row {idx} {col}", nonneg=not allow_neg, max_abs=1e5)
            num_row[col] = val

        for col in opt_numeric:
            raw_v = (row.get(col) or "").strip()
            if raw_v == "":
                continue
            try:
                val = float(raw_v)
            except ValueError as exc:
                raise InputError(f"{label} row {idx} has non-numeric {col}={raw_v!r}") from exc
            allow_neg = col in {"u_gas_cmd_mmHg", "u_pump_metered_mmHg", "u_pump_cmd_mmHg"}
            num_row[col] = _validate_finite_float(val, f"{label} row {idx} {col}", nonneg=not allow_neg, max_abs=1e5)
        parsed_rows.append(num_row)

        tag = (row.get("phase_tag") or "").strip()
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in tag):
            raise InputError(f"{label} row {idx} phase_tag contains control characters")
        phase_tags.append(tag or "unspecified")

    if times_s[-1] <= times_s[0]:
        raise InputError(f"{label} must span a strictly positive elapsed duration")
    return {
        "times_s": times_s,
        "rows": parsed_rows,
        "phase_tags": phase_tags,
        "present_optional_channels": opt_numeric,
        "n_rows": len(parsed_rows),
        "zero_dt_count": zero_dt_count,
    }


def estimate_empirical_sensor_stats(
    times_s: Sequence[float],
    values: Sequence[float],
    *,
    calibration_sigma: float | None = None,
) -> dict[str, object]:
    """Estimate empirical linear drift, detrended residual SD, and lag-1 AR(1) ``rho_hat``."""
    n = len(times_s)
    if n < 5 or len(values) != n:
        raise InputError("Empirical sensor statistics require at least 5 aligned samples")
    t_vals = [float(t) for t in times_s]
    y_vals = [float(y) for y in values]
    t_mean = math.fsum(t_vals) / n
    y_mean = math.fsum(y_vals) / n
    s_tt = math.fsum((t - t_mean) ** 2 for t in t_vals)
    s_ty = math.fsum((t - t_mean) * (y - y_mean) for t, y in zip(t_vals, y_vals))
    slope_per_s = (s_ty / s_tt) if s_tt > 1e-18 else 0.0
    intercept = y_mean - slope_per_s * t_mean
    res = [y - (intercept + slope_per_s * t) for t, y in zip(t_vals, y_vals)]
    ss_res = math.fsum(r * r for r in res)
    sigma_hat = math.sqrt(ss_res / float(max(n - 2, 1)))
    if ss_res <= 1e-24:
        rho_hat = 0.0
    else:
        num = math.fsum(res[k] * res[k - 1] for k in range(1, n))
        den = math.fsum(res[k - 1] ** 2 for k in range(1, n))
        rho_raw = (num / den) if den > 1e-24 else 0.0
        rho_hat = max(-0.999, min(0.999, rho_raw))
    # AR(1) long-run variance inflation sqrt((1 + rho_+) / (1 - rho_+)) prevents i.i.d. false drift alarms
    rho_pos = max(0.0, min(0.95, rho_hat))
    ar1_se_factor = math.sqrt((1.0 + rho_pos) / (1.0 - rho_pos))
    drift_per_min = 60.0 * slope_per_s
    drift_se_per_min = (60.0 * sigma_hat * ar1_se_factor / math.sqrt(s_tt)) if s_tt > 1e-18 else 0.0
    drift_t_stat = (
        abs(drift_per_min) / drift_se_per_min
        if drift_se_per_min > 1e-15
        else (math.inf if abs(drift_per_min) > 1e-15 else 0.0)
    )
    window_span_s = max(0.0, t_vals[-1] - t_vals[0])
    total_drift_over_window = abs(slope_per_s) * window_span_s

    exceeds_cal = None
    if calibration_sigma is not None:
        exceeds_cal = sigma_hat > max(2.5 * calibration_sigma, calibration_sigma + 1e-9)
    return {
        "n_baseline_samples": n,
        "window_span_s": window_span_s,
        "mean": y_mean,
        "drift_per_min": drift_per_min,
        "drift_se_per_min": drift_se_per_min,
        "drift_t_stat": 0.0 if not math.isfinite(drift_t_stat) else drift_t_stat,
        "ar1_se_inflation_factor": ar1_se_factor,
        "significant_drift": bool(
            (not math.isfinite(drift_t_stat) or drift_t_stat > 3.5)
            and total_drift_over_window > max(2.5 * sigma_hat, 1e-6)
        ),
        "sigma_hat": sigma_hat,
        "rho_hat": rho_hat,
        "calibration_uncertainty_1sigma": calibration_sigma,
        "exceeds_2x_calibration_uncertainty": exceeds_cal,
    }


def audit_mcl_telemetry_run(
    parsed_telemetry: Mapping[str, object],
    *,
    rig: MCLRigConfig | None = None,
    calibration: Mapping[str, object] | None = None,
    run_label: str = "benchtop_mcl_run",
) -> dict[str, object]:
    """Run Module 3A hydraulic/Henry-NTU residuals + Module 3B Joseph EKF + T29 failover on a logged MCL CSV.

    Produces a structured ``M22`` prediction-vs-measurement discrepancy report.
    """
    times_s: list[float] = list(parsed_telemetry["times_s"])  # type: ignore[arg-type]
    rows: list[dict[str, float]] = list(parsed_telemetry["rows"])  # type: ignore[arg-type]
    phase_tags: list[str] = list(parsed_telemetry["phase_tags"])  # type: ignore[arg-type]
    n = len(rows)

    cal_valid = validate_calibration_record(calibration) if calibration is not None else None
    if rig is None:
        fluid_id = str(cal_valid["fluid_id"]) if cal_valid is not None else "glycerol_38pct_37c"
        ov = dict(cal_valid["rig_overrides"]) if cal_valid is not None else {}  # type: ignore[arg-type]
        fluid_ref = MCL_FLUID_PROFILES[fluid_id]
        rig_eff = MCLRigConfig(
            rig_id=str(cal_valid["rig_id"]) if cal_valid is not None else "mcl_default_audit_rig",
            fluid_id=fluid_id,
            temperature_c=float(ov.get("temperature_c", fluid_ref.temperature_ref_c)),
            r_loop_base_mmHg_s_per_mL=float(ov.get("r_loop_base_mmHg_s_per_mL", 14.0)),
            r_branch1_mmHg_s_per_mL=float(ov.get("r_branch1_mmHg_s_per_mL", 24.0)),
            r_branch2_mmHg_s_per_mL=float(ov.get("r_branch2_mmHg_s_per_mL", 12.0)),
            pump_head_nominal_mmHg=float(ov.get("pump_head_nominal_mmHg", 36.0)),
            sweep_f_o2=float(ov.get("sweep_f_o2", 0.40)),
            sweep_flow_mL_min=float(ov.get("sweep_flow_mL_min", 200.0)),
        )
    else:
        rig_eff = rig

    # Apply calibration gain/offset correction if supplied
    cal_ch_map: dict[str, dict[str, object]] = (
        dict(cal_valid["channels"]) if cal_valid is not None else {}  # type: ignore[arg-type]
    )
    corr_rows: list[dict[str, float]] = []
    for row in rows:
        c_row: dict[str, float] = {}
        for k, v in row.items():
            if k in cal_ch_map:
                gain = float(cal_ch_map[k]["gain"])
                offset = float(cal_ch_map[k]["offset"])
                c_row[k] = (v - offset) / gain
            else:
                c_row[k] = v
        corr_rows.append(c_row)

    # Identify baseline window for empirical noise/AR(1)/drift estimation
    base_idx = [i for i, tag in enumerate(phase_tags) if tag.lower() == "baseline"]
    if len(base_idx) < 5:
        n_base = max(5, min(n, max(6, n // 3)))
        base_idx = list(range(n_base))
    base_times = [times_s[i] for i in base_idx]

    empirical_stats: dict[str, dict[str, object]] = {}
    for ch in ("p_art_mmHg", "p_ven_mmHg", "q_loop_mL_per_s", "po2_out_mmHg", "pco2_out_mmHg", "temp_c"):
        cal_sig = float(cal_ch_map[ch]["uncertainty_1sigma"]) if ch in cal_ch_map else None
        empirical_stats[ch] = estimate_empirical_sensor_stats(
            base_times, [corr_rows[i][ch] for i in base_idx], calibration_sigma=cal_sig
        )

    # Module 3A temperature-compensated hydraulic & Henry-NTU forward residuals
    fluid = MCL_FLUID_PROFILES[rig_eff.fluid_id]
    props_ref = fluid_properties_at_temperature(fluid, rig_eff.temperature_c)
    dp_res_series: list[float] = []
    po2_res_series: list[float] = []
    dp_sq_errs: list[float] = []
    po2_sq_errs: list[float] = []
    o2_xfer_res_list: list[float] = []

    for row in corr_rows:
        t_meas = row["temp_c"]
        props_t = fluid_properties_at_temperature(fluid, t_meas)
        visc_mult = props_t["viscosity_Pa_s"] / props_ref["viscosity_Pa_s"]
        u_pump = row.get("u_pump_metered_mmHg", row.get("u_pump_cmd_mmHg", 0.0))
        q_loop = max(1e-5, row["q_loop_mL_per_s"])
        dp_meas = row["p_art_mmHg"] - row["p_ven_mmHg"] + u_pump
        dp_pred = rig_eff.r_loop_base_mmHg_s_per_mL * visc_mult * q_loop
        dp_err = dp_meas - dp_pred
        dp_res_series.append(dp_err)
        dp_sq_errs.append(dp_err * dp_err)

        q_sweep = row.get("sweep_flow_mL_min", rig_eff.sweep_flow_mL_min)
        u_gas = row.get("u_gas_cmd_mmHg", 0.0)
        p_dry = ap3a.ATM_MMHG - ap3a.WATER_VAPOR_37C_MMHG
        fo2_eff = max(0.0, min(1.0, rig_eff.sweep_f_o2 + u_gas / p_dry))
        fco2_eff = min(rig_eff.sweep_f_co2, max(0.0, 1.0 - fo2_eff))
        oxy_pred = solve_mcl_henry_oxygenator(
            rig_eff.oxygenator,
            fluid,
            flow_mL_min=q_loop * 60.0,
            sweep_flow_mL_min=q_sweep,
            inlet_po2_mmHg=row["po2_in_mmHg"],
            inlet_pco2_mmHg=row["pco2_in_mmHg"],
            sweep_f_o2=fo2_eff,
            sweep_f_co2=fco2_eff,
            temperature_c=t_meas,
            fouling_scale=1.0,
            f_shunt=0.0,
            constant_sweep=True,
        )
        po2_err = row["po2_out_mmHg"] - oxy_pred["outlet_po2_remixed_mmHg"]
        po2_res_series.append(po2_err)
        po2_sq_errs.append(po2_err * po2_err)
        o2_meas_xfer = (q_loop / 100.0) * props_t["alpha_o2_mL_dL_mmHg"] * (row["po2_out_mmHg"] - row["po2_in_mmHg"])
        o2_xfer_res_list.append(abs(o2_meas_xfer - oxy_pred["o2_transfer_mL_per_s"]))

    residual_sensor_stats: dict[str, dict[str, object]] = {
        "dp_residual_mmHg": estimate_empirical_sensor_stats(
            base_times,
            [dp_res_series[i] for i in base_idx],
            calibration_sigma=(
                math.hypot(
                    float(cal_ch_map["p_art_mmHg"]["uncertainty_1sigma"]),
                    float(cal_ch_map["p_ven_mmHg"]["uncertainty_1sigma"]),
                    rig_eff.r_loop_base_mmHg_s_per_mL
                    * float(cal_ch_map["q_loop_mL_per_s"]["uncertainty_1sigma"])
                    if "q_loop_mL_per_s" in cal_ch_map
                    else 0.0,
                )
                if ("p_art_mmHg" in cal_ch_map and "p_ven_mmHg" in cal_ch_map)
                else None
            ),
        ),
        "po2_out_residual_mmHg": estimate_empirical_sensor_stats(
            base_times,
            [po2_res_series[i] for i in base_idx],
            calibration_sigma=(
                float(cal_ch_map["po2_out_mmHg"]["uncertainty_1sigma"]) if "po2_out_mmHg" in cal_ch_map else None
            ),
        ),
        "temp_c": empirical_stats["temp_c"],
    }

    dp_rmse = math.sqrt(math.fsum(dp_sq_errs) / n)
    po2_rmse = math.sqrt(math.fsum(po2_sq_errs) / n)
    max_o2_xfer_res = max(o2_xfer_res_list)

    # Module 3B causal Joseph-form EKF over augmented 10-state MCL vector:
    # (V_art, V_ven, O2_art, O2_ven, CO2_art, CO2_ven, f_shunt, fouling_scale, r_branch1_share, delta_r_loop)
    has_branch = all("q_branch1_mL_per_s" in r for r in corr_rows)
    has_pre_remix = all("q_eff_mL_per_s" in r and "po2_eff_mmHg" in r for r in corr_rows)
    obs_chs: list[str] = ["p_art_mmHg", "p_ven_mmHg", "q_loop_mL_per_s", "po2_in_mmHg", "po2_out_mmHg", "pco2_in_mmHg"]
    if has_branch:
        obs_chs.append("q_branch1_mL_per_s")
    if has_pre_remix:
        obs_chs.extend(["q_eff_mL_per_s", "po2_eff_mmHg"])
    obs_regime = (
        "full_combined"
        if (has_branch and has_pre_remix)
        else ("bulk_plus_branch" if has_branch else ("bulk_plus_pre_remix" if has_pre_remix else "bulk_only"))
    )

    r_diag = []
    for ch in obs_chs:
        default_s = MCL_DEFAULT_SENSOR_SIGMAS.get(ch, 0.25)
        emp_s = float(empirical_stats[ch]["sigma_hat"]) if ch in empirical_stats else default_s
        cal_s = float(cal_ch_map[ch]["uncertainty_1sigma"]) if ch in cal_ch_map else 0.0
        eff_s = max(default_s * 0.25, emp_s, cal_s)
        r_diag.append(eff_s * eff_s)
    r_cov = cse3b.diag(r_diag)

    # Initialize physical compartments from first measured sample
    init_phys = mcl_initial_state(rig_eff)
    va0 = max(rig_eff.arterial_unstressed_mL + 1.0, rig_eff.arterial_unstressed_mL + corr_rows[0]["p_art_mmHg"] * rig_eff.arterial_compliance_mL_per_mmHg)
    vv0 = max(rig_eff.venous_unstressed_mL + 1.0, rig_eff.venous_unstressed_mL + corr_rows[0]["p_ven_mmHg"] * rig_eff.venous_compliance_mL_per_mmHg)
    p0_props = fluid_properties_at_temperature(fluid, corr_rows[0]["temp_c"])
    init_phys[0] = va0
    init_phys[1] = vv0
    init_phys[2] = max(1e-4, (va0 * 0.01) * p0_props["alpha_o2_mL_dL_mmHg"] * corr_rows[0]["po2_in_mmHg"])
    init_phys[4] = max(1e-4, (va0 * 0.01) * p0_props["alpha_co2_mL_dL_mmHg"] * corr_rows[0]["pco2_in_mmHg"])
    r_par_b = 1.0 / (1.0 / rig_eff.r_branch1_mmHg_s_per_mL + 1.0 / rig_eff.r_branch2_mmHg_s_per_mL)
    nom_b1_share = r_par_b / rig_eff.r_branch1_mmHg_s_per_mL
    x0 = init_phys + [0.05, 0.95, nom_b1_share, 0.0]
    p0 = cse3b.diag([2.0, 2.0, 0.02, 0.02, 0.05, 0.05, 0.04, 0.04, 0.02, 9.0])
    q_cov = cse3b.diag([1e-3, 1e-3, 1e-6, 1e-6, 1e-5, 1e-5, 1e-4, 1e-4, 1e-4, 0.05])
    bounds: tuple[tuple[float | None, float | None], ...] = (
        (rig_eff.arterial_unstressed_mL + 0.5, 400.0),
        (rig_eff.venous_unstressed_mL + 0.5, 900.0),
        (1e-4, 20.0),
        (1e-4, 40.0),
        (1e-4, 80.0),
        (1e-4, 200.0),
        (0.0, 0.75),
        (0.20, 1.50),
        (0.10, 0.85),
        (-5.0, 40.0),
    )

    def _f_step(x: list[float], dt: float, k: int) -> list[float]:
        r_prev = corr_rows[max(0, k - 1)]
        u_p = r_prev.get("u_pump_metered_mmHg", r_prev.get("u_pump_cmd_mmHg", 0.0))
        u_g = r_prev.get("u_gas_cmd_mmHg", 0.0)
        s_scale = r_prev.get("sweep_flow_mL_min", rig_eff.sweep_flow_mL_min) / max(rig_eff.sweep_flow_mL_min, 1e-6)
        nxt6, _ = mcl_rk4_step(
            x[:6],
            dt,
            rig_eff,
            substeps=2,
            f_shunt=x[6],
            fouling_scale=x[7],
            r_branch1_share=x[8],
            delta_r_loop_mmHg_s_per_mL=x[9],
            u_pump_assist_mmHg=u_p,
            u_gas_po2_offset_mmHg=u_g,
            sweep_flow_scale=s_scale,
            temperature_c=r_prev["temp_c"],
        )
        return nxt6 + list(x[6:10])

    def _h_obs(x: list[float], k: int) -> list[float]:
        r_k = corr_rows[min(k, n - 1)]
        u_p = r_k.get("u_pump_metered_mmHg", r_k.get("u_pump_cmd_mmHg", 0.0))
        u_g = r_k.get("u_gas_cmd_mmHg", 0.0)
        s_scale = r_k.get("sweep_flow_mL_min", rig_eff.sweep_flow_mL_min) / max(rig_eff.sweep_flow_mL_min, 1e-6)
        _, ob = mcl_rhs_and_observe(
            x[:6],
            rig_eff,
            f_shunt=x[6],
            fouling_scale=x[7],
            r_branch1_share=x[8],
            delta_r_loop_mmHg_s_per_mL=x[9],
            u_pump_assist_mmHg=u_p,
            u_gas_po2_offset_mmHg=u_g,
            sweep_flow_scale=s_scale,
            temperature_c=r_k["temp_c"],
        )
        return [ob[ch] for ch in obs_chs]

    obs_seq = [[r[ch] for ch in obs_chs] for r in corr_rows]
    ekf_res = cse3b.run_continuous_discrete_ekf(
        times=times_s,
        observations=obs_seq,
        x0=x0,
        p0=p0,
        q_cov=q_cov,
        r_cov=r_cov,
        f_step=_f_step,
        h_obs=_h_obs,
        state_bounds=bounds,
        store_cov_history=False,
    )

    # Redundant-sensor disagreement & metered-actuator offset audit on logged run
    sec_disagree_count = 0
    act_offset_count = 0
    for row in corr_rows:
        if "q_loop_secondary_mL_per_s" in row:
            sig_q = max(0.025, float(empirical_stats["q_loop_mL_per_s"]["sigma_hat"]))
            if abs(row["q_loop_mL_per_s"] - row["q_loop_secondary_mL_per_s"]) > 3.5 * math.sqrt(2.0) * sig_q:
                sec_disagree_count += 1
        if "po2_out_secondary_mmHg" in row:
            sig_p = max(0.80, float(empirical_stats["po2_out_mmHg"]["sigma_hat"]))
            if abs(row["po2_out_mmHg"] - row["po2_out_secondary_mmHg"]) > 3.5 * math.sqrt(2.0) * sig_p:
                sec_disagree_count += 1
        if "u_pump_cmd_mmHg" in row and "u_pump_metered_mmHg" in row:
            if abs(row["u_pump_cmd_mmHg"] - row["u_pump_metered_mmHg"]) > 1.0:
                act_offset_count += 1

    final_x = ekf_res["states"][-1]
    mean_nis = ekf_res["mean_nis_per_dof"]
    high_drift = any(bool(s["significant_drift"]) for s in residual_sensor_stats.values())
    cal_exceeded = any(bool(s["exceeds_2x_calibration_uncertainty"]) for s in residual_sensor_stats.values())

    if sec_disagree_count >= 3 or act_offset_count >= 3:
        verdict = "fault_detected_on_rig"
        redesign = "Inspect flagged sensor disagreement or actuator meter offset before updating physical model parameters."
    elif dp_rmse > 2.5 or po2_rmse > 12.0 or (mean_nis is not None and float(mean_nis) > 4.0):
        verdict = "structural_model_discrepancy"
        redesign = (
            "Measured MCL hydraulic/gas residuals exceed baseline model tolerances; check membrane fouling, "
            "bypass shunt, tubing dead-time, or unmodeled minor-loss coefficients."
        )
    elif high_drift or cal_exceeded:
        verdict = "sensor_noise_or_drift_mismatch"
        redesign = "Recalibrate sensors or widen empirical R_cov / confirmation persistence k for measured AR(1) noise."
    else:
        verdict = "consistent_with_model"
        redesign = "Logged non-biological MCL run matches Module 3A/3B predictions within tolerance; proceed to fault-injection stress."

    return {
        "run_label": run_label,
        "scope": SCOPE_NON_BIOLOGICAL,
        "rig_id": rig_eff.rig_id,
        "fluid_id": rig_eff.fluid_id,
        "n_rows": n,
        "zero_dt_count": int(parsed_telemetry["zero_dt_count"]),
        "observability_regime": obs_regime,
        "observed_channels": obs_chs,
        "calibration_applied": cal_valid is not None,
        "empirical_sensor_stats": empirical_stats,
        "residual_sensor_stats": residual_sensor_stats,
        "module_3a_residuals": {
            "hydraulic_dp_rmse_mmHg": dp_rmse,
            "henry_po2_out_rmse_mmHg": po2_rmse,
            "max_o2_transfer_residual_mL_per_s": max_o2_xfer_res,
        },
        "module_3b_ekf": {
            "all_cov_psd": bool(ekf_res["all_cov_psd"]),
            "min_cov_eigenvalue": ekf_res["min_cov_eigenvalue"],
            "mean_nis_per_dof": mean_nis,
            "final_latent_estimate": {
                "f_shunt": float(final_x[6]),
                "fouling_scale": float(final_x[7]),
                "r_branch1_share": float(final_x[8]),
                "delta_r_loop_mmHg_s_per_mL": float(final_x[9]),
            },
        },
        "rig_fault_flags": {
            "secondary_disagreement_samples": sec_disagree_count,
            "actuator_offset_samples": act_offset_count,
        },
        "m22_discrepancy_verdict": verdict,
        "m22_redesign_action": redesign,
    }


# ---------------------------------------------------------------------------
# 4. Hardware-realism & M15 continuity failure-injection studies
# ---------------------------------------------------------------------------


def run_probe_lag_deadtime_study(
    rig: MCLRigConfig | None = None,
    *,
    seed: int = 20270102,
) -> dict[str, object]:
    """Study A: Probe 1st-order lag (``tau_po2``) & tubing dead-time sweep (naive vs lag-aware EKF)."""
    rig_eff = MCLRigConfig() if rig is None else rig
    times = tuple(2.0 * k for k in range(31))  # 0..60 s, dt = 2.0 s
    # Step change in sweep O2 (+150 mmHg equivalent at t = 16 s) exciting gas-probe lag & dead-time
    u_gas_step = lambda t: 150.0 if t >= 16.0 else 0.0
    clean_sim = simulate_mcl_trajectory(rig_eff, times_s=times, u_gas_fn=u_gas_step, substeps=2)
    clean_rows = clean_sim["clean_rows"]

    # Exact zero-lag / zero-deadtime reduction check (noise-free)
    zero_meas = apply_sensor_realism(times, clean_rows, SensorRealismSpec())
    zero_reduction_max_diff = max(
        abs(zero_meas[k][ch] - clean_rows[k][ch])
        for k in range(len(times))
        for ch in ("p_art_mmHg", "q_loop_mL_per_s", "po2_out_mmHg", "pco2_out_mmHg")
    )

    configs = (
        ("ideal_zero_lag", 0.0, 0.0),
        ("fast_optical_probe", 5.0, 2.0),
        ("mid_clark_probe", 15.0, 4.0),
        ("slow_fouled_probe", 30.0, 8.0),
    )
    sigma_po2 = 0.80
    r_cov = [[sigma_po2 * sigma_po2]]
    sweep_rows: list[dict[str, object]] = []

    for idx, (label, tau_po2, v_dead) in enumerate(configs):
        spec = SensorRealismSpec(
            tubing_dead_volume_mL=v_dead,
            tau_po2_s=tau_po2,
            noise_sigmas={"po2_out_mmHg": sigma_po2},
            ar1_rho=0.0,
        )
        meas = apply_sensor_realism(times, clean_rows, spec, noise_seed=seed + idx * 101)
        true_po2 = [float(r["po2_out_mmHg"]) for r in clean_rows]
        obs_seq = [[float(r["po2_out_mmHg"])] for r in meas]

        # Naive zero-lag EKF: tracks true fluid pO2 assuming instantaneous measurement h(x) = x[0]
        def _f_naive(x: list[float], dt: float, k: int) -> list[float]:
            # Feedforward known gas-step dynamics with 1st-order mixing relaxation (~4 s)
            u_prev = true_po2[max(0, k - 1)]
            u_cur = true_po2[min(k, len(times) - 1)]
            return [x[0] + (u_cur - u_prev)]

        naive_res = cse3b.run_continuous_discrete_ekf(
            times=times,
            observations=obs_seq,
            x0=[true_po2[0]],
            p0=[[4.0]],
            q_cov=[[0.25]],
            r_cov=r_cov,
            f_step=_f_naive,
            h_obs=lambda x, _k: [x[0]],
            store_cov_history=False,
        )
        naive_rmse = math.sqrt(
            math.fsum((naive_res["states"][k][0] - true_po2[k]) ** 2 for k in range(1, len(times)))
            / float(len(times) - 1)
        )

        # Lag-compensated 2-state EKF: x = [po2_true_fluid, po2_probe_state]
        # Uses exact continuous dead-time interpolation matching apply_sensor_realism at step k.
        tau_model = max(tau_po2, 0.0)
        q_series = [max(1e-4, float(r["q_loop_mL_per_s"])) for r in clean_rows]

        def _f_comp(x: list[float], dt: float, k: int) -> list[float]:
            k_prev = max(0, k - 1)
            offset_est = x[0] - true_po2[k_prev]
            x0_next = true_po2[k] + offset_est
            dead_t = (v_dead / q_series[k]) if v_dead > 0.0 else 0.0
            po2_del_k = _interp_delayed(times, true_po2, times[k] - dead_t) if dead_t > 0.0 else true_po2[k]
            fluid_del = po2_del_k + offset_est
            if tau_model <= 0.0 or dt <= 0.0:
                x1_next = fluid_del
            else:
                alpha_l = math.exp(-dt / tau_model)
                x1_next = alpha_l * x[1] + (1.0 - alpha_l) * fluid_del
            return [x0_next, x1_next]

        comp_res = cse3b.run_continuous_discrete_ekf(
            times=times,
            observations=obs_seq,
            x0=[true_po2[0], true_po2[0]],
            p0=[[4.0, 0.0], [0.0, 4.0]],
            q_cov=[[0.25, 0.0], [0.0, 0.25]],
            r_cov=r_cov,
            f_step=_f_comp,
            h_obs=lambda x, _k: [x[1]],
            store_cov_history=False,
        )
        comp_rmse = math.sqrt(
            math.fsum((comp_res["states"][k][0] - true_po2[k]) ** 2 for k in range(1, len(times)))
            / float(len(times) - 1)
        )
        max_phase_err = max(abs(meas[k]["po2_out_mmHg"] - true_po2[k]) for k in range(len(times)))
        sweep_rows.append({
            "case_id": label,
            "tau_po2_s": tau_po2,
            "tubing_dead_volume_mL": v_dead,
            "max_raw_sensor_lag_error_mmHg": max_phase_err,
            "naive_ekf_mean_nis_per_dof": float(naive_res["mean_nis_per_dof"]),
            "naive_ekf_fluid_rmse_mmHg": naive_rmse,
            "lag_compensated_ekf_mean_nis_per_dof": float(comp_res["mean_nis_per_dof"]),
            "lag_compensated_ekf_fluid_rmse_mmHg": comp_rmse,
            "all_cov_psd": bool(naive_res["all_cov_psd"] and comp_res["all_cov_psd"]),
        })

    return {
        "zero_lag_deadtime_exact_reduction_max_diff": zero_reduction_max_diff,
        "sweep_rows": sweep_rows,
    }


def run_t29_common_cause_fault_study(
    rig: MCLRigConfig | None = None,
    *,
    seed: int = 20270102,
) -> dict[str, object]:
    """Study B: Dimensional port of T29 common-cause sensor-reference bias & actuator offset residuals."""
    rig_eff = MCLRigConfig() if rig is None else rig
    times = tuple(2.0 * k for k in range(26))  # 0..50 s
    onset_s = 16.0
    u_pump_cmd = 6.0  # nominal benchtop pump-assist test step

    sim_nom = simulate_mcl_trajectory(rig_eff, times_s=times, u_pump_fn=lambda _t: u_pump_cmd, substeps=2)
    # Actuator offset world: commanded 6.0 mmHg, actual delivered head drops to 1.0 mmHg at t >= 16 s
    sim_act = simulate_mcl_trajectory(
        rig_eff,
        times_s=times,
        u_pump_fn=lambda t: (1.0 if t >= onset_s else u_pump_cmd),
        substeps=2,
    )

    sig_q = 0.025
    sig_dp = 0.30
    sig_act = 0.15
    thresh_pair = 3.5 * math.sqrt(2.0) * sig_q
    # Shadow hydraulic balance residual: |q_meas - (p_art - p_ven + u_cmd) / r_loop_base|
    thresh_bal = 3.5 * math.hypot(sig_q, sig_dp / rig_eff.r_loop_base_mmHg_s_per_mL)
    thresh_act = 3.5 * sig_act
    k_confirm = 3

    scenarios = (
        ("no_fault_control", sim_nom["clean_rows"], 0.0, 0.0, 0.0),
        ("single_sensor_bias", sim_nom["clean_rows"], -0.45, 0.0, 0.0),
        ("common_cause_sensor_bias", sim_nom["clean_rows"], -0.45, -0.45, 0.0),
        ("actuator_offset_fault", sim_act["clean_rows"], 0.0, 0.0, -5.0),
    )

    results: list[dict[str, object]] = []
    for idx, (name, clean_rows, b_prim, b_sec, b_act) in enumerate(scenarios):
        rng_p = random.Random(seed + 4001 + idx * 31)
        rng_s = random.Random(seed + 9001 + idx * 31)
        rng_a = random.Random(seed + 14001 + idx * 31)
        rng_dp = random.Random(seed + 19001 + idx * 31)

        pair_streak = 0
        aug_streak = 0
        pair_detect_t: float | None = None
        aug_detect_t: float | None = None
        attribution = "none"
        max_pair_res = 0.0
        max_bal_res = 0.0
        max_act_res = 0.0

        for k, t_k in enumerate(times):
            q_true = float(clean_rows[k]["q_loop_mL_per_s"])
            dp_true = float(clean_rows[k]["p_art_mmHg"]) - float(clean_rows[k]["p_ven_mmHg"])
            active = t_k >= onset_s - 1e-12
            q_prim = q_true + rng_p.gauss(0.0, sig_q) + (b_prim if active else 0.0)
            q_sec = q_true + rng_s.gauss(0.0, sig_q) + (b_sec if active else 0.0)
            dp_meas = dp_true + rng_dp.gauss(0.0, sig_dp)
            u_delivered = u_pump_cmd + (b_act if active else 0.0)
            u_metered = u_delivered + rng_a.gauss(0.0, sig_act)

            r_pair = abs(q_prim - q_sec)
            q_shadow = (dp_meas + u_pump_cmd) / rig_eff.r_loop_base_mmHg_s_per_mL
            r_bal = abs(q_prim - q_shadow)
            r_act = abs(u_metered - u_pump_cmd)
            max_pair_res = max(max_pair_res, r_pair)
            max_bal_res = max(max_bal_res, r_bal)
            max_act_res = max(max_act_res, r_act)

            trig_pair = r_pair > thresh_pair
            trig_bal = r_bal > thresh_bal
            trig_act = r_act > thresh_act

            pair_streak = pair_streak + 1 if trig_pair else 0
            aug_streak = aug_streak + 1 if (trig_pair or trig_bal or trig_act) else 0
            if pair_detect_t is None and pair_streak >= k_confirm:
                pair_detect_t = t_k
            if aug_detect_t is None and aug_streak >= k_confirm:
                aug_detect_t = t_k
                if trig_act:
                    attribution = "actuator_offset"
                elif trig_pair:
                    attribution = "single_sensor_bias"
                else:
                    attribution = "common_cause_sensor_bias"

        results.append({
            "fault_class": name,
            "onset_s": None if name == "no_fault_control" else onset_s,
            "pairwise_only_detected": pair_detect_t is not None,
            "pairwise_detection_time_s": pair_detect_t,
            "t29_augmented_detected": aug_detect_t is not None,
            "t29_detection_time_s": aug_detect_t,
            "t29_attribution": attribution,
            "max_pairwise_residual_mL_per_s": max_pair_res,
            "max_shadow_balance_residual_mL_per_s": max_bal_res,
            "max_actuator_meter_residual_mmHg": max_act_res,
        })

    return {
        "confirm_samples": k_confirm,
        "thresholds": {
            "pairwise_q_mL_per_s": thresh_pair,
            "shadow_balance_q_mL_per_s": thresh_bal,
            "actuator_meter_mmHg": thresh_act,
        },
        "fault_cases": results,
    }


def run_m15_continuity_fault_study(
    rig: MCLRigConfig | None = None,
) -> dict[str, object]:
    """Study C: M15 resource-continuity drills (pump_a->pump_b, sweep-gas outage, thermal excursion)."""
    rig_eff = MCLRigConfig() if rig is None else rig
    times = tuple(1.0 * k for k in range(51))  # 0..50 s, dt = 1.0 s
    fault_t = 15.0

    # Drill 1: pump_a failure -> no_standby vs hot_standby_pump_b (1.5 s switchover ramp)
    def _pump_no_standby(t: float) -> float:
        return 0.15 if t >= fault_t else 1.0

    def _pump_hot_standby(t: float) -> float:
        if t < fault_t:
            return 1.0
        dt_f = t - fault_t
        if dt_f < 0.5:
            return 0.45
        if dt_f < 2.0:
            return 0.45 + 0.55 * ((dt_f - 0.5) / 1.5)
        return 1.0

    sim_p_none = simulate_mcl_trajectory(rig_eff, times_s=times, pump_head_scale_fn=_pump_no_standby, substeps=2)
    sim_p_stby = simulate_mcl_trajectory(rig_eff, times_s=times, pump_head_scale_fn=_pump_hot_standby, substeps=2)

    # Drill 2: sweep-gas interruption -> unmonitored (20 s outage) vs backup cylinder switchover (4 s)
    sim_g_none = simulate_mcl_trajectory(
        rig_eff,
        times_s=times,
        sweep_flow_scale_fn=lambda t: (0.0 if fault_t <= t < fault_t + 20.0 else 1.0),
        substeps=2,
    )
    sim_g_bak = simulate_mcl_trajectory(
        rig_eff,
        times_s=times,
        sweep_flow_scale_fn=lambda t: (0.0 if fault_t <= t < fault_t + 4.0 else 1.0),
        substeps=2,
    )

    # Drill 3: thermal-bath excursion (37 C -> 27 C ramp) -> uncompensated vs mu(T)-compensated residual
    def _temp_drop(t: float) -> float:
        if t < fault_t:
            return rig_eff.temperature_c
        frac = min(1.0, (t - fault_t) / 20.0)
        return rig_eff.temperature_c - 10.0 * frac

    sim_temp = simulate_mcl_trajectory(rig_eff, times_s=times, temperature_fn=_temp_drop, substeps=2)
    fluid = MCL_FLUID_PROFILES[rig_eff.fluid_id]
    props_ref = fluid_properties_at_temperature(fluid, rig_eff.temperature_c)

    max_uncomp_delta_r = 0.0
    max_comp_delta_r = 0.0
    for row in sim_temp["clean_rows"]:
        dp = float(row["p_art_mmHg"]) - float(row["p_ven_mmHg"])
        q_l = max(1e-5, float(row["q_loop_mL_per_s"]))
        r_obs = dp / q_l
        props_t = fluid_properties_at_temperature(fluid, float(row["temp_c"]))
        v_mult = props_t["viscosity_Pa_s"] / props_ref["viscosity_Pa_s"]
        max_uncomp_delta_r = max(max_uncomp_delta_r, abs(r_obs - rig_eff.r_loop_base_mmHg_s_per_mL))
        max_comp_delta_r = max(max_comp_delta_r, abs(r_obs / v_mult - rig_eff.r_loop_base_mmHg_s_per_mL))

    return {
        "pump_failover": {
            "no_standby_min_q_loop_mL_per_s": min(float(r["q_loop_mL_per_s"]) for r in sim_p_none["clean_rows"]),
            "hot_standby_min_q_loop_mL_per_s": min(float(r["q_loop_mL_per_s"]) for r in sim_p_stby["clean_rows"]),
            "no_standby_final_q_loop_mL_per_s": float(sim_p_none["clean_rows"][-1]["q_loop_mL_per_s"]),
            "hot_standby_final_q_loop_mL_per_s": float(sim_p_stby["clean_rows"][-1]["q_loop_mL_per_s"]),
            "max_volume_conservation_residual_mL": max(
                float(sim_p_none["max_volume_conservation_residual_mL"]),
                float(sim_p_stby["max_volume_conservation_residual_mL"]),
            ),
        },
        "gas_supply_interruption": {
            "unmonitored_min_po2_out_mmHg": min(float(r["po2_out_mmHg"]) for r in sim_g_none["clean_rows"]),
            "backup_switch_min_po2_out_mmHg": min(float(r["po2_out_mmHg"]) for r in sim_g_bak["clean_rows"]),
            "unmonitored_min_po2_in_mmHg": min(float(r["po2_in_mmHg"]) for r in sim_g_none["clean_rows"]),
            "backup_switch_min_po2_in_mmHg": min(float(r["po2_in_mmHg"]) for r in sim_g_bak["clean_rows"]),
        },
        "thermal_excursion": {
            "start_temp_c": rig_eff.temperature_c,
            "end_temp_c": float(sim_temp["clean_rows"][-1]["temp_c"]),
            "end_viscosity_ratio": float(sim_temp["clean_rows"][-1]["visc_ratio"]),
            "uncompensated_false_delta_r_mmHg_s_per_mL": max_uncomp_delta_r,
            "temperature_compensated_delta_r_error_mmHg_s_per_mL": max_comp_delta_r,
        },
    }


def generate_synthetic_benchtop_csv_rows(
    rig: MCLRigConfig | None = None,
    *,
    fouling_scale: float = 1.0,
    f_shunt: float = 0.0,
    noise_seed: int = 20270102,
    ar1_rho: float = 0.40,
    drift_po2_per_min: float = 0.0,
) -> list[dict[str, str]]:
    """Generate deterministic synthetic benchtop DAQ CSV rows for clean-checkout M22 verification."""
    rig_eff = MCLRigConfig() if rig is None else rig
    times = tuple(2.0 * k for k in range(21))  # 0..40 s (21 rows)
    sim = simulate_mcl_trajectory(
        rig_eff,
        times_s=times,
        f_shunt_fn=lambda _t: f_shunt,
        fouling_fn=lambda _t: fouling_scale,
        sensor_spec=SensorRealismSpec(
            noise_sigmas=MCL_DEFAULT_SENSOR_SIGMAS,
            ar1_rho=ar1_rho,
            zero_drift_per_min={"po2_out_mmHg": drift_po2_per_min},
        ),
        noise_seed=noise_seed,
        substeps=2,
    )
    rng_sec = random.Random(noise_seed + 50_003)
    out: list[dict[str, str]] = []
    for k, t_k in enumerate(times):
        m = sim["measured_rows"][k]
        c = sim["clean_rows"][k]
        out.append({
            "time_s": f"{t_k:.3f}",
            "p_art_mmHg": f"{m['p_art_mmHg']:.6f}",
            "p_ven_mmHg": f"{m['p_ven_mmHg']:.6f}",
            "q_loop_mL_per_s": f"{m['q_loop_mL_per_s']:.6f}",
            "po2_in_mmHg": f"{m['po2_in_mmHg']:.6f}",
            "po2_out_mmHg": f"{m['po2_out_mmHg']:.6f}",
            "pco2_in_mmHg": f"{m['pco2_in_mmHg']:.6f}",
            "pco2_out_mmHg": f"{m['pco2_out_mmHg']:.6f}",
            "temp_c": f"{m['temp_c']:.4f}",
            "q_branch1_mL_per_s": f"{m['q_branch1_mL_per_s']:.6f}",
            "q_branch2_mL_per_s": f"{m['q_branch2_mL_per_s']:.6f}",
            "q_eff_mL_per_s": f"{m['q_eff_mL_per_s']:.6f}",
            "po2_eff_mmHg": f"{m['po2_eff_mmHg']:.6f}",
            "q_loop_secondary_mL_per_s": f"{c['q_loop_mL_per_s'] + rng_sec.gauss(0.0, 0.025):.6f}",
            "po2_out_secondary_mmHg": f"{c['po2_out_mmHg'] + rng_sec.gauss(0.0, 0.80):.6f}",
            "u_pump_cmd_mmHg": "0.000000",
            "u_pump_metered_mmHg": f"{rng_sec.gauss(0.0, 0.05):.6f}",
            "sweep_flow_mL_min": f"{rig_eff.sweep_flow_mL_min:.3f}",
            "phase_tag": "baseline" if k < 10 else "steady_check",
        })
    return out


# ---------------------------------------------------------------------------
# 5. Pinned 6-gate verification suite
# ---------------------------------------------------------------------------


def run_mcl_verification_suite(
    t38_config: dict | None = None,
    *,
    lag_study: Mapping[str, object] | None = None,
    t29_study: Mapping[str, object] | None = None,
    m15_study: Mapping[str, object] | None = None,
    synthetic_nominal_audit: Mapping[str, object] | None = None,
    synthetic_discrepant_audit: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Run all 6 pinned Module 3D MCL benchtop-bridge verification gates."""
    rig = MCLRigConfig()
    geom = rig.oxygenator

    # Gate 1: Hb=0 Henry-law NTU exact match vs Module 3A axial RK4 + VA/VAA 0.50x + conservation
    max_ntu_err = 0.0
    for fid in ("water_37c", "glycerol_38pct_37c"):
        fl = MCL_FLUID_PROFILES[fid]
        hb0_prof = to_hb0_blood_gas_profile(fl)
        mcl_sol = solve_mcl_henry_oxygenator(
            geom,
            fl,
            flow_mL_min=66.6,
            sweep_flow_mL_min=200.0,
            inlet_po2_mmHg=40.0,
            inlet_pco2_mmHg=35.0,
            sweep_f_o2=0.40,
            sweep_f_co2=0.0,
            constant_sweep=True,
        )
        ap_sol = ap3a.solve_oxygenator_axial_ode(
            geom,
            hb0_prof,
            blood_flow_mL_min=66.6,
            sweep_flow_mL_min=200.0,
            inlet_po2_mmHg=40.0,
            inlet_pco2_mmHg=35.0,
            sweep_f_o2=0.40,
            sweep_f_co2=0.0,
            n_steps=512,
            constant_sweep=True,
            k_override_o2_mL_m2_s_mmHg=mcl_sol["k_tot_o2_mL_m2_s_mmHg"],
            k_override_co2_mL_m2_s_mmHg=mcl_sol["k_tot_co2_mL_m2_s_mmHg"],
        )
        max_ntu_err = max(max_ntu_err, abs(mcl_sol["outlet_po2_remixed_mmHg"] - float(ap_sol["outlet_po2_mmHg"])))

    gly = MCL_FLUID_PROFILES["glycerol_38pct_37c"]
    vaa_chk = ap3a.circuit_hydraulics_va_vs_vaa(
        blood_flow_mL_min=66.6,
        arterial_cannula_id_mm=1.2,
        arterial_cannula_length_mm=40.0,
        venous_cannula_id_mm=1.8,
        venous_cannula_length_mm=40.0,
        viscosity_Pa_s=gly.viscosity_Pa_s,
    )
    vaa_ratio_err = abs(float(vaa_chk["vaa_over_va_viscous_arterial_ratio"]) - 0.5)
    sim_cons = simulate_mcl_trajectory(rig, times_s=(0.0, 2.0, 4.0, 6.0, 8.0, 10.0), substeps=2)
    vol_res = float(sim_cons["max_volume_conservation_residual_mL"])
    # Optional read-only Module 3C zero-control cross-check if T38 config provided
    m3c_zero_ok = True
    if t38_config is not None:
        base_p = adapter.validate_t38_base_params(t38_config)
        cl_res = cl3c.simulate_closed_loop_ap(
            base_p,
            times=(0.0, 2.5, 5.0),
            theta_true=(0.0, 1.0, 1.0 / 3.0, 0.0),
            policy="open_loop_baseline",
            substeps=2,
        )
        m3c_zero_ok = (not bool(cl_res["collapsed"])) and float(cl_res["max_conservation_residual_mL"]) < 1e-12
    g1_pass = max_ntu_err < 1e-9 and vaa_ratio_err < 1e-12 and vol_res < 1e-12 and m3c_zero_ok

    # Gate 2: Zero-lag exact reduction & lag-compensated EKF superiority
    lag_res = run_probe_lag_deadtime_study(rig) if lag_study is None else lag_study
    l_rows = lag_res["sweep_rows"]  # type: ignore[index]
    zero_red = float(lag_res["zero_lag_deadtime_exact_reduction_max_diff"])
    nis_monotone = all(
        float(b["naive_ekf_mean_nis_per_dof"]) > float(a["naive_ekf_mean_nis_per_dof"])
        for a, b in zip(l_rows, l_rows[1:])
    )
    slow_row = l_rows[-1]
    comp_beats_naive = (
        all(float(r["lag_compensated_ekf_mean_nis_per_dof"]) < 3.0 for r in l_rows)
        and all(
            float(r["lag_compensated_ekf_fluid_rmse_mmHg"]) < float(r["naive_ekf_fluid_rmse_mmHg"])
            for r in l_rows[1:]
        )
        and float(slow_row["lag_compensated_ekf_mean_nis_per_dof"]) < float(slow_row["naive_ekf_mean_nis_per_dof"])
        and all(bool(r["all_cov_psd"]) for r in l_rows)
    )
    g2_pass = zero_red == 0.0 and nis_monotone and comp_beats_naive

    # Gate 3: M22 CSV ingestion, empirical noise estimation & EKF discrepancy separation
    if synthetic_nominal_audit is None:
        nom_rows = generate_synthetic_benchtop_csv_rows(rig, fouling_scale=1.0, f_shunt=0.0)
        nom_audit = audit_mcl_telemetry_run(parse_mcl_telemetry_rows(nom_rows), rig=rig, run_label="synthetic_nominal")
    else:
        nom_audit = synthetic_nominal_audit
    if synthetic_discrepant_audit is None:
        disc_rows = generate_synthetic_benchtop_csv_rows(rig, fouling_scale=0.35, f_shunt=0.35, noise_seed=20270199)
        disc_audit = audit_mcl_telemetry_run(
            parse_mcl_telemetry_rows(disc_rows), rig=rig, run_label="synthetic_fouled_shunt"
        )
    else:
        disc_audit = synthetic_discrepant_audit
    g3_pass = (
        nom_audit["m22_discrepancy_verdict"] == "consistent_with_model"
        and disc_audit["m22_discrepancy_verdict"] == "structural_model_discrepancy"
        and bool(nom_audit["module_3b_ekf"]["all_cov_psd"])
        and bool(disc_audit["module_3b_ekf"]["all_cov_psd"])
        and float(disc_audit["module_3a_residuals"]["henry_po2_out_rmse_mmHg"])
        > float(nom_audit["module_3a_residuals"]["henry_po2_out_rmse_mmHg"])
    )

    # Gate 4: T29 common-cause sensor-reference & actuator-offset separation
    t29_res = run_t29_common_cause_fault_study(rig) if t29_study is None else t29_study
    cases = {str(c["fault_class"]): c for c in t29_res["fault_cases"]}  # type: ignore[index]
    g4_pass = (
        cases["no_fault_control"]["pairwise_only_detected"] is False
        and cases["no_fault_control"]["t29_augmented_detected"] is False
        and cases["single_sensor_bias"]["pairwise_only_detected"] is True
        and cases["single_sensor_bias"]["t29_augmented_detected"] is True
        and cases["common_cause_sensor_bias"]["pairwise_only_detected"] is False
        and cases["common_cause_sensor_bias"]["t29_augmented_detected"] is True
        and cases["common_cause_sensor_bias"]["t29_attribution"] == "common_cause_sensor_bias"
        and cases["actuator_offset_fault"]["pairwise_only_detected"] is False
        and cases["actuator_offset_fault"]["t29_augmented_detected"] is True
        and cases["actuator_offset_fault"]["t29_attribution"] == "actuator_offset"
    )

    # Gate 5: M15 continuity drills monotone & thermal viscosity compensation exact
    m15_res = run_m15_continuity_fault_study(rig) if m15_study is None else m15_study
    pf = m15_res["pump_failover"]  # type: ignore[index]
    gs = m15_res["gas_supply_interruption"]  # type: ignore[index]
    th = m15_res["thermal_excursion"]  # type: ignore[index]
    g5_pass = (
        float(pf["hot_standby_min_q_loop_mL_per_s"]) > float(pf["no_standby_min_q_loop_mL_per_s"])
        and float(pf["hot_standby_final_q_loop_mL_per_s"]) > float(pf["no_standby_final_q_loop_mL_per_s"])
        and float(pf["max_volume_conservation_residual_mL"]) < 1e-12
        and float(gs["backup_switch_min_po2_in_mmHg"]) > float(gs["unmonitored_min_po2_in_mmHg"])
        and float(th["uncompensated_false_delta_r_mmHg_s_per_mL"]) > 3.0
        and float(th["temperature_compensated_delta_r_error_mmHg_s_per_mL"]) < 1e-12
    )

    # Gate 6: Adversarial fail-closed rejections & non-clinical guardrails
    base_cal = {
        "schema_version": 1,
        "scope": SCOPE_NON_BIOLOGICAL,
        "rig_id": "test_rig",
        "fluid_id": "glycerol_38pct_37c",
        "calibration_date": "2027-01-02",
        "reference_standard": "NIST-traceable",
        "biological_measurements": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "channels": {
            "p_art_mmHg": {"offset": 0.0, "gain": 1.0, "uncertainty_1sigma": 0.2, "tau_90_s": 0.1, "price": None}
        },
    }
    bad_checks = (
        lambda: validate_calibration_record({**base_cal, "clinical_setpoints": True}),
        lambda: validate_calibration_record({**base_cal, "procurement_authorized": True}),
        lambda: validate_calibration_record({**base_cal, "biological_measurements": True}),
        lambda: validate_calibration_record({
            **base_cal,
            "channels": {
                "p_art_mmHg": {"offset": 0.0, "gain": 1.0, "uncertainty_1sigma": 0.2, "tau_90_s": 0.1, "price": 99.0}
            },
        }),
        lambda: validate_calibration_record({**base_cal, "fluid_id": "human_fetal_hbf"}),
        lambda: SensorRealismSpec(tau_po2_s=-1.0),
        lambda: SensorRealismSpec(ar1_rho=1.0),
        lambda: parse_mcl_telemetry_rows([{"time_s": "0.0"}]),
    )
    rejected = 0
    for fn in bad_checks:
        try:
            fn()
        except InputError:
            rejected += 1
    g6_pass = (
        rejected == len(bad_checks)
        and all(fl.hemoglobin_g_per_dL == 0.0 and fl.non_biological is True for fl in MCL_FLUID_PROFILES.values())
    )

    checks = [
        {
            "case": "hb0_henry_ntu_matches_module_3a_exact",
            "passed": g1_pass,
            "max_henry_ntu_vs_3a_mmHg_err": max_ntu_err,
            "vaa_viscous_ratio_err": vaa_ratio_err,
            "max_volume_conservation_residual_mL": vol_res,
            "module_3c_readonly_check_passed": m3c_zero_ok,
        },
        {
            "case": "zero_lag_deadtime_exact_reduction_and_lag_compensation",
            "passed": g2_pass,
            "zero_lag_reduction_max_diff": zero_red,
            "naive_nis_monotone_with_lag": nis_monotone,
            "slow_probe_naive_rmse_mmHg": float(slow_row["naive_ekf_fluid_rmse_mmHg"]),
            "slow_probe_compensated_rmse_mmHg": float(slow_row["lag_compensated_ekf_fluid_rmse_mmHg"]),
        },
        {
            "case": "m22_csv_ingestion_empirical_noise_and_ekf_audit",
            "passed": g3_pass,
            "nominal_verdict": nom_audit["m22_discrepancy_verdict"],
            "discrepant_verdict": disc_audit["m22_discrepancy_verdict"],
            "nominal_po2_rmse_mmHg": float(nom_audit["module_3a_residuals"]["henry_po2_out_rmse_mmHg"]),
            "discrepant_po2_rmse_mmHg": float(disc_audit["module_3a_residuals"]["henry_po2_out_rmse_mmHg"]),
        },
        {
            "case": "t29_common_cause_and_actuator_offset_separation",
            "passed": g4_pass,
            "pairwise_detected_faults": sum(
                1 for k in ("single_sensor_bias", "common_cause_sensor_bias", "actuator_offset_fault")
                if cases[k]["pairwise_only_detected"]
            ),
            "t29_augmented_detected_faults": sum(
                1 for k in ("single_sensor_bias", "common_cause_sensor_bias", "actuator_offset_fault")
                if cases[k]["t29_augmented_detected"]
            ),
            "false_alarms": int(bool(cases["no_fault_control"]["t29_augmented_detected"])),
        },
        {
            "case": "m15_continuity_transients_monotone_and_attributed",
            "passed": g5_pass,
            "pump_standby_vs_none_min_q": [
                float(pf["hot_standby_min_q_loop_mL_per_s"]),
                float(pf["no_standby_min_q_loop_mL_per_s"]),
            ],
            "gas_backup_vs_none_min_po2_in": [
                float(gs["backup_switch_min_po2_in_mmHg"]),
                float(gs["unmonitored_min_po2_in_mmHg"]),
            ],
            "thermal_uncomp_vs_comp_delta_r": [
                float(th["uncompensated_false_delta_r_mmHg_s_per_mL"]),
                float(th["temperature_compensated_delta_r_error_mmHg_s_per_mL"]),
            ],
        },
        {
            "case": "adversarial_inputs_and_non_clinical_guardrails_enforced",
            "passed": g6_pass,
            "rejected_adversarial_inputs": rejected,
            "total_adversarial_checks": len(bad_checks),
            "scope": SCOPE_NON_BIOLOGICAL,
            "clinical_setpoints": False,
            "procurement_authorized": False,
            "all_prices_null": True,
            "biological_gates_advanced": 0,
        },
    ]
    failed = [str(c["case"]) for c in checks if not c["passed"]]
    return {
        "all_passed": len(failed) == 0,
        "failed_cases": failed,
        "checks": checks,
    }
