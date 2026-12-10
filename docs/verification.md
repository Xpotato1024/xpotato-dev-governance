# Verification architecture

[English](verification.md) | [日本語](ja/verification.md)

Define review acceptance criteria and test strategy before writing tests.
Mechanical obligations must be executed, semantic obligations independently
reviewed. Findings should include requirement/contract ID, candidate revision,
location, evidence, severity, cause hypothesis, disposition, reviewer and
unverified scope. No pass-by-opinion, hidden skipped check or self-approval.

Static: type, lint, schema, dependency boundaries. Unit: local logic,
invariants and edge cases. Integration: actual component/protocol boundaries.
E2E: critical journeys only. Acceptance: independent requirement oracle at
the lowest adequate level. Nonfunctional: performance, resource, security and
reliability. Define purpose, coverage, fixture/oracle ownership, mock vs real,
execution trigger, time/concurrency budget, flake handling and retry policy.
Test duplication is justified only by distinct fault detection. Coverage
metrics alone do not establish correctness.

Fast local checks; PR checks chosen conservatively by affected contracts;
full trusted merge/release checks unless policy proves equivalent evidence;
scheduled expensive checks. Unknown impact -> conservative expansion.
Track CI queue/run time, flaky rate, false pass/fail, escaped defects and
rework. Evidence must pin candidate commit, base policy, environment, commands,
exit status, results, and independent approval. A local green check is not a
release authorization. Protect policy and oracle from candidate edits.

Bootstrap check IDs, stages and timeout budgets live in governance/project.json.
They are project-specific provisional settings, not universal requirements.

## Local execution adapter

`python3 -m devgov verify --stage pr` executes every declared check in order,
without a shell, substituting the current interpreter for `{python}`. Each
check and the stage have a timeout; unused checks after the stage budget runs
out are recorded as `not_run`. Nonzero exits, missing commands, timeouts,
residual child processes and stdout/stderr exceeding 1 MiB per stream are
nonpass results. Other checks continue while the stage budget permits.

The adapter creates a unique run directory with bounded logs and an atomically
written `result.json`. Receipts record argv, actual exit status, timestamps,
durations, log hashes, registry snapshot, Git HEAD and source fingerprints before
execution and after each check. Dirty worktrees are supported and identified
explicitly; observed source or HEAD changes prevent an overall pass, even if a
later check restores the original content. Files tracked by Git and nonignored
untracked files are fingerprinted, including deletions and executable modes.
Ignored dependencies and external symlink targets are outside that fingerprint.
Submodules and special source files are unsupported.

Execution uses POSIX process facilities. Linux and WSL are acceptance-verified;
macOS has not been verified by the installed-consumer acceptance procedure. This
optional local host adapter runs trusted project commands with the invoking user's permissions. It provides
local observations, not an immutable sandbox, attestation or semantic acceptance.
A change restored inside a single check can escape snapshot comparisons.
`overall_approval` and completion/authentication flags remain false. CI uses this
same declared plan and preserves receipts as an artifact on success or failure.
