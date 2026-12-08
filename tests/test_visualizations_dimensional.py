"""Tests for unit-labeled dimensional visualize-twin (T36, T37, T38 & T39) and dimensionless byte-identity."""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import (
    DIMENSIONAL_BUNDLE_KINDS,
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main
from wombmodels.ovine_handoff_compatibility import ovine_handoff_compatibility
from wombmodels.ovine_observability import ovine_observability
from wombmodels.ovine_partial_support import ovine_partial_support
from wombmodels.ovine_support_extensions import ovine_support_extensions
from wombmodels.shunt_redistribution import shunt_redistribution
from wombmodels.visualizations import (
    ALL_KNOWN_AXES,
    DIMENSIONAL_AXIS_UNITS,
    DIMENSIONAL_RESULT_KIND,
    DIMENSIONAL_SOURCE_KINDS,
    SOURCE_KINDS,
    publish_visualization,
)
from wombmodels.whole_path_twin import whole_path_twin

ROOT = Path(__file__).resolve().parents[1]


def _extract_data(html_text: str) -> dict:
    payload = html_text.split('<script id="trajectory-data" type="application/json">', 1)[1]
    return json.loads(payload.split("</script>", 1)[0])


def _rehash_file(bundle: Path, filename: str, raw: bytes) -> None:
    (bundle / filename).write_bytes(raw)
    receipt = json.loads((bundle / "receipt.json").read_text(encoding="utf-8"))
    receipt["outputs"][filename] = {"sha256": sha256(raw), "size_bytes": len(raw)}
    (bundle / "receipt.json").write_bytes(json_bytes(receipt))


class DimensionalVisualizationTests(unittest.TestCase):
    def test_dimensional_registry_disjoint_from_dimensionless_and_preserves_17_kinds_95_axes(self):
        self.assertEqual(len(SOURCE_KINDS), 17)
        self.assertEqual(len(ALL_KNOWN_AXES), 95)
        self.assertEqual(
            DIMENSIONAL_SOURCE_KINDS,
            frozenset({
                "dimensional_ovine_partial_fetal_support",
                "dimensional_ovine_support_extensions",
                "dimensional_ovine_observability",
                "dimensional_ovine_handoff_compatibility",
            }),
        )
        self.assertTrue(DIMENSIONAL_SOURCE_KINDS.isdisjoint(SOURCE_KINDS))
        self.assertTrue(DIMENSIONAL_SOURCE_KINDS <= DIMENSIONAL_BUNDLE_KINDS <= KNOWN_BUNDLE_KINDS)
        self.assertIn(DIMENSIONAL_RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertIn(DIMENSIONAL_RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertNotIn(DIMENSIONAL_RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)
        self.assertTrue(DIMENSIONAL_BUNDLE_KINDS.isdisjoint(DIMENSIONLESS_BUNDLE_KINDS))

    def test_t36_and_t37_single_csv_render_with_unit_labels_banner_and_strict_relocation(self):
        cases = (
            (
                "t36",
                ovine_partial_support,
                ROOT / "examples/ovine_partial_support_fixture.json",
                "dimensional_ovine_partial_fetal_support",
                ["ovine_partial_support"],
                ["time_s", "arterial_po2_mmHg", "arterial_pco2_mmHg"],
            ),
            (
                "t37",
                ovine_support_extensions,
                ROOT / "examples/ovine_support_extensions_fixture.json",
                "dimensional_ovine_support_extensions",
                ["ovine_support_extensions"],
                ["time_s", "umbilical_mL_per_s", "arterial_pco2_mmHg"],
            ),
            (
                "t38",
                ovine_observability,
                ROOT / "examples/ovine_observability_fixture.json",
                "dimensional_ovine_observability",
                [
                    "isoresistance_redistribution",
                    "nominal_support",
                    "oxygenator_membrane_fouling",
                    "umbilical_bypass_shunt",
                ],
                ["time_s", "cerebral_do2_mL_per_s", "effective_umbilical_o2_mL_per_dL"],
            ),
            (
                "t39",
                ovine_handoff_compatibility,
                ROOT / "examples/ovine_handoff_compatibility_fixture.json",
                "dimensional_ovine_handoff_compatibility",
                [
                    "abrupt_change",
                    "late_change",
                    "overshoot_settle",
                    "staged_change",
                ],
                ["time_s", "arterial_pressure_mmHg", "cerebral_do2_mL_per_s"],
            ),
        )
        for label, producer, cfg_path, src_kind, expected_series, expected_defaults in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                src = root / "src"
                out = root / "view"
                producer(cfg_path, src)

                receipt = publish_visualization(src, out)
                self.assertEqual(receipt["bundle_kind"], DIMENSIONAL_RESULT_KIND)
                self.assertTrue(receipt["metadata"]["dimensional_fixture"])
                self.assertEqual(receipt["metadata"]["species"], "Ovis aries")
                self.assertFalse(receipt["metadata"]["biological_measurements"])
                self.assertFalse(receipt["metadata"]["physiologically_calibrated"])
                self.assertFalse(receipt["metadata"]["human_gestation_prediction"])
                self.assertFalse(receipt["metadata"]["clinical_setpoints"])

                checked = verify_bundle(out, strict=True)
                self.assertTrue(checked["bytes_verified"], checked["errors"])
                self.assertEqual(checked["ancestry_resolved"], "resolved")
                self.assertTrue(any("dimensional units for numerical conditioning" in line for line in checked["limits"]))

                report = json.loads((out / "visualization_report.json").read_text(encoding="utf-8"))
                self.assertEqual(report["result_kind"], DIMENSIONAL_RESULT_KIND)
                self.assertEqual(report["source_bundle_kind"], src_kind)
                self.assertEqual(report["variants"], expected_series)
                self.assertEqual(report["excluded_nullable_axes"], [])
                self.assertIn("pH_surrogate", report["axes"])
                self.assertEqual(report["axis_units"]["time_s"], "s")
                self.assertEqual(report["axis_units"]["arterial_pco2_mmHg"], "mmHg")
                self.assertFalse(report["external_resources"])

                svg = (out / "trajectory.svg").read_text(encoding="utf-8")
                ET.fromstring(svg)
                self.assertNotIn("<script", svg)
                self.assertIn("Synthetic dimensional ovine twin trajectories", svg)
                for idx, axis in enumerate(expected_defaults):
                    unit = DIMENSIONAL_AXIS_UNITS[axis]
                    self.assertIn(f"{'XYZ'[idx]}: {axis} [{unit}]", svg)

                html = (out / "index.html").read_text(encoding="utf-8")
                self.assertNotIn("https://", html)
                self.assertNotIn("http://", html.replace("http://www.w3.org/2000/svg", ""))
                self.assertNotIn("fetch(", html)
                self.assertIn("Synthetic dimensional Ovis aries partial-fetal-support 3D trajectory view", html)
                data = _extract_data(html)
                self.assertEqual([data["axes"][i] for i in data["defaults"]], expected_defaults)
                for axis in expected_defaults:
                    self.assertIn(f"[{DIMENSIONAL_AXIS_UNITS[axis]}]", html)

                # Strict relocation after deleting source
                moved = root / "relocated"
                shutil.copytree(out, moved)
                shutil.rmtree(src)
                self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    def test_nullable_ph_surrogate_excluded_when_empty_and_rejected_when_nonfinite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Zero CO2 fixture produces empty pH_surrogate ("") -> safely excluded from axes
            cfg = json.loads((ROOT / "examples/ovine_partial_support_fixture.json").read_text(encoding="utf-8"))
            cfg["initial_content"]["arterial_co2_mL_per_dL"] = 0.0
            cfg["initial_content"]["venous_co2_mL_per_dL"] = 0.0
            cfg["metabolism"]["fetal_co2_production_mL_per_s"] = 0.0
            cfg["metabolism"]["placental_co2_production_mL_per_s"] = 0.0
            cfg["device"]["co2_removal_coefficient_mL_per_s_per_mmHg"] = 0.0
            cfg_path = root / "zero_co2.json"
            cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
            src = root / "zero-src"
            ovine_partial_support(cfg_path, src)
            out = root / "zero-view"
            publish_visualization(src, out)
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])
            report = json.loads((out / "visualization_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["excluded_nullable_axes"], ["pH_surrogate"])
            self.assertNotIn("pH_surrogate", report["axes"])

            # 2. Malformed nonfinite pH_surrogate ("nan") fails closed without publishing
            bad_src = root / "bad-ph"
            shutil.copytree(src, bad_src)
            lines = (bad_src / "trajectory.csv").read_text(encoding="utf-8").splitlines()
            header = lines[0].split(",")
            ph_idx = header.index("pH_surrogate")
            row1 = lines[1].split(",")
            row1[ph_idx] = "nan"
            lines[1] = ",".join(row1)
            _rehash_file(bad_src, "trajectory.csv", ("\n".join(lines) + "\n").encode("utf-8"))
            bad_out = root / "bad-ph-view"
            with self.assertRaisesRegex(InputError, "finite"):
                publish_visualization(bad_src, bad_out)
            self.assertFalse(bad_out.exists())

            # 3. Partially-empty pH_surrogate ("" at t=0, finite later) is safely excluded
            partial_cfg = json.loads((ROOT / "examples/ovine_support_extensions_fixture.json").read_text(encoding="utf-8"))
            partial_cfg["initial_content"]["venous_co2_mL_per_dL"] = 0.0
            partial_cfg_path = root / "partial_ph.json"
            partial_cfg_path.write_text(json.dumps(partial_cfg), encoding="utf-8")
            partial_src = root / "partial-src"
            ovine_support_extensions(partial_cfg_path, partial_src)
            partial_out = root / "partial-view"
            publish_visualization(partial_src, partial_out)
            self.assertTrue(verify_bundle(partial_out, strict=True)["bytes_verified"])
            partial_rep = json.loads((partial_out / "visualization_report.json").read_text(encoding="utf-8"))
            self.assertEqual(partial_rep["excluded_nullable_axes"], ["pH_surrogate"])
            self.assertNotIn("pH_surrogate", partial_rep["axes"])

            # 4. Negative time_s (e.g. -0.5) must fail closed without publishing
            neg_src = root / "neg-time"
            shutil.copytree(src, neg_src)
            neg_lines = (neg_src / "trajectory.csv").read_text(encoding="utf-8").splitlines()
            neg_row1 = neg_lines[1].split(",")
            neg_row1[0] = "-0.5"
            neg_lines[1] = ",".join(neg_row1)
            _rehash_file(neg_src, "trajectory.csv", ("\n".join(neg_lines) + "\n").encode("utf-8"))
            neg_out = root / "neg-time-view"
            with self.assertRaisesRegex(InputError, "nonnegative"):
                publish_visualization(neg_src, neg_out)
            self.assertFalse(neg_out.exists())

    def test_multi_csv_dimensional_bundle_supported_and_tampered_metadata_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            ovine_support_extensions(ROOT / "examples/ovine_support_extensions_fixture.json", src)

            # Build a hash-valid multi-CSV dimensional bundle (trajectory_a.csv, trajectory_b.csv)
            multi = root / "multi"
            shutil.copytree(src, multi)
            raw_csv = (multi / "trajectory.csv").read_bytes()
            (multi / "trajectory.csv").unlink()
            (multi / "trajectory_baseline.csv").write_bytes(raw_csv)
            (multi / "trajectory_clamped.csv").write_bytes(raw_csv)
            receipt = json.loads((multi / "receipt.json").read_text(encoding="utf-8"))
            entry = receipt["outputs"].pop("trajectory.csv")
            receipt["outputs"]["trajectory_baseline.csv"] = entry
            receipt["outputs"]["trajectory_clamped.csv"] = entry
            (multi / "receipt.json").write_bytes(json_bytes(receipt))

            out_multi = root / "multi-view"
            publish_visualization(multi, out_multi)
            self.assertTrue(verify_bundle(out_multi, strict=True)["bytes_verified"])
            rep = json.loads((out_multi / "visualization_report.json").read_text(encoding="utf-8"))
            self.assertEqual(rep["variants"], ["baseline", "clamped"])

            # Clinical setpoint tamper must fail closed before publishing
            bad_meta = root / "bad-meta"
            shutil.copytree(src, bad_meta)
            bad_receipt = json.loads((bad_meta / "receipt.json").read_text(encoding="utf-8"))
            bad_receipt["metadata"]["clinical_setpoints"] = True
            (bad_meta / "receipt.json").write_bytes(json_bytes(bad_receipt))
            bad_out = root / "bad-meta-view"
            with self.assertRaisesRegex(InputError, "non-clinical metadata"):
                publish_visualization(bad_meta, bad_out)
            self.assertFalse(bad_out.exists())

            # T38 bundle must reject single trajectory.csv, procurement_authorized=True, and missing n_variants
            t38_single = root / "t38-single"
            shutil.copytree(src, t38_single)
            t38_single_rec = json.loads((t38_single / "receipt.json").read_text(encoding="utf-8"))
            t38_single_rec["bundle_kind"] = "dimensional_ovine_observability"
            t38_single_rec["metadata"]["procurement_authorized"] = False
            (t38_single / "receipt.json").write_bytes(json_bytes(t38_single_rec))
            with self.assertRaisesRegex(InputError, r"trajectory_\*\.csv"):
                publish_visualization(t38_single, root / "t38-single-view")
            self.assertFalse((root / "t38-single-view").exists())

            t38_src = root / "t38-src"
            ovine_observability(ROOT / "examples/ovine_observability_fixture.json", t38_src)
            for label, mut, pattern in (
                ("procurement_true", lambda m: m.__setitem__("procurement_authorized", True), "procurement_authorized"),
                ("missing_n_variants", lambda m: m.pop("n_variants", None), "n_variants"),
            ):
                with self.subTest(tamper=label):
                    bad_t38 = root / f"bad-t38-{label}"
                    shutil.copytree(t38_src, bad_t38)
                    rec = json.loads((bad_t38 / "receipt.json").read_text(encoding="utf-8"))
                    mut(rec["metadata"])
                    (bad_t38 / "receipt.json").write_bytes(json_bytes(rec))
                    with self.assertRaisesRegex(InputError, pattern):
                        publish_visualization(bad_t38, root / f"bad-t38-{label}-view")
                    self.assertFalse((root / f"bad-t38-{label}-view").exists())

    def test_cli_round_trip_and_dimensionless_outputs_stay_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "t37-cli"
            view = root / "t37-view"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(["ovine-support-extensions-model", "--config", str(ROOT / "examples/ovine_support_extensions_fixture.json"), "--out", str(src)]),
                    0,
                )
                self.assertEqual(main(["visualize-twin", "--bundle", str(src), "--out", str(view)]), 0)
                self.assertEqual(main(["verify-bundle", "--bundle", str(view), "--strict"]), 0)

            # Verify dimensionless rendering stays byte-identical on canonical T21 & T35
            t21_src = root / "t21"
            t21_view = root / "t21-view"
            whole_path_twin(ROOT / "examples/whole_path_twin_fixture.json", t21_src)
            publish_visualization(t21_src, t21_view)
            self.assertEqual(
                sha256((t21_view / "index.html").read_bytes()),
                "97993f6fa2360f04b9ba31fce99a30929bdb8b66d66fa127a1af602cc2081cc2",
            )
            self.assertEqual(
                sha256((t21_view / "trajectory.svg").read_bytes()),
                "f564e4f9bcc78e734e4b220f1417b0d53eb5d14495b529e2975494628501f02e",
            )
            t35_src = root / "t35"
            t35_view = root / "t35-view"
            shunt_redistribution(ROOT / "examples/shunt_redistribution_fixture.json", t35_src)
            publish_visualization(t35_src, t35_view)
            self.assertEqual(
                sha256((t35_view / "index.html").read_bytes()),
                "fcd4d7ceb6a8fc3bd2a731f721cb63d4a4912a66f4fc80632873240688fc5ecd",
            )
            self.assertEqual(
                sha256((t35_view / "trajectory.svg").read_bytes()),
                "b2a21b99dacd09f7c0c44a33f1a13575e6d85d9d5c92052094e100f4a562c9fc",
            )

    def test_phase_column_strictly_scoped_to_t39_and_validated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Injecting `phase` into T36, T37, or T38 must fail closed as unmapped column
            for label, producer, cfg, csv_name in (
                ("t36", ovine_partial_support, ROOT / "examples/ovine_partial_support_fixture.json", "trajectory.csv"),
                ("t37", ovine_support_extensions, ROOT / "examples/ovine_support_extensions_fixture.json", "trajectory.csv"),
                ("t38", ovine_observability, ROOT / "examples/ovine_observability_fixture.json", "trajectory_nominal_support.csv"),
            ):
                with self.subTest(inject_phase=label):
                    src = root / f"{label}-src"
                    producer(cfg, src)
                    lines = (src / csv_name).read_text(encoding="utf-8").splitlines()
                    mutated = [lines[0] + ",phase"] + [line + ",handoff" for line in lines[1:]]
                    _rehash_file(src, csv_name, ("\n".join(mutated) + "\n").encode("utf-8"))
                    out = root / f"{label}-phase-view"
                    with self.assertRaisesRegex(InputError, "unmapped unit column.*phase"):
                        publish_visualization(src, out)
                    self.assertFalse(out.exists())

            # 2. T39 must require `phase` and validate values, non-emptiness, and monotonicity
            t39_base = root / "t39-base"
            ovine_handoff_compatibility(ROOT / "examples/ovine_handoff_compatibility_fixture.json", t39_base)
            csv_name = "trajectory_staged_change.csv"
            base_lines = (t39_base / csv_name).read_text(encoding="utf-8").splitlines()

            def _mutate_t39(tag: str, new_lines: list[str], pattern: str) -> None:
                bad = root / f"t39-{tag}"
                shutil.copytree(t39_base, bad)
                _rehash_file(bad, csv_name, ("\n".join(new_lines) + "\n").encode("utf-8"))
                out = root / f"t39-{tag}-view"
                with self.assertRaisesRegex(InputError, pattern):
                    publish_visualization(bad, out)
                self.assertFalse(out.exists())

            # (a) Missing `phase` column
            no_phase = [",".join(line.split(",")[:-1]) for line in base_lines]
            _mutate_t39("missing-phase", no_phase, "requires phase column")

            # (b) Invalid phase value
            bad_val = list(base_lines)
            parts = bad_val[1].split(",")
            parts[-1] = "bogus_phase"
            bad_val[1] = ",".join(parts)
            _mutate_t39("invalid-phase", bad_val, "invalid phase")

            # (c) Single phase only (all handoff)
            all_handoff = [base_lines[0]] + [
                ",".join(line.split(",")[:-1] + ["handoff"]) for line in base_lines[1:]
            ]
            _mutate_t39("all-handoff", all_handoff, "non-empty handoff and post_settle")

            # (d) Single phase only (all post_settle)
            all_post = [base_lines[0]] + [
                ",".join(line.split(",")[:-1] + ["post_settle"]) for line in base_lines[1:]
            ]
            _mutate_t39("all-post", all_post, "non-empty handoff and post_settle")

            # (e) Non-monotonic transition (post_settle -> handoff)
            non_mono = list(base_lines)
            last_parts = non_mono[-1].split(",")
            last_parts[-1] = "handoff"
            non_mono[-1] = ",".join(last_parts)
            _mutate_t39("non-monotonic", non_mono, "monotonically")

    def test_t36_t37_t38_byte_identical_to_main_and_reject_boolean_n_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for label, producer, cfg, html_hash, svg_hash in (
                (
                    "t36",
                    ovine_partial_support,
                    ROOT / "examples/ovine_partial_support_fixture.json",
                    "ade4911fd131b580b65f63677736cd4673234da0d11f1e5acf835df7adf3217a",
                    "41143adbd9fd56cd063d917a9353e3886b143e750a2fb1fd4c4a4d9a6c1aacc7",
                ),
                (
                    "t37",
                    ovine_support_extensions,
                    ROOT / "examples/ovine_support_extensions_fixture.json",
                    "b3f8eadb7a712c0e70c390686e531c66984a105ca49c6c14c260b16e0ae00a15",
                    "fe1f90a2d4e1ccd514b9a1e3f1eb0906ef8db0bba076eabc914350872af29c7d",
                ),
                (
                    "t38",
                    ovine_observability,
                    ROOT / "examples/ovine_observability_fixture.json",
                    "19e99d96a54ccc1160348b87393448c44eca135f2cc5078a23d8b885e69e418f",
                    "945381b95ccb85e06ae851039f7922a16a928fdc59cc39f13f54b04d8ad0d6b3",
                ),
            ):
                with self.subTest(main_parity=label):
                    src, view = root / f"{label}-src", root / f"{label}-view"
                    producer(cfg, src)
                    publish_visualization(src, view)
                    self.assertTrue(verify_bundle(view, strict=True)["bytes_verified"])
                    self.assertEqual(sha256((view / "index.html").read_bytes()), html_hash)
                    self.assertEqual(sha256((view / "trajectory.svg").read_bytes()), svg_hash)

            # Boolean n_variants must fail closed on multi-CSV bundles (T38 and T39)
            t39_src = root / "t39-bool"
            ovine_handoff_compatibility(ROOT / "examples/ovine_handoff_compatibility_fixture.json", t39_src)
            for label, src_dir in (("t38", root / "t38-src"), ("t39", t39_src)):
                for bad_bool in (True, False):
                    with self.subTest(bool_n_variants=f"{label}_{bad_bool}"):
                        bad = root / f"{label}-bool-{bad_bool}"
                        shutil.copytree(src_dir, bad)
                        rec = json.loads((bad / "receipt.json").read_text(encoding="utf-8"))
                        rec["metadata"]["n_variants"] = bad_bool
                        (bad / "receipt.json").write_bytes(json_bytes(rec))
                        out = root / f"{label}-bool-{bad_bool}-view"
                        with self.assertRaisesRegex(InputError, "n_variants"):
                            publish_visualization(bad, out)
                        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
