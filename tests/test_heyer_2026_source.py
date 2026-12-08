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
from wombmodels.heyer_2026_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_heyer_2026_source,
    critical_pearson_r,
    pearson_r_two_tailed_p,
)
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "heyer_2026_human_umbilical_hemolysis.json"


class Heyer2026SourceAuditTests(unittest.TestCase):
    def test_inventory_guards_and_missing_xml_rejected_without_publishing(self):
        inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertIs(inv["evidence_md_promoted"], False)
        self.assertIs(inv["author_contact"], False)
        self.assertEqual(inv["biological_gate_changes"], 0)
        self.assertIs(inv["redistributed_in_git"], False)
        self.assertEqual(inv["audit_module"], "src/wombmodels/heyer_2026_source.py")
        self.assertEqual(inv["audited_cells"]["total"], 12)
        self.assertEqual(inv["local_artifact_pin"]["sha256"], SOURCE_SHA256)
        self.assertEqual(inv["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_heyer_2026_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_pearson_r_df3_exact_pvalues_and_critical_r_match(self):
        expected = [0.6629, 0.8148, 0.6912, 0.7346, 0.9542]
        observed = [round(pearson_r_two_tailed_p(r, 5), 4) for r in (-0.268, 0.146, 0.245, -0.210, 0.036)]
        self.assertEqual(observed, expected)
        self.assertAlmostEqual(critical_pearson_r(5, 0.05), 0.8783, places=4)
        with self.assertRaises(InputError):
            pearson_r_two_tailed_p(1.0, 5)
        with self.assertRaises(InputError):
            pearson_r_two_tailed_p(0.2, 2)
        for bad_r in (False, True, "0.1", float("nan")):
            with self.subTest(bad_r=bad_r), self.assertRaises(InputError):
                pearson_r_two_tailed_p(bad_r, 5)
        for bad_alpha in (False, True, "0.05", float("nan"), 0.0, 1.0):
            with self.subTest(bad_alpha=bad_alpha), self.assertRaises(InputError):
                critical_pearson_r(5, bad_alpha)

    def test_tampered_xml_and_symlink_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>bad</article>")
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_heyer_2026_source(fake, Path(tmp) / "o1")
            link = Path(tmp) / "link.xml"
            link.symlink_to(fake)
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_heyer_2026_source(link, Path(tmp) / "o2")

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main(["audit-heyer-2026-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("heyer-2026-human-umbilical-hemolysis-2026-12-08")
    def test_extracts_all_12_cells_and_verifies_all_forensic_catches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_heyer_2026_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 12)
            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            rc = report["recomputed_checks"]
            self.assertEqual(rc["exclusion_criteria_count"], 6)
            self.assertEqual((rc["blood_group_initiated_n"], rc["blood_group_hematoma_excluded_n"], rc["hemolysis_completed_n"], rc["hemolysis_df"]), (7, 2, 5, 3))
            self.assertEqual(rc["table1_exact_pvalues_list"], [0.6629, 0.8148, 0.6912, 0.7346, 0.9542])
            self.assertAlmostEqual(rc["critical_abs_r_df3_alpha005"], 0.8783, places=4)
            self.assertTrue(rc["datasheet1_pdf_referenced"])
            self.assertEqual(rc["total_unreplaced_draw_ml"], 5.0)
            self.assertAlmostEqual(rc["duc_ratio_of_means"], 1.3083, places=4)
            self.assertTrue(rc["five_constrictions_present"])
            self.assertEqual(rc["duplicate_visual_heading_count"], 2)
            self.assertTrue(rc["and_were_used_typo_present"])
            self.assertTrue(rc["hoyos_citation_inconsistent"])
            with (out / "tables_all_cells.csv").open(encoding="utf-8", newline="") as fh:
                self.assertEqual(len(list(csv.DictReader(fh))), 12)
            xml_root = ET.fromstring(LOCAL_XML.read_bytes())
            xml_surnames = [
                "".join(s.itertext()).strip()
                for s in xml_root.findall('.//article-meta//contrib[@contrib-type="author"]//surname')
            ]
            obs_doc = json.loads((out / "candidate_observations.json").read_text(encoding="utf-8"))
            inv_doc = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
            for surname in xml_surnames:
                self.assertIn(surname, obs_doc["source_revision"]["citation"])
                self.assertIn(surname, inv_doc["citation"])

    @requires_local_evidence("heyer-2026-human-umbilical-hemolysis-2026-12-08")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out, val_out = Path(tmp) / "audit", Path(tmp) / "validated"
            audit_heyer_2026_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 2)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("heyer-2026-human-umbilical-hemolysis-2026-12-08")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second, moved = Path(tmp) / "a", Path(tmp) / "b", Path(tmp) / "reloc"
            audit_heyer_2026_source(LOCAL_XML, first)
            audit_heyer_2026_source(LOCAL_XML, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "tables_all_cells.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    @requires_local_evidence("heyer-2026-human-umbilical-hemolysis-2026-12-08")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["audit-heyer-2026-source", "--source", str(LOCAL_XML), "--out", str(out)]), 0)
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
