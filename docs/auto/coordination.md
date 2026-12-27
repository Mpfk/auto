# Coordinating one request

Use [the shared workflow](playbooks/auto.md). The coordinator is the only
writer of scheduling decisions. It uses GitHub records and trusted host
identity. It has no daemon, personal defaults or repository-resident grants.

## Route before work

Translate the actual request into `auto.request/v1` in the host. Here is a
fictional example of a previously authorized scope.

```json
{
  "schema": "auto.request/v1",
  "requester": "sam",
  "repo": "example/app",
  "target": "main",
  "intent": "implement",
  "grant": {
    "requester": "sam",
    "repo": "example/app",
    "implement": true,
    "merge": true
  }
}
```

Keep this file private and outside every checkout. The host verifies the
principal and derives the grant from the actual instruction and policy.
The JSON is an interface for a trusted host, never proof of identity by itself.
Use `bin/auto-coordinate route --request /absolute/request.json`. Only
`implement` and `draft` can authorize writes. A draft cannot authorize merge.
A linked `issue` selects resume. An authorized `parent` selects coordination.
Materialize only the matching [child scopes](lifecycle.md). Each may narrow
authority. Record the issue plan, branch and PR, not private policy, on GitHub.

## Multiple issues

Use a tracking issue for the shared outcome, project tenets and combined test.
Break work into changes that can ship separately. Record one checkbox per
child such as `- [ ] #12`. Link back to the parent from each child and include
native links when supported. Never put a closing reference to the parent in a
child PR. For example, independent shortcuts and CSV export can run together.
A shared schema update must land before its dependents.

Apply the [issue standard](playbooks/issue.md) to the parent directly.
The coordinator writes the parent, which never runs `auto-work start`.
Keep cross-cutting research, rejected designs, ordering and integration
criteria in its description. Reserve checklist lines beginning with an
issue reference for actual children. Put a brief explanation after each.

For example, if bulk and preview exports disagree, link both observed
outputs on the parent. Explain why the same CSV dialect must handle both.
Record the shared round-trip check and how to recover from partial delivery.
Each child repeats the relevant observation, its source, the shared constraint
and its own acceptance test. A link alone is insufficient. Reconcile revised
decisions in both places, preserving human edits. On completion summarize
the verified combined result and link the acceptance record.

Add these fields to the trusted request. Each child scope contains the same
parent, repo, target and requester, plus `issue`, `writer`, `paths` (literal
repo-relative files or directories), `depends` (sibling numbers) and its own
plan. Use one writer per issue, a fresh checkout, temporary directory and
nonconflicting ports. Run `bin/setup-hooks` for native worktrees.

```json
{
  "parent": 11,
  "coordinator": "trusted-github-login",
  "children": ["/host/tasks/12.json", "/host/tasks/13.json"],
  "limit": 2,
  "combined": ["bash", "tests/acceptance.sh"]
}
```

Use `bin/auto-coordinate ACTION --request /host/tasks/request.json`. A
trusted absolute `transport` may supply the same GitHub API as `auto-work`.

1. `schedule` reads live child state. Check ownership, holds, dependencies and
   existing assignments. It reports ready issues, waiting reasons and combined
   eligibility. No launch occurs in this read. Built-in hold labels are
   matched case insensitively: `hold`, `on hold`, `do not merge`,
   `do-not-merge`, `blocked`, `status/hold`, `status/blocked` and
   `status/cancelled`. Trusted child scopes can add hold labels.
   A held parent, issue or PR stops affected lifecycle mutations. The
   coordinator and lifecycle reread the relevant records before writes,
   including merge and cleanup. Lifecycle writes finish with a single read-only
   GitHub GraphQL query for the issue, linked PR and parent, using the configured
   authenticated transport. Direct recovery records also enforce these checks
   before lifecycle advancement, resolving the linked PR from the scope's
   approved branch (default `issue/{number}` or the host-assigned branch).
   Missing records, identity mismatches or incomplete
   label lists block the write. The final read reduces the race window but
   provides no server-side lock. Remove the hold explicitly before resuming.
   The portable pre-push issue status hook also recognizes the built-in holds.
