# Workflow profiles

Both profiles use the same issue, branch, test-first development, documentation,
independent review, merge and cleanup process. An active agent drives the work.
If it stops, another agent can resume from the GitHub records.

| Profile | Installed workflows | Execution |
| --- | --- | --- |
| Agent Native · `agent` (default) | None | Local or workspace checks. Zero Auto workflow runs. |
| GitHub Native · `github-native` | `pr-checks.yml` and `copilot-setup-steps.yml` | Adds hosted PR checks and Copilot setup to the shared process. |

## Choose where checks run

Use Agent Native for a checkout or Cloud workspace that can run your suite.
List the required platforms and tools in the [validation policy](validation.md).
Auto verifies current results before rerunning missing or unverifiable checks.
It can use an approved host adapter for another capable workspace. If coverage
is incomplete, keep the draft and record the missing capability. Agent validation
does not start workflows, poll runs or download artifacts.

Choose GitHub Native for automatic PR checks or hosted Copilot setup. GitHub
runs those workflows on their configured events. Both profiles preserve
project-owned CI, required checks, approvals and merge protections.
For an older dispatch-enabled project, follow the [upgrade guide](UPGRADING.md#retiring-on-demand-validation).

## Preview a snapshot

Run the publisher in a trusted [Auto checkout](https://github.com/Mpfk/auto).
It exports committed files at `HEAD` into a new or empty directory. Use
`--ref` to inspect another reviewed revision. The publisher stays out of the snapshot.

```sh
preview="$(mktemp -d)"
bin/publish-template --out "$preview/agent"
bin/publish-template --profile github-native --out "$preview/native"
```

Each profile includes the README, playbooks, hooks and runtime. Configure
your own reviewers. Provide a real `tests/run.sh` in the first project PR.
Missing, empty and failing suites block delivery. See the
[first project PR guide](https://github.com/Mpfk/auto/blob/main/docs/auto/auto-template-repo.md#the-first-project-pr).

## GitHub-native checks

The thin caller uses `Mpfk/auto/.github/workflows/reusable-pr-checks.yml@v1`.
It preserves the hosted test, policy and commit jobs, reported as
`checks / test`, `checks / policy` and `checks / check-commits` for the
standard caller job ID `checks`. Auto itself runs the same three jobs directly
in `reusable-pr-checks.yml` on PRs into `main`, including documentation-only
changes, so its contexts are `test`, `policy` and `check-commits`.
Approval, readiness, branch cleanup and external approvals remain governed
by the existing delegation and protection rules. Configure project-specific runtimes in the hosted setup
and confirm which actions require a human on the selected host.

## Existing repositories

This change leaves existing installations and live settings untouched. The
framework source itself retains its direct, reusable PR Checks workflow,
Copilot setup and manual label sync. It retires event-driven issue
handling, automatic branch creation, PR sync, CI-to-label propagation and
push-triggered label setup. The agent verifies closure and cleans up owned
branches after merge. No workflow deletes branches by name.

For an authorized migration, inventory triggers, source apps, merge queues,
required approvals, deployment checks and project-owned files. Compare the
same change with Actions off and on. Count all workflow runs, skipped and
cancelled jobs, retries and runner minutes separately. Prove equivalent checks
before retiring events, keep the previous snapshot for rollback and preserve
the project's README and history. Never change protections as a side effect of
choosing a profile. For hosted PR checks, an authorized owner must verify the
three effective required contexts and their GitHub Actions app identity against
reported checks on the current PR head, retain independent approval, and verify
normal protected eligibility with all checks passing and rejection when a
required check is missing or failing. Static workflow tests cannot establish
that live evidence. See [upgrading](UPGRADING.md).
