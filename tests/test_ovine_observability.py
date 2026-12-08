"""Focused numerical, binary64-witness, viewer, replay, and fail-closed tests for T38 (D27)."""
from __future__ import annotations

import contextlib
import copy
import csv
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
from wombmodels.ovine_observability import (
    BULK_BOUNDARY_CHANNELS,
    PRE_REMIXING_EXCHANGE_CHANNELS,
    REGIONAL_DO2_CHANNELS,
    RESULT_KIND,
    WORLD_NAMES,
    ovine_observability,
)
from wombmodels.ovine_partial_support import ovine_partial_support
from wombmodels.ovine_support_extensions import ovine_support_extensions
from wombmodels.reproduction import RERUN_ENTRY_POINTS, rerun_bundle
from wombmodels.shunt_redistribution import shunt_redistribution
from wombmodels.visualizations import (
    DIMENSIONAL_AXIS_UNITS,
    DIMENSIONAL_KIND_DEFAULT_AXES,
    DIMENSIONAL_RESULT_KIND,
    DIMENSIONAL_SOURCE_KINDS,
    SOURCE_KINDS,
    publish_visualization,
)
from wombmodels.whole_path_twin import whole_path_twin

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "ovine_observability_fixture.json"


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


class OvineObservabilityTests(unittest.TestCase):
    def _base_config(self) -> dict:
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_01_canonical_bundle_inventory_metadata_and_strict_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t38"
            receipt = ovine_observability(FIXTURE, out)
            self.assertEqual(receipt["bundle_kind"], RESULT_KIND)
            checked = verify_bundle(out, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["ancestry_resolved"], "no_parent_declared")
            expected_files = {
                "input_config.json",
                "trajectory_nominal_support.csv",
                "trajectory_isoresistance_redistribution.csv",
                "trajectory_umbilical_bypass_shunt.csv",
                "trajectory_oxygenator_membrane_fouling.csv",
                "pairwise_observability.csv",
                "unpriced_dimensional_channels.csv",
                "ovine_observability_report.json",
                "REPORT.md",
                "reproduction_plan.json",
            }
            self.assertEqual(set(receipt["outputs"]), expected_files)
            meta = receipt["metadata"]
            self.assertTrue(meta["dimensional_fixture"])
            self.assertEqual(meta["species"], "Ovis aries")
            self.assertEqual(meta["n_variants"], 4)
            for flag in (
                "biological_measurements",
                "physiologically_calibrated",
                "human_gestation_prediction",
                "clinical_setpoints",
                "procurement_authorized",
            ):
                self.assertIs(meta[flag], False)

    def test_02_isoresistance_redistribution_exact_binary64_bulk_and_pre_remixing_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t38"
            ovine_observability(FIXTURE, out)
            nom = _read_csv_rows(out / "trajectory_nominal_support.csv")
            iso = _read_csv_rows(out / "trajectory_isoresistance_redistribution.csv")
            self.assertEqual(len(nom), len(iso))
            for row_a, row_b in zip(nom, iso):
                for ch in BULK_BOUNDARY_CHANNELS + PRE_REMIXING_EXCHANGE_CHANNELS:
                    self.assertEqual(float(row_a[ch]), float(row_b[ch]), f"diff on {ch}")

    def test_03_isoresistance_redistribution_inverts_cerebral_and_visceral_flow_and_do2_1_to_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t38"
            ovine_observability(FIXTURE, out)
            nom = _read_csv_rows(out / "trajectory_nominal_support.csv")
            iso = _read_csv_rows(out / "trajectory_isoresistance_redistribution.csv")
            for row_a, row_b in zip(nom, iso):
                self.assertAlmostEqual(float(row_a["cerebral_mL_per_s"]) * 2.0, float(row_a["visceral_mL_per_s"]), places=14)
                self.assertAlmostEqual(float(row_b["cerebral_mL_per_s"]), float(row_b["visceral_mL_per_s"]) * 2.0, places=14)
                self.assertEqual(float(row_a["cerebral_do2_mL_per_s"]), float(row_b["visceral_do2_mL_per_s"]))
                self.assertEqual(float(row_a["visceral_do2_mL_per_s"]), float(row_b["cerebral_do2_mL_per_s"]))

    def test_04_shunt_vs_fouling_exact_binary64_bulk_and_regional_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t38"
            ovine_observability(FIXTURE, out)
            shunt = _read_csv_rows(out / "trajectory_umbilical_bypass_shunt.csv")
            foul = _read_csv_rows(out / "trajectory_oxygenator_membrane_fouling.csv")
            self.assertEqual(len(shunt), len(foul))
            for row_a, row_b in zip(shunt, foul):
                for ch in BULK_BOUNDARY_CHANNELS + REGIONAL_DO2_CHANNELS:
                    self.assertEqual(float(row_a[ch]), float(row_b[ch]), f"diff on {ch}")

    def test_05_shunt_vs_fouling_cleanly_separated_by_pre_remixing_exchange_channels(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t38"
            ovine_observability(FIXTURE, out)
            shunt = _read_csv_rows(out / "trajectory_umbilical_bypass_shunt.csv")
            foul = _read_csv_rows(out / "trajectory_oxygenator_membrane_fouling.csv")
            max_eff_o2 = max(
                abs(float(a["effective_umbilical_o2_mL_per_dL"]) - float(b["effective_umbilical_o2_mL_per_dL"]))
                for a, b in zip(shunt, foul)
            )
            max_eff_q = max(
                abs(float(a["effective_exchange_umbilical_mL_per_s"]) - float(b["effective_exchange_umbilical_mL_per_s"]))
                for a, b in zip(shunt, foul)
            )
            self.assertGreater(max_eff_o2, 0.1)
            self.assertGreater(max_eff_q, 0.1)

    def test_06_pairwise_separation_counts_are_4_5_5_6_of_6(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t38"
            ovine_observability(FIXTURE, out)
            report = json.loads((out / "ovine_observability_report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["counterexample_verified"])
            self.assertTrue(report["exact_binary64_witnesses"]["binary64_exact_confounding_verified"])
            counts = report["pairwise_separation_counts"]
            self.assertEqual(counts["total_world_pairs"], 6)
            self.assertEqual(counts["bulk_and_circuit_boundary_only"], 4)
            self.assertEqual(counts["bulk_plus_regional_do2"], 5)
            self.assertEqual(counts["bulk_plus_pre_remixing_exchange"], 5)
            self.assertEqual(counts["combined_regional_do2_and_pre_remixing_exchange"], 6)
            pairs = _read_csv_rows(out / "pairwise_observability.csv")
            self.assertEqual(len(pairs), 6)
            self.assertEqual(sum(r["exact_binary64_bulk_identity"] == "True" for r in pairs), 2)

    def test_07_conservation_residuals_stay_near_machine_precision_in_all_four_worlds(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t38"
            ovine_observability(FIXTURE, out)
            report = json.loads((out / "ovine_observability_report.json").read_text(encoding="utf-8"))
            for world in WORLD_NAMES:
                residuals = report["worlds"][world]["maximum_absolute_conservation_residuals_mL"]
                self.assertEqual(len(residuals), 7)
                for key, val in residuals.items():
                    self.assertLess(abs(val), 1e-12, f"{world}.{key}={val}")

    def test_08_all_four_world_csvs_use_mapped_dimensional_axis_units_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t38"
            ovine_observability(FIXTURE, out)
            for world in WORLD_NAMES:
                with (out / f"trajectory_{world}.csv").open(newline="", encoding="utf-8") as stream:
                    cols = csv.DictReader(stream).fieldnames
                self.assertEqual(cols, list(DIMENSIONAL_AXIS_UNITS.keys()))

    def test_09_unpriced_dimensional_channels_enforce_null_price_and_non_procurement(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t38"
            ovine_observability(FIXTURE, out)
            report = json.loads((out / "ovine_observability_report.json").read_text(encoding="utf-8"))
            ledger = report["unpriced_dimensional_channels"]
            self.assertIsNone(ledger["total_price"])
            self.assertIs(ledger["price_totals_computed"], False)
            self.assertIs(ledger["procurement_authorized"], False)
            self.assertIs(ledger["clinical_setpoints"], False)
            self.assertIs(ledger["mutates_t24_t25_or_t36_t37"], False)
            for ch in ledger["channels"]:
                self.assertIsNone(ch["price"])
                self.assertIs(ch["procurement_authorized"], False)
                self.assertIs(ch["clinical_setpoints"], False)
            rows = _read_csv_rows(out / "unpriced_dimensional_channels.csv")
            self.assertEqual(len(rows), len(ledger["channels"]))
            for row in rows:
                self.assertEqual(row["price"], "null")
                self.assertEqual(row["procurement_authorized"], "False")
                self.assertEqual(row["clinical_setpoints"], "False")

    def test_10_cli_round_trip_and_strict_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "t38-cli"
            view = root / "t38-view"
            rerun = root / "t38-rerun"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["ovine-observability-model", "--config", str(FIXTURE), "--out", str(out)]), 0)
                self.assertEqual(main(["verify-bundle", "--bundle", str(out), "--strict"]), 0)
                self.assertEqual(main(["visualize-twin", "--bundle", str(out), "--out", str(view)]), 0)
                self.assertEqual(main(["verify-bundle", "--bundle", str(view), "--strict"]), 0)
                self.assertEqual(main(["rerun-bundle", "--bundle", str(out), "--out", str(rerun)]), 0)

    def test_11_rerun_bundle_reproduces_fresh_and_relocated_exact_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "t38-src"
            ovine_observability(FIXTURE, src)
            fresh_out = root / "rerun-fresh"
            fresh = rerun_bundle(src, fresh_out)
            self.assertEqual(fresh["reproduction_status"], "reproduced_exact")
            self.assertEqual(fresh["entry_point"], "ovine-observability/1")
            self.assertTrue(verify_bundle(fresh_out, strict=True)["bytes_verified"])

            reloc = root / "moved-dir" / "copied-t38"
            shutil.copytree(src, reloc)
            reloc_out = root / "rerun-reloc"
            reloc_rep = rerun_bundle(reloc, reloc_out)
            self.assertEqual(reloc_rep["reproduction_status"], "reproduced_exact")
            self.assertEqual(fresh["source_receipt_sha256"], reloc_rep["source_receipt_sha256"])

    def test_12_multi_series_dimensional_visualize_twin_renders_four_worlds_with_units(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "t38"
            view = root / "t38-view"
            ovine_observability(FIXTURE, src)
            receipt = publish_visualization(src, view)
            self.assertEqual(receipt["bundle_kind"], DIMENSIONAL_RESULT_KIND)
            self.assertEqual(receipt["metadata"]["n_variants"], 4)
            checked = verify_bundle(view, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["ancestry_resolved"], "resolved")
            report = json.loads((view / "visualization_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["source_bundle_kind"], RESULT_KIND)
            self.assertEqual(report["variants"], sorted(WORLD_NAMES))
            svg = (view / "trajectory.svg").read_text(encoding="utf-8")
            ET.fromstring(svg)
            self.assertNotIn("<script", svg)
            for idx, axis in enumerate(DIMENSIONAL_KIND_DEFAULT_AXES[RESULT_KIND]):
                self.assertIn(f"{'XYZ'[idx]}: {axis} [{DIMENSIONAL_AXIS_UNITS[axis]}]", svg)
            html = (view / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("https://", html)
            self.assertNotIn("fetch(", html)
            moved = root / "relocated-view"
            shutil.copytree(view, moved)
            shutil.rmtree(src)
            self.assertTrue(verify_bundle(moved, strict=True)["bytes_verified"])

    def test_13_legacy_dimensionless_and_t36_t37_visualizations_stay_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t21_src, t21_view = root / "t21", root / "t21-view"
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
            t35_src, t35_view = root / "t35", root / "t35-view"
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
            t36_src, t36_view = root / "t36", root / "t36-view"
            ovine_partial_support(ROOT / "examples/ovine_partial_support_fixture.json", t36_src)
            publish_visualization(t36_src, t36_view)
            self.assertTrue(verify_bundle(t36_view, strict=True)["bytes_verified"])
            self.assertEqual(
                sha256((t36_view / "index.html").read_bytes()),
                "ade4911fd131b580b65f63677736cd4673234da0d11f1e5acf835df7adf3217a",
            )
            self.assertEqual(
                sha256((t36_view / "trajectory.svg").read_bytes()),
                "41143adbd9fd56cd063d917a9353e3886b143e750a2fb1fd4c4a4d9a6c1aacc7",
            )
            t37_src, t37_view = root / "t37", root / "t37-view"
            ovine_support_extensions(ROOT / "examples/ovine_support_extensions_fixture.json", t37_src)
            publish_visualization(t37_src, t37_view)
            self.assertTrue(verify_bundle(t37_view, strict=True)["bytes_verified"])
            self.assertEqual(
                sha256((t37_view / "index.html").read_bytes()),
                "b3f8eadb7a712c0e70c390686e531c66984a105ca49c6c14c260b16e0ae00a15",
            )
            self.assertEqual(
                sha256((t37_view / "trajectory.svg").read_bytes()),
                "fe1f90a2d4e1ccd514b9a1e3f1eb0906ef8db0bba076eabc914350872af29c7d",
            )

    def test_14_fail_closed_on_clinical_or_procurement_flags_or_bad_notice(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for field, bad_val in (
                ("clinical_setpoints", True),
                ("procurement_authorized", True),
                ("biological_measurements", True),
                ("physiologically_calibrated", True),
                ("human_gestation_prediction", True),
                ("fixture_notice", "clinical protocol"),
                ("species", "Homo sapiens"),
            ):
                with self.subTest(field=field):
                    cfg = self._base_config()
                    cfg[field] = bad_val
                    path = root / f"bad_{field}.json"
                    path.write_bytes(json_bytes(cfg))
                    out = root / f"out_{field}"
                    with self.assertRaises(InputError):
                        ovine_observability(path, out)
                    self.assertFalse(out.exists())

    def test_15_fail_closed_on_nonzero_base_shunt_or_equal_branch_resistances(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg1 = self._base_config()
            cfg1["fetal_shunt"]["shunt_fraction"] = 0.1
            p1 = root / "bad_shunt.json"
            p1.write_bytes(json_bytes(cfg1))
            with self.assertRaisesRegex(InputError, "shunt_fraction must be 0.0"):
                ovine_observability(p1, root / "o1")

            cfg2 = self._base_config()
            cfg2["systemic_branches"]["visceral_resistance_mmHg_s_per_mL"] = 15.0
            p2 = root / "equal_r.json"
            p2.write_bytes(json_bytes(cfg2))
            with self.assertRaisesRegex(InputError, "must differ"):
                ovine_observability(p2, root / "o2")

    def test_16_fail_closed_on_mismatched_shunt_fouling_or_wrong_worlds_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg1 = self._base_config()
            cfg1["observability_experiment"]["membrane_fouling_scale"] = 0.6
            p1 = root / "bad_scale.json"
            p1.write_bytes(json_bytes(cfg1))
            with self.assertRaisesRegex(InputError, "1 - shunt_bypass_fraction"):
                ovine_observability(p1, root / "o1")

            cfg2 = self._base_config()
            cfg2["observability_experiment"]["worlds"] = list(reversed(WORLD_NAMES))
            p2 = root / "bad_worlds.json"
            p2.write_bytes(json_bytes(cfg2))
            with self.assertRaisesRegex(InputError, "worlds must be exactly"):
                ovine_observability(p2, root / "o2")

    def test_17_fail_closed_on_nonzero_placental_metabolism(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for key in ("placental_o2_consumption_mL_per_s", "placental_co2_production_mL_per_s"):
                cfg = self._base_config()
                cfg["metabolism"][key] = 0.0001
                p = root / f"bad_{key}.json"
                p.write_bytes(json_bytes(cfg))
                with self.assertRaisesRegex(InputError, key):
                    ovine_observability(p, root / f"out_{key}")

    def test_18_fail_closed_on_invalid_experiment_bounds_and_schema_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for label, mut in (
                ("bool_schema", lambda c: c.__setitem__("schema_version", True)),
                ("zero_tol", lambda c: c["observability_experiment"].__setitem__("separation_threshold", 0.0)),
                ("huge_shunt", lambda c: c["observability_experiment"].__setitem__("shunt_bypass_fraction", 0.99)),
            ):
                with self.subTest(label=label):
                    cfg = self._base_config()
                    mut(cfg)
                    p = root / f"{label}.json"
                    p.write_bytes(json_bytes(cfg))
                    with self.assertRaises(InputError):
                        ovine_observability(p, root / f"out_{label}")

    def test_19_exclusive_output_directory_prevents_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t38"
            ovine_observability(FIXTURE, out)
            with self.assertRaisesRegex(InputError, "already exists"):
                ovine_observability(FIXTURE, out)

    def test_20_rerun_bundle_rejects_tampered_metadata_or_missing_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            ovine_observability(FIXTURE, src)

            bad_meta = root / "bad-meta"
            shutil.copytree(src, bad_meta)
            rec = json.loads((bad_meta / "receipt.json").read_text(encoding="utf-8"))
            rec["metadata"]["procurement_authorized"] = True
            (bad_meta / "receipt.json").write_bytes(json_bytes(rec))
            with self.assertRaisesRegex(InputError, "procurement_authorized"):
                rerun_bundle(bad_meta, root / "out-bad-meta")

            bad_nvar = root / "bad-nvar"
            shutil.copytree(src, bad_nvar)
            rec = json.loads((bad_nvar / "receipt.json").read_text(encoding="utf-8"))
            rec["metadata"]["n_variants"] = 3
            (bad_nvar / "receipt.json").write_bytes(json_bytes(rec))
            with self.assertRaisesRegex(InputError, "n_variants"):
                rerun_bundle(bad_nvar, root / "out-bad-nvar")

            bad_traj = root / "bad-traj"
            shutil.copytree(src, bad_traj)
            (bad_traj / "trajectory_nominal_support.csv").write_bytes(b"corrupted\n")
            with self.assertRaisesRegex(InputError, "strict verification"):
                rerun_bundle(bad_traj, root / "out-bad-traj")

    def test_21_event_split_resistance_knots_preserved_in_all_four_worlds(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t38"
            ovine_observability(FIXTURE, out)
            report = json.loads((out / "ovine_observability_report.json").read_text(encoding="utf-8"))
            for world in WORLD_NAMES:
                self.assertEqual(report["worlds"][world]["event_knots_s"], [20.0, 40.0])
                rows = _read_csv_rows(out / f"trajectory_{world}.csv")
                times = [float(r["time_s"]) for r in rows]
                self.assertIn(20.0, times)
                self.assertIn(40.0, times)
                at_20 = next(r for r in rows if float(r["time_s"]) == 20.0)
                at_40 = next(r for r in rows if float(r["time_s"]) == 40.0)
                self.assertEqual(float(at_20["umbilical_resistance_mmHg_s_per_mL"]), 15.0)
                self.assertEqual(float(at_40["umbilical_resistance_mmHg_s_per_mL"]), 10.0)

    def test_22_registry_invariants_keep_t38_disjoint_from_dimensionless(self):
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertNotIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONAL_SOURCE_KINDS)
        self.assertNotIn(RESULT_KIND, SOURCE_KINDS)
        self.assertEqual(RERUN_ENTRY_POINTS[RESULT_KIND], "ovine-observability/1")
        self.assertEqual(
            DIMENSIONAL_KIND_DEFAULT_AXES[RESULT_KIND],
            ("time_s", "cerebral_do2_mL_per_s", "effective_umbilical_o2_mL_per_dL"),
        )

    def test_23_unverified_counterexample_sets_failed_qualification_status_and_replays_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Case A: excessive separation_threshold collapses pairwise separation -> counterexample fails
            cfg_tol = self._base_config()
            cfg_tol["observability_experiment"]["separation_threshold"] = 0.9
            p_tol = root / "high_tol.json"
            p_tol.write_bytes(json_bytes(cfg_tol))
            out_tol = root / "out_tol"
            rec_tol = ovine_observability(p_tol, out_tol)
            rep_tol = json.loads((out_tol / "ovine_observability_report.json").read_text(encoding="utf-8"))
            self.assertFalse(rep_tol["counterexample_verified"])
            self.assertEqual(rec_tol["metadata"]["qualification_status"], "dimensional_software_checks_failed")
            self.assertEqual(rep_tol["qualification_status"], "dimensional_software_checks_failed")
            self.assertTrue(verify_bundle(out_tol, strict=True)["bytes_verified"])
            rerun_tol = rerun_bundle(out_tol, root / "rerun_tol")
            self.assertEqual(rerun_tol["reproduction_status"], "reproduced_exact")

            # Case B: non-dyadic shunt/fouling breaks exact binary64 0.0 witness -> failed status
            cfg_nd = self._base_config()
            cfg_nd["observability_experiment"]["shunt_bypass_fraction"] = 0.3
            cfg_nd["observability_experiment"]["membrane_fouling_scale"] = 0.7
            p_nd = root / "nondyadic.json"
            p_nd.write_bytes(json_bytes(cfg_nd))
            out_nd = root / "out_nd"
            rec_nd = ovine_observability(p_nd, out_nd)
            rep_nd = json.loads((out_nd / "ovine_observability_report.json").read_text(encoding="utf-8"))
            self.assertFalse(rep_nd["exact_binary64_witnesses"]["binary64_exact_confounding_verified"])
            self.assertFalse(rep_nd["counterexample_verified"])
            self.assertEqual(rec_nd["metadata"]["qualification_status"], "dimensional_software_checks_failed")
            self.assertTrue(verify_bundle(out_nd, strict=True)["bytes_verified"])


if __name__ == "__main__":
    unittest.main()
