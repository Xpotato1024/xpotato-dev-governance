# Connect evaluated models to saved work

[English](qualified-host.md) | [日本語](ja/qualified-host.md)

Use this advanced integration guide after you understand
[model profiles](model-execution.md) and [the local host](local-host.md). It joins
three pieces: a saved work queue, evidence that a model configuration can perform
the requested work, and permission to execute that work.

The configuration example describes the fields you must supply. The final
credential-free example is executable and uses a small Python fixture in place
of an LLM, so you can inspect selection and queued review without a paid account.
It does not qualify any real model. If you only want to run a check, use
[getting started](getting-started.md) instead.

`xdg host run --routing /absolute/host-state/routing.json` connects task selection,
independent qualification, actual provider execution and the durable review queue.
The routing file, action policy, authority keys and host database belong outside
the candidate checkout. Install XDG in the Python environment that runs the host;
the host invokes the same interpreter's `devgov.execution` module.

## Prepare the routing file

The routing file tells the host which phase may run, which profiles exist, which
evaluations support them, and whether they are available now. It contains five
required fields:

| Field | Contents |
| --- | --- |
| `schema_version` | `1` |
| `phases` | Host phase configurations, including bounded model requests or deterministic command profiles |
| `profiles` | Pinned provider profiles described in [model execution](model-execution.md) |
| `evaluations` | Independent, signed `model_evaluation` envelopes for those exact profiles and task families |
| `availability` | Fresh, profile-bound operational observations |

`--routing` supplies the phase map, so a separate `--profiles` file is optional.
When both are supplied, `--profiles` determines the enabled phases and their outer
timeouts; the resolver uses the routing file's phase configuration for model
selection. The resolver rereads the external routing file for every model
selection. Restart the bounded host invocation after adding a previously absent
phase to the top-level phase map.

## Limit what one phase may do

A phase is a part of the workflow, such as implementation or review. This example
allows a worker to work on two named files under measured cost, time and quality
limits. Replace the file paths, record IDs and profile names with real entries;
this fragment alone is not a complete routing file.

```json
{
  "execution_kind": "model",
  "paths": ["src/feature.py", "tests/test_feature.py"],
  "record_ids": ["REQ-FEATURE"],
  "risk_profile": "standard",
  "stage": "local",
  "timeout_s": 120,
  "max_output_tokens": 2048,
  "max_source_bytes": 1048576,
  "instructions": "Implement the declared feature and run its existing acceptance check. Report actual changes and unresolved findings.",
  "model_request": {
    "task_class": "T2",
    "task_family": "small-code-change",
    "evaluation_suite_version": "small-code-change-v3",
    "allowed_profile_ids": ["pinned-local-worker", "pinned-api-worker"],
    "required_capabilities": ["code"],
    "data_policy": "private",
    "min_samples": 10,
    "min_acceptance_rate": 0.9,
    "max_contract_violation_rate": 0,
    "max_tool_failure_rate": 0.05,
    "max_cost": 1.5,
    "cost_unit": "USD",
    "max_latency_s": 120,
    "cost_per_second": 0.005,
    "tokenizer": "tiktoken:cl100k_base",
    "framing_reserve_tokens": 256
  }
}
```

Use concrete repository-relative UTF-8 file paths. The prompt contains the work
identity, acceptance criteria, applicable governance, scoped file text and the
actual source digest. A declared new file is represented as absent. Directory
expansion, symlinks, binary input and silently truncated context are not supported
by this text adapter; partition the task or use a separately evaluated harness
for those inputs. `max_source_bytes` defaults to 1 MiB. The resolver counts the
serialized messages with the configured tokenizer, then reserves output and
provider framing. Exact counts refer to that tokenizer and serialized text;
select a deployment-appropriate tokenizer/framing reserve before relying on the
provider's total context limit. `context_tokens`, when supplied in the request,
is an additional minimum reservation, never a way to reduce the observed count.

The phase determines the role: `implement` and `finding` use a worker; `review`
and `audit` use an independent reviewer; `investigate` uses an orchestrator.
An implementer's actor cannot become its independent reviewer through model
selection. A `completion` phase cannot use model text as release authority.
Ordinary deterministic `argv` phases bypass model selection and remain subject
to the host's action policy.

Use `qualification_binding: {"target_id": "...", "revision": "...",
"snapshot": "..."}` inside `model_request` to pin a separately versioned benchmark
corpus. Without it, evaluation must bind to the current target, commit and policy
snapshot. Corpus reuse still requires the exact profile digest, task class,
family, suite version, freshness and thresholds.

## What execution produces

The selected profile's actor and profile digest enter the action authorization,
task file and durable run result. The host checks the action grant separately.
The external selection bundle is mode `0600`, bound by SHA256 to the host task,
and contains no signing keys or authority directory. It expires at the earliest
qualification or availability deadline among the selected profiles. The actual
candidate revision and source bytes are checked again before execution.

