# Store work and resume it with the local host

[English](local-host.md) | [日本語](ja/local-host.md)

Use the local host when a command or agent must leave unfinished work for a later
invocation. It stores the target, pending jobs and review evidence in a database,
so the next process can continue. A controller invocation is bounded; a timer or
service manager must invoke it again if you want unattended continuation.

This is the state and authorization reference for an operator or integrator. For
your first check, use [getting started](getting-started.md). To understand why a
worker's success still leaves review work, read [continuation](continuity.md).

## Prepare the host's inputs

You need an initialized, committed project; a database outside its checkout;
trusted identities and permissions; and the commands or model profiles to run.
Configure [contracts and permissions](policy-contracts.md) first, then use
[operation](operations.md) for CLI scheduling. The complete
[qualified-host example](qualified-host.md) exercises a local fixture without
provider credentials.

| Term used below | Meaning |
| --- | --- |
| Receipt | A signed statement about a specific source and result, whose origin and validity can be checked. |
| Claim | A recorded reservation of one job by one execution. |
| Lease | The time limit on that reservation, after which recovery can begin. |
| Fencing token | An increasing number that lets the host reject results from an older reservation. |
| Profile | The command or model configuration allowed to run a phase of work. |
| Waiver | Independently authorized, scoped and expiring tolerance of an eligible nonblocking gap. |

## Storage and API scope

`devgov.host.LocalHost` is a single-machine adapter. It stores observations, work,
leases, receipts, recurring-failure identifiers and events in SQLite (WAL, full
synchronization, schema version 1). The pure registry and evaluation functions do
not import this host; another application can keep its own queue and call them.

## Connect trusted policy and initialize a target

Construct the host with a `Registry`, a host-owned database path, an external
`EvidenceAuthority.verify_receipt` callback, a host-selected
action and deferral callbacks from the selected `PolicyEngine`, and the matching
project ID. This is an API wiring example: `registry`, `authority` and `engine`
are already-created objects, not values supplied by this snippet.

```python
with LocalHost(registry, database_path,
               verify_receipt=authority.verify_receipt,
               authorize_action=engine.evaluate_host_action,
               authorize_deferral=engine.evaluate,
               completion_contexts=engine.policy["completion_contexts"],
               project_id="my-project") as host:
    host.initialize("product", candidate_revision, ["implementation-actor"])
    report = host.sync("product")
```

No receipt verifier means no acceptance. No action authorizer means no dispatch.
No deferral authorizer means no deferral. `evaluate_host_action` forwards bound
approvals in the dispatch request; `evaluate` receives the complete deferred-debt
ledger derived by the host. The candidate must not select its policy, verifier
or signing keys. Store keys outside the checkout;
protect the database and execution profiles with the host's OS permissions.
If persisted evidence exists but the required verifier or deferral authorizer
is missing on reopen, scanning fails with a configuration error and preserves
the evidence. Missing configuration does not turn valid receipts into invalid
proofs. Supply the same trusted configuration when resuming the controller.

`current_source()` fingerprints the actual Git worktree, including dirty tracked
files and nonignored untracked files. Every accepted receipt also binds this
`source_sha256`; preserving the same HEAD while editing source cannot preserve
completion. A scan pins one source digest and verifies it again before returning.
An implementation command may edit source, but its exit only creates review
work and invalidates previous evidence. Reviewers sign the current post-change
digest. A different source observer may be supplied by another trusted host;
the reference default uses the verification module's explicit source boundary.

Initialization is idempotent only for the same target, candidate, policy and
implementers. `rebase(target, new_revision)` explicitly invalidates acceptance
and in-flight claims after a revision or policy change. It preserves events,
old jobs and discovered findings; findings reopen under the new binding.
This preserves the project's history while requiring reviewers to assess the
current candidate rather than silently reusing an older result.

## Configure completion when upgrading a policy-backed host

A host using an action policy now requires a trusted completion context and a
newly bound completion receipt. Add a target map to the external policy:

```json
{
  "completion_contexts": {
    "product": {
      "stage": "release",
      "profile": "standard",
      "paths": ["docs/guide.md", "src/app.py"],
      "record_ids": ["REQ-PROJECT"]
    }
  }
}
```

