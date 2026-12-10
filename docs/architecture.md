# How XDG separates development responsibilities

[English](architecture.md) | [日本語](ja/architecture.md)

XDG helps a development team answer three different questions: **what must be
built, whether the result meets that requirement, and who may accept or publish
it**. Keeping those decisions separate prevents an implementation agent from
changing a failing requirement and then approving its own result.

This page is for people designing an agent workflow. Start with
[basic concepts](concepts.md) if terms such as a target, evidence or a host are new.
For a first hands-on use, follow [getting started](getting-started.md).

## Follow one change through the system

Consider a CSV exporter that must preserve Japanese text and quoted commas.
The project owner defines that requirement and its acceptance check. A worker
changes the exporter. A runner executes the check and records what happened.
An independent reviewer checks both the result and whether the check covers the
requirement. A separately authorized release step decides whether to merge.

A failed command creates a question to investigate. It does not tell XDG whether
the exporter is wrong, the test is wrong, or the execution environment is broken.
A successful command supplies evidence for review; it does not make the release
decision. XDG stores these distinctions in explicit records and, when configured,
in the durable host's work queue.

## Assign responsibilities before choosing models

| Responsibility | XDG role | Practical example |
| --- | --- | --- |
| Set goals and decide undelegated risk | Human | Decide which export formats are required. |
| Receive requests and relay questions | Resident agent | Turn a user's request into a proposed task. This role is optional in a CLI workflow. |
| Plan and coordinate work | Orchestrator | Split parser and exporter work, diagnose failures and integrate results. |
| Implement a bounded change | Worker | Edit the exporter and perform its own preliminary checks. |
| Execute known commands | Runner | Run the project's test command and preserve logs. |
| Evaluate recorded permissions and rules | Policy engine | Check whether this worker may change these files at this stage. |
| Check the result independently | Independent reviewer | Assess the exporter against the original requirement. |
| Authorize delivery | Release authority | Accept the reviewed revision for merge or deployment. |

One model family can fill several roles, but the implementing identity cannot
accept its own work as independent review. Using two different model names does
not create independence if they control the same checks, keys and decisions.
Model selection is described in [choosing models](model-routing.md).

Before execution, a task records its goal, authorized files, requirement and check
IDs, source revision, policy version, resource limits and escalation route. These
bindings let a reviewer identify exactly what was authorized and evaluated.
Use deterministic programs for known operations and checks; use models where the
work needs interpretation, design or diagnosis.

## Find the cause before deciding who may repair it

![Responsibility layers, from human goals through requirements, implementation, independent checks and delivery.](images/layers-en.svg)

The layers locate responsibility; a failure's detection point need not be its cause.

XDG's layer IDs identify the responsibility affected by a problem. They are not
steps that every user must memorize before running a check.

| Layer | Responsibility | What a failure may require |
| --- | --- | --- |
| L0 | Goals and risk delegated by the human | A decision that the team was not authorized to make. |
| L1 | Requirements, contracts and architecture | Clarify a contradictory requirement. |
| L2 | Development rules, checks and budgets | Correct an inadequate verification strategy. |
| L3A | Model-assisted design and implementation | Repair code within the worker's authorized scope. |
| L3B | Deterministic execution | Repair a missing executable or other execution fault. |
| L4 | Independent verification | Have an independent owner correct an invalid acceptance check. |
| L5 | Delivery and operation | Perform an authorized rollback or recovery. |

A failure detected by a test at L4 may originate at any of several layers. Keep
observations, possible causes, affected files, previous attempts and remaining
budget in the incident record. An unknown cause goes to investigation; it does
not authorize a change to a protected requirement or test.

Bounded L3A/L3B repair can proceed under an existing grant. Changes to requirements,
policy or acceptance checks need the appropriate independent authority and fresh
evidence. Continue unrelated work when possible. Repeated failure should cause
investigation or replanning, not unlimited retries or an automatic upgrade to a
more expensive model.

## Keep the task's rules current and limited to its scope

A governance record is a machine-readable requirement, rule or decision with an
ID, scope, status and dependencies. A replacement decision preserves the old
record for history while excluding it from current task context. XDG selects the
current records for the files being changed and includes their required
dependencies. See [context selection](context.md).

Contract values have one authoritative definition. Generated schemas and type
bindings refer to that definition instead of copying numbers into multiple files.
The contract engine validates structure, units, arithmetic relationships and
conflicting ownership. See [contracts and permissions](policy-contracts.md).

Each task's context is tied to the source and policy version. If required context
exceeds the configured size, construction fails rather than dropping a rule to
make it fit. Context selection can only follow dependencies that have been
recorded; independent review is still needed to discover missing requirements.

## Preserve work and evidence across sessions

A host is the process that stores work, invokes authorized tools and resumes the
workflow. XDG supplies an optional local host using SQLite. Another application
can use the same evaluation functions with its own storage and scheduler.
[Integration choices](integration-boundary.md) explain the boundary.

![CLI and MCP assemble the Python host, registry and trust callbacks; an optional profile resolver selects a model before a separate execution process calls its provider.](images/dependencies-en.svg)

For integrators, this shows how the optional Python host's components call one
another. Arrows describe object use and callbacks, not class inheritance.

The workflow distinguishes implementation, verification, independent acceptance
and delivery. Waiting for permission, an expired result, a deferred item and an
exhausted execution budget are visible states. Ending a chat or a worker process
does not complete the product target. See [continuation and completion](continuity.md).

Keep trusted policy and reviewer keys outside the worker's control. Separate
worktrees help prevent accidental conflicts between changes; they are not a
security sandbox. The local host runs commands with its OS user's permissions.
Hostile workers require separate accounts, containers or an independently
controlled verification service. Source changes and concurrent merges must be
rechecked before earlier evidence is reused.
