# Scoped context and exact token budgets

[English](context.md) | [日本語](ja/context.md)

`Registry.context(paths, record_ids, budget)` selects active scoped records,
transitive dependencies and global policy. Superseded decisions stay retrievable
by ID without entering every task. Framework references resolve to canonical
sections or nested records. A missing mandatory dependency or overflow fails;
there is no lossy summary replacing a normative rule.

`xdg packet --task task.json --max-tokens 16000` adds a versioned task envelope:

```json
{
  "schema_version": 1,
  "id": "TASK-123",
  "goal": "Implement the approved CSV round trip",
  "base_revision": "BASE_GIT_COMMIT",
  "revision": "CANDIDATE_GIT_COMMIT",
  "snapshot": "CURRENT_REGISTRY_SHA256",
  "target_id": "product",
  "actor": "worker-a",
  "role": "worker",
  "risk_profile": "standard",
  "paths": ["src/csv.py"],
  "requirement_ids": ["REQ-PROJECT"],
  "check_ids": ["CHK-PROJECT"],
  "authorization_ref": "HOST_AUTHORIZATION_RECEIPT"
}
```

Use IDs and check plans from the selected project, not XDG's own project IDs.
The `snapshot` must equal `xdg validate` output. `authorization_ref` is a binding,
not a grant; actual execution still goes through the trusted policy evaluator.
Omitting an applicable check fails packet construction.

The default `tiktoken:cl100k_base` adapter counts the exact canonical serialized
payload with that encoding. It is not a claim to use every vendor's tokenizer,
nor does it include hidden provider framing. Supply a compatible exact tokenizer
when needed, or `tokenizers-file:/absolute/tokenizer.json` with the optional
`local-tokenizers` dependency. The tokenizer file hash becomes part of the count's
identity. Host model routing reserves output tokens and explicit framing capacity
in addition to the serialized input count.

A packet includes a content-addressed manifest. Save its `manifest` member and
pass it with `--previous manifest.json` to obtain changed/removed chunk IDs and
revision/policy invalidation. `xdg chunk record:CON-001 --sha256 HASH` retrieves
only the expected current chunk; stale hashes fail. History lookup is explicit.

`benchmark-context` takes independent task fixtures with `paths` and
`expected_ids`. It measures required-ID recall, selected/full registry tokens and
latency. A missing expected record fails; no fixed reduction percentage is
assumed. `scripts/benchmark_product.py` runs the repository's declared fixtures
and compares observed p95 timings to the versioned product budgets. This tests
known dependency recall, not semantic completeness of arbitrary future tasks.
