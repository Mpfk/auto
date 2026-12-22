# Test-first development

Contract `AUTO-DEVELOP-v2`. Apply [core](core.md) and [GitHub](github.md).

## Inputs

One authorized implementation issue after Gate 1, an isolated checkout,
owned paths, target revision and a reproducible test command.

## Outputs

A linked draft PR with Conventional Commits (`type(scope): description`),
failing and passing command results, criteria mapping, docs, risk and rollback.

## State transitions

1. Use `issue/{number}` unless the host enforces another name. Record its
   binding to the issue. Run `bin/setup-hooks` in every native worktree.
   Never commit to the default branch.
2. Commit only the failing behavior test first. Demonstrate the intended
   failure. Put the command and assertion in the test commit body, for example
   `Auto-Red: tests/export.sh | FAIL: quoted fields lost`. Implement the smallest
   passing change. Follow [validation](../validation.md) for replay evidence.
   Refactor while green. Preserve the commits for review. For documentation
   check policy, links and formatting.
3. Update [docs](document.md) and publish or update a single draft via
   `bin/auto-work draft`. Bind evidence to the actual issue, PR, base and head.
   A host-managed branch still requires the same history and checks.

## Stopping conditions

Pause only the affected unit on file conflicts, missing runtime, an unrelated
failure in the red phase, changed authority, scope expansion or a hold.
Report test failures and repair them before continuing to merge.

## Gate authority

The worker cannot approve its own review or merge. Pass evidence back to
the coordinator. The coordinator rechecks the latest commit before Gate 2.
