#!/usr/bin/env bash
# tests/test-publish-template.sh
# Exercises bin/publish-template: build the consumer-form template snapshot into
# temporary directories and assert the workflow allowlist for each profile.
# Exit 0 on all-pass, non-zero on any failure.

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PUBLISH="$ROOT/bin/publish-template"

# A pre-push hook exports Git variables for the calling worktree. Never let
# those point a fixture's init or command detection back at the source repo.
git_vars="$(git -C "$ROOT" rev-parse --local-env-vars)" || exit 1
while IFS= read -r key; do unset "$key"; done <<< "$git_vars"

PASS=0
FAIL=0
pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }

echo "--- Test: bin/publish-template builds a consumer-form snapshot ---"

if [[ ! -x "$PUBLISH" ]]; then
  echo "  FAIL: bin/publish-template missing or not executable"
  echo ""
  echo "Results: $PASS passed, $((FAIL + 1)) failed"
  exit 1
fi

OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT

build() {
  "$PUBLISH" --ref "${TEMPLATE_REF:-HEAD}" "$@"
}

if ! build --out "$OUT/snap" >/dev/null 2>"$OUT/err"; then
  echo "  FAIL: 'publish-template --out' exited non-zero:"
  sed 's/^/    /' "$OUT/err"
  echo ""
  echo "Results: $PASS passed, $((FAIL + 1)) failed"
  exit 1
fi
SNAP="$OUT/snap"

# 1. Check which workflows can actually be triggered, including future additions
# to the framework. A skipped or cancelled job would still create a run.
workflows() {
  find "$1/.github/workflows" -type f \( -name '*.yml' -o -name '*.yaml' \) -exec basename {} \; | LC_ALL=C sort
}
if [[ -z "$(workflows "$SNAP")" ]]; then
  pass "default template installs no workflows"
else
  fail "default template installs event workflows"
fi
if build --profile invalid --out "$OUT/invalid" >"$OUT/err" 2>&1 || [[ -e "$OUT/invalid" ]]; then
  fail "unknown profiles must fail before building"
else
  pass "unknown profiles are rejected before building"
fi

for profile in agent on-demand github-native; do
  dest="$OUT/$profile"
  if ! build --profile "$profile" --out "$dest" >/dev/null 2>"$OUT/err"; then
    fail "$profile build failed: $(cat "$OUT/err")"
    continue
  fi
  expected=""
  dispatch=disabled
  case "$profile" in
    on-demand)
      expected="auto-validate.yml"
      dispatch=last-resort
      if python3 -B "$ROOT/tests/test-dispatch.py" "$dest"; then
        pass "dispatch validates the PR and isolates the trusted runner"
      else
        fail "dispatch verification failed"
      fi
      ;;
    github-native)
      expected=$'copilot-setup-steps.yml\npr-checks.yml'
      if grep -qF 'uses: Mpfk/auto/.github/workflows/reusable-pr-checks.yml@v1' "$dest/.github/workflows/pr-checks.yml" &&
         ! grep -Eq 'workflow_run|pull_request_target|issue_comment|issues: write|contents: write' "$dest/.github/workflows/"*.yml; then
        pass "GitHub-native PR checks use the read-only upstream @v1 caller"
      else
        fail "GitHub-native checks must use the upstream @v1 caller without hosted mutations"
      fi
      ;;
  esac
  if [[ "$(workflows "$dest")" == "$expected" ]]; then
    pass "$profile has exactly its allowed workflows"
  else
    fail "$profile workflow inventory: $(workflows "$dest")"
  fi
  if grep -qxF 'TEST_CMD="test -s tests/run.sh && bash -eo pipefail tests/run.sh"' "$dest/workflow.conf" &&
     grep -qxF "ACTIONS_DISPATCH=$dispatch" "$dest/workflow.conf" &&
     ! grep -qE 'tests/(all|workflow-config\.sh)' "$dest/workflow.conf"; then
    pass "$profile has consumer defaults"
  else
    fail "$profile references missing tests or has the wrong dispatch policy"
  fi
  if [[ -e "$dest/.github/CODEOWNERS" || -e "$dest/.github/auto-profiles" ]]; then
    fail "$profile exported framework-only assets or reviewer assignments"
  fi
  if ! cmp -s "$SNAP/README.md" "$dest/README.md" ||
     ! diff -r "$SNAP/bin" "$dest/bin" >/dev/null ||
     ! diff -r "$SNAP/docs/auto/playbooks" "$dest/docs/auto/playbooks" >/dev/null; then
    fail "$profile must ship the shared README, playbooks and runtime"
  fi
done

