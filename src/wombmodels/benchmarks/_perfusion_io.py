"""Shared strict bounded perfusion CSV loaders for living D29 benchmarks."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..artifacts import D29_TRACKED_INPUT_PATHS, InputError
from ._io import (
    MAX_CSV_ROWS,
    MAX_SERIES,
    MAX_TIMEPOINTS_PER_SERIES,
    parse_finite_float,
    read_bounded_csv_rows,
)

ELIESEN_REL = Path(D29_TRACKED_INPUT_PATHS["eliesen"])
MANDELBROT_REL = Path(D29_TRACKED_INPUT_PATHS["mandelbrot"])
MATHIESEN_MODELED_ANALYTES: tuple[str, ...] = ("Cortisol", "Tryptophan")

_MANDELBROT_OPTIONAL_STATUSES = frozenset({"source_blank", "not_assessed", "reported_text"})


@dataclass(frozen=True)
class EliesenPerfusionData:
    """Validated closed-circuit Eliesen 2024 Table S3 dataset container."""

    raw: bytes
    series: list[dict[str, object]]
    control_summary: dict[str, object]


@dataclass(frozen=True)
class MandelbrotPerfusionData:
    """Validated closed-circuit Mandelbrot 2019 S1 dataset container."""

    raw: bytes
    series: list[dict[str, object]]


@dataclass(frozen=True)
class MathiesenPerfusionData:
    """Validated opt-in Mathiesen 2020 cell_observations dataset container."""

    raw: bytes
    runs_by_analyte: dict[str, list[dict[str, object]]]
    excluded_runs: list[dict[str, object]]
    row_filter_counts: dict[str, int]
    window_status_counts: dict[str, int]
    unmodeled_analyte_counts: dict[str, int]


def _sort_perfusion_id_key(pid: str) -> tuple[int, int, str]:
    """Sort ASCII numeric perfusion IDs (up to 9 digits) numerically, others safely lexicographically."""
    if pid.isascii() and pid.isdigit() and len(pid) <= 9:
        return (0, int(pid), pid)
    return (1, 0, pid)


def load_eliesen_perfusion_csv(
    csv_path: Path,
    *,
    repo_root: Path | None = None,
    root_hint: bool = False,
    max_rows: int = 2_000,
) -> EliesenPerfusionData:
    """Load and strictly validate Eliesen 2024 Table S3 closed-circuit perfusion CSV.

    Requires at least 3 numeric ``no_placenta_system_control`` points and at least one
    ``placenta_perfusion`` series.
    """
    required = {
        "measurement_status",
        "measurement_time",
        "value_numeric",
        "unit_role",
        "perfusion_label",
        "compartment",
    }
    raw, rows = read_bounded_csv_rows(
        Path(csv_path),
        "Eliesen 2024 Table S3 CSV",
        required,
        max_rows=max_rows,
        repo_root=repo_root,
        root_hint=root_hint,
    )
    by_label: dict[str, dict[str, dict[float, float]]] = {}
    control_pts: dict[float, float] = {}
    not_assessed_count = 0

    for row in rows:
        status = (row.get("measurement_status") or "").strip()
        if status == "not_assessed":
            not_assessed_count += 1
            continue
        if status != "reported_numeric":
            raise InputError(f"Unexpected measurement_status in Eliesen CSV: {status!r}")
        t_val = parse_finite_float(row.get("measurement_time", ""), "measurement_time")
        val = parse_finite_float(row.get("value_numeric", ""), "value_numeric")
        role = (row.get("unit_role") or "").strip()
        if role == "no_placenta_system_control":
            if t_val in control_pts:
                raise InputError(f"Duplicate timestamp in Eliesen system control at t={t_val}")
            if len(control_pts) >= MAX_TIMEPOINTS_PER_SERIES:
                raise InputError(
                    f"Eliesen system control exceeds maximum timepoints ({MAX_TIMEPOINTS_PER_SERIES})"
                )
            control_pts[t_val] = val
        elif role == "placenta_perfusion":
            comp = (row.get("compartment") or "").strip().lower()
            side = "maternal" if "maternal" in comp else "fetal" if "fetal" in comp else ""
            if not side:
                raise InputError(f"Unrecognized compartment in Eliesen CSV: {comp!r}")
            lbl = (row.get("perfusion_label") or "").strip()
            if not lbl:
                raise InputError("Blank perfusion_label in Eliesen CSV")
            if lbl not in by_label and len(by_label) >= MAX_SERIES:
                raise InputError(f"Eliesen CSV exceeds maximum placenta series ({MAX_SERIES})")
            side_map = by_label.setdefault(lbl, {}).setdefault(side, {})
            if t_val in side_map:
                raise InputError(f"Duplicate timestamp in Eliesen CSV: {lbl} / {side} at t={t_val}")
            if len(side_map) >= MAX_TIMEPOINTS_PER_SERIES:
                raise InputError(
                    f"Eliesen series {lbl} exceeds maximum timepoints ({MAX_TIMEPOINTS_PER_SERIES})"
                )
            side_map[t_val] = val
        else:
            raise InputError(f"Unexpected unit_role in Eliesen CSV: {role!r}")

    series_out: list[dict[str, object]] = []
    for label in sorted(by_label):
        m_map = by_label[label].get("maternal", {})
        f_map = by_label[label].get("fetal", {})
        times_sorted = sorted(set(m_map) | set(f_map))
        series_out.append({
            "study": "eliesen_2024_tofacitinib",
            "label": label,
            "unit": "nM",
            "times_min": times_sorted,
            "c_maternal": [m_map.get(t) for t in times_sorted],
            "c_fetal": [f_map.get(t) for t in times_sorted],
        })

    ctrl_ts = sorted(control_pts)
    if len(ctrl_ts) < 3:
        raise InputError(
            f"Insufficient numeric no-placenta system-control points in Eliesen CSV ({len(ctrl_ts)} < 3)"
        )
    if not series_out:
        raise InputError("Eliesen CSV contains no placenta_perfusion series")
    ctrl_vals = [control_pts[t] for t in ctrl_ts]
    control_summary: dict[str, object] = {
        "n_points": len(ctrl_ts),
        "times_min": ctrl_ts,
        "values_nM": ctrl_vals,
        "first_nM": ctrl_vals[0] if ctrl_vals else None,
        "last_nM": ctrl_vals[-1] if ctrl_vals else None,
        "not_assessed_rows_preserved": not_assessed_count,
    }
    return EliesenPerfusionData(raw=raw, series=series_out, control_summary=control_summary)


def load_mandelbrot_perfusion_csv(
    csv_path: Path,
    *,
    repo_root: Path | None = None,
    root_hint: bool = False,
    require_antipyrine: bool = False,
    allow_optional_dtg_status: bool = False,
    max_rows: int = 2_000,
) -> MandelbrotPerfusionData:
    """Load and strictly validate Mandelbrot 2019 S1 closed-circuit perfusion CSV.

    Parameters
    ----------
    require_antipyrine:
        When True, require ``antipyrine_maternal_mg_l_value_numeric`` and
        ``antipyrine_fetal_mg_l_value_numeric`` and populate ``ap_maternal`` /
        ``ap_fetal`` on each returned series (used by Benchmark 2A placental
        transport). When False (used by Module 3B state estimation), antipyrine
        columns are not read and DTG status columns are required.
    allow_optional_dtg_status:
        When True, require explicit ``dtg_*_measurement_status`` columns and
        treat ``source_blank``, ``not_assessed``, and ``reported_text`` entries
        as ``None`` instead of failing numeric parsing. When False alongside
        ``require_antipyrine=True``, DTG status columns are projected as optional
        (supporting minimal synthetic fixtures that omit status metadata); rows
        without status columns default to ``"reported_numeric"`` and still undergo
        strict finite-float parsing, while any present non-numeric status fails.
    """
    required = {
        "perfusion_label",
        "measurement_time_min_numeric",
        "dtg_maternal_ng_ml_value_numeric",
        "dtg_fetal_ng_ml_value_numeric",
    }
    if require_antipyrine:
        required |= {
            "antipyrine_maternal_mg_l_value_numeric",
            "antipyrine_fetal_mg_l_value_numeric",
        }
    status_cols = {
        "dtg_maternal_ng_ml_measurement_status",
        "dtg_fetal_ng_ml_measurement_status",
    }
    optional_cols: set[str] | None = None
    if allow_optional_dtg_status or not require_antipyrine:
        required |= status_cols
    else:
        optional_cols = status_cols
    raw, rows = read_bounded_csv_rows(
        Path(csv_path),
        "Mandelbrot 2019 S1 CSV",
        required,
        optional_cols=optional_cols,
        max_rows=max_rows,
        repo_root=repo_root,
        root_hint=root_hint,
    )
    by_label: dict[str, dict[float, dict[str, float | None]]] = {}
    for row in rows:
        lbl = (row.get("perfusion_label") or "").strip()
        if not lbl:
            raise InputError("Blank perfusion_label in Mandelbrot CSV")
        t_raw = (row.get("measurement_time_min_numeric") or "").strip()
        if not t_raw:
            raise InputError(f"Blank measurement_time_min_numeric in Mandelbrot CSV for {lbl!r}")
        t_val = parse_finite_float(t_raw, "measurement_time_min_numeric")

        if "dtg_maternal_ng_ml_measurement_status" in row:
            m_status = (row.get("dtg_maternal_ng_ml_measurement_status") or "").strip()
        else:
            m_status = "reported_numeric"
        if "dtg_fetal_ng_ml_measurement_status" in row:
            f_status = (row.get("dtg_fetal_ng_ml_measurement_status") or "").strip()
        else:
            f_status = "reported_numeric"
        if m_status == "reported_numeric":
            c_m: float | None = parse_finite_float(
                row.get("dtg_maternal_ng_ml_value_numeric", ""), "dtg_maternal_ng_ml"
            )
        elif allow_optional_dtg_status and m_status in _MANDELBROT_OPTIONAL_STATUSES:
            c_m = None
        else:
            raise InputError(f"Unexpected DTG maternal status in Mandelbrot CSV: {m_status!r}")

        if f_status == "reported_numeric":
            c_f: float | None = parse_finite_float(
                row.get("dtg_fetal_ng_ml_value_numeric", ""), "dtg_fetal_ng_ml"
            )
        elif allow_optional_dtg_status and f_status in _MANDELBROT_OPTIONAL_STATUSES:
            c_f = None
        else:
            raise InputError(f"Unexpected DTG fetal status in Mandelbrot CSV: {f_status!r}")

        entry: dict[str, float | None] = {"c_m": c_m, "c_f": c_f}
        if require_antipyrine:
            ap_m = parse_finite_float(
                row.get("antipyrine_maternal_mg_l_value_numeric", ""), "ap_maternal_mg_l"
            )
            ap_f_raw = (row.get("antipyrine_fetal_mg_l_value_numeric") or "").strip()
            ap_f = parse_finite_float(ap_f_raw, "ap_fetal_mg_l") if ap_f_raw else None
            entry["ap_m"] = ap_m
            entry["ap_f"] = ap_f

        if lbl not in by_label and len(by_label) >= MAX_SERIES:
            raise InputError(f"Mandelbrot CSV exceeds maximum placenta series ({MAX_SERIES})")
        p_map = by_label.setdefault(lbl, {})
        if t_val in p_map:
            raise InputError(f"Duplicate timestamp in Mandelbrot CSV: {lbl} at t={t_val}")
        if len(p_map) >= MAX_TIMEPOINTS_PER_SERIES:
            raise InputError(
                f"Mandelbrot series {lbl} exceeds maximum timepoints ({MAX_TIMEPOINTS_PER_SERIES})"
            )
        p_map[t_val] = entry

    series_out: list[dict[str, object]] = []
    for label in sorted(by_label):
        times_sorted = sorted(by_label[label])
        rec: dict[str, object] = {
            "study": "mandelbrot_2019_dolutegravir",
            "label": label,
            "unit": "ng/mL",
            "times_min": times_sorted,
            "c_maternal": [by_label[label][t]["c_m"] for t in times_sorted],
            "c_fetal": [by_label[label][t]["c_f"] for t in times_sorted],
        }
        if require_antipyrine:
            rec["ap_maternal"] = [by_label[label][t]["ap_m"] for t in times_sorted]
            rec["ap_fetal"] = [by_label[label][t]["ap_f"] for t in times_sorted]
        series_out.append(rec)
    if not series_out:
        raise InputError("Mandelbrot CSV contains no placenta series")
    return MandelbrotPerfusionData(raw=raw, series=series_out)


def load_mathiesen_perfusion_csv(
    csv_path: Path,
    *,
    max_rows: int = MAX_CSV_ROWS,
) -> MathiesenPerfusionData:
    """Load and strictly validate Mathiesen 2020 ``cell_observations.csv`` (without requiring ``source_ok_hours``)."""
    required = {
        "analyte",
        "compartment",
        "time_min",
        "perfusion_id",
        "antagonist",
        "window_status",
        "value_nM",
    }
    raw, rows = read_bounded_csv_rows(
        Path(csv_path),
        "Mathiesen cell_observations CSV",
        required,
        max_rows=max_rows,
    )

    grouped: dict[tuple[str, str], dict[str, dict[float, float]]] = {}
    antagonist_by_run: dict[str, str] = {}
    window_status_counts: dict[str, int] = {}
    within_ok_total_rows = 0
    within_ok_blank_cells = 0
    within_ok_numeric_rows = 0
    unmodeled_analyte_counts: dict[str, int] = {}
    modeled_numeric_rows = 0

    for row in rows:
        ws = (row.get("window_status") or "").strip()
        window_status_counts[ws] = window_status_counts.get(ws, 0) + 1
        if ws != "within_source_reported_ok_duration":
            continue
        within_ok_total_rows += 1
        comp = (row.get("compartment") or "").strip().lower()
        if comp not in {"maternal", "fetal"}:
            raise InputError(f"Unexpected compartment in Mathiesen CSV: {comp!r}")
        pid = (row.get("perfusion_id") or "").strip()
        antag = (row.get("antagonist") or "").strip()
        if not pid:
            raise InputError("Blank perfusion_id in Mathiesen CSV")
        if pid in antagonist_by_run and antagonist_by_run[pid] != antag:
            raise InputError(
                f"Conflicting antagonist labels for Mathiesen perfusion_id {pid!r}: "
                f"{antagonist_by_run[pid]!r} vs {antag!r}"
            )
        antagonist_by_run[pid] = antag
        if len(antagonist_by_run) > MAX_SERIES:
            raise InputError(f"Mathiesen CSV exceeds maximum runs ({MAX_SERIES})")
        t_raw = (row.get("time_min") or "").strip()
        v_raw = (row.get("value_nM") or "").strip()
        if not t_raw or not v_raw:
            within_ok_blank_cells += 1
            continue
        within_ok_numeric_rows += 1
        t_val = parse_finite_float(t_raw, "time_min")
        val = parse_finite_float(v_raw, "value_nM")
        an = (row.get("analyte") or "").strip()
        if an not in MATHIESEN_MODELED_ANALYTES:
            unmodeled_analyte_counts[an] = unmodeled_analyte_counts.get(an, 0) + 1
            continue
        modeled_numeric_rows += 1
        c_map = grouped.setdefault((an, pid), {}).setdefault(comp, {})
        if t_val in c_map:
            raise InputError(
                f"Duplicate timestamp in Mathiesen CSV: {an} / run-{pid} / {comp} at t={t_val}"
            )
        if len(c_map) >= MAX_TIMEPOINTS_PER_SERIES:
            raise InputError(
                f"Mathiesen series {an} run-{pid} exceeds maximum timepoints ({MAX_TIMEPOINTS_PER_SERIES})"
            )
        c_map[t_val] = val

    runs_by_analyte: dict[str, list[dict[str, object]]] = {
        an: [] for an in MATHIESEN_MODELED_ANALYTES
    }
    excluded_runs: list[dict[str, object]] = []
    fitted_paired_cells = 0
    unpaired_cells_dropped = 0
    excluded_run_cells_dropped = 0

    for analyte in MATHIESEN_MODELED_ANALYTES:
        run_ids = sorted(
            (pid for (an, pid) in grouped if an == analyte),
            key=_sort_perfusion_id_key,
        )
        for pid in run_ids:
            comps = grouped[(analyte, pid)]
            m_map = comps.get("maternal", {})
            f_map = comps.get("fetal", {})
            ts = sorted(set(m_map) & set(f_map))
            n_unpaired = len(set(m_map) - set(f_map)) + len(set(f_map) - set(m_map))
            if len(ts) < 5:
                excluded_run_cells_dropped += len(m_map) + len(f_map)
                excluded_runs.append({
                    "analyte": analyte,
                    "perfusion_id": pid,
                    "antagonist": antagonist_by_run.get(pid, "unknown"),
                    "n_paired_points": len(ts),
                    "n_paired_timepoints": len(ts),
                    "n_total_numeric_cells": len(m_map) + len(f_map),
                    "reason": "fewer_than_5_paired_timepoints",
                })
                continue
            unpaired_cells_dropped += n_unpaired
            fitted_paired_cells += 2 * len(ts)
            runs_by_analyte[analyte].append({
                "analyte": analyte,
                "perfusion_id": pid,
                "antagonist": antagonist_by_run.get(pid, "unknown"),
                "times_min": ts,
                "c_maternal": [m_map[t] for t in ts],
                "c_fetal": [f_map[t] for t in ts],
                "n_unpaired": n_unpaired,
            })

    if sum(len(runs) for runs in runs_by_analyte.values()) == 0:
        raise InputError(
            "Mathiesen CSV contained zero valid within-OK paired Cortisol/Tryptophan runs"
        )

    row_filter_counts: dict[str, int] = {
        "total_csv_rows": len(rows),
        "outside_ok_window_rows": len(rows) - within_ok_total_rows,
        "within_ok_total_rows": within_ok_total_rows,
        "within_ok_blank_cells": within_ok_blank_cells,
        "within_ok_numeric_rows": within_ok_numeric_rows,
        "unmodeled_analyte_numeric_rows": sum(unmodeled_analyte_counts.values()),
        "modeled_analyte_numeric_rows": modeled_numeric_rows,
        "excluded_run_cells_dropped": excluded_run_cells_dropped,
        "unpaired_cells_dropped": unpaired_cells_dropped,
        "fitted_paired_cells": fitted_paired_cells,
    }
    return MathiesenPerfusionData(
        raw=raw,
        runs_by_analyte=runs_by_analyte,
        excluded_runs=excluded_runs,
        row_filter_counts=row_filter_counts,
        window_status_counts=window_status_counts,
        unmodeled_analyte_counts=unmodeled_analyte_counts,
    )
