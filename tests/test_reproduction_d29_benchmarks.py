"""Clean-checkout exact-byte rerun-bundle parity tests for D29 empirical benchmarks."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wombmodels.artifacts import InputError, implementation_hashes, json_bytes, reproduction_plan, sha256
from wombmodels.benchmarks import _io as bench_io
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main as cli_main
from wombmodels.reproduction import RERUN_ENTRY_POINTS, _execute_entry_point, _runner_main, rerun_bundle


class D29BenchmarkRerunParityTests(unittest.TestCase):
    def test_clean_checkout_d29_benchmarks_reproduce_exact_fresh_and_relocated(self) -> None:
        specs = (
            (
                "placental-transport-benchmark",
                "dimensional_placental_transport_benchmark",
                "placental-transport-benchmark/1",
            ),
            (
                "niche-relaxation-benchmark",
                "dimensional_niche_relaxation_benchmark",
                "niche-relaxation-benchmark/1",
            ),
            (
                "avascular-diffusion-benchmark",
                "dimensional_avascular_diffusion_benchmark",
                "avascular-diffusion-benchmark/1",
            ),
            (
                "carbon-partitioning-benchmark",
                "dimensional_carbon_partitioning_benchmark",
                "carbon-partitioning-benchmark/1",
            ),
            (
                "ap-oxygenator-benchmark",
                "dimensional_ap_oxygenator_benchmark",
                "ap-oxygenator-benchmark/1",
            ),
            (
                "causal-state-estimation-benchmark",
                "dimensional_causal_state_estimation_benchmark",
                "causal-state-estimation-benchmark/1",
            ),
        )
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            for cmd, kind, entry_point in specs:
                with self.subTest(bundle_kind=kind):
                    self.assertEqual(RERUN_ENTRY_POINTS[kind], entry_point)
                    src_dir = tmp / f"src-{cmd}"
                    with contextlib.redirect_stdout(io.StringIO()):
                        rc = cli_main([cmd, "--root", ".", "--out", str(src_dir)])
                    self.assertEqual(rc, 0)
                    self.assertTrue(verify_bundle(src_dir, strict=True)["bytes_verified"])

                    fresh_rep_dir = tmp / f"fresh-rerun-{cmd}"
                    fresh_rep = rerun_bundle(src_dir, fresh_rep_dir)
                    self.assertEqual(fresh_rep["reproduction_status"], "reproduced_exact", fresh_rep)
                    self.assertEqual(fresh_rep["entry_point"], entry_point)
                    self.assertTrue(verify_bundle(fresh_rep_dir, strict=True)["bytes_verified"])

                    reloc_src = tmp / "relocated" / f"renamed-{cmd}"
                    shutil.copytree(src_dir, reloc_src)
                    shutil.rmtree(src_dir)

                    reloc_rep_dir = tmp / f"reloc-rerun-{cmd}"
                    reloc_rep = rerun_bundle(reloc_src, reloc_rep_dir)
                    self.assertEqual(reloc_rep["reproduction_status"], "reproduced_exact", reloc_rep)
                    self.assertEqual(
                        (fresh_rep_dir / "reproduction_report.json").read_bytes(),
                        (reloc_rep_dir / "reproduction_report.json").read_bytes(),
                    )
                    self.assertEqual(
                        (fresh_rep_dir / "receipt.json").read_bytes(),
                        (reloc_rep_dir / "receipt.json").read_bytes(),
                    )

    def test_opt_in_external_d29_benchmark_bundle_rejected_pre_plan(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # Construct a minimal valid opt-in Guo profile CSV to produce a genuine opt-in bundle.
            guo_csv = tmp / "guo_mini.csv"
            lines = ["column_role,source_condition,value"]
            times = [5.0 * i for i in range(1, 21)]
            for t in times:
                lines.append(f"source_time_coordinate,time,{t}")
            for cond in ("40-MG",):
                for idx, t in enumerate(times):
                    val = 0.25 + 0.75 * (0.94 ** idx)
                    lines.append(f"source_response_profile,{cond},{val:.6f}")
            guo_csv.write_text("\n".join(lines) + "\n", encoding="utf-8")

            opt_bundle = tmp / "niche-opt-in"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cli_main([
                    "niche-relaxation-benchmark",
                    "--guo-profile",
                    str(guo_csv),
                    "--out",
                    str(opt_bundle),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(verify_bundle(opt_bundle, strict=True)["bytes_verified"])
            rec = json.loads((opt_bundle / "receipt.json").read_text(encoding="utf-8"))
            self.assertIs(rec["metadata"]["opt_in_guo_profile_supplied"], True)

            with self.assertRaisesRegex(
                InputError,
                r"D29 benchmark bundles run with external opt-in inputs cannot be rerun standalone: "
                r"dimensional_niche_relaxation_benchmark.*opt_in_guo_profile_supplied.*"
                r"re-run the command in reproduction_plan\.json with the required external input flags",
            ):
                rerun_bundle(opt_bundle, tmp / "rerun-opt-in")

            # Also verify opt-in external Villanueva CSV bundle for causal-state-estimation-benchmark is rejected pre-plan.
            mini_s2 = tmp / "mini_s2.csv"
            mini_s2.write_text(
                'Case,Doppler Label,Time,Velocity\n'
                'c1,Aortic Valve,"0.0, 0.05, 0.10, 0.10, 0.15, 0.20, 0.25, 0.30","0.0, 20.0, 40.0, 40.0, 30.0, 15.0, 5.0, 0.0"\n',
                encoding="utf-8",
            )
            opt_se = tmp / "state-est-opt-in"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_se = cli_main([
                    "causal-state-estimation-benchmark",
                    "--root",
                    ".",
                    "--villanueva-s2",
                    str(mini_s2),
                    "--out",
                    str(opt_se),
                ])
            self.assertEqual(rc_se, 0)
            self.assertTrue(verify_bundle(opt_se, strict=True)["bytes_verified"])
            with self.assertRaisesRegex(
                InputError,
                r"D29 benchmark bundles run with external opt-in inputs cannot be rerun standalone: "
                r"dimensional_causal_state_estimation_benchmark.*opt_in_villanueva_s2_supplied.*"
                r"re-run the command in reproduction_plan\.json with the required external input flags",
            ):
                rerun_bundle(opt_se, tmp / "rerun-se-opt-in")

    def test_pre_plan_mutation_suite_and_ap_oxygenator_opt_in_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            base = tmp / "base-placental"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    cli_main(["placental-transport-benchmark", "--root", ".", "--out", str(base)]),
                    0,
                )

            def _apply_and_expect_reject(case_name: str, mutate, pattern: str) -> None:
                mut_dir = tmp / f"mut-{case_name}"
                shutil.copytree(base, mut_dir)
                rec = json.loads((mut_dir / "receipt.json").read_text(encoding="utf-8"))
                mutate(mut_dir, rec)
                (mut_dir / "receipt.json").write_bytes(json_bytes(rec))
                with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                    with self.assertRaisesRegex(InputError, pattern):
                        rerun_bundle(mut_dir, tmp / f"rerun-{case_name}")
                execute.assert_not_called()

            def _rebind_plan(mut_dir: Path, rec: dict) -> None:
                declared = {k: b"" for k in rec["outputs"] if k != "reproduction_plan.json"}
                plan = reproduction_plan(rec["bundle_kind"], declared, rec["metadata"])
                plan["package_version"] = rec["package_version"]
                plan["python_version"] = rec["python_version"]
                plan_raw = json_bytes(plan)
                (mut_dir / "reproduction_plan.json").write_bytes(plan_raw)
                rec["outputs"]["reproduction_plan.json"] = {
                    "sha256": sha256(plan_raw),
                    "size_bytes": len(plan_raw),
                }

            mutations = (
                (
                    "artifacts_consulted_true",
                    lambda d, r: (r["metadata"].__setitem__("artifacts_directory_consulted", True), _rebind_plan(d, r)),
                    r"consulted artifacts/",
                ),
                (
                    "biological_gates_bool_false",
                    lambda d, r: (r["metadata"].__setitem__("biological_gates_advanced", False), _rebind_plan(d, r)),
                    r"D29|biological_gates_advanced|metadata",
                ),
                (
                    "decision_auth_d28",
                    lambda d, r: (r["metadata"].__setitem__("decision_authorization", "D28"), _rebind_plan(d, r)),
                    r"D29|decision_authorization|metadata",
                ),
            )
            for label, mutator, pat in mutations:
                with self.subTest(mutation=label):
                    _apply_and_expect_reject(label, mutator, pat)

            def _mutate_manifest_opt_in(mut_dir: Path, rec: dict) -> None:
                man = json.loads((mut_dir / "input_manifest.json").read_text(encoding="utf-8"))
                man["opt_in_external_inputs"] = {"x": {}}
                raw = json_bytes(man)
                (mut_dir / "input_manifest.json").write_bytes(raw)
                rec["input_sha256"] = sha256(raw)
                rec["outputs"]["input_manifest.json"] = {"sha256": sha256(raw), "size_bytes": len(raw)}

            with self.subTest(mutation="manifest_opt_in_external_inputs"):
                _apply_and_expect_reject(
                    "manifest_opt_in",
                    _mutate_manifest_opt_in,
                    r"opt_in_external_inputs",
                )

            # Opt-in ap-oxygenator-benchmark bundle generated via CLI with synthetic --heyer2025-xml
            h25_rows = "".join(f"<tr><td>{i}</td><td>0.15</td></tr>" for i in range(1, 10))
            syn_h25 = tmp / "syn_h25.xml"
            syn_h25.write_bytes(
                (
                    "<article>"
                    f"<table-wrap id='T1'><table><tbody>{h25_rows}</tbody></table></table-wrap>"
                    "<disp-formula id='disp-formula1'><mfrac><mi>x</mi><mrow><mn>1000</mn><mi>Q</mi></mrow></mfrac></disp-formula>"
                    "<p>The mean NIH of the neonatal blood was calculated to be 0.15 g 100 L-1 (SD 0.05). "
                    "The mean NIH of porcine blood was determined to be 0.10 g 100 L-1 (SD 0.04). "
                    "The mean delta of the free plasma hemoglobin (dpfHb) values were 33.15 mg dl-1 (SD 10.0) "
                    "for porcine and 54.33 mg dl-1 (SD 15.0) for neonatal blood. "
                    "10 experiments with porcine blood have been performed, from which 3 were excluded "
                    "and resulted in n = 7 experiments. A priming volume of 55 ml was used. "
                    "Samples of 1 ml were taken at 0 min, 60 min, 90 min, 120 min and 240 min.</p></article>"
                ).encode("utf-8")
            )
            opt_ap = tmp / "ap-opt-in"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_ap = cli_main([
                    "ap-oxygenator-benchmark",
                    "--root", ".",
                    "--heyer2025-xml", str(syn_h25),
                    "--out", str(opt_ap),
                ])
            self.assertEqual(rc_ap, 0)
            self.assertTrue(verify_bundle(opt_ap, strict=True)["bytes_verified"])
            with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                with self.assertRaisesRegex(
                    InputError,
                    r"D29 benchmark bundles run with external opt-in inputs cannot be rerun standalone: "
                    r"dimensional_ap_oxygenator_benchmark.*opt_in_heyer2025_xml_supplied",
                ):
                    rerun_bundle(opt_ap, tmp / "rerun-ap-opt-in")
            execute.assert_not_called()

    def test_legacy_pre_wave_d_wave_bc_bundles_emit_could_not_run(self) -> None:
        legacy_impl = {
            k: v
            for k, v in implementation_hashes().items()
            if not k.startswith("src/wombmodels/engineering/")
        }
        legacy_cases = (
            (
                "placental-transport-benchmark",
                "dimensional_placental_transport_benchmark",
                "placental_transport_report.json",
                {
                    "decision_authorization": "D29",
                    "species": "Homo sapiens",
                    "developmental_stage": "ex_vivo_term_placental_cotyledon_at_delivery",
                    "biological_validation_claim": False,
                    "clinical_setpoints": False,
                    "procurement_authorized": False,
                    "protocol_instruction": False,
                    "cross_lab_parameter_borrowing": False,
                    "author_contacted": False,
                    "artifacts_directory_consulted": False,
                    "opt_in_mathiesen_supplied": False,
                    "scientific_review": "not_established_by_this_tool",
                },
                True,
                None,
            ),
            (
                "niche-relaxation-benchmark",
                "dimensional_niche_relaxation_benchmark",
                "niche_relaxation_report.json",
                {
                    "decision_authorization": "D29",
                    "species_and_material_scope": "synthetic_viscoelastic_poroelastic_hydrogel_and_mouse_decidual_niche_comparator",
                    "developmental_stage": "synthetic_benchmark",
                    "biological_validation_claim": False,
                    "clinical_setpoints": False,
                    "procurement_authorized": False,
                    "protocol_instruction": False,
                    "author_contacted": False,
                    "artifacts_directory_consulted": False,
                    "opt_in_guo_profile_supplied": False,
                    "scientific_review": "not_established_by_this_tool",
                },
                True,
                "wombmodels niche-relaxation-benchmark --out <new-dir>",
            ),
            (
                "avascular-diffusion-benchmark",
                "dimensional_avascular_diffusion_benchmark",
                "avascular_diffusion_report.json",
                {
                    "decision_authorization": "D29",
                    "species_and_material_scope": "species_separated_mus_musculus_and_homo_sapiens_avascular_diffusion_comparators",
                    "developmental_stage": "synthetic_benchmark",
                    "biological_validation_claim": False,
                    "clinical_setpoints": False,
                    "procurement_authorized": False,
                    "protocol_instruction": False,
                    "cross_species_pooling": False,
                    "author_contacted": False,
                    "artifacts_directory_consulted": False,
                    "opt_in_bondarenko_dims_supplied": False,
                    "scientific_review": "not_established_by_this_tool",
                    "all_analytic_verifications_passed": True,
                },
                False,
                None,
            ),
            (
                "carbon-partitioning-benchmark",
                "dimensional_carbon_partitioning_benchmark",
                "carbon_partitioning_report.json",
                None,  # identical metadata keyset to Wave D
                False,
                None,
            ),
        )
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            for cmd, kind, report_name, legacy_meta, strip_gate_fields, legacy_cmd in legacy_cases:
                with self.subTest(kind=kind):
                    bundle = tmp / f"legacy-{cmd}"
                    with contextlib.redirect_stdout(io.StringIO()):
                        self.assertEqual(cli_main([cmd, "--root", ".", "--out", str(bundle)]), 0)
                    rec = json.loads((bundle / "receipt.json").read_text(encoding="utf-8"))
                    if legacy_meta is not None:
                        rec["metadata"] = dict(legacy_meta)
                    if strip_gate_fields:
                        rep_obj = json.loads((bundle / report_name).read_text(encoding="utf-8"))
                        rep_obj.pop("verification_suite", None)
                        rep_obj.pop("all_verification_gates_passed", None)
                        rep_raw = json_bytes(rep_obj)
                        (bundle / report_name).write_bytes(rep_raw)
                        rec["outputs"][report_name] = {"sha256": sha256(rep_raw), "size_bytes": len(rep_raw)}
                    declared = {name: b"" for name in rec["outputs"] if name != "reproduction_plan.json"}
                    plan = reproduction_plan(kind, declared, rec["metadata"])
                    for key in ("entry_point", "input_mapping", "report_kind"):
                        plan.pop(key, None)
                    if legacy_cmd is not None:
                        plan["command"] = legacy_cmd
                    plan["package_version"] = rec["package_version"]
                    plan["python_version"] = rec["python_version"]
                    plan_raw = json_bytes(plan)
                    (bundle / "reproduction_plan.json").write_bytes(plan_raw)
                    rec["outputs"]["reproduction_plan.json"] = {
                        "sha256": sha256(plan_raw),
                        "size_bytes": len(plan_raw),
                    }
                    rec["implementation_sha256"] = dict(legacy_impl)
                    (bundle / "receipt.json").write_bytes(json_bytes(rec))

                    out_dir = tmp / f"rerun-legacy-{cmd}"
                    with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                        rep = rerun_bundle(bundle, out_dir)
                    execute.assert_not_called()
                    self.assertEqual(rep["reproduction_status"], "could_not_run")
                    self.assertFalse(rep["implementation_match"])
                    self.assertEqual(rep["execution"]["outcome"], "not_attempted_implementation_mismatch")
                    self.assertTrue(verify_bundle(out_dir, strict=True)["bytes_verified"])

                    # Forged bundle claiming CURRENT implementation_sha256 MUST still fail closed!
                    forged = tmp / f"forged-{cmd}"
                    shutil.copytree(bundle, forged)
                    frec = json.loads((forged / "receipt.json").read_text(encoding="utf-8"))
                    frec["implementation_sha256"] = implementation_hashes()
                    (forged / "receipt.json").write_bytes(json_bytes(frec))
                    with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                        with self.assertRaises(InputError):
                            rerun_bundle(forged, tmp / f"rerun-forged-{cmd}")
                    execute.assert_not_called()

    def test_wheel_safe_repo_root_and_no_host_path_leakage(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src_dir = tmp / "src-placental"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    cli_main(["placental-transport-benchmark", "--root", ".", "--out", str(src_dir)]),
                    0,
                )
            fake_wheel_io = tmp / "site-packages" / "wombmodels" / "benchmarks" / "_io.py"
            captured_cmds: list[list[str]] = []
            real_popen = subprocess.Popen

            def observing_popen(command, **kwargs):
                captured_cmds.append(list(command))
                return real_popen(command, **kwargs)

            orig_cwd = Path.cwd()
            try:
                os.chdir(repo_root)
                with (
                    mock.patch.object(bench_io, "__file__", str(fake_wheel_io)),
                    mock.patch("wombmodels.reproduction.subprocess.Popen", side_effect=observing_popen),
                ):
                    rep_dir = tmp / "wheel-rerun"
                    rep = rerun_bundle(src_dir, rep_dir)
            finally:
                os.chdir(orig_cwd)

            self.assertEqual(rep["reproduction_status"], "reproduced_exact", rep)
            self.assertEqual(len(captured_cmds), 1)
            cmd = captured_cmds[0]
            self.assertIn("--repo-root", cmd)
            self.assertEqual(cmd[cmd.index("--repo-root") + 1], str(repo_root))
            for published in ("reproduction_report.json", "rerun_input_manifest.json", "receipt.json"):
                text = (rep_dir / published).read_text(encoding="utf-8")
                self.assertNotIn(str(repo_root), text, f"host path leaked in {published}")

    def test_ambient_tracked_input_hash_drift_rejected_pre_spawn(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            for cmd, rel_to_drift in (
                (
                    "placental-transport-benchmark",
                    "config/observations/ashley_2022_vitamin_d_perfusion_candidate.json",
                ),
                (
                    "causal-state-estimation-benchmark",
                    "config/observations/church_2018_lamb3_transition_candidate.json",
                ),
            ):
                with self.subTest(cmd=cmd):
                    src_dir = tmp / f"src-{cmd}"
                    with contextlib.redirect_stdout(io.StringIO()):
                        self.assertEqual(cli_main([cmd, "--root", ".", "--out", str(src_dir)]), 0)
                    drifted_root = tmp / f"drifted-{cmd}"
                    target = drifted_root / rel_to_drift
                    target.parent.mkdir(parents=True, exist_ok=True)
                    for rel_dir in ("config", "examples"):
                        shutil.copytree(repo_root / rel_dir, drifted_root / rel_dir, dirs_exist_ok=True)
                    (drifted_root / "pyproject.toml").write_bytes((repo_root / "pyproject.toml").read_bytes())
                    target.write_bytes(target.read_bytes() + b"\n")
                    with (
                        mock.patch("wombmodels.benchmarks._io.resolve_repo_root", return_value=drifted_root),
                        mock.patch("wombmodels.reproduction._execute_entry_point") as execute,
                    ):
                        with self.assertRaisesRegex(InputError, "SHA-256 mismatch"):
                            rerun_bundle(src_dir, tmp / f"rerun-drift-{cmd}")
                    execute.assert_not_called()

    def test_runner_main_exit_codes_and_failure_categories(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            staged = tmp / "staged"
            staged.mkdir()
            cases = (
                (2, "input_or_staging_error", InputError("bad staged input")),
                (3, "tracked_repo_input_missing", InputError("Missing tracked file (verify --root points to a repository checkout)")),
                (4, "benchmark_verification_gate_failed", InputError("Module 3A AP engineering verification gate(s) failed: x")),
                (5, "os_error", OSError("disk full")),
            )
            for expected_code, expected_category, exc in cases:
                with self.subTest(exit_code=expected_code):
                    stderr = io.StringIO()
                    with (
                        mock.patch("wombmodels.benchmarks.placental_transport.placental_transport_benchmark", side_effect=exc),
                        contextlib.redirect_stderr(stderr),
                    ):
                        rc = _runner_main([
                            "--entry-point", "placental-transport-benchmark/1",
                            "--staged", str(staged),
                            "--out", str(tmp / f"out-{expected_code}"),
                            "--repo-root", str(tmp),
                        ])
                    self.assertEqual(rc, expected_code)
                    self.assertNotIn(str(tmp), stderr.getvalue())

                    class FixedExitProcess:
                        def __init__(self, code: int):
                            self.stdout = io.BytesIO(b"")
                            self.stderr = io.BytesIO(b"secret /tmp/path")
                            self._code = code

                        def wait(self, timeout=None):
                            return self._code

                        def kill(self):
                            pass

                    with mock.patch("wombmodels.reproduction.subprocess.Popen", return_value=FixedExitProcess(expected_code)):
                        exec_res = _execute_entry_point(
                            "placental-transport-benchmark/1",
                            staged,
                            tmp / f"out2-{expected_code}",
                            timeout=10,
                            repo_root=tmp,
                        )
                    self.assertEqual(exec_res["outcome"], "nonzero_exit")
                    self.assertEqual(exec_res["returncode"], expected_code)
                    self.assertEqual(exec_res["failure_category"], expected_category)
                    self.assertNotIn("secret /tmp/path", json.dumps(exec_res))


if __name__ == "__main__":
    unittest.main()
