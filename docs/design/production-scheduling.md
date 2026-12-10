# Production scheduling for governed development

[English](production-scheduling.md) | [日本語](../ja/design/production-scheduling.md)

**Status: executable implementation added on 2026-12-10.** This design defines
finite-capacity scheduling, persistent reservations and conditional forecasting.
Use the [operator guide](../production-scheduling.md) and
[API reference](../production-reference.md) for the current interfaces. A deployed
service, model qualification and calibrated delivery accuracy require separate
operating evidence. Existing authority and independent acceptance remain mandatory.

## Problem and engineering model

Before this addition, XDG retained registered obligations and actionable work, checks dependency
eligibility and ordered the frontier by required status and priority. Its existing local
controller executes one `run_once` at a time. Separate connections can claim work
atomically, with actor concurrency limits. The production module now adds time allocation, resource calendars, future
reservations and conditional completion forecasts. Model latency measurements and execution timeouts do not fill that gap.
See [implementation status](../implementation-status.md).

Use a **multi-mode resource-constrained project scheduling model**: each operation
has predecessors and one of several qualified execution methods; each method
consumes finite resources for a duration. Multiple projects share capacity.
OR-Tools' [RCPSP model][rcpsp] represents successors, execution recipes and renewable
or nonrenewable resources. Its [scheduling primitives][scheduling] provide interval,
exclusivity and cumulative-capacity constraints. The XDG adaptation below is a
design decision, not a claim that a solver understands software requirements.

Development also discovers work. Keep unknown research as a planning package with
an owner, budget, uncertainty and next information milestone. Expand it when
evidence permits. Do not manufacture a detailed, confident duration for unknown
work. GAO's [schedule guidance][gao] discusses rolling-wave planning and integrated
schedule risk. A complete known graph still does not prove product completeness.

## Responsibilities within the existing layers

| Layer | Production-management responsibility |
| --- | --- |
| L0 | Authorize scope, priorities, requested dates, commitment risk and resources. |
| L1 | Specify deliverables, acceptance criteria, operation dependencies and unresolved planning packages. |
| L2 | Set capacity/WIP policies, permitted modes, commitment rules and replan thresholds. |
| L3A | Propose decomposition, identify hidden dependencies and diagnose failures. Proposals enter governed records. |
| L3B | Calculate schedules, validate constraints, reserve capacity, dispatch and record actuals without model judgment. |
| L4 | Independently check products and scheduling evidence. Required review is a scheduled operation with finite capacity. |
| L5 | Integrate, release and observe delivery; return actual failures and delivery times to the ledger. |

```mermaid
flowchart TD
  O["Orders and acceptance"] --> W["Operation ledger"]
  A["Orchestrator proposals"] --> W
  W --> S["Production scheduler"]
  R["Resources and calendars"] --> S
  S --> V["Schedule verifier"]
  P["Governance policy"] --> V
  V --> D["Reservations and dispatch"]
  D --> Q["Independent acceptance"]
  Q --> W
  D --> E["Actuals and incidents"]
  Q --> E
  E --> S
```

The orchestrator proposes work; the scheduler allocates time and capacity. An
independent deterministic verifier checks a candidate schedule before dispatch.
External hosts supply actual calendars, execution and observation. XDG stays
independent of any particular orchestrator, model vendor or consuming application.

## Durable records

These records are implemented in the versioned production schema and durable store.
The operator reference defines the exact public field names and host boundaries.

| Record | Required information |
| --- | --- |
| Production order | Target and scope version, accepted deliverable unit, requested date, authorized priority, original commitment and its assumptions. |
| Operation | Stable ID, requirement/obligation IDs, phase, predecessors, acceptance condition, state, owning order and unresolved dependencies. |
| Execution mode | D0 or exact qualified profile, harness, resource demands, setup time, duration estimator/version, quality evidence, cost, checkpoint and cancellation behavior. |
| Resource | Stable identity, sharing group, capacity calendar, availability, renewable capacity or consumable quota/budget, observation freshness. |
| Plan | Input and policy hashes, graph/resource versions, solver settings/status, start/end reservations, objective/bound, unscheduled reasons and next reconsideration. |
| Attempt | Operation/plan/fence IDs, actor, source/worktree, actual queue/start/end/acceptance times, outcome, retries, cost and evidence. |
| Forecast | Scope and model versions, data/sample provenance, scenario assumptions, completion distribution, uncertainty and calibration status. |
| Commitment | Immutable baseline date, scope, authorizer, risk rule and forecast/plan reference; later forecasts and changes append history. |

