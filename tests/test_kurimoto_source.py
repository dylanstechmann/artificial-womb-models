import contextlib
import csv
import io
import json
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.kurimoto_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_kurimoto_source,
)
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "kurimoto_2025_periviable_survival.json"


class KurimotoSourceAuditTests(unittest.TestCase):
    def test_inventory_guards_and_missing_xml_rejected_without_publishing(self):
        inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertIs(inv["evidence_md_promoted"], False)
        self.assertIs(inv["author_contact"], False)
        self.assertEqual(inv["biological_gate_changes"], 0)
        self.assertIs(inv["redistributed_in_git"], False)
        self.assertEqual(inv["audit_module"], "src/wombmodels/kurimoto_source.py")
        self.assertEqual(inv["audited_cells"]["total"], 268)
        self.assertEqual(inv["local_artifact_pin"]["sha256"], SOURCE_SHA256)
        self.assertEqual(inv["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_kurimoto_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_kurimoto_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_kurimoto_source(link, Path(tmp) / "o1")

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main(["audit-kurimoto-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("kurimoto-2025-periviable-survival-2026-12-08")
    def test_extracts_all_268_cells_and_flags_all_forensic_catches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_kurimoto_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 268)
            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["table_cell_counts"]["total"], 268)
            rc = report["recomputed_checks"]
            self.assertEqual((rc["cohort_initial_n"], rc["cohort_included_n"]), (187, 185))
            self.assertEqual((rc["n_survival"], rc["n_mortality"]), (121, 64))
            self.assertGreater(rc["ga22_survival_pct"], rc["ga23_survival_pct"])
            self.assertEqual(rc["rds_total_n"], 185)
            self.assertEqual(rc["presentation_missing_total"], 11)
            self.assertAlmostEqual(rc["nrfs_exact_fisher_p"], 0.5773, places=4)
            self.assertAlmostEqual(rc["nrfs_reported_p"], 0.67, places=2)
            self.assertEqual(rc["table2_predictors_n"], 10)
            self.assertAlmostEqual(rc["table2_epv"], 6.4, places=1)
            self.assertAlmostEqual(rc["apgar_5min_regression_check"]["reported_or"], 1.3, places=2)
            self.assertAlmostEqual(rc["apgar_5min_regression_check"]["ci_geom_mean"], 1.2586, places=4)
            self.assertTrue(rc["ritdrine_typo_present"])
            self.assertTrue(rc["bw_iqr_mislabeled_as_range"])
            self.assertTrue(rc["discussion_precision_diff"])
            with (out / "tables_all_cells.csv").open(encoding="utf-8", newline="") as fh:
                self.assertEqual(len(list(csv.DictReader(fh))), 268)

            xml_root = ET.fromstring(LOCAL_XML.read_bytes())
            xml_surnames = [
                "".join(s.itertext()).strip().replace("\u2019", "'")
                for s in xml_root.findall('.//article-meta//contrib[@contrib-type="author"]//surname')
            ]
            obs_doc = json.loads((out / "candidate_observations.json").read_text(encoding="utf-8"))
            inv_doc = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
            for surname in xml_surnames:
                self.assertIn(surname, obs_doc["source_revision"]["citation"])
                self.assertIn(surname, inv_doc["citation"])

    @requires_local_evidence("kurimoto-2025-periviable-survival-2026-12-08")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_kurimoto_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 2)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("kurimoto-2025-periviable-survival-2026-12-08")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second, moved = Path(tmp) / "a", Path(tmp) / "b", Path(tmp) / "reloc"
            audit_kurimoto_source(LOCAL_XML, first)
            audit_kurimoto_source(LOCAL_XML, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "tables_all_cells.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    @requires_local_evidence("kurimoto-2025-periviable-survival-2026-12-08")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["audit-kurimoto-source", "--source", str(LOCAL_XML), "--out", str(out)]), 0)
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
