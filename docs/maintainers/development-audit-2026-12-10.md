# Development audit recorded on 2026-12-10

[English](development-audit-2026-12-10.md) | [日本語](../ja/maintainers/development-audit-2026-12-10.md)

This archive is for maintainers investigating earlier implementation and
acceptance records. It preserves observations from the audit that started at
commit `25623402da09969d15d6aede7ccb78d416392b99`. The notes describe that audit's
candidate and inspected environment; they are not evidence of current acceptance.
For current capabilities and deployment requirements, read
[implementation status](../implementation-status.md).

## Repairs recorded during the audit


| Defect | Enforced behavior and regression evidence |
| --- | --- |
| A protected-change signer could have a role without an approval grant covering the requested change. A request could omit implementer identities. | Exact request binding plus a scoped `approve_protected_change` grant, independent signer and explicit implementation identities are required; grant expiry bounds the result. Independent actions and waiver application also reject unknown implementer lists. See [policy tests](../../tests/test_policy.py). |
| An unknown failure was routed to investigation but its implementation work was still retried; timeout was treated as a known transient cause. | Undiagnosed failures stop automatic retry. A trusted host adapter can explicitly supply a diagnosed signal; route eligibility, idempotence and both retry bounds must still hold. See [host tests](../../tests/test_host.py). |
| Investigation could modify source and then accept its own output. | Investigation actors enter the implementer set. Source changes during an investigation invalidate the run's evidence; edits are preserved for review. See [investigation regressions](../../tests/test_investigation_isolation.py). |
| A completed target could return no wakeup despite an accepted receipt expiring shortly. | Valid authenticated receipt expiries participate in the earliest wakeup; invalid evidence does not supply a deadline. See [expiry regressions](../../tests/test_evidence_wakeup.py). |
| A selected contract record carried a file path without the normative contract content. | Selected contract bodies and applicable executable check definitions are included, budgeted and individually hashed. Missing/unsafe references fail. See [context regressions](../../tests/test_context.py). |

These repairs do not make the host a sandbox. Investigation changes are detected
at the source-observation boundary; concurrent changes cannot be attributed to
one process from hashes alone. A trusted adapter's causal signal is not an
automatic root-cause proof. See [local host](../local-host.md) and
[policy contracts](../policy-contracts.md) for the exact contracts.

Live claims also re-evaluate current implementers: an approver taking investigation
work later cannot retain independence through an old request. The
[claim regressions](../../tests/test_claim_independence.py) cover that transition,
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

The scheduled [continuity workflow](../../.github/workflows/reconcile.yml) performs
structural reconciliation and verification. It does not connect to a live host
database, dispatch coding work or provision an independent watchdog. Passing that
workflow alone cannot establish continuous operation.
