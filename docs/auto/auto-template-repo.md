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
3. Open a setup issue and work on `issue/<number>`. Configure the project
   suite in `workflow.conf` when auto-detection is insufficient. Verify
   actual checks execute. A missing suite blocks validation.
4. Open a linked draft PR. Use the same evidence, independent review and
   merge rules as for any subsequent change.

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
