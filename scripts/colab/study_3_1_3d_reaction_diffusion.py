"""Standalone Colab JAX float64 Study 3.1: 3D Coupled Reaction-Diffusion & Villous/Krogh Validation.

External computational biophysics comparison harness (Decision D29; lives strictly
outside ``src/wombmodels/`` so the core package stays 100% pure Python stdlib).

Validates Module 2A (``src/wombmodels/physics/reaction_diffusion.py`` and
``src/wombmodels/benchmarks/avascular_diffusion_audit.py``) in 3D using a
conservative Shortley-Weller embedded-boundary FVM Newton-Krylov solver in
``JAX float64``:

- Stage 0 (unconditional mandatory parity & convergence gate):
  * 0A: Pointwise reaction/Jacobian & Davenport pH parity (< 1e-13).
  * 0B: Exact 0th-order slab (D_dim=1), cylinder (D_dim=2), sphere (D_dim=3) (< 1e-10).
  * 0C-i: 1st-order 3D sphere O(h^2) convergence across N in {32, 64, 96, 128} (p >= 1.8).
  * 0C-ii: Krogh-Erlang inner-capillary Shortley-Weller O(h^2) convergence (p >= 1.8).
  * 0C-iii: Krogh-Erlang curved outer zero-flux Neumann cut-cell verification (p >= 1.3, < 1e-4 mM).
  * 0D: Coupled nonlinear 4-species 3D sphere vs Module 2A 1D sphere across N in {32, 64, 96, 128}
        (< 0.5% at N=96, < 0.3% at N=128) + 3D spherical critical radii (< 1.0%).
  * Hard runtime assertion enforcing global steady-state carbon conservation < 1e-12 on EVERY solve.
- Study 3.1A: Asymmetric 3D embryoid morphometry (prolate ellipsoids, oblate bilaminar discs,
  cavitated eccentric blastocyst Modes a/b + Bondarenko 2023, curved C-shaped embryo,
  strictly species-separated Aguilera-Castrejon 2021 & human CS5-CS14 volume-fraction atlases).
- Study 3.1B: 3D 5 mbar drum vs counterfactual 6.5 psi acidosis (fixed 5% vs isocapnic 3.42% CO2)
  & separated unreviewed preprint Lokshtanov 2026 hyperoxia R_O2-vs-R_pH crossover.
- Study 3.1C: Volume-matched core-vs-shell metabolic heterogeneity & full-sphere bottom-cap
  occlusion (0/25/50%) x finite-Biot Robin boundary resistance + flat-floor hemisphere symmetry check.
- Study 3.1D: Strictly species-separated human & mouse 3D villous/Krogh capillary micro-geometry
  arrays (1D circular Krogh, periodic hex, square, eccentric, and 3D periodic-square helical +
  axial arterial-to-venous pO2 depletion).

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
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

# Avoid preallocating entire GPU VRAM on shared Colab VMs
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")
os.environ.setdefault("XLA_PYTHON_CLIENT_ALLOCATOR", "platform")

WAVE_G_ID = "wave-g-colab-3d-reaction-diffusion-validation-2026-12-29"

WAVE_G_GUARDRAILS: dict[str, object] = {
    "biological_gates_advanced": 0,
    "clinical_setpoints": False,
    "procurement_authorized": False,
    "protocol_instruction": False,
    "cross_species_pooling": False,
    "simulation_only": True,
}

# Physical constants verbatim from src/wombmodels/physics/reaction_diffusion.py
ALPHA_O2_MM_PER_MMHG = 1.35e-3
ALPHA_CO2_MM_PER_MMHG = 0.0306
P_H2O_37C_MMHG = 47.07
PK1_PRIME_37C = 6.10
ATM_MMHG = 760.0
MBAR_TO_MMHG = 0.75006168
PSI_TO_MBAR = 68.94757293168

DEFAULT_HCO3_BATH_MM = 24.0
DEFAULT_BETA_NB_MM_PER_PH = 15.0
DEFAULT_D_O2_M2_S = 2.0e-9
DEFAULT_D_GLC_M2_S = 6.0e-10
DEFAULT_D_LAC_M2_S = 8.0e-10
DEFAULT_D_CO2_M2_S = 1.6e-9

DEFAULT_O2_HYPOXIA_THRESHOLD_MM = 0.005
DEFAULT_GLC_DEPLETION_THRESHOLD_MM = 0.5
DEFAULT_LAC_TOXICITY_THRESHOLD_MM = 10.0
DEFAULT_PH_ACIDOSIS_THRESHOLD = 7.15

THETA_MIN = 1.0e-3
CARBON_CONSERVATION_LIMIT = 1.0e-12


def _import_jax_and_np():
    import numpy as np
    import jax
    jax.config.update("jax_enable_x64", True)
    import jax.numpy as jnp
    return jax, jnp, np


# ---------------------------------------------------------------------------
# Mesh / Embedded-Boundary Representation
# ---------------------------------------------------------------------------


@dataclass
class Mesh3D:
    """Embedded-boundary 3D FVM mesh for a dimensionless or physical domain."""

    name: str
    shape: tuple[int, int, int]
    spacings: tuple[float, float, float]  # (hx, hy, hz) in meters
    periodic: tuple[bool, bool, bool]
    d_dim: int  # Active non-extruded dimension in {1, 2, 3}
    mask: Any  # bool (Nx, Ny, Nz)
    # Interior neighbor geometric conductances (A_d / h_d * D_rel_face) across 6 faces:
    # (xm, xp, ym, yp, zm, zp), zero across exterior/Neumann faces, symmetric across interior/periodic faces
    g_int: tuple[Any, Any, Any, Any, Any, Any]
    # Boundary (Dirichlet/Robin) cut-face geometric conductances across 6 faces:
    # A_d / (theta * h_d) for Dirichlet (multiplied by D_s), or Robin factor computed per species
    g_bc_dir: tuple[Any, Any, Any, Any, Any, Any]
    # Boundary cut fractions theta for Robin per-species harmonic resistance (0 where not Robin/Dirichlet)
    theta_bc: tuple[Any, Any, Any, Any, Any, Any]
    is_bc_face: tuple[Any, Any, Any, Any, Any, Any]
    # Control volume V_i (m^3) used identically in PDE reaction terms for exact carbon conservation
    vol_pde: Any
    # Geometric tissue volume (m^3) from 4^3 sub-cell quadrature for physical volume-fraction diagnostics
    vol_geom_tissue: Any
    # Per-cell reaction multiplier (1.0 uniform, spatial OCR multiplier for core/shell, alpha_tissue for Mode a cavity)
    rxn_scale: Any
    # Optional per-cell boundary excess concentration dc_bc (mM) for inhomogeneous Dirichlet (e.g. axial pO2)
    # Tuple of 6 arrays for O2 boundary offset (dc_bc_o2 = c_bc_o2 - c_bath_o2); None when homogeneous
    dc_bc_o2_faces: tuple[Any, Any, Any, Any, Any, Any] | None = None
    # Coordinates (1D arrays in meters)
    x_1d: Any = None
    y_1d: Any = None
    z_1d: Any = None
    # Optional Robin Biot mass-transfer coefficients per species (k_o2, k_glc, k_lac, k_co2) in m/s
    k_robin_m_s: tuple[float, float, float, float] | None = None
    # Optional cavity volume (m^3) for Mode a/b blastocyst diagnostics
    cavity_volume_m3: float = 0.0
    # Reflection-symmetry multiplicity (1=full, 4=quadrant, 8=octant) for exact full-domain volume/flux reporting
    symmetry_mult: int = 1


def _bisect_ray_phi(
    phi_fn: Callable[[Any, Any, Any], Any],
    x0: Any,
    y0: Any,
    z0: Any,
    dx: float,
    dy: float,
    dz: float,
    np: Any,
    n_iter: int = 40,
) -> Any:
    """Exact 40-step vectorized bisection for theta in (0, 1] where phi(p0 + theta * dp) = 0."""
    lo = np.zeros_like(x0, dtype=np.float64)
    hi = np.ones_like(x0, dtype=np.float64)
    for _ in range(n_iter):
        mid = 0.5 * (lo + hi)
        val = phi_fn(x0 + mid * dx, y0 + mid * dy, z0 + mid * dz)
        lo = np.where(val < 0.0, mid, lo)
        hi = np.where(val < 0.0, hi, mid)
    return 0.5 * (lo + hi)


def _subcell_fraction(
    phi_fn: Callable[[Any, Any, Any], Any],
    xc: Any,
    yc: Any,
    zc: Any,
    hx: float,
    hy: float,
    hz: float,
    d_dim: int,
    np: Any,
    n_sub: int = 4,
) -> Any:
    """Compute sub-cell fraction of phi < 0 using n_sub^d_dim midpoint quadrature."""
    offs = (np.arange(n_sub, dtype=np.float64) + 0.5) / n_sub - 0.5
    ox = offs * hx
    oy = offs * hy if d_dim >= 2 else np.array([0.0], dtype=np.float64)
    oz = offs * hz if d_dim >= 3 else np.array([0.0], dtype=np.float64)
    acc = np.zeros_like(xc, dtype=np.float64)
    total = len(ox) * len(oy) * len(oz)
    for dx in ox:
        for dy in oy:
            for dz in oz:
                acc += (phi_fn(xc + dx, yc + dy, zc + dz) < 0.0).astype(np.float64)
    return acc / float(total)


def build_embedded_mesh(
    *,
    name: str,
    x_bounds: tuple[float, float],
    y_bounds: tuple[float, float],
    z_bounds: tuple[float, float],
    shape: tuple[int, int, int],
    periodic: tuple[bool, bool, bool],
    d_dim: int,
    phi_domain: Callable[[Any, Any, Any], Any],
    np: Any,
    is_neumann_ext: Callable[[Any, Any, Any], Any] | None = None,
    use_subcell_vol_on_neumann: bool = False,
    rxn_scale_fn: Callable[[Any, Any, Any], Any] | None = None,
    d_rel_cell_fn: Callable[[Any, Any, Any], Any] | None = None,
    dc_bc_o2_fn: Callable[[Any, Any, Any], Any] | None = None,
    k_robin_m_s: tuple[float, float, float, float] | None = None,
    cavity_phi_fn: Callable[[Any, Any, Any], Any] | None = None,
    cavity_mode: str | None = None,  # None | "fluid" | "impermeable"
    cavity_d_ratio: float = 1.5,
    symmetry_mult: int = 1,
) -> Mesh3D:
    """Construct a conservative 3D Shortley-Weller embedded-boundary FVM mesh.

    Conventions:
    - ``phi_domain(x, y, z) < 0`` marks active cells inside the computational domain.
    - For exterior cells (``phi >= 0``), ``is_neumann_ext(x_face, y_face, z_face)``
      (evaluated at the ray-surface boundary point) distinguishes zero-flux Neumann
      boundaries (``True``) from Dirichlet/Robin boundaries (``False``).
    - ``d_dim in {1, 2, 3}`` sets the active non-extruded spatial dimension for
      ``V_i^SW = (hx hy hz) * (1 / (2 * d_dim)) * sum_{d in active} (theta_{d-} + theta_{d+})``.
    """
    nx, ny, nz = shape
    hx = (x_bounds[1] - x_bounds[0]) / nx
    hy = (y_bounds[1] - y_bounds[0]) / ny
    hz = (z_bounds[1] - z_bounds[0]) / nz
    x1 = x_bounds[0] + (np.arange(nx, dtype=np.float64) + 0.5) * hx
    y1 = y_bounds[0] + (np.arange(ny, dtype=np.float64) + 0.5) * hy
    z1 = z_bounds[0] + (np.arange(nz, dtype=np.float64) + 0.5) * hz
    X, Y, Z = np.meshgrid(x1, y1, z1, indexing="ij")

    phi = phi_domain(X, Y, Z)
    mask = phi < 0.0
    if not np.any(mask):
        raise RuntimeError(f"Mesh {name!r} has zero active cells")

    # Cavity handling (Study 3.1A.3 Modes a & b)
    cell_vol = hx * hy * hz
    if cavity_phi_fn is not None and cavity_mode == "fluid":
        # Mode (a): full outer ellipsoid is active; cavity has D_cavity = cavity_d_ratio * D_tissue and 0 OCR
        alpha_outer = _subcell_fraction(phi_domain, X, Y, Z, hx, hy, hz, d_dim, np)
        alpha_cav = _subcell_fraction(
            lambda xx, yy, zz: np.maximum(phi_domain(xx, yy, zz), cavity_phi_fn(xx, yy, zz)),
            X, Y, Z, hx, hy, hz, d_dim, np,
        )
        alpha_tissue_in_cell = np.clip(alpha_outer - alpha_cav, 0.0, 1.0)
        # Tissue fraction within the active outer-ellipsoid part of each cell
        tissue_frac_active = np.where(alpha_outer > 1e-12, np.clip(alpha_tissue_in_cell / np.maximum(alpha_outer, 1e-12), 0.0, 1.0), 0.0)
        d_rel = tissue_frac_active * 1.0 + (1.0 - tissue_frac_active) * cavity_d_ratio
        rxn_scale = np.where(mask, tissue_frac_active, 0.0)
        vol_geom_tissue = alpha_tissue_in_cell * cell_vol
        cavity_vol = float(np.sum(alpha_cav) * cell_vol)
    elif cavity_phi_fn is not None and cavity_mode == "impermeable":
        # Mode (b): cavity excluded from active tissue mask (impermeable zero-flux wall)
        phi_outer = phi
        phi_cav = cavity_phi_fn(X, Y, Z)
        # Active tissue satisfies phi_outer < 0 AND phi_cav >= 0 (outside cavity)
        phi_eff = np.maximum(phi_outer, -phi_cav)
        mask = phi_eff < 0.0
        alpha_tissue_in_cell = _subcell_fraction(
            lambda xx, yy, zz: np.maximum(phi_domain(xx, yy, zz), -cavity_phi_fn(xx, yy, zz)),
            X, Y, Z, hx, hy, hz, d_dim, np,
        )
        alpha_cav = _subcell_fraction(
            lambda xx, yy, zz: np.maximum(phi_domain(xx, yy, zz), cavity_phi_fn(xx, yy, zz)),
            X, Y, Z, hx, hy, hz, d_dim, np,
        )
        d_rel = np.ones(shape, dtype=np.float64)
        rxn_scale = np.where(mask, 1.0, 0.0)
        vol_geom_tissue = alpha_tissue_in_cell * cell_vol
        cavity_vol = float(np.sum(alpha_cav) * cell_vol)
        phi_domain_orig = phi_domain
        phi_domain = lambda xx, yy, zz: np.maximum(phi_domain_orig(xx, yy, zz), -cavity_phi_fn(xx, yy, zz))
        is_neumann_orig = is_neumann_ext
        # Interior cavity faces have phi_cav < 0 at ray endpoint (inside outer domain)
        is_neumann_ext = lambda xx, yy, zz: (
            (cavity_phi_fn(xx, yy, zz) <= 1e-12)
            | (False if is_neumann_orig is None else is_neumann_orig(xx, yy, zz))
        )
        # Keep V_i = V_i^SW on curved Neumann walls so cell volume and interior face apertures stay consistent
    else:
        d_rel = np.ones(shape, dtype=np.float64) if d_rel_cell_fn is None else np.asarray(d_rel_cell_fn(X, Y, Z), dtype=np.float64)
        rxn_scale = np.where(mask, 1.0, 0.0) if rxn_scale_fn is None else np.where(mask, np.asarray(rxn_scale_fn(X, Y, Z), dtype=np.float64), 0.0)
        alpha_geom = _subcell_fraction(phi_domain, X, Y, Z, hx, hy, hz, d_dim, np)
        vol_geom_tissue = alpha_geom * cell_vol
        cavity_vol = 0.0

    # Directional face areas and spacings
    face_specs = [
        # (axis, shift, step_vec, area, h_axis, is_active_dim)
        (0, +1, (-hx, 0.0, 0.0), hy * hz, hx, d_dim >= 1),  # xm: neighbor at i-1 -> roll(+1)
        (0, -1, (+hx, 0.0, 0.0), hy * hz, hx, d_dim >= 1),  # xp: neighbor at i+1 -> roll(-1)
        (1, +1, (0.0, -hy, 0.0), hx * hz, hy, d_dim >= 2),  # ym
        (1, -1, (0.0, +hy, 0.0), hx * hz, hy, d_dim >= 2),  # yp
        (2, +1, (0.0, 0.0, -hz), hx * hy, hz, d_dim >= 3),  # zm
        (2, -1, (0.0, 0.0, +hz), hx * hy, hz, d_dim >= 3),  # zp
    ]

    g_int_list = []
    g_bc_dir_list = []
    theta_bc_list = []
    is_bc_list = []
    dc_bc_o2_list = [] if dc_bc_o2_fn is not None else None
    theta_sum_active = np.zeros(shape, dtype=np.float64)
    has_curved_neumann_cut = np.zeros(shape, dtype=bool)

    for axis, shift, (dx, dy, dz), area, h_axis, active_axis in face_specs:
        per = periodic[axis]
        nbr_mask = np.roll(mask, shift, axis=axis)
        nbr_d_rel = np.roll(d_rel, shift, axis=axis)
        out_of_box = np.zeros(shape, dtype=bool)
        if not per:
            sl = [slice(None), slice(None), slice(None)]
            sl[axis] = 0 if shift == +1 else -1
            nbr_mask[tuple(sl)] = False
            out_of_box[tuple(sl)] = True

        # Interior active-to-active face
        int_face = mask & nbr_mask
        # Harmonic average relative diffusivity across interior face (exact 1.0 when uniform)
        d_face = np.where(int_face, 2.0 * d_rel * nbr_d_rel / np.maximum(d_rel + nbr_d_rel, 1e-30), 0.0)
        g_int = np.where(int_face, d_face * (area / h_axis), 0.0)

        # Boundary face: active cell bordering inactive or out-of-box neighbor
        ext_face = mask & (~nbr_mask)
        # Box outer walls on non-periodic axes are zero-flux Neumann ONLY if phi_domain < 0 there
        # (e.g. z = 0, L_z ends of 3D helical Krogh or flat symmetry floor); otherwise ray-bisect!
        theta_dir = np.ones(shape, dtype=np.float64)
        bc_face = np.zeros(shape, dtype=bool)
        g_bc = np.zeros(shape, dtype=np.float64)
        dc_bc_o2 = np.zeros(shape, dtype=np.float64)

        if np.any(ext_face):
            idx = np.where(ext_face)
            x0, y0, z0 = X[idx], Y[idx], Z[idx]
            # Check if neighbor point itself is still inside domain (flat box wall Neumann!)
            phi_nbr = phi_domain(x0 + dx, y0 + dy, z0 + dz)
            box_wall_neumann = out_of_box[idx] & (phi_nbr < 0.0)
            cut_needed = ~box_wall_neumann
            th_vals = np.ones_like(x0)
            is_neum = np.array(box_wall_neumann, dtype=bool)
            if np.any(cut_needed):
                th_cut = _bisect_ray_phi(
                    phi_domain, x0[cut_needed], y0[cut_needed], z0[cut_needed], dx, dy, dz, np
                )
                xb = x0[cut_needed] + th_cut * dx
                yb = y0[cut_needed] + th_cut * dy
                zb = z0[cut_needed] + th_cut * dz
                if is_neumann_ext is not None:
                    neum_cut = np.asarray(is_neumann_ext(xb, yb, zb), dtype=bool)
                else:
                    neum_cut = np.zeros_like(th_cut, dtype=bool)
                th_vals[cut_needed] = np.where(neum_cut, 1.0, np.maximum(th_cut, THETA_MIN))
                is_neum[cut_needed] = neum_cut
                if np.any(neum_cut):
                    cut_indices = tuple(arr[cut_needed][neum_cut] for arr in idx)
                    has_curved_neumann_cut[cut_indices] = True

            is_dir = ~is_neum
            bc_face[idx] = is_dir
            theta_dir[idx] = np.where(is_dir, th_vals, 1.0)
            # For Dirichlet cut face, conductance is d_rel * area / (theta * h_axis)
            g_bc[idx] = np.where(is_dir, d_rel[idx] * (area / (theta_dir[idx] * h_axis)), 0.0)
            if dc_bc_o2_fn is not None and np.any(is_dir):
                dir_idx = tuple(arr[is_dir] for arr in idx)
                xb_d = X[dir_idx] + theta_dir[dir_idx] * dx
                yb_d = Y[dir_idx] + theta_dir[dir_idx] * dy
                zb_d = Z[dir_idx] + theta_dir[dir_idx] * dz
                dc_bc_o2[dir_idx] = np.asarray(dc_bc_o2_fn(xb_d, yb_d, zb_d), dtype=np.float64)

        if active_axis:
            theta_sum_active += np.where(mask, theta_dir, 0.0)

        g_int_list.append(g_int)
        g_bc_dir_list.append(g_bc)
        theta_bc_list.append(np.where(bc_face, theta_dir, 0.0))
        is_bc_list.append(bc_face)
        if dc_bc_o2_list is not None:
            dc_bc_o2_list.append(dc_bc_o2)

    # Shortley-Weller active-dimension control volume (Builder-Check Resolution #1)
    vol_sw = np.where(mask, cell_vol * (theta_sum_active / (2.0 * float(d_dim))), 0.0)
    if use_subcell_vol_on_neumann and np.any(has_curved_neumann_cut):
        # On curved Neumann-cut cells (Stage 0C-iii & Mode b blastocyst), use geometric sub-cell tissue volume
        # so staircase area jumps are suppressed while keeping SPD M-matrix and exact carbon conservation
        alpha_cur = vol_geom_tissue / cell_vol
        vol_pde = np.where(has_curved_neumann_cut, np.maximum(alpha_cur, 1e-3) * cell_vol, vol_sw)
    else:
        vol_pde = vol_sw

    return Mesh3D(
        name=name,
        shape=shape,
        spacings=(hx, hy, hz),
        periodic=periodic,
        d_dim=d_dim,
        mask=mask,
        g_int=tuple(g_int_list),
        g_bc_dir=tuple(g_bc_dir_list),
        theta_bc=tuple(theta_bc_list),
        is_bc_face=tuple(is_bc_list),
        vol_pde=vol_pde,
        vol_geom_tissue=vol_geom_tissue,
        rxn_scale=rxn_scale,
        dc_bc_o2_faces=None if dc_bc_o2_list is None else tuple(dc_bc_o2_list),
        x_1d=x1,
        y_1d=y1,
        z_1d=z1,
        k_robin_m_s=k_robin_m_s,
        cavity_volume_m3=cavity_vol,
        symmetry_mult=symmetry_mult,
    )


def scale_mesh(mesh: Mesh3D, scale_factor: float, *, k_robin_m_s: tuple[float, float, float, float] | None = None) -> Mesh3D:
    """Scale a self-similar embedded-boundary mesh by uniform factor ``s`` without re-raytracing."""
    s = float(scale_factor)
    hx, hy, hz = mesh.spacings
    return Mesh3D(
        name=mesh.name,
        shape=mesh.shape,
        spacings=(hx * s, hy * s, hz * s),
        periodic=mesh.periodic,
        d_dim=mesh.d_dim,
        mask=mesh.mask,
        g_int=tuple(g * s for g in mesh.g_int),
        g_bc_dir=tuple(g * s for g in mesh.g_bc_dir),
        theta_bc=mesh.theta_bc,
        is_bc_face=mesh.is_bc_face,
        vol_pde=mesh.vol_pde * (s ** 3),
        vol_geom_tissue=mesh.vol_geom_tissue * (s ** 3),
        rxn_scale=mesh.rxn_scale,
        dc_bc_o2_faces=mesh.dc_bc_o2_faces,
        x_1d=mesh.x_1d * s,
        y_1d=mesh.y_1d * s,
        z_1d=mesh.z_1d * s,
        k_robin_m_s=k_robin_m_s if k_robin_m_s is not None else mesh.k_robin_m_s,
        cavity_volume_m3=mesh.cavity_volume_m3 * (s ** 3),
        symmetry_mult=mesh.symmetry_mult,
    )


def _species_bc_conductances(mesh: Mesh3D, diff_s: float, species_idx: int, np: Any) -> tuple[Any, ...]:
    """Compute physical boundary conductances w_{bc,s} (m^3/s) across 6 faces for species ``species_idx``."""
    if mesh.k_robin_m_s is None:
        return tuple(diff_s * g for g in mesh.g_bc_dir)
    km = mesh.k_robin_m_s[species_idx]
    if not math.isfinite(km):
        return tuple(diff_s * g for g in mesh.g_bc_dir)
    hx, hy, hz = mesh.spacings
    areas = (hy * hz, hy * hz, hx * hz, hx * hz, hx * hy, hx * hy)
    hs = (hx, hx, hy, hy, hz, hz)
    out = []
    for f_idx in range(6):
        is_bc = mesh.is_bc_face[f_idx]
        th = mesh.theta_bc[f_idx]
        # Exact harmonic series resistance: 1 / (theta * h / D_s + 1 / k_m)
        denom = (th * hs[f_idx]) / diff_s + (1.0 / km)
        w_rob = np.where(is_bc, areas[f_idx] / np.maximum(denom, 1e-300), 0.0)
        out.append(w_rob)
    return tuple(out)


# ---------------------------------------------------------------------------
# JAX float64 Kernels (Compiled Once per Unique Grid Shape + Periodic Tuple)
# ---------------------------------------------------------------------------


def _build_jax_kernels(jax: Any, jnp: Any):
    """Create cached shape-compiled JAX float64 FVM operators, PCG, BiCGSTAB, and Davenport pH."""
    kernel_cache: dict[tuple[tuple[int, int, int], tuple[bool, bool, bool]], dict[str, Any]] = {}

    @jax.jit
    def reaction_rates_and_jac(c_o2, c_glc, kin_vec):
        vmax_o2, km_o2, km_glc_ox, v_gly_aer, v_gly_pas, kp_o2, km_glc_gly = kin_vec
        o2 = jnp.maximum(0.0, c_o2)
        glc = jnp.maximum(0.0, c_glc)

        d_o2 = km_o2 + o2
        m_o2 = o2 / d_o2
        dm_o2 = km_o2 / (d_o2 * d_o2)

        d_gox = km_glc_ox + glc
        m_gox = glc / d_gox
        dm_gox = km_glc_ox / (d_gox * d_gox)

        d_ggly = km_glc_gly + glc
        m_ggly = glc / d_ggly
        dm_ggly = km_glc_gly / (d_ggly * d_ggly)

        d_p = kp_o2 + o2
        pas = v_gly_aer + v_gly_pas * (kp_o2 / d_p)
        dpas_do2 = -v_gly_pas * kp_o2 / (d_p * d_p)

        q_o2 = vmax_o2 * m_o2 * m_gox
        q_gly = pas * m_ggly
        dqo_do = vmax_o2 * dm_o2 * m_gox
        dqo_dg = vmax_o2 * m_o2 * dm_gox
        dnglc_do = (dqo_do / 6.0) + dpas_do2 * m_ggly
        dnglc_dg = (dqo_dg / 6.0) + pas * dm_ggly
        return q_o2, q_gly, dqo_do, dqo_dg, dnglc_do, dnglc_dg

    @jax.jit
    def solve_davenport_ph_vec(c_co2, delta_lac, hco3_bath, ph_bath, beta_nb, pk1_prime):
        """Vectorized safeguarded monotone Newton for Davenport buffer pH (< 1e-13 residual)."""
        ln10 = math.log(10.0)
        target = hco3_bath - delta_lac
        c_pos = jnp.maximum(c_co2, 0.0)
        # Bracket guarantees containment even under extreme acidosis (target < 0) or alkalosis
        lo_init = jnp.minimum(ph_bath - 6.0, ph_bath + (target - hco3_bath) / beta_nb - 2.0)
        hi_init = jnp.maximum(ph_bath + 6.0, ph_bath + (target / beta_nb) + 2.0)

        def f_eval(ph):
            hco3 = c_pos * jnp.power(10.0, jnp.clip(ph - pk1_prime, -30.0, 30.0))
            val = hco3 + beta_nb * (ph - ph_bath) - target
            df = hco3 * ln10 + beta_nb
            return val, df

        ph0 = jnp.clip(ph_bath, lo_init + 1e-6, hi_init - 1e-6)

        def body(_, state):
            ph, lo, hi = state
            f, df = f_eval(ph)
            lo_n = jnp.where(f < 0.0, ph, lo)
            hi_n = jnp.where(f > 0.0, ph, hi)
            cand = ph - f / df
            in_bracket = (cand > lo_n) & (cand < hi_n)
            ph_step = jnp.where(in_bracket, cand, 0.5 * (lo_n + hi_n))
            at_ulp = jnp.abs(cand - ph) <= 4.0 * 2.220446049250313e-16 * jnp.maximum(1.0, jnp.abs(ph))
            ph_n = jnp.where((jnp.abs(f) <= 1e-13) | at_ulp, ph, ph_step)
            return (ph_n, lo_n, hi_n)

        ph_final, _, _ = jax.lax.fori_loop(0, 36, body, (ph0, lo_init, hi_init))
        f_final, _ = f_eval(ph_final)
        return ph_final, jnp.abs(f_final)

    def get_shape_kernels(shape: tuple[int, int, int], periodic: tuple[bool, bool, bool]) -> dict[str, Any]:
        key = (shape, periodic)
        if key in kernel_cache:
            return kernel_cache[key]

        px, py, pz = periodic

        def _shift_nbr(u, axis: int, shift: int, is_per: bool):
            rolled = jnp.roll(u, shift, axis=axis)
            if is_per:
                return rolled
            if axis == 0:
                return rolled.at[0 if shift == +1 else -1, :, :].set(0.0)
            if axis == 1:
                return rolled.at[:, 0 if shift == +1 else -1, :].set(0.0)
            return rolled.at[:, :, 0 if shift == +1 else -1].set(0.0)

        def apply_laplacian(u, g_int, diag_ext, mask):
            """Conservative flux-difference FVM Laplacian: diag_ext * u + sum_f w_f * (u - u_nbr).

            Interior face fluxes w_f * (u_i - u_j) and w_f * (u_j - u_i) cancel bit-for-bit
            in IEEE-754 float64, eliminating constant-pedestal subtractive cancellation on
            low-Biot Robin and 50%-occluded meshes.
            """
            w_xm, w_xp, w_ym, w_yp, w_zm, w_zp = g_int
            res = (
                diag_ext * u
                + w_xm * (u - _shift_nbr(u, 0, +1, px))
                + w_xp * (u - _shift_nbr(u, 0, -1, px))
                + w_ym * (u - _shift_nbr(u, 1, +1, py))
                + w_yp * (u - _shift_nbr(u, 1, -1, py))
                + w_zm * (u - _shift_nbr(u, 2, +1, pz))
                + w_zp * (u - _shift_nbr(u, 2, -1, pz))
            )
            return jnp.where(mask, res, 0.0)

        @jax.jit
        def solve_spd_pcg(g_int, diag_ext, rhs, mask, u0, tol, max_iter):
            """Jacobi-preconditioned Conjugate Gradient with true-residual iterative refinement.

            Eliminates recursive PCG residual drift on stiff high-aspect-ratio, 50%-occluded,
            and low-Biot meshes with zero extra iterations when already below ``tol``.
            """
            diag_total = sum(g_int) + diag_ext
            inv_d = jnp.where(mask & (diag_total > 0.0), 1.0 / jnp.where(diag_total > 0.0, diag_total, 1.0), 0.0)
            rhs_norm = jnp.sqrt(jnp.sum(rhs * rhs))
            rhs_scale = jnp.maximum(rhs_norm, 1e-30)

            def _pcg_pass(u_init, b_vec, pass_tol, pass_max_iter):
                u = jnp.where(mask, u_init, 0.0)
                r = jnp.where(mask, b_vec - apply_laplacian(u, g_int, diag_ext, mask), 0.0)
                z = inv_d * r
                p = z
                rz = jnp.sum(r * z)

                def cond(state):
                    _, r_cur, _, _, _, it = state
                    rn = jnp.sqrt(jnp.sum(r_cur * r_cur))
                    return (it < pass_max_iter) & (rn > pass_tol * rhs_scale)

                def step(state):
                    u_c, r_c, p_c, rz_c, _, it = state
                    Ap = apply_laplacian(p_c, g_int, diag_ext, mask)
                    pAp = jnp.sum(p_c * Ap)
                    safe_pAp = jnp.where(pAp > 1e-300, pAp, 1.0)
                    alpha = jnp.where(pAp > 1e-300, rz_c / safe_pAp, 0.0)
                    u_n = u_c + alpha * p_c
                    r_n = r_c - alpha * Ap
                    z_n = inv_d * r_n
                    rz_n = jnp.sum(r_n * z_n)
                    safe_rz = jnp.where(jnp.abs(rz_c) > 1e-300, rz_c, 1.0)
                    beta = jnp.where(jnp.abs(rz_c) > 1e-300, rz_n / safe_rz, 0.0)
                    p_n = z_n + beta * p_c
                    return (u_n, r_n, p_n, rz_n, pAp, it + 1)

                u_f, _, _, _, _, it_f = jax.lax.while_loop(cond, step, (u, r, p, rz, 1.0, 0))
                return u_f, it_f

            u_cur, it_tot = _pcg_pass(u0, rhs, tol, max_iter)
            r_true = jnp.where(mask, rhs - apply_laplacian(u_cur, g_int, diag_ext, mask), 0.0)
            r_norm = jnp.sqrt(jnp.sum(r_true * r_true))
            zeros_like_rhs = jnp.zeros_like(rhs)
            for _ in range(2):
                du, it_ref = _pcg_pass(zeros_like_rhs, r_true, tol, jnp.minimum(max_iter, 800))
                u_cand = u_cur + du
                r_cand = jnp.where(mask, rhs - apply_laplacian(u_cand, g_int, diag_ext, mask), 0.0)
                r_cand_norm = jnp.sqrt(jnp.sum(r_cand * r_cand))
                improved = r_cand_norm < r_norm
                u_cur = jnp.where(improved, u_cand, u_cur)
                r_true = jnp.where(improved, r_cand, r_true)
                r_norm = jnp.where(improved, r_cand_norm, r_norm)
                it_tot = it_tot + it_ref
            rel_res = r_norm / rhs_scale
            return u_cur, rel_res, it_tot

        @jax.jit
        def solve_coupled_bicgstab(
            g_int_o2, diag_ext_o2,
            g_int_glc, diag_ext_glc,
            j01, j10,
            rhs0, rhs1, mask, tol, max_iter,
        ):
            """Right-preconditioned 2x2 block-Jacobi BiCGSTAB for coupled (O2, Glc) Newton step."""
            # Exact pointwise 2x2 block-Jacobi inverse
            diag_o2 = sum(g_int_o2) + diag_ext_o2
            diag_glc = sum(g_int_glc) + diag_ext_glc
            det = diag_o2 * diag_glc - j01 * j10
            safe_det = jnp.where(mask & (jnp.abs(det) > 1e-300), det, 1.0)
            p00 = jnp.where(mask, diag_glc / safe_det, 0.0)
            p01 = jnp.where(mask, -j01 / safe_det, 0.0)
            p10 = jnp.where(mask, -j10 / safe_det, 0.0)
            p11 = jnp.where(mask, diag_o2 / safe_det, 0.0)

            def apply_A(x0, x1):
                y0 = apply_laplacian(x0, g_int_o2, diag_ext_o2, mask) + jnp.where(mask, j01 * x1, 0.0)
                y1 = apply_laplacian(x1, g_int_glc, diag_ext_glc, mask) + jnp.where(mask, j10 * x0, 0.0)
                return y0, y1

            def apply_P(v0, v1):
                return p00 * v0 + p01 * v1, p10 * v0 + p11 * v1

            x0 = jnp.zeros_like(rhs0)
            x1 = jnp.zeros_like(rhs1)
            r0 = jnp.where(mask, rhs0, 0.0)
            r1 = jnp.where(mask, rhs1, 0.0)
            rh0, rh1 = r0, r1
            bnorm = jnp.sqrt(jnp.sum(r0 * r0) + jnp.sum(r1 * r1))
            bscale = jnp.maximum(bnorm, 1e-30)

            v0 = jnp.zeros_like(rhs0)
            v1 = jnp.zeros_like(rhs1)
            q0 = jnp.zeros_like(rhs0)
            q1 = jnp.zeros_like(rhs1)

            init_state = (x0, x1, r0, r1, q0, q1, v0, v1, 1.0, 1.0, 1.0, 0, False)

            def cond(st):
                _, _, rc0, rc1, _, _, _, _, _, _, _, it, broke = st
                rn = jnp.sqrt(jnp.sum(rc0 * rc0) + jnp.sum(rc1 * rc1))
                return (~broke) & (it < max_iter) & (rn > tol * bscale)

            def body(st):
                xc0, xc1, rc0, rc1, qc0, qc1, vc0, vc1, rho_old, alpha_old, omega_old, it, _ = st
                rho_new = jnp.sum(rh0 * rc0) + jnp.sum(rh1 * rc1)
                bad_rho = jnp.abs(rho_new) < 1e-300
                safe_rho_old = jnp.where(jnp.abs(rho_old) > 1e-300, rho_old, 1.0)
                safe_omega_old = jnp.where(jnp.abs(omega_old) > 1e-300, omega_old, 1.0)
                beta = jnp.where(it == 0, 0.0, (rho_new / safe_rho_old) * (alpha_old / safe_omega_old))
                qn0 = rc0 + beta * (qc0 - omega_old * vc0)
                qn1 = rc1 + beta * (qc1 - omega_old * vc1)
                y0, y1 = apply_P(qn0, qn1)
                vn0, vn1 = apply_A(y0, y1)
                rv = jnp.sum(rh0 * vn0) + jnp.sum(rh1 * vn1)
                bad_rv = jnp.abs(rv) < 1e-300
                alpha = jnp.where(bad_rv, 0.0, rho_new / jnp.where(bad_rv, 1.0, rv))
                s0 = rc0 - alpha * vn0
                s1 = rc1 - alpha * vn1
                sn = jnp.sqrt(jnp.sum(s0 * s0) + jnp.sum(s1 * s1))
                half_done = sn <= tol * bscale
                z0, z1 = apply_P(s0, s1)
                t0, t1 = apply_A(z0, z1)
                tt = jnp.sum(t0 * t0) + jnp.sum(t1 * t1)
                ts = jnp.sum(t0 * s0) + jnp.sum(t1 * s1)
                bad_tt = tt < 1e-300
                omega = jnp.where(half_done | bad_tt, 0.0, ts / jnp.where(bad_tt, 1.0, tt))
                xn0 = xc0 + alpha * y0 + omega * z0
                xn1 = xc1 + alpha * y1 + omega * z1
                rn0 = jnp.where(half_done, s0, s0 - omega * t0)
                rn1 = jnp.where(half_done, s1, s1 - omega * t1)
                broke = bad_rho | bad_rv | ((~half_done) & (jnp.abs(omega) < 1e-300))
                return (
                    jnp.where(bad_rho | bad_rv, xc0, xn0),
                    jnp.where(bad_rho | bad_rv, xc1, xn1),
                    jnp.where(bad_rho | bad_rv, rc0, rn0),
                    jnp.where(bad_rho | bad_rv, rc1, rn1),
                    qn0, qn1, vn0, vn1, rho_new, alpha, omega, it + 1, broke,
                )

            xf0, xf1, rf0, rf1, _, _, _, _, _, _, _, it_f, broke_f = jax.lax.while_loop(cond, body, init_state)
            rel_res = jnp.sqrt(jnp.sum(rf0 * rf0) + jnp.sum(rf1 * rf1)) / bscale
            return xf0, xf1, rel_res, it_f, broke_f

        @jax.jit
        def eval_coupled_res_and_jac(
            do, dg, g_int_o2, w_bc_sum_o2, g_int_glc, w_bc_sum_glc,
            vol_rxn, mask, bath_o2, bath_glc, kin_vec, b_inhom_o2,
        ):
            co = jnp.maximum(0.0, bath_o2 + do)
            cg = jnp.maximum(0.0, bath_glc + dg)
            q_o2, q_gly, dqo_do, dqo_dg, dnglc_do, dnglc_dg = reaction_rates_and_jac(co, cg, kin_vec)
            nglc = (q_o2 / 6.0) + q_gly

            ro = apply_laplacian(do, g_int_o2, w_bc_sum_o2, mask) - b_inhom_o2 + vol_rxn * q_o2
            rg = apply_laplacian(dg, g_int_glc, w_bc_sum_glc, mask) + vol_rxn * nglc
            ro = jnp.where(mask, ro, 0.0)
            rg = jnp.where(mask, rg, 0.0)

            d00_ext = w_bc_sum_o2 + vol_rxn * dqo_do
            d01 = vol_rxn * dqo_dg
            d10 = vol_rxn * dnglc_do
            d11_ext = w_bc_sum_glc + vol_rxn * dnglc_dg

            diag_base_o2 = sum(g_int_o2) + w_bc_sum_o2
            diag_base_glc = sum(g_int_glc) + w_bc_sum_glc
            scale_o2 = jnp.maximum(bath_o2, 1e-3)
            scale_glc = jnp.maximum(bath_glc, 1e-3)
            ao = jnp.maximum(jnp.abs(do), 1e-12 * scale_o2)
            ag = jnp.maximum(jnp.abs(dg), 1e-12 * scale_glc)
            fso = jnp.maximum(jnp.maximum(vol_rxn * q_o2, diag_base_o2 * ao), 1e-30)
            fsg = jnp.maximum(jnp.maximum(vol_rxn * nglc, diag_base_glc * ag), 1e-30)
            s0 = jnp.where(mask, jnp.abs(ro) / fso, 0.0)
            s1 = jnp.where(mask, jnp.abs(rg) / fsg, 0.0)
            max_scaled = jnp.maximum(jnp.max(s0), jnp.max(s1))
            l2_scaled = jnp.sqrt(jnp.sum(s0 * s0) + jnp.sum(s1 * s1))
            return ro, rg, d00_ext, d01, d10, d11_ext, max_scaled, l2_scaled

        entry = {
            "apply_laplacian": apply_laplacian,
            "solve_spd_pcg": solve_spd_pcg,
            "solve_coupled_bicgstab": solve_coupled_bicgstab,
            "eval_coupled_res_and_jac": eval_coupled_res_and_jac,
        }
        kernel_cache[key] = entry
        return entry

    return reaction_rates_and_jac, solve_davenport_ph_vec, get_shape_kernels


# ---------------------------------------------------------------------------
# Linear & Nonlinear 3D Solvers
# ---------------------------------------------------------------------------


def solve_3d_linear_scalar(
    mesh: Mesh3D,
    *,
    c_bath_mM: float,
    d_m2_s: float,
    q0_mM_s: float = 0.0,
    k1_per_s: float = 0.0,
    dc_bc_faces: tuple[Any, ...] | None = None,
    jax_ctx: tuple[Any, Any, Any, Any],
    tol: float = 1e-13,
    max_iter: int = 5000,
) -> dict[str, Any]:
    """Solve 3D linear FVM ``-div(D grad c) + q0 + k1*c = 0`` in excess perturbation form."""
    _, jnp, np, (_, _, get_shape_kernels) = jax_ctx
    kernels = get_shape_kernels(mesh.shape, mesh.periodic)

    g_int_s = tuple(jnp.asarray(d_m2_s * g, dtype=jnp.float64) for g in mesh.g_int)
    w_bc_np = _species_bc_conductances(mesh, d_m2_s, 0, np)
    w_bc_s = tuple(jnp.asarray(w, dtype=jnp.float64) for w in w_bc_np)
    mask = jnp.asarray(mesh.mask)
    vol = jnp.asarray(mesh.vol_pde, dtype=jnp.float64)

    diag_ext = sum(w_bc_s) + vol * k1_per_s
    b_inhom = jnp.zeros(mesh.shape, dtype=jnp.float64)
    if dc_bc_faces is not None:
        for f_idx in range(6):
            b_inhom = b_inhom + w_bc_s[f_idx] * jnp.asarray(dc_bc_faces[f_idx], dtype=jnp.float64)

    rhs = jnp.where(mask, b_inhom - vol * (q0_mM_s + k1_per_s * c_bath_mM), 0.0)
    dc, rel_res, iters = kernels["solve_spd_pcg"](
        g_int_s, diag_ext, rhs, mask, jnp.zeros(mesh.shape, dtype=jnp.float64), tol, max_iter
    )
    c_field = np.asarray(c_bath_mM + dc)
    # Boundary uptake flux = sum_{bc} w_bc * (dc_bc - dc)
    phi_in = 0.0
    dc_np = np.asarray(dc)
    for f_idx in range(6):
        dc_bc_f = 0.0 if dc_bc_faces is None else dc_bc_faces[f_idx]
        phi_in += float(np.sum(w_bc_np[f_idx] * (dc_bc_f - dc_np)))
    return {
        "c_mM": c_field,
        "dc_mM": dc_np,
        "phi_in_mol_per_s": phi_in,
        "rel_res": float(rel_res),
        "iters": int(iters),
    }


def solve_3d_coupled_steady_state(
    mesh: Mesh3D,
    *,
    bath: dict[str, Any],
    kinetics: dict[str, float],
    jax_ctx: tuple[Any, Any, Any, Any],
    tol_nl: float = 1e-13,
    tol_lin_species: float = 1e-14,
    max_nl_iter: int = 80,
    init_dc: tuple[Any, Any] | None = None,
    compute_both_beta_buf: bool = True,
) -> dict[str, Any]:
    """Solve coupled 4-species 3D steady-state reaction-diffusion + Davenport pH with exact carbon conservation."""
    jax, jnp, np, (reaction_rates_and_jac, solve_davenport_ph_vec, get_shape_kernels) = jax_ctx
    kernels = get_shape_kernels(mesh.shape, mesh.periodic)

    d_o2 = DEFAULT_D_O2_M2_S
    d_glc = DEFAULT_D_GLC_M2_S
    d_lac = DEFAULT_D_LAC_M2_S
    d_co2 = DEFAULT_D_CO2_M2_S

    g_int_o2 = tuple(jnp.asarray(d_o2 * g, dtype=jnp.float64) for g in mesh.g_int)
    g_int_glc = tuple(jnp.asarray(d_glc * g, dtype=jnp.float64) for g in mesh.g_int)
    g_int_lac = tuple(jnp.asarray(d_lac * g, dtype=jnp.float64) for g in mesh.g_int)
    g_int_co2 = tuple(jnp.asarray(d_co2 * g, dtype=jnp.float64) for g in mesh.g_int)

    w_bc_o2_np = _species_bc_conductances(mesh, d_o2, 0, np)
    w_bc_glc_np = _species_bc_conductances(mesh, d_glc, 1, np)
    w_bc_lac_np = _species_bc_conductances(mesh, d_lac, 2, np)
    w_bc_co2_np = _species_bc_conductances(mesh, d_co2, 3, np)

    w_bc_o2 = tuple(jnp.asarray(w, dtype=jnp.float64) for w in w_bc_o2_np)
    w_bc_glc = tuple(jnp.asarray(w, dtype=jnp.float64) for w in w_bc_glc_np)
    w_bc_lac = tuple(jnp.asarray(w, dtype=jnp.float64) for w in w_bc_lac_np)
    w_bc_co2 = tuple(jnp.asarray(w, dtype=jnp.float64) for w in w_bc_co2_np)

    w_bc_sum_o2 = sum(w_bc_o2)
    w_bc_sum_glc = sum(w_bc_glc)
    w_bc_sum_lac = sum(w_bc_lac)
    w_bc_sum_co2 = sum(w_bc_co2)

    b_inhom_o2 = jnp.zeros(mesh.shape, dtype=jnp.float64)
    if mesh.dc_bc_o2_faces is not None:
        for f_idx in range(6):
            b_inhom_o2 = b_inhom_o2 + w_bc_o2[f_idx] * jnp.asarray(mesh.dc_bc_o2_faces[f_idx], dtype=jnp.float64)

    mask = jnp.asarray(mesh.mask)
    vol_pde = jnp.asarray(mesh.vol_pde, dtype=jnp.float64)
    vol_rxn = jnp.asarray(mesh.vol_pde * mesh.rxn_scale, dtype=jnp.float64)

    bath_o2 = float(bath["c_o2_mM"])
    bath_glc = float(bath["c_glc_mM"])
    bath_lac = float(bath["c_lac_mM"])
    bath_co2 = float(bath["c_co2_mM"])
    hco3_bath = float(bath["hco3_bath_mM"])
    ph_bath = float(bath["ph_bath"])
    beta_nb = float(bath["beta_nb_mM_per_pH"])
    pk1_prime = float(bath["pk1_prime"])

    kin_vec = jnp.array([
        float(kinetics["vmax_o2_mM_s"]),
        float(kinetics["km_o2_mM"]),
        float(kinetics["km_glc_ox_mM"]),
        float(kinetics["v_gly_aerobic_mM_s"]),
        float(kinetics["v_gly_pasteur_mM_s"]),
        float(kinetics["kp_o2_mM"]),
        float(kinetics["km_glc_gly_mM"]),
    ], dtype=jnp.float64)
    rq_ox = float(kinetics["rq_ox"])

    if init_dc is not None:
        do = jnp.where(mask, jnp.asarray(init_dc[0], dtype=jnp.float64), 0.0)
        dg = jnp.where(mask, jnp.asarray(init_dc[1], dtype=jnp.float64), 0.0)
    else:
        do = jnp.zeros(mesh.shape, dtype=jnp.float64)
        dg = jnp.zeros(mesh.shape, dtype=jnp.float64)

    # Reaction-timescale PTC initialization (matches reaction_diffusion.py)
    tau_o2 = (bath_o2 + float(kinetics["km_o2_mM"])) / max(float(kinetics["vmax_o2_mM_s"]), 1e-30)
    max_glc_r = (
        float(kinetics["vmax_o2_mM_s"]) / 6.0
        + float(kinetics["v_gly_aerobic_mM_s"])
        + float(kinetics["v_gly_pasteur_mM_s"])
    )
    tau_glc = (bath_glc + float(kinetics["km_glc_gly_mM"])) / max(max_glc_r, 1e-30)
    dom_len = max(mesh.spacings[0] * mesh.shape[0], mesh.spacings[1] * mesh.shape[1])
    tau_diff = (dom_len * dom_len) / max(d_o2, d_glc)
    dtau = max(1e-6, 0.5 * min(tau_o2, tau_glc, tau_diff))

    ro, rg, d00, d01, d10, d11, res_j, l2_j = kernels["eval_coupled_res_and_jac"](
        do, dg, g_int_o2, w_bc_sum_o2, g_int_glc, w_bc_sum_glc,
        vol_rxn, mask, bath_o2, bath_glc, kin_vec, b_inhom_o2,
    )
    res_norm = float(res_j)
    res_l2 = float(l2_j)
    init_res = max(res_norm, 1e-12)
    newton_mode = (init_dc is not None and res_norm < 5e-2) or (res_norm < 1e-2 * init_res)
    ptc_cooldown = 0
    converged = res_norm <= tol_nl
    best_res = res_norm
    best_do, best_dg = do, dg
    nl_iters = 0

    for it in range(1, max_nl_iter + 1):
        if converged:
            break
        nl_iters = it
        if ptc_cooldown > 0:
            ptc_cooldown -= 1
        elif not newton_mode and res_norm < 1e-2 * init_res:
            newton_mode = True

        if newton_mode:
            lhs00, lhs11 = d00, d11
            lin_tol = 1e-13 if res_norm < 1e-6 else 1e-11
        else:
            m_ptc = vol_pde * (1.0 / dtau)
            lhs00 = d00 + m_ptc
            lhs11 = d11 + m_ptc
            lin_tol = 1e-9

        step_o, step_g, lin_res, _, broke = kernels["solve_coupled_bicgstab"](
            g_int_o2, lhs00, g_int_glc, lhs11, d01, d10, -ro, -rg, mask, lin_tol, 4000
        )
        if bool(broke) or float(lin_res) > 0.25:
            # Safe fallback: damped PTC step with smaller dtau
            newton_mode = False
            dtau = max(1e-6, 0.25 * min(tau_o2, tau_glc, tau_diff))
            m_ptc = vol_pde * (1.0 / dtau)
            step_o, step_g, _, _, _ = kernels["solve_coupled_bicgstab"](
                g_int_o2, d00 + m_ptc, g_int_glc, d11 + m_ptc, d01, d10, -ro, -rg, mask, 1e-7, 2500
            )

        # Fraction-to-boundary positivity damping on cells meaningfully above zero;
        # tiny anoxic cells (< 1e-4 * bath) project smoothly to 0 via jnp.maximum(-bath, ...)
        gamma = 0.99 if newton_mode else 0.95
        co_cur = jnp.maximum(0.0, bath_o2 + do)
        cg_cur = jnp.maximum(0.0, bath_glc + dg)
        lim_o = jnp.where(
            mask & (step_o < 0.0) & (co_cur > 1e-4 * max(bath_o2, 1e-6)),
            -gamma * co_cur / jnp.where(step_o < 0.0, step_o, -1.0),
            1.0,
        )
        lim_g = jnp.where(
            mask & (step_g < 0.0) & (cg_cur > 1e-4 * max(bath_glc, 1e-6)),
            -gamma * cg_cur / jnp.where(step_g < 0.0, step_g, -1.0),
            1.0,
        )
        alpha = float(jnp.minimum(1.0, jnp.minimum(jnp.min(lim_o), jnp.min(lim_g))))
        alpha = max(1e-3, min(1.0, alpha))

        if newton_mode:
            accepted = False
            trial = alpha
            for _ in range(10):
                cand_do = jnp.where(mask, jnp.maximum(-bath_o2, do + trial * step_o), 0.0)
                cand_dg = jnp.where(mask, jnp.maximum(-bath_glc, dg + trial * step_g), 0.0)
                n_ro, n_rg, n_d00, n_d01, n_d10, n_d11, n_res_j, n_l2_j = kernels["eval_coupled_res_and_jac"](
                    cand_do, cand_dg, g_int_o2, w_bc_sum_o2, g_int_glc, w_bc_sum_glc,
                    vol_rxn, mask, bath_o2, bath_glc, kin_vec, b_inhom_o2,
                )
                n_res = float(n_res_j)
                n_l2 = float(n_l2_j)
                if (
                    n_res <= (1.0 - 1e-4 * trial) * res_norm
                    or n_l2 <= (1.0 - 1e-4 * trial) * res_l2
                    or n_res <= tol_nl
                ):
                    do, dg = cand_do, cand_dg
                    ro, rg, d00, d01, d10, d11 = n_ro, n_rg, n_d00, n_d01, n_d10, n_d11
                    res_norm, res_l2 = n_res, n_l2
                    if res_norm < best_res:
                        best_res, best_do, best_dg = res_norm, do, dg
                    accepted = True
                    if res_norm <= tol_nl:
                        converged = True
                    break
                trial *= 0.5
            if not accepted:
                newton_mode = False
                ptc_cooldown = 2
                dtau = max(1e-6, 0.25 * min(tau_o2, tau_glc, tau_diff))
        else:
            cand_do = jnp.where(mask, jnp.maximum(-bath_o2, do + alpha * step_o), 0.0)
            cand_dg = jnp.where(mask, jnp.maximum(-bath_glc, dg + alpha * step_g), 0.0)
            n_ro, n_rg, n_d00, n_d01, n_d10, n_d11, n_res_j, n_l2_j = kernels["eval_coupled_res_and_jac"](
                cand_do, cand_dg, g_int_o2, w_bc_sum_o2, g_int_glc, w_bc_sum_glc,
                vol_rxn, mask, bath_o2, bath_glc, kin_vec, b_inhom_o2,
            )
            prev_res = res_norm
            do, dg = cand_do, cand_dg
            ro, rg, d00, d01, d10, d11 = n_ro, n_rg, n_d00, n_d01, n_d10, n_d11
            res_norm, res_l2 = float(n_res_j), float(n_l2_j)
            if res_norm < best_res:
                best_res, best_do, best_dg = res_norm, do, dg
            if res_norm <= tol_nl:
                converged = True
            elif alpha < 0.25 or res_norm > 1.05 * prev_res:
                dtau = max(1e-6, 0.5 * dtau)
            else:
                ratio = prev_res / max(res_norm, 1e-30)
                dtau = min(1e12, dtau * min(10.0, max(1.5, 2.0 * ratio)))

    if not converged:
        if best_res <= 1e-10:
            do, dg, res_norm = best_do, best_dg, best_res
        else:
            raise RuntimeError(
                f"3D coupled (O2, Glc) solver on {mesh.name!r} did not converge in {max_nl_iter} iters "
                f"(res={res_norm:.3e}, best={best_res:.3e})"
            )

    c_o2 = jnp.where(mask, jnp.maximum(0.0, bath_o2 + do), bath_o2)
    c_glc = jnp.where(mask, jnp.maximum(0.0, bath_glc + dg), bath_glc)

    # Exact reaction fields at converged (c_o2, c_glc)
    q_o2, q_gly, _, _, _, _ = reaction_rates_and_jac(c_o2, c_glc, kin_vec)
    r_glc_vol = jnp.where(mask, -vol_rxn * ((q_o2 / 6.0) + q_gly), 0.0)
    r_lac_vol = jnp.where(mask, vol_rxn * (2.0 * q_gly), 0.0)
    r_co2_b0_vol = jnp.where(mask, vol_rxn * (rq_ox * q_o2), 0.0)
    r_co2_b05_vol = jnp.where(mask, vol_rxn * (rq_ox * q_o2 + 0.5 * (2.0 * q_gly)), 0.0)

    # Warm-started SPD PCG polish on dc_glc (identical tol=1e-14 manifold as Lac & CO2)
    # eliminates O(sqrt(N_vox)) residual summation drift while preserving converged c_glc (< 1e-11 shift)
    dg_polished, _, _ = kernels["solve_spd_pcg"](
        g_int_glc, w_bc_sum_glc, r_glc_vol, mask, dg, tol_lin_species, 6000
    )
    if float(jnp.max(jnp.abs(dg_polished - dg))) < 1e-10:
        dg = dg_polished
        c_glc = jnp.where(mask, jnp.maximum(0.0, bath_glc + dg), bath_glc)

    zeros = jnp.zeros(mesh.shape, dtype=jnp.float64)
    dc_lac, lac_res, _ = kernels["solve_spd_pcg"](
        g_int_lac, w_bc_sum_lac, r_lac_vol, mask, zeros, tol_lin_species, 6000
    )
    dc_co2_b05, co2_05_res, _ = kernels["solve_spd_pcg"](
        g_int_co2, w_bc_sum_co2, r_co2_b05_vol, mask, zeros, tol_lin_species, 6000
    )
    if compute_both_beta_buf:
        dc_co2_b0, co2_0_res, _ = kernels["solve_spd_pcg"](
            g_int_co2, w_bc_sum_co2, r_co2_b0_vol, mask, zeros, tol_lin_species, 6000
        )
    else:
        dc_co2_b0, co2_0_res = dc_co2_b05, co2_05_res

    c_lac = jnp.where(mask, bath_lac + dc_lac, bath_lac)
    c_co2_b0 = jnp.where(mask, bath_co2 + dc_co2_b0, bath_co2)
    c_co2_b05 = jnp.where(mask, bath_co2 + dc_co2_b05, bath_co2)

    ph_b05, ph_res_05 = solve_davenport_ph_vec(c_co2_b05, dc_lac, hco3_bath, ph_bath, beta_nb, pk1_prime)
    if compute_both_beta_buf:
        ph_b0, ph_res_0 = solve_davenport_ph_vec(c_co2_b0, dc_lac, hco3_bath, ph_bath, beta_nb, pk1_prime)
    else:
        ph_b0, ph_res_0 = ph_b05, ph_res_05

    # Exact global boundary fluxes & carbon conservation assertion (< 1e-12 on EVERY solve)
    do_np = np.asarray(do)
    dg_np = np.asarray(dg)
    dlac_np = np.asarray(dc_lac)
    dco2_05_np = np.asarray(dc_co2_b05)
    dco2_0_np = np.asarray(dc_co2_b0)

    phi_o2_in = 0.0
    phi_glc_in = 0.0
    phi_lac_out = 0.0
    phi_co2_05_out = 0.0
    phi_co2_0_out = 0.0
    for f_idx in range(6):
        dc_bc_f = 0.0 if mesh.dc_bc_o2_faces is None else mesh.dc_bc_o2_faces[f_idx]
        phi_o2_in += float(np.sum(w_bc_o2_np[f_idx] * (dc_bc_f - do_np)))
        phi_glc_in += float(np.sum(w_bc_glc_np[f_idx] * (-dg_np)))
        phi_lac_out += float(np.sum(w_bc_lac_np[f_idx] * dlac_np))
        phi_co2_05_out += float(np.sum(w_bc_co2_np[f_idx] * dco2_05_np))
        phi_co2_0_out += float(np.sum(w_bc_co2_np[f_idx] * dco2_0_np))

    def _c_rel(glc_in: float, lac_out: float, co2_out: float, beta_buf: float) -> float:
        lhs = 6.0 * glc_in
        rhs = 3.0 * lac_out + (co2_out - beta_buf * lac_out) / rq_ox
        return abs(lhs - rhs) / max(abs(lhs), abs(rhs), 1e-30)

    c_rel_05 = _c_rel(phi_glc_in, phi_lac_out, phi_co2_05_out, 0.5)
    c_rel_0 = _c_rel(phi_glc_in, phi_lac_out, phi_co2_0_out, 0.0) if compute_both_beta_buf else c_rel_05
    carbon_rel = max(c_rel_05, c_rel_0)
    if carbon_rel >= CARBON_CONSERVATION_LIMIT:
        raise RuntimeError(
            f"Hard carbon conservation gate FAILED on {mesh.name!r}: "
            f"carbon_rel={carbon_rel:.3e} >= {CARBON_CONSERVATION_LIMIT:.1e} "
            f"(nl_res={res_norm:.3e}, lac_res={float(lac_res):.3e}, co2_res={float(co2_05_res):.3e})"
        )

    # Diagnostics over cellular tissue volume only (Builder-Check Resolution #5)
    c_o2_np = np.asarray(c_o2)
    c_glc_np = np.asarray(c_glc)
    c_lac_np = np.asarray(c_lac)
    c_co2_0_np = np.asarray(c_co2_b0)
    c_co2_05_np = np.asarray(c_co2_b05)
    ph_0_np = np.asarray(ph_b0)
    ph_05_np = np.asarray(ph_b05)

    tissue_mask = mesh.mask & (mesh.vol_geom_tissue > 0.0) & (mesh.rxn_scale > 0.0)
    if not np.any(tissue_mask):
        tissue_mask = mesh.mask
    v_t = np.where(tissue_mask, mesh.vol_geom_tissue, 0.0)
    v_tot_tissue = float(np.sum(v_t))
    hypoxic_frac = float(np.sum(v_t[c_o2_np <= DEFAULT_O2_HYPOXIA_THRESHOLD_MM]) / max(v_tot_tissue, 1e-30))
    acidotic_b05_frac = float(np.sum(v_t[ph_05_np <= DEFAULT_PH_ACIDOSIS_THRESHOLD]) / max(v_tot_tissue, 1e-30))
    acidotic_b0_frac = float(np.sum(v_t[ph_0_np <= DEFAULT_PH_ACIDOSIS_THRESHOLD]) / max(v_tot_tissue, 1e-30))
    acidotic_normoxic_b05_frac = float(
        np.sum(v_t[(c_o2_np > DEFAULT_O2_HYPOXIA_THRESHOLD_MM) & (ph_05_np <= DEFAULT_PH_ACIDOSIS_THRESHOLD)])
        / max(v_tot_tissue, 1e-30)
    )

    sm = float(mesh.symmetry_mult)
    return {
        "min_o2_mM": float(np.min(c_o2_np[tissue_mask])),
        "min_glc_mM": float(np.min(c_glc_np[tissue_mask])),
        "max_lac_mM": float(np.max(c_lac_np[tissue_mask])),
        "max_co2_beta0_mM": float(np.max(c_co2_0_np[tissue_mask])),
        "max_co2_beta05_mM": float(np.max(c_co2_05_np[tissue_mask])),
        "min_ph_beta0": float(np.min(ph_0_np[tissue_mask])),
        "min_ph_beta05": float(np.min(ph_05_np[tissue_mask])),
        "hypoxic_volume_fraction": hypoxic_frac,
        "acidotic_volume_fraction_beta0": acidotic_b0_frac,
        "acidotic_volume_fraction_beta05": acidotic_b05_frac,
        "acidotic_yet_normoxic_volume_fraction_beta05": acidotic_normoxic_b05_frac,
        "tissue_volume_m3": v_tot_tissue * sm,
        "cavity_volume_fraction_of_total": (
            mesh.cavity_volume_m3 / max(v_tot_tissue + mesh.cavity_volume_m3, 1e-30)
            if mesh.cavity_volume_m3 > 0.0 else 0.0
        ),
        "carbon_conservation_rel_residual": carbon_rel,
        "nl_iterations": nl_iters,
        "nl_scaled_residual": res_norm,
        "max_davenport_ph_residual": float(max(float(jnp.max(jnp.where(mask, ph_res_05, 0.0))), float(jnp.max(jnp.where(mask, ph_res_0, 0.0))))),
        "total_surface_fluxes_beta05": {
            "o2_in": phi_o2_in * sm,
            "glc_in": phi_glc_in * sm,
            "lac_out": phi_lac_out * sm,
            "co2_out": phi_co2_05_out * sm,
        },
        "_dc_pair": (do_np, dg_np),
    }


def bisect_3d_critical_scale(
    unit_mesh: Mesh3D,
    *,
    bath: dict[str, Any],
    kinetics: dict[str, float],
    jax_ctx: tuple[Any, Any, Any, Any],
    thresholds: tuple[str, ...] = ("o2", "lac", "ph_beta0", "ph_beta05"),
    r_min_um: float = 30.0,
    r_max_um: float = 2500.0,
    tol_rel: float = 2.0e-3,
    r_guesses_um: dict[str, float | None] | None = None,
    robin_bi: float | None = None,
    robin_r_ref_m: float = 300e-6,
    carbon_tracker: list[float] | None = None,
) -> dict[str, float | None]:
    """Simultaneously bisect critical minor scale (um) for requested thresholds on a self-similar 3D mesh."""
    k_rob: tuple[float, float, float, float] | None = None
    if robin_bi is not None and math.isfinite(robin_bi):
        k_rob = (
            robin_bi * DEFAULT_D_O2_M2_S / robin_r_ref_m,
            robin_bi * DEFAULT_D_GLC_M2_S / robin_r_ref_m,
            robin_bi * DEFAULT_D_LAC_M2_S / robin_r_ref_m,
            robin_bi * DEFAULT_D_CO2_M2_S / robin_r_ref_m,
        )

    cache_g: dict[float, dict[str, float]] = {}
    cache_dc: dict[float, tuple[Any, Any]] = {}
    need_b0 = "ph_beta0" in thresholds

    def _eval(r_um: float) -> dict[str, float]:
        if r_um in cache_g:
            return cache_g[r_um]
        init_dc = None
        if cache_dc:
            nearest = min(cache_dc, key=lambda rr: abs(math.log(rr / r_um)))
            if abs(math.log(nearest / r_um)) <= 0.65:
                init_dc = cache_dc[nearest]
        m = scale_mesh(unit_mesh, r_um * 1e-6, k_robin_m_s=k_rob)
        sol = solve_3d_coupled_steady_state(
            m, bath=bath, kinetics=kinetics, jax_ctx=jax_ctx,
            init_dc=init_dc, compute_both_beta_buf=need_b0,
        )
        if carbon_tracker is not None:
            carbon_tracker.append(sol["carbon_conservation_rel_residual"])
        cache_dc[r_um] = sol["_dc_pair"]
        g = {
            "o2": math.log(DEFAULT_O2_HYPOXIA_THRESHOLD_MM) - math.log(max(sol["min_o2_mM"], 1e-18)),
            "lac": sol["max_lac_mM"] - DEFAULT_LAC_TOXICITY_THRESHOLD_MM,
            "ph_beta0": DEFAULT_PH_ACIDOSIS_THRESHOLD - sol["min_ph_beta0"],
            "ph_beta05": DEFAULT_PH_ACIDOSIS_THRESHOLD - sol["min_ph_beta05"],
        }
        cache_g[r_um] = g
        return g

    out: dict[str, float | None] = {}
    for key in thresholds:
        guess = None if r_guesses_um is None else r_guesses_um.get(key)
        if guess is None:
            # Verify upper bound before returning None
            if _eval(r_max_um)[key] < 0.0:
                out[key] = None
                continue
            guess = 0.35 * r_max_um

        g_clamped = min(max(float(guess), r_min_um * 1.05), r_max_um * 0.95)
        lo_r, lo_f, has_lo = r_min_um, -1.0, False
        hi_r, hi_f, has_hi = r_max_um, 1.0, False

        # Seed bracket from existing cache first
        for rr, gmap in sorted(cache_g.items()):
            fv = gmap[key]
            if fv < 0.0 and rr >= lo_r:
                lo_r, lo_f, has_lo = rr, fv, True
            elif fv >= 0.0 and (not has_hi or rr <= hi_r):
                hi_r, hi_f, has_hi = rr, fv, True

        if not (has_lo and has_hi and (hi_r - lo_r) <= 0.35 * hi_r):
            fv = _eval(g_clamped)[key]
            if fv < 0.0:
                lo_r, lo_f, has_lo = g_clamped, fv, True
                for mult in (1.15, 1.35, 1.75, 2.5):
                    cand = min(g_clamped * mult, r_max_um)
                    fv2 = _eval(cand)[key]
                    if fv2 >= 0.0:
                        hi_r, hi_f, has_hi = cand, fv2, True
                        break
                    lo_r, lo_f = cand, fv2
                    if cand >= r_max_um:
                        break
            else:
                hi_r, hi_f, has_hi = g_clamped, fv, True
                for mult in (0.85, 0.70, 0.50, 0.30):
                    cand = max(g_clamped * mult, r_min_um)
                    fv2 = _eval(cand)[key]
                    if fv2 < 0.0:
                        lo_r, lo_f, has_lo = cand, fv2, True
                        break
                    hi_r, hi_f = cand, fv2
                    if cand <= r_min_um:
                        break

        if not has_hi:
            v_hi = _eval(r_max_um)[key]
            if v_hi < 0.0:
                out[key] = None
                continue
            hi_r, hi_f = r_max_um, v_hi
        if not has_lo:
            v_lo = _eval(r_min_um)[key]
            if v_lo >= 0.0:
                out[key] = r_min_um
                continue
            lo_r, lo_f = r_min_um, v_lo

        # Safeguarded Illinois secant-bisection in log-scale
        last_side = 0
        for _ in range(18):
            if (hi_r - lo_r) <= tol_rel * hi_r:
                break
            if (hi_f - lo_f) > 1e-12 and abs(hi_f) < 25.0 and abs(lo_f) < 25.0:
                w = min(max(-lo_f / (hi_f - lo_f), 0.05), 0.95)
                mid_r = math.exp(math.log(lo_r) + w * (math.log(hi_r) - math.log(lo_r)))
            else:
                mid_r = 0.5 * (lo_r + hi_r)
            mid_f = _eval(mid_r)[key]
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
        out[key] = 0.5 * (lo_r + hi_r)

    return out


# ---------------------------------------------------------------------------
# Canonical Dimensionless Unit-Scale Geometry Builders (minor semi-axis b = 1)
# ---------------------------------------------------------------------------


def make_unit_sphere(
    n_minor: int,
    np: Any,
    *,
    name: str = "unit_sphere",
    symmetry: str = "octant",  # "octant" (1/8) | "xy_quadrant" (1/4) | "full" (1)
    **kwargs,
) -> Mesh3D:
    h = 2.0 / n_minor
    nh = n_minor // 2 + 2
    nf = n_minor + 4
    lim = 1.0 + 2.0 * h
    if symmetry == "octant":
        xb, yb, zb, shp, sm = (0.0, lim), (0.0, lim), (0.0, lim), (nh, nh, nh), 8
    elif symmetry == "xy_quadrant":
        xb, yb, zb, shp, sm = (0.0, lim), (0.0, lim), (-lim, lim), (nh, nh, nf), 4
    else:
        xb, yb, zb, shp, sm = (-lim, lim), (-lim, lim), (-lim, lim), (nf, nf, nf), 1
    return build_embedded_mesh(
        name=name,
        x_bounds=xb, y_bounds=yb, z_bounds=zb,
        shape=shp, periodic=(False, False, False), d_dim=3,
        phi_domain=lambda x, y, z: np.sqrt(x * x + y * y + z * z) - 1.0,
        np=np,
        symmetry_mult=sm,
        **kwargs,
    )


def make_unit_prolate(
    lam: float,
    n_minor: int,
    np: Any,
    *,
    name: str | None = None,
    symmetry: str = "octant",  # "octant" (1/8) | "yz_quadrant" (1/4, full x)
    **kwargs,
) -> Mesh3D:
    """Prolate ellipsoid x^2/lam^2 + (y^2 + z^2) <= 1 with exact isotropic spacing h = 2 / n_minor."""
    h = 2.0 / n_minor
    nh_y = n_minor // 2 + 2
    ly = nh_y * h
    nh_x = int(math.ceil(lam / h)) + 2
    lx = nh_x * h
    if symmetry == "octant":
        xb, yb, zb, shp, sm = (0.0, lx), (0.0, ly), (0.0, ly), (nh_x, nh_y, nh_y), 8
    else:
        xb, yb, zb, shp, sm = (-lx, lx), (0.0, ly), (0.0, ly), (2 * nh_x, nh_y, nh_y), 4
    return build_embedded_mesh(
        name=name or f"prolate_lam{lam:g}",
        x_bounds=xb, y_bounds=yb, z_bounds=zb,
        shape=shp, periodic=(False, False, False), d_dim=3,
        phi_domain=lambda x, y, z: np.sqrt((x / lam) ** 2 + y * y + z * z) - 1.0,
        np=np,
        symmetry_mult=sm,
        **kwargs,
    )


def make_unit_oblate(lam_obl: float, n_minor: int, np: Any, *, name: str | None = None) -> Mesh3D:
    """Oblate bilaminar disc (x^2 + y^2)/lam_obl^2 + z^2 <= 1 with isotropic spacing h = 2 / n_minor (octant)."""
    h = 2.0 / n_minor
    nh_z = n_minor // 2 + 2
    lz = nh_z * h
    nh_x = int(math.ceil(lam_obl / h)) + 2
    lx = nh_x * h
    return build_embedded_mesh(
        name=name or f"oblate_lam{lam_obl:g}",
        x_bounds=(0.0, lx), y_bounds=(0.0, lx), z_bounds=(0.0, lz),
        shape=(nh_x, nh_x, nh_z), periodic=(False, False, False), d_dim=3,
        phi_domain=lambda x, y, z: np.sqrt((x * x + y * y) / (lam_obl ** 2) + z * z) - 1.0,
        np=np,
        symmetry_mult=8,
    )


def make_unit_c_embryo(n_minor: int, np: Any, *, r_bend: float = 2.2, sweep_deg: float = 210.0) -> Mesh3D:
    """Curved C-shaped post-implantation embryo (exact y>=0, z>=0 1/4 quadrant symmetry)."""
    h = 2.0 / n_minor
    psi0 = math.radians(0.5 * sweep_deg)
    x_min_g = r_bend * math.cos(psi0) - 1.0
    x_max_g = r_bend + 1.0
    y_lim_g = r_bend + 1.0
    nh_z = n_minor // 2 + 2
    nx = int(math.ceil((x_max_g - x_min_g) / h)) + 4
    nh_y = int(math.ceil(y_lim_g / h)) + 2
    if nx % 2 == 1:
        nx += 1
    x_mid = 0.5 * (x_min_g + x_max_g)
    lx = 0.5 * nx * h
    ly = nh_y * h
    lz = nh_z * h

    def phi_c(x, y, z):
        th = np.arctan2(y, x)
        th_c = np.clip(th, -psi0, psi0)
        cx = r_bend * np.cos(th_c)
        cy = r_bend * np.sin(th_c)
        return np.sqrt((x - cx) ** 2 + (y - cy) ** 2 + z * z) - 1.0

    return build_embedded_mesh(
        name="curved_c_embryo",
        x_bounds=(x_mid - lx, x_mid + lx), y_bounds=(0.0, ly), z_bounds=(0.0, lz),
        shape=(nx, nh_y, nh_z), periodic=(False, False, False), d_dim=3,
        phi_domain=phi_c,
        np=np,
        symmetry_mult=4,
    )


def make_unit_cavitated_blastocyst(n_minor: int, cavity_mode: str, np: Any) -> Mesh3D:
    """Eccentric cavitated prolate blastocyst (lam=1.5, cavity radius=0.55, offset=+0.25 along +x; y>=0, z>=0 quadrant)."""
    return make_unit_prolate(
        1.5,
        n_minor,
        np,
        name=f"cavitated_blastocyst_{cavity_mode}",
        symmetry="yz_quadrant",
        cavity_phi_fn=lambda x, y, z: np.sqrt((x - 0.25) ** 2 + y * y + z * z) - 0.55,
        cavity_mode=cavity_mode,
        cavity_d_ratio=1.5,
    )


# ---------------------------------------------------------------------------
# Stage 0 Mandatory Numerical Parity & Convergence Gate
# ---------------------------------------------------------------------------


def assert_stage0_parity(
    parity_ref: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    *,
    smoke: bool = False,
) -> dict[str, Any]:
    """Run mandatory unconditional Stage 0 parity & O(h^2) convergence gates (aborts on failure)."""
    _, jnp, np, (reaction_rates_and_jac, solve_davenport_ph_vec, _) = jax_ctx
    t0 = time.perf_counter()

    # --- 0A: Pointwise reaction/Jacobian & Davenport pH (< 1e-13) ---
    max_rxn_err = 0.0
    presets = parity_ref["metabolic_presets"]
    for row in parity_ref["pointwise_reaction_probes"]:
        kin = presets[row["preset"]]
        kin_vec = jnp.array([
            kin["vmax_o2_mM_s"], kin["km_o2_mM"], kin["km_glc_ox_mM"],
            kin["v_gly_aerobic_mM_s"], kin["v_gly_pasteur_mM_s"], kin["kp_o2_mM"], kin["km_glc_gly_mM"],
        ], dtype=jnp.float64)
        vals = reaction_rates_and_jac(jnp.array(row["c_o2_mM"]), jnp.array(row["c_glc_mM"]), kin_vec)
        ref_vals = (row["q_o2"], row["q_gly"], row["dq_o2_do2"], row["dq_o2_dglc"], row["dnglc_do2"], row["dnglc_dglc"])
        for a, b in zip(vals, ref_vals):
            max_rxn_err = max(max_rxn_err, abs(float(a) - float(b)))

    ph_rows = parity_ref["davenport_ph_probes"]
    c_co2_arr = jnp.array([r["c_co2_mM"] for r in ph_rows], dtype=jnp.float64)
    dlac_arr = jnp.array([r["delta_lac_mM"] for r in ph_rows], dtype=jnp.float64)
    hco3_arr = jnp.array([r["hco3_bath_mM"] for r in ph_rows], dtype=jnp.float64)
    phb_arr = jnp.array([r["ph_bath"] for r in ph_rows], dtype=jnp.float64)
    ph_jax, ph_res_jax = solve_davenport_ph_vec(c_co2_arr, dlac_arr, hco3_arr, phb_arr, DEFAULT_BETA_NB_MM_PER_PH, PK1_PRIME_37C)
    max_ph_err = float(np.max(np.abs(np.asarray(ph_jax) - np.array([r["ph"] for r in ph_rows]))))
    max_ph_res = float(np.max(np.asarray(ph_res_jax)))
    if max_rxn_err >= 1e-13 or max_ph_err >= 1e-13:
        raise RuntimeError(f"Stage 0A FAILED: max_rxn_err={max_rxn_err:.3e}, max_ph_err={max_ph_err:.3e}")

    # --- 0B: Exact 0th-order slab (D_dim=1), cylinder (D_dim=2), sphere (D_dim=3) (< 1e-10) ---
    d_o2 = DEFAULT_D_O2_M2_S
    c_b0 = 0.203
    r_out = 200e-6
    q0 = 0.015
    zeroth_res: dict[str, dict[str, float]] = {}

    # 0B-slab (D_dim=1, periodic yz)
    h_s = 2.0 * r_out / 32.0
    m_slab = build_embedded_mesh(
        name="stage0_0th_slab",
        x_bounds=(-r_out - 2 * h_s, r_out + 2 * h_s), y_bounds=(0.0, 4 * h_s), z_bounds=(0.0, 4 * h_s),
        shape=(36, 4, 4), periodic=(False, True, True), d_dim=1,
        phi_domain=lambda x, y, z: np.abs(x) - r_out,
        np=np,
    )
    sol_s = solve_3d_linear_scalar(m_slab, c_bath_mM=c_b0, d_m2_s=d_o2, q0_mM_s=q0, jax_ctx=jax_ctx)
    X, _, _ = np.meshgrid(m_slab.x_1d, m_slab.y_1d, m_slab.z_1d, indexing="ij")
    ana_s = c_b0 - (q0 / (2.0 * 1.0 * d_o2)) * (r_out ** 2 - X ** 2)
    err_s = float(np.max(np.abs(sol_s["c_mM"][m_slab.mask] - ana_s[m_slab.mask])))
    zeroth_res["slab"] = {"d_dim": 1, "max_abs_error_mM": err_s}

    # 0B-cylinder (D_dim=2, periodic z)
    h_c = 2.0 * r_out / 48.0
    lim_c = r_out + 2 * h_c
    m_cyl = build_embedded_mesh(
        name="stage0_0th_cyl",
        x_bounds=(-lim_c, lim_c), y_bounds=(-lim_c, lim_c), z_bounds=(0.0, 4 * h_c),
        shape=(52, 52, 4), periodic=(False, False, True), d_dim=2,
        phi_domain=lambda x, y, z: np.sqrt(x * x + y * y) - r_out,
        np=np,
    )
    sol_c = solve_3d_linear_scalar(m_cyl, c_bath_mM=c_b0, d_m2_s=d_o2, q0_mM_s=q0, jax_ctx=jax_ctx)
    Xc, Yc, _ = np.meshgrid(m_cyl.x_1d, m_cyl.y_1d, m_cyl.z_1d, indexing="ij")
    ana_c = c_b0 - (q0 / (2.0 * 2.0 * d_o2)) * (r_out ** 2 - (Xc ** 2 + Yc ** 2))
    err_c = float(np.max(np.abs(sol_c["c_mM"][m_cyl.mask] - ana_c[m_cyl.mask])))
    zeroth_res["cylinder"] = {"d_dim": 2, "max_abs_error_mM": err_c}

    # 0B-sphere (D_dim=3, full 3D sphere verifying zero symmetry assumption)
    m_sph0 = scale_mesh(make_unit_sphere(48, np, name="stage0_0th_sph", symmetry="full"), r_out)
    sol_p = solve_3d_linear_scalar(m_sph0, c_bath_mM=c_b0, d_m2_s=d_o2, q0_mM_s=q0, jax_ctx=jax_ctx)
    Xp, Yp, Zp = np.meshgrid(m_sph0.x_1d, m_sph0.y_1d, m_sph0.z_1d, indexing="ij")
    ana_p = c_b0 - (q0 / (2.0 * 3.0 * d_o2)) * (r_out ** 2 - (Xp ** 2 + Yp ** 2 + Zp ** 2))
    err_p = float(np.max(np.abs(sol_p["c_mM"][m_sph0.mask] - ana_p[m_sph0.mask])))
    zeroth_res["sphere"] = {"d_dim": 3, "max_abs_error_mM": err_p}

    if max(err_s, err_c, err_p) >= 1e-10:
        raise RuntimeError(f"Stage 0B FAILED: slab={err_s:.3e}, cyl={err_c:.3e}, sphere={err_p:.3e}")

    # Verify exact full-3D vs 1/8-octant reflection symmetry parity (< 1e-13) on coupled nonlinear sphere
    bath_m21_sym = next(r["bath"] for r in parity_ref["regimes"] if r["regime_id"] == "mouse_aguilera_21pct_5mbar")
    sol_full32 = solve_3d_coupled_steady_state(
        scale_mesh(make_unit_sphere(32, np, name="stage0_sym_full32", symmetry="full"), 200e-6),
        bath=bath_m21_sym, kinetics=presets["nominal"], jax_ctx=jax_ctx, compute_both_beta_buf=False,
    )
    sol_oct32 = solve_3d_coupled_steady_state(
        scale_mesh(make_unit_sphere(32, np, name="stage0_sym_oct32", symmetry="octant"), 200e-6),
        bath=bath_m21_sym, kinetics=presets["nominal"], jax_ctx=jax_ctx, compute_both_beta_buf=False,
    )
    sym_diff = max(
        abs(sol_full32["min_o2_mM"] - sol_oct32["min_o2_mM"]),
        abs(sol_full32["min_ph_beta05"] - sol_oct32["min_ph_beta05"]),
        abs(sol_full32["total_surface_fluxes_beta05"]["o2_in"] - sol_oct32["total_surface_fluxes_beta05"]["o2_in"])
        / max(abs(sol_full32["total_surface_fluxes_beta05"]["o2_in"]), 1e-30),
    )
    if sym_diff >= 1e-12:
        raise RuntimeError(f"Stage 0 reflection-symmetry parity FAILED: sym_diff={sym_diff:.3e}")

    if smoke:
        # Quick smoke also runs one 32^3 nonlinear sphere check to verify BiCGSTAB + PCG + conservation
        bath_m21 = next(r["bath"] for r in parity_ref["regimes"] if r["regime_id"] == "mouse_aguilera_21pct_5mbar")
        m_sm = scale_mesh(make_unit_sphere(32, np, name="smoke_nl_32"), 200e-6)
        sol_sm = solve_3d_coupled_steady_state(m_sm, bath=bath_m21, kinetics=presets["nominal"], jax_ctx=jax_ctx)
        return {
            "smoke": True,
            "stage0a": {"max_reaction_abs_error": max_rxn_err, "max_davenport_ph_abs_error": max_ph_err, "max_davenport_ph_residual": max_ph_res},
            "stage0b_zeroth_order": zeroth_res,
        "stage0b_octant_symmetry_max_diff": sym_diff,
            "smoke_nl_32": {
                "min_o2_mM": sol_sm["min_o2_mM"],
                "min_ph_beta05": sol_sm["min_ph_beta05"],
                "carbon_conservation_rel_residual": sol_sm["carbon_conservation_rel_residual"],
            },
            "wall_time_s": time.perf_counter() - t0,
        }

    # --- 0C-i: 1st-order 3D sphere O(h^2) convergence across N in {32, 64, 96, 128} ---
    k1 = 0.5
    phi_1 = r_out * math.sqrt(k1 / d_o2)
    sinh_phi = math.sinh(phi_1)
    first_sph_rows = []
    for n_m in (32, 64, 96, 128):
        m_1 = scale_mesh(make_unit_sphere(n_m, np, name=f"stage0_1st_sph_{n_m}"), r_out)
        sol_1 = solve_3d_linear_scalar(m_1, c_bath_mM=c_b0, d_m2_s=d_o2, k1_per_s=k1, jax_ctx=jax_ctx)
        X1, Y1, Z1 = np.meshgrid(m_1.x_1d, m_1.y_1d, m_1.z_1d, indexing="ij")
        R1 = np.sqrt(X1 * X1 + Y1 * Y1 + Z1 * Z1)
        ana_1 = np.where(R1 <= 1e-15, c_b0 * phi_1 / sinh_phi, c_b0 * (r_out / np.maximum(R1, 1e-15)) * (np.sinh(phi_1 * R1 / r_out) / sinh_phi))
        err_1 = float(np.max(np.abs(sol_1["c_mM"][m_1.mask] - ana_1[m_1.mask])))
        first_sph_rows.append({"n_minor": n_m, "h_um": float(m_1.spacings[0] * 1e6), "max_abs_error_mM": err_1})

    p_1st_all = math.log(first_sph_rows[0]["max_abs_error_mM"] / first_sph_rows[-1]["max_abs_error_mM"]) / math.log(128.0 / 32.0)
    if p_1st_all < 1.8 or first_sph_rows[-1]["max_abs_error_mM"] >= 1.0e-3:
        raise RuntimeError(f"Stage 0C-i FAILED: order={p_1st_all:.3f}, err_128={first_sph_rows[-1]['max_abs_error_mM']:.3e}")

    # --- 0C-ii (exact inner-capillary Shortley-Weller) & 0C-iii (curved outer zero-flux Neumann) ---
    r_cap = 5e-6
    r_k = 60e-6
    q0_k = 0.025
    coeff_k = q0_k / (4.0 * d_o2)

    def c_ke_exact(r_arr):
        rr = np.maximum(r_arr, r_cap)
        return c_b0 - coeff_k * (2.0 * (r_k ** 2) * np.log(rr / r_cap) - (rr * rr - r_cap * r_cap))

    krogh_inner_rows = []
    krogh_neumann_rows = []
    for n_xy in (48, 96, 144, 192):
        h_k = 2.0 * r_k / n_xy
        lim_k = r_k + 2 * h_k
        n_box = n_xy + 4
        # 0C-ii: Both r=r_cap and r=r_k Dirichlet with exact analytic Krogh-Erlang value
        m_kii = build_embedded_mesh(
            name=f"stage0_krogh_dir_{n_xy}",
            x_bounds=(-lim_k, lim_k), y_bounds=(-lim_k, lim_k), z_bounds=(0.0, 4 * h_k),
            shape=(n_box, n_box, 4), periodic=(False, False, True), d_dim=2,
            phi_domain=lambda x, y, z: np.maximum(r_cap - np.sqrt(x * x + y * y), np.sqrt(x * x + y * y) - r_k),
            dc_bc_o2_fn=lambda x, y, z: c_ke_exact(np.sqrt(x * x + y * y)) - c_b0,
            np=np,
        )
        sol_kii = solve_3d_linear_scalar(
            m_kii, c_bath_mM=c_b0, d_m2_s=d_o2, q0_mM_s=q0_k, dc_bc_faces=m_kii.dc_bc_o2_faces, jax_ctx=jax_ctx
        )
        Xk, Yk, _ = np.meshgrid(m_kii.x_1d, m_kii.y_1d, m_kii.z_1d, indexing="ij")
        ana_k = c_ke_exact(np.sqrt(Xk * Xk + Yk * Yk))
        diff_kii = np.abs(sol_kii["c_mM"][m_kii.mask] - ana_k[m_kii.mask])
        err_kii = float(np.max(diff_kii))
        l2_kii = float(np.sqrt(np.mean(diff_kii ** 2)))
        krogh_inner_rows.append({"n_xy": n_xy, "h_um": float(h_k * 1e6), "max_abs_error_mM": err_kii, "l2_error_mM": l2_kii})

        # 0C-iii: Inner capillary Shortley-Weller Dirichlet, outer circle curved zero-flux Neumann (consistent V_i^SW)
        if n_xy <= 144:
            m_kiii = build_embedded_mesh(
                name=f"stage0_krogh_neum_{n_xy}",
                x_bounds=(-lim_k, lim_k), y_bounds=(-lim_k, lim_k), z_bounds=(0.0, 4 * h_k),
                shape=(n_box, n_box, 4), periodic=(False, False, True), d_dim=2,
                phi_domain=lambda x, y, z: np.maximum(r_cap - np.sqrt(x * x + y * y), np.sqrt(x * x + y * y) - r_k),
                is_neumann_ext=lambda x, y, z: np.sqrt(x * x + y * y) > 0.5 * (r_cap + r_k),
                use_subcell_vol_on_neumann=False,
                np=np,
            )
            sol_kiii = solve_3d_linear_scalar(m_kiii, c_bath_mM=c_b0, d_m2_s=d_o2, q0_mM_s=q0_k, jax_ctx=jax_ctx)
            diff_kiii = np.abs(sol_kiii["c_mM"][m_kiii.mask] - ana_k[m_kiii.mask])
            err_kiii = float(np.max(diff_kiii))
            l2_kiii = float(np.sqrt(np.mean(diff_kiii ** 2)))
            krogh_neumann_rows.append({"n_xy": n_xy, "h_um": float(h_k * 1e6), "max_abs_error_mM": err_kiii, "l2_error_mM": l2_kiii})

    p_kii_l2 = math.log(krogh_inner_rows[0]["l2_error_mM"] / krogh_inner_rows[-1]["l2_error_mM"]) / math.log(192.0 / 48.0)
    p_kii_linf = math.log(krogh_inner_rows[1]["max_abs_error_mM"] / krogh_inner_rows[-1]["max_abs_error_mM"]) / math.log(192.0 / 96.0)
    p_kiii = math.log(krogh_neumann_rows[0]["max_abs_error_mM"] / krogh_neumann_rows[-1]["max_abs_error_mM"]) / math.log(144.0 / 48.0)
    if p_kii_l2 < 1.8 or krogh_inner_rows[-1]["max_abs_error_mM"] >= 5.0e-4:
        raise RuntimeError(f"Stage 0C-ii FAILED: l2_order={p_kii_l2:.3f}, err_192={krogh_inner_rows[-1]['max_abs_error_mM']:.3e}")
    if p_kiii < 1.3 or krogh_neumann_rows[-1]["max_abs_error_mM"] >= 1.0e-4:
        raise RuntimeError(f"Stage 0C-iii FAILED: order={p_kiii:.3f}, err_144={krogh_neumann_rows[-1]['max_abs_error_mM']:.3e}")

    # --- 0D: Coupled nonlinear 4-species 3D sphere vs Module 2A 1D sphere across N in {32, 64, 96, 128} ---
    bath_m21 = next(r["bath"] for r in parity_ref["regimes"] if r["regime_id"] == "mouse_aguilera_21pct_5mbar")
    kin_nom = presets["nominal"]
    nl_conv: dict[str, list[dict[str, float]]] = {}
    for r_um in (200, 300):
        ref_nl = parity_ref["stage0_nonlinear_1d_sphere"][f"r_{r_um}um"]
        rows_r = []
        for n_m in (32, 64, 96, 128):
            m_nl = scale_mesh(make_unit_sphere(n_m, np, name=f"stage0_nl_{r_um}_{n_m}"), r_um * 1e-6)
            sol_nl = solve_3d_coupled_steady_state(m_nl, bath=bath_m21, kinetics=kin_nom, jax_ctx=jax_ctx)
            rel_o2 = abs(sol_nl["min_o2_mM"] - ref_nl["min_o2_mM"]) / max(abs(ref_nl["min_o2_mM"]), 1e-6)
            rel_glc = abs(sol_nl["min_glc_mM"] - ref_nl["min_glc_mM"]) / max(abs(ref_nl["min_glc_mM"]), 1e-6)
            rel_lac = abs(sol_nl["max_lac_mM"] - ref_nl["max_lac_mM"]) / max(abs(ref_nl["max_lac_mM"]), 1e-6)
            rel_co2 = abs(sol_nl["max_co2_beta05_mM"] - ref_nl["max_co2_beta05_mM"]) / max(abs(ref_nl["max_co2_beta05_mM"]), 1e-6)
            rel_ph = abs(sol_nl["min_ph_beta05"] - ref_nl["min_ph_beta05"]) / max(abs(ref_nl["min_ph_beta05"]), 1e-6)
            max_rel = max(rel_o2, rel_glc, rel_lac, rel_co2, rel_ph)
            rows_r.append({
                "n_minor": n_m,
                "min_o2_mM": sol_nl["min_o2_mM"],
                "min_glc_mM": sol_nl["min_glc_mM"],
                "max_lac_mM": sol_nl["max_lac_mM"],
                "max_co2_beta05_mM": sol_nl["max_co2_beta05_mM"],
                "min_ph_beta05": sol_nl["min_ph_beta05"],
                "max_rel_diff_vs_1d": max_rel,
                "carbon_conservation_rel_residual": sol_nl["carbon_conservation_rel_residual"],
            })
        if rows_r[2]["max_rel_diff_vs_1d"] >= 0.005 or rows_r[3]["max_rel_diff_vs_1d"] >= 0.003:
            raise RuntimeError(
                f"Stage 0D nonlinear sphere FAILED at R={r_um}um: "
                f"N96={rows_r[2]['max_rel_diff_vs_1d']:.4%}, N128={rows_r[3]['max_rel_diff_vs_1d']:.4%}"
            )
        nl_conv[f"r_{r_um}um"] = rows_r

    # 0D critical radii check at N=64 (+ N=96 spot check on O2 and pH_beta05)
    ref_cr = parity_ref["critical_radii_1d"]["mouse_aguilera_21pct_5mbar"]["sphere"]
    m_sph64 = make_unit_sphere(64, np, name="stage0_cr_sph64")
    cr64 = bisect_3d_critical_scale(
        m_sph64, bath=bath_m21, kinetics=kin_nom, jax_ctx=jax_ctx,
        r_guesses_um={"o2": ref_cr["r_o2_um"], "lac": ref_cr["r_lac_um"], "ph_beta0": ref_cr["r_ph_beta0_um"], "ph_beta05": ref_cr["r_ph_beta05_um"]},
    )
    m_sph96 = make_unit_sphere(96, np, name="stage0_cr_sph96")
    cr96 = bisect_3d_critical_scale(
        m_sph96, bath=bath_m21, kinetics=kin_nom, jax_ctx=jax_ctx,
        thresholds=("o2", "ph_beta05"),
        r_guesses_um={"o2": ref_cr["r_o2_um"], "ph_beta05": ref_cr["r_ph_beta05_um"]},
    )
    cr_rel_diffs = {
        k: abs(float(cr64[k]) - float(ref_cr[f"r_{k}_um"])) / float(ref_cr[f"r_{k}_um"])
        for k in ("o2", "lac", "ph_beta0", "ph_beta05")
    }
    if max(cr_rel_diffs.values()) >= 0.01:
        raise RuntimeError(f"Stage 0D spherical critical-radius parity FAILED: {cr_rel_diffs}")

    print(
        f"[Stage 0 PASS] 0A rxn={max_rxn_err:.2e} ph={max_ph_err:.2e} | "
        f"0B slab={err_s:.2e} cyl={err_c:.2e} sph={err_p:.2e} | "
        f"0C orders: 1st={p_1st_all:.2f}, K_in_L2={p_kii_l2:.2f} (Linf={p_kii_linf:.2f}), K_neu={p_kiii:.2f} | "
        f"0D N128_r300={nl_conv['r_300um'][3]['max_rel_diff_vs_1d']:.3e} cr64_max={max(cr_rel_diffs.values()):.3e} "
        f"({time.perf_counter() - t0:.1f}s)",
        flush=True,
    )
    return {
        "passed": True,
        "wall_time_s": time.perf_counter() - t0,
        "stage0a": {
            "max_reaction_abs_error": max_rxn_err,
            "max_davenport_ph_abs_error": max_ph_err,
            "max_davenport_ph_residual": max_ph_res,
        },
        "stage0b_zeroth_order": zeroth_res,
        "stage0b_octant_symmetry_max_diff": sym_diff,
        "stage0c_first_order_sphere": {"empirical_order_32_to_128": p_1st_all, "rows": first_sph_rows},
        "stage0c_krogh_inner_dirichlet": {
            "empirical_l2_order_48_to_192": p_kii_l2,
            "empirical_linf_order_96_to_192": p_kii_linf,
            "rows": krogh_inner_rows,
        },
        "stage0c_krogh_outer_neumann": {"empirical_order_48_to_144": p_kiii, "rows": krogh_neumann_rows},
        "stage0d_nonlinear_sphere": nl_conv,
        "stage0d_critical_radii_sphere": {
            "ref_1d_um": ref_cr,
            "n64_um": cr64,
            "n96_spot_um": cr96,
            "n64_rel_diffs": cr_rel_diffs,
        },
    }


# ---------------------------------------------------------------------------
# Studies 3.1A - 3.1D
# ---------------------------------------------------------------------------


def run_study_3_1a_morphometry(
    parity_ref: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    *,
    tier_cfg: dict[str, int],
    carbon_tracker: list[float],
) -> dict[str, Any]:
    """Study 3.1A: Asymmetric 3D embryoid geometry error bounds & species-separated morphometry atlases."""
    _, _, np, _ = jax_ctx
    t0 = time.perf_counter()
    regimes = {r["regime_id"]: r["bath"] for r in parity_ref["regimes"]}
    kin_nom = parity_ref["metabolic_presets"]["nominal"]
    cr_1d = parity_ref["critical_radii_1d"]
    n_comp = tier_cfg["n_compact"]
    n_elong = tier_cfg["n_elongated"]
    n_blast = tier_cfg["n_blastocyst"]

    # 1. Prolate ellipsoids (lambda in {1.0, 1.5, 2.0, 3.0, 4.0}) on mouse & human separately
    prolate_results: dict[str, list[dict[str, Any]]] = {"mouse_aguilera_21pct_5mbar": [], "human_jauniaux_17p9mmHg_5p5mM": []}
    unit_prolates: dict[float, Mesh3D] = {}
    for lam in (1.0, 1.5, 2.0, 3.0, 4.0):
        nm = n_comp if lam <= 2.0 else n_elong
        unit_prolates[lam] = make_unit_sphere(nm, np, name="prolate_lam1") if lam == 1.0 else make_unit_prolate(lam, nm, np)

    for rid, ths in (
        ("mouse_aguilera_21pct_5mbar", ("o2", "lac", "ph_beta0", "ph_beta05")),
        ("human_jauniaux_17p9mmHg_5p5mM", ("o2", "ph_beta05")),
    ):
        bath = regimes[rid]
        r_sph = cr_1d[rid]["sphere"]
        r_cyl = cr_1d[rid]["cylinder"]
        for lam in (1.0, 1.5, 2.0, 3.0, 4.0):
            # Physics-informed guess interpolating sphere -> cylinder
            w_cyl = (lam - 1.0) / (lam + 0.5)
            guesses = {}
            for k in ths:
                rs = r_sph[f"r_{k}_um"]
                rc = r_cyl[f"r_{k}_um"]
                guesses[k] = None if (rs is None or rc is None) else (1.0 - w_cyl) * rs + w_cyl * rc
            b_crit = bisect_3d_critical_scale(
                unit_prolates[lam], bath=bath, kinetics=kin_nom, jax_ctx=jax_ctx,
                thresholds=ths, r_guesses_um=guesses, carbon_tracker=carbon_tracker,
            )
            ratios_vs_sph = {
                k: (None if (b_crit[k] is None or r_sph[f"r_{k}_um"] is None) else b_crit[k] / r_sph[f"r_{k}_um"])
                for k in ths
            }
            r_vol_eq = {
                k: (None if b_crit[k] is None else (lam ** (1.0 / 3.0)) * b_crit[k])
                for k in ths
            }
            prolate_results[rid].append({
                "aspect_ratio_lambda": lam,
                "n_minor": n_comp if lam <= 2.0 else n_elong,
                "b_crit_um": b_crit,
                "ratio_vs_1d_sphere": ratios_vs_sph,
                "equal_volume_sphere_r_um": r_vol_eq,
                "ref_1d_sphere_um": {k: r_sph[f"r_{k}_um"] for k in ths},
                "ref_1d_cylinder_um": {k: r_cyl[f"r_{k}_um"] for k in ths},
            })

    # Grid-refinement spot check on prolate lambda=3.0 (mouse) at 1.33x N_minor
    n_ref_el = max(n_elong + 12, 48)
    m_p3_ref = make_unit_prolate(3.0, n_ref_el, np, name="prolate_lam3_refined")
    b_p3_ref = bisect_3d_critical_scale(
        m_p3_ref, bath=regimes["mouse_aguilera_21pct_5mbar"], kinetics=kin_nom, jax_ctx=jax_ctx,
        thresholds=("o2", "ph_beta05"),
        r_guesses_um={"o2": prolate_results["mouse_aguilera_21pct_5mbar"][3]["b_crit_um"]["o2"], "ph_beta05": prolate_results["mouse_aguilera_21pct_5mbar"][3]["b_crit_um"]["ph_beta05"]},
        carbon_tracker=carbon_tracker,
    )

    # 2. Oblate bilaminar discs (lambda_obl in {1.0, 2.0, 4.0}) on human CS5-CS6 track
    print(f"  [3.1A] prolate + refined done ({time.perf_counter() - t0:.1f}s)", flush=True)
    oblate_results: list[dict[str, Any]] = []
    bath_h = regimes["human_jauniaux_17p9mmHg_5p5mM"]
    r_sph_h = cr_1d["human_jauniaux_17p9mmHg_5p5mM"]["sphere"]
    r_slab_h = cr_1d["human_jauniaux_17p9mmHg_5p5mM"]["slab"]
    for lam_o in (1.0, 2.0, 4.0):
        nm_o = n_comp if lam_o <= 2.0 else n_elong
        m_ob = unit_prolates[1.0] if lam_o == 1.0 else make_unit_oblate(lam_o, nm_o, np)
        w_sl = (lam_o - 1.0) / (lam_o + 0.5)
        g_o2 = (1.0 - w_sl) * r_sph_h["r_o2_um"] + w_sl * r_slab_h["r_o2_um"]
        g_ph = (1.0 - w_sl) * r_sph_h["r_ph_beta05_um"] + w_sl * r_slab_h["r_ph_beta05_um"]
        c_crit = bisect_3d_critical_scale(
            m_ob, bath=bath_h, kinetics=kin_nom, jax_ctx=jax_ctx,
            thresholds=("o2", "ph_beta05"), r_guesses_um={"o2": g_o2, "ph_beta05": g_ph},
            carbon_tracker=carbon_tracker,
        )
        oblate_results.append({
            "aspect_ratio_lambda_obl": lam_o,
            "n_minor": nm_o,
            "c_crit_um": c_crit,
            "ratio_vs_1d_sphere_o2": c_crit["o2"] / r_sph_h["r_o2_um"],
            "ref_1d_sphere_o2_um": r_sph_h["r_o2_um"],
            "ref_1d_slab_o2_um": r_slab_h["r_o2_um"],
            "ref_1d_sphere_ph_beta05_um": r_sph_h["r_ph_beta05_um"],
            "ref_1d_slab_ph_beta05_um": r_slab_h["r_ph_beta05_um"],
        })

    # 3. Cavitated eccentric blastocyst (Bondarenko 2023 comparator: physical 32.5 um + scaled stress test)
    bath_bond = regimes["mouse_bondarenko_20pct_0mbar"]
    m_solid_1p5 = make_unit_prolate(1.5, n_blast, np, name="solid_lam1p5_blast")
    m_cav_fluid = make_unit_cavitated_blastocyst(n_blast, "fluid", np)
    m_cav_imp = make_unit_cavitated_blastocyst(n_blast, "impermeable", np)
    m_cav_imp_48 = make_unit_cavitated_blastocyst(max(36, n_blast - 16), "impermeable", np)

    phys_bond = {}
    for label, umesh in (("solid_lam1p5", m_solid_1p5), ("mode_a_fluid_cavity", m_cav_fluid), ("mode_b_impermeable_cavity", m_cav_imp)):
        sol_b = solve_3d_coupled_steady_state(
            scale_mesh(umesh, 32.5e-6), bath=bath_bond, kinetics=kin_nom, jax_ctx=jax_ctx, compute_both_beta_buf=False
        )
        carbon_tracker.append(sol_b["carbon_conservation_rel_residual"])
        phys_bond[label] = {
            "b_um": 32.5,
            "min_o2_mM": sol_b["min_o2_mM"],
            "min_ph_beta05": sol_b["min_ph_beta05"],
            "hypoxic_volume_fraction": sol_b["hypoxic_volume_fraction"],
            "acidotic_volume_fraction_beta05": sol_b["acidotic_volume_fraction_beta05"],
            "cavity_volume_fraction_of_total": sol_b["cavity_volume_fraction_of_total"],
            "carbon_conservation_rel_residual": sol_b["carbon_conservation_rel_residual"],
        }

    r_bond_sph = cr_1d["mouse_bondarenko_20pct_0mbar"]["sphere"]
    stress_bond = {}
    for label, umesh in (("solid_lam1p5", m_solid_1p5), ("mode_a_fluid_cavity", m_cav_fluid), ("mode_b_impermeable_cavity", m_cav_imp)):
        bc = bisect_3d_critical_scale(
            umesh, bath=bath_bond, kinetics=kin_nom, jax_ctx=jax_ctx,
            thresholds=("o2", "ph_beta05"),
            r_guesses_um={"o2": r_bond_sph["r_o2_um"], "ph_beta05": r_bond_sph["r_ph_beta05_um"]},
            carbon_tracker=carbon_tracker,
        )
        stress_bond[label] = {
            "b_crit_um": bc,
            "cavity_volume_fraction_of_total": float(umesh.cavity_volume_m3 / max(float(np.sum(umesh.vol_geom_tissue)) + umesh.cavity_volume_m3, 1e-30)),
        }
    # Mode (b) resolution sensitivity check
    bc_imp_coarse = bisect_3d_critical_scale(
        m_cav_imp_48, bath=bath_bond, kinetics=kin_nom, jax_ctx=jax_ctx,
        thresholds=("o2",), r_guesses_um={"o2": stress_bond["mode_b_impermeable_cavity"]["b_crit_um"]["o2"]},
        carbon_tracker=carbon_tracker,
    )
    bondarenko_out = {
        "species": "Mus musculus",
        "regime_id": "mouse_bondarenko_20pct_0mbar",
        "n_minor": n_blast,
        "physical_scale_32p5um": phys_bond,
        "scaled_critical_radius_stress_test": stress_bond,
        "cavity_relief_factor_o2": {
            "mode_a_fluid_vs_solid": stress_bond["mode_a_fluid_cavity"]["b_crit_um"]["o2"] / stress_bond["solid_lam1p5"]["b_crit_um"]["o2"],
            "mode_b_impermeable_vs_solid": stress_bond["mode_b_impermeable_cavity"]["b_crit_um"]["o2"] / stress_bond["solid_lam1p5"]["b_crit_um"]["o2"],
        },
        "mode_b_n_minor_sensitivity_o2_rel_diff": abs(bc_imp_coarse["o2"] - stress_bond["mode_b_impermeable_cavity"]["b_crit_um"]["o2"]) / stress_bond["mode_b_impermeable_cavity"]["b_crit_um"]["o2"],
    }

    # 4. Curved C-shaped post-implantation embryo (mouse & human separately) + refinement check
    print(f"  [3.1A] oblate + cavitated blastocyst done ({time.perf_counter() - t0:.1f}s)", flush=True)
    m_c_emb = make_unit_c_embryo(n_elong, np)
    c_embryo_out: dict[str, Any] = {"n_minor": n_elong, "r_bend_over_b": 2.2, "sweep_deg": 210.0}
    for rid, ths in (
        ("mouse_aguilera_21pct_5mbar", ("o2", "lac", "ph_beta0", "ph_beta05")),
        ("human_jauniaux_17p9mmHg_5p5mM", ("o2", "ph_beta05")),
    ):
        r_cyl = cr_1d[rid]["cylinder"]
        bc_c = bisect_3d_critical_scale(
            m_c_emb, bath=regimes[rid], kinetics=kin_nom, jax_ctx=jax_ctx,
            thresholds=ths,
            r_guesses_um={k: r_cyl[f"r_{k}_um"] for k in ths},
            carbon_tracker=carbon_tracker,
        )
        c_embryo_out[rid] = {
            "b_crit_um": bc_c,
            "ratio_vs_1d_cylinder": {k: (None if bc_c[k] is None else bc_c[k] / r_cyl[f"r_{k}_um"]) for k in ths},
            "ratio_vs_prolate_lam4": {
                k: (None if bc_c[k] is None else bc_c[k] / prolate_results[rid][-1]["b_crit_um"][k])
                for k in ths
            },
        }
    m_c_ref = make_unit_c_embryo(n_ref_el, np)
    bc_c_ref = bisect_3d_critical_scale(
        m_c_ref, bath=regimes["mouse_aguilera_21pct_5mbar"], kinetics=kin_nom, jax_ctx=jax_ctx,
        thresholds=("o2", "ph_beta05"),
        r_guesses_um={"o2": c_embryo_out["mouse_aguilera_21pct_5mbar"]["b_crit_um"]["o2"], "ph_beta05": c_embryo_out["mouse_aguilera_21pct_5mbar"]["b_crit_um"]["ph_beta05"]},
        carbon_tracker=carbon_tracker,
    )

    # 5. Species-separated morphometry volume-fraction atlases
    ag_rows = []
    for grp in parity_ref["morphometry"]["aguilera_2021"]["groups"]:
        glabel = grp["group_label"]
        if "E8.5" in glabel or "+Day 1" in glabel:
            ref_rid = "mouse_aguilera_5pct_5mbar"
        elif "E9.5" in glabel or "+Day 2" in glabel:
            ref_rid = "mouse_aguilera_13pct_5mbar"
        else:
            ref_rid = "mouse_aguilera_21pct_5mbar"
        bath_g = regimes[ref_rid]
        l_mean = float(grp["length_mean_um"])
        row_g: dict[str, Any] = {
            "group_label": glabel,
            "n_cells": int(grp["n_cells"]),
            "length_mean_um": l_mean,
            "reference_regime_id": ref_rid,
        }
        for lam, kname in ((2.0, "prolate_lam2_k4"), (3.0, "prolate_lam3_k6")):
            b_um = l_mean / (2.0 * lam)
            sol_m = solve_3d_coupled_steady_state(
                scale_mesh(unit_prolates[lam], b_um * 1e-6),
                bath=bath_g, kinetics=kin_nom, jax_ctx=jax_ctx, compute_both_beta_buf=False,
            )
            carbon_tracker.append(sol_m["carbon_conservation_rel_residual"])
            row_g[kname] = {
                "b_um": b_um,
                "min_o2_mM": sol_m["min_o2_mM"],
                "min_ph_beta05": sol_m["min_ph_beta05"],
                "hypoxic_volume_fraction": sol_m["hypoxic_volume_fraction"],
                "acidotic_volume_fraction_beta05": sol_m["acidotic_volume_fraction_beta05"],
            }
        ag_rows.append(row_g)

    # Human CS5-CS11 atlas (CS5-CS6 oblate lam_obl=2.0; CS7-CS11 prolate lam=2.0 & 3.0)
    m_ob2 = make_unit_oblate(2.0, n_comp, np)
    human_rows = []
    for st in parity_ref["morphometry"]["human_cs5_cs14"]:
        stage = st["stage"]
        if stage in ("CS12", "CS13", "CS14"):
            continue
        gl_mid = 0.5 * (float(st["gl_min_um"]) + float(st["gl_max_um"]))
        if stage in ("CS5", "CS6"):
            # Oblate bilaminar disc of diameter GL_mid -> major radius a = GL_mid/2, half-thickness c = a / 2 = GL_mid / 4
            c_um = gl_mid / 4.0
            sol_h = solve_3d_coupled_steady_state(
                scale_mesh(m_ob2, c_um * 1e-6), bath=bath_h, kinetics=kin_nom, jax_ctx=jax_ctx, compute_both_beta_buf=False
            )
            carbon_tracker.append(sol_h["carbon_conservation_rel_residual"])
            human_rows.append({
                "stage": stage,
                "gl_mid_um": gl_mid,
                "geometry": "oblate_lam2",
                "minor_semi_axis_um": c_um,
                "min_o2_mM": sol_h["min_o2_mM"],
                "hypoxic_volume_fraction": sol_h["hypoxic_volume_fraction"],
                "min_ph_beta05": sol_h["min_ph_beta05"],
            })
        else:
            entry_h: dict[str, Any] = {"stage": stage, "gl_mid_um": gl_mid}
            for lam, kname in ((2.0, "prolate_lam2_k4"), (3.0, "prolate_lam3_k6")):
                b_um = gl_mid / (2.0 * lam)
                sol_h = solve_3d_coupled_steady_state(
                    scale_mesh(unit_prolates[lam], b_um * 1e-6), bath=bath_h, kinetics=kin_nom, jax_ctx=jax_ctx, compute_both_beta_buf=False
                )
                carbon_tracker.append(sol_h["carbon_conservation_rel_residual"])
                entry_h[kname] = {
                    "minor_semi_axis_um": b_um,
                    "min_o2_mM": sol_h["min_o2_mM"],
                    "hypoxic_volume_fraction": sol_h["hypoxic_volume_fraction"],
                    "min_ph_beta05": sol_h["min_ph_beta05"],
                }
            human_rows.append(entry_h)

    print(f"[Study 3.1A DONE] ({time.perf_counter() - t0:.1f}s)", flush=True)
    return {
        "wall_time_s": time.perf_counter() - t0,
        "prolate_ellipsoids": prolate_results,
        "oblate_bilaminar_discs_human": oblate_results,
        "cavitated_blastocyst_bondarenko": bondarenko_out,
        "curved_c_embryo": c_embryo_out,
        "elongated_grid_refinement_checks": {
            "n_minor_refined": n_ref_el,
            "prolate_lam3_mouse": {
                "refined_um": b_p3_ref,
                "rel_diff_o2": abs(b_p3_ref["o2"] - prolate_results["mouse_aguilera_21pct_5mbar"][3]["b_crit_um"]["o2"]) / b_p3_ref["o2"],
                "rel_diff_ph_beta05": abs(b_p3_ref["ph_beta05"] - prolate_results["mouse_aguilera_21pct_5mbar"][3]["b_crit_um"]["ph_beta05"]) / b_p3_ref["ph_beta05"],
            },
            "curved_c_mouse": {
                "refined_um": bc_c_ref,
                "rel_diff_o2": abs(bc_c_ref["o2"] - c_embryo_out["mouse_aguilera_21pct_5mbar"]["b_crit_um"]["o2"]) / bc_c_ref["o2"],
                "rel_diff_ph_beta05": abs(bc_c_ref["ph_beta05"] - c_embryo_out["mouse_aguilera_21pct_5mbar"]["b_crit_um"]["ph_beta05"]) / bc_c_ref["ph_beta05"],
            },
        },
        "mouse_aguilera_2021_3d_atlas": ag_rows,
        "human_cs5_cs11_3d_atlas": human_rows,
    }


def run_study_3_1b_pressure_hyperoxia(
    parity_ref: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    *,
    tier_cfg: dict[str, int],
    carbon_tracker: list[float],
) -> dict[str, Any]:
    """Study 3.1B: 3D 5 mbar drum vs counterfactual 6.5 psi acidosis & Lokshtanov 2026 hyperoxia crossover."""
    _, _, np, _ = jax_ctx
    t0 = time.perf_counter()
    regimes_meta = {r["regime_id"]: r for r in parity_ref["regimes"]}
    kin_nom = parity_ref["metabolic_presets"]["nominal"]
    cr_1d = parity_ref["critical_radii_1d"]

    m_sph = make_unit_sphere(tier_cfg["n_compact"], np, name="s31b_sphere")
    m_p3 = make_unit_prolate(3.0, tier_cfg["n_elongated"], np, name="s31b_prolate3")
    m_ce = make_unit_c_embryo(tier_cfg["n_elongated"], np)
    geoms = (("sphere_lam1", m_sph), ("prolate_lam3", m_p3), ("curved_c_embryo", m_ce))

    target_rids = (
        "mouse_aguilera_21pct_5mbar",
        "mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2",
        "mouse_counterfactual_hyperbaric_21pct_6p5psi_scaled_co2",
        "mouse_lokshtanov_preprint_40pct_22mM_5mbar",
        "mouse_lokshtanov_preprint_80pct_33mM_5mbar",
        "mouse_lokshtanov_preprint_95pct_44mM_5mbar",
    )

    rows = []
    for rid in target_rids:
        rm = regimes_meta[rid]
        bath = rm["bath"]
        r_sph_1d = cr_1d[rid]["sphere"]
        r_cyl_1d = cr_1d[rid]["cylinder"]
        by_geom: dict[str, Any] = {}
        for gname, umesh in geoms:
            ref_g = r_sph_1d if gname == "sphere_lam1" else r_cyl_1d
            bc = bisect_3d_critical_scale(
                umesh, bath=bath, kinetics=kin_nom, jax_ctx=jax_ctx,
                thresholds=("o2", "lac", "ph_beta0", "ph_beta05"),
                r_guesses_um={k: ref_g[f"r_{k}_um"] for k in ("o2", "lac", "ph_beta0", "ph_beta05")},
                carbon_tracker=carbon_tracker,
            )
            fixed_b = {}
            for b_um in (450, 600):
                sol_f = solve_3d_coupled_steady_state(
                    scale_mesh(umesh, b_um * 1e-6), bath=bath, kinetics=kin_nom, jax_ctx=jax_ctx, compute_both_beta_buf=False
                )
                carbon_tracker.append(sol_f["carbon_conservation_rel_residual"])
                fixed_b[f"b_{b_um}um"] = {
                    "min_o2_mM": sol_f["min_o2_mM"],
                    "min_ph_beta05": sol_f["min_ph_beta05"],
                    "hypoxic_volume_fraction": sol_f["hypoxic_volume_fraction"],
                    "acidotic_volume_fraction_beta05": sol_f["acidotic_volume_fraction_beta05"],
                    "acidotic_yet_normoxic_volume_fraction_beta05": sol_f["acidotic_yet_normoxic_volume_fraction_beta05"],
                }
            by_geom[gname] = {
                "b_crit_um": bc,
                "hyperoxia_acidosis_crossover_beta05": bool(
                    bc["o2"] is not None and bc["ph_beta05"] is not None and bc["ph_beta05"] < bc["o2"]
                ),
                "fixed_radius_volumes": fixed_b,
            }
        rows.append({
            "regime_id": rid,
            "species_scope": rm["species_scope"],
            "source_tier": rm["source_tier"],
            "po2_bath_mmHg": bath["po2_mmHg"],
            "ph_bath": bath["ph_bath"],
            "gauge_pressure_mbar": bath["gauge_pressure_mbar"],
            "geometries": by_geom,
        })
        print(f"  [3.1B] regime {rid} done ({time.perf_counter() - t0:.1f}s)", flush=True)

    print(f"[Study 3.1B DONE] ({time.perf_counter() - t0:.1f}s)", flush=True)
    return {
        "wall_time_s": time.perf_counter() - t0,
        "species": "Mus musculus",
        "regimes": rows,
    }


def run_study_3_1c_heterogeneity_occlusion(
    parity_ref: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    *,
    tier_cfg: dict[str, int],
    carbon_tracker: list[float],
) -> dict[str, Any]:
    """Study 3.1C: Volume-matched core-vs-shell OCR & full-sphere bottom-cap occlusion x Robin Biot."""
    _, _, np, _ = jax_ctx
    t0 = time.perf_counter()
    regimes = {r["regime_id"]: r["bath"] for r in parity_ref["regimes"]}
    kin_nom = parity_ref["metabolic_presets"]["nominal"]
    cr_1d = parity_ref["critical_radii_1d"]
    n_c = tier_cfg["n_compact"]

    # 1. Volume-matched core-vs-shell metabolic heterogeneity (exact mean OCR = 1.0x nominal)
    # Inner sphere r <= 0.5 R has volume fraction 1/8; outer shell has 7/8
    # core_hot: 2.0 inner, 6/7 outer => (1/8)*2 + (7/8)*(6/7) = 1.0
    # shell_hot: 0.5 inner, 15/14 outer => (1/8)*0.5 + (7/8)*(15/14) = 1.0
    m_unif = make_unit_sphere(n_c, np, name="s31c_uniform")
    m_core = make_unit_sphere(
        n_c, np, name="s31c_core_hot",
        rxn_scale_fn=lambda x, y, z: np.where(x * x + y * y + z * z <= 0.25, 2.0, 6.0 / 7.0),
    )
    m_shell = make_unit_sphere(
        n_c, np, name="s31c_shell_hot",
        rxn_scale_fn=lambda x, y, z: np.where(x * x + y * y + z * z <= 0.25, 0.5, 15.0 / 14.0),
    )

    het_out: dict[str, Any] = {}
    for rid in ("mouse_aguilera_21pct_5mbar", "human_jauniaux_17p9mmHg_5p5mM"):
        bath = regimes[rid]
        r_ref = cr_1d[rid]["sphere"]
        profiles = {}
        for pname, umesh in (("uniform", m_unif), ("core_hot", m_core), ("shell_hot", m_shell)):
            bc = bisect_3d_critical_scale(
                umesh, bath=bath, kinetics=kin_nom, jax_ctx=jax_ctx,
                thresholds=("o2", "ph_beta05"),
                r_guesses_um={"o2": r_ref["r_o2_um"], "ph_beta05": r_ref["r_ph_beta05_um"]},
                carbon_tracker=carbon_tracker,
            )
            sol300 = solve_3d_coupled_steady_state(
                scale_mesh(umesh, 300e-6), bath=bath, kinetics=kin_nom, jax_ctx=jax_ctx, compute_both_beta_buf=False
            )
            carbon_tracker.append(sol300["carbon_conservation_rel_residual"])
            # Exact achieved discrete mean OCR over PDE volume
            mean_ocr = float(np.sum(umesh.vol_pde * umesh.rxn_scale) / np.sum(umesh.vol_pde))
            profiles[pname] = {
                "discrete_mean_ocr_factor": mean_ocr,
                "r_crit_um": bc,
                "at_300um": {
                    "min_o2_mM": sol300["min_o2_mM"],
                    "min_ph_beta05": sol300["min_ph_beta05"],
                    "hypoxic_volume_fraction": sol300["hypoxic_volume_fraction"],
                },
            }
        het_out[rid] = profiles

    # 2. Full-sphere bottom-cap occlusion (0%, 25% z<=-0.5, 50% z<=0; xy_quadrant 1/4 symmetry) x Biot in {inf, 10, 2}
    # Plus flat-floor truncated-hemisphere symmetry sanity check (Builder-Check Resolution #4)
    m_occ_0 = make_unit_sphere(n_c, np, name="s31c_occ0", symmetry="xy_quadrant")
    m_occ_25 = make_unit_sphere(n_c, np, name="s31c_occ25", symmetry="xy_quadrant", is_neumann_ext=lambda x, y, z: z <= -0.5)
    m_occ_50 = make_unit_sphere(n_c, np, name="s31c_occ50", symmetry="xy_quadrant", is_neumann_ext=lambda x, y, z: z <= 0.0)

    # Flat-floor truncated hemisphere z >= 0 (x>=0, y>=0, z>=0 octant -> exact reflection symmetry R_crit == R_full_sphere!)
    m_hemi_flat = make_unit_sphere(n_c, np, name="s31c_hemi_flat_symmetry", symmetry="octant")

    occ_out: dict[str, Any] = {}
    for rid in ("mouse_aguilera_21pct_5mbar", "human_jauniaux_17p9mmHg_5p5mM"):
        bath = regimes[rid]
        r_ref = cr_1d[rid]["sphere"]
        grid_rows = []
        base_o2 = None
        base_ph = None
        for occ_pct, umesh in ((0, m_occ_0), (25, m_occ_25), (50, m_occ_50)):
            for bi_label, bi_val in (("inf_dirichlet", None), ("Bi_10", 10.0), ("Bi_2", 2.0)):
                bc = bisect_3d_critical_scale(
                    umesh, bath=bath, kinetics=kin_nom, jax_ctx=jax_ctx,
                    thresholds=("o2", "ph_beta05"),
                    r_guesses_um={"o2": r_ref["r_o2_um"] * (0.85 if occ_pct > 0 else 1.0), "ph_beta05": r_ref["r_ph_beta05_um"] * (0.85 if occ_pct > 0 else 1.0)},
                    robin_bi=bi_val,
                    carbon_tracker=carbon_tracker,
                )
                if occ_pct == 0 and bi_val is None:
                    base_o2 = bc["o2"]
                    base_ph = bc["ph_beta05"]
                grid_rows.append({
                    "occlusion_pct": occ_pct,
                    "biot_label": bi_label,
                    "biot_number": None if bi_val is None else bi_val,
                    "r_crit_um": bc,
                    "contraction_o2": None if (bc["o2"] is None or base_o2 is None) else bc["o2"] / base_o2,
                    "contraction_ph_beta05": None if (bc["ph_beta05"] is None or base_ph is None) else bc["ph_beta05"] / base_ph,
                })
        # Flat-floor hemisphere symmetry sanity check
        bc_hemi = bisect_3d_critical_scale(
            m_hemi_flat, bath=bath, kinetics=kin_nom, jax_ctx=jax_ctx,
            thresholds=("o2", "ph_beta05"),
            r_guesses_um={"o2": base_o2, "ph_beta05": base_ph},
            carbon_tracker=carbon_tracker,
        )
        occ_out[rid] = {
            "matrix": grid_rows,
            "flat_floor_hemisphere_symmetry_check": {
                "r_crit_hemi_um": bc_hemi,
                "ratio_vs_full_sphere_o2": bc_hemi["o2"] / base_o2,
                "ratio_vs_full_sphere_ph_beta05": bc_hemi["ph_beta05"] / base_ph,
            },
        }

    print(f"[Study 3.1C DONE] ({time.perf_counter() - t0:.1f}s)", flush=True)
    return {
        "wall_time_s": time.perf_counter() - t0,
        "core_vs_shell_heterogeneity": het_out,
        "bottom_cap_occlusion_and_biot": occ_out,
    }


def _wrap_periodic(delta, length: float, np: Any):
    return delta - length * np.round(delta / length)


def run_study_3_1d_krogh_arrays(
    parity_ref: dict[str, Any],
    jax_ctx: tuple[Any, Any, Any, Any],
    *,
    tier_cfg: dict[str, int],
    carbon_tracker: list[float],
) -> dict[str, Any]:
    """Study 3.1D: Strictly species-separated 3D villous/Krogh capillary micro-geometry arrays."""
    _, _, np, _ = jax_ctx
    t0 = time.perf_counter()
    kin_nom = parity_ref["metabolic_presets"]["nominal"]
    krogh_refs = parity_ref["krogh_1d_baselines"]
    r_cap_m = 5.0e-6
    n_k2d = tier_cfg["n_krogh_2d"]
    n_hel = tier_cfg["n_helical_3d"]
    n_hel_ref = tier_cfg["n_helical_refined"]

    tracks_out: dict[str, Any] = {}
    for track_key in ("human_capillary_track", "mouse_capillary_track"):
        tref = krogh_refs[track_key]
        bath = tref["bath"]
        po2_art, po2_ven = tref["axial_po2_gradient_mmHg"]
        by_rk_out: dict[str, Any] = {}

        for rk_um in (40, 60, 80):
            rk_m = rk_um * 1e-6
            ref_1d = tref["by_r_krogh_um"][str(rk_um)]
            l_sq = math.sqrt(math.pi) * rk_m
            h_sq = l_sq / n_k2d
            d_hex = math.sqrt((2.0 * math.pi) / math.sqrt(3.0)) * rk_m
            lx_hex = d_hex
            ly_hex = math.sqrt(3.0) * d_hex
            nx_hex = n_k2d
            ny_hex = int(round(nx_hex * math.sqrt(3.0)))
            if ny_hex % 2 == 1:
                ny_hex += 1
            hz_2d = h_sq

            # 1. Periodic hexagonal lattice (2 capillaries per Lx_hex x Ly_hex)
            def phi_hex(x, y, z, _lx=lx_hex, _ly=ly_hex):
                d1 = np.sqrt(_wrap_periodic(x - 0.25 * _lx, _lx, np) ** 2 + _wrap_periodic(y - 0.25 * _ly, _ly, np) ** 2)
                d2 = np.sqrt(_wrap_periodic(x - 0.75 * _lx, _lx, np) ** 2 + _wrap_periodic(y - 0.75 * _ly, _ly, np) ** 2)
                return r_cap_m - np.minimum(d1, d2)

            m_hex = build_embedded_mesh(
                name=f"krogh_hex_{track_key}_{rk_um}",
                x_bounds=(0.0, lx_hex), y_bounds=(0.0, ly_hex), z_bounds=(0.0, 4 * hz_2d),
                shape=(nx_hex, ny_hex, 4), periodic=(True, True, True), d_dim=2,
                phi_domain=phi_hex, np=np,
            )
            sol_hex = solve_3d_coupled_steady_state(m_hex, bath=bath, kinetics=kin_nom, jax_ctx=jax_ctx, compute_both_beta_buf=False)
            carbon_tracker.append(sol_hex["carbon_conservation_rel_residual"])

            # 2. Periodic square lattice (1 capillary per L_sq x L_sq)
            def phi_sq(x, y, z, _l=l_sq):
                dx = _wrap_periodic(x - 0.5 * _l, _l, np)
                dy = _wrap_periodic(y - 0.5 * _l, _l, np)
                return r_cap_m - np.sqrt(dx * dx + dy * dy)

            m_sq = build_embedded_mesh(
                name=f"krogh_sq_{track_key}_{rk_um}",
                x_bounds=(0.0, l_sq), y_bounds=(0.0, l_sq), z_bounds=(0.0, 4 * hz_2d),
                shape=(n_k2d, n_k2d, 4), periodic=(True, True, True), d_dim=2,
                phi_domain=phi_sq, np=np,
            )
            sol_sq = solve_3d_coupled_steady_state(m_sq, bath=bath, kinetics=kin_nom, jax_ctx=jax_ctx, compute_both_beta_buf=False)
            carbon_tracker.append(sol_sq["carbon_conservation_rel_residual"])

            # 3. Periodic eccentric arrays (eps / R_K in {0.20, 0.40, 0.55})
            ecc_out = {}
            for eps_frac in (0.20, 0.40, 0.55):
                eps_m = eps_frac * rk_m
                lx_e = 2.0 * l_sq

                def phi_ecc(x, y, z, _lx=lx_e, _ly=l_sq, _ep=eps_m):
                    dx1 = _wrap_periodic(x - (0.5 * _ly - _ep), _lx, np)
                    dy1 = _wrap_periodic(y - 0.5 * _ly, _ly, np)
                    dx2 = _wrap_periodic(x - (1.5 * _ly + _ep), _lx, np)
                    dy2 = _wrap_periodic(y - 0.5 * _ly, _ly, np)
                    return r_cap_m - np.minimum(np.sqrt(dx1 * dx1 + dy1 * dy1), np.sqrt(dx2 * dx2 + dy2 * dy2))

                m_ecc = build_embedded_mesh(
                    name=f"krogh_ecc_{eps_frac:.2f}_{track_key}_{rk_um}",
                    x_bounds=(0.0, lx_e), y_bounds=(0.0, l_sq), z_bounds=(0.0, 4 * hz_2d),
                    shape=(2 * n_k2d, n_k2d, 4), periodic=(True, True, True), d_dim=2,
                    phi_domain=phi_ecc, np=np,
                )
                sol_ecc = solve_3d_coupled_steady_state(m_ecc, bath=bath, kinetics=kin_nom, jax_ctx=jax_ctx, compute_both_beta_buf=False)
                carbon_tracker.append(sol_ecc["carbon_conservation_rel_residual"])
                ecc_out[f"eps_{eps_frac:.2f}"] = {
                    "eccentricity_over_rk": eps_frac,
                    "min_o2_mM": sol_ecc["min_o2_mM"],
                    "max_lac_mM": sol_ecc["max_lac_mM"],
                    "min_ph_beta05": sol_ecc["min_ph_beta05"],
                    "hypoxic_volume_fraction": sol_ecc["hypoxic_volume_fraction"],
                    "acidotic_volume_fraction_beta05": sol_ecc["acidotic_volume_fraction_beta05"],
                    "carbon_conservation_rel_residual": sol_ecc["carbon_conservation_rel_residual"],
                }

            by_rk_out[str(rk_um)] = {
                "r_krogh_eq_um": float(rk_um),
                "capillary_volume_fraction": (5.0 / rk_um) ** 2,
                "baseline_1d_circular": {
                    "min_o2_mM": ref_1d["min_o2_mM"],
                    "max_lac_mM": ref_1d["max_lac_mM"],
                    "min_ph_beta05": ref_1d["min_ph"],
                    "hypoxic_volume_fraction": ref_1d["hypoxic_volume_fraction"],
                },
                "hexagonal_lattice": {
                    "min_o2_mM": sol_hex["min_o2_mM"],
                    "max_lac_mM": sol_hex["max_lac_mM"],
                    "min_ph_beta05": sol_hex["min_ph_beta05"],
                    "hypoxic_volume_fraction": sol_hex["hypoxic_volume_fraction"],
                    "acidotic_volume_fraction_beta05": sol_hex["acidotic_volume_fraction_beta05"],
                    "carbon_conservation_rel_residual": sol_hex["carbon_conservation_rel_residual"],
                },
                "square_lattice": {
                    "min_o2_mM": sol_sq["min_o2_mM"],
                    "max_lac_mM": sol_sq["max_lac_mM"],
                    "min_ph_beta05": sol_sq["min_ph_beta05"],
                    "hypoxic_volume_fraction": sol_sq["hypoxic_volume_fraction"],
                    "acidotic_volume_fraction_beta05": sol_sq["acidotic_volume_fraction_beta05"],
                    "carbon_conservation_rel_residual": sol_sq["carbon_conservation_rel_residual"],
                },
                "eccentric_arrays": ecc_out,
            }

        # 4. 3D helical tortuous capillary + axial arterial-to-venous pO2 depletion (R_K = 60 um, L_z = 250 um)
        rk60_m = 60.0e-6
        l_sq60 = math.sqrt(math.pi) * rk60_m
        lz_m = 250.0e-6
        a_hel = 0.25 * rk60_m
        c_o2_bath = float(bath["c_o2_mM"])

        def _run_helical(n_grid: int) -> dict[str, Any]:
            def phi_hel(x, y, z):
                ang = 2.0 * math.pi * z / lz_m
                xc = 0.5 * l_sq60 + a_hel * np.cos(ang)
                yc = 0.5 * l_sq60 + a_hel * np.sin(ang)
                dx = _wrap_periodic(x - xc, l_sq60, np)
                dy = _wrap_periodic(y - yc, l_sq60, np)
                return r_cap_m - np.sqrt(dx * dx + dy * dy)

            def dc_o2_axial(x, y, z):
                frac = np.clip(z / lz_m, 0.0, 1.0)
                po2_z = po2_art + (po2_ven - po2_art) * frac
                return ALPHA_O2_MM_PER_MMHG * po2_z - c_o2_bath

            m_hel = build_embedded_mesh(
                name=f"krogh_helical_{track_key}_{n_grid}",
                x_bounds=(0.0, l_sq60), y_bounds=(0.0, l_sq60), z_bounds=(0.0, lz_m),
                shape=(n_grid, n_grid, n_grid), periodic=(True, True, False), d_dim=3,
                phi_domain=phi_hel, dc_bc_o2_fn=dc_o2_axial, np=np,
            )
            sol_h = solve_3d_coupled_steady_state(m_hel, bath=bath, kinetics=kin_nom, jax_ctx=jax_ctx, compute_both_beta_buf=False)
            carbon_tracker.append(sol_h["carbon_conservation_rel_residual"])
            return {
                "grid_n": n_grid,
                "min_o2_mM": sol_h["min_o2_mM"],
                "max_lac_mM": sol_h["max_lac_mM"],
                "min_ph_beta05": sol_h["min_ph_beta05"],
                "hypoxic_volume_fraction": sol_h["hypoxic_volume_fraction"],
                "acidotic_volume_fraction_beta05": sol_h["acidotic_volume_fraction_beta05"],
                "carbon_conservation_rel_residual": sol_h["carbon_conservation_rel_residual"],
            }

        hel_std = _run_helical(n_hel)
        hel_ref = _run_helical(n_hel_ref) if track_key == "human_capillary_track" else None

        tracks_out[track_key] = {
            "species": tref["species"],
            "bath": {
                "po2_mmHg": bath["po2_mmHg"],
                "pco2_mmHg": bath["pco2_mmHg"],
                "c_glc_mM": bath["c_glc_mM"],
                "c_lac_mM": bath["c_lac_mM"],
                "ph_bath": bath["ph_bath"],
            },
            "axial_po2_gradient_mmHg": [po2_art, po2_ven],
            "by_r_krogh_um": by_rk_out,
            "helical_3d_rk60": {
                "lattice": "periodic_square_xy",
                "r_krogh_eq_um": 60.0,
                "l_z_um": 250.0,
                "helix_amplitude_over_rk": 0.25,
                "primary": hel_std,
                "refined_check": hel_ref,
            },
        }

    print(f"[Study 3.1D DONE] ({time.perf_counter() - t0:.1f}s)", flush=True)
    return {
        "wall_time_s": time.perf_counter() - t0,
        "tracks": tracks_out,
    }


def build_verification_witnesses(parity_ref: dict[str, Any], stage0: dict[str, Any]) -> list[dict[str, Any]]:
    """Package 16 exact 1D/analytic/Davenport verification witnesses for pure-stdlib local tests."""
    witnesses: list[dict[str, Any]] = []
    # 3 zeroth-order exact witnesses
    for gname in ("slab", "cylinder", "sphere"):
        zref = parity_ref["stage0_analytic"]["zeroth_order"][gname]
        witnesses.append({
            "witness_id": f"w_0th_{gname}",
            "kind": "analytic_zeroth_order",
            "geometry": zref["geometry"],
            "r_outer_m": zref["r_outer_m"],
            "c_bath_mM": zref["c_bath_mM"],
            "d_m2_s": zref["d_m2_s"],
            "q0_mM_s": zref["q0_mM_s"],
            "expected_center_c_mM": zref["center_c_mM"],
            "stage0_3d_max_abs_error_mM": stage0["stage0b_zeroth_order"][gname]["max_abs_error_mM"],
        })
    # 1 first-order sphere + 1 Krogh-Erlang analytic witness
    fref = parity_ref["stage0_analytic"]["first_order_sphere"]
    witnesses.append({
        "witness_id": "w_1st_sphere",
        "kind": "analytic_first_order_sphere",
        "r_outer_m": fref["r_outer_m"],
        "c_bath_mM": fref["c_bath_mM"],
        "d_m2_s": fref["d_m2_s"],
        "k1_per_s": fref["k1_per_s"],
        "expected_center_c_mM": fref["center_c_mM"],
        "expected_eta": fref["eta_exact"],
    })
    kref = parity_ref["stage0_analytic"]["krogh_erlang_cylinder"]
    witnesses.append({
        "witness_id": "w_krogh_erlang",
        "kind": "analytic_krogh_erlang",
        "r_cap_m": kref["r_cap_m"],
        "r_krogh_m": kref["r_krogh_m"],
        "c_cap_mM": kref["c_cap_mM"],
        "d_m2_s": kref["d_m2_s"],
        "q0_mM_s": kref["q0_mM_s"],
        "expected_outer_c_mM": kref["outer_c_mM"],
    })
    # 5 exact Davenport pH witnesses spanning normal, hypercapnic, and acidotic conditions
    for idx in (0, 3, 10, 15, 19):
        pr = parity_ref["davenport_ph_probes"][idx]
        witnesses.append({
            "witness_id": f"w_davenport_{idx}",
            "kind": "davenport_ph",
            "c_co2_mM": pr["c_co2_mM"],
            "delta_lac_mM": pr["delta_lac_mM"],
            "hco3_bath_mM": pr["hco3_bath_mM"],
            "ph_bath": pr["ph_bath"],
            "expected_ph": pr["ph"],
        })
    # 6 exact 1D critical-radius denominator witnesses (slab, cylinder, sphere across mouse & human)
    for rid, geom in (
        ("mouse_aguilera_21pct_5mbar", "sphere"),
        ("mouse_aguilera_21pct_5mbar", "cylinder"),
        ("human_jauniaux_17p9mmHg_5p5mM", "sphere"),
        ("human_jauniaux_17p9mmHg_5p5mM", "slab"),
        ("mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2", "sphere"),
        ("mouse_lokshtanov_preprint_80pct_33mM_5mbar", "sphere"),
    ):
        cr = parity_ref["critical_radii_1d"][rid][geom]
        witnesses.append({
            "witness_id": f"w_1d_cr_{rid}_{geom}",
            "kind": "critical_radii_1d",
            "regime_id": rid,
            "geometry": geom,
            "expected_r_o2_um": cr["r_o2_um"],
            "expected_r_lac_um": cr["r_lac_um"],
            "expected_r_ph_beta0_um": cr["r_ph_beta0_um"],
            "expected_r_ph_beta05_um": cr["r_ph_beta05_um"],
        })
    assert len(witnesses) == 16, len(witnesses)
    return witnesses


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Standalone Colab JAX float64 Study 3.1: 3D Coupled Reaction-Diffusion & Villous/Krogh Validation."
    )
    parser.add_argument("--parity-ref", type=Path, required=True, help="Path to local parity_reference_wave_g.json")
    parser.add_argument("--out", type=Path, required=True, help="Output path for study_3_1_3d_diffusion_summary.json")
    parser.add_argument(
        "--grid-tier",
        choices=("auto", "standard", "compact"),
        default="auto",
        help="Production 3D mesh resolution tier (Stage 0 N=128 is always unconditional)",
    )
    parser.add_argument("--budget-cu", type=float, default=25.0, help="Hard Colab compute-unit budget ceiling")
    parser.add_argument("--cu-rate-hourly", type=float, default=2.2, help="Estimated CU/hr rate for pilot governor")
    parser.add_argument("--smoke", action="store_true", help="Run fast Stage 0A/0B + 32^3 smoke check only")
    args = parser.parse_args(argv)

    t_start = time.perf_counter()
    parity_ref = json.loads(args.parity_ref.read_text(encoding="utf-8"))
    jax, jnp, np = _import_jax_and_np()
    kernels_bundle = _build_jax_kernels(jax, jnp)
    jax_ctx = (jax, jnp, np, kernels_bundle)

    devs = jax.devices()
    backend_kind = devs[0].platform if devs else "unknown"
    device_name = str(devs[0].device_kind) if devs and hasattr(devs[0], "device_kind") else backend_kind
    print(f"[Wave G Study 3.1] JAX={jax.__version__} x64={jax.config.jax_enable_x64} backend={backend_kind} ({device_name})", flush=True)

    # 1. Mandatory unconditional Stage 0 parity & convergence gate
    stage0 = assert_stage0_parity(parity_ref, jax_ctx, smoke=args.smoke)
    if args.smoke:
        out_payload = {
            "schema_version": 1,
            "wave_id": WAVE_G_ID,
            "smoke_only": True,
            "backend_class": f"{backend_kind}:{device_name}",
            "jax_version": jax.__version__,
            "stage0_parity": stage0,
            "guardrails": dict(WAVE_G_GUARDRAILS),
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(out_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"[SMOKE OK] Wrote {args.out} ({time.perf_counter() - t_start:.1f}s)", flush=True)
        return 0

    # 2. Pilot timing governor for standard vs compact production tier (Stage 0 N=128 already passed)
    bath_m21 = next(r["bath"] for r in parity_ref["regimes"] if r["regime_id"] == "mouse_aguilera_21pct_5mbar")
    kin_nom = parity_ref["metabolic_presets"]["nominal"]
    tp0 = time.perf_counter()
    _ = solve_3d_coupled_steady_state(
        scale_mesh(make_unit_prolate(3.0, 36, np, name="pilot_p3_36"), 280e-6),
        bath=bath_m21, kinetics=kin_nom, jax_ctx=jax_ctx, compute_both_beta_buf=False,
    )
    pilot_p3_s = time.perf_counter() - tp0
    # Estimate ~280 equivalent 3D solves across Studies 3.1A-3.1D in standard tier
    est_std_s = max(stage0["wall_time_s"] + 280.0 * pilot_p3_s * 0.55, 60.0)
    est_std_cu = (est_std_s / 3600.0) * args.cu_rate_hourly
    if args.grid_tier == "standard":
        chosen_tier = "standard"
    elif args.grid_tier == "compact":
        chosen_tier = "compact"
    else:
        chosen_tier = "standard" if (est_std_s <= 2400.0 and est_std_cu <= 0.8 * args.budget_cu) else "compact"

    tiers = {
        "standard": {"n_compact": 48, "n_elongated": 36, "n_blastocyst": 64, "n_krogh_2d": 96, "n_helical_3d": 64, "n_helical_refined": 96},
        "compact": {"n_compact": 36, "n_elongated": 28, "n_blastocyst": 48, "n_krogh_2d": 72, "n_helical_3d": 48, "n_helical_refined": 64},
    }
    tier_cfg = tiers[chosen_tier]
    print(
        f"[Pilot Governor] pilot_p3_36={pilot_p3_s:.2f}s est_std={est_std_s:.0f}s ({est_std_cu:.2f} CU) -> tier={chosen_tier} ({tier_cfg})",
        flush=True,
    )

    carbon_tracker: list[float] = [
        row["carbon_conservation_rel_residual"]
        for rkey in ("r_200um", "r_300um")
        for row in stage0["stage0d_nonlinear_sphere"][rkey]
    ]

    study_31a = run_study_3_1a_morphometry(parity_ref, jax_ctx, tier_cfg=tier_cfg, carbon_tracker=carbon_tracker)
    study_31b = run_study_3_1b_pressure_hyperoxia(parity_ref, jax_ctx, tier_cfg=tier_cfg, carbon_tracker=carbon_tracker)
    study_31c = run_study_3_1c_heterogeneity_occlusion(parity_ref, jax_ctx, tier_cfg=tier_cfg, carbon_tracker=carbon_tracker)
    study_31d = run_study_3_1d_krogh_arrays(parity_ref, jax_ctx, tier_cfg=tier_cfg, carbon_tracker=carbon_tracker)
    witnesses = build_verification_witnesses(parity_ref, stage0)

    total_wall = time.perf_counter() - t_start
    max_carbon = max(carbon_tracker)
    if max_carbon >= CARBON_CONSERVATION_LIMIT:
        raise RuntimeError(f"Global carbon conservation violated: max={max_carbon:.3e}")

    summary = {
        "schema_version": 1,
        "wave_id": WAVE_G_ID,
        "study_id": "study_3_1_3d_reaction_diffusion_and_krogh_validation",
        "guardrails": dict(WAVE_G_GUARDRAILS),
        "compute_provenance": {
            "backend_class": f"{backend_kind}:{device_name}",
            "jax_version": jax.__version__,
            "jax_enable_x64": True,
            "grid_tier": chosen_tier,
            "tier_config": tier_cfg,
            "pilot_prolate3_36_wall_s": pilot_p3_s,
            "total_wall_time_s": total_wall,
            "estimated_cu": (total_wall / 3600.0) * args.cu_rate_hourly,
            "budget_cu_ceiling": args.budget_cu,
            "total_3d_coupled_solves_checked": len(carbon_tracker),
        },
        "max_global_carbon_rel_residual": max_carbon,
        "stage0_parity": stage0,
        "study_3_1a_morphometry": study_31a,
        "study_3_1b_pressure_hyperoxia": study_31b,
        "study_3_1c_heterogeneity_occlusion": study_31c,
        "study_3_1d_krogh_arrays": study_31d,
        "verification_witnesses": witnesses,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"[Wave G Study 3.1 COMPLETE] wall={total_wall:.1f}s solves={len(carbon_tracker)} "
        f"max_carbon_rel={max_carbon:.2e} out_bytes={args.out.stat().st_size}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
