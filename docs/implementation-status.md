# Implementation and operating requirements

[English](implementation-status.md) | [日本語](ja/implementation-status.md)

This page is for people adopting XDG or configuring a development host. Use it to
check which controls are implemented and which evidence your deployment still
needs. Start with [your first project](getting-started.md) to try the basic check
workflow; the table below describes the broader system.

A feature's implementation, a passing verification run and acceptance of a
particular deployment are separate claims. The table describes executable
controls and their limits; it does not certify that your deployment is complete.

## What the code enforces

| Area | Executable implementation | Remaining boundary |
| --- | --- | --- |
| L0 human governance | [Typed rules](l0.md) identify overlapping permissions and denials, produce path and time witnesses and constrain current actions. | Only rules adopted by the external authority apply. Humans own interpretation and undelegated decisions. |
| L1: specification | Typed schemas, units, arithmetic constraints, ownership consistency and generated bindings. | General requirement completeness and architectural correctness require review. A `specification_owner` declaration alone does not authorize protected changes. |
| L2: development governance | Scoped action grants, protected-change approvals, required gates, independent acceptance, bounded waivers and debt limits. | The framework's principles are not all executable policies. Hosts must supply complete implementation identities and trusted observations. |
| Norm coverage | Explicit mechanical, independent, hybrid and unmapped classifications; required norms and source-bound independent acceptance in the action evaluator. | Coverage is limited to the trusted host's declared inventory. Missing configuration is reported, not inferred from prose. Actual merge/release routes must invoke the evaluator. See [norms](norms.md). |
| L3: execution | Real subprocess/API execution, time and output bounds, durable claims, fencing, failure routes and bounded recovery. | Coding tools, accounts and execution profiles require configuration. Same-user filesystem isolation and per-task worktrees are not automatically provided. |
| L4: verification | Declared checks, source-bound results, signed reviewer evidence and separation from known implementers. | A signature authenticates a statement; it does not establish semantic correctness, complete discovery or adversarial independence. |
| L5: delivery | Completion requires required obligations, audits, finding dispositions and a current independent completion receipt. | Production merge, deployment, rollback and continuous observation need configured host actions and services. |
| Publication | [Controlled merge](l0.md) checks the tested commit, changed paths, current CI, signatures and grants. | The host owns repository rules, observations, conditional updates and reconciliation. |
| Context | Active records and dependency closure, selected typed contract bodies, check definitions, exact selected-tokenizer budgets and hash invalidation. | Unrecorded dependencies cannot be recovered automatically. Revision and authorization references in a packet are labels until the execution host validates them. |
| Model independence | Python predicates govern permissions, routing eligibility, check execution, state and completion. D0 roles bypass model selection. | A model's proposed task classification or causal diagnosis still needs trusted validation. Model judgment cannot create a grant. |
| Model qualification | Real evaluation execution, exact profile binding, freshness, sample/quality thresholds, measured cost and latency selection. | Catalog names remain unmeasured candidates. Fixture transports do not qualify commercial models for an operator's tasks. |
| Continuity | SQLite retains work, observations and findings; source changes, new findings and expiring evidence reopen work. | A process invocation ending is not completion. A configured scheduler and independent watchdog must keep invoking and observing the host. |
| Production planning | Full operation ledger, deterministic SGS and bounded CP-SAT, independent schedule checking, finite calendars/resources/WIP, atomic reservations, actual parallel execution and conditional full-graph forecasts. | External resources and qualification must be configured. A modeled delivery needs an explicit terminal acceptance operation; measured calibration and a running service remain deployment evidence. See the [guide](production-scheduling.md). |

Source entry points are [policy](../devgov/policy.py), [contracts](../devgov/contracts.py),
[context](../devgov/context.py), [continuity](../devgov/continuity.py),
[local host](../devgov/host.py), [models](../devgov/models.py),
[execution](../devgov/execution.py) and [verification](../devgov/verification.py).
The [integration boundary](integration-boundary.md) identifies responsibilities
that remain with a consuming host.

## Checks, acceptance and publication

`xdg verify` executes the declared checks and records their results against the
candidate source. A passing run does not authorize completion, merge or release.
The [local host](local-host.md) separately verifies authenticated evidence,
reviewer independence, required acceptance criteria, audit coverage and unresolved
findings before it can accept a completion receipt.

For documentation, executing the published example, checking links and comparing
language versions establishes consistency and executable instructions. A reader
who did not participate in development must also be able to explain XDG, complete
the first-use path and interpret the result. Those observations need their own
acceptance evidence.

With a configured [norm inventory](norms.md), the action evaluator blocks the
applicable stage when a mandatory norm is unmapped or its check or independent
acceptance is missing. The receipt must match the candidate source, norm definition,
action, scope, implementers and languages; an older review cannot silently approve
a changed candidate. This is an action gate for a configured host, not a repository
protection setting installed by `xdg verify`.

The repository's scheduled [continuity workflow](../.github/workflows/reconcile.yml)
performs structural reconciliation and verification. It does not connect to a live
host database, dispatch development work or provide an independent watchdog.
A deployment must connect its trusted authorization and acceptance checks to the
actual merge or release action; a successful workflow alone supplies no publication
authority. See [embedding XDG](integration-boundary.md) for that integration boundary.

## Evidence needed for an accepted deployment

1. Acceptance evidence bound to the current source for every mandatory requirement,
   including independent execution and interpretation of the published guide.
2. Configured implementation, review and release identities with the necessary
   grants, separation of duties and retrievable evidence artifacts.
3. Observed scheduling and restart against the real durable target, including an
   independent check that detects a stopped scheduler and confirms recovery.
4. Measured qualification for each model, harness and task family used when model
   execution is enabled.
5. Recorded dispositions for required findings, and an independent completion
   receipt for the current observations. Production planning also needs configured
   resources, acceptance operations and evidence from the deployment where it runs.

[Operations](operations.md) explains the services an operator must run.
[Continuity and completion](continuity.md) explains how new findings or stale
evidence reopen work. Maintainers can inspect XDG's own
[acceptance map](maintainers/development-acceptance.md) and
[archived audit observations](maintainers/development-audit-2026-12-10.md).
