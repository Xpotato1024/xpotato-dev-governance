# Agent entry point

[English](AGENTS.md) | [日本語](AGENTS.ja.md)

Read the canonical registry and the applicable scoped context before changing a
candidate. Set up this checkout with `uv sync --locked --extra dev --python 3.12`.
Run `xdg validate`, `xdg context --path PATH` and `xdg plan --stage local` through
`uv run --locked --extra dev`; run the declared `pr` or `release` plan before delivery.
Check its report against the committed revision with `xdg verify --stage STAGE
--check-report FILE --revision SHA` ([handoff](docs/verification.md)).

Distinguish detection layer from causal layer. Never replace a mechanical check
with model opinion, weaken an oracle to pass a candidate, or self-authorize a
protected change. Keep independent work moving when one branch is blocked.
Authorization, external policy and independent acceptance remain separate from
model capability and task planning.

For human-facing documentation, apply CON-007. Name the intended reader and first
task; do not assume access to this development conversation or a sibling project.
Keep user guidance, operational reference and code-origin history on distinct
reading paths. Required license notices and actual compatibility limits must stay.
Execute the published first-use example itself. A reviewer without development
history must also explain the product, complete that path and interpret its result;
matching translations, runnable fixtures and green CI do not prove comprehension.

Only records explicitly marked `bootstrap: true` may seed another project. Do
not export project-specific permissions, model selections or source-path maps.
New local records are not reusable defaults unless that decision is explicit.

For XDG itself, ADR-003 records the user's implementation and merge delegation.
The required product inventory is `governance/development-target.json`; its
metadata cannot close an obligation. Record discoveries, run independent audits,
retain source-bound evidence, and use the external durable target to establish
completion. A worker exit, successful test, run budget or chat ending is not a
product completion signal. Reopen the target for required new findings.

Use `governance/framework.json` as authority. Apply P13/P14 to the diff:
[consolidate](docs/velocity.md) before adding, preserve distinct failures
and choose the cheapest sufficient declared plan. This entry point grants
no authority or isolation.
