"""Fast pure-stdlib inner-loop test runner (~40 s) for active development.

Runs core unit, governance/contract, evidence, and living-subpackage physics,
benchmark, and engineering tests with ``-W error::ResourceWarning`` while
skipping slow subprocess ``rerun_bundle`` test modules, heavy archived
integration suites, and ``@requires_local_evidence`` tests.

``python -m unittest discover -s tests`` and ``scripts/clean_checkout_tests.py``
remain completely intact for full verification.

Usage:
    python3 -B scripts/fast_tests.py
    python3 -B -W error::ResourceWarning scripts/fast_tests.py -v
    python3 -B scripts/fast_tests.py --list
    python3 -B scripts/fast_tests.py tests/test_evidence.py
"""
from __future__ import annotations

import argparse
import ast
import importlib
import sys
import time
import unittest
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
TESTS_DIR = ROOT / "tests"

# Core fast unit, evidence, artifact, and governance/contract test modules.
CORE_FAST_MODULES = (
    "test_artifacts",
    "test_evidence",
    "test_governance_contracts",
    "test_document_map",
    "test_readme_commands",
    "test_schema_parity",
    "test_program_status",
    "test_exchange",
    "test_state_estimation",
    "test_schematics",
    "test_explorer_parity",
    "test_pre_audit_2027_01_09_docs",
)

# Living-subpackage directories under tests/ auto-discovered in the fast loop.
LIVING_TEST_SUBDIRS = ("physics", "benchmarks", "engineering")

# Top-level filename prefixes auto-discovered as living physics/benchmark/engineering suites.
LIVING_TEST_PREFIXES = (
    "test_physics_",
    "test_benchmark_",
    "test_engineering_",
    "test_placental_",
    "test_niche_",
    "test_guo_relaxation",
    "test_avascular_",
    "test_carbon_",
    "test_ekf_",
    "test_evidence_atlas",
)


_FAST_LOCAL_EVIDENCE_SKIP_PREFIX = "skipped in fast inner loop (@requires_local_evidence:"


def _is_slow_rerun_module(path: Path) -> bool:
    """Return True if a test module spawns subprocess rerun_bundle verification."""
    stem = path.stem
    if stem.startswith("test_reproduction"):
        return True
    try:
        source = path.read_text(encoding="utf-8")
    except OSError:
        return False
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "wombmodels.reproduction":
            if any(alias.name == "rerun_bundle" for alias in node.names):
                return True
        elif isinstance(node, ast.Call):
            if (
                (isinstance(node.func, ast.Name) and node.func.id == "rerun_bundle")
                or (isinstance(node.func, ast.Attribute) and node.func.attr == "rerun_bundle")
            ):
                return True
    return False


def _install_local_evidence_skip() -> None:
    """Skip @requires_local_evidence tests in-process without modifying tests/local_evidence.py."""
    def _skip_local_evidence(*names):
        label = ", ".join(f"artifacts/{name}" for name in names) or "artifacts/"
        return unittest.skip(f"{_FAST_LOCAL_EVIDENCE_SKIP_PREFIX} {label})")

    for mod_name in ("local_evidence", "tests.local_evidence"):
        mod = importlib.import_module(mod_name)
        mod.requires_local_evidence = _skip_local_evidence


def _has_package_inits(path: Path, tests_root: Path) -> bool:
    """Return True if every subdirectory between ``tests_root`` and ``path`` contains ``__init__.py``."""
    cur = path.parent
    while cur != tests_root:
        if not (cur / "__init__.py").is_file():
            return False
        cur = cur.parent
    return True


