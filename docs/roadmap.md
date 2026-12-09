# Roadmap and limitations

This is a draft baseline, not final architecture. Review principles, five
layers, role authority, task/incident lifecycle, threat model and risk profiles.

1. Schema for requirement, contract, ADR, policy, test, task, incident,
   evidence, approval and waiver. Typed units/derived constraints and generated
   bindings through existing tools rather than a new general-purpose DSL.
2. Indexed graph, field-level references, exact tokenizer adapters, revision
   pinning, incremental retrieval, cross-project scope and mandatory vs optional
   context. Benchmark retrieval recall, token use and latency against full
   Markdown baselines; no assumed reduction percentage.
3. Trusted policy/verification engine: candidate isolation, independent
   acceptance, evidence attestation, expiry and cumulative debt budgets,
   conservative impact-based tests, parallel scheduling and CI time budgets.
4. Durable layer-aware orchestrator: authenticated signals, fingerprint history,
   causal hypotheses, authority checking, self-correction, dependency-aware
   continuation, incident recovery, release and rollback. Separate decision
   from action; no automatic escalation solely due to retry exhaustion.
5. CLI/MCP adapters and Xpotato-hub integration (hub optional), pilot projects
   and benchmarks for accepted-change lead time, cost, defect escape, escalation
   and debt age. Version and migrate framework contracts.

Prototype gaps: common schema only; byte-based context budget; section-level reference resolution only; task authorization and candidate
revision are not yet included in packets; declared routing is not causal inference or action
authorization; test plan is not a gate executor; no waiver evaluator, durable
state machine, protected ruleset, signed evidence or production release gate.

Model routing: workload classes and dated candidate catalog are now defined;
implement task-class qualification, capability/availability filters, expected
accepted-outcome cost and latency optimization, model/harness/channel evaluation
and authority-aware escalation. Candidate discovery is not qualification.

## Executable backlog

The provisional product target, dependencies and acceptance criteria are now
in governance/continuity.json. Use `python3 -m devgov reconcile --target product`
to inspect unresolved obligations and missing audits. Roadmap text does not
close or activate work. See docs/continuity.md. The read-only report is a
bootstrap, not an automated dispatch or completion authority.

## Independent development and migration

Hub is a consumer, not a required dependency. A frozen import of reusable
Hub predicates and tests is available in packages/xdg-core. This is partial
progress on OBL-003/004/006/008, not acceptance of any obligation. Next:
normalize a versioned evidence schema, establish trust/attestation adapters,
add verification execution, evaluate model qualification and finish contract
and context tooling. Use external host ports for durable orchestration,
claims, schedules and dispatch instead of building a second Hub. After the
package API is stable, migrate Hub independently with parity tests and pinned
artifacts. See POL-008, CON-005 and docs/integration-boundary.md.
