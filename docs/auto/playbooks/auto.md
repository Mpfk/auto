# From request to delivery

Contract `AUTO-AUTO-v2`. Apply [core](core.md) and [GitHub](github.md).

## Inputs

A trusted task, issue or PR and the target project's constraints. Read
[the command guide](../agent-flow.md) and inspect available capabilities.
Use the same path for a plain request and an explicit workflow invocation.

## Outputs

A verified result for every in-scope issue, the combined outcome for a parent,
or a precise description of pending work with owner and next safe action.

## State transitions

1. Route once. Use GitHub records, commits and verified evidence to resume.
   A merged PR goes directly to verification and cleanup. Never recreate its branch.
   After read-only reconciliation, [select the task runtime](../agent-flow.md#check-for-runtime-updates)
   before research. For hosts delegated to track upgrades, supply the
   verified coordinator and `grant.file_updates: true`. Report the separate
   upgrade issue or any filing warning. Keep the primary issue and pinned build.
   Bind the issue after creation and give children the parent's pinned build.
2. Search before filing an [issue](issue.md). Follow the [research](research.md)
   and [structured plan](../lifecycle.md) guidance. Verify the description,
   tenets and Gate 1. Refresh material decisions on the issue after review.
   Split work only when each result can be delivered safely on its own.
3. One coordinator owns the [schedule](../coordination.md). Fan out independent
   writers in isolated worktrees or cloud tasks. Sequence overlapping work.
   Give every worker its issue, scope, allowed paths, dependencies and checks.
   Require host confirmation of each start. Workers never delegate recursively.
4. [Develop](develop.md), [document](document.md) and [review](review.md).
   Fix failures, rerun affected checks and refresh review on every new head.
   Apply the [validation rules](../validation.md) locally or in an approved
   workspace. Keep missing coverage in draft. Only GitHub Native adds hosted
   workflows. Verify all required external checks separately.
5. [Merge](merge.md) each passing PR in turn. Recheck remaining PRs against
   the updated target. Verify cleanup and run combined acceptance before closing
   the parent. Record a failed outcome and schedule a linked repair if needed.

## Stopping conditions

Wait only for bounded operations. Preserve explicit holds. If a worker
disappears, reconcile its checkout, commits and PR before assigning another.
A stopped task needs a new authorized invocation or a configured host trigger.

## Gate authority

Apply the requester's trusted limits, including draft-only and phase-only
requests. Automatically record both decisions when delegated and proved.
The coordinator retains responsibility for merge and final verification.
