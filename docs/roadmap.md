# Product boundary and further work

[English](roadmap.md) | [日本語](ja/roadmap.md)

XDG 0.2 implements the required product target in `governance/continuity.json`:
typed contracts, scoped context, trusted policy, actual verification, durable
continuation/recovery, qualified execution routing, independent completion,
installed CLI/MCP and product acceptance. The requirements and executable evidence
are mapped in [development acceptance](development-acceptance.md).

A checked-in implementation list is not a completion receipt. The durable host
requires independent criterion/audit observations for the current source and policy,
then a release-authority receipt bound to their observation digest. CI and the
installed-consumer journey are part of that evidence, not a substitute for the
independent capability inventory.

## Deliberate integration boundaries

Hub migration follows its own release cycle. XDG includes the pinned Node predicates
and an optional local host, so neither repository waits for the other's refactor.
A future Hub change can pin the XDG package, run parity tests, then remove replaced
Hub predicates. It need not copy the local SQLite host. See the [integration boundary](integration-boundary.md).

Operator-selected vendor accounts, model profiles, benchmark corpora and OS isolation
remain deployment configuration. XDG provides actual command/API transports and
qualified dispatch; it does not award qualification to a model based on its name
or include an account secret. Text APIs return reviewable artifacts; coding CLIs or
explicit harnesses perform code changes. See [model execution](model-execution.md).

## Optional optimization

OBL-010 covers further optimization after the accepted boundary. Candidate work
includes measured consolidation of Python/Node predicate implementations, larger
retrieval corpora, additional transports and distributed host adapters. None can
silently enter the mandatory target or excuse an existing required gap. New defects
become durable findings with severity, evidence, owner and explicit disposition.

Delivery speed is measured against the declared local/PR/release plans and product
fixtures. Additional controls or tests should address a demonstrated failure mode
or accepted requirement. No universal coverage percentage or unlimited polishing
loop is required. See [performance](performance.md) and [velocity](velocity.md).
