"""Clean-checkout governance & contract hardening tests (stdlib-only)."""
from __future__ import annotations

import argparse
import ast
import contextlib
import importlib.util
import io
import re
import shlex
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wombmodels import artifacts, bundle_verification, cli, reproduction, visualizations

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src" / "wombmodels"
EXAMPLES_DIR = ROOT / "examples"
README_PATH = ROOT / "README.md"


def _extract_bundle_kind_literals(src_dir: Path) -> list[tuple[str, str, str]]:
    """Collect (rel_module, target_or_arg, literal) for all bundle-kind definitions under src/wombmodels/**/*.py."""
    discovered: list[tuple[str, str, str]] = []
    target_names = {"RESULT_KIND", "BUNDLE_KIND", "REPRODUCTION_BUNDLE_KIND"}
    py_paths = sorted(
        (
            path
            for path in src_dir.rglob("*.py")
            if path.is_file() and "__pycache__" not in path.relative_to(src_dir).parts
        ),
        key=lambda path: path.relative_to(src_dir).as_posix(),
    )
    for path in py_paths:
        rel_name = path.relative_to(src_dir).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in target_names:
                        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                            discovered.append((rel_name, target.id, node.value.value))
            elif isinstance(node, ast.AnnAssign):
                if isinstance(node.target, ast.Name) and node.target.id in target_names:
                    if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                        discovered.append((rel_name, node.target.id, node.value.value))
            elif isinstance(node, ast.Call):
                is_publish = (
                    (isinstance(node.func, ast.Name) and node.func.id == "publish_bundle")
                    or (isinstance(node.func, ast.Attribute) and node.func.attr == "publish_bundle")
                )
                if not is_publish:
                    continue
                for kw in node.keywords:
                    if kw.arg == "kind" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        discovered.append((rel_name, "publish_bundle(..., kind=...)", kw.value.value))
    return discovered


def _extract_cli_source_commands(cli_path: Path) -> dict[str, set[str]]:
    """Map every *_source module imported in cli.py to the CLI subcommand(s) invoking its symbol."""
    tree = ast.parse(cli_path.read_text(encoding="utf-8"), filename=str(cli_path))
    symbol_to_module: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.endswith("_source"):
            for alias in node.names:
                symbol_to_module[alias.asname or alias.name] = node.module

    module_to_commands: dict[str, set[str]] = {mod: set() for mod in symbol_to_module.values()}
    registered_parsers: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_parser":
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                registered_parsers.add(node.args[0].value)
        if isinstance(node, ast.If):
            test = node.test
            if (
                isinstance(test, ast.Compare)
                and isinstance(test.left, ast.Attribute)
                and isinstance(test.left.value, ast.Name)
                and test.left.value.id == "args"
                and test.left.attr == "command"
                and len(test.ops) == 1
                and isinstance(test.ops[0], ast.Eq)
                and len(test.comparators) == 1
                and isinstance(test.comparators[0], ast.Constant)
                and isinstance(test.comparators[0].value, str)
            ):
                cmd = test.comparators[0].value
                for body_node in node.body:
                    for sub in ast.walk(body_node):
                        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                            mod = symbol_to_module.get(sub.func.id)
                            if mod is not None:
                                module_to_commands[mod].add(cmd)

    for mod, cmds in module_to_commands.items():
        if not cmds <= registered_parsers:
            raise AssertionError(f"{mod} maps to unregistered parser(s): {cmds - registered_parsers}")
    return module_to_commands


