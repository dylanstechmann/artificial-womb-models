"""Shared pure-stdlib exact statistical helpers for living D29 modules.

Decouples living benchmarks from archived ``heyer_*_source.py`` forensic scripts.
"""
from __future__ import annotations

import math

from ..artifacts import InputError


def _betacf(a: float, b: float, x: float) -> float:
    """Evaluate the continued fraction for the regularized incomplete beta function."""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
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
    """Exact two-tailed Student-t p-value via regularized incomplete beta function."""
    if (
        isinstance(t_stat, bool)
        or isinstance(df, bool)
        or not isinstance(t_stat, (int, float))
        or not isinstance(df, (int, float))
        or not (math.isfinite(t_stat) and math.isfinite(df))
        or df <= 0.0
    ):
        raise InputError(
            f"two_tailed_t_pvalue requires finite t_stat and df > 0 (got t={t_stat!r}, df={df!r})"
        )
    abs_t = abs(float(t_stat))
    df_f = float(df)
    if abs_t == 0.0:
        return 1.0
    if df_f >= 1e12:
        return min(1.0, max(0.0, math.erfc(abs_t / math.sqrt(2.0))))
    scaled = abs_t / math.sqrt(df_f)
    if scaled >= 1e150:
        return 0.0
    u = scaled * scaled
    x = 1.0 / (1.0 + u)
    one_minus_x = u / (1.0 + u)
    if one_minus_x == 0.0:
        return 1.0
    if x == 0.0:
        return 0.0
    a, b = df_f / 2.0, 0.5
    lbeta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    log_x = math.log1p(-one_minus_x) if one_minus_x < 0.5 else math.log(x)
    log_bt = a * log_x + b * math.log(one_minus_x) - lbeta
    if log_bt < -745.0:
        return 0.0 if x < (a + 1.0) / (a + b + 2.0) else 1.0
    bt = math.exp(log_bt)
    if x < (a + 1.0) / (a + b + 2.0):
        p_val = bt * _betacf(a, b, x) / a
    else:
        p_val = 1.0 - bt * _betacf(b, a, one_minus_x) / b
    return min(1.0, max(0.0, p_val))


def pearson_r_two_tailed_p(r_val: float, n: int) -> float:
    """Exact two-tailed Student-t p-value for Pearson r with ``df = n - 2``."""
    if (
        type(n) is not int
        or n < 3
        or isinstance(r_val, bool)
        or not isinstance(r_val, (int, float))
        or not math.isfinite(r_val)
        or not -1.0 < r_val < 1.0
    ):
        raise InputError(
            f"pearson_r_two_tailed_p requires integer n >= 3 and |r| < 1 (got r={r_val!r}, n={n!r})"
        )
    df = float(n - 2)
    r_f = float(r_val)
    t_stat = r_f * math.sqrt(df / (1.0 - r_f * r_f))
    return two_tailed_t_pvalue(t_stat, df)


def critical_pearson_r(n: int, alpha: float = 0.05) -> float:
    """Two-tailed critical ``|r|`` at significance level ``alpha`` for ``df = n - 2``."""
    if (
        type(n) is not int
        or n < 3
        or isinstance(alpha, bool)
        or not isinstance(alpha, (int, float))
        or not math.isfinite(alpha)
        or not 0.0 < alpha < 1.0
    ):
        raise InputError("critical_pearson_r requires n >= 3 and 0 < alpha < 1")
    lo, hi = 0.0, 1.0 - 1e-12
    alpha_f = float(alpha)
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if pearson_r_two_tailed_p(mid, n) > alpha_f:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0
