"""Pure-stdlib unit, benchmark, determinism, security, and tamper tests for Track B2 (OED & RTM)."""
from __future__ import annotations

import ast
import copy
import csv
import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

from tests.host_path_helpers import assert_no_host_path_leak
from wombmodels.artifacts import InputError, VerificationGateError, json_bytes, sha256
from wombmodels.benchmarks.oed_matrix_audit import (
    OED_MATRIX_CSV_COLUMNS,
    RESULT_KIND as OED_RESULT_KIND,
    SENSOR_ADDITION_CSV_COLUMNS,
    oed_test_matrix_benchmark,
)
from wombmodels.benchmarks.rtm_audit import (
    BENCHTOP_QUEUE_CSV_COLUMNS,
    CHANNEL_CONTRACT_CSV_COLUMNS,
    RESULT_KIND as RTM_RESULT_KIND,
    RTM_MATRIX_CSV_COLUMNS,
    rtm_audit,
)
from wombmodels.bundle_verification import verify_bundle
from wombmodels.engineering import causal_state_estimation as cse
from wombmodels.engineering import experimental_design as oed
from wombmodels.engineering import requirements_traceability as rtm

REPO_ROOT = Path(__file__).resolve().parents[2]
RTM_V1_PATH = REPO_ROOT / "config" / "engineering" / "rtm_v1.json"
ROADMAP_PATH = REPO_ROOT / "config" / "program" / "roadmap.json"

TRACK_B2_PYTHON_FILES = (
    REPO_ROOT / "src" / "wombmodels" / "engineering" / "experimental_design.py",
    REPO_ROOT / "src" / "wombmodels" / "benchmarks" / "oed_matrix_audit.py",
    REPO_ROOT / "src" / "wombmodels" / "engineering" / "requirements_traceability.py",
    REPO_ROOT / "src" / "wombmodels" / "benchmarks" / "rtm_audit.py",
    Path(__file__).resolve(),
)


class PureStdlibAndHygieneTests(unittest.TestCase):
    """Verify zero third-party imports across all Track B2 Python files and host-path helper efficacy."""

    def test_zero_third_party_imports_via_ast(self) -> None:
        allowed_roots = set(sys.stdlib_module_names) | {"wombmodels", "tests"}
        for py_path in TRACK_B2_PYTHON_FILES:
            with self.subTest(file=py_path.name):
                tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
                top_defs = [
                    node.name
                    for node in tree.body
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                ]
                dups = sorted({name for name in top_defs if top_defs.count(name) > 1})
                self.assertEqual(dups, [], f"Duplicate top-level defs in {py_path.name}: {dups}")
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            root_pkg = alias.name.split(".", 1)[0]
                            self.assertIn(root_pkg, allowed_roots, f"Non-stdlib import {alias.name!r} in {py_path.name}")
                    elif isinstance(node, ast.ImportFrom):
                        if node.level == 0 and node.module is not None:
                            root_pkg = node.module.split(".", 1)[0]
                            self.assertIn(root_pkg, allowed_roots, f"Non-stdlib from-import {node.module!r} in {py_path.name}")

    def test_negative_host_path_leak_helper_catches_leaks(self) -> None:
        leaked_raw = f"debug path: {REPO_ROOT.as_posix()}/secret".encode("utf-8")
        with self.assertRaises(AssertionError):
            assert_no_host_path_leak(self, leaked_raw, REPO_ROOT, label="negative_probe")


