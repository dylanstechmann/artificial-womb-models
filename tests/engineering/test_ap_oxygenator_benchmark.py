"""Tests for Wave D Module 3A: Artificial Placenta Oxygenator, Cannulation Hydraulics & Hemolysis Benchmark."""
from __future__ import annotations

import ast
import contextlib
import csv
import io
import json
import math
import os
import tempfile
import time
import unittest
import warnings
from unittest import mock
import zipfile
from pathlib import Path

from local_evidence import requires_local_evidence
from wombmodels.artifacts import (
    DIMENSIONAL_BUNDLE_KINDS,
    EMPIRICAL_BENCHMARK_BUNDLE_KINDS,
    SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS,
    InputError,
    TrackedInputMissingError,
    VerificationGateError,
    sha256,
)
from wombmodels.benchmarks import _io, ap_oxygenator_audit as audit
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main as cli_main
from wombmodels.engineering import ap_oxygenator_hydraulics as ap

ROOT = Path(__file__).resolve().parents[2]

try:
    from tests.host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak
except ModuleNotFoundError:
    from host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak


def _make_heyer2025_xml(
    *,
    neo_sd: str = "0.05",
    por_sd: str = "0.04",
    por_n: str = "7",
    extra_text: str = "and ",
    row_val: str = "0.10",
) -> bytes:
    body_rows = "".join(f"<tr><td>{i}</td><td>{row_val}</td></tr>" for i in range(1, 10))
    return (
        "<article>"
        f"<table-wrap id='T1'><table><tbody>{body_rows}</tbody></table></table-wrap>"
        "<disp-formula id='disp-formula1'><mfrac><mi>x</mi><mrow><mn>1000</mn><mi>Q</mi></mrow></mfrac></disp-formula>"
        f"<p>The mean NIH of the neonatal blood was calculated to be 0.15 g 100 L-1 (SD {neo_sd}). "
        f"The mean NIH of porcine blood was determined to be 0.10 g 100 L-1 (SD {por_sd}). "
        "The mean delta of the free plasma hemoglobin (dpfHb) values were 33.15 mg dl-1 (SD 10.0) "
        "for porcine and 54.33 mg dl-1 (SD 15.0) for neonatal blood. "
        f"10 experiments with porcine blood have been performed, from which 3 were excluded "
        f"{extra_text}resulted in n = {por_n} experiments. "
        "A priming volume of 55 ml was used. "
        "Samples of 1 ml were taken at 0 min, 60 min, 90 min, 120 min and 240 min.</p>"
        "</article>"
    ).encode("utf-8")


def _make_blauvelt_doc_xml(weight_cell: str = "500 - 1500 g", pf_rate: str = "120") -> bytes:
    return (
        "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
        "<w:body><w:tbl>"
        "<w:tr><w:tc><w:p><w:r><w:t>Weight</w:t></w:r></w:p></w:tc>"
        f"<w:tc><w:p><w:r><w:t>{weight_cell}</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>Placental Flow</w:t></w:r></w:p></w:tc>"
        f"<w:tc><w:p><w:r><w:t>{pf_rate} mL/kg/min</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>Flow Rate</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>60 - 120 mL/min</w:t></w:r></w:p></w:tc></w:tr>"
        "</w:tbl></w:body></w:document>"
    ).encode("utf-8")


def _make_docx_bytes(doc_xml: bytes, *, extra_entries: list[tuple[str, bytes]] = ()) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc_xml)
        for name, data in extra_entries:
            zf.writestr(name, data)
    return buf.getvalue()


def _make_blauvelt_docx(weight_cell: str = "500 - 1500 g", pf_rate: str = "120") -> bytes:
    return _make_docx_bytes(_make_blauvelt_doc_xml(weight_cell, pf_rate))


