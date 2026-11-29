"""Tests for the synthetic habitat multi-channel support-stress matrix."""
from __future__ import annotations

import copy
import csv
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from wombmodels.artifacts import InputError, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.habitat_interface import (
    ATTENTION_FLAGS,
    BOUNDARIES,
    LIMITS,
    SUPPORT_FIELDS,
    habitat_interface,
)
from wombmodels.habitat_stress import (
    LEDGER_CHANNELS,
    RESULT_KIND,
    STATION_MULTIPLIER_LABEL,
    STATION_SCENARIOS,
    habitat_stress_matrix,
)

ROOT = Path(__file__).resolve().parents[1]
STRESS_FIXTURE = ROOT / "examples" / "habitat_multichannel_stress_fixture.json"
PINNED_INTERFACE_FIXTURE = ROOT / "examples" / "habitat_interface_fixture.json"
PINNED_INTERFACE_SHA256 = "d3e0efd49690f4012bc00a2fce4bbe63e0818ea7586f9ba1f44b351d786c5e0e"


def stress_document() -> dict:
    return json.loads(STRESS_FIXTURE.read_bytes())


def read_csv(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


def make_shared_bus_coupled_payload() -> dict:
    """Synthetic payload matching habitat-resource-sandbox --support-interface-source shared_bus_coupled."""
    return {
        "schema": "synthetic-habitat-support-interface-input/1",
        "source_schema": "synthetic-habitat-site-comparison/1",
        "days": 4,
        "duration_hours": 96,
        "oxygen_makeup_enabled": True,
        "sites": [
            {
                "scenario": "earth-underground",
                "support_interface": {
                    "service_fraction": 0.0,
                    "reserve_crossing": True,
                    "shortfall_ratio": 1.0,
                    "atmosphere_crossing": True,
                    "thermal_crossing": True,
                    "maintenance_crossing": True,
                },
                "autonomy": [],
                "occupancy": [],
            },
            {
                "scenario": "moon-subsurface",
                "support_interface": {
                    "service_fraction": 1.0 / 3.0,
                    "reserve_crossing": True,
                    "shortfall_ratio": 1.0,
                    "atmosphere_crossing": False,
                    "thermal_crossing": True,
                    "maintenance_crossing": True,
                },
                "autonomy": [],
                "occupancy": [],
            },
            {
                "scenario": "mars-subsurface",
                "support_interface": {
                    "service_fraction": 0.0,
                    "reserve_crossing": True,
                    "shortfall_ratio": 1.0,
                    "atmosphere_crossing": True,
                    "thermal_crossing": True,
                    "maintenance_crossing": True,
                },
                "autonomy": [],
                "occupancy": [],
            },
        ],
        "scope": {
            "status": "synthetic_support_interface_export",
            "note": (
                "Dimensionless support-interface bookkeeping derived from the opt-in "
                "shared-bus power-coupled autonomy and occupancy replay; not a habitat, "
                "life-support or occupancy analysis."
            ),
        },
    }


class HabitatStressMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.stress_out = cls.root / "stress-bundle"
        cls.iface_out = cls.root / "iface-bundle"
        cls.receipt = habitat_stress_matrix(STRESS_FIXTURE, cls.stress_out)
        cls.iface_receipt = habitat_interface(STRESS_FIXTURE, cls.iface_out)
        cls.summary = json.loads((cls.stress_out / "habitat_stress_summary.json").read_bytes())
        cls.site_rows = read_csv(cls.stress_out / "habitat_stress_sites.csv")
        cls.station_rows = read_csv(cls.stress_out / "habitat_stress_stations.csv")
        cls.document = stress_document()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_fixture_passes_both_habitat_interface_and_stress_matrix_with_strict_verification(self):
        stress_verify = verify_bundle(self.stress_out, strict=True)
        self.assertTrue(stress_verify["bytes_verified"], stress_verify["errors"])
        self.assertEqual(stress_verify["bundle_kind"], RESULT_KIND)
        self.assertEqual(stress_verify["ancestry_resolved"], "no_parent_declared")
        self.assertEqual(stress_verify["reproduction"], "not_attempted")
        self.assertEqual(stress_verify["inventory"]["undeclared_files"], [])

        iface_verify = verify_bundle(self.iface_out, strict=True)
        self.assertTrue(iface_verify["bytes_verified"], iface_verify["errors"])
        self.assertEqual(iface_verify["bundle_kind"], "dimensionless_habitat_support_interface")

        plan = json.loads((self.stress_out / "reproduction_plan.json").read_bytes())
        self.assertIn("habitat-stress-matrix", plan["command"])
        self.assertIn("input_interface.json", plan["inputs"])

        fixture_hash = sha256(STRESS_FIXTURE.read_bytes())
        self.assertEqual(self.receipt["input_sha256"], fixture_hash)
        self.assertEqual(self.receipt["outputs"]["input_interface.json"]["sha256"], fixture_hash)

    def test_every_channel_preserved_in_summary_csv_and_receipt(self):
        declared = {site["scenario"]: site["support_interface"]
                    for site in self.document["sites"]}
        by_site = {site["scenario"]: site for site in self.summary["sites"]}
        csv_by_site = {row["scenario"]: row for row in self.site_rows}
        receipt_meta = self.receipt["metadata"]

        self.assertEqual(list(self.summary["declared_support_channels"]), list(SUPPORT_FIELDS))
        self.assertEqual(list(self.summary["declared_failure_flags"]), list(ATTENTION_FLAGS))
        self.assertEqual(receipt_meta["preserved_support_channels"], list(SUPPORT_FIELDS))
        self.assertEqual(sorted(declared), sorted(by_site))
        self.assertEqual(sorted(declared), sorted(csv_by_site))
        self.assertEqual(sorted(declared), sorted(receipt_meta["per_site_active_failure_channels"]))
        self.assertEqual(sorted(declared), sorted(receipt_meta["per_site_channel_values"]))

        for scenario, values in declared.items():
            with self.subTest(scenario=scenario):
                item = by_site[scenario]
                row = csv_by_site[scenario]
                r_values = receipt_meta["per_site_channel_values"][scenario]
                r_flags = receipt_meta["per_site_active_failure_channels"][scenario]

                expected_gap = 1.0 - values["service_fraction"]
                expected_flags = []
                if values["service_fraction"] < 1.0:
                    expected_flags.append("partial_service")
                if values["reserve_crossing"]:
                    expected_flags.append("reserve_crossing")
                if values["shortfall_ratio"] > 0.0:
                    expected_flags.append("shortfall")
                if values["atmosphere_crossing"]:
                    expected_flags.append("atmosphere_crossing")
                if values["thermal_crossing"]:
                    expected_flags.append("thermal_crossing")
                if values["maintenance_crossing"]:
                    expected_flags.append("maintenance_crossing")
                expected_ledger_count = sum(
                    1 for key in ("atmosphere_crossing", "thermal_crossing", "maintenance_crossing")
                    if values[key]
                )

                # Summary assertions
                for field in SUPPORT_FIELDS:
                    self.assertEqual(item[field], values[field])
                    self.assertEqual(item["channels"][field]["declared_value"], values[field])
                self.assertAlmostEqual(item["service_gap"], expected_gap, places=12)
                self.assertEqual(item["active_failure_channels"], expected_flags)
                self.assertEqual(item["active_failure_channel_count"], len(expected_flags))
                self.assertEqual(item["coincident_ledger_crossings"], expected_ledger_count)
                self.assertEqual(item["ledger_crossings"], {
                    "atmosphere": values["atmosphere_crossing"],
                    "thermal": values["thermal_crossing"],
                    "maintenance": values["maintenance_crossing"],
                })

                # CSV assertions
                self.assertAlmostEqual(float(row["service_fraction"]), values["service_fraction"], places=12)
                self.assertAlmostEqual(float(row["service_gap"]), expected_gap, places=12)
                self.assertEqual(row["reserve_crossing"], str(values["reserve_crossing"]))
                self.assertAlmostEqual(float(row["shortfall_ratio"]), values["shortfall_ratio"], places=12)
                self.assertEqual(row["atmosphere_crossing"], str(values["atmosphere_crossing"]))
                self.assertEqual(row["thermal_crossing"], str(values["thermal_crossing"]))
                self.assertEqual(row["maintenance_crossing"], str(values["maintenance_crossing"]))
                self.assertEqual(int(row["active_failure_channel_count"]), len(expected_flags))
                self.assertEqual(int(row["coincident_ledger_crossings"]), expected_ledger_count)
                csv_flags = [f for f in row["active_failure_channels"].split(";") if f]
                self.assertEqual(csv_flags, expected_flags)

                # Receipt assertions
                self.assertEqual(r_flags, expected_flags)
                for field in SUPPORT_FIELDS:
                    self.assertEqual(r_values[field], values[field])
                self.assertAlmostEqual(r_values["service_gap"], expected_gap, places=12)
                self.assertEqual(r_values["active_failure_channel_count"], len(expected_flags))
                self.assertEqual(r_values["coincident_ledger_crossings"], expected_ledger_count)

    def test_fixture_covers_nominal_single_degraded_dual_and_all_channel_stress(self):
        by_site = {site["scenario"]: site for site in self.summary["sites"]}

        nominal = by_site["earth-underground-nominal"]
        self.assertEqual(nominal["support_state"], "nominal")
        self.assertEqual(nominal["active_failure_channel_count"], 0)
        self.assertEqual(nominal["coincident_ledger_crossings"], 0)
        self.assertEqual(nominal["active_failure_channels"], [])

        thermal_only = by_site["earth-underground-thermal-only"]
        self.assertEqual(thermal_only["support_state"], "ledger_crossing")
        self.assertEqual(thermal_only["active_failure_channel_count"], 1)
        self.assertEqual(thermal_only["coincident_ledger_crossings"], 1)
        self.assertEqual(thermal_only["active_failure_channels"], ["thermal_crossing"])

        degraded = by_site["moon-subsurface-service-degraded"]
        self.assertEqual(degraded["support_state"], "service_degraded")
        self.assertEqual(degraded["active_failure_channel_count"], 2)
        self.assertEqual(degraded["coincident_ledger_crossings"], 1)
        self.assertEqual(degraded["active_failure_channels"],
                         ["partial_service", "maintenance_crossing"])

        dual = by_site["moon-subsurface-dual-channel"]
        self.assertEqual(dual["support_state"], "shortfall")
        self.assertEqual(dual["active_failure_channel_count"], 5)
        self.assertEqual(dual["coincident_ledger_crossings"], 2)
        self.assertEqual(dual["active_failure_channels"], [
            "partial_service", "reserve_crossing", "shortfall",
            "thermal_crossing", "maintenance_crossing",
        ])

        mars = by_site["mars-subsurface-multichannel-stress"]
        self.assertEqual(mars["support_state"], "shortfall")
        self.assertEqual(mars["active_failure_channel_count"], 6)
        self.assertEqual(mars["coincident_ledger_crossings"], 3)
        self.assertEqual(mars["active_failure_channels"], list(ATTENTION_FLAGS))

        agg = self.summary["aggregate"]
        self.assertEqual(agg["n_sites"], 5)
        self.assertEqual(agg["n_nominal_sites"], 1)
        self.assertEqual(agg["n_single_channel_failure_sites"], 1)
        self.assertEqual(agg["n_multichannel_failure_sites"], 3)
        self.assertEqual(agg["n_all_ledger_channels_crossed_sites"], 1)
        self.assertEqual(agg["max_active_failure_channel_count"], 6)
        self.assertEqual(agg["max_coincident_ledger_crossings"], len(LEDGER_CHANNELS))
        self.assertEqual(agg["active_failure_sites_by_channel"], {
            "partial_service": 3,
            "reserve_crossing": 2,
            "shortfall": 2,
            "atmosphere_crossing": 1,
            "thermal_crossing": 3,
            "maintenance_crossing": 3,
        })
        self.assertEqual(self.receipt["metadata"]["active_failure_sites_by_channel"],
                         agg["active_failure_sites_by_channel"])

    def test_station_contention_bookkeeping_1x_and_4x_arithmetic_and_labels(self):
        self.assertEqual(len(self.station_rows), len(self.summary["sites"]) * len(STATION_SCENARIOS))
        csv_index = {(row["scenario"], row["station_scenario"]): row for row in self.station_rows}

        for site in self.summary["sites"]:
            scenarios = {entry["station_scenario"]: entry
                         for entry in site["station_contention_scenarios"]}
            self.assertEqual(set(scenarios), {"single_station_1x", "shared_station_4x"})
            for name, count in STATION_SCENARIOS:
                entry = scenarios[name]
                row = csv_index[(site["scenario"], name)]
                self.assertEqual(entry["bookkeeping_scope"], STATION_MULTIPLIER_LABEL)
                self.assertTrue(entry["not_gestational_or_clinical"])
                self.assertEqual(row["bookkeeping_scope"], STATION_MULTIPLIER_LABEL)
                expected_gap = min(1.0, site["service_gap"] * count)
                expected_eff = max(0.0, 1.0 - expected_gap)
                expected_shortfall = min(1.0, site["shortfall_ratio"] * count)
                self.assertAlmostEqual(entry["scaled_service_gap"], expected_gap, places=12)
                self.assertAlmostEqual(entry["effective_service_fraction"], expected_eff, places=12)
                self.assertAlmostEqual(entry["scaled_shortfall_ratio"], expected_shortfall, places=12)
                self.assertEqual(entry["service_gap_saturated"], site["service_gap"] * count > 1.0)
                self.assertEqual(entry["shortfall_ratio_saturated"], site["shortfall_ratio"] * count > 1.0)
                self.assertAlmostEqual(float(row["scaled_service_gap"]), expected_gap, places=12)
                self.assertAlmostEqual(float(row["effective_service_fraction"]), expected_eff, places=12)
                self.assertAlmostEqual(float(row["scaled_shortfall_ratio"]), expected_shortfall, places=12)

        # Spot-check exact 4x contention values across unsaturated and saturated sites.
        by_site = {site["scenario"]: site for site in self.summary["sites"]}
        degraded_4x = next(e for e in by_site["moon-subsurface-service-degraded"]["station_contention_scenarios"]
                           if e["station_scenario"] == "shared_station_4x")
        self.assertAlmostEqual(degraded_4x["scaled_service_gap"], 0.5)
        self.assertAlmostEqual(degraded_4x["effective_service_fraction"], 0.5)
        self.assertFalse(degraded_4x["service_gap_saturated"])

        dual_4x = next(e for e in by_site["moon-subsurface-dual-channel"]["station_contention_scenarios"]
                       if e["station_scenario"] == "shared_station_4x")
        self.assertAlmostEqual(dual_4x["scaled_service_gap"], 1.0)
        self.assertAlmostEqual(dual_4x["effective_service_fraction"], 0.0)
        self.assertTrue(dual_4x["service_gap_saturated"])
        self.assertAlmostEqual(dual_4x["scaled_shortfall_ratio"], 0.5)
        self.assertFalse(dual_4x["shortfall_ratio_saturated"])

        mars_4x = next(e for e in by_site["mars-subsurface-multichannel-stress"]["station_contention_scenarios"]
                       if e["station_scenario"] == "shared_station_4x")
        self.assertAlmostEqual(mars_4x["scaled_service_gap"], 1.0)
        self.assertAlmostEqual(mars_4x["effective_service_fraction"], 0.0)
        self.assertTrue(mars_4x["service_gap_saturated"])
        self.assertAlmostEqual(mars_4x["scaled_shortfall_ratio"], 1.0)
        self.assertTrue(mars_4x["shortfall_ratio_saturated"])

    def test_boundaries_limits_and_non_scoring_guarantees_preserved(self):
        for item in BOUNDARIES:
            self.assertIn(item, self.summary["boundaries"])
        for item in LIMITS:
            self.assertIn(item, self.summary["limits"])
        self.assertIs(self.summary["readiness_or_safety_score_emitted"], False)
        self.assertEqual(self.summary["bookkeeping_scope"], STATION_MULTIPLIER_LABEL)
        self.assertTrue(self.summary["station_contention_contract"]["not_gestational_or_clinical"])
        self.assertTrue(
            self.summary["station_contention_contract"]["not_a_physical_capacity_or_safety_model"])
        for key in (
            "biological_measurements",
            "physiologically_calibrated",
            "human_gestation_prediction",
            "life_support_validation",
            "culture_chamber_specification",
            "real_habitat_coupling",
            "readiness_or_safety_score_emitted",
        ):
            self.assertIs(self.receipt["metadata"][key], False)
        report_md = (self.stress_out / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn("dimensionless_bookkeeping_only", report_md)
        self.assertIn("no readiness, safety or clinical score", report_md)

    def test_second_run_is_byte_identical_and_relocated_bundle_verifies(self):
        second = self.root / "second-stress"
        habitat_stress_matrix(STRESS_FIXTURE, second)
        first_names = sorted(p.name for p in self.stress_out.iterdir())
        second_names = sorted(p.name for p in second.iterdir())
        self.assertEqual(first_names, second_names)
        for name in first_names:
            self.assertEqual(
                (self.stress_out / name).read_bytes(),
                (second / name).read_bytes(),
                name,
            )
        moved = self.root / "relocated" / "moved-stress"
        moved.parent.mkdir()
        shutil.copytree(second, moved)
        shutil.rmtree(second)
        checked = verify_bundle(moved, strict=True)
        self.assertTrue(checked["bytes_verified"], checked["errors"])
        self.assertNotIn(str(self.root), (moved / "reproduction_plan.json").read_text(encoding="utf-8"))

    def test_pinned_habitat_interface_fixture_untouched_and_outputs_unchanged(self):
        self.assertEqual(sha256(PINNED_INTERFACE_FIXTURE.read_bytes()), PINNED_INTERFACE_SHA256)
        first = self.root / "pinned-iface-1"
        second = self.root / "pinned-iface-2"
        r1 = habitat_interface(PINNED_INTERFACE_FIXTURE, first)
        r2 = habitat_interface(PINNED_INTERFACE_FIXTURE, second)
        v1 = verify_bundle(first, strict=True)
        self.assertTrue(v1["bytes_verified"], v1["errors"])
        self.assertEqual(r1["bundle_kind"], "dimensionless_habitat_support_interface")
        self.assertEqual(r1["input_sha256"], PINNED_INTERFACE_SHA256)
        self.assertEqual(
            sorted(p.name for p in first.iterdir()),
            [
                "REPORT.md",
                "input_interface.json",
                "receipt.json",
                "reproduction_plan.json",
                "support_interface_sites.csv",
                "support_interface_summary.json",
            ],
        )
        for name in sorted(p.name for p in first.iterdir()):
            self.assertEqual((first / name).read_bytes(), (second / name).read_bytes(), name)
        summary = json.loads((first / "support_interface_summary.json").read_bytes())
        self.assertEqual(summary["aggregate"]["n_sites"], 3)
        self.assertEqual([s["scenario"] for s in summary["sites"]],
                         ["site_alpha", "site_beta", "site_gamma"])

    def test_shared_bus_coupled_shaped_payload_accepted_cleanly(self):
        payload = make_shared_bus_coupled_payload()
        source = self.root / "shared-bus-coupled.json"
        source.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        out_stress = self.root / "coupled-stress"
        out_iface = self.root / "coupled-iface"

        receipt_stress = habitat_stress_matrix(source, out_stress)
        receipt_iface = habitat_interface(source, out_iface)
        self.assertTrue(verify_bundle(out_stress, strict=True)["bytes_verified"])
        self.assertTrue(verify_bundle(out_iface, strict=True)["bytes_verified"])
        self.assertEqual(receipt_stress["input_sha256"], sha256(source.read_bytes()))
        self.assertEqual(receipt_iface["input_sha256"], sha256(source.read_bytes()))

        summary = json.loads((out_stress / "habitat_stress_summary.json").read_bytes())
        self.assertIn("shared-bus", summary["source_context"]["scope_note"])
        by_site = {site["scenario"]: site for site in summary["sites"]}
        self.assertEqual(by_site["earth-underground"]["active_failure_channel_count"], 6)
        self.assertEqual(by_site["earth-underground"]["coincident_ledger_crossings"], 3)
        self.assertEqual(by_site["moon-subsurface"]["active_failure_channel_count"], 5)
        self.assertEqual(by_site["moon-subsurface"]["coincident_ledger_crossings"], 2)
        self.assertFalse(by_site["moon-subsurface"]["atmosphere_crossing"])
        self.assertAlmostEqual(by_site["moon-subsurface"]["service_gap"], 2.0 / 3.0, places=12)
        self.assertEqual(by_site["mars-subsurface"]["active_failure_channel_count"], 6)
        self.assertEqual(by_site["mars-subsurface"]["coincident_ledger_crossings"], 3)

        # Receipt preserves per-site active channels for every coupled site.
        self.assertEqual(
            receipt_stress["metadata"]["per_site_active_failure_channels"]["moon-subsurface"],
            [
                "partial_service",
                "reserve_crossing",
                "shortfall",
                "thermal_crossing",
                "maintenance_crossing",
            ],
        )


class HabitatStressValidationAndCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.counter = 0

    def next_output(self) -> Path:
        self.counter += 1
        return self.root / f"out-{self.counter}"

    def write(self, document: dict, name: str = "input.json") -> Path:
        path = self.root / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def assert_rejected(self, path: Path, message: str):
        output = self.next_output()
        with self.assertRaises(InputError) as caught:
            habitat_stress_matrix(path, output)
        self.assertIn(message, str(caught.exception))
        self.assertFalse(output.exists())

    def test_symlink_directory_and_oversize_inputs_rejected(self):
        self.assert_rejected(self.root, "must be a regular file")
        link = self.root / "link.json"
        try:
            link.symlink_to(STRESS_FIXTURE)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        self.assert_rejected(link, "not a symlink")

        oversize = self.root / "oversize.json"
        oversize.write_bytes(b"{}" + b" " * 128)
        with patch("wombmodels.habitat_interface.MAX_INTERFACE_BYTES", 64):
            self.assert_rejected(oversize, "exceeds the 64 byte limit")

    def test_malformed_json_schema_and_field_bounds_rejected(self):
        missing_schema = stress_document()
        del missing_schema["schema"]
        self.assert_rejected(self.write(missing_schema, "missing.json"), "must declare schema")

        bad_schema = stress_document()
        bad_schema["schema"] = "wrong-schema/1"
        self.assert_rejected(self.write(bad_schema, "wrong.json"), "schema must be")

        bad_fraction = stress_document()
        bad_fraction["sites"][0]["support_interface"]["service_fraction"] = 1.25
        self.assert_rejected(self.write(bad_fraction, "fraction.json"), "must lie in [0.0, 1.0]")

        bad_bool = stress_document()
        bad_bool["sites"][0]["support_interface"]["thermal_crossing"] = 1
        self.assert_rejected(self.write(bad_bool, "bool.json"), "must be boolean")

        extra_field = stress_document()
        extra_field["sites"][0]["support_interface"]["readiness_score"] = 0.9
        self.assert_rejected(self.write(extra_field, "extra.json"), "must contain exactly")

        nonfinite = self.root / "nonfinite.json"
        nonfinite.write_text(
            STRESS_FIXTURE.read_text(encoding="utf-8").replace(
                '"service_fraction": 1.0', '"service_fraction": NaN', 1
            ),
            encoding="utf-8",
        )
        self.assert_rejected(nonfinite, "Nonfinite JSON number")

        duplicate = self.root / "duplicate.json"
        duplicate.write_text(
            STRESS_FIXTURE.read_text(encoding="utf-8").replace(
                '"service_fraction": 1.0',
                '"service_fraction": 1.0, "service_fraction": 1.0',
                1,
            ),
            encoding="utf-8",
        )
        self.assert_rejected(duplicate, "Duplicate JSON field")

    def test_exclusive_output_directory_enforced(self):
        output = self.root / "existing-bundle"
        habitat_stress_matrix(STRESS_FIXTURE, output)
        original_receipt = (output / "receipt.json").read_bytes()
        with self.assertRaisesRegex(InputError, "already exists"):
            habitat_stress_matrix(STRESS_FIXTURE, output)
        self.assertEqual((output / "receipt.json").read_bytes(), original_receipt)

    def test_cli_publishes_verifies_and_rejects_existing_or_malformed(self):
        output = self.root / "cli-bundle"
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = main(["habitat-stress-matrix", str(STRESS_FIXTURE), "--out", str(output)])
        self.assertEqual(code, 0)
        cli_payload = json.loads(stdout.getvalue())
        self.assertEqual(cli_payload["bundle_kind"], RESULT_KIND)
        self.assertEqual(cli_payload["input_sha256"], sha256(STRESS_FIXTURE.read_bytes()))

        verify_out = io.StringIO()
        with redirect_stdout(verify_out):
            vcode = main(["verify-bundle", "--bundle", str(output), "--strict"])
        self.assertEqual(vcode, 0)
        self.assertTrue(json.loads(verify_out.getvalue())["bytes_verified"])

        # Existing output rejected with exit code 2
        with (redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit) as caught):
            main(["habitat-stress-matrix", str(STRESS_FIXTURE), "--out", str(output)])
        self.assertEqual(caught.exception.code, 2)

        # Malformed input rejected with exit code 2
        bad = self.root / "bad.json"
        bad.write_text("{}", encoding="utf-8")
        with (redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit) as caught):
            main(["habitat-stress-matrix", str(bad), "--out", str(self.root / "bad-out")])
        self.assertEqual(caught.exception.code, 2)
        self.assertFalse((self.root / "bad-out").exists())


if __name__ == "__main__":
    unittest.main()
