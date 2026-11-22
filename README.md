# daily-patrol · Structured Repository Health Inspection & Red-Triage Agent Skill

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Agent Skill](https://img.shields.io/badge/Spec-SKILL.md_v1-00b894)](https://github.com/meat-daemon-404/daily-patrol)
[![Platforms](https://img.shields.io/badge/Targets-Claude_Code_%7C_Codex_%7C_Cursor_%7C_ZCode-6c5ce7)](https://github.com/meat-daemon-404/daily-patrol)

> **A zero-mutation, deterministic daily repository patrol skill for AI coding agents.** Scans git worktree cleanliness, dependency drift, tiered test health (`T1`–`T4`), flake isolation, and CI regression root causes, emitting a standardized Markdown health report.

## 6-Step Patrol Workflow (`SKILL.md`)

1. **Scope Discovery (`scripts/patrol-scope.sh`)**: Enumerates active git repositories, branch divergence (`ahead`/`behind`), dirty worktree files, and recent commit velocity without altering working trees.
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

# Or run the scope scanner directly on any workspace root
bash scripts/patrol-scope.sh /path/to/workspace
```

## Repository Structure

```text
daily-patrol/
├── SKILL.md                        # Core 6-step patrol workflow & agent execution rules
├── scripts/
│   └── patrol-scope.sh             # Read-only multi-repo git & toolchain discovery script
└── references/
    ├── triage.md                   # 5-bucket failure classification & two-run flake protocol
    └── report-template.md          # Standardized Markdown patrol report template
```

## License

Released under the [MIT License](LICENSE).
