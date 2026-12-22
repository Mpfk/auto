#!/usr/bin/env bash
# Keep framework hosting separate from workflow profiles for new consumers.
# Run this from any directory. A skipped job still creates a workflow run.

set -u

# Resolve repo root relative to this script so the test runs from any cwd.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
WF="$ROOT/.github/workflows"

FAILED=0
pass() { echo "✅ $1"; }
fail() { echo "❌ $1"; FAILED=1; }

# The active agent owns issue and PR coordination and all post-merge cleanup.
# No hosted branch creation, broad label writes, or unconditional ref deletion.
source_workflows="$(find "$WF" -type f \( -name '*.yml' -o -name '*.yaml' \) -exec basename {} \; | LC_ALL=C sort)"
if [[ "$source_workflows" == $'copilot-setup-steps.yml\nlabels-sync.yml\npr-checks.yml\nreusable-pr-checks.yml' ]] &&
   ! grep -Eq '^  (issues|issue_comment|workflow_run|delete):[[:space:]]*$|deleteRef|createRef' "$WF"/*.yml &&
   grep -Eq '^  workflow_dispatch:' "$WF/labels-sync.yml" &&
   ! grep -Eq '^  (pull_request|push|schedule):' "$WF/labels-sync.yml"; then
  pass "only protected PR checks, Copilot setup and manual label setup remain"
else
  fail "framework still installs coordination triggers or unsafe branch mutations"
fi

# Hosted compatibility still requires the stable workflow and job names.
PRC="$WF/pr-checks.yml"
REUSABLE_PRC="$WF/reusable-pr-checks.yml"
# The real CI logic lives in a reusable workflow (on: workflow_call) so consumer
# repos can reference it as `uses: Mpfk/auto/.github/workflows/reusable-pr-checks.yml@v1`
# and receive updates for free via the default GITHUB_TOKEN. pr-checks.yml is a
# thin caller that keeps the "PR Checks" status name.
if [ ! -f "$REUSABLE_PRC" ]; then
  fail "reusable-pr-checks.yml missing (CI logic must live in a reusable workflow)"
else
  if grep -qE '^\s*workflow_call:' "$REUSABLE_PRC"; then
    pass "reusable-pr-checks.yml is reusable (on: workflow_call)"
  else
    fail "reusable-pr-checks.yml must declare 'on: workflow_call'"
  fi
  for job in test check-commits policy; do
    if grep -qE "^  ${job}:" "$REUSABLE_PRC"; then
      pass "reusable-pr-checks.yml defines job '${job}'"
    else
      fail "reusable-pr-checks.yml missing job '${job}'"
    fi
  done
fi
if [ ! -f "$PRC" ]; then
  fail "pr-checks.yml missing"
else
  if grep -qE 'uses:\s*\./\.github/workflows/reusable-pr-checks\.yml' "$PRC"; then
    pass "pr-checks.yml is a thin caller of reusable-pr-checks.yml"
  else
    fail "pr-checks.yml must call the reusable workflow (uses: ./.github/workflows/reusable-pr-checks.yml)"
  fi
  if grep -qE '^\s*name:\s*PR Checks' "$PRC"; then
    pass "pr-checks.yml keeps the 'PR Checks' status name"
  else
    fail "pr-checks.yml must keep the stable name PR Checks"
  fi
fi

# --- old workflow files removed ---
for old in test-suite.yml conventional-commits.yml workflow-policy.yml; do
  if [ -e "$WF/$old" ]; then
    fail "$old should be removed but still exists"
  else
    pass "$old removed"
  fi
done

# A path filter can leave a required status pending for docs-only PRs.
if grep -Eq 'paths(-ignore)?:' "$PRC"; then
  fail "protected source checks must run for every PR into main"
else
  pass "required checks also run for documentation changes"
fi

# --- setup-hooks bootstrap: worktree/clone hook activation (#127) ---
# Fresh worktrees inherit the shared .git/config, which previously held an
# absolute core.hooksPath pointing at the empty .git/hooks. A committed,
# idempotent bin/setup-hooks gives every worktree/clone a canonical activation
# command that sets the RELATIVE path (.githooks) so hooks resolve per-worktree.
SETUP_HOOKS="$ROOT/bin/setup-hooks"
if [ ! -f "$SETUP_HOOKS" ]; then
  fail "bin/setup-hooks missing (worktrees have no canonical hook activation)"
else
  pass "bin/setup-hooks exists"
  if [ -x "$SETUP_HOOKS" ]; then
    pass "bin/setup-hooks is executable"
  else
    fail "bin/setup-hooks must be executable"
  fi
  # Must set the RELATIVE path so it resolves correctly inside every worktree.
  if grep -qE 'core\.hooksPath[[:space:]]+\.githooks' "$SETUP_HOOKS"; then
    pass "bin/setup-hooks sets relative core.hooksPath .githooks"
  else
    fail "bin/setup-hooks must run: git config core.hooksPath .githooks"
  fi
fi

# --- CLAUDE.md documents worktree hook activation via bin/setup-hooks (#127) ---
CLAUDEMD="$ROOT/CLAUDE.md"
if [ ! -f "$CLAUDEMD" ]; then
  fail "CLAUDE.md missing"
elif grep -qF "bin/setup-hooks" "$CLAUDEMD"; then
  pass "CLAUDE.md references bin/setup-hooks for worktree/clone activation"
else
  fail "CLAUDE.md must document bin/setup-hooks for worktree/clone hook activation"
fi

# --- release-process.md documents the native @v1 tag-move release model (#141) ---
# Releasing moves the floating major tag (v1) so @v1 consumers of the reusable
# workflow receive the update for free — no sync engine, no cron, no token.
RELEASE_DOC="$ROOT/docs/auto/release-process.md"
if [ ! -f "$RELEASE_DOC" ]; then
  fail "docs/auto/release-process.md missing"
else
  if grep -qiE 'major tag|floating' "$RELEASE_DOC" && grep -qF '@v1' "$RELEASE_DOC"; then
    pass "release-process.md documents moving the major (@v1) tag so consumers receive updates"
  else
    fail "release-process.md must document moving the floating major tag (v1) so @v1 consumers receive the release"
  fi
fi

# --- every workflow file is valid YAML; run: block scalars are never broken
#         by an under-indented continuation line (#135). The auto-sync.yml PR-body
#         was a multi-line double-quoted string inside a `run: |` block whose
#         continuation lines sat at column 0, terminating the block scalar and
#         making GitHub reject the whole workflow (0s "workflow file issue" run,
#         workflow_dispatch 422, schedule never firing). Guard the defect class:
#         (a) structural — no column-0, non-blank, non-comment line may appear
#             between a `run: |`/`run: >` block opener and the next dedented YAML
#             key in any workflow file; and
#         (b) semantic — if a YAML loader is available, every workflow file must
#             parse (skipped cleanly when no loader is present).
for wf_file in "$WF"/*.yml "$ROOT/.github/auto-profiles/"*.yml; do
  [ -e "$wf_file" ] || continue
  wf_name="$(basename "$wf_file")"

  # (a) Structural scan: find column-0 shell text inside run: block scalars.
  bad_line="$(awk '
    # Detect the start of a block-scalar run: step, capturing its indent.
    /^[[:space:]]*run:[[:space:]]*[|>]/ {
      in_block = 1
      match($0, /^[[:space:]]*/)
      block_indent = RLENGTH
      next
    }
    in_block {
      # Blank lines stay inside the block scalar.
      if ($0 ~ /^[[:space:]]*$/) next
      # A line indented MORE than the run: key is block content — OK.
      match($0, /^[[:space:]]*/)
      this_indent = RLENGTH
      if (this_indent > block_indent) next
      # A dedented line ends the block. If it sits at column 0 and is not a
      # comment, it is the smoking gun: shell text that escaped the scalar.
      if (this_indent == 0 && $0 !~ /^#/) {
        print NR ": " $0
      }
      in_block = 0
    }
  ' "$wf_file")"
  if [ -n "$bad_line" ]; then
    fail "$wf_name has column-0 line(s) inside a run: block scalar (broken continuation): $bad_line"
  else
    pass "$wf_name: no under-indented continuation inside run: block scalars"
  fi

  # (b) Semantic scan: load the YAML if a loader is available.
  if command -v ruby >/dev/null 2>&1; then
    if ruby -ryaml -e "YAML.load_file(ARGV[0])" "$wf_file" >/dev/null 2>&1; then
      pass "$wf_name: parses as valid YAML"
    else
      fail "$wf_name: is not valid YAML (GitHub will reject the workflow)"
    fi
  fi
