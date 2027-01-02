from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wombmodels.artifacts import InputError, decode_json, json_bytes, read_json, reproduction_plan, sha256
from wombmodels.bundle_verification import (
    KNOWN_BUNDLE_KINDS,
    MAX_FILES,
    _legacy_pre_wave_d_gate_message,
    _preview_sequence,
    _preview_text,
    _preview_value,
    main as receipt_main,
    verification_receipt,
    verification_receipt_bytes,
    verify_bundle,
)
from wombmodels.cli import main
from wombmodels.exchange import simulate
from wombmodels.identifiability import analyze
from wombmodels.observations import observation_report

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SOURCE = Path(__file__).resolve().parents[1] / "src" / "wombmodels"

try:
    from tests.host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak
except ModuleNotFoundError:
    from host_path_helpers import assert_no_host_path_leak as _assert_no_host_path_leak


class BundleVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.simulation = self.root / "sim"
        simulate(EXAMPLES / "exchange_fixture.json", self.simulation)
        self.bundle = self.root / "ident"
        analyze(EXAMPLES / "exchange_fixture.json", self.simulation / "trajectory.csv", self.bundle)

    def receipt(self, bundle: Path) -> dict:
        return json.loads((bundle / "receipt.json").read_text(encoding="utf-8"))

    def test_published_bundle_verifies_and_separates_statuses(self):
        report = verify_bundle(self.bundle, strict=True)
        self.assertTrue(report["bytes_verified"], report["errors"])
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["warnings"], [])
        self.assertEqual(report["ancestry_resolved"], "resolved")
        self.assertEqual(report["scientific_review"], "not_established_by_this_tool")
        self.assertEqual(report["reproduction"], "not_attempted")
        self.assertEqual(report["inventory"]["declared_outputs"], report["inventory"]["verified_outputs"])
        self.assertEqual(report["declared_dependencies"], ["python>=3.10 standard library only"])
        self.assertIn("identifiability/1", report["rerun_command"])

    def test_every_bundle_carries_a_reproduction_plan_without_absolute_paths(self):
        for bundle in (self.simulation, self.bundle):
            with self.subTest(bundle=bundle.name):
                plan = json.loads((bundle / "reproduction_plan.json").read_text(encoding="utf-8"))
                self.assertEqual(plan["schema_version"], 1)
                self.assertEqual(plan["declared_dependencies"], ["python>=3.10 standard library only"])
                self.assertTrue("wombmodels" in plan["command"] or plan["command"].startswith("python -I -B "))
                self.assertIn("reproduction_plan.json", plan["expected_outputs"])
                self.assertTrue(plan["limits"])
                encoded = json.dumps(plan)
                _assert_no_host_path_leak(
                    self, encoded.encode("utf-8"), self.root, EXAMPLES, label=bundle.name
                )
                entry = self.receipt(bundle)["outputs"]["reproduction_plan.json"]
                raw = (bundle / "reproduction_plan.json").read_bytes()
                self.assertEqual(entry["sha256"], sha256(raw))
                self.assertEqual(entry["size_bytes"], len(raw))

    def test_parent_receipt_travels_with_the_bundle_and_resolves_ancestry(self):
        parent = json.loads((self.bundle / "source_receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(parent["bundle_kind"], "synthetic_exchange_software_fixture")
        metadata = self.receipt(self.bundle)["metadata"]
        self.assertEqual(metadata["parent_receipt_file"], "source_receipt.json")
        self.assertEqual(metadata["parent_receipt_sha256"],
                         sha256((self.bundle / "source_receipt.json").read_bytes()))
        self.assertEqual(metadata["parent_receipt_sha256"],
                         sha256((self.simulation / "receipt.json").read_bytes()))

    def test_relocated_bundle_verifies_after_the_source_directory_is_gone(self):
        moved = self.root / "relocated" / "renamed-bundle"
        moved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(self.bundle, moved)
        shutil.rmtree(self.simulation)
        shutil.rmtree(self.bundle)
        report = verify_bundle(moved, strict=True)
        self.assertTrue(report["bytes_verified"], report["errors"])
        self.assertEqual(report["ancestry_resolved"], "resolved")
        self.assertEqual(report["bundle"], "renamed-bundle")

    def test_verification_never_executes_the_rerun_harness(self):
        with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
            report = verify_bundle(self.bundle, strict=True)
        self.assertTrue(report["bytes_verified"], report["errors"])
        self.assertEqual(report["reproduction"], "not_attempted")
        execute.assert_not_called()

    def test_changed_output_bytes_fail_with_the_offending_name(self):
        target = self.bundle / "observability_report.json"
        target.write_bytes(target.read_bytes() + b"\n")
        report = verify_bundle(self.bundle)
        self.assertFalse(report["bytes_verified"])
        self.assertTrue(any("observability_report.json" in error and "receipt hash" in error
                            for error in report["errors"]), report["errors"])

    def test_missing_declared_output_is_reported(self):
        (self.bundle / "interval_design.csv").unlink()
        report = verify_bundle(self.bundle)
        self.assertFalse(report["bytes_verified"])
        self.assertIn("declared output is missing from the bundle: interval_design.csv", report["errors"])

    def test_reproduction_metadata_is_omitted_for_unverified_plan_bytes(self):
        target = self.bundle / "reproduction_plan.json"
        target.write_bytes(b'{"command":"unverified","declared_dependencies":["unverified"]}')
        report = verify_bundle(self.bundle)
        self.assertFalse(report["bytes_verified"])
        self.assertIsNone(report["rerun_command"])
        self.assertIsNone(report["declared_dependencies"])
        destination = self.root / "changed-plan-verification.json"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["verify-bundle", "--bundle", str(self.bundle),
                                   "--receipt-out", str(destination)]), 1)
        published = json.loads(destination.read_bytes())
        self.assertIsNone(published["verification"]["rerun_command"])
        self.assertIsNone(published["verification"]["declared_dependencies"])

        receipt = self.receipt(self.bundle)
        del receipt["outputs"]["reproduction_plan.json"]
        (self.bundle / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        report = verify_bundle(self.bundle)
        self.assertTrue(report["bytes_verified"], report["errors"])
        self.assertIn("reproduction_plan.json", report["inventory"]["undeclared_files"])
        self.assertIsNone(report["rerun_command"])
        self.assertIsNone(report["declared_dependencies"])
        destination = self.root / "undeclared-plan-verification.json"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["verify-bundle", "--bundle", str(self.bundle),
                                   "--receipt-out", str(destination)]), 0)
        published = json.loads(destination.read_bytes())
        self.assertIsNone(published["verification"]["rerun_command"])
        self.assertIsNone(published["verification"]["declared_dependencies"])

    def test_malformed_reproduction_plan_fails_even_when_its_bytes_match(self):
        target = self.bundle / "reproduction_plan.json"
        for raw in (b"[]\n", br'{"command":"\ud800"}'):
            with self.subTest(raw=raw):
                target.write_bytes(raw)
                receipt = self.receipt(self.bundle)
                receipt["outputs"][target.name] = {"sha256": sha256(raw), "size_bytes": len(raw)}
                (self.bundle / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
                report = verify_bundle(self.bundle)
                self.assertFalse(report["bytes_verified"])
                self.assertIn("reproduction_plan.json is not readable bounded JSON", report["errors"])
                self.assertIsNone(report["rerun_command"])

    def test_removed_parent_receipt_leaves_ancestry_unresolved(self):
        (self.bundle / "source_receipt.json").unlink()
        report = verify_bundle(self.bundle)
        self.assertFalse(report["bytes_verified"])
        self.assertEqual(report["ancestry_resolved"], "unresolved")

    def test_swapped_parent_receipt_is_detected(self):
        other = self.root / "sim-two"
        simulate(EXAMPLES / "exchange_fixture.json", other)
        (self.bundle / "source_receipt.json").write_bytes(
            (other / "receipt.json").read_bytes() + b"\n")
        report = verify_bundle(self.bundle)
        self.assertFalse(report["bytes_verified"])
        self.assertEqual(report["ancestry_resolved"], "unresolved")
        self.assertTrue(any("parent receipt" in error for error in report["errors"]), report["errors"])

    def test_parent_requires_consistent_metadata_and_output_inventory(self):
        receipt = self.receipt(self.bundle)
        parent_name = receipt["metadata"]["parent_receipt_file"]
        parent_output = receipt["outputs"][parent_name].copy()
        for changed in ({"sha256": "0" * 64}, {"size_bytes": parent_output["size_bytes"] + 1}):
            with self.subTest(changed=changed):
                receipt["outputs"][parent_name] = {**parent_output, **changed}
                (self.bundle / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
                report = verify_bundle(self.bundle)
                self.assertEqual(report["ancestry_resolved"], "unresolved")
                self.assertFalse(report["bytes_verified"])
                self.assertTrue(any("parent receipt" in error for error in report["errors"]))

    def test_other_file_failure_preserves_consistent_parent_ancestry(self):
        (self.bundle / "REPORT.md").write_bytes(b"changed report")
        report = verify_bundle(self.bundle)
        self.assertFalse(report["bytes_verified"])
        self.assertEqual(report["ancestry_resolved"], "resolved")

    def test_bundle_without_a_declared_parent_reports_no_parent(self):
        report = verify_bundle(self.simulation, strict=True)
        self.assertTrue(report["bytes_verified"], report["errors"])
        self.assertEqual(report["ancestry_resolved"], "no_parent_declared")

    def test_observation_intake_limits_do_not_claim_source_values_are_dimensionless(self):
        bundle = self.root / "observation-intake"
        observation_report(EXAMPLES / "observation_intake_fixture.json", bundle)
        report = verify_bundle(bundle, strict=True)
        self.assertTrue(report["bytes_verified"], report["errors"])
        self.assertFalse(any("Every fixture value" in item for item in report["limits"]))
        self.assertTrue(any("source transcription" in item for item in report["limits"]))

    def test_undeclared_file_is_a_warning_and_a_strict_failure(self):
        (self.bundle / "notes.txt").write_text("a reviewer left this behind\n", encoding="utf-8")
        lenient = verify_bundle(self.bundle)
        self.assertTrue(lenient["bytes_verified"], lenient["errors"])
        self.assertEqual(lenient["inventory"]["undeclared_files"], ["notes.txt"])
        self.assertTrue(any("does not declare" in warning for warning in lenient["warnings"]))
        self.assertFalse(verify_bundle(self.bundle, strict=True)["bytes_verified"])

    def test_inventory_scan_limit_fails_in_both_modes(self):
        limit = len(list(self.bundle.iterdir()))
        with mock.patch("wombmodels.bundle_verification._MAX_DIRECTORY_ENTRIES", limit):
            self.assertTrue(verify_bundle(self.bundle, strict=True)["bytes_verified"])
            (self.bundle / "review.txt").write_text("local notes\n", encoding="utf-8")
            for strict in (False, True):
                with self.subTest(strict=strict):
                    with mock.patch("wombmodels.bundle_verification._hash_bundle_output_stream") as hash_file:
                        result = verify_bundle(self.bundle, strict=strict)
                    hash_file.assert_not_called()
                    self.assertFalse(result["bytes_verified"])
                    self.assertIn(f"bundle directory exceeds the {limit} entry limit", result["errors"])
                    self.assertEqual(result["inventory"]["verified_outputs"], 0)
                    self.assertEqual(result["ancestry_resolved"], "unresolved")

    def test_uninspectable_inventory_entry_is_reported_without_raising(self):
        class Entry:
            def __init__(self, path: Path, *, fail: bool = False):
                self.name = path.name
                self._path = path
                self._fail = fail

            def is_file(self, *, follow_symlinks: bool = True) -> bool:
                if self._fail:
                    raise PermissionError("simulated uninspectable entry")
                return self._path.is_file()

        class Scan:
            def __init__(self, entries):
                self._entries = entries

            def __enter__(self):
                return iter(self._entries)

            def __exit__(self, *exc_info):
                return False

        entries = [Entry(path) for path in self.bundle.iterdir()]
        entries.append(Entry(self.bundle / "vanished", fail=True))
        with mock.patch("wombmodels.bundle_verification.os.scandir", return_value=Scan(entries)):
            lenient = verify_bundle(self.bundle)
            strict = verify_bundle(self.bundle, strict=True)
        self.assertTrue(lenient["bytes_verified"], lenient["errors"])
        self.assertEqual(lenient["inventory"]["undeclared_other_entries"], ["vanished"])
        self.assertTrue(any("does not declare: vanished" in warning
                            for warning in lenient["warnings"]), lenient["warnings"])
        self.assertFalse(strict["bytes_verified"])
        self.assertEqual(strict["inventory"]["undeclared_other_entries"], ["vanished"])
        self.assertTrue(any("does not declare: vanished" in error
                            for error in strict["errors"]), strict["errors"])

    def test_undecodable_filename_is_replaced_in_json_safe_report(self):
        raw_name = b"non-utf8-\xff.txt"
        try:
            with open(os.path.join(os.fsencode(self.bundle), raw_name), "wb") as stream:
                stream.write(b"x")
        except (OSError, ValueError, UnicodeError):
            self.skipTest("this platform does not permit non-UTF-8 filenames")
        for strict in (False, True):
            with self.subTest(strict=strict):
                report = verify_bundle(self.bundle, strict=strict)
                self.assertEqual(report["inventory"]["undeclared_files"], ["non-utf8-\ufffd.txt"])
                self.assertEqual(report["bytes_verified"], not strict)
                self.assertEqual(decode_json(json_bytes(report)), report)
                published = decode_json(verification_receipt_bytes({"verification": report}))
                self.assertEqual(published["verification"], report)

    def test_strict_inventory_reports_undeclared_directory(self):
        (self.bundle / "unlisted").mkdir()
        lenient = verify_bundle(self.bundle)
        self.assertTrue(lenient["bytes_verified"])
        self.assertEqual(lenient["inventory"]["undeclared_other_entries"], ["unlisted"])
        self.assertFalse(verify_bundle(self.bundle, strict=True)["bytes_verified"])

    def test_strict_inventory_reports_undeclared_broken_symlink(self):
        try:
            (self.bundle / "unlisted-link").symlink_to(self.root / "absent")
        except (OSError, NotImplementedError):
            self.skipTest("this platform does not permit creating test symlinks")
        report = verify_bundle(self.bundle, strict=True)
        self.assertFalse(report["bytes_verified"])
        self.assertEqual(report["inventory"]["undeclared_other_entries"], ["unlisted-link"])

    def test_symlinked_output_is_rejected(self):
        target = self.bundle / "observability_report.json"
        payload = target.read_bytes()
        decoy = self.root / "outside.json"
        decoy.write_bytes(payload)
        target.unlink()
        try:
            target.symlink_to(decoy)
        except (OSError, NotImplementedError):
            self.skipTest("this platform does not permit creating test symlinks")
        report = verify_bundle(self.bundle)
        self.assertFalse(report["bytes_verified"])
        self.assertTrue(any("symlink" in error for error in report["errors"]), report["errors"])

    def test_corrupt_and_absent_receipts_raise_actionable_errors(self):
        with self.assertRaisesRegex(InputError, "does not exist"):
            verify_bundle(self.root / "not-a-bundle")
        empty = self.root / "empty"
        empty.mkdir()
        with self.assertRaisesRegex(InputError, "no receipt.json"):
            verify_bundle(empty)
        (self.bundle / "receipt.json").write_bytes(b"{not json")
        with self.assertRaisesRegex(InputError, "not readable bounded JSON"):
            verify_bundle(self.bundle)

    def test_receipt_structure_is_checked_without_a_schema_library(self):
        receipt = self.receipt(self.bundle)
        receipt["outputs"]["observability_report.json"]["sha256"] = "short"
        del receipt["implementation_sha256"]
        (self.bundle / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        report = verify_bundle(self.bundle)
        self.assertFalse(report["bytes_verified"])
        self.assertIn("receipt implementation_sha256 must record the publishing implementation", report["errors"])
        self.assertTrue(any("64-character sha256" in error for error in report["errors"]))

    def test_receipt_rejects_malformed_provenance_even_when_files_match(self):
        original = self.receipt(self.bundle)
        for field, value in (("schema_version", True), ("schema_version", 1.0),
                             ("bundle_kind", []), ("input_sha256", "z" * 64),
                             ("implementation_sha256", {"source.py": None})):
            with self.subTest(field=field, value=value):
                receipt = {**original, field: value}
                (self.bundle / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
                report = verify_bundle(self.bundle)
                self.assertFalse(report["bytes_verified"])
                self.assertTrue(any(field in error for error in report["errors"]))

    def test_verified_output_count_requires_matching_integer_size_and_digest(self):
        receipt = self.receipt(self.bundle)
        target = self.bundle / "REPORT.md"
        target.write_bytes(b"x")
        receipt["outputs"]["REPORT.md"]["sha256"] = sha256(b"x")
        for size in (True, 1.0, 2, 1):
            with self.subTest(size=repr(size)):
                receipt["outputs"]["REPORT.md"]["size_bytes"] = size
                (self.bundle / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
                report = verify_bundle(self.bundle)
                valid = type(size) is int and size == 1
                self.assertEqual(report["bytes_verified"], valid)
                self.assertEqual(report["files"]["REPORT.md"]["size_match"], valid)
                self.assertEqual(report["inventory"]["verified_outputs"],
                                 len(receipt["outputs"]) - (0 if valid else 1))

    def test_unknown_bundle_kind_warns_and_fails_strictly(self):
        receipt = self.receipt(self.bundle)
        receipt["bundle_kind"] = "speculative_human_gestation_prediction"
        (self.bundle / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        lenient = verify_bundle(self.bundle)
        self.assertTrue(any("does not publish" in warning for warning in lenient["warnings"]))
        self.assertFalse(verify_bundle(self.bundle, strict=True)["bytes_verified"])

    def test_cli_reports_exit_status_for_pass_and_fail(self):
        self.assertEqual(main(["verify-bundle", "--bundle", str(self.bundle), "--strict"]), 0)
        (self.bundle / "REPORT.md").write_text("edited after publication\n", encoding="utf-8")
        self.assertEqual(main(["verify-bundle", "--bundle", str(self.bundle)]), 1)


class PublishedKindCoverageTests(unittest.TestCase):
    """The strict verifier and reproduction plans must keep pace with what the package publishes."""

    @staticmethod
    def published_kinds():
        """Map each literal publish_bundle(kind=...) to its module and whether the module writes its own plan."""
        kinds = {}
        py_paths = sorted(
            (
                path
                for path in SOURCE.rglob("*.py")
                if path.is_file() and "__pycache__" not in path.relative_to(SOURCE).parts
            ),
            key=lambda path: path.relative_to(SOURCE).as_posix(),
        )
        for path in py_paths:
            rel_name = path.relative_to(SOURCE).as_posix()
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(path))
            module_constants: dict[str, str] = {}
            for stmt in tree.body:
                if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                    for target in stmt.targets:
                        if isinstance(target, ast.Name):
                            module_constants[target.id] = stmt.value.value
                elif (
                    isinstance(stmt, ast.AnnAssign)
                    and isinstance(stmt.target, ast.Name)
                    and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, str)
                ):
                    module_constants[stmt.target.id] = stmt.value.value
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or getattr(node.func, "id", getattr(node.func, "attr", "")) != "publish_bundle":
                    continue
                for keyword in node.keywords:
                    if keyword.arg != "kind":
                        continue
                    if isinstance(keyword.value, ast.Constant) and isinstance(keyword.value.value, str):
                        kinds[keyword.value.value] = (rel_name, "reproduction_plan.json" in text)
                    elif isinstance(keyword.value, ast.Name) and keyword.value.id in module_constants:
                        kinds[module_constants[keyword.value.id]] = (rel_name, "reproduction_plan.json" in text)
        return kinds

    def test_the_scan_finds_the_publishers(self):
        found = self.published_kinds()
        self.assertGreaterEqual(len(found), 25)
        self.assertIn("dimensional_placental_transport_benchmark", found)
        self.assertIn("dimensional_niche_relaxation_benchmark", found)

    def test_every_published_kind_is_known_to_the_strict_verifier(self):
        unknown = sorted(set(self.published_kinds()) - KNOWN_BUNDLE_KINDS)
        self.assertEqual(unknown, [], "strict verification would reject bundles the package publishes")

    def test_every_published_kind_records_a_rerun_command(self):
        for kind, (module, writes_own_plan) in sorted(self.published_kinds().items()):
            if writes_own_plan:
                continue
            with self.subTest(kind=kind):
                command = reproduction_plan(kind, {}, {})["command"]
                self.assertFalse(command.startswith("no recorded command template"),
                                 f"{module} publishes {kind} but artifacts.reproduction_plan has no command for it")


class VerificationReceiptTests(unittest.TestCase):
    def build_bundle(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        output = root / "summary.json"
        output.write_text('{"ok": true}', encoding="utf-8")
        receipt = {
            "schema_version": 1,
            "bundle_kind": "synthetic_exchange_software_fixture",
            "package_version": "0.0.0-test",
            "python_version": "3-test",
            "input_sha256": "0" * 64,
            "implementation_sha256": {"wombmodels/x.py": "1" * 64},
            "outputs": {"summary.json": {"sha256": sha256(output.read_bytes()),
                                          "size_bytes": output.stat().st_size}},
        }
        (root / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        return root

    def test_receipt_is_deterministic_and_embeds_the_report(self):
        root = self.build_bundle()
        first = verification_receipt(root, strict=True)
        second = verification_receipt(root, strict=True)
        self.assertEqual(first, second)
        self.assertEqual(first["schema"], "wombmodels-verification-receipt/1")
        self.assertTrue(first["verification"]["bytes_verified"])
        self.assertEqual(first["bundle_kind"], "synthetic_exchange_software_fixture")
        self.assertEqual(first["declared_output_count"], 1)
        self.assertEqual(first["verified_output_count"], 1)
        self.assertTrue(first["python_version"])
        self.assertTrue(first["strict"])

    def test_receipt_reads_one_verified_inventory(self):
        root = self.build_bundle()
        with mock.patch("wombmodels.bundle_verification.read_json", wraps=read_json) as reader:
            receipt = verification_receipt(root, strict=True)
        reader.assert_called_once_with(root / "receipt.json")
        self.assertEqual(receipt["declared_output_count"], 1)
        self.assertEqual(receipt["verified_output_count"], 1)
        self.assertEqual(receipt["declared_output_count"],
                         receipt["verification"]["inventory"]["declared_outputs"])
        self.assertEqual(receipt["verified_output_count"],
                         receipt["verification"]["inventory"]["verified_outputs"])

    def test_relocation_preserves_verification_but_not_location_metadata(self):
        root = self.build_bundle()
        first = verification_receipt(root, strict=True)
        with tempfile.TemporaryDirectory() as folder:
            moved = Path(folder) / root.name
            shutil.copytree(root, moved)
            second = verification_receipt(moved, strict=True)
        self.assertTrue(second["verification"]["bytes_verified"])
        self.assertNotEqual(first["directory"], second["directory"])
        self.assertEqual(first["verification"], second["verification"])
        self.assertEqual({key: value for key, value in first.items() if key != "directory"},
                         {key: value for key, value in second.items() if key != "directory"})

    def test_missing_output_lowers_the_verified_count(self):
        root = self.build_bundle()
        (root / "summary.json").unlink()
        receipt = verification_receipt(root)
        self.assertEqual(receipt["verified_output_count"], 0)
        self.assertFalse(receipt["verification"]["bytes_verified"])
        self.assertEqual(receipt["declared_output_count"], 1)

    def test_cli_writes_a_receipt_file(self):
        root = self.build_bundle()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "receipt-out.json"
            with mock.patch("sys.argv", ["prog", "--directory", str(root), "--json-out", str(target)]):
                self.assertEqual(receipt_main(), 0)
            written = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(written["schema"], "wombmodels-verification-receipt/1")
            self.assertEqual(written["declared_output_count"], 1)

    def test_cli_writes_failure_receipt_and_returns_failure_status(self):
        root = self.build_bundle()
        (root / "summary.json").unlink()
        target = root.parent / f"{root.name}-verification.json"
        self.addCleanup(target.unlink, missing_ok=True)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(receipt_main(["--directory", str(root), "--json-out", str(target)]), 1)
        self.assertFalse(json.loads(target.read_bytes())["verification"]["bytes_verified"])

    def test_cli_rejects_existing_output_and_paths_inside_the_bundle(self):
        root = self.build_bundle()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "existing.json"
            target.write_bytes(b"keep")
            for destination in (target, root / "unexpected.json"):
                with self.subTest(destination=destination), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as error:
                        receipt_main(["--directory", str(root), "--json-out", str(destination)])
                    self.assertEqual(error.exception.code, 2)
            self.assertEqual(target.read_bytes(), b"keep")
            self.assertFalse((root / "unexpected.json").exists())

    def test_cli_rejects_a_symlink_output_without_changing_its_target(self):
        root = self.build_bundle()
        with tempfile.TemporaryDirectory() as folder:
            referent = Path(folder) / "kept.json"
            referent.write_bytes(b"keep")
            destination = Path(folder) / "receipt-link.json"
            try:
                destination.symlink_to(referent)
            except (OSError, NotImplementedError):
                self.skipTest("this platform does not permit creating test symlinks")
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    receipt_main(["--directory", str(root), "--json-out", str(destination)])
            self.assertEqual(error.exception.code, 2)
            self.assertTrue(destination.is_symlink())
            self.assertEqual(referent.read_bytes(), b"keep")

    def test_invalid_destinations_are_rejected_before_bundle_verification(self):
        root = self.build_bundle()
        (root / "receipt.json").write_bytes(b"{not json")
        with tempfile.TemporaryDirectory() as folder:
            parent = Path(folder)
            existing = parent / "existing.json"
            existing.write_bytes(b"keep")
            file_parent = parent / "not-a-directory"
            file_parent.write_bytes(b"keep")
            real_parent = parent / "real-parent"
            real_parent.mkdir()
            symlink_parent = parent / "symlink-parent"
            symlink_destination = parent / "symlink-destination.json"
            try:
                symlink_parent.symlink_to(real_parent, target_is_directory=True)
                symlink_destination.symlink_to(existing)
            except (OSError, NotImplementedError):
                self.skipTest("this platform does not permit creating test symlinks")
            destinations = (
                existing,
                root / "internal.json",
                symlink_parent / "receipt.json",
                symlink_destination,
                file_parent / "receipt.json",
                parent / "missing-parent" / "receipt.json",
            )
            for destination in destinations:
                for label, entry_point, arguments in (
                    ("module", receipt_main,
                     ["--directory", str(root), "--json-out", str(destination)]),
                    ("supported", main,
                     ["verify-bundle", "--bundle", str(root), "--receipt-out", str(destination)]),
                ):
                    with (self.subTest(destination=destination, entry_point=label),
                          mock.patch("wombmodels.bundle_verification.verification_receipt") as verifier,
                          contextlib.redirect_stdout(io.StringIO()) as stdout,
                          contextlib.redirect_stderr(io.StringIO())):
                        with self.assertRaises(SystemExit) as error:
                            entry_point(arguments)
                        self.assertEqual(error.exception.code, 2)
                        verifier.assert_not_called()
                        self.assertEqual(stdout.getvalue(), "")
            self.assertEqual(existing.read_bytes(), b"keep")
            self.assertFalse((root / "internal.json").exists())

    def test_destination_race_remains_exclusive_after_verification(self):
        root = self.build_bundle()
        with tempfile.TemporaryDirectory() as folder:
            for label, entry_point, destination, arguments in (
                ("module", receipt_main, Path(folder) / "module.json", None),
                ("supported", main, Path(folder) / "supported.json", None),
            ):
                if label == "module":
                    arguments = ["--directory", str(root), "--json-out", str(destination)]
                else:
                    arguments = ["verify-bundle", "--bundle", str(root),
                                 "--receipt-out", str(destination)]
                with (self.subTest(entry_point=label),
                      mock.patch("wombmodels.bundle_verification.os.link",
                                 side_effect=FileExistsError("destination appeared")),
                      mock.patch("wombmodels.bundle_verification.verification_receipt",
                                 wraps=verification_receipt) as verifier,
                      contextlib.redirect_stdout(io.StringIO()) as stdout,
                      contextlib.redirect_stderr(io.StringIO())):
                    with self.assertRaises(SystemExit) as error:
                        entry_point(arguments)
                    self.assertEqual(error.exception.code, 2)
                    verifier.assert_called_once()
                    self.assertEqual(stdout.getvalue(), "")
                    self.assertFalse(destination.exists())

    def test_supported_cli_publishes_the_same_receipt_and_preserves_stdout(self):
        root = self.build_bundle()
        with tempfile.TemporaryDirectory() as folder:
            supported_target = Path(folder) / "supported.json"
            module_target = Path(folder) / "module.json"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                status = main(["verify-bundle", "--bundle", str(root), "--strict",
                               "--receipt-out", str(supported_target)])
            self.assertEqual(status, 0)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(receipt_main(["--directory", str(root), "--strict",
                                               "--json-out", str(module_target)]), 0)
            self.assertEqual(supported_target.read_bytes(), module_target.read_bytes())
            published = json.loads(supported_target.read_bytes())
            self.assertEqual(json.loads(stdout.getvalue()), published["verification"])
            self.assertTrue(published["verification"]["bytes_verified"])

    def test_supported_cli_publishes_integrity_failure_before_returning_one(self):
        root = self.build_bundle()
        (root / "summary.json").unlink()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "failed-verification.json"
            with contextlib.redirect_stdout(io.StringIO()):
                status = main(["verify-bundle", "--bundle", str(root),
                               "--receipt-out", str(target)])
            self.assertEqual(status, 1)
            published = json.loads(target.read_bytes())
            self.assertFalse(published["verification"]["bytes_verified"])
            self.assertEqual(published["verified_output_count"], 0)

    def test_supported_cli_rejects_existing_and_internal_receipt_destinations(self):
        root = self.build_bundle()
        with tempfile.TemporaryDirectory() as folder:
            existing = Path(folder) / "existing.json"
            existing.write_bytes(b"keep")
            internal = root / "verification.json"
            for destination in (existing, internal):
                with self.subTest(destination=destination), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as error:
                        main(["verify-bundle", "--bundle", str(root),
                              "--receipt-out", str(destination)])
                    self.assertEqual(error.exception.code, 2)
            self.assertEqual(existing.read_bytes(), b"keep")
            self.assertFalse(internal.exists())

    def test_supported_cli_rejects_symlink_receipt_destination(self):
        root = self.build_bundle()
        with tempfile.TemporaryDirectory() as folder:
            referent = Path(folder) / "kept.json"
            referent.write_bytes(b"keep")
            destination = Path(folder) / "receipt-link.json"
            try:
                destination.symlink_to(referent)
            except (OSError, NotImplementedError):
                self.skipTest("this platform does not permit creating test symlinks")
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main(["verify-bundle", "--bundle", str(root),
                          "--receipt-out", str(destination)])
            self.assertEqual(error.exception.code, 2)
            self.assertTrue(destination.is_symlink())
            self.assertEqual(referent.read_bytes(), b"keep")

    def test_pre_wave_d_placental_and_niche_bundles_warn_loose_and_fail_strict(self):
        legacy_impl = {"src/wombmodels/artifacts.py": "1" * 64}
        wave_d_impl = {
            "src/wombmodels/artifacts.py": "1" * 64,
            "src/wombmodels/engineering/ap_oxygenator.py": "2" * 64,
        }
        cases = (
            ("dimensional_placental_transport_benchmark", "placental_transport_report.json"),
            ("dimensional_niche_relaxation_benchmark", "niche_relaxation_report.json"),
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for kind, report_name in cases:
                with self.subTest(kind=kind):
                    bundle = root / f"legacy-{kind}"
                    bundle.mkdir()
                    report_raw = (json.dumps({"bundle_kind": kind}, sort_keys=True) + "\n").encode("utf-8")
                    (bundle / report_name).write_bytes(report_raw)
                    plan_raw = (json.dumps({"schema_version": 1, "bundle_kind": kind}) + "\n").encode("utf-8")
                    (bundle / "reproduction_plan.json").write_bytes(plan_raw)
                    receipt = {
                        "schema_version": 1,
                        "bundle_kind": kind,
                        "package_version": "0.1.0",
                        "python_version": "3.12.0",
                        "input_sha256": "0" * 64,
                        "implementation_sha256": dict(legacy_impl),
                        "outputs": {
                            report_name: {"sha256": sha256(report_raw), "size_bytes": len(report_raw)},
                            "reproduction_plan.json": {"sha256": sha256(plan_raw), "size_bytes": len(plan_raw)},
                        },
                        "metadata": {},
                    }
                    (bundle / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")

                    lenient = verify_bundle(bundle, strict=False)
                    self.assertTrue(lenient["bytes_verified"], lenient["errors"])
                    self.assertTrue(
                        any("predates Wave D" in w for w in lenient["warnings"]),
                        lenient["warnings"],
                    )
                    strict = verify_bundle(bundle, strict=True)
                    self.assertFalse(strict["bytes_verified"])
                    self.assertTrue(
                        any(
                            "predates Wave D" in e
                            and "--strict requires Wave D published verification gates" in e
                            and "reproduction_plan.json" in e
                            and "wombmodels rerun-bundle" not in e
                            for e in strict["errors"]
                        ),
                        strict["errors"],
                    )

                    strict_legacy_ok = verify_bundle(bundle, strict=True, allow_legacy_pre_wave_d_gates=True)
                    self.assertTrue(strict_legacy_ok["bytes_verified"], strict_legacy_ok["errors"])
                    self.assertTrue(
                        any(
                            "predates Wave D" in w and "legacy compatibility warning only" in w
                            for w in strict_legacy_ok["warnings"]
                        ),
                        strict_legacy_ok["warnings"],
                    )
                    # Undeclared file STILL fails strict mode even with allow_legacy_pre_wave_d_gates=True
                    stray = bundle / "stray_extra.txt"
                    stray.write_text("stray\n", encoding="utf-8")
                    strict_legacy_stray = verify_bundle(bundle, strict=True, allow_legacy_pre_wave_d_gates=True)
                    self.assertFalse(strict_legacy_stray["bytes_verified"])
                    self.assertTrue(
                        any("does not declare" in e for e in strict_legacy_stray["errors"]),
                        strict_legacy_stray["errors"],
                    )
                    stray.unlink()

                    # Wave D+ implementation_sha256 with all 3 gate fields absent MUST fail both modes
                    wave_d_receipt = {**receipt, "implementation_sha256": dict(wave_d_impl)}
                    (bundle / "receipt.json").write_text(json.dumps(wave_d_receipt), encoding="utf-8")
                    self.assertFalse(verify_bundle(bundle, strict=False)["bytes_verified"])
                    self.assertFalse(verify_bundle(bundle, strict=True)["bytes_verified"])
                    self.assertFalse(
                        verify_bundle(bundle, strict=True, allow_legacy_pre_wave_d_gates=True)["bytes_verified"]
                    )

                    # Partial gate presence on pre-Wave-D implementation_sha256 MUST fail both modes
                    partial_meta = {**receipt, "metadata": {"all_verification_gates_passed": True}}
                    (bundle / "receipt.json").write_text(json.dumps(partial_meta), encoding="utf-8")
                    self.assertFalse(verify_bundle(bundle, strict=False)["bytes_verified"])
                    self.assertFalse(verify_bundle(bundle, strict=True)["bytes_verified"])

                    partial_report_raw = (
                        json.dumps({"bundle_kind": kind, "all_verification_gates_passed": True}) + "\n"
                    ).encode("utf-8")
                    (bundle / report_name).write_bytes(partial_report_raw)
                    partial_rep_receipt = {
                        **receipt,
                        "outputs": {
                            **receipt["outputs"],
                            report_name: {
                                "sha256": sha256(partial_report_raw),
                                "size_bytes": len(partial_report_raw),
                            },
                        },
                    }
                    (bundle / "receipt.json").write_text(json.dumps(partial_rep_receipt), encoding="utf-8")
                    self.assertFalse(verify_bundle(bundle, strict=False)["bytes_verified"])
                    self.assertFalse(verify_bundle(bundle, strict=True)["bytes_verified"])

    def test_tampered_100kb_failed_cases_produces_compact_receipt(self):
        big = "X" * 100_000
        cases = (
            (
                "dimensional_placental_transport_benchmark",
                "placental_transport_report.json",
                "verification_suite",
                "all_verification_gates_passed",
                big,
            ),
            (
                "dimensional_carbon_partitioning_benchmark",
                "carbon_partitioning_report.json",
                "clean_checkout_identifiability_suite",
                "all_identifiability_theorems_passed",
                big,
            ),
            (
                "dimensional_placental_transport_benchmark",
                "placental_transport_report.json",
                "verification_suite",
                "all_verification_gates_passed",
                [f"case_{i}_" + ("Y" * 10_000) for i in range(10)],
            ),
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for idx, (kind, report_name, suite_name, flag_name, bad_failed_cases) in enumerate(cases):
                with self.subTest(idx=idx, kind=kind, is_list=isinstance(bad_failed_cases, list)):
                    bundle = root / f"big-failed-{idx}"
                    bundle.mkdir()
                    report = {
                        "bundle_kind": kind,
                        flag_name: True,
                        suite_name: {
                            "all_passed": True,
                            "failed_cases": bad_failed_cases,
                            "checks": [],
                        },
                    }
                    report_raw = json.dumps(report).encode("utf-8")
                    (bundle / report_name).write_bytes(report_raw)
                    receipt = {
                        "schema_version": 1,
                        "bundle_kind": kind,
                        "package_version": "0.1.0",
                        "python_version": "3.12.0",
                        "input_sha256": "0" * 64,
                        "implementation_sha256": {"src/wombmodels/engineering/x.py": "1" * 64},
                        "outputs": {
                            report_name: {"sha256": sha256(report_raw), "size_bytes": len(report_raw)},
                        },
                        "metadata": {flag_name: True},
                    }
                    (bundle / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
                    receipt_out = root / f"big-failed-receipt-{idx}.json"
                    with contextlib.redirect_stdout(io.StringIO()):
                        rc = main([
                            "verify-bundle", "--bundle", str(bundle),
                            "--strict", "--receipt-out", str(receipt_out),
                        ])
                    self.assertEqual(rc, 1)
                    raw_out = receipt_out.read_bytes()
                    self.assertLess(len(raw_out), 6_000)
                    parsed = json.loads(raw_out)
                    self.assertFalse(parsed["verification"]["bytes_verified"])
                    self.assertNotIn("X" * 200, raw_out.decode("utf-8"))
                    self.assertNotIn("Y" * 200, raw_out.decode("utf-8"))
                    if isinstance(bad_failed_cases, list):
                        self.assertTrue(
                            any("(+5 more)" in e for e in parsed["verification"]["errors"]),
                            parsed["verification"]["errors"],
                        )
                    elif kind == "dimensional_carbon_partitioning_benchmark":
                        self.assertTrue(
                            any("(observed str)" in e for e in parsed["verification"]["errors"]),
                            parsed["verification"]["errors"],
                        )
                    else:
                        # Checklist kind: _suite_shape_errors already reported non-list; no duplicate
                        fc_errors = [e for e in parsed["verification"]["errors"] if "failed_cases" in e]
                        self.assertEqual(len(fc_errors), 1, fc_errors)
                        self.assertIn("must be a list (observed str)", fc_errors[0])

    def test_legacy_gate_message_and_preview_truncation_and_check_item_cap(self):
        # 1. Direct _legacy_pre_wave_d_gate_message guidance
        msg_loose = _legacy_pre_wave_d_gate_message("rep.json", "flag", "suite", strict=False)
        msg_strict = _legacy_pre_wave_d_gate_message("rep.json", "flag", "suite", strict=True)
        self.assertIn("predates Wave D", msg_loose)
        self.assertIn("legacy compatibility warning only", msg_loose)
        self.assertIn("predates Wave D", msg_strict)
        self.assertIn("--strict requires Wave D published verification gates", msg_strict)
        self.assertIn("reproduction_plan.json", msg_strict)
        self.assertNotIn("wombmodels rerun-bundle", msg_strict)

        # 2. Direct _preview_value, _preview_text, and _preview_sequence truncation & control-char sanitization
        huge_multiline = "line1\nline2\r\n" + ("A" * 500)
        pv = _preview_value(huge_multiline, max_len=40)
        self.assertLessEqual(len(pv), 40)
        self.assertTrue(pv.endswith("..."))
        self.assertNotIn("\n", pv)
        huge_dict = {f"k{i}": "V" * 200 for i in range(500)}
        pv_dict = _preview_value(huge_dict, max_len=80)
        self.assertLessEqual(len(pv_dict), 80)

        pt_long = _preview_text("hello\x1b[31m\x00\x7f" + ("Z" * 200), max_len=32)
        self.assertLessEqual(len(pt_long), 32)
        self.assertTrue(pt_long.endswith("..."), pt_long)
        self.assertNotIn("\x1b", pt_long)
        self.assertNotIn("\x00", pt_long)
        self.assertNotIn("\x7f", pt_long)
        self.assertEqual(_preview_text("\x00" * 500, max_len=32), "...")
        ps_unquoted = _preview_sequence(
            [f"row_{i}\x1b[31m\n" + ("Q" * 120) for i in range(7)],
            max_items=5,
            max_item_len=24,
            quoted=False,
            brackets=False,
        )
        self.assertIn("(+2 more)", ps_unquoted)
        self.assertIn("...", ps_unquoted)
        self.assertNotIn("\x1b", ps_unquoted)
        self.assertNotIn("\n", ps_unquoted)

        ps = _preview_sequence([f"item_{i}\n" + ("B" * 200) for i in range(8)], max_items=5, max_item_len=24)
        self.assertIn("(+3 more)", ps)
        self.assertNotIn("\n", ps)
        self.assertNotIn("B" * 50, ps)

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)

            # 3. Oversized/newline unknown kind is truncated
            bad_kind_bundle = self.build_bundle()
            rec_k = json.loads((bad_kind_bundle / "receipt.json").read_text(encoding="utf-8"))
            rec_k["bundle_kind"] = "bad_kind\n" + ("K" * 5_000)
            (bad_kind_bundle / "receipt.json").write_text(json.dumps(rec_k), encoding="utf-8")
            ver_k = verify_bundle(bad_kind_bundle, strict=True)
            self.assertFalse(ver_k["bytes_verified"])
            self.assertTrue(any("does not publish" in e and "..." in e for e in ver_k["errors"]))
            self.assertNotIn("K" * 200, json.dumps(ver_k["errors"]))

            # 4. Checklist kind: oversized unexpected suite keys, >5 invalid checks items (capped at 5 + omitted notice),
            #    and >5 oversized newline offenders
            bad_checks_bundle = root / "bad_checks_bundle"
            bad_checks_bundle.mkdir()
            huge_suite_keys = {f"extra_key_{i}_" + ("Z" * 2_000): 1 for i in range(7)}
            bad_checks = [
                "not-a-dict-0",
                {},
                {"case": "c2\n" + ("M" * 2_000)},
                123,
                {"case": ""},
                {"case": "c5_missing_passed"},
                "not-a-dict-6",
                {"case": "c7\n" + ("N" * 2_000), "passed": False},
            ] + [{"case": f"off_{i}\n" + ("Q" * 2_000), "passed": False} for i in range(7)]
            rep_chk = {
                "bundle_kind": "dimensional_placental_transport_benchmark",
                "all_verification_gates_passed": True,
                "verification_suite": {
                    "all_passed": True,
                    "failed_cases": [],
                    "checks": bad_checks,
                    **huge_suite_keys,
                },
            }
            rep_chk_raw = json.dumps(rep_chk).encode("utf-8")
            (bad_checks_bundle / "placental_transport_report.json").write_bytes(rep_chk_raw)
            rec_chk = {
                "schema_version": 1,
                "bundle_kind": "dimensional_placental_transport_benchmark",
                "package_version": "0.1.0",
                "python_version": "3.12.0",
                "input_sha256": "0" * 64,
                "implementation_sha256": {"src/wombmodels/engineering/x.py": "1" * 64},
                "outputs": {
                    "placental_transport_report.json": {
                        "sha256": sha256(rep_chk_raw),
                        "size_bytes": len(rep_chk_raw),
                    }
                },
                "metadata": {"all_verification_gates_passed": True},
            }
            (bad_checks_bundle / "receipt.json").write_text(json.dumps(rec_chk), encoding="utf-8")
            ver_chk = verify_bundle(bad_checks_bundle, strict=True)
            self.assertFalse(ver_chk["bytes_verified"])
            errs_chk = ver_chk["errors"]
            self.assertTrue(any("unexpected suite keys" in e and "(+2 more)" in e for e in errs_chk), errs_chk)
            self.assertTrue(
                any("additional invalid check entries omitted" in e for e in errs_chk),
                errs_chk,
            )
            per_item_errs = [
                e for e in errs_chk
                if "checks[" in e or "must declare a passed verdict" in e
            ]
            self.assertEqual(len(per_item_errs), 5, per_item_errs)
            self.assertTrue(any("has rows without passed true:" in e and "(+10 more)" in e for e in errs_chk), errs_chk)
            joined_chk = json.dumps(ver_chk)
            self.assertNotIn("Z" * 200, joined_chk)
            self.assertNotIn("M" * 200, joined_chk)
            self.assertNotIn("Q" * 200, joined_chk)
            self.assertLess(len(joined_chk), 6_000)

            # 5. Avascular kind: oversized unexpected suite keys truncated cleanly
            bad_av_bundle = root / "bad_av_bundle"
            bad_av_bundle.mkdir()
            rep_av = {
                "bundle_kind": "dimensional_avascular_diffusion_benchmark",
                "all_analytic_verifications_passed": True,
                "analytic_verification": {
                    "all_passed": True,
                    "failed_cases": [],
                    "thresholds": {},
                    "zeroth_order": [{"case": "c", "passed": True}],
                    **{f"bad_suite_{i}\n" + ("W" * 2_000): [] for i in range(6)},
                },
            }
            rep_av_raw = json.dumps(rep_av).encode("utf-8")
            (bad_av_bundle / "avascular_diffusion_report.json").write_bytes(rep_av_raw)
            rec_av = {
                "schema_version": 1,
                "bundle_kind": "dimensional_avascular_diffusion_benchmark",
                "package_version": "0.1.0",
                "python_version": "3.12.0",
                "input_sha256": "0" * 64,
                "implementation_sha256": {"src/wombmodels/engineering/x.py": "1" * 64},
                "outputs": {
                    "avascular_diffusion_report.json": {
                        "sha256": sha256(rep_av_raw),
                        "size_bytes": len(rep_av_raw),
                    }
                },
                "metadata": {"all_analytic_verifications_passed": True},
            }
            (bad_av_bundle / "receipt.json").write_text(json.dumps(rec_av), encoding="utf-8")
            ver_av = verify_bundle(bad_av_bundle, strict=True)
            self.assertFalse(ver_av["bytes_verified"])
            self.assertTrue(
                any("five analytic row containers" in e and "(+1 more)" in e for e in ver_av["errors"]),
                ver_av["errors"],
            )
            self.assertNotIn("W" * 200, json.dumps(ver_av))

            # 6. MAX_FILES early-stop, control-char output names, and implementation_sha256 cap
            cap_bundle = root / "cap_bundle"
            cap_bundle.mkdir()
            rec_over = {
                "schema_version": 1,
                "bundle_kind": "synthetic_exchange_software_fixture",
                "package_version": "0.1.0",
                "python_version": "3.12.0",
                "input_sha256": "0" * 64,
                "implementation_sha256": {f"src/wombmodels/f{i}.py": "bad" for i in range(12)},
                "outputs": {f"f{i}.json": {"sha256": "0" * 64, "size_bytes": 1} for i in range(MAX_FILES + 5)},
                "metadata": {},
            }
            (cap_bundle / "receipt.json").write_text(json.dumps(rec_over), encoding="utf-8")
            ver_over = verify_bundle(cap_bundle, strict=True)
            self.assertFalse(ver_over["bytes_verified"])
            self.assertEqual(ver_over["files"], {})
            self.assertTrue(any("more than" in e and "outputs" in e for e in ver_over["errors"]))
            self.assertTrue(any("additional malformed digests (7 omitted)" in e for e in ver_over["errors"]))

            ctrl_bundle = root / "ctrl_bundle"
            ctrl_bundle.mkdir()
            rec_ctrl = {
                "schema_version": 1,
                "bundle_kind": "synthetic_exchange_software_fixture",
                "package_version": "0.1.0",
                "python_version": "3.12.0",
                "input_sha256": "0" * 64,
                "implementation_sha256": {"src/wombmodels/a.py": "0" * 64},
                "outputs": {"bad\x00name.json": {"sha256": "0" * 64, "size_bytes": 1}},
                "metadata": {},
            }
            (ctrl_bundle / "receipt.json").write_text(json.dumps(rec_ctrl), encoding="utf-8")
            ver_ctrl = verify_bundle(ctrl_bundle, strict=True)
            self.assertFalse(ver_ctrl["bytes_verified"])
            self.assertEqual(ver_ctrl["files"], {})
            self.assertTrue(any("not a simple filename" in e for e in ver_ctrl["errors"]))

    def test_wave_i_vascular_onset_and_checklist_gate_tamper_rejected(self):
        vascular_ids = [
            "zero_flow_reduces_to_module_2a_krogh_exact",
            "renkin_crone_axial_rk4_fourth_order",
            "murray_law_minimum_dissipation_stationary",
            "coupled_mass_and_carbon_conservation",
            "starling_edema_and_shear_window_monotone",
            "species_separation_and_non_clinical_guardrails_enforced",
        ]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)

            def _write_vascular(subdir: str, suite: dict) -> Path:
                bundle = root / subdir
                bundle.mkdir()
                report = {
                    "bundle_kind": "dimensional_vascular_onset_benchmark",
                    "all_verification_gates_passed": True,
                    "verification_suite": suite,
                }
                rep_raw = json.dumps(report, sort_keys=True).encode("utf-8")
                plan_raw = json.dumps({"schema_version": 1, "bundle_kind": "dimensional_vascular_onset_benchmark"}).encode("utf-8")
                (bundle / "vascular_onset_report.json").write_bytes(rep_raw)
                (bundle / "reproduction_plan.json").write_bytes(plan_raw)
                receipt = {
                    "schema_version": 1,
                    "bundle_kind": "dimensional_vascular_onset_benchmark",
                    "package_version": "0.1.0",
                    "python_version": "3.12.0",
                    "input_sha256": "0" * 64,
                    "implementation_sha256": {"src/wombmodels/engineering/x.py": "1" * 64},
                    "outputs": {
                        "vascular_onset_report.json": {"sha256": sha256(rep_raw), "size_bytes": len(rep_raw)},
                        "reproduction_plan.json": {"sha256": sha256(plan_raw), "size_bytes": len(plan_raw)},
                    },
                    "metadata": {"all_verification_gates_passed": True},
                }
                (bundle / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
                return bundle

            clean_suite = {
                "all_passed": True,
                "failed_checks": [],
                "check_ids": list(vascular_ids),
                "checks": [{"check_id": cid, "passed": True} for cid in vascular_ids],
            }
            clean_res = verify_bundle(_write_vascular("vo_clean", clean_suite), strict=True)
            self.assertTrue(clean_res["bytes_verified"], clean_res["errors"])

            tamper_cases = (
                ("nonempty_failed_checks", {**clean_suite, "failed_checks": [vascular_ids[0]]}, "failed_checks must be empty"),
                ("bad_check_ids", {**clean_suite, "check_ids": vascular_ids[:-1]}, "check_ids must match"),
                ("deleted_check", {**clean_suite, "checks": clean_suite["checks"][:-1]}, "must match pinned cases"),
                ("stealth_false", {**clean_suite, "checks": [{**c, "passed": i != 0} for i, c in enumerate(clean_suite["checks"])]}, vascular_ids[0]),
                ("unexpected_key", {**clean_suite, "extra": 1}, "unexpected suite keys"),
            )
            for tag, bad_suite, needle in tamper_cases:
                with self.subTest(tamper=tag):
                    res = verify_bundle(_write_vascular(f"vo_{tag}", bad_suite), strict=True)
                    self.assertFalse(res["bytes_verified"], f"{tag} unexpectedly passed")
                    self.assertTrue(any(needle in e for e in res["errors"]), res["errors"])


if __name__ == "__main__":
    unittest.main()