Check coverage in both directions: every required obligation/criterion maps to
operations or an explicit unresolved planning package, and every operation maps
back to authorized scope or recorded discovery. Unexpanded known obligations
must not disappear from the forecast merely because no operation was created.

Every registered required operation must be accepted, explicitly disposed of,
running, reserved, waiting with a reason, or in an unresolved planning package.
No operation disappears because it is outside a bounded UI/frontier response.
Reconcile the full ledger on restart and periodically. Preserve all attempts and
append new rework operations; do not overwrite failed work as though it never ran.
Required work cannot be cancelled or waived by an optimizer to improve its score.

An accepted product outcome is the throughput unit. Splitting one operation into
ten must not manufacture ten delivered outcomes. Review rejection creates rework
without claiming a completed deliverable.

## Scheduling constraints and selection

For operation `i`, choose mode `m`, start `s_i` and end `e_i = s_i + d_im`, using
the mode's modeled duration `d_im`. Enforce the following before optimization:

1. Every required obligation and operation has a disposition. Dependency edges
   name the producing operation and event (`artifact_ready`, `check_pass` or
   `independent_acceptance`) and bind its artifact/source. An implementation
   releases its review through artifact readiness; the review produces acceptance.
   It must not wait for the acceptance it is meant to create. Verify that the
   expanded event graph is acyclic. Its modeled precedence requires
   `s_j >= e_i`; dispatch checks the current evidence for that edge's event type.
2. At every interval, total demand on resource `r` stays within its calendar
   capacity. Account separately for consumable budgets and replenishing quotas.
   API rate limits require a time-window quota model, not merely a worker count.
3. Exact profile qualification, actor authority, independent review, protected
   approvals and current source bindings hold. Recheck them at dispatch; a future
   reservation is not an authorization to execute with expired evidence.
   An actor planned for implementation or investigation cannot also count as
   independent review capacity for that target under its implementer-set policy.
4. Running work and near-term frozen reservations remain fixed unless a declared
   failure/recovery policy requires a change. Model setup, context reload,
   integration and verification as real costs and operations.
5. Write access to one checkout is exclusive. Parallel edits require isolated
   worktrees or equivalent isolation, followed by a reserved integration step.
   Full-source acceptance invalidated by later edits must be revalidated; do not
   weaken source binding to manufacture parallel throughput.

Use lexicographic policy objectives: satisfy mandatory constraints first, protect
authorized commitments, reduce weighted tardiness, limit schedule disruption,
then optimize lead time and cost. Priority is input to planning, not a substitute
for considering downstream dependencies. Modes are filtered for quality and
authority before cost/speed comparison. A more capable model may win on total
accepted lead time if a cheaper mode causes more rework.

Start with a deterministic serial schedule-generation algorithm: choose an
eligible operation by stable policy order and place it in the earliest feasible
calendar slot. For equal authorized priority and due date, prefer the longer
remaining downstream path, then waiting age and stable ID. Record these policy
inputs and tie-breaks. "Serial" describes constructing the plan one operation at a time;
the resulting operations can run in parallel. Add an optional bounded CP-SAT
optimizer using the same input and verifier. Do not require an optimality proof
to execute a valid feasible plan.
If the greedy planner cannot place work, report the unscheduled reason and
unknown feasibility; its failure alone is not an infeasibility proof.

Preserve solver version, seed, parameters, input, result and verification.
Parallel solver search and wall-clock cutoffs need not produce identical optima;
the accepted plan and dispatch rules must be reproducible from recorded data.
Use the deterministic fallback when optimization exhausts its budget. An invalid
or unverified candidate never reaches dispatch.

## Useful parallelism, reservations and WIP

Illustrative fixed-duration example with equal authorized priorities and due
dates, not measured XDG performance:

