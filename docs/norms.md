# Require independent acceptance for a policy norm

[English](norms.md) | [日本語](ja/norms.md)

This guide is for administrators connecting XDG to an execution or release host.
Use a norm gate when a requirement includes judgments that a successful test
cannot establish, such as whether a new reader understands a public guide.
The host must already control its [policy, identities and grants](policy-contracts.md).

## Inspect the declared coverage

Replace these paths with your project and external policy locations:

```sh
xdg --root /work/project norms --policy /srv/xdg/policy.json
```

This command needs no signing keys. `status: configured` means that the policy
declares norms and their verification methods. `coverage_claim: declared_norms_only`
means that the inventory covers those declarations; it does not establish that
every relevant requirement has been included. The command grants no permission.

An existing policy with neither `norms` nor `required_norms` reports
`status: not_configured`. Its previous authorization behavior remains available,
but the output makes no norm-coverage claim. Adding only one of these fields, an
unknown mode or an unknown required norm ID is a configuration error.

## Add norms to the trusted policy

Add the following fields to the host-controlled policy, retaining its existing
grants, risk profiles, protected paths and other mandatory gates. This example
requires both a signed documentation check and a reader review before PR and
release actions. The local stage has no mandatory norms.

```json
{
  "required_gates": {
    "local": [],
    "pr": ["documentation-structure"],
    "release": ["documentation-structure"]
  },
  "norms": {
    "public-guide": {
      "statement": "Public guidance can be used without private development history.",
      "source_ref": "framework#/documentation",
      "mode": "hybrid",
      "check_ids": ["documentation-structure"],
      "criteria": [
        {
          "id": "reader-journey",
          "statement": "A new reader completes the first-use path and explains its result and limits.",
          "languages": ["en", "ja"]
        }
      ]
    }
  },
  "required_norms": {
    "local": [],
    "pr": ["public-guide"],
    "release": ["public-guide"]
  }
}
```

| Mode | Required definition | Effect when required at a stage |
|---|---|---|
| `mechanical` | Nonempty `check_ids`; empty `criteria` | Every named signed check must pass. |
| `independent` | Empty `check_ids`; nonempty `criteria` | Every criterion needs valid independent acceptance. |
| `hybrid` | Both lists nonempty | Both kinds of evidence are mandatory. |
| `unmapped` | Both lists empty | The action is blocked until the policy defines how to enforce the norm. |

Every norm has exactly the five fields shown above. Each criterion has exactly
`id`, `statement` and a nonempty, duplicate-free `languages` list. Check IDs must
also be declared in the policy's `required_gates`. `required_norms` must name
every declared stage, including stages with an empty list. A declared but
nonrequired norm remains visible in the inventory without blocking that stage.

The statement and criterion text define what the reviewer accepts. `source_ref`
records their origin; XDG does not fetch that reference or infer its meaning.
Keep the statement complete and update the trusted policy when its meaning
changes. This feature does not detect contradictions between natural-language
principles.

## Collect the independent review

1. The host freezes the project, target, revision, policy snapshot, full source
   digest, action, stage, affected paths, record IDs and complete implementer
   identity set. Use the same complete source snapshot used by the execution
   host, rather than a documentation-only digest.
2. The runner supplies signed `verification` receipts for the mechanical checks
   in `request.gate_receipts`. A plain `pass` field is insufficient.
3. A reviewer who did not implement the target performs each criterion in every
   listed language and retains the review artifact. That principal needs the
   `independent_reviewer` role and a scoped `accept` grant covering the target,
   paths, records, stage and risk profile.
4. Only after that review succeeds, the reviewer-controlled signer creates one
   `norm_acceptance` receipt per criterion. Its `evidence_ref` identifies the
   retained artifact, and `evidence_sha256` hashes its actual bytes.

