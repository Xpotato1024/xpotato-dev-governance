# Verification architecture (draft)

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
