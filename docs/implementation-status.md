# Check your XDG installation

[English](implementation-status.md) | [日本語](ja/implementation-status.md)

If you are integrating XDG, choose one operation and follow it from discovery to
a real decision. Use [your first project](getting-started.md) or a disposable
database (DB) for trials. See the [visual guide](visual-guide.md) for the layers.
Keep four claims separate.

1. **Implemented.** Compare the installed version, `xdg --help` and group help
   such as `xdg production --help` with this edition. In MCP (Model Context
   Protocol), `tools/list` shows only the tools enabled for this session.
2. **Configured here.** Check the actual root, database, identity and options
   against the row. A missing input means the setup is still incomplete.
3. **Observed here.** Retain the output or inspect the named record for the
   current source. A trial on sample data establishes only that trial.
4. **Enforced.** Follow the actual merge or release route. In a controlled test,
   show that stale or missing evidence blocks the update. Check alternate routes too.

## CLI and MCP operations

Use `xdg --root PATH` before a command to select a project. Read the action names
below as lookup keys. Group help lists the arguments. CLI returns JSON for most
operations. Save it if needed. Production `--output` also writes a file.

MCP names begin with `xdg_`. The seven tools without an MCP-specific condition
are available by default. [Connection settings](mcp.md) control the others.
Opening a host DB or starting MCP with a ledger can initialize SQLite even for observation. For **read-only
production reports** outside a project, use the CLI with `--program` and an
absolute `--database` path, omitting `--root` and `--output`. Ledger operations
after import use the same program and database. Keep privileged inputs outside
the checkout.

<!-- inventory -->

### Project, checks and context

| Entry | Effect | Setup | What to check | Trust boundary | Steps |
| --- | --- | --- | --- | --- | --- |
| `xdg --version` | Read installed version | Installed CLI | Compare with MCP `serverInfo.version` | Version alone says nothing about setup | [Start](getting-started.md) |
| `xdg init` | Write `governance/` and add missing `.gitignore` entries | Project ID, goal, criterion and check argv | Inspect generated files, then validate | Review commands before running them | [Start](getting-started.md) |
| `xdg validate` | Read registry | Project root | Check `status`, record count and `snapshot` | Checks consistency within the recorded scope | [Start](getting-started.md) |
| `xdg context` `xdg_context` `xdg record` `xdg_record` `xdg impact` | Read rules or impact | Paths or IDs for context, one ID for record or impact | Inspect dependencies, requested record or affected checks | Missing dependencies stay invisible | [Context](context.md) |
| `xdg packet` `xdg chunk` `xdg benchmark-context` | Build or measure context, retrieve content | Task and token limit, reference or benchmark cases respectively | Compare manifest, expected hash or token counts | Host verifies revision and authority references | [Context](context.md) |
| `xdg plan` `xdg_plan` | Read check plan | Declared stage | Inspect commands and time budget | No checks run | [Plan](standalone-workflow.md) |
| `xdg verify` `xdg_verify` | Run processes and save logs | Trusted checks and stage (CLI `--stage`). MCP needs `--allow-execution` | Check `result.json`, source digest, exits and logs under `.evidence/verification/` by default | Uses service or caller privileges. Passing grants no merge | [Checks](verification.md) |
| `xdg reconcile` `xdg_reconcile` | Compute remaining work | Target, revision and optional state | Inspect gaps and next actions | Caller observations are unauthenticated | [Work](continuity.md) |

### Contracts, signatures and permissions

| Entry | Effect | Setup | What to check | Trust boundary | Steps |
| --- | --- | --- | --- | --- | --- |
| `xdg contracts validate` `xdg contracts generate` | Validate, or write bindings (`--check` only compares) | Contract plus optional instance, or output directory | Check validation result or drift | Review requirements for missing cases | [Policy](policy-contracts.md) |
| `xdg authority init` | Create keys and trust store | External `--trust-dir`, project ID and principals | Check project, identities and roles | Keep keys outside worker control | [Policy](policy-contracts.md) |
| `xdg authority sign` | Sign and emit an envelope | Trust store, authorized `--actor` and `--payload` | Save the envelope, verify signer and expiry | Review the substance independently | [Policy](policy-contracts.md) |
| `xdg authority verify` | Authenticate a receipt | Trust store, `--envelope` and expected `--binding` for scope checks | Match actor, role, source and validity. Try a mismatched binding | Supply expectations independently of the signer | [Policy](policy-contracts.md) |
| `xdg policy-conflicts` | Analyze human rules (L0) | External policy, add trust store for principal checks | Read `diagnostic`, `principal_check` and conflict witnesses | Static analysis grants no action | [L0](l0.md) |
| `xdg norm-catalog` `xdg norms` | Propose norms or inspect coverage | Stages for proposals, external policy for inventory | Inspect gaps, compare via `--check-framework` | Host adopts norms and checks current evidence | [Norms](norms.md) |
| `xdg policy-check` | Evaluate a request | External policy, trust store, request and applicable evidence | Read `allowed` and reasons | Caller must enforce at action time | [Policy](policy-contracts.md) |

