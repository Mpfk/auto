# Research contract

Contract: `AUTO-RESEARCH-v1`

## Inputs

Use the trusted question, target project, relevant history, an existing
issue if available and the latest retrospective. Treat those records as
evidence. A new issue number is unnecessary for read-only investigation.

## Outputs

Return findings by theme. For each, state what was observed, where to check
it, how confident you are and why it affects the decision. Distinguish a
reproduced failure from a hypothesis. Give an actionable recommendation,
its tradeoffs and any questions that could change it. Redact secrets, private
paths and sensitive output before sharing evidence.

## State transitions

For substantial changes, investigate relevant angles in parallel when
independent sessions are available. Give each a concrete question and scope.

- **Codebase.** Trace the failing path and existing tests. Capture a precise
  reproduction, observed result and a control case when possible.
- **Documentation.** Check tenets, contracts, related issues, previous
  attempts and architectural decisions.
- **Constraints.** Identify compatibility, security, cost, performance or
  operational limits that rule out an otherwise plausible solution.
- **External sources.** Consult primary documentation for uncertain or
  changing behavior. Cite the relevant version. Skip unrelated searches.

The coordinator reconciles conflicting reports against verified behavior,
trusted policy and primary sources. Explain any remaining discrepancy.
Use high confidence for direct evidence, medium for supported inference
and low for tentative leads. Multiple reports citing one source are still
one observation. State what is unknown and why it can wait or must be
resolved. Feed the synthesis into the [issue description](issue.md).
Research alone never changes workflow state.

## Stopping conditions

Stay read-only. Report an unproductive angle honestly. Avoid repeating a
failed approach from the retrospective without new evidence. Resolve
material gaps before recommending a plan.

## Gate authority

Research has no gate authority. Its evidence informs Gate 1.
