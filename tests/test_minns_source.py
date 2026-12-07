"""Tests for Minns et al. (2026, PMC13669406) audit and Crowson et al. (2026) metadata screen."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from local_evidence import requires_local_evidence
from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.minns_source import (
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_minns_source,
    extract_minns,
)
from wombmodels.observations import observation_report

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / SOURCE_PATH


class MinnsAndCrowsonGuardTests(unittest.TestCase):
    """Always-on clean-checkout guards requiring no untracked artifacts."""

    def test_wrong_bytes_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.xml"
            bad.write_bytes(b"<article/>")
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "size/hash"):
                audit_minns_source(bad, out)
            self.assertFalse(out.exists())

    def test_symlink_source_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real.xml"
            real.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(real)
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "nonsymlink"):
                audit_minns_source(link, out)
            self.assertFalse(out.exists())

    def test_minns_inventory_pins_hash_and_candidate_status(self):
        inv = json.loads(
            (ROOT / "config/source_inventories/minns_2026_fetal_sheep_mri.json").read_bytes()
        )
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertEqual(inv["pinned_local_artifact"]["sha256"], SOURCE_SHA256)
        self.assertFalse(inv["pinned_local_artifact"]["redistributed_in_git"])
        self.assertEqual(inv["cohort_disposition"]["table1_conscious_n"], 7)
        self.assertEqual(inv["cohort_disposition"]["table1_mri_states_n"], 8)
        self.assertEqual(inv["table_extraction_summary"]["total_cells"], 28)

    def test_crowson_inventory_stays_bounded_metadata_only(self):
        inv = json.loads(
            (ROOT / "config/source_inventories/crowson_2026_placental_cfd_screen.json").read_bytes()
        )
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertEqual(inv["screen_scope"], "bounded_metadata_only_no_mesh_download")
        self.assertFalse(inv["source"]["redistributed_in_git"])
        dois = {rec["doi"] for rec in inv["zenodo_records"]}
        self.assertEqual(dois, {"10.5281/zenodo.17580007", "10.5281/zenodo.18430960"})
        for rec in inv["zenodo_records"]:
            self.assertFalse(rec["downloaded_locally"])


@requires_local_evidence("minns-2026-fetal-sheep-mri-2026-12-06")
class MinnsLocalSourceTests(unittest.TestCase):
    def test_extracts_all_28_table1_cells_and_flags_anesthesia_and_lactate_nuances(self):
        cells, dataset, diagnostics = extract_minns(SOURCE.read_bytes())
        self.assertEqual(len(cells), 28)
        self.assertEqual(len(dataset["observations"]), 28)
        self.assertEqual(len(diagnostics), 7)

        by_id = {cell["record_id"]: cell for cell in cells}
        # Exact Conscious n=7 vs MRI n=8 denominator preservation
        self.assertEqual(by_id["minns2026-t1-row01-pao2-conscious"]["reported_n"], 7)
        self.assertEqual(by_id["minns2026-t1-row01-pao2-hyperoxia_pe"]["reported_n"], 8)
        self.assertEqual(by_id["minns2026-t1-row01-pao2-conscious"]["parsed_mean"], 18.5)
        self.assertEqual(by_id["minns2026-t1-row01-pao2-hyperoxia_pe"]["parsed_mean"], 31.2)
        self.assertEqual(by_id["minns2026-t1-row03-ph-conscious"]["bonferroni_group_letters"], "a")
        self.assertEqual(by_id["minns2026-t1-row03-ph-normoxia"]["bonferroni_group_letters"], "b")
        self.assertEqual(by_id["minns2026-t1-row03-ph-hyperoxia_pe"]["parsed_mean"], 7.251)

        # Lactate omnibus P=0.0082 with identical Bonferroni letters 'a' across all 4 states
        by_ep = {row["endpoint"]: row for row in diagnostics}
        self.assertTrue(by_ep["Lactate"]["omnibus_sig_no_posthoc_letter_split"])
        self.assertEqual(by_ep["Lactate"]["bonferroni_letters_sequence"], "a,a,a,a")
        self.assertLess(by_ep["pH"]["delta_anesthesia_normoxia_minus_conscious"], -0.08)
        self.assertGreater(by_ep["PaO2"]["delta_hyperoxia_pe_minus_conscious"], 12.0)

    def test_preserves_mean_sd_schema_and_unit_hierarchy(self):
        _, dataset, _ = extract_minns(SOURCE.read_bytes())
        self.assertEqual(dataset["source_revision"]["review_status"], "candidate")
        for obs in dataset["observations"]:
            self.assertEqual(obs["evidence_status"], "author_reported_summary")
            self.assertEqual(obs["observation"]["replicate_role"], "summary_only")
            self.assertEqual(obs["observation"]["summary_statistic"]["kind"], "mean_sd")
            self.assertEqual(obs["independent_unit"]["kind"], "not_reported")
            self.assertIsNone(obs["independent_unit"]["id"])

    def test_audit_bundle_cli_and_observation_intake_verify_strictly(self):
        from wombmodels.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            rc = main(["audit-minns-source", "--source", str(SOURCE), "--out", str(out)])
            self.assertEqual(rc, 0)
            checked = verify_bundle(out, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-minns-source", checked["rerun_command"])

            with (out / "condition_diagnostics.csv").open(encoding="utf-8", newline="") as fh:
                diag_rows = list(csv.DictReader(fh))
            self.assertEqual(len(diag_rows), 7)

            validated = Path(tmp) / "validated"
            observation_report(out / "input_dataset.json", validated, source_root=ROOT)
            obs_checked = verify_bundle(validated, strict=True)
            self.assertTrue(obs_checked["bytes_verified"], obs_checked["errors"])

            # Exclusive destination
            with self.assertRaises(InputError):
                audit_minns_source(SOURCE, out)

    def test_mutated_xml_fails_hash_check_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            mutated = Path(tmp) / "mutated.xml"
            mutated.write_bytes(SOURCE.read_bytes() + b"\n")
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "size/hash"):
                audit_minns_source(mutated, out)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
