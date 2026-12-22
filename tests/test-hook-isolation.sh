#!/usr/bin/env bash
# Simulate a push and a direct fixture invocation using only a disposable clone.
set -euo pipefail
unset $(git rev-parse --local-env-vars)
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
TMP="$(mktemp -d)"
TMP="$(cd "$TMP" && pwd -P)"
trap 'rm -rf "$TMP"' EXIT
git init -qb main "$TMP/seed"
git -C "$TMP/seed" -c user.name=Seed -c user.email=seed@example.invalid commit --allow-empty -qm 'chore: seed'
git clone --quiet --no-hardlinks "$TMP/seed" "$TMP/clone"
cd "$TMP/clone"
git config user.name Sentinel
git config user.email sentinel@example.invalid
mkdir nested
printf '%s\n' 'TEST_CMD="bash probe.sh"' > workflow.conf
cat > probe.sh <<'PROBE'
#!/usr/bin/env bash
set -euo pipefail
[[ -z "${GIT_DIR-}${GIT_INDEX_FILE-}${GIT_WORK_TREE-}${GIT_COMMON_DIR-}" ]]
[[ "$(pwd -P)" == "$(git rev-parse --show-toplevel)" ]]
[[ -d child/.git ]] || git init -qb main child
git -C child config user.name Child
[[ "$(git -C child rev-parse --show-toplevel)" == "$(pwd -P)/child" ]]
PROBE
hook="$ROOT/.githooks/pre-push.d/020-test-suite-gate.sh"
if ! GIT_DIR="$TMP/clone/.git" GIT_WORK_TREE="$TMP/clone" GIT_COMMON_DIR="$TMP/clone/.git" \
    GIT_INDEX_FILE="$TMP/clone/.git/index" "$hook"; then
  echo "FAIL: pre-push tests inherited repository-local Git state"
  exit 1
fi
(cd nested && GIT_DIR="$TMP/clone/.git" "$hook")
GIT_DIR="$TMP/clone/.git" bash "$ROOT/tests/test-review-preflight.sh" > "$TMP/fixture.log"
[[ "$(git rev-parse --is-bare-repository)" == false ]]
[[ "$(git config user.name)" == Sentinel ]]
[[ "$(git config user.email)" == sentinel@example.invalid ]]
echo "PASS: inherited Git state cannot redirect the hooks or fixture writes"