### Model routing and execution

| Entry | Effect | Setup | What to check | Trust boundary | Steps |
| --- | --- | --- | --- | --- | --- |
| `xdg route` `xdg model-candidates` | Read failure route or catalog | Detection layer and signal, or role and task class | Inspect assigned layer or candidate list | Confirm the cause and qualify candidates separately | [Routing](model-routing.md) |
| `xdg models probe` | Look up executable or contact API | Profile and any provider credentials | Read `available`, reason and expiry | An executable can lack authentication | [Profiles](model-execution.md) |
| `xdg models select` | Compute selection | Task, profiles, evaluations and availability | Inspect selected profile or rejection | Selection grants no execution rights | [Profiles](model-execution.md) |
| `xdg models run` `xdg models evaluate` | Run command or call API, possibly billable | Profile plus request or test suite | Compare response or measurements with profile digest | Control data access and cost. Fixtures cannot qualify a live service | [Profiles](model-execution.md) |

### MCP and saved host work

| Entry | Effect | Setup | What to check | Trust boundary | Steps |
| --- | --- | --- | --- | --- | --- |
| `xdg mcp` `xdg-mcp` | Start a stdio server. DB options can initialize files | Fixed project root, optional external databases | Send `initialize`, `notifications/initialized`, `tools/list` | Client and host restrict who can call which tools | [MCP](mcp.md) |
| `xdg host init` `xdg host rebase` | Register or update target in DB | External DB, target, revision and initial `--implementer` list | Check revision, snapshot and reopened work | Declare all implementers and recheck evidence after changes | [Host](local-host.md) |
| `xdg host sync` | Persist queue and scan time | Initialized target, matching trust and policy where used | Look for `reconciled` in events and updated `last_scan` | Schedule future scans externally | [Host](local-host.md) |
| `xdg host status` `xdg_host_status` `xdg host health` `xdg_host_health` | Inspect work or liveness | Target and host DB. MCP adds these with `--database` | Status shows blocked work and `last_scan`. Health reports `last_successful_scan` and `expired_leases` | Status takes a write lock then rolls back. Neither refreshes liveness | [Host](local-host.md) |
| `xdg host observations` `xdg host events` | Read stored evidence or history | Target and host DB | Compare observations with ordered events | Past records alone cannot show current validity | [Host](local-host.md) |
| `xdg host claim` `xdg host heartbeat` `xdg host finish` | Acquire, extend or finish a leased attempt in DB | Actor, then current claim, plus result for finish | Inspect claim, lease expiry and events | Stale holders cannot finish. Worker success alone cannot accept | [Host](local-host.md) |
| `xdg host finding` | Record a finding in DB | Target, actor and finding input | Inspect events and remaining work after sync | Track required findings through disposition | [Host](local-host.md) |
| `xdg host ingest` `xdg_ingest` | Verify and persist a receipt | Target, envelope, `--trust-dir` and applicable policy. MCP lists with `--database` + `--allow-execution` | Check `receipt_ingested` and recomputed state | Visibility alone supplies no verifier. Check role, independence and expiry | [MCP](mcp.md) |
| `xdg host run` `xdg host watch` | Execute bounded work, update DB | Target, trusted `--profiles` or `--routing`, grants as configured | Inspect `executed_steps`, events and target status | Arrange isolation, recurring service and independent watchdog | [Host](local-host.md) |

### Production planning, execution and acceptance

