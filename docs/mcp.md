# Use XDG from an MCP client

[English](mcp.md) | [日本語](ja/mcp.md)

MCP (Model Context Protocol) lets a compatible AI client call a tool provided by
another process. XDG's MCP server lets that client read project rules, plan checks
and inspect unfinished work. It does not supply an autonomous agent or a model
account.

This guide is for someone configuring an MCP client. First install XDG and
initialize your project with [getting started](getting-started.md). Confirm that
`xdg --root /path/to/project validate` succeeds. Find the installed server with
`command -v xdg-mcp`; with a uv tool installation, it is in the directory printed
by `uv tool dir --bin`. The configuration below uses placeholders: replace the
command with that absolute path, replace the project path, and adapt the
surrounding configuration to your client's format.

## Connect the client and request a plan

The following is a common `mcpServers` configuration shape:

```json
{
  "mcpServers": {
    "xdg": {
      "command": "/absolute/path/to/xdg-mcp",
      "args": ["--root", "/path/to/project"]
    }
  }
}
```

Restart or reconnect the client after adding the server. Ask it to list the XDG
tools, then call `xdg_plan` with `{"stage":"pr"}`. The expected result is a
structured list of your project's declared checks. Listing a plan executes none
of those checks.

| Default tool | What it returns |
| --- | --- |
| `xdg_context` | Rules and records relevant to the requested files or task. |
| `xdg_record` | One registry record, such as a requirement. |
| `xdg_plan` | The checks declared for a stage. |
| `xdg_reconcile` | A comparison between required work and supplied observations. |
| `xdg_production_plan` | Finite-capacity schedule from supplied structured input; no dispatch. |
| `xdg_production_verify` | Independent validation of a supplied plan. |
| `xdg_production_forecast` | Conditional completion simulation with explicit calibration status. |

These tools are read-only. A reconciliation result from caller-supplied data does
not authenticate that data or authorize completion. A client's message that a
task is “done” does not change XDG's recorded acceptance.

## Add saved host state when you need it

A host is the process that runs and stores work. If you have configured the
[local host](local-host.md), `--database` adds the read-only `xdg_host_status` and
`xdg_host_health` tools. For a target with authenticated observations, supply the
same external trust store and policy used by the host controller:

```sh
xdg-mcp --root /path/to/project \
  --database /path/to/control/state.sqlite3 \
  --trust-dir /path/to/control/trust \
  --policy /path/to/control/policy.json
```

This command assumes those files already exist. `--policy` requires both
`--database` and `--trust-dir`; its resolved path must be outside the candidate
checkout. A signed record must still match the active target, actual source,
policy, independent identity and expiry.

The server uses the policy engine's action and deferral callbacks. An authorized,
signed waiver therefore retains the same deferred-work state through MCP and
CLI. Reading persisted deferrals without the required policy fails explicitly;
it does not erase their obligations or treat them as accepted.

## Enable execution deliberately

Adding `--allow-execution` exposes `xdg_verify`, which runs the project's declared
verification plan. With a host database and external trust store, it also exposes
`xdg_ingest` for signed receipts. A receipt is an authenticated statement about a
specific source and result; see [contracts and permissions](policy-contracts.md).

No tool accepts an arbitrary shell command, changes the configured project root,
creates a signing key or signs acceptance. Choose which tools the AI client may
call using the client and host's permission controls. Verification still runs
trusted project commands under the server's operating-system identity, with the
limits described in [verification](verification.md).

## Refresh a session after changing its policy

Before host status, health or ingest operations, the server checks the current
registry and external policy. A registry change requires an explicit target
rebase and a restarted MCP session. An external policy change requires a restart
to load current grants and debt budgets, even if its registry snapshot field did
not change. Record, context and planning reads remain available. The evidence
verifier rereads identity revocations.

## Protocol and implementation reference

The server implements the MCP 2025-06-18 stdio lifecycle and tools protocol with
newline-delimited JSON-RPC. It negotiates `initialize`, accepts `initialized`,
answers `ping` and `tools/list`, validates arguments, and returns text plus
structured results. Only protocol JSON goes to stdout. Requests are bounded;
duplicate JSON keys, nonfinite values, unknown tools and unexpected arguments
produce errors rather than widening access.

Maintainers can inspect `tests/test_mcp.py` for subprocess calls, opt-in execution,
validation and protocol failures. The installed acceptance journey also starts
`xdg-mcp` separately. A signed review/audit/completion fixture with a scoped waiver
checks that reading another process's state works and that a changed policy is
rejected in a live session. These are implementation checks, not a requirement
for a user to recreate the fixture before reading a plan.

Protocol specifications:
[stdio transport](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports),
[lifecycle](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle),
[tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools).

## Production ledger

Use `--production-database /path/to/control/production.sqlite3` to expose read-only
`xdg_production_status` and `xdg_production_health`. Production planning tools accept
structured data, never arbitrary file paths. They do not import, reserve, dispatch,
sign or accept work. See [production scheduling](production-scheduling.md).
