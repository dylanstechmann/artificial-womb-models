"""Tests for Kosaka et al. (2025, PMC13608272) EXTEND heparin-free JATS source audit."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from local_evidence import requires_local_evidence
from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.kosaka_source import (
    SOURCE_PATH,
    SOURCE_SHA256,
    audit_kosaka_source,
    extract_kosaka,
)
from wombmodels.observations import observation_report

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / SOURCE_PATH


class KosakaGuardTests(unittest.TestCase):
    """Always-on clean-checkout guards requiring no untracked artifacts."""

    def test_wrong_bytes_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.xml"
            bad.write_bytes(b"<article/>")
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "size/hash"):
                audit_kosaka_source(bad, out)
            self.assertFalse(out.exists())

    def test_symlink_source_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "real.xml"
            real.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(real)
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "nonsymlink"):
                audit_kosaka_source(link, out)
            self.assertFalse(out.exists())

    def test_inventory_json_pins_expected_hash_and_candidate_status(self):
        inv = json.loads(
            (ROOT / "config/source_inventories/kosaka_2025_heparin_free_extend.json").read_bytes()
        )
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertEqual(inv["pinned_local_artifact"]["sha256"], SOURCE_SHA256)
        self.assertFalse(inv["pinned_local_artifact"]["redistributed_in_git"])
        self.assertEqual(inv["cohort_disposition"]["enrolled_total"], 27)
        self.assertEqual(inv["cohort_disposition"]["excluded_pre_14d_deaths"], 15)


@requires_local_evidence("kosaka-2025-heparin-free-2026-12-06")
class KosakaLocalSourceTests(unittest.TestCase):
    def test_extracts_all_107_cells_and_reconciles_table4_with_table1_and_abstract(self):
        cells, dataset, reconciliation = extract_kosaka(SOURCE.read_bytes())
        self.assertEqual(len(cells), 107)
        self.assertEqual(len(dataset["observations"]), 107)
        counts = {tid: sum(1 for c in cells if c["table_id"] == tid) for tid in ("T1", "T2", "T3", "T4")}
        self.assertEqual(counts, {"T1": 12, "T2": 24, "T3": 35, "T4": 36})

        by_group = {row["group"]: row for row in reconciliation}
        self.assertTrue(by_group["heparin"]["matches_table1_1dp"])
        self.assertTrue(by_group["heparin"]["matches_abstract_range"])
        self.assertEqual(by_group["heparin"]["clot_burden_assessed_n"], 4)
        self.assertEqual(by_group["heparin"]["clot_burden_missing_n"], 2)
        self.assertTrue(by_group["heparin_free"]["matches_table1_1dp"])
        self.assertTrue(by_group["heparin_free"]["matches_abstract_range"])
        self.assertEqual(by_group["heparin_free"]["clot_burden_assessed_n"], 6)
        self.assertEqual(by_group["heparin_free"]["clot_burden_missing_n"], 0)

    def test_preserves_missing_ct_cells_censored_coag_bounds_and_unit_hierarchy(self):
        _, dataset, _ = extract_kosaka(SOURCE.read_bytes())
        by_id = {obs["record_id"]: obs for obs in dataset["observations"]}

        # Table 4 missing CT cells for Heparin Animals 2 and 3
        for lamb in ("02", "03"):
            rec = by_id[f"kosaka2025-t4-lamb{lamb}-clot_burden"]
            self.assertIsNone(rec["observation"]["value"])
            self.assertIn("no studies performed", rec["observation"]["missingness_reason"])
            self.assertEqual(rec["independent_unit"]["kind"], "fetus")
            self.assertEqual(rec["independent_unit"]["id"], f"kosaka2025-lamb-{lamb}")

        # Table 4 individual lamb vs Tables 1-3 group summary unit hierarchy
        t4_ids = {
            obs["independent_unit"]["id"]
            for obs in dataset["observations"]
            if obs["record_id"].startswith("kosaka2025-t4-")
        }
        self.assertEqual(len(t4_ids), 12)
        for obs in dataset["observations"]:
            if not obs["record_id"].startswith("kosaka2025-t4-"):
                self.assertIsNone(obs["independent_unit"]["id"])
                self.assertEqual(obs["observation"]["replicate_role"], "summary_only")

        # Table 1 sex ratio and Table 3 censored bounds preserved verbatim
        self.assertEqual(by_id["kosaka2025-t1-row01-heparin"]["observation"]["value"], "5/1")
        self.assertEqual(by_id["kosaka2025-t1-row01-heparin_free"]["observation"]["value"], "1/5")
        self.assertEqual(by_id["kosaka2025-t3-row03-heparin_free-days_7_16"]["observation"]["value"], "< 50")
        self.assertEqual(by_id["kosaka2025-t3-row04-heparin-day_0"]["observation"]["value"], "> 100")

        # 15/27 exclusion and 0.25 IU/h port heparin preserved in limitations
        self.assertTrue(any("15 died before the 14-day" in text for text in dataset["limitations"]))
        self.assertTrue(any("0.25 IU/hour" in text for text in dataset["limitations"]))
        self.assertEqual(dataset["source_revision"]["review_status"], "candidate")

    def test_audit_bundle_and_observation_intake_verify_strictly(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            audit_kosaka_source(SOURCE, out)
            checked = verify_bundle(out, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-kosaka-source", checked["rerun_command"])

            with (out / "table4_reconciliation.csv").open(encoding="utf-8", newline="") as fh:
                rec_rows = list(csv.DictReader(fh))
            self.assertEqual(len(rec_rows), 2)

            validated = Path(tmp) / "validated"
            observation_report(out / "input_dataset.json", validated, source_root=ROOT)
            obs_checked = verify_bundle(validated, strict=True)
            self.assertTrue(obs_checked["bytes_verified"], obs_checked["errors"])

            # Exclusive destination
            with self.assertRaises(InputError):
                audit_kosaka_source(SOURCE, out)

    def test_mutated_xml_fails_hash_check_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            mutated = Path(tmp) / "mutated.xml"
            mutated.write_bytes(SOURCE.read_bytes() + b"\n")
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "size/hash"):
                audit_kosaka_source(mutated, out)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
