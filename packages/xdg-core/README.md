# @xpotato/xdg-core

[English](README.md) | [日本語](README.ja.md)

Dependency-free Node.js 24 ESM evaluators for development evidence and assignment
recommendations. This package works without a Hub checkout, service, network,
credentials, database or scheduler. The Python XDG package provides the separate
contract, context, policy and durable host operations; these Node evaluators are
not Python duplicates. See the [XDG overview](../../README.md) and
[documentation](../../docs/README.md).

## Use and verify

Run the checks from the repository root:

```sh
npm --prefix packages/xdg-core test
npm --prefix packages/xdg-core run test:pack
```

Build a local package artifact:

```sh
cd packages/xdg-core
npm pack
```

A consumer can install the resulting tarball with `npm install /path/to/package.tgz`.
The repository is open source; `"private": true` in `package.json` prevents accidental
npm registry publication. No npm release or stable API promise has been made.

The package exports:

- `classifyDelegatedExecutionEvidence(plan, receipts, now)`: assesses command,
  patch, tree, time and exit evidence. A result eligible for review is not approval.
- `evaluateReviewEvidence(snapshot, expected, ownerId)`: assesses supplied
  CI, approval and dependency claims and their revision bindings. It never
  authorizes a merge.
- `adviseAssignments(snapshot)`: returns legacy-compatible recommendations from a
  supplied snapshot. It validates plans, dependency and reviewer conflicts,
  availability and capacity. It does not reserve capacity, qualify a model,
  dispatch work or grant permission.

The packed-artifact check installs an actual tarball into an isolated consumer
using offline npm and checks its public exports. The internal shadow-permit
transaction fixture is excluded from the tarball.

## Boundaries and provenance

These evaluators are frozen, provenance-tracked imports from Hub. The pinned
revision, original paths, blob identifiers and modifications are recorded in
[PROVENANCE.json](PROVENANCE.json). Legacy role names, timing and capacity limits
are compatibility behavior, not universal XDG policy.

The shadow-permit adapter is internal and retained for upstream parity tests.
The host remains responsible for transactions, permit issuance and consumption,
identity, clocks, trusted evidence provenance, scheduling and actual operations.
The evaluated data is caller-supplied; none of these functions authenticates
claims or guarantees independent review.

## License

Licensed under [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for XDG and
upstream attribution. The original Hub [license](licenses/hub/LICENSE) and
[notice](licenses/hub/NOTICE) are preserved. Modified upstream files carry change
notices, and their mappings remain in `PROVENANCE.json`.

The English license text governs. This README explains the package and does not
replace the license terms.
