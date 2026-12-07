import contextlib
import csv
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.nanog_embryo_source import (
    MOESM9_BYTES,
    MOESM9_PATH,
    MOESM9_SHA256,
    MOESM10_BYTES,
    MOESM10_PATH,
    MOESM10_SHA256,
    MOESM16_BYTES,
    MOESM16_PATH,
    MOESM16_SHA256,
    XML_BYTES,
    XML_PATH,
    XML_SHA256,
    audit_nanog_embryo_source,
)
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / XML_PATH
LOCAL_M9 = ROOT / MOESM9_PATH
LOCAL_M10 = ROOT / MOESM10_PATH
LOCAL_M16 = ROOT / MOESM16_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "nanog_2026_human_embryo_epiblast.json"


class NanogEmbryoSourceAuditTests(unittest.TestCase):
    def test_inventory_guards_and_missing_files_rejected_without_publishing(self):
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inventory["review_status"], "candidate")
        self.assertEqual(inventory["human_review"], "pending")
        self.assertIs(inventory["evidence_md_promoted"], False)
        self.assertIs(inventory["author_contact"], False)
        self.assertEqual(inventory["biological_gate_changes"], 0)
        self.assertIs(inventory["redistributed_in_git"], False)
        self.assertEqual(inventory["audit_module"], "src/wombmodels/nanog_embryo_source.py")
        self.assertEqual(inventory["audit_report"], "NON_EXTEND_AP_AND_G1_G2_FORENSIC_AUDITS_2026-12-07.md")
        self.assertEqual(inventory["audited_cells"]["moesm9_total"], 178)
        self.assertEqual(inventory["local_artifact_pins"]["xml"]["sha256"], XML_SHA256)
        self.assertEqual(inventory["local_artifact_pins"]["moesm9"]["sha256"], MOESM9_SHA256)
        self.assertEqual(inventory["local_artifact_pins"]["moesm10"]["sha256"], MOESM10_SHA256)
        self.assertEqual(inventory["local_artifact_pins"]["moesm16"]["sha256"], MOESM16_SHA256)
        self.assertEqual(inventory["local_artifact_pins"]["xml"]["size_bytes"], XML_BYTES)
        self.assertEqual(inventory["local_artifact_pins"]["moesm9"]["size_bytes"], MOESM9_BYTES)
        self.assertEqual(inventory["local_artifact_pins"]["moesm10"]["size_bytes"], MOESM10_BYTES)
        self.assertEqual(inventory["local_artifact_pins"]["moesm16"]["size_bytes"], MOESM16_BYTES)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_nanog_embryo_source(
                    Path(tmp) / "missing.xml",
                    Path(tmp) / "m9.xlsx",
                    Path(tmp) / "m10.xlsx",
                    Path(tmp) / "m16.xlsx",
                    out,
                )
            self.assertFalse(out.exists())

    def test_tampered_file_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            f1 = Path(tmp) / "a.xml"
            f2 = Path(tmp) / "b.xlsx"
            f3 = Path(tmp) / "c.xlsx"
            f4 = Path(tmp) / "d.xlsx"
            for f in (f1, f2, f3, f4):
                f.write_bytes(b"tampered")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_nanog_embryo_source(f1, f2, f3, f4, out)
            self.assertFalse(out.exists())

    def test_symlink_source_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real.xml"
            real.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(real)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_nanog_embryo_source(link, real, real, real, out)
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
                    "audit-nanog-embryo-source",
                    "--xml", str(fake),
                    "--moesm9", str(fake),
                    "--moesm10", str(fake),
                    "--moesm16", str(fake),
                    "--out", str(out),
                ])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("nanog-embryo-2026-nature-2026-12-07")
    def test_audits_moesm9_10_16_and_flags_all_8_forensic_catches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_nanog_embryo_source(LOCAL_XML, LOCAL_M9, LOCAL_M10, LOCAL_M16, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 178)
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 15)
            self.assertFalse(receipt["metadata"]["model_calibration_performed"])

            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["workbook_cell_counts"]["moesm9_total"], 178)
            self.assertEqual(report["workbook_cell_counts"]["moesm10_total"], 17_959)
            self.assertEqual(report["workbook_cell_counts"]["moesm16_total"], 111)
            self.assertEqual(len(report["forensic_checks"]), 8)

            rc = report["recomputed_checks"]
            self.assertTrue(rc["all_five_count_panels_p_gt_0_05"])
            self.assertAlmostEqual(
                rc["fig1_count_panel_stats"]["nanog_positive_cells"]["welch_p_two_tailed"], 0.06566, places=5
            )
            self.assertTrue(rc["control_embryo5_zero_icm_coded_0_0"])
            self.assertAlmostEqual(rc["ctrl5_nanog_pct_welch_p_distortion_ratio"], 6.18, places=2)
            self.assertAlmostEqual(rc["ctrl5_gata4_pct_welch_p_distortion_ratio"], 2.64, places=2)
            self.assertTrue(rc["methods_student_sd_vs_fig1_welch_sem_contradiction"])
            self.assertTrue(rc["fig1i_primitive_ectoderm_typo"])
            self.assertTrue(rc["text_cites_ext3i_while_moesm16_holds_4c"])
            self.assertTrue(rc["moesm10_fig2d_identical_to_moesm16_ext4e"])
            self.assertEqual(rc["unassigned_nuclei_total"], 58)
            self.assertEqual(rc["embryos_with_unassigned_nuclei"], 13)
            self.assertEqual(rc["fig2a_total_biopsies"], 46)
            self.assertEqual(rc["fig2a_uniform_hom_blastocysts"], [4, 7, 8])
            self.assertEqual(rc["fig2a_lysed_blastocysts"], [12])

            with (out / "moesm9_embryo_counts.csv").open(encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 15)

    @requires_local_evidence("nanog-embryo-2026-nature-2026-12-07")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_nanog_embryo_source(LOCAL_XML, LOCAL_M9, LOCAL_M10, LOCAL_M16, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 3)
            intake = json.loads((val_out / "observation_intake_report.json").read_text(encoding="utf-8"))
            self.assertEqual([c["status"] for c in intake["cohort_coverage_checks"]], ["matches"] * 3)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("nanog-embryo-2026-nature-2026-12-07")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            moved = Path(tmp) / "relocated"
            audit_nanog_embryo_source(LOCAL_XML, LOCAL_M9, LOCAL_M10, LOCAL_M16, first)
            audit_nanog_embryo_source(LOCAL_XML, LOCAL_M9, LOCAL_M10, LOCAL_M16, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "moesm9_embryo_counts.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-nanog-embryo-source", checked["rerun_command"])

    @requires_local_evidence("nanog-embryo-2026-nature-2026-12-07")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = main([
                    "audit-nanog-embryo-source",
                    "--xml", str(LOCAL_XML),
                    "--moesm9", str(LOCAL_M9),
                    "--moesm10", str(LOCAL_M10),
                    "--moesm16", str(LOCAL_M16),
                    "--out", str(out),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