Choose a stage declared in `required_gates`, with the applicable required norms
and release grants. The context has exactly `stage`, `profile`, `paths` and
`record_ids`; both scope lists must be complete, nonempty and duplicate-free.
Paths are concrete normalized relative paths, not grant patterns. The operator
selects this context. A completion signer or execution profile cannot replace it
with a permissive stage or an empty scope. CLI and MCP hosts read the map from
the selected external policy; Python applications pass `completion_contexts`
as shown above.

The release authority adds the context hash and required evidence to its
completion payload before signing. Here `payload` is the existing completion
payload, including its source binding and `observation_digest`; the receipt
arrays contain the independently issued evidence for this release request.

```python
from devgov.host import completion_context_sha256

payload["completion_context_sha256"] = completion_context_sha256(
    trusted_policy["completion_contexts"]["product"]
)
payload["gate_receipts"] = gate_receipts
payload["acceptance_receipts"] = acceptance_receipts
```

A completion worker receives the same context hash in
`task["authorization"]["completion_context_sha256"]`. Reissue existing
policy-backed completion receipts without this binding; editing a signed payload
does not migrate its signature. Dispatch, direct `ingest`, receipts returned via
`finish`, and later scans all apply the selected release policy. Expired or
revoked norm evidence and reviewer grants, changed norm definitions, changed
completion scope and changed source prevent the old completion from remaining
valid. The earliest authorization deadline also schedules a new scan.

Protected-change approvals remain exact-request approvals. Dispatch includes
work metadata and command arguments; final completion ingestion uses a separate
release request. A dispatch approval does not automatically authorize ingestion.
For a protected completion scope, obtain a separate bound approval for the final
request: project, target, revision, snapshot, current source, release actor,
`action: release`, complete implementers, trusted stage/profile, sorted paths and
record IDs, context hash, and any signed-payload gate/acceptance receipts and
unresolved conditions. Its `request_sha256` hashes that exact request without the
`approvals` field, as described in [policy contracts](policy-contracts.md).

The host records the policy requirement in its control database when a target
is attached to an action authorizer or completion context, before the first
completion. `completion_policy_mode: policy_required` exposes this mode. Removing
the authorizer or context on restart cannot switch back to authentication-only
acceptance. If stored completion evidence cannot be checked because that
configuration is missing, scanning fails and preserves the evidence.

An explicitly authentication-only host, with neither an action authorizer nor a
completion context and no previous policy requirement in its database, reports
`completion_policy_mode: authenticated_legacy`. It trusts the configured external
release authority's source-bound completion decision after structural checks.
This mode does not claim norm enforcement and rejects completion receipts that
carry policy authorization material. It is not a fallback for a policy-backed
host whose configuration is missing.

## Queue, independent review and termination

`sync` authenticates stored receipts again, applies expiry/revocation, reconciles
the target and stores the entire currently actionable frontier. The public
reconciliation proposal limit remains unchanged; registration of the full
frontier prevents blocked early items from starving unrelated work.

Work identity binds target, revision, policy, kind, subject, generation and
phase. `claim` runs in an immediate SQLite transaction, checks the caller's
scoped authorization, increments a fencing token and assigns an expiring lease.
The same request ID returns the same live claim. A durable request ledger rejects
reuse after completion, expiry or supersession instead of dispatching a different
job. `heartbeat` and `finish` reject
expired, superseded or older fencing tokens and recheck authorization. Concurrent
connections cannot claim the same row.
Actor capacity is also checked inside that transaction; `max_concurrency`
defaults to one and is included in the authorized request.

Dispatch includes the incoming implementation or investigation actor in its
implementer binding. Live claims recheck the current implementer set, so an
approver or reviewer taking implementation work later cannot retain independence.
Protected approvals bind the entire request: adding another implementer requires
a renewed approval even if the original approver remains independent. Ordinary
unprotected execution can continue if the refreshed request is still authorized.

