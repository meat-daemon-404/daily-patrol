"""Run with python3 tests/test_scope.py. Requires Bash and Git."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "patrol-scope.sh"


class ScopeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(os.environ, TZ="UTC", GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=os.devnull)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Scope Test")
        self.git("config", "user.email", "scope@example.invalid")
        for day in (1, 2):
            self.env["GIT_AUTHOR_DATE"] = self.env["GIT_COMMITTER_DATE"] = (
                f"2025-01-0{day}T23:59:59Z")
            (self.root / "main").write_text(str(day))  # path equals branch name
            if day == 2:
                (self.root / "new file").write_text("added")
            self.git("add", ".")
            self.git("commit", "-qm", f"day {day}")
        self.git("tag", "-a", "release", "-m", "previous release", "HEAD~1")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root,
                                       env=self.env, text=True).strip()

    def scope(self, *args, status=0, cwd=None):
        result = subprocess.run(["bash", SCRIPT, *args], cwd=cwd or self.root,
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stderr)
        return result.stdout

    def test_target_and_baseline(self):
        (self.root / "main").write_text("dirty")
        before = self.git("status", "--porcelain")
        output = self.scope("HEAD~1", "HEAD")
        for baseline in ("release", "2025-01-01"):
            report = self.scope(baseline, "main")
            self.assertIn("基线: " + self.git("rev-parse", "--short", "HEAD~1"), report)
            self.assertIn("提交 1 笔 · 变更 2 文件 · 其中新增 1", report)
            self.assertIn("  new file", report)
        self.assertEqual(output, self.scope("HEAD~1"))
        self.assertEqual(before, self.git("status", "--porcelain"))
        self.assertEqual((self.root / "main").read_text(), "dirty")

    def test_repo_wide_scope_and_renames_ignore_local_diff_preferences(self):
        docs = self.root / "docs"
        docs.mkdir()
        self.git("config", "core.quotePath", "false")
        self.git("mv", "new file", "docs/新 文档.md")
        (self.root / "main").write_text("edited")
        (self.root / "root file").write_text("new")
        self.git("add", ".")
        self.git("commit", "-qm", "move a file and change files outside docs")

        expected = self.scope("HEAD~1")
        self.assertIn("R100\tnew file\tdocs/新 文档.md\n", expected)
        self.assertIn("M\tmain\n", expected)
        self.assertIn("  root file\n", expected)
        self.assertIn("提交 1 笔 · 变更 3 文件 · 其中新增 1", expected)
        for relative, renames in (("true", "true"), ("false", "false"), ("true", "false")):
            with self.subTest(relative=relative, renames=renames):
                self.git("config", "diff.relative", relative)
                self.git("config", "diff.renames", renames)
                self.assertEqual(self.scope("HEAD~1", cwd=docs), expected)

    def test_committed_submodule_pins_are_never_hidden(self):
        # Synthetic gitlinks: no clone, checkout or access to another repository.
        old = self.git("rev-parse", "HEAD~1")
        new = self.git("rev-parse", "HEAD")
        for name in ("added", "library", "removed"):
            self.git("config", "-f", ".gitmodules", f"submodule.{name}.path", f"deps/{name}")
        self.git("add", ".gitmodules")
        for name in ("library", "removed"):
            self.git("update-index", "--add", "--cacheinfo", f"160000,{old},deps/{name}")
        self.git("commit", "-qm", "initial pins")
        for name in ("library", "added"):
            self.git("update-index", "--add", "--cacheinfo", f"160000,{new},deps/{name}")
        self.git("update-index", "--force-remove", "deps/removed")
        self.git("commit", "-qm", "update pins")

        expected = self.scope("HEAD~1")
        self.assertIn("A\tdeps/added\nM\tdeps/library\nD\tdeps/removed\n", expected)
        self.assertIn("  deps/added\n", expected)
        self.assertIn("提交 1 笔 · 变更 3 文件 · 其中新增 1", expected)
        for key in ("diff.ignoreSubmodules", "submodule.added.ignore"):
            with self.subTest(key=key):
                self.git("config", key, "all")
                actual = self.scope("HEAD~1")
                self.assertEqual(self.git("config", "--get", key), "all")
                self.git("config", "--unset", key)
                self.assertEqual(actual, expected)

        self.git("config", "-f", ".gitmodules", "submodule.library.ignore", "all")
        self.assertEqual(self.scope("HEAD~1"), expected)

    def test_invalid_dates_do_not_silently_change_the_baseline(self):
        for date in ("2025-02-29", "2025-02-30", "2025-04-31", "2025-00-01",
                     "2025-01-00", "2025-13-01", "2100-02-29", "0000-01-01"):
            with self.subTest(date=date):
                self.assertEqual(self.scope(date, status=2), "")

    def test_valid_dates_include_leap_days_and_leading_zeroes(self):
        self.scope("2000-02-29", status=3)  # valid, but before this repository
        self.scope("2024-02-29", status=3)
        self.scope("2028-02-29")
        self.scope("2025-08-09")
        self.scope("2025-09-08")

    def test_bad_inputs(self):
        self.scope(status=2)
        self.scope("HEAD", "main", "extra", status=2)
        self.scope("not-a-ref", status=3)
        self.scope("HEAD:main", status=3)
        self.scope("HEAD", "HEAD^{tree}", status=3)
        self.scope("2024-12-31", status=3)


if __name__ == "__main__":
    unittest.main()
