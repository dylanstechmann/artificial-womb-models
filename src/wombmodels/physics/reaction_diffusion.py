"""1D coupled O2/Glucose/Lactate/CO2 reaction-diffusion & Krogh-radius FVM PDE solver.

Authorized under Decision D29 (living subpackage ``src/wombmodels/physics/``;
100% Python standard library, Python 3.10+ compatible). Kept separate from
pinned ``src/wombmodels/numerics.py`` and ``src/wombmodels/developmental_models.py``.

Units
-----
* Concentration ``c_s``: ``mol/m^3 == mM`` (numerically identical).
* Coordinate ``r``: ``m`` (``1 um = 1e-6 m``).
* Time ``t``: ``s``.
* Diffusivity ``D_s``: ``m^2/s``.
* Volumetric reaction rate ``q``: ``mol/(m^3*s) == mM/s``.
* Mass-transfer coefficient ``k_m``: ``m/s``.

Governing equations
-------------------
In 1D symmetric geometry ``g in {0: slab, 1: cylinder, 2: sphere}``:

    dc_s/dt = (1 / r^g) d/dr (r^g D_s dc_s/dr) + R_s(c)

for ``c = (c_O2, c_Glc, c_Lac, c_CO2)`` with coupled Michaelis-Menten oxygen
consumption and Pasteur/Crabtree glycolytic stoichiometry:

    q_O2      = Vmax_O2 * (c_O2 / (Km_O2 + c_O2)) * (c_Glc / (Km_Glc_ox + c_Glc))
    q_Glc_gly = (V_gly_aerobic + V_gly_pasteur * (Kp_O2 / (Kp_O2 + c_O2)))
                * (c_Glc / (Km_Glc_gly + c_Glc))

    R_O2  = -q_O2
    R_Glc = -(q_O2 / 6 + q_Glc_gly)
    R_Lac = +2 * q_Glc_gly
    R_CO2 = +RQ_ox * q_O2 + beta_buf * (2 * q_Glc_gly)

Steady-state carbon balance holds identically on every control volume and
globally across the domain:

    6 * Phi_Glc_in == 3 * Phi_Lac_out + (Phi_CO2_out - beta_buf * Phi_Lac_out) / RQ_ox.

Acid-base closure uses a quasi-equilibrium algebraic Davenport bicarbonate +
non-bicarbonate buffer relation solved by safeguarded monotone Newton to
``< 1e-13`` residual (explicitly disclosing quasi-equilibrium algebraic closure
and sweeping ``beta_buf in {0.0, 0.5}``).

This module performs computational biophysics and numerical verification only;
it establishes no prospective biological validation, clinical setpoints, or
culture protocol instructions.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

from ..artifacts import InputError
from ._fitting import _validate_finite_float

# Gas-to-bath equilibrium constants at 37 C
ALPHA_O2_MM_PER_MMHG = 1.35e-3
ALPHA_CO2_MM_PER_MMHG = 0.0306
P_H2O_37C_MMHG = 47.07
PK1_PRIME_37C = 6.10
ATM_MMHG = 760.0
MBAR_TO_MMHG = 0.75006168
PSI_TO_MBAR = 68.94757293168

DEFAULT_HCO3_BATH_MM = 24.0
DEFAULT_BETA_NB_MM_PER_PH = 15.0

# Representative 37 C embryonic/soft-tissue effective diffusivities (m^2/s)
DEFAULT_D_O2_M2_S = 2.0e-9
DEFAULT_D_GLC_M2_S = 6.0e-10
DEFAULT_D_LAC_M2_S = 8.0e-10
DEFAULT_D_CO2_M2_S = 1.6e-9

# Default physiological/threshold markers for critical-radius diagnostics
DEFAULT_O2_HYPOXIA_THRESHOLD_MM = 0.005  # ~3.7 mmHg (~5 uM, near Km_O2)
DEFAULT_GLC_DEPLETION_THRESHOLD_MM = 0.5
DEFAULT_LAC_TOXICITY_THRESHOLD_MM = 10.0
DEFAULT_PH_ACIDOSIS_THRESHOLD = 7.15

# Best-iterate stall rescue bounds for solve_steady_state
_SOLVER_STALL_ABS_FLOOR = 1e-10
_SOLVER_STALL_TOL_FACTOR = 1000.0
_SOLVER_STALL_REL_IMPROVEMENT = 0.1


@dataclass(frozen=True)
class BathConditions:
    """Dissolved bath boundary state and acid-base buffer parameters at 37 C."""

    c_o2_mM: float
    c_glc_mM: float
    c_lac_mM: float
    c_co2_mM: float
    p_abs_mmHg: float
    p_dry_mmHg: float
    po2_mmHg: float
    pco2_mmHg: float
    hco3_bath_mM: float
    ph_bath: float
    beta_nb_mM_per_pH: float
    pk1_prime: float
    gauge_pressure_mbar: float
    label: str = ""

    def validate(self) -> None:
        _validate_finite_float(self.c_o2_mM, "c_o2_mM", nonneg=True, max_abs=1e3)
        _validate_finite_float(self.c_glc_mM, "c_glc_mM", nonneg=True, max_abs=1e4)
        _validate_finite_float(self.c_lac_mM, "c_lac_mM", nonneg=True, max_abs=1e4)
        _validate_finite_float(self.c_co2_mM, "c_co2_mM", positive=True, max_abs=1e4)
        _validate_finite_float(self.hco3_bath_mM, "hco3_bath_mM", positive=True, max_abs=1e4)
        _validate_finite_float(self.beta_nb_mM_per_pH, "beta_nb_mM_per_pH", positive=True, max_abs=1e4)
        _validate_finite_float(self.pk1_prime, "pk1_prime", positive=True, max_abs=14.0)
        _validate_finite_float(self.ph_bath, "ph_bath", positive=True, max_abs=14.0)


@dataclass(frozen=True)
class Diffusivities:
    """Effective tissue diffusivities (m^2/s) at 37 C."""

    d_o2_m2_s: float = DEFAULT_D_O2_M2_S
    d_glc_m2_s: float = DEFAULT_D_GLC_M2_S
    d_lac_m2_s: float = DEFAULT_D_LAC_M2_S
    d_co2_m2_s: float = DEFAULT_D_CO2_M2_S

    def validate(self) -> None:
        _validate_finite_float(self.d_o2_m2_s, "d_o2_m2_s", positive=True, max_abs=1e-4)
        _validate_finite_float(self.d_glc_m2_s, "d_glc_m2_s", positive=True, max_abs=1e-4)
        _validate_finite_float(self.d_lac_m2_s, "d_lac_m2_s", positive=True, max_abs=1e-4)
        _validate_finite_float(self.d_co2_m2_s, "d_co2_m2_s", positive=True, max_abs=1e-4)


@dataclass(frozen=True)
class ReactionKinetics:
    """Coupled Michaelis-Menten oxidative & Pasteur/Crabtree glycolytic kinetics."""

    vmax_o2_mM_s: float = 0.025
    km_o2_mM: float = 0.005
    km_glc_ox_mM: float = 0.25
    v_gly_aerobic_mM_s: float = 0.015
    v_gly_pasteur_mM_s: float = 0.015
    kp_o2_mM: float = 0.015
    km_glc_gly_mM: float = 0.50
    rq_ox: float = 1.0
    beta_buf: float = 0.0

    def validate(self) -> None:
        _validate_finite_float(self.vmax_o2_mM_s, "vmax_o2_mM_s", nonneg=True, max_abs=1e4)
        _validate_finite_float(self.km_o2_mM, "km_o2_mM", positive=True, max_abs=1e8)
        _validate_finite_float(self.km_glc_ox_mM, "km_glc_ox_mM", positive=True, max_abs=1e8)
        _validate_finite_float(self.v_gly_aerobic_mM_s, "v_gly_aerobic_mM_s", nonneg=True, max_abs=1e4)
        _validate_finite_float(self.v_gly_pasteur_mM_s, "v_gly_pasteur_mM_s", nonneg=True, max_abs=1e4)
        _validate_finite_float(self.kp_o2_mM, "kp_o2_mM", positive=True, max_abs=1e8)
        _validate_finite_float(self.km_glc_gly_mM, "km_glc_gly_mM", positive=True, max_abs=1e8)
        _validate_finite_float(self.rq_ox, "rq_ox", positive=True, max_abs=10.0)
        b = _validate_finite_float(self.beta_buf, "beta_buf", nonneg=True, max_abs=1.0)
        if b > 1.0:
            raise InputError(f"beta_buf must lie in [0, 1]: {self.beta_buf!r}")


# Explicitly bounded metabolic-demand envelope (literature embryonic tissue OCR ~10-50 uM/s)
METABOLIC_DEMAND_PRESETS: dict[str, ReactionKinetics] = {
    "low": ReactionKinetics(
        vmax_o2_mM_s=0.010,
        km_o2_mM=0.005,
        km_glc_ox_mM=0.25,
        v_gly_aerobic_mM_s=0.006,
        v_gly_pasteur_mM_s=0.008,
        kp_o2_mM=0.015,
        km_glc_gly_mM=0.50,
        rq_ox=1.0,
        beta_buf=0.0,
    ),
    "nominal": ReactionKinetics(
        vmax_o2_mM_s=0.025,
        km_o2_mM=0.005,
        km_glc_ox_mM=0.25,
        v_gly_aerobic_mM_s=0.015,
        v_gly_pasteur_mM_s=0.015,
        kp_o2_mM=0.015,
        km_glc_gly_mM=0.50,
        rq_ox=1.0,
        beta_buf=0.0,
    ),
    "high": ReactionKinetics(
        vmax_o2_mM_s=0.050,
        km_o2_mM=0.005,
        km_glc_ox_mM=0.25,
        v_gly_aerobic_mM_s=0.030,
        v_gly_pasteur_mM_s=0.030,
        kp_o2_mM=0.015,
        km_glc_gly_mM=0.50,
        rq_ox=1.0,
        beta_buf=0.0,
    ),
}


def kinetics_with_beta_buf(kinetics: ReactionKinetics, beta_buf: float) -> ReactionKinetics:
    """Return a validated copy of ``kinetics`` with an updated ``beta_buf``."""
    out = ReactionKinetics(
        vmax_o2_mM_s=kinetics.vmax_o2_mM_s,
        km_o2_mM=kinetics.km_o2_mM,
        km_glc_ox_mM=kinetics.km_glc_ox_mM,
        v_gly_aerobic_mM_s=kinetics.v_gly_aerobic_mM_s,
        v_gly_pasteur_mM_s=kinetics.v_gly_pasteur_mM_s,
        kp_o2_mM=kinetics.kp_o2_mM,
        km_glc_gly_mM=kinetics.km_glc_gly_mM,
        rq_ox=kinetics.rq_ox,
        beta_buf=beta_buf,
    )
    out.validate()
    return out


def gas_phase_to_bath(
    *,
    f_o2: float,
    f_co2: float = 0.05,
    gauge_pressure_mbar: float = 0.0,
    c_glc_mM: float = 22.2,
    c_lac_mM: float = 0.0,
    hco3_bath_mM: float = DEFAULT_HCO3_BATH_MM,
    beta_nb_mM_per_pH: float = DEFAULT_BETA_NB_MM_PER_PH,
    pk1_prime: float = PK1_PRIME_37C,
    label: str = "",
) -> BathConditions:
    """Convert dry gas fractions and gauge pressure at 37 C into self-consistent bath state."""
    fo2 = _validate_finite_float(f_o2, "f_o2", nonneg=True, max_abs=1.0)
    fco2 = _validate_finite_float(f_co2, "f_co2", positive=True, max_abs=1.0)
    if fo2 + fco2 > 1.0 + 1e-12:
        raise InputError(f"Gas fractions f_o2 + f_co2 exceed 1.0: {fo2} + {fco2}")
    pg = _validate_finite_float(gauge_pressure_mbar, "gauge_pressure_mbar", max_abs=20_000.0)
    p_abs = ATM_MMHG + MBAR_TO_MMHG * pg
    p_dry = p_abs - P_H2O_37C_MMHG
    if p_dry <= 0.0:
        raise InputError(f"Dry gas pressure must be positive; got {p_dry} mmHg at gauge={pg} mbar")
    c_glc = _validate_finite_float(c_glc_mM, "c_glc_mM", nonneg=True, max_abs=1e4)
    c_lac = _validate_finite_float(c_lac_mM, "c_lac_mM", nonneg=True, max_abs=1e4)
    hco3 = _validate_finite_float(hco3_bath_mM, "hco3_bath_mM", positive=True, max_abs=1e4)
    beta_nb = _validate_finite_float(beta_nb_mM_per_pH, "beta_nb_mM_per_pH", positive=True, max_abs=1e4)
    pk1 = _validate_finite_float(pk1_prime, "pk1_prime", positive=True, max_abs=14.0)

    po2 = fo2 * p_dry
    pco2 = fco2 * p_dry
    c_o2 = ALPHA_O2_MM_PER_MMHG * po2
    c_co2 = ALPHA_CO2_MM_PER_MMHG * pco2
    ph_bath = pk1 + math.log10(hco3 / c_co2)

    bath = BathConditions(
        c_o2_mM=c_o2,
        c_glc_mM=c_glc,
        c_lac_mM=c_lac,
        c_co2_mM=c_co2,
        p_abs_mmHg=p_abs,
        p_dry_mmHg=p_dry,
        po2_mmHg=po2,
        pco2_mmHg=pco2,
        hco3_bath_mM=hco3,
        ph_bath=ph_bath,
        beta_nb_mM_per_pH=beta_nb,
        pk1_prime=pk1,
        gauge_pressure_mbar=pg,
        label=label,
    )
    bath.validate()
    return bath


def direct_po2_bath(
    *,
    po2_mmHg: float,
    pco2_mmHg: float = 38.0,
    c_glc_mM: float = 5.5,
    c_lac_mM: float = 1.0,
    hco3_bath_mM: float = DEFAULT_HCO3_BATH_MM,
    beta_nb_mM_per_pH: float = DEFAULT_BETA_NB_MM_PER_PH,
    pk1_prime: float = PK1_PRIME_37C,
    label: str = "",
) -> BathConditions:
    """Construct self-consistent dissolved bath state directly from tissue/intervillous pO2 & pCO2."""
    po2 = _validate_finite_float(po2_mmHg, "po2_mmHg", nonneg=True, max_abs=1e4)
    pco2 = _validate_finite_float(pco2_mmHg, "pco2_mmHg", positive=True, max_abs=1e4)
    c_glc = _validate_finite_float(c_glc_mM, "c_glc_mM", nonneg=True, max_abs=1e4)
    c_lac = _validate_finite_float(c_lac_mM, "c_lac_mM", nonneg=True, max_abs=1e4)
    hco3 = _validate_finite_float(hco3_bath_mM, "hco3_bath_mM", positive=True, max_abs=1e4)
    beta_nb = _validate_finite_float(beta_nb_mM_per_pH, "beta_nb_mM_per_pH", positive=True, max_abs=1e4)
    pk1 = _validate_finite_float(pk1_prime, "pk1_prime", positive=True, max_abs=14.0)

    c_o2 = ALPHA_O2_MM_PER_MMHG * po2
    c_co2 = ALPHA_CO2_MM_PER_MMHG * pco2
    ph_bath = pk1 + math.log10(hco3 / c_co2)
    bath = BathConditions(
        c_o2_mM=c_o2,
        c_glc_mM=c_glc,
        c_lac_mM=c_lac,
        c_co2_mM=c_co2,
        p_abs_mmHg=ATM_MMHG,
        p_dry_mmHg=ATM_MMHG - P_H2O_37C_MMHG,
        po2_mmHg=po2,
        pco2_mmHg=pco2,
        hco3_bath_mM=hco3,
        ph_bath=ph_bath,
        beta_nb_mM_per_pH=beta_nb,
        pk1_prime=pk1,
        gauge_pressure_mbar=0.0,
        label=label,
    )
    bath.validate()
    return bath


def solve_davenport_ph(
    c_co2_mM: float,
    delta_lac_mM: float,
    *,
    hco3_bath_mM: float = DEFAULT_HCO3_BATH_MM,
    ph_bath: float = 7.44,
    beta_nb_mM_per_pH: float = DEFAULT_BETA_NB_MM_PER_PH,
    pk1_prime: float = PK1_PRIME_37C,
    tol: float = 1e-13,
    max_iter: int = 80,
) -> tuple[float, float]:
    """Solve the strictly monotone Davenport buffer equation for local pH.

    Residual:
        F(pH) = c_CO2 * 10^(pH - pK1') + beta_NB * (pH - pH_bath)
                - (HCO3_bath - delta_Lac) = 0

    Since ``beta_NB > 0`` and ``c_CO2 >= 0``, ``F'(pH) >= beta_NB > 0`` globally,
    guaranteeing a unique real root. Returns ``(ph, abs_residual)``.
    """
    c_co2 = _validate_finite_float(c_co2_mM, "c_co2_mM", nonneg=True, max_abs=1e6)
    dlac = _validate_finite_float(delta_lac_mM, "delta_lac_mM", max_abs=1e6)
    hco3_b = _validate_finite_float(hco3_bath_mM, "hco3_bath_mM", positive=True, max_abs=1e6)
    ph_b = _validate_finite_float(ph_bath, "ph_bath", positive=True, max_abs=14.0)
    beta_nb = _validate_finite_float(beta_nb_mM_per_pH, "beta_nb_mM_per_pH", positive=True, max_abs=1e6)
    pk1 = _validate_finite_float(pk1_prime, "pk1_prime", positive=True, max_abs=14.0)
    tol_f = _validate_finite_float(tol, "tol", positive=True, max_abs=1e-2)
    if isinstance(max_iter, bool) or not isinstance(max_iter, int) or max_iter < 1:
        raise InputError(f"max_iter must be a positive integer: {max_iter!r}")

    target = hco3_b - dlac
    ln10 = math.log(10.0)

    def _eval(ph: float) -> tuple[float, float]:
        exp_arg = ph - pk1
        # Guard against overflow in 10**(ph - pk1) during bracketing
        if exp_arg > 12.0:
            term = c_co2 * (10.0 ** 12.0) * (1.0 + ln10 * (exp_arg - 12.0))
            dterm = c_co2 * (10.0 ** 12.0) * ln10
        elif exp_arg < -30.0:
            term = 0.0
            dterm = 0.0
        else:
            term = c_co2 * (10.0 ** exp_arg)
            dterm = ln10 * term
        f_val = term + beta_nb * (ph - ph_b) - target
        df_val = dterm + beta_nb
        return f_val, df_val

    # Bracket the unique root safely
    lo = ph_b - 2.0
    hi = ph_b + 1.0
    f_lo, _ = _eval(lo)
    for _ in range(40):
        if f_lo <= 0.0:
            break
        lo -= max(2.0, abs(f_lo) / beta_nb)
        f_lo, _ = _eval(lo)
    f_hi, _ = _eval(hi)
    for _ in range(40):
        if f_hi >= 0.0:
            break
        hi += max(1.0, abs(f_hi) / beta_nb)
        f_hi, _ = _eval(hi)
    if f_lo > 0.0 or f_hi < 0.0:
        raise InputError("Failed to bracket Davenport pH root")

    ph = min(max(ph_b, lo), hi)
    for _ in range(max_iter):
        f_val, df_val = _eval(ph)
        if abs(f_val) <= tol_f:
            return ph, abs(f_val)
        if f_val < 0.0:
            lo = ph
        else:
            hi = ph
        # Safeguarded Newton step inside [lo, hi]
        cand = ph - f_val / df_val
        if cand <= lo or cand >= hi or not math.isfinite(cand):
            cand = 0.5 * (lo + hi)
        if abs(cand - ph) <= 1e-14 * max(1.0, abs(ph)):
            f_c, _ = _eval(cand)
            if abs(f_c) <= max(tol_f, 1e-12 * max(1.0, abs(target))):
                return cand, abs(f_c)
        ph = cand

    f_final, _ = _eval(ph)
    if abs(f_final) > 1e-11 * max(1.0, abs(target)):
        raise InputError(f"Davenport pH Newton failed to converge (residual={f_final:.3e})")
    return ph, abs(f_final)


def _reaction_rates_and_jacobian(
    c_o2: float,
    c_glc: float,
    kin: ReactionKinetics,
) -> tuple[float, float, float, float, float, float]:
    """Return ``(q_o2, q_gly, dq_o2_do2, dq_o2_dglc, dnglc_do2, dnglc_dglc)``.

    Here ``nglc = -R_Glc = q_o2 / 6 + q_gly`` is the positive glucose consumption rate.
    """
    o2 = max(0.0, c_o2)
    glc = max(0.0, c_glc)

    denom_o2 = kin.km_o2_mM + o2
    m_o2 = o2 / denom_o2
    dm_o2 = kin.km_o2_mM / (denom_o2 * denom_o2)

    denom_gox = kin.km_glc_ox_mM + glc
    m_gox = glc / denom_gox
    dm_gox = kin.km_glc_ox_mM / (denom_gox * denom_gox)

    denom_ggly = kin.km_glc_gly_mM + glc
    m_ggly = glc / denom_ggly
    dm_ggly = kin.km_glc_gly_mM / (denom_ggly * denom_ggly)

    denom_p = kin.kp_o2_mM + o2
    pasteur_rate = kin.v_gly_aerobic_mM_s + kin.v_gly_pasteur_mM_s * (kin.kp_o2_mM / denom_p)
    dpasteur_do2 = -kin.v_gly_pasteur_mM_s * kin.kp_o2_mM / (denom_p * denom_p)

    q_o2 = kin.vmax_o2_mM_s * m_o2 * m_gox
    q_gly = pasteur_rate * m_ggly

    dq_o2_do2 = kin.vmax_o2_mM_s * dm_o2 * m_gox
    dq_o2_dglc = kin.vmax_o2_mM_s * m_o2 * dm_gox

    dnglc_do2 = (dq_o2_do2 / 6.0) + dpasteur_do2 * m_ggly
    dnglc_dglc = (dq_o2_dglc / 6.0) + pasteur_rate * dm_ggly
    return q_o2, q_gly, dq_o2_do2, dq_o2_dglc, dnglc_do2, dnglc_dglc


def _build_fvm_mesh(
    r_inner_m: float,
    r_outer_m: float,
    n_cells: int,
    geometry: int,
) -> tuple[list[float], list[float], list[float], float]:
    """Build exact vertex-centered conservative FVM mesh.

    Returns ``(r_nodes, face_areas, volumes, h)`` where:
    * ``r_nodes`` has length ``n_cells + 1`` on ``[r_inner_m, r_outer_m]``.
    * ``face_areas`` has length ``n_cells`` at midpoints ``r_{i+1/2}``.
    * ``volumes`` has length ``n_cells + 1`` with exact integrated control volumes
      ``V_i = (omega_g / (g+1)) * (r_{i+1/2}^{g+1} - r_{i-1/2}^{g+1})``.
    """
    if isinstance(geometry, bool) or geometry not in (0, 1, 2):
        raise InputError(f"geometry must be 0 (slab), 1 (cylinder), or 2 (sphere): {geometry!r}")
    if isinstance(n_cells, bool) or not isinstance(n_cells, int) or n_cells < 4 or n_cells > 4096:
        raise InputError(f"n_cells must be an integer in [4, 4096]: {n_cells!r}")
    rin = _validate_finite_float(r_inner_m, "r_inner_m", nonneg=True, max_abs=1.0)
    rout = _validate_finite_float(r_outer_m, "r_outer_m", positive=True, max_abs=1.0)
    if rout <= rin:
        raise InputError(f"r_outer_m ({rout}) must exceed r_inner_m ({rin})")

    omega = 1.0 if geometry == 0 else (2.0 * math.pi if geometry == 1 else 4.0 * math.pi)
    h = (rout - rin) / n_cells
    r_nodes = [rin + i * h for i in range(n_cells + 1)]
    r_nodes[-1] = rout
    r_faces = [0.5 * (r_nodes[i] + r_nodes[i + 1]) for i in range(n_cells)]
    face_areas = [omega * (rf ** geometry) for rf in r_faces]

    gp1 = geometry + 1
    coeff = omega / gp1
    volumes: list[float] = []
    for i in range(n_cells + 1):
        r_left = rin if i == 0 else r_faces[i - 1]
        r_right = rout if i == n_cells else r_faces[i]
        volumes.append(coeff * ((r_right ** gp1) - (r_left ** gp1)))
    return r_nodes, face_areas, volumes, h


def _thomas_scalar(
    lower: list[float],
    diag: list[float],
    upper: list[float],
    rhs: list[float],
) -> list[float]:
    """Exact scalar tridiagonal Thomas algorithm (non-mutating)."""
    n = len(diag)
    c_star = [0.0] * n
    d_star = [0.0] * n

    b0 = diag[0]
    if abs(b0) <= 1e-300:
        raise InputError("Zero pivot in scalar Thomas solver at index 0")
    c_star[0] = upper[0] / b0 if n > 1 else 0.0
    d_star[0] = rhs[0] / b0

    for i in range(1, n):
        denom = diag[i] - lower[i] * c_star[i - 1]
        if abs(denom) <= 1e-300:
            raise InputError(f"Zero pivot in scalar Thomas solver at index {i}")
        inv_d = 1.0 / denom
        c_star[i] = upper[i] * inv_d if i < n - 1 else 0.0
        d_star[i] = (rhs[i] - lower[i] * d_star[i - 1]) * inv_d

    x = [0.0] * n
    x[n - 1] = d_star[n - 1]
    for i in range(n - 2, -1, -1):
        x[i] = d_star[i] - c_star[i] * x[i + 1]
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
    """Exact 2x2 block-tridiagonal Thomas solver with diagonal off-diagonal blocks.

    Solves ``A_i x_{i-1} + D_i x_i + C_i x_{i+1} = r_i`` where ``A_i = diag(a0[i], a1[i])``,
    ``C_i = diag(c0[i], c1[i])``, and ``D_i = [[d00[i], d01[i]], [d10[i], d11[i]]]``.
    """
    n = len(d00)
    # Forward elimination: store U_i = M_i^{-1} C_i (2x2) and y_i = M_i^{-1} (r_i - A_i y_{i-1})
    u00 = [0.0] * n
    u01 = [0.0] * n
    u10 = [0.0] * n
    u11 = [0.0] * n
    y0 = [0.0] * n
    y1 = [0.0] * n

    for i in range(n):
        if i == 0:
            m00, m01, m10, m11 = d00[0], d01[0], d10[0], d11[0]
            b0, b1 = r0[0], r1[0]
        else:
            ai0, ai1 = a0[i], a1[i]
            m00 = d00[i] - ai0 * u00[i - 1]
            m01 = d01[i] - ai0 * u01[i - 1]
            m10 = d10[i] - ai1 * u10[i - 1]
            m11 = d11[i] - ai1 * u11[i - 1]
            b0 = r0[i] - ai0 * y0[i - 1]
            b1 = r1[i] - ai1 * y1[i - 1]

        det = m00 * m11 - m01 * m10
        if abs(det) <= 1e-300 or not math.isfinite(det):
            raise InputError(f"Singular 2x2 block pivot at node {i} (det={det!r})")
        inv_det = 1.0 / det
        im00 = m11 * inv_det
        im01 = -m01 * inv_det
        im10 = -m10 * inv_det
        im11 = m00 * inv_det

        y0[i] = im00 * b0 + im01 * b1
        y1[i] = im10 * b0 + im11 * b1

        if i < n - 1:
            ci0, ci1 = c0[i], c1[i]
            u00[i] = im00 * ci0
            u01[i] = im01 * ci1
            u10[i] = im10 * ci0
            u11[i] = im11 * ci1

    x0 = [0.0] * n
    x1 = [0.0] * n
    x0[n - 1] = y0[n - 1]
    x1[n - 1] = y1[n - 1]
    for i in range(n - 2, -1, -1):
        xn0 = x0[i + 1]
        xn1 = x1[i + 1]
        x0[i] = y0[i] - (u00[i] * xn0 + u01[i] * xn1)
        x1[i] = y1[i] - (u10[i] * xn0 + u11[i] * xn1)
    return x0, x1


def _parse_robin_km(
    bc_type: str,
    k_mass_m_s: float | tuple[float, float, float, float] | None,
) -> tuple[float, float, float, float] | None:
    if bc_type not in ("dirichlet", "robin"):
        raise InputError(f"bc_type must be 'dirichlet' or 'robin': {bc_type!r}")
    if bc_type == "dirichlet":
        return None
    if k_mass_m_s is None:
        raise InputError("bc_type='robin' requires positive k_mass_m_s")
    if isinstance(k_mass_m_s, (list, tuple)):
        if len(k_mass_m_s) != 4:
            raise InputError(f"k_mass_m_s tuple must have length 4, got {len(k_mass_m_s)}")
        return (
            _validate_finite_float(k_mass_m_s[0], "k_mass_m_s[0]", positive=True, max_abs=1e3),
            _validate_finite_float(k_mass_m_s[1], "k_mass_m_s[1]", positive=True, max_abs=1e3),
            _validate_finite_float(k_mass_m_s[2], "k_mass_m_s[2]", positive=True, max_abs=1e3),
            _validate_finite_float(k_mass_m_s[3], "k_mass_m_s[3]", positive=True, max_abs=1e3),
        )
    km = _validate_finite_float(k_mass_m_s, "k_mass_m_s", positive=True, max_abs=1e3)
    return (km, km, km, km)


def _solve_scalar_perturbation(
    *,
    diffusivity: float,
    face_areas: list[float],
    volumes: list[float],
    h: float,
    source_rates: list[float],
    bc_index: int,
    bc_area: float,
    km_robin: float | None,
) -> list[float]:
    """Solve ``L (delta_c) = V * R`` in excess perturbation form ``delta_c = c - c_bath``."""
    n_nodes = len(volumes)
    n_cells = n_nodes - 1
    k_faces = [diffusivity * face_areas[i] / h for i in range(n_cells)]

    lower = [0.0] * n_nodes
    diag = [0.0] * n_nodes
    upper = [0.0] * n_nodes
    rhs = [0.0] * n_nodes

    for i in range(n_nodes):
        if km_robin is None and i == bc_index:
            diag[i] = 1.0
            rhs[i] = 0.0
            continue
        kl = k_faces[i - 1] if i > 0 else 0.0
        kr = k_faces[i] if i < n_cells else 0.0
        lower[i] = -kl
        upper[i] = -kr
        d_val = kl + kr
        if km_robin is not None and i == bc_index:
            d_val += bc_area * km_robin
        diag[i] = d_val
        rhs[i] = volumes[i] * source_rates[i]

    return _thomas_scalar(lower, diag, upper, rhs)


def solve_steady_state(
    *,
    r_outer_m: float,
    bath: BathConditions,
    kinetics: ReactionKinetics,
    diffusivities: Diffusivities | None = None,
    geometry: int = 2,
    r_inner_m: float = 0.0,
    n_cells: int = 36,
    bc_type: str = "dirichlet",
    k_mass_m_s: float | tuple[float, float, float, float] | None = None,
    tol: float = 1e-13,
    max_iter: int = 200,
    hypoxia_threshold_mM: float = DEFAULT_O2_HYPOXIA_THRESHOLD_MM,
    _compute_full_ph: bool = True,
    _init_dc: tuple[list[float], list[float]] | None = None,
    _alt_beta_buf: float | None = None,
    _skip_validate: bool = False,
) -> dict:
    """Solve the steady-state 1D coupled 4-species reaction-diffusion PDE via conservative FVM.

    Domain modes:
    * **Avascular solid** (``r_inner_m == 0.0``): symmetry zero-flux at ``r = 0``,
      Dirichlet/Robin bath boundary at ``r = r_outer_m``.
    * **Annular Krogh cylinder** (``r_inner_m > 0.0``, requires ``geometry == 1``):
      Dirichlet/Robin capillary wall at ``r = r_inner_m``, zero-flux at ``r = r_outer_m``.

    Stall rescue: if ``max_iter`` is exhausted before meeting ``tol`` but the best
    iterate satisfies both the tolerance-factor bound
    (``best_res <= max(1000 * tol, 1e-10)``) and the improvement guard
    (``best_res <= 0.1 * raw initial residual`` or ``best_res <= 1e-10``), the
    best iterate is accepted and ``converged`` becomes ``True`` even though the
    residual may then carry up to ``1000 * tol``. The
    ``solver_diagnostics["accepted_best_iterate"]`` and
    ``solver_diagnostics["best_scaled_nonlinear_residual"]`` fields disclose
    that rescue path.
    """
    diffs = diffusivities if diffusivities is not None else Diffusivities()
    if _skip_validate:
        km_tuple = _parse_robin_km(bc_type, k_mass_m_s) if bc_type == "robin" else None
        tol_f = float(tol)
        hypox_thr = float(hypoxia_threshold_mM)
    else:
        bath.validate()
        kinetics.validate()
        diffs.validate()
        km_tuple = _parse_robin_km(bc_type, k_mass_m_s)
        tol_f = _validate_finite_float(tol, "tol", positive=True, max_abs=1e-4)
        if isinstance(max_iter, bool) or not isinstance(max_iter, int) or max_iter < 10:
            raise InputError(f"max_iter must be integer >= 10: {max_iter!r}")
        hypox_thr = _validate_finite_float(hypoxia_threshold_mM, "hypoxia_threshold_mM", nonneg=True, max_abs=1e3)

    annular = r_inner_m > 0.0
    if annular and geometry != 1:
        raise InputError("Annular Krogh cylinder mode (r_inner_m > 0) requires geometry=1 (cylinder)")

    r_nodes, face_areas, volumes, h = _build_fvm_mesh(r_inner_m, r_outer_m, n_cells, geometry)
    n_nodes = n_cells + 1
    omega = 1.0 if geometry == 0 else (2.0 * math.pi if geometry == 1 else 4.0 * math.pi)
    bc_index = 0 if annular else n_cells
    bc_radius = r_inner_m if annular else r_outer_m
    bc_area = omega * (bc_radius ** geometry)
    is_dirichlet = km_tuple is None

    k_o2 = [diffs.d_o2_m2_s * face_areas[i] / h for i in range(n_cells)]
    k_glc = [diffs.d_glc_m2_s * face_areas[i] / h for i in range(n_cells)]

    if _init_dc is not None:
        dc_o2 = list(_init_dc[0])
        dc_glc = list(_init_dc[1])
        if is_dirichlet:
            dc_o2[bc_index] = 0.0
            dc_glc[bc_index] = 0.0
    else:
        dc_o2 = [0.0] * n_nodes
        dc_glc = [0.0] * n_nodes

    # Reaction-timescale PTC initialization
    tau_o2 = (bath.c_o2_mM + kinetics.km_o2_mM) / max(kinetics.vmax_o2_mM_s, 1e-30)
    max_glc_rate = (kinetics.vmax_o2_mM_s / 6.0) + kinetics.v_gly_aerobic_mM_s + kinetics.v_gly_pasteur_mM_s
    tau_glc = (bath.c_glc_mM + kinetics.km_glc_gly_mM) / max(max_glc_rate, 1e-30)
    domain_len = r_outer_m - r_inner_m
    tau_diff = (domain_len * domain_len) / max(diffs.d_o2_m2_s, diffs.d_glc_m2_s)
    dtau = max(1e-6, 0.5 * min(tau_o2, tau_glc, tau_diff))

    scale_o2 = bath.c_o2_mM if bath.c_o2_mM > 1e-3 else 1e-3
    scale_glc = bath.c_glc_mM if bath.c_glc_mM > 1e-3 else 1e-3
    inv_scale_o2 = 1.0 / scale_o2
    inv_scale_glc = 1.0 / scale_glc
    bath_o2 = bath.c_o2_mM
    bath_glc = bath.c_glc_mM
    km0_area = (bc_area * km_tuple[0]) if km_tuple is not None else 0.0
    km1_area = (bc_area * km_tuple[1]) if km_tuple is not None else 0.0
    eps_o2_floor = 1e-12 * scale_o2
    eps_glc_floor = 1e-12 * scale_glc

    def _eval_residual_and_jac(
        do_vec: list[float],
        dg_vec: list[float],
    ) -> tuple[list[float], list[float], list[float], list[float], list[float], list[float], float]:
        ro = [0.0] * n_nodes
        rg = [0.0] * n_nodes
        j00 = [0.0] * n_nodes
        j01 = [0.0] * n_nodes
        j10 = [0.0] * n_nodes
        j11 = [0.0] * n_nodes
        max_scaled = 0.0

        for i in range(n_nodes):
            if is_dirichlet and i == bc_index:
                r0_i = do_vec[i]
                r1_i = dg_vec[i]
                ro[i] = r0_i
                rg[i] = r1_i
                j00[i] = 1.0
                j11[i] = 1.0
                s0 = abs(r0_i) * inv_scale_o2
                s1 = abs(r1_i) * inv_scale_glc
                s_val = s0 if s0 > s1 else s1
                if s_val > max_scaled:
                    max_scaled = s_val
                continue

            kl_o = k_o2[i - 1] if i > 0 else 0.0
            kr_o = k_o2[i] if i < n_cells else 0.0
            kl_g = k_glc[i - 1] if i > 0 else 0.0
            kr_g = k_glc[i] if i < n_cells else 0.0
            bo = km0_area if (km_tuple is not None and i == bc_index) else 0.0
            bg = km1_area if (km_tuple is not None and i == bc_index) else 0.0

            do_i = do_vec[i]
            dg_i = dg_vec[i]
            sum_ko = kl_o + kr_o + bo
            sum_kg = kl_g + kr_g + bg
            diff_o = sum_ko * do_i
            if i > 0:
                diff_o -= kl_o * do_vec[i - 1]
            if i < n_cells:
                diff_o -= kr_o * do_vec[i + 1]

            diff_g = sum_kg * dg_i
            if i > 0:
                diff_g -= kl_g * dg_vec[i - 1]
            if i < n_cells:
                diff_g -= kr_g * dg_vec[i + 1]

            co_i = bath_o2 + do_i
            if co_i < 0.0:
                co_i = 0.0
            cg_i = bath_glc + dg_i
            if cg_i < 0.0:
                cg_i = 0.0

            q_o2, q_gly, dqo_do, dqo_dg, dnglc_do, dnglc_dg = _reaction_rates_and_jacobian(
                co_i, cg_i, kinetics
            )
            nglc = (q_o2 / 6.0) + q_gly

            vi = volumes[i]
            r0_i = diff_o + vi * q_o2
            r1_i = diff_g + vi * nglc
            ro[i] = r0_i
            rg[i] = r1_i

            j00[i] = sum_ko + vi * dqo_do
            j01[i] = vi * dqo_dg
            j10[i] = vi * dnglc_do
            j11[i] = sum_kg + vi * dnglc_dg

            ao = abs(do_i)
            if ao < eps_o2_floor:
                ao = eps_o2_floor
            fso = vi * q_o2
            fso2 = sum_ko * ao
            if fso2 > fso:
                fso = fso2
            if fso < 1e-30:
                fso = 1e-30

            ag = abs(dg_i)
            if ag < eps_glc_floor:
                ag = eps_glc_floor
            fsg = vi * nglc
            fsg2 = sum_kg * ag
            if fsg2 > fsg:
                fsg = fsg2
            if fsg < 1e-30:
                fsg = 1e-30

            s0 = abs(r0_i) / fso
            s1 = abs(r1_i) / fsg
            s_val = s0 if s0 > s1 else s1
            if s_val > max_scaled:
                max_scaled = s_val

        return ro, rg, j00, j01, j10, j11, max_scaled

    a0 = [0.0] * n_nodes
    a1 = [0.0] * n_nodes
    c0 = [0.0] * n_nodes
    c1 = [0.0] * n_nodes
    for i in range(n_nodes):
        if is_dirichlet and i == bc_index:
            continue
        if i > 0:
            a0[i] = -k_o2[i - 1]
            a1[i] = -k_glc[i - 1]
        if i < n_cells:
            c0[i] = -k_o2[i]
            c1[i] = -k_glc[i]

    ro, rg, j00, j01, j10, j11, res_norm = _eval_residual_and_jac(dc_o2, dc_glc)
    init_res = max(res_norm, 1e-12)
    init_res_raw = max(res_norm, 1e-300)
    newton_mode = (_init_dc is not None) or (res_norm < 1e-2 * init_res)
    converged = res_norm <= tol_f
    iters = 0
    best_res = res_norm
    best_dc_o2 = list(dc_o2)
    best_dc_glc = list(dc_glc)
    accepted_best_iterate = False

    for it in range(1, max_iter + 1):
        if converged:
            break
        iters = it

        if not newton_mode and res_norm < 1e-2 * init_res:
            newton_mode = True

        d00 = list(j00)
        d01 = list(j01)
        d10 = list(j10)
        d11 = list(j11)
        if not newton_mode:
            inv_dtau = 1.0 / dtau
            for i in range(n_nodes):
                if is_dirichlet and i == bc_index:
                    continue
                m_i = volumes[i] * inv_dtau
                d00[i] += m_i
                d11[i] += m_i

        rhs0 = [-v for v in ro]
        rhs1 = [-v for v in rg]
        do2, dglc = _block2_thomas(a0, a1, d00, d01, d10, d11, c0, c1, rhs0, rhs1)

        # Fraction-to-boundary positivity damping on c_s = bath + dc_s >= 0
        gamma = 0.99 if newton_mode else 0.95
        alpha_max = 1.0
        neg_bath_o2 = -bath_o2
        neg_bath_glc = -bath_glc
        for i in range(n_nodes):
            if is_dirichlet and i == bc_index:
                continue
            co_i = bath_o2 + dc_o2[i]
            if co_i < 0.0:
                co_i = 0.0
            cg_i = bath_glc + dc_glc[i]
            if cg_i < 0.0:
                cg_i = 0.0
            do2_i = do2[i]
            if do2_i < 0.0 and co_i > 0.0:
                lim = -gamma * co_i / do2_i
                if lim < alpha_max:
                    alpha_max = lim
            dglc_i = dglc[i]
            if dglc_i < 0.0 and cg_i > 0.0:
                lim = -gamma * cg_i / dglc_i
                if lim < alpha_max:
                    alpha_max = lim
        alpha = 1e-6 if alpha_max < 1e-6 else (1.0 if alpha_max > 1.0 else alpha_max)

        accepted = False
        if newton_mode:
            trial_alpha = alpha
            step_rel_lim = tol_f * 10.0 if tol_f * 10.0 > 1e-12 else 1e-12
            for _ in range(10):
                cand_do = [0.0] * n_nodes
                cand_dg = [0.0] * n_nodes
                for i in range(n_nodes):
                    if is_dirichlet and i == bc_index:
                        continue
                    vo = dc_o2[i] + trial_alpha * do2[i]
                    cand_do[i] = neg_bath_o2 if vo < neg_bath_o2 else vo
                    vg = dc_glc[i] + trial_alpha * dglc[i]
                    cand_dg[i] = neg_bath_glc if vg < neg_bath_glc else vg
                n_ro, n_rg, n_j00, n_j01, n_j10, n_j11, n_res = _eval_residual_and_jac(cand_do, cand_dg)
                if n_res <= (1.0 - 1e-4 * trial_alpha) * res_norm or n_res <= tol_f:
                    step_rel = 0.0
                    for i in range(n_nodes):
                        s0 = abs(cand_do[i] - dc_o2[i]) * inv_scale_o2
                        if s0 > step_rel:
                            step_rel = s0
                        s1 = abs(cand_dg[i] - dc_glc[i]) * inv_scale_glc
                        if s1 > step_rel:
                            step_rel = s1
                    dc_o2, dc_glc = cand_do, cand_dg
                    ro, rg, j00, j01, j10, j11, res_norm = n_ro, n_rg, n_j00, n_j01, n_j10, n_j11, n_res
                    if res_norm < best_res:
                        best_res = res_norm
                        best_dc_o2 = list(dc_o2)
                        best_dc_glc = list(dc_glc)
                    accepted = True
                    if res_norm <= tol_f and step_rel <= step_rel_lim:
                        converged = True
                    break
                trial_alpha *= 0.5
            if not accepted:
                newton_mode = False
                dtau = max(1e-6, 0.25 * min(tau_o2, tau_glc, tau_diff))
        else:
            cand_do = [0.0] * n_nodes
            cand_dg = [0.0] * n_nodes
            for i in range(n_nodes):
                if is_dirichlet and i == bc_index:
                    continue
                vo = dc_o2[i] + alpha * do2[i]
                cand_do[i] = neg_bath_o2 if vo < neg_bath_o2 else vo
                vg = dc_glc[i] + alpha * dglc[i]
                cand_dg[i] = neg_bath_glc if vg < neg_bath_glc else vg
            n_ro, n_rg, n_j00, n_j01, n_j10, n_j11, n_res = _eval_residual_and_jac(cand_do, cand_dg)
            prev_res = res_norm
            dc_o2, dc_glc = cand_do, cand_dg
            ro, rg, j00, j01, j10, j11, res_norm = n_ro, n_rg, n_j00, n_j01, n_j10, n_j11, n_res
            if res_norm < best_res:
                best_res = res_norm
                best_dc_o2 = list(dc_o2)
                best_dc_glc = list(dc_glc)
            if res_norm <= tol_f:
                converged = True
            else:
                if alpha < 0.25 or n_res > 1.05 * prev_res:
                    dtau = max(1e-6, 0.5 * dtau)
                else:
                    ratio = prev_res / max(n_res, 1e-30)
                    dtau = min(1e12, dtau * min(10.0, max(1.5, 2.0 * ratio)))

    if not converged:
        if best_res <= max(_SOLVER_STALL_TOL_FACTOR * tol_f, _SOLVER_STALL_ABS_FLOOR) and (
            best_res <= _SOLVER_STALL_REL_IMPROVEMENT * init_res_raw
            or best_res <= _SOLVER_STALL_ABS_FLOOR
        ):
            dc_o2 = best_dc_o2
            dc_glc = best_dc_glc
            res_norm = best_res
            converged = True
            accepted_best_iterate = True
        else:
            raise InputError(
                f"Steady-state (O2, Glc) FVM solver did not converge in {max_iter} iterations "
                f"(scaled residual={res_norm:.3e}, best scaled residual={best_res:.3e})"
            )

    c_o2 = [max(0.0, bath.c_o2_mM + d) for d in dc_o2]
    c_glc = [max(0.0, bath.c_glc_mM + d) for d in dc_glc]

    # Exact reaction arrays at final accepted (converged or best-iterate) (O2, Glc)
    r_o2_arr: list[float] = []
    r_glc_arr: list[float] = []
    r_lac_arr: list[float] = []
    r_co2_arr: list[float] = []
    for i in range(n_nodes):
        q_o2, q_gly, _, _, _, _ = _reaction_rates_and_jacobian(c_o2[i], c_glc[i], kinetics)
        r_o2_arr.append(-q_o2)
        r_glc_arr.append(-((q_o2 / 6.0) + q_gly))
        r_lac = 2.0 * q_gly
        r_lac_arr.append(r_lac)
        r_co2_arr.append(kinetics.rq_ox * q_o2 + kinetics.beta_buf * r_lac)

    # One exact scalar Thomas pass each for Lac and CO2 in excess perturbation form
    dc_lac = _solve_scalar_perturbation(
        diffusivity=diffs.d_lac_m2_s,
        face_areas=face_areas,
        volumes=volumes,
        h=h,
        source_rates=r_lac_arr,
        bc_index=bc_index,
        bc_area=bc_area,
        km_robin=None if km_tuple is None else km_tuple[2],
    )
    dc_co2 = _solve_scalar_perturbation(
        diffusivity=diffs.d_co2_m2_s,
        face_areas=face_areas,
        volumes=volumes,
        h=h,
        source_rates=r_co2_arr,
        bc_index=bc_index,
        bc_area=bc_area,
        km_robin=None if km_tuple is None else km_tuple[3],
    )
    c_lac = [bath.c_lac_mM + d for d in dc_lac]
    c_co2 = [bath.c_co2_mM + d for d in dc_co2]

    # Local Davenport pH profile (or extreme node only when invoked from fast batch root-finder)
    ph_profile: list[float] = []
    max_ph_res = 0.0
    idx_ext = (n_nodes - 1) if annular else 0
    if _compute_full_ph:
        for i in range(n_nodes):
            ph_i, res_i = solve_davenport_ph(
                c_co2[i],
                dc_lac[i],
                hco3_bath_mM=bath.hco3_bath_mM,
                ph_bath=bath.ph_bath,
                beta_nb_mM_per_pH=bath.beta_nb_mM_per_pH,
                pk1_prime=bath.pk1_prime,
            )
            ph_profile.append(ph_i)
            if res_i > max_ph_res:
                max_ph_res = res_i
    else:
        ph_ext, res_ext = solve_davenport_ph(
            c_co2[idx_ext],
            dc_lac[idx_ext],
            hco3_bath_mM=bath.hco3_bath_mM,
            ph_bath=bath.ph_bath,
            beta_nb_mM_per_pH=bath.beta_nb_mM_per_pH,
            pk1_prime=bath.pk1_prime,
        )
        ph_profile = [ph_ext] * n_nodes
        max_ph_res = res_ext

    min_ph_alt: float | None = None
    if _alt_beta_buf is not None:
        r_co2_alt = [
            -kinetics.rq_ox * r_o2_arr[i] + _alt_beta_buf * r_lac_arr[i]
            for i in range(n_nodes)
        ]
        dc_co2_alt = _solve_scalar_perturbation(
            diffusivity=diffs.d_co2_m2_s,
            face_areas=face_areas,
            volumes=volumes,
            h=h,
            source_rates=r_co2_alt,
            bc_index=bc_index,
            bc_area=bc_area,
            km_robin=None if km_tuple is None else km_tuple[3],
        )
        min_ph_alt, _ = solve_davenport_ph(
            bath.c_co2_mM + dc_co2_alt[idx_ext],
            dc_lac[idx_ext],
            hco3_bath_mM=bath.hco3_bath_mM,
            ph_bath=bath.ph_bath,
            beta_nb_mM_per_pH=bath.beta_nb_mM_per_pH,
            pk1_prime=bath.pk1_prime,
        )

    # Flux accounting: both interior-face flux and total surface uptake/efflux
    # Convention: uptake_in > 0 for O2/Glc entering domain; efflux_out > 0 for Lac/CO2 leaving domain.
    k_lac_face = diffs.d_lac_m2_s * (face_areas[0] if annular else face_areas[-1]) / h
    k_co2_face = diffs.d_co2_m2_s * (face_areas[0] if annular else face_areas[-1]) / h
    k_o2_face = k_o2[0] if annular else k_o2[-1]
    k_glc_face = k_glc[0] if annular else k_glc[-1]

    if annular:
        # Capillary at i = 0; inward diffusive flux across face 1/2 is K_{1/2} * (dc_0 - dc_1)
        phi_o2_face_in = k_o2_face * (dc_o2[0] - dc_o2[1])
        phi_glc_face_in = k_glc_face * (dc_glc[0] - dc_glc[1])
        phi_lac_face_out = k_lac_face * (dc_lac[1] - dc_lac[0])
        phi_co2_face_out = k_co2_face * (dc_co2[1] - dc_co2[0])
    else:
        # Bath at i = N; inward diffusive flux across face N-1/2 is K_{N-1/2} * (dc_N - dc_{N-1})
        phi_o2_face_in = k_o2_face * (dc_o2[-1] - dc_o2[-2])
        phi_glc_face_in = k_glc_face * (dc_glc[-1] - dc_glc[-2])
        phi_lac_face_out = k_lac_face * (dc_lac[-2] - dc_lac[-1])
        phi_co2_face_out = k_co2_face * (dc_co2[-2] - dc_co2[-1])

    if is_dirichlet:
        v_bc = volumes[bc_index]
        phi_o2_total_in = phi_o2_face_in - v_bc * r_o2_arr[bc_index]
        phi_glc_total_in = phi_glc_face_in - v_bc * r_glc_arr[bc_index]
        phi_lac_total_out = phi_lac_face_out + v_bc * r_lac_arr[bc_index]
        phi_co2_total_out = phi_co2_face_out + v_bc * r_co2_arr[bc_index]
    else:
        phi_o2_total_in = -bc_area * km_tuple[0] * dc_o2[bc_index]
        phi_glc_total_in = -bc_area * km_tuple[1] * dc_glc[bc_index]
        phi_lac_total_out = bc_area * km_tuple[2] * dc_lac[bc_index]
        phi_co2_total_out = bc_area * km_tuple[3] * dc_co2[bc_index]

    # Carbon balance checks: 6*Phi_Glc_in == 3*Phi_Lac_out + (Phi_CO2_out - beta_buf*Phi_Lac_out)/RQ_ox
    def _carbon_residual(glc_in: float, lac_out: float, co2_out: float) -> tuple[float, float]:
        lhs = 6.0 * glc_in
        rhs = 3.0 * lac_out + (co2_out - kinetics.beta_buf * lac_out) / kinetics.rq_ox
        abs_res = abs(lhs - rhs)
        scale = max(abs(lhs), abs(rhs), 1e-30)
        return abs_res, abs_res / scale

    c_abs_tot, c_rel_tot = _carbon_residual(phi_glc_total_in, phi_lac_total_out, phi_co2_total_out)
    c_abs_face, c_rel_face = _carbon_residual(phi_glc_face_in, phi_lac_face_out, phi_co2_face_out)

    total_vol = sum(volumes)
    hypoxic_vol = sum(volumes[i] for i in range(n_nodes) if c_o2[i] <= hypox_thr)

    return {
        "geometry": geometry,
        "annular_krogh": annular,
        "bc_type": bc_type,
        "r_inner_m": r_inner_m,
        "r_outer_m": r_outer_m,
        "n_cells": n_cells,
        "r_m": r_nodes,
        "volumes_m3": volumes,
        "total_volume_m3": total_vol,
        "c_o2_mM": c_o2,
        "c_glc_mM": c_glc,
        "c_lac_mM": c_lac,
        "c_co2_mM": c_co2,
        "delta_lac_mM": dc_lac,
        "delta_co2_mM": dc_co2,
        "_dc_o2_mM": dc_o2,
        "_dc_glc_mM": dc_glc,
        "_min_ph_alt": min_ph_alt,
        "ph": ph_profile,
        "min_o2_mM": min(c_o2),
        "min_glc_mM": min(c_glc),
        "max_lac_mM": max(c_lac),
        "max_co2_mM": max(c_co2),
        "min_ph": min(ph_profile),
        "center_o2_mM": c_o2[-1] if annular else c_o2[0],
        "center_glc_mM": c_glc[-1] if annular else c_glc[0],
        "center_lac_mM": c_lac[-1] if annular else c_lac[0],
        "center_ph": ph_profile[-1] if annular else ph_profile[0],
        "hypoxic_volume_fraction": hypoxic_vol / total_vol if total_vol > 0.0 else 0.0,
        "interior_face_fluxes_mol_per_s": {
            "o2_in": phi_o2_face_in,
            "glc_in": phi_glc_face_in,
            "lac_out": phi_lac_face_out,
            "co2_out": phi_co2_face_out,
        },
        "total_surface_fluxes_mol_per_s": {
            "o2_in": phi_o2_total_in,
            "glc_in": phi_glc_total_in,
            "lac_out": phi_lac_total_out,
            "co2_out": phi_co2_total_out,
        },
        "carbon_conservation": {
            "total_surface_abs_residual_mol_per_s": c_abs_tot,
            "total_surface_rel_residual": c_rel_tot,
            "interior_face_abs_residual_mol_per_s": c_abs_face,
            "interior_face_rel_residual": c_rel_face,
        },
        "solver_diagnostics": {
            "converged": converged,
            "iterations": iters,
            "max_scaled_nonlinear_residual": res_norm,
            "accepted_best_iterate": accepted_best_iterate,
            "best_scaled_nonlinear_residual": best_res,
            "max_davenport_ph_residual": max_ph_res,
        },
    }


def find_critical_radius(
    *,
    predicate: Callable[[dict], bool],
    bath: BathConditions,
    kinetics: ReactionKinetics,
    diffusivities: Diffusivities | None = None,
    geometry: int = 2,
    r_inner_m: float = 0.0,
    r_min_m: float = 10e-6,
    r_max_m: float = 5000e-6,
    n_cells: int = 32,
    bc_type: str = "dirichlet",
    k_mass_m_s: float | tuple[float, float, float, float] | None = None,
    tol_rel: float = 1e-4,
    max_bisect: int = 40,
) -> float | None:
    """Bisect for the smallest outer radius ``R in [r_min_m, r_max_m]`` where ``predicate(sol)`` holds.

    Tests ``predicate`` at ``r_max_m`` FIRST and immediately returns ``None`` if
    the threshold is never crossed (e.g., physiological 5.5 mM human glucose
    never reaches ``c_Lac >= 10 mM`` or ``pH <= 7.15`` at any radius).
    """
    r_lo = _validate_finite_float(r_min_m, "r_min_m", positive=True, max_abs=1.0)
    r_hi = _validate_finite_float(r_max_m, "r_max_m", positive=True, max_abs=1.0)
    if r_hi <= r_lo:
        raise InputError(f"r_max_m ({r_hi}) must exceed r_min_m ({r_lo})")
    if r_lo <= r_inner_m:
        raise InputError(f"r_min_m ({r_lo}) must exceed r_inner_m ({r_inner_m})")
    tol_r = _validate_finite_float(tol_rel, "tol_rel", positive=True, max_abs=0.1)

    def _eval_at(radius: float) -> bool:
        sol = solve_steady_state(
            r_outer_m=radius,
            bath=bath,
            kinetics=kinetics,
            diffusivities=diffusivities,
            geometry=geometry,
            r_inner_m=r_inner_m,
            n_cells=n_cells,
            bc_type=bc_type,
            k_mass_m_s=k_mass_m_s,
        )
        return bool(predicate(sol))

    # Mandatory upper-bound pre-check: return None if threshold is never crossed.
    if not _eval_at(r_hi):
        return None
    if _eval_at(r_lo):
        return r_lo

    lo = r_lo
    hi = r_hi
    for _ in range(max_bisect):
        mid = 0.5 * (lo + hi)
        if _eval_at(mid):
            hi = mid
        else:
            lo = mid
        if (hi - lo) <= tol_r * hi:
            break
    return 0.5 * (lo + hi)


def find_critical_radii_four_thresholds(
    *,
    bath: BathConditions,
    kinetics_beta0: ReactionKinetics,
    diffusivities: Diffusivities | None = None,
    geometry: int = 2,
    r_inner_m: float = 0.0,
    r_min_m: float = 10e-6,
    r_max_m: float = 5000e-6,
    n_cells: int = 24,
    bc_type: str = "dirichlet",
    k_mass_m_s: float | tuple[float, float, float, float] | None = None,
    o2_threshold_mM: float = DEFAULT_O2_HYPOXIA_THRESHOLD_MM,
    lac_threshold_mM: float = DEFAULT_LAC_TOXICITY_THRESHOLD_MM,
    ph_threshold: float = DEFAULT_PH_ACIDOSIS_THRESHOLD,
    tol_rel: float = 1e-3,
    r_guesses: tuple[float | None, float | None, float | None, float | None] | None = None,
) -> dict[str, float | None]:
    """Simultaneously locate ``(r_o2, r_lac, r_ph_beta0, r_ph_beta05)`` via shared bracketing & Illinois refinement.

    Shares the coupled ``(O2, Glc, Lac)`` solve across both ``beta_buf in {0.0, 0.5}``
    and tests ``r_max_m`` FIRST so uncrossed thresholds return ``None`` immediately.
    """
    bath.validate()
    kinetics_beta0.validate()
    if kinetics_beta0.beta_buf != 0.0:
        raise InputError(
            f"find_critical_radii_four_thresholds requires kinetics_beta0.beta_buf == 0.0, "
            f"got {kinetics_beta0.beta_buf!r}"
        )
    diffs = diffusivities if diffusivities is not None else Diffusivities()
    diffs.validate()
    km_tuple = _parse_robin_km(bc_type, k_mass_m_s)
    r_lo = _validate_finite_float(r_min_m, "r_min_m", positive=True, max_abs=1.0)
    r_hi = _validate_finite_float(r_max_m, "r_max_m", positive=True, max_abs=1.0)
    if r_hi <= r_lo:
        raise InputError(f"r_max_m ({r_hi}) must exceed r_min_m ({r_lo})")
    if r_lo <= r_inner_m:
        raise InputError(f"r_min_m ({r_lo}) must exceed r_inner_m ({r_inner_m})")
    tol_r = _validate_finite_float(tol_rel, "tol_rel", positive=True, max_abs=0.1)

    annular = r_inner_m > 0.0
    omega = 1.0 if geometry == 0 else (2.0 * math.pi if geometry == 1 else 4.0 * math.pi)
    cache: dict[float, tuple[float, float, float, float]] = {}
    state_cache: dict[float, tuple[list[float], list[float]]] = {}

    def _eval_four(radius: float) -> tuple[float, float, float, float]:
        """Return signed excess ``(g_o2, g_lac, g_ph0, g_ph05)`` positive when threshold is breached."""
        cached = cache.get(radius)
        if cached is not None:
            return cached
        # Warm-start from closest cached radius when within 2.5x to cut Newton iterations ~3x
        init_dc = None
        if state_cache:
            nearest_r = min(state_cache, key=lambda rr: abs(math.log(rr / radius)))
            if abs(math.log(nearest_r / radius)) <= 0.92:
                init_dc = state_cache[nearest_r]
        sol = solve_steady_state(
            r_outer_m=radius,
            bath=bath,
            kinetics=kinetics_beta0,
            diffusivities=diffs,
            geometry=geometry,
            r_inner_m=r_inner_m,
            n_cells=n_cells,
            bc_type=bc_type,
            k_mass_m_s=k_mass_m_s,
            tol=1e-7,
            _compute_full_ph=False,
            _init_dc=init_dc,
            _alt_beta_buf=0.5,
            _skip_validate=True,
        )
        state_cache[radius] = (sol["_dc_o2_mM"], sol["_dc_glc_mM"])
        ph05_ext = float(sol["_min_ph_alt"])
        # Signed monotone responses (positive => breached; smooth for fast secant convergence)
        g_o2 = math.log(max(o2_threshold_mM, 1e-18)) - math.log(max(sol["min_o2_mM"], 1e-18))
        g_lac = sol["max_lac_mM"] - lac_threshold_mM
        g_ph0 = ph_threshold - sol["min_ph"]
        g_ph05 = ph_threshold - ph05_ext
        out = (g_o2, g_lac, g_ph0, g_ph05)
        cache[radius] = out
        return out

    # Step 1: Test r_max FIRST when no scaled guesses are supplied (or lazily only if needed).
    # For any threshold whose scaled guess is None (uncrossed at nominal) or fails to bracket,
    # we ALWAYS verify against r_max_m before returning None.
    v_hi_box: list[tuple[float, float, float, float] | None] = [None]

    def _get_v_hi() -> tuple[float, float, float, float]:
        if v_hi_box[0] is None:
            v_hi_box[0] = _eval_four(r_hi)
        return v_hi_box[0]

    if r_guesses is None:
        v_hi_init = _get_v_hi()
        if all(v < 0.0 for v in v_hi_init):
            return {"r_o2_m": None, "r_lac_m": None, "r_ph_beta0_m": None, "r_ph_beta05_m": None}

    # Physics-informed analytic guesses keep total solves minimal (~6-10 per regime/preset)
    v_o2_eff = max(kinetics_beta0.vmax_o2_mM_s, 1e-12)
    r_guess_o2 = math.sqrt(max(2.0 * (geometry + 1) * diffs.d_o2_m2_s * max(bath.c_o2_mM, 1e-6) / v_o2_eff, 1e-12))
    v_gly_eff = max(kinetics_beta0.v_gly_aerobic_mM_s + 0.5 * kinetics_beta0.v_gly_pasteur_mM_s, 1e-12)
    r_guess_lac = math.sqrt(
        max(2.0 * (geometry + 1) * diffs.d_lac_m2_s * max(lac_threshold_mM - bath.c_lac_mM, 0.5) / (2.0 * v_gly_eff), 1e-12)
    )

    def _refine_with_guess(idx: int, r_guess: float, supplied_guess: float | None) -> float | None:
        if r_guesses is None:
            if _get_v_hi()[idx] < 0.0:
                return None
        elif supplied_guess is None:
            if _get_v_hi()[idx] < 0.0:
                return None

        evaluated = sorted(cache.items(), key=lambda kv: kv[0])
        lo_r, lo_f, found_lo = r_lo, -1.0, False
        hi_r, hi_f, found_hi = r_hi, 0.0, False
        for rr, vals in evaluated:
            fv = vals[idx]
            if fv < 0.0 and rr >= lo_r:
                lo_r, lo_f, found_lo = rr, fv, True
            elif fv >= 0.0 and (not found_hi or rr <= hi_r):
                hi_r, hi_f, found_hi = rr, fv, True

        # Probe analytic/scaled guess and tight local multiplier to bracket immediately
        if r_lo < r_guess < r_hi and (not found_lo or not found_hi or (hi_r - lo_r) > 0.25 * hi_r):
            upper_lim = (hi_r * 0.99) if found_hi else (r_hi * 0.99)
            lower_lim = (lo_r * 1.01) if found_lo else r_lo
            g_clamped = min(max(r_guess, lower_lim), upper_lim)
            if lower_lim <= g_clamped <= upper_lim and r_lo < g_clamped < r_hi:
                fv = _eval_four(g_clamped)[idx]
                if fv < 0.0:
                    lo_r, lo_f, found_lo = g_clamped, fv, True
                    tight_up = 1.0 + max(0.4 * tol_r, 1e-5)
                    for mult in ((tight_up, 1.12) if supplied_guess is not None else (1.25,)):
                        g_hi = min(g_clamped * mult, upper_lim)
                        if g_hi > lo_r and g_hi < r_hi:
                            fv2 = _eval_four(g_hi)[idx]
                            if fv2 >= 0.0:
                                hi_r, hi_f, found_hi = g_hi, fv2, True
                                break
                            lo_r, lo_f = g_hi, fv2
                else:
                    hi_r, hi_f, found_hi = g_clamped, fv, True
                    tight_dn = 1.0 - max(0.4 * tol_r, 1e-5)
                    for mult in ((tight_dn, 0.88) if supplied_guess is not None else (0.78,)):
                        g_lo = max(g_clamped * mult, lower_lim)
                        if r_lo < g_lo < hi_r:
                            fv2 = _eval_four(g_lo)[idx]
                            if fv2 < 0.0:
                                lo_r, lo_f, found_lo = g_lo, fv2, True
                                break
                            hi_r, hi_f = g_lo, fv2

        if not found_hi:
            v_hi_now = _get_v_hi()
            if v_hi_now[idx] < 0.0:
                return None
            hi_r, hi_f, found_hi = r_hi, v_hi_now[idx], True

        if not found_lo:
            v_lo = _eval_four(r_lo)
            if v_lo[idx] >= 0.0:
                return r_lo
            lo_r, lo_f = r_lo, v_lo[idx]

        # Safeguarded Illinois secant-bisection in log-radius
        last_side = 0
        for _ in range(24):
            if (hi_r - lo_r) <= tol_r * hi_r:
                break
            use_secant = (hi_f - lo_f) > 1e-12 and abs(hi_f) < 25.0 and abs(lo_f) < 25.0
            if use_secant:
                w = -lo_f / (hi_f - lo_f)
                w = min(max(w, 0.02), 0.98)
                mid_r = math.exp(math.log(lo_r) + w * (math.log(hi_r) - math.log(lo_r)))
            else:
                mid_r = 0.5 * (lo_r + hi_r)
            mid_f = _eval_four(mid_r)[idx]
            if mid_f >= 0.0:
                hi_r, hi_f = mid_r, mid_f
                if last_side == 1:
                    lo_f *= 0.5
                last_side = 1
            else:
                lo_r, lo_f = mid_r, mid_f
                if last_side == -1:
                    hi_f *= 0.5
                last_side = -1
        return 0.5 * (lo_r + hi_r)

    s0 = None if r_guesses is None else r_guesses[0]
    s1 = None if r_guesses is None else r_guesses[1]
    s2 = None if r_guesses is None else r_guesses[2]
    s3 = None if r_guesses is None else r_guesses[3]
    r_o2_res = _refine_with_guess(0, s0 if s0 is not None else r_guess_o2, s0)
    r_lac_res = _refine_with_guess(1, s1 if s1 is not None else r_guess_lac, s1)
    g2 = s2 if s2 is not None else ((1.12 * r_lac_res) if r_lac_res is not None else r_guess_lac)
    r_ph0_res = _refine_with_guess(2, g2, s2)
    g3 = s3 if s3 is not None else ((0.60 * r_lac_res) if r_lac_res is not None else (0.60 * r_guess_lac))
    r_ph05_res = _refine_with_guess(3, g3, s3)
    return {
        "r_o2_m": r_o2_res,
        "r_lac_m": r_lac_res,
        "r_ph_beta0_m": r_ph0_res,
        "r_ph_beta05_m": r_ph05_res,
    }


def solve_transient(
    *,
    r_outer_m: float,
    dt_s: float,
    n_steps: int,
    bath: BathConditions,
    kinetics: ReactionKinetics,
    diffusivities: Diffusivities | None = None,
    geometry: int = 2,
    r_inner_m: float = 0.0,
    n_cells: int = 32,
    theta: float = 1.0,
    bc_type: str = "dirichlet",
    k_mass_m_s: float | tuple[float, float, float, float] | None = None,
    initial_state: dict[str, list[float]] | None = None,
    tol: float = 1e-12,
) -> dict:
    """Theta-method transient 1D coupled 4-species conservative FVM solver.

    * ``theta = 1.0`` (default): Backward Euler, unconditionally monotone and
      positivity-preserving on stiff anoxic fronts.
    * ``theta = 0.5``: Crank-Nicolson, second-order ``O(dt^2)`` accurate in time.
    """
    bath.validate()
    kinetics.validate()
    diffs = diffusivities if diffusivities is not None else Diffusivities()
    diffs.validate()
    km_tuple = _parse_robin_km(bc_type, k_mass_m_s)
    dt = _validate_finite_float(dt_s, "dt_s", positive=True, max_abs=1e7)
    th = _validate_finite_float(theta, "theta", positive=True, max_abs=1.0)
    if th < 0.5 or th > 1.0:
        raise InputError(f"theta must lie in [0.5, 1.0]: {theta!r}")
    tol_f = _validate_finite_float(tol, "tol", positive=True, max_abs=1e-2)
    if isinstance(n_steps, bool) or not isinstance(n_steps, int) or n_steps < 1 or n_steps > 50_000:
        raise InputError(f"n_steps must be integer in [1, 50000]: {n_steps!r}")
    annular = r_inner_m > 0.0
    if annular and geometry != 1:
        raise InputError("Annular Krogh cylinder mode requires geometry=1")

    r_nodes, face_areas, volumes, h = _build_fvm_mesh(r_inner_m, r_outer_m, n_cells, geometry)
    n_nodes = n_cells + 1
    omega = 1.0 if geometry == 0 else (2.0 * math.pi if geometry == 1 else 4.0 * math.pi)
    bc_index = 0 if annular else n_cells
    bc_radius = r_inner_m if annular else r_outer_m
    bc_area = omega * (bc_radius ** geometry)
    is_dirichlet = km_tuple is None

    def _init_vec(key: str, default_val: float) -> list[float]:
        if initial_state is not None and key in initial_state:
            vec = initial_state[key]
            if not isinstance(vec, (list, tuple)) or len(vec) != n_nodes:
                raise InputError(f"initial_state[{key!r}] must have length {n_nodes}")
            return [_validate_finite_float(v, f"initial_state[{key!r}]", nonneg=True, max_abs=1e4) for v in vec]
        return [default_val] * n_nodes

    c_o2 = _init_vec("c_o2_mM", bath.c_o2_mM)
    c_glc = _init_vec("c_glc_mM", bath.c_glc_mM)
    c_lac = _init_vec("c_lac_mM", bath.c_lac_mM)
    c_co2 = _init_vec("c_co2_mM", bath.c_co2_mM)

    k_o2 = [diffs.d_o2_m2_s * face_areas[i] / h for i in range(n_cells)]
    k_glc = [diffs.d_glc_m2_s * face_areas[i] / h for i in range(n_cells)]
    k_lac = [diffs.d_lac_m2_s * face_areas[i] / h for i in range(n_cells)]
    k_co2 = [diffs.d_co2_m2_s * face_areas[i] / h for i in range(n_cells)]

    inv_dt = 1.0 / dt
    om_th = 1.0 - th
    scale_o2 = max(bath.c_o2_mM, max(c_o2), 1e-3)
    scale_glc = max(bath.c_glc_mM, max(c_glc), 1e-3)

    a0 = [0.0] * n_nodes
    a1 = [0.0] * n_nodes
    c0 = [0.0] * n_nodes
    c1 = [0.0] * n_nodes
    for i in range(n_nodes):
        if is_dirichlet and i == bc_index:
            continue
        if i > 0:
            a0[i] = -th * k_o2[i - 1]
            a1[i] = -th * k_glc[i - 1]
        if i < n_cells:
            c0[i] = -th * k_o2[i]
            c1[i] = -th * k_glc[i]

    def _diff_op(vec: list[float], kf: list[float], bath_val: float, km_val: float | None) -> list[float]:
        out = [0.0] * n_nodes
        for i in range(n_nodes):
            kl = kf[i - 1] if i > 0 else 0.0
            kr = kf[i] if i < n_cells else 0.0
            b = (bc_area * km_val) if (km_val is not None and i == bc_index) else 0.0
            val = (kl + kr + b) * vec[i] - b * bath_val
            if i > 0:
                val -= kl * vec[i - 1]
            if i < n_cells:
                val -= kr * vec[i + 1]
            out[i] = val
        return out

    times_s = [0.0]
    min_o2_trace = [min(c_o2)]
    center_o2_trace = [c_o2[-1] if annular else c_o2[0]]
    max_lac_trace = [max(c_lac)]
    min_all_c_o2 = min(c_o2)
    min_all_c_glc = min(c_glc)

    for step in range(1, n_steps + 1):
        # Old-step explicit contributions
        l_o2_old = _diff_op(c_o2, k_o2, bath.c_o2_mM, None if km_tuple is None else km_tuple[0])
        l_glc_old = _diff_op(c_glc, k_glc, bath.c_glc_mM, None if km_tuple is None else km_tuple[1])
        q_o2_old = [0.0] * n_nodes
        q_gly_old = [0.0] * n_nodes
        for i in range(n_nodes):
            qo, qg, _, _, _, _ = _reaction_rates_and_jacobian(c_o2[i], c_glc[i], kinetics)
            q_o2_old[i] = qo
            q_gly_old[i] = qg

        uo = list(c_o2)
        ug = list(c_glc)
        if is_dirichlet:
            uo[bc_index] = bath.c_o2_mM
            ug[bc_index] = bath.c_glc_mM

        pure_diffusion = (
            kinetics.vmax_o2_mM_s == 0.0
            and kinetics.v_gly_aerobic_mM_s == 0.0
            and kinetics.v_gly_pasteur_mM_s == 0.0
        )

        # Newton solve for (uo, ug) at step n+1 (single exact pass if pure_diffusion)
        step_converged = False
        for _ in range(40):
            l_o2_new = _diff_op(uo, k_o2, bath.c_o2_mM, None if km_tuple is None else km_tuple[0])
            l_glc_new = _diff_op(ug, k_glc, bath.c_glc_mM, None if km_tuple is None else km_tuple[1])
            ro = [0.0] * n_nodes
            rg = [0.0] * n_nodes
            d00 = [0.0] * n_nodes
            d01 = [0.0] * n_nodes
            d10 = [0.0] * n_nodes
            d11 = [0.0] * n_nodes
            max_err = 0.0

            for i in range(n_nodes):
                if is_dirichlet and i == bc_index:
                    ro[i] = uo[i] - bath.c_o2_mM
                    rg[i] = ug[i] - bath.c_glc_mM
                    d00[i] = 1.0
                    d11[i] = 1.0
                    continue
                vi = volumes[i]
                qo, qg, dqo_do, dqo_dg, dng_do, dng_dg = _reaction_rates_and_jacobian(uo[i], ug[i], kinetics)
                ng_new = (qo / 6.0) + qg
                ng_old = (q_o2_old[i] / 6.0) + q_gly_old[i]

                ro[i] = vi * inv_dt * (uo[i] - c_o2[i]) + th * (l_o2_new[i] + vi * qo) + om_th * (l_o2_old[i] + vi * q_o2_old[i])
                rg[i] = vi * inv_dt * (ug[i] - c_glc[i]) + th * (l_glc_new[i] + vi * ng_new) + om_th * (l_glc_old[i] + vi * ng_old)

                kl_o = k_o2[i - 1] if i > 0 else 0.0
                kr_o = k_o2[i] if i < n_cells else 0.0
                kl_g = k_glc[i - 1] if i > 0 else 0.0
                kr_g = k_glc[i] if i < n_cells else 0.0
                bo = (bc_area * km_tuple[0]) if (km_tuple is not None and i == bc_index) else 0.0
                bg = (bc_area * km_tuple[1]) if (km_tuple is not None and i == bc_index) else 0.0

                d00[i] = vi * inv_dt + th * (kl_o + kr_o + bo + vi * dqo_do)
                d01[i] = th * vi * dqo_dg
                d10[i] = th * vi * dng_do
                d11[i] = vi * inv_dt + th * (kl_g + kr_g + bg + vi * dng_dg)

                s_i = max(abs(ro[i]) / (max(d00[i], 1e-30) * scale_o2), abs(rg[i]) / (max(d11[i], 1e-30) * scale_glc))
                if s_i > max_err:
                    max_err = s_i

            if max_err <= tol_f:
                step_converged = True
                break
            do2, dglc = _block2_thomas(a0, a1, d00, d01, d10, d11, c0, c1, [-v for v in ro], [-v for v in rg])
            if pure_diffusion:
                for i in range(n_nodes):
                    if is_dirichlet and i == bc_index:
                        uo[i] = bath.c_o2_mM
                        ug[i] = bath.c_glc_mM
                    else:
                        uo[i] = uo[i] + do2[i]
                        ug[i] = ug[i] + dglc[i]
                continue
            alpha = 1.0
            for i in range(n_nodes):
                if is_dirichlet and i == bc_index:
                    continue
                if do2[i] < 0.0 and uo[i] > 0.0:
                    lim = -0.99 * uo[i] / do2[i]
                    if lim < alpha:
                        alpha = lim
                if dglc[i] < 0.0 and ug[i] > 0.0:
                    lim = -0.99 * ug[i] / dglc[i]
                    if lim < alpha:
                        alpha = lim
            for i in range(n_nodes):
                if is_dirichlet and i == bc_index:
                    uo[i] = bath.c_o2_mM
                    ug[i] = bath.c_glc_mM
                else:
                    uo[i] = max(0.0, uo[i] + alpha * do2[i])
                    ug[i] = max(0.0, ug[i] + alpha * dglc[i])

        if not step_converged:
            hint = (
                " (theta < 1.0 Crank-Nicolson is not positivity-preserving when dt exceeds "
                "the local reaction depletion timescale; reduce dt_s or use theta=1.0 Backward Euler)"
                if th < 1.0
                else ""
            )
            raise InputError(f"Transient step {step} failed to converge{hint}")

        # Update Lac and CO2 via exact scalar tridiagonal solves
        r_lac_new = [0.0] * n_nodes
        r_co2_new = [0.0] * n_nodes
        r_lac_old = [2.0 * q_gly_old[i] for i in range(n_nodes)]
        r_co2_old = [kinetics.rq_ox * q_o2_old[i] + kinetics.beta_buf * r_lac_old[i] for i in range(n_nodes)]
        for i in range(n_nodes):
            qo, qg, _, _, _, _ = _reaction_rates_and_jacobian(uo[i], ug[i], kinetics)
            rl = 2.0 * qg
            r_lac_new[i] = rl
            r_co2_new[i] = kinetics.rq_ox * qo + kinetics.beta_buf * rl

        def _step_linear_species(
            c_old: list[float],
            kf: list[float],
            bath_val: float,
            km_val: float | None,
            r_old: list[float],
            r_new: list[float],
        ) -> list[float]:
            l_old = _diff_op(c_old, kf, bath_val, km_val)
            lo = [0.0] * n_nodes
            di = [0.0] * n_nodes
            up = [0.0] * n_nodes
            rh = [0.0] * n_nodes
            for i in range(n_nodes):
                if is_dirichlet and i == bc_index:
                    di[i] = 1.0
                    rh[i] = bath_val
                    continue
                vi = volumes[i]
                kl = kf[i - 1] if i > 0 else 0.0
                kr = kf[i] if i < n_cells else 0.0
                b = (bc_area * km_val) if (km_val is not None and i == bc_index) else 0.0
                lo[i] = -th * kl
                up[i] = -th * kr
                di[i] = vi * inv_dt + th * (kl + kr + b)
                rh[i] = (
                    vi * inv_dt * c_old[i]
                    - om_th * l_old[i]
                    + th * b * bath_val
                    + vi * (th * r_new[i] + om_th * r_old[i])
                )
            return _thomas_scalar(lo, di, up, rh)

        c_o2 = uo
        c_glc = ug
        c_lac = _step_linear_species(
            c_lac, k_lac, bath.c_lac_mM, None if km_tuple is None else km_tuple[2], r_lac_old, r_lac_new
        )
        c_co2 = _step_linear_species(
            c_co2, k_co2, bath.c_co2_mM, None if km_tuple is None else km_tuple[3], r_co2_old, r_co2_new
        )

        times_s.append(step * dt)
        min_o2_trace.append(min(c_o2))
        center_o2_trace.append(c_o2[-1] if annular else c_o2[0])
        max_lac_trace.append(max(c_lac))
        min_all_c_o2 = min(min_all_c_o2, min(c_o2))
        min_all_c_glc = min(min_all_c_glc, min(c_glc))

    return {
        "geometry": geometry,
        "theta": th,
        "dt_s": dt,
        "n_steps": n_steps,
        "t_final_s": n_steps * dt,
        "r_m": r_nodes,
        "times_s": times_s,
        "c_o2_final_mM": c_o2,
        "c_glc_final_mM": c_glc,
        "c_lac_final_mM": c_lac,
        "c_co2_final_mM": c_co2,
        "min_o2_trace_mM": min_o2_trace,
        "center_o2_trace_mM": center_o2_trace,
        "max_lac_trace_mM": max_lac_trace,
        "min_o2_ever_mM": min_all_c_o2,
        "min_glc_ever_mM": min_all_c_glc,
    }


# ---------------------------------------------------------------------------
# Exact analytic verification solutions & linear FVM comparator
# ---------------------------------------------------------------------------


def bessel_i0(x: float) -> float:
    """Pure-stdlib modified Bessel function of the first kind ``I_0(x)``."""
    ax = abs(_validate_finite_float(x, "x", max_abs=500.0))
    if ax <= 35.0:
        half_sq = 0.25 * ax * ax
        term = 1.0
        total = 1.0
        for k in range(1, 200):
            term *= half_sq / (k * k)
            total += term
            if term <= 1e-16 * total:
                break
        return total
    # Large-argument asymptotic series
    inv = 1.0 / ax
    s = 1.0 + 0.125 * inv + (9.0 / 128.0) * (inv ** 2) + (75.0 / 1024.0) * (inv ** 3)
    return math.exp(ax) * s / math.sqrt(2.0 * math.pi * ax)


def bessel_i1(x: float) -> float:
    """Pure-stdlib modified Bessel function of the first kind ``I_1(x)``."""
    xv = _validate_finite_float(x, "x", max_abs=500.0)
    sign = -1.0 if xv < 0.0 else 1.0
    ax = abs(xv)
    if ax <= 35.0:
        half_sq = 0.25 * ax * ax
        term = 0.5 * ax
        total = term
        for k in range(1, 200):
            term *= half_sq / (k * (k + 1))
            total += term
            if term <= 1e-16 * max(total, 1e-300):
                break
        return sign * total
    inv = 1.0 / ax
    s = 1.0 - 0.375 * inv - (15.0 / 128.0) * (inv ** 2) - (105.0 / 1024.0) * (inv ** 3)
    return sign * math.exp(ax) * s / math.sqrt(2.0 * math.pi * ax)


def analytic_zeroth_order(
    r_grid: list[float],
    r_outer_m: float,
    c_bath_mM: float,
    d_m2_s: float,
    q0_mM_s: float,
    geometry: int,
) -> list[float]:
    """Exact 0th-order steady-state profile in slab (0), cylinder (1), or sphere (2)."""
    if isinstance(geometry, bool) or geometry not in (0, 1, 2):
        raise InputError(f"geometry must be 0, 1, or 2: {geometry!r}")
    factor = q0_mM_s / (2.0 * (geometry + 1) * d_m2_s)
    r2 = r_outer_m * r_outer_m
    return [c_bath_mM - factor * (r2 - r * r) for r in r_grid]


def analytic_first_order_sphere(
    r_grid: list[float],
    r_outer_m: float,
    c_bath_mM: float,
    d_m2_s: float,
    k1_per_s: float,
) -> tuple[list[float], float, float]:
    """Exact 1st-order sphere solution ``(profile, thiele_phi, effectiveness_eta)``."""
    r_out = _validate_finite_float(r_outer_m, "r_outer_m", positive=True, max_abs=1.0)
    cb = _validate_finite_float(c_bath_mM, "c_bath_mM", nonneg=True, max_abs=1e4)
    d = _validate_finite_float(d_m2_s, "d_m2_s", positive=True, max_abs=1e-4)
    k1 = _validate_finite_float(k1_per_s, "k1_per_s", nonneg=True, max_abs=1e4)
    phi = r_out * math.sqrt(k1 / d)
    if phi < 1e-8:
        return [cb for _ in r_grid], phi, 1.0
    sinh_phi = math.sinh(phi)
    eta = (3.0 / (phi * phi)) * (phi / math.tanh(phi) - 1.0)
    profile: list[float] = []
    for r in r_grid:
        if r <= 0.0:
            profile.append(cb * phi / sinh_phi)
        else:
            profile.append(cb * (r_out / r) * (math.sinh(phi * r / r_out) / sinh_phi))
    return profile, phi, eta


def analytic_first_order_cylinder(
    r_grid: list[float],
    r_outer_m: float,
    c_bath_mM: float,
    d_m2_s: float,
    k1_per_s: float,
) -> tuple[list[float], float, float]:
    """Exact 1st-order cylinder solution ``(profile, thiele_phi, effectiveness_eta)``."""
    r_out = _validate_finite_float(r_outer_m, "r_outer_m", positive=True, max_abs=1.0)
    cb = _validate_finite_float(c_bath_mM, "c_bath_mM", nonneg=True, max_abs=1e4)
    d = _validate_finite_float(d_m2_s, "d_m2_s", positive=True, max_abs=1e-4)
    k1 = _validate_finite_float(k1_per_s, "k1_per_s", nonneg=True, max_abs=1e4)
    phi = r_out * math.sqrt(k1 / d)
    if phi < 1e-8:
        return [cb for _ in r_grid], phi, 1.0
    i0_phi = bessel_i0(phi)
    eta = (2.0 * bessel_i1(phi)) / (phi * i0_phi)
    profile = [cb * (bessel_i0(phi * r / r_out) / i0_phi) for r in r_grid]
    return profile, phi, eta


def analytic_krogh_erlang_cylinder(
    r_grid: list[float],
    r_cap_m: float,
    r_krogh_m: float,
    c_cap_mM: float,
    d_m2_s: float,
    q0_mM_s: float,
) -> list[float]:
    """Exact Krogh-Erlang annular cylinder solution (Dirichlet at ``r_cap``, zero-flux at ``r_krogh``)."""
    rc = _validate_finite_float(r_cap_m, "r_cap_m", positive=True, max_abs=1.0)
    rk = _validate_finite_float(r_krogh_m, "r_krogh_m", positive=True, max_abs=1.0)
    if rk <= rc:
        raise InputError(f"r_krogh_m ({rk}) must exceed r_cap_m ({rc})")
    cc = _validate_finite_float(c_cap_mM, "c_cap_mM", nonneg=True, max_abs=1e4)
    d = _validate_finite_float(d_m2_s, "d_m2_s", positive=True, max_abs=1e-4)
    q0 = _validate_finite_float(q0_mM_s, "q0_mM_s", nonneg=True, max_abs=1e4)
    coeff = q0 / (4.0 * d)
    rk2 = rk * rk
    rc2 = rc * rc
    return [cc - coeff * (2.0 * rk2 * math.log(r / rc) - (r * r - rc2)) for r in r_grid]


def analytic_transient_sphere_diffusion(
    r_grid: list[float],
    t_s: float,
    r_outer_m: float,
    c0_mM: float,
    d_m2_s: float,
    *,
    n_modes: int = 200,
) -> list[float]:
    """Exact Fourier series for 1D spherical diffusion from uniform ``c0`` with ``c(R, t) = 0``."""
    t = _validate_finite_float(t_s, "t_s", nonneg=True, max_abs=1e9)
    r_out = _validate_finite_float(r_outer_m, "r_outer_m", positive=True, max_abs=1.0)
    c0 = _validate_finite_float(c0_mM, "c0_mM", nonneg=True, max_abs=1e4)
    d = _validate_finite_float(d_m2_s, "d_m2_s", positive=True, max_abs=1e-4)
    if t == 0.0:
        return [0.0 if abs(r - r_out) <= 1e-15 * r_out else c0 for r in r_grid]
    out: list[float] = []
    pi = math.pi
    tau_scale = d * (pi / r_out) ** 2
    for r in r_grid:
        if abs(r - r_out) <= 1e-15 * r_out:
            out.append(0.0)
            continue
        acc = 0.0
        for m in range(1, n_modes + 1):
            expo = -tau_scale * (m * m) * t
            if expo < -700.0:
                break
            sign = 1.0 if (m % 2 == 1) else -1.0
            if r <= 0.0:
                term = 2.0 * sign * math.exp(expo)
            else:
                term = (2.0 * r_out / (pi * r)) * (sign / m) * math.sin(m * pi * r / r_out) * math.exp(expo)
            acc += term
        out.append(c0 * acc)
    return out


def solve_linear_scalar_fvm(
    *,
    r_inner_m: float,
    r_outer_m: float,
    c_bc_mM: float,
    d_m2_s: float,
    q0_mM_s: float = 0.0,
    k1_per_s: float = 0.0,
    geometry: int = 2,
    n_cells: int = 32,
) -> tuple[list[float], list[float], float]:
    """Solve linear steady scalar FVM ``-div(D grad c) + q0 + k1*c = 0`` for analytic verification.

    Returns ``(r_nodes, c_profile, total_surface_uptake_mol_per_s)``.
    """
    annular = r_inner_m > 0.0
    if annular and geometry != 1:
        raise InputError("Annular mode requires geometry=1")
    r_nodes, face_areas, volumes, h = _build_fvm_mesh(r_inner_m, r_outer_m, n_cells, geometry)
    n_nodes = n_cells + 1
    bc_index = 0 if annular else n_cells
    kf = [d_m2_s * face_areas[i] / h for i in range(n_cells)]

    lower = [0.0] * n_nodes
    diag = [0.0] * n_nodes
    upper = [0.0] * n_nodes
    rhs = [0.0] * n_nodes
    for i in range(n_nodes):
        if i == bc_index:
            diag[i] = 1.0
            rhs[i] = c_bc_mM
            continue
        kl = kf[i - 1] if i > 0 else 0.0
        kr = kf[i] if i < n_cells else 0.0
        lower[i] = -kl
        upper[i] = -kr
        diag[i] = kl + kr + volumes[i] * k1_per_s
        rhs[i] = -volumes[i] * q0_mM_s

    c = _thomas_scalar(lower, diag, upper, rhs)
    if annular:
        face_flux = kf[0] * (c[0] - c[1])
    else:
        face_flux = kf[-1] * (c[-1] - c[-2])
    total_uptake = face_flux + volumes[bc_index] * (q0_mM_s + k1_per_s * c[bc_index])
    return r_nodes, c, total_uptake


def run_analytic_verification_suite() -> dict:
    """Run exact 0th-order, 1st-order sphere/cylinder, Krogh-Erlang, and transient CN checks."""
    d = DEFAULT_D_O2_M2_S
    c_bath = 0.203
    r_out = 200e-6

    # 1. Exact 0th-order slab/cylinder/sphere (< 1e-14)
    zeroth_rows: list[dict] = []
    for geom, name in ((0, "slab"), (1, "cylinder"), (2, "sphere")):
        q0 = 0.015
        r_nodes, c_num, uptake_num = solve_linear_scalar_fvm(
            r_inner_m=0.0, r_outer_m=r_out, c_bc_mM=c_bath, d_m2_s=d, q0_mM_s=q0, geometry=geom, n_cells=32
        )
        c_ana = analytic_zeroth_order(r_nodes, r_out, c_bath, d, q0, geom)
        max_err = max(abs(a - b) for a, b in zip(c_num, c_ana))
        omega = 1.0 if geom == 0 else (2.0 * math.pi if geom == 1 else 4.0 * math.pi)
        vol_exact = omega * (r_out ** (geom + 1)) / (geom + 1)
        uptake_rel_err = abs(uptake_num - q0 * vol_exact) / (q0 * vol_exact)
        zeroth_rows.append({
            "case": f"zeroth_order_{name}",
            "geometry": geom,
            "n_cells": 32,
            "max_abs_error_mM": max_err,
            "refinement_ratio": None,
            "uptake_or_eta_rel_error": uptake_rel_err,
        })

    # 2. 1st-order sphere & cylinder O(h^2) convergence + effectiveness factor eta
    grid_counts = (16, 32, 64, 128)
    k1 = 0.5  # phi = 200e-6 * sqrt(0.5 / 2e-9) = 3.1623
    first_sphere_rows: list[dict] = []
    prev_err: float | None = None
    for nc in grid_counts:
        r_nodes, c_num, uptake_num = solve_linear_scalar_fvm(
            r_inner_m=0.0, r_outer_m=r_out, c_bc_mM=c_bath, d_m2_s=d, k1_per_s=k1, geometry=2, n_cells=nc
        )
        c_ana, phi, eta_exact = analytic_first_order_sphere(r_nodes, r_out, c_bath, d, k1)
        err = max(abs(a - b) for a, b in zip(c_num, c_ana))
        vol_sph = (4.0 / 3.0) * math.pi * (r_out ** 3)
        eta_num = uptake_num / (vol_sph * k1 * c_bath)
        ratio = (prev_err / err) if (prev_err is not None and err > 0.0) else None
        first_sphere_rows.append({
            "case": "first_order_sphere",
            "geometry": 2,
            "n_cells": nc,
            "thiele_phi": phi,
            "max_abs_error_mM": err,
            "refinement_ratio": ratio,
            "uptake_or_eta_rel_error": abs(eta_num - eta_exact) / eta_exact,
        })
        prev_err = err

    first_cyl_rows: list[dict] = []
    prev_err = None
    for nc in grid_counts:
        r_nodes, c_num, uptake_num = solve_linear_scalar_fvm(
            r_inner_m=0.0, r_outer_m=r_out, c_bc_mM=c_bath, d_m2_s=d, k1_per_s=k1, geometry=1, n_cells=nc
        )
        c_ana, phi, eta_exact = analytic_first_order_cylinder(r_nodes, r_out, c_bath, d, k1)
        err = max(abs(a - b) for a, b in zip(c_num, c_ana))
        vol_cyl = math.pi * (r_out ** 2)
        eta_num = uptake_num / (vol_cyl * k1 * c_bath)
        ratio = (prev_err / err) if (prev_err is not None and err > 0.0) else None
        first_cyl_rows.append({
            "case": "first_order_cylinder",
            "geometry": 1,
            "n_cells": nc,
            "thiele_phi": phi,
            "max_abs_error_mM": err,
            "refinement_ratio": ratio,
            "uptake_or_eta_rel_error": abs(eta_num - eta_exact) / eta_exact,
        })
        prev_err = err

    # 3. Annular Krogh-Erlang cylinder O(h^2) convergence
    r_cap = 5e-6
    r_krogh = 60e-6
    q0_k = 0.025
    krogh_rows: list[dict] = []
    prev_err = None
    for nc in grid_counts:
        r_nodes, c_num, uptake_num = solve_linear_scalar_fvm(
            r_inner_m=r_cap, r_outer_m=r_krogh, c_bc_mM=c_bath, d_m2_s=d, q0_mM_s=q0_k, geometry=1, n_cells=nc
        )
        c_ana = analytic_krogh_erlang_cylinder(r_nodes, r_cap, r_krogh, c_bath, d, q0_k)
        err = max(abs(a - b) for a, b in zip(c_num, c_ana))
        vol_ann = math.pi * (r_krogh * r_krogh - r_cap * r_cap)
        uptake_rel_err = abs(uptake_num - q0_k * vol_ann) / (q0_k * vol_ann)
        ratio = (prev_err / err) if (prev_err is not None and err > 0.0) else None
        krogh_rows.append({
            "case": "krogh_erlang_annular_cylinder",
            "geometry": 1,
            "n_cells": nc,
            "max_abs_error_mM": err,
            "refinement_ratio": ratio,
            "uptake_or_eta_rel_error": uptake_rel_err,
        })
        prev_err = err

    # 4. Crank-Nicolson O(dt^2) + O(h^2) convergence against exact spherical Fourier series
    # Start from smooth exact Fourier profile at t0 = 0.2 s and advance delta_t = 1.0 s.
    t0_diff = 0.2
    delta_t_diff = 1.0
    t_target = t0_diff + delta_t_diff
    r_sph = 200e-6
    c0_diff = 0.20
    zero_bath = direct_po2_bath(po2_mmHg=0.0, pco2_mmHg=36.0, c_glc_mM=0.0, c_lac_mM=0.0)
    zero_kin = ReactionKinetics(vmax_o2_mM_s=0.0, v_gly_aerobic_mM_s=0.0, v_gly_pasteur_mM_s=0.0)
    cn_rows: list[dict] = []
    prev_err = None
    for nc, n_st in ((16, 8), (32, 16), (64, 32)):
        r_mesh = [r_sph * i / nc for i in range(nc + 1)]
        r_mesh[-1] = r_sph
        init_o2 = analytic_transient_sphere_diffusion(r_mesh, t0_diff, r_sph, c0_diff, d)
        res_cn = solve_transient(
            r_outer_m=r_sph,
            dt_s=delta_t_diff / n_st,
            n_steps=n_st,
            bath=zero_bath,
            kinetics=zero_kin,
            geometry=2,
            n_cells=nc,
            theta=0.5,
            initial_state={"c_o2_mM": init_o2},
        )
        c_ana = analytic_transient_sphere_diffusion(res_cn["r_m"], t_target, r_sph, c0_diff, d)
        err = max(abs(a - b) for a, b in zip(res_cn["c_o2_final_mM"], c_ana))
        ratio = (prev_err / err) if (prev_err is not None and err > 0.0) else None
        cn_rows.append({
            "case": "transient_crank_nicolson_sphere",
            "geometry": 2,
            "n_cells": nc,
            "n_steps": n_st,
            "max_abs_error_mM": err,
            "refinement_ratio": ratio,
            "uptake_or_eta_rel_error": None,
        })
        prev_err = err

    return {
        "zeroth_order": zeroth_rows,
        "first_order_sphere": first_sphere_rows,
        "first_order_cylinder": first_cyl_rows,
        "krogh_erlang_cylinder": krogh_rows,
        "transient_crank_nicolson_sphere": cn_rows,
    }
