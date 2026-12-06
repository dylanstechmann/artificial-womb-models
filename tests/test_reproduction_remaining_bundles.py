from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wombmodels.acquisition_spec import acquisition_spec
from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.design_sweep import sweep
from wombmodels.evidence import evidence_report
from wombmodels.observations import observation_report
from wombmodels.phenotype_intake import phenotype_report
from wombmodels.platform_requirements import platform_requirements
from wombmodels.reproduction import RERUN_ENTRY_POINTS, rerun_bundle
from wombmodels.schematics import publish_schematic

ROOT = Path(__file__).resolve().parents[1]


class RemainingBundlesReproductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.bundles = {}

        spec_dir = cls.root / "t24-spec"
        acquisition_spec(ROOT / "examples/acquisition_spec_fixture.json", spec_dir)

        t25_dir = cls.root / "t25-platform"
        platform_requirements(ROOT / "examples/platform_requirements_fixture.json", spec_dir, t25_dir)
        cls.bundles["dimensionless_platform_requirements"] = t25_dir

        sweep_dir = cls.root / "design-sweep"
        sweep(ROOT / "examples/exchange_fixture.json", sweep_dir, replicates=1)
        cls.bundles["synthetic_exchange_design_sweep"] = sweep_dir

        ev_dir = cls.root / "evidence"
        evidence_report(ROOT / "config/evidence.json", ev_dir)
        cls.bundles["reviewed_evidence_map"] = ev_dir

        obs_dir = cls.root / "observations"
        observation_report(ROOT / "examples/observation_intake_fixture.json", obs_dir)
        cls.bundles["developmental_observation_intake"] = obs_dir

        pheno_dir = cls.root / "phenotypes"
        phenotype_report(ROOT / "examples/phenotype_intake_fixture.json", pheno_dir)
        cls.bundles["specimen_phenotype_intake"] = pheno_dir

        schem_dir = cls.root / "schematic"
        publish_schematic(ROOT / "config/schematics/ectogenesis_platform_v1.json", schem_dir)
        cls.bundles["machine_schematic"] = schem_dir

    def test_total_supported_rerun_kinds_reaches_30_covering_all_17_d12_tasks(self):
        self.assertGreaterEqual(len(RERUN_ENTRY_POINTS), 30)
        for kind, bundle in self.bundles.items():
            with self.subTest(kind=kind):
                self.assertIn(kind, RERUN_ENTRY_POINTS)
                plan = json.loads((bundle / "reproduction_plan.json").read_text(encoding="utf-8"))
                self.assertEqual(plan["entry_point"], RERUN_ENTRY_POINTS[kind])
                self.assertEqual(plan["report_kind"], "synthetic_bundle_reproduction_check")

    def test_fresh_and_relocated_exact_byte_reruns_for_all_six_remaining_kinds(self):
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

    def test_source_root_observation_and_phenotype_bundles_rejected_without_child(self):
        work = Path(tempfile.mkdtemp(dir=self.root))
        # Create a minimal local file so --source-root verification succeeds ("complete")
        src_root = work / "srcroot"
        src_root.mkdir()
        sample = src_root / "sample.txt"
        sample.write_bytes(b"synthetic local evidence\n")
        sample_sha = sha256(sample.read_bytes())

        obs_card = json.loads((ROOT / "examples/observation_intake_fixture.json").read_text(encoding="utf-8"))
        art_id = obs_card["artifacts"][0]["artifact_id"]
        obs_card["artifacts"][0]["local_path"] = "sample.txt"
        obs_card["artifacts"][0]["sha256"] = sample_sha
        for rec in obs_card["observations"]:
            if rec["source"]["artifact_id"] == art_id:
                rec["source"]["sha256"] = sample_sha
        obs_card_path = work / "obs_card.json"
        obs_card_path.write_bytes(json_bytes(obs_card))
        obs_sr_bundle = work / "obs-with-source-root"
        observation_report(obs_card_path, obs_sr_bundle, source_root=src_root)

        pheno_card = json.loads((ROOT / "examples/phenotype_intake_fixture.json").read_text(encoding="utf-8"))
        p_art_id = pheno_card["observation_dataset"]["artifacts"][0]["artifact_id"]
        pheno_card["observation_dataset"]["artifacts"][0]["local_path"] = "sample.txt"
        pheno_card["observation_dataset"]["artifacts"][0]["sha256"] = sample_sha
        for rec in pheno_card["observation_dataset"]["observations"]:
            if rec["source"]["artifact_id"] == p_art_id:
                rec["source"]["sha256"] = sample_sha
        pheno_card_path = work / "pheno_card.json"
        pheno_card_path.write_bytes(json_bytes(pheno_card))
        pheno_sr_bundle = work / "pheno-with-source-root"
        phenotype_report(pheno_card_path, pheno_sr_bundle, source_root=src_root)

        for label, bundle in (("observations", obs_sr_bundle), ("phenotypes", pheno_sr_bundle)):
            with self.subTest(bundle=label):
                out = work / f"repro-{label}"
                with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
                    with self.assertRaisesRegex(InputError, "--source-root"):
                        rerun_bundle(bundle, out)
                execute.assert_not_called()
                self.assertFalse(out.exists())

    def test_design_sweep_replicates_mismatch_and_tamper_rejected_without_child(self):
        work = Path(tempfile.mkdtemp(dir=self.root))
        bad_sweep = work / "bad-sweep"
        shutil.copytree(self.bundles["synthetic_exchange_design_sweep"], bad_sweep)
        plan = json.loads((bad_sweep / "sweep_plan.json").read_text(encoding="utf-8"))
        plan["replicates_per_design"] = 2
        plan_raw = json_bytes(plan)
        (bad_sweep / "sweep_plan.json").write_bytes(plan_raw)
        receipt = json.loads((bad_sweep / "receipt.json").read_text(encoding="utf-8"))
        receipt["outputs"]["sweep_plan.json"] = {"sha256": sha256(plan_raw), "size_bytes": len(plan_raw)}
        (bad_sweep / "receipt.json").write_bytes(json_bytes(receipt))
        out = work / "bad-sweep-repro"
        with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
            with self.assertRaisesRegex(InputError, "replicates_per_design"):
                rerun_bundle(bad_sweep, out)
        execute.assert_not_called()
        self.assertFalse(out.exists())

        bad_t25 = work / "bad-t25"
        shutil.copytree(self.bundles["dimensionless_platform_requirements"], bad_t25)
        (bad_t25 / "consumed_spec_report.json").write_bytes(
            (bad_t25 / "consumed_spec_report.json").read_bytes() + b"\n"
        )
        out2 = work / "bad-t25-repro"
        with mock.patch("wombmodels.reproduction._execute_entry_point") as execute:
            with self.assertRaisesRegex(InputError, "strict verification"):
                rerun_bundle(bad_t25, out2)
        execute.assert_not_called()
        self.assertFalse(out2.exists())


if __name__ == "__main__":
    unittest.main()
