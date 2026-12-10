# Schedule continuation and recover unfinished work

[English](operations.md) | [日本語](ja/operations.md)

Use this guide after configuring the local host's identities, permission policy
and execution profiles. It explains how to invoke that host repeatedly and how
to recover without losing review work. Installing XDG alone does not start a
background service.

If you have not created a target yet, begin with [getting started](getting-started.md).
Read [local host](local-host.md) for state and permission details; the commands
below assume those inputs already exist and are templates to adapt.

The database, external policy, execution profiles and evidence authority are the
operational state. Keep them outside the candidate checkout and back them up.
A roadmap or scheduled read-only report can show gaps, but a configured execution
process is needed to perform the work.

## Initialize and run a bounded controller

After project initialization and a Git commit, create a host-owned authority and
policy using [policy contracts](policy-contracts.md). Execution grants must name
the actors, actions, target, paths, records, risk profile and explicit stage. Use
[qualified host configuration](qualified-host.md) for model phases, or deterministic
command profiles from [local host](local-host.md). The executable installed journey
in `scripts/installed_journey.py` shows a complete authority/policy/worker/reviewer
configuration with actual signed acceptance.

```sh
xdg --root /srv/project host init \
  --database /srv/xdg-control/state.sqlite3 --implementer worker-a

xdg --root /srv/project host watch \
  --database /srv/xdg-control/state.sqlite3 \
  --trust-dir /srv/xdg-control/trust --policy /srv/xdg-control/policy.json \
  --profiles /srv/xdg-control/profiles.json \
  --max-steps 20 --max-seconds 45

xdg --root /srv/project host status \
  --database /srv/xdg-control/state.sqlite3 --trust-dir /srv/xdg-control/trust \
  --policy /srv/xdg-control/policy.json
xdg --root /srv/project host health \
  --database /srv/xdg-control/state.sqlite3 --trust-dir /srv/xdg-control/trust \
  --policy /srv/xdg-control/policy.json
```

`watch` is a bounded invocation of the persisted loop, like `run`; a service manager
restarts it. `paused_budget`, `waiting` and `blocked` are visible states with pending
work, never acceptance. Execution without an external policy is denied. Reading
status or health never refreshes the successful-scan heartbeat. Supply the same
external policy when inspecting a target containing authorized deferrals; missing
verification configuration fails without discarding stored receipts.

For qualified model dispatch, replace `--profiles` with `--routing` and retain
`--policy` and `--trust-dir`. Qualifications must match the exact model, harness,
role and task family; new or expired qualifications leave work pending. Text API
artifacts require a separate reviewer. Do not put reviewer keys in worker inputs.

## Service manager example

The following systemd units are a deployment template. Replace absolute paths and
`User=xdg` with an existing dedicated service account appropriate to the deployment
boundary. Give that account only the required project and control-state access;
the template does not create the account or configure file permissions. Do not run untrusted
candidate code with the authority's key access. A production host may replace the
local receipt callback with a separate verifier service.

For `ExecStart`, use the absolute executable path reported by `command -v xdg`
after installing XDG for that service account. A uv tool installation keeps this
executable outside the project checkout.

`xdg-controller.service`:

```ini
[Unit]
Description=XDG bounded development continuation
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=xdg
WorkingDirectory=/srv/project
ExecStart=/absolute/path/to/xdg --root /srv/project host watch --database /srv/xdg-control/state.sqlite3 --trust-dir /srv/xdg-control/trust --policy /srv/xdg-control/policy.json --profiles /srv/xdg-control/profiles.json --max-steps 20 --max-seconds 45
TimeoutStartSec=60
KillMode=control-group
```

`xdg-controller.timer`:

```ini
[Unit]
Description=Resume XDG continuation after bounded runs

[Timer]
OnBootSec=30s
OnUnitInactiveSec=30s
Unit=xdg-controller.service

[Install]
WantedBy=timers.target
```

A second service runs `xdg ... host health` every minute from a different timer.
It returns nonzero for a stale scan or expired lease and should feed the host's
existing alerting mechanism. A separate monitoring machine is necessary to detect
total host loss; a function in the controller process cannot detect its own death.
The reference health output reports that limit explicitly. Neither this repository
nor `xdg init` silently installs timers or changes a machine's startup services.

GitHub's scheduled `Product continuity` workflow is a visibility report and runs
the release checks. It has no provider credentials or release signing keys and
does not pretend to be the persisted operational controller.

## Recovery, upgrade and evidence

Keep the same database across invocations. Expired leases trigger bounded recovery;
uncertain non-idempotent executions go to investigation rather than duplicate
execution. Missing review receipts create a future deadline and then investigation.
A new finding immediately reopens a completed target. Check `host events --after N`
for a paginated durable event trail and the recorded run directories for task/logs.

Keep scheduling after a target reports `completed`: its `next_wakeup_at` includes
the expiry of authenticated obligation, audit, finding and completion receipts,
as well as earlier lease, review and authorized-deferral deadlines. At that time,
invoke the controller again so expired acceptance reopens the affected work.
Retain periodic scans as well; source changes and authority revocation can happen
before a known deadline. Invalidated evidence supplies no scheduling deadline.

After an authorized change to source or governance, obtain the new registry snapshot,
update the host-selected policy and call `host rebase --revision NEW_GIT_SHA`.
This invalidates old acceptance and in-flight claims while preserving history and
findings. Never rewrite receipts to make them match a new source. A reviewer must
re-evaluate the new candidate.

Before upgrading, stop active controller invocations, take a SQLite backup using
the SQLite backup API, and retain the current package/policy. The host supports
schema version 1 and its compatible authorization-column addition. Unknown newer
schemas are rejected. Restore the paired database/package backup if a future
migration fails; copying only the WAL database while writers are active is not a
consistent backup procedure.
