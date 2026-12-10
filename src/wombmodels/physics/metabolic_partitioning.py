"""13C metabolic carbon-partitioning, kinetic transfer, and identifiability models.

Pure Python standard library implementation (Python 3.10+, zero third-party
dependencies) for Wave C (Module 2B, ``G2`` core biophysics):

1. **Exact 16-state steady-state positional isotopomer TCA solver**:
   Propagates a full 4-element pyruvate MID ``(p0, p1, p2, p3)`` (mapped to
   8 positional bit-states with configurable MS1 positional-skew weights),
   optional labeled ``CO2`` fraction, and 5 dimensionless flux-partitioning
   ratios ``(alpha_pdh, phi_pc, phi_unlab_oaa, phi_gln, phi_post_akg)`` around
   the stereospecific Krebs cycle (Ogston/Antoniewicz carbon mapping:
   OAA ``(b0, b1, b2, b3)`` + AcCoA ``(a0, a1)`` -> Citrate -> IDH drops ``b0``
   -> aKG/Glutamate -> AKGDH drops ``b3`` -> symmetric Succinate/Fumarate ->
   Malate/OAA) using exact linear solves (with stationary-row replacement when
   ``rho >= 1 - 1e-12``).
2. **Upper-glycolysis / G6P full-MID shuffling & PPP purine routing**:
   Decomposes observed ``G6P (m+0..6)`` against ``Glucose (m+0..6)`` into
   direct hexokinase ``f_HK``, non-oxidative PPP/triose shuffling ``f_shuf``,
   and unlabeled glycogenolysis dilution ``f_glycog``, and quantifies ``R5P``
   ``m+5`` vs de novo purine-ring excess (``>m+5``) in ``IMP``, ``AMP``, and
   guanosine monophosphate.
3. **3-compartment kinetic transfer ODE**:
   Exact divided-difference matrix exponential (smooth removable singularity
   for coinciding rate constants) for Blood -> Placenta -> Embryo tracer
   enrichment, fitted to cross-sectional timepoint means (explicitly tagged as
   destructive serial litter sampling, NOT same-embryo trajectories).
4. **Five quantitative identifiability proofs & diagnostics**:
   (i) Exact steady-state flux-scale invariance;
   (ii) Exact kinetic turnover-vs-pool confounding;
   (iii) Exact pre- vs post-AKGDH dilution confounding without Glutamate
         (resolved when Glutamate MID is observed);
   (iv) Spectral conditioning via central-difference ``J_MID`` + Jacobi
        eigendecomposition of ``J^T J`` + 1D profile-likelihood bounds
        contrasting ``Cit+Glu+Suc+Mal`` vs ``Cit+Mal``-only (and
        ``Cit+Suc+Mal`` without ``Glu``);
   (v) Synthetic parameter recovery + MS1 positional-isomer & precursor-
       compartment nuisance bands.

Credit: inspired by the ``[U-13C]glucose`` / ``[U-13C]glutamine`` /
``[gamma-15N]glutamine`` mouse midgestation tracing datasets of Solmonson et al.
(2022, *Nature* 604:349-353, CC BY 4.0). All outputs are computational and
retrospective identifiability analyses, NOT clinical setpoints or prospective
biological validation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

from wombmodels.numerics import InputError
from wombmodels.physics._fitting import (
    _multistart_optimize,
    solve_dense_linear,
    symmetric_jacobi_eigen,
)

# 95% chi-square critical value for 1 degree of freedom (profile likelihood)
CHI2_95_1DF = 3.841458820694124

TCA_PARAM_NAMES: tuple[str, ...] = (
    "alpha_pdh",
    "phi_pc",
    "phi_unlab_oaa",
    "phi_gln",
    "phi_post_akg",
)

METABOLITE_BINS: dict[str, int] = {
    "citrate": 7,
    "glutamate": 6,
    "succinate": 5,
    "malate": 5,
}

# Precomputed popcounts for 0..15 (4-bit OAA/Succinate states) and 0..7 (3-bit Pyr)
_POP4: tuple[int, ...] = tuple(bin(i).count("1") for i in range(16))
_POP2: tuple[int, ...] = (0, 1, 1, 2)
_REV4: tuple[int, ...] = tuple(
    ((o >> 3) & 1)
    | (((o >> 2) & 1) << 1)
    | (((o >> 1) & 1) << 2)
    | ((o & 1) << 3)
    for o in range(16)
)

# Precomputed Krebs mapping tables for every (o in 0..15, a in 0..3):
# OAA = (b0, b1, b2, b3), AcCoA = (a0, a1)
# Citrate mass = pop4(o) + pop2(a)
# aKG/Glutamate = (b3, b2, b1, a1, a0) -> mass = pop(b1,b2,b3) + pop2(a) = pop4(o) - b0 + pop2(a)
# Succinate symmetric states:
#   s1 = (b2, b1, a1, a0), s2 = (a0, a1, b1, b2) = rev4(s1)
_CIT_MASS_TABLE: tuple[tuple[int, ...], ...] = tuple(
    tuple(_POP4[o] + _POP2[a] for a in range(4)) for o in range(16)
)
_AKG_MASS_TABLE: tuple[tuple[int, ...], ...] = tuple(
    tuple((_POP4[o] - (o & 1)) + _POP2[a] for a in range(4)) for o in range(16)
)
_SUC_STATES_TABLE: tuple[tuple[tuple[int, int], ...], ...] = tuple(
    tuple(
        (
            ((o >> 2) & 1)
            | (((o >> 1) & 1) << 1)
            | (((a >> 1) & 1) << 2)
            | ((a & 1) << 3),
            (a & 1)
            | (((a >> 1) & 1) << 1)
            | (((o >> 1) & 1) << 2)
            | (((o >> 2) & 1) << 3),
        )
        for a in range(4)
    )
    for o in range(16)
)

# Exact 10-orbit palindromic symmetry reduction for OAA/Succinate when x_oaa_pc is symmetric.
# Because T always produces symmetric Succinate (s1 and s2 = rev(s1) lie in the same orbit),
# whenever x_oaa_pc[o] == x_oaa_pc[rev(o)] the exact 16-state solution is invariant under rev4,
# so lumping into 10 orbits reproduces the full 16-state solution to machine precision (~1e-16)
# while cutting Gaussian elimination flops by (10/16)^3 = 0.244x (~4.1x speedup).
_SYM_ORBITS: tuple[tuple[int, ...], ...] = (
    (0,),
    (1, 8),
    (2, 4),
    (3, 12),
    (5, 10),
    (6,),
    (7, 14),
    (9,),
    (11, 13),
    (15,),
)
_STATE_TO_ORBIT: tuple[int, ...] = tuple(
    next(oi for oi, orb in enumerate(_SYM_ORBITS) if s in orb) for s in range(16)
)
_ORBIT_POP: tuple[int, ...] = tuple(_POP4[orb[0]] for orb in _SYM_ORBITS)
_ORBIT_SUC_TRANS: tuple[tuple[int, ...], ...] = tuple(
    tuple(_STATE_TO_ORBIT[_SUC_STATES_TABLE[o][a][0]] for o in orb for a in range(4))
    for orb in _SYM_ORBITS
)
_ORBIT_CIT_MASS: tuple[tuple[int, ...], ...] = tuple(
    tuple(_CIT_MASS_TABLE[o][a] for o in orb for a in range(4))
    for orb in _SYM_ORBITS
)
_ORBIT_AKG_MASS: tuple[tuple[int, ...], ...] = tuple(
    tuple(_AKG_MASS_TABLE[o][a] for o in orb for a in range(4))
    for orb in _SYM_ORBITS
)
_ORBIT_SIZES: tuple[int, ...] = tuple(len(orb) for orb in _SYM_ORBITS)


def _validate_finite_float(
    val: object,
    name: str,
    *,
    min_val: float | None = None,
    max_val: float | None = None,
    strict_min: bool = False,
) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise InputError(f"{name} must be a finite real number: {val!r}")
    f = float(val)
    if not math.isfinite(f):
        raise InputError(f"{name} must be finite: {val!r}")
    if min_val is not None:
        if strict_min:
            if f <= min_val:
                raise InputError(f"{name} must be > {min_val}: {val!r}")
        else:
            if f < min_val:
                raise InputError(f"{name} must be >= {min_val}: {val!r}")
    if max_val is not None and f > max_val:
        raise InputError(f"{name} must be <= {max_val}: {val!r}")
    return f


def validate_mid(
    mid: Sequence[float],
    expected_len: int,
    name: str,
    *,
    sum_tol: float = 0.05,
    neg_tol: float = 1e-9,
    renormalize: bool = True,
) -> tuple[float, ...]:
    """Validate a mass isotopomer distribution (MID) vector and optionally renormalize."""
    if not isinstance(mid, (list, tuple)) or len(mid) != expected_len:
        raise InputError(f"{name} must be a sequence of length {expected_len}")
    vals = [
        _validate_finite_float(x, f"{name}[{i}]", min_val=-neg_tol, max_val=1.0 + sum_tol)
        for i, x in enumerate(mid)
    ]
    clamped = [0.0 if v < 0.0 else v for v in vals]
    total = sum(clamped)
    if total <= 0.0 or abs(total - 1.0) > sum_tol:
        raise InputError(f"{name} sum ({total:.6f}) must be within {sum_tol} of 1.0")
    if renormalize:
        return tuple(v / total for v in clamped)
    return tuple(clamped)


@dataclass(frozen=True)
class PositionalSkewWeights:
    """Positional isomer split weights for MS1-unobservable pyruvate m+1 and m+2.

    * ``w1 = (w_c1, w_c2, w_c3)``: probability split of ``Pyr m+1`` across
      ``[1-13C]``, ``[2-13C]``, ``[3-13C]`` pyruvate.
    * ``w2 = (w_c12, w_c13, w_c23)``: probability split of ``Pyr m+2`` across
      ``[1,2-13C2]``, ``[1,3-13C2]``, ``[2,3-13C2]`` pyruvate.
    """

    w1: tuple[float, float, float] = (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0)
    w2: tuple[float, float, float] = (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0)

    def validate(self) -> None:
        validate_mid(self.w1, 3, "w1", sum_tol=1e-6, renormalize=False)
        validate_mid(self.w2, 3, "w2", sum_tol=1e-6, renormalize=False)


UNIFORM_POSITIONAL_WEIGHTS = PositionalSkewWeights()

EXTREME_POSITIONAL_CORNERS: tuple[tuple[str, PositionalSkewWeights], ...] = (
    ("m1_C1__m2_C12", PositionalSkewWeights((1.0, 0.0, 0.0), (1.0, 0.0, 0.0))),
    ("m1_C1__m2_C13", PositionalSkewWeights((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))),
    ("m1_C1__m2_C23", PositionalSkewWeights((1.0, 0.0, 0.0), (0.0, 0.0, 1.0))),
    ("m1_C2__m2_C12", PositionalSkewWeights((0.0, 1.0, 0.0), (1.0, 0.0, 0.0))),
    ("m1_C2__m2_C13", PositionalSkewWeights((0.0, 1.0, 0.0), (0.0, 1.0, 0.0))),
    ("m1_C2__m2_C23", PositionalSkewWeights((0.0, 1.0, 0.0), (0.0, 0.0, 1.0))),
    ("m1_C3__m2_C12", PositionalSkewWeights((0.0, 0.0, 1.0), (1.0, 0.0, 0.0))),
    ("m1_C3__m2_C13", PositionalSkewWeights((0.0, 0.0, 1.0), (0.0, 1.0, 0.0))),
    ("m1_C3__m2_C23", PositionalSkewWeights((0.0, 0.0, 1.0), (0.0, 0.0, 1.0))),
)


@dataclass(frozen=True)
class TcaFluxRatios:
    """Five dimensionless TCA carbon-partitioning ratios.

    * ``alpha_pdh``: fraction of mitochondrial Acetyl-CoA entering Citrate
      Synthase derived from Pyruvate via PDH (rest ``1 - alpha_pdh`` unlabeled).
    * ``phi_pc``: fraction of OAA entering Citrate Synthase from Pyruvate
      Carboxylase anaplerosis.
    * ``phi_unlab_oaa``: fraction of OAA entering Citrate Synthase from
      unlabeled anaplerosis (``phi_pc + phi_unlab_oaa <= 1``; remaining
      ``w_tca = 1 - phi_pc - phi_unlab_oaa`` returns from Succinate/Malate).
    * ``phi_gln``: fractional unlabeled dilution entering at alpha-ketoglutarate
      / Glutamate (e.g., glutaminolysis during ``[U-13C]glucose`` tracing).
    * ``phi_post_akg``: fractional unlabeled dilution entering after AKGDH at
      Succinyl-CoA / Succinate / Fumarate.
    """

    alpha_pdh: float
    phi_pc: float
    phi_unlab_oaa: float
    phi_gln: float
    phi_post_akg: float

    def validate(self) -> None:
        a = _validate_finite_float(self.alpha_pdh, "alpha_pdh", min_val=0.0, max_val=1.0)
        pc = _validate_finite_float(self.phi_pc, "phi_pc", min_val=0.0, max_val=1.0)
        uo = _validate_finite_float(self.phi_unlab_oaa, "phi_unlab_oaa", min_val=0.0, max_val=1.0)
        _validate_finite_float(self.phi_gln, "phi_gln", min_val=0.0, max_val=1.0)
        _validate_finite_float(self.phi_post_akg, "phi_post_akg", min_val=0.0, max_val=1.0)
        if pc + uo > 1.0 + 1e-12:
            raise InputError(f"phi_pc ({pc}) + phi_unlab_oaa ({uo}) must be <= 1.0")
        _ = a

    def as_tuple(self) -> tuple[float, float, float, float, float]:
        return (
            self.alpha_pdh,
            self.phi_pc,
            self.phi_unlab_oaa,
            self.phi_gln,
            self.phi_post_akg,
        )

    @classmethod
    def from_tuple(cls, vals: Sequence[float]) -> "TcaFluxRatios":
        if len(vals) != 5:
            raise InputError(f"Expected 5 TCA parameters, got {len(vals)}")
        pc = float(vals[1])
        uo = float(vals[2])
        if pc + uo > 1.0 and pc + uo <= 1.0 + 1e-12:
            s = pc + uo
            pc /= s
            uo /= s
        out = cls(float(vals[0]), pc, uo, float(vals[3]), float(vals[4]))
        out.validate()
        return out


def tca_ratios_from_absolute_fluxes(
    *,
    v_pdh: float,
    v_ac_unlab: float,
    v_tca_return: float,
    v_pc: float,
    v_unlab_oaa: float,
    v_akg_from_cit: float,
    v_gln_in: float,
    v_suc_from_akg: float,
    v_post_akg_in: float,
) -> TcaFluxRatios:
    """Convert non-negative absolute steady-state fluxes into dimensionless TCA ratios.

    Demonstrates explicitly that uniform scaling of all absolute fluxes by any
    positive scalar ``lambda > 0`` cancels identically in every ratio.
    """
    vp = _validate_finite_float(v_pdh, "v_pdh", min_val=0.0)
    va = _validate_finite_float(v_ac_unlab, "v_ac_unlab", min_val=0.0)
    vt = _validate_finite_float(v_tca_return, "v_tca_return", min_val=0.0)
    vpc = _validate_finite_float(v_pc, "v_pc", min_val=0.0)
    vuo = _validate_finite_float(v_unlab_oaa, "v_unlab_oaa", min_val=0.0)
    vakg = _validate_finite_float(v_akg_from_cit, "v_akg_from_cit", min_val=0.0)
    vgln = _validate_finite_float(v_gln_in, "v_gln_in", min_val=0.0)
    vsuc = _validate_finite_float(v_suc_from_akg, "v_suc_from_akg", min_val=0.0)
    vpost = _validate_finite_float(v_post_akg_in, "v_post_akg_in", min_val=0.0)

    ac_tot = vp + va
    oaa_tot = vt + vpc + vuo
    akg_tot = vakg + vgln
    suc_tot = vsuc + vpost
    if ac_tot <= 0.0 or oaa_tot <= 0.0 or akg_tot <= 0.0 or suc_tot <= 0.0:
        raise InputError("Each node total inflow must be strictly positive")

    return TcaFluxRatios(
        alpha_pdh=vp / ac_tot,
        phi_pc=vpc / oaa_tot,
        phi_unlab_oaa=vuo / oaa_tot,
        phi_gln=vgln / akg_tot,
        phi_post_akg=vpost / suc_tot,
    )


def pyruvate_mid_to_positional(
    pyruvate_mid: Sequence[float],
    weights: PositionalSkewWeights | None = None,
) -> tuple[float, ...]:
    """Map 4-element pyruvate MID ``(p0, p1, p2, p3)`` to 8 positional bit-states.

    Bit encoding: bit 0 = C1 (carboxyl, lost at PDH), bit 1 = C2, bit 2 = C3.
    """
    p0, p1, p2, p3 = validate_mid(pyruvate_mid, 4, "pyruvate_mid")
    w = weights if weights is not None else UNIFORM_POSITIONAL_WEIGHTS
    w.validate()
    w1_c1, w1_c2, w1_c3 = w.w1
    w2_c12, w2_c13, w2_c23 = w.w2
    return (
        p0,           # 0b000: unlabeled
        p1 * w1_c1,   # 0b001: C1
        p1 * w1_c2,   # 0b010: C2
        p2 * w2_c12,  # 0b011: C1, C2
        p1 * w1_c3,   # 0b100: C3
        p2 * w2_c13,  # 0b101: C1, C3
        p2 * w2_c23,  # 0b110: C2, C3
        p3,           # 0b111: C1, C2, C3
    )


def solve_tca_steady_state(
    pyruvate_mid: Sequence[float],
    ratios: TcaFluxRatios,
    *,
    positional_weights: PositionalSkewWeights | None = None,
    co2_labeled_frac: float = 0.0,
    pc_oaa_scrambling: float = 0.5,
) -> dict:
    """Solve exact 16-state steady-state positional isotopomer balance for the TCA cycle.

    Solves:
      ``(I - rho * T) x_OAA = phi_pc * x_OAA_PC + (phi_unlab_oaa + w_tca * phi_suc_dil) * e_0``
    where ``w_tca = 1 - phi_pc - phi_unlab_oaa``,
    ``1 - phi_suc_dil = (1 - phi_gln) * (1 - phi_post_akg)``,
    and ``rho = w_tca * (1 - phi_suc_dil)``. When ``rho >= 1 - 1e-12``, row 0 is
    replaced with the exact normalization constraint ``1^T x_OAA = 1``.
    """
    ratios.validate()
    co2_f = _validate_finite_float(co2_labeled_frac, "co2_labeled_frac", min_val=0.0, max_val=1.0)
    scram = _validate_finite_float(pc_oaa_scrambling, "pc_oaa_scrambling", min_val=0.0, max_val=0.5)

    p_mid = validate_mid(pyruvate_mid, 4, "pyruvate_mid")
    x_pyr = pyruvate_mid_to_positional(p_mid, positional_weights)

    # Acetyl-CoA 4-state positional vector: a = (a0=C2, a1=C3)
    x_ac = [1.0 - ratios.alpha_pdh, 0.0, 0.0, 0.0]
    a_pdh = ratios.alpha_pdh
    for p_idx in range(8):
        a_idx = (p_idx >> 1) & 3
        x_ac[a_idx] += a_pdh * x_pyr[p_idx]

    # PC-derived OAA 16-state positional vector: O1..O3 = Pyr C1..C3, O4 = CO2
    x_oaa_pc = [0.0] * 16
    keep = 1.0 - scram
    for p_idx in range(8):
        xp = x_pyr[p_idx]
        if xp == 0.0:
            continue
        if co2_f < 1.0:
            prob0 = xp * (1.0 - co2_f)
            x_oaa_pc[p_idx] += keep * prob0
            x_oaa_pc[_REV4[p_idx]] += scram * prob0
        if co2_f > 0.0:
            prob1 = xp * co2_f
            o1 = p_idx | 8
            x_oaa_pc[o1] += keep * prob1
            x_oaa_pc[_REV4[o1]] += scram * prob1

    # 16x16 column-stochastic 1-turn transition matrix T: OAA -> symmetric Succinate
    t_mat = [[0.0] * 16 for _ in range(16)]
    for o_idx in range(16):
        suc_row = _SUC_STATES_TABLE[o_idx]
        for a_idx in range(4):
            xa = x_ac[a_idx]
            if xa == 0.0:
                continue
            half_xa = 0.5 * xa
            s1, s2 = suc_row[a_idx]
            t_mat[s1][o_idx] += half_xa
            t_mat[s2][o_idx] += half_xa

    w_tca = max(0.0, 1.0 - ratios.phi_pc - ratios.phi_unlab_oaa)
    one_minus_suc_dil = (1.0 - ratios.phi_gln) * (1.0 - ratios.phi_post_akg)
    phi_suc_dil = 1.0 - one_minus_suc_dil
    rho = w_tca * one_minus_suc_dil

    # Assemble (I - rho * T) x_OAA = rhs
    mat = [
        [(1.0 if i == j else 0.0) - rho * t_mat[i][j] for j in range(16)]
        for i in range(16)
    ]
    rhs = [ratios.phi_pc * x_oaa_pc[i] for i in range(16)]
    rhs[0] += ratios.phi_unlab_oaa + w_tca * phi_suc_dil

    stationary_replaced = False
    if rho >= 1.0 - 1e-12:
        stationary_replaced = True
        mat[0] = [1.0] * 16
        rhs[0] = 1.0

    x_oaa_raw = solve_dense_linear(mat, rhs)
    # Clamp sub-machine-epsilon negative noise (e.g. -1e-17) while preserving exact sum
    x_oaa = [0.0 if (v < 0.0 and v > -1e-13) else v for v in x_oaa_raw]
    if any(v < 0.0 for v in x_oaa):
        raise InputError(f"Non-physical negative OAA state encountered: min={min(x_oaa):.3e}")
    oaa_sum = sum(x_oaa)
    x_oaa = [v / oaa_sum for v in x_oaa]

    # Succinate 16-state vector: x_Suc = (1 - phi_suc_dil) * T * x_OAA + phi_suc_dil * e_0
    x_suc = [0.0] * 16
    for i in range(16):
        ti = t_mat[i]
        acc = 0.0
        for j in range(16):
            acc += ti[j] * x_oaa[j]
        x_suc[i] = one_minus_suc_dil * acc
    x_suc[0] += phi_suc_dil

    # Aggregate exact MIDs: Citrate (0..6), Glutamate/aKG (0..5), Succinate (0..4), Malate/OAA (0..4)
    cit_mid = [0.0] * 7
    glu_mid = [0.0] * 6
    one_minus_gln = 1.0 - ratios.phi_gln
    for o_idx in range(16):
        xo = x_oaa[o_idx]
        if xo == 0.0:
            continue
        cm_row = _CIT_MASS_TABLE[o_idx]
        am_row = _AKG_MASS_TABLE[o_idx]
        for a_idx in range(4):
            prob = xo * x_ac[a_idx]
            if prob == 0.0:
                continue
            cit_mid[cm_row[a_idx]] += prob
            glu_mid[am_row[a_idx]] += one_minus_gln * prob
    glu_mid[0] += ratios.phi_gln

    suc_mid = [0.0] * 5
    mal_mid = [0.0] * 5
    for idx in range(16):
        m = _POP4[idx]
        suc_mid[m] += x_suc[idx]
        mal_mid[m] += x_oaa[idx]

    mids = {
        "citrate": tuple(cit_mid),
        "glutamate": tuple(glu_mid),
        "succinate": tuple(suc_mid),
        "malate": tuple(mal_mid),
    }
    max_sum_err = max(
        abs(oaa_sum - 1.0),
        *(abs(sum(v) - 1.0) for v in mids.values()),
    )

    p3 = p_mid[3]
    cit2 = cit_mid[2]
    return {
        "mids": mids,
        "x_oaa": tuple(x_oaa),
        "x_suc": tuple(x_suc),
        "x_ac": tuple(x_ac),
        "w_tca": w_tca,
        "phi_suc_dil": phi_suc_dil,
        "rho": rho,
        "stationary_row_replaced": stationary_replaced,
        "max_sum_error": max_sum_err,
        "ratios_summary": {
            "cit2_over_pyr3": (cit2 / p3) if p3 > 1e-12 else None,
            "glu2_over_cit2": (glu_mid[2] / cit2) if cit2 > 1e-12 else None,
            "suc2_over_cit2": (suc_mid[2] / cit2) if cit2 > 1e-12 else None,
            "mal2_over_cit2": (mal_mid[2] / cit2) if cit2 > 1e-12 else None,
        },
    }


def solve_tca_first_turn_analytic(
    pyruvate_mid: Sequence[float],
    *,
    alpha_pdh: float,
    phi_gln: float = 0.0,
    phi_post_akg: float = 0.0,
    positional_weights: PositionalSkewWeights | None = None,
) -> dict[str, tuple[float, ...]]:
    """Exact closed-form first-turn TCA MIDs from unlabeled OAA (``w_tca = 0, phi_pc = 0``)."""
    a = _validate_finite_float(alpha_pdh, "alpha_pdh", min_val=0.0, max_val=1.0)
    fg = _validate_finite_float(phi_gln, "phi_gln", min_val=0.0, max_val=1.0)
    fp = _validate_finite_float(phi_post_akg, "phi_post_akg", min_val=0.0, max_val=1.0)
    x_pyr = pyruvate_mid_to_positional(pyruvate_mid, positional_weights)

    # AcCoA mass probabilities (m+0, m+1, m+2)
    ac_m0 = (1.0 - a) + a * (x_pyr[0] + x_pyr[1])
    ac_m1 = a * (x_pyr[2] + x_pyr[3] + x_pyr[4] + x_pyr[5])
    ac_m2 = a * (x_pyr[6] + x_pyr[7])

    cit = (ac_m0, ac_m1, ac_m2, 0.0, 0.0, 0.0, 0.0)
    g1 = 1.0 - fg
    glu = (fg + g1 * ac_m0, g1 * ac_m1, g1 * ac_m2, 0.0, 0.0, 0.0)
    s1 = g1 * (1.0 - fp)
    suc = ((1.0 - s1) + s1 * ac_m0, s1 * ac_m1, s1 * ac_m2, 0.0, 0.0)
    mal = (1.0, 0.0, 0.0, 0.0, 0.0)
    return {
        "citrate": cit,
        "glutamate": glu,
        "succinate": suc,
        "malate": mal,
    }


def _project_tca_params(vec: Sequence[float]) -> list[float]:
    """Project a 5-vector onto ``[0,1]^5`` with ``phi_pc + phi_unlab_oaa <= 1``."""
    a = min(max(float(vec[0]), 0.0), 1.0)
    pc = min(max(float(vec[1]), 0.0), 1.0)
    uo = min(max(float(vec[2]), 0.0), 1.0)
    if pc + uo > 1.0:
        # Euclidean projection onto triangle {pc >= 0, uo >= 0, pc + uo <= 1}
        excess = 0.5 * (pc + uo - 1.0)
        pc -= excess
        uo -= excess
        if pc < 0.0:
            pc, uo = 0.0, 1.0
        elif uo < 0.0:
            pc, uo = 1.0, 0.0
    fg = min(max(float(vec[3]), 0.0), 1.0)
    fp = min(max(float(vec[4]), 0.0), 1.0)
    return [a, pc, uo, fg, fp]


def _flatten_mids(mids: dict[str, Sequence[float]], obs_keys: Sequence[str]) -> list[float]:
    out: list[float] = []
    for k in obs_keys:
        out.extend(float(x) for x in mids[k])
    return out


def compute_tca_jacobian_and_spectrum(
    pyruvate_mid: Sequence[float],
    ratios: TcaFluxRatios,
    observed_metabolites: Sequence[str] = ("citrate", "glutamate", "succinate", "malate"),
    *,
    positional_weights: PositionalSkewWeights | None = None,
    co2_labeled_frac: float = 0.0,
    pc_oaa_scrambling: float = 0.5,
    eps: float = 1e-5,
    rank_tol: float = 1e-10,
) -> dict:
    """Compute central-difference ``J_MID`` and exact Jacobi spectrum of ``J^T J``."""
    ratios.validate()
    obs_keys = tuple(observed_metabolites)
    if not obs_keys or any(k not in METABOLITE_BINS for k in obs_keys):
        raise InputError(f"Invalid observed_metabolites: {observed_metabolites!r}")

    p_mid = validate_mid(pyruvate_mid, 4, "pyruvate_mid")
    co2_f = _validate_finite_float(co2_labeled_frac, "co2_labeled_frac", min_val=0.0, max_val=1.0)
    scram = _validate_finite_float(pc_oaa_scrambling, "pc_oaa_scrambling", min_val=0.0, max_val=0.5)

    theta0 = list(ratios.as_tuple())
    n_obs = sum(METABOLITE_BINS[k] for k in obs_keys)
    n_par = 5

    x_pyr = pyruvate_mid_to_positional(p_mid, positional_weights)
    x_oaa_pc = _build_oaa_pc_vector(x_pyr, co2_f, scram)
    is_palindromic = all(abs(x_oaa_pc[i] - x_oaa_pc[_REV4[i]]) <= 1e-14 for i in range(16))
    x_oaa_pc_orbit: tuple[float, ...] | None = (
        tuple(sum(x_oaa_pc[s] for s in orb) for orb in _SYM_ORBITS) if is_palindromic else None
    )
    kernel = _build_tca_fast_kernel(x_pyr, x_oaa_pc, x_oaa_pc_orbit=x_oaa_pc_orbit)

    def _eval_vec(th: Sequence[float]) -> list[float]:
        return _eval_tca_kernel(kernel, th[0], th[1], th[2], th[3], th[4], obs_keys)

    base_vec = _eval_vec(theta0)
    # Build n_obs x 5 Jacobian using central differences (one-sided only at active bounds)
    jac_cols: list[list[float]] = []
    for j in range(n_par):
        # Max allowable positive/negative step respecting [0,1] and phi_pc + phi_unlab_oaa <= 1
        hi_avail = 1.0 - theta0[j]
        if j == 1:
            hi_avail = min(hi_avail, 1.0 - theta0[1] - theta0[2])
        elif j == 2:
            hi_avail = min(hi_avail, 1.0 - theta0[1] - theta0[2])
        lo_avail = theta0[j]

        hp = min(eps, hi_avail)
        hm = min(eps, lo_avail)
        if hp > 1e-12 and hm > 1e-12:
            th_p = list(theta0)
            th_m = list(theta0)
            th_p[j] += hp
            th_m[j] -= hm
            vp = _eval_vec(th_p)
            vm = _eval_vec(th_m)
            inv_step = 1.0 / (hp + hm)
            col = [(vp[i] - vm[i]) * inv_step for i in range(n_obs)]
        elif hp > 1e-12:
            th_p = list(theta0)
            th_p[j] += hp
            vp = _eval_vec(th_p)
            col = [(vp[i] - base_vec[i]) / hp for i in range(n_obs)]
        elif hm > 1e-12:
            th_m = list(theta0)
            th_m[j] -= hm
            vm = _eval_vec(th_m)
            col = [(base_vec[i] - vm[i]) / hm for i in range(n_obs)]
        else:
            col = [0.0] * n_obs
        jac_cols.append(col)

    # Normal matrix H = J^T J (5x5 symmetric PSD)
    jtj = [[0.0] * n_par for _ in range(n_par)]
    for a in range(n_par):
        ca = jac_cols[a]
        for b in range(a, n_par):
            cb = jac_cols[b]
            dot = sum(ca[i] * cb[i] for i in range(n_obs))
            jtj[a][b] = dot
            jtj[b][a] = dot

    eigvals, eigvecs = symmetric_jacobi_eigen(jtj)
    lmax = max(eigvals[0], 0.0)
    lmin = eigvals[-1]
    eff_rank = sum(1 for ev in eigvals if ev > rank_tol * max(lmax, 1.0))
    if lmax <= 0.0 or lmin <= rank_tol * max(lmax, 1.0):
        cond_num: float | None = None
    else:
        cond_num = lmax / lmin

    # Eigenvector corresponding to smallest eigenvalue (nullspace direction when rank-deficient)
    min_eigvec = [eigvecs[i][-1] for i in range(n_par)]

    return {
        "observed_metabolites": list(obs_keys),
        "n_obs_bins": n_obs,
        "n_params": n_par,
        "param_names": list(TCA_PARAM_NAMES),
        "jtj_eigenvalues": eigvals,
        "lambda_max": lmax,
        "lambda_min": lmin,
        "effective_rank": eff_rank,
        "condition_number_jtj": cond_num,
        "smallest_eigenvector": {TCA_PARAM_NAMES[i]: min_eigvec[i] for i in range(n_par)},
    }


def _solve_linear_fast(mat: list[list[float]], rhs: list[float]) -> list[float]:
    """Fast pure-stdlib partial-pivoting linear solver for pre-validated small dense systems."""
    n = len(rhs)
    aug = [mat[i] + [rhs[i]] for i in range(n)]
    for col in range(n):
        piv = col
        max_abs = abs(aug[col][col])
        for r in range(col + 1, n):
            v = abs(aug[r][col])
            if v > max_abs:
                max_abs = v
                piv = r
        if max_abs <= 1e-14:
            raise InputError("Singular linear system encountered in TCA solver")
        if piv != col:
            aug[col], aug[piv] = aug[piv], aug[col]
        row_p = aug[col]
        inv_p = 1.0 / row_p[col]
        for r in range(col + 1, n):
            row_r = aug[r]
            factor = row_r[col] * inv_p
            if factor == 0.0:
                continue
            row_r[col] = 0.0
            for c in range(col + 1, n + 1):
                row_r[c] -= factor * row_p[c]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        row_i = aug[i]
        s = row_i[n]
        for c in range(i + 1, n):
            s -= row_i[c] * x[c]
        x[i] = s / row_i[i]
    return x


def _build_oaa_pc_vector(
    x_pyr: tuple[float, ...],
    co2_labeled_frac: float,
    pc_oaa_scrambling: float,
) -> tuple[float, ...]:
    """Precompute 16-state PC-derived OAA isotopomer vector for a fixed pyruvate precursor."""
    x_oaa_pc = [0.0] * 16
    keep = 1.0 - pc_oaa_scrambling
    for p_idx in range(8):
        xp = x_pyr[p_idx]
        if xp == 0.0:
            continue
        if co2_labeled_frac < 1.0:
            prob0 = xp * (1.0 - co2_labeled_frac)
            x_oaa_pc[p_idx] += keep * prob0
            x_oaa_pc[_REV4[p_idx]] += pc_oaa_scrambling * prob0
        if co2_labeled_frac > 0.0:
            prob1 = xp * co2_labeled_frac
            o1 = p_idx | 8
            x_oaa_pc[o1] += keep * prob1
            x_oaa_pc[_REV4[o1]] += pc_oaa_scrambling * prob1
    return tuple(x_oaa_pc)


def _eval_tca_mids_fast(
    x_pyr: tuple[float, ...],
    x_oaa_pc: tuple[float, ...],
    alpha_pdh: float,
    phi_pc: float,
    phi_unlab_oaa: float,
    phi_gln: float,
    phi_post_akg: float,
    obs_keys: tuple[str, ...],
    x_oaa_pc_orbit: tuple[float, ...] | None = None,
) -> list[float]:
    """Fast pre-validated TCA evaluator returning flattened observed MIDs.

    Uses exact 10-orbit palindromic symmetry reduction when ``x_oaa_pc_orbit``
    is provided (exact to ~1e-16), and full 16-state linear solve otherwise.
    """
    x_ac = [1.0 - alpha_pdh, 0.0, 0.0, 0.0]
    for p_idx in range(8):
        x_ac[(p_idx >> 1) & 3] += alpha_pdh * x_pyr[p_idx]

    w_tca = 1.0 - phi_pc - phi_unlab_oaa
    if w_tca < 0.0:
        w_tca = 0.0
    one_minus_suc_dil = (1.0 - phi_gln) * (1.0 - phi_post_akg)
    phi_suc_dil = 1.0 - one_minus_suc_dil
    rho = w_tca * one_minus_suc_dil

    need_cit = "citrate" in obs_keys
    need_glu = "glutamate" in obs_keys
    need_suc = "succinate" in obs_keys

    if x_oaa_pc_orbit is not None:
        t_orb = [[0.0] * 10 for _ in range(10)] if need_suc else None
        mat10 = [[0.0] * 10 for _ in range(10)]
        for i in range(10):
            mat10[i][i] = 1.0
        for oi in range(10):
            sz = _ORBIT_SIZES[oi]
            inv_sz = 1.0 if sz == 1 else 0.5
            trans = _ORBIT_SUC_TRANS[oi]
            if sz == 1:
                for a_idx in range(4):
                    xa = x_ac[a_idx]
                    if xa == 0.0:
                        continue
                    tgt = trans[a_idx]
                    mat10[tgt][oi] -= rho * xa
                    if t_orb is not None:
                        t_orb[tgt][oi] += xa
            else:
                for k_mem in range(2):
                    base = k_mem * 4
                    for a_idx in range(4):
                        xa = x_ac[a_idx]
                        if xa == 0.0:
                            continue
                        w_xa = inv_sz * xa
                        tgt = trans[base + a_idx]
                        mat10[tgt][oi] -= rho * w_xa
                        if t_orb is not None:
                            t_orb[tgt][oi] += w_xa

        rhs10 = [phi_pc * x_oaa_pc_orbit[i] for i in range(10)]
        rhs10[0] += phi_unlab_oaa + w_tca * phi_suc_dil
        if rho >= 1.0 - 1e-12:
            mat10[0] = [1.0] * 10
            rhs10[0] = 1.0

        y_orb = _solve_linear_fast(mat10, rhs10)
        s_y = sum(y_orb)
        inv_sy = 1.0 / s_y
        for i in range(10):
            v = y_orb[i] * inv_sy
            y_orb[i] = 0.0 if v < 0.0 else v

        cit_mid = [0.0] * 7 if need_cit else None
        glu_mid = [0.0] * 6 if need_glu else None
        if need_cit or need_glu:
            one_minus_gln = 1.0 - phi_gln
            for oi in range(10):
                yo = y_orb[oi]
                if yo == 0.0:
                    continue
                sz = _ORBIT_SIZES[oi]
                per_mem = yo if sz == 1 else 0.5 * yo
                cm_row = _ORBIT_CIT_MASS[oi]
                am_row = _ORBIT_AKG_MASS[oi]
                for idx_m in range(sz * 4):
                    prob = per_mem * x_ac[idx_m & 3]
                    if prob == 0.0:
                        continue
                    if cit_mid is not None:
                        cit_mid[cm_row[idx_m]] += prob
                    if glu_mid is not None:
                        glu_mid[am_row[idx_m]] += one_minus_gln * prob
            if glu_mid is not None:
                glu_mid[0] += phi_gln

        out: list[float] = []
        for k in obs_keys:
            if k == "citrate" and cit_mid is not None:
                out.extend(cit_mid)
            elif k == "glutamate" and glu_mid is not None:
                out.extend(glu_mid)
            elif k == "succinate" and t_orb is not None:
                suc_mid = [0.0] * 5
                for i in range(10):
                    ti = t_orb[i]
                    acc = 0.0
                    for j in range(10):
                        acc += ti[j] * y_orb[j]
                    val = one_minus_suc_dil * acc + (phi_suc_dil if i == 0 else 0.0)
                    suc_mid[_ORBIT_POP[i]] += val
                out.extend(suc_mid)
            elif k == "malate":
                mal_mid = [0.0] * 5
                for i in range(10):
                    mal_mid[_ORBIT_POP[i]] += y_orb[i]
                out.extend(mal_mid)
        return out

    # General asymmetric 16-state path
    t_mat = [[0.0] * 16 for _ in range(16)] if need_suc else None
    mat = [[0.0] * 16 for _ in range(16)]
    for i in range(16):
        mat[i][i] = 1.0
    for o_idx in range(16):
        suc_row = _SUC_STATES_TABLE[o_idx]
        for a_idx in range(4):
            xa = x_ac[a_idx]
            if xa == 0.0:
                continue
            h_xa = 0.5 * xa
            rh_xa = rho * h_xa
            s1, s2 = suc_row[a_idx]
            mat[s1][o_idx] -= rh_xa
            mat[s2][o_idx] -= rh_xa
            if t_mat is not None:
                t_mat[s1][o_idx] += h_xa
                t_mat[s2][o_idx] += h_xa

    rhs = [phi_pc * x_oaa_pc[i] for i in range(16)]
    rhs[0] += phi_unlab_oaa + w_tca * phi_suc_dil
    if rho >= 1.0 - 1e-12:
        mat[0] = [1.0] * 16
        rhs[0] = 1.0

    x_oaa = _solve_linear_fast(mat, rhs)
    s_oaa = sum(x_oaa)
    inv_s = 1.0 / s_oaa
    for i in range(16):
        v = x_oaa[i] * inv_s
        x_oaa[i] = 0.0 if v < 0.0 else v

    out = []
    cit_mid = [0.0] * 7 if need_cit else None
    glu_mid = [0.0] * 6 if need_glu else None
    if need_cit or need_glu:
        one_minus_gln = 1.0 - phi_gln
        for o_idx in range(16):
            xo = x_oaa[o_idx]
            if xo == 0.0:
                continue
            cm_row = _CIT_MASS_TABLE[o_idx]
            am_row = _AKG_MASS_TABLE[o_idx]
            for a_idx in range(4):
                prob = xo * x_ac[a_idx]
                if prob == 0.0:
                    continue
                if cit_mid is not None:
                    cit_mid[cm_row[a_idx]] += prob
                if glu_mid is not None:
                    glu_mid[am_row[a_idx]] += one_minus_gln * prob
        if glu_mid is not None:
            glu_mid[0] += phi_gln

    for k in obs_keys:
        if k == "citrate" and cit_mid is not None:
            out.extend(cit_mid)
        elif k == "glutamate" and glu_mid is not None:
            out.extend(glu_mid)
        elif k == "succinate" and t_mat is not None:
            suc_mid = [0.0] * 5
            for i in range(16):
                ti = t_mat[i]
                acc = 0.0
                for j in range(16):
                    acc += ti[j] * x_oaa[j]
                val = one_minus_suc_dil * acc + (phi_suc_dil if i == 0 else 0.0)
                suc_mid[_POP4[i]] += val
            out.extend(suc_mid)
        elif k == "malate":
            mal_mid = [0.0] * 5
            for i in range(16):
                mal_mid[_POP4[i]] += x_oaa[i]
            out.extend(mal_mid)
    return out


def _lu_factor_fast(mat: list[list[float]]) -> tuple[list[list[float]], list[int]]:
    """In-place-copied LU factorization with partial pivoting for small dense systems."""
    n = len(mat)
    lu = [list(row) for row in mat]
    perm = list(range(n))
    for col in range(n):
        piv = col
        max_abs = abs(lu[col][col])
        for r in range(col + 1, n):
            v = abs(lu[r][col])
            if v > max_abs:
                max_abs = v
                piv = r
        if max_abs <= 1e-14:
            raise InputError("Singular linear system encountered in TCA solver")
        if piv != col:
            lu[col], lu[piv] = lu[piv], lu[col]
            perm[col], perm[piv] = perm[piv], perm[col]
        row_p = lu[col]
        inv_p = 1.0 / row_p[col]
        for r in range(col + 1, n):
            row_r = lu[r]
            factor = row_r[col] * inv_p
            row_r[col] = factor
            if factor == 0.0:
                continue
            for c in range(col + 1, n):
                row_r[c] -= factor * row_p[c]
    return lu, perm


def _lu_solve_fast(lu: list[list[float]], perm: list[int], rhs: Sequence[float]) -> list[float]:
    """Solve ``A x = rhs`` from precomputed ``_lu_factor_fast`` factors."""
    n = len(perm)
    y = [rhs[perm[i]] for i in range(n)]
    for i in range(1, n):
        row_i = lu[i]
        acc = y[i]
        for c in range(i):
            acc -= row_i[c] * y[c]
        y[i] = acc
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        row_i = lu[i]
        acc = y[i]
        for c in range(i + 1, n):
            acc -= row_i[c] * x[c]
        x[i] = acc / row_i[i]
    return x


@dataclass(frozen=True)
class _TcaFastKernel:
    """Precomputed linear-in-alpha transition matrices for exact fast TCA eval & Jacobian."""

    dim: int
    palindromic: bool
    x_ac_pyr: tuple[float, float, float, float]
    dx_ac_dalpha: tuple[float, float, float, float]
    x_pc: tuple[float, ...]
    t0: tuple[tuple[float, ...], ...]
    dt: tuple[tuple[float, ...], ...]
    pop: tuple[int, ...]


def _build_tca_fast_kernel(
    x_pyr: tuple[float, ...],
    x_oaa_pc: tuple[float, ...],
    *,
    x_oaa_pc_orbit: tuple[float, ...] | None = None,
) -> _TcaFastKernel:
    x_ac_p = [0.0, 0.0, 0.0, 0.0]
    for p_idx in range(8):
        x_ac_p[(p_idx >> 1) & 3] += x_pyr[p_idx]
    x_ac_pyr = (x_ac_p[0], x_ac_p[1], x_ac_p[2], x_ac_p[3])
    dx_ac = (x_ac_p[0] - 1.0, x_ac_p[1], x_ac_p[2], x_ac_p[3])

    if x_oaa_pc_orbit is not None:
        dim = 10
        t0_m = [[0.0] * 10 for _ in range(10)]
        t1_m = [[0.0] * 10 for _ in range(10)]
        for oi in range(10):
            sz = _ORBIT_SIZES[oi]
            inv_sz = 1.0 if sz == 1 else 0.5
            trans = _ORBIT_SUC_TRANS[oi]
            for k_mem in range(sz):
                base = k_mem * 4
                t0_m[trans[base]][oi] += inv_sz
                for a_idx in range(4):
                    xa = x_ac_p[a_idx]
                    if xa != 0.0:
                        t1_m[trans[base + a_idx]][oi] += inv_sz * xa
        dt_m = [[t1_m[i][j] - t0_m[i][j] for j in range(10)] for i in range(10)]
        return _TcaFastKernel(
            dim=10,
            palindromic=True,
            x_ac_pyr=x_ac_pyr,
            dx_ac_dalpha=dx_ac,
            x_pc=x_oaa_pc_orbit,
            t0=tuple(tuple(r) for r in t0_m),
            dt=tuple(tuple(r) for r in dt_m),
            pop=_ORBIT_POP,
        )

    dim = 16
    t0_m = [[0.0] * 16 for _ in range(16)]
    t1_m = [[0.0] * 16 for _ in range(16)]
    for o_idx in range(16):
        suc_row = _SUC_STATES_TABLE[o_idx]
        s1_0, s2_0 = suc_row[0]
        t0_m[s1_0][o_idx] += 0.5
        t0_m[s2_0][o_idx] += 0.5
        for a_idx in range(4):
            xa = x_ac_p[a_idx]
            if xa != 0.0:
                h_xa = 0.5 * xa
                s1, s2 = suc_row[a_idx]
                t1_m[s1][o_idx] += h_xa
                t1_m[s2][o_idx] += h_xa
    dt_m = [[t1_m[i][j] - t0_m[i][j] for j in range(16)] for i in range(16)]
    return _TcaFastKernel(
        dim=16,
        palindromic=False,
        x_ac_pyr=x_ac_pyr,
        dx_ac_dalpha=dx_ac,
        x_pc=x_oaa_pc,
        t0=tuple(tuple(r) for r in t0_m),
        dt=tuple(tuple(r) for r in dt_m),
        pop=_POP4,
    )


def _cit_akg_bilinear(
    kernel: _TcaFastKernel,
    x_vec: Sequence[float],
    x_ac: Sequence[float],
    need_cit: bool,
    need_glu: bool,
) -> tuple[list[float] | None, list[float] | None]:
    cit = [0.0] * 7 if need_cit else None
    akg = [0.0] * 6 if need_glu else None
    if kernel.palindromic:
        for oi in range(10):
            xo = x_vec[oi]
            if xo == 0.0:
                continue
            sz = _ORBIT_SIZES[oi]
            per_mem = xo if sz == 1 else 0.5 * xo
            cm_row = _ORBIT_CIT_MASS[oi]
            am_row = _ORBIT_AKG_MASS[oi]
            for idx_m in range(sz * 4):
                prob = per_mem * x_ac[idx_m & 3]
                if prob == 0.0:
                    continue
                if cit is not None:
                    cit[cm_row[idx_m]] += prob
                if akg is not None:
                    akg[am_row[idx_m]] += prob
    else:
        for o_idx in range(16):
            xo = x_vec[o_idx]
            if xo == 0.0:
                continue
            cm_row = _CIT_MASS_TABLE[o_idx]
            am_row = _AKG_MASS_TABLE[o_idx]
            for a_idx in range(4):
                prob = xo * x_ac[a_idx]
                if prob == 0.0:
                    continue
                if cit is not None:
                    cit[cm_row[a_idx]] += prob
                if akg is not None:
                    akg[am_row[a_idx]] += prob
    return cit, akg


def _eval_tca_kernel(
    kernel: _TcaFastKernel,
    alpha_pdh: float,
    phi_pc: float,
    phi_unlab_oaa: float,
    phi_gln: float,
    phi_post_akg: float,
    obs_keys: tuple[str, ...],
) -> list[float]:
    """Evaluate flattened observed MIDs using precomputed linear transition kernel."""
    dim = kernel.dim
    x_ac_p = kernel.x_ac_pyr
    x_ac = (
        (1.0 - alpha_pdh) + alpha_pdh * x_ac_p[0],
        alpha_pdh * x_ac_p[1],
        alpha_pdh * x_ac_p[2],
        alpha_pdh * x_ac_p[3],
    )
    w_tca = 1.0 - phi_pc - phi_unlab_oaa
    if w_tca < 0.0:
        w_tca = 0.0
    s_ret = (1.0 - phi_gln) * (1.0 - phi_post_akg)
    phi_dil = 1.0 - s_ret
    rho = w_tca * s_ret

    t0 = kernel.t0
    dt = kernel.dt
    need_cit = "citrate" in obs_keys
    need_glu = "glutamate" in obs_keys
    need_suc = "succinate" in obs_keys

    t_mat = [[t0[i][j] + alpha_pdh * dt[i][j] for j in range(dim)] for i in range(dim)]
    mat = [
        [(1.0 if i == j else 0.0) - rho * t_mat[i][j] for j in range(dim)]
        for i in range(dim)
    ]
    x_pc = kernel.x_pc
    rhs = [phi_pc * x_pc[i] for i in range(dim)]
    rhs[0] += phi_unlab_oaa + w_tca * phi_dil
    if rho >= 1.0 - 1e-12:
        mat[0] = [1.0] * dim
        rhs[0] = 1.0

    x = _solve_linear_fast(mat, rhs)
    s_x = sum(x)
    inv_sx = 1.0 / s_x
    for i in range(dim):
        v = x[i] * inv_sx
        x[i] = 0.0 if v < 0.0 else v

    cit, akg = _cit_akg_bilinear(kernel, x, x_ac, need_cit, need_glu)
    glu: list[float] | None = None
    if akg is not None:
        om_g = 1.0 - phi_gln
        glu = [om_g * akg[m] for m in range(6)]
        glu[0] += phi_gln

    pop = kernel.pop
    out: list[float] = []
    for k in obs_keys:
        if k == "citrate" and cit is not None:
            out.extend(cit)
        elif k == "glutamate" and glu is not None:
            out.extend(glu)
        elif k == "succinate" and need_suc:
            suc = [0.0] * 5
            for i in range(dim):
                ti = t_mat[i]
                acc = 0.0
                for j in range(dim):
                    acc += ti[j] * x[j]
                suc[pop[i]] += s_ret * acc + (phi_dil if i == 0 else 0.0)
            out.extend(suc)
        elif k == "malate":
            mal = [0.0] * 5
            for i in range(dim):
                mal[pop[i]] += x[i]
            out.extend(mal)
    return out


def _eval_tca_kernel_and_jacobian(
    kernel: _TcaFastKernel,
    alpha_pdh: float,
    phi_pc: float,
    phi_unlab_oaa: float,
    phi_gln: float,
    phi_post_akg: float,
    obs_keys: tuple[str, ...],
    free_idx: Sequence[int],
) -> tuple[list[float], list[list[float]]]:
    """Simultaneously evaluate observed MIDs and exact analytical Jacobian via 1 LU factorization."""
    dim = kernel.dim
    x_ac_p = kernel.x_ac_pyr
    x_ac = (
        (1.0 - alpha_pdh) + alpha_pdh * x_ac_p[0],
        alpha_pdh * x_ac_p[1],
        alpha_pdh * x_ac_p[2],
        alpha_pdh * x_ac_p[3],
    )
    w_tca = 1.0 - phi_pc - phi_unlab_oaa
    if w_tca < 0.0:
        w_tca = 0.0
    s_ret = (1.0 - phi_gln) * (1.0 - phi_post_akg)
    phi_dil = 1.0 - s_ret
    rho = w_tca * s_ret
    stationary = rho >= 1.0 - 1e-12

    t0 = kernel.t0
    dt = kernel.dt
    need_cit = "citrate" in obs_keys
    need_glu = "glutamate" in obs_keys
    need_suc = "succinate" in obs_keys

    t_mat = [[t0[i][j] + alpha_pdh * dt[i][j] for j in range(dim)] for i in range(dim)]
    mat = [
        [(1.0 if i == j else 0.0) - rho * t_mat[i][j] for j in range(dim)]
        for i in range(dim)
    ]
    x_pc = kernel.x_pc
    rhs = [phi_pc * x_pc[i] for i in range(dim)]
    rhs[0] += phi_unlab_oaa + w_tca * phi_dil
    if stationary:
        mat[0] = [1.0] * dim
        rhs[0] = 1.0

    lu, perm = _lu_factor_fast(mat)
    x = _lu_solve_fast(lu, perm, rhs)
    s_x = sum(x)
    inv_sx = 1.0 / s_x
    for i in range(dim):
        v = x[i] * inv_sx
        x[i] = 0.0 if v < 0.0 else v

    # Compute tx = T @ x once (used for Succinate AND derivative RHS)
    tx = [0.0] * dim
    for i in range(dim):
        ti = t_mat[i]
        acc = 0.0
        for j in range(dim):
            acc += ti[j] * x[j]
        tx[i] = acc

    # Base observable vector
    cit_base, akg_base = _cit_akg_bilinear(kernel, x, x_ac, need_cit, need_glu)
    om_g = 1.0 - phi_gln
    pop = kernel.pop
    base_out: list[float] = []
    for k in obs_keys:
        if k == "citrate" and cit_base is not None:
            base_out.extend(cit_base)
        elif k == "glutamate" and akg_base is not None:
            glu = [om_g * akg_base[m] for m in range(6)]
            glu[0] += phi_gln
            base_out.extend(glu)
        elif k == "succinate":
            suc = [0.0] * 5
            for i in range(dim):
                suc[pop[i]] += s_ret * tx[i] + (phi_dil if i == 0 else 0.0)
            base_out.extend(suc)
        elif k == "malate":
            mal = [0.0] * 5
            for i in range(dim):
                mal[pop[i]] += x[i]
            base_out.extend(mal)

    # Analytical Jacobian columns via triangular solves reusing (lu, perm)
    jac_cols: list[list[float]] = []
    cit_dac: list[float] | None = None
    akg_dac: list[float] | None = None
    dtx: list[float] | None = None
    if 0 in free_idx:
        if need_cit or need_glu:
            cit_dac, akg_dac = _cit_akg_bilinear(kernel, x, kernel.dx_ac_dalpha, need_cit, need_glu)
        dtx = [0.0] * dim
        for i in range(dim):
            dti = dt[i]
            acc = 0.0
            for j in range(dim):
                acc += dti[j] * x[j]
            dtx[i] = acc

    for p_idx in free_idx:
        if p_idx == 0:
            assert dtx is not None
            drhs = [rho * dtx[i] for i in range(dim)]
        elif p_idx == 1:
            drhs = [x_pc[i] - s_ret * tx[i] for i in range(dim)]
            drhs[0] -= phi_dil
        elif p_idx == 2:
            drhs = [-s_ret * tx[i] for i in range(dim)]
            drhs[0] += s_ret
        elif p_idx == 3:
            ds = -(1.0 - phi_post_akg)
            drho = w_tca * ds
            drhs = [drho * tx[i] for i in range(dim)]
            drhs[0] -= drho
        else:
            ds = -(1.0 - phi_gln)
            drho = w_tca * ds
            drhs = [drho * tx[i] for i in range(dim)]
            drhs[0] -= drho
        if stationary:
            drhs[0] = 0.0

        dx = _lu_solve_fast(lu, perm, drhs)
        dcit_x, dakg_x = _cit_akg_bilinear(kernel, dx, x_ac, need_cit, need_glu)
        col: list[float] = []
        for k in obs_keys:
            if k == "citrate" and dcit_x is not None:
                if p_idx == 0 and cit_dac is not None:
                    col.extend(dcit_x[m] + cit_dac[m] for m in range(7))
                else:
                    col.extend(dcit_x)
            elif k == "glutamate" and dakg_x is not None:
                if p_idx == 0 and akg_dac is not None:
                    col.extend(om_g * (dakg_x[m] + akg_dac[m]) for m in range(6))
                elif p_idx == 3 and akg_base is not None:
                    dglu = [om_g * dakg_x[m] - akg_base[m] for m in range(6)]
                    dglu[0] += 1.0
                    col.extend(dglu)
                else:
                    col.extend(om_g * dakg_x[m] for m in range(6))
            elif k == "succinate":
                dsuc = [0.0] * 5
                ds_val = 0.0
                if p_idx == 3:
                    ds_val = -(1.0 - phi_post_akg)
                elif p_idx == 4:
                    ds_val = -(1.0 - phi_gln)
                for i in range(dim):
                    ti = t_mat[i]
                    tdx_i = 0.0
                    for j in range(dim):
                        tdx_i += ti[j] * dx[j]
                    val = s_ret * tdx_i
                    if p_idx == 0 and dtx is not None:
                        val += s_ret * dtx[i]
                    elif ds_val != 0.0:
                        val += ds_val * (tx[i] - (1.0 if i == 0 else 0.0))
                    dsuc[pop[i]] += val
                col.extend(dsuc)
            elif k == "malate":
                dmal = [0.0] * 5
                for i in range(dim):
                    dmal[pop[i]] += dx[i]
                col.extend(dmal)
        jac_cols.append(col)

    return base_out, jac_cols


def _lm_minimize_tca(
    x_pyr: tuple[float, ...],
    x_oaa_pc: tuple[float, ...],
    obs_vec: list[float],
    obs_keys: tuple[str, ...],
    start: list[float],
    *,
    x_oaa_pc_orbit: tuple[float, ...] | None = None,
    kernel: _TcaFastKernel | None = None,
    fixed_index: int | None = None,
    fixed_value: float | None = None,
    max_iter: int = 25,
    tol: float = 1e-11,
) -> tuple[list[float], float]:
    """Projected Levenberg-Marquardt optimizer with exact analytical LU-reused Jacobian."""
    kern = kernel if kernel is not None else _build_tca_fast_kernel(x_pyr, x_oaa_pc, x_oaa_pc_orbit=x_oaa_pc_orbit)
    free_idx = [j for j in range(5) if j != fixed_index]
    n_free = len(free_idx)
    n_obs = len(obs_vec)

    def _project(th: list[float]) -> list[float]:
        out = list(th)
        if fixed_index is not None and fixed_value is not None:
            out[fixed_index] = fixed_value
            if fixed_index == 1:
                out[2] = min(max(out[2], 0.0), max(0.0, 1.0 - fixed_value))
            elif fixed_index == 2:
                out[1] = min(max(out[1], 0.0), max(0.0, 1.0 - fixed_value))
            for k in free_idx:
                out[k] = min(max(out[k], 0.0), 1.0)
            if fixed_index not in (1, 2) and out[1] + out[2] > 1.0:
                out = _project_tca_params(out)
                out[fixed_index] = fixed_value
            return out
        return _project_tca_params(out)

    def _residual(th: list[float]) -> tuple[list[float], float]:
        pred = _eval_tca_kernel(kern, th[0], th[1], th[2], th[3], th[4], obs_keys)
        res = [pred[i] - obs_vec[i] for i in range(n_obs)]
        sse = sum(r * r for r in res)
        return res, sse

    th = _project(start)
    pred0, j_cols = _eval_tca_kernel_and_jacobian(
        kern, th[0], th[1], th[2], th[3], th[4], obs_keys, free_idx
    )
    res = [pred0[i] - obs_vec[i] for i in range(n_obs)]
    sse = sum(r * r for r in res)
    damp = 1e-4

    for it in range(max_iter):
        if sse <= tol * tol:
            break
        if it > 0:
            pred_c, j_cols = _eval_tca_kernel_and_jacobian(
                kern, th[0], th[1], th[2], th[3], th[4], obs_keys, free_idx
            )
            res = [pred_c[i] - obs_vec[i] for i in range(n_obs)]

        h_mat = [[0.0] * n_free for _ in range(n_free)]
        g_vec = [0.0] * n_free
        for a in range(n_free):
            ca = j_cols[a]
            g_vec[a] = -sum(ca[i] * res[i] for i in range(n_obs))
            for b in range(a, n_free):
                cb = j_cols[b]
                v = sum(ca[i] * cb[i] for i in range(n_obs))
                h_mat[a][b] = v
                h_mat[b][a] = v

        # Active-set boundary masking so projected LM slides cleanly along active box bounds
        active_mask = [False] * n_free
        for pos, idx_k in enumerate(free_idx):
            if th[idx_k] <= 1e-12 and g_vec[pos] < 0.0:
                active_mask[pos] = True
            elif th[idx_k] >= 1.0 - 1e-12 and g_vec[pos] > 0.0:
                active_mask[pos] = True

        accepted = False
        for _try in range(7):
            a_mat = [list(row) for row in h_mat]
            g_use = list(g_vec)
            for a in range(n_free):
                if active_mask[a]:
                    for b in range(n_free):
                        a_mat[a][b] = 0.0
                        a_mat[b][a] = 0.0
                    a_mat[a][a] = 1.0
                    g_use[a] = 0.0
                else:
                    a_mat[a][a] += damp * max(a_mat[a][a], 1.0)
            try:
                delta = _solve_linear_fast(a_mat, g_use)
            except InputError:
                damp *= 10.0
                continue
            cand = list(th)
            for pos, idx_k in enumerate(free_idx):
                if not active_mask[pos]:
                    cand[idx_k] += delta[pos]
            cand = _project(cand)
            c_res, c_sse = _residual(cand)
            if c_sse < sse:
                step_norm = max(abs(cand[i] - th[i]) for i in range(5))
                th, res, sse = cand, c_res, c_sse
                damp = max(1e-9, damp * 0.3)
                accepted = True
                if step_norm < 1e-7:
                    return th, sse
                break
            damp = min(1e6, damp * 5.0)
        if not accepted:
            break

    return th, sse


def fit_tca_flux_ratios(
    pyruvate_mid: Sequence[float],
    observed_mids: dict[str, Sequence[float]],
    *,
    positional_weights: PositionalSkewWeights | None = None,
    co2_labeled_frac: float = 0.0,
    pc_oaa_scrambling: float = 0.5,
    sigma_mid: float = 0.01,
    compute_profile_bounds: bool = True,
    compute_spectrum: bool = True,
    warm_start: Sequence[float] | None = None,
) -> dict:
    """Fit 5 TCA flux-partitioning ratios to observed MIDs with spectral & profile diagnostics."""
    p_mid = validate_mid(pyruvate_mid, 4, "pyruvate_mid")
    co2_f = _validate_finite_float(co2_labeled_frac, "co2_labeled_frac", min_val=0.0, max_val=1.0)
    scram = _validate_finite_float(pc_oaa_scrambling, "pc_oaa_scrambling", min_val=0.0, max_val=0.5)
    sig = _validate_finite_float(sigma_mid, "sigma_mid", min_val=1e-6, max_val=0.5)
    if not observed_mids:
        raise InputError("observed_mids must contain at least one metabolite")
    obs_keys = tuple(k for k in ("citrate", "glutamate", "succinate", "malate") if k in observed_mids)
    if len(obs_keys) != len(observed_mids):
        unknown = sorted(set(observed_mids) - set(METABOLITE_BINS))
        raise InputError(f"Unknown metabolite keys in observed_mids: {unknown}")

    clean_obs: dict[str, tuple[float, ...]] = {
        k: validate_mid(observed_mids[k], METABOLITE_BINS[k], f"observed_mids[{k!r}]")
        for k in obs_keys
    }
    obs_vec = _flatten_mids(clean_obs, obs_keys)
    x_pyr = pyruvate_mid_to_positional(p_mid, positional_weights)
    x_oaa_pc = _build_oaa_pc_vector(x_pyr, co2_f, scram)
    is_palindromic = all(abs(x_oaa_pc[i] - x_oaa_pc[_REV4[i]]) <= 1e-14 for i in range(16))
    x_oaa_pc_orbit: tuple[float, ...] | None = (
        tuple(sum(x_oaa_pc[s] for s in orb) for orb in _SYM_ORBITS) if is_palindromic else None
    )
    kernel = _build_tca_fast_kernel(x_pyr, x_oaa_pc, x_oaa_pc_orbit=x_oaa_pc_orbit)

    if warm_start is not None:
        starts = [list(_project_tca_params(warm_start))]
    else:
        starts = [
            [0.50, 0.15, 0.15, 0.20, 0.15],
            [0.80, 0.05, 0.10, 0.10, 0.05],
            [0.25, 0.35, 0.20, 0.35, 0.25],
            [0.60, 0.02, 0.05, 0.50, 0.05],
        ]

    best_th = starts[0]
    best_sse = float("inf")
    for st in starts:
        cand_th, cand_sse = _lm_minimize_tca(
            x_pyr,
            x_oaa_pc,
            obs_vec,
            obs_keys,
            st,
            x_oaa_pc_orbit=x_oaa_pc_orbit,
            kernel=kernel,
            max_iter=12 if warm_start is not None else 20,
        )
        if cand_sse < best_sse:
            best_th, best_sse = cand_th, cand_sse
        if best_sse < 1e-18:
            break

    best_ratios = TcaFluxRatios.from_tuple(best_th)
    pred_sol = solve_tca_steady_state(
        p_mid,
        best_ratios,
        positional_weights=positional_weights,
        co2_labeled_frac=co2_f,
        pc_oaa_scrambling=scram,
    )
    pred_vec = _flatten_mids(pred_sol["mids"], obs_keys)
    rmse = math.sqrt(best_sse / len(obs_vec))
    max_abs_err = max(abs(pred_vec[i] - obs_vec[i]) for i in range(len(obs_vec)))

    spectrum: dict | None = None
    if compute_spectrum or compute_profile_bounds:
        spectrum = compute_tca_jacobian_and_spectrum(
            p_mid,
            best_ratios,
            obs_keys,
            positional_weights=positional_weights,
            co2_labeled_frac=co2_f,
            pc_oaa_scrambling=scram,
        )

    profile_bounds: dict[str, dict[str, float | bool]] = {}
    if compute_profile_bounds:
        assert spectrum is not None
        sse_thresh = best_sse + CHI2_95_1DF * (sig * sig)
        for j, pname in enumerate(TCA_PARAM_NAMES):
            def _profile_sse(val: float, warm: list[float]) -> tuple[float, list[float]]:
                th_p, sse_p = _lm_minimize_tca(
                    x_pyr,
                    x_oaa_pc,
                    obs_vec,
                    obs_keys,
                    warm,
                    x_oaa_pc_orbit=x_oaa_pc_orbit,
                    kernel=kernel,
                    fixed_index=j,
                    fixed_value=val,
                    max_iter=15,
                )
                return sse_p, th_p

            def _scan_side(direction: int) -> tuple[float, bool]:
                limit = 1.0 if direction > 0 else 0.0
                if abs(best_th[j] - limit) <= 1e-7:
                    return limit, True

                # Smooth continuation outward along the profile ridge before bisection
                in_val = best_th[j]
                in_warm = list(best_th)
                out_val: float | None = None
                span = abs(limit - best_th[j])
                step = min(span, 0.06 if spectrum["effective_rank"] == 5 else min(0.15, 0.25 * span))
                cur = best_th[j] + direction * step
                for _ in range(8):
                    if (direction > 0 and cur >= limit) or (direction < 0 and cur <= limit):
                        cur = limit
                    s_p, w_p = _profile_sse(cur, in_warm)
                    if s_p <= sse_thresh:
                        in_val, in_warm = cur, w_p
                        if cur == limit:
                            return limit, True
                        step = min(span, step * 1.8)
                        cur = in_val + direction * step
                    else:
                        out_val = cur
                        break
                if out_val is None:
                    sse_lim, _ = _profile_sse(limit, in_warm)
                    if sse_lim <= sse_thresh:
                        return limit, True
                    out_val = limit

                lo_v, hi_v = in_val, out_val
                warm_cur = in_warm
                for _ in range(8):
                    if abs(hi_v - lo_v) <= 2e-3:
                        break
                    mid = 0.5 * (lo_v + hi_v)
                    s_m, w_m = _profile_sse(mid, warm_cur)
                    if s_m <= sse_thresh:
                        lo_v, warm_cur = mid, w_m
                    else:
                        hi_v = mid
                return 0.5 * (lo_v + hi_v), False

            lo_bound, lo_hit = _scan_side(-1)
            hi_bound, hi_hit = _scan_side(+1)
            profile_bounds[pname] = {
                "estimate": best_th[j],
                "ci95_low": lo_bound,
                "ci95_high": hi_bound,
                "ci95_width": hi_bound - lo_bound,
                "hits_lower_domain_bound": lo_hit,
                "hits_upper_domain_bound": hi_hit,
            }

    return {
        "observed_metabolites": list(obs_keys),
        "fitted_ratios": {
            "alpha_pdh": best_ratios.alpha_pdh,
            "phi_pc": best_ratios.phi_pc,
            "phi_unlab_oaa": best_ratios.phi_unlab_oaa,
            "phi_gln": best_ratios.phi_gln,
            "phi_post_akg": best_ratios.phi_post_akg,
        },
        "sse": best_sse,
        "rmse": rmse,
        "max_abs_mid_error": max_abs_err,
        "predicted_mids": {k: list(v) for k, v in pred_sol["mids"].items()},
        "predicted_ratios": pred_sol["ratios_summary"],
        "spectrum": spectrum,
        "sigma_mid_assumed": sig,
        "profile_bounds_95": profile_bounds,
    }


def compute_nuisance_bands(
    pyruvate_mid: Sequence[float],
    observed_mids: dict[str, Sequence[float]],
    *,
    lactate_mid: Sequence[float] | None = None,
    co2_labeled_frac: float = 0.0,
    pc_oaa_scrambling: float = 0.5,
    baseline_fit: dict | None = None,
) -> dict:
    """Propagate MS1 positional-isomer unobservability and precursor-compartment choice.

    Sweeps all 9 extreme ``(w1, w2)`` pyruvate positional-isomer corners and,
    when ``lactate_mid`` is supplied, compares fits using bulk ``Pyruvate`` vs
    ``Lactate`` as the mitochondrial pyruvate proxy.
    """
    fit_pyr = (
        baseline_fit
        if baseline_fit is not None
        else fit_tca_flux_ratios(
            pyruvate_mid,
            observed_mids,
            co2_labeled_frac=co2_labeled_frac,
            pc_oaa_scrambling=pc_oaa_scrambling,
            compute_profile_bounds=False,
        )
    )
    warm = [fit_pyr["fitted_ratios"][p] for p in TCA_PARAM_NAMES]
    corner_fits: dict[str, dict[str, float]] = {}
    param_min = {p: float("inf") for p in TCA_PARAM_NAMES}
    param_max = {p: float("-inf") for p in TCA_PARAM_NAMES}
    for cname, weights in EXTREME_POSITIONAL_CORNERS:
        fit = fit_tca_flux_ratios(
            pyruvate_mid,
            observed_mids,
            positional_weights=weights,
            co2_labeled_frac=co2_labeled_frac,
            pc_oaa_scrambling=pc_oaa_scrambling,
            compute_profile_bounds=False,
            compute_spectrum=False,
            warm_start=warm,
        )
        fr = fit["fitted_ratios"]
        corner_fits[cname] = dict(fr)
        for p in TCA_PARAM_NAMES:
            if fr[p] < param_min[p]:
                param_min[p] = fr[p]
            if fr[p] > param_max[p]:
                param_max[p] = fr[p]

    positional_band = {
        p: {
            "min": param_min[p],
            "max": param_max[p],
            "span": param_max[p] - param_min[p],
        }
        for p in TCA_PARAM_NAMES
    }

    precursor_comparison: dict | None = None
    if lactate_mid is not None:
        fit_lac = fit_tca_flux_ratios(
            lactate_mid,
            observed_mids,
            co2_labeled_frac=co2_labeled_frac,
            pc_oaa_scrambling=pc_oaa_scrambling,
            compute_profile_bounds=False,
            compute_spectrum=False,
            warm_start=warm,
        )
        precursor_comparison = {
            "pyruvate_proxy_fit": fit_pyr["fitted_ratios"],
            "lactate_proxy_fit": fit_lac["fitted_ratios"],
            "pyruvate_proxy_rmse": fit_pyr["rmse"],
            "lactate_proxy_rmse": fit_lac["rmse"],
            "param_shift_lac_minus_pyr": {
                p: fit_lac["fitted_ratios"][p] - fit_pyr["fitted_ratios"][p]
                for p in TCA_PARAM_NAMES
            },
        }

    return {
        "n_positional_corners": len(EXTREME_POSITIONAL_CORNERS),
        "positional_skew_band": positional_band,
        "precursor_compartment_comparison": precursor_comparison,
    }


def decompose_g6p_shuffling(
    glucose_mid: Sequence[float],
    g6p_mid: Sequence[float],
) -> dict:
    """Decompose observed G6P (m+0..6) against Glucose (m+0..6) (Figure 2d analysis).

    Separates direct hexokinase phosphorylation ``f_HK = G6P_m6 / Glc_m6``
    (clamped to ``[0, 1]``), non-oxidative PPP / triose-shuffling excess
    ``f_shuf = sum_{k=1..5} max(0, G6P_k - f_HK * Glc_k)`` (capturing
    ``G6P m+4 > m+3``), and unlabeled glycogenolysis / dilution
    ``f_glycog = max(0, 1 - f_HK - f_shuf)``.
    """
    glc = validate_mid(glucose_mid, 7, "glucose_mid")
    g6p = validate_mid(g6p_mid, 7, "g6p_mid")
    glc_m6 = glc[6]
    g6p_m6 = g6p[6]
    if glc_m6 > 1e-12:
        f_hk_raw: float | None = g6p_m6 / glc_m6
        f_hk = min(max(f_hk_raw, 0.0), 1.0)
    else:
        f_hk_raw = None
        f_hk = 0.0

    excess_bins = {f"m+{k}": max(0.0, g6p[k] - f_hk * glc[k]) for k in range(1, 6)}
    f_shuf_raw = sum(excess_bins.values())
    f_shuf = min(f_shuf_raw, max(0.0, 1.0 - f_hk))
    f_glycog = max(0.0, 1.0 - f_hk - f_shuf)

    return {
        "glc_m6": glc_m6,
        "g6p_m6": g6p_m6,
        "g6p_m3": g6p[3],
        "g6p_m4": g6p[4],
        "g6p_m4_minus_m3": g6p[4] - g6p[3],
        "g6p_m4_gt_m3": bool(g6p[4] > g6p[3]),
        "f_hk_raw": f_hk_raw,
        "f_hk": f_hk,
        "f_shuf_raw": f_shuf_raw,
        "f_shuf": f_shuf,
        "f_glycog": f_glycog,
        "fraction_sum": f_hk + f_shuf + f_glycog,
        "intermediate_excess_bins": excess_bins,
    }


def analyze_ppp_purine_routing(
    glucose_mid: Sequence[float],
    r5p_mid: Sequence[float],
    purine_mids: dict[str, Sequence[float]],
) -> dict:
    """Quantify R5P m+5 ribose labeling vs purine nucleotide ring excess (Figure 2e)."""
    glc = validate_mid(glucose_mid, 7, "glucose_mid")
    r5p = validate_mid(r5p_mid, 6, "r5p_mid")
    r5p_labeled = max(0.0, 1.0 - r5p[0])
    r5p_m5 = r5p[5]
    r5p_m5_of_labeled = (r5p_m5 / r5p_labeled) if r5p_labeled > 1e-12 else None

    purine_out: dict[str, dict] = {}
    for name, raw_mid in sorted(purine_mids.items()):
        mid = validate_mid(raw_mid, 11, f"purine_mids[{name!r}]")
        labeled = max(0.0, 1.0 - mid[0])
        m5 = mid[5]
        gt_m5 = sum(mid[6:])
        lt_m5 = sum(mid[1:5])
        purine_out[name] = {
            "labeled_fraction": labeled,
            "m5_ribose_fraction": m5,
            "lt_m5_shuffled_fraction": lt_m5,
            "gt_m5_ring_excess_fraction": gt_m5,
            "m5_over_r5p_m5": (m5 / r5p_m5) if r5p_m5 > 1e-12 else None,
            "gt_m5_share_of_labeled": (gt_m5 / labeled) if labeled > 1e-12 else None,
            "labeled_minus_r5p_labeled": labeled - r5p_labeled,
        }

    return {
        "glc_m6": glc[6],
        "r5p_labeled_fraction": r5p_labeled,
        "r5p_m5_fraction": r5p_m5,
        "r5p_m5_over_labeled": r5p_m5_of_labeled,
        "r5p_m5_over_glc_m6": (r5p_m5 / glc[6]) if glc[6] > 1e-12 else None,
        "purines": purine_out,
    }


def _expm1_over_x(z: float) -> float:
    """Numerically stable ``(exp(z) - 1) / z`` across ``|z| -> 0``."""
    if abs(z) < 1e-7:
        return 1.0 + z * (0.5 + z * (1.0 / 6.0 + z / 24.0))
    return math.expm1(z) / z


def _dd1_exp(x: float, y: float) -> float:
    """First divided difference ``(exp(x) - exp(y)) / (x - y)`` smooth at ``x == y``."""
    return math.exp(y) * _expm1_over_x(x - y)


def _dd2_exp(x: float, y: float, z: float) -> float:
    """Second divided difference of ``exp(u)`` on ``(x, y, z)``, smooth across all coincidences."""
    a, b, c = sorted((x, y, z))
    span = c - a
    if span <= 0.05:
        # Exact shift-invariant Taylor expansion: exp(m) * sum_{n>=0} h_n(da,db,dc) / (n+2)!
        m = (a + b + c) / 3.0
        da = a - m
        db = b - m
        dc = c - m
        # Complete homogeneous symmetric polynomials h_n(da, db, dc)
        # h_0 = 1, h_1 = da+db+dc = 0, and recurrence via 1-var accumulation
        p_a = [1.0]
        for _ in range(9):
            p_a.append(p_a[-1] * da)
        # Convolve with powers of db, then dc
        q_ab = [0.0] * 10
        acc = 0.0
        for n in range(10):
            acc = acc * db + p_a[n]
            q_ab[n] = acc
        h_n = [0.0] * 10
        acc = 0.0
        for n in range(10):
            acc = acc * dc + q_ab[n]
            h_n[n] = acc
        total = 0.0
        fact = 2.0
        for n in range(10):
            total += h_n[n] / fact
            fact *= (n + 3)
        return math.exp(m) * total
    return (_dd1_exp(c, b) - _dd1_exp(b, a)) / span


def eval_three_compartment_transfer(
    times_min: Sequence[float],
    *,
    e_inf: float,
    k_b: float,
    k_bp: float,
    gamma_bp: float,
    k_pe: float,
    gamma_pe: float,
) -> dict[str, list[float]]:
    """Exact analytic solution of the 3-compartment Blood -> Placenta -> Embryo ODE.

    ODE system (zero initial enrichment at ``t = 0``):
      ``dE_B/dt = k_b  * (e_inf - E_B)``
      ``dE_P/dt = k_bp * (gamma_bp * E_B - E_P)``
      ``dE_E/dt = k_pe * (gamma_pe * E_P - E_E)``

    Uses exact divided differences of ``exp`` so coinciding rate constants
    (``|k_bp - k_b| < 1e-8``, ``|k_pe - k_bp| < 1e-8``, or triply equal) are
    evaluated smoothly to near machine precision without division by zero.
    """
    ei = _validate_finite_float(e_inf, "e_inf", min_val=0.0, max_val=1.5)
    kb = _validate_finite_float(k_b, "k_b", min_val=0.0, strict_min=True, max_val=100.0)
    kbp = _validate_finite_float(k_bp, "k_bp", min_val=0.0, strict_min=True, max_val=100.0)
    gbp = _validate_finite_float(gamma_bp, "gamma_bp", min_val=0.0, max_val=2.0)
    kpe = _validate_finite_float(k_pe, "k_pe", min_val=0.0, strict_min=True, max_val=100.0)
    gpe = _validate_finite_float(gamma_pe, "gamma_pe", min_val=0.0, max_val=2.0)

    eb_out: list[float] = []
    ep_out: list[float] = []
    ee_out: list[float] = []
    for idx, t_raw in enumerate(times_min):
        t = _validate_finite_float(t_raw, f"times_min[{idx}]", min_val=0.0, max_val=1e6)
        if t == 0.0:
            eb_out.append(0.0)
            ep_out.append(0.0)
            ee_out.append(0.0)
            continue
        g1_b = -math.expm1(-kb * t)
        g1_p = -math.expm1(-kbp * t)
        phi1_bp = t * _dd1_exp(-kb * t, -kbp * t)
        g2_bp = g1_p - kbp * phi1_bp

        g1_e = -math.expm1(-kpe * t)
        phi1_pe = t * _dd1_exp(-kbp * t, -kpe * t)
        g2_pe = g1_e - kpe * phi1_pe
        phi2_bpe = (t * t) * _dd2_exp(-kb * t, -kbp * t, -kpe * t)
        g3_bpe = g2_pe - kbp * kpe * phi2_bpe

        eb_out.append(ei * g1_b)
        ep_out.append(ei * gbp * g2_bp)
        ee_out.append(ei * gbp * gpe * g3_bpe)

    return {"blood": eb_out, "placenta": ep_out, "embryo": ee_out}


def fit_three_compartment_transfer(
    times_min: Sequence[float],
    blood_means: Sequence[float | None],
    placenta_means: Sequence[float | None],
    embryo_means: Sequence[float | None],
    *,
    tracer_name: str = "tracer",
) -> dict:
    """Fit 3-compartment Blood -> Placenta -> Embryo kinetics to cross-sectional timepoint means.

    Explicitly discloses that observations represent destructive serial litter
    sampling across independent cohorts rather than longitudinal same-embryo
    trajectories.
    """
    n_t = len(times_min)
    if n_t < 3 or len(blood_means) != n_t or len(placenta_means) != n_t or len(embryo_means) != n_t:
        raise InputError("times_min and all three compartment mean sequences must share length >= 3")
    t_clean = [_validate_finite_float(t, f"times_min[{i}]", min_val=0.0, max_val=1e5) for i, t in enumerate(times_min)]

    def _clean_series(seq: Sequence[float | None], label: str) -> list[float | None]:
        out: list[float | None] = []
        for i, v in enumerate(seq):
            if v is None:
                out.append(None)
            else:
                out.append(_validate_finite_float(v, f"{label}[{i}]", min_val=-0.05, max_val=1.5))
        return out

    b_obs = _clean_series(blood_means, "blood_means")
    p_obs = _clean_series(placenta_means, "placenta_means")
    e_obs = _clean_series(embryo_means, "embryo_means")

    b_nonnull = [v for v in b_obs if v is not None]
    p_nonnull = [v for v in p_obs if v is not None]
    e_nonnull = [v for v in e_obs if v is not None]
    if len(b_nonnull) < 2 or len(p_nonnull) < 2 or len(e_nonnull) < 2:
        raise InputError("Each compartment requires at least 2 observed timepoints")

    b_max = max(b_nonnull)
    p_max = max(p_nonnull)
    e_max = max(e_nonnull)
    e_inf_guess = max(b_max, 0.05)
    gbp_guess = min(max(p_max / max(e_inf_guess, 1e-6), 0.1), 1.5)
    gpe_guess = min(max(e_max / max(p_max, 1e-6), 0.1), 1.5)

    bounds = [
        (0.01, 1.20),   # e_inf
        (1e-3, 1.00),   # k_b (min^-1)
        (1e-3, 1.00),   # k_bp (min^-1)
        (0.01, 1.50),   # gamma_bp
        (1e-3, 1.00),   # k_pe (min^-1)
        (0.01, 1.50),   # gamma_pe
    ]

    def _from_u(u_vec: Sequence[float]) -> list[float]:
        out: list[float] = []
        for u, (lo, hi) in zip(u_vec, bounds):
            uc = min(max(float(u), -30.0), 30.0)
            sig = 1.0 / (1.0 + math.exp(-uc))
            out.append(lo + (hi - lo) * sig)
        return out

    def _to_u(p_vec: Sequence[float]) -> list[float]:
        out: list[float] = []
        for p, (lo, hi) in zip(p_vec, bounds):
            frac = min(max((float(p) - lo) / (hi - lo), 1e-4), 1.0 - 1e-4)
            out.append(math.log(frac / (1.0 - frac)))
        return out

    def _sse_u(u_vec: list[float]) -> float:
        params = _from_u(u_vec)
        pred = eval_three_compartment_transfer(
            t_clean,
            e_inf=params[0],
            k_b=params[1],
            k_bp=params[2],
            gamma_bp=params[3],
            k_pe=params[4],
            gamma_pe=params[5],
        )
        sse = 0.0
        for i in range(n_t):
            if b_obs[i] is not None:
                d = pred["blood"][i] - b_obs[i]
                sse += d * d
            if p_obs[i] is not None:
                d = pred["placenta"][i] - p_obs[i]
                sse += d * d
            if e_obs[i] is not None:
                d = pred["embryo"][i] - e_obs[i]
                sse += d * d
        return sse

    raw_starts = [
        [e_inf_guess, 0.04, 0.04, gbp_guess, 0.04, gpe_guess],
        [e_inf_guess * 1.05, 0.02, 0.02, gbp_guess, 0.02, gpe_guess],
        [e_inf_guess * 0.95, 0.10, 0.08, gbp_guess, 0.05, gpe_guess],
    ]
    u_starts = [_to_u(s) for s in raw_starts]
    best_u, best_sse = _multistart_optimize(
        _sse_u,
        u_starts,
        step=0.45,
        tol=1e-10,
        max_iter=180,
    )
    best_p = _from_u(best_u)
    pred = eval_three_compartment_transfer(
        t_clean,
        e_inf=best_p[0],
        k_b=best_p[1],
        k_bp=best_p[2],
        gamma_bp=best_p[3],
        k_pe=best_p[4],
        gamma_pe=best_p[5],
    )
    n_obs_total = len(b_nonnull) + len(p_nonnull) + len(e_nonnull)
    rmse = math.sqrt(best_sse / n_obs_total)

    return {
        "tracer": tracer_name,
        "sampling_design": "destructive_cross_sectional_serial_litter_cohorts",
        "destructive_serial_litter_sampling": True,
        "same_embryo_longitudinal_trajectory": False,
        "times_min": t_clean,
        "n_observed_means": n_obs_total,
        "fitted_params": {
            "e_inf": best_p[0],
            "k_b_per_min": best_p[1],
            "k_bp_per_min": best_p[2],
            "gamma_bp": best_p[3],
            "k_pe_per_min": best_p[4],
            "gamma_pe": best_p[5],
            "t_half_b_min": math.log(2.0) / best_p[1],
            "t_half_bp_min": math.log(2.0) / best_p[2],
            "t_half_pe_min": math.log(2.0) / best_p[4],
            "asymptotic_embryo_to_blood_ratio": best_p[3] * best_p[5],
        },
        "sse": best_sse,
        "rmse": rmse,
        "predicted": pred,
    }


def run_clean_checkout_identifiability_suite() -> dict:
    """Run all 5 mathematical identifiability proofs & synthetic recovery diagnostics.

    Requires ZERO external data files and executes in ~50-100 ms.
    """
    # Realistic Solmonson-like partial-enrichment Pyruvate MID
    pyr_mid = (0.72, 0.06, 0.05, 0.17)
    lac_mid_proxy = (0.64, 0.06, 0.06, 0.24)

    # ------------------------------------------------------------------
    # Theorem 1: Exact steady-state flux-scale invariance (lambda in {0.1, 1.0, 10.0})
    # ------------------------------------------------------------------
    base_fluxes = dict(
        v_pdh=0.625,
        v_ac_unlab=0.375,
        v_tca_return=0.75,
        v_pc=0.125,
        v_unlab_oaa=0.125,
        v_akg_from_cit=0.75,
        v_gln_in=0.25,
        v_suc_from_akg=0.875,
        v_post_akg_in=0.125,
    )
    sol_by_scale: dict[float, dict] = {}
    for lam in (0.1, 1.0, 10.0):
        scaled = {k: lam * v for k, v in base_fluxes.items()}
        r_lam = tca_ratios_from_absolute_fluxes(**scaled)
        sol_by_scale[lam] = solve_tca_steady_state(pyr_mid, r_lam)
    ref_mids = sol_by_scale[1.0]["mids"]
    max_diff_t1 = 0.0
    for lam in (0.1, 10.0):
        for k in ("citrate", "glutamate", "succinate", "malate"):
            for a, b in zip(ref_mids[k], sol_by_scale[lam]["mids"][k]):
                d = abs(a - b)
                if d > max_diff_t1:
                    max_diff_t1 = d

    # Also verify exact first-turn analytic match (OAA unlabeled: phi_unlab_oaa=1, phi_pc=0)
    ft_num = solve_tca_steady_state(
        pyr_mid,
        TcaFluxRatios(alpha_pdh=0.65, phi_pc=0.0, phi_unlab_oaa=1.0, phi_gln=0.20, phi_post_akg=0.12),
    )
    ft_ana = solve_tca_first_turn_analytic(pyr_mid, alpha_pdh=0.65, phi_gln=0.20, phi_post_akg=0.12)
    max_first_turn_err = max(
        abs(a - b)
        for k in ("citrate", "glutamate", "succinate", "malate")
        for a, b in zip(ft_num["mids"][k], ft_ana[k])
    )
    # Also verify closed-loop stationary-row replacement (rho == 1.0)
    closed_sol = solve_tca_steady_state(
        pyr_mid,
        TcaFluxRatios(alpha_pdh=0.65, phi_pc=0.0, phi_unlab_oaa=0.0, phi_gln=0.0, phi_post_akg=0.0),
    )

    theorem_1 = {
        "theorem_id": "T1_flux_scale_invariance",
        "statement": "Uniform scaling of all steady-state absolute fluxes by lambda in {0.1, 1.0, 10.0} leaves all steady-state MIDs identically invariant.",
        "scales_tested": [0.1, 1.0, 10.0],
        "max_abs_mid_diff": max_diff_t1,
        "first_turn_analytic_max_abs_error": max_first_turn_err,
        "closed_loop_rho_1_stationary_replaced": closed_sol["stationary_row_replaced"],
        "closed_loop_rho_1_max_sum_error": closed_sol["max_sum_error"],
        "passed": bool(
            max_diff_t1 <= 1e-15
            and max_first_turn_err <= 1e-15
            and closed_sol["stationary_row_replaced"]
            and closed_sol["max_sum_error"] <= 1e-14
        ),
    }

    # ------------------------------------------------------------------
    # Theorem 2: Kinetic turnover-vs-pool confounding ((v, C) -> (lambda*v, lambda*C))
    # ------------------------------------------------------------------
    t_grid = [0.0, 15.0, 30.0, 60.0, 120.0, 180.0, 240.0]
    v_b, c_b = 0.05, 1.0
    v_bp, c_p = 0.035, 1.0
    v_pe, c_e = 0.025, 1.0
    traj_base = eval_three_compartment_transfer(
        t_grid,
        e_inf=0.35,
        k_b=v_b / c_b,
        k_bp=v_bp / c_p,
        gamma_bp=0.92,
        k_pe=v_pe / c_e,
        gamma_pe=0.96,
    )
    max_diff_t2 = 0.0
    for lam in (0.5, 2.0, 5.0):
        traj_l = eval_three_compartment_transfer(
            t_grid,
            e_inf=0.35,
            k_b=(lam * v_b) / (lam * c_b),
            k_bp=(lam * v_bp) / (lam * c_p),
            gamma_bp=0.92,
            k_pe=(lam * v_pe) / (lam * c_e),
            gamma_pe=0.96,
        )
        for comp in ("blood", "placenta", "embryo"):
            for a, b in zip(traj_base[comp], traj_l[comp]):
                d = abs(a - b)
                if d > max_diff_t2:
                    max_diff_t2 = d

    theorem_2 = {
        "theorem_id": "T2_kinetic_turnover_pool_confounding",
        "statement": "Simultaneous scaling of compartment flux and pool size (v, C) -> (lambda*v, lambda*C) preserves k = v/C and yields identical enrichment trajectories.",
        "scales_tested": [0.5, 1.0, 2.0, 5.0],
        "max_abs_trajectory_diff": max_diff_t2,
        "passed": bool(max_diff_t2 == 0.0),
    }

    # ------------------------------------------------------------------
    # Theorem 3: Pre- vs post-AKGDH dilution confounding without Glutamate
    # (1 - phi_gln)*(1 - phi_post_akg) = 0.90 * 0.70 = 0.63 == 0.63 * 1.00
    # ------------------------------------------------------------------
    r_conf_a = TcaFluxRatios(alpha_pdh=0.68, phi_pc=0.14, phi_unlab_oaa=0.12, phi_gln=0.10, phi_post_akg=0.30)
    r_conf_b = TcaFluxRatios(alpha_pdh=0.68, phi_pc=0.14, phi_unlab_oaa=0.12, phi_gln=0.37, phi_post_akg=0.00)
    sol_a = solve_tca_steady_state(pyr_mid, r_conf_a)
    sol_b = solve_tca_steady_state(pyr_mid, r_conf_b)

    max_diff_non_glu = max(
        abs(x - y)
        for k in ("citrate", "succinate", "malate")
        for x, y in zip(sol_a["mids"][k], sol_b["mids"][k])
    )
    max_diff_glu = max(abs(x - y) for x, y in zip(sol_a["mids"]["glutamate"], sol_b["mids"]["glutamate"]))

    theorem_3 = {
        "theorem_id": "T3_pre_vs_post_akgdh_confounding_without_glutamate",
        "statement": "Holding (1 - phi_gln)*(1 - phi_post_akg) = 0.63 constant produces identical Citrate, Succinate, and Malate MIDs (unidentifiable without Glutamate), while Glutamate MID separates them.",
        "pair_a": {"phi_gln": 0.10, "phi_post_akg": 0.30, "product_retention": 0.63},
        "pair_b": {"phi_gln": 0.37, "phi_post_akg": 0.00, "product_retention": 0.63},
        "max_abs_diff_cit_suc_mal": max_diff_non_glu,
        "max_abs_diff_glutamate": max_diff_glu,
        "resolved_by_glutamate": bool(max_diff_glu > 0.01),
        "passed": bool(max_diff_non_glu <= 1e-14 and max_diff_glu > 0.01),
    }

    # ------------------------------------------------------------------
    # Theorem 4: Spectral conditioning & 1D profile-likelihood bounds
    # Contrasting Cit+Glu+Suc+Mal vs Cit+Mal-only (plus Cit+Suc+Mal without Glu)
    # ------------------------------------------------------------------
    truth_ratios = TcaFluxRatios(
        alpha_pdh=0.68,
        phi_pc=0.16,
        phi_unlab_oaa=0.12,
        phi_gln=0.22,
        phi_post_akg=0.15,
    )
    truth_sol = solve_tca_steady_state(pyr_mid, truth_ratios)
    truth_mids = truth_sol["mids"]

    fit_full = fit_tca_flux_ratios(
        pyr_mid,
        truth_mids,
        sigma_mid=0.01,
        compute_profile_bounds=True,
    )
    fit_cit_mal = fit_tca_flux_ratios(
        pyr_mid,
        {"citrate": truth_mids["citrate"], "malate": truth_mids["malate"]},
        sigma_mid=0.01,
        compute_profile_bounds=True,
    )
    spec_no_glu = compute_tca_jacobian_and_spectrum(
        pyr_mid,
        truth_ratios,
        ("citrate", "succinate", "malate"),
    )

    theorem_4 = {
        "theorem_id": "T4_spectral_conditioning_and_profile_bounds",
        "statement": "Full 4-metabolite panel (Cit+Glu+Suc+Mal) yields full rank 5 and bounded profile intervals, whereas reduced Cit+Mal (or Cit+Suc+Mal without Glu) is rank-deficient with vanishing smallest eigenvalue.",
        "full_panel_cit_glu_suc_mal": {
            "rmse": fit_full["rmse"],
            "effective_rank": fit_full["spectrum"]["effective_rank"],
            "lambda_max": fit_full["spectrum"]["lambda_max"],
            "lambda_min": fit_full["spectrum"]["lambda_min"],
            "condition_number_jtj": fit_full["spectrum"]["condition_number_jtj"],
            "profile_bounds_95": fit_full["profile_bounds_95"],
        },
        "reduced_panel_cit_mal_only": {
            "rmse": fit_cit_mal["rmse"],
            "effective_rank": fit_cit_mal["spectrum"]["effective_rank"],
            "lambda_max": fit_cit_mal["spectrum"]["lambda_max"],
            "lambda_min": fit_cit_mal["spectrum"]["lambda_min"],
            "condition_number_jtj": fit_cit_mal["spectrum"]["condition_number_jtj"],
            "smallest_eigenvector": fit_cit_mal["spectrum"]["smallest_eigenvector"],
            "profile_bounds_95": fit_cit_mal["profile_bounds_95"],
        },
        "no_glutamate_panel_cit_suc_mal": {
            "effective_rank": spec_no_glu["effective_rank"],
            "lambda_max": spec_no_glu["lambda_max"],
            "lambda_min": spec_no_glu["lambda_min"],
            "condition_number_jtj": spec_no_glu["condition_number_jtj"],
            "smallest_eigenvector": spec_no_glu["smallest_eigenvector"],
        },
        "passed": bool(
            fit_full["spectrum"]["effective_rank"] == 5
            and fit_full["spectrum"]["condition_number_jtj"] is not None
            and fit_cit_mal["spectrum"]["effective_rank"] < 5
            and spec_no_glu["effective_rank"] == 4
            and abs(spec_no_glu["lambda_min"]) <= 1e-12
        ),
    }

    # ------------------------------------------------------------------
    # Theorem 5: Synthetic parameter recovery + MS1 positional & precursor nuisance bands
    # ------------------------------------------------------------------
    truth_dict = {
        "alpha_pdh": truth_ratios.alpha_pdh,
        "phi_pc": truth_ratios.phi_pc,
        "phi_unlab_oaa": truth_ratios.phi_unlab_oaa,
        "phi_gln": truth_ratios.phi_gln,
        "phi_post_akg": truth_ratios.phi_post_akg,
    }
    recovery_errs = {
        p: abs(fit_full["fitted_ratios"][p] - truth_dict[p]) for p in TCA_PARAM_NAMES
    }
    max_rec_err = max(recovery_errs.values())
    nuisance = compute_nuisance_bands(
        pyr_mid,
        truth_mids,
        lactate_mid=lac_mid_proxy,
        baseline_fit=fit_full,
    )

    theorem_5 = {
        "theorem_id": "T5_synthetic_recovery_and_nuisance_bands",
        "statement": "Noiseless full-panel synthetic recovery achieves < 1e-4 parameter error, while MS1 positional-skew and Pyruvate-vs-Lactate precursor choice induce explicit structural nuisance bands.",
        "pyruvate_mid": list(pyr_mid),
        "lactate_proxy_mid": list(lac_mid_proxy),
        "ground_truth": truth_dict,
        "recovered": fit_full["fitted_ratios"],
        "max_param_recovery_error": max_rec_err,
        "recovery_errors": recovery_errs,
        "nuisance_bands": nuisance,
        "passed": bool(
            max_rec_err < 1e-4
            and abs(nuisance["precursor_compartment_comparison"]["param_shift_lac_minus_pyr"]["alpha_pdh"]) > 0.05
        ),
    }

    theorems = [theorem_1, theorem_2, theorem_3, theorem_4, theorem_5]
    return {
        "all_passed": all(t["passed"] for t in theorems),
        "n_theorems": len(theorems),
        "theorems": {t["theorem_id"]: t for t in theorems},
    }
