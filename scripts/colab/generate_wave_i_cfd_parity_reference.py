"""Pure-stdlib parity reference generator, sanitizer & SHA-256 receipt tool for Wave I Study 3.3.

100% pure Python standard library (zero third-party imports). Generates the exact
pure-stdlib Stage 0 parity reference and 1D denominators uploaded to Colab Study 3.3
(3D Cannula Taper, Y-Connector & Manifold Header CFD Hemolysis & Low-Shear Thrombosis
Audit validating Module 3A ``ap_oxygenator_hydraulics.py`` and Wave F Study 3.4A),
sanitizes host/VM paths out of tracked JSON summaries, and builds/verifies the
deterministic SHA-256 receipt in ``config/colab_studies/wave_i_2027_01_02/receipt.json``.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path

ROOT_DEFAULT = Path(__file__).resolve().parents[2]
if str(ROOT_DEFAULT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DEFAULT / "src"))

from wombmodels.artifacts import InputError, json_bytes, read_json, sha256  # noqa: E402
from wombmodels.engineering import ap_oxygenator_hydraulics as ap  # noqa: E402

WAVE_I_CFD_ID = "wave-i-colab-3d-cannula-cfd-validation-2027-01-02"
WAVE_I_CFD_RECEIPT_KIND = "external_colab_3d_cannula_cfd_receipt"  # SECRETS-GUARD-IGNORE: public receipt kind identifier, not a credential
MAX_TRACKED_WAVE_I_CFD_JSON_BYTES = 250_000

CORE_PINNED_INPUT_PATHS: tuple[str, ...] = (
    "src/wombmodels/engineering/ap_oxygenator_hydraulics.py",
    "src/wombmodels/benchmarks/ap_oxygenator_audit.py",
    "config/colab_studies/wave_f_2026_12_29/study_3_4_pareto_summary.json",
)

DEFAULT_WAVE_I_CFD_TRACKED_PATHS: tuple[str, ...] = (
    "scripts/colab/generate_wave_i_cfd_parity_reference.py",
    "scripts/colab/study_3_3_3d_cannula_cfd.py",
    "config/colab_studies/wave_i_2027_01_02/study_3_3_3d_cannula_cfd_summary.json",
)

WAVE_I_CFD_GUARDRAILS: dict[str, object] = {
    "biological_gates_advanced": 0,
    "clinical_setpoints": False,
    "procurement_authorized": False,
    "protocol_instruction": False,
    "cross_species_pooling": False,
    "simulation_only": True,
}

# Cho & Kensey (1991) Carreau-Yasuda blood-analog shear-thinning parameters with high-shear
# plateau mu_inf matched exactly to Module 3A BLOOD_VISCOSITY_REF_PA_S (3.5 mPa*s).
CARREAU_YASUDA_BLOOD_ANALOG: dict[str, float | str] = {
    "model_id": "carreau_yasuda_cho_kensey_1991_m3a_matched",
    "citation": "Cho & Kensey (1991) Biorheology 28:241-262; mu_inf matched to Module 3A 3.5 mPa*s",
    "mu_inf_Pa_s": ap.BLOOD_VISCOSITY_REF_PA_S,
    "mu_0_Pa_s": 0.056,
    "lambda_s": 3.313,
    "power_n": 0.3568,
    "yasuda_a": 2.0,
    "low_shear_stasis_threshold_Pa": 0.1,
    "shear_thinning_rate_threshold_per_s": 50.0,
}

# Selected Study 3.4A Pareto boundary witness IDs spanning 24wk_VAA and 28wk_VA cohorts
STUDY_3_4A_BOUNDARY_WITNESS_IDS: tuple[str, ...] = (
    "24wk_VAA_e2_wall_boundary",
    "24wk_VAA_pareto_max_o2",
    "24wk_VAA_high_ntu_pdms_boundary",
    "28wk_VA_e2_wall_boundary",
    "28wk_VA_pareto_min_dp",
    "28wk_VA_pareto_min_prime",
)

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

# 8-point Gauss-Legendre nodes and weights on [-1, 1] for pure-stdlib exact quadrature
_GL8_NODES: tuple[float, ...] = (
    -0.96028985649753623168,
    -0.79666647741362673959,
    -0.52553240991632898582,
    -0.18343464249564980494,
    0.18343464249564980494,
    0.52553240991632898582,
    0.79666647741362673959,
    0.96028985649753623168,
)
_GL8_WEIGHTS: tuple[float, ...] = (
    0.10122853629037625915,
    0.22238103445337447054,
    0.31370664587788728734,
    0.36268378337836198297,
    0.36268378337836198297,
    0.31370664587788728734,
    0.22238103445337447054,
    0.10122853629037625915,
)


def _strip_forbidden_keys(obj: object) -> object:
    if isinstance(obj, Mapping):
        out: dict[str, object] = {}
        for k, v in obj.items():
            ks = str(k)
            if ks in _STRIP_KEYS:
                continue
            out[ks] = _strip_forbidden_keys(v)
        return out
    if isinstance(obj, list):
        return [_strip_forbidden_keys(v) for v in obj]
    if isinstance(obj, tuple):
        return [_strip_forbidden_keys(v) for v in obj]
    return obj


def _assert_no_forbidden_strings_or_nonfinite(obj: object, path: str = "$") -> None:
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            ks = str(k)
            if ks in _STRIP_KEYS:
                raise InputError(f"Forbidden host/VM key {ks!r} at {path}")
            for pat in _FORBIDDEN_PATH_PATTERNS:
                if pat.search(ks):
                    raise InputError(
                        f"Forbidden host/Colab path pattern {pat.pattern!r} matched key {ks!r} at {path}"
                    )
            _assert_no_forbidden_strings_or_nonfinite(v, f"{path}.{ks}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            _assert_no_forbidden_strings_or_nonfinite(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        for pat in _FORBIDDEN_PATH_PATTERNS:
            if pat.search(obj):
                raise InputError(f"Forbidden host/Colab path pattern {pat.pattern!r} matched at {path}")
    elif isinstance(obj, float):
        if not math.isfinite(obj):
            raise InputError(f"Non-finite float {obj!r} at {path}")


def _assert_wave_i_cfd_guardrails(payload: Mapping[str, object]) -> None:
    guard = payload.get("guardrails")
    if not isinstance(guard, Mapping):
        raise InputError("Missing required 'guardrails' mapping")
    for k, expected in WAVE_I_CFD_GUARDRAILS.items():
        actual = guard.get(k)
        if type(actual) is not type(expected) or actual != expected:
            raise InputError(f"Guardrail {k!r} must equal {expected!r}, got {actual!r}")


def sanitize_wave_i_cfd_payload(payload: Mapping[str, object]) -> dict[str, object]:
    """Strip forbidden VM/host keys, reject path leaks/non-finite numbers, and enforce guardrails."""
    cleaned = _strip_forbidden_keys(dict(payload))
    assert isinstance(cleaned, dict)
    _assert_wave_i_cfd_guardrails(cleaned)
    _assert_no_forbidden_strings_or_nonfinite(cleaned)
    return cleaned


# ---------------------------------------------------------------------------
# Pure-stdlib exact analytic & 1D ODE solvers for Stage 0 (0A - 0D)
# ---------------------------------------------------------------------------


def carreau_yasuda_viscosity(
    gamma_dot: float,
    *,
    mu_inf: float = float(CARREAU_YASUDA_BLOOD_ANALOG["mu_inf_Pa_s"]),
    mu_0: float = float(CARREAU_YASUDA_BLOOD_ANALOG["mu_0_Pa_s"]),
    lam: float = float(CARREAU_YASUDA_BLOOD_ANALOG["lambda_s"]),
    power_n: float = float(CARREAU_YASUDA_BLOOD_ANALOG["power_n"]),
    yasuda_a: float = float(CARREAU_YASUDA_BLOOD_ANALOG["yasuda_a"]),
) -> float:
    """Evaluate Carreau-Yasuda apparent dynamic viscosity mu(gamma_dot) [Pa*s]."""
    gd = max(0.0, float(gamma_dot))
    return mu_inf + (mu_0 - mu_inf) * ((1.0 + (lam * gd) ** yasuda_a) ** ((power_n - 1.0) / yasuda_a))


def invert_carreau_yasuda_shear_rate(
    tau_Pa: float,
    *,
    mu_inf: float = float(CARREAU_YASUDA_BLOOD_ANALOG["mu_inf_Pa_s"]),
    mu_0: float = float(CARREAU_YASUDA_BLOOD_ANALOG["mu_0_Pa_s"]),
    lam: float = float(CARREAU_YASUDA_BLOOD_ANALOG["lambda_s"]),
    power_n: float = float(CARREAU_YASUDA_BLOOD_ANALOG["power_n"]),
    yasuda_a: float = float(CARREAU_YASUDA_BLOOD_ANALOG["yasuda_a"]),
) -> float:
    """Invert strictly increasing tau = mu(gamma_dot) * gamma_dot for gamma_dot [1/s] to < 1e-14."""
    tau = float(tau_Pa)
    if tau <= 0.0:
        return 0.0
    lo = tau / mu_0
    hi = tau / mu_inf
    g = 0.5 * (lo + hi)
    exp_p = (power_n - 1.0) / yasuda_a
    for _ in range(60):
        lg = lam * g
        lga = lg ** yasuda_a
        base = 1.0 + lga
        pow_term = base ** exp_p
        mu = mu_inf + (mu_0 - mu_inf) * pow_term
        f = mu * g - tau
        if abs(f) <= 1e-15 * max(1.0, tau):
            return g
        if f < 0.0:
            lo = g
        else:
            hi = g
        # Exact derivative d(mu*g)/dg = mu_inf + (mu_0 - mu_inf) * (1 + (lam*g)^a)^((n-1)/a - 1) * (1 + n*(lam*g)^a)
        df = mu_inf + (mu_0 - mu_inf) * (pow_term / base) * (1.0 + power_n * lga)
        cand = g - f / df
        if lo < cand < hi:
            g = cand
        else:
            g = 0.5 * (lo + hi)
    return 0.5 * (lo + hi)


def _composite_gl8(fn, a: float, b: float, n_panels: int = 32) -> float:
    """Composite 8-point Gauss-Legendre quadrature on [a, b] (exact for degree <= 15 per panel)."""
    if b <= a:
        return 0.0
    h = (b - a) / n_panels
    half = 0.5 * h
    total = 0.0
    for p in range(n_panels):
        mid = a + (p + 0.5) * h
        acc = 0.0
        for xk, wk in zip(_GL8_NODES, _GL8_WEIGHTS):
            acc += wk * fn(mid + half * xk)
        total += half * acc
    return total


def solve_carreau_yasuda_pipe_1d(
    *,
    diameter_m: float,
    length_m: float,
    pressure_gradient_Pa_per_m: float | None = None,
    flow_mL_min: float | None = None,
    r_sample_fractions: Sequence[float] = tuple(k / 32.0 for k in range(33)),
    mu_inf: float = float(CARREAU_YASUDA_BLOOD_ANALOG["mu_inf_Pa_s"]),
    mu_0: float = float(CARREAU_YASUDA_BLOOD_ANALOG["mu_0_Pa_s"]),
    lam: float = float(CARREAU_YASUDA_BLOOD_ANALOG["lambda_s"]),
    power_n: float = float(CARREAU_YASUDA_BLOOD_ANALOG["power_n"]),
    yasuda_a: float = float(CARREAU_YASUDA_BLOOD_ANALOG["yasuda_a"]),
) -> dict[str, object]:
    """Exact 1D radial Carreau-Yasuda circular pipe ODE & Rabinowitsch-Mooney integral.

    Given either ``pressure_gradient_Pa_per_m`` (G = -dP/dz) or target ``flow_mL_min``,
    solves tau(r) = G*r/2 -> gamma_dot(r) -> u_z(r) = integral_r^R gamma_dot(s) ds
    and Q = pi * integral_0^R r^2 * gamma_dot(r) dr.
    """
    if (pressure_gradient_Pa_per_m is None) == (flow_mL_min is None):
        raise InputError("Provide exactly one of pressure_gradient_Pa_per_m or flow_mL_min")
    radius = 0.5 * float(diameter_m)
    length = float(length_m)
    kw = dict(mu_inf=mu_inf, mu_0=mu_0, lam=lam, power_n=power_n, yasuda_a=yasuda_a)

    def flow_for_grad(grad: float) -> float:
        def integrand(r: float) -> float:
            gd = invert_carreau_yasuda_shear_rate(0.5 * grad * r, **kw)
            return r * r * gd
        return math.pi * _composite_gl8(integrand, 0.0, radius, n_panels=32)

    if pressure_gradient_Pa_per_m is not None:
        grad = float(pressure_gradient_Pa_per_m)
        q_m3_s = flow_for_grad(grad)
    else:
        q_target = float(flow_mL_min) * 1e-6 / 60.0
        g_lo = (128.0 * mu_inf * q_target) / (math.pi * (diameter_m ** 4))
        g_hi = (128.0 * mu_0 * q_target) / (math.pi * (diameter_m ** 4))
        while flow_for_grad(g_lo) > q_target:
            g_lo *= 0.5
        while flow_for_grad(g_hi) < q_target:
            g_hi *= 2.0
        for _ in range(80):
            g_mid = 0.5 * (g_lo + g_hi)
            q_mid = flow_for_grad(g_mid)
            if abs(q_mid - q_target) <= 1e-14 * q_target:
                g_lo = g_hi = g_mid
                break
            if q_mid < q_target:
                g_lo = g_mid
            else:
                g_hi = g_mid
        grad = 0.5 * (g_lo + g_hi)
        q_m3_s = flow_for_grad(grad)

    area = math.pi * radius * radius
    u_mean = q_m3_s / area
    tau_w = 0.5 * grad * radius
    gamma_dot_w = invert_carreau_yasuda_shear_rate(tau_w, **kw)
    mu_wall = carreau_yasuda_viscosity(gamma_dot_w, **kw)
    mu_apparent = (math.pi * (diameter_m ** 4) * grad) / (128.0 * q_m3_s)

    u_samples: list[float] = []
    gd_samples: list[float] = []
    mu_samples: list[float] = []
    for frac in r_sample_fractions:
        r_pt = float(frac) * radius
        u_pt = _composite_gl8(
            lambda s: invert_carreau_yasuda_shear_rate(0.5 * grad * s, **kw),
            r_pt,
            radius,
            n_panels=24,
        )
        gd_pt = invert_carreau_yasuda_shear_rate(0.5 * grad * r_pt, **kw)
        u_samples.append(u_pt)
        gd_samples.append(gd_pt)
        mu_samples.append(carreau_yasuda_viscosity(gd_pt, **kw))

    dp_Pa = grad * length
    return {
        "diameter_m": float(diameter_m),
        "length_m": length,
        "pressure_gradient_Pa_per_m": grad,
        "dp_Pa": dp_Pa,
        "dp_mmHg": dp_Pa / ap.PA_PER_MMHG,
        "flow_m3_s": q_m3_s,
        "flow_mL_min": q_m3_s * 60.0 * 1e6,
        "u_mean_m_s": u_mean,
        "u_center_m_s": u_samples[0] if r_sample_fractions and r_sample_fractions[0] == 0.0 else _composite_gl8(
            lambda s: invert_carreau_yasuda_shear_rate(0.5 * grad * s, **kw), 0.0, radius, n_panels=24
        ),
        "center_to_mean_velocity_ratio": (
            (u_samples[0] / u_mean) if r_sample_fractions and r_sample_fractions[0] == 0.0 else 0.0
        ),
        "wall_shear_Pa": tau_w,
        "wall_shear_rate_per_s": gamma_dot_w,
        "wall_viscosity_Pa_s": mu_wall,
        "apparent_viscosity_Pa_s": mu_apparent,
        "apparent_over_mu_inf": mu_apparent / mu_inf,
        "r_sample_fractions": [float(f) for f in r_sample_fractions],
        "u_sample_m_s": u_samples,
        "gamma_dot_sample_per_s": gd_samples,
        "mu_sample_Pa_s": mu_samples,
    }


def conical_taper_lubrication_integral(
    *,
    d_inlet_m: float,
    d_outlet_m: float,
    length_m: float,
    flow_mL_min: float,
    viscosity_Pa_s: float = ap.BLOOD_VISCOSITY_REF_PA_S,
) -> dict[str, float]:
    """Closed-form Hagen-Poiseuille lubrication integral for a gradual conical taper.

    For linear diameter D(z) = D1 + (D2 - D1) * z / L:
      dp_lub = (128 * mu * Q * L) / (3 * pi) * (D1^2 + D1*D2 + D2^2) / (D1^3 * D2^3)
    """
    d1 = float(d_inlet_m)
    d2 = float(d_outlet_m)
    length = float(length_m)
    q_m3_s = float(flow_mL_min) * 1e-6 / 60.0
    mu = float(viscosity_Pa_s)
    dp_Pa = (128.0 * mu * q_m3_s * length / (3.0 * math.pi)) * (
        (d1 * d1 + d1 * d2 + d2 * d2) / ((d1 ** 3) * (d2 ** 3))
    )
    half_angle_deg = math.degrees(math.atan2(abs(d1 - d2) * 0.5, length))
    vol_m3 = (math.pi * length / 12.0) * (d1 * d1 + d1 * d2 + d2 * d2)
    tau_w_in = (32.0 * mu * q_m3_s) / (math.pi * (d1 ** 3))
    tau_w_out = (32.0 * mu * q_m3_s) / (math.pi * (d2 ** 3))
    return {
        "d_inlet_m": d1,
        "d_outlet_m": d2,
        "length_m": length,
        "half_angle_deg": half_angle_deg,
        "flow_mL_min": float(flow_mL_min),
        "dp_lubrication_Pa": dp_Pa,
        "dp_lubrication_mmHg": dp_Pa / ap.PA_PER_MMHG,
        "volume_mL": vol_m3 * 1e6,
        "mean_residence_time_s": vol_m3 / q_m3_s,
        "tau_w_inlet_Pa": tau_w_in,
        "tau_w_outlet_Pa": tau_w_out,
    }


def analytic_poiseuille_3d_hemolysis(
    *,
    diameter_m: float,
    length_m: float,
    flow_mL_min: float,
    parallel_count: int = 1,
    viscosity_Pa_s: float = ap.BLOOD_VISCOSITY_REF_PA_S,
    hemoglobin_g_per_dL: float = 12.2,
    hematocrit_pct: float = 38.6,
    circuit_volume_mL: float = 20.0,
    duration_min: float = 240.0,
) -> dict[str, object]:
    """Exact closed-form 3D Poiseuille flux-weighted Lagrangian & Eulerian 3-law HI and ASTM NIH.

    For fully-developed Hagen-Poiseuille flow u(xi) = 2*u_bar*(1 - xi^2), tau(xi) = tau_w * xi:
      - 1D wall baseline (Module 3A): HI_1D = C * tau_w^alpha * t_bar^beta
      - Exact 3D Lagrangian flux-weighted mean:
          HI_3D_lag / HI_1D = 2^(1 - beta) * Beta(alpha/2 + 1, 2 - beta)
      - Exact 3D Eulerian Garon-Farinas volume integral:
          HI_3D_eul / HI_1D = (2 / (alpha/beta + 2))^beta
    """
    seg = ap.ConduitSegment(
        name="analytic_poiseuille_pipe",
        inner_diameter_m=diameter_m,
        length_m=length_m,
        parallel_count=parallel_count,
        minor_loss_k=0.0,
    )
    hyd = ap.segment_hydraulics(seg, flow_mL_min, viscosity_Pa_s=viscosity_Pa_s)
    tau_w = float(hyd["wall_shear_Pa"])
    t_bar = float(hyd["residence_time_s"])
    env_1d = ap.hemolysis_sensitivity_envelope(
        [(tau_w, t_bar)],
        hemoglobin_g_per_dL=hemoglobin_g_per_dL,
        hematocrit_pct=hematocrit_pct,
        blood_flow_mL_min=flow_mL_min,
        circuit_volume_mL=circuit_volume_mL,
        duration_min=duration_min,
    )

    n_passes = (flow_mL_min * duration_min) / circuit_volume_mL
    plasma_frac = (100.0 - hematocrit_pct) / 100.0
    laws_out: dict[str, dict[str, float | bool]] = {}

    for law_id, law in ap.HEMOLYSIS_LAWS.items():
        hi_1d = float(env_1d[law_id]["single_pass_hi"])
        a_half = 0.5 * law.alpha_shear + 1.0
        b_rem = 2.0 - law.beta_time
        beta_fn = math.exp(math.lgamma(a_half) + math.lgamma(b_rem) - math.lgamma(a_half + b_rem))
        lag_ratio = (2.0 ** (1.0 - law.beta_time)) * beta_fn
        eul_ratio = (2.0 / ((law.alpha_shear / law.beta_time) + 2.0)) ** law.beta_time

        hi_lag = hi_1d * lag_ratio
        hi_eul = hi_1d * eul_ratio

        hi_lag_loop_raw = hi_lag * (n_passes ** law.beta_time)
        hi_lag_loop = min(1.0, hi_lag_loop_raw)
        dpfhb_lag = (hi_lag_loop * hemoglobin_g_per_dL * 1000.0) / plasma_frac
        nih_lag = ap.compute_astm_nih(
            delta_pfhb_mg_dL=dpfhb_lag,
            circuit_volume_mL=circuit_volume_mL,
            hematocrit_pct=hematocrit_pct,
            blood_flow_mL_min=flow_mL_min,
            duration_min=duration_min,
        )["nih_g_per_100L"]

        hi_eul_loop_raw = hi_eul * (n_passes ** law.beta_time)
        hi_eul_loop = min(1.0, hi_eul_loop_raw)
        dpfhb_eul = (hi_eul_loop * hemoglobin_g_per_dL * 1000.0) / plasma_frac
        nih_eul = ap.compute_astm_nih(
            delta_pfhb_mg_dL=dpfhb_eul,
            circuit_volume_mL=circuit_volume_mL,
            hematocrit_pct=hematocrit_pct,
            blood_flow_mL_min=flow_mL_min,
            duration_min=duration_min,
        )["nih_g_per_100L"]

        laws_out[law_id] = {
            "hi_1d_wall": hi_1d,
            "nih_1d_wall_g_per_100L": float(env_1d[law_id]["predicted_nih_g_per_100L"]),
            "exact_lagrangian_over_1d_ratio": lag_ratio,
            "exact_eulerian_over_1d_ratio": eul_ratio,
            "hi_3d_lagrangian": hi_lag,
            "hi_3d_eulerian": hi_eul,
            "nih_3d_lagrangian_g_per_100L": float(nih_lag),
            "nih_3d_eulerian_g_per_100L": float(nih_eul),
            "jensen_inequality_lag_le_eul": hi_lag <= hi_eul,
        }

    return {
        "diameter_mm": diameter_m * 1e3,
        "length_mm": length_m * 1e3,
        "flow_mL_min": flow_mL_min,
        "parallel_count": parallel_count,
        "wall_shear_Pa": tau_w,
        "residence_time_s": t_bar,
        "reynolds": float(hyd["reynolds"]),
        "dp_viscous_mmHg": float(hyd["dp_viscous_mmHg"]),
        "laws": laws_out,
    }


def _load_study_3_4a_boundary_witnesses(repo_root: Path) -> list[dict[str, object]]:
    """Extract & pure-stdlib cross-verify Study 3.4A 24wk_VAA & 28wk_VA Pareto boundary witnesses."""
    s34_path = repo_root / "config" / "colab_studies" / "wave_f_2026_12_29" / "study_3_4_pareto_summary.json"
    data, _ = read_json(s34_path)
    if not isinstance(data, dict):
        raise InputError("Study 3.4 summary JSON must be an object")
    raw_witnesses = data.get("study_3_4a_module_3a_pareto", {}).get("verification_witnesses", [])
    by_id = {str(w.get("witness_id")): w for w in raw_witnesses if isinstance(w, dict)}

    fetal = ap.BLOOD_PROFILES["human_fetal_hbf"]
    out: list[dict[str, object]] = []
    for wid in STUDY_3_4A_BOUNDARY_WITNESS_IDS:
        if wid not in by_id:
            raise InputError(f"Missing expected Study 3.4A witness {wid!r}")
        w = by_id[wid]
        mode = str(w["cannulation_mode"])
        n_art = 1 if mode == "VA" else 2
        q_ml_min = float(w["blood_flow_mL_min"])
        art_id_mm = float(w["arterial_cannula_id_mm"])
        can_len_mm = float(w["cannula_length_mm"])
        prime_ml = float(w["circuit_priming_volume_mL"])

        art_seg = ap.ConduitSegment(
            name=f"{wid}_arterial",
            inner_diameter_m=art_id_mm * 1e-3,
            length_m=can_len_mm * 1e-3,
            parallel_count=n_art,
            minor_loss_k=1.5,
        )
        art_hyd = ap.segment_hydraulics(art_seg, q_ml_min, viscosity_Pa_s=fetal.viscosity_Pa_s)
        art_hemo = analytic_poiseuille_3d_hemolysis(
            diameter_m=art_id_mm * 1e-3,
            length_m=can_len_mm * 1e-3,
            flow_mL_min=q_ml_min,
            parallel_count=n_art,
            viscosity_Pa_s=fetal.viscosity_Pa_s,
            hemoglobin_g_per_dL=fetal.hemoglobin_g_per_dL,
            hematocrit_pct=fetal.hematocrit_pct,
            circuit_volume_mL=prime_ml,
            duration_min=240.0,
        )
        out.append({
            "witness_id": wid,
            "cohort": str(w["cohort"]),
            "role": str(w["role"]),
            "cannulation_mode": mode,
            "parallel_arteries": n_art,
            "blood_flow_mL_min": q_ml_min,
            "arterial_cannula_id_mm": art_id_mm,
            "venous_cannula_id_mm": float(w["venous_cannula_id_mm"]),
            "cannula_length_mm": can_len_mm,
            "circuit_priming_volume_mL": prime_ml,
            "study_3_4a_total_delta_p_mmHg": float(w["total_delta_p_mmHg"]),
            "study_3_4a_hi_zhang_single_pass": float(w["hemolysis_hi_zhang_single_pass"]),
            "study_3_4a_hi_giersiepen_single_pass": float(w["hemolysis_hi_giersiepen_single_pass"]),
            "study_3_4a_nih_zhang_g_per_100L": float(w["predicted_nih_zhang_g_per_100L"]),
            "arterial_segment_1d": {
                "velocity_m_s": float(art_hyd["velocity_m_s"]),
                "reynolds": float(art_hyd["reynolds"]),
                "entrance_length_mm": float(art_hyd["entrance_length_m"]) * 1e3,
                "entrance_fraction_of_length": float(art_hyd["entrance_length_m"]) / (can_len_mm * 1e-3),
                "dp_viscous_mmHg": float(art_hyd["dp_viscous_mmHg"]),
                "dp_minor_mmHg": float(art_hyd["dp_minor_mmHg"]),
                "dp_total_mmHg": float(art_hyd["dp_total_mmHg"]),
                "wall_shear_Pa": float(art_hyd["wall_shear_Pa"]),
                "residence_time_s": float(art_hyd["residence_time_s"]),
            },
            "arterial_poiseuille_3d_hemolysis": art_hemo["laws"],
        })
    return out


def build_wave_i_cfd_parity_reference(repo_root: Path) -> dict[str, object]:
    """Generate exact pure-stdlib Module 3A Stage 0 parity targets & 1D denominators for Study 3.3."""
    root = repo_root.resolve()
    fetal = ap.BLOOD_PROFILES["human_fetal_hbf"]

    # Allometric periviable scaling anchor (Naseh 2026 536 g vs term 3,343.3 g)
    scale_wall = ap.term_vs_periviable_scaling_wall(
        cannula_length_mm=35.0,
        periviable_flow_mL_min=66.6,
        viscosity_Pa_s=fetal.viscosity_Pa_s,
    )
    peri_art_id_mm = float(scale_wall["periviable_scaled_arterial_id_mm"])  # 0.868913... mm

    # Stage 0A: Newtonian straight circular pipe vs segment_hydraulics
    stage0a_pipes: dict[str, dict[str, object]] = {}
    pipe_specs = (
        ("stage0a_benchmark_pipe", 1.0, 4.0, 30.0, 1),
        ("periviable_24wk_va_iso", peri_art_id_mm, 35.0, 66.6, 1),
        ("periviable_24wk_vaa_iso", peri_art_id_mm, 35.0, 66.6, 2),
        ("term_28wk_va_ref", 1.4179694786667825, 25.62265830580145, 110.4, 1),
    )
    for pid, d_mm, l_mm, q_ml_min, n_par in pipe_specs:
        seg_visc = ap.ConduitSegment(
            name=f"{pid}_viscous",
            inner_diameter_m=d_mm * 1e-3,
            length_m=l_mm * 1e-3,
            parallel_count=n_par,
            minor_loss_k=0.0,
        )
        seg_tot = ap.ConduitSegment(
            name=f"{pid}_with_minor_k1p5",
            inner_diameter_m=d_mm * 1e-3,
            length_m=l_mm * 1e-3,
            parallel_count=n_par,
            minor_loss_k=1.5,
        )
        h_v = ap.segment_hydraulics(seg_visc, q_ml_min, viscosity_Pa_s=fetal.viscosity_Pa_s)
        h_t = ap.segment_hydraulics(seg_tot, q_ml_min, viscosity_Pa_s=fetal.viscosity_Pa_s)
        dp_pa = float(h_v["dp_viscous_mmHg"]) * ap.PA_PER_MMHG
        stage0a_pipes[pid] = {
            "diameter_mm": d_mm,
            "length_mm": l_mm,
            "flow_mL_min": q_ml_min,
            "parallel_count": n_par,
            "velocity_m_s": float(h_v["velocity_m_s"]),
            "u_center_m_s": 2.0 * float(h_v["velocity_m_s"]),
            "reynolds": float(h_v["reynolds"]),
            "entrance_length_mm": float(h_v["entrance_length_m"]) * 1e3,
            "entrance_fraction_of_length": float(h_v["entrance_length_m"]) / (l_mm * 1e-3),
            "pressure_gradient_Pa_per_m": dp_pa / (l_mm * 1e-3),
            "dp_viscous_Pa": dp_pa,
            "dp_viscous_mmHg": float(h_v["dp_viscous_mmHg"]),
            "dp_minor_k1p5_mmHg": float(h_t["dp_minor_mmHg"]),
            "dp_total_k1p5_mmHg": float(h_t["dp_total_mmHg"]),
            "wall_shear_Pa": float(h_v["wall_shear_Pa"]),
            "residence_time_s": float(h_v["residence_time_s"]),
        }

    # Stage 0B: Carreau-Yasuda non-Newtonian 1D radial pipe ODE targets
    # Low-shear transition pipe (D = 2.0 mm, Q = 1.0 mL/min -> wall shear rate ~ 24.5 s^-1, blunted plug profile!)
    stage0b_cy_low = solve_carreau_yasuda_pipe_1d(diameter_m=2.0e-3, length_m=8.0e-3, flow_mL_min=1.0)
    # Header-scale low-shear pipe (D = 12.8 mm, Q = 66.6 mL/min -> wall shear rate ~ 5.8 s^-1, strong shear-thinning!)
    stage0b_cy_hdr = solve_carreau_yasuda_pipe_1d(diameter_m=12.8e-3, length_m=20.0e-3, flow_mL_min=66.6)
    # Cannula-scale high-shear pipe (D = 0.869 mm, Q = 33.3 mL/min -> wall shear rate ~ 8560 s^-1 -> approaches mu_inf!)
    stage0b_cy_high = solve_carreau_yasuda_pipe_1d(
        diameter_m=peri_art_id_mm * 1e-3, length_m=35.0e-3, flow_mL_min=33.3
    )

    # Stage 0C: Gradual conical taper (<= 3 deg, Stokes limit) lubrication integral + exact 0.50x VA->VAA halving
    taper_stokes_va = conical_taper_lubrication_integral(
        d_inlet_m=1.40e-3,
        d_outlet_m=1.00e-3,
        length_m=6.00e-3,  # half-angle = atan(0.2/6.0) = 1.909 deg <= 3.0 deg
        flow_mL_min=0.20,  # Stokes limit: Re_outlet ~ 1.28
        viscosity_Pa_s=fetal.viscosity_Pa_s,
    )
    taper_stokes_vaa = conical_taper_lubrication_integral(
        d_inlet_m=1.40e-3,
        d_outlet_m=1.00e-3,
        length_m=6.00e-3,
        flow_mL_min=0.10,  # Exact 0.50x branch flow (VAA)
        viscosity_Pa_s=fetal.viscosity_Pa_s,
    )
    va_vaa_m3a = ap.circuit_hydraulics_va_vs_vaa(
        blood_flow_mL_min=66.6,
        arterial_cannula_id_mm=peri_art_id_mm,
        arterial_cannula_length_mm=35.0,
        venous_cannula_id_mm=float(scale_wall["periviable_scaled_venous_id_mm"]),
        venous_cannula_length_mm=35.0,
        viscosity_Pa_s=fetal.viscosity_Pa_s,
    )
    stage0c = {
        "gradual_taper_va": taper_stokes_va,
        "gradual_taper_vaa": taper_stokes_vaa,
        "exact_taper_vaa_over_va_ratio": taper_stokes_vaa["dp_lubrication_Pa"] / taper_stokes_va["dp_lubrication_Pa"],
        "module_3a_vaa_over_va_viscous_ratio": float(va_vaa_m3a["vaa_over_va_viscous_arterial_ratio"]),
        "module_3a_24wk_va_arterial_dp_viscous_mmHg": float(va_vaa_m3a["VA"]["arterial_dp_viscous_mmHg"]),
        "module_3a_24wk_vaa_arterial_dp_viscous_mmHg": float(va_vaa_m3a["VAA"]["arterial_dp_viscous_mmHg"]),
        "module_3a_24wk_va_arterial_wall_shear_Pa": float(va_vaa_m3a["VA"]["arterial_wall_shear_Pa"]),
        "module_3a_24wk_vaa_arterial_wall_shear_Pa": float(va_vaa_m3a["VAA"]["arterial_wall_shear_Pa"]),
    }

    # Stage 0D: Analytic Poiseuille flux-weighted 3-law HI & exact ASTM NIH
    stage0d_poiseuille = {
        "periviable_24wk_vaa_iso": analytic_poiseuille_3d_hemolysis(
            diameter_m=peri_art_id_mm * 1e-3,
            length_m=35.0e-3,
            flow_mL_min=66.6,
            parallel_count=2,
            viscosity_Pa_s=fetal.viscosity_Pa_s,
            hemoglobin_g_per_dL=fetal.hemoglobin_g_per_dL,
            hematocrit_pct=fetal.hematocrit_pct,
            circuit_volume_mL=15.618423104184714,
            duration_min=240.0,
        ),
        "periviable_24wk_va_iso": analytic_poiseuille_3d_hemolysis(
            diameter_m=peri_art_id_mm * 1e-3,
            length_m=35.0e-3,
            flow_mL_min=66.6,
            parallel_count=1,
            viscosity_Pa_s=fetal.viscosity_Pa_s,
            hemoglobin_g_per_dL=fetal.hemoglobin_g_per_dL,
            hematocrit_pct=fetal.hematocrit_pct,
            circuit_volume_mL=15.618423104184714,
            duration_min=240.0,
        ),
        "stage0d_benchmark_pipe": analytic_poiseuille_3d_hemolysis(
            diameter_m=1.0e-3,
            length_m=16.0e-3,
            flow_mL_min=33.3,
            parallel_count=1,
            viscosity_Pa_s=fetal.viscosity_Pa_s,
            hemoglobin_g_per_dL=fetal.hemoglobin_g_per_dL,
            hematocrit_pct=fetal.hematocrit_pct,
            circuit_volume_mL=20.0,
            duration_min=240.0,
        ),
    }

    study_3_4a_witnesses = _load_study_3_4a_boundary_witnesses(root)

    ref: dict[str, object] = {
        "schema_version": 1,
        "wave_id": WAVE_I_CFD_ID,
        "guardrails": dict(WAVE_I_CFD_GUARDRAILS),
        "constants": {
            "PA_PER_MMHG": ap.PA_PER_MMHG,
            "BLOOD_DENSITY_KG_M3": ap.BLOOD_DENSITY_KG_M3,
            "BLOOD_VISCOSITY_REF_PA_S": ap.BLOOD_VISCOSITY_REF_PA_S,
            "TERM_CORD_MEAN_MASS_G": ap.TERM_CORD_MEAN_MASS_G,
            "PERIVIABLE_22_23WK_MEAN_MASS_G": ap.PERIVIABLE_22_23WK_MEAN_MASS_G,
        },
        "blood_profile_human_fetal_hbf": asdict(fetal),
        "hemolysis_laws": {k: asdict(v) for k, v in ap.HEMOLYSIS_LAWS.items()},
        "carreau_yasuda_blood_analog": dict(CARREAU_YASUDA_BLOOD_ANALOG),
        "allometric_periviable_wall": {
            "periviable_scaled_arterial_id_mm": peri_art_id_mm,
            "periviable_scaled_venous_id_mm": float(scale_wall["periviable_scaled_venous_id_mm"]),
            "fixed_length_resistance_amplification_d_minus_4": float(
                scale_wall["fixed_length_resistance_amplification_d_minus_4"]
            ),
            "fixed_flow_wall_shear_amplification_d_minus_3": float(
                scale_wall["fixed_flow_wall_shear_amplification_d_minus_3"]
            ),
        },
        "stage0a_poiseuille_pipes": stage0a_pipes,
        "stage0b_carreau_yasuda_1d": {
            "low_shear_transition_pipe": stage0b_cy_low,
            "header_scale_pipe": stage0b_cy_hdr,
            "cannula_high_shear_pipe": stage0b_cy_high,
        },
        "stage0c_conical_taper_and_vaa": stage0c,
        "stage0d_analytic_hemolysis": stage0d_poiseuille,
        "study_3_4a_boundary_witnesses": study_3_4a_witnesses,
    }
    _assert_no_forbidden_strings_or_nonfinite(ref)
    return ref


def _validate_contained_regular_file(repo_root: Path, resolved_root: Path, rel: str) -> Path:
    rel_p = Path(rel)
    if rel_p.is_absolute() or ".." in rel_p.parts or not rel_p.parts:
        raise InputError(f"Unsafe relative path in Wave I CFD receipt: {rel!r}")
    path = repo_root / rel_p
    if path.is_symlink() or any(
        parent.is_symlink()
        for parent in path.parents
        if parent != repo_root and repo_root in parent.parents
    ):
        raise InputError(f"Symlink path not permitted in Wave I CFD receipt: {rel!r}")
    resolved_path = path.resolve(strict=False)
    if not resolved_path.is_relative_to(resolved_root):
        raise InputError(f"Path escapes repository root: {rel!r}")
    if not path.is_file():
        raise InputError(f"Missing or non-regular file: {rel!r}")
    return path


def build_wave_i_cfd_receipt(
    repo_root: Path,
    tracked_rel_paths: Sequence[str] = DEFAULT_WAVE_I_CFD_TRACKED_PATHS,
) -> dict[str, object]:
    """Build deterministic, timestamp-free, host-path-free SHA-256 receipt for Wave I Study 3.3."""
    resolved_root = repo_root.resolve()
    tracked_hashes: dict[str, dict[str, object]] = {}
    for rel in sorted(set(tracked_rel_paths)):
        path = _validate_contained_regular_file(repo_root, resolved_root, rel)
        raw = path.read_bytes()
        tracked_hashes[rel] = {
            "sha256": sha256(raw),
            "bytes": len(raw),
        }

    core_hashes: dict[str, dict[str, object]] = {}
    for rel in sorted(CORE_PINNED_INPUT_PATHS):
        path = _validate_contained_regular_file(repo_root, resolved_root, rel)
        raw = path.read_bytes()
        core_hashes[rel] = {
            "sha256": sha256(raw),
            "bytes": len(raw),
        }

    receipt: dict[str, object] = {
        "schema_version": 1,
        "wave_id": WAVE_I_CFD_ID,
        "kind": WAVE_I_CFD_RECEIPT_KIND,
        "guardrails": dict(WAVE_I_CFD_GUARDRAILS),
        "tracked_wave_i_cfd_files": tracked_hashes,
        "pinned_core_stdlib_inputs": core_hashes,
    }
    _assert_no_forbidden_strings_or_nonfinite(receipt)
    return receipt


def verify_wave_i_cfd_receipt(repo_root: Path, receipt_path: Path) -> dict[str, object]:
    """Strictly verify every SHA-256 digest, identity field, containment rule, size cap & guardrail."""
    receipt, raw = read_json(receipt_path)
    if not isinstance(receipt, dict):
        raise InputError("Wave I CFD receipt must be a JSON object")
    schema_version = receipt.get("schema_version")
    if type(schema_version) is not int or schema_version != 1:
        raise InputError(f"Wave I CFD receipt schema_version must be 1, got {schema_version!r}")
    if receipt.get("wave_id") != WAVE_I_CFD_ID:
        raise InputError(f"Wave I CFD receipt wave_id mismatch: {receipt.get('wave_id')!r}")
    if receipt.get("kind") != WAVE_I_CFD_RECEIPT_KIND:
        raise InputError(f"Wave I CFD receipt kind mismatch: {receipt.get('kind')!r}")
    _assert_wave_i_cfd_guardrails(receipt)
    _assert_no_forbidden_strings_or_nonfinite(receipt)
    raw_lower = raw.lower()
    if b"timestamp" in raw_lower or b"created_at" in raw_lower or b"generated_at" in raw_lower:
        raise InputError("Wave I CFD receipt must remain deterministic and omit timestamps")

    tracked = receipt.get("tracked_wave_i_cfd_files")
    core = receipt.get("pinned_core_stdlib_inputs")
    if not isinstance(tracked, dict) or not isinstance(core, dict):
        raise InputError("Wave I CFD receipt missing tracked_wave_i_cfd_files or pinned_core_stdlib_inputs")
    missing_core = [k for k in CORE_PINNED_INPUT_PATHS if k not in core]
    if missing_core:
        raise InputError(f"Wave I CFD receipt missing required core pinned inputs: {', '.join(missing_core)}")
    missing_tracked = [k for k in DEFAULT_WAVE_I_CFD_TRACKED_PATHS if k not in tracked]
    if missing_tracked:
        raise InputError(f"Wave I CFD receipt missing required tracked Wave I CFD files: {', '.join(missing_tracked)}")

    mismatches: list[str] = []
    resolved_root = repo_root.resolve()
    total_tracked_json_bytes = len(raw)

    for section_name, mapping in (("tracked", tracked), ("core", core)):
        for rel, info in sorted(mapping.items()):
            if not isinstance(info, Mapping):
                mismatches.append(f"{section_name}:{rel}:invalid_entry")
                continue
            try:
                path = _validate_contained_regular_file(repo_root, resolved_root, str(rel))
            except InputError as exc:
                mismatches.append(f"{section_name}:{rel}:{exc}")
                continue
            file_raw = path.read_bytes()
            expected_bytes = info.get("bytes")
            if (
                type(expected_bytes) is not int
                or sha256(file_raw) != info.get("sha256")
                or len(file_raw) != expected_bytes
            ):
                mismatches.append(f"{section_name}:{rel}:sha256_mismatch")
            if section_name == "tracked" and str(rel).endswith(".json"):
                total_tracked_json_bytes += len(file_raw)

    if total_tracked_json_bytes >= MAX_TRACKED_WAVE_I_CFD_JSON_BYTES:
        mismatches.append(
            f"json_budget_exceeded:{total_tracked_json_bytes}>={MAX_TRACKED_WAVE_I_CFD_JSON_BYTES}"
        )

    if mismatches:
        raise InputError(f"Wave I CFD receipt verification failed: {', '.join(mismatches)}")
    return {
        "all_files_match": True,
        "tracked_files_verified": len(tracked),
        "core_inputs_verified": len(core),
        "total_tracked_json_bytes": total_tracked_json_bytes,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pure-stdlib Wave I Study 3.3 Colab CFD parity reference & receipt helper."
    )
    parser.add_argument("--root", type=Path, default=ROOT_DEFAULT, help="Repository root directory")
    parser.add_argument(
        "--generate-ref",
        type=Path,
        help="Write Stage 0 parity_reference_wave_i_cfd.json to this path",
    )
    parser.add_argument(
        "--sanitize-summary",
        nargs=2,
        metavar=("IN_JSON", "OUT_JSON"),
        type=Path,
        help="Sanitize a Colab summary JSON and write compact canonical JSON",
    )
    parser.add_argument("--build-receipt", action="store_true", help="Build Wave I CFD receipt.json")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("config/colab_studies/wave_i_2027_01_02/receipt.json"),
        help="Output path for --build-receipt",
    )
    parser.add_argument("--verify-receipt", type=Path, help="Verify an existing Wave I CFD receipt.json")
    args = parser.parse_args(argv)
    root = args.root.resolve()

    if args.generate_ref is not None:
        ref = build_wave_i_cfd_parity_reference(root)
        args.generate_ref.parent.mkdir(parents=True, exist_ok=True)
        raw = json_bytes(ref)
        args.generate_ref.write_bytes(raw)
        print(f"Wrote Wave I CFD parity reference ({len(raw)} B, sha256={sha256(raw)[:16]})")

    if args.sanitize_summary is not None:
        in_path, out_path = args.sanitize_summary
        payload, _ = read_json(in_path)
        if not isinstance(payload, dict):
            raise SystemExit("Summary JSON must be an object")
        cleaned = sanitize_wave_i_cfd_payload(payload)
        raw = json_bytes(cleaned)
        if len(raw) >= MAX_TRACKED_WAVE_I_CFD_JSON_BYTES:
            raise SystemExit(f"Sanitized summary exceeds {MAX_TRACKED_WAVE_I_CFD_JSON_BYTES} B: {len(raw)} B")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(raw)
        print(f"Wrote sanitized summary ({len(raw)} B, sha256={sha256(raw)[:16]})")

    if args.build_receipt:
        receipt = build_wave_i_cfd_receipt(root)
        out_path = args.out if args.out.is_absolute() else root / args.out
        out_path.parent.mkdir(parents=True, exist_ok=True)
        raw = json_bytes(receipt)
        out_path.write_bytes(raw)
        print(f"Wrote Wave I CFD receipt ({len(raw)} B, sha256={sha256(raw)[:16]})")

    if args.verify_receipt is not None:
        res = verify_wave_i_cfd_receipt(root, args.verify_receipt)
        print(json.dumps(res, sort_keys=True))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
