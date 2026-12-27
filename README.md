# daily-patrol · Structured Repository Health Inspection & Red-Triage Agent Skill

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Agent Skill](https://img.shields.io/badge/Spec-SKILL.md_v1-00b894)](https://github.com/meat-daemon-404/daily-patrol)
[![Platforms](https://img.shields.io/badge/Targets-Claude_Code_%7C_Codex_%7C_Cursor_%7C_ZCode-6c5ce7)](https://github.com/meat-daemon-404/daily-patrol)

> **A zero-mutation, deterministic daily repository patrol skill for AI coding agents.** Scans git worktree cleanliness, dependency drift, tiered test health (`T1`–`T4`), flake isolation, and CI regression root causes, emitting a standardized Markdown health report.

## 6-Step Patrol Workflow (`SKILL.md`)

1. **Scope Discovery (`scripts/patrol-scope.sh`)**: Reports commits, changed paths and newly added files since a baseline in one Git repository. It compares committed snapshots, not staged or uncommitted changes.
2. **Tiered Verification (`T1`–`T4`)**:
   - **`T1` Static & Type Gates**: Typechecks, lints, schema validators, and doc-contract checks.
   - **`T2` Fast Unit Tests**: Pure in-memory unit suites (`< 30s`).
   - **`T3` Integration & Contract Suites**: Multi-module, database, and local HTTP/IPC tests.
   - **`T4` E2E & Live Smoke Audits**: Full build/bundle verification and live endpoint drift checks.
3. **Two-Run File-Union Flake Protocol**: Automatically re-runs failing test files in isolation to distinguish deterministic regressions from timing/order flakes.
4. **5-Bucket Red Triage (`references/triage.md`)**: Classifies every failure into `CODE_REGRESSION`, `CONTRACT_DRIFT`, `ENV_OR_TOOLCHAIN`, `FLAKY_TEST`, or `EXTERNAL_UPSTREAM`.
5. **Blast-Radius & Fix Prioritization**: Ranks issues by severity and maps each to the exact file, commit, and reproduction command.
6. **Standardized Patrol Report (`references/report-template.md`)**: Outputs a scannable executive summary table and actionable repair checklist.

## Installation

```bash
# Clone directly into your agent's skills directory (Claude Code / Codex / Cursor / ZCode)
git clone https://github.com/meat-daemon-404/daily-patrol.git ~/.claude/skills/daily-patrol

# From inside the repository you want to inspect (requires at least two commits):
cd /path/to/repository
bash ~/.claude/skills/daily-patrol/scripts/patrol-scope.sh HEAD~1 HEAD
```

If a local branch and tag share a name, use a full ref for the baseline or target (for example, `refs/heads/release` or `refs/tags/release`). The script exits with status 3 for an ambiguous shorthand rather than silently choosing the tag. Explicit refs, such as `refs/heads/release` and `heads/release`, and complete object IDs still resolve as in Git.

A remote-tracking shorthand also needs an explicit ref when a local branch or tag shares that name. For example, use `refs/remotes/origin/main` or `refs/tags/origin/main` rather than an ambiguous `origin/main`. A remote default such as `origin` can be written `refs/remotes/origin/HEAD` when that symbolic ref is present.

A hexadecimal shorthand that names a ref and abbreviates a different commit (or a tag object pointing to one) is also rejected. Use the explicit ref or the full object ID (keeping any revision suffix). An ordinary hex-named ref with no competing commit destination, or a ref pointing to the same commit, still works.

Use `bash <path-to-script> <since-ref|YYYY-MM-DD> [target]`. The baseline can be a commit, tag, or branch. A date selects the last commit by the end of that day in local time on the target history. The target defaults to `HEAD`. Invalid calendar dates (for example, `2025-02-29`) exit with status 2 instead of silently selecting a different baseline.

If the baseline is not an ancestor of the target, Patrol notes the difference on stderr: the commit list contains commits reachable from the target but not from the baseline, while the file list compares the two snapshots. It does not pick a different baseline. Shallow repositories retain the separate limited-history notice.

The report covers the whole repository even when run from a subdirectory. Git-detected renames (`R`) count as one change, not as new files. These rules hold regardless of your `diff.relative` and `diff.renames` settings. A valid `diff.orderFile` still controls ordering. If the configured file is missing from an otherwise accessible directory, Patrol warns and uses the default order without changing Git settings.

Patrol prints the baseline date and one-line commit summaries without invoking signature verification, even when `log.showSignature` is enabled locally. Summaries remain plain UTF-8 text suitable for Markdown even when Git color is forced on. Patrol does not change these Git settings or assess signature validity.

A changed submodule commit counts as one changed path, even when `diff.ignoreSubmodules` or a per-submodule ignore rule hides it from normal diffs. The report compares only the recorded commits; it does not fetch or inspect files inside submodules.

## Repository Structure

```text
daily-patrol/
├── SKILL.md                        # Core 6-step patrol workflow & agent execution rules
├── scripts/
│   └── patrol-scope.sh             # Read-only Git baseline comparison for one repository
└── references/
    ├── triage.md                   # 5-bucket failure classification & two-run flake protocol
    └── report-template.md          # Standardized Markdown patrol report template
```

## License

Released under the [MIT License](LICENSE).