A successful provider response creates `model-output.json` beside the task and
stdout/stderr logs. It records the returned text, actual profile, attempted
fallbacks, evaluation identifiers and binding. Worker success queues independent
review. A reviewer model's claim that work is done remains `awaiting_evidence`;
only an authenticated, independent acceptance receipt can satisfy the obligation.
Keep a trusted reviewer wrapper or human signing workflow separate from the
implementing actor. Ordinary model output is never automatically signed.

Concrete uses of the transports differ:

| Work | Appropriate harness and result |
| --- | --- |
| Modify a few source files and execute an existing test | A qualified command agent with an explicitly scoped tool harness. It receives the prompt on stdin and works in the checkout. |
| Review the supplied files against acceptance criteria | A qualified text API or command profile. Its review findings become an artifact for independent adjudication. |
| Draft a migration plan, documentation text, test cases or a proposed patch | A qualified text API profile. The output artifact is the deliverable; an authorized subsequent step can apply or execute it. |
| Apply an API-generated patch and call tools repeatedly | An evaluated command harness that implements that tool loop. The built-in text HTTP transport does not apply patches or execute provider tool calls. |

The scope and prompt do not constitute an OS sandbox. Commands run with the
host's OS identity and configured environment allowlist. Separate OS accounts,
containers or another execution boundary are needed when protecting the trusted
host from hostile worker code. Processes started by the built-in adapter stay in
the host's process group, so an outer timeout also stops the nested model process;
a command that deliberately escapes that group requires a stronger OS boundary.

## Fallback, budget and continuation

Selection compares observed cost per independently accepted task with latency
and queue delay. This accounts for rework through accepted-task cost rather than
using only the nominal price of one response. The `max_cost` constraint is a
budget on measured/estimated cost, not a promise about a provider's eventual bill.
Output tokens, local wall time and response bytes have explicit execution caps.

Automatic fallback stays within the qualified, allowed profile set and preserves
the current actor. It is attempted only after a command failed to start or an
HTTP 429 rejected the request. A timeout, nonzero command exit, HTTP server error,
unknown transport outcome or malformed response does not trigger a duplicate
execution. Each fallback must fit the remaining aggregate cost estimate. A
different actor requires a new host authorization and claim.

When no profile qualifies, the durable item becomes `blocked_profile` with a
future wakeup. Refresh evaluation or availability through the trusted host
configuration and invoke the loop again; the obligation remains outstanding.
`probe_availability: true` can refresh executable presence or API model listing at
selection time. A command probe does not prove login, model access or spare GPU
capacity. The host still enforces actor concurrency atomically. Supply current
queue/capacity observations when those resources also serve other controllers.

Use bounded timer invocations and a separate read-only watchdog as described in
[the local host guide](local-host.md). A stopped process, elapsed run budget or
unavailable model never becomes product completion.

## Runnable example without model credentials

This example executes a scripted fixture through the actual command transport,
evaluates two independent temporary workspaces, signs the observed result, then
runs the qualified host. It qualifies only the toy fixture for its declared task.
It does not establish any commercial or local LLM's quality. Run this Python API
fixture from an XDG checkout prepared with [Contributing](../CONTRIBUTING.md).
Keep the terminal in that checkout; `uv run` uses its development environment:

