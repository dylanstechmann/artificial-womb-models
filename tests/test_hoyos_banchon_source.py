import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.hoyos_banchon_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_hoyos_banchon_source,
)
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH


class HoyosBanchonSourceAuditTests(unittest.TestCase):
    def test_missing_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_hoyos_banchon_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_hoyos_banchon_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_hoyos_banchon_source(link, out)
            self.assertFalse(out.exists())

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            with self.assertRaises(SystemExit) as raised:
                main(["audit-hoyos-banchon-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)

    @requires_local_evidence("hoyos-banchon-2025-umbilical-ecmo-2026-12-06")
    def test_extracts_all_120_cells_and_flags_all_forensic_anomalies(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_hoyos_banchon_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["source_sha256"], SOURCE_SHA256)
            self.assertEqual(receipt["metadata"]["n_endpoints"], 120)
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 15)
            self.assertFalse(receipt["metadata"]["model_calibration_performed"])

            report = json.loads((out / "hoyos_banchon_audit_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["source_bytes"], SOURCE_BYTES)
            self.assertEqual(report["table_cell_counts"], {"table1": 120, "total": 120})
            self.assertEqual(report["observation_count"], 57)
            self.assertEqual(report["measurement_pair_count"], 14)
            self.assertEqual(report["cohort_coverage_count"], 2)
            self.assertTrue(report["recomputed_checks"]["all_measured_additivity_exact"])
            self.assertEqual(report["recomputed_checks"]["delta_ptotal_mean_mmhg"], 116.5)
            self.assertEqual(report["recomputed_checks"]["delta_ptotal_range_mmhg"], [52, 211])
            self.assertEqual(
                [d["cord_no"] for d in report["recomputed_checks"]["off_seventh_ga_cords"]],
                [8, 15],
            )

            by_id = {row["check_id"]: row["status"] for row in report["forensic_checks"]}
            self.assertEqual(by_id["pressure_drop_additivity_and_means"], "additivity_verified_supraphysiological")
            self.assertEqual(by_id["all_start_harvesting_and_ecmo_attrition"], "severe_all_start_attrition_verified")
            self.assertEqual(
                by_id["cord11_missing_pressures_and_off_seventh_ga_decimals"],
                "missing_measurement_and_ga_decimals_flagged",
            )
            self.assertEqual(
                by_id["results_vs_discussion_cannulation_time_discrepancy"],
                "text_discrepancy_and_term_scale_gap",
            )

            with (out / "table1_source_cells.csv").open(encoding="utf-8", newline="") as fh:
                cells = list(csv.DictReader(fh))
            self.assertEqual(len(cells), 120)
            cord11 = [c["source_value_literal"] for c in cells if c["cord_no"] == "11"]
            self.assertEqual(cord11, ["11", "2,970", "37.00", "F", "--", "--", "", "VAA"])

            dataset = json.loads((out / "input_dataset.json").read_text(encoding="utf-8"))
            self.assertEqual(len(dataset["observations"]), 57)
            self.assertEqual(len(dataset["measurement_pairs"]), 14)
            self.assertTrue(all(p["pair_type"] == "interface_sides" for p in dataset["measurement_pairs"]))
            self.assertEqual(len(dataset["cohort_coverage"]), 2)

    @requires_local_evidence("hoyos-banchon-2025-umbilical-ecmo-2026-12-06")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_hoyos_banchon_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "input_dataset.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 2)
            intake_report = json.loads((val_out / "observation_intake_report.json").read_text(encoding="utf-8"))
            self.assertEqual(intake_report["measurement_pairing"]["n_pairs"], 14)
            self.assertEqual([c["status"] for c in intake_report["cohort_coverage_checks"]], ["matches", "matches"])
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("hoyos-banchon-2025-umbilical-ecmo-2026-12-06")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            moved = Path(tmp) / "relocated"
            audit_hoyos_banchon_source(LOCAL_XML, first)
            audit_hoyos_banchon_source(LOCAL_XML, second)
            self.assertEqual(
                (first / "hoyos_banchon_audit_report.json").read_bytes(),
                (second / "hoyos_banchon_audit_report.json").read_bytes(),
            )
            self.assertEqual((first / "receipt.json").read_bytes(), (second / "receipt.json").read_bytes())
            shutil.copytree(first, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-hoyos-banchon-source", checked["rerun_command"])

    @requires_local_evidence("hoyos-banchon-2025-umbilical-ecmo-2026-12-06")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-audit"
            self.assertEqual(
                main(["audit-hoyos-banchon-source", "--source", str(LOCAL_XML), "--out", str(out)]),
                0,
            )
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
