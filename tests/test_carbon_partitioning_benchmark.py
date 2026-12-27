"""Tests for Wave C Module 2B: 13C carbon-partitioning & flux-identifiability benchmark."""

from __future__ import annotations

import contextlib
import copy
import csv
import hashlib
import importlib
import io
import json
import math
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
import warnings
import zipfile
from pathlib import Path

from local_evidence import requires_local_evidence
import wombmodels.physics as pkg
from wombmodels.artifacts import (
    DIMENSIONAL_BUNDLE_KINDS,
    EMPIRICAL_BENCHMARK_BUNDLE_KINDS,
    InputError,
    SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS,
    VerificationGateError,
)
from wombmodels.benchmarks import _io
from wombmodels.benchmarks import carbon_partitioning_audit as cpa
from wombmodels.benchmarks._io import neutralize_csv_formula, sanitize_md_inline
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verification_receipt,
    verify_bundle,
)
from wombmodels.cli import main as cli_main
from wombmodels.physics import metabolic_partitioning as mp

REPO_ROOT = Path(__file__).resolve().parents[1]
FIG2_XLSX = REPO_ROOT / "artifacts" / "midgestation-frontier-2026-10-09" / "solmonson-source-fig2.xlsx"
EDFIG5_XLSX = REPO_ROOT / "artifacts" / "midgestation-frontier-2026-10-09" / "solmonson-source-edfig5.xlsx"

try:
    from tests.host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak
except ModuleNotFoundError:
    from host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak


def _build_synthetic_xlsx_bytes(
    sheet_xml: str,
    *,
    sheet_xml_bytes: bytes | None = None,
    sheet_name: str = "Sheet1",
    rel_target: str = "worksheets/sheet1.xml",
    extra_sheets: list[tuple[str, str, str]] | None = None,
    extra_members: dict[str, bytes] | None = None,
    shared_strings_xml: str | None = None,
    workbook_xml_prefix: str = "",
) -> bytes:
    """Build a minimal valid (or deliberately adversarial) in-memory OOXML .xlsx archive."""
    sheet_entries = f'<sheet name="{sheet_name}" sheetId="1" r:id="rId1"/>'
    rel_entries = (
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="{rel_target}"/>'
    )
    for idx, (extra_name, extra_target, _extra_xml) in enumerate(extra_sheets or (), start=2):
        sheet_entries += f'<sheet name="{extra_name}" sheetId="{idx}" r:id="rId{idx}"/>'
        rel_entries += (
            f'<Relationship Id="rId{idx}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="{extra_target}"/>'
        )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        + workbook_xml_prefix
        + '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{sheet_entries}</sheets>"
        "</workbook>"
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{rel_entries}"
        "</Relationships>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", wb_xml.encode("utf-8"))
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml.encode("utf-8"))
        if shared_strings_xml is not None:
            zf.writestr("xl/sharedStrings.xml", shared_strings_xml.encode("utf-8"))
        if not rel_target.startswith("..") and not rel_target.startswith("/"):
            zf.writestr(f"xl/{rel_target}", sheet_xml_bytes if sheet_xml_bytes is not None else sheet_xml.encode("utf-8"))
        for _extra_name, extra_target, extra_xml in extra_sheets or ():
            if not extra_target.startswith("..") and not extra_target.startswith("/"):
                zf.writestr(f"xl/{extra_target}", extra_xml.encode("utf-8"))
        if extra_members:
            for mname, mbytes in extra_members.items():
                zf.writestr(mname, mbytes)
    return buf.getvalue()


class MetabolicPartitioningPhysicsTests(unittest.TestCase):
    """Unit tests for 16-state TCA isotopomer physics, ODEs, G6P/PPP, and 5 theorems."""

    def test_tca_exact_first_turn_second_turn_closed_loop_and_orbit_equivalence(self) -> None:
        pyr = (0.72, 0.06, 0.05, 0.17)
        # 1. Exact first-turn match (unlabeled OAA: phi_unlab_oaa=1.0, phi_pc=0.0)
        r_ft = mp.TcaFluxRatios(alpha_pdh=0.65, phi_pc=0.0, phi_unlab_oaa=1.0, phi_gln=0.20, phi_post_akg=0.15)
        sol_ft = mp.solve_tca_steady_state(pyr, r_ft)
        ana_ft = mp.solve_tca_first_turn_analytic(pyr, alpha_pdh=0.65, phi_gln=0.20, phi_post_akg=0.15)
        self.assertLess(sol_ft["max_sum_error"], 1e-14)
        for metab in ("citrate", "glutamate", "succinate", "malate"):
            for a, b in zip(sol_ft["mids"][metab], ana_ft[metab]):
                self.assertAlmostEqual(a, b, places=15)

        # 2. Closed-loop stationary-row replacement (rho == 1.0) across alpha_pdh in {0, 0.5, 1}
        for alpha in (0.0, 0.5, 1.0):
            r_cl = mp.TcaFluxRatios(alpha_pdh=alpha, phi_pc=0.0, phi_unlab_oaa=0.0, phi_gln=0.0, phi_post_akg=0.0)
            sol_cl = mp.solve_tca_steady_state((0.0, 0.0, 0.0, 1.0), r_cl)
            self.assertTrue(sol_cl["stationary_row_replaced"])
            self.assertLess(sol_cl["max_sum_error"], 1e-14)
            if alpha == 0.0:
                self.assertAlmostEqual(sol_cl["mids"]["citrate"][0], 1.0, places=14)
            elif alpha == 1.0:
                # Pure [U-13C]AcCoA closed loop converges to fully labeled OAA (m+4) & Citrate (m+6)
                self.assertAlmostEqual(sol_cl["mids"]["malate"][4], 1.0, places=14)
                self.assertAlmostEqual(sol_cl["mids"]["citrate"][6], 1.0, places=14)

        # 3. 10-orbit palindromic symmetry reduction reproduces 16-state to < 1e-15
        r_gen = mp.TcaFluxRatios(alpha_pdh=0.68, phi_pc=0.16, phi_unlab_oaa=0.12, phi_gln=0.22, phi_post_akg=0.15)
        sol16 = mp.solve_tca_steady_state(pyr, r_gen, pc_oaa_scrambling=0.5)
        obs_keys = ("citrate", "glutamate", "succinate", "malate")
        x_pyr = mp.pyruvate_mid_to_positional(pyr)
        x_pc = mp._build_oaa_pc_vector(x_pyr, 0.0, 0.5)
        x_pc_orb = tuple(sum(x_pc[s] for s in orb) for orb in mp._SYM_ORBITS)
        kern10 = mp._build_tca_fast_kernel(x_pyr, x_pc, x_oaa_pc_orbit=x_pc_orb)
        v10 = mp._eval_tca_kernel(kern10, 0.68, 0.16, 0.12, 0.22, 0.15, obs_keys)
        v16 = mp._flatten_mids(sol16["mids"], obs_keys)
        self.assertLess(max(abs(a - b) for a, b in zip(v10, v16)), 1e-14)

        # 4. Asymmetric PC path (pc_oaa_scrambling=0.0) & labeled CO2 produce distinct Glu m+3
        sol_scram = mp.solve_tca_steady_state((0.0, 0.0, 0.0, 1.0), r_gen, pc_oaa_scrambling=0.5)
        sol_unscram = mp.solve_tca_steady_state((0.0, 0.0, 0.0, 1.0), r_gen, pc_oaa_scrambling=0.0)
        self.assertGreater(sol_scram["mids"]["glutamate"][3], sol_unscram["mids"]["glutamate"][3])
        sol_co2 = mp.solve_tca_steady_state((0.0, 0.0, 0.0, 1.0), r_gen, co2_labeled_frac=0.5)
        self.assertGreater(sol_co2["mids"]["malate"][4], sol_scram["mids"]["malate"][4])

        # 5. Exact analytical Jacobian matches central finite differences (< 1e-9) on both 10-orbit & 16-state
        eps = 1e-6
        for scram in (0.5, 0.0):
            xp_j = mp.pyruvate_mid_to_positional(pyr)
            xpc_j = mp._build_oaa_pc_vector(xp_j, 0.1, scram)
            xorb_j = tuple(sum(xpc_j[s] for s in orb) for orb in mp._SYM_ORBITS) if scram == 0.5 else None
            kern_j = mp._build_tca_fast_kernel(xp_j, xpc_j, x_oaa_pc_orbit=xorb_j)
            th_j = [0.68, 0.16, 0.12, 0.22, 0.15]
            base_j, j_ana = mp._eval_tca_kernel_and_jacobian(kern_j, *th_j, obs_keys, [0, 1, 2, 3, 4])
            for pj in range(5):
                tp, tm = list(th_j), list(th_j)
                tp[pj] += eps
                tm[pj] -= eps
                vp = mp._eval_tca_kernel(kern_j, *tp, obs_keys)
                vm = mp._eval_tca_kernel(kern_j, *tm, obs_keys)
                max_j_err = max(abs((vp[i] - vm[i]) / (2.0 * eps) - j_ana[pj][i]) for i in range(len(base_j)))
                self.assertLess(max_j_err, 1e-9)

    def test_three_compartment_ode_matches_rk4_including_coinciding_rates(self) -> None:
        def _rk4_end(kb: float, kbp: float, kpe: float, t_end: float = 120.0, dt: float = 0.05) -> tuple[float, float, float]:
            ei, gbp, gpe = 0.35, 0.90, 0.95
            s = (0.0, 0.0, 0.0)
            steps = int(round(t_end / dt))
            for _ in range(steps):
                k1 = (kb * (ei - s[0]), kbp * (gbp * s[0] - s[1]), kpe * (gpe * s[1] - s[2]))
                s2 = (s[0] + 0.5 * dt * k1[0], s[1] + 0.5 * dt * k1[1], s[2] + 0.5 * dt * k1[2])
                k2 = (kb * (ei - s2[0]), kbp * (gbp * s2[0] - s2[1]), kpe * (gpe * s2[1] - s2[2]))
                s3 = (s[0] + 0.5 * dt * k2[0], s[1] + 0.5 * dt * k2[1], s[2] + 0.5 * dt * k2[2])
                k3 = (kb * (ei - s3[0]), kbp * (gbp * s3[0] - s3[1]), kpe * (gpe * s3[1] - s3[2]))
                s4 = (s[0] + dt * k3[0], s[1] + dt * k3[1], s[2] + dt * k3[2])
                k4 = (kb * (ei - s4[0]), kbp * (gbp * s4[0] - s4[1]), kpe * (gpe * s4[1] - s4[2]))
                s = tuple(s[i] + (dt / 6.0) * (k1[i] + 2.0 * k2[i] + 2.0 * k3[i] + k4[i]) for i in range(3))
            return s

        for rates in (
            (0.05, 0.03, 0.02),
            (0.04, 0.04, 0.02),
            (0.05, 0.03, 0.03),
            (0.04, 0.04 + 1e-9, 0.04 - 1e-9),
            (0.035, 0.035, 0.035),
        ):
            ref = _rk4_end(*rates)
            ana = mp.eval_three_compartment_transfer(
                [0.0, 120.0],
                e_inf=0.35,
                k_b=rates[0],
                k_bp=rates[1],
                gamma_bp=0.90,
                k_pe=rates[2],
                gamma_pe=0.95,
            )
            self.assertEqual(ana["blood"][0], 0.0)
            self.assertEqual(ana["placenta"][0], 0.0)
            self.assertEqual(ana["embryo"][0], 0.0)
            err = max(
                abs(ref[0] - ana["blood"][1]),
                abs(ref[1] - ana["placenta"][1]),
                abs(ref[2] - ana["embryo"][1]),
            )
            self.assertLess(err, 1e-10)

    def test_g6p_shuffling_ppp_routing_and_input_validation_guards(self) -> None:
        g6p = mp.decompose_g6p_shuffling(
            (0.60, 0.02, 0.01, 0.02, 0.01, 0.02, 0.32),
            (0.75, 0.01, 0.02, 0.03, 0.05, 0.02, 0.12),
        )
        self.assertAlmostEqual(g6p["f_hk"], 0.12 / 0.32, places=12)
        self.assertTrue(g6p["g6p_m4_gt_m3"])
        self.assertAlmostEqual(g6p["fraction_sum"], 1.0, places=12)

        ppp = mp.analyze_ppp_purine_routing(
            (0.60, 0.02, 0.01, 0.02, 0.01, 0.02, 0.32),
            (0.85, 0.01, 0.02, 0.01, 0.01, 0.10),
            {"IMP": (0.80, 0.01, 0.02, 0.01, 0.01, 0.11, 0.02, 0.01, 0.01, 0.0, 0.0)},
        )
        self.assertAlmostEqual(ppp["r5p_m5_over_labeled"], 0.10 / 0.15, places=12)
        self.assertAlmostEqual(ppp["purines"]["IMP"]["gt_m5_ring_excess_fraction"], 0.04, places=12)

        # Invalid inputs fail closed
        with self.assertRaises(InputError):
            mp.TcaFluxRatios(0.5, 0.6, 0.5, 0.1, 0.1).validate()
        with self.assertRaises(InputError):
            mp.TcaFluxRatios(True, 0.1, 0.1, 0.1, 0.1).validate()  # type: ignore[arg-type]
        with self.assertRaises(InputError):
            mp.validate_mid((0.5, 0.1, 0.1, 0.1), 4, "bad_sum")
        with self.assertRaises(InputError):
            mp.validate_mid((1.0, -0.05, 0.02, 0.03), 4, "neg_mid")
        with self.assertRaises(InputError):
            mp.eval_three_compartment_transfer([0.0, 30.0], e_inf=0.3, k_b=0.0, k_bp=0.04, gamma_bp=0.9, k_pe=0.03, gamma_pe=0.9)

    def test_three_compartment_large_rate_time_arguments_stay_finite(self) -> None:
        # Equal rates keep z == 0; distinct rates drive the far-exponent divided-difference branches.
        cases = (
            ((0.5, 1.0, 100.0), 1e6),
            ((60.0, 100.0, 50.0), 60.0),
            ((0.5, 0.5, 0.5), 60.0),
            ((1.0, 1.0, 1.0), 1e6),
            ((100.0, 100.0, 100.0), 1e6),
        )
        for rates, t_max in cases:
            with self.subTest(rates=rates, t_max=t_max):
                traj = mp.eval_three_compartment_transfer(
                    [0.0, t_max / 2.0, t_max],
                    e_inf=0.35,
                    k_b=rates[0],
                    k_bp=rates[1],
                    gamma_bp=0.9,
                    k_pe=rates[2],
                    gamma_pe=0.95,
                )
                self.assertEqual(set(traj), {"blood", "placenta", "embryo"})
                for values in traj.values():
                    for value in values:
                        self.assertTrue(math.isfinite(value))
                        self.assertGreaterEqual(value, 0.0)
                        self.assertLessEqual(value, 1.5)

        # Direct helper branches: |z| > 700 short path, repeated-argument scaled paths, exp(800).
        # The positive-argument calls legitimately exceed float max and must yield +inf, not raise/NaN.
        self.assertTrue(math.isfinite(mp._dd1_exp(-3600.0, -6000.0)))
        self.assertEqual(mp._dd2_exp(0.0, 0.0, 1000.0), math.inf)
        self.assertEqual(mp._dd2_exp(0.0, 1000.0, 1000.0), math.inf)
        self.assertEqual(mp._dd1_exp(800.0, 800.0), math.inf)

        # exp(705) is still representable while exp(1500) overflows even after the
        # 1e304 mantissa rescale; only the OverflowError branch keeps 1500 as +inf.
        self.assertTrue(math.isfinite(mp._dd2_exp(705.0, 705.0, 705.0)))
        self.assertTrue(math.isinf(mp._dd2_exp(1500.0, 1500.0, 1500.0)))

    def test_package_math_shim_resolves_the_stdlib_module(self) -> None:
        namespace: dict[str, object] = {}
        exec("from wombmodels.physics import metabolic_partitioning as _mp, math as _m", namespace)
        self.assertIs(namespace["_m"], math)
        self.assertIs(namespace["_mp"], mp)
        self.assertIs(pkg.math, math)
        self.assertIs(sys.modules.get("wombmodels.physics.math"), math)
        self.assertIs(importlib.import_module("wombmodels.physics.math"), math)

    def test_bundle_kind_registration_is_empirical_dimensional_not_dimensionless(self) -> None:
        kind = cpa.RESULT_KIND
        self.assertEqual(kind, "dimensional_carbon_partitioning_benchmark")
        self.assertIn(kind, EMPIRICAL_BENCHMARK_BUNDLE_KINDS)
        self.assertIn(kind, DIMENSIONAL_BUNDLE_KINDS)
        self.assertIn(kind, KNOWN_BUNDLE_KINDS)
        self.assertNotIn(kind, DIMENSIONLESS_BUNDLE_KINDS)
        self.assertNotIn(kind, SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS)


