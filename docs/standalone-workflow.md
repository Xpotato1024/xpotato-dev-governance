# Standalone verification and continuation

[English](standalone-workflow.md) | [日本語](ja/standalone-workflow.md)

Install the Python package first (`python3 -m pip install ".[dev]"` for developing XDG itself).
This workflow runs against any initialized project Git checkout. It does not require a Hub checkout,
server, credentials or runner. Python 3.10+ with the package dependencies is sufficient for registry and
reconciliation commands. The local verification adapter uses POSIX process
facilities; Linux and WSL are the acceptance-verified environments. macOS has not
been verified by the installed-consumer acceptance procedure. The project must
supply its declared executables; this repository declares Node 24 and npm checks
as well as Python checks.

## Execute checks and retain the observations

```sh
python3 -m devgov plan --stage pr
python3 -m devgov verify --stage pr
```

The first command shows the plan; the second actually runs it. The JSON result
names a unique `report_path` under `.evidence/verification/run-*/result.json`.
That directory also contains each check's stdout and stderr. Use `--output PATH`
to select a different base directory, resolved relative to `--root`. A location
inside the checkout must be ignored by Git and contain no tracked files.

| `verify` exit code | Meaning |
| --- | --- |
| 0 | All declared checks ran successfully against the same observed source. |
| 1 | A check failed, timed out, exceeded output/budget limits, could not start, or the observed source changed. Consult `checks` and source observations. |
| 2 | Invalid preflight, project configuration or evidence location. No successful stage is claimed. |

An exit code of 0 is a local mechanical result. Independent semantic acceptance
and authority to close a target remain separate. The adapter never fills
obligation acceptance from its own test exit code. See [verification](verification.md)
for the exact source and process boundaries.

## Determine what remains

```sh
python3 -m devgov reconcile --target product
```

Without a state file, all observations are unknown. This is useful for seeing
the declared scope, but it is not a live assessment of how much code exists.
The actual host supplies an observation JSON file using the schema exercised in
`tests/test_continuity.py`. Its `target_id`, `revision` and `snapshot` must match
the target, candidate Git HEAD (or explicit `--revision`) and current registry
snapshot from `validate`. It supplies implementer identities, per-criterion
receipts, audit coverage and findings, rather than an overall "done" flag.

```sh
python3 -m devgov reconcile --target product --state observations.json --check
```

| Report status | `--check` exit | Host's next step |
| --- | --- | --- |
| `action_required` | 1 | Persist and act on bounded proposals after checking authority and obtaining an atomic claim. |
| `waiting` | 1 | Retain pending scope and schedule `next_wakeup_at`; an empty action list is not completion. |
| `structurally_ready_for_trusted_review` | 0 | Validate evidence/identity provenance and independent acceptance through the host's trusted boundary. Retain future deferral wakeups. |
| Invalid or stale input | 2 | Correct or refresh the observations; do not infer acceptance. |

The default reporting command exits 0 when report generation succeeds, even
when work remains. Use `--check` when a script needs structural readiness as its
exit condition. Both modes emit the same JSON. Neither mode authorizes release
or authenticates caller-supplied evidence.

## Connect an external loop without losing unfinished work

The host persists observations, invokes reconciliation after task/audit exits
and on scheduled wakeups, then processes the returned actions. Candidate kinds
are `obligation`, `audit` and `finding`, so a missing final audit or an unresolved
discovery remains work after implementation receipts are present. Candidate
limits bound one decision batch; `remaining_candidate_count` reports the rest.
Refresh state after processing the current batch before choosing the next one.

An `action_id` identifies a proposal for a particular observation snapshot. It
does not replace durable generations, retry limits, leases, fencing or an atomic
dispatch claim. A host must reject stale proposals and avoid redelivering work
already running. It must also resume at lease/deferral deadlines, even when no
agent is currently active. See [continuity](continuity.md) for the protocol.

The optional durable host is available through `xdg host`. It persists this
protocol in SQLite and actually dispatches host-authorized command or qualified
model profiles, requires signed independent evidence, and resumes after restart.
See [local host](local-host.md), [qualified host](qualified-host.md) and
[operation](operations.md) for the authority boundary and scheduling commands.
It does not install a daemon implicitly. Hub can adopt the evaluators later
without becoming a build or runtime dependency of XDG.
