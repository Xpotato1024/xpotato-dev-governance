# External review decisions

[English](external-review-resolution.md) | [日本語](../ja/maintainers/external-review-resolution.md)

This is a maintainer record for the external review of version 0.3.0 at
`49382f1`, received on 2026-12-10. It records the correction scope and decisions;
it is not a first-use guide or evidence that every framework principle is enforced.
Users should start with [getting started](../getting-started.md) and consult
[implementation status](../implementation-status.md) for supported behavior.

## Decisions

| Finding | Correction or decision | Remaining boundary |
| --- | --- | --- |
| First-use tokenization fetched remote data | Bundle the exact default `cl100k_base` data and encoding definition; verify its digest and preserve its MIT license. Count locally without hidden downloads. | Installation still needs Python dependencies or a prepared wheelhouse. Other named encodings need an explicitly prepared local cache; provider framing remains a separate reserve. |
| Public documentation required private development history | Move acceptance matrices, local audit history and maintainer performance material to a separate reading path. Lint public prose for project-internal obligation/capability/criterion references. | IDs inside explicit protocol examples remain useful. Lint does not establish reader comprehension. |
| Unmechanized norms did not constrain publication | Add an explicit trusted norm inventory and required independent acceptance to the existing action evaluator. Missing, stale or unmapped mandatory evidence blocks a configured action. | The host must call that evaluator with complete inputs immediately before acting. A library predicate does not install GitHub branch protection. |
| General L0 semantic conflicts were not detected | State that limit explicitly. Design a finite typed authorization subset before adding a general conflict checker. | Natural-language policy interpretation remains an independent review task. No general L0 conflict engine is claimed in 0.3.1. |
| CLI discovery and output were difficult | Explain commands/options and add optional `--pretty` JSON rendering. Preserve canonical automation output by default. | The initialization contract still contains 17 reusable records plus the project's own requirement. A smaller profile needs an explicit guarantee, not silent record removal. |

The tested offline behavior is **runtime counting after dependencies are installed**.
It is not a claim that an arbitrary disconnected machine can download Python,
`uv`, packages or model weights. The installed-wheel journey exercises a real
packet and qualified-model preflight with an empty cache and networking denied.
Tests do not skip counting or replace it with a tokenizer stub.

Independent review of the correction also found that a local tokenizer JSON
could carry truncation settings and undercount a complete packet. The adapter
disables truncation and padding for counting, preserves the selected tokenizer's
normalization and special-token processing, and records those effective options.
Nonzero BPE dropout is rejected because it makes repeated counts nondeterministic.
The regression uses the real optional tokenizer implementation in the development
test environment; it does not make that dependency mandatory for ordinary users.

## Where the publication gap was

The existing authenticated local host already required an independent reader
criterion for whole-product completion. The repository's PR workflow ran
mechanical verification, and its continuity workflow reported observations.
Neither consumed reader acceptance as a precondition of GitHub merge.

The correction introduces an [explicit norm assessment](../norms.md) in the
trusted `PolicyEngine` action path. Mechanical checks and independent acceptance
remain distinct, and both are required for a hybrid norm. Unclassified required
norms block. Receipts bind the full candidate source, stage/action, norm definition,
scope and reviewed languages. Full-source binding deliberately invalidates a
reader receipt after any source change; narrower dependency bundles are deferred.

The same review found an internal completion route that authenticated a release
receipt without invoking the action policy. Policy-backed completion now uses a
host-selected completion context and rechecks authorization on receipt ingestion
and refresh. That requirement persists in the host database, including before the
first completion receipt, so reopening the database without the authorizer cannot
downgrade it to authentication-only operation. Context changes, expired acceptance
and revoked review authority invalidate completion. Existing authentication-only
operation remains an explicitly limited mode; it does not enforce a norm policy.

Final CI also exposed a submission-time scheduling conflict: an authorized writer
could cross the next integer scheduling second during preflight, overlap its own
unstarted dependent checks, and become blocked without executing. For a
never-submitted intent, the store can retire only this program's movable future
reservations connected through currently unsatisfied dependency events, then
recheck all resource constraints in the same transaction. The same attempt and
fence are retained; subsequent unstarted work needs a new verified plan. Frozen,
overdue, live, unrelated and other-program reservations remain protected. A
remaining capacity conflict rolls back the retirement. This does not add blind
retries or promise automatic recovery from every scheduling delay.

