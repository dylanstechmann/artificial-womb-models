import contextlib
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
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.observations import observation_report
from wombmodels.yu_2026_source import (
    MAX_MOESM9_BYTES,
    MOESM5_BYTES,
    MOESM5_PATH,
    MOESM5_SHA256,
    MOESM6_BYTES,
    MOESM6_PATH,
    MOESM6_SHA256,
    MOESM7_BYTES,
    MOESM7_PATH,
    MOESM7_SHA256,
    MOESM9_BYTES,
    MOESM9_PATH,
    MOESM9_SHA256,
    XML_BYTES,
    XML_PATH,
    XML_SHA256,
    _extract_lineage_blocks,
    _open_bounded_zip,
    _read_bounded_zip_member,
    _read_xlsx_sheets,
    _two_sample_tests,
    audit_yu_2026_source,
)

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / XML_PATH
LOCAL_M5 = ROOT / MOESM5_PATH
LOCAL_M6 = ROOT / MOESM6_PATH
LOCAL_M7 = ROOT / MOESM7_PATH
LOCAL_M9 = ROOT / MOESM9_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "yu_2026_blastoids_metabolic_reprogramming.json"


class Yu2026SourceAuditTests(unittest.TestCase):
    def test_inventory_guards_and_missing_files_rejected_without_publishing(self):
        inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertIs(inv["evidence_md_promoted"], False)
        self.assertIs(inv["author_contact"], False)
        self.assertEqual(inv["biological_gate_changes"], 0)
        self.assertIs(inv["redistributed_in_git"], False)
        self.assertEqual(inv["license"], "CC BY-NC-ND 4.0")
        self.assertEqual(inv["audit_module"], "src/wombmodels/yu_2026_source.py")
        self.assertEqual(inv["audited_cells"]["moesm5_6_7_total"], 2_516)
        self.assertEqual(inv["audited_cells"]["optional_moesm9_source_data_1_total"], 273_390)
        self.assertEqual(inv["local_artifact_pins"]["xml"]["sha256"], XML_SHA256)
        self.assertEqual(inv["local_artifact_pins"]["xml"]["size_bytes"], XML_BYTES)
        self.assertEqual(inv["local_artifact_pins"]["moesm5"]["sha256"], MOESM5_SHA256)
        self.assertEqual(inv["local_artifact_pins"]["moesm5"]["size_bytes"], MOESM5_BYTES)
        self.assertEqual(inv["local_artifact_pins"]["moesm6"]["sha256"], MOESM6_SHA256)
        self.assertEqual(inv["local_artifact_pins"]["moesm6"]["size_bytes"], MOESM6_BYTES)
        self.assertEqual(inv["local_artifact_pins"]["moesm7"]["sha256"], MOESM7_SHA256)
        self.assertEqual(inv["local_artifact_pins"]["moesm7"]["size_bytes"], MOESM7_BYTES)
        self.assertEqual(inv["optional_local_pins"]["moesm9_zip"]["sha256"], MOESM9_SHA256)
        self.assertEqual(inv["optional_local_pins"]["moesm9_zip"]["size_bytes"], MOESM9_BYTES)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            p = Path(tmp) / "missing"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_yu_2026_source(p, p, p, p, out)
            self.assertFalse(out.exists())

    def test_tampered_hashes_and_symlinks_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "fake"
            f.write_bytes(b"tampered")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_yu_2026_source(f, f, f, f, out)
            self.assertFalse(out.exists())

            link = Path(tmp) / "link"
            link.symlink_to(f)
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_yu_2026_source(link, f, f, f, out)
            self.assertFalse(out.exists())

    def test_bounded_zip_and_xlsx_parsers_fail_closed(self):
        with self.assertRaisesRegex(InputError, "valid ZIP"):
            _open_bounded_zip(b"bad-zip", label="test", max_uncompressed=1000, max_member=1000)

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("../bad.xml", "<x/>")
        with self.assertRaisesRegex(InputError, "unsafe member path"):
            _open_bounded_zip(buf.getvalue(), label="test", max_uncompressed=1000, max_member=1000)

        buf2 = io.BytesIO()
        with zipfile.ZipFile(buf2, "w") as zf:
            zf.writestr("dummy.txt", "hello")
        with self.assertRaisesRegex(InputError, "member read failed"):
            _read_xlsx_sheets(buf2.getvalue(), "test")

        buf_drive = io.BytesIO()
        with zipfile.ZipFile(buf_drive, "w") as zf:
            zf.writestr("C:evil.xml", "<x/>")
        with self.assertRaisesRegex(InputError, "unsafe member path"):
            _open_bounded_zip(buf_drive.getvalue(), label="test", max_uncompressed=1000, max_member=1000)

        # Malformed XLSX: missing Target, out-of-range sharedStrings, empty <v/> with t="s"
        def _zip(entries: dict[str, str]) -> bytes:
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as zf:
                for k, v in entries.items():
                    zf.writestr(k, v)
            return b.getvalue()

        wb_xml = (
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="S1" r:id="rId1"/></sheets></workbook>'
        )
        rels_ok = '<Relationships><Relationship Id="rId1" Target="worksheets/s1.xml"/></Relationships>'
        ss_ok = '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>x</t></si></sst>'

        with self.assertRaisesRegex(InputError, "XLSX structure invalid"):
            _read_xlsx_sheets(
                _zip({"xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="rId1"/></Relationships>', "xl/workbook.xml": wb_xml}),
                "test",
            )
        with self.assertRaisesRegex(InputError, "out of range"):
            _read_xlsx_sheets(
                _zip({
                    "xl/_rels/workbook.xml.rels": rels_ok,
                    "xl/workbook.xml": wb_xml,
                    "xl/sharedStrings.xml": ss_ok,
                    "xl/worksheets/s1.xml": '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>99</v></c></row></sheetData></worksheet>',
                }),
                "test",
            )
        with self.assertRaisesRegex(InputError, "empty sharedString index"):
            _read_xlsx_sheets(
                _zip({
                    "xl/_rels/workbook.xml.rels": rels_ok,
                    "xl/workbook.xml": wb_xml,
                    "xl/sharedStrings.xml": ss_ok,
                    "xl/worksheets/s1.xml": '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v/></c></row></sheetData></worksheet>',
                }),
                "test",
            )

        # Streaming decompressed ceiling and spoofed-header ZIP must both fail closed
        payload = b"A" * 4096
        buf_bomb = io.BytesIO()
        with zipfile.ZipFile(buf_bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("bomb.txt", payload)
        with _open_bounded_zip(buf_bomb.getvalue(), label="bomb", max_uncompressed=10000, max_member=10000) as zf:
            with self.assertRaisesRegex(InputError, "exceeds decompressed size bound"):
                _read_bounded_zip_member(zf, "bomb.txt", limit=512, label="bomb")

        raw_bomb = bytearray(buf_bomb.getvalue())
        raw_bomb[22:26] = struct.pack("<I", 10)
        cd = raw_bomb.find(b"PK\x01\x02")
        raw_bomb[cd + 24 : cd + 28] = struct.pack("<I", 10)
        with _open_bounded_zip(bytes(raw_bomb), label="bomb", max_uncompressed=1000, max_member=1000) as zf:
            with self.assertRaisesRegex(InputError, "member read failed|exceeds decompressed size bound"):
                _read_bounded_zip_member(zf, "bomb.txt", limit=512, label="bomb")

        # Numeric & statistical edge-case guards
        self.assertEqual(MAX_MOESM9_BYTES, 15_000_000)
        with self.assertRaisesRegex(InputError, "non-zero variance"):
            _two_sample_tests([1.0, 1.0], [2.0, 2.0])
        with self.assertRaisesRegex(InputError, "must all be finite"):
            _two_sample_tests([1.0, float("nan")], [2.0, 3.0])
        with self.assertRaisesRegex(InputError, "non-positive DAPI"):
            _extract_lineage_blocks([
                (1, {"A": ("Grp", None)}),
                (2, {"A": ("1", None), "B": ("2", None), "C": ("0", None)}),
            ])
        sci = _extract_lineage_blocks([
            (1, {"A": ("Grp", None)}),
            (2, {"A": ("1e1", None), "B": ("2", None), "C": ("10", None)}),
        ])
        self.assertEqual(sci[0]["n"], 1)
        self.assertEqual(sci[0]["nanog_plus_cdx2_gt_dapi"], 1)

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "fake"
            f.write_bytes(b"x")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main([
                    "audit-yu-2026-source",
                    "--xml", str(f),
                    "--moesm5", str(f),
                    "--moesm6", str(f),
                    "--moesm7", str(f),
                    "--out", str(out),
                ])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("blastoids-2026-metabolic-reprogramming-2026-12-08")
    def test_audits_xml_moesm567_and_optional_moesm9_with_exact_forensic_catches(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit-full"
            receipt = audit_yu_2026_source(
                LOCAL_XML, LOCAL_M5, LOCAL_M6, LOCAL_M7, out, moesm9_path=LOCAL_M9
            )
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 2_516 + 273_390)
            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["workbook_cell_counts"]["moesm5_6_7_total"], 2_516)
            self.assertEqual(len(report["forensic_checks"]), 8)

            rc = report["recomputed_checks"]
            self.assertTrue(rc["mouse_only_cord_blood_serum_confirmed"])
            self.assertTrue(rc["day5_resorption_confirmed"])
            self.assertTrue(rc["beating_ceased_confirmed"])
            self.assertTrue(rc["xml_nab_tocris_6070_confirmed"])
            self.assertTrue(rc["xml_plab_tocris_6070_confirmed"])
            self.assertIn("B5887", rc["moesm7_nab_catalog"])
            self.assertIn("6070", rc["moesm7_plab_catalog"])
            self.assertEqual(rc["moesm5_duplicate_genes"], ["Ak4", "Cyb5a", "Dld", "Got2"])
            self.assertEqual(rc["moesm6_upregulated_degs"], 141)
            self.assertTrue(rc["moesm6_up_all_padj_lt_0p05"])
            self.assertEqual(rc["moesm6_downregulated_degs"], 128)
            self.assertTrue(rc["moesm6_down_all_padj_lt_0p05"])
            self.assertEqual(rc["moesm6_go_up_fdr_gt_0p05"], 144)
            self.assertEqual(rc["moesm6_go_down_fdr_gt_0p05"], 72)
            self.assertTrue(rc["xml_summary_metrics_confirmed"])
            self.assertTrue(rc["xml_sulcg1_typo_confirmed"])
            self.assertTrue(rc["xml_jin_lowercase_given_name"])

            m9 = rc["moesm9_source_data_audit"]
            self.assertEqual(m9["status"], "verified")
            self.assertEqual(m9["sheet_count"], 29)
            self.assertEqual(m9["total_populated_cells"], 273_390)
            self.assertEqual(m9["combined_lineage_structures"], 290)
            self.assertEqual(m9["combined_nanog_plus_cdx2_gt_dapi"], 79)
            self.assertTrue(m9["figs2d_con_rep1_matches_fig1d"])
            self.assertAlmostEqual(m9["figs2d_snanv_unweighted_pct"], 72.40, places=2)
            self.assertAlmostEqual(m9["fig3e_snanv"]["pct"], 52.05, places=2)
            self.assertEqual(m9["fig8b_decidua_transfer"]["con_transferred_total"], 287)
            self.assertEqual(m9["fig8b_decidua_transfer"]["con_decidua_total"], 28)
            self.assertEqual(m9["fig8b_decidua_transfer"]["snanv_transferred_total"], 440)
            self.assertEqual(m9["fig8b_decidua_transfer"]["snanv_decidua_total"], 57)
            self.assertAlmostEqual(m9["fig8b_decidua_transfer"]["printed_p_value"], 0.2486, places=4)
            self.assertTrue(m9["fig8b_decidua_transfer"]["row15_16_formulas_missing"])
            self.assertAlmostEqual(
                m9["fig8b_decidua_transfer"]["replicate_t_tests"]["student_p_two_tailed"],
                0.248464,
                places=4,
            )
            self.assertAlmostEqual(m9["fig8b_decidua_transfer"]["pooled_fisher_p_two_tailed"], 0.196597, places=4)
            self.assertEqual(m9["fig6b_snanv_pc_cells"]["total"], 28)
            self.assertTrue(m9["fig6b_snanv_pc_cells"]["row5_hardcoded_pct_formulas_missing"])
            self.assertTrue(m9["fig6e_stella_localization"]["precent_header_typo"])
            self.assertTrue(m9["fig4g_lastoids_typo"])
            self.assertEqual(m9["all_sheets_comparision_typo_count"], 19)
            self.assertEqual(m9["comparision_sheets_count"], 14)
            self.assertEqual(m9["audited_sheets_comparision_typo_count"], 9)

            # With MOESM9 verified, manifest, artifacts, and reproduction command must pin MOESM9
            man = json.loads((out / "input_source_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(man["moesm9_sha256"], MOESM9_SHA256)
            self.assertEqual(man["moesm9_bytes"], MOESM9_BYTES)
            plan = json.loads((out / "reproduction_plan.json").read_text(encoding="utf-8"))
            self.assertIn("--moesm9", plan["command"])
            self.assertEqual(receipt["metadata"]["n_reported_unit_ids"], 0)

            xml_root = ET.fromstring(LOCAL_XML.read_bytes())
            xml_surnames = [
                "".join(s.itertext()).strip().replace("\u2019", "'")
                for s in xml_root.findall('.//article-meta//contrib[@contrib-type="author"]//surname')
            ]
            obs_doc = json.loads((out / "candidate_observations.json").read_text(encoding="utf-8"))
            self.assertEqual(len(obs_doc["artifacts"]), 5)
            self.assertEqual(obs_doc["cohort_coverage"][0]["denominator"]["value"], 727)
            inv_doc = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
            for surname in xml_surnames:
                self.assertIn(surname, obs_doc["source_revision"]["citation"])
                self.assertIn(surname, inv_doc["citation"])

            # Tampered optional MOESM9 must fail closed without publishing
            bad_m9 = Path(tmp) / "bad_m9.zip"
            bad_m9.write_bytes(b"tampered")
            out_bad = Path(tmp) / "audit-bad-m9"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_yu_2026_source(LOCAL_XML, LOCAL_M5, LOCAL_M6, LOCAL_M7, out_bad, moesm9_path=bad_m9)
            self.assertFalse(out_bad.exists())

    @requires_local_evidence("blastoids-2026-metabolic-reprogramming-2026-12-08")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Without MOESM9: zero unverified MOESM9 counts leaked, 4 artifacts verified
            audit_no9 = Path(tmp) / "audit-no9"
            val_no9 = Path(tmp) / "validated-no9"
            audit_yu_2026_source(LOCAL_XML, LOCAL_M5, LOCAL_M6, LOCAL_M7, audit_no9)
            obs_no9_text = (audit_no9 / "candidate_observations.json").read_text(encoding="utf-8")
            obs_no9 = json.loads(obs_no9_text)
            self.assertEqual(len(obs_no9["artifacts"]), 4)
            self.assertIsNone(obs_no9["cohort_coverage"][0]["denominator"]["value"])
            self.assertEqual(obs_no9["cohort_coverage"][0]["denominator"]["value_status"], "not_reported")
            self.assertNotIn("MOESM9 Fig 8b", obs_no9_text)
            self.assertNotIn("727", obs_no9_text)
            receipt_no9 = observation_report(audit_no9 / "candidate_observations.json", val_no9, source_root=ROOT)
            self.assertEqual(receipt_no9["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt_no9["metadata"]["n_cohort_coverage_records"], 1)
            self.assertTrue(verify_bundle(val_no9, strict=True)["bytes_verified"])

            # With MOESM9: all 5 artifacts (including MOESM9 ZIP) verified through observation_report
            audit_with9 = Path(tmp) / "audit-with9"
            val_with9 = Path(tmp) / "validated-with9"
            audit_yu_2026_source(LOCAL_XML, LOCAL_M5, LOCAL_M6, LOCAL_M7, audit_with9, moesm9_path=LOCAL_M9)
            receipt_with9 = observation_report(audit_with9 / "candidate_observations.json", val_with9, source_root=ROOT)
            self.assertEqual(receipt_with9["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt_with9["metadata"]["n_cohort_coverage_records"], 1)
            self.assertTrue(verify_bundle(val_with9, strict=True)["bytes_verified"])

    @requires_local_evidence("blastoids-2026-metabolic-reprogramming-2026-12-08")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second, moved = Path(tmp) / "a", Path(tmp) / "b", Path(tmp) / "reloc"
            audit_yu_2026_source(LOCAL_XML, LOCAL_M5, LOCAL_M6, LOCAL_M7, first)
            audit_yu_2026_source(LOCAL_XML, LOCAL_M5, LOCAL_M6, LOCAL_M7, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "yu_2026_forensic_checks.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    @requires_local_evidence("blastoids-2026-metabolic-reprogramming-2026-12-08")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main([
                        "audit-yu-2026-source",
                        "--xml", str(LOCAL_XML),
                        "--moesm5", str(LOCAL_M5),
                        "--moesm6", str(LOCAL_M6),
                        "--moesm7", str(LOCAL_M7),
                        "--moesm9", str(LOCAL_M9),
                        "--out", str(out),
                    ]),
                    0,
                )
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
