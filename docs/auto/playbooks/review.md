# Independent review

Contract `AUTO-REVIEW-v2`. Apply [core](core.md) and [GitHub](github.md).

## Inputs

Issue criteria and project tenets, PR, full diff against the current target,
revision, validation records, authors and repairers, and available review sources.

## Outputs

Run `bin/auto-review-preflight`. Record evidence on the issue in this form.
The record links to trusted evidence and does not independently authorize merge.

```markdown
## Review: PASS|FAIL
- Provider: `codex-native|codex-local|claude|copilot` or approved human/agent
- Reviewer: verified identity or independent session and source link
- PR: owner/repository#number
- Reviewed head SHA: `<40-character SHA>`
- Criteria: each criterion and project tenet mapped to evidence
- Preflight: `PASS|FAIL` with tested revision and result link
- Finding links: links or None
```

## State transitions

Review the full current diff, including security, regressions, test quality,
TDD order, Conventional Commits, documentation placement and project tenets.
Read the issue body without relying on chat. Check that the cited sources
support the findings, the chosen approach addresses them and each criterion
has an observed result. If review changes the plan, refresh the description
and Gate 1 within trusted scope before proceeding.
Verify a qualified human or independent session, separate from authors and
repairers. For Codex PRs request `@codex review` once per head. If unavailable,
errored or incomplete after five minutes, use an independent `codex-local`
session in the active environment. A timeout never resolves a finding.

When a trusted external runtime and authenticated GitHub CLI are available,
set the private scope's `review_adapter` to the absolute path of
`bin/auto-codex-review` in that runtime. The read-only adapter checks the
published commit, GitHub bot identity, edit provenance and completed summary.
A changed format, findings or missing evidence requires independent verification
through another trusted review source. The agent issues the review request.

Keep blockers in draft. Link a reproduction, fix the cause and rerun affected
checks. Use [repair coordination](../coordination.md) for distinct findings.
Re-review every new head. A separate person or session verifies repairs.

## Stopping conditions

Missing coverage or identity, stale head, failed preflight, unresolved P0/P1,
failed required checks, substantive defects or a self-review block readiness.
Avoid blocking on personal preferences.

## Gate authority

Review is evidence. Any mandatory GitHub approval is a separate requirement.
A comment, verdict field or provider string alone is insufficient.