```sh
export XDG_QUALIFIED_DEMO="$(mktemp -d)"
uv run --locked --extra dev python - <<'PY'
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from devgov.core import Registry, canonical
from devgov.models import run_evaluation
from devgov.policy import EvidenceAuthority
from devgov.project import initialize_project
from devgov.providers import probe_profile, run_profile

base = Path(os.environ["XDG_QUALIFIED_DEMO"])
candidate, state = base / "candidate", base / "host-state"
state.mkdir()
initialize_project(candidate, "qualified-demo", "Implement the ready flag",
    "src/feature.txt contains ready, checked independently",
    [sys.executable, "-c", "from pathlib import Path; assert Path('src/feature.txt').read_text() == 'ready\\n'"])
(candidate / "src").mkdir()
(candidate / "src/feature.txt").write_text("pending\n")
for argv in (["git", "init", "-q"], ["git", "add", "."],
             ["git", "-c", "user.name=XDG Demo", "-c", "user.email=demo@example.invalid", "commit", "-qm", "initial scope"]):
    subprocess.run(argv, cwd=candidate, check=True)
revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=candidate, text=True).strip()
registry = Registry(candidate)
authority = EvidenceAuthority.create(state / "trust", "qualified-demo", {
    "fixture-worker": {"roles": ["worker"], "targets": ["product"]},
    "fixture-evaluator": {"roles": ["independent_reviewer"], "targets": ["product"]}
}, candidate_root=candidate)
code = "import json,sys; from pathlib import Path; json.load(sys.stdin); Path('src/feature.txt').write_text('ready\\n'); print('changed ready flag')"
profile = {
    "id": "fixture-command-v1", "model_id": "scripted-fixture", "model_version": "fixture-v1",
    "harness_version": "inline-script-v1", "reasoning_effort": "none", "execution_channel": "cli",
    "actor": "fixture-worker", "roles": ["worker"], "task_classes": ["T3"],
    "capabilities": ["code"], "data_policies": ["private"], "context_tokens": 65536,
    "cost_per_call": 0, "max_output_tokens": 1024, "timeout_s": 5,
    "transport": {"type": "command", "argv": [sys.executable, "-c", code]}
}
suite = {
    "id": "fixture-suite-v1", "target_id": "product", "revision": revision, "snapshot": registry.snapshot,
    "task_class": "T3", "task_family": "ready-flag", "evaluation_suite_version": "v1",
    "evaluator_actor": "fixture-evaluator",
    "cases": [{"id": str(i), "request": {"messages": [{"role": "user", "content": "Implement the ready flag"}]}} for i in range(2)]
}
def runner(selected, request):
    with tempfile.TemporaryDirectory(dir=state) as directory:
        work = Path(directory)
        (work / "src").mkdir()
        (work / "src/feature.txt").write_text("pending\n")
        observation = run_profile(selected, request, cwd=work)
        observation["observed_ready_flag"] = (work / "src/feature.txt").read_text() == "ready\n"
        return observation
def oracle(case, observation):
    return {"accepted": observation.get("observed_ready_flag") is True,
            "contract_violation": False}
now = datetime.now(timezone.utc)
evaluation = run_evaluation(profile, suite, runner, oracle, now.isoformat(), (now + timedelta(hours=1)).isoformat())
envelope = authority.sign("fixture-evaluator", evaluation, now=now.isoformat(), ttl_s=3600)
phase = {
    "execution_kind": "model", "paths": ["src/feature.txt"], "record_ids": ["REQ-PROJECT"],
    "timeout_s": 10, "max_output_tokens": 512, "stage": "local", "risk_profile": "standard",
    "model_request": {"task_class": "T3", "task_family": "ready-flag", "evaluation_suite_version": "v1",
        "allowed_profile_ids": [profile["id"]], "required_capabilities": ["code"], "data_policy": "private",
        "min_samples": 2, "max_cost": 0, "max_latency_s": 10}
}
routing = {"schema_version": 1, "phases": {"implement": phase}, "profiles": [profile],
           "evaluations": [envelope], "availability": [probe_profile(profile)]}
policy = {
    "schema_version": 1, "project_id": "qualified-demo", "snapshot": registry.snapshot,
    "grants": [{"actor": "fixture-worker", "actions": ["execute"], "targets": ["product"],
        "paths": ["src/feature.txt"], "record_ids": ["REQ-PROJECT"], "stages": ["local"], "profiles": ["standard"]}],
    "profiles": {"standard": {"allow_deferred": []}}, "protected_paths": [],
    "required_gates": {"local": []}, "nonwaivable": [], "debt_budget": {"max_open": 0, "max_risk": 0}
}
for name, value in (("routing.json", routing), ("policy.json", policy)):
    (state / name).write_bytes(canonical(value) + b"\n")
print(base)
PY
uv run --locked --extra dev xdg --root "$XDG_QUALIFIED_DEMO/candidate" host init \
  --database "$XDG_QUALIFIED_DEMO/host-state/host.sqlite" \
  --trust-dir "$XDG_QUALIFIED_DEMO/host-state/trust" --implementer fixture-worker
uv run --locked --extra dev xdg --root "$XDG_QUALIFIED_DEMO/candidate" host run \
  --database "$XDG_QUALIFIED_DEMO/host-state/host.sqlite" \
  --trust-dir "$XDG_QUALIFIED_DEMO/host-state/trust" \
  --policy "$XDG_QUALIFIED_DEMO/host-state/policy.json" \
  --routing "$XDG_QUALIFIED_DEMO/host-state/routing.json" \
  --max-steps 1 --max-seconds 10
```

The final JSON reports `executed_steps: 1`, `status: paused_budget` and
`target.program_completion_authorized: false`. The pause is expected: this example
allows only one step. `src/feature.txt` contains `ready`, and a review job remains
in `target.dispatchable`.

The review requirement remains because the implementation fixture's success is
not an independent acceptance or release decision. A new invocation of
`host status` against the same database observes that durable review work.

For a real model, replace the fixture profile and rerun an appropriate independent
suite. Pin the actual model/deployment revision, harness version, reasoning
effort, execution channel, allowed environment and transport configuration.
Prefer immutable provider IDs or a pinned local weights/quantization deployment.
XDG checks declared profile identity and response model IDs; it cannot prove the
internal weights of a remote server or that an operator-controlled alias never
changes. Any change to a profile's fields changes its digest and requires fresh
matching qualification. Keep transport code versions pinned in the host's own
deployment as well as naming the harness version in the profile.
