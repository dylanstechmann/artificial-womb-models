"""Focused numerical, handoff-witness, viewer, replay, and fail-closed tests for T39 (D28)."""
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
from wombmodels.ovine_handoff_compatibility import (
    DERIVED_METRIC_NAMES,
    HANDOFF_METRIC_COLUMNS,
    PAIRWISE_COLUMNS,
    PRIMARY_STATE_NAMES,
    REFERENCE_WORLD,
    RESULT_KIND,
    TOLERANCE_KEYS,
    UNPRICED_CHANNEL_COLUMNS,
    WORLD_NAMES,
    _integrate_phase,
    _phase_one_grid,
    _phase_two_grid,
    _validate,
    ovine_handoff_compatibility,
    schedule_resistance,
)
from wombmodels.ovine_observability import ovine_observability
from wombmodels.ovine_partial_support import ovine_partial_support
from wombmodels.ovine_support_extensions import (
    _initial_state,
    _validate as ext_validate,
    ovine_support_extensions,
)
from wombmodels.reproduction import RERUN_ENTRY_POINTS, rerun_bundle
from wombmodels.shunt_redistribution import shunt_redistribution
from wombmodels.visualizations import (
    DIMENSIONAL_AXIS_UNITS,
    DIMENSIONAL_KIND_DEFAULT_AXES,
    DIMENSIONAL_RESULT_KIND,
    DIMENSIONAL_SOURCE_KINDS,
    DIMENSIONAL_TEXT_COLUMNS,
    SOURCE_KINDS,
    publish_visualization,
)
from wombmodels.whole_path_twin import whole_path_twin

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "ovine_handoff_compatibility_fixture.json"


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _parameters() -> tuple[dict, dict]:
    from wombmodels.ovine_support_extensions import NOTICE as EXT_NOTICE

    config = json.loads(FIXTURE.read_text(encoding="utf-8"))
    base, experiment = _validate(config)
    del base
    ext_base = {
        key: copy.deepcopy(value)
        for key, value in config.items()
        if key not in {"procurement_authorized", "handoff_experiment"}
    }
    ext_base["fixture_notice"] = EXT_NOTICE
    return ext_validate(ext_base), experiment