done

# --- Custom sync engine fully removed (#141) ---
# Distribution is now native-GitHub-only: "Use this template" for instantiation
# (snapshot) + reusable workflows referenced @v1 for CI updates. The bespoke
# token-based sync engine (bin/auto-sync, weekly auto-sync.yml cron,
# AUTO_SYNC_TOKEN PAT, .auto-framework-paths / .autosyncignore ownership
# contracts) must be gone entirely.
for gone in \
  "$ROOT/bin/auto-sync" \
  "$WF/auto-sync.yml" \
  "$ROOT/.auto-framework-paths" \
  "$ROOT/.autosyncignore" \
  "$ROOT/docs/auto/template-propagation.md"; do
  if [ -e "$gone" ]; then
    fail "sync-engine artefact should be removed but still exists: ${gone#$ROOT/}"
  else
    pass "removed: ${gone#$ROOT/}"
  fi
done

# --- No AUTO_SYNC_TOKEN reference survives anywhere (#141) ---
# No token setup is the whole point — a consumer must never wire up a PAT.
# Build the needle by concatenation so this assertion does not match itself.
# Scope to git-tracked files (git grep) so stray local git worktrees under
# .claude/worktrees/ and other untracked/ignored paths can't trip the check —
# the contract is about what the repo SHIPS, not local scratch checkouts.
NEEDLE="AUTO_SYNC""_TOKEN"
HITS="$(git -C "$ROOT" grep -Il "$NEEDLE" -- \
    ':(exclude)tests/workflow-config.sh' \
    ':(exclude)CHANGELOG.md' 2>/dev/null | tr '\n' ' ')"
