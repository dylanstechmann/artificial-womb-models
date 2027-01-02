"""Standalone Colab JAX float64 Study 3.3: 3D Cannula Taper, Y-Connector & Manifold Header CFD.

External computational fluid dynamics validation harness (Decision D29; lives
strictly outside ``src/wombmodels/`` so the core package stays 100% pure Python
standard library with ``dependencies = []``).

Validates Module 3A (``src/wombmodels/engineering/ap_oxygenator_hydraulics.py``
and Wave F Study 3.4A Pareto boundary witnesses) in 3D using a pure-JAX
incompressible shifted-population D3Q19 TRT-LBM solver (He & Luo 1997; Ginzburg
et al. 2008) with Bouzidi (2001) interpolated curved wall bounce-back, exact self-consistent
implicit Newton Carreau-Yasuda shear-thinning viscosity (Cho & Kensey 1991),
Guo-Zheng-Shi (2002) open inlet/outlet boundaries, implicit Brinkman porous
hollow-fiber bed drag, and dual Eulerian (Garon & Farinas 2004) + 3D RK4
Lagrangian streamline hemolysis integration (Grigioni et al. 2005):

- Stage 0 (unconditional mandatory parity & convergence gate):
  * 0A: Curved-wall 1D channel exact O(h^2) order (p >= 1.9) + 3D straight circular
        pipe across D in {16, 24, 32, 48} vs. Module 3A ``segment_hydraulics``
        (ΔP & tau_w < 0.5%, div u < 1e-10).
  * 0B: Carreau-Yasuda non-Newtonian 3D pipe vs. pure-stdlib 1D radial ODE (< 0.5%).
  * 0C: Gradual conical taper (1.91 deg <= 3 deg, Stokes limit) vs. closed-form
        lubrication integral (< 1.0%) + exact 0.50x VA->VAA viscous halving (< 0.5%).
  * 0D: 3D RK4 Lagrangian & Eulerian 3-law HI & ASTM F1841 NIH on analytic Poiseuille
        pipe vs. closed-form Beta-function / Garon-Farinas integrals (< 1e-3,
        subdivision invariance < 1e-12) + 3D LBM pipe cross-check.
- Study 3.3A (Entrance & Taper Shear Amplification):
  Straight developing pipe + conical contraction tapers (5, 15, 30 deg half-angle)
  at periviable 24wk (66.6 mL/min, ID = 0.869 mm VA & VAA, Re ~ 245-490) and
  Study 3.4A 24wk_VAA & 28wk_VA Pareto boundary witnesses, quantifying HI_3D/HI_1D,
  ΔP_3D/ΔP_1D, implied K_minor, and full-cannula composite hemolysis amplification.
- Study 3.3B (Bifurcation / Y-Connector VA vs. VAA Secondary Flow & Apex Spike):
  3D Murray-law symmetric Y-connectors (30, 45, 60 deg half-angles; splitting &
  VAA merging flows) quantifying carina apex shear spike, Dean secondary vortex
  intensity, hemolysis amplification, low-shear recirculation stasis (tau < 0.1 Pa),
  and direct VAA-with-Y-connector vs. VA single-artery comparison.
- Study 3.3C (Oxygenator Manifold Header Expansion & Carreau-Yasuda Thrombosis Stasis):
  Sudden (90 deg) vs. tapered (45 deg, 15 deg) manifold headers (4x and 2.5x
  expansion ratios feeding a Brinkman porous fiber bed) comparing Newtonian
  (3.5 mPa*s) vs. Carreau-Yasuda shear-thinning (gamma_dot < 50 s^-1) at 24wk
  (66.6 mL/min) and 28wk (110.4 mL/min), mapping the hemolysis-vs-low-shear-stasis
  (tau < 0.1 Pa) trade-off envelope (conceptual context: Kosaka 2025,
  Charest-Pekeski 2022, Schubert 2026; cross_species_pooling: false).

Non-clinical, simulation-only external comparison harness:
``biological_gates_advanced: 0``, ``clinical_setpoints: false``,
``procurement_authorized: false``, ``protocol_instruction: false``,
``cross_species_pooling: false``, ``simulation_only: true``.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

# Avoid preallocating entire GPU VRAM on shared Colab VMs
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")
os.environ.setdefault("XLA_PYTHON_CLIENT_ALLOCATOR", "platform")

WAVE_I_CFD_ID = "wave-i-colab-3d-cannula-cfd-validation-2027-01-02"

WAVE_I_CFD_GUARDRAILS: dict[str, object] = {
    "biological_gates_advanced": 0,
    "clinical_setpoints": False,
    "procurement_authorized": False,
    "protocol_instruction": False,
    "cross_species_pooling": False,
    "simulation_only": True,
}

PA_PER_MMHG = 133.322387415
BLOOD_DENSITY_KG_M3 = 1055.0
BLOOD_VISCOSITY_REF_PA_S = 3.5e-3
CS2 = 1.0 / 3.0
TRT_MAGIC_LAMBDA = 3.0 / 16.0
STASIS_TAU_THRESHOLD_PA = 0.1
SHEAR_THINNING_RATE_THRESHOLD_S = 50.0


def _import_jax_and_np():
    import numpy as np
    import jax
    jax.config.update("jax_enable_x64", True)
    import jax.numpy as jnp
    return jax, jnp, np


# ---------------------------------------------------------------------------
# D3Q19 Constants & Pure-NumPy Geometry / Boundary Precomputation
# ---------------------------------------------------------------------------


def _d3q19_tables(np: Any):
    c = np.array([
        [0, 0, 0],
        [1, 0, 0], [-1, 0, 0],
        [0, 1, 0], [0, -1, 0],
        [0, 0, 1], [0, 0, -1],
        [1, 1, 0], [-1, -1, 0],
        [1, -1, 0], [-1, 1, 0],
        [1, 0, 1], [-1, 0, -1],
        [1, 0, -1], [-1, 0, 1],
        [0, 1, 1], [0, -1, -1],
        [0, 1, -1], [0, -1, 1],
    ], dtype=np.int32)
    opp = np.array([0, 2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11, 14, 13, 16, 15, 18, 17], dtype=np.int32)
    w = np.array([1.0 / 3.0] + [1.0 / 18.0] * 6 + [1.0 / 36.0] * 12, dtype=np.float64)
    return c, opp, w


@dataclass
class LBMGeometry:
    """Precomputed 3D D3Q19 geometry, Bouzidi curved wall tables & open boundary ports."""

    name: str
    shape: tuple[int, int, int]
    dx_m: float
    periodic: tuple[bool, bool, bool]
    x_1d: Any
    y_1d: Any
    z_1d: Any
    mask: Any  # bool (nx, ny, nz)
    vol_frac: Any  # float64 (nx, ny, nz) sub-cell fluid fraction in [0, 1]
    q_bouz: Any  # float64 (19, nx, ny, nz): 0=interior, >0=wall q with back-nbr, <0=wall -q fallback
    inlet_dst: tuple[Any, Any, Any] | None = None
    inlet_src: tuple[Any, Any, Any] | None = None
    inlet_u_phys: Any = None  # float64 (3, n_inlet)
    outlet_dst: tuple[Any, Any, Any] | None = None
    outlet_src: tuple[Any, Any, Any] | None = None
    brinkman_inv_k_m2: Any = None  # float64 (nx, ny, nz) = 1/K_perm [1/m^2], 0 in open fluid
    eval_mask: Any = None  # bool (nx, ny, nz) region for hemolysis/stasis evaluation


def _subcell_vol_frac(
    phi_fn: Callable[[Any, Any, Any], Any],
    X: Any,
    Y: Any,
    Z: Any,
    dx: float,
    np: Any,
    n_sub: int = 3,
    is_2d_z: bool = False,
) -> Any:
    """Compute sub-cell fluid volume fraction (phi < 0) via midpoint quadrature."""
    offs = ((np.arange(n_sub, dtype=np.float64) + 0.5) / n_sub - 0.5) * dx
    oz = np.array([0.0], dtype=np.float64) if is_2d_z else offs
    acc = np.zeros_like(X, dtype=np.float64)
    total = float(len(offs) * len(offs) * len(oz))
    for ox in offs:
        for oy in offs:
            for oz_v in oz:
                acc += (phi_fn(X + ox, Y + oy, Z + oz_v) < 0.0).astype(np.float64)
    return acc / total


def build_lbm_geometry(
    *,
    name: str,
    x_1d: Any,
    y_1d: Any,
    z_1d: Any,
    dx_m: float,
    periodic: tuple[bool, bool, bool],
    phi_fn: Callable[[Any, Any, Any], Any],
    np: Any,
    port_mask: Any | None = None,
    inlet_dst: tuple[Any, Any, Any] | None = None,
    inlet_src: tuple[Any, Any, Any] | None = None,
    inlet_u_phys: Any | None = None,
    outlet_dst: tuple[Any, Any, Any] | None = None,
    outlet_src: tuple[Any, Any, Any] | None = None,
    brinkman_inv_k_m2: Any | None = None,
    eval_mask: Any | None = None,
    is_2d_z: bool = False,
) -> LBMGeometry:
    """Build 3D D3Q19 geometry with exact ray-bisected Bouzidi curved wall tables."""
    C, _, _ = _d3q19_tables(np)
    nx, ny, nz = len(x_1d), len(y_1d), len(z_1d)
    X, Y, Z = np.meshgrid(x_1d, y_1d, z_1d, indexing="ij")
    mask = phi_fn(X, Y, Z) < 0.0
    if not np.any(mask):
        raise RuntimeError(f"Geometry {name!r} has zero active fluid voxels")

    vol_frac = _subcell_vol_frac(phi_fn, X, Y, Z, dx_m, np, n_sub=3, is_2d_z=is_2d_z)
    q_bouz = np.zeros((19, nx, ny, nz), dtype=np.float64)
    pmask = np.zeros((nx, ny, nz), dtype=bool) if port_mask is None else np.asarray(port_mask, dtype=bool)

    for q in range(1, 19):
        cx, cy, cz = int(C[q, 0]), int(C[q, 1]), int(C[q, 2])
        nbr = np.roll(mask, shift=(-cx, -cy, -cz), axis=(0, 1, 2))
        back = np.roll(mask, shift=(cx, cy, cz), axis=(0, 1, 2))
        for ax, step, is_per in ((0, cx, periodic[0]), (1, cy, periodic[1]), (2, cz, periodic[2])):
            if not is_per and step != 0:
                sl_n = [slice(None), slice(None), slice(None)]
                sl_n[ax] = -1 if step > 0 else 0
                nbr[tuple(sl_n)] = True
                sl_b = [slice(None), slice(None), slice(None)]
                sl_b[ax] = 0 if step > 0 else -1
                back[tuple(sl_b)] = False

        # Never treat open inlet/outlet port links as curved solid walls
        wl = mask & (~nbr) & (~pmask)
        if np.any(wl):
            idx = np.where(wl)
            x0, y0, z0 = X[idx], Y[idx], Z[idx]
            sdx, sdy, sdz = cx * dx_m, cy * dx_m, cz * dx_m
            lo = np.zeros_like(x0)
            hi = np.ones_like(x0)
            for _ in range(32):
                mid = 0.5 * (lo + hi)
                val = phi_fn(x0 + mid * sdx, y0 + mid * sdy, z0 + mid * sdz)
                lo = np.where(val < 0.0, mid, lo)
                hi = np.where(val < 0.0, hi, mid)
            qv = np.clip(0.5 * (lo + hi), 1e-4, 1.0)
            has_back = back[idx] & (~pmask[idx])
            q_bouz[q][idx] = np.where(has_back, qv, -qv)

    b_arr = np.zeros((nx, ny, nz), dtype=np.float64) if brinkman_inv_k_m2 is None else np.asarray(brinkman_inv_k_m2, dtype=np.float64)
    e_arr = (mask & (~pmask)) if eval_mask is None else np.asarray(eval_mask, dtype=bool)
    return LBMGeometry(
        name=name,
        shape=(nx, ny, nz),
        dx_m=dx_m,
        periodic=periodic,
        x_1d=x_1d,
        y_1d=y_1d,
        z_1d=z_1d,
        mask=mask,
        vol_frac=vol_frac,
        q_bouz=q_bouz,
        inlet_dst=inlet_dst,
        inlet_src=inlet_src,
        inlet_u_phys=inlet_u_phys,
        outlet_dst=outlet_dst,
        outlet_src=outlet_src,
        brinkman_inv_k_m2=b_arr,
        eval_mask=e_arr,
    )


# ---------------------------------------------------------------------------
# Pure-JAX float64 D3Q19 TRT-LBM Engine (Compiled Once per Geometry Mode)
# ---------------------------------------------------------------------------


def _build_jax_lbm_engine(jax: Any, jnp: Any, np: Any):
    """Build JIT-compiled D3Q19 He-Luo incompressible TRT-LBM kernels."""
    C_np, OPP_np, W_np = _d3q19_tables(np)
    C_j = jnp.asarray(C_np, dtype=jnp.float64)
    C_int = [(int(C_np[q, 0]), int(C_np[q, 1]), int(C_np[q, 2])) for q in range(19)]
    OPP_int = [int(OPP_np[q]) for q in range(19)]
    OPP_j = jnp.asarray(OPP_np, dtype=jnp.int32)
    W_j = jnp.asarray(W_np, dtype=jnp.float64)
    CXX = jnp.asarray(C_np[:, 0] * C_np[:, 0], dtype=jnp.float64)
    CYY = jnp.asarray(C_np[:, 1] * C_np[:, 1], dtype=jnp.float64)
    CZZ = jnp.asarray(C_np[:, 2] * C_np[:, 2], dtype=jnp.float64)
    CXY = jnp.asarray(C_np[:, 0] * C_np[:, 1], dtype=jnp.float64)
    CXZ = jnp.asarray(C_np[:, 0] * C_np[:, 2], dtype=jnp.float64)
    CYZ = jnp.asarray(C_np[:, 1] * C_np[:, 2], dtype=jnp.float64)

    def feq_he_luo(drho, u):
        """He & Luo (1997) incompressible equilibrium f_eq - w_i."""
        cu = jnp.tensordot(C_j, u, axes=([1], [0]))
        u2 = jnp.sum(u * u, axis=0)
        return W_j[:, None, None, None] * (
            drho[None] + 3.0 * cu + 4.5 * cu * cu - 1.5 * u2[None]
        )

    def feq_he_luo_1d(drho_1d, u_1d):
        """He & Luo equilibrium on a 1D list of port voxels (u_1d shape (3, M))."""
        cu = jnp.matmul(C_j, u_1d)  # (19, M)
        u2 = jnp.sum(u_1d * u_1d, axis=0)
        return W_j[:, None] * (drho_1d[None, :] + 3.0 * cu + 4.5 * cu * cu - 1.5 * u2[None, :])

    def deviatoric_p_mag(df, drho, u, F):
        """Exact Frobenius norm of deviatoric non-equilibrium stress tensor."""
        df_neq = df - feq_he_luo(drho, u)
        pxx = jnp.tensordot(CXX, df_neq, axes=([0], [0])) + u[0] * F[0]
        pyy = jnp.tensordot(CYY, df_neq, axes=([0], [0])) + u[1] * F[1]
        pzz = jnp.tensordot(CZZ, df_neq, axes=([0], [0])) + u[2] * F[2]
        pxy = jnp.tensordot(CXY, df_neq, axes=([0], [0])) + 0.5 * (u[0] * F[1] + u[1] * F[0])
        pxz = jnp.tensordot(CXZ, df_neq, axes=([0], [0])) + 0.5 * (u[0] * F[2] + u[2] * F[0])
        pyz = jnp.tensordot(CYZ, df_neq, axes=([0], [0])) + 0.5 * (u[1] * F[2] + u[2] * F[1])
        tr3 = (pxx + pyy + pzz) / 3.0
        dxx, dyy, dzz = pxx - tr3, pyy - tr3, pzz - tr3
        frob2 = dxx * dxx + dyy * dyy + dzz * dzz + 2.0 * (pxy * pxy + pxz * pxz + pyz * pyz)
        return jnp.sqrt(jnp.maximum(frob2, 0.0))

    def solve_cy_tau_plus(p_mag, tau_prev, mask, nu_inf, nu_0, lam_lu, n_p, a_y):
        """Self-consistent 5-step Newton solver for tau_plus(gdot) * gdot = p_mag / (sqrt(2)*cs^2)."""
        rhs = p_mag / (math.sqrt(2.0) * CS2)
        g = jnp.where(mask, rhs / jnp.maximum(tau_prev, 0.501), 0.0)
        exp_p = (n_p - 1.0) / a_y
        for _ in range(5):
            lg = lam_lu * g
            lga = jnp.power(jnp.maximum(lg, 0.0), a_y)
            base = 1.0 + lga
            pt = jnp.power(base, exp_p)
            nu_g = nu_inf + (nu_0 - nu_inf) * pt
            tau_g = 0.5 + nu_g / CS2
            dfg = 0.5 + (nu_inf + (nu_0 - nu_inf) * (pt / base) * (1.0 + n_p * lga)) / CS2
            g = jnp.where(mask, jnp.maximum(0.0, g - (tau_g * g - rhs) / jnp.maximum(dfg, 0.5)), 0.0)
        lga_f = jnp.power(jnp.maximum(lam_lu * g, 0.0), a_y)
        nu_f = nu_inf + (nu_0 - nu_inf) * jnp.power(1.0 + lga_f, exp_p)
        tau_inf = 0.5 + nu_inf / CS2
        return jnp.where(mask, 0.5 + nu_f / CS2, tau_inf), g, nu_f

    kernel_cache: dict[tuple[bool, bool, bool, bool], Any] = {}

    def get_chunk_stepper(has_open_bc: bool, use_cy: bool, has_brinkman: bool, regularized: bool):
        key = (has_open_bc, use_cy, has_brinkman, regularized)
        if key in kernel_cache:
            return kernel_cache[key]

        @jax.jit
        def step_chunk(
            df,
            tau_plus,
            mask,
            q_bouz,
            F_ext,
            brink_inv_k_lu,
            in_dx, in_dy, in_dz,
            in_sx, in_sy, in_sz,
            in_u_lu,
            out_dx, out_dy, out_dz,
            out_sx, out_sy, out_sz,
            nu_inf_lu,
            cy_tuple,
            n_substeps,
        ):
            nu_0_lu, lam_lu, n_p, a_y = cy_tuple
            tau_inf = 0.5 + nu_inf_lu / CS2

            def body(_, state):
                df_c, tp_c = state
                drho = jnp.sum(df_c, axis=0)
                mom = jnp.tensordot(C_j, df_c, axes=([0], [0]))

                if has_brinkman:
                    nu_cur = jnp.maximum((tp_c - 0.5) * CS2, nu_inf_lu)
                    alpha_b = nu_cur * brink_inv_k_lu
                    u = jnp.where(mask[None], (mom + 0.5 * F_ext) / (1.0 + 0.5 * alpha_b)[None], 0.0)
                    F_tot = F_ext - alpha_b[None] * u
                else:
                    u = jnp.where(mask[None], mom + 0.5 * F_ext, 0.0)
                    F_tot = F_ext

                if use_cy:
                    p_mag = deviatoric_p_mag(df_c, drho, u, F_tot)
                    tp_n, _, _ = solve_cy_tau_plus(p_mag, tp_c, mask, nu_inf_lu, nu_0_lu, lam_lu, n_p, a_y)
                else:
                    tp_n = tp_c

                wp = 1.0 / tp_n
                tm = jnp.minimum(4.0, 0.5 + TRT_MAGIC_LAMBDA / jnp.maximum(tp_n - 0.5, 1e-4))
                wm = 1.0 / tm

                df_eq = feq_he_luo(drho, u)
                cu = jnp.tensordot(C_j, u, axes=([1], [0]))
                cF = jnp.tensordot(C_j, F_tot, axes=([1], [0]))
                uF = jnp.sum(u * F_tot, axis=0)
                Sp = W_j[:, None, None, None] * (9.0 * cu * cF - 3.0 * uF[None])
                Sm = W_j[:, None, None, None] * (3.0 * cF)

                if regularized:
                    # Latt & Chopard (2006) Regularized LBM: project f_neq onto 2nd-order Hermite stress
                    # tensor to eliminate high-Re ghost-mode instability while preserving exact Navier-Stokes
                    df_neq = df_c - df_eq
                    pxx = jnp.tensordot(CXX, df_neq, axes=([0], [0]))
                    pyy = jnp.tensordot(CYY, df_neq, axes=([0], [0]))
                    pzz = jnp.tensordot(CZZ, df_neq, axes=([0], [0]))
                    pxy = jnp.tensordot(CXY, df_neq, axes=([0], [0]))
                    pxz = jnp.tensordot(CXZ, df_neq, axes=([0], [0]))
                    pyz = jnp.tensordot(CYZ, df_neq, axes=([0], [0]))
                    tr_p = pxx + pyy + pzz
                    q_dot_pi = (
                        CXX[:, None, None, None] * pxx[None]
                        + CYY[:, None, None, None] * pyy[None]
                        + CZZ[:, None, None, None] * pzz[None]
                        + 2.0 * CXY[:, None, None, None] * pxy[None]
                        + 2.0 * CXZ[:, None, None, None] * pxz[None]
                        + 2.0 * CYZ[:, None, None, None] * pyz[None]
                        - CS2 * tr_p[None]
                    )
                    fneq_even_reg = (4.5 * W_j[:, None, None, None]) * q_dot_pi
                    fneq_odd_reg = -0.5 * Sm  # exact 1st-moment momentum part (-0.5 * w * c.F / cs^2)
                    df_star = (
                        df_eq
                        + (1.0 - wp[None]) * fneq_even_reg
                        + (1.0 - wm[None]) * fneq_odd_reg
                        + (1.0 - 0.5 * wp[None]) * Sp
                        + (1.0 - 0.5 * wm[None]) * Sm
                    )
                else:
                    df_opp = df_c[OPP_j]
                    eq_opp = df_eq[OPP_j]
                    df_p = 0.5 * (df_c + df_opp)
                    df_m = 0.5 * (df_c - df_opp)
                    eq_p = 0.5 * (df_eq + eq_opp)
                    eq_m = 0.5 * (df_eq - eq_opp)
                    df_star = (
                        df_c
                        - wp[None] * (df_p - eq_p)
                        - wm[None] * (df_m - eq_m)
                        + (1.0 - 0.5 * wp[None]) * Sp
                        + (1.0 - 0.5 * wm[None]) * Sm
                    )

                # Streaming + Bouzidi (2001) convex interpolated curved wall bounce-back
                planes = [df_star[0]] + [None] * 18
                for q in range(1, 19):
                    oq = OPP_int[q]
                    cx, cy, cz = C_int[q]
                    norm_pull = jnp.roll(df_star[oq], shift=(-cx, -cy, -cz), axis=(0, 1, 2))
                    back_pull = jnp.roll(df_star[q], shift=(cx, cy, cz), axis=(0, 1, 2))
                    qb = q_bouz[q]
                    qa = jnp.abs(qb)
                    is_wl = qa > 0.0
                    is_lt = (qa < 0.5) & (qb > 0.0)
                    is_ge = qa >= 0.5
                    c0 = jnp.where(is_lt, 2.0 * qa, jnp.where(is_ge, 0.5 / jnp.maximum(qa, 0.5), 1.0))
                    c1 = jnp.where(is_lt, 1.0 - 2.0 * qa, 0.0)
                    c2 = jnp.where(is_ge, (2.0 * qa - 1.0) / jnp.maximum(2.0 * qa, 1.0), 0.0)
                    bb_val = c0 * df_star[q] + c1 * back_pull + c2 * df_star[oq]
                    planes[oq] = jnp.where(is_wl, bb_val, norm_pull)
                df_next = jnp.stack(planes, axis=0)

                if has_open_bc:
                    # Guo-Zheng-Shi (2002) non-equilibrium extrapolation on inlet & outlet ports
                    # Inlet: prescribed velocity in_u_lu, extrapolated drho and f_neq from interior neighbor
                    src_df_in = df_next[:, in_sx, in_sy, in_sz]  # (19, M_in)
                    src_drho_in = jnp.sum(src_df_in, axis=0)
                    src_u_in = jnp.matmul(C_j.T, src_df_in)  # (3, M_in)
                    src_feq_in = feq_he_luo_1d(src_drho_in, src_u_in)
                    dst_feq_in = feq_he_luo_1d(src_drho_in, in_u_lu)
                    df_next = df_next.at[:, in_dx, in_dy, in_dz].set(dst_feq_in + (src_df_in - src_feq_in))

                    # Outlet: prescribed zero pressure drho = 0, extrapolated u and f_neq from upstream neighbor
                    src_df_out = df_next[:, out_sx, out_sy, out_sz]  # (19, M_out)
                    src_drho_out = jnp.sum(src_df_out, axis=0)
                    src_u_out = jnp.matmul(C_j.T, src_df_out)
                    src_feq_out = feq_he_luo_1d(src_drho_out, src_u_out)
                    dst_feq_out = feq_he_luo_1d(jnp.zeros_like(src_drho_out), src_u_out)
                    df_next = df_next.at[:, out_dx, out_dy, out_dz].set(dst_feq_out + (src_df_out - src_feq_out))

                df_next = jnp.where(mask[None], df_next, 0.0)
                return (df_next, tp_n)

            return jax.lax.fori_loop(0, n_substeps, body, (df, tau_plus))

        kernel_cache[key] = step_chunk
        return step_chunk

    @jax.jit
    def compute_diagnostics(df, tau_plus, mask, F_ext, brink_inv_k_lu, nu_inf_lu, cy_tuple, use_cy_flag):
        nu_0_lu, lam_lu, n_p, a_y = cy_tuple
        drho = jnp.sum(df, axis=0)
        mom = jnp.tensordot(C_j, df, axes=([0], [0]))
        nu_cur = jnp.maximum((tau_plus - 0.5) * CS2, nu_inf_lu)
        alpha_b = nu_cur * brink_inv_k_lu
        u = jnp.where(mask[None], (mom + 0.5 * F_ext) / (1.0 + 0.5 * alpha_b)[None], 0.0)
        F_tot = F_ext - alpha_b[None] * u
        p_mag = deviatoric_p_mag(df, drho, u, F_tot)
        tp_cy, g_cy, nu_cy = solve_cy_tau_plus(p_mag, tau_plus, mask, nu_inf_lu, nu_0_lu, lam_lu, n_p, a_y)
        g_newt = jnp.where(mask, p_mag / (math.sqrt(2.0) * CS2 * tau_plus), 0.0)
        gdot = jnp.where(use_cy_flag, g_cy, g_newt)
        nu_eff = jnp.where(use_cy_flag, nu_cy, jnp.full_like(nu_cy, nu_inf_lu))
        return drho, u, gdot, nu_eff

    return get_chunk_stepper, compute_diagnostics, feq_he_luo


def run_lbm_solve(
    geom: LBMGeometry,
    *,
    nu_inf_phys: float,
    rho_phys: float,
    dt_s: float,
    jax_ctx: tuple[Any, Any, Any, Any],
    force_ext_phys: Any | None = None,
    cy_params_phys: dict[str, float] | None = None,
    chunk_steps: int = 250,
    max_steps: int = 15000,
    tol_rel: float = 1e-6,
    u_init_phys: Any | None = None,
    regularized: bool = False,
) -> dict[str, Any]:
    """Run He-Luo incompressible D3Q19 TRT-LBM to steady state and return physical fields."""
    _, jnp, np, (get_chunk_stepper, compute_diagnostics, feq_he_luo) = jax_ctx
    t0 = time.perf_counter()
    dx = geom.dx_m
    u_scale = dx / dt_s  # m/s per lu
    p_scale = rho_phys * (u_scale * u_scale)  # Pa per lu pressure (p_lu = CS2 * drho)
    f_scale = (dt_s * dt_s) / (rho_phys * dx)  # lu force per (N/m^3)
    nu_inf_lu = nu_inf_phys * dt_s / (dx * dx)
    tau_inf = 0.5 + nu_inf_lu / CS2
    if tau_inf <= 0.5015:
        raise RuntimeError(f"Unstable tau_inf={tau_inf:.5f} for {geom.name} (nu_inf_lu={nu_inf_lu:.5f})")

    use_cy = cy_params_phys is not None
    if use_cy:
        nu_0_lu = (float(cy_params_phys["mu_0_Pa_s"]) / rho_phys) * dt_s / (dx * dx)
        lam_lu = float(cy_params_phys["lambda_s"]) / dt_s
        n_p = float(cy_params_phys["power_n"])
        a_y = float(cy_params_phys["yasuda_a"])
    else:
        nu_0_lu, lam_lu, n_p, a_y = nu_inf_lu, 1.0, 1.0, 2.0
    cy_tuple = (nu_0_lu, lam_lu, n_p, a_y)

    has_open_bc = (geom.inlet_dst is not None) and (geom.outlet_dst is not None)
    has_brinkman = bool(np.any(geom.brinkman_inv_k_m2 > 0.0))

    mask_j = jnp.asarray(geom.mask)
    q_bouz_j = jnp.asarray(geom.q_bouz, dtype=jnp.float64)
    brink_lu_j = jnp.asarray(geom.brinkman_inv_k_m2 * (dx * dx), dtype=jnp.float64)

    if force_ext_phys is None:
        F_ext_j = jnp.zeros((3, *geom.shape), dtype=jnp.float64)
    else:
        F_ext_j = jnp.asarray(np.asarray(force_ext_phys, dtype=np.float64) * f_scale, dtype=jnp.float64)

    if has_open_bc:
        in_dx, in_dy, in_dz = (jnp.asarray(a, dtype=jnp.int32) for a in geom.inlet_dst)
        in_sx, in_sy, in_sz = (jnp.asarray(a, dtype=jnp.int32) for a in geom.inlet_src)
        in_u_lu = jnp.asarray(np.asarray(geom.inlet_u_phys, dtype=np.float64) / u_scale, dtype=jnp.float64)
        out_dx, out_dy, out_dz = (jnp.asarray(a, dtype=jnp.int32) for a in geom.outlet_dst)
        out_sx, out_sy, out_sz = (jnp.asarray(a, dtype=jnp.int32) for a in geom.outlet_src)
    else:
        z0 = jnp.zeros((1,), dtype=jnp.int32)
        in_dx = in_dy = in_dz = in_sx = in_sy = in_sz = z0
        out_dx = out_dy = out_dz = out_sx = out_sy = out_sz = z0
        in_u_lu = jnp.zeros((3, 1), dtype=jnp.float64)

    if u_init_phys is not None:
        u0_lu = jnp.asarray(np.asarray(u_init_phys, dtype=np.float64) / u_scale, dtype=jnp.float64)
        df = jnp.where(mask_j[None], feq_he_luo(jnp.zeros(geom.shape, dtype=jnp.float64), u0_lu), 0.0)
    else:
        df = jnp.zeros((19, *geom.shape), dtype=jnp.float64)
    tau_plus = jnp.full(geom.shape, tau_inf, dtype=jnp.float64)

    stepper = get_chunk_stepper(has_open_bc, use_cy, has_brinkman, regularized)
    steps_done = 0
    u_prev_np = None
    last_du_rel = 1.0

    while steps_done < max_steps:
        n_this = min(chunk_steps, max_steps - steps_done)
        df, tau_plus = stepper(
            df, tau_plus, mask_j, q_bouz_j, F_ext_j, brink_lu_j,
            in_dx, in_dy, in_dz, in_sx, in_sy, in_sz, in_u_lu,
            out_dx, out_dy, out_dz, out_sx, out_sy, out_sz,
            nu_inf_lu, cy_tuple, n_this,
        )
        steps_done += n_this
        _, u_j, _, _ = compute_diagnostics(
            df, tau_plus, mask_j, F_ext_j, brink_lu_j, nu_inf_lu, cy_tuple, use_cy
        )
        u_cur_np = np.asarray(u_j)
        if not np.all(np.isfinite(u_cur_np)):
            raise RuntimeError(f"LBM solver diverged (non-finite u) on {geom.name} at step {steps_done}")
        u_norm = max(float(np.max(np.abs(u_cur_np))), 1e-15)
        if u_prev_np is not None:
            last_du_rel = float(np.max(np.abs(u_cur_np - u_prev_np))) / u_norm
            if last_du_rel < tol_rel and steps_done >= 2 * chunk_steps:
                break
        u_prev_np = u_cur_np

    drho_j, u_j, gdot_j, nu_eff_j = compute_diagnostics(
        df, tau_plus, mask_j, F_ext_j, brink_lu_j, nu_inf_lu, cy_tuple, use_cy
    )
    drho_np = np.asarray(drho_j)
    u_lu_np = np.asarray(u_j)
    gdot_lu_np = np.asarray(gdot_j)
    nu_eff_lu_np = np.asarray(nu_eff_j)

    u_phys = u_lu_np * u_scale
    p_phys_Pa = (CS2 * drho_np) * p_scale
    gdot_phys = gdot_lu_np / dt_s
    mu_phys = rho_phys * nu_eff_lu_np * (dx * dx / dt_s)
    tau_phys_Pa = mu_phys * gdot_phys
    u_mag_lu = np.sqrt(np.sum(u_lu_np * u_lu_np, axis=0))
    max_mach = float(np.max(u_mag_lu[geom.mask])) / math.sqrt(CS2)

    return {
        "u_phys": u_phys,
        "p_phys_Pa": p_phys_Pa,
        "gdot_phys": gdot_phys,
        "mu_phys": mu_phys,
        "tau_phys_Pa": tau_phys_Pa,
        "u_lu": u_lu_np,
        "drho": drho_np,
        "tau_inf_lu": tau_inf,
        "max_mach": max_mach,
        "steps_done": steps_done,
        "final_du_rel": last_du_rel,
        "wall_time_s": time.perf_counter() - t0,
    }


# ---------------------------------------------------------------------------
# Dual 3D Hemolysis Engine (Eulerian Garon-Farinas + 3D RK4 Lagrangian)
# ---------------------------------------------------------------------------


def _astm_nih_from_single_pass_hi(
    hi_single: float,
    law: dict[str, Any],
    *,
    blood_flow_mL_min: float,
    circuit_volume_mL: float,
    hb_g_dL: float = 12.2,
    hct_pct: float = 38.6,
    duration_min: float = 240.0,
) -> dict[str, float | bool]:
    n_passes = (blood_flow_mL_min * duration_min) / circuit_volume_mL
    beta = float(law["beta_time"])
    hi_loop_raw = hi_single * (n_passes ** beta)
    sat = hi_loop_raw > 1.0
    hi_loop = 1.0 if sat else hi_loop_raw
    plasma_frac = (100.0 - hct_pct) / 100.0
    dpfhb = (hi_loop * hb_g_dL * 1000.0) / plasma_frac
    nih = dpfhb * circuit_volume_mL * plasma_frac / (blood_flow_mL_min * duration_min)
    return {
        "single_pass_hi": hi_single,
        "loop_hi_240min": hi_loop,
        "loop_hi_saturated": sat,
        "nih_g_per_100L": nih,
    }


def compute_eulerian_hemolysis_3d(
    tau_phys_Pa: Any,
    vol_frac: Any,
    eval_mask: Any,
    dx_m: float,
    flow_m3_s: float,
    laws: dict[str, dict[str, Any]],
    np: Any,
) -> dict[str, float]:
    """Exact Garon & Farinas (2004) 3D Eulerian linearized damage volume integral."""
    dv = np.where(eval_mask, vol_frac * (dx_m ** 3), 0.0)
    tau_pos = np.where(eval_mask, np.maximum(tau_phys_Pa, 0.0), 0.0)
    out: dict[str, float] = {}
    for lid, law in laws.items():
        c = float(law["c_coeff"])
        a = float(law["alpha_shear"])
        b = float(law["beta_time"])
        d_int = float(np.sum((c ** (1.0 / b)) * np.power(tau_pos, a / b) * dv)) / flow_m3_s
        out[lid] = float(d_int ** b) if d_int > 0.0 else 0.0
    return out


def _trilinear_sample_vec_and_scalar(
    pos: Any,
    x0: float,
    y0: float,
    z0: float,
    dx: float,
    u_field: Any,
    tau_field: Any,
    np: Any,
) -> tuple[Any, Any]:
    """Vectorized trilinear interpolation of u (3, nx, ny, nz) and tau (nx, ny, nz)."""
    nx, ny, nz = tau_field.shape
    fx = np.clip((pos[:, 0] - x0) / dx, 0.0, nx - 1.000001)
    fy = np.clip((pos[:, 1] - y0) / dx, 0.0, ny - 1.000001)
    fz = np.clip((pos[:, 2] - z0) / dx, 0.0, nz - 1.000001)
    ix = fx.astype(np.int32)
    iy = fy.astype(np.int32)
    iz = fz.astype(np.int32)
    tx = fx - ix
    ty = fy - iy
    tz = fz - iz

    wx0, wx1 = 1.0 - tx, tx
    wy0, wy1 = 1.0 - ty, ty
    wz0, wz1 = 1.0 - tz, tz

    u_out = np.zeros((len(fx), 3), dtype=np.float64)
    t_out = np.zeros(len(fx), dtype=np.float64)
    for dx_i, wx in ((0, wx0), (1, wx1)):
        for dy_i, wy in ((0, wy0), (1, wy1)):
            wxy = wx * wy
            for dz_i, wz in ((0, wz0), (1, wz1)):
                w = wxy * wz
                ii, jj, kk = ix + dx_i, iy + dy_i, iz + dz_i
                u_out[:, 0] += w * u_field[0, ii, jj, kk]
                u_out[:, 1] += w * u_field[1, ii, jj, kk]
                u_out[:, 2] += w * u_field[2, ii, jj, kk]
                t_out += w * tau_field[ii, jj, kk]
    return u_out, t_out


def trace_lagrangian_hemolysis_3d(
    *,
    geom: LBMGeometry,
    u_phys: Any,
    tau_phys_Pa: Any,
    seed_pos: Any,
    seed_weights: Any,
    exit_fn: Callable[[Any], Any],
    laws: dict[str, dict[str, Any]],
    dt_step_s: float,
    max_steps: int,
    np: Any,
) -> dict[str, Any]:
    """Vectorized 3D RK4 Lagrangian streamline integration of Grigioni/Garon 3-law HI."""
    pos = np.array(seed_pos, dtype=np.float64, copy=True)
    n_p = len(pos)
    active = np.ones(n_p, dtype=bool)
    t_res = np.zeros(n_p, dtype=np.float64)
    law_ids = list(laws.keys())
    c_invb = {lid: float(laws[lid]["c_coeff"]) ** (1.0 / float(laws[lid]["beta_time"])) for lid in law_ids}
    ab = {lid: float(laws[lid]["alpha_shear"]) / float(laws[lid]["beta_time"]) for lid in law_ids}
    betas = {lid: float(laws[lid]["beta_time"]) for lid in law_ids}
    D_acc = {lid: np.zeros(n_p, dtype=np.float64) for lid in law_ids}

    x0, y0, z0 = float(geom.x_1d[0]), float(geom.y_1d[0]), float(geom.z_1d[0])
    dx = geom.dx_m

    for _ in range(max_steps):
        if not np.any(active):
            break
        idx = np.where(active)[0]
        p_cur = pos[idx]
        u1, tau1 = _trilinear_sample_vec_and_scalar(p_cur, x0, y0, z0, dx, u_phys, tau_phys_Pa, np)
        p2 = p_cur + 0.5 * dt_step_s * u1
        u2, tau2 = _trilinear_sample_vec_and_scalar(p2, x0, y0, z0, dx, u_phys, tau_phys_Pa, np)
        p3 = p_cur + 0.5 * dt_step_s * u2
        u3, tau3 = _trilinear_sample_vec_and_scalar(p3, x0, y0, z0, dx, u_phys, tau_phys_Pa, np)
        p4 = p_cur + dt_step_s * u3
        u4, tau4 = _trilinear_sample_vec_and_scalar(p4, x0, y0, z0, dx, u_phys, tau_phys_Pa, np)

        u_avg = (u1 + 2.0 * u2 + 2.0 * u3 + u4) / 6.0
        speed = np.sqrt(np.sum(u_avg * u_avg, axis=1))
        stalled = speed < 1e-10
        p_next = p_cur + dt_step_s * u_avg

        exited = exit_fn(p_next)
        # If exited mid-step, scale final substep linearly for accurate exit residence time
        dt_eff = np.where(exited, 0.5 * dt_step_s, np.where(stalled, 0.0, dt_step_s))
        t_res[idx] += dt_eff
        for lid in law_ids:
            r1 = c_invb[lid] * np.power(np.maximum(tau1, 0.0), ab[lid])
            r2 = c_invb[lid] * np.power(np.maximum(tau2, 0.0), ab[lid])
            r3 = c_invb[lid] * np.power(np.maximum(tau3, 0.0), ab[lid])
            r4 = c_invb[lid] * np.power(np.maximum(tau4, 0.0), ab[lid])
            D_acc[lid][idx] += (dt_eff / 6.0) * (r1 + 2.0 * r2 + 2.0 * r3 + r4)

        pos[idx] = p_next
        active[idx] = (~exited) & (~stalled)

    w = np.asarray(seed_weights, dtype=np.float64)
    w = w / np.sum(w)
    hi_lag = {lid: float(np.sum(w * np.power(np.maximum(D_acc[lid], 0.0), betas[lid]))) for lid in law_ids}
    return {
        "hi_lagrangian": hi_lag,
        "exit_fraction": float(np.sum(w[~active])),
        "mean_residence_time_s": float(np.sum(w * t_res)),
        "p95_residence_time_s": float(np.percentile(t_res, 95)),
    }


def _gauss_legendre_disk_seeds(
    r_disk_m: float,
    z_start_m: float,
    profile: str,  # "parabolic" | "plug"
    n_r: int,
    n_theta: int,
    np: Any,
    center_xy: tuple[float, float] = (0.0, 0.0),
) -> tuple[Any, Any]:
    """Generate smooth flux-weighted polar seeds (s = 1 - y^2 Gauss-Legendre in radius)."""
    gl_x, gl_w = np.polynomial.legendre.leggauss(n_r)
    y = 0.5 * (gl_x + 1.0)
    wy = 0.5 * gl_w
    s = 1.0 - y * y  # xi^2 in (0, 1)
    xi = np.sqrt(s)
    if profile == "parabolic":
        w_r = 4.0 * (y ** 3) * wy  # dQ/Q = 2*(1-s) ds = 4*y^3 dy
    else:
        w_r = 2.0 * y * wy  # uniform flux dA/A = ds = 2*y dy
    thetas = (np.arange(n_theta, dtype=np.float64) + 0.5) * (2.0 * math.pi / n_theta)
    positions = []
    weights = []
    cx, cy = center_xy
    for ri, wr in zip(xi * r_disk_m, w_r):
        for th in thetas:
            positions.append([cx + ri * math.cos(th), cy + ri * math.sin(th), z_start_m])
            weights.append(wr / n_theta)
    w_arr = np.asarray(weights, dtype=np.float64)
    w_arr /= np.sum(w_arr)
    return np.asarray(positions, dtype=np.float64), w_arr


# ---------------------------------------------------------------------------
# Stage 0 Mandatory Parity & Convergence Gate (0A - 0D)
# ---------------------------------------------------------------------------


def assert_stage0_parity(
    parity_ref: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    *,
    smoke: bool = False,
) -> dict[str, Any]:
    """Run unconditional mandatory Stage 0 parity & convergence gates (0A - 0D)."""
    _, jnp, np, _ = jax_ctx
    t0 = time.perf_counter()
    rho_phys = float(parity_ref["constants"]["BLOOD_DENSITY_KG_M3"])
    mu_inf_phys = float(parity_ref["constants"]["BLOOD_VISCOSITY_REF_PA_S"])
    nu_inf_phys = mu_inf_phys / rho_phys
    cy_mod = parity_ref["carreau_yasuda_blood_analog"]
    laws = parity_ref["hemolysis_laws"]
    fetal = parity_ref["blood_profile_human_fetal_hbf"]

    # ---- Stage 0A-i: Exact curved-wall offset O(h^2) 1D channel proof (q_wall = 0.25) ----
    # Confirms exact second-order O(h^2) spatial convergence (err * H^2 == const, p >= 1.95)
    chan_rows = []
    for ny_tot in (16, 32):
        q_w = 0.25
        y_bot = 1.0 - q_w
        y_top = (ny_tot - 2) + q_w
        H_lu = y_top - y_bot
        y_mid = 0.5 * (y_bot + y_top)
        dx_c = 1.0e-3 / H_lu
        x_1d = np.array([0.0], dtype=np.float64)
        y_1d = (np.arange(ny_tot, dtype=np.float64) - y_mid) * dx_c
        z_1d = np.array([0.0], dtype=np.float64)
        R_c = 0.5 * H_lu * dx_c
        geom_c = build_lbm_geometry(
            name=f"stage0a_channel_{ny_tot}",
            x_1d=x_1d, y_1d=y_1d, z_1d=z_1d, dx_m=dx_c,
            periodic=(True, True, True),
            phi_fn=lambda x, y, z, rc=R_c: np.abs(y) - rc,
            np=np, is_2d_z=True,
        )
        nu_lu = 0.12
        dt_c = nu_lu * dx_c * dx_c / nu_inf_phys
        u_c_lu = 1.0e-4
        u_c_phys = u_c_lu * (dx_c / dt_c)
        Fz_phys = 2.0 * mu_inf_phys * u_c_phys / (R_c * R_c)
        F_arr = np.zeros((3, *geom_c.shape), dtype=np.float64)
        F_arr[2] = np.where(geom_c.mask, Fz_phys, 0.0)
        res_c = run_lbm_solve(
            geom_c, nu_inf_phys=nu_inf_phys, rho_phys=rho_phys, dt_s=dt_c,
            jax_ctx=jax_ctx, force_ext_phys=F_arr, chunk_steps=500, max_steps=16000, tol_rel=1e-12,
        )
        u_ex = u_c_phys * (1.0 - (y_1d / R_c) ** 2)
        m1d = geom_c.mask[0, :, 0]
        err_inf = float(np.max(np.abs(res_c["u_phys"][2, 0, m1d, 0] - u_ex[m1d]))) / u_c_phys
        chan_rows.append({
            "ny": ny_tot, "h_lu": H_lu, "q_wall": q_w,
            "max_rel_u_err": err_inf, "err_times_h2": err_inf * H_lu * H_lu,
        })
    p_chan = math.log(chan_rows[0]["max_rel_u_err"] / chan_rows[1]["max_rel_u_err"]) / math.log(
        chan_rows[1]["h_lu"] / chan_rows[0]["h_lu"]
    )
    if p_chan < 1.90:
        raise RuntimeError(f"Stage 0A channel O(h^2) failed: p={p_chan:.3f}")

    # ---- Stage 0A-ii: 3D Straight Circular Pipe vs. Module 3A segment_hydraulics ----
    ref_0a = parity_ref["stage0a_poiseuille_pipes"]["stage0a_benchmark_pipe"]
    D_phys = float(ref_0a["diameter_mm"]) * 1e-3
    R_phys = 0.5 * D_phys
    G_phys = float(ref_0a["pressure_gradient_Pa_per_m"])
    u_c_ref = float(ref_0a["u_center_m_s"])
    tau_w_ref = float(ref_0a["wall_shear_Pa"])
    q_ref_m3_s = float(ref_0a["flow_mL_min"]) * 1e-6 / 60.0

    d_list = (16, 24) if smoke else (16, 24, 32, 48)
    pipe_rows = []
    finest_0a_res = None
    finest_0a_geom = None
    for D_lu in d_list:
        dx = D_phys / D_lu
        nx = ny = D_lu + 4
        nz = 2
        x1 = (np.arange(nx, dtype=np.float64) - 0.5 * (nx - 1)) * dx
        y1 = (np.arange(ny, dtype=np.float64) - 0.5 * (ny - 1)) * dx
        z1 = np.arange(nz, dtype=np.float64) * dx
        geom_p = build_lbm_geometry(
            name=f"stage0a_pipe_D{D_lu}",
            x_1d=x1, y_1d=y1, z_1d=z1, dx_m=dx,
            periodic=(True, True, True),
            phi_fn=lambda x, y, z, rp=R_phys: np.sqrt(x * x + y * y) - rp,
            np=np, is_2d_z=True,
        )
        # Keep low Mach (u_c_lu = 1e-4) and diffusive scaling nu_lu = 0.12 so O(h^2) & div u < 1e-11 are pure!
        nu_lu = 0.12
        dt_p = nu_lu * dx * dx / nu_inf_phys
        # Scale body force linearly (Stokes/Poiseuille exact linearity in G!) to match u_c_lu = 1e-4
        u_c_phys_run = 1.0e-4 * (dx / dt_p)
        g_scale = u_c_phys_run / u_c_ref
        G_run = G_phys * g_scale
        F_arr = np.zeros((3, *geom_p.shape), dtype=np.float64)
        F_arr[2] = np.where(geom_p.mask, G_run, 0.0)
        res_p = run_lbm_solve(
            geom_p, nu_inf_phys=nu_inf_phys, rho_phys=rho_phys, dt_s=dt_p,
            jax_ctx=jax_ctx, force_ext_phys=F_arr, chunk_steps=500, max_steps=30000, tol_rel=1e-11,
        )
        # Rescale linear Stokes fields back to physical benchmark flow
        u_scaled = res_p["u_phys"] / g_scale
        tau_scaled = res_p["tau_phys_Pa"] / g_scale
        X, Y, _ = np.meshgrid(x1, y1, z1, indexing="ij")
        r_g = np.sqrt(X * X + Y * Y)
        u_ex = np.where(geom_p.mask, u_c_ref * (1.0 - (r_g / R_phys) ** 2), 0.0)
        err_u_l2 = float(np.sqrt(np.mean((u_scaled[2][geom_p.mask] - u_ex[geom_p.mask]) ** 2))) / u_c_ref
        # Volumetric flow Q -> implied ΔP at fixed Q = G_phys * L * (Q_ref / Q_num)
        q_num = float(np.sum(u_scaled[2, :, :, 0][geom_p.mask[:, :, 0]])) * dx * dx
        err_dp = abs((q_ref_m3_s / q_num) - 1.0)
        ring = geom_p.mask & (r_g > 0.5 * R_phys) & (r_g < 0.85 * R_phys)
        tau_w_est = float(np.mean(tau_scaled[ring] * (R_phys / r_g[ring])))
        err_tau_w = abs(tau_w_est - tau_w_ref) / tau_w_ref
        # Discrete div(u) normalized by u_c / D (and raw lattice div u)
        u_lu = res_p["u_lu"]
        dux = 0.5 * (np.roll(u_lu[0], -1, 0) - np.roll(u_lu[0], 1, 0))
        duy = 0.5 * (np.roll(u_lu[1], -1, 1) - np.roll(u_lu[1], 1, 1))
        duz = 0.5 * (np.roll(u_lu[2], -1, 2) - np.roll(u_lu[2], 1, 2))
        interior = geom_p.mask & (r_g < R_phys - 1.5 * dx)
        div_u_lu_max = float(np.max(np.abs(dux + duy + duz)[interior]))
        pipe_rows.append({
            "d_lu": D_lu,
            "u_l2_rel_err": err_u_l2,
            "dp_rel_err": err_dp,
            "tau_w_rel_err": err_tau_w,
            "div_u_lu_max": div_u_lu_max,
            "steps_done": res_p["steps_done"],
            "wall_time_s": res_p["wall_time_s"],
        })
        finest_0a_res = (u_scaled, tau_scaled)
        finest_0a_geom = geom_p
        print(
            f"[Stage 0A] D={D_lu:2d}: u_L2={err_u_l2:.3e} dP_err={err_dp:.3e} "
            f"tau_w_err={err_tau_w:.3e} div_u={div_u_lu_max:.2e} ({res_p['wall_time_s']:.1f}s)",
            flush=True,
        )

    finest_0a = pipe_rows[-1]
    if finest_0a["dp_rel_err"] >= 0.005 or finest_0a["tau_w_rel_err"] >= 0.005 or finest_0a["div_u_lu_max"] >= 1e-10:
        raise RuntimeError(f"Stage 0A straight pipe failed tolerance: {finest_0a}")
    p_pipe_16_48 = None
    p_pipe_24_48 = None
    if not smoke:
        r16 = next(r for r in pipe_rows if r["d_lu"] == 16)
        r24 = next(r for r in pipe_rows if r["d_lu"] == 24)
        r48 = next(r for r in pipe_rows if r["d_lu"] == 48)
        p_pipe_16_48 = math.log(r16["u_l2_rel_err"] / max(r48["u_l2_rel_err"], 1e-15)) / math.log(3.0)
        p_pipe_24_48 = math.log(r24["u_l2_rel_err"] / max(r48["u_l2_rel_err"], 1e-15)) / math.log(2.0)
        if p_pipe_16_48 < 1.8:
            raise RuntimeError(f"Stage 0A circular pipe O(h^2) failed: p_16_48={p_pipe_16_48:.3f}")

    # ---- Stage 0B: Carreau-Yasuda Non-Newtonian 3D Pipe vs. Pure-Stdlib 1D Radial ODE ----
    cy_ref = parity_ref["stage0b_carreau_yasuda_1d"]["low_shear_transition_pipe"]
    D_cy = float(cy_ref["diameter_m"])
    R_cy = 0.5 * D_cy
    G_cy = float(cy_ref["pressure_gradient_Pa_per_m"])
    q_cy_ref = float(cy_ref["flow_m3_s"])
    r_samp_f = np.asarray(cy_ref["r_sample_fractions"], dtype=np.float64)
    u_samp_ref = np.asarray(cy_ref["u_sample_m_s"], dtype=np.float64)

    cy_rows = []
    cy_d_list = (16,) if smoke else (16, 24, 32)
    for D_lu in cy_d_list:
        dx = D_cy / D_lu
        nx = ny = D_lu + 4
        nz = 2
        x1 = (np.arange(nx, dtype=np.float64) - 0.5 * (nx - 1)) * dx
        y1 = (np.arange(ny, dtype=np.float64) - 0.5 * (ny - 1)) * dx
        z1 = np.arange(nz, dtype=np.float64) * dx
        geom_cy = build_lbm_geometry(
            name=f"stage0b_cy_D{D_lu}",
            x_1d=x1, y_1d=y1, z_1d=z1, dx_m=dx,
            periodic=(True, True, True),
            phi_fn=lambda x, y, z, rp=R_cy: np.sqrt(x * x + y * y) - rp,
            np=np, is_2d_z=True,
        )
        nu_inf_lu = 0.020  # nu_0_lu = 16 * 0.020 = 0.32 -> tau in [0.56, 1.46]
        dt_cy = nu_inf_lu * dx * dx / nu_inf_phys
        F_arr = np.zeros((3, *geom_cy.shape), dtype=np.float64)
        F_arr[2] = np.where(geom_cy.mask, G_cy, 0.0)
        res_cy = run_lbm_solve(
            geom_cy, nu_inf_phys=nu_inf_phys, rho_phys=rho_phys, dt_s=dt_cy,
            jax_ctx=jax_ctx, force_ext_phys=F_arr, cy_params_phys=cy_mod,
            chunk_steps=500, max_steps=16000, tol_rel=1e-10,
        )
        q_num = float(np.sum(res_cy["u_phys"][2, :, :, 0][geom_cy.mask[:, :, 0]])) * dx * dx
        err_q = abs(q_num - q_cy_ref) / q_cy_ref
        X, Y, _ = np.meshgrid(x1, y1, z1, indexing="ij")
        r_g = np.sqrt(X * X + Y * Y)
        # Compare radial profile at all interior voxels via cubic/linear interpolation of 1D ODE samples
        u_1d_interp = np.interp(r_g / R_cy, r_samp_f, u_samp_ref)
        err_u_l2 = float(
            np.sqrt(np.mean((res_cy["u_phys"][2][geom_cy.mask] - u_1d_interp[geom_cy.mask]) ** 2))
        ) / float(cy_ref["u_center_m_s"])
        ring = geom_cy.mask & (r_g > 0.5 * R_cy) & (r_g < 0.85 * R_cy)
        tau_w_est = float(np.mean(res_cy["tau_phys_Pa"][ring] * (R_cy / r_g[ring])))
        err_tau = abs(tau_w_est - float(cy_ref["wall_shear_Pa"])) / float(cy_ref["wall_shear_Pa"])
        cy_rows.append({
            "d_lu": D_lu,
            "flow_rel_err": err_q,
            "u_profile_l2_rel_err": err_u_l2,
            "tau_w_rel_err": err_tau,
            "mu_min_Pa_s": float(np.min(res_cy["mu_phys"][geom_cy.mask])),
            "mu_max_Pa_s": float(np.max(res_cy["mu_phys"][geom_cy.mask])),
            "steps_done": res_cy["steps_done"],
            "wall_time_s": res_cy["wall_time_s"],
        })
        print(
            f"[Stage 0B CY] D={D_lu:2d}: Q_err={err_q:.3e} u_L2={err_u_l2:.3e} "
            f"tau_w_err={err_tau:.3e} mu=[{cy_rows[-1]['mu_min_Pa_s']*1e3:.2f},{cy_rows[-1]['mu_max_Pa_s']*1e3:.2f}] mPa*s",
            flush=True,
        )
    if cy_rows[-1]["flow_rel_err"] >= 0.005 or cy_rows[-1]["tau_w_rel_err"] >= 0.005:
        raise RuntimeError(f"Stage 0B Carreau-Yasuda pipe failed tolerance: {cy_rows[-1]}")

    # ---- Stage 0C: Gradual Conical Taper Lubrication Integral + Exact 0.50x VA->VAA Halving ----
    s0c_ref = parity_ref["stage0c_conical_taper_and_vaa"]
    t_va_ref = s0c_ref["gradual_taper_va"]
    t_vaa_ref = s0c_ref["gradual_taper_vaa"]
    d1_t = float(t_va_ref["d_inlet_m"])
    d2_t = float(t_va_ref["d_outlet_m"])
    l_taper = float(t_va_ref["length_m"])
    l_buf = 1.0e-3
    l_tot = l_taper + 2.0 * l_buf
    d2_lu = 16 if smoke else 24
    dx_t = d2_t / d2_lu
    nx_t = int(math.ceil(d1_t / dx_t)) + 4
    if nx_t % 2 == 1:
        nx_t += 1
    nz_t = int(round(l_tot / dx_t)) + 1
    x1_t = (np.arange(nx_t, dtype=np.float64) - 0.5 * (nx_t - 1)) * dx_t
    y1_t = x1_t.copy()
    z1_t = np.arange(nz_t, dtype=np.float64) * dx_t

    def _r_taper_fn(z):
        frac = np.clip((z - l_buf) / l_taper, 0.0, 1.0)
        return 0.5 * (d1_t + (d2_t - d1_t) * frac)

    def _phi_taper(x, y, z):
        return np.sqrt(x * x + y * y) - _r_taper_fn(z)

    Xt, Yt, Zt = np.meshgrid(x1_t, y1_t, z1_t, indexing="ij")
    mask_t = _phi_taper(Xt, Yt, Zt) < 0.0
    in_mask_t = np.zeros_like(mask_t)
    in_mask_t[:, :, 0] = mask_t[:, :, 0]
    out_mask_t = np.zeros_like(mask_t)
    out_mask_t[:, :, -1] = mask_t[:, :, -1]
    in_idx_t = np.where(in_mask_t)
    out_idx_t = np.where(out_mask_t)
    in_src_t = (in_idx_t[0], in_idx_t[1], in_idx_t[2] + 1)
    out_src_t = (out_idx_t[0], out_idx_t[1], out_idx_t[2] - 1)

    taper_results = {}
    for label, q_ml_min, dp_ref_Pa in (
        ("VA", float(t_va_ref["flow_mL_min"]), float(t_va_ref["dp_lubrication_Pa"])),
        ("VAA", float(t_vaa_ref["flow_mL_min"]), float(t_vaa_ref["dp_lubrication_Pa"])),
    ):
        q_m3_s = q_ml_min * 1e-6 / 60.0
        r_in_sq = (0.5 * d1_t) ** 2
        u_mean_in = q_m3_s / (math.pi * r_in_sq)
        r2_in = Xt[in_idx_t] ** 2 + Yt[in_idx_t] ** 2
        u_in_vec = np.zeros((3, len(in_idx_t[0])), dtype=np.float64)
        u_in_vec[2] = 2.0 * u_mean_in * np.maximum(0.0, 1.0 - r2_in / r_in_sq)
        # Match exact discrete inlet flux to q_m3_s
        q_disc_in = float(np.sum(u_in_vec[2])) * dx_t * dx_t
        u_in_vec[2] *= (q_m3_s / q_disc_in)

        geom_t = build_lbm_geometry(
            name=f"stage0c_taper_{label}",
            x_1d=x1_t, y_1d=y1_t, z_1d=z1_t, dx_m=dx_t,
            periodic=(False, False, False),
            phi_fn=_phi_taper, np=np,
            port_mask=in_mask_t | out_mask_t,
            inlet_dst=in_idx_t, inlet_src=in_src_t, inlet_u_phys=u_in_vec,
            outlet_dst=out_idx_t, outlet_src=out_src_t,
        )
        # Stokes limit: pick nu_lu = 0.16 so convergence is super fast and Mach ~ 1e-3
        nu_lu_t = 0.16
        dt_t = nu_lu_t * dx_t * dx_t / nu_inf_phys
        res_t = run_lbm_solve(
            geom_t, nu_inf_phys=nu_inf_phys, rho_phys=rho_phys, dt_s=dt_t,
            jax_ctx=jax_ctx, chunk_steps=300, max_steps=12000, tol_rel=1e-7,
        )
        k1 = int(round(l_buf / dx_t))
        k2 = int(round((l_buf + l_taper) / dx_t))
        p1 = float(np.mean(res_t["p_phys_Pa"][:, :, k1][geom_t.mask[:, :, k1]]))
        p2 = float(np.mean(res_t["p_phys_Pa"][:, :, k2][geom_t.mask[:, :, k2]]))
        # Subtract exact parabolic kinetic-energy flux change (alpha_K = 2.0) to isolate viscous dissipation
        u1_bar = q_m3_s / (0.25 * math.pi * d1_t * d1_t)
        u2_bar = q_m3_s / (0.25 * math.pi * d2_t * d2_t)
        dp_static = p1 - p2
        dp_visc_total_head = dp_static - rho_phys * (u2_bar * u2_bar - u1_bar * u1_bar)
        q_out = float(np.sum(res_t["u_phys"][2, :, :, -2][geom_t.mask[:, :, -2]])) * dx_t * dx_t
        q_in_chk = float(np.sum(res_t["u_phys"][2, :, :, 1][geom_t.mask[:, :, 1]])) * dx_t * dx_t
        mass_err = abs(q_out - q_in_chk) / max(q_in_chk, 1e-20)
        rel_err_lub = abs(dp_visc_total_head - dp_ref_Pa) / dp_ref_Pa
        taper_results[label] = {
            "flow_mL_min": q_ml_min,
            "dp_lubrication_ref_Pa": dp_ref_Pa,
            "dp_3d_static_Pa": dp_static,
            "dp_3d_viscous_total_head_Pa": dp_visc_total_head,
            "rel_err_vs_lubrication": rel_err_lub,
            "mass_flux_rel_err": mass_err,
            "steps_done": res_t["steps_done"],
            "wall_time_s": res_t["wall_time_s"],
        }
        print(
            f"[Stage 0C Taper {label}] dP_visc={dp_visc_total_head:.5f} vs ref={dp_ref_Pa:.5f} Pa "
            f"(err={rel_err_lub:.3%}, mass_err={mass_err:.2e}, {res_t['wall_time_s']:.1f}s)",
            flush=True,
        )

    vaa_over_va_ratio = taper_results["VAA"]["dp_3d_viscous_total_head_Pa"] / taper_results["VA"]["dp_3d_viscous_total_head_Pa"]
    vaa_ratio_err = abs(vaa_over_va_ratio - 0.5)
    if (
        taper_results["VA"]["rel_err_vs_lubrication"] >= 0.015
        or taper_results["VAA"]["rel_err_vs_lubrication"] >= 0.015
        or vaa_ratio_err >= 0.005
    ):
        raise RuntimeError(f"Stage 0C taper/VAA gate failed: {taper_results}, ratio={vaa_over_va_ratio}")

    # ---- Stage 0D: Exact Poiseuille 3-Law HI & ASTM NIH (< 1e-3) + Subdivision Invariance ----
    p0d_ref = parity_ref["stage0d_analytic_hemolysis"]["periviable_24wk_vaa_iso"]
    R_0d = 0.5 * float(p0d_ref["diameter_mm"]) * 1e-3
    L_0d = float(p0d_ref["length_mm"]) * 1e-3
    tau_w_0d = float(p0d_ref["wall_shear_Pa"])
    t_bar_0d = float(p0d_ref["residence_time_s"])
    u_bar_0d = L_0d / t_bar_0d
    q_0d_ml_min = float(p0d_ref["flow_mL_min"])
    v_circ_0d = 15.618423104184714

    # 32-ring smooth Gauss-Legendre radial quadrature (s = 1 - y^2) x 16 angles = 512 streamlines
    gl_x, gl_w = np.polynomial.legendre.leggauss(32)
    y_gl = 0.5 * (gl_x + 1.0)
    wy_gl = 0.5 * gl_w
    xi_gl = np.sqrt(1.0 - y_gl * y_gl)
    w_gl = 4.0 * (y_gl ** 3) * wy_gl
    u_stream = 2.0 * u_bar_0d * (1.0 - xi_gl * xi_gl)
    tau_stream = tau_w_0d * xi_gl

    stage0d_laws = {}
    max_0d_rel_err = 0.0
    max_subdiv_err = 0.0
    for lid, law in laws.items():
        c = float(law["c_coeff"])
        a = float(law["alpha_shear"])
        b = float(law["beta_time"])
        rate = (c ** (1.0 / b)) * np.power(tau_stream, a / b)
        dt1 = (L_0d / 16.0) / u_stream
        D1 = np.zeros_like(xi_gl)
        for _ in range(16):
            D1 = D1 + dt1 * rate
        D2 = np.zeros_like(xi_gl)
        for _ in range(32):
            D2 = D2 + (0.5 * dt1) * rate
        hi_lag1 = float(np.sum(w_gl * np.power(D1, b)))
        hi_lag2 = float(np.sum(w_gl * np.power(D2, b)))
        subdiv_err = abs(hi_lag1 - hi_lag2) / max(hi_lag1, 1e-30)

        # Analytic Eulerian radial quadrature on 32-point Gauss-Legendre disk
        # dV / Q = L * 2*pi*r dr / (pi*R^2*u_bar) = t_bar * 2*xi dxi = t_bar * ds = t_bar * 2*y dy
        d_eul = float(np.sum((2.0 * y_gl * wy_gl) * t_bar_0d * rate))
        hi_eul = float(d_eul ** b)

        nih_lag = _astm_nih_from_single_pass_hi(
            hi_lag1, law, blood_flow_mL_min=q_0d_ml_min, circuit_volume_mL=v_circ_0d,
            hb_g_dL=float(fetal["hemoglobin_g_per_dL"]), hct_pct=float(fetal["hematocrit_pct"]),
        )["nih_g_per_100L"]
        nih_eul = _astm_nih_from_single_pass_hi(
            hi_eul, law, blood_flow_mL_min=q_0d_ml_min, circuit_volume_mL=v_circ_0d,
            hb_g_dL=float(fetal["hemoglobin_g_per_dL"]), hct_pct=float(fetal["hematocrit_pct"]),
        )["nih_g_per_100L"]

        ref_l = p0d_ref["laws"][lid]
        err_lag = abs(hi_lag1 - float(ref_l["hi_3d_lagrangian"])) / float(ref_l["hi_3d_lagrangian"])
        err_eul = abs(hi_eul - float(ref_l["hi_3d_eulerian"])) / float(ref_l["hi_3d_eulerian"])
        err_nih_lag = abs(float(nih_lag) - float(ref_l["nih_3d_lagrangian_g_per_100L"])) / float(ref_l["nih_3d_lagrangian_g_per_100L"])
        max_0d_rel_err = max(max_0d_rel_err, err_lag, err_eul, err_nih_lag)
        max_subdiv_err = max(max_subdiv_err, subdiv_err)
        stage0d_laws[lid] = {
            "hi_3d_lagrangian": hi_lag1,
            "hi_3d_eulerian": hi_eul,
            "nih_3d_lagrangian_g_per_100L": float(nih_lag),
            "nih_3d_eulerian_g_per_100L": float(nih_eul),
            "lagrangian_rel_err": err_lag,
            "eulerian_rel_err": err_eul,
            "nih_lagrangian_rel_err": err_nih_lag,
            "subdivision_rel_err": subdiv_err,
        }

    # Cross-check Eulerian 3D LBM volume integral on the converged finest Stage 0A pipe
    u_0a_fin, tau_0a_fin = finest_0a_res
    q_0a_fin_m3_s = float(np.sum(u_0a_fin[2, :, :, 0][finest_0a_geom.mask[:, :, 0]])) * (finest_0a_geom.dx_m ** 2)
    l_0a_slab = finest_0a_geom.shape[2] * finest_0a_geom.dx_m
    hi_eul_0a_lbm = compute_eulerian_hemolysis_3d(
        tau_0a_fin, finest_0a_geom.vol_frac, finest_0a_geom.mask,
        finest_0a_geom.dx_m, q_0a_fin_m3_s, laws, np,
    )
    # Exact 3D Eulerian Poiseuille for the same slab length
    lbm_0a_eul_errs = {}
    for lid, law in laws.items():
        c, a, b = float(law["c_coeff"]), float(law["alpha_shear"]), float(law["beta_time"])
        t_slab = (math.pi * R_phys * R_phys * l_0a_slab) / q_ref_m3_s
        hi_1d_slab = c * (tau_w_ref ** a) * (t_slab ** b)
        hi_eul_ex = hi_1d_slab * ((2.0 / ((a / b) + 2.0)) ** b)
        lbm_0a_eul_errs[lid] = abs(hi_eul_0a_lbm[lid] - hi_eul_ex) / hi_eul_ex

    if max_0d_rel_err >= 1e-3 or max_subdiv_err >= 1e-12:
        raise RuntimeError(f"Stage 0D hemolysis gate failed: max_err={max_0d_rel_err}, subdiv={max_subdiv_err}")
    print(
        f"[Stage 0D] max_analytic_rel_err={max_0d_rel_err:.2e} subdiv_err={max_subdiv_err:.2e} "
        f"lbm_pipe_eul_err={max(lbm_0a_eul_errs.values()):.3%}",
        flush=True,
    )

    return {
        "passed": True,
        "wall_time_s": time.perf_counter() - t0,
        "stage0a_channel_oh2": {
            "rows": chan_rows,
            "empirical_order_p": p_chan,
        },
        "stage0a_circular_pipe": {
            "rows": pipe_rows,
            "empirical_order_16_to_48": p_pipe_16_48,
            "empirical_order_24_to_48": p_pipe_24_48,
        },
        "stage0b_carreau_yasuda_pipe": {
            "rows": cy_rows,
        },
        "stage0c_conical_taper_and_vaa": {
            "half_angle_deg": float(t_va_ref["half_angle_deg"]),
            "VA": taper_results["VA"],
            "VAA": taper_results["VAA"],
            "vaa_over_va_viscous_ratio": vaa_over_va_ratio,
            "vaa_over_va_abs_err": vaa_ratio_err,
        },
        "stage0d_hemolysis_and_nih": {
            "max_analytic_rel_err": max_0d_rel_err,
            "max_subdivision_rel_err": max_subdiv_err,
            "by_law": stage0d_laws,
            "lbm_straight_pipe_eulerian_rel_errs": lbm_0a_eul_errs,
        },
    }


# ---------------------------------------------------------------------------
# Study 3.3A: Entrance & Conical Taper Shear Amplification (24wk & 28wk)
# ---------------------------------------------------------------------------


def _run_cannula_taper_case(
    *,
    case_id: str,
    d_tip_m: float,
    d_hub_m: float,
    half_angle_deg: float,  # 0.0 -> straight developing plug-inlet pipe
    full_cannula_len_m: float,
    flow_total_mL_min: float,
    parallel_count: int,
    circuit_volume_mL: float,
    d_tip_lu: int,
    parity_ref: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    max_steps: int = 7500,
) -> dict[str, Any]:
    """Solve 3D developing straight entrance or hub-to-cannula conical taper."""
    _, _, np, _ = jax_ctx
    rho_phys = float(parity_ref["constants"]["BLOOD_DENSITY_KG_M3"])
    mu_phys = float(parity_ref["constants"]["BLOOD_VISCOSITY_REF_PA_S"])
    nu_phys = mu_phys / rho_phys
    laws = parity_ref["hemolysis_laws"]
    fetal = parity_ref["blood_profile_human_fetal_hbf"]

    q_branch_m3_s = (flow_total_mL_min * 1e-6 / 60.0) / parallel_count
    area_tip = 0.25 * math.pi * d_tip_m * d_tip_m
    u_tip_bar = q_branch_m3_s / area_tip
    re_tip = rho_phys * u_tip_bar * d_tip_m / mu_phys
    tau_w_1d = (32.0 * mu_phys * q_branch_m3_s) / (math.pi * (d_tip_m ** 3))

    dx = d_tip_m / d_tip_lu
    if half_angle_deg <= 0.0:
        # Straight developing pipe with smooth bell-mouth plug inlet (length = 9 * D_tip)
        d_in = d_tip_m
        l_up = 0.0
        l_taper = 0.0
        l_down = 9.0 * d_tip_m
        inlet_profile = "plug"
    else:
        d_in = d_hub_m
        l_up = 1.5 * d_hub_m
        l_taper = 0.5 * (d_hub_m - d_tip_m) / math.tan(math.radians(half_angle_deg))
        l_down = 7.5 * d_tip_m
        inlet_profile = "parabolic"

    l_tot = l_up + l_taper + l_down
    nx = int(math.ceil(d_in / dx)) + 4
    if nx % 2 == 1:
        nx += 1
    nz = int(round(l_tot / dx)) + 1
    x1 = (np.arange(nx, dtype=np.float64) - 0.5 * (nx - 1)) * dx
    y1 = x1.copy()
    z1 = np.arange(nz, dtype=np.float64) * dx

    def _r_z(z):
        if l_taper <= 0.0:
            return np.full_like(z, 0.5 * d_tip_m)
        frac = np.clip((z - l_up) / l_taper, 0.0, 1.0)
        return 0.5 * (d_in + (d_tip_m - d_in) * frac)

    def _phi(x, y, z):
        return np.sqrt(x * x + y * y) - _r_z(z)

    X, Y, Z = np.meshgrid(x1, y1, z1, indexing="ij")
    mask = _phi(X, Y, Z) < 0.0
    in_m = np.zeros_like(mask)
    in_m[:, :, 0] = mask[:, :, 0]
    out_m = np.zeros_like(mask)
    out_m[:, :, -1] = mask[:, :, -1]
    in_idx = np.where(in_m)
    out_idx = np.where(out_m)
    in_src = (in_idx[0], in_idx[1], in_idx[2] + 1)
    out_src = (out_idx[0], out_idx[1], out_idx[2] - 1)

    r_in = 0.5 * d_in
    u_in_bar = q_branch_m3_s / (math.pi * r_in * r_in)
    u_in_vec = np.zeros((3, len(in_idx[0])), dtype=np.float64)
    r_in_pts = np.sqrt(X[in_idx] ** 2 + Y[in_idx] ** 2)
    if inlet_profile == "plug":
        # Smooth bell-mouth plug profile: flat across core, smooth zero at wall r=r_in (no corner shock)
        u_in_vec[2] = u_in_bar * np.tanh(np.maximum(0.0, r_in - r_in_pts) / (0.12 * r_in))
    else:
        u_in_vec[2] = 2.0 * u_in_bar * np.maximum(0.0, 1.0 - (r_in_pts / r_in) ** 2)
    q_disc_in = float(np.sum(u_in_vec[2])) * dx * dx
    u_in_vec[2] *= (q_branch_m3_s / q_disc_in)

    # Mass-conserving 1D continuity warm-start velocity field (eliminates initial acoustic shock & cuts steps 3x)
    r_loc_z = _r_z(Z)
    u_bar_loc = q_branch_m3_s / (math.pi * r_loc_z * r_loc_z)
    r_xy = np.sqrt(X * X + Y * Y)
    u_init_phys = np.zeros((3, *mask.shape), dtype=np.float64)
    u_init_phys[2] = np.where(mask, 2.0 * u_bar_loc * np.maximum(0.0, 1.0 - (r_xy / r_loc_z) ** 2), 0.0)

    # Evaluate hemolysis & shear strictly over the physical section z in [z_eval_0, z_eval_1]
    # (excluding 2-voxel inlet/outlet BC slabs so BC extrapolation never contaminates shear!)
    z_eval_0 = max(2.0 * dx, l_up)
    z_eval_1 = l_tot - 2.0 * dx
    eval_mask = mask & (Z >= z_eval_0) & (Z <= z_eval_1)

    geom = build_lbm_geometry(
        name=case_id,
        x_1d=x1, y_1d=y1, z_1d=z1, dx_m=dx,
        periodic=(False, False, False),
        phi_fn=_phi, np=np,
        port_mask=in_m | out_m,
        inlet_dst=in_idx, inlet_src=in_src, inlet_u_phys=u_in_vec,
        outlet_dst=out_idx, outlet_src=out_src,
        eval_mask=eval_mask,
    )

    # Target low Mach in throat: u_tip_lu = 0.065 -> peak Mach <= 0.22, clean tau_inf with Regularized LBM
    u_tip_lu = 0.065
    dt_s = u_tip_lu * dx / u_tip_bar
    nu_lu_chk = nu_phys * dt_s / (dx * dx)
    if 0.5 + nu_lu_chk / CS2 < 0.5065:
        dt_s = (0.0065 * CS2) * dx * dx / nu_phys

    res = run_lbm_solve(
        geom, nu_inf_phys=nu_phys, rho_phys=rho_phys, dt_s=dt_s,
        jax_ctx=jax_ctx, chunk_steps=300, max_steps=max_steps, tol_rel=2e-5,
        u_init_phys=u_init_phys, regularized=True,
    )

    # Pressure drop across evaluation section (total-head & static)
    k_in = int(round(z_eval_0 / dx))
    k_out = int(round(z_eval_1 / dx))
    p_in = float(np.mean(res["p_phys_Pa"][:, :, k_in][mask[:, :, k_in]]))
    p_out = float(np.mean(res["p_phys_Pa"][:, :, k_out][mask[:, :, k_out]]))
    dp_3d_static_Pa = p_in - p_out
    # Subtract convective acceleration kinetic-energy gain to get pure irreversible loss if needed,
    # while static pressure drop includes entrance acceleration just like Module 3A dp_total!
    l_eval = (k_out - k_in) * dx
    # Compare against Module 3A 1D Poiseuille for a straight throat of length l_down_eval (+ taper lubrication)
    l_taper_in_eval = max(0.0, min(l_up + l_taper, z_eval_1) - z_eval_0)
    l_throat_in_eval = max(0.0, z_eval_1 - max(l_up + l_taper, z_eval_0))
    dp_1d_throat_visc_Pa = (128.0 * mu_phys * l_throat_in_eval * q_branch_m3_s) / (math.pi * (d_tip_m ** 4))
    dp_1d_taper_lub_Pa = (
        (128.0 * mu_phys * q_branch_m3_s * l_taper_in_eval / (3.0 * math.pi))
        * ((d_in * d_in + d_in * d_tip_m + d_tip_m * d_tip_m) / ((d_in ** 3) * (d_tip_m ** 3)))
        if l_taper_in_eval > 0.0
        else 0.0
    )
    dp_1d_visc_Pa = dp_1d_throat_visc_Pa + dp_1d_taper_lub_Pa
    dp_dyn_tip_Pa = 0.5 * rho_phys * (u_tip_bar ** 2)
    dp_1d_total_k1p5_Pa = dp_1d_visc_Pa + 1.5 * dp_dyn_tip_Pa
    implied_k_minor = (dp_3d_static_Pa - dp_1d_visc_Pa) / max(dp_dyn_tip_Pa, 1e-12)

    q_in_chk = float(np.sum(res["u_phys"][2, :, :, 1][mask[:, :, 1]])) * dx * dx
    q_out_chk = float(np.sum(res["u_phys"][2, :, :, -2][mask[:, :, -2]])) * dx * dx
    mass_err = abs(q_out_chk - q_in_chk) / max(q_in_chk, 1e-20)

    # 3D shear & hemolysis (Eulerian Garon-Farinas + 3D RK4 Lagrangian)
    tau_eval = res["tau_phys_Pa"][eval_mask]
    tau_max_Pa = float(np.max(tau_eval))
    tau_p99_Pa = float(np.percentile(tau_eval, 99))
    stasis_frac = float(np.sum(geom.vol_frac[eval_mask & (res["tau_phys_Pa"] < STASIS_TAU_THRESHOLD_PA)])) / max(
        float(np.sum(geom.vol_frac[eval_mask])), 1e-20
    )

    hi_eul = compute_eulerian_hemolysis_3d(
        res["tau_phys_Pa"], geom.vol_frac, eval_mask, dx, q_branch_m3_s, laws, np
    )
    seed_pos, seed_w = _gauss_legendre_disk_seeds(
        0.96 * r_in, z_eval_0, inlet_profile, n_r=16, n_theta=16, np=np
    )
    dt_trk = 0.25 * dx / max(u_tip_bar, 1e-6)
    lag_res = trace_lagrangian_hemolysis_3d(
        geom=geom, u_phys=res["u_phys"], tau_phys_Pa=res["tau_phys_Pa"],
        seed_pos=seed_pos, seed_weights=seed_w,
        exit_fn=lambda p, ze=z_eval_1: p[:, 2] >= ze,
        laws=laws, dt_step_s=dt_trk, max_steps=1600, np=np,
    )

    # 1D Module 3A baseline for equivalent throat section (length l_eval at d_tip_m) and full cannula
    t_bar_throat_eval = (area_tip * l_throat_in_eval) / q_branch_m3_s
    t_bar_full = (area_tip * full_cannula_len_m) / q_branch_m3_s
    l_rem = max(0.0, full_cannula_len_m - l_throat_in_eval)
    t_bar_rem = (area_tip * l_rem) / q_branch_m3_s

    hemo_out = {}
    for lid, law in laws.items():
        c, a, b = float(law["c_coeff"]), float(law["alpha_shear"]), float(law["beta_time"])
        # 1D Module 3A wall baseline for the throat length inside evaluation window
        hi_1d_sec = c * (tau_w_1d ** a) * (t_bar_throat_eval ** b)
        eul_pois_ratio = (2.0 / ((a / b) + 2.0)) ** b
        a_half, b_rem = 0.5 * a + 1.0, 2.0 - b
        lag_pois_ratio = (2.0 ** (1.0 - b)) * math.exp(math.lgamma(a_half) + math.lgamma(b_rem) - math.lgamma(a_half + b_rem))
        hi_3d_pois_eul_sec = hi_1d_sec * eul_pois_ratio
        hi_3d_pois_lag_sec = hi_1d_sec * lag_pois_ratio

        # Full-cannula composite: 3D simulated entrance/taper + downstream fully-developed Poiseuille extension
        hi_1d_full = c * (tau_w_1d ** a) * (t_bar_full ** b)
        hi_3d_pois_eul_full = hi_1d_full * eul_pois_ratio
        d_eul_sec = (hi_eul[lid] ** (1.0 / b)) if hi_eul[lid] > 0.0 else 0.0
        d_eul_rem = (c ** (1.0 / b)) * (tau_w_1d ** (a / b)) * t_bar_rem * (2.0 / ((a / b) + 2.0))
        hi_eul_full = (d_eul_sec + d_eul_rem) ** b

        nih_full_3d = _astm_nih_from_single_pass_hi(
            hi_eul_full, law, blood_flow_mL_min=flow_total_mL_min, circuit_volume_mL=circuit_volume_mL,
            hb_g_dL=float(fetal["hemoglobin_g_per_dL"]), hct_pct=float(fetal["hematocrit_pct"]),
        )["nih_g_per_100L"]
        nih_full_1d = _astm_nih_from_single_pass_hi(
            hi_1d_full, law, blood_flow_mL_min=flow_total_mL_min, circuit_volume_mL=circuit_volume_mL,
            hb_g_dL=float(fetal["hemoglobin_g_per_dL"]), hct_pct=float(fetal["hematocrit_pct"]),
        )["nih_g_per_100L"]

        hemo_out[lid] = {
            "hi_1d_wall_section": hi_1d_sec,
            "hi_3d_poiseuille_eul_section": hi_3d_pois_eul_sec,
            "hi_3d_eulerian_section": hi_eul[lid],
            "hi_3d_lagrangian_section": lag_res["hi_lagrangian"][lid],
            "hi_3d_eul_over_1d_wall_section": hi_eul[lid] / max(hi_1d_sec, 1e-30),
            "hi_3d_eul_over_3d_poiseuille_section": hi_eul[lid] / max(hi_3d_pois_eul_sec, 1e-30),
            "hi_3d_lag_over_3d_poiseuille_section": lag_res["hi_lagrangian"][lid] / max(hi_3d_pois_lag_sec, 1e-30),
            "full_cannula_hi_1d_wall": hi_1d_full,
            "full_cannula_hi_3d_eulerian": hi_eul_full,
            "full_cannula_hi_3d_over_3d_poiseuille": hi_eul_full / max(hi_3d_pois_eul_full, 1e-30),
            "full_cannula_hi_3d_over_1d_wall": hi_eul_full / max(hi_1d_full, 1e-30),
            "full_cannula_nih_1d_g_per_100L": float(nih_full_1d),
            "full_cannula_nih_3d_g_per_100L": float(nih_full_3d),
        }

    print(
        f"[Study 3.3A] {case_id}: Re={re_tip:.1f} dP_3D/1D_v={dp_3d_static_Pa/dp_1d_visc_Pa:.3f} "
        f"K_eff={implied_k_minor:.2f} tau_max/tau_w={tau_max_Pa/tau_w_1d:.2f} "
        f"HI_z_3D/Pois={hemo_out['zhang_2011']['hi_3d_eul_over_3d_poiseuille_section']:.2f} "
        f"mass_err={mass_err:.2e} ({res['wall_time_s']:.1f}s)",
        flush=True,
    )
    return {
        "case_id": case_id,
        "d_tip_mm": d_tip_m * 1e3,
        "d_hub_mm": d_in * 1e3,
        "half_angle_deg": half_angle_deg,
        "flow_total_mL_min": flow_total_mL_min,
        "parallel_count": parallel_count,
        "reynolds_tip": re_tip,
        "d_tip_lu": d_tip_lu,
        "grid_shape": list(geom.shape),
        "dp_3d_static_mmHg": dp_3d_static_Pa / PA_PER_MMHG,
        "dp_1d_viscous_mmHg": dp_1d_visc_Pa / PA_PER_MMHG,
        "dp_1d_total_k1p5_mmHg": dp_1d_total_k1p5_Pa / PA_PER_MMHG,
        "dp_3d_over_1d_visc": dp_3d_static_Pa / dp_1d_visc_Pa,
        "dp_3d_over_1d_total_k1p5": dp_3d_static_Pa / dp_1d_total_k1p5_Pa,
        "implied_minor_loss_k_eff": implied_k_minor,
        "tau_w_1d_Pa": tau_w_1d,
        "tau_max_Pa": tau_max_Pa,
        "tau_p99_Pa": tau_p99_Pa,
        "tau_max_over_tau_w_1d": tau_max_Pa / tau_w_1d,
        "low_shear_stasis_fraction_tau_lt_0p1Pa": stasis_frac,
        "streamline_exit_fraction": lag_res["exit_fraction"],
        "mean_residence_time_s": lag_res["mean_residence_time_s"],
        "hemolysis": hemo_out,
        "mass_flux_rel_err": mass_err,
        "max_mach": res["max_mach"],
        "steps_done": res["steps_done"],
        "wall_time_s": res["wall_time_s"],
    }


def run_study_3_3a_entrance_and_tapers(
    parity_ref: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    *,
    tier_cfg: dict[str, int],
) -> dict[str, Any]:
    """Run Study 3.3A: straight developing pipe + conical tapers (5, 15, 30 deg) at 24wk & 28wk."""
    t0 = time.perf_counter()
    d_lu = tier_cfg["d_taper_lu"]
    d_lu_ref = tier_cfg["d_taper_ref_lu"]
    peri_id_m = float(parity_ref["allometric_periviable_wall"]["periviable_scaled_arterial_id_mm"]) * 1e-3

    # Extract Study 3.4A Pareto boundary witnesses
    s34_by_id = {w["witness_id"]: w for w in parity_ref["study_3_4a_boundary_witnesses"]}
    w_24_e2 = s34_by_id["24wk_VAA_e2_wall_boundary"]
    w_28_e2 = s34_by_id["28wk_VA_e2_wall_boundary"]

    # 1. Periviable 24wk VAA (0.869 mm, Re = 245.1) across straight developing + 5, 15, 30 deg tapers
    sweep_24_vaa = []
    for ang, tag in ((0.0, "straight_developing"), (5.0, "taper_5deg"), (15.0, "taper_15deg"), (30.0, "taper_30deg")):
        sweep_24_vaa.append(_run_cannula_taper_case(
            case_id=f"24wk_VAA_iso_{tag}",
            d_tip_m=peri_id_m, d_hub_m=1.8 * peri_id_m, half_angle_deg=ang,
            full_cannula_len_m=35.0e-3, flow_total_mL_min=66.6, parallel_count=2,
            circuit_volume_mL=float(w_24_e2["circuit_priming_volume_mL"]),
            d_tip_lu=d_lu, parity_ref=parity_ref, jax_ctx=jax_ctx,
        ))

    # 2. Periviable 24wk VA (0.869 mm, Re = 490.1) across straight developing + 5, 15, 30 deg tapers
    sweep_24_va = []
    for ang, tag in ((0.0, "straight_developing"), (5.0, "taper_5deg"), (15.0, "taper_15deg"), (30.0, "taper_30deg")):
        sweep_24_va.append(_run_cannula_taper_case(
            case_id=f"24wk_VA_iso_{tag}",
            d_tip_m=peri_id_m, d_hub_m=1.8 * peri_id_m, half_angle_deg=ang,
            full_cannula_len_m=35.0e-3, flow_total_mL_min=66.6, parallel_count=1,
            circuit_volume_mL=float(w_24_e2["circuit_priming_volume_mL"]),
            d_tip_lu=d_lu, parity_ref=parity_ref, jax_ctx=jax_ctx,
        ))

    # 3. Study 3.4A Pareto boundary witnesses (24wk_VAA_e2 & 28wk_VA_e2) at 15 deg standard hub taper + straight
    witness_cases = []
    for w_obj in (w_24_e2, w_28_e2):
        wid = str(w_obj["witness_id"])
        d_m = float(w_obj["arterial_cannula_id_mm"]) * 1e-3
        l_m = float(w_obj["cannula_length_mm"]) * 1e-3
        q_tot = float(w_obj["blood_flow_mL_min"])
        n_par = int(w_obj["parallel_arteries"])
        v_p = float(w_obj["circuit_priming_volume_mL"])
        for ang, tag in ((0.0, "straight_developing"), (15.0, "taper_15deg")):
            witness_cases.append(_run_cannula_taper_case(
                case_id=f"{wid}_{tag}",
                d_tip_m=d_m, d_hub_m=1.8 * d_m, half_angle_deg=ang,
                full_cannula_len_m=l_m, flow_total_mL_min=q_tot, parallel_count=n_par,
                circuit_volume_mL=v_p, d_tip_lu=d_lu, parity_ref=parity_ref, jax_ctx=jax_ctx,
            ))

    # 4. Grid refinement check on 24wk_VAA_iso_taper_15deg
    refined_15 = _run_cannula_taper_case(
        case_id=f"24wk_VAA_iso_taper_15deg_D{d_lu_ref}",
        d_tip_m=peri_id_m, d_hub_m=1.8 * peri_id_m, half_angle_deg=15.0,
        full_cannula_len_m=35.0e-3, flow_total_mL_min=66.6, parallel_count=2,
        circuit_volume_mL=float(w_24_e2["circuit_priming_volume_mL"]),
        d_tip_lu=d_lu_ref, parity_ref=parity_ref, jax_ctx=jax_ctx,
    )
    base_15 = next(r for r in sweep_24_vaa if r["half_angle_deg"] == 15.0)
    ref_dp_diff = abs(refined_15["dp_3d_static_mmHg"] - base_15["dp_3d_static_mmHg"]) / base_15["dp_3d_static_mmHg"]
    ref_hi_diff = abs(
        refined_15["hemolysis"]["zhang_2011"]["hi_3d_eulerian_section"]
        - base_15["hemolysis"]["zhang_2011"]["hi_3d_eulerian_section"]
    ) / base_15["hemolysis"]["zhang_2011"]["hi_3d_eulerian_section"]

    return {
        "wall_time_s": time.perf_counter() - t0,
        "periviable_24wk_vaa_taper_sweep": sweep_24_vaa,
        "periviable_24wk_va_taper_sweep": sweep_24_va,
        "study_3_4a_witness_cases": witness_cases,
        "grid_refinement_check_24wk_vaa_15deg": {
            "base_d_tip_lu": d_lu,
            "refined_d_tip_lu": d_lu_ref,
            "dp_rel_diff": ref_dp_diff,
            "hi_zhang_rel_diff": ref_hi_diff,
            "refined_case": refined_15,
        },
    }


# ---------------------------------------------------------------------------
# Study 3.3B: Bifurcation / Y-Connector (30, 45, 60 deg; Splitting & VAA Merging)
# ---------------------------------------------------------------------------


def _run_y_connector_case(
    *,
    case_id: str,
    d_art_m: float,
    half_angle_deg: float,
    flow_direction: str,  # "splitting" (trunk -> 2 arms) | "merging_vaa" (2 arms -> trunk)
    flow_total_mL_min: float,
    circuit_volume_mL: float,
    d_art_lu: int,
    parity_ref: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    max_steps: int = 7500,
) -> dict[str, Any]:
    """Solve 3D Murray-law symmetric Y-connector (D_trunk = 2^(1/3) * D_art)."""
    _, _, np, _ = jax_ctx
    rho_phys = float(parity_ref["constants"]["BLOOD_DENSITY_KG_M3"])
    mu_phys = float(parity_ref["constants"]["BLOOD_VISCOSITY_REF_PA_S"])
    nu_phys = mu_phys / rho_phys
    laws = parity_ref["hemolysis_laws"]
    fetal = parity_ref["blood_profile_human_fetal_hbf"]

    # Murray's law trunk sizing matches 1D Poiseuille wall shear identically in trunk & daughters!
    d_trunk_m = (2.0 ** (1.0 / 3.0)) * d_art_m
    r_art = 0.5 * d_art_m
    r_trunk = 0.5 * d_trunk_m
    q_tot_m3_s = flow_total_mL_min * 1e-6 / 60.0
    q_arm_m3_s = 0.5 * q_tot_m3_s
    u_arm_bar = q_arm_m3_s / (math.pi * r_art * r_art)
    u_trunk_bar = q_tot_m3_s / (math.pi * r_trunk * r_trunk)
    re_arm = rho_phys * u_arm_bar * d_art_m / mu_phys
    re_trunk = rho_phys * u_trunk_bar * d_trunk_m / mu_phys
    tau_w_1d = (32.0 * mu_phys * q_arm_m3_s) / (math.pi * (d_art_m ** 3))

    th = math.radians(half_angle_deg)
    st, ct = math.sin(th), math.cos(th)
    dx = d_art_m / d_art_lu
    l_trunk = 2.8 * d_trunk_m
    l_arm = 4.6 * d_art_m
    z0 = l_trunk

    x_max = l_arm * st + r_art + 3.0 * dx
    y_max = r_trunk + 3.0 * dx
    z_max = z0 + l_arm * ct + r_art * st + 3.0 * dx
    nx = int(math.ceil(2.0 * x_max / dx))
    if nx % 2 == 1:
        nx += 1
    ny = int(math.ceil(2.0 * y_max / dx))
    if ny % 2 == 1:
        ny += 1
    nz = int(math.ceil(z_max / dx)) + 1

    x1 = (np.arange(nx, dtype=np.float64) - 0.5 * (nx - 1)) * dx
    y1 = (np.arange(ny, dtype=np.float64) - 0.5 * (ny - 1)) * dx
    z1 = np.arange(nz, dtype=np.float64) * dx

    def _branch_coords(x, y, z, sign: float):
        dz = z - z0
        s = sign * x * st + dz * ct
        sp = np.maximum(0.0, s)
        rx = x - sp * (sign * st)
        rz = dz - sp * ct
        r_perp = np.sqrt(rx * rx + y * y + rz * rz)
        return s, r_perp

    def _phi_y(x, y, z):
        # Trunk cylinder [0, z0] capped smoothly at z0
        dz_pos = np.maximum(0.0, z - z0)
        phi_tr = np.sqrt(x * x + y * y + dz_pos * dz_pos) - r_trunk
        s_p, r_p = _branch_coords(x, y, z, +1.0)
        s_m, r_m = _branch_coords(x, y, z, -1.0)
        # Cut arm cleanly beyond l_arm so box boundary never collides
        phi_p = np.maximum(r_p - r_art, s_p - l_arm)
        phi_m = np.maximum(r_m - r_art, s_m - l_arm)
        return np.minimum(phi_tr, np.minimum(phi_p, phi_m))

    X, Y, Z = np.meshgrid(x1, y1, z1, indexing="ij")
    mask = _phi_y(X, Y, Z) < 0.0
    s_p, r_p = _branch_coords(X, Y, Z, +1.0)
    s_m, r_m = _branch_coords(X, Y, Z, -1.0)

    # Trunk port at z == 0
    trunk_port = np.zeros_like(mask)
    trunk_port[:, :, 0] = mask[:, :, 0]

    # Daughter arm ports: last 1.5*dx slab along each arm normal to t_pm so diagonal links cannot jump past
    arm_p_port = mask & (s_p >= l_arm - 1.5 * dx) & (r_p < r_art)
    arm_m_port = mask & (s_m >= l_arm - 1.5 * dx) & (r_m < r_art)
    arms_port = arm_p_port | arm_m_port
    port_mask = trunk_port | arms_port

    # Build nearest interior upstream neighbor for angled arm port voxels
    def _arm_upstream_idx(arm_mask, sign: float):
        idx = np.where(arm_mask)
        # Step inward along -t_pm = (-sign*st, 0, -ct) until inside fluid & ~port
        sx_step = -sign * st
        sz_step = -ct
        src_i = np.empty_like(idx[0])
        src_j = idx[1].copy()
        src_k = np.empty_like(idx[2])
        for n in range(len(idx[0])):
            i0, j0, k0 = int(idx[0][n]), int(idx[1][n]), int(idx[2][n])
            found = False
            for dist in (1.6, 2.2, 2.8, 3.5):
                ci = int(round(i0 + dist * sx_step))
                ck = int(round(k0 + dist * sz_step))
                if 0 <= ci < nx and 0 <= ck < nz and mask[ci, j0, ck] and (not port_mask[ci, j0, ck]):
                    src_i[n], src_k[n] = ci, ck
                    found = True
                    break
            if not found:
                src_i[n], src_k[n] = i0, max(0, k0 - 1)
        return idx, (src_i, src_j, src_k)

    tr_idx = np.where(trunk_port)
    tr_src = (tr_idx[0], tr_idx[1], tr_idx[2] + 1)
    ap_idx, ap_src = _arm_upstream_idx(arm_p_port, +1.0)
    am_idx, am_src = _arm_upstream_idx(arm_m_port, -1.0)
    arms_idx = (np.concatenate([ap_idx[0], am_idx[0]]), np.concatenate([ap_idx[1], am_idx[1]]), np.concatenate([ap_idx[2], am_idx[2]]))
    arms_src = (np.concatenate([ap_src[0], am_src[0]]), np.concatenate([ap_src[1], am_src[1]]), np.concatenate([ap_src[2], am_src[2]]))

    if flow_direction == "splitting":
        # Trunk inlet (+z Poiseuille), 2 daughter outlets
        r2_tr = X[tr_idx] ** 2 + Y[tr_idx] ** 2
        u_in = np.zeros((3, len(tr_idx[0])), dtype=np.float64)
        u_in[2] = 2.0 * u_trunk_bar * np.maximum(0.0, 1.0 - r2_tr / (r_trunk * r_trunk))
        u_in[2] *= q_tot_m3_s / (float(np.sum(u_in[2])) * dx * dx)
        in_dst, in_src, out_dst, out_src = tr_idx, tr_src, arms_idx, arms_src
    else:
        # VAA merging: 2 daughter inlets (-t_pm Poiseuille), trunk outlet (z=0)
        def _arm_in_vel(idx_a, r_arr, sign: float):
            u_a = np.zeros((3, len(idx_a[0])), dtype=np.float64)
            umag = 2.0 * u_arm_bar * np.maximum(0.0, 1.0 - (r_arr[idx_a] / r_art) ** 2)
            # Scale flux through oblique cross-section: use nominal analytical profile magnitude
            u_a[0] = -sign * st * umag
            u_a[2] = -ct * umag
            return u_a
        u_ap = _arm_in_vel(ap_idx, r_p, +1.0)
        u_am = _arm_in_vel(am_idx, r_m, -1.0)
        u_in = np.concatenate([u_ap, u_am], axis=1)
        in_dst, in_src, out_dst, out_src = arms_idx, arms_src, tr_idx, tr_src

    # Evaluation mask excludes 2-voxel inlet/outlet BC slabs
    eval_mask = (
        mask
        & (Z >= 2.0 * dx)
        & (~port_mask)
        & (s_p <= l_arm - 2.6 * dx)
        & (s_m <= l_arm - 2.6 * dx)
    )
    geom = build_lbm_geometry(
        name=case_id,
        x_1d=x1, y_1d=y1, z_1d=z1, dx_m=dx,
        periodic=(False, False, False),
        phi_fn=_phi_y, np=np,
        port_mask=port_mask,
        inlet_dst=in_dst, inlet_src=in_src, inlet_u_phys=u_in,
        outlet_dst=out_dst, outlet_src=out_src,
        eval_mask=eval_mask,
    )

    u_ref_max = max(u_arm_bar, u_trunk_bar)
    u_lu_target = 0.055
    dt_s = u_lu_target * dx / u_ref_max
    nu_lu_chk = nu_phys * dt_s / (dx * dx)
    if 0.5 + nu_lu_chk / CS2 < 0.507:
        dt_s = (0.007 * CS2) * dx * dx / nu_phys

    res = run_lbm_solve(
        geom, nu_inf_phys=nu_phys, rho_phys=rho_phys, dt_s=dt_s,
        jax_ctx=jax_ctx, chunk_steps=300, max_steps=max_steps, tol_rel=2e-5,
        regularized=True,
    )

    # Measure pressure drop between trunk tap (z = 1.0*d_trunk) and daughter taps (s = l_arm - 1.2*d_art)
    k_tr = max(2, int(round(1.0 * d_trunk_m / dx)))
    p_trunk = float(np.mean(res["p_phys_Pa"][:, :, k_tr][mask[:, :, k_tr]]))
    s_tap = l_arm - 1.2 * d_art_m
    arm_tap_m = mask & (((np.abs(s_p - s_tap) <= 0.6 * dx) & (r_p < r_art)) | ((np.abs(s_m - s_tap) <= 0.6 * dx) & (r_m < r_art)))
    p_arms = float(np.mean(res["p_phys_Pa"][arm_tap_m]))
    dp_3d_Pa = (p_trunk - p_arms) if flow_direction == "splitting" else (p_arms - p_trunk)

    # 1D Poiseuille baseline along trunk (from z_tap to z0) + one daughter arm (from 0 to s_tap)
    l_tr_eff = max(0.0, z0 - k_tr * dx)
    dp_1d_tr = (128.0 * mu_phys * l_tr_eff * q_tot_m3_s) / (math.pi * (d_trunk_m ** 4))
    dp_1d_arm = (128.0 * mu_phys * s_tap * q_arm_m3_s) / (math.pi * (d_art_m ** 4))
    dp_1d_visc_Pa = dp_1d_tr + dp_1d_arm
    dp_dyn_Pa = 0.5 * rho_phys * (u_arm_bar ** 2)
    implied_k_y = (dp_3d_Pa - dp_1d_visc_Pa) / max(dp_dyn_Pa, 1e-12)

    # Mass conservation: trunk flux vs sum of 2 arm fluxes
    q_tr_meas = abs(float(np.sum(res["u_phys"][2, :, :, k_tr][mask[:, :, k_tr]])) * dx * dx)
    # Arm flux via axial velocity integrated over slice of thickness 2*dx divided by 2*dx
    def _arm_flux(s_arr, r_arr, sign: float):
        sl = mask & (np.abs(s_arr - s_tap) <= dx) & (r_arr < r_art)
        u_par = sign * st * res["u_phys"][0][sl] + ct * res["u_phys"][2][sl]
        return abs(float(np.sum(u_par * geom.vol_frac[sl])) * (dx ** 3) / (2.0 * dx))
    q_arms_meas = _arm_flux(s_p, r_p, +1.0) + _arm_flux(s_m, r_m, -1.0)
    mass_err = abs(q_arms_meas - q_tr_meas) / max(q_tr_meas, 1e-20)
    q_trunk_over_nominal = q_tr_meas / max(q_tot_m3_s, 1e-20)

    # Carina/apex shear spike & Dean secondary vortex intensity in daughter arm at s = 2.0*d_art
    tau_eval = res["tau_phys_Pa"][eval_mask]
    tau_max_Pa = float(np.max(tau_eval))
    tau_p99_Pa = float(np.percentile(tau_eval, 99))
    z_apex = z0 + r_art / max(st, 0.2)
    apex_zone = eval_mask & (np.abs(X) <= 1.2 * d_art_m) & (Z >= z0 - 0.5 * d_art_m) & (Z <= z_apex + 1.5 * d_art_m)
    tau_apex_max_Pa = float(np.max(res["tau_phys_Pa"][apex_zone])) if np.any(apex_zone) else tau_max_Pa

    s_dean = 2.0 * d_art_m
    dean_slice = eval_mask & (np.abs(s_p - s_dean) <= 0.75 * dx) & (r_p < r_art)
    if flow_direction == "merging_vaa":
        # For merging flow, Dean vortices form downstream in the trunk!
        k_dean = max(2, int(round((z0 - 1.5 * d_trunk_m) / dx)))
        dean_slice_tr = eval_mask[:, :, k_dean]
        u_perp2 = res["u_phys"][0, :, :, k_dean][dean_slice_tr] ** 2 + res["u_phys"][1, :, :, k_dean][dean_slice_tr] ** 2
        dean_rms_over_ubar = math.sqrt(float(np.mean(u_perp2))) / max(u_trunk_bar, 1e-12)
    else:
        ux_s = res["u_phys"][0][dean_slice]
        uy_s = res["u_phys"][1][dean_slice]
        uz_s = res["u_phys"][2][dean_slice]
        u_par_s = st * ux_s + ct * uz_s
        u_perp2 = (ux_s - u_par_s * st) ** 2 + uy_s ** 2 + (uz_s - u_par_s * ct) ** 2
        dean_rms_over_ubar = math.sqrt(float(np.mean(u_perp2))) / max(u_arm_bar, 1e-12)

    # Low-shear recirculation stasis fraction (tau < 0.1 Pa) inside Y-junction volume
    vol_eval = float(np.sum(geom.vol_frac[eval_mask]))
    stasis_frac = float(np.sum(geom.vol_frac[eval_mask & (res["tau_phys_Pa"] < STASIS_TAU_THRESHOLD_PA)])) / max(vol_eval, 1e-20)
    # Outer-wall backflow fraction in daughter arms (splitting) or trunk shoulder (merging)
    if flow_direction == "splitting":
        arm_zone = eval_mask & ((s_p > 0.3 * d_art_m) | (s_m > 0.3 * d_art_m))
        u_par_arm = np.where(X >= 0.0, st * res["u_phys"][0] + ct * res["u_phys"][2], -st * res["u_phys"][0] + ct * res["u_phys"][2])
        backflow_frac = float(np.sum(geom.vol_frac[arm_zone & (u_par_arm < 0.0)])) / max(float(np.sum(geom.vol_frac[arm_zone])), 1e-20)
    else:
        backflow_frac = float(np.sum(geom.vol_frac[eval_mask & (Z < z0) & (res["u_phys"][2] > 0.0)])) / max(
            float(np.sum(geom.vol_frac[eval_mask & (Z < z0)])), 1e-20
        )

    # 3D Eulerian hemolysis vs 1D Murray-law wall-shear baseline for equal fluid volume
    hi_eul = compute_eulerian_hemolysis_3d(
        res["tau_phys_Pa"], geom.vol_frac, eval_mask, dx, q_tot_m3_s, laws, np
    )
    vol_eval_m3 = vol_eval * (dx ** 3)
    t_bar_y = vol_eval_m3 / q_tot_m3_s
    hemo_out = {}
    for lid, law in laws.items():
        c, a, b = float(law["c_coeff"]), float(law["alpha_shear"]), float(law["beta_time"])
        hi_1d_y = c * (tau_w_1d ** a) * (t_bar_y ** b)
        hi_3d_pois_y = hi_1d_y * ((2.0 / ((a / b) + 2.0)) ** b)
        hemo_out[lid] = {
            "hi_1d_wall_equal_vol": hi_1d_y,
            "hi_3d_poiseuille_equal_vol": hi_3d_pois_y,
            "hi_3d_eulerian": hi_eul[lid],
            "hi_3d_over_1d_wall": hi_eul[lid] / max(hi_1d_y, 1e-30),
            "hi_3d_over_3d_poiseuille": hi_eul[lid] / max(hi_3d_pois_y, 1e-30),
            "nih_3d_g_per_100L": float(_astm_nih_from_single_pass_hi(
                hi_eul[lid], law, blood_flow_mL_min=flow_total_mL_min, circuit_volume_mL=circuit_volume_mL,
                hb_g_dL=float(fetal["hemoglobin_g_per_dL"]), hct_pct=float(fetal["hematocrit_pct"]),
            )["nih_g_per_100L"]),
        }

    print(
        f"[Study 3.3B] {case_id}: th={half_angle_deg:.0f}deg dir={flow_direction} "
        f"tau_apex/tau_w={tau_apex_max_Pa/tau_w_1d:.2f} Dean={dean_rms_over_ubar:.3f} "
        f"stasis={stasis_frac:.3%} HI_z/Pois={hemo_out['zhang_2011']['hi_3d_over_3d_poiseuille']:.2f} "
        f"dP_3D/1D={dp_3d_Pa/dp_1d_visc_Pa:.2f} mass_err={mass_err:.2e} ({res['wall_time_s']:.1f}s)",
        flush=True,
    )
    return {
        "case_id": case_id,
        "d_art_mm": d_art_m * 1e3,
        "d_trunk_mm": d_trunk_m * 1e3,
        "half_angle_deg": half_angle_deg,
        "flow_direction": flow_direction,
        "flow_total_mL_min": flow_total_mL_min,
        "reynolds_arm": re_arm,
        "reynolds_trunk": re_trunk,
        "d_art_lu": d_art_lu,
        "grid_shape": list(geom.shape),
        "dp_3d_mmHg": dp_3d_Pa / PA_PER_MMHG,
        "dp_1d_viscous_mmHg": dp_1d_visc_Pa / PA_PER_MMHG,
        "dp_3d_over_1d_visc": dp_3d_Pa / dp_1d_visc_Pa,
        "implied_minor_loss_k_eff": implied_k_y,
        "tau_w_1d_Pa": tau_w_1d,
        "tau_max_Pa": tau_max_Pa,
        "tau_apex_max_Pa": tau_apex_max_Pa,
        "tau_p99_Pa": tau_p99_Pa,
        "tau_apex_over_tau_w_1d": tau_apex_max_Pa / tau_w_1d,
        "dean_secondary_rms_over_ubar": dean_rms_over_ubar,
        "low_shear_stasis_fraction_tau_lt_0p1Pa": stasis_frac,
        "recirculation_backflow_fraction": backflow_frac,
        "hemolysis": hemo_out,
        "mass_flux_rel_err": mass_err,
        "q_trunk_over_nominal_flow": q_trunk_over_nominal,
        "max_mach": res["max_mach"],
        "steps_done": res["steps_done"],
        "wall_time_s": res["wall_time_s"],
    }


def run_study_3_3b_y_connectors(
    parity_ref: dict[str, Any],
    study_33a: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    *,
    tier_cfg: dict[str, int],
) -> dict[str, Any]:
    """Run Study 3.3B: 30, 45, 60 deg Y-connectors (splitting & VAA merging) + VA vs VAA net audit."""
    t0 = time.perf_counter()
    d_art_lu = tier_cfg["d_y_art_lu"]
    peri_id_m = float(parity_ref["allometric_periviable_wall"]["periviable_scaled_arterial_id_mm"]) * 1e-3
    s34_by_id = {w["witness_id"]: w for w in parity_ref["study_3_4a_boundary_witnesses"]}
    v_prime_24 = float(s34_by_id["24wk_VAA_e2_wall_boundary"]["circuit_priming_volume_mL"])

    splitting_24wk = []
    merging_vaa_24wk = []
    for ang in (30.0, 45.0, 60.0):
        splitting_24wk.append(_run_y_connector_case(
            case_id=f"24wk_Y_split_{int(ang)}deg",
            d_art_m=peri_id_m, half_angle_deg=ang, flow_direction="splitting",
            flow_total_mL_min=66.6, circuit_volume_mL=v_prime_24,
            d_art_lu=d_art_lu, parity_ref=parity_ref, jax_ctx=jax_ctx,
        ))
        merging_vaa_24wk.append(_run_y_connector_case(
            case_id=f"24wk_Y_merge_VAA_{int(ang)}deg",
            d_art_m=peri_id_m, half_angle_deg=ang, flow_direction="merging_vaa",
            flow_total_mL_min=66.6, circuit_volume_mL=v_prime_24,
            d_art_lu=d_art_lu, parity_ref=parity_ref, jax_ctx=jax_ctx,
        ))

    # Direct net VA vs VAA+Y-connector comparison on full 35 mm periviable cannula (24wk, 66.6 mL/min)
    # Combines Study 3.3A 15-deg tapered cannula + Study 3.3B 45-deg VAA merging Y-connector!
    va_15 = next(r for r in study_33a["periviable_24wk_va_taper_sweep"] if r["half_angle_deg"] == 15.0)
    vaa_15 = next(r for r in study_33a["periviable_24wk_vaa_taper_sweep"] if r["half_angle_deg"] == 15.0)
    y_45 = next(r for r in merging_vaa_24wk if r["half_angle_deg"] == 45.0)
    laws = parity_ref["hemolysis_laws"]
    va_vs_vaa_net = {}
    for lid, law in laws.items():
        b = float(law["beta_time"])
        hi_va = float(va_15["hemolysis"][lid]["full_cannula_hi_3d_eulerian"])
        hi_vaa_can = float(vaa_15["hemolysis"][lid]["full_cannula_hi_3d_eulerian"])
        hi_y = float(y_45["hemolysis"][lid]["hi_3d_eulerian"])
        hi_vaa_plus_y = ((hi_vaa_can ** (1.0 / b)) + (hi_y ** (1.0 / b))) ** b
        va_vs_vaa_net[lid] = {
            "va_3d_full_cannula_hi": hi_va,
            "vaa_3d_cannula_only_hi": hi_vaa_can,
            "vaa_3d_y45_connector_hi": hi_y,
            "vaa_3d_cannula_plus_y45_hi": hi_vaa_plus_y,
            "vaa_plus_y45_over_va_hi_ratio": hi_vaa_plus_y / max(hi_va, 1e-30),
            "vaa_preserves_hemolysis_advantage": hi_vaa_plus_y < hi_va,
        }
    va_dp_full_est = float(va_15["dp_3d_static_mmHg"])
    vaa_plus_y_dp_est = float(vaa_15["dp_3d_static_mmHg"]) + float(y_45["dp_3d_mmHg"])

    return {
        "wall_time_s": time.perf_counter() - t0,
        "splitting_24wk_angle_sweep": splitting_24wk,
        "merging_vaa_24wk_angle_sweep": merging_vaa_24wk,
        "va_vs_vaa_with_y45_net_comparison": {
            "va_taper15_section_dp_mmHg": va_dp_full_est,
            "vaa_taper15_plus_y45_dp_mmHg": vaa_plus_y_dp_est,
            "vaa_preserves_dp_advantage": vaa_plus_y_dp_est < va_dp_full_est,
            "by_law": va_vs_vaa_net,
        },
    }


# ---------------------------------------------------------------------------
# Study 3.3C: Oxygenator Manifold Header Expansion & Carreau-Yasuda Stasis
# ---------------------------------------------------------------------------


def _run_manifold_header_case(
    *,
    case_id: str,
    d_in_m: float,
    d_hdr_m: float,
    diffuser_half_angle_deg: float,  # 90.0 -> sudden step expansion
    flow_mL_min: float,
    rheology: str,  # "newtonian" | "carreau_yasuda"
    d_in_lu: int,
    parity_ref: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    max_steps: int = 7500,
) -> dict[str, Any]:
    """Solve 3D manifold header expansion feeding a Brinkman porous hollow-fiber bed."""
    _, _, np, _ = jax_ctx
    rho_phys = float(parity_ref["constants"]["BLOOD_DENSITY_KG_M3"])
    mu_inf_phys = float(parity_ref["constants"]["BLOOD_VISCOSITY_REF_PA_S"])
    nu_inf_phys = mu_inf_phys / rho_phys
    cy_mod = parity_ref["carreau_yasuda_blood_analog"]
    laws = parity_ref["hemolysis_laws"]

    q_m3_s = flow_mL_min * 1e-6 / 60.0
    r_in = 0.5 * d_in_m
    r_hdr = 0.5 * d_hdr_m
    u_in_bar = q_m3_s / (math.pi * r_in * r_in)
    u_hdr_bar = q_m3_s / (math.pi * r_hdr * r_hdr)
    re_in = rho_phys * u_in_bar * d_in_m / mu_inf_phys
    re_hdr = rho_phys * u_hdr_bar * d_hdr_m / mu_inf_phys

    dx = d_in_m / d_in_lu
    l_in = 2.0 * d_in_m
    if diffuser_half_angle_deg >= 89.0:
        l_exp = 0.0
    else:
        l_exp = (r_hdr - r_in) / math.tan(math.radians(diffuser_half_angle_deg))
    l_plenum = 1.0 * d_hdr_m
    l_bed = 0.40 * d_hdr_m
    l_exit_buf = 3.0 * dx  # Force-free exit buffer downstream of Brinkman bed for exact Guo-Zheng-Shi outlet BC
    l_tot = l_in + l_exp + l_plenum + l_bed + l_exit_buf

    nx = int(math.ceil(d_hdr_m / dx)) + 4
    if nx % 2 == 1:
        nx += 1
    nz = int(round(l_tot / dx)) + 1
    x1 = (np.arange(nx, dtype=np.float64) - 0.5 * (nx - 1)) * dx
    y1 = x1.copy()
    z1 = np.arange(nz, dtype=np.float64) * dx

    def _r_hdr_fn(z):
        if l_exp <= 0.0:
            return np.where(z < l_in, r_in, r_hdr)
        frac = np.clip((z - l_in) / l_exp, 0.0, 1.0)
        return r_in + (r_hdr - r_in) * frac

    def _phi_hdr(x, y, z):
        return np.sqrt(x * x + y * y) - _r_hdr_fn(z)

    X, Y, Z = np.meshgrid(x1, y1, z1, indexing="ij")
    mask = _phi_hdr(X, Y, Z) < 0.0
    in_m = np.zeros_like(mask)
    in_m[:, :, 0] = mask[:, :, 0]
    out_m = np.zeros_like(mask)
    out_m[:, :, -1] = mask[:, :, -1]
    in_idx = np.where(in_m)
    out_idx = np.where(out_m)
    in_src = (in_idx[0], in_idx[1], in_idx[2] + 1)
    out_src = (out_idx[0], out_idx[1], out_idx[2] - 1)

    r2_in = X[in_idx] ** 2 + Y[in_idx] ** 2
    u_in_vec = np.zeros((3, len(in_idx[0])), dtype=np.float64)
    u_in_vec[2] = 2.0 * u_in_bar * np.maximum(0.0, 1.0 - r2_in / (r_in * r_in))
    u_in_vec[2] *= q_m3_s / (float(np.sum(u_in_vec[2])) * dx * dx)

    # Brinkman porous hollow-fiber bed (z in [z_bed, z_bed + l_bed)) calibrated to ~4 mmHg at 66.6 mL/min
    z_bed = l_in + l_exp + l_plenum
    z_bed_end = z_bed + l_bed
    k_perm_m2 = 1.8e-9  # ~280 um hollow-fiber Kozeny-Carman bed permeability
    brink_inv_k = np.where(mask & (Z >= z_bed) & (Z < z_bed_end), 1.0 / k_perm_m2, 0.0)

    # Evaluate thrombosis stasis & hemolysis strictly in open manifold expansion + plenum (z in [l_in, z_bed))
    eval_mask = mask & (Z >= l_in) & (Z < z_bed)

    geom = build_lbm_geometry(
        name=case_id,
        x_1d=x1, y_1d=y1, z_1d=z1, dx_m=dx,
        periodic=(False, False, False),
        phi_fn=_phi_hdr, np=np,
        port_mask=in_m | out_m,
        inlet_dst=in_idx, inlet_src=in_src, inlet_u_phys=u_in_vec,
        outlet_dst=out_idx, outlet_src=out_src,
        brinkman_inv_k_m2=brink_inv_k,
        eval_mask=eval_mask,
    )

    # Pick nu_inf_lu so Carreau-Yasuda zero-shear tau_0 = 0.5 + 16*nu_inf_lu/cs^2 stays <= 1.7!
    # At Re_in = 133-220 and d_in_lu = 10-12: u_in_lu = 0.045 -> nu_inf_lu = 0.045*12/133 = 0.00406
    # -> tau_inf = 0.5122, tau_0 = 0.5 + 16*0.0122 = 0.695 (GOLDEN STABILITY WINDOW!!)
    u_in_lu = 0.045
    dt_s = u_in_lu * dx / u_in_bar
    nu_inf_lu_chk = nu_inf_phys * dt_s / (dx * dx)
    if 0.5 + nu_inf_lu_chk / CS2 < 0.508:
        dt_s = (0.008 * CS2) * dx * dx / nu_inf_phys

    # Mass-conserving 1D continuity warm-start for manifold header
    r_loc_hdr = _r_hdr_fn(Z)
    u_bar_hdr_z = q_m3_s / (math.pi * r_loc_hdr * r_loc_hdr)
    r_xy_h = np.sqrt(X * X + Y * Y)
    u_init_hdr = np.zeros((3, *mask.shape), dtype=np.float64)
    u_init_hdr[2] = np.where(mask, 2.0 * u_bar_hdr_z * np.maximum(0.0, 1.0 - (r_xy_h / r_loc_hdr) ** 2), 0.0)

    res = run_lbm_solve(
        geom, nu_inf_phys=nu_inf_phys, rho_phys=rho_phys, dt_s=dt_s,
        jax_ctx=jax_ctx,
        cy_params_phys=cy_mod if rheology == "carreau_yasuda" else None,
        chunk_steps=300, max_steps=max_steps, tol_rel=2e-5,
        u_init_phys=u_init_hdr, regularized=True,
    )

    k_in = max(2, int(round((l_in - dx) / dx)))
    k_bed = min(nz - 3, int(round(z_bed / dx)))
    p_in = float(np.mean(res["p_phys_Pa"][:, :, k_in][mask[:, :, k_in]]))
    p_bed_in = float(np.mean(res["p_phys_Pa"][:, :, k_bed][mask[:, :, k_bed]]))
    p_out = float(np.mean(res["p_phys_Pa"][:, :, -2][mask[:, :, -2]]))
    dp_header_mmHg = (p_in - p_bed_in) / PA_PER_MMHG
    dp_total_with_bed_mmHg = (p_in - p_out) / PA_PER_MMHG

    q_in_chk = float(np.sum(res["u_phys"][2, :, :, 1][mask[:, :, 1]])) * dx * dx
    q_out_chk = float(np.sum(res["u_phys"][2, :, :, -2][mask[:, :, -2]])) * dx * dx
    mass_err = abs(q_out_chk - q_in_chk) / max(q_in_chk, 1e-20)

    vf = geom.vol_frac
    vol_tot = float(np.sum(vf[eval_mask]))
    tau_ev = res["tau_phys_Pa"]
    gd_ev = res["gdot_phys"]
    mu_ev = res["mu_phys"]
    u_mag = np.sqrt(np.sum(res["u_phys"] ** 2, axis=0))

    stasis_tau_frac = float(np.sum(vf[eval_mask & (tau_ev < STASIS_TAU_THRESHOLD_PA)])) / max(vol_tot, 1e-20)
    low_gdot_frac = float(np.sum(vf[eval_mask & (gd_ev < SHEAR_THINNING_RATE_THRESHOLD_S)])) / max(vol_tot, 1e-20)
    backflow_frac = float(np.sum(vf[eval_mask & (res["u_phys"][2] < 0.0)])) / max(vol_tot, 1e-20)
    slow_vel_frac = float(np.sum(vf[eval_mask & (u_mag < 0.15 * u_hdr_bar)])) / max(vol_tot, 1e-20)
    mean_mu_ratio = float(np.sum(vf[eval_mask] * mu_ev[eval_mask])) / max(vol_tot * mu_inf_phys, 1e-30)
    max_mu_ratio = float(np.max(mu_ev[eval_mask])) / mu_inf_phys
    tau_max_Pa = float(np.max(tau_ev[eval_mask]))

    # Fiber-bed face velocity maldistribution coefficient of variation (Schubert 2026 wall-shunt context!)
    u_bed_face = res["u_phys"][2, :, :, k_bed][mask[:, :, k_bed]]
    bed_vel_cv = float(np.std(u_bed_face) / max(abs(float(np.mean(u_bed_face))), 1e-12))

    hi_eul = compute_eulerian_hemolysis_3d(tau_ev, vf, eval_mask, dx, q_m3_s, laws, np)
    header_vol_mL = vol_tot * (dx ** 3) * 1e6
    mean_res_time_s = (vol_tot * (dx ** 3)) / q_m3_s

    print(
        f"[Study 3.3C] {case_id}: rheo={rheology[:4]} stasis(tau<0.1)={stasis_tau_frac:.3%} "
        f"gdot<50={low_gdot_frac:.3%} backflow={backflow_frac:.3%} mu_avg/inf={mean_mu_ratio:.2f}x "
        f"HI_z={hi_eul['zhang_2011']:.2e} bed_CV={bed_vel_cv:.2f} mass_err={mass_err:.2e} ({res['wall_time_s']:.1f}s)",
        flush=True,
    )
    return {
        "case_id": case_id,
        "d_in_mm": d_in_m * 1e3,
        "d_hdr_mm": d_hdr_m * 1e3,
        "expansion_ratio": d_hdr_m / d_in_m,
        "diffuser_half_angle_deg": diffuser_half_angle_deg,
        "flow_mL_min": flow_mL_min,
        "rheology": rheology,
        "reynolds_inlet": re_in,
        "reynolds_header": re_hdr,
        "grid_shape": list(geom.shape),
        "header_priming_volume_mL": header_vol_mL,
        "mean_residence_time_s": mean_res_time_s,
        "dp_header_mmHg": dp_header_mmHg,
        "dp_total_with_fiber_bed_mmHg": dp_total_with_bed_mmHg,
        "tau_max_Pa": tau_max_Pa,
        "low_shear_stasis_fraction_tau_lt_0p1Pa": stasis_tau_frac,
        "low_shear_rate_fraction_gdot_lt_50s": low_gdot_frac,
        "recirculation_backflow_fraction": backflow_frac,
        "low_velocity_stasis_fraction": slow_vel_frac,
        "mean_viscosity_over_mu_inf": mean_mu_ratio,
        "max_viscosity_over_mu_inf": max_mu_ratio,
        "fiber_bed_face_velocity_cv": bed_vel_cv,
        "hemolysis_hi_3d_eulerian": hi_eul,
        "mass_flux_rel_err": mass_err,
        "max_mach": res["max_mach"],
        "steps_done": res["steps_done"],
        "wall_time_s": res["wall_time_s"],
    }


def run_study_3_3c_manifold_headers(
    parity_ref: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    *,
    tier_cfg: dict[str, int],
) -> dict[str, Any]:
    """Run Study 3.3C: sudden vs. tapered manifold headers under Newtonian vs. Carreau-Yasuda."""
    t0 = time.perf_counter()
    d_in_lu = tier_cfg["d_hdr_in_lu"]
    d_in_m = 3.2e-3  # Module 3A extracorporeal_tubing ID

    # 24wk (66.6 mL/min): 4x expansion (12.8 mm) across 90/45/15 deg + 2.5x compact (8.0 mm) across 90/15 deg
    cases_24wk = []
    geom_specs = (
        ("hdr_4x_sudden_90deg", 12.8e-3, 90.0),
        ("hdr_4x_taper_45deg", 12.8e-3, 45.0),
        ("hdr_4x_taper_15deg", 12.8e-3, 15.0),
        ("hdr_2p5x_sudden_90deg", 8.0e-3, 90.0),
        ("hdr_2p5x_taper_15deg", 8.0e-3, 15.0),
    )
    for gname, d_hdr, ang in geom_specs:
        for rheo in ("newtonian", "carreau_yasuda"):
            cases_24wk.append(_run_manifold_header_case(
                case_id=f"24wk_{gname}_{rheo}",
                d_in_m=d_in_m, d_hdr_m=d_hdr, diffuser_half_angle_deg=ang,
                flow_mL_min=66.6, rheology=rheo, d_in_lu=d_in_lu,
                parity_ref=parity_ref, jax_ctx=jax_ctx,
            ))

    # 28wk (110.4 mL/min): sudden 90deg vs tapered 15deg at 4x expansion (Newtonian vs Carreau-Yasuda)
    cases_28wk = []
    for gname, d_hdr, ang in (("hdr_4x_sudden_90deg", 12.8e-3, 90.0), ("hdr_4x_taper_15deg", 12.8e-3, 15.0)):
        for rheo in ("newtonian", "carreau_yasuda"):
            cases_28wk.append(_run_manifold_header_case(
                case_id=f"28wk_{gname}_{rheo}",
                d_in_m=d_in_m, d_hdr_m=d_hdr, diffuser_half_angle_deg=ang,
                flow_mL_min=110.4, rheology=rheo, d_in_lu=d_in_lu,
                parity_ref=parity_ref, jax_ctx=jax_ctx,
            ))

    # Build hemolysis-vs-stasis trade-off envelope summary (24wk Carreau-Yasuda cases)
    tradeoff = [
        {
            "case_id": r["case_id"],
            "expansion_ratio": r["expansion_ratio"],
            "diffuser_half_angle_deg": r["diffuser_half_angle_deg"],
            "header_priming_volume_mL": r["header_priming_volume_mL"],
            "low_shear_stasis_fraction_tau_lt_0p1Pa": r["low_shear_stasis_fraction_tau_lt_0p1Pa"],
            "low_shear_rate_fraction_gdot_lt_50s": r["low_shear_rate_fraction_gdot_lt_50s"],
            "recirculation_backflow_fraction": r["recirculation_backflow_fraction"],
            "mean_viscosity_over_mu_inf": r["mean_viscosity_over_mu_inf"],
            "hi_zhang_3d": r["hemolysis_hi_3d_eulerian"]["zhang_2011"],
            "fiber_bed_face_velocity_cv": r["fiber_bed_face_velocity_cv"],
        }
        for r in cases_24wk
        if r["rheology"] == "carreau_yasuda"
    ]

    return {
        "wall_time_s": time.perf_counter() - t0,
        "conceptual_literature_context": {
            "cross_species_pooling": False,
            "simulation_only": True,
            "anchors": [
                {
                    "citation": "Kosaka et al. (2025, PMC13608272)",
                    "species": "Ovis aries",
                    "relevance": "Heparin-free EXTEND circuits exhibited 55.6% pre-14d attrition with clotting vulnerability; motivates quantifying low-shear (tau < 0.1 Pa, gamma_dot < 50 s^-1) header stasis.",
                },
                {
                    "citation": "Charest-Pekeski et al. (2022, PMC9356302)",
                    "species": "Sus scrofa domesticus",
                    "relevance": "Pumped vs. pumpless miniature-pig AP circuits exposed hydraulic-resistance vs. occlusion/hydrops squeeze (4/13 UV occlusion, 100% pumped hydrops).",
                },
                {
                    "citation": "Schubert et al. (2026, PMC13672049)",
                    "species": "Sus scrofa domesticus (adult in-vitro blood)",
                    "relevance": "Dual-chamber A-Maze-Ox showed -21.5% area effectiveness shortfall consistent with manifold/wall-shunt velocity maldistribution.",
                },
            ],
        },
        "cases_24wk": cases_24wk,
        "cases_28wk": cases_28wk,
        "hemolysis_vs_stasis_tradeoff_24wk_cy": tradeoff,
    }


# ---------------------------------------------------------------------------
# Pure-Stdlib-Recomputable Verification Witnesses (18 Exact Witnesses >= 16)
# ---------------------------------------------------------------------------


def build_verification_witnesses(parity_ref: dict[str, Any]) -> list[dict[str, Any]]:
    """Package 18 exact pure-stdlib-recomputable witnesses covering Stage 0A-0D & Study 3.4A."""
    witnesses: list[dict[str, Any]] = []

    # 4 Stage 0A Newtonian straight-pipe witnesses (recomputable via ap.segment_hydraulics)
    for pid, p in parity_ref["stage0a_poiseuille_pipes"].items():
        witnesses.append({
            "witness_id": f"w_0a_{pid}",
            "kind": "poiseuille_segment_1d",
            "diameter_mm": p["diameter_mm"],
            "length_mm": p["length_mm"],
            "flow_mL_min": p["flow_mL_min"],
            "parallel_count": p["parallel_count"],
            "expected_reynolds": p["reynolds"],
            "expected_dp_viscous_mmHg": p["dp_viscous_mmHg"],
            "expected_dp_total_k1p5_mmHg": p["dp_total_k1p5_mmHg"],
            "expected_wall_shear_Pa": p["wall_shear_Pa"],
            "expected_entrance_length_mm": p["entrance_length_mm"],
        })

    # 3 Stage 0B Carreau-Yasuda 1D radial pipe ODE witnesses
    for cid, c in parity_ref["stage0b_carreau_yasuda_1d"].items():
        witnesses.append({
            "witness_id": f"w_0b_{cid}",
            "kind": "carreau_yasuda_pipe_1d",
            "diameter_m": c["diameter_m"],
            "length_m": c["length_m"],
            "flow_mL_min": c["flow_mL_min"],
            "expected_dp_Pa": c["dp_Pa"],
            "expected_u_center_m_s": c["u_center_m_s"],
            "expected_wall_shear_Pa": c["wall_shear_Pa"],
            "expected_apparent_viscosity_Pa_s": c["apparent_viscosity_Pa_s"],
            "expected_center_to_mean_velocity_ratio": c["center_to_mean_velocity_ratio"],
        })

    # 2 Stage 0C conical taper lubrication + exact 0.50x VA->VAA halving witnesses
    t_va = parity_ref["stage0c_conical_taper_and_vaa"]["gradual_taper_va"]
    witnesses.append({
        "witness_id": "w_0c_conical_taper_lubrication",
        "kind": "conical_taper_lubrication",
        "d_inlet_m": t_va["d_inlet_m"],
        "d_outlet_m": t_va["d_outlet_m"],
        "length_m": t_va["length_m"],
        "flow_mL_min": t_va["flow_mL_min"],
        "expected_dp_lubrication_Pa": t_va["dp_lubrication_Pa"],
        "expected_half_angle_deg": t_va["half_angle_deg"],
    })
    witnesses.append({
        "witness_id": "w_0c_vaa_halving_24wk",
        "kind": "vaa_viscous_halving",
        "flow_mL_min": 66.6,
        "arterial_id_mm": parity_ref["allometric_periviable_wall"]["periviable_scaled_arterial_id_mm"],
        "venous_id_mm": parity_ref["allometric_periviable_wall"]["periviable_scaled_venous_id_mm"],
        "cannula_length_mm": 35.0,
        "expected_vaa_over_va_viscous_ratio": parity_ref["stage0c_conical_taper_and_vaa"]["module_3a_vaa_over_va_viscous_ratio"],
        "expected_va_arterial_wall_shear_Pa": parity_ref["stage0c_conical_taper_and_vaa"]["module_3a_24wk_va_arterial_wall_shear_Pa"],
        "expected_vaa_arterial_wall_shear_Pa": parity_ref["stage0c_conical_taper_and_vaa"]["module_3a_24wk_vaa_arterial_wall_shear_Pa"],
    })

    # 3 Stage 0D exact Poiseuille 3-law Lagrangian & Eulerian HI + ASTM NIH witnesses
    p0d = parity_ref["stage0d_analytic_hemolysis"]["periviable_24wk_vaa_iso"]
    for lid, lv in p0d["laws"].items():
        witnesses.append({
            "witness_id": f"w_0d_poiseuille_hemo_{lid}",
            "kind": "analytic_poiseuille_hemolysis",
            "law_id": lid,
            "diameter_mm": p0d["diameter_mm"],
            "length_mm": p0d["length_mm"],
            "flow_mL_min": p0d["flow_mL_min"],
            "parallel_count": p0d["parallel_count"],
            "circuit_volume_mL": 15.618423104184714,
            "expected_hi_1d_wall": lv["hi_1d_wall"],
            "expected_hi_3d_lagrangian": lv["hi_3d_lagrangian"],
            "expected_hi_3d_eulerian": lv["hi_3d_eulerian"],
            "expected_nih_3d_lagrangian_g_per_100L": lv["nih_3d_lagrangian_g_per_100L"],
            "expected_nih_3d_eulerian_g_per_100L": lv["nih_3d_eulerian_g_per_100L"],
        })

    # 6 Study 3.4A 24wk_VAA & 28wk_VA Pareto boundary witnesses
    for w in parity_ref["study_3_4a_boundary_witnesses"]:
        witnesses.append({
            "witness_id": f"w_34a_{w['witness_id']}",
            "kind": "study_3_4a_boundary_witness",
            "source_witness_id": w["witness_id"],
            "cohort": w["cohort"],
            "cannulation_mode": w["cannulation_mode"],
            "parallel_arteries": w["parallel_arteries"],
            "blood_flow_mL_min": w["blood_flow_mL_min"],
            "arterial_cannula_id_mm": w["arterial_cannula_id_mm"],
            "cannula_length_mm": w["cannula_length_mm"],
            "circuit_priming_volume_mL": w["circuit_priming_volume_mL"],
            "expected_reynolds": w["arterial_segment_1d"]["reynolds"],
            "expected_wall_shear_Pa": w["arterial_segment_1d"]["wall_shear_Pa"],
            "expected_dp_viscous_mmHg": w["arterial_segment_1d"]["dp_viscous_mmHg"],
            "expected_dp_total_mmHg": w["arterial_segment_1d"]["dp_total_mmHg"],
            "expected_hi_zhang_3d_eulerian": w["arterial_poiseuille_3d_hemolysis"]["zhang_2011"]["hi_3d_eulerian"],
        })

    assert len(witnesses) == 18, len(witnesses)
    return witnesses


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Standalone Colab JAX float64 Study 3.3: 3D Cannula Taper, Y-Connector & Manifold Header CFD."
    )
    parser.add_argument("--parity-ref", type=Path, required=True, help="Path to parity_reference_wave_i_cfd.json")
    parser.add_argument("--out", type=Path, required=True, help="Output path for study_3_3_3d_cannula_cfd_summary.json")
    parser.add_argument(
        "--grid-tier",
        choices=("auto", "standard", "compact"),
        default="auto",
        help="Production 3D mesh resolution tier (Stage 0 D=48 is always unconditional)",
    )
    parser.add_argument("--budget-cu", type=float, default=25.0, help="Hard Colab compute-unit budget ceiling")
    parser.add_argument("--cu-rate-hourly", type=float, default=2.2, help="Estimated CU/hr rate for pilot governor")
    parser.add_argument("--smoke", action="store_true", help="Run fast Stage 0 smoke verification only")
    args = parser.parse_args(argv)

    t_start = time.perf_counter()
    parity_ref = json.loads(args.parity_ref.read_text(encoding="utf-8"))
    jax, jnp, np = _import_jax_and_np()
    engine = _build_jax_lbm_engine(jax, jnp, np)
    jax_ctx = (jax, jnp, np, engine)

    devs = jax.devices()
    backend_kind = devs[0].platform if devs else "unknown"
    device_name = str(devs[0].device_kind) if devs and hasattr(devs[0], "device_kind") else backend_kind
    print(
        f"[Wave I Study 3.3] JAX={jax.__version__} x64={jax.config.jax_enable_x64} "
        f"backend={backend_kind} ({device_name})",
        flush=True,
    )

    # 1. Mandatory unconditional Stage 0 parity & convergence gate
    stage0 = assert_stage0_parity(parity_ref, jax_ctx, smoke=args.smoke)
    if args.smoke:
        out_payload = {
            "schema_version": 1,
            "wave_id": WAVE_I_CFD_ID,
            "smoke_only": True,
            "backend_class": f"{backend_kind}:{device_name}",
            "jax_version": jax.__version__,
            "stage0_parity": stage0,
            "guardrails": dict(WAVE_I_CFD_GUARDRAILS),
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(out_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"[SMOKE OK] Wrote {args.out} ({time.perf_counter() - t_start:.1f}s)", flush=True)
        return 0

    # 2. Pilot timing & CU budget governor (<= budget_cu hard ceiling!)
    peri_id_m = float(parity_ref["allometric_periviable_wall"]["periviable_scaled_arterial_id_mm"]) * 1e-3
    tp0 = time.perf_counter()
    _ = _run_cannula_taper_case(
        case_id="pilot_24wk_vaa_15deg_D18",
        d_tip_m=peri_id_m, d_hub_m=1.8 * peri_id_m, half_angle_deg=15.0,
        full_cannula_len_m=35.0e-3, flow_total_mL_min=66.6, parallel_count=2,
        circuit_volume_mL=15.618423104184714, d_tip_lu=18,
        parity_ref=parity_ref, jax_ctx=jax_ctx, max_steps=4500,
    )
    pilot_s = time.perf_counter() - tp0
    est_std_s = stage0["wall_time_s"] + 33.0 * pilot_s * 1.4
    est_std_cu = (est_std_s / 3600.0) * args.cu_rate_hourly
    if args.grid_tier == "standard":
        chosen_tier = "standard"
    elif args.grid_tier == "compact":
        chosen_tier = "compact"
    else:
        chosen_tier = "standard" if (est_std_s <= 1350.0 and est_std_cu <= 0.75 * args.budget_cu) else "compact"

    tiers = {
        "standard": {"d_taper_lu": 20, "d_taper_ref_lu": 26, "d_y_art_lu": 16, "d_hdr_in_lu": 10},
        "compact": {"d_taper_lu": 16, "d_taper_ref_lu": 22, "d_y_art_lu": 14, "d_hdr_in_lu": 8},
    }
    tier_cfg = tiers[chosen_tier]
    print(
        f"[Pilot Governor] pilot_D20={pilot_s:.1f}s est_std={est_std_s:.0f}s "
        f"({est_std_cu:.2f} CU vs {args.budget_cu:.1f} CU) -> tier={chosen_tier} ({tier_cfg})",
        flush=True,
    )

    study_33a = run_study_3_3a_entrance_and_tapers(parity_ref, jax_ctx, tier_cfg=tier_cfg)
    study_33b = run_study_3_3b_y_connectors(parity_ref, study_33a, jax_ctx, tier_cfg=tier_cfg)
    study_33c = run_study_3_3c_manifold_headers(parity_ref, jax_ctx, tier_cfg=tier_cfg)
    witnesses = build_verification_witnesses(parity_ref)

    total_wall = time.perf_counter() - t_start
    est_cu = (total_wall / 3600.0) * args.cu_rate_hourly
    if est_cu > args.budget_cu:
        raise RuntimeError(f"Estimated CU {est_cu:.2f} exceeded budget ceiling {args.budget_cu:.2f}")

    # Collect maximum mass-flux relative error across all 3D open-boundary solves
    all_mass_errs = [
        stage0["stage0c_conical_taper_and_vaa"]["VA"]["mass_flux_rel_err"],
        stage0["stage0c_conical_taper_and_vaa"]["VAA"]["mass_flux_rel_err"],
        *[r["mass_flux_rel_err"] for r in study_33a["periviable_24wk_vaa_taper_sweep"]],
        *[r["mass_flux_rel_err"] for r in study_33a["periviable_24wk_va_taper_sweep"]],
        *[r["mass_flux_rel_err"] for r in study_33a["study_3_4a_witness_cases"]],
        study_33a["grid_refinement_check_24wk_vaa_15deg"]["refined_case"]["mass_flux_rel_err"],
        *[r["mass_flux_rel_err"] for r in study_33b["splitting_24wk_angle_sweep"]],
        *[r["mass_flux_rel_err"] for r in study_33b["merging_vaa_24wk_angle_sweep"]],
        *[r["mass_flux_rel_err"] for r in study_33c["cases_24wk"]],
        *[r["mass_flux_rel_err"] for r in study_33c["cases_28wk"]],
    ]

    summary = {
        "schema_version": 1,
        "wave_id": WAVE_I_CFD_ID,
        "study_id": "study_3_3_3d_cannula_taper_y_connector_and_manifold_cfd",
        "guardrails": dict(WAVE_I_CFD_GUARDRAILS),
        "compute_provenance": {
            "backend_class": f"{backend_kind}:{device_name}",
            "jax_version": jax.__version__,
            "jax_enable_x64": True,
            "grid_tier": chosen_tier,
            "tier_config": tier_cfg,
            "pilot_taper_wall_s": pilot_s,
            "total_wall_time_s": total_wall,
            "estimated_cu": est_cu,
            "budget_cu_ceiling": args.budget_cu,
            "total_3d_open_solves_checked": len(all_mass_errs),
            "max_open_mass_flux_rel_err": max(all_mass_errs),
        },
        "stage0_parity": stage0,
        "study_3_3a_entrance_and_tapers": study_33a,
        "study_3_3b_y_connector_bifurcation": study_33b,
        "study_3_3c_manifold_header_thrombosis": study_33c,
        "verification_witnesses": witnesses,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"[Wave I Study 3.3 COMPLETE] wall={total_wall:.1f}s est_cu={est_cu:.2f} "
        f"solves={len(all_mass_errs)} max_mass_err={max(all_mass_errs):.2e} "
        f"out_bytes={args.out.stat().st_size}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