2. Serialize coordinator calls, including concurrent defect reports. For each
   selected child run `claim --issue 12`. Launch one isolated host worker.
   Check the actual launch receipt before `started --issue 12 --evidence ID`.
   Pass only the relevant scope and limits to the worker. The worker has no
   permission to delegate. Use a dedicated coordinator login and one active
   coordinator per request. Comments are recoverable assignment receipts,
   never atomic locks or evidence for the merge gate. Immediately before
   writing any assignment event, the authenticated hold snapshot includes the
   parent, selected child and its linked PR when known from current status.
   The selected child's custom holds apply to all three records. A closed or
   cancelled child, closed PR, or closed or reopened parent stops the event.
   Holds on other children leave independent assignments eligible.
3. After a lost response, inspect the host and GitHub before restarting.
   A claim reserves paths even if launch is uncertain. Use `failed --issue 12
   --evidence ID` for a confirmed failure. After reconciling the prior worker,
   `retry --issue 12 --evidence NEW_ID` permits one retry with fresh evidence.
   Preserve failure history. Do not loop or launch a second live writer.
4. Independently review each PR. Merge ready PRs one at a time per target and
   refresh the base for all others. A lagging PR snapshot can be reconciled
   against the corroborated live target by the single-issue lifecycle.
   Repeat integration validation before submitting the next child. A
   protected branch update requires fresh head review and validation.
   Confirm each issue and cleanup with
   `auto-work status`. Resume pending cleanup with `auto-work finish`.
5. Run `close` in a clean checkout of the latest target. This checks the full
   parent checklist, reruns the authorized combined acceptance command, checks
   child outcomes again and verifies closure. Immediately before recording
   acceptance and again before closing, recheck every child's eligibility and
   read the parent, child issues and linked PR holds together. A hold on a
   completed child also prevents acceptance or closure. Use a meaningful acceptance suite
   in an isolated host with no release credentials. A failure leaves the parent
   open. Record the reproduction, repair it and repeat combined verification.

## Distinct findings and repairs

Keep in-scope blockers on their current PR until independently verified.
For a separate, non-sensitive finding, include the originating `issue` or
`parent` and a `finding` object with `component`, `symptom`, `reproduction`,
`criteria` and `sensitive`. Keep secrets and private findings entirely out of
this workflow. Use the project's private channel instead.

Capture observed and expected results, impact and a safe evidence reference
in `reproduction`. Supply concrete checks in `criteria`. Filing a finding
does not approve implementation. Once delegated, research the repair and
supply the full [plan](lifecycle.md) on its issue number. Preserve the
origin marker and report above the managed section.

Search existing tickets by symptom and component. Run `repair` to reconcile
matches and reciprocal links. Authorize creation with `grant.file_findings`.
A separate `finding.tracker` must match `grant.tracker`. Reuse the linked
ticket across retries. Holds on the originating issue, its parent or the
target ticket stop filing or linking findings as applicable. Immediately before
creation, repair reads the originating issue and parent together through an
authenticated hold snapshot. Before either reciprocal comment, it includes the
existing target ticket in that same snapshot when all records share a
repository. For a separate authorized tracker, repair reads both repositories
through the configured authenticated transport, checking the destination
repository last before each reciprocal comment. Creation checks the originating
repository immediately before filing in the tracker. Cancelled issues block
repair. Findings from completed issues remain supported. Resume after the hold
is removed. A consolidated query reduces the window between record reads and
the write, and GitHub offers no atomic hold-check-and-write operation. Separate
repositories require separate reads, so a hold arriving in the earlier
repository after its snapshot can still race the write.
Verify the ticket's resolution separately. A ticket never
clears a blocker. Queue a repair outside the current scope. For an authorized
repair, add one child scope with a fresh agent session, reproduction, allowed
paths and dependencies. A different session verifies the fix.

## Portable runtime

Build a fresh copy with `bin/auto-bundle build /external/path/auto`. Run
`bin/auto-bundle verify /external/path/auto` before use. The bundle preserves
the playbooks, lifecycle, verifier and command dependencies. File digests
detect accidental divergence. Obtain the runtime and manifest from the same
trusted release. Never load them from an unreviewed PR. Keep the runtime
outside the target. Use the target's own setup, tests and documentation
conventions. Do not copy framework files into a portable project.