class GovernanceContractTests(unittest.TestCase):
    def test_all_source_bundle_kind_literals_are_registered_in_known_bundle_kinds(self):
        discovered = _extract_bundle_kind_literals(SRC_DIR)
        self.assertGreaterEqual(len(discovered), 96, "AST sweep discovered unexpectedly few bundle kind literals")
        unregistered = [
            (mod, target, kind)
            for mod, target, kind in discovered
            if kind not in bundle_verification.KNOWN_BUNDLE_KINDS
        ]
        self.assertEqual(
            unregistered,
            [],
            f"Unregistered bundle kinds found in src/wombmodels/**/*.py: {unregistered}",
        )

    def test_bundle_kind_ast_sweep_recurses_into_subpackages_and_skips_pycache(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / "wombmodels"
            (pkg / "physics").mkdir(parents=True)
            (pkg / "benchmarks" / "__pycache__").mkdir(parents=True)
            (pkg / "physics" / "sample.py").write_text(
                'RESULT_KIND = "sample_physics_kind"\n',
                encoding="utf-8",
            )
            (pkg / "benchmarks" / "bench.py").write_text(
                'def run():\n    publish_bundle(out, kind="sample_bench_kind")\n',
                encoding="utf-8",
            )
            (pkg / "benchmarks" / "__pycache__" / "ignored.py").write_text(
                'RESULT_KIND = "ignored_cache_kind"\n',
                encoding="utf-8",
            )
            found = _extract_bundle_kind_literals(pkg)
            self.assertEqual(
                found,
                [
                    ("benchmarks/bench.py", "publish_bundle(..., kind=...)", "sample_bench_kind"),
                    ("physics/sample.py", "RESULT_KIND", "sample_physics_kind"),
                ],
            )

    def test_bundle_rerun_and_visualization_registries_preserve_subset_invariants(self):
        known = bundle_verification.KNOWN_BUNDLE_KINDS
        dimensionless = bundle_verification.DIMENSIONLESS_BUNDLE_KINDS
        dimensional = bundle_verification.DIMENSIONAL_BUNDLE_KINDS
        synth_dim = artifacts.SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS
        empirical_dim = artifacts.EMPIRICAL_BENCHMARK_BUNDLE_KINDS
        rerun_kinds = set(reproduction.RERUN_ENTRY_POINTS)
        viz_kinds = set(visualizations.SOURCE_KINDS)
        dim_viz_kinds = set(visualizations.DIMENSIONAL_SOURCE_KINDS)

        self.assertGreaterEqual(len(reproduction.RERUN_ENTRY_POINTS), 50)
        self.assertTrue(
            rerun_kinds <= known,
            f"RERUN_ENTRY_POINTS outside KNOWN_BUNDLE_KINDS: {sorted(rerun_kinds - known)}",
        )
        self.assertGreaterEqual(len(visualizations.SOURCE_KINDS), 17)
        self.assertGreaterEqual(len(visualizations.DIMENSIONAL_SOURCE_KINDS), 4)
        self.assertGreaterEqual(len(dimensional), 17)
        self.assertEqual(synth_dim | empirical_dim, dimensional)
        self.assertTrue(synth_dim.isdisjoint(empirical_dim))
        self.assertTrue(empirical_dim <= known)
        self.assertTrue(empirical_dim.isdisjoint(dimensionless))
        self.assertTrue(
            viz_kinds <= dimensionless,
            f"SOURCE_KINDS outside DIMENSIONLESS_BUNDLE_KINDS: {sorted(viz_kinds - dimensionless)}",
        )
        self.assertTrue(
            dim_viz_kinds <= synth_dim,
            f"DIMENSIONAL_SOURCE_KINDS outside SYNTHETIC_DIMENSIONAL_BUNDLE_KINDS: {sorted(dim_viz_kinds - synth_dim)}",
        )
        self.assertTrue(
            dimensionless <= known,
            f"DIMENSIONLESS_BUNDLE_KINDS outside KNOWN_BUNDLE_KINDS: {sorted(dimensionless - known)}",
        )
        self.assertTrue(
            dimensional <= known,
            f"DIMENSIONAL_BUNDLE_KINDS outside KNOWN_BUNDLE_KINDS: {sorted(dimensional - known)}",
        )
        self.assertTrue(
            dimensional.isdisjoint(dimensionless),
            f"DIMENSIONAL_BUNDLE_KINDS overlaps DIMENSIONLESS_BUNDLE_KINDS: {sorted(dimensional & dimensionless)}",
        )

    def test_every_cli_registered_source_module_is_documented_in_readme_command_reference(self):
        module_to_commands = _extract_cli_source_commands(SRC_DIR / "cli.py")
        self.assertGreaterEqual(len(module_to_commands), 37)

        readme_text = README_PATH.read_text(encoding="utf-8")
        reference = readme_text[
            readme_text.index("### Command reference"):readme_text.index("### Source audits and intake notes")
        ]
        documented = set(re.findall(r"^\| `([a-z0-9-]+)` \|", reference, re.M))

        missing = {}
        for mod, cmds in sorted(module_to_commands.items()):
            if not cmds:
                missing[mod] = ["<no CLI command dispatch found>"]
                continue
            undocumented = sorted(cmd for cmd in cmds if cmd not in documented or f"| `{cmd}` |" not in reference)
            if undocumented:
                missing[mod] = undocumented
        self.assertEqual(
            missing,
            {},
            f"CLI-registered *_source.py modules missing from README Command reference: {missing}",
        )

    def test_all_example_json_fixtures_pass_bounded_read_json(self):
        fixture_paths = sorted(
            list(EXAMPLES_DIR.glob("*.json")) + list(EXAMPLES_DIR.glob("settlement-*/*.json"))
        )
        self.assertGreaterEqual(len(fixture_paths), 51)
        for fixture_path in fixture_paths:
            with self.subTest(fixture=fixture_path.relative_to(ROOT).as_posix()):
                self.assertFalse(fixture_path.is_symlink(), f"Fixture must not be a symlink: {fixture_path}")
                data, raw = artifacts.read_json(fixture_path)
                self.assertIsInstance(data, dict)
                self.assertGreater(len(raw), 0)

    def test_all_known_bundle_kinds_have_valid_reproduction_command_templates_matching_live_cli(self):
        captured: dict[str, argparse.ArgumentParser] = {}

        def _capture_parser(parser_self, args=None, namespace=None):
            captured["parser"] = parser_self
            raise RuntimeError("stop-before-dispatch")

        with mock.patch.object(argparse.ArgumentParser, "parse_args", _capture_parser):
            try:
                cli.main(["--help"])
            except RuntimeError:
                pass
        live_parser = captured["parser"]

        known = sorted(bundle_verification.KNOWN_BUNDLE_KINDS)
        self.assertGreaterEqual(len(known), 71)
        for kind in known:
            with self.subTest(bundle_kind=kind):
                plan = artifacts.reproduction_plan(kind, {}, {})
                cmd = plan["command"]
                self.assertFalse(
                    cmd.startswith("no recorded command template"),
                    f"Missing reproduction command template for {kind}: {cmd}",
                )
                tokens = shlex.split(cmd)
                if tokens[0] == "wombmodels":
                    parsed = live_parser.parse_args(tokens[1:])
                    self.assertTrue(getattr(parsed, "command", None))
                elif tokens[:3] == ["python", "-m", "wombmodels.schematics"]:
                    self.assertEqual(len(tokens), 7)
                    self.assertEqual(tokens[3], "--config")
                    self.assertEqual(tokens[5], "--out")
                elif tokens[:3] == ["python", "-m", "wombmodels.program_status"]:
                    self.assertEqual(len(tokens), 9)
                    self.assertEqual(tokens[3], "--register")
                    self.assertEqual(tokens[5], "--root")
                    self.assertEqual(tokens[7], "--out")
                elif tokens[:3] == ["python", "-I", "-B"]:
                    self.assertIn("--entry-point", tokens)
                    ep = tokens[tokens.index("--entry-point") + 1]
                    self.assertIn(ep, reproduction.RERUN_ENTRY_POINTS.values())
                else:
                    self.fail(f"Unexpected reproduction command format for {kind}: {cmd}")

        # Opt-in external benchmark templates must also parse cleanly through the live CLI parser.
        for kind, meta in (
            ("dimensional_placental_transport_benchmark", {"opt_in_mathiesen_supplied": True}),
            ("dimensional_niche_relaxation_benchmark", {"opt_in_guo_profile_supplied": True}),
            ("dimensional_avascular_diffusion_benchmark", {"opt_in_bondarenko_dims_supplied": True}),
            ("dimensional_carbon_partitioning_benchmark", {"opt_in_solmonson_fig2_supplied": True}),
            ("dimensional_carbon_partitioning_benchmark", {"opt_in_solmonson_edfig5_supplied": True}),
            (
                "dimensional_carbon_partitioning_benchmark",
                {"opt_in_solmonson_fig2_supplied": True, "opt_in_solmonson_edfig5_supplied": True},
            ),
            (
                "dimensional_ap_oxygenator_benchmark",
                {
                    "opt_in_hoyos_xml_supplied": True,
                    "opt_in_blauvelt_xml_supplied": True,
                    "opt_in_blauvelt_docx_supplied": True,
                    "opt_in_schubert_xml_supplied": True,
                    "opt_in_heyer2025_xml_supplied": True,
                    "opt_in_heyer2026_xml_supplied": True,
                },
            ),
            (
                "dimensional_causal_state_estimation_benchmark",
                {
                    "opt_in_mathiesen_supplied": True,
                    "opt_in_villanueva_s2_supplied": True,
                },
            ),
            (
                "dimensional_closed_loop_ap_control_benchmark",
                {
                    "opt_in_scenario_config_supplied": True,
                    "opt_in_cao_xml_supplied": True,
                    "opt_in_castaldi_xml_supplied": True,
                    "opt_in_kosaka_xml_supplied": True,
                    "opt_in_charest_xml_supplied": True,
                },
            ),
            (
                "dimensional_benchtop_mcl_audit",
                {
                    "opt_in_mcl_csv_supplied": True,
                    "opt_in_calibration_json_supplied": True,
                    "opt_in_rig_config_json_supplied": True,
                },
            ),
            (
                "engineering_requirements_traceability_audit",
                {
                    "opt_in_rtm_config_supplied": True,
                },
            ),
        ):
            with self.subTest(opt_in_bundle_kind=kind, meta=meta):
                opt_cmd = artifacts.reproduction_plan(kind, {}, meta)["command"]
                opt_tokens = shlex.split(opt_cmd)
                self.assertEqual(opt_tokens[0], "wombmodels")
                parsed_opt = live_parser.parse_args(opt_tokens[1:])
                self.assertTrue(getattr(parsed_opt, "command", None))

        # Negative probe: omitting a required CLI flag must be rejected by the live parser.
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            live_parser.parse_args(["audit-inventory", "--root", "."])
        self.assertEqual(raised.exception.code, 2)

    def test_readme_d12_table_covers_all_t17_through_t39_and_cli_references(self):
        readme_text = README_PATH.read_text(encoding="utf-8")
        section_start = readme_text.index("### In silico design and modeling")
        section_end = readme_text.index("\nT32 proves", section_start)
        table_block = readme_text[section_start:section_end]

        rows: dict[str, str] = {}
        for line in table_block.splitlines():
            match = re.match(r"^\|\s*(T\d{2})\s*\|[^|]+\|\s*(.+?)\s*\|$", line)
            if match:
                rows[match.group(1)] = match.group(2)

        expected_tasks = [f"T{n}" for n in range(17, 40)]
        self.assertEqual(list(rows.keys()), expected_tasks)

        expected_cli_by_task = {
            "T19": "growth-scaling-model",
            "T20": "spatial-delivery-model",
            "T21": "whole-path-twin",
            "T22": "growth-mechanics-model",
            "T23": "mechanical-twin-model",
            "T24": "acquisition-spec-model",
            "T25": "platform-requirements-model",
            "T27": "reciprocal-twin-model",
            "T28": "sensor-failover-model",
            "T29": "common-cause-fault-model",
            "T30": "multi-unit-contention-model",
            "T31": "transition-demand-model",
            "T32": "station-observability-model",
            "T33": "cue-divergence-model",
            "T34": "mechanical-cue-model",
            "T35": "shunt-redistribution-model",
            "T36": "ovine-partial-support-model",
            "T37": "ovine-support-extensions-model",
            "T38": "ovine-observability-model",
            "T39": "ovine-handoff-compatibility-model",
        }
        for tid, cmd in expected_cli_by_task.items():
            self.assertIn(f"`{cmd}`", rows[tid], f"{tid} row missing CLI command `{cmd}`")

        for tid, where_cell in rows.items():
            for link_target in re.findall(r"\]\(([^)]+)\)", where_cell):
                self.assertTrue(
                    (ROOT / link_target).is_file(),
                    f"README D12 table {tid} points to missing file: {link_target}",
                )

    def test_fast_tests_runner_ast_filter_and_living_subpackage_discovery(self):
        spec = importlib.util.spec_from_file_location("wombmodels_fast_tests_check", ROOT / "scripts/fast_tests.py")
        fast_tests = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fast_tests)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            (tdir / "physics").mkdir()
            (tdir / "benchmarks").mkdir()
            (tdir / "engineering").mkdir()
            (tdir / "physics" / "__init__.py").write_text("", encoding="utf-8")
            (tdir / "benchmarks" / "__init__.py").write_text("", encoding="utf-8")
            # Intentionally omit __init__.py in engineering/ to verify warning & skip parity with unittest discover
            (tdir / "engineering" / "test_missing_init.py").write_text("import unittest\n", encoding="utf-8")
            const_only = tdir / "benchmarks" / "test_const_import.py"
            const_only.write_text(
                "from wombmodels.reproduction import RERUN_ENTRY_POINTS\n"
                "assert RERUN_ENTRY_POINTS\n",
                encoding="utf-8",
            )
            rerun_user = tdir / "benchmarks" / "test_calls_rerun.py"
            rerun_user.write_text(
                "from wombmodels.reproduction import rerun_bundle\n"
                "def go(): rerun_bundle(None, None)\n",
                encoding="utf-8",
            )
            phys_unit = tdir / "physics" / "test_niche_unit.py"
            phys_unit.write_text("import unittest\n", encoding="utf-8")
            bad_syntax = tdir / "broken_syntax.py"
            bad_syntax.write_text("def broken(:\n", encoding="utf-8")

            self.assertFalse(fast_tests._is_slow_rerun_module(const_only))
            self.assertTrue(fast_tests._is_slow_rerun_module(rerun_user))
            self.assertFalse(fast_tests._is_slow_rerun_module(phys_unit))
            with self.assertRaises(SyntaxError):
                fast_tests._is_slow_rerun_module(bad_syntax)

            with (
                mock.patch.object(fast_tests, "TESTS_DIR", tdir),
                mock.patch.object(fast_tests, "CORE_FAST_MODULES", ("missing_core_mod",)),
                self.assertWarns(UserWarning),
            ):
                discovered = fast_tests.discover_fast_modules()
            self.assertIn("physics.test_niche_unit", discovered)
            self.assertIn("benchmarks.test_const_import", discovered)
            self.assertNotIn("benchmarks.test_calls_rerun", discovered)
            self.assertNotIn("engineering.test_missing_init", discovered)

        # Live repo discovery and --list CLI smoke check
        live_mods = fast_tests.discover_fast_modules()
        self.assertIn("test_placental_transport_benchmark", live_mods)
        self.assertIn("test_niche_relaxation_benchmark", live_mods)
        self.assertIn("test_avascular_diffusion_benchmark", live_mods)
        self.assertIn("test_carbon_partitioning_benchmark", live_mods)
        self.assertIn("benchmarks.test_d29_parity_and_hygiene", live_mods)
        self.assertIn("engineering.test_ap_oxygenator_benchmark", live_mods)
        self.assertIn("engineering.test_ekf_state_estimation_benchmark", live_mods)
        self.assertIn("engineering.test_closed_loop_ap_control_benchmark", live_mods)
        self.assertIn("engineering.test_mcl_benchtop_audit", live_mods)
        self.assertIn("engineering.test_oed_and_rtm_benchmarks", live_mods)
        self.assertIn("physics.test_vascular_onset_benchmark", live_mods)
        self.assertIn("test_explorer_parity", live_mods)
        self.assertIn("test_pre_audit_2027_01_09_docs", live_mods)
        self.assertNotIn("test_reproduction", live_mods)
        self.assertNotIn("test_reproduction_d29_benchmarks", live_mods)
        list_buf = io.StringIO()
        with contextlib.redirect_stdout(list_buf):
            rc = fast_tests.main(["--list"])
        self.assertEqual(rc, 0)
        self.assertIn("test_governance_contracts", list_buf.getvalue().splitlines())


if __name__ == "__main__":
    unittest.main()
