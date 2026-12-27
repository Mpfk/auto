# Auto

Give a coding agent a change to make. Auto keeps the issue, branch, tests, review
and pull request together so another agent can pick up where the first stopped.
Any agent with Git, a test environment and GitHub access can follow this process.
**Auto Developer** brings the same workflow to ChatGPT and Codex.

## Tenets

**1. Keep agents independent of GitHub Actions.** Auto and Auto Developer run required checks locally or in an approved workspace. Only the GitHub Native profile installs hosted workflows. Every profile honors the repository's merge requirements.

**2. Stay within the request.** Start an authorized fix or feature directly. Respect a draft limit. Advice and planning stay read-only. Releases, deployments and settings need their own authority.

**3. Define success on an issue.** Search first. Keep the [issue description](docs/auto/playbooks/issue.md) current with the problem, sources, tradeoffs, decision and a check for each criterion. Scale research to the risk. Escalate only unresolved decisions that materially affect the result.

**4. Make each change traceable.** Use a linked issue, `issue/{number}` branch and draft PR per implementation. Record host-assigned branches. Use Conventional Commits and keep the default branch protected.

**5. Demonstrate the behavior first.** Commit a test that fails for the intended reason. Make it pass, then refactor. Preserve both results. Check format, links and policy for documentation changes.

**6. Document what ships.** Update the relevant user, API, setup or design docs. Connect each criterion to evidence in the PR.

**7. Honor the project's own tenets.** Turn them into tests or comparisons. For a lowest-cost goal, compare viable options at the same workload and review the assumptions.

**8. Maintain quality everywhere.** Choose coverage by risk. Require a different agent session or qualified human to review the latest commit. Keep external approvals and checks in force.

**9. Parallelize independent changes.** Assign each writer a separate issue, branch and workspace. Serialize overlapping work and merges to one target. Merge each ready change and recheck the rest.

**10. Verify completion and clean up.** Confirm the merged PR and closed issue. Remove only unchanged, task-owned branches and clean, idle worktrees. Check the combined result before closing a parent.

**11. Find, repair and verify defects.** Fix blockers before merge. Link one ticket for each distinct finding. Assign authorized repairs to a fresh worker and verify independently. Keep sensitive details private.

## The full workflow

```mermaid
flowchart TD
    A(["Request · any coding agent"]) --> B["Read scope and tenets<br/>Find or open an issue"]
    B --> C["Gate 1 · Research and plan<br/>Set criteria and tests"]
    C -->|One change| D["One issue<br/>One branch"]
    C -->|Larger request| E["Parent and child issues<br/>Isolated parallel branches"]
    D --> F["Red → Green → Refactor<br/>Update docs and draft PR"]
    E --> F
    F --> W["Reuse verified results<br/>Run missing checks locally or in a workspace"]
    W -->|Missing capability| P["Prepare a capable environment<br/>or keep the PR in draft"]
    P -->|Resume| W
    W -->|Failed| R
    W -->|Passed| G["Independent review<br/>Verify required repository checks"]
    F -. GitHub Native only .-> N["Hosted PR checks"]
    N --> G
    G -->|Blocker| R["Repair and retest"]
    R --> F
    G -->|Passed| H["Gate 2 · Latest commit<br/>Approvals and protections"]
    H -->|Allowed| M["Merge each ready PR<br/>Recheck remaining work"]
    M --> C1["Confirm merged PR<br/>Close its linked issue"]
    C1 --> C2["Clean up task branches<br/>and worktrees safely"]
    C2 --> V["Verify cleanup and<br/>the full outcome"]
    V -->|Passed| Z(["Close the request"])
    V -->|Defect| T["Linked repair issue<br/>Separate agent"]
    T -.-> B
    classDef gate stroke:#3479BA,stroke-width:2px
    classDef repair stroke:#B87B28,stroke-width:2px
    classDef finish stroke:#2D906F,stroke-width:2px
    class C,H gate
    class R,T repair
    class Z finish
```

