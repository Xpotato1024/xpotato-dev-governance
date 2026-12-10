# XDG 0.2 development acceptance

[English](development-acceptance.md) | [日本語](ja/development-acceptance.md)

The user authorized implementing the discussed capabilities, merging the result
and correcting later regressions by hotfix. ADR-003 records that delegation.
`governance/development-target.json` declares the product boundary; it does not
supply its own evidence or declare itself accepted.

## Requirement-to-evidence inventory

| Capability | Required behavior | Independent executable evidence |
| --- | --- | --- |
| CAP-01 / OBL-001 | Typed units and relations, authority conflicts, synchronized bindings | `test_contracts.py`, `check_contracts.py` |
| CAP-02 / OBL-002 | Scoped dependency context, exact counts, task/revision binding and invalidation | `test_registry.py`, `test_context.py`, product benchmark |
| CAP-03 / OBL-003 | Host-owned grants, protected changes, authenticated source-bound evidence | `test_policy.py`, default-deny host scenarios |
| CAP-04 / OBL-004 | Execute all prescribed checks within stage limits; reject source mutation | `test_verification.py`, actual PR/release plan |
| CAP-05 / OBL-005 | Restartable work, atomic claims/fencing, bounded retries, unaffected work | `test_host.py`, separate-process installed journey |
| CAP-06 / OBL-006 | Roles independent of tiers; exact-profile qualification, cost/latency routing | `test_models.py`, signed host integration in `test_execution.py` |
| CAP-07 / OBL-006 | Real command/HTTP transports, bounded deadlines, qualified safe fallbacks | `test_providers.py`, real subprocess/local HTTP integration |
| CAP-08 / OBL-007 | Required capabilities and audit coverage precede signed completion | Host adversarial completion cases and installed review/audit/release journey |
| CAP-09 / OBL-007 | Durable wakeups, scan health and stale-lease recovery | Host watchdog/expiry tests and operation procedures |
| CAP-10 / OBL-008 | Installed CLI/MCP, independent consumer, packed Node API, no Hub dependency | `acceptance.py`, `test_mcp.py`, `test_project.py`, Node `test:pack` |
| CAP-11 / OBL-003 | Explicit incomplete-work dispositions, bounded expiring debt | Policy/host waiver and durable debt tests, continuation action tests |
| CAP-12 / OBL-009 | XDG uses its own contracts, target, check plan, evidence and independent audit | This inventory, actual source-bound verification, durable product observations and reviewed delivery |

The inventory validator verifies actual paths, required obligation mappings and
runnable evidence for every declared capability. It catches a missing capability
entry or a nonexistent test; it does not treat the existence of a test as a pass.
Source-bound CI results, independent review and authenticated runtime observations
provide acceptance. Repository metadata keeps `runtime_evidence_required` rather
than a self-issued "complete" flag.

## Real consumer journey

`scripts/acceptance.py` builds a wheel and installs a separate copy into a fresh
virtual environment outside this checkout. It reuses installed dependencies
and explicitly verifies that `devgov` imports from the consumer environment.
The journey then:

1. Initializes a new project with an explicit CSV round-trip requirement.
2. Runs its check before an implementation exists and requires failure.
3. Runs an actual worker process to implement Japanese/quoted-comma handling.
4. Ends the first controller invocation without falsely completing the target.
5. Reopens the same database and resumes independent review.
6. Runs actual checks in reviewer/audit processes and validates signed receipts.
7. Accepts a separate release receipt bound to the observation/source digests.
8. Reopens the completed database, records a newly discovered blocking issue and
   requires the target to reopen.
9. Advances the scan-health clock and requires the independent health read to
   report a stale scheduler.
10. Launches the installed MCP process and checks the actual protocol exchange.

The fixture's oracle is narrow and explicit. It proves installed transport and
controller behavior; it is not a claim that a commercial model can solve arbitrary
software tasks. Linux CI and the same installed journey on WSL establish the
supported operating environments. Provider unit/integration tests use real local
processes and HTTP sockets without requiring paid vendor credentials.

## Independent review and corrective work

Implementation is divided between host, policy/contracts, model adapters and
integration. Review is assigned outside each implementation area. Issues found
while exercising this release are fixed and regression-tested, including expired
prerequisite dispatch, missing reviewer evidence with no wakeup, source changes
under the same HEAD, future-timestamp rejection, undeclared policy-stage bypass,
wrong provider model identity, omitted output-token caps, missing durable waiver
authorization/debt checks, and forwarding of protected-change approvals. The
final clean-room audit reproduces negative and positive authorization paths;
required findings remain open until the repaired paths are independently rechecked.

A production-ready result within this boundary requires AUD-001 inventory,
AUD-002 actual workflows, AUD-003 operational dimensions and AUD-004 open-finding
disposition. Required gaps or stale evidence keep the target open. Optional
optimization has its own OBL-010 and cannot grow the mandatory scope silently.

## Explicit operational boundary

The shipped local host is a trusted single-machine adapter, using SQLite schema
version 1 and external principal keys/policy. Reopening existing state and the
compatible schema update are tested; unknown newer schemas fail rather than being
overwritten. It does not provide distributed consensus or isolation against code
with the same OS user permissions. Separate accounts/containers or another host
supply that deployment boundary.

Commercial-model quality is qualified against the operator's chosen corpus,
profile, harness and execution channel. Catalog entries and endpoint presence
never count as qualification. API text responses produce reviewable artifacts;
scoped coding changes use an explicitly selected coding harness. Account login,
provider pricing and production credentials remain external configuration.

The Node reference remains a pinned, provenance-preserving copy of Hub predicates.
Hub can consume its package or the Python/JSON interfaces independently. Replacing
Hub's live implementation, publishing to a package registry and provisioning a
provider account are not prerequisites for this independently installable release.
