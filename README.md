# Xpotato Development Governance (XDG)

[English](README.md) | [日本語](README.ja.md)

**Model-agnostic development governance with evidence-based completion and durable continuation.**

XDG 0.2 provides reusable development rules and an optional durable local host.
It connects explicit requirements, contracts, scoped context, model qualification,
verification and independent acceptance. Quality, continuous development,
governance and delivery speed are coequal objectives.

A successful worker exit does **not** complete a target. The host retains missing
capabilities, review work and discoveries across restarts. Completion requires
current authenticated evidence for every required criterion and audit, followed
by an independent release decision bound to the exact observed source.

## Install

The verified operating environments are Linux and Windows through WSL. Python
3.10+ and Git are required. An ordinary Python consumer does not need Node;
the checks declared by each project may require additional executables.
Install from a reviewed checkout:

```sh
git clone https://github.com/Xpotato1024/xpotato-dev-governance.git
cd xpotato-dev-governance
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/xdg --root . validate
```

If Debian/Ubuntu omits `ensurepip`, install its `python3-venv` package or create
the environment with an installed `uv`: `uv venv --seed .venv`.

## Use in another project

Initialize another project with an explicit acceptance condition and an actual
check command. This never overwrites an existing `governance` directory:

```sh
/path/to/xdg/.venv/bin/xdg --root /path/to/project init \
  --project-id my-project \
  --goal 'Preserve CSV records through import and export' \
  --criterion 'Headers, Japanese text and quoted commas round trip unchanged' \
  --check-argv '["python3", "check_csv.py"]'
```

Replace `/path/to/xdg` with this checkout's absolute path and `/path/to/project`
with the target project. Provide `check_csv.py` in that project, initialize Git if
needed, and commit the initialized governance files and check. Then run:

```sh
/path/to/xdg/.venv/bin/xdg --root /path/to/project verify --stage pr
```

The initializer registers the supplied scope; it does not invent a passing
implementation or acceptance receipt. See the [standalone workflow](docs/standalone-workflow.md)
for verification results and continuation, and the [local host guide](docs/local-host.md)
for durable execution with an external policy and evidence authority.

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
| Periodic continuation and independent health checks | `host watch`, `host health` | [Operations](docs/operations.md) |
| Independent Node evidence predicates, copied with pinned provenance | `packages/xdg-core` | [Hub boundary](docs/integration-boundary.md) |

The machine-readable product inventory is [governance/development-target.json](governance/development-target.json).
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

## Develop and verify XDG

XDG's own check plans require **Node 24+ and npm**, as well as Python and Git.
The `dev` extra supplies the build backend used by its installed-wheel acceptance
check. From this checkout:

```sh
.venv/bin/python -m pip install ".[dev]"
.venv/bin/xdg --root . plan --stage local
.venv/bin/xdg --root . verify --stage local
.venv/bin/xdg --root . verify --stage pr
```

The fast local plan checks schemas, generated bindings and Python/Node behavior.
The `pr` and `release` plans additionally install a wheel into a separate consumer,
exercise an actual implementation/review/restart journey, test the packed Node
package and measure the declared performance budgets. Reports and bounded logs
are saved under `.evidence/`; they include commit, source and policy digests.
Read [AGENTS.md](AGENTS.md) before agent-assisted changes and
[CONTRIBUTING.md](CONTRIBUTING.md) for the contribution workflow. The
[documentation index](docs/README.md) links to every guide in English and Japanese.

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
retains its pinned source mapping, notices and original tests. Public source
availability does not imply publication to PyPI/npm or a Hub deployment.

## License

XDG is licensed under [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for
attribution. Hub-derived material retains its upstream license, notices and
file-level source mapping in [PROVENANCE.json](packages/xdg-core/PROVENANCE.json)
and [licenses/hub](packages/xdg-core/licenses/hub).
