# Target-level completion and bounded continuous development

[English](continuity.md) | [日本語](ja/continuity.md)

POL-007 and CON-004 define the continuity contract; governance/continuity.json
is the machine-readable product target and obligation inventory.
The roadmap is explanatory, not the queue. ADR-003 records the user-authorized
implementation/merge scope; runtime acceptance still requires current evidence.

## Failure mode
Even an independent clean-room auditor may review only implemented code,
sample an incomplete feature list, accept a mocked workflow, or describe gaps
without causing further execution. Separate task acceptance from milestone and
product acceptance. A session exit is not a terminal program state. The
controller, not an agent, owns the continuation/termination predicate.

Define capability inventory and real-world quality targets independently of
the current implementation. Audit in both directions (requirement -> actual
working feature -> independent evidence; observed surface -> requirement),
including missing, partial, stubbed, unreachable and unverified capability.
Audit actual install/use/recovery and nonfunctional/product dimensions. Record
coverage, denominator, unassessed scope and evidence, not just "no findings".
Unknown and required gaps block the target; a report is not remediation.
No exhaustive semantic completeness guarantee is possible for an underspecified
product. New findings are independent discovery candidates, not automatic scope
expansion. Mandatory and optional scope changes require authorized disposition.

## Control
D0 reconciler evaluates declared target, durable evidence and due work.
An orchestrator obtains context, diagnoses and delegates. An independent
verifier validates evidence and the authority service checks termination.
Every invocation must persist state or an explicit interruption, then a
controller can resume. An event trigger plus a periodic scan detects stale
leases, unresolved findings, expired deferrals and missing audit coverage.
Use stable obligation generation and idempotent dispatch, leases/fencing,
transactional state and bounded retry budgets. A watchdog independent of the
scheduler detects missing successful scans. No endless polishing: a target may
be accepted only within its authorized boundary; optional improvements must be
accepted, explicitly rejected, or validly deferred. Budget exhaustion,
unavailability, ambiguity and authority blocks are not completion.

## Pure reconciliation and the durable adapter
`python3 -m devgov reconcile --target product` emits a read-only report
using no observation state (all unknown). `--state PATH --revision REV
--as-of ISO8601` lets a caller supply a snapshot-bound observation fixture.
The observation shape is exercised in tests/test_continuity.py; claims are
not authenticated. Even structurally complete receipts never grant completion,
dispatch or release. The current target contains ten obligations;
nine required and one optional, with four independent audit scopes.
The workflow runs the report on a schedule, manually or on main pushes and
publishes it as an Actions summary. It does not run or authorize an agent.
The optional `devgov.host.LocalHost` now implements persisted observations,
authenticated evidence, atomic claims/leases/fencing, dispatch, bounded retries,
scan health, investigation and independent completion. Use `xdg host` with an
external policy and trust directory. Model phases can use the qualified resolver;
deterministic phases use explicit command profiles. The real installed journey
proves continuation after worker exit and process restart, and reopening after a
new blocking finding. See [local host](local-host.md), [operation](operations.md)
and [development acceptance](development-acceptance.md).

These are host adapters, not hidden side effects in the pure evaluator. Hub can
retain its own queue and call the same completion predicates. The GitHub report
has no live host state, so its unknown observations are not a declaration that
the installed implementation is missing or accepted.

## Continuation output

The bounded `candidate_actions` list includes `kind: obligation`, `audit` and
`finding`. A missing final audit becomes executable after required capabilities
are structurally accepted. An unresolved discovery always requires repair,
investigation or an explicit disposition, including a nonblocking discovery;
the evaluator does not turn every suggestion into mandatory implementation.
Mandatory deferrals return to immediate consideration. Optional, independently
recorded deferrals can remain deferred until their review date.

Every proposal includes an `action_id` bound to target, candidate revision,
policy snapshot, observation digest, kind, item and action. Rescanning unchanged
observations leaves that ID stable; changed observations invalidate the proposal.
It is a proposal identity, not an atomic claim or a permanent deduplication key.
The host must keep per-obligation generations/attempts, claim atomically and
recheck the current observation before dispatch. Host state updates must remove
or advance handled work so later candidates can enter the bounded list.

`action_required` means runnable proposals remain. `waiting` means pending
scope has no immediate proposal but has a future review/lease wakeup. Both block
`--check` with exit code 1. `next_wakeup_at` is the earliest normalized UTC time
from `review_schedule`. Expired leases become recovery proposals. A structurally
ready target may still have a future optional-deferral review; retain that wakeup.
An unresolved valid target can never emit neither an action nor a wakeup; if
that invariant fails, evaluation errors instead of implying readiness.

`--check` exiting 0 means `structurally_ready_for_trusted_review`, not authorization
to finish, merge or release. Input claims and reviewer strings still need a host
trust adapter. Invalid/stale input exits 2. Default reporting continues to exit 0
when it successfully describes an unfinished target for dashboards and schedules.
