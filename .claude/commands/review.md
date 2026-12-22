---
description: "Independently review the current PR head against Auto evidence and project requirements."
argument-hint: issue_number branch "acceptance criteria"
---

Read `docs/auto/playbooks/core.md`, `docs/auto/playbooks/github.md` and
`docs/auto/playbooks/review.md`. Follow the shared decisions and scope limits.
Use an independent session. Run `bin/auto-review-preflight` and map the latest
diff to criteria. Return unresolved findings. Leave merging to the coordinator.

Use `$ARGUMENTS` as task context within the current request.
