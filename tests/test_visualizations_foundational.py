import contextlib
import csv
import io
import json
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import DIMENSIONLESS_BUNDLE_KINDS, verify_bundle
from wombmodels.cli import main
from wombmodels.developmental_models import simulate_mechanics, simulate_transport
from wombmodels.exchange import simulate
from wombmodels.growth_mechanics import growth_mechanics
from wombmodels.growth_scaling import growth_scaling
from wombmodels.mechanical_twin import mechanical_twin
from wombmodels.multi_unit_contention import _run_experiment as run_multi_unit_contention
from wombmodels.shunt_redistribution import shunt_redistribution
from wombmodels.spatial_delivery import spatial_delivery
from wombmodels.visualizations import (
    ALL_KNOWN_AXES,
    COMMON_AXES,
    CONTENTION_AXES,
    CUE_AXES,
    EXCHANGE_AXES,
    FAULT_AXES,
    FOUNDATIONAL_TRAJECTORY_KINDS,
    GROWTH_MECHANICS_AXES,
    GROWTH_SCALING_AXES,
    MECHANICAL_AXES,
    MECHANICAL_CUE_AXES,
    MECHANICS_THEORY_AXES,
    SHUNT_AXES,
    SOURCE_KINDS,
    SPATIAL_DELIVERY_AXES,
    TRANSPORT_THEORY_AXES,
    _default_axes,
    load_twin_bundle,
    publish_visualization,
    render_html,
    render_svg,
)
from wombmodels.whole_path_twin import whole_path_twin

ROOT = Path(__file__).resolve().parents[1]


def _extract_embedded_data(html_text: str) -> dict:
    payload = html_text.split('<script id="trajectory-data" type="application/json">', 1)[1]
    return json.loads(payload.split("</script>", 1)[0])


def _mutate_csv_and_rehash(bundle_dir: Path, filename: str, transform) -> None:
    csv_path = bundle_dir / filename
    mutated = transform(csv_path.read_text(encoding="utf-8")).encode("utf-8")
    csv_path.write_bytes(mutated)
    receipt = json.loads((bundle_dir / "receipt.json").read_text(encoding="utf-8"))
    receipt["outputs"][filename] = {
        "sha256": sha256(mutated),
        "size_bytes": len(mutated),
    }
    (bundle_dir / "receipt.json").write_bytes(json_bytes(receipt))


class FoundationalVisualizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.foundational_sources = {}
        for key, producer, config_path in (
            ("exchange", simulate, ROOT / "examples/exchange_fixture.json"),
            ("transport", simulate_transport, ROOT / "examples/transport_fixture.json"),
            ("mechanics", simulate_mechanics, ROOT / "examples/mechanics_fixture.json"),
        ):
            target = cls.root / f"src-{key}"
            producer(config_path, target)
            cls.foundational_sources[key] = target

        cls.d12_sources = {}
        for key, producer, config_path in (
            ("t19", growth_scaling, ROOT / "examples/growth_scaling_fixture.json"),
            ("t20", spatial_delivery, ROOT / "examples/spatial_delivery_fixture.json"),
            ("t21", whole_path_twin, ROOT / "examples/whole_path_twin_fixture.json"),
            ("t22", growth_mechanics, ROOT / "examples/growth_mechanics_fixture.json"),
            ("t23", mechanical_twin, ROOT / "examples/mechanical_twin_fixture.json"),
            ("t30", run_multi_unit_contention, ROOT / "examples/multi_unit_contention_fixture.json"),
            ("t35", shunt_redistribution, ROOT / "examples/shunt_redistribution_fixture.json"),
        ):
            target = cls.root / f"d12-{key}"
            producer(config_path, target)
            cls.d12_sources[key] = target

    def _assert_offline_and_path_clean(
        self,
        out_dir: Path,
        *,
        expected_kind: str,
        expected_variants: list[str],
        expected_defaults: list[str],
        expected_axes: list[str],
    ) -> dict:
        report = json.loads((out_dir / "visualization_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["source_bundle_kind"], expected_kind)
        self.assertEqual(report["variants"], expected_variants)
        self.assertEqual(report["axes"], expected_axes)
        self.assertFalse(report["external_resources"])
        self.assertFalse(report["biological_measurements"])

        page = (out_dir / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("https://", page)
        self.assertNotIn("http://", page.replace("http://www.w3.org/2000/svg", ""))
        self.assertNotIn("fetch(", page)
        self.assertNotIn("XMLHttpRequest", page)
        self.assertNotIn('src="http', page)
        data = _extract_embedded_data(page)
        self.assertEqual([item["name"] for item in data["series"]], expected_variants)
        self.assertEqual(data["axes"], expected_axes)
        self.assertEqual([data["axes"][idx] for idx in data["defaults"]], expected_defaults)

        svg = (out_dir / "trajectory.svg").read_text(encoding="utf-8")
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertNotIn("<script", svg)
        for idx, axis in enumerate(expected_defaults):
            self.assertIn(f"{'XYZ'[idx]}: {axis}", svg)

        for path in out_dir.iterdir():
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(str(self.root), text, path.name)
            self.assertNotIn(str(ROOT), text, path.name)

        return data

    def test_source_kinds_and_axes_registry_invariants(self):
        self.assertEqual(len(SOURCE_KINDS), 17)
        self.assertEqual(
            FOUNDATIONAL_TRAJECTORY_KINDS,
            {
                "synthetic_exchange_software_fixture",
                "dimensionless_transport_theory",
                "dimensionless_mechanics_theory",
            },
        )
        self.assertTrue(FOUNDATIONAL_TRAJECTORY_KINDS <= SOURCE_KINDS <= DIMENSIONLESS_BUNDLE_KINDS)

        d12_axes = (
            COMMON_AXES
            + MECHANICAL_AXES
            + FAULT_AXES
            + CONTENTION_AXES
            + CUE_AXES
            + MECHANICAL_CUE_AXES
            + SHUNT_AXES
            + GROWTH_SCALING_AXES
            + SPATIAL_DELIVERY_AXES
            + GROWTH_MECHANICS_AXES
        )
        self.assertEqual(len(d12_axes), 71)
        self.assertEqual(ALL_KNOWN_AXES[:71], d12_axes)
        self.assertEqual(
            ALL_KNOWN_AXES[71:],
            EXCHANGE_AXES + TRANSPORT_THEORY_AXES + MECHANICS_THEORY_AXES,
        )
        self.assertEqual(len(ALL_KNOWN_AXES), 95)
        self.assertEqual(len(set(ALL_KNOWN_AXES)), 95)

    def test_foundational_bundles_render_offline_verify_and_relocate(self):
        cases = [
            (
                "exchange",
                "synthetic_exchange_software_fixture",
                ["exchange_fixture"],
                ["dimensionless_time", "substrate", "waste"],
                ["dimensionless_time", *EXCHANGE_AXES],
            ),
            (
                "transport",
                "dimensionless_transport_theory",
                ["two_compartment"],
                ["dimensionless_time", "interface_state", "core_state"],
                ["dimensionless_time", *TRANSPORT_THEORY_AXES],
            ),
            (
                "mechanics",
                "dimensionless_mechanics_theory",
                ["kelvin_voigt_wall"],
                ["dimensionless_time", "applied_stress", "strain"],
                ["dimensionless_time", "strain", *MECHANICS_THEORY_AXES],
            ),
        ]
        for label, expected_kind, expected_variants, expected_defaults, expected_axes in cases:
            with self.subTest(bundle=label):
                work = Path(tempfile.mkdtemp(dir=self.root))
                src_copy = work / "source"
                shutil.copytree(self.foundational_sources[label], src_copy)
                out = work / "view"

                receipt = publish_visualization(src_copy, out)
                self.assertEqual(receipt["bundle_kind"], "dimensionless_twin_3d_visualization")
                self.assertEqual(receipt["metadata"]["n_variants"], 1)
                self.assertFalse(receipt["metadata"]["biological_measurements"])

                checked = verify_bundle(out, strict=True)
                self.assertTrue(checked["bytes_verified"], checked["errors"])
                self.assertEqual(checked["ancestry_resolved"], "resolved")

                data = self._assert_offline_and_path_clean(
                    out,
                    expected_kind=expected_kind,
                    expected_variants=expected_variants,
                    expected_defaults=expected_defaults,
                    expected_axes=expected_axes,
                )

                if label == "exchange":
                    with (src_copy / "trajectory.csv").open("r", encoding="utf-8", newline="") as stream:
                        csv_rows = list(csv.DictReader(stream))
                    self.assertTrue(
                        any(
                            row["sensor_sampled"] == "True"
                            and row["sensor_reading"] == ""
                            and row["oracle_sensor_residual"] == ""
                            for row in csv_rows
                        )
                    )
                    for flag_col in ("sensor_sampled", "synthetic_sensor_fault"):
                        idx = data["axes"].index(flag_col)
                        values = {pt[idx] for pt in data["series"][0]["points"]}
                        self.assertTrue(values.issubset({0.0, 1.0}))
                    for skipped in (
                        "power_source",
                        "sensor_reading",
                        "oracle_sensor_residual",
                        "software_alarm",
                    ):
                        self.assertNotIn(skipped, data["axes"])

                moved = work / "relocated"
                shutil.copytree(out, moved)
                shutil.rmtree(src_copy)
                relocated = verify_bundle(moved, strict=True)
                self.assertTrue(relocated["bytes_verified"], relocated["errors"])
                self.assertEqual(relocated["ancestry_resolved"], "resolved")

    def test_exchange_offgrid_empty_software_alarm_rows_render_cleanly(self):
        work = Path(tempfile.mkdtemp(dir=self.root))
        cfg = json.loads((ROOT / "examples/exchange_fixture.json").read_text(encoding="utf-8"))
        cfg["wall_outages"] = [{"start": 1.1, "end": 2.3}]
        cfg["monitor_faults"] = [{"start": 4.1, "end": 4.9, "kind": "dropout", "magnitude": 0}]
        cfg_path = work / "offgrid_exchange.json"
        cfg_path.write_bytes(json_bytes(cfg))

        src = work / "src"
        simulate(cfg_path, src)
        with (src / "trajectory.csv").open("r", encoding="utf-8", newline="") as stream:
            csv_rows = list(csv.DictReader(stream))
        self.assertTrue(
            any(
                row["sensor_sampled"] == "False"
                and row["sensor_reading"] == ""
                and row["oracle_sensor_residual"] == ""
                and row["software_alarm"] == ""
                for row in csv_rows
            )
        )

        out = work / "view"
        publish_visualization(src, out)
        self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])
        self._assert_offline_and_path_clean(
            out,
            expected_kind="synthetic_exchange_software_fixture",
            expected_variants=["exchange_fixture"],
            expected_defaults=["dimensionless_time", "substrate", "waste"],
            expected_axes=["dimensionless_time", *EXCHANGE_AXES],
        )

    def test_cli_round_trip_for_foundational_bundles(self):
        cases = [
            ("simulate", ROOT / "examples/exchange_fixture.json"),
            ("transport-model", ROOT / "examples/transport_fixture.json"),
            ("mechanics-model", ROOT / "examples/mechanics_fixture.json"),
        ]
        for subcommand, cfg_path in cases:
            with self.subTest(command=subcommand):
                work = Path(tempfile.mkdtemp(dir=self.root))
                src = work / "src"
                out = work / "cli-view"
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    self.assertEqual(
                        main([subcommand, "--config", str(cfg_path), "--out", str(src)]),
                        0,
                    )
                    self.assertEqual(
                        main(["visualize-twin", "--bundle", str(src), "--out", str(out)]),
                        0,
                    )
                    self.assertEqual(
                        main(["verify-bundle", "--bundle", str(out), "--strict"]),
                        0,
                    )
                self.assertTrue((out / "index.html").is_file())
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as raised:
                        main(["visualize-twin", "--bundle", str(src), "--out", str(out)])
                self.assertEqual(raised.exception.code, 2)

    def test_negative_fail_closed_validation_rejects_without_publishing(self):
        # 1. Invalid power_source ("diesel"), hash-valid
        work1 = Path(tempfile.mkdtemp(dir=self.root))
        src1 = work1 / "src"
        shutil.copytree(self.foundational_sources["exchange"], src1)
        _mutate_csv_and_rehash(
            src1,
            "trajectory.csv",
            lambda text: text.replace(",wall,", ",diesel,", 1),
        )
        out1 = work1 / "view"
        with self.assertRaisesRegex(InputError, "power_source"):
            publish_visualization(src1, out1)
        self.assertFalse(out1.exists())

        # 2. Invalid software_alarm ("maybe"), hash-valid
        work2 = Path(tempfile.mkdtemp(dir=self.root))
        src2 = work2 / "src"
        shutil.copytree(self.foundational_sources["exchange"], src2)
        _mutate_csv_and_rehash(
            src2,
            "trajectory.csv",
            lambda text: text.replace(",False\n", ",maybe\n", 1),
        )
        out2 = work2 / "view"
        with self.assertRaisesRegex(InputError, "software_alarm"):
            publish_visualization(src2, out2)
        self.assertFalse(out2.exists())

        # 3. Non-finite sensor_reading ("nan"), hash-valid
        work3 = Path(tempfile.mkdtemp(dir=self.root))
        src3 = work3 / "src"
        shutil.copytree(self.foundational_sources["exchange"], src3)

        def _inject_nan_reading(text: str) -> str:
            lines = text.splitlines()
            header = lines[0].split(",")
            idx = header.index("sensor_reading")
            fields = lines[1].split(",")
            self.assertNotEqual(fields[idx], "")
            fields[idx] = "nan"
            lines[1] = ",".join(fields)
            return "\n".join(lines) + "\n"

        _mutate_csv_and_rehash(src3, "trajectory.csv", _inject_nan_reading)
        out3 = work3 / "view"
        with self.assertRaisesRegex(InputError, "finite"):
            publish_visualization(src3, out3)
        self.assertFalse(out3.exists())

        # 4. Missing trajectory CSV from receipt.json["outputs"] (hash-valid)
        for label, filename in (
            ("exchange", "trajectory.csv"),
            ("transport", "transport_trajectory.csv"),
            ("mechanics", "mechanics_trajectory.csv"),
        ):
            with self.subTest(missing_output=label):
                work4 = Path(tempfile.mkdtemp(dir=self.root))
                src4 = work4 / "src"
                shutil.copytree(self.foundational_sources[label], src4)
                (src4 / filename).unlink()
                receipt4 = json.loads((src4 / "receipt.json").read_text(encoding="utf-8"))
                del receipt4["outputs"][filename]
                (src4 / "receipt.json").write_bytes(json_bytes(receipt4))
                out4 = work4 / "view"
                with self.assertRaisesRegex(InputError, filename):
                    publish_visualization(src4, out4)
                self.assertFalse(out4.exists())

        # 5. Missing required column from trajectory.csv header (hash-valid)
        work5 = Path(tempfile.mkdtemp(dir=self.root))
        src5 = work5 / "src"
        shutil.copytree(self.foundational_sources["exchange"], src5)

        def _drop_column(text: str) -> str:
            lines = text.splitlines()
            header = lines[0].split(",")
            drop_idx = header.index("software_alarm")
            return (
                "\n".join(
                    ",".join(col for i, col in enumerate(row.split(",")) if i != drop_idx)
                    for row in lines
                )
                + "\n"
            )

        _mutate_csv_and_rehash(src5, "trajectory.csv", _drop_column)
        out5 = work5 / "view"
        with self.assertRaisesRegex(InputError, "18 expected fields"):
            publish_visualization(src5, out5)
        self.assertFalse(out5.exists())

        # 6. Tampered receipt hash (and tampered CSV bytes) rejected before publication
        work6 = Path(tempfile.mkdtemp(dir=self.root))
        src6 = work6 / "src"
        shutil.copytree(self.foundational_sources["exchange"], src6)
        receipt6 = json.loads((src6 / "receipt.json").read_text(encoding="utf-8"))
        receipt6["outputs"]["trajectory.csv"]["sha256"] = "0" * 64
        (src6 / "receipt.json").write_bytes(json_bytes(receipt6))
        out6 = work6 / "view"
        with self.assertRaisesRegex(InputError, "strict verification"):
            publish_visualization(src6, out6)
        self.assertFalse(out6.exists())

    def test_existing_d12_visualizations_remain_byte_identical_and_axis_isolated(self):
        new_axes = set(EXCHANGE_AXES) | set(TRANSPORT_THEORY_AXES) | set(MECHANICS_THEORY_AXES)
        legacy_axes = set(ALL_KNOWN_AXES[:71])
        self.assertTrue(new_axes.isdisjoint(legacy_axes))

        for label in ("t19", "t20", "t21", "t22", "t23", "t30", "t35"):
            with self.subTest(bundle=label):
                loaded = load_twin_bundle(self.d12_sources[label])
                self.assertTrue(new_axes.isdisjoint(set(loaded["axes"])))
                self.assertTrue(set(loaded["axes"]).issubset(legacy_axes))

                work = Path(tempfile.mkdtemp(dir=self.root))
                out_a = work / "view-a"
                out_b = work / "view-b"
                publish_visualization(self.d12_sources[label], out_a)
                publish_visualization(self.d12_sources[label], out_b)

                files_a = {path.name: path.read_bytes() for path in out_a.iterdir()}
                files_b = {path.name: path.read_bytes() for path in out_b.iterdir()}
                self.assertEqual(files_a.keys(), files_b.keys())
                for name, raw in files_a.items():
                    self.assertEqual(raw, files_b[name], name)

                expected_svg = render_svg(
                    loaded["series"],
                    _default_axes(loaded["axes"], loaded["kind"]),
                ).encode("utf-8")
                expected_html = render_html(loaded).encode("utf-8")
                self.assertEqual(files_a["trajectory.svg"], expected_svg)
                self.assertEqual(files_a["index.html"], expected_html)
                self.assertTrue(verify_bundle(out_a, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
