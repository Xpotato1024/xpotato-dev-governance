# Replay a real fix and see when its review expires

[English](development-demo.md) | [日本語](ja/development-demo.md)

For developers handing off a tested change, this demo shows what the next
process can trust. [PR #21](https://github.com/Xpotato1024/xpotato-dev-governance/pull/21)
fixed an MCP server that always reported version `0.4.1`. Run the same check on
both sides of that fix, then edit the reviewed file without changing its behavior.

## Run the demo

Use Bash on Linux or Windows with WSL, Git and [uv](https://docs.astral.sh/uv/getting-started/installation/).
From an empty directory, run the following commands. In an existing full clone
containing the [demo script](../examples/development_demo.py), run only the last
command from the repository root.

```sh
git clone --branch v0.4.6 https://github.com/Xpotato1024/xpotato-dev-governance.git
cd xpotato-dev-governance
uv run --locked --python 3.12 python examples/development_demo.py
```

The script reads `devgov/mcp.py` from commits `5077e99` and `34202a6` and runs
each adapter against the **same installed XDG**. This isolates one change.
A release archive lacks Git history. Use the full clone above if either commit
is missing. Once the clone and Python environment are available, add `--offline`
after `uv run` to repeat the demo offline. No AI account or Node.js is needed.

## Read the result

Observed with XDG 0.4.6. The fixed and edited versions reflect your installation.

```text
before  MCP=0.4.1  verify=failed  completion=False
fixed  MCP=0.4.6  verify=pass  completion=False
new process  reviewed=True  next=audit  completion=False
edited  MCP=0.4.6  verify=pass  completion=False
same HEAD=True  reviewed=False  receipt_invalidated
evidence binding mismatch: source_sha256
```

1. `verify` compares the version in the MCP initialization response with package
   metadata. The fix passes. The local check cannot authorize completion.
2. The demo signs a review of this one requirement and imports it with
   `host ingest`. A separate `host status` process reads the same SQLite database.
   It finds the review and the outstanding audit.
3. The demo appends a comment. The check still passes and the Git commit stays
   the same. The file contents changed, so `host sync` invalidates the receipt
   and reopens the requirement. `host events` records the reason.

The demo deletes its temporary project, database and keys on exit. One OS user
simulates both roles. The signature exercises [source binding](local-host.md)
only. No human review, merge or release occurs. See
[continuation](continuity.md) for the remaining completion criteria.
