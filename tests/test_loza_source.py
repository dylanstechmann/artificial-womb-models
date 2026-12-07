"""Tests for the Loza et al. (2026, PMC13505339) human placental perfusion audit and Dec 2026 inventories."""
import csv
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import KNOWN_BUNDLE_KINDS, verify_bundle
from wombmodels.cli import main
from wombmodels.loza_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_loza_source,
)
from wombmodels.observations import validate_dataset

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
LOCAL_REL = "loza-2026-human-perfusion-2026-12-06"


class LozaAndDec2026AuditTests(unittest.TestCase):
    def test_inventories_are_valid_candidate_records_without_git_xml_redistribution(self):
        inv_dir = ROOT / "config" / "source_inventories"
        loza_inv = json.loads((inv_dir / "loza_2026_human_placental_perfusion.json").read_text(encoding="utf-8"))
        mik_inv = json.loads((inv_dir / "mikoshiba_2026_anisotropic_ave_mechanobiology.json").read_text(encoding="utf-8"))
        add_inv = json.loads((inv_dir / "dec_2026_ap_and_embryo_addendum.json").read_text(encoding="utf-8"))

        for inv in (loza_inv, mik_inv, add_inv):
            self.assertEqual(inv["review_status"], "candidate")
            self.assertEqual(inv["human_review"], "pending")
            self.assertFalse(inv["author_contact"])
            self.assertFalse(inv["evidence_md_promoted"])

        self.assertEqual(loza_inv["pinned_local_artifact"]["sha256"], SOURCE_SHA256)
        self.assertEqual(loza_inv["pinned_local_artifact"]["size_bytes"], SOURCE_BYTES)
        self.assertFalse(loza_inv["pinned_local_artifact"]["redistributed_in_git"])
        self.assertEqual(loza_inv["audited_structure"]["table1_literal_cells"], 30)
        self.assertEqual(loza_inv["audited_structure"]["placentas_collected"], 7)
        self.assertEqual(loza_inv["audited_structure"]["placentas_retained"], 5)
        self.assertEqual(loza_inv["audited_structure"]["placentas_excluded"], 2)

        self.assertEqual(mik_inv["source"]["pmcid"], "PMC13801654")
        self.assertFalse(mik_inv["pinned_local_artifact"]["redistributed_in_git"])
        self.assertFalse(mik_inv["companion_repository_metadata_only"]["files"][0]["downloaded"])
        self.assertEqual(len(add_inv["records"]), 4)

    def test_bundle_kind_is_registered(self):
        self.assertIn("published_endpoint_source_audit", KNOWN_BUNDLE_KINDS)

    def test_rejects_tampered_xml_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_xml = Path(tmp) / "bad.xml"
            bad_xml.write_bytes(b"<article/>")
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "size/hash"):
                audit_loza_source(bad_xml, out)
            self.assertFalse(out.exists())

    def test_rejects_symlink_xml_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            real_xml = Path(tmp) / "real.xml"
            real_xml.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            os.symlink(real_xml, link)
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "non-symlink"):
                audit_loza_source(link, out)
            self.assertFalse(out.exists())

    @requires_local_evidence(LOCAL_REL)
    def test_extracts_all_30_table1_cells_and_validates_dataset(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "loza-audit"
            receipt = audit_loza_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 30)
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 5)

            with (out / "table1_source_cells.csv").open(encoding="utf-8", newline="") as fh:
                cells = list(csv.DictReader(fh))
            self.assertEqual(len(cells), 30)

            report = json.loads((out / "loza_audit_report.json").read_bytes())
            self.assertEqual(report["counts"]["placentas_collected"], 7)
            self.assertEqual(report["counts"]["placentas_retained"], 5)
            self.assertEqual(report["counts"]["placentas_excluded"], 2)
            self.assertEqual(report["counts"]["maternal_analyte_sampled_trials"], 2)
            self.assertEqual(report["counts"]["validated_observations"], 20)
            self.assertEqual(report["counts"]["validated_measurement_pairs"], 5)
            self.assertFalse(report["perfusion_comparability_gaps"]["antipyrine_concentrations_tabulated"])
            self.assertFalse(report["perfusion_comparability_gaps"]["per_cotyledon_volumes_tabulated"])

            dataset = json.loads((out / "input_dataset.json").read_bytes())
            validated = validate_dataset(dataset)
            self.assertEqual(len(validated["observations"]), 20)
            self.assertEqual(len(dataset["measurement_pairs"]), 5)
            self.assertEqual(len(dataset["cohort_coverage"]), 1)

    @requires_local_evidence(LOCAL_REL)
    def test_deterministic_publication_and_exclusive_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            o1, o2 = Path(tmp) / "o1", Path(tmp) / "o2"
            audit_loza_source(LOCAL_XML, o1)
            audit_loza_source(LOCAL_XML, o2)
            for name in sorted(p.name for p in o1.iterdir()):
                self.assertEqual((o1 / name).read_bytes(), (o2 / name).read_bytes(), name)
            with self.assertRaisesRegex(InputError, "already exists"):
                audit_loza_source(LOCAL_XML, o1)

    @requires_local_evidence(LOCAL_REL)
    def test_cli_round_trip_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-loza"
            rc = main(["audit-loza-source", "--source", str(LOCAL_XML), "--out", str(out)])
            self.assertEqual(rc, 0)
            moved = Path(tmp) / "relocated"
            shutil.copytree(out, moved)
            shutil.rmtree(out)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-loza-source", checked["rerun_command"])

    @requires_local_evidence(LOCAL_REL)
    def test_rejects_one_byte_xml_tamper_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            tampered = Path(tmp) / "tampered.xml"
            tampered.write_bytes(LOCAL_XML.read_bytes() + b" ")
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "size/hash"):
                audit_loza_source(tampered, out)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
