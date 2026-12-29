"""Pure-stdlib verification & replay tests for Wave F Colab GPU studies (3.4 & 3.2)."""
from __future__ import annotations

import ast
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError, json_bytes
from tests.host_path_helpers import assert_no_host_path_leak

ROOT = Path(__file__).resolve().parents[2]
HELPER_PATH = ROOT / "scripts" / "colab" / "generate_parity_reference.py"
STUDY_34_PATH = ROOT / "scripts" / "colab" / "study_3_4_pareto_and_control_sweep.py"
STUDY_32_PATH = ROOT / "scripts" / "colab" / "study_3_2_bayesian_nuts_identifiability.py"

FORBIDDEN_THIRD_PARTY_MODULES = frozenset({
    "jax",
    "jaxlib",
    "numpyro",
    "numpy",
    "scipy",
    "torch",
    "tensorflow",
    "pymc",
    "arviz",
})


def _load_helper_module():
    if not HELPER_PATH.is_file():
        raise FileNotFoundError(f"Missing helper module: {HELPER_PATH}")
    spec = importlib.util.spec_from_file_location("wave_f_parity_helper", HELPER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ColabParityHelperUnitTests(unittest.TestCase):
    def test_build_parity_reference_contains_unrounded_m3a_m3b_m3c_targets(self):
        helper = _load_helper_module()
        ref = helper.build_parity_reference(ROOT)

        self.assertEqual(ref["schema_version"], 1)
        self.assertEqual(ref["guardrails"]["biological_gates_advanced"], 0)
        self.assertFalse(ref["guardrails"]["clinical_setpoints"])
        self.assertFalse(ref["guardrails"]["procurement_authorized"])
        self.assertFalse(ref["guardrails"]["cross_species_pooling"])
        self.assertFalse(ref["guardrails"]["oracle_ground_truth_available_in_deployment"])

        # Module 3A: 18 baseline geometries x 2 cohorts (24wk_VAA, 28wk_VA) + 2 stiff/saturated probes = 38
        m3a = ref["module_3a_unrounded_cases"]
        self.assertEqual(len(m3a), 38)
        cohorts = {row["cohort"] for row in m3a}
        self.assertIn("24wk_VAA", cohorts)
        self.assertIn("28wk_VA", cohorts)
        self.assertTrue(any(row["stiffness_auto_refined"] for row in m3a))
        self.assertTrue(any(row["hemolysis_loop_saturated_giersiepen"] for row in m3a))

        # Module 3B/3C: 8 T37/T38 actuated trajectories, 4 T39 worlds, 3 T39 overshoot probes, 3 policies
        self.assertEqual(len(ref["t37_t38_actuated_trajectories"]), 8)
        self.assertEqual(len(ref["t39_handoff_worlds"]), 4)
        for world_row in ref["t39_handoff_worlds"]:
            self.assertEqual(len(world_row["times_s"]), 26)
            self.assertEqual(len(world_row["observations_12ch"]), 26)
        self.assertEqual(len(ref["t39_continuous_overshoot_probes"]), 3)
        self.assertEqual(len(ref["module_3c_policy_rollouts"]), 3)
        policies = {row["policy"] for row in ref["module_3c_policy_rollouts"]}
        self.assertEqual(policies, {"open_loop_baseline", "reactive_bulk_pi", "oracle_reference_bound"})
        oracle_rows = [r for r in ref["module_3c_policy_rollouts"] if r["policy"] == "oracle_reference_bound"]
        self.assertTrue(oracle_rows[0]["diagnostic_only"])

        self.assertIn("ovine_obs_sigmas", ref)
        self.assertEqual(len(ref["ovine_obs_sigmas"]), 12)
        self.assertIn("nominal_full", ref["module_3b_fim_crlb"])
        self.assertIn("nominal_50pct_dropout", ref["module_3b_fim_crlb"])
        self.assertIn("severe_full", ref["module_3b_fim_crlb"])

    def test_sanitize_summary_payload_strips_host_and_colab_paths_and_enforces_guardrails(self):
        helper = _load_helper_module()
        raw_payload = {
            "schema_version": 1,
            "hardware": {
                "accelerator": "NVIDIA L4",
                "vm_id": "gpu-l4-s-secret-1234",
                "workspace_dir": "/content/workspaces/womb-wave-f-abc",
            },
            "guardrails": {
                "biological_gates_advanced": 0,
                "clinical_setpoints": False,
                "procurement_authorized": False,
                "cross_species_pooling": False,
                "oracle_ground_truth_available_in_deployment": False,
                "simulation_only": True,
            },
            "nested": {"local_path": "/workspace/artificial-womb-models/foo.json", "ok": 42.0},
        }
        cleaned = helper.sanitize_summary_payload(raw_payload)
        self.assertNotIn("vm_id", cleaned["hardware"])
        self.assertNotIn("workspace_dir", cleaned["hardware"])
        self.assertNotIn("local_path", cleaned["nested"])
        self.assertEqual(cleaned["hardware"]["accelerator"], "NVIDIA L4")
        raw_bytes = json_bytes(cleaned)
        assert_no_host_path_leak(self, raw_bytes, ROOT, Path("/content/workspaces/womb-wave-f-abc"), label="sanitized")
        self.assertNotIn(b"/content/", raw_bytes)

        # Unstripped host path in a non-dropped value field must fail closed.
        leaky = {
            "schema_version": 1,
            "note": "saved from /home/vscode/secret.json",
            "guardrails": raw_payload["guardrails"],
        }
        with self.assertRaises(InputError):
            helper.sanitize_summary_payload(leaky)

        # Missing or violated non-clinical guardrail must fail closed.
        bad_guardrail = {
            "schema_version": 1,
            "guardrails": {**raw_payload["guardrails"], "biological_gates_advanced": 1},
        }
        with self.assertRaises(InputError):
            helper.sanitize_summary_payload(bad_guardrail)

    def test_build_and_verify_wave_f_receipt_detects_tamper_and_omits_timestamps(self):
        helper = _load_helper_module()
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            # Populate minimal tracked files and core inputs needed by receipt builder
            rel_files = [
                "scripts/colab/generate_parity_reference.py",
                "config/colab_studies/wave_f_2026_12_29/study_3_4_pareto_summary.json",
                "examples/colab_counterexamples/01_test.json",
            ]
            for rel in rel_files:
                p = fake_root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b'{"ok": true}\n')
            for core_rel in helper.CORE_PINNED_INPUT_PATHS:
                p = fake_root / core_rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(f"# stub {core_rel}\n".encode("utf-8"))

            receipt = helper.build_wave_f_receipt(fake_root, rel_files)
            raw_receipt = json_bytes(receipt)
            self.assertNotIn(b"timestamp", raw_receipt.lower())
            self.assertNotIn(b"created_at", raw_receipt.lower())
            assert_no_host_path_leak(self, raw_receipt, fake_root, label="wave_f_receipt")

            receipt_path = fake_root / "config" / "colab_studies" / "wave_f_2026_12_29" / "receipt.json"
            receipt_path.write_bytes(raw_receipt)
            verified = helper.verify_wave_f_receipt(fake_root, receipt_path)
            self.assertTrue(verified["all_files_match"])
            self.assertEqual(verified["tracked_files_verified"], len(rel_files))

            # Tamper 1 byte -> must fail closed
            target = fake_root / rel_files[1]
            target.write_bytes(b'{"ok":false}\n')
            with self.assertRaises(InputError):
                helper.verify_wave_f_receipt(fake_root, receipt_path)

    def test_src_and_tests_contain_zero_third_party_colab_imports(self):
        offenders: list[tuple[str, str]] = []
        for scan_root in (ROOT / "src" / "wombmodels", ROOT / "tests"):
            for py_path in sorted(scan_root.rglob("*.py")):
                if "__pycache__" in py_path.parts:
                    continue
                tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
                rel = py_path.relative_to(ROOT).as_posix()
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            top = alias.name.split(".")[0]
                            if top in FORBIDDEN_THIRD_PARTY_MODULES:
                                offenders.append((rel, top))
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        top = node.module.split(".")[0]
                        if top in FORBIDDEN_THIRD_PARTY_MODULES:
                            offenders.append((rel, top))
        self.assertEqual(offenders, [], f"Forbidden third-party imports found: {offenders}")

    def test_study_3_4_script_parses_cleanly_and_declares_required_entry_points(self):
        self.assertTrue(STUDY_34_PATH.is_file(), f"Missing {STUDY_34_PATH}")
        source = STUDY_34_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(STUDY_34_PATH))
        fn_names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        for req in (
            "assert_stage0_parity",
            "run_study_3_4a_pareto",
            "run_study_3_4b_control_sweep",
            "run_ar1_persistence_sweep",
            "main",
        ):
            self.assertIn(req, fn_names, f"Missing required function {req} in Study 3.4 script")
        self.assertIn("jax_enable_x64", source)
        self.assertIn("oracle_ground_truth_available_in_deployment", source)

        proc = subprocess.run(
            [sys.executable, "-B", str(STUDY_34_PATH), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"--help failed: {proc.stderr}")
        self.assertIn("--parity-ref", proc.stdout)
        self.assertIn("--out-summary", proc.stdout)
        self.assertIn("--out-candidates", proc.stdout)

    def test_study_3_2_script_parses_cleanly_and_declares_required_entry_points(self):
        self.assertTrue(STUDY_32_PATH.is_file(), f"Missing {STUDY_32_PATH}")
        source = STUDY_32_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(STUDY_32_PATH))
        fn_names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        for req in (
            "assert_stage0_parity",
            "run_pilot_budget_check",
            "run_study_3_2_nuts",
            "select_bulk_only_ridge_twins",
            "main",
        ):
            self.assertIn(req, fn_names, f"Missing required function {req} in Study 3.2 script")
        self.assertIn("jax_enable_x64", source)
        self.assertIn("20261231", source)
        for cell_name in (
            "t38_nominal_bulk_only",
            "t38_nominal_bulk_plus_regional_do2",
            "t38_nominal_bulk_plus_pre_remixing",
            "t38_nominal_full_combined",
            "t38_nominal_full_combined_50pct_dropout",
            "t38_nominal_full_combined_unmodeled_flow_drift",
            "t38_severe_fault_bulk_only",
            "t38_severe_fault_full_combined",
            "t39_overshoot_post_settle_only",
            "t39_overshoot_full_window",
        ):
            self.assertIn(cell_name, source, f"Missing NUTS cell {cell_name}")

        proc = subprocess.run(
            [sys.executable, "-B", str(STUDY_32_PATH), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"--help failed: {proc.stderr}")
        self.assertIn("--parity-ref", proc.stdout)
        self.assertIn("--out-summary", proc.stdout)
        self.assertIn("--out-twins", proc.stdout)


if __name__ == "__main__":
    unittest.main()
