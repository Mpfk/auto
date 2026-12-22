# Gate 2, merge and cleanup

Contract `AUTO-MERGE-v2`. Apply [core](core.md) and [GitHub](github.md).

## Inputs

Trusted merge scope, completed acceptance criteria, linked implementation
issue and PR, base, expected head, branch ownership, worktree inventory,
current preflight, independent review and required external decisions.

## Outputs

Verified merged PR on the intended target, closed issue, preserved evidence
and a status for each local branch, remote ref and worktree. Report
`cleanup_complete` only after rereading the result.

## State transitions

1. Confirm the reviewed SHA equals the current PR head and reread the base,
   scope, holds, findings, preflight, approvals and required checks. Keep a
   draft limit. Serialize merges per target and honor required merge queues.
2. Use `bin/auto-work finish`. After a timeout, read state before acting again.
   Queue admission and an unmerged close are pending. Verify the merge result
   on the expected target. A merged PR is already closed.
3. Verify GitHub closed the fulfilled issue or explicitly close it when
   authorized. Reconcile managed labels. Never close an unfinished sibling,
   a parent or a separate tracker ticket via a child PR.
4. Follow [lifecycle](../lifecycle.md) for cleanup. Confirm the source still
   belongs to the task at the merged head. Preserve forks, shared, protected
   and updated refs. Use a lease on the remote. Release workers before removing
   a clean, idle task worktree. Check local branch ownership and other checkouts.
   Record removed, already absent, retained by policy or pending with reason.
5. Resume only pending steps. Verify combined acceptance and required cleanup
   before closing a tracking parent. Keep it open if either is incomplete.

## Stopping conditions

A changed commit or target, unverified merge, blocked review, missing authority,
ambiguous response or unsafe cleanup requires reconciliation. Never repeat a
merge to fix cleanup. Preserve dirty, shared, active or newer work.

## Gate authority

Only the authorized coordinator can advance the PR after every condition
passes. Enforce external branch controls and repository merge methods.
An Actions quota failure grants no exception to required checks.
