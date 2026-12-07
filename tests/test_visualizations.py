import json
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.cue_divergence import cue_divergence
from wombmodels.mechanical_cue import mechanical_cue
from wombmodels.mechanical_twin import mechanical_twin
from wombmodels.reciprocal_twin import reciprocal_twin
from wombmodels.shunt_redistribution import shunt_redistribution
from wombmodels.visualizations import (
    _extent, _normalize, _project, load_twin_bundle, publish_visualization, render_html, render_svg)
from wombmodels.whole_path_twin import whole_path_twin

ROOT = Path(__file__).resolve().parents[1]


class VisualizationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        whole_path_twin(ROOT / "examples/whole_path_twin_fixture.json", self.source)

    def test_projection_is_finite_and_changes_with_view(self):
        source = load_twin_bundle(self.source)
        extents = [_extent(source["series"], axis)
                   for axis in ("dimensionless_time", "bulk_stock", "progression")]
        point = [0.5, 0.5, 0.5]
        first = _project(point, extents)
        rotated = _project(point, extents, yaw=0.4)
        self.assertTrue(all(value > 0 for value in first))
        self.assertNotEqual(first, rotated)
        self.assertNotEqual(first, _project(point, extents, pitch=-0.4))

    def test_html_is_offline_and_embeds_all_variants_and_axes(self):
        source = load_twin_bundle(self.source)
        page = render_html(source)
        self.assertIn('type="application/json"', page)
        self.assertIn("Drag to rotate", page)
        self.assertIn("Scroll to zoom", page)
        self.assertIn("Download SVG", page)
        for item in source["series"]:
            self.assertIn(item["name"], page)
        payload = page.split('<script id="trajectory-data" type="application/json">', 1)[1]
        data = json.loads(payload.split('</script>', 1)[0])
        self.assertEqual([data["axes"][index] for index in data["defaults"]],
                         ["dimensionless_time", "bulk_stock", "progression"])
        for index, axis in enumerate(source["axes"]):
            self.assertIn(axis, page)
            self.assertIn(f'<option value="{index}">{axis.replace("_", " ")}</option>', page)
        self.assertNotIn("https://", page)
        self.assertNotIn("http://", page.replace("http://www.w3.org/2000/svg", ""))
        self.assertNotIn("fetch(", page)
        self.assertNotIn("XMLHttpRequest", page)
        self.assertNotIn("src=\"http", page)

    def test_static_svg_is_wellformed_and_deterministic(self):
        source = load_twin_bundle(self.source)
        svg = render_svg(source["series"])
        self.assertEqual(svg, render_svg(source["series"]))
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertIn("Dimensionless twin trajectories", svg)
        self.assertNotIn("<script", svg)

    def test_static_frame_matches_the_trajectory_extents_in_screen_space(self):
        axes = ("dimensionless_time", "bulk_stock", "progression")
        series = [{"name": "fixture", "rows": [
            dict(zip(axes, point)) for point in ((0, -40, 0.05), (40, -20, 0.051))]}]
        root = ET.fromstring(render_svg(series, axes))
        elements = "{http://www.w3.org/2000/svg}"
        edges = root.findall(f"{elements}line")
        self.assertEqual(len(edges), 12)
        frame_vertices = {
            (edge.get(f"x{index}"), edge.get(f"y{index}"))
            for edge in edges for index in (1, 2)
        }
        self.assertEqual(len(frame_vertices), 8)
        for x, y in frame_vertices:
            self.assertTrue(0 <= float(x) <= 1000 and 0 <= float(y) <= 650)
        path = root.find(f"{elements}path").get("d").split()
        self.assertIn(tuple(path[1:3]), frame_vertices)
        self.assertIn(tuple(path[4:6]), frame_vertices)

    def test_extreme_finite_and_constant_axes_stay_normalized(self):
        largest = sys.float_info.max
        for value, low, high, expected in (
            (-largest, -largest, largest, -1),
            (0, -largest, largest, 0),
            (largest, -largest, largest, 1),
            (largest, largest, largest, 0),
            (5e-324, 0, 1e-323, 0),
        ):
            with self.subTest(value=value, low=low, high=high):
                self.assertEqual(_normalize(value, low, high), expected)

    def test_interactive_redraw_clears_stale_point_readout(self):
        page = render_html(load_twin_bundle(self.source))
        self.assertIn("hoverMarker=null;\n readout.textContent='';", page)
        self.assertIn("function draw(){\n clearHover();", page)
        self.assertIn("dot.addEventListener('pointerleave',clearHover);", page)

    def test_mechanical_bundle_uses_available_default_axes_in_both_views(self):
        source = self.root / "mechanical"
        mechanical_twin(ROOT / "examples/mechanical_twin_fixture.json", source)
        output = self.root / "mechanical-view"
        publish_visualization(source, output)
        page = (output / "index.html").read_text(encoding="utf-8")
        payload = page.split('<script id="trajectory-data" type="application/json">', 1)[1]
        data = json.loads(payload.split('</script>', 1)[0])
        defaults = [data["axes"][index] for index in data["defaults"]]
        self.assertEqual(len(defaults), 3)
        svg = (output / "trajectory.svg").read_text(encoding="utf-8")
        for index, axis in enumerate(defaults):
            self.assertIn(f"{'XYZ'[index]}: {axis}", svg)
        self.assertTrue(verify_bundle(output, strict=True)["bytes_verified"])

    def test_publication_verifies_and_relocates_with_parent_receipt(self):
        output = self.root / "view"
        receipt = publish_visualization(self.source, output)
        self.assertEqual(receipt["bundle_kind"], "dimensionless_twin_3d_visualization")
        self.assertEqual(receipt["metadata"]["n_variants"], 3)
        self.assertFalse(receipt["metadata"]["biological_measurements"])
        self.assertEqual({path.name for path in output.iterdir()}, {
            "index.html", "trajectory.svg", "source_receipt.json",
            "visualization_report.json", "reproduction_plan.json", "receipt.json"})
        checked = verify_bundle(output, strict=True)
        self.assertTrue(checked["bytes_verified"], checked["errors"])
        self.assertEqual(checked["ancestry_resolved"], "resolved")
        moved = self.root / "relocated"
        shutil.copytree(output, moved)
        shutil.rmtree(self.source)
        self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    def test_reciprocal_bundle_exposes_mechanical_axes(self):
        source = self.root / "reciprocal"
        reciprocal_twin(ROOT / "examples/reciprocal_twin_fixture.json", source)
        loaded = load_twin_bundle(source)
        self.assertIn("wall_strain", loaded["axes"])
        self.assertIn("wall_damage", loaded["axes"])
        output = self.root / "reciprocal-view"
        publish_visualization(source, output)
        self.assertTrue(verify_bundle(output, strict=True)["bytes_verified"])

    def test_changed_source_or_wrong_kind_is_rejected_before_publication(self):
        trajectory = self.source / "trajectory_staged.csv"
        trajectory.write_bytes(trajectory.read_bytes() + b"\n")
        output = self.root / "view"
        with self.assertRaisesRegex(InputError, "strict verification"):
            publish_visualization(self.source, output)
        self.assertFalse(output.exists())
        from wombmodels.numerical_verification import verify_transport_accuracy
        other = self.root / "transport-verification"
        verify_transport_accuracy(ROOT / "examples/transport_fixture.json", other)
        with self.assertRaisesRegex(InputError, "requires a whole-path"):
            publish_visualization(other, self.root / "other")

    def test_cli_publishes_and_rejects_an_existing_destination(self):
        output = self.root / "cli-view"
        self.assertEqual(main(["visualize-twin", "--bundle", str(self.source),
                               "--out", str(output)]), 0)
        self.assertTrue((output / "index.html").is_file())
        with self.assertRaises(SystemExit) as raised:
            main(["visualize-twin", "--bundle", str(self.source), "--out", str(output)])
        self.assertEqual(raised.exception.code, 2)

    def test_multi_world_t33_t34_t35_bundles_render_offline_with_distinct_axes(self):
        cases = [
            (
                "cue",
                cue_divergence,
                ROOT / "examples/cue_divergence_fixture.json",
                9,
                ["dimensionless_time", "cue_level", "lineage_maturation"],
            ),
            (
                "mech_cue",
                mechanical_cue,
                ROOT / "examples/mechanical_cue_fixture.json",
                12,
                ["dimensionless_time", "signed_strain_anisotropy", "signed_axis_polarity"],
            ),
            (
                "shunt",
                shunt_redistribution,
                ROOT / "examples/shunt_redistribution_fixture.json",
                9,
                ["primary_maturation", "visceral_maturation", "edema_fraction"],
            ),
        ]
        for label, producer, config_path, expected_series, expected_defaults in cases:
            with self.subTest(bundle=label):
                src = self.root / f"src-{label}"
                out = self.root / f"view-{label}"
                producer(config_path, src)
                receipt = publish_visualization(src, out)
                self.assertEqual(receipt["metadata"]["n_variants"], expected_series)
                checked = verify_bundle(out, strict=True)
                self.assertTrue(checked["bytes_verified"], checked["errors"])
                self.assertEqual(checked["ancestry_resolved"], "resolved")
                page = (out / "index.html").read_text(encoding="utf-8")
                self.assertNotIn("https://", page)
                self.assertNotIn("http://", page.replace("http://www.w3.org/2000/svg", ""))
                payload = page.split('<script id="trajectory-data" type="application/json">', 1)[1]
                data = json.loads(payload.split("</script>", 1)[0])
                self.assertEqual(len(data["series"]), expected_series)
                self.assertEqual(
                    [data["axes"][idx] for idx in data["defaults"]],
                    expected_defaults,
                )
                svg = (out / "trajectory.svg").read_text(encoding="utf-8")
                root = ET.fromstring(svg)
                self.assertTrue(root.tag.endswith("svg"))
                for idx, axis in enumerate(expected_defaults):
                    self.assertIn(f"{'XYZ'[idx]}: {axis}", svg)

    def test_multi_world_bundle_rejects_invalid_world_count_without_publishing(self):
        src = self.root / "bad-worlds"
        shunt_redistribution(ROOT / "examples/shunt_redistribution_fixture.json", src)
        receipt = json.loads((src / "receipt.json").read_text(encoding="utf-8"))
        receipt["metadata"]["n_worlds"] = True
        (src / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        out = self.root / "bad-worlds-view"
        with self.assertRaisesRegex(InputError, "world count"):
            publish_visualization(src, out)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