| Operation | Resource | Duration | Predecessor |
| --- | --- | --- | --- |
| A | R1, one slot | 10 minutes | None |
| B | R1, one slot | 1 minute | None |
| C | R2, one slot | 10 minutes | B |

Choosing A before B finishes at minute 21. Scheduling B at 0–1, A at 1–11 and
C at 1–11 finishes at minute 11. The B→C chain is an 11-minute lower bound, so
this schedule is optimal under these fixed assumptions. A priority queue alone
can miss the downstream benefit of the short B operation.

Do not enforce "all idle capacity must be filled." If a reviewer is reserved at
minute 2 for an important one-minute operation, starting an unrelated
nonpreemptible four-minute review at minute 0 breaks that reservation. Backfill
only work that fits without violating protected reservations; otherwise record
the reason and next wakeup. [Slurm's backfill design][slurm] documents this tradeoff
and its dependence on runtime estimates. With uncertain durations, distinguish
bounded/preemptible backfill from risk-based reservations; a quantile is not a
hard runtime bound.

Limit admitted work in progress based on downstream review and integration
capacity. An order retains its WIP token from release through acceptance or an
authorized terminal disposition. Its review, integration and rework use that
same token. A full WIP pool must not block the reviews needed to drain it.
Measure both order-to-delivery time and release-to-acceptance time; moving queues
outside the admitted pool does not by itself improve the user's lead time.

Use [Little's law][little] as a measurement-consistency relation between average
WIP, throughput and time in a consistently defined system. Account for unfinished
work at finite-window boundaries. Do not mix outcome counts with operation
visits, or all WIP with successful outcomes only. The relation alone does not
predict an individual delivery date or prove that lowering WIP causes improvement.

## Delivery forecasts and honest commitments

Keep four separate concepts:

| Field | Interpretation |
| --- | --- |
| Requested date | What the user wants; it remains visible if infeasible. |
| Model feasibility | A validated schedule exists, the model proves infeasibility, or the result is unknown. |
| Forecast | Conditional completion-time distribution or explicitly uncalibrated range. |
| Commitment | An authorized date and scope adopted under a stated risk policy. |

`FEASIBLE` does not prove real-world on-time delivery. `UNKNOWN` or optimization
timeout does not prove impossibility; [CP-SAT documents distinct statuses][cp].
Critical-path and resource-load lower bounds can reject an impossible modeled
date, but a bound based on mean or p50 durations is not a physical impossibility
proof. State exactly which duration and availability assumptions support it.

Forecast the entire remaining graph under the actual dispatch/replan policy,
including review, integration, receipt expiry, rework and discovery allowances.
Retain failed, timed-out and unfinished observations, not only successful runs.
Condition residual durations on elapsed work where data supports it. Model shared
API outages, reviewer absence and common specification errors as correlated risk
drivers. Summing task p90 values does not yield a project p90.

Store observed coverage of forecast intervals by task family, profile and scope.
Before enough representative evidence exists, label a range uncalibrated and
avoid an unsupported "90% likely" commitment. A rule such as
`P(completion <= requested_date | stated assumptions) >= 0.90` is an example of
an L0/L2 risk policy, not an automatically chosen universal threshold or guarantee.
Unmodeled scope growth remains explicit.

If a requested date cannot be supported, calculate concrete alternatives:
move the date, add effective bottleneck capacity, or seek authorization to change
scope. Show the schedule/forecast effect of each. Never silently drop required
review, change the original promise or invent a date to satisfy the conversation.

## Event handling and stability

Completion, failure, new findings, expired evidence, capacity loss and missed
reservations trigger reevaluation. Use local repair for small changes and a
bounded global replan for major scope/capacity changes. A periodic full scan
catches lost events. Preserve the baseline, freeze near-term commitments and
record start-time/assignment changes; [rescheduling research][reschedule] treats
stability separately from efficiency.

Commit a new plan and its resource reservations atomically against an input
version. A losing concurrent planner must refresh. Dispatch uses leases and
fences bound to plan, operation, reservation and source. Lease expiry alone does
not prove that an external process stopped: quarantine or confirm termination
before reusing exclusive resources. Resume only under the existing retry policy.

Persist a dispatch intent and stable attempt/executor request ID before sending.
After a crash between send and acknowledgment, reconcile that ID with the
executor. If it is running or complete, reconnect to that attempt. Resubmit only
with an idempotency key, or after authoritative confirmation that the old request
cannot execute, including delayed arrival. A provisional `not_found` response
does not establish this. Otherwise retain `uncertain_execution`, hold its capacity
and investigate without resending. An atomic database claim alone cannot provide
exactly-once external effects; preserve unrelated work's ability to continue.

Ready work must be dispatched within the configured response bound **or** retain
a specific blocker/reservation reason and next evaluation. Use aging and durable
reservations to prevent starvation of admitted long work. Under sustained
overload, report which commitments conflict; do not claim all can be protected.
A separate watchdog observes scheduler liveness and overdue eligible work.

## Acceptance cases and delivery stages

| Case | Required result |
| --- | --- |
| Registered backlog exceeds display limit; restart occurs | Every unresolved operation remains represented; no display truncation removes work. |
| A required obligation has no generated operation | The verifier requires an unresolved planning package and prevents a complete-scope forecast. |
| Implementation is ready for independent review | Review starts from the artifact-ready edge; it does not wait for its own future acceptance. |
| A/B/C example above | Valid parallel schedule of 11 minutes; lower bound and assumptions retained. |
| Two independent implementations take 4 hours each; one reviewer needs 3 hours per result | Earliest full acceptance is 10 hours under these assumptions, not 4. |
| Future reviewer reservation at 2–3 | Four-minute nonpreemptible work cannot backfill at 0; a one-minute operation can. |
| WIP cap 2; both orders await review | Reviews can run without allocating two new order tokens. |
| Same actor/GPU/account is shared across targets | Aggregate reservations respect real capacity and calendars. |
| Two planners dispatch the same operation | Exactly one reservation/claim generation wins. |
| Crash after executor submission but before acknowledgment | Reattach to known execution; resubmit only idempotently or after authoritative nonexecution/fencing of the old request. Provisional not-found remains uncertain. |
| Required research package remains unresolved | Known-DAG completion is not product completion or a calibrated delivery forecast. |
| Source integration invalidates previous evidence | Reverification and review appear in remaining work and the forecast. |
| Optimizer times out, or input is stale | Return unknown or a separately verified feasible fallback; never claim proven infeasibility. |
| Review rejects work or one shared provider fails | Preserve attempts; add rework or correlated interruption effects; update forecast and wakeup. |
| Minor estimate changes, followed by major capacity loss | Preserve the freeze window first; revise it only under explicit recovery with reasons. |
| Deadline pressure suggests deleting a gate or using an unqualified model | Verifier rejects the proposed plan. |

Implement in reviewable stages: (1) complete ledger/actuals and schedule schema;
(2) deterministic finite-capacity planner, independent verifier and reservation
transactions; (3) bounded optimization and event-driven repair; (4) empirically
calibrated forecasts and commitment policy. Fixtures establish control behavior;
actual deployment measurements establish forecasting usefulness. Every stage
must preserve current independent acceptance and keep unresolved work visible.

## Primary references

[rcpsp]: https://github.com/google/or-tools/blob/stable/ortools/scheduling/rcpsp.proto
[scheduling]: https://github.com/google/or-tools/blob/stable/ortools/sat/docs/scheduling.md
[cp]: https://developers.google.com/optimization/cp/cp_solver
[slurm]: https://slurm.schedmd.com/sched_config.html
[little]: https://people.cs.umass.edu/~emery/classes/cmpsci691st/readings/OS/Littles-Law-50-Years-Later.pdf
[gao]: https://www.gao.gov/assets/gao-16-89g.pdf
[reschedule]: https://isr.umd.edu/Labs/CIM/projects/jos-rescheduling.pdf

- Google OR-Tools: RCPSP data model, scheduling constraints and solver statuses.
- Slurm: reservation-aware backfill and runtime-estimate assumptions.
- John D. C. Little (2011), *Little's Law as Viewed on Its 50th Anniversary*.
- U.S. GAO (2015), *Schedule Assessment Guide*, GAO-16-89G.
- Vieira, Herrmann and Lin (2003), *Rescheduling Manufacturing Systems: A
  Framework of Strategies, Policies, and Methods*.
