# Workload classes and model assignment (draft)

The canonical policy is POL-005; the dated, non-qualified model catalog is
POL-006. Model role, workload class, capability and authority are orthogonal.
Do not turn the illustrative class assignment into a universal performance
ranking. T0/T1 may both orchestrate or act as workers. A T0 specialist may
diagnose a difficult subproblem while a faster T1 orchestrates the project.
D0 is not a model; known deterministic work bypasses LLM inference.

T3 is constrained semantic execution, not blind trust: format validation,
scope restrictions and independent verification still apply. If the action
is fully deterministic, replace even a cheap model with a program.

Use the least expensive qualified model/harness/effort/channel combination
that meets the task's hard constraints and end-to-end latency target.
Consider expected rework, tool latency, context cost, queueing and available
subscription quota, not only token prices. Unknown qualification is not pass.
Benchmark on the project's actual task families and independent oracles.
Changing vendor, revision, harness, effort or channel can invalidate evidence.

Neon is adapted from Carbon and targets complex high-frequency coding and
agent workflows. Carbon targets deep, long-horizon reasoning; neither is
universally superior on every task. The published model cards use differing
benchmark versions and settings. The default catalog places Neon in T1 and
Carbon in T0, not as exclusive role assignments. Hydrogen is a candidate for
bounded execution. Source links and exact model identities are in POL-006.

When a task changes class or repeatedly fails, diagnose the layer before
switching models. If the issue is a deterministic tool failure, fix the tool;
if a spec conflict, route to the appropriate authority. Stronger model
selection cannot override governance or compensate for an absent oracle.

The CLI model-candidates command is a discovery aid: it returns candidate
model IDs for an exact workload class and role, never qualification, routing
authority, or a performance guarantee. Selection requires evaluation evidence
and runtime availability, not yet implemented.
