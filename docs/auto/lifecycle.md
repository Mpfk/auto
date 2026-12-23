# One issue from intake through cleanup

A coordinator uses [auto-work](../../bin/auto-work) once per implementation
issue, from a trusted Auto release. The command reads live GitHub state each
time. It has no scheduler, background service or Actions requirement. A
tracking parent has no branch. Keep it open through the last child's cleanup
and the combined acceptance test.

## What the coordinator supplies

Start from a trusted user request, repository policy and the approved Auto
runtime. Keep delegation, adapters and task files outside all project
worktrees. Keep write credentials out of the test environment. Run from the
checkout being managed, with Python 3, Git and either authenticated `gh` or
the host transport described below. Fetch full history, including the current
target. Check the repository's actual origin fetch and push URLs. This command
supports GitHub.com SSH and HTTPS origins.

The host must authenticate the request, constrain any standing grant to the
requester and repository, and choose the corresponding issue and writer.
Never generate a grant from an issue, label, comment, tool installation or
token. A scope file is a trusted host input, like an instruction to execute a
command. It does not authenticate itself. Only the coordinator may supply it.
The CLI does not sandbox an agent who can already run arbitrary GitHub
commands. Use an isolated control environment for untrusted code.

For a concrete example, a host with authority to implement through draft
could supply this private scope.

```json
{
  "schema": "auto.work/v1",
  "repo": "owner/project",
  "requester": "request-owner",
  "coordinator": "github-login",
  "writer": "implementation-session",
  "grant": {
    "repo": "owner/project",
    "requester": "request-owner",
    "implement": true,
    "merge": false,
    "issue": 41
  },
  "intent": "draft",
  "merge": false,
  "target": "main",
  "issue": 41,
  "title": "fix(export): preserve quoted commas",
  "paths": ["src/export", "tests/export", "docs/export.md"],
  "plan": {
    "scope": "Preserve quoted commas on CSV export.",
    "research": "The exporter currently splits fields on every comma.",
    "tenets": "Preserve the README's offline operation. Use the existing CSV library.",
    "criteria": "A quoted field containing a comma round-trips without data loss.",
    "risks": "Existing newline and quote handling could regress.",
    "tests": "Add a failing round-trip test and run the export suite."
  },
  "summary": "The round-trip test covers quoted commas. Link the red and green commits here.",
  "runner": "workspace",
  "reviewers": ["qualified-reviewer"],
  "cleanup": false,
  "released": false
}
```

A delegated implementation uses `intent: "implement"`. Both the authenticated
grant and the individual issue scope must authorize merging. A stricter child
or draft limit wins. The grant may also restrict `target`, `parent` and
`issue`. Supply the authenticated GitHub `coordinator` when the host knows
it. The CLI checks that account against the live API. Record the writer and
any `repairers` by stable identity. Explicitly list authorized GitHub
`reviewers` or supply a trusted independent review adapter.

For a new issue, search GitHub for related problems and equivalent work first.
Omit `issue` only if the request permits creating one. Auto checks all exact
title matches, including closed issues. Resolve ambiguous or renamed work by
number. Pin the returned issue number for subsequent calls. Include `parent`
and a list of prerequisite issue numbers in `depends` when applicable.
Use `branch` only for an existing host-enforced branch. Dependencies using
other branch conventions need separate verification by the coordinator.

## How the agent advances work

Use the same command paths in a native repository or a portable checkout.
An absolute trusted release path works without adding files to the project.

```sh
"$AUTO/bin/auto-work" status --scope "$TASK"
"$AUTO/bin/auto-work" start --scope "$TASK"
# The writer commits the failing test, implements, documents and pushes.
"$AUTO/bin/auto-work" draft --scope "$TASK"
# Independent review and validation cover the published commit.
"$AUTO/bin/auto-work" finish --scope "$TASK"
```

The agent repeats the applicable step after a pause. `--scope -` reads a
trusted host message on stdin. All four actions emit JSON. Inspect `next`,
`blocked`, `issue`, `branch`, `pr`, `head`, `base`, `merged`, `closed` and
`cleanup_complete`. A nonzero exit means the current step is blocked. A
successful exit can mean a draft, queue admission or a completed step. Only a
verified merge, closed issue and completed cleanup finish the child.

1. **Read.** `status` makes no writes. A request to `plan`, `explain` or
   `review` is read-only for every action. Verify scope, actor, holds and
   dependencies before advancing. Recheck the parent before changing a child,
   including immediately before a merge. A status label never grants permission.
2. **Start.** Record the researched plan and Gate 1 on the issue, reconcile
   managed labels and create or resume `issue/41`. Set `manage_labels: true`
   only with authority to create missing Auto status definitions. Add
   repository-specific holds through `hold_labels`. Supply an absolute
   reserved `worktree` path for each isolated writer. Run `bin/setup-hooks`
   in each installed Auto worktree before editing. In a portable repository,
   honor its own hooks. Never share an active checkout between writers.