class SafeOoxmlReaderSecurityTests(unittest.TestCase):
    """Fail-closed OOXML reader security, DoS, DTD, and shared-formula-follower tests."""

    def test_shared_formula_follower_rejected_fail_closed_in_raw_cells_and_audited_read_only(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>"
            '<row r="1">'
            '<c r="A1"><v>0.25</v></c>'
            '<c r="B1"><f t="shared" ref="B1:C1" si="0">A1*2</f><v>0.50</v></c>'
            '<c r="C1"><f t="shared" si="0"/><v>0.50</v></c>'
            "</row>"
            "</sheetData></worksheet>"
        )
        raw_xlsx = _build_synthetic_xlsx_bytes(sheet_xml)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "shared_formula.xlsx"
            p.write_bytes(raw_xlsx)
            _, sheets = cpa.read_safe_ooxml_workbook(p, "synthetic shared formula workbook")
            sh = sheets["Sheet1"]
            # Raw cell A1 passes
            self.assertAlmostEqual(cpa._require_raw_float(sh, 1, 1, "raw A1"), 0.25, places=12)
            # Shared master B1 fails closed
            with self.assertRaises(InputError):
                cpa._require_raw_float(sh, 2, 1, "master B1")
            # Shared follower C1 (where f.text is None!) ALSO fails closed!
            self.assertTrue(sh.cells[(3, 1)].has_formula)
            self.assertIsNone(sh.cells[(3, 1)].formula_text)
            with self.assertRaises(InputError):
                cpa._require_raw_float(sh, 3, 1, "follower C1")
            # Read-only formula audit tracks 1 master + 1 follower without executing formulas
            audit = cpa._audit_formula_region(sh, 1, 1)
            self.assertEqual(audit["total_formula_cells"], 2)
            self.assertEqual(audit["shared_formula_masters"], 1)
            self.assertEqual(audit["shared_formula_followers"], 1)
            self.assertFalse(audit["formulas_executed"])

    def test_wrapped_cell_inside_extlst_parses_both_cells(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><extLst><ext><c r="A1"><v>1.5</v></c></ext></extLst>'
            '<c r="A2"><v>2.5</v></c></row></sheetData></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "wrapped_cell.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "wrapped cell")
        cells = sheets["Sheet1"].cells
        self.assertEqual(len(cells), 2)
        self.assertEqual(cells[(1, 1)].value, 1.5)
        self.assertEqual(cells[(1, 2)].value, 2.5)

    def test_nested_cell_wrapper_keeps_inner_and_outer_cells(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>1</v><is><r><t>a</t></r><r><t>c</t></r></is>'
            '<x><c r="Z9"><f>1+1</f><v>9</v><is><r><t>b</t></r></is></c></x></c>'
            '<c r="B1"><v>2</v></c></row></sheetData></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "nested_cell.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "nested cell")
        cells = sheets["Sheet1"].cells
        self.assertEqual(len(cells), 3)
        # An untyped direct <is> does not override the direct <v>, so the numeric
        # values stay; the inner cell keeps its own formula metadata and the
        # descendant <f> marks the outer A1 without supplying its text.
        self.assertEqual(cells[(1, 1)].value, 1.0)
        self.assertTrue(cells[(1, 1)].has_formula)
        self.assertIsNone(cells[(1, 1)].formula_text)
        self.assertIsNone(cells[(1, 1)].formula_type)
        self.assertIsNone(cells[(1, 1)].formula_si)
        self.assertIsNone(cells[(1, 1)].formula_ref)
        self.assertEqual(cells[(26, 9)].value, 9.0)
        self.assertTrue(cells[(26, 9)].has_formula)
        self.assertEqual(cells[(26, 9)].formula_text, "1+1")
        self.assertEqual(cells[(2, 1)].value, 2.0)
        self.assertFalse(cells[(2, 1)].has_formula)
        self.assertIsNone(cells[(2, 1)].formula_text)

    def test_duplicate_cell_ref_merges_formula_and_keeps_last_present_value(self) -> None:
        base = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        )
        cases = (
            (
                "outer_wrapper_formula",
                '<c r="A1"><v>7</v><x><c r="A1"><f>1+1</f><v>2</v></c></x></c>',
                (1, 1),
                7.0,
                True,
                "1+1",
            ),
            (
                "nested_solo_value",
                '<c r="A1"><x><c r="A1"><v>9</v></c></x></c>',
                (1, 1),
                9.0,
                False,
                None,
            ),
            (
                "empty_sibling",
                '<c r="B1"><v>5</v></c><c r="B1"/>',
                (2, 1),
                5.0,
                False,
                None,
            ),
            (
                "formula_then_empty_sibling",
                '<c r="B1"><f>1+1</f><v>2</v></c><c r="B1"/>',
                (2, 1),
                2.0,
                True,
                "1+1",
            ),
        )
        for label, row_xml, key, value, has_formula, formula_text in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as td:
                workbook = Path(td) / f"duplicate_ref_{label}.xlsx"
                workbook.write_bytes(
                    _build_synthetic_xlsx_bytes(
                        base + f'<sheetData><row r="1">{row_xml}</row></sheetData></worksheet>'
                    )
                )
                _, sheets = cpa.read_safe_ooxml_workbook(workbook, f"duplicate ref {label}")
                cells = sheets["Sheet1"].cells
                self.assertEqual(len(cells), 1)
                # The merge keeps the last present value: a duplicate end without its
                # own value leaves the earlier value, formula presence is OR-ed so it
                # survives an empty sibling, and the first formula metadata always wins.
                self.assertEqual(cells[key].value, value)
                self.assertIs(cells[key].has_formula, has_formula)
                self.assertEqual(cells[key].formula_text, formula_text)
                if not has_formula:
                    self.assertIsNone(cells[key].formula_type)
                    self.assertIsNone(cells[key].formula_si)
                    self.assertIsNone(cells[key].formula_ref)

    def test_duplicate_cell_ref_later_formula_keeps_earlier_value_and_metadata(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="C1"><f t="shared" si="0" ref="C1:D1">1+1</f>'
            '<x><c r="C1"><v>2</v></c></x></c></row></sheetData></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "reverse_metadata.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "reverse metadata")
        cells = sheets["Sheet1"].cells
        self.assertEqual(len(cells), 1)
        # The metadata-free inner duplicate ends first; the wrapping formula cell
        # merges into it and its absent value keeps the earlier present 2.0.
        self.assertEqual(cells[(3, 1)].value, 2.0)
        self.assertTrue(cells[(3, 1)].has_formula)
        self.assertEqual(cells[(3, 1)].formula_text, "1+1")
        self.assertEqual(cells[(3, 1)].formula_type, "shared")
        self.assertEqual(cells[(3, 1)].formula_si, "0")
        self.assertEqual(cells[(3, 1)].formula_ref, "C1:D1")

    def test_duplicate_cell_ref_keeps_first_formula_metadata_and_last_value(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1">'
            '<c r="C1"><f t="shared" si="0" ref="C1:D1">1+1</f><v>2</v></c>'
            '<c r="C1"><f t="array" ref="C1:C1">9+9</f><v>3</v></c>'
            "</row></sheetData></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "both_metadata.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "both metadata")
        cells = sheets["Sheet1"].cells
        self.assertEqual(len(cells), 1)
        # Both duplicates carry formula metadata, so the later present value wins while
        # every earlier metadata field survives the first-non-None merge.
        self.assertEqual(cells[(3, 1)].value, 3.0)
        self.assertTrue(cells[(3, 1)].has_formula)
        self.assertEqual(cells[(3, 1)].formula_text, "1+1")
        self.assertEqual(cells[(3, 1)].formula_type, "shared")
        self.assertEqual(cells[(3, 1)].formula_si, "0")
        self.assertEqual(cells[(3, 1)].formula_ref, "C1:D1")

    def test_typed_string_and_error_values_and_later_present_str_override_are_preserved(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1">'
            '<c r="D1" t="str"><v>hello</v></c>'
            '<c r="E1" t="e"><v>#N/A</v></c>'
            '<c r="X1"><v>1</v></c><c r="X1" t="str"><v>override</v></c>'
            "</row></sheetData></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "typed_values.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "typed values")
        cells = sheets["Sheet1"].cells
        self.assertEqual(len(cells), 3)
        self.assertEqual(cells[(4, 1)].value, "hello")
        self.assertFalse(cells[(4, 1)].has_formula)
        self.assertEqual(cells[(5, 1)].value, "#N/A")
        self.assertFalse(cells[(5, 1)].has_formula)
        # A later duplicate carrying a present <v> replaces the earlier numeric value.
        self.assertEqual(cells[(24, 1)].value, "override")
        self.assertFalse(cells[(24, 1)].has_formula)

    def test_inline_str_typed_empty_duplicates_keep_value_only_without_is(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1">'
            '<c r="A1"><v>4</v></c><c r="A1" t="inlineStr"/>'
            '<c r="B1"><v>4</v></c><c r="B1" t="inlineStr"><is/></c>'
            '<c r="C1"><v>4</v></c><c r="C1" t="shared"/>'
            '<c r="D1" t="shared"><v>0</v></c>'
            "</row></sheetData></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "typed_empty_inline_str.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "typed empty inline str")
        cells = sheets["Sheet1"].cells
        self.assertEqual(len(cells), 4)
        # A typed empty inlineStr duplicate without <is> carries no value, so the
        # earlier 4.0 stays; an empty <is/> is a present empty string and replaces it.
        self.assertEqual(cells[(1, 1)].value, 4.0)
        self.assertFalse(cells[(1, 1)].has_formula)
        self.assertEqual(cells[(2, 1)].value, "")
        self.assertIsInstance(cells[(2, 1)].value, str)
        self.assertFalse(cells[(2, 1)].has_formula)
        # The symmetric shared-type duplicate without <is> also carries no value and
        # keeps the earlier 4.0, while a standalone shared cell with <v>0</v> falls
        # through to numeric parsing and reads 0.0.
        self.assertEqual(cells[(3, 1)].value, 4.0)
        self.assertFalse(cells[(3, 1)].has_formula)
        self.assertEqual(cells[(4, 1)].value, 0.0)
        self.assertIsInstance(cells[(4, 1)].value, float)
        self.assertFalse(cells[(4, 1)].has_formula)

    def test_typed_empty_duplicates_keep_earlier_value_and_standalone_typed_values_are_none(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1">'
            '<c r="A1"><v>4</v></c><c r="A1" t="str"/><c r="A1" t="e"/>'
            '<c r="B1" t="str"/><c r="C1" t="e"/>'
            "</row></sheetData></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "typed_empty_duplicates.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "typed empty duplicates")
        cells = sheets["Sheet1"].cells
        self.assertEqual(len(cells), 3)
        # A typed empty duplicate end must not replace the earlier value with its
        # type default ("", "#ERR"); both leave the present 4.0 intact.
        self.assertEqual(cells[(1, 1)].value, 4.0)
        self.assertFalse(cells[(1, 1)].has_formula)
        self.assertIsNone(cells[(1, 1)].formula_text)
        # With no earlier value, standalone typed empty str and error cells stay None
        # rather than becoming "" or "#ERR".
        self.assertIsNone(cells[(2, 1)].value)
        self.assertFalse(cells[(2, 1)].has_formula)
        self.assertIsNone(cells[(3, 1)].value)
        self.assertFalse(cells[(3, 1)].has_formula)

    def test_processed_cells_are_detached_at_each_cell_end(self) -> None:
        base = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>"
        )
        cases = (
            (
                "flat",
                '<row r="1"><c r="A1"><v>1</v></c><c r="B1"><v>2</v></c>'
                '<c r="C1"><v>3</v></c></row>',
                3,
            ),
            (
                "nested",
                '<row r="1"><c r="A1"><v>1</v><x><c r="B2"><v>2</v></c></x></c>'
                '<c r="C1"/><c r="D1"><v>3</v></c></row>',
                4,
            ),
        )

        def _observe(workbook: Path, label: str):
            cell_lengths: list[int] = []
            row_lengths: list[int] = []
            sheet_data_lengths: list[int] = []
            real_iterparse = cpa.ET.iterparse
            cell_stack: list[object] = []
            row_stack: list[object] = []
            sheet_data: object | None = None

            def _observe_cells(*args: object, **kwargs: object):
                nonlocal sheet_data
                for event, elem in real_iterparse(*args, **kwargs):
                    tag = elem.tag.rsplit("}", 1)[-1] if isinstance(elem.tag, str) else ""
                    if event == "start" and tag == "c":
                        cell_stack.append(elem)
                    elif event == "end" and cell_stack and elem is cell_stack[-1]:
                        cell_lengths.append(len(elem))
                        cell_stack.pop()
                    elif event == "start" and tag == "row":
                        row_stack.append(elem)
                    elif event == "end" and row_stack and elem is row_stack[-1]:
                        row_lengths.append(len(elem))
                        row_stack.pop()
                    elif event == "start" and tag == "sheetData":
                        sheet_data = elem
                    elif event == "end" and elem is sheet_data:
                        sheet_data_lengths.append(len(elem))
                        sheet_data = None
                    yield event, elem

            with mock.patch.object(cpa.ET, "iterparse", _observe_cells):
                _, sheets = cpa.read_safe_ooxml_workbook(workbook, label)
            return cell_lengths, row_lengths, sheet_data_lengths, sheets

        for label, rows_xml, expected_cells in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as td:
                workbook = Path(td) / f"detached_{label}.xlsx"
                workbook.write_bytes(
                    _build_synthetic_xlsx_bytes(base + rows_xml + "</sheetData></worksheet>")
                )
                cell_lengths, row_lengths, sheet_data_lengths, sheets = _observe(workbook, f"detached cells {label}")
                self.assertEqual(len(cell_lengths), expected_cells)
                self.assertEqual(len(row_lengths), 1)
                for length in cell_lengths:
                    self.assertEqual(length, 0)
                # The inner cell empties its wrapper, direct row children are detached
                # leaving the row empty, and the processed row empties sheetData.
                self.assertEqual(row_lengths, [0])
                self.assertEqual(sheet_data_lengths, [0])
                self.assertEqual(len(sheets["Sheet1"].cells), expected_cells)

    def test_cell_direct_child_values_are_first_wins_and_ignore_nested_values(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1">'
            '<c r="A1"><v>7</v><x><v/></x></c>'
            '<c r="A2"><v>7</v><v/></c>'
            '<c r="A3" t="s"><v>0</v><x><v/></x></c>'
            '<c r="A4"><f>1+1</f><x><f>9+9</f></x><v>2</v></c>'
            '<c r="A5"><x><v>9</v></x><v>7</v></c>'
            '<c r="A6"><x><f>9+9</f></x><f t="shared" si="0" ref="A6:B6">1+1</f><v>2</v></c>'
            '<c r="A7"><f t="shared" si="0" ref="A7:B7">1+1</f><f t="array" ref="A7:A7"/><v>2</v></c>'
            '<c r="A8"><x><f>9+9</f></x><v>3</v></c>'
            "</row></sheetData></worksheet>"
        )
        shared_strings = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>alpha</t></si><si><t>beta</t></si></sst>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "direct_child_values.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml, shared_strings_xml=shared_strings))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "direct child values")
        cells = sheets["Sheet1"].cells
        self.assertEqual(cells[(1, 1)].value, 7.0)
        self.assertFalse(cells[(1, 1)].has_formula)
        self.assertEqual(cells[(1, 2)].value, 7.0)
        self.assertFalse(cells[(1, 2)].has_formula)
        self.assertEqual(cells[(1, 3)].value, "alpha")
        self.assertFalse(cells[(1, 3)].has_formula)
        self.assertTrue(cells[(1, 4)].has_formula)
        self.assertEqual(cells[(1, 4)].formula_text, "1+1")
        self.assertEqual(cells[(1, 4)].value, 2.0)
        # A nested <v> is ignored while the direct <v> wins.
        self.assertEqual(cells[(1, 5)].value, 7.0)
        self.assertFalse(cells[(1, 5)].has_formula)
        self.assertIsNone(cells[(1, 5)].formula_text)
        # A nested <f> marks has_formula but can never supply the metadata.
        self.assertEqual(cells[(1, 6)].value, 2.0)
        self.assertTrue(cells[(1, 6)].has_formula)
        self.assertEqual(cells[(1, 6)].formula_text, "1+1")
        self.assertEqual(cells[(1, 6)].formula_type, "shared")
        self.assertEqual(cells[(1, 6)].formula_si, "0")
        self.assertEqual(cells[(1, 6)].formula_ref, "A6:B6")
        # A second direct formula marker leaves the first formula metadata intact.
        self.assertEqual(cells[(1, 7)].value, 2.0)
        self.assertTrue(cells[(1, 7)].has_formula)
        self.assertEqual(cells[(1, 7)].formula_text, "1+1")
        self.assertEqual(cells[(1, 7)].formula_type, "shared")
        self.assertEqual(cells[(1, 7)].formula_si, "0")
        self.assertEqual(cells[(1, 7)].formula_ref, "A7:B7")
        # A nested <f> alone still marks the cell as a formula cell, so a raw
        # region rejects it even though no formula metadata can be captured.
        self.assertEqual(cells[(1, 8)].value, 3.0)
        self.assertTrue(cells[(1, 8)].has_formula)
        self.assertIsNone(cells[(1, 8)].formula_text)
        self.assertIsNone(cells[(1, 8)].formula_type)
        self.assertIsNone(cells[(1, 8)].formula_si)
        self.assertIsNone(cells[(1, 8)].formula_ref)
        with self.assertRaisesRegex(InputError, "Formula cell rejected"):
            cpa._require_raw_float(sheets["Sheet1"], 1, 8, "nested formula A8")

    def test_ref_less_ancestor_over_formula_cell_is_rejected(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c><x><c r="Z9"><f>1+1</f><v>2</v></c></x></c></row></sheetData></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "ref_less_ancestor.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            # The addressed inner cell commits cleanly, but the descendant <f> marks the
            # ref-less ancestor as a formula cell, so its own end must reject.
            with self.assertRaisesRegex(InputError, "Unaddressed formula cell"):
                cpa.read_safe_ooxml_workbook(workbook, "ref-less ancestor")

    def test_empty_v_on_string_and_error_types_stays_none(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1" t="str"><v/></c><c r="B1" t="e"><v/></c>'
            '<c r="C1" t="s"><v/></c></row>'
            "</sheetData></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "empty_string_error_v.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "empty v")
        for col in (1, 2, 3):
            cell = sheets["Sheet1"].cells[(col, 1)]
            self.assertIsNone(cell.value)
            self.assertFalse(cell.has_formula)
            self.assertIsNone(cell.formula_text)
            self.assertIsNone(cell.formula_type)

    def test_shared_typed_inline_is_joins_runs_under_spaced_namespace_root(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="main ns" xmlns:x="urn:foo bar">'
            "<sheetData><x:marker/>"
            '<row r="1"><c r="A2" t="shared"><is><r><t>ab</t></r><r><t>cd</t></r></is></c></row>'
            "</sheetData></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "shared_inline_is.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "shared inline is")
        cells = sheets["Sheet1"].cells
        self.assertEqual(len(cells), 1)
        self.assertEqual(cells[(1, 2)].value, "abcd")
        self.assertFalse(cells[(1, 2)].has_formula)

    def test_two_row_sheet_parses_both_addresses(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>1.5</v></c></row>'
            '<row r="2"><c r="A2"><v>2.5</v></c></row></sheetData></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "two_rows.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "two rows")
        cells = sheets["Sheet1"].cells
        self.assertEqual(len(cells), 2)
        self.assertIn((1, 1), cells)
        self.assertIn((1, 2), cells)
        self.assertEqual(cells[(1, 1)].value, 1.5)
        self.assertEqual(cells[(1, 2)].value, 2.5)

    def test_cell_cap_rejects_oversized_worksheet(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>1</v></c><c r="B1"><v>2</v></c><c r="C1"><v>3</v></c></row></sheetData>'
            "</worksheet>"
        )
        two_cell_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>1</v></c></row>'
            '<row r="2"><c r="A2"><v>2</v></c></row><row r="3"><c r="A3"/></row></sheetData>'
            "</worksheet>"
        )
        one_cell_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData>'
            "</worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "three_cells.xlsx"
            p.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            with mock.patch.object(cpa, "MAX_XLSX_CELLS", 2):
                with self.assertRaisesRegex(InputError, "cell limit"):
                    cpa.read_safe_ooxml_workbook(p, "cell cap")
            with mock.patch.object(cpa, "MAX_XLSX_CELLS", 3):
                _, sheets = cpa.read_safe_ooxml_workbook(p, "cell cap ok")
            self.assertEqual(len(sheets["Sheet1"].cells), 3)

            # The cap accumulates across selected sheets; both sheets carrying the two value cells
            # plus the empty addressed shell make 6 cells total against this cap.
            over_path = Path(td) / "three_plus_three.xlsx"
            over_path.write_bytes(
                _build_synthetic_xlsx_bytes(
                    two_cell_xml,
                    extra_sheets=[("Sheet2", "worksheets/sheet2.xml", two_cell_xml)],
                )
            )
            with mock.patch.object(cpa, "MAX_XLSX_CELLS", 5):
                with self.assertRaisesRegex(InputError, "cell limit"):
                    cpa.read_safe_ooxml_workbook(over_path, "three plus three")
            ok_path = Path(td) / "three_plus_one.xlsx"
            ok_path.write_bytes(
                _build_synthetic_xlsx_bytes(
                    two_cell_xml,
                    extra_sheets=[("Sheet2", "worksheets/sheet2.xml", one_cell_xml)],
                )
            )
            with mock.patch.object(cpa, "MAX_XLSX_CELLS", 4):
                _, sheets = cpa.read_safe_ooxml_workbook(ok_path, "three plus one")
            self.assertEqual(sum(len(sheet.cells) for sheet in sheets.values()), 4)
            raw_cell = sheets["Sheet1"].cells[(1, 2)]
            self.assertEqual(raw_cell.value, 2.0)
            self.assertFalse(raw_cell.has_formula)
            self.assertIsNone(raw_cell.formula_text)
            self.assertIsNone(raw_cell.formula_type)
            self.assertIsNone(raw_cell.formula_si)
            self.assertIsNone(raw_cell.formula_ref)
            empty_cell = sheets["Sheet1"].cells[(1, 3)]
            self.assertIsNone(empty_cell.value)
            self.assertFalse(empty_cell.has_formula)

    def test_open_cell_depth_cap_boundary(self) -> None:
        self.assertTrue(hasattr(cpa, "MAX_XLSX_CELL_DEPTH"))
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><x><c r="Z9"><x><c r="B2"><v>3</v></c></x></c></x></c>'
            "</row></sheetData></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "cell_depth.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            # A second sheet re-parses the same 3-chain at the exact cap, confirming
            # the open-cell depth is per worksheet rather than accumulated.
            two_sheets = Path(td) / "cell_depth_two_sheets.xlsx"
            two_sheets.write_bytes(
                _build_synthetic_xlsx_bytes(
                    sheet_xml,
                    extra_sheets=[("Sheet2", "worksheets/sheet2.xml", sheet_xml)],
                )
            )
            with mock.patch.object(cpa, "MAX_XLSX_CELL_DEPTH", 2):
                with self.assertRaisesRegex(InputError, r"open cell nesting exceeds 2 levels deep at Sheet1 \(cell depth under"):
                    cpa.read_safe_ooxml_workbook(workbook, "cell depth under")
            with mock.patch.object(cpa, "MAX_XLSX_CELL_DEPTH", 3):
                _, sheets = cpa.read_safe_ooxml_workbook(two_sheets, "cell depth ok")
            for sheet in sheets.values():
                self.assertEqual(len(sheet.cells), 3)
                self.assertEqual(sheet.cells[(2, 2)].value, 3.0)

    def test_reader_rejects_truncated_xml_bad_refs_and_dtd_in_second_sheet(self) -> None:
        clean = (
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)

            truncated = td_path / "truncated.xlsx"
            truncated.write_bytes(
                _build_synthetic_xlsx_bytes(
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                    '<sheetData><row r="1"><c r="A1"><v>1</v></c></row>'
                )
            )
            with self.assertRaisesRegex(InputError, "Malformed XML"):
                cpa.read_safe_ooxml_workbook(truncated, "truncated sheetData")

            for bad_ref in ("A0", "ZZ"):
                bad_path = td_path / f"bad_ref_{bad_ref}.xlsx"
                bad_path.write_bytes(
                    _build_synthetic_xlsx_bytes(
                        '<?xml version="1.0" encoding="UTF-8"?>'
                        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                        f'<sheetData><row r="1"><c r="{bad_ref}"><v>1</v></c></row></sheetData>'
                        "</worksheet>"
                    )
                )
                with self.assertRaisesRegex(InputError, "Malformed OOXML cell reference"):
                    cpa.read_safe_ooxml_workbook(bad_path, f"bad ref {bad_ref}")

            dtd_second = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<!DOCTYPE worksheet [<!ENTITY xxe "boom">]>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
            )
            dtd_path = td_path / "dtd_second.xlsx"
            dtd_path.write_bytes(
                _build_synthetic_xlsx_bytes(
                    clean,
                    extra_sheets=[("Sheet2", "worksheets/sheet2.xml", dtd_second)],
                )
            )
            with self.assertRaisesRegex(InputError, "DTD/ENTITY"):
                cpa.read_safe_ooxml_workbook(dtd_path, "dtd second sheet")

    def test_ooxml_rejects_dtd_traversal_excess_members_and_bad_zip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)

            # 1. Malformed non-ZIP file
            bad_zip = td_path / "not_a_zip.xlsx"
            bad_zip.write_bytes(b"definitely not a zip file")
            with self.assertRaises(InputError):
                cpa.read_safe_ooxml_workbook(bad_zip, "bad zip")

            # 2. DTD / ENTITY injection rejected before XML parsing
            dtd_xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<!DOCTYPE worksheet [<!ENTITY xxe "boom">]>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
            )
            dtd_path = td_path / "dtd.xlsx"
            dtd_path.write_bytes(_build_synthetic_xlsx_bytes(dtd_xml))
            with self.assertRaises(InputError):
                cpa.read_safe_ooxml_workbook(dtd_path, "dtd xlsx")

            # 3. Path traversal in archive member name
            trav_path = td_path / "traversal.xlsx"
            trav_path.write_bytes(
                _build_synthetic_xlsx_bytes(
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>',
                    extra_members={"../escape.xml": b"<x/>"},
                )
            )
            with self.assertRaises(InputError):
                cpa.read_safe_ooxml_workbook(trav_path, "traversal xlsx")

            # 4. Relationship target escaping xl/
            rel_esc_path = td_path / "rel_escape.xlsx"
            rel_esc_path.write_bytes(
                _build_synthetic_xlsx_bytes(
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>',
                    rel_target="../outside.xml",
                )
            )
            with self.assertRaises(InputError):
                cpa.read_safe_ooxml_workbook(rel_esc_path, "rel escape xlsx")

            # 5. Excess archive members (> 256)
            extras = {f"xl/extra_{i}.xml": b"<a/>" for i in range(260)}
            many_path = td_path / "too_many.xlsx"
            many_path.write_bytes(
                _build_synthetic_xlsx_bytes(
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>',
                    extra_members=extras,
                )
            )
            with self.assertRaises(InputError):
                cpa.read_safe_ooxml_workbook(many_path, "too many members")

            # 6. UTF-16 encoded DTD/ENTITY injection rejected fail-closed (cannot expand &xxe;)
            wb_b = (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                b'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                b'<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
            )
            rels_b = (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                b"</Relationships>"
            )
            utf16_dtd = (
                '<?xml version="1.0" encoding="UTF-16"?>'
                '<!DOCTYPE worksheet [<!ENTITY xxe "expanded">]>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>&xxe;</t></is></c></row></sheetData></worksheet>'
            ).encode("utf-16")
            utf16_path = td_path / "utf16_dtd.xlsx"
            with zipfile.ZipFile(utf16_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("xl/workbook.xml", wb_b)
                zf.writestr("xl/_rels/workbook.xml.rels", rels_b)
                zf.writestr("xl/worksheets/sheet1.xml", utf16_dtd)
            with self.assertRaisesRegex(InputError, "DTD/ENTITY"):
                cpa.read_safe_ooxml_workbook(utf16_path, "utf16 dtd")

            # 7. Duplicate archive member name rejected fail-closed
            dup_path = td_path / "dup.xlsx"
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(dup_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    zf.writestr("xl/workbook.xml", wb_b)
                    zf.writestr("xl/_rels/workbook.xml.rels", rels_b)
                    zf.writestr("xl/worksheets/sheet1.xml", b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>')
                    zi = zipfile.ZipInfo("xl/worksheets/sheet1.xml")
                    zf.writestr(zi, b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>')
            with self.assertRaisesRegex(InputError, "Duplicate"):
                cpa.read_safe_ooxml_workbook(dup_path, "duplicate member")

            # 8. Corrupt deflate stream raises InputError (not raw zlib.error)
            good_bytes = bytearray(
                _build_synthetic_xlsx_bytes(
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                    '<sheetData><row r="1"><c r="A1"><v>1.23</v></c></row></sheetData></worksheet>'
                )
            )
            idx_sh = good_bytes.find(b"xl/worksheets/sheet1.xml")
            good_bytes[idx_sh + len(b"xl/worksheets/sheet1.xml") + 5] ^= 0xFF
            corrupt_path = td_path / "corrupt.xlsx"
            corrupt_path.write_bytes(bytes(good_bytes))
            with self.assertRaises(InputError):
                cpa.read_safe_ooxml_workbook(corrupt_path, "corrupt deflate")

            # 9. External TargetMode relationship & percent-encoded traversal rejected; valid %20 target decoded
            rels_ext = (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="http://example.invalid/s.xml" TargetMode="External"/>'
                b"</Relationships>"
            )
            ext_path = td_path / "ext_rel.xlsx"
            with zipfile.ZipFile(ext_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("xl/workbook.xml", wb_b)
                zf.writestr("xl/_rels/workbook.xml.rels", rels_ext)
            with self.assertRaisesRegex(InputError, "External"):
                cpa.read_safe_ooxml_workbook(ext_path, "external target")

            pct_esc_path = td_path / "pct_escape.xlsx"
            pct_esc_path.write_bytes(
                _build_synthetic_xlsx_bytes(
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>',
                    rel_target="..%2Foutside.xml",
                )
            )
            with self.assertRaises(InputError):
                cpa.read_safe_ooxml_workbook(pct_esc_path, "percent escape")

            # 10. Cumulative streaming decompressed cap catches multi-member expansion & spoofed-size headers
            ss_big = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<si><t>{"S" * 1200}</t></si></sst>'
            )
            sh_big = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>{"B" * 1200}</t></is></c></row></sheetData></worksheet>'
            )
            cum_path = td_path / "cumulative_bomb.xlsx"
            cum_path.write_bytes(_build_synthetic_xlsx_bytes(sh_big, shared_strings_xml=ss_big))
            with mock.patch.object(cpa, "MAX_XLSX_UNCOMPRESSED_BYTES", 2048):
                with self.assertRaisesRegex(InputError, "decompressed payload exceeds"):
                    cpa.read_safe_ooxml_workbook(cum_path, "cumulative bomb")

            import struct
            big_xml = (
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>{"A" * 8000}</t></is></c></row></sheetData></worksheet>'
            )
            bomb_raw = bytearray(_build_synthetic_xlsx_bytes(big_xml))
            orig_sz = struct.pack("<I", len(big_xml.encode("utf-8")))
            spoof_sz = struct.pack("<I", 10)
            self.assertGreaterEqual(bomb_raw.count(orig_sz), 2)
            bomb_path = td_path / "bomb_spoofed.xlsx"
            bomb_path.write_bytes(bytes(bomb_raw).replace(orig_sz, spoof_sz))
            with mock.patch.object(cpa, "MAX_XLSX_UNCOMPRESSED_BYTES", 2048):
                with self.assertRaises(InputError):
                    cpa.read_safe_ooxml_workbook(bomb_path, "spoofed zip bomb")

            # Valid percent-encoded worksheet path decodes cleanly
            pct_ok_path = td_path / "pct_ok.xlsx"
            with zipfile.ZipFile(pct_ok_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("xl/workbook.xml", wb_b)
                zf.writestr(
                    "xl/_rels/workbook.xml.rels",
                    (
                        b'<?xml version="1.0" encoding="UTF-8"?>'
                        b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                        b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%201.xml"/>'
                        b"</Relationships>"
                    ),
                )
                zf.writestr(
                    "xl/worksheets/sheet 1.xml",
                    b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1"><v>3.5</v></c></row></sheetData></worksheet>',
                )
            _, pct_sheets = cpa.read_safe_ooxml_workbook(pct_ok_path, "percent ok")
            self.assertAlmostEqual(cpa._require_raw_float(pct_sheets["Sheet1"], 1, 1, "pct A1"), 3.5, places=12)

            # 11. Unaddressed formula cell without 'r' attribute rejected fail-closed
            unaddr_xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="1"><c><f>1+1</f><v>2</v></c></row></sheetData></worksheet>'
            )
            unaddr_path = td_path / "unaddr_formula.xlsx"
            unaddr_path.write_bytes(_build_synthetic_xlsx_bytes(unaddr_xml))
            with self.assertRaisesRegex(InputError, "Unaddressed formula"):
                cpa.read_safe_ooxml_workbook(unaddr_path, "unaddressed formula")


    def test_ref_less_cell_shell_counts_against_cell_cap(self) -> None:
        addressed = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>'
        )
        empty_shell = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c/></row></sheetData></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "ref_less_shell.xlsx"
            p.write_bytes(
                _build_synthetic_xlsx_bytes(
                    addressed,
                    extra_sheets=[("Sheet2", "worksheets/sheet2.xml", empty_shell)],
                )
            )
            # Cap 1: one addressed cell plus one ref-less <c/> shell must trip the shared cap.
            with mock.patch.object(cpa, "MAX_XLSX_CELLS", 1):
                with self.assertRaisesRegex(InputError, "cell limit"):
                    cpa.read_safe_ooxml_workbook(p, "ref-less shell cap")

    def test_shared_string_cap_boundary_and_cell_resolution(self) -> None:
        ss_two = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>alpha</t></si><si><t>beta</t></si></sst>"
        )
        sheet_second = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1" t="s"><v>1</v></c></row></sheetData></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "two_strings.xlsx"
            p.write_bytes(_build_synthetic_xlsx_bytes(sheet_second, shared_strings_xml=ss_two))
            with mock.patch.object(cpa, "MAX_XLSX_SHARED_STRINGS", 2):
                _, sheets = cpa.read_safe_ooxml_workbook(p, "shared cap boundary")
            self.assertEqual(sheets["Sheet1"].cells[(1, 1)].value, "beta")

            p3 = Path(td) / "three_strings.xlsx"
            p3.write_bytes(
                _build_synthetic_xlsx_bytes(
                    sheet_second,
                    shared_strings_xml=ss_two.replace("</sst>", "<si><t>gamma</t></si></sst>"),
                )
            )
            with mock.patch.object(cpa, "MAX_XLSX_SHARED_STRINGS", 2):
                with self.assertRaisesRegex(InputError, "shared string table"):
                    cpa.read_safe_ooxml_workbook(p3, "shared cap overflow")

    def test_malformed_xml_encoding_and_invalid_utf8_member_name_rejected(self) -> None:
        bad_encoding = (
            '<?xml version="1.0" encoding="X-UNKNOWN"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>'
        )
        utf16_declared = (
            '<?xml version="1.0" encoding="UTF-16LE"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>'
        )
        malformed = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1">'
        with tempfile.TemporaryDirectory() as td:
            unknown_path = Path(td) / "unknown_encoding.xlsx"
            unknown_path.write_bytes(_build_synthetic_xlsx_bytes(bad_encoding))
            with self.assertRaisesRegex(InputError, "unknown encoding"):
                cpa.read_safe_ooxml_workbook(unknown_path, "unknown encoding")

            utf16_path = Path(td) / "utf16_declared.xlsx"
            utf16_path.write_bytes(
                _build_synthetic_xlsx_bytes(
                    utf16_declared,
                    sheet_xml_bytes=b"\xff\xfe" + utf16_declared.encode("utf-16-le"),
                )
            )
            _, utf16_sheets = cpa.read_safe_ooxml_workbook(utf16_path, "utf16 declared")
            self.assertEqual(utf16_sheets["Sheet1"].cells[(1, 1)].value, 1.0)

            malformed_path = Path(td) / "malformed.xlsx"
            malformed_path.write_bytes(_build_synthetic_xlsx_bytes(malformed))
            with self.assertRaisesRegex(InputError, "Malformed XML"):
                cpa.read_safe_ooxml_workbook(malformed_path, "malformed xml")

            # Set the UTF-8 filename flag and splice a non-UTF-8 byte into a central-directory name.
            clean = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>'
            )
            raw = bytearray(_build_synthetic_xlsx_bytes(clean))
            good_name = b"xl/workbook.xml"
            bad_name = b"xl/workboo\xff.xml"
            self.assertEqual(len(good_name), len(bad_name))
            local_at = raw.find(good_name)
            raw[local_at:local_at + len(good_name)] = bad_name
            raw[6:8] = (int.from_bytes(raw[6:8], "little") | 0x800).to_bytes(2, "little")
            central_at = raw.find(b"PK\x01\x02", local_at)
            name_at = central_at + 46
            self.assertEqual(bytes(raw[name_at:name_at + len(good_name)]), good_name)
            raw[name_at:name_at + len(good_name)] = bad_name
            raw[central_at + 8:central_at + 10] = (
                int.from_bytes(raw[central_at + 8:central_at + 10], "little") | 0x800
            ).to_bytes(2, "little")
            bad_name_path = Path(td) / "invalid_member_name.xlsx"
            bad_name_path.write_bytes(bytes(raw))
            with self.assertRaisesRegex(InputError, "Malformed or unsupported OOXML ZIP archive"):
                cpa.read_safe_ooxml_workbook(bad_name_path, "invalid member name")

    def test_shared_string_index_out_of_range_and_negative_rejected(self) -> None:
        ss = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>alpha</t></si><si><t>beta</t></si></sst>"
        )

        def sheet(index: str) -> str:
            return (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<sheetData><row r="1"><c r="A1" t="s"><v>{index}</v></c></row></sheetData></worksheet>'
            )

        with tempfile.TemporaryDirectory() as td:
            for label, index in (("out_of_range", "99"), ("negative", "-1")):
                p = Path(td) / f"{label}.xlsx"
                p.write_bytes(_build_synthetic_xlsx_bytes(sheet(index), shared_strings_xml=ss))
                with self.assertRaisesRegex(InputError, "Invalid shared string index"):
                    cpa.read_safe_ooxml_workbook(p, label)

    def test_ref_less_shared_string_with_bogus_index_is_dropped(self) -> None:
        ss = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>alpha</t></si></sst>"
        )
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c t="s"><v>999</v></c></row></sheetData>'
            "</worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "ref_less_bogus_shared_index.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml, shared_strings_xml=ss))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "ref-less bogus shared index")
        cells = sheets["Sheet1"].cells
        self.assertEqual(len(cells), 1)
        self.assertEqual(cells[(1, 1)].value, "alpha")
        self.assertFalse(cells[(1, 1)].has_formula)

    def test_xml_event_budget_low_cap_row_flood(self) -> None:
        self.assertTrue(hasattr(cpa, "MAX_XLSX_XML_EVENTS"))
        rows = "".join(
            f'<row r="{i}"><c r="A{i}"><v>{i}</v></c></row>' for i in range(1, 5)
        )
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"<sheetData>{rows}</sheetData></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "row_flood.xlsx"
            p.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", 12):
                with self.assertRaisesRegex(InputError, "event budget"):
                    cpa.read_safe_ooxml_workbook(p, "row flood")
            with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", 200):
                _, sheets = cpa.read_safe_ooxml_workbook(p, "row flood ok")
            self.assertEqual(len(sheets["Sheet1"].cells), 4)

    def _consume_events(self, data: bytes, counter: list[int]) -> int:
        events = list(
            cpa._iterparse_counted(data, label="budget probe", member_name="probe.xml", event_counter=counter)
        )
        return len(events)

    def test_iterparse_event_and_attribute_budget_is_cumulative(self) -> None:
        probe = b'<a x="1"><b/></a>'
        first_counter: list[int] = [0]
        self.assertEqual(self._consume_events(probe, first_counter), 4)
        self.assertEqual(first_counter[0], 5)
        shared: list[int] = [0]
        self._consume_events(probe, shared)
        self.assertEqual(self._consume_events(probe, shared), 4)
        self.assertEqual(shared[0], 10)
        with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", 4):
            with self.assertRaisesRegex(InputError, "event budget"):
                self._consume_events(probe, [0])
        with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", 5):
            self.assertEqual(self._consume_events(probe, [0]), 4)
        with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", 9):
            nine_counter: list[int] = [0]
            self._consume_events(probe, nine_counter)
            with self.assertRaisesRegex(InputError, "event budget"):
                self._consume_events(probe, nine_counter)
        with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", 10):
            ten_counter: list[int] = [0]
            self._consume_events(probe, ten_counter)
            self.assertEqual(self._consume_events(probe, ten_counter), 4)
            self.assertEqual(ten_counter[0], 10)

        four_attributes = b'<a a1="x" a2="x" a3="x" a4="x"/>'
        with mock.patch.object(cpa, "MAX_XLSX_ATTRIBUTES_PER_ELEMENT", 3):
            with self.assertRaisesRegex(InputError, "attribute limit"):
                self._consume_events(four_attributes, [0])
        with mock.patch.object(cpa, "MAX_XLSX_ATTRIBUTES_PER_ELEMENT", 4):
            self.assertEqual(self._consume_events(four_attributes, [0]), 2)

    def test_single_element_attribute_flood_rejected_end_to_end(self) -> None:
        sheet_xml = '<sheetData a1="x" a2="x" a3="x" a4="x"/>'
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "attribute_flood.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            with mock.patch.object(cpa, "MAX_XLSX_ATTRIBUTES_PER_ELEMENT", 3):
                with self.assertRaisesRegex(InputError, "attribute limit"):
                    cpa.read_safe_ooxml_workbook(workbook, "attribute flood")
            with mock.patch.object(cpa, "MAX_XLSX_ATTRIBUTES_PER_ELEMENT", 4):
                _, sheets = cpa.read_safe_ooxml_workbook(workbook, "attribute flood ok")
            self.assertEqual(sheets["Sheet1"].cells, {})

    def _minimal_namespace_cap(self, workbook: Path, label: str) -> int:
        minimal: int | None = None
        for cap in range(1, 101):
            with mock.patch.object(cpa, "MAX_XLSX_NAMESPACE_DECLS", cap):
                try:
                    cpa.read_safe_ooxml_workbook(workbook, f"{label} probe")
                except InputError:
                    continue
                minimal = cap
                break
        assert minimal is not None
        return minimal

    def test_namespace_declaration_cap_rejects_declaration_flood(self) -> None:
        four_decls = b'<a xmlns:p="u" xmlns:q="v" xmlns:r="w" xmlns:s="x"/>'
        with mock.patch.object(cpa, "MAX_XLSX_NAMESPACE_DECLS", 3):
            with self.assertRaisesRegex(InputError, "namespace declaration limit"):
                self._consume_events(four_decls, [0])
        counter: list[int] = [0]
        with mock.patch.object(cpa, "MAX_XLSX_NAMESPACE_DECLS", 4):
            self.assertEqual(self._consume_events(four_decls, counter), 2)
        # 4 namespace tokens plus the start and end of <a>.
        self.assertEqual(counter[0], 6)

        # Text "xmlns" without "=" is not a declaration token, so only the
        # 1 real declaration plus 4 element events are charged.
        text_probe = b'<a xmlns="u"><t>xmlns</t></a>'
        text_counter: list[int] = [0]
        with mock.patch.object(cpa, "MAX_XLSX_NAMESPACE_DECLS", 1):
            self.assertEqual(self._consume_events(text_probe, text_counter), 4)
        self.assertEqual(text_counter[0], 5)

        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns:a="urn:a" xmlns:b="urn:b" xmlns:c="urn:c"><sheetData/></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "namespace_flood.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            # Declarations are cumulative across members (workbook 2 + relationships 1 +
            # sheet 3), so derive the boundary instead of pinning the constant.
            minimal = self._minimal_namespace_cap(workbook, "namespace flood")
            self.assertEqual(minimal, 6)
            with mock.patch.object(cpa, "MAX_XLSX_NAMESPACE_DECLS", minimal - 1):
                with self.assertRaises(InputError) as ctx:
                    cpa.read_safe_ooxml_workbook(workbook, "namespace flood under")
            self.assertIn("cumulative 6", str(ctx.exception))
            self.assertIn("xl/worksheets/sheet1.xml", str(ctx.exception))
            with mock.patch.object(cpa, "MAX_XLSX_NAMESPACE_DECLS", minimal):
                _, sheets = cpa.read_safe_ooxml_workbook(workbook, "namespace flood ok")
            self.assertEqual(sheets["Sheet1"].cells, {})

            # Spaced declarations are real namespace declarations: the same minimal cap
            # must hold and the numbered declaration must be charged before the cell parses.
            spaced_sheet = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:a="urn:a" xmlns:b="urn:b">'
                '<sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>'
            )
            spaced = Path(td) / "namespace_spaced.xlsx"
            spaced.write_bytes(_build_synthetic_xlsx_bytes(spaced_sheet))
            spaced_min = self._minimal_namespace_cap(spaced, "spaced namespace")
            self.assertEqual(spaced_min, minimal)
            with mock.patch.object(cpa, "MAX_XLSX_NAMESPACE_DECLS", spaced_min):
                _, spaced_sheets = cpa.read_safe_ooxml_workbook(spaced, "spaced namespace ok")
            self.assertEqual(spaced_sheets["Sheet1"].cells[(1, 1)].value, 1.0)

            # The literal text "xmlns=" inside an inline string is not a declaration and
            # must not raise the derived cap.
            text_sheet = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:b="urn:b" xmlns:c="urn:c">'
                '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>xmlns=</t></is></c></row>'
                "</sheetData></worksheet>"
            )
            text_workbook = Path(td) / "namespace_text.xlsx"
            text_workbook.write_bytes(_build_synthetic_xlsx_bytes(text_sheet))
            text_min = self._minimal_namespace_cap(text_workbook, "text namespace")
            self.assertEqual(text_min, minimal)
            with mock.patch.object(cpa, "MAX_XLSX_NAMESPACE_DECLS", text_min):
                _, text_sheets = cpa.read_safe_ooxml_workbook(text_workbook, "text namespace ok")
            self.assertEqual(text_sheets["Sheet1"].cells[(1, 1)].value, "xmlns=")

    def test_namespace_prepass_rejects_before_dom_parse(self) -> None:
        four_decls = b'<a xmlns:p="u" xmlns:q="v" xmlns:r="w" xmlns:s="x"/>'
        with mock.patch.object(cpa.ET, "iterparse", side_effect=AssertionError("iterparse entered")):
            with mock.patch.object(cpa, "MAX_XLSX_NAMESPACE_DECLS", 3):
                with self.assertRaises(InputError) as ctx:
                    self._consume_events(four_decls, [0])
        self.assertIn("namespace declaration limit", str(ctx.exception))

    def test_spaced_namespace_uri_parses_end_to_end(self) -> None:
        # A space inside a prefixed namespace URI is legal XML and ET parses it; the
        # expat pre-pass must use ET's '}' separator to reach the real parse.
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:x="urn:foo bar">'
            '<sheetData><row r="1"><c r="A1" xmlns:x="urn:foo bar"><v>7.5</v></c></row>'
            "</sheetData></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "spaced_uri.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "spaced uri")
        value = sheets["Sheet1"].cells[(1, 1)].value
        self.assertIsInstance(value, float)
        self.assertEqual(value, 7.5)

        # Spacing around '=' is independent of a space inside the URI itself.
        spaced_equals_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:x = "urn:foo bar">'
            '<sheetData><row r="1"><c r="A1" xmlns:x = "urn:foo bar"><v>7.5</v></c></row>'
            "</sheetData></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "spaced_equals_uri.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(spaced_equals_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "spaced equals uri")
        value = sheets["Sheet1"].cells[(1, 1)].value
        self.assertIsInstance(value, float)
        self.assertEqual(value, 7.5)

    def test_namespace_uri_length_cap(self) -> None:
        probe = b'<a xmlns:p="urn:abcdefghijklmnopq"><p:b/></a>'
        with mock.patch.object(cpa, "MAX_XLSX_NAMESPACE_URI_CHARS", 20):
            with self.assertRaisesRegex(InputError, "namespace URI exceeds"):
                self._consume_events(probe, [0])
        with mock.patch.object(cpa, "MAX_XLSX_NAMESPACE_URI_CHARS", 21):
            self.assertEqual(self._consume_events(probe, [0]), 4)

        # Exactly at the bound: a 256-character URI parses.
        boundary_uri = "urn:" + "u" * 252
        self.assertEqual(len(boundary_uri), 256)
        boundary_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            f'xmlns:p="{boundary_uri}">'
            '<sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            boundary = Path(td) / "boundary_uri.xlsx"
            boundary.write_bytes(_build_synthetic_xlsx_bytes(boundary_xml))
            _, boundary_sheets = cpa.read_safe_ooxml_workbook(boundary, "boundary uri")
        self.assertEqual(boundary_sheets["Sheet1"].cells[(1, 1)].value, 1.0)

        # End-to-end: a 257-character URI crosses the 256-character bound.
        long_uri = "urn:" + "a" * 253
        self.assertEqual(len(long_uri), 257)
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            f'xmlns:p="{long_uri}">'
            "<sheetData/></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "long_uri.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            with self.assertRaises(InputError) as ctx:
                cpa.read_safe_ooxml_workbook(workbook, "long uri")
        self.assertIn("characters", str(ctx.exception))
        self.assertIn("observed 257", str(ctx.exception))

    def test_xml_caps_cover_the_full_cell_and_shared_string_caps(self) -> None:
        worst_cell = (
            b'<row r="1"><c r="A1"><f t="shared" si="0">1+1</f><v>9.5</v></c>'
            b'<c r="A2" t="inlineStr"><is><t>1.0</t></is></c></row>'
        )
        rich_string = (
            b"<si>"
            b'<r><rPr><b/><i/><u/><sz val="1"/><color rgb="FF000000"/></rPr><t>x</t></r>'
            b'<r><rPr><b/><i/><u/><sz val="1"/><color rgb="FF000000"/></rPr><t>y</t></r>'
            b"</si>"
        )
        cell_elems: list[int] = [0]
        cell_events: list[int] = [0]
        self.assertEqual(
            len(
                list(
                    cpa._iterparse_counted(
                        worst_cell,
                        label="worst cell cost",
                        member_name="cell.xml",
                        event_counter=cell_events,
                        element_counter=cell_elems,
                    )
                )
            ),
            14,
        )
        str_elems: list[int] = [0]
        str_events: list[int] = [0]
        self.assertEqual(
            len(
                list(
                    cpa._iterparse_counted(
                        rich_string,
                        label="rich string cost",
                        member_name="string.xml",
                        event_counter=str_events,
                        element_counter=str_elems,
                    )
                )
            ),
            34,
        )
        self.assertEqual(cell_elems[0], 7)
        self.assertEqual(cell_events[0], 20)
        self.assertEqual(str_elems[0], 17)
        self.assertEqual(str_events[0], 38)
        measured_elements = (
            cell_elems[0] * cpa.MAX_XLSX_CELLS + str_elems[0] * cpa.MAX_XLSX_SHARED_STRINGS
        )
        measured_events = (
            cell_events[0] * cpa.MAX_XLSX_CELLS + str_events[0] * cpa.MAX_XLSX_SHARED_STRINGS
        )
        # The caps are also sized from the documented worst shapes; if that arithmetic
        # ever diverges from the measured costs, the asserted sum keeps the larger bound.
        documented_elements = 7 * cpa.MAX_XLSX_CELLS + 17 * cpa.MAX_XLSX_SHARED_STRINGS + 100_000
        headroom_events = 40
        self.assertGreater(headroom_events, str_events[0])
        documented_events = (
            20 * cpa.MAX_XLSX_CELLS + headroom_events * cpa.MAX_XLSX_SHARED_STRINGS + 100_000
        )
        self.assertGreaterEqual(
            cpa.MAX_XLSX_XML_ELEMENTS, max(measured_elements, documented_elements)
        )
        self.assertGreaterEqual(cpa.MAX_XLSX_XML_EVENTS, max(measured_events, documented_events))

        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>"
            + worst_cell.decode("ascii")
            + "</sheetData></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "worst_cell.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "worst cell")
        cell = sheets["Sheet1"].cells[(1, 1)]
        self.assertEqual(cell.formula_text, "1+1")
        self.assertEqual(cell.formula_type, "shared")
        self.assertEqual(cell.formula_si, "0")
        self.assertIsInstance(cell.value, float)
        self.assertEqual(cell.value, 9.5)
        self.assertEqual(sheets["Sheet1"].cells[(1, 2)].value, "1.0")

    def test_element_cap_rejects_empty_element_flood(self) -> None:
        four_elements = b"<x><x/><x/><x/></x>"
        with mock.patch.object(cpa, "MAX_XLSX_XML_ELEMENTS", 3):
            with self.assertRaisesRegex(InputError, "element limit"):
                self._consume_events(four_elements, [0])
        with mock.patch.object(cpa, "MAX_XLSX_XML_ELEMENTS", 4):
            self.assertEqual(self._consume_events(four_elements, [0]), 8)

        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<x/><x/><x/><x/></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "element_flood.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            # The element counter is cumulative: 3 workbook + 2 relationships + 5 sheet
            # (worksheet + four <x/>) elements make 9 the last failing cap and 10 the first pass.
            with mock.patch.object(cpa, "MAX_XLSX_XML_ELEMENTS", 9):
                with self.assertRaisesRegex(InputError, "element limit"):
                    cpa.read_safe_ooxml_workbook(workbook, "element flood")
            with mock.patch.object(cpa, "MAX_XLSX_XML_ELEMENTS", 10):
                _, sheets = cpa.read_safe_ooxml_workbook(workbook, "element flood ok")
            self.assertEqual(sheets["Sheet1"].cells, {})

    def test_element_and_attribute_prepass_reject_before_dom_parse(self) -> None:
        element_flood = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData><x/><x/><x/><x/></sheetData></worksheet>"
        )
        attribute_flood = '<sheetData a1="x" a2="x" a3="x" a4="x"/>'
        with tempfile.TemporaryDirectory() as td:
            element_workbook = Path(td) / "element_prepass.xlsx"
            element_workbook.write_bytes(_build_synthetic_xlsx_bytes(element_flood))
            attribute_workbook = Path(td) / "attribute_prepass.xlsx"
            attribute_workbook.write_bytes(_build_synthetic_xlsx_bytes(attribute_flood))

            real_iterparse = cpa.ET.iterparse

            def _guard(source: io.BytesIO, **kwargs: object) -> object:
                if b"<sheetData" in source.getvalue():
                    raise AssertionError("iterparse entered for the sheet DOM")
                return real_iterparse(source, **kwargs)

            # Workbook and relationships already preflight and parse, so reaching the sheet
            # DOM would raise; the flood caps sit one below the cumulative element total
            # (3 workbook + 2 relationships + 6 sheet elements) and one below the 4
            # attributes, so the expat pre-pass must reject before ET.iterparse runs.
            with mock.patch.object(cpa.ET, "iterparse", side_effect=_guard):
                with mock.patch.object(cpa, "MAX_XLSX_XML_ELEMENTS", 10):
                    with self.assertRaisesRegex(InputError, "element limit"):
                        cpa.read_safe_ooxml_workbook(element_workbook, "element preflight")
                with mock.patch.object(cpa, "MAX_XLSX_ATTRIBUTES_PER_ELEMENT", 3):
                    with self.assertRaisesRegex(InputError, "attribute limit"):
                        cpa.read_safe_ooxml_workbook(attribute_workbook, "attribute preflight")

    def test_formula_shaped_element_boundary_includes_workbook_and_rels_overhead(self) -> None:
        # The element boundary includes workbook, relationships and sheet overhead
        # (3 + 2 + 6 elements), so 11 is the first passing cap and 10 the last failing one.
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><f>1+1</f><v>2</v></c></row></sheetData></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "formula_boundary.xlsx"
            workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            with mock.patch.object(cpa, "MAX_XLSX_XML_ELEMENTS", 10):
                with self.assertRaises(InputError) as ctx:
                    cpa.read_safe_ooxml_workbook(workbook, "formula boundary")
            self.assertIn("element limit", str(ctx.exception))
            self.assertIn("xl/worksheets/sheet1.xml", str(ctx.exception))
            with mock.patch.object(cpa, "MAX_XLSX_XML_ELEMENTS", 11):
                _, sheets = cpa.read_safe_ooxml_workbook(workbook, "formula boundary ok")
            self.assertEqual(sheets["Sheet1"].cells[(1, 1)].formula_text, "1+1")

    def test_leading_comments_and_processing_instructions_keep_root_selection(self) -> None:
        sheet_xml = (
            "<!-- sheet comment --><?sheet pi x?>"
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>7.5</v></c></row></sheetData></worksheet>'
        )
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "leading_markup.xlsx"
            workbook.write_bytes(
                _build_synthetic_xlsx_bytes(
                    sheet_xml,
                    workbook_xml_prefix="<!-- workbook comment --><?workbook pi x?>",
                )
            )
            _, sheets = cpa.read_safe_ooxml_workbook(workbook, "leading markup")
        self.assertEqual(sheets["Sheet1"].cells[(1, 1)].value, 7.5)

    def test_interior_comments_and_processing_instructions_preserve_cells(self) -> None:
        markup_forms = (
            ("comment", "<!-- {label} -->"),
            ("pi", "<?probe {label}?>"),
            ("mixed", "<!-- {label} --><?probe {label}?>"),
        )
        for kind, mark in markup_forms:
            with self.subTest(kind=kind):
                sheet_xml = (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    + mark.format(label="root")
                    + '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                    + "<sheetData>"
                    + mark.format(label="data")
                    + '<row r="1">'
                    + '<c r="A1">'
                    + mark.format(label="before f")
                    + "<f>1+1</f>"
                    + mark.format(label="between f and v")
                    + "<v>2</v>"
                    + mark.format(label="after v")
                    + "</c>"
                    + mark.format(label="between cells")
                    + '<c r="B1"><f t="shared" si="1" ref="B1:B1">2+2</f><v>4</v></c>'
                    + "</row>"
                    + "</sheetData>"
                    + mark.format(label="after row")
                    + "</worksheet>"
                )
                with tempfile.TemporaryDirectory() as td:
                    workbook = Path(td) / f"interior_{kind}.xlsx"
                    workbook.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
                    _, sheets = cpa.read_safe_ooxml_workbook(workbook, f"interior {kind}")
                a1 = sheets["Sheet1"].cells[(1, 1)]
                b1 = sheets["Sheet1"].cells[(2, 1)]
                self.assertEqual(a1.value, 2.0)
                self.assertTrue(a1.has_formula)
                self.assertEqual(a1.formula_text, "1+1")
                self.assertEqual(b1.value, 4.0)
                self.assertTrue(b1.has_formula)
                self.assertEqual(b1.formula_text, "2+2")

    def test_comments_and_processing_instructions_charge_events(self) -> None:
        # comment + PI + start + end = 4 charged units, so 4 is the first passing cap.
        probe = b"<!-- c --><?pi x?><a/>"
        with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", 3):
            with self.assertRaisesRegex(InputError, "event budget"):
                self._consume_events(probe, [0])
        counter: list[int] = [0]
        with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", 4):
            self.assertEqual(self._consume_events(probe, counter), 4)
        self.assertEqual(counter[0], 4)

    def test_xml_event_budget_is_cumulative_across_parsed_members(self) -> None:
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData/></worksheet>"
        )
        with tempfile.TemporaryDirectory() as td:
            one_sheet = Path(td) / "one_sheet.xlsx"
            one_sheet.write_bytes(_build_synthetic_xlsx_bytes(sheet_xml))
            two_sheets = Path(td) / "two_sheets.xlsx"
            two_sheets.write_bytes(
                _build_synthetic_xlsx_bytes(
                    sheet_xml,
                    extra_sheets=[("Sheet2", "worksheets/sheet2.xml", sheet_xml)],
                )
            )
            minimal: int | None = None
            for cap in range(1, 101):
                with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", cap):
                    try:
                        cpa.read_safe_ooxml_workbook(one_sheet, "one sheet probe")
                    except InputError:
                        continue
                    minimal = cap
                    break
            self.assertIsNotNone(minimal)
            assert minimal is not None
            with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", minimal):
                cpa.read_safe_ooxml_workbook(one_sheet, "one sheet exact budget")
            with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", minimal - 1):
                with self.assertRaisesRegex(InputError, "event budget"):
                    cpa.read_safe_ooxml_workbook(one_sheet, "one sheet one under budget")
            with mock.patch.object(cpa, "MAX_XLSX_XML_EVENTS", minimal):
                with self.assertRaisesRegex(InputError, "event budget"):
                    cpa.read_safe_ooxml_workbook(two_sheets, "two sheets share one budget")

    def test_analyzer_memory_error_labels_workbook_and_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fig2 = Path(td) / "fig2.xlsx"
            with mock.patch.object(cpa, "_analyze_solmonson_fig2_xlsx_impl", side_effect=MemoryError):
                with self.assertRaises(InputError) as fig2_ctx:
                    cpa.analyze_solmonson_fig2_xlsx(fig2)
            self.assertIn("Figure 2", str(fig2_ctx.exception))
            self.assertIn(str(fig2.absolute()), str(fig2_ctx.exception))

            edfig5 = Path(td) / "edfig5.xlsx"
            with mock.patch.object(cpa, "_analyze_solmonson_edfig5_xlsx_impl", side_effect=MemoryError):
                with self.assertRaises(InputError) as edfig5_ctx:
                    cpa.analyze_solmonson_edfig5_xlsx(edfig5)
            self.assertIn("Extended Data Figure 5", str(edfig5_ctx.exception))
            self.assertIn(str(edfig5.absolute()), str(edfig5_ctx.exception))


