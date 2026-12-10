# Production host and data reference

[English](production-reference.md) | [日本語](ja/production-reference.md)

This reference is for operators connecting an executor to XDG. Start with the
[worked schedule](production-scheduling.md) before configuring dispatch. The
public Python modules are [schema](../devgov/production_schema.py),
[scheduler](../devgov/scheduling.py), [independent verifier](../devgov/schedule_verify.py),
[store](../devgov/production.py), [host adapter](../devgov/production_host.py) and
[forecast](../devgov/forecast.py). Configuration files are trusted host inputs,
not candidate-controlled instructions.

## Local execution configuration

`ProductionExecutor(registry, database, config_path, policy_path, trust_dir)`
uses the existing `PolicyEngine` and `EvidenceAuthority`. All four host paths
must be outside every configured candidate checkout. The database uses SQLite
transactions and supports multiple local connections; it is not a distributed
database or a recommendation to place a WAL database on network storage.

Within one database, a target belongs to one program; put its orders together
there. The host persists a one-to-one mapping between target ID, canonical
checkout path and workspace resource, including across separate configurations.
Aliases or reassignment are rejected before dispatch. Distinct targets may
share account/GPU resources across programs. Use distinct worktrees and targets
for isolated edits; a second program cannot silently own the same checkout.

| Configuration field | Meaning |
| --- | --- |
| `schema_version` | Integer `1`. |
| `targets` | Target ID to `{root, workspace_resource}`. Roots are actual Git worktrees with initialized XDG governance. |
| `actor_resources` | Actor ID to one finite shared resource ID. A profile must reserve that resource. |
| `profiles` | Exact profile ID to the configuration below. The scheduler cannot replace the identity after reservation. |

| Profile field | Meaning |
| --- | --- |
| `kind`, `actor` | `machine` or `model`, and configured principal. Must match the reserved mode. |
| `minimum_demands` | Minimum quantity of each actual resource; includes actor capacity and any shared account/GPU. |
| `writes` | Whether source mutation is authorized. Must match the reserved mode; writers also reserve their actual workspace. |
| `paths`, `record_ids` | Nonempty scoped paths and canonical governance records for policy evaluation. |
| `timeout_s` | Positive bounded execution timeout, at most 86,400 seconds; the enclosing run can shorten it. |
| `argv` | Machine command argument array. `{python}` and `{task_file}` are substituted without a shell. |
| `observed_events` | For a trusted machine command, zero exit may establish `artifact_ready` or `check_pass` on an unchanged source. It cannot establish independent acceptance. |
| `qualification_resource` | Optional dedicated renewable resource enforcing the selected model profile's concurrency limit; otherwise its actor resource is used. |
| `external_effects` | If `true`, the generic command adapter retains uncertain occupancy even after local exit; authoritative external recovery requires a custom trusted observation. |
| `routing_path` | For models, external configuration consumed by `QualifiedProfileResolver`. Actual evaluation/profile/actor must equal the reservation. |
| `stage`, `risk_profile` | Policy stage and risk profile; default `local` and `standard`. |
| `gate_receipts`, `approvals`, `unresolved_conditions` | Existing policy inputs; protected changes and mandatory gates remain enforced. |

Every dispatch checks actual source/revision, registry snapshot, current principal
and policy grants. A model additionally requires exact-profile evaluation and
fresh availability. A fallback that changes actor, model/account or resource
requires a new plan and claim. Ordinary command timeouts do not demonstrate that
a remote provider stopped; executor adapters must preserve unknown external
outcomes. The local process-group reference is diagnostic, not sufficient proof
that every external effect has ended.

Source-writing success is recorded through `finish` with `source_after` and an
authenticated `artifact_ready`. The trusted adapter observes both source states.
The store rebinds affected targets and reopens old source-bound checks and
acceptance. Previously completed implementation artifacts retain their original
source and evidence through an explicit observed transition chain; this records
causal readiness, not correctness of the final source. Gate evidence never uses
that exception. Nonwriters cannot promote a changed source. Isolated worktrees need
an explicit integration operation and fresh verification of the integrated
source. The built-in adapter maps one root/workspace per target; use distinct
worktree targets plus a declared integration target, or supply a custom source
adapter. It does not create worktrees automatically. No full-source review is
valid before a later planned write.

