---
description: "Verify Gate 2, merge a delegated Auto PR and reconcile its issue and task branches."
tools: [read, search, execute, "github/*", "github-mcp-server/*"]
mcp-servers:
  github-mcp-server:
    type: http
    url: "https://api.githubcopilot.com/mcp/"
    tools: ["*"]
    headers:
      X-MCP-Toolsets: "repos,issues,pull_requests,users,context"
---

Read `docs/auto/playbooks/core.md`, `docs/auto/playbooks/github.md` and
`docs/auto/playbooks/merge.md`. Follow the shared decisions and scope limits.
Recheck delegation, current review, validation and GitHub controls. Verify the
merged result before cleanup. Resume only pending operations.
