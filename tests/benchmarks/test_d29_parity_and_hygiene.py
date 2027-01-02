"""Track D3 parity & hygiene tests across all D29 empirical benchmarks."""
from __future__ import annotations

import ast
import contextlib
from dataclasses import FrozenInstanceError
import inspect
import io
import json
import math
import os
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from wombmodels.artifacts import EMPIRICAL_BENCHMARK_BUNDLE_KINDS, InputError, TrackedInputMissingError, sha256
from wombmodels.benchmarks import _io
from wombmodels.bundle_verification import verification_receipt, verification_receipt_bytes, verify_bundle
from wombmodels.cli import main as cli_main
from wombmodels.physics import _fitting, _stats, metabolic_partitioning as mp

REPO_ROOT = Path(__file__).resolve().parents[2]

try:
    from tests.host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak
except ModuleNotFoundError:
    from host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak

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
                (
                    "closed-loop-ap-control-benchmark",
                    "dimensional_closed_loop_ap_control_benchmark",
                    "closed_loop_ap_control_report.json",
                    "all_verification_gates_passed",
                ),
                (
                    "benchtop-mcl-audit",
                    "dimensional_benchtop_mcl_audit",
                    "benchtop_mcl_report.json",
                    "all_verification_gates_passed",
                ),
                (
                    "vascular-onset-benchmark",
                    "dimensional_vascular_onset_benchmark",
                    "vascular_onset_report.json",
                    "all_verification_gates_passed",
                ),
                (
                    "oed-test-matrix-benchmark",
                    "dimensional_oed_test_matrix_benchmark",
                    "oed_matrix_report.json",
                    "all_verification_gates_passed",
                ),
                (
                    "rtm-audit",
                    "engineering_requirements_traceability_audit",
                    "rtm_report.json",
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
                        for pub in sorted(out_dir.iterdir()):
                            if pub.is_file():
                                _assert_no_host_path_leak(
                                    self,
                                    pub.read_bytes(),
                                    REPO_ROOT,
                                    external_cwd,
                                    label=f"{cmd}/{pub.name}",
                                )

                # Explicit empty --root must fail closed (exit 2) for benchmarks loading tracked files.
                for cmd in (
                    "placental-transport-benchmark",
                    "avascular-diffusion-benchmark",
                    "ap-oxygenator-benchmark",
                    "causal-state-estimation-benchmark",
                    "closed-loop-ap-control-benchmark",
                    "benchtop-mcl-audit",
                    "vascular-onset-benchmark",
                    "oed-test-matrix-benchmark",
                    "rtm-audit",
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

                    # 3. Setting failed_cases to None, deleting failed_cases, conflicting kind,
                    #    duplicate case IDs, unexpected suite keys, or stealth passed=False must fail.
                    def _dup_case_id(r: dict) -> None:
                        checks = r["verification_suite"]["checks"]
                        checks.append(dict(checks[0]))

                    def _stealth_fail(r: dict) -> None:
                        r["verification_suite"]["checks"][0]["passed"] = False
                        r["verification_suite"]["all_passed"] = True
                        r["all_verification_gates_passed"] = True

                    for tamper_label, mutator in (
                        ("failed_cases_none", lambda r: r["verification_suite"].__setitem__("failed_cases", None)),
                        ("failed_cases_deleted", lambda r: r["verification_suite"].pop("failed_cases")),
                        ("conflicting_kind", lambda r: r.__setitem__("kind", "forged_other_kind")),
                        ("duplicate_case_ids", _dup_case_id),
                        ("unexpected_suite_keys", lambda r: r["verification_suite"].__setitem__("extra_forged_key", 1)),
                        ("stealth_check_false_all_passed_true", _stealth_fail),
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

    def test_niche_artifacts_classification_and_symlinked_root_rejection(self) -> None:
        lines = ["column_role,source_condition,value"]
        times = [5.0 * i for i in range(1, 21)]
        for t in times:
            lines.append(f"source_time_coordinate,time,{t}")
        for idx, _t in enumerate(times):
            lines.append(f"source_response_profile,40-MG,{0.25 + 0.75 * (0.94 ** idx):.6f}")
        guo_body = "\n".join(lines) + "\n"

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            custom_root = tmp / "custom_repo"
            inside_art = custom_root / "artifacts" / "guo.csv"
            inside_art.parent.mkdir(parents=True)
            inside_art.write_text(guo_body, encoding="utf-8")
            plain_inside = custom_root / "plain" / "guo.csv"
            plain_inside.parent.mkdir(parents=True)
            plain_inside.write_text(guo_body, encoding="utf-8")
            outside_art = tmp / "other_dir" / "artifacts" / "guo.csv"
            outside_art.parent.mkdir(parents=True)
            outside_art.write_text(guo_body, encoding="utf-8")

            for label, csv_path, expected_consulted in (
                ("under_custom_root_artifacts", inside_art, True),
                ("under_custom_root_plain", plain_inside, False),
                ("outside_custom_root_named_artifacts", outside_art, False),
            ):
                with self.subTest(case=label):
                    out_dir = tmp / f"niche-{label}"
                    with contextlib.redirect_stdout(io.StringIO()):
                        rc = cli_main([
                            "niche-relaxation-benchmark",
                            "--root", str(custom_root),
                            "--guo-profile", str(csv_path),
                            "--out", str(out_dir),
                        ])
                    self.assertEqual(rc, 0)
                    rep = json.loads((out_dir / "niche_relaxation_report.json").read_text(encoding="utf-8"))
                    rec = json.loads((out_dir / "receipt.json").read_text(encoding="utf-8"))
                    self.assertIs(rep["artifacts_directory_consulted"], expected_consulted)
                    self.assertIs(rec["metadata"]["artifacts_directory_consulted"], expected_consulted)

            # Symlinked --root rejected fail-closed (guarded for unprivileged Windows)
            sym_root = tmp / "sym_repo"
            try:
                sym_root.symlink_to(REPO_ROOT, target_is_directory=True)
            except (OSError, NotImplementedError):
                pass
            else:
                for cmd in (
                    "niche-relaxation-benchmark",
                    "ap-oxygenator-benchmark",
                    "causal-state-estimation-benchmark",
                    "closed-loop-ap-control-benchmark",
                    "benchtop-mcl-audit",
                    "vascular-onset-benchmark",
                    "oed-test-matrix-benchmark",
                    "rtm-audit",
                ):
                    with self.subTest(symlink_root_cmd=cmd):
                        out_bad = tmp / f"sym-out-{cmd}"
                        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                            cli_main([cmd, "--root", str(sym_root), "--out", str(out_bad)])
                        self.assertEqual(cm.exception.code, 2)
                        self.assertFalse(out_bad.exists())

    def test_parse_safe_xml_bytes_single_pass_clark_notation_and_caps(self) -> None:
        # Bogus encoding must raise InputError rather than leaking LookupError.
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(b'<?xml version="1.0" encoding="bogus-enc"?><a/>', "bad_enc")

        # Empty / whitespace-only XML raises InputError.
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(b"", "empty_xml")
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(b"   \n\t  ", "ws_xml")

        # Single-pass Clark-notation tags, attributes, namespaces, and text match ET.fromstring verbatim.
        xml_payload = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<!-- header comment --><?pi target?>'
            b'<root xmlns="urn:default" xmlns:x="urn:ext" plain="1" x:id="a">'
            b'  <child x:flag="yes">hello <b>world</b>!</child>'
            b'  <x:empty/>'
            b'</root>'
        )
        got = _io.parse_safe_xml_bytes(xml_payload, "clark_parity")
        ref = ET.fromstring(xml_payload)

        def _snapshot(el: ET.Element) -> tuple:
            return (
                el.tag,
                list(el.attrib.items()),
                el.text,
                el.tail,
                [_snapshot(child) for child in el],
            )

        self.assertEqual(_snapshot(got), _snapshot(ref))

        # Structural & namespace caps
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(b"<a><b/><c/></a>", "elem_cap", max_elements=2)
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(b"<a><b><c/></b></a>", "depth_cap", max_depth=2)
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(b'<a x="1" y="2"/>', "attr_cap", max_attrs_per_element=1)
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(b'<a x="1"><b y="2"/></a>', "tot_attr_cap", max_total_attrs=1)
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(b'<a xmlns:p="urn:1" xmlns:q="urn:2"/>', "ns_cap", max_namespaces=1)
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(b'<a xmlns:p="urn:12345"/>', "ns_uri_cap", max_namespace_uri_len=5)
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(b"<!--1--><!--2--><a/>", "misc_cap", max_comments_and_pis=1)

        # allow_external_doctype=False vs True (external-only accepted; internal subset & entities always rejected).
        ext_doctype = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<!DOCTYPE article PUBLIC "-//NLM//DTD JATS (Z39.96) Journal Archiving and Interchange DTD v1.2//EN" "JATS-archivearticle1.dtd">'
            b"<article><body><p>ok</p></body></article>"
        )
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(ext_doctype, "ext_dt_blocked", allow_external_doctype=False)
        parsed_ext = _io.parse_safe_xml_bytes(ext_doctype, "ext_dt_allowed", allow_external_doctype=True)
        self.assertEqual(parsed_ext.tag, "article")
        self.assertEqual(parsed_ext.findtext("./body/p"), "ok")

        int_subset = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<!DOCTYPE article [<!ENTITY x "boom">]>'
            b"<article>&x;</article>"
        )
        with self.assertRaises(InputError):
            _io.parse_safe_xml_bytes(int_subset, "int_subset_blocked", allow_external_doctype=True)

    def test_bounded_zip_json_and_explicit_repo_root_helpers(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("a.txt", b"12345")
            zf.writestr("b.txt", b"67890")
        buf.seek(0)
        with zipfile.ZipFile(buf, "r") as zf:
            names = _io.validate_zip_archive(
                zf, max_entries=2, max_member_bytes=5, max_uncompressed=10, label="ok_zip"
            )
            self.assertEqual(names, ["a.txt", "b.txt"])
            budget = [0]
            self.assertEqual(
                _io.read_bounded_zip_member(
                    zf, "a.txt", max_member_bytes=5, max_total_uncompressed=10, budget=budget, label="ok_zip"
                ),
                b"12345",
            )
            self.assertEqual(
                _io.read_bounded_zip_member(
                    zf, "b.txt", max_member_bytes=5, max_total_uncompressed=10, budget=budget, label="ok_zip"
                ),
                b"67890",
            )
            with self.assertRaises(InputError):
                _io.read_bounded_zip_member(
                    zf, "a.txt", max_member_bytes=5, max_total_uncompressed=10, budget=budget, label="over_budget"
                )
            with self.assertRaises(InputError):
                _io.validate_zip_archive(
                    zf, max_entries=1, max_member_bytes=5, max_uncompressed=10, label="too_many"
                )
            with self.assertRaises(InputError):
                _io.validate_zip_archive(
                    zf, max_entries=2, max_member_bytes=4, max_uncompressed=10, label="member_too_big"
                )
            with self.assertRaises(InputError):
                _io.validate_zip_archive(
                    zf, max_entries=2, max_member_bytes=5, max_uncompressed=9, label="total_too_big"
                )

        trav_buf = io.BytesIO()
        with zipfile.ZipFile(trav_buf, "w") as zf:
            zf.writestr("../escape.txt", b"x")
        trav_buf.seek(0)
        with zipfile.ZipFile(trav_buf, "r") as zf:
            with self.assertRaises(InputError):
                _io.validate_zip_archive(
                    zf, max_entries=5, max_member_bytes=10, max_uncompressed=20, label="trav_zip"
                )

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            obj_path = td_path / "obj.json"
            obj_path.write_text('{"k": 1}\n', encoding="utf-8")
            raw, data = _io.read_bounded_json_object(obj_path, "obj_json")
            self.assertEqual(data, {"k": 1})
            self.assertEqual(raw, b'{"k": 1}\n')

            arr_path = td_path / "arr.json"
            arr_path.write_text("[1, 2, 3]\n", encoding="utf-8")
            with self.assertRaises(InputError):
                _io.read_bounded_json_object(arr_path, "arr_json")

            self.assertIsNone(_io.validate_explicit_repo_root(None))
            self.assertIsNone(_io.validate_explicit_repo_root(Path(".")))
            self.assertEqual(_io.validate_explicit_repo_root(td_path), td_path)
            with self.assertRaises(TrackedInputMissingError):
                _io.validate_explicit_repo_root(td_path / "does_not_exist")
            with self.assertRaises(InputError) as cm_file:
                _io.validate_explicit_repo_root(obj_path)
            self.assertNotIsInstance(cm_file.exception, TrackedInputMissingError)

    def test_physics_stats_reference_values_and_guards(self) -> None:
        from wombmodels.physics import _stats

        self.assertAlmostEqual(_stats.two_tailed_t_pvalue(2.07273, 11.8256), 0.06073, places=5)
        self.assertEqual(_stats.two_tailed_t_pvalue(0.0, 5.0), 1.0)
        self.assertAlmostEqual(_stats.critical_pearson_r(5, alpha=0.05), 0.8783, places=4)
        for r_val, expected_p in (
            (-0.268, 0.6629),
            (0.146, 0.8148),
            (0.245, 0.6912),
            (-0.210, 0.7346),
            (0.036, 0.9542),
        ):
            self.assertAlmostEqual(_stats.pearson_r_two_tailed_p(r_val, 5), expected_p, places=4)
        with self.assertRaises(InputError):
            _stats.two_tailed_t_pvalue(1.0, 0.0)
        with self.assertRaises(InputError):
            _stats.two_tailed_t_pvalue(True, 5.0)
        with self.assertRaises(InputError):
            _stats.two_tailed_t_pvalue(1.0, True)
        with self.assertRaises(InputError):
            _stats.pearson_r_two_tailed_p(1.0, 5)
        with self.assertRaises(InputError):
            _stats.pearson_r_two_tailed_p(True, 5)
        with self.assertRaises(InputError):
            _stats.pearson_r_two_tailed_p(0.2, True)  # type: ignore[arg-type]
        with self.assertRaises(InputError):
            _stats.critical_pearson_r(2, alpha=0.05)
        with self.assertRaises(InputError):
            _stats.critical_pearson_r(True, alpha=0.05)  # type: ignore[arg-type]
        with self.assertRaises(InputError):
            _stats.critical_pearson_r(5, alpha=True)

    def test_student_t_retains_representable_extreme_tails(self) -> None:
        # With one degree of freedom Student-t has the Cauchy tail.
        for statistic in (1e150, 1e160, 1e300):
            with self.subTest(statistic=statistic):
                expected = 2.0 * math.atan(1.0 / statistic) / math.pi
                observed = _stats.two_tailed_t_pvalue(statistic, 1.0)
                self.assertTrue(math.isclose(observed, expected, rel_tol=2e-13))
        # With two degrees of freedom the two-tailed tail is 2 / (r * (r + t)),
        # where r = hypot(t, sqrt(2)); this checks the log-space leading term.
        root_two = math.sqrt(2.0)
        for statistic in (1e150, 1e151, 1e152):
            with self.subTest(statistic=statistic, df=2.0):
                radius = math.hypot(statistic, root_two)
                expected = 2.0 / (radius * (radius + statistic))
                observed = _stats.two_tailed_t_pvalue(statistic, 2.0)
                self.assertTrue(math.isclose(observed, expected, rel_tol=2e-13))
        smallest = math.nextafter(0.0, 1.0)
        self.assertEqual(_stats.two_tailed_t_pvalue(1e-162, smallest), 1.0)

    def test_solve_davenport_buffer_ph_zero_co2_and_adaptive_bracketing(self) -> None:
        from wombmodels.physics import reaction_diffusion as rd

        # Match reaction_diffusion.solve_davenport_ph root across normal & acidic shift cases.
        for c_co2, dlac in ((1.2, 0.0), (1.2, 8.0), (0.05, -10.0), (5.0, 30.0)):
            ph_ref_rd, resid_rd = rd.solve_davenport_ph(c_co2, dlac)
            ph_new, hco3_new = _fitting.solve_davenport_buffer_ph(
                c_co2,
                rd.DEFAULT_HCO3_BATH_MM - dlac,
                7.44,
                rd.DEFAULT_BETA_NB_MM_PER_PH,
                rd.PK1_PRIME_37C,
            )
            self.assertAlmostEqual(ph_new, ph_ref_rd, places=11)
            self.assertLessEqual(resid_rd, 1e-11)
            self.assertAlmostEqual(
                hco3_new + rd.DEFAULT_BETA_NB_MM_PER_PH * (ph_new - 7.44),
                rd.DEFAULT_HCO3_BATH_MM - dlac,
                places=10,
            )

        # c_co2 == 0.0 exact analytic limit clamped within [min_ph, max_ph]
        ph0, hco3_0 = _fitting.solve_davenport_buffer_ph(0.0, 24.0, 7.4, 20.0)
        self.assertAlmostEqual(ph0, 7.4 + 24.0 / 20.0, places=12)
        self.assertEqual(hco3_0, 0.0)
        ph_clamped, _ = _fitting.solve_davenport_buffer_ph(0.0, 200.0, 7.4, 20.0, min_ph=1.0, max_ph=13.0)
        self.assertEqual(ph_clamped, 13.0)

        # Adaptive widening finds extreme root inside [1.0, 13.0], fails closed outside.
        ph_low, _ = _fitting.solve_davenport_buffer_ph(1.2, -100.0, 7.4, 20.0)
        self.assertGreaterEqual(ph_low, 1.0)
        self.assertLess(ph_low, 5.0)
        with self.assertRaises(InputError):
            _fitting.solve_davenport_buffer_ph(1.2, -100.0, 7.4, 20.0, min_ph=6.5, max_ph=8.5)

    def test_davenport_one_sided_brackets_and_finite_root_requirement(self) -> None:
        for low, high, root, allowed in (
            (9.0, None, 10.0, True), (9.0, None, 8.0, False),
            (None, 4.0, 3.0, True), (None, 4.0, 5.0, False),
        ):
            with self.subTest(low=low, high=high, root=root):
                target = 10.0 ** (root - 6.10) + 2.0 * (root - 7.0)
                if allowed:
                    actual, _ = _fitting.solve_davenport_buffer_ph(
                        1.0, target, 7.0, 2.0, min_ph=low, max_ph=high,
                    )
                    self.assertAlmostEqual(actual, root, places=10)
                else:
                    with self.assertRaisesRegex(InputError, "Failed to bracket"):
                        _fitting.solve_davenport_buffer_ph(
                            1.0, target, 7.0, 2.0, min_ph=low, max_ph=high,
                        )
        with self.assertRaisesRegex(InputError, "finite float range"):
            _fitting.solve_davenport_buffer_ph(
                0.0, 1.0, 7.0, math.nextafter(0.0, 1.0), min_ph=None, max_ph=None,
            )

    def test_unbounded_davenport_brackets_keep_finite_roots_when_fast_steps_overflow(self) -> None:
        for ref, beta, root in ((2.0, 1e-300, 4.25), (5.0, math.nextafter(0.0, 1.0), 1.0)):
            with self.subTest(reference=ref, beta=beta, root=root):
                target = 10.0 ** (root - 2.0) + beta * (root - ref)
                actual, term = _fitting.solve_davenport_buffer_ph(
                    1.0, target, ref, beta, 2.0, min_ph=None, max_ph=None,
                )
                self.assertAlmostEqual(actual, root, places=10)
                self.assertAlmostEqual(term + beta * (actual - ref), target, places=10)

    def test_unbounded_davenport_keeps_a_converged_root_with_a_far_bracket_end(self) -> None:
        # Roots are 60-digit bisection references. Each start sits far above its root,
        # so the lower bracket end is remote. Bisecting toward that end after Newton
        # had already converged used up the iteration budget and rejected the input.
        for args, high, root in (
            ((157.34443507301847, 0.02791398431699373, 11.73511463712413, 4584.309510097656, 2.326196117693077),
             None, 4.64148739754038),
            ((2205.0386175119484, 34713.77659060858, 10.488778833575143, 1.042054951073552, 2.2180194576825456),
             None, 3.41519732952234),
            ((95818.50176638842, 38029.479292535216, 11.854993997232096, 9.876909494253755e-07, 5.838420455710653),
             13.328063391448289, 5.43709145890941),
        ):
            with self.subTest(args=args):
                actual, term = _fitting.solve_davenport_buffer_ph(*args, min_ph=None, max_ph=high)
                self.assertAlmostEqual(actual, root, places=12)
                _, target, ref, beta, _ = args
                buffer_term = beta * (actual - ref)
                scale = abs(term) + abs(buffer_term) + abs(target)
                self.assertLessEqual(abs(term + buffer_term - target), 1e-14 * scale)

    def test_perfusion_io_strict_loaders_and_safe_unicode_bigint_sort(self) -> None:
        from wombmodels.benchmarks import _perfusion_io

        # Tracked Eliesen & Mandelbrot explicit-path loaders return frozen dataclasses with expected counts.
        el_data = _perfusion_io.load_eliesen_perfusion_csv(
            REPO_ROOT / _perfusion_io.ELIESEN_REL, repo_root=REPO_ROOT, root_hint=True
        )
        self.assertIsInstance(el_data, _perfusion_io.EliesenPerfusionData)
        self.assertEqual(len(el_data.series), 3)
        self.assertGreaterEqual(el_data.control_summary["n_points"], 3)
        with self.assertRaises(FrozenInstanceError):
            el_data.series = []  # type: ignore[misc]

        mb_data = _perfusion_io.load_mandelbrot_perfusion_csv(
            REPO_ROOT / _perfusion_io.MANDELBROT_REL,
            repo_root=REPO_ROOT,
            root_hint=True,
            require_antipyrine=True,
            allow_optional_dtg_status=True,
        )
        self.assertIsInstance(mb_data, _perfusion_io.MandelbrotPerfusionData)
        self.assertEqual(len(mb_data.series), 5)
        with self.assertRaises(FrozenInstanceError):
            mb_data.series = []  # type: ignore[misc]

        def _math_csv(
            pids_and_antags: list[tuple[str, str]],
            *,
            extra_rows: str = "",
            maternal_lbl: str = "maternal",
            fetal_lbl: str = "fetal",
        ) -> str:
            lines = ["analyte,compartment,time_min,perfusion_id,antagonist,window_status,value_nM"]
            for pid, antag in pids_and_antags:
                for t in (0, 10, 20, 30, 40):
                    lines.append(f"Cortisol,{maternal_lbl},{t},{pid},{antag},within_source_reported_ok_duration,100.0")
                    lines.append(f"Cortisol,{fetal_lbl},{t},{pid},{antag},within_source_reported_ok_duration,10.0")
            if extra_rows:
                lines.append(extra_rows)
            return "\n".join(lines) + "\n"

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            # Without source_ok_hours + non-ASCII digit "²" + 5000-digit ID + numeric ASCII order ("2" before "10")
            # + mixed-case/whitespace compartment normalization + short run excluded with n_paired_points.
            big_id = "9" * 5000
            short_rows = (
                "Cortisol, Maternal ,0,short_run,none,within_source_reported_ok_duration,100.0\n"
                "Cortisol, FETAL ,0,short_run,none,within_source_reported_ok_duration,10.0\n"
                "Cortisol, Maternal ,10,short_run,none,within_source_reported_ok_duration,90.0\n"
                "Cortisol, FETAL ,10,short_run,none,within_source_reported_ok_duration,20.0"
            )
            valid_path = td_path / "math_ids.csv"
            valid_path.write_text(
                _math_csv(
                    [("10", "none"), ("²", "none"), (big_id, "carbenoxolone"), ("2", "none")],
                    extra_rows=short_rows,
                    maternal_lbl=" Maternal ",
                    fetal_lbl=" FETAL ",
                ),
                encoding="utf-8",
            )
            math_data = _perfusion_io.load_mathiesen_perfusion_csv(valid_path)
            self.assertIsInstance(math_data, _perfusion_io.MathiesenPerfusionData)
            with self.assertRaises(FrozenInstanceError):
                math_data.excluded_runs = []  # type: ignore[misc]
            got_order = [r["perfusion_id"] for r in math_data.runs_by_analyte["Cortisol"]]
            self.assertEqual(got_order, ["2", "10", big_id, "²"])
            self.assertEqual(len(math_data.excluded_runs), 1)
            self.assertEqual(math_data.excluded_runs[0]["perfusion_id"], "short_run")
            self.assertEqual(math_data.excluded_runs[0]["n_paired_points"], 2)
            self.assertEqual(math_data.excluded_runs[0]["n_paired_timepoints"], 2)
            self.assertEqual(math_data.row_filter_counts["total_csv_rows"], 44)
            self.assertEqual(math_data.row_filter_counts["fitted_paired_cells"], 40)
            self.assertEqual(math_data.window_status_counts["within_source_reported_ok_duration"], 44)
            self.assertEqual(math_data.unmodeled_analyte_counts, {})

            # Tighter Mandelbrot defaults: allow_optional_dtg_status decoupled from require_antipyrine
            mb_opt_status = td_path / "mb_opt_status.csv"
            mb_opt_status.write_text(
                "perfusion_label,measurement_time_min_numeric,dtg_maternal_ng_ml_value_numeric,"
                "dtg_fetal_ng_ml_value_numeric,dtg_maternal_ng_ml_measurement_status,"
                "dtg_fetal_ng_ml_measurement_status,"
                "antipyrine_maternal_mg_l_value_numeric,antipyrine_fetal_mg_l_value_numeric\n"
                "P1,0,100.0,0.0,reported_numeric,reported_numeric,50.0,0.0\n"
                "P1,60,80.0,15.0,reported_numeric,reported_numeric,30.0,20.0\n"
                "P1,180,,,source_blank,source_blank,20.0,30.0\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "allow_optional_dtg_status|status|blank|Nonfinite|numeric"):
                _perfusion_io.load_mandelbrot_perfusion_csv(
                    mb_opt_status, require_antipyrine=True, allow_optional_dtg_status=False
                )
            mb_ok_decoupled = _perfusion_io.load_mandelbrot_perfusion_csv(
                mb_opt_status, require_antipyrine=False, allow_optional_dtg_status=True
            )
            self.assertEqual(len(mb_ok_decoupled.series), 1)

            # Minimal 6-column Mandelbrot CSV (omitting status columns) succeeds under
            # require_antipyrine=True, allow_optional_dtg_status=False, while present status
            # columns with invalid/blank/optional values still fail closed.
            mb_6col = td_path / "mb_6col.csv"
            mb_6col.write_text(
                "perfusion_label,measurement_time_min_numeric,dtg_maternal_ng_ml_value_numeric,"
                "dtg_fetal_ng_ml_value_numeric,antipyrine_maternal_mg_l_value_numeric,"
                "antipyrine_fetal_mg_l_value_numeric\n"
                "P1,0,100.0,0.0,50.0,0.0\n"
                "P1,60,80.0,15.0,30.0,20.0\n"
                "P1,180,60.0,25.0,20.0,30.0\n",
                encoding="utf-8",
            )
            mb_6col_data = _perfusion_io.load_mandelbrot_perfusion_csv(
                mb_6col, require_antipyrine=True, allow_optional_dtg_status=False
            )
            self.assertEqual(len(mb_6col_data.series), 1)

            for bad_status in ("source_blank", ""):
                with self.subTest(bad_status=bad_status):
                    mb_bad_status = td_path / f"mb_bad_status_{bad_status or 'empty'}.csv"
                    mb_bad_status.write_text(
                        "perfusion_label,measurement_time_min_numeric,dtg_maternal_ng_ml_value_numeric,"
                        "dtg_fetal_ng_ml_value_numeric,dtg_maternal_ng_ml_measurement_status,"
                        "dtg_fetal_ng_ml_measurement_status,"
                        "antipyrine_maternal_mg_l_value_numeric,antipyrine_fetal_mg_l_value_numeric\n"
                        f"P1,0,100.0,0.0,{bad_status},reported_numeric,50.0,0.0\n",
                        encoding="utf-8",
                    )
                    with self.assertRaises(InputError):
                        _perfusion_io.load_mandelbrot_perfusion_csv(
                            mb_bad_status, require_antipyrine=True, allow_optional_dtg_status=False
                        )

            mb_empty = td_path / "mb_empty.csv"
            mb_empty.write_text(
                "perfusion_label,measurement_time_min_numeric,dtg_maternal_ng_ml_value_numeric,"
                "dtg_fetal_ng_ml_value_numeric,dtg_maternal_ng_ml_measurement_status,"
                "dtg_fetal_ng_ml_measurement_status\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "has no data rows|no placenta series"):
                _perfusion_io.load_mandelbrot_perfusion_csv(mb_empty, allow_optional_dtg_status=True)

            # Eliesen loader requires >= 3 numeric system-control points and >= 1 placenta_perfusion series
            el_2ctrl = td_path / "el_2ctrl.csv"
            el_2ctrl.write_text(
                "perfusion_label,unit_role,compartment,measurement_time,value_numeric,measurement_status\n"
                "Ctrl,no_placenta_system_control,maternal,0,100.0,reported_numeric\n"
                "Ctrl,no_placenta_system_control,maternal,60,95.0,reported_numeric\n"
                "P1,placenta_perfusion,maternal,0,100.0,reported_numeric\n"
                "P1,placenta_perfusion,fetal,0,0.0,reported_numeric\n"
                "P1,placenta_perfusion,maternal,60,70.0,reported_numeric\n"
                "P1,placenta_perfusion,fetal,60,20.0,reported_numeric\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "Insufficient numeric no-placenta system-control points"):
                _perfusion_io.load_eliesen_perfusion_csv(el_2ctrl)

            el_noseries = td_path / "el_noseries.csv"
            el_noseries.write_text(
                "perfusion_label,unit_role,compartment,measurement_time,value_numeric,measurement_status\n"
                "Ctrl,no_placenta_system_control,maternal,0,100.0,reported_numeric\n"
                "Ctrl,no_placenta_system_control,maternal,30,98.0,reported_numeric\n"
                "Ctrl,no_placenta_system_control,maternal,60,95.0,reported_numeric\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "no placenta_perfusion series"):
                _perfusion_io.load_eliesen_perfusion_csv(el_noseries)

            # Duplicate timestamp rejected
            dup_path = td_path / "math_dup.csv"
            dup_path.write_text(
                _math_csv([("1", "none")], extra_rows="Cortisol,maternal,10,1,none,within_source_reported_ok_duration,99.0"),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "Duplicate timestamp"):
                _perfusion_io.load_mathiesen_perfusion_csv(dup_path)

            # Conflicting antagonist rejected
            conf_path = td_path / "math_conf.csv"
            conf_path.write_text(
                _math_csv([("1", "none")], extra_rows="Cortisol,maternal,50,1,carbenoxolone,within_source_reported_ok_duration,99.0"),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "Conflicting antagonist"):
                _perfusion_io.load_mathiesen_perfusion_csv(conf_path)

            # MAX_SERIES & MAX_TIMEPOINTS_PER_SERIES enforced
            with mock.patch.object(_perfusion_io, "MAX_SERIES", 2):
                with self.assertRaisesRegex(InputError, "maximum runs"):
                    _perfusion_io.load_mathiesen_perfusion_csv(valid_path)
            with mock.patch.object(_perfusion_io, "MAX_TIMEPOINTS_PER_SERIES", 4):
                with self.assertRaisesRegex(InputError, "maximum timepoints"):
                    _perfusion_io.load_mathiesen_perfusion_csv(valid_path)

            # Zero valid runs survive (< 5 paired timepoints) raises InputError
            empty_path = td_path / "math_zero_valid.csv"
            empty_path.write_text(
                "analyte,compartment,time_min,perfusion_id,antagonist,window_status,value_nM\n"
                "Cortisol,maternal,0,1,none,within_source_reported_ok_duration,100.0\n"
                "Cortisol,fetal,0,1,none,within_source_reported_ok_duration,10.0\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "zero valid"):
                _perfusion_io.load_mathiesen_perfusion_csv(empty_path)

    def test_stats_large_df_normal_limit_and_davenport_high_beta_ulp_floor(self) -> None:
        from wombmodels.physics import reaction_diffusion as rd

        expected_p = math.erfc(2.0 / math.sqrt(2.0))
        for df, tol in (
            (9.99e11, 1e-11),
            (1e10, 1e-7),
            (1e12, 1e-10),
            (1e14, 1e-10),
            (1e16, 1e-10),
        ):
            with self.subTest(df=df):
                p_val = _stats.two_tailed_t_pvalue(2.0, df)
                self.assertLess(abs(p_val - expected_p), tol)

        # Continuity across Stirling crossover at a = 100 (df = 200) and asymptotic crossover at df = 1e8
        p_below = _stats.two_tailed_t_pvalue(2.0, 200.0 - 1e-9)
        p_exact = _stats.two_tailed_t_pvalue(2.0, 200.0)
        p_above = _stats.two_tailed_t_pvalue(2.0, 200.0 + 1e-9)
        self.assertLess(abs(p_below - p_exact), 1e-13)
        self.assertLess(abs(p_above - p_exact), 1e-13)

        p_1e8_below = _stats.two_tailed_t_pvalue(2.0, 1e8 - 1.0)
        p_1e8_exact = _stats.two_tailed_t_pvalue(2.0, 1e8)
        p_1e8_above = _stats.two_tailed_t_pvalue(2.0, 1e8 + 1.0)
        self.assertLess(abs(p_1e8_below - p_1e8_exact), 1e-9)
        self.assertLess(abs(p_1e8_above - p_1e8_exact), 1e-12)

        # High-tail relative continuity across df=1e8 (verifying exact Fisher tail polynomials g2/g3)
        for t_tail in (10.0, 20.0, 30.0, 35.0):
            with self.subTest(t_tail=t_tail):
                p_lo = _stats.two_tailed_t_pvalue(t_tail, 1e8 - 1.0)
                p_hi = _stats.two_tailed_t_pvalue(t_tail, 1e8)
                self.assertGreater(p_lo, 0.0)
                self.assertGreater(p_hi, 0.0)
                self.assertLess(abs(p_hi - p_lo) / p_lo, 1e-8)
        p_t45 = _stats.two_tailed_t_pvalue(45.0, 1e9)
        self.assertTrue(math.isfinite(p_t45) and 0.0 <= p_t45 < 1e-100)
        p_huge_t = _stats.two_tailed_t_pvalue(1e150, 1e9)
        self.assertEqual(p_huge_t, 0.0)

        # Complemented-branch precision at t = 1.0, df = 9.99e7 (catches one_minus_x=x cancellation)
        phi_1 = math.exp(-0.5) / math.sqrt(2.0 * math.pi)
        ref_1 = math.erfc(1.0 / math.sqrt(2.0)) + 2.0 * phi_1 * (0.5 / 9.99e7)
        self.assertLess(abs(_stats.two_tailed_t_pvalue(1.0, 9.99e7) - ref_1), 1e-13)

        ph_hi, hco3_hi = _fitting.solve_davenport_buffer_ph(1.2, 24.0, 7.4, 1e6)
        self.assertTrue(math.isfinite(ph_hi) and 1.0 <= ph_hi <= 13.0)
        self.assertTrue(math.isfinite(hco3_hi) and hco3_hi >= 0.0)
        resid_hi = abs(hco3_hi + 1e6 * (ph_hi - 7.4) - 24.0)
        self.assertLess(resid_hi, 1e-7)

        # Public solve_davenport_buffer_ph has no validate bypass and matches _solve_davenport_buffer_ph_core
        self.assertNotIn("validate", inspect.signature(_fitting.solve_davenport_buffer_ph).parameters)
        for c_co2, target, ph_b, beta in (
            (1e-8, 1e-7, 7.4, 1e-6),
            (1.2, 24.0, 7.4, 25.0),
            (10.0, 30.0, 7.4, 1e4),
        ):
            with self.subTest(c_co2=c_co2, beta=beta):
                ph_val, hco3_val = _fitting.solve_davenport_buffer_ph(c_co2, target, ph_b, beta)
                ph_fast, hco3_fast = _fitting._solve_davenport_buffer_ph_core(c_co2, target, ph_b, beta, 6.10)
                self.assertEqual(ph_val, ph_fast)
                self.assertEqual(hco3_val, hco3_fast)
                ph_rd, resid_rd = rd.solve_davenport_ph(
                    c_co2, 0.0, hco3_bath_mM=target, ph_bath=ph_b, beta_nb_mM_per_pH=beta
                )
                self.assertAlmostEqual(ph_rd, ph_val, places=13)
                self.assertLessEqual(resid_rd, 1e-12 * max(1.0, abs(target), beta * 100.0))

        # Unbounded root contract preserved in reaction_diffusion.solve_davenport_ph
        for c_co2_u, dlac_u, beta_u in (
            (1.2, 24.0, 1.0),
            (1.2, 20.0, 2.0),
            (0.0, -200.0, 20.0),
            (1.2, -1e6, 20.0),
        ):
            with self.subTest(unbounded_c_co2=c_co2_u, dlac=dlac_u, beta=beta_u):
                ph_u, resid_u = rd.solve_davenport_ph(c_co2_u, dlac_u, beta_nb_mM_per_pH=beta_u)
                self.assertTrue(math.isfinite(ph_u))
                self.assertLessEqual(resid_u, 1e-9 * max(1.0, abs(rd.DEFAULT_HCO3_BATH_MM - dlac_u)))
        ph_zero_unbounded, resid_zero_unbounded = rd.solve_davenport_ph(0.0, -200.0, beta_nb_mM_per_pH=20.0)
        self.assertGreater(ph_zero_unbounded, 13.0)
        self.assertLessEqual(resid_zero_unbounded, 1e-10)

    def test_csv_rejects_malformed_quoting_but_preserves_valid_multiline_values(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "values.csv"
            for raw in (b'id,label\n1,"unfinished\n', b'id,label\n1,"closed"extra\n'):
                with self.subTest(raw=raw):
                    path.write_bytes(raw)
                    with self.assertRaisesRegex(InputError, "Malformed CSV syntax"):
                        _io.read_bounded_csv_rows(path, "values", {"id"})
            raw = b'id,label\r\n1,"first\r\nsecond ""quoted"""\r\n'
            path.write_bytes(raw)
            observed, rows = _io.read_bounded_csv_rows(path, "values", {"id", "label"})
            self.assertEqual(observed, raw)
            self.assertEqual(rows, [{"id": "1", "label": 'first\r\nsecond "quoted"'}])

    def test_csv_column_cap_projection_formula_neutralization_and_shallow_artifacts_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)

            # 1. Pre-row MAX_CSV_COLS cap rejects wide header even with 0 data rows
            too_wide_cols = [f"c{i}" for i in range(_io.MAX_CSV_COLS + 1)]
            too_wide = tmp / "too_wide.csv"
            too_wide.write_text(",".join(too_wide_cols) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(InputError, "maximum column limit"):
                _io.read_bounded_csv_rows(too_wide, "too_wide", {"c0"})

            # 1b. Data row exceeding MAX_CSV_COLS rejected fail-closed even with narrow header
            wide_row_csv = tmp / "wide_data_row.csv"
            wide_row_csv.write_text(
                "c0,c1\n" + ",".join(["1"] * (_io.MAX_CSV_COLS + 1)) + "\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(InputError, "row 2 exceeds maximum column limit"):
                _io.read_bounded_csv_rows(wide_row_csv, "wide_data_row", {"c0"})

            # 2. Wide CSV within MAX_CSV_COLS projects rows strictly to required_cols & optional_cols
            wide_ok = tmp / "wide_ok.csv"
            wide_ok.write_text(
                "c0,c1,c2,c3,c4\n10,ignore1,20,ignore3,30\n",
                encoding="utf-8",
            )
            _, rows = _io.read_bounded_csv_rows(wide_ok, "wide_ok", {"c0", "c2"})
            self.assertEqual(rows, [{"c0": "10", "c2": "20"}])
            _, rows_opt = _io.read_bounded_csv_rows(
                wide_ok, "wide_ok", {"c0"}, optional_cols={"c2", "missing_opt"}
            )
            self.assertEqual(rows_opt, [{"c0": "10", "c2": "20"}])

            trunc_wide = tmp / "trunc_wide.csv"
            trunc_wide.write_text("c0,c1,c2\n10,20\n", encoding="utf-8")
            with self.assertRaisesRegex(InputError, "Truncated CSV row"):
                _io.read_bounded_csv_rows(trunc_wide, "trunc_wide", {"c0", "c2"})
            with self.assertRaisesRegex(InputError, "Truncated CSV row"):
                _io.read_bounded_csv_rows(trunc_wide, "trunc_wide", {"c0"}, optional_cols={"c2"})

            dup_req = tmp / "dup_req.csv"
            dup_req.write_text("c0,c0,c1\n1,2,3\n", encoding="utf-8")
            with self.assertRaisesRegex(InputError, "duplicate required column"):
                _io.read_bounded_csv_rows(dup_req, "dup_req", {"c0"})
            dup_opt = tmp / "dup_opt.csv"
            dup_opt.write_text("c0,opt,opt\n1,2,3\n", encoding="utf-8")
            with self.assertRaisesRegex(InputError, "duplicate optional column"):
                _io.read_bounded_csv_rows(dup_opt, "dup_opt", {"c0"}, optional_cols={"opt"})

            # 3. neutralize_csv_formula handles leading \n, \v, \f, and whitespace combinations
            for payload in ("\n=CMD", "\n+1", " \t\r\n=SUM(A1)", "\t@foo", "\r-bar", "\v=1+1", "\f+CMD"):
                with self.subTest(formula_payload=repr(payload)):
                    self.assertEqual(_io.neutralize_csv_formula(payload), "'" + payload)

            # 3b. parse_finite_float rejects bool inputs fail-closed
            for bool_val in (True, False):
                with self.assertRaises(InputError):
                    _io.parse_finite_float(bool_val, "test")

            # 4. Shallow __file__ guard in is_under_artifacts_dir never raises IndexError
            with mock.patch.object(_io, "__file__", "/_io.py"):
                self.assertFalse(_io.is_under_artifacts_dir(Path("/foo.csv"), repo_root=Path(".")))
                self.assertTrue(_io.is_under_artifacts_dir(Path("/artifacts/foo.csv"), repo_root=Path(".")))

            # 5. Windows backslash JSON-escaped path leak check self-test
            win_path = Path(r"C:\Users\dev\repo")
            leaked_json = json.dumps({"p": str(win_path)}).encode("utf-8")
            with self.assertRaises(AssertionError):
                _assert_no_host_path_leak(self, leaked_json, win_path, label="win_escape_probe")


if __name__ == "__main__":
    unittest.main()
