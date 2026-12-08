"""Tests for dimensionless actuator-alarm confirmation & AR(1) persistence benchmark."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import math
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wombmodels.alarm_persistence import (
    CONFIRMATION_RUN_COLUMNS,
    CORRELATIONS,
    DEFAULT_REPLICATES,
    MAX_REPLICATES,
    OFFSET_DURATIONS,
    POLICIES,
    RESULT_KIND,
    SUMMARY_COLUMNS,
    benchmark_alarm_persistence,
    first_alarms,
    measure_alarms,
    meter_noise,
)
from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import (
    DIMENSIONAL_BUNDLE_KINDS,
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main
from wombmodels.exchange import NOTICE
from wombmodels.fault_benchmark import (
    CALIBRATION_CONTROLS,
    MAX_REPLICATES as FAULT_BENCHMARK_MAX_REPLICATES,
)
from wombmodels.reproduction import RERUN_ENTRY_POINTS, rerun_bundle

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "common_cause_fault_fixture.json"


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


class AlarmPersistenceBenchmarkTests(unittest.TestCase):
    def _base_config(self) -> dict:
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_first_alarms_distinguishes_combined_and_separate_confirmation_rules(self):
        # Sample 0.0: sensor only; Sample 0.5: actuator only -> current confirms at 0.5,
        # separate_two waits until actuator streak reaches 2 (1.0), separate_three at 3 (1.5).
        obs = [
            {"dimensionless_time": 0.0, "disagreement_triggered": True, "balance_triggered": False, "actuator_triggered": False},
            {"dimensionless_time": 0.5, "disagreement_triggered": False, "balance_triggered": False, "actuator_triggered": True},
            {"dimensionless_time": 1.0, "disagreement_triggered": False, "balance_triggered": False, "actuator_triggered": True},
            {"dimensionless_time": 1.5, "disagreement_triggered": False, "balance_triggered": False, "actuator_triggered": True},
        ]
        self.assertEqual(
            first_alarms(obs),
            {"current": 0.5, "separate_two": 1.0, "separate_three": 1.5},
        )

    def test_meter_noise_ar1_recursion_and_fail_closed_guards(self):
        innovations = [0.1, -0.2, 0.3]
        self.assertEqual(meter_noise(innovations, 0.0), innovations)
        rho = 0.5
        out = meter_noise(innovations, rho)
        scale = math.sqrt(1.0 - rho * rho)
        self.assertAlmostEqual(out[0], 0.1)
        self.assertAlmostEqual(out[1], 0.5 * 0.1 + scale * (-0.2))
        self.assertAlmostEqual(out[2], 0.5 * out[1] + scale * 0.3)

        with self.assertRaisesRegex(InputError, "at least one"):
            meter_noise([], 0.5)
        for bad_rho in (-0.1, 1.0, 1.2, float("nan"), True):
            with self.subTest(bad_rho=bad_rho), self.assertRaisesRegex(InputError, "correlation"):
                meter_noise(innovations, bad_rho)
        for bad_in in ([float("nan"), 0.1], [float("inf"), 0.1], [True, False]):
            with self.subTest(bad_in=bad_in), self.assertRaisesRegex(InputError, "innovation"):
                meter_noise(bad_in, 0.5)
        single_obs = [
            {"dimensionless_time": 0.0, "delivered_supplement": 0.0, "commanded_supplement": 0.0,
             "disagreement_triggered": False, "balance_triggered": False}
        ]
        with self.assertRaisesRegex(InputError, "length"):
            measure_alarms(single_obs, [0.0, 0.0], 0.1)
        for bad_noise, bad_thr in (
            ([float("nan")], 0.1),
            ([float("inf")], 0.1),
            ([True], 0.1),
            ([0.0], float("nan")),
            ([0.0], float("inf")),
            ([0.0], -0.01),
            ([0.0], True),
        ):
            with self.subTest(bad_noise=bad_noise, bad_thr=bad_thr), self.assertRaises(InputError):
                measure_alarms(single_obs, bad_noise, bad_thr)

    def test_default_12_replicates_deterministic_fit_structure_and_dimensionless_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "persist-12"
            receipt = benchmark_alarm_persistence(FIXTURE, out)
            self.assertEqual(receipt["bundle_kind"], RESULT_KIND)
            checked = verify_bundle(out, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["ancestry_resolved"], "no_parent_declared")
            self.assertIn("--replicates 12", checked["rerun_command"])

            expected_files = {
                "source_config.json",
                "persistence_plan.json",
                "confirmation_runs.csv",
                "persistence_summary.csv",
                "alarm_persistence_report.json",
                "REPORT.md",
                "reproduction_plan.json",
            }
            self.assertEqual(set(receipt["outputs"]), expected_files)
            self.assertEqual((out / "source_config.json").read_bytes(), FIXTURE.read_bytes())

            pplan = json.loads((out / "persistence_plan.json").read_bytes())
            self.assertEqual(pplan, {"schema_version": 1, "replicates": DEFAULT_REPLICATES})

            report = json.loads((out / "alarm_persistence_report.json").read_bytes())
            self.assertEqual(report["fixture_notice"], NOTICE)
            self.assertEqual(report["replicates"], DEFAULT_REPLICATES)
            self.assertEqual(report["variant"], "synthetic")
            self.assertIs(report["biological_measurements"], False)
            self.assertIs(report["physiologically_calibrated"], False)
            self.assertIs(report["human_gestation_prediction"], False)

            fit = report["fitted_policy"]
            self.assertEqual(fit["threshold_policy"], "separate_actuator")
            self.assertEqual(fit["sensor_threshold_multiplier"], 4)
            self.assertEqual(fit["actuator_threshold_multiplier"], 1)
            self.assertTrue(fit["calibration_target_met"])
            self.assertAlmostEqual(fit["disagreement_threshold"], 0.48)
            self.assertAlmostEqual(fit["balance_threshold"], 0.48)
            self.assertAlmostEqual(fit["actuator_threshold"], 0.10)

            # Verify disjoint seed blocks beyond fixture and fault_benchmark blocks
            fixture_seed = self._base_config()["monitor"]["seed"]
            fixture_streams = {fixture_seed + offset for offset in range(4)}
            cal_start = fit["calibration_seed_start"]
            cal_streams = {
                cal_start + 4 * i + ch
                for i in range(CALIBRATION_CONTROLS)
                for ch in range(4)
            }
            eval_start = report["evaluation_seed_start"]
            eval_streams = {
                eval_start + 4 * i + ch
                for i in range(DEFAULT_REPLICATES)
                for ch in range(4)
            }
            self.assertTrue(fixture_streams.isdisjoint(cal_streams))
            self.assertTrue(fixture_streams.isdisjoint(eval_streams))
            self.assertTrue(cal_streams.isdisjoint(eval_streams))
            self.assertGreaterEqual(
                eval_start,
                cal_start + 4 * (CALIBRATION_CONTROLS + 2 * FAULT_BENCHMARK_MAX_REPLICATES),
            )

            with (out / "confirmation_runs.csv").open(newline="", encoding="utf-8") as fh:
                self.assertEqual(csv.DictReader(fh).fieldnames, list(CONFIRMATION_RUN_COLUMNS))
            runs = _read_csv(out / "confirmation_runs.csv")
            self.assertEqual(len(runs), DEFAULT_REPLICATES * len(CORRELATIONS) * (1 + len(OFFSET_DURATIONS)))

            with (out / "persistence_summary.csv").open(newline="", encoding="utf-8") as fh:
                self.assertEqual(csv.DictReader(fh).fieldnames, list(SUMMARY_COLUMNS))
            summary = _read_csv(out / "persistence_summary.csv")
            self.assertEqual(len(summary), len(CORRELATIONS) * (1 + len(OFFSET_DURATIONS)) * len(POLICIES))

            # Verify before-end vs endpoint-inclusive separation on short 1.0 dimensionless offset
            rho0_dur1 = next(
                r for r in report["offset_detections_by_rho_and_duration"]
                if r["rho"] == 0.0 and r["offset_duration"] == 1.0
            )
            self.assertEqual(rho0_dur1["separate_two"]["before_end"], 12)
            self.assertEqual(rho0_dur1["separate_two"]["endpoint_inclusive"], 12)
            self.assertLess(
                rho0_dur1["separate_three"]["before_end"],
                rho0_dur1["separate_three"]["endpoint_inclusive"],
            )

            # Strictly dimensionless text check (no physical units leaked)
            md_text = (out / "REPORT.md").read_text(encoding="utf-8")
            for forbidden_unit in ("mmHg", "1.0 s", "0.5 s", "3.0 s", "mL/s", "minutes"):
                self.assertNotIn(forbidden_unit, md_text)

    def test_fail_closed_on_invalid_replicates_config_budget_and_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for bad_rep in (0, -1, MAX_REPLICATES + 1, True, False, "12"):
                with self.subTest(bad_rep=bad_rep), self.assertRaisesRegex(InputError, "replicates"):
                    benchmark_alarm_persistence(FIXTURE, root / f"bad-{bad_rep}", replicates=bad_rep)

            # Missing actuator_offset template
            cfg = self._base_config()
            cfg["fault_experiment"]["control_faults"] = [
                f for f in cfg["fault_experiment"]["control_faults"] if f["kind"] != "actuator_offset"
            ]
            no_offset = root / "no_offset.json"
            no_offset.write_bytes(json_bytes(cfg))
            with self.assertRaisesRegex(InputError, "actuator_offset"):
                benchmark_alarm_persistence(no_offset, root / "out-no-offset", replicates=1)
            self.assertFalse((root / "out-no-offset").exists())

            # confirmation_samples != 2
            cfg2 = self._base_config()
            cfg2["fault_experiment"]["confirmation_samples"] = 3
            bad_conf = root / "bad_conf.json"
            bad_conf.write_bytes(json_bytes(cfg2))
            with self.assertRaisesRegex(InputError, "confirmation_samples"):
                benchmark_alarm_persistence(bad_conf, root / "out-bad-conf", replicates=1)

            # Incompatible output_step
            cfg3 = self._base_config()
            cfg3["dimensionless_time"]["output_step"] = 0.3
            bad_step = root / "bad_step.json"
            bad_step.write_bytes(json_bytes(cfg3))
            with self.assertRaisesRegex(InputError, "output_step|grid"):
                benchmark_alarm_persistence(bad_step, root / "out-bad-step", replicates=1)

            # Work budget check executes before any ODE run
            with patch("wombmodels.alarm_persistence.MAX_PERSISTENCE_SUBSTEPS", 1000), \
                    patch("wombmodels.alarm_persistence._fault_run") as mock_run, \
                    self.assertRaisesRegex(InputError, "work budget"):
                benchmark_alarm_persistence(FIXTURE, root / "out-budget", replicates=1)
            mock_run.assert_not_called()
            self.assertFalse((root / "out-budget").exists())

            # Exclusive output directory prevents overwrite
            out = root / "once"
            benchmark_alarm_persistence(FIXTURE, out, replicates=1)
            with self.assertRaisesRegex(InputError, "already exists"):
                benchmark_alarm_persistence(FIXTURE, out, replicates=1)

    def test_cli_round_trip_fresh_and_relocated_exact_byte_rerun_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "ap-cli"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(["benchmark-alarm-persistence", "--config", str(FIXTURE), "--replicates", "1", "--out", str(src)]),
                    0,
                )
                self.assertEqual(main(["verify-bundle", "--bundle", str(src), "--strict"]), 0)

            fresh_out = root / "rerun-fresh"
            fresh = rerun_bundle(src, fresh_out)
            self.assertEqual(fresh["reproduction_status"], "reproduced_exact")
            self.assertEqual(fresh["entry_point"], "benchmark-alarm-persistence/1")
            self.assertTrue(verify_bundle(fresh_out, strict=True)["bytes_verified"])

            reloc = root / "moved" / "copied-ap"
            shutil.copytree(src, reloc)
            reloc_out = root / "rerun-reloc"
            reloc_rep = rerun_bundle(reloc, reloc_out)
            self.assertEqual(reloc_rep["reproduction_status"], "reproduced_exact")
            self.assertEqual(
                (fresh_out / "reproduction_report.json").read_bytes(),
                (reloc_out / "reproduction_report.json").read_bytes(),
            )
            self.assertEqual(
                (fresh_out / "receipt.json").read_bytes(),
                (reloc_out / "receipt.json").read_bytes(),
            )

            # Tamper 1a: receipt metadata replicates disagrees with reproduction_plan.json command
            bad_meta = root / "bad-meta"
            shutil.copytree(src, bad_meta)
            rec = json.loads((bad_meta / "receipt.json").read_text(encoding="utf-8"))
            rec["metadata"]["replicates"] = 2
            (bad_meta / "receipt.json").write_bytes(json_bytes(rec))
            with self.assertRaisesRegex(InputError, "fixed rerun contract|disagrees"):
                rerun_bundle(bad_meta, root / "out-bad-meta")

            # Tamper 1b: rehashed persistence_plan.json disagrees with receipt metadata replicates
            bad_plan = root / "bad-plan"
            shutil.copytree(src, bad_plan)
            new_plan = json_bytes({"schema_version": 1, "replicates": 2})
            (bad_plan / "persistence_plan.json").write_bytes(new_plan)
            rec = json.loads((bad_plan / "receipt.json").read_text(encoding="utf-8"))
            rec["outputs"]["persistence_plan.json"] = {
                "sha256": sha256(new_plan),
                "size_bytes": len(new_plan),
            }
            (bad_plan / "receipt.json").write_bytes(json_bytes(rec))
            with self.assertRaisesRegex(InputError, "disagrees"):
                rerun_bundle(bad_plan, root / "out-bad-plan")

            # Tamper 2: clinical/biological flag mutated in metadata
            bad_bio = root / "bad-bio"
            shutil.copytree(src, bad_bio)
            rec = json.loads((bad_bio / "receipt.json").read_text(encoding="utf-8"))
            rec["metadata"]["biological_measurements"] = True
            (bad_bio / "receipt.json").write_bytes(json_bytes(rec))
            with self.assertRaisesRegex(InputError, "biological_measurements"):
                rerun_bundle(bad_bio, root / "out-bad-bio")

            # Tamper 3: corrupted CSV fails strict verification inside rerun_bundle
            bad_csv = root / "bad-csv"
            shutil.copytree(src, bad_csv)
            (bad_csv / "confirmation_runs.csv").write_bytes(b"corrupted\n")
            with self.assertRaisesRegex(InputError, "strict verification"):
                rerun_bundle(bad_csv, root / "out-bad-csv")

    def test_non_dyadic_step_keeps_exact_grid_endpoints_and_joint_tamper_fails_reproduction(self):
        from wombmodels.numerics import output_times

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = self._base_config()
            cfg["dimensionless_time"]["output_step"] = 0.1
            cfg_path = root / "step01.json"
            cfg_path.write_bytes(json_bytes(cfg))
            out = root / "ap-step01"
            benchmark_alarm_persistence(cfg_path, out, replicates=4)
            grid_set = set(output_times(cfg["dimensionless_time"]["duration"], 0.1))
            runs = _read_csv(out / "confirmation_runs.csv")
            offset_rows = [r for r in runs if r["case"] == "offset"]
            self.assertEqual(len(offset_rows), 4 * len(CORRELATIONS) * len(OFFSET_DURATIONS))
            for row in offset_rows:
                self.assertIn(float(row["end"]), grid_set)
                self.assertIn(float(row["offset_duration"]), OFFSET_DURATIONS)

            # Jointly mutating persistence_plan.json + receipt.json + reproduction_plan.json
            # while keeping stale CSV outputs must report not_reproduced on rerun_bundle.
            src = root / "ap-src"
            benchmark_alarm_persistence(FIXTURE, src, replicates=1)
            jt = root / "joint-tamper"
            shutil.copytree(src, jt)
            new_plan = json_bytes({"schema_version": 1, "replicates": 2})
            (jt / "persistence_plan.json").write_bytes(new_plan)
            rec = json.loads((jt / "receipt.json").read_text(encoding="utf-8"))
            rec["metadata"]["replicates"] = 2
            rec["outputs"]["persistence_plan.json"] = {"sha256": sha256(new_plan), "size_bytes": len(new_plan)}
            rp = json.loads((jt / "reproduction_plan.json").read_text(encoding="utf-8"))
            rp["command"] = rp["command"].replace("--replicates 1", "--replicates 2")
            new_rp = json_bytes(rp)
            (jt / "reproduction_plan.json").write_bytes(new_rp)
            rec["outputs"]["reproduction_plan.json"] = {"sha256": sha256(new_rp), "size_bytes": len(new_rp)}
            (jt / "receipt.json").write_bytes(json_bytes(rec))
            rep = rerun_bundle(jt, root / "rerun-jt")
            self.assertEqual(rep["reproduction_status"], "not_reproduced")

    def test_registry_invariants(self):
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)
        self.assertNotIn(RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertEqual(RERUN_ENTRY_POINTS[RESULT_KIND], "benchmark-alarm-persistence/1")


if __name__ == "__main__":
    unittest.main()
