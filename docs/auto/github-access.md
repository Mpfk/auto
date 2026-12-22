# GitHub access by capability

Auto runs locally and in hosted Claude Code, GitHub Copilot, and OpenAI Codex
environments. GitHub access is selected by capability rather than by hard-coded
provider assumptions.

## Selection protocol

1. Discover the repository from `git remote get-url origin`.
2. Determine which operations the active phase needs: issue/PR reads or writes,
   comments and labels, review threads, checks, branches/refs, or merge state.
3. Prefer authenticated `gh` in local sessions:

   ```bash
   command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1
   ```

4. For any missing capability, use the GitHub tools provided by the host.
5. Stop only when neither route can perform a required operation. Report the
   exact missing capability and how to authenticate `gh` or connect/install the
   host integration for the target repository.

Do not treat a missing `gh` binary as a blocker when host tools can complete the
operation. Do not assume that a connected integration can write: verify its
installation and repository permissions when a mutation returns 403.

## Capability mapping

| Capability | Preferred local route | Host-tool intent |
|---|---|---|
| Read/search issues | `gh issue view/list` | fetch/search issue |
| Create/update issue | `gh issue create/edit` | create/update issue |
| Comments and labels | `gh issue comment/edit` | add comment/update labels |
| Read/open/update PR | `gh pr view/list/create/ready` | fetch/list/create/update PR |
| Review threads/findings | `gh api` review endpoints | list/reply/resolve review threads |
| Checks and workflow runs | `gh pr checks`, `gh run` | commit/PR checks and workflow jobs |
| Branch/ref operations | `git`, `gh api` | create/update/list branch or ref |
| Merge and verify | `gh pr merge/view` | merge PR, then re-read PR and issue |

Tool names differ across hosts; match the operation and verify the response.
When an update API replaces full label sets, read existing labels first and
write the complete intended set.

## Sub-issues

When native sub-issue APIs are available, use them. Otherwise use the portable
representation: a child checklist in the parent body and `Parent: #N` in each
child. `$auto` accepts either form when fanning out independent work.

## Review evidence

All providers write the same issue comment defined by
`playbooks/review.md`: verdict, provider, reviewed head SHA, preflight result,
and finding links. Before Gate 2, re-read the PR head and reject a record for any
other SHA.

Codex-native review is requested with `@codex review`. If it is unavailable,
errors, or does not complete within five minutes, use the local `$review`
fallback in a fresh independent session and record provider `codex-local`.
Use the supported GitHub bot adapter or another authenticated source per
[the review playbook](playbooks/review.md). An editable verdict is insufficient.

## Managed cloud branches

Some hosted sessions enforce a provider-assigned push branch. That is the only
exception to `issue/{number}`. Keep the issue-first rule, use a draft PR, and put
`Closes #N` in the PR body. Native git credentials may work even when `gh` does
not.

## Hooks

Hooks that call GitHub must no-op with a warning when their required transport
is unavailable. Local policy checks and tests still run.

## On-demand validation

For the optional fallback, use a repository-scoped GitHub App installation
token or an equivalent short-lived host connection in the trusted
coordinator. Keep credentials outside the PR checkout and test processes.
Use a network policy that permits the GitHub API and the artifact download.
A Git-only checkout cannot dispatch workflows. Access for pushing commits
and merging PRs is a separate capability.

| Operation | Repository permissions |
| --- | --- |
| Read the live base, PR, workflow, runs, jobs and artifacts | Contents read, Pull requests read, Actions read |
| Record the intent on a PR | [Pull requests write or Issues write](https://docs.github.com/en/rest/issues/comments#create-an-issue-comment) |
| Start an eligible missing check | [Actions write](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event) |

Metadata read is implicit for GitHub App installations. The workflow's own
token stays read-only. A repository push flag cannot prove dispatch rights.
Auto never queries the [administrative settings endpoint](https://docs.github.com/en/rest/actions/permissions#get-github-actions-permissions-for-a-repository)
to authorize a run. The workflow state and actual API decisions govern.

Before using the fallback, set `REPO` to `owner/name` and `PR` to the open
PR number. Run these read-only checks with the same host connection that
will run preflight. They use basic `gh api` calls compatible with CLI 2.46.
Auto reads each page explicitly without requiring `--slurp`.

```sh
set -e
api="repos/$REPO"
workflow="$api/actions/workflows/auto-validate.yml"
gh api "$api/pulls/$PR" --jq '[.state,.head.repo.full_name,.head.sha,.base.ref,.base.sha]'
gh api "$api/branches/$(gh api "$api" --jq .default_branch)" --jq .commit.sha
gh api "$api/issues/$PR/comments?per_page=1" --jq length
test "$(gh api "$workflow" --jq .state)" = active
gh api "$workflow/runs?event=workflow_dispatch&per_page=1" --jq .total_count
gh api "$api/actions/artifacts?per_page=1" --jq .total_count
```

Confirm the same repository and live default branch, then run
`auto-validate --plan` with the pinned revisions. Reads cannot verify write
access. Prove it only during an authorized [last-resort validation](validation.md#start-actions-only-as-a-last-resort).
HTTP 401 means authentication failed. Check the connection, restrictions
and rate limits on 403. A 404 can mean missing or hidden resources. A
disabled workflow, denied request or inaccessible artifact supplies no
coverage. Pinning a check to Actions keeps that check outstanding when
the provider is unavailable. Keep normal workspace validation independent.
