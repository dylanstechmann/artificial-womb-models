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

from wombmodels import artifacts
from wombmodels.artifacts import (
    InputError,
    TrackedInputMissingError,
    VerificationGateError,
    implementation_hashes,
    json_bytes,
    reproduction_plan,
    sha256,
)
from wombmodels.benchmarks import _io as bench_io
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main as cli_main
from wombmodels.reproduction import RERUN_ENTRY_POINTS, _execute_entry_point, _runner_main, rerun_bundle

try:
    from tests.host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak
except ModuleNotFoundError:
    from host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak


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
            (
                "closed-loop-ap-control-benchmark",
                "dimensional_closed_loop_ap_control_benchmark",
                "closed-loop-ap-control-benchmark/1",
            ),
            (
                "benchtop-mcl-audit",
                "dimensional_benchtop_mcl_audit",
                "benchtop-mcl-audit/1",
            ),
            (
                "vascular-onset-benchmark",
                "dimensional_vascular_onset_benchmark",
                "vascular-onset-benchmark/1",
            ),
            (
                "oed-test-matrix-benchmark",
                "dimensional_oed_test_matrix_benchmark",
                "oed-test-matrix-benchmark/1",
            ),
            (
                "rtm-audit",
                "engineering_requirements_traceability_audit",
                "rtm-audit/1",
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

            # Also verify opt-in --scenario-config and --cao-xml bundles for closed-loop-ap-control-benchmark
            # are rejected pre-plan before any subprocess spawn.
            scen_json = tmp / "mini_scenario.json"
            scen_json.write_text(
                json.dumps({
                    "schema_version": 1,
                    "scenario_label": "rerun_reject_check",
                    "source_provenance": "unit_test",
                    "horizon_s": 15.0,
                    "dt_s": 2.5,
                }),
                encoding="utf-8",
            )
            opt_cl_scen = tmp / "closed-loop-opt-scen"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_cl1 = cli_main([
                    "closed-loop-ap-control-benchmark",
                    "--root", ".",
                    "--scenario-config", str(scen_json),
                    "--out", str(opt_cl_scen),
                ])
            self.assertEqual(rc_cl1, 0)
            self.assertTrue(verify_bundle(opt_cl_scen, strict=True)["bytes_verified"])
            with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                with self.assertRaisesRegex(
                    InputError,
                    r"D29 benchmark bundles run with external opt-in inputs cannot be rerun standalone: "
                    r"dimensional_closed_loop_ap_control_benchmark.*opt_in_scenario_config_supplied",
                ):
                    rerun_bundle(opt_cl_scen, tmp / "rerun-cl-scen")
            execute.assert_not_called()

            syn_cao = tmp / "syn_cao.xml"
            syn_cao.write_text(
                "<article><body><table-wrap id='T1'><table><tbody><tr><td>1</td></tr></tbody></table></table-wrap></body></article>",
                encoding="utf-8",
            )
            opt_cl_cao = tmp / "closed-loop-opt-cao"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_cl2 = cli_main([
                    "closed-loop-ap-control-benchmark",
                    "--root", ".",
                    "--cao-xml", str(syn_cao),
                    "--out", str(opt_cl_cao),
                ])
            self.assertEqual(rc_cl2, 0)
            self.assertTrue(verify_bundle(opt_cl_cao, strict=True)["bytes_verified"])
            with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                with self.assertRaisesRegex(
                    InputError,
                    r"D29 benchmark bundles run with external opt-in inputs cannot be rerun standalone: "
                    r"dimensional_closed_loop_ap_control_benchmark.*opt_in_cao_xml_supplied",
                ):
                    rerun_bundle(opt_cl_cao, tmp / "rerun-cl-cao")
            execute.assert_not_called()

            # Verify opt-in --mcl-csv, --calibration-json, and --rig-config bundles for benchtop-mcl-audit
            # are rejected pre-plan before any subprocess spawn.
            from wombmodels.engineering import mcl_benchtop_bridge as mcl_mod

            syn_mcl_rows = mcl_mod.generate_synthetic_benchtop_csv_rows(mcl_mod.MCLRigConfig())
            mcl_csv = tmp / "mini_mcl.csv"
            mcl_cols = list(syn_mcl_rows[0].keys())
            mcl_lines = [",".join(mcl_cols)] + [",".join(str(r[c]) for c in mcl_cols) for r in syn_mcl_rows]
            mcl_csv.write_text("\n".join(mcl_lines) + "\n", encoding="utf-8")

            opt_mcl_csv = tmp / "benchtop-mcl-opt-csv"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_mcl1 = cli_main([
                    "benchtop-mcl-audit",
                    "--root", ".",
                    "--mcl-csv", str(mcl_csv),
                    "--out", str(opt_mcl_csv),
                ])
            self.assertEqual(rc_mcl1, 0)
            self.assertTrue(verify_bundle(opt_mcl_csv, strict=True)["bytes_verified"])
            with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                with self.assertRaisesRegex(
                    InputError,
                    r"D29 benchmark bundles run with external opt-in inputs cannot be rerun standalone: "
                    r"dimensional_benchtop_mcl_audit.*opt_in_mcl_csv_supplied",
                ):
                    rerun_bundle(opt_mcl_csv, tmp / "rerun-mcl-csv")
            execute.assert_not_called()

            rig_cfg = tmp / "mini_rig.json"
            rig_cfg.write_text(
                json.dumps({
                    "schema_version": 1,
                    "scope": mcl_mod.SCOPE_NON_BIOLOGICAL,
                    "rig_id": "rerun_reject_rig",
                    "fluid_id": "water_37c",
                    "biological_measurements": False,
                    "clinical_setpoints": False,
                    "procurement_authorized": False,
                    "all_prices_null": True,
                }),
                encoding="utf-8",
            )
            opt_mcl_rig = tmp / "benchtop-mcl-opt-rig"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_mcl2 = cli_main([
                    "benchtop-mcl-audit",
                    "--root", ".",
                    "--rig-config", str(rig_cfg),
                    "--out", str(opt_mcl_rig),
                ])
            self.assertEqual(rc_mcl2, 0)
            self.assertTrue(verify_bundle(opt_mcl_rig, strict=True)["bytes_verified"])
            with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                with self.assertRaisesRegex(
                    InputError,
                    r"D29 benchmark bundles run with external opt-in inputs cannot be rerun standalone: "
                    r"dimensional_benchtop_mcl_audit.*opt_in_rig_config_json_supplied",
                ):
                    rerun_bundle(opt_mcl_rig, tmp / "rerun-mcl-rig")
            execute.assert_not_called()

            cal_cfg = tmp / "mini_cal.json"
            cal_cfg.write_text(
                json.dumps({
                    "schema_version": 1,
                    "scope": mcl_mod.SCOPE_NON_BIOLOGICAL,
                    "rig_id": "rerun_reject_cal",
                    "fluid_id": "glycerol_38pct_37c",
                    "calibration_date": "2027-01-02",
                    "reference_standard": "unit_test_ref",
                    "biological_measurements": False,
                    "clinical_setpoints": False,
                    "procurement_authorized": False,
                    "all_prices_null": True,
                    "price_totals_computed": False,
                    "channels": {
                        "p_art_mmHg": {"offset": 0.0, "gain": 1.0, "uncertainty_1sigma": 0.2, "tau_90_s": 0.2, "price": None},
                    },
                }),
                encoding="utf-8",
            )
            opt_mcl_cal = tmp / "benchtop-mcl-opt-cal"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_mcl3 = cli_main([
                    "benchtop-mcl-audit",
                    "--root", ".",
                    "--calibration-json", str(cal_cfg),
                    "--out", str(opt_mcl_cal),
                ])
            self.assertEqual(rc_mcl3, 0)
            self.assertTrue(verify_bundle(opt_mcl_cal, strict=True)["bytes_verified"])
            with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                with self.assertRaisesRegex(
                    InputError,
                    r"D29 benchmark bundles run with external opt-in inputs cannot be rerun standalone: "
                    r"dimensional_benchtop_mcl_audit.*opt_in_calibration_json_supplied",
                ):
                    rerun_bundle(opt_mcl_cal, tmp / "rerun-mcl-cal")
            execute.assert_not_called()

            # Verify opt-in --rtm-config bundle for rtm-audit is rejected pre-plan before subprocess spawn.
            rtm_copy = tmp / "custom_rtm.json"
            rtm_copy.write_bytes(
                (Path(__file__).resolve().parents[1] / "config" / "engineering" / "rtm_v1.json").read_bytes()
            )
            opt_rtm = tmp / "rtm-opt-in"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_rtm = cli_main([
                    "rtm-audit",
                    "--root", ".",
                    "--rtm-config", str(rtm_copy),
                    "--out", str(opt_rtm),
                ])
            self.assertEqual(rc_rtm, 0)
            self.assertTrue(verify_bundle(opt_rtm, strict=True)["bytes_verified"])
            with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                with self.assertRaisesRegex(
                    InputError,
                    r"D29 benchmark bundles run with external opt-in inputs cannot be rerun standalone: "
                    r"engineering_requirements_traceability_audit.*opt_in_rtm_config_supplied",
                ):
                    rerun_bundle(opt_rtm, tmp / "rerun-rtm-opt")
            execute.assert_not_called()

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
                    r"violates D29 guardrails",
                ),
                (
                    "decision_auth_d28",
                    lambda d, r: (r["metadata"].__setitem__("decision_authorization", "D28"), _rebind_plan(d, r)),
                    r"violates D29 guardrails",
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
                "niche-relaxation-benchmark",
                "dimensional_niche_relaxation_benchmark",
                "niche_relaxation_report.json",
                {
                    "decision_authorization": "D29",
                    "species_and_material_scope": "synthetic_viscoelastic_poroelastic_hydrogel_and_mouse_decidual_niche_comparator",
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
            (
                "ap-oxygenator-benchmark",
                "dimensional_ap_oxygenator_benchmark",
                "ap_oxygenator_report.json",
                None,
                False,
                None,
            ),
        )
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            for idx, (cmd, kind, report_name, legacy_meta, strip_gate_fields, legacy_cmd) in enumerate(legacy_cases):
                with self.subTest(idx=idx, kind=kind):
                    bundle = tmp / f"legacy-{cmd}-{idx}"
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

                    out_dir = tmp / f"rerun-legacy-{cmd}-{idx}"
                    with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                        rep = rerun_bundle(bundle, out_dir)
                    execute.assert_not_called()
                    self.assertEqual(rep["reproduction_status"], "could_not_run")
                    self.assertFalse(rep["implementation_match"])
                    self.assertEqual(rep["execution"]["outcome"], "not_attempted_implementation_mismatch")
                    self.assertTrue(verify_bundle(out_dir, strict=True)["bytes_verified"])
                    md_text = (out_dir / "REPORT.md").read_text(encoding="utf-8")
                    self.assertIn("`not_attempted_implementation_mismatch`", md_text)

                    # Forged bundle claiming CURRENT implementation_sha256 MUST still fail closed!
                    forged = tmp / f"forged-{cmd}-{idx}"
                    shutil.copytree(bundle, forged)
                    frec = json.loads((forged / "receipt.json").read_text(encoding="utf-8"))
                    frec["implementation_sha256"] = implementation_hashes()
                    (forged / "receipt.json").write_bytes(json_bytes(frec))
                    with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                        with self.assertRaises(InputError):
                            rerun_bundle(forged, tmp / f"rerun-forged-{cmd}-{idx}")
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
            empty_cwd = tmp / "empty_cwd"
            empty_cwd.mkdir()
            fake_wheel_artifacts = tmp / "site-packages" / "wombmodels" / "artifacts.py"
            fake_wheel_io = tmp / "site-packages" / "wombmodels" / "benchmarks" / "_io.py"
            fake_wheel_artifacts.parent.mkdir(parents=True, exist_ok=True)
            fake_wheel_io.parent.mkdir(parents=True, exist_ok=True)
            fake_wheel_artifacts.write_text("# wheel stub\n", encoding="utf-8")
            fake_wheel_io.write_text("# wheel stub\n", encoding="utf-8")

            # Direct shallow __file__ guard tests in resolve_repo_root (never raise IndexError)
            for anchor, levels in (("/pkg/artifacts.py", 2), ("C:/a.py", 2), ("/a/b/_io.py", 3)):
                with self.subTest(shallow_anchor=anchor):
                    orig_cwd = Path.cwd()
                    try:
                        os.chdir(empty_cwd)
                        self.assertEqual(
                            artifacts.resolve_repo_root(None, anchor=anchor, parent_levels=levels),
                            Path("."),
                        )
                        self.assertEqual(
                            artifacts.resolve_repo_root(Path("."), anchor=anchor, parent_levels=levels),
                            Path("."),
                        )
                    finally:
                        os.chdir(orig_cwd)

            orig_cwd = Path.cwd()
            try:
                os.chdir(empty_cwd)
                with (
                    mock.patch.object(artifacts, "__file__", "/artifacts.py"),
                    mock.patch.object(bench_io, "__file__", "/_io.py"),
                ):
                    self.assertEqual(artifacts.resolve_repo_root(None), Path("."))
                    self.assertEqual(bench_io.resolve_repo_root(Path(".")), Path("."))

                # In-process _runner_main under wheel-simulated site-packages layout from empty CWD
                staged = tmp / "staged-runner"
                staged.mkdir()
                (staged / "input_manifest.json").write_bytes((src_dir / "input_manifest.json").read_bytes())
                runner_ok = tmp / "runner-wheel-ok"
                runner_fail = tmp / "runner-wheel-fail"
                with (
                    mock.patch.object(artifacts, "__file__", str(fake_wheel_artifacts)),
                    mock.patch.object(bench_io, "__file__", str(fake_wheel_io)),
                    contextlib.redirect_stdout(io.StringIO()),
                    contextlib.redirect_stderr(io.StringIO()) as err_buf,
                ):
                    rc_ok = _runner_main([
                        "--entry-point", "placental-transport-benchmark/1",
                        "--staged", str(staged),
                        "--out", str(runner_ok),
                        "--repo-root", str(repo_root),
                    ])
                    rc_fail = _runner_main([
                        "--entry-point", "placental-transport-benchmark/1",
                        "--staged", str(staged),
                        "--out", str(runner_fail),
                    ])
                self.assertEqual(rc_ok, 0)
                self.assertTrue(verify_bundle(runner_ok, strict=True)["bytes_verified"])
                self.assertEqual(rc_fail, 3)
                self.assertFalse(runner_fail.exists())
                self.assertIn("tracked", err_buf.getvalue().lower())
                _assert_no_host_path_leak(
                    self, err_buf.getvalue().encode("utf-8"), repo_root, tmp, label="runner_stderr"
                )

                # CLI `wombmodels rerun-bundle --root` and `rerun_bundle(..., repo_root=...)` in wheel layout
                # (resolve_repo_root anchored in fake site-packages so child subprocess still uses real package hashes)
                def _wheel_resolve(r=None, *, anchor=None, parent_levels=2):
                    return orig_resolve(r, anchor=str(fake_wheel_artifacts), parent_levels=parent_levels)

                orig_resolve = artifacts.resolve_repo_root
                orig_popen = subprocess.Popen
                captured_commands: list[list[str]] = []

                def _recording_popen(cmd, *args, **kwargs):
                    captured_commands.append(list(cmd))
                    return orig_popen(cmd, *args, **kwargs)

                with (
                    mock.patch.object(bench_io, "__file__", str(fake_wheel_io)),
                    mock.patch.object(artifacts, "resolve_repo_root", side_effect=_wheel_resolve),
                    mock.patch("wombmodels.reproduction.subprocess.Popen", side_effect=_recording_popen),
                ):
                    with self.assertRaises(TrackedInputMissingError):
                        rerun_bundle(src_dir, tmp / "wheel-rerun-missing-root")
                    rep_dir = tmp / "wheel-rerun-api"
                    rep = rerun_bundle(src_dir, rep_dir, repo_root=repo_root)
                    self.assertEqual(rep["reproduction_status"], "reproduced_exact", rep)
                    self.assertTrue(verify_bundle(rep_dir, strict=True)["bytes_verified"])
                    self.assertTrue(captured_commands)
                    self.assertIn("--repo-root", captured_commands[-1])

                    cli_rep_dir = tmp / "wheel-rerun-cli"
                    cli_stdout = io.StringIO()
                    with contextlib.redirect_stdout(cli_stdout):
                        rc_cli = cli_main([
                            "rerun-bundle",
                            "--bundle", str(src_dir),
                            "--out", str(cli_rep_dir),
                            "--root", str(repo_root),
                        ])
                    self.assertEqual(rc_cli, 0)
                    cli_payload = json.loads(cli_stdout.getvalue())
                    self.assertEqual(cli_payload["execution_outcome"], "completed")
                    self.assertTrue(verify_bundle(cli_rep_dir, strict=True)["bytes_verified"])
                    cli_rep = json.loads((cli_rep_dir / "reproduction_report.json").read_text(encoding="utf-8"))
                    self.assertEqual(cli_rep["reproduction_status"], "reproduced_exact")
                    self.assertIn("--repo-root", captured_commands[-1])

                for published in ("reproduction_report.json", "rerun_input_manifest.json", "receipt.json", "REPORT.md"):
                    raw = (rep_dir / published).read_bytes()
                    _assert_no_host_path_leak(self, raw, repo_root, tmp, label=published)

                # Zero-tracked-input benchmarks (niche_relaxation, carbon_partitioning) succeed in wheel layout WITHOUT --root
                for cmd, out_prefix in (
                    ("niche-relaxation-benchmark", "wheel-niche"),
                    ("carbon-partitioning-benchmark", "wheel-carbon"),
                ):
                    with self.subTest(wheel_zero_tracked=cmd):
                        zero_src = tmp / f"{out_prefix}-src"
                        zero_rep_dir = tmp / f"{out_prefix}-rerun"
                        captured_commands.clear()
                        with (
                            mock.patch.object(bench_io, "__file__", str(fake_wheel_io)),
                            mock.patch.object(artifacts, "resolve_repo_root", side_effect=_wheel_resolve),
                            mock.patch("wombmodels.reproduction.subprocess.Popen", side_effect=_recording_popen),
                            contextlib.redirect_stdout(io.StringIO()),
                        ):
                            self.assertEqual(cli_main([cmd, "--out", str(zero_src)]), 0)
                            zero_rep = rerun_bundle(zero_src, zero_rep_dir)
                        self.assertEqual(zero_rep["reproduction_status"], "reproduced_exact", zero_rep)
                        self.assertTrue(verify_bundle(zero_rep_dir, strict=True)["bytes_verified"])
                        self.assertTrue(captured_commands)
                        self.assertNotIn("--repo-root", captured_commands[-1])

                # In-process _runner_main for zero-tracked-input niche benchmark succeeds without --repo-root
                niche_runner_out = tmp / "wheel-niche-runner-direct"
                with (
                    mock.patch.object(bench_io, "__file__", str(fake_wheel_io)),
                    mock.patch.object(artifacts, "resolve_repo_root", side_effect=_wheel_resolve),
                ):
                    rc_niche_direct = _runner_main([
                        "--entry-point", "niche-relaxation-benchmark/1",
                        "--staged", str(staged),
                        "--out", str(niche_runner_out),
                    ])
                self.assertEqual(rc_niche_direct, 0)
                self.assertTrue(verify_bundle(niche_runner_out, strict=True)["bytes_verified"])
            finally:
                os.chdir(orig_cwd)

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
                (
                    "closed-loop-ap-control-benchmark",
                    "examples/ovine_handoff_compatibility_fixture.json",
                ),
                (
                    "benchtop-mcl-audit",
                    "config/schematics/benchtop_mcl_phantom_v1.json",
                ),
                (
                    "vascular-onset-benchmark",
                    "config/source_inventories/erlich_2019_placental_microct.json",
                ),
                (
                    "oed-test-matrix-benchmark",
                    "config/colab_studies/wave_g_2026_12_29/study_3_1_3d_diffusion_summary.json",
                ),
                (
                    "rtm-audit",
                    "config/engineering/rtm_v1.json",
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
                        mock.patch("wombmodels.artifacts.resolve_repo_root", return_value=drifted_root),
                        mock.patch("wombmodels.reproduction._execute_entry_point") as execute,
                    ):
                        with self.assertRaisesRegex(InputError, "SHA-256 mismatch"):
                            rerun_bundle(src_dir, tmp / f"rerun-drift-{cmd}")
                    execute.assert_not_called()

    def test_adversarial_tracked_inputs_manifest_rejected_pre_spawn(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            bundles: dict[str, Path] = {}
            for cmd in (
                "niche-relaxation-benchmark",
                "carbon-partitioning-benchmark",
                "placental-transport-benchmark",
                "avascular-diffusion-benchmark",
                "causal-state-estimation-benchmark",
            ):
                bdir = tmp / f"base-{cmd}"
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(cli_main([cmd, "--root", ".", "--out", str(bdir)]), 0)
                bundles[cmd] = bdir

            def _resign_manifest(mut_dir: Path, mutator) -> None:
                man = json.loads((mut_dir / "input_manifest.json").read_text(encoding="utf-8"))
                mutator(man)
                raw = json_bytes(man)
                (mut_dir / "input_manifest.json").write_bytes(raw)
                rec = json.loads((mut_dir / "receipt.json").read_text(encoding="utf-8"))
                rec["input_sha256"] = sha256(raw)
                rec["outputs"]["input_manifest.json"] = {"sha256": sha256(raw), "size_bytes": len(raw)}
                (mut_dir / "receipt.json").write_bytes(json_bytes(rec))

            dummy_entry = {"path": "config/evidence.json", "sha256": "0" * 64, "size_bytes": 1}

            def _drop_one_key(man: dict) -> None:
                ti = man["tracked_inputs"]
                first = next(iter(ti))
                del ti[first]

            def _duplicate_placental_rel(man: dict) -> None:
                ti = man["tracked_inputs"]
                first, second = list(ti.keys())[:2]
                first_digest = ti[first]
                del ti[first]
                del ti[second]
                ti["dup_a"] = {"path": first, "sha256": first_digest}
                ti["dup_b"] = {"path": first, "sha256": first_digest}

            def _replace_placental_with_readme(man: dict) -> None:
                ti = man["tracked_inputs"]
                first = next(iter(ti))
                digest = ti.pop(first)
                ti["README.md"] = digest

            def _duplicate_se_rel(man: dict) -> None:
                ti = man["tracked_inputs"]
                cards = ti["cross_sectional_eligibility_cards"]
                first, second = list(cards.keys())[:2]
                cards[second]["path"] = cards[first]["path"]

            def _unlisted_se_rel(man: dict) -> None:
                ti = man["tracked_inputs"]
                ti["eliesen_2024_table_s3"]["path"] = "README.md"

            def _extra_se_card(man: dict) -> None:
                ti = man["tracked_inputs"]
                ti["cross_sectional_eligibility_cards"]["extra_card"] = dict(dummy_entry)

            adversarial_cases = (
                (
                    "niche_nonempty_tracked",
                    "niche-relaxation-benchmark",
                    lambda m: m.__setitem__("tracked_inputs", {"x": dict(dummy_entry)}),
                ),
                (
                    "carbon_nonempty_tracked",
                    "carbon-partitioning-benchmark",
                    lambda m: m.__setitem__("tracked_inputs", {"x": dict(dummy_entry)}),
                ),
                (
                    "niche_nondict_tracked",
                    "niche-relaxation-benchmark",
                    lambda m: m.__setitem__("tracked_inputs", ["config/evidence.json"]),
                ),
                (
                    "placental_null_tracked",
                    "placental-transport-benchmark",
                    lambda m: m.__setitem__("tracked_inputs", None),
                ),
                (
                    "avascular_missing_tracked",
                    "avascular-diffusion-benchmark",
                    lambda m: m.pop("tracked_inputs", None),
                ),
                (
                    "avascular_unlisted_evidence",
                    "avascular-diffusion-benchmark",
                    lambda m: m.__setitem__("tracked_inputs", {"config/evidence.json": "0" * 64}),
                ),
                (
                    "placental_unlisted_readme",
                    "placental-transport-benchmark",
                    _replace_placental_with_readme,
                ),
                (
                    "placental_count_exceeds_allowed",
                    "placental-transport-benchmark",
                    lambda m: m["tracked_inputs"].__setitem__("extra_key", dict(dummy_entry)),
                ),
                (
                    "placental_duplicate_rel",
                    "placental-transport-benchmark",
                    _duplicate_placental_rel,
                ),
                (
                    "placental_missing_expected_tracked",
                    "placental-transport-benchmark",
                    _drop_one_key,
                ),
                (
                    "state_est_unlisted_readme",
                    "causal-state-estimation-benchmark",
                    _unlisted_se_rel,
                ),
                (
                    "state_est_count_exceeds_allowed",
                    "causal-state-estimation-benchmark",
                    _extra_se_card,
                ),
                (
                    "state_est_duplicate_rel",
                    "causal-state-estimation-benchmark",
                    _duplicate_se_rel,
                ),
                (
                    "state_est_unexpected_top_key",
                    "causal-state-estimation-benchmark",
                    lambda m: m["tracked_inputs"].__setitem__("unexpected_top", dict(dummy_entry)),
                ),
                (
                    "state_est_nondict_cards",
                    "causal-state-estimation-benchmark",
                    lambda m: m["tracked_inputs"].__setitem__("cross_sectional_eligibility_cards", ["bad"]),
                ),
            )
            for label, cmd, mutator in adversarial_cases:
                with self.subTest(case=label):
                    mut_dir = tmp / f"adv-{label}"
                    shutil.copytree(bundles[cmd], mut_dir)
                    _resign_manifest(mut_dir, mutator)
                    with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                        with self.assertRaises(InputError):
                            rerun_bundle(mut_dir, tmp / f"rerun-adv-{label}")
                    execute.assert_not_called()

            # implementation_match=False (require_complete=False) allows subset of allowed paths
            # to report could_not_run, while still rejecting unlisted paths fail-closed.
            def _make_mismatched(mut_dir: Path, mutator) -> None:
                _resign_manifest(mut_dir, mutator)
                rec = json.loads((mut_dir / "receipt.json").read_text(encoding="utf-8"))
                first_impl = next(iter(rec["implementation_sha256"]))
                rec["implementation_sha256"][first_impl] = "0" * 64
                (mut_dir / "receipt.json").write_bytes(json_bytes(rec))

            subset_dir = tmp / "mismatch-subset"
            shutil.copytree(bundles["placental-transport-benchmark"], subset_dir)
            _make_mismatched(subset_dir, _drop_one_key)
            with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                rep_sub = rerun_bundle(subset_dir, tmp / "rerun-mismatch-subset")
            execute.assert_not_called()
            self.assertEqual(rep_sub["reproduction_status"], "could_not_run")
            self.assertEqual(rep_sub["execution"]["outcome"], "not_attempted_implementation_mismatch")

            unlisted_mm_dir = tmp / "mismatch-unlisted"
            shutil.copytree(bundles["placental-transport-benchmark"], unlisted_mm_dir)
            _make_mismatched(unlisted_mm_dir, _replace_placental_with_readme)
            with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                with self.assertRaises(InputError):
                    rerun_bundle(unlisted_mm_dir, tmp / "rerun-mismatch-unlisted")
            execute.assert_not_called()

    def test_runner_main_exit_codes_and_failure_categories(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            staged = tmp / "staged"
            staged.mkdir()
            cases = (
                (2, "input_or_staging_error", InputError("bad staged input")),
                # Prose-decoupled: bare InputError containing gate/missing wording still classifies as exit 2
                (2, "input_or_staging_error", InputError("verification gate missing tracked prose decoy")),
                (3, "tracked_repo_input_missing", TrackedInputMissingError("missing tracked repo checkout")),
                (4, "benchmark_verification_gate_failed", VerificationGateError("gate failed")),
                (5, "os_error", OSError("disk full")),
            )
            for idx, (expected_code, expected_category, exc) in enumerate(cases):
                with self.subTest(idx=idx, exit_code=expected_code, category=expected_category):
                    stderr = io.StringIO()
                    with (
                        mock.patch("wombmodels.benchmarks.placental_transport.placental_transport_benchmark", side_effect=exc),
                        contextlib.redirect_stderr(stderr),
                    ):
                        rc = _runner_main([
                            "--entry-point", "placental-transport-benchmark/1",
                            "--staged", str(staged),
                            "--out", str(tmp / f"out-{idx}-{expected_code}"),
                            "--repo-root", str(tmp),
                        ])
                    self.assertEqual(rc, expected_code)
                    _assert_no_host_path_leak(
                        self, stderr.getvalue().encode("utf-8"), tmp, label=f"stderr_{idx}"
                    )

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
                            tmp / f"out2-{idx}-{expected_code}",
                            timeout=10,
                            repo_root=tmp,
                        )
                    self.assertEqual(exec_res["outcome"], "nonzero_exit")
                    self.assertEqual(exec_res["returncode"], expected_code)
                    self.assertEqual(exec_res["failure_category"], expected_category)
                    self.assertNotIn("secret /tmp/path", json.dumps(exec_res))

            # Verify REPORT.md surfaces path-free execution.outcome and execution.failure_category on nonzero_exit
            src_bundle = tmp / "src-niche-fail"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli_main(["niche-relaxation-benchmark", "--out", str(src_bundle)]), 0)
            rep_fail_dir = tmp / "rerun-fail-report"
            with mock.patch(
                "wombmodels.reproduction._execute_entry_point",
                return_value={
                    "outcome": "nonzero_exit",
                    "returncode": 4,
                    "failure_category": "benchmark_verification_gate_failed",
                    "stdout": {"captured_sha256": sha256(b""), "captured_size_bytes": 0, "total_bytes_observed": 0, "truncated": False},
                    "stderr": {"captured_sha256": sha256(b""), "captured_size_bytes": 0, "total_bytes_observed": 0, "truncated": False},
                },
            ):
                rep_fail = rerun_bundle(src_bundle, rep_fail_dir)
            self.assertEqual(rep_fail["reproduction_status"], "could_not_run")
            md_fail = (rep_fail_dir / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("`nonzero_exit`", md_fail)
            self.assertIn("`benchmark_verification_gate_failed`", md_fail)
            _assert_no_host_path_leak(self, md_fail.encode("utf-8"), tmp, label="fail_report_md")

            # Verify CLI stdout JSON surfaces execution_outcome & execution_failure_category
            cli_fail_out = io.StringIO()
            with (
                mock.patch(
                    "wombmodels.reproduction._execute_entry_point",
                    return_value={
                        "outcome": "nonzero_exit",
                        "returncode": 4,
                        "failure_category": "benchmark_verification_gate_failed",
                        "stdout": {"captured_sha256": sha256(b""), "captured_size_bytes": 0, "total_bytes_observed": 0, "truncated": False},
                        "stderr": {"captured_sha256": sha256(b""), "captured_size_bytes": 0, "total_bytes_observed": 0, "truncated": False},
                    },
                ),
                contextlib.redirect_stdout(cli_fail_out),
            ):
                rc_cli_fail = cli_main([
                    "rerun-bundle",
                    "--bundle", str(src_bundle),
                    "--out", str(tmp / "rerun-cli-fail-summary"),
                ])
            self.assertEqual(rc_cli_fail, 1)
            fail_payload = json.loads(cli_fail_out.getvalue())
            self.assertEqual(fail_payload["execution_outcome"], "nonzero_exit")
            self.assertEqual(fail_payload["execution_failure_category"], "benchmark_verification_gate_failed")

            # Verify REPORT.md & CLI stdout surface generated_bundle_error when generated bundle fails strict verification
            gen_err_dir = tmp / "rerun-gen-err"
            gen_err_stdout = io.StringIO()
            with (
                mock.patch(
                    "wombmodels.reproduction._execute_entry_point",
                    return_value={
                        "outcome": "completed",
                        "returncode": 0,
                        "stdout": {"captured_sha256": sha256(b""), "captured_size_bytes": 0, "total_bytes_observed": 0, "truncated": False},
                        "stderr": {"captured_sha256": sha256(b""), "captured_size_bytes": 0, "total_bytes_observed": 0, "truncated": False},
                    },
                ),
                contextlib.redirect_stdout(gen_err_stdout),
            ):
                rc_gen_err = cli_main([
                    "rerun-bundle",
                    "--bundle", str(src_bundle),
                    "--out", str(gen_err_dir),
                ])
            self.assertEqual(rc_gen_err, 1)
            gen_err_payload = json.loads(gen_err_stdout.getvalue())
            self.assertEqual(gen_err_payload["generated_bundle_error"], "strict_verification_failed")
            gen_err_md = (gen_err_dir / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("- Generated bundle error: `strict_verification_failed`", gen_err_md)

    def test_execute_entry_point_cleans_up_process_pipes_and_threads_on_midrun_exception(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            staged = tmp / "staged"
            staged.mkdir()

            class HangingProcess:
                def __init__(self, *, escalate_to_kill: bool = False) -> None:
                    self.stdout = io.BytesIO(b"out")
                    self.stderr = io.BytesIO(b"err")
                    self.terminated = False
                    self.killed = False
                    self.wait_calls = 0
                    self.escalate_to_kill = escalate_to_kill

                def poll(self):
                    if self.killed:
                        return -9
                    if self.terminated and not self.escalate_to_kill:
                        return -15
                    return None

                def terminate(self):
                    self.terminated = True

                def kill(self):
                    self.killed = True

                def wait(self, timeout=None):
                    self.wait_calls += 1
                    if self.wait_calls == 1:
                        raise RuntimeError("mid-run failure")
                    if self.escalate_to_kill and self.wait_calls == 2:
                        raise subprocess.TimeoutExpired(cmd="fake", timeout=timeout or 2.0)
                    return -9 if self.killed else -15

            proc = HangingProcess()
            with mock.patch("wombmodels.reproduction.subprocess.Popen", return_value=proc):
                with self.assertRaisesRegex(RuntimeError, "mid-run failure"):
                    _execute_entry_point(
                        "placental-transport-benchmark/1",
                        staged,
                        tmp / "out-clean",
                        timeout=10,
                        repo_root=tmp,
                    )
            self.assertTrue(proc.terminated)
            self.assertGreaterEqual(proc.wait_calls, 2)
            self.assertTrue(proc.stdout.closed)
            self.assertTrue(proc.stderr.closed)

            # SIGTERM timeout escalates to SIGKILL and still closes pipes cleanly
            proc_kill = HangingProcess(escalate_to_kill=True)
            with mock.patch("wombmodels.reproduction.subprocess.Popen", return_value=proc_kill):
                with self.assertRaisesRegex(RuntimeError, "mid-run failure"):
                    _execute_entry_point(
                        "placental-transport-benchmark/1",
                        staged,
                        tmp / "out-kill",
                        timeout=10,
                        repo_root=tmp,
                    )
            self.assertTrue(proc_kill.terminated)
            self.assertTrue(proc_kill.killed)
            self.assertTrue(proc_kill.stdout.closed)
            self.assertTrue(proc_kill.stderr.closed)

            # ProcessLookupError on kill() during timeout does not escape as start_error
            class RacedExitProcess:
                def __init__(self) -> None:
                    self.stdout = io.BytesIO(b"")
                    self.stderr = io.BytesIO(b"")
                    self.kill_calls = 0

                def poll(self):
                    return 0

                def kill(self):
                    self.kill_calls += 1
                    raise ProcessLookupError("already exited")

                def wait(self, timeout=None):
                    return 0

            raced = RacedExitProcess()
            with mock.patch("wombmodels.reproduction.subprocess.Popen", return_value=raced):
                res_raced = _execute_entry_point(
                    "placental-transport-benchmark/1",
                    staged,
                    tmp / "out-raced",
                    timeout=0.0,
                    repo_root=tmp,
                )
            self.assertEqual(res_raced["outcome"], "timeout")
            self.assertEqual(raced.kill_calls, 1)
            self.assertTrue(raced.stdout.closed)
            self.assertTrue(raced.stderr.closed)

            # Pipe left unstarted when Thread.start raises is still closed in finally
            proc_unstarted = HangingProcess()
            with (
                mock.patch("wombmodels.reproduction.subprocess.Popen", return_value=proc_unstarted),
                mock.patch("wombmodels.reproduction.threading.Thread.start", side_effect=RuntimeError("thread fail")),
            ):
                with self.assertRaisesRegex(RuntimeError, "thread fail"):
                    _execute_entry_point(
                        "placental-transport-benchmark/1",
                        staged,
                        tmp / "out-unstarted",
                        timeout=10,
                        repo_root=tmp,
                    )
            self.assertTrue(proc_unstarted.stdout.closed)
            self.assertTrue(proc_unstarted.stderr.closed)


if __name__ == "__main__":
    unittest.main()
