"""Track D3 parity & hygiene tests across all D29 empirical benchmarks."""
from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import EMPIRICAL_BENCHMARK_BUNDLE_KINDS, InputError, sha256
from wombmodels.benchmarks import _io
from wombmodels.bundle_verification import verification_receipt, verification_receipt_bytes, verify_bundle
from wombmodels.cli import main as cli_main
from wombmodels.physics import metabolic_partitioning as mp

REPO_ROOT = Path(__file__).resolve().parents[2]

COMMON_PROVENANCE_KEYS = (
    "decision_authorization",
    "species_and_material_scope",
    "developmental_stage",
    "execution_mode",
    "biological_gates_advanced",
    "biological_validation_claim",
    "clinical_setpoints",
    "procurement_authorized",
    "protocol_instruction",
    "cross_species_pooling",
    "author_contacted",
    "artifacts_directory_consulted",
    "scientific_review",
)


class D29ParityAndHygieneTests(unittest.TestCase):
    def test_metabolic_partitioning_decoupled_from_pinned_numerics(self) -> None:
        self.assertIs(mp.InputError, InputError)
        src_path = REPO_ROOT / "src" / "wombmodels" / "physics" / "metabolic_partitioning.py"
        tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn("numerics", node.module)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("numerics", alias.name)

    def test_resolve_repo_root_auto_detects_dot_from_external_cwd_but_respects_explicit_root(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            external = Path(td) / "elsewhere"
            external.mkdir()
            old_cwd = Path.cwd()
            try:
                os.chdir(external)
                resolved_dot = _io.resolve_repo_root(Path("."))
                self.assertTrue((resolved_dot / "pyproject.toml").is_file())
                self.assertTrue((resolved_dot / "config").is_dir())
                # Explicit path stays authoritative even if empty
                self.assertEqual(_io.resolve_repo_root(external), external)
            finally:
                os.chdir(old_cwd)

    def test_all_six_d29_benchmarks_run_from_external_cwd_with_default_root_and_compact_receipts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            external_cwd = Path(td) / "external_workdir"
            external_cwd.mkdir()
            empty_root = Path(td) / "empty_root"
            empty_root.mkdir()

            specs = (
                (
                    "placental-transport-benchmark",
                    "dimensional_placental_transport_benchmark",
                    "placental_transport_report.json",
                    "all_verification_gates_passed",
                ),
                (
                    "niche-relaxation-benchmark",
                    "dimensional_niche_relaxation_benchmark",
                    "niche_relaxation_report.json",
                    "all_verification_gates_passed",
                ),
                (
                    "avascular-diffusion-benchmark",
                    "dimensional_avascular_diffusion_benchmark",
                    "avascular_diffusion_report.json",
                    "all_analytic_verifications_passed",
                ),
                (
                    "carbon-partitioning-benchmark",
                    "dimensional_carbon_partitioning_benchmark",
                    "carbon_partitioning_report.json",
                    "all_identifiability_theorems_passed",
                ),
                (
                    "ap-oxygenator-benchmark",
                    "dimensional_ap_oxygenator_benchmark",
                    "ap_oxygenator_report.json",
                    "all_verification_gates_passed",
                ),
                (
                    "causal-state-estimation-benchmark",
                    "dimensional_causal_state_estimation_benchmark",
                    "state_estimation_report.json",
                    "all_verification_gates_passed",
                ),
            )
            self.assertEqual({kind for _, kind, _, _ in specs}, EMPIRICAL_BENCHMARK_BUNDLE_KINDS)

            old_cwd = Path.cwd()
            try:
                os.chdir(external_cwd)
                for cmd, expected_kind, report_name, gate_flag in specs:
                    with self.subTest(command=cmd):
                        out_dir = external_cwd / f"out-{cmd}"
                        with contextlib.redirect_stdout(io.StringIO()):
                            rc = cli_main([cmd, "--root", ".", "--out", str(out_dir)])
                        self.assertEqual(rc, 0)

                        # Strict verification must succeed without serializing _decoded bloat.
                        ver = verify_bundle(out_dir, strict=True)
                        self.assertTrue(ver["bytes_verified"], ver["errors"])
                        self.assertEqual(ver["errors"], [])
                        self.assertEqual(ver["warnings"], [])
                        for fname, finfo in ver["files"].items():
                            self.assertNotIn("_decoded", finfo, f"_decoded leaked into {cmd}:{fname}")
                        vrec_bytes = verification_receipt_bytes(verification_receipt(out_dir, strict=True))
                        self.assertLess(
                            len(vrec_bytes),
                            6_000,
                            f"Verification receipt for {cmd} bloated to {len(vrec_bytes)} bytes",
                        )

                        # Provenance & guardrail parity between top-level report and receipt.metadata.
                        rep = json.loads((out_dir / report_name).read_text(encoding="utf-8"))
                        rec = json.loads((out_dir / "receipt.json").read_text(encoding="utf-8"))
                        meta = rec["metadata"]
                        for key in COMMON_PROVENANCE_KEYS:
                            self.assertIn(key, rep, f"{cmd} report missing {key}")
                            self.assertIn(key, meta, f"{cmd} metadata missing {key}")
                            self.assertIs(type(rep[key]), type(meta[key]), f"{cmd} type mismatch on {key}")
                            self.assertEqual(rep[key], meta[key], f"{cmd} mismatch on {key}")
                        self.assertIn("guardrails", rep)
                        self.assertIn("artifacts_directory_consulted", rep["guardrails"])
                        self.assertIs(rep["guardrails"]["artifacts_directory_consulted"], False)
                        self.assertEqual(rep["bundle_kind"], expected_kind)
                        self.assertEqual(rep["bundle_kind"], rec["bundle_kind"])
                        self.assertIn("attribution", rep)
                        self.assertIs(rep[gate_flag], True)
                        self.assertIs(meta[gate_flag], True)
                        man = json.loads((out_dir / "input_manifest.json").read_text(encoding="utf-8"))
                        self.assertIn("mode", man)
                        self.assertEqual(man["mode"], rep["execution_mode"])

                # Explicit empty --root must fail closed (exit 2) for benchmarks loading tracked files.
                for cmd in (
                    "placental-transport-benchmark",
                    "avascular-diffusion-benchmark",
                    "ap-oxygenator-benchmark",
                    "causal-state-estimation-benchmark",
                ):
                    with self.subTest(fail_closed_empty_root=cmd):
                        out_bad = external_cwd / f"bad-empty-{cmd}"
                        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                            cli_main([cmd, "--root", str(empty_root), "--out", str(out_bad)])
                        self.assertEqual(cm.exception.code, 2)
                        self.assertFalse(out_bad.exists())

                # Non-existent explicit --root must fail closed (exit 2) across all 6 benchmarks.
                for cmd, _, _, _ in specs:
                    with self.subTest(nonexistent_root=cmd):
                        out_bad = external_cwd / f"bad-missing-{cmd}"
                        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                            cli_main([
                                cmd,
                                "--root",
                                str(external_cwd / "no-such-root"),
                                "--out",
                                str(out_bad),
                            ])
                        self.assertEqual(cm.exception.code, 2)
                        self.assertFalse(out_bad.exists())
            finally:
                os.chdir(old_cwd)

    def test_wave_b_gate_reports_reject_tampered_checks_and_forged_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for cmd, report_name in (
                ("placental-transport-benchmark", "placental_transport_report.json"),
                ("niche-relaxation-benchmark", "niche_relaxation_report.json"),
            ):
                with self.subTest(command=cmd):
                    out_dir = root / f"gate-{cmd}"
                    with contextlib.redirect_stdout(io.StringIO()):
                        self.assertEqual(cli_main([cmd, "--out", str(out_dir)]), 0)

                    # 1. Forging receipt metadata gate flag to False must fail verification.
                    rec_path = out_dir / "receipt.json"
                    orig_rec = json.loads(rec_path.read_text(encoding="utf-8"))
                    bad_rec = json.loads(json.dumps(orig_rec))
                    bad_rec["metadata"]["all_verification_gates_passed"] = False
                    rec_path.write_text(json.dumps(bad_rec, indent=2), encoding="utf-8")
                    res = verify_bundle(out_dir, strict=True)
                    self.assertFalse(res["bytes_verified"])
                    self.assertTrue(
                        any("all_verification_gates_passed" in e for e in res["errors"]),
                        res["errors"],
                    )

                    # 2. Deleting a pinned check row from verification_suite while re-hashing must fail shape check.
                    rep_path = out_dir / report_name
                    orig_rep = json.loads(rep_path.read_text(encoding="utf-8"))
                    tampered_rep = json.loads(json.dumps(orig_rep))
                    tampered_rep["verification_suite"]["checks"].pop()
                    tampered_bytes = (json.dumps(tampered_rep, indent=2, sort_keys=True) + "\n").encode("utf-8")
                    rep_path.write_bytes(tampered_bytes)
                    rehashed = json.loads(json.dumps(orig_rec))
                    rehashed["outputs"][report_name] = {
                        "sha256": sha256(tampered_bytes),
                        "size_bytes": len(tampered_bytes),
                    }
                    rec_path.write_text(json.dumps(rehashed, indent=2), encoding="utf-8")
                    res2 = verify_bundle(out_dir, strict=True)
                    self.assertFalse(res2["bytes_verified"])
                    self.assertTrue(
                        any("pinned cases" in e for e in res2["errors"]),
                        res2["errors"],
                    )

                    # 3. Setting failed_cases to None, deleting failed_cases, or conflicting kind must fail.
                    for tamper_label, mutator in (
                        ("failed_cases_none", lambda r: r["verification_suite"].__setitem__("failed_cases", None)),
                        ("failed_cases_deleted", lambda r: r["verification_suite"].pop("failed_cases")),
                        ("conflicting_kind", lambda r: r.__setitem__("kind", "forged_other_kind")),
                    ):
                        with self.subTest(command=cmd, tamper=tamper_label):
                            tampered_3 = json.loads(json.dumps(orig_rep))
                            mutator(tampered_3)
                            t3_bytes = (json.dumps(tampered_3, indent=2, sort_keys=True) + "\n").encode("utf-8")
                            rep_path.write_bytes(t3_bytes)
                            rehashed_3 = json.loads(json.dumps(orig_rec))
                            rehashed_3["outputs"][report_name] = {
                                "sha256": sha256(t3_bytes),
                                "size_bytes": len(t3_bytes),
                            }
                            rec_path.write_text(json.dumps(rehashed_3, indent=2), encoding="utf-8")
                            res3 = verify_bundle(out_dir, strict=True)
                            self.assertFalse(res3["bytes_verified"], f"{tamper_label} unexpectedly verified")
                            self.assertTrue(res3["errors"])


if __name__ == "__main__":
    unittest.main()