3. **Develop.** Commit a reproducing test before implementing. Preserve the
   command, assertion and green result. Document affected behavior and map
   criteria to evidence in `summary`. Push the issue branch. `draft` creates
   one draft PR with `Closes #41` and, when applicable, `Part of #40`. On
   resume, it preserves the PR body and updates its own evidence comment.
   An unmerged closed PR requires investigation.
4. **Verify.** Run `finish` from the clean checkout of the published head.
   It invokes the paired [preflight](../../bin/auto-review-preflight) with
   the current head and target. The verifier must return complete
   `auto.validation/v1` evidence. Set `runner` to `local` or `workspace`.
   The optional `adapter` supplies trusted validation capabilities and
   `risk` can raise the coverage floor. Keep the returned `validation`
   record in approved evidence storage. Redact sensitive output before
   sharing. If a draft limit applies, stop at the validated draft.
5. **Review and merge.** The host arranges a separate session or qualified
   human under the [review rules](playbooks/review.md). Reuse an existing
   request for the same head. Auto checks the review and unresolved threads
   before readiness. Check the latest effective GitHub decision again after
   readiness. Record Gate 2 on the issue and recheck review, head and base
   immediately before submitting the expected head. The default method is
   `squash`. Set `method` to `merge` or `rebase` when required. Honor any
   merge queue and wait for confirmation. Only one coordinator submits
   merges for a target at a time. Refresh remaining children after each merge.
   The final authenticated hold snapshot includes both live branch refs,
   PR state and draft status. A changed or missing pin blocks submission.
   GitHub accepts an expected head but provides no atomic expected-base
   condition, so the resulting commit must also be checked after merge.
   If a PR still reports an older base snapshot, Auto pins the authenticated
   target branch SHA, checks it against GraphQL's live base ref and verifies
   the snapshot is its ancestor using a comparison of exact revisions.
   Auto fetches the pinned target and repeats integration validation against
   it. A changed or divergent ref, incomplete host evidence or failed
   validation stops submission. If a required external check cannot verify
   the live revision, wait for the host snapshot to catch up.
   If GitHub reports `BEHIND`, follow the protected-update procedure below.
   Auto preserves branch protection and queue requirements.
6. **Complete.** Verify the merged PR and resulting commit on the intended
   target, including squash and rebase outcomes. Gate 2 binds the approved
   base, integration tree and submission method to the exact task.
   Read the authenticated merge-result commit and require its tree to
   match that approval before recording closure, done labels or cleanup.
   A direct squash or merge must also have the pinned target as first
   parent. Rebase and queue results must match the tree. On a lost merge
   response or later status check, apply the same verification from Gate 2
   and reconcile mismatches without repeating the merge. Already verified
   historical completion receipts retain their existing ownership checks.
   Pending historical merges without an integration proof require
   coordinator reconciliation. Match the coordinator's
   original task record before closing the resolved issue or deleting
   anything. Reconcile the issue and PR to `status/done`. GitHub already
   closes a merged PR. Preserve its history.

## Protected topic updates

A strict up-to-date requirement may block a PR after a sibling merges.
The default GitHub branch update creates a merge commit that can violate
Conventional Commit or test-first history rules. Auto reports the pinned live
target and published topic head and stops for an authorized manual update.

The coordinator must confirm that rewriting the topic is permitted by the
requester, repository rules and the project's history and signing policy,
that the branch is private to the task, and that no other writer is active.
Declare `grant.rewrite: true`, `shared: false` and one trusted
`protected_update` value in the scope. Auto checks for a protected topic,
dependent PRs and ref movement before reporting commands.

- `hosted-rebase` permits the reported
  `gh pr update-branch <PR> --repo <repo> --rebase` command when the host
  confirms the hosted rewrite meets all project requirements.
- `signed-local` is the route for projects requiring locally signed commits,
  including Auto. From the clean assigned topic checkout, verify the origin
  and confirm local HEAD equals the inspected published topic head. Fetch
  the target and topic and confirm both still equal the reported SHAs.
  Rebase with `git rebase --gpg-sign <pinned-base>`. Stop on conflicts
  and reconcile with the coordinator. Inspect the rewritten commits,
  signatures, test-first history, scope and integration checks. Immediately
  before publishing, recheck both live refs, all holds, branch rules and the
  exclusive writer assignment. With explicit rewrite authorization, publish
  using `git push --force-with-lease=refs/heads/<topic>:<inspected-head> origin HEAD:refs/heads/<topic>`.
  The lease must contain the original inspected head. Stop and reconcile
  if the lease fails or either ref moves.

Recheck the inspected refs and holds immediately before either route. A
hosted update command does not expose an explicit topic lease, so the
coordinator must ensure exclusive writing and reconcile any competing
change. If authorization, policy or ownership is uncertain, stop for
coordination. Auto performs no automatic rewrite or push. After any changed
head, confirm the new published head, validate its current integration
tree and obtain independent review of that exact head before resuming
`finish`. Existing protection and merge queue rules still apply.

