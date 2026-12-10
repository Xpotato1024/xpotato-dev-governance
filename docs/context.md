# Give a task the rules it actually needs

[English](context.md) | [日本語](ja/context.md)

Use context selection when an agent needs to change one part of a project without
receiving every old conversation, unrelated decision or another project's rules.
XDG selects the current requirements and policies that apply to the requested
files, then adds their recorded dependencies. It does not judge the relevance of
arbitrary chat history automatically.

## Inspect the selected records first

After [initializing a project](getting-started.md), run `xdg context` for a file you
intend to change. Replace the paths below with your project and an actual file:

```sh
xdg --root /path/to/project context --path src/csv.py
```

The JSON output identifies the affected components, selected records, applicable
checks and registry snapshot. A snapshot is the hash of the current set of rules;
it lets a later step detect a change to those rules. A record is a requirement,
policy or decision with an ID and scope. Inspect whether the returned records
actually cover the task before sending them to a worker.

The library entry point is `Registry.context(paths, ids, limit=None)`. It
includes active records, required dependencies and project-wide policy. `limit`
is a byte budget; token-bounded packets are described below.
An unknown required dependency or size overflow fails instead of silently dropping
information. The graph can only follow dependencies that someone recorded.

Before editing an active record, run `xdg impact ID`. It lists the record and
its transitive dependents (`affected`), their `checks` and directly linked
`obligations`. Follow further obligation dependencies separately.

To consolidate, mark old records `superseded`. Set the successor's `supersedes`
to one ID or a nonempty list of distinct IDs of the same kind. Each predecessor
has one successor and cycles are invalid. For retirement without replacement
set `status` to `retired`. Both retirement and a multi-record merge require a
nonblank top-level `rationale`. Update live references and run `xdg validate`.
History remains in `xdg record ID`, outside active context. Validation checks
links. [Review the guarantees](velocity.md) and obtain any required approval.

Selected records that name a `contract_file` include the complete validated typed
contract in `resolved_contracts`, including its schema, ownership declarations
and arithmetic constraints. Applicable check IDs also have full execution
definitions in `check_definitions`. These contents count toward the same byte
and token budgets. Missing contracts fail validation; contract references are
restricted to registered `governance/contracts/ID.json` files within the repository.
Symlinked contract files are rejected.

## Separate reusable rules from project history

A new project needs its own goal, checks, execution permissions and model profiles.
It must not inherit another project's approval to merge or publish, its local
machine paths, or its model preferences. The initializer supplies reusable rules;
XDG-specific authorization records and its reference model catalog are not
consumer permissions or configured models.

Keep historical decisions and imported-code provenance retrievable where needed,
without making them prerequisites for ordinary use. Adding all related words to
a context packet does not improve its correctness. Review the selected scope and
its assumptions as well as the size of the packet.

## Build a version-bound task packet

For a worker or host integration, `xdg packet --task task.json --max-tokens 16000`
combines selected context with the task's identity, goal, source revisions and
check plan. The following is a field example, not an already authorized task:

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

Use the target project's record and check IDs. Replace the revision placeholders
with actual Git commits and `snapshot` with the value from `xdg validate`.
`authorization_ref` names a separate authorization record; writing that name does
not grant permission. The host still checks authority before execution. Omitting
an applicable check makes packet construction fail.
Additional registered check IDs explicitly requested by the task also include
their full definitions and chunks, even when they are outside the affected scope.

## Count the payload without hiding missing information

The default `tiktoken:cl100k_base` adapter counts the exact serialized packet for
that encoding. It does not claim to reproduce every provider's tokenizer or
hidden message framing. Select a compatible tokenizer when required.

The optional `local-tokenizers` dependency also supports
`tokenizers-file:/absolute/tokenizer.json`. XDG disables saved truncation and
padding settings for counting, so a short maximum length cannot hide required
input and batch padding cannot inflate the payload count.

The tokenizer's normalizer, pre-tokenizer and post-processor remain active, including its
configured special tokens (`add_special_tokens: true`). XDG leaves the source
JSON unchanged. Metadata retains its original file hash and separately records
the effective counting options and their configuration hash. Model routing
reserves output and provider framing space in addition to the counted input;
tokenizer special tokens do not account for hidden provider framing.

Nonzero BPE dropout is rejected because it can make repeated counts of the same
input differ. Export an inference tokenizer with dropout set to `null` or `0`;
XDG does not silently change the selected model's dropout setting.

The default encoding's vocabulary is bundled with XDG and checked against its
upstream SHA-256. Token counting works on first use without a network connection
or a tokenizer cache. This applies after XDG and its Python dependencies have
been installed; an offline installation still needs those package artifacts.

Other supported `tiktoken` encodings use only local, hash-verified tokenizer data.
To use one offline, prepare its cache on a connected machine. This example pins
the upstream definition version recorded in XDG's
[tokenizer provenance](../devgov/tokenizer_data/PROVENANCE.json):

```sh
TIKTOKEN_CACHE_DIR="$PWD/tokenizer-cache" uv run --with tiktoken==0.14.0 python -c 'import tiktoken; tiktoken.get_encoding("o200k_base")'
```

Copy that directory to the offline machine, set `TIKTOKEN_CACHE_DIR` to its new
location and select `--tokenizer tiktoken:o200k_base`. If the required data is
missing or corrupt, XDG reports how to prepare it and stops; it neither downloads
data nor estimates the token count. Packet metadata identifies the tokenizer
definition, vocabulary digest and data source.
XDG uses pinned definitions for the seven standard tiktoken encodings; it does
not run third-party tiktoken plugin constructors. For another exact tokenizer,
use a compatible local tokenizer JSON through `tokenizers-file`.

A packet includes a `manifest` that identifies chunks by content hash. Save that
member and pass it through `--previous manifest.json` to find changed or removed
chunks and source/policy invalidation. `xdg chunk record:CON-001 --sha256 HASH`
retrieves a current chunk only if its expected hash matches. The ID and hash must
come from the selected project's manifest, not a copied example.

The manifest also contains `contract:ID` and `check:ID` chunks. Retrieve them with
the same `xdg chunk` command and expected hash. A contract or check definition
change invalidates its chunk and the policy snapshot even when the referring
record has not changed. Unrelated contracts are not added to the scoped packet.

## Check whether retrieval covers known tasks

For maintainers, `benchmark-context` accepts independent fixtures with `paths`
and `expected_ids`. It reports whether all expected records were retrieved,
selected/full registry token counts and elapsed time. A missing expected record
fails; a fixed percentage of token reduction is not assumed.

`scripts/benchmark_product.py` applies XDG's own fixtures and timing budgets.
Those checks show retrieval for the modeled tasks. They cannot establish that an
unrecorded requirement or a future task will be understood correctly. See
[performance measurement](maintainers/performance.md) and [basic concepts](concepts.md).
