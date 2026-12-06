"""Exact-byte offline rerun-bundle tests across the remaining 10 standalone theory, verification & early-D12 kinds."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.collection_accounting import collection_accounting
from wombmodels.developmental_models import simulate_mechanics, simulate_transport
from wombmodels.growth_mechanics import growth_mechanics
from wombmodels.growth_scaling import growth_scaling
from wombmodels.numerical_verification import (
    verify_mechanics_accuracy,
    verify_transport_accuracy,
    verify_transport_matrix,
)
from wombmodels.reproduction import (
    REPRODUCTION_BUNDLE_KIND,
    RERUN_ENTRY_POINTS,
    rerun_bundle,
)
from wombmodels.spatial_delivery import spatial_delivery
from wombmodels.transport_identifiability import transport_identifiability

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"

STANDALONE_CASES = (
    ("transport", "dimensionless_transport_theory", simulate_transport, "transport_fixture.json", "transport_report.json"),
    ("mechanics", "dimensionless_mechanics_theory", simulate_mechanics, "mechanics_fixture.json", "mechanics_report.json"),
    ("vtr", "dimensionless_transport_numerical_verification", verify_transport_accuracy, "transport_fixture.json", "numerical_verification_report.json"),
    ("vme", "dimensionless_mechanics_numerical_verification", verify_mechanics_accuracy, "mechanics_fixture.json", "mechanics_verification_report.json"),
    ("vtm", "dimensionless_transport_parameter_matrix_numerical_verification", verify_transport_matrix, "transport_fixture.json", "transport_matrix_report.json"),
    ("tid", "dimensionless_transport_identifiability", transport_identifiability, "transport_identifiability_fixture.json", "transport_identifiability_report.json"),
    ("cac", "dimensionless_collection_accounting", collection_accounting, "collection_accounting_fixture.json", "accounting_report.json"),
    ("t19", "dimensionless_growth_scaling_theory", growth_scaling, "growth_scaling_fixture.json", "growth_scaling_report.json"),
    ("t20", "dimensionless_spatial_delivery_theory", spatial_delivery, "spatial_delivery_fixture.json", "spatial_delivery_report.json"),
    ("t22", "dimensionless_growth_mechanics_theory", growth_mechanics, "growth_mechanics_fixture.json", "growth_mechanics_report.json"),
)


class StandaloneTheoryAndEarlyD12ReproductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.bundles = {}
        for slug, kind, fn, fixture_name, _ in STANDALONE_CASES:
            out = cls.root / slug
            rec = fn(EXAMPLES / fixture_name, out)
            assert rec["bundle_kind"] == kind
            cls.bundles[slug] = out

    def test_total_supported_rerun_kinds_reaches_24_and_all_ten_plans_match(self):
        self.assertGreaterEqual(len(RERUN_ENTRY_POINTS), 24)
        for slug, kind, _, _, _ in STANDALONE_CASES:
            with self.subTest(case=slug):
                plan = json.loads((self.bundles[slug] / "reproduction_plan.json").read_bytes())
                self.assertEqual(plan["bundle_kind"], kind)
                self.assertEqual(plan["entry_point"], RERUN_ENTRY_POINTS[kind])
                self.assertEqual(plan["inputs"], ["input_config.json"])
                self.assertEqual(plan["input_mapping"], {"input_config.json": "config.json"})
                self.assertEqual(plan["report_kind"], REPRODUCTION_BUNDLE_KIND)

    def test_fresh_and_relocated_exact_byte_reruns_for_all_ten_standalone_kinds(self):
        for slug, kind, _, _, _ in STANDALONE_CASES:
            with self.subTest(case=slug), tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                orig_copy = tmp_path / f"orig-{slug}"
                reloc_copy = tmp_path / f"renamed-{slug}"
                shutil.copytree(self.bundles[slug], orig_copy)
                shutil.copytree(self.bundles[slug], reloc_copy)

                fresh_out = tmp_path / f"fresh-rerun-{slug}"
                fresh_rep = rerun_bundle(orig_copy, fresh_out)
                self.assertEqual(fresh_rep["reproduction_status"], "reproduced_exact")
                self.assertEqual(fresh_rep["source_bundle_kind"], kind)
                self.assertEqual(fresh_rep["entry_point"], RERUN_ENTRY_POINTS[kind])
                self.assertTrue(fresh_rep["comparison"]["exact_match"])
                self.assertTrue(verify_bundle(fresh_out, strict=True)["bytes_verified"])

                shutil.rmtree(orig_copy)
                reloc_out = tmp_path / f"reloc-rerun-{slug}"
                reloc_rep = rerun_bundle(reloc_copy, reloc_out)
                self.assertEqual(reloc_rep["reproduction_status"], "reproduced_exact")
                self.assertTrue(verify_bundle(reloc_out, strict=True)["bytes_verified"])
                self.assertEqual(
                    (fresh_out / "reproduction_report.json").read_bytes(),
                    (reloc_out / "reproduction_report.json").read_bytes(),
                )
                self.assertEqual(
                    (fresh_out / "receipt.json").read_bytes(),
                    (reloc_out / "receipt.json").read_bytes(),
                )

    def test_tampered_standalone_bundles_rejected_before_publication(self):
        for slug, _, _, _, report_name in (STANDALONE_CASES[0], STANDALONE_CASES[5], STANDALONE_CASES[7]):
            with self.subTest(case=slug), tempfile.TemporaryDirectory() as tmp:
                bad = Path(tmp) / f"bad-{slug}"
                shutil.copytree(self.bundles[slug], bad)
                target = bad / report_name
                target.write_bytes(target.read_bytes() + b"\n")
                out = Path(tmp) / "out"
                with self.assertRaises(InputError):
                    rerun_bundle(bad, out)
                self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
