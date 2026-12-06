"""Exact-byte offline rerun-bundle tests across the core D12 twin & fault ladder (T21, T23, T24, T27-T31)."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.acquisition_spec import acquisition_spec
from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.common_cause_fault import common_cause_fault
from wombmodels.mechanical_twin import mechanical_twin
from wombmodels.multi_unit_contention import _run_experiment as run_multi_unit_contention
from wombmodels.reciprocal_twin import reciprocal_twin
from wombmodels.reproduction import (
    REPRODUCTION_BUNDLE_KIND,
    RERUN_ENTRY_POINTS,
    rerun_bundle,
)
from wombmodels.sensor_failover import sensor_failover
from wombmodels.transition_demand import transition_demand
from wombmodels.whole_path_twin import whole_path_twin

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"

D12_CASES = (
    ("t21", "dimensionless_whole_path_twin", whole_path_twin, "whole_path_twin_fixture.json", "input_config.json", "whole_path_twin_report.json"),
    ("t23", "dimensionless_mechanical_twin", mechanical_twin, "mechanical_twin_fixture.json", "input_config.json", "mechanical_twin_report.json"),
    ("t24", "dimensionless_acquisition_spec", acquisition_spec, "acquisition_spec_fixture.json", "input_config.json", "acquisition_spec_report.json"),
    ("t27", "dimensionless_reciprocal_twin", reciprocal_twin, "reciprocal_twin_fixture.json", "input_config.json", "reciprocal_twin_report.json"),
    ("t28", "dimensionless_sensor_failover", sensor_failover, "sensor_failover_fixture.json", "input_config.json", "sensor_failover_report.json"),
    ("t29", "dimensionless_common_cause_fault", common_cause_fault, "common_cause_fault_fixture.json", "source_config.json", "common_cause_fault_report.json"),
    ("t30", "dimensionless_multi_unit_contention", run_multi_unit_contention, "multi_unit_contention_fixture.json", "source_config.json", "multi_unit_contention_report.json"),
    ("t31", "dimensionless_transition_demand", transition_demand, "transition_demand_fixture.json", "source_config.json", "transition_demand_report.json"),
)


class D12LadderReproductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.bundles = {}
        for slug, kind, fn, fixture_name, _, _ in D12_CASES:
            out = cls.root / slug
            rec = fn(EXAMPLES / fixture_name, out)
            assert rec["bundle_kind"] == kind
            cls.bundles[slug] = out

    def test_all_eight_d12_bundles_carry_valid_rerun_plans(self):
        for slug, kind, _, _, cfg_name, _ in D12_CASES:
            with self.subTest(case=slug):
                plan = json.loads((self.bundles[slug] / "reproduction_plan.json").read_bytes())
                self.assertEqual(plan["bundle_kind"], kind)
                self.assertEqual(plan["entry_point"], RERUN_ENTRY_POINTS[kind])
                self.assertEqual(plan["inputs"], [cfg_name])
                self.assertEqual(plan["input_mapping"], {cfg_name: "config.json"})
                self.assertEqual(plan["report_kind"], REPRODUCTION_BUNDLE_KIND)

    def test_fresh_and_relocated_exact_byte_reruns_for_all_eight_d12_kinds(self):
        for slug, kind, _, _, _, _ in D12_CASES:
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

    def test_tampered_d12_bundle_rejected_before_publication(self):
        for slug, _, _, _, _, report_name in (("t21", *D12_CASES[0][1:]), ("t24", *D12_CASES[2][1:]), ("t30", *D12_CASES[6][1:])):
            with self.subTest(case=slug), tempfile.TemporaryDirectory() as tmp:
                bad = Path(tmp) / f"bad-{slug}"
                shutil.copytree(self.bundles[slug], bad)
                target = bad / report_name
                target.write_bytes(target.read_bytes() + b"\n")
                out = Path(tmp) / "out"
                with self.assertRaises(InputError):
                    rerun_bundle(bad, out)
                self.assertFalse(out.exists())

    def test_hash_valid_true_limitation_flag_rejected_before_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad-limit"
            shutil.copytree(self.bundles["t23"], bad)
            rec = json.loads((bad / "receipt.json").read_bytes())
            rec["metadata"]["biological_measurements"] = True
            plan = json.loads((bad / "reproduction_plan.json").read_bytes())
            raw_plan = json_bytes(plan)
            rec["outputs"]["reproduction_plan.json"] = {
                "sha256": sha256(raw_plan), "size_bytes": len(raw_plan),
            }
            (bad / "receipt.json").write_bytes(json_bytes(rec))
            out = Path(tmp) / "out"
            with self.assertRaisesRegex(InputError, "literal boolean false"):
                rerun_bundle(bad, out)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
