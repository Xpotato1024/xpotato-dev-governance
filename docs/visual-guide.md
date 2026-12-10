# Five diagrams for understanding XDG

[English](visual-guide.md) | [日本語](ja/visual-guide.md)

This guide is for a first-time reader who wants to understand the development
process before configuring it. Each diagram answers one question. Start with the
[working example](getting-started.md) when you want to try XDG, or use the
[concept guide](concepts.md) for the terms used here.

## 1. How does work move forward?

First define a result and how to check it. An implementer makes the change,
programs run the repeatable checks, and a separate reviewer examines the actual
result and missing work. Delivery follows an authorized, independent decision.
If a check fails, diagnose its cause and return to the responsible stage.

![Define the goal, implement, run checks, review independently and authorize delivery; failed checks and review return work to the causal stage.](images/development-loop-en.svg)

*A worker finishing its command is one event in this process. It does not close
the development target.* See [continuation](continuity.md) for persisted work and
the [completion diagram](#4-what-permits-target-completion) for the final decision.

## 2. Where should a failure be fixed?

XDG distinguishes six areas of responsibility. These are not grades of AI
intelligence. A test can expose an incorrect requirement, an implementation
defect, or an incorrect test itself; each needs a different owner and correction.
The execution layer separates reasoning and implementation (L3A) from programs
that follow a known procedure (L3B).

![Six responsibility layers from human goals through specification, development rules, execution, independent verification, and delivery. Execution is split into L3A AI work and L3B deterministic work; a specification error found in verification returns to L1.](images/layers-en.svg)

*Locate the cause before retrying or changing models.* The names and order come
from `governance/framework.json` → `layers`; the routing rules describe who may
handle each cause. See [architecture](architecture.md).

## 3. Are a model's role and workload class the same?

A role describes the job: implementation, coordination or independent review.
A workload class describes the kind of task. The table shows the current default
**candidate** combinations for three roles. A circle is not a measured capability
or permission to act. The actual model and its tools still need suitable evidence
for the particular task. Other roles, including intake and human authority, are
described in the [concept guide](concepts.md).

![A matrix shows T0 and T1 as candidates for worker, coordinator and reviewer; T2 and T3 as candidates for worker and reviewer. D0 contains deterministic tools outside the model classes. No class grants authority.](images/roles-and-classes-en.svg)

*A powerful model can be a worker, and an inexpensive model can perform a bounded
task. Independent review still requires a separate identity and authority.* The
matrix is generated from `model_profiles.role_class_candidates`; it does not rank
named commercial products. See [model routing](model-routing.md).

## 4. What permits target completion?

The target needs accepted evidence for every required criterion and the required
audits. Blocking problems and findings with no agreed disposition must be handled.
Evidence must be authenticated and match the current source and policy. A separate
release authority then accepts that specific observed state.

![Required criteria, audit coverage, handled findings and current authenticated evidence feed a completion check. Missing conditions keep work open; satisfied conditions still require an independent release decision.](images/completion-en.svg)

*An optional improvement may be deferred with valid authorization and a review
deadline. Budget exhaustion, stale evidence and a quiet queue are not completion.*
See [continuation](continuity.md) and [policy and contracts](policy-contracts.md).

## 5. How are the Python components connected?

This diagram is for someone integrating or changing XDG's Python implementation.
The CLI and MCP entry points assemble the objects. `LocalHost` stores and executes
work; `Registry` reads the rules. The host calls supplied policy and evidence
verification functions. A model selector is optional: deterministic command
profiles do not need one.

![CLI and MCP assemble LocalHost, Registry, PolicyEngine and EvidenceAuthority. An optional QualifiedProfileResolver selects a model using Registry and EvidenceAuthority and returns the profile to LocalHost.run_once. The host starts a process for execution.execute_selected, which calls providers.run_profile. Arrows distinguish calls, supplied callbacks and selected inputs; none means inheritance.](images/dependencies-en.svg)

*These are composition and function-call relationships, not class inheritance.*
Only the main connections are shown. `QualifiedProfileResolver` uses both
`Registry` and `EvidenceAuthority`; it returns selection data to the host rather
than starting the execution function itself. The repeated `LocalHost.run_once()`
box shows what that same host does next: start a separate process for the selected
model. The real identifiers are in
[`core.py`](../devgov/core.py), [`host.py`](../devgov/host.py),
[`policy.py`](../devgov/policy.py), [`execution.py`](../devgov/execution.py),
[`providers.py`](../devgov/providers.py), [`cli.py`](../devgov/cli.py) and
[`mcp.py`](../devgov/mcp.py).

## Keeping the diagrams accurate

The English and Japanese SVG files are generated by
[`scripts/render_diagrams.py`](../scripts/render_diagrams.py), using the standard
library. It reads the canonical layer and role/class data, checks the named Python
classes/functions, and retains source metadata in each SVG. The completion and
process explanations are reviewed summaries; the generator does not prove their
semantic completeness or infer the entire call graph.

From the repository root:

```sh
uv run --locked --extra dev python scripts/render_diagrams.py
uv run --locked --extra dev python scripts/render_diagrams.py --check
```

`--check` compares the current generated SVG bytes without editing files. A change
to a diagram's meaning still needs review against the corresponding code and
contract. Each image also includes a title and a text description, and its meaning
does not depend on color.
