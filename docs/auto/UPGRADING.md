# Upgrading Auto

Automatic CI updates below apply only to existing `@v1` callers and the
`github-native` profile. The default `agent` profile has no reusable caller.
Changing the validation mode cannot remove an event trigger. New profiles
are previews until separately published.

Before migrating, inventory triggers, required check names and app IDs, branch
rules, merge queues, external deployments and approvals. Rehearse equivalent
coverage and recovery on a disposable copy. Preserve the previous snapshot,
configuration, plugin and rules. Obtain separate authorization for production
workflow and protection changes. Roll back the snapshot and its matching
configuration together if coverage, review, cleanup or recovery regresses.

This document explains how a consumer repo upgrades Auto, what counts as a
breaking change, and how breaking changes are signaled.

For the general release process (versioning, tagging, CHANGELOG), see
[release-process.md](https://github.com/Mpfk/auto/blob/main/docs/auto/release-process.md).

---

## Retiring on-demand validation

The `on-demand` profile and its runner have been removed. Existing project
files and GitHub settings stay unchanged until their owners migrate them.
The old `ACTIONS_DISPATCH=disabled` setting is harmless and can be removed.

1. Inventory outstanding attempts, failures and required checks. Reconcile them
   with the previous trusted runtime. Keep that runtime available during the
   policy transition because validation reads the approved base.
2. For each `github-actions` mode, provider or hybrid assignment, preserve the
   underlying test, platform and toolchain requirements. Prove equivalent
   coverage in an approved local or workspace environment. A Linux check can
   use [an environment constraint](validation.md#when-a-capability-is-missing).
   Keep any external required check in force. If equivalent coverage is
   unavailable, stop the upgrade.
3. In a reviewed change, select an eligible validation mode, remove
   `ACTIONS_DISPATCH=last-resort` and retire the old Auto-owned
   `.github/workflows/auto-validate.yml` and `.github/auto/dispatch.py` if
   present. Preserve project-owned workflows. Replace the runtime as a unit,
   including removal of the obsolete `bin/auto_validation/actions.py`.
4. Choose `agent` for workspace checks or `github-native` for additional hosted
   PR checks. Update callers of the removed `--only-actions`, `--checks` and
   `--expected-policy` flags. Verify the new base and repeat required checks
   whose old execution proof no longer matches. Roll back the configuration
   and runtime together if needed.

## The two kinds of upgrade

Auto ships two kinds of content, and they upgrade by completely different means.

### CI logic — upgrades automatically, nothing to do

In a GitHub-native consumer, `.github/workflows/pr-checks.yml` is a thin
caller that references Auto's reusable PR-checks workflow by the floating
major tag:

```yaml
jobs:
  checks:
    uses: Mpfk/auto/.github/workflows/reusable-pr-checks.yml@v1
```

When Auto cuts a new minor or patch release, it moves the `v1` tag forward. Your
**next pull request automatically runs the new CI logic** — no copy, no token,
no action on your part. This is the whole point of the reusable-workflow model:
PR-checks improvements reach you for free.

Auto itself runs the reusable workflow directly and expects the required
contexts `policy`, `test` and `check-commits`. The standard remote caller
continues to report `checks / policy`, `checks / test` and
`checks / check-commits`. Before relying on hosted protection, have the
authorized repository owner verify the effective required contexts, GitHub
Actions app identity and independent approval against actual PR runs. See
[workflow profiles](profiles.md) for protected eligibility verification.

Breaking changes to the remote caller interface require a major release. See
[Major upgrades](#major-upgrades-opting-in-to-a-new-major) below.

### Instruction files — upgrade by manual re-copy (snapshot model)

The slash commands, hooks, agents, `CLAUDE.md`, and docs in your repo are a
**snapshot** copied once when you clicked "Use this template". There is **no
mechanism that updates them automatically**, and nothing upstream will ever
overwrite your local edits. To adopt newer instruction files, you re-copy the
ones you want by hand.

#### How to re-copy instruction files

Pick whichever fits your workflow:

**Option A — GitHub UI (single file).** Open the file in
[`Mpfk/auto-template`](https://github.com/Mpfk/auto-template), copy its contents,
and paste over your local copy in a pull request.

**Option B — `git` (one or many files).** Fetch the template as a remote and
check out just the paths you want onto an issue branch:

```bash
git checkout -b issue/{n}
git remote add auto-template https://github.com/Mpfk/auto-template.git   # once
git fetch auto-template
# Re-copy specific paths (example: the slash commands and one hook):
git checkout auto-template/main -- .claude/commands .githooks/pre-commit.d/030-tdd-cycle-guard.sh
git commit -m "chore: refresh Auto instruction files from template"
```

Then open a PR to `main` as usual. Review the diff before merging — because the
files are yours, any local customizations you made will show up as conflicts or
overwrites, and you decide what to keep.

> There is intentionally **no sync tool**. The manual re-copy is the supported
> path; it keeps the distribution model simple and free of tokens or secrets.

---

## What counts as a breaking change

A release is breaking if it requires manual action in a consumer repo. The most
important category is now the **reusable-workflow interface**, since that is the
one part of Auto consumers track live.

| Category | Example |
|----------|---------|
| **Reusable-workflow input change** | An input to `reusable-pr-checks.yml` is renamed or dropped — `@v1` callers that pass it break |
| **Reusable-workflow permission change** | The reusable workflow starts requiring a permission the caller doesn't grant |
| **Hook contract change** | A variable in `workflow.conf` is renamed (e.g. `TEST_CMD` → `RUN_TESTS`) — hook scripts that read it break |
| **Label renamed or removed** | `status/in-progress` renamed to `status/active` — existing issues carry the old label; queries and automations break |
| **File renamed or moved** | A slash command or hook is relocated — consumers' re-copy commands reference the old path |
| **`.auto-version` format change** | Tooling or docs that parse the version stamp break |

When in doubt, treat the change as breaking. It is safer to cut a major version
and provide migration steps than to silently break a consumer.

---

## How breaking changes are signaled

Three signals always accompany a breaking release:

1. **A new major tag** — Auto publishes `vX.Y.Z` and creates a **new floating
   major tag** (`v2`) rather than moving `v1`. Existing `@v1` consumers are
   untouched until they opt in.
2. **An entry in this file** — a dated `## vX.0.0` section appears below with a
   description of each breaking change and step-by-step migration instructions.
3. **A `### Breaking Changes` note in `CHANGELOG.md`** — links back to the
   relevant section of this file.

If any of the three signals is missing, the release is not correctly marked as
breaking. Maintainers: see the checklist in [For maintainers](#for-maintainers).

---

## Major upgrades — opting in to a new major

When Auto ships a new major (say `v2`), your CI does **not** change on its own:
you stay pinned to `@v1` and keep running the last `1.x` reusable workflow. To
adopt the new major:

1. Read the matching `## v2.0.0` migration section in this file end to end.
2. Perform any instruction-file re-copies it calls for (snapshot model — see
   [above](#instruction-files--upgrade-by-manual-re-copy-snapshot-model)).
3. Bump the reference in `.github/workflows/pr-checks.yml`:

   ```yaml
   # from
   uses: Mpfk/auto/.github/workflows/reusable-pr-checks.yml@v1
   # to
   uses: Mpfk/auto/.github/workflows/reusable-pr-checks.yml@v2
   ```

4. Open the change as a pull request and confirm CI is green before merging.

You upgrade on your own schedule; nothing forces the jump.

---

## Per-release migration format

Each breaking release gets one top-level section in this file. Use the following
template verbatim:

```markdown
## vX.0.0 (YYYY-MM-DD)

### Breaking changes

#### <Short name for change 1>

- **What changed:** One sentence describing the change precisely (old name/path/key → new name/path/key).
- **Why:** One sentence explaining the motivation.
- **Migration steps:**
  1. Step one (command or file edit).
  2. Step two.
  3. Verify step (what to check to confirm success).

#### <Short name for change 2>

- **What changed:** ...
- **Why:** ...
- **Migration steps:**
  1. ...
```

Rules for migration step authoring:

- Write steps as imperative commands (`Run`, `Edit`, `Delete`, `Replace`).
- Include the exact file name, label name, or config key — do not make consumers
  infer it.
- For label changes, include the GitHub CLI command to rename or delete the
  label on existing issues.
- For `workflow.conf` key renames, include both `grep` (to find uses) and `sed`
  (to rewrite) one-liners.
- If the major bumps the reusable-workflow contract, include the exact
  `uses:` ref edit (`@v1` → `@v2`).
- End with a concrete verification step so the consumer knows when they are done.

---

## Release history

## v2.0.0 (2026-12-22)

### Breaking changes

#### Move routine coordination to the agent

The default `agent` snapshot contains zero workflows. GitHub Native adds the
hosted PR caller and Copilot setup. The agent now records progress, reconciles
issues with PRs, verifies a merge, and removes only its own unchanged branches.
Existing projects retain their workflows until maintainers migrate them.

1. Save the current target SHA, workflow states, branch rules, required app IDs,
   reviewers, pending requests, project configuration and installed plugin.
   Keep open work on its existing policy until it finishes or is reconciled.
2. Select `agent` for projects with complete workspace coverage. Select
   `github-native` to retain GitHub-hosted checks or Copilot setup. Use
   `bin/publish-template --ref v2.0.0 --profile agent --out "$preview/agent"`
   only after the release exists. Replace `agent` with `github-native` for
   that profile. A historical `--ref` deliberately exports historical code.
3. Integrate the matching runtime, hooks and instructions in a disposable copy.
   Merge project-specific rules into `AGENTS.md`, `CLAUDE.md` and provider
   files. Preserve the project README, changelog, tests, application code,
   ownership, deployment workflows and any custom checks.
4. Compare the contents and triggers of `ci-issue-gate.yml`,
   `issue-native-automation.yml`, `issue-state-guard.yml`, `pr-issue-sync.yml`
   and `repo-setup.yml` in `.github/workflows/`. Check older split
   `test-suite.yml`, `workflow-policy.yml`, `conventional-commits.yml`,
   `labels-sync.yml`, `copilot-setup-steps.yml` and `pr-checks.yml` too.
   Preserve required behavior and local edits. Retire a trigger only in an
   authorized change after equivalent coverage passes. A name match alone
   cannot establish ownership.
5. Confirm that a routine request links its issue, isolated branch and PR,
   runs the real test suite, obtains independent review of the latest revision
   and verifies cleanup. Check that a missing requirement holds the PR in draft.
   Exercise the full flow in a disposable project before migration.

#### Use trusted verification and replayable tests

The verifier derives checks from approved base policy. Empty or fully skipped
runs cannot pass. Explicit command overrides and self-reported review or CI
flags from earlier versions no longer establish coverage.

1. Find old invocations with
   `git grep -nE -- '--ci-status|--local-review-pass|--test-command|--only-actions|--expected-policy|--checks|ACTIONS_DISPATCH'`.
   Follow [the dispatch migration](#retiring-on-demand-validation) for any
   intermediate snapshot with the retired runner. Keep unresolved failures
   and pending attempts open until reconciled.
2. Preserve the project's literal `TEST_CMD`, `MAIN_BRANCH`, `SRC_DIRS` and
   `TEST_DIRS` in `workflow.conf`. Use `VALIDATION_MODE=automatic` and
   `TDD_REPLAY=required` for the normal case. Describe platform-specific
   checks in the approved [validation policy](validation.md). Run
   `bin/setup-hooks` for each participating checkout. Rebuild the private
   adapter from the same source as the repository tools.
3. Record a real failing assertion in the initial `Auto-Red` commit.
   Keep that proof script unchanged through the final head. Run the trusted
   verifier against the exact base and proposed head. Authenticate reviewer
   and GitHub status evidence separately. Reuse a check only if a trusted
   adapter can verify its current identity and outcome.
4. Confirm the same test fails for its intended reason and passes after the
   fix. Confirm that a stale review, altered report or skipped suite cannot
   authorize a merge. Roll back the runtime and its matching policy as a unit
   if any control regresses.

#### Keep GitHub Native an explicit choice

The reusable workflow retains its inputs and permissions. The qualified
GitHub Native template calls `Mpfk/auto/.github/workflows/reusable-pr-checks.yml@v1`.
Do not move an existing caller as a side effect of a snapshot upgrade.

1. Keep `@v1` pinned for the existing contract. Only after the new major
   channel exists, opt in separately by changing the caller suffix to `@v2`
   in `.github/workflows/pr-checks.yml` if that channel is desired.
2. Verify the actual PR contexts `checks / policy`, `checks / test` and
   `checks / check-commits` with their source app on a real PR. Preserve
   independent approvals, merge queues and deployment checks. Confirm a
   failing or missing check blocks merge before accepting any rule change.

### v0.4.0 (2026-09-18)

Native OpenAI Codex support is a backward-compatible snapshot addition. Existing
Claude Code and Copilot entry points keep their names and behavior.

Consumers adopting Codex should re-copy these paths together:

```text
AGENTS.md
.agents/
docs/auto/playbooks/
bin/auto-review-preflight
.github/codex/
docs/auto/codex-setup.md
docs/auto/codex-github-action.md
```

Also re-copy `CLAUDE.md`, `.claude/commands/`, `.github/copilot-instructions.md`,
and `.github/agents/` so all provider adapters reference the same shared core.
No `.codex/config.toml`, plugin, active Action, or OpenAI secret is required.

### v0.1.0 (2026-06-13)

This is the initial release of Auto. There are no previous versions to migrate
from; no manual steps are required.

---

## For maintainers

### When to cut a major vs minor release

| Change type | Version bump |
|-------------|--------------|
| Breaking change (any category in [What counts as a breaking change](#what-counts-as-a-breaking-change)) | **MAJOR** |
| New slash command, new doc, new hook, additive reusable-workflow behavior | **MINOR** |
| Bug fix, doc correction, CI fix that does not change the reusable-workflow contract | **PATCH** |

If a single release contains both breaking and non-breaking changes, it is still
a **MAJOR** release.

### Checklist for shipping a breaking change

Complete all four steps before publishing the release:

- [ ] **Add a migration entry to this file** (`docs/auto/UPGRADING.md`) using the
  template above. The entry must be complete enough that a consumer can migrate
  without reading the diff.
- [ ] **Add a `### Breaking Changes` subsection to `CHANGELOG.md`** under the new
  version section, with a link to the corresponding section in this file.
- [ ] **Bump the MAJOR version** in `.auto-version` (reset MINOR and PATCH to `0`).
- [ ] **Create a new floating major tag** (`v2`, `v3`, …) rather than moving the
  existing one, so `@v1` consumers are not upgraded silently. See
  [release-process.md](https://github.com/Mpfk/auto/blob/main/docs/auto/release-process.md#breaking-changes).

Do not publish the release until all four items are checked. A breaking release
that ships without migration steps is a support incident waiting to happen.