## Durable API

Open `ProductionStore(path)` with a context manager. Public methods return JSON
objects/lists. Every mutation is a transaction; callbacks belong to the trusted
host and must not be supplied by a worker. A **claim** is the recorded right to
start one attempt with reserved resources. A **fence** is an incrementing token
that rejects updates from an older holder. The **outbox** is the durable record
of a pending external send, created before that send occurs.

| Method | Contract |
| --- | --- |
| `import_problem(problem, expected_version=...)` | Register or update complete authorized scope. Work cannot disappear; source/policy changes invalidate evidence. |
| `snapshot(program_id)`, `version(program_id)` | Complete graph and live holds, plus the version required for compare-and-swap. UI pagination must not reduce this inventory. |
| `commit_plan(program_id, plan, expected_version=...)` | Independently verify exact input and atomically reserve capacity. Plan content and original input are retained. |
| `planning_basis(program_id)` | Read the exact retained input and plan used for forecasting. A later snapshot is a different input. |
| `claim(..., now, lease_s, request_id, authorize)` | Check typed readiness, actual resources, WIP, independence and external authorization; persist attempt/fence/outbox before send. |
| `mark_dispatched`, `acknowledge`, `heartbeat` | Preserve send identity, executor reference and lease. New sends must remain source/policy qualified. |
| `finish(..., outcome, events, verify_evidence)` | Append actual result and authenticate declared typed events. `execution_stopped: false` retains uncertain capacity. |
| `recover_execution(..., fence, observation, authorize=...)` | Reattach, finish from trusted evidence, or quarantine. A new send also needs fresh authorization. |
| `release_reservations(..., reason, authorize)` | Explicit recovery for unstarted frozen reservations; live holds cannot be released. All selected releases succeed or roll back together. |
| `retry_operation(..., authorize, reason)` | Explicitly authorize another attempt after a known stop; failed attempts remain in history. |
| `accept_order(..., evidence, verify_evidence)` | Require all current events, full independent criterion coverage and a separate independent `release_authority` statement. Release WIP; do not complete the product. |
| `record_forecast`, `record_commitment` | Append immutable history. Commitments require current plan version, supported assessment and a bound authorizer. |
| `scan`, `status`, `health`, `events`, `attempts`, `outbox`, `metrics` | Reconcile the full ledger and observe missed work, ambiguous execution and scanner liveness. |

`authorize(operation, mode, bindings)` must return an explicit allowed decision.
`verify_evidence(event, evidence, bindings)` returns
`{valid, actor, roles, expires_at}` from actual authentication. `expires_at`, when the
verified receipt expires, is an integer epoch supplied by the verifier; expiry
reopens affected work. Event evidence contains
`source_sha256`, `evidence_ref` and integer `observed_at`. Independent acceptance
requires the reserved independent actor; order acceptance requires a release
authority outside the target's implementation identities. Unknown identities
are not evidence of independence.

Outcome statuses are `succeeded`, `failed`, `timed_out`, `rejected` and
`cancelled`. An authoritative `execution_stopped` boolean is always required.
Status alone cannot release resources. Every recovery observation requires the
observed attempt generation as `fence` (CLI `recover --fence`). An authorized
resubmission increments that fence and clears the prior executor identity;
late callbacks from the previous generation are rejected. Reattaching to the
same execution keeps its generation. The local adapter's task file contains
the operation, mode, bound claim and authorization request; it does not contain
trust keys. Its stdout may contain a signed `receipt`; ordinary text is a log.

For review, a receipt uses the existing `obligation` evidence kind, operation ID,
`production_event: independent_acceptance`, scope version, exact source, revision,
target and policy snapshot. A release operation uses `completion` and
`release_authority`. The order receipt uses `completion`, the order ID and
`production_event: order_acceptance`. This scoped production statement does not
replace the development target's independent completion receipt.

## Forecast data and commitment basis

