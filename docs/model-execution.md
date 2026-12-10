# Configure and evaluate a model connection

[English](model-execution.md) | [日本語](ja/model-execution.md)

Use this reference to connect an existing coding CLI or a compatible text API.
First read [choosing models](model-routing.md) for the distinction between task
fit and authority. This page defines the configuration fields, evaluation data
and transport behavior used by an integration.

A profile describes one actual execution setup. Evaluation tests that setup on
representative work. Selection chooses among qualifying profiles. Execution then
calls the chosen transport, and the host separately checks permission. Installing
XDG does not log into a provider or provide a ready-qualified model.

For a complete local example and connection to saved work, use
[qualified host execution](qualified-host.md).

XDG separates a model's workload fit, task role, execution identity and authority.
A fast, qualified model can orchestrate routine work; a stronger model can be a
worker on one difficult subproblem. Deterministic D0 work bypasses model routing.
The catalog is a discovery aid, not a claim that a named model has passed this
project's evaluation suite.

## Describe the exact execution configuration

A profile pins `id`, `model_id`, `model_version`, `harness_version`,
`reasoning_effort`, `execution_channel`, `actor`, `roles`, `task_classes`,
`capabilities`, `context_tokens` and `transport`. Optional `data_policies`,
`max_concurrency`, timeout/input/output limits and explicit pricing complete the
execution constraints. The canonical hash of the entire profile is its
`profile_digest`; changing the model, quantization encoded in version, harness,
effort, transport or constraints invalidates old qualification.

For example, a locally served model can use this profile shape after replacing
the model/deployment identifiers with the actual pinned deployment:

```json
{
  "id": "local-scoped-worker",
  "model_id": "YOUR_SERVED_MODEL_ID",
  "model_version": "YOUR_WEIGHTS_REVISION_AND_QUANTIZATION",
  "harness_version": "xdg-text-http-v1",
  "reasoning_effort": "none",
  "execution_channel": "local_api",
  "actor": "local-worker",
  "roles": ["worker"],
  "task_classes": ["T2", "T3"],
  "capabilities": ["text"],
  "data_policies": ["public", "private-local"],
  "context_tokens": 8192,
  "timeout_s": 120,
  "transport": {
    "type": "openai_compatible",
    "base_url": "http://127.0.0.1:8000/v1"
  }
}
```

This example is intentionally unqualified. Set an explicit cost estimate or
usage prices before using it in cost-based evaluation; unknown cost is not zero.
Local inference may have no per-request vendor bill while still consuming time,
electricity and constrained capacity.

## Evaluate the configuration, then select it

`choose_profile(task, profiles, evaluations, availability, now,
verify_evaluation=authority.verify_receipt)` requires an actual trust callback.
Unsigned metrics, `verified: true` and model names cannot establish eligibility.
The task binds `target_id`, `revision`, `snapshot`, `task_class`, `task_family`
and `evaluation_suite_version`; its role, capabilities, context, data policy,
permitted channels and profile IDs are hard filters. Review profiles may not
use an implementer's execution identity.

Signed evaluation payloads have `kind: model_evaluation`, the exact profile hash,
independent evaluator and runner identities, issue/expiry times, a sample count,
an evidence reference and metrics. Required routing metrics are
`independent_acceptance_rate`, `contract_violation_rate`, `tool_failure_rate`,
`p95_end_to_end_s`, `cost_per_accepted_task` and `cost_unit`. The task specifies
minimum sample/acceptance thresholds, maximum violation/tool-failure rates,
cost and latency limits. A newer failed evaluation cannot be overridden by an
older passing evaluation of the same binding. Zero accepted samples never
qualifies, even if a caller sets an acceptance threshold of zero.

For qualified profiles, the objective is:

`cost_per_accepted_task + (p95_end_to_end_s + queue_delay_s) * cost_per_second`

`cost_per_second` is the project's chosen value of time in the same cost unit.
It defaults to zero (cost-first selection subject to the latency limit).
Fallbacks are the remaining qualified profiles in score order. An unavailable,
busy, stale, unqualified or out-of-policy model is never inserted as a fallback.
The result always keeps `permission_granted: false`; dispatch authorization is
checked separately by the host.

