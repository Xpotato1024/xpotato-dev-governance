# Implementation and operating evidence

[English](implementation-status.md) | [日本語](ja/implementation-status.md)

Use this page to distinguish executable controls, configured integrations and
evidence that a deployment is actually operating. The layer diagram and feature
inventory are not a certificate of complete implementation or product acceptance.

This audit started from public commit
`25623402da09969d15d6aede7ccb78d416392b99` on 2026-12-10. The accompanying change
repairs the concrete defects listed below. A new version still needs its own
source-bound verification and independent acceptance.

## What the code enforces

| Area | Executable implementation | Remaining boundary |
| --- | --- | --- |
| L0: human governance | External principal roles, delegation scopes and authenticated statements. | Goals, values and undelegated decisions require human input; a resident-agent escalation label does not deliver a message. |
| L1: specification | Typed schemas, units, arithmetic constraints, ownership consistency and generated bindings. | General requirement completeness and architectural correctness require review. A `specification_owner` declaration alone does not authorize protected changes. |
| L2: development governance | Scoped action grants, protected-change approvals, required gates, independent acceptance, bounded waivers and debt limits. | The framework's principles are not all executable policies. Hosts must supply complete implementation identities and trusted observations. |
| L3: execution | Real subprocess/API execution, time and output bounds, durable claims, fencing, failure routes and bounded recovery. | Coding tools, accounts and execution profiles require configuration. Same-user filesystem isolation and per-task worktrees are not automatically provided. |
| L4: verification | Declared checks, source-bound results, signed reviewer evidence and separation from known implementers. | A signature authenticates a statement; it does not establish semantic correctness, complete discovery or adversarial independence. |
| L5: delivery | Completion requires required obligations, audits, finding dispositions and a current independent completion receipt. | Production merge, deployment, rollback and continuous observation need configured host actions and services. |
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

## Defects reproduced and repaired by this change

| Defect | Enforced behavior and regression evidence |
| --- | --- |
| A protected-change signer could have a role without an approval grant covering the requested change. A request could omit implementer identities. | Exact request binding plus a scoped `approve_protected_change` grant, independent signer and explicit implementation identities are required; grant expiry bounds the result. Independent actions and waiver application also reject unknown implementer lists. See [policy tests](../tests/test_policy.py). |
| An unknown failure was routed to investigation but its implementation work was still retried; timeout was treated as a known transient cause. | Undiagnosed failures stop automatic retry. A trusted host adapter can explicitly supply a diagnosed signal; route eligibility, idempotence and both retry bounds must still hold. See [host tests](../tests/test_host.py). |
| Investigation could modify source and then accept its own output. | Investigation actors enter the implementer set. Source changes during an investigation invalidate the run's evidence; edits are preserved for review. See [investigation regressions](../tests/test_investigation_isolation.py). |
| A completed target could return no wakeup despite an accepted receipt expiring shortly. | Valid authenticated receipt expiries participate in the earliest wakeup; invalid evidence does not supply a deadline. See [expiry regressions](../tests/test_evidence_wakeup.py). |
| A selected contract record carried a file path without the normative contract content. | Selected contract bodies and applicable executable check definitions are included, budgeted and individually hashed. Missing/unsafe references fail. See [context regressions](../tests/test_context.py). |

These repairs do not make the host a sandbox. Investigation changes are detected
at the source-observation boundary; concurrent changes cannot be attributed to
one process from hashes alone. A trusted adapter's causal signal is not an
automatic root-cause proof. See [local host](local-host.md) and
[policy contracts](policy-contracts.md) for the exact contracts.

Live claims also re-evaluate current implementers: an approver taking investigation
work later cannot retain independence through an old request. The
[claim regressions](../tests/test_claim_independence.py) cover that transition,
new implementers and continued unprotected work.

## What the earlier completion record establishes

The local self-development database inspected at the start of this audit recorded
completion for `237b6e01df97b82a52a109d0927a0130310cf554`, with its last scan at
`2026-12-09T17:09:44.876434Z`. That binding is older than the audited public main.
Its events showed initialization, reconciliation and evidence ingestion, but no
work claim, work exit or work failure events. This supports recorded acceptance
of that older candidate, not execution of the current development by a running
durable controller.

The referenced audit artifact was not available in the inspected workspace, and
the old OBL-008 receipt did not include the current reader-comprehension criterion
AC2. These observations require fresh evidence; they do not establish that no
such evidence exists elsewhere. Old receipts must not be relabeled as current.

The scheduled [continuity workflow](../.github/workflows/reconcile.yml) performs
structural reconciliation and verification. It does not connect to a live host
database, dispatch coding work or provision an independent watchdog. Passing that
workflow alone cannot establish continuous operation.

## Evidence still required for a completed deployment

1. Current-source acceptance for every mandatory obligation, including a reader
   independently completing and interpreting the published guide.
2. Configured, independently authorized implementation, review and release
   identities with retrievable evidence artifacts.
3. An observed scheduler/restart journey against the real durable target, plus
   an independently observed stale-scheduler failure and recovery.
4. Measured qualification for each actual model, harness and task family used by
   the deployment, when model execution is enabled.
5. Recorded disposition of required findings. Scheduling is now required by
   OBL-011 / CAP-14–16; executable tests and independent implementation review
   support this change, while deployment acceptance remains source-bound.

The required inventory remains [the development target](../governance/development-target.json).
Do not infer acceptance from the presence of an inventory row, a completed chat,
a worker exit or successful tests. [Development acceptance](development-acceptance.md)
describes the installed fixture and its limits; [operations](operations.md)
describes the services an operator must actually run.
