"""Pure-stdlib verification and parity regression suite for Wave I Study 3.3 (3D Cannula CFD).

100% Python standard library (zero third-party imports). Auto-discovered by both
``unittest discover`` and ``scripts/fast_tests.py``.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.host_path_helpers import assert_no_host_path_leak
from wombmodels.artifacts import InputError, json_bytes
from wombmodels.engineering import ap_oxygenator_hydraulics as ap

ROOT = Path(__file__).resolve().parents[2]
HELPER_PATH = ROOT / "scripts" / "colab" / "generate_wave_i_cfd_parity_reference.py"
STUDY_33_PATH = ROOT / "scripts" / "colab" / "study_3_3_3d_cannula_cfd.py"
WAVE_I_CFD_DIR = ROOT / "config" / "colab_studies" / "wave_i_2027_01_02"
SUMMARY_PATH = WAVE_I_CFD_DIR / "study_3_3_3d_cannula_cfd_summary.json"
RECEIPT_PATH = WAVE_I_CFD_DIR / "receipt.json"
DOSSIER_PATH = ROOT / "docs" / "COLAB_3D_CANNULA_CFD_VALIDATION_2027-01-02.md"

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
        raise FileNotFoundError(f"Wave I CFD parity helper missing: {HELPER_PATH}")
    spec = importlib.util.spec_from_file_location("wave_i_cfd_parity_helper", HELPER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not create module spec for {HELPER_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _assert_no_wave_i_cfd_host_or_colab_leaks(
    test_case: unittest.TestCase,
    text: str,
    *,
    label: str,
) -> None:
    """Enforce both host-path byte scanning (real bytes + *paths) and Colab VM/path regexes."""
    mod = _load_helper_module()
    assert_no_host_path_leak(
        test_case,
        text.encode("utf-8"),
        ROOT,
        Path.home(),
        HELPER_PATH,
        STUDY_33_PATH,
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


class WaveICfdParityHelperUnitTests(unittest.TestCase):
    """Pure-stdlib unit tests for scripts/colab/generate_wave_i_cfd_parity_reference.py."""

    def test_build_wave_i_cfd_parity_reference_covers_stage0a_0b_0c_0d_and_study_3_4a_witnesses(self) -> None:
        mod = _load_helper_module()
        ref = mod.build_wave_i_cfd_parity_reference(ROOT)

        self.assertEqual(ref["schema_version"], 1)
        self.assertEqual(ref["wave_id"], mod.WAVE_I_CFD_ID)
        self.assertEqual(ref["guardrails"], mod.WAVE_I_CFD_GUARDRAILS)

        # Stage 0A straight pipes vs Module 3A segment_hydraulics
        s0a = ref["stage0a_poiseuille_pipes"]
        self.assertEqual(
            set(s0a),
            {"stage0a_benchmark_pipe", "periviable_24wk_va_iso", "periviable_24wk_vaa_iso", "term_28wk_va_ref"},
        )
        # Periviable 24wk VA entrance length exceeds 60% of 35 mm cannula
        self.assertGreater(s0a["periviable_24wk_va_iso"]["entrance_fraction_of_length"], 0.60)
        self.assertAlmostEqual(
            s0a["periviable_24wk_vaa_iso"]["wall_shear_Pa"] / s0a["periviable_24wk_va_iso"]["wall_shear_Pa"],
            0.5,
            places=12,
        )

        # Stage 0B Carreau-Yasuda 1D radial pipe ODE
        s0b = ref["stage0b_carreau_yasuda_1d"]
        self.assertEqual(set(s0b), {"low_shear_transition_pipe", "header_scale_pipe", "cannula_high_shear_pipe"})
        # Shear-thinning apparent viscosity strictly increases as wall shear rate falls
        self.assertGreater(
            s0b["header_scale_pipe"]["apparent_over_mu_inf"],
            s0b["low_shear_transition_pipe"]["apparent_over_mu_inf"],
        )
        self.assertGreater(
            s0b["low_shear_transition_pipe"]["apparent_over_mu_inf"],
            s0b["cannula_high_shear_pipe"]["apparent_over_mu_inf"],
        )
        # High-shear cannula approaches Newtonian plateau (< 3% above mu_inf), blunted ratio approaches 2.0
        self.assertLess(s0b["cannula_high_shear_pipe"]["apparent_over_mu_inf"], 1.03)
        self.assertLess(s0b["header_scale_pipe"]["center_to_mean_velocity_ratio"], 1.75)

        # Stage 0C gradual conical taper lubrication + exact 0.50x VA->VAA halving
        s0c = ref["stage0c_conical_taper_and_vaa"]
        self.assertLessEqual(s0c["gradual_taper_va"]["half_angle_deg"], 3.0)
        self.assertAlmostEqual(s0c["exact_taper_vaa_over_va_ratio"], 0.5, places=14)
        self.assertAlmostEqual(s0c["module_3a_vaa_over_va_viscous_ratio"], 0.5, places=14)

        # Stage 0D exact Poiseuille flux-weighted 3-law HI & ASTM NIH (Jensen: lag <= eul <= 1d wall)
        s0d = ref["stage0d_analytic_hemolysis"]
        for key in ("periviable_24wk_vaa_iso", "periviable_24wk_va_iso", "stage0d_benchmark_pipe"):
            self.assertIn(key, s0d)
            for lid in ("giersiepen_1990", "heuser_opitz_1980", "zhang_2011"):
                lrow = s0d[key]["laws"][lid]
                self.assertTrue(lrow["jensen_inequality_lag_le_eul"])
                self.assertLess(lrow["hi_3d_lagrangian"], lrow["hi_3d_eulerian"])
                self.assertLess(lrow["hi_3d_eulerian"], lrow["hi_1d_wall"])

        # Study 3.4A Pareto boundary witnesses (3 24wk_VAA + 3 28wk_VA)
        w34 = ref["study_3_4a_boundary_witnesses"]
        self.assertEqual(len(w34), 6)
        self.assertEqual({w["cohort"] for w in w34}, {"24wk_VAA", "28wk_VA"})

        _assert_no_wave_i_cfd_host_or_colab_leaks(
            self, json.dumps(ref, sort_keys=True), label="parity_reference_wave_i_cfd"
        )

    def test_carreau_yasuda_inversion_and_conical_taper_cylinder_limit_exactness(self) -> None:
        mod = _load_helper_module()
        # Exact round-trip inversion tau -> gamma_dot -> mu(gamma_dot)*gamma_dot == tau (< 1e-13)
        for tau_test in (0.0, 0.01, 0.1, 0.5, 5.0, 50.0, 200.0):
            gd = mod.invert_carreau_yasuda_shear_rate(tau_test)
            tau_back = mod.carreau_yasuda_viscosity(gd) * gd
            self.assertLess(abs(tau_back - tau_test), 1e-13 * max(1.0, tau_test))
        # Conical taper D1 == D2 reduces identically to Hagen-Poiseuille segment_hydraulics
        cyl_tap = mod.conical_taper_lubrication_integral(
            d_inlet_m=1.0e-3, d_outlet_m=1.0e-3, length_m=10.0e-3, flow_mL_min=33.3
        )
        seg_hyd = ap.segment_hydraulics(
            ap.ConduitSegment(name="cyl", inner_diameter_m=1.0e-3, length_m=10.0e-3, minor_loss_k=0.0),
            33.3,
        )
        self.assertAlmostEqual(cyl_tap["dp_lubrication_mmHg"], float(seg_hyd["dp_viscous_mmHg"]), places=12)

    def test_sanitize_wave_i_cfd_payload_strips_vm_keys_rejects_paths_dict_keys_and_guardrails(self) -> None:
        mod = _load_helper_module()
        raw = {
            "wave_id": mod.WAVE_I_CFD_ID,
            "vm_id": "gpu-l4-s-usw4a3-secretvm",
            "workspace_dir": "/content/workspaces/womb-wave-i-cfd",
            "kernel_id": "abc-123",
            "nested": {"local_path": "/workspace/artificial-womb-models/foo", "ok": 2.5},
            "guardrails": dict(mod.WAVE_I_CFD_GUARDRAILS),
        }
        cleaned = mod.sanitize_wave_i_cfd_payload(raw)
        self.assertNotIn("vm_id", cleaned)
        self.assertNotIn("workspace_dir", cleaned)
        self.assertNotIn("kernel_id", cleaned)
        self.assertNotIn("local_path", cleaned["nested"])
        self.assertEqual(cleaned["nested"]["ok"], 2.5)
        _assert_no_wave_i_cfd_host_or_colab_leaks(self, json.dumps(cleaned, sort_keys=True), label="sanitized_payload")

        # Negative probes proving host-path detector is active (not a silent no-op)
        with self.assertRaises(AssertionError):
            _assert_no_wave_i_cfd_host_or_colab_leaks(self, f"leaked {ROOT}", label="negative_root_leak")
        with self.assertRaises(AssertionError):
            _assert_no_wave_i_cfd_host_or_colab_leaks(self, "leaked /Users/alice/repo", label="negative_users_leak")

        for bad_val in (
            "/content/run.log",
            "/workspace/artificial-womb-models",
            "/home/vscode/secret",
            "/Users/alice/repo",
            "C:\\Users\\owner\\repo",
            "gpu-a100-s-usc1f1-abc12345",
        ):
            with self.assertRaises(InputError):
                mod.sanitize_wave_i_cfd_payload({
                    "note": bad_val,
                    "guardrails": dict(mod.WAVE_I_CFD_GUARDRAILS),
                })

        # Forbidden path inside a dictionary key must also fail closed
        with self.assertRaises(InputError):
            mod.sanitize_wave_i_cfd_payload({
                "/content/leaked_key": 1.0,
                "guardrails": dict(mod.WAVE_I_CFD_GUARDRAILS),
            })

        # Non-finite float must fail closed
        with self.assertRaises(InputError):
            mod.sanitize_wave_i_cfd_payload({
                "val": float("nan"),
                "guardrails": dict(mod.WAVE_I_CFD_GUARDRAILS),
            })

        bad_guard = dict(mod.WAVE_I_CFD_GUARDRAILS)
        bad_guard["biological_gates_advanced"] = 1
        with self.assertRaises(InputError):
            mod.sanitize_wave_i_cfd_payload({"guardrails": bad_guard})

    def test_build_and_verify_wave_i_cfd_receipt_detects_tamper_identity_missing_keys_timestamps_and_traversal(
        self,
    ) -> None:
        mod = _load_helper_module()
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            for rel in mod.CORE_PINNED_INPUT_PATHS:
                p = troot / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"# pinned {rel}\n", encoding="utf-8")
            for rel in mod.DEFAULT_WAVE_I_CFD_TRACKED_PATHS:
                p = troot / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                if rel.endswith(".json"):
                    p.write_bytes(json_bytes({"ok": True, "guardrails": mod.WAVE_I_CFD_GUARDRAILS}))
                else:
                    p.write_text(f"# tracked {rel}\n", encoding="utf-8")

            receipt = mod.build_wave_i_cfd_receipt(troot)
            receipt_path = troot / "config" / "colab_studies" / "wave_i_2027_01_02" / "receipt.json"
            receipt_path.parent.mkdir(parents=True, exist_ok=True)
            receipt_raw = json_bytes(receipt)
            receipt_path.write_bytes(receipt_raw)
            self.assertNotIn(b"timestamp", receipt_raw.lower())
            self.assertNotIn(b"created_at", receipt_raw.lower())
            self.assertNotIn(b"generated_at", receipt_raw.lower())
            _assert_no_wave_i_cfd_host_or_colab_leaks(self, receipt_raw.decode("utf-8"), label="wave_i_cfd_receipt")

            ver = mod.verify_wave_i_cfd_receipt(troot, receipt_path)
            self.assertTrue(ver["all_files_match"])
            self.assertEqual(ver["tracked_files_verified"], len(mod.DEFAULT_WAVE_I_CFD_TRACKED_PATHS))
            self.assertEqual(ver["core_inputs_verified"], len(mod.CORE_PINNED_INPUT_PATHS))

            # 1-byte tamper must fail closed
            t0 = troot / mod.DEFAULT_WAVE_I_CFD_TRACKED_PATHS[0]
            orig_t0 = t0.read_text(encoding="utf-8")
            t0.write_text(orig_t0 + "!", encoding="utf-8")
            with self.assertRaises(InputError):
                mod.verify_wave_i_cfd_receipt(troot, receipt_path)
            t0.write_text(orig_t0, encoding="utf-8")

            # Missing required core key must fail closed
            missing_core = json.loads(receipt_raw.decode("utf-8"))
            del missing_core["pinned_core_stdlib_inputs"][mod.CORE_PINNED_INPUT_PATHS[0]]
            bad_core_path = troot / "bad_core.json"
            bad_core_path.write_bytes(json_bytes(missing_core))
            with self.assertRaises(InputError):
                mod.verify_wave_i_cfd_receipt(troot, bad_core_path)

            # Missing canonical tracked key must fail closed
            missing_tracked = json.loads(receipt_raw.decode("utf-8"))
            del missing_tracked["tracked_wave_i_cfd_files"][mod.DEFAULT_WAVE_I_CFD_TRACKED_PATHS[-1]]
            bad_tracked_path = troot / "bad_tracked.json"
            bad_tracked_path.write_bytes(json_bytes(missing_tracked))
            with self.assertRaises(InputError):
                mod.verify_wave_i_cfd_receipt(troot, bad_tracked_path)

            # Mutated receipt identity fields or timestamps must fail closed
            for field, bad_val in (
                ("schema_version", 2),
                ("schema_version", True),
                ("wave_id", "wrong-wave"),
                ("kind", "wrong_kind"),
                ("generated_at", "2027-01-02T00:00:00Z"),
                ("timestamp", "2027-01-02T00:00:00Z"),
                ("created_at", "2027-01-02T00:00:00Z"),
            ):
                bad_id = json.loads(receipt_raw.decode("utf-8"))
                bad_id[field] = bad_val
                bad_id_path = troot / f"bad_{field}_{type(bad_val).__name__}.json"
                bad_id_path.write_bytes(json_bytes(bad_id))
                with self.assertRaises(InputError, msg=f"Receipt failed to reject {field}={bad_val!r}"):
                    mod.verify_wave_i_cfd_receipt(troot, bad_id_path)

            # Path traversal must fail closed
            for evil_key in ("../outside.txt", "/etc/passwd"):
                evil = json.loads(receipt_raw.decode("utf-8"))
                evil["tracked_wave_i_cfd_files"][evil_key] = {"sha256": "0" * 64, "bytes": 0}
                evil_path = troot / "evil_receipt.json"
                evil_path.write_bytes(json_bytes(evil))
                with self.assertRaises(InputError):
                    mod.verify_wave_i_cfd_receipt(troot, evil_path)

    def test_pure_stdlib_imports_in_src_tests_and_wave_i_cfd_helper(self) -> None:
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

    def test_study_3_3_script_parses_cleanly_and_declares_required_entry_points(self) -> None:
        self.assertTrue(STUDY_33_PATH.is_file(), f"Missing {STUDY_33_PATH}")
        src = STUDY_33_PATH.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(STUDY_33_PATH))
        defined_funcs = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        for req_fn in (
            "assert_stage0_parity",
            "run_lbm_solve",
            "compute_eulerian_hemolysis_3d",
            "trace_lagrangian_hemolysis_3d",
            "run_study_3_3a_entrance_and_tapers",
            "run_study_3_3b_y_connectors",
            "run_study_3_3c_manifold_headers",
            "build_verification_witnesses",
        ):
            self.assertIn(req_fn, defined_funcs, f"Study 3.3 script missing required function {req_fn!r}")
        for req_token in ("jax_enable_x64", "STASIS_TAU_THRESHOLD_PA", "biological_gates_advanced", "cross_species_pooling"):
            self.assertIn(req_token, src, f"Study 3.3 script missing required token {req_token!r}")
        proc = subprocess.run(
            [sys.executable, "-B", str(STUDY_33_PATH), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"--help failed: {proc.stderr}")
        self.assertIn("--parity-ref", proc.stdout)
        self.assertIn("--budget-cu", proc.stdout)
        self.assertIn("--grid-tier", proc.stdout)


@unittest.skipUnless(
    SUMMARY_PATH.is_file() and RECEIPT_PATH.is_file(),
    "Tracked Wave I Study 3.3 Colab summary/receipt not yet generated on GPU",
)
class WaveIColab3DCannulaCfdVerificationTests(unittest.TestCase):
    """Pure-stdlib verification of tracked Wave I Study 3.3 GPU outputs, witnesses & dossier."""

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

    def test_tracked_wave_i_cfd_receipt_integrity_size_guardrails_and_zero_host_paths(self) -> None:
        mod = _load_helper_module()
        ver = mod.verify_wave_i_cfd_receipt(ROOT, RECEIPT_PATH)
        self.assertTrue(ver["all_files_match"])
        self.assertEqual(ver["core_inputs_verified"], len(mod.CORE_PINNED_INPUT_PATHS))
        self.assertEqual(ver["tracked_files_verified"], len(mod.DEFAULT_WAVE_I_CFD_TRACKED_PATHS))
        self.assertLess(ver["total_tracked_json_bytes"], 250_000)

        summary_text = SUMMARY_PATH.read_text(encoding="utf-8")
        receipt_text = RECEIPT_PATH.read_text(encoding="utf-8")
        for label, text in (("wave_i_cfd_summary", summary_text), ("wave_i_cfd_receipt", receipt_text)):
            _assert_no_wave_i_cfd_host_or_colab_leaks(self, text, label=label)
        self.assertNotIn("timestamp", receipt_text.lower())
        self.assertNotIn("created_at", receipt_text.lower())
        self.assertNotIn("generated_at", receipt_text.lower())

        summary = self._summary()
        receipt = self._receipt()
        self.assertEqual(summary["wave_id"], mod.WAVE_I_CFD_ID)
        self.assertEqual(summary["guardrails"], mod.WAVE_I_CFD_GUARDRAILS)
        self.assertEqual(receipt["guardrails"], mod.WAVE_I_CFD_GUARDRAILS)
        prov = summary["compute_provenance"]
        self.assertTrue(prov["jax_enable_x64"])
        self.assertLessEqual(prov["estimated_cu"], 25.0)
        self.assertEqual(prov["budget_cu_ceiling"], 25.0)

    def test_stage0_parity_monotonicity_grid_labels_and_tolerances(self) -> None:
        summary = self._summary()
        s0 = summary["stage0_parity"]
        self.assertTrue(s0["passed"])

        # 0A: Channel O(h^2) + 3D circular pipe D in {16, 24, 32, 48}
        self.assertGreaterEqual(s0["stage0a_channel_oh2"]["empirical_order_p"], 1.90)
        pipe_rows = s0["stage0a_circular_pipe"]["rows"]
        self.assertEqual([int(r["d_lu"]) for r in pipe_rows], [16, 24, 32, 48])
        for a, b in zip(pipe_rows, pipe_rows[1:]):
            self.assertLess(b["u_l2_rel_err"], a["u_l2_rel_err"], "Stage 0A pipe u_L2 error not strictly decreasing")
        self.assertGreaterEqual(s0["stage0a_circular_pipe"]["empirical_order_16_to_48"], 1.8)
        self.assertLess(pipe_rows[-1]["dp_rel_err"], 0.005)
        self.assertLess(pipe_rows[-1]["tau_w_rel_err"], 0.005)
        self.assertLess(pipe_rows[-1]["div_u_lu_max"], 1e-10)

        # 0B: Carreau-Yasuda pipe D in {16, 24, 32}
        cy_rows = s0["stage0b_carreau_yasuda_pipe"]["rows"]
        self.assertEqual([int(r["d_lu"]) for r in cy_rows], [16, 24, 32])
        self.assertLess(cy_rows[-1]["flow_rel_err"], 0.005)
        self.assertLess(cy_rows[-1]["u_profile_l2_rel_err"], 0.005)
        self.assertLess(cy_rows[-1]["tau_w_rel_err"], 0.005)

        # 0C: Gradual conical taper (<= 3 deg) lubrication + exact 0.50x VA->VAA halving
        s0c = s0["stage0c_conical_taper_and_vaa"]
        self.assertLessEqual(s0c["half_angle_deg"], 3.0)
        self.assertLess(s0c["VA"]["rel_err_vs_lubrication"], 0.015)
        self.assertLess(s0c["VAA"]["rel_err_vs_lubrication"], 0.015)
        self.assertLess(s0c["vaa_over_va_abs_err"], 0.005)

        # 0D: Analytic Poiseuille 3-law HI & ASTM NIH (< 1e-3) + subdivision invariance (< 1e-12)
        s0d = s0["stage0d_hemolysis_and_nih"]
        self.assertLess(s0d["max_analytic_rel_err"], 1e-3)
        self.assertLess(s0d["max_subdivision_rel_err"], 1e-12)

    def test_pure_stdlib_recomputation_of_all_18_verification_witnesses(self) -> None:
        mod = _load_helper_module()
        summary = self._summary()
        witnesses = summary["verification_witnesses"]
        self.assertGreaterEqual(len(witnesses), 16)
        self.assertEqual(len(witnesses), 18)

        fetal = ap.BLOOD_PROFILES["human_fetal_hbf"]
        for w in witnesses:
            kind = w["kind"]
            if kind == "poiseuille_segment_1d":
                seg_v = ap.ConduitSegment(
                    name=w["witness_id"],
                    inner_diameter_m=w["diameter_mm"] * 1e-3,
                    length_m=w["length_mm"] * 1e-3,
                    parallel_count=int(w["parallel_count"]),
                    minor_loss_k=0.0,
                )
                seg_t = ap.ConduitSegment(
                    name=w["witness_id"],
                    inner_diameter_m=w["diameter_mm"] * 1e-3,
                    length_m=w["length_mm"] * 1e-3,
                    parallel_count=int(w["parallel_count"]),
                    minor_loss_k=1.5,
                )
                hv = ap.segment_hydraulics(seg_v, w["flow_mL_min"], viscosity_Pa_s=fetal.viscosity_Pa_s)
                ht = ap.segment_hydraulics(seg_t, w["flow_mL_min"], viscosity_Pa_s=fetal.viscosity_Pa_s)
                for exp_k, act_val in (
                    ("expected_reynolds", float(hv["reynolds"])),
                    ("expected_dp_viscous_mmHg", float(hv["dp_viscous_mmHg"])),
                    ("expected_dp_total_k1p5_mmHg", float(ht["dp_total_mmHg"])),
                    ("expected_wall_shear_Pa", float(hv["wall_shear_Pa"])),
                    ("expected_entrance_length_mm", float(hv["entrance_length_m"]) * 1e3),
                ):
                    rel = abs(act_val - float(w[exp_k])) / max(abs(float(w[exp_k])), 1e-15)
                    self.assertLess(rel, 1e-9, f"{w['witness_id']}.{exp_k}: rel={rel}")
            elif kind == "carreau_yasuda_pipe_1d":
                recomp = mod.solve_carreau_yasuda_pipe_1d(
                    diameter_m=w["diameter_m"], length_m=w["length_m"], flow_mL_min=w["flow_mL_min"]
                )
                for exp_k, src_k in (
                    ("expected_dp_Pa", "dp_Pa"),
                    ("expected_u_center_m_s", "u_center_m_s"),
                    ("expected_wall_shear_Pa", "wall_shear_Pa"),
                    ("expected_apparent_viscosity_Pa_s", "apparent_viscosity_Pa_s"),
                    ("expected_center_to_mean_velocity_ratio", "center_to_mean_velocity_ratio"),
                ):
                    rel = abs(float(recomp[src_k]) - float(w[exp_k])) / max(abs(float(w[exp_k])), 1e-15)
                    self.assertLess(rel, 1e-9, f"{w['witness_id']}.{exp_k}: rel={rel}")
            elif kind == "conical_taper_lubrication":
                recomp = mod.conical_taper_lubrication_integral(
                    d_inlet_m=w["d_inlet_m"], d_outlet_m=w["d_outlet_m"],
                    length_m=w["length_m"], flow_mL_min=w["flow_mL_min"],
                )
                for exp_k, src_k in (
                    ("expected_dp_lubrication_Pa", "dp_lubrication_Pa"),
                    ("expected_half_angle_deg", "half_angle_deg"),
                ):
                    rel = abs(float(recomp[src_k]) - float(w[exp_k])) / max(abs(float(w[exp_k])), 1e-15)
                    self.assertLess(rel, 1e-9, f"{w['witness_id']}.{exp_k}: rel={rel}")
            elif kind == "vaa_viscous_halving":
                recomp = ap.circuit_hydraulics_va_vs_vaa(
                    blood_flow_mL_min=w["flow_mL_min"],
                    arterial_cannula_id_mm=w["arterial_id_mm"],
                    arterial_cannula_length_mm=w["cannula_length_mm"],
                    venous_cannula_id_mm=w["venous_id_mm"],
                    venous_cannula_length_mm=w["cannula_length_mm"],
                    viscosity_Pa_s=fetal.viscosity_Pa_s,
                )
                for exp_k, act_val in (
                    ("expected_vaa_over_va_viscous_ratio", float(recomp["vaa_over_va_viscous_arterial_ratio"])),
                    ("expected_va_arterial_wall_shear_Pa", float(recomp["VA"]["arterial_wall_shear_Pa"])),
                    ("expected_vaa_arterial_wall_shear_Pa", float(recomp["VAA"]["arterial_wall_shear_Pa"])),
                ):
                    rel = abs(act_val - float(w[exp_k])) / max(abs(float(w[exp_k])), 1e-15)
                    self.assertLess(rel, 1e-9, f"{w['witness_id']}.{exp_k}: rel={rel}")
            elif kind == "analytic_poiseuille_hemolysis":
                recomp = mod.analytic_poiseuille_3d_hemolysis(
                    diameter_m=w["diameter_mm"] * 1e-3,
                    length_m=w["length_mm"] * 1e-3,
                    flow_mL_min=w["flow_mL_min"],
                    parallel_count=int(w["parallel_count"]),
                    circuit_volume_mL=w["circuit_volume_mL"],
                )["laws"][w["law_id"]]
                for exp_k, src_k in (
                    ("expected_hi_1d_wall", "hi_1d_wall"),
                    ("expected_hi_3d_lagrangian", "hi_3d_lagrangian"),
                    ("expected_hi_3d_eulerian", "hi_3d_eulerian"),
                    ("expected_nih_3d_lagrangian_g_per_100L", "nih_3d_lagrangian_g_per_100L"),
                    ("expected_nih_3d_eulerian_g_per_100L", "nih_3d_eulerian_g_per_100L"),
                ):
                    rel = abs(float(recomp[src_k]) - float(w[exp_k])) / max(abs(float(w[exp_k])), 1e-15)
                    self.assertLess(rel, 1e-9, f"{w['witness_id']}.{exp_k}: rel={rel}")
            elif kind == "study_3_4a_boundary_witness":
                seg = ap.ConduitSegment(
                    name=w["source_witness_id"],
                    inner_diameter_m=w["arterial_cannula_id_mm"] * 1e-3,
                    length_m=w["cannula_length_mm"] * 1e-3,
                    parallel_count=int(w["parallel_arteries"]),
                    minor_loss_k=1.5,
                )
                hyd = ap.segment_hydraulics(seg, w["blood_flow_mL_min"], viscosity_Pa_s=fetal.viscosity_Pa_s)
                hemo = mod.analytic_poiseuille_3d_hemolysis(
                    diameter_m=w["arterial_cannula_id_mm"] * 1e-3,
                    length_m=w["cannula_length_mm"] * 1e-3,
                    flow_mL_min=w["blood_flow_mL_min"],
                    parallel_count=int(w["parallel_arteries"]),
                    circuit_volume_mL=w["circuit_priming_volume_mL"],
                )["laws"]["zhang_2011"]
                for exp_k, act_val in (
                    ("expected_reynolds", float(hyd["reynolds"])),
                    ("expected_wall_shear_Pa", float(hyd["wall_shear_Pa"])),
                    ("expected_dp_viscous_mmHg", float(hyd["dp_viscous_mmHg"])),
                    ("expected_dp_total_mmHg", float(hyd["dp_total_mmHg"])),
                    ("expected_hi_zhang_3d_eulerian", float(hemo["hi_3d_eulerian"])),
                ):
                    rel = abs(act_val - float(w[exp_k])) / max(abs(float(w[exp_k])), 1e-15)
                    self.assertLess(rel, 1e-9, f"{w['witness_id']}.{exp_k}: rel={rel}")
            else:
                self.fail(f"Unexpected witness kind {kind!r}")

    def test_study_3_3a_3_3b_3_3c_shear_amplification_and_stasis_invariants(self) -> None:
        summary = self._summary()

        # Study 3.3A: Entrance & taper shear amplification > 1.0 vs 3D Poiseuille, VA > VAA
        s33a = summary["study_3_3a_entrance_and_tapers"]
        for key in ("periviable_24wk_vaa_taper_sweep", "periviable_24wk_va_taper_sweep"):
            rows = s33a[key]
            self.assertEqual([float(r["half_angle_deg"]) for r in rows], [0.0, 5.0, 15.0, 30.0])
            for r in rows:
                self.assertGreater(r["dp_3d_over_1d_visc"], 1.0)
                self.assertGreater(r["tau_max_over_tau_w_1d"], 1.0)
                self.assertGreater(r["hemolysis"]["zhang_2011"]["hi_3d_eul_over_3d_poiseuille_section"], 1.0)
                self.assertLess(r["mass_flux_rel_err"], 0.02)
            # Steeper taper (30 deg) produces strictly higher peak shear spike & minor-loss K than 5 deg
            t5 = next(r for r in rows if r["half_angle_deg"] == 5.0)
            t30 = next(r for r in rows if r["half_angle_deg"] == 30.0)
            self.assertGreater(t30["tau_max_over_tau_w_1d"], t5["tau_max_over_tau_w_1d"])
            self.assertGreater(t30["implied_minor_loss_k_eff"], t5["implied_minor_loss_k_eff"])

        # Study 3.3B: Y-connector 30/45/60 deg Dean vortices, apex shear spike, and net VAA advantage
        s33b = summary["study_3_3b_y_connector_bifurcation"]
        sp_rows = s33b["splitting_24wk_angle_sweep"]
        mg_rows = s33b["merging_vaa_24wk_angle_sweep"]
        self.assertEqual([float(r["half_angle_deg"]) for r in sp_rows], [30.0, 45.0, 60.0])
        self.assertEqual([float(r["half_angle_deg"]) for r in mg_rows], [30.0, 45.0, 60.0])
        for r in (*sp_rows, *mg_rows):
            self.assertGreater(r["tau_apex_over_tau_w_1d"], 1.0)
            self.assertGreater(r["dean_secondary_rms_over_ubar"], 0.01)
            self.assertGreater(r["hemolysis"]["zhang_2011"]["hi_3d_over_3d_poiseuille"], 1.0)
        # Wider bifurcation angle (60 deg vs 30 deg) drives stronger Dean secondary flow & pressure loss
        self.assertGreater(sp_rows[-1]["dean_secondary_rms_over_ubar"], sp_rows[0]["dean_secondary_rms_over_ubar"])
        self.assertGreater(sp_rows[-1]["dp_3d_over_1d_visc"], sp_rows[0]["dp_3d_over_1d_visc"])
        # Dual-artery VAA + 45 deg Y-connector still preserves hemolysis & pressure advantage over single-artery VA
        net = s33b["va_vs_vaa_with_y45_net_comparison"]
        self.assertTrue(net["vaa_preserves_dp_advantage"])
        for lid in ("giersiepen_1990", "heuser_opitz_1980", "zhang_2011"):
            self.assertTrue(net["by_law"][lid]["vaa_preserves_hemolysis_advantage"])

        # Study 3.3C: Manifold header sudden vs tapered & Newtonian vs Carreau-Yasuda non-Newtonian stasis
        s33c = summary["study_3_3c_manifold_header_thrombosis"]
        self.assertFalse(s33c["conceptual_literature_context"]["cross_species_pooling"])
        self.assertTrue(s33c["conceptual_literature_context"]["simulation_only"])
        c24 = {r["case_id"]: r for r in s33c["cases_24wk"]}
        # Carreau-Yasuda elevates apparent viscosity (> 1.2x mu_inf) & header pressure drop vs Newtonian
        for gname in ("hdr_4x_sudden_90deg", "hdr_4x_taper_45deg", "hdr_4x_taper_15deg", "hdr_2p5x_sudden_90deg", "hdr_2p5x_taper_15deg"):
            rn = c24[f"24wk_{gname}_newtonian"]
            rc = c24[f"24wk_{gname}_carreau_yasuda"]
            self.assertAlmostEqual(rn["mean_viscosity_over_mu_inf"], 1.0, places=6)
            self.assertGreater(rc["mean_viscosity_over_mu_inf"], 1.2)
            self.assertGreater(rc["low_shear_rate_fraction_gdot_lt_50s"], 0.2)
        # Sudden 90-deg 4x header has strictly higher recirculation backflow & bed maldistribution than 15-deg 2.5x compact header
        sud4 = c24["24wk_hdr_4x_sudden_90deg_carreau_yasuda"]
        tap25 = c24["24wk_hdr_2p5x_taper_15deg_carreau_yasuda"]
        self.assertGreater(sud4["recirculation_backflow_fraction"], tap25["recirculation_backflow_fraction"])
        self.assertGreater(sud4["low_shear_stasis_fraction_tau_lt_0p1Pa"], tap25["low_shear_stasis_fraction_tau_lt_0p1Pa"])

    def test_wave_i_cfd_dossier_accuracy_and_whitespace_hygiene(self) -> None:
        self.assertTrue(DOSSIER_PATH.is_file(), f"Missing Wave I CFD dossier: {DOSSIER_PATH}")
        raw_text = DOSSIER_PATH.read_text(encoding="utf-8")
        trailing = [idx + 1 for idx, line in enumerate(raw_text.splitlines()) if line != line.rstrip(" \t")]
        self.assertEqual(trailing, [], f"Trailing whitespace in {DOSSIER_PATH} on lines: {trailing}")
        _assert_no_wave_i_cfd_host_or_colab_leaks(self, raw_text, label="wave_i_cfd_dossier")
        for required_token in (
            "JAX",
            "NumPy",
            "Giersiepen",
            "Heuser & Opitz",
            "Zhang",
            "ASTM F1841",
            "Hoyos Banchon",
            "Naseh",
            "Kosaka",
            "Charest-Pekeski",
            "Schubert",
            "biological_gates_advanced: 0",
            "cross_species_pooling: false",
            "simulation_only: true",
            "hobby and learning",
            "agent-run",
        ):
            self.assertIn(required_token, raw_text, f"Wave I CFD dossier missing required token {required_token!r}")

        # Verify dossier reproduces exact tracked JSON provenance, Stage 0, and Study 3.3A/B/C metrics
        summary = self._summary()
        prov = summary["compute_provenance"]
        s0 = summary["stage0_parity"]
        s33a = summary["study_3_3a_entrance_and_tapers"]
        s33b = summary["study_3_3b_y_connector_bifurcation"]
        s33c = summary["study_3_3c_manifold_header_thrombosis"]
        va15 = next(r for r in s33a["periviable_24wk_va_taper_sweep"] if r["half_angle_deg"] == 15.0)
        vaa15 = next(r for r in s33a["periviable_24wk_vaa_taper_sweep"] if r["half_angle_deg"] == 15.0)
        net_z = s33b["va_vs_vaa_with_y45_net_comparison"]["by_law"]["zhang_2011"]["vaa_plus_y45_over_va_hi_ratio"]
        c24 = {r["case_id"]: r for r in s33c["cases_24wk"]}
        sud4 = c24["24wk_hdr_4x_sudden_90deg_carreau_yasuda"]
        tap25 = c24["24wk_hdr_2p5x_taper_15deg_carreau_yasuda"]

        total_json_bytes = SUMMARY_PATH.stat().st_size + RECEIPT_PATH.stat().st_size
        for expected_metric in (
            f"{total_json_bytes:,} B",
            f"{prov['estimated_cu']:.2f} CU",
            f"{prov['total_wall_time_s']:,.1f} s",
            f"{s0['stage0a_circular_pipe']['empirical_order_16_to_48']:.3f}",
            f"{s0['stage0c_conical_taper_and_vaa']['vaa_over_va_viscous_ratio']:.5f}",
            f"{vaa15['dp_3d_over_1d_visc']:.3f}",
            f"{va15['tau_max_over_tau_w_1d']:.3f}",
            f"{net_z:.3f}",
            f"{sud4['low_shear_stasis_fraction_tau_lt_0p1Pa'] * 100.0:.2f}%",
            f"{tap25['low_shear_stasis_fraction_tau_lt_0p1Pa'] * 100.0:.2f}%",
        ):
            self.assertIn(
                expected_metric,
                raw_text,
                f"Wave I CFD dossier out of sync with verified JSON metric {expected_metric!r}",
            )


if __name__ == "__main__":
    unittest.main()
