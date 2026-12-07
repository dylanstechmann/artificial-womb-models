import contextlib
import csv
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bioprinted_trophoblast_source import (
    XLSX_BYTES,
    XLSX_PATH,
    XLSX_SHA256,
    XML_BYTES,
    XML_PATH,
    XML_SHA256,
    audit_bioprinted_trophoblast_source,
)
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / XML_PATH
LOCAL_XLSX = ROOT / XLSX_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "bioprinted_2025_trophoblast_organoids.json"


class BioprintedTrophoblastSourceAuditTests(unittest.TestCase):
    def test_inventory_guards_and_missing_files_rejected_without_publishing(self):
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inventory["review_status"], "candidate")
        self.assertEqual(inventory["human_review"], "pending")
        self.assertIs(inventory["evidence_md_promoted"], False)
        self.assertIs(inventory["author_contact"], False)
        self.assertEqual(inventory["biological_gate_changes"], 0)
        self.assertIs(inventory["redistributed_in_git"], False)
        self.assertEqual(inventory["audit_module"], "src/wombmodels/bioprinted_trophoblast_source.py")
        self.assertEqual(inventory["audit_report"], "NON_EXTEND_AP_AND_G1_G2_FORENSIC_AUDITS_2026-12-07.md")
        self.assertEqual(inventory["audited_cells"], {"moesm8_sheets": 29, "moesm8_populated_cells": 1442})
        self.assertEqual(inventory["local_artifact_pins"]["xml"]["sha256"], XML_SHA256)
        self.assertEqual(inventory["local_artifact_pins"]["xml"]["size_bytes"], XML_BYTES)
        self.assertEqual(inventory["local_artifact_pins"]["moesm8"]["sha256"], XLSX_SHA256)
        self.assertEqual(inventory["local_artifact_pins"]["moesm8"]["size_bytes"], XLSX_BYTES)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_bioprinted_trophoblast_source(Path(tmp) / "missing.xml", Path(tmp) / "missing.xlsx", out)
            self.assertFalse(out.exists())

    def test_tampered_file_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            f1 = Path(tmp) / "a.xml"
            f2 = Path(tmp) / "b.xlsx"
            f1.write_bytes(b"<article>bad</article>")
            f2.write_bytes(b"PK\x03\x04")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_bioprinted_trophoblast_source(f1, f2, out)
            self.assertFalse(out.exists())

    def test_symlink_source_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real.xml"
            real.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(real)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_bioprinted_trophoblast_source(link, real, out)
            self.assertFalse(out.exists())

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake"
            fake.write_bytes(b"x")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main([
                    "audit-bioprinted-trophoblast-source",
                    "--xml", str(fake),
                    "--workbook", str(fake),
                    "--out", str(out),
                ])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("bioprinted-trophoblast-2025-natcommun-2026-12-07")
    def test_audits_1442_cells_across_29_sheets_and_flags_all_8_catches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_bioprinted_trophoblast_source(LOCAL_XML, LOCAL_XLSX, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 1442)
            self.assertFalse(receipt["metadata"]["model_calibration_performed"])

            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["workbook_summary"]["sheet_count"], 29)
            self.assertEqual(report["workbook_summary"]["populated_cells_total"], 1442)
            self.assertEqual(len(report["forensic_checks"]), 8)

            rc = report["recomputed_checks"]
            self.assertEqual(len(rc["fig4d_vs_4e_mismatches"]), 1)
            mm = rc["fig4d_vs_4e_mismatches"][0]
            self.assertEqual(mm["row"], 19)
            self.assertEqual(mm["condition_4d"], "Metformin")
            self.assertAlmostEqual(mm["fig4d_value"], 0.802484, places=6)
            self.assertAlmostEqual(mm["fig4e_value"], 0.676458, places=6)
            self.assertAlmostEqual(mm["pct_diff"], -15.70, places=2)
            self.assertEqual(rc["fig3d_lod_cell_count"], 11)
            self.assertEqual(rc["fig1f_vs_supp1g_bioprint_deltas"], [0.0, -1.0, -1.0])
            self.assertEqual(rc["supp1g_day1_matrigel_zero_replicates"], 2)
            self.assertEqual(len(rc["n_equals_1_panels"]), 3)
            self.assertTrue(rc["cross_figure_fig4_to_supp3_reuse"])
            self.assertTrue(rc["ach3p_choriocarcinoma_hybrid_disclosed"])
            self.assertTrue(rc["fig6d_inverted_efficiency_formula"])
            self.assertEqual(rc["trailing_space_sheets"], ["Figure 2l "])

            with (out / "moesm8_sheet_summary.csv").open(encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 29)

    @requires_local_evidence("bioprinted-trophoblast-2025-natcommun-2026-12-07")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_bioprinted_trophoblast_source(LOCAL_XML, LOCAL_XLSX, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 1)
            intake = json.loads((val_out / "observation_intake_report.json").read_text(encoding="utf-8"))
            self.assertEqual([c["status"] for c in intake["cohort_coverage_checks"]], ["matches"])
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("bioprinted-trophoblast-2025-natcommun-2026-12-07")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            moved = Path(tmp) / "relocated"
            audit_bioprinted_trophoblast_source(LOCAL_XML, LOCAL_XLSX, first)
            audit_bioprinted_trophoblast_source(LOCAL_XML, LOCAL_XLSX, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "moesm8_sheet_summary.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-bioprinted-trophoblast-source", checked["rerun_command"])

    @requires_local_evidence("bioprinted-trophoblast-2025-natcommun-2026-12-07")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = main([
                    "audit-bioprinted-trophoblast-source",
                    "--xml", str(LOCAL_XML),
                    "--workbook", str(LOCAL_XLSX),
                    "--out", str(out),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
