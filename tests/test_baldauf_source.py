import json
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.baldauf_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_baldauf_source,
)
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH


class BaldaufSourceAuditTests(unittest.TestCase):
    def test_missing_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_baldauf_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_baldauf_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_baldauf_source(link, out)
            self.assertFalse(out.exists())

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            with self.assertRaises(SystemExit) as raised:
                main(["audit-baldauf-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)

    @requires_local_evidence("baldauf-2026-placenta-brain-mri-2026-12-06")
    def test_extracts_all_282_cells_and_flags_all_forensic_anomalies(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_baldauf_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["source_sha256"], SOURCE_SHA256)
            self.assertEqual(receipt["metadata"]["n_endpoints"], 282)
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 0)
            self.assertFalse(receipt["metadata"]["model_calibration_performed"])

            report = json.loads((out / "baldauf_audit_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["source_bytes"], SOURCE_BYTES)
            self.assertEqual(report["table_cell_counts"], {"table1": 145, "table2": 60, "table3": 77, "total": 282})
            self.assertEqual(report["table3_missing_decimal_beta_count"], 15)
            self.assertEqual(report["observation_count"], 24)
            self.assertEqual(report["cohort_coverage_count"], 1)
            by_id = {row["check_id"]: row["status"] for row in report["forensic_checks"]}
            self.assertEqual(by_id["table3_missing_decimal_scientific_notation"], "systematic_100x_table3_corruption")
            self.assertEqual(by_id["table3_interaction_sign_vs_discussion"], "discussion_inverts_interaction_sign")
            self.assertEqual(by_id["single_site_and_scanner_control_confounding"], "complete_site_confounding")
            self.assertEqual(by_id["control_pathology_selection_and_vm_overlap"], "high_control_pathology_verified")
            self.assertEqual(
                by_id["table1_table2_weighted_means_and_editorial_errors"],
                "weighted_means_consistent_editorial_errors_present",
            )

    @requires_local_evidence("baldauf-2026-placenta-brain-mri-2026-12-06")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_baldauf_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "input_dataset.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 1)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("baldauf-2026-placenta-brain-mri-2026-12-06")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            moved = Path(tmp) / "relocated"
            audit_baldauf_source(LOCAL_XML, first)
            audit_baldauf_source(LOCAL_XML, second)
            self.assertEqual(
                (first / "baldauf_audit_report.json").read_bytes(),
                (second / "baldauf_audit_report.json").read_bytes(),
            )
            self.assertEqual((first / "receipt.json").read_bytes(), (second / "receipt.json").read_bytes())
            shutil.copytree(first, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-baldauf-source", checked["rerun_command"])

    @requires_local_evidence("baldauf-2026-placenta-brain-mri-2026-12-06")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-audit"
            self.assertEqual(
                main(["audit-baldauf-source", "--source", str(LOCAL_XML), "--out", str(out)]),
                0,
            )
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