# Run the same repository-aware detection used in a user's fresh checkout.
git init -q -b main "$SNAP" || exit 1
if (cd "$SNAP" && [[ "$(git rev-parse --show-toplevel 2>/dev/null)" == "$(pwd -P)" ]]); then
  pass "detection uses the exported repository"
else
  fail "test detection has no isolated consumer checkout"
fi

# A blank project cannot pass until the consumer supplies its own suite.
if (cd "$SNAP" && unset TEST_CMD && REPO_ROOT="$PWD" &&
    source workflow.conf && source .githooks/lib/detect.sh &&
    detect_test_cmd && [[ "$TEST_CMD" == *tests/run.sh* ]] && ! bash -c "$TEST_CMD"); then
  pass "empty project fails until its test suite exists"
else
  fail "empty project omitted the required suite or passed without one"
fi
if (cd "$SNAP" && printf 'echo ran > tested\n' > tests/example.sh &&
    sed 's|^TEST_CMD=.*|TEST_CMD="bash tests/example.sh"|' workflow.conf > configured &&
    mv configured workflow.conf && REPO_ROOT="$PWD" &&
    source workflow.conf && source .githooks/lib/detect.sh &&
    detect_test_cmd && bash -c "$TEST_CMD" && grep -qx ran tested); then
  pass "consumer test command runs in an exported project"
else
  fail "consumer test command was not executed"
fi

# 2. The reusable workflow is referenced upstream, never hosted in the template.
if [[ -e "$SNAP/.github/workflows/reusable-pr-checks.yml" ]]; then
  fail "template must NOT host reusable-pr-checks.yml (it is referenced @v1)"
else
  pass "reusable-pr-checks.yml is not hosted in the template"
fi

# 3. No sync-engine artefact may appear.
for gone in \
  "bin/auto-sync" \
  ".auto-framework-paths" \
  ".autosyncignore" \
  ".github/workflows/auto-sync.yml" \
  "docs/auto/template-propagation.md"; do
  if [[ -e "$SNAP/$gone" ]]; then
    fail "sync-engine artefact leaked into snapshot: $gone"
  else
    pass "absent from snapshot: $gone"
  fi
done

# 4. Maintainer-only tooling is excluded.
if [[ -e "$SNAP/bin/publish-template" ]]; then
  fail "bin/publish-template (maintainer tooling) must not ship in the template"
else
  pass "bin/publish-template excluded from snapshot"
fi

# 5. Consumer scaffolding placeholders exist; framework dev tests do not.
for keep in "bin/setup-hooks" "bin/auto-review-preflight" "src/.gitkeep" "tests/.gitkeep" \
            "workflow.conf" "CLAUDE.md" "AGENTS.md" \
            ".agents/skills/auto/SKILL.md" ".agents/skills/review/SKILL.md" \
            "docs/auto/profiles.md" "docs/auto/playbooks/core.md" "docs/auto/playbooks/review.md" \
            ".github/codex/prompts/review.md" ".github/codex/schemas/review-result.json"; do
  if [[ -e "$SNAP/$keep" ]]; then
    pass "present in snapshot: $keep"
  else
    fail "expected file missing from snapshot: $keep"
  fi
done
for devonly in "tests/workflow-config.sh" "tests/test-codeowners.sh" "tests/test-publish-template.sh" \
               "tests/test-codex-support.sh" "tests/test-review-preflight.sh" "tests/test-codex-e2e.sh" \
               "docs/auto/release-process.md" "docs/auto/pilot-results.md"; do
  if [[ -e "$SNAP/$devonly" ]]; then
    fail "dev-only file leaked into snapshot: $devonly"
  else
    pass "dev-only file excluded: $devonly"
  fi
done

# 6. No live sync-engine / token strings anywhere (CHANGELOG history exempt).
NEEDLES='auto-sync|AUTO_SYNC''_TOKEN|auto-framework-paths|autosyncignore'
if grep -rIlE "$NEEDLES" "$SNAP" --exclude="CHANGELOG.md" 2>/dev/null | grep -q .; then
  fail "live sync-engine/token strings present: $(grep -rIlE "$NEEDLES" "$SNAP" --exclude=CHANGELOG.md | sed "s#$SNAP/##" | tr '\n' ' ')"
else
  pass "no live sync-engine/token strings in snapshot (CHANGELOG exempt)"
fi

# 7. Codex Action is documented and asset-backed, but never enabled by default.
if find "$SNAP/.github/workflows" -maxdepth 1 -type f -iname '*codex*' | grep -q .; then
  fail "active Codex workflow leaked into the consumer snapshot"
else
  pass "no active Codex workflow or credential requirement in snapshot"
fi

echo ""
echo "Results: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]] && exit 0 || exit 1
