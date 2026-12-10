# Xpotato Development Governance (XDG)

[English](README.md) | [日本語](README.ja.md)

**Keep the goal, unfinished work and verification results together when developing software with AI.**

An AI can finish its assigned task while the product still lacks required behavior.
XDG helps you describe what must work, run the checks that demonstrate it, and keep
unaccepted work visible after an agent or a development session ends.

For example, a CSV exporter may handle ordinary text but damage a field containing
a comma. XDG can run a check for that requirement and retain its failure and logs.
When you configure its execution controller, the work also remains pending until
the required checks and independent review are accepted.

![Development loop: define the goal, implement, verify, review and either continue or accept delivery](docs/images/development-loop-en.svg)

XDG 0.2 is an installable Python package with command-line tools. You choose the
requirements, check commands, reviewers and execution tools. It works as an
independent project and can be used with your existing editor or AI coding tools.

## Try it on a small project

Follow **[Your first project](docs/getting-started.md)**. The guide creates a
temporary CSV project, runs a check that fails, repairs the exporter, and runs the
same check successfully. It includes every source file and command you need.

Use Linux or Windows through WSL, with Python 3.10+ and Git. Installation needs
internet access to obtain the source and Python dependencies. The example uses
standard Python and does not need a model account or Node.js.

## Choose how much to use

| Your next task | Use XDG for | Start here |
| --- | --- | --- |
| Check a project you or an AI are editing | Register a goal and its check commands; keep results tied to the checked source | [First project](docs/getting-started.md) |
| Continue work across runs | Save pending work, run authorized commands, retry within limits and wait for independent acceptance | [Local controller](docs/local-host.md) |
| Connect an AI client or an existing development tool | Retrieve relevant requirements and call XDG through MCP, Python or the separate Node package | [Embedding XDG](docs/integration-boundary.md) |

You can start with verification alone. Automated execution needs additional setup:
the controller's saved state, permission rules, execution commands or model profiles,
and a way to obtain independent review. Installing XDG does not configure those
accounts or start background agents.

## What does a successful check mean?

It means the registered commands passed against the recorded source. You still
need to decide whether those checks cover the actual goal. The execution
controller requires separate acceptance evidence before closing a configured
development target; a worker's exit code or a time limit cannot close it.

The same approach keeps optional improvements bounded. A permitted postponement
records its scope and review date, while unmet required behavior remains open.
See [How the pieces fit together](docs/concepts.md) for these terms and decisions.

## Where to go next

- [Visual guide](docs/visual-guide.md): see the development layers, responsibilities, model classes and dependency direction.
- [Documentation](docs/README.md): reading paths for users, operators, integrators and contributors.
- [Model execution](docs/model-execution.md): connect a coding command or a compatible API.
- [Contributing](CONTRIBUTING.md): develop and verify XDG itself; its full checks also require Node.js 24+ and npm.

The supplied local controller runs commands with its OS user's permissions.
Deploy untrusted code with a separate account, container or external execution
service as appropriate. The controller alone is not an isolation boundary.

## License

XDG uses [Apache License 2.0](LICENSE). Attribution and the origins of imported
code are recorded in [NOTICE](NOTICE) and
[PROVENANCE.json](packages/xdg-core/PROVENANCE.json).
