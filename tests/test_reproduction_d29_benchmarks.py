"""Clean-checkout exact-byte rerun-bundle parity tests for D29 empirical benchmarks."""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import verify_bundle
from wombmodels.cli import main as cli_main
from wombmodels.reproduction import RERUN_ENTRY_POINTS, rerun_bundle


class D29BenchmarkRerunParityTests(unittest.TestCase):
    def test_clean_checkout_d29_benchmarks_reproduce_exact_fresh_and_relocated(self) -> None:
        specs = (
            (
                "placental-transport-benchmark",
                "dimensional_placental_transport_benchmark",
                "placental-transport-benchmark/1",
            ),
            (
                "niche-relaxation-benchmark",
                "dimensional_niche_relaxation_benchmark",
                "niche-relaxation-benchmark/1",
            ),
            (
                "avascular-diffusion-benchmark",
                "dimensional_avascular_diffusion_benchmark",
                "avascular-diffusion-benchmark/1",
            ),
            (
                "carbon-partitioning-benchmark",
                "dimensional_carbon_partitioning_benchmark",
                "carbon-partitioning-benchmark/1",
            ),
            (
                "ap-oxygenator-benchmark",
                "dimensional_ap_oxygenator_benchmark",
                "ap-oxygenator-benchmark/1",
            ),
            (
                "causal-state-estimation-benchmark",
                "dimensional_causal_state_estimation_benchmark",
                "causal-state-estimation-benchmark/1",
            ),
        )
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            for cmd, kind, entry_point in specs:
                with self.subTest(bundle_kind=kind):
                    self.assertEqual(RERUN_ENTRY_POINTS[kind], entry_point)
                    src_dir = tmp / f"src-{cmd}"
                    with contextlib.redirect_stdout(io.StringIO()):
                        rc = cli_main([cmd, "--root", ".", "--out", str(src_dir)])
                    self.assertEqual(rc, 0)
                    self.assertTrue(verify_bundle(src_dir, strict=True)["bytes_verified"])

                    fresh_rep_dir = tmp / f"fresh-rerun-{cmd}"
                    fresh_rep = rerun_bundle(src_dir, fresh_rep_dir)
                    self.assertEqual(fresh_rep["reproduction_status"], "reproduced_exact", fresh_rep)
                    self.assertEqual(fresh_rep["entry_point"], entry_point)
                    self.assertTrue(verify_bundle(fresh_rep_dir, strict=True)["bytes_verified"])

                    reloc_src = tmp / "relocated" / f"renamed-{cmd}"
                    shutil.copytree(src_dir, reloc_src)
                    shutil.rmtree(src_dir)

                    reloc_rep_dir = tmp / f"reloc-rerun-{cmd}"
                    reloc_rep = rerun_bundle(reloc_src, reloc_rep_dir)
                    self.assertEqual(reloc_rep["reproduction_status"], "reproduced_exact", reloc_rep)
                    self.assertEqual(
                        (fresh_rep_dir / "reproduction_report.json").read_bytes(),
                        (reloc_rep_dir / "reproduction_report.json").read_bytes(),
                    )
                    self.assertEqual(
                        (fresh_rep_dir / "receipt.json").read_bytes(),
                        (reloc_rep_dir / "receipt.json").read_bytes(),
                    )

    def test_opt_in_external_d29_benchmark_bundle_rejected_pre_plan(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # Construct a minimal valid opt-in Guo profile CSV to produce a genuine opt-in bundle.
            guo_csv = tmp / "guo_mini.csv"
            lines = ["column_role,source_condition,value"]
            times = [5.0 * i for i in range(1, 21)]
            for t in times:
                lines.append(f"source_time_coordinate,time,{t}")
            for cond in ("40-MG",):
                for idx, t in enumerate(times):
                    val = 0.25 + 0.75 * (0.94 ** idx)
                    lines.append(f"source_response_profile,{cond},{val:.6f}")
            guo_csv.write_text("\n".join(lines) + "\n", encoding="utf-8")

            opt_bundle = tmp / "niche-opt-in"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cli_main([
                    "niche-relaxation-benchmark",
                    "--guo-profile",
                    str(guo_csv),
                    "--out",
                    str(opt_bundle),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(verify_bundle(opt_bundle, strict=True)["bytes_verified"])
            rec = json.loads((opt_bundle / "receipt.json").read_text(encoding="utf-8"))
            self.assertIs(rec["metadata"]["opt_in_guo_profile_supplied"], True)

            with self.assertRaisesRegex(InputError, "external opt-in inputs cannot be rerun standalone"):
                rerun_bundle(opt_bundle, tmp / "rerun-opt-in")

            # Also verify opt-in external Villanueva CSV bundle for causal-state-estimation-benchmark is rejected pre-plan.
            mini_s2 = tmp / "mini_s2.csv"
            mini_s2.write_text(
                'Case,Doppler Label,Time,Velocity\n'
                'c1,Aortic Valve,"0.0, 0.05, 0.10, 0.10, 0.15, 0.20, 0.25, 0.30","0.0, 20.0, 40.0, 40.0, 30.0, 15.0, 5.0, 0.0"\n',
                encoding="utf-8",
            )
            opt_se = tmp / "state-est-opt-in"
            with contextlib.redirect_stdout(io.StringIO()):
                rc_se = cli_main([
                    "causal-state-estimation-benchmark",
                    "--root",
                    ".",
                    "--villanueva-s2",
                    str(mini_s2),
                    "--out",
                    str(opt_se),
                ])
            self.assertEqual(rc_se, 0)
            self.assertTrue(verify_bundle(opt_se, strict=True)["bytes_verified"])
            with self.assertRaisesRegex(InputError, "external opt-in inputs cannot be rerun standalone"):
                rerun_bundle(opt_se, tmp / "rerun-se-opt-in")


if __name__ == "__main__":
    unittest.main()
