import contextlib
import csv
import io
import json
import shutil
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.erlich_source import (
    SOURCE_BYTES,
    SOURCE_PATH,
    SOURCE_SHA256,
    VASCULATURE_STL_PATH,
    VILLI_STL_PATH,
    _inspect_binary_stl,
    audit_erlich_source,
)
from wombmodels.observations import observation_report

from tests.local_evidence import requires_local_evidence

ROOT = Path(__file__).resolve().parents[1]
LOCAL_XML = ROOT / SOURCE_PATH
LOCAL_VASC_STL = ROOT / VASCULATURE_STL_PATH
LOCAL_VILLI_STL = ROOT / VILLI_STL_PATH
INVENTORY_PATH = ROOT / "config" / "source_inventories" / "erlich_2019_placental_microct.json"


class ErlichSourceAuditTests(unittest.TestCase):
    def test_inventory_guards_and_missing_xml_rejected_without_publishing(self):
        inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inv["review_status"], "candidate")
        self.assertEqual(inv["human_review"], "pending")
        self.assertIs(inv["evidence_md_promoted"], False)
        self.assertIs(inv["author_contact"], False)
        self.assertEqual(inv["biological_gate_changes"], 0)
        self.assertIs(inv["redistributed_in_git"], False)
        self.assertEqual(inv["audit_module"], "src/wombmodels/erlich_source.py")
        self.assertEqual(inv["audited_cells"]["total"], 25)
        self.assertEqual(inv["local_artifact_pin"]["sha256"], SOURCE_SHA256)
        self.assertEqual(inv["local_artifact_pin"]["size_bytes"], SOURCE_BYTES)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not exist"):
                audit_erlich_source(Path(tmp) / "missing.xml", out)
            self.assertFalse(out.exists())

    def test_tampered_xml_hash_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article>tampered</article>")
            out = Path(tmp) / "audit"
            with self.assertRaisesRegex(InputError, "does not match pinned"):
                audit_erlich_source(fake, out)
            self.assertFalse(out.exists())

    def test_symlink_xml_and_partial_optional_stl_args_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target.xml"
            target.write_bytes(b"<article/>")
            link = Path(tmp) / "link.xml"
            link.symlink_to(target)
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_erlich_source(link, Path(tmp) / "o1")
            with self.assertRaisesRegex(InputError, "together"):
                audit_erlich_source(target, Path(tmp) / "o2", vasculature_stl=target)

        # Binary STL parser must fail closed on short, 0-facet, truncated, and nonfinite float32 inputs
        with self.assertRaisesRegex(InputError, "84-byte"):
            _inspect_binary_stl(b"short", label="short.stl")
        zero_stl = b"empty" + b"\x00" * 75 + struct.pack("<I", 0)
        with self.assertRaisesRegex(InputError, "at least one facet"):
            _inspect_binary_stl(zero_stl, label="zero.stl")
        trunc_stl = b"trunc" + b"\x00" * 75 + struct.pack("<I", 2) + b"\x00" * 50
        with self.assertRaisesRegex(InputError, "length mismatch"):
            _inspect_binary_stl(trunc_stl, label="trunc.stl")
        nan_stl = (
            b"nan" + b"\x00" * 77 + struct.pack("<I", 1)
            + struct.pack("<12fH", 0.0, 0.0, 1.0, float("nan"), 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0)
        )
        with self.assertRaisesRegex(InputError, "nonfinite"):
            _inspect_binary_stl(nan_stl, label="nan.stl")
        inf_stl = (
            b"inf" + b"\x00" * 77 + struct.pack("<I", 1)
            + struct.pack("<12fH", float("inf"), 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0)
        )
        with self.assertRaisesRegex(InputError, "nonfinite"):
            _inspect_binary_stl(inf_stl, label="inf.stl")

    def test_cli_exits_two_on_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.xml"
            fake.write_bytes(b"<article/>")
            out = Path(tmp) / "existing"
            out.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
                main(["audit-erlich-source", "--source", str(fake), "--out", str(out)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("Output already exists", stderr.getvalue())

    @requires_local_evidence("erlich-2019-placental-microct-2026-12-08")
    def test_extracts_all_25_cells_and_flags_catches_with_optional_figshare_stls(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            receipt = audit_erlich_source(
                LOCAL_XML,
                out,
                vasculature_stl=LOCAL_VASC_STL,
                villi_stl=LOCAL_VILLI_STL,
            )
            self.assertEqual(receipt["bundle_kind"], "published_endpoint_source_audit")
            self.assertEqual(receipt["metadata"]["n_endpoints"], 25)
            report = json.loads((out / "source_audit_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(report["table_cell_counts"]["total"], 25)
            rc = report["recomputed_checks"]
            self.assertTrue(rc["confocal_microscopy_confirmed"])
            self.assertTrue(rc["single_placenta_confirmed"])
            self.assertTrue(rc["fixation_pressure_confounded"])
            self.assertTrue(rc["peripherial_typo_present"])
            self.assertAlmostEqual(rc["r_over_eta_max_min_ratio"], 8.0, places=4)
            self.assertAlmostEqual(rc["specimen_ratio_checks"][1]["ratio_diff"], -0.1667, places=4)
            self.assertAlmostEqual(rc["specimen_ratio_checks"][3]["ratio_diff"], 0.0826, places=4)
            stl = rc["figshare_stl_audit"]
            self.assertEqual(stl["status"], "verified")
            self.assertEqual(stl["vasculature_stl"]["facet_count"], 151_754)
            self.assertEqual(stl["vasculature_stl"]["unique_vertex_count"], 75_852)
            self.assertEqual(stl["vasculature_stl"]["zero_area_degenerate_facets"], 6)
            self.assertEqual(stl["villi_stl"]["facet_count"], 36_954)
            self.assertEqual(stl["villi_stl"]["unique_vertex_count"], 18_479)
            self.assertEqual(stl["villi_stl"]["zero_area_degenerate_facets"], 0)
            with (out / "tables_all_cells.csv").open(encoding="utf-8", newline="") as fh:
                self.assertEqual(len(list(csv.DictReader(fh))), 25)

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
            for obs in obs_doc["observations"]:
                lab = obs["model_system"]["laboratory_id"]
                self.assertNotIn("Southampton", lab)
                self.assertEqual(lab, "University of Manchester / MIT / University of Cambridge")

    @requires_local_evidence("erlich-2019-placental-microct-2026-12-08")
    def test_emitted_dataset_validates_through_observation_report_with_source_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit_out = Path(tmp) / "audit"
            val_out = Path(tmp) / "validated"
            audit_erlich_source(LOCAL_XML, audit_out)
            receipt = observation_report(audit_out / "candidate_observations.json", val_out, source_root=ROOT)
            self.assertEqual(receipt["metadata"]["source_file_verification_status"], "complete")
            self.assertEqual(receipt["metadata"]["n_cohort_coverage_records"], 1)
            self.assertTrue(verify_bundle(val_out, strict=True)["bytes_verified"])

    @requires_local_evidence("erlich-2019-placental-microct-2026-12-08")
    def test_deterministic_publication_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second, moved = Path(tmp) / "a", Path(tmp) / "b", Path(tmp) / "reloc"
            audit_erlich_source(LOCAL_XML, first)
            audit_erlich_source(LOCAL_XML, second)
            for fname in ("source_audit_summary.json", "candidate_observations.json", "tables_all_cells.csv", "receipt.json"):
                self.assertEqual((first / fname).read_bytes(), (second / fname).read_bytes())
            shutil.copytree(first, moved)
            self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    @requires_local_evidence("erlich-2019-placental-microct-2026-12-08")
    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-out"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main([
                        "audit-erlich-source",
                        "--source", str(LOCAL_XML),
                        "--vasculature-stl", str(LOCAL_VASC_STL),
                        "--villi-stl", str(LOCAL_VILLI_STL),
                        "--out", str(out),
                    ]),
                    0,
                )
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