The executor also selects work from the ledger's current ready set after committing
a plan. Capacity-deferred work waits until its recorded dispatch reevaluation time
within the existing run budget; dependency-blocked work does not repeatedly consume
the submission limit. Terminal blocked and uncertain attempts are not retried by
this wait path.

A trusted deployment must choose the policy and complete changed scope, maintain
the implementer ledger, retain review artifacts, and re-evaluate immediately before
the action. Ordinary fork CI must not receive HMAC keys: possession of a verification
key in this format also permits signing. Keep receipts and keys outside the
candidate. Repository required checks or a trusted merge controller must prevent
other routes if enforcement against arbitrary writers is needed.

**The 0.3.1 correction does not configure repository-wide GitHub enforcement.**
Do not describe the new assessment as an unavoidable platform gate. A deployment
that has not adopted a norm inventory reports that it is unconfigured; successful
legacy action checks do not become evidence of complete normative coverage.

## Typed L0: next design boundary

A first typed subset should use known principals, finite target/action/stage sets,
normalized paths or path-component prefixes, explicit validity intervals,
`permit`/`deny` effects, and authorized replacement or exception links. Arbitrary
Python predicates, regular expressions and unbounded priority integers would make
the initial conflict checker harder to explain and verify.

An explicit permit must not bypass existing grants, required checks, independent
acceptance or nonwaivable conditions. A low-authority rule cannot outrank L0 by
choosing a larger priority. Default denial and deny-overrides provide deterministic
evaluation, but a unique result does not mean the policy authors' intentions agree.
Report overlap witnesses separately from intentional restrictions and unresolved
conflicts. Unknown conditions remain blocked.

Models may propose interpretations and identify likely contradictions. A trusted
human or explicitly delegated governance authority adopts the interpretation;
the runtime then applies the adopted finite rules. This is consistent with the
framework's distinction between AI reasoning and mechanical authorization.

## Formal verification: bounded scope

Stabilize the semantics and reduced exhaustive/property tests first. Useful later
proof obligations include overlap detection within the chosen grammar, order
independence, denial monotonicity, non-amplifying delegation, preserved separation
of duties, and source/current-time-bound completion authorization.

Do not assert `done` implies all product criteria are accepted: a worker or a check
may finish without product completion. The theorem should concern the exact
completion-authorization decision at its evaluation time, including receipt expiry,
revocation and source changes. Bounded retries do not prove eventual product
completion or the availability of an external scheduler.

| Approach | Benefit | Trust or correspondence still required |
| --- | --- | --- |
| Python implementation plus proved reference model | Small proof surface and differential tests | Tests do not establish complete implementation equivalence. |
| Proved Lean function compiled for execution | Reduces duplicate algorithm implementations | Compiler, runtime, parser, FFI and caller integration remain trusted. |
| Untrusted proposal with a small checked certificate | Separates complex search from checking | Certificate meaning and checker/runtime correspondence must be established. |

Protect theorem statements **and** their definitions, imports, input normalization,
toolchain and CI theorem list. Check the transitive axiom dependencies of that fixed
list, not just occurrences of `sorry` or `native_decide` in edited text. Standard
Lean axioms must be distinguished from new assumptions. Consumer installation
must not acquire Lean or Mathlib merely to perform ordinary XDG checks.

[Cedar](https://github.com/cedar-policy/cedar-spec) is a reuse candidate if policy
needs grow into rich attribute-based authorization. Its Lean model and differential
testing are useful precedents. Its documented skip-on-error semantics need an
explicit fail-closed adapter for XDG; it is not a drop-in replacement for evidence,
independence and completion control.

## Corrections to the review's measurements

At `49382f1`, the 26 Markdown files under `docs/ja/` contained **120,921 Unicode
characters** and **269,071 UTF-8 bytes**. The approximately 270,000-character claim
appears to count bytes. This does not negate the readability issue; required reader
paths and unexplained assumptions are the relevant acceptance questions.

## Primary references

- [tiktoken encoding-file license clarification](https://github.com/openai/tiktoken/issues/92)
- [tiktoken encoding definitions](https://github.com/openai/tiktoken/blob/main/tiktoken_ext/openai_public.py)
- [Lean proof validation and axiom inspection](https://lean-lang.org/doc/reference/latest/ValidatingProofs/)
- [Lean trust boundary for compiled execution](https://lean-lang.org/faq/)
- [Cedar authorization semantics](https://docs.cedarpolicy.com/auth/authorization.html)
- [Cedar formal model and differential testing](https://github.com/cedar-policy/cedar-spec)
