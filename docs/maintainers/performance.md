# Measure XDG overhead on the declared workload

[English](performance.md) | [日本語](../ja/maintainers/performance.md)

This is a maintainer guide for measuring XDG itself, not the speed or quality of
an LLM. Use it when a change might slow context retrieval, state comparison or
local work scheduling. For application check results, use
[running checks](../standalone-workflow.md).

A p95 timing is the value below which approximately 95% of the recorded samples
fall. Compare measurements on the same fixture and environment before concluding
that a change is faster. This benchmark's limits are project-specific.

Run the product benchmark from an XDG checkout with its declared dependencies:

```sh
uv run --locked --extra dev python scripts/benchmark_product.py --root . --output .evidence/product-benchmark.json
```

The script uses the actual repository, registry, tokenizer and Git source digest.
It performs no model/API calls and never accepts an obligation or target. SQLite
state is created in a temporary directory outside the checkout. The output is
local measured evidence for independent review, not a signed acceptance receipt.

## Measurements and gates

The default run warms each operation twice and records 20 measured repetitions.
It retains every sample, median, minimum, maximum and nearest-rank p95
(`ceil(0.95 * n)`). Repetitions and warmups are explicit CLI options. A gate fails
when the measured p95 exceeds its existing budget in
`governance/development-target.json#/performance_budgets`; the benchmark does not
change the budget to accommodate a result.

| Operation | Measured work | Declared gate |
| --- | --- | --- |
| Context packet | Scoped/dependency context, revision/policy binding, content hashes and exact tokenizer count | `context_fixture_p95_ms` |
| Reconciliation | The actual product target with unknown observations | `reconcile_fixture_p95_ms` |
| Host sync | Source hashing, durable SQLite reconciliation and queue/event writes | Reported measurement |
| Host status | Source/receipt evaluation without committing state or refreshing the heartbeat | Reported measurement |
| Host tick | Actual `run_once` without an execution profile: reconciliation and queue selection, with no dispatch | `host_tick_fixture_p95_ms` |

The tokenizer initialization time is reported separately from warm measurements.
Payload token count is checked against the actual selected tokenizer. Provider
message framing and generated output tokens are outside this local payload count.
The default is the explicit `tiktoken:cl100k_base` encoding; it is not advertised
as every provider's tokenizer. A supported local tokenizer file may be selected.

The retrieval fixture declares expected active records independently of the
returned result. Missing records fail the recall check. Selected token count and
the actual complete registry's token count are reported together. This fixture
does not establish recall for unmodeled dependencies or every possible task.

Git HEAD and actual source digest are recorded before and after the benchmark.
A source change during measurement fails the overall result. Python/platform
details, registry snapshot and the exact budget source are included. These are
measurements on the recorded local fixture, not a claim about distributed-host
scalability, arbitrary repository sizes, API latency or LLM speed.

The configured PR stage budget is compared with the declared maximum separately.
This is a configuration check, not a timing measurement. Actual full-stage time
and individual timeout outcomes are in the `devgov verify` receipt.

## Capability traceability

The same script checks `governance/development-target.json`: every declared
capability must reference an existing obligation and at least one existing
Python test/acceptance entry point that a declared stage executes. All required
obligations must be covered. Duplicate IDs, dangling files, external paths,
syntax errors and documentation-only verification fail the inventory check.
Document references remain supplementary context and must also exist.

This validates traceability and runnable entry points only. It does not infer
test coverage from filenames, run the test suite itself, or treat a tracked
`state: accepted` label as proof. Independent, current, source-bound evidence
and the external completion controller still determine acceptance. The inventory
test explicitly checks that metadata cannot authorize completion.

The documentation capability, CAP-13, has a separate acceptance path. The
installed-consumer check executes the published first-use example through
`scripts/check_documentation.py` and checks links, language pairs and generated
diagrams. Those are consistency and execution checks. Independent reader review
under CON-007 / OBL-008-AC2 must still establish whether the explanation can be
understood without the development conversation; timing results and inventory
coverage cannot establish that. See [development acceptance](development-acceptance.md).
