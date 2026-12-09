import contextlib
import csv
import io
import json
import shutil
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.blauvelt_source import (
    DOCX_BYTES,
    DOCX_PATH,
    DOCX_SHA256,
    MAX_DOCX_MEMBER,
    XML_BYTES,
    XML_PATH,
    XML_SHA256,
    _parse_docx_tables,
    _parse_mean_pm,
    audit_blauvelt_source,
)
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / XML_PATH
LOCAL_DOCX = ROOT / DOCX_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "blauvelt_2025_silicon_oxygenator.json"
ADDENDUM_PATH = ROOT / "config" / "source_inventories" / "non_extend_ap_and_fetal_sheep_oa_addendum_2026_12_06.json"


class BlauveltSourceAuditTests(unittest.TestCase):
    def test_inventory_guards_addendum_closure_and_missing_files_rejected(self):
        inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertIs(inv["evidence_md_promoted"], False)
        self.assertIs(inv["author_contact"], False)
        self.assertEqual(inv["biological_gate_changes"], 0)
        self.assertIs(inv["redistributed_in_git"], False)
        self.assertEqual(inv["audit_module"], "src/wombmodels/blauvelt_source.py")
        self.assertEqual(inv["audited_cells"]["docx_tables_total"], 97)
        self.assertEqual(inv["local_artifact_pins"]["xml"]["sha256"], XML_SHA256)
        self.assertEqual(inv["local_artifact_pins"]["xml"]["size_bytes"], XML_BYTES)
        self.assertEqual(inv["local_artifact_pins"]["data_s1_docx"]["sha256"], DOCX_SHA256)
        self.assertEqual(inv["local_artifact_pins"]["data_s1_docx"]["size_bytes"], DOCX_BYTES)

        addendum = json.loads(ADDENDUM_PATH.read_text(encoding="utf-8"))
        statuses = {c["pmcid"]: c["status"] for c in addendum["candidates"]}
        self.assertEqual(len(statuses), 5)
        self.assertEqual(statuses["PMC12478335"], "fully_audited_in_blauvelt_source_py")
        self.assertTrue(all(st.startswith("fully_audited_in_") for st in statuses.values()))

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_blauvelt_source(Path(tmp) / "missing.xml", Path(tmp) / "missing.docx", out)
            self.assertFalse(out.exists())

    def test_tampered_hashes_and_symlinks_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_xml = Path(tmp) / "fake.xml"
            fake_docx = Path(tmp) / "fake.docx"
            fake_xml.write_bytes(b"<article/>")
            fake_docx.write_bytes(b"not a docx")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_blauvelt_source(fake_xml, fake_docx, out)
            self.assertFalse(out.exists())

            link_xml = Path(tmp) / "link.xml"
            link_xml.symlink_to(fake_xml)
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_blauvelt_source(link_xml, fake_docx, out)
            self.assertFalse(out.exists())

    def test_docx_parser_rejects_malformed_unsafe_and_missing_document_xml(self):
        with self.assertRaisesRegex(InputError, "Invalid DOCX ZIP"):
            _parse_docx_tables(b"not-a-zip")

        buf_unsafe = io.BytesIO()
        with zipfile.ZipFile(buf_unsafe, "w") as zf:
            zf.writestr("../escape.xml", "<x/>")
        with self.assertRaisesRegex(InputError, "unsafe member path"):
            _parse_docx_tables(buf_unsafe.getvalue())

        buf_missing = io.BytesIO()
        with zipfile.ZipFile(buf_missing, "w") as zf:
            zf.writestr("[Content_Types].xml", "<Types/>")
        with self.assertRaisesRegex(InputError, "missing word/document.xml"):
            _parse_docx_tables(buf_missing.getvalue())

        buf_badxml = io.BytesIO()
        with zipfile.ZipFile(buf_badxml, "w") as zf:
            zf.writestr("word/document.xml", "<broken")
        with self.assertRaisesRegex(InputError, "Invalid word/document.xml"):
            _parse_docx_tables(buf_badxml.getvalue())

        buf_drive = io.BytesIO()
        with zipfile.ZipFile(buf_drive, "w") as zf:
            zf.writestr("C:word/document.xml", "<x/>")
        with self.assertRaisesRegex(InputError, "unsafe member path"):
            _parse_docx_tables(buf_drive.getvalue())

        # Deflated ZIP member exceeding MAX_DOCX_MEMBER (and spoofed-header variant) must fail closed
        payload = b" " * (MAX_DOCX_MEMBER + 4096)
        buf_bomb = io.BytesIO()
        with zipfile.ZipFile(buf_bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("word/document.xml", payload)
        with self.assertRaisesRegex(InputError, "exceeds size bound"):
            _parse_docx_tables(buf_bomb.getvalue())

        raw_bomb = bytearray(buf_bomb.getvalue())
        real_sz = struct.pack("<I", len(payload))
        fake_sz = struct.pack("<I", 64)
        self.assertEqual(raw_bomb[22:26], real_sz)
        raw_bomb[22:26] = fake_sz
        cd_pos = raw_bomb.find(b"PK\x01\x02")
        self.assertNotEqual(cd_pos, -1)
        raw_bomb[cd_pos + 24 : cd_pos + 28] = fake_sz
        with self.assertRaisesRegex(InputError, "Invalid DOCX ZIP|exceeds decompressed size bound"):
            _parse_docx_tables(bytes(raw_bomb))

        for bad_cell in ("nan +/- 1.0", "1.0 +/- inf", "-inf +/- 0.5"):
            with self.assertRaisesRegex(InputError, "Non-finite"):
                _parse_mean_pm(bad_cell, "unit-test")

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_xml = Path(tmp) / "fake.xml"
            fake_docx = Path(tmp) / "fake.docx"
            fake_xml.write_bytes(b"<article/>")
            fake_docx.write_bytes(b"PK")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main([
                    "audit-blauvelt-source",
                    "--source", str(fake_xml),
                    "--supplement", str(fake_docx),
                    "--out", str(out),
                ])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("blauvelt-2025-silicon-oxygenator-2026-12-08")
    def test_extracts_all_97_docx_cells_and_verifies_all_7_catches_and_authors(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_blauvelt_source(LOCAL_XML, LOCAL_DOCX, out)
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 97)
            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["xml_table_wrap_count"], 0)
            self.assertEqual(report["table_cell_counts"]["total"], 97)
            self.assertEqual(report["docx_zip_member_count"], 48)
            self.assertEqual(report["docx_matlab_files_found"], [])
            rc = report["recomputed_checks"]
            self.assertTrue(rc["abstract_claims_silicon_in_vivo"])
            self.assertTrue(rc["methods_glass_mock_confirmed"])
            self.assertTrue(rc["adult_hemodialysis_pigs_confirmed"])
            self.assertTrue(rc["methods_claims_matlab_in_supp"])
            self.assertEqual(rc["docx_matlab_file_count"], 0)
            self.assertTrue(rc["pressure_ports_clotted_confirmed"])
            self.assertTrue(rc["no_maintenance_fluids_confirmed"])
            self.assertTrue(rc["epoxy_leaks_above_15psi_confirmed"])
            self.assertTrue(rc["vitara_coi_confirmed"])
            self.assertTrue(rc["eq1_missing_tp_confirmed"])
            self.assertTrue(rc["fig_s1_silicone_typo_confirmed"])
            self.assertTrue(rc["xml_summary_metrics_confirmed"])
            self.assertEqual(rc["table_s1_expected_flow_range_mL_min"], [66.0, 114.0])
            self.assertAlmostEqual(rc["table_s1_implied_max_weight_g"], 665.0, places=1)
            self.assertAlmostEqual(rc["gen1_eq2_flux_10mL_recomputed_mL_min"], 0.0484, places=4)
            self.assertAlmostEqual(rc["gen1_eq2_flux_20mL_recomputed_mL_min"], 0.0801, places=4)
            self.assertAlmostEqual(rc["gen2_area_normalized_flux_mL_min_m2"], 62.92, places=2)
            self.assertAlmostEqual(rc["table_s4_delta_so2_ratio_10_vs_60"], 2.48, places=2)
            self.assertAlmostEqual(rc["table_s4_delta_po2_ratio_10_vs_60"], 4.0, places=2)
            self.assertEqual(rc["table_s5_row2_value_lines"], 6)
            self.assertEqual(rc["table_s5_row2_unit_lines"], 5)
            self.assertTrue(rc["table_s5_pdms_barrer_labeled_diffusivity"])
            self.assertEqual(len(report["forensic_checks"]), 7)
            with (out / "tables_all_cells.csv").open(encoding="utf-8", newline="") as fh:
                self.assertEqual(len(list(csv.DictReader(fh))), 97)

            xml_root = ET.fromstring(LOCAL_XML.read_bytes())
            xml_surnames = [
                "".join(s.itertext()).strip().replace("\u2019", "'")
                for s in xml_root.findall('.//article-meta//contrib[@contrib-type="author"]//surname')
            ]
            obs_doc = json.loads((out / "candidate_observations.json").read_text(encoding="utf-8"))
            inv_doc = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
            s4_literals = [
                o["observation"]["summary_statistic"]["source_literal"]
                for o in obs_doc["observations"]
                if o["record_id"].startswith("blauvelt2025.gen2.") and o["record_id"].endswith("_pct")
            ]
            self.assertEqual(len(s4_literals), 8)
            self.assertTrue(all("\u00b1" in lit for lit in s4_literals))
            for surname in xml_surnames:
                self.assertIn(surname, obs_doc["source_revision"]["citation"])
                self.assertIn(surname, inv_doc["citation"])

    @requires_local_evidence("blauvelt-2025-silicon-oxygenator-2026-12-08")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_blauvelt_source(LOCAL_XML, LOCAL_DOCX, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 2)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("blauvelt-2025-silicon-oxygenator-2026-12-08")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second, moved = Path(tmp) / "a", Path(tmp) / "b", Path(tmp) / "reloc"
            audit_blauvelt_source(LOCAL_XML, LOCAL_DOCX, first)
            audit_blauvelt_source(LOCAL_XML, LOCAL_DOCX, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "tables_all_cells.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    @requires_local_evidence("blauvelt-2025-silicon-oxygenator-2026-12-08")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main([
                        "audit-blauvelt-source",
                        "--source", str(LOCAL_XML),
                        "--supplement", str(LOCAL_DOCX),
                        "--out", str(out),
                    ]),
                    0,
                )
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
