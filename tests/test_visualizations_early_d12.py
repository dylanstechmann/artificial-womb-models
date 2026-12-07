import json
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.growth_mechanics import growth_mechanics
from wombmodels.growth_scaling import growth_scaling
from wombmodels.multi_unit_contention import _run_experiment as run_multi_unit_contention
from wombmodels.shunt_redistribution import shunt_redistribution
from wombmodels.spatial_delivery import spatial_delivery
from wombmodels.visualizations import (
    EARLY_D12_KINDS,
    GROWTH_MECHANICS_AXES,
    GROWTH_SCALING_AXES,
    SOURCE_KINDS,
    SPATIAL_DELIVERY_AXES,
    load_twin_bundle,
    publish_visualization,
)
from wombmodels.whole_path_twin import whole_path_twin

ROOT = Path(__file__).resolve().parents[1]


def _extract_embedded_data(html_text: str) -> dict:
    payload = html_text.split('<script id="trajectory-data" type="application/json">', 1)[1]
    return json.loads(payload.split("</script>", 1)[0])


class EarlyD12VisualizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.sources = {}
        producers = {
            "t19": (growth_scaling, ROOT / "examples/growth_scaling_fixture.json"),
            "t20": (spatial_delivery, ROOT / "examples/spatial_delivery_fixture.json"),
            "t22": (growth_mechanics, ROOT / "examples/growth_mechanics_fixture.json"),
            "t21": (whole_path_twin, ROOT / "examples/whole_path_twin_fixture.json"),
            "t30": (run_multi_unit_contention, ROOT / "examples/multi_unit_contention_fixture.json"),
            "t35": (shunt_redistribution, ROOT / "examples/shunt_redistribution_fixture.json"),
        }
        for key, (producer, config_path) in producers.items():
            target = cls.root / f"src-{key}"
            producer(config_path, target)
            cls.sources[key] = target

    def test_source_kinds_covers_all_fourteen_d12_trajectory_twin_families(self):
        self.assertGreaterEqual(len(SOURCE_KINDS), 14)
        self.assertEqual(
            EARLY_D12_KINDS,
            {
                "dimensionless_growth_scaling_theory",
                "dimensionless_spatial_delivery_theory",
                "dimensionless_growth_mechanics_theory",
            },
        )
        self.assertTrue(EARLY_D12_KINDS.issubset(SOURCE_KINDS))

    def test_t19_t20_t22_render_offline_relocate_and_expose_expected_axes(self):
        cases = [
            (
                "t19",
                "dimensionless_growth_scaling_theory",
                ["configured", "witness"],
                ["dimensionless_time", "delivered_flux", "tissue_stock"],
                [
                    "dimensionless_time",
                    "size",
                    "capacity_margin",
                    "request_fraction",
                    "served_fraction",
                    "delivered_flux",
                    "bulk_stock",
                    "cumulative_unserved",
                    "capacity",
                    "demand",
                    "tissue_stock",
                ],
            ),
            (
                "t20",
                "dimensionless_spatial_delivery_theory",
                ["configured", "witness"],
                ["dimensionless_time", "compartment_1", "compartment_3"],
                [
                    "dimensionless_time",
                    "compartment_1",
                    "compartment_2",
                    "compartment_3",
                ],
            ),
            (
                "t22",
                "dimensionless_growth_mechanics_theory",
                ["damage_witness", "fixed_stiffness", "paced"],
                ["dimensionless_time", "strain", "cumulative_damage"],
                [
                    "dimensionless_time",
                    "size",
                    "load",
                    "stiffness",
                    "equilibrium_strain",
                    "strain",
                    "safety_margin",
                    "cumulative_damage",
                ],
            ),
        ]
        for label, expected_kind, expected_variants, expected_defaults, expected_axes in cases:
            with self.subTest(bundle=label):
                work = Path(tempfile.mkdtemp(dir=self.root))
                src_copy = work / "source"
                shutil.copytree(self.sources[label], src_copy)
                src_receipt = json.loads((src_copy / "receipt.json").read_text(encoding="utf-8"))
                self.assertNotIn("n_variants", src_receipt["metadata"])
                self.assertTrue(src_receipt["metadata"]["structural_counterexample"])
                self.assertFalse(src_receipt["metadata"]["biological_measurements"])

                out = work / "view"
                receipt = publish_visualization(src_copy, out)
                self.assertEqual(receipt["bundle_kind"], "dimensionless_twin_3d_visualization")
                self.assertEqual(receipt["metadata"]["n_variants"], len(expected_variants))
                self.assertFalse(receipt["metadata"]["biological_measurements"])

                checked = verify_bundle(out, strict=True)
                self.assertTrue(checked["bytes_verified"], checked["errors"])
                self.assertEqual(checked["ancestry_resolved"], "resolved")

                report = json.loads((out / "visualization_report.json").read_text(encoding="utf-8"))
                self.assertEqual(report["source_bundle_kind"], expected_kind)
                self.assertEqual(report["variants"], expected_variants)
                self.assertEqual(report["axes"], expected_axes)

                page = (out / "index.html").read_text(encoding="utf-8")
                self.assertNotIn("https://", page)
                self.assertNotIn("http://", page.replace("http://www.w3.org/2000/svg", ""))
                self.assertNotIn("fetch(", page)
                self.assertNotIn("XMLHttpRequest", page)
                data = _extract_embedded_data(page)
                self.assertEqual([item["name"] for item in data["series"]], expected_variants)
                self.assertEqual(data["axes"], expected_axes)
                self.assertEqual(
                    [data["axes"][idx] for idx in data["defaults"]],
                    expected_defaults,
                )

                svg = (out / "trajectory.svg").read_text(encoding="utf-8")
                root = ET.fromstring(svg)
                self.assertTrue(root.tag.endswith("svg"))
                self.assertNotIn("<script", svg)
                for idx, axis in enumerate(expected_defaults):
                    self.assertIn(f"{'XYZ'[idx]}: {axis}", svg)

                moved = work / "relocated"
                shutil.copytree(out, moved)
                shutil.rmtree(src_copy)
                relocated = verify_bundle(moved, strict=True)
                self.assertTrue(relocated["bytes_verified"], relocated["errors"])
                self.assertEqual(relocated["ancestry_resolved"], "resolved")

    def test_cli_publishes_t19_t20_and_t22_views(self):
        for label in ("t19", "t20", "t22"):
            with self.subTest(bundle=label):
                out = Path(tempfile.mkdtemp(dir=self.root)) / "cli-view"
                self.assertEqual(
                    main(["visualize-twin", "--bundle", str(self.sources[label]), "--out", str(out)]),
                    0,
                )
                checked = verify_bundle(out, strict=True)
                self.assertTrue(checked["bytes_verified"], checked["errors"])

    def test_t20_two_compartment_fallback_defaults_cleanly(self):
        work = Path(tempfile.mkdtemp(dir=self.root))
        cfg = json.loads((ROOT / "examples/spatial_delivery_fixture.json").read_text(encoding="utf-8"))
        cfg["observed_depth"] = 1
        cfg["chain"] = [
            {"loss": 0.4, "transfer": 1.2, "use": 0.1},
            {"loss": 0.3, "transfer": 0.0, "use": 0.9},
        ]
        cfg["witness_chain"] = [
            {"loss": 0.4, "transfer": 1.2, "use": 0.1},
            {"loss": 0.1, "transfer": 0.4, "use": 0.2},
            {"loss": 0.1, "transfer": 0.0, "use": 0.5},
        ]
        cfg_path = work / "two_compartment.json"
        cfg_path.write_bytes(json_bytes(cfg))
        src = work / "src"
        spatial_delivery(cfg_path, src)
        out = work / "view"
        publish_visualization(src, out)
        self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])
        data = _extract_embedded_data((out / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(data["axes"], ["dimensionless_time", "compartment_1", "compartment_2"])
        self.assertEqual(
            [data["axes"][idx] for idx in data["defaults"]],
            ["dimensionless_time", "compartment_1", "compartment_2"],
        )

    def test_tamper_and_missing_columns_or_files_rejected_without_publication(self):
        # 1. Tampered CSV bytes fail strict verification before publication for T19, T20, T22
        tamper_targets = [
            ("t19", "trajectory.csv"),
            ("t20", "witness_trajectory.csv"),
            ("t22", "trajectory_paced.csv"),
        ]
        for label, filename in tamper_targets:
            with self.subTest(tamper=label):
                work = Path(tempfile.mkdtemp(dir=self.root))
                src = work / "src"
                shutil.copytree(self.sources[label], src)
                csv_path = src / filename
                csv_path.write_bytes(csv_path.read_bytes() + b"\n")
                out = work / "view"
                with self.assertRaisesRegex(InputError, "strict verification"):
                    publish_visualization(src, out)
                self.assertFalse(out.exists())

        # 2. T19 missing required witness column (hash-valid)
        work_t19_col = Path(tempfile.mkdtemp(dir=self.root))
        src_t19_col = work_t19_col / "src"
        shutil.copytree(self.sources["t19"], src_t19_col)
        t19_csv = src_t19_col / "trajectory.csv"
        lines = t19_csv.read_text(encoding="utf-8").splitlines()
        header = lines[0].split(",")
        drop_idx = header.index("tissue_stock_witness")
        rebuilt = "\n".join(
            ",".join(col for i, col in enumerate(row.split(",")) if i != drop_idx)
            for row in lines
        ) + "\n"
        rebuilt_bytes = rebuilt.encode("utf-8")
        t19_csv.write_bytes(rebuilt_bytes)
        r_t19_col = json.loads((src_t19_col / "receipt.json").read_text(encoding="utf-8"))
        r_t19_col["outputs"]["trajectory.csv"] = {
            "sha256": sha256(rebuilt_bytes),
            "size_bytes": len(rebuilt_bytes),
        }
        (src_t19_col / "receipt.json").write_bytes(json_bytes(r_t19_col))
        out_t19_col = work_t19_col / "view"
        with self.assertRaisesRegex(InputError, "tissue_stock_witness"):
            publish_visualization(src_t19_col, out_t19_col)
        self.assertFalse(out_t19_col.exists())

        # 3. T19 missing trajectory.csv in receipt outputs (hash-valid)
        work_t19_miss = Path(tempfile.mkdtemp(dir=self.root))
        src_t19_miss = work_t19_miss / "src"
        shutil.copytree(self.sources["t19"], src_t19_miss)
        (src_t19_miss / "trajectory.csv").unlink()
        r_t19_miss = json.loads((src_t19_miss / "receipt.json").read_text(encoding="utf-8"))
        del r_t19_miss["outputs"]["trajectory.csv"]
        (src_t19_miss / "receipt.json").write_bytes(json_bytes(r_t19_miss))
        out_t19_miss = work_t19_miss / "view"
        with self.assertRaisesRegex(InputError, "trajectory.csv"):
            publish_visualization(src_t19_miss, out_t19_miss)
        self.assertFalse(out_t19_miss.exists())

        # 4. T20 missing witness_trajectory.csv in receipt outputs (hash-valid)
        work_t20 = Path(tempfile.mkdtemp(dir=self.root))
        src_t20 = work_t20 / "src"
        shutil.copytree(self.sources["t20"], src_t20)
        (src_t20 / "witness_trajectory.csv").unlink()
        r_t20 = json.loads((src_t20 / "receipt.json").read_text(encoding="utf-8"))
        del r_t20["outputs"]["witness_trajectory.csv"]
        (src_t20 / "receipt.json").write_bytes(json_bytes(r_t20))
        out_t20 = work_t20 / "view"
        with self.assertRaisesRegex(InputError, "witness_trajectory.csv"):
            publish_visualization(src_t20, out_t20)
        self.assertFalse(out_t20.exists())

        # 5. T22 missing one trajectory_*.csv file in receipt outputs (hash-valid)
        work_t22 = Path(tempfile.mkdtemp(dir=self.root))
        src_t22 = work_t22 / "src"
        shutil.copytree(self.sources["t22"], src_t22)
        (src_t22 / "trajectory_damage_witness.csv").unlink()
        r_t22 = json.loads((src_t22 / "receipt.json").read_text(encoding="utf-8"))
        del r_t22["outputs"]["trajectory_damage_witness.csv"]
        (src_t22 / "receipt.json").write_bytes(json_bytes(r_t22))
        out_t22 = work_t22 / "view"
        with self.assertRaisesRegex(InputError, "damage_witness"):
            publish_visualization(src_t22, out_t22)
        self.assertFalse(out_t22.exists())

    def test_existing_representative_bundles_remain_deterministic_and_free_of_new_axes(self):
        new_axes = set(GROWTH_SCALING_AXES) | set(SPATIAL_DELIVERY_AXES) | set(GROWTH_MECHANICS_AXES)
        for label in ("t21", "t30", "t35"):
            with self.subTest(bundle=label):
                loaded = load_twin_bundle(self.sources[label])
                self.assertTrue(new_axes.isdisjoint(set(loaded["axes"])))

                work = Path(tempfile.mkdtemp(dir=self.root))
                out_a = work / "view-a"
                out_b = work / "view-b"
                publish_visualization(self.sources[label], out_a)
                publish_visualization(self.sources[label], out_b)
                files_a = {path.name: path.read_bytes() for path in out_a.iterdir()}
                files_b = {path.name: path.read_bytes() for path in out_b.iterdir()}
                self.assertEqual(files_a.keys(), files_b.keys())
                for name, raw in files_a.items():
                    self.assertEqual(raw, files_b[name], name)


if __name__ == "__main__":
    unittest.main()
