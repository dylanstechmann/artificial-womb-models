"""Pure-stdlib verification & replay tests for Wave F Colab GPU studies (3.4 & 3.2)."""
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

from wombmodels import bundle_verification, cli, reproduction
from wombmodels.artifacts import InputError, json_bytes, read_json
from wombmodels.engineering import (
    _t37_t38_adapter as adapter,
    ap_oxygenator_hydraulics as ap3a,
    causal_state_estimation as est3b,
    closed_loop_ap_control as cl3c,
)
from tests.host_path_helpers import assert_no_host_path_leak

ROOT = Path(__file__).resolve().parents[2]
HELPER_PATH = ROOT / "scripts" / "colab" / "generate_parity_reference.py"
STUDY_34_PATH = ROOT / "scripts" / "colab" / "study_3_4_pareto_and_control_sweep.py"
STUDY_32_PATH = ROOT / "scripts" / "colab" / "study_3_2_bayesian_nuts_identifiability.py"
WAVE_F_STUDIES_DIR = ROOT / "config" / "colab_studies" / "wave_f_2026_12_29"
WAVE_F_COUNTEREXAMPLES_DIR = ROOT / "examples" / "colab_counterexamples"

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


class WaveFColabEvidenceVerificationTests(unittest.TestCase):
    """Clean-checkout pure-stdlib verification of tracked Wave F Colab summaries & counterexamples."""

    def test_wave_f_receipt_integrity_size_budget_guardrails_and_zero_host_path_leaks(self):
        helper = _load_helper_module()
        receipt_path = WAVE_F_STUDIES_DIR / "receipt.json"
        self.assertTrue(receipt_path.is_file(), f"Missing {receipt_path}")

        verified = helper.verify_wave_f_receipt(ROOT, receipt_path)
        self.assertTrue(verified["all_files_match"])
        self.assertEqual(verified["tracked_files_verified"], 11)
        self.assertEqual(verified["core_inputs_verified"], len(helper.CORE_PINNED_INPUT_PATHS))

        tracked_jsons = sorted(
            list(WAVE_F_STUDIES_DIR.glob("*.json"))
            + list(WAVE_F_COUNTEREXAMPLES_DIR.glob("*.json"))
        )
        self.assertEqual(len(tracked_jsons), 9)
        total_bytes = sum(p.stat().st_size for p in tracked_jsons)
        self.assertLess(total_bytes, 250_000, f"Tracked Wave F JSON payload too large: {total_bytes} B")

        for path in tracked_jsons:
            raw = path.read_bytes()
            assert_no_host_path_leak(self, raw, ROOT, label=path.name)
            self.assertNotIn(b"/content/", raw, f"Colab path leaked in {path.name}")
            self.assertNotIn(b"vm_id", raw, f"Colab vm_id leaked in {path.name}")

        for fname in ("study_3_4_pareto_summary.json", "study_3_2_nuts_identifiability_summary.json", "receipt.json"):
            payload, _ = read_json(WAVE_F_STUDIES_DIR / fname)
            g = payload["guardrails"]
            self.assertEqual(g["biological_gates_advanced"], 0)
            self.assertFalse(g["clinical_setpoints"])
            self.assertFalse(g["procurement_authorized"])
            self.assertFalse(g["cross_species_pooling"])
            self.assertFalse(g["oracle_ground_truth_available_in_deployment"])
            self.assertTrue(g["simulation_only"])

    def test_study_3_4a_all_24_pareto_and_boundary_witnesses_match_pure_stdlib_within_1e_9(self):
        helper = _load_helper_module()
        s34, _ = read_json(WAVE_F_STUDIES_DIR / "study_3_4_pareto_summary.json")
        s34a = s34["study_3_4a_module_3a_pareto"]
        self.assertEqual(s34a["species_profile"], "human_fetal_hbf")
        self.assertFalse(s34a["cross_species_pooling"])
        self.assertEqual(s34a["total_designs_evaluated"], 100_000)

        witnesses = s34a["verification_witnesses"]
        self.assertEqual(len(witnesses), 24)
        compare_keys = (
            "circuit_priming_volume_mL",
            "total_delta_p_mmHg",
            "o2_transfer_mL_per_min",
            "co2_removal_mL_per_min",
            "outlet_so2_pct",
            "outlet_pco2_mmHg",
            "hemolysis_hi_zhang_single_pass",
            "hemolysis_hi_heuser_single_pass",
            "hemolysis_hi_giersiepen_single_pass",
            "predicted_nih_zhang_g_per_100L",
            "predicted_nih_giersiepen_g_per_100L",
        )
        for wit in witnesses:
            self.assertEqual(wit["profile_id"], "human_fetal_hbf")
            recomputed = helper.evaluate_module_3a_unrounded(
                design_id=wit["witness_id"],
                cohort=wit["cohort"],
                membrane_kind=wit["membrane_kind"],
                cannulation_mode=wit["cannulation_mode"],
                blood_flow_mL_min=float(wit["blood_flow_mL_min"]),
                sweep_ratio=float(wit["sweep_ratio"]),
                exchange_area_m2=float(wit["exchange_area_m2"]),
                hydraulic_diameter_um=float(wit["hydraulic_diameter_um"]),
                blood_path_length_mm=float(wit["blood_path_length_mm"]),
                membrane_thickness_um=float(wit["membrane_thickness_um"]),
                arterial_cannula_id_mm=float(wit["arterial_cannula_id_mm"]),
                venous_cannula_id_mm=float(wit["venous_cannula_id_mm"]),
                cannula_length_mm=float(wit["cannula_length_mm"]),
                n_steps=40,
            )
            for key in compare_keys:
                got = float(wit[key])
                exp = float(recomputed[key])
                err = abs(got - exp) / max(1.0, abs(exp)) if abs(exp) > 1e-12 else abs(got - exp)
                self.assertLess(
                    err,
                    1e-9,
                    f"Study 3.4A witness {wit['witness_id']}.{key} mismatch: colab={got}, stdlib={exp}, err={err}",
                )
            self.assertEqual(
                bool(wit["hemolysis_loop_saturated_giersiepen"]),
                bool(recomputed["hemolysis_loop_saturated_giersiepen"]),
            )
            self.assertEqual(
                bool(wit["stiffness_auto_refined"]),
                bool(recomputed["stiffness_auto_refined"]),
            )

        # Periviable VA-vs-VAA feasibility ordering: dual-arterial VAA >= single-arterial VA
        cohorts = s34a["cohorts"]
        for ga in ("24wk", "28wk"):
            for env_name in ("E1_relaxed", "E2_periviable_tight", "E3_ultra_tight"):
                n_vaa = cohorts[f"{ga}_VAA"]["exploratory_envelopes"][env_name]["n_joint_feasible"]
                n_va = cohorts[f"{ga}_VA"]["exploratory_envelopes"][env_name]["n_joint_feasible"]
                self.assertGreaterEqual(n_vaa, n_va, f"Expected {ga}_VAA >= {ga}_VA on {env_name}")
        self.assertGreater(
            cohorts["24wk_VAA"]["exploratory_envelopes"]["E1_relaxed"]["periviable_cannula_le_0p90mm_n_feasible"],
            0,
        )
        self.assertEqual(
            cohorts["24wk_VA"]["exploratory_envelopes"]["E1_relaxed"]["periviable_cannula_le_0p90mm_n_feasible"],
            0,
        )

    def test_study_3_2_forward_log_likelihood_crlb_and_ridge_twins_match_pure_stdlib(self):
        s32, _ = read_json(WAVE_F_STUDIES_DIR / "study_3_2_nuts_identifiability_summary.json")
        t38_cfg, _ = read_json(ROOT / "examples" / "ovine_observability_fixture.json")
        t39_cfg, _ = read_json(ROOT / "examples" / "ovine_handoff_compatibility_fixture.json")
        base_t38 = adapter.validate_t38_base_params(t38_cfg)
        base_t39, _, _, _ = adapter.t39_continuous_grid_and_schedule(t39_cfg, "staged_change")

        crn = s32["realized_crn_observations"]
        times_38 = [float(t) for t in crn["t38_times_s"]]
        times_39 = [float(t) for t in crn["t39_times_s"]]
        channels = list(crn["channels"])
        self.assertEqual(channels, list(adapter.ALL_OVINE_OBS_CHANNELS))
        sigmas = [float(est3b.OVINE_OBS_SIGMAS[ch]) for ch in channels]
        datasets = {
            "nom": crn["y_obs_nom"],
            "nom_drift": crn["y_obs_nom_drift"],
            "sev": crn["y_obs_sev"],
            "t39": crn["y_obs_t39"],
        }

        def _sim_t38_fast(theta4: list[float]) -> list[list[float]]:
            phys = list(adapter.t37_initial_state(base_t38)[:6])
            obs = [adapter.ovine_actuated_observe(phys, theta4, base_t38, adapter.ALL_OVINE_OBS_CHANNELS)]
            for k in range(len(times_38) - 1):
                phys = adapter.fast_t37_actuated_step(
                    phys, theta4, times_38[k + 1] - times_38[k], base_t38, substeps=2
                )
                obs.append(adapter.ovine_actuated_observe(phys, theta4, base_t38, adapter.ALL_OVINE_OBS_CHANNELS))
            return obs

        def _sim_t39_plateau_fast(theta4: list[float]) -> list[list[float]]:
            base_ru = float(base_t39["hemodynamics"]["umbilical_resistance_mmHg_s_per_mL"])
            extra = float(theta4[3])
            def _ru(t_s: float) -> float:
                if t_s < 15.0:
                    return base_ru
                if t_s < 35.0:
                    return 22.0 + extra
                return 22.0
            phys = list(adapter.t37_initial_state(base_t39)[:6])
            ru0 = _ru(times_39[0])
            lat0 = (theta4[0], theta4[1], theta4[2], ru0 - base_ru)
            obs = [adapter.ovine_actuated_observe(phys, lat0, base_t39, adapter.ALL_OVINE_OBS_CHANNELS, r_u_override_mmHg_s_per_mL=ru0)]
            for k in range(len(times_39) - 1):
                ru_k = _ru(times_39[k])
                lat_k = (theta4[0], theta4[1], theta4[2], ru_k - base_ru)
                phys = adapter.fast_t37_actuated_step(
                    phys, lat_k, times_39[k + 1] - times_39[k], base_t39, substeps=4
                )
                ru_n = _ru(times_39[k + 1])
                lat_n = (theta4[0], theta4[1], theta4[2], ru_n - base_ru)
                obs.append(adapter.ovine_actuated_observe(phys, lat_n, base_t39, adapter.ALL_OVINE_OBS_CHANNELS, r_u_override_mmHg_s_per_mL=ru_n))
            return obs

        def _gauss_ll(pred: list[list[float]], y_obs: list[list[float]], t_indices: list[int], ch_indices: list[int]) -> float:
            log_norm = -0.5 * (len(t_indices) * len(ch_indices)) * math.log(2.0 * math.pi)
            log_norm -= len(t_indices) * sum(math.log(sigmas[c]) for c in ch_indices)
            sq = 0.0
            for ti in t_indices:
                for ci in ch_indices:
                    r = (pred[ti][ci] - float(y_obs[ti][ci])) / sigmas[ci]
                    sq += r * r
            return log_norm - 0.5 * sq

        witnesses = s32["verification_witnesses"]
        self.assertEqual(len(witnesses), 8)
        for wit in witnesses:
            th = [float(v) for v in wit["theta"]]
            y_arr = datasets[wit["dataset"]]
            if wit["kind"] == "t38":
                pred = _sim_t38_fast(th)
                t_full = list(range(1, len(times_38)))
            else:
                pred = _sim_t39_plateau_fast(th)
                t_full = list(range(1, len(times_39)))

            # Verify final 12-channel observation parity
            max_obs_err = max(abs(pred[-1][c] - float(wit["final_obs_12ch"][c])) for c in range(12))
            self.assertLess(max_obs_err, 1e-8, f"Witness {wit['witness_id']} obs mismatch: {max_obs_err}")

            # Verify exact Gaussian log-likelihood parity
            if "log_likelihood_bulk_only" in wit:
                ll_b = _gauss_ll(pred, y_arr, t_full, list(range(8)))
                self.assertLess(
                    abs(ll_b - float(wit["log_likelihood_bulk_only"])) / max(1.0, abs(ll_b)),
                    1e-9,
                    f"Witness {wit['witness_id']} bulk_only LL mismatch",
                )
            if "log_likelihood_full_combined" in wit:
                ll_f = _gauss_ll(pred, y_arr, t_full, list(range(12)))
                self.assertLess(
                    abs(ll_f - float(wit["log_likelihood_full_combined"])) / max(1.0, abs(ll_f)),
                    1e-9,
                    f"Witness {wit['witness_id']} full_combined LL mismatch",
                )
            if "log_likelihood_full_combined_dropout" in wit:
                stride = int(wit["dropout_stride"])
                t_drop = [k for k in t_full if k % stride != 0]
                ll_d = _gauss_ll(pred, y_arr, t_drop, list(range(12)))
                self.assertLess(
                    abs(ll_d - float(wit["log_likelihood_full_combined_dropout"])) / max(1.0, abs(ll_d)),
                    1e-9,
                    f"Witness {wit['witness_id']} dropout LL mismatch",
                )
            if "log_likelihood_full_window" in wit:
                ll_w = _gauss_ll(pred, y_arr, t_full, list(range(12)))
                self.assertLess(
                    abs(ll_w - float(wit["log_likelihood_full_window"])) / max(1.0, abs(ll_w)),
                    1e-9,
                    f"Witness {wit['witness_id']} T39 full-window LL mismatch",
                )
            if "log_likelihood_post_settle_only" in wit:
                t_post = [k for k in t_full if times_39[k] >= 38.0 - 1e-12]
                ll_p = _gauss_ll(pred, y_arr, t_post, list(range(12)))
                self.assertLess(
                    abs(ll_p - float(wit["log_likelihood_post_settle_only"])) / max(1.0, abs(ll_p)),
                    1e-9,
                    f"Witness {wit['witness_id']} T39 post-settle LL mismatch",
                )

        # Verify local FIM/CRLB stored in Study 3.2 cells matches pure-stdlib compute_ovine_fim_and_crlb
        fim_nom = est3b.compute_ovine_fim_and_crlb(t38_cfg, theta_nominal=(0.25, 0.75, 0.35, 3.0), times=tuple(times_38))
        c4_params = s32["cells"]["t38_nominal_full_combined"]["parameters"]
        for pname, stdlib_crlb in fim_nom["regimes"]["full_combined"]["crlb_std"].items():
            self.assertIsNotNone(stdlib_crlb)
            rel_err = abs(float(c4_params[pname]["local_crlb_sd"]) - float(stdlib_crlb)) / float(stdlib_crlb)
            self.assertLess(rel_err, 1e-9, f"CRLB mismatch on {pname}")

        # Verify MCMC convergence and scientific findings across all 10 cells
        self.assertEqual(len(s32["cells"]), 10)
        for cname, cdata in s32["cells"].items():
            self.assertEqual(cdata["divergences"], 0, f"Unexpected NUTS divergences in {cname}")
            for pname, pstats in cdata["parameters"].items():
                self.assertLess(float(pstats["r_hat"]), 1.05, f"High R-hat on {cname}.{pname}")

        kc = s32["key_comparisons"]
        rt = kc["bulk_only_ridge_twins"]
        self.assertLess(float(rt["abs_bulk_only_log_likelihood_diff"]), 1.5)
        self.assertGreater(float(rt["abs_full_combined_log_likelihood_diff"]), 1000.0)
        self.assertGreater(float(rt["abs_min_cerebral_do2_diff_mL_per_s"]), 0.01)
        self.assertGreater(float(rt["abs_mean_effective_exchange_diff_mL_per_s"]), 0.20)
        self.assertTrue(kc["clean_full_delta_r_u_true_in_90pct_ci"])
        self.assertFalse(kc["flow_drift_delta_r_u_true_in_90pct_ci"])
        self.assertGreater(abs(float(kc["flow_drift_delta_r_u_shift_mmHg_s_per_mL"])), 0.5)
        self.assertLess(float(kc["t39_post_settle_only_overshoot_contraction"]), 0.25)
        self.assertGreater(float(kc["t39_full_window_overshoot_contraction"]), 0.90)

    def test_all_6_counterexamples_pass_strict_schema_and_deterministic_replay(self):
        t38_cfg, _ = read_json(ROOT / "examples" / "ovine_observability_fixture.json")
        t39_cfg, _ = read_json(ROOT / "examples" / "ovine_handoff_compatibility_fixture.json")

        ce_files = sorted(WAVE_F_COUNTEREXAMPLES_DIR.glob("*.json"))
        self.assertEqual(len(ce_files), 6)

        replays: dict[str, dict] = {}
        for path in ce_files:
            payload, _ = read_json(path)
            validated = cl3c.validate_scenario_config(payload)
            self.assertEqual(validated["schema_version"], 1)
            rep = cl3c.run_opt_in_scenario_replay(t38_cfg, t39_cfg, payload)
            self.assertFalse(rep["oracle_ground_truth_available_in_deployment"])
            self.assertIn("failover_guarded_supervisory_full_combined", rep["policies"])
            replays[path.name] = rep

        # 01: Cerebral-steal wall — full supervisory beats open-loop, bulk-only & reactive PI without false failover
        p01 = replays["01_high_shunt_fouling_cerebral_steal_wall.json"]["policies"]
        self.assertFalse(p01["failover_guarded_supervisory_full_combined"]["failover_tripped"])
        self.assertLess(
            p01["observer_coupled_supervisory_full_combined"]["composite_closed_loop_cost"],
            p01["observer_coupled_supervisory_bulk_only"]["composite_closed_loop_cost"],
        )
        self.assertLess(
            p01["observer_coupled_supervisory_full_combined"]["composite_closed_loop_cost"],
            p01["open_loop_baseline"]["composite_closed_loop_cost"],
        )
        self.assertGreater(p01["reactive_bulk_pi"]["composite_closed_loop_cost"], 500.0)

        # 02: Stealth flow bias — severe reactive-PI windup bounded by post-onset failover
        p02 = replays["02_stealth_flow_bias_reactive_pi_collapse.json"]["policies"]
        self.assertGreater(p02["reactive_bulk_pi"]["composite_closed_loop_cost"], 1000.0)
        self.assertTrue(p02["failover_guarded_supervisory_full_combined"]["failover_tripped"])
        self.assertLess(
            p02["failover_guarded_supervisory_full_combined"]["composite_closed_loop_cost"],
            p02["observer_coupled_supervisory_full_combined"]["composite_closed_loop_cost"],
        )
        self.assertLess(p02["failover_guarded_supervisory_full_combined"]["composite_closed_loop_cost"], 25.0)

        # 03: High-rho AR(1) k=3 failover stress — post-onset detection bounds cost vs reactive PI
        cfg03, _ = read_json(WAVE_F_COUNTEREXAMPLES_DIR / "03_high_rho_ar1_failover_stress.json")
        self.assertGreaterEqual(float(cfg03["ar1_rho"]), 0.90)
        self.assertEqual(int(cfg03["confirm_samples"]), 3)
        p03 = replays["03_high_rho_ar1_failover_stress.json"]["policies"]
        self.assertTrue(p03["failover_guarded_supervisory_full_combined"]["failover_tripped"])
        self.assertGreaterEqual(
            float(p03["failover_guarded_supervisory_full_combined"]["detection_time_s"]),
            float(cfg03["bias_onset_s"]),
        )
        self.assertLess(p03["failover_guarded_supervisory_full_combined"]["composite_closed_loop_cost"], 25.0)
        self.assertGreater(p03["reactive_bulk_pi"]["composite_closed_loop_cost"], 1000.0)

        # 04: T39 overshoot_settle + sensor bias — post-onset detection bounds cost vs reactive PI
        cfg04, _ = read_json(WAVE_F_COUNTEREXAMPLES_DIR / "04_t39_overshoot_with_sensor_bias.json")
        self.assertEqual(cfg04["handoff_world"], "overshoot_settle")
        p04 = replays["04_t39_overshoot_with_sensor_bias.json"]["policies"]
        self.assertTrue(p04["failover_guarded_supervisory_full_combined"]["failover_tripped"])
        self.assertGreaterEqual(
            float(p04["failover_guarded_supervisory_full_combined"]["detection_time_s"]),
            float(cfg04["bias_onset_s"]),
        )
        self.assertLess(p04["failover_guarded_supervisory_full_combined"]["composite_closed_loop_cost"], 25.0)
        self.assertGreater(p04["reactive_bulk_pi"]["composite_closed_loop_cost"], 1000.0)

        # 05 vs 06: Bulk-indistinguishable NUTS ridge twins diverge sharply in cerebral DO2 and closed-loop cost
        p05 = replays["05_bulk_only_shunt_fouling_ridge_twin_a.json"]["policies"]
        p06 = replays["06_bulk_only_shunt_fouling_ridge_twin_b.json"]["policies"]
        cdo2_a = float(p05["open_loop_baseline"]["min_cerebral_do2_mL_per_s"])
        cdo2_b = float(p06["open_loop_baseline"]["min_cerebral_do2_mL_per_s"])
        self.assertGreater(cdo2_b / cdo2_a, 3.0)
        self.assertGreater(
            abs(
                float(p05["observer_coupled_supervisory_full_combined"]["composite_closed_loop_cost"])
                - float(p06["observer_coupled_supervisory_full_combined"]["composite_closed_loop_cost"])
            ),
            2.0,
        )

    def test_cli_scenario_config_replay_strict_verify_and_rerun_preplan_rejection(self):
        ce02 = WAVE_F_COUNTEREXAMPLES_DIR / "02_stealth_flow_bias_reactive_pi_collapse.json"
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "ce02_bundle"
            rc = cli.main([
                "closed-loop-ap-control-benchmark",
                "--root",
                str(ROOT),
                "--scenario-config",
                str(ce02),
                "--out",
                str(out_dir),
            ])
            self.assertEqual(rc, 0)

            ver = bundle_verification.verify_bundle(out_dir, strict=True)
            self.assertTrue(ver["bytes_verified"], f"Strict verify errors: {ver['errors']}")
            self.assertEqual(ver["errors"], [])
            receipt = bundle_verification.verification_receipt(out_dir, strict=True)
            raw_receipt = json_bytes(receipt)
            self.assertLess(len(raw_receipt), 6000)
            self.assertNotIn(b"_decoded", raw_receipt)
            assert_no_host_path_leak(self, raw_receipt, ROOT, label="ce02_ver_receipt")

            report, _ = read_json(out_dir / "closed_loop_ap_control_report.json")
            self.assertEqual(report["biological_gates_advanced"], 0)
            self.assertFalse(report["oracle_ground_truth_available_in_deployment"])
            self.assertTrue(report["all_verification_gates_passed"])
            opt_in = report["opt_in_scenario_replay"]
            self.assertFalse(opt_in["oracle_ground_truth_available_in_deployment"])
            self.assertTrue(opt_in["policies"]["failover_guarded_supervisory_full_combined"]["failover_tripped"])

            # D29 clean-checkout contract: rerun-bundle must fail closed pre-plan on opt-in --scenario-config bundles
            rerun_out = Path(tmp) / "ce02_rerun"
            with self.assertRaises(InputError):
                reproduction.rerun_bundle(out_dir, rerun_out, repo_root=ROOT)

    def test_wave_f_receipt_rejects_missing_core_key_and_path_traversal(self):
        helper = _load_helper_module()
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            rel_files = ["config/colab_studies/wave_f_2026_12_29/study_3_4_pareto_summary.json"]
            for rel in (*rel_files, *helper.CORE_PINNED_INPUT_PATHS):
                p = fake_root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b'{"ok": true}\n')
            receipt = helper.build_wave_f_receipt(fake_root, rel_files)

            # Deleting a core pinned key must fail closed
            missing_core = json.loads(json_bytes(receipt).decode("utf-8"))
            dropped_key = helper.CORE_PINNED_INPUT_PATHS[0]
            del missing_core["pinned_core_stdlib_inputs"][dropped_key]
            r_missing = fake_root / "missing_core_receipt.json"
            r_missing.write_bytes(json_bytes(missing_core))
            with self.assertRaises(InputError):
                helper.verify_wave_f_receipt(fake_root, r_missing)

            # Path traversal entry must fail closed
            outside = fake_root.parent / f"{fake_root.name}_outside.txt"
            outside.write_bytes(b"outside\n")
            try:
                trav = json.loads(json_bytes(receipt).decode("utf-8"))
                trav["tracked_wave_f_files"][f"../{outside.name}"] = {
                    "sha256": helper.sha256(b"outside\n"),
                    "bytes": 8,
                }
                r_trav = fake_root / "trav_receipt.json"
                r_trav.write_bytes(json_bytes(trav))
                with self.assertRaises(InputError):
                    helper.verify_wave_f_receipt(fake_root, r_trav)
            finally:
                outside.unlink(missing_ok=True)

    def test_wave_f_dossier_accuracy_and_whitespace_hygiene(self):
        dossier_path = ROOT / "docs" / "COLAB_GPU_COUNTEREXAMPLE_STUDIES_2026-12-29.md"
        text = dossier_path.read_text(encoding="utf-8")
        trailing = [
            idx + 1 for idx, line in enumerate(text.splitlines()) if line.endswith((" ", "\t"))
        ]
        self.assertEqual(trailing, [], f"Trailing whitespace on lines: {trailing}")
        self.assertNotIn("[0, 50] s", text)
        self.assertIn("(0, 60] s", text)
        self.assertIn("ess_tail", text)
        self.assertIn("n_eff", text)
        for pct in ("85.9%", "45.3%", "25.2%"):
            self.assertIn(pct, text)


if __name__ == "__main__":
    unittest.main()
