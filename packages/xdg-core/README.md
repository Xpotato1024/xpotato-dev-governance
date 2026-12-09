# @xpotato/xdg-core (private reference package)

A dependency-free Node.js 24 ESM package. No Hub checkout, service, network,
credential, database or scheduler required. The Python XDG registry remains
the reference for its distinct contract/context/reconciliation operations;
these Node evaluators are not Python duplicates.

```sh
npm --prefix packages/xdg-core test
cd packages/xdg-core
npm pack
```

A consumer can install the generated local tarball. No registry release or
stable API promise has been made. The public API is:

- `classifyDelegatedExecutionEvidence(plan, receipts, now)`: command, patch,
  tree, time and exit evidence assessment; verified-for-review is not approval.
- `evaluateReviewEvidence(snapshot, expected, ownerId)`: read-only assessment
  of CI/approval/dependency claims and revision bindings; never authorizes merge.
- `adviseAssignments(snapshot)`: legacy-compatible read-snapshot recommendations;
  validates plan, dependency and reviewer conflicts, availability and capacity.
  No reservation, model qualification, dispatch or permission grant.

These are frozen, provenance-tracked imports from Hub. See PROVENANCE.json and
licenses/hub for Apache-2.0 upstream license and notice. Changes to imported
files are recorded. The overall XDG license remains undecided; no relicensing
of new code or public publication is implied. Legacy role names, timing and
capacity limits are compatibility behavior, not universal XDG policy.
The shadow-permit adapter is internal and retained for upstream parity tests;
the host remains responsible for transaction, permit issuance/consumption,
identity, clock, trusted evidence provenance, scheduling and actual operations.
The evaluated data is caller-supplied; none of these functions authenticates
claims or guarantees independent review.

`npm --prefix packages/xdg-core run test:pack` installs an actual packed artifact
into an isolated consumer using offline npm and checks its public exports. The
internal shadow-permit transaction fixture is excluded from the tarball.
