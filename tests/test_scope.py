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

    def scope(self, *args, status=0):
        result = subprocess.run(["bash", SCRIPT, *args], cwd=self.root,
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

    def test_bad_inputs(self):
        self.scope(status=2)
        self.scope("HEAD", "main", "extra", status=2)
        self.scope("not-a-ref", status=3)
        self.scope("HEAD:main", status=3)
        self.scope("HEAD", "HEAD^{tree}", status=3)
        self.scope("2024-12-31", status=3)


if __name__ == "__main__":
    unittest.main()
