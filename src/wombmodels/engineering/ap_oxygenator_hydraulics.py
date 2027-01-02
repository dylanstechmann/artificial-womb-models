"""Wave D Module 3A: Artificial Placenta Oxygenator, Cannulation Hydraulics & Hemolysis Physics.

Pure Python standard library implementation (Python 3.10+, zero third-party
dependencies; authorized under Decision D29 in living subpackage
``src/wombmodels/engineering/``). Keeps archived ``T01-T39`` pins untouched.

Scope & engineering guardrails:
- Mechanistic systems-engineering models for hollow-fiber and microfluidic
  membrane gas exchange, laminar umbilical-cannulation hydraulics, and
  power-law wall-shear hemolysis scaling.
- Blood-gas dissociation profiles are strictly species-separated
  (``human_fetal_hbf``, ``adult_porcine_iso7199``, ``adult_bovine_invitro``);
  cross-species parameter pooling is forbidden.
- Engineering design-space sweeps and Pareto frontiers explore physical
  tradeoffs (priming volume, pressure drop, hemolysis sensitivity, O2/CO2
  transfer). They establish NO clinical setpoints, NO biological validation,
  NO procurement authorization, and advance NO biological or clinical gates.
"""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from typing import Mapping, Sequence

from ..artifacts import InputError
from ..physics._fitting import _solve_davenport_buffer_ph_core, _validate_finite_float

_LN10 = math.log(10.0)

PA_PER_MMHG = 133.322387415
ATM_MMHG = 760.0
WATER_VAPOR_37C_MMHG = 47.0
DRY_STPD_ML_PER_DL_AT_1ATM = 100.0
BLOOD_DENSITY_KG_M3 = 1055.0
BLOOD_VISCOSITY_REF_PA_S = 3.5e-3
HB_O2_CAPACITY_ML_PER_G = 1.34
ALPHA_O2_ML_DL_MMHG = 0.0031
ALPHA_CO2_MMOL_L_MMHG = 0.0307
CO2_ML_STPD_PER_DL_PER_MMOL_L = 2.226  # 22.26 mL(STPD)/mmol * 0.1 L/dL
CO2_PKA = 6.10
D_O2_BLOOD_M2_S = 1.8e-9
D_CO2_BLOOD_M2_S = 1.5e-9

# Reference fetal/term body masses from audited literature (Naseh 2026 & Hoyos Banchon 2025)
TERM_CORD_MEAN_MASS_G = 3343.3
PERIVIABLE_22_23WK_MEAN_MASS_G = 536.0


@dataclass(frozen=True)
class BloodGasProfile:
    """Species-specific hemoglobin O2 (Hill+Bohr) and CO2 (Davenport+Haldane) parameters."""

    profile_id: str
    species: str
    hemoglobin_g_per_dL: float
    hematocrit_pct: float
    p50_ref_mmHg: float
    hill_n: float
    ph_ref: float
    bohr_dlog10_p50_dph: float
    buffer_beta_mM_per_pH: float
    haldane_span_mL_per_dL: float
    alpha_o2_mL_dL_mmHg: float = ALPHA_O2_ML_DL_MMHG
    hb_o2_capacity_mL_per_g: float = HB_O2_CAPACITY_ML_PER_G
    base_excess_mEq_L: float = 0.0
    viscosity_Pa_s: float = BLOOD_VISCOSITY_REF_PA_S

    def __post_init__(self) -> None:
        _validate_finite_float(self.hemoglobin_g_per_dL, "profile.hemoglobin_g_per_dL", nonneg=True, max_abs=40.0)
        _validate_finite_float(self.hematocrit_pct, "profile.hematocrit_pct", nonneg=True, max_abs=95.0)
        _validate_finite_float(self.p50_ref_mmHg, "profile.p50_ref_mmHg", positive=True, max_abs=1e4)
        _validate_finite_float(self.hill_n, "profile.hill_n", positive=True, max_abs=20.0)
        ph_ref = _validate_finite_float(self.ph_ref, "profile.ph_ref", positive=True, max_abs=14.0)
        if not (5.5 <= ph_ref <= 8.5):
            raise InputError(f"profile.ph_ref must lie in [5.5, 8.5], got {ph_ref}")
        _validate_finite_float(self.bohr_dlog10_p50_dph, "profile.bohr_dlog10_p50_dph", max_abs=5.0)
        _validate_finite_float(self.buffer_beta_mM_per_pH, "profile.buffer_beta_mM_per_pH", positive=True, max_abs=1e4)
        _validate_finite_float(self.haldane_span_mL_per_dL, "profile.haldane_span_mL_per_dL", nonneg=True, max_abs=100.0)
        _validate_finite_float(self.alpha_o2_mL_dL_mmHg, "profile.alpha_o2_mL_dL_mmHg", positive=True, max_abs=10.0)
        _validate_finite_float(self.hb_o2_capacity_mL_per_g, "profile.hb_o2_capacity_mL_per_g", positive=True, max_abs=10.0)
        _validate_finite_float(self.base_excess_mEq_L, "profile.base_excess_mEq_L", max_abs=100.0)
        _validate_finite_float(self.viscosity_Pa_s, "profile.viscosity_Pa_s", positive=True, max_abs=1.0)


BLOOD_PROFILES: dict[str, BloodGasProfile] = {
    "human_fetal_hbf": BloodGasProfile(
        profile_id="human_fetal_hbf",
        species="Homo sapiens (fetal HbF reference; literature model, not clinical setpoint)",
        hemoglobin_g_per_dL=12.2,
        hematocrit_pct=38.6,
        p50_ref_mmHg=19.5,
        hill_n=2.70,
        ph_ref=7.35,
        bohr_dlog10_p50_dph=-0.48,
        buffer_beta_mM_per_pH=25.0,
        haldane_span_mL_per_dL=5.0,
    ),
    "adult_porcine_iso7199": BloodGasProfile(
        profile_id="adult_porcine_iso7199",
        species="Sus scrofa domesticus (adult abattoir porcine ISO 7199 benchtop blood)",
        hemoglobin_g_per_dL=12.0,
        hematocrit_pct=36.0,
        p50_ref_mmHg=31.0,
        hill_n=2.75,
        ph_ref=7.40,
        bohr_dlog10_p50_dph=-0.48,
        buffer_beta_mM_per_pH=25.0,
        haldane_span_mL_per_dL=5.0,
    ),
    "adult_bovine_invitro": BloodGasProfile(
        profile_id="adult_bovine_invitro",
        species="Bos taurus (adult bovine in-vitro benchtop blood)",
        hemoglobin_g_per_dL=12.0,
        hematocrit_pct=36.0,
        p50_ref_mmHg=28.0,
        hill_n=2.70,
        ph_ref=7.40,
        bohr_dlog10_p50_dph=-0.48,
        buffer_beta_mM_per_pH=25.0,
        haldane_span_mL_per_dL=5.0,
    ),
}


@dataclass(frozen=True)
class HemolysisLaw:
    """Published power-law blood damage correlation HI = C * tau^alpha * t^beta."""

    law_id: str
    citation: str
    c_coeff: float
    alpha_shear: float
    beta_time: float

    def __post_init__(self) -> None:
        _validate_finite_float(self.c_coeff, "law.c_coeff", positive=True, max_abs=1e6)
        _validate_finite_float(self.alpha_shear, "law.alpha_shear", positive=True, max_abs=20.0)
        _validate_finite_float(self.beta_time, "law.beta_time", positive=True, max_abs=20.0)


HEMOLYSIS_LAWS: dict[str, HemolysisLaw] = {
    "giersiepen_1990": HemolysisLaw(
        law_id="giersiepen_1990",
        citation="Giersiepen et al. (1990) Int J Artif Organs 13:300-306 (high-shear upper envelope)",
        c_coeff=3.62e-7,
        alpha_shear=2.416,
        beta_time=0.785,
    ),
    "heuser_opitz_1980": HemolysisLaw(
        law_id="heuser_opitz_1980",
        citation="Heuser & Opitz (1980) Biorheology 17:17-24 (Couette mid-range envelope)",
        c_coeff=1.80e-6,
        alpha_shear=1.991,
        beta_time=0.765,
    ),
    "zhang_2011": HemolysisLaw(
        law_id="zhang_2011",
        citation="Zhang et al. (2011) Artif Organs 35:1180-1186 (CFD-calibrated lower laminar envelope)",
        c_coeff=1.228e-7,
        alpha_shear=1.9918,
        beta_time=0.6606,
    ),
}


@dataclass(frozen=True)
class OxygenatorGeometry:
    """Physical oxygenator membrane & blood-channel geometry."""

    name: str
    membrane_kind: str  # "hollow_fiber_pmp" or "microfluidic_pdms"
    exchange_area_m2: float
    priming_volume_mL: float
    hydraulic_diameter_m: float
    blood_path_length_m: float
    membrane_thickness_m: float
    membrane_permeability_o2_barrer: float
    membrane_permeability_co2_barrer: float
    minor_loss_k: float = 2.0
    shunt_bypass_fraction: float = 0.0
    o2_film_facilitation: float = 1.8
    co2_film_facilitation: float = 3.5
    pressure_tortuosity_factor: float = 1.0

    def __post_init__(self) -> None:
        _validate_finite_float(self.exchange_area_m2, "geom.exchange_area_m2", nonneg=True, max_abs=100.0)
        _validate_finite_float(self.priming_volume_mL, "geom.priming_volume_mL", positive=True, max_abs=1e5)
        _validate_finite_float(self.hydraulic_diameter_m, "geom.hydraulic_diameter_m", positive=True, max_abs=0.5)
        _validate_finite_float(self.blood_path_length_m, "geom.blood_path_length_m", positive=True, max_abs=10.0)
        _validate_finite_float(self.membrane_thickness_m, "geom.membrane_thickness_m", positive=True, max_abs=1.0)
        _validate_finite_float(
            self.membrane_permeability_o2_barrer, "geom.membrane_permeability_o2_barrer", positive=True, max_abs=1e8
        )
        _validate_finite_float(
            self.membrane_permeability_co2_barrer, "geom.membrane_permeability_co2_barrer", positive=True, max_abs=1e8
        )
        _validate_finite_float(self.minor_loss_k, "geom.minor_loss_k", nonneg=True, max_abs=1e3)
        shunt = _validate_finite_float(self.shunt_bypass_fraction, "geom.shunt_bypass_fraction", nonneg=True, max_abs=1.0)
        if shunt >= 1.0:
            raise InputError(f"shunt_bypass_fraction must be in [0, 1): {self.shunt_bypass_fraction}")
        _validate_finite_float(self.o2_film_facilitation, "geom.o2_film_facilitation", positive=True, max_abs=100.0)
        _validate_finite_float(self.co2_film_facilitation, "geom.co2_film_facilitation", positive=True, max_abs=100.0)
        _validate_finite_float(
            self.pressure_tortuosity_factor, "geom.pressure_tortuosity_factor", positive=True, max_abs=100.0
        )


@dataclass(frozen=True)
class ConduitSegment:
    """Laminar cylindrical blood conduit (cannula, umbilical vessel, or tubing)."""

    name: str
    inner_diameter_m: float
    length_m: float
    parallel_count: int = 1
    minor_loss_k: float = 1.5

    def __post_init__(self) -> None:
        _validate_finite_float(self.inner_diameter_m, "inner_diameter_m", positive=True, max_abs=0.1)
        _validate_finite_float(self.length_m, "length_m", positive=True, max_abs=10.0)
        _validate_finite_float(self.minor_loss_k, "minor_loss_k", nonneg=True, max_abs=100.0)
        if isinstance(self.parallel_count, bool) or not isinstance(self.parallel_count, int) or self.parallel_count < 1:
            raise InputError(f"parallel_count must be integer >= 1, got {self.parallel_count!r}")


# ---------------------------------------------------------------------------
# 1. Blood gas dissociation (Hill+Bohr, Davenport+Haldane)
# ---------------------------------------------------------------------------


def davenport_ph_for_pco2(
    pco2_mmHg: float,
    profile: BloodGasProfile,
) -> tuple[float, float]:
    """Solve exact Davenport buffer line for ``(pH, hco3_mM)`` given ``pCO2``.

    Solves:
        alpha_CO2 * pCO2 * 10^(pH - pKa) = HCO3_ref + BE - beta * (pH - pH_ref)
    LHS is strictly increasing in pH and RHS is strictly decreasing in pH, so a
    unique root exists via adaptive bracketing on [1.0, 13.0].
    """
    if not isinstance(profile, BloodGasProfile):
        raise InputError(f"profile must be a BloodGasProfile, got {type(profile).__name__}")
    pco2 = _validate_finite_float(pco2_mmHg, "pCO2", nonneg=True, max_abs=1e5)
    hco3_ref = ALPHA_CO2_MMOL_L_MMHG * 40.0 * (10.0 ** (profile.ph_ref - CO2_PKA))
    target_hco3_mM = hco3_ref + profile.base_excess_mEq_L
    return _solve_davenport_buffer_ph_core(
        ALPHA_CO2_MMOL_L_MMHG * pco2,
        target_hco3_mM,
        profile.ph_ref,
        profile.buffer_beta_mM_per_pH,
        CO2_PKA,
    )


