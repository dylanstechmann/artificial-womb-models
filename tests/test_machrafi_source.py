"""Tests for Machrafi et al. (2026, PMC13607996 / S4.xlsx) audit and late-2026 umbilical/AP addendum."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from local_evidence import requires_local_evidence
from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.machrafi_source import (
    XLSX_PATH,
    XLSX_SHA256,
    XML_PATH,
    XML_SHA256,
    audit_machrafi_source,
    extract_machrafi,
)
from wombmodels.observations import observation_report

ROOT = Path(__file__).resolve().parents[1]
XML_SOURCE = ROOT / XML_PATH
XLSX_SOURCE = ROOT / XLSX_PATH


class MachrafiAndAddendumGuardTests(unittest.TestCase):
    """Always-on clean-checkout guards requiring no untracked artifacts."""

    def test_wrong_bytes_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_xml = Path(tmp) / "bad.xml"
            bad_xlsx = Path(tmp) / "bad.xlsx"
            bad_xml.write_bytes(b"<article/>")
            bad_xlsx.write_bytes(b"PK\x03\x04")
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "size/hash"):
                audit_machrafi_source(bad_xml, bad_xlsx, out)
            self.assertFalse(out.exists())

    def test_symlink_source_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            real_xml = Path(tmp) / "real.xml"
            real_xlsx = Path(tmp) / "real.xlsx"
            real_xml.write_bytes(b"<article/>")
            real_xlsx.write_bytes(b"not-zip")
            link_xml = Path(tmp) / "link.xml"
            link_xml.symlink_to(real_xml)
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "nonsymlink"):
                audit_machrafi_source(link_xml, real_xlsx, out)
            self.assertFalse(out.exists())

    def test_machrafi_inventory_pins_hashes_and_h43_defect(self):
        inv = json.loads(
            (ROOT / "config/source_inventories/machrafi_2026_human_umbilical_vein.json").read_bytes()
        )
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertEqual(inv["pinned_local_artifacts"]["xml"]["sha256"], XML_SHA256)
        self.assertEqual(inv["pinned_local_artifacts"]["s4_workbook"]["sha256"], XLSX_SHA256)
        self.assertFalse(inv["pinned_local_artifacts"]["xml"]["redistributed_in_git"])
        self.assertFalse(inv["pinned_local_artifacts"]["s4_workbook"]["redistributed_in_git"])
        self.assertEqual(inv["cohort_disposition"]["analyzed_pregnancies_n"], 88)
        self.assertEqual(inv["forensic_findings"]["h43_formula_bug"]["recorded_formula"], "D43-E36")
        self.assertTrue(inv["forensic_findings"]["h43_formula_bug"]["j43_sign_flipped"])

    def test_addendum_inventory_remains_candidate_and_records_all_four_sources(self):
        inv = json.loads(
            (ROOT / "config/source_inventories/late_2026_umbilical_and_ap_hardware_addendum.json").read_bytes()
        )
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertFalse(inv["author_contact"])
        self.assertEqual(inv["biological_gate_changes"], 0)
        pmcids = {item["pmcid"] for item in inv["candidates"]}
        self.assertEqual(pmcids, {"PMC13607996", "PMC13593832", "PMC13621680", "PMC13737210"})


@requires_local_evidence("machrafi-2026-human-umbilical-2026-12-06")
class MachrafiLocalSourceTests(unittest.TestCase):
    def test_extracts_88_paired_patients_and_catches_h43_formula_bug(self):
        patients, dataset, reconciliation, findings = extract_machrafi(
            XML_SOURCE.read_bytes(), XLSX_SOURCE.read_bytes(),
        )
        self.assertEqual(len(patients), 88)
        self.assertEqual(len(dataset["observations"]), 528)
        self.assertEqual(len(dataset["measurement_pairs"]), 88)
        self.assertEqual(len(reconciliation), 9)
        self.assertEqual(sum(1 for p in patients if p["fl_exceeds_pl_mean"]), 84)

        # Exact H43 formula bug and propagated J43 sign flip on Patient 35
        by_ref = {f["cell_ref"]: f for f in findings}
        self.assertEqual(set(by_ref), {"H43", "J43"})
        self.assertEqual(by_ref["H43"]["patient_id"], 35)
        self.assertEqual(by_ref["H43"]["recorded_formula"], "D43-E36")
        self.assertAlmostEqual(by_ref["H43"]["recorded_value"], 0.92, places=6)
        self.assertAlmostEqual(by_ref["H43"]["recomputed_from_raw_inputs"], 0.51, places=6)
        self.assertTrue(by_ref["J43"]["sign_flipped"])
        self.assertAlmostEqual(by_ref["J43"]["recorded_value"], -0.38, places=6)
        self.assertAlmostEqual(by_ref["J43"]["recomputed_from_raw_inputs"], 0.03, places=6)

        # Table 2 matches buggy sheet on all 9 rows, and disagrees with true recomputation on DeltaV_PL
        self.assertTrue(all(r["sheet_matches_printed_mean_and_sd"] for r in reconciliation))
        dv_pl_row = next(r for r in reconciliation if "PL" in r["variable_literal"] and "Δ" in r["variable_literal"])
        self.assertFalse(dv_pl_row["true_matches_printed_mean_and_sd"])

    def test_individual_unit_ids_and_interface_sides_pairs_are_preserved(self):
        _, dataset, _, _ = extract_machrafi(XML_SOURCE.read_bytes(), XLSX_SOURCE.read_bytes())
        unit_ids = {obs["independent_unit"]["id"] for obs in dataset["observations"]}
        self.assertEqual(len(unit_ids), 88)
        for obs in dataset["observations"]:
            self.assertEqual(obs["evidence_status"], "measured")
            self.assertEqual(obs["species"], "human")
            self.assertEqual(obs["independent_unit"]["kind"], "fetus")
            self.assertEqual(obs["observation"]["replicate_role"], "independent")
        for pair in dataset["measurement_pairs"]:
            self.assertEqual(pair["pair_type"], "interface_sides")
            self.assertEqual(pair["linkage_basis"], "source_explicit")
            self.assertEqual(len(pair["members"]), 2)

    def test_audit_bundle_cli_and_observation_intake_verify_strictly(self):
        from wombmodels.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            rc = main([
                "audit-machrafi-source",
                "--xml", str(XML_SOURCE),
                "--workbook", str(XLSX_SOURCE),
                "--out", str(out),
            ])
            self.assertEqual(rc, 0)
            checked = verify_bundle(out, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-machrafi-source", checked["rerun_command"])

            with (out / "formula_audit.csv").open(encoding="utf-8", newline="") as fh:
                f_rows = list(csv.DictReader(fh))
            self.assertEqual(len(f_rows), 2)

            validated = Path(tmp) / "validated"
            observation_report(out / "input_dataset.json", validated, source_root=ROOT)
            obs_checked = verify_bundle(validated, strict=True)
            self.assertTrue(obs_checked["bytes_verified"], obs_checked["errors"])

            # Exclusive destination
            with self.assertRaises(InputError):
                audit_machrafi_source(XML_SOURCE, XLSX_SOURCE, out)

    def test_mutated_workbook_fails_hash_check_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            mutated = Path(tmp) / "mutated.xlsx"
            mutated.write_bytes(XLSX_SOURCE.read_bytes() + b"\x00")
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "size/hash"):
                audit_machrafi_source(XML_SOURCE, mutated, out)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
