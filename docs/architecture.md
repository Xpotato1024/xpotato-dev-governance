# Layer-aware governance architecture

[English](architecture.md) | [日本語](ja/architecture.md)

Human -> resident agent -> orchestrator -> worker / runner.
Independent reviewer -> policy engine -> release authority. The resident
captures intent and relays escalations; it is not a development orchestrator.
The orchestrator understands L0-L5, but understanding a layer grants no
permission to change it. Workers execute bounded tasks in isolated worktrees.
Role selection is capability-, cost-, latency-, reliability- and risk-based;
vendor/model names are illustrative, not dependencies. See POL-005/POL-006 and
[model-routing.md](model-routing.md) for workload classes and the dated catalog. Independent acceptance
requires independent authority and oracle, not merely a different model.

A task envelope pins goal, requirement IDs, authorized scope, base and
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
The contract adapter validates JSON Schema, typed quantities, derived arithmetic
constraints and authority conflicts, and generates synchronized structural bindings.
Resolve active scope + dependency closure + global policy. Emit canonical JSON
bound to the governance digest. Registry context has a byte cap; task packets add
an exact selected-tokenizer cap and revision/authority/check bindings. Framework
references and individual role/model/layer definitions are retrievable by stable ID.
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
The optional host CLI connects an external policy/evidence authority to execution.
Local HMAC keys and SQLite do not isolate hostile processes sharing an OS identity.

## Program-level continuation

A separate machine reconciler owns target-scoped structural readiness and
continuation proposals; individual AI sessions may exit without declaring the
program complete. Independent audits must include unimplemented capability and
real product quality, not just code review. See POL-007, CON-004 and
[continuity.md](continuity.md).

## Host integration boundary

POL-008/CON-005 define XDG as a reusable evaluator, not a competing task manager.
Hub, the optional local host adapter, or another host supplies trusted observations,
authorization, storage, scheduling, leases and execution. Delivery side effects
remain explicitly authorized host operations. See [integration-boundary.md](integration-boundary.md).
The Node package and Python core implement distinct predicates. The optional
Python host/transport adapters can be omitted by a Hub consumer.