def effective_p50_mmHg(
    ph: float,
    pco2_mmHg: float,
    profile: BloodGasProfile,
) -> float:
    """Bohr-shifted P50(pH, pCO2) in mmHg."""
    if not isinstance(profile, BloodGasProfile):
        raise InputError(f"profile must be a BloodGasProfile, got {type(profile).__name__}")
    ph_val = _validate_finite_float(ph, "pH", positive=True, max_abs=14.0)
    pco2_val = _validate_finite_float(pco2_mmHg, "pCO2", nonneg=True, max_abs=1e5)
    co2_term = 0.06 * math.log10(max(pco2_val, 1.0) / 40.0)
    shift = profile.bohr_dlog10_p50_dph * (ph_val - profile.ph_ref) + co2_term
    shift = max(-1.5, min(1.5, shift))
    return profile.p50_ref_mmHg * (10.0 ** shift)


def _hill_so2_core(po2: float, p50: float, n_val: float) -> float:
    """Unvalidated Hill O2 saturation kernel using log-difference precision."""
    if po2 == 0.0:
        return 0.0
    log_r = n_val * (math.log(po2) - math.log(p50))
    if log_r > 700.0:
        return 1.0
    if log_r < -745.0:
        return 0.0
    rp = math.exp(log_r)
    return rp / (1.0 + rp)


def hill_so2(po2_mmHg: float, p50_mmHg: float, hill_n: float) -> float:
    """Fractional hemoglobin O2 saturation in [0, 1] without overflow."""
    po2 = _validate_finite_float(po2_mmHg, "pO2", nonneg=True, max_abs=1e6)
    p50 = _validate_finite_float(p50_mmHg, "P50", positive=True, max_abs=1e5)
    n_val = _validate_finite_float(hill_n, "hill_n", positive=True, max_abs=20.0)
    return _hill_so2_core(po2, p50, n_val)


def blood_o2_content_mL_dL(
    po2_mmHg: float,
    profile: BloodGasProfile,
    *,
    ph: float | None = None,
    pco2_mmHg: float = 40.0,
) -> dict[str, float]:
    """Total O2 content (bound + dissolved, mL O2 STPD / dL blood) with Bohr shift."""
    if not isinstance(profile, BloodGasProfile):
        raise InputError(f"profile must be a BloodGasProfile, got {type(profile).__name__}")
    po2 = _validate_finite_float(po2_mmHg, "pO2", nonneg=True, max_abs=1e6)
    ph_eff = profile.ph_ref if ph is None else _validate_finite_float(ph, "pH", positive=True, max_abs=14.0)
    pco2_val = _validate_finite_float(pco2_mmHg, "pCO2", nonneg=True, max_abs=1e5)
    p50 = effective_p50_mmHg(ph_eff, pco2_val, profile)
    so2 = hill_so2(po2, p50, profile.hill_n)
    bound = profile.hb_o2_capacity_mL_per_g * profile.hemoglobin_g_per_dL * so2
    dissolved = profile.alpha_o2_mL_dL_mmHg * po2
    return {
        "po2_mmHg": po2,
        "p50_eff_mmHg": p50,
        "so2_fraction": so2,
        "bound_mL_dL": bound,
        "dissolved_mL_dL": dissolved,
        "total_mL_dL": math.fsum((bound, dissolved)),
    }


def _invert_o2_newton(
    target: float,
    profile: BloodGasProfile,
    ph_eff: float,
    pco2_val: float,
    hi: float,
) -> tuple[float, float]:
    """Safeguarded Newton-bisection kernel returning ``(po2_mmHg, so2_fraction)``."""
    if target == 0.0:
        return 0.0, 0.0
    alpha_o2 = profile.alpha_o2_mL_dL_mmHg
    cap = profile.hb_o2_capacity_mL_per_g * profile.hemoglobin_g_per_dL
    if profile.hemoglobin_g_per_dL == 0.0:
        po2_lin = target / alpha_o2
        if not math.isfinite(po2_lin) or po2_lin < 0.0 or po2_lin > hi:
            raise InputError(
                f"Linear Henry-law pO2 inversion ({po2_lin}) outside valid bracket [0, {hi}]"
            )
        return po2_lin, 0.0
    co2_term = 0.06 * math.log10(max(pco2_val, 1.0) / 40.0)
    shift = max(-1.5, min(1.5, profile.bohr_dlog10_p50_dph * (ph_eff - profile.ph_ref) + co2_term))
    p50 = profile.p50_ref_mmHg * (10.0 ** shift)
    hill_n = profile.hill_n
    so2_hi = _hill_so2_core(hi, p50, hill_n)
    hi_c = math.fsum((cap * so2_hi, alpha_o2 * hi))
    if target > hi_c:
        raise InputError(f"O2 content {target} exceeds upper bracket content {hi_c} at {hi} mmHg")
    lo = 0.0
    # Log-space Hill initial guess clamped inside (lo, hi)
    s_guess = max(1e-4, min(1.0 - 1e-4, target / max(cap, 1e-9)))
    log_r0 = math.log(s_guess / (1.0 - s_guess)) / hill_n
    log_x = math.log(p50) + log_r0
    if abs(log_r0) > 700.0 or log_x > 700.0 or log_x < -700.0:
        x = 0.5 * (lo + hi)
    else:
        x = min(hi * 0.99, max(1e-6, math.exp(log_x)))
    for _ in range(50):
        so2 = _hill_so2_core(x, p50, hill_n)
        c_val = cap * so2 + alpha_o2 * x
        f_val = c_val - target
        if abs(f_val) <= 1e-13:
            return x, so2
        if f_val < 0.0:
            lo = x
        else:
            hi = x
        if hi - lo <= 1e-12:
            break
        # Analytic derivative dC/dpO2 = cap * n * S * (1 - S) / pO2 + alpha_O2
        dc_dp = (cap * hill_n * so2 * (1.0 - so2) / max(x, 1e-12)) + alpha_o2
        cand = x - f_val / dc_dp if dc_dp > 0.0 else 0.5 * (lo + hi)
        x = cand if (lo < cand < hi) else 0.5 * (lo + hi)
    x_mid = 0.5 * (lo + hi)
    return x_mid, _hill_so2_core(x_mid, p50, hill_n)


def po2_from_o2_content_mmHg(
    content_mL_dL: float,
    profile: BloodGasProfile,
    *,
    ph: float | None = None,
    pco2_mmHg: float = 40.0,
    max_po2_mmHg: float = 2000.0,
) -> float:
    """Safeguarded Newton-bisection inversion of ``blood_o2_content_mL_dL``."""
    if not isinstance(profile, BloodGasProfile):
        raise InputError(f"profile must be a BloodGasProfile, got {type(profile).__name__}")
    target = _validate_finite_float(content_mL_dL, "O2 content", nonneg=True, max_abs=1e4)
    ph_eff = profile.ph_ref if ph is None else _validate_finite_float(ph, "pH", positive=True, max_abs=14.0)
    pco2_val = _validate_finite_float(pco2_mmHg, "pCO2", nonneg=True, max_abs=1e5)
    hi = _validate_finite_float(max_po2_mmHg, "max_po2_mmHg", positive=True, max_abs=1e6)
    po2, _ = _invert_o2_newton(target, profile, ph_eff, pco2_val, hi)
    return po2


def blood_co2_content_mL_dL(
    pco2_mmHg: float,
    profile: BloodGasProfile,
    *,
    so2_fraction: float = 0.70,
) -> dict[str, float]:
    """Total CO2 content (dissolved + Davenport bicarbonate + Haldane carbamino, mL/dL).

    Strictly monotonically increasing in ``pco2_mmHg`` at fixed ``so2_fraction``.
    """
    if not isinstance(profile, BloodGasProfile):
        raise InputError(f"profile must be a BloodGasProfile, got {type(profile).__name__}")
    pco2 = _validate_finite_float(pco2_mmHg, "pCO2", nonneg=True, max_abs=1e5)
    so2 = _validate_finite_float(so2_fraction, "sO2", nonneg=True, max_abs=1.0)
    hco3_ref = ALPHA_CO2_MMOL_L_MMHG * 40.0 * (10.0 ** (profile.ph_ref - CO2_PKA))
    ph, hco3_mM = _solve_davenport_buffer_ph_core(
        ALPHA_CO2_MMOL_L_MMHG * pco2,
        hco3_ref + profile.base_excess_mEq_L,
        profile.ph_ref,
        profile.buffer_beta_mM_per_pH,
        CO2_PKA,
    )
    dissolved_mM = ALPHA_CO2_MMOL_L_MMHG * pco2
    dissolved_mL_dL = CO2_ML_STPD_PER_DL_PER_MMOL_L * dissolved_mM
    bicarb_mL_dL = CO2_ML_STPD_PER_DL_PER_MMOL_L * hco3_mM
    haldane_mL_dL = (
        0.0
        if pco2 == 0.0
        else profile.haldane_span_mL_per_dL * (1.0 - so2) * (pco2 / (pco2 + 25.0))
    )
    return {
        "pco2_mmHg": pco2,
        "ph": ph,
        "hco3_mM": hco3_mM,
        "dissolved_mL_dL": dissolved_mL_dL,
        "bicarbonate_mL_dL": bicarb_mL_dL,
        "haldane_carbamino_mL_dL": haldane_mL_dL,
        "total_mL_dL": math.fsum((dissolved_mL_dL, bicarb_mL_dL, haldane_mL_dL)),
    }


def _co2_upper_bracket_base(max_pco2: float, profile: BloodGasProfile) -> tuple[float, float]:
    """Compute ``(target_hco3_mM, co2_hi_base)`` once for CO2 Newton upper-bracket guards."""
    hco3_ref = ALPHA_CO2_MMOL_L_MMHG * 40.0 * (10.0 ** (profile.ph_ref - CO2_PKA))
    target_hco3_mM = hco3_ref + profile.base_excess_mEq_L
    _, hco3_hi = _solve_davenport_buffer_ph_core(
        ALPHA_CO2_MMOL_L_MMHG * max_pco2,
        target_hco3_mM,
        profile.ph_ref,
        profile.buffer_beta_mM_per_pH,
        CO2_PKA,
    )
    co2_hi_base = math.fsum((
        CO2_ML_STPD_PER_DL_PER_MMOL_L * (ALPHA_CO2_MMOL_L_MMHG * max_pco2),
        CO2_ML_STPD_PER_DL_PER_MMOL_L * hco3_hi,
    ))
    return target_hco3_mM, co2_hi_base


def _invert_co2_newton(
    target: float,
    profile: BloodGasProfile,
    so2: float,
    hi: float,
    target_hco3_mM: float,
    co2_hi_base: float,
    init_x: float | None = None,
) -> tuple[float, float, float]:
    """Safeguarded Newton-bisection kernel returning ``(pco2_mmHg, ph, hco3_mM)``."""
    ph_ref = profile.ph_ref
    beta = profile.buffer_beta_mM_per_pH
    if target == 0.0:
        ph0, hco3_0 = _solve_davenport_buffer_ph_core(
            0.0, target_hco3_mM, ph_ref, beta, CO2_PKA
        )
        return 0.0, ph0, hco3_0
    haldane_scale = profile.haldane_span_mL_per_dL * (1.0 - so2)
    hi_c = co2_hi_base + haldane_scale * (hi / (hi + 25.0))
    if target > hi_c:
        raise InputError(f"CO2 content {target} exceeds upper bracket content {hi_c} at {hi} mmHg")
    lo = 0.0
    if init_x is not None and 0.0 < init_x < hi:
        x = init_x
    else:
        x = min(hi * 0.9, max(1.0, target * 0.8))
    for _ in range(50):
        ph, hco3_mM = _solve_davenport_buffer_ph_core(
            ALPHA_CO2_MMOL_L_MMHG * x,
            target_hco3_mM,
            ph_ref,
            beta,
            CO2_PKA,
        )
        dissolved_mL_dL = CO2_ML_STPD_PER_DL_PER_MMOL_L * (ALPHA_CO2_MMOL_L_MMHG * x)
        bicarb_mL_dL = CO2_ML_STPD_PER_DL_PER_MMOL_L * hco3_mM
        haldane_mL_dL = haldane_scale * (x / (x + 25.0))
        c_val = math.fsum((dissolved_mL_dL, bicarb_mL_dL, haldane_mL_dL))
        f_val = c_val - target
        if abs(f_val) <= 1e-13:
            return x, ph, hco3_mM
        if f_val < 0.0:
            lo = x
        else:
            hi = x
        if hi - lo <= 1e-12:
            break
        # Exact closed-form derivative reusing (ph, hco3_mM) from Davenport solve at x
        denom = x * (_LN10 * hco3_mM + beta)
        if denom > 0.0:
            dhco3_dpco2 = (hco3_mM * beta) / denom
            dhaldane_dpco2 = haldane_scale * 25.0 / ((x + 25.0) ** 2)
            dc_dp = CO2_ML_STPD_PER_DL_PER_MMOL_L * (ALPHA_CO2_MMOL_L_MMHG + dhco3_dpco2) + dhaldane_dpco2
            cand = x - f_val / dc_dp if dc_dp > 1e-12 else 0.5 * (lo + hi)
        else:
            cand = 0.5 * (lo + hi)
        x = cand if (lo < cand < hi) else 0.5 * (lo + hi)
    x_mid = 0.5 * (lo + hi)
    ph_m, hco3_m = _solve_davenport_buffer_ph_core(
        ALPHA_CO2_MMOL_L_MMHG * x_mid,
        target_hco3_mM,
        ph_ref,
        beta,
        CO2_PKA,
    )
    return x_mid, ph_m, hco3_m


