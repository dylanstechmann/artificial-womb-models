"""Tests for the consolidated unpriced measurement-capability ledger (T25 + T32-T35)."""
import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.acquisition_spec import acquisition_spec
from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main
from wombmodels.cue_divergence import cue_divergence
from wombmodels.measurement_ledger import RESULT_KIND, measurement_ledger
from wombmodels.mechanical_cue import mechanical_cue
from wombmodels.platform_requirements import platform_requirements
from wombmodels.shunt_redistribution import shunt_redistribution
from wombmodels.station_observability import station_observability

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class MeasurementLedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.t24 = cls.root / "t24"
        cls.t25 = cls.root / "t25"
        cls.t32 = cls.root / "t32"
        cls.t33 = cls.root / "t33"
        cls.t34 = cls.root / "t34"
        cls.t35 = cls.root / "t35"
        cls.out = cls.root / "ledger"

        acquisition_spec(EXAMPLES / "acquisition_spec_fixture.json", cls.t24)
        platform_requirements(EXAMPLES / "platform_requirements_fixture.json", cls.t24, cls.t25)
        station_observability(EXAMPLES / "station_observability_fixture.json", cls.t32)
        cue_divergence(EXAMPLES / "cue_divergence_fixture.json", cls.t33)
        mechanical_cue(EXAMPLES / "mechanical_cue_fixture.json", cls.t34)
        shunt_redistribution(EXAMPLES / "shunt_redistribution_fixture.json", cls.t35)
        cls.receipt = measurement_ledger(
            platform_dir=cls.t25,
            t32_dir=cls.t32,
            t33_dir=cls.t33,
            t34_dir=cls.t34,
            t35_dir=cls.t35,
            output=cls.out,
        )
        cls.report = json.loads((cls.out / "measurement_ledger_report.json").read_bytes())

    def test_bundle_kind_is_registered_as_known_and_dimensionless(self):
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)

    def test_consolidates_exact_12_required_and_13_excluded_or_insufficient_channels(self):
        counts = self.report["counts"]
        self.assertEqual(counts["upstream_bundles_verified"], 5)
        self.assertEqual(counts["frozen_core_required_channels"], 3)
        self.assertEqual(counts["operational_addendum_required_channels"], 9)
        self.assertEqual(counts["required_channels_combined"], 12)
        self.assertEqual(counts["excluded_or_insufficient_channels"], 13)
        self.assertEqual(counts["competing_failure_classes_covered"], 5)

        req_names = [c["channel"] for c in self.report["required_channels"]]
        self.assertEqual(
            req_names,
            [
                "wall_strain",
                "deep_receipt_rate",
                "progression",
                "station_operational_state",
                "station_active_unit",
                "cue_level",
                "lineage_maturation",
                "signed_strain_anisotropy",
                "signed_axis_polarity",
                "primary_maturation",
                "visceral_maturation",
                "edema_fraction",
            ],
        )
        with (self.out / "consolidated_channels.csv").open(encoding="utf-8", newline="") as fh:
            csv_rows = list(csv.DictReader(fh))
        self.assertEqual(len(csv_rows), 25)
        self.assertTrue(all(row["price"] == "" for row in csv_rows))

    def test_competing_failure_traceability_covers_all_t18_failures_and_u10(self):
        with (self.out / "competing_failure_traceability.csv").open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 5)
        ids = [row["failure_class_id"] for row in rows]
        self.assertEqual(
            ids,
            [
                "T18_failure_1_delivery_lag",
                "U10_shared_station_contention",
                "T18_failure_2_and_4a_cue_tissue_use",
                "T18_failure_4b_anisotropic_mechanics",
                "T18_failure_3_shunt_edema",
            ],
        )

    def test_recursive_no_invented_prices_or_monetary_totals(self):
        self.assertTrue(self.report["all_prices_null"])
        self.assertFalse(self.report["price_totals_computed"])
        self.assertFalse(self.report["procurement_authorized"])
        self.assertFalse(self.report["biological_validation_claim"])
        self.assertTrue(self.report["t24_t25_core_unmutated"])

        def scan(val):
            if isinstance(val, dict):
                for key, item in val.items():
                    low = key.lower()
                    if low == "price" or low.endswith("_price"):
                        self.assertIsNone(item, f"Non-null price field {key}: {item}")
                    self.assertFalse(low.startswith("total_price"), key)
                    scan(item)
            elif isinstance(val, list):
                for item in val:
                    scan(item)

        scan(self.report)

    def test_pins_exact_upstream_receipt_and_report_sha256s_without_paths(self):
        manifest_text = (self.out / "upstream_receipts_manifest.json").read_text(encoding="utf-8")
        self.assertNotIn(str(self.root), manifest_text)
        bundles = self.report["upstream_bundles"]
        self.assertEqual(bundles["T25"]["receipt_sha256"], sha256((self.t25 / "receipt.json").read_bytes()))
        self.assertEqual(bundles["T32"]["receipt_sha256"], sha256((self.t32 / "receipt.json").read_bytes()))
        self.assertEqual(bundles["T33"]["receipt_sha256"], sha256((self.t33 / "receipt.json").read_bytes()))
        self.assertEqual(bundles["T34"]["receipt_sha256"], sha256((self.t34 / "receipt.json").read_bytes()))
        self.assertEqual(bundles["T35"]["receipt_sha256"], sha256((self.t35 / "receipt.json").read_bytes()))

    def test_rejects_tampered_upstream_bundle_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_t35 = Path(tmp) / "bad_t35"
            shutil.copytree(self.t35, bad_t35)
            target = bad_t35 / "shunt_redistribution_report.json"
            target.write_bytes(target.read_bytes() + b"\n")
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "strict verification"):
                measurement_ledger(
                    platform_dir=self.t25, t32_dir=self.t32, t33_dir=self.t33,
                    t34_dir=self.t34, t35_dir=bad_t35, output=out,
                )
            self.assertFalse(out.exists())

    def test_rejects_wrong_upstream_kind_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "kind mismatch"):
                measurement_ledger(
                    platform_dir=self.t25, t32_dir=self.t33, t33_dir=self.t33,
                    t34_dir=self.t34, t35_dir=self.t35, output=out,
                )
            self.assertFalse(out.exists())

    def test_rejects_hash_valid_non_null_price_or_t24_mutation_without_publishing(self):
        for case in ("non_null_price", "mutates_t24", "procurement_true"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                bad = Path(tmp) / f"bad_{case}"
                shutil.copytree(self.t35, bad)
                rep = json.loads((bad / "shunt_redistribution_report.json").read_bytes())
                if case == "non_null_price":
                    rep["measurement_addendum"]["channels"][0]["price"] = 100.0
                elif case == "mutates_t24":
                    rep["measurement_addendum"]["mutates_t24_t25_architecture_discrimination_spec"] = True
                else:
                    rep["measurement_addendum"]["procurement_authorized"] = True
                raw_rep = json_bytes(rep)
                (bad / "shunt_redistribution_report.json").write_bytes(raw_rep)
                rec = json.loads((bad / "receipt.json").read_bytes())
                rec["outputs"]["shunt_redistribution_report.json"] = {
                    "sha256": sha256(raw_rep), "size_bytes": len(raw_rep),
                }
                (bad / "receipt.json").write_bytes(json_bytes(rec))
                out = Path(tmp) / "out"
                with self.assertRaises(InputError):
                    measurement_ledger(
                        platform_dir=self.t25, t32_dir=self.t32, t33_dir=self.t33,
                        t34_dir=self.t34, t35_dir=bad, output=out,
                    )
                self.assertFalse(out.exists())

    def test_deterministic_publication_and_exclusive_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            out1, out2 = Path(tmp) / "o1", Path(tmp) / "o2"
            measurement_ledger(
                platform_dir=self.t25, t32_dir=self.t32, t33_dir=self.t33,
                t34_dir=self.t34, t35_dir=self.t35, output=out1,
            )
            measurement_ledger(
                platform_dir=self.t25, t32_dir=self.t32, t33_dir=self.t33,
                t34_dir=self.t34, t35_dir=self.t35, output=out2,
            )
            for name in sorted(p.name for p in out1.iterdir()):
                self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes(), name)
            with self.assertRaisesRegex(InputError, "already exists"):
                measurement_ledger(
                    platform_dir=self.t25, t32_dir=self.t32, t33_dir=self.t33,
                    t34_dir=self.t34, t35_dir=self.t35, output=out1,
                )

    def test_cli_round_trip_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-ledger"
            rc = main([
                "measurement-ledger",
                "--platform", str(self.t25),
                "--t32", str(self.t32),
                "--t33", str(self.t33),
                "--t34", str(self.t34),
                "--t35", str(self.t35),
                "--out", str(out),
            ])
            self.assertEqual(rc, 0)
            moved = Path(tmp) / "relocated"
            shutil.copytree(out, moved)
            shutil.rmtree(out)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("measurement-ledger", checked["rerun_command"])


if __name__ == "__main__":
    unittest.main()
