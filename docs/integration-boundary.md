# Add XDG to an existing development workflow

[English](integration-boundary.md) | [日本語](ja/integration-boundary.md)

Use this page when a CLI, CI job, editor integration or task service needs XDG's
checks without replacing its existing workflow. XDG is independently installable;
it does not need another project's service, source checkout or credentials.
If you only want to try a declared check, start with [getting started](getting-started.md).

## Choose the smallest integration that does the job

| What you need | Interface | What you supply |
| --- | --- | --- |
| Run the project's recorded checks and keep results | `xdg plan`, `xdg verify` | The project checkout, governance files and executables named in its check plan. |
| Give an assistant read access to requirements and plans | `xdg-mcp` | An MCP client and a fixed project root. Execution is a separate opt-in. |
| Use contract, context or completion assessment in your own program | Python library or CLI JSON output | Project data and observations that match the current source and rules. |
| Evaluate evidence snapshots or assignment recommendations in Node | `@xpotato/xdg-core` | Data in the package's documented input shape. The functions do not execute work. |
| Retain unfinished work and resume after process exit | Optional `xdg host` | A host-owned database, external permissions, verification identities and executable profiles. |

The Python and Node packages cover different functions. An ordinary Python
consumer does not need Node. A consumer of the Node evaluators does not need the
Python host or its SQLite database. Developing XDG itself uses both runtimes to
verify both packages.

See [MCP](mcp.md), the [Node package README](../packages/xdg-core/README.md),
[local host](local-host.md) and [model execution](model-execution.md) for the chosen
interface. Pin the package revision or built artifact used by the integrating
application and verify changes before upgrading it.

## Import XDG from Python

The CLI installation with `uv tool install` keeps XDG in its own environment.
For Python API examples or imports in your application, add XDG to that
application's environment. From an existing
[uv project](https://docs.astral.sh/uv/guides/projects/), run:

```sh
uv add git+https://github.com/Xpotato1024/xpotato-dev-governance.git
uv run python -c "import devgov; print(devgov.__file__)"
```

The printed path should be inside the application's environment. Commit the
application's `uv.lock` to record the resolved Git commit and dependency versions,
and run its integration scripts with `uv run python`. This installs the Python
library from Git; it does not require a PyPI release.

![The Python host uses a registry and external trust callbacks; the optional qualified profile resolver supplies a selection to the host before a separate process executes the provider call.](images/dependencies-en.svg)

If you choose the Python host, these are its object and callback connections.
The Node package is a separate interface and is not shown. Arrows do not indicate
class inheritance; the local host remains optional for evaluation-only consumers.

## Decide which system owns each operation

A **host** is the process that stores work and runs authorized operations. It may
be XDG's supplied local host or an application that you already operate. Pure
XDG evaluators take data and return an assessment; they do not secretly create a
queue, start an agent or merge a pull request.

| Responsibility | XDG evaluation | Host or integrating application |
| --- | --- | --- |
| Requirements and rules | Interpret contracts, decisions and applicable context. | Supply and govern the project's records. |
| Evidence | Check structure, source/version bindings and configured trust requirements. | Obtain results, establish their origin and retain artifacts. |
| Assignment | Assess constraints, conflicts and model qualification. | Provide identities, permissions, live capacity and actual assignment. |
| Continuation | Identify required gaps and propose the next bounded actions. | Store unfinished work, claim it atomically, execute and schedule another scan. |
| Delivery | Assess required development conditions. | Authorize and perform merge, release or deployment. |
| Operations | Expose explicit state and health results. | Supply OS isolation, monitoring, notifications and recovery. |

The optional local host implements many of the operations in the right column
on one machine. Its accepted evidence is checked through the configured external
policy and evidence authority. A mechanical `verify` result remains a local
observation until a trusted process evaluates and accepts it.

## Keep authority outside the candidate being checked

Caller-supplied data is not proof of its origin. A function that says a snapshot
is eligible for review does not grant merge or execution permission. Bind evidence
to the observed source and current policy, authenticate the responsible reviewer,
and invalidate old acceptance after relevant changes.

If an existing service already owns work queues and identities, retain those
systems and connect only the interfaces it needs. It need not adopt the local
host. When changing an integration, compare old and new behavior using the same
inputs, verify the new artifact, then remove replaced code in the consuming
application's own change. Do not synchronize two evolving implementations in
both directions automatically.

The source history of imported Node evaluators is recorded separately for
maintainers in [code origins](maintainers/code-origins.md). It does not add a
runtime dependency or require knowledge of that history to use the package.
