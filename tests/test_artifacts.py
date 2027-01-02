import argparse
import io
import json
import os
import shlex
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from wombmodels import artifacts as artifacts_mod
from wombmodels import cli
from wombmodels.artifacts import (D29_OPT_IN_METADATA_FLAGS, D29_RERUN_ENTRY_POINTS,
                                 EMPIRICAL_BENCHMARK_BUNDLE_KINDS, MAX_JSON_BYTES, MAX_JSON_DEPTH,
                                 MAX_JSON_INTEGER_DIGITS, InputError, _python_implementation_hashes,
                                 decode_json, implementation_hashes, publish_bundle, read_json,
                                 reproduction_plan, sha256)


class ArtifactTests(unittest.TestCase):
    def test_input_size_limit_is_applied_before_reading_whole_file(self):
        class BoundedStream(io.BytesIO):
            def read(self, size=-1):
                self.requested_size = size
                if size < 0 or size > MAX_JSON_BYTES + 1:
                    raise AssertionError("Input was read without the configured byte limit")
                return super().read(size)

        stream = BoundedStream(b" " * (MAX_JSON_BYTES + 100))
        with patch.object(Path, "open", return_value=stream):
            with self.assertRaisesRegex(InputError, "16 MB"):
                read_json(Path("oversized.json"))
        self.assertEqual(stream.requested_size, MAX_JSON_BYTES + 1)
        self.assertTrue(stream.closed)

    def test_finite_json_and_exact_input_bytes_are_preserved(self):
        raw = b'{ "large": 1e300, "small": 1e-300 }\n'
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            source.write_bytes(raw)
            value, saved = read_json(source)
            self.assertEqual(value, {"large": 1e300, "small": 1e-300})
            self.assertEqual(saved, raw)

    def test_exponent_overflow_and_deep_json_have_controlled_errors(self):
        for raw in (b'{"value": 1e999}', b'{"value": -1e999}',
                    b'{"value": ' + b"[" * 5000 + b"0" + b"]" * 5000 + b"}"):
            with self.subTest(raw_prefix=raw[:30]):
                with self.assertRaises(InputError):
                    decode_json(raw)
        for failure in (OverflowError("fixture overflow"), ValueError("fixture number limit")):
            with patch("wombmodels.artifacts.json.loads", side_effect=failure):
                with self.assertRaises(InputError):
                    decode_json(b"{}")

    def test_nesting_limit_has_a_portable_exact_boundary(self):
        raw = b"[" * MAX_JSON_DEPTH + b"0" + b"]" * MAX_JSON_DEPTH
        value = decode_json(raw)
        for _ in range(MAX_JSON_DEPTH):
            self.assertIsInstance(value, list)
            self.assertEqual(len(value), 1)
            value = value[0]
        self.assertEqual(value, 0)
        for raw in (b"[" * (MAX_JSON_DEPTH + 1) + b"0" + b"]" * (MAX_JSON_DEPTH + 1),
                    b'{"value":' * (MAX_JSON_DEPTH + 1) + b"0" + b"}" * (MAX_JSON_DEPTH + 1)):
            with self.subTest(raw_prefix=raw[:30]):
                with patch("wombmodels.artifacts.json.loads") as decoder:
                    with self.assertRaisesRegex(InputError, "nesting limit"):
                        decode_json(raw)
                    decoder.assert_not_called()

    def test_nesting_scan_ignores_strings_and_json_escape_sequences(self):
        text = '[{' * (MAX_JSON_DEPTH + 1) + '}]' * (MAX_JSON_DEPTH + 1)
        expected = {"brackets": text, "quoted": '\\"' + text + '"\\',
                    "escaped": '\\' * 5 + '"' + text}
        raw = json.dumps(expected, ensure_ascii=False).encode("utf-8")
        self.assertEqual(decode_json(raw), expected)
        # A quoted opening bracket must not hide the actual array nesting that
        # follows the closing quote, including an escaped trailing backslash.
        prefix = json.dumps('"\\[{' * 3).encode("utf-8")
        raw = b"[" + prefix + b"," + b"[" * MAX_JSON_DEPTH + b"0" + b"]" * MAX_JSON_DEPTH + b"]"
        with self.assertRaisesRegex(InputError, "nesting limit"):
            decode_json(raw)

    def test_integer_digits_are_bounded_before_integer_conversion(self):
        accepted = "9" * MAX_JSON_INTEGER_DIGITS
        for prefix in ("", "-"):
            raw = ('{"value":' + prefix + accepted + '}').encode()
            self.assertEqual(decode_json(raw), {"value": int(prefix + accepted)})
            raw = ('{"value":' + prefix + accepted + '9}').encode()
            with self.assertRaisesRegex(InputError, "at most.*digits"):
                decode_json(raw)
        # Digit-like text is not a JSON integer and remains ordinary metadata.
        digits = "9" * (MAX_JSON_INTEGER_DIGITS + 1)
        self.assertEqual(decode_json(json.dumps({"text": digits}).encode()), {"text": digits})

    def test_json_rejects_lone_surrogates_without_rejecting_pairs_or_literal_text(self):
        for raw in (br'{"text":["\ud800"]}', br'{"nested":{"\udfff":0}}'):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(InputError, "unpaired Unicode surrogate"):
                    decode_json(raw)
        raw = br'{"\ud83d\ude00":"\ud83d\ude03","literal":"\\ud800"}'
        self.assertEqual(decode_json(raw), {"\U0001f600": "\U0001f603", "literal": r"\ud800"})

    def test_partial_publication_has_no_receipt_and_cannot_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "bundle"
            with patch("wombmodels.artifacts.os.link", side_effect=OSError("fixture filesystem error")):
                with self.assertRaises(OSError):
                    publish_bundle(output, kind="fixture", input_raw=b"{}", files={"a.json": b"{}"}, metadata={})
            self.assertTrue(output.is_dir())
            self.assertFalse((output / "receipt.json").exists())
            with self.assertRaises(InputError):
                publish_bundle(output, kind="fixture", input_raw=b"{}", files={"a.json": b"{}"}, metadata={})

    def test_bundle_paths_cannot_escape_output(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ("../outside.txt", "receipt.json", "a/b.json"):
                with self.assertRaises(InputError):
                    publish_bundle(Path(directory) / "bundle", kind="fixture", input_raw=b"{}",
                                   files={name: b"{}"}, metadata={})

    def test_recursive_implementation_hashes_include_subpackages_and_skip_pycache(self):
        with tempfile.TemporaryDirectory() as directory:
            pkg = Path(directory) / "wombmodels"
            (pkg / "physics").mkdir(parents=True)
            (pkg / "benchmarks" / "__pycache__").mkdir(parents=True)
            (pkg / "__pycache__").mkdir(parents=True)

            top_bytes = b"TOP = 1\n"
            phys_bytes = b"TAU = 2.0\n"
            bench_bytes = b"BENCH = 3\n"
            (pkg / "top.py").write_bytes(top_bytes)
            (pkg / "physics" / "niche.py").write_bytes(phys_bytes)
            (pkg / "benchmarks" / "transport.py").write_bytes(bench_bytes)
            (pkg / "__pycache__" / "stale.py").write_bytes(b"IGNORED = 1\n")
            (pkg / "benchmarks" / "__pycache__" / "nested_stale.py").write_bytes(b"IGNORED = 2\n")
            try:
                (pkg / "symlinked_file.py").symlink_to(pkg / "top.py")
                (pkg / "symlinked_dir").symlink_to(pkg / "physics", target_is_directory=True)
                (pkg / "physics" / "symlink_loop").symlink_to(pkg, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("this platform does not permit creating test symlinks")

            hashes = _python_implementation_hashes(pkg)
            self.assertEqual(
                hashes,
                {
                    "src/wombmodels/benchmarks/transport.py": sha256(bench_bytes),
                    "src/wombmodels/physics/niche.py": sha256(phys_bytes),
                    "src/wombmodels/top.py": sha256(top_bytes),
                },
            )
            # Immediate same-size mutation within the filesystem mtime racy window
            # must never serve a stale digest.
            updated_top_bytes = b"TOP = 2\n"
            self.assertEqual(len(updated_top_bytes), len(top_bytes))
            (pkg / "top.py").write_bytes(updated_top_bytes)
            updated_hashes = _python_implementation_hashes(pkg)
            self.assertEqual(updated_hashes["src/wombmodels/top.py"], sha256(updated_top_bytes))
            live = implementation_hashes()
            self.assertIn("src/wombmodels/artifacts.py", live)
            self.assertTrue(all("__pycache__" not in key for key in live))
            self.assertTrue(all("\\" not in key for key in live))

    def test_d29_empirical_benchmark_reproduction_plans_isolate_opt_in_flags(self):
        plan_default = reproduction_plan("dimensional_placental_transport_benchmark", {}, {})
        self.assertNotIn("--mathiesen", plan_default["command"])
        self.assertEqual(plan_default["inputs"], ["input_manifest.json"])

        plan_opt = reproduction_plan(
            "dimensional_placental_transport_benchmark", {}, {"opt_in_mathiesen_supplied": True}
        )
        self.assertIn("--mathiesen", plan_opt["command"])
        self.assertIn("external opt-in local CSV (not bundled)", plan_opt["inputs"])

        # Cross-kind flag must NEVER bleed into placental transport inputs or command
        plan_cross = reproduction_plan(
            "dimensional_placental_transport_benchmark", {}, {"opt_in_guo_profile_supplied": True}
        )
        self.assertNotIn("--mathiesen", plan_cross["command"])
        self.assertEqual(plan_cross["inputs"], ["input_manifest.json"])

        plan_niche_opt = reproduction_plan(
            "dimensional_niche_relaxation_benchmark", {}, {"opt_in_guo_profile_supplied": True}
        )
        self.assertIn("--guo-profile", plan_niche_opt["command"])
        self.assertIn("external opt-in local CSV (not bundled)", plan_niche_opt["inputs"])

        plan_niche_cross = reproduction_plan(
            "dimensional_niche_relaxation_benchmark", {}, {"opt_in_mathiesen_supplied": True}
        )
        self.assertNotIn("--guo-profile", plan_niche_cross["command"])
        self.assertEqual(plan_niche_cross["inputs"], ["input_manifest.json"])

        # Standardized opt_in_external_input_supplied works for all six empirical benchmark kinds
        for kind, flag in (
            ("dimensional_placental_transport_benchmark", "--mathiesen"),
            ("dimensional_niche_relaxation_benchmark", "--guo-profile"),
            ("dimensional_avascular_diffusion_benchmark", "--bondarenko-dims"),
            ("dimensional_carbon_partitioning_benchmark", "--solmonson-fig2"),
            ("dimensional_ap_oxygenator_benchmark", "--hoyos-xml"),
            ("dimensional_causal_state_estimation_benchmark", "--villanueva-s2"),
            ("dimensional_closed_loop_ap_control_benchmark", "--scenario-config"),
            ("dimensional_benchtop_mcl_audit", "--mcl-csv"),
            ("engineering_requirements_traceability_audit", "--rtm-config"),
        ):
            plan_std = reproduction_plan(kind, {}, {"opt_in_external_input_supplied": True})
            self.assertIn(flag, plan_std["command"])
            self.assertNotIn("entry_point", plan_std)
            self.assertNotIn("input_mapping", plan_std)
            self.assertNotIn("report_kind", plan_std)

        for kind, flag in (
            ("dimensional_placental_transport_benchmark", "--mathiesen"),
            ("dimensional_niche_relaxation_benchmark", "--guo-profile"),
        ):
            plan_std = reproduction_plan(kind, {}, {"opt_in_external_input_supplied": True})
            self.assertIn("external opt-in local CSV (not bundled)", plan_std["inputs"])

        # Module 3A/3B opt_in_external_input_supplied commands parse cleanly through live CLI parser
        captured = {}

        def _capture_parser(parser_self, args=None, namespace=None):
            captured["parser"] = parser_self
            raise RuntimeError("stop-before-dispatch")

        with patch.object(argparse.ArgumentParser, "parse_args", _capture_parser):
            try:
                cli.main(["--help"])
            except RuntimeError:
                pass
        live_parser = captured["parser"]
        for kind, expected_flags in (
            (
                "dimensional_ap_oxygenator_benchmark",
                (
                    "--hoyos-xml", "--blauvelt-xml", "--blauvelt-docx",
                    "--schubert-xml", "--heyer2025-xml", "--heyer2026-xml",
                ),
            ),
            (
                "dimensional_causal_state_estimation_benchmark",
                ("--mathiesen", "--villanueva-s2"),
            ),
            (
                "dimensional_closed_loop_ap_control_benchmark",
                ("--scenario-config", "--cao-xml", "--castaldi-xml", "--kosaka-xml", "--charest-xml"),
            ),
            (
                "dimensional_benchtop_mcl_audit",
                ("--mcl-csv", "--calibration-json", "--rig-config"),
            ),
            (
                "engineering_requirements_traceability_audit",
                ("--rtm-config",),
            ),
        ):
            plan_ext = reproduction_plan(kind, {}, {"opt_in_external_input_supplied": True})
            tokens = shlex.split(plan_ext["command"])
            self.assertEqual(tokens[0], "wombmodels")
            parsed = live_parser.parse_args(tokens[1:])
            self.assertTrue(getattr(parsed, "command", None))
            for flag in expected_flags:
                self.assertIn(flag, tokens)

        # Specific Module 3A / Module 2B flags paired with opt_in_external_input_supplied avoid spurious flags
        plan_ap_specific = reproduction_plan(
            "dimensional_ap_oxygenator_benchmark",
            {},
            {"opt_in_hoyos_xml_supplied": True, "opt_in_external_input_supplied": True},
        )
        self.assertIn("--hoyos-xml", plan_ap_specific["command"])
        self.assertNotIn("--schubert-xml", plan_ap_specific["command"])
        self.assertNotIn("entry_point", plan_ap_specific)

        plan_cp_specific = reproduction_plan(
            "dimensional_carbon_partitioning_benchmark",
            {},
            {"opt_in_solmonson_fig2_supplied": True, "opt_in_external_input_supplied": True},
        )
        self.assertIn("--solmonson-fig2", plan_cp_specific["command"])
        self.assertNotIn("--solmonson-edfig5", plan_cp_specific["command"])
        self.assertNotIn("entry_point", plan_cp_specific)

        # Clean-checkout D29 plans carry full rerun_contracts; opt-in or artifacts/ omit them
        d29_contracts = (
            ("dimensional_placental_transport_benchmark", "placental-transport-benchmark/1", "opt_in_mathiesen_supplied"),
            ("dimensional_niche_relaxation_benchmark", "niche-relaxation-benchmark/1", "opt_in_guo_profile_supplied"),
            ("dimensional_avascular_diffusion_benchmark", "avascular-diffusion-benchmark/1", "opt_in_bondarenko_dims_supplied"),
            ("dimensional_carbon_partitioning_benchmark", "carbon-partitioning-benchmark/1", "opt_in_solmonson_fig2_supplied"),
            ("dimensional_ap_oxygenator_benchmark", "ap-oxygenator-benchmark/1", "opt_in_hoyos_xml_supplied"),
            ("dimensional_causal_state_estimation_benchmark", "causal-state-estimation-benchmark/1", "opt_in_mathiesen_supplied"),
            ("dimensional_closed_loop_ap_control_benchmark", "closed-loop-ap-control-benchmark/1", "opt_in_scenario_config_supplied"),
            ("dimensional_benchtop_mcl_audit", "benchtop-mcl-audit/1", "opt_in_mcl_csv_supplied"),
            ("dimensional_vascular_onset_benchmark", "vascular-onset-benchmark/1", None),
            ("dimensional_oed_test_matrix_benchmark", "oed-test-matrix-benchmark/1", None),
            ("engineering_requirements_traceability_audit", "rtm-audit/1", "opt_in_rtm_config_supplied"),
        )
        for kind, entry_point, opt_flag in d29_contracts:
            with self.subTest(d29_kind=kind):
                clean = reproduction_plan(kind, {}, {})
                self.assertEqual(clean["entry_point"], entry_point)
                self.assertEqual(clean["inputs"], ["input_manifest.json"])
                self.assertEqual(clean["input_mapping"], {"input_manifest.json": "input_manifest.json"})
                self.assertEqual(clean["report_kind"], "synthetic_bundle_reproduction_check")

                if opt_flag is not None:
                    opt_specific = reproduction_plan(kind, {}, {opt_flag: True})
                    self.assertNotIn("entry_point", opt_specific)
                    self.assertNotIn("input_mapping", opt_specific)
                    self.assertNotIn("report_kind", opt_specific)

                artifacts_plan = reproduction_plan(kind, {}, {"artifacts_directory_consulted": True})
                self.assertNotIn("entry_point", artifacts_plan)
                self.assertNotIn("input_mapping", artifacts_plan)
                self.assertNotIn("report_kind", artifacts_plan)

    def test_d29_exported_contracts_match_empirical_bundle_kinds(self):
        self.assertEqual(set(D29_RERUN_ENTRY_POINTS), EMPIRICAL_BENCHMARK_BUNDLE_KINDS)
        self.assertEqual(set(D29_OPT_IN_METADATA_FLAGS), EMPIRICAL_BENCHMARK_BUNDLE_KINDS)
        self.assertEqual(len(D29_RERUN_ENTRY_POINTS), 11)
        self.assertEqual(len(D29_OPT_IN_METADATA_FLAGS["dimensional_ap_oxygenator_benchmark"]), 6)
        self.assertEqual(len(D29_OPT_IN_METADATA_FLAGS["dimensional_causal_state_estimation_benchmark"]), 2)
        self.assertEqual(len(D29_OPT_IN_METADATA_FLAGS["dimensional_closed_loop_ap_control_benchmark"]), 5)
        self.assertEqual(len(D29_OPT_IN_METADATA_FLAGS["dimensional_benchtop_mcl_audit"]), 3)
        self.assertEqual(len(D29_OPT_IN_METADATA_FLAGS["dimensional_vascular_onset_benchmark"]), 0)
        self.assertEqual(len(D29_OPT_IN_METADATA_FLAGS["dimensional_oed_test_matrix_benchmark"]), 0)
        self.assertEqual(len(D29_OPT_IN_METADATA_FLAGS["engineering_requirements_traceability_audit"]), 1)

    def test_sha256_stat_cache_population_hit_invalidation_and_eviction(self):
        if os.name == "nt":
            self.skipTest("stat cache is intentionally disabled on Windows")
        with tempfile.TemporaryDirectory() as directory:
            pkg = Path(directory) / "pkg"
            pkg.mkdir()
            target = pkg / "mod.py"
            payload_v1 = b"X = 1\n"
            target.write_bytes(payload_v1)
            st1 = os.lstat(target)
            if st1.st_ino == 0:
                self.skipTest("filesystem reports st_ino == 0; stat cache disabled")
            future_ns = max(st1.st_mtime_ns, st1.st_ctime_ns) + artifacts_mod._SHA256_RACY_WINDOW_NS + 10_000_000_000
            saved_cache = dict(artifacts_mod._SHA256_STAT_CACHE)
            try:
                artifacts_mod._SHA256_STAT_CACHE.clear()
                # 1. Stable call populates cache
                with patch("wombmodels.artifacts.time.time_ns", return_value=future_ns):
                    h1 = _python_implementation_hashes(pkg)
                self.assertEqual(h1["src/wombmodels/mod.py"], sha256(payload_v1))
                self.assertIn(os.fspath(target), artifacts_mod._SHA256_STAT_CACHE)

                # 2. Second stable call hits cache without re-opening the file
                with (
                    patch("wombmodels.artifacts.time.time_ns", return_value=future_ns),
                    patch("wombmodels.artifacts.os.open", side_effect=AssertionError("expected stat cache hit")),
                ):
                    h2 = _python_implementation_hashes(pkg)
                self.assertEqual(h2, h1)

                # 3. File modification invalidates cache entry (different size/mtime)
                payload_v2 = b"X = 2000\n"
                target.write_bytes(payload_v2)
                st2 = os.lstat(target)
                future_ns2 = max(st2.st_mtime_ns, st2.st_ctime_ns) + artifacts_mod._SHA256_RACY_WINDOW_NS + 10_000_000_000
                with patch("wombmodels.artifacts.time.time_ns", return_value=future_ns2):
                    h3 = _python_implementation_hashes(pkg)
                self.assertEqual(h3["src/wombmodels/mod.py"], sha256(payload_v2))

                # 4. Cache eviction clears when >= 4096 entries
                artifacts_mod._SHA256_STAT_CACHE.clear()
                for i in range(4096):
                    artifacts_mod._SHA256_STAT_CACHE[f"/fake/{i}.py"] = ((0, 0, 0, 0, 0), "0" * 64)
                with patch("wombmodels.artifacts.time.time_ns", return_value=future_ns2):
                    _python_implementation_hashes(pkg)
                self.assertEqual(len(artifacts_mod._SHA256_STAT_CACHE), 1)
                self.assertIn(os.fspath(target), artifacts_mod._SHA256_STAT_CACHE)
            finally:
                artifacts_mod._SHA256_STAT_CACHE.clear()
                artifacts_mod._SHA256_STAT_CACHE.update(saved_cache)

    def test_read_json_and_publish_bundle_reject_symlinks_and_invalid_parents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real = root / "real.json"
            real.write_text('{"ok": true}\n', encoding="utf-8")
            with self.assertRaisesRegex(InputError, "regular file"):
                read_json(root)
            link = root / "link.json"
            try:
                link.symlink_to(real)
            except (OSError, NotImplementedError):
                pass
            else:
                with self.assertRaisesRegex(InputError, "non-symlink"):
                    read_json(link)
            file_parent = root / "not_a_dir"
            file_parent.write_bytes(b"x")
            with self.assertRaisesRegex(InputError, "not a directory"):
                publish_bundle(file_parent / "out", kind="fixture", input_raw=b"{}", files={"a.json": b"{}"}, metadata={})
            for bad_dest in (Path("."), Path("..")):
                with self.assertRaisesRegex(InputError, "invalid"):
                    publish_bundle(bad_dest, kind="fixture", input_raw=b"{}", files={"a.json": b"{}"}, metadata={})
            real_dir = root / "real_dir"
            real_dir.mkdir()
            link_dir = root / "link_dir"
            try:
                link_dir.symlink_to(real_dir, target_is_directory=True)
            except (OSError, NotImplementedError):
                pass
            else:
                with self.assertRaisesRegex(InputError, "symlinked parent"):
                    publish_bundle(link_dir / "out", kind="fixture", input_raw=b"{}", files={"a.json": b"{}"}, metadata={})

    def test_implementation_hashes_shallow_file_guard_and_containment_hardening(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # Shallow __file__ guard in implementation_hashes must not raise IndexError
            with (
                patch.object(artifacts_mod, "__file__", "/artifacts.py"),
                patch.object(artifacts_mod, "_python_implementation_hashes", return_value={"src/wombmodels/a.py": "0" * 64}) as mock_walk,
            ):
                hashes = implementation_hashes()
            self.assertEqual(hashes, {"src/wombmodels/a.py": "0" * 64})
            mock_walk.assert_called_once()

            # check_tracked_containment rejects leaf symlinks and symlink loops as InputError without leaking host path
            sub = root / "sub"
            sub.mkdir()
            real = sub / "data.json"
            real.write_text("{}\n", encoding="utf-8")
            leaf_link = sub / "leaf.json"
            loop_a = sub / "loop_a"
            loop_b = sub / "loop_b"
            try:
                leaf_link.symlink_to(real)
                loop_a.symlink_to(loop_b)
                loop_b.symlink_to(loop_a)
            except (OSError, NotImplementedError):
                pass
            else:
                with self.assertRaisesRegex(InputError, "non-symlink"):
                    artifacts_mod.check_tracked_containment(leaf_link, root, "leaf_fixture")
                with self.assertRaises(InputError) as cm:
                    artifacts_mod.check_tracked_containment(loop_a, root, "loop_fixture")
                self.assertNotIn(str(root), str(cm.exception))

        # Every tracked_inputs entry in D29_BENCHMARK_SPECS resolves from canonical D29_TRACKED_INPUT_PATHS
        canonical_values = set(artifacts_mod.D29_TRACKED_INPUT_PATHS.values())
        for kind, spec in artifacts_mod.D29_BENCHMARK_SPECS.items():
            for rel in spec.tracked_inputs:
                self.assertIn(rel, canonical_values, f"unregistered tracked input {rel} on {kind}")


if __name__ == "__main__":
    unittest.main()
