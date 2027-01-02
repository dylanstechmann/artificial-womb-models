"""Pure-stdlib verification and parity regression suite for Wave G (Study 3.1 3D Reaction-Diffusion).

100% Python standard library (zero third-party imports). Auto-discovered by both
``unittest discover`` and ``scripts/fast_tests.py``.
"""
from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.host_path_helpers import assert_no_host_path_leak
from wombmodels.artifacts import InputError, json_bytes
from wombmodels.benchmarks.avascular_diffusion_audit import _build_regime_catalog
from wombmodels.cli import main as cli_main
from wombmodels.physics.reaction_diffusion import (
    DEFAULT_BETA_NB_MM_PER_PH,
    METABOLIC_DEMAND_PRESETS,
    PK1_PRIME_37C,
    analytic_first_order_sphere,
    analytic_krogh_erlang_cylinder,
    analytic_zeroth_order,
    find_critical_radii_four_thresholds,
    kinetics_with_beta_buf,
    solve_davenport_ph,
)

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


def _assert_no_wave_g_host_or_colab_leaks(
    test_case: unittest.TestCase,
    text: str,
    *,
    label: str,
) -> None:
    """Enforce both host-path byte scanning (with real candidate paths) and Colab VM/path regexes."""
    mod = _load_helper_module()
    assert_no_host_path_leak(
        test_case,
        text.encode("utf-8"),
        ROOT,
        Path.home(),
        HELPER_PATH,
        SUMMARY_PATH,
        RECEIPT_PATH,
        DOSSIER_PATH,
        label=label,
    )
    for pat in mod._FORBIDDEN_PATH_PATTERNS:
        test_case.assertIsNone(
            pat.search(text),
            f"Forbidden host/Colab path pattern {pat.pattern!r} leaked in {label}",
        )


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

        _assert_no_wave_g_host_or_colab_leaks(self, json.dumps(ref, sort_keys=True), label="parity_reference_wave_g")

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
        _assert_no_wave_g_host_or_colab_leaks(self, json.dumps(cleaned, sort_keys=True), label="sanitized_payload")

        # Negative check proving host-path detector is active (not a silent no-op)
        with self.assertRaises(AssertionError):
            _assert_no_wave_g_host_or_colab_leaks(self, f"leaked {ROOT}", label="negative_root_leak")
        with self.assertRaises(AssertionError):
            _assert_no_wave_g_host_or_colab_leaks(self, "leaked /Users/alice/repo", label="negative_users_leak")

        for bad_val in (
            "/content/run.log",
            "/workspace/artificial-womb-models",
            "/home/vscode/secret",
            "/Users/alice/repo",
            "C:\\Users\\owner\\repo",
            "gpu-t4-s-usw4a3-wx28sxykknbc",
        ):
            with self.assertRaises(InputError):
                mod.sanitize_wave_g_payload({
                    "note": bad_val,
                    "guardrails": dict(mod.WAVE_G_GUARDRAILS),
                })

        # Forbidden path inside a dictionary key must also fail closed
        with self.assertRaises(InputError):
            mod.sanitize_wave_g_payload({
                "/content/leaked_key": 1.0,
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
            # Populate all core pinned inputs + all canonical tracked Wave G files
            for rel in mod.CORE_PINNED_INPUT_PATHS:
                p = troot / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"# pinned {rel}\n", encoding="utf-8")
            for rel in mod.DEFAULT_WAVE_G_TRACKED_PATHS:
                p = troot / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                if rel.endswith(".json"):
                    p.write_bytes(json_bytes({"ok": True, "guardrails": mod.WAVE_G_GUARDRAILS}))
                else:
                    p.write_text(f"# tracked {rel}\n", encoding="utf-8")

            receipt = mod.build_wave_g_receipt(troot)
            receipt_path = troot / "config" / "colab_studies" / "wave_g_2026_12_29" / "receipt.json"
            receipt_raw = json_bytes(receipt)
            receipt_path.write_bytes(receipt_raw)
            self.assertNotIn(b"timestamp", receipt_raw.lower())
            self.assertNotIn(b"created_at", receipt_raw.lower())
            self.assertNotIn(b"generated_at", receipt_raw.lower())
            _assert_no_wave_g_host_or_colab_leaks(self, receipt_raw.decode("utf-8"), label="wave_g_receipt")

            ver = mod.verify_wave_g_receipt(troot, receipt_path)
            self.assertTrue(ver["all_files_match"])
            self.assertEqual(ver["tracked_files_verified"], len(mod.DEFAULT_WAVE_G_TRACKED_PATHS))
            self.assertEqual(ver["core_inputs_verified"], len(mod.CORE_PINNED_INPUT_PATHS))

            # 1-byte tamper must fail closed
            t0 = troot / mod.DEFAULT_WAVE_G_TRACKED_PATHS[0]
            orig_t0 = t0.read_text(encoding="utf-8")
            t0.write_text(orig_t0 + "!", encoding="utf-8")
            with self.assertRaises(InputError):
                mod.verify_wave_g_receipt(troot, receipt_path)
            t0.write_text(orig_t0, encoding="utf-8")

            # Missing required core key must fail closed
            missing_core_receipt = json.loads(receipt_raw.decode("utf-8"))
            del missing_core_receipt["pinned_core_stdlib_inputs"][mod.CORE_PINNED_INPUT_PATHS[0]]
            bad_core_path = troot / "bad_core_receipt.json"
            bad_core_path.write_bytes(json_bytes(missing_core_receipt))
            with self.assertRaises(InputError):
                mod.verify_wave_g_receipt(troot, bad_core_path)

            # Missing canonical tracked Wave G key must fail closed
            missing_tracked_receipt = json.loads(receipt_raw.decode("utf-8"))
            del missing_tracked_receipt["tracked_wave_g_files"][mod.DEFAULT_WAVE_G_TRACKED_PATHS[-1]]
            bad_tracked_path = troot / "bad_tracked_receipt.json"
            bad_tracked_path.write_bytes(json_bytes(missing_tracked_receipt))
            with self.assertRaises(InputError):
                mod.verify_wave_g_receipt(troot, bad_tracked_path)

            # Mutated receipt identity fields or generated_at timestamp must fail closed
            for field, bad_val in (
                ("schema_version", 2),
                ("wave_id", "wrong-wave"),
                ("kind", "wrong_kind"),
                ("generated_at", "2026-12-29T00:00:00Z"),
            ):
                bad_id_receipt = json.loads(receipt_raw.decode("utf-8"))
                bad_id_receipt[field] = bad_val
                bad_id_path = troot / f"bad_{field}.json"
                bad_id_path.write_bytes(json_bytes(bad_id_receipt))
                with self.assertRaises(InputError, msg=f"Receipt failed to reject {field}={bad_val!r}"):
                    mod.verify_wave_g_receipt(troot, bad_id_path)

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


class WaveGColab3DDiffusionVerificationTests(unittest.TestCase):
    """Pure-stdlib verification of tracked Wave G Study 3.1 outputs, witnesses, bracketing & CLI replay."""

    _summary_cache: dict | None = None
    _receipt_cache: dict | None = None

    @classmethod
    def _summary(cls) -> dict:
        if cls._summary_cache is None:
            cls._summary_cache = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
        return cls._summary_cache

    @classmethod
    def _receipt(cls) -> dict:
        if cls._receipt_cache is None:
            cls._receipt_cache = json.loads(RECEIPT_PATH.read_text(encoding="utf-8"))
        return cls._receipt_cache

    def test_tracked_wave_g_receipt_integrity_size_guardrails_and_zero_host_paths(self) -> None:
        mod = _load_helper_module()
        self.assertTrue(SUMMARY_PATH.is_file(), f"Missing tracked summary: {SUMMARY_PATH}")
        self.assertTrue(RECEIPT_PATH.is_file(), f"Missing tracked receipt: {RECEIPT_PATH}")

        ver = mod.verify_wave_g_receipt(ROOT, RECEIPT_PATH)
        self.assertTrue(ver["all_files_match"])
        self.assertEqual(ver["core_inputs_verified"], len(mod.CORE_PINNED_INPUT_PATHS))
        self.assertEqual(ver["tracked_files_verified"], len(mod.DEFAULT_WAVE_G_TRACKED_PATHS))
        self.assertLess(ver["total_tracked_json_bytes"], 250_000)

        summary_text = SUMMARY_PATH.read_text(encoding="utf-8")
        receipt_text = RECEIPT_PATH.read_text(encoding="utf-8")
        for label, text in (("wave_g_summary", summary_text), ("wave_g_receipt", receipt_text)):
            _assert_no_wave_g_host_or_colab_leaks(self, text, label=label)

        self.assertNotIn("timestamp", receipt_text.lower())
        self.assertNotIn("created_at", receipt_text.lower())
        self.assertNotIn("generated_at", receipt_text.lower())

        summary = self._summary()
        receipt = self._receipt()
        self.assertEqual(summary["wave_id"], mod.WAVE_G_ID)
        self.assertEqual(summary["guardrails"], mod.WAVE_G_GUARDRAILS)
        self.assertEqual(receipt["guardrails"], mod.WAVE_G_GUARDRAILS)
        prov = summary["compute_provenance"]
        self.assertTrue(prov["jax_enable_x64"])
        self.assertLessEqual(prov["estimated_cu"], 25.0)
        self.assertEqual(prov["budget_cu_ceiling"], 25.0)

    def test_stage0_parity_convergence_orders_and_universal_carbon_conservation(self) -> None:
        summary = self._summary()
        s0 = summary["stage0_parity"]
        self.assertTrue(s0["passed"])

        # 0A: pointwise reaction/Jacobian & Davenport pH
        self.assertLess(s0["stage0a"]["max_reaction_abs_error"], 1e-13)
        self.assertLess(s0["stage0a"]["max_davenport_ph_abs_error"], 1e-13)
        self.assertLess(s0["stage0a"]["max_davenport_ph_residual"], 1e-12)

        # 0B: exact 0th-order across active dimensions D_dim in {1, 2, 3} + octant symmetry
        for geom, expected_dim in (("slab", 1), ("cylinder", 2), ("sphere", 3)):
            entry = s0["stage0b_zeroth_order"][geom]
            self.assertEqual(entry["d_dim"], expected_dim)
            self.assertLess(entry["max_abs_error_mM"], 1e-10)
        self.assertLess(s0["stage0b_octant_symmetry_max_diff"], 1e-12)

        # 0C-i, 0C-ii (inner capillary Dirichlet O(h^2) L2 + tight L_inf), 0C-iii (outer curved Neumann)
        c1_rows = s0["stage0c_first_order_sphere"]["rows"]
        self.assertEqual([int(r["n_minor"]) for r in c1_rows], [32, 64, 96, 128])
        for a, b in zip(c1_rows, c1_rows[1:]):
            self.assertLess(b["max_abs_error_mM"], a["max_abs_error_mM"], "Stage 0C-i error not strictly decreasing")
        self.assertLess(c1_rows[-1]["max_abs_error_mM"], 1e-3)
        self.assertGreaterEqual(s0["stage0c_first_order_sphere"]["empirical_order_32_to_128"], 1.8)

        c2_rows = s0["stage0c_krogh_inner_dirichlet"]["rows"]
        self.assertEqual([int(r["n_xy"]) for r in c2_rows], [48, 96, 144, 192])
        for a, b in zip(c2_rows, c2_rows[1:]):
            self.assertLess(b["l2_error_mM"], a["l2_error_mM"], "Stage 0C-ii L2 error not strictly decreasing")
            self.assertLess(b["max_abs_error_mM"], a["max_abs_error_mM"], "Stage 0C-ii L_inf error not strictly decreasing")
        self.assertGreaterEqual(s0["stage0c_krogh_inner_dirichlet"]["empirical_l2_order_48_to_192"], 1.8)
        self.assertLess(c2_rows[-1]["max_abs_error_mM"], 5e-4)

        c3_rows = s0["stage0c_krogh_outer_neumann"]["rows"]
        self.assertEqual([int(r["n_xy"]) for r in c3_rows], [48, 96, 144])
        for a, b in zip(c3_rows, c3_rows[1:]):
            self.assertLess(b["max_abs_error_mM"], a["max_abs_error_mM"], "Stage 0C-iii L_inf error not strictly decreasing")
        self.assertGreaterEqual(s0["stage0c_krogh_outer_neumann"]["empirical_order_48_to_144"], 1.3)
        self.assertLess(c3_rows[-1]["max_abs_error_mM"], 1e-4)

        # 0D: coupled nonlinear 4-species 3D sphere vs 1D Module 2A & critical radii (incl. N=96 spot check)
        for rkey in ("r_200um", "r_300um"):
            rows_list = s0["stage0d_nonlinear_sphere"][rkey]
            self.assertEqual([int(row["n_minor"]) for row in rows_list], [32, 64, 96, 128])
            for a, b in zip(rows_list, rows_list[1:]):
                self.assertLess(
                    b["max_rel_diff_vs_1d"],
                    a["max_rel_diff_vs_1d"],
                    f"Stage 0D {rkey} max_rel_diff_vs_1d not strictly decreasing",
                )
            rows = {int(row["n_minor"]): row for row in rows_list}
            self.assertLess(rows[96]["max_rel_diff_vs_1d"], 5e-3)
            self.assertLess(rows[128]["max_rel_diff_vs_1d"], 3e-3)
            for row in rows.values():
                self.assertLess(row["carbon_conservation_rel_residual"], 1e-12)

        cr_stage0d = s0["stage0d_critical_radii_sphere"]
        cr_diffs = cr_stage0d["n64_rel_diffs"]
        for key in ("o2", "lac", "ph_beta05", "ph_beta0"):
            self.assertLess(cr_diffs[key], 0.01, f"Stage 0D critical radius {key} drifted: {cr_diffs[key]}")
        n96_spot = cr_stage0d["n96_spot_um"]
        ref_1d = cr_stage0d["ref_1d_um"]
        for key, ref_key in (("o2", "r_o2_um"), ("ph_beta05", "r_ph_beta05_um")):
            rel_n96 = abs(n96_spot[key] - ref_1d[ref_key]) / ref_1d[ref_key]
            self.assertLess(rel_n96, 5e-3, f"Stage 0D N=96 spot check {key} drifted: {rel_n96}")

        # Universal discrete carbon conservation across all coupled 3D solves
        self.assertLess(summary["max_global_carbon_rel_residual"], 1e-12)
        self.assertGreaterEqual(summary["compute_provenance"]["total_3d_coupled_solves_checked"], 500)

    def test_pure_stdlib_recomputation_of_all_16_1d_analytic_and_davenport_witnesses(self) -> None:
        summary = self._summary()
        witnesses = summary["verification_witnesses"]
        self.assertEqual(len(witnesses), 16)

        regimes_by_id = {reg["regime_id"]: reg for reg in _build_regime_catalog()}
        kin_nom_b0 = kinetics_with_beta_buf(METABOLIC_DEMAND_PRESETS["nominal"], 0.0)
        geom_map = {"slab": 0, "cylinder": 1, "sphere": 2}

        checked = 0
        for w in witnesses:
            kind = w["kind"]
            if kind == "analytic_zeroth_order":
                recomp = analytic_zeroth_order(
                    [0.0],
                    w["r_outer_m"],
                    w["c_bath_mM"],
                    w["d_m2_s"],
                    w["q0_mM_s"],
                    int(w["geometry"]),
                )[0]
                self.assertLess(abs(recomp - w["expected_center_c_mM"]), 1e-12, w["witness_id"])
            elif kind == "analytic_first_order_sphere":
                prof_1, _phi, eta = analytic_first_order_sphere(
                    [0.0],
                    w["r_outer_m"],
                    w["c_bath_mM"],
                    w["d_m2_s"],
                    w["k1_per_s"],
                )
                self.assertLess(abs(prof_1[0] - w["expected_center_c_mM"]), 1e-12, w["witness_id"])
                self.assertLess(abs(eta - w["expected_eta"]), 1e-12, w["witness_id"])
            elif kind == "analytic_krogh_erlang":
                recomp = analytic_krogh_erlang_cylinder(
                    [w["r_krogh_m"]],
                    w["r_cap_m"],
                    w["r_krogh_m"],
                    w["c_cap_mM"],
                    w["d_m2_s"],
                    w["q0_mM_s"],
                )[0]
                self.assertLess(abs(recomp - w["expected_outer_c_mM"]), 1e-12, w["witness_id"])
            elif kind == "davenport_ph":
                recomp_ph, resid = solve_davenport_ph(
                    w["c_co2_mM"],
                    w["delta_lac_mM"],
                    hco3_bath_mM=w["hco3_bath_mM"],
                    ph_bath=w["ph_bath"],
                    beta_nb_mM_per_pH=DEFAULT_BETA_NB_MM_PER_PH,
                    pk1_prime=PK1_PRIME_37C,
                )
                self.assertLess(resid, 1e-12, w["witness_id"])
                self.assertLess(abs(recomp_ph - w["expected_ph"]), 1e-12, w["witness_id"])
            elif kind == "critical_radii_1d":
                reg = regimes_by_id[w["regime_id"]]
                cr = find_critical_radii_four_thresholds(
                    bath=reg["bath"],
                    kinetics_beta0=kin_nom_b0,
                    geometry=geom_map[w["geometry"]],
                    r_min_m=10e-6,
                    r_max_m=5000e-6,
                    n_cells=48,
                    tol_rel=1e-4,
                )
                pairs = (
                    ("expected_r_o2_um", None if cr["r_o2_m"] is None else cr["r_o2_m"] * 1e6),
                    ("expected_r_lac_um", None if cr["r_lac_m"] is None else cr["r_lac_m"] * 1e6),
                    ("expected_r_ph_beta05_um", None if cr["r_ph_beta05_m"] is None else cr["r_ph_beta05_m"] * 1e6),
                    ("expected_r_ph_beta0_um", None if cr["r_ph_beta0_m"] is None else cr["r_ph_beta0_m"] * 1e6),
                )
                for exp_key, recomp_val in pairs:
                    exp_val = w[exp_key]
                    if exp_val is None:
                        self.assertIsNone(recomp_val, f"{w['witness_id']}.{exp_key}")
                    else:
                        self.assertIsNotNone(recomp_val, f"{w['witness_id']}.{exp_key}")
                        rel_err = abs(recomp_val - exp_val) / max(abs(exp_val), 1e-12)
                        self.assertLess(rel_err, 1e-9, f"{w['witness_id']}.{exp_key}: rel_err={rel_err}")
            else:
                self.fail(f"Unexpected witness kind {kind!r}")
            checked += 1
        self.assertEqual(checked, 16)

    def test_3d_prolate_and_oblate_critical_radii_strictly_bracketed_by_pure_stdlib_1d_limits(self) -> None:
        summary = self._summary()
        s31a = summary["study_3_1a_morphometry"]
        regimes_by_id = {reg["regime_id"]: reg for reg in _build_regime_catalog()}
        kin_nom_b0 = kinetics_with_beta_buf(METABOLIC_DEMAND_PRESETS["nominal"], 0.0)

        # Prolate bracketing: R_cyl <= b_crit(lambda) <= R_sph (monotone decreasing in lambda)
        for rid in ("mouse_aguilera_21pct_5mbar", "human_jauniaux_17p9mmHg_5p5mM"):
            bath = regimes_by_id[rid]["bath"]
            cr_cyl = find_critical_radii_four_thresholds(
                bath=bath, kinetics_beta0=kin_nom_b0, geometry=1, r_min_m=10e-6, r_max_m=5000e-6, n_cells=48, tol_rel=1e-4
            )
            cr_sph = find_critical_radii_four_thresholds(
                bath=bath, kinetics_beta0=kin_nom_b0, geometry=2, r_min_m=10e-6, r_max_m=5000e-6, n_cells=48, tol_rel=1e-4
            )
            rows = sorted(s31a["prolate_ellipsoids"][rid], key=lambda r: float(r["aspect_ratio_lambda"]))
            self.assertEqual([r["aspect_ratio_lambda"] for r in rows], [1.0, 1.5, 2.0, 3.0, 4.0])
            for thresh, r_cyl, r_sph in (
                ("o2", cr_cyl["r_o2_m"] * 1e6, cr_sph["r_o2_m"] * 1e6),
                ("ph_beta05", cr_cyl["r_ph_beta05_m"] * 1e6, cr_sph["r_ph_beta05_m"] * 1e6),
            ):
                b_vals = [float(r["b_crit_um"][thresh]) for r in rows]
                eq_vals = [float(r["equal_volume_sphere_r_um"][thresh]) for r in rows]
                for b_val in b_vals:
                    self.assertGreaterEqual(b_val, 0.98 * r_cyl, f"{rid} {thresh}: {b_val} < 0.98*{r_cyl}")
                    self.assertLessEqual(b_val, 1.02 * r_sph, f"{rid} {thresh}: {b_val} > 1.02*{r_sph}")
                for earlier, later in zip(b_vals, b_vals[1:]):
                    self.assertLess(later, earlier, f"{rid} {thresh} prolate b_crit not strictly decreasing")
                for earlier, later in zip(eq_vals, eq_vals[1:]):
                    self.assertGreater(later, earlier, f"{rid} {thresh} equal-volume R_eq not strictly increasing")

        # Oblate bracketing (human bilaminar disc): R_slab <= c_crit(lambda_obl) <= R_sph
        h_bath = regimes_by_id["human_jauniaux_17p9mmHg_5p5mM"]["bath"]
        cr_slab = find_critical_radii_four_thresholds(
            bath=h_bath, kinetics_beta0=kin_nom_b0, geometry=0, r_min_m=10e-6, r_max_m=5000e-6, n_cells=48, tol_rel=1e-4
        )
        cr_hsph = find_critical_radii_four_thresholds(
            bath=h_bath, kinetics_beta0=kin_nom_b0, geometry=2, r_min_m=10e-6, r_max_m=5000e-6, n_cells=48, tol_rel=1e-4
        )
        obl_rows = sorted(s31a["oblate_bilaminar_discs_human"], key=lambda r: float(r["aspect_ratio_lambda_obl"]))
        self.assertEqual([r["aspect_ratio_lambda_obl"] for r in obl_rows], [1.0, 2.0, 4.0])
        for thresh, r_slab, r_sph in (
            ("o2", cr_slab["r_o2_m"] * 1e6, cr_hsph["r_o2_m"] * 1e6),
            ("ph_beta05", cr_slab["r_ph_beta05_m"] * 1e6, cr_hsph["r_ph_beta05_m"] * 1e6),
        ):
            c_vals = [float(r["c_crit_um"][thresh]) for r in obl_rows]
            for c_val in c_vals:
                self.assertGreaterEqual(c_val, 0.98 * r_slab)
                self.assertLessEqual(c_val, 1.02 * r_sph)
            for earlier, later in zip(c_vals, c_vals[1:]):
                self.assertLess(later, earlier)

        # Concave C-embryo penalty, elongated grid refinement (< 1%), and cavitated blastocyst relief ordering
        curved = s31a["curved_c_embryo"]
        for rid in ("mouse_aguilera_21pct_5mbar", "human_jauniaux_17p9mmHg_5p5mM"):
            self.assertLess(curved[rid]["ratio_vs_prolate_lam4"]["o2"], 1.0)
            self.assertLess(curved[rid]["ratio_vs_prolate_lam4"]["ph_beta05"], 1.0)
        ref_chk = s31a["elongated_grid_refinement_checks"]
        self.assertLess(ref_chk["prolate_lam3_mouse"]["rel_diff_o2"], 0.01)
        self.assertLess(ref_chk["curved_c_mouse"]["rel_diff_o2"], 0.01)

        blast = s31a["cavitated_blastocyst_bondarenko"]
        self.assertEqual(blast["species"], "Mus musculus")
        stress = blast["scaled_critical_radius_stress_test"]
        self.assertGreater(stress["mode_a_fluid_cavity"]["b_crit_um"]["o2"], stress["mode_b_impermeable_cavity"]["b_crit_um"]["o2"])
        self.assertGreater(stress["mode_b_impermeable_cavity"]["b_crit_um"]["o2"], stress["solid_lam1p5"]["b_crit_um"]["o2"])
        self.assertLess(blast["mode_b_n_minor_sensitivity_o2_rel_diff"], 0.01)

    def test_study_3_1b_hyperoxia_crossover_and_3_1c_heterogeneity_occlusion_invariants(self) -> None:
        summary = self._summary()

        # Study 3.1B: preprint & counterfactual separation + R_O2-vs-R_pH crossover invariants
        s31b = {r["regime_id"]: r for r in summary["study_3_1b_pressure_hyperoxia"]["regimes"]}
        self.assertEqual(s31b["mouse_aguilera_21pct_5mbar"]["source_tier"], "peer_reviewed_animal")
        for rid in (
            "mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2",
            "mouse_counterfactual_hyperbaric_21pct_6p5psi_scaled_co2",
        ):
            self.assertEqual(s31b[rid]["source_tier"], "counterfactual_sensitivity")
        for rid in (
            "mouse_lokshtanov_preprint_40pct_22mM_5mbar",
            "mouse_lokshtanov_preprint_80pct_33mM_5mbar",
            "mouse_lokshtanov_preprint_95pct_44mM_5mbar",
        ):
            self.assertEqual(s31b[rid]["source_tier"], "unreviewed_preprint")

        expected_xover = {
            "mouse_aguilera_21pct_5mbar": False,
            "mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2": True,
            "mouse_counterfactual_hyperbaric_21pct_6p5psi_scaled_co2": False,
            "mouse_lokshtanov_preprint_40pct_22mM_5mbar": False,
            "mouse_lokshtanov_preprint_80pct_33mM_5mbar": True,
            "mouse_lokshtanov_preprint_95pct_44mM_5mbar": True,
        }
        for rid, exp_flag in expected_xover.items():
            for geom_key, gdata in s31b[rid]["geometries"].items():
                self.assertEqual(
                    gdata["hyperoxia_acidosis_crossover_beta05"],
                    exp_flag,
                    f"Unexpected crossover flag for {rid}/{geom_key}",
                )
        # Acidotic-yet-normoxic volume emerges at b=600um under fixed-5% 6.5 psi and 80%/95% hyperoxia
        for rid in (
            "mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2",
            "mouse_lokshtanov_preprint_80pct_33mM_5mbar",
            "mouse_lokshtanov_preprint_95pct_44mM_5mbar",
        ):
            v_frac = s31b[rid]["geometries"]["curved_c_embryo"]["fixed_radius_volumes"]["b_600um"][
                "acidotic_yet_normoxic_volume_fraction_beta05"
            ]
            self.assertGreater(v_frac, 0.25, f"{rid} curved_c b=600um acidotic-yet-normoxic too small: {v_frac}")

        # Study 3.1C: core/shell volume-matched OCR ordering + hemisphere symmetry + occlusion x Biot monotonicity
        s31c = summary["study_3_1c_heterogeneity_occlusion"]
        for rid in ("mouse_aguilera_21pct_5mbar", "human_jauniaux_17p9mmHg_5p5mM"):
            het = s31c["core_vs_shell_heterogeneity"][rid]
            for prof in ("core_hot", "uniform", "shell_hot"):
                self.assertLess(abs(het[prof]["discrete_mean_ocr_factor"] - 1.0), 0.01)
            for thresh in ("o2", "ph_beta05"):
                self.assertLess(het["core_hot"]["r_crit_um"][thresh], het["uniform"]["r_crit_um"][thresh])
                self.assertLess(het["uniform"]["r_crit_um"][thresh], het["shell_hot"]["r_crit_um"][thresh])

            occ_block = s31c["bottom_cap_occlusion_and_biot"][rid]
            hemi = occ_block["flat_floor_hemisphere_symmetry_check"]
            self.assertLess(abs(hemi["ratio_vs_full_sphere_o2"] - 1.0), 0.005)
            self.assertLess(abs(hemi["ratio_vs_full_sphere_ph_beta05"] - 1.0), 0.005)

            grid = {(int(r["occlusion_pct"]), r["biot_label"]): r["r_crit_um"] for r in occ_block["matrix"]}
            for bi in ("inf_dirichlet", "Bi_10", "Bi_2"):
                for thresh in ("o2", "ph_beta05"):
                    self.assertLess(grid[(50, bi)][thresh], grid[(25, bi)][thresh])
                    self.assertLess(grid[(25, bi)][thresh], grid[(0, bi)][thresh])
            for occ in (0, 25, 50):
                for thresh in ("o2", "ph_beta05"):
                    self.assertLess(grid[(occ, "Bi_2")][thresh], grid[(occ, "Bi_10")][thresh])
                    self.assertLess(grid[(occ, "Bi_10")][thresh], grid[(occ, "inf_dirichlet")][thresh])

    def test_study_3_1d_krogh_species_separation_and_geometric_hypoxia_ordering(self) -> None:
        summary = self._summary()
        tracks = summary["study_3_1d_krogh_arrays"]["tracks"]
        self.assertEqual(set(tracks), {"human_capillary_track", "mouse_capillary_track"})

        # Strict species separation on capillary bath conditions
        h_bath = tracks["human_capillary_track"]["bath"]
        m_bath = tracks["mouse_capillary_track"]["bath"]
        self.assertEqual(tracks["human_capillary_track"]["species"], "Homo sapiens")
        self.assertEqual(tracks["mouse_capillary_track"]["species"], "Mus musculus")
        self.assertAlmostEqual(h_bath["c_glc_mM"], 5.5, places=12)
        self.assertAlmostEqual(h_bath["pco2_mmHg"], 38.0, places=12)
        self.assertAlmostEqual(h_bath["c_lac_mM"], 1.0, places=12)
        self.assertAlmostEqual(h_bath["po2_mmHg"], 30.0, places=12)
        self.assertAlmostEqual(m_bath["c_glc_mM"], 22.2, places=12)
        self.assertAlmostEqual(m_bath["c_lac_mM"], 0.0, places=12)
        self.assertAlmostEqual(m_bath["po2_mmHg"], 50.0, places=12)
        self.assertLess(abs(m_bath["pco2_mmHg"] - 35.834), 0.05)

        for track_key, tdata in tracks.items():
            for rk_str in ("40", "60", "80"):
                rk_um = float(rk_str)
                row = tdata["by_r_krogh_um"][rk_str]
                self.assertAlmostEqual(row["capillary_volume_fraction"], (5.0 / rk_um) ** 2, places=12)
                seq = [
                    row["baseline_1d_circular"]["min_o2_mM"],
                    row["hexagonal_lattice"]["min_o2_mM"],
                    row["square_lattice"]["min_o2_mM"],
                    row["eccentric_arrays"]["eps_0.20"]["min_o2_mM"],
                    row["eccentric_arrays"]["eps_0.40"]["min_o2_mM"],
                    row["eccentric_arrays"]["eps_0.55"]["min_o2_mM"],
                ]
                for left, right in zip(seq, seq[1:]):
                    self.assertGreaterEqual(
                        left + 1e-12,
                        right,
                        f"{track_key} RK={rk_str}: geometric min_O2 ordering violated ({seq})",
                    )

            # 3D helical axial-depletion penalty vs. straight square lattice at matched R_K = 60 um
            sq60 = tdata["by_r_krogh_um"]["60"]["square_lattice"]["min_o2_mM"]
            hel = tdata["helical_3d_rk60"]
            self.assertLess(hel["primary"]["min_o2_mM"], sq60)
            if track_key == "human_capillary_track":
                self.assertIsNotNone(hel["refined_check"])
                rel_diff = abs(hel["refined_check"]["min_o2_mM"] - hel["primary"]["min_o2_mM"]) / max(
                    hel["refined_check"]["min_o2_mM"], 1e-12
                )
                self.assertLess(rel_diff, 0.01, f"Human helical 64->96 drift too large: {rel_diff}")
                self.assertGreater(hel["refined_check"]["hypoxic_volume_fraction"], 0.0)

    def test_cli_avascular_diffusion_benchmark_clean_checkout_replay_and_strict_verify(self) -> None:
        summary = self._summary()
        ref_1d = summary["stage0_parity"]["stage0d_critical_radii_sphere"]["ref_1d_um"]

        with tempfile.TemporaryDirectory() as tmp:
            bundle_dir = Path(tmp) / "avasc_bundle"
            ver_receipt = Path(tmp) / "ver_receipt.json"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_bench = cli_main(["avascular-diffusion-benchmark", "--root", str(ROOT), "--out", str(bundle_dir)])
                self.assertEqual(rc_bench, 0)
                rc_ver = cli_main([
                    "verify-bundle",
                    "--bundle",
                    str(bundle_dir),
                    "--strict",
                    "--receipt-out",
                    str(ver_receipt),
                ])
                self.assertEqual(rc_ver, 0)

            ver_bytes = ver_receipt.read_bytes()
            self.assertLess(len(ver_bytes), 6_000)
            self.assertNotIn(b"_decoded", ver_bytes)
            ver_obj = json.loads(ver_bytes.decode("utf-8"))
            self.assertTrue(ver_obj["verification"]["bytes_verified"])
            self.assertEqual(ver_obj["verification"]["errors"], [])

            report = json.loads((bundle_dir / "avascular_diffusion_report.json").read_text(encoding="utf-8"))
            nom_row = report["critical_radii_by_regime"]["mouse_aguilera_21pct_5mbar"]["nominal"]
            # Module 2A CLI runs n_cells=24, tol_rel=1e-3 vs Wave G n_cells=48, tol_rel=1e-4 (< 0.25% grid delta)
            self.assertLess(abs(nom_row["r_crit_o2_um"] - ref_1d["r_o2_um"]) / ref_1d["r_o2_um"], 0.0025)
            self.assertLess(abs(nom_row["r_crit_lac_10mM_um"] - ref_1d["r_lac_um"]) / ref_1d["r_lac_um"], 0.0025)
            self.assertLess(
                abs(nom_row["r_crit_ph_7p15_beta05_um"] - ref_1d["r_ph_beta05_um"]) / ref_1d["r_ph_beta05_um"],
                0.0025,
            )
            self.assertLess(
                abs(nom_row["r_crit_ph_7p15_beta0_um"] - ref_1d["r_ph_beta0_um"]) / ref_1d["r_ph_beta0_um"],
                0.0025,
            )

    def test_wave_g_dossier_accuracy_and_whitespace_hygiene(self) -> None:
        self.assertTrue(DOSSIER_PATH.is_file(), f"Missing Wave G dossier: {DOSSIER_PATH}")
        raw_text = DOSSIER_PATH.read_text(encoding="utf-8")
        lines = raw_text.splitlines()
        trailing = [idx + 1 for idx, line in enumerate(lines) if line != line.rstrip(" \t")]
        self.assertEqual(trailing, [], f"Trailing whitespace in {DOSSIER_PATH} on lines: {trailing}")
        _assert_no_wave_g_host_or_colab_leaks(self, raw_text, label="wave_g_dossier")
        for required_token in (
            "D_dim",
            "3.31e-15",
            "1,105",
            "86,549 B",
            "0.55 CU",
            "5.00 CU",
            "Lokshtanov",
            "unreviewed_preprint",
            "6.5 psi",
            "counterfactual_sensitivity",
            "biological_gates_advanced: 0",
            "cross_species_pooling: false",
            "Aguilera-Castrejon",
            "Bondarenko",
            "Jauniaux",
            "O'Rahilly",
            "JAX",
            "hobby and learning",
            "agent-run",
            # Exact rounded summary checks & explicit numerical disclosures
            "65.2%–75.9%",
            "401.1 / 381.1",
            "401.1 / 559.4",
            "533.0 / 461.6",
            "R_ref = 300 um",
            "1.31e-4",
            "3.01e-5",
            "4.66e-5",
        ):
            self.assertIn(required_token, raw_text, f"Wave G dossier missing required token {required_token!r}")
        for stale_token in ("401.2 / 381.1", "401.2 / 559.4", "533.1 / 461.6", "`CS9` `>75%`"):
            self.assertNotIn(stale_token, raw_text, f"Wave G dossier retains inaccurate rounded value {stale_token!r}")


if __name__ == "__main__":
    unittest.main()
