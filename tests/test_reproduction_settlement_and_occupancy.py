from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_habitat_missing_channel import PINNED_EXISTING_OUTPUTS, RUNNERS, assert_fixture_output_pins

from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.habitat_occupancy import habitat_occupancy_rollup
from wombmodels.reproduction import RERUN_ENTRY_POINTS, rerun_bundle
from wombmodels.settlement import emit_settlement_contribution

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class SettlementAndOccupancyReproductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.bundles = {}

        settlement_dir = cls.root / "settlement-bridge"
        emit_settlement_contribution(
            EXAMPLES / "settlement-001/scenario.json",
            EXAMPLES / "habitat_occupancy_fixture.json",
            EXAMPLES / "habitat_farm_water_fixture.json",
            bundle_out=settlement_dir,
        )
        cls.bundles["dimensionless_settlement_perfusion_bridge"] = settlement_dir

        occ_dir = cls.root / "habitat-occupancy"
        habitat_occupancy_rollup(EXAMPLES / "habitat_occupancy_fixture.json", occ_dir)
        cls.bundles["dimensionless_habitat_occupancy_rollup"] = occ_dir

    def test_total_supported_rerun_kinds_reaches_32_completing_all_unpinned_standalone_kinds(self):
        self.assertGreaterEqual(len(RERUN_ENTRY_POINTS), 32)
        for kind, bundle in self.bundles.items():
            with self.subTest(kind=kind):
                self.assertIn(kind, RERUN_ENTRY_POINTS)
                plan = json.loads((bundle / "reproduction_plan.json").read_text(encoding="utf-8"))
                self.assertEqual(plan["entry_point"], RERUN_ENTRY_POINTS[kind])
                self.assertEqual(plan["report_kind"], "synthetic_bundle_reproduction_check")

    def test_fresh_and_relocated_exact_byte_reruns_for_settlement_and_occupancy_bundles(self):
        for kind, source in self.bundles.items():
            with self.subTest(kind=kind):
                work = Path(tempfile.mkdtemp(dir=self.root))
                fresh_src = work / "fresh-src"
                shutil.copytree(source, fresh_src)
                fresh_out = work / "fresh-repro"

                report = rerun_bundle(fresh_src, fresh_out)
                self.assertEqual(report["reproduction_status"], "reproduced_exact")
                self.assertEqual(report["source_bundle_kind"], kind)
                self.assertTrue(verify_bundle(fresh_out, strict=True)["bytes_verified"])

                moved_src = work / "relocated-renamed-src"
                shutil.copytree(fresh_src, moved_src)
                shutil.rmtree(fresh_src)
                moved_out = work / "relocated-repro"

                moved_report = rerun_bundle(moved_src, moved_out)
                self.assertEqual(moved_report["reproduction_status"], "reproduced_exact")
                self.assertTrue(verify_bundle(moved_out, strict=True)["bytes_verified"])
                self.assertEqual(
                    (fresh_out / "reproduction_report.json").read_bytes(),
                    (moved_out / "reproduction_report.json").read_bytes(),
                )
                self.assertEqual(
                    (fresh_out / "receipt.json").read_bytes(),
                    (moved_out / "receipt.json").read_bytes(),
                )

    def test_non_default_settlement_generated_by_and_tamper_rejected_without_child(self):
        work = Path(tempfile.mkdtemp(dir=self.root))
        custom_settlement = work / "custom-genby"
        emit_settlement_contribution(
            EXAMPLES / "settlement-001/scenario.json",
            EXAMPLES / "habitat_occupancy_fixture.json",
            EXAMPLES / "habitat_farm_water_fixture.json",
            bundle_out=custom_settlement,
            generated_by="custom-nondefault-command",
        )
        out_custom = work / "repro-custom"
        with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
            with self.assertRaisesRegex(InputError, "generated_by"):
                rerun_bundle(custom_settlement, out_custom)
        execute.assert_not_called()
        self.assertFalse(out_custom.exists())

        # Non-canonical fixture filename -> rejected cleanly without invoking child
        renamed_occ = work / "custom_occ_name.json"
        shutil.copy2(EXAMPLES / "habitat_occupancy_fixture.json", renamed_occ)
        custom_name_bundle = work / "custom-name-settlement"
        emit_settlement_contribution(
            EXAMPLES / "settlement-001/scenario.json",
            renamed_occ,
            EXAMPLES / "habitat_farm_water_fixture.json",
            bundle_out=custom_name_bundle,
        )
        out_custom_name = work / "repro-custom-name"
        with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
            with self.assertRaisesRegex(InputError, "fixture filenames"):
                rerun_bundle(custom_name_bundle, out_custom_name)
        execute.assert_not_called()
        self.assertFalse(out_custom_name.exists())

        # Mutate 1 byte of occupancy summary -> strict verification fails before child execution
        tampered = work / "tampered-occ"
        shutil.copytree(self.bundles["dimensionless_habitat_occupancy_rollup"], tampered)
        target = tampered / "habitat_occupancy_summary.json"
        target.write_bytes(target.read_bytes() + b"\n")
        out_tampered = work / "repro-tampered"
        with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
            with self.assertRaisesRegex(InputError, "strict verification"):
                rerun_bundle(tampered, out_tampered)
        execute.assert_not_called()
        self.assertFalse(out_tampered.exists())

        # Mutate a literal-False limitation flag inside a re-signed occupancy receipt
        bad_lim = work / "bad-lim-occ"
        shutil.copytree(self.bundles["dimensionless_habitat_occupancy_rollup"], bad_lim)
        receipt = json.loads((bad_lim / "receipt.json").read_text(encoding="utf-8"))
        receipt["metadata"]["life_support_validation"] = True
        (bad_lim / "receipt.json").write_bytes(json_bytes(receipt))
        out_lim = work / "repro-bad-lim"
        with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
            with self.assertRaisesRegex(InputError, "literal boolean false"):
                rerun_bundle(bad_lim, out_lim)
        execute.assert_not_called()
        self.assertFalse(out_lim.exists())

    def test_nominal_habitat_occupancy_without_optional_metadata_keys_reruns_exact(self):
        """Ensure optional per_site_missing_channels / undeclared keys work both present and absent."""
        work = Path(tempfile.mkdtemp(dir=self.root))
        doc = json.loads((EXAMPLES / "habitat_occupancy_fixture.json").read_text(encoding="utf-8"))
        # Keep only the clean nominal site with no missing or undeclared fields
        nominal_sites = [
            s for s in doc["sites"]
            if not s["support_interface"].get("missing_channels")
            and all(not c.get("undeclared_fields") for c in s.get("autonomy_cases", []))
            and all(not c.get("undeclared_fields") for c in s.get("occupancy_cases", []))
        ]
        self.assertTrue(nominal_sites)
        doc["sites"] = [nominal_sites[0]]
        fixture_path = work / "nominal_occ.json"
        fixture_path.write_bytes(json_bytes(doc))
        nom_bundle = work / "nom-occ-bundle"
        receipt = habitat_occupancy_rollup(fixture_path, nom_bundle)
        self.assertNotIn("per_site_missing_channels", receipt["metadata"])
        self.assertNotIn("per_site_undeclared_field_cases", receipt["metadata"])
        repro_out = work / "nom-occ-repro"
        report = rerun_bundle(nom_bundle, repro_out)
        self.assertEqual(report["reproduction_status"], "reproduced_exact")
        self.assertTrue(verify_bundle(repro_out, strict=True)["bytes_verified"])

    def test_pinned_habitat_interface_stress_and_duty_hashes_remain_untouched(self):
        for (runner_name, fixture_name), expected_hashes in PINNED_EXISTING_OUTPUTS.items():
            with self.subTest(runner=runner_name, fixture=fixture_name):
                work = Path(tempfile.mkdtemp(dir=self.root))
                out = work / f"{runner_name}-{fixture_name}"
                RUNNERS[runner_name](EXAMPLES / fixture_name, out)
                assert_fixture_output_pins(self, out, expected_hashes)
                plan = json.loads((out / "reproduction_plan.json").read_text(encoding="utf-8"))
                self.assertNotIn("entry_point", plan)


if __name__ == "__main__":
    unittest.main()
