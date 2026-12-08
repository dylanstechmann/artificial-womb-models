import contextlib
import csv
import io
import json
import math
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.observations import observation_report
from wombmodels.villanueva_source import (
    ROBERTS_PATH,
    S2_PATH,
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_villanueva_source,
    fisher_exact_two_tailed_2x2,
    yates_chi2_2x2,
)

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
LOCAL_S2 = ROOT / S2_PATH
LOCAL_ROBERTS = ROOT / ROBERTS_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "villanueva_2025_fetal_coa_doppler.json"


class VillanuevaSourceAuditTests(unittest.TestCase):
    def test_inventory_guards_and_missing_xml_rejected_without_publishing(self):
        inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertIs(inv["evidence_md_promoted"], False)
        self.assertIs(inv["author_contact"], False)
        self.assertEqual(inv["biological_gate_changes"], 0)
        self.assertIs(inv["redistributed_in_git"], False)
        self.assertEqual(inv["audit_module"], "src/wombmodels/villanueva_source.py")
        self.assertEqual(inv["audited_cells"]["total"], 68)
        self.assertEqual(inv["local_artifact_pin"]["sha256"], SOURCE_SHA256)
        self.assertEqual(inv["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_villanueva_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_fisher_exact_and_yates_chi2_match_apgar_2x2_witness(self):
        min_exp, chi2, yates_p = yates_chi2_2x2(1, 6, 0, 9)
        self.assertAlmostEqual(min_exp, 0.4375, places=6)
        self.assertAlmostEqual(yates_p, 0.89647, places=4)
        self.assertAlmostEqual(fisher_exact_two_tailed_2x2(1, 6, 0, 9), 0.4375, places=6)
        # Exact integer hypergeometric comparison preserves accuracy even when p_obs << 1e-15
        tiny_p = fisher_exact_two_tailed_2x2(0, 35, 35, 0)
        exact_tiny_p = 2.0 / math.comb(70, 35)
        self.assertAlmostEqual(tiny_p / exact_tiny_p, 1.0, places=12)
        with self.assertRaises(InputError):
            fisher_exact_two_tailed_2x2(-1, 6, 0, 9)
        for bad_table in ((0, 7, 0, 9), (0, 0, 0, 0), (-1, 5, 1, 5), (True, 5, 1, 5)):
            with self.subTest(bad_table=bad_table), self.assertRaises(InputError):
                yates_chi2_2x2(*bad_table)

    def test_tampered_xml_and_symlink_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>bad</article>")
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_villanueva_source(fake, Path(tmp) / "o1")
            link = Path(tmp) / "link.xml"
            link.symlink_to(fake)
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_villanueva_source(link, Path(tmp) / "o2")

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main(["audit-villanueva-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("villanueva-2025-fetal-coa-doppler-2026-12-08")
    def test_extracts_all_68_cells_and_verifies_apgar_s2_lopo_and_roberts_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_villanueva_source(
                LOCAL_XML, out, s2_path=LOCAL_S2, roberts_xlsx_path=LOCAL_ROBERTS
            )
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 68)
            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            rc = report["recomputed_checks"]
            self.assertAlmostEqual(rc["apgar_min_expected_count"], 0.4375, places=4)
            self.assertAlmostEqual(rc["apgar_printed_p"], 0.896, places=3)
            self.assertAlmostEqual(rc["apgar_fisher_exact_two_tailed_p"], 0.4375, places=4)
            self.assertTrue(rc["mm_footnote_defined"])
            self.assertFalse(rc["mm_used_in_table"])
            self.assertTrue(rc["fig2_insample_control_prose_present"])
            s2 = rc["dataset_s2_audit"]
            self.assertEqual(s2["status"], "verified")
            self.assertEqual(s2["duplicate_timestamps"], 28)
            self.assertEqual((s2["lopo_template_wins"], s2["lopo_total_traces"]), (56, 56))
            rob = rc["roberts_2020_fig6c_audit"]
            self.assertEqual(rob["status"], "verified")
            self.assertEqual(rob["printed_headers_B_to_F"], ["AAo", "DA", "DAo", "MPA", "SVC"])
            self.assertEqual(rob["publication_count_mean_aligned_order"], ["AAo", "DAo", "MPA", "SVC", "DA"])
            self.assertTrue(rob["header_permutation_detected"])
            with (out / "tables_all_cells.csv").open(encoding="utf-8", newline="") as fh:
                self.assertEqual(len(list(csv.DictReader(fh))), 68)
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

    @requires_local_evidence("villanueva-2025-fetal-coa-doppler-2026-12-08")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out, val_out = Path(tmp) / "audit", Path(tmp) / "validated"
            audit_villanueva_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 1)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("villanueva-2025-fetal-coa-doppler-2026-12-08")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second, moved = Path(tmp) / "a", Path(tmp) / "b", Path(tmp) / "reloc"
            audit_villanueva_source(LOCAL_XML, first)
            audit_villanueva_source(LOCAL_XML, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "tables_all_cells.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    @requires_local_evidence("villanueva-2025-fetal-coa-doppler-2026-12-08")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["audit-villanueva-source", "--source", str(LOCAL_XML), "--out", str(out)]), 0)
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
