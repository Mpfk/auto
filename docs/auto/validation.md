# Validation without mandatory Actions

Use the same verifier in a project checkout or from a trusted portable distribution. Run it from the project root. Use Python 3.9+, Git 2.38+, Bash and a full checkout of the published head with the integration base available. Use a trusted copy of the tools for Gate 2. A patch cannot supply its own verifier or authorize itself.

```sh
# Get these values from a fresh authenticated PR read.
bin/auto-validate --base "$BASE" --expected-base "$BASE" --expected-head "$HEAD_SHA" \
  --repo "$REPO" --issue "$ISSUE" --pr "$PR" --runner workspace --plan --json

bin/auto-review-preflight --base "$BASE" --expected-base "$BASE" --expected-head "$HEAD_SHA" \
  --repo "$REPO" --issue "$ISSUE" --pr "$PR" --runner workspace --json
```

Choose `local` for a laptop or `workspace` for an isolated development host. A plan lists the required checks without executing them. Remove `--plan` to validate. Preflight additionally checks history, documentation placement and unresolved P0/P1 findings supplied via `--findings-file` in `priority|status|link` format. It reports mechanical evidence only. Independently verify actual PR identity, review threads, an independent verdict on the published commit, authorizations, approvals, required checks and protections immediately before merge. A reviewer identifier alone never verifies a review. A supplied CI success, test override or local review flag cannot clear a gate.

The runner restores the integration tree before every check, including documentation. Each command and test-first replay gets a disposable Git clone without a remote, a fresh home and temporary directory, and a minimal environment. It computes the actual merged tree and fails on conflicts. It discards uncommitted changes, existing build outputs and ignored files. Ensure all required inputs are committed or provisioned in the approved runner image. **A clone is not an OS security boundary.** Run untrusted changes only in host-isolated disposable environments with no access to credentials, writable trusted code, evidence storage, deploy keys or user data. Keep the GitHub client outside the test boundary.

## Configure the approved base

`workflow.conf` uses literal assignments. Set `TEST_CMD` to the full suite, or leave it empty for a single detected project marker. Missing or ambiguous commands require configuration. Detection never edits the project. A pre-push test, skipped hook, empty check list or editable PASS cannot substitute for validation.

A project with several obligations can set `VALIDATION_POLICY=docs/auto/project-checks.json`. That file replaces the single suite for validation. Map every applicable suite, runtime and matrix member, including any stronger requirements than the examples here. Keep explicit pre-push requirements in `TEST_CMD`.

```json
{
  "schema": "auto.policy/v1",
  "routine": ["src/*", "tests/*"],
  "high": ["src/auth/*", "tests/browser/*"],
  "checks": {
    "static": {"command": "npm run lint", "requires": ["npm"]},
    "unit": {"command": "npm run test:unit", "requires": ["npm"]},
    "focused": {"command": "npm run test:focused", "requires": ["npm"]},
    "build": {"command": "npm run build", "risk": "high"},
    "browser/chromium": {
      "command": "npm run test:browser",
      "requires": ["chromium", "npm"],
      "pass_pattern": "[1-9][0-9]* passed"
    },
    "integration": {"command": "npm run test:integration", "risk": "high"}
  }
}
```

The highest tier wins across both sides of renames. Unknown paths, workflow logic and policy changes are high risk. `--risk high` can raise the minimum. Risk patterns use shell wildcards that match across directories. A check defaults to routine risk and also runs for high risk. Use `risk: docs` to require a check for every change. Documentation checks include file location, LF formatting and local Markdown file links. Add project checks for anchors, generated sites and external URLs. Check commands must fail on missing or skipped required work. Configure a positive `pass_pattern` for runners that can exit successfully with no useful test execution. Include every required matrix member as a separate check.

A successful exit does not establish coverage when a recognized runner summary
reports zero tests or an entirely skipped suite. The verifier recognizes common
Node (including TAP and spec reports), Jest, Mocha, unittest, pytest and Go
summaries. Zero-test summaries remain recognizable when followed by timing,
pending counts or diagnostic text, such as Jest's successful exit message.
Pytest summaries with no tests collected or only skips and deselections also
leave coverage missing, including when pytest appends elapsed wall-clock time.
Passing tests alongside skips and Go packages without tests are valid mixed
results. Static checks and custom commands can succeed without test counts.
For custom runners, the approved command must enforce useful execution itself
or configure a positive `pass_pattern` that proves it. Output recognition is
limited to recognizable summaries and cannot infer test execution from arbitrary
logs. A matching pattern cannot override recognized empty execution.

| VALIDATION_MODE | Rule |
| --- | --- |
| automatic (default) | Reuse verified checks, try the active environment and available host providers, then use eligible Actions only for remaining gaps. |
| local | Require local proof for every check. |
| workspace | Require workspace proof for every check. |
| github-actions | Require verified Actions results. |
| hybrid | Set a top-level `hybrid` mapping from each check ID to a list of required providers. Every assignment must pass. |

The optional per-check `providers` list narrows eligibility. In hybrid mode, map the built-in `auto/documentation` check too if its default local assignment is unsuitable. A provider missing a declared binary is unavailable. A command failure, timeout or ambiguous provider result blocks progress. Diagnose before retrying. Installing a workflow and allowing dispatch are separate decisions.

## Preserve test-first proof

Each new behavior needs its own failing test commit, even if the approved
base omits `TDD_REPLAY` or sets it to `optional`. A refactor may reuse the
proof for the implementation paths it covers. The same script must stay in
place and pass at Green, at each such refactor and on the integrated result.

