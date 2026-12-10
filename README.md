# Xpotato Development Governance (XDG)

[English](README.md) | [日本語](README.ja.md)

XDG is a Python toolkit for developers using AI coding tools. It records project
requirements, runs declared checks, and saves results tied to the checked source.
An optional local controller stores unfinished work and coordinates execution
and independent review across runs.

## Features

- Record goals, acceptance criteria and project rules in `governance/`.
- Run check plans and save JSON reports, command logs and source fingerprints.
- Retrieve requirements and rules relevant to a file or task through the CLI or MCP.
- Persist pending work, run authorized commands and manage bounded retries with the optional local controller.

## Installation

Use Linux or Windows through WSL, with Bash, Git and
[uv](https://docs.astral.sh/uv/getting-started/installation/). uv manages XDG's
Python environment and downloads Python 3.12 if needed. Installation needs
internet access; the example below needs no model account or Node.js.

Install from this repository:

```sh
uv tool install --python 3.12 git+https://github.com/Xpotato1024/xpotato-dev-governance.git
export PATH="$(uv tool dir --bin):$PATH"
xdg --help
```

`xdg` and `xdg-mcp` are now available in this terminal, including after changing
directories. Run `uv tool update-shell` to make the tool directory available in
new terminals. For installation troubleshooting, see
[Your first project](docs/getting-started.md).

## Quick start

Run these commands in the same Bash terminal. They create a temporary Git project
with an addition function and a check that `add(2, 3)` returns `5`.

```sh
xdg_example_dir="$(mktemp -d)"
cd "$xdg_example_dir"
git init -q

cat > calculator.py <<'PY'
def add(a, b):
    return a + b
PY

cat > check_add.py <<'PY'
from calculator import add
assert add(2, 3) == 5
PY

xdg --root . init \
  --project-id addition-example \
  --goal 'Add two numbers' \
  --criterion 'add(2, 3) returns 5' \
  --check-argv '["{python}", "check_add.py"]'

git add calculator.py check_add.py .gitignore governance
git -c user.name="XDG Example" -c user.email="xdg-example@example.invalid" \
  commit -qm "Register addition check"

xdg --root . validate
xdg --root . plan --stage local
xdg --root . verify --stage local
```

`init` creates `governance/`; the commit records the example's initial source.
`init`'s message about an external host refers to the optional controller described
below. You can run this check without configuring a host.
`validate` checks the configuration, and `plan` lists the command without running
it. `verify` substitutes XDG's Python interpreter for `{python}`, runs
`check_add.py`, and returns a JSON report containing
`"status":"pass"` and `"program_completion_authorized":false`. Reports and command
logs are saved under `.evidence/verification/` in the example project.

This example checks only `add(2, 3)`. Choose checks that cover your project's
requirements; product completion also requires independent acceptance. For a
walkthrough of a failing check, an implementation repair and a successful rerun,
follow [Your first project](docs/getting-started.md).

To use an existing Git project, run `init` from its root with that project's ID,
goal, criterion and check command, then commit the generated configuration before
running `verify`. `init` refuses to replace an existing `governance/` directory.

## Automated execution

The optional controller needs a database outside the project checkout, permission
rules, execution commands or model profiles, and trusted review evidence.
Unattended continuation also needs scheduling; installation starts no agents.
See [Local controller](docs/local-host.md) and [Operations](docs/operations.md).

Commands run with the controller's OS-user permissions. Supply a separate
account, container or external execution service when isolation is required;
the controller itself does not provide isolation.

## Documentation

| Task | Guide |
| --- | --- |
| Run checks in an initialized project | [Standalone workflow](docs/standalone-workflow.md) |
| Understand goals, evidence and acceptance | [Concepts](docs/concepts.md) · [Visual guide](docs/visual-guide.md) |
| Check implementation and operating evidence | [Implementation status](docs/implementation-status.md) |
| Connect a coding command or model API | [Model execution](docs/model-execution.md) |
| Connect an AI client or integrate an existing tool | [MCP](docs/mcp.md) · [Embedding XDG](docs/integration-boundary.md) |
| Use the separate Node evaluators | [Node package](packages/xdg-core/README.md) |

See the [documentation index](docs/README.md) for all user, operator and API guides.

## Development

See [Contributing](CONTRIBUTING.md) for environment setup, issue reporting and the
required verification plan. Developing XDG itself requires Node.js 24+ and npm in
addition to Python and Git.

## License

XDG uses [Apache License 2.0](LICENSE). Attribution and the origins of imported
code are recorded in [NOTICE](NOTICE) and
[PROVENANCE.json](packages/xdg-core/PROVENANCE.json).
