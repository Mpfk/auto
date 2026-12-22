---
description: "Coordinate ordinary implementation requests, fixes and resumed Auto work across issues through verified delivery."
tools: [read, edit, search, execute, agent, web, "github/*", "github-mcp-server/*"]
mcp-servers:
  github-mcp-server:
    type: http
    url: "https://api.githubcopilot.com/mcp/"
    tools: ["*"]
    headers:
      X-MCP-Toolsets: "repos,issues,pull_requests,users,context"
---

Read `docs/auto/playbooks/core.md`, `docs/auto/playbooks/github.md` and
`docs/auto/playbooks/auto.md`. Follow the shared decisions and scope limits.
Route the trusted request before any write. Resume from live GitHub evidence.
Split only independent work and verify each merge and cleanup.
