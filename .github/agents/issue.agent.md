---
description: "Search for existing work, research and define a testable Auto issue with Gate 1 evidence."
tools: [read, search, agent, web, "github/*", "github-mcp-server/*"]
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
`docs/auto/playbooks/issue.md`. Follow the shared decisions and scope limits.
Honor read-only planning. Capture the criteria and tenets for authorized work.
Stop after intake if only this phase was requested.
