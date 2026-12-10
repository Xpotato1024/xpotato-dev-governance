# Keep required work open until it is accepted

[English](continuity.md) | [日本語](ja/continuity.md)

Use continuation when development must survive an agent's exit, a stopped process
or a failed attempt. XDG keeps the target's required work distinct from one run of
a worker. The target is the outcome to accept; the host is the process that stores
work and invokes tools. These terms are introduced in [basic concepts](concepts.md).

## Why a successful worker is not enough

Suppose an exporter is implemented but its installation instructions still fail
on a supported system. The worker can have finished its assigned coding task
while the product target remains incomplete. Likewise, a code review can find no
defects in existing functions while overlooking an entirely missing capability.

Declare the required capabilities and quality conditions independently of the
current code. Review both directions: each requirement must have a working result
and evidence, and each actual product surface must be covered by an appropriate
requirement. Check installation, ordinary use and recovery, not only mocked
functions. Record what was assessed and what remains unknown.

A new suggestion does not automatically become a required feature. Required and
optional scope changes need an authorized decision. The declared boundary must be
clear enough to decide completion; no controller can prove an underspecified
product semantically complete.

![Implementation is followed by checks and independent review; missing requirements or findings keep the target open until authorized completion.](images/completion-en.svg)

Completion belongs to the declared target and its current evidence, not to the
exit of one worker.

## Observe, decide, execute and check again

1. Load the declared target and the latest stored evidence.
2. Identify missing requirements, review work, findings and expired results.
3. Obtain authority and claim a bounded piece of ready work without duplicating it.
4. Execute it, preserving output and the resulting source version.
5. Obtain independent review and update the stored evidence.
6. Recheck the target, or retain a future wakeup if work is waiting.

The **reconciler** performs the comparison in steps 1–2 and proposes what should
happen next. It does not create authority or establish the truth of untrusted
input. An orchestrator can diagnose and delegate; an independent verifier checks
evidence; a release authority makes the separately authorized completion decision.

A host must save unfinished work before an invocation ends. Event triggers
provide prompt reactions, while periodic scans catch missed events, stale work
claims and expired deferrals. A separate watchdog checks whether scans have
stopped. Exhausting time, retries or model capacity pauses work rather than
accepting a result. See [operation](operations.md) for scheduling.

## Read the structural report

From an initialized project, this command reports the target's declared state:

```sh
python3 -m devgov reconcile --target product
```

Without supplied observations, the report treats evidence as unknown. It does
not inspect your application and infer which requirements have been implemented.
An integration can provide a saved observation file using `--state PATH`, an
explicit `--revision REV`, and optionally `--as-of ISO8601`.

```sh
python3 -m devgov reconcile --target product --state observations.json --check
```

| Result | Meaning | What the host does next |
| --- | --- | --- |
| `action_required` | There are proposals that can be considered now. | Authorize, claim and execute a bounded batch, then refresh observations. |
| `waiting` | Work remains, with a future review or lease deadline. | Keep the queue and arrange the next wakeup. |
| `structurally_ready_for_trusted_review` | The supplied observations satisfy the structural conditions. | Authenticate their origin and obtain the independent completion decision. |
| Invalid or stale input | The data cannot describe the current target reliably. | Correct or refresh it; do not infer acceptance. |

With `--check`, the first two states exit 1, structural readiness exits 0, and
invalid input exits 2. Without `--check`, generating an accurate report exits 0
even if work remains. Neither mode authenticates caller-supplied claims or grants
permission to merge, release or finish a target.

## Use the local host to persist and authenticate the workflow

The optional `devgov.host.LocalHost` stores observations and jobs in SQLite,
checks signed evidence against external trust configuration, claims jobs,
executes authorized profiles and resumes after restart. A successful implementation
creates review work. Completion also requires all required criteria, audits and
finding decisions, followed by a separate release receipt for the current state.

Use [local host](local-host.md) for the state and authorization API,
[qualified execution](qualified-host.md) for model-backed phases, and
[operation](operations.md) for recurring invocations. Another application can
retain its existing queue and call the evaluation functions instead of adopting
this host. Commands and state storage are explicit adapters, not hidden side
effects of the pure evaluator.

## Interpret proposals without duplicating work

`candidate_actions` can contain an obligation, audit or finding. An obligation is
a required or optional piece of the target; a finding is a newly recorded gap.
The output limits one batch, while `remaining_candidate_count` reports more work.
Refresh observations after the batch so later work is considered.

A proposal's `action_id` binds its target, revision, policy and current observations.
It stays stable only while those observations stay unchanged. It is not a durable
job claim. The host separately records attempt generations, expiring claims and a
fencing token that rejects results from an older claimant. Recheck dependencies
and authorization immediately before execution.

Unresolved findings need repair, investigation or an explicit decision, including
nonblocking findings. Required gaps cannot disappear through a deferral. An
independently approved optional deferral can wait until its review date. Keep the
`next_wakeup_at` deadline even when no agent is currently running.

A valid unfinished target must have a proposed action or a future wakeup. If that
invariant cannot be met, evaluation returns an error instead of pretending the
target is ready. Changes to source, evidence, policy or required findings invalidate
old completion. This is how a later discovery can reopen an accepted target.

## How XDG itself exercises this behavior

XDG's own `governance/continuity.json` contains its development obligations and
required audit scopes. Those counts belong to this repository, not every project.
The GitHub `Product continuity` workflow reports structural state and, on scheduled
runs, executes release checks. It has no live host database or release keys and
cannot act as the operational controller for another project.

The installed-consumer test covers worker exit, process restart, independent
review and reopening after a blocking discovery. Maintainers can find its precise
scope in [development acceptance](development-acceptance.md).
