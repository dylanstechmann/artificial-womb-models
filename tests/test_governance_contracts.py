"""Clean-checkout governance & contract hardening tests (stdlib-only)."""
from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

from wombmodels import artifacts, bundle_verification, reproduction, visualizations

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src" / "wombmodels"
EXAMPLES_DIR = ROOT / "examples"
README_PATH = ROOT / "README.md"


def _extract_bundle_kind_literals(src_dir: Path) -> list[tuple[str, str, str]]:
    """Collect (module, target_or_arg, literal) for all bundle-kind definitions in src/wombmodels/*.py."""
    discovered: list[tuple[str, str, str]] = []
    target_names = {"RESULT_KIND", "BUNDLE_KIND", "REPRODUCTION_BUNDLE_KIND"}
    for path in sorted(src_dir.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in target_names:
                        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                            discovered.append((path.name, target.id, node.value.value))
            elif isinstance(node, ast.AnnAssign):
                if isinstance(node.target, ast.Name) and node.target.id in target_names:
                    if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                        discovered.append((path.name, node.target.id, node.value.value))
            elif isinstance(node, ast.Call):
                is_publish = (
                    (isinstance(node.func, ast.Name) and node.func.id == "publish_bundle")
                    or (isinstance(node.func, ast.Attribute) and node.func.attr == "publish_bundle")
                )
                if not is_publish:
                    continue
                for kw in node.keywords:
                    if kw.arg == "kind" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        discovered.append((path.name, "publish_bundle(..., kind=...)", kw.value.value))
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
        self.assertGreaterEqual(len(discovered), 64, "AST sweep discovered unexpectedly few bundle kind literals")
        unregistered = [
            (mod, target, kind)
            for mod, target, kind in discovered
            if kind not in bundle_verification.KNOWN_BUNDLE_KINDS
        ]
        self.assertEqual(
            unregistered,
            [],
            f"Unregistered bundle kinds found in src/wombmodels/*.py: {unregistered}",
        )

    def test_bundle_rerun_and_visualization_registries_preserve_subset_invariants(self):
        known = bundle_verification.KNOWN_BUNDLE_KINDS
        dimensionless = bundle_verification.DIMENSIONLESS_BUNDLE_KINDS
        rerun_kinds = set(reproduction.RERUN_ENTRY_POINTS)
        viz_kinds = set(visualizations.SOURCE_KINDS)

        self.assertEqual(len(reproduction.RERUN_ENTRY_POINTS), 32)
        self.assertTrue(
            rerun_kinds <= known,
            f"RERUN_ENTRY_POINTS outside KNOWN_BUNDLE_KINDS: {sorted(rerun_kinds - known)}",
        )
        self.assertEqual(len(visualizations.SOURCE_KINDS), 17)
        self.assertTrue(
            viz_kinds <= dimensionless,
            f"SOURCE_KINDS outside DIMENSIONLESS_BUNDLE_KINDS: {sorted(viz_kinds - dimensionless)}",
        )
        self.assertTrue(
            dimensionless <= known,
            f"DIMENSIONLESS_BUNDLE_KINDS outside KNOWN_BUNDLE_KINDS: {sorted(dimensionless - known)}",
        )

    def test_every_cli_registered_source_module_is_documented_in_readme_command_reference(self):
        module_to_commands = _extract_cli_source_commands(SRC_DIR / "cli.py")
        self.assertGreaterEqual(len(module_to_commands), 20)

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
        self.assertEqual(len(fixture_paths), 47)
        for fixture_path in fixture_paths:
            with self.subTest(fixture=fixture_path.relative_to(ROOT).as_posix()):
                self.assertFalse(fixture_path.is_symlink(), f"Fixture must not be a symlink: {fixture_path}")
                data, raw = artifacts.read_json(fixture_path)
                self.assertIsInstance(data, dict)
                self.assertGreater(len(raw), 0)


if __name__ == "__main__":
    unittest.main()
