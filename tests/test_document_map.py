import importlib.util
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
UNLISTED = {"README.md", "DOCUMENT_MAP.md"}


def _load_checkout_runner():
    spec = importlib.util.spec_from_file_location("womb_clean_checkout", ROOT / "scripts/clean_checkout_tests.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    return runner


class DocumentMapTests(unittest.TestCase):
    def setUp(self):
        text = (ROOT / "DOCUMENT_MAP.md").read_text(encoding="utf-8")
        self.linked = re.findall(r"\]\(([^)#\s]+\.md)\)", text)

    def test_every_root_document_is_listed_once(self):
        if (ROOT / ".git").exists():
            tracked = subprocess.check_output(
                ["git", "-C", str(ROOT), "ls-files", "-z", "--", "*.md"],
            )
            names = (os.fsdecode(name) for name in tracked.split(b"\0") if name and b"/" not in name)
        else:
            names = (path.name for path in ROOT.glob("*.md"))
        documents = sorted(set(names) - UNLISTED)
        missing = [name for name in documents if name not in self.linked]
        self.assertEqual(missing, [], "add these root documents to DOCUMENT_MAP.md")
        repeated = sorted({name for name in self.linked if self.linked.count(name) > 1})
        self.assertEqual(repeated, [], "these documents are listed more than once")

    def test_every_listed_document_exists(self):
        absent = [name for name in self.linked if not (ROOT / name).is_file()]
        self.assertEqual(absent, [], "DOCUMENT_MAP.md links to documents that do not exist")

    def test_clean_checkout_excludes_untracked_notes_and_keeps_staged_additions(self):
        runner = _load_checkout_runner()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            checkout, scratch = Path(tmp) / "checkout", Path(tmp) / "scratch"
            for directory in (root, checkout, scratch):
                directory.mkdir()
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / ".gitattributes").write_bytes(b"*.txt text eol=lf\n")
            (root / "staged.txt").write_bytes(b"indexed\n")
            (root / "removed.txt").write_bytes(b"pending removal\n")
            (root / "deleted.txt").write_bytes(b"removed in the working tree\n")
            subprocess.run(
                ["git", "-C", str(root), "add", "--", ".gitattributes", "staged.txt", "removed.txt", "deleted.txt"],
                check=True,
            )
            subprocess.run(["git", "-C", str(root), "rm", "-q", "--cached", "removed.txt"], check=True)
            (root / "deleted.txt").unlink()
            (root / "staged.txt").write_bytes(b"working tree\r\n")
            (root / "LOCAL_NOTES.md").write_bytes(b"not part of the checkout\n")
            real_index = root / ".git" / "index"
            before = real_index.read_bytes()

            with mock.patch.object(runner, "ROOT", root):
                runner.export_working_tree(checkout, scratch)

            self.assertEqual((checkout / "staged.txt").read_bytes(), b"working tree\n")
            self.assertFalse((checkout / "LOCAL_NOTES.md").exists())
            self.assertFalse((checkout / "removed.txt").exists())
            self.assertFalse((checkout / "deleted.txt").exists())
            self.assertEqual(real_index.read_bytes(), before)

    def test_clean_checkout_does_not_refresh_real_shared_index(self):
        runner = _load_checkout_runner()
        with tempfile.TemporaryDirectory() as tmp:
            root, checkout, scratch = (Path(tmp) / name for name in ("repo", "checkout", "scratch"))
            for directory in (root, checkout, scratch):
                directory.mkdir()

            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

            git("init", "-q")
            git("config", "core.splitIndex", "true")
            (root / "staged.txt").write_bytes(b"split index\n")
            git("add", "--", "staged.txt")
            git_dir = root / ".git"
            shared_indexes = list(git_dir.glob("sharedindex.*"))
            self.assertTrue(shared_indexes)
            for path in shared_indexes:
                earlier = path.stat().st_mtime_ns - 60_000_000_000
                os.utime(path, ns=(earlier, earlier))

            def shared_state():
                return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in git_dir.glob("sharedindex.*")}

            before = shared_state()
            index_before = (git_dir / "index").read_bytes()
            with mock.patch.object(runner, "ROOT", root):
                runner.export_working_tree(checkout, scratch)

            self.assertEqual((checkout / "staged.txt").read_bytes(), b"split index\n")
            self.assertEqual(shared_state(), before)
            self.assertEqual((git_dir / "index").read_bytes(), index_before)

    def test_clean_checkout_exports_from_linked_worktree_without_touching_git_metadata(self):
        runner = _load_checkout_runner()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            worktree = Path(tmp) / "linked-worktree"
            checkout, scratch = Path(tmp) / "checkout", Path(tmp) / "scratch"
            for directory in (root, checkout, scratch):
                directory.mkdir()

            def git(*args, cwd=root):
                return subprocess.run(
                    ["git", "-C", str(cwd), *args],
                    check=True, capture_output=True, text=True,
                )

            git("init", "-q")
            git("config", "user.email", "tests@example.invalid")
            git("config", "user.name", "Tests")
            (root / "tracked.txt").write_bytes(b"committed\n")
            git("add", "tracked.txt")
            git("commit", "-q", "-m", "initial")
            git("worktree", "add", "-q", "--detach", str(worktree))
            git("config", "core.splitIndex", "true", cwd=worktree)
            (worktree / "tracked.txt").write_bytes(b"linked working tree\n")
            git("add", "tracked.txt", cwd=worktree)
            (worktree / "LOCAL_NOTES.md").write_bytes(b"untracked worktree note\n")

            linked_git_dir = Path(git("rev-parse", "--git-dir", cwd=worktree).stdout.strip())
            common_git_dir = Path(git("rev-parse", "--git-common-dir", cwd=worktree).stdout.strip())
            if not linked_git_dir.is_absolute():
                linked_git_dir = worktree / linked_git_dir
            if not common_git_dir.is_absolute():
                common_git_dir = worktree / common_git_dir
            index_path = linked_git_dir / "index"

            def shared_state():
                state = {}
                for directory in (linked_git_dir, common_git_dir):
                    for path in directory.glob("sharedindex.*"):
                        state[str(path)] = (path.stat().st_mtime_ns, path.read_bytes())
                return state

            self.assertTrue(list(linked_git_dir.glob("sharedindex.*"))
                            or list(common_git_dir.glob("sharedindex.*")))
            for path in (*linked_git_dir.glob("sharedindex.*"), *common_git_dir.glob("sharedindex.*")):
                earlier = path.stat().st_mtime_ns - 60_000_000_000
                os.utime(path, ns=(earlier, earlier))
            before_shared = shared_state()
            before_index = index_path.read_bytes()

            with mock.patch.object(runner, "ROOT", worktree):
                runner.export_working_tree(checkout, scratch)

            self.assertEqual((checkout / "tracked.txt").read_bytes(), b"linked working tree\n")
            self.assertFalse((checkout / "LOCAL_NOTES.md").exists())
            self.assertEqual(index_path.read_bytes(), before_index)
            self.assertEqual(shared_state(), before_shared)


if __name__ == "__main__":
    unittest.main()