| Entry | Effect | Setup | What to check | Trust boundary | Steps |
| --- | --- | --- | --- | --- | --- |
| `xdg production plan` `xdg_production_plan` `xdg production verify-plan` `xdg_production_verify` | Compute or independently validate a schedule | Problem with resources, plus plan for validation | Check assignments and `valid`. Try a resource overlap | No capacity reserved or work dispatched | [Guide](production-scheduling.md) |
| `xdg production forecast` `xdg_production_forecast` `xdg production assess` | Simulate or assess delivery | Problem plus timing data, or plan, forecast, order, due time and probability threshold | Check calibration and `supported` | Conditional estimate only. Model the final acceptance step | [Guide](production-scheduling.md) |
| `xdg production import` | Create or update ledger | External complete problem and DB. Use current version for updates | Compare snapshot scope and version in status | Host controls scope and inputs | [Guide](production-scheduling.md) |
| `xdg production commit-plan` | Atomically reserve capacity | Plan for the exact snapshot, `--expected-version` | Match `plan_id` and reservations in status | Dispatch requires fresh authorization | [Guide](production-scheduling.md) |
| `xdg production run` | Replan, start processes and record attempts | Resources, `--config`, `--policy`, `--trust-dir` | Match attempts to events and actual outputs. Check overlap for parallelism | Requires qualified executors. Check for pending work after the run | [Guide](production-scheduling.md) |
| `xdg production status` `xdg_production_status` `xdg production health` `xdg_production_health` | Observe backlog and health | Existing ledger and program. MCP needs `--production-database` | Inspect `reservations`, `last_scan`, `healthy` and uncertain attempts | Observe from an independent watchdog. Reads do not advance scans | [Ledger](production-reference.md) |
| `xdg production snapshot` `xdg production plans` `xdg production basis` | Read current graph, plan history or retained inputs | Existing program, committed plan for basis | Match stored inputs and plan to intended version | A later snapshot can differ from the forecast basis | [Ledger](production-reference.md) |
| `xdg production events` `xdg production attempts` `xdg production outbox` | Read execution and send history | Existing program | Match attempts and pending sends to events across restart | Confirm ambiguous sends with executor before retry | [Ledger](production-reference.md) |
| `xdg production metrics` `xdg production forecasts` `xdg production commitments` | Read measurements, estimates and commitments | Existing program | Compare measurement window and saved records | Check actual delivery separately | [Ledger](production-reference.md) |
| `xdg production scan` | Reconcile ledger and update scan time | Program and recurring scheduler | Inspect `last_scan` and overdue work | Test that stopping the scheduler triggers an alert | [Ledger](production-reference.md) |
| `xdg production recover` | Update attempt or quarantine it | `--attempt`, current `--fence` and external observation | Check returned `action`, holds and attempts before resuming | Only trusted facts can resolve uncertain execution | [Ledger](production-reference.md) |
| `xdg production record-forecast` `xdg production commitment` | Append forecast or authorized promise | Forecast for recording. Commitment needs order, proof, policy and trust | Match stored IDs and digests to plan and decision | Only an authorized commitment binds delivery | [Ledger](production-reference.md) |
| `xdg production accept-order` | Accept an order and release work in progress | Current independent evidence and separate `release_authority` receipt in `--input`, order, policy and trust | Check `accepted`, order ID and timestamp in the ledger | Order acceptance grants neither product completion nor merge | [Ledger](production-reference.md) |

<!-- /inventory -->

## What to check at the merge boundary

The [publication controller](l0.md) needs a trusted host to recheck the base,
head, tested merge, changed paths, current CI, grants and independent receipts.
Require the tested candidate on the actual update path. Verify the resulting
parents and tree, and enforce repository rules against bypass. A successful
`xdg verify` run supplies evidence only. The [scheduled workflow](../.github/workflows/reconcile.yml)
does structural reconciliation and checks. It provides neither a live scheduler
nor an independent watchdog. See [host responsibilities](integration-boundary.md).

[Norms](norms.md) marked mandatory in the trusted inventory can block an action
if unmapped or missing current evidence. Match the receipt to the source, norm,
action, scope, implementers and languages. For a guide, independent readers
must also complete the published first task and interpret the result.

## Evidence needed for an accepted deployment

1. Acceptance evidence bound to the current source for every mandatory requirement,
   including independent execution and interpretation of the published guide.
2. Configured implementation, review and release identities with the necessary
   grants, separation of duties and retrievable evidence artifacts.
3. Observed scheduling and restart against the real durable target, including an
   independent check that detects a stopped scheduler and confirms recovery.
4. Measured qualification for each model, harness and task family used when model
   execution is enabled.
5. Recorded dispositions for required findings, and an independent completion
   receipt for the current observations. Production planning also needs configured
   resources, acceptance operations and evidence from the deployment where it runs.

[Operations](operations.md) explains the services an operator must run.
[Continuity and completion](continuity.md) explains how new findings or stale
evidence reopen work. Maintainers can inspect XDG's own
[acceptance map](maintainers/development-acceptance.md) and
[archived audit observations](maintainers/development-audit-2026-12-10.md).