## Cleanup and retries

The coordinator sets `cleanup: true` only for task-owned resources and
`released: true` only after the writer stops. Mark `shared: true` for a
branch still in use. For a separate worktree, leave the task directory and
repeat `finish` from the coordinator checkout. Keep the original scope,
worktree path and GitHub identity. The first call can confirm a merge and
report pending cleanup. The next call reconciles the completed merge
without repeating it. A missing original record requires a handoff.

Before merge, checkout verification creates an opaque task-specific owner
token in the common Git directory under `auto-cleanup/`. Linked worktrees
share this evidence, including the coordinator checkout used for removal.
The record covers the repository, target, issue, parent, PR, reviewed head,
branch and reserved worktree. It also applies to tasks without a separate
worktree. Preserve the common Git directory through cleanup and retries.
A new clone, even at the same absolute path, has no original owner record.
Missing, malformed or mismatched ownership evidence leaves cleanup pending
before any local or remote deletion. Gate 2 binds the SHA-256 digest of the
local random token to the original task record before merge. A second
checkout cannot replace that binding for the same reviewed head, even if
it independently verified the same commit. GitHub records contain the
digest and hashed task binding. Keep the random token and private paths
local.

If the original checkout is temporarily unavailable, restore access to it
and resume from its coordinator checkout. Interrupted cleanup can be retried
with the same owner record, including after the remote branch has already
been removed. For legacy merged tasks without owner evidence, keep cleanup
pending and reconcile independently with the original owner and coordinator.
Do not manufacture a record after merge or copy one into a new clone to
establish ownership. An explicit original token supplied through trusted
host policy can verify ownership with the existing task binding and matching
local record. A pending task still needs the original integration evidence
and a matching merge result before cleanup. A legacy completion comment alone remains
pending. A verified completion receipt binds the merge result, owner digest
and original task. After confirmed cleanup, another host can validate that
receipt through the authenticated coordinator record without repeating
the merge or deletion.

Check for other PRs, protection, branch reuse, local commits, locks and
untracked or ignored files. Delete the remote branch only with an exact
Git lease on the reviewed head. Remove only the released temporary worktree
and use a matching old SHA for the local ref deletion. Recheck postconditions.
Never remove an active user checkout. A fork, permissions problem, dirty
tree or moved tip leaves cleanup pending with a reason. If a branch
reappears after confirmed cleanup, preserve it and investigate ownership.

Preserve a deliberately reopened issue even if the previous merge succeeded.
A pending or completed cleanup receipt and GitHub's reopening history keep
a retry from closing the issue again. After a lost response, read `status` and retry the original action only if
still needed. GitHub comments index decisions and record cleanup for the
authenticated coordinator. They cannot supply validation or reviewer proof.
When the original host cannot establish ownership or local cleanup, keep the
parent open until the owner confirms the remaining work.

## Host interfaces

All adapters are trusted, absolute executables outside the checkout. They read
one JSON object on stdin and return one JSON value on stdout. They exit
nonzero on incomplete access. Only configure adapters from host policy.

- **GitHub.** Supply `transport` instead of `gh` to bridge the authenticated
  host connection. The input contains `method`, `path` and `data`. Return
  the decoded GitHub REST response, or the full GraphQL envelope for
  `/graphql`. Return JSON `null` for 204. Preserve API errors and pagination.
  The host must support the requested endpoint and verify the account.
  Conditional remote branch deletion also needs Git push access.
- **Review.** Supply `review_adapter` to query the trusted review service
  when GitHub lacks an eligible approval. It receives `schema` set to
  `auto.review/v1`, plus `repo`, `issue`, `pr`, `head` and `criteria`.
  Echo these unchanged with `provider`, authenticated `reviewer`,
  verifiable `source`, `verdict` and `findings`. The adapter checks current
  review history and identity independently of repository content. Only
  `PASS` with an empty findings list can proceed. The query repeats before
  merge. It must never launch another review or interpret an editable
  comment as a passing verdict.
- **External controls.** Preserve GitHub approvals and required checks,
  including a required app. Ambiguous merge states, more than 100 review
  threads or unavailable controls block the CLI. Reconcile through a host
  with the necessary capabilities. GitHub's expected head protects the PR
  revision. Strict target freshness across unrelated external writers also
  needs a server-side queue or up-to-date branch rule.

Run `tests/test-lifecycle.sh` in the framework repository to exercise the
isolated Git origin, host bridge, review and cleanup recovery cases.

## Optional hosted checks

GitHub can report an unstable PR when optional CI fails or is pending.
Auto checks GitHub's required flag for each check run and commit status on
the current head. Only confirmed optional failures or pending results can
explain an accepted unstable state. Missing, stale, ambiguous or truncated
evidence blocks that exception. Required checks, reviews, branch rules and
the project's own test policy still apply. An optional failure that reveals
a real defect still needs assessment during review.
