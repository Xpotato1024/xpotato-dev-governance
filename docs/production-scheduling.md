# Plan development against finite capacity

[English](production-scheduling.md) | [日本語](ja/production-scheduling.md)

Use this guide when several development tasks share workers, model accounts,
GPUs or reviewers. XDG records the whole remaining operation graph, calculates
start and end times, verifies the schedule, and reserves capacity before a
separately authorized host runs work. A delivery forecast includes downstream
verification and review. Neither a schedule nor a worker exit accepts a product.

## Try a schedule

From an XDG checkout, run this complete, non-executing example:

```sh
uv sync --locked --extra dev --python 3.12
uv run --locked --extra dev xdg production plan --input examples/production-plan.json --output /tmp/xdg-plan.json
uv run --locked --extra dev xdg production verify-plan --input examples/production-plan.json --plan /tmp/xdg-plan.json
```

The example uses relative seconds from epoch zero; it is not a promised calendar
date. A and B share resource R1. C needs R2 and B's successful check. All three
operations have equal priority and requested due date.

| Operation | Resource | Dependency | Start | Finish |
| --- | --- | --- | ---: | ---: |
| B | R1 | None | 0 | 1 |
| A | R1 | None | 1 | 11 |
| C | R2 | B: `check_pass` | 1 | 11 |

The calculated makespan and lower bound are both 11 seconds in this fixture.
Starting A first would delay B and therefore C. The default deterministic serial
schedule generation algorithm constructs a schedule one operation at a time;
the resulting execution can be parallel. It reports its priorities and remaining
path lengths. It does not claim general optimality.

`verify-plan` runs a separate constraint checker. `valid: true` means the supplied
schedule satisfies the modeled constraints and input binding. Both
`permission_granted` and `program_completion_authorized` remain `false`.
`feasible` describes capacity and dependency feasibility, not a promise that a
requested due date is met; compare `order_completion` with each order's `due_at` and inspect `objective.weighted_tardiness`.

To see a rejected plan, deliberately overlap A with B on R1:

```sh
uv run --locked --extra dev python - <<'PY'
import json
from pathlib import Path
plan = json.loads(Path('/tmp/xdg-plan.json').read_text())
next(row for row in plan['reservations'] if row['operation_id'] == 'A').update(start=0, end=10)
Path('/tmp/xdg-overlap.json').write_text(json.dumps(plan))
PY
uv run --locked --extra dev xdg production verify-plan --input examples/production-plan.json --plan /tmp/xdg-overlap.json
```

Verification now exits with code 1 and reports `renewable capacity exceeded: R1
at 0`. Discard this invalid copy, then regenerate and verify `/tmp/xdg-plan.json`
with the first two XDG commands to obtain the valid 11-second schedule. Changing a diagram or declaring success
cannot repair the conflicting reservation.

For bounded optimization, add `--method cp-sat --solver-seconds 1` to `plan`.
The optional `optimization` dependency supplies OR-Tools; the development extra
already includes it. Solver timeout, unsupported constraints or missing solver
are reported explicitly, with independently checked fallback where available.
`UNKNOWN` is not a proof that the requested delivery is impossible.

## Describe the work and resources

The [example input](../examples/production-plan.json) is executable JSON. All
scheduling timestamps are integer UTC epoch seconds, `duration_s` is a positive
integer (or `null` when unknown), and `setup_s` is a nonnegative integer.
Intervals are half open: `[start, end)`. Unknown work is never zero-duration work. Production data has its own schema version.

| Record | What to provide |
| --- | --- |
| Order | Target, exact source and revision, scope version, required criterion IDs, priority, desired due date and known implementers. |
| Operation | Owning order, covered criteria, phase, typed predecessor events and possible execution modes. |
| Mode | Actor, exact profile, duration/setup estimate, explicit resource demands and observed eligibility. Model modes also name their qualification evidence. |
| Resource | Shared identity, finite base capacity and calendar overrides; renewable capacity, total consumable budget, or a rolling-window start quota. |
| Planning package | Required but unresolved scope, owner, investigation budget and next review time. |
| Reservation | Operation/mode, time interval, execution state and whether the reservation is frozen. |

Use the same resource ID wherever the same physical GPU, account or worker is
shared. A writer requires an exclusive capacity-one workspace resource. Two
worktrees can be separate resources; sharing one checkout under different IDs
is rejected by the local adapter. The host configuration also declares a shared
resource for each actor and minimum demands for every actual execution profile.

Every required criterion must have an operation or an explicit planning package.
An unexpanded package keeps `scope_complete: false`; it cannot disappear from a
confident forecast. Dependencies distinguish `artifact_ready`, `check_pass` and
`independent_acceptance`, so review can start from an artifact without waiting
for its own future acceptance. Review, audit and release modes exclude current
and selected future implementers for the target.

WIP limits count admitted **orders**, not worker calls. Verification, review and
rework reuse their order's token. The token is released by independently
authorized order acceptance, not by an implementation process exiting.

