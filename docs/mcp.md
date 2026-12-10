# MCP stdio integration

[English](mcp.md) | [日本語](ja/mcp.md)

Install XDG, then configure an MCP-capable client with the absolute executable and
project directory:

```json
{
  "mcpServers": {
    "xdg": {
      "command": "/path/to/xdg/.venv/bin/xdg-mcp",
      "args": ["--root", "/path/to/project"]
    }
  }
}
```

The server implements the MCP 2025-06-18 stdio lifecycle and tools protocol using
newline-delimited JSON-RPC. It negotiates initialize, accepts the initialized
notification, answers ping and tools/list, validates tool arguments and returns
text plus structured results. Only protocol JSON is written to stdout. Requests
are bounded; duplicate JSON keys, nonfinite values, unknown tools and unexpected
arguments fail rather than broadening a tool's scope.

Default tools expose scoped context, record lookup, check planning and structural
reconciliation. Supplying `--database` adds read-only durable host status/health.
For an initialized target with authenticated observations, supply the same
external trust store and policy used by the host controller:

```sh
xdg-mcp --root /path/to/project \
  --database /path/to/control/state.sqlite3 \
  --trust-dir /path/to/control/trust \
  --policy /path/to/control/policy.json
```

`--policy` requires both `--database` and `--trust-dir`. Its resolved file must
be outside the candidate checkout. The server connects the policy engine's
action and deferral callbacks, so a valid signed waiver retains the same
governed state through MCP as through the CLI. Persisted deferrals without a
configured policy fail with an explicit error; reading them does not silently
discard their debt or acceptance.

`--allow-execution` explicitly enables the project's declared verification plan;
with an external `--trust-dir` and database it also enables signed receipt ingest.
No MCP tool creates signing keys, signs acceptance, selects a new arbitrary root
or accepts a shell command. The host decides which tools its client can call.

A read-only reconciliation response does not authorize completion. A signed
receipt must still match the active target, source, policy, independent principal
and expiry. A client saying "done" has no special protocol effect.

Long-lived sessions check the current registry and external policy before each
host status, health or ingest operation. A changed registry requires an explicit
target rebase and session restart. A changed external policy requires a session
restart to load its current grants and debt budget, including when its registry
snapshot field stayed the same. Record, context and planning reads remain
available. Trust principal revocations are reread by the evidence verifier.

The installed acceptance journey launches the separate `xdg-mcp` executable and
performs initialize plus tools/list, while `tests/test_mcp.py` exercises actual
subprocess calls, execution opt-in, validation and protocol failures.
It also completes a real Git fixture with signed review, audit, completion and a
scoped governance waiver, then reads that state in a separate MCP process and
verifies that a policy change is rejected during the same live session.

Protocol sources:
[stdio transport](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports),
[lifecycle](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle),
[tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools).