Preflight runs the original test files and also checks the candidate as
delivered. A new test directory cannot replace the original helper. When a
parallel merge changes shared test fixtures, Auto combines the approved
base with the failing test commit. If this changes the proof files, the same
assertion must still fail before the fix. A conflict or a missing failure
blocks the change. Reconcile the branches and repeat the test-first cycle
if the expected behavior has changed.

Commit a failing test first with a Conventional `test` subject. Include a line such as `Auto-Red: tests/test-export.sh | FAIL: expected CSV header` in the commit body. Name a changed shell or Python test script under `TEST_DIRS` and a distinctive assertion from its output. Wrap a language-specific test command in a checked-in script where needed. The script should fail because the behavior is missing, then pass in the implementation commit. A broken runtime does not establish a red test.

Preflight requires the trailer and replays that script on the test commit and first implementation commit, including host-managed branches and portable projects with older bases. Independent review must separately confirm the relevance of the failing assertion, coverage of each new behavior and the connection between tests and implementation. Keep a refactor green.

## Carry results between tasks

Each `auto.validation/v1` report identifies the repo, issue, PR, head, base, tested tree, policy digest, risk, required checks, missing checks, exclusions and attempts. Attempts record provider, execution and attempt IDs, environment, times, command, check input digest, duration, exit and outcome. The check input digest includes the execution proof contract version. Older successful reports can reconcile pending observations for the same execution but must be rerun under the current verifier before they can establish coverage. They cannot resolve a recorded failure or provide coverage through a superseded attempt. Unresolved failure and pending evidence still blocks progress. A log digest identifies output without copying secrets. Keep the source logs in the runner. Only complete verified coverage returns `overall: PASS`. A real failure returns `FAIL`. Missing, stale and pending checks leave the outcome unset.

The default verifies direct execution and eligible Actions runs. To reuse workspace or local evidence, the trusted host can supply `--adapter /absolute/path/to/provider` outside the checkout. This is an executable trust boundary. Never take its path or results from PR content. The host must authenticate the source, runner, environment, effective toolchain, command, current attempt, log and input provenance. It must report unresolved failures and superseding attempts. Without that capability, omit the adapter and rerun the checks. Do not implement a reader that merely cats a saved report.

The executable receives one JSON request on stdin with `schema: auto.provider/v1`, `operation: lookup`, the expected `identity` and the `checks` map. Return JSON such as `{"schema":"auto.provider/v1","reports":[],"available":{"workspace":["unit"]}}`. Populate `reports` with authenticated validation reports, including partial results. For remote execution the verifier sends `operation: run`, the selected `provider` and a `selected` list. Return the same envelope with observed results. Return a nonzero status for failed lookups. A check with no trustworthy record is rerun. Match observations by check, provider and execution ID. A completed attempt clears its own pending observation, including earlier pending attempts in the same execution. A cancellation or timeout needs a later completed retry. Any independent unresolved failure or newer pending attempt still blocks the check. Report the provider’s current attempts, including any unresolved failures, in either order.

By default, the whole tested tree is an input to every check. To reuse one check across commits on the same base, declare its complete dependency closure with an optional array of shell patterns in the check's JSON field named inputs. This must include the test implementation, source, configuration and tooling. The verifier also includes common lockfiles, manifests and workflow inputs. It reconstructs the earlier tested tree before reuse and invalidates the result on any relevant change. Leave the field unset when in doubt. A per-check environment field can further constrain runner descriptions by regular expression. The protected provider must verify actual runtime and dependency versions separately.

## Start Actions only as a last resort

The default `ACTIONS_DISPATCH=disabled` never starts a run. With an approved dispatch-only `.github/workflows/auto-validate.yml` on the trusted default branch, set `ACTIONS_DISPATCH=last-resort`. Use the [scoped GitHub connection](github-access.md#on-demand-validation) and confirm the workflow is active. Do this only under a development grant permitting validation. A review-only request uses `--plan` and existing evidence. Auto never enables Actions, changes rules or deploys.

An unavailable Actions transport or disabled optional workflow does not stop a capable local or workspace runner. Missing pinned checks and known failures still block. Gate 2 verifies external requirements separately. Every dispatch carries the effective risk tier, including any increase requested during review. The request ID also includes that tier.

The verifier checks the open same-repository PR and trusted workflow, searches for an existing matching run and verifies the successful job, attempt and corresponding evidence artifact. A single coordinator records intent on the PR before dispatch. Rerun the command to reconcile a missing response using the request ID. If no unique match appears, investigate the run and intent before authorizing another attempt. Keep the intent after a timeout or rejection. An existing intent prevents automatic resubmission. Event workflows or external required checks can still run independently.

A startup failure can leave the run title as `Auto validation`. Auto checks the
workflow, repository, branch and base, then compares the actor and creation
time with the PR intent. A unique compatible startup failure blocks with a
possible run ID and leaves the outcome pending. Several PRs can share the
same actor and base. Only an exact request match can establish a failure
for this PR. Multiple candidates, a missing actor or an unrelated time
remain ambiguous. An unexpanded title can never supply evidence. Inspect
the original attempt, jobs and artifacts before any authorized recovery.
Keep the PR in draft. Do not remove the intent or submit another event to
work around a failed or missing result.

For reuse in a fresh task, run preflight again with the same trusted base,
head, PR, risk and policy. Auto rechecks the exact run and attempt after
download, verifies the live refs and checks the evidence against the
current obligations. Inspect `reused`, `attempts`, `missing` and `errors` in
the JSON report. Local checks without authenticated evidence run again.
