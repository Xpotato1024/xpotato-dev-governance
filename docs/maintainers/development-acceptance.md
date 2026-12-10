# How maintainers verify XDG itself

[English](development-acceptance.md) | [日本語](../ja/maintainers/development-acceptance.md)

This page is the evidence map for XDG maintainers. It describes what XDG's own
checks cover and what still needs independent judgment. It is not a setup guide
or a list of requirements that every consuming project must adopt. New users
should start with [getting started](../getting-started.md).

In the table, `CAP` identifies a capability, `OBL` a tracked development item and
`AUD` an audit scope. These IDs link this repository's requirements, tests and
review records. A test filename shows where verification is implemented; only an
actual result for the current source supplies evidence.

`governance/development-target.json` declares XDG's development boundary. It does
not supply its own evidence or declare itself accepted. Authorization to modify
this repository belongs to its maintainers and is not inherited by a project
that installs XDG.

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
| CAP-10 / OBL-008 | Installed CLI/MCP, independent consumer and packed Node API without a separate application dependency | `acceptance.py`, `test_mcp.py`, `test_project.py`, Node `test:pack` |
| CAP-11 / OBL-003 | Explicit incomplete-work dispositions, bounded expiring debt | Policy/host waiver and durable debt tests, continuation action tests |
| CAP-12 / OBL-009 | XDG uses its own contracts, target, check plan, evidence and independent audit | This inventory, actual source-bound verification, durable product observations and reviewed delivery |
| CAP-13 / OBL-008 | A new reader can understand the product, execute the published first-use path and interpret success without the development conversation | `check_documentation.py` through installed acceptance, plus independent reader assessment under CON-007 / OBL-008-AC2 |
| CAP-14 / OBL-011 | Finite-capacity planning and independent verification | `test_scheduling.py`, `test_scheduling_cp.py`, `test_production_schema.py` |
| CAP-15 / OBL-011 | Durable reservations, safe recovery and real parallel qualified execution | `test_production.py`, `test_production_host.py`, `test_production_adapter_review.py`, installed `production_journey.py` |
| CAP-16 / OBL-011 | Conditional delivery forecasts, calibration and authorized immutable commitments | `test_forecast.py`, commitment regressions in `test_production.py` |
| CAP-17 / OBL-003 | L0 scopes, overlap witnesses and signer authority | `test_l0.py` |
| CAP-18 / OBL-003 | Catalog omissions, source drift and stage parity | `test_norm_coverage.py` |
| CAP-19 / OBL-003 | Tested merge binding and conditional publication | `test_publication.py` |
| CAP-20 / OBL-003 | Lean claims, axiom inspection and finite Python comparisons | [Formal check](../l0.md), `scripts/check_formal.py` |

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
11. Runs the published first-use shell session with the installed `xdg` command,
    observing failure, correction, a passing check and no completion authorization.

The fixture's oracle is narrow and explicit. It proves installed transport and
controller behavior; it is not a claim that a commercial model can solve arbitrary
software tasks. Linux CI and the same installed journey on WSL establish the
supported operating environments. Provider unit/integration tests use real local
processes and HTTP sockets without requiring paid vendor credentials.

## Check the published instructions and reader understanding

`scripts/check_documentation.py` checks language counterparts, matching executable
examples, relative links and the reproducibility of the diagrams. It also rejects
internal capability, obligation and acceptance-history IDs in public-guide prose.
Keep that history under `docs/maintainers/`; explicit fenced API examples retain
their protocol identifiers. A page cannot bypass this rule by labeling itself a
maintainer guide while remaining on the public reading path. Called from
`scripts/acceptance.py`, it also executes the first-use guide with the separately
installed wheel. The first-use result must fail before the correction, pass after
it and retain `program_completion_authorized: false`.

These checks establish consistency and executability, not comprehension.
CON-007 and OBL-008-AC2 also require a reviewer without the development conversation
to explain what XDG provides, follow the guide and distinguish a successful check
from independent acceptance and release authority. Record the reader's observed
outcome and any confusion as evidence. A matched translation, valid diagram or
passing command cannot substitute for that review. CAP-13 is part of OBL-008;
it does not silently add an unrelated product requirement.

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

Accepting a release within this boundary requires AUD-001 inventory,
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

The Node package preserves the provenance and compatibility tests of its imported
evaluators; see [code origins](code-origins.md). Consumers can use its
package or the Python/JSON interfaces independently. A package-registry release
or provisioned provider account is not a prerequisite for local installation.
