"""Regression tests for the additive missing-channel and per-channel uncertainty case.

When a support channel input is absent the receipt must carry an explicit missing
marker per channel, distinct from zero or degraded; each present channel's declared
uncertainty must survive; and a missing channel is never imputed. The existing
fixtures' bundles must stay byte-identical.
"""
from __future__ import annotations

import csv
import io
import json
import platform
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main
from wombmodels.habitat_duty_sweep import habitat_duty_sweep
from wombmodels.habitat_interface import (
    MISSING_CHANNEL_LIMIT,
    MISSING_CHANNEL_STATE,
    SUPPORT_FIELDS,
    habitat_interface,
)
from wombmodels.habitat_stress import (
    ATTENTION_FLAGS,
    MISSING_CHANNEL_STRESS_LIMIT,
    habitat_stress_matrix,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
MISSING_FIXTURE = EXAMPLES / "habitat_multichannel_missing_channel_fixture.json"
INTERFACE_FIXTURE = EXAMPLES / "habitat_interface_fixture.json"
STRESS_FIXTURE = EXAMPLES / "habitat_multichannel_stress_fixture.json"

ALL_CHANNELS_MISSING = "mars-subsurface-missing-all-channels"
ALL_CHANNEL_FAILURE = "mars-subsurface-all-channel-failure"
MISSING_THERMAL = "moon-subsurface-missing-thermal"
NOMINAL_UNCERTAINTY = "earth-underground-nominal-uncertainty"

PINNED_EXISTING_OUTPUTS = {
    ("interface", "habitat_interface_fixture.json"): {
        "REPORT.md": "234344e9759f9730119db782496892aec47fd405003c0ef4d85ab506480e5e03",
        "reproduction_plan.json": "84e7f9a93e4b4a34c3faeb4416f38bf3b2da10650cb5a7afad7b98919234adb2",
        "support_interface_sites.csv": "9fcce82e9a0b07b99e53e0a0e0beaa2826376e58b6506469f1a75bd6824e0e28",
        "support_interface_summary.json": "8505dbfcb382ec63e9308592eadc15a459a702daf2bf2b005bcd26ee18d1d3b7",
    },
    ("interface", "habitat_multichannel_stress_fixture.json"): {
        "REPORT.md": "afdbe318732b9552c03288813ef93f55904ca3a5bd706432514f03053c7588fc",
        "reproduction_plan.json": "84e7f9a93e4b4a34c3faeb4416f38bf3b2da10650cb5a7afad7b98919234adb2",
        "support_interface_sites.csv": "a4a8fd779ad2302660a968f190c5b6de47a5a10624f20d0b52c22242d2572919",
        "support_interface_summary.json": "bc51d0faa608fd470bd63f8bf2e2ab46690c6c4a4e5b6c25e5be8601e49d45ed",
    },
    ("stress", "habitat_interface_fixture.json"): {
        "REPORT.md": "46d2b5e200ce893852dfb2d83161eaff590788fd31d73fd921b4cd4b4b830281",
        "habitat_stress_sites.csv": "4e707a258b860aae93cdb37193999d62291601908993f03f55f6ac1faed5659d",
        "habitat_stress_stations.csv": "872f530af2867ec50e66d9674bd61e3b273b9c6b2e88e1c403290147af2f5e45",
        "habitat_stress_summary.json": "7a78e5a54c910e32a7b15d067dab9cfa6dcfcb8e1d2fcb001695a7e106b80f16",
        "reproduction_plan.json": "c8320614ec44db7294b5bc58ae2998219bd5346be3abe33c86566b70ed3d6317",
    },
    ("stress", "habitat_multichannel_stress_fixture.json"): {
        "REPORT.md": "14db87e3a5847d4d26c45e3c66133b4e3cee3b2d809df0053e53791becb4dd0b",
        "habitat_stress_sites.csv": "a62ec3a57c48b0dcb6d214218b906e55e59a7eb575c01230309240c29a5e48ad",
        "habitat_stress_stations.csv": "b657b6202507be188c627b7d68c177e4af4af4201fc9edcc5e424d8afa43ecf5",
        "habitat_stress_summary.json": "8474b59cf66f2a05051562e16c6dc282f8f1d389ef5e2ec9b8d03a8bb922108f",
        "reproduction_plan.json": "c8320614ec44db7294b5bc58ae2998219bd5346be3abe33c86566b70ed3d6317",
    },
    ("duty", "habitat_interface_fixture.json"): {
        "REPORT.md": "b8101ef413435c5fb2408e53dc2afe7cd512f43e0cbe98ec734c1611858648cd",
        "duty_sweep_cells.csv": "b4f1d6c8b4e2ec53bbe8b8b05143e4f0cd80b011183e28b2abd4d2ecccbb9e55",
        "duty_sweep_summary.json": "ba8f503bb094cdc10d69407b750d307e046932cbefbfa84fa59c29f77cc69b2a",
        "reproduction_plan.json": "5058f70e70f535d607a7b7465a5d91e4a6c02f0bc2078f79c0467b2ea1271d80",
    },
    ("duty", "habitat_multichannel_stress_fixture.json"): {
        "REPORT.md": "41b296586261f212aa19b9cf42b3747f85d703abc7ae5f63bb8d2d4c67c5a026",
        "duty_sweep_cells.csv": "2f024f710ca95d2a9b70d560bf7fc26b5513ab5237944afd14666577a2984dd8",
        "duty_sweep_summary.json": "01bdfab4244bd12395d9b0afbde8393e042bf1f5264cdb32b2604a008f9f8d76",
        "reproduction_plan.json": "5058f70e70f535d607a7b7465a5d91e4a6c02f0bc2078f79c0467b2ea1271d80",
    },
}

RUNNERS = {
    "interface": habitat_interface,
    "stress": habitat_stress_matrix,
    "duty": habitat_duty_sweep,
}


def fixture_document(path: Path = MISSING_FIXTURE) -> dict:
    return json.loads(path.read_bytes())


def declared_uncertainty(document: dict) -> dict:
    return {site["scenario"]: site["support_interface"].get("channel_uncertainty", {})
            for site in document["sites"]}


def read_csv(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


class MissingChannelFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.iface_out = cls.root / "iface"
        cls.stress_out = cls.root / "stress"
        cls.iface_receipt = habitat_interface(MISSING_FIXTURE, cls.iface_out)
        cls.stress_receipt = habitat_stress_matrix(MISSING_FIXTURE, cls.stress_out)
        cls.iface_summary = json.loads(
            (cls.iface_out / "support_interface_summary.json").read_bytes())
        cls.stress_summary = json.loads(
            (cls.stress_out / "habitat_stress_summary.json").read_bytes())
        cls.iface_sites = {site["scenario"]: site for site in cls.iface_summary["sites"]}
        cls.stress_sites = {site["scenario"]: site for site in cls.stress_summary["sites"]}
        cls.document = fixture_document()
        cls.declared = declared_uncertainty(cls.document)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_missing_channel_marker_stays_missing_through_interface_and_stress_receipts(self):
        missing = self.stress_sites[ALL_CHANNELS_MISSING]
        self.assertEqual(missing["missing_channels"], list(SUPPORT_FIELDS))
        self.assertEqual(missing["support_state"], MISSING_CHANNEL_STATE)
        for channel in SUPPORT_FIELDS:
            with self.subTest(channel=channel):
                self.assertIsNone(missing[channel])
                self.assertIsNone(missing["channels"][channel]["declared_value"])
                self.assertEqual(missing["channels"][channel]["status"], "missing")
                self.assertIs(missing["channels"][channel]["missing"], True)
                self.assertIs(missing["channels"][channel]["active_failure"], False)
        self.assertEqual(missing["active_failure_channels"], [])
        self.assertEqual(missing["active_failure_channel_count"], 0)
        self.assertEqual(missing["coincident_ledger_crossings"], 0)
        self.assertIsNone(missing["service_gap"])
        self.assertEqual(missing["station_contention_scenarios"], [])
        self.assertEqual(missing["station_contention_not_computable"]["missing_channels"],
                         ["service_fraction", "shortfall_ratio"])

        thermal = self.stress_sites[MISSING_THERMAL]
        self.assertEqual(thermal["missing_channels"], ["thermal_crossing"])
        self.assertIsNone(thermal["thermal_crossing"])
        self.assertIs(thermal["channels"]["thermal_crossing"]["missing"], True)
        self.assertEqual(thermal["channels"]["thermal_crossing"]["status"], "missing")
        self.assertEqual(thermal["station_channels"]["ledger"], "missing")
        self.assertEqual(thermal["channels"]["service_fraction"]["declared_value"], 0.875)
        self.assertEqual(thermal["support_state"], MISSING_CHANNEL_STATE)

        iface_missing = self.iface_sites[ALL_CHANNELS_MISSING]
        self.assertEqual(iface_missing["missing_channels"], list(SUPPORT_FIELDS))
        self.assertEqual(iface_missing["support_state"], MISSING_CHANNEL_STATE)
        self.assertEqual(iface_missing["station_channels"], {
            "service": "missing", "reserve": "missing",
            "shortfall": "missing", "ledger": "missing"})
        self.assertNotIn("channel_uncertainty", iface_missing)

        # Receipt metadata carries the explicit per-channel markers.
        self.assertEqual(self.stress_receipt["metadata"]["per_site_missing_channels"], {
            MISSING_THERMAL: ["thermal_crossing"],
            ALL_CHANNELS_MISSING: list(SUPPORT_FIELDS),
        })
        self.assertEqual(
            self.stress_receipt["metadata"]["per_site_channel_status"][ALL_CHANNELS_MISSING],
            {channel: "missing" for channel in SUPPORT_FIELDS})
        self.assertEqual(
            self.stress_receipt["metadata"]["per_site_channel_status"][MISSING_THERMAL],
            {channel: ("missing" if channel == "thermal_crossing" else "declared")
             for channel in SUPPORT_FIELDS})
        self.assertEqual(self.stress_receipt["metadata"]["n_sites_with_missing_channels"], 2)
        self.assertEqual(self.stress_receipt["metadata"]["missing_channel_site_counts"],
                         self.stress_summary["aggregate"]["missing_channel_site_counts"])
        self.assertEqual(self.iface_receipt["metadata"]["per_site_missing_channels"],
                         self.stress_receipt["metadata"]["per_site_missing_channels"])
        for site in self.stress_summary["sites"]:
            if site["scenario"] in (MISSING_THERMAL, ALL_CHANNELS_MISSING):
                self.assertIsNone(self.stress_receipt["metadata"]
                                  ["per_site_channel_values"][site["scenario"]]
                                  [site["missing_channels"][0]])

        # CSV cells and REPORT.md render missing explicitly, not as zero/false.
        site_rows = {row["scenario"]: row for row in
                     read_csv(self.stress_out / "habitat_stress_sites.csv")}
        self.assertEqual(site_rows[ALL_CHANNELS_MISSING]["service_fraction"], "missing")
        self.assertEqual(site_rows[ALL_CHANNELS_MISSING]["reserve_crossing"], "missing")
        self.assertEqual(site_rows[MISSING_THERMAL]["thermal_crossing"], "missing")
        self.assertEqual(site_rows[MISSING_THERMAL]["maintenance_crossing"], "True")
        iface_rows = {row["scenario"]: row for row in
                      read_csv(self.iface_out / "support_interface_sites.csv")}
        self.assertEqual(iface_rows[MISSING_THERMAL]["thermal_crossing"], "missing")
        self.assertEqual(iface_rows[NOMINAL_UNCERTAINTY]["thermal_crossing"], "False")
        stress_report = (self.stress_out / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn(f"missing_channels=thermal_crossing", stress_report)
        self.assertIn(f"No station-contention rows for: {ALL_CHANNELS_MISSING}", stress_report)
        self.assertIn("a missing channel is never imputed as zero, false or degraded",
                      stress_report)

    def test_present_channel_uncertainty_preserved_and_never_extended_to_missing(self):
        self.assertEqual(self.stress_summary["aggregate"]["n_sites_with_missing_channels"], 2)
        for scenario, declared in self.declared.items():
            site = self.stress_sites[scenario]
            if declared:
                with self.subTest(scenario=scenario):
                    self.assertEqual(site["channel_uncertainty"], declared)
                    for channel, value in declared.items():
                        self.assertEqual(site["channels"][channel]["declared_uncertainty"],
                                         value)
                    missing = site.get("missing_channels", [])
                    for channel in missing:
                        self.assertNotIn("declared_uncertainty",
                                         site["channels"][channel])
                        self.assertNotIn(channel, site.get("channel_uncertainty", {}))
            else:
                self.assertNotIn("channel_uncertainty", site)

        receipt_uncertainty = self.stress_receipt["metadata"]["per_site_channel_uncertainty"]
        self.assertEqual(receipt_uncertainty,
                         {scenario: declared for scenario, declared in self.declared.items()
                          if declared})
        self.assertEqual(self.iface_receipt["metadata"]["per_site_channel_uncertainty"],
                         receipt_uncertainty)
        for scenario, declared in self.declared.items():
            if declared:
                self.assertEqual(self.iface_sites[scenario]["channel_uncertainty"], declared)
        self.assertEqual(self.iface_sites[MISSING_THERMAL]["channel_uncertainty"],
                         self.declared[MISSING_THERMAL])

    def test_all_channel_failure_case_is_distinct_from_missing_channel_case(self):
        failure = self.stress_sites[ALL_CHANNEL_FAILURE]
        missing = self.stress_sites[ALL_CHANNELS_MISSING]

        self.assertNotIn("missing_channels", failure)
        self.assertEqual(failure["support_state"], "shortfall")
        self.assertEqual(failure["active_failure_channels"], list(ATTENTION_FLAGS))
        self.assertEqual(failure["active_failure_channel_count"], len(ATTENTION_FLAGS))
        self.assertEqual(failure["coincident_ledger_crossings"], 3)
        self.assertEqual(len(failure["station_contention_scenarios"]), 2)
        for channel in SUPPORT_FIELDS:
            self.assertNotEqual(failure["channels"][channel]["status"], "missing")
            self.assertNotIn("missing", failure["channels"][channel])

        self.assertEqual(missing["active_failure_channel_count"], 0)
        self.assertEqual(missing["support_state"], MISSING_CHANNEL_STATE)
        self.assertNotEqual(missing["support_state"], failure["support_state"])
        self.assertNotEqual(missing["active_failure_channels"],
                            failure["active_failure_channels"])

        aggregate = self.stress_summary["aggregate"]
        # The fully missing site is never counted as nominal or as a failure site.
        self.assertEqual(aggregate["n_nominal_sites"], 1)
        self.assertEqual(aggregate["n_single_channel_failure_sites"], 0)
        self.assertEqual(aggregate["n_multichannel_failure_sites"], 1)
        self.assertEqual(aggregate["n_sites_with_missing_channels"], 2)
        self.assertEqual(aggregate["n_sites_all_channels_missing"], 1)
        self.assertEqual(aggregate["n_sites_station_contention_not_computable"], 1)
        self.assertEqual(aggregate["support_state_counts"][MISSING_CHANNEL_STATE], 2)
        self.assertEqual(aggregate["missing_channel_scenarios"]["thermal_crossing"],
                         [MISSING_THERMAL, ALL_CHANNELS_MISSING])
        self.assertEqual(aggregate["missing_channel_scenarios"]["service_fraction"],
                         [ALL_CHANNELS_MISSING])
        self.assertEqual(aggregate["active_failure_sites_by_channel"], {
            "partial_service": 2, "reserve_crossing": 1, "shortfall": 1,
            "atmosphere_crossing": 1, "thermal_crossing": 1, "maintenance_crossing": 2,
        })
        self.assertEqual(self.stress_receipt["metadata"]["active_failure_sites_by_channel"],
                         aggregate["active_failure_sites_by_channel"])

        iface_aggregate = self.iface_summary["aggregate"]
        self.assertEqual(iface_aggregate["support_state_counts"][MISSING_CHANNEL_STATE], 2)
        self.assertEqual(iface_aggregate["n_sites_with_missing_channels"], 2)
        self.assertEqual(iface_aggregate["missing_channel_scenarios"]["thermal_crossing"],
                         [MISSING_THERMAL, ALL_CHANNELS_MISSING])
        self.assertEqual(iface_aggregate["n_sites_by_flag"]["thermal_crossing"], 1)
        self.assertEqual(iface_aggregate["n_sites_by_flag"]["maintenance_crossing"], 2)

    def test_strict_bundles_verify_for_the_missing_channel_fixture(self):
        iface_report = verify_bundle(self.iface_out, strict=True)
        self.assertTrue(iface_report["bytes_verified"], iface_report["errors"])
        self.assertEqual(iface_report["inventory"]["undeclared_files"], [])
        self.assertEqual(iface_report["inventory"]["undeclared_other_entries"], [])
        stress_report = verify_bundle(self.stress_out, strict=True)
        self.assertTrue(stress_report["bytes_verified"], stress_report["errors"])
        self.assertEqual(stress_report["bundle_kind"],
                         "dimensionless_habitat_multichannel_stress")
        self.assertEqual(self.stress_receipt["input_sha256"],
                         sha256(MISSING_FIXTURE.read_bytes()))
        self.assertIn(MISSING_CHANNEL_STRESS_LIMIT, self.stress_summary["limits"])
        self.assertIn(MISSING_CHANNEL_LIMIT, self.iface_summary["limits"])

    def test_cli_publishes_and_verifies_the_missing_channel_bundle(self):
        output = self.root / "cli-stress"
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = main(["habitat-stress-matrix", str(MISSING_FIXTURE), "--out", str(output)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout.getvalue())["bundle_kind"],
                         "dimensionless_habitat_multichannel_stress")
        verify_out = io.StringIO()
        with redirect_stdout(verify_out):
            vcode = main(["verify-bundle", "--bundle", str(output), "--strict"])
        self.assertEqual(vcode, 0)
        self.assertTrue(json.loads(verify_out.getvalue())["bytes_verified"])

    def test_second_run_is_byte_identical_for_the_missing_channel_fixture(self):
        second = self.root / "stress-second"
        habitat_stress_matrix(MISSING_FIXTURE, second)
        for name in sorted(path.name for path in self.stress_out.iterdir()):
            self.assertEqual((self.stress_out / name).read_bytes(),
                             (second / name).read_bytes(), name)


class MissingChannelValidationTests(unittest.TestCase):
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

    def test_value_for_a_missing_channel_is_rejected_never_imputed(self):
        document = fixture_document()
        document["sites"][2]["support_interface"]["thermal_crossing"] = False
        self.assert_rejected(self.write(document), "never imputed")

    def test_omitted_channel_without_a_missing_declaration_is_still_rejected(self):
        document = fixture_document()
        del document["sites"][1]["support_interface"]["missing_channels"]
        self.assert_rejected(self.write(document), "must contain exactly")

    def test_unknown_interface_field_is_still_rejected(self):
        document = fixture_document()
        document["sites"][0]["support_interface"]["readiness_score"] = 0.9
        self.assert_rejected(self.write(document), "must contain exactly")

    def test_malformed_missing_channel_declarations_are_rejected(self):
        document = fixture_document()
        document["sites"][1]["support_interface"]["missing_channels"] = "thermal_crossing"
        self.assert_rejected(self.write(document, "not-list.json"), "must be a list")

        document = fixture_document()
        document["sites"][1]["support_interface"]["missing_channels"] = ["thermal"]
        self.assert_rejected(self.write(document, "unknown.json"),
                             "must name declared support channels")

        document = fixture_document()
        document["sites"][1]["support_interface"]["missing_channels"] = [
            "thermal_crossing", "thermal_crossing"]
        self.assert_rejected(self.write(document, "repeat.json"), "must not repeat")

    def test_uncertainty_for_a_missing_channel_is_rejected(self):
        document = fixture_document()
        document["sites"][1]["support_interface"]["channel_uncertainty"][
            "thermal_crossing"] = 0.1
        self.assert_rejected(self.write(document), "never imputed")

    def test_malformed_uncertainty_declarations_are_rejected(self):
        document = fixture_document()
        document["sites"][0]["support_interface"]["channel_uncertainty"] = []
        self.assert_rejected(self.write(document, "list.json"), "must be an object")

        document = fixture_document()
        document["sites"][0]["support_interface"]["channel_uncertainty"]["unknown"] = 0.1
        self.assert_rejected(self.write(document, "unknown.json"),
                             "names a channel that is not declared")

        document = fixture_document()
        document["sites"][0]["support_interface"]["channel_uncertainty"][
            "service_fraction"] = 1.5
        self.assert_rejected(self.write(document, "range.json"), "must lie in [0.0, 1.0]")

    def test_partial_uncertainty_coverage_is_carried_without_expansion(self):
        document = fixture_document()
        document["sites"] = [document["sites"][0]]
        document["sites"][0]["support_interface"]["channel_uncertainty"] = {
            "service_fraction": 0.04}
        source = self.write(document, "partial.json")
        out = self.next_output()
        habitat_stress_matrix(source, out)
        summary = json.loads((out / "habitat_stress_summary.json").read_bytes())
        site, = summary["sites"]
        self.assertEqual(site["channel_uncertainty"], {"service_fraction": 0.04})
        self.assertEqual(site["channels"]["service_fraction"]["declared_uncertainty"], 0.04)
        self.assertNotIn("declared_uncertainty", site["channels"]["reserve_crossing"])
        self.assertNotIn("declared_uncertainty", site["channels"]["shortfall_ratio"])


class MissingChannelDutySweepTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_duty_sweep_refuses_to_impute_missing_rescaled_channels(self):
        output = self.root / "duty"
        with self.assertRaises(InputError) as caught:
            habitat_duty_sweep(MISSING_FIXTURE, output)
        message = str(caught.exception)
        self.assertIn("never imputed", message)
        self.assertIn("service_fraction", message)
        self.assertIn("shortfall_ratio", message)
        self.assertFalse(output.exists())

    def test_duty_sweep_accepts_boolean_missing_channels_and_carries_markers(self):
        document = fixture_document()
        document["sites"] = [site for site in document["sites"]
                             if site["scenario"] == MISSING_THERMAL]
        source = self.root / "boolean-missing.json"
        source.write_text(json.dumps(document), encoding="utf-8")
        output = self.root / "duty-ok"
        receipt = habitat_duty_sweep(source, output)
        summary = json.loads((output / "duty_sweep_summary.json").read_bytes())
        site, = summary["sites"]
        self.assertEqual(site["missing_channels"], ["thermal_crossing"])
        self.assertEqual(site["support_state"], MISSING_CHANNEL_STATE)
        self.assertEqual(site["channel_uncertainty"],
                         fixture_document()["sites"][1]["support_interface"]
                         ["channel_uncertainty"])
        self.assertEqual(len(site["cells"]), 12)
        self.assertEqual(receipt["metadata"]["per_site_missing_channels"],
                         {MISSING_THERMAL: ["thermal_crossing"]})
        self.assertEqual(receipt["metadata"]["per_site_channel_uncertainty"],
                         {MISSING_THERMAL: site["channel_uncertainty"]})
        self.assertTrue(verify_bundle(output, strict=True)["bytes_verified"])


def assert_fixture_output_pins(test, output, pinned):
    receipt = json.loads((output / "receipt.json").read_bytes())
    for name, expected in sorted(pinned.items()):
        raw = (output / name).read_bytes()
        test.assertEqual(receipt["outputs"][name]["sha256"], sha256(raw), name)
        if name == "reproduction_plan.json":
            # The pinned plan captured this Python patch version. Compare its
            # other fields while checking the current run's metadata separately.
            plan = json.loads(raw)
            test.assertEqual(plan["python_version"], platform.python_version())
            plan["python_version"] = "3.12.16"
            raw = json_bytes(plan)
        test.assertEqual(sha256(raw), expected, name)


class ExistingFixtureByteIdentityTests(unittest.TestCase):
    """Existing fixtures must keep producing byte-identical bundle outputs."""

    def test_existing_fixture_outputs_match_pinned_sha256_values(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for (kind, fixture_name), pinned in sorted(PINNED_EXISTING_OUTPUTS.items()):
                fixture = EXAMPLES / fixture_name
                output = root / f"{kind}-{fixture_name}-bundle"
                RUNNERS[kind](fixture, output)
                with self.subTest(kind=kind, fixture=fixture_name):
                    self.assertEqual((output / "input_interface.json").read_bytes(),
                                     fixture.read_bytes())
                    assert_fixture_output_pins(self, output, pinned)
                    report = verify_bundle(output, strict=True)
                    self.assertTrue(report["bytes_verified"], report["errors"])


if __name__ == "__main__":
    unittest.main()