## Reserve and execute

```mermaid
flowchart TD
  O["Orders and unresolved scope"] --> P["Finite-capacity plan"]
  R["Resources and calendars"] --> P
  P --> V["Independent schedule checker"]
  V --> S["Atomic reservations"]
  S --> D["Dispatch authorization"]
  G["External policy and qualification"] --> D
  D --> E["Parallel execution"]
  E --> A["Independent review and acceptance"]
  E --> L["Attempts and uncertain executions"]
  A --> L
  L --> P
```

Place the production database, execution configuration, trust store and policy
outside every candidate checkout. These are host-controlled inputs. A candidate
file cannot authorize its own command by setting `eligible: true`.

1. Import a complete problem with `production import --input HOST_PROBLEM
   --database HOST_DATABASE`. Updating an existing program requires its current
   version where specified by the API. Registered work and required scope cannot
   silently be removed.
2. Read `production snapshot --program ID --database HOST_DATABASE`, then plan
   that exact snapshot. `production commit-plan --plan PLAN --program ID
   --database HOST_DATABASE --expected-version VERSION` verifies and atomically
   reserves it. Competing writers cannot both commit the same generation.
3. Configure `ProductionExecutor` or `production run` with `--config`, `--policy`
   and `--trust-dir`. Dispatch rechecks current source, policy, profile identity,
   qualification and actual resource occupancy. The run also performs bounded
   replanning; `--max-parallel` limits local processes.
4. Observe `production status`, `production health`, `production events` and
   `production attempts`. Call `production scan` from a recurring service and
   observe health from an independent watchdog. A stale or stopped scanner must
   be visible outside the worker's conversation.

The [host reference](production-reference.md) defines configuration and APIs.
The integration journey runs actual concurrent commands, signed review,
separate order acceptance and a restart. To reproduce it from a checkout:

```sh
uv run --locked --extra dev python scripts/production_journey.py /tmp/xdg-production-journey
```

Use a new destination for each run. This command tests the environment resolved
by `uv` and reports `installed_module`; the full `scripts/acceptance.py` gate also
runs it against a separately built and installed wheel. Its isolated principals and calculation
fixture demonstrate the integration; they do not qualify commercial models or
establish that an operator's long-running deployment is working.

## Read forecasts without inventing a promise

```sh
uv run --locked --extra dev xdg production forecast --input examples/production-plan.json --plan /tmp/xdg-plan.json --data examples/production-forecast-data.json --simulations 200 --seed 0 --output /tmp/xdg-forecast.json
uv run --locked --extra dev xdg production assess --input examples/production-plan.json --plan /tmp/xdg-plan.json --forecast /tmp/xdg-forecast.json --order example --due-at 12 --min-probability 0.9
```

These sample durations are illustrative assumptions. The forecast is
`conditional`, calibration is `uncalibrated`, and the commitment assessment is
`unsupported`, with exit code 1. The sample fails for three reasons: insufficient
modeled on-time probability, absent held-out calibration, and no terminal release
operation. `scope_complete: true` means registered criteria are covered;
`delivery_scope_complete: false` means delivery acceptance is still unmodeled.
Inspect `supported` and `reasons`; even supported assessment does not grant
authority. A simulation's 90th percentile is not evidence of 90% accuracy.

Forecasting reschedules the whole remaining graph under shared resources and WIP.
It preserves the nominal plan's selected modes and priority order while sampling
durations, rather than choosing a faster mode after seeing the simulated future.
Explicit shared risks can delay several operations together. Failures, timeouts,
censored runs and incomplete calibration outcomes remain represented; unknown
tails cannot silently become successful samples. A running operation needs a
supported remaining-duration estimate.

Calibration uses distinct held-out forecast/outcome pairs matched to model, data,
policy, task/profile cohort and scope. It checks issue times, source consistency,
training leakage and conservative binomial coverage bounds. A caller's
`calibrated: true` label is insufficient. Even supported assessment requires a
separate policy-authorized commitment record. Baseline commitments and explicit
superseding decisions append; later forecasts do not rewrite the original due
date. Input changes invalidate stale assessments.

## Failure and completion boundaries

An expired lease does not prove a process stopped. An ambiguous send, timeout with
unknown remote outcome, or provisional `not_found` keeps resource demand held.
Recovery reuses the durable request identity only after executor idempotence or
authoritative prevention of late execution is established. Unrelated resources
can continue. A running operation also keeps its capacity after its estimated
finish time; an estimate never releases actual occupancy.

A successful writer creates a new source boundary. Verification and acceptance
for the old source must be reopened. Source changes by a supposedly read-only
operation are failures. The local adapter is not a sandbox: operating-system
isolation and independent credentials remain deployment responsibilities.

The production ledger does not complete the development target. Existing XDG
obligations, audits, findings and the independent product completion receipt
still govern that decision. See [implementation status](implementation-status.md),
[continuity](continuity.md), and the [engineering design](design/production-scheduling.md).