def discover_fast_modules(*, include_archived: bool = False) -> list[str]:
    """Return ordered dotted unittest module names for the fast inner loop."""
    selected: list[str] = []
    seen: set[str] = set()

    def _add(mod_name: str) -> None:
        if mod_name not in seen:
            seen.add(mod_name)
            selected.append(mod_name)

    if include_archived:
        for path in sorted(TESTS_DIR.rglob("test_*.py")):
            if "__pycache__" in path.relative_to(TESTS_DIR).parts:
                continue
            if not _has_package_inits(path, TESTS_DIR):
                continue
            if _is_slow_rerun_module(path):
                continue
            rel = path.relative_to(TESTS_DIR).with_suffix("")
            _add(".".join(rel.parts))
        return selected

    for mod_name in CORE_FAST_MODULES:
        candidate = TESTS_DIR / f"{mod_name}.py"
        if not candidate.is_file():
            warnings.warn(
                f"CORE_FAST_MODULES entry missing under tests/: {mod_name}",
                UserWarning,
                stacklevel=2,
            )
            continue
        if _is_slow_rerun_module(candidate):
            warnings.warn(
                f"CORE_FAST_MODULES entry filtered as slow rerun module: {mod_name}",
                UserWarning,
                stacklevel=2,
            )
            continue
        _add(mod_name)

    for subdir in LIVING_TEST_SUBDIRS:
        sub_path = TESTS_DIR / subdir
        if not sub_path.is_dir():
            continue
        if not (sub_path / "__init__.py").is_file():
            warnings.warn(
                f"Skipping tests/{subdir}/ without __init__.py (add __init__.py to match unittest discover)",
                UserWarning,
                stacklevel=2,
            )
            continue
        for path in sorted(sub_path.rglob("test_*.py")):
            if "__pycache__" in path.relative_to(TESTS_DIR).parts:
                continue
            if not _has_package_inits(path, TESTS_DIR):
                continue
            if _is_slow_rerun_module(path):
                continue
            rel = path.relative_to(TESTS_DIR).with_suffix("")
            _add(".".join(rel.parts))

    for path in sorted(TESTS_DIR.glob("test_*.py")):
        stem = path.stem
        if any(stem.startswith(prefix) for prefix in LIVING_TEST_PREFIXES):
            if not _is_slow_rerun_module(path):
                _add(stem)

    return selected


def _normalize_target(raw_target: str) -> str:
    """Convert a path like tests/test_evidence.py or module name into a dotted module name."""
    candidate = Path(raw_target)
    if candidate.suffix == ".py":
        try:
            rel = candidate.resolve().relative_to(TESTS_DIR.resolve()).with_suffix("")
            return ".".join(rel.parts)
        except ValueError:
            parts = list(candidate.with_suffix("").parts)
            if parts and parts[0] == "tests":
                parts = parts[1:]
            return ".".join(parts)
    if raw_target.startswith("tests."):
        return raw_target[len("tests."):]
    return raw_target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Run fast pure-stdlib unit, physics, benchmark, and governance/contract tests (~40 s)."
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Verbose unittest output (verbosity=2).",
    )
    parser.add_argument(
        "--list", action="store_true",
        help="List selected test modules and exit without running.",
    )
    parser.add_argument(
        "--include-archived", action="store_true",
        help="Include all non-rerun_bundle archived test modules (slower).",
    )
    parser.add_argument(
        "--failfast", action="store_true",
        help="Stop on first failure or error.",
    )
    parser.add_argument(
        "targets", nargs="*",
        help="Optional specific test modules or file paths to run fast.",
    )
    args = parser.parse_args(argv)

    sys.dont_write_bytecode = True
    warnings.simplefilter("error", ResourceWarning)

    for entry in (str(ROOT), str(SRC_DIR), str(TESTS_DIR)):
        if entry not in sys.path:
            sys.path.insert(0, entry)

    modules = (
        [_normalize_target(item) for item in args.targets]
        if args.targets
        else discover_fast_modules(include_archived=args.include_archived)
    )

    if args.list:
        for mod in modules:
            print(mod)
        return 0

    _install_local_evidence_skip()

    t0 = time.perf_counter()
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for mod in modules:
        suite.addTests(loader.loadTestsFromName(mod))

    verbosity = 2 if args.verbose else 1
    runner = unittest.TextTestRunner(verbosity=verbosity, failfast=args.failfast)
    result = runner.run(suite)
    elapsed = time.perf_counter() - t0

    forced_local_skips = sum(
        1
        for _, reason in result.skipped
        if isinstance(reason, str) and reason.startswith(_FAST_LOCAL_EVIDENCE_SKIP_PREFIX)
    )
    print(
        f"fast_tests: {result.testsRun} tests across {len(modules)} modules in {elapsed:.2f}s "
        f"(skipped={len(result.skipped)} [local_evidence={forced_local_skips}], "
        f"failures={len(result.failures)}, errors={len(result.errors)}, "
        f"unexpected_successes={len(result.unexpectedSuccesses)}; "
        "full suite: python3 -B scripts/clean_checkout_tests.py)"
    )
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
