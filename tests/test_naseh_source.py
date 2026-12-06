import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.naseh_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_naseh_source,
)
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH


class NasehSourceAuditTests(unittest.TestCase):
    def test_missing_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_naseh_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_naseh_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_naseh_source(link, out)
            self.assertFalse(out.exists())

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            with self.assertRaises(SystemExit) as raised:
                main(["audit-naseh-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)

    @requires_local_evidence("naseh-2026-periviable-22-23wk-2026-12-06")
    def test_extracts_all_155_cells_and_flags_all_7_forensic_catches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_naseh_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["source_sha256"], SOURCE_SHA256)
            self.assertEqual(receipt["metadata"]["n_endpoints"], 155)
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 0)
            self.assertFalse(receipt["metadata"]["model_calibration_performed"])

            report = json.loads((out / "naseh_audit_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["source_bytes"], SOURCE_BYTES)
            self.assertEqual(
                report["table_cell_counts"],
                {
                    "table1_thead": 3,
                    "table1_tbody": 56,
                    "table1_total": 59,
                    "table2": 43,
                    "table3": 22,
                    "table4": 31,
                    "total": 155,
                },
            )
            self.assertEqual(report["cohort_coverage_count"], 1)
            self.assertEqual(report["recomputed_checks"]["tab2_survived_sum"], 36)
            self.assertEqual(report["recomputed_checks"]["tab1_survived"], 39)
            self.assertEqual(report["recomputed_checks"]["birth_weight_weighted_22_23_g"], 535.96)
            self.assertEqual(report["recomputed_checks"]["birth_weight_printed_overall_g"], 536.0)

            by_id = {row["check_id"]: row["status"] for row in report["forensic_checks"]}
            self.assertEqual(len(by_id), 7)
            self.assertEqual(by_id["table2_survivor_count_contradiction"], "subgroup_header_contradiction_verified")
            self.assertEqual(by_id["table2_bpd_grade3_denominator_impossibility"], "denominator_impossibility_verified")
            self.assertEqual(by_id["table4_vs_table2_bpd_contradiction"], "cross_table_contradiction_verified")
            self.assertEqual(by_id["table1_surgical_nec_hidden_denominator"], "undisclosed_denominator_flagged")
            self.assertEqual(by_id["table2_apgar_rounding_and_sum_checks"], "rounding_truncation_verified")
            self.assertEqual(by_id["xml_misplaced_thead_and_statistical_defects"], "structural_and_test_defects_verified")
            self.assertEqual(by_id["uvc_malposition_and_birth_weight_reconciliation"], "reconciled_with_high_malposition_rate")

            with (out / "table1_source_cells.csv").open(encoding="utf-8", newline="") as fh:
                t1_cells = list(csv.DictReader(fh))
            self.assertEqual(len(t1_cells), 59)
            self.assertEqual(sum(1 for c in t1_cells if c["section"] == "thead"), 3)
            self.assertEqual(sum(1 for c in t1_cells if c["section"] == "tbody"), 56)

    @requires_local_evidence("naseh-2026-periviable-22-23wk-2026-12-06")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_naseh_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "input_dataset.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 1)
            intake_report = json.loads((val_out / "observation_intake_report.json").read_text(encoding="utf-8"))
            self.assertEqual([c["status"] for c in intake_report["cohort_coverage_checks"]], ["matches"])
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("naseh-2026-periviable-22-23wk-2026-12-06")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            moved = Path(tmp) / "relocated"
            audit_naseh_source(LOCAL_XML, first)
            audit_naseh_source(LOCAL_XML, second)
            self.assertEqual(
                (first / "naseh_audit_report.json").read_bytes(),
                (second / "naseh_audit_report.json").read_bytes(),
            )
            self.assertEqual((first / "receipt.json").read_bytes(), (second / "receipt.json").read_bytes())
            shutil.copytree(first, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-naseh-source", checked["rerun_command"])

    @requires_local_evidence("naseh-2026-periviable-22-23wk-2026-12-06")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-audit"
            self.assertEqual(
                main(["audit-naseh-source", "--source", str(LOCAL_XML), "--out", str(out)]),
                0,
            )
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
