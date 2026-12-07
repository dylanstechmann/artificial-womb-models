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
from wombmodels.jernej_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_jernej_source,
)
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "jernej_2026_sub600g_sga_outcomes.json"


class JernejSourceAuditTests(unittest.TestCase):
    def test_missing_xml_rejected_without_publishing(self):
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inventory["review_status"], "candidate")
        self.assertEqual(inventory["human_review"], "pending")
        self.assertIs(inventory["evidence_md_promoted"], False)
        self.assertIs(inventory["author_contact"], False)
        self.assertEqual(inventory["biological_gate_changes"], 0)
        self.assertIs(inventory["redistributed_in_git"], False)
        self.assertEqual(inventory["audit_module"], "src/wombmodels/jernej_source.py")
        self.assertEqual(inventory["audit_report"], "EXTEND_RESISTANCE_AND_SUB600G_OUTCOMES_AUDITS_2026-12-06.md")
        self.assertEqual(
            inventory["audited_cells"],
            {
                "table1_thead": 4,
                "table1_tbody": 60,
                "table2_thead": 4,
                "table2_tbody": 122,
                "table3_thead": 4,
                "table3_tbody": 58,
                "thead_total": 12,
                "tbody_total": 240,
                "total": 252,
            },
        )
        self.assertEqual(inventory["local_artifact_pin"]["relative_path"], SOURCE_PATH)
        self.assertEqual(inventory["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)
        self.assertEqual(inventory["local_artifact_pin"]["sha256"], SOURCE_SHA256)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_jernej_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_jernej_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_jernej_source(link, out)
            self.assertFalse(out.exists())

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main(["audit-jernej-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("jernej-2026-sub600g-sga-outcomes-2026-12-06")
    def test_extracts_all_252_cells_and_flags_all_7_forensic_catches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_jernej_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["source_sha256"], SOURCE_SHA256)
            self.assertEqual(receipt["metadata"]["source_review_status"], "candidate")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 252)
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 0)
            self.assertFalse(receipt["metadata"]["model_calibration_performed"])

            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["source_bytes"], SOURCE_BYTES)
            self.assertEqual(
                report["table_cell_counts"],
                {
                    "table1_thead": 4,
                    "table1_tbody": 60,
                    "table1_total": 64,
                    "table2_thead": 4,
                    "table2_tbody": 122,
                    "table2_total": 126,
                    "table3_thead": 4,
                    "table3_tbody": 58,
                    "table3_total": 62,
                    "thead_total": 12,
                    "tbody_total": 240,
                    "total": 252,
                },
            )
            self.assertEqual(report["observation_count"], 62)
            self.assertEqual(report["cohort_coverage_count"], 6)
            self.assertEqual(report["human_review_status"], "pending")
            self.assertFalse(report["evidence_md_promoted"])
            self.assertFalse(report["model_calibration_performed"])

            recomputed = report["recomputed_checks"]
            self.assertEqual(recomputed["fgr_total_n"], 74)
            self.assertEqual(recomputed["fgr_survivors_n"], 37)
            self.assertEqual(recomputed["fgr_followup_fav_n"], 15)
            self.assertEqual(recomputed["fgr_followup_printed_denom_n"], 38)
            self.assertTrue(recomputed["fgr_followup_impossibility_38_gt_37"])
            self.assertEqual(recomputed["fgr_noninteger_severe_15pct_of_38"], 5.7)
            self.assertEqual(recomputed["undisclosed_denominator_mismatch_count"], 14)
            self.assertEqual(len(report["undisclosed_denominator_mismatches"]), 14)
            self.assertEqual(recomputed["aga_bpd_printed_pct"], 31)
            self.assertEqual(recomputed["aga_bpd_expected_pct"], 25.0)
            self.assertEqual(recomputed["aga_bpd_implied_denominator"], 71.0)
            self.assertEqual(recomputed["sex_discordant_pairs"], 4)
            self.assertEqual(recomputed["aga_male_exact_pct"], 51.46)
            self.assertEqual(recomputed["bayley_sga_norm_shift_cognition"], 15.0)
            self.assertEqual(recomputed["bayley_sga_norm_shift_language"], 15.0)
            self.assertEqual(recomputed["bayley_sga_norm_shift_motor"], 14.0)
            self.assertEqual(recomputed["aga_cp_exact_pct"], 8.96)
            self.assertEqual(recomputed["sga_bayley_missing_n"], 20)
            self.assertEqual(recomputed["sga_bayley_attrition_pct"], 34.5)
            self.assertEqual(recomputed["aga_bayley_missing_n"], 21)
            self.assertEqual(recomputed["aga_bayley_attrition_pct"], 23.9)
            self.assertEqual(recomputed["supplementary_table_s1_citations"], 2)
            self.assertEqual(recomputed["xml_table_wrap_count"], 3)

            by_id = {row["check_id"]: row["status"] for row in report["forensic_checks"]}
            self.assertEqual(len(by_id), 7)
            self.assertEqual(by_id["fgr_followup_impossibility_38_gt_37"], "mathematical_impossibility_verified")
            self.assertEqual(by_id["undisclosed_denominator_mismatches_tables_1_to_2"], "14_mismatches_verified")
            self.assertEqual(by_id["sex_matching_discordance_and_rounding"], "matching_discordance_and_rounding_verified")
            self.assertEqual(
                by_id["table3_stat_mislabeling_and_norm_shift"],
                "footnote_contradiction_and_15pt_shift_verified",
            )
            self.assertEqual(
                by_id["results_table_miscitation_and_cp_rounding"],
                "miscitation_and_rounding_error_verified",
            )
            self.assertEqual(
                by_id["bayley_survivor_attrition_and_missing_supplement"],
                "attrition_and_omitted_supplement_verified",
            )
            self.assertEqual(by_id["weight_vs_ga_survival_paradox_g4_g5"], "paradox_and_cascade_verified")

            with (out / "tables_1_to_3_cells.csv").open(encoding="utf-8", newline="") as fh:
                cells = list(csv.DictReader(fh))
            self.assertEqual(len(cells), 252)
            self.assertEqual(sum(1 for c in cells if c["section"] == "thead"), 12)
            self.assertEqual(sum(1 for c in cells if c["section"] == "tbody"), 240)
            self.assertEqual(sum(1 for c in cells if c["table_id"] == "Tab1"), 64)
            self.assertEqual(sum(1 for c in cells if c["table_id"] == "Tab2"), 126)
            self.assertEqual(sum(1 for c in cells if c["table_id"] == "Tab3"), 62)

            dataset = json.loads((out / "candidate_observations.json").read_text(encoding="utf-8"))
            self.assertEqual(len(dataset["observations"]), 62)
            self.assertEqual(len(dataset["cohort_coverage"]), 6)

    @requires_local_evidence("jernej-2026-sub600g-sga-outcomes-2026-12-06")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_jernej_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 6)
            intake_report = json.loads((val_out / "observation_intake_report.json").read_text(encoding="utf-8"))
            self.assertEqual([c["status"] for c in intake_report["cohort_coverage_checks"]], ["matches"] * 6)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("jernej-2026-sub600g-sga-outcomes-2026-12-06")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            moved = Path(tmp) / "relocated"
            audit_jernej_source(LOCAL_XML, first)
            audit_jernej_source(LOCAL_XML, second)
            for fname in (
                "source_audit_summary.json",
                "candidate_observations.json",
                "tables_1_to_3_cells.csv",
                "receipt.json",
            ):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-jernej-source", checked["rerun_command"])

    @requires_local_evidence("jernej-2026-sub600g-sga-outcomes-2026-12-06")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_source = Path(tmp) / "cli-source"
            out_xml = Path(tmp) / "cli-xml"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(["audit-jernej-source", "--source", str(LOCAL_XML), "--out", str(out_source)]),
                    0,
                )
                self.assertEqual(
                    main(["audit-jernej-source", "--xml", str(LOCAL_XML), "--out", str(out_xml)]),
                    0,
                )
            self.assertTrue(verify_bundle(out_source, strict=True)["bytes_verified"])
            self.assertTrue(verify_bundle(out_xml, strict=True)["bytes_verified"])
            self.assertEqual((out_source / "receipt.json").read_bytes(), (out_xml / "receipt.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