def pco2_from_co2_content_mmHg(
    content_mL_dL: float,
    profile: BloodGasProfile,
    *,
    so2_fraction: float = 0.70,
    max_pco2_mmHg: float = 500.0,
) -> float:
    """Safeguarded Newton-bisection inversion of ``blood_co2_content_mL_dL``."""
    if not isinstance(profile, BloodGasProfile):
        raise InputError(f"profile must be a BloodGasProfile, got {type(profile).__name__}")
    target = _validate_finite_float(content_mL_dL, "CO2 content", nonneg=True, max_abs=1e4)
    so2 = _validate_finite_float(so2_fraction, "sO2", nonneg=True, max_abs=1.0)
    hi = _validate_finite_float(max_pco2_mmHg, "max_pco2_mmHg", positive=True, max_abs=1e5)
    target_hco3_mM, co2_hi_base = _co2_upper_bracket_base(hi, profile)
    pco2, _, _ = _invert_co2_newton(target, profile, so2, hi, target_hco3_mM, co2_hi_base)
    return pco2


def _invert_coupled_blood_gases_core(
    o2_c: float,
    co2_c: float,
    profile: BloodGasProfile,
    so2: float,
    pco2: float,
    max_pco2: float,
    target_hco3_mM: float,
    co2_hi_base: float,
) -> dict[str, float]:
    """Unvalidated coupled blood-gas inversion kernel with hoisted Davenport brackets."""
    ph_ref = profile.ph_ref
    if profile.hemoglobin_g_per_dL == 0.0:
        po2 = o2_c / profile.alpha_o2_mL_dL_mmHg
        if not math.isfinite(po2):
            raise InputError("Linear Henry-law pO2 inversion overflowed finite float bounds")
        pco2_lin, ph, hco3 = _invert_co2_newton(
            co2_c, profile, 0.0, max_pco2, target_hco3_mM, co2_hi_base, init_x=pco2
        )
        return {"po2_mmHg": po2, "so2_fraction": 0.0, "pco2_mmHg": pco2_lin, "ph": ph, "hco3_mM": hco3}

    ph = ph_ref
    hco3 = 0.0
    po2 = 30.0
    converged = False
    for _ in range(24):
        pco2_new, ph_new, hco3_new = _invert_co2_newton(
            co2_c, profile, so2, max_pco2, target_hco3_mM, co2_hi_base, init_x=pco2
        )
        po2_new, so2_new = _invert_o2_newton(o2_c, profile, ph_new, pco2_new, 2000.0)
        if (
            abs(po2_new - po2) <= 1e-11
            and abs(pco2_new - pco2) <= 1e-11
            and abs(so2_new - so2) <= 1e-12
        ):
            po2, pco2, ph, hco3, so2 = po2_new, pco2_new, ph_new, hco3_new, so2_new
            converged = True
            break
        po2, pco2, ph, hco3, so2 = po2_new, pco2_new, ph_new, hco3_new, so2_new
    if not converged:
        # Check residual consistency in case slow convergence already met 1e-8 tolerance
        chk_o2 = blood_o2_content_mL_dL(po2, profile, ph=ph, pco2_mmHg=pco2)["total_mL_dL"]
        chk_co2 = blood_co2_content_mL_dL(pco2, profile, so2_fraction=so2)["total_mL_dL"]
        if abs(chk_o2 - o2_c) > 1e-8 or abs(chk_co2 - co2_c) > 1e-8:
            raise InputError("Coupled blood-gas inversion failed to converge within 24 iterations")
    return {"po2_mmHg": po2, "so2_fraction": so2, "pco2_mmHg": pco2, "ph": ph, "hco3_mM": hco3}


def invert_coupled_blood_gases(
    c_o2_mL_dL: float,
    c_co2_mL_dL: float,
    profile: BloodGasProfile,
    *,
    init_so2: float = 0.65,
    init_pco2_mmHg: float = 42.0,
    max_pco2_mmHg: float = 1000.0,
) -> dict[str, float]:
    """Fixed-point coupled inversion of ``(C_O2, C_CO2) -> (pO2, sO2, pCO2, pH)``."""
    if not isinstance(profile, BloodGasProfile):
        raise InputError(f"profile must be a BloodGasProfile, got {type(profile).__name__}")
    co2_c = _validate_finite_float(c_co2_mL_dL, "CO2 content", nonneg=True, max_abs=1e4)
    o2_c = _validate_finite_float(c_o2_mL_dL, "O2 content", nonneg=True, max_abs=1e4)
    so2 = _validate_finite_float(init_so2, "init_so2", nonneg=True, max_abs=1.0)
    pco2 = _validate_finite_float(init_pco2_mmHg, "init_pco2_mmHg", nonneg=True, max_abs=1e5)
    max_pco2 = _validate_finite_float(max_pco2_mmHg, "max_pco2_mmHg", positive=True, max_abs=1e5)
    target_hco3_mM, co2_hi_base = _co2_upper_bracket_base(max_pco2, profile)
    return _invert_coupled_blood_gases_core(
        o2_c, co2_c, profile, so2, pco2, max_pco2, target_hco3_mM, co2_hi_base
    )


# ---------------------------------------------------------------------------
# 2. Membrane permeance, Sherwood-Graetz film transfer, NTU-eps & axial RK4 ODE
# ---------------------------------------------------------------------------


def barrer_to_permeance_mL_m2_s_mmHg(
    permeability_barrer: float,
    thickness_m: float,
) -> float:
    """Convert membrane permeability [Barrer] / thickness [m] to [mL(STPD)/(m^2*s*mmHg)].

    1 Barrer = 1e-10 cm^3(STP)*cm / (cm^2*s*cmHg).
    With thickness_cm = thickness_m * 100, 1/cm^2 = 1e4/m^2, 1/cmHg = 0.1/mmHg:
        K_mem = permeability_barrer * 1e-7 / (thickness_m * 100.0)
              = permeability_barrer * 1e-9 / thickness_m.
    """
    perm = _validate_finite_float(permeability_barrer, "permeability_barrer", positive=True, max_abs=1e8)
    thick = _validate_finite_float(thickness_m, "thickness_m", positive=True, max_abs=1.0)
    permeance = perm * 1e-9 / thick
    if not math.isfinite(permeance) or permeance <= 0.0:
        raise InputError("Computed membrane permeance overflowed or underflowed finite positive float bounds")
    return permeance


def compute_membrane_mass_transfer(
    geom: OxygenatorGeometry,
    blood_flow_mL_min: float,
    profile: BloodGasProfile,
) -> dict[str, float]:
    """Compute laminar Sherwood-Graetz blood-film + membrane series permeances."""
    if not isinstance(geom, OxygenatorGeometry):
        raise InputError(f"geom must be an OxygenatorGeometry, got {type(geom).__name__}")
    if not isinstance(profile, BloodGasProfile):
        raise InputError(f"profile must be a BloodGasProfile, got {type(profile).__name__}")
    q_ml_min = _validate_finite_float(blood_flow_mL_min, "blood_flow_mL_min", positive=True, max_abs=1e5)
    q_active_m3_s = (q_ml_min * (1.0 - geom.shunt_bypass_fraction)) * 1e-6 / 60.0
    v_prime_m3 = geom.priming_volume_mL * 1e-6
    cross_area_m2 = v_prime_m3 / geom.blood_path_length_m
    if not math.isfinite(cross_area_m2) or cross_area_m2 <= 0.0:
        raise InputError("Oxygenator cross-sectional area overflowed or underflowed finite positive float bounds")
    velocity_m_s = q_active_m3_s / cross_area_m2
    re = BLOOD_DENSITY_KG_M3 * velocity_m_s * geom.hydraulic_diameter_m / profile.viscosity_Pa_s

    sc_o2 = profile.viscosity_Pa_s / (BLOOD_DENSITY_KG_M3 * D_O2_BLOOD_M2_S)
    sc_co2 = profile.viscosity_Pa_s / (BLOOD_DENSITY_KG_M3 * D_CO2_BLOOD_M2_S)
    gz_o2 = (geom.hydraulic_diameter_m / geom.blood_path_length_m) * re * sc_o2
    gz_co2 = (geom.hydraulic_diameter_m / geom.blood_path_length_m) * re * sc_co2

    # Leveque / Graetz developing laminar correlation with asymptotic wall Sherwood floor 3.66
    sh_o2 = max(3.66, 1.62 * (gz_o2 ** (1.0 / 3.0)))
    sh_co2 = max(3.66, 1.62 * (gz_co2 ** (1.0 / 3.0)))

    # Convert blood solubility from mL/(dL*mmHg) to mL/(m^3*mmHg) via factor 1e4
    alpha_o2_m3 = profile.alpha_o2_mL_dL_mmHg * 1.0e4
    alpha_co2_m3 = (ALPHA_CO2_MMOL_L_MMHG * CO2_ML_STPD_PER_DL_PER_MMOL_L) * 1.0e4

    k_blood_o2 = geom.o2_film_facilitation * sh_o2 * (D_O2_BLOOD_M2_S / geom.hydraulic_diameter_m) * alpha_o2_m3
    k_blood_co2 = geom.co2_film_facilitation * sh_co2 * (D_CO2_BLOOD_M2_S / geom.hydraulic_diameter_m) * alpha_co2_m3

    k_mem_o2 = barrer_to_permeance_mL_m2_s_mmHg(
        geom.membrane_permeability_o2_barrer, geom.membrane_thickness_m
    )
    k_mem_co2 = barrer_to_permeance_mL_m2_s_mmHg(
        geom.membrane_permeability_co2_barrer, geom.membrane_thickness_m
    )

    if (
        not all(math.isfinite(v) and v > 0.0 for v in (k_blood_o2, k_blood_co2, k_mem_o2, k_mem_co2))
        or not all(math.isfinite(v) for v in (velocity_m_s, re, gz_o2, gz_co2, sh_o2, sh_co2))
    ):
        raise InputError("Membrane mass-transfer calculation exceeded finite positive float bounds")

    k_tot_o2 = 1.0 / (1.0 / k_blood_o2 + 1.0 / k_mem_o2)
    k_tot_co2 = 1.0 / (1.0 / k_blood_co2 + 1.0 / k_mem_co2)
    if not (math.isfinite(k_tot_o2) and k_tot_o2 > 0.0 and math.isfinite(k_tot_co2) and k_tot_co2 > 0.0):
        raise InputError("Combined membrane/blood permeance exceeded finite positive float bounds")
    return {
        "reynolds": re,
        "velocity_m_s": velocity_m_s,
        "graetz_o2": gz_o2,
        "sherwood_o2": sh_o2,
        "sherwood_co2": sh_co2,
        "k_blood_o2_mL_m2_s_mmHg": k_blood_o2,
        "k_mem_o2_mL_m2_s_mmHg": k_mem_o2,
        "k_tot_o2_mL_m2_s_mmHg": k_tot_o2,
        "k_blood_co2_mL_m2_s_mmHg": k_blood_co2,
        "k_mem_co2_mL_m2_s_mmHg": k_mem_co2,
        "k_tot_co2_mL_m2_s_mmHg": k_tot_co2,
        "blood_resistance_fraction_o2": (1.0 / k_blood_o2) / (1.0 / k_tot_o2),
        "membrane_resistance_fraction_o2": (1.0 / k_mem_o2) / (1.0 / k_tot_o2),
    }


def ntu_effectiveness(
    ntu: float,
    capacity_ratio: float = 0.0,
    *,
    flow_arrangement: str = "constant_sweep",
) -> float:
    """Closed-form heat/mass-exchanger NTU-effectiveness ``epsilon in [0, 1]``."""
    if flow_arrangement not in {"constant_sweep", "cocurrent", "countercurrent"}:
        raise InputError(f"Unsupported flow_arrangement: {flow_arrangement!r}")
    ntu_val = _validate_finite_float(ntu, "ntu", nonneg=True, max_abs=1e6)
    cr = _validate_finite_float(capacity_ratio, "capacity_ratio", nonneg=True, max_abs=1.0)
    if ntu_val == 0.0:
        return 0.0
    if flow_arrangement == "constant_sweep" or cr == 0.0:
        return -math.expm1(-ntu_val)
    if flow_arrangement == "cocurrent":
        return -math.expm1(-ntu_val * (1.0 + cr)) / (1.0 + cr)
    if cr == 1.0:
        return ntu_val / (1.0 + ntu_val)
    em1 = -math.expm1(-ntu_val * (1.0 - cr))
    denom = (1.0 - cr) + cr * em1
    return ntu_val / (1.0 + ntu_val) if denom == 0.0 else em1 / denom