class OvineHandoffCompatibilityTests(unittest.TestCase):
    def _base_config(self) -> dict:
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_01_canonical_bundle_inventory_metadata_and_strict_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            receipt = ovine_handoff_compatibility(FIXTURE, out)
            self.assertEqual(receipt["bundle_kind"], RESULT_KIND)
            checked = verify_bundle(out, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["ancestry_resolved"], "no_parent_declared")
            expected_files = {
                "input_config.json",
                "trajectory_staged_change.csv",
                "trajectory_abrupt_change.csv",
                "trajectory_late_change.csv",
                "trajectory_overshoot_settle.csv",
                "handoff_metrics.csv",
                "pairwise_handoff_separation.csv",
                "unpriced_handoff_channels.csv",
                "ovine_handoff_compatibility_report.json",
                "REPORT.md",
                "reproduction_plan.json",
            }
            self.assertEqual(set(receipt["outputs"]), expected_files)
            meta = receipt["metadata"]
            self.assertTrue(meta["dimensional_fixture"])
            self.assertEqual(meta["species"], "Ovis aries")
            self.assertEqual(meta["n_variants"], 4)
            self.assertEqual(meta["qualification_status"], "dimensional_software_checks_passed")
            for flag in (
                "biological_measurements",
                "physiologically_calibrated",
                "human_gestation_prediction",
                "clinical_setpoints",
                "procurement_authorized",
            ):
                self.assertIs(meta[flag], False)

    def test_02_counterexample_verifies_and_staged_is_the_zero_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            report = json.loads((out / "ovine_handoff_compatibility_report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["counterexample_verified"])
            self.assertEqual(report["reference_world"], REFERENCE_WORLD)
            staged = report["worlds"][REFERENCE_WORLD]
            self.assertTrue(staged["within_tolerance"])
            self.assertEqual(staged["tolerance_violations"], [])
            for name in DERIVED_METRIC_NAMES:
                self.assertEqual(staged["derived_metrics"][name], 0.0)

    def test_03_non_staged_worlds_each_violate_a_tolerance_and_are_separated(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            report = json.loads((out / "ovine_handoff_compatibility_report.json").read_text(encoding="utf-8"))
            for world in WORLD_NAMES[1:]:
                self.assertFalse(report["worlds"][world]["within_tolerance"])
                self.assertTrue(report["worlds"][world]["tolerance_violations"])
                self.assertTrue(report["compatibility"]["separated_from_reference"][world])
            self.assertEqual(
                report["exact_binary64_witnesses"]["non_staged_worlds_violating_tolerance"],
                ["abrupt_change", "late_change", "overshoot_settle"],
            )
            self.assertEqual(
                report["exact_binary64_witnesses"]["separated_worlds"],
                ["abrupt_change", "late_change", "overshoot_settle"],
            )

    def test_04_post_settle_bulk_trajectories_are_exact_binary64_zero_for_all_six_pairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            rows = _read_csv_rows(out / "pairwise_handoff_separation.csv")
            self.assertEqual(len(rows), 6)
            for row in rows:
                self.assertEqual(float(row["post_settle_bulk_max_abs_diff"]), 0.0)
                self.assertEqual(row["post_settle_exact_binary64_identity"], "True")
            report = json.loads((out / "ovine_handoff_compatibility_report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["exact_binary64_witnesses"]["post_settle_bulk_pairs_exact_zero"])
            self.assertEqual(report["exact_binary64_witnesses"]["post_settle_bulk_max_diff"], 0.0)

    def test_05_every_world_final_row_is_bit_identical_across_all_trajectory_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            finals = {}
            for world in WORLD_NAMES:
                finals[world] = _read_csv_rows(out / f"trajectory_{world}.csv")[-1]
            reference = finals[REFERENCE_WORLD]
            self.assertEqual(reference["phase"], "post_settle")
            self.assertEqual(float(reference["time_s"]), 60.0)
            for world in WORLD_NAMES:
                self.assertEqual(finals[world], reference, world)
            report = json.loads((out / "ovine_handoff_compatibility_report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["exact_binary64_witnesses"]["final_rows_bit_identical"])
            for world in WORLD_NAMES:
                self.assertEqual(
                    report["worlds"][world]["final_umbilical_resistance_mmHg_s_per_mL"],
                    22.0,
                )

    def test_06_handoff_metrics_csv_matches_report_and_reference_deltas(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            with (out / "handoff_metrics.csv").open(newline="", encoding="utf-8") as stream:
                self.assertEqual(csv.DictReader(stream).fieldnames, list(HANDOFF_METRIC_COLUMNS))
            rows = _read_csv_rows(out / "handoff_metrics.csv")
            self.assertEqual([row["world"] for row in rows], list(WORLD_NAMES))
            report = json.loads((out / "ovine_handoff_compatibility_report.json").read_text(encoding="utf-8"))
            staged = report["worlds"][REFERENCE_WORLD]["handoff_metrics"]
            for row in rows:
                self.assertEqual(float(row["peak_pressure_excess_mmHg"]), report["worlds"][row["world"]]["derived_metrics"]["peak_pressure_excess_mmHg"])
                self.assertEqual(float(row["min_exchange_deficit_mL_per_s"]), report["worlds"][row["world"]]["derived_metrics"]["min_exchange_deficit_mL_per_s"])
                self.assertEqual(float(row["cumulative_cerebral_do2_deficit_mL"]), report["worlds"][row["world"]]["derived_metrics"]["cumulative_cerebral_do2_deficit_mL"])
                self.assertEqual(float(row["cumulative_cerebral_do2_mL"]), report["worlds"][row["world"]]["handoff_metrics"]["cumulative_cerebral_do2_mL"])
            for world in WORLD_NAMES[1:]:
                metrics = report["worlds"][world]["handoff_metrics"]
                self.assertLess(metrics["min_effective_exchange_umbilical_mL_per_s"], staged["min_effective_exchange_umbilical_mL_per_s"])
            accused = report["worlds"]["late_change"]["handoff_metrics"]
            self.assertLess(accused["cumulative_cerebral_do2_mL"], staged["cumulative_cerebral_do2_mL"])
            self.assertGreater(
                report["worlds"]["late_change"]["derived_metrics"]["cumulative_cerebral_do2_deficit_mL"],
                0.02,
            )

    def test_07_pairwise_handoff_separation_columns_and_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            with (out / "pairwise_handoff_separation.csv").open(newline="", encoding="utf-8") as stream:
                self.assertEqual(csv.DictReader(stream).fieldnames, list(PAIRWISE_COLUMNS))
            rows = _read_csv_rows(out / "pairwise_handoff_separation.csv")
            self.assertEqual(len(rows), 6)
            self.assertEqual(
                sum(row["separated_combined_regional_and_pre_remixing"] == "True" for row in rows),
                6,
            )
            for row in rows:
                for channel_family in ("max_abs_diff_bulk_boundary", "max_abs_diff_regional_do2", "max_abs_diff_pre_remixing_exchange"):
                    self.assertGreater(float(row[channel_family]), 0.0)
            report = json.loads((out / "ovine_handoff_compatibility_report.json").read_text(encoding="utf-8"))
            self.assertEqual(len(report["pairwise_handoff_separation"]), 6)

    def test_08_unpriced_handoff_channels_enforce_null_price_non_procurement_and_required_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            report = json.loads((out / "ovine_handoff_compatibility_report.json").read_text(encoding="utf-8"))
            ledger = report["unpriced_handoff_channels"]
            self.assertIsNone(ledger["total_price"])
            self.assertIs(ledger["price_totals_computed"], False)
            self.assertIs(ledger["procurement_authorized"], False)
            self.assertIs(ledger["clinical_setpoints"], False)
            self.assertIs(ledger["mutates_t36_t37_or_t38"], False)
            channels = {item["channel"]: item for item in ledger["channels"]}
            for required in (
                "cerebral_do2_mL_per_s",
                "effective_exchange_umbilical_mL_per_s",
                "arterial_pressure_mmHg",
            ):
                self.assertEqual(channels[required]["requirement"], "required")
                self.assertIs(channels[required]["calibration_required"], True)
            for insufficient in (
                "umbilical_o2_mL_per_dL",
                "pH_surrogate",
                "oxygenator_o2_mL_per_s",
                "umbilical_resistance_mmHg_s_per_mL",
            ):
                self.assertEqual(channels[insufficient]["requirement"], "proven_insufficient_alone")
            with (out / "unpriced_handoff_channels.csv").open(newline="", encoding="utf-8") as stream:
                self.assertEqual(csv.DictReader(stream).fieldnames, list(UNPRICED_CHANNEL_COLUMNS))
            rows = _read_csv_rows(out / "unpriced_handoff_channels.csv")
            self.assertEqual(len(rows), len(ledger["channels"]))
            for row in rows:
                self.assertEqual(row["price"], "null")
                self.assertEqual(row["procurement_authorized"], "False")
                self.assertEqual(row["clinical_setpoints"], "False")

    def test_09_conservation_residuals_stay_near_machine_precision_in_all_four_worlds(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            report = json.loads((out / "ovine_handoff_compatibility_report.json").read_text(encoding="utf-8"))
            for world in WORLD_NAMES:
                residuals = report["worlds"][world]["maximum_absolute_conservation_residuals_mL"]
                self.assertEqual(len(residuals), 7)
                for key, value in residuals.items():
                    self.assertLess(abs(value), 1e-12, f"{world}.{key}={value}")

    def test_10_trajectory_columns_are_mapped_axes_plus_non_axis_phase(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            expected = [*DIMENSIONAL_AXIS_UNITS.keys(), "phase"]
            for world in WORLD_NAMES:
                with (out / f"trajectory_{world}.csv").open(newline="", encoding="utf-8") as stream:
                    self.assertEqual(csv.DictReader(stream).fieldnames, expected)
                rows = _read_csv_rows(out / f"trajectory_{world}.csv")
                self.assertEqual({row["phase"] for row in rows}, {"handoff", "post_settle"})
                phases = [row["phase"] for row in rows]
                first_post = phases.index("post_settle")
                self.assertEqual(phases[:first_post], ["handoff"] * first_post)
                self.assertEqual(phases[first_post:], ["post_settle"] * (len(phases) - first_post))
            self.assertIn("phase", DIMENSIONAL_TEXT_COLUMNS)
            self.assertNotIn("phase", DIMENSIONAL_AXIS_UNITS)

    def test_11_cli_round_trip_and_strict_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "t39-cli"
            view = root / "t39-view"
            rerun = root / "t39-rerun"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["ovine-handoff-compatibility-model", "--config", str(FIXTURE), "--out", str(out)]), 0)
                self.assertEqual(main(["verify-bundle", "--bundle", str(out), "--strict"]), 0)
                self.assertEqual(main(["visualize-twin", "--bundle", str(out), "--out", str(view)]), 0)
                self.assertEqual(main(["verify-bundle", "--bundle", str(view), "--strict"]), 0)
                self.assertEqual(main(["rerun-bundle", "--bundle", str(out), "--out", str(rerun)]), 0)

    def test_12_rerun_bundle_reproduces_fresh_and_relocated_exact_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "t39-src"
            ovine_handoff_compatibility(FIXTURE, src)
            fresh_out = root / "rerun-fresh"
            fresh = rerun_bundle(src, fresh_out)
            self.assertEqual(fresh["reproduction_status"], "reproduced_exact")
            self.assertEqual(fresh["entry_point"], "ovine-handoff-compatibility/1")
            self.assertTrue(verify_bundle(fresh_out, strict=True)["bytes_verified"])

            reloc = root / "moved-dir" / "copied-t39"
            shutil.copytree(src, reloc)
            reloc_out = root / "rerun-reloc"
            reloc_rep = rerun_bundle(reloc, reloc_out)
            self.assertEqual(reloc_rep["reproduction_status"], "reproduced_exact")
            self.assertEqual(fresh["source_receipt_sha256"], reloc_rep["source_receipt_sha256"])

    def test_13_multi_series_dimensional_visualize_twin_renders_four_worlds_with_units(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "t39"
            view = root / "t39-view"
            ovine_handoff_compatibility(FIXTURE, src)
            receipt = publish_visualization(src, view)
            self.assertEqual(receipt["bundle_kind"], DIMENSIONAL_RESULT_KIND)
            self.assertEqual(receipt["metadata"]["n_variants"], 4)
            checked = verify_bundle(view, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["ancestry_resolved"], "resolved")
            report = json.loads((view / "visualization_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["source_bundle_kind"], RESULT_KIND)
            self.assertEqual(report["variants"], sorted(WORLD_NAMES))
            self.assertNotIn("phase", report["axes"])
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

    def test_13b_viewer_rejects_single_trajectory_procurement_nvariants_and_wrong_world_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # (a) A handoff bundle carrying only trajectory.csv must reject the world-file requirement
            single_src = root / "t39-single"
            ovine_partial_support(ROOT / "examples/ovine_partial_support_fixture.json", single_src)
            single_rec = json.loads((single_src / "receipt.json").read_text(encoding="utf-8"))
            single_rec["bundle_kind"] = RESULT_KIND
            single_rec["metadata"]["procurement_authorized"] = False
            (single_src / "receipt.json").write_bytes(json_bytes(single_rec))
            with self.assertRaisesRegex(InputError, r"trajectory_\*\.csv"):
                publish_visualization(single_src, root / "t39-single-view")
            self.assertFalse((root / "t39-single-view").exists())

            src = root / "t39-src"
            ovine_handoff_compatibility(FIXTURE, src)
            for label, mut, pattern in (
                ("procurement_true", lambda m: m.__setitem__("procurement_authorized", True), "procurement_authorized"),
                ("missing_n_variants", lambda m: m.pop("n_variants", None), "n_variants"),
                ("n_variants_five", lambda m: m.__setitem__("n_variants", 5), "must be 4"),
            ):
                with self.subTest(tamper=label):
                    bad = root / f"bad-t39-{label}"
                    shutil.copytree(src, bad)
                    rec = json.loads((bad / "receipt.json").read_text(encoding="utf-8"))
                    mut(rec["metadata"])
                    (bad / "receipt.json").write_bytes(json_bytes(rec))
                    with self.assertRaisesRegex(InputError, pattern):
                        publish_visualization(bad, root / f"bad-t39-{label}-view")
                    self.assertFalse((root / f"bad-t39-{label}-view").exists())

            # (e) A wrong world filename must report the actual got-list
            wrong = root / "bad-t39-world-name"
            shutil.copytree(src, wrong)
            rec = json.loads((wrong / "receipt.json").read_text(encoding="utf-8"))
            rec["outputs"]["trajectory_staged.csv"] = rec["outputs"].pop("trajectory_late_change.csv")
            (wrong / "trajectory_late_change.csv").rename(wrong / "trajectory_staged.csv")
            (wrong / "receipt.json").write_bytes(json_bytes(rec))
            with self.assertRaisesRegex(
                InputError,
                r"Dimensional handoff bundle requires the four handoff world trajectories; got "
                r"\['abrupt_change', 'overshoot_settle', 'staged', 'staged_change'\]",
            ):
                publish_visualization(wrong, root / "bad-t39-world-name-view")
            self.assertFalse((root / "bad-t39-world-name-view").exists())

    def test_14_legacy_dimensionless_and_t36_t37_t38_visualizations_stay_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases = (
                ("t21", whole_path_twin, ROOT / "examples/whole_path_twin_fixture.json",
                 "97993f6fa2360f04b9ba31fce99a30929bdb8b66d66fa127a1af602cc2081cc2",
                 "f564e4f9bcc78e734e4b220f1417b0d53eb5d14495b529e2975494628501f02e"),
                ("t35", shunt_redistribution, ROOT / "examples/shunt_redistribution_fixture.json",
                 "fcd4d7ceb6a8fc3bd2a731f721cb63d4a4912a66f4fc80632873240688fc5ecd",
                 "b2a21b99dacd09f7c0c44a33f1a13575e6d85d9d5c92052094e100f4a562c9fc"),
                ("t36", ovine_partial_support, ROOT / "examples/ovine_partial_support_fixture.json",
                 "ade4911fd131b580b65f63677736cd4673234da0d11f1e5acf835df7adf3217a",
                 "41143adbd9fd56cd063d917a9353e3886b143e750a2fb1fd4c4a4d9a6c1aacc7"),
                ("t37", ovine_support_extensions, ROOT / "examples/ovine_support_extensions_fixture.json",
                 "b3f8eadb7a712c0e70c390686e531c66984a105ca49c6c14c260b16e0ae00a15",
                 "fe1f90a2d4e1ccd514b9a1e3f1eb0906ef8db0bba076eabc914350872af29c7d"),
                ("t38", ovine_observability, ROOT / "examples/ovine_observability_fixture.json",
                 "19e99d96a54ccc1160348b87393448c44eca135f2cc5078a23d8b885e69e418f",
                 "945381b95ccb85e06ae851039f7922a16a928fdc59cc39f13f54b04d8ad0d6b3"),
            )
            for label, producer, config, html_hash, svg_hash in cases:
                with self.subTest(case=label):
                    src, view = root / f"{label}-src", root / f"{label}-view"
                    producer(config, src)
                    publish_visualization(src, view)
                    self.assertTrue(verify_bundle(view, strict=True)["bytes_verified"])
                    self.assertEqual(sha256((view / "index.html").read_bytes()), html_hash)
                    self.assertEqual(sha256((view / "trajectory.svg").read_bytes()), svg_hash)

    def test_15_fail_closed_on_clinical_procurement_or_evidence_flags_or_bad_notice(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for field, bad_value in (
                ("clinical_setpoints", True),
                ("procurement_authorized", True),
                ("biological_measurements", True),
                ("physiologically_calibrated", True),
                ("human_gestation_prediction", True),
                ("fixture_notice", "clinical protocol"),
                ("species", "Homo sapiens"),
            ):
                with self.subTest(field=field):
                    config = self._base_config()
                    config[field] = bad_value
                    path = root / f"bad_{field}.json"
                    path.write_bytes(json_bytes(config))
                    out = root / f"out_{field}"
                    with self.assertRaises(InputError):
                        ovine_handoff_compatibility(path, out)
                    self.assertFalse(out.exists())

    def test_16_fail_closed_on_nonzero_base_perturbation_delta_or_shunt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = self._base_config()
            config["resistance_perturbation"]["delta_umbilical_resistance_mmHg_s_per_mL"] = 0.5
            path = root / "bad_delta.json"
            path.write_bytes(json_bytes(config))
            with self.assertRaisesRegex(InputError, "delta"):
                ovine_handoff_compatibility(path, root / "o1")
            config = self._base_config()
            config["fetal_shunt"]["shunt_fraction"] = 0.1
            path = root / "bad_shunt.json"
            path.write_bytes(json_bytes(config))
            with self.assertRaisesRegex(InputError, "shunt_fraction must be 0.0"):
                ovine_handoff_compatibility(path, root / "o2")

    def test_17_fail_closed_on_invalid_window_settle_and_seed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mutations = (
                ("start_ge_end", lambda c: c["handoff_experiment"].__setitem__("change_window_end_s", 15.0), "exceed"),
                ("end_at_duration", lambda c: c["handoff_experiment"].__setitem__("change_window_end_s", 60.0), "below duration_s"),
                ("settle_before_end", lambda c: c["handoff_experiment"].__setitem__("settle_time_s", 20.0), "settle_time_s"),
                ("settle_at_duration", lambda c: c["handoff_experiment"].__setitem__("settle_time_s", 60.0), "post-settle"),
                ("bad_seed", lambda c: c["handoff_experiment"].__setitem__("post_settle_seed_world", "late_change"), "post_settle_seed_world"),
                ("zero_increment", lambda c: c["handoff_experiment"].__setitem__("resistance_increment_mmHg_s_per_mL", 0.0), "increment"),
                ("one_substep", lambda c: c["handoff_experiment"].__setitem__("staged_substeps", 1), "staged_substeps"),
            )
            for label, mutate, pattern in mutations:
                with self.subTest(label=label):
                    config = self._base_config()
                    mutate(config)
                    path = root / f"{label}.json"
                    path.write_bytes(json_bytes(config))
                    with self.assertRaisesRegex(InputError, pattern):
                        ovine_handoff_compatibility(path, root / f"out_{label}")

    def test_18_fail_closed_on_bad_worlds_or_tolerance_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = self._base_config()
            config["handoff_experiment"]["worlds"] = list(reversed(WORLD_NAMES))
            path = root / "bad_worlds.json"
            path.write_bytes(json_bytes(config))
            with self.assertRaisesRegex(InputError, "worlds must be exactly"):
                ovine_handoff_compatibility(path, root / "o1")
            for label, mutate in (
                ("missing", lambda t: t.pop("min_effective_exchange_deficit_mL_per_s")),
                ("zero", lambda t: t.__setitem__("peak_arterial_pressure_excess_mmHg", 0.0)),
                ("extra", lambda t: t.__setitem__("other", 1.0)),
            ):
                with self.subTest(label=label):
                    config = self._base_config()
                    mutate(config["handoff_experiment"]["compatibility_tolerance"])
                    path = root / f"bad_tol_{label}.json"
                    path.write_bytes(json_bytes(config))
                    with self.assertRaisesRegex(InputError, "compatibility_tolerance"):
                        ovine_handoff_compatibility(path, root / f"out_tol_{label}")

    def test_19_exclusive_output_directory_prevents_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            with self.assertRaisesRegex(InputError, "already exists"):
                ovine_handoff_compatibility(FIXTURE, out)

    def test_20_rerun_bundle_rejects_tampered_metadata_nvariants_or_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            ovine_handoff_compatibility(FIXTURE, src)

            bad_meta = root / "bad-meta"
            shutil.copytree(src, bad_meta)
            record = json.loads((bad_meta / "receipt.json").read_text(encoding="utf-8"))
            record["metadata"]["procurement_authorized"] = True
            (bad_meta / "receipt.json").write_bytes(json_bytes(record))
            with self.assertRaisesRegex(InputError, "procurement_authorized"):
                rerun_bundle(bad_meta, root / "out-bad-meta")

            bad_nvar = root / "bad-nvar"
            shutil.copytree(src, bad_nvar)
            record = json.loads((bad_nvar / "receipt.json").read_text(encoding="utf-8"))
            record["metadata"]["n_variants"] = 3
            (bad_nvar / "receipt.json").write_bytes(json_bytes(record))
            with self.assertRaisesRegex(InputError, "n_variants"):
                rerun_bundle(bad_nvar, root / "out-bad-nvar")

            bad_traj = root / "bad-traj"
            shutil.copytree(src, bad_traj)
            (bad_traj / "trajectory_staged_change.csv").write_bytes(b"corrupted\n")
            with self.assertRaisesRegex(InputError, "strict verification"):
                rerun_bundle(bad_traj, root / "out-bad-traj")

    def test_21_schedule_resistance_is_right_continuous_and_world_specific(self):
        parameters, experiment = _parameters()
        base = parameters["hemodynamics"]["umbilical_resistance_mmHg_s_per_mL"]
        increment = experiment["resistance_increment_mmHg_s_per_mL"]
        start = experiment["change_window_start_s"]
        end = experiment["change_window_end_s"]
        final = base + increment
        self.assertEqual(start, 15.0)
        self.assertEqual(end, 35.0)
        self.assertEqual(increment, 12.0)
        for world in WORLD_NAMES:
            self.assertEqual(schedule_resistance(world, 0.0, parameters, experiment), base)
            self.assertEqual(schedule_resistance(world, start - 1e-9, parameters, experiment), base)
            self.assertEqual(schedule_resistance(world, end, parameters, experiment), final)
            self.assertEqual(schedule_resistance(world, 59.0, parameters, experiment), final)
        self.assertEqual(schedule_resistance("abrupt_change", start, parameters, experiment), final)
        self.assertEqual(schedule_resistance("late_change", start, parameters, experiment), base)
        self.assertEqual(schedule_resistance("late_change", end - 1e-9, parameters, experiment), base)
        self.assertEqual(schedule_resistance("overshoot_settle", start, parameters, experiment), base + 1.5 * increment)
        quarter = (end - start) / 4
        staged = [schedule_resistance("staged_change", start + quarter * k, parameters, experiment) for k in range(4)]
        self.assertEqual(staged, [base + increment * (k + 1) / 4 for k in range(4)])
        self.assertEqual(schedule_resistance("staged_change", start + quarter - 1e-9, parameters, experiment), staged[0])
        self.assertEqual(schedule_resistance("staged_change", start + quarter, parameters, experiment), staged[1])
        with self.assertRaisesRegex(InputError, "unknown handoff world"):
            schedule_resistance("nominal_support", start, parameters, experiment)

    def test_22_grids_pin_every_schedule_breakpoint_and_avoid_the_settle_duplicate(self):
        parameters, experiment = _parameters()
        handoff = _phase_one_grid(parameters, experiment)
        self.assertEqual(handoff[0], 0.0)
        self.assertEqual(handoff[-1], experiment["settle_time_s"])
        self.assertEqual(handoff, sorted(set(handoff)))
        for knot in (15.0, 20.0, 25.0, 30.0, 35.0, 38.0):
            self.assertIn(knot, handoff)
        self.assertLess(handoff.index(35.0), handoff.index(38.0))
        self.assertNotIn(40.0, handoff)
        post = _phase_two_grid(parameters, experiment)
        self.assertEqual(post[0], experiment["settle_time_s"])
        self.assertGreater(post[1], experiment["settle_time_s"])
        self.assertLessEqual(post[1], experiment["settle_time_s"] + parameters["output_step_s"])
        self.assertEqual(post[-1], parameters["duration_s"])
        self.assertEqual(post, sorted(set(post)))

    def test_23_registry_invariants_keep_t39_disjoint_from_dimensionless(self):
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertNotIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONAL_SOURCE_KINDS)
        self.assertNotIn(RESULT_KIND, SOURCE_KINDS)
        self.assertEqual(RERUN_ENTRY_POINTS[RESULT_KIND], "ovine-handoff-compatibility/1")
        self.assertEqual(
            DIMENSIONAL_KIND_DEFAULT_AXES[RESULT_KIND],
            ("time_s", "arterial_pressure_mmHg", "cerebral_do2_mL_per_s"),
        )
        self.assertEqual(DIMENSIONAL_AXIS_UNITS["arterial_pressure_mmHg"], "mmHg")
        self.assertEqual(DIMENSIONAL_AXIS_UNITS["cerebral_do2_mL_per_s"], "mL gas/s")

    def test_24_unverified_counterexample_sets_failed_status_and_replays_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for label, mutate in (
                ("threshold", lambda c: c["handoff_experiment"].__setitem__("separation_threshold", 0.9)),
                ("wide_tolerance", lambda c: c["handoff_experiment"]["compatibility_tolerance"].update(
                    {key: 1e5 for key in TOLERANCE_KEYS}
                )),
            ):
                with self.subTest(case=label):
                    config = self._base_config()
                    mutate(config)
                    path = root / f"{label}.json"
                    path.write_bytes(json_bytes(config))
                    out = root / f"out_{label}"
                    receipt = ovine_handoff_compatibility(path, out)
                    report = json.loads((out / "ovine_handoff_compatibility_report.json").read_text(encoding="utf-8"))
                    self.assertFalse(report["counterexample_verified"])
                    self.assertEqual(report["qualification_status"], "dimensional_software_checks_failed")
                    self.assertEqual(receipt["metadata"]["qualification_status"], "dimensional_software_checks_failed")
                    self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])
                    rerun = rerun_bundle(out, root / f"rerun_{label}")
                    self.assertEqual(rerun["reproduction_status"], "reproduced_exact")

    def test_25_report_limits_and_phase1_only_metric_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            report = json.loads((out / "ovine_handoff_compatibility_report.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(report["limits"]), 4)
            self.assertIn("never scientific validity", " ".join(report["limits"]))
            self.assertEqual(report["n_trajectory_columns"], len(DIMENSIONAL_AXIS_UNITS))
            self.assertEqual(report["trajectory_text_columns"], ["phase"])
            for world in WORLD_NAMES:
                self.assertEqual(
                    report["worlds"][world]["n_handoff_samples"] + report["worlds"][world]["n_post_settle_samples"],
                    26,
                )
            metrics = _read_csv_rows(out / "handoff_metrics.csv")
            for row in metrics:
                peak = float(row["peak_arterial_pressure_mmHg"])
                settle = float(row["settle_arterial_pressure_mmHg"])
                self.assertGreaterEqual(peak, settle)

    def test_26_base_config_is_a_valid_t37_config_with_nominal_delta_and_zero_shunt(self):
        parameters, experiment = _parameters()
        self.assertEqual(parameters["resistance_perturbation"]["delta_umbilical_resistance_mmHg_s_per_mL"], 0.0)
        self.assertEqual(parameters["fetal_shunt"]["shunt_fraction"], 0.0)
        self.assertEqual(parameters["duration_s"], 60.0)
        self.assertEqual(experiment["staged_substeps"], 4)
        self.assertEqual(experiment["post_settle_seed_world"], REFERENCE_WORLD)

    def test_27_phase_two_integrates_first_post_settle_interval_with_no_frozen_seam(self):
        parameters, experiment = _parameters()
        handoff_grid = _phase_one_grid(parameters, experiment)
        post_grid = _phase_two_grid(parameters, experiment)
        full_grid = handoff_grid + post_grid[1:]
        continuous = _integrate_phase(
            REFERENCE_WORLD, parameters, experiment, full_grid, _initial_state(parameters), "handoff", 100000
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            rows = _read_csv_rows(out / "trajectory_staged_change.csv")
            settle_rows = [row for row in rows if float(row["time_s"]) == 38.0]
            first_post_rows = [row for row in rows if float(row["time_s"]) == 40.5]
            self.assertEqual(len(settle_rows), 1)
            self.assertEqual(settle_rows[0]["phase"], "handoff")
            self.assertEqual(len(first_post_rows), 1)
            self.assertEqual(first_post_rows[0]["phase"], "post_settle")
            self.assertNotEqual(
                float(settle_rows[0]["arterial_volume_mL"]),
                float(first_post_rows[0]["arterial_volume_mL"]),
            )
            self.assertNotEqual(
                float(settle_rows[0]["arterial_pressure_mmHg"]),
                float(first_post_rows[0]["arterial_pressure_mmHg"]),
            )
            self.assertEqual(len(rows), len(continuous["rows"]))
            for actual, expected in zip(rows, continuous["rows"]):
                self.assertEqual(float(actual["time_s"]), expected["time_s"])
                for col in DIMENSIONAL_AXIS_UNITS:
                    self.assertEqual(float(actual[col]), expected[col], f"t={expected['time_s']} {col}")

    def test_28_phase_two_ledger_rows_record_rebased_drift_near_machine_precision(self):
        parameters, experiment = _parameters()
        handoff_grid = _phase_one_grid(parameters, experiment)
        post_grid = _phase_two_grid(parameters, experiment)
        phase1 = _integrate_phase(
            REFERENCE_WORLD, parameters, experiment, handoff_grid, _initial_state(parameters), "handoff", 100000
        )
        phase2 = _integrate_phase(
            REFERENCE_WORLD, parameters, experiment, post_grid, list(phase1["final_state"]), "post_settle", 100000
        )
        residual_keys = [k for k in phase2["ledger_rows"][0] if k.endswith("_residual_mL")]
        self.assertEqual(len(residual_keys), 7)
        for row in phase2["ledger_rows"]:
            for key in residual_keys:
                self.assertLessEqual(abs(row[key]), 1e-12, f"t={row['time_s']} {key}={row[key]}")

    def test_29_phase_seam_projection_delta_and_continuity_disclosure(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "t39"
            ovine_handoff_compatibility(FIXTURE, out)
            report = json.loads((out / "ovine_handoff_compatibility_report.json").read_text(encoding="utf-8"))
            staged = report["worlds"][REFERENCE_WORLD]
            self.assertIs(staged["end_to_end_continuous_trajectory"], True)
            self.assertEqual(set(staged["phase_seam_projection_delta"].keys()), set(PRIMARY_STATE_NAMES))
            for name in PRIMARY_STATE_NAMES:
                self.assertEqual(staged["phase_seam_projection_delta"][name], 0.0)
            for world in WORLD_NAMES[1:]:
                entry = report["worlds"][world]
                self.assertIs(entry["end_to_end_continuous_trajectory"], False)
                deltas = entry["phase_seam_projection_delta"]
                self.assertEqual(set(deltas.keys()), set(PRIMARY_STATE_NAMES))
                self.assertTrue(any(abs(val) > 0.0 for val in deltas.values()), world)
            self.assertTrue(report["exact_binary64_witnesses"]["post_settle_bulk_pairs_exact_zero"])
            self.assertEqual(report["exact_binary64_witnesses"]["post_settle_bulk_max_diff"], 0.0)

    def test_30_cumulative_cerebral_do2_exhibits_fourth_order_rk4_step_halving_convergence(self):
        parameters, experiment = _parameters()
        handoff_grid = _phase_one_grid(parameters, experiment)
        for world in WORLD_NAMES:
            with self.subTest(world=world):
                values = {}
                for sub in (2, 4, 8):
                    result = _integrate_phase(
                        world,
                        parameters,
                        experiment,
                        handoff_grid,
                        _initial_state(parameters),
                        "handoff",
                        100000,
                        substeps=sub,
                    )
                    values[sub] = result["cumulative_cerebral_do2_mL"]
                err_coarse = abs(values[2] - values[4])
                err_fine = abs(values[4] - values[8])
                self.assertGreater(err_coarse, 0.0)
                self.assertGreater(err_fine, 0.0)
                self.assertGreater(err_coarse / err_fine, 12.0)

    def test_31_float_drifted_output_knots_exact_staged_boundaries_and_phase_two_monotonicity(self):
        # Non-dyadic output_step_s=0.3 produces 6*0.3=1.7999999999999998 and 12*0.3=3.5999999999999996;
        # _phase_one_grid must snap near-knots and schedule_resistance must transition at exact 1.8 and 3.6.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = self._base_config()
            cfg["time"]["duration_s"] = 6.0
            cfg["time"]["output_step_s"] = 0.3
            cfg["handoff_experiment"]["change_window_start_s"] = 1.8
            cfg["handoff_experiment"]["change_window_end_s"] = 3.6
            cfg["handoff_experiment"]["settle_time_s"] = 4.5
            cfg["resistance_perturbation"]["start_s"] = 1.8
            cfg["resistance_perturbation"]["end_s"] = 3.6
            path = root / "knot03.json"
            path.write_bytes(json_bytes(cfg))
            out = root / "t39-knot03"
            ovine_handoff_compatibility(path, out)
            abrupt = _read_csv_rows(out / "trajectory_abrupt_change.csv")
            near18 = [
                (float(r["time_s"]), float(r["umbilical_resistance_mmHg_s_per_mL"]))
                for r in abrupt
                if 1.4 <= float(r["time_s"]) <= 2.2
            ]
            self.assertEqual(near18, [(1.5, 10.0), (1.8, 22.0), (2.1, 22.0)])
            overshoot = _read_csv_rows(out / "trajectory_overshoot_settle.csv")
            near36 = [
                (float(r["time_s"]), float(r["umbilical_resistance_mmHg_s_per_mL"]))
                for r in overshoot
                if 3.2 <= float(r["time_s"]) <= 4.0
            ]
            self.assertEqual(near36, [(3.3, 28.0), (3.6, 22.0), (3.9, 22.0)])
            self.assertTrue(verify_bundle(out, strict=True)["bytes_verified"])

        # Exact staged sub-window knots across all legal staged_substeps (2..32) must resolve to index k
        parameters, experiment = _parameters()
        base_ru = parameters["hemodynamics"]["umbilical_resistance_mmHg_s_per_mL"]
        inc = experiment["resistance_increment_mmHg_s_per_mL"]
        for sub in range(2, 33):
            exp_sub = {
                **experiment,
                "change_window_start_s": 0.1,
                "change_window_end_s": 0.7,
                "staged_substeps": sub,
                "settle_time_s": 0.9,
            }
            for idx in range(sub):
                knot = 0.1 + 0.6 * idx / sub
                self.assertEqual(
                    schedule_resistance("staged_change", knot, parameters, exp_sub),
                    base_ru + inc * (idx + 1) / sub,
                )

        # _phase_two_grid must stay strictly increasing even when settle + offset rounds onto duration_s
        dup_cfg = self._base_config()
        dup_cfg["time"]["duration_s"] = 38.002
        dup_cfg["time"]["output_step_s"] = 0.001
        dup_cfg["time"]["substeps_per_output"] = 1
        dup_cfg["resistance_perturbation"]["end_s"] = 35.0
        base_ext, exp_dup = _validate(dup_cfg)
        params_dup = ext_validate(base_ext)
        post = _phase_two_grid(params_dup, exp_dup)
        self.assertEqual(post, [38.0, 38.001, 38.002])
        self.assertTrue(all(b > a for a, b in zip(post, post[1:])))

    def test_32_fail_closed_on_sub_epsilon_knots_and_nonfinite_schedule_time(self):
        parameters, experiment = _parameters()
        for bad_time in (float("nan"), float("inf"), float("-inf"), -1e-6, True, False):
            with self.subTest(bad_time=bad_time), self.assertRaisesRegex(InputError, "time_s"):
                schedule_resistance("staged_change", bad_time, parameters, experiment)

        for label, mutate, pattern in (
            (
                "sub_epsilon_subwindow",
                lambda c: (
                    c["handoff_experiment"].__setitem__("change_window_start_s", 15.0),
                    c["handoff_experiment"].__setitem__("change_window_end_s", 15.0 + 3e-12),
                    c["handoff_experiment"].__setitem__("staged_substeps", 4),
                ),
                "sub-window",
            ),
            (
                "near_zero_start",
                lambda c: c["handoff_experiment"].__setitem__("change_window_start_s", 1e-13),
                "change_window_start_s",
            ),
            (
                "near_settle_end",
                lambda c: c["handoff_experiment"].__setitem__("settle_time_s", 35.0 + 1e-13),
                "settle_time_s",
            ),
        ):
            with self.subTest(case=label):
                cfg = self._base_config()
                mutate(cfg)
                with self.assertRaisesRegex(InputError, pattern):
                    _validate(cfg)


if __name__ == "__main__":
    unittest.main()
