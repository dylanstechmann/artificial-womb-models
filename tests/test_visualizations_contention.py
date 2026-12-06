import json
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.multi_unit_contention import _run_experiment as run_multi_unit_contention
from wombmodels.visualizations import (
    COLORS,
    EXTENDED_COLORS,
    SOURCE_KINDS,
    load_twin_bundle,
    publish_visualization,
)
from wombmodels.whole_path_twin import whole_path_twin

ROOT = Path(__file__).resolve().parents[1]


def _extract_embedded_data(html_text: str) -> dict:
    payload = html_text.split('<script id="trajectory-data" type="application/json">', 1)[1]
    return json.loads(payload.split("</script>", 1)[0])


class MultiUnitContentionVisualizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.t30_source = cls.root / "src-t30"
        run_multi_unit_contention(ROOT / "examples/multi_unit_contention_fixture.json", cls.t30_source)
        cls.t21_source = cls.root / "src-t21"
        whole_path_twin(ROOT / "examples/whole_path_twin_fixture.json", cls.t21_source)

    def test_source_kinds_covers_all_eleven_d12_trajectory_twin_families(self):
        self.assertGreaterEqual(len(SOURCE_KINDS), 11)
        self.assertIn("dimensionless_multi_unit_contention", SOURCE_KINDS)
        self.assertEqual(EXTENDED_COLORS[: len(COLORS)], COLORS)
        self.assertEqual(len(set(EXTENDED_COLORS)), 24)

    def test_t30_renders_all_24_traces_offline_with_relocation_and_contention_axes(self):
        work = Path(tempfile.mkdtemp(dir=self.root))
        src_copy = work / "source"
        shutil.copytree(self.t30_source, src_copy)
        out = work / "view"

        receipt = publish_visualization(src_copy, out)
        self.assertEqual(receipt["bundle_kind"], "dimensionless_twin_3d_visualization")
        self.assertEqual(receipt["metadata"]["n_variants"], 24)
        self.assertFalse(receipt["metadata"]["biological_measurements"])

        checked = verify_bundle(out, strict=True)
        self.assertTrue(checked["bytes_verified"], checked["errors"])
        self.assertEqual(checked["ancestry_resolved"], "resolved")

        report = json.loads((out / "visualization_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["source_bundle_kind"], "dimensionless_multi_unit_contention")
        self.assertEqual(len(report["variants"]), 24)
        self.assertIn("local_stock", report["axes"])
        self.assertIn("shared_reservoir", report["axes"])
        self.assertNotIn("unit", report["axes"])
        self.assertNotIn("bulk_stock", report["axes"])

        page = (out / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("https://", page)
        self.assertNotIn("http://", page.replace("http://www.w3.org/2000/svg", ""))
        self.assertNotIn("fetch(", page)
        self.assertNotIn("XMLHttpRequest", page)
        data = _extract_embedded_data(page)
        self.assertEqual(len(data["series"]), 24)
        self.assertEqual(len(data["colors"]), 24)
        self.assertEqual(
            [data["axes"][idx] for idx in data["defaults"]],
            ["dimensionless_time", "shared_reservoir", "progression"],
        )

        svg = (out / "trajectory.svg").read_text(encoding="utf-8")
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertNotIn("<script", svg)
        self.assertIn("X: dimensionless_time", svg)
        self.assertIn("Y: shared_reservoir", svg)
        self.assertIn("Z: progression", svg)

        moved = work / "relocated"
        shutil.copytree(out, moved)
        shutil.rmtree(src_copy)
        self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    def test_existing_small_bundles_retain_12_color_palette_and_cli_works_for_t30(self):
        work = Path(tempfile.mkdtemp(dir=self.root))
        t21_out = work / "t21-view"
        publish_visualization(self.t21_source, t21_out)
        t21_data = _extract_embedded_data((t21_out / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(t21_data["colors"], list(COLORS))

        cli_out = work / "t30-cli-view"
        self.assertEqual(
            main(["visualize-twin", "--bundle", str(self.t30_source), "--out", str(cli_out)]),
            0,
        )
        self.assertTrue(verify_bundle(cli_out, strict=True)["bytes_verified"])

    def test_t30_tamper_bad_mode_and_bad_unit_rejected_without_publication(self):
        # 1. Boolean n_modes rejected
        work1 = Path(tempfile.mkdtemp(dir=self.root))
        bad_modes = work1 / "bad-modes"
        shutil.copytree(self.t30_source, bad_modes)
        receipt = json.loads((bad_modes / "receipt.json").read_text(encoding="utf-8"))
        receipt["metadata"]["n_modes"] = True
        (bad_modes / "receipt.json").write_bytes(json_bytes(receipt))
        out1 = work1 / "view"
        with self.assertRaisesRegex(InputError, "mode count"):
            publish_visualization(bad_modes, out1)
        self.assertFalse(out1.exists())

        # 2. Tampered trajectory rejected before publication
        work2 = Path(tempfile.mkdtemp(dir=self.root))
        tampered = work2 / "tampered"
        shutil.copytree(self.t30_source, tampered)
        traj = sorted(tampered.glob("trajectory_*.csv"))[0]
        traj.write_bytes(traj.read_bytes() + b"\n")
        out2 = work2 / "view"
        with self.assertRaisesRegex(InputError, "strict verification"):
            publish_visualization(tampered, out2)
        self.assertFalse(out2.exists())

        # 3. Hash-valid invalid unit label rejected
        work3 = Path(tempfile.mkdtemp(dir=self.root))
        bad_unit = work3 / "bad-unit"
        shutil.copytree(self.t30_source, bad_unit)
        traj3 = sorted(bad_unit.glob("trajectory_*.csv"))[0]
        mutated3 = traj3.read_text(encoding="utf-8").replace(",A,", ",Z,", 1).encode("utf-8")
        traj3.write_bytes(mutated3)
        receipt3 = json.loads((bad_unit / "receipt.json").read_text(encoding="utf-8"))
        receipt3["outputs"][traj3.name] = {"sha256": sha256(mutated3), "size_bytes": len(mutated3)}
        (bad_unit / "receipt.json").write_bytes(json_bytes(receipt3))
        out3 = work3 / "view"
        with self.assertRaisesRegex(InputError, "unit label"):
            publish_visualization(bad_unit, out3)
        self.assertFalse(out3.exists())

        loaded = load_twin_bundle(self.t30_source)
        self.assertEqual(len(loaded["series"]), 24)


if __name__ == "__main__":
    unittest.main()
