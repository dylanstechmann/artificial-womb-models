"""Tests for the Castaldi, Davey, Flake et al. (2025, PMC12696492) CHOP EXTEND audit."""
import csv
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import KNOWN_BUNDLE_KINDS, verify_bundle
from wombmodels.castaldi_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_castaldi_source,
)
from wombmodels.cli import main
from wombmodels.observations import validate_dataset

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
LOCAL_DIR = "castaldi-2025-extend-cord-traction-2026-12-06"


class CastaldiExtendAuditTests(unittest.TestCase):
    def test_inventories_are_valid_candidate_records_without_git_xml_redistribution(self):
        inv_dir = ROOT / "config" / "source_inventories"
        cast_inv = json.loads((inv_dir / "castaldi_2025_extend_cord_traction.json").read_text(encoding="utf-8"))
        perf_inv = json.loads((inv_dir / "ex_vivo_perfusion_2025_oa_screen.json").read_text(encoding="utf-8"))

        for inv in (cast_inv, perf_inv):
            self.assertEqual(inv["review_status"], "candidate")
            self.assertEqual(inv["human_review"], "pending")
            self.assertFalse(inv["author_contact"])
            self.assertFalse(inv["evidence_md_promoted"])

        self.assertEqual(cast_inv["pinned_local_artifact"]["sha256"], SOURCE_SHA256)
        self.assertEqual(cast_inv["pinned_local_artifact"]["size_bytes"], SOURCE_BYTES)
        self.assertFalse(cast_inv["pinned_local_artifact"]["redistributed_in_git"])
        self.assertEqual(cast_inv["audited_structure"]["table1_literal_cells"], 56)
        self.assertEqual(cast_inv["audited_structure"]["fetal_lambs_n"], 3)
        self.assertEqual(cast_inv["audited_structure"]["total_traction_experiments"], 29)
        self.assertEqual(len(perf_inv["records"]), 2)

    def test_bundle_kind_is_registered(self):
        self.assertIn("published_endpoint_source_audit", KNOWN_BUNDLE_KINDS)

    def test_rejects_tampered_xml_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_xml = Path(tmp) / "bad.xml"
            bad_xml.write_bytes(b"<article/>")
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "size/hash"):
                audit_castaldi_source(bad_xml, out)
            self.assertFalse(out.exists())

    def test_rejects_symlink_xml_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            real_xml = Path(tmp) / "real.xml"
            real_xml.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            os.symlink(real_xml, link)
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "non-symlink"):
                audit_castaldi_source(link, out)
            self.assertFalse(out.exists())

    @requires_local_evidence(LOCAL_DIR)
    def test_extracts_all_56_table1_cells_catches_all_four_anomalies_and_validates_dataset(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "castaldi-audit"
            receipt = audit_castaldi_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 56)

            with (out / "table1_source_cells.csv").open(encoding="utf-8", newline="") as fh:
                cells = list(csv.DictReader(fh))
            self.assertEqual(len(cells), 56)

            report = json.loads((out / "castaldi_audit_report.json").read_bytes())
            self.assertEqual(report["counts"]["fetal_lambs_n"], 3)
            self.assertEqual(report["counts"]["total_traction_experiments"], 29)
            self.assertEqual(report["counts"]["rows_with_p_value_discrepancy"], 1)
            self.assertEqual(report["counts"]["rows_with_t_sq_vs_anova_gap"], 1)
            self.assertEqual(report["counts"]["rows_with_bracket_incompatible_with_95ci"], 8)
            self.assertTrue(report["forensic_findings"]["anova_header_misprint_t_instead_of_f"])
            self.assertTrue(report["forensic_findings"]["asymmetric_brackets_mislabeled_as_95ci"])

            dataset = json.loads((out / "input_dataset.json").read_bytes())
            validated = validate_dataset(dataset)
            self.assertEqual(len(validated["observations"]), 16)
            self.assertEqual(len(dataset["measurement_pairs"]), 8)
            self.assertEqual(len(dataset["cohort_coverage"]), 1)

    @requires_local_evidence(LOCAL_DIR)
    def test_deterministic_publication_and_exclusive_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            o1, o2 = Path(tmp) / "o1", Path(tmp) / "o2"
            audit_castaldi_source(LOCAL_XML, o1)
            audit_castaldi_source(LOCAL_XML, o2)
            for name in sorted(p.name for p in o1.iterdir()):
                self.assertEqual((o1 / name).read_bytes(), (o2 / name).read_bytes(), name)
            with self.assertRaisesRegex(InputError, "already exists"):
                audit_castaldi_source(LOCAL_XML, o1)

    @requires_local_evidence(LOCAL_DIR)
    def test_cli_round_trip_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-castaldi"
            rc = main(["audit-castaldi-source", "--source", str(LOCAL_XML), "--out", str(out)])
            self.assertEqual(rc, 0)
            moved = Path(tmp) / "relocated"
            shutil.copytree(out, moved)
            shutil.rmtree(out)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-castaldi-source", checked["rerun_command"])

    @requires_local_evidence(LOCAL_DIR)
    def test_rejects_one_byte_xml_tamper_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            tampered = Path(tmp) / "tampered.xml"
            tampered.write_bytes(LOCAL_XML.read_bytes() + b" ")
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "size/hash"):
                audit_castaldi_source(tampered, out)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