An implementation or finding-resolution command exiting successfully creates
an independent `review` job. It never marks the capability accepted. Review or
audit exit without authenticated evidence remains `awaiting_evidence` with a
persisted review deadline. Missing evidence at that deadline queues an
investigation. Blocked work retains a future reconsideration time. Queued work
whose prerequisite evidence expires is suspended until its dependencies recover;
running claims are fenced if their dependencies cease to be accepted.
Accepted observations come through `ingest`, with a signed target/revision/policy
binding, appropriate trusted role and a signer outside the implementer set.
The signed payload is authoritative over cached database observation fields.

Completion needs all required capabilities, complete audits and explicit finding
dispositions, followed by a signed `completion` receipt from a release authority.
Its `observation_digest` must equal the current complete observation state.
In `policy_required` mode, the context-bound release policy must also pass.
Changing observations, discovering new work, expiring/revoking evidence or
rebasing the target prevents the old completion from remaining valid.
`completed`, `active`, `waiting`, `blocked` and `paused_budget` are distinct.
An agent session exit or exhausted run budget never means completion.

## Bounded deferral and durable debt

Only optional obligations and findings registered as `nonblocking` can be
deferred. Required obligations, blocking findings and findings of unknown
severity remain work. A review cannot lower a finding's severity or change its
registered identity or scope to bypass that boundary.

A deferred review observation must contain an embedded signed governance
`waiver`, its matching `waiver_ref`, independent `evidence_ref`, and a future
`next_review_at`. The waiver binds the current project, target, revision, policy
snapshot and actual source digest. It also names `subject_kind` and `subject_id`,
so approval for one item cannot be reused for another. For example, the signed
waiver payload for a finding includes:

```json
{
  "project_id": "my-project",
  "target_id": "product",
  "revision": "candidate-revision",
  "snapshot": "current-policy-snapshot",
  "source_sha256": "current-64-character-source-digest",
  "kind": "waiver",
  "id": "W-cleanup",
  "subject_kind": "finding",
  "subject_id": "F-cleanup",
  "scope": ["src/example.py"],
  "record_ids": ["CON-001"],
  "profile": "standard",
  "target_stage": "local",
  "category": "technical_debt",
  "risk": 1,
  "reason": "Bounded optional cleanup",
  "owner": "implementation-actor",
  "expires_at": "2026-12-11T00:00:00+00:00",
  "exit_condition": "Cleanup independently reviewed",
  "evidence_ref": "sha256:assessment-artifact"
}
```

The actual payload must use current bindings and a future expiry. The signer
must have an independent governance role and a trusted `waive` grant covering
that target, profile, stage, paths and records. A role alone does not grant
permission. The waiver's scope must match the registered obligation or finding:
obligations use their declared `record_ids`; findings may supply `paths` and
`record_ids` to `add_finding`, which preserves them as scope. Without explicit
path or record scope, those finding lists are empty; the signed subject identity
still binds the specific finding. No governance waiver can replace mandatory
checks or authorize a nonwaivable condition.

The host derives all current deferred obligations and findings for the target
from persisted authenticated receipt rows. It supplies every other active
waiver to the policy engine when accepting a new one, including debt authorized
under other profiles or stages. Caller-supplied debt lists are ignored. Count
and total-risk ceilings apply to the whole target ledger, and a refused receipt
rolls back without replacing existing evidence. Reports expose the derived
`active_debt` count, risk and items; authorization events retain the signed
deferral for audit after its active receipt is replaced or invalidated.

Every scan and live-claim check revalidates governance signatures, grants,
categories, budgets and expiry. The next wakeup includes the earliest review,
evidence, waiver or policy-grant deadline. Expiry, revocation, source changes or
policy denial reopen the item and revoke an earlier completion. An authorized
deferral can permit completion within the declared product boundary; it never
counts as implementation or a passing test.

## Actual execution

`run_once(target, profiles)` executes at most one ready job. `run(...,
max_steps=10, max_seconds=60)` bounds a local control-loop invocation. Restarting
the process reopens the same database and continues from durable state.
Profiles are host-selected mappings keyed by phase: `implement`, `review`,
`audit`, `finding`, `investigate` and `completion`. For example:

```json
{
  "implement": {
    "actor": "implementation-actor",
    "argv": ["my-agent", "--task", "{task_file}"],
    "timeout_s": 120,
    "idempotent": false,
    "risk_profile": "standard",
    "stage": "local",
    "paths": ["src/example.py"],
    "record_ids": ["CON-001"]
  }
}
```

