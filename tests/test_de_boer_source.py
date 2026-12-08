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
from wombmodels.de_boer_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    _leading_int,
    audit_de_boer_source,
)
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "de_boer_2025_human_perinatal_ap.json"
ADDENDUM_PATH = ROOT / "config" / "source_inventories" / "non_extend_ap_and_fetal_sheep_oa_addendum_2026_12_06.json"


class DeBoerSourceAuditTests(unittest.TestCase):
    def test_inventory_and_addendum_guards_and_missing_xml_rejected(self):
        inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertIs(inv["evidence_md_promoted"], False)
        self.assertIs(inv["author_contact"], False)
        self.assertEqual(inv["biological_gate_changes"], 0)
        self.assertIs(inv["redistributed_in_git"], False)
        self.assertEqual(inv["audit_module"], "src/wombmodels/de_boer_source.py")
        self.assertEqual(inv["audited_cells"]["total"], 164)
        self.assertEqual(inv["local_artifact_pin"]["sha256"], SOURCE_SHA256)
        self.assertEqual(inv["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)

        addendum = json.loads(ADDENDUM_PATH.read_text(encoding="utf-8"))
        de_boer_entry = next(c for c in addendum["candidates"] if c["pmcid"] == "PMC12411662")
        self.assertEqual(de_boer_entry["status"], "fully_audited_in_de_boer_source_py")
        self.assertEqual(de_boer_entry["audit_module"], "src/wombmodels/de_boer_source.py")
        self.assertEqual(de_boer_entry["audit_report"], "PLACENTAL_MICROCT_AP_PIG_AND_PERIVIABLE_AUDITS_2026-12-08.md")
        self.assertEqual(de_boer_entry["source_inventory"], "config/source_inventories/de_boer_2025_human_perinatal_ap.json")

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_de_boer_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_de_boer_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_de_boer_source(link, Path(tmp) / "o1")
        for bad_cell in ("", "   ", "abc 12"):
            with self.subTest(bad_cell=bad_cell), self.assertRaisesRegex(InputError, "leading integer"):
                _leading_int(bad_cell)

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main(["audit-de-boer-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("de-boer-2025-human-perinatal-ap-2026-12-08")
    def test_extracts_all_164_cells_and_flags_all_forensic_catches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_de_boer_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 164)
            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["table_cell_counts"]["total"], 164)
            rc = report["recomputed_checks"]
            self.assertEqual((rc["hcp_n"], rc["hcp_female_n"], rc["hcp_male_n"]), (46, 38, 8))
            self.assertTrue(rc["abstract_claims_15_parents"])
            self.assertEqual(rc["table2_total_parents_interviewed"], 18)
            self.assertEqual(rc["table2_parent_units_n"], 15)
            self.assertEqual(rc["table2_total_cases"], 17)
            self.assertEqual(rc["table2_denominator_set"], [12, 15, 17, 18])
            self.assertTrue(rc["footnote_a_double_error"])
            self.assertTrue(rc["footnote_a_typo_birthincludes"])
            self.assertEqual(rc["table3_quote_count"], 15)
            with (out / "tables_all_cells.csv").open(encoding="utf-8", newline="") as fh:
                self.assertEqual(len(list(csv.DictReader(fh))), 164)

            xml_root = ET.fromstring(LOCAL_XML.read_bytes())
            xml_surnames = [
                "".join(s.itertext()).strip().replace("\u2019", "'").replace("\u2010", "-")
                for s in xml_root.findall('.//article-meta//contrib[@contrib-type="author"]//surname')
            ]
            obs_doc = json.loads((out / "candidate_observations.json").read_text(encoding="utf-8"))
            inv_doc = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
            for surname in xml_surnames:
                self.assertIn(surname, obs_doc["source_revision"]["citation"])
                self.assertIn(surname, inv_doc["citation"])

    @requires_local_evidence("de-boer-2025-human-perinatal-ap-2026-12-08")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_de_boer_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 1)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("de-boer-2025-human-perinatal-ap-2026-12-08")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second, moved = Path(tmp) / "a", Path(tmp) / "b", Path(tmp) / "reloc"
            audit_de_boer_source(LOCAL_XML, first)
            audit_de_boer_source(LOCAL_XML, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "tables_all_cells.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    @requires_local_evidence("de-boer-2025-human-perinatal-ap-2026-12-08")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["audit-de-boer-source", "--source", str(LOCAL_XML), "--out", str(out)]), 0)
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