The following example assumes the trusted host has already prepared its policy
and complete action request, and that the independent review artifact exists.
Use the [Python application environment](integration-boundary.md#import-xdg-from-python)
for the snippet. Run signing code only where the reviewer controls the signing identity.

```python
import hashlib
import json
from pathlib import Path

from devgov.norms import norm_acceptance_binding
from devgov.policy import EvidenceAuthority

policy = json.loads(Path("/srv/xdg/policy.json").read_text())
request_path = Path("/srv/xdg/request.json")
request = json.loads(request_path.read_text())
artifact = Path("/srv/xdg/evidence/reader-review.json")
payload = {
    **norm_acceptance_binding(policy, request, "public-guide", "reader-journey"),
    "status": "accepted",
    "evidence_ref": str(artifact),
    "evidence_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
}
authority = EvidenceAuthority("/srv/xdg/trust", candidate_root="/work/project")
receipt = authority.sign("reviewer", payload, ttl_s=3600)
request["acceptance_receipts"] = [receipt]
request_path.write_text(json.dumps(request, ensure_ascii=False))
```

For several criteria, collect every receipt in `acceptance_receipts`; one receipt
does not cover another criterion. The helper calculates the definition, scope and
implementer hashes, and sorts the exact language set. It does not conduct or
approve a review. The signer can record `status: rejected`, but that receipt
cannot satisfy the gate.

## Check immediately before the action

```sh
xdg --root /work/project policy-check --policy /srv/xdg/policy.json --request /srv/xdg/request.json --trust-dir /srv/xdg/trust
```

Exit code `1` with `allowed: false` blocks the requested action. Inspect
`norm_assessment.reasons` and the per-criterion statuses to find missing, invalid
or unmapped requirements. Exit code `0` with `allowed: true` means the supplied
request passed the selected policy at evaluation time. The host must still
enforce that decision immediately before the actual action and respect
`valid_until`. `program_completion_authorized` remains `false`.

`policy-check` evaluates the bindings supplied in the request. It does not
recompute the current Git revision or source digest, discover changed files, or
construct a complete implementer ledger. The trusted host must derive those
values from the actual candidate and perform an expected-head check before the
side effect. Re-evaluate if the source or authority changes. Binding a receipt
to a digest cannot detect a caller falsely claiming that the digest is current.

`PolicyEngine.evaluate_host_action()` applies the same gate as `evaluate()`.
Existing scoped grants, independent protected-change approvals, nonwaivable
conditions and other mandatory gates still apply. `xdg verify` alone does not
issue independent acceptance or release permission.

For local-host target completion, also configure the trusted
[`completion_contexts` map](local-host.md#configure-completion-when-upgrading-a-policy-backed-host).
The host uses that scope for completion dispatch, signed completion ingestion
and subsequent scans. Include the context hash and required gate/acceptance
receipts in the release authority's signed completion payload. Previously
policy-backed hosts must migrate that configuration and reissue old unbound
completion receipts. Removing configuration on restart does not disable a
registered policy requirement. The host's `completion_policy_mode` distinguishes
this enforcement from explicit legacy authentication-only acceptance.

## When acceptance must be collected again

A receipt binds the project, target, revision, policy snapshot, full source
digest, stage, action, complete norm definition, criterion ID, exact languages,
sorted request paths and record IDs, and sorted implementer identities. Changing
any bound content invalidates it. This first version also invalidates a guide
review when other source files change; documentation-only reuse is not supported.
Receipt and reviewer-grant expirations both bound `valid_until`.

Missing, duplicate, unknown, tampered, expired, revoked or self-issued acceptance
cannot satisfy the gate. Every mandatory norm requires a nonempty implementer
list. XDG cannot determine whether the host omitted a real contributor or a
relevant file; the trusted host must supply that complete information.

Keep policies and signing keys outside the candidate checkout. Use account and
process isolation so implementers cannot read reviewer keys, and never put those
keys in untrusted PR jobs. HMAC authenticates the configured signer's claim. It
does not prove comprehension, establish real-world independence, or retain and
inspect the referenced artifact. The host owns those responsibilities and must
validate retained artifacts against their digests when relying on them. This
configuration does not install GitHub branch protection or intercept actions
that bypass the host.

## Find gaps in the list of mandatory norms

Run these commands at the project root. Replace the policy path with the host's external file.

```sh
xdg norm-catalog --stage pr --stage release --pretty
xdg norms --policy /srv/xdg/policy.json --check-framework --pretty
```

The first command proposes a `norm_catalog` from the current principles and documentation rules. XDG itself has 14 principles and eight documentation rules. Each entry includes `source_ref`, `statement` and `required_stages`. An operator reviews stage assignments and adopts the approved baseline in external policy. Generating entries changes no requirements or permissions.

The second command reports additions, deletions, reference drift and wording changes in `framework_comparison`. It also compares the external catalog with `required_norms` in both directions and checks gate registration in `coverage.stages`. Coverage without a catalog is unconfigured. With `--check-framework`, missing configuration or drift also returns exit code 1.

With a catalog, `coverage_claim` is `host_catalog_only`. Missing or unmapped mandatory entries block actions at the affected stage. Framework comparison is a separate audit. Include it as a required signed gate if source parity is a publication condition. Consistent mappings still require the actual evidence. See [controlled merges](l0.md).
