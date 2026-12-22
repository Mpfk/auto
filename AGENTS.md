# Auto repository guidance

For every ordinary implementation request, fix or resume, use Auto. Read
`docs/auto/playbooks/core.md` and `docs/auto/playbooks/auto.md` before acting.
Use `docs/auto/playbooks/github.md` for GitHub work and the relevant phase
playbook. A configured Auto Developer session uses these same rules.
Planning, advice and review are read-only. Honor explicit draft limits.

- Verify trusted scope and delegation. Record Gate 1 on the issue. Use
  `issue/{number}` or a documented host-assigned branch and one draft PR per
  implementation. Never commit directly to the default branch.
- Commit a failing test before implementation. Keep Red-Green-Refactor history
  and Conventional Commits. Update affected docs under `docs/` or an allowed
  root or provider path.
- Run `bin/setup-hooks` in each checkout and worktree. Honor `workflow.conf`,
  including `TEST_CMD` or detection. For framework changes, run all executable
  `tests/*.sh` suites and validate repository skills with the Codex validator.
- Split independent work into isolated child issues and worktrees. One
  coordinator allocates writers and serializes merges. Resume from live facts.

## Code Review Rules

Require `bin/auto-review-preflight` PASS and independent review of the current
head. For Codex PRs request `@codex review`. On unavailability, error or a
five-minute timeout, use a fresh independent `codex-local` reviewer. Record the
review on the issue per `docs/auto/playbooks/review.md`. Unresolved P0/P1
findings, missing coverage, stale evidence and unmet external requirements
block merge. Under trusted delegation, finish each qualifying PR without
another prompt. Verify merge, issue closure and safe branch/worktree cleanup.