class ApOxygenatorPhysicsTests(unittest.TestCase):
    def test_bundle_kind_registration_is_empirical_dimensional(self) -> None:
        self.assertIn(audit.RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(audit.RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertIn(audit.RESULT_KIND, EMPIRICAL_BENCHMARK_BUNDLE_KINDS)
        self.assertNotIn(audit.RESULT_KIND, SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS)
        self.assertNotIn(audit.RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)

    def test_pinned_verification_suite_passes_all_six_gates(self) -> None:
        suite = ap.run_ap_engineering_verification_suite()
        self.assertTrue(suite["all_passed"], suite["failed_cases"])
        self.assertEqual(suite["failed_cases"], [])
        self.assertEqual(
            {c["case"] for c in suite["checks"]},
            ap.AP_VERIFICATION_CHECK_IDS,
        )

    def test_ntu_effectiveness_arrangements_and_monotonicity(self) -> None:
        # Countercurrent >= cocurrent for any positive NTU and Cr > 0
        for ntu in (0.2, 1.0, 3.0):
            eps_const = ap.ntu_effectiveness(ntu, 0.0, flow_arrangement="constant_sweep")
            eps_counter = ap.ntu_effectiveness(ntu, 0.5, flow_arrangement="countercurrent")
            eps_co = ap.ntu_effectiveness(ntu, 0.5, flow_arrangement="cocurrent")
            self.assertGreater(eps_const, eps_counter)
            self.assertGreater(eps_counter, eps_co)
        # Cr == 1 limit: NTU / (1 + NTU)
        self.assertAlmostEqual(
            ap.ntu_effectiveness(2.0, 1.0, flow_arrangement="countercurrent"),
            2.0 / 3.0,
            places=12,
        )
        # Default flow_arrangement == "constant_sweep", and invalid arrangement fails BEFORE ntu==0/Cr==0 early returns
        self.assertEqual(
            ap.ntu_effectiveness(1.0),
            ap.ntu_effectiveness(1.0, 0.0, flow_arrangement="constant_sweep"),
        )
        for bad_ntu, bad_cr in ((0.0, 0.5), (1.0, 0.0), (1.0, 0.5)):
            with self.assertRaises(InputError):
                ap.ntu_effectiveness(bad_ntu, bad_cr, flow_arrangement="invalid")

    def test_species_separation_fetal_hbf_vs_adult_porcine(self) -> None:
        fetal = ap.BLOOD_PROFILES["human_fetal_hbf"]
        porcine = ap.BLOOD_PROFILES["adult_porcine_iso7199"]
        # At identical 25 mmHg pO2, left-shifted HbF has strictly higher sO2 than adult porcine blood
        s_f = ap.blood_o2_content_mL_dL(25.0, fetal)["so2_fraction"]
        s_p = ap.blood_o2_content_mL_dL(25.0, porcine)["so2_fraction"]
        self.assertGreater(s_f, s_p + 0.25)

    def test_invalid_inputs_and_xml_security_rejected_fail_closed(self) -> None:
        with self.assertRaises(InputError):
            ap.hill_so2(-1.0, 20.0, 2.7)
        with self.assertRaises(InputError):
            ap.barrer_to_permeance_mL_m2_s_mmHg(309.5, 0.0)
        with self.assertRaises(InputError):
            ap.cumulative_hemolysis_index([], ap.HEMOLYSIS_LAWS["zhang_2011"])
        with self.assertRaises(InputError):
            ap.compute_astm_nih(
                delta_pfhb_mg_dL=10.0,
                circuit_volume_mL=55.0,
                hematocrit_pct=40.0,
                blood_flow_mL_min=0.0,
                duration_min=240.0,
            )
        # XML entity expansion / inline DTD internal subset & structural bombs rejected
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            bad_xml = tmp / "xxe.xml"
            bad_xml.write_bytes(
                b'<?xml version="1.0"?><!DOCTYPE root [<!ENTITY lol "boom">]><root>&lol;</root>'
            )
            with self.assertRaisesRegex(InputError, "DOCTYPE|entity"):
                audit.analyze_opt_in_hoyos_xml(bad_xml)

            attr_bomb = b"<root " + b" ".join(f'a{i}="1"'.encode() for i in range(600)) + b"/>"
            with self.assertRaisesRegex(InputError, "attribute cap"):
                _io.parse_safe_xml_bytes(attr_bomb, "attr_bomb")
            depth_bomb = b"<a>" * 260 + b"</a>" * 260
            with self.assertRaisesRegex(InputError, "depth cap"):
                _io.parse_safe_xml_bytes(depth_bomb, "depth_bomb")

            # Malformed Hoyos/Heyer2025/Heyer2026 XML and corrupt DOCX deflate fail closed as InputError
            bad_hoyos = tmp / "bad_hoyos.xml"
            bad_hoyos.write_bytes(
                b"<article><table-wrap id='T1'><table><tbody>"
                + b"<tr><td>x</td><td>y</td><td>1</td><td>2</td><td>3</td><td>4</td><td>7</td><td>VA</td></tr>" * 15
                + b"</tbody></table></table-wrap></article>"
            )
            with self.assertRaises(InputError):
                audit.analyze_opt_in_hoyos_xml(bad_hoyos)

            bad_h26 = tmp / "bad_h26.xml"
            bad_h26.write_bytes(
                b"<article><table-wrap id='T1'><table><thead><tr><th>a</th></tr></thead>"
                b"<tbody><tr><td>row</td><td>bad</td><td>0.1</td><td>0.2</td><td>0.3</td><td>0.4</td></tr></tbody>"
                b"</table></table-wrap></article>"
            )
            with self.assertRaises(InputError):
                audit.analyze_opt_in_heyer2026_xml(bad_h26)

            fake_h25 = tmp / "fake_h25.xml"
            fake_h25.write_bytes(
                b"<article><table-wrap id='T1'><table><tbody><tr><td>1</td></tr></tbody></table></table-wrap>"
                b"<disp-formula id='disp-formula1'>x</disp-formula></article>"
            )
            with self.assertRaises(InputError):
                audit.analyze_opt_in_heyer2025_xml(fake_h25)

            bad_docx = tmp / "corrupt.docx"
            raw_z = bytearray(
                _make_docx_bytes(
                    b"<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'><w:body/></w:document>"
                )
            )
            idx = raw_z.find(b"word/document.xml") + len(b"word/document.xml") + 2
            raw_z[idx] ^= 0xFF
            bad_docx.write_bytes(bytes(raw_z))
            with self.assertRaises(InputError):
                audit.analyze_opt_in_blauvelt_files(None, bad_docx)

            # Dangling symlink --out rejected (guarded for unprivileged Windows)
            dangling = tmp / "dangling_out"
            try:
                dangling.symlink_to(tmp / "nonexistent_target")
            except (OSError, NotImplementedError):
                pass
            else:
                with self.assertRaises(InputError):
                    audit.ap_oxygenator_benchmark(ROOT, dangling)

        # Degenerate OxygenatorGeometry & NaN Pareto objectives rejected fail-closed
        with self.assertRaises(InputError):
            ap.OxygenatorGeometry(
                name="bad", membrane_kind="hollow_fiber_pmp",
                exchange_area_m2=0.1, priming_volume_mL=0.0, hydraulic_diameter_m=300e-6,
                blood_path_length_m=0.04, membrane_thickness_m=50e-6,
                membrane_permeability_o2_barrer=120.0, membrane_permeability_co2_barrer=520.0,
            )

        with self.assertRaises(InputError):
            ap.OxygenatorGeometry(
                name="bad2", membrane_kind="hollow_fiber_pmp",
                exchange_area_m2=0.1, priming_volume_mL=10.0, hydraulic_diameter_m=300e-6,
                blood_path_length_m=-0.04, membrane_thickness_m=50e-6,
                membrane_permeability_o2_barrer=120.0, membrane_permeability_co2_barrer=520.0,
            )

        with self.assertRaises(InputError):
            ap.extract_pareto_frontier(
                [{"id": "good", "x": 1.0, "y": 10.0}, {"id": "nan", "x": float("nan"), "y": 20.0}],
                minimize_keys=("x",),
                maximize_keys=("y",),
            )

        # Stiff high-NTU low-flow axial ODE auto-refines cleanly with < 1e-12 mass balance
        big_geom = ap.OxygenatorGeometry(
            name="stiff_high_ntu", membrane_kind="microfluidic_pdms",
            exchange_area_m2=0.50, priming_volume_mL=20.0, hydraulic_diameter_m=100e-6,
            blood_path_length_m=0.04, membrane_thickness_m=20e-6,
            membrane_permeability_o2_barrer=309.5, membrane_permeability_co2_barrer=1700.0,
        )
        stiff_sol = ap.solve_oxygenator_axial_ode(
            big_geom,
            ap.BLOOD_PROFILES["human_fetal_hbf"],
            blood_flow_mL_min=5.0,
            sweep_flow_mL_min=20.0,
            inlet_po2_mmHg=20.0,
            inlet_pco2_mmHg=50.0,
            n_steps=40,
        )
        self.assertLess(float(stiff_sol["o2_mass_balance_rel_residual"]), 1e-12)
        self.assertLess(float(stiff_sol["co2_mass_balance_rel_residual"]), 1e-12)

    def test_hemolysis_sensitivity_envelope_saturates_extreme_shear_cleanly(self) -> None:
        # 1. Physiological shear: non-saturated, values preserved verbatim
        phys = ap.hemolysis_sensitivity_envelope([(12.0, 0.5)])
        for law_id, law in ap.HEMOLYSIS_LAWS.items():
            row = phys[law_id]
            self.assertIs(row["loop_hi_saturated"], False)
            self.assertEqual(row["loop_hi"], row["loop_hi_unclamped"])
            self.assertLess(float(row["loop_hi"]), 1.0)
            expected_hi_single = ap.cumulative_hemolysis_index([(12.0, 0.5)], law)
            expected_hi_loop = expected_hi_single * (float(row["loop_passes"]) ** law.beta_time)
            self.assertAlmostEqual(float(row["loop_hi"]), expected_hi_loop, places=15)

        # 2. Zero shear: exact zero without saturation
        zero_env = ap.hemolysis_sensitivity_envelope([(0.0, 1.0)])
        for row in zero_env.values():
            self.assertIs(row["loop_hi_saturated"], False)
            self.assertEqual(row["loop_hi"], 0.0)
            self.assertEqual(row["loop_hi_unclamped"], 0.0)
            self.assertEqual(row["predicted_nih_g_per_100L"], 0.0)

        # 3. Mixed saturation regime: high-exponent Giersiepen saturates while lower-envelope Zhang stays < 1.0
        mixed = ap.hemolysis_sensitivity_envelope([(200.0, 1.0)])
        self.assertIs(mixed["giersiepen_1990"]["loop_hi_saturated"], True)
        self.assertEqual(mixed["giersiepen_1990"]["loop_hi"], 1.0)
        self.assertGreater(float(mixed["giersiepen_1990"]["loop_hi_unclamped"]), 1.0)
        self.assertIs(mixed["zhang_2011"]["loop_hi_saturated"], False)
        self.assertEqual(mixed["zhang_2011"]["loop_hi"], mixed["zhang_2011"]["loop_hi_unclamped"])
        self.assertLess(float(mixed["zhang_2011"]["loop_hi"]), 1.0)

        # 4. Extreme non-physiological shear (previously triggered compute_astm_nih 1e6 mg/dL cap)
        for exposures in ([(500.0, 1.0)], [(1000.0, 10.0)], [(1e5, 1e6)]):
            with self.subTest(exposures=exposures):
                ext = ap.hemolysis_sensitivity_envelope(
                    exposures,
                    hemoglobin_g_per_dL=30.0,
                    hematocrit_pct=85.0,
                    blood_flow_mL_min=66.6,
                    circuit_volume_mL=20.0,
                    duration_min=240.0,
                )
                expected_dpfhb = (1.0 * 30.0 * 1000.0) / 0.15  # 200,000 mg/dL <= 1e6
                expected_n_passes = (66.6 * 240.0) / 20.0
                expected_nih = (30.0 * 1000.0) / expected_n_passes
                for row in ext.values():
                    self.assertIs(row["loop_hi_saturated"], True)
                    self.assertEqual(row["loop_hi"], 1.0)
                    self.assertGreater(float(row["loop_hi_unclamped"]), 1.0)
                    self.assertAlmostEqual(float(row["predicted_delta_pfhb_mg_dL"]), expected_dpfhb, places=9)
                    self.assertAlmostEqual(float(row["predicted_nih_g_per_100L"]), expected_nih, places=12)
                json.dumps(ext, allow_nan=False)

    def test_extreme_float_underflow_overflow_and_malformed_inputs_fail_closed(self) -> None:
        # Direct compute_astm_nih underflow (Q*dT -> 0) and overflow (NIH -> inf) fail closed as InputError
        with self.assertRaises(InputError):
            ap.compute_astm_nih(
                delta_pfhb_mg_dL=10.0,
                circuit_volume_mL=50.0,
                hematocrit_pct=30.0,
                blood_flow_mL_min=1e-200,
                duration_min=1e-200,
            )
        with self.assertRaises(InputError):
            ap.compute_astm_nih(
                delta_pfhb_mg_dL=1e6,
                circuit_volume_mL=1e6,
                hematocrit_pct=0.0,
                blood_flow_mL_min=1e-300,
                duration_min=1.0,
            )
        # hemolysis_sensitivity_envelope loop-pass overflow / underflow
        with self.assertRaises(InputError):
            ap.hemolysis_sensitivity_envelope([(12.0, 0.5)], circuit_volume_mL=1e-305)
        with self.assertRaises(InputError):
            ap.hemolysis_sensitivity_envelope([(12.0, 0.5)], blood_flow_mL_min=1e-200, duration_min=1e-200)
        # Malformed exposures elements & invalid HemolysisLaw fail closed
        with self.assertRaises(InputError):
            ap.cumulative_hemolysis_index([123], ap.HEMOLYSIS_LAWS["zhang_2011"])  # type: ignore[list-item]
        with self.assertRaises(InputError):
            ap.cumulative_hemolysis_index([(10.0, 1.0)], "not_a_law")  # type: ignore[arg-type]
        with self.assertRaises(InputError):
            ap.HemolysisLaw("bad", "bad", 1e-6, 2.0, 0.0)
        with self.assertRaises(InputError):
            ap.BloodGasProfile("bad", "bad", -1.0, 36.0, 20.0, 2.7, 7.4, -0.48, 25.0, 5.0)
        with self.assertRaises(InputError):
            ap.ConduitSegment("bad", 0.0, 0.04)
        # Subnormal/extreme hydraulic, permeance, linear-Henry, and allometric scaling boundaries
        with self.assertRaises(InputError):
            ap.segment_hydraulics(ap.ConduitSegment("tiny", 1e-100, 0.04), 66.6)
        with self.assertRaises(InputError):
            ap.segment_hydraulics(ap.ConduitSegment("tiny_ovf", 1e-80, 10.0), 1e5)
        with self.assertRaises(InputError):
            ap.oxygenator_hydraulics(
                ap.OxygenatorGeometry("g", "hollow_fiber_pmp", 0.1, 10.0, 1e-200, 0.04, 50e-6, 120.0, 520.0),
                60.0,
            )
        with self.assertRaises(InputError):
            ap.oxygenator_hydraulics(
                ap.OxygenatorGeometry("g", "hollow_fiber_pmp", 0.1, 1e-310, 300e-6, 10.0, 50e-6, 120.0, 520.0),
                1e5,
            )
        with self.assertRaises(InputError):
            ap.barrer_to_permeance_mL_m2_s_mmHg(1e8, 1e-310)
        with self.assertRaises(InputError):
            ap.po2_from_o2_content_mmHg(
                100.0,
                ap.BloodGasProfile("p", "p", 0.0, 0.0, 20.0, 2.7, 7.4, -0.48, 25.0, 5.0, alpha_o2_mL_dL_mmHg=1e-310),
            )
        with self.assertRaises(InputError):
            ap.term_vs_periviable_scaling_wall(term_mass_g=1e5, periviable_mass_g=1e-250)
        with self.assertRaises(InputError):
            audit.analyze_tracked_bonds_and_weiner_guards({"observations": []}, {"observations": []})

    def test_wave_d_r4_exact_pareto_ntu_hill_co2_davenport_ode_and_hydraulics_hardening(self) -> None:
        # 1. Exact Pareto dominance: 3-cycle within 1.6e-12 stays non-empty (all 3 points)
        cycle = [
            {"design_id": "a", "x": 0.0, "y": 0.8e-12, "z": 1.6e-12},
            {"design_id": "b", "x": 1.6e-12, "y": 0.0, "z": 0.8e-12},
            {"design_id": "c", "x": 0.8e-12, "y": 1.6e-12, "z": 0.0},
        ]
        front_c, idx_c = ap.extract_pareto_frontier(cycle, minimize_keys=("x", "y", "z"), maximize_keys=())
        self.assertEqual(idx_c, [0, 1, 2])
        self.assertEqual(len(front_c), 3)
        for i, row in enumerate(cycle):
            row["pareto_non_dominated"] = i in idx_c
        suite_c = ap.run_ap_engineering_verification_suite(
            pareto_24wk_sweep={
                "candidates": cycle,
                "minimize_objectives": ["x", "y", "z"],
                "maximize_objectives": [],
            }
        )
        gate6_c = [c for c in suite_c["checks"] if c["case"] == "pareto_frontier_dominance_invariant"][0]
        self.assertTrue(gate6_c["passed"])

        # 3-point chain within 1.6e-12: exact dominance keeps only index 0 and dominates rest
        chain = [
            {"design_id": "p0", "x": 0.0},
            {"design_id": "p1", "x": 0.8e-12},
            {"design_id": "p2", "x": 1.6e-12},
        ]
        front_ch, idx_ch = ap.extract_pareto_frontier(chain, minimize_keys=("x",), maximize_keys=())
        self.assertEqual(idx_ch, [0])
        self.assertEqual(len(front_ch), 1)
        for i, row in enumerate(chain):
            row["pareto_non_dominated"] = i in idx_ch
        suite_ch = ap.run_ap_engineering_verification_suite(
            pareto_24wk_sweep={
                "candidates": chain,
                "minimize_objectives": ["x"],
                "maximize_objectives": [],
            }
        )
        gate6_ch = [c for c in suite_ch["checks"] if c["case"] == "pareto_frontier_dominance_invariant"][0]
        self.assertTrue(gate6_ch["passed"])
        self.assertTrue(gate6_ch["all_nonfrontier_dominated"])

        # 2. NTU expm1 cancellation-free countercurrent effectiveness near Cr -> 1
        eps_near_1 = ap.ntu_effectiveness(1e-5, 1.0 - 2e-12, flow_arrangement="countercurrent")
        expected_eps = 9.999900001e-6
        self.assertLess(abs(eps_near_1 - expected_eps) / expected_eps, 1e-12)

        # 3. Log-space Hill initial guess avoids OverflowError for tiny hill_n
        low_n_prof = ap.BloodGasProfile(
            profile_id="low_n",
            species="synthetic_low_n",
            hemoglobin_g_per_dL=12.2,
            hematocrit_pct=38.6,
            p50_ref_mmHg=19.5,
            hill_n=0.001,
            ph_ref=7.35,
            bohr_dlog10_p50_dph=-0.48,
            buffer_beta_mM_per_pH=25.0,
            haldane_span_mL_per_dL=5.0,
        )
        po2_low_n = ap.po2_from_o2_content_mmHg(12.0, low_n_prof)
        c_check = ap.blood_o2_content_mL_dL(po2_low_n, low_n_prof)["total_mL_dL"]
        self.assertAlmostEqual(c_check, 12.0, places=10)

        # 4. Davenport adaptive bracketing succeeds on extreme pCO2 & alkaline BE/low beta
        fetal = ap.BLOOD_PROFILES["human_fetal_hbf"]
        ph_hi_co2, hco3_hi_co2 = ap.davenport_ph_for_pco2(1e5, fetal)
        self.assertGreaterEqual(ph_hi_co2, 1.0)
        self.assertLess(ph_hi_co2, 5.0)
        self.assertGreater(hco3_hi_co2, 0.0)
        alk_prof = ap.BloodGasProfile(
            profile_id="alk",
            species="synthetic_alk",
            hemoglobin_g_per_dL=12.0,
            hematocrit_pct=36.0,
            p50_ref_mmHg=20.0,
            hill_n=2.7,
            ph_ref=7.35,
            bohr_dlog10_p50_dph=-0.48,
            buffer_beta_mM_per_pH=5.0,
            haldane_span_mL_per_dL=5.0,
            base_excess_mEq_L=20.0,
        )
        ph_alk, hco3_alk = ap.davenport_ph_for_pco2(0.1, alk_prof)
        self.assertGreater(ph_alk, 9.0)
        self.assertLessEqual(ph_alk, 13.0)
        self.assertGreater(hco3_alk, 0.0)

        # 5. Analytic CO2 Newton derivative round-trip & high-CO2 axial ODE (> 500 mmHg) + step telemetry
        for target_pco2 in (15.0, 45.0, 120.0, 570.4):
            co2_c = ap.blood_co2_content_mL_dL(target_pco2, fetal, so2_fraction=0.72)["total_mL_dL"]
            back_pco2 = ap.pco2_from_co2_content_mmHg(co2_c, fetal, so2_fraction=0.72, max_pco2_mmHg=1000.0)
            self.assertAlmostEqual(back_pco2, target_pco2, places=10)

        big_geom = ap.OxygenatorGeometry(
            name="high_co2_geom",
            membrane_kind="microfluidic_pdms",
            exchange_area_m2=0.50,
            priming_volume_mL=20.0,
            hydraulic_diameter_m=100e-6,
            blood_path_length_m=0.04,
            membrane_thickness_m=20e-6,
            membrane_permeability_o2_barrer=309.5,
            membrane_permeability_co2_barrer=1700.0,
        )
        hi_co2_sol = ap.solve_oxygenator_axial_ode(
            big_geom,
            fetal,
            blood_flow_mL_min=5.0,
            sweep_flow_mL_min=200.0,
            inlet_po2_mmHg=20.0,
            inlet_pco2_mmHg=50.0,
            sweep_f_o2=0.2,
            sweep_f_co2=0.8,
            n_steps=40,
        )
        self.assertGreater(float(hi_co2_sol["outlet_pco2_mmHg"]), 500.0)
        self.assertLessEqual(float(hi_co2_sol["outlet_pco2_mmHg"]), 570.5)
        self.assertEqual(hi_co2_sol["n_steps_requested"], 40)
        self.assertGreater(int(hi_co2_sol["n_steps_effective"]), 40)
        self.assertIs(hi_co2_sol["stiffness_auto_refined"], True)
        self.assertLess(float(hi_co2_sol["o2_mass_balance_rel_residual"]), 1e-12)
        self.assertLess(float(hi_co2_sol["co2_mass_balance_rel_residual"]), 1e-12)

        for sub_q in (1e-320, 1e-304):
            with self.assertRaises(InputError):
                ap.solve_oxygenator_axial_ode(
                    big_geom,
                    fetal,
                    blood_flow_mL_min=sub_q,
                    sweep_flow_mL_min=20.0,
                    inlet_po2_mmHg=20.0,
                    inlet_pco2_mmHg=50.0,
                )

        # 6. Hydraulics upfront validation, subnormal flow guard & non-ConduitSegment rejection
        with self.assertRaises(InputError):
            ap.segment_hydraulics("not_a_segment", 60.0)  # type: ignore[arg-type]
        with self.assertRaises(InputError):
            ap.circuit_hydraulics_va_vs_vaa(
                blood_flow_mL_min=1e-306,
                arterial_cannula_id_mm=1.0,
                arterial_cannula_length_mm=35.0,
                venous_cannula_id_mm=1.4,
                venous_cannula_length_mm=35.0,
            )
        with self.assertRaises(InputError):
            ap.circuit_hydraulics_va_vs_vaa(
                blood_flow_mL_min=60.0,
                arterial_cannula_id_mm="1.0",  # type: ignore[arg-type]
                arterial_cannula_length_mm=35.0,
                venous_cannula_id_mm=1.4,
                venous_cannula_length_mm=35.0,
            )

        # 7. Pareto sweep surfaces hemolysis saturation flags and preserves 14/18 frontier
        sweep = ap.run_ap_design_pareto_sweep()
        self.assertEqual(sweep["n_candidates"], 18)
        self.assertEqual(sweep["n_pareto_frontier"], 14)
        for cand in sweep["candidates"]:
            self.assertIn("hemolysis_loop_saturated_zhang", cand)
            self.assertIn("hemolysis_loop_saturated_giersiepen", cand)
            self.assertIsInstance(cand["hemolysis_loop_saturated_zhang"], bool)
            self.assertIsInstance(cand["hemolysis_loop_saturated_giersiepen"], bool)

    def test_positive_analytical_physics_oracles_and_stiff_refinement(self) -> None:
        # 1. Exact Barrer -> permeance conversion and linear/inverse scaling
        k_pdms = ap.barrer_to_permeance_mL_m2_s_mmHg(309.5, 40e-6)
        self.assertAlmostEqual(k_pdms, 309.5 * 1e-9 / 40e-6, places=15)
        self.assertAlmostEqual(
            ap.barrer_to_permeance_mL_m2_s_mmHg(619.0, 40e-6), 2.0 * k_pdms, places=15
        )
        self.assertAlmostEqual(
            ap.barrer_to_permeance_mL_m2_s_mmHg(309.5, 80e-6), 0.5 * k_pdms, places=15
        )

        # 2. Exact Sherwood-Graetz + series-resistance mass transfer (including asymptotic Sh floor 3.66)
        fetal = ap.BLOOD_PROFILES["human_fetal_hbf"]
        geom = ap.OxygenatorGeometry(
            name="oracle_geom",
            membrane_kind="microfluidic_pdms",
            exchange_area_m2=0.08,
            priming_volume_mL=12.0,
            hydraulic_diameter_m=200e-6,
            blood_path_length_m=0.04,
            membrane_thickness_m=40e-6,
            membrane_permeability_o2_barrer=309.5,
            membrane_permeability_co2_barrer=1700.0,
        )
        q_ml_min = 60.0
        mt = ap.compute_membrane_mass_transfer(geom, q_ml_min, fetal)
        expected_q_m3_s = q_ml_min * 1e-6 / 60.0
        expected_area = (geom.priming_volume_mL * 1e-6) / geom.blood_path_length_m
        expected_v = expected_q_m3_s / expected_area
        expected_re = ap.BLOOD_DENSITY_KG_M3 * expected_v * geom.hydraulic_diameter_m / fetal.viscosity_Pa_s
        self.assertAlmostEqual(mt["velocity_m_s"], expected_v, places=15)
        self.assertAlmostEqual(mt["reynolds"], expected_re, places=12)
        self.assertAlmostEqual(mt["k_mem_o2_mL_m2_s_mmHg"], k_pdms, places=15)
        self.assertAlmostEqual(
            1.0 / mt["k_tot_o2_mL_m2_s_mmHg"],
            1.0 / mt["k_blood_o2_mL_m2_s_mmHg"] + 1.0 / mt["k_mem_o2_mL_m2_s_mmHg"],
            places=12,
        )
        self.assertAlmostEqual(
            mt["blood_resistance_fraction_o2"] + mt["membrane_resistance_fraction_o2"],
            1.0,
            places=15,
        )
        mt_creep = ap.compute_membrane_mass_transfer(geom, 1e-4, fetal)
        self.assertEqual(mt_creep["sherwood_o2"], 3.66)
        self.assertEqual(mt_creep["sherwood_co2"], 3.66)

        # 3. Exact Hagen-Poiseuille segment & oxygenator hydraulics + parallel halving
        seg_1 = ap.ConduitSegment("art_single", inner_diameter_m=1.0e-3, length_m=0.05, parallel_count=1, minor_loss_k=1.5)
        seg_2 = ap.ConduitSegment("art_dual", inner_diameter_m=1.0e-3, length_m=0.05, parallel_count=2, minor_loss_k=1.5)
        sh1 = ap.segment_hydraulics(seg_1, 60.0)
        sh2 = ap.segment_hydraulics(seg_2, 60.0)
        q_m3_s = 60.0 * 1e-6 / 60.0
        a_seg = 0.25 * math.pi * (1.0e-3 ** 2)
        v_seg = q_m3_s / a_seg
        dp_visc_exp = (128.0 * ap.BLOOD_VISCOSITY_REF_PA_S * 0.05 * q_m3_s) / (math.pi * (1.0e-3 ** 4)) / ap.PA_PER_MMHG
        dp_minor_exp = (1.5 * 0.5 * ap.BLOOD_DENSITY_KG_M3 * (v_seg ** 2)) / ap.PA_PER_MMHG
        tau_exp = (32.0 * ap.BLOOD_VISCOSITY_REF_PA_S * q_m3_s) / (math.pi * (1.0e-3 ** 3))
        vol_exp = a_seg * 0.05 * 1e6
        self.assertAlmostEqual(sh1["dp_viscous_mmHg"], dp_visc_exp, places=12)
        self.assertAlmostEqual(sh1["dp_minor_mmHg"], dp_minor_exp, places=12)
        self.assertAlmostEqual(sh1["dp_total_mmHg"], dp_visc_exp + dp_minor_exp, places=12)
        self.assertAlmostEqual(sh1["wall_shear_Pa"], tau_exp, places=12)
        self.assertAlmostEqual(sh1["priming_volume_mL"], vol_exp, places=12)
        self.assertAlmostEqual(sh1["residence_time_s"], (a_seg * 0.05) / q_m3_s, places=12)
        self.assertIs(sh1["laminar_regime"], True)
        self.assertAlmostEqual(sh2["dp_viscous_mmHg"], 0.5 * sh1["dp_viscous_mmHg"], places=12)
        self.assertAlmostEqual(sh2["priming_volume_mL"], 2.0 * sh1["priming_volume_mL"], places=12)

        oh = ap.oxygenator_hydraulics(geom, 60.0)
        oh_dp_visc_exp = (
            geom.pressure_tortuosity_factor
            * (32.0 * ap.BLOOD_VISCOSITY_REF_PA_S * expected_v * geom.blood_path_length_m / (geom.hydraulic_diameter_m ** 2))
            / ap.PA_PER_MMHG
        )
        oh_dp_minor_exp = (geom.minor_loss_k * 0.5 * ap.BLOOD_DENSITY_KG_M3 * (expected_v ** 2)) / ap.PA_PER_MMHG
        self.assertAlmostEqual(oh["dp_viscous_mmHg"], oh_dp_visc_exp, places=12)
        self.assertAlmostEqual(oh["dp_minor_mmHg"], oh_dp_minor_exp, places=12)
        self.assertAlmostEqual(oh["dp_total_mmHg"], oh_dp_visc_exp + oh_dp_minor_exp, places=12)
        self.assertAlmostEqual(
            oh["wall_shear_Pa"],
            8.0 * ap.BLOOD_VISCOSITY_REF_PA_S * expected_v / geom.hydraulic_diameter_m,
            places=12,
        )
        self.assertAlmostEqual(oh["residence_time_s"], (geom.priming_volume_mL * 1e-6) / expected_q_m3_s, places=12)

        # 4. Davenport exact analytic anchors at pCO2 = 40 and pCO2 = 0
        hco3_ref = ap.ALPHA_CO2_MMOL_L_MMHG * 40.0 * (10.0 ** (fetal.ph_ref - ap.CO2_PKA))
        ph40, hco3_40 = ap.davenport_ph_for_pco2(40.0, fetal)
        self.assertAlmostEqual(ph40, fetal.ph_ref, places=12)
        self.assertAlmostEqual(hco3_40, hco3_ref, places=12)
        ph0, hco3_0 = ap.davenport_ph_for_pco2(0.0, fetal)
        self.assertAlmostEqual(ph0, fetal.ph_ref + hco3_ref / fetal.buffer_beta_mM_per_pH, places=12)
        self.assertEqual(hco3_0, 0.0)

        # 5. Coupled (pO2, pCO2) -> (C_O2, C_CO2) -> invert_coupled_blood_gases round-trip
        for po2_t, pco2_t in ((19.0, 51.0), (45.0, 40.0), (120.0, 28.0)):
            with self.subTest(po2=po2_t, pco2=pco2_t):
                ph_t, _ = ap.davenport_ph_for_pco2(pco2_t, fetal)
                o2_info = ap.blood_o2_content_mL_dL(po2_t, fetal, ph=ph_t, pco2_mmHg=pco2_t)
                co2_info = ap.blood_co2_content_mL_dL(pco2_t, fetal, so2_fraction=o2_info["so2_fraction"])
                inv = ap.invert_coupled_blood_gases(o2_info["total_mL_dL"], co2_info["total_mL_dL"], fetal)
                self.assertAlmostEqual(inv["po2_mmHg"], po2_t, places=9)
                self.assertAlmostEqual(inv["pco2_mmHg"], pco2_t, places=9)
                self.assertAlmostEqual(inv["ph"], ph_t, places=10)
                self.assertAlmostEqual(inv["so2_fraction"], o2_info["so2_fraction"], places=10)

        # 6. Shunt bypass reduces O2 transfer while conserving mass < 1e-12
        shunt_geom = ap.OxygenatorGeometry(
            name="oracle_geom_shunt",
            membrane_kind="microfluidic_pdms",
            exchange_area_m2=0.08,
            priming_volume_mL=12.0,
            hydraulic_diameter_m=200e-6,
            blood_path_length_m=0.04,
            membrane_thickness_m=40e-6,
            membrane_permeability_o2_barrer=309.5,
            membrane_permeability_co2_barrer=1700.0,
            shunt_bypass_fraction=0.25,
        )
        sol_no_shunt = ap.solve_oxygenator_axial_ode(
            geom, fetal, blood_flow_mL_min=66.6, sweep_flow_mL_min=133.2,
            inlet_po2_mmHg=19.0, inlet_pco2_mmHg=51.0, n_steps=40,
        )
        sol_shunt = ap.solve_oxygenator_axial_ode(
            shunt_geom, fetal, blood_flow_mL_min=66.6, sweep_flow_mL_min=133.2,
            inlet_po2_mmHg=19.0, inlet_pco2_mmHg=51.0, n_steps=40,
        )
        self.assertLess(float(sol_shunt["o2_transfer_mL_per_L"]), float(sol_no_shunt["o2_transfer_mL_per_L"]))
        self.assertLess(float(sol_shunt["o2_transfer_mL_per_min"]), float(sol_no_shunt["o2_transfer_mL_per_min"]))
        self.assertLess(float(sol_shunt["o2_mass_balance_rel_residual"]), 1e-12)
        self.assertLess(float(sol_shunt["co2_mass_balance_rel_residual"]), 1e-12)

        # 7. Stiff high-NTU ODE auto-refinement agrees with finer n_steps on outlet pO2 & pCO2
        big_geom = ap.OxygenatorGeometry(
            name="stiff_oracle",
            membrane_kind="microfluidic_pdms",
            exchange_area_m2=0.50,
            priming_volume_mL=20.0,
            hydraulic_diameter_m=100e-6,
            blood_path_length_m=0.04,
            membrane_thickness_m=20e-6,
            membrane_permeability_o2_barrer=309.5,
            membrane_permeability_co2_barrer=1700.0,
        )
        stiff_auto = ap.solve_oxygenator_axial_ode(
            big_geom, fetal, blood_flow_mL_min=5.0, sweep_flow_mL_min=20.0,
            inlet_po2_mmHg=20.0, inlet_pco2_mmHg=50.0, n_steps=40,
        )
        self.assertIs(stiff_auto["stiffness_auto_refined"], True)
        finer_n = int(stiff_auto["n_steps_effective"]) * 2
        stiff_fine = ap.solve_oxygenator_axial_ode(
            big_geom, fetal, blood_flow_mL_min=5.0, sweep_flow_mL_min=20.0,
            inlet_po2_mmHg=20.0, inlet_pco2_mmHg=50.0, n_steps=finer_n,
        )
        self.assertAlmostEqual(
            float(stiff_auto["outlet_po2_mmHg"]), float(stiff_fine["outlet_po2_mmHg"]), places=6
        )
        self.assertAlmostEqual(
            float(stiff_auto["outlet_pco2_mmHg"]), float(stiff_fine["outlet_pco2_mmHg"]), places=6
        )

    def test_wave_d_r4_audit_columns_decoupled_imports_dos_redos_and_bounds(self) -> None:
        # 1. Immutable tuple CSV column definitions with hemolysis saturation columns
        for cols in (audit.PARETO_COLUMNS, audit.SPECIES_SENSITIVITY_COLUMNS, audit.VERIFICATION_COLUMNS):
            self.assertIsInstance(cols, tuple)
        self.assertIn("hemolysis_loop_saturated_zhang", audit.PARETO_COLUMNS)
        self.assertIn("hemolysis_loop_saturated_giersiepen", audit.PARETO_COLUMNS)

        # 2. Zero imports from legacy heyer_*_source modules in ap_oxygenator_audit.py
        src_path = ROOT / "src" / "wombmodels" / "benchmarks" / "ap_oxygenator_audit.py"
        tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn("heyer_2025_source", node.module)
                self.assertNotIn("heyer_2026_source", node.module)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("heyer_2025_source", alias.name)
                    self.assertNotIn("heyer_2026_source", alias.name)

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)

            # 3a. Missing earlier required fields fail fast before evaluating por_count_m (ReDoS payload never hits por_count_m)
            prefix = "1 experiments with porcine blood have been performed, from which 1 were excluded "
            redos_payload = (prefix * ((400_000 // len(prefix)) + 1))[:400_000]
            missing_early_xml = tmp / "heyer25_missing_early.xml"
            missing_early_xml.write_bytes(
                (
                    "<article>"
                    "<table-wrap id='T1'><table><tbody><tr><td>1</td><td>0.1</td></tr></tbody></table></table-wrap>"
                    "<disp-formula id='disp-formula1'>x</disp-formula>"
                    f"<p>{redos_payload}</p>"
                    "</article>"
                ).encode("utf-8")
            )
            t0 = time.monotonic()
            with self.assertRaises(InputError) as cm_early:
                audit.analyze_opt_in_heyer2025_xml(missing_early_xml)
            elapsed_early = time.monotonic() - t0
            self.assertLessEqual(elapsed_early, 2.0, f"Missing early fields check took {elapsed_early:.3f}s")
            self.assertIn("neonatal_nih", str(cm_early.exception))
            self.assertNotIn("porcine_experiment_count", str(cm_early.exception))

            # 3b. Valid earlier fields + ReDoS payload exercises bounded por_count_m directly (<= 2.0 s)
            valid_early_prefix = (
                "The mean NIH of the neonatal blood was calculated to be 0.15 g 100 L-1 (SD 0.05). "
                "The mean NIH of porcine blood was determined to be 0.10 g 100 L-1 (SD 0.04). "
                "The mean delta of the free plasma hemoglobin (dpfHb) values were 33.15 mg dl-1 (SD 10.0) "
                "for porcine and 54.33 mg dl-1 (SD 15.0) for neonatal blood. "
                "A priming volume of 55 ml was used. "
                "Samples of 1 ml were taken at 0 min, 60 min, 90 min, 120 min and 240 min. "
            )
            redos_xml = tmp / "heyer25_redos.xml"
            redos_xml.write_bytes(
                (
                    "<article>"
                    "<table-wrap id='T1'><table><tbody><tr><td>1</td><td>0.1</td></tr></tbody></table></table-wrap>"
                    "<disp-formula id='disp-formula1'>x</disp-formula>"
                    f"<p>{valid_early_prefix}{redos_payload}</p>"
                    "</article>"
                ).encode("utf-8")
            )
            t1 = time.monotonic()
            with self.assertRaises(InputError) as cm_redos:
                audit.analyze_opt_in_heyer2025_xml(redos_xml)
            elapsed = time.monotonic() - t1
            self.assertLessEqual(elapsed, 2.0, f"ReDoS check took {elapsed:.3f}s")
            self.assertIn("porcine_experiment_count", str(cm_redos.exception))

            # 4. Blauvelt DOCX 400-digit Weight cell and subnormal pf_rate overflow raise InputError
            huge_docx = tmp / "blauvelt_400digit.docx"
            huge_docx.write_bytes(_make_blauvelt_docx(f"{'9' * 400} - {'9' * 400} g"))
            with self.assertRaises(InputError):
                audit.analyze_opt_in_blauvelt_files(None, huge_docx)
            subnormal_docx = tmp / "blauvelt_subnormal_pf.docx"
            subnormal_docx.write_bytes(_make_blauvelt_docx("500 - 1000 g", pf_rate="0." + "0" * 308 + "1"))
            with self.assertRaises(InputError):
                audit.analyze_opt_in_blauvelt_files(None, subnormal_docx)

            # 5. Heyer 2025 s1=1e100, s1=1e-100, and >4300-digit count raise InputError
            for label, kwargs in (
                ("s1_1e100", {"neo_sd": "1e100", "por_sd": "1e100"}),
                ("s1_1e_minus100", {"neo_sd": "1e-100", "por_sd": "1e-100"}),
                ("count_gt_4300_digits", {"por_n": "9" * 4500}),
            ):
                with self.subTest(heyer25_case=label):
                    p = tmp / f"h25_{label}.xml"
                    p.write_bytes(_make_heyer2025_xml(**kwargs))
                    with self.assertRaises(InputError):
                        audit.analyze_opt_in_heyer2025_xml(p)

            # Valid synthetic Heyer 2025 records derived duration_min & fixed protocol constants
            ok_h25 = tmp / "h25_ok.xml"
            ok_h25.write_bytes(_make_heyer2025_xml())
            _, h25_res = audit.analyze_opt_in_heyer2025_xml(ok_h25)
            self.assertEqual(h25_res["derived_duration_min"], 180.0)
            self.assertEqual(h25_res["protocol_hematocrit_pct"], 30.0)
            self.assertEqual(h25_res["protocol_blood_flow_mL_min"], 70.0)

            # 6. Hoyos 4000-digit weight raises InputError
            huge_wt = "9" * 4000
            bad_hoyos = tmp / "hoyos_4000digit.xml"
            bad_hoyos.write_bytes(
                (
                    "<article><table-wrap id='T1'><table><tbody>"
                    + f"<tr><td>1</td><td>{huge_wt}</td><td>1</td><td>2</td><td>3</td><td>4</td><td>7</td><td>VA</td></tr>"
                    + "".join(
                        f"<tr><td>{i}</td><td>3200</td><td>1</td><td>2</td><td>3</td><td>4</td><td>7</td><td>VAA</td></tr>"
                        for i in range(2, 16)
                    )
                    + "</tbody></table></table-wrap></article>"
                ).encode("utf-8")
            )
            with self.assertRaises(InputError):
                audit.analyze_opt_in_hoyos_xml(bad_hoyos)

            # 7. hill_so2 extreme ratios, k_override_co2, Heyer2026 != 6 cols,
            #    nested JATS table rejection, tiny c_coeff hemolysis, and _invert_o2_newton zero-Hb upper bound
            self.assertAlmostEqual(ap.hill_so2(20.0, 20.0, 2.7), 0.5, places=15)
            self.assertAlmostEqual(
                ap.hill_so2(1e-6, 1e5, 0.01),
                1.0 / (1.0 + math.exp(-0.01 * (math.log(1e-6) - math.log(1e5)))),
                places=15,
            )
            self.assertGreater(ap.hill_so2(1e6, 1e-5, 0.01), 0.5)
            self.assertLessEqual(ap.hill_so2(1e6, 1e-5, 0.01), 1.0)

            fetal = ap.BLOOD_PROFILES["human_fetal_hbf"]
            geom_co2 = ap.OxygenatorGeometry(
                name="co2_override_geom",
                membrane_kind="microfluidic_pdms",
                exchange_area_m2=0.08,
                priming_volume_mL=12.0,
                hydraulic_diameter_m=200e-6,
                blood_path_length_m=0.04,
                membrane_thickness_m=40e-6,
                membrane_permeability_o2_barrer=309.5,
                membrane_permeability_co2_barrer=1700.0,
            )
            sol_co2_base = ap.solve_oxygenator_axial_ode(
                geom_co2, fetal, blood_flow_mL_min=60.0, sweep_flow_mL_min=120.0,
                inlet_po2_mmHg=20.0, inlet_pco2_mmHg=50.0, n_steps=20,
            )
            sol_co2_hi = ap.solve_oxygenator_axial_ode(
                geom_co2, fetal, blood_flow_mL_min=60.0, sweep_flow_mL_min=120.0,
                inlet_po2_mmHg=20.0, inlet_pco2_mmHg=50.0, n_steps=20,
                k_override_co2_mL_m2_s_mmHg=0.5,
            )
            self.assertGreater(float(sol_co2_hi["co2_removal_mL_per_min"]), float(sol_co2_base["co2_removal_mL_per_min"]))
            with self.assertRaises(InputError):
                ap.solve_oxygenator_axial_ode(
                    geom_co2, fetal, blood_flow_mL_min=60.0, sweep_flow_mL_min=120.0,
                    inlet_po2_mmHg=20.0, inlet_pco2_mmHg=50.0, k_override_co2_mL_m2_s_mmHg=0.0,
                )

            # Heyer 2026 Table 1 with 7 columns (!= 6) rejected with exact column count message
            extra_col_h26 = tmp / "h26_7cols.xml"
            extra_col_h26.write_bytes(
                (
                    "<article><table-wrap id='T1'><table>"
                    "<thead><tr><th>M</th><th>1</th><th>2</th><th>3</th><th>4</th><th>5</th><th>6</th></tr></thead>"
                    "<tbody><tr><td>r</td><td>0.1</td><td>0.2</td><td>0.3</td><td>0.4</td><td>0.1</td><td>0.2</td></tr></tbody>"
                    "</table></table-wrap></article>"
                ).encode("utf-8")
            )
            with self.assertRaisesRegex(InputError, "expected exactly 6 columns, got 7"):
                audit.analyze_opt_in_heyer2026_xml(extra_col_h26)

            # Nested <tbody><tr> inside JATS table rejected fail-closed (no quadratic _xml_text amplification)
            nested_body = "<tbody><tr><td>" * 20 + "PAYLOAD" + "</td></tr></tbody>" * 20
            nested_t1 = tmp / "nested_t1.xml"
            nested_t1.write_bytes(
                f"<article><table-wrap id='T1'><table>{nested_body}</table></table-wrap></article>".encode("utf-8")
            )
            nested_tab1 = tmp / "nested_tab1.xml"
            nested_tab1.write_bytes(
                f"<article><table-wrap id='Tab1'><table>{nested_body}</table></table-wrap></article>".encode("utf-8")
            )
            for fn, path_in in (
                (audit.analyze_opt_in_hoyos_xml, nested_t1),
                (audit.analyze_opt_in_schubert_xml, nested_tab1),
                (audit.analyze_opt_in_heyer2025_xml, nested_t1),
                (audit.analyze_opt_in_heyer2026_xml, nested_t1),
            ):
                with self.assertRaisesRegex(InputError, "forbidden nested"):
                    fn(path_in)

            # Tiny c_coeff does not underflow inside root
            tiny_law = ap.HemolysisLaw("tiny", "tiny", c_coeff=1e-300, alpha_shear=2.0, beta_time=0.01)
            tiny_hi = ap.cumulative_hemolysis_index([(10.0, 1.0)], tiny_law)
            self.assertAlmostEqual(tiny_hi, 1e-298, places=310)
            self.assertGreater(tiny_hi, 0.0)

            # _invert_o2_newton zero-Hb upper bound check
            zero_hb = ap.BloodGasProfile(
                "zero_hb", "zero_hb", 0.0, 0.0, 20.0, 2.7, 7.4, -0.48, 25.0, 5.0, alpha_o2_mL_dL_mmHg=0.003
            )
            with self.assertRaisesRegex(InputError, "outside valid bracket"):
                ap._invert_o2_newton(100.0, zero_hb, 7.4, 40.0, 1000.0)
            with self.assertRaisesRegex(InputError, "outside valid bracket"):
                ap.po2_from_o2_content_mmHg(100.0, zero_hb, max_po2_mmHg=1000.0)


class ApOxygenatorBenchmarkTests(unittest.TestCase):
    def test_clean_checkout_cli_external_cwd_provenance_and_gate_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            ext_cwd = tmp / "outside"
            ext_cwd.mkdir()
            out = tmp / "ap-bench-clean"
            old_cwd = Path.cwd()
            try:
                os.chdir(ext_cwd)
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = cli_main(["ap-oxygenator-benchmark", "--root", ".", "--out", str(out)])
            finally:
                os.chdir(old_cwd)
            self.assertEqual(rc, 0)

            checked = verify_bundle(out, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["errors"], [])
            # Verify compact receipt without _decoded bloat
            self.assertLess(len(json.dumps(checked)), 10_000)

            rep = json.loads((out / "ap_oxygenator_report.json").read_text(encoding="utf-8"))
            rec = json.loads((out / "receipt.json").read_text(encoding="utf-8"))
            man = json.loads((out / "input_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(rep["bundle_kind"], audit.RESULT_KIND)
            self.assertEqual(man["mode"], "clean_checkout_tracked_anchors")
            self.assertIn("artifacts_directory_consulted", rep["guardrails"])
            self.assertEqual(rep["execution_mode"], "clean_checkout_tracked_anchors")
            self.assertIs(rep["all_verification_gates_passed"], True)
            self.assertIs(rec["metadata"]["all_verification_gates_passed"], True)
            for flag in (
                "biological_validation_claim",
                "clinical_setpoints",
                "procurement_authorized",
                "protocol_instruction",
                "cross_species_pooling",
                "author_contacted",
                "artifacts_directory_consulted",
            ):
                self.assertIs(rep[flag], False)
                self.assertIs(rec["metadata"][flag], False)
            self.assertEqual(rep["biological_gates_advanced"], 0)
            self.assertEqual(rec["metadata"]["biological_gates_advanced"], 0)

            # Verify tracked anchor results & Weiner qualitative exclusion & Bonds unresolved denominator
            anchors = rep["tracked_empirical_anchors"]
            self.assertEqual(len(anchors["schubert_2026_amazeox"]["o2_operating_points"]), 5)
            self.assertAlmostEqual(
                anchors["schubert_2026_amazeox"]["sc_to_dc_125_gain_pct_recomputed"], 57.10, places=2
            )
            self.assertEqual(anchors["assali_1960_early_human_fick"]["n_subjects"], 8)
            self.assertIs(anchors["bonds_1986_fpu_co2"]["mass_denominator_unresolved"], True)
            self.assertIs(anchors["weiner_1992_uv_trends"]["excluded_qualitative_only"], True)
            self.assertEqual(anchors["weiner_1992_uv_trends"]["numeric_record_count"], 0)

            # Zero host-path leak (including Windows JSON-escaped paths)
            for f in sorted(out.iterdir()):
                if f.is_file():
                    _assert_no_host_path_leak(self, f.read_bytes(), ROOT, tmp, label=f.name)

            # Missing --root raises TrackedInputMissingError
            with self.assertRaises(TrackedInputMissingError):
                audit.ap_oxygenator_benchmark(tmp / "no_such_root", tmp / "missing_root_out")

            # Verify upgraded REPORT.md, stiffness_auto_refined surfacing, and pareto/species CSV columns
            self.assertIn("n_stiffness_auto_refined", rep["pareto_design_sweeps"]["reference_24wk_66p6_mL_min"])
            self.assertIn("n_stiffness_auto_refined", rep["species_blood_gas_sensitivity"])
            md = (out / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("Scope & Non-Clinical Notice (Decision D29):", md)
            self.assertIn("| Check | Passed | Threshold | Observed |", md)
            self.assertIn("6/6", md)
            self.assertIn("stiffness_auto_refined", md)
            self.assertIn("pareto_design_space.csv", md)
            self.assertIn("species_sensitivity.csv", md)
            self.assertIn("ap_oxygenator_report.json", md)
            self.assertIn("Minimize", md)
            self.assertIn("Maximize", md)
            self.assertIn("Hemolysis", md)
            self.assertIn("human_fetal_hbf", md)
            self.assertIn("`240-min` recirculating multi-pass loop vs single-pass HI", md)
            self.assertIn("## Limitations", md)
            for lim in rep["limitations"]:
                self.assertIn(lim, md)
            with (out / "pareto_design_space.csv").open("r", encoding="utf-8", newline="") as fh:
                hdr = next(csv.reader(fh))
            self.assertEqual(tuple(hdr), audit.PARETO_COLUMNS)
            self.assertIn("stiffness_auto_refined", hdr)
            with (out / "species_sensitivity.csv").open("r", encoding="utf-8", newline="") as fh:
                sp_hdr = next(csv.reader(fh))
            self.assertEqual(tuple(sp_hdr), audit.SPECIES_SENSITIVITY_COLUMNS)
            self.assertIn("stiffness_auto_refined", sp_hdr)

            # Tampering a pinned verification check must fail strict verify_bundle
            rep["verification_suite"]["checks"][0]["passed"] = False
            rep["verification_suite"]["all_passed"] = False
            rep["all_verification_gates_passed"] = False
            new_bytes = (json.dumps(rep, indent=2, sort_keys=True) + "\n").encode("utf-8")
            (out / "ap_oxygenator_report.json").write_bytes(new_bytes)
            rec["outputs"]["ap_oxygenator_report.json"]["sha256"] = sha256(new_bytes)
            rec["outputs"]["ap_oxygenator_report.json"]["size_bytes"] = len(new_bytes)
            (out / "receipt.json").write_text(json.dumps(rec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            tampered = verify_bundle(out, strict=True)
            self.assertFalse(tampered["bytes_verified"])
            self.assertTrue(tampered["errors"])

            # Gate failure must publish diagnostic bundle BEFORE raising InputError
            real_suite = ap.run_ap_engineering_verification_suite

            def _failing_suite(*args, **kwargs):
                s = real_suite(*args, **kwargs)
                s["checks"][0]["passed"] = False
                s["all_passed"] = False
                s["failed_cases"] = [s["checks"][0]["case"]]
                return s

            diag_out = tmp / "ap-bench-diag-fail"
            with mock.patch.object(ap, "run_ap_engineering_verification_suite", side_effect=_failing_suite):
                with self.assertRaisesRegex(VerificationGateError, "verification gate"):
                    audit.ap_oxygenator_benchmark(ROOT, diag_out)
            self.assertTrue((diag_out / "ap_oxygenator_report.json").is_file())
            self.assertTrue((diag_out / "REPORT.md").is_file())
            diag_rep = json.loads((diag_out / "ap_oxygenator_report.json").read_text(encoding="utf-8"))
            self.assertIs(diag_rep["all_verification_gates_passed"], False)
            diag_md = (diag_out / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("5/6", diag_md)
            self.assertIn("## Limitations", diag_md)
            for f in sorted(diag_out.iterdir()):
                if f.is_file():
                    _assert_no_host_path_leak(self, f.read_bytes(), ROOT, tmp, label=f.name)

            # Opt-in extension bullets appear in REPORT.md without needing artifacts/
            syn_h25 = tmp / "syn_h25.xml"
            syn_h25.write_bytes(_make_heyer2025_xml())
            opt_out = tmp / "ap-bench-opt-md"
            audit.ap_oxygenator_benchmark(ROOT, opt_out, heyer2025_xml=syn_h25)
            opt_md = (opt_out / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("Heyer 2025", opt_md)
            self.assertIn("180", opt_md)

    def test_clean_checkout_synthetic_all_six_opt_in_cli_and_security_negatives(self) -> None:
        valid_doc_xml = _make_blauvelt_doc_xml()

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)

            # 1. Synthetic fixtures for all 6 opt-in flags dispatched via CLI
            hoyos_rows = []
            for cord_no in range(1, 16):
                if cord_no == 11:
                    hoyos_rows.append("<tr><td>11</td><td>3300</td><td>1</td><td>2</td><td>--</td><td>--</td><td></td><td>VAA</td></tr>")
                elif cord_no <= 7:
                    hoyos_rows.append(f"<tr><td>{cord_no}</td><td>3200</td><td>1</td><td>2</td><td>20</td><td>80</td><td>100</td><td>VA</td></tr>")
                else:
                    hoyos_rows.append(f"<tr><td>{cord_no}</td><td>3400</td><td>1</td><td>2</td><td>20</td><td>40</td><td>60</td><td>VAA</td></tr>")
            hoyos_xml = tmp / "hoyos.xml"
            hoyos_xml.write_bytes(
                ("<article><table-wrap id='T1'><table><tbody>" + "".join(hoyos_rows) + "</tbody></table></table-wrap></article>").encode("utf-8")
            )
            blauvelt_xml = tmp / "blauvelt.xml"
            blauvelt_xml.write_bytes(b"<article><table-wrap id='T1'/><p>adult 70 kg mock non-porous</p></article>")
            blauvelt_docx = tmp / "blauvelt.docx"
            blauvelt_docx.write_bytes(_make_blauvelt_docx())
            schubert_xml = tmp / "schubert.xml"
            schubert_xml.write_bytes(
                b"<article><table-wrap id='Tab1'><table><thead><tr><th>A</th><th>B</th></tr></thead>"
                b"<tbody><tr><td>1</td><td>2</td></tr></tbody></table></table-wrap>"
                b"<p>culminating in 45.4 mmHg pressure loss at 190 mmHg; "
                b"55.96 mLO2/Lblood and 59.19 mLO2/Lblood; no statistical analysis was conducted.</p></article>"
            )
            heyer2025_xml = tmp / "heyer2025.xml"
            heyer2025_xml.write_bytes(_make_heyer2025_xml(row_val="0.15"))
            heyer2026_xml = tmp / "heyer2026.xml"
            heyer2026_xml.write_bytes(
                (
                    "<article><table-wrap id='T1'><table>"
                    "<thead><tr><th>M</th><th>1</th><th>2</th><th>3</th><th>4</th><th>5</th></tr></thead>"
                    "<tbody><tr><td>r</td><td>\u22120.268</td><td>0.146</td><td>0.245</td><td>\u22120.210</td><td>0.036</td></tr></tbody>"
                    "</table></table-wrap>"
                    "<p>two were excluded from the hemolysis testing due to the formation of a hematoma.</p></article>"
                ).encode("utf-8")
            )

            out = tmp / "ap-all-six-syn"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cli_main([
                    "ap-oxygenator-benchmark",
                    "--root", str(ROOT),
                    "--hoyos-xml", str(hoyos_xml),
                    "--blauvelt-xml", str(blauvelt_xml),
                    "--blauvelt-docx", str(blauvelt_docx),
                    "--schubert-xml", str(schubert_xml),
                    "--heyer2025-xml", str(heyer2025_xml),
                    "--heyer2026-xml", str(heyer2026_xml),
                    "--out", str(out),
                ])
            self.assertEqual(rc, 0)
            checked = verify_bundle(out, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            rep = json.loads((out / "ap_oxygenator_report.json").read_text(encoding="utf-8"))
            rec = json.loads((out / "receipt.json").read_text(encoding="utf-8"))
            plan = json.loads((out / "reproduction_plan.json").read_text(encoding="utf-8"))
            self.assertEqual(rep["execution_mode"], "opt_in_local_empirical")
            self.assertIs(rep["artifacts_directory_consulted"], False)
            self.assertIs(rec["metadata"]["artifacts_directory_consulted"], False)
            for flag in (
                "opt_in_hoyos_xml_supplied",
                "opt_in_blauvelt_xml_supplied",
                "opt_in_blauvelt_docx_supplied",
                "opt_in_schubert_xml_supplied",
                "opt_in_heyer2025_xml_supplied",
                "opt_in_heyer2026_xml_supplied",
            ):
                self.assertIs(rec["metadata"][flag], True)
            for cli_flag in (
                "--hoyos-xml",
                "--blauvelt-xml",
                "--blauvelt-docx",
                "--schubert-xml",
                "--heyer2025-xml",
                "--heyer2026-xml",
            ):
                self.assertIn(cli_flag, plan["command"])
            self.assertEqual(
                plan["inputs"],
                ["input_manifest.json", "external opt-in local XML/DOCX (not bundled)"],
            )
            self.assertNotIn("entry_point", plan)
            self.assertNotIn("input_mapping", plan)
            self.assertNotIn("report_kind", plan)
            self.assertEqual(
                rep["opt_in_local_extensions"]["heyer_2026_umbilical_hemolysis"]["pearson_r_values"],
                [-0.268, 0.146, 0.245, -0.210, 0.036],
            )
            self.assertIs(
                rep["opt_in_local_extensions"]["heyer_2026_umbilical_hemolysis"]["all_five_nonsignificant"],
                True,
            )
            # Paired Blauvelt XML + DOCX formatting uses "; " join in REPORT.md
            syn_md = (out / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("Blauvelt/Roy 2025:** XML `1` table-wraps; DOCX `6` cells, `0` `.m` files.", syn_md)
            for f in sorted(out.iterdir()):
                if f.is_file():
                    _assert_no_host_path_leak(self, f.read_bytes(), ROOT, tmp, label=f.name)

            # 2. DOCX ZIP security rejections: traversal, duplicate member, encrypted member, external DOCTYPE
            trav_docx = tmp / "trav.docx"
            trav_docx.write_bytes(_make_docx_bytes(valid_doc_xml, extra_entries=[("../evil.xml", b"<x/>")]))
            with self.assertRaisesRegex(InputError, "Unsafe ZIP"):
                audit.analyze_opt_in_blauvelt_files(None, trav_docx)

            dup_docx = tmp / "dup.docx"
            dup_buf = io.BytesIO()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(dup_buf, "w") as zf:
                    zf.writestr("word/document.xml", valid_doc_xml)
                    zf.writestr("word/document.xml", valid_doc_xml)
            dup_docx.write_bytes(dup_buf.getvalue())
            with self.assertRaisesRegex(InputError, "Duplicate ZIP"):
                audit.analyze_opt_in_blauvelt_files(None, dup_docx)

            enc_docx = tmp / "enc.docx"
            enc_raw = bytearray(_make_docx_bytes(valid_doc_xml))
            # Flip general-purpose bit 0 (encryption flag) in both local file header and central directory
            enc_raw[6] |= 0x01
            cd_idx = enc_raw.find(b"PK\x01\x02")
            enc_raw[cd_idx + 8] |= 0x01
            enc_docx.write_bytes(bytes(enc_raw))
            with self.assertRaisesRegex(InputError, "Encrypted ZIP"):
                audit.analyze_opt_in_blauvelt_files(None, enc_docx)

            ext_dt_docx = tmp / "ext_dt.docx"
            ext_dt_docx.write_bytes(
                _make_docx_bytes(
                    b'<?xml version="1.0"?><!DOCTYPE w:document SYSTEM "http://example.invalid/x.dtd">'
                    + valid_doc_xml
                )
            )
            with self.assertRaisesRegex(InputError, "DOCTYPE"):
                audit.analyze_opt_in_blauvelt_files(None, ext_dt_docx)

            # 3. Heyer 2026 |r| >= 1 rejected fail-closed
            for bad_r in ("1.0", "\u22121.0", "1.25"):
                with self.subTest(bad_r=bad_r):
                    bad_h26 = tmp / f"bad_r_{bad_r.replace(chr(0x2212), 'neg')}.xml"
                    bad_h26.write_bytes(
                        (
                            "<article><table-wrap id='T1'><table>"
                            "<thead><tr><th>M</th><th>1</th><th>2</th><th>3</th><th>4</th><th>5</th></tr></thead>"
                            f"<tbody><tr><td>r</td><td>{bad_r}</td><td>0.1</td><td>0.2</td><td>0.3</td><td>0.4</td></tr></tbody>"
                            "</table></table-wrap></article>"
                        ).encode("utf-8")
                    )
                    with self.assertRaises(InputError):
                        audit.analyze_opt_in_heyer2026_xml(bad_h26)

    @requires_local_evidence("hoyos-banchon-2025-umbilical-ecmo-2026-12-06")
    @requires_local_evidence("blauvelt-2025-silicon-oxygenator-2026-12-08")
    @requires_local_evidence("schubert-2026-amazeox-2026-12-08")
    @requires_local_evidence("heyer-2025-shear-hemolysis-2026-12-07")
    @requires_local_evidence("heyer-2026-human-umbilical-hemolysis-2026-12-08")
    def test_opt_in_local_forensic_extensions_all_five_studies(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "ap-bench-local-all"
            rec = audit.ap_oxygenator_benchmark(
                ROOT,
                out,
                hoyos_xml=ROOT / "artifacts/hoyos-banchon-2025-umbilical-ecmo-2026-12-06/PMC12583208.fullTextXML.xml",
                blauvelt_xml=ROOT / "artifacts/blauvelt-2025-silicon-oxygenator-2026-12-08/PMC12478335.efetch.xml",
                blauvelt_docx=ROOT / "artifacts/blauvelt-2025-silicon-oxygenator-2026-12-08/BTM2-10-e70037-s001.docx",
                schubert_xml=ROOT / "artifacts/schubert-2026-amazeox-2026-12-08/PMC13672049.efetch.xml",
                heyer2025_xml=ROOT / "artifacts/heyer-2025-shear-hemolysis-2026-12-07/PMC12417390.fullTextXML.xml",
                heyer2026_xml=ROOT / "artifacts/heyer-2026-human-umbilical-hemolysis-2026-12-08/PMC13593832.efetch.xml",
            )
            checked = verify_bundle(out, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            rep = json.loads((out / "ap_oxygenator_report.json").read_text(encoding="utf-8"))
            self.assertIs(rep["artifacts_directory_consulted"], True)
            self.assertIs(rec["metadata"]["artifacts_directory_consulted"], True)
            self.assertEqual(rep["execution_mode"], "opt_in_local_empirical")

            ext = rep["opt_in_local_extensions"]
            # Hoyos Banchon 2025
            hoyos = ext["hoyos_banchon_2025"]
            self.assertEqual(hoyos["n_table1_cords"], 15)
            self.assertEqual(hoyos["n_measured_cords"], 14)
            self.assertEqual(hoyos["failed_pressure_cords"], [11])
            self.assertAlmostEqual(hoyos["empirical_vaa_arterial_drop_pct"], -56.8, places=1)
            # Blauvelt / Roy 2025
            blau = ext["blauvelt_roy_2025"]
            self.assertEqual(blau["docx_literal_cell_count"], 97)
            self.assertEqual(blau["docx_matlab_m_file_count"], 0)
            self.assertIs(blau["dual_model_adult_70kg_vs_neonatal_mock_confirmed"], True)
            # Schubert 2026 XML
            sch = ext["schubert_2026_jats_xml"]
            self.assertEqual(sch["table1_total_cells"], 77)
            self.assertIs(sch["flow_unit_typo_45p4_at_190_mmHg_confirmed"], True)
            # Heyer 2025 & 2026 (parsed directly from XML, not hardcoded)
            h25 = ext["heyer_2025_hemolysis"]
            self.assertEqual(h25["parsed_neonatal_n"], 9)
            self.assertEqual(h25["parsed_porcine_n"], 7)
            self.assertAlmostEqual(h25["parsed_neonatal_dpfhb_mg_dL"], 54.33, places=2)
            self.assertAlmostEqual(h25["parsed_porcine_dpfhb_mg_dL"], 33.15, places=2)
            self.assertAlmostEqual(h25["recomputed_neonatal_nih_from_dpfhb_g_per_100L"], 0.1660, places=4)
            self.assertAlmostEqual(h25["recomputed_porcine_nih_from_dpfhb_g_per_100L"], 0.1013, places=4)
            self.assertIs(h25["two_tailed_fails_0p05"], True)
            self.assertAlmostEqual(h25["welch_p_one_tailed"], 0.03037, places=4)
            self.assertAlmostEqual(h25["welch_p_two_tailed"], 0.06073, places=4)
            self.assertIs(h25["eq1_has_erroneous_1000_denominator"], True)
            h26 = ext["heyer_2026_umbilical_hemolysis"]
            self.assertIs(h26["all_five_nonsignificant"], True)
            self.assertIs(h26["hematoma_2_of_7_terminations_confirmed"], True)

            # Zero host-path leak even with all 6 opt-in local files
            for f in sorted(out.iterdir()):
                if f.is_file():
                    _assert_no_host_path_leak(self, f.read_bytes(), ROOT, Path(td), label=f.name)


if __name__ == "__main__":
    unittest.main()
