import contextlib
import csv
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.binder_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_binder_source,
)
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "binder_2025_fat_free_mass_neurodev.json"
ADDENDUM_PATH = ROOT / "config" / "source_inventories" / "non_extend_ap_and_fetal_sheep_oa_addendum_2026_12_06.json"


class BinderSourceAuditTests(unittest.TestCase):
    def test_missing_xml_rejected_without_publishing(self):
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inventory["review_status"], "candidate")
        self.assertEqual(inventory["human_review"], "pending")
        self.assertIs(inventory["evidence_md_promoted"], False)
        self.assertIs(inventory["author_contact"], False)
        self.assertEqual(inventory["biological_gate_changes"], 0)
        self.assertIs(inventory["redistributed_in_git"], False)
        self.assertEqual(inventory["audit_module"], "src/wombmodels/binder_source.py")
        self.assertEqual(inventory["audit_report"], "T35_LEAN_MASS_AND_CEREBRAL_HEMODYNAMICS_AUDITS_2026-12-06.md")
        self.assertEqual(
            inventory["audited_cells"],
            {
                "table1_thead": 2,
                "table1_tbody": 67,
                "table2_thead": 2,
                "table2_tbody": 72,
                "table3_thead": 11,
                "table3_tbody": 119,
                "thead_total": 15,
                "tbody_total": 258,
                "total": 273,
            },
        )
        self.assertEqual(inventory["local_artifact_pin"]["relative_path"], SOURCE_PATH)
        self.assertEqual(inventory["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)
        self.assertEqual(inventory["local_artifact_pin"]["sha256"], SOURCE_SHA256)

        addendum = json.loads(ADDENDUM_PATH.read_text(encoding="utf-8"))
        self.assertEqual(addendum["review_status"], "candidate")
        self.assertEqual(addendum["human_review"], "pending")
        self.assertIs(addendum["evidence_md_promoted"], False)
        self.assertEqual(len(addendum["candidates"]), 5)
        self.assertEqual(
            {c["pmcid"] for c in addendum["candidates"]},
            {"PMC12478335", "PMC12411662", "PMC12417390", "PMC11306982", "PMC13252918"},
        )

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_binder_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_binder_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_binder_source(link, out)
            self.assertFalse(out.exists())

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main(["audit-binder-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("binder-2025-fat-free-mass-neurodev-2026-12-06")
    def test_extracts_all_273_cells_and_flags_all_14_forensic_catches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_binder_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["source_sha256"], SOURCE_SHA256)
            self.assertEqual(receipt["metadata"]["source_review_status"], "candidate")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 273)
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 0)
            self.assertFalse(receipt["metadata"]["model_calibration_performed"])

            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["source_bytes"], SOURCE_BYTES)
            self.assertEqual(
                report["table_cell_counts"],
                {
                    "table1_thead": 2,
                    "table1_tbody": 67,
                    "table1_total": 69,
                    "table2_thead": 2,
                    "table2_tbody": 72,
                    "table2_total": 74,
                    "table3_thead": 11,
                    "table3_tbody": 119,
                    "table3_total": 130,
                    "thead_total": 15,
                    "tbody_total": 258,
                    "total": 273,
                },
            )
            self.assertEqual(report["observation_count"], 53)
            self.assertEqual(report["cohort_coverage_count"], 3)
            self.assertEqual(report["human_review_status"], "pending")
            self.assertFalse(report["evidence_md_promoted"])
            self.assertFalse(report["model_calibration_performed"])

            recomputed = report["recomputed_checks"]
            self.assertEqual(recomputed["screened_n"], 139)
            self.assertEqual(recomputed["included_n"], 105)
            self.assertEqual(recomputed["excluded_total_n"], 34)
            self.assertEqual(recomputed["table1_mislabeled_mean_ci_rows"], 6)
            self.assertEqual(recomputed["table2_mislabeled_mean_ci_rows"], 5)
            self.assertTrue(recomputed["table2_hc_change_outside_interval"])
            self.assertEqual(recomputed["human_milk_count_n"], 72)
            self.assertEqual(recomputed["human_milk_table1_pct"], 69.0)
            self.assertEqual(recomputed["human_milk_exact_pct"], 68.57)
            self.assertEqual(recomputed["table2_2yr_motor_median"], 89.0)
            self.assertEqual(recomputed["table2_3yr_cognition_median"], 90.0)
            self.assertEqual(recomputed["total_correlation_cells"], 45)
            self.assertEqual(recomputed["flagged_cell_count"], 11)
            self.assertEqual(len(report["table3_fisher_z_flagged"]), 11)
            self.assertLessEqual(recomputed["change_implied_n_max"], 78.5)
            self.assertGreaterEqual(recomputed["change_missingness_pct_min"], 25.0)
            self.assertEqual(recomputed["estimated_median_occurrences"], 11)
            self.assertEqual(recomputed["supplementary_table_s1_href"], "41390_2025_4557_MOESM1_ESM.pdf")
            self.assertEqual(recomputed["xml_table_wrap_count"], 3)

            by_id = {row["check_id"]: row["status"] for row in report["forensic_checks"]}
            self.assertEqual(len(by_id), 14)
            self.assertEqual(by_id["smoking_gun_mean_ci_headers_actually_median_iqr"], "header_mislabeling_proved")
            self.assertEqual(by_id["table2_outside_interval_hc_zscore_change"], "mathematical_impossibility_verified")
            self.assertEqual(by_id["table3_fisher_z_11_of_45_cells_flagged"], "11_of_45_cells_flagged")
            self.assertEqual(by_id["undisclosed_change_score_and_bayley_missingness"], "implied_n_missingness_verified")

            with (out / "tables_1_to_3_cells.csv").open(encoding="utf-8", newline="") as fh:
                cells = list(csv.DictReader(fh))
            self.assertEqual(len(cells), 273)
            self.assertEqual(sum(1 for c in cells if c["section"] == "thead"), 15)
            self.assertEqual(sum(1 for c in cells if c["section"] == "tbody"), 258)

            dataset = json.loads((out / "candidate_observations.json").read_text(encoding="utf-8"))
            self.assertEqual(len(dataset["observations"]), 53)
            self.assertEqual(len(dataset["cohort_coverage"]), 3)

    @requires_local_evidence("binder-2025-fat-free-mass-neurodev-2026-12-06")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_binder_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 3)
            intake_report = json.loads((val_out / "observation_intake_report.json").read_text(encoding="utf-8"))
            self.assertEqual([c["status"] for c in intake_report["cohort_coverage_checks"]], ["matches"] * 3)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("binder-2025-fat-free-mass-neurodev-2026-12-06")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            moved = Path(tmp) / "relocated"
            audit_binder_source(LOCAL_XML, first)
            audit_binder_source(LOCAL_XML, second)
            for fname in (
                "source_audit_summary.json",
                "candidate_observations.json",
                "tables_1_to_3_cells.csv",
                "table3_fisher_z_audit.csv",
                "receipt.json",
            ):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-binder-source", checked["rerun_command"])

    @requires_local_evidence("binder-2025-fat-free-mass-neurodev-2026-12-06")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_source = Path(tmp) / "cli-source"
            out_xml = Path(tmp) / "cli-xml"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(["audit-binder-source", "--source", str(LOCAL_XML), "--out", str(out_source)]),
                    0,
                )
                self.assertEqual(
                    main(["audit-binder-source", "--xml", str(LOCAL_XML), "--out", str(out_xml)]),
                    0,
                )
            self.assertTrue(verify_bundle(out_source, strict=True)["bytes_verified"])
            self.assertTrue(verify_bundle(out_xml, strict=True)["bytes_verified"])
            self.assertEqual((out_source / "receipt.json").read_bytes(), (out_xml / "receipt.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
