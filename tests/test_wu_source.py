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
from wombmodels.observations import observation_report
from wombmodels.wu_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_wu_source,
)

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "wu_2026_mca_cerebral_hemodynamics.json"


class WuSourceAuditTests(unittest.TestCase):
    def test_missing_xml_rejected_without_publishing(self):
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inventory["review_status"], "candidate")
        self.assertEqual(inventory["human_review"], "pending")
        self.assertIs(inventory["evidence_md_promoted"], False)
        self.assertIs(inventory["author_contact"], False)
        self.assertEqual(inventory["biological_gate_changes"], 0)
        self.assertIs(inventory["redistributed_in_git"], False)
        self.assertEqual(inventory["audit_module"], "src/wombmodels/wu_source.py")
        self.assertEqual(inventory["audit_report"], "T35_LEAN_MASS_AND_CEREBRAL_HEMODYNAMICS_AUDITS_2026-12-06.md")
        self.assertEqual(
            inventory["audited_cells"],
            {
                "table1_thead": 2,
                "table1_tbody": 30,
                "table2_thead": 20,
                "table2_tbody": 50,
                "table3_thead": 20,
                "table3_tbody": 50,
                "table_a1_thead": 5,
                "table_a1_tbody": 25,
                "table_a2_thead": 5,
                "table_a2_tbody": 20,
                "thead_total": 52,
                "tbody_total": 175,
                "total": 227,
            },
        )
        self.assertEqual(inventory["local_artifact_pin"]["relative_path"], SOURCE_PATH)
        self.assertEqual(inventory["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)
        self.assertEqual(inventory["local_artifact_pin"]["sha256"], SOURCE_SHA256)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_wu_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_wu_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_wu_source(link, out)
            self.assertFalse(out.exists())

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main(["audit-wu-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("wu-2026-mca-cerebral-hemodynamics-2026-12-06")
    def test_extracts_all_227_cells_and_flags_all_6_forensic_catches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_wu_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["source_sha256"], SOURCE_SHA256)
            self.assertEqual(receipt["metadata"]["source_review_status"], "candidate")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 227)
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 0)
            self.assertFalse(receipt["metadata"]["model_calibration_performed"])

            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["source_bytes"], SOURCE_BYTES)
            self.assertEqual(
                report["table_cell_counts"],
                {
                    "table1_thead": 2,
                    "table1_tbody": 30,
                    "table1_total": 32,
                    "table2_thead": 20,
                    "table2_tbody": 50,
                    "table2_total": 70,
                    "table3_thead": 20,
                    "table3_tbody": 50,
                    "table3_total": 70,
                    "table_a1_thead": 5,
                    "table_a1_tbody": 25,
                    "table_a1_total": 30,
                    "table_a2_thead": 5,
                    "table_a2_tbody": 20,
                    "table_a2_total": 25,
                    "thead_total": 52,
                    "tbody_total": 175,
                    "total": 227,
                },
            )
            self.assertEqual(report["observation_count"], 94)
            self.assertEqual(report["cohort_coverage_count"], 3)
            self.assertEqual(report["human_review_status"], "pending")
            self.assertFalse(report["evidence_md_promoted"])
            self.assertFalse(report["model_calibration_performed"])

            recomputed = report["recomputed_checks"]
            self.assertEqual(recomputed["enrolled_infants_n"], 40)
            self.assertEqual(recomputed["total_examinations_n"], 318)
            self.assertEqual(recomputed["table2_pma_datasets_sum"], 194)
            self.assertEqual(recomputed["table3_weight_datasets_sum"], 190)
            self.assertEqual(recomputed["missing_weight_datasets_n"], 4)
            self.assertEqual(recomputed["results_psv_weight_beta"], 1.00)
            self.assertEqual(recomputed["table_a1_psv_weight_beta"], 1.01)
            self.assertEqual(recomputed["results_mv_weight_beta"], 0.40)
            self.assertEqual(recomputed["table_a1_mv_weight_beta"], 0.41)
            self.assertTrue(recomputed["table_a1_pma_header_omits_per_week"])
            self.assertTrue(recomputed["table_a1_edv_comma_decimal"])
            self.assertTrue(recomputed["table_a1_edv_clones_pi_values"])
            self.assertEqual(recomputed["table_a1_psv_weight_ci_midpoint"], 0.975)
            self.assertEqual(recomputed["table_a1_psv_weight_ci_asymmetry"], 0.07)
            self.assertTrue(recomputed["table_a1_ri_pma_degenerate_ci"])
            self.assertTrue(recomputed["table_a1_ri_weight_degenerate_ci"])
            self.assertEqual(recomputed["table2_37_38wk_ri_ratio_of_means"], 0.791)
            self.assertEqual(recomputed["table2_37_38wk_ri_diff"], 0.091)
            self.assertTrue(recomputed["jensen_inequality_caveat_documented"])
            self.assertTrue(recomputed["ftoe_missing_parentheses_typo"])
            self.assertTrue(recomputed["forster_edv_13_0_pm_5_5_overlaps_wu_37_38wk"])

            by_id = {row["check_id"]: row["status"] for row in report["forensic_checks"]}
            self.assertEqual(len(by_id), 6)
            self.assertEqual(by_id["undisclosed_194_to_190_missing_weight_datasets"], "4_missing_datasets_verified")
            self.assertEqual(by_id["asymmetric_wald_ci_psv_concurrent_weight"], "asymmetric_ci_verified")
            self.assertEqual(by_id["degenerate_ri_confidence_intervals"], "degenerate_ci_verified")
            self.assertEqual(
                by_id["table2_37_38wk_ri_ratio_of_means_outlier_jensen_caveat"],
                "ratio_of_means_outlier_with_jensen_caveat",
            )

            with (out / "tables_all_cells.csv").open(encoding="utf-8", newline="") as fh:
                cells = list(csv.DictReader(fh))
            self.assertEqual(len(cells), 227)
            self.assertEqual(sum(1 for c in cells if c["section"] == "thead"), 52)
            self.assertEqual(sum(1 for c in cells if c["section"] == "tbody"), 175)

            dataset = json.loads((out / "candidate_observations.json").read_text(encoding="utf-8"))
            self.assertEqual(len(dataset["observations"]), 94)
            self.assertEqual(len(dataset["cohort_coverage"]), 3)

    @requires_local_evidence("wu-2026-mca-cerebral-hemodynamics-2026-12-06")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_wu_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 3)
            intake_report = json.loads((val_out / "observation_intake_report.json").read_text(encoding="utf-8"))
            self.assertEqual([c["status"] for c in intake_report["cohort_coverage_checks"]], ["matches"] * 3)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("wu-2026-mca-cerebral-hemodynamics-2026-12-06")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            moved = Path(tmp) / "relocated"
            audit_wu_source(LOCAL_XML, first)
            audit_wu_source(LOCAL_XML, second)
            for fname in (
                "source_audit_summary.json",
                "candidate_observations.json",
                "tables_all_cells.csv",
                "ratio_of_means_audit.csv",
                "receipt.json",
            ):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-wu-source", checked["rerun_command"])

    @requires_local_evidence("wu-2026-mca-cerebral-hemodynamics-2026-12-06")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_source = Path(tmp) / "cli-source"
            out_xml = Path(tmp) / "cli-xml"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(["audit-wu-source", "--source", str(LOCAL_XML), "--out", str(out_source)]),
                    0,
                )
                self.assertEqual(
                    main(["audit-wu-source", "--xml", str(LOCAL_XML), "--out", str(out_xml)]),
                    0,
                )
            self.assertTrue(verify_bundle(out_source, strict=True)["bytes_verified"])
            self.assertTrue(verify_bundle(out_xml, strict=True)["bytes_verified"])
            self.assertEqual((out_source / "receipt.json").read_bytes(), (out_xml / "receipt.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
