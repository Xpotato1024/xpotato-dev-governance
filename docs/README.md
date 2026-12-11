# Find the guide for your next task

[English](README.md) | [日本語](ja/README.md)

Start with the path that matches what you want to do. You do not need to read
the implementation references before trying XDG. Every guide has a language link
at the top; command names and configuration keys stay the same in both editions.

## I want to understand and try XDG

1. [Project overview](../README.md): what XDG is for and which parts you can use.
2. [Your first project](getting-started.md): create a complete example and see a failing check pass after a repair.
3. [How the pieces fit together](concepts.md): goals, evidence, reviewers, the controller and model selection.
4. [Visual guide](visual-guide.md): development layers, responsibilities, model classes, completion and dependencies.

[Replay a real fix](development-demo.md) to reopen a review in a new process and see why a later edit invalidates it.

Once you have tried the example, [Standalone workflow](standalone-workflow.md)
explains how to run your own check commands and read their results.

## I want to run and resume development work

| Your question | Guide |
| --- | --- |
| How do I plan parallel work, shared resources and delivery dates? | [Production scheduling](production-scheduling.md) |
| How do I save unfinished work and run authorized tasks? | [Local controller](local-host.md) |
| How do I keep it running and recover after an interruption? | [Operations](operations.md) |
| How do I connect a coding command or a model API? | [Model execution](model-execution.md) |
| How do I run only models evaluated for the task? | [Qualified model execution](qualified-host.md) |
| How does missing work return to the queue? | [Continuity and completion](continuity.md) |
| Which work can wait, and how do I bound its cost? | [Delivery speed and postponements](velocity.md) |

These pages describe additional configuration beyond the first example.
Prepare your own execution permissions, provider access where needed, and
independent acceptance process before enabling automated work.

## I want to connect XDG to another tool

| Your question | Guide |
| --- | --- |
| Which CLI or MCP operation should I use, configure and verify? | [Installation checklist](implementation-status.md) |
| Which responsibilities stay with my application? | [Embedding XDG](integration-boundary.md) |
| How can an AI client call XDG tools? | [MCP connection](mcp.md) |
| How do I retrieve the rules relevant to one change? | [Task context](context.md) |
| How do I express constraints and check permissions? | [Contracts and policy](policy-contracts.md) |
| Which norms need independent evidence before publication? | [Norm inventory and acceptance](norms.md) |
| Which changes are denied and what must be rechecked before merging? | [Policy conflicts and controlled merges](l0.md) |
| Which JavaScript functions can I call directly? | [Node package API](../packages/xdg-core/README.md) |

## I want to change or evaluate XDG itself

Start with [Contributing](../CONTRIBUTING.md). These references explain the
implementation and the evidence used to evaluate it:

| Your question | Guide |
| --- | --- |
| How are responsibilities and failure causes separated? | [Architecture](architecture.md) |
| What is implemented, and what has actually been observed? | [Implementation status](implementation-status.md) |
| How should finite capacity and delivery dates be planned? | [Production scheduling design](design/production-scheduling.md) |
| Which checks run, and what do their results establish? | [Verification](verification.md) |
| Which product capabilities require acceptance? | [Development acceptance](maintainers/development-acceptance.md) |
| Where has XDG actually run? | [Usage and measurement](maintainers/usage.md) |
| How are time, context and execution limits measured? | [Performance](maintainers/performance.md) |
| What did earlier development audits observe? | [Archived development audit](maintainers/development-audit-2026-12-10.md) |
| How were offline execution, publication evidence and formal-verification scope decided? | [External review decisions](maintainers/external-review-resolution.md) |
| How do workload classes and model qualification differ? | [Model selection](model-routing.md) |
| What is delivered, and what remains optional or deployment-specific? | [Product scope](roadmap.md) |

[AGENTS.md](../AGENTS.md) is the entry point for agents changing this repository.
The machine-readable requirements and rules are in [`governance/`](../governance).
They serve implementation and verification; the guides above explain how to use them.

## Maintaining the documentation

Update English and Japanese explanations together when behavior or commands change.
Use the same runnable examples and configuration identifiers. Explain a new term
where the reader first needs it, and keep product history and imported-code
attribution out of routine task instructions.

Public guide prose must explain current behavior without XDG's internal
capability, obligation or acceptance-history IDs. Keep that traceability in
`docs/maintainers/` and its Japanese counterpart. Explicit fenced API examples
may contain the identifiers needed to use the interface. The documentation
checker enforces this boundary, language pairs, links and executable examples;
independent reader acceptance still establishes whether the guide is understood.

The license and attribution are in [LICENSE](../LICENSE), [NOTICE](../NOTICE) and
[PROVENANCE.json](../packages/xdg-core/PROVENANCE.json).
