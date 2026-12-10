# Imported code: origins and compatibility limits

[English](code-origins.md) | [日本語](../ja/maintainers/code-origins.md)

This page is for maintainers reviewing imported code, attribution or a change to
the Node package's input contract. Normal installation and operation do not
require knowledge of the originating project. Start with the
[integration guide](../integration-boundary.md) for current supported interfaces.

## What was imported

Some evaluators in `@xpotato/xdg-core` originated in
[Xpotato Hub](https://github.com/Xpotato1024/xpotato-hub), pinned to commit
`380d6ed20829d59663241494a3b514b315d38ba9`. XDG copied this source once; its build
and runtime do not fetch Hub, run its service or require its checkout.

| Current component | Original location | Treatment |
| --- | --- | --- |
| `src/delegated-execution-evidence.mjs` | `apps/local-hub/domain/delegated-execution-evidence.mjs` | Verbatim snapshot. |
| `src/assignment-advisor.mjs` | `apps/local-hub/domain/assignment-advisor.mjs` | Verbatim snapshot. |
| `src/review-evidence.mjs` | `packages/hub-review-permit/permit.mjs` | Pure snapshot checks extracted into a public wrapper that cannot authorize an action. |
| `src/internal/shadow-permit.mjs` | `packages/hub-review-permit/permit.mjs` | Transaction adapter retained internally to check compatibility; not a public package API. |

The original test assertions remain, with import changes and attribution notices.
Additional public API tests check that evidence assessment cannot grant authority.
The synthetic CI display adapter, operational work claims, role roster,
scheduler and runner were not imported.

The exact mapping for all source, tests and license files, including every
original blob SHA, is in
[PROVENANCE.json](../../packages/xdg-core/PROVENANCE.json). Preserve that file,
the imported [Apache-2.0 license](../../packages/xdg-core/licenses/hub/LICENSE),
the original [NOTICE](../../packages/xdg-core/licenses/hub/NOTICE), and modification
notices when changing or distributing derived material. A historical attribution
is not a current runtime dependency.

## What compatibility constraints remain

Independent packaging does not remove the imported API's input dialect. The
assignment evaluator still has the following constraints:

| Input or exported constant | Current constraint |
| --- | --- |
| `requestedBy.kind` | Must be `dot` or `orchestrator`; `requestedBy.id` must be nonempty. `dot` is a legacy requester label, not a service that XDG starts. |
| Task role | `implement`, `review`, `research` or `test`. These are the Node assignment roles, not the complete set of XDG governance roles. |
| Task and plan binding | `projectId`, `repoId`, `revision`, `scope`, `intent` and `role` must be nonempty and match between task and plan. Other plan checks still apply. |
| `assignmentHeartbeatMaxAgeMs` | `60000`; the supplied agent heartbeat must be recent enough. |
| `assignmentMaxCapacity` | `32`; the supplied capacity is bounded and checked against current/proposed usage. |

See the [package README](../../packages/xdg-core/README.md) for the public API and
input examples. `adviseAssignments` proposes assignments from a supplied snapshot;
it does not authenticate identities, reserve live capacity, execute work or
qualify a model. `evaluateReviewEvidence` does not issue merge permission.
The caller owns those operations and must validate the data's origin.

The Python package provides registry, contract, policy, model qualification and
continuation functions. The Node package provides the imported evaluators. They
cover different capabilities; installing one does not require the other.

## How to update or replace the imported implementation

The import is frozen, rather than synchronized automatically with another
repository. Compare a proposed change with the pinned tests and the current
public API. Decide explicitly which behavior should change, add meaningful
compatibility evidence and version the resulting artifact.

A consumer migrating from its own implementation should pin that artifact,
adapt its inputs, compare behavior and verify its own deployment before removing
replaced code. If the implementations have diverged, do not overwrite either one
automatically. Any Hub migration has its own review and deployment scope; it is
not a prerequisite for XDG's independent development or release.