`forecast_completion(problem, data, simulations=200, seed=0, method="sgs", plan=None)`
retains the full data snapshot and provenance. Keep the exact problem used to
build the plan. After reserving it, use `production basis` to retrieve its original
input; do not combine a forecast from a later snapshot with an older plan.
Pass the retained plan as `plan` (CLI `forecast --plan`) when forecasting a
committed or CP-SAT schedule. The complete verified baseline, selected modes,
priority and start floors are retained; a forecast for another plan cannot
support this commitment. Assessment replays the bounded simulation from the
retained input, data and seed to check computed samples, not just a digest.

| Data collection | Required content |
| --- | --- |
| `observations` | ID, estimate key, task family, exact profile, scope class, duration, outcome, observation time and evidence reference. Known failed-run recovery can provide `recovery_s`. |
| `scenarios` | Estimate key, positive duration samples and evidence reference. These remain assumptions, not calibrated observations. |
| `shared_risks` | Risk ID, probability, affected operations and shared delay; outage scenarios specify resources and an unavailable interval. |
| `residuals` | Operation, elapsed time, source, observation time and supported remaining-duration samples. |
| `calibration_records` | Distinct held-out forecast/outcome identities; issue and observation times; model/data/policy/cohort; source/scope before and after; training IDs/cutoff; quantiles and outcome evidence. Unfinished outcomes remain accounted for. |

For a delivery commitment, an order's `acceptance_operation_id` must identify a
release operation covering all required criteria, producing independent
acceptance, and following all remaining order work. Otherwise the forecast can
describe the registered graph, but cannot support a delivery promise. Schedule
any human review or release latency as finite-capacity work. Finishing that
explicit terminal operation atomically accepts the order only after its signed
release event and all required current evidence have been verified.

Calibration requires at least 20 distinct eligible outcomes and conservative
one-sided 95% binomial bounds. Twenty samples alone do not qualify a 90% promise.
Matching evidence, sufficient observed coverage, a supported simulation
distribution and a current plan must all hold. The statistical interpretation
assumes representative, independently observed outcomes; dataset provenance and
real deployment calibration remain operator responsibilities.

A commitment names an immutable ID, order, plan, forecast, scope/revision/source,
policy snapshot, due date, probability threshold, risk rule and authorizer.
Changes explicitly reference the prior commitment with `supersedes`. Updating
capacity, scope or state invalidates the planning generation; produce a current
forecast before adopting a new promise. Adoption uses the actual clock and rejects
backdated records and already-past due dates. If time has advanced since planning,
all remaining work must still be pending, with future reserved starts and valid
evidence; running work, released unfinished orders or missed starts require a
new plan and forecast. Set explicit future `not_before` times to leave room for
planning and forecasting before the first start. Successful adoption advances
the ledger clock; replaying an existing immutable ID only returns its history.
Latest authorized commitments
influence planning while the original baseline remains in history.

## Service and monitoring boundary

Check the installed CLI with `xdg --version`. From any directory, give the
absolute path of an existing external ledger as `DATABASE` and its program ID as `PROGRAM`.

```sh
xdg production status --program "$PROGRAM" --database "$DATABASE" --pretty
xdg production health --program "$PROGRAM" --database "$DATABASE"
```

The same read-only access works for `snapshot`, `events`, `attempts`, `plans`,
`basis`, `forecasts`, `commitments`, `metrics` and `outbox`. A report exits 0
on success. For `health`, exit 1 means the watchdog found a problem. Exit 2
means the observation failed, for example a missing ledger or unknown program.
Keep SQLite's live WAL files accessible. Reports never initialize the ledger.

Relative or default database paths, `--output` and updates such as `scan`
require a project. For these or older versions, use
`xdg --root /path/to/project production status --program "$PROGRAM" --database "$DATABASE"`.
Keep the ledger outside the checkout. Monitoring grants no execution rights.

`production run` admits bounded work and waits for its bounded local workers.
`waiting` and `paused_budget` are operational states, never completion. Use an
OS service or your controller to invoke it again; `scan` alone does not execute
work. `health` does not update the successful-scan timestamp, so an independent
watchdog can detect a stopped scanner. Configure alerts outside this process.

The store preserves every attempt, actual resource charge and original due date.
Metrics count accepted orders as throughput, distinguish order-to-acceptance
from admission-to-acceptance, and report rework/failed attempts separately.
Splitting a task does not manufacture delivered products. See
[operations](operations.md) for the surrounding trusted-host responsibilities.