Each command receives an actual JSON task file containing the claim/fence,
observation state, applicable obligation/audit/finding and authorized scope.
Only exact `{task_file}` and `{python}` arguments are substituted; no shell
expansion occurs. Commands run in the project root. Actual stdout/stderr and
the task envelope remain beside the host database. Per-command timeout and
output bounds use the existing local verification executor.

An `investigate` command also runs with the host OS user's permissions; the phase
name does not make its checkout read-only. Its actor is therefore recorded as an
implementer when claimed, even if the command only reads files, and cannot later
accept that candidate as an independent reviewer. `run_once` compares source
digests immediately before and after investigation. A change produces
`investigation_source_changed`, retains both digests, discards any returned
receipt and leaves the work blocked for a new authorized plan. This check does
not attribute a concurrent edit to the investigator or undo the edit. Supply
separate account or container restrictions when actual read-only execution is
required.

A phase marked `execution_kind: model` or containing a `model_request` must use
the host's `profile_resolver(work, state, now)` callback. The qualified execution
adapter checks signed evaluation evidence and current availability and returns
the selected executable profile with its `model_binding`. The host records that
binding in authorization, task and run result, and pins the claim to the exact
work item used in selection. If no qualified model is available, the existing
job enters `blocked_profile` with a retry time; it is not silently dropped or
converted into a larger model. Deterministic command phases bypass inference.

A reviewer adapter can return a JSON object `{"receipt": SIGNED_ENVELOPE}` on
stdout. Plain text logs or a `done` message have no acceptance effect. Adapter
signing belongs to its trusted principal; do not give implementation commands
reviewer or release keys. Signature authentication identifies the configured
principal; it does not establish semantic truth or isolate processes sharing
the same OS permissions.

## Recovery and bounded improvement

An expired claim with an explicitly idempotent profile may retry within the
attempt budget and backoff. An uncertain non-idempotent execution queues an
investigation instead of replaying an external effect. For a reported execution
failure, an idempotent profile alone does not justify a retry: an unknown cause
queues investigation immediately. A timeout also remains an observation, not
proof of a transient execution fault. Independent work remains dispatchable.

A trusted host adapter with causal evidence may call
`finish(claim, result, trusted_signal="execution_transient")`. This keyword is a
host assertion; a `signal` or `trusted_signal` field in worker output or the result
object is ignored. Do not copy such fields into the keyword without independent
diagnosis. The signal is routed through the registry, and retry requires
`route.auto_eligible`, an explicitly idempotent claim, and remaining registry and
host attempt budgets. Other routes, unknown signals and exhausted budgets leave
the work blocked with investigation queued. The standard `run_once` executor
does not diagnose causes from command exit codes or timeouts.

Failures retain attempts, detection layer and routing. An unexplained nonzero
exit leaves the cause unknown. Recurrence matches target, revision, snapshot,
work kind, subject, phase, signal, status, reason and exit code. Earlier
fingerprints remain in history with separate counts. A repeat opens a
nonblocking finding (`codification_proposed`). Consider [reuse or
simplification](velocity.md) before adding a control. Repair, defer or reject
with independent evidence. A trusted governance
owner can sign a `replan` receipt with the blocked work ID and an observation
containing its reason; this supersedes the exhausted generation and creates a
new one. Retries never silently reset their own attempt history.

## Scheduling and watchdogs

`sync` records the last successful scan. `status` evaluates current evidence and
leases in a rolled-back transaction and changes neither state nor scan heartbeat.
`health` reports stale scans and expired leases without refreshing either. An
external timer can call bounded `run` invocations; a separate watchdog can call
`health` and detect a dead scheduler. Calling a health function in the same
process is not an independent failure domain; the result says so explicitly.

The adapter does not install a service or schedule on a machine implicitly.
Its durability tests cover reopening, concurrent claims, stale leases/fences,
worker exit, authenticated review, revision invalidation, discovery after
completion, receipt expiry and persisted budget pauses. It is a local host,
not a distributed consensus system or an adversarial command sandbox.
