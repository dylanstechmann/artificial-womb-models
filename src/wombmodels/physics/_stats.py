"""Shared pure-stdlib exact statistical helpers for living D29 modules.

Decouples living benchmarks from archived ``heyer_*_source.py`` forensic scripts.
"""
from __future__ import annotations

import math
import sys

from ..artifacts import InputError
from ._fitting import _validate_finite_float


def _betacf(a: float, b: float, x: float, *, one_minus_x: float | None = None) -> float:
    """Evaluate the continued fraction for the regularized incomplete beta function."""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = ((1.0 - b) + qab * one_minus_x) / qap if one_minus_x is not None else 1.0 - qab * x / qap
    if abs(d) < 1e-30:
        d = 1e-30
    d = 1.0 / d
    h = d
    delta = 1.0
    for m in range(1, 500):
        m2 = 2 * m
        for aa in (
            m * (b - m) * x / ((qam + m2) * (a + m2)),
            -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2)),
        ):
            d = 1.0 + aa * d
            c = 1.0 + aa / c
            if abs(d) < 1e-30:
                d = 1e-30
            if abs(c) < 1e-30:
                c = 1e-30
            d = 1.0 / d
            delta = d * c
            h *= delta
        if abs(delta - 1.0) < 3e-12:
            break
    return h


def two_tailed_t_pvalue(t_stat: float, df: float) -> float:
    """Two-tailed Student-t probability via incomplete beta and stable limit formulas."""
    abs_t = abs(_validate_finite_float(t_stat, "t_stat"))
    df_f = _validate_finite_float(df, "df", positive=True)
    if abs_t == 0.0:
        return 1.0
    if df_f <= sys.float_info.min:
        # For subnormal degrees of freedom the finite-t tail rounds to one.
        return 1.0
    if df_f >= 1e12:
        return min(1.0, max(0.0, math.erfc(abs_t / math.sqrt(2.0))))
    if df_f >= 1e8 and abs_t <= 40.0:
        phi = math.exp(-0.5 * abs_t * abs_t) / math.sqrt(2.0 * math.pi)
        z2 = abs_t * abs_t
        z4 = z2 * z2
        z6 = z4 * z2
        # Exact Fisher Student-t tail-probability expansion in 1/df
        p1 = (z2 + 1.0) * abs_t / 4.0
        p2 = (3.0 * z6 - 7.0 * z4 - 5.0 * z2 - 3.0) * abs_t / 96.0
        p3 = (z6 * z4 - 11.0 * z4 * z4 + 14.0 * z6 + 6.0 * z4 - 3.0 * z2 - 15.0) * abs_t / 384.0
        inv_df = 1.0 / df_f
        inv_df2 = inv_df * inv_df
        corr = 2.0 * phi * (p1 * inv_df + p2 * inv_df2 + p3 * inv_df * inv_df2)
        return min(1.0, max(0.0, math.erfc(abs_t / math.sqrt(2.0)) + corr))
    scaled = abs_t / math.sqrt(df_f)
    a, b = df_f / 2.0, 0.5
    if scaled >= 1e150:
        # x = df/(df+t²) is at most 1e-300, but I_x(a,b) can still be
        # representable for small a. Evaluate its leading term in log space.
        if a >= 100.0:
            return 0.0
        log_x = math.log(df_f) - 2.0 * math.log(abs_t)
        log_normalizer = math.lgamma(a + 1.0) + math.lgamma(b) - math.lgamma(a + b)
        return min(1.0, math.exp(a * log_x - log_normalizer))
    u = (0.5 * abs_t * abs_t) / a if abs_t < 1e150 else scaled * scaled
    x = 1.0 / (1.0 + u)
    one_minus_x = u / (1.0 + u)
    if one_minus_x == 0.0:
        return 1.0
    if x == 0.0:
        return 0.0
    if a >= 100.0:
        inv_a = 1.0 / a
        inv_a2 = inv_a * inv_a
        # log(B(a, 0.5)) = 0.5*log(pi) - 0.5*log(a) + 1/(8a) - 1/(192a^3) + 1/(640a^5)
        lbeta = (
            0.5 * math.log(math.pi)
            - 0.5 * math.log(a)
            + 0.125 * inv_a
            - (1.0 / 192.0) * inv_a * inv_a2
            + (1.0 / 640.0) * inv_a * inv_a2 * inv_a2
        )
    else:
        lbeta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    log_x = -math.log1p(u)
    log_bt = a * log_x + b * math.log(one_minus_x) - lbeta
    if log_bt < -745.0:
        return 0.0 if x < (a + 1.0) / (a + b + 2.0) else 1.0
    bt = math.exp(log_bt)
    if x < (a + 1.0) / (a + b + 2.0):
        p_val = bt * _betacf(a, b, x, one_minus_x=one_minus_x) / a
    else:
        p_val = 1.0 - bt * _betacf(b, a, one_minus_x) / b
    return min(1.0, max(0.0, p_val))


def pearson_r_two_tailed_p(r_val: float, n: int) -> float:
    """Exact two-tailed Student-t p-value for Pearson r with ``df = n - 2``."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 3:
        raise InputError(
            f"pearson_r_two_tailed_p requires integer n >= 3 and |r| < 1 (got r={r_val!r}, n={n!r})"
        )
    r_f = _validate_finite_float(r_val, "r_val")
    if not -1.0 < r_f < 1.0:
        raise InputError(
            f"pearson_r_two_tailed_p requires integer n >= 3 and |r| < 1 (got r={r_val!r}, n={n!r})"
        )
    df = float(n - 2)
    t_stat = r_f * math.sqrt(df / (1.0 - r_f * r_f))
    return two_tailed_t_pvalue(t_stat, df)


def critical_pearson_r(n: int, alpha: float = 0.05) -> float:
    """Two-tailed critical ``|r|`` at significance level ``alpha`` for ``df = n - 2``."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 3:
        raise InputError("critical_pearson_r requires n >= 3 and 0 < alpha < 1")
    alpha_f = _validate_finite_float(alpha, "alpha", positive=True)
    if not 0.0 < alpha_f < 1.0:
        raise InputError("critical_pearson_r requires n >= 3 and 0 < alpha < 1")
    lo, hi = 0.0, 1.0 - 1e-12
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if pearson_r_two_tailed_p(mid, n) > alpha_f:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0
