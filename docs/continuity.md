# Target-level completion and bounded continuous development (draft)

POL-007 and CON-004 define the continuity contract; governance/continuity.json
is the initial machine-readable product target and obligation inventory.
The roadmap is explanatory, not the queue. Product target criteria are
provisional and require an authorized target decision before real release.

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

## Reference prototype
`python3 -m devgov reconcile --target product` emits a read-only report
using no observation state (all unknown). `--state PATH --revision REV
--as-of ISO8601` lets a caller supply a snapshot-bound observation fixture.
The observation shape is exercised in tests/test_continuity.py; claims are
not authenticated. Even structurally complete receipts never grant completion,
dispatch or release. The current target contains ten provisional obligations;
nine required and one optional, with four independent audit scopes.
The workflow runs the report on a schedule, manually or on main pushes and
publishes it as an Actions summary. It does not run or authorize an agent.
No durable live observation store, trusted evaluator, actual product audit,
watchdog or executor is implemented yet. Without trusted observations the
scheduled report remains open, intentionally. Implement live receipt validation,
durable state, watchdog, idempotent dispatch and bounded active continuation next.

The durable live observation store, scheduler, watchdog and dispatch queue are
external host responsibilities (POL-008). XDG must specify and validate the
protocol and support standalone read-only evaluation. A host integration test
must still demonstrate continuity and trusted completion; moving responsibility
does not waive those product acceptance requirements.
