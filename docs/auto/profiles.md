# Workflow profiles

Choose a profile when building a **new** project. An active agent owns issue
links, labels, branch creation, test-first commits, draft PRs, review, merge
verification and cleanup in all three. If the agent stops, resume it from the
GitHub records. A label change alone does not start a worker.

| Profile | Workflows installed | When GitHub Actions runs |
| --- | --- | --- |
| `agent` (default) | None | Zero Auto runs, including on issues, comments, pushes, PRs and cleanup |
| `on-demand` | `auto-validate.yml` | Explicit workflow dispatch for an eligible validation gap |
| `github-native` | `pr-checks.yml` and `copilot-setup-steps.yml` | PRs into `main`, edits to hosted setup, and hosted or manual setup invocations |

Validation policy decides **what** must run. A profile determines which
workflows GitHub can start. Changing the policy alone cannot turn off existing
event triggers, required checks, unrelated CI or hosted-agent requirements.

## Preview a snapshot

Run these commands from a trusted checkout of the
[Auto framework](https://github.com/Mpfk/auto). They export the committed tree
at `HEAD`. Pass `--ref` to preview another reviewed release. The publisher
requires a new or empty destination and never ships in the snapshot.

```sh
preview="$(mktemp -d)"
bin/publish-template --out "$preview/agent"
bin/publish-template --profile on-demand --out "$preview/dispatch"
bin/publish-template --profile github-native --out "$preview/native"
```

Every profile retains the README, shared playbooks, hooks and runtime. The
framework's tests, personal reviewer assignments and release tools stay out of
new projects. Configure your own reviewers. Every new snapshot selects
`tests/run.sh` in the base configuration. Add that file with your real tests in
the first project PR. Missing, empty and failing suites block delivery in
every profile. See the [first project PR guide](https://github.com/Mpfk/auto/blob/main/docs/auto/auto-template-repo.md#the-first-project-pr).

## On-demand validation

The dispatch-only profile sets `ACTIONS_DISPATCH=last-resort`. Install the
reviewed workflow, `.github/auto/dispatch.py` and `bin/auto-validate` together
on the default branch. The two other profiles disable dispatch. Keep the PR in
draft if the selected provider is unavailable and the required checks cannot
run elsewhere. Never start a run to work around a test failure.

1. Verify existing evidence and join any matching run. Use a capable local or
   cloud workspace first under automatic policy. Check that Actions, the
   workflow, permissions, image and runner can cover the outstanding work.
2. Record one dispatch intent. Dispatch `auto-validate.yml` on the default
   branch with `pr`, `head`, `base`, `policy`, `risk`, `request_id` and a JSON `checks`
   list of outstanding IDs. The request ID identifies the repository, PR,
   revision, base, policy, effective risk and workflow. The trusted verifier
   honors a higher risk floor. Recover a lost response by finding
   `Auto validation <request_id>`. If the match is ambiguous, wait and recheck.
   An unexpanded name can identify a possible startup failure but can never
   prove a pass. Preserve the intent and [inspect the original attempt](validation.md#start-actions-only-as-a-last-resort).
3. The trusted workflow checks an open same-repository PR against GitHub before
   and after execution. It requires both the dispatch commit and current target
   commit to equal the expected base. It rejects forks and other target branches.
   The isolated verifier runs against the exact PR head with its full history.
4. Verify the authenticated run, attempt and `validate` job and inspect
   `evidence.json` in `auto-validation-<request_id>-<attempt>`. A successful
   dispatch, matching run name or uploaded report alone cannot prove coverage.
   Verify all required checks, inputs, actual tested tree and outstanding
   failures. Refresh after any change to the head, target, policy or review.

The example uses a pinned Python 3.12 Debian image with Git and Bash, read-only
mounts and no network or GitHub credentials inside the test container. For
other toolchains, build and review an image with the needed dependencies and
pin its digest in the trusted dispatcher. Verify that it supports the selected
checks before enabling dispatch. The workflow runs on GitHub-hosted Linux and
has read access to contents and PR metadata. Review changes to the workflow,
dispatcher and verifier as changes to trusted policy.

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
