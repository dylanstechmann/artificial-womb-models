"""Module 2C Physics Core: Early Vascular-Onset & Perfusion-Diffusion-Shear-Starling Coupling.

Authorized under Decision D29 (living subpackage ``src/wombmodels/physics/``;
100% Python standard library, Python 3.10+ compatible, zero third-party
dependencies). Imports ``reaction_diffusion`` and ``_fitting`` strictly
read-only while leaving pinned ``T01-T39`` modules untouched.

Bridges the unmodeled physical chasm between Module 2A's avascular diffusion
ceiling (``~122-335 um``, mouse E8.5 / human CS8) and Module 3A's late-fetal
(24-28 wk) artificial-placenta oxygenator hydraulics by coupling four
first-principles continuum mechanisms:

1. **1D Axial Convective + Radial Diffusive Krogh Cylinder**:
   Exact logarithmic-mean cylindrical FVM radial slices coupled to 4th-order
   Runge-Kutta (RK4) axial blood/perfusate marching with nonlinear embryonic/
   fetal hemoglobin O2 (Hill+Bohr) and bicarbonate/Haldane CO2 buffering,
   closing species and carbon conservation to ``< 1e-12`` and exposing the
   Damkohler/Peclet (``Da/Pe``) flow-vs-diffusion depletion cliff.
2. **Murray-Law Microvascular Network Hydraulics & Endothelial Shear Window**:
   Exact energy-minimizing cube-law branching (``r_0^3 = sum r_i^3``),
   generation-invariant laminar wall shear evaluated against the
   mechanobiological endothelial remodeling window (``[0.1, 1.5] Pa``),
   ``d^-4`` non-cannulability scaling relative to embryonic cardiac head
   (``0.5-15 mmHg``), and parallel microfluidic early-interface trade-offs.
3. **Starling Transcapillary Filtration & Pericardial/Interstitial Edema**:
   ``J_v = L_p * S * ((P_c - P_i) - sigma * (pi_c - pi_i))`` with capillary
   hydrostatic pressure coupled to arteriolar/venous/afterload pressure via
   pre-/post-capillary resistance partitioning, plus exact closed-form
   transient interstitial volume dynamics.
4. **Strictly Species-Separated Reference Carriers**:
   ``cell_free_linear_medium``, ``mouse_embryonic_e95_e125`` (``Mus musculus``),
   and ``human_embryonic_early_fetal_hbf`` (``Homo sapiens``); cross-species
   parameter pooling is forbidden.

Computational biophysics benchmark only: establishes NO prospective biological
validation, NO physiological calibration, NO clinical setpoints, NO protocol
instructions, NO procurement authorization, and advances 0 biological/clinical
gates.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

from ..artifacts import InputError
from ._fitting import _solve_davenport_buffer_ph_core, _validate_finite_float
from . import reaction_diffusion as rd

_LN10 = math.log(10.0)

PA_PER_MMHG = 133.322387415
ML_STPD_PER_MMOL = 22.414
# 1.34 mL O2 (STPD) / g Hb * 10 g/L per (g/dL) / 22.414 mL/mmol = 0.597840635... mM per (g/dL Hb)
HB_O2_MM_PER_G_DL = (1.34 * 10.0) / ML_STPD_PER_MMOL

ALPHA_O2_MM_PER_MMHG = float(rd.ALPHA_O2_MM_PER_MMHG)  # SECRETS-GUARD-IGNORE: Henry O2 solubility constant, not a credential
ALPHA_CO2_MM_PER_MMHG = float(rd.ALPHA_CO2_MM_PER_MMHG)  # SECRETS-GUARD-IGNORE: Henry CO2 solubility constant, not a credential
PK1_PRIME_37C = float(rd.PK1_PRIME_37C)  # SECRETS-GUARD-IGNORE: carbonic acid pK1' constant at 37C, not a credential

# Mechanobiological endothelial remodeling wall-shear stress window (Pa)
SHEAR_WINDOW_MIN_PA = 0.10
SHEAR_WINDOW_MAX_PA = 1.50

# Reference non-clinical verification gate identifiers (6 pinned mathematical gates)
VASCULAR_ONSET_CHECK_IDS: tuple[str, ...] = (
    "zero_flow_reduces_to_module_2a_krogh_exact",
    "renkin_crone_axial_rk4_fourth_order",
    "murray_law_minimum_dissipation_stationary",
    "coupled_mass_and_carbon_conservation",
    "starling_edema_and_shear_window_monotone",
    "species_separation_and_non_clinical_guardrails_enforced",
)


@dataclass(frozen=True)
class EmbryonicCarrierProfile:
    """Strictly species-separated blood or cell-free perfusate carrier profile."""

    profile_id: str
    species: str
    stage_scope: str
    hemoglobin_g_per_dL: float
    p50_ref_mmHg: float
    hill_n: float
    ph_ref: float
    bohr_dlog10_p50_dph: float
    hco3_ref_mM: float
    buffer_beta_mM_per_pH: float
    haldane_span_mM: float
    viscosity_Pa_s: float
    oncotic_pi_c_mmHg: float
    bicarbonate_carrier: bool = True

    def __post_init__(self) -> None:
        _validate_finite_float(self.hemoglobin_g_per_dL, "hemoglobin_g_per_dL", nonneg=True, max_abs=30.0)
        _validate_finite_float(self.p50_ref_mmHg, "p50_ref_mmHg", positive=True, max_abs=500.0)
        _validate_finite_float(self.hill_n, "hill_n", positive=True, max_abs=10.0)
        ph_v = _validate_finite_float(self.ph_ref, "ph_ref", positive=True, max_abs=14.0)
        if not (5.5 <= ph_v <= 8.5):
            raise InputError(f"ph_ref must lie in [5.5, 8.5], got {ph_v}")
        _validate_finite_float(self.bohr_dlog10_p50_dph, "bohr_dlog10_p50_dph", max_abs=5.0)
        _validate_finite_float(self.hco3_ref_mM, "hco3_ref_mM", nonneg=True, max_abs=200.0)
        _validate_finite_float(self.buffer_beta_mM_per_pH, "buffer_beta_mM_per_pH", positive=True, max_abs=500.0)
        _validate_finite_float(self.haldane_span_mM, "haldane_span_mM", nonneg=True, max_abs=50.0)
        _validate_finite_float(self.viscosity_Pa_s, "viscosity_Pa_s", positive=True, max_abs=0.1)
        _validate_finite_float(self.oncotic_pi_c_mmHg, "oncotic_pi_c_mmHg", nonneg=True, max_abs=100.0)


CARRIER_PROFILES: dict[str, EmbryonicCarrierProfile] = {
    "cell_free_linear_medium": EmbryonicCarrierProfile(
        profile_id="cell_free_linear_medium",
        species="non_biological_synthetic_medium",
        stage_scope="linear_henry_law_and_renkin_crone_verification",
        hemoglobin_g_per_dL=0.0,
        p50_ref_mmHg=20.0,
        hill_n=2.7,
        ph_ref=7.40,
        bohr_dlog10_p50_dph=0.0,
        hco3_ref_mM=24.0,
        buffer_beta_mM_per_pH=15.0,
        haldane_span_mM=0.0,
        viscosity_Pa_s=1.0e-3,
        oncotic_pi_c_mmHg=0.0,
        bicarbonate_carrier=False,
    ),
    "mouse_embryonic_e95_e125": EmbryonicCarrierProfile(
        profile_id="mouse_embryonic_e95_e125",
        species="Mus musculus",
        stage_scope="E8.5-E12.5_vitelline_vascular_onset_reference_envelope",
        hemoglobin_g_per_dL=8.5,
        p50_ref_mmHg=16.0,
        hill_n=2.6,
        ph_ref=7.40,
        bohr_dlog10_p50_dph=-0.48,
        hco3_ref_mM=24.0,
        buffer_beta_mM_per_pH=15.0,
        haldane_span_mM=1.8,
        viscosity_Pa_s=2.4e-3,
        oncotic_pi_c_mmHg=6.0,
        bicarbonate_carrier=True,
    ),
    "human_embryonic_early_fetal_hbf": EmbryonicCarrierProfile(
        profile_id="human_embryonic_early_fetal_hbf",
        species="Homo sapiens",
        stage_scope="CS8_week3_to_week16_chorionic_villus_and_early_umbilical_reference_envelope",
        hemoglobin_g_per_dL=10.5,
        p50_ref_mmHg=19.5,
        hill_n=2.7,
        ph_ref=7.38,
        bohr_dlog10_p50_dph=-0.48,
        hco3_ref_mM=24.0,
        buffer_beta_mM_per_pH=15.0,
        haldane_span_mM=2.2,
        viscosity_Pa_s=2.8e-3,
        oncotic_pi_c_mmHg=8.0,
        bicarbonate_carrier=True,
    ),
}


@dataclass(frozen=True)
class StarlingParameters:
    """Transcapillary Starling filtration and interstitial-edema compliance parameters."""

    lp_s_mL_per_min_mmHg: float
    sigma_reflection: float
    pi_c_mmHg: float
    pi_i_mmHg: float
    p_i0_mmHg: float
    k_lymph_mL_per_min_mmHg: float
    j_lymph_max_mL_per_min: float
    interstitial_compliance_mL_per_mmHg: float
    alpha_post_capillary: float = 0.25

    def __post_init__(self) -> None:
        _validate_finite_float(self.lp_s_mL_per_min_mmHg, "lp_s_mL_per_min_mmHg", positive=True, max_abs=1e4)
        sig = _validate_finite_float(self.sigma_reflection, "sigma_reflection", nonneg=True, max_abs=1.0)
        if sig > 1.0:
            raise InputError(f"sigma_reflection must lie in [0, 1], got {sig}")
        _validate_finite_float(self.pi_c_mmHg, "pi_c_mmHg", nonneg=True, max_abs=100.0)
        _validate_finite_float(self.pi_i_mmHg, "pi_i_mmHg", nonneg=True, max_abs=100.0)
        _validate_finite_float(self.p_i0_mmHg, "p_i0_mmHg", max_abs=50.0)
        _validate_finite_float(self.k_lymph_mL_per_min_mmHg, "k_lymph_mL_per_min_mmHg", nonneg=True, max_abs=1e4)
        _validate_finite_float(self.j_lymph_max_mL_per_min, "j_lymph_max_mL_per_min", nonneg=True, max_abs=1e4)
        _validate_finite_float(
            self.interstitial_compliance_mL_per_mmHg,
            "interstitial_compliance_mL_per_mmHg",
            positive=True,
            max_abs=1e4,
        )
        av = _validate_finite_float(self.alpha_post_capillary, "alpha_post_capillary", nonneg=True, max_abs=1.0)
        if av > 1.0:
            raise InputError(f"alpha_post_capillary must lie in [0, 1], got {av}")


# ---------------------------------------------------------------------------
# 1. Blood / perfusate molar O2 & CO2 dissociation and exact inversion
# ---------------------------------------------------------------------------


def _effective_p50_mmHg(ph: float, pco2_mmHg: float, carrier: EmbryonicCarrierProfile) -> float:
    co2_term = 0.06 * math.log10(max(pco2_mmHg, 1.0) / 40.0)
    shift = max(-1.5, min(1.5, carrier.bohr_dlog10_p50_dph * (ph - carrier.ph_ref) + co2_term))
    return carrier.p50_ref_mmHg * (10.0 ** shift)


def _hill_so2(po2_mmHg: float, p50_mmHg: float, hill_n: float) -> float:
    if po2_mmHg <= 0.0:
        return 0.0
    log_r = hill_n * (math.log(po2_mmHg) - math.log(p50_mmHg))
    if log_r > 700.0:
        return 1.0
    if log_r < -745.0:
        return 0.0
    rp = math.exp(log_r)
    return rp / (1.0 + rp)


def carrier_o2_content_mM(
    c_o2_dissolved_mM: float,
    carrier: EmbryonicCarrierProfile,
    *,
    ph: float | None = None,
    pco2_mmHg: float = 38.0,
) -> tuple[float, float, float]:
    """Return ``(c_o2_total_mM, so2_fraction, po2_mmHg)`` for molar dissolved O2."""
    c_dis = _validate_finite_float(c_o2_dissolved_mM, "c_o2_dissolved_mM", nonneg=True, max_abs=1e3)
    ph_eff = carrier.ph_ref if ph is None else _validate_finite_float(ph, "ph", positive=True, max_abs=14.0)
    pco2_v = _validate_finite_float(pco2_mmHg, "pco2_mmHg", nonneg=True, max_abs=1e4)
    po2 = c_dis / ALPHA_O2_MM_PER_MMHG
    if carrier.hemoglobin_g_per_dL == 0.0:
        return c_dis, 0.0, po2
    p50 = _effective_p50_mmHg(ph_eff, pco2_v, carrier)
    so2 = _hill_so2(po2, p50, carrier.hill_n)
    bound_mM = HB_O2_MM_PER_G_DL * carrier.hemoglobin_g_per_dL * so2
    return c_dis + bound_mM, so2, po2


def carrier_co2_content_mM(
    c_co2_dissolved_mM: float,
    carrier: EmbryonicCarrierProfile,
    *,
    so2_fraction: float = 0.70,
    delta_lac_mM: float = 0.0,
) -> tuple[float, float, float, float]:
    """Return ``(c_co2_total_mM, ph, hco3_mM, pco2_mmHg)`` for molar dissolved CO2."""
    c_dis = _validate_finite_float(c_co2_dissolved_mM, "c_co2_dissolved_mM", nonneg=True, max_abs=1e3)
    so2 = _validate_finite_float(so2_fraction, "so2_fraction", nonneg=True, max_abs=1.0)
    dlac = _validate_finite_float(delta_lac_mM, "delta_lac_mM", max_abs=500.0)
    pco2 = c_dis / ALPHA_CO2_MM_PER_MMHG
    if not carrier.bicarbonate_carrier:
        return c_dis, carrier.ph_ref, 0.0, pco2
    target_hco3 = carrier.hco3_ref_mM - dlac
    ph, hco3_mM = _solve_davenport_buffer_ph_core(
        c_dis, target_hco3, carrier.ph_ref, carrier.buffer_beta_mM_per_pH, PK1_PRIME_37C
    )
    haldane_mM = (
        0.0
        if pco2 == 0.0
        else carrier.haldane_span_mM * (1.0 - so2) * (pco2 / (pco2 + 25.0))
    )
    return math.fsum((c_dis, hco3_mM, haldane_mM)), ph, hco3_mM, pco2


def _invert_o2_mM(
    c_tot_mM: float,
    carrier: EmbryonicCarrierProfile,
    ph: float,
    pco2_mmHg: float,
    max_po2_mmHg: float = 2000.0,
) -> tuple[float, float, float]:
    """Safeguarded Newton-bisection ``C_O2_tot [mM] -> (c_o2_dis_mM, so2, po2_mmHg)``."""
    if c_tot_mM <= 0.0:
        return 0.0, 0.0, 0.0
    if carrier.hemoglobin_g_per_dL == 0.0:
        po2 = c_tot_mM / ALPHA_O2_MM_PER_MMHG
        return c_tot_mM, 0.0, po2
    cap = HB_O2_MM_PER_G_DL * carrier.hemoglobin_g_per_dL
    p50 = _effective_p50_mmHg(ph, pco2_mmHg, carrier)
    hill_n = carrier.hill_n
    lo = 0.0
    hi = max_po2_mmHg
    hi_tot = ALPHA_O2_MM_PER_MMHG * hi + cap * _hill_so2(hi, p50, hill_n)
    if c_tot_mM > hi_tot:
        raise InputError(f"Total O2 content {c_tot_mM:.4f} mM exceeds upper bracket at {hi} mmHg")
    s_guess = max(1e-4, min(1.0 - 1e-4, c_tot_mM / max(cap, 1e-9)))
    log_r0 = math.log(s_guess / (1.0 - s_guess)) / hill_n
    log_x = math.log(p50) + log_r0
    x = 0.5 * (lo + hi) if abs(log_x) > 700.0 else min(hi * 0.99, max(1e-6, math.exp(log_x)))
    for _ in range(50):
        so2 = _hill_so2(x, p50, hill_n)
        f_val = ALPHA_O2_MM_PER_MMHG * x + cap * so2 - c_tot_mM
        if abs(f_val) <= 1e-14:
            return ALPHA_O2_MM_PER_MMHG * x, so2, x
        if f_val < 0.0:
            lo = x
        else:
            hi = x
        if hi - lo <= 1e-12:
            break
        df = ALPHA_O2_MM_PER_MMHG + cap * hill_n * so2 * (1.0 - so2) / max(x, 1e-12)
        cand = x - f_val / df if df > 0.0 else 0.5 * (lo + hi)
        x = cand if (lo < cand < hi) else 0.5 * (lo + hi)
    xm = 0.5 * (lo + hi)
    return ALPHA_O2_MM_PER_MMHG * xm, _hill_so2(xm, p50, hill_n), xm


def _invert_co2_mM(
    c_tot_mM: float,
    carrier: EmbryonicCarrierProfile,
    so2: float,
    delta_lac_mM: float,
    max_pco2_mmHg: float = 1000.0,
) -> tuple[float, float, float, float]:
    """Safeguarded Newton-bisection ``C_CO2_tot [mM] -> (c_co2_dis_mM, ph, hco3_mM, pco2_mmHg)``."""
    if c_tot_mM <= 0.0:
        if not carrier.bicarbonate_carrier:
            return 0.0, carrier.ph_ref, 0.0, 0.0
        ph0, hco3_0 = _solve_davenport_buffer_ph_core(
            0.0, carrier.hco3_ref_mM - delta_lac_mM, carrier.ph_ref, carrier.buffer_beta_mM_per_pH, PK1_PRIME_37C
        )
        return 0.0, ph0, hco3_0, 0.0
    if not carrier.bicarbonate_carrier:
        return c_tot_mM, carrier.ph_ref, 0.0, c_tot_mM / ALPHA_CO2_MM_PER_MMHG
    target_hco3 = carrier.hco3_ref_mM - delta_lac_mM
    beta = carrier.buffer_beta_mM_per_pH
    haldane_scale = carrier.haldane_span_mM * (1.0 - so2)
    lo = 0.0
    hi = max_pco2_mmHg
    _, hco3_hi = _solve_davenport_buffer_ph_core(
        ALPHA_CO2_MM_PER_MMHG * hi, target_hco3, carrier.ph_ref, beta, PK1_PRIME_37C
    )
    hi_tot = ALPHA_CO2_MM_PER_MMHG * hi + hco3_hi + haldane_scale * (hi / (hi + 25.0))
    if c_tot_mM > hi_tot:
        raise InputError(f"Total CO2 content {c_tot_mM:.4f} mM exceeds upper bracket at {hi} mmHg")
    x = min(hi * 0.9, max(1.0, 40.0))
    for _ in range(50):
        c_dis = ALPHA_CO2_MM_PER_MMHG * x
        ph, hco3_mM = _solve_davenport_buffer_ph_core(c_dis, target_hco3, carrier.ph_ref, beta, PK1_PRIME_37C)
        haldane = haldane_scale * (x / (x + 25.0))
        f_val = math.fsum((c_dis, hco3_mM, haldane)) - c_tot_mM
        if abs(f_val) <= 1e-14:
            return c_dis, ph, hco3_mM, x
        if f_val < 0.0:
            lo = x
        else:
            hi = x
        if hi - lo <= 1e-12:
            break
        denom = x * (_LN10 * hco3_mM + beta)
        if denom > 0.0:
            dhco3_dx = (hco3_mM * beta) / denom
            dhal_dx = haldane_scale * 25.0 / ((x + 25.0) ** 2)
            df = ALPHA_CO2_MM_PER_MMHG + dhco3_dx + dhal_dx
            cand = x - f_val / df if df > 1e-12 else 0.5 * (lo + hi)
        else:
            cand = 0.5 * (lo + hi)
        x = cand if (lo < cand < hi) else 0.5 * (lo + hi)
    xm = 0.5 * (lo + hi)
    c_dis_m = ALPHA_CO2_MM_PER_MMHG * xm
    ph_m, hco3_m = _solve_davenport_buffer_ph_core(c_dis_m, target_hco3, carrier.ph_ref, beta, PK1_PRIME_37C)
    return c_dis_m, ph_m, hco3_m, xm


def invert_carrier_o2_co2(
    c_o2_total_mM: float,
    c_co2_total_mM: float,
    carrier: EmbryonicCarrierProfile,
    *,
    delta_lac_mM: float = 0.0,
    init_so2: float = 0.65,
) -> dict[str, float]:
    """Fixed-point coupled molar inversion ``(C_O2_tot, C_CO2_tot) -> luminal dissolved state``."""
    co2_tot = _validate_finite_float(c_co2_total_mM, "c_co2_total_mM", nonneg=True, max_abs=1e3)
    o2_tot = _validate_finite_float(c_o2_total_mM, "c_o2_total_mM", nonneg=True, max_abs=1e3)
    dlac = _validate_finite_float(delta_lac_mM, "delta_lac_mM", max_abs=500.0)
    so2 = _validate_finite_float(init_so2, "init_so2", nonneg=True, max_abs=1.0)
    if carrier.hemoglobin_g_per_dL == 0.0 and not carrier.bicarbonate_carrier:
        return {
            "c_o2_mM": o2_tot,
            "po2_mmHg": o2_tot / ALPHA_O2_MM_PER_MMHG,
            "so2_fraction": 0.0,
            "c_co2_mM": co2_tot,
            "pco2_mmHg": co2_tot / ALPHA_CO2_MM_PER_MMHG,
            "ph": carrier.ph_ref,
            "hco3_mM": 0.0,
        }
    po2 = 25.0
    pco2 = 38.0
    c_o2_dis = o2_tot
    c_co2_dis = co2_tot
    ph = carrier.ph_ref
    hco3 = carrier.hco3_ref_mM
    for _ in range(25):
        c_co2_new, ph_new, hco3_new, pco2_new = _invert_co2_mM(co2_tot, carrier, so2, dlac)
        c_o2_new, so2_new, po2_new = _invert_o2_mM(o2_tot, carrier, ph_new, pco2_new)
        if (
            abs(po2_new - po2) <= 1e-12
            and abs(pco2_new - pco2) <= 1e-12
            and abs(so2_new - so2) <= 1e-13
        ):
            c_o2_dis, so2, po2 = c_o2_new, so2_new, po2_new
            c_co2_dis, ph, hco3, pco2 = c_co2_new, ph_new, hco3_new, pco2_new
            break
        c_o2_dis, so2, po2 = c_o2_new, so2_new, po2_new
        c_co2_dis, ph, hco3, pco2 = c_co2_new, ph_new, hco3_new, pco2_new
    return {
        "c_o2_mM": c_o2_dis,
        "po2_mmHg": po2,
        "so2_fraction": so2,
        "c_co2_mM": c_co2_dis,
        "pco2_mmHg": pco2,
        "ph": ph,
        "hco3_mM": hco3,
    }


# ---------------------------------------------------------------------------
# 2. Exact cylindrical logarithmic-mean radial Krogh FVM (exact on Krogh-Erlang)
# ---------------------------------------------------------------------------


def _build_cylindrical_logmean_mesh(
    r_cap_m: float,
    r_krogh_m: float,
    n_cells: int,
) -> tuple[list[float], list[float], list[float]]:
    """Build annular cylindrical mesh where logarithmic-mean faces make Krogh-Erlang exact.

    For nodes ``r_0 = r_cap < r_1 < ... < r_N = r_krogh``:
      * face conductance factor: ``g_f = 2*pi / ln(r_{i+1} / r_i)`` (multiplied by ``D_s``)
      * face log-mean radius squared: ``r_{f}^2 = (r_{i+1}^2 - r_i^2) / (2 * ln(r_{i+1} / r_i))``
      * annular node volumes per unit axial length:
          ``V_0 = pi * (r_{1/2}^2 - r_0^2)``,
          ``V_i = pi * (r_{i+1/2}^2 - r_{i-1/2}^2)``,
          ``V_N = pi * (r_N^2 - r_{N-1/2}^2)``.

    Exact algebraic property: for BOTH ``u(r) = ln(r)`` and ``u(r) = r^2``, the discrete
    divergence ``K_{i+1/2}(u_{i+1} - u_i) - K_{i-1/2}(u_i - u_{i-1})`` equals the exact
    analytic integral over ``V_i`` to machine precision (``~1e-15``) on ANY mesh size,
    while ``sum(V_i) == pi * (r_krogh^2 - r_cap^2)`` identically.
    """
    rc = _validate_finite_float(r_cap_m, "r_cap_m", positive=True, max_abs=0.1)
    rk = _validate_finite_float(r_krogh_m, "r_krogh_m", positive=True, max_abs=0.1)
    if rk <= rc:
        raise InputError(f"r_krogh_m ({rk}) must exceed r_cap_m ({rc})")
    if isinstance(n_cells, bool) or not isinstance(n_cells, int) or n_cells < 4 or n_cells > 2000:
        raise InputError(f"n_cells must be integer in [4, 2000], got {n_cells!r}")
    h = (rk - rc) / n_cells
    r_nodes = [rc + i * h for i in range(n_cells + 1)]
    r_nodes[-1] = rk

    geom_factors: list[float] = []
    rf_sq: list[float] = []
    for i in range(n_cells):
        r0 = r_nodes[i]
        r1 = r_nodes[i + 1]
        ln_ratio = math.log(r1 / r0)
        geom_factors.append((2.0 * math.pi) / ln_ratio)
        rf_sq.append((r1 * r1 - r0 * r0) / (2.0 * ln_ratio))

    volumes: list[float] = [0.0] * (n_cells + 1)
    volumes[0] = math.pi * (rf_sq[0] - rc * rc)
    for i in range(1, n_cells):
        volumes[i] = math.pi * (rf_sq[i] - rf_sq[i - 1])
    volumes[n_cells] = math.pi * (rk * rk - rf_sq[n_cells - 1])
    return r_nodes, geom_factors, volumes


def _thomas_scalar(lower: list[float], diag: list[float], upper: list[float], rhs: list[float]) -> list[float]:
    n = len(diag)
    c_p = [0.0] * n
    d_p = [0.0] * n
    piv = diag[0]
    if abs(piv) < 1e-300:
        raise InputError("Singular tridiagonal pivot in radial Krogh solver")
    c_p[0] = upper[0] / piv if n > 1 else 0.0
    d_p[0] = rhs[0] / piv
    for i in range(1, n):
        denom = diag[i] - lower[i] * c_p[i - 1]
        if abs(denom) < 1e-300:
            raise InputError("Singular tridiagonal elimination pivot in radial Krogh solver")
        c_p[i] = (upper[i] / denom) if i < n - 1 else 0.0
        d_p[i] = (rhs[i] - lower[i] * d_p[i - 1]) / denom
    x = [0.0] * n
    x[n - 1] = d_p[n - 1]
    for i in range(n - 2, -1, -1):
        x[i] = d_p[i] - c_p[i] * x[i + 1]
    return x


def _block2_thomas(
    a0: list[float],
    a1: list[float],
    d00: list[float],
    d01: list[float],
    d10: list[float],
    d11: list[float],
    c0: list[float],
    c1: list[float],
    r0: list[float],
    r1: list[float],
) -> tuple[list[float], list[float]]:
    """Exact block-2x2 tridiagonal Thomas solver for coupled (O2, Glc) radial FVM."""
    n = len(d00)
    u00 = [0.0] * n
    u01 = [0.0] * n
    u10 = [0.0] * n
    u11 = [0.0] * n
    y0 = [0.0] * n
    y1 = [0.0] * n

    for i in range(n):
        m00, m01, m10, m11 = d00[i], d01[i], d10[i], d11[i]
        b0, b1 = r0[i], r1[i]
        if i > 0:
            ai0, ai1 = a0[i], a1[i]
            m00 -= ai0 * u00[i - 1]
            m01 -= ai0 * u01[i - 1]
            m10 -= ai1 * u10[i - 1]
            m11 -= ai1 * u11[i - 1]
            b0 -= ai0 * y0[i - 1]
            b1 -= ai1 * y1[i - 1]
        det = m00 * m11 - m01 * m10
        if abs(det) < 1e-300:
            raise InputError("Singular 2x2 block pivot in radial Krogh Newton solve")
        inv_det = 1.0 / det
        inv00 = m11 * inv_det
        inv01 = -m01 * inv_det
        inv10 = -m10 * inv_det
        inv11 = m00 * inv_det
        y0[i] = inv00 * b0 + inv01 * b1
        y1[i] = inv10 * b0 + inv11 * b1
        if i < n - 1:
            ci0, ci1 = c0[i], c1[i]
            u00[i] = inv00 * ci0
            u01[i] = inv01 * ci1
            u10[i] = inv10 * ci0
            u11[i] = inv11 * ci1

    x0 = [0.0] * n
    x1 = [0.0] * n
    x0[n - 1] = y0[n - 1]
    x1[n - 1] = y1[n - 1]
    for i in range(n - 2, -1, -1):
        x0[i] = y0[i] - (u00[i] * x0[i + 1] + u01[i] * x1[i + 1])
        x1[i] = y1[i] - (u10[i] * x0[i + 1] + u11[i] * x1[i + 1])
    return x0, x1


def solve_radial_krogh_zeroth_order_fvm(
    *,
    r_cap_m: float,
    r_krogh_m: float,
    c_cap_mM: float,
    d_m2_s: float,
    q0_mM_s: float,
    n_cells: int = 24,
) -> dict[str, object]:
    """Solve 0th-order Krogh cylinder via exact logarithmic-mean cylindrical FVM.

    Reproduces ``reaction_diffusion.analytic_krogh_erlang_cylinder`` to machine
    precision (``< 1e-12 mM``) on every mesh node for any ``n_cells >= 4``.
    """
    cc = _validate_finite_float(c_cap_mM, "c_cap_mM", nonneg=True, max_abs=1e4)
    d_val = _validate_finite_float(d_m2_s, "d_m2_s", positive=True, max_abs=1e-4)
    q0 = _validate_finite_float(q0_mM_s, "q0_mM_s", nonneg=True, max_abs=1e4)
    r_nodes, geom_f, volumes = _build_cylindrical_logmean_mesh(r_cap_m, r_krogh_m, n_cells)
    n_nodes = n_cells + 1
    kf = [d_val * g for g in geom_f]

    lower = [0.0] * n_nodes
    diag = [0.0] * n_nodes
    upper = [0.0] * n_nodes
    rhs = [0.0] * n_nodes
    diag[0] = 1.0
    rhs[0] = cc
    for i in range(1, n_nodes):
        kl = kf[i - 1]
        kr = kf[i] if i < n_cells else 0.0
        lower[i] = -kl
        upper[i] = -kr
        diag[i] = kl + kr
        rhs[i] = -volumes[i] * q0
    c_num = _thomas_scalar(lower, diag, upper, rhs)
    c_ana = rd.analytic_krogh_erlang_cylinder(r_nodes, r_cap_m, r_krogh_m, cc, d_val, q0)
    max_abs_err = max(abs(a - b) for a, b in zip(c_num, c_ana))
    uptake_mol_per_m_s = kf[0] * (c_num[0] - c_num[1]) + volumes[0] * q0
    exact_uptake = q0 * math.pi * (r_krogh_m * r_krogh_m - r_cap_m * r_cap_m)
    uptake_rel_err = abs(uptake_mol_per_m_s - exact_uptake) / max(exact_uptake, 1e-30)
    return {
        "r_m": r_nodes,
        "c_fvm_mM": c_num,
        "c_analytic_module_2a_mM": c_ana,
        "max_abs_error_mM": max_abs_err,
        "uptake_mol_per_m_s": uptake_mol_per_m_s,
        "uptake_rel_error": uptake_rel_err,
    }


def _reaction_rates_and_jac(
    co2: float,
    cglc: float,
    kin: rd.ReactionKinetics,
) -> tuple[float, float, float, float, float, float]:
    co = co2 if co2 > 0.0 else 0.0
    cg = cglc if cglc > 0.0 else 0.0
    d_o = kin.km_o2_mM + co
    d_go = kin.km_glc_ox_mM + cg
    d_p = kin.kp_o2_mM + co
    d_gg = kin.km_glc_gly_mM + cg

    fo = co / d_o
    fgo = cg / d_go
    q_o2 = kin.vmax_o2_mM_s * fo * fgo
    dqo_do = kin.vmax_o2_mM_s * (kin.km_o2_mM / (d_o * d_o)) * fgo
    dqo_dg = kin.vmax_o2_mM_s * fo * (kin.km_glc_ox_mM / (d_go * d_go))

    pasteur = kin.v_gly_aerobic_mM_s + kin.v_gly_pasteur_mM_s * (kin.kp_o2_mM / d_p)
    fgg = cg / d_gg
    q_gly = pasteur * fgg
    dqg_do = -kin.v_gly_pasteur_mM_s * (kin.kp_o2_mM / (d_p * d_p)) * fgg
    dqg_dg = pasteur * (kin.km_glc_gly_mM / (d_gg * d_gg))

    return q_o2, q_gly, dqo_do, dqo_dg, (dqo_do / 6.0) + dqg_do, (dqo_dg / 6.0) + dqg_dg


def solve_radial_krogh_coupled_slice(
    *,
    r_cap_m: float,
    r_krogh_m: float,
    c_lumen_o2_mM: float,
    c_lumen_glc_mM: float,
    c_lumen_lac_mM: float,
    c_lumen_co2_mM: float,
    ph_lumen: float,
    hco3_lumen_mM: float,
    beta_nb_mM_per_pH: float,
    kinetics: rd.ReactionKinetics,
    diffusivities: rd.Diffusivities | None = None,
    k_wall_m_s: float | None = None,
    n_radial: int = 16,
    tol: float = 1e-14,
    init_dc: tuple[list[float], list[float]] | None = None,
) -> dict[str, object]:
    """Solve one radial Krogh slice for coupled (O2, Glc, Lac, CO2, pH) using exact log-mean FVM."""
    kinetics.validate()
    diffs = diffusivities if diffusivities is not None else rd.Diffusivities()
    diffs.validate()
    b_o2 = _validate_finite_float(c_lumen_o2_mM, "c_lumen_o2_mM", nonneg=True, max_abs=1e3)
    b_glc = _validate_finite_float(c_lumen_glc_mM, "c_lumen_glc_mM", nonneg=True, max_abs=1e4)
    b_lac = _validate_finite_float(c_lumen_lac_mM, "c_lumen_lac_mM", nonneg=True, max_abs=1e4)
    b_co2 = _validate_finite_float(c_lumen_co2_mM, "c_lumen_co2_mM", positive=True, max_abs=1e4)
    kw = None if k_wall_m_s is None else _validate_finite_float(k_wall_m_s, "k_wall_m_s", positive=True, max_abs=10.0)

    r_nodes, geom_f, volumes = _build_cylindrical_logmean_mesh(r_cap_m, r_krogh_m, n_radial)
    n_nodes = n_radial + 1
    is_dirichlet = kw is None
    wall_g = 0.0 if kw is None else (2.0 * math.pi * r_cap_m * kw)

    k_o2 = [diffs.d_o2_m2_s * g for g in geom_f]
    k_glc = [diffs.d_glc_m2_s * g for g in geom_f]
    k_lac = [diffs.d_lac_m2_s * g for g in geom_f]
    k_co2 = [diffs.d_co2_m2_s * g for g in geom_f]

    if init_dc is not None and len(init_dc[0]) == n_nodes:
        dc_o2 = [max(-b_o2, min(0.0, v)) for v in init_dc[0]]
        dc_glc = [max(-b_glc, min(0.0, v)) for v in init_dc[1]]
        if is_dirichlet:
            dc_o2[0] = 0.0
            dc_glc[0] = 0.0
    else:
        dc_o2 = [0.0] * n_nodes
        dc_glc = [0.0] * n_nodes

    scale_o2 = max(b_o2, 1e-3)
    scale_glc = max(b_glc, 1e-3)
    a0 = [0.0] * n_nodes
    a1 = [0.0] * n_nodes
    c0 = [0.0] * n_nodes
    c1 = [0.0] * n_nodes
    for i in range(n_nodes):
        if is_dirichlet and i == 0:
            continue
        if i > 0:
            a0[i] = -k_o2[i - 1]
            a1[i] = -k_glc[i - 1]
        if i < n_radial:
            c0[i] = -k_o2[i]
            c1[i] = -k_glc[i]

    def _eval(do_v: list[float], dg_v: list[float]):
        ro = [0.0] * n_nodes
        rg = [0.0] * n_nodes
        j00 = [0.0] * n_nodes
        j01 = [0.0] * n_nodes
        j10 = [0.0] * n_nodes
        j11 = [0.0] * n_nodes
        max_sc = 0.0
        for i in range(n_nodes):
            if is_dirichlet and i == 0:
                ro[0] = do_v[0]
                rg[0] = dg_v[0]
                j00[0] = 1.0
                j11[0] = 1.0
                max_sc = max(max_sc, abs(ro[0]) / scale_o2, abs(rg[0]) / scale_glc)
                continue
            kl_o = k_o2[i - 1] if i > 0 else 0.0
            kr_o = k_o2[i] if i < n_radial else 0.0
            kl_g = k_glc[i - 1] if i > 0 else 0.0
            kr_g = k_glc[i] if i < n_radial else 0.0
            bw = wall_g if (not is_dirichlet and i == 0) else 0.0
            so = kl_o + kr_o + bw
            sg = kl_g + kr_g + bw
            diff_o = so * do_v[i] - (kl_o * do_v[i - 1] if i > 0 else 0.0) - (kr_o * do_v[i + 1] if i < n_radial else 0.0)
            diff_g = sg * dg_v[i] - (kl_g * dg_v[i - 1] if i > 0 else 0.0) - (kr_g * dg_v[i + 1] if i < n_radial else 0.0)
            co = max(0.0, b_o2 + do_v[i])
            cg = max(0.0, b_glc + dg_v[i])
            qo, qg, dqo_do, dqo_dg, dng_do, dng_dg = _reaction_rates_and_jac(co, cg, kinetics)
            ng = (qo / 6.0) + qg
            vi = volumes[i]
            ro[i] = diff_o + vi * qo
            rg[i] = diff_g + vi * ng
            j00[i] = so + vi * dqo_do
            j01[i] = vi * dqo_dg
            j10[i] = vi * dng_do
            j11[i] = sg + vi * dng_dg
            fso = max(1e-30, vi * qo, so * max(abs(do_v[i]), 1e-12 * scale_o2))
            fsg = max(1e-30, vi * ng, sg * max(abs(dg_v[i]), 1e-12 * scale_glc))
            max_sc = max(max_sc, abs(ro[i]) / fso, abs(rg[i]) / fsg)
        return ro, rg, j00, j01, j10, j11, max_sc

    ro, rg, j00, j01, j10, j11, res_norm = _eval(dc_o2, dc_glc)
    converged = res_norm <= tol
    dtau = 1.0
    newton_mode = True
    for _ in range(120):
        if converged:
            break
        d00, d01, d10, d11 = list(j00), list(j01), list(j10), list(j11)
        if not newton_mode:
            inv_dt = 1.0 / dtau
            for i in range(n_nodes):
                if is_dirichlet and i == 0:
                    continue
                m_i = volumes[i] * inv_dt
                d00[i] += m_i
                d11[i] += m_i
        step_o, step_g = _block2_thomas(a0, a1, d00, d01, d10, d11, c0, c1, [-v for v in ro], [-v for v in rg])
        alpha = 1.0
        for i in range(n_nodes):
            if is_dirichlet and i == 0:
                continue
            co = max(0.0, b_o2 + dc_o2[i])
            cg = max(0.0, b_glc + dc_glc[i])
            if step_o[i] < 0.0 and co > 0.0:
                alpha = min(alpha, -0.99 * co / step_o[i])
            if step_g[i] < 0.0 and cg > 0.0:
                alpha = min(alpha, -0.99 * cg / step_g[i])
        alpha = max(1e-6, min(1.0, alpha))

        accepted = False
        trial = alpha
        for _ in range(12):
            c_do = [
                0.0 if (is_dirichlet and i == 0) else max(-b_o2, dc_o2[i] + trial * step_o[i])
                for i in range(n_nodes)
            ]
            c_dg = [
                0.0 if (is_dirichlet and i == 0) else max(-b_glc, dc_glc[i] + trial * step_g[i])
                for i in range(n_nodes)
            ]
            nro, nrg, nj00, nj01, nj10, nj11, nres = _eval(c_do, c_dg)
            if nres <= (1.0 - 1e-4 * trial) * res_norm or nres <= tol or (not newton_mode and nres <= 1.05 * res_norm):
                dc_o2, dc_glc = c_do, c_dg
                ro, rg, j00, j01, j10, j11, res_norm = nro, nrg, nj00, nj01, nj10, nj11, nres
                accepted = True
                if res_norm <= tol:
                    converged = True
                elif not newton_mode:
                    dtau = min(1e9, dtau * 2.5)
                    if res_norm < 1e-4:
                        newton_mode = True
                break
            trial *= 0.5
        if not accepted:
            newton_mode = False
            dtau = max(1e-6, 0.25 * dtau)

    if not converged and res_norm > max(1e-9, 1000.0 * tol):
        raise InputError(f"Coupled radial Krogh slice failed to converge (scaled residual={res_norm:.3e})")

    c_o2 = [max(0.0, b_o2 + v) for v in dc_o2]
    c_glc = [max(0.0, b_glc + v) for v in dc_glc]
    q_o2_vec: list[float] = []
    q_gly_vec: list[float] = []
    r_lac_vec: list[float] = []
    r_co2_vec: list[float] = []
    for i in range(n_nodes):
        qo, qg, _, _, _, _ = _reaction_rates_and_jac(c_o2[i], c_glc[i], kinetics)
        q_o2_vec.append(qo)
        q_gly_vec.append(qg)
        rl = 2.0 * qg
        r_lac_vec.append(rl)
        r_co2_vec.append(kinetics.rq_ox * qo + kinetics.beta_buf * rl)

    def _solve_linear_prod(kf: list[float], src: list[float]) -> list[float]:
        lo = [0.0] * n_nodes
        di = [0.0] * n_nodes
        up = [0.0] * n_nodes
        rh = [0.0] * n_nodes
        for i in range(n_nodes):
            if is_dirichlet and i == 0:
                di[0] = 1.0
                rh[0] = 0.0
                continue
            kl = kf[i - 1] if i > 0 else 0.0
            kr = kf[i] if i < n_radial else 0.0
            bw = wall_g if (not is_dirichlet and i == 0) else 0.0
            lo[i] = -kl
            up[i] = -kr
            di[i] = kl + kr + bw
            rh[i] = volumes[i] * src[i]
        return _thomas_scalar(lo, di, up, rh)

    dc_lac = _solve_linear_prod(k_lac, r_lac_vec)
    dc_co2 = _solve_linear_prod(k_co2, r_co2_vec)
    c_lac = [b_lac + v for v in dc_lac]
    c_co2 = [b_co2 + v for v in dc_co2]

    # Exact total radial capillary-wall uptake/export fluxes per unit axial length [mol / (m * s)]
    # Positive = leaving capillary into tissue; negative = entering capillary from tissue.
    if is_dirichlet:
        phi_o2_in = k_o2[0] * (dc_o2[0] - dc_o2[1]) + volumes[0] * q_o2_vec[0]
        phi_glc_in = k_glc[0] * (dc_glc[0] - dc_glc[1]) + volumes[0] * (q_o2_vec[0] / 6.0 + q_gly_vec[0])
        phi_lac_out = k_lac[0] * (dc_lac[1] - dc_lac[0]) + volumes[0] * r_lac_vec[0]
        phi_co2_out = k_co2[0] * (dc_co2[1] - dc_co2[0]) + volumes[0] * r_co2_vec[0]
    else:
        phi_o2_in = wall_g * (-dc_o2[0])
        phi_glc_in = wall_g * (-dc_glc[0])
        phi_lac_out = wall_g * dc_lac[0]
        phi_co2_out = wall_g * dc_co2[0]

    # Davenport tissue pH profile
    ph_profile: list[float] = []
    for i in range(n_nodes):
        ph_i, _ = rd.solve_davenport_ph(
            c_co2[i],
            dc_lac[i],
            hco3_bath_mM=hco3_lumen_mM,
            ph_bath=ph_lumen,
            beta_nb_mM_per_pH=beta_nb_mM_per_pH,
            pk1_prime=PK1_PRIME_37C,
        )
        ph_profile.append(ph_i)

    c_in_atoms = 6.0 * phi_glc_in
    c_out_atoms = 3.0 * phi_lac_out + (phi_co2_out - kinetics.beta_buf * phi_lac_out) / kinetics.rq_ox
    c_rel = abs(c_in_atoms - c_out_atoms) / max(1e-30, abs(c_in_atoms), abs(c_out_atoms))

    return {
        "r_m": r_nodes,
        "volumes_m2": volumes,
        "dc_o2_mM": dc_o2,
        "dc_glc_mM": dc_glc,
        "c_o2_mM": c_o2,
        "c_glc_mM": c_glc,
        "c_lac_mM": c_lac,
        "c_co2_mM": c_co2,
        "ph": ph_profile,
        "min_o2_mM": min(c_o2),
        "min_glc_mM": min(c_glc),
        "max_lac_mM": max(c_lac),
        "min_ph": min(ph_profile),
        "phi_o2_in_mol_per_m_s": phi_o2_in,
        "phi_glc_in_mol_per_m_s": phi_glc_in,
        "phi_lac_out_mol_per_m_s": phi_lac_out,
        "phi_co2_out_mol_per_m_s": phi_co2_out,
        "radial_carbon_rel_residual": c_rel,
        "scaled_residual": res_norm,
    }


# ---------------------------------------------------------------------------
# 3. Renkin-Crone linear axial RK4 & coupled axial-radial Krogh marching
# ---------------------------------------------------------------------------


def solve_renkin_crone_linear_axial(
    *,
    r_cap_m: float,
    length_m: float,
    flow_m3_s: float,
    k_wall_m_s: float,
    c_inlet_mM: float,
    c_sink_mM: float = 0.0,
    n_axial: int = 32,
) -> dict[str, float]:
    """RK4 axial marching for linear capillary-wall extraction vs exact Renkin-Crone law.

    Solves ``Q * dc/dz = -k_wall * (2*pi*r_cap) * (c - c_sink)`` on ``z in [0, L]``.
    Exact solution: ``c(L) = c_sink + (c_in - c_sink) * exp(-PS / Q)`` with
    extraction fraction ``E = 1 - exp(-PS / Q)``.
    """
    rc = _validate_finite_float(r_cap_m, "r_cap_m", positive=True, max_abs=0.1)
    length = _validate_finite_float(length_m, "length_m", positive=True, max_abs=1.0)
    q = _validate_finite_float(flow_m3_s, "flow_m3_s", positive=True, max_abs=1.0)
    kw = _validate_finite_float(k_wall_m_s, "k_wall_m_s", positive=True, max_abs=10.0)
    c_in = _validate_finite_float(c_inlet_mM, "c_inlet_mM", nonneg=True, max_abs=1e4)
    c_sk = _validate_finite_float(c_sink_mM, "c_sink_mM", nonneg=True, max_abs=1e4)
    if isinstance(n_axial, bool) or not isinstance(n_axial, int) or n_axial < 2 or n_axial > 50_000:
        raise InputError(f"n_axial must be integer in [2, 50000], got {n_axial!r}")

    ps_per_m = 2.0 * math.pi * rc * kw
    ps_total = ps_per_m * length
    da_axial = ps_total / q
    rate = ps_per_m / q
    dz = length / n_axial

    c = c_in
    for _ in range(n_axial):
        k1 = -rate * (c - c_sk)
        k2 = -rate * ((c + 0.5 * dz * k1) - c_sk)
        k3 = -rate * ((c + 0.5 * dz * k2) - c_sk)
        k4 = -rate * ((c + dz * k3) - c_sk)
        c += (dz / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)

    extraction_exact = -math.expm1(-da_axial)
    c_out_exact = c_sk + (c_in - c_sk) * math.exp(-da_axial)
    denom = abs(c_in - c_sk)
    extraction_num = ((c_in - c) / denom) if denom > 0.0 else 0.0
    return {
        "n_axial": n_axial,
        "ps_m3_per_s": ps_total,
        "da_axial_ps_over_q": da_axial,
        "c_out_rk4_mM": c,
        "c_out_exact_mM": c_out_exact,
        "extraction_rk4": extraction_num,
        "extraction_exact": extraction_exact,
        "abs_error_mM": abs(c - c_out_exact),
        "extraction_abs_error": abs(extraction_num - extraction_exact),
    }


def solve_axial_radial_krogh(
    *,
    r_cap_m: float,
    r_krogh_m: float,
    length_m: float,
    flow_m3_s: float,
    carrier: EmbryonicCarrierProfile,
    inlet_po2_mmHg: float,
    inlet_pco2_mmHg: float,
    inlet_glc_mM: float,
    inlet_lac_mM: float,
    kinetics: rd.ReactionKinetics,
    diffusivities: rd.Diffusivities | None = None,
    k_wall_m_s: float | None = None,
    n_axial: int = 16,
    n_radial: int = 16,
    hypoxia_threshold_mM: float = rd.DEFAULT_O2_HYPOXIA_THRESHOLD_MM,
    acidosis_ph_threshold: float = rd.DEFAULT_PH_ACIDOSIS_THRESHOLD,
) -> dict[str, object]:
    """Solve coupled 1D axial convective + radial diffusive Krogh cylinder via RK4.

    Marches conserved luminal molar total contents
    ``(C_O2_tot, c_Glc, c_Lac, C_CO2_tot)`` along ``z in [0, L]`` coupled to
    exact log-mean cylindrical radial FVM tissue slices. Accumulates integrated
    tissue uptake/export fluxes using the identical RK4 stage weights so that
    both per-species blood-to-tissue mass conservation and global steady-state
    carbon conservation close to ``< 1e-12``.
    """
    rc = _validate_finite_float(r_cap_m, "r_cap_m", positive=True, max_abs=0.1)
    rk = _validate_finite_float(r_krogh_m, "r_krogh_m", positive=True, max_abs=0.1)
    if rk <= rc:
        raise InputError(f"r_krogh_m ({rk}) must exceed r_cap_m ({rc})")
    length = _validate_finite_float(length_m, "length_m", positive=True, max_abs=1.0)
    q = _validate_finite_float(flow_m3_s, "flow_m3_s", positive=True, max_abs=1.0)
    if not isinstance(carrier, EmbryonicCarrierProfile):
        raise InputError(f"carrier must be EmbryonicCarrierProfile, got {type(carrier).__name__}")
    po2_in = _validate_finite_float(inlet_po2_mmHg, "inlet_po2_mmHg", nonneg=True, max_abs=1000.0)
    pco2_in = _validate_finite_float(inlet_pco2_mmHg, "inlet_pco2_mmHg", positive=True, max_abs=300.0)
    glc_in = _validate_finite_float(inlet_glc_mM, "inlet_glc_mM", nonneg=True, max_abs=500.0)
    lac_in = _validate_finite_float(inlet_lac_mM, "inlet_lac_mM", nonneg=True, max_abs=500.0)
    kinetics.validate()
    diffs = diffusivities if diffusivities is not None else rd.Diffusivities()
    diffs.validate()
    if isinstance(n_axial, bool) or not isinstance(n_axial, int) or n_axial < 2 or n_axial > 2000:
        raise InputError(f"n_axial must be integer in [2, 2000], got {n_axial!r}")

    c_o2_dis_in = ALPHA_O2_MM_PER_MMHG * po2_in
    c_co2_dis_in = ALPHA_CO2_MM_PER_MMHG * pco2_in

    # Self-consistent arterial inlet equilibrium (fixed-point Bohr + Haldane)
    so2_in = 0.65
    ph_in = carrier.ph_ref
    hco3_in = carrier.hco3_ref_mM if carrier.bicarbonate_carrier else 0.0
    c_o2_tot_in = c_o2_dis_in
    c_co2_tot_in = c_co2_dis_in
    for _ in range(15):
        c_co2_tot_in, ph_in, hco3_in, _ = carrier_co2_content_mM(
            c_co2_dis_in, carrier, so2_fraction=so2_in, delta_lac_mM=0.0
        )
        c_o2_tot_in, so2_new, _ = carrier_o2_content_mM(
            c_o2_dis_in, carrier, ph=ph_in, pco2_mmHg=pco2_in
        )
        if abs(so2_new - so2_in) <= 1e-13:
            so2_in = so2_new
            break
        so2_in = so2_new

    area_tissue = math.pi * (rk * rk - rc * rc)
    area_lumen = math.pi * rc * rc
    u_mean = q / area_lumen
    peclet_axial = (u_mean * length) / diffs.d_o2_m2_s
    graetz_o2 = ((2.0 * rc) / length) * ((u_mean * 2.0 * rc) / diffs.d_o2_m2_s)
    max_o2_demand_mol_s = kinetics.vmax_o2_mM_s * area_tissue * length
    convective_o2_supply_mol_s = q * c_o2_tot_in
    da_met_o2 = max_o2_demand_mol_s / max(convective_o2_supply_mol_s, 1e-30)

    if da_met_o2 < 0.30:
        regime = "diffusion_limited"
    elif da_met_o2 < 0.90:
        regime = "mixed_perfusion_diffusion"
    else:
        regime = "flow_limited_axial_depletion"

    # Automatic axial refinement if a single dz step could overshoot zero O2/Glc
    est_o2_steps = math.ceil(3.0 * da_met_o2) if da_met_o2 > 0.5 else 1
    eff_axial = max(n_axial, min(400, est_o2_steps * 4))
    dz = length / eff_axial

    warm_cache: dict[str, tuple[list[float], list[float]] | None] = {"dc": None}
    last_so2 = [so2_in]

    def _slice_rhs(dy_state: tuple[float, float, float, float]) -> tuple[tuple[float, float, float, float], dict[str, object]]:
        co2_tot = c_o2_tot_in + dy_state[0]
        cglc = glc_in + dy_state[1]
        clac = lac_in + dy_state[2]
        cco2_tot = c_co2_tot_in + dy_state[3]
        dlac = dy_state[2]
        inv = invert_carrier_o2_co2(
            max(0.0, co2_tot),
            max(1e-9, cco2_tot),
            carrier,
            delta_lac_mM=dlac,
            init_so2=last_so2[0],
        )
        last_so2[0] = inv["so2_fraction"]
        hco3_eff = inv["hco3_mM"] if carrier.bicarbonate_carrier else carrier.hco3_ref_mM
        sl = solve_radial_krogh_coupled_slice(
            r_cap_m=rc,
            r_krogh_m=rk,
            c_lumen_o2_mM=inv["c_o2_mM"],
            c_lumen_glc_mM=max(0.0, cglc),
            c_lumen_lac_mM=clac,
            c_lumen_co2_mM=max(1e-9, inv["c_co2_mM"]),
            ph_lumen=inv["ph"],
            hco3_lumen_mM=max(1e-6, hco3_eff),
            beta_nb_mM_per_pH=carrier.buffer_beta_mM_per_pH,
            kinetics=kinetics,
            diffusivities=diffs,
            k_wall_m_s=k_wall_m_s,
            n_radial=n_radial,
            init_dc=warm_cache["dc"],
        )
        warm_cache["dc"] = (sl["dc_o2_mM"], sl["dc_glc_mM"])  # type: ignore[assignment]
        phi_o2 = float(sl["phi_o2_in_mol_per_m_s"])
        phi_glc = float(sl["phi_glc_in_mol_per_m_s"])
        phi_lac = float(sl["phi_lac_out_mol_per_m_s"])
        phi_co2 = float(sl["phi_co2_out_mol_per_m_s"])
        # Luminal y[3] tracks total inorganic carbon (CO2_dis + HCO3- + Haldane),
        # and invert_carrier_o2_co2 already titrates luminal HCO3- against delta_lac_mM.
        # Subtract equimolar tissue bicarbonate titration (beta_buf * phi_lac) from dissolved
        # tissue CO2 export so closed-capillary total inorganic carbon is never double-counted
        # while local radial tissue slices retain r_co2 = rq_ox * q_o2 + beta_buf * r_lac.
        phi_co2_net_inorg = phi_co2 - kinetics.beta_buf * phi_lac
        # Return flux vector (-phi_o2, -phi_glc, +phi_lac, +phi_co2_net_inorg) in mol/(m*s)
        return (-phi_o2, -phi_glc, phi_lac, phi_co2_net_inorg), sl

    # Integrate perturbation dy = C(z) - C(0) from (0, 0, 0, 0) to eliminate
    # catastrophic floating-point cancellation in global mass & carbon balances.
    dy = (0.0, 0.0, 0.0, 0.0)
    # Integrated tissue fluxes [mol/s]: (o2_in, glc_in, lac_out, co2_out)
    phi_tot = [0.0, 0.0, 0.0, 0.0]

    # Sample axial stations for tissue hypoxia / acidosis volume fractions
    hypoxic_vol = 0.0
    acidotic_vol = 0.0
    total_vol = 0.0
    min_o2_tissue = float("inf")
    min_glc_tissue = float("inf")
    max_lac_tissue = 0.0
    min_ph_tissue = 14.0
    inlet_slice: dict[str, object] | None = None

    def _accumulate_diagnostics(sl: dict[str, object], dz_seg: float) -> None:
        nonlocal hypoxic_vol, acidotic_vol, total_vol
        nonlocal min_o2_tissue, min_glc_tissue, max_lac_tissue, min_ph_tissue
        vols: list[float] = sl["volumes_m2"]  # type: ignore[assignment]
        co2_v: list[float] = sl["c_o2_mM"]  # type: ignore[assignment]
        ph_v: list[float] = sl["ph"]  # type: ignore[assignment]
        min_o2_tissue = min(min_o2_tissue, float(sl["min_o2_mM"]))
        min_glc_tissue = min(min_glc_tissue, float(sl["min_glc_mM"]))
        max_lac_tissue = max(max_lac_tissue, float(sl["max_lac_mM"]))
        min_ph_tissue = min(min_ph_tissue, float(sl["min_ph"]))
        for vi, co_i, ph_i in zip(vols, co2_v, ph_v):
            dv = vi * dz_seg
            total_vol += dv
            if co_i < hypoxia_threshold_mM:
                hypoxic_vol += dv
            if ph_i < acidosis_ph_threshold:
                acidotic_vol += dv

    def _advance_substep(dy_state: tuple[float, float, float, float], h_step: float, depth: int = 0) -> tuple[float, float, float, float]:
        nonlocal inlet_slice
        f1, sl1 = _slice_rhs(dy_state)
        if inlet_slice is None:
            inlet_slice = sl1
        dy2 = tuple(dy_state[i] + 0.5 * (h_step / q) * f1[i] for i in range(4))
        if (c_o2_tot_in + dy2[0] < -1e-12 or glc_in + dy2[1] < -1e-12) and depth < 6:
            mid = _advance_substep(dy_state, 0.5 * h_step, depth + 1)
            return _advance_substep(mid, 0.5 * h_step, depth + 1)
        f2, sl2 = _slice_rhs((max(-c_o2_tot_in, dy2[0]), max(-glc_in, dy2[1]), dy2[2], dy2[3]))
        dy3 = tuple(dy_state[i] + 0.5 * (h_step / q) * f2[i] for i in range(4))
        if (c_o2_tot_in + dy3[0] < -1e-12 or glc_in + dy3[1] < -1e-12) and depth < 6:
            mid = _advance_substep(dy_state, 0.5 * h_step, depth + 1)
            return _advance_substep(mid, 0.5 * h_step, depth + 1)
        f3, _ = _slice_rhs((max(-c_o2_tot_in, dy3[0]), max(-glc_in, dy3[1]), dy3[2], dy3[3]))
        dy4 = tuple(dy_state[i] + (h_step / q) * f3[i] for i in range(4))
        if (c_o2_tot_in + dy4[0] < -1e-12 or glc_in + dy4[1] < -1e-12) and depth < 6:
            mid = _advance_substep(dy_state, 0.5 * h_step, depth + 1)
            return _advance_substep(mid, 0.5 * h_step, depth + 1)
        f4, _ = _slice_rhs((max(-c_o2_tot_in, dy4[0]), max(-glc_in, dy4[1]), dy4[2], dy4[3]))

        # Exact RK4 increment & identical RK4 flux quadrature
        dy_flux = tuple((h_step / 6.0) * (f1[i] + 2.0 * f2[i] + 2.0 * f3[i] + f4[i]) for i in range(4))
        dy_next = tuple(dy_state[i] + dy_flux[i] / q for i in range(4))
        if (c_o2_tot_in + dy_next[0] < -1e-12 or glc_in + dy_next[1] < -1e-12) and depth < 6:
            mid = _advance_substep(dy_state, 0.5 * h_step, depth + 1)
            return _advance_substep(mid, 0.5 * h_step, depth + 1)

        phi_tot[0] += -dy_flux[0]  # o2_in
        phi_tot[1] += -dy_flux[1]  # glc_in
        phi_tot[2] += dy_flux[2]   # lac_out
        phi_tot[3] += dy_flux[3]   # co2_out
        _accumulate_diagnostics(sl2, h_step)
        return (
            -c_o2_tot_in if c_o2_tot_in + dy_next[0] < 0.0 else dy_next[0],
            -glc_in if glc_in + dy_next[1] < 0.0 else dy_next[1],
            dy_next[2],
            dy_next[3],
        )

    for _ in range(eff_axial):
        dy = _advance_substep(dy, dz, 0)

    y = (
        max(0.0, c_o2_tot_in + dy[0]),
        max(0.0, glc_in + dy[1]),
        lac_in + dy[2],
        c_co2_tot_in + dy[3],
    )
    # Venous outlet state & slice
    ven_inv = invert_carrier_o2_co2(
        y[0], max(1e-9, y[3]), carrier, delta_lac_mM=dy[2], init_so2=last_so2[0]
    )
    hco3_ven = ven_inv["hco3_mM"] if carrier.bicarbonate_carrier else carrier.hco3_ref_mM
    ven_slice = solve_radial_krogh_coupled_slice(
        r_cap_m=rc,
        r_krogh_m=rk,
        c_lumen_o2_mM=ven_inv["c_o2_mM"],
        c_lumen_glc_mM=y[1],
        c_lumen_lac_mM=y[2],
        c_lumen_co2_mM=max(1e-9, ven_inv["c_co2_mM"]),
        ph_lumen=ven_inv["ph"],
        hco3_lumen_mM=max(1e-6, hco3_ven),
        beta_nb_mM_per_pH=carrier.buffer_beta_mM_per_pH,
        kinetics=kinetics,
        diffusivities=diffs,
        k_wall_m_s=k_wall_m_s,
        n_radial=n_radial,
        init_dc=warm_cache["dc"],
    )
    min_o2_tissue = min(min_o2_tissue, float(ven_slice["min_o2_mM"]))
    min_glc_tissue = min(min_glc_tissue, float(ven_slice["min_glc_mM"]))
    max_lac_tissue = max(max_lac_tissue, float(ven_slice["max_lac_mM"]))
    min_ph_tissue = min(min_ph_tissue, float(ven_slice["min_ph"]))

    # Exact perturbation-form blood-vs-tissue species conservation residuals
    blood_o2_loss = -q * dy[0]
    blood_glc_loss = -q * dy[1]
    blood_lac_gain = q * dy[2]
    blood_co2_gain = q * dy[3]

    def _rel_diff(a: float, b: float) -> float:
        return abs(a - b) / max(1e-30, abs(a), abs(b))

    max_species_rel_err = max(
        _rel_diff(blood_o2_loss, phi_tot[0]),
        _rel_diff(blood_glc_loss, phi_tot[1]),
        _rel_diff(blood_lac_gain, phi_tot[2]),
        _rel_diff(blood_co2_gain, phi_tot[3]),
    )

    # True unadjusted closed-capillary global carbon conservation across arterial-to-venous balance:
    # 6 * (Glc lost from blood) == 3 * (Lac gained by blood) + (net inorganic C gained by blood) / RQ_ox
    c_in_global = 6.0 * blood_glc_loss
    c_out_global = 3.0 * blood_lac_gain + blood_co2_gain / kinetics.rq_ox
    global_carbon_rel_err = _rel_diff(c_in_global, c_out_global)

    o2_extraction = (c_o2_tot_in - y[0]) / max(c_o2_tot_in, 1e-30)
    return {
        "carrier_profile_id": carrier.profile_id,
        "species": carrier.species,
        "r_cap_um": rc * 1e6,
        "r_krogh_um": rk * 1e6,
        "length_um": length * 1e6,
        "flow_m3_per_s": q,
        "flow_nL_per_min": q * 60.0 * 1e12,
        "flow_uL_per_min": q * 60.0 * 1e9,
        "mean_velocity_mm_per_s": u_mean * 1e3,
        "peclet_axial_o2": peclet_axial,
        "graetz_o2": graetz_o2,
        "damkohler_metabolic_o2": da_met_o2,
        "transport_regime": regime,
        "n_axial_effective": eff_axial,
        "inlet_po2_mmHg": po2_in,
        "inlet_so2_fraction": so2_in,
        "inlet_ph": ph_in,
        "inlet_c_o2_total_mM": c_o2_tot_in,
        "venous_po2_mmHg": ven_inv["po2_mmHg"],
        "venous_so2_fraction": ven_inv["so2_fraction"],
        "venous_pco2_mmHg": ven_inv["pco2_mmHg"],
        "venous_ph": ven_inv["ph"],
        "venous_glc_mM": y[1],
        "venous_lac_mM": y[2],
        "o2_extraction_fraction": o2_extraction,
        "o2_uptake_mol_per_s": phi_tot[0],
        "min_tissue_o2_mM": min_o2_tissue,
        "min_tissue_glc_mM": min_glc_tissue,
        "max_tissue_lac_mM": max_lac_tissue,
        "min_tissue_ph": min_ph_tissue,
        "hypoxic_volume_fraction": hypoxic_vol / max(total_vol, 1e-30),
        "acidotic_volume_fraction": acidotic_vol / max(total_vol, 1e-30),
        "max_species_mass_balance_rel_residual": max_species_rel_err,
        "global_carbon_rel_residual": global_carbon_rel_err,
        "inlet_slice_min_o2_mM": float(inlet_slice["min_o2_mM"]) if inlet_slice is not None else min_o2_tissue,
        "venous_slice_min_o2_mM": float(ven_slice["min_o2_mM"]),
        "venous_slice_min_ph": float(ven_slice["min_ph"]),
    }


# ---------------------------------------------------------------------------
# 4. Murray-Law Hierarchical Microvascular Hydraulics & Endothelial Shear
# ---------------------------------------------------------------------------


def murray_power_W(
    radius_m: float,
    flow_m3_s: float,
    length_m: float,
    viscosity_Pa_s: float,
    alpha_met_W_per_m3: float,
) -> dict[str, float]:
    """Evaluate total Murray hydraulic + metabolic power cost and exact derivatives wrt ``r``."""
    r = _validate_finite_float(radius_m, "radius_m", positive=True, max_abs=0.1)
    q = _validate_finite_float(flow_m3_s, "flow_m3_s", positive=True, max_abs=1.0)
    length = _validate_finite_float(length_m, "length_m", positive=True, max_abs=10.0)
    mu = _validate_finite_float(viscosity_Pa_s, "viscosity_Pa_s", positive=True, max_abs=1.0)
    alpha_m = _validate_finite_float(alpha_met_W_per_m3, "alpha_met_W_per_m3", positive=True, max_abs=1e9)

    p_visc = (8.0 * mu * length * q * q) / (math.pi * (r ** 4))
    p_met = alpha_m * math.pi * length * r * r
    p_tot = p_visc + p_met
    dp_dr = (-32.0 * mu * length * q * q) / (math.pi * (r ** 5)) + 2.0 * alpha_m * math.pi * length * r
    d2p_dr2 = (160.0 * mu * length * q * q) / (math.pi * (r ** 6)) + 2.0 * alpha_m * math.pi * length
    tau_w = (4.0 * mu * q) / (math.pi * (r ** 3))
    return {
        "p_viscous_W": p_visc,
        "p_metabolic_W": p_met,
        "p_total_W": p_tot,
        "dp_dr_W_per_m": dp_dr,
        "d2p_dr2_W_per_m2": d2p_dr2,
        "wall_shear_Pa": tau_w,
    }


def murray_optimal_radius_m(
    flow_m3_s: float,
    viscosity_Pa_s: float,
    alpha_met_W_per_m3: float,
) -> float:
    """Exact Murray energy-minimizing vessel radius ``r* = (16*mu*Q^2 / (pi^2 * alpha_m))^(1/6)``."""
    q = _validate_finite_float(flow_m3_s, "flow_m3_s", positive=True, max_abs=1.0)
    mu = _validate_finite_float(viscosity_Pa_s, "viscosity_Pa_s", positive=True, max_abs=1.0)
    alpha_m = _validate_finite_float(alpha_met_W_per_m3, "alpha_met_W_per_m3", positive=True, max_abs=1e9)
    return ((16.0 * mu * q * q) / (math.pi * math.pi * alpha_m)) ** (1.0 / 6.0)


def classify_endothelial_shear(wall_shear_Pa: float) -> str:
    """Classify laminar wall shear against the ``[0.10, 1.50] Pa`` endothelial window."""
    tau = _validate_finite_float(wall_shear_Pa, "wall_shear_Pa", nonneg=True, max_abs=1e6)
    if tau < SHEAR_WINDOW_MIN_PA:
        return "under_sheared_regression_or_stasis"
    if tau <= SHEAR_WINDOW_MAX_PA:
        return "within_endothelial_remodeling_window"
    return "over_sheared_endothelial_injury"


def evaluate_murray_tree(
    *,
    root_radius_m: float,
    n_generations: int,
    branching_factor: int = 2,
    murray_exponent: float = 3.0,
    length_over_radius: float = 20.0,
    viscosity_Pa_s: float = 2.8e-3,
    driving_pressure_mmHg: float | None = None,
    root_flow_m3_s: float | None = None,
) -> dict[str, object]:
    """Evaluate a hierarchical microvascular tree under Murray (``m = 3``) or perturbed scaling.

    Exactly one of ``driving_pressure_mmHg`` or ``root_flow_m3_s`` must be supplied.
    Reports total hydraulic resistance, Erlich-comparable geometric resistance
    ``R / mu [mm^-3]``, per-generation wall shear, shear-window compliance,
    and priming volume.
    """
    r0 = _validate_finite_float(root_radius_m, "root_radius_m", positive=True, max_abs=0.05)
    if isinstance(n_generations, bool) or not isinstance(n_generations, int) or n_generations < 1 or n_generations > 25:
        raise InputError(f"n_generations must be integer in [1, 25], got {n_generations!r}")
    if isinstance(branching_factor, bool) or not isinstance(branching_factor, int) or branching_factor < 2 or branching_factor > 8:
        raise InputError(f"branching_factor must be integer in [2, 8], got {branching_factor!r}")
    m_exp = _validate_finite_float(murray_exponent, "murray_exponent", positive=True, max_abs=10.0)
    l_over_r = _validate_finite_float(length_over_radius, "length_over_radius", positive=True, max_abs=500.0)
    mu = _validate_finite_float(viscosity_Pa_s, "viscosity_Pa_s", positive=True, max_abs=1.0)
    if (driving_pressure_mmHg is None) == (root_flow_m3_s is None):
        raise InputError("Provide exactly one of driving_pressure_mmHg or root_flow_m3_s")

    generations: list[dict[str, float | int | str]] = []
    r_tot_Pa_s_m3 = 0.0
    vol_tot_m3 = 0.0
    for g in range(n_generations):
        n_vessels = branching_factor ** g
        r_g = r0 * (branching_factor ** (-g / m_exp))
        l_g = l_over_r * r_g
        r_seg = (8.0 * mu * l_g) / (math.pi * (r_g ** 4))
        r_gen = r_seg / n_vessels
        r_tot_Pa_s_m3 += r_gen
        vol_tot_m3 += n_vessels * math.pi * r_g * r_g * l_g
        generations.append({
            "generation": g,
            "n_vessels": n_vessels,
            "radius_um": r_g * 1e6,
            "length_um": l_g * 1e6,
            "resistance_Pa_s_per_m3": r_gen,
        })

    if driving_pressure_mmHg is not None:
        dp_mmHg = _validate_finite_float(driving_pressure_mmHg, "driving_pressure_mmHg", positive=True, max_abs=500.0)
        q_root = (dp_mmHg * PA_PER_MMHG) / r_tot_Pa_s_m3
    else:
        q_root = _validate_finite_float(root_flow_m3_s, "root_flow_m3_s", positive=True, max_abs=1.0)
        dp_mmHg = (q_root * r_tot_Pa_s_m3) / PA_PER_MMHG

    shears: list[float] = []
    for row in generations:
        n_v = int(row["n_vessels"])
        r_g = float(row["radius_um"]) * 1e-6
        q_v = q_root / n_v
        tau_g = (4.0 * mu * q_v) / (math.pi * (r_g ** 3))
        dp_g = (q_root * float(row["resistance_Pa_s_per_m3"])) / PA_PER_MMHG
        row["vessel_flow_nL_per_min"] = q_v * 60.0 * 1e12
        row["wall_shear_Pa"] = tau_g
        row["dp_mmHg"] = dp_g
        row["shear_status"] = classify_endothelial_shear(tau_g)
        shears.append(tau_g)

    # Geometric resistance R/mu in mm^-3 (1 m^-3 = 1e-9 mm^-3)
    geom_res_mm_minus_3 = (r_tot_Pa_s_m3 / mu) * 1e-9
    shear_spread_rel = (max(shears) - min(shears)) / max(shears[0], 1e-30)
    return {
        "n_generations": n_generations,
        "branching_factor": branching_factor,
        "murray_exponent": m_exp,
        "root_radius_um": r0 * 1e6,
        "terminal_radius_um": float(generations[-1]["radius_um"]),
        "terminal_vessel_count": int(generations[-1]["n_vessels"]),
        "total_resistance_Pa_s_per_m3": r_tot_Pa_s_m3,
        "total_resistance_mmHg_s_per_mL": (r_tot_Pa_s_m3 / PA_PER_MMHG) * 1e-6,
        "geometric_resistance_R_over_mu_mm_minus_3": geom_res_mm_minus_3,
        "driving_pressure_mmHg": dp_mmHg,
        "root_flow_m3_per_s": q_root,
        "root_flow_uL_per_min": q_root * 60.0 * 1e9,
        "root_flow_mL_per_min": q_root * 60.0 * 1e6,
        "terminal_vessel_flow_nL_per_min": float(generations[-1]["vessel_flow_nL_per_min"]),
        "root_wall_shear_Pa": shears[0],
        "terminal_wall_shear_Pa": shears[-1],
        "max_wall_shear_Pa": max(shears),
        "min_wall_shear_Pa": min(shears),
        "shear_rel_spread_across_generations": shear_spread_rel,
        "all_generations_in_shear_window": all(
            SHEAR_WINDOW_MIN_PA <= s <= SHEAR_WINDOW_MAX_PA for s in shears
        ),
        "priming_volume_uL": vol_tot_m3 * 1e9,
        "generations": generations,
    }


def evaluate_cannulation_vs_microfluidic_wall(
    *,
    target_flow_mL_min: float,
    cardiac_head_mmHg: float,
    vessel_id_mm: float,
    cannula_length_mm: float = 25.0,
    n_parallel_cannulas: int = 2,
    microfluidic_channels: int = 512,
    microfluidic_channel_radius_um: float = 40.0,
    microfluidic_channel_length_mm: float = 5.0,
    viscosity_Pa_s: float = 2.8e-3,
) -> dict[str, object]:
    """Contrast rigid sub-mm umbilical/vitelline cannulation vs parallel microfluidic interface."""
    q_ml_min = _validate_finite_float(target_flow_mL_min, "target_flow_mL_min", positive=True, max_abs=1e4)
    p_head = _validate_finite_float(cardiac_head_mmHg, "cardiac_head_mmHg", positive=True, max_abs=200.0)
    d_mm = _validate_finite_float(vessel_id_mm, "vessel_id_mm", positive=True, max_abs=20.0)
    l_can_mm = _validate_finite_float(cannula_length_mm, "cannula_length_mm", positive=True, max_abs=500.0)
    if isinstance(n_parallel_cannulas, bool) or not isinstance(n_parallel_cannulas, int) or n_parallel_cannulas < 1:
        raise InputError("n_parallel_cannulas must be integer >= 1")
    if isinstance(microfluidic_channels, bool) or not isinstance(microfluidic_channels, int) or microfluidic_channels < 1:
        raise InputError("microfluidic_channels must be integer >= 1")
    r_ch_um = _validate_finite_float(microfluidic_channel_radius_um, "microfluidic_channel_radius_um", positive=True, max_abs=5000.0)
    l_ch_mm = _validate_finite_float(microfluidic_channel_length_mm, "microfluidic_channel_length_mm", positive=True, max_abs=500.0)
    mu = _validate_finite_float(viscosity_Pa_s, "viscosity_Pa_s", positive=True, max_abs=1.0)

    q_tot_m3_s = q_ml_min * 1e-6 / 60.0
    # Rigid cannula (thin-wall ~75% lumen ID factor applied to native vessel ID)
    d_can_m = 0.75 * d_mm * 1e-3
    l_can_m = l_can_mm * 1e-3
    q_can_branch = q_tot_m3_s / n_parallel_cannulas
    dp_can_Pa = (128.0 * mu * l_can_m * q_can_branch) / (math.pi * (d_can_m ** 4))
    dp_can_mmHg = dp_can_Pa / PA_PER_MMHG
    tau_can_Pa = (32.0 * mu * q_can_branch) / (math.pi * (d_can_m ** 3))

    # Parallel microfluidic capillary array
    r_ch_m = r_ch_um * 1e-6
    l_ch_m = l_ch_mm * 1e-3
    q_ch = q_tot_m3_s / microfluidic_channels
    dp_uf_Pa = (8.0 * mu * l_ch_m * q_ch) / (math.pi * (r_ch_m ** 4))
    dp_uf_mmHg = dp_uf_Pa / PA_PER_MMHG
    tau_uf_Pa = (4.0 * mu * q_ch) / (math.pi * (r_ch_m ** 3))
    prime_uf_uL = microfluidic_channels * math.pi * r_ch_m * r_ch_m * l_ch_m * 1e9

    return {
        "target_flow_mL_min": q_ml_min,
        "cardiac_head_mmHg": p_head,
        "vessel_id_mm": d_mm,
        "cannula_effective_id_mm": d_can_m * 1e3,
        "cannula_dp_mmHg": dp_can_mmHg,
        "cannula_dp_over_cardiac_head": dp_can_mmHg / p_head,
        "cannula_wall_shear_Pa": tau_can_Pa,
        "cannula_feasible_under_cardiac_head": dp_can_mmHg <= 0.5 * p_head,
        "microfluidic_channels": microfluidic_channels,
        "microfluidic_channel_radius_um": r_ch_um,
        "microfluidic_dp_mmHg": dp_uf_mmHg,
        "microfluidic_dp_over_cardiac_head": dp_uf_mmHg / p_head,
        "microfluidic_wall_shear_Pa": tau_uf_Pa,
        "microfluidic_shear_status": classify_endothelial_shear(tau_uf_Pa),
        "microfluidic_priming_volume_uL": prime_uf_uL,
        "microfluidic_jointly_feasible": (
            dp_uf_mmHg <= 0.5 * p_head
            and SHEAR_WINDOW_MIN_PA <= tau_uf_Pa <= SHEAR_WINDOW_MAX_PA
        ),
    }


# ---------------------------------------------------------------------------
# 5. Starling Transcapillary Filtration & Interstitial/Pericardial Edema
# ---------------------------------------------------------------------------


def capillary_hydrostatic_pressure_mmHg(
    p_arterial_mmHg: float,
    p_venous_mmHg: float,
    *,
    alpha_post_capillary: float | None = None,
    r_pre: float | None = None,
    r_post: float | None = None,
) -> float:
    """Mean capillary hydrostatic pressure ``P_c = P_v + alpha_v * (P_a - P_v)``."""
    pa = _validate_finite_float(p_arterial_mmHg, "p_arterial_mmHg", max_abs=500.0)
    pv = _validate_finite_float(p_venous_mmHg, "p_venous_mmHg", max_abs=500.0)
    if pa < pv:
        raise InputError(f"p_arterial_mmHg ({pa}) must be >= p_venous_mmHg ({pv})")
    if r_pre is not None or r_post is not None:
        if r_pre is None or r_post is None:
            raise InputError("Provide both r_pre and r_post together")
        rp1 = _validate_finite_float(r_pre, "r_pre", positive=True, max_abs=1e12)
        rp2 = _validate_finite_float(r_post, "r_post", nonneg=True, max_abs=1e12)
        alpha = rp2 / (rp1 + rp2)
    else:
        if alpha_post_capillary is None:
            raise InputError("Provide alpha_post_capillary or (r_pre, r_post)")
        alpha = _validate_finite_float(alpha_post_capillary, "alpha_post_capillary", nonneg=True, max_abs=1.0)
        if alpha > 1.0:
            raise InputError(f"alpha_post_capillary must lie in [0, 1], got {alpha}")
    return pv + alpha * (pa - pv)


def evaluate_starling_filtration(
    *,
    p_arterial_mmHg: float,
    p_venous_mmHg: float,
    params: StarlingParameters,
    p_interstitial_mmHg: float | None = None,
) -> dict[str, float | bool]:
    """Evaluate steady Starling transcapillary filtration & net edema accumulation rate."""
    if not isinstance(params, StarlingParameters):
        raise InputError(f"params must be StarlingParameters, got {type(params).__name__}")
    p_i = params.p_i0_mmHg if p_interstitial_mmHg is None else _validate_finite_float(
        p_interstitial_mmHg, "p_interstitial_mmHg", max_abs=100.0
    )
    p_c = capillary_hydrostatic_pressure_mmHg(
        p_arterial_mmHg, p_venous_mmHg, alpha_post_capillary=params.alpha_post_capillary
    )
    oncotic_grad = params.sigma_reflection * (params.pi_c_mmHg - params.pi_i_mmHg)
    net_driving_mmHg = (p_c - p_i) - oncotic_grad
    j_v = params.lp_s_mL_per_min_mmHg * net_driving_mmHg
    j_lymph = min(
        params.j_lymph_max_mL_per_min,
        params.k_lymph_mL_per_min_mmHg * max(0.0, p_i - params.p_i0_mmHg),
    )
    net_edema_rate = max(0.0, j_v - j_lymph)
    p_c_onset = p_i + oncotic_grad
    p_c_crit = p_c_onset + (j_lymph / params.lp_s_mL_per_min_mmHg)
    p_i_sat = (
        params.p_i0_mmHg + (params.j_lymph_max_mL_per_min / params.k_lymph_mL_per_min_mmHg)
        if params.k_lymph_mL_per_min_mmHg > 0.0
        else params.p_i0_mmHg
    )
    p_c_lymph_sat = p_i_sat + oncotic_grad + (params.j_lymph_max_mL_per_min / params.lp_s_mL_per_min_mmHg)
    # Critical venous pressure at fixed Pa: P_c = (1 - a)*P_v + a*P_a = P_c_crit
    one_minus_a = 1.0 - params.alpha_post_capillary
    p_v_crit = (
        (p_c_crit - params.alpha_post_capillary * p_arterial_mmHg) / one_minus_a
        if one_minus_a > 1e-12
        else float("inf")
    )
    return {
        "p_arterial_mmHg": p_arterial_mmHg,
        "p_venous_mmHg": p_venous_mmHg,
        "p_capillary_mmHg": p_c,
        "p_interstitial_mmHg": p_i,
        "effective_oncotic_gradient_mmHg": oncotic_grad,
        "net_starling_driving_mmHg": net_driving_mmHg,
        "j_v_filtration_mL_per_min": j_v,
        "j_lymph_clearance_mL_per_min": j_lymph,
        "net_edema_accumulation_mL_per_min": net_edema_rate,
        "p_capillary_filtration_onset_mmHg": p_c_onset,
        "p_capillary_edema_threshold_mmHg": p_c_crit,
        "p_capillary_lymph_saturation_threshold_mmHg": p_c_lymph_sat,
        "p_venous_edema_threshold_mmHg": p_v_crit,
        "edema_active": net_edema_rate > 0.0,
    }


def solve_starling_interstitial_transient(
    *,
    p_arterial_mmHg: float,
    p_venous_mmHg: float,
    params: StarlingParameters,
    duration_min: float,
    n_steps: int = 80,
) -> dict[str, float]:
    """Advance interstitial volume ``dV/dt = J_v(P_i(V)) - J_lymph(P_i(V))`` by RK4 vs exact linear limit."""
    if not isinstance(params, StarlingParameters):
        raise InputError(f"params must be StarlingParameters, got {type(params).__name__}")
    t_end = _validate_finite_float(duration_min, "duration_min", positive=True, max_abs=1e5)
    if isinstance(n_steps, bool) or not isinstance(n_steps, int) or n_steps < 4 or n_steps > 50_000:
        raise InputError(f"n_steps must be integer in [4, 50000], got {n_steps!r}")

    p_c = capillary_hydrostatic_pressure_mmHg(
        p_arterial_mmHg, p_venous_mmHg, alpha_post_capillary=params.alpha_post_capillary
    )
    onc = params.sigma_reflection * (params.pi_c_mmHg - params.pi_i_mmHg)
    lps = params.lp_s_mL_per_min_mmHg
    kl = params.k_lymph_mL_per_min_mmHg
    jl_max = params.j_lymph_max_mL_per_min
    ci = params.interstitial_compliance_mL_per_mmHg
    pi0 = params.p_i0_mmHg
    drive0 = (p_c - pi0) - onc

    def rhs(dv: float) -> float:
        dp_i = dv / ci
        jv = lps * (drive0 - dp_i)
        jl = min(jl_max, kl * max(0.0, dp_i))
        return jv - jl

    dt = t_end / n_steps
    dv = 0.0
    lymph_saturated = False
    for _ in range(n_steps):
        k1 = rhs(dv)
        k2 = rhs(dv + 0.5 * dt * k1)
        k3 = rhs(dv + 0.5 * dt * k2)
        k4 = rhs(dv + dt * k3)
        dv += (dt / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
        if kl * max(0.0, dv / ci) >= jl_max and jl_max > 0.0:
            lymph_saturated = True

    # Exact closed-form unsaturated analytical solution:
    # - Filtration (drive0 >= 0, dv >= 0): lymph active (rate = (lps + kl) / ci)
    # - Reabsorption (drive0 < 0, dv <= 0): lymph clamp jl == 0 (rate = lps / ci)
    rate = ((lps + kl) / ci) if drive0 >= 0.0 else (lps / ci)
    dv_eq_linear = (lps * drive0) / rate
    dv_exact_linear = dv_eq_linear * (-math.expm1(-rate * t_end))
    return {
        "duration_min": t_end,
        "p_capillary_mmHg": p_c,
        "delta_v_interstitial_rk4_mL": dv,
        "final_p_interstitial_mmHg": pi0 + dv / ci,
        "lymph_saturated": lymph_saturated,
        "delta_v_exact_unsaturated_mL": dv_exact_linear,
        "abs_error_vs_unsaturated_exact_mL": abs(dv - dv_exact_linear),
    }


# ---------------------------------------------------------------------------
# 6. Pinned 6-Gate Mathematical & Guardrail Verification Suite
# ---------------------------------------------------------------------------


def run_vascular_onset_verification_suite(
    *,
    guardrail_flags: dict[str, object] | None = None,
) -> dict[str, object]:
    """Run all 6 pinned mathematical, conservation, monotonicity & guardrail gates."""
    checks: list[dict[str, object]] = []

    # Gate 1: zero_flow_reduces_to_module_2a_krogh_exact (< 1e-12 vs reaction_diffusion.analytic_krogh_erlang_cylinder)
    max_krogh_err = 0.0
    max_uptake_err = 0.0
    for rk_um in (40.0, 60.0):
        res_k = solve_radial_krogh_zeroth_order_fvm(
            r_cap_m=5e-6,
            r_krogh_m=rk_um * 1e-6,
            c_cap_mM=0.08,
            d_m2_s=rd.DEFAULT_D_O2_M2_S,
            q0_mM_s=0.025,
            n_cells=24,
        )
        max_krogh_err = max(max_krogh_err, float(res_k["max_abs_error_mM"]))
        max_uptake_err = max(max_uptake_err, float(res_k["uptake_rel_error"]))
    # Also confirm high-Q / zero-axial-depletion limit of coupled axial-radial solver matches inlet radial slice
    cell_free = CARRIER_PROFILES["cell_free_linear_medium"]
    kin_nom = rd.METABOLIC_DEMAND_PRESETS["nominal"]
    hi_q_sol = solve_axial_radial_krogh(
        r_cap_m=5e-6,
        r_krogh_m=40e-6,
        length_m=100e-6,
        flow_m3_s=1.0e-7,  # huge flow -> Da_met ~ 1e-7 -> zero axial depletion
        carrier=cell_free,
        inlet_po2_mmHg=40.0,
        inlet_pco2_mmHg=38.0,
        inlet_glc_mM=5.5,
        inlet_lac_mM=1.0,
        kinetics=kin_nom,
        n_axial=8,
        n_radial=16,
    )
    axial_flat_diff = abs(float(hi_q_sol["inlet_slice_min_o2_mM"]) - float(hi_q_sol["venous_slice_min_o2_mM"]))
    g1_pass = max_krogh_err < 1e-12 and max_uptake_err < 1e-12 and axial_flat_diff < 1e-6
    checks.append({
        "check_id": "zero_flow_reduces_to_module_2a_krogh_exact",
        "passed": g1_pass,
        "max_abs_error_vs_module_2a_mM": max_krogh_err,
        "max_uptake_rel_error": max_uptake_err,
        "zero_axial_gradient_limit_diff_mM": axial_flat_diff,
        "threshold": "max_abs_error_vs_module_2a_mM below 1e-12 and uptake_rel_error below 1e-12",
    })

    # Gate 2: renkin_crone_axial_rk4_fourth_order (exact 1 - exp(-PS/Q) & O(h^4) ratio ~ 16)
    rc_errs: list[float] = []
    for na in (16, 32, 64, 128):
        rc_res = solve_renkin_crone_linear_axial(
            r_cap_m=5e-6,
            length_m=400e-6,
            flow_m3_s=4.0e-12,
            k_wall_m_s=2.0e-4,  # PS/Q = 2*pi*5e-6*400e-6*2e-4 / 4e-12 = 0.62832
            c_inlet_mM=0.10,
            c_sink_mM=0.01,
            n_axial=na,
        )
        rc_errs.append(float(rc_res["abs_error_mM"]))
    rk4_ratio_16_32 = rc_errs[0] / max(rc_errs[1], 1e-30)
    rk4_ratio_32_64 = rc_errs[1] / max(rc_errs[2], 1e-30)
    g2_pass = (
        rc_errs[-1] < 1e-11
        and 15.5 <= rk4_ratio_16_32 <= 16.5
        and 15.5 <= rk4_ratio_32_64 <= 16.5
    )
    checks.append({
        "check_id": "renkin_crone_axial_rk4_fourth_order",
        "passed": g2_pass,
        "finest_abs_error_mM": rc_errs[-1],
        "rk4_ratio_16_to_32": rk4_ratio_16_32,
        "rk4_ratio_32_to_64": rk4_ratio_32_64,
        "threshold": "finest_abs_error below 1e-11 mM and RK4 refinement ratio within 15.5 to 16.5",
    })

    # Gate 3: murray_law_minimum_dissipation_stationary
    q_m = 2.0e-9  # 120 uL/min
    mu_m = 2.8e-3
    alpha_m = 500.0
    len_m = 5.0e-3
    r_opt = murray_optimal_radius_m(q_m, mu_m, alpha_m)
    p_opt = murray_power_W(r_opt, q_m, len_m, mu_m, alpha_m)
    p_lo = murray_power_W(r_opt * (1.0 - 1e-3), q_m, len_m, mu_m, alpha_m)
    p_hi = murray_power_W(r_opt * (1.0 + 1e-3), q_m, len_m, mu_m, alpha_m)
    norm_dp_dr = abs(p_opt["dp_dr_W_per_m"]) * r_opt / p_opt["p_total_W"]
    # Asymmetric 3-daughter bifurcation conserving flow: Q = 0.5Q + 0.3Q + 0.2Q -> r0^3 == sum(r_k^3)
    r_daughters = [murray_optimal_radius_m(f * q_m, mu_m, alpha_m) for f in (0.5, 0.3, 0.2)]
    cube_law_rel_err = abs((r_opt ** 3) - sum(rk ** 3 for rk in r_daughters)) / (r_opt ** 3)
    tree_m = evaluate_murray_tree(
        root_radius_m=r_opt,
        n_generations=6,
        branching_factor=2,
        murray_exponent=3.0,
        viscosity_Pa_s=mu_m,
        root_flow_m3_s=q_m,
    )
    shear_invariance_err = float(tree_m["shear_rel_spread_across_generations"])
    g3_pass = (
        norm_dp_dr < 1e-12
        and p_opt["d2p_dr2_W_per_m2"] > 0.0
        and p_lo["p_total_W"] > p_opt["p_total_W"]
        and p_hi["p_total_W"] > p_opt["p_total_W"]
        and cube_law_rel_err < 1e-12
        and shear_invariance_err < 1e-12
    )
    checks.append({
        "check_id": "murray_law_minimum_dissipation_stationary",
        "passed": g3_pass,
        "normalized_stationarity_residual": norm_dp_dr,
        "asymmetric_cube_law_rel_error": cube_law_rel_err,
        "tree_6gen_shear_invariance_rel_error": shear_invariance_err,
        "strict_local_minimum": bool(p_lo["p_total_W"] > p_opt["p_total_W"] and p_hi["p_total_W"] > p_opt["p_total_W"]),
        "threshold": "stationarity, cube-law, and 6-gen shear-invariance residuals all below 1e-12",
    })

    # Gate 4: coupled_mass_and_carbon_conservation (< 1e-12 across mouse & human, beta_buf in {0.0, 0.5})
    max_species_res = 0.0
    max_carbon_res = 0.0
    for pid, po2, glc, lac, q_val in (
        ("mouse_embryonic_e95_e125", 150.5, 22.2, 0.0, 2.5e-13),
        ("human_embryonic_early_fetal_hbf", 17.9, 5.5, 1.0, 4.0e-13),
        ("human_embryonic_early_fetal_hbf", 60.0, 5.5, 1.0, 6.0e-13),
    ):
        for beta_buf in (0.0, 0.5):
            sol = solve_axial_radial_krogh(
                r_cap_m=5e-6,
                r_krogh_m=50e-6,
                length_m=300e-6,
                flow_m3_s=q_val,
                carrier=CARRIER_PROFILES[pid],
                inlet_po2_mmHg=po2,
                inlet_pco2_mmHg=38.0,
                inlet_glc_mM=glc,
                inlet_lac_mM=lac,
                kinetics=rd.kinetics_with_beta_buf(kin_nom, beta_buf),
                n_axial=12,
                n_radial=14,
            )
            max_species_res = max(max_species_res, float(sol["max_species_mass_balance_rel_residual"]))
            max_carbon_res = max(max_carbon_res, float(sol["global_carbon_rel_residual"]))
    g4_pass = max_species_res < 1e-12 and max_carbon_res < 1e-12
    checks.append({
        "check_id": "coupled_mass_and_carbon_conservation",
        "passed": g4_pass,
        "max_species_mass_balance_rel_residual": max_species_res,
        "max_global_carbon_rel_residual": max_carbon_res,
        "threshold": "species mass-balance and global carbon residuals below 1e-12",
    })

    # Gate 5: starling_edema_and_shear_window_monotone
    st_params = StarlingParameters(
        lp_s_mL_per_min_mmHg=0.015,
        sigma_reflection=0.80,
        pi_c_mmHg=6.0,
        pi_i_mmHg=1.5,
        p_i0_mmHg=0.0,
        k_lymph_mL_per_min_mmHg=0.008,
        j_lymph_max_mL_per_min=0.020,
        interstitial_compliance_mL_per_mmHg=0.50,
        alpha_post_capillary=0.25,
    )
    # Filtration onset at p_i0 = 0 is 0 + 0.8*(6 - 1.5) = 3.60 mmHg;
    # lymph-saturation overflow threshold is 3.60 + (0.02/0.008) + (0.02/0.015) = 7.4333 mmHg.
    # Below filtration onset: Pa=4.0, Pv=1.0 -> Pc=1.75 < 3.60 -> zero edema
    low_st = evaluate_starling_filtration(p_arterial_mmHg=4.0, p_venous_mmHg=1.0, params=st_params)
    # Sweep venous pressure above threshold at Pa = 12.0 mmHg
    pv_grid = (4.0, 6.0, 8.0, 10.0)
    edema_rates = [
        float(evaluate_starling_filtration(p_arterial_mmHg=12.0, p_venous_mmHg=pv, params=st_params)["net_edema_accumulation_mL_per_min"])
        for pv in pv_grid
    ]
    edema_monotone = (
        float(low_st["net_edema_accumulation_mL_per_min"]) == 0.0
        and edema_rates[0] > 0.0
        and all(edema_rates[i] < edema_rates[i + 1] for i in range(len(edema_rates) - 1))
    )
    # Transient unsaturated exact analytical agreement for BOTH filtration (drive0 > 0) and reabsorption (drive0 < 0)
    tr_params = StarlingParameters(
        lp_s_mL_per_min_mmHg=0.010,
        sigma_reflection=0.80,
        pi_c_mmHg=6.0,
        pi_i_mmHg=1.5,
        p_i0_mmHg=0.0,
        k_lymph_mL_per_min_mmHg=0.005,
        j_lymph_max_mL_per_min=10.0,  # unsaturated linear exact check
        interstitial_compliance_mL_per_mmHg=0.50,
        alpha_post_capillary=0.25,
    )
    tr_filt = solve_starling_interstitial_transient(
        p_arterial_mmHg=10.0, p_venous_mmHg=6.0, params=tr_params, duration_min=15.0, n_steps=100
    )
    tr_reabs = solve_starling_interstitial_transient(
        p_arterial_mmHg=6.0, p_venous_mmHg=1.0, params=tr_params, duration_min=15.0, n_steps=100
    )
    max_tr_err = max(
        float(tr_filt["abs_error_vs_unsaturated_exact_mL"]),
        float(tr_reabs["abs_error_vs_unsaturated_exact_mL"]),
    )
    # Shear monotonicity wrt flow Q and radius^-3
    shears_q = [
        float(evaluate_murray_tree(root_radius_m=80e-6, n_generations=3, viscosity_Pa_s=2.8e-3, root_flow_m3_s=qf)["root_wall_shear_Pa"])
        for qf in (1e-11, 5e-11, 2e-10, 1e-9)
    ]
    shear_monotone = all(shears_q[i] < shears_q[i + 1] for i in range(len(shears_q) - 1))
    g5_pass = (
        edema_monotone
        and shear_monotone
        and not tr_filt["lymph_saturated"]
        and not tr_reabs["lymph_saturated"]
        and max_tr_err < 1e-11
    )
    checks.append({
        "check_id": "starling_edema_and_shear_window_monotone",
        "passed": g5_pass,
        "subthreshold_edema_rate_mL_per_min": float(low_st["net_edema_accumulation_mL_per_min"]),
        "edema_rates_over_pv_sweep": edema_rates,
        "transient_exact_abs_error_mL": max_tr_err,
        "transient_reabsorption_exact_abs_error_mL": float(tr_reabs["abs_error_vs_unsaturated_exact_mL"]),
        "shear_monotone_with_flow": shear_monotone,
        "threshold": "zero sub-threshold edema, strictly monotone Pv edema and Q shear, transient err below 1e-11 mL",
    })

    # Gate 6: species_separation_and_non_clinical_guardrails_enforced
    species_distinct = (
        CARRIER_PROFILES["mouse_embryonic_e95_e125"].species == "Mus musculus"
        and CARRIER_PROFILES["human_embryonic_early_fetal_hbf"].species == "Homo sapiens"
        and CARRIER_PROFILES["mouse_embryonic_e95_e125"].species != CARRIER_PROFILES["human_embryonic_early_fetal_hbf"].species
    )
    required_flags = {
        "biological_gates_advanced": 0,
        "biological_validation_claim": False,
        "clinical_setpoints": False,
        "procurement_authorized": False,
        "protocol_instruction": False,
        "cross_species_pooling": False,
        "all_prices_null": True,
        "simulation_only": True,
    }
    flags_ok = True
    if guardrail_flags is not None:
        for k, expected in required_flags.items():
            if guardrail_flags.get(k) != expected:
                flags_ok = False
                break
    g6_pass = species_distinct and flags_ok
    checks.append({
        "check_id": "species_separation_and_non_clinical_guardrails_enforced",
        "passed": g6_pass,
        "species_profiles_distinct": species_distinct,
        "guardrail_flags_verified": flags_ok,
        "threshold": "strict Mus musculus vs Homo sapiens separation and all non-clinical guardrails enforced",
    })

    failed = [str(c["check_id"]) for c in checks if c["passed"] is not True]
    return {
        "all_passed": not failed,
        "failed_checks": failed,
        "check_ids": list(VASCULAR_ONSET_CHECK_IDS),
        "checks": checks,
    }
