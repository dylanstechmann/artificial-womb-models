import json
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bryant_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_bryant_source,
)
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH


class BryantSourceAuditTests(unittest.TestCase):
    def test_missing_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_bryant_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_bryant_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_bryant_source(link, out)
            self.assertFalse(out.exists())

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            with self.assertRaises(SystemExit) as raised:
                main(["audit-bryant-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)

    @requires_local_evidence("bryant-2025-pritelivir-perfusion-2026-12-06")
    def test_extracts_all_198_cells_and_flags_all_forensic_anomalies(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_bryant_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["source_sha256"], SOURCE_SHA256)
            self.assertEqual(receipt["metadata"]["n_endpoints"], 198)
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 0)
            self.assertFalse(receipt["metadata"]["model_calibration_performed"])

            report = json.loads((out / "bryant_audit_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["source_bytes"], SOURCE_BYTES)
            self.assertEqual(report["table_cell_counts"], {"table1": 68, "table2": 65, "table3": 65, "total": 198})
            self.assertEqual(report["observation_count"], 75)
            self.assertEqual(report["cohort_coverage_count"], 1)
            by_id = {row["check_id"]: row["status"] for row in report["forensic_checks"]}
            self.assertEqual(by_id["table1_vs_results_exclusion_denominators"], "pre_exclusion_table1_mismatch")
            self.assertEqual(by_id["table2_vs_table3_footnote_n_drop"], "unattributed_n_drop")
            self.assertEqual(by_id["aag_sample_size_triple_contradiction"], "triple_contradiction")
            self.assertEqual(by_id["table2_footnotes_b_c_swapped"], "swapped_footnotes")
            self.assertEqual(by_id["fig5_caption_paste_and_unit_typo"], "editorial_corruption")
            self.assertEqual(by_id["control_4h_viability_decline_and_ratio_gap"], "ex_vivo_4h_decay_documented")
            self.assertEqual(by_id["mass_balance_tissue_sequestration"], "tissue_sink_confirmed")

    @requires_local_evidence("bryant-2025-pritelivir-perfusion-2026-12-06")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_bryant_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "input_dataset.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 1)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("bryant-2025-pritelivir-perfusion-2026-12-06")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            moved = Path(tmp) / "relocated"
            audit_bryant_source(LOCAL_XML, first)
            audit_bryant_source(LOCAL_XML, second)
            self.assertEqual(
                (first / "bryant_audit_report.json").read_bytes(),
                (second / "bryant_audit_report.json").read_bytes(),
            )
            self.assertEqual((first / "receipt.json").read_bytes(), (second / "receipt.json").read_bytes())
            shutil.copytree(first, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-bryant-source", checked["rerun_command"])

    @requires_local_evidence("bryant-2025-pritelivir-perfusion-2026-12-06")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-audit"
            self.assertEqual(
                main(["audit-bryant-source", "--source", str(LOCAL_XML), "--out", str(out)]),
                0,
            )
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
