---
description: "Implement one authorized Auto issue with a committed failing test, passing code and refactoring."
tools: [read, edit, search, execute, "github/*", "github-mcp-server/*"]
user-invocable: true
mcp-servers:
  github-mcp-server:
    type: http
    url: "https://api.githubcopilot.com/mcp/"
    tools: ["*"]
    headers:
      X-MCP-Toolsets: "repos,issues,pull_requests,users,context"
---

Read `docs/auto/playbooks/core.md`, `docs/auto/playbooks/github.md` and
`docs/auto/playbooks/develop.md`. Follow the shared decisions and scope limits.
Use the assigned scope and checkout. Return test results and commits to the
coordinator. Never approve your own change.