class CarbonPartitioningBenchmarkTests(unittest.TestCase):
    """End-to-end CLI, governance, relocation, tampering, and opt-in Solmonson tests."""

    _tmp_dir: tempfile.TemporaryDirectory[str]
    _bundle_dir: Path
    _report: dict
    _receipt: dict

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory()
        cls._bundle_dir = Path(cls._tmp_dir.name) / "clean_bundle"
        with contextlib.redirect_stdout(io.StringIO()):
            rc = cli_main(["carbon-partitioning-benchmark", "--out", str(cls._bundle_dir)])
        if rc != 0:
            raise RuntimeError(f"CLI returned non-zero exit code: {rc}")
        cls._report = json.loads((cls._bundle_dir / "carbon_partitioning_report.json").read_text(encoding="utf-8"))
        cls._receipt = json.loads((cls._bundle_dir / "receipt.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp_dir.cleanup()

    def test_cli_succeeds_strict_relocation_tamper_and_recursive_implementation_hashes(self) -> None:
        expected_files = {
            "carbon_partitioning_report.json",
            "identifiability_theorems.csv",
            "tca_fits_and_bounds.csv",
            "kinetic_and_g6p_summary.csv",
            "input_manifest.json",
            "REPORT.md",
            "reproduction_plan.json",
            "receipt.json",
        }
        self.assertEqual({p.name for p in self._bundle_dir.iterdir()}, expected_files)

        ver = verify_bundle(self._bundle_dir, strict=True)
        self.assertTrue(ver["bytes_verified"])
        self.assertEqual(ver["errors"], [])

        # Recursive implementation_sha256 includes Wave C Module 2B & shared linear algebra files
        impl_hashes = self._receipt["implementation_sha256"]
        self.assertIn("src/wombmodels/physics/_fitting.py", impl_hashes)
        self.assertIn("src/wombmodels/physics/metabolic_partitioning.py", impl_hashes)
        self.assertIn("src/wombmodels/benchmarks/carbon_partitioning_audit.py", impl_hashes)

        # Relocate bundle and verify strict pass, then tamper 1 byte and verify strict failure
        with tempfile.TemporaryDirectory() as td:
            reloc = Path(td) / "relocated_bundle"
            shutil.copytree(self._bundle_dir, reloc)
            v_reloc = verify_bundle(reloc, strict=True)
            self.assertTrue(v_reloc["bytes_verified"])
            self.assertEqual(v_reloc["errors"], [])

            csv_p = reloc / "identifiability_theorems.csv"
            csv_p.write_bytes(csv_p.read_bytes() + b" ")
            v_tamper = verify_bundle(reloc, strict=True)
            self.assertFalse(v_tamper["bytes_verified"])
            self.assertTrue(v_tamper["errors"])

    def test_five_identifiability_theorems_csv_contracts_and_guardrails(self) -> None:
        rep = self._report
        self.assertEqual(rep["execution_mode"], "clean_checkout_mathematical_identifiability_only")
        self.assertIsNone(rep["opt_in_solmonson_fig2"])
        self.assertIsNone(rep["opt_in_solmonson_edfig5"])

        # Standard top-level D29 provenance/guardrail keys (parity with other D29 empirical benchmark reports)
        self.assertIs(type(rep["schema_version"]), int)
        self.assertEqual(rep["schema_version"], 1)
        self.assertEqual(rep["bundle_kind"], cpa.RESULT_KIND)
        self.assertEqual(rep["kind"], cpa.RESULT_KIND)
        self.assertEqual(rep["decision_authorization"], "D29")
        self.assertEqual(
            rep["species_and_material_scope"],
            "mus_musculus_midgestation_13c_15n_carbon_partitioning_and_identifiability",
        )
        self.assertEqual(
            rep["developmental_stage"],
            "mouse_e9p5_e10p5_placenta_and_embryo_plus_synthetic_identifiability",
        )
        self.assertEqual(rep["scientific_review"], "not_established_by_this_tool")
        top_level_false_keys = (
            "biological_validation_claim",
            "clinical_setpoints",
            "procurement_authorized",
            "protocol_instruction",
            "cross_species_pooling",
            "author_contacted",
            "artifacts_directory_consulted",
        )
        for key in top_level_false_keys:
            self.assertIs(rep[key], False, f"Top-level {key} must be literal False")

        # Top-level D29 keys stay synchronized with receipt metadata (value and exact type)
        meta = self._receipt["metadata"]
        for key in (
            "decision_authorization",
            "species_and_material_scope",
            "developmental_stage",
            "scientific_review",
            *top_level_false_keys,
        ):
            self.assertIs(type(rep[key]), type(meta[key]), f"Top-level {key} type must match receipt metadata")
            self.assertEqual(rep[key], meta[key], f"Top-level {key} must match receipt metadata")

        # Literal-False guardrails
        g = rep["guardrails"]
        self.assertIs(type(g["biological_gates_advanced"]), int)
        self.assertEqual(g["biological_gates_advanced"], 0)
        for key in (
            "biological_validation_claim",
            "clinical_setpoints",
            "procurement_authorized",
            "protocol_instruction",
            "cross_species_pooling",
            "author_contacted",
            "artifacts_directory_consulted",
            "formulas_executed",
        ):
            self.assertIs(g[key], False, f"Guardrail {key} must be literal False")

        # Zero host-path leakage across published bundle files (including Windows JSON-escaped paths)
        for fpath in sorted(self._bundle_dir.iterdir()):
            if fpath.is_file():
                _assert_no_host_path_leak(
                    self, fpath.read_bytes(), REPO_ROOT, Path(self._tmp_dir.name), label=fpath.name
                )

        suite = rep["clean_checkout_identifiability_suite"]
        self.assertTrue(suite["all_passed"])
        th = suite["theorems"]
        self.assertEqual(th["T1_flux_scale_invariance"]["max_abs_mid_diff"], 0.0)
        self.assertEqual(th["T2_kinetic_turnover_pool_confounding"]["max_abs_trajectory_diff"], 0.0)
        self.assertLessEqual(th["T3_pre_vs_post_akgdh_confounding_without_glutamate"]["max_abs_diff_cit_suc_mal"], 1e-14)
        self.assertGreater(th["T3_pre_vs_post_akgdh_confounding_without_glutamate"]["max_abs_diff_glutamate"], 0.01)
        self.assertEqual(th["T4_spectral_conditioning_and_profile_bounds"]["full_panel_cit_glu_suc_mal"]["effective_rank"], 5)
        self.assertLess(th["T4_spectral_conditioning_and_profile_bounds"]["reduced_panel_cit_mal_only"]["effective_rank"], 5)
        # Accurate ridge continuation in rank-deficient Cit+Mal panel reaches ~0.507 on phi_gln / phi_post_akg
        cm_bounds = th["T4_spectral_conditioning_and_profile_bounds"]["reduced_panel_cit_mal_only"]["profile_bounds_95"]
        self.assertGreater(cm_bounds["phi_gln"]["ci95_high"], 0.495)
        self.assertGreater(cm_bounds["phi_post_akg"]["ci95_high"], 0.495)
        self.assertLess(th["T5_synthetic_recovery_and_nuisance_bands"]["max_param_recovery_error"], 1e-4)

        # Static CSV schema headers verified verbatim and RMSE not hardcoded to 0.0
        for fname, cols in (
            ("identifiability_theorems.csv", cpa.IDENTIFIABILITY_THEOREM_COLUMNS),
            ("tca_fits_and_bounds.csv", cpa.TCA_FIT_COLUMNS),
            ("kinetic_and_g6p_summary.csv", cpa.KINETIC_G6P_COLUMNS),
        ):
            with (self._bundle_dir / fname).open("r", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                self.assertEqual(tuple(reader.fieldnames or ()), cols)
                rows = list(reader)
                self.assertGreaterEqual(len(rows), 2)
                if fname == "tca_fits_and_bounds.csv":
                    self.assertAlmostEqual(
                        float(rows[0]["rmse"]),
                        th["T4_spectral_conditioning_and_profile_bounds"]["full_panel_cit_glu_suc_mal"]["rmse"],
                        places=15,
                    )

    def test_manifest_and_reproduction_plan_contracts(self) -> None:
        # Input manifest mirrors the standard avascular schema and stays location-independent
        manifest = json.loads((self._bundle_dir / "input_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(
            set(manifest),
            {"schema_version", "benchmark", "mode", "tracked_inputs", "opt_in_external_inputs"},
        )
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["benchmark"], cpa.RESULT_KIND)
        self.assertEqual(manifest["mode"], self._report["execution_mode"])
        self.assertEqual(manifest["tracked_inputs"], {})
        self.assertEqual(manifest["opt_in_external_inputs"], {})
        self.assertNotIn("artifacts_directory_consulted", manifest)

        # Reproduction plan clean-checkout command omits opt-in flags and carries --root
        plan = json.loads((self._bundle_dir / "reproduction_plan.json").read_text(encoding="utf-8"))
        self.assertEqual(
            plan["command"], "wombmodels carbon-partitioning-benchmark --root <repo-root> --out <new-dir>"
        )
        self.assertEqual(plan["inputs"], ["input_manifest.json"])

    def test_failed_identifiability_theorem_gates_run_and_strict_verification(self) -> None:
        suite = copy.deepcopy(mp.run_clean_checkout_identifiability_suite())
        suite["theorems"]["T5_synthetic_recovery_and_nuisance_bands"]["passed"] = False
        suite["all_passed"] = False
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "failed_gate"
            with mock.patch.object(mp, "run_clean_checkout_identifiability_suite", return_value=suite):
                with self.assertRaises(VerificationGateError) as ctx:
                    cpa.carbon_partitioning_benchmark(out)
            self.assertIn("T5_synthetic_recovery_and_nuisance_bands", str(ctx.exception))
            # The bundle remains published for diagnosis, but its receipt records the failure
            rec = json.loads((out / "receipt.json").read_text(encoding="utf-8"))
            self.assertIs(rec["metadata"]["all_identifiability_theorems_passed"], False)
            ver = verify_bundle(out, strict=True)
            self.assertFalse(ver["bytes_verified"])
            self.assertTrue(
                any("all_identifiability_theorems_passed" in err for err in ver["errors"]),
                ver["errors"],
            )
            self.assertEqual(ver["inventory"]["verified_outputs"], ver["inventory"]["declared_outputs"])
            # The same gate message must appear without --strict too.
            loosen = verify_bundle(out)
            self.assertFalse(loosen["bytes_verified"])
            self.assertTrue(
                any("all_identifiability_theorems_passed" in err for err in loosen["errors"]),
                loosen["errors"],
            )
            self.assertEqual(loosen["inventory"]["verified_outputs"], loosen["inventory"]["declared_outputs"])

            # Forge the receipt metadata flag (receipt.json is not hash-listed). BOTH modes
            # must still report the report's all_passed failure and the metadata disagreement.
            receipt_path = out / "receipt.json"
            forged = json.loads(receipt_path.read_text(encoding="utf-8"))
            forged["metadata"]["all_identifiability_theorems_passed"] = True
            receipt_path.write_text(
                json.dumps(forged, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
            )
            for label, verify in (("strict", lambda: verify_bundle(out, strict=True)), ("loose", lambda: verify_bundle(out))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any("all_passed must be true" in err for err in result["errors"]),
                    (label, result["errors"]),
                )
                self.assertTrue(
                    any("disagrees with receipt metadata" in err for err in result["errors"]),
                    (label, result["errors"]),
                )

            # Deleting the gate report and its outputs entry must not verify clean.
            (out / "carbon_partitioning_report.json").unlink()
            forged = json.loads(receipt_path.read_text(encoding="utf-8"))
            del forged["outputs"]["carbon_partitioning_report.json"]
            receipt_path.write_text(
                json.dumps(forged, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
            )
            for label, verify in (("strict", lambda: verify_bundle(out, strict=True)), ("loose", lambda: verify_bundle(out))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any(
                        "benchmark gate report carbon_partitioning_report.json" in err
                        and "do not declare it" in err
                        for err in result["errors"]
                    ),
                    (label, result["errors"]),
                )

    def test_gate_evidence_failed_cases_without_flag_and_verification_receipt_serialization(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "failed_cases_bundle"
            shutil.copytree(self._bundle_dir, bundle)
            report_path = bundle / "carbon_partitioning_report.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            report["clean_checkout_identifiability_suite"]["failed_cases"] = ["x:y@n_cells=1"]
            report_bytes = (json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
            report_path.write_bytes(report_bytes)
            receipt_path = bundle / "receipt.json"
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["outputs"]["carbon_partitioning_report.json"] = {
                "sha256": hashlib.sha256(report_bytes).hexdigest(),
                "size_bytes": len(report_bytes),
            }
            receipt_path.write_text(
                json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
            )
            self.assertTrue(report["clean_checkout_identifiability_suite"]["all_passed"])
            for label, verify in (("strict", lambda: verify_bundle(bundle, strict=True)), ("loose", lambda: verify_bundle(bundle))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any("failed_cases must be empty" in err for err in result["errors"]),
                    (label, result["errors"]),
                )
            json.dumps(verification_receipt(bundle, strict=True), allow_nan=False)

    @staticmethod
    def _canonical_report_bytes(report: dict) -> bytes:
        return (json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")

    def _publish_report(self, bundle: Path, payload: bytes | dict) -> None:
        data = payload if isinstance(payload, bytes) else self._canonical_report_bytes(payload)
        (bundle / "carbon_partitioning_report.json").write_bytes(data)
        receipt_path = bundle / "receipt.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt["outputs"]["carbon_partitioning_report.json"] = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
        }
        receipt_path.write_text(
            json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
        )

    def _mutate_report(self, bundle: Path, mutate) -> dict:
        report_path = bundle / "carbon_partitioning_report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        mutate(report)
        self._publish_report(bundle, report)
        return report

    def _assert_gate_error(self, bundle: Path, fragment: str) -> None:
        for label, verify in (("strict", lambda: verify_bundle(bundle, strict=True)), ("loose", lambda: verify_bundle(bundle))):
            result = verify()
            self.assertFalse(result["bytes_verified"], label)
            self.assertTrue(any(fragment in err for err in result["errors"]), (label, result["errors"]))

    def test_gate_row_verdict_caught_without_failed_cases_and_empty_suite_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "row_verdict_bundle"
            shutil.copytree(self._bundle_dir, bundle)

            def flip_one_row(report: dict) -> None:
                suite = report["clean_checkout_identifiability_suite"]
                suite["theorems"]["T5_synthetic_recovery_and_nuisance_bands"]["passed"] = False
                suite["all_passed"] = True
                suite["failed_cases"] = []
                report["all_identifiability_theorems_passed"] = True

            self._mutate_report(bundle, flip_one_row)
            receipt_path = bundle / "receipt.json"
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["metadata"]["all_identifiability_theorems_passed"] = True
            receipt_path.write_text(
                json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
            )
            for label, verify in (("strict", lambda: verify_bundle(bundle, strict=True)), ("loose", lambda: verify_bundle(bundle))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any(
                        "has rows without passed true" in err
                        and "T5_synthetic_recovery_and_nuisance_bands" in err
                        for err in result["errors"]
                    ),
                    (label, result["errors"]),
                )
                self.assertFalse(
                    any("failed_cases must be empty" in err for err in result["errors"]),
                    (label, result["errors"]),
                )
                self.assertFalse(
                    any("receipt metadata all_identifiability_theorems_passed" in err for err in result["errors"]),
                    (label, result["errors"]),
                )

            self._publish_report(bundle, b"{}")
            self._assert_gate_error(bundle, "has no object field clean_checkout_identifiability_suite")
            self._publish_report(
                bundle,
                {
                    "clean_checkout_identifiability_suite": {
                        "all_passed": True,
                        "failed_cases": [],
                        "n_theorems": 5,
                        "theorems": {},
                    }
                },
            )
            self._assert_gate_error(bundle, "records no case rows")

    def test_gate_suite_shape_pins_theorem_ids_and_count(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            deleted_id = Path(td) / "deleted_theorem_id"
            shutil.copytree(self._bundle_dir, deleted_id)

            def delete_id_and_count(report: dict) -> None:
                suite = report["clean_checkout_identifiability_suite"]
                del suite["theorems"]["T5_synthetic_recovery_and_nuisance_bands"]
                suite["n_theorems"] = 4

            self._mutate_report(deleted_id, delete_id_and_count)
            for label, verify in (("strict", lambda: verify_bundle(deleted_id, strict=True)), ("loose", lambda: verify_bundle(deleted_id))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any("theorem ids" in err for err in result["errors"]),
                    (label, result["errors"]),
                )
                self.assertTrue(
                    any("n_theorems must be 5" in err for err in result["errors"]),
                    (label, result["errors"]),
                )

            short_count = Path(td) / "short_count"
            shutil.copytree(self._bundle_dir, short_count)

            def set_short_count(report: dict) -> None:
                report["clean_checkout_identifiability_suite"]["n_theorems"] = 4

            self._mutate_report(short_count, set_short_count)
            for label, verify in (("strict", lambda: verify_bundle(short_count, strict=True)), ("loose", lambda: verify_bundle(short_count))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any("n_theorems must be 5" in err for err in result["errors"]),
                    (label, result["errors"]),
                )
                self.assertFalse(
                    any("theorem ids" in err for err in result["errors"]),
                    (label, result["errors"]),
                )

            deleted_row = Path(td) / "deleted_row"
            shutil.copytree(self._bundle_dir, deleted_row)

            def delete_row_only(report: dict) -> None:
                del report["clean_checkout_identifiability_suite"]["theorems"]["T5_synthetic_recovery_and_nuisance_bands"]

            self._mutate_report(deleted_row, delete_row_only)
            self._assert_gate_error(deleted_row, "theorem ids")

    def test_gate_theorem_row_type_id_and_extra_suite_keys(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            wrong_type = Path(td) / "theorem_row_list"
            shutil.copytree(self._bundle_dir, wrong_type)

            def replace_row_with_list(report: dict) -> None:
                report["clean_checkout_identifiability_suite"]["theorems"][
                    "T5_synthetic_recovery_and_nuisance_bands"
                ] = []

            replaced = self._mutate_report(wrong_type, replace_row_with_list)
            suite = replaced["clean_checkout_identifiability_suite"]
            self.assertTrue(suite["all_passed"])
            self.assertTrue(suite["theorems"]["T1_flux_scale_invariance"]["passed"])
            self._assert_gate_error(
                wrong_type,
                "T5_synthetic_recovery_and_nuisance_bands must be an object with a passed verdict",
            )

            wrong_id = Path(td) / "theorem_wrong_id"
            shutil.copytree(self._bundle_dir, wrong_id)

            def rename_theorem_id(report: dict) -> None:
                report["clean_checkout_identifiability_suite"]["theorems"][
                    "T5_synthetic_recovery_and_nuisance_bands"
                ]["theorem_id"] = "T9_wrong"

            renamed = self._mutate_report(wrong_id, rename_theorem_id)
            self.assertTrue(renamed["clean_checkout_identifiability_suite"]["all_passed"])
            self._assert_gate_error(
                wrong_id,
                "T5_synthetic_recovery_and_nuisance_bands.theorem_id must equal "
                "T5_synthetic_recovery_and_nuisance_bands",
            )

            extra_key = Path(td) / "extra_suite_key"
            shutil.copytree(self._bundle_dir, extra_key)

            def add_extra_key(report: dict) -> None:
                report["clean_checkout_identifiability_suite"]["extra_key"] = {}

            extra = self._mutate_report(extra_key, add_extra_key)
            self.assertTrue(extra["clean_checkout_identifiability_suite"]["all_passed"])
            self._assert_gate_error(extra_key, "unexpected suite keys")

    def test_gate_missing_top_flag_is_strict_error_but_legacy_loose_warning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "legacy_flag_bundle"
            shutil.copytree(self._bundle_dir, bundle)

            def drop_top_flag(report: dict) -> None:
                del report["all_identifiability_theorems_passed"]

            report = self._mutate_report(bundle, drop_top_flag)
            self.assertNotIn("all_identifiability_theorems_passed", report)
            suite = report["clean_checkout_identifiability_suite"]
            self.assertTrue(suite["all_passed"])
            receipt = json.loads((bundle / "receipt.json").read_text(encoding="utf-8"))
            self.assertIs(receipt["metadata"]["all_identifiability_theorems_passed"], True)

            fragment = "all_identifiability_theorems_passed is missing"
            strict = verify_bundle(bundle, strict=True)
            self.assertFalse(strict["bytes_verified"])
            self.assertTrue(any(fragment in err for err in strict["errors"]), strict["errors"])
            self.assertFalse(any(fragment in warn for warn in strict["warnings"]), strict["warnings"])

            loose = verify_bundle(bundle)
            self.assertTrue(loose["bytes_verified"])
            self.assertEqual(loose["errors"], [])
            self.assertTrue(any(fragment in warn for warn in loose["warnings"]), loose["warnings"])

    def test_gate_kind_binding_between_receipt_and_report(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "kind_bundle"
            shutil.copytree(self._bundle_dir, bundle)
            receipt_path = bundle / "receipt.json"
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["bundle_kind"] = "research_program_status"
            receipt_path.write_text(
                json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
            )
            self._assert_gate_error(
                bundle,
                "is not a gated benchmark kind but receipt outputs declare gate report",
            )

            report_bytes = (bundle / "carbon_partitioning_report.json").read_bytes()
            (bundle / "avascular_diffusion_report.json").write_bytes(report_bytes)
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["bundle_kind"] = "dimensional_avascular_diffusion_benchmark"
            receipt["outputs"]["avascular_diffusion_report.json"] = {
                "sha256": hashlib.sha256(report_bytes).hexdigest(),
                "size_bytes": len(report_bytes),
            }
            receipt["metadata"]["all_analytic_verifications_passed"] = True
            receipt_path.write_text(
                json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
            )
            self._assert_gate_error(bundle, "does not match receipt bundle_kind")

    def test_gate_carbon_top_flag_must_agree_with_suite(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "top_flag_bundle"
            shutil.copytree(self._bundle_dir, bundle)
            self._mutate_report(bundle, lambda report: report.__setitem__("all_identifiability_theorems_passed", False))
            for label, verify in (("strict", lambda: verify_bundle(bundle, strict=True)), ("loose", lambda: verify_bundle(bundle))):
                result = verify()
                self.assertFalse(result["bytes_verified"], label)
                self.assertTrue(
                    any("all_identifiability_theorems_passed must be true" in err for err in result["errors"]),
                    (label, result["errors"]),
                )
                self.assertTrue(
                    any(
                        "disagrees with clean_checkout_identifiability_suite.all_passed" in err
                        for err in result["errors"]
                    ),
                    (label, result["errors"]),
                )

    def test_gate_read_reason_distinguishes_size_from_disk_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "read_reason_bundle"
            shutil.copytree(self._bundle_dir, bundle)
            with mock.patch("wombmodels.bundle_verification.MAX_FILE_BYTES", 1):
                self._assert_gate_error(
                    bundle,
                    "benchmark gate report carbon_partitioning_report.json exceeds the read limit",
                )
            original_read_bytes = Path.read_bytes

            def flaky_read_bytes(self: Path) -> bytes:
                if self.name == "carbon_partitioning_report.json":
                    raise OSError("simulated read failure")
                return original_read_bytes(self)

            with mock.patch.object(Path, "read_bytes", flaky_read_bytes):
                self._assert_gate_error(
                    bundle,
                    "benchmark gate report carbon_partitioning_report.json is not readable from disk",
                )

    def test_build_input_manifest_flat_provenance_helper(self) -> None:
        fig2 = {"source_xlsx_basename": "fig2.xlsx", "source_xlsx_sha256": "a" * 64}
        ed5 = {"source_xlsx_basename": "ed5.xlsx", "source_xlsx_sha256": "b" * 64}
        manifest = cpa._build_input_manifest("mode_x", fig2, ed5)
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["benchmark"], cpa.RESULT_KIND)
        self.assertEqual(manifest["mode"], "mode_x")
        self.assertEqual(manifest["tracked_inputs"], {})
        flat = {key: value for key, value in manifest.items() if key.startswith("solmonson_")}
        self.assertEqual(
            set(flat),
            {
                "solmonson_fig2_basename",
                "solmonson_fig2_sha256",
                "solmonson_fig2_license",
                "solmonson_edfig5_basename",
                "solmonson_edfig5_sha256",
                "solmonson_edfig5_license",
            },
        )
        self.assertEqual(flat["solmonson_fig2_basename"], "fig2.xlsx")
        self.assertEqual(flat["solmonson_fig2_sha256"], "a" * 64)
        self.assertEqual(flat["solmonson_edfig5_basename"], "ed5.xlsx")
        self.assertEqual(flat["solmonson_edfig5_sha256"], "b" * 64)
        self.assertEqual(
            flat["solmonson_fig2_license"],
            "CC BY 4.0 (Solmonson et al. 2022, Nature 604:349-353, MOESM5)",
        )
        self.assertEqual(
            flat["solmonson_edfig5_license"],
            "CC BY 4.0 (Solmonson et al. 2022, Nature 604:349-353, MOESM10)",
        )
        empty = cpa._build_input_manifest("mode_y", None, None)
        self.assertEqual(set(empty), {"schema_version", "benchmark", "mode", "tracked_inputs"})

    def test_benchmark_level_memory_error_maps_to_input_error_with_output_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bench_mem"
            with mock.patch.object(cpa, "_carbon_partitioning_benchmark_impl", side_effect=MemoryError):
                with self.assertRaises(InputError) as ctx:
                    cpa.carbon_partitioning_benchmark(out)
            self.assertIn(str(out), str(ctx.exception))

    @requires_local_evidence("midgestation-frontier-2026-10-09")
    def test_root_flag_discriminates_foreign_cwd_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            unrelated_root = Path(td) / "unrelated-parent"
            unrelated_root.mkdir()
            cwd_before = os.getcwd()
            os.chdir(td)
            try:
                out_unrelated = Path(td) / "with_unrelated_root"
                with contextlib.redirect_stdout(io.StringIO()):
                    rc_unrelated = cli_main([
                        "carbon-partitioning-benchmark",
                        "--root", str(unrelated_root),
                        "--solmonson-fig2", str(FIG2_XLSX),
                        "--out", str(out_unrelated),
                    ])
                out_default = Path(td) / "without_root"
                with contextlib.redirect_stdout(io.StringIO()):
                    rc_default = cli_main([
                        "carbon-partitioning-benchmark",
                        "--solmonson-fig2", str(FIG2_XLSX),
                        "--out", str(out_default),
                    ])
                out_repo_root = Path(td) / "with_repo_root"
                with contextlib.redirect_stdout(io.StringIO()):
                    rc_repo_root = cli_main([
                        "carbon-partitioning-benchmark",
                        "--root", str(REPO_ROOT),
                        "--solmonson-fig2", str(FIG2_XLSX),
                        "--out", str(out_repo_root),
                    ])
            finally:
                os.chdir(cwd_before)
            self.assertEqual(Path(os.getcwd()).resolve(), Path(cwd_before).resolve())
            self.assertEqual(rc_unrelated, 0)
            self.assertEqual(rc_default, 0)
            self.assertEqual(rc_repo_root, 0)
            rep_unrelated = json.loads((out_unrelated / "carbon_partitioning_report.json").read_text(encoding="utf-8"))
            rep_default = json.loads((out_default / "carbon_partitioning_report.json").read_text(encoding="utf-8"))
            rep_repo_root = json.loads((out_repo_root / "carbon_partitioning_report.json").read_text(encoding="utf-8"))
            self.assertIs(rep_unrelated["artifacts_directory_consulted"], False)
            self.assertIs(rep_default["artifacts_directory_consulted"], True)
            self.assertIs(rep_repo_root["artifacts_directory_consulted"], True)

            os.chdir(td)
            try:
                with mock.patch(
                    "wombmodels.cli.carbon_partitioning_benchmark",
                    side_effect=RuntimeError("boom"),
                ):
                    with self.assertRaises(RuntimeError):
                        try:
                            cli_main(["carbon-partitioning-benchmark", "--out", str(Path(td) / "error_out")])
                        finally:
                            err_cwd = os.getcwd()
            finally:
                os.chdir(cwd_before)
            self.assertEqual(Path(os.getcwd()).resolve(), Path(cwd_before).resolve())
            self.assertEqual(Path(err_cwd).resolve(), Path(td).resolve())

    def test_cwd_preserved_when_dispatch_target_raises_without_local_evidence(self) -> None:
        cwd_before = os.getcwd()
        with tempfile.TemporaryDirectory() as td:
            os.chdir(td)
            try:
                with mock.patch(
                    "wombmodels.cli.carbon_partitioning_benchmark",
                    side_effect=RuntimeError("boom"),
                ):
                    with self.assertRaises(RuntimeError):
                        try:
                            cli_main(["carbon-partitioning-benchmark", "--out", str(Path(td) / "error_out")])
                        finally:
                            err_cwd = os.getcwd()
            finally:
                os.chdir(cwd_before)
        self.assertEqual(Path(os.getcwd()).resolve(), Path(cwd_before).resolve())
        self.assertEqual(Path(err_cwd).resolve(), Path(td).resolve())

    def test_is_under_artifacts_dir_authoritative_root_and_dot_default(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            (root / "artifacts").mkdir(parents=True)
            self.assertTrue(_io.is_under_artifacts_dir(root / "artifacts" / "x", repo_root=root))
            self.assertFalse(_io.is_under_artifacts_dir(root / "artifacts-evil" / "x", repo_root=root))
            cwd_before = os.getcwd()
            os.chdir(root)
            try:
                self.assertTrue(_io.is_under_artifacts_dir(Path("artifacts") / "x", repo_root=Path(".")))
            finally:
                os.chdir(cwd_before)

            # The "." sentinel is not an authoritative root: from a cwd outside the root
            # it must fall back to package-root/heuristic detection and still accept the
            # caller's root path, while an explicit root keeps authority over foreign paths.
            outside = Path(td) / "cwd_outside"
            outside.mkdir()
            os.chdir(outside)
            try:
                self.assertTrue(_io.is_under_artifacts_dir(root / "artifacts" / "x", repo_root=Path(".")))
                self.assertFalse(
                    _io.is_under_artifacts_dir(Path(td) / "elsewhere" / "artifacts" / "x", repo_root=root)
                )
            finally:
                os.chdir(cwd_before)

    def test_workbook_memory_error_maps_to_input_error_and_cli_exit_2(self) -> None:
        # Reader-level MemoryError is relabelled with the caller's workbook label.
        with tempfile.TemporaryDirectory() as td:
            workbook = Path(td) / "big.xlsx"
            workbook.write_bytes(b"not read because read_bounded_file is patched")
            with mock.patch.object(cpa, "read_bounded_file", side_effect=MemoryError):
                with self.assertRaises(InputError) as ctx:
                    cpa.read_safe_ooxml_workbook(workbook, "labelled memory workbook")
            self.assertIn("labelled memory workbook", str(ctx.exception))

            out = Path(td) / "mem_bundle"
            stderr = io.StringIO()
            with mock.patch(
                "wombmodels.cli.carbon_partitioning_benchmark", side_effect=MemoryError("too big")
            ):
                with contextlib.redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as caught:
                        cli_main(["carbon-partitioning-benchmark", "--out", str(out)])
            self.assertEqual(caught.exception.code, 2)
            self.assertNotIn("Traceback", stderr.getvalue())
            self.assertIn("out of memory", stderr.getvalue())

    def test_preflight_rejections_and_csv_md_sanitization(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            # Existing --out rejected
            existing = td_path / "exists"
            existing.mkdir()
            with self.assertRaises(InputError):
                cpa.carbon_partitioning_benchmark(existing)

            # Missing opt-in Fig2 rejected before computation
            with self.assertRaises(InputError):
                cpa.carbon_partitioning_benchmark(
                    td_path / "out_missing",
                    solmonson_fig2_xlsx=td_path / "does_not_exist.xlsx",
                )

            # Symlink opt-in ED5 rejected before computation
            real_f = td_path / "dummy.xlsx"
            real_f.write_bytes(b"abc")
            sym_f = td_path / "link.xlsx"
            os.symlink(real_f, sym_f)
            with self.assertRaises(InputError):
                cpa.carbon_partitioning_benchmark(
                    td_path / "out_sym",
                    solmonson_edfig5_xlsx=sym_f,
                )

        # Formula neutralization and inline Markdown sanitization helpers
        self.assertEqual(neutralize_csv_formula("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0")
        self.assertNotIn("|", sanitize_md_inline("a|b<script>`x`"))

    @requires_local_evidence("midgestation-frontier-2026-10-09")
    def test_opt_in_local_solmonson_2022_fig2_and_edfig5_empirical_and_replay(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out1 = Path(td) / "solmonson_run1"
            out2 = Path(td) / "solmonson_run2"
            with contextlib.redirect_stdout(io.StringIO()):
                rc1 = cli_main([
                    "carbon-partitioning-benchmark",
                    "--solmonson-fig2", str(FIG2_XLSX),
                    "--solmonson-edfig5", str(EDFIG5_XLSX),
                    "--out", str(out1),
                ])
                rc2 = cli_main([
                    "carbon-partitioning-benchmark",
                    "--solmonson-fig2", str(FIG2_XLSX),
                    "--solmonson-edfig5", str(EDFIG5_XLSX),
                    "--out", str(out2),
                ])
            self.assertEqual(rc1, 0)
            self.assertEqual(rc2, 0)

            v1 = verify_bundle(out1, strict=True)
            v2 = verify_bundle(out2, strict=True)
            self.assertTrue(v1["bytes_verified"] and not v1["errors"])
            self.assertTrue(v2["bytes_verified"] and not v2["errors"])
            # Deterministic byte-for-byte replay
            self.assertEqual(v1["receipt_sha256"], v2["receipt_sha256"])

            rep = json.loads((out1 / "carbon_partitioning_report.json").read_text(encoding="utf-8"))
            rec1 = json.loads((out1 / "receipt.json").read_text(encoding="utf-8"))
            self.assertIs(type(rep["schema_version"]), int)
            self.assertEqual(rep["schema_version"], 1)
            self.assertEqual(rep["bundle_kind"], cpa.RESULT_KIND)
            self.assertEqual(rep["kind"], cpa.RESULT_KIND)
            self.assertEqual(rep["decision_authorization"], "D29")
            self.assertEqual(
                rep["species_and_material_scope"],
                "mus_musculus_midgestation_13c_15n_carbon_partitioning_and_identifiability",
            )
            self.assertEqual(
                rep["developmental_stage"],
                "mouse_e9p5_e10p5_placenta_and_embryo_plus_synthetic_identifiability",
            )
            self.assertEqual(rep["scientific_review"], "not_established_by_this_tool")
            self.assertIs(rep["artifacts_directory_consulted"], True)
            opt_in_false_keys = (
                "biological_validation_claim",
                "clinical_setpoints",
                "procurement_authorized",
                "protocol_instruction",
                "cross_species_pooling",
                "author_contacted",
            )
            for key in opt_in_false_keys:
                self.assertIs(rep[key], False, f"Opt-in top-level {key} must be literal False")
            meta1 = rec1["metadata"]
            for key in (
                "decision_authorization",
                "species_and_material_scope",
                "developmental_stage",
                "scientific_review",
                "artifacts_directory_consulted",
                *opt_in_false_keys,
            ):
                self.assertIs(type(rep[key]), type(meta1[key]), f"Opt-in {key} type must match receipt metadata")
                self.assertEqual(rep[key], meta1[key], f"Opt-in {key} must match receipt metadata")
            g1 = rep["guardrails"]
            self.assertIs(type(g1["biological_gates_advanced"]), int)
            self.assertEqual(g1["biological_gates_advanced"], 0)
            self.assertIs(g1["artifacts_directory_consulted"], True)
            for key in (*opt_in_false_keys, "formulas_executed"):
                self.assertIs(g1[key], False, f"Opt-in guardrail {key} must be literal False")
            for fpath in sorted(out1.iterdir()):
                if fpath.is_file():
                    _assert_no_host_path_leak(self, fpath.read_bytes(), REPO_ROOT, Path(td), label=fpath.name)

            # Figure 2 assertions
            f2 = rep["opt_in_solmonson_fig2"]
            self.assertEqual(f2["raw_formula_cells_detected"], 0)
            self.assertEqual(f2["figure_2b_glucose_transfer"]["sample_counts"], {"blood": 25, "placenta": 37, "embryo": 37})
            self.assertTrue(f2["figure_2b_glucose_transfer"]["kinetic_fit"]["destructive_serial_litter_sampling"])
            self.assertFalse(f2["figure_2b_glucose_transfer"]["kinetic_fit"]["same_embryo_longitudinal_trajectory"])
            self.assertEqual(f2["figure_2c_glutamine_transfer"]["sample_counts"], {"blood": 14, "placenta": 18, "embryo": 18})
            quirks = f2["figure_2c_glutamine_transfer"]["source_quirks"]
            self.assertEqual(len(quirks), 1)
            self.assertEqual(quirks[0]["cell_ref"], "E17")
            self.assertEqual(quirks[0]["raw_tissue_header"], "BLOOD")
            self.assertEqual(quirks[0]["sample_id"], "WT111.P1.30")
            self.assertTrue(f2["figure_2d_g6p_shuffling"]["decompositions"]["placenta"]["180min"]["g6p_m4_gt_m3"])
            self.assertTrue(f2["figure_2d_g6p_shuffling"]["decompositions"]["embryo"]["180min"]["g6p_m4_gt_m3"])
            self.assertAlmostEqual(f2["figure_2d_g6p_shuffling"]["decompositions"]["placenta"]["180min"]["f_hk"], 0.1270, places=3)
            self.assertAlmostEqual(f2["figure_2d_g6p_shuffling"]["decompositions"]["embryo"]["180min"]["f_hk"], 0.4729, places=3)
            self.assertEqual(f2["figure_2e_ppp_purine_routing"]["embryo"]["n_samples"], 13)
            self.assertEqual(f2["figure_2f_15n_glutamine"]["embryo"]["n_samples"], 10)

            # Extended Data 5d assertions
            ed5d = rep["opt_in_solmonson_edfig5"]["extended_data_5d"]
            self.assertTrue(ed5d["b22_b23_label_formula_inversion_detected"])
            self.assertEqual(len(ed5d["cross_specimen_denominator_anomalies"]), 2)
            self.assertEqual(
                {a["embryo_sample_id"] for a in ed5d["cross_specimen_denominator_anomalies"]},
                {"202 E5", "F1.E8"},
            )
            self.assertEqual(ed5d["block2_e95_placenta_to_embryo"]["n_paired_specimens"], 39)
            self.assertEqual(ed5d["block3_e105_placenta_to_embryo"]["n_paired_specimens"], 95)
            q_recs = ed5d["block3_e105_placenta_to_embryo"]["question_mark_genotype_records"]
            self.assertEqual(len(q_recs), 1)
            self.assertEqual(q_recs[0]["placenta_sample_id"], "N300.P8")
            self.assertEqual(q_recs[0]["embryo_sample_id"], "N300.E8")

            # Extended Data 5g assertions (139 placentas, E10.5 MUT Cit2/Pyr3 inversion vs Suc2/Cit2 & Mal2/Cit2)
            ed5g = rep["opt_in_solmonson_edfig5"]["extended_data_5g"]
            self.assertEqual(ed5g["total_placentas"], 139)
            self.assertEqual(ed5g["raw_region_formula_cells"], 0)
            self.assertEqual(ed5g["derived_region_formula_audit"]["total_formula_cells"], 1558)
            self.assertEqual(ed5g["derived_region_formula_audit"]["plain_formulas"], 6)
            self.assertEqual(ed5g["derived_region_formula_audit"]["shared_formula_masters"], 34)
            self.assertEqual(ed5g["derived_region_formula_audit"]["shared_formula_followers"], 1518)
            self.assertEqual(len(ed5g["natural_abundance_clamped_cells"]), 1)
            self.assertEqual(ed5g["natural_abundance_clamped_cells"][0]["cell_ref"], "AR38")

            contrast = ed5g["e105_mut_vs_wt_contrast"]
            self.assertTrue(contrast["cit2_over_pyr3_inverts_upward_in_mut"])
            self.assertTrue(contrast["precursor_invariant_suc2_and_mal2_drop_in_mut"])
            self.assertAlmostEqual(contrast["wt_cit2_over_pyr3_rom"], 0.6988, places=3)
            self.assertAlmostEqual(contrast["mut_cit2_over_pyr3_rom"], 0.9192, places=3)
            self.assertAlmostEqual(contrast["wt_suc2_over_cit2_rom"], 0.8034, places=3)
            self.assertAlmostEqual(contrast["mut_suc2_over_cit2_rom"], 0.6571, places=3)
            self.assertAlmostEqual(contrast["wt_mal2_over_cit2_rom"], 0.6956, places=3)
            self.assertAlmostEqual(contrast["mut_mal2_over_cit2_rom"], 0.5226, places=3)

            # Reproduction plan records both opt-in flags plus explicit --root forwarding
            plan = json.loads((out1 / "reproduction_plan.json").read_text(encoding="utf-8"))
            self.assertIn("--solmonson-fig2", plan["command"])
            self.assertIn("--solmonson-edfig5", plan["command"])
            self.assertIn("--root <repo-root>", plan["command"])

            inp1 = json.loads((out1 / "input_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(
                inp1["opt_in_external_inputs"],
                {
                    "solmonson_fig2_basename": FIG2_XLSX.name,
                    "solmonson_fig2_sha256": hashlib.sha256(FIG2_XLSX.read_bytes()).hexdigest(),
                    "solmonson_fig2_license": "CC BY 4.0 (Solmonson et al. 2022, Nature 604:349-353, MOESM5)",
                    "solmonson_edfig5_basename": EDFIG5_XLSX.name,
                    "solmonson_edfig5_sha256": hashlib.sha256(EDFIG5_XLSX.read_bytes()).hexdigest(),
                    "solmonson_edfig5_license": "CC BY 4.0 (Solmonson et al. 2022, Nature 604:349-353, MOESM10)",
                },
            )

            # Opt-in workbook placed outside artifacts/ must report artifacts_directory_consulted=False across all surfaces
            ext_fig2 = Path(td) / "external_solmonson_fig2.xlsx"
            shutil.copy2(FIG2_XLSX, ext_fig2)
            out_ext = Path(td) / "solmonson_ext_only"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_ext = cli_main([
                    "carbon-partitioning-benchmark",
                    "--solmonson-fig2", str(ext_fig2),
                    "--out", str(out_ext),
                ])
            self.assertEqual(rc_ext, 0)
            v_ext = verify_bundle(out_ext, strict=True)
            self.assertTrue(v_ext["bytes_verified"] and not v_ext["errors"])
            rep_ext = json.loads((out_ext / "carbon_partitioning_report.json").read_text(encoding="utf-8"))
            rec_ext = json.loads((out_ext / "receipt.json").read_text(encoding="utf-8"))
            inp_ext = json.loads((out_ext / "input_manifest.json").read_text(encoding="utf-8"))
            plan_ext = json.loads((out_ext / "reproduction_plan.json").read_text(encoding="utf-8"))
            self.assertIs(rep_ext["artifacts_directory_consulted"], False)
            self.assertIs(rep_ext["guardrails"]["artifacts_directory_consulted"], False)
            self.assertIs(rec_ext["metadata"]["artifacts_directory_consulted"], False)
            self.assertNotIn("artifacts_directory_consulted", inp_ext)
            self.assertIs(rep_ext["inputs"]["opt_in_solmonson_fig2_supplied"], True)
            self.assertIs(rep_ext["inputs"]["opt_in_solmonson_edfig5_supplied"], False)
            self.assertIn("--solmonson-fig2", plan_ext["command"])
            self.assertNotIn("--solmonson-edfig5", plan_ext["command"])
            self.assertIn("--root <repo-root>", plan_ext["command"])
            self.assertEqual(
                inp_ext["opt_in_external_inputs"],
                {
                    "solmonson_fig2_basename": ext_fig2.name,
                    "solmonson_fig2_sha256": hashlib.sha256(ext_fig2.read_bytes()).hexdigest(),
                    "solmonson_fig2_license": "CC BY 4.0 (Solmonson et al. 2022, Nature 604:349-353, MOESM5)",
                },
            )

            # Same workbook bytes (same basename) under artifacts/ vs a temp dir yield identical
            # manifest bytes and input_sha256: location alone must not perturb the receipt.
            copy_dir = Path(td) / "byte_identical_copy"
            copy_dir.mkdir()
            same_name_fig2 = copy_dir / FIG2_XLSX.name
            shutil.copy2(FIG2_XLSX, same_name_fig2)
            out_art = Path(td) / "solmonson_artifacts_fig2"
            out_copy = Path(td) / "solmonson_copy_fig2"
            cwd_before = os.getcwd()
            with tempfile.TemporaryDirectory() as cwd_td:
                os.chdir(cwd_td)
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        rc_art = cli_main([
                            "carbon-partitioning-benchmark",
                            "--root", str(REPO_ROOT),
                            "--solmonson-fig2", str(FIG2_XLSX),
                            "--out", str(out_art),
                        ])
                finally:
                    os.chdir(cwd_before)
            with contextlib.redirect_stdout(io.StringIO()):
                rc_copy = cli_main([
                    "carbon-partitioning-benchmark",
                    "--solmonson-fig2", str(same_name_fig2),
                    "--out", str(out_copy),
                ])
            self.assertEqual(rc_art, 0)
            self.assertEqual(rc_copy, 0)
            rec_art = json.loads((out_art / "receipt.json").read_text(encoding="utf-8"))
            rec_copy = json.loads((out_copy / "receipt.json").read_text(encoding="utf-8"))
            self.assertIs(rec_art["metadata"]["artifacts_directory_consulted"], True)
            self.assertIs(rec_copy["metadata"]["artifacts_directory_consulted"], False)
            self.assertEqual(rec_art["input_sha256"], rec_copy["input_sha256"])
            self.assertEqual(
                (out_art / "input_manifest.json").read_bytes(),
                (out_copy / "input_manifest.json").read_bytes(),
            )


if __name__ == "__main__":
    unittest.main()