# CHANGELOG.md is an append-only historical record; it documents the token's
# removal (and its prior existence) and is intentionally exempt.
if [ -n "$HITS" ]; then
  fail "$NEEDLE still referenced outside the changelog (no live token setup may remain): $HITS"
else
  pass "no $NEEDLE reference in tracked files"
fi

# --- Native Codex contracts and deterministic review preflight (#155) ---
echo ""
echo "--- Running native Codex support tests ---"
for codex_test in test-codex-support.sh test-review-preflight.sh test-codex-e2e.sh; do
  if bash "$ROOT/tests/$codex_test"; then
    pass "$codex_test passes"
  else
    fail "$codex_test failed (see output above)"
  fi
done

# --- bin/publish-template builds a correct consumer template snapshot (#143) ---
echo ""
echo "--- Running publish-template snapshot test ---"
if bash "$ROOT/tests/test-publish-template.sh"; then
  pass "publish-template builds a correct consumer-form snapshot"
else
  fail "publish-template snapshot test failed (see output above)"
fi

# The shared playbooks own validation and fallback decisions. Adapters can
# reference them directly or through the agent flow.
for adapter in .claude/commands/auto.md docs/auto/agent-flow.md \
               .github/copilot-instructions.md .github/agents/merge.agent.md; do
  if grep -Eq 'playbooks/(auto|core)\.md|docs/auto/agent-flow\.md' "$ROOT/$adapter"; then
    pass "$adapter routes to shared policy"
  elif [[ "$adapter" == docs/auto/agent-flow.md ]] && grep -qiE 'CI fallback|actions.*unavailable' "$ROOT/$adapter"; then
    pass "legacy agent flow still documents the Actions fallback"
  else
    fail "$adapter must point agents to the shared workflow"
  fi
done

if [ "$FAILED" -ne 0 ]; then
  echo ""
  echo "Workflow config assertions FAILED."
  exit 1
fi
echo ""
echo "All workflow config assertions passed."
exit 0
