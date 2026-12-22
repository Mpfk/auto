# Issue and Gate 1

Contract `AUTO-ISSUE-v2`. Apply [core](core.md) and [GitHub](github.md).

## Inputs

A scoped implementation request, project tenets, repository and tracker.
Read-only research, planning or advice must not create an issue.

## Outputs

One issue with a clear title, problem, evidence, scope, plan, tenets, risks,
testable acceptance criteria, validation commands and recovery strategy.
For children include the parent, dependencies, writer and owned paths.

## State transitions

Check open and closed work, existing branches and linked PRs first. Resume a
unique match. For a new implementation follow [research](research.md), record
decisions on the issue and use `bin/auto-work start`. Create a tracking issue
only for a combined outcome. Use native sub-issues and dependencies where
available, otherwise use reciprocal links. Put one `- [ ] #42` per child on
the parent. Do not create a parent branch. Keep managed labels consistent.

## Stopping conditions

Resolve ambiguous matches, missing scope, explicit holds or materially
different alternatives before starting the affected implementation.

## Gate authority

Gate 1 passes once the authorized scope, research, criteria, project tenets,
risks and tests are recorded. A project that optimizes cost needs a comparison
of alternatives at equal usage. Verify its assumptions again at review.
