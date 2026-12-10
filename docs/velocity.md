# Decide what must be finished and what may wait

[English](velocity.md) | [日本語](ja/velocity.md)

Use this page when a team is spending too much time polishing low-value details,
or when an agent ends work while required functionality is still missing. XDG
supports a clear completion boundary: mandatory requirements must hold; some
optional work may be rejected or deferred under explicit conditions.

## Separate a required gap from an optional improvement

For a CSV exporter, preserving the promised records is a required behavior. A
faster implementation may be an optional optimization if the existing one meets
the agreed time limit. A failing required round-trip check cannot be reclassified
as optional merely because repairing it is difficult.

| Situation | Permitted decision |
| --- | --- |
| A required behavior or independent acceptance is missing | Keep the target open and repair or investigate. |
| A nonblocking defect or technical debt is within delegated risk limits | Repair it or obtain a scoped, expiring deferral. |
| A proposed improvement has insufficient value for this target | Reject it explicitly or keep it outside the required scope. |
| An uncertain idea needs an experiment | Define an isolated prototype, its question, limits and exit condition. |
| A command or session reaches its execution budget | Save unfinished work and resume or replan; do not mark it complete. |

Quality, continued development, authority and delivery time are all objectives.
Within the agreed requirements, minimize the whole time to an accepted result:
waiting, context retrieval, review, CI, rework and human interruption count too.
Code volume and a green but irrelevant test are not measures of delivered value.

## Choose the risk conditions before execution

A project's policy distinguishes an isolated prototype, a standard change and a
critical change. A prototype can test an assumption without claiming production
readiness. A standard change can allow limited debt. Critical work needs the
stronger evidence declared by its policy. An agent may not downgrade the profile
to avoid a failing check.

## Review existing rules, tests and code when changing them

Ask what would break or go undetected if you removed the item. Reuse the
cheapest sufficient check. Extend it for a new failure mode. Keep separate
checks when they protect different boundaries or require independent judgment.
For example, one table can cover overlapping and adjacent time intervals.
Keep the test that a real operation still fails without a grant.

Before consolidating, replay the old failure cases against the replacement
and compare the reasons for each decision. Retire an obsolete control only
after confirming its requirement has ended or identifying where it is now
enforced. Use the existing review to record the evidence and obtain any
required approval. A quiet check may protect against a rare failure.

Let tools handle deterministic checks and agents investigate within their
delegation. A host can group repeated notifications about the same unresolved
policy conflict, scope and policy version into one question. Show the affected
operations and the consequences of each choice. Recheck each operation and
keep independent evidence and required signatures bound to the exact request.
Track repeated questions and time spent waiting alongside escaped defects.

## Record a deferral that can be reconsidered

A deferral needs an owner, scope, reason, risk assessment, supporting evidence,
authorized approver, expiry or review deadline, exit condition and applicable
stage. It is a decision to tolerate a bounded gap, not a passing test. Mandatory
checks, unauthorized access, secret exposure and missing independent acceptance
cannot be waived by this mechanism.

XDG checks both individual deferrals and their combined count and risk. A changed
scope, expired approval or changed source can invalidate a deferral. The host
retains deferred work and its next review time instead of forgetting it when an
agent session ends. See [contracts and permissions](policy-contracts.md) and
[local host deferrals](local-host.md).

## Stop when the agreed outcome is accepted

Evaluate mandatory checks, review remaining risks, and choose among acceptance,
repair, an isolated experiment, authorized deferral or rejection. Continue while a
required gap remains. Stop optional polishing when the additional benefit no
longer justifies its cost. Escalate only decisions outside the team's delegation;
ordinary investigation does not automatically require a human interruption.

Track time to first feedback, total cycle time, cost, rework, waiting, escaped
defects and the age of deferred work. Establish project-specific baselines and
budgets rather than universal percentages. Parallel independent work, reuse
valid results for the same source, and use existing compiler or CI capabilities
before adding another service. [Continuation](continuity.md) describes how to
retain work while the current execution is paused.
