"""Run with python3 tests/test_scope.py. Requires Bash and Git."""
import os
from pathlib import Path
import shutil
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

    @unittest.skipIf(os.name == "nt", "the POSIX Git shim uses executable bits")
    def test_commit_count_failure_does_not_report_success(self):
        args = ("HEAD~1", "HEAD")
        healthy = self.scope(*args)
        self.assertIn("=== 汇总: 提交 1 笔", healthy)

        shim = self.root / "fixture-bin"
        shim.mkdir()
        unavailable = shim / "empty-objects"
        unavailable.mkdir()
        path = shim / "git"
        path.write_text(
            "#!/usr/bin/env bash\n"
            "if [[ \"$1\" == rev-list && \"$2\" == --count ]]; then\n"
            "  export GIT_OBJECT_DIRECTORY=\"$PATROL_COUNT_TEST_OBJECTS\"\n"
            "fi\n"
            "exec \"$PATROL_COUNT_TEST_GIT\" \"$@\"\n",
            encoding="utf-8",
        )
        path.chmod(0o700)
        git = shutil.which("git", path=self.env["PATH"])
        self.assertIsNotNone(git)
        env = dict(self.env, PATH=str(shim) + os.pathsep + self.env["PATH"],
                   PATROL_COUNT_TEST_GIT=git, PATROL_COUNT_TEST_OBJECTS=str(unavailable),
                   LC_ALL="C")
        result = subprocess.run(["bash", SCRIPT, *args], cwd=self.root,
                                env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 128, result.stderr)
        self.assertIn("fatal:", result.stderr)
        self.assertEqual(result.stdout, healthy.split("=== 汇总:", 1)[0])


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

    def test_remote_tracking_shorthand_requires_explicit_refs_when_ambiguous(self):
        old = self.git("rev-parse", "HEAD~1")
        head = self.git("rev-parse", "HEAD")
        nested = self.root / "nested"
        nested.mkdir()
        self.git("update-ref", "refs/remotes/origin/main", head)
        self.assertIn("提交 0 笔", self.scope("origin/main", cwd=nested))
        self.git("tag", "origin/main", old)
        for warnings in ("true", "false"):
            self.git("config", "core.warnAmbiguousRefs", warnings)
            for args in (("origin/main",), ("origin/main^0", "main"),
                         ("HEAD~1", "origin/main"), ("HEAD~1", "origin/main~0")):
                with self.subTest(warnings=warnings, args=args):
                    self.assertEqual(self.scope(*args, status=3, cwd=nested,
                                                errors=("refs/remotes/origin/main", "refs/tags/origin/main")), "")
        self.assertIn("提交 1 笔", self.scope("refs/tags/origin/main", "refs/remotes/origin/main", cwd=nested))
        self.assertIn("提交 0 笔", self.scope("remotes/origin/main", head))
        self.assertIn("提交 1 笔", self.scope(old, "refs/remotes/origin/main"))
        self.git("tag", "-d", "origin/main")
        self.git("branch", "origin/main", old)
        self.assertEqual(self.scope("origin/main", status=3,
                                    errors=("refs/remotes/origin/main", "refs/heads/origin/main")), "")

    def test_remote_head_alias_and_unique_slash_name(self):
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.assertIn("提交 0 笔", self.scope("origin"))
        self.git("tag", "origin", "HEAD~1")
        self.assertEqual(self.scope("origin", status=3,
                                    errors=("refs/remotes/origin/HEAD", "refs/tags/origin")), "")
        self.assertIn("提交 1 笔", self.scope("refs/tags/origin", "refs/remotes/origin/HEAD"))
        self.git("tag", "other/topic", "HEAD~1")
        self.git("update-ref", "refs/remotes/other/topic/child", "HEAD")
        self.assertIn("提交 1 笔", self.scope("other/topic"))

    def test_exact_refs_and_full_object_ids_keep_git_precedence(self):
        head = self.git("rev-parse", "HEAD")
        previous = self.git("rev-parse", "HEAD~1")
        self.git("update-ref", "refs/heads/release", head)
        self.git("update-ref", "ORIG_HEAD", previous)
        cases = (("refs/heads/release", head), ("heads/release", head),
                 ("HEAD", head), ("ORIG_HEAD", previous), (previous, previous))
        for alias, resolved in cases:
            other = previous if resolved == head else head
            self.git("update-ref", f"refs/heads/{alias}", other)
            self.git("update-ref", f"refs/tags/{alias}", other)
            short = self.git("rev-parse", "--short", resolved)
            with self.subTest(alias=alias):
                report = self.scope(alias, "refs/heads/main")
                self.assertIn(f"基线: {short} (", report)
                report = self.scope("refs/tags/release", alias)
                self.assertIn(f"目标: {alias} ({short})", report)

    def test_hex_object_abbreviation_shadowed_by_a_ref_requires_explicit_choice(self):
        old = self.git("rev-parse", "HEAD~1")
        head = self.git("rev-parse", "HEAD")
        name = old[:7]

        # A printed short commit ID can also be a perfectly legal branch, tag,
        # remote shorthand or custom ref, pointing at a different commit.
        for ref in (f"refs/heads/{name}", f"refs/tags/{name}", f"refs/remotes/{name}", f"refs/{name}"):
            self.git("update-ref", ref, head)
            try:
                for warnings in ("true", "false"):
                    self.git("config", "core.warnAmbiguousRefs", warnings)
                    for args in ((name,), (name + "^0",), (old, name),
                                 (old, name + "^0")):
                        with self.subTest(ref=ref, args=args, warnings=warnings):
                            self.assertEqual(self.scope(*args, status=3,
                                                         errors=("对象 ID 简写不唯一", ref, old)), "")
                self.assertIn("提交 1 笔", self.scope(old, "main"))
                self.assertIn("提交 0 笔", self.scope(ref, "main"))
            finally:
                self.git("update-ref", "-d", ref)

        # No ambiguous commit destination if the ref resolves to the same
        # commit, or if the hex prefix identifies only a blob.
        self.git("update-ref", f"refs/heads/{name}", old)
        self.assertEqual(self.scope(name), self.scope(old))
        blob_prefix = self.git("rev-parse", "HEAD:main")[:12]
        self.git("update-ref", f"refs/heads/{blob_prefix}", head)
        self.assertIn("提交 0 笔", self.scope(blob_prefix))

    def test_hex_collision_with_higher_priority_ref_and_ambiguous_warnings(self):
        old = self.git("rev-parse", "HEAD~1")
        head = self.git("rev-parse", "HEAD")
        name = old[:7]
        custom = f"refs/{name}"
        self.git("update-ref", custom, head)
        for lower in (f"refs/heads/{name}", f"refs/tags/{name}", f"refs/remotes/{name}"):
            self.git("update-ref", lower, old)
            try:
                for warnings in ("true", "false"):
                    self.git("config", "core.warnAmbiguousRefs", warnings)
                    for args in ((name,), (name + "^0",), (old, name),
                                 (old, name + "^0")):
                        with self.subTest(lower=lower, warnings=warnings, args=args):
                            self.assertEqual(self.scope(*args, status=3,
                                                        errors=("对象 ID 简写不唯一", custom, old)), "")
                    self.assertIn("提交 1 笔", self.scope(old, "main"))
                    self.assertIn("提交 0 笔", self.scope(custom, "main"))
                    self.assertEqual(self.git("config", "core.warnAmbiguousRefs"), warnings)
            finally:
                self.git("update-ref", "-d", lower)

        # Multiple names are not themselves a new object collision when the
        # highest-priority ref points at the very same commit as the prefix.
        self.git("update-ref", custom, old)
        self.git("update-ref", f"refs/heads/{name}", head)
        self.git("config", "core.warnAmbiguousRefs", "true")
        self.assertEqual(self.scope(name), self.scope(old))

    def test_hex_tag_object_diagnostic_preserves_revision_suffix(self):
        old = self.git("rev-parse", "HEAD~1")
        tag_object = self.git("rev-parse", "refs/tags/release")
        name = tag_object[:7]
        self.git("tag", "-a", name, "-m", "different tagged commit", "HEAD")
        ref = f"refs/tags/{name}"
        for warnings in ("true", "false"):
            self.git("config", "core.warnAmbiguousRefs", warnings)
            for suffix in ("^0", "^{tag}"):
                with self.subTest(warnings=warnings, suffix=suffix):
                    self.assertEqual(self.scope(name + suffix, "main", status=3,
                                                errors=("对象 ID 简写不唯一", ref + suffix,
                                                        tag_object + suffix)), "")
                    self.assertEqual(self.scope(tag_object + suffix), self.scope(old))
                    self.assertIn("提交 0 笔", self.scope(ref + suffix, "main"))

    def test_non_ancestor_scope_explains_commits_and_file_diff(self):
        self.git("branch", "baseline")
        self.git("switch", "-qc", "target", "release")
        (self.root / "target only.txt").write_text("independent branch data")
        self.git("add", "--", "target only.txt")
        self.git("commit", "-qm", "target branch")
        args = ("baseline", "target")
        report = subprocess.run(["bash", SCRIPT, *args], cwd=self.root, env=self.env,
                                capture_output=True, text=True, check=True)
        self.assertIn("基线不是目标的祖先", report.stderr)
        self.assertIn("目标可达、基线不可达的提交", report.stderr)
        self.assertIn("两个快照的净差异", report.stderr)
        self.assertIn("target branch", report.stdout)
        self.assertNotIn("day 2", report.stdout)
        self.assertIn("D\tnew file\n", report.stdout)
        self.assertIn("A\ttarget only.txt\n", report.stdout)

        # A shallow boundary is not evidence of divergent history.
        boundary = self.git("rev-parse", "target")
        (self.root / ".git" / "shallow").write_text(boundary + "\n")
        shallow = subprocess.run(["bash", SCRIPT, *args], cwd=self.root, env=self.env,
                                 capture_output=True, text=True, check=True)
        self.assertIn("浅仓库", shallow.stdout)
        self.assertEqual(shallow.stderr, "")

    def test_missing_diff_order_file_does_not_abort_the_report(self):
        nested = self.root / "nested"
        nested.mkdir()
        order = self.root / "report order"
        expected = self.scope("HEAD~1")
        order.write_text("new file\n")
        self.env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="diff.orderFile",
                        GIT_CONFIG_VALUE_0=order.name)
        report = self.scope("HEAD~1", cwd=nested)
        self.assertLess(report.index("A\tnew file"), report.index("M\tmain"))
        order.unlink()
        for cwd in (self.root, nested):
            self.assertEqual(self.scope("HEAD~1", cwd=cwd, errors=("diff.orderFile",)), expected)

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

    def test_commit_subjects_match_the_reports_utf8_encoding(self):
        first = "Résumé — 巡查"
        second = "Réunion déjà clôturée"
        self.git("commit", "--allow-empty", "-qm", first)
        message_file = self.root / ".git" / "legacy-message"
        message_file.write_bytes((second + "\n").encode("iso-8859-1"))
        self.git("-c", "i18n.commitEncoding=ISO-8859-1", "commit",
                 "--allow-empty", "-qF", str(message_file))

        expected = self.scope("HEAD~2")
        self.assertIn(first, expected)
        self.assertIn(second, expected)
        for encoding in ("ISO-8859-1", "ISO-8859-15"):
            with self.subTest(encoding=encoding):
                self.git("config", "i18n.logOutputEncoding", encoding)
                self.assertEqual(self.scope("HEAD~2"), expected)
                self.assertEqual(self.git("config", "i18n.logOutputEncoding"), encoding)

    def test_commit_summaries_are_plain_text_even_with_forced_git_color(self):
        (self.root / "third file").write_text("more")
        self.git("add", ".")
        self.git("commit", "-qm", "third commit")
        self.git("tag", "latest", "HEAD")
        for decoration in ("no", "full"):
            self.git("config", "log.decorate", decoration)
            expected = self.scope("HEAD~2")
            for key in ("color.ui", "color.diff"):
                with self.subTest(decoration=decoration, color=key):
                    self.git("config", key, "always")
                    # Positive control: the user's normal log really emits ANSI.
                    self.assertIn("\x1b[", self.git("log", "-1", "--oneline"))
                    report = self.scope("HEAD~2")
                    self.assertNotIn("\x1b[", report)
                    self.assertEqual(report, expected)
                    self.assertEqual(self.git("config", "--get", key), "always")
                    self.git("config", "--unset", key)

    @unittest.skipIf(os.name == "nt", "the POSIX Git verifier fixture uses executable bits")
    def test_signature_display_config_does_not_change_report(self):
        # Synthetic signed objects exercise Git's display path without any
        # real private key, trust store, or signature-verification service.
        for day in (3, 4):
            old = self.git("rev-parse", "HEAD")
            (self.root / f"day-{day}.txt").write_text(f"day {day}")
            self.git("add", ".")
            tree = self.git("write-tree")
            identity = f"Scope Test <scope@example.invalid> {1735862400 + (day - 3) * 86400} +0000"
            payload = (
                f"tree {tree}\nparent {old}\n"
                f"author {identity}\ncommitter {identity}\n"
                "gpgsig -----BEGIN PGP SIGNATURE-----\n"
                " \n AAAA\n -----END PGP SIGNATURE-----\n\n"
                f"day {day} (synthetic signature)\n"
            )
            commit = subprocess.run(["git", "hash-object", "-t", "commit", "-w", "--stdin"],
                                    cwd=self.root, env=self.env, text=True,
                                    input=payload, capture_output=True, check=True).stdout.strip()
            self.git("update-ref", "refs/heads/main", commit)
        marker = self.root / ".git" / "verifications"
        verifier = self.root / ".git" / "verifier"
        verifier.write_text("#!/bin/sh\nprintf 'verify\\n' >> \"$PATROL_VERIFY_LOG\"\n"
                            "printf 'synthetic signature check\\n' >&2\nexit 1\n")
        verifier.chmod(0o700)
        self.env["PATROL_VERIFY_LOG"] = str(marker)
        self.git("config", "gpg.format", "openpgp")
        self.git("config", "gpg.program", str(verifier))
        self.git("config", "log.showSignature", "false")
        baseline = self.scope("HEAD~1")
        self.assertIn("day 4 (synthetic signature)", baseline)
        self.assertIn("提交 1 笔 · 变更 1 文件 · 其中新增 1", baseline)
        self.assertFalse(marker.exists())

        self.git("config", "log.showSignature", "true")
        # Positive control: Git's ordinary log really invokes this verifier.
        self.assertIn("synthetic signature check", self.git("log", "-1", "--oneline"))
        self.assertTrue(marker.exists())
        marker.unlink()
        status_before = self.git("status", "--porcelain")
        for baseline_arg in ("HEAD~1", "2025-01-03"):
            self.assertEqual(self.scope(baseline_arg), baseline)
            self.assertFalse(marker.exists())
        self.assertEqual(self.git("config", "--get", "log.showSignature"), "true")
        self.assertEqual(self.git("status", "--porcelain"), status_before)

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

    def test_date_uses_local_commit_days_across_clock_changes(self):
        # Synthetic POSIX time zones: the final hour is skipped, then repeated.
        cases = (
            ("STD2DST1,M3.5.6/23,M10.5.0/0", "2025-03-29",
             ("2025-03-30T00:59:59Z", "2025-03-30T01:00:00Z")),
            ("STD4DST3,M9.1.0/0,M4.1.0/0", "2025-04-05",
             ("2025-04-06T02:59:59Z", "2025-04-06T03:59:59Z", "2025-04-06T04:00:00Z")),
        )
        for zone, day, timestamps in cases:
            with self.subTest(zone=zone):
                self.env["TZ"] = zone
                for index, timestamp in enumerate(timestamps):
                    self.env["GIT_COMMITTER_DATE"] = timestamp
                    (self.root / f"{day}-{index}.txt").write_text(timestamp)
                    self.git("add", ".")
                    self.git("commit", "-qm", timestamp)
                # Some Git builds do not support POSIX TZ transition rules.
                midnight = self.git("show", "-s", "--format=%cd",
                                    "--date=format-local:%H:%M:%S", "HEAD")
                if midnight != "00:00:00":
                    self.skipTest("Git does not support these TZ rules")
                self.assertEqual(self.scope(day), self.scope("HEAD~1"))

    def test_date_years_are_not_reinterpreted_by_git(self):
        self.assertEqual(self.scope("1900-01-01", status=3), "")
        self.assertEqual(self.scope("9999-12-31"), self.scope("HEAD"))

    def test_bad_inputs(self):
        self.scope(status=2)
        self.scope("HEAD", "main", "extra", status=2)
        self.scope("not-a-ref", status=3)
        self.scope("HEAD:main", status=3)
        self.scope("HEAD", "HEAD^{tree}", status=3)
        self.scope("2024-12-31", status=3)

    def test_shallow_history_qualifies_commit_counts_not_snapshots(self):
        for day in (3, 4):
            self.git("commit", "--allow-empty", "-qm", f"day {day}")
        full = self.scope("release")
        self.assertNotIn("浅仓库", full)
        self.assertIn("提交 3 笔 · 变更 2 文件 · 其中新增 1", full)
        self.assertIn("提交 0 笔", self.scope("HEAD", "release"))

        # Both endpoints resolve, but Git stops walking history at day 3.
        boundary = self.git("rev-parse", "HEAD~1")
        (self.root / ".git" / "shallow").write_text(boundary + "\n")
        report = self.scope("release")
        self.assertIn("浅仓库", report)
        self.assertIn("本地可见", report)
        self.assertIn("提交 2 笔 · 变更 2 文件 · 其中新增 1", report)
        self.assertIn("  new file\n", report)
        reverse = self.scope("HEAD", "release")
        self.assertIn("浅仓库", reverse)
        self.assertIn("提交 1 笔", reverse)
        self.assertNotIn("浅仓库", self.scope("HEAD"))


if __name__ == "__main__":
    unittest.main()
