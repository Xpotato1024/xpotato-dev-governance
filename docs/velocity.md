# Decide what must be finished and what may wait

[English](velocity.md) | [日本語](ja/velocity.md)

When planning or reviewing a change, identify the promised outcome and choose
the risk profile before execution. A CSV export must preserve every promised
record. Further speedups can wait once the agreed time limit is met.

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

Compare the diff, context size, check time, rework, escaped faults, actual
questions and waiting time. Separate estimates from observations. Avoid quotas.

## Ask once about the same pending decision

Machines check deterministic facts. Agents investigate within delegation.
Keep independent acceptance separate. Send only unresolved policy choices
outside delegation to [L0](l0.md), with consequences and affected operations.
A host may group pending notices with the same `notification_key` until the
decision changes or expires. The key binds the full policy, request (ignoring
path order) and conflict assessment. Without a key, keep them separate. Reevaluate
each operation with its own evidence and signatures. A key grants no authority.
