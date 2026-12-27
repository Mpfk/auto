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

## Check for runtime updates

Starting with Auto 2.1 and Auto Developer 0.4, the installed coordinator
checks once per new implementation or draft task. **Check-only is the
default.** With project authorization, it opens or reuses one GitHub
upgrade issue per version before the original task runs. It reports the
advertised tag without installing or downloading its code.
Opening a GitHub issue alone starts no jobs. Older snapshots need this
bootstrap once, either through the updated plugin or an approved native
installation. No repository sync, extra token or hosted workflow is needed.

1. Run the installed `route` and read-only reconciliation above. Search for
   open and closed issues, branches and PRs. Check holds and prior task
   records. Skip selection for advice, research alone, reviews, missing
   authority, ambiguous matches, holds and cancellations. A human-filed
   issue can be a first assignment. A missing issue number can be a retry.
2. In the **trusted host request** include a `task` object like the following.
   Persist a unique operation ID before any write. Use `new` only for the
   first assignment of a root task and `resume` for returning work. Pass
   the reconciled numeric `issue`, `parent` and `pr` as top-level fields
   when applicable. Derive limits from approved policy, never issue text.
   The optional version range includes the lower bound and excludes the upper.

   ```json
   {"task":{"id":"example-host-operation-42","state":"new","minimum":"2.0.1","before":"3.0.0"}}
   ```

   When the requester authorizes upgrade tracking, set `file_updates` to
   boolean `true` inside the matching trusted `grant`. Set `coordinator` at
   the top level to the authenticated GitHub login. Use the approved GitHub
   transport or authenticated CLI with Issues read and write access in the
   target repository. Without this delegation, keep the check report-only.

3. From the project root, before research or Gate 1, run the installed
   selector. Keep the bootstrap path separate from the returned task path.

   ```sh
   BOOTSTRAP="$AUTO"
   selection=$("$BOOTSTRAP/bin/auto-coordinate" runtime --request "$REQUEST") || exit 1
   printf '%s\n' "$selection"
   AUTO=$(printf '%s' "$selection" | python3 -c 'import json,sys; print(json.load(sys.stdin)["runtime"])') || exit 1
   ```

   Report the version, commit, source and reason. Use the absolute `runtime`
   for **all** subsequent playbooks, commands, validation and review adapters.
   A reported tag is only an advertisement. The grant and any draft limit
   still apply. Never put host paths or private input on GitHub.
4. When `start` returns an issue number, rerun the selector with the same
   ID, `state: "resume"` and the issue number to bind it. After a lost
   response, reconcile first and reuse that ID. Each child uses its own ID,
   `resume` and the pinned parent number. Never select afresh on a retry.
   Use these bindings through merge and cleanup, even if the plugin changes.

### Upgrade issues

For example, a new task in `demo/app` sees `v2.2.0` on `Mpfk/auto`. The
selector pins the installed `v2.1.0` build and checks open and closed issues
in `demo/app`. It files `chore(auto): upgrade Auto to v2.2.0` there if needed.
The original task proceeds on `v2.1.0`. Report every `available_versions`
entry and each link or filing warning in `update_issues`. The singular
fields `available_version` and `update_issue` refer to the newest entry.
Keep upgrade numbers separate from the task's `issue`. Opening an advisory
grants no permission to install, merge or begin a new task.

The same lookup also checks for **major upgrades**. If `v3.0.0` is available
alongside `v2.2.0`, open a separate migration issue in `demo/app` for
`v3.0.0`. Include breaking changes to review, an approval checkpoint and
rollback steps. A pending migration must not hide a patch for the current
line. Report the latest eligible stable release on the installed major and
the latest stable release in each newer major. Ignore prereleases and moving
aliases such as `v3`. Project version limits constrain installation. Even a
wide range never authorizes an automatic major migration.

Match the exact version marker or canonical title. A closed issue remains
closed. PRs never count as issues. Another repository or another version
gets its own record. Children, resumes, retries, disabled checks, offline
discovery and checks without a qualifying newer tag create no issues.

Use one coordinator or a shared private store per project across hosts.
The selector locks by repository and version and remembers confirmed issue
numbers under `update-issues/`. Independent stores cannot serialize simultaneous
first writes. Issue lookup and confirmation use the host's GitHub transport
separately from the Git discovery timeout.

- `unavailable` means filing could not proceed. Report it, check the login,
  project permissions and holds, and recheck any task constraints.
- `pending` means the write could not be confirmed. The original task keeps
  its build. Later fresh checks can recover a matching issue without another
  POST. Search open and closed issues and verify the original request outcome.
  Only after confirming no issue was created, have the coordinator remove
  the matching pending JSON receipt by repo and version with all writers idle.
  Preserve confirmed receipts, locks and task pins.

### Host policy and recovery

The selector needs Python 3.9+, POSIX file locking and Git. Use a private,
persistent, owner-only directory outside the installation and all worktrees.
The default is `~/.local/state/mpfk-auto`. An absolute `task.cache` overrides
it. Keep the state file, lock and digest directories together. Use one trusted
coordinator or a shared store with reliable locking and atomic renames. Keep
test code and untrusted workers out of that store. Hand off the exact verified
build and state through the trusted host. A missing pin blocks resume. For
legacy work, finish on its recorded original runtime before adopting this flow.

A trusted host can set `task.mode` or a single word in the cache's `mode` file.
The task setting takes precedence. Use `check` for notifications or `off` for
no update traffic. Neither activates downloads. A resumed task keeps its pin.
Only separately authorized `auto` mode fetches newer compatible releases.
It requires Git with SSH tag verification and OpenSSH. It verifies the exact
annotated tag, name, target, version and signer before extracting regular
Git blobs. Adapter level 1 requires both capabilities in `docs/auto/runtime.json`.
The installed bootstrap owns the signer allowlist. Rotate it through a reviewed
bootstrap release. Never accept a replacement key from a download.

Discovery and retrieval share a 15-second Git budget. On timeout or network
denial, report the fallback and use an eligible verified local build. An
integrity failure stops selection before writes. Preserve the cache for
inspection, restore trusted state and the exact pinned build, then retry.
Disable discovery for new work while investigating. Never clear a pin to
silently upgrade an active task.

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
