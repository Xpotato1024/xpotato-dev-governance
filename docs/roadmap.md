# What XDG provides and what you configure

[English](roadmap.md) | [日本語](ja/roadmap.md)

XDG 0.4 provides a command-line tool and libraries for recorded requirements,
repeatable checks and evidence-based development decisions. It also supplies an
optional local controller that can keep work and resume it after a process stops.
It is not a preconfigured, autonomous development service.

Use [getting started](getting-started.md) to run your first check. This page explains
which additional pieces are needed as your workflow grows.

## Choose how much to adopt

| Use | Supplied by XDG | Still chosen by the project or operator |
| --- | --- | --- |
| Record a requirement and run its checks | Initialization, registry validation, planning and actual check execution. | A useful requirement, implementation and acceptance command. |
| Give an agent focused instructions | Scoped record retrieval, version bindings and exact selected-tokenizer counts. | Accurate dependencies and an adequate task description. |
| Resume work across sessions | SQLite work queue, expiry handling, bounded retries, review work and completion checks. | Host-owned policy, trusted identities, executable profiles, timers and monitoring. |
| Choose and invoke a model | Profile validation, qualified selection, command/compatible HTTP transports and output records. | Accounts, current deployment IDs, representative evaluation tasks, costs and an independent judge. |
| Accept or release a result | Evaluation of source-bound checks, independent observations and completion conditions. | Trusted evidence acquisition, the independent decision and permission to deliver. |

Text API calls produce reviewable text artifacts. Applying a generated patch or
running a tool loop requires an explicitly configured command harness. XDG does
not install an account, include provider credentials, qualify a model by name or
create OS isolation. See [model execution](model-execution.md) and
[integration choices](integration-boundary.md).

## Understand the current operating boundary

Installed-consumer acceptance is verified on Linux and Windows through WSL.
The local controller is a single-machine implementation. It uses external policy
and keys, but commands with the same OS permissions can still access what that
account can access. Use a stronger execution boundary for hostile workers.

The separate Node package evaluates evidence and assignment snapshots. It covers
different functions from the Python package; consumers only need the runtime for
the interface they use. Its code origins are a maintainer concern, described in
[code origins](maintainers/code-origins.md).

A feature list is not proof of a particular project's completion. Current source,
checks and independent acceptance determine that result. Maintainers can inspect
XDG's own requirements and evidence mapping in [development acceptance](maintainers/development-acceptance.md).

## Keep further work bounded

Possible improvements include additional transports, larger context-evaluation
corpora and distributed host adapters. They need an explicit scope and evidence
of value before becoming mandatory. A newly discovered required defect remains
work even when optional optimization is deferred.

Measure delivery time and resource use with the project's declared checks and
representative workflows. Add a new control for a demonstrated failure or accepted
requirement; do not require unlimited polishing or a universal coverage target.
See [performance measurement](maintainers/performance.md) and [completion versus deferral](velocity.md).
