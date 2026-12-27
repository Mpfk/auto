# Operating Auto in any coding environment

Use [core](playbooks/core.md), [the workflow](playbooks/auto.md) and the
[GitHub capability contract](playbooks/github.md). An ordinary implementation
request starts intake. Planning, explanation and review alone stay read-only.
A trusted grant can cover both gates. Keep a draft limit even when merge was
previously delegated. Explicit commands are optional.

## One implementation

Use a trusted release or the approved base copy of the commands. Run them
from the target Git root. Set `AUTO` to the absolute runtime directory.
`REQUEST` and `SCOPE` below are absolute paths to private host-owned JSON
outside all target worktrees. Do not turn an issue body into a grant.

```sh
"$AUTO/bin/auto-coordinate" route --request "$REQUEST"
"$AUTO/bin/auto-work" status --scope "$SCOPE"
```

For example, a user asks to fix CSV quoting. Search for matching work first.
Follow [issue intake](playbooks/issue.md) and [research](playbooks/research.md).
Cite the failing writer and a sample row. Explain why the selected fix keeps
quoted fields intact. Map each criterion to a reproducible test.
Use a [single-issue scope](lifecycle.md) for the matched or new issue and
check [routing authority](coordination.md). Execute only the next permitted
step and inspect the returned JSON before proceeding.

| Observed state | Next step |
| --- | --- |
| Read-only or unauthorized | Return the requested analysis or identify missing authority. |
| Plan verified, no active change | `auto-work start --scope "$SCOPE"`. Check Gate 1, issue and branch. |
| Branch assigned | Commit the failing test, passing implementation and any refactor. Update docs. |
| Work ready for validation | `auto-work draft --scope "$SCOPE"`. Keep one PR for the issue. |
| Open PR | Validate and request independent [review](playbooks/review.md). Repair failures and rerun affected checks. |
| Finish authorized | `auto-work finish --scope "$SCOPE"` rechecks the current head and GitHub controls. |
| Merged or response lost | Run status first, then finish only outstanding cleanup. |
| Several issues | Use [coordination](coordination.md) and verify the combined result. |

## Validation and recovery

Use full commit IDs from the current PR and the intended target. For a cloud
host use `--runner workspace`. See [validation](validation.md) for provider
adapters, evidence identity, mode selection, unavailable checks and retry rules.

```sh
"$AUTO/bin/auto-validate" --plan --json --base "$BASE" --expected-base "$BASE" \
  --expected-head "$HEAD_SHA" --repo "$REPO" --issue "$ISSUE" --pr "$PR"
"$AUTO/bin/auto-review-preflight" --json --base "$BASE" --expected-base "$BASE" \
  --expected-head "$HEAD_SHA" --repo "$REPO" --issue "$ISSUE" --pr "$PR"
```

Use local or workspace coverage. Agent validation never dispatches Actions.
Missing protected checks remain blockers. Neither a successful local command
nor a green workflow alone proves coverage. On resume, rederive scope and
required checks, verify reusable attempts and rerun gaps. Repeat independent
review for a new head. Do not infer a pass from a comment or status label.
The agent, approved host or GitHub-native integration must actually be running
to advance work. Auto installs no permanent scheduler.
