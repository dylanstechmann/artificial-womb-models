import json
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.common_cause_fault import common_cause_fault
from wombmodels.sensor_failover import sensor_failover
from wombmodels.station_observability import station_observability
from wombmodels.transition_demand import transition_demand
from wombmodels.visualizations import SOURCE_KINDS, load_twin_bundle, publish_visualization

ROOT = Path(__file__).resolve().parents[1]


def _extract_embedded_data(html_text: str) -> dict:
    payload = html_text.split('<script id="trajectory-data" type="application/json">', 1)[1]
    return json.loads(payload.split("</script>", 1)[0])


class FaultAndStationVisualizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.sources = {}
        producers = {
            "t28": (sensor_failover, ROOT / "examples/sensor_failover_fixture.json"),
            "t29": (common_cause_fault, ROOT / "examples/common_cause_fault_fixture.json"),
            "t31": (transition_demand, ROOT / "examples/transition_demand_fixture.json"),
            "t32": (station_observability, ROOT / "examples/station_observability_fixture.json"),
        }
        for key, (producer, config_path) in producers.items():
            target = cls.root / f"src-{key}"
            producer(config_path, target)
            cls.sources[key] = target

    def test_source_kinds_reaches_ten_supported_twin_families(self):
        self.assertGreaterEqual(len(SOURCE_KINDS), 10)
        for kind in (
            "dimensionless_sensor_failover",
            "dimensionless_common_cause_fault",
            "dimensionless_transition_demand",
            "dimensionless_station_observability",
        ):
            self.assertIn(kind, SOURCE_KINDS)

    def test_t28_t29_t31_t32_render_offline_with_relocation_and_expected_axes(self):
        cases = [
            (
                "t28",
                "dimensionless_sensor_failover",
                6,
                ["dimensionless_time", "controller_reading", "progression"],
                {"fallback_active"},
                {"unit"},
            ),
            (
                "t29",
                "dimensionless_common_cause_fault",
                9,
                ["dimensionless_time", "controller_reading", "progression"],
                {
                    "commanded_supplement",
                    "delivered_supplement",
                    "nominal_bulk_stock",
                    "fallback_active",
                    "actuator_isolated",
                },
                {"unit"},
            ),
            (
                "t31",
                "dimensionless_transition_demand",
                12,
                ["dimensionless_time", "supplement", "progression"],
                {"supplement", "progression"},
                {"unit", "controller_reading"},
            ),
            (
                "t32",
                "dimensionless_station_observability",
                6,
                ["dimensionless_time", "wall_strain", "progression"],
                {"wall_strain", "wall_damage", "controller_reading"},
                {"unit"},
            ),
        ]
        for label, expected_kind, expected_series, expected_defaults, required_axes, forbidden_axes in cases:
            with self.subTest(bundle=label):
                work = Path(tempfile.mkdtemp(dir=self.root))
                src_copy = work / "source"
                shutil.copytree(self.sources[label], src_copy)
                out = work / "view"

                receipt = publish_visualization(src_copy, out)
                self.assertEqual(receipt["bundle_kind"], "dimensionless_twin_3d_visualization")
                self.assertEqual(receipt["metadata"]["n_variants"], expected_series)
                self.assertFalse(receipt["metadata"]["biological_measurements"])

                checked = verify_bundle(out, strict=True)
                self.assertTrue(checked["bytes_verified"], checked["errors"])
                self.assertEqual(checked["ancestry_resolved"], "resolved")

                report = json.loads((out / "visualization_report.json").read_text(encoding="utf-8"))
                self.assertEqual(report["source_bundle_kind"], expected_kind)
                self.assertEqual(len(report["variants"]), expected_series)
                self.assertTrue(required_axes.issubset(set(report["axes"])))
                self.assertTrue(forbidden_axes.isdisjoint(set(report["axes"])))

                page = (out / "index.html").read_text(encoding="utf-8")
                self.assertNotIn("https://", page)
                self.assertNotIn("http://", page.replace("http://www.w3.org/2000/svg", ""))
                self.assertNotIn("fetch(", page)
                self.assertNotIn("XMLHttpRequest", page)
                data = _extract_embedded_data(page)
                self.assertEqual(len(data["series"]), expected_series)
                self.assertEqual(
                    [data["axes"][idx] for idx in data["defaults"]],
                    expected_defaults,
                )

                if label in ("t28", "t29"):
                    flag_idx = data["axes"].index("fallback_active")
                    observed = {pt[flag_idx] for item in data["series"] for pt in item["points"]}
                    self.assertTrue(observed.issubset({0.0, 1.0}))
                    self.assertIn(0.0, observed)
                    self.assertIn(1.0, observed)

                svg = (out / "trajectory.svg").read_text(encoding="utf-8")
                root = ET.fromstring(svg)
                self.assertTrue(root.tag.endswith("svg"))
                self.assertNotIn("<script", svg)
                for idx, axis in enumerate(expected_defaults):
                    self.assertIn(f"{'XYZ'[idx]}: {axis}", svg)

                moved = work / "relocated"
                shutil.copytree(out, moved)
                shutil.rmtree(src_copy)
                self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    def test_cli_publishes_t29_and_t32_views(self):
        for label in ("t29", "t32"):
            with self.subTest(bundle=label):
                out = Path(tempfile.mkdtemp(dir=self.root)) / "cli-view"
                self.assertEqual(
                    main(["visualize-twin", "--bundle", str(self.sources[label]), "--out", str(out)]),
                    0,
                )
                self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])

    def test_invalid_mode_count_tamper_and_bad_flags_rejected_without_publication(self):
        # 1. Boolean n_modes in T29 receipt
        work1 = Path(tempfile.mkdtemp(dir=self.root))
        bad_modes = work1 / "bad-modes"
        shutil.copytree(self.sources["t29"], bad_modes)
        receipt = json.loads((bad_modes / "receipt.json").read_text(encoding="utf-8"))
        receipt["metadata"]["n_modes"] = True
        (bad_modes / "receipt.json").write_bytes(json_bytes(receipt))
        out1 = work1 / "view"
        with self.assertRaisesRegex(InputError, "mode count"):
            publish_visualization(bad_modes, out1)
        self.assertFalse(out1.exists())

        # 2. Tampered unit_b_local CSV in T32 fails strict verification before publication
        work2 = Path(tempfile.mkdtemp(dir=self.root))
        tampered_t32 = work2 / "tampered-t32"
        shutil.copytree(self.sources["t32"], tampered_t32)
        local_csv = sorted(tampered_t32.glob("unit_b_local_*.csv"))[0]
        local_csv.write_bytes(local_csv.read_bytes() + b"\n")
        out2 = work2 / "view"
        with self.assertRaisesRegex(InputError, "strict verification"):
            publish_visualization(tampered_t32, out2)
        self.assertFalse(out2.exists())

        # 3. Hash-valid malformed boolean flag in T28 is rejected without publication
        work3 = Path(tempfile.mkdtemp(dir=self.root))
        bad_flag = work3 / "bad-flag"
        shutil.copytree(self.sources["t28"], bad_flag)
        traj = sorted(bad_flag.glob("trajectory_*.csv"))[0]
        mutated = traj.read_text(encoding="utf-8").replace(",False\n", ",maybe\n", 1).encode("utf-8")
        traj.write_bytes(mutated)
        receipt3 = json.loads((bad_flag / "receipt.json").read_text(encoding="utf-8"))
        receipt3["outputs"][traj.name] = {"sha256": sha256(mutated), "size_bytes": len(mutated)}
        (bad_flag / "receipt.json").write_bytes(json_bytes(receipt3))
        out3 = work3 / "view"
        with self.assertRaisesRegex(InputError, "boolean flag"):
            publish_visualization(bad_flag, out3)
        self.assertFalse(out3.exists())

        # 4. Hash-valid invalid unit label in T32 is rejected without publication
        work4 = Path(tempfile.mkdtemp(dir=self.root))
        bad_unit = work4 / "bad-unit"
        shutil.copytree(self.sources["t32"], bad_unit)
        local4 = sorted(bad_unit.glob("unit_b_local_*.csv"))[0]
        mutated4 = local4.read_text(encoding="utf-8").replace(",B,", ",Z,", 1).encode("utf-8")
        local4.write_bytes(mutated4)
        receipt4 = json.loads((bad_unit / "receipt.json").read_text(encoding="utf-8"))
        receipt4["outputs"][local4.name] = {"sha256": sha256(mutated4), "size_bytes": len(mutated4)}
        (bad_unit / "receipt.json").write_bytes(json_bytes(receipt4))
        out4 = work4 / "view"
        with self.assertRaisesRegex(InputError, "unit label"):
            publish_visualization(bad_unit, out4)
        self.assertFalse(out4.exists())

        # 5. Direct loader sanity check on T31
        loaded = load_twin_bundle(self.sources["t31"])
        self.assertEqual(len(loaded["series"]), 12)
        self.assertNotIn("unit", loaded["axes"])


if __name__ == "__main__":
    unittest.main()
