# Layer-aware governance architecture (draft)

Human -> resident agent -> orchestrator -> worker / runner.
Independent reviewer -> policy engine -> release authority. The resident
captures intent and relays escalations; it is not a development orchestrator.
The orchestrator understands L0-L5, but understanding a layer grants no
permission to change it. Workers execute bounded tasks in isolated worktrees.
Role selection is capability-, cost-, latency-, reliability- and risk-based;
vendor/model names are illustrative, not dependencies. See POL-005/POL-006 and
[model-routing.md](model-routing.md) for workload classes and the dated catalog. Independent acceptance
requires independent authority and oracle, not merely a different model.

A task envelope should pin goal, requirement IDs, authorized scope, base and
candidate revision, policy snapshot, acceptance oracle, check IDs, resource
budgets, credentials/permissions, risk profile, target milestone and escalation
route. Use deterministic tooling for known operations and verification; use AI
for causal hypotheses, design, implementation, integration and judgment that
cannot be reduced to an adequate predicate.

## Diagnosis and recovery

Detection layer != causal layer. A failing L4 test may indicate L3A candidate
defect, L1 specification conflict, L2 invalid test strategy, L3B environment
failure or L4 oracle defect. A failed test alone cannot identify root cause.
Obtain deterministic observations first. Route trustworthy classified signals
by policy; ambiguous evidence goes to triage. The incident should record
fingerprint, evidence, competing hypotheses, affected records, attempt history,
budgets, revision, detection/cause layers and disposition.

L3A/L3B: bounded automatic repair inside authorization, then reverify.
L1/L2: propose a change and impact analysis, get independent approval from a
delegated owner, invalidate affected evidence and replan. L4: independent
authority handles oracle faults. L5: authorized recovery/rollback. L0: relay
nondelegated value/risk decisions with concrete alternatives and impact.
Continue unaffected work. Exhausted retries trigger investigation/replanning,
not automatic human escalation. Unknown cause must not mutate protected
artifacts. A route marked auto-eligible is still subject to policy and budget.

Lifecycle: intake -> resolved -> planned -> executing -> verifying ->
independently_accepted -> delivered. Failure -> triage -> authorized repair ->
replan/reverify. Explicit states: deferred, awaiting_authority, cancelled,
stale, budget_exhausted. Distinguish experimental completion, milestone
acceptance and production release.

## Structured ADR and context

Normative records have stable IDs, status, scope, dependencies and data.
Supersession explicitly preserves prior decisions; old history is accessible
by ID but excluded from effective context. Markdown contains explanation and
rationale, not independent normative facts. Use domain schemas (e.g. CUE or
JSON Schema) for typed quantities and generated bindings, not copied numbers.
Current prototype validates common graph structure, not arbitrary domain
constraints. Resolve active scope + dependency closure + global policy.
Emit canonical JSON bound to governance digest. A byte cap fails closed.
The prototype resolves only framework JSON references declared by selected
records. Role/model/layer definitions are individually retrievable by ID.
Field granularity is currently a whole top-level section; nested contract
selection and model-specific token budgeting remain future work.
Use content-addressed retrieval and exact tokenizers,
dependency-indexed pagination, incremental context and revision invalidation.
Never substitute lossy summarization for mandatory facts. Graph completeness
depends on modeled dependencies; measure retrieval recall against known tasks.

## Trust and concurrency

Trusted policy and verifier must be outside candidate authority. Do not execute
untrusted PR configuration with credentials. Separate implementation, oracle
changes, review and release. Protect gates, test definitions, shared contracts
and workflow. Persist candidate commit, policy digest, environment and results.
Use isolated branches/worktrees, dependency-aware scheduling and merge
revalidation to prevent concurrent changes from invalidating evidence.
The local CLI is not an authorization service or a sandbox.

## Program-level continuation

A separate machine reconciler owns target-scoped structural readiness and
continuation proposals; individual AI sessions may exit without declaring the
program complete. Independent audits must include unimplemented capability and
real product quality, not just code review. See POL-007, CON-004 and
[continuity.md](continuity.md).

## Host integration boundary

POL-008/CON-005 define XDG as a reusable evaluator, not a competing task manager.
Hub or another host supplies trusted observations, authorization, storage,
scheduling, leases, execution and delivery. See [integration-boundary.md](integration-boundary.md).
The initial Node package and Python prototype implement distinct predicates.
