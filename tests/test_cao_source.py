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
from wombmodels.cao_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_cao_source,
)
from wombmodels.cli import main
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "cao_2025_extend_circuit_resistance.json"


class CaoSourceAuditTests(unittest.TestCase):
    def test_missing_xml_rejected_without_publishing(self):
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inventory["review_status"], "candidate")
        self.assertEqual(inventory["human_review"], "pending")
        self.assertIs(inventory["evidence_md_promoted"], False)
        self.assertIs(inventory["author_contact"], False)
        self.assertEqual(inventory["biological_gate_changes"], 0)
        self.assertIs(inventory["redistributed_in_git"], False)
        self.assertEqual(inventory["audit_module"], "src/wombmodels/cao_source.py")
        self.assertEqual(inventory["audit_report"], "EXTEND_RESISTANCE_AND_SUB600G_OUTCOMES_AUDITS_2026-12-06.md")
        self.assertEqual(inventory["audited_cells"], {"table1_thead": 9, "table1_tbody": 72, "total": 81})
        self.assertEqual(inventory["local_artifact_pin"]["relative_path"], SOURCE_PATH)
        self.assertEqual(inventory["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)
        self.assertEqual(inventory["local_artifact_pin"]["sha256"], SOURCE_SHA256)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_cao_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_cao_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_cao_source(link, out)
            self.assertFalse(out.exists())

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
                main(["audit-cao-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)

    @requires_local_evidence("cao-2025-extend-circuit-resistance-2026-12-06")
    def test_extracts_all_81_cells_and_flags_all_5_forensic_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_cao_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["source_sha256"], SOURCE_SHA256)
            self.assertEqual(receipt["metadata"]["source_review_status"], "candidate")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 81)
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 7)
            self.assertFalse(receipt["metadata"]["model_calibration_performed"])

            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["source_bytes"], SOURCE_BYTES)
            self.assertEqual(report["cohort_window_status"], "unresolved")
            self.assertEqual(report["disposition_completeness"], "partial")
            self.assertEqual(report["selection_accounting_status"], "post_selection_only")
            self.assertEqual(
                report["table_cell_counts"],
                {"table1_thead": 9, "table1_tbody": 72, "table1_total": 81, "total": 81},
            )
            self.assertEqual(report["observation_count"], 35)
            self.assertEqual(report["measurement_pair_count"], 7)
            self.assertEqual(report["cohort_coverage_count"], 1)
            self.assertEqual(report["human_review_status"], "pending")
            self.assertFalse(report["evidence_md_promoted"])
            self.assertFalse(report["model_calibration_performed"])

            recomputed = report["recomputed_checks"]
            self.assertEqual(len(recomputed["table1_numeric_rows"]), 5)
            self.assertTrue(all(row["exact_2dp_match"] for row in recomputed["table1_numeric_rows"]))
            self.assertEqual(
                [row["printed_mean_sd"] for row in recomputed["table1_numeric_rows"]],
                ["94.00 ± 1.15", "2.14 ± 0.90", "0.90 ± 0.05", "0.86 ± 0.05", "16.43 ± 8.02"],
            )
            self.assertEqual(recomputed["studied_before_day3_lambs"], [2, 3, 4, 6])
            self.assertEqual(recomputed["reached_28d_lambs"], [])
            self.assertEqual(recomputed["premature_death_lambs"], [2, 4])
            self.assertEqual(recomputed["omitted_supplement_href"], "PD-45-795-s001.docx")
            self.assertEqual(
                recomputed["xml_prose_typos"],
                ["2Increase", "State 2225", "State 3200", "State 4300"],
            )
            self.assertTrue(recomputed["vitara_biomedical_coi"])

            by_id = {row["check_id"]: row["status"] for row in report["forensic_checks"]}
            self.assertEqual(len(by_id), 5)
            self.assertEqual(by_id["table1_exact_mean_sd_reconciliation"], "all_5_numeric_rows_reconciled")
            self.assertEqual(
                by_id["post_selection_denominator_and_protocol_deviations"],
                "post_selection_only_with_day1_2_and_zero_28d",
            )
            self.assertEqual(
                by_id["t35_hemodynamic_shunt_and_flat_hr_masking"],
                "rvco_cco_drop_with_flat_hr_and_mca_pi_verified",
            )
            self.assertEqual(
                by_id["missing_supplementary_tables_and_jats_xml_defects"],
                "external_docx_omitted_and_prose_typos_verified",
            )
            self.assertEqual(
                by_id["unblinded_single_sonographer_and_vitara_coi"],
                "methodological_bias_and_coi_recorded",
            )

            with (out / "table1_cells.csv").open(encoding="utf-8", newline="") as fh:
                cells = list(csv.DictReader(fh))
            self.assertEqual(len(cells), 81)
            self.assertEqual(sum(1 for c in cells if c["section"] == "thead"), 9)
            self.assertEqual(sum(1 for c in cells if c["section"] == "tbody"), 72)
            lamb2 = [c["source_value_literal"] for c in cells if c["column_header"] == "2"]
            lamb4 = [c["source_value_literal"] for c in cells if c["column_header"] == "4"]
            self.assertEqual(lamb2, ["2", "92", "1", "0.80", "0.78", "M", "12/10", "14", "7"])
            self.assertEqual(lamb4, ["4", "94", "1", "0.94", "0.92", "F", "12/12", "14", "4"])

            dataset = json.loads((out / "candidate_observations.json").read_text(encoding="utf-8"))
            self.assertEqual(len(dataset["observations"]), 35)
            self.assertEqual(len(dataset["measurement_pairs"]), 7)
            self.assertTrue(all(p["pair_type"] == "before_after" for p in dataset["measurement_pairs"]))
            self.assertEqual(len(dataset["cohort_coverage"]), 1)
            self.assertEqual(dataset["cohort_coverage"][0]["cohort_window_status"], "unresolved")
            self.assertEqual(dataset["cohort_coverage"][0]["disposition_completeness"], "partial")

    @requires_local_evidence("cao-2025-extend-circuit-resistance-2026-12-06")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_cao_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 1)
            intake_report = json.loads((val_out / "observation_intake_report.json").read_text(encoding="utf-8"))
            self.assertEqual(intake_report["measurement_pairing"]["n_pairs"], 7)
            self.assertEqual(
                [c["status"] for c in intake_report["cohort_coverage_checks"]],
                ["not_assessed"],
            )
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("cao-2025-extend-circuit-resistance-2026-12-06")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            moved = Path(tmp) / "relocated"
            audit_cao_source(LOCAL_XML, first)
            audit_cao_source(LOCAL_XML, second)
            for fname in (
                "source_audit_summary.json",
                "candidate_observations.json",
                "table1_cells.csv",
                "receipt.json",
            ):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-cao-source", checked["rerun_command"])

    @requires_local_evidence("cao-2025-extend-circuit-resistance-2026-12-06")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_source = Path(tmp) / "cli-source"
            out_xml = Path(tmp) / "cli-xml"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(["audit-cao-source", "--source", str(LOCAL_XML), "--out", str(out_source)]),
                    0,
                )
                self.assertEqual(
                    main(["audit-cao-source", "--xml", str(LOCAL_XML), "--out", str(out_xml)]),
                    0,
                )
            self.assertTrue(verify_bundle(out_source, strict=True)["bytes_verified"])
            self.assertTrue(verify_bundle(out_xml, strict=True)["bytes_verified"])
            self.assertEqual((out_source / "receipt.json").read_bytes(), (out_xml / "receipt.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
