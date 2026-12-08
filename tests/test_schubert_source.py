import contextlib
import csv
import io
import json
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.observations import observation_report
from wombmodels.schubert_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    _parse_float_prefix,
    audit_schubert_source,
)

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "schubert_2026_amazeox_jats_audit.json"


class SchubertSourceAuditTests(unittest.TestCase):
    def test_inventory_guards_legacy_manifest_preservation_and_missing_xml_rejected(self):
        inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertIs(inv["evidence_md_promoted"], False)
        self.assertIs(inv["author_contact"], False)
        self.assertEqual(inv["biological_gate_changes"], 0)
        self.assertIs(inv["redistributed_in_git"], False)
        self.assertEqual(inv["audit_module"], "src/wombmodels/schubert_source.py")
        self.assertEqual(inv["audited_cells"]["total"], 77)
        self.assertEqual(inv["local_artifact_pin"]["sha256"], SOURCE_SHA256)
        self.assertEqual(inv["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)
        self.assertEqual(
            inv["scope_classification"],
            "porcine_blood_benchtop_hardware_characterization_parallel_to_heyer_2024_2025",
        )
        for rel in inv["legacy_manifests_preserved_untouched"]:
            self.assertTrue((ROOT / rel).is_file(), f"Missing legacy Schubert manifest: {rel}")

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_schubert_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

        for bad in ("nan", "inf", "-inf", "NaN ± 1"):
            with self.assertRaisesRegex(InputError, "Non-finite"):
                _parse_float_prefix(bad, "unit-test")

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_schubert_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_schubert_source(link, out)
            self.assertFalse(out.exists())

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main(["audit-schubert-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("schubert-2026-amazeox-2026-12-08")
    def test_extracts_all_77_table1_cells_and_verifies_typo_and_target_arithmetic(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_schubert_source(LOCAL_XML, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 77)
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 6)
            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["table_cell_counts"]["total"], 77)
            self.assertEqual(report["table_cell_counts"]["thead_total"], 4)
            self.assertEqual(report["table_cell_counts"]["tbody_total"], 73)
            self.assertEqual(len(report["forensic_checks"]), 7)
            rc = report["recomputed_checks"]
            self.assertTrue(rc["typo_190_mmhg_confirmed"])
            self.assertTrue(rc["methods_190_ml_min_confirmed"])
            self.assertTrue(rc["results_5596_5919_confirmed"])
            self.assertTrue(rc["arterial_31_misnomer_confirmed"])
            self.assertTrue(rc["iso_deviations_confirmed"])
            self.assertTrue(rc["inlet_po2_above_target_confirmed"])
            self.assertTrue(rc["no_stats_single_test_confirmed"])
            self.assertTrue(rc["no_human_animal_subjects_confirmed"])
            self.assertTrue(rc["xml_operating_points_confirmed"])
            self.assertTrue(rc["duplicate_fig4_p_confirmed"])
            self.assertEqual(len(rc["editorial_typos"]), 5)
            self.assertAlmostEqual(rc["std_formula_ot_24w"], 55.9552, places=4)
            self.assertAlmostEqual(rc["std_formula_ot_28w"], 59.1900, places=4)
            self.assertAlmostEqual(rc["otr_from_table1_24w"], 3.717612, places=6)
            self.assertAlmostEqual(rc["otr_from_table1_28w"], 6.518016, places=6)
            self.assertAlmostEqual(rc["sc_to_dc_125_gain_pct_recomputed"], 57.10, places=2)
            self.assertAlmostEqual(rc["hb_diluted_26wk_73mL_with_28wk_hb"], 12.0824, places=4)
            with (out / "tables_all_cells.csv").open(encoding="utf-8", newline="") as fh:
                self.assertEqual(len(list(csv.DictReader(fh))), 77)

            xml_root = ET.fromstring(LOCAL_XML.read_bytes())
            xml_surnames = [
                "".join(s.itertext()).strip().replace("\u2019", "'")
                for s in xml_root.findall('.//article-meta//contrib[@contrib-type="author"]//surname')
            ]
            obs_doc = json.loads((out / "candidate_observations.json").read_text(encoding="utf-8"))
            inv_doc = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
            for surname in xml_surnames:
                self.assertIn(surname, obs_doc["source_revision"]["citation"])
                self.assertIn(surname, inv_doc["citation"])

    @requires_local_evidence("schubert-2026-amazeox-2026-12-08")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_schubert_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 1)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("schubert-2026-amazeox-2026-12-08")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second, moved = Path(tmp) / "a", Path(tmp) / "b", Path(tmp) / "reloc"
            audit_schubert_source(LOCAL_XML, first)
            audit_schubert_source(LOCAL_XML, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "tables_all_cells.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    @requires_local_evidence("schubert-2026-amazeox-2026-12-08")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main([
                        "audit-schubert-source",
                        "--source", str(LOCAL_XML),
                        "--out", str(out),
                    ]),
                    0,
                )
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
