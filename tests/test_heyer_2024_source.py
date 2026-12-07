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
from wombmodels.heyer_2024_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_heyer_2024_source,
)
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "heyer_2024_artificial_womb_chamber.json"


class Heyer2024SourceAuditTests(unittest.TestCase):
    def test_inventory_guards_and_missing_xml_rejected_without_publishing(self):
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inventory["review_status"], "candidate")
        self.assertEqual(inventory["human_review"], "pending")
        self.assertIs(inventory["evidence_md_promoted"], False)
        self.assertIs(inventory["author_contact"], False)
        self.assertEqual(inventory["biological_gate_changes"], 0)
        self.assertIs(inventory["redistributed_in_git"], False)
        self.assertEqual(inventory["audit_module"], "src/wombmodels/heyer_2024_source.py")
        self.assertEqual(inventory["audit_report"], "NON_EXTEND_AP_AND_G1_G2_FORENSIC_AUDITS_2026-12-07.md")
        self.assertEqual(inventory["audited_cells"]["total"], 188)
        self.assertEqual(inventory["local_artifact_pin"]["relative_path"], SOURCE_PATH)
        self.assertEqual(inventory["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)
        self.assertEqual(inventory["local_artifact_pin"]["sha256"], SOURCE_SHA256)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_heyer_2024_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_heyer_2024_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_heyer_2024_source(link, out)
            self.assertFalse(out.exists())

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main(["audit-heyer-2024-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("heyer-2024-artificial-womb-chamber-2026-12-07")
    def test_extracts_all_188_cells_and_flags_all_10_forensic_catches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_heyer_2024_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["source_sha256"], SOURCE_SHA256)
            self.assertEqual(receipt["metadata"]["n_endpoints"], 188)
            self.assertFalse(receipt["metadata"]["model_calibration_performed"])

            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["table_cell_counts"]["total"], 188)
            self.assertEqual(report["table_cell_counts"]["thead_total"], 19)
            self.assertEqual(report["table_cell_counts"]["tbody_total"], 169)
            self.assertEqual(len(report["forensic_checks"]), 10)
            self.assertFalse(report["evidence_md_promoted"])

            rc = report["recomputed_checks"]
            self.assertEqual(rc["table2_crl_ga25_mm"], 233)
            self.assertEqual(rc["table2_crl_ga26_mm"], 232)
            self.assertEqual(rc["table2_crl_ga25_to_26_delta_mm"], -1)
            self.assertEqual(rc["abstract_aas_max_volume_L"], 7.0)
            self.assertEqual(rc["fig2_caption_aas_max_volume_L"], 6.8)
            self.assertEqual(rc["r11_implied_filtration_volume_L"], 10.0)
            self.assertEqual(rc["discussion_uv_reservoir_volume_L"], 6.2)
            self.assertAlmostEqual(rc["uv_bypass_reservoir_multiples"], 1.9355, places=4)
            self.assertTrue(rc["empigen_bb_side_swap_detected"])
            self.assertEqual(rc["table4_ppadding_day3_literal"], "27.03 (0.40")
            self.assertTrue(rc["table4_ppadding_day3_unclosed_parenthesis"])
            self.assertTrue(rc["fig1_duplicate_panel_d_missing_c"])
            self.assertTrue(rc["table3_r1_has_95_5_and_ass_typo"])
            self.assertEqual(rc["editorial_typos_count"], 10)

            with (out / "tables_all_cells.csv").open(encoding="utf-8", newline="") as fh:
                cells = list(csv.DictReader(fh))
            self.assertEqual(len(cells), 188)

    @requires_local_evidence("heyer-2024-artificial-womb-chamber-2026-12-07")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_heyer_2024_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 1)
            intake = json.loads((val_out / "observation_intake_report.json").read_text(encoding="utf-8"))
            self.assertEqual([c["status"] for c in intake["cohort_coverage_checks"]], ["matches"])
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("heyer-2024-artificial-womb-chamber-2026-12-07")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            moved = Path(tmp) / "relocated"
            audit_heyer_2024_source(LOCAL_XML, first)
            audit_heyer_2024_source(LOCAL_XML, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "tables_all_cells.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-heyer-2024-source", checked["rerun_command"])

    @requires_local_evidence("heyer-2024-artificial-womb-chamber-2026-12-07")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_src = Path(tmp) / "cli-src"
            out_xml = Path(tmp) / "cli-xml"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["audit-heyer-2024-source", "--source", str(LOCAL_XML), "--out", str(out_src)]), 0)
                self.assertEqual(main(["audit-heyer-2024-source", "--xml", str(LOCAL_XML), "--out", str(out_xml)]), 0)
            self.assertTrue(verify_bundle(out_src, strict=True)["bytes_verified"])
            self.assertEqual((out_src / "receipt.json").read_bytes(), (out_xml / "receipt.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
