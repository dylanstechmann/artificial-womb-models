"""Pure-stdlib verification and parity regression suite for Wave G (Study 3.1 3D Reaction-Diffusion).

100% Python standard library (zero third-party imports). Auto-discovered by both
``unittest discover`` and ``scripts/fast_tests.py``.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.host_path_helpers import assert_no_host_path_leak
from wombmodels.artifacts import InputError, json_bytes

ROOT = Path(__file__).resolve().parents[2]
HELPER_PATH = ROOT / "scripts" / "colab" / "generate_wave_g_parity_reference.py"
STUDY_31_PATH = ROOT / "scripts" / "colab" / "study_3_1_3d_reaction_diffusion.py"
WAVE_G_DIR = ROOT / "config" / "colab_studies" / "wave_g_2026_12_29"
SUMMARY_PATH = WAVE_G_DIR / "study_3_1_3d_diffusion_summary.json"
RECEIPT_PATH = WAVE_G_DIR / "receipt.json"
DOSSIER_PATH = ROOT / "docs" / "COLAB_3D_REACTION_DIFFUSION_VALIDATION_2026-12-29.md"

FORBIDDEN_THIRD_PARTY_MODULES = frozenset({
    "jax",
    "jaxlib",
    "numpyro",
    "numpy",
    "scipy",
    "torch",
    "taichi",
    "warp",
    "fenics",
    "dolfinx",
})


def _load_helper_module():
    if not HELPER_PATH.is_file():
        raise FileNotFoundError(f"Wave G parity helper missing: {HELPER_PATH}")
    spec = importlib.util.spec_from_file_location("wave_g_parity_helper", HELPER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not create module spec for {HELPER_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class WaveGParityHelperUnitTests(unittest.TestCase):
    """Pure-stdlib unit tests for scripts/colab/generate_wave_g_parity_reference.py."""

    def test_build_wave_g_parity_reference_covers_all_regimes_analytic_and_krogh_baselines(self) -> None:
        mod = _load_helper_module()
        ref = mod.build_wave_g_parity_reference(ROOT)

        self.assertEqual(ref["wave_id"], mod.WAVE_G_ID)
        self.assertEqual(ref["guardrails"], mod.WAVE_G_GUARDRAILS)
        self.assertEqual(len(ref["regimes"]), 13)
        self.assertEqual(len(ref["pointwise_reaction_probes"]), 12)
        self.assertEqual(len(ref["davenport_ph_probes"]), 20)

        # Stage 0 analytic & 1D nonlinear baselines
        self.assertEqual(set(ref["stage0_analytic"]["zeroth_order"]), {"slab", "cylinder", "sphere"})
        self.assertIn("first_order_sphere", ref["stage0_analytic"])
        self.assertIn("krogh_erlang_cylinder", ref["stage0_analytic"])
        nl = ref["stage0_nonlinear_1d_sphere"]
        self.assertEqual(set(nl), {"r_200um", "r_300um"})
        for rkey in ("r_200um", "r_300um"):
            self.assertEqual(nl[rkey]["n_cells"], 128)
            self.assertLess(nl[rkey]["carbon_balance_rel_residual"], 1e-12)

        # 1D critical radii across slab (0), cylinder (1), sphere (2)
        cr = ref["critical_radii_1d"]
        for rid in (
            "mouse_aguilera_21pct_5mbar",
            "mouse_bondarenko_20pct_0mbar",
            "human_jauniaux_17p9mmHg_5p5mM",
            "mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2",
            "mouse_counterfactual_hyperbaric_21pct_6p5psi_scaled_co2",
            "mouse_lokshtanov_preprint_40pct_22mM_5mbar",
            "mouse_lokshtanov_preprint_80pct_33mM_5mbar",
            "mouse_lokshtanov_preprint_95pct_44mM_5mbar",
        ):
            self.assertIn(rid, cr)
        for geom_key in ("slab", "cylinder", "sphere"):
            self.assertIn(geom_key, cr["mouse_aguilera_21pct_5mbar"])
            self.assertIn(geom_key, cr["human_jauniaux_17p9mmHg_5p5mM"])

        # Strict mouse vs. human morphometry and Krogh capillary separation
        self.assertEqual(ref["morphometry"]["aguilera_2021"]["total_cells"], 216)
        self.assertEqual(len(ref["morphometry"]["aguilera_2021"]["groups"]), 8)
        self.assertEqual(len(ref["morphometry"]["human_cs5_cs14"]), 10)

        krogh = ref["krogh_1d_baselines"]
        self.assertEqual(set(krogh), {"human_capillary_track", "mouse_capillary_track"})
        h_bath = krogh["human_capillary_track"]["bath"]
        m_bath = krogh["mouse_capillary_track"]["bath"]
        self.assertAlmostEqual(h_bath["c_glc_mM"], 5.5, places=12)
        self.assertAlmostEqual(h_bath["pco2_mmHg"], 38.0, places=12)
        self.assertAlmostEqual(h_bath["c_lac_mM"], 1.0, places=12)
        self.assertAlmostEqual(h_bath["po2_mmHg"], 30.0, places=12)
        self.assertAlmostEqual(m_bath["c_glc_mM"], 22.2, places=12)
        self.assertAlmostEqual(m_bath["c_lac_mM"], 0.0, places=12)
        self.assertAlmostEqual(m_bath["po2_mmHg"], 50.0, places=12)
        self.assertLess(abs(m_bath["pco2_mmHg"] - 35.83), 0.1)
        for track in ("human_capillary_track", "mouse_capillary_track"):
            self.assertEqual(sorted(krogh[track]["by_r_krogh_um"]), ["40", "60", "80"])

        assert_no_host_path_leak(self, json.dumps(ref, sort_keys=True), label="parity_reference_wave_g")

    def test_sanitize_wave_g_payload_strips_vm_keys_rejects_paths_and_enforces_guardrails(self) -> None:
        mod = _load_helper_module()
        raw = {
            "wave_id": mod.WAVE_G_ID,
            "vm_id": "gpu-t4-s-usw4a3-secretvm",
            "workspace_dir": "/content/workspaces/womb-wave-g-1234",
            "kernel_id": "abc-123",
            "nested": {"local_path": "/workspace/artificial-womb-models/foo", "ok": 1.25},
            "guardrails": dict(mod.WAVE_G_GUARDRAILS),
        }
        cleaned = mod.sanitize_wave_g_payload(raw)
        self.assertNotIn("vm_id", cleaned)
        self.assertNotIn("workspace_dir", cleaned)
        self.assertNotIn("kernel_id", cleaned)
        self.assertNotIn("local_path", cleaned["nested"])
        self.assertEqual(cleaned["nested"]["ok"], 1.25)
        assert_no_host_path_leak(self, json.dumps(cleaned, sort_keys=True), label="sanitized_payload")

        for bad_val in (
            "/content/run.log",
            "/workspace/artificial-womb-models",
            "/home/vscode/secret",
            "C:\\Users\\owner\\repo",
            "gpu-t4-s-usw4a3-wx28sxykknbc",
        ):
            with self.assertRaises(InputError):
                mod.sanitize_wave_g_payload({
                    "note": bad_val,
                    "guardrails": dict(mod.WAVE_G_GUARDRAILS),
                })

        bad_guard = dict(mod.WAVE_G_GUARDRAILS)
        bad_guard["biological_gates_advanced"] = 1
        with self.assertRaises(InputError):
            mod.sanitize_wave_g_payload({"guardrails": bad_guard})

    def test_build_and_verify_wave_g_receipt_detects_tamper_missing_core_key_and_path_traversal(self) -> None:
        mod = _load_helper_module()
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            # Populate core pinned files + dummy tracked files
            for rel in mod.CORE_PINNED_INPUT_PATHS:
                p = troot / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"# pinned {rel}\n", encoding="utf-8")
            tracked_rel = (
                "scripts/colab/generate_wave_g_parity_reference.py",
                "config/colab_studies/wave_g_2026_12_29/study_3_1_3d_diffusion_summary.json",
            )
            (troot / tracked_rel[0]).parent.mkdir(parents=True, exist_ok=True)
            (troot / tracked_rel[0]).write_text("# helper\n", encoding="utf-8")
            (troot / tracked_rel[1]).parent.mkdir(parents=True, exist_ok=True)
            (troot / tracked_rel[1]).write_bytes(json_bytes({"ok": True, "guardrails": mod.WAVE_G_GUARDRAILS}))

            receipt = mod.build_wave_g_receipt(troot, tracked_rel_paths=tracked_rel)
            receipt_path = troot / "config" / "colab_studies" / "wave_g_2026_12_29" / "receipt.json"
            receipt_raw = json_bytes(receipt)
            receipt_path.write_bytes(receipt_raw)
            self.assertNotIn(b"timestamp", receipt_raw.lower())
            self.assertNotIn(b"created_at", receipt_raw.lower())
            assert_no_host_path_leak(self, receipt_raw.decode("utf-8"), label="wave_g_receipt")

            ver = mod.verify_wave_g_receipt(troot, receipt_path)
            self.assertTrue(ver["all_files_match"])
            self.assertEqual(ver["tracked_files_verified"], 2)
            self.assertEqual(ver["core_inputs_verified"], len(mod.CORE_PINNED_INPUT_PATHS))

            # 1-byte tamper must fail closed
            (troot / tracked_rel[0]).write_text("# helper!\n", encoding="utf-8")
            with self.assertRaises(InputError):
                mod.verify_wave_g_receipt(troot, receipt_path)
            (troot / tracked_rel[0]).write_text("# helper\n", encoding="utf-8")

            # Missing required core key must fail closed
            missing_core_receipt = json.loads(receipt_raw.decode("utf-8"))
            del missing_core_receipt["pinned_core_stdlib_inputs"][mod.CORE_PINNED_INPUT_PATHS[0]]
            bad_core_path = troot / "bad_core_receipt.json"
            bad_core_path.write_bytes(json_bytes(missing_core_receipt))
            with self.assertRaises(InputError):
                mod.verify_wave_g_receipt(troot, bad_core_path)

            # Path traversal must fail closed
            for evil_key in ("../outside.txt", "/etc/passwd"):
                evil_receipt = json.loads(receipt_raw.decode("utf-8"))
                evil_receipt["tracked_wave_g_files"][evil_key] = {"sha256": "0" * 64, "bytes": 0}
                evil_path = troot / "evil_receipt.json"
                evil_path.write_bytes(json_bytes(evil_receipt))
                with self.assertRaises(InputError):
                    mod.verify_wave_g_receipt(troot, evil_path)

    def test_pure_stdlib_imports_in_src_tests_and_wave_g_helper(self) -> None:
        self.assertTrue(HELPER_PATH.is_file(), f"Missing {HELPER_PATH}")
        scan_files = [
            *sorted((ROOT / "src" / "wombmodels").rglob("*.py")),
            *sorted((ROOT / "tests").rglob("*.py")),
            HELPER_PATH,
        ]
        for py_path in scan_files:
            if "__pycache__" in py_path.parts:
                continue
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, FORBIDDEN_THIRD_PARTY_MODULES, f"Forbidden import {top!r} in {py_path}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, FORBIDDEN_THIRD_PARTY_MODULES, f"Forbidden import {top!r} in {py_path}")

    def test_study_3_1_script_parses_cleanly_and_declares_required_entry_points(self) -> None:
        self.assertTrue(STUDY_31_PATH.is_file(), f"Missing {STUDY_31_PATH}")
        src = STUDY_31_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(STUDY_31_PATH))
        defined_funcs = {
            node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
        }
        for req_fn in (
            "assert_stage0_parity",
            "solve_3d_coupled_steady_state",
            "run_study_3_1a_morphometry",
            "run_study_3_1b_pressure_hyperoxia",
            "run_study_3_1c_heterogeneity_occlusion",
            "run_study_3_1d_krogh_arrays",
        ):
            self.assertIn(req_fn, defined_funcs, f"Study 3.1 script missing required function {req_fn!r}")
        for req_token in ("jax_enable_x64", "d_dim", "carbon_conservation", "biological_gates_advanced"):
            self.assertIn(req_token, src, f"Study 3.1 script missing required token {req_token!r}")
        proc = subprocess.run(
            [sys.executable, "-B", str(STUDY_31_PATH), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"--help failed: {proc.stderr}")
        self.assertIn("--parity-ref", proc.stdout)
        self.assertIn("--budget-cu", proc.stdout)
        self.assertIn("--grid-tier", proc.stdout)


if __name__ == "__main__":
    unittest.main()
