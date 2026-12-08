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
from wombmodels.morrison_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    _parse_mean_sd_cell,
    audit_morrison_source,
)
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "morrison_2026_fetal_sheep_tadalafil_mri.json"


class MorrisonSourceAuditTests(unittest.TestCase):
    def test_inventory_guards_and_missing_xml_rejected_without_publishing(self):
        inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertIs(inv["evidence_md_promoted"], False)
        self.assertIs(inv["author_contact"], False)
        self.assertEqual(inv["biological_gate_changes"], 0)
        self.assertIs(inv["redistributed_in_git"], False)
        self.assertEqual(inv["audit_module"], "src/wombmodels/morrison_source.py")
        self.assertEqual(inv["audited_cells"]["total"], 45)
        self.assertEqual(inv["local_artifact_pin"]["sha256"], SOURCE_SHA256)
        self.assertEqual(inv["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_morrison_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_mean_sd_parser_extracts_superscripts_and_decimal_places(self):
        self.assertEqual(_parse_mean_sd_cell("0.34±1.43b"), (0.34, 1.43, "b", 2))
        self.assertEqual(_parse_mean_sd_cell("103±8a,b"), (103.0, 8.0, "a,b", 0))
        self.assertEqual(_parse_mean_sd_cell("-1.1±1.3a"), (-1.1, 1.3, "a", 1))
        self.assertEqual(_parse_mean_sd_cell("\u22121.1±1.3"), (-1.1, 1.3, "", 1))
        with self.assertRaises(InputError):
            _parse_mean_sd_cell("not-a-number")

    def test_tampered_xml_and_symlink_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>bad</article>")
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_morrison_source(fake, Path(tmp) / "o1")
            link = Path(tmp) / "link.xml"
            link.symlink_to(fake)
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_morrison_source(link, Path(tmp) / "o2")

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main(["audit-morrison-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("morrison-2026-fetal-sheep-tadalafil-mri-2026-12-08")
    def test_extracts_all_45_cells_24_observations_and_flags_all_defects(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_morrison_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 45)
            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["observation_count"], 24)
            rc = report["recomputed_checks"]
            self.assertEqual(rc["xml_table_wrap_count"], 1)
            self.assertAlmostEqual(rc["ph_pre_anesthesia"], 7.372, places=3)
            self.assertAlmostEqual(rc["ph_basal"], 7.301, places=3)
            self.assertAlmostEqual(rc["ph_anesthesia_drop"], -0.071, places=3)
            self.assertAlmostEqual(rc["ph_omnibus_p"], 0.0004, places=4)
            self.assertAlmostEqual(rc["be_pre_anesthesia"], 2.6, places=1)
            self.assertAlmostEqual(rc["be_basal"], 0.34, places=2)
            self.assertAlmostEqual(rc["paco2_tad"], 62.7, places=1)
            self.assertAlmostEqual(rc["lactate_tad"], 2.36, places=2)
            self.assertTrue(rc["zwsp_in_header_cell"])
            self.assertTrue(rc["paco2_lowercase_o_typo_present"])
            self.assertTrue(rc["be_mixed_precision"])
            self.assertTrue(rc["ns_footnote_defined"])
            self.assertFalse(rc["ns_used_in_table"])
            self.assertTrue(rc["rvco_cvo_unchanged_prose"])
            with (out / "tables_all_cells.csv").open(encoding="utf-8", newline="") as fh:
                self.assertEqual(len(list(csv.DictReader(fh))), 45)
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

    @requires_local_evidence("morrison-2026-fetal-sheep-tadalafil-mri-2026-12-08")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out, val_out = Path(tmp) / "audit", Path(tmp) / "validated"
            audit_morrison_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 1)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("morrison-2026-fetal-sheep-tadalafil-mri-2026-12-08")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second, moved = Path(tmp) / "a", Path(tmp) / "b", Path(tmp) / "reloc"
            audit_morrison_source(LOCAL_XML, first)
            audit_morrison_source(LOCAL_XML, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "tables_all_cells.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    @requires_local_evidence("morrison-2026-fetal-sheep-tadalafil-mri-2026-12-08")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["audit-morrison-source", "--source", str(LOCAL_XML), "--out", str(out)]), 0)
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