class OedPrimitivesAndBenchmarkTests(unittest.TestCase):
    """Verify OED spectral math, all 6 D29 domains, 6 gates, determinism, and tamper detection."""

    def test_analytic_fim_oed_criteria_monotonicity_and_adversarial_rejection(self) -> None:
        # Rotated 2x2 symmetric SPD FIM with exact eigenvalues 10.0 and 2.5
        angle = 0.6
        c, s = math.cos(angle), math.sin(angle)
        l1, l2 = 10.0, 2.5
        fim_rot = [
            [l1 * c * c + l2 * s * s, (l1 - l2) * c * s],
            [(l1 - l2) * c * s, l1 * s * s + l2 * c * c],
        ]
        res = oed.evaluate_oed_criteria(fim_rot, ("theta_a", "theta_b"))
        self.assertTrue(res["full_rank"])
        self.assertEqual(res["effective_rank"], 2)
        self.assertAlmostEqual(res["log_det_fim"], math.log(l1 * l2), delta=1e-12)
        self.assertAlmostEqual(res["a_opt_trace_cov"], 1.0 / l1 + 1.0 / l2, delta=1e-12)
        self.assertAlmostEqual(res["e_opt_min_eig"], l2, delta=1e-12)
        self.assertAlmostEqual(res["condition_number"], l1 / l2, delta=1e-12)

        # Adding positive-definite information strictly improves D-, A-, and E-optimality
        fim_more = [[fim_rot[i][j] + (2.0 if i == j else 0.0) for j in range(2)] for i in range(2)]
        res_more = oed.evaluate_oed_criteria(fim_more, ("theta_a", "theta_b"))
        self.assertGreater(res_more["log_det_fim"], res["log_det_fim"])
        self.assertLess(res_more["a_opt_trace_cov"], res["a_opt_trace_cov"])
        self.assertGreater(res_more["e_opt_min_eig"], res["e_opt_min_eig"])

        # Gaussian discrimination power exact chi2 / NLL / KL / BIC identities
        disc = oed.gaussian_discrimination_power([1.0, 2.0], [1.3, 2.4], [0.1, 0.2], k_params_a=2, k_params_b=3)
        self.assertAlmostEqual(disc["delta_chi2"], 9.0 + 4.0, delta=1e-12)
        self.assertAlmostEqual(disc["delta_nll"], 6.5, delta=1e-12)
        self.assertAlmostEqual(disc["kl_divergence_nats"], 6.5, delta=1e-12)
        self.assertAlmostEqual(disc["delta_bic"], 13.0 + math.log(2.0), delta=1e-12)
        self.assertTrue(disc["exceeds_delta_nll_3p84"])

        # Fail-closed adversarial inputs
        for bad_fn in (
            lambda: oed.evaluate_oed_criteria([[math.nan, 0.0], [0.0, 1.0]], ("a", "b")),
            lambda: oed.evaluate_oed_criteria([[1.0, 3.0], [0.0, 1.0]], ("a", "b")),
            lambda: oed.evaluate_oed_criteria([[-1.0, 0.0], [0.0, 1.0]], ("a", "b")),
            lambda: oed.compute_fim_from_jacobian([[1.0, 2.0]], [0.0]),
            lambda: oed.compute_fim_from_jacobian([[1.0, 2.0]], [-1.0]),
            lambda: oed.compute_fim_from_jacobian([[True, 1.0]], [0.5]),
            lambda: oed.gaussian_discrimination_power([1.0], [1.0], [0.0]),
            lambda: oed.gaussian_discrimination_power([1.0, 2.0], [1.0], [0.1, 0.1]),
            lambda: oed.evaluate_oed_criteria([[1.0, 0.0], [0.0, 1.0]], ("dup", "dup")),
            lambda: oed.validate_mock_loop_draw_bound(0.60, 12.0),
            lambda: oed.validate_mock_loop_draw_bound(1.0, 12.0),
            lambda: oed.validate_mock_loop_draw_bound(-0.1, 12.0),
        ):
            with self.assertRaises(InputError):
                bad_fn()
        self.assertAlmostEqual(oed.validate_mock_loop_draw_bound(0.45, 12.0), 0.0375, delta=1e-12)

    def test_oed_benchmark_end_to_end_determinism_hygiene_and_tamper(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out1 = td_path / "oed-run-1"
            out2 = td_path / "oed-run-2"

            rec1 = oed_test_matrix_benchmark(REPO_ROOT, out1)
            rec2 = oed_test_matrix_benchmark(REPO_ROOT, out2)

            self.assertEqual(rec1["bundle_kind"], OED_RESULT_KIND)
            expected_files = {
                "input_manifest.json",
                "oed_matrix_report.json",
                "oed_test_matrix.csv",
                "sensor_addition_curve.csv",
                "REPORT.md",
                "reproduction_plan.json",
                "receipt.json",
            }
            self.assertEqual({p.name for p in out1.iterdir()}, expected_files)

            # Byte-for-byte determinism across independent runs & zero host-path leakage
            for fname in sorted(expected_files):
                b1 = (out1 / fname).read_bytes()
                b2 = (out2 / fname).read_bytes()
                self.assertEqual(b1, b2, f"Non-deterministic OED bundle output: {fname}")
                assert_no_host_path_leak(self, b1, REPO_ROOT, td_path, out1, out2, label=f"oed/{fname}")

            # REPORT.md hygiene: no trailing whitespace
            report_md_lines = (out1 / "REPORT.md").read_text(encoding="utf-8").splitlines()
            for idx, line in enumerate(report_md_lines, start=1):
                self.assertEqual(line, line.rstrip(" \t"), f"Trailing whitespace in OED REPORT.md line {idx}")

            # Inspect JSON report & verify all 6 pinned gates + guardrails + domain anchors
            rep = json.loads((out1 / "oed_matrix_report.json").read_text(encoding="utf-8"))
            self.assertTrue(rep["all_verification_gates_passed"])
            self.assertTrue(rep["verification_suite"]["all_passed"])
            self.assertEqual(rep["verification_suite"]["failed_cases"], [])
            check_ids = [c["case"] for c in rep["verification_suite"]["checks"]]
            self.assertEqual(tuple(check_ids), oed.OED_VERIFICATION_CHECK_IDS)
            self.assertEqual(len(check_ids), 6)

            # Strict non-clinical guardrails
            for flag, expected in (
                ("protocol_instruction", False),
                ("clinical_setpoints", False),
                ("procurement_authorized", False),
                ("cross_species_pooling", False),
                ("biological_gates_advanced", 0),
                ("simulation_only", True),
                ("all_prices_null", True),
            ):
                self.assertEqual(rep[flag], expected, f"OED top-level guardrail mismatch on {flag}")
                self.assertEqual(rep["guardrails"][flag], expected, f"OED guardrails mismatch on {flag}")
                self.assertEqual(rec1["metadata"][flag], expected, f"OED receipt metadata mismatch on {flag}")

            # Verify exact cross-domain quantitative milestones
            domains = rep["domains"]
            self.assertEqual(set(domains.keys()), set(oed.OED_DOMAIN_IDS))
            self.assertAlmostEqual(domains["mod_1b_niche_mechanics"]["poroelastic_scaling_ratio"], 25.0, delta=1e-12)
            self.assertAlmostEqual(domains["mod_1b_niche_mechanics"]["viscoelastic_scaling_ratio"], 1.0, delta=1e-12)
            ash = domains["mod_2a_placental_transport"]["ashley_2022_tracked_anchor"]
            self.assertEqual(ash["max_conservation_abs_residual_pmol_min_g"], 0.0)
            self.assertAlmostEqual(ash["naive_overestimation_factor_min"], 3.8794, delta=1e-3)
            self.assertAlmostEqual(ash["naive_overestimation_factor_max"], 32.5095, delta=1e-3)
            self.assertAlmostEqual(domains["mod_2a_avascular_diffusion"]["isocapnic_co2_fraction_pct"], 3.4158, delta=1e-2)

            # Mod 2B exact rank-5 cond=47.93 & Mod 3B/3C exact full_combined cond=1292.15
            m2b_by_id = {d["design_id"]: d for d in domains["mod_2b_metabolic_partitioning"]["designs"]}
            self.assertAlmostEqual(m2b_by_id["mod2b_panel_full_cit_glu_suc_mal_rank5"]["jtj_condition_number"], 47.9265, delta=1e-3)
            self.assertEqual(m2b_by_id["mod2b_panel_cit_suc_mal_no_glu_rank4"]["oed_metrics"]["effective_rank"], 4)
            self.assertEqual(m2b_by_id["mod2b_panel_cit_glu_mal"]["oed_metrics"]["effective_rank"], 4)
            self.assertEqual(m2b_by_id["mod2b_panel_cit_mal_rank3"]["oed_metrics"]["effective_rank"], 3)

            # Mod 3A exact single-flow collinear ridge twin (Delta NLL == 0.0) broken by Wilson sweep
            m3a_by_id = {d["design_id"]: d for d in domains["mod_3a_ap_oxygenator_hydraulics"]["designs"]}
            self.assertEqual(m3a_by_id["mod3a_mcl_single_flow_gas_transfer_confounded"]["oed_metrics"]["effective_rank"], 1)
            self.assertLessEqual(m3a_by_id["mod3a_mcl_single_flow_gas_transfer_confounded"]["discrimination"]["delta_nll"], 1e-12)
            self.assertFalse(m3a_by_id["mod3a_mcl_single_flow_gas_transfer_confounded"]["discrimination"]["exceeds_delta_nll_3p84"])
            self.assertEqual(m3a_by_id["mod3a_mcl_multiflow_wilson_gas_transfer_sweep"]["oed_metrics"]["effective_rank"], 2)
            self.assertGreater(m3a_by_id["mod3a_mcl_multiflow_wilson_gas_transfer_sweep"]["discrimination"]["delta_nll"], 1000.0)

            curve = rep["sensor_addition_curve"]
            self.assertEqual(len(curve), 5)
            self.assertEqual(curve[0]["effective_rank"], 2)
            self.assertEqual(curve[-1]["effective_rank"], 4)
            self.assertAlmostEqual(curve[-1]["condition_number"], 1292.14712748, delta=1e-4)

            # Verify CSV schemas & unpriced empty price column
            with io.StringIO((out1 / "oed_test_matrix.csv").read_text(encoding="utf-8"), newline="") as buf:
                rows = list(csv.DictReader(buf))
                self.assertEqual(tuple(rows[0].keys()), OED_MATRIX_CSV_COLUMNS)
                self.assertEqual(len(rows), len(rep["oed_test_matrix"]))
                for r in rows:
                    self.assertEqual(r["price"], "")
                    self.assertEqual(r["protocol_instruction"], "false")
                    self.assertEqual(r["clinical_setpoints"], "false")
                    self.assertEqual(r["procurement_authorized"], "false")
                    self.assertEqual(r["simulation_only"], "true")

            with io.StringIO((out1 / "sensor_addition_curve.csv").read_text(encoding="utf-8"), newline="") as buf:
                crows = list(csv.DictReader(buf))
                self.assertEqual(tuple(crows[0].keys()), SENSOR_ADDITION_CSV_COLUMNS)
                self.assertEqual(len(crows), 5)

            # Verify reproduction_plan.json carries accurate non-dimensionless template & inputs
            oed_plan = json.loads((out1 / "reproduction_plan.json").read_text(encoding="utf-8"))
            self.assertEqual(oed_plan["bundle_kind"], OED_RESULT_KIND)
            self.assertEqual(oed_plan["inputs"], ["input_manifest.json"])
            self.assertNotIn("no recorded command template", oed_plan["command"])
            self.assertFalse(any("dimensionless" in lim.lower() for lim in oed_plan["limits"]))

            # Bundle byte integrity verification & negative tamper rejection
            ver = verify_bundle(out1, strict=True)
            self.assertTrue(ver["bytes_verified"], ver["errors"])
            self.assertEqual(ver["errors"], [])
            self.assertEqual(ver["warnings"], [])

            # Tampering oed_matrix_report.json breaks byte verification
            (out1 / "oed_matrix_report.json").write_bytes((out1 / "oed_matrix_report.json").read_bytes() + b" ")
            ver_bad = verify_bundle(out1, strict=False)
            self.assertFalse(ver_bad["bytes_verified"])
            self.assertTrue(any("oed_matrix_report.json" in err for err in ver_bad["errors"]))


class RtmAuditAndDriftDetectionTests(unittest.TestCase):
    """Verify RTM v1 alignment, 3-tier split, schematic drift detection, unpriced channels, and tamper rejection."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.rtm_cfg = json.loads(RTM_V1_PATH.read_text(encoding="utf-8"))
        cls.roadmap_bytes_before = ROADMAP_PATH.read_bytes()
        cls.roadmap_cfg = json.loads(cls.roadmap_bytes_before.decode("utf-8"))

    def test_rtm_audit_end_to_end_determinism_hygiene_and_drift_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out1 = td_path / "rtm-run-1"
            out2 = td_path / "rtm-run-2"

            rec1 = rtm_audit(REPO_ROOT, out1)
            rec2 = rtm_audit(REPO_ROOT, out2)

            # Confirm roadmap.json was never modified
            self.assertEqual(ROADMAP_PATH.read_bytes(), self.roadmap_bytes_before)

            self.assertEqual(rec1["bundle_kind"], RTM_RESULT_KIND)
            expected_files = {
                "input_manifest.json",
                "rtm_report.json",
                "rtm_matrix.csv",
                "channel_observability_contract.csv",
                "open_benchtop_test_queue.csv",
                "REPORT.md",
                "reproduction_plan.json",
                "receipt.json",
            }
            self.assertEqual({p.name for p in out1.iterdir()}, expected_files)

            # Byte-for-byte determinism & zero host-path leakage
            for fname in sorted(expected_files):
                b1 = (out1 / fname).read_bytes()
                b2 = (out2 / fname).read_bytes()
                self.assertEqual(b1, b2, f"Non-deterministic RTM bundle output: {fname}")
                assert_no_host_path_leak(self, b1, REPO_ROOT, td_path, out1, out2, label=f"rtm/{fname}")

            # REPORT.md zero trailing whitespace
            for idx, line in enumerate((out1 / "REPORT.md").read_text(encoding="utf-8").splitlines(), start=1):
                self.assertEqual(line, line.rstrip(" \t"), f"Trailing whitespace in RTM REPORT.md line {idx}")

            rep = json.loads((out1 / "rtm_report.json").read_text(encoding="utf-8"))
            self.assertTrue(rep["all_verification_gates_passed"])
            self.assertTrue(rep["verification_suite"]["all_passed"])
            self.assertEqual(rep["verification_suite"]["failed_cases"], [])
            self.assertEqual(
                tuple(c["case"] for c in rep["verification_suite"]["checks"]),
                rtm.RTM_VERIFICATION_CHECK_IDS,
            )

            # Strict guardrails & recursive null-price check
            for flag, expected in (
                ("all_prices_null", True),
                ("procurement_authorized", False),
                ("clinical_setpoints", False),
                ("protocol_instruction", False),
                ("cross_species_pooling", False),
                ("biological_gates_advanced", 0),
                ("simulation_only", True),
            ):
                self.assertEqual(rep[flag], expected, f"RTM top-level guardrail mismatch on {flag}")
                self.assertEqual(rep["guardrails"][flag], expected, f"RTM guardrails mismatch on {flag}")
                self.assertEqual(rec1["metadata"][flag], expected, f"RTM receipt metadata mismatch on {flag}")
            self.assertGreaterEqual(rtm.assert_all_prices_null(rep, "rtm_report"), 30)

            # 3-tier verification split checks
            tc = rep["roadmap_alignment"]["tier_counts"]
            self.assertEqual(set(tc.keys()), rtm.VALID_VERIFICATION_TIERS)
            self.assertGreaterEqual(tc["software_verified"], 1)
            self.assertGreaterEqual(tc["benchtop_mcl_testable_open"], 1)
            self.assertGreaterEqual(tc["biological_clinical_open_requires_wetlab"], 1)

            # Schematic-vs-observability drift: v2 & v3 lumped inline_sensors flagged against rank 2/4
            sch = rep["schematic_observability_audit"]
            self.assertEqual(sch["bulk_only_fim_rank"], 2)
            self.assertEqual(sch["full_combined_fim_rank"], 4)
            flagged = {d["schematic_id"]: d for d in sch["drift_findings"]}
            self.assertIn("early_exchange_system_v2", flagged)
            self.assertIn("whole_interval_system_v3", flagged)
            self.assertEqual(flagged["early_exchange_system_v2"]["offending_component_id"], "inline_sensors")
            self.assertEqual(flagged["whole_interval_system_v3"]["offending_component_id"], "inline_sensors")
            self.assertIn("pre_remixing_exchange", flagged["early_exchange_system_v2"]["missing_disaggregated_roles"])
            self.assertIn("regional_do2", flagged["whole_interval_system_v3"]["missing_disaggregated_roles"])
            self.assertTrue(sch["research_to_control_isolation_verified"])

            # Channel observability contract & arterial_pressure_mmHg dual-role check
            chc = rep["channel_observability_contract"]
            self.assertTrue(chc["all_prices_null"])
            self.assertEqual(chc["dual_role_channels"], ["arterial_pressure_mmHg"])
            self.assertAlmostEqual(
                chc["module_3b_fim_reference"]["full_combined_condition_number"], 1292.14712748, delta=1e-4
            )
            by_ch = {c["channel"]: c for c in chc["channels"]}
            for ch_name, sigma in cse.OVINE_OBS_SIGMAS.items():
                self.assertIn(ch_name, by_ch)
                self.assertAlmostEqual(by_ch[ch_name]["ovine_obs_sigma"], sigma, delta=1e-12)
                self.assertIsNone(by_ch[ch_name]["price"])

            # Wave F & Wave G receipts cryptographically verified and 11/11 D29_BENCHMARK_SPECS covered
            self.assertEqual(rep["artifacts_and_receipts"]["d29_specs_total"], 11)
            self.assertEqual(rep["artifacts_and_receipts"]["d29_specs_covered"], 11)
            wave_recs = rep["artifacts_and_receipts"]["wave_fg_receipts"]
            self.assertEqual(len(wave_recs), 2)
            for wr in wave_recs:
                self.assertTrue(wr["verified"], f"Wave receipt failed verification: {wr}")
                self.assertEqual(wr["tracked_files_verified"], wr["tracked_files_total"])

            # Verify all 3 CSV outputs & empty price columns
            for csv_name, expected_cols in (
                ("rtm_matrix.csv", RTM_MATRIX_CSV_COLUMNS),
                ("channel_observability_contract.csv", CHANNEL_CONTRACT_CSV_COLUMNS),
                ("open_benchtop_test_queue.csv", BENCHTOP_QUEUE_CSV_COLUMNS),
            ):
                with io.StringIO((out1 / csv_name).read_text(encoding="utf-8"), newline="") as buf:
                    rows = list(csv.DictReader(buf))
                    self.assertGreater(len(rows), 0)
                    self.assertEqual(tuple(rows[0].keys()), expected_cols)
                    for row in rows:
                        self.assertEqual(row["price"], "", f"Non-empty price cell in {csv_name}")

            # Verify reproduction_plan.json carries accurate command, inputs, and limits
            rtm_plan = json.loads((out1 / "reproduction_plan.json").read_text(encoding="utf-8"))
            self.assertEqual(rtm_plan["bundle_kind"], RTM_RESULT_KIND)
            self.assertEqual(rtm_plan["inputs"], ["input_manifest.json"])
            self.assertNotIn("no recorded command template", rtm_plan["command"])
            self.assertFalse(any("dimensionless" in lim.lower() for lim in rtm_plan["limits"]))

            # Bundle verification + tamper rejection
            ver = verify_bundle(out1, strict=True)
            self.assertTrue(ver["bytes_verified"], ver["errors"])
            self.assertEqual(ver["errors"], [])
            self.assertEqual(ver["warnings"], [])

            (out1 / "channel_observability_contract.csv").write_bytes(b"tampered\n")
            ver_bad = verify_bundle(out1, strict=False)
            self.assertFalse(ver_bad["bytes_verified"])
            self.assertTrue(any("channel_observability_contract.csv" in e for e in ver_bad["errors"]))

    def test_schematic_drift_clears_when_disaggregated_and_fails_on_research_leakage(self) -> None:
        # 1. Construct disaggregated schematics that resolve the lumped inline_sensors drift
        remediated_sch = {
            "schema_version": 1,
            "components": [
                {"id": "early_habitat", "label": "Habitat", "lane": "habitat", "kind": "vessel"},
                {"id": "growth_chamber", "label": "Growth", "lane": "habitat", "kind": "vessel"},
                {"id": "living_interface", "label": "Living", "lane": "habitat", "kind": "vessel"},
                {"id": "synthetic_exchange", "label": "Synthetic", "lane": "habitat", "kind": "vessel"},
                {"id": "sustained_exchange", "label": "Sustained", "lane": "habitat", "kind": "vessel"},
                {"id": "reservoir", "label": "Reservoir", "lane": "delivery", "kind": "fluidics"},
                {"id": "pump_a", "label": "Pump A", "lane": "delivery", "kind": "fluidics"},
                {"id": "pump_b", "label": "Pump B", "lane": "delivery", "kind": "fluidics"},
                {"id": "oxygenator", "label": "Oxygenator", "lane": "delivery", "kind": "fluidics"},
                {"id": "heater", "label": "Heater", "lane": "delivery", "kind": "fluidics"},
                {"id": "dialyzer", "label": "Dialyzer", "lane": "delivery", "kind": "fluidics"},
                {"id": "gas_supply", "label": "Gas", "lane": "delivery", "kind": "supply"},
                {"id": "power", "label": "Power", "lane": "delivery", "kind": "power"},
                {"id": "pre_remixing_post_oxygenator_sensors", "label": "Pre-remixing post_oxygenator", "lane": "monitoring", "kind": "sensing"},
                {"id": "regional_do2_branch_sensors", "label": "Regional DO2 twin_branch cerebral visceral", "lane": "monitoring", "kind": "sensing"},
                {"id": "redundant_secondary_sensors", "label": "Independent redundant secondary_sensor pair", "lane": "monitoring", "kind": "sensing"},
                {"id": "metered_actuator_telemetry", "label": "Metered actuator_meter pump_tach", "lane": "monitoring", "kind": "sensing"},
                {"id": "state_estimation", "label": "EKF", "lane": "monitoring", "kind": "control"},
                {"id": "controller", "label": "Control", "lane": "monitoring", "kind": "control"},
                {"id": "alarms", "label": "Alarms", "lane": "monitoring", "kind": "control"},
                {"id": "d_probe", "label": "D", "lane": "research", "kind": "sensing"},
                {"id": "m_readout", "label": "M", "lane": "research", "kind": "sensing"},
                {"id": "p_staging", "label": "P", "lane": "research", "kind": "sensing"},
                {"id": "boundary_probe", "label": "B", "lane": "research", "kind": "sensing"},
                {"id": "internal_delivery", "label": "ID", "lane": "research", "kind": "sensing"},
                {"id": "maturation_endpoints", "label": "ME", "lane": "research", "kind": "sensing"},
                {"id": "transition_readiness", "label": "TR", "lane": "research", "kind": "sensing"},
                {"id": "destructive_branch", "label": "DB", "lane": "research", "kind": "sensing"},
                {"id": "unit_registry", "label": "Registry", "lane": "research", "kind": "human"},
                {"id": "robot_service", "label": "Robot", "lane": "automation", "kind": "robotics"},
                {"id": "human_override", "label": "Human", "lane": "automation", "kind": "human"},
            ],
            "connections": [
                {"from": "pre_remixing_post_oxygenator_sensors", "to": "state_estimation", "label": "telemetry"},
                {"from": "d_probe", "to": "unit_registry", "label": "research record"},
            ],
        }
        sch_map = {
            str(s["path"]): remediated_sch
            for s in self.rtm_cfg["schematics_audit_contract"]["schematics"]
        }
        res_clean = rtm.detect_schematic_observability_drift(self.rtm_cfg, sch_map)
        self.assertEqual(res_clean["n_critical_observability_drifts"], 0)
        self.assertTrue(res_clean["research_to_control_isolation_verified"])

        # 2. Tamper research-lane isolation by routing d_probe -> controller
        leaky_sch = copy.deepcopy(remediated_sch)
        leaky_sch["connections"].append({"from": "d_probe", "to": "controller", "label": "illegal feedback"})
        sch_map_leaky = dict(sch_map)
        sch_map_leaky["config/schematics/early_exchange_system_v2.json"] = leaky_sch
        res_leaky = rtm.detect_schematic_observability_drift(self.rtm_cfg, sch_map_leaky)
        self.assertFalse(res_leaky["research_to_control_isolation_verified"])
        self.assertEqual(len(res_leaky["research_to_control_isolation_violations"]), 1)
        self.assertEqual(res_leaky["research_to_control_isolation_violations"][0]["from"], "d_probe")
        self.assertEqual(res_leaky["research_to_control_isolation_violations"][0]["to"], "controller")

    def test_negative_rtm_tamper_rejections(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)

            # 1. Non-null price anywhere must fail closed with InputError
            bad_price = copy.deepcopy(self.rtm_cfg)
            bad_price["open_benchtop_test_queue"][0]["price"] = 199.99
            bad_price_path = td_path / "bad_price.json"
            bad_price_path.write_bytes(json_bytes(bad_price))
            with self.assertRaises(InputError):
                rtm_audit(REPO_ROOT, td_path / "out-bad-price", rtm_config_path=bad_price_path)

            # 1b. Non-null price_usd / prices tokens must also fail closed with InputError
            for extra_key, extra_val in (("price_usd", 10.0), ("prices", [5.0]), ("unit_price_eur", 1.0)):
                bad_tok = copy.deepcopy(self.rtm_cfg)
                bad_tok["open_benchtop_test_queue"][0][extra_key] = extra_val
                bad_tok_path = td_path / f"bad_{extra_key}.json"
                bad_tok_path.write_bytes(json_bytes(bad_tok))
                with self.assertRaises(InputError):
                    rtm_audit(REPO_ROOT, td_path / f"out-bad-{extra_key}", rtm_config_path=bad_tok_path)

            # 2. Procurement authorization flipped to true OR integer 0/1 boolean bypass must fail closed
            for gk, bad_val, tag in (
                ("procurement_authorized", True, "proc_true"),
                ("procurement_authorized", 0, "proc_int0"),
                ("all_prices_null", 1, "prices_int1"),
                ("biological_gates_advanced", False, "gates_bool_false"),
            ):
                bad_gr = copy.deepcopy(self.rtm_cfg)
                bad_gr["guardrails"][gk] = bad_val
                bad_gr_path = td_path / f"bad_{tag}.json"
                bad_gr_path.write_bytes(json_bytes(bad_gr))
                with self.assertRaises(InputError):
                    rtm_audit(REPO_ROOT, td_path / f"out-bad-{tag}", rtm_config_path=bad_gr_path)

            # 3. Unknown verification tier must fail closed with InputError
            bad_tier = copy.deepcopy(self.rtm_cfg)
            bad_tier["requirements"][0]["verification_tier"] = "invented_tier"
            bad_tier_path = td_path / "bad_tier.json"
            bad_tier_path.write_bytes(json_bytes(bad_tier))
            with self.assertRaises(InputError):
                rtm_audit(REPO_ROOT, td_path / "out-bad-tier", rtm_config_path=bad_tier_path)

            # 4. Biological gate G2 downgraded to software_verified must fail Gate 1 with VerificationGateError
            bad_gate = copy.deepcopy(self.rtm_cfg)
            for g in bad_gate["gates"]:
                if g["id"] == "G2":
                    g["verification_tier"] = "software_verified"
            bad_gate_path = td_path / "bad_gate.json"
            bad_gate_path.write_bytes(json_bytes(bad_gate))
            with self.assertRaises(VerificationGateError) as ctx_gate:
                rtm_audit(REPO_ROOT, td_path / "out-bad-gate", rtm_config_path=bad_gate_path)
            self.assertIn("roadmap_alignment_and_zero_gate_advancement", str(ctx_gate.exception))

            # 5. Non-existent mapped file or unregistered D29 bundle must fail Gate 3 with VerificationGateError
            bad_file = copy.deepcopy(self.rtm_cfg)
            bad_file["requirements"][0]["mapped_files"].append("src/wombmodels/does_not_exist_phantom.py")
            bad_file["requirements"][0]["mapped_d29_bundles"].append("unregistered_fake_bundle")
            bad_file_path = td_path / "bad_file.json"
            bad_file_path.write_bytes(json_bytes(bad_file))
            with self.assertRaises(VerificationGateError) as ctx_file:
                rtm_audit(REPO_ROOT, td_path / "out-bad-file", rtm_config_path=bad_file_path)
            self.assertIn("mapped_artifacts_bundles_and_wave_fg_receipts_verified", str(ctx_file.exception))


if __name__ == "__main__":
    unittest.main()
