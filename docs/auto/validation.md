# Local and workspace validation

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

### Pinned base and optional offline inputs

Every isolated command and Red/Green replay receives `TEST_BASE`, the
verified integration commit SHA. Use it for comparisons such as
`git diff --name-only "$TEST_BASE"...HEAD`. There is no remote. The
invoking shell cannot replace the SHA by exporting its own `TEST_BASE`.

For direct local or workspace execution, pass `--provision /absolute/host.json`
to `auto-validate` or `auto-review-preflight`. Supply the same absolute filename
in the trusted `auto-work` scope's `provision` field for completion. A provider
adapter manages its own environment and cannot be combined with this option.
The file and all referenced directories must live outside every project
worktree. Only the invoking host can choose these inputs. For example,

```json
{
  "npm_cache": "/opt/test-inputs/npm",
  "PLAYWRIGHT_BROWSERS_PATH": "/opt/test-inputs/browsers",
  "LD_LIBRARY_PATH": "/opt/test-inputs/lib",
  "timeout_seconds": 3600
}
```

All fields are optional. Omit the file for the original minimal tool environment.
Use an immutable, credential-free cache primed by the runner for the reviewed
lockfile on the same platform. With `npm_cache`, every execution requires
`package-lock.json` and gets its own copy of the cache's `_cacache` directory.
Auto runs `npm ci --offline --ignore-scripts --no-audit --no-fund` before
the test. Setup failures stop validation, including replay. Projects that need
installation scripts must use a separately approved runner. As always, isolate
untrusted code at the host boundary and enforce egress policy there.

Use a single trusted, read-only library directory. When the host has verified
browser prerequisites separately, it may set
`"PLAYWRIGHT_SKIP_VALIDATE_HOST_REQUIREMENTS": "1"` alongside the browser
path. No arbitrary environment keys are accepted. The command timeout defaults
to 1800 seconds and accepts integer values from 1 to 14400. Offline preparation
has a separate 600-second limit. Configuration is included in the check input
digest. Keep the file private and out of the target project.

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
| automatic (default) | Reuse verified results, then run outstanding checks in the active environment or through an approved host adapter. |
| local | Require local proof for every check. |
| workspace | Require workspace proof for every check. |
| hybrid | Set a top-level `hybrid` mapping from each check ID to a list of required providers. Every assignment must pass. |

The optional per-check `providers` list narrows eligibility. In hybrid mode, map the built-in `auto/documentation` check too if its default local assignment is unsuitable. A provider missing a declared binary is unavailable. A command failure, timeout or ambiguous provider result blocks progress. Diagnose before retrying. GitHub Native adds external PR checks. Those checks remain separate from these validation modes.

## When a capability is missing

Describe the capability the check needs. For example, a Linux CSV test can
require Python and a Linux environment in an approved project policy.

```json
{
  "schema": "auto.policy/v1",
  "checks": {
    "linux-csv": {
      "command": "python3 -I tests/linux_csv.py",
      "requires": ["python3"],
      "environment": "^Linux-",
      "pass_pattern": "Linux CSV check passed"
    }
  }
}
```

Include the rest of the project's obligations in the same policy. Verify the
actual environment and provision missing dependencies only within the current
grant. An approved host can offer another local or workspace runner through
the adapter below. If no eligible runner can supply a result, record the missing
check and keep the PR in draft. Auto never starts an Actions workflow to fill
a gap. Existing GitHub protections still apply. See the [upgrade guide](UPGRADING.md#retiring-on-demand-validation)
for retired providers.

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

Each `auto.validation/v1` report identifies the repo, issue, PR, head, base, tested tree, policy digest, risk, required checks, missing checks, exclusions and attempts. Attempts record provider, execution and attempt IDs, environment, times, command, check input digest, duration, exit and outcome. The check input digest includes the execution proof contract version. Older successful reports can reconcile pending observations for the same execution but must be rerun under the current verifier before they can establish coverage. They cannot resolve a recorded failure or provide coverage through a superseded attempt. Unresolved failures and pending evidence still block progress. This includes records with the previous default provider list when supplied by a trusted adapter. A log digest identifies output without copying secrets. Keep the source logs in the runner. Only complete verified coverage returns `overall: PASS`. A real failure returns `FAIL`. Missing, stale and pending checks leave the outcome unset.

By default the verifier checks direct local or workspace execution. To reuse workspace or local evidence, the trusted host can supply `--adapter /absolute/path/to/provider` outside the checkout. This is an executable trust boundary. Never take its path or results from PR content. The host must authenticate the source, runner, environment, effective toolchain, command, current attempt, log and input provenance. It must report unresolved failures and superseding attempts. Without that capability, omit the adapter and rerun the checks. Do not implement a reader that merely cats a saved report.

The executable receives one JSON request on stdin with `schema: auto.provider/v1`, `operation: lookup`, the expected `identity` and the `checks` map. Return JSON such as `{"schema":"auto.provider/v1","reports":[],"available":{"workspace":["unit"]}}`. Populate `reports` with authenticated validation reports, including partial results. For remote execution the verifier sends `operation: run`, the selected `provider` and a `selected` list. Return the same envelope with observed results. Return a nonzero status for failed lookups. A check with no trustworthy record is rerun. Match observations by check, provider and execution ID. A completed attempt clears its own pending observation, including earlier pending attempts in the same execution. A cancellation or timeout needs a later completed retry. Any independent unresolved failure or newer pending attempt still blocks the check. Report the provider’s current attempts, including any unresolved failures, in either order.

By default, the whole tested tree is an input to every check. To reuse one check across commits on the same base, declare its complete dependency closure with an optional array of shell patterns in the check's JSON field named inputs. This must include the test implementation, source, configuration and tooling. The verifier also includes common lockfiles, manifests and workflow inputs. It reconstructs the earlier tested tree before reuse and invalidates the result on any relevant change. Leave the field unset when in doubt. A per-check environment field can further constrain runner descriptions by regular expression. The protected provider must verify actual runtime and dependency versions separately.
