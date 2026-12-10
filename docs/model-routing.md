# Choose a model for the work, then check its authority

[English](model-routing.md) | [日本語](ja/model-routing.md)

Use this guide when deciding which work needs a model and how much capability it
needs. The choice is task-specific: a model that writes a small patch successfully
may not be suitable for an architectural review. Provider names and advertised
benchmarks supply candidates to evaluate; they do not qualify a model for your
project or grant it permission to act.

## Describe the work before choosing a provider

| Class | Kind of work | Example |
| --- | --- | --- |
| D0 | Known deterministic operation; use a program, not a model. | Run a test, validate JSON or copy an explicitly named file. |
| T3 | Repetitive semantic work with complete instructions and a checkable output; no design decision. | Classify comments into an approved schema. |
| T2 | Bounded implementation with known interfaces and acceptance criteria. | Implement a small formatter against existing tests. |
| T1 | Complex subsystem work, cross-file debugging, routine coordination or qualified semantic review. | Refactor related modules while preserving their contracts. |
| T0 | Difficult design or diagnosis with substantial uncertainty and long dependencies. | Resolve conflicting architectural requirements. |

These are workload descriptions, not a universal ranking of models. A faster
qualified model may coordinate the project while a specialist handles one hard
subproblem. Worker and orchestrator are roles; T0–T3 describe the work's demands.
D0 is not a model class. Even low-cost model output needs the declared validation
and independent review.

![Role and workload class are separate choices: coordinator, worker and reviewer are responsibilities; T0–T3 describe work demands, and D0 uses deterministic tools.](images/roles-and-classes-en.svg)

Choose the responsibility and workload independently, then qualify a concrete
configuration for that combination.

## Qualify the actual configuration

A **profile** records the model/deployment version, tool harness, reasoning effort,
execution channel, permissions-related identity and operating limits. A harness
is the program that connects the model to its inputs and tools. A local model's
weights, quantization, runtime and hardware are part of the actual deployment to
evaluate; a provider's changing alias alone does not identify it reliably.

Evaluate the profile on representative tasks with a separately controlled
acceptance check. Record successful independent acceptance, contract and tool
failures, elapsed time and cost per accepted task. Pin the task family and
benchmark version. Unknown qualification is not a passing evaluation.

The `model-candidates` CLI only returns catalog suggestions for a role and class.
The separately versioned catalog is a dated discovery aid. It is not a list of
ready-to-run accounts or measured project recommendations. See POL-005/POL-006
in XDG's own development registry for the class policy and each catalog entry's
source. A newly initialized project starts with an empty model catalog. Add the
profiles and candidate information appropriate to that project, then evaluate
the actual profiles before enabling dispatch.

## Select among configurations that already qualify

Filter by the required role, capabilities, context size, data handling, execution
channel, availability, budget and deadline. Among eligible profiles, compare
cost per accepted outcome and the configured value of waiting time. This includes
rework and queue delay rather than only the price of one model response.

`devgov.models.choose_profile` performs this constrained selection using signed,
expiring evaluation evidence and current availability. Its result does not grant
execution permission. The host checks the action's scope and authority separately.
Fallback profiles must meet the same constraints; an unavailable or unqualified
model is not a valid fallback merely because it is larger.

The full profile and selection interface is in [model execution](model-execution.md).
To connect selection to persisted work, use [qualified host execution](qualified-host.md).

## Diagnose failures before switching models

A wrong implementation, a broken tool and a contradictory specification need
different repairs. First obtain the evidence and identify the affected
[responsibility](architecture.md). Repair deterministic tooling directly, and
route a requirement or policy change to its authorized owner. A stronger model
cannot supply missing permission or make an inadequate acceptance check valid.

When task scope has grown or repeated failures show that the current profile is
insufficient, split the task or choose another qualified profile within the
remaining budget. Re-evaluate after changing the model, harness, reasoning effort
or execution channel. Preserve the distinction between the implementing identity
and the identity that independently accepts its work.
