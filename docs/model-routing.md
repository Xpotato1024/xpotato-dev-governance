# Workload classes and model assignment (draft)

[English](model-routing.md) | [日本語](ja/model-routing.md)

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

Google's [Neon model card](https://deepmind.google/models/model-cards/gemini-4-neon/)
(published 18 November 2026, checked 10 December 2026) identifies Neon as adapted
from Carbon, with an emphasis on frequent, complex coding and enterprise work.
The [Carbon model card](https://deepmind.google/models/model-cards/gemini-4-carbon/)
(published 10 November 2026) emphasizes difficult long-horizon work and deeper
reasoning, with a potential latency/token tradeoff. These descriptions support
testing Neon as a T1 worker or routine orchestrator and Carbon as a T0 specialist;
they do not establish universal superiority or project qualification. The cards
use different benchmark versions/settings, so their raw scores should not be
treated as a controlled head-to-head comparison.

The user's intended starting groups are T1: Sol/Neon/Opus; T2:
Terra/Sonnet/Hydrogen and qualified DeepSeek/local profiles; T3: Luna/Haiku.
Exact local weights, quantization, runtime, hardware and harness require their
own profile and evaluation. A model's group does not limit it to one role or
grant any tool, review or release permission. Never use a mutable vendor alias
as proof of a pinned deployment: record the deployed revision and requalify
when it changes.

When a task changes class or repeatedly fails, diagnose the layer before
switching models. If the issue is a deterministic tool failure, fix the tool;
if a spec conflict, route to the appropriate authority. Stronger model
selection cannot override governance or compensate for an absent oracle.

The CLI model-candidates command is a discovery aid: it returns candidate
model IDs for an exact workload class and role, never qualification, routing
authority, or a performance guarantee. `devgov.models.choose_profile` now
performs constrained routing with independently authenticated, expiring,
profile-specific evaluation evidence and fresh availability. It ranks qualified
choices by measured cost plus a configured latency value, keeping fallbacks
inside the same constraints. See [model execution](model-execution.md).
