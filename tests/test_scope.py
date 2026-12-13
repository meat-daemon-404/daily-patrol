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

    def scope(self, *args, status=0, cwd=None, errors=()):
        result = subprocess.run(["bash", SCRIPT, *args], cwd=cwd or self.root,
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stderr)
        for message in errors:
            self.assertIn(message, result.stderr)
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

    def test_branch_and_tag_with_the_same_name_require_explicit_refs(self):
        self.git("branch", "release")  # branch at HEAD, annotated tag at HEAD~1
        names = ("refs/heads/release", "refs/tags/release")
        for warnings in ("true", "false"):
            self.git("config", "core.warnAmbiguousRefs", warnings)
            for args in (("release",), ("release^0",), ("HEAD~1", "release"),
                         ("HEAD~1", "release~0")):
                with self.subTest(warnings=warnings, args=args):
                    self.assertEqual(self.scope(*args, status=3, errors=names), "")

        report = self.scope("refs/tags/release", "refs/heads/release")
        self.assertIn("提交 1 笔 · 变更 2 文件 · 其中新增 1", report)
        self.assertIn("提交 0 笔", self.scope("HEAD~1", "refs/tags/release"))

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
