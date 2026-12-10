# Independent XDG and future Hub integration

[English](integration-boundary.md) | [日本語](ja/integration-boundary.md)

The optional `devgov verify` CLI executes a project's declared mechanical checks.
The independently replaceable `devgov.host` adapter adds single-machine durable
claims, dispatch and completion when no Hub host is available. Mechanical check
results remain local observations; the durable host validates acceptance receipts
through its configured external policy and evidence authority. Scheduler, identity,
agent dispatch and permit ownership remain host responsibilities, outside the pure
XDG evaluators. Consumers can use those evaluators without running this adapter.

The canonical integration contract is POL-008 / CON-005.
Hub's implementation is still evolving. XDG is allowed to reuse pinned,
license-preserving snapshots of reusable Hub code without waiting for a Hub
refactor, modifying Hub, or fetching its source at build/runtime.

## Ownership

| Capability | XDG | External host (Hub/CI/other) |
| --- | --- | --- |
| Contract, ADR, context, architecture and test policy | Own semantics and evaluation | Supply project data and call |
| Evidence | Evaluate normalized, revision-bound observations | Acquire/authenticate/store receipts |
| Review and worker eligibility | Development predicate, conflict and qualification | Identity, grants, live capacity, actual assignment |
| Product completion | Evaluate target and gaps; propose next action | Durable queue, execution, resumption and scheduling |
| Permission and release | Evaluate development prerequisites | Atomic permit issuance/use, authorization, merge/deploy |
| Operational state | Explicit input/result contracts | Runner, lease, resources, GUI, notifications |

No circular source/runtime dependency. A standalone CLI/CI consumer can evaluate
without Hub; a host integrates through a versioned library or JSON protocol.
Keep side effects behind host adapters. A Hub consumer uses its existing queue
and identities; it does not need the optional local SQLite host or its key store.

## First import

Pinned Hub commit: 380d6ed20829d59663241494a3b514b315d38ba9.
The Node package copies delegated evidence and assignment predicates exactly,
extracts pure review/CI evidence checks from the permit implementation and
keeps the old transaction adapter internal for parity tests. Original test
assertions are retained; added public tests ensure evidence assessment cannot
grant authority. A synthetic CI display adapter and operational work-claim,
role roster, scheduler and runner code were deliberately not imported.
Upstream source file/blob mapping, license and notice are in
[PROVENANCE.json](../packages/xdg-core/PROVENANCE.json) and
[licenses/hub](../packages/xdg-core/licenses/hub). The copied Node API is versioned separately; no package registry publication is implied.

Keep the temporary duplicate source in separate repositories during independent
development, but do not maintain permanent bidirectional synchronization.
When Hub is ready, compare pinned behavior with current Hub, adapt caller
inputs, test parity, pin a package artifact/version, shadow in production only
with safe observation, then remove replaced predicates. If the behavior has
diverged, explicitly decide which change is normative; do not overwrite newer
behavior automatically. Hub deployment and dependency changes require their
own verification. XDG progress must not wait for that migration.

The Python CLI supplies registry, contracts, policy, qualification and reconciliation while
Node handles imported predicates. This is a transitional split by capability,
not two competing implementations of each rule. Consolidation is a later
decision supported by portability/performance and parity tests.
