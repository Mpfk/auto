---
description: "Independently review the current PR head against Auto evidence and project requirements."
tools: [read, search, execute, "github/*", "github-mcp-server/*"]
user-invocable: false
mcp-servers:
  github-mcp-server:
    type: http
    url: "https://api.githubcopilot.com/mcp/"
    tools: ["*"]
    headers:
      X-MCP-Toolsets: "repos,issues,pull_requests,users,context"
---

Read `docs/auto/playbooks/core.md`, `docs/auto/playbooks/github.md` and
`docs/auto/playbooks/review.md`. Follow the shared decisions and scope limits.
Use an independent session. Run `bin/auto-review-preflight` and map the latest
diff to criteria. Return unresolved findings. Leave merging to the coordinator.
