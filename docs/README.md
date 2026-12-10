# XDG documentation

[English](README.md) | [日本語](ja/README.md)

Start with the [project README](../README.md) for installation and a short overview.
Every guide below has an English and a Japanese edition. Both explain the same
implementation; canonical machine-readable contracts and policy remain in
[`governance/`](../governance). Command names, IDs, JSON keys and license text are
not translated.

## Install, execute and operate

| Guide | What it covers | 日本語 |
| --- | --- | --- |
| [Standalone workflow](standalone-workflow.md) | Run declared checks, read exit codes and connect continuation to another host | [単独利用の手順](ja/standalone-workflow.md) |
| [Local host](local-host.md) | Durable state, external authority, claims, retries and independent completion | [ローカルホスト](ja/local-host.md) |
| [Operations](operations.md) | Scheduling, scan health, recovery and operating boundaries | [運用](ja/operations.md) |
| [Model execution](model-execution.md) | Command and HTTP profiles, actual transports and output handling | [モデル実行](ja/model-execution.md) |
| [Qualified host](qualified-host.md) | Qualification evidence, constrained routing and model-backed host phases | [適格性評価を使うホスト](ja/qualified-host.md) |
| [MCP](mcp.md) | Fixed-root stdio server, tools and host integration | [MCP](ja/mcp.md) |

## Understand the design

| Guide | What it covers | 日本語 |
| --- | --- | --- |
| [Architecture](architecture.md) | Roles, layers, diagnosis, trust and responsibility | [アーキテクチャ](ja/architecture.md) |
| [Contracts and policy](policy-contracts.md) | Typed contracts, grants, protected changes, evidence and deferrals | [契約とポリシー](ja/policy-contracts.md) |
| [Context](context.md) | Scoped dependency retrieval, exact token counts and invalidation | [コンテキスト](ja/context.md) |
| [Continuity](continuity.md) | Required gaps, audit coverage, reconciliation and termination | [継続開発](ja/continuity.md) |
| [Model routing](model-routing.md) | Workload classes, dated candidate catalog and qualification boundaries | [モデル割り当て](ja/model-routing.md) |
| [Velocity](velocity.md) | Delivery speed, risk budgets and explicitly authorized incompleteness | [開発速度](ja/velocity.md) |
| [Hub integration boundary](integration-boundary.md) | Independent ownership, pinned imports and future Hub migration | [Hubとの統合境界](ja/integration-boundary.md) |

## Develop and evaluate XDG

| Guide | What it covers | 日本語 |
| --- | --- | --- |
| [Verification](verification.md) | Test strategy, execution receipts, source fingerprints and limits | [検証](ja/verification.md) |
| [Development acceptance](development-acceptance.md) | Capability-to-evidence inventory and the installed consumer journey | [開発受入](ja/development-acceptance.md) |
| [Performance](performance.md) | Reproducible measurements and declared budgets | [性能](ja/performance.md) |
| [Product boundary and further work](roadmap.md) | Delivered scope, deployment inputs and optional optimization | [製品の範囲と今後の作業](ja/roadmap.md) |

See [AGENTS.md](../AGENTS.md) for agent-assisted development instructions and the
[Node package README](../packages/xdg-core/README.md) for the separate reference API.

## Maintaining both languages

When behavior, a command or a documented limit changes, update both editions in
the same change. Keep examples, machine identifiers and the scope of claims in
sync. Use the language link at the top of each page to compare editions. Generated
contracts and normative records remain authoritative; translated prose does not
create a separate policy source.

XDG uses [Apache License 2.0](../LICENSE). Attribution and imported-code provenance
are recorded in [NOTICE](../NOTICE) and [PROVENANCE.json](../packages/xdg-core/PROVENANCE.json).
