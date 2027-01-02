"""Run the test suite against what a clean clone of the working tree would contain.

CI sees only the files git tracks, with .gitattributes applied. Running the tests in the
working tree can hide failures that depend on untracked local files (``artifacts/``) or
on line endings. This script exports tracked files with their current working-tree
edits, including staged additions but excluding untracked files, and runs tests there.
A temporary Git directory, index and object store keep repository metadata untouched.

Usage: python scripts/clean_checkout_tests.py [--keep] [-- UNITTEST_ARGS...]
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*args: str, env: dict, stdout=subprocess.PIPE) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], env=env, stdout=stdout,
                          stderr=subprocess.PIPE, check=True)


def export_working_tree(destination: Path, scratch: Path) -> str:
    """Write the clean-checkout view of the working tree into ``destination``."""
    current_env = os.environ.copy()

    def repo_path(*args: str) -> Path:
        raw = git("rev-parse", *args, env=current_env).stdout.rstrip(b"\r\n")
        return ROOT / os.fsdecode(raw)

    git_dir = repo_path("--git-dir")
    common_dir = repo_path("--git-common-dir")
    scratch_index = scratch / "index"
    env = dict(current_env, GIT_DIR=str(scratch), GIT_COMMON_DIR=str(common_dir),
               GIT_WORK_TREE=str(ROOT), GIT_INDEX_FILE=str(scratch_index),
               GIT_OBJECT_DIRECTORY=str(scratch / "objects"),
               GIT_ALTERNATE_OBJECT_DIRECTORIES=str(repo_path("--git-path", "objects").resolve()))
    (scratch / "objects").mkdir()
    # Git refreshes shared-index timestamps even when merely reading them.
    # Keep those cache files, HEAD, and the index in a private Git directory.
    shutil.copyfile(git_dir / "HEAD", scratch / "HEAD")
    # Snapshot the real index first: its referenced cache was already written.
    shutil.copyfile(repo_path("--git-path", "index"), scratch_index)
    for shared_index in git_dir.glob("sharedindex.*"):
        if not shared_index.is_symlink() and shared_index.is_file():
            shutil.copyfile(shared_index, scratch / shared_index.name)
    # Apply working-tree deletions before renormalizing the remaining paths.
    scratch_options = ("-c", "core.splitIndex=false", "-c", "core.fsmonitor=false")
    git(*scratch_options, "add", "--update", "--", ".", env=env)
    git(*scratch_options, "add", "--renormalize", "--", ".", env=env)
    tree = git("write-tree", env=env).stdout.decode().strip()
    with subprocess.Popen(["git", "-C", str(ROOT), "archive", tree], env=env,
                          stdout=subprocess.PIPE) as archive:
        with tarfile.open(fileobj=archive.stdout, mode="r|") as tar:
            tar.extractall(destination, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        if archive.wait():
            raise SystemExit("git archive failed")
    return tree


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--keep", action="store_true", help="keep the exported directory and print its path")
    parser.add_argument("unittest_args", nargs="*", help="extra arguments for unittest discover (after --)")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="womb-clean-checkout-") as temp:
        scratch, checkout = Path(temp) / "git", Path(temp) / "checkout"
        scratch.mkdir()
        checkout.mkdir()
        try:
            tree = export_working_tree(checkout, scratch)
        except subprocess.CalledProcessError as exc:
            print(f"git failed: {' '.join(map(str, exc.cmd))}\n{exc.stderr.decode(errors='replace')}", file=sys.stderr)
            return 2
        files = sum(1 for path in checkout.rglob("*") if path.is_file())
        print(f"clean-checkout view of the working tree: {files} files (tree {tree[:12]})", flush=True)
        command = [sys.executable, "-B", "-W", "error::ResourceWarning", "-m", "unittest",
                   "discover", "-s", "tests", *args.unittest_args]
        result = subprocess.run(command, cwd=checkout, env=dict(os.environ, PYTHONPATH="src"))
        if args.keep:
            kept = Path(tempfile.mkdtemp(prefix="womb-clean-checkout-kept-"))
            os.replace(checkout, kept / "checkout")
            print(f"kept: {kept / 'checkout'}")
        return result.returncode


if __name__ == "__main__":
    sys.exit(main())