def solve_oxygenator_axial_ode(
    geom: OxygenatorGeometry,
    profile: BloodGasProfile,
    *,
    blood_flow_mL_min: float,
    sweep_flow_mL_min: float,
    inlet_po2_mmHg: float,
    inlet_pco2_mmHg: float,
    sweep_f_o2: float = 1.0,
    sweep_f_co2: float = 0.0,
    n_steps: int = 80,
    constant_sweep: bool = False,
    k_override_o2_mL_m2_s_mmHg: float | None = None,
    k_override_co2_mL_m2_s_mmHg: float | None = None,
) -> dict[str, object]:
    """1D axial marched RK4 ODE integrator for coupled O2/CO2 exchange & mass balance.

    Integrates over normalized axial coordinate ``xi in [0, 1]`` for active blood
    fraction ``(1 - f_shunt)``, then remixes the bypassed shunt stream at the
    outlet. When ``constant_sweep=False`` (default), tracks co-current sweep gas
    O2 & CO2 depletion/accumulation so exact blood + sweep-gas mass conservation
    closes to ``< 1e-12``.
    """
    q_b_mL_min = _validate_finite_float(blood_flow_mL_min, "blood_flow_mL_min", positive=True, max_abs=1e5)
    q_g_mL_min = _validate_finite_float(sweep_flow_mL_min, "sweep_flow_mL_min", positive=True, max_abs=1e6)
    p_o2_in = _validate_finite_float(inlet_po2_mmHg, "inlet_po2_mmHg", nonneg=True, max_abs=1000.0)
    p_co2_in = _validate_finite_float(inlet_pco2_mmHg, "inlet_pco2_mmHg", nonneg=True, max_abs=300.0)
    f_o2_g = _validate_finite_float(sweep_f_o2, "sweep_f_o2", nonneg=True, max_abs=1.0)
    f_co2_g = _validate_finite_float(sweep_f_co2, "sweep_f_co2", nonneg=True, max_abs=1.0)
    if f_o2_g + f_co2_g > 1.0 + 1e-12:
        raise InputError("sweep_f_o2 + sweep_f_co2 must not exceed 1.0")
    if isinstance(n_steps, bool) or not isinstance(n_steps, int) or n_steps < 4 or n_steps > 50_000:
        raise InputError(f"n_steps must be an integer in [4, 50000], got {n_steps!r}")

    mt = compute_membrane_mass_transfer(geom, q_b_mL_min, profile)
    k_o2 = mt["k_tot_o2_mL_m2_s_mmHg"] if k_override_o2_mL_m2_s_mmHg is None else _validate_finite_float(
        k_override_o2_mL_m2_s_mmHg, "k_override_o2", positive=True, max_abs=1e4
    )
    k_co2 = mt["k_tot_co2_mL_m2_s_mmHg"] if k_override_co2_mL_m2_s_mmHg is None else _validate_finite_float(
        k_override_co2_mL_m2_s_mmHg, "k_override_co2", positive=True, max_abs=1e4
    )

    f_shunt = geom.shunt_bypass_fraction
    q_b_total_dL_s = q_b_mL_min / 6000.0
    q_b_active_dL_s = q_b_total_dL_s * (1.0 - f_shunt)
    q_g_dL_s = q_g_mL_min / 6000.0
    if not (
        math.isfinite(q_b_active_dL_s)
        and q_b_active_dL_s > 0.0
        and math.isfinite(q_g_dL_s)
        and q_g_dL_s > 0.0
    ):
        raise InputError("Flow rate underflowed finite positive float bounds in oxygenator axial ODE")

    # Initial blood state (exact Bohr+Davenport+Haldane equilibrium)
    ph_in, _ = davenport_ph_for_pco2(p_co2_in, profile)
    o2_in_info = blood_o2_content_mL_dL(p_o2_in, profile, ph=ph_in, pco2_mmHg=p_co2_in)
    co2_in_info = blood_co2_content_mL_dL(p_co2_in, profile, so2_fraction=o2_in_info["so2_fraction"])
    c_o2_in = o2_in_info["total_mL_dL"]
    c_co2_in = co2_in_info["total_mL_dL"]

    p_dry_atm = ATM_MMHG - WATER_VAPOR_37C_MMHG
    p_g_o2_in = f_o2_g * p_dry_atm
    p_g_co2_in = f_co2_g * p_dry_atm
    # STPD gas content [mL(STPD)/dL gas] = 100 * p_gas / p_dry_atm
    c_g_o2_in = DRY_STPD_ML_PER_DL_AT_1ATM * (p_g_o2_in / p_dry_atm)
    c_g_co2_in = DRY_STPD_ML_PER_DL_AT_1ATM * (p_g_co2_in / p_dry_atm)

    ka_o2 = k_o2 * geom.exchange_area_m2
    ka_co2 = k_co2 * geom.exchange_area_m2
    last_guess = [o2_in_info["so2_fraction"], p_co2_in]
    max_pco2_bracket = 1000.0
    target_hco3_mM, co2_hi_base = _co2_upper_bracket_base(max_pco2_bracket, profile)

    def rhs(state: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        cb_o2, cb_co2, cg_o2, cg_co2 = state
        if not (math.isfinite(cb_o2) and math.isfinite(cb_co2) and cb_o2 <= 1e4 and cb_co2 <= 1e4):
            raise InputError("Blood gas content exceeded finite solver bounds in oxygenator axial RK4")
        inv = _invert_coupled_blood_gases_core(
            max(0.0, cb_o2),
            max(0.0, cb_co2),
            profile,
            last_guess[0],
            last_guess[1],
            max_pco2_bracket,
            target_hco3_mM,
            co2_hi_base,
        )
        last_guess[0] = inv["so2_fraction"]
        last_guess[1] = inv["pco2_mmHg"]
        pg_o2 = p_g_o2_in if constant_sweep else p_dry_atm * max(0.0, cg_o2 / DRY_STPD_ML_PER_DL_AT_1ATM)
        pg_co2 = p_g_co2_in if constant_sweep else p_dry_atm * max(0.0, cg_co2 / DRY_STPD_ML_PER_DL_AT_1ATM)
        flux_o2_mL_s = ka_o2 * (pg_o2 - inv["po2_mmHg"])
        flux_co2_mL_s = ka_co2 * (pg_co2 - inv["pco2_mmHg"])
        dcb_o2 = flux_o2_mL_s / q_b_active_dL_s
        dcb_co2 = flux_co2_mL_s / q_b_active_dL_s
        if constant_sweep:
            return (dcb_o2, dcb_co2, 0.0, 0.0)
        return (
            dcb_o2,
            dcb_co2,
            -flux_o2_mL_s / q_g_dL_s,
            -flux_co2_mL_s / q_g_dL_s,
        )

    # Stability-aware automatic refinement only when explicit RK4 at n_steps would exceed
    # its linear stability margin (preserves exact caller n_steps on non-stiff O(h^4) checks).
    denom_o2_b = q_b_active_dL_s * profile.alpha_o2_mL_dL_mmHg
    denom_co2_b = q_b_active_dL_s * ALPHA_CO2_MMOL_L_MMHG * CO2_ML_STPD_PER_DL_PER_MMOL_L
    denom_g = q_g_dL_s * DRY_STPD_ML_PER_DL_AT_1ATM
    if not (
        denom_o2_b > 0.0
        and denom_co2_b > 0.0
        and (constant_sweep or denom_g > 0.0)
    ):
        raise InputError("Oxygenator axial ODE stiffness denominator underflowed to zero")
    try:
        rate_o2_b = ka_o2 / denom_o2_b
        rate_co2_b = ka_co2 / denom_co2_b
        if constant_sweep:
            max_rate = max(rate_o2_b, rate_co2_b)
        else:
            rate_o2_g = ka_o2 * p_dry_atm / denom_g
            rate_co2_g = ka_co2 * p_dry_atm / denom_g
            max_rate = max(rate_o2_b + rate_o2_g, rate_co2_b + rate_co2_g)
    except (OverflowError, ZeroDivisionError) as exc:
        raise InputError(f"Oxygenator axial ODE stiffness overflowed float bounds: {exc}") from None
    if not math.isfinite(max_rate) or max_rate < 0.0:
        raise InputError(f"Oxygenator axial ODE stiffness is non-finite: {max_rate!r}")
    eff_steps = n_steps
    stiffness_auto_refined = False
    if max_rate / eff_steps > 1.5:
        eff_steps = max(n_steps, math.ceil(max_rate / 1.0))
        if eff_steps > 50_000:
            raise InputError(
                f"Oxygenator axial ODE stiffness (rate={max_rate:.2f}) exceeds maximum 50000-step budget"
            )
        stiffness_auto_refined = eff_steps > n_steps

    h = 1.0 / eff_steps
    y = (c_o2_in, c_co2_in, c_g_o2_in, c_g_co2_in)
    for _ in range(eff_steps):
        k1 = rhs(y)
        y2 = tuple(y[i] + 0.5 * h * k1[i] for i in range(4))
        k2 = rhs(y2)
        y3 = tuple(y[i] + 0.5 * h * k2[i] for i in range(4))
        k3 = rhs(y3)
        y4 = tuple(y[i] + h * k3[i] for i in range(4))
        k4 = rhs(y4)
        y = tuple(y[i] + (h / 6.0) * (k1[i] + 2.0 * k2[i] + 2.0 * k3[i] + k4[i]) for i in range(4))
        if not all(math.isfinite(v) for v in y):
            raise InputError("Non-finite state encountered in oxygenator axial RK4 solver")
        if not constant_sweep and (y[2] < -1e-9 or y[3] < -1e-9):
            raise InputError("Sweep gas species depleted below zero in oxygenator axial RK4 solver")

    cb_o2_active_out, cb_co2_active_out, cg_o2_out, cg_co2_out = y
    # Remix bypassed shunt fraction with active stream by exact content conservation
    c_o2_out = (1.0 - f_shunt) * cb_o2_active_out + f_shunt * c_o2_in
    c_co2_out = (1.0 - f_shunt) * cb_co2_active_out + f_shunt * c_co2_in
    out_gas = _invert_coupled_blood_gases_core(
        max(0.0, c_o2_out),
        max(0.0, c_co2_out),
        profile,
        last_guess[0],
        last_guess[1],
        max_pco2_bracket,
        target_hco3_mM,
        co2_hi_base,
    )

    # Specific gas transfer [mL_gas / L_blood] = 10 * [mL_gas / dL_blood]
    o2_transfer_mL_per_L = 10.0 * (c_o2_out - c_o2_in)
    co2_removal_mL_per_L = 10.0 * (c_co2_in - c_co2_out)
    o2_transfer_mL_per_min = o2_transfer_mL_per_L * (q_b_mL_min / 1000.0)
    co2_removal_mL_per_min = co2_removal_mL_per_L * (q_b_mL_min / 1000.0)

    # Exact mass-balance check between blood and sweep gas [mL/min]
    if constant_sweep:
        o2_balance_rel_err = 0.0
        co2_balance_rel_err = 0.0
    else:
        blood_o2_gain_mL_s = q_b_total_dL_s * (c_o2_out - c_o2_in)
        sweep_o2_loss_mL_s = q_g_dL_s * (c_g_o2_in - cg_o2_out)
        o2_scale = max(1e-12, abs(blood_o2_gain_mL_s), abs(sweep_o2_loss_mL_s))
        o2_balance_rel_err = abs(blood_o2_gain_mL_s - sweep_o2_loss_mL_s) / o2_scale

        blood_co2_loss_mL_s = q_b_total_dL_s * (c_co2_in - c_co2_out)
        sweep_co2_gain_mL_s = q_g_dL_s * (cg_co2_out - c_g_co2_in)
        co2_scale = max(1e-12, abs(blood_co2_loss_mL_s), abs(sweep_co2_gain_mL_s))
        co2_balance_rel_err = abs(blood_co2_loss_mL_s - sweep_co2_gain_mL_s) / co2_scale

    # Equivalent NTU using dissolved linear capacity for reference
    ntu_o2_linear = ka_o2 / (q_b_active_dL_s * profile.alpha_o2_mL_dL_mmHg)

    return {
        "blood_flow_mL_min": q_b_mL_min,
        "sweep_flow_mL_min": q_g_mL_min,
        "profile_id": profile.profile_id,
        "inlet_po2_mmHg": p_o2_in,
        "inlet_so2_pct": 100.0 * o2_in_info["so2_fraction"],
        "inlet_pco2_mmHg": p_co2_in,
        "inlet_ph": ph_in,
        "outlet_po2_mmHg": out_gas["po2_mmHg"],
        "outlet_so2_pct": 100.0 * out_gas["so2_fraction"],
        "outlet_pco2_mmHg": out_gas["pco2_mmHg"],
        "outlet_ph": out_gas["ph"],
        "o2_transfer_mL_per_L": o2_transfer_mL_per_L,
        "o2_transfer_mL_per_min": o2_transfer_mL_per_min,
        "co2_removal_mL_per_L": co2_removal_mL_per_L,
        "co2_removal_mL_per_min": co2_removal_mL_per_min,
        "o2_mass_balance_rel_residual": o2_balance_rel_err,
        "co2_mass_balance_rel_residual": co2_balance_rel_err,
        "ntu_o2_linear": ntu_o2_linear,
        "n_steps_requested": n_steps,
        "n_steps_effective": eff_steps,
        "stiffness_auto_refined": stiffness_auto_refined,
        "k_tot_o2_mL_m2_s_mmHg": k_o2,
        "k_tot_co2_mL_m2_s_mmHg": k_co2,
        "mass_transfer": mt,
    }


# ---------------------------------------------------------------------------
# 3. Umbilical cannulation & circuit hydraulics + term-vs-periviable wall
# ---------------------------------------------------------------------------


def segment_hydraulics(
    segment: ConduitSegment,
    total_flow_mL_min: float,
    *,
    viscosity_Pa_s: float = BLOOD_VISCOSITY_REF_PA_S,
    density_kg_m3: float = BLOOD_DENSITY_KG_M3,
) -> dict[str, object]:
    """Laminar Hagen-Poiseuille + minor kinetic losses + wall shear + residence time."""
    if not isinstance(segment, ConduitSegment):
        raise InputError(f"segment must be a ConduitSegment, got {type(segment).__name__}")
    q_tot_ml_min = _validate_finite_float(total_flow_mL_min, "total_flow_mL_min", positive=True, max_abs=1e5)
    mu = _validate_finite_float(viscosity_Pa_s, "viscosity_Pa_s", positive=True, max_abs=1.0)
    rho = _validate_finite_float(density_kg_m3, "density_kg_m3", positive=True, max_abs=5000.0)
    d = segment.inner_diameter_m
    length = segment.length_m
    k_minor = segment.minor_loss_k

    q_branch_m3_s = (q_tot_ml_min * 1e-6 / 60.0) / segment.parallel_count
    area_branch_m2 = 0.25 * math.pi * d * d
    if not (
        math.isfinite(q_branch_m3_s)
        and q_branch_m3_s >= sys.float_info.min
        and math.isfinite(area_branch_m2)
        and area_branch_m2 > 0.0
    ):
        raise InputError("Conduit segment flow or cross-sectional area exceeded finite normal positive float bounds")
    try:
        velocity_m_s = q_branch_m3_s / area_branch_m2
        reynolds = rho * velocity_m_s * d / mu
        entrance_length_m = 0.05 * reynolds * d

        d4 = d ** 4
        d3 = d ** 3
        if d4 <= 0.0 or d3 <= 0.0:
            raise InputError("Conduit inner_diameter_m powers underflowed to zero")
        # Hagen-Poiseuille viscous pressure drop [Pa]
        dp_visc_Pa = (128.0 * mu * length * q_branch_m3_s) / (math.pi * d4)
        # Minor entrance/exit/connector kinetic loss [Pa]
        dp_minor_Pa = k_minor * 0.5 * rho * (velocity_m_s ** 2)
        dp_total_Pa = dp_visc_Pa + dp_minor_Pa
        dp_visc_mmHg = dp_visc_Pa / PA_PER_MMHG
        dp_minor_mmHg = dp_minor_Pa / PA_PER_MMHG
        dp_total_mmHg = dp_total_Pa / PA_PER_MMHG

        # Laminar Poiseuille wall shear stress tau_w = 32 * mu * Q / (pi * d^3) [Pa]
        wall_shear_Pa = (32.0 * mu * q_branch_m3_s) / (math.pi * d3)
        volume_total_mL = segment.parallel_count * area_branch_m2 * length * 1e6
        residence_time_s = (area_branch_m2 * length) / q_branch_m3_s
    except (OverflowError, ZeroDivisionError) as exc:
        raise InputError(f"Conduit segment hydraulics overflowed or underflowed float bounds: {exc}") from None
    if not all(
        math.isfinite(v)
        for v in (
            velocity_m_s,
            reynolds,
            entrance_length_m,
            dp_visc_Pa,
            dp_minor_Pa,
            dp_total_Pa,
            dp_visc_mmHg,
            dp_minor_mmHg,
            dp_total_mmHg,
            wall_shear_Pa,
            volume_total_mL,
            residence_time_s,
        )
    ):
        raise InputError("Conduit segment hydraulics produced non-finite float values")
    if not (dp_visc_Pa > 0.0 and dp_total_Pa > 0.0 and dp_visc_mmHg > 0.0 and dp_total_mmHg > 0.0):
        raise InputError("Conduit segment pressure drop underflowed to zero for positive inputs")

    return {
        "segment": segment.name,
        "parallel_count": segment.parallel_count,
        "inner_diameter_mm": d * 1e3,
        "length_mm": length * 1e3,
        "velocity_m_s": velocity_m_s,
        "reynolds": reynolds,
        "laminar_regime": reynolds < 2100.0,
        "entrance_length_m": entrance_length_m,
        "dp_viscous_mmHg": dp_visc_mmHg,
        "dp_minor_mmHg": dp_minor_mmHg,
        "dp_total_mmHg": dp_total_mmHg,
        "wall_shear_Pa": wall_shear_Pa,
        "priming_volume_mL": volume_total_mL,
        "residence_time_s": residence_time_s,
    }


def oxygenator_hydraulics(
    geom: OxygenatorGeometry,
    blood_flow_mL_min: float,
    *,
    viscosity_Pa_s: float = BLOOD_VISCOSITY_REF_PA_S,
    density_kg_m3: float = BLOOD_DENSITY_KG_M3,
) -> dict[str, object]:
    """Laminar Darcy/Poiseuille hydraulic pressure drop, wall shear & residence time in oxygenator."""
    if not isinstance(geom, OxygenatorGeometry):
        raise InputError(f"geom must be an OxygenatorGeometry, got {type(geom).__name__}")
    q_ml_min = _validate_finite_float(blood_flow_mL_min, "blood_flow_mL_min", positive=True, max_abs=1e5)
    mu = _validate_finite_float(viscosity_Pa_s, "viscosity_Pa_s", positive=True, max_abs=1.0)
    rho = _validate_finite_float(density_kg_m3, "density_kg_m3", positive=True, max_abs=5000.0)
    q_m3_s = q_ml_min * 1e-6 / 60.0
    v_prime_m3 = geom.priming_volume_mL * 1e-6
    cross_area_m2 = v_prime_m3 / geom.blood_path_length_m
    if not (
        math.isfinite(q_m3_s)
        and q_m3_s >= sys.float_info.min
        and math.isfinite(cross_area_m2)
        and cross_area_m2 > 0.0
    ):
        raise InputError("Oxygenator flow or cross-sectional area exceeded finite normal positive float bounds")
    try:
        velocity_m_s = q_m3_s / cross_area_m2
        reynolds = rho * velocity_m_s * geom.hydraulic_diameter_m / mu

        dh2 = geom.hydraulic_diameter_m ** 2
        if dh2 <= 0.0:
            raise InputError("Oxygenator hydraulic_diameter_m squared underflowed to zero")
        # Laminar hydraulic-diameter friction loss: dp = tortuosity * (32 * mu * v * L / d_h^2)
        dp_visc_Pa = geom.pressure_tortuosity_factor * (
            32.0 * mu * velocity_m_s * geom.blood_path_length_m / dh2
        )
        dp_minor_Pa = geom.minor_loss_k * 0.5 * rho * (velocity_m_s ** 2)
        dp_total_Pa = dp_visc_Pa + dp_minor_Pa
        dp_visc_mmHg = dp_visc_Pa / PA_PER_MMHG
        dp_minor_mmHg = dp_minor_Pa / PA_PER_MMHG
        dp_total_mmHg = dp_total_Pa / PA_PER_MMHG
        wall_shear_Pa = 8.0 * mu * velocity_m_s / geom.hydraulic_diameter_m
        residence_time_s = v_prime_m3 / q_m3_s
    except (OverflowError, ZeroDivisionError) as exc:
        raise InputError(f"Oxygenator hydraulics overflowed or underflowed float bounds: {exc}") from None
    if not all(
        math.isfinite(v)
        for v in (
            velocity_m_s,
            reynolds,
            dp_visc_Pa,
            dp_minor_Pa,
            dp_total_Pa,
            dp_visc_mmHg,
            dp_minor_mmHg,
            dp_total_mmHg,
            wall_shear_Pa,
            residence_time_s,
        )
    ):
        raise InputError("Oxygenator hydraulics produced non-finite float values")
    if not (dp_visc_Pa > 0.0 and dp_total_Pa > 0.0 and dp_visc_mmHg > 0.0 and dp_total_mmHg > 0.0):
        raise InputError("Oxygenator pressure drop underflowed to zero for positive inputs")

    return {
        "segment": geom.name,
        "velocity_m_s": velocity_m_s,
        "reynolds": reynolds,
        "dp_viscous_mmHg": dp_visc_mmHg,
        "dp_minor_mmHg": dp_minor_mmHg,
        "dp_total_mmHg": dp_total_mmHg,
        "wall_shear_Pa": wall_shear_Pa,
        "priming_volume_mL": geom.priming_volume_mL,
        "residence_time_s": residence_time_s,
    }


def _circuit_hydraulics_for_mode(
    mode: str,
    *,
    blood_flow_mL_min: float,
    arterial_cannula_id_mm: float,
    arterial_cannula_length_mm: float,
    venous_cannula_id_mm: float,
    venous_cannula_length_mm: float,
    tubing_id_mm: float = 3.2,
    tubing_length_mm: float = 300.0,
    oxygenator: OxygenatorGeometry | None = None,
    viscosity_Pa_s: float = BLOOD_VISCOSITY_REF_PA_S,
) -> dict[str, object]:
    if mode not in {"VA", "VAA"}:
        raise InputError(f"cannulation mode must be 'VA' or 'VAA', got {mode!r}")
    q_ml_min = _validate_finite_float(blood_flow_mL_min, "blood_flow_mL_min", positive=True, max_abs=1e5)
    art_id_mm = _validate_finite_float(arterial_cannula_id_mm, "arterial_cannula_id_mm", positive=True, max_abs=100.0)
    art_len_mm = _validate_finite_float(
        arterial_cannula_length_mm, "arterial_cannula_length_mm", positive=True, max_abs=1e4
    )
    ven_id_mm = _validate_finite_float(venous_cannula_id_mm, "venous_cannula_id_mm", positive=True, max_abs=100.0)
    ven_len_mm = _validate_finite_float(
        venous_cannula_length_mm, "venous_cannula_length_mm", positive=True, max_abs=1e4
    )
    tub_id_mm = _validate_finite_float(tubing_id_mm, "tubing_id_mm", positive=True, max_abs=100.0)
    tub_len_mm = _validate_finite_float(tubing_length_mm, "tubing_length_mm", positive=True, max_abs=1e4)
    mu = _validate_finite_float(viscosity_Pa_s, "viscosity_Pa_s", positive=True, max_abs=1.0)
    if oxygenator is not None and not isinstance(oxygenator, OxygenatorGeometry):
        raise InputError(f"oxygenator must be an OxygenatorGeometry or None, got {type(oxygenator).__name__}")

    n_art = 1 if mode == "VA" else 2
    art_seg = ConduitSegment(
        name=f"umbilical_arterial_cannula_{mode}",
        inner_diameter_m=art_id_mm * 1e-3,
        length_m=art_len_mm * 1e-3,
        parallel_count=n_art,
        minor_loss_k=1.5,
    )
    ven_seg = ConduitSegment(
        name=f"umbilical_venous_cannula_{mode}",
        inner_diameter_m=ven_id_mm * 1e-3,
        length_m=ven_len_mm * 1e-3,
        parallel_count=1,
        minor_loss_k=1.5,
    )
    tub_seg = ConduitSegment(
        name="extracorporeal_tubing",
        inner_diameter_m=tub_id_mm * 1e-3,
        length_m=tub_len_mm * 1e-3,
        parallel_count=1,
        minor_loss_k=1.0,
    )
    art_h = segment_hydraulics(art_seg, q_ml_min, viscosity_Pa_s=mu)
    ven_h = segment_hydraulics(ven_seg, q_ml_min, viscosity_Pa_s=mu)
    tub_h = segment_hydraulics(tub_seg, q_ml_min, viscosity_Pa_s=mu)
    segs: list[dict[str, object]] = [art_h, ven_h, tub_h]
    if oxygenator is not None:
        segs.append(oxygenator_hydraulics(oxygenator, q_ml_min, viscosity_Pa_s=mu))
    total_dp = sum(float(s["dp_total_mmHg"]) for s in segs)
    total_prime = sum(float(s["priming_volume_mL"]) for s in segs)
    return {
        "mode": mode,
        "arterial_dp_viscous_mmHg": art_h["dp_viscous_mmHg"],
        "arterial_dp_total_mmHg": art_h["dp_total_mmHg"],
        "venous_dp_total_mmHg": ven_h["dp_total_mmHg"],
        "tubing_dp_total_mmHg": tub_h["dp_total_mmHg"],
        "oxygenator_dp_total_mmHg": segs[-1]["dp_total_mmHg"] if oxygenator is not None else 0.0,
        "circuit_dp_total_mmHg": total_dp,
        "circuit_priming_volume_mL": total_prime,
        "arterial_wall_shear_Pa": art_h["wall_shear_Pa"],
        "segments": segs,
    }


def circuit_hydraulics_va_vs_vaa(
    *,
    blood_flow_mL_min: float,
    arterial_cannula_id_mm: float,
    arterial_cannula_length_mm: float,
    venous_cannula_id_mm: float,
    venous_cannula_length_mm: float,
    tubing_id_mm: float = 3.2,
    tubing_length_mm: float = 300.0,
    oxygenator: OxygenatorGeometry | None = None,
    viscosity_Pa_s: float = BLOOD_VISCOSITY_REF_PA_S,
) -> dict[str, object]:
    """Compare single-artery (VA) vs dual-parallel-artery (VAA) umbilical cannulation."""
    va = _circuit_hydraulics_for_mode(
        "VA",
        blood_flow_mL_min=blood_flow_mL_min,
        arterial_cannula_id_mm=arterial_cannula_id_mm,
        arterial_cannula_length_mm=arterial_cannula_length_mm,
        venous_cannula_id_mm=venous_cannula_id_mm,
        venous_cannula_length_mm=venous_cannula_length_mm,
        tubing_id_mm=tubing_id_mm,
        tubing_length_mm=tubing_length_mm,
        oxygenator=oxygenator,
        viscosity_Pa_s=viscosity_Pa_s,
    )
    vaa = _circuit_hydraulics_for_mode(
        "VAA",
        blood_flow_mL_min=blood_flow_mL_min,
        arterial_cannula_id_mm=arterial_cannula_id_mm,
        arterial_cannula_length_mm=arterial_cannula_length_mm,
        venous_cannula_id_mm=venous_cannula_id_mm,
        venous_cannula_length_mm=venous_cannula_length_mm,
        tubing_id_mm=tubing_id_mm,
        tubing_length_mm=tubing_length_mm,
        oxygenator=oxygenator,
        viscosity_Pa_s=viscosity_Pa_s,
    )
    va_art_visc = float(va["arterial_dp_viscous_mmHg"])
    va_art_tot = float(va["arterial_dp_total_mmHg"])
    va_circ_tot = float(va["circuit_dp_total_mmHg"])
    if not (
        math.isfinite(va_art_visc)
        and va_art_visc > 0.0
        and math.isfinite(va_art_tot)
        and va_art_tot > 0.0
        and math.isfinite(va_circ_tot)
        and va_circ_tot > 0.0
    ):
        raise InputError("VA baseline pressure drop must be finite and positive for VA-vs-VAA ratios")
    visc_ratio = float(vaa["arterial_dp_viscous_mmHg"]) / va_art_visc
    art_tot_drop_pct = (float(vaa["arterial_dp_total_mmHg"]) - va_art_tot) / va_art_tot * 100.0
    circ_tot_drop_pct = (float(vaa["circuit_dp_total_mmHg"]) - va_circ_tot) / va_circ_tot * 100.0
    if not all(math.isfinite(v) for v in (visc_ratio, art_tot_drop_pct, circ_tot_drop_pct)):
        raise InputError("VA-vs-VAA pressure-drop ratio calculation produced non-finite float values")
    return {
        "VA": va,
        "VAA": vaa,
        "vaa_over_va_viscous_arterial_ratio": visc_ratio,
        "vaa_arterial_total_drop_pct": art_tot_drop_pct,
        "vaa_circuit_total_drop_pct": circ_tot_drop_pct,
    }


def term_vs_periviable_scaling_wall(
    *,
    term_mass_g: float = TERM_CORD_MEAN_MASS_G,
    periviable_mass_g: float = PERIVIABLE_22_23WK_MEAN_MASS_G,
    term_arterial_id_mm: float = 1.6,
    term_venous_id_mm: float = 2.6,
    cannula_length_mm: float = 40.0,
    term_flow_mL_min: float = 70.0,
    periviable_flow_mL_min: float = 66.6,
    viscosity_Pa_s: float = BLOOD_VISCOSITY_REF_PA_S,
) -> dict[str, object]:
    """Quantify allometric Hagen-Poiseuille resistance wall from term (3,343 g) to periviable (536 g)."""
    m_term = _validate_finite_float(term_mass_g, "term_mass_g", positive=True, max_abs=1e5)
    m_peri = _validate_finite_float(periviable_mass_g, "periviable_mass_g", positive=True, max_abs=1e5)
    try:
        mass_ratio = m_term / m_peri
        iso_diameter_scale = (m_peri / m_term) ** (1.0 / 3.0)
        if not (math.isfinite(mass_ratio) and math.isfinite(iso_diameter_scale) and iso_diameter_scale > 0.0):
            raise InputError("Allometric scaling mass ratio exceeded finite positive float bounds")
        fixed_length_resistance_amplification = iso_diameter_scale ** (-4.0)  # (M_term/M_peri)^(4/3)
        proportional_length_resistance_amplification = iso_diameter_scale ** (-3.0)  # M_term/M_peri
        fixed_flow_shear_amplification = iso_diameter_scale ** (-3.0)
    except (OverflowError, ZeroDivisionError) as exc:
        raise InputError(f"Allometric scaling wall overflowed float bounds: {exc}") from None
    if not all(
        math.isfinite(v)
        for v in (
            fixed_length_resistance_amplification,
            proportional_length_resistance_amplification,
            fixed_flow_shear_amplification,
        )
    ):
        raise InputError("Allometric scaling wall produced non-finite amplification factors")

    term_vaa = circuit_hydraulics_va_vs_vaa(
        blood_flow_mL_min=term_flow_mL_min,
        arterial_cannula_id_mm=term_arterial_id_mm,
        arterial_cannula_length_mm=cannula_length_mm,
        venous_cannula_id_mm=term_venous_id_mm,
        venous_cannula_length_mm=cannula_length_mm,
        viscosity_Pa_s=viscosity_Pa_s,
    )
    peri_art_id = term_arterial_id_mm * iso_diameter_scale
    peri_ven_id = term_venous_id_mm * iso_diameter_scale
    peri_vaa = circuit_hydraulics_va_vs_vaa(
        blood_flow_mL_min=periviable_flow_mL_min,
        arterial_cannula_id_mm=peri_art_id,
        arterial_cannula_length_mm=cannula_length_mm,
        venous_cannula_id_mm=peri_ven_id,
        venous_cannula_length_mm=cannula_length_mm,
        viscosity_Pa_s=viscosity_Pa_s,
    )
    return {
        "term_mass_g": m_term,
        "periviable_mass_g": m_peri,
        "mass_ratio_term_over_periviable": mass_ratio,
        "isometric_diameter_scale": iso_diameter_scale,
        "fixed_length_resistance_amplification_d_minus_4": fixed_length_resistance_amplification,
        "proportional_length_resistance_amplification": proportional_length_resistance_amplification,
        "fixed_flow_wall_shear_amplification_d_minus_3": fixed_flow_shear_amplification,
        "term_arterial_id_mm": term_arterial_id_mm,
        "periviable_scaled_arterial_id_mm": peri_art_id,
        "term_venous_id_mm": term_venous_id_mm,
        "periviable_scaled_venous_id_mm": peri_ven_id,
        "term_va_arterial_dp_mmHg": term_vaa["VA"]["arterial_dp_total_mmHg"],
        "term_vaa_arterial_dp_mmHg": term_vaa["VAA"]["arterial_dp_total_mmHg"],
        "periviable_va_arterial_dp_mmHg": peri_vaa["VA"]["arterial_dp_total_mmHg"],
        "periviable_vaa_arterial_dp_mmHg": peri_vaa["VAA"]["arterial_dp_total_mmHg"],
        "periviable_vaa_arterial_wall_shear_Pa": peri_vaa["VAA"]["arterial_wall_shear_Pa"],
        "term_vaa_arterial_wall_shear_Pa": term_vaa["VAA"]["arterial_wall_shear_Pa"],
    }


# ---------------------------------------------------------------------------
# 4. Wall-shear hemolysis envelope & exact ASTM F1841 NIH dimensional audit
# ---------------------------------------------------------------------------


def cumulative_hemolysis_index(
    exposures: Sequence[tuple[float, float]],
    law: HemolysisLaw,
) -> float:
    """Grigioni/Garon linearized subdivision-invariant cumulative hemolysis index HI = dpfHb/Hb.

    Each element of ``exposures`` is ``(wall_shear_Pa, residence_time_s)``.
    Using ``D_i = C^(1/beta) * tau_i^(alpha/beta) * t_i`` and ``HI = (sum_i D_i)^beta``,
    splitting a uniform segment ``(tau, t)`` into ``N`` sub-segments ``(tau, t/N)``
    preserves ``HI`` identically to machine precision.
    """
    if not isinstance(law, HemolysisLaw):
        raise InputError(f"law must be a HemolysisLaw, got {type(law).__name__}")
    c_coeff = law.c_coeff
    alpha_shear = law.alpha_shear
    beta_time = law.beta_time
    if isinstance(exposures, (str, bytes)) or not exposures:
        raise InputError("exposures must contain at least one (shear_Pa, time_s) pair")
    try:
        tau_exp = alpha_shear / beta_time
    except (OverflowError, ZeroDivisionError) as exc:
        raise InputError(f"Hemolysis law parameters overflowed float bounds: {exc}") from None
    tau_sum = 0.0
    for idx, pair in enumerate(exposures):
        if isinstance(pair, (str, bytes)) or not isinstance(pair, Sequence) or len(pair) != 2:
            raise InputError(f"exposures[{idx}] must be a (shear_Pa, time_s) 2-tuple")
        tau = _validate_finite_float(pair[0], f"exposures[{idx}].shear_Pa", nonneg=True, max_abs=1e5)
        dt = _validate_finite_float(pair[1], f"exposures[{idx}].time_s", nonneg=True, max_abs=1e6)
        if tau == 0.0 or dt == 0.0:
            continue
        try:
            tau_sum += (tau ** tau_exp) * dt
        except OverflowError as exc:
            raise InputError(f"Hemolysis exposure accumulation overflowed float bounds: {exc}") from None
        if not math.isfinite(tau_sum):
            raise InputError("Hemolysis exposure accumulation overflowed finite float bounds")
    if tau_sum == 0.0:
        return 0.0
    try:
        hi_val = c_coeff * (tau_sum ** beta_time)
    except OverflowError as exc:
        raise InputError(f"Hemolysis index overflowed float bounds: {exc}") from None
    if not math.isfinite(hi_val):
        raise InputError("Hemolysis index overflowed finite float bounds")
    return hi_val


def hemolysis_sensitivity_envelope(
    exposures: Sequence[tuple[float, float]],
    *,
    hemoglobin_g_per_dL: float = 12.2,
    hematocrit_pct: float = 38.6,
    blood_flow_mL_min: float = 66.6,
    circuit_volume_mL: float = 20.0,
    duration_min: float = 240.0,
) -> dict[str, dict[str, object]]:
    """Compute single-pass HI and cumulative loop ASTM NIH across all 3 literature laws.

    Physically, the cumulative loop lysed-hemoglobin fraction cannot exceed ``1.0``
    (100% RBC lysis). When an extreme non-physiological shear/duration exposure
    drives the raw power-law extrapolation ``loop_hi_unclamped > 1.0``, ``loop_hi``
    saturates at ``1.0`` and ``loop_hi_saturated`` is set to ``True`` while preserving
    all non-saturated physiological values unchanged.
    """
    hb = _validate_finite_float(hemoglobin_g_per_dL, "hemoglobin_g_per_dL", positive=True, max_abs=30.0)
    hct = _validate_finite_float(hematocrit_pct, "hematocrit_pct", nonneg=True, max_abs=85.0)
    q_ml_min = _validate_finite_float(blood_flow_mL_min, "blood_flow_mL_min", positive=True, max_abs=1e5)
    v_ml = _validate_finite_float(circuit_volume_mL, "circuit_volume_mL", positive=True, max_abs=1e5)
    dt_min = _validate_finite_float(duration_min, "duration_min", positive=True, max_abs=1e6)

    n_passes = (q_ml_min * dt_min) / v_ml
    if not math.isfinite(n_passes) or n_passes <= 0.0:
        raise InputError("Loop pass count overflowed or underflowed finite positive float bounds")
    plasma_frac = (100.0 - hct) / 100.0
    envelope: dict[str, dict[str, object]] = {}
    for law_id, law in HEMOLYSIS_LAWS.items():
        hi_single = cumulative_hemolysis_index(exposures, law)
        # Linearized multi-pass damage scaling: D_total = n_passes * D_single -> HI_total = HI_single * n_passes^beta
        hi_loop_raw = hi_single * (n_passes ** law.beta_time)
        if not math.isfinite(hi_loop_raw):
            raise InputError(f"Unclamped loop hemolysis index overflowed finite float bounds for {law_id}")
        loop_hi_saturated = hi_loop_raw > 1.0
        hi_loop = 1.0 if loop_hi_saturated else hi_loop_raw
        # delta_pfHb [mg/dL] = HI * Hb [g/dL] * 1000 [mg/g] / ((100 - Hct)/100)
        delta_pfhb_mg_dL = (hi_loop * hb * 1000.0) / plasma_frac
        nih_g_per_100L = compute_astm_nih(
            delta_pfhb_mg_dL=delta_pfhb_mg_dL,
            circuit_volume_mL=v_ml,
            hematocrit_pct=hct,
            blood_flow_mL_min=q_ml_min,
            duration_min=dt_min,
        )["nih_g_per_100L"]
        envelope[law_id] = {
            "single_pass_hi": hi_single,
            "loop_passes": n_passes,
            "loop_hi_unclamped": hi_loop_raw,
            "loop_hi": hi_loop,
            "loop_hi_saturated": loop_hi_saturated,
            "predicted_delta_pfhb_mg_dL": delta_pfhb_mg_dL,
            "predicted_nih_g_per_100L": nih_g_per_100L,
        }
    return envelope


def compute_astm_nih(
    *,
    delta_pfhb_mg_dL: float,
    circuit_volume_mL: float,
    hematocrit_pct: float,
    blood_flow_mL_min: float,
    duration_min: float,
    unreplaced_draw_total_mL: float = 0.0,
) -> dict[str, float]:
    """Exact dimensionally verified ASTM F1841 Normalized Index of Hemolysis [g / 100 L].

    Dimensional proof:
      delta_pfHb [mg/dL] = delta_pfHb * (1e-3 g / 0.1 L) = delta_pfHb * (1e-2 g/L)
                         = delta_pfHb [g / 100 L].
      V [mL] / (Q [mL/min] * dT [min]) is dimensionless.
      (100 - Hct) / 100 is dimensionless plasma fraction.
    Therefore:
      NIH [g / 100 L] = delta_pfHb [mg/dL] * V [mL] * ((100 - Hct)/100) / (Q [mL/min] * dT [min]).

    Notice that placing an extra ``* 1000`` in the denominator (as printed in
    Heyer et al. 2025 Eq. 1 MathML) introduces an exact 1,000x unit error.
    """
    dpfhb = _validate_finite_float(delta_pfhb_mg_dL, "delta_pfhb_mg_dL", nonneg=True, max_abs=1e6)
    v_ml = _validate_finite_float(circuit_volume_mL, "circuit_volume_mL", positive=True, max_abs=1e6)
    hct = _validate_finite_float(hematocrit_pct, "hematocrit_pct", nonneg=True, max_abs=95.0)
    q_ml_min = _validate_finite_float(blood_flow_mL_min, "blood_flow_mL_min", positive=True, max_abs=1e6)
    dt_min = _validate_finite_float(duration_min, "duration_min", positive=True, max_abs=1e6)
    draw_ml = _validate_finite_float(unreplaced_draw_total_mL, "unreplaced_draw_total_mL", nonneg=True, max_abs=v_ml * 0.9)

    plasma_frac = (100.0 - hct) / 100.0
    denom = q_ml_min * dt_min
    if not math.isfinite(denom) or denom <= 0.0:
        raise InputError("Blood flow * duration product underflowed or overflowed finite positive float bounds")
    nih_exact = dpfhb * v_ml * plasma_frac / denom
    nih_heyer_eq1_literal = nih_exact / 1000.0
    mean_depleted_v = v_ml - 0.5 * draw_ml
    nih_midpoint_depleted = dpfhb * mean_depleted_v * plasma_frac / denom
    prime_depletion_pct = (draw_ml / v_ml) * 100.0
    if not all(
        math.isfinite(v)
        for v in (nih_exact, nih_heyer_eq1_literal, nih_midpoint_depleted, prime_depletion_pct)
    ):
        raise InputError("Computed ASTM NIH overflowed finite float bounds")
    return {
        "nih_g_per_100L": nih_exact,
        "nih_heyer_eq1_literal_erroneous_div1000": nih_heyer_eq1_literal,
        "eq1_error_factor": 1000.0 if nih_exact > 0.0 else 1.0,
        "prime_depletion_pct": prime_depletion_pct,
        "nih_midpoint_volume_adjusted_g_per_100L": nih_midpoint_depleted,
    }


# ---------------------------------------------------------------------------
# 5. Multi-objective design-space sweep & exact Pareto frontier extraction
# ---------------------------------------------------------------------------


def _pareto_dominates(
    min_a: Sequence[float],
    max_a: Sequence[float],
    min_b: Sequence[float],
    max_b: Sequence[float],
) -> bool:
    """Return True iff candidate A Pareto-dominates candidate B."""
    strictly_better = False
    for va, vb in zip(min_a, min_b):
        if va > vb:
            return False
        if va < vb:
            strictly_better = True
    for va, vb in zip(max_a, max_b):
        if va < vb:
            return False
        if va > vb:
            strictly_better = True
    return strictly_better


def extract_pareto_frontier(
    candidates: Sequence[Mapping[str, object]],
    *,
    minimize_keys: Sequence[str],
    maximize_keys: Sequence[str],
) -> tuple[list[dict[str, object]], list[int]]:
    """Extract exact non-dominated Pareto frontier from candidate dicts (fail-closed on non-finite values)."""
    if not candidates:
        raise InputError("candidates must be non-empty")
    if not minimize_keys and not maximize_keys:
        raise InputError("At least one minimize or maximize objective key is required")

    validated_min: list[list[float]] = []
    validated_max: list[list[float]] = []
    for idx, cand in enumerate(candidates):
        row_min: list[float] = []
        for k in minimize_keys:
            if k not in cand:
                raise InputError(f"candidates[{idx}] missing minimize objective key {k!r}")
            row_min.append(_validate_finite_float(cand[k], f"candidates[{idx}][{k!r}]"))
        row_max: list[float] = []
        for k in maximize_keys:
            if k not in cand:
                raise InputError(f"candidates[{idx}] missing maximize objective key {k!r}")
            row_max.append(_validate_finite_float(cand[k], f"candidates[{idx}][{k!r}]"))
        validated_min.append(row_min)
        validated_max.append(row_max)

    frontier_indices: list[int] = []
    for i in range(len(candidates)):
        dominated = any(
            i != j
            and _pareto_dominates(
                validated_min[j], validated_max[j], validated_min[i], validated_max[i]
            )
            for j in range(len(candidates))
        )
        if not dominated:
            frontier_indices.append(i)
    return [dict(candidates[i]) for i in frontier_indices], frontier_indices


def run_ap_design_pareto_sweep(
    *,
    profile: BloodGasProfile | None = None,
    blood_flow_mL_min: float = 66.6,
    sweep_ratio: float = 2.0,
    inlet_po2_mmHg: float = 19.0,
    inlet_pco2_mmHg: float = 51.0,
    cannulation_mode: str = "VAA",
    arterial_cannula_id_mm: float = 1.0,
    venous_cannula_id_mm: float = 1.4,
    cannula_length_mm: float = 35.0,
) -> dict[str, object]:
    """Deterministic multi-objective AP oxygenator + cannulation Pareto design-space sweep.

    Explores hollow-fiber PMP and silicon/PDMS microfluidic design families across
    exchange area and blood-channel gap / void thickness at a fixed literature
    reference flow (e.g., 24-wk 66.6 mL/min; engineering benchmark only, NOT a
    clinical setpoint).
    """
    prof = BLOOD_PROFILES["human_fetal_hbf"] if profile is None else profile
    if not isinstance(prof, BloodGasProfile):
        raise InputError(f"profile must be a BloodGasProfile, got {type(prof).__name__}")
    sweep_ratio_val = _validate_finite_float(sweep_ratio, "sweep_ratio", positive=True, max_abs=1e4)
    if cannulation_mode not in {"VA", "VAA"}:
        raise InputError(f"cannulation_mode must be 'VA' or 'VAA', got {cannulation_mode!r}")

    # Deterministic 18-point design grid spanning PMP hollow fiber & microfluidic PDMS families
    # (includes realistic suboptimal/thick-membrane/high-tortuosity designs to exercise strict Pareto domination)
    grid_specs: list[tuple[str, str, float, float, float, float, float, float]] = [
        # (design_id, kind, area_m2, dh_um, path_len_mm, mem_um, perm_o2_barrer, perm_co2_barrer)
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
    ]

    candidates: list[dict[str, object]] = []
    for design_id, mkind, area_m2, dh_um, plen_mm, mem_um, p_o2, p_co2 in grid_specs:
        dh_m = dh_um * 1e-6
        # Physical priming volume = A_mem * (d_h / 4) * 1e6 + 2.0 mL header allowance
        prime_mL = area_m2 * (dh_m / 4.0) * 1e6 + 2.0
        geom = OxygenatorGeometry(
            name=design_id,
            membrane_kind=mkind,
            exchange_area_m2=area_m2,
            priming_volume_mL=prime_mL,
            hydraulic_diameter_m=dh_m,
            blood_path_length_m=plen_mm * 1e-3,
            membrane_thickness_m=mem_um * 1e-6,
            membrane_permeability_o2_barrer=p_o2,
            membrane_permeability_co2_barrer=p_co2,
            pressure_tortuosity_factor=1.8 if mkind == "hollow_fiber_pmp" else 1.2,
        )
        gas = solve_oxygenator_axial_ode(
            geom,
            prof,
            blood_flow_mL_min=blood_flow_mL_min,
            sweep_flow_mL_min=blood_flow_mL_min * sweep_ratio_val,
            inlet_po2_mmHg=inlet_po2_mmHg,
            inlet_pco2_mmHg=inlet_pco2_mmHg,
            n_steps=40,
        )
        hyd = _circuit_hydraulics_for_mode(
            cannulation_mode,
            blood_flow_mL_min=blood_flow_mL_min,
            arterial_cannula_id_mm=arterial_cannula_id_mm,
            arterial_cannula_length_mm=cannula_length_mm,
            venous_cannula_id_mm=venous_cannula_id_mm,
            venous_cannula_length_mm=cannula_length_mm,
            oxygenator=geom,
            viscosity_Pa_s=prof.viscosity_Pa_s,
        )
        exposures = [(s["wall_shear_Pa"], s["residence_time_s"]) for s in hyd["segments"]]
        hemo = hemolysis_sensitivity_envelope(
            exposures,
            hemoglobin_g_per_dL=prof.hemoglobin_g_per_dL,
            hematocrit_pct=prof.hematocrit_pct,
            blood_flow_mL_min=blood_flow_mL_min,
            circuit_volume_mL=hyd["circuit_priming_volume_mL"],
            duration_min=240.0,
        )
        candidates.append({
            "design_id": design_id,
            "membrane_kind": mkind,
            "cannulation_mode": cannulation_mode,
            "exchange_area_m2": area_m2,
            "hydraulic_diameter_um": dh_um,
            "oxygenator_priming_volume_mL": round(prime_mL, 4),
            "circuit_priming_volume_mL": round(hyd["circuit_priming_volume_mL"], 4),
            "oxygenator_delta_p_mmHg": round(hyd["oxygenator_dp_total_mmHg"], 4),
            "total_delta_p_mmHg": round(hyd["circuit_dp_total_mmHg"], 4),
            "o2_transfer_mL_per_L": round(gas["o2_transfer_mL_per_L"], 4),
            "o2_transfer_mL_per_min": round(gas["o2_transfer_mL_per_min"], 4),
            "co2_removal_mL_per_min": round(gas["co2_removal_mL_per_min"], 4),
            "outlet_so2_pct": round(gas["outlet_so2_pct"], 4),
            "outlet_pco2_mmHg": round(gas["outlet_pco2_mmHg"], 4),
            "hemolysis_hi_zhang_single_pass": hemo["zhang_2011"]["single_pass_hi"],
            "hemolysis_hi_heuser_single_pass": hemo["heuser_opitz_1980"]["single_pass_hi"],
            "hemolysis_hi_giersiepen_single_pass": hemo["giersiepen_1990"]["single_pass_hi"],
            "predicted_nih_zhang_g_per_100L": hemo["zhang_2011"]["predicted_nih_g_per_100L"],
            "predicted_nih_giersiepen_g_per_100L": hemo["giersiepen_1990"]["predicted_nih_g_per_100L"],
            "hemolysis_loop_saturated_zhang": hemo["zhang_2011"]["loop_hi_saturated"],
            "hemolysis_loop_saturated_giersiepen": hemo["giersiepen_1990"]["loop_hi_saturated"],
            "stiffness_auto_refined": bool(gas["stiffness_auto_refined"]),
            "o2_mass_balance_rel_residual": gas["o2_mass_balance_rel_residual"],
            "co2_mass_balance_rel_residual": gas["co2_mass_balance_rel_residual"],
        })

    min_keys = ("circuit_priming_volume_mL", "total_delta_p_mmHg", "hemolysis_hi_zhang_single_pass")
    max_keys = ("o2_transfer_mL_per_min",)
    frontier, frontier_idx = extract_pareto_frontier(candidates, minimize_keys=min_keys, maximize_keys=max_keys)
    frontier_set = set(frontier_idx)
    for idx, row in enumerate(candidates):
        row["pareto_non_dominated"] = idx in frontier_set

    return {
        "profile_id": prof.profile_id,
        "blood_flow_mL_min": blood_flow_mL_min,
        "cannulation_mode": cannulation_mode,
        "minimize_objectives": list(min_keys),
        "maximize_objectives": list(max_keys),
        "n_candidates": len(candidates),
        "n_pareto_frontier": len(frontier),
        "n_stiffness_auto_refined": sum(1 for c in candidates if c["stiffness_auto_refined"]),
        "pareto_design_ids": [c["design_id"] for c in frontier],
        "candidates": candidates,
        "frontier": frontier,
    }


# ---------------------------------------------------------------------------
# 6. Pinned 6-check analytical, conservation & Pareto verification suite
# ---------------------------------------------------------------------------


AP_VERIFICATION_CHECK_IDS: frozenset[str] = frozenset({
    "linear_henry_ntu_rk4_o4_convergence",
    "coupled_gas_mass_conservation",
    "hill_bohr_and_davenport_haldane_inversion",
    "poiseuille_vaa_halving_and_allometric_scaling",
    "hemolysis_subdivision_invariance_and_nih_units",
    "pareto_frontier_dominance_invariant",
})


def run_ap_engineering_verification_suite(
    *,
    pareto_24wk_sweep: dict[str, object] | None = None,
) -> dict[str, object]:
    """Run all 6 pinned analytic, conservation, scaling & Pareto verification checks."""
    checks: list[dict[str, object]] = []

    # 1. Linear Henry-law (Hb=0) constant-sweep NTU exact agreement + O(h^4) RK4 convergence
    hb0_prof = BloodGasProfile(
        profile_id="linear_henry_plasma",
        species="synthetic_plasma_hb0",
        hemoglobin_g_per_dL=0.0,
        hematocrit_pct=0.0,
        p50_ref_mmHg=20.0,
        hill_n=2.7,
        ph_ref=7.40,
        bohr_dlog10_p50_dph=-0.48,
        buffer_beta_mM_per_pH=25.0,
        haldane_span_mL_per_dL=0.0,
    )
    test_geom = OxygenatorGeometry(
        name="analytic_ntu_check",
        membrane_kind="hollow_fiber_pmp",
        exchange_area_m2=0.10,
        priming_volume_mL=10.0,
        hydraulic_diameter_m=300e-6,
        blood_path_length_m=0.04,
        membrane_thickness_m=50e-6,
        membrane_permeability_o2_barrer=150.0,
        membrane_permeability_co2_barrer=600.0,
    )
    k_lin = 5.0e-4
    q_lin = 60.0  # 0.01 dL/s
    p_in_lin = 20.0
    p_gas_lin = ATM_MMHG - WATER_VAPOR_37C_MMHG
    ntu_exact = (k_lin * test_geom.exchange_area_m2) / ((q_lin / 6000.0) * hb0_prof.alpha_o2_mL_dL_mmHg)
    eps_exact = ntu_effectiveness(ntu_exact, 0.0, flow_arrangement="constant_sweep")
    po2_analytic = p_in_lin + eps_exact * (p_gas_lin - p_in_lin)
    errs_ntu: list[float] = []
    for n_st in (16, 32, 256):
        sol = solve_oxygenator_axial_ode(
            test_geom,
            hb0_prof,
            blood_flow_mL_min=q_lin,
            sweep_flow_mL_min=600.0,
            inlet_po2_mmHg=p_in_lin,
            inlet_pco2_mmHg=45.0,
            sweep_f_o2=1.0,
            sweep_f_co2=0.0,
            n_steps=n_st,
            constant_sweep=True,
            k_override_o2_mL_m2_s_mmHg=k_lin,
        )
        errs_ntu.append(abs(float(sol["outlet_po2_mmHg"]) - po2_analytic))
    rk4_ratio = errs_ntu[0] / max(errs_ntu[1], 1e-30)
    finest_rel_err = errs_ntu[-1] / max(abs(po2_analytic), 1.0)
    passed_1 = errs_ntu[-1] < 1e-8 and finest_rel_err < 1e-11 and 15.0 <= rk4_ratio <= 17.5
    checks.append({
        "case": "linear_henry_ntu_rk4_o4_convergence",
        "passed": passed_1,
        "finest_abs_error_mmHg": errs_ntu[-1],
        "finest_rel_error": finest_rel_err,
        "rk4_refinement_ratio_16_to_32": rk4_ratio,
        "ntu_exact": ntu_exact,
        "threshold": "finest_abs_err < 1e-8 mmHg, finest_rel_err < 1e-11, and 15.0 <= refinement_ratio <= 17.5",
    })

    # 2. Coupled nonlinear HbF & porcine blood-vs-sweep mass conservation (< 1e-12)
    max_mb_err = 0.0
    for pid in ("human_fetal_hbf", "adult_porcine_iso7199"):
        sol = solve_oxygenator_axial_ode(
            test_geom,
            BLOOD_PROFILES[pid],
            blood_flow_mL_min=66.6,
            sweep_flow_mL_min=133.2,
            inlet_po2_mmHg=19.0 if pid == "human_fetal_hbf" else 46.7,
            inlet_pco2_mmHg=51.0 if pid == "human_fetal_hbf" else 45.0,
            n_steps=60,
            constant_sweep=False,
        )
        max_mb_err = max(
            max_mb_err,
            float(sol["o2_mass_balance_rel_residual"]),
            float(sol["co2_mass_balance_rel_residual"]),
        )
    passed_2 = max_mb_err < 1e-12
    checks.append({
        "case": "coupled_gas_mass_conservation",
        "passed": passed_2,
        "max_rel_residual": max_mb_err,
        "threshold": "< 1e-12",
    })

    # 3. Hill+Bohr & Davenport+Haldane round-trip inversion & physiological directionality
    fetal = BLOOD_PROFILES["human_fetal_hbf"]
    o2_in = blood_o2_content_mL_dL(25.0, fetal, ph=7.30, pco2_mmHg=50.0)
    po2_back = po2_from_o2_content_mmHg(o2_in["total_mL_dL"], fetal, ph=7.30, pco2_mmHg=50.0)
    co2_in = blood_co2_content_mL_dL(48.0, fetal, so2_fraction=0.60)
    pco2_back = pco2_from_co2_content_mmHg(co2_in["total_mL_dL"], fetal, so2_fraction=0.60)
    # Bohr sign: lower pH -> higher P50; Haldane sign: higher sO2 -> lower C_CO2 at same pCO2
    bohr_ok = effective_p50_mmHg(7.25, 45.0, fetal) > effective_p50_mmHg(7.40, 45.0, fetal)
    haldane_ok = (
        blood_co2_content_mL_dL(45.0, fetal, so2_fraction=0.38)["total_mL_dL"]
        > blood_co2_content_mL_dL(45.0, fetal, so2_fraction=0.82)["total_mL_dL"]
    )
    inv_err = max(abs(po2_back - 25.0), abs(pco2_back - 48.0))
    passed_3 = inv_err < 1e-10 and bohr_ok and haldane_ok
    checks.append({
        "case": "hill_bohr_and_davenport_haldane_inversion",
        "passed": passed_3,
        "max_roundtrip_mmHg_error": inv_err,
        "bohr_direction_ok": bohr_ok,
        "haldane_direction_ok": haldane_ok,
        "threshold": "roundtrip < 1e-10 mmHg and Bohr/Haldane signs verified",
    })

    # 4. Hagen-Poiseuille VA->VAA exact 0.50x viscous halving + allometric d^-4 scaling
    vaa_chk = circuit_hydraulics_va_vs_vaa(
        blood_flow_mL_min=70.0,
        arterial_cannula_id_mm=1.6,
        arterial_cannula_length_mm=40.0,
        venous_cannula_id_mm=2.6,
        venous_cannula_length_mm=40.0,
    )
    scale_chk = term_vs_periviable_scaling_wall()
    expected_amp = (TERM_CORD_MEAN_MASS_G / PERIVIABLE_22_23WK_MEAN_MASS_G) ** (4.0 / 3.0)
    visc_ratio_err = abs(float(vaa_chk["vaa_over_va_viscous_arterial_ratio"]) - 0.5)
    amp_err = abs(float(scale_chk["fixed_length_resistance_amplification_d_minus_4"]) - expected_amp)
    passed_4 = visc_ratio_err < 1e-12 and amp_err < 1e-12
    checks.append({
        "case": "poiseuille_vaa_halving_and_allometric_scaling",
        "passed": passed_4,
        "vaa_viscous_ratio_error": visc_ratio_err,
        "allometric_d_minus_4_error": amp_err,
        "resistance_amplification_3343g_to_536g": expected_amp,
        "threshold": "< 1e-12",
    })

    # 5. Hemolysis subdivision invariance & exact ASTM NIH / Heyer Eq. 1 x1000 verification
    law_z = HEMOLYSIS_LAWS["zhang_2011"]
    hi_whole = cumulative_hemolysis_index([(12.0, 4.0)], law_z)
    hi_split = cumulative_hemolysis_index([(12.0, 0.5)] * 8, law_z)
    subdiv_err = abs(hi_whole - hi_split) / max(hi_whole, 1e-30)
    # Heyer 2025 (PMC12417390) genuine reported neonatal means:
    # dpfHb = 54.33 mg/dL, V = 55 mL, Hct = 30%, Q = 70 mL/min, dT = 180 min (60 -> 240 min)
    # Exact NIH = 54.33 * 55 * 0.70 / (70 * 180) = 0.166008 g/100 L (matches printed 0.165 g/100 L)
    nih_chk = compute_astm_nih(
        delta_pfhb_mg_dL=54.33,
        circuit_volume_mL=55.0,
        hematocrit_pct=30.0,
        blood_flow_mL_min=70.0,
        duration_min=180.0,
        unreplaced_draw_total_mL=5.0,
    )
    nih_ratio_err = abs(nih_chk["nih_g_per_100L"] / nih_chk["nih_heyer_eq1_literal_erroneous_div1000"] - 1000.0)
    passed_5 = (
        subdiv_err < 1e-12
        and nih_ratio_err < 1e-12
        and abs(nih_chk["nih_g_per_100L"] - (54.33 * 55.0 * 0.70 / (70.0 * 180.0))) < 1e-12
        and abs(nih_chk["prime_depletion_pct"] - 500.0 / 55.0) < 1e-12
    )
    checks.append({
        "case": "hemolysis_subdivision_invariance_and_nih_units",
        "passed": passed_5,
        "subdivision_rel_error": subdiv_err,
        "heyer_eq1_unit_ratio_error": nih_ratio_err,
        "prime_depletion_pct": nih_chk["prime_depletion_pct"],
        "threshold": "subdivision_err < 1e-12 and exact 1000x NIH error ratio",
    })

    # 6. Pareto frontier non-dominance & coverage invariant
    sweep = pareto_24wk_sweep if pareto_24wk_sweep is not None else run_ap_design_pareto_sweep()
    cands = sweep["candidates"]
    min_k = sweep["minimize_objectives"]
    max_k = sweep["maximize_objectives"]

    def _dom(a: Mapping[str, object], b: Mapping[str, object]) -> bool:
        return _pareto_dominates(
            [float(a[k]) for k in min_k],
            [float(a[k]) for k in max_k],
            [float(b[k]) for k in min_k],
            [float(b[k]) for k in max_k],
        )

    frontier_rows = [c for c in cands if c["pareto_non_dominated"]]
    dominated_rows = [c for c in cands if not c["pareto_non_dominated"]]
    no_frontier_dominated = not any(
        _dom(other, f) for f in frontier_rows for other in cands if other["design_id"] != f["design_id"]
    )
    all_nonfrontier_dominated = all(
        any(_dom(f, d) for f in frontier_rows) for d in dominated_rows
    )
    passed_6 = bool(frontier_rows) and no_frontier_dominated and all_nonfrontier_dominated
    checks.append({
        "case": "pareto_frontier_dominance_invariant",
        "passed": passed_6,
        "n_candidates": len(cands),
        "n_frontier": len(frontier_rows),
        "no_frontier_dominated": no_frontier_dominated,
        "all_nonfrontier_dominated": all_nonfrontier_dominated,
        "threshold": "exact Pareto non-dominance and domination coverage",
    })

    failed = [str(c["case"]) for c in checks if c["passed"] is not True]
    return {
        "all_passed": not failed,
        "failed_cases": failed,
        "checks": checks,
    }
