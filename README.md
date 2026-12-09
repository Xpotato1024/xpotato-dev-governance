# Xpotato Development Governance (XDG)

XDG 0.2 provides reusable development rules and an optional durable local host.
It connects explicit requirements, contracts, scoped context, model qualification,
verification and independent acceptance. Quality, continuous development,
governance and delivery speed are coequal objectives.

A successful worker exit does **not** complete a target. The host retains missing
capabilities, review work and discoveries across restarts. Completion requires
current authenticated evidence for every required criterion and audit, followed
by an independent release decision bound to the exact observed source.

## Install and use

Linux or Windows through WSL, Python 3.10+ and Git are required. Node 24+ and npm
are needed for developing XDG's independent Node reference package, not for an
ordinary Python consumer. Install from a reviewed checkout:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install ".[dev]"
.venv/bin/xdg --root . validate
.venv/bin/xdg --root . plan --stage local
.venv/bin/xdg --root . verify --stage local
```

If Debian/Ubuntu omits `ensurepip`, install its `python3-venv` package or create
the environment with an installed `uv`: `uv venv --seed .venv`.
The `dev` extra supplies the build backend used by XDG's installed-wheel acceptance
check; ordinary consumers need only the base package.

The fast local plan checks schemas, generated bindings and Python/Node behavior.
The `pr` and `release` plans additionally install a wheel into a separate consumer,
exercise an actual implementation/review/restart journey, test the packed Node
package and measure the declared performance budgets. Reports and bounded logs
are saved under `.evidence/`; they include commit, source and policy digests.

Initialize another project with an explicit acceptance condition and an actual
check command. This never overwrites an existing `governance` directory:

```sh
/path/to/xdg/.venv/bin/xdg --root /path/to/project init \
  --project-id my-project \
  --goal 'Preserve CSV records through import and export' \
  --criterion 'Headers, Japanese text and quoted commas round trip unchanged' \
  --check-argv '["python3", "check_csv.py"]'
```

Commit the initialized project and its check, then run `xdg --root /path/to/project
verify --stage pr`. The initializer registers the supplied scope; it does not
invent a passing implementation or acceptance receipt.

## Capabilities

| Area | Working entry point | Details |
| --- | --- | --- |
| Typed contracts, units, derived constraints, generated TypeScript/schema | `xdg contracts` | [Contracts and policy](docs/policy-contracts.md) |
| Active record graph, dependency closure, exact token packets, hash retrieval | `xdg context`, `packet`, `chunk`, `benchmark-context` | [Context](docs/context.md) |
| External policy, scoped grants, protected changes, signed evidence and bounded waivers | `xdg authority`, `policy-check` | [Contracts and policy](docs/policy-contracts.md) |
| Executed checks, stage budgets, source mutation detection and retained logs | `xdg plan`, `verify` | [Verification](docs/verification.md) |
| Durable claims, leases, fencing, retries, incidents, independent completion | `xdg host` | [Local host](docs/local-host.md) |
| Workload tiers, task-specific qualification and qualified fallbacks | `xdg models`, `host --routing` | [Qualified host](docs/qualified-host.md) |
| CLI, existing authenticated command tools and local/remote compatible APIs | `xdg models run` | [Model execution](docs/model-execution.md) |
| MCP stdio for fixed-root governance tools | `xdg-mcp --root /path/to/project` | [MCP](docs/mcp.md) |
| Periodic continuation and independent health checks | `host watch`, `host health` | [Operation](docs/operations.md) |
| Independent Node evidence predicates, copied with pinned provenance | `packages/xdg-core` | [Hub boundary](docs/integration-boundary.md) |

The machine-readable product inventory is `governance/development-target.json`.
Its evidence requirements are checked in; acceptance itself lives in authenticated
runtime observations. See the [development acceptance matrix](docs/development-acceptance.md)
and [performance procedure](docs/performance.md).

## Roles, speed and acceptable incompleteness

Roles and workload classes are separate. Sol/Neon/Opus are candidate upper workers;
Terra/Sonnet/Hydrogen, suitable local deployments and DeepSeek can handle qualified
bounded work; Luna/Haiku are candidates for tightly specified semantic work.
Known deterministic work uses D0 tools directly. Carbon is also a candidate for
difficult long-horizon reasoning. These are discovery categories, not measured
project qualifications or authority grants. [Model routing](docs/model-routing.md)
records the primary sources and evaluation boundary.

The policy permits scoped, expiring deferrals within a cumulative debt budget.
Mandatory checks and independent acceptance cannot be waived. Run budgets pause
execution with durable pending work; they never turn missing work into completion.
See [velocity](docs/velocity.md) and [continuity](docs/continuity.md).

## Deployment boundary

The local host executes trusted commands as its OS user. Separate principal keys
and candidate paths provide an explicit local trust boundary, **not** isolation
against hostile code running as the same user. An adversarial deployment supplies
separate accounts/containers or an external verification service. Named provider
accounts, actual model evaluations and host-selected policy are configuration
inputs; credentials are never bundled. Text API output is an artifact for review;
a coding CLI or another explicit harness applies changes.

Hub can depend on XDG. XDG does not require Hub's checkout, service, credentials or
runtime. Hub migration is independent of this release; the imported Node code
retains its pinned source mapping, notices and original tests. No package registry
publication or Hub deployment is implied by merging this repository.
