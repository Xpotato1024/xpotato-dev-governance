# Validate requirements and control who may accept them

[English](policy-contracts.md) | [日本語](ja/policy-contracts.md)

This reference is for developers connecting XDG's contract and permission APIs.
A **contract** makes a condition precise enough to check, such as “runtime must
not exceed the budget.” A **policy** decides who may perform or approve an action.
A **receipt** records a statement about a particular result and source; a signature
lets the host check who issued it.

These solve different problems. Correctly checking a value does not authorize a
change. A valid signature identifies a statement's issuer; it does not prove the
statement is true. For an overview, read [basic concepts](concepts.md). For a first
executable check, use [getting started](getting-started.md).

The first example below is self-contained after adding XDG to your
[Python application's environment](integration-boundary.md#import-xdg-from-python).
The authority
example illustrates an API and contains paths and IDs to replace; its empty
receipt list deliberately cannot accept a requirement.

In the policy reference, a *gate* is a required check before an action. A *waiver*
is a scoped, expiring exception authorized by an independent owner. *Debt* is
unfinished work retained under such an exception, with a limit and a date to
reconsider it. These terms do not let a mandatory failed check count as passed.

## Check a value against a contract

In this example, 1500 milliseconds fits within a two-second budget. Changing the
runtime to 3000 milliseconds makes validation fail. The declared owner of the
budget field is recorded separately from the value comparison.

`devgov.contracts` uses `jsonschema` Draft 2020-12 for structural validation.
A contract contains `schema_version: 1`, an `id`, a JSON `schema`, and optional
`authorities` and `constraints` arrays. Ordinary JSON Schema types, required
properties, enums, bounds and document-local references retain their standard
meaning. Schema resources are never retrieved over the network: both validation
of references and the resolver itself reject external resources. Dynamic
references are not supported. `format` remains a JSON Schema annotation rather
than an implicit external format-checking dependency.

```python
from devgov.contracts import quantity_schema, validate_instance

contract = {
    "schema_version": 1,
    "id": "RunBudget",
    "schema": {
        "type": "object", "additionalProperties": False,
        "required": ["runtime", "budget"],
        "properties": {
            "runtime": quantity_schema(["ms", "s"], minimum=0),
            "budget": quantity_schema(["s"], minimum=0, maximum=300),
        },
    },
    "authorities": [{"path": "/properties/budget", "owner": "governance_owner"}],
    "constraints": [{"id": "within-budget", "op": "le",
                     "left": {"ref": "/runtime"}, "right": {"ref": "/budget"}}],
}
result = validate_instance(contract, {
    "runtime": {"value": 1500, "unit": "ms"},
    "budget": {"value": 2, "unit": "s"},
})
assert result["status"] == "pass"
```

The snippet exits successfully without printing output. Changing `1500` to
`3000` makes the final assertion fail because the validation status is `failed`.

### Compare values with units

Quantities explicitly carry `{value, unit}`. `x-xdg-quantity` enforces allowed
units and canonical-unit bounds; `1500 ms` becomes `1.5 s` for comparison without
changing the input. The finite unit table covers time, byte sizes, dimensionless
values, counts, tokens, USD, length, mass and force. Unsupported units fail;
there is no guessed conversion. Boolean values are not numbers. Arithmetic uses
decimal values and dimension vectors; adding time to bytes or comparing a
quantity to an incompatible dimension fails.

Relations use `eq`, `lt`, `le`, `gt` or `ge`, with an optional nonnegative
absolute `tolerance` in canonical units for equality/non-strict comparisons.
Operands are finite numbers, quantity literals, `{ref: JSON_POINTER}`, or
`{op, args}` with `sum`, `difference`, `product`, `ratio`, `minimum`, `maximum`.
Depth, argument and total expression sizes are bounded. No `eval`, executable
schema or user-supplied function is accepted. Division by zero and missing
references fail validation. Authority paths refer to schema fields; overlapping
claims by different owners fail instead of silently selecting one owner.

`validate_contract(contract)` returns its canonical SHA256. `validate_instance`
returns instance and contract digests plus structured errors. The runtime APIs
raise `ValueError` for invalid contract definitions, and return `status: failed`
for a structurally valid contract whose instance does not conform.

### Generate matching schema and types

`generated_bindings(contract)` generates deterministic `schema.json` and
`bindings.d.ts` content. `write_bindings(contract, directory, check=True)` detects
missing or stale bindings without overwriting them. Generation embeds the
contract hash, so a bound or relation change invalidates the generated files
even if its TypeScript shape is unchanged. TypeScript expresses structural
types; quantities and derived constraints still require runtime validation.
Tuple and recursive TypeScript generation fail explicitly rather than emitting
misleading type declarations.

## Check who issued an observation

`EvidenceAuthority` reads a host-selected trust directory. Its `trust.json`
declares a project, principals, roles, target scope and active/revoked status;
per-principal random 256-bit signing keys reside in separate files. Creation
uses owner-only file permissions. `candidate_root` rejects a trust directory
inside the candidate checkout. Host CLI integrations must supply that root.
An existing directory is never overwritten during initialization.

```python
from devgov.policy import EvidenceAuthority

authority = EvidenceAuthority.create(
    "/path/outside/checkout/xdg-trust", "project-id",
    {"reviewer": {"roles": ["independent_reviewer"], "targets": ["product"]},
     "release": {"roles": ["release_authority"], "targets": ["product"]}},
    candidate_root="/path/to/checkout",
)
receipt = authority.sign("reviewer", {
    "target_id": "product", "revision": "candidate-git-sha",
    "snapshot": "registry-sha256", "kind": "obligation", "id": "OBL-001",
    "observation": {"state": "accepted", "receipts": []},
})
```

The empty receipts above illustrate signing only; they do not satisfy obligation
acceptance. The host still checks all required criteria and evidence references.
Signing injects the configured `project_id` and actor if absent. All payloads
bind project, target, revision, policy snapshot, kind, item ID and actor. The
envelope contains a canonical payload digest, issue/expiry times, key identity
and HMAC-SHA256 signature. Optional `source_sha256`, `evidence_sha256` and
`profile_digest` fields are validated and included in the signature.

### Verify identity, scope and freshness

`verify_receipt(envelope, expected_binding, now)` returns authenticated actor,
trusted roles, a copied payload, envelope digest and validity interval. Every
expected payload field must match exactly. `required_role` checks a role from
the trust store, and `implementers` prevents a reviewer from accepting its own
implementation. Obligation/audit/finding/model-evaluation receipts require an
independent reviewer; completion requires release authority. Waivers and replans
require a governance owner or human. Authorization receipts may be issued by
human/governance/specification owners, with the consuming gate checking the
specific authority required. A mechanical `verification` receipt requires a
runner or independent reviewer. Revocations and key rotation are reread before
each signing/verification operation. Expired, future, tampered, wrong-project,
wrong-target or wrong-policy receipts fail. A payload's claimed roles or
`verified: true` flag never confer authority.

The model router can pass `verify_receipt` directly as its evaluation verifier;
the durable host uses it to authenticate observations and revalidate expiry.
`verify_evidence_file(path, expected_sha256)` checks an actual artifact against
its signed digest when the host has the file locally. A signature authenticates
the principal's statement; it does not prove semantic correctness of the
artifact by itself.

This is an explicit local host trust boundary, not a sandbox against the same
OS user. Processes able to read a principal's key can sign as that principal.
An adversarial deployment must place reviewer keys and policy on an independently
controlled account/service, and expose only the necessary verification interface.
The core never makes that isolation claim merely because keys are outside Git.

## Decide whether an action or deferral is allowed

`PolicyEngine(trusted_policy, authority).evaluate(request, now, waivers,
active_debt, approvals)` evaluates a policy selected by the host. Candidate
requests cannot supply new grants. The policy binds `project_id` and `snapshot`
and declares scoped grants (`actor`, `actions`, `targets`, `paths`, `record_ids`,
`stages`, `profiles`, optional `expires_at`), protected paths, required gates by stage, risk profiles,
nonwaivable categories and cumulative debt budgets (`max_open`, `max_risk`).

A request includes project/target/revision/snapshot, actor/action, profile/stage,
paths, record IDs and implementer identities. Paths are relative, normalized,
non-glob paths; traversal and absolute paths are rejected. A scoped grant must
cover the whole action.

### Require the declared stage and check evidence

The stage must be explicitly declared as a key of `required_gates`, including
`"local": []` when local execution has no prerequisites. Grants without `stages`
or `profiles` are restricted to `local` and `standard`; other stages/profiles
must be explicitly granted. A request cannot invent a new stage or downgrade
an action to a weaker stage/profile outside its grant. Principal target scope
also limits an action grant, even if the grant uses a wildcard target.
Review, acceptance, policy/oracle changes and waivers
also enforce role and separation of duties. The `accept`, `review`, `waive`,
`change_policy` and `change_oracle` actions require an explicitly supplied,
nonempty `implementers` list even for unprotected paths. An omitted list is
unknown; an explicit empty list also fails this acceptance contract, consistent
with local-host initialization requiring at least one implementer. Ordinary
unprotected implementation requests do not make an independence claim and need
not supply that list. Standalone `EvidenceAuthority.verify_receipt` remains an
authentication primitive; callers must supply the applicable acceptance bindings.
A protected change needs an
independently signed authorization whose `request_sha256` equals the complete
request digest with only the `approvals` field excluded; a different path,
revision or action cannot reuse it. Its request must explicitly name a nonempty
`implementers` list maintained by the trusted host. A missing or empty list cannot
establish independence. The signer must differ from the requesting actor and
every listed implementer, hold a `governance_owner` or `human` role, and have a
scoped `approve_protected_change` grant covering the target, paths, record IDs,
stage and profile. That grant must still be valid when evaluated. An existing
governance role, implementation grant or waiver grant does not supply this approval
grant; policies that relied on role-only protected approvals must add it explicitly.
The protected-change gate does not currently accept `specification_owner` alone.

`evaluate_host_action(request, now)` adapts
the host's two-argument action callback by forwarding the signed envelopes in
`request.approvals` to the evaluator. The normal `evaluate` API accepts those
envelopes through its explicit `approvals` argument.

Required gate results arrive as `gate_receipts`, signed `verification` payloads
with gate ID, stage, source digest and `observation.status`. The request's
`source_sha256` must match, so a different dirty worktree cannot reuse a check
for the same commit. Plain strings such as `gates: {"CHK-001": "pass"}` are not
evidence. Missing/failed gates and declared nonwaivable conditions deny the
action before any waiver is considered.

### Bound exceptions and recheck their expiry

A waiver binds exact paths/record IDs, candidate/policy, profile and stage. It
must state category, risk, reason, owner, evidence reference, expiry and exit
condition, and be signed by an independent authorized principal. That signer
must hold a scoped `waive` action grant covering the signed target, paths,
records, profile and stage; a governance role alone does not grant every waiver.
Applying either a new waiver or active debt also requires the host's explicit,
nonempty implementer list, regardless of the requested action, so omitted
independence information cannot authorize an exception.
When the request includes `source_sha256`, both new waivers and active debt must
bind the same observed source. A profile's
`allow_deferred` list limits categories; a nonwaivable condition cannot be
waived. Active debt may have a different declared profile or stage from the
current action. Each entry is checked against its own profile, stage and
signer's grant, then all entries for the bound target/candidate/policy/source
count together. Valid signed active debt plus new waivers must stay inside both
count and summed-risk budgets. The host supplies the complete durable debt ledger;
the stateless evaluator cannot discover omitted debt. An expired entry must be
reconciled instead of silently discarded. A waiver never turns a failed test
into a pass, and an allowed action is not product-completion authorization.

Successful decisions expose `valid_until`, the earliest dated recheck boundary
among matching scoped grants, including the protected approver's grant, and
verified waiver, gate and approval expiries.
It is `null` when no dated boundary was involved. This is a conservative wakeup
deadline; a host must still revalidate on every scan because principals or
grants can be revoked before their scheduled expiry.

These checks make the chosen speed/quality boundary executable: bounded debt
and authorized deferrals are possible, while mandatory checks and independent
acceptance remain intact. Project-specific thresholds belong in the selected
policy, rather than universal hard-coded performance or risk numbers.
