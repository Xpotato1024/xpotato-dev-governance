# Velocity and bounded incompleteness

[English](velocity.md) | [日本語](ja/velocity.md)

Quality, continuity, governance and velocity are coequal design objectives.
Hard constraints are not tradeable by an agent. Within feasible choices,
optimize total lead time, including context retrieval, queueing, repeated
review, CI, rework and human interruption. Optimize time-to-accepted-value,
not tokens generated, code volume, or time to a green but incorrect PR.

Before execution select a risk profile and delivery target; distinguish
isolated prototype, standard change and critical change. A prototype may
validate an uncertain hypothesis without production readiness. Its target,
isolation, nonwaivable gates, and exit conditions must be explicit. A standard
change may defer a nonblocking defect or debt within delegated risk limits.
Critical changes require stronger evidence. The profile cannot be downgraded
merely to bypass a failing gate.

Classify incomplete work: optional scope, known nonblocking defect, debt,
unverified claim, deferred optimization, experimental assumption. Never
represent unknown as verified. Nonwaivable boundaries are in the canonical
policy; a release cannot omit mandatory contract/security/authority checks.
Deferrals require an explicit waiver with owner, scope, evidence, risk,
reason, authorized approver, expiry, exit condition and target stage. A waiver
is not a test pass. Expired or expanded scope invalidates it. Bound cumulative
debt as well as each individual waiver. No unilateral agent approval.

Decision procedure: identify mandatory obligations -> choose the least
expensive sufficient oracle -> evaluate hard gates -> assess remaining risks
and marginal value of additional work -> accept, repair, isolate, defer with
authorization, or reject. Stop polishing when acceptance is established and
additional effort is not justified. If requirements conflict or risk exceeds
delegation, escalate only the necessary decision. No unlimited retries.
Track cycle time, time to first feedback, total cost, queue wait, rework,
escalation rate, escaped defects, and debt age. No universal numerical
thresholds: establish measured project baselines and versioned risk budgets.

Use risk-tiered fast paths, parallel independent work, cached revision-bound
checks, deterministic context and incremental impact analysis. Avoid creating
a bespoke governance service where existing compiler/CI/policy tooling suffices.
Measure cost and benefit of a new control before making it mandatory.

Bounded incompleteness is an explicit, authorized disposition, not an implicit
permission to end the development loop. Distinguish target completion from
session termination and from healthy idle; reconcile expired deferrals.
