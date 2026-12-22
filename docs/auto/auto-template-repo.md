# Auto template repository

[Auto](https://github.com/Mpfk/auto) hosts the framework, its release tags and
the reusable PR checks. [Auto template](https://github.com/Mpfk/auto-template)
holds the last published snapshot. **Use this template** copies that snapshot
once. Inspect its workflows and version before choosing it. A framework merge
does not publish a template or migrate any project.

## Start a project

1. Choose the [workflow profile](profiles.md). The new default is `agent`.
   Use `on-demand` for optional hosted validation or `github-native` for
   automatic PR checks and Copilot setup.
2. Create the repository from the intended snapshot. Read the README and
   [shared workflow](playbooks/core.md). Set up authorized GitHub access
   and project reviewers. Run `bin/setup-hooks` in each clone and worktree.
3. Open a setup issue and work on `issue/<number>`. Follow the first-PR
   steps below. The template already names your suite in `workflow.conf`.
4. Open a linked draft PR. Use the same evidence, independent review and
   merge rules as for any subsequent change.

## The first project PR

All three profiles reserve `tests/run.sh` for your project. Start with a real
failing test and a nonempty `tests/run.sh` that runs your full suite. For
example, a first test in `tests/value.sh` might check a command's output.
Your suite can start with a single line.

```sh
bash tests/value.sh
```

Run `bash -eo pipefail tests/run.sh` and verify the intended failure. Commit
both test files with a `test` subject and an [Auto-Red trailer](validation.md)
naming the failing test and its actual assertion. Add the implementation in
a separate commit and rerun the same suite. Reviewers verify that the suite
executes real checks and fails on errors. A missing or empty runner fails
even if the PR proposes a different command.

Preflight always selects the command from the approved base. Keep the runner
as the project grows, or propose a new `TEST_CMD` in a reviewed change. Run
both suites during the transition and keep the old entry point working until
that change merges. You can also select detection by setting `TEST_CMD=""`
once exactly one project marker is present. The next PR uses the new base.
Existing repositories keep their current configuration.

## What is copied

All profiles include the agent instructions, shared playbooks, hooks,
preflight and runtime, label definitions, issue and PR templates, framework
guidance and starter configuration. The template omits maintainer tests,
publishing tools and the framework's own reviewer assignments. The Codex
prompt and schema assets do not activate a workflow.

## Who updates the files

The project owns the snapshot. Keep local documentation, configuration and
customizations when adopting a reviewed update. Only GitHub-native callers
tracking `@v1` receive compatible upstream PR-check logic when the major tag
moves. The on-demand workflow, local checks and other files remain snapshots.
See [file ownership](file-buckets.md) and [upgrading](UPGRADING.md).