`run_evaluation(profile, suite, runner, oracle, now, expires_at)` actually runs
each declared sample, calls an independently controlled oracle, records output
digests, pass/violation/tool-failure counts, latency and explicit observed cost,
and returns an unsigned payload. The caller then reviews/signs it using the
evidence authority. A library callback called `oracle` does not itself establish
independence: keep its identity, code and key outside the implementing worker's
authority. The output records the evaluator and runner so self-acceptance is
rejected later.

For reuse across code commits, `task.qualification_binding` can pin a separate
benchmark corpus `{target_id, revision, snapshot}`. The suite version and exact
profile still match, and expiry/revocation still apply. This avoids rerunning
every model evaluation solely because an unrelated candidate commit changed.
Without that explicit corpus binding, evaluation binds directly to the task.

## Supported transports

`run_profile(profile, request, cwd=None, timeout_s=None)` executes one explicitly
selected profile. A request contains text `messages` and an optional
`max_tokens`. It never makes an implicit retry or upgrades a model's authority.
The default output-token cap is 4096 unless the profile specifies
`max_output_tokens`. The HTTP request always sends an effective cap, including
when the caller omits `max_tokens`; transport parameters cannot exceed it.
HTTP responses must name the requested model. If a provider returns a distinct
deployment identifier for the same pinned model, declare its exact value in
`transport.accepted_response_model_ids`; this list changes the profile digest
and therefore requires matching qualification. Missing/unexpected model IDs
are errors and cannot be credited to another profile's evaluation.

| Transport | Behavior |
| --- | --- |
| `command` | Executes configured argv with no shell; sends JSON or text to stdin. This accommodates existing authenticated Gemini/Claude/Codex or local-model CLIs without embedding their login flows. Exact `{model_id}` and `{reasoning_effort}` argv entries are substituted. |
| `openai_compatible` | Sends non-streaming text messages to `/chat/completions`, with the configured model and optional parameters; supports compatible local servers and DeepSeek. A response truncated by token limits or requesting tool calls is not a completed text result. |

Both transports use POSIX process facilities, including the bounded subprocess
around HTTP exchanges. Linux and WSL are acceptance-verified; macOS has not been
verified by the installed-consumer acceptance procedure. Deadlines stop the entire local
process group; output is capped. A timed-out HTTP request has an uncertain
remote outcome and is not automatically retried. HTTP redirects are rejected,
so credentials cannot be forwarded to a different URL. Remote plaintext HTTP
requires an explicit `allow_insecure_http`; loopback HTTP is supported directly.

HTTP credentials are configured as `api_key_env`, an environment-variable name.
Credential values are not put in observations, errors or argv. Command profiles
inherit common OS/CLI environment variables and only additional names explicitly
listed in `inherit_env`; their values are redacted from returned output. Commands
still run as the invoking OS user, so this is not a sandbox against hostile code.

`probe_profile` returns a profile-bound, expiring availability observation.
For commands it establishes executable presence, not completed login or model
access. For HTTP it checks `/models` without generating text. The host supplies
active concurrency/queue measurements before routing.

For a compatible provider, configure its base URL and exact model/deployment
identifier, then test the response contract. Consult that provider's current
specification and prices before creating a profile. XDG does not hardcode vendor
prices or assume that a mutable model alias identifies an unchanged deployment.

## Failure routing

`recovery_action` distinguishes implementation failure (L3A), execution failure
(L3B), specification/policy/oracle failures (L1/L2/L4) and delivery failures (L5).
Only a bounded L3A retry can propose a qualified model fallback. A broken tool,
conflicting contract or missing authority is not repaired by blindly switching
to a stronger model. Exhausted retries return to investigation/replanning while
unaffected work remains available to the host.

Tests use real subprocesses, a local HTTP server and real signed qualification
envelopes. They verify transport and routing behavior without pretending to
measure commercial-model quality. Live model qualification is created from the
operator's task corpus, selected endpoint and independently controlled oracle.
