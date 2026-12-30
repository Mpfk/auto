# Changelog

All notable changes to Auto will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.2.0] - 2026-12-30

### Added

- Use an optional host-owned `--provision` file to prepare offline npm
  dependencies, browser paths and command timeouts in disposable checks
  and test replays ([#202](https://github.com/Mpfk/auto/pull/202)).

### Fixed

- Isolated checks and replays now receive the verified integration commit
  in `TEST_BASE` so diff-based projects can select tests without a remote
  ([#201](https://github.com/Mpfk/auto/issues/201)).

## [2.1.0] - 2026-12-27

### Added

- Check for stable Auto releases at new issue intake. Check-only is the
  default. Authorized projects get one GitHub upgrade issue per version while
  the task keeps its original build. Major releases get migration issues
  even outside the installation range. Support separately authorized
  signed updates outside consumer checkouts ([#197](https://github.com/Mpfk/auto/issues/197)).
- Carry sourced research, constraints, decisions and testable criteria into
  issue descriptions and preserve reporter edits during revisions
  ([#196](https://github.com/Mpfk/auto/pull/196)).

## [2.0.1] - 2026-12-22

### Fixed

- Auto now lets a verified PR proceed when only optional GitHub checks are
  pending or failing. Required checks, approvals and project validation still
  apply. Auto blocks the merge if it cannot verify which checks are required
  on the current commit ([#192](https://github.com/Mpfk/auto/pull/192)).

## [2.0.0] - 2026-12-22

### Breaking Changes

- The agent owns routine issue, branch and PR coordination. The default
  snapshot has no workflows. Preserve project checks and review requirements
  during the [major upgrade](docs/auto/UPGRADING.md#v200-2026-12-22).
- Validation uses trusted configuration and independently verifiable outcomes.
  Replace obsolete preflight overrides and retire intermediate on-demand
  runner settings. Existing unresolved failures and pending checks still block.

### Added

- Split complex requests into linked issues and isolated workspaces, merge
  each eligible PR independently and recheck siblings against the new base.
- Run checks on local or hosted workspaces, reuse current authenticated
  evidence, and rerun missing or unverifiable checks on a capable runner.
- Use the same playbooks and portable Auto Developer runtime in repositories
  with or without a framework installation. Keep GitHub Native available for
  hosted PR checks and Copilot setup.

### Fixed

- Reject empty and fully skipped suites. Replay the original failing assertion
  against the reviewed revision and invalidate stale review evidence.
- Honor explicit holds, recover interrupted cleanup and verify the merged
  tree, issue closure and removal of unchanged task branches and worktrees.
- Preserve correctly named required checks for Auto and the GitHub Native
  reusable caller. The existing caller retains its inputs and permissions.

## [0.4.0] - 2026-09-18

### Added

- Native OpenAI Codex support through root `AGENTS.md` and seven repository skills under `.agents/skills/`.
- Provider-neutral workflow contracts in `docs/auto/playbooks/`, shared by Codex, Claude Code, and GitHub Copilot adapters.
- Deterministic `bin/auto-review-preflight` validation and normalized current-head review evidence.
- Optional, inactive Codex Action prompt/schema assets and a secure two-job recipe.
- `bin/publish-template` — local maintainer tool that builds and publishes the consumer-form template snapshot.

### Changed

- Claude Code commands and Copilot agents are thin adapters over shared playbooks while retaining their existing entry points and provider-specific tool syntax.
- GitHub access is capability-based: authenticated `gh` is preferred locally and host-provided GitHub tools are first-class fallbacks.
- Template publishing, CODEOWNERS, documentation placement, upgrade guidance, and tests cover Codex and shared-core files.

## [0.3.0] - 2026-06-14

Native-GitHub-only distribution. Auto is now adopted with one click ("Use this
template") and updated through native GitHub primitives — no custom sync engine,
no scheduled job, and no personal access token.

### Added

- Reusable CI workflow `reusable-pr-checks.yml` (`on: workflow_call`) holding the test/commit-lint/policy logic. Consumer repos reference it by major tag (`uses: Mpfk/auto/.github/workflows/reusable-pr-checks.yml@v1`) and receive updates automatically with the default `GITHUB_TOKEN`. This repo dogfoods the pattern via a local `./` caller.
- README "Getting started": Use this template → edit `workflow.conf` → `bin/setup-hooks`. No tokens.

### Changed

- `pr-checks.yml` is now a thin caller of `reusable-pr-checks.yml` (keeps the load-bearing "PR Checks" status name for `ci-issue-gate`).
- Instruction files (`.claude/` commands, `.github/agents`, `CLAUDE.md`, hooks, docs) are an explicit one-time snapshot from the template; there is no auto-update mechanism for them.
- Rewrote distribution docs for the native model: `auto-template-repo.md`, `file-buckets.md` (snapshot / reusable-workflow / config buckets), `release-process.md` (move the `v1` tag on release), `UPGRADING.md`, `hook-extension.md`.

### Removed

- The entire custom sync engine: `bin/auto-sync`, the weekly `auto-sync.yml` cron workflow, the `.auto-framework-paths` allow-list, and the `.autosyncignore` ignore-list.
- The `AUTO_SYNC_TOKEN` opt-in PAT — no token setup is required anywhere.
- `docs/auto/template-propagation.md` and the orphaned sync tests (`tests/test-auto-sync.sh`, `tests/test-autosyncignore.sh`, `tests/test-framework-paths.sh`).

## [0.2.0] - 2026-06-14

First properly signed release. Supersedes the unsigned `v0.1.0` pilot tag.

### Added

- Template propagation system: consumer repos receive framework updates as reviewed PRs (`bin/auto-sync`, weekly `auto-sync.yml`).
- Ownership contracts: `.auto-framework-paths` (always-sync allow-list) and `.autosyncignore` (never-overwrite consumer files).
- Two-repo topology: `Mpfk/auto` (framework source) and `Mpfk/auto-template` (the template consumers instantiate).
- Semantic versioning artefacts: `CHANGELOG.md`, `.auto-version` stamp, and the signed-tag release process (`docs/auto/release-process.md`, `docs/auto/UPGRADING.md`).
- `bin/setup-hooks` — idempotent git-hook activation that works correctly inside git worktrees.
- Documentation: `docs/auto/template-propagation.md`, `docs/auto/file-buckets.md`, `docs/auto/auto-template-repo.md`, `docs/auto/hook-extension.md`, `docs/auto/pilot-results.md`.

### Changed

- Rewrote `README.md` to be clearer and user-facing — leads with how the workflow works, with a horizontal pipeline diagram.
- `pr-issue-sync` now derives the linked issue's status from the PR's draft state (`status/in-progress` for drafts, `status/review` for ready PRs).
- `bin/auto-sync` emits a clear error when no upstream `v*` tag exists; documented template snapshot lag and the branch-guard first-run behavior.

### Fixed

- CI `policy` gate no longer races the `pr-issue-sync` label update — ready PRs pass on the first run without a manual label swap.
- Git hooks now fire inside worktrees (relative `core.hooksPath` resolves per working tree).

### Removed

- `release-mirror.yml` and the `MIRROR_TOKEN` cross-repo PAT requirement — `auto-template` now self-updates via its own `auto-sync.yml` using `GITHUB_TOKEN` only (no secrets to manage).

## [0.1.0] - 2024-01-01

### Added

- Initial Auto workflow framework as a reusable template repository.
- Multi-agent workflow specification with GitHub Issues, two human approval gates (Gate 1 and Gate 2), and Conventional Commits enforcement.
- Slash commands: `/issue`, `/auto`, `/develop`, `/review`, `/document`, `/research`.
- Git hooks (`.githooks/`): branch guard, doc placement, TDD cycle enforcement, commit-msg formatter, pre-push test gate.
- `workflow.conf` for project-specific configuration (`TEST_CMD`, `SRC_DIRS`, `TEST_DIRS`, `MAIN_BRANCH`).
- GitHub Actions workflow definitions for cloud-native mode.
- Copilot agent definitions (`.github/agents/`) for GitHub-native orchestration.
- Documentation: `docs/auto/agent-flow.md`, `docs/auto/github-access.md`, `docs/auto/copilot-cloud-setup.md`.

[Unreleased]: https://github.com/Mpfk/auto/compare/v2.2.0...HEAD
[2.2.0]: https://github.com/Mpfk/auto/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/Mpfk/auto/compare/v2.0.1...v2.1.0
[2.0.1]: https://github.com/Mpfk/auto/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/Mpfk/auto/compare/v0.4.0...v2.0.0
[0.4.0]: https://github.com/Mpfk/auto/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Mpfk/auto/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Mpfk/auto/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Mpfk/auto/releases/tag/v0.1.0
