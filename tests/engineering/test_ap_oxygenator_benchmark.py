"""Tests for Wave D Module 3A: Artificial Placenta Oxygenator, Cannulation Hydraulics & Hemolysis Benchmark."""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from local_evidence import requires_local_evidence
from wombmodels.artifacts import (
    DIMENSIONAL_BUNDLE_KINDS,
    EMPIRICAL_BENCHMARK_BUNDLE_KINDS,
    SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS,
    InputError,
)
from wombmodels.benchmarks import ap_oxygenator_audit as audit
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main as cli_main
from wombmodels.engineering import ap_oxygenator_hydraulics as ap

ROOT = Path(__file__).resolve().parents[2]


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
        with self.assertRaises(InputError):
            ap.ntu_effectiveness(1.0, 0.5, flow_arrangement="invalid")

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
        # XML entity expansion / inline DTD internal subset rejected
        with tempfile.TemporaryDirectory() as td:
            bad_xml = Path(td) / "xxe.xml"
            bad_xml.write_bytes(
                b'<?xml version="1.0"?><!DOCTYPE root [<!ENTITY lol "boom">]><root>&lol;</root>'
            )
            with self.assertRaisesRegex(InputError, "DOCTYPE|entity"):
                audit.analyze_opt_in_hoyos_xml(bad_xml)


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
            self.assertEqual(rep["bundle_kind"], audit.RESULT_KIND)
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

            # Zero host-path leak
            for f in sorted(out.iterdir()):
                if f.is_file():
                    raw = f.read_bytes()
                    self.assertNotIn(str(ROOT).encode("utf-8"), raw, f.name)
                    self.assertNotIn(str(tmp).encode("utf-8"), raw, f.name)

            # Tampering a pinned verification check must fail strict verify_bundle
            rep["verification_suite"]["checks"][0]["passed"] = False
            rep["verification_suite"]["all_passed"] = False
            rep["all_verification_gates_passed"] = False
            new_bytes = (json.dumps(rep, indent=2, sort_keys=True) + "\n").encode("utf-8")
            (out / "ap_oxygenator_report.json").write_bytes(new_bytes)
            from wombmodels.artifacts import sha256
            rec["outputs"]["ap_oxygenator_report.json"]["sha256"] = sha256(new_bytes)
            rec["outputs"]["ap_oxygenator_report.json"]["size_bytes"] = len(new_bytes)
            (out / "receipt.json").write_text(json.dumps(rec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            tampered = verify_bundle(out, strict=True)
            self.assertFalse(tampered["bytes_verified"])
            self.assertTrue(tampered["errors"])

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
            # Heyer 2025 & 2026
            h25 = ext["heyer_2025_hemolysis"]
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
                    raw = f.read_bytes()
                    self.assertNotIn(str(ROOT).encode("utf-8"), raw, f.name)
                    self.assertNotIn(td.encode("utf-8"), raw, f.name)


if __name__ == "__main__":
    unittest.main()
