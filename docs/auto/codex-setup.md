# OpenAI Codex setup

Auto works natively with Codex desktop, CLI, IDE, and cloud through repository
instructions and skills. It does not require `.codex/config.toml`, a Codex
plugin, an OpenAI API key, or an enabled GitHub Action.

Codex automatically reads root `AGENTS.md` and discovers the seven workflows
under `.agents/skills/`:

- `$auto` — autonomous issue-to-merge progression
- `$issue` — issue intake, research, planning, and Gate 1
- `$develop` — one Red-Green-Refactor implementation cycle
- `$document` — documentation for completed work
- `$research` — one evidence-gathering strategy
- `$review` — deterministic preflight plus semantic review
- `$merge` — Gate 2, merge, and verification

The skills load provider-neutral contracts from `docs/auto/playbooks/`, so
Codex, Claude Code, and Copilot follow the same state transitions and gates.

## Local setup

1. Run `bin/setup-hooks` after cloning and in every worktree.
2. Check `workflow.conf`, especially `TEST_CMD`, `SRC_DIRS`, and `TEST_DIRS`.
3. Authenticate the GitHub CLI with `gh auth login`, or connect a host-provided
   GitHub integration with issue, PR, review, checks, and branch access.
4. Give an ordinary implementation request. See the [shared process](playbooks/auto.md).
   Shortcuts select phases. Put delegated implementation and merge policy in
   the authorized host environment and match it to the requesting principal.
   Configure the environment to invoke Auto Developer when available or read
   `AGENTS.md` directly. Leave planning and advice read-only.

## Cloud readiness

A local plugin installation cannot establish availability in another host.
Verify the active workspace can load the intended Auto Developer version and
the bundled runtime in a fresh task. For native work use a trusted checkout
of the shared tools. Test Git fetch, signing, push, GitHub operations, runtime
dependencies, browsers, independent review and worker isolation separately.
Use short-lived credentials outside test processes. Preserve the host-assigned
branch and task limits. If a capability is unavailable, keep that step pending.

Before rollout, run a plain request from a fresh Cloud task in both a native
and a portable fixture, without desktop connectivity and with Actions disabled.
Include a high-risk change and two isolated workers. Interrupt after merge,
resume from another task, retain verified checks, rerun an unverifiable one
and prove issue and branch cleanup. Repeat with Actions available and require
zero Auto workflow runs in Agent Native. Test an unavailable tool and verify
the draft remains blocked until the capability is restored. Check GitHub
Native separately. Record actual evidence and host versions.
An offline fixture alone cannot certify Cloud readiness.

## Native GitHub review

For Codex-driven PRs, `$review` requests `@codex review`. Auto waits at most five
minutes and requires a completed review for the current head with no unresolved
P0/P1 findings. If native review is unavailable, errors, or times out, `$review`
uses an independent session in the active environment and records provider `codex-local`.

Every review also runs `bin/auto-review-preflight`, which preserves the broader
Gate 2 checks: current head, required checks, Conventional Commits, TDD order, documentation
placement, and the configured tests. See
[Review GitHub pull requests with Codex](https://learn.chatgpt.com/docs/third-party/github),
[AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md), and
[skills](https://learn.chatgpt.com/docs/build-skills).

