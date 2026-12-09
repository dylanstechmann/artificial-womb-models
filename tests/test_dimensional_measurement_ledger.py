"""Clean-checkout unit tests for the phase-scoped unpriced dimensional measurement ledger (T36-T39)."""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import DIMENSIONAL_BUNDLE_KINDS, InputError, json_bytes, sha256
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main
from wombmodels.dimensional_measurement_ledger import (
    CHANNEL_COLUMNS,
    RESULT_KIND,
    TRACEABILITY_COLUMNS,
    dimensional_measurement_ledger,
)
from wombmodels.ovine_handoff_compatibility import ovine_handoff_compatibility
from wombmodels.ovine_observability import ovine_observability
from wombmodels.ovine_partial_support import ovine_partial_support
from wombmodels.ovine_support_extensions import ovine_support_extensions

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def _resign_output(bundle_dir: Path, filename: str, raw: bytes, *, update_input_sha: bool = False) -> None:
    """Write modified bytes to a bundle file and re-sign receipt.json to test semantic guards."""
    (bundle_dir / filename).write_bytes(raw)
    receipt = json.loads((bundle_dir / "receipt.json").read_bytes())
    receipt["outputs"][filename] = {"sha256": sha256(raw), "size_bytes": len(raw)}
    if update_input_sha:
        receipt["input_sha256"] = sha256(raw)
    (bundle_dir / "receipt.json").write_bytes(json_bytes(receipt))


class DimensionalMeasurementLedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.t36 = cls.root / "t36"
        cls.t37 = cls.root / "t37"
        cls.t38 = cls.root / "t38"
        cls.t39 = cls.root / "t39"
        cls.out = cls.root / "dim-ledger"

        ovine_partial_support(EXAMPLES / "ovine_partial_support_fixture.json", cls.t36)
        ovine_support_extensions(EXAMPLES / "ovine_support_extensions_fixture.json", cls.t37)
        ovine_observability(EXAMPLES / "ovine_observability_fixture.json", cls.t38)
        ovine_handoff_compatibility(EXAMPLES / "ovine_handoff_compatibility_fixture.json", cls.t39)

        cls.receipt = dimensional_measurement_ledger(
            t36_dir=cls.t36,
            t37_dir=cls.t37,
            t38_dir=cls.t38,
            t39_dir=cls.t39,
            output=cls.out,
        )
        cls.report = json.loads((cls.out / "dimensional_measurement_ledger_report.json").read_bytes())

    def test_bundle_kind_is_registered_as_known_and_dimensional_only(self):
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertIn(RESULT_KIND, DIMENSIONAL_BUNDLE_KINDS)
        self.assertNotIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)

    def test_consolidates_and_normalizes_t38_and_t39_channel_tables_with_exact_counts(self):
        counts = self.report["counts"]
        self.assertEqual(counts["upstream_bundles_verified"], 4)
        self.assertEqual(counts["normalized_channel_entries"], 16)
        self.assertEqual(counts["required_channel_entries"], 7)
        self.assertEqual(counts["proven_insufficient_entries"], 9)
        self.assertEqual(counts["unique_required_channels"], 5)
        self.assertEqual(counts["unique_proven_insufficient_channels"], 6)
        self.assertEqual(counts["unique_cataloged_channels"], 11)
        self.assertEqual(counts["phase_scoped_dual_role_channels"], 1)
        self.assertEqual(counts["phase_regimes_covered"], 5)

        unique_req_names = [c["channel"] for c in self.report["unique_required_channels"]]
        self.assertEqual(
            unique_req_names,
            [
                "cerebral_do2_mL_per_s",
                "visceral_do2_mL_per_s",
                "effective_umbilical_o2_mL_per_dL",
                "effective_exchange_umbilical_mL_per_s",
                "arterial_pressure_mmHg",
            ],
        )
        unique_insuff_names = [c["channel"] for c in self.report["unique_proven_insufficient_channels"]]
        self.assertEqual(
            unique_insuff_names,
            [
                "arterial_po2_mmHg",
                "umbilical_o2_mL_per_dL",
                "umbilical_mL_per_s",
                "oxygenator_o2_mL_per_s",
                "pH_surrogate",
                "umbilical_resistance_mmHg_s_per_mL",
            ],
        )

        with (self.out / "consolidated_dimensional_channels.csv").open(encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            self.assertEqual(reader.fieldnames, list(CHANNEL_COLUMNS))
            csv_rows = list(reader)
        self.assertEqual(len(csv_rows), 16)
        self.assertTrue(all(row["price"] == "null" for row in csv_rows))
        self.assertTrue(all(row["procurement_authorized"] == "False" for row in csv_rows))
        self.assertTrue(all(row["clinical_setpoints"] == "False" for row in csv_rows))
        self.assertEqual(sum(1 for r in csv_rows if r["source_task"] == "T38"), 9)
        self.assertEqual(sum(1 for r in csv_rows if r["source_task"] == "T39"), 7)

    def test_preserves_arterial_pressure_dual_phase_scoping_explicitly(self):
        dual = self.report["phase_scoped_dual_role_channels"]
        self.assertEqual(len(dual), 1)
        ap = dual[0]
        self.assertEqual(ap["channel"], "arterial_pressure_mmHg")
        self.assertEqual(ap["unit"], "mmHg")
        self.assertEqual(ap["required_phase_regimes"], ["T39:handoff_transient"])
        self.assertEqual(
            ap["proven_bulk_confounded_phase_regimes"],
            ["T38:steady_state_observability", "T39:post_settle"],
        )
        self.assertEqual(ap["t38_isoresistance_bulk_max_abs_diff"], 0.0)
        self.assertEqual(ap["t38_shunt_vs_fouling_bulk_max_abs_diff"], 0.0)
        self.assertEqual(ap["t39_post_settle_bulk_max_abs_diff"], 0.0)
        self.assertTrue(ap["exact_binary64_confounded_outside_transient"])
        self.assertIsNone(ap["price"])

        with (self.out / "phase_regime_traceability.csv").open(encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            self.assertEqual(reader.fieldnames, list(TRACEABILITY_COLUMNS))
            trace_rows = list(reader)
        self.assertEqual(len(trace_rows), 5)
        by_id = {row["regime_id"]: row for row in trace_rows}
        self.assertEqual(
            by_id["T38_steady_state_observability"]["arterial_pressure_mmHg_status"],
            "proven_bulk_confounded_0.0_binary64_identical",
        )
        self.assertEqual(
            by_id["T39_handoff_transient"]["arterial_pressure_mmHg_status"],
            "required_transient_separator",
        )
        self.assertEqual(
            by_id["T39_post_settle"]["arterial_pressure_mmHg_status"],
            "proven_bulk_confounded_0.0_binary64_identical",
        )
        self.assertIn("arterial_pressure_mmHg", by_id["T39_handoff_transient"]["required_channels"])
        self.assertNotIn("arterial_pressure_mmHg", by_id["T38_steady_state_observability"]["required_channels"])

        ap_csv_rows = [
            row
            for row in self.report["consolidated_channels"]
            if row["channel"] == "arterial_pressure_mmHg"
        ]
        self.assertEqual(len(ap_csv_rows), 1)
        self.assertEqual(ap_csv_rows[0]["source_task"], "T39")
        self.assertEqual(ap_csv_rows[0]["phase_regime"], "handoff_transient")
        self.assertEqual(ap_csv_rows[0]["phase_scoping_status"], "phase_scoped_dual_role")

        md_text = (self.out / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn("arterial_pressure_mmHg", md_text)
        self.assertIn("transient handoff", md_text)
        self.assertIn("0.0 binary64 identical", md_text)

    def test_recursive_unpriced_and_non_clinical_invariants(self):
        self.assertTrue(self.report["all_prices_null"])
        self.assertFalse(self.report["price_totals_computed"])
        self.assertFalse(self.report["procurement_authorized"])
        self.assertFalse(self.report["clinical_setpoints"])
        self.assertFalse(self.report["biological_validation_claim"])
        self.assertFalse(self.report["biological_measurements"])
        self.assertFalse(self.report["physiologically_calibrated"])
        self.assertFalse(self.report["human_gestation_prediction"])
        self.assertTrue(self.report["dimensional_fixture"])
        self.assertTrue(self.report["zero_new_physics_models"])
        self.assertTrue(self.report["upstream_bundles_unmutated"])

        def scan(val):
            if isinstance(val, dict):
                for key, item in val.items():
                    low = key.lower()
                    if low == "price" or low.endswith("_price") or low.startswith("total_price"):
                        self.assertIsNone(item, f"Non-null price field {key}: {item!r}")
                    scan(item)
            elif isinstance(val, list):
                for item in val:
                    scan(item)

        scan(self.report)
        scan(self.receipt)

    def test_pins_exact_upstream_hashes_with_zero_host_paths_in_any_output(self):
        bundles = self.report["upstream_bundles"]
        self.assertEqual(bundles["T36"]["receipt_sha256"], sha256((self.t36 / "receipt.json").read_bytes()))
        self.assertEqual(bundles["T37"]["receipt_sha256"], sha256((self.t37 / "receipt.json").read_bytes()))
        self.assertEqual(bundles["T38"]["receipt_sha256"], sha256((self.t38 / "receipt.json").read_bytes()))
        self.assertEqual(bundles["T39"]["receipt_sha256"], sha256((self.t39 / "receipt.json").read_bytes()))
        self.assertEqual(
            bundles["T38"]["channel_csv_sha256"],
            sha256((self.t38 / "unpriced_dimensional_channels.csv").read_bytes()),
        )
        self.assertEqual(
            bundles["T39"]["channel_csv_sha256"],
            sha256((self.t39 / "unpriced_handoff_channels.csv").read_bytes()),
        )

        for path in sorted(self.out.iterdir()):
            raw = path.read_bytes()
            self.assertNotIn(str(self.root).encode("utf-8"), raw, path.name)
            self.assertNotIn(str(ROOT).encode("utf-8"), raw, path.name)

    def test_deterministic_publication_and_exclusive_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            o1 = Path(tmp) / "o1"
            o2 = Path(tmp) / "o2"
            dimensional_measurement_ledger(
                t36_dir=self.t36, t37_dir=self.t37, t38_dir=self.t38, t39_dir=self.t39, output=o1,
            )
            dimensional_measurement_ledger(
                t36_dir=self.t36, t37_dir=self.t37, t38_dir=self.t38, t39_dir=self.t39, output=o2,
            )
            files_1 = sorted(p.name for p in o1.iterdir())
            files_2 = sorted(p.name for p in o2.iterdir())
            self.assertEqual(files_1, files_2)
            self.assertEqual(
                files_1,
                [
                    "REPORT.md",
                    "consolidated_dimensional_channels.csv",
                    "dimensional_measurement_ledger_report.json",
                    "phase_regime_traceability.csv",
                    "receipt.json",
                    "reproduction_plan.json",
                    "upstream_receipts_manifest.json",
                ],
            )
            for name in files_1:
                self.assertEqual((o1 / name).read_bytes(), (o2 / name).read_bytes(), name)

            with self.assertRaisesRegex(InputError, "already exists"):
                dimensional_measurement_ledger(
                    t36_dir=self.t36, t37_dir=self.t37, t38_dir=self.t38, t39_dir=self.t39, output=o1,
                )

            with self.assertRaisesRegex(InputError, "outside upstream bundle"):
                dimensional_measurement_ledger(
                    t36_dir=self.t36, t37_dir=self.t37, t38_dir=self.t38, t39_dir=self.t39,
                    output=self.t36 / "nested-ledger",
                )
            self.assertFalse((self.t36 / "nested-ledger").exists())

    def test_rejects_tampered_missing_symlinked_and_wrong_kind_inputs_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # 1. One-byte tamper on upstream T39 report
            bad_t39 = tmp_path / "tampered_t39"
            shutil.copytree(self.t39, bad_t39)
            target = bad_t39 / "ovine_handoff_compatibility_report.json"
            target.write_bytes(target.read_bytes() + b"\n")
            out1 = tmp_path / "out_tampered"
            with self.assertRaisesRegex(InputError, "strict verification"):
                dimensional_measurement_ledger(
                    t36_dir=self.t36, t37_dir=self.t37, t38_dir=self.t38, t39_dir=bad_t39, output=out1,
                )
            self.assertFalse(out1.exists())

            # 2. Wrong upstream bundle kind (swapped T38/T39)
            out2 = tmp_path / "out_wrong_kind"
            with self.assertRaisesRegex(InputError, "kind mismatch"):
                dimensional_measurement_ledger(
                    t36_dir=self.t36, t37_dir=self.t37, t38_dir=self.t39, t39_dir=self.t38, output=out2,
                )
            self.assertFalse(out2.exists())

            # 3. Missing upstream bundle directory
            out3 = tmp_path / "out_missing"
            with self.assertRaisesRegex(InputError, "non-symlink directory"):
                dimensional_measurement_ledger(
                    t36_dir=tmp_path / "missing_t36", t37_dir=self.t37, t38_dir=self.t38, t39_dir=self.t39, output=out3,
                )
            self.assertFalse(out3.exists())

            # 4. Symlinked upstream bundle directory
            link_t36 = tmp_path / "link_t36"
            os.symlink(self.t36, link_t36)
            out4 = tmp_path / "out_symlink"
            with self.assertRaisesRegex(InputError, "non-symlink directory"):
                dimensional_measurement_ledger(
                    t36_dir=link_t36, t37_dir=self.t37, t38_dir=self.t38, t39_dir=self.t39, output=out4,
                )
            self.assertFalse(out4.exists())

            # 5. Symlinked file inside an upstream bundle directory
            sym_t38 = tmp_path / "sym_inside_t38"
            shutil.copytree(self.t38, sym_t38)
            ext_csv = tmp_path / "external_channels.csv"
            ext_csv.write_bytes((sym_t38 / "unpriced_dimensional_channels.csv").read_bytes())
            (sym_t38 / "unpriced_dimensional_channels.csv").unlink()
            os.symlink(ext_csv, sym_t38 / "unpriced_dimensional_channels.csv")
            out5 = tmp_path / "out_symlink_inside"
            with self.assertRaisesRegex(InputError, "strict verification"):
                dimensional_measurement_ledger(
                    t36_dir=self.t36, t37_dir=self.t37, t38_dir=sym_t38, t39_dir=self.t39, output=out5,
                )
            self.assertFalse(out5.exists())

    def test_rejects_hash_valid_semantic_violations_without_publishing(self):
        cases = (
            "t38_non_null_json_price",
            "t38_missing_price_keys",
            "t38_price_usd_field",
            "t38_extra_csv_column",
            "t39_non_null_csv_price",
            "t39_bad_utf8_csv",
            "t38_counterexample_false",
            "t39_counterexample_false",
            "t39_compat_counterexample_false",
            "t39_procurement_true",
            "t38_clinical_setpoints_true",
            "t39_input_config_flags_true",
            "t36_conservation_exceeded",
            "t36_tolerance_too_loose",
            "t36_tolerance_too_small",
            "t38_nonzero_bulk_witness",
            "t38_tampered_secondary_witnesses",
            "t38_float_separation_count",
            "t38_unhashable_channel_set",
            "t38_ap_required_contradiction",
            "t38_zero_required_channels",
            "t39_nonzero_post_settle_witness",
            "t39_empty_separations",
            "t39_mutates_upstream_true",
        )
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                t36_c, t37_c, t38_c, t39_c = self.t36, self.t37, self.t38, self.t39
                if case.startswith("t36_"):
                    t36_c = tmp_path / "t36"
                    shutil.copytree(self.t36, t36_c)
                    if case == "t36_conservation_exceeded":
                        rep = json.loads((t36_c / "ovine_partial_support_report.json").read_bytes())
                        rep["maximum_absolute_conservation_residuals_mL"]["total_blood"] = 0.5
                        _resign_output(t36_c, "ovine_partial_support_report.json", json_bytes(rep))
                    else:
                        cfg = json.loads((t36_c / "input_config.json").read_bytes())
                        cfg["tolerances"]["blood_conservation_mL"] = (
                            1e-2 if case == "t36_tolerance_too_loose" else 1e-20
                        )
                        _resign_output(t36_c, "input_config.json", json_bytes(cfg), update_input_sha=True)
                elif case.startswith("t38_"):
                    t38_c = tmp_path / "t38"
                    shutil.copytree(self.t38, t38_c)
                    if case == "t38_extra_csv_column":
                        lines = (t38_c / "unpriced_dimensional_channels.csv").read_text(encoding="utf-8").splitlines()
                        lines[1] = lines[1] + ",999.99"
                        _resign_output(
                            t38_c,
                            "unpriced_dimensional_channels.csv",
                            ("\n".join(lines) + "\n").encode("utf-8"),
                        )
                    elif case == "t38_ap_required_contradiction":
                        rep = json.loads((t38_c / "ovine_observability_report.json").read_bytes())
                        rep["unpriced_dimensional_channels"]["channels"].append({
                            "channel": "arterial_pressure_mmHg",
                            "unit": "mmHg",
                            "channel_group": "bulk_boundary",
                            "requirement": "required",
                            "resolves_confounded_pair": "bogus",
                            "calibration_required": True,
                            "price": None,
                            "procurement_authorized": False,
                            "clinical_setpoints": False,
                            "rationale": "bogus required in T38",
                        })
                        _resign_output(t38_c, "ovine_observability_report.json", json_bytes(rep))
                        csv_text = (
                            (t38_c / "unpriced_dimensional_channels.csv").read_text(encoding="utf-8")
                            + "arterial_pressure_mmHg,mmHg,bulk_boundary,required,bogus,True,null,False,False,bogus required in T38\n"
                        )
                        _resign_output(t38_c, "unpriced_dimensional_channels.csv", csv_text.encode("utf-8"))
                    elif case == "t38_zero_required_channels":
                        rep = json.loads((t38_c / "ovine_observability_report.json").read_bytes())
                        rep["unpriced_dimensional_channels"]["channels"] = [
                            c for c in rep["unpriced_dimensional_channels"]["channels"]
                            if c["requirement"] != "required"
                        ]
                        _resign_output(t38_c, "ovine_observability_report.json", json_bytes(rep))
                        lines = (t38_c / "unpriced_dimensional_channels.csv").read_text(encoding="utf-8").splitlines()
                        kept = [lines[0]] + [ln for ln in lines[1:] if ",proven_insufficient_alone," in ln]
                        _resign_output(
                            t38_c,
                            "unpriced_dimensional_channels.csv",
                            ("\n".join(kept) + "\n").encode("utf-8"),
                        )
                    else:
                        rep = json.loads((t38_c / "ovine_observability_report.json").read_bytes())
                        if case == "t38_non_null_json_price":
                            rep["unpriced_dimensional_channels"]["channels"][0]["price"] = 42.0
                        elif case == "t38_missing_price_keys":
                            del rep["unpriced_dimensional_channels"]["total_price"]
                            del rep["unpriced_dimensional_channels"]["channels"][0]["price"]
                        elif case == "t38_price_usd_field":
                            rep["unpriced_dimensional_channels"]["channels"][0]["price_usd"] = 500.0
                        elif case == "t38_counterexample_false":
                            rep["counterexample_verified"] = False
                        elif case == "t38_clinical_setpoints_true":
                            rep["clinical_setpoints"] = True
                        elif case == "t38_nonzero_bulk_witness":
                            rep["exact_binary64_witnesses"]["isoresistance_redistribution_bulk_max_diff"] = 1e-9
                        elif case == "t38_tampered_secondary_witnesses":
                            rep["exact_binary64_witnesses"]["isoresistance_redistribution_pre_remixing_max_diff"] = 5.0
                            rep["exact_binary64_witnesses"]["shunt_vs_fouling_regional_do2_max_diff"] = 5.0
                        elif case == "t38_float_separation_count":
                            rep["pairwise_separation_counts"]["total_world_pairs"] = 6.0
                        elif case == "t38_unhashable_channel_set":
                            rep["channel_sets"]["bulk_and_circuit_boundary"].append({"bad": 1})
                        _resign_output(t38_c, "ovine_observability_report.json", json_bytes(rep))
                else:
                    t39_c = tmp_path / "t39"
                    shutil.copytree(self.t39, t39_c)
                    if case == "t39_non_null_csv_price":
                        csv_text = (t39_c / "unpriced_handoff_channels.csv").read_text(encoding="utf-8")
                        tampered_csv = csv_text.replace(",null,False,False,", ",125.0,False,False,", 1)
                        _resign_output(t39_c, "unpriced_handoff_channels.csv", tampered_csv.encode("utf-8"))
                    elif case == "t39_bad_utf8_csv":
                        _resign_output(t39_c, "unpriced_handoff_channels.csv", b"\xff\xfe\x00bad")
                    elif case == "t39_input_config_flags_true":
                        cfg = json.loads((t39_c / "input_config.json").read_bytes())
                        cfg["clinical_setpoints"] = True
                        cfg["procurement_authorized"] = True
                        _resign_output(t39_c, "input_config.json", json_bytes(cfg), update_input_sha=True)
                    else:
                        rep = json.loads((t39_c / "ovine_handoff_compatibility_report.json").read_bytes())
                        if case == "t39_counterexample_false":
                            rep["counterexample_verified"] = False
                        elif case == "t39_compat_counterexample_false":
                            rep["compatibility_counterexample_verified"] = False
                        elif case == "t39_procurement_true":
                            rep["unpriced_handoff_channels"]["procurement_authorized"] = True
                        elif case == "t39_nonzero_post_settle_witness":
                            rep["exact_binary64_witnesses"]["post_settle_bulk_max_diff"] = 1e-12
                        elif case == "t39_empty_separations":
                            rep["exact_binary64_witnesses"]["non_staged_worlds_violating_tolerance"] = []
                            rep["exact_binary64_witnesses"]["separated_worlds"] = []
                            rep["compatibility"]["separated_from_reference"] = {
                                w: False for w in rep["compatibility"]["separated_from_reference"]
                            }
                        elif case == "t39_mutates_upstream_true":
                            rep["unpriced_handoff_channels"]["mutates_t36_t37_or_t38"] = True
                        _resign_output(t39_c, "ovine_handoff_compatibility_report.json", json_bytes(rep))

                out = tmp_path / "out"
                with self.assertRaises(InputError):
                    dimensional_measurement_ledger(
                        t36_dir=t36_c, t37_dir=t37_c, t38_dir=t38_c, t39_dir=t39_c, output=out,
                    )
                self.assertFalse(out.exists())

    def test_cli_round_trip_relocation_and_strict_0_1_2_exit_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out = tmp_path / "cli-dim-ledger"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main([
                    "dimensional-measurement-ledger",
                    "--t36", str(self.t36),
                    "--t37", str(self.t37),
                    "--t38", str(self.t38),
                    "--t39", str(self.t39),
                    "--out", str(out),
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["bundle_kind"], RESULT_KIND)

            # Relocate bundle, delete original, and strictly verify (exit 0)
            moved = tmp_path / "relocated"
            shutil.copytree(out, moved)
            shutil.rmtree(out)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["errors"], [])
            self.assertEqual(checked["warnings"], [])
            self.assertIn("dimensional-measurement-ledger", checked["rerun_command"])
            self.assertTrue(
                any("synthetic ovine partial-support fixture" in line for line in checked["limits"]),
                checked["limits"],
            )
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["verify-bundle", "--bundle", str(moved), "--strict"]), 0)

            # Existing destination -> CLI exit 2 without overwriting
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
                main([
                    "dimensional-measurement-ledger",
                    "--t36", str(self.t36),
                    "--t37", str(self.t37),
                    "--t38", str(self.t38),
                    "--t39", str(self.t39),
                    "--out", str(moved),
                ])
            self.assertEqual(err.exception.code, 2)

            # Tamper relocated ledger -> verify-bundle --strict exits 1
            (moved / "REPORT.md").write_bytes((moved / "REPORT.md").read_bytes() + b"\n")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["verify-bundle", "--bundle", str(moved), "--strict"]), 1)


if __name__ == "__main__":
    unittest.main()
