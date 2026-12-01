"""Farm-water site fixture: the farm withdrawal keeps its own row and clock.

The fixture is a synthetic support-interface input carrying a farm-withdrawal
site with declared water unmet/shortfall fields shaped like the habitat
farm-water handoff replay. The habitat interface and the multi-channel stress
matrix must keep the farm site as its own row, keep the farm minute clock and
the farm ledger out of the support summaries, and never sum values across
sites or join the farm ledger into a support quantity.
"""
from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.habitat_interface import habitat_interface
from wombmodels.habitat_stress import habitat_stress_matrix

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "habitat_farm_water_fixture.json"

FARM = "farm-withdrawal"
CORE = "habitat-core"
FARM_LEDGER_MARKERS = (
    "farm_replay_alternative",
    "internal_hydroponic_alternative",
    "unmet_withdrawal_l",
    "first_shortfall_minute",
    "reservoir_capacity_l",
    "receipts_l",
    "pending_transfer_l",
)
FARM_CLOCK_VALUES = ("36000", "33600")


def read_csv(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


class FarmWaterFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.iface_out = cls.root / "iface"
        cls.stress_out = cls.root / "stress"
        cls.iface_receipt = habitat_interface(FIXTURE, cls.iface_out)
        cls.stress_receipt = habitat_stress_matrix(FIXTURE, cls.stress_out)
        cls.iface_summary = json.loads(
            (cls.iface_out / "support_interface_summary.json").read_bytes())
        cls.stress_summary = json.loads(
            (cls.stress_out / "habitat_stress_summary.json").read_bytes())
        cls.iface_rows = {row["scenario"]: row for row in
                          read_csv(cls.iface_out / "support_interface_sites.csv")}
        cls.stress_rows = {row["scenario"]: row for row in
                           read_csv(cls.stress_out / "habitat_stress_sites.csv")}
        cls.station_rows = read_csv(cls.stress_out / "habitat_stress_stations.csv")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_farm_site_is_its_own_row_in_both_bundles(self):
        self.assertEqual(sorted(self.iface_rows), sorted([CORE, FARM]))
        farm = self.iface_rows[FARM]
        self.assertEqual(farm["service_fraction"], "0.75")
        self.assertEqual(farm["reserve_crossing"], "True")
        self.assertEqual(farm["shortfall_ratio"], "0.25")
        self.assertEqual(farm["support_state"], "shortfall")
        self.assertEqual(self.iface_rows[CORE]["support_state"], "nominal")
        self.assertEqual(sorted(self.stress_rows), sorted([CORE, FARM]))
        stress_farm = self.stress_rows[FARM]
        self.assertEqual(stress_farm["active_failure_channels"],
                         "partial_service;reserve_crossing;shortfall")
        self.assertEqual(stress_farm["active_failure_channel_count"], "3")
        self.assertEqual(self.stress_rows[CORE]["active_failure_channel_count"], "0")
        # The farm station contention rows keep the farm scenario name and its
        # own declared baseline; the two sites are never merged into one row.
        farm_stations = [row for row in self.station_rows
                         if row["scenario"] == FARM]
        core_stations = [row for row in self.station_rows
                         if row["scenario"] == CORE]
        self.assertEqual(len(farm_stations), 2)
        self.assertEqual(len(core_stations), 2)
        for row in farm_stations:
            self.assertEqual(row["baseline_service_fraction"], "0.75")
            self.assertEqual(row["baseline_shortfall_ratio"], "0.25")
        for row in core_stations:
            self.assertEqual(row["baseline_service_fraction"], "1.0")

    def test_farm_water_ledger_is_never_joined_into_support_outputs(self):
        # The exact input bytes are preserved, so the farm ledger stays in its
        # own document; every generated support file stays free of it.
        self.assertEqual((self.iface_out / "input_interface.json").read_bytes(),
                         FIXTURE.read_bytes())
        self.assertEqual((self.stress_out / "input_interface.json").read_bytes(),
                         FIXTURE.read_bytes())
        generated = [
            self.iface_out / "support_interface_summary.json",
            self.iface_out / "support_interface_sites.csv",
            self.iface_out / "REPORT.md",
            self.stress_out / "habitat_stress_summary.json",
            self.stress_out / "habitat_stress_sites.csv",
            self.stress_out / "habitat_stress_stations.csv",
            self.stress_out / "REPORT.md",
        ]
        for path in generated:
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=path.name):
                for marker in FARM_LEDGER_MARKERS:
                    self.assertNotIn(marker, text)
                for clock in FARM_CLOCK_VALUES:
                    self.assertNotIn(clock, text)
        # The declared farm ledger is present in the fixture itself.
        fixture_text = FIXTURE.read_text(encoding="utf-8")
        self.assertIn('"first_shortfall_minute": 36000', fixture_text)
        self.assertIn('"unmet_withdrawal_l": 12.0', fixture_text)

    def test_aggregate_never_sums_across_sites(self):
        aggregate = self.iface_summary["aggregate"]
        self.assertEqual(aggregate["n_sites"], 2)
        self.assertEqual(aggregate["mean_service_fraction"], 0.875)
        self.assertEqual(aggregate["min_service_fraction"], 0.75)
        self.assertEqual(aggregate["max_shortfall_ratio"], 0.25)
        self.assertEqual(aggregate["n_shortfall_sites"], 1)
        self.assertEqual(aggregate["any_reserve_crossing"], True)
        stress_aggregate = self.stress_summary["aggregate"]
        self.assertEqual(stress_aggregate["n_sites"], 2)
        self.assertEqual(stress_aggregate["mean_service_fraction"], 0.875)
        self.assertEqual(stress_aggregate["max_service_gap"], 0.25)
        self.assertEqual(stress_aggregate["n_nominal_sites"], 1)
        self.assertEqual(stress_aggregate["n_single_channel_failure_sites"], 0)
        self.assertEqual(stress_aggregate["n_multichannel_failure_sites"], 1)
        # No site-level quantity is a sum over both sites.
        for key, value in stress_aggregate.items():
            if isinstance(value, float) and key.startswith(("mean_", "max_", "min_")):
                with self.subTest(key=key):
                    self.assertLessEqual(value, 1.0)

    def test_farm_water_clock_stays_declared_in_the_input_only(self):
        # The fixture mirrors the farm-water handoff shape at document level.
        document = json.loads(FIXTURE.read_bytes())
        handoff = document["farm_water_handoff"]
        self.assertEqual(handoff["schema"], "synthetic-farm-water-handoff/1")
        self.assertEqual(handoff["reservoir_capacity_l"], 30.0)
        self.assertIsNone(handoff["report_sha256"])
        # The farm withdrawal case carries declared water unmet/shortfall fields.
        farm = [site for site in document["sites"] if site["scenario"] == FARM][0]
        self.assertEqual(farm["autonomy"][0]["unmet"]["water_l"], 120.0)
        self.assertEqual(farm["autonomy"][0]["first_shortfall_resources"], ["water_l"])
        self.assertEqual(farm["occupancy"][0]["farm_replay_alternative"]
                         ["first_shortfall_minute"], 36000)
        self.assertEqual(farm["occupancy"][0]["farm_replay_alternative"]
                         ["unmet_withdrawal_l"], 12.0)
        # The support summaries never convert or restate that clock.
        for path in (self.iface_out / "REPORT.md", self.stress_out / "REPORT.md"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("minute", text.lower())

    def test_farm_fixture_bundles_verify_strictly(self):
        iface_report = verify_bundle(self.iface_out, strict=True)
        self.assertTrue(iface_report["bytes_verified"], iface_report["errors"])
        self.assertEqual(iface_report["bundle_kind"],
                         "dimensionless_habitat_support_interface")
        stress_report = verify_bundle(self.stress_out, strict=True)
        self.assertTrue(stress_report["bytes_verified"], stress_report["errors"])
        self.assertEqual(stress_report["bundle_kind"],
                         "dimensionless_habitat_multichannel_stress")
        fixture_hash = sha256(FIXTURE.read_bytes())
        self.assertEqual(self.iface_receipt["input_sha256"], fixture_hash)
        self.assertEqual(self.stress_receipt["input_sha256"], fixture_hash)

    def test_second_runs_are_byte_identical(self):
        second_iface = self.root / "iface-second"
        second_stress = self.root / "stress-second"
        habitat_interface(FIXTURE, second_iface)
        habitat_stress_matrix(FIXTURE, second_stress)
        for first, second in ((self.iface_out, second_iface),
                              (self.stress_out, second_stress)):
            names = sorted(path.name for path in first.iterdir())
            self.assertEqual(names, sorted(path.name for path in second.iterdir()))
            for name in names:
                self.assertEqual((first / name).read_bytes(),
                                 (second / name).read_bytes(), name)


if __name__ == "__main__":
    unittest.main()
