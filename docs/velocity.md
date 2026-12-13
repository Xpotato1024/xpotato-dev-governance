# Decide what must be finished and what may wait

[English](velocity.md) | [日本語](ja/velocity.md)

Use this guide if you plan or review changes and know what the user expects.
Start with the promised outcome and choose the risk profile before execution.
A CSV export must preserve every record in scope. Further speedups can wait
once the agreed time limit is met.

## Keep the completion boundary

Keep missing behavior or independent acceptance open. Repair it or investigate.
Isolate experiments with a question, limits and an exit condition. Never lower
the risk profile to pass. At a session limit, [save and resume](continuity.md).
Reject low-value optional work or stop polishing an accepted result.

For permitted debt, record owner, scope, reason, risk, evidence, approver,
stage, deadline and exit condition. [Policy](policy-contracts.md) checks both
individual and aggregate risk. The [host](local-host.md) retains review dates.
Recheck scope, source and expiry. Deferral cannot waive a mandatory check,
unauthorized access, secret exposure or missing independent acceptance.

## Simplify what you touch

When work repeats, costs rise or requirements change, ask what would break
or go undetected if you removed it. Use the existing review.

| Area | Try first | Preserve |
| --- | --- | --- |
| Rules and agent instructions | Point to one decision or automate a deterministic check | Authority boundaries and independent judgment |
| Code and dependencies | Reuse existing behavior or remove an unused path | Callers, compatibility and independent verifiers |
| Docs | Link to one reference for details | A runnable first task in each language |
| Tests | Share setup and table-driven cases | Each failure mode and its expected reason |

Before [merging or retiring records](context.md), trace their obligations.
Replay successful cases and old failures, including a deliberately broken
input or implementation where useful. Confirm where each guarantee survives
or who authorized its end. Inactivity alone proves little. For a remaining gap,
identify the extra protection, recurring cost and when it can be removed.

To claim an improvement, compare before and after under equivalent conditions.
Use measures that matter here: diff size, context size, check time, rework,
escaped faults, questions actually asked or waiting time. Report estimates
separately from observed results. Avoid quotas.

## Apply P01–P14 to a change

Use the existing principles below to decide what to do and what evidence to
retain. The table is a guide to applying the principles, not an extra approval
step. Evidence refers to the actual change under review.

| Principle | Apply it | Check the evidence |
| --- | --- | --- |
| P01 Contract First | Return to the intended outcome. Agree on what passes and fails before implementation. | A requirement links the outcome to a contract and a pass/fail condition. |
| P02 Single Source of Truth | Record each rule in one authoritative place; link to it or generate the rest. | Links resolve to that source, or regeneration matches the derived copy. |
| P03 Mechanical Enforcement | Let deterministic checks decide facts they can establish, not a model. | A valid case passes and a known violation fails for the expected reason. |
| P04 Separation of Responsibility | Keep human decisions about goals and authority, AI reasoning, tool execution and independent acceptance distinct. | The role map and operation record show who decided, executed and accepted. |
| P05 Test Strategy First | Before adding tests, choose the smallest checks that cover the required behavior and failures. Keep mandatory gates. | The test plan names its purpose, detection layer, expected result, coverage, trigger and time or resource budget. |
| P06 Architecture First | Check the whole affected workflow before fixing one component: callers, dependencies, data and authority boundaries. | An impact map and focused integration cases or equivalent evidence show what still holds. |
| P07 Traceability | Use stable IDs to connect requirements, decisions, components, checks and results. | Follow a requirement to its evidence and trace a failed check back to the affected requirement. |
| P08 Evidence-Based Completion | Close work only when evidence and the required authorization cover the outcome. A worker finishing is not enough. | Every mandatory condition has evidence for the candidate; missing evidence or acceptance leaves the work open. |
| P09 Independent Verification | Keep acceptance with someone other than the implementer; protect the checks and expected results from self-approval. | The authorized independent reviewer’s record identifies the candidate and what was actually checked. |
| P10 Context Engineering | Load current rules for the affected scope and their dependencies. Retrieve history when it answers a specific question. | Scoped context identifies the applicable rule and version without substituting retired history. |
| P11 Reproducibility | Record enough to repeat the check on the same candidate and conditions. | The evidence names the source, policy snapshot, environment and toolchain. |
| P12 Policy as Code | Enforce grants, approvals and exceptions outside the implementing agent. | Policy tests allow a scoped request and reject missing authority, expired grants and invalid exceptions. |
| P13 Resource-Aware Engineering | Choose the least costly option that meets quality and risk limits. | Use comparable before-and-after measurements such as check time, rework or questions to people; label estimates separately. |
| P14 Continuous Codification | Reuse, simplify or remove before adding. Preserve obligations, failure detection and independence. Record open improvements for a bounded review. | Use the diff and replay normal and known failure cases to show what was removed, what still holds and what any addition uniquely provides. |

A host that uses an [external norm catalog](norms.md) must review and
reapprove the affected catalog entries and norm definitions before adopting
changed wording. Generating the catalog grants no authority. Collect new
independent acceptance when the previous receipt no longer matches.

## Ask once about the same pending decision

Machines check deterministic facts. Agents investigate within delegation.
Keep independent acceptance separate. Send only unresolved policy choices
outside delegation to [L0](l0.md), with consequences and affected operations.
A host may group pending notices with the same `notification_key` until the
decision changes or expires. The key binds the full policy, request (ignoring
path order) and conflict assessment. Without a key, keep them separate. Reevaluate
each operation with its own evidence and signatures. A key grants no authority.