A tracking parent owns the combined outcome. It needs no branch. A blocked
child stays open while unrelated PRs progress. A plan, review or explanation
ends with the requested work and creates no issues.

## Quick start

1. In a configured checkout, read the [shared rules](docs/auto/playbooks/core.md)
   and [process](docs/auto/playbooks/auto.md). Use Git, Python 3, Bash and
   authenticated [GitHub access](docs/auto/github-access.md). Run `bin/setup-hooks`
   after cloning and in each worktree.
2. In a [new template](docs/auto/profiles.md), add `tests/run.sh`
   with your real suite in the first PR. In an existing project, check `TEST_CMD`
   or verify detection. Define the checks and platforms your project needs.
   Configure requester identity, permitted work and merge delegation in trusted
   host policy. Keep personal grants outside Git.
3. Ask your agent to “Fix CSV export for quoted fields” or “Resume issue 42.”
   It should find the issue, record the plan and work through the gates.
   [Run the commands directly](docs/auto/agent-flow.md) in any coding tool.
4. For a project without Auto, use a trusted [portable runtime](docs/auto/coordination.md)
   outside the project. Auto Developer includes a copy. Framework installation
   and a running desktop session are unnecessary in a prepared cloud environment.

Auto [checks for updates](docs/auto/agent-flow.md#check-for-runtime-updates)
when a new issue task starts. With issue tracking authorized, Auto opens
one upgrade issue per version in the project where you started work. It
reuses existing issues, including closed ones. Major releases get migration
issues alongside updates to the current major. Installation remains manual.
Retries, child tasks and resumes share the original verified build. No
background jobs or edits to project files are needed.

## Validation and GitHub Actions

GitHub can report an unstable PR when optional CI fails or is pending.
Auto checks GitHub's required flag for each check run and commit status on
the current head. Only confirmed optional failures or pending results can
explain an accepted unstable state. Missing, stale, ambiguous or truncated
evidence blocks that exception. Required checks, reviews, branch rules and
the project's own test policy still apply. An optional failure that reveals
a real defect still needs assessment during review.

Agent Native runs without GitHub Actions. Auto reuses verified results and
runs only missing checks locally or in an approved workspace. If a tool is
missing, prepare a capable environment within the project's permissions.
Keep the PR in draft until every required check passes. A check pinned to a
GitHub App still requires that App. See [validation](docs/auto/validation.md) and
[workflow profiles](docs/auto/profiles.md).

| New project profile | What starts on GitHub |
| --- | --- |
| Agent Native · `agent` (default) | No Auto workflows |
| GitHub Native · `github-native` | Hosted PR checks and Copilot setup |

The [framework](https://github.com/Mpfk/auto) builds snapshots for the
[template](https://github.com/Mpfk/auto-template). Check the published snapshot
before use. Existing projects and their required workflows stay on their current
configuration until [upgraded](docs/auto/UPGRADING.md). Only native callers that
reference `@v1` follow updates to that tag.

## Agent entry points

- [Codex](docs/auto/codex-setup.md) reads `AGENTS.md` and repository skills.
  `$auto`, `$issue`, `$research`, `$develop`, `$document`, `$review` and `$merge`
  are optional shortcuts.
- Claude Code reads `CLAUDE.md` and offers the same phase names as slash commands.
- [Copilot](docs/auto/copilot-cloud-setup.md) reads `.github/copilot-instructions.md`
  and exposes the phase agents in `.github/agents/`.
- Other tools start with this README and the shared playbooks. See
  [coordination](docs/auto/coordination.md), [issue lifecycle](docs/auto/lifecycle.md)
  and the [review contract](docs/auto/playbooks/review.md).

For framework contributions, run the full configured suite and validate every
repository skill. [Release instructions](https://github.com/Mpfk/auto/blob/main/docs/auto/release-process.md)
are maintained in the framework repository.
